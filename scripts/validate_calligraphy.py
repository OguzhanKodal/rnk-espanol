#!/usr/bin/env python3
"""Rebuild the calligraphy book and compare its verse data and JPEG assets."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from convert_calligraphy import BOOK_ID, PDF, ROOT, build, yasin, QURAN, TANZIL


def validate(pdf, books):
    with TemporaryDirectory() as directory:
        rebuilt = Path(directory)
        book, total = build(pdf, rebuilt)
        files = [Path(f"{BOOK_ID}.json")]
        sura, prayer = book["sections"]
        bismillah, verses = yasin(QURAN, TANZIL)
        if bismillah != sura["blocks"][0]["text"] or verses != [
                (block["verse"], block["text"]) for block in sura["blocks"][1:]]:
            raise ValueError("Calligraphy Yasin text differs from Tanzil")
        pages = prayer["blocks"]
        if [(page["type"], page["page"]) for page in pages] != [
                ("pageImage", n) for n in range(9, 62)]:
            raise ValueError("Calligraphy fallback page sequence differs from the source")
        files.extend(Path(BOOK_ID) / page["image"] for page in pages)
        if {image.name for image in (books / BOOK_ID).glob("*.jpg")} != {
                page["image"] for page in pages}:
            raise ValueError("Unexpected calligraphy JPEGs in the bundle")
        for relative in files:
            if (rebuilt / relative).read_bytes() != (books / relative).read_bytes():
                raise ValueError(f"Calligraphy rebuild differs: {relative}")
    if total > 15_000_000:
        raise ValueError("Scanned assets exceed 15 MB")
    print(f"PASS: calligraphy rebuild byte-identical; {len(pages)} fallback pages, 83 Tanzil verses, "
          f"{total / 1_000_000:.2f} MB of JPEGs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=PDF)
    parser.add_argument("--books", type=Path, default=ROOT / "assets/books")
    args = parser.parse_args()
    validate(args.pdf, args.books)
