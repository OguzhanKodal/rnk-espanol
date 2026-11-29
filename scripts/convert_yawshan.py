#!/usr/bin/env python3
"""Convert Yawshan with source-checked Arabic and original manuscript crops."""
import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import html
import json
from pathlib import Path
import re
import unicodedata as ud

import pymupdf

from convert_meal import ROOT, NUMBER, add_block, json_bytes, page_lines, pinned_pdf, text_spans
from yawshan_glyphs import DEFAULT_ARIAL, EditionGlyphs, VOWEL_MARKS

PDF = Path.home() / "Desktop/kitaplar/DOC-20260720-WA0023_260720_140751.pdf"
SHA256 = "fd2cfcd00db17bb0d20540676eba24edfcd404a4cefd9db9de27fd3bd77b09ca"
CORPUS = (Path.home() / "Desktop/Risale-i Nur/Risale-i-Nur-Külliyatı Markdown"
          / "obsidian-markdown")
ONLINE = ROOT / "assets/books/yawshan-wikisource.txt"
ONLINE_URL = "https://ar.wikisource.org/?oldid=496858"
ONLINE_LICENSE = "CC BY-SA 4.0"
ONLINE_HASH = "ccbca90d16562acf76366b6e4a92f7289e2727edf72b0e48dc116b88af5d4f08"
SCAN = ROOT / "scripts/arabic_overrides_yawshan_scan.json"
SCAN_HASH = "760d0d33957540bab617e6e7b59c5f49d4a6f8b4f1be511562ba2eec2f65e0ac"
BOOK_ID = "yawshan-al-kabir"
TITLE = "Yawshan al-Kabir"
REFRAIN = re.compile(r"^(\d+)\.\s*¡Glorificado seas!")
CAP = re.compile(r"(?:<br\s*/?>|[۞§])")
ARABIC_CHUNK = re.compile(r"[\u0600-\u06ff\s]+")
ORTHOGRAPHY = str.maketrans("أإآٱىیھہک", "ااااييههك")
VOCALIZED_ORTHOGRAPHY = ORTHOGRAPHY | {0x06EA: 0x0650, 0x0640: None}
# In this edition the contextual CIDs also map to these two Arabic letters
# in Arial's presentation cmap. Apply only after verifying the source text.
DISPLAY_ARABIC = {0x06CC: 0x064A, 0x06BE: 0x0647}
# Existing child anchors from the v1 bundle, including the starts of old
# fallback runs. Keep those IDs when adjacent source rows remain images.
LEGACY_CHILD_BLOCKS = {
    "s24-b2-r14", "s24-b2-r15", "s25-b2-r3", "s25-b2-r4",
    "s31-b2-r4", "s31-b2-r5", "s33-b4-r11", "s33-b4-r12",
    "s37-b7-r7", "s37-b9-r12", "s63-b2-r2", "s64-b6-r19", "s64-b6-r20",
    "s76-b2-r15", "s76-b2-r16", "s80-b2-r13", "s80-b2-r14", "s80-b2-r16",
    "s80-b2-r17", "s80-b2-r18", "s80-b2-r19", "s87-b2-r2",
}


