#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Searchable text for pages that have none (OCR), for dwg2pdf.

What it does
------------
A scan or an image has no text, and AutoCAD plots its stroke fonts as lines.
This module reads such a page and writes what it read ON TOP of the page as
invisible text, so that search and copy work.  The picture itself is never
changed, re-encoded or replaced.

A drawing converted by dwg2pdf itself does not need this: its strings are
known exactly and are written by :mod:`dwg2pdf_render`.  ``--ocr auto``
therefore reads only pages without text; ``--ocr all`` reads every page and
adds what is not there yet, such as lettering inside a referenced image.

Engines
-------
``tesseract``
    The Tesseract library inside PyMuPDF.  No program to install; it needs
    one language file, and English ships in ``vendor/tessdata``.
``rapidocr``
    PP-OCR models on ONNX Runtime (``pip install rapidocr onnxruntime``).
    Reads text at any angle, and is the only part of dwg2pdf that a graphics
    card can speed up.  Which card depends on the ONNX Runtime package:

    ==========================  ============================================
    ``onnxruntime-directml``    any DirectX 12 card on Windows: AMD, nVidia,
                                Intel
    ``onnxruntime-gpu``         nVidia with CUDA, Windows and Linux
    ``onnxruntime-migraphx``    AMD with ROCm, Linux
    ==========================  ============================================

Resolution
----------
A page of :math:`w \times h` inches is read at

.. math:: d = \min\left(300,\;\sqrt{\frac{N_{max}}{w\,h}}\right)

