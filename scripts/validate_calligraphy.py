#!/usr/bin/env python3
"""Recheck the calligraphy collation and reproduce the text and image assets."""
import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from convert_calligraphy import BOOK_ID, BOOKS, PDF, QURAN, REVIEW, TANZIL, build, load_edition, load_review, yasin


def validate(pdf, books, edition_books=BOOKS, review=REVIEW):
    audit = load_review(review)
    edition, proofs = load_edition(edition_books)
    sources = {block["id"]: block for section in edition for block in section["blocks"]}
    with TemporaryDirectory() as directory:
        rebuilt = Path(directory)
        book, total = build(pdf, rebuilt, edition_books=edition_books, review=review)
        files = [Path(f"{BOOK_ID}.json"), Path(BOOK_ID) / "provenance.json"]
        inventory = json.loads((rebuilt / files[-1]).read_bytes())["blocks"]
        sura, prayer = book["sections"]
        bismillah, verses = yasin(QURAN, TANZIL)
        if bismillah != sura["blocks"][0]["text"] or verses != [
                (block["verse"], block["text"]) for block in sura["blocks"][1:]]:
            raise ValueError("Calligraphy Yasin text differs from Tanzil")

        seen_pages = set()
        kinds = {}
        refrains = Counter()
        images = set()
        for block, entry in zip(prayer["blocks"], inventory, strict=True):
            page, part = entry["pdfPage"], entry["part"]
            if block["id"] != entry["block"] or block["page"] != page:
                raise ValueError("Calligraphy block/provenance order differs")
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
            else:
                edition_id = entry["editionBlock"]
                row = proofs[edition_id]
                if (entry["editionPdfPage"], entry["editionRow"]) != (row["pdfPage"], row["row"]):
                    raise ValueError(f"Invalid edition row reference at {block['id']}")
                expected = sources[edition_id]["text"]
                if kind == "composed-refrain":
                    if not row["refrain"] or not edition_id.startswith(f"s{part}-"):
                        raise ValueError("Calligraphy refrain must refer to the same part in the edition")
                    token_ref = entry["vocativeEditionBlock"]
                    original_token = sources[token_ref]["text"].split()[0]
                    rendered = block["text"].split()
                    if (token_ref != "s1-b3" or list(map(ord, original_token)) != [0x064A, 0x064E, 0x0627]
                            or rendered[1] != original_token or [rendered[0], *rendered[2:]] != expected.split()
                            or entry["vocativeTokenIndex"] != 0 or entry["insertAfterTokenIndex"] != 0):
                        raise ValueError("Calligraphy refrain differs from the exact edition token splice")
                    refrains[part] += 1
                elif kind != "edition-glyphs" or block["text"] != expected:
                    raise ValueError(f"Calligraphy text differs from the verified edition at {block['id']}")

        if seen_pages != set(range(9, 62)) or set(kinds) != {None, *range(1, 101), "closing"}:
            raise ValueError("Missing calligraphy part, closing or legacy page anchor")
        for key, part in audit["parts"].items():
            kinds_used = kinds[int(key)]
            must_crop = (part["differences"] or part["refrainAppeal"] != "khallisna"
                         or part["editionSkeletonSha256"] is None)
            expected = {"image"} if must_crop else {"edition-glyphs", "composed-refrain"}
            if kinds_used != expected or refrains[int(key)] != int(not must_crop):
                raise ValueError(f"Unverified or mixed content in calligraphy part {key}")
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
    args = parser.parse_args()
    validate(args.pdf, args.books, args.edition_books or args.books, args.review)
