#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Checks for sheet rendering, page size, text layer and OCR (dwg2pdf 0.6.0).

Everything here draws something and looks at the result.  No drawing from
outside the package is needed; example drawings of the GBT archive are not
part of the release.
"""
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %% Imports
import math
import os
import struct
import sys
import tempfile
from pathlib import Path

import ezdxf
import numpy as np
import pymupdf

from where import ROOT, WORK, clean_up    # noqa: E402,F401  (first: sets the paths)
import dwg2pdf as engine
import dwg2pdf_ocr as ocr
import dwg2pdf_render as render

RESULTS = {"pass": 0, "fail": 0, "skip": 0}


def chk(label: str, cond: bool) -> None:
    """Record and print one assertion."""
    print(("  PASS  " if cond else "  FAIL  ") + label)
    RESULTS["pass" if cond else "fail"] += 1


def convert(doc, **options):
    """Save *doc*, convert it, and return ``(row, folder)``.

    ezdxf makes new drawings in metres; these are drawn in inches.
    """
    doc.units = ezdxf.units.IN
    # Looking for lettering on an E-size sheet that has none takes half a
    # minute, so OCR is left to the test that is about it.
    options.setdefault("ocr", "off")
    folder = Path(tempfile.mkdtemp(prefix="d2p_render_"))
    source = folder / "sheet.dxf"
    doc.saveas(source)
    spec = engine.PageSpec(**options)
    row = engine._convert_task(str(source), str(folder / "out"), ["ezdxf"],
                               engine.dataclasses.asdict(spec), 60, False)
    return row, folder / "out"


# %% Page size
def test_page_size() -> None:
    """The border decides the sheet."""
    sheets = {k: v for k, v in engine.PAPER_SIZES_MM.items() if v[0] > 0
              and k != "LETTER"}
    inch, mm = [(25.4, "in")], [(1.0, "mm")]
    for w, h, unit, scale, want in (
            (44, 34, inch, 1, "ANSI_E"), (43, 33, inch, 1, "ANSI_E"),
            (34, 22, inch, 1, "ANSI_D"), (36, 24, inch, 1, "ARCH_D"),
            (1189, 841, mm, 1, "A0"), (297, 210, mm, 1, "A4"),
            (44 * 48, 34 * 48, inch, 48, "ANSI_E")):
        got = render.match_sheet(w, h, sheets, unit, [scale])
        chk("%g x %g at 1:%g is %s" % (w, h, scale, want),
            bool(got) and got[0] == want)
    chk("a square drawing matches no sheet",
        render.match_sheet(30, 30, sheets, inch, [1]) is None)
    doc = ezdxf.new()
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (43, 0), (43, 33), (0, 33)], close=True)
    row, out = convert(doc)
    with pymupdf.open(next(out.glob("*.pdf"))) as pdf:
        w, h = pdf[0].rect.width / 72, pdf[0].rect.height / 72
    chk("an E-size border gives a 44 x 34 inch page (%.2f x %.2f)" % (w, h),
        abs(w - 44) < 0.03 and abs(h - 34) < 0.03)
    row, out = convert(doc, paper="A3")
    with pymupdf.open(next(out.glob("*.pdf"))) as pdf:
        chk("a forced sheet turns to follow the drawing",
            pdf[0].rect.width > pdf[0].rect.height)
    row, out = convert(doc, paper="A3", orientation="portrait")
    with pymupdf.open(next(out.glob("*.pdf"))) as pdf:
        chk("unless portrait is asked for",
            pdf[0].rect.width < pdf[0].rect.height)


# %% Strays and blank pages
def test_title_block_rules() -> None:
    """Sheets that proportions alone get wrong (from the example drawings)."""
    sheets = {k: v for k, v in engine.PAPER_SIZES_MM.items() if v[0] > 0}
    inch = [(25.4, "in")]
    for w, h, grown, want in (
            (39.0, 27.0, False, "ANSI_F"),      # 40 x 28 with a border
            (14.77, 9.775, False, "ANSI_B"),    # the Q-band B-size border
            (49.5, 38.25, True, "ANSI_E"),      # ANSI E times 1.125
            (49.5, 38.25, False, None),         # only on a sheet, not a model
            (49.5, 37.9, True, None)):          # proportions a little off
        got = render.match_sheet(w, h, sheets, inch, [1], grown=grown)
        chk("%g x %g%s is %s" % (w, h, " on a sheet" if grown else "", want),
            (got[0] if got else None) == want)

    def text(words, x, y, size=0.1):
        return render.TextItem(words, (x, y), (x + size * len(words), y),
                               (x, y + size))
    letters, scales = render.sheet_hints([
        text("SIZE", 10, 1.2), text("B", 10, 1.0), text("E", 2, 9),
        text("D10306M019", 12, 1.0, 0.2), text("SCALE", 14, 1.2),
        text("1=2", 14, 1.0), text("DETAIL", 3, 3)])
    chk("letter under SIZE first, then the drawing number (%s)" % letters,
        letters == ["B", "D"])
    chk("stated scale 1=2 is two units on one (%s)" % scales, scales == [2.0])
    chk("no title block, no hints", render.sheet_hints([]) == ([], []))
    # 29.55 x 19.55 is D at 1:1 and B at 1:2; the lettering decides.
    for letter, scale, want in (("B", "1=2", "ANSI_B"), ("D", "1=1", "ANSI_D")):
        doc = ezdxf.new()
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (29.55, 0), (29.55, 19.55), (0, 19.55)],
                           close=True)
        for words, y in (("SIZE", 1.4), (letter, 1.0)):
            msp.add_text(words, height=0.15).set_placement((20, y))
        msp.add_text(scale, height=0.15).set_placement((24, 1))
        row, _out = convert(doc)
        chk("the same border with %s and %s is %s (%s)"
            % (letter, scale, want, row["page"]),
            row["page"].startswith(want))


def test_strays_and_blank() -> None:
    """A stray may be left out; the drawing itself may not."""
    doc = ezdxf.new()
    msp = doc.modelspace()
    for i in range(300):
        msp.add_line((i % 20, i // 20), (i % 20 + 0.8, i // 20 + 0.8))
    msp.add_line((5000, 5000), (5001, 5001))
    row, _ = convert(doc, trim_outliers=True)
    chk("a far-off line is left outside the page", "stray" in row["notes"])
    # The defect of 120524_01_B: the sheet is ONE inserted block, and a few
    # small objects sit elsewhere.  The sheet was cut away.
    doc = ezdxf.new()
    block = doc.blocks.new("SHEET")
    for i in range(400):
        block.add_line((i % 20, i // 20), (i % 20 + 0.8, i // 20 + 0.8))
    doc.modelspace().add_blockref("SHEET", (0, 0))
    for i in range(7):
        doc.modelspace().add_line((900 + i, 900), (900 + i, 901))
    row, out = convert(doc, trim_outliers=True)
    chk("a sheet inserted as one block is not taken for a stray",
        row["status"] == "ok")
    empty = pymupdf.open()
    empty.new_page()
    chk("a blank page is recognised", render.page_is_blank(empty.tobytes()))
    empty[0].draw_line((0, 0), (300, 300), width=3)
    chk("a page with a line is not blank",
        not render.page_is_blank(empty.tobytes()))


# %% Views
def _model_and_sheet(direction, hide=False):
    """An L of three lines in space, seen through one view."""
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_line((0, 0, 0), (10, 0, 0))
    msp.add_line((0, 0, 0), (0, 6, 0))
    msp.add_line((0, 0, 0), (0, 0, 3))
    psp = doc.layout("Layout1")
    for vp in list(psp.query("VIEWPORT")):
        psp.delete_entity(vp)
    psp.add_line((0, 0), (40, 0))
    vp = psp.add_viewport((20, 15), (20, 20), (0, 0), 20, status=2)
    vp.dxf.id = 2
    vp.dxf.view_direction_vector = direction
    vp._d2p_hide = hide
    return doc, psp


def _drawn(doc, psp, **kw):
    report = render.RenderReport()
    spec = engine.PageSpec()
    backend, texts = render.draw_layout(
        doc, psp, engine.EzdxfBackend._build_config(spec), report, **kw)
    boxes = [r.bbox() for r in backend.records]
    return report, boxes, texts


def test_views() -> None:
    """A tilted view shows the model from the side, in the right place."""
    for direction, wide, high in (((0, 0, 1), 10, 6), ((1, 0, 0), 6, 3),
                                  ((0, -1, 0), 10, 3)):
        doc, psp = _model_and_sheet(direction)
        report, boxes, _ = _drawn(doc, psp)
        view = [b for b in boxes if b.extmax.y > 1]
        w = max(b.extmax.x for b in view) - min(b.extmin.x for b in view)
        h = max(b.extmax.y for b in view) - min(b.extmin.y for b in view)
        chk("view along %s is %g wide and %g high (%.3f, %.3f)"
            % (direction, wide, high, w, h),
            abs(w - wide) < 1e-6 and abs(h - high) < 1e-6
            and report.views_drawn == 1)
    doc, psp = _model_and_sheet((1, 0, 0))
    for vp in psp.query("VIEWPORT"):
        vp.dxf.discard("view_height")
    report, _, _ = _drawn(doc, psp)
    chk("a view that cannot be drawn is reported, not passed over",
        report.views_drawn == 0 and bool(report.problems))


def test_r12_views() -> None:
    """The view record of an R12 DWG is read from the bytes."""
    def text(value):
        return b"\x00" + bytes([len(value)]) + value
    pts = struct.pack("<B3dB3d", 10, 1, 2, 3, 10, 1, 0, 0)
    reals = b"".join(struct.pack("<Bd", 40, v) for v in
                     (2 * math.pi, 80.0, 5.0, 6.0, 50.0, 0.0, 0.0))
    ints = b"".join(struct.pack("<Bh", 70, v) for v in
                    (0, 100, 1, 3, 0, 0, 0, 0, 1))
    xdata = (b"\x01\x00\x00" + text(b"MVIEW") + b"\x02\x00"
             + struct.pack("<Bh", 70, 16) + pts + reals + ints
             + b"\x03\x01\x00" + b"\x02\x01")
    body = struct.pack("<5dH", 9.0, 21.0, 0.0, 9.8, 9.9, 2)
    size = 8 + 1 + 2 + len(xdata) + len(body) + 2
    record = (struct.pack("<BBHHH", 24, 0x60, size, 0, 0) + b"\x06"
              + struct.pack("<H", len(xdata)) + xdata + body + b"\0\0")
    layers = b"".join(b"\0" + n.ljust(32, b"\0") + b"\0" * 8
                      for n in (b"0", b"HIDDENLAYER"))
    head = bytearray(b"AC1009".ljust(0x100, b"\0"))
    struct.pack_into("<HHHI", head, 0x36, 41, 2, 0, 0x100)
    path = Path(tempfile.mkdtemp()) / "r12.dwg"
    path.write_bytes(bytes(head) + layers + record)
    views = render.r12_saved_views(path)
    ok = len(views) == 1
    chk("one view found", ok)
    if ok:
        v = views[0]
        chk("direction, height and centre are right",
            v.direction == (1, 0, 0) and v.view_height == 80
            and v.view_center == (5, 6) and v.target == (1, 2, 3))
        chk("a stored turn of 2*pi is no turn", v.twist_deg == 0.0)
        chk("the frozen layer is named", v.frozen == ("HIDDENLAYER",))
        chk("the hide-on-plot mark is read", v.hide)
        chk("place and size on the sheet are right",
            (v.width, v.height, v.vid) == (9.8, 9.9, 2))


def test_r12_heights() -> None:
    """The height of an outline is read from the R12 DWG and put back."""
    def outline(height, handle, thick=None, extra=b""):
        flags = 0x80 | 4 | (8 if thick else 0) | (0x20 if handle else 0) \
            | (0x40 if extra else 0) | 1 | 2
        body = extra + b"\x07" + struct.pack("<H", 1) + struct.pack("<d", height)
        if thick:
            body += struct.pack("<d", thick)
        if handle:
            body += b"\x02" + handle.to_bytes(2, "big")
        body += b"\x01\0\0"
        return struct.pack("<BBHHH", 19, flags, 8 + len(body), 3, 1) + body

    def file(*records, release=b"AC1009"):
        # A line and an erased outline stand between, and must be stepped over.
        line = struct.pack("<BBHHH", 1, 4, 20, 0, 0) + struct.pack("<d", 99) + b"\0" * 4
        erased = bytearray(outline(55.0, 0x2FF))
        erased[0] |= 0x80
        body = line.join(records) + bytes(erased)
        head = bytearray(release.ljust(0x100, b"\0"))
        struct.pack_into("<4I", head, 0x14, 0x100, 0x100 + len(body),
                         0x100 + len(body), 0x40000000)
        path = Path(tempfile.mkdtemp()) / "r12.dwg"
        path.write_bytes(bytes(head) + body)
        return path

    xdata = b"\x02" + struct.pack("<H", 5) + b"12345"
    found = render.r12_elevations(file(
        outline(5.75, 0x2A1, -11.5), outline(-7.0, 0x2A2, extra=xdata),
        outline(0.0, 0x2A3)))
    chk("heights by handle, with thickness and extended data (%s)" % found,
        found == {0x2A1: 5.75, 0x2A2: -7.0})
    # "Attributes follow" (0x80) is set on every outline and is not a handle.
    chk("an outline without a handle is not given one", render.r12_elevations(
        file(outline(3.0, None))) == {None: 3.0})
    chk("nothing for another release", render.r12_elevations(
        file(outline(5.75, 0x2A1), release=b"AC1015")) == {})
    chk("a cut-off file does no harm", render.r12_elevations(
        Path(_short(file(outline(5.75, 0x2A1))))) in ({}, {0x2A1: 5.75}))
    doc = ezdxf.new("R12")
    msp = doc.modelspace()
    flat = msp.add_polyline2d([(0, 0), (1, 0), (1, 1)])
    solid = msp.add_polyline3d([(0, 0, 0), (1, 0, 0), (1, 1, 5)])
    report = render.RenderReport()
    moved = render.restore_elevations(doc, {
        int(flat.dxf.handle, 16): 5.75, int(solid.dxf.handle, 16): 3.0}, report)
    chk("the flat outline moves, one drawn in space does not",
        moved == 1 and flat.dxf.elevation.z == 5.75
        and not solid.dxf.get("elevation") and not report.problems)
    render.restore_elevations(doc, {0xFFFF: 2.0, None: 1.0}, report)
    chk("a height nobody claims is reported (%s)" % report.problems,
        len(report.problems) == 1 and "2" in report.problems[0])


def _short(path: Path) -> Path:
    """The same file without its last bytes."""
    path.write_bytes(path.read_bytes()[:-60])
    return path


# %% Layers
def test_layer_rules() -> None:
    """What AutoCAD hides is hidden, and nothing else."""
    def shown(folder) -> str:
        """Which of the marks A to F are on the page: columns of 10 units."""
        with pymupdf.open(next(folder.glob("*.pdf"))) as pdf:
            page = pdf[0]
            pix = page.get_pixmap(dpi=36, colorspace=pymupdf.csGRAY)
            dots = np.frombuffer(pix.samples, np.uint8).reshape(
                pix.height, pix.stride)
            step = pix.width / 60.0
            inside = lambda x0, x1: (dots[int(8 * step):int(32 * step),
                                          int(x0 * step):int(x1 * step)]
                                     < 160).any()
            return "".join(letter for n, letter in enumerate("ABCDEF")
                           if inside(10 * n + 2, 10 * n + 9))

    def drawing(sheet: bool = False):
        doc = ezdxf.new("R2010")
        for name in ("COLD", "DARK", "NOPLOT", "PART"):
            doc.layers.add(name)
        doc.layers.get("COLD").freeze()
        doc.layers.get("DARK").off()
        doc.layers.get("NOPLOT").dxf.plot = 0
        # One line on a visible layer of its own, one on layer 0.
        block = doc.blocks.new("MARK")
        block.add_line((4, 10), (4, 30), {"layer": "PART", "lineweight": 100})
        inner = doc.blocks.new("NEST")
        inner.add_blockref("MARK", (0, 0), {"layer": "0"})
        zero = doc.blocks.new("ZERO")
        zero.add_line((4, 10), (4, 30), {"layer": "0", "lineweight": 100})
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (60, 0), (60, 40), (0, 40)], close=True)
        for n, (name, layer) in enumerate((
                ("MARK", "PART"),       # A  plain
                ("MARK", "COLD"),       # B  frozen: all of it goes
                ("NEST", "COLD"),       # C  the same, one block deeper
                ("MARK", "DARK"),       # D  off: its own layer is on, stays
                ("ZERO", "DARK"))):     # E  off: layer 0 follows the block
            msp.add_blockref(name, (10 * n, 0), {"layer": layer})
        msp.add_line((54, 10), (54, 30), {"layer": "NOPLOT", "lineweight": 100})
        return doc

    _row, out = convert(drawing(), layouts="model")
    chk("frozen, off and non-plotting layers as in AutoCAD (%s)" % shown(out),
        shown(out) == "AD")
    # The same in a view that freezes a layer for itself alone.
    doc = drawing()
    doc.layers.get("COLD").thaw()
    page = doc.layout("Layout1")
    page.page_setup(size=(60, 40), margins=(0, 0, 0, 0), units="inch")
    view = page.add_viewport((30, 20), (60, 40), (30, 20), 40)
    view.frozen_layers = ["COLD"]
    _row, out = convert(doc, layouts="Layout1")
    chk("the same for a layer frozen in one view (%s)" % shown(out),
        shown(out) == "AD")


def test_stored_extents() -> None:
    """The remark about objects AutoCAD does not show."""
    for right, word in ((60.0, False), (30.0, True)):
        doc = ezdxf.new()
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (60, 0), (60, 40), (0, 40)], close=True)
        doc.header["$EXTMIN"], doc.header["$EXTMAX"] = (0, 0, 0), (right, 40, 0)
        box = ezdxf.math.BoundingBox([(0, 0), (60, 40)])
        chk("stored extents to %g: %s" % (right, "a remark" if word else
                                          "nothing to say"),
            bool(render.beyond_stored_extents(doc, msp, box)) == word)
    for low, high in (((1e20, 1e20, 0), (-1e20, -1e20, 0)),
                      ((0, 0, 0), (420, 297, 0))):
        doc.header["$EXTMIN"], doc.header["$EXTMAX"] = low, high
        box = ezdxf.math.BoundingBox([(0, 0), (9000, 9000)])
        chk("placeholder extents %s say nothing" % (high[:2],),
            render.beyond_stored_extents(doc, msp, box) == "")


# %% Hidden lines
def test_hidden_lines() -> None:
    """Exact visibility against one square plate at z = 5."""
    plate = render.prepare_triangles([
        ((0, 0, 5), (10, 0, 5), (10, 10, 5)),
        ((0, 0, 5), (10, 10, 5), (0, 10, 5))])

    def shown(a, b):
        return render.visible_parts(np.array(a, float), np.array(b, float),
                                    plate, 1e-6)

    def total(parts):
        return sum(e - s for s, e in parts)
    chk("a line in front is whole", shown((-5, 5, 9), (15, 5, 9)) == [(0, 1)])
    parts = shown((-5, 4, 1), (15, 4, 1))
    chk("a line behind keeps only its ends (%s)" % (parts,),
        len(parts) == 2 and abs(total(parts) - 0.5) < 1e-5)
    chk("a line on the plate stays", total(shown((1, 4, 5), (9, 4, 5))) == 1)
    parts = shown((5, 4, 0), (5, 4.0001, 10))
    chk("a line piercing the plate is cut at the plate",
        abs(total(parts) - 0.5) < 1e-3)
    chk("a line beside the plate is whole",
        shown((20, 0, 0), (20, 9, 0)) == [(0, 1)])
    # The same with brute force, on random plates and lines.
    rng = np.random.default_rng(6)
    worst = 0.0
    for _ in range(60):
        tris = rng.uniform(0, 10, (6, 3, 3))
        ready = render.prepare_triangles(tris)
        a, b = rng.uniform(-2, 12, (2, 3))
        t = (np.arange(4000) + 0.5) / 4000
        points = a + t[:, None] * (b - a)
        covered = np.zeros(4000, bool)
        for tri in tris:
            m = np.array([tri[1] - tri[0], tri[2] - tri[0]])[:, :2].T
            if abs(np.linalg.det(m)) < 1e-9:
                continue
            uv = np.linalg.solve(m, (points[:, :2] - tri[0, :2]).T)
            z = tri[0, 2] + uv[0] * (tri[1, 2] - tri[0, 2]) \
                + uv[1] * (tri[2, 2] - tri[0, 2])
            covered |= ((uv[0] > 0) & (uv[1] > 0) & (uv.sum(axis=0) < 1)
                        & (z > points[:, 2]))
        parts = render.visible_parts(a, b, ready, 1e-9)
        worst = max(worst, abs(total(parts) - (1 - covered.mean())))
    chk("60 random scenes agree with brute force (worst %.4f)" % worst,
        worst < 0.002)


def _seen(build, direction=(0, 0, 1), hide=False, frozen=()):
    """Lines and filled areas of one view, moved to the view's own corner."""
    doc = ezdxf.new("R2010")
    build(doc, doc.modelspace())
    psp = doc.layout("Layout1")
    for vp in list(psp.query("VIEWPORT")):
        psp.delete_entity(vp)
    vp = psp.add_viewport((0, 0), (40, 40), (0, 0), 40, status=2)
    vp.dxf.id = 2
    vp.dxf.view_direction_vector = direction
    vp.frozen_layers = list(frozen)
    vp._d2p_hide = hide
    report = render.RenderReport()
    backend, _texts = render.draw_layout(
        doc, psp, engine.EzdxfBackend._build_config(engine.PageSpec()), report)
    boxes, ink, fills = [], 0.0, 0
    for record in backend.records:
        boxes.append(record.bbox())
        kind = type(record).__name__
        if kind == "SolidLinesRecord":
            ends = record.lines.vertices()
            ink += sum(a.distance(b) for a, b in zip(ends[::2], ends[1::2]))
        elif kind == "PathRecord":
            ends = list(record.path.to_path().flattening(0.001))
            ink += sum(a.distance(b) for a, b in zip(ends, ends[1:]))
        elif kind == "PointsRecord" and len(record.points) == 2:
            ends = record.points.vertices()
            ink += ends[0].distance(ends[1])
        else:
            fills += 1
    wide = max(b.extmax.x for b in boxes) - min(b.extmin.x for b in boxes) \
        if boxes else 0.0
    high = max(b.extmax.y for b in boxes) - min(b.extmin.y for b in boxes) \
        if boxes else 0.0
    return wide, high, ink, fills