# These reconstructions passed glyph verification and visual comparison with
# their original PDF crops. Pin the exact logical Unicode reviewed for each.
PDF_VISUAL_MATCHES = {
    (2, 21): "4cee38247eb8c553cfef77886749c79bdde7ddb04e3bc1e6fa8ddae74b3355ec",
    (4, 15): "907678f93ba069ccb520f51c75fce9b90aa828a5ead98342723837493829093f",
    (8, 7): "5fd4854db3bd0937f4fd726984f179dbef173d86e77d91300fd75eeee66f6e3c",
    (8, 10): "0573fca6f017d3bf80b9d7aad71beb6177be614ed8afc311751314062ffd8ee4",
    (12, 1): "2c71f8835a510e6fa7bd2143ee59c040220ff567cde46b6207c3b7a0e88e8636",
    (16, 1): "329164d34cc8e2112c85f114933bf2daf5b34753085749c1cdf7a590de7a7279",
    (16, 2): "6b70ca268c7c47df42d92f51a203ff4055d2708f95e9be53f3664e6aeb1559a9",
    (16, 3): "8e739dbc3c666b75abb6a9ec8d98505876b94d0bbf71cd5b221f595f0edaa395",
    (24, 20): "c10452ac317515713b206439b19672e1b09c6c82aeff4a14caaaff853d2a2853",
    (50, 9): "f9f0448862dc7effcde582e09b9bbd7744dfb3ce8945aba7208e1e2d213c0bb4",
    (50, 11): "d42e34d3eb9d14901d50dac7b8201c1ae81f2f0a86ef3ec38d24b909b6bd2ab8",
    (52, 6): "4834452f568e88afdb6601682a1929c7eec2523104af7aa22450095b104719c6",
    (52, 8): "119aa9a524321e4d57788f2f4a46cd28477e28e9f81c74a602c7f0eb2898d4c3",
    (52, 21): "25d651246696726e933881a13077511980ece084c13a7f6a33284c733488515d",
    (54, 18): "fc3430467e4760cea65e7a25d4295fd3c8d577276c9485ba509f6bf6180c9bad",
    (78, 1): "4abccfd484cbe5d03a391e36be12900ff34640a5230eb71996d543801a273a18",
    (86, 15): "4d14b4c2c5450394cecb1d1be8f93d7a02ba1771f5638323fea1a8e23a12921a",
    (86, 16): "9f5d390f79cc458582a9394b3295047c8c98e9eba2135873c83da2d672d5b94e",
    (86, 17): "8028aee4f690efe035ba38f377fbf1be28751a1d14946422cd8bc540d624afcb",
    (86, 18): "441dfae3c692512adcf34ccfd072f1d0ff912875cb7f7cda2413073e35082cc3",
    (90, 14): "875abda54ea1abe085f7248cdc0a98a2ea82b242dd0cb8dbb58649af730811c8",
}


def is_reviewed_pdf_row(record):
    expected = PDF_VISUAL_MATCHES.get((record["pdfPage"], record["row"]))
    return expected is not None and hashlib.sha256(record["editionText"].encode()).hexdigest() == expected


def skeleton(text):
    text = ud.normalize("NFKC", text).translate(ORTHOGRAPHY)
    return "".join(c for c in text if c != "ـ" and ud.category(c).startswith("L"))


def vocalized(text):
    text = ud.normalize("NFKC", text).translate(VOCALIZED_ORTHOGRAPHY)
    return ud.normalize("NFC", " ".join(text.split()))


def letter_vowels(text):
    """Compare explicit vowels at the same normalized letter position."""
    letters = []
    # Some corpus lines write the long kasra with subscript alef. Treat
    # it as kasra for conflict detection, while retaining the exact difference.
    for char in text.translate({0x0656: 0x0650}):
        if ud.category(char).startswith("L"):
            letters.append([char, set()])
        elif letters and char in VOWEL_MARKS:
            letters[-1][1].add(char)
    return letters


def vowel_conflict(edition, reference):
    left, right = map(letter_vowels, (edition, reference))
    if [letter for letter, _ in left] != [letter for letter, _ in right]:
        return True
    return any(a and b and a != b for (_, a), (_, b) in zip(left, right, strict=True))


def matched_sources(part, keys, corpus, online, include_variants=False):
    for key in sorted(keys):
        variants = corpus.get(key, {}).values()
        yield from variants if include_variants else list(variants)[:1]
        if key in online.get(part, {}):
            yield {"kind": "online", "text": online[part][key], "source": ONLINE_URL,
                   "license": ONLINE_LICENSE, "part": part}


def cross_checks(part, key, line, corpus, online):
    keys = {key}
    if line:
        keys.add(skeleton(line.text))
    comparisons = []
    for source in matched_sources(part, keys, corpus, online, bool(line and line.lam_alef_marks)):
        check = {k: v for k, v in source.items() if k != "text"}
        if line:
            observed, reference = vocalized(line.text), vocalized(source["text"])
            check["status"] = "agree" if observed == reference else "disagree"
            if observed != reference:
                check.update(edition=observed, reference=reference,
                             vowelConflict=vowel_conflict(observed, reference))
        else:
            check["status"] = "not compared"
        comparisons.append(check)
    return comparisons


def phrases(text):
    """Keep each source phrase's original spelling and vowels in NFC."""
    words = ud.normalize("NFC", " ".join(text.split())).split()
    start = 0
    for i, word in enumerate(words):
        if i > start and skeleton(word).startswith("يا"):
            yield " ".join(words[start:i])
            start = i
    if start < len(words):
        yield " ".join(words[start:])