dots per inch, with :math:`N_{max}` the pixel budget, and in overlapping
tiles, so memory does not grow with the sheet.
"""
# ============================================================================
# %% Header Info
# ============================================================================
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %%% Revisions
# %%%% 0.1.0: First version, with dwg2pdf 0.6.0.
# ============================================================================
# %% Imports
# ============================================================================
from __future__ import annotations

import contextlib
import logging
import math
import os
from pathlib import Path
from typing import Callable, Optional, Sequence

__author__ = "William W. Wallace"
__revision__ = "0.1.0"

_LOG = logging.getLogger("dwg2pdf")
_HERE = Path(__file__).resolve().parent

MODES = ("auto", "off", "all")
ENGINES = ("auto", "tesseract", "rapidocr")

#: Reading resolution and pixel budget for one page.
TARGET_DPI = 300
MAX_PIXELS = 200e6
#: Side of a tile and overlap of neighbouring tiles, in pixels.
TILE, OVERLAP = 2400, 240
#: Words the engine is less sure about than this are dropped (0..100).
MIN_CONFIDENCE = 50.0

#: GPU execution providers of ONNX Runtime, best first.
GPU_PROVIDERS = ("CUDAExecutionProvider", "DmlExecutionProvider",
                 "MIGraphXExecutionProvider", "ROCMExecutionProvider")


# ============================================================================
# %% What is available
# ============================================================================
def tessdata_dir(lang: str = "eng") -> Optional[Path]:
    """The folder that holds the language files for *lang* (``eng+deu``)."""
    wanted = [part + ".traineddata" for part in lang.split("+") if part]
    places = [os.environ.get("TESSDATA_PREFIX"), _HERE / "vendor" / "tessdata",
              r"C:\Program Files\Tesseract-OCR\tessdata",
              "/usr/share/tesseract-ocr/5/tessdata",
              "/usr/share/tesseract-ocr/4.00/tessdata",
              "/usr/share/tessdata", "/usr/local/share/tessdata"]
    for place in places:
        if place and all((Path(place) / name).is_file() for name in wanted):
            return Path(place)
    return None


def gpu_provider() -> Optional[str]:
    """The ONNX Runtime provider for a graphics card, or ``None``."""
    try:
        import onnxruntime

        have = onnxruntime.get_available_providers()
    except Exception:                           # noqa: BLE001
        return None
    return next((p for p in GPU_PROVIDERS if p in have), None)


def engines_available(lang: str = "eng") -> dict[str, str]:
    """``{engine: description}`` for every engine that can run here."""
    found = {}
    with contextlib.suppress(Exception):
        import pymupdf

        folder = tessdata_dir(lang)
        if folder is not None:
            found["tesseract"] = "Tesseract inside PyMuPDF %s, language %s" % (
                pymupdf.version[0], lang)
    with contextlib.suppress(Exception):
        import onnxruntime
        import rapidocr  # noqa: F401

        card = gpu_provider()
        found["rapidocr"] = "RapidOCR on ONNX Runtime %s, %s" % (
            onnxruntime.__version__, card or "CPU")
    return found


def pick_engine(wanted: str = "auto", lang: str = "eng") -> Optional[str]:
    """Which engine to use, or ``None`` when no engine can run.

    RapidOCR first.  Measured on two D-size drawings whose text is known, it
    read 86 % and 98 % of the words against 48 % and 57 % for Tesseract,
    whose page analysis expects paragraphs.  It takes 1.3 to 1.6 times
    as long on one processor core.  Naming an engine that is not there falls
    back to the other rather than leaving the page without text.
    """
    have = engines_available(lang)
    if wanted in have:
        return wanted
    return next((name for name in ("rapidocr", "tesseract") if name in have),
                None)


# ============================================================================
# %% Engines: image in, words out
# ============================================================================
#: One word: text, confidence 0..100, then the corners of its box in pixels
#: in reading order (left-top, right-top, right-bottom, left-bottom).
Word = tuple[str, float, tuple[tuple[float, float], ...]]


def _read_tesseract(pixmap, lang: str) -> list[Word]:
    """Read one tile upright and once more turned, for vertical lettering."""
    import pymupdf

    folder = tessdata_dir(lang)
    if folder is None:
        raise RuntimeError("no Tesseract language file for %r" % lang)
    words: list[Word] = []
    width, height = pixmap.width, pixmap.height
    for turned in (False, True):
        image = pixmap
        if turned:
            # Text on a drawing's side runs upwards; a quarter turn to the
            # right makes it read from left to right.
            with pymupdf.open() as doc:
                page = doc.new_page(width=height, height=width)
                page.insert_image(page.rect, pixmap=pixmap, rotate=270)
                image = page.get_pixmap(alpha=False)
        with pymupdf.open("pdf", image.pdfocr_tobytes(
                compress=False, language=lang, tessdata=str(folder))) as got:
            page = got[0]
            sx = image.width / page.rect.width
            sy = image.height / page.rect.height
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", ()):
                    if abs(line["dir"][1]) > 0.02:
                        continue
                    # One span is one word in Tesseract's output.
                    for span in line["spans"]:
                        text = span["text"].strip()
                        if not text:
                            continue
                        x0, y0, x1, y1 = span["bbox"]
                        x0, x1, y0, y1 = x0 * sx, x1 * sx, y0 * sy, y1 * sy
                        box = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
                        if turned:
                            # Back: x = y', y = height - x'.
                            box = tuple((y, height - x) for x, y in box)
                        words.append((text, 100.0 if not turned else 99.0,
                                      box))
    return words


_RAPID: dict = {}


def _read_rapidocr(pixmap, _lang: str, use_gpu: bool = True) -> list[Word]:
    """Read one tile with RapidOCR."""
    import numpy as np

    provider = gpu_provider() if use_gpu else None
    if provider not in _RAPID:
        from rapidocr import RapidOCR

        logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        params = {
            "Global.log_level": "error",
            "Global.use_cls": False,
            # Find lettering at reduced size, read it at full size.  Same
            # words as at full size, in 30 to 50 % of the time.
            "Det.limit_type": "max",
            "Det.limit_side_len": 960,
            # One thread per worker process; the drawings run in parallel.
            "EngineConfig.onnxruntime.intra_op_num_threads":
                max(1, int(os.environ.get("DWG2PDF_OCR_THREADS", "1"))),
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
        switch = {"CUDAExecutionProvider": "use_cuda",
                  "DmlExecutionProvider": "use_dml"}.get(provider or "")
        if switch:
            params["EngineConfig.onnxruntime.%s" % switch] = True
        _RAPID[provider] = RapidOCR(params=params)
    image = np.frombuffer(pixmap.samples, np.uint8).reshape(
        pixmap.height, pixmap.width, pixmap.n)
    if pixmap.n == 1:
        image = np.repeat(image, 3, axis=2)
    done = _RAPID[provider](image[:, :, :3])
    if done is None or done.boxes is None:
        return []
    return [(text, 100.0 * float(score),
             tuple((float(x), float(y)) for x, y in box))
            for text, score, box in zip(done.txts, done.scores, done.boxes)
            if text and text.strip()]


# ============================================================================
# %% One page
# ============================================================================
def _box(corners) -> tuple[float, float, float, float]:
    xs, ys = [c[0] for c in corners], [c[1] for c in corners]
    return min(xs), min(ys), max(xs), max(ys)


def _covered(a, b) -> float:
    """Share of the smaller of two boxes that lies inside the other."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return w * h / small if small > 0 else 0.0


def reading_dpi(width_pt: float, height_pt: float) -> int:
    """Dots per inch for a page, see the module docstring."""
    area = max(width_pt * height_pt / 5184.0, 1e-6)
    return max(72, int(min(TARGET_DPI, math.sqrt(MAX_PIXELS / area))))