def test_thickness() -> None:
    """An outline with a thickness is a plate."""
    def plate(_doc, msp):
        msp.add_lwpolyline([(0, 0), (10, 0), (10, 6), (0, 6)], close=True,
                           dxfattribs={"thickness": 2, "elevation": 3})
    wide, high, ink, _ = _seen(plate)
    chk("from above it is its outline and nothing more (%g x %g, %g)"
        % (wide, high, ink), (wide, high) == (10, 6) and abs(ink - 32) < 1e-6)
    wide, high, ink, _ = _seen(plate, (0, -1, 0))
    chk("from the front it is as high as it is thick (%g x %g)" % (wide, high),
        abs(wide - 10) < 1e-6 and abs(high - 2) < 1e-6)
    _w, _h, whole, _ = _seen(plate, (1, -1, 1))
    _w, _h, front, _ = _seen(plate, (1, -1, 1), hide=True)
    # HIDE leaves out nothing: an outline has sides, but no top or bottom.
    chk("its sides hide what is behind them (%.2f of %.2f)" % (front, whole),
        0.5 * whole < front < whole - 1)

    def rod(_doc, msp):
        msp.add_circle((0, 0), 3, dxfattribs={"thickness": 8})
    wide, high, _ink, _ = _seen(rod, (0, -1, 0))
    chk("a circle with a thickness is a cylinder (%.4g x %.4g)" % (wide, high),
        abs(wide - 6) < 1e-6 and abs(high - 8) < 1e-6)

    def solid(_doc, msp):
        msp.add_solid([(0, 0), (10, 0), (0, 6), (10, 6)])
    chk("a solid is filled when seen square on",
        _seen(solid)[3] == 1 and _seen(solid, (0, 0, -1))[3] == 1)
    chk("and an outline when tilted or with hidden lines removed",
        _seen(solid, (1, 0, 1))[3] == 0 and _seen(solid, hide=True)[3] == 0)


