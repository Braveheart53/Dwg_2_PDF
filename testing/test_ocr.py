#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Checks of the text reading: joining, splitting, direction and turning."""
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %%% Revisions
# %%%% 0.1.0: First version, with dwg2pdf 0.7.0.
# %% Imports
import math
import os
import re
import sys

import pymupdf

from where import ROOT, WORK, clean_up    # noqa: E402,F401  (first: sets the paths)
import dwg2pdf as engine
import dwg2pdf_ocr as ocr

RESULTS = {"pass": 0, "fail": 0, "skip": 0}


# %% Helpers
def chk(label: str, good: bool) -> None:
    """Record and print one check."""
    print(("  PASS  " if good else "  FAIL  ") + label)
    RESULTS["pass" if good else "fail"] += 1


def plain(text: str) -> str:
    """Letters and digits only, for comparing."""
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def bar(x0, y0, x1, y1, tile=0, cut=False):
    """A line of lettering from its upright box."""
    return ocr.Line([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], tile, cut)


def scan(name: str, rotate: int = 0, dpi: int = 200):
    """A scanned sheet: lettering as a picture, no text in the file."""
    with pymupdf.open() as doc:
        page = doc.new_page(width=1224, height=792)
        page.draw_rect(pymupdf.Rect(20, 20, 1204, 772), width=2)
        page.insert_text((60, 80), "NOTES UNLESS OTHERWISE SPECIFIED", fontsize=12)
        # Longer than one tile, so it is cut at a border.
        page.insert_text((60, 130), "ALL STRUCTURAL STEEL SHALL CONFORM TO THE "
                         "LATEST EDITION OF THE SPECIFICATION AND SHALL BE "
                         "CLEANED AND PAINTED BEFORE SHIPMENT TO THE SITE",
                         fontsize=12)
        for n, word in enumerate(("DIMENSIONS ARE IN INCHES", "TOLERANCES ON",
                                  "THREE PLACE DECIMAL", "SCALE NONE")):
            page.insert_text((900, 600 + 9 * n), word, fontsize=8)
        page.insert_text((700, 500), "REFLECTOR SUPPORT", fontsize=12, rotate=90)
        page.insert_text((760, 500), "ELEVATION BEARING", fontsize=12, rotate=270)
        pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    path = WORK / (name + ".pdf")
    with pymupdf.open() as doc:
        wide, high = (792, 1224) if rotate in (90, 270) else (1224, 792)
        page = doc.new_page(width=wide, height=high)
        page.insert_image(page.rect, pixmap=pix, rotate=rotate)
        doc.save(path)
    return path


# %% Checks without an engine
def test_lines() -> None:
    """Pieces of one line are joined, neighbours are not."""
    one = ocr.join_lines([bar(100, 10, 500, 40, 0, True),
                          bar(420, 11, 900, 41, 1, True)])
    chk("a line cut at a tile border is one line again",
        len(one) == 1 and abs(one[0].length - 800) < 3)
    two = ocr.join_lines([bar(100, 10, 500, 40, 0), bar(420, 60, 900, 90, 1)])
    chk("two rows stay two rows", len(two) == 2)
    apart = ocr.join_lines([bar(100, 10, 300, 40, 0), bar(420, 10, 900, 40, 1)])
    chk("words with a gap between them are not joined", len(apart) == 2)
    side = ocr.Line([(10, 100), (40, 100), (40, 500), (10, 500)])
    chk("a tall box is lettering on its side", not side.upright)
    lt, rt, _rb, lb = side.corners()
    chk("and is read upwards first",
        rt[1] < lt[1] and lb[0] > lt[0] and abs(math.dist(lt, rt) - 400) < 1)
    lt, rt, _rb, _lb = side.corners(True)
    chk("turned by half it is read downwards", rt[1] > lt[1])


def test_turn_rule() -> None:
    """When a page is called sideways."""
    many = [("LETTERING", 95.0, ())] * 10
    few = [("LETTERING", 95.0, ())] * 3
    need = ocr._turn_needed
    chk("a normal page stays", need(many, few, 0.4, 0.4) == 0)
    chk("lettering that runs up: a quarter turn clockwise",
        need(few, many, 0.4, 0.4) == 90)
    chk("lettering that runs down: the other way",
        need(few, many, 0.4, 0.7) == 270)
    chk("upside down", need(many, few, 0.7, 0.4) == 180)
    chk("half and half stays", need(many, many, 0.7, 0.7) == 0)
    chk("too little lettering to judge", need([], few[:2], 0.4, 0.4) == 0)


