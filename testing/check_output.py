#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check a folder of finished PDFs and list the ones worth a look.

    python testing/check_output.py PDF_FOLDER
    python testing/check_output.py PDF_FOLDER --pictures all

Reads ``manifest.csv``, opens every PDF, and writes into the same folder:

``dwg2pdf_check.md``
    A summary: how many of each status, by engine and by folder, what failed
    and why, and which pages to look at.
``dwg2pdf_check.csv``
    One line per PDF with everything that was measured.
``dwg2pdf_check_N.png``
    Small pictures of the pages to look at (``all``: of every page).

A page is listed when the status is not ``ok``, nothing can be seen on it, the
drawing fills less than 75 % of its width or height, it reaches past the extents
that AutoCAD stored in the drawing, it has no bookmark, or it has no text.  That does not mean it is wrong: a small detail in the corner of
a large sheet is listed too.
"""
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %%% Revisions
# %%%% 0.1.0: First version, with dwg2pdf 0.7.1.
# %% Imports
import argparse
import collections
import csv
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pymupdf

__author__ = "William W. Wallace"
__revision__ = "0.1.1"

#: Least share of the width and of the height that a drawing fills.
FILL = 0.75
#: Least share of dark points on a page.
INK = 0.0005
#: Pictures per overview, across and down.
ACROSS, DOWN = 5, 6


# %% One PDF
def look(path: str) -> dict:
    """Measure the first page of a PDF."""
    out = {"pdf": path, "pages": 0, "ink": 0.0, "across": 0.0, "down": 0.0,
           "words": 0, "bookmark": False, "size": "", "trouble": ""}
    try:
        with pymupdf.open(path) as doc:
            page = doc[0]
            out["pages"] = len(doc)
            out["bookmark"] = bool(doc.get_toc())
            out["words"] = len(page.get_text("words"))
            out["size"] = "%.1f x %.1f in" % (page.rect.width / 72,
                                              page.rect.height / 72)
            # 700 points on the long side, whatever the size of the sheet.
            zoom = 700 / max(page.rect.width, page.rect.height)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom),
                                  colorspace=pymupdf.csGRAY, alpha=False)
            wide, high, step, data = pix.width, pix.height, pix.stride, pix.samples
            rows = [y for y in range(high)
                    if min(data[y * step:y * step + wide]) < 215]
            cols = [x for x in range(wide) if min(data[x::step]) < 215]
            if rows:
                out["across"] = (cols[-1] - cols[0] + 1) / wide
                out["down"] = (rows[-1] - rows[0] + 1) / high
                out["ink"] = sum(
                    sum(v < 215 for v in data[y * step:y * step + wide])
                    for y in rows) / (wide * high)
    except Exception as exc:                    # noqa: BLE001
        out["trouble"] = "%s: %s" % (type(exc).__name__, exc)
    return out


def reasons(row: dict, seen: dict) -> list[str]:
    """Why a page is worth a look; empty when it is not."""
    why = []
    if row["status"] not in ("ok", "skipped"):
        why.append(row["status"] + ": " + (row.get("problems")
                                           or row.get("message") or "")[:160])
    elif row.get("problems"):           # already there, and known to lack it
        why.append("incomplete: " + row["problems"][:160])
    if seen["trouble"]:
        return why + ["the PDF does not open: " + seen["trouble"]]
    if seen["ink"] < INK:
        why.append("hardly anything on the page")
    elif min(seen["across"], seen["down"]) < FILL:
        why.append("fills %.0f %% x %.0f %% of the page" % (
            100 * seen["across"], 100 * seen["down"]))
    why += [note.strip() for note in (row.get("notes") or "").split(";")
            if "past the extents" in note or "nothing visible" in note]
    if not seen["bookmark"]:
        why.append("no bookmark")
    if not seen["words"]:
        why.append("no text")
    return why


# %% Pictures
def pictures(folder: Path, items: list[tuple[str, str]]) -> list[Path]:
    """Overviews with a small picture and a caption for each page."""
    from PIL import Image, ImageDraw

    made = []
    size = ACROSS * DOWN
    for start in range(0, len(items), size):
        sheet = Image.new("RGB", (ACROSS * 420, DOWN * 320), "white")
        draw = ImageDraw.Draw(sheet)
        for spot, (path, text) in enumerate(items[start:start + size]):
            x, y = 420 * (spot % ACROSS), 320 * (spot // ACROSS)
            draw.text((x + 6, y + 3), text[:66], fill="red")
            try:
                with pymupdf.open(path) as doc:
                    page = doc[0]
                    zoom = 3 * min(408 / page.rect.width, 294 / page.rect.height)
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom),
                                          alpha=False)
                small = Image.frombytes("RGB", (pix.width, pix.height),
                                        pix.samples).resize(
                    (max(1, pix.width // 3), max(1, pix.height // 3)),
                    Image.LANCZOS)
                # Thin lines go pale when they are reduced.
                sheet.paste(small.point(lambda v: max(0, int(1.6 * v - 153))),
                            (x + 6, y + 18))
            except Exception as exc:            # noqa: BLE001
                draw.text((x + 6, y + 60), str(exc)[:60], fill="black")
        target = folder / ("dwg2pdf_check_%d.png" % (start // size + 1))
        sheet.save(target)
        made.append(target)
    return made


# %% Entry point
def main() -> int:
    """Check one output folder."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--pictures", choices=("listed", "all", "none"),
                        default="listed")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    folder = args.folder.resolve()
    with open(folder / "manifest.csv", newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    # The manifest may come from another computer or a moved folder.
    here = {p.name: p for p in folder.rglob("*.pdf")}
    jobs = []
    for number, row in enumerate(rows):
        for name in filter(None, (o.strip() for o in row["outputs"].split(";"))):
            path = Path(name)
            if not path.is_file():
                path = here.get(name.replace("\\", "/").rsplit("/", 1)[-1], path)
            jobs.append((number, str(path)))
    seen: dict[int, list[dict]] = collections.defaultdict(list)
    with ProcessPoolExecutor(max(1, args.workers)) as pool:
        for (number, _p), got in zip(jobs, pool.map(
                look, [p for _n, p in jobs], chunksize=8)):
            seen[number].append(got)

    lines, listed, everything = [], [], []
    names = ["source", "status", "backend", "seconds", "page", "text",
             "problems", "message"]
    with open(folder / "dwg2pdf_check.csv", "w", newline="",
              encoding="utf-8") as handle:
        writer = None
        for number, row in enumerate(rows):
            name = row["source"].replace("\\", "/").rsplit("/", 1)[-1]
            if not seen[number]:
                lines.append((name, "%s: %s" % (row["status"],
                                                row.get("message", "")[:200])))
            for got in seen[number]:
                why = reasons(row, got)
                record = {**{k: row.get(k, "") for k in names}, **got,
                          "look": "; ".join(why)}
                if writer is None:
                    writer = csv.DictWriter(handle, list(record))
                    writer.writeheader()
                writer.writerow(record)
                everything.append((got["pdf"], name))
                if why:
                    lines.append((name, "; ".join(why)))
                    listed.append((got["pdf"], name + " | " + "; ".join(why)))

    def table(title: str, counts) -> list[str]:
        return ["", "| %s | Files |" % title, "|---|---|"] + [
            "| %s | %d |" % (k or "-", n) for k, n in counts.most_common()]

    where = collections.defaultdict(collections.Counter)
    for row in rows:
        parts = row["source"].replace("\\", "/").split("/")
        where[parts[-2] if len(parts) > 1 else "-"][row["status"]] += 1
    bad = {k: c for k, c in where.items()
           if set(c) - {"ok", "skipped"}}
    seconds = [float(r["seconds"] or 0) for r in rows]
    text = ["# Check of `%s`" % folder.name, "",
            "%d files, %d PDFs, %d worth a look." % (
                len(rows), len(jobs), len(lines))]
    text += table("Status", collections.Counter(r["status"] for r in rows))
    text += table("Engine", collections.Counter(r["backend"] for r in rows))
    if seconds:
        text += ["", "Seconds per file: median %.1f, longest %.1f (%s)." % (
            sorted(seconds)[len(seconds) // 2], max(seconds),
            rows[seconds.index(max(seconds))]["source"]
            .replace("\\", "/").rsplit("/", 1)[-1])]
    if bad:
        text += ["", "## Folders with files that are not complete", "",
                 "| Folder | Files | Not complete |", "|---|---|---|"]
        text += ["| %s | %d | %s |" % (
            k, sum(c.values()), ", ".join("%d %s" % (n, s) for s, n in
                                          c.items() if s not in ("ok", "skipped")))
            for k, c in sorted(bad.items())]
    if lines:
        text += ["", "## Worth a look", "", "| File | Why |", "|---|---|"]
        text += ["| %s | %s |" % (a, b.replace("|", "/").replace("\n", " "))
                 for a, b in lines]
    (folder / "dwg2pdf_check.md").write_text("\n".join(text) + "\n",
                                             encoding="utf-8")
    wanted = {"all": everything, "listed": listed, "none": []}[args.pictures]
    made = pictures(folder, wanted)
    print("%d files, %d PDFs, %d worth a look -> %s%s" % (
        len(rows), len(jobs), len(lines), folder / "dwg2pdf_check.md",
        ", %d picture(s)" % len(made) if made else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
