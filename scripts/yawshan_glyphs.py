"""Conservatively recover logical Unicode from the pinned edition's Arabic CFF."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import re
import unicodedata as ud

import pymupdf
from fontTools.cffLib import CFFFontSet
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
from PIL import Image, ImageChops, ImageFilter, ImageFont, features

DEFAULT_ARIAL = Path("/System/Library/Fonts/Supplemental/Arial.ttf")
SCALE = 4
MIN_IOU = .70
MIN_INK_COVERAGE = .985
INK_RADIUS = 3


@lru_cache(maxsize=48)
def face(path, size):
    return ImageFont.truetype(path, size * SCALE, layout_engine=ImageFont.Layout.RAQM)


@lru_cache(maxsize=1)
def glyph_names(path):
    with TTFont(path) as font:
        if font["name"].getDebugName(6) != "ArialMT":
            raise ValueError("Verification requires the ArialMT regular face")
        return font.getGlyphOrder()


def ink(image):
    return image.histogram()[255]


def components_match(original, dilated):
    """Reject missing isolated ink, including small vowel marks and dots."""
    width, height = original.size
    support = dilated.tobytes()
    pixels = {i for i, pixel in enumerate(original.tobytes()) if pixel}
    while pixels:
        pending = [pixels.pop()]
        count = covered = 0
        while pending:
            index = pending.pop()
            count += 1
            covered += bool(support[index])
            x, y = index % width, index // width
            for neighbor_y in range(max(0, y - 1), min(height, y + 2)):
                for neighbor_x in range(max(0, x - 1), min(width, x + 2)):
                    neighbor = neighbor_y * width + neighbor_x
                    if neighbor in pixels:
                        pixels.remove(neighbor)
                        pending.append(neighbor)
        if count >= 4 and covered / count < .75:
            return False
    return True


def verify_raster(page, clip, text, size, arial):
    """Shape the whole line independently, without reusing PDF glyph positions."""
    pix = page.get_pixmap(matrix=pymupdf.Matrix(SCALE, SCALE), clip=clip)
    scan = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).getchannel("G")
    scan = scan.point(lambda value: 255 if value < 160 else 0)
    bounds = scan.getbbox()
    if not bounds:
        return 0., 0., False
    font = face(str(arial), round(size, 2))
    shape = font.getmask(text, mode="L", direction="rtl")
    shape = Image.frombytes("L", shape.size, bytes(shape)).point(
        lambda value: 255 if value >= 95 else 0)
    if not shape.getbbox():
        return 0., 0., False
    scan = scan.crop(bounds)
    shape = shape.crop(shape.getbbox())
    margin = 5
    width = max(scan.width, shape.width) + margin * 2
    height = max(scan.height, shape.height) + margin * 2
    expected = Image.new("L", (width, height))
    expected.paste(scan, (width - scan.width - margin, margin))
    observed = Image.new("L", expected.size)
    observed.paste(shape, (width - shape.width - margin, margin))
    expected_ink, observed_ink = ink(expected), ink(observed)
    # Whole-line translation of up to half a PDF point on either axis.
    candidates = [ImageChops.offset(observed, x, y)
                  for y in range(-2, 3) for x in range(-2, 3)]

    def overlap(candidate):
        return ink(ImageChops.multiply(expected, candidate))

    closest = max(candidates, key=overlap)
    intersection = overlap(closest)
    union = expected_ink + observed_ink - intersection
    dilated_expected = expected.filter(ImageFilter.MaxFilter(2 * INK_RADIUS + 1))
    dilated_observed = closest.filter(ImageFilter.MaxFilter(2 * INK_RADIUS + 1))
    coverage = min(ink(ImageChops.multiply(closest, dilated_expected)) / observed_ink,
                   ink(ImageChops.multiply(expected, dilated_observed)) / expected_ink)
    iou = intersection / union
    components = (iou >= MIN_IOU and coverage >= MIN_INK_COVERAGE
                  and components_match(expected, dilated_observed)
                  and components_match(closest, dilated_expected))
    return round(iou, 5), round(coverage, 5), components


class EditionGlyphs:
    def __init__(self, doc, arial):
        if not features.check_feature("raqm"):
            raise ValueError("Pillow requires libraqm (HarfBuzz and FriBidi) for RTL verification")
        names = glyph_names(str(arial))
        self.fonts = set()
        self.codes = {}
        self.bounds = {}
        for xref, _, subtype, name, *_ in doc[1].get_fonts():
            if subtype != "Type0" or name.split("+")[-1] != "ArialMT":
                continue
            self.fonts.add(xref)
            cmap = doc.xref_stream(int(doc.xref_get_key(xref, "ToUnicode")[1].split()[0]))
            mappings = re.findall(rb"<([\da-fA-F]{4})>\s+<([\da-fA-F]{4})>",
                                  cmap.split(b"beginbfchar")[1].split(b"endbfchar")[0])
            self.codes.update({int(cid, 16): chr(int(code, 16)) for cid, code in mappings})
            font = CFFFontSet()
            font.decompile(BytesIO(doc.extract_font(xref)[-1]), None)
            top = font[font.fontNames[0]]
            for label in top.charset[1:]:
                cid = int(label[3:])
                pen = BoundsPen(None)
                top.CharStrings[label].draw(pen)
                if pen.bounds:
                    self.bounds[cid] = pen.bounds
        # The legacy CFF uses Arial glyph IDs as CIDs. Confirm the reference
        # face shares those IDs before consulting its names for an unmapped CID.
        with TTFont(arial) as font:
            cmap = font.getBestCmap()
            common = [(cid, cmap[ord(char)]) for cid, char in self.codes.items()
                      if ord(char) in cmap]
            if len(common) < 70 or sum(cid < len(names) and names[cid] == name for cid, name in common) < 70:
                raise ValueError("Arial glyph order differs from the edition's CFF")
        for cid, char in self.codes.items():
            if char != "\0" or cid >= len(names):
                continue
            if re.fullmatch(r"uni(?:06[0-9A-F]{2})+", names[cid]):
                decoded = "".join(chr(int(code, 16)) for code in
                                  re.findall(r"06[0-9A-F]{2}", names[cid]))
                if all(ud.category(c).startswith("M") for c in decoded):
                    self.codes[cid] = decoded

    def candidates(self, page, rows):
        """Assign marks to a single row by baseline and size, then to a base."""
        xrefs = {font[0] for font in page.get_fonts() if font[3].endswith("+ArialMT")}
        if not xrefs or not xrefs <= self.fonts:
            return [None] * len(rows)
        traces = [[] for _ in rows]
        for span in page.get_texttrace():
            if span["font"] != "ArialMT":
                continue
            size = span["size"]
            for _, cid, (x, y), _ in span["chars"]:
                if not 48 <= x <= 304 or y < rows[0].y - 8 or y > rows[-1].y + 8:
                    continue
                raw = self.codes.get(cid, "\0")
                if raw.isascii() and raw.isdigit():
                    continue
                text = ud.normalize("NFKC", raw)
                if text != " ":
                    text = text.strip()
                index = min(range(len(rows)), key=lambda i: abs(rows[i].y - y))
                traces[index].append((text, cid, x, y, size))
        return [self.decode(row.y, glyphs) for row, glyphs in zip(rows, traces, strict=True)]

    def decode(self, baseline, glyphs):
        bases, marks, missing = [], [], set()
        rect = pymupdf.Rect()
        for text, cid, x, y, size in glyphs:
            if cid in self.bounds:
                left, bottom, right, top = self.bounds[cid]
                factor = size / 1000
                rect |= pymupdf.Rect(x + left * factor, y - top * factor,
                                     x + right * factor, y - bottom * factor)
            if not text or text == "\0" or cid not in self.bounds and text != " ":
                missing.add(cid)
            elif text != " " and all(ud.category(ch).startswith("M") for ch in text):
                bounds = self.bounds[cid]
                marks.append((text, x + bounds[0] * size / 1000, x + bounds[2] * size / 1000))
            elif text == " " or (abs(baseline - y) < 3 and text.isalpha()):
                bases.append([text, x, size, cid])
            else:
                missing.add(cid)
        if missing:
            return None, "unmapped or non-letter CFF glyphs: " + ",".join(map(str, sorted(missing)))
        if not bases:
            return None, "no letter glyphs"
        bases.sort(key=lambda base: -base[1])
        size = bases[0][2]
        for mark, left, right in marks:
            options = []
            for index, (text, x, _, cid) in enumerate(bases):
                if text == " ":
                    continue
                # The visual advance cell begins at the original glyph origin;
                # include the ink bearings for tight adjacent traces.
                bounds = self.bounds[cid]
                start = x + min(0, bounds[0]) * size / 1000
                end = x + bounds[2] * size / 1000
                if index:
                    end = max(end, bases[index - 1][1])
                overlap = max(0., min(end, right) - max(start, left))
                distance = abs((start + end - left - right) / 2)
                if overlap > 0:
                    options.append((overlap - .05 * distance, index))
            if not options:
                return None, "detached combining mark"
            options.sort(reverse=True)
            if len(options) > 1 and options[0][0] - options[1][0] < .10:
                return None, "ambiguous combining mark"
            index = options[0][1]
            # A ligature has multiple logical letters. Allow a displaced mark
            # only when it clearly falls in the leftmost (final letter) area.
            text, x, _, cid = bases[index]
            if sum(letter.isalpha() for letter in text) > 1:
                bounds = self.bounds[cid]
                midpoint = x + (bounds[0] + bounds[2]) * size / 2000
                if (left + right) / 2 >= midpoint:
                    return None, "mark over a multi-letter ligature"
            bases[index][0] += mark
        text = ud.normalize("NFC", " ".join("".join(g[0] for g in bases).split()))
        return (text, size, rect), None
