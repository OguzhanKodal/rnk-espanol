"""Recover and verify logical Unicode against the pinned edition's Arabic CFF."""
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
import unicodedata as ud

import pymupdf
from fontTools.cffLib import CFFFontSet
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont

DEFAULT_ARIAL = Path("/System/Library/Fonts/Supplemental/Arial.ttf")
MIN_MARK_MARGIN = .10  # PDF points, after scoring overlap and centre distance
MARK_TOLERANCE_EM = .025  # 0.22–0.40 pt at the edition's sizes
LAM_ALEF_HARAKAT = frozenset(map(chr, range(0x064B, 0x0653)))
VOWEL_MARKS = (LAM_ALEF_HARAKAT - {"\u0651"}) | {"\u06EA"}

# The source ToUnicode gives U+0000 for these CIDs. See the outline and
# occurrence sheets in docs/content-report.md. The narrow 34xx glyphs are
# stacked marks above a separately traced seat, including above lam-alef.
EDITION_CODES = {
    3416: "\u0654\u064e",
    3418: "\u0654\u064f",
    3419: "\u0654\u064c",
    3420: "\u0654\u0652",
    3778: "\u0644\u0644\u0647",
    4101: "\u0627\u0644\u0644\u0647",
}

# Ink-centre intervals (CFF units), in logical letter order. For the
# devotional ligatures the rightmost stem is alef or the first lam, the
# middle mark anchor is the second lam, and the bowl is final heh.
LIGATURE_REGIONS = {
    3778: ((480, 597), (260, 453), (10, 223)),
    4101: ((640, 751), None, (260, 453), (10, 223)),
}


@dataclass
class Base:
    text: str
    cid: int
    x: float
    size: float
    ink: pymupdf.Rect
    letters: list[str]


@dataclass
class Line:
    text: str
    ink: pymupdf.Rect
    observed: list[int]
    expected: list[int | None]
    lam_alef_marks: list[dict]


class JoiningForms:
    def __init__(self, arial, mappings, bounds):
        with TTFont(arial) as font:
            if font["name"].getDebugName(6) != "ArialMT":
                raise ValueError("Verification requires the ArialMT regular face")
            self.names = font.getGlyphOrder()
            self.cmap = {chr(cp): font.getGlyphID(name) for cp, name in font.getBestCmap().items()}
        common = {cid: self.cmap[char] for cid, char in mappings.items() if char in self.cmap}
        if len(common) < 70 or any(gid != cid for cid, gid in common.items()):
            raise ValueError("Arial glyph order differs from the edition's CFF")
        self.forms = {}
        for code in range(0xFB50, 0xFEFD):
            presentation = chr(code)
            tag, _, sequence = ud.decomposition(presentation).partition(" ")
            if tag in {"<isolated>", "<initial>", "<medial>", "<final>"} and presentation in self.cmap:
                self.forms[ud.normalize("NFKC", presentation), tag[1:-1]] = self.cmap[presentation]
        # The subset omits duplicate contextual IDs. Require exact equality
        # of the reference outlines and advances, plus the same source letter,
        # before using an edition CID for an absent presentation form.
        with TTFont(arial) as font:
            glyphs = font.getGlyphSet()

            def signature(gid):
                glyph = glyphs[self.names[gid]]
                pen = DecomposingRecordingPen(glyphs)
                glyph.draw(pen)
                return tuple(pen.value), glyph.width

            self.aliases = {}
            for (letters, form), gid in list(self.forms.items()):
                if gid in bounds:
                    continue
                candidates = [cid for cid, char in mappings.items()
                              if cid in bounds and common.get(cid) == cid
                              and ud.normalize("NFKC", char) == letters
                              and signature(cid) == signature(gid)]
                if len(candidates) == 1:
                    self.forms[letters, form] = candidates[0]
                    self.aliases[gid] = candidates[0]
        self.forms[EDITION_CODES[3778], "isolated"] = 3778
        self.forms[EDITION_CODES[4101], "isolated"] = 4101

    def expected(self, text):
        """Select contextual IDs from the RTL text alone, in left-to-right order."""
        result = []
        for word in text.split():
            letters = text_letters(word)
            # The edition's audited devotional ligatures represent the
            # whole word when the second lam carries shadda and small alef.
            unmarked = "".join(letters)
            if unmarked in {EDITION_CODES[3778], EDITION_CODES[4101]} and "ل\u0651\u0670" in word:
                result.append(self.forms[unmarked, "isolated"])
                continue
            units = []
            for letter in letters:
                if units and units[-1] == "\u0644" and letter in "\u0622\u0623\u0625\u0627":
                    units[-1] += letter
                else:
                    units.append(letter)
            joins = [False, *(self.joins_left(a) and self.joins_right(b)
                              for a, b in zip(units, units[1:])), False]
            for i, unit in enumerate(units):
                before, after = joins[i:i+2]
                form = {(False, False): "isolated", (True, False): "final",
                        (False, True): "initial", (True, True): "medial"}[before, after]
                gid = self.forms.get((unit, form))
                if gid is None and form == "isolated":
                    gid = self.cmap.get(unit)
                result.append(gid)
        return result[::-1]

    def joins_left(self, text):
        # Alef maksura is dual joining in the Unicode joining data even
        # though Arial has only isolated and final presentation cmap entries.
        return text in {"\u0640", "\u0649"} or (text, "initial") in self.forms

    def joins_right(self, text):
        return text == "\u0640" or (text, "final") in self.forms


