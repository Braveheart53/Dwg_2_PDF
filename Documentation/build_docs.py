#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Builds the dwg2pdf manual: figures, option table, bookmarked PDF.

    python Documentation/build_docs.py

Each figure is described once, as boxes and arrows in inches, and written as

* ``figures/NAME.drawio``  for draw.io / diagrams.net
* ``figures/NAME.vsdx``    for Microsoft Visio
* ``figures/NAME.pdf``     for the manual

The option table comes from the program's own parser, so it cannot go stale.
Needs LuaLaTeX, PyMuPDF and the dwg2pdf files in the folder above.
"""
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %% Imports
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "support")]
FIGURES = HERE / "figures"

# %% Figures
#: kind -> (fill, line)
LOOK = {"in": ("#E8F1FA", "#2F6DA8"), "work": ("#FFFFFF", "#444444"),
        "acad": ("#FBEFE3", "#B5651D"), "out": ("#E9F5EA", "#3B7D3F"),
        "wait": ("#F1ECF8", "#6A4C9C")}

#: name -> (title, width, height, boxes, arrows).  Boxes: id, kind, left, top,
#: width, height, text.  Arrows: from, to, label, points on the way.
DIAGRAMS = {
    "engines": ("What happens to a drawing", 11.6, 6.3, [
        ("dwg", "in", 0.2, 0.5, 1.7, 0.7, "DWG"),
        ("dxf", "in", 0.2, 2.1, 1.7, 0.7, "DXF"),
        ("img", "in", 0.2, 5.3, 1.7, 0.7, "TIFF, PNG, JPEG ..."),
        ("libre", "work", 2.7, 0.5, 2.1, 0.7, "LibreDWG\ndecodes to DXF"),
        ("ezdwg", "work", 6.1, 0.5, 2.1, 0.7, "ezdwg\nsecond reader"),
        ("draw", "work", 2.7, 2.0, 2.1, 0.9,
         "ezdxf draws sheet,\nviews and text"),
        ("check", "work", 6.1, 2.0, 2.1, 0.9,
         "Checks: cut off, lost\npoints, views, blank"),
        ("acc", "acad", 6.1, 3.7, 2.1, 0.7, "AutoCAD core console"),
        ("com", "acad", 2.7, 3.7, 2.1, 0.7, "Full AutoCAD"),
        ("ocr", "work", 2.7, 5.3, 2.1, 0.7,
         "OCR, only for pages\nwithout text"),
        ("pdf", "out", 9.6, 2.0, 1.8, 0.9, "PDF, searchable,\nbookmarked"),
    ], [
        ("dwg", "libre", "", []), ("libre", "ezdwg", "cannot read", []),
        ("libre", "draw", "", []), ("dxf", "draw", "", []),
        ("ezdwg", "draw", "", [(7.15, 1.6), (4.3, 1.6)]),
        ("draw", "check", "", []), ("check", "pdf", "complete", []),
        ("check", "acc", "still incomplete", []), ("acc", "com", "failed", []),
        ("acc", "pdf", "", [(10.05, 4.05)]),
        ("com", "pdf", "", [(3.75, 4.8), (10.5, 4.8)]),
        ("img", "ocr", "", []), ("ocr", "pdf", "", [(10.95, 5.65)]),
    ]),
    "processes": ("One process per file", 11.6, 4.7, [
        ("gui", "in", 0.2, 0.4, 2.1, 0.8, "Window\ndwg2pdf_gui.py"),
        ("cli", "in", 0.2, 1.8, 2.1, 0.8, "Command line\ndwg2pdf.py"),
        ("run", "work", 3.6, 1.1, 2.2, 0.9,
         "Runner\ndwg2pdf_runner.py"),
        ("w1", "work", 8.6, 0.2, 2.8, 0.7, "Worker 1: drawing A"),
        ("w2", "work", 8.6, 1.2, 2.8, 0.7, "Worker 2: drawing B"),
        ("w3", "work", 8.6, 2.2, 2.8, 0.7, "Worker N: drawing ..."),
        ("aside", "wait", 3.6, 3.4, 2.2, 0.9,
         "Set aside:\nskipped, or too slow"),
        ("pdf", "out", 8.6, 3.5, 2.8, 0.7, "Finished PDFs,\nmanifest"),
    ], [
        ("gui", "run", "", []), ("cli", "run", "", []),
        ("run", "w1", "", []), ("run", "w2", "drawing out, progress back", []),
        ("run", "w3", "", []), ("w3", "pdf", "moved into place", []),
        ("run", "aside", "Skip / time limit", []),
        ("aside", "run", "again after all others",
         [(3.0, 3.85), (3.0, 1.85)]),
    ]),
}


def ends(boxes, arrow):
    """The points of an arrow, from edge to edge."""
    by_id = {b[0]: b for b in boxes}
    a, b = by_id[arrow[0]], by_id[arrow[1]]

    def centre(box):
        return box[2] + box[4] / 2, box[3] + box[5] / 2

    def edge(box, toward):
        cx, cy = centre(box)
        dx, dy = toward[0] - cx, toward[1] - cy
        # Leave straight up, down or sideways when the other end lies within
        # the box's width or height; otherwise aim at the centre.
        if abs(dx) < box[4] / 2 - 0.05:
            return toward[0], cy + (box[5] / 2 if dy > 0 else -box[5] / 2)
        if abs(dy) < box[5] / 2 - 0.05:
            return cx + (box[4] / 2 if dx > 0 else -box[4] / 2), toward[1]
        s = min(box[4] / 2 / abs(dx), box[5] / 2 / abs(dy))
        return cx + s * dx, cy + s * dy
    way = list(arrow[3])
    first = way[0] if way else centre(b)
    last = way[-1] if way else centre(a)
    if not way:
        start = edge(a, first)
        return [start, edge(b, start)]
    return [edge(a, first), *way, edge(b, last)]


def label_spot(points):
    """Middle of the longest part of an arrow, and whether it is level."""
    best = max(zip(points, points[1:]), key=lambda p: abs(
        p[0][0] - p[1][0]) + abs(p[0][1] - p[1][1]))
    (x0, y0), (x1, y1) = best
    return (x0 + x1) / 2, (y0 + y1) / 2, abs(y0 - y1) < 0.3


def write_drawio(name, title, width, height, boxes, arrows):
    """An uncompressed draw.io file; 100 units per inch."""
    cells = []
    for key, kind, x, y, w, h, text in boxes:
        fill, line = LOOK[kind]
        cells.append(
            '<mxCell id="%s" value="%s" style="rounded=1;arcSize=8;'
            'whiteSpace=wrap;html=1;fillColor=%s;strokeColor=%s;'
            'fontColor=#1A1A1A;fontSize=12;" vertex="1" parent="1">'
            '<mxGeometry x="%g" y="%g" width="%g" height="%g" as="geometry"/>'
            '</mxCell>' % (key, escape(text, {'"': "&quot;"}).replace(
                "\n", "&lt;br&gt;"), fill, line, x * 100, y * 100, w * 100,
                h * 100))
    by_id = {b[0]: b for b in boxes}
    for i, arrow in enumerate(arrows):
        points = ends(boxes, arrow)

        def fixed(box, p):
            return ((p[0] - box[2]) / box[4], (p[1] - box[3]) / box[5])
        out = fixed(by_id[arrow[0]], points[0])
        into = fixed(by_id[arrow[1]], points[-1])
        way = "".join('<mxPoint x="%g" y="%g"/>' % (px * 100, py * 100)
                      for px, py in arrow[3])
        cells.append(
            '<mxCell id="e%d" value="%s" style="endArrow=block;html=1;'
            'rounded=0;strokeColor=#444444;fontColor=#1A1A1A;fontSize=11;'
            'labelBackgroundColor=#FFFFFF;exitX=%.4f;exitY=%.4f;exitDx=0;'
            'exitDy=0;entryX=%.4f;entryY=%.4f;entryDx=0;entryDy=0;" edge="1" '
            'parent="1" source="%s" target="%s"><mxGeometry relative="1" '
            'as="geometry">%s</mxGeometry></mxCell>' % (
                i, escape(arrow[2]), *out, *into, arrow[0], arrow[1],
                '<Array as="points">%s</Array>' % way if way else ""))
    (FIGURES / (name + ".drawio")).write_text(
        '<mxfile host="dwg2pdf"><diagram id="%s" name="%s"><mxGraphModel '
        'dx="1000" dy="700" grid="1" gridSize="10" page="1" pageWidth="%g" '
        'pageHeight="%g"><root><mxCell id="0"/><mxCell id="1" parent="0"/>%s'
        '</root></mxGraphModel></diagram></mxfile>\n' % (
            name, escape(title), width * 100, height * 100, "".join(cells)),
        encoding="utf-8")


def write_vsdx(name, title, width, height, boxes, arrows):
    """A Visio drawing with real shapes and glued connectors."""
    ns = 'xmlns="http://schemas.microsoft.com/office/visio/2012/main" ' \
         'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/' \
         'relationships" xml:space="preserve"'
    shapes, connects, ids = [], [], {}

    def cell(n, v, extra=""):
        return '<Cell N="%s" V="%s"%s/>' % (n, v, extra)

    def text_part(size, colour="#1A1A1A"):
        return ('<Section N="Character"><Row IX="0">%s%s</Row></Section>'
                '<Section N="Paragraph"><Row IX="0">%s</Row></Section>' % (
                    cell("Color", colour), cell("Size", "%.6f" % (size / 72)),
                    cell("HorzAlign", 1)))
    for key, kind, x, y, w, h, text in boxes:
        fill, line = LOOK[kind]
        ids[key] = number = len(ids) + 1
        shapes.append(
            '<Shape ID="%d" NameU="%s" Type="Shape" LineStyle="0" '
            'FillStyle="0" TextStyle="0">%s<Section N="Geometry" IX="0">%s'
            '<Row T="RelMoveTo" IX="1">%s%s</Row>%s</Section>%s<Text>%s'
            '</Text></Shape>' % (
                number, key, "".join((
                    cell("PinX", x + w / 2), cell("PinY", height - y - h / 2),
                    cell("Width", w), cell("Height", h),
                    cell("LocPinX", w / 2, ' F="Width*0.5"'),
                    cell("LocPinY", h / 2, ' F="Height*0.5"'),
                    cell("Angle", 0), cell("LineWeight", 0.0139),
                    cell("LineColor", line), cell("LinePattern", 1),
                    cell("Rounding", 0.06), cell("FillForegnd", fill),
                    cell("FillPattern", 1), cell("VerticalAlign", 1))),
                cell("NoFill", 0) + cell("NoLine", 0),
                cell("X", 0), cell("Y", 0), "".join(
                    '<Row T="RelLineTo" IX="%d">%s%s</Row>' % (
                        i + 2, cell("X", px), cell("Y", py))
                    for i, (px, py) in enumerate(
                        ((1, 0), (1, 1), (0, 1), (0, 0)))),
                text_part(11), escape(text)))
    for arrow in arrows:
        points = [(px, height - py) for px, py in ends(boxes, arrow)]
        number = len(shapes) + 1
        (bx, by), (ex, ey) = points[0], points[-1]
        # A connector's own frame starts at its first point; size and sign
        # are those of the way to the last one.
        w, h = ex - bx, ey - by
        mx, my, _ = label_spot(points)
        shapes.append(
            '<Shape ID="%d" NameU="Connector.%d" Type="Shape" LineStyle="0" '
            'FillStyle="0" TextStyle="0">%s<Section N="Geometry" IX="0">%s'
            '<Row T="MoveTo" IX="1">%s%s</Row>%s</Section>%s<Text>%s</Text>'
            '</Shape>' % (
                number, number, "".join((
                    cell("PinX", bx), cell("PinY", by), cell("Width", w),
                    cell("Height", h), cell("LocPinX", 0), cell("LocPinY", 0),
                    cell("Angle", 0), cell("BeginX", bx), cell("BeginY", by),
                    cell("EndX", ex), cell("EndY", ey), cell("ObjType", 2),
                    cell("LineWeight", 0.0125), cell("LineColor", "#444444"),
                    cell("LinePattern", 1), cell("EndArrow", 13),
                    cell("EndArrowSize", 2), cell("FillPattern", 0),
                    cell("TxtPinX", mx - bx), cell("TxtPinY", my - by),
                    cell("TxtWidth", 1.5), cell("TxtHeight", 0.22),
                    cell("TxtLocPinX", 0.75), cell("TxtLocPinY", 0.11),
                    cell("TextBkgnd", "#FFFFFF"), cell("VerticalAlign", 1))),
                cell("NoFill", 1), cell("X", 0), cell("Y", 0), "".join(
                    '<Row T="LineTo" IX="%d">%s%s</Row>' % (
                        i + 2, cell("X", px - bx), cell("Y", py - by))
                    for i, (px, py) in enumerate(points[1:])),
                text_part(9), escape(arrow[2])))
        for end, cell_name, part in ((arrow[0], "BeginX", 9),
                                     (arrow[1], "EndX", 12)):
            connects.append(
                '<Connect FromSheet="%d" FromCell="%s" FromPart="%d" '
                'ToSheet="%d" ToCell="PinX" ToPart="3"/>' % (
                    number, cell_name, part, ids[end]))
    rel = "http://schemas.openxmlformats.org/package/2006/relationships"
    vis = "http://schemas.microsoft.com/visio/2010/relationships/"
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    parts = {
        "[Content_Types].xml":
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/'
            'content-types"><Default Extension="rels" ContentType="'
            'application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/visio/document.xml" ContentType="'
            'application/vnd.ms-visio.drawing.main+xml"/><Override PartName="'
            '/visio/pages/pages.xml" ContentType="application/vnd.ms-visio.'
            'pages+xml"/><Override PartName="/visio/pages/page1.xml" '
            'ContentType="application/vnd.ms-visio.page+xml"/></Types>',
        "_rels/.rels":
            '<Relationships xmlns="%s"><Relationship Id="rId1" Type="%s'
            'document" Target="visio/document.xml"/></Relationships>'
            % (rel, vis),
        "visio/document.xml":
            '<VisioDocument %s><DocumentSettings TopPage="0"/><StyleSheets>'
            '<StyleSheet ID="0" NameU="No Style" Name="No Style">%s'
            '</StyleSheet></StyleSheets></VisioDocument>' % (ns, "".join((
                cell("LineWeight", 0.01), cell("LinePattern", 1),
                cell("LineColor", "#000000"), cell("FillPattern", 1),
                cell("FillForegnd", "#FFFFFF")))),
        "visio/_rels/document.xml.rels":
            '<Relationships xmlns="%s"><Relationship Id="rId1" Type="%spages"'
            ' Target="pages/pages.xml"/></Relationships>' % (rel, vis),
        "visio/pages/pages.xml":
            '<Pages %s><Page ID="0" NameU="%s" Name="%s"><PageSheet>%s'
            '</PageSheet><Rel r:id="rId1"/></Page></Pages>' % (
                ns, escape(title), escape(title), "".join((
                    cell("PageWidth", width), cell("PageHeight", height),
                    cell("PageScale", 1), cell("DrawingScale", 1)))),
        "visio/pages/_rels/pages.xml.rels":
            '<Relationships xmlns="%s"><Relationship Id="rId1" Type="%spage" '
            'Target="page1.xml"/></Relationships>' % (rel, vis),
        "visio/pages/page1.xml":
            '<PageContents %s><Shapes>%s</Shapes><Connects>%s</Connects>'
            '</PageContents>' % (ns, "".join(shapes), "".join(connects)),
    }
    with zipfile.ZipFile(FIGURES / (name + ".vsdx"), "w",
                         zipfile.ZIP_DEFLATED) as pack:
        for path, body in parts.items():
            pack.writestr(path, head + body)


def write_pdf(name, title, width, height, boxes, arrows):
    """The same figure as a one-page PDF for the manual."""
    import pymupdf

    def rgb(text):
        return tuple(int(text[i:i + 2], 16) / 255 for i in (1, 3, 5))
    doc = pymupdf.open()
    page = doc.new_page(width=width * 72, height=height * 72)
    lines = page.new_shape()
    labels = []
    for arrow in arrows:
        points = [pymupdf.Point(x * 72, y * 72)
                  for x, y in ends(boxes, arrow)]
        tip, before = points[-1], points[-2]
        along = (tip - before).unit
        base = tip - along * 8
        side = pymupdf.Point(-along.y, along.x) * 3.2
        lines.draw_polyline(points[:-1] + [base])
        lines.finish(color=rgb("#444444"), width=0.9, closePath=False)
        lines.draw_polyline([tip, base + side, base - side, tip])
        lines.finish(color=None, fill=rgb("#444444"))
        if arrow[2]:
            labels.append((arrow[2], *label_spot(ends(boxes, arrow))))
    for _key, kind, x, y, w, h, _text in boxes:
        fill, line = LOOK[kind]
        lines.draw_rect(pymupdf.Rect(x * 72, y * 72, (x + w) * 72,
                                     (y + h) * 72), radius=0.08)
        lines.finish(color=rgb(line), fill=rgb(fill), width=1)
    lines.commit()
    for text, x, y, _level in labels:
        size = pymupdf.get_text_length(text, "helv", 9)
        area = pymupdf.Rect(x * 72 - size / 2 - 2, y * 72 - 6,
                            x * 72 + size / 2 + 2, y * 72 + 6)
        page.draw_rect(area, color=None, fill=(1, 1, 1))
        page.insert_text((x * 72 - size / 2, y * 72 + 3), text, fontsize=9,
                         fontname="helv")
    for _key, _kind, x, y, w, h, text in boxes:
        rows = text.split("\n")
        for i, row in enumerate(rows):
            size = pymupdf.get_text_length(row, "helv", 11)
            page.insert_text(
                ((x + w / 2) * 72 - size / 2,
                 (y + h / 2) * 72 + 3.9 + 13.5 * (i - (len(rows) - 1) / 2)),
                row, fontsize=11, fontname="helv", color=rgb("#1A1A1A"))
    doc.save(FIGURES / (name + ".pdf"), deflate=True)
    doc.close()


# %% Option table
def tex(text: str) -> str:
    """Plain text for LaTeX."""
    out = []
    for ch in str(text):
        out.append({"\\": r"\textbackslash{}", "~": r"\textasciitilde{}",
                    "^": r"\textasciicircum{}"}.get(
                        ch, "\\" + ch if ch in "&%$#_{}" else ch))
    # An italic correction keeps two hyphens from becoming a dash.
    return "".join(out).replace("--", "-\\/-")


def write_options() -> int:
    """``options.tex`` from the program's own parser."""
    import dwg2pdf as engine

    rows, count = [], 0
    parser = engine.build_parser()
    for group in parser._action_groups:
        actions = [a for a in group._group_actions if a.option_strings
                   and a.option_strings[-1] not in ("--help",)]
        if not actions:
            continue
        rows.append(r"\multicolumn{2}{@{}l}{\textbf{%s}}\\*[2pt]"
                    % tex((group.title or "Options").capitalize()))
        for a in actions:
            count += 1
            value = a.metavar or ("|".join(map(str, a.choices))
                                  if a.choices and len(a.choices) < 7 else
                                  ("SIZE" if a.choices else ""))
            if a.nargs == 0:
                value = ""
            names = ", ".join(a.option_strings)
            text = " ".join((a.help or "").split()).replace("%%", "%")
            text = re.sub(r"%\((\w+)\)s", lambda m: str(getattr(
                a, m.group(1), "")), text)
            rows.append(r"\opt{%s}{%s} & %s\\[5pt]" % (
                tex(names), tex(value).replace("|", r"\,|\,\allowbreak "),
                tex(text)))
    (HERE / "options.tex").write_text(
        "% Written by build_docs.py from dwg2pdf.build_parser().\n"
        + "\\begin{longtable}{@{}p{0.30\\linewidth}p{0.66\\linewidth}@{}}\n"
        + "\n".join(rows) + "\n\\end{longtable}\n", encoding="utf-8")
    (HERE / "version.tex").write_text(
        "\\newcommand{\\toolversion}{%s}\n" % engine.__revision__,
        encoding="utf-8")
    return count


# %% Build
def main() -> int:
    """Write everything and run LuaLaTeX until the references settle."""
    FIGURES.mkdir(exist_ok=True)
    for name, figure in DIAGRAMS.items():
        for write in (write_drawio, write_vsdx, write_pdf):
            write(name, *figure)
        print("figure", name)
    print("options:", write_options())
    for _ in range(3):
        done = subprocess.run(
            ["lualatex", "-interaction=nonstopmode", "-halt-on-error",
             "dwg2pdf_manual.tex"], cwd=HERE, capture_output=True, text=True,
            errors="replace")
        if done.returncode:
            print(done.stdout[-3000:])
            return 1
    for line in done.stdout.splitlines():
        if re.search(r"Overfull|undefined|Missing", line):
            print("  ", line)
    for suffix in (".aux", ".log", ".out", ".toc"):
        (HERE / ("dwg2pdf_manual" + suffix)).unlink(missing_ok=True)
    print("dwg2pdf_manual.pdf is ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