def sources(corpus, online):
    raw = online.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ONLINE_HASH:
        raise ValueError("Unexpected Wikisource revision contents")
    prayer = re.search(r"== كلمات الدعاء ==\s*(.*?)\n==", raw.decode(), re.S)[1]
    numbered = re.split(r"(?m)^\((\d+)\)\s*", prayer)
    online_index = {}
    for number, text in [(1, numbered[0]), *zip(map(int, numbered[1::2]), numbered[2::2])]:
        # Wikisource's different refrain is outside the exact-word matches.
        text = re.split(r"\s+سُبْحانَكَ", text, maxsplit=1)[0]
        online_index[number] = {skeleton(line): line for line in phrases(text)}
    if set(online_index) != set(range(1, 101)):
        raise ValueError("Expected all 100 parts in the Wikisource revision")

    if not corpus.is_dir():
        raise ValueError(f"Missing Turkish corpus: {corpus}")
    corpus_index = {}
    for path in sorted(corpus.rglob("*.md")):
        for number, source_line in enumerate(path.read_text().splitlines(), 1):
            for chunk in CAP.split(html.unescape(source_line)):
                for text in ARABIC_CHUNK.findall(chunk):
                    for line in phrases(text):
                        key = skeleton(line)
                        if len(key) >= 4:
                            variants = corpus_index.setdefault(key, {})
                            variants.setdefault(vocalized(line), {
                                "text": line, "source": str(path.relative_to(corpus)),
                                "line": number, "kind": "corpus",
                            })
    return corpus_index, online_index


@dataclass
class ArabicLine:
    y: float
    bbox: pymupdf.Rect
    key: str
    refrain: bool


def glyph_rows(page):
    chars = []
    for trace in page.get_texttrace():
        color = trace["color"]
        red = isinstance(color, (list, tuple)) and color[0] > .7 and color[1] < .45
        for code, _, (x, y), bbox in trace["chars"]:
            char = chr(code)
            if y < 490 and (skeleton(char) or char == "\ufffd" and bbox[2] - bbox[0] > 4):
                chars.append((y, x, char, bbox, red))
    rows = []
    for char in sorted(chars):
        if not rows or abs(char[0] - rows[-1][0][0]) > 4:
            rows.append([])
        rows[-1].append(char)
    for row in rows:
        bbox = pymupdf.Rect(row[0][3])
        for char in row:
            bbox |= pymupdf.Rect(char[3])
        # Reverse the visual order before expanding ligatures and removing marks.
        key = "".join(skeleton(c[2]) or c[2] for c in sorted(row, key=lambda c: -c[1]))
        yield ArabicLine(row[0][0], bbox, key, sum(c[4] for c in row) > len(row) / 2)


def crop(page, rect, output_dir, name):
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(4, 4), clip=rect)
    (output_dir / name).write_bytes(pixmap.tobytes("jpeg", jpg_quality=90))
    return {"image": name, "imageSize": [pixmap.width, pixmap.height]}


def scanned_boxes(page):
    # Red-ink Arabic refrains identify both part ends on these five raster pages.
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2))
    samples = pixmap.samples
    rows = []
    for y in range(50, 975):
        red = 0
        for x in range(100, 585):
            i = (y * pixmap.width + x) * 3
            r, g, b = samples[i:i+3]
            red += r > 140 and g < r * .64 and b < r * .65
        if red > 16:
            rows.append(y / 2)
    clusters = []
    for y in rows:
        if not clusters or y - clusters[-1][-1] > 10:
            clusters.append([])
        clusters[-1].append(y)
    if len(clusters) != 2:
        raise ValueError(f"Could not locate two scanned refrains on PDF page {page.number + 1}")
    ends = [max(group) + 6 for group in clusters]
    return [pymupdf.Rect(49, start, 296, end)
            for start, end in zip([20, ends[0]], ends)]


