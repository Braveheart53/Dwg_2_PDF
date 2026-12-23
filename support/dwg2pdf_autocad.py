#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""The script that plots a drawing inside AutoCAD, for dwg2pdf.

AutoCAD is the last resort: it is started only for drawings that none of the
other engines could do.  Its core console has no way to say "make a PDF of
this"; it can only be driven through the prompts of the ``-PLOT`` command.
Answering those prompts from outside went wrong again and again, because which
questions are asked depends on the printer, the layout and the release.

This module therefore puts a small AutoLISP program INTO the script file.  It
runs inside AutoCAD, works out the sheet size from the drawing's border, hands
all answers to ``-PLOT`` in one call, tries the next variant when no PDF
appears, and writes what it did to a small log file that dwg2pdf reads back.

Credit
------
The approach comes from Mike's *DWG to PDF Batch Converter* 1.9: AutoLISP in
the script itself rather than in a ``.lsp`` file (which SECURELOAD blocks),
ending a command that is still waiting by a bounded number of cancels, no
standard input, and the result line in a side file.  The program below is
written anew and also plots paper-space layouts.

**Not run in AutoCAD yet.**  ``test_autocad.py`` runs it in a small AutoLISP
interpreter against a model of the ``-PLOT`` dialogue.
"""
# ============================================================================
# %% Header Info
# ============================================================================
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %%% Revisions
# %%%% 0.1.1: With dwg2pdf 0.8.0.  Same rules for the sheet as the program itself.
# %%%% 0.1.0: First version, with dwg2pdf 0.6.0.
# ============================================================================
# %% Imports
# ============================================================================
from __future__ import annotations

from pathlib import Path
from typing import Sequence

__author__ = "William W. Wallace"
__revision__ = "0.1.1"

#: Sheets that "DWG To PDF.pc3" offers under these names:
#: key -> (name, long side, short side, unit).
MEDIA = {
    "ANSI_A": ("ANSI A", 11.0, 8.5, "Inches"),
    "ANSI_B": ("ANSI B", 17.0, 11.0, "Inches"),
    "ANSI_C": ("ANSI C", 22.0, 17.0, "Inches"),
    "ANSI_D": ("ANSI D", 34.0, 22.0, "Inches"),
    "ANSI_E": ("ANSI E", 44.0, 34.0, "Inches"),
    "ARCH_A": ("ARCH A", 12.0, 9.0, "Inches"),
    "ARCH_B": ("ARCH B", 18.0, 12.0, "Inches"),
    "ARCH_C": ("ARCH C", 24.0, 18.0, "Inches"),
    "ARCH_D": ("ARCH D", 36.0, 24.0, "Inches"),
    "ARCH_E1": ("ARCH E1", 42.0, 30.0, "Inches"),
    "ARCH_E": ("ARCH E", 48.0, 36.0, "Inches"),
    "A4": ("ISO A4", 297.0, 210.0, "MM"),
    "A3": ("ISO A3", 420.0, 297.0, "MM"),
    "A2": ("ISO A2", 594.0, 420.0, "MM"),
    "A1": ("ISO A1", 841.0, 594.0, "MM"),
    "A0": ("ISO A0", 1189.0, 841.0, "MM"),
}
#: "DWG To PDF.pc3" has no ANSI F (40 x 28 inch); the next larger sheet does.
SAME = {"LETTER": "ANSI_A", "ANSI_F": "ARCH_E1"}

LISP = r'''
(setq d2p:scales '(1.0 2.0 4.0 8.0 10.0 12.0 16.0 20.0 24.0 32.0 48.0 64.0 96.0 100.0 120.0 192.0 240.0 480.0 0.5 0.25))
(defun d2p:say (line / f)
  (if (setq f (open d2p:log "a")) (progn (write-line line f) (close f)))
  (princ))
(defun d2p:unit (/ u)
  (setq u (getvar "INSUNITS"))
  (cond ((= u 1) 25.4) ((= u 2) 304.8) ((= u 4) 1.0) ((= u 5) 10.0) ((= u 6) 1000.0)
        ((= (getvar "MEASUREMENT") 1) 1.0)
        (T 25.4)))
(defun d2p:match (long short / best miss rl rs m)
  (foreach p d2p:sheets
    (setq rl (/ long (cadr p)) rs (/ short (caddr p)))
    (if (and (>= rl 0.86) (<= rl 1.02) (>= rs 0.86) (<= rs 1.02) (<= (abs (- rl rs)) 0.06))
      (progn
        (setq m (+ (abs (- 1.0 rl)) (abs (- 1.0 rs))))
        (if (or (null miss) (< m miss)) (setq best p miss m)))))
  best)
(defun d2p:grown (long short / best k bk)
  (foreach p d2p:sheets
    (setq k (/ long (cadr p)))
    (if (and (> k 1.02) (<= k 4.0)
             (<= (abs (- (/ short (* k (caddr p))) 1.0)) 0.001)
             (or (null bk) (< k bk)))
      (setq best p bk k)))
  best)
(defun d2p:sheet (w h model / long short scales p s g)
  (setq long (* (d2p:unit) (max w h)) short (* (d2p:unit) (min w h)))
  (setq scales (if model (cons 1.0 (cons (float (getvar "DIMSCALE")) d2p:scales)) (list 1.0)))
  (while (and scales (null p))
    (setq s (car scales) scales (cdr scales))
    (if (> s 0.0) (setq p (d2p:match (/ long s) (/ short s)))))
  (if (and (not model)
           (or (null p) (> (abs (- (/ long (cadr p)) (/ short (caddr p)))) 0.01))
           (setq g (d2p:grown long short)))
    (setq p g))
  p)
(defun d2p:finish (/ n)
  (setq n 0)
  (while (and (> (getvar "CMDACTIVE") 0) (< n 12)) (command) (setq n (1+ n))))
(defun d2p:media (p wide)
  (strcat (nth 3 p) " (" (rtos (if wide (nth 4 p) (nth 5 p)) 2 2) " x "
          (rtos (if wide (nth 5 p) (nth 4 p)) 2 2) " " (nth 6 p) ")"))
(defun d2p:try (tab media orient units style pdf / tail)
  (setq tail (if (= tab "Model") (list "_A") (list "_N" "_N" "_N")))
  (apply 'command
    (append (list "_.-PLOT" "_Y" tab d2p:device media units orient "_N" "_E" "_F" "_C" "_Y" style "_Y")
            tail (list pdf "_N" "_Y")))
  (d2p:finish)
  (if (findfile pdf) T nil))
(defun d2p:one (tab pdf / lo hi w h p wide style units tries ok media how)
  (setvar "CTAB" tab)
  (if (/= tab "Model") (command "_.PSPACE"))
  (d2p:finish)
  (command "_.ZOOM" "_E")
  (d2p:finish)
  (setq lo (getvar "EXTMIN") hi (getvar "EXTMAX") w (- (car hi) (car lo)) h (- (cadr hi) (cadr lo)))
  (if (or (<= w 0.0) (<= h 0.0) (> w 1e19))
    (d2p:say (strcat "FAIL|" tab "|nothing on this layout"))
    (progn
      (setq p (if d2p:forced d2p:forced (d2p:sheet w h (= tab "Model"))) how "recognised")
      (if d2p:forced (setq how "chosen"))
      (if (null p) (setq p d2p:fallback how "default, border not recognised"))
      (setq wide (cond ((= d2p:turn "landscape") T) ((= d2p:turn "portrait") nil) (T (>= w h))))
      (setq style (if (= d2p:style ".") "." (strcat d2p:style (if (= (getvar "PSTYLEMODE") 1) ".ctb" ".stb"))))
      (setq units (if (= (nth 6 p) "MM") "_M" "_I"))
      (setq tries (list (list wide style) (list (not wide) style) (list wide ".")))
      (while (and tries (not ok))
        (setq media (d2p:media p (caar tries)))
        (setq ok (d2p:try tab media (if wide "_L" "_P") units (cadar tries) pdf))
        (setq tries (cdr tries)))
      (d2p:say (strcat (if ok "OK|" "FAIL|") tab "|" (if ok pdf "no PDF appeared") "|" (car p) " " how "|" media)))))
(defun d2p:run (base want / tabs)
  (setvar "FILEDIA" 0) (setvar "CMDDIA" 0) (setvar "BACKGROUNDPLOT" 0) (setvar "EXPERT" 5)
  (setq tabs (cond
    ((= want "model") (list "Model"))
    ((= want "paper") (layoutlist))
    ((= want "all") (cons "Model" (layoutlist)))
    ((= want "auto") (list (if (= (getvar "TILEMODE") 1) "Model" (getvar "CTAB"))))
    (T (list want))))
  (foreach tab tabs
    (d2p:one tab (if (= tab "Model") (strcat base ".pdf") (strcat base "__" tab ".pdf"))))
  (d2p:say "END")
  (princ))
'''


def quote(text) -> str:
    """A string for AutoLISP; paths with forward slashes."""
    return '"%s"' % str(text).replace("\\", "/").replace('"', '\\"')


def tidy(code: str) -> str:
    """Make a program safe to paste into a script file.

    In a script a blank line, and a space at the start of a line, count as
    pressing Enter, which would repeat the last command.
    """
    return "\n".join(line.strip() for line in code.splitlines()
                     if line.strip() and not line.strip().startswith(";"))


def plot_script(base: Path, log: Path, *, layouts: str = "auto",
                paper: str = "AUTO", orientation: str = "auto",
                monochrome: bool = True,
                device: str = "DWG To PDF.pc3") -> str:
    """The complete ``.scr`` for one drawing.

    Parameters
    ----------
    base : pathlib.Path
        Output path without ``.pdf``.  A layout adds ``__name``.
    log : pathlib.Path
        Where the program writes what it did; see :func:`read_log`.
    """
    def sheet(key: str) -> str:
        name, long_side, short_side, unit = MEDIA[key]
        mm = 25.4 if unit == "Inches" else 1.0
        return "(%s %.4f %.4f %s %.2f %.2f %s)" % (
            quote(key), long_side * mm, short_side * mm, quote(name),
            long_side, short_side, quote(unit))
    paper = SAME.get(paper.upper(), paper.upper())
    head = [
        "(setq d2p:log %s)" % quote(log),
        "(setq d2p:device %s)" % quote(device),
        "(setq d2p:sheets '(",
        *(sheet(key) for key in MEDIA), "))",
        '(setq d2p:fallback (assoc "ANSI_D" d2p:sheets))',
        "(setq d2p:forced %s)" % ("'" + sheet(paper) if paper in MEDIA
                                  else "nil"),
        "(setq d2p:turn %s)" % quote(orientation),
        "(setq d2p:style %s)" % quote("monochrome" if monochrome else "."),
    ]
    return "\n".join([
        tidy("\n".join(head)), tidy(LISP),
        "(d2p:run %s %s)" % (quote(base), quote(layouts)),
        "_.QUIT", "_Y", ""])


def read_log(log: Path) -> tuple[list[Path], list[str], list[str], bool]:
    """What the program in AutoCAD reported.

    Returns
    -------
    tuple
        ``(PDFs, sheets, failures, ran to its end)``.
    """
    pdfs: list[Path] = []
    sheets: list[str] = []
    failures: list[str] = []
    ended = False
    try:
        text = Path(log).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return pdfs, sheets, failures, ended
    for line in text.splitlines():
        parts = line.strip().split("|")
        if parts[0] == "OK" and len(parts) >= 4:
            pdfs.append(Path(parts[2]))
            sheets.append(parts[3])
        elif parts[0] == "FAIL":
            failures.append(": ".join(parts[1:]))
        elif parts[0] == "END":
            ended = True
    return pdfs, sheets, failures, ended


def explain(ended: bool, failures: Sequence[str], console: str) -> str:
    """Why there is no PDF, in words that say what to do next."""
    if failures:
        return ("AutoCAD opened the drawing but made no PDF: %s"
                % "; ".join(failures))
    if not ended:
        return ("AutoCAD's core console did not finish the plot program; "
                "its last lines: %s" % " / ".join(
                    x.strip() for x in console.splitlines()[-6:]
                    if x.strip()))
    return "AutoCAD's core console found nothing to plot"
