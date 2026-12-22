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
import struct
import sys
import tempfile
from pathlib import Path

import ezdxf
import numpy as np
import pymupdf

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
    for test in (test_page_size, test_strays_and_blank, test_views,
                 test_r12_views, test_hidden_lines, test_invisible_edges,
                 test_text_layer, test_ocr, test_resume_names, test_cut_off,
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
    sys.exit(main())