def line_boundaries(page, rows):
    """Cut between the rendered glyphs, including marks above a line's baseline."""
    density = 3
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(density, density),
                            clip=pymupdf.Rect(55, 0, 290, 490))
    samples = pixmap.samples
    stride = pixmap.stride
    ink = [
        sum(pixel < 158 for pixel in samples[y * stride + 1:(y + 1) * stride:3])
        for y in range(pixmap.height)
    ]
    boundaries = [max(14, rows[0].y - 15)]
    for previous, following in zip(rows, rows[1:]):
        expected = (previous.y + (following.y - previous.y) * .22) * density
        candidates = range(round((previous.y - 1) * density),
                           round((following.y - 3) * density))
        cut = min(candidates, key=lambda y: (ink[y], abs(y - expected)))
        boundaries.append(cut / density)
    boundaries.append(min(490, rows[-1].y + 9))
    return boundaries


def arabic_parts(page, first, section_pair, target, corpus, online, provenance, upgrades):
    folio = page.number
    if first >= 91:
        for section, rect in zip(section_pair, scanned_boxes(page), strict=True):
            fields = crop(page, rect, target, f"{section['id']}-scan.jpg")
            block = add_block(section, folio, "arabic", text="", unresolved=True, **fields)
            provenance.append({"kind": "image", "block": block["id"], "page": folio,
                               "pdfPage": folio + 1, "bbox": list(rect), "units": 1,
                               "scope": "scanned part", "reason": "source is a raster scan"})
        return
    rows = list(glyph_rows(page))
    ends = [i + 1 for i, line in enumerate(rows)
            if line.refrain and line.key.startswith("سبحانك")]
    if len(ends) != 2 or ends[-1] != len(rows):
        raise ValueError(f"Unexpected Arabic part boundaries on folio {folio}: {ends}/{len(rows)}")
    boundaries = line_boundaries(page, rows)
    for i, section in enumerate(section_pair):
        start = 0 if i == 0 else ends[i - 1]
        end = ends[i]
        pending = []

        def flush():
            if not pending:
                return
            a, b = pending[0], pending[-1]
            rect = pymupdf.Rect(51, boundaries[a], 296, boundaries[b + 1])
            fields = crop(page, rect, target, f"{section['id']}-ar{a-start+1}.jpg")
            block = add_block(section, folio, "arabic", text="", unresolved=True, **fields)
            provenance.append({"kind": "image", "block": block["id"], "page": folio,
                               "pdfPage": folio + 1, "bbox": list(rect), "units": len(pending)})
            upgrades[block["id"]] = (rows, boundaries, tuple(pending))
            pending.clear()

        for j in range(start, end):
            key = rows[j].key
            match = next(matched_sources(first + i, {key}, corpus, online), None)
            if match and not rows[j].refrain:
                flush()
                block = add_block(section, folio, "arabic", text=match["text"])
                provenance.append({**match, "block": block["id"], "page": folio,
                                   "pdfPage": folio + 1, "skeleton": key,
                                   "bbox": list(rows[j].bbox), "units": 1})
                upgrades[block["id"]] = (rows, boundaries, (j,))
            else:
                pending.append(j)
        flush()



