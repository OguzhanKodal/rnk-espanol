#!/usr/bin/env python3
"""Build the calligraphy reader from checked Tanzil verses and original scans."""
import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

import pymupdf

from convert_meal import ROOT, NUMBER, add_block, json_bytes, pinned_pdf
from convert_yawshan import (
    BOOK_ID as EDITION_ID, SHA256 as EDITION_SHA256, CORPUS, DISPLAY_ARABIC,
    is_reviewed_pdf_row, skeleton,
)

PDF = Path.home() / "Desktop/kitaplar/cevsen.pdf"
SHA256 = "7392333fc96c23e8de1e135c269293d2f55de5194f04a7433372d0db4b235ac6"
BOOK_ID = "yasin-yawshan-caligrafia"
TITLE = "Yasin y Yawshan al-Kabir (caligrafía)"
BOOKS = ROOT / "assets/books"
REVIEW = ROOT / "scripts/arabic_overrides_calligraphy_review.json"
REVIEW_SHA256 = "e3ce8cd8afba5678b0161f06c0164b16fe43a812335f0453cd63e12fd2d535c3"
IMAGE_NAME = re.compile(r"(?:page-\d{3}|part-\d{3}-p\d{3}|closing-p\d{3})\.jpg")
QURAN = ROOT / "assets/quran/quran.json"
TANZIL = ROOT / "data-src/quran/tanzil-uthmani.txt"
# A verse split across two pages is attached to the page where it starts.
VERSE_ENDS = (9, 19, 30, 40, 50, 62, 72, 83)


def yasin(quran, tanzil):
    data = json.loads(quran.read_bytes())
    pinned = [line.split("|", 2) for line in tanzil.read_text().splitlines()
              if line.startswith("36|")]
    verses = [(int(number), text) for _, number, text in pinned]
    bismillah = data["bismillahVariants"].get("36", data["bismillah"])
    app_verses = data["verses"][35]
    if ([number for number, _ in verses] != list(range(1, 84))
            or [text for _, text in verses] != [f"{bismillah} {app_verses[0]}", *app_verses[1:]]):
        raise ValueError("Quran app data does not agree with the 83 pinned Tanzil verses")
    return bismillah, list(enumerate(app_verses, 1))


def arabic_blocks(sections):
    return [block for section in sections for block in section["blocks"]
            if block["type"] == "arabic"]


def edition_fingerprint(blocks):
    words = [" ".join(skeleton(word) for word in block["text"].split()) for block in blocks]
    return hashlib.sha256("\n".join(words).encode()).hexdigest()


def load_review(review):
    raw = review.read_bytes()
    if hashlib.sha256(raw).hexdigest() != REVIEW_SHA256:
        raise ValueError("Calligraphy visual review differs from the pinned record")
    data = json.loads(raw)
    if (data["scanPdfSha256"] != SHA256 or data["editionPdfSha256"] != EDITION_SHA256
            or list(data["parts"]) != list(map(str, range(1, 101)))):
        raise ValueError("Calligraphy review source or part sequence differs")
    return data


def load_edition(books):
    sections = json.loads((books / f"{EDITION_ID}.json").read_bytes())["sections"]
    if [section["id"] for section in sections[1:]] != [f"s{i}" for i in range(1, 103)]:
        raise ValueError("Unexpected Spanish edition section sequence")
    proofs = json.loads((books / EDITION_ID / "glyph-verification.json").read_bytes())
    accepted = {row["block"]: row for row in proofs if "block" in row}
    for block in arabic_blocks(sections):
        if not block["text"]:
            continue
        row = accepted[block["id"]]
        if (block["text"] != row["editionText"].translate(DISPLAY_ARABIC)
                or not row["observedGlyphs"] or row["observedGlyphs"] != row["expectedGlyphs"]
                or (any(check.get("vowelConflict") for check in row.get("crossChecks", []))
                    and (row.get("pdfVisualReview") != "matched" or not is_reviewed_pdf_row(row)))
                or "reason" in row):
            raise ValueError(f"Missing valid edition glyph proof for {block['id']}")
    return sections, accepted


@lru_cache(maxsize=8)
def source_lines(path):
    return path.read_text(encoding="utf-8").splitlines()


def corpus_excerpt(corpus, reference):
    """Read the exact Unicode span selected during the scan comparison."""
    path = corpus / reference["source"]
    if not path.resolve().is_relative_to(corpus.resolve()):
        raise ValueError(f"Corpus reference escapes the corpus directory: {path}")
    line = source_lines(path)[reference["line"] - 1]
    start, end = reference["columns"]
    text = line[start:end]
    if not 0 <= start < end <= len(line) or hashlib.sha256(text.encode()).hexdigest() != reference["sha256"]:
        raise ValueError(f"Corpus quote changed: {path}:{reference['line']}")
    return text


def refrain_reference(audit, part):
    sources = audit["refrainSources"]
    appeal = part["refrainAppeal"]
    return {"prefix": sources["prefix"], "ending": sources["endings"][appeal]}