def test_all_lettering() -> None:
    """Every string is drawn and can be found, whatever its direction."""
    nearly = (2.34187669256869e-17, 2.152141312383726e-17, 1.0)
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (43, 0), (43, 33), (0, 33)], close=True)
    msp.add_text("PLATE", height=1, dxfattribs={
        "extrusion": nearly}).set_placement((5, 5))
    msp.add_mtext("SHEAR TAB", dxfattribs={
        "extrusion": nearly, "insert": (5, 10), "char_height": 1})
    part = doc.blocks.new("LIST")
    part.add_text("ACTUATOR", height=1, dxfattribs={
        "extrusion": nearly}).set_placement((0, 0))
    msp.add_blockref("LIST", (5, 15))
    slanted = msp.add_text("SLANTED", height=1, dxfattribs={
        "extrusion": (0, -1, 1)})
    slanted.dxf.insert = slanted.ocs().from_wcs((5, 20, 0))
    row, out = convert(doc, ocr="auto")
    with pymupdf.open(next(out.glob("*.pdf"))) as pdf:
        page = pdf[0]
        words = page.get_text().split()
        spot = {w[4]: pymupdf.Rect(w[:4]) for w in page.get_text("words")}
        pix = page.get_pixmap(dpi=72, colorspace=pymupdf.csGRAY)
        dots = np.frombuffer(pix.samples, np.uint8).reshape(
            pix.height, pix.stride)
    for word in ("PLATE", "SHEAR", "ACTUATOR", "SLANTED"):
        box = spot.get(word)
        ink = box is not None and (dots[int(box.y0):int(box.y1) + 1,
                                        int(box.x0):int(box.x1) + 1]
                                   < 160).sum() > 20
        chk("%s is drawn and can be found" % word, word in words and bool(ink))
    chk("and the page is complete", row["status"] == "ok")
    flat = spot["PLATE"].height
    chk("slanted lettering is lower (%.1f, flat %.1f)"
        % (spot["SLANTED"].height, flat), spot["SLANTED"].height < 0.9 * flat)
    _w, high, ink, _fills = _seen(lambda _d, m: m.add_text(
        "EDGE", height=2), (0, -1, 0))
    chk("lettering seen edge on is a line (%.3g high, %.3g long)"
        % (high, ink), high < 1e-6 and ink > 1)