def upgrade_arabic(sections, provenance, upgrades, doc, target, arial, corpus, online):
    """Replace old Arabic slots in place. Split mixed slots with child IDs."""
    decoder = EditionGlyphs(doc, arial)
    by_block = {entry["block"]: entry for entry in provenance}
    attempts = []
    last_page = None
    for section in sections:
        replacement = []
        part = int(section["id"][1:]) if section["id"].startswith("s") else 0
        for block in section["blocks"]:
            entry = by_block.get(block["id"])
            if block["id"] not in upgrades:
                replacement.append(block)
                continue
            page = doc[entry["pdfPage"] - 1]
            rows, bounds, indices = upgrades[block["id"]]
            if last_page != page.number:
                candidates = decoder.candidates(page, rows)
                last_page = page.number
            recognized = []
            for index in indices:
                line, reason = candidates[index]
                clip = pymupdf.Rect(47, bounds[index], 306, bounds[index + 1])
                if line:
                    clip = line.ink + (-2, -1, 2, 1)
                record = {"pdfPage": entry["pdfPage"], "bbox": list(clip), "anchor": block["id"],
                          "row": index + 1, "refrain": part <= 100 and rows[index].refrain and rows[index].key.startswith("سبحانك")}
                if line:
                    record.update(editionText=line.text, observedGlyphs=line.observed,
                                  expectedGlyphs=line.expected)
                    if line.lam_alef_marks:
                        record["plainLamAlefMarks"] = line.lam_alef_marks
                checks = cross_checks(part, rows[index].key, line, corpus, online)
                if checks:
                    record["crossChecks"] = checks
                if not reason and any(check.get("vowelConflict") for check in checks):
                    if is_reviewed_pdf_row(record):
                        record["pdfVisualReview"] = "matched"
                    else:
                        reason = "cross-source letter or explicit vowel conflict"
                if reason:
                    record["reason"] = reason
                recognized.append((index, record, line.text.translate(DISPLAY_ARABIC) if not reason else None))
                attempts.append(record)

            if entry.get("scope") == "supplication" and any(
                    text is None for _, _, text in recognized):
                for _, record, _ in recognized:
                    record.setdefault("reason", "supplication retained intact after a line failed")
                replacement.append(block)
                continue
            del by_block[block["id"]]
            groups = []
            for index, record, text in recognized:
                if (groups and text is None and groups[-1][0][2] is None
                        and f"{block['id']}-r{index + 1}" not in LEGACY_CHILD_BLOCKS):
                    groups[-1].append((index, record, text))
                else:
                    groups.append([(index, record, text)])
            for group_index, group in enumerate(groups):
                block_id = block["id"] if not group_index else f"{block['id']}-r{group[0][0] + 1}"
                index, record, text = group[0]
                new_block = {"id": block_id, "type": "arabic", "page": block["page"]}
                new_entry = {"block": block_id, "page": block["page"], "pdfPage": entry["pdfPage"],
                             "units": len(group)}
                if text is None:
                    last = group[-1][0]
                    clip = pymupdf.Rect(47, bounds[index], 306, bounds[last + 1])
                    name = f"{block_id}.jpg"
                    if original_image := block.get("image"):
                        original = pymupdf.Rect(entry["bbox"])
                        clip.x0, clip.x1 = original.x0, original.x1
                        if index == indices[0] and last == indices[-1]:
                            clip = original
                        if not group_index:
                            name = original_image
                    new_block.update(text="", unresolved=True, **crop(page, clip, target, name))
                    new_entry.update(kind="image", bbox=list(clip))
                else:
                    new_block["text"] = text
                    new_entry.update(kind="pdf-glyphs", bbox=record["bbox"], text=text,
                                     skeleton=skeleton(text), row=index + 1)
                    record["block"] = block_id
                replacement.append(new_block)
                by_block[block_id] = new_entry
        section["blocks"] = replacement
    provenance[:] = [by_block[block["id"]] for section in sections
                     for block in section["blocks"] if block["id"] in by_block]
    reviewed = {(row["pdfPage"], row["row"]) for row in attempts if row.get("pdfVisualReview")}
    if reviewed != PDF_VISUAL_MATCHES.keys():
        raise ValueError("The PDF glyph rows differ from the pinned visual review")
    return attempts


def spanish(text):
    # Calibri glyph Ɵ represents the visible "ti" ligature in this PDF.
    return ud.normalize("NFKC", text).replace("Ɵ", "ti").strip()


def spanish_lines(page):
    return [text for line in page_lines(page)
            if (text := spanish("".join(s["text"] for s in line["spans"]
                                        if s["font"] != "ArialMT")))]


def spanish_parts(lines, first, section_pair, folio):
    parts = []
    paragraphs = []
    invocation = 0
    end = False
    for text in lines:
        if end and (not paragraphs or not text.startswith("protección")):
            parts.append(paragraphs)
            end, invocation, paragraphs = False, 0, []
        if match := REFRAIN.match(text):
            number = int(match[1])
            if invocation == 0 or number != first + len(parts):
                raise ValueError(f"Unexpected refrain {text} on folio {folio}")
            paragraphs.append(text)
            end = True
        elif match := NUMBER.match(text):
            number = int(match[1])
            if number != invocation + 1:
                raise ValueError(f"Unexpected invocation {text} on folio {folio}")
            invocation = number
            paragraphs.append(text)
        elif invocation:
            paragraphs[-1] += " " + text
        else:
            paragraphs.append(text)
    if not end:
        raise ValueError(f"Missing last refrain on folio {folio}")
    parts.append(paragraphs)
    for section, paragraphs in zip(section_pair, parts, strict=True):
        for text in paragraphs:
            add_block(section, folio, "paragraph", spans=text_spans(text))


