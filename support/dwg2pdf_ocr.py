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
    The page is searched for lines of lettering in overlapping tiles, pieces
    of one line are joined, and every line is read from the full-size page in
    the direction that reads best.  This also shows whether a scan lies on its
    side.  It is the only part of dwg2pdf that a graphics card can speed up.
    Which card depends on the ONNX Runtime package:

    ==========================  ============================================
    ``onnxruntime-directml``    any DirectX 12 card on Windows: AMD, nVidia,
                                Intel
    ``onnxruntime-gpu``         nVidia with CUDA, Windows and Linux
    ==========================  ============================================

Resolution
----------
A page of :math:`w \times h` inches is read at

.. math:: d = \min\left(300,\;\sqrt{\frac{N_{max}}{w\,h}}\right)

dots per inch, with :math:`N_{max}` the pixel budget.  The page is held once,
in grey, so it takes at most :math:`N_{max}` bytes (200 MB) for each drawing
that is being read.
"""
# ============================================================================
# %% Header Info
# ============================================================================
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %%% Revisions
# %%%% 0.2.0: With dwg2pdf 0.7.0.  Whole lines instead of pieces; close-set rows
# are taken apart; lettering on its side is read both ways; sideways scans are
# turned; several cores work on one page; card support made honest.
# %%%% 0.1.0: First version, with dwg2pdf 0.6.0.
# ============================================================================
# %% Imports
# ============================================================================
from __future__ import annotations

import contextlib
import copy
import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional, Sequence

__author__ = "William W. Wallace"
__revision__ = "0.2.0"

_LOG = logging.getLogger("dwg2pdf")
_HERE = Path(__file__).resolve().parent.parent

MODES = ("auto", "off", "all")
ENGINES = ("auto", "tesseract", "rapidocr")

#: Reading resolution and pixel budget for one page.
TARGET_DPI = 300
MAX_PIXELS = 200e6
#: Side of a tile and overlap of neighbouring tiles, in pixels.
TILE, OVERLAP = 2400, 240
#: Lowest row of lettering that is taken for one, in pixels.
MIN_ROW = 9
#: Words the engine is less sure about than this are dropped (0..100).
MIN_CONFIDENCE = 50.0

#: Graphics card support of ONNX Runtime that RapidOCR can switch on: nVidia
#: through CUDA (Windows and Linux), AMD, nVidia and Intel through DirectML
#: (Windows).  There is no ready-made package for AMD on Linux.
GPU_PROVIDERS = {"CUDAExecutionProvider": "use_cuda",
                 "DmlExecutionProvider": "use_dml"}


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


#: Set when the card failed once; the rest of the run uses the processor.
_card_failed = False


def gpu_provider() -> Optional[str]:
    """The ONNX Runtime provider for a graphics card, or ``None``."""
    if _card_failed:
        return None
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


def reading_threads(provider: Optional[str] = None) -> int:
    """How many lines or tiles of one page to work on at the same time.

    The batch runner shares the processor out: cores divided by drawings at
    once, in ``DWG2PDF_OCR_THREADS``.  A graphics card gets one call at a
    time; DirectML does not allow more on one session.
    """
    if provider:
        return 1
    cores = os.cpu_count() or 1
    try:
        return max(1, min(cores, int(os.environ["DWG2PDF_OCR_THREADS"])))
    except (KeyError, ValueError):
        return cores


def _spread(work: Callable, items: Sequence, threads: int,
            done: Callable[[int], None] = lambda _n: None) -> list:
    """``[work(item) for item in items]`` on several threads, in order.

    Threads are enough: ONNX Runtime and OpenCV let go of the interpreter
    while they compute.
    """
    if threads < 2 or len(items) < 2:
        out = []
        for number, item in enumerate(items):
            done(number)
            out.append(work(item))
        return out
    with ThreadPoolExecutor(threads) as pool:
        out = []
        for number, value in enumerate(pool.map(work, items)):
            out.append(value)
            done(number + 1)
        return out


def _rapid_engine(use_gpu: bool = True):
    """The RapidOCR object for this process, made once."""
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
            # One thread per call; the calls run in parallel, see _spread.
            "EngineConfig.onnxruntime.intra_op_num_threads": 1,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
        if provider == "CUDAExecutionProvider":
            # Finds the CUDA files that pip installed.  Without this call ONNX
            # Runtime sees the card, cannot start it, and uses the processor.
            with contextlib.suppress(Exception):
                import onnxruntime

                onnxruntime.preload_dlls()
        if provider:
            params["EngineConfig.onnxruntime.%s" % GPU_PROVIDERS[provider]] = True
            # A card is only quick when it gets many lines in one go.
            params["Rec.rec_batch_num"] = 32
        _RAPID[provider] = RapidOCR(params=params)
    return _RAPID[provider]


def provider_in_use(use_gpu: bool = True) -> str:
    """What the line reader really runs on, after starting it."""
    engine = _rapid_engine(use_gpu)
    with contextlib.suppress(Exception):
        detector = engine.text_det or engine._load_det_model()
        return detector.session.session.get_providers()[0]
    return "unknown"


class Line:
    """One line of lettering: a slanted box, long side = reading direction.

    ``u`` is the unit vector along the line.  ``turns`` counts the half and
    quarter turns that make the lettering read from left to right.
    """

    __slots__ = ("cx", "cy", "ux", "uy", "length", "height", "tile", "cut")

    def __init__(self, corners, tile: int = 0, cut: bool = False):
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = corners
        self.cx, self.cy = (x0 + x1 + x2 + x3) / 4, (y0 + y1 + y2 + y3) / 4
        across = (math.hypot(x1 - x0, y1 - y0) + math.hypot(x2 - x3, y2 - y3)) / 2
        down = (math.hypot(x3 - x0, y3 - y0) + math.hypot(x2 - x1, y2 - y1)) / 2
        if down >= 1.5 * across:
            # Lettering on its side.  Upwards is the drawing convention.
            dx, dy, self.length, self.height = x0 - x3, y0 - y3, down, across
        else:
            dx, dy, self.length, self.height = x1 - x0, y1 - y0, across, down
        size = math.hypot(dx, dy) or 1.0
        self.ux, self.uy = dx / size, dy / size
        self.tile, self.cut = tile, cut

    @property
    def upright(self) -> bool:
        return abs(self.ux) >= abs(self.uy)

    def corners(self, flipped: bool = False):
        """Left-top, right-top, right-bottom, left-bottom, as one reads it."""
        s = -1.0 if flipped else 1.0
        ax, ay = s * self.ux * self.length / 2, s * self.uy * self.length / 2
        bx, by = -s * self.uy * self.height / 2, s * self.ux * self.height / 2
        return ((self.cx - ax - bx, self.cy - ay - by),
                (self.cx + ax - bx, self.cy + ay - by),
                (self.cx + ax + bx, self.cy + ay + by),
                (self.cx - ax + bx, self.cy - ay + by))

    def absorb(self, other: "Line") -> bool:
        """Join *other* when both are pieces of the same line.

        A line that crosses a tile border is found once in each tile, cut
        off at the border.  The tiles overlap, so the pieces do too.
        """
        if self.tile == other.tile and not (self.cut and other.cut):
            return False
        if self.upright != other.upright:
            return False
        if max(self.height, other.height) > 1.6 * min(self.height, other.height):
            return False
        big, small = ((self, other) if self.length >= other.length
                      else (other, self))
        # A box of one or two letters has no direction worth comparing.
        if small.length > 3 * small.height and \
                abs(big.ux * small.uy - big.uy * small.ux) > 0.07:
            return False
        dx, dy = small.cx - big.cx, small.cy - big.cy
        along = dx * big.ux + dy * big.uy
        aside = abs(dy * big.ux - dx * big.uy)
        if aside > 0.35 * big.height:
            return False
        lo, hi = -big.length / 2, big.length / 2
        lo2, hi2 = along - small.length / 2, along + small.length / 2
        if min(hi, hi2) - max(lo, lo2) < 0:
            return False
        lo, hi = min(lo, lo2), max(hi, hi2)
        middle = (lo + hi) / 2
        self.cx, self.cy, self.ux, self.uy, self.length, self.height = (
            big.cx + middle * big.ux, big.cy + middle * big.uy, big.ux, big.uy,
            hi - lo, max(big.height, small.height))
        self.tile, self.cut = -1, True
        return True


def split_rows(image, line: Line) -> list[Line]:
    """Take a box that holds several rows of lettering apart.

    Small lettering set close together, as in a title block, is often found
    as one box.  Read as one line it gives nothing at all.  The rows are
    where the ink is; between them lies at least one blank row of pixels.
    """
    import numpy as np

    if line.height < 2 * MIN_ROW or line.length < MIN_ROW:
        return [line]
    piece = _cut_out(image, line.corners())[:, :, 0]
    ink = (piece < 160).any(axis=1)
    edges = np.flatnonzero(np.diff(np.concatenate(([0], ink, [0]))))
    runs = [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2])]
    tall = [b - a for a, b in runs if b - a >= MIN_ROW]
    if len(tall) < 2:
        return [line]
    usual = sorted(tall)[len(tall) // 2]
    high = piece.shape[0]
    # A row cut through by the edge of the box belongs to the next box.
    rows = [(a, b) for a, b in runs if b - a >= MIN_ROW and not (
        (a == 0 or b == high) and b - a < 0.7 * usual)]
    if len(rows) < 2 or max(b - a for a, b in rows) > 2.2 * usual:
        return [line]
    out = []
    for a, b in rows:
        one = copy.copy(line)
        shift = (a + b) / 2 - high / 2
        one.cx, one.cy = line.cx - shift * line.uy, line.cy + shift * line.ux
        # As much air above and below as the finder leaves around one line.
        one.height = 1.35 * (b - a)
        out.append(one)
    return out


def join_lines(lines: Sequence[Line]) -> list[Line]:
    """Put lines that were cut at tile borders back together."""
    todo = sorted(lines, key=lambda one: -one.length)
    changed = True
    while changed:
        changed, kept = False, []
        for one in todo:
            if any(other.absorb(one) for other in kept):
                changed = True
            else:
                kept.append(one)
        todo = kept
    # Drop what lies inside another line: a second reading of the same words,
    # or a line whose upper or lower half was cut away.
    kept = []
    for one in sorted(todo, key=lambda one: -one.length * one.height):
        box = _box(one.corners())
        if not any(one.height > 0.4 * other.height
                   and _covered(box, _box(other.corners())) > 0.7
                   for other in kept):
            kept.append(one)
    return kept


def _cut_out(image, corners):
    """The picture of one line, turned to read from left to right."""
    import cv2
    import numpy as np

    lt, rt, rb, lb = corners
    wide = max(4, int(round(math.dist(lt, rt))))
    high = max(4, int(round(math.dist(lt, lb))))
    move = cv2.getPerspectiveTransform(
        np.array(corners, np.float32),
        np.array([[0, 0], [wide, 0], [wide, high], [0, high]], np.float32))
    piece = cv2.warpPerspective(image, move, (wide, high),
                                borderMode=cv2.BORDER_REPLICATE,
                                flags=cv2.INTER_CUBIC)
    return np.repeat(piece[:, :, None], 3, axis=2)


def _recognise(engine, pieces) -> list[tuple[str, float]]:
    """Text and confidence 0..1 for pictures of single lines."""
    if not pieces:
        return []
    try:
        from rapidocr.ch_ppocr_rec.typings import TextRecInput

        reader = engine.text_rec or engine._load_rec_model()
        done = reader(TextRecInput(img=pieces, return_word_box=False))
        return [(str(a), float(b)) for a, b in zip(done.txts, done.scores)]
    except (ImportError, AttributeError, TypeError):
        # Another RapidOCR version: its public call, one line at a time.
        out = []
        for piece in pieces:
            done = engine(piece, use_det=False, use_cls=False, use_rec=True)
            out.append((str(done.txts[0]), float(done.scores[0]))
                       if done is not None and done.txts else ("", 0.0))
        return out


def _read_lines(engine, image, lines: Sequence[Line],
                tell: Callable[[float], None], threads: int = 1
                ) -> tuple[list[Word], float]:
    """Read lines that all lie the same way.

    Returns the words and the share of the sampled lines, by confidence, that
    read better turned by half: above 0.5 the sheet is upside down.

    Lettering has no mark that says which end is up, so the longest lines are
    read both ways and the better way is used for the rest.  A line that still
    reads poorly gets a second try the other way round.
    """
    if not lines:
        return [], 0.0
    order = sorted(range(len(lines)), key=lambda i: -lines[i].length)
    sample, rest = order[:10], order[10:]
    # Lines of like proportions together: a batch is as wide as its widest.
    rest.sort(key=lambda i: lines[i].length / max(1.0, lines[i].height))
    size = 6 if threads > 1 else 32

    def read(which, flip):
        parts = [which[k:k + size] for k in range(0, len(which), size)]
        return [one for part in _spread(
            lambda part: _recognise(engine, [
                _cut_out(image, lines[i].corners(flip)) for i in part]),
            parts, threads) for one in part]

    ways = [read(sample, flip) for flip in (False, True)]
    score = [sum(s for _t, s in way) for way in ways]
    usual = score[1] > score[0]
    best: dict[int, tuple[str, float, bool]] = {}
    for i, one, two in zip(sample, *ways):
        best[i] = max((*one, False), (*two, True), key=lambda r: r[1])
    # In portions, so the progress bar moves.
    portion = 32 if threads == 1 else 12 * threads
    for start in range(0, len(rest), portion):
        part = rest[start:start + portion]
        tell(start / max(1, len(rest)))
        for i, (text, sure) in zip(part, read(part, usual)):
            best[i] = (text, sure, usual)
        weak = [i for i in part if best[i][1] < 0.70]
        for i, (text, sure) in zip(weak, read(weak, not usual)):
            if sure > best[i][1] + 0.10:
                best[i] = (text, sure, not usual)
    words = [(text, 100.0 * sure, lines[i].corners(flip))
             for i, (text, sure, flip) in sorted(best.items()) if text.strip()]
    return words, score[1] / max(sum(score), 1e-9)


def _read_page_rapidocr(page, dpi: int, use_gpu: bool,
                        tell: Callable[[float], None]) -> tuple[list[Word], int]:
    """Read a page.  Boxes in pixels at *dpi*; second value, see
    :func:`read_page_turn`.
    """
    import numpy as np
    import pymupdf

    engine = _rapid_engine(use_gpu)
    pix = page.get_pixmap(dpi=dpi, alpha=False, colorspace=pymupdf.csGRAY)
    image = np.frombuffer(pix.samples_mv, np.uint8).reshape(
        pix.height, pix.stride)[:, :pix.width]
    high, wide = image.shape
    step = TILE - OVERLAP
    cols = max(1, math.ceil((wide - OVERLAP) / step))
    rows = max(1, math.ceil((high - OVERLAP) / step))
    threads = reading_threads(gpu_provider() if use_gpu else None)

    def find(number: int) -> list[Line]:
        r, c = divmod(number, cols)
        x0, y0 = c * step, r * step
        part = image[y0:y0 + TILE, x0:x0 + TILE]
        # An empty tile is one flat colour.  Large sheets have many.
        if part.min() == part.max():
            return []
        found = engine(np.repeat(part[:, :, None], 3, axis=2),
                       use_det=True, use_cls=False, use_rec=False)
        if found is None or found.boxes is None:
            return []
        lines: list[Line] = []
        ph, pw = part.shape
        for box in found.boxes:
            l, t, rr, b = _box(box)
            cut = ((l < 6 and x0 > 0) or (t < 6 and y0 > 0)
                   or (rr > pw - 6 and x0 + pw < wide)
                   or (b > ph - 6 and y0 + ph < high))
            lines += split_rows(image, Line(
                [(float(x) + x0, float(y) + y0) for x, y in box], number, cut))
        return lines

    tiles = cols * rows
    lines = join_lines([line for part in _spread(
        find, range(tiles), threads, lambda n: tell(0.4 * n / tiles))
        for line in part])
    level = [one for one in lines if one.upright]
    side = [one for one in lines if not one.upright]
    share = len(level) / max(1, len(lines))
    words, down = _read_lines(engine, image, level,
                              lambda f: tell(0.4 + 0.6 * share * f), threads)
    more, away = _read_lines(engine, image, side,
                             lambda f: tell(0.4 + 0.6 * (share + (1 - share) * f)),
                             threads)
    return words + more, _turn_needed(words, more, down, away)


def _turn_needed(level: Sequence[Word], side: Sequence[Word], down: float,
                 away: float) -> int:
    """Quarter turns clockwise, in degrees, that make a page read normally.

    Counts letters that were read with confidence.  Every drawing has some
    lettering on its side, so the page is only called sideways when that is
    clearly the larger part.
    """
    weigh = lambda ws: sum(sum(ch.isalnum() for ch in t) for t, s, _c in ws
                           if s >= 80)
    flat, stood = weigh(level), weigh(side)
    if flat + stood < 40:
        return 0
    if stood > 2.0 * flat:
        return 270 if away > 0.55 else 90
    if flat > 2.0 * stood and down > 0.55:
        return 180
    return 0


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
    return read_page_turn(page, engine, lang, use_gpu=use_gpu, tell=tell)[0]


def read_page_turn(page, engine: str, lang: str = "eng", *,
                   use_gpu: bool = True,
                   tell: Optional[Callable[[float], None]] = None
                   ) -> tuple[list[Word], int]:
    """Read a page and say how it has to be turned to read normally.

    Returns
    -------
    tuple
        The words, with boxes in points on the UNROTATED page, and 0, 90, 180
        or 270 degrees clockwise.  Tesseract always answers 0.
    """
    import pymupdf

    say = tell or (lambda _f: None)
    rotation = page.rotation
    page.set_rotation(0)
    turn = 0
    try:
        area = page.rect
        dpi = reading_dpi(area.width, area.height)
        zoom = dpi / 72.0
        if engine == "rapidocr":
            try:
                raw, turn = _read_page_rapidocr(page, dpi, use_gpu, say)
            except Exception as exc:            # noqa: BLE001
                if not (use_gpu and gpu_provider()):
                    raise
                # Driver trouble or a full card must not cost the page.
                global _card_failed
                _LOG.warning("text reading on the graphics card failed (%s: "
                             "%s); using the processor from here on",
                             type(exc).__name__, str(exc).strip()[:200])
                _card_failed = True
                raw, turn = _read_page_rapidocr(page, dpi, False, say)
        else:
            raw = []
            step = (TILE - OVERLAP) / zoom
            cols = max(1, math.ceil((area.width - OVERLAP / zoom) / step))
            rows = max(1, math.ceil((area.height - OVERLAP / zoom) / step))
            for number in range(cols * rows):
                r, c = divmod(number, cols)
                clip = pymupdf.Rect(c * step, r * step, c * step + TILE / zoom,
                                    r * step + TILE / zoom) & area
                # RGB on purpose.  PyMuPDF 1.28.7 accepts a grey image for
                # OCR, reports no error, and returns no text at all.
                pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False,
                                      colorspace=pymupdf.csRGB)
                say(number / (cols * rows))
                if pix.is_unicolor:
                    continue
                raw += [(text, sure, tuple((x + pix.x, y + pix.y)
                                           for x, y in corners))
                        for text, sure, corners in _read_tesseract(pix, lang)]
    finally:
        page.set_rotation(rotation)
    found = []
    for text, sure, corners in raw:
        if sure >= MIN_CONFIDENCE:
            moved = tuple((x / zoom, y / zoom) for x, y in corners)
            found.append(((text, sure, moved), _box(moved)))
    # The same word can be read twice: in two tiles, or upright and turned.
    # Keep the longer reading.
    found.sort(key=lambda item: (-len(item[0][0].strip()), -item[0][1]))
    kept: list[tuple[Word, tuple]] = []
    for word, box in found:
        if all(_covered(box, other) < 0.5 for _w, other in kept):
            kept.append((word, box))
    # From top to bottom and left to right, as the turned page is seen.
    def place(item) -> tuple[int, float]:
        x0, y0, x1, y1 = item[1]
        row, along = {0: (y0, x0), 90: (x0, -y1), 180: (-y1, -x1),
                      270: (-x1, y0)}[turn]
        return round(row / 6.0), along

    return [word for word, _b in sorted(kept, key=place)], turn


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
            lang: str = "eng", gpu: str = "auto", turn: bool = False,
            tell: Optional[Callable[[float], None]] = None) -> str:
    """Add a text layer to a PDF, in place.

    Parameters
    ----------
    path : pathlib.Path
        Replaced only when something was read, and only by a complete file.
    mode : {"auto", "all", "off"}
        ``"auto"`` reads pages that have no text yet.
    turn : bool
        Turn a page that was scanned on its side, so that it opens the right
        way up.  This sets the page's rotation; the picture is not touched.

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
    total = pages = turned = 0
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
                words, needed = read_page_turn(
                    page, chosen, lang, use_gpu=gpu != "off", tell=part)
                words = [w for w in words if _worth_keeping(w[0])]
                if present:
                    turn = page.derotation_matrix
                    old = [tuple(pymupdf.Rect(w[:4]) * turn) for w in present]
                    words = [w for w in words if all(
                        _covered(_box(w[2]), b) < 0.3 for b in old)]
                total += overlay(doc, page, words)
                pages += 1
                if turn and needed and not page.rotation:
                    page.set_rotation(needed)
                    turned += 1
            if not total:
                return "" if not pages else "OCR found no text"
            temporary = path.with_name(path.name + ".ocr")
            doc.save(temporary, garbage=1, deflate=True)
        os.replace(temporary, path)
        return "%d words by %s OCR%s" % (
            total, chosen, "" if not turned else
            "; page turned upright" if turned == 1 else
            "; %d pages turned upright" % turned)
    except Exception as exc:                    # noqa: BLE001
        _LOG.warning("%s: no text layer added: %s: %s", path.name,
                     type(exc).__name__, exc)
        return "OCR failed: %s" % type(exc).__name__