def test_nothing_lost_silently() -> None:
    """What cannot be drawn makes the page incomplete, with the reason."""
    def cube(msp, layer="0"):
        from ezdxf.acis import api as acis
        from ezdxf.render import forms
        made = msp.add_3dsolid(dxfattribs={"layer": layer})
        acis.export_dxf(made, [acis.body_from_mesh(forms.cube())])

    def solid(_doc, msp):
        cube(msp)
        cube(msp)

    def picture(doc, msp):
        linked = doc.add_image_def("gone.png", (100, 100))
        msp.add_image(linked, (1, 1), (5, 5))

    def external(doc, msp):
        doc.add_xref_def("other.dwg", "OTHER")
        msp.add_blockref("OTHER", (0, 0))
    for build, words in ((solid, "2 3DSOLID"), (picture, "linked picture"),
                         (external, "external drawing")):
        doc = ezdxf.new("R2010")
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (43, 0), (43, 33), (0, 33)], close=True)
        build(doc, msp)
        row, out = convert(doc)
        chk("%s: %s, %s" % (build.__name__, row["status"], row["problems"]),
            row["status"] == "partial" and words in row["problems"]
            and bool(list(out.glob("*.pdf"))))
    doc = ezdxf.new("R2010")
    doc.layers.add("COLD").freeze()
    doc.modelspace().add_line((0, 0), (43, 33))
    cube(doc.modelspace(), "COLD")
    row, _out = convert(doc)
    chk("a hidden solid is no loss", row["status"] == "ok")