# %% Checks with RapidOCR
def test_reading() -> None:
    """A made-up sheet, read as it is and in the three other positions."""
    if "rapidocr" not in ocr.engines_available():
        print("  SKIP  RapidOCR is not installed")
        RESULTS["skip"] += 1
        return
    os.environ["DWG2PDF_OCR_THREADS"] = "1"
    with pymupdf.open(scan("upright")) as doc:
        alone = ocr.read_page(doc[0], "rapidocr", use_gpu=False)
        os.environ["DWG2PDF_OCR_THREADS"] = "4"
        shared = ocr.read_page(doc[0], "rapidocr", use_gpu=False)
    chk("several threads read the same as one",
        sorted(w[0] for w in alone) == sorted(w[0] for w in shared))
    got = [plain(w[0]) for w in alone]
    chk("a line longer than a tile is read in one piece", any(
        "STRUCTURALSTEELSHALLCONFORM" in g and "SHIPMENTTOTHESITE" in g
        for g in got))
    chk("close-set rows are read one by one",
        sum(any(w in g for g in got) for w in (
            "DIMENSIONSAREININCHES", "TOLERANCESON", "THREEPLACEDECIMAL",
            "SCALENONE")) == 4)
    chk("lettering that runs up is read", "REFLECTORSUPPORT" in got)
    chk("lettering that runs down is read", "ELEVATIONBEARING" in got)
    rows = [w[2][0][1] for w in alone if abs(w[2][0][1] - w[2][1][1]) < 2]
    chk("the text comes in reading order",
        all(b > a - 6.5 for a, b in zip(rows, rows[1:])))
    for how, turn in ((0, 0), (90, 90), (180, 180), (270, 270)):
        path = scan("turned%d" % how, how)
        told = ocr.add_ocr(path, "auto", engine="rapidocr", gpu="off", turn=True)
        with pymupdf.open(path) as doc:
            page = doc[0]
            found = page.search_for("OTHERWISE SPECIFIED")
            seen = [r * page.rotation_matrix for r in found]
            chk("scanned with %d degrees: opens upright" % how,
                page.rotation == turn and page.rect.width > page.rect.height
                and ("upright" in told) == bool(turn))
            chk("scanned with %d degrees: the words are where one sees them"
                % how, any(120 < r.x0 < 320 and 60 < r.y0 < 90 for r in seen))
            chk("scanned with %d degrees: one picture, untouched" % how,
                len(page.get_images()) == 1)


def test_card_trouble() -> None:
    """A graphics card that fails must not cost the page."""
    if "rapidocr" not in ocr.engines_available():
        return
    asked = []
    keep = ocr._read_page_rapidocr, ocr.gpu_provider
    try:
        ocr.gpu_provider = lambda: None if ocr._card_failed \
            else "DmlExecutionProvider"

        def read(page, dpi, use_gpu, tell):
            asked.append(use_gpu)
            if use_gpu:
                raise RuntimeError("out of card memory")
            return [("WORD", 99.0, ((0, 0), (9, 0), (9, 3), (0, 3)))], 0

        ocr._read_page_rapidocr = read
        with pymupdf.open(scan("card")) as doc:
            words = ocr.read_page(doc[0], "rapidocr")
        chk("card fails: the processor reads the page",
            asked == [True, False] and words[0][0] == "WORD")
        chk("and the card is not asked again", ocr.gpu_provider() is None)
    finally:
        ocr._read_page_rapidocr, ocr.gpu_provider = keep
        ocr._card_failed = False


def test_whole_way() -> None:
    """From an image file on its side to a searchable, upright PDF."""
    if "rapidocr" not in ocr.engines_available():
        return
    with pymupdf.open(scan("whole", 90)) as doc:
        doc[0].get_pixmap(dpi=200).save(WORK / "whole.png")
    row = engine._add_text(engine.ImageBackend(timeout=300).convert(
        WORK / "whole.png", WORK / "whole", engine.PageSpec(paper="AUTO")),
        engine.PageSpec(paper="AUTO"))
    with pymupdf.open(row.outputs[0]) as doc:
        chk("an image on its side opens upright", doc[0].rotation == 90)
        chk("and can be searched", bool(doc[0].search_for("REFLECTOR")))
    spec = engine.PageSpec(paper="AUTO", orientation="portrait")
    row = engine._add_text(engine.ImageBackend(timeout=300).convert(
        WORK / "whole.png", WORK / "fixed", spec), spec)
    with pymupdf.open(row.outputs[0]) as doc:
        chk("a chosen orientation is left alone", doc[0].rotation == 0)


# %% Entry point
def main() -> int:
    """Run all checks."""
    for test in (test_lines, test_turn_rule, test_reading, test_card_trouble,
                 test_whole_way):
        try:
            test()
        except Exception as exc:                # noqa: BLE001
            import traceback
            traceback.print_exc()
            chk("%s ran to its end (%s)" % (test.__name__, exc), False)
    print("\n  %(pass)d passed, %(fail)d failed, %(skip)d skipped" % RESULTS)
    return 1 if RESULTS["fail"] else 0


if __name__ == "__main__":
    _code = main()
    if not _code:
        clean_up()
    sys.exit(_code)