def corpus_refrain(corpus, reference):
    return corpus_excerpt(corpus, reference["prefix"]) + " " + corpus_excerpt(corpus, reference["ending"])


def invocation_text(corpus, selection, source):
    if selection["editionBlock"] != source["id"]:
        raise ValueError(f"Reviewed invocation moved from {selection['editionBlock']}")
    quote = corpus_excerpt(corpus, selection["corpus"])
    if "insertAtToken" in selection:
        words = source["text"].split(" ")
        index = selection["insertAtToken"]
        if not source["text"] or not 0 <= index <= len(words) or len(quote.split()) != 1:
            raise ValueError(f"Invalid verified token splice at {source['id']}")
        text = " ".join([*words[:index], quote, *words[index:]])
    else:
        text = quote
    if [skeleton(word) for word in text.split()] != selection["scanWordSkeleton"]:
        raise ValueError(f"Source words differ from the visual collation at {source['id']}")
    return text


def part_rows(section, review):
    count = review["invocationCount"]
    blocks = arabic_blocks([section])
    paragraphs = ["".join(span["text"] for span in b["spans"])
                  for b in section["blocks"] if b["type"] == "paragraph"]
    numbers = [int(match[1]) for line in paragraphs if (match := NUMBER.match(line))]
    if numbers != [*range(1, count + 1), int(section["id"][1:])]:
        raise ValueError(f"Calligraphy invocation count differs for {section['id']}")
    if edition_fingerprint(blocks) != review["editionSkeletonSha256"]:
        raise ValueError(f"Edition differs from visual collation for {section['id']}")
    return blocks