def test_what_hides() -> None:
    """Which objects hide a line behind them, and on which layers."""
    def scene(kind="CIRCLE", layer="LID", block=False):
        def build(doc, msp):
            for name in ("LID", "BEHIND"):
                doc.layers.add(name)
            doc.layers.add("OFF").off()
            doc.layers.add("COLD").freeze()
            msp.add_line((-8, 1, 0), (8, 1, 0), {"layer": "BEHIND"})
            home = doc.blocks.new("LIDS") if block else msp
            look = {"layer": layer}
            if kind == "CIRCLE":
                home.add_circle((0, 0, 5), 4, look)
            elif kind == "SOLID":
                home.add_solid([(-4, -4, 5), (4, -4, 5), (-4, 4, 5), (4, 4, 5)],
                               look)
            elif kind == "OUTLINE":
                home.add_lwpolyline([(-4, -4), (4, -4), (4, 4), (-4, 4)],
                                    close=True, dxfattribs={
                                        **look, "elevation": 5})
            if block:
                msp.add_blockref("LIDS", (0, 0))
        return build

    def left(frozen=(), **kw) -> float:
        """How much of the 16 long line is drawn."""
        lid = scene(**kw)
        with_line = _seen(lid, hide=True, frozen=frozen)[2]
        without = _seen(lid, hide=True, frozen=[*frozen, "BEHIND"])[2]
        return with_line - without
    chord = 2 * math.sqrt(4 ** 2 - 1)
    for words, want, options in (
            ("a circle hides", 16 - chord, {}),
            ("a solid hides", 8, {"kind": "SOLID"}),
            ("a plain outline does not", 16, {"kind": "OUTLINE"}),
            ("a circle on a layer that is off still hides", 16 - chord,
             {"layer": "OFF"}),
            ("a circle on a frozen layer does not", 16, {"layer": "COLD"}),
            ("a circle on a layer frozen in this view does not", 16,
             {"frozen": ["LID"]}),
            ("nor when it is part of a block", 16,
             {"frozen": ["LID"], "block": True}),
            ("a circle in a block hides", 16 - chord, {"block": True})):
        got = left(**options)
        chk("%s (%.3f of 16)" % (words, got), abs(got - want) < 0.02)


