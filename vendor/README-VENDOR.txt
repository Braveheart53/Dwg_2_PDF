What is in this folder
======================

libredwg-win64/     GNU LibreDWG 0.15.9622-274-g958072b, Windows x64
libredwg-linux-x64/ the same source, Linux x64, statically linked
tessdata/           English data for the Tesseract inside PyMuPDF

LibreDWG
--------
Two small helper programs that dwg2pdf calls from Python to turn a DWG into a
DXF.  Nothing to install; keep this folder next to dwg2pdf.py.  They are here
because the packaged versions are old: conda-forge carries 0.11 from 2020.

  dwg2dxf      DWG to DXF; the one dwg2pdf uses
  dwgread      DWG to JSON; for looking into a problem file
  dwglayers    lists layers (Windows only)
  libssp-0.dll run-time part the Windows programs need

Source: https://github.com/LibreDWG/libredwg commit
958072b601fdce976b7714818582c5696c3198d2 (2026-12-22), unmodified.
Built with GCC, option LIBREDWG_DISABLE_WRITE=ON, src/reedsolomon.c added to
the library because that option leaves it out although the reader needs it.
build_libredwg.sh repeats the build.  Licence: GNU GPL v3, see COPYING.
There is no restriction on commercial use.

Why this version: on 105 example drawings the version shipped with 0.5.2
(0.14.8593) opened 73, this one 104.  All 31 it gained are what the older one
could not write; for the 26 R11/R12 files both open, the older one loses the
points of every polyline.

Do not pass --as to dwg2dxf: it can write an empty drawing and report
success.  dwg2pdf never does.

tessdata/eng.traineddata
------------------------
"Fast" English model of the Tesseract project, Apache License 2.0,
https://github.com/tesseract-ocr/tessdata_fast .  Other languages: put their
.traineddata file here and choose the language with --ocr-lang.