def build(pdf, output_dir, corpus_root=CORPUS, online_path=ONLINE, scan_path=SCAN, arial=DEFAULT_ARIAL):
    corpus, online = sources(corpus_root, online_path)
    scan_bytes = scan_path.read_bytes()
    if hashlib.sha256(scan_bytes).hexdigest() != SCAN_HASH:
        raise ValueError("Unexpected checked scan transcription SHA-256")
    scan = json.loads(scan_bytes)
    if set(scan) != {"93", "95", "97", "99", "101"}:
        raise ValueError("Expected five checked Spanish scan transcriptions")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / BOOK_ID
    target.mkdir(exist_ok=True)
    sections, provenance, upgrades = [], [], {}
    with pinned_pdf(pdf, SHA256) as doc:
        if len(doc) != 106:
            raise ValueError("Expected 106 source pages")
        cover = {"id": "portada", "title": TITLE, "blocks": []}
        sections.append(cover)
        title, subtitle = spanish_lines(doc[0])
        add_block(cover, 1, "heading", level=1, text=title)
        add_block(cover, 1, "paragraph", spans=text_spans(subtitle))
        for number in range(1, 101, 2):
            pair = []
            for part in (number, number + 1):
                section = {"id": f"s{part}", "title": f"Parte {part}", "blocks": []}
                add_block(section, number, "heading", level=1, text=section["title"])
                pair.append(section)
            arabic_parts(doc[number], number, pair, target, corpus, online, provenance, upgrades)
            translation = doc[number + 1]
            lines = scan.get(str(translation.number + 1)) or spanish_lines(translation)
            spanish_parts(lines, number, pair, translation.number)
            sections.extend(pair)
        for arabic_page, title in [(102, "Súplica"), (104, "Súplica final")]:
            section = {"id": f"s{len(sections)}", "title": title, "blocks": []}
            folio = arabic_page - 1
            add_block(section, folio, "heading", level=1, text=title)
            rect = pymupdf.Rect(47 if arabic_page == 102 else 52, 23, 301, 488 if arabic_page == 102 else 450)
            fields = crop(doc[folio], rect, target, f"{section['id']}.jpg")
            block = add_block(section, folio, "arabic", text="", unresolved=True, **fields)
            provenance.append({"kind": "image", "block": block["id"], "page": folio,
                               "pdfPage": arabic_page, "bbox": list(rect), "units": 1,
                               "scope": "supplication"})
            rows = [row for row in glyph_rows(doc[folio]) if rect.y0 <= row.y <= rect.y1]
            boundaries = line_boundaries(doc[folio], rows)
            upgrades[block["id"]] = (rows, boundaries, tuple(range(len(rows))))
            for line in spanish_lines(doc[arabic_page]):
                add_block(section, arabic_page, "paragraph", spans=text_spans(line))
            sections.append(section)
        attempts = upgrade_arabic(sections, provenance, upgrades, doc, target, arial, corpus, online)
    book = {"id": BOOK_ID, "title": TITLE, "author": "", "credits": [], "sections": sections}
    (output_dir / f"{BOOK_ID}.json").write_bytes(json_bytes(book))
    (target / "provenance.json").write_bytes(json_bytes(provenance))
    (target / "glyph-verification.json").write_bytes(json_bytes(attempts))
    referenced = {block["image"] for section in sections for block in section["blocks"] if "image" in block}
    for file in target.glob("*.jpg"):
        if file.name not in referenced and re.fullmatch(r"s\d+(?:-ar\d+|-scan|-b\d+(?:-r\d+)?)?\.jpg", file.name):
            file.unlink()
    return book, provenance


def counts(provenance):
    totals = Counter()
    for line in provenance:
        totals[line["kind"]] += line["units"]
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, nargs="?", default=PDF)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "assets/books")
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    parser.add_argument("--online-source", type=Path, default=ONLINE)
    parser.add_argument("--scan", type=Path, default=SCAN)
    parser.add_argument("--arial", type=Path, default=DEFAULT_ARIAL)
    args = parser.parse_args()
    _, provenance = build(args.pdf, args.output_dir, args.corpus, args.online_source, args.scan, args.arial)
    print(f"100 numbered parts; {dict(counts(provenance))}")


if __name__ == "__main__":
    main()