def test_view_layers_in_blocks() -> None:
    """A layer frozen in one view is not drawn there, in blocks either."""
    def build(doc, msp):
        doc.layers.add("ONCE")
        part = doc.blocks.new("PART")
        part.add_line((0, 0), (5, 0), {"layer": "0"})
        part.add_line((0, 0), (0, 9), {"layer": "ONCE"})
        msp.add_blockref("PART", (0, 0))
    chk("drawn where the layer is on", _seen(build)[:2] == (5, 9))
    chk("not drawn where the view freezes it",
        _seen(build, frozen=["ONCE"])[:2] == (5, 0))
    chk("the same from the side", _seen(
        build, (0, -1, 1), frozen=["ONCE"])[1] < 1e-9)


def test_invisible_edges() -> None:
    """Mesh edges marked invisible are not drawn."""
    doc = ezdxf.new("R2000")
    mesh = doc.modelspace().add_polyface()
    mesh.append_faces([[(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)]])
    faces = [v for v in mesh.vertices if v.is_face_record]
    _, boxes, _ = _drawn(doc, doc.modelspace())
    chk("a plain mesh face has four edges", len(boxes) == 4)
    faces[0].dxf.vtx1 = -abs(faces[0].dxf.vtx1)
    _, boxes, _ = _drawn(doc, doc.modelspace())
    chk("an edge marked invisible is left out", len(boxes) == 3)


