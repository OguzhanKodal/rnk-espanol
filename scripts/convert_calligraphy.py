#!/usr/bin/env python3
"""Build the calligraphy reader from checked Tanzil verses and original scans."""
import argparse
import json
from pathlib import Path
import re

from convert_meal import ROOT, add_block, json_bytes, pinned_pdf

PDF = Path.home() / "Desktop/kitaplar/cevsen.pdf"
SHA256 = "7392333fc96c23e8de1e135c269293d2f55de5194f04a7433372d0db4b235ac6"
BOOK_ID = "yasin-yawshan-caligrafia"
TITLE = "Yasin y Yawshan al-Kabir (caligrafía)"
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


def build(pdf, output_dir, quran=QURAN, tanzil=TANZIL):
    bismillah, verses = yasin(quran, tanzil)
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
    with pinned_pdf(pdf, SHA256) as doc:
        if len(doc) != 61:
            raise ValueError("Expected 61 scanned pages")
        # All 100 calligraphy refrains differ from the printed edition. Read
        # the original pages, including the title, preface and closing prayer.
        for number in range(9, 62):
            image = f"page-{number:03d}.jpg"
            pixmap = doc[number - 1].get_pixmap(dpi=300)
            jpeg = pixmap.tobytes("jpeg", jpg_quality=85)
            (target / image).write_bytes(jpeg)
            total += len(jpeg)
            retained.add(image)
            add_block(prayer, number, "pageImage", image=image,
                      imageSize=[pixmap.width, pixmap.height])

    book = {"id": BOOK_ID, "title": TITLE, "author": "", "credits": [],
            "sections": [sura, prayer]}
    (output_dir / f"{BOOK_ID}.json").write_bytes(json_bytes(book))
    for file in target.iterdir():
        if re.fullmatch(r"page-\d{3}\.jpg", file.name) and file.name not in retained:
            file.unlink()
    return book, total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, nargs="?", default=PDF)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "assets/books")
    args = parser.parse_args()
    book, total = build(args.pdf, args.output_dir)
    sura, prayer = book["sections"]
    print(f"{len(sura['blocks']) - 1} Tanzil verses, {len(prayer['blocks'])} original pages, "
          f"{total / 1_000_000:.2f} MB of JPEGs")


if __name__ == "__main__":
    main()
