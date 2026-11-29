#!/usr/bin/env python3
"""Recheck the calligraphy collation and reproduce the text and image assets."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from convert_calligraphy import (
    BOOK_ID, BOOKS, CORPUS, PDF, QURAN, REVIEW, TANZIL, build, load_edition,
    load_review, skeleton, yasin,
)


def exact_excerpt(corpus, reference):
    # Index the source line directly. Any normalization would hide changes in
    # combining-mark order, especially when two marks are canonically equivalent.
    path = corpus / reference["source"]
    lines = path.read_text(encoding="utf-8").splitlines()
    line = reference["line"]
    start, end = reference["columns"]
    if not 1 <= line <= len(lines) or not 0 <= start < end <= len(lines[line - 1]):
        raise ValueError(f"Invalid corpus span: {path}:{line}")
    text = lines[line - 1][start:end]
    if hashlib.sha256(text.encode()).hexdigest() != reference["sha256"]:
        raise ValueError(f"Invalid corpus code points: {path}:{line}")
    return text


def validate_refrains(audit, provenance, corpus):
    if provenance.keys() != audit["parts"].keys():
        raise ValueError("Missing a calligraphy refrain audit entry")
    sources = audit["refrainSources"]
    prefix = exact_excerpt(corpus, sources["prefix"])
    endings = {appeal: exact_excerpt(corpus, ref) for appeal, ref in sources["endings"].items()}
    for part, reviewed in audit["parts"].items():
        entry = provenance[part]
        appeal = reviewed["refrainAppeal"]
        reference = {"prefix": sources["prefix"], "ending": sources["endings"][appeal]} if appeal else None
        text = f"{prefix} {endings[appeal]}" if appeal else None
        expected = {"pdfPage": reviewed["fragments"][-1]["page"], "appeal": appeal,
                    "corpus": reference, "text": text}
        if entry != expected:
            raise ValueError(f"Invalid corpus refrain provenance for part {part}")


def validate_invocation(block, entry, selection, corpus, sources, proofs):
    quote = exact_excerpt(corpus, selection["corpus"])
    text = block["text"]
    if (entry["corpus"] != selection["corpus"]
            or list(map(skeleton, text.split())) != selection["scanWordSkeleton"]):
        raise ValueError(f"Invocation differs from the scan review at {block['id']}")
    splice = "insertAtToken" in selection
    kind = "verified-token-splice" if splice else "corpus-invocation"
    if entry["kind"] != kind:
        raise ValueError(f"Unexpected invocation provenance kind at {block['id']}")
    if not splice:
        if text != quote:
            raise ValueError(f"Invocation differs from the exact corpus quote at {block['id']}")
        return
    edition_id = selection["editionBlock"]
    proof = proofs[edition_id]
    edition_words = sources[edition_id]["text"].split(" ")
    index = selection["insertAtToken"]
    expected_refs = [{"editionBlock": edition_id, "editionPdfPage": proof["pdfPage"],
                      "editionRow": proof["row"], "tokenIndex": i}
                     for i in range(len(edition_words))]
    expected_refs.insert(index, {"corpus": selection["corpus"]})
    if (entry["tokens"] != expected_refs or len(quote.split()) != 1
            or text.split(" ") != [*edition_words[:index], quote, *edition_words[index:]]):
        raise ValueError(f"Verified token splice differs at {block['id']}")


def validate(pdf, books, edition_books=BOOKS, review=REVIEW, corpus=CORPUS):
    audit = load_review(review)
    edition, proofs = load_edition(edition_books)
    sources = {block["id"]: block for section in edition for block in section["blocks"]}
    with TemporaryDirectory() as directory:
        rebuilt = Path(directory)
        _, total = build(pdf, rebuilt, edition_books=edition_books, review=review, corpus=corpus)
        files = [Path(f"{BOOK_ID}.json"), Path(BOOK_ID) / "provenance.json"]
        provenance = json.loads((books / files[-1]).read_bytes())
        validate_refrains(audit, provenance["refrains"], corpus)
        inventory = provenance["blocks"]
        book = json.loads((books / files[0]).read_bytes())
        sura, prayer = book["sections"]
        bismillah, verses = yasin(QURAN, TANZIL)
        if bismillah != sura["blocks"][0]["text"] or verses != [
                (block["verse"], block["text"]) for block in sura["blocks"][1:]]:
            raise ValueError("Calligraphy Yasin text differs from Tanzil")

        seen_pages = set()
        kinds = {}
        refrains = Counter()
        invocations = Counter()
        ids = set()
        images = set()
        for block, entry in zip(prayer["blocks"], inventory, strict=True):
            page, part = entry["pdfPage"], entry["part"]
            if (block["id"] in ids or block["id"] != entry["block"] or block["page"] != page):
                raise ValueError("Calligraphy block IDs or provenance order differ")
            ids.add(block["id"])
            if page not in seen_pages:
                if block["id"] != f"yawshan-b{page - 8}":
                    raise ValueError(f"Previous page anchor absent on page {page}")
                seen_pages.add(page)
            if page in (9, 10):
                if block["type"] != "pageImage" or part is not None:
                    raise ValueError("Calligraphy title and introduction must retain their scans")
            elif block["type"] != "arabic" or part is None:
                raise ValueError("Unexpected label or non-Arabic block in the calligraphy")

            kind = entry["kind"]
            kinds.setdefault(part, set()).add(kind)
            if kind == "image":
                images.add(block["image"])
                if block["image"] != entry["image"] or block.get("text") or not entry["reasons"]:
                    raise ValueError(f"Missing calligraphy image provenance at {block['id']}")
                if part is not None:
                    reviewed = audit["closing"] if part == "closing" else audit["parts"][str(part)]
                    if not any(page == f["page"] and entry["bbox"] == f["bbox"]
                               for f in reviewed["fragments"]):
                        raise ValueError(f"Crop exceeds the reviewed calligraphy region at {block['id']}")
            elif kind == "corpus-refrain":
                expected = provenance["refrains"][str(part)]
                if (entry["corpus"] != expected["corpus"] or block["text"] != expected["text"]
                        or page != expected["pdfPage"]):
                    raise ValueError(f"Refrain differs from exact corpus code points at {block['id']}")
                refrains[part] += 1
            elif kind in {"corpus-invocation", "verified-token-splice"}:
                number = str(entry["invocation"])
                selection = audit["parts"][str(part)]["invocationSources"][number]
                validate_invocation(block, entry, selection, corpus, sources, proofs)
                invocations[part, number] += 1
            elif kind == "edition-glyphs":
                edition_id = entry["editionBlock"]
                row = proofs[edition_id]
                if ((entry["editionPdfPage"], entry["editionRow"]) != (row["pdfPage"], row["row"])
                        or row["refrain"] or block["text"] != sources[edition_id]["text"]):
                    raise ValueError(f"Invalid verified edition row at {block['id']}")
            else:
                raise ValueError(f"Unknown calligraphy provenance kind at {block['id']}")

        if seen_pages != set(range(9, 62)) or set(kinds) != {None, *range(1, 101), "closing"}:
            raise ValueError("Missing calligraphy part, closing or legacy page anchor")
        expected_invocations = Counter()
        for key, part in audit["parts"].items():
            number = int(key)
            must_crop = bool(part["fallbackReasons"] or not part["refrainAppeal"])
            expected = {"image"} if must_crop else {"edition-glyphs", "corpus-refrain"}
            if not must_crop:
                for invocation, selection in part["invocationSources"].items():
                    expected.add("verified-token-splice" if "insertAtToken" in selection else "corpus-invocation")
                    expected_invocations[number, invocation] += 1
            if kinds[number] != expected or refrains[number] != int(not must_crop):
                raise ValueError(f"Unverified or mixed content in calligraphy part {key}")
        if invocations != expected_invocations:
            raise ValueError("Rendered corpus invocations differ from the visual review")
        closing = audit["closing"]
        expected = {"image"} if closing["differences"] or closing["editionSkeletonSha256"] is None else {"edition-glyphs"}
        if kinds["closing"] != expected:
            raise ValueError("The closing supplication must remain intact")

        files.extend(Path(BOOK_ID) / name for name in sorted(images))
        if {image.name for image in (books / BOOK_ID).glob("*.jpg")} != images:
            raise ValueError("Unexpected calligraphy JPEGs in the bundle")
        for relative in files:
            if (rebuilt / relative).read_bytes() != (books / relative).read_bytes():
                raise ValueError(f"Calligraphy rebuild differs: {relative}")
    if total > 15_000_000:
        raise ValueError("Scanned assets exceed 15 MB")
    print(f"PASS: calligraphy rebuild byte-identical; 83 Tanzil verses, {len(refrains)} text parts, "
          f"{100 - len(refrains)} image parts, {len(images)} JPEGs ({total / 1_000_000:.2f} MB)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=PDF)
    parser.add_argument("--books", type=Path, default=BOOKS)
    parser.add_argument("--edition-books", type=Path)
    parser.add_argument("--review", type=Path, default=REVIEW)
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    args = parser.parse_args()
    validate(args.pdf, args.books, args.edition_books or args.books, args.review, args.corpus)