def build(pdf, output_dir, quran=QURAN, tanzil=TANZIL, edition_books=BOOKS, review=REVIEW, corpus=CORPUS):
    bismillah, verses = yasin(quran, tanzil)
    audit = load_review(review)
    edition, proofs = load_edition(edition_books)
    target = output_dir / BOOK_ID
    target.mkdir(parents=True, exist_ok=True)
    sura = {"id": "yasin", "title": "Yasin", "blocks": []}
    prayer = {"id": "yawshan", "title": "Yawshan al-Kabir", "blocks": []}
    add_block(sura, 1, "arabic", text=bismillah)
    for verse, text in verses:
        page = next(page for page, end in enumerate(VERSE_ENDS, 1) if verse <= end)
        add_block(sura, page, "arabic", text=text, verse=verse)

    total = 0
    retained = set()
    page_rows = Counter()
    provenance = []
    refrain_provenance = {}
    expanded_slots = {}
    legacy_crops = {int(number) for number, part in audit["parts"].items() if part["legacyCrop"]}

    def append(page, kind, part, **fields):
        legacy = f"yawshan-b{page - 8}"
        slot = (part, page)
        if slot in expanded_slots:
            anchor, count = expanded_slots[slot]
            count += 1
            block_id = f"{anchor}-t{count}"
            expanded_slots[slot] = (anchor, count)
        else:
            page_rows[page] += 1
            block_id = legacy if page_rows[page] == 1 else f"{legacy}-r{page_rows[page]}"
            if part in legacy_crops:
                expanded_slots[slot] = (block_id, 1)
        prayer["blocks"].append({"id": block_id, "type": kind, "page": page, **fields})
        entry = {"block": block_id, "pdfPage": page, "part": part}
        provenance.append(entry)
        return entry

    def save_image(page, bbox, filename, part, reasons, full_page=False):
        nonlocal total
        source = doc[page - 1]
        rect = pymupdf.Rect(bbox)
        if not source.rect.contains(rect) or rect.is_empty:
            raise ValueError(f"Invalid calligraphy crop on PDF page {page}: {bbox}")
        pixmap = source.get_pixmap(dpi=300, clip=None if full_page else rect)
        jpeg = pixmap.tobytes("jpeg", jpg_quality=85)
        (target / filename).write_bytes(jpeg)
        retained.add(filename)
        total += len(jpeg)
        fields = {"image": filename, "imageSize": [pixmap.width, pixmap.height]}
        if not full_page:
            fields.update(text="", unresolved=True)
        entry = append(page, "pageImage" if full_page else "arabic", part, **fields)
        entry.update(kind="image", bbox=list(rect), image=filename, reasons=reasons)

    def emit_edition(page, part, source):
        entry = append(page, "arabic", part, text=source["text"])
        row = proofs[source["id"]]
        entry.update(kind="edition-glyphs", editionBlock=source["id"],
                     editionPdfPage=row["pdfPage"], editionRow=row["row"])

    def emit_invocation(page, part, number, selection, source):
        text = invocation_text(corpus, selection, source)
        entry = append(page, "arabic", part, text=text)
        entry.update(kind="corpus-invocation", invocation=number, corpus=selection["corpus"])
        if "insertAtToken" in selection:
            row = proofs[source["id"]]
            index = selection["insertAtToken"]
            tokens = [{"editionBlock": source["id"], "editionPdfPage": row["pdfPage"],
                       "editionRow": row["row"], "tokenIndex": i}
                      for i in range(len(source["text"].split(" ")))]
            tokens.insert(index, {"corpus": selection["corpus"]})
            entry.update(kind="verified-token-splice", tokens=tokens)

    with pinned_pdf(pdf, SHA256) as doc:
        if len(doc) != 61:
            raise ValueError("Expected 61 scanned pages")
        for page, reason in [(9, "title"), (10, "Ottoman Turkish introduction")]:
            save_image(page, doc[page - 1].rect, f"page-{page:03d}.jpg", None, [reason], True)
        for number, reviewed in audit["parts"].items():
            part = int(number)
            blocks = part_rows(edition[part], reviewed)
            fragments = reviewed["fragments"]
            count = reviewed["invocationCount"]
            through = [f["throughInvocation"] for f in fragments]
            if through != sorted(set(through)) and not (len(through) == 2 and through == [count, count]):
                raise ValueError(f"Unordered scan invocation ranges in part {part}")
            if through[-1] != count:
                raise ValueError(f"Incomplete scan invocation ranges in part {part}")
            reference = refrain_reference(audit, reviewed) if reviewed["refrainAppeal"] else None
            refrain = corpus_refrain(corpus, reference) if reference else None
            refrain_provenance[number] = {
                "pdfPage": fragments[-1]["page"], "appeal": reviewed["refrainAppeal"],
                "corpus": reference, "text": refrain,
            }
            reasons = reviewed["fallbackReasons"]
            if not refrain:
                reasons = [*reasons, "no reviewed corpus refrain ending matches the scan"]
            if reasons:
                for fragment in fragments:
                    page = fragment["page"]
                    save_image(page, fragment["bbox"], f"part-{part:03d}-p{page:03d}.jpg",
                               part, reasons)
                continue
            intro_count = len(blocks) - count - 1
            if intro_count < 0 or not proofs[blocks[-1]["id"]]["refrain"]:
                raise ValueError(f"Verified edition rows do not align for part {part}")
            cursor = 0
            for fragment in fragments:
                end = intro_count + fragment["throughInvocation"]
                for index in range(cursor, end):
                    source = blocks[index]
                    invocation = index - intro_count + 1
                    selection = reviewed["invocationSources"].get(str(invocation))
                    if selection:
                        emit_invocation(fragment["page"], part, invocation, selection, source)
                    else:
                        emit_edition(fragment["page"], part, source)
                cursor = end
            entry = append(fragments[-1]["page"], "arabic", part, text=refrain)
            entry.update(kind="corpus-refrain", corpus=reference)

        closing = audit["closing"]
        blocks = arabic_blocks(edition[101:103])
        if edition_fingerprint(blocks) != closing["editionSkeletonSha256"]:
            raise ValueError("Edition differs from the closing-supplication collation")
        if closing["differences"] or closing["editionSkeletonSha256"] is None:
            for fragment in closing["fragments"]:
                page = fragment["page"]
                save_image(page, fragment["bbox"], f"closing-p{page:03d}.jpg", "closing",
                           ["closing wording differs" if closing["differences"] else
                            "edition closing contains an unverified crop"])
        else:
            cursor = 0
            for fragment in closing["fragments"]:
                end = fragment["throughEditionRow"]
                for block in blocks[cursor:end]:
                    emit_edition(fragment["page"], "closing", block)
                cursor = end
            if cursor != len(blocks):
                raise ValueError("Incomplete closing-supplication row range")
    if [block["page"] for block in prayer["blocks"]] != sorted(block["page"] for block in prayer["blocks"]):
        raise ValueError("Calligraphy blocks differ from the PDF page sequence")
    if set(page_rows) != set(range(9, 62)):
        raise ValueError("A previous calligraphy page anchor was lost")

    book = {"id": BOOK_ID, "title": TITLE, "author": "", "credits": [],
            "sections": [sura, prayer]}
    (output_dir / f"{BOOK_ID}.json").write_bytes(json_bytes(book))
    (target / "provenance.json").write_bytes(json_bytes({
        "scanPdfSha256": SHA256, "editionPdfSha256": EDITION_SHA256,
        "reviewSha256": REVIEW_SHA256, "refrains": refrain_provenance, "blocks": provenance,
    }))
    for file in target.glob("*.jpg"):
        if file.name not in retained and IMAGE_NAME.fullmatch(file.name):
            file.unlink()
    return book, total

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, nargs="?", default=PDF)
    parser.add_argument("--output-dir", type=Path, default=BOOKS)
    parser.add_argument("--edition-books", type=Path, default=BOOKS)
    parser.add_argument("--review", type=Path, default=REVIEW)
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    args = parser.parse_args()
    book, total = build(args.pdf, args.output_dir, edition_books=args.edition_books,
                        review=args.review, corpus=args.corpus)
    sura, prayer = book["sections"]
    images = sum("image" in block for block in prayer["blocks"])
    print(f"{len(sura['blocks']) - 1} Tanzil verses, {len(prayer['blocks']) - images} Yawshan text blocks, "
          f"{images} images, "
          f"{total / 1_000_000:.2f} MB of JPEGs")


if __name__ == "__main__":
    main()
