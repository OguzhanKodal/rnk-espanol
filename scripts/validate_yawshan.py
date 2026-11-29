#!/usr/bin/env python3
"""Recheck the sourced Arabic and compare the book, provenance and crops."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import json

from convert_yawshan import (
    BOOK_ID, CORPUS, DEFAULT_ARIAL, DISPLAY_ARABIC, LEGACY_CHILD_BLOCKS, NUMBER,
    ONLINE, PDF, REFRAIN, ROOT, SCAN, build, counts, is_reviewed_pdf_row, skeleton, vowel_conflict,
)
from yawshan_glyphs import plain_lam_alef_owner


def validate(pdf, books, corpus, online, scan, arial):
    with TemporaryDirectory() as directory:
        rebuilt = Path(directory)
        book, provenance = build(pdf, rebuilt, corpus, online, scan, arial)
        for path in [rebuilt / f"{BOOK_ID}.json", *(rebuilt / BOOK_ID).iterdir()]:
            relative = path.relative_to(rebuilt)
            if path.read_bytes() != (books / relative).read_bytes():
                raise ValueError(f"Yawshan rebuild differs: {relative}")
        if {p.name for p in (rebuilt / BOOK_ID).glob("*.jpg")} != {
                p.name for p in (books / BOOK_ID).glob("*.jpg")}:
            raise ValueError("Unexpected Yawshan JPEGs in the bundle")
        attempts = json.loads((rebuilt / BOOK_ID / "glyph-verification.json").read_bytes())
    if any(("block" in line) == ("reason" in line) for line in attempts):
        raise ValueError("Each digital row must be accepted or have a rejection reason")
    accepted = {line["block"]: line for line in attempts if "block" in line}
    if len(accepted) != sum("block" in line for line in attempts):
        raise ValueError("Duplicate accepted block in glyph verification")
    parts = book["sections"][1:-2]
    if [s["id"] for s in parts] != [f"s{i}" for i in range(1, 101)]:
        raise ValueError("Incorrect part sequence")
    invocations = 0
    for number, part in enumerate(parts, 1):
        paragraphs = ["".join(s["text"] for s in block["spans"])
                      for block in part["blocks"] if block["type"] == "paragraph"]
        refrain = REFRAIN.match(paragraphs[-1])
        if not refrain or int(refrain[1]) != number:
            raise ValueError(f"Missing numbered refrain in part {number}")
        numbers = [int(match[1]) for text in paragraphs[:-1] if (match := NUMBER.match(text))]
        if not numbers or numbers != list(range(1, len(numbers) + 1)):
            raise ValueError(f"Incorrect invocation sequence in part {number}")
        invocations += len(numbers)
    if invocations != 999:
        raise ValueError(f"Incorrect total of Spanish invocations: {invocations}")
    inventory = {entry["block"]: entry for entry in provenance}
    if not LEGACY_CHILD_BLOCKS <= inventory.keys():
        raise ValueError("An existing Yawshan Arabic child anchor has been lost")
    blocks = [block for section in book["sections"] for block in section["blocks"]
              if block["type"] == "arabic"]
    if len(blocks) != len(inventory) or len(inventory) != len(provenance):
        raise ValueError("Arabic inventory differs from book")
    for block in blocks:
        entry = inventory[block["id"]]
        if entry["kind"] == "image":
            if block["text"] or not block.get("unresolved") or not block.get("image"):
                raise ValueError(f"Invalid image fallback at {block['id']}")
        elif block["text"] != entry["text"] or skeleton(block["text"]) != entry["skeleton"]:
            raise ValueError(f"Unverified Arabic at {block['id']}")
        if entry["kind"] == "pdf-glyphs":
            proof = accepted.pop(block["id"])
            conflict = any(check.get("vowelConflict") for check in proof.get("crossChecks", []))
            if (proof["pdfPage"] != entry["pdfPage"] or proof["bbox"] != entry["bbox"]
                    or proof["row"] != entry["row"]
                    or not proof["observedGlyphs"]
                    or proof["observedGlyphs"] != proof["expectedGlyphs"]
                    or block["text"] != proof["editionText"].translate(DISPLAY_ARABIC)
                    or conflict != (proof.get("pdfVisualReview") == "matched")
                    or conflict and not is_reviewed_pdf_row(proof)):
                raise ValueError(f"Invalid glyph proof at {block['id']}")
    for row in attempts:
        for mark in row.get("plainLamAlefMarks", []):
            if (mark["cid"] not in row["observedGlyphs"]
                    or plain_lam_alef_owner(mark["cid"], mark["mark"], mark["x"], mark["gap"]) != mark["letter"]):
                raise ValueError(f"Invalid lam-alef attachment in PDF p. {row['pdfPage']} row {row['row']}")
        for check in row.get("crossChecks", []):
            if check["status"] == "disagree" and (
                    check["vowelConflict"] != vowel_conflict(check["edition"], check["reference"])):
                raise ValueError("Vocalized cross-check result differs from the reference")
    refrains = [row for row in attempts if row["refrain"]]
    if len(refrains) != 90 or any("block" not in row for row in refrains):
        raise ValueError("The digital edition must have 90 verified refrain rows")
    if accepted:
        raise ValueError("Accepted lines missing from the book")
    totals = counts(provenance)
    print(f"PASS: Yawshan rebuild byte-identical; 100 parts, {invocations} Spanish invocations; "
          f"Arabic: {totals['pdf-glyphs']} PDF glyphs ({len(attempts) - totals['pdf-glyphs']} "
          f"rejected glyph attempts; {len(refrains)} refrains in text), {totals['corpus']} corpus, {totals['online']} Wikisource, "
          f"{totals['image']} fallback units in "
          f"{sum(p['kind'] == 'image' for p in provenance)} crops")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=PDF)
    parser.add_argument("--books", type=Path, default=ROOT / "assets/books")
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    parser.add_argument("--online-source", type=Path, default=ONLINE)
    parser.add_argument("--scan", type=Path, default=SCAN)
    parser.add_argument("--arial", type=Path, default=DEFAULT_ARIAL)
    args = parser.parse_args()
    validate(args.pdf, args.books, args.corpus, args.online_source, args.scan, args.arial)
