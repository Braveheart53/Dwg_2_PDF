#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""How fast does this computer read text, on processor and graphics card?

    python testing/ocr_speed.py                   a made-up sheet
    python testing/ocr_speed.py SCAN.tif          one of your scans
    python testing/ocr_speed.py PAGE.pdf          the first page of a PDF

Prints one line per way of working.  "Read by" is what ONNX Runtime really
used: when a card is present but cannot be started, it says CPU.

For a card exactly one of these packages must be installed, and plain
``onnxruntime`` must not be:

    onnxruntime-directml          AMD, nVidia or Intel card, Windows
    onnxruntime-gpu[cuda,cudnn]   nVidia card, Windows or Linux
"""
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %%% Revisions
# %%%% 0.1.0: First version, with dwg2pdf 0.7.0.
# %% Imports
import os
import platform
import sys
import time
from pathlib import Path

given = [Path(a).resolve() for a in sys.argv[1:] if not a.startswith("-")]
if "-h" in sys.argv or "--help" in sys.argv:
    print(__doc__)
    sys.exit(0)

import pymupdf                               # noqa: E402

from where import WORK, clean_up             # noqa: E402
import dwg2pdf as engine                     # noqa: E402
import dwg2pdf_ocr as ocr                    # noqa: E402

__author__ = "William W. Wallace"
__revision__ = "0.1.0"


# %% The page
def page_file() -> Path:
    """A one-page PDF made from what was given."""
    if not given:
        import test_ocr

        return test_ocr.scan("speed", dpi=300)
    if given[0].suffix.lower() == ".pdf":
        return given[0]
    row = engine.ImageBackend(timeout=600).convert(
        given[0], WORK / "speed", engine.PageSpec(paper="AUTO"))
    if not row.outputs:
        sys.exit("cannot open %s: %s" % (given[0], row.message))
    return row.outputs[0]


# %% Entry point
def main() -> int:
    """Time every way of reading the page."""
    have = ocr.engines_available()
    if "rapidocr" not in have:
        print("RapidOCR is not installed here; found: %s" % (have or "nothing"))
        return 1
    import onnxruntime

    cores = os.cpu_count() or 1
    print("%s, Python %s, %d cores" % (platform.platform(),
                                       platform.python_version(), cores))
    print("ONNX Runtime %s offers: %s\n" % (
        onnxruntime.__version__,
        ", ".join(onnxruntime.get_available_providers())))
    path = page_file()
    with pymupdf.open(path) as doc:
        area = doc[0].rect
        print("%s: %.1f x %.1f inch, read at %d dpi\n" % (
            path.name, area.width / 72, area.height / 72,
            ocr.reading_dpi(area.width, area.height)))
    ways = [("processor, 1 core", False, 1)]
    if cores > 1:
        ways.append(("processor, %d cores" % cores, False, cores))
    if ocr.gpu_provider():
        ways.append(("graphics card", True, 1))
    print("%-22s %-26s %9s %7s" % ("way", "read by", "seconds", "lines"))
    for name, card, threads in ways:
        os.environ["DWG2PDF_OCR_THREADS"] = str(threads)
        used = ocr.provider_in_use(card)
        with pymupdf.open(path) as doc:
            if card:
                # The first call sets the card up and says nothing about speed.
                ocr.read_page(doc[0], "rapidocr", use_gpu=True)
            began = time.perf_counter()
            words = ocr.read_page(doc[0], "rapidocr", use_gpu=card)
        print("%-22s %-26s %9.1f %7d" % (
            name, used.replace("ExecutionProvider", ""),
            time.perf_counter() - began, len(words)), flush=True)
    if not ocr.gpu_provider():
        print("\nNo package for a graphics card is installed; see --help.")
    return 0


if __name__ == "__main__":
    _code = main()
    clean_up()
    sys.exit(_code)