def text_letters(text):
    # Take this before NFC can compose the edition's separate seat and hamza.
    return [char for char in text if not ud.category(char).startswith("M")]


def plain_lam_alef_owner(cid, mark, x, gap):
    # A plain long-vowel alef has no haraka. The only orthographic host is lam.
    if mark and set(mark) <= LAM_ALEF_HARAKAT:
        return 0
    # Separate length signs occupy the left (alef) stem on both edition
    # outlines. Gap is measured from mark bottom to ligature top in CFF units.
    if cid in {1019, 1020} and (
        mark == "\u0653" and 115 <= x <= 122 and (95 <= gap <= 175 or 270 <= gap <= 325)
        or mark == "\u0670" and 95 <= x <= 100 and 0 <= gap <= 50
    ):
        return 1
    # Long kasra U+06EA and independently drawn hamza need separate evidence.
    return None


class EditionGlyphs:
    def __init__(self, doc, arial):
        self.fonts = set()
        self.codes = {}
        self.bounds = {}
        for xref, _, subtype, name, *_ in doc[1].get_fonts():
            if subtype != "Type0" or name.split("+")[-1] != "ArialMT":
                continue
            self.fonts.add(xref)
            cmap = doc.xref_stream(int(doc.xref_get_key(xref, "ToUnicode")[1].split()[0]))
            for block in re.findall(rb"beginbfchar(.*?)endbfchar", cmap, re.S):
                for code, target in re.findall(rb"<([\da-fA-F]{4})>\s+<([\da-fA-F]+)>", block):
                    cid = int(code, 16)
                    text = bytes.fromhex(target.decode()).decode("utf-16-be")
                    if self.codes.setdefault(cid, text) != text:
                        raise ValueError(f"Conflicting edition ToUnicode maps for CID {cid}")
            font = CFFFontSet()
            font.decompile(BytesIO(doc.extract_font(xref)[-1]), None)
            top = font[font.fontNames[0]]
            for label in top.charset[1:]:
                cid = int(label[3:])
                pen = BoundsPen(None, ignoreSinglePoints=True)
                top.CharStrings[label].draw(pen)
                if pen.bounds and self.bounds.setdefault(cid, pen.bounds) != pen.bounds:
                    raise ValueError(f"Conflicting edition outlines for CID {cid}")
        self.forms = JoiningForms(arial, self.codes, self.bounds)
        for cid, text in self.codes.items():
            if text != "\0":
                continue
            if cid in EDITION_CODES:
                self.codes[cid] = EDITION_CODES[cid]
            elif cid < len(self.forms.names):
                name = self.forms.names[cid]
                if re.fullmatch(r"uni(?:06[0-9A-F]{2})+", name):
                    decoded = "".join(chr(int(code, 16)) for code in re.findall(r"06[0-9A-F]{2}", name))
                    if all(ud.category(c).startswith("M") for c in decoded):
                        self.codes[cid] = decoded

    def candidates(self, page, rows):
        """Assign each trace to the closest Arabic baseline and verify the row."""
        xrefs = {font[0] for font in page.get_fonts() if font[3].endswith("+ArialMT")}
        if not xrefs or not xrefs <= self.fonts:
            return [(None, "unsupported font")] * len(rows)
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
        ink = pymupdf.Rect()
        for text, cid, x, y, size in glyphs:
            rect = pymupdf.Rect()
            if cid in self.bounds:
                left, bottom, right, top = self.bounds[cid]
                factor = size / 1000
                rect = pymupdf.Rect(x + left * factor, y - top * factor,
                                    x + right * factor, y - bottom * factor)
                ink |= rect
            if not text or text == "\0" or cid not in self.bounds and text != " ":
                missing.add(cid)
            elif text != " " and not text_letters(text):
                marks.append((text, rect))
            elif text == " " or (abs(baseline - y) < 3 and text.isalpha()):
                bases.append(Base(text, cid, x, size, rect, list(text)))
            else:
                missing.add(cid)
        if missing:
            return None, "unmapped or non-letter CFF glyphs: " + ",".join(map(str, sorted(missing)))
        if not any(base.text != " " for base in bases):
            return None, "no letter glyphs"
        bases.sort(key=lambda base: -base.x)
        lam_alef_marks = []
        for mark, rect in marks:
            reason = self.attach(mark, rect, bases, lam_alef_marks)
            if reason:
                return None, reason
        logical = " ".join("".join("".join(base.letters) for base in bases).split())
        expected = self.forms.expected(logical)
        observed = [base.cid for base in reversed(bases) if base.text != " "]
        line = Line(ud.normalize("NFC", logical), ink, observed, expected, lam_alef_marks)
        return line, None if observed == expected else "contextual glyph sequence mismatch"

    def attach(self, mark, ink, bases, lam_alef_marks):
        options = []
        centre = (ink.x0 + ink.x1) / 2
        for i, base in enumerate(bases):
            if base.text == " ":
                continue
            start = min(base.x, base.ink.x0)
            end = max(base.ink.x1, bases[i - 1].x) if i else base.ink.x1
            overlap = max(0., min(end, ink.x1) - max(start, ink.x0))
            distance = abs((start + end) / 2 - centre)
            if overlap > 0:
                options.append((overlap - .05 * distance, i))
        if not options:
            return "detached combining mark"
        options.sort(reverse=True)
        if len(options) > 1 and options[0][0] - options[1][0] < MIN_MARK_MARGIN:
            return "ambiguous combining mark"
        base = bases[options[0][1]]
        tolerance = MARK_TOLERANCE_EM * base.size
        if not base.ink.x0 - tolerance <= centre <= base.ink.x1 + tolerance:
            return "combining mark centre outside base ink"
        letter = 0
        if base.cid in LIGATURE_REGIONS:
            x = (centre - base.x) * 1000 / base.size
            positions = [i for i, region in enumerate(LIGATURE_REGIONS[base.cid])
                         if region and region[0] <= x <= region[1]]
            if len(positions) != 1:
                return "ambiguous combining mark over a ligature"
            letter = positions[0]
        elif len(base.letters) > 1:
            if base.text != "\u0644\u0627":
                return "ambiguous combining mark over a ligature"
            x = (centre - base.x) * 1000 / base.size
            gap = (base.ink.y0 - ink.y1) * 1000 / base.size
            letter = plain_lam_alef_owner(base.cid, mark, x, gap)
            if letter is None:
                codes = " ".join(f"U+{ord(char):04X}" for char in mark)
                return f"unresolved plain lam-alef mark: {codes}"
            lam_alef_marks.append({"cid": base.cid, "mark": mark, "letter": letter,
                                   "x": x, "gap": gap})
        existing = base.letters[letter][1:]
        marks = existing + mark
        if len(set(marks)) != len(marks) or sum(ch in VOWEL_MARKS for ch in marks) > 1:
            return "conflicting combining marks on one letter"
        base.letters[letter] += mark
        return None