def read_page(page, engine: str, lang: str = "eng", *,
              use_gpu: bool = True,
              tell: Optional[Callable[[float], None]] = None) -> list[Word]:
    """Read a page.  Boxes come back in points on the UNROTATED page."""
    import pymupdf

    reader = {"tesseract": _read_tesseract,
              "rapidocr": lambda p, l: _read_rapidocr(p, l, use_gpu)}[engine]
    rotation = page.rotation
    page.set_rotation(0)
    try:
        area = page.rect
        dpi = reading_dpi(area.width, area.height)
        zoom = dpi / 72.0
        step = (TILE - OVERLAP) / zoom
        cols = max(1, math.ceil((area.width - OVERLAP / zoom) / step))
        rows = max(1, math.ceil((area.height - OVERLAP / zoom) / step))
        found: list[tuple[Word, tuple]] = []
        for number in range(cols * rows):
            r, c = divmod(number, cols)
            clip = pymupdf.Rect(c * step, r * step, c * step + TILE / zoom,
                                r * step + TILE / zoom) & area
            # RGB on purpose.  PyMuPDF 1.28.7 accepts a grey image for OCR,
            # reports no error, and returns no text at all.
            pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False,
                                  colorspace=pymupdf.csRGB)
            if tell is not None:
                tell(number / (cols * rows))
            # An empty tile is one flat colour.  Large sheets have many.
            if pix.is_unicolor:
                continue
            for text, sure, corners in reader(pix, lang):
                if sure < MIN_CONFIDENCE:
                    continue
                moved = tuple(((x + pix.x) / zoom, (y + pix.y) / zoom)
                              for x, y in corners)
                found.append(((text, sure, moved), _box(moved)))
    finally:
        page.set_rotation(rotation)
    # The same word can be read twice: in two tiles, or upright and turned.
    # Keep the longer reading.
    found.sort(key=lambda item: (-len(item[0][0].strip()), -item[0][1]))
    kept: list[tuple[Word, tuple]] = []
    for word, box in found:
        if all(_covered(box, other) < 0.5 for _w, other in kept):
            kept.append((word, box))
    return [word for word, _b in kept]


def _worth_keeping(text: str) -> bool:
    """Linework gets read as punctuation; a word has a letter or a digit."""
    return any(ch.isalnum() for ch in text)


def overlay(doc, page, words: Sequence[Word]) -> int:
    """Write recognised words onto a page as invisible text."""
    from dwg2pdf_render import _CAP_SHARE, TextItem, add_text_layer

    items = []
    for text, _sure, (lt, rt, rb, lb) in words:
        # The box spans ascender to descender.  The baseline is about a fifth
        # above the bottom, and the capitals fill the rest.
        up = (lt[0] - lb[0], lt[1] - lb[1])
        base = (lb[0] + 0.12 * up[0], lb[1] + 0.12 * up[1])
        along = (rb[0] + 0.12 * (rt[0] - rb[0]), rb[1] + 0.12 * (rt[1] - rb[1]))
        cap = (base[0] + _CAP_SHARE * up[0], base[1] + _CAP_SHARE * up[1])
        items.append(TextItem(text, base, along, cap))
    return add_text_layer(doc, page, items)


# ============================================================================
# %% One file
# ============================================================================
def add_ocr(path: Path, mode: str = "auto", *, engine: str = "auto",
            lang: str = "eng", gpu: str = "auto",
            tell: Optional[Callable[[float], None]] = None) -> str:
    """Add a text layer to a PDF, in place.

    Parameters
    ----------
    path : pathlib.Path
        Replaced only when something was read, and only by a complete file.
    mode : {"auto", "all", "off"}
        ``"auto"`` reads pages that have no text yet.

    Returns
    -------
    str
        What was done, for the manifest.  Never raises for a page that cannot
        be read: a PDF without a text layer is still the drawing.
    """
    if mode == "off":
        return ""
    import pymupdf

    path = Path(path)
    chosen = None
    total = pages = 0
    try:
        with pymupdf.open(path) as doc:
            count = doc.page_count
            for index, page in enumerate(doc):
                present = page.get_text("words")
                if mode == "auto" and len(present) >= 3:
                    continue
                if chosen is None:
                    chosen = pick_engine(engine, lang)
                    if chosen is None:
                        return "no OCR engine installed"
                part = (lambda f, i=index: tell((i + f) / count)) \
                    if tell is not None else None
                words = [w for w in read_page(page, chosen, lang,
                                              use_gpu=gpu != "off", tell=part)
                         if _worth_keeping(w[0])]
                if present:
                    turn = page.derotation_matrix
                    old = [tuple(pymupdf.Rect(w[:4]) * turn) for w in present]
                    words = [w for w in words if all(
                        _covered(_box(w[2]), b) < 0.3 for b in old)]
                total += overlay(doc, page, words)
                pages += 1
            if not total:
                return "" if not pages else "OCR found no text"
            temporary = path.with_name(path.name + ".ocr")
            doc.save(temporary, garbage=1, deflate=True)
        os.replace(temporary, path)
        return "%d words by %s OCR" % (total, chosen)
    except Exception as exc:                    # noqa: BLE001
        _LOG.warning("%s: no text layer added: %s: %s", path.name,
                     type(exc).__name__, exc)
        return "OCR failed: %s" % type(exc).__name__