# %% Text
def test_text_layer() -> None:
    """The text can be found, sits on its outline, and changes nothing."""
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (34, 0), (34, 22), (0, 22)], close=True)
    msp.add_text("BRACKET 6061-T6", height=0.5).set_placement((3, 4))
    msp.add_text("UPWARDS", height=0.5, rotation=90).set_placement((20, 6))
    msp.add_text("%%c12.5 %%p0.1", height=0.5).set_placement((3, 9))
    row, out = convert(doc, ocr="auto")
    path = next(out.glob("*.pdf"))
    with pymupdf.open(path) as pdf:
        page = pdf[0]
        found = page.search_for("BRACKET 6061-T6")
        chk("the text can be searched", len(found) == 1)
        x, y = found[0].x0 / 72, (page.rect.height - found[0].y1) / 72
        chk("and lies on the lettering (%.2f, %.2f)" % (x, y),
            abs(x - 3) < 0.2 and abs(y - 4) < 0.35)
        chk("upright text is found", bool(page.search_for("UPWARDS")))
        chk("the diameter sign survives", "\u00d812.5" in page.get_text())
        with_text = page.get_pixmap(dpi=100).samples
        chk("the page has a bookmark", len(pdf.get_toc()) == 1)
    row, out = convert(doc, ocr="off")
    with pymupdf.open(next(out.glob("*.pdf"))) as pdf:
        chk("the picture is the same without the text layer",
            pdf[0].get_pixmap(dpi=100).samples == with_text)
        chk("--ocr off writes no text", not pdf[0].get_text().strip())
    row, out = convert(doc, raster_dpi=150, ocr="auto")
    with pymupdf.open(next(out.glob("*.pdf"))) as pdf:
        chk("a resolution turns the page into an image",
            len(pdf[0].get_images()) == 1 and not pdf[0].get_drawings())
        chk("and it can still be searched",
            bool(pdf[0].search_for("BRACKET")))


def test_ocr() -> None:
    """A picture of text becomes searchable; the picture stays the same."""
    engines = ocr.engines_available()
    chk("Tesseract needs no installed program", "tesseract" in engines)
    folder = Path(tempfile.mkdtemp())
    drawn = pymupdf.open()
    page = drawn.new_page(width=600, height=300)
    page.insert_text((40, 80), "GREEN BANK FLANGE", fontsize=22)
    page.insert_text((40, 160), "DRAWING 121284", fontsize=22)
    pix = page.get_pixmap(dpi=200)
    for name in ("tesseract", "rapidocr"):
        if name not in engines:
            print("  SKIP  %s is not installed" % name)
            RESULTS["skip"] += 1
            continue
        scan = pymupdf.open()
        sheet = scan.new_page(width=600, height=300)
        sheet.insert_image(sheet.rect, pixmap=pix)
        path = folder / (name + ".pdf")
        scan.save(path)
        with pymupdf.open(path) as pdf:
            before = pdf[0].get_pixmap(dpi=100).samples
        told = ocr.add_ocr(path, "auto", engine=name)
        with pymupdf.open(path) as pdf:
            text = pdf[0].get_text()
            chk("%s: %s" % (name, told),
                "FLANGE" in text and "121284" in text)
            where = pdf[0].search_for("121284")
            chk("%s: the word is where it is seen" % name,
                bool(where) and abs(where[0].y1 - 160) < 12
                and 120 < where[0].x0 < 200)
            chk("%s: the picture is unchanged" % name,
                pdf[0].get_pixmap(dpi=100).samples == before)
        chk("%s: a page that has text is left alone" % name,
            ocr.add_ocr(path, "auto", engine=name) == "")


# %% Files
def test_resume_names() -> None:
    """Only a drawing's own PDFs count as its output."""
    folder = Path(tempfile.mkdtemp())
    for name in ("s001-2a.pdf", "s001__Layout1.pdf", "s0010.pdf"):
        (folder / name).write_bytes(b"x" * 2000)
    got = [p.name for p in engine.existing_outputs(Path("s001.dwg"), folder)]
    chk("s001 owns s001__Layout1 only", got == ["s001__Layout1.pdf"])


