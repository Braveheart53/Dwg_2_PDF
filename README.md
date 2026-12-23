# dwg2pdf 0.8.1

Turns folders of AutoCAD drawings (`.dwg` R11 to R2018, `.dxf`) and images into
searchable, bookmarked PDFs. Window (`dwg2pdf_gui.py` 0.4.0) and command line
(`dwg2pdf.py` 0.8.1) do the same work. Windows and Linux. No AutoCAD needed; if
it is installed, it is the last resort.

**Manual:** `Documentation/dwg2pdf_manual.pdf`

## Quick start

```
mamba env create -f env/environment-dwg2pdf-py314.yml
mamba activate dwg2pdf-py314
python dwg2pdf_gui.py                                    # the window
python dwg2pdf.py DRAWINGS -o PDFS --images --workers 4  # the command line
python dwg2pdf.py --probe                                # what is available here
```

There are environment files for Python 3.12, 3.14 and 3.15. For scans use 3.12
or 3.14; the better OCR engine has no 3.15 build yet. The files ending in
`-directml` (AMD, nVidia, Intel; Windows) and `-cuda` (nVidia) read text on a
graphics card; `python testing/ocr_speed.py` shows what that gains.

**In the window,** press F1 over any control, or right-click it, to see what it
does, its default and its command-line option.

## What changed in 0.8.1

- **Parts lists are no longer empty.** On 20 of 182 example drawings lettering
  was missing, mostly the whole parts list, in every version so far: ezdxf drops
  text whose direction is off by 0.00000000000000002. All 34,476 strings of the
  examples were compared with the PDFs; 1,060 were missing, now none is.
- **Nothing is left out silently.** 3-D solids, embedded tables, linked pictures
  and external drawings that are not there make a page `partial`, with the reason.
- **Ctrl+C ends a run properly:** pages being moved are finished, the manifest is
  written, and `--skip-existing` goes on from there. A second Ctrl+C stops at once.
- An incomplete page is remembered as incomplete when a later run skips it.
- `testing/check_output.py` no longer lists every page that was already there.

## What changed in 0.8.0

Tested on 182 drawings, at least one from every kind of folder in the archive.

- **Plates and leader dots are in the right place.** LibreDWG drops the height
  of flat outlines in R11/R12 files. In views from the side they were drawn in
  the wrong place, in every version so far: 28 of 182 drawings have such
  outlines. The height is now read from the DWG itself.
- **Plates have their thickness.** From the side they were single lines.
- Circles, solids and thick objects hide what is behind them, as in AutoCAD.
- A layer frozen in one view is left out there inside blocks as well.
- **Page size:** 24 of 182 pages now have the right standard sheet instead of a
  wrong or fitted one. The title block is read where proportions leave a doubt.
- **Every PDF names the version that made it.** With `--skip-existing`, pages
  from faulty versions are made again by themselves; `--keep-old` prevents it.
- The window has pop-up help for every control.
- Cancel or Skip no longer leaves a drawing with only some of its layouts.

**To bring a folder up to date, run it again with `--skip-existing`.** The first
time that converts every drawing once more; images made since 0.7.0 are kept.

## What changed in 0.7.1

- **Blocks on frozen layers are hidden completely, as in AutoCAD.** 0.6.0 and
  0.7.0 drew what was in them. On 38 of 155 example sheets that put extra
  lines into the views, mostly parts that the caption calls "removed for
  clarity", and two sheets got a wrong page size.
  **Convert drawings again that were made with 0.6.0 or 0.7.0.**
- Layers marked as not plotting, and `Defpoints`, are left out.
- A drawing that reaches past the extents AutoCAD stored in it gets a note.
- New: `python testing/check_output.py PDFS` checks a finished folder and lists
  the pages worth a look, with small pictures of them.

Tested on 155 drawings, 50 of them new and picked at random, and 74 scans.

## What changed in 0.7.0

Tested on 74 scans of the GBT archive: **all convert, and each can be found by
searching for its own drawing number.** Every page was looked at.

| Area | 0.6.0 | Now |
|---|---|---|
| Interrupted scan (`121003_03_0 - Corrupted.tif`) | failed, or a blank page marked "ok" if `pyvips` was installed | 78 % of the sheet recovered, marked `partial` |
| Scans above 400 dpi | reduced to 400 if `pyvips` was installed | every pixel kept |
| PDFs from images | no bookmark | bookmark, like all others |
| Black and white scans, without OCR | 126 to 132 s for 74 files | 52 to 56 s, pixel for pixel the same |
| OCR | lettering up the side unreadable; long lines cut in two | read whole and the right way round |
| Scans on their side | opened sideways | open upright; the picture is untouched |
| OCR speed | one core per file | all cores you allow, also inside one page |
| Folders | everything at the top | `support`, `testing`, `env` |

**If you used 0.6.0 on images,** convert those again.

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

| Name | What it is |
|---|---|
| `dwg2pdf_gui.py`, `dwg2pdf.py` | the window; the command line and engine |
| `env/` | environment files for mamba |
| `support/dwg2pdf_render.py` | sheets, views, hidden lines, page size, text layer, checks |
| `support/dwg2pdf_runner.py` | one process per file, Skip, passes, queue |
| `support/dwg2pdf_ocr.py` | OCR overlay |
| `support/dwg2pdf_help.py` | the pop-up help of the window |
| `support/dwg2pdf_autocad.py` | the plot program that runs inside AutoCAD |
| `support/compare_layout_runs.py`, `support/build_libredwg.sh` | compare two output folders; rebuild the decoder |
| `testing/run_tests.py` | runs all tests; `testing/check_output.py` checks a finished folder; `testing/ocr_speed.py` times OCR |
| `Documentation/` | manual, its source, figures for Visio and draw.io; `history/` up to 0.5.2 |
| `vendor/` | LibreDWG for Windows and Linux, English OCR data |

## Licence

MIT, William W. Wallace. The bundled LibreDWG is GPL-3 and is run as a separate
program; the OCR data is Apache-2.0. ODA File Converter is not included: for
non-members it is free for non-commercial use only. The way AutoCAD is driven
follows Mike's *DWG to PDF Batch Converter* 1.9.
