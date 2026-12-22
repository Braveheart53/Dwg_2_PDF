# dwg2pdf 0.6.0

Turns folders of AutoCAD drawings (`.dwg` R11 to R2018, `.dxf`) and images into
searchable, bookmarked PDFs. Window (`dwg2pdf_gui.py` 0.3.0) and command line
(`dwg2pdf.py` 0.6.0) do the same work. Windows and Linux. No AutoCAD needed; if
it is installed, it is the last resort.

**Manual:** `Documentation/dwg2pdf_manual.pdf`

## Quick start

```
mamba env create -f environment-dwg2pdf-py314.yml
mamba activate dwg2pdf-py314
python dwg2pdf_gui.py                                    # the window
python dwg2pdf.py DRAWINGS -o PDFS --images --workers 4  # the command line
python dwg2pdf.py --probe                                # what is available here
```

There are environment files for Python 3.12, 3.14 and 3.15. For scans use 3.12
or 3.14; the better OCR engine has no 3.15 build yet.

## What changed in 0.6.0

Tested on 105 drawings of the GBT and Q-band archives: **105 converted, none
incomplete, without AutoCAD** (0.5.2: 73). Every page was looked at.

| Area | Before | Now |
|---|---|---|
| R11/R12 files | many refused; polylines silently lost | newest LibreDWG, then `ezdwg` as second reader |
| Views on sheets | tilted and R12-R14 views came out empty | drawn at their angle and scale; frozen layers respected |
| 3-D views | invisible edges shown | left out; hidden lines removed where the drawing asks |
| Sheet choice | could pick the 3-D model | takes the sheet that shows the model |
| Page size | fitted | recognises the standard sheet from the border, true scale |
| Text | outlines, not searchable | the drawing's own strings, invisible, on top |
| Scans, images | not searchable; reduced to 200 dpi | OCR overlay; every pixel kept |
| Running | a slow file blocked its place; the time limit did not stop it | one process per file; Skip, time limit, queue, second try |
| AutoCAD | prompts answered from outside | a program inside AutoCAD plots in one call; only for what is left |
| Incomplete pages | reported as "ok" | status `partial`, with what is missing |
| `--skip-existing` | `s001-2a.pdf` made `s001` count as done | exact names |
| Window | forgot folders; several controls did nothing | remembers them; *Start a new set*; every control tested against the engine |

New defaults: `--paper AUTO`, `--layouts auto`, images at full resolution.

**Convert again:** PDFs made with 0.5.2 or older from R11/R12 drawings; 24 of 26
change. Runs with `--skip-existing` may also have missed drawings.

**Not tested:** AutoCAD, a graphics card, and the mamba files on Windows.

## Files

| File | What it is |
|---|---|
| `dwg2pdf.py`, `dwg2pdf_gui.py` | command line and engine; window |
| `dwg2pdf_render.py` | sheets, views, hidden lines, page size, text layer, checks |
| `dwg2pdf_runner.py` | one process per file, Skip, passes, queue |
| `dwg2pdf_ocr.py` | OCR overlay |
| `dwg2pdf_autocad.py` | the plot program that runs inside AutoCAD |
| `test_*.py` | six suites; run any with `python test_NAME.py` |
| `compare_layout_runs.py` | compares two output folders |
| `Documentation/` | manual, its source, figures for Visio and draw.io; `build_docs.py` |
| `vendor/` | LibreDWG for Windows and Linux, English OCR data; `build_libredwg.sh` rebuilds the decoder |
| `docs/` | history up to 0.5.2 |

## Licence

MIT, William W. Wallace. The bundled LibreDWG is GPL-3 and is run as a separate
program; the OCR data is Apache-2.0. ODA File Converter is not included: for
non-members it is free for non-commercial use only. The way AutoCAD is driven
follows Mike's *DWG to PDF Batch Converter* 1.9.