def test_made_by() -> None:
    """Every PDF names its release, and resume makes outdated ones again."""
    import dwg2pdf_runner as runner
    from PIL import Image

    doc = ezdxf.new()
    doc.modelspace().add_lwpolyline([(0, 0), (43, 0), (43, 33), (0, 33)],
                                    close=True)
    row, out = convert(doc)
    source, pdf = Path(row["source"]), next(out.glob("*.pdf"))
    picture = source.with_name("scan.png")
    Image.new("L", (400, 300), 200).save(picture)

    def about(path) -> dict:
        with pymupdf.open(str(path)) as opened:
            return opened.metadata

    def write(target, creator, producer, bookmark=True) -> Path:
        with pymupdf.open() as new:
            new.new_page().insert_text((72, 72), "page " * 300)
            new.set_metadata({"creator": creator, "producer": producer})
            if bookmark:
                new.set_toc([[1, "sheet", 1]])
            new.save(str(target), deflate=False)
        os.utime(target, (source.stat().st_mtime + 60,) * 2)
        return target
    mark = "dwg2pdf " + engine.__revision__
    chk("the PDF names the release and the engine (%s)" % about(pdf)["creator"],
        about(pdf)["creator"].startswith(mark + " ("))
    os.utime(pdf, (source.stat().st_mtime + 60,) * 2)
    chk("and counts as done", engine.resume_state(source, out) == "")
    for creator, producer, want in (
            ("dwg2pdf 0.7.1 (libredwg+ezdxf)", "x", True),
            ("dwg2pdf 0.8.0 (libredwg+ezdxf)", "x", True),
            ("dwg2pdf 0.8.1 (libredwg+ezdxf)", "x", False),
            ("dwg2pdf 0.10.0 (libredwg+ezdxf)", "x", False),
            ("ezdxf 1.4.5", "PyMuPDF 2.3", True),       # up to 0.7.1
            ("AutoCAD 2025", "pdfplot16.hdi", False),   # plotted by hand
            ("", "", False)):
        got = engine.outdated(write(pdf, creator, producer), source)
        chk("drawing by %r: %s" % (creator, got or "kept"), bool(got) == want)
    for creator, marked, want in (("", False, True), ("", True, False),
                                  ("dwg2pdf 0.7.1 (image)", True, False)):
        got = engine.outdated(write(pdf, creator, "", marked), picture)
        chk("image by %r, %s bookmark: %s" % (
            creator, "with" if marked else "no", got or "kept"),
            bool(got) == want)
    write(pdf, "dwg2pdf 0.7.1 (ezdxf)", "x")
    chk("--keep-old leaves it",
        engine.resume_state(source, out, keep_old=True) == "")
    job = {"source": str(source), "out_dir": str(out), "engines": ["ezdxf"],
           "spec": engine.dataclasses.asdict(engine.PageSpec(ocr="off")),
           "timeout": 60, "settings": None, "skip_existing": True}
    kept = runner.convert_in_private(engine, {**job, "keep_old": True})
    chk("so it is skipped", kept["status"] == "skipped"
        and "0.7.1" in about(pdf)["creator"])
    made = runner.convert_in_private(engine, {**job, "keep_old": False})
    chk("otherwise it is made again, and the row says why (%s)" % made["notes"],
        made["status"] == "ok" and "0.7.1" in made["notes"]
        and about(pdf)["creator"].startswith(mark))
    # An older release chose another layout: its page keeps its name.
    pdf.unlink()
    other = write(out / "sheet__Layout7.pdf", "ezdxf 1.4.5", "PyMuPDF 2.3")
    made = runner.convert_in_private(engine, {**job, "keep_old": False})
    chk("a leftover page under another name is mentioned (%s)" % made["notes"],
        made["status"] == "ok" and other.name in made["notes"])
    os.utime(pdf, (source.stat().st_mtime + 60,) * 2)
    chk("and does not cause another conversion",
        engine.resume_state(source, out) == "")
    pdf.unlink()
    chk("without a good page it does",
        bool(engine.resume_state(source, out)))
    other.unlink()
    pdf.write_bytes(b"%PDF-1.7 half a file" * 200)
    chk("a PDF that cannot be opened is made again",
        bool(engine.resume_state(source, out)))


def test_cut_off() -> None:
    """A DXF without its end marker is recognised."""
    folder = Path(tempfile.mkdtemp())
    whole, cut = folder / "a.dxf", folder / "b.dxf"
    ezdxf.new().saveas(whole)
    cut.write_bytes(whole.read_bytes()[:-2000])
    chk("a complete DXF is accepted", not render.dxf_is_cut_off(whole))
    chk("a cut-off DXF is reported", render.dxf_is_cut_off(cut))


def test_partial_is_not_ok() -> None:
    """A result with something missing says so and keeps its page."""
    doc, psp = _model_and_sheet((1, 0, 0))
    for vp in psp.query("VIEWPORT"):
        vp.dxf.view_height = 0
    row, out = convert(doc, layouts="Layout1")
    chk("status is 'partial', with the reason",
        row["status"] == "partial" and "could not be drawn" in row["problems"])
    chk("the page is kept", bool(list(out.glob("*.pdf"))))
    # A later run skips it, and must not make it look complete.
    import check_output as check
    import dwg2pdf_runner as runner
    pdf = next(out.glob("*.pdf"))
    os.utime(pdf, (Path(row["source"]).stat().st_mtime + 60,) * 2)
    job = {"source": row["source"], "out_dir": str(out), "engines": ["ezdxf"],
           "spec": engine.dataclasses.asdict(engine.PageSpec(ocr="off")),
           "timeout": 60, "settings": None, "skip_existing": True,
           "keep_old": False}
    later = runner.convert_in_private(engine, job)
    chk("skipped later, it is still known as incomplete (%s)"
        % later["problems"], later["status"] == "skipped"
        and later["problems"] == row["problems"])
    why = check.reasons(later, check.look(str(pdf)))
    chk("and listed by check_output.py", any("incomplete" in w for w in why))
    whole = {**later, "problems": ""}
    chk("a complete page that was skipped is not listed for that",
        not any("skipped" in w or "incomplete" in w
                for w in check.reasons(whole, check.look(str(pdf)))))


def test_progress() -> None:
    """The bar moves while a sheet is being drawn, and never backwards."""
    doc = ezdxf.new()
    for i in range(400):
        doc.modelspace().add_line((i % 20, i // 20), (i % 20 + 1, i // 20))
    seen = []
    engine.STAGE_HOOK = lambda text, f: seen.append((text, f))
    try:
        convert(doc)
    finally:
        engine.STAGE_HOOK = None
    drawing = [f for text, f in seen if text == "drawing Model"]
    chk("%d steps, from %.2f to %.2f" % (len(drawing), drawing[0],
                                         drawing[-1]),
        len(drawing) > 10 and drawing == sorted(drawing)
        and 0.2 <= drawing[0] and drawing[-1] <= 0.9)


def main() -> int:
    """Run every check."""
    for test in (test_page_size, test_title_block_rules, test_strays_and_blank,
                 test_views, test_r12_views, test_r12_heights,
                 test_layer_rules, test_stored_extents, test_hidden_lines,
                 test_all_lettering, test_nothing_lost_silently,
                 test_thickness, test_what_hides, test_view_layers_in_blocks,
                 test_invisible_edges,
                 test_text_layer, test_ocr, test_resume_names, test_made_by,
                 test_cut_off,
                 test_partial_is_not_ok, test_progress):
        print(test.__name__)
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
