#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
=============================================================================
dwg2pdf_gui.py
-----------------------------------------------------------------------------
# %% Header Info
Qt front-end for ``dwg2pdf.py`` -- batch conversion of 2D AutoCAD drawings
(DWG/DXF) to PDF, with or without AutoCAD installed.

All conversion logic lives in ``dwg2pdf.py``.  This file collects settings,
runs the batch off the GUI thread, shows progress and results, and packages
the output.  Every command-line option of the engine is exposed here, and the
window shows the equivalent command line so the two stay interchangeable.
# %%% Author Information
@author: William W. Wallace
Author Email: naval.antennas@gmail.com
Work Phone: (304) 456-2216
# %%% Revisions
Semantic versioning: External Release.Internal Release.Working version
# %%%% 0.4.0: Pop-up help; companion to engine 0.8.0.
#           * F1, right-click or Help > What is this? explains any control.
#           * Redo pages from older versions.
#           * Help > User manual.
# %%%% 0.3.1: Finds its modules in support/; companion to engine 0.7.0.
# %%%% 0.3.0: Runs, queue, memory; companion to engine 0.6.0.
#           * One line per file being converted, with progress and Skip.
#           * Set aside tab: skipped and slow files, tried again at the end.
#           * Folders and options are remembered; "Start a new set".
#           * Number of files at once on the first tab, changeable in a run.
#           * Page size with dimensions, orientation, resolution, hidden
#             lines, searchable text and OCR.
#           * Fixed: image options and "Restart AutoCAD every" had no
#             effect; "AutoCAD command" accepted what the engine refuses;
#             the log file missed the DEBUG lines.
#           * Qt.py instead of QtPy.
# %%%% 0.2.14: Large-scan support; companion to engine 0.3.18.
# Date: 2026-09-09
#              No new controls -- the single "Also convert image files"
#              checkbox is unchanged -- but the engine underneath it now
#              handles the archival scans that made the first version
#              unusable on a real archive:
#                * Pillow's ~89 MP "decompression bomb" refusal is lifted,
#                  which was failing every 240+ MP large-format scan.
#                * Downsampling happens before mode conversion, and
#                  greyscale stays greyscale: peak memory per worker fell
#                  from 1564 MB to 603 MB, and to 76 MB where libvips is
#                  installed.
#                * libvips is used when present, so a four-worker run over
#                  large scans needs ~300 MB rather than ~2.4 GB.
#              The image tooltip now names the pyvips option, since on a
#              scan archive it is the difference between a run that fits in
#              memory and one that does not.
# %%%% 0.2.13: Image conversion, and author metadata.
# Date: 2026-09-09
#              NEW single checkbox on Files & Output, "Also convert image
#              files", wired to the engine's --images.  One option, as
#              asked: it covers JPEG, PNG, TIFF, BMP, GIF, WebP, JPEG 2000,
#              AVIF, ICO, Netpbm, Targa, PCX, EPS and Windows metafiles.
#              Each image becomes a PDF named after its source file and
#              appears in the combined PDF's bookmarks under that same
#              name; a multi-page TIFF becomes a multi-page PDF with one
#              bookmark per page.
#                * The "found" label now counts images separately --
#                  "12 files - 5 DWG, 7 DXF" when seven are JPEGs would be
#                  a quietly wrong label.
#                * The tooltip states the .emf/.wmf Windows-only caveat,
#                  because those render through the Windows GDI.
#              Author metadata added to the module header and to the About
#              dialog, and Spyder # %% cell markers used throughout.
# %%%% 0.2.12: "Never use AutoCAD" strategy.
# Date: 2026-09-09
#              NEW fifth engine strategy, exposing the engine's
#              --strategy no-autocad.  AutoCAD is the only engine that
#              starts a GUI application, takes a licence seat, can raise a
#              modal dialog, and may hand each finished PDF to a viewer;
#              when the free decoder already converts almost every sheet,
#              this avoids all of it and reports the rest as failures to
#              re-run separately.
#              Companion to engine 0.3.16, which fixes AutoCAD never being
#              quit (the "AutoCAD Error Aborting" dialog at the end of a
# 0.2.21       In step with engine 0.5.2.  EIGHT new controls, and a GATE
#              that stops this list drifting again.
#
#              NEW on the Engine tab: "AutoCAD plot device"
#              (--acad-device) pins the plot-device answer and skips
#              calibration, which under 'spawn' was paid again by every
#              respawned worker -- 20 x 60 s each on a machine with 20
#              plotters.  "Plot-device probe limit"
#              (--acad-probe-timeout) bounds the device LISTING
#              separately from plotting; it used to inherit the
#              per-drawing timeout and burn 300 s before calibration
#              tried anything.  "ODA File Converter" (--oda-exe), with a
#              Browse button -- NOT bundled, proprietary, and
#              non-commercial use only for ODA non-members, so absence is
#              never an error.  "AutoCAD command" (--accore-command).
#
#              NEW on Files & Output: image resolution cap
#              (--image-max-dpi) and lossless image pages
#              (--image-lossless).
#
#              NEW on Performance: "Show library detail in the log"
#              (--verbose-libs) and "Log file" (--log-file).  Both now
#              TAKE EFFECT rather than only appearing in the command
#              preview -- a control that decorates the preview and does
#              nothing is worse than a missing one, because it reads as
#              applied.
#
#              THE GATE: test_gui.check_cli_gui_parity() reads argparse
#              out of the engine and the flag strings out of this file
#              and FAILS THE SUITE on any option with no control.  Three
#              flags are exempt with stated reasons (--version, --probe,
#              --dry-run).  test_gui.check_setting_keys_cover_gui()
#              asserts every backend attribute this window assigns is
#              registered in engine.BACKEND_SETTING_KEYS, so it survives
#              the 'spawn' process boundary -- that is the 0.4.x defect
#              where settings chosen here silently reverted to defaults
#              in every worker, and it is now impossible to repeat
#              quietly.
#
#              The module docstring is a RAW string.  Three invalid
#              escapes have shipped from Windows paths quoted in this
#              revision history; raw makes the class impossible.
#
# 0.2.20       In step with engine 0.5.0, whose four fixes all need a
#              surface here: --accore-mode (answer the prompts AutoCAD
#              actually asks, rather than a fixed list that broke on
#              "Enter paper units"), --acad-attach (OFF by default now:
#              it used to hijack the operator's own AutoCAD and killed
#              it with an access violation), --acad-recycle-after (the
#              COM session faults eventually; recycle rather than lose
#              the run), and the "auto" layouts default (paper-space
#              sheets were failing pass 1 for nothing).
#
# 0.2.19       ONE ORCHESTRATOR.  This window has always IMPORTED the
#              engine rather than shelling out to it, but it
#              reimplemented the batch orchestration -- its own serial
#              loop, its own process pool, its own pass-2 retry, about
#              104 lines duplicating engine.run_batch().  The only
#              reason was that run_batch() could not be stopped, and a
#              GUI needs Cancel.
#
#              That duplication was a correctness problem, not a style
#              one: every engine fix had to be made twice or it silently
#              did not reach the GUI, and one silently did not --
#              check_decoder(), the out-of-date LibreDWG warning, is
#              called by run_batch(), so a GUI operator was never told
#              pass 1 was running on a 2020 decoder.  That is exactly
#              the failure that cost a field run.
#
#              engine 0.4.5 adds the missing should_cancel hook, so
#              _run_serial(), _run_parallel() and _serial_retry() are
#              DELETED and this window calls run_batch() with progress=
#              and should_cancel=.  Identical code path to the CLI, so
#              the next engine fix cannot miss the GUI.
#
# 0.2.18       In step with engine 0.4.4.  The Detailed log tab had the
#              same flood the CLI did: install_noise_filters() absorbed
#              two SPECIFICALLY NAMED benign messages, so ezdxf's
#              recover pass -- "non-unique entity handle", "ENDBLK
#              without a preceding BLOCK", dozens per drawing -- went
#              straight through and buried the per-drawing progress.
#              Now the engine's own _LibraryCapFilter and _DedupFilter
#              are installed on the Qt handler as well, in the same
#              order, so ANY future library noise is handled by class
#              rather than needing a new named message each time.  NEW
#              "Show library detail" checkbox on the Log tab for when
#              the question really is what ezdxf did to one drawing.
#
# 0.2.17       In step with engine 0.4.3.  FIXES A REAL GAP: the GUI
#              drives engine._convert_task() in its own loop and never
#              calls engine.run_batch(), so engine.check_decoder() --
#              which is what warns about an out-of-date LibreDWG -- never
#              fired here at all.  A GUI operator therefore got NO
#              warning that pass 1 was running on a 2020 decoder, which
#              is exactly the failure that cost a field run.  The check
#              now runs once at the start of every conversion and its
#              message goes to the log pane, not just to the logger.
#
# 0.2.16       In step with engine 0.4.2.  The ".pc3" field now REJECTS
#              Windows system printers (Adobe PDF, Microsoft Print to
#              PDF) with an inline warning: they take their output path
#              from a modal save dialog, which blocks a headless run
#              until somebody clicks it.  DWG To PDF.pc3 is Autodesk's
#              own PDF driver -- not Adobe -- and is the default.  NEW
#              "Exclude" field wired to --exclude, for duplicate archive
#              trees: the GBT set carries ROSE_GBT\Achive\RoseGBT\, a
#              full copy of the live tree, so a recursive run converted
#              much of it twice.
#
# 0.2.15       In step with engine 0.4.0.  NEW "AutoCAD window" choice
#              (auto / hidden / visible) on the Engine tab, wired to
#              --acad-window: a hidden AutoCAD 2025 refused automation
#              with "Invalid execution context" on every drawing of a
#              1876-sheet run, and 'auto' shows the window minimised on
#              the first refusal rather than failing the run.  NEW
#              "Measure the plot device" checkbox (--no-accore-calibrate
#              when cleared).  The ".pc3" field now reaches BOTH AutoCAD
#              backends, not just acad-com -- accoreconsole is the one
#              that could not resolve the stock plotter name.  And every
#              run now passes engine.backend_settings() into the worker
#              processes: previously these options were class attributes
#              that a spawned worker never saw, so they were silently
#              ignored for the whole parallel pass.
#
#              successful run) and repairs the mangled accoreconsole
#              console output.
# %%%% 0.2.11: AutoCAD plotter-configuration field.
# Date: 2026-09-08
#              NEW "AutoCAD plotter (.pc3)" field on the Engine tab, wired
#              to the engine's --acad-pc3.  This is the only way to stop
#              AutoCAD opening every finished PDF in a viewer: "open in
#              viewer when done" is a custom property of the .pc3 itself,
#              not a system variable, so the GUI cannot switch it off with
#              a SETVAR -- the tooltip gives the Plotter Manager steps to
#              make a copy with it cleared.
#              Companion to engine 0.3.15, which fixes --monochrome being
#              silently ignored by both AutoCAD backends and stops a single
#              AutoCAD crash from failing every remaining drawing.
# %%%% 0.2.10: Merge bookmarks.
# Date: 2026-09-03
#              "Also merge every PDF into one document" now produces a
#              navigable document rather than a long scroll.  New "Merge
#              bookmarks" selector on the Finish tab: Folder tree (default,
#              nests each drawing under its source folders), Flat list (one
#              entry per drawing with its full relative path), or none.  The
#              selector is enabled only while merging is on -- a control that
#              silently does nothing is worse than an absent one.  The
#              equivalent-command box omits --merge-bookmarks when it is the
#              engine default, so the command stays the shortest one that
#              reproduces the run.  in_root is now passed through to the
#              engine's merge_pdfs: without it the outline falls back to bare
#              filenames and the folder structure is lost.
# %%%% 0.2.9: Revision history completed; scrub verified.
# Date: 2026-09-03
#              Documentation revision, no behavioural change.  The history
#              block below stopped at 0.2.0 while this file ran 0.2.8;
#              every revision from 0.2.1 forward is now recorded, newest
#              first, per the project template.  Final audit for public
#              release: no site-, project- or user-specific names or paths
#              in any shipped file.
# %%%% 0.2.8: Worker recycling off by default.
# Date: 2026-09-03
#              "Recycle worker after N files" now defaults to 0 (off) and
#              says so in its tooltip.  max_tasks_per_child silently forces
#              the spawn start method, so every recycled worker re-imports
#              this module -- Qt included -- before it can take another
#              file.  Measured: 24 trivial tasks, 1.21 s with recycling off
#              vs not finished in two minutes with it on.  The recycles are
#              also synchronised: 4 workers x 25 files means all four
#              respawn at file 100 at once, which looks exactly like the
#              GUI freezing at the hundredth document.  Enable it only when
#              "Report memory" shows RSS actually climbing.
# %%%% 0.2.7: retry-pending status in the results table.
# Date: 2026-09-03
#              A drawing that pass 1 could not convert was shown in red as
#              "failed" before the AutoCAD COM backend had been tried on it
#              at all -- it only runs in pass 2.  Pass-1 misses are now
#              amber "retry-pending", with "queued for the serial retry
#              with the full engine chain" in the log, and resolve to ok or
#              failed once pass 2 has actually run them.  Because pass 2
#              starts only after pass 1 has finished every drawing, the
#              amber rows can persist for a long time on a large run; that
#              is the design and the log now says so.
# %%%% 0.2.6: Documentation and identifier scrub for public release.
# Date: 2026-09-03
#              Tooltips, worked examples and the author block made generic:
#              no site-, project- or user-specific paths or names in any
#              shipped file.
# %%%% 0.2.5: Drawing-units control on the Page Setup tab.
# Date: 2026-09-03
#              Units selector (auto / mm / inch / m ...), auto by default,
#              exposing the engine's --units.  Without it a 44 x 34 inch
#              ANSI E sheet rendered as a 44 x 34 mm page.
# %%%% 0.2.4: Two-pass parallelism honoured in the worker.
# Date: 2026-09-03
#              The GUI previously ignored Backend.parallel_safe, which
#              would have put several workers on one COM Application
#              object.  ConversionWorker now splits the chain: _run_parallel
#              over the parallel-safe prefix, then _serial_retry of the
#              failures against the full chain.  The Performance tab states
#              which case applies before the run starts.
# %%%% 0.2.3: AutoCAD script overrides and full console capture.
# Date: 2026-09-03
#              Fields for --accore-script and --accore-lang, and the whole
#              accoreconsole transcript reaches the Detailed log on failure
#              instead of a truncated tail.
# %%%% 0.2.2: All Python logging routed into the Detailed log.
# Date: 2026-09-03
#              LogBridge/QtLogHandler installed on the root logger, so
#              engine, ezdxf and fontTools messages appear in the GUI and
#              in the detached log window rather than only on stderr.
# %%%% 0.2.1: Detachable log window.
# Date: 2026-09-03
#              View -> Open log in window (Ctrl+L).  The detached window
#              shares the same QTextDocument as the embedded tab, so the
#              two never diverge and nothing is buffered twice.
# %%%% 0.2.0: Full-option restructure; bundled LibreDWG; TrueView removed.
# Date: 2026-09-03
#              GUI restructured into five tabs so that EVERY engine option
#              is reachable -- the previous single-pane layout could not
#              hold them.
#                * NEW "Files & Output" tab: a real multi-directory list
#                  (add/remove, mixed files and folders), an explicit
#                  output-path panel, and a Structure radio pair --
#                  "Replicate source folder tree" vs "Flatten into one
#                  folder".  A live preview shows exactly where the first
#                  few PDFs will land, so the choice is visible rather
#                  than described.
#                * NEW "Performance" tab: parallelism is now chosen by
#                  MODE rather than by a bare number --
#                     - "Automatic (by CPU cores)" with a percentage,
#                     - "Fixed job count",
#                     - "Serial".
#                  See PARALLEL_MODE_NOTE for why cores is the better
#                  default here.  Adds worker recycling and RSS logging.
#                * NEW "Engine" tab: strategy selector now offers
#                  no-AutoCAD-first / AutoCAD-first / AutoCAD-ONLY /
#                  single, an explicit accoreconsole.exe path override,
#                  a per-drawing timeout, and the live backend probe.
#                * NEW "Page Setup" tab: paper (including AUTO, which
#                  reads the sheet size from the drawing's own paperspace
#                  page setup), orientation, max-page cap, margin, scale,
#                  monochrome, line-weight multiplier, background, and
#                  stray-entity trimming with its factor.
#                * NEW "Finish" tab: merge-to-single-PDF, manifest
#                  toggle, and 7-Zip/ZIP packaging of the whole output
#                  with a revision-stamped archive name.
#                * NEW detachable log: the log pane can be popped into
#                  its own resizable window ("Open log in window"), so a
#                  long run can be watched while the settings tabs stay
#                  usable.  Both views share one buffer.
#                * The batch now runs through a real ProcessPoolExecutor
#                  when more than one worker is selected -- 0.1.0 was
#                  serial for cancellation's sake.  Cancellation is still
#                  responsive because it is checked between completed
#                  futures rather than between files.
#                * DWG TrueView is gone from the engine list.  It is not
#                  hidden out of preference: it was tried and it crashed
#                  (STATUS_UNWIND c0000027) and raised a modal
#                  config-file-locked dialog.  See TrueViewBackend in the
#                  engine module.
#                * Windows LibreDWG binaries now ship beside this file in
#                  vendor/libredwg-win64/, so a Windows machine with no
#                  Autodesk software converts DWG out of the box.
# %%%% 0.1.0: First GUI.
# Date: 2026-09-02
#              Backend probe panel, fallback-chain strategy selector, page
#              setup, filters/presets, threaded run with live progress and
#              per-file results table, light/dark theme menu, and the
#              equivalent-command display.
# %%%%% Function Descriptions
#       main: build QApplication, apply theme, open the window, run the loop.
#       apply_theme: swap the whole application between light and dark
#           QPalettes.  Fusion style is forced first -- the native Windows
#           style ignores palettes, which would make the Dark menu item do
#           nothing at all.
#       resolve_worker_count: turn the chosen parallel MODE into an integer
#           worker count.  The one place that decision is made.
#       ConversionWorker: QObject moved onto a QThread; runs the batch,
#           emits progress/message/finished, supports cooperative cancel.
#       LogWindow: detachable log viewer sharing the main window's buffer.
#       MainWindow: the five-tab window and all of its handlers.
# %%%%% Variable Descriptions
#       DEFAULT_CORE_PERCENT: percent of logical cores used in Automatic mode.
#       WORKER_CAP: hard ceiling on workers, so a 64-core box does not launch
#           64 CAD processes at once.
#       PARALLEL_MODE_NOTE: the reasoning shown in the Performance tab.
# %%%%% More Info
#       Toolkit is Qt.py (the abstraction layer) with PySide6 as the binding,
#       so ``from Qt import QtWidgets`` rather than importing PySide6
#       directly.  An environment with another binding needs no change here,
#       only QT_PREFERRED_BINDING.
=============================================================================
"""
# %% Imports
from __future__ import annotations
# ============================================================================
# %%% IMPORTS - Standard library
# ============================================================================
import logging
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional
# ============================================================================
# %%% IMPORTS - Qt, through the Qt.py abstraction layer
# ============================================================================
# Qt.py (import name ``Qt``), not QtPy (import name ``qtpy``): two different
# packages.  PySide6 is the binding this window is written for, so it is tried
# first; the rest are fallbacks.  setdefault, so an operator's own choice of
# binding wins.  Qt.py splits this variable on os.pathsep.
os.environ.setdefault(
    "QT_PREFERRED_BINDING",
    os.pathsep.join(("PySide6", "PyQt6", "PySide2", "PyQt5")))
try:
    from Qt import QtCore, QtGui, QtWidgets
except ImportError as _exc:  # pragma: no cover - environment, not logic
    sys.stderr.write(
        "This GUI needs Qt.py and a Qt binding:\n"
        "    pip install Qt.py PySide6\n"
        f"(import failed: {_exc})\n"
    )
    raise SystemExit(2)
# Bound from QtCore rather than ``from Qt.QtCore import Qt``, which would
# shadow the abstraction layer's own module name.
Qt = QtCore.Qt
Signal = QtCore.Signal
Slot = QtCore.Slot
# ============================================================================
# %%% IMPORTS - the conversion engine (this folder, then support/)
# ============================================================================
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)
import dwg2pdf as engine   # noqa: E402
import dwg2pdf_help as helptext   # noqa: E402
import dwg2pdf_runner as runner   # noqa: E402

# ============================================================================
# %% SCRIPT-LEVEL KNOBS  (kept at the top per spec)
# ============================================================================
__author__ = "William W. Wallace"
__email__ = "naval.antennas@gmail.com"
__phone__ = "(304) 456-2216"
__revision__ = "0.4.0"

#: Percent of logical cores used by the "Automatic (by CPU cores)" mode.
DEFAULT_CORE_PERCENT = 75

#: Hard ceiling on workers regardless of mode or core count.  Past roughly
#: this many concurrent conversions the disk, not the CPU, is the limit --
#: and with the AutoCAD backend every worker is a licence checkout.
WORKER_CAP = 16

#: Shown in the Performance tab.  Kept as a constant so the reasoning lives
#: with the code that implements it rather than only in a docstring.
PARALLEL_MODE_NOTE = (
    "Every file is converted by a process of its own, so files do not wait "
    "for each other and any one of them can be skipped. Up to one per "
    "processor core the speed grows almost in step: two at once took half "
    "the time of one. Beyond that there is nothing to gain.\n\n"
    "Choose fewer when the machine is needed for other work.\n\n"
    "A graphics card helps only with OCR of scans and images (see Page "
    "Setup). Turning a drawing into a PDF is list-walking, not arithmetic, "
    "so there a card has nothing to do."
)

#: Default window geometry.
_DEFAULT_SIZE = (1180, 860)


# ============================================================================
# %% THEME
# ============================================================================
def apply_theme(app: QtWidgets.QApplication, dark: bool) -> None:
    """Switch the whole application between a light and a dark palette.

    Parameters
    ----------
    app : QtWidgets.QApplication
        The running application.
    dark : bool
        ``True`` for the dark palette.

    Notes
    -----
    Implemented as a :class:`QPalette` swap rather than a stylesheet, so it
    reaches every standard widget without enumerating them.  The Fusion style
    is forced in :func:`main` because the native Windows style paints from the
    OS theme and ignores the application palette -- without Fusion the Dark
    menu item would appear to do nothing.
    """
    if not dark:
        app.setPalette(app.style().standardPalette())
        return

    bg = QtGui.QColor(37, 37, 40)
    base = QtGui.QColor(28, 28, 30)
    text = QtGui.QColor(228, 228, 232)
    accent = QtGui.QColor(58, 130, 205)
    disabled = QtGui.QColor(130, 130, 136)

    pal = QtGui.QPalette()
    pal.setColor(QtGui.QPalette.Window, bg)
    pal.setColor(QtGui.QPalette.WindowText, text)
    pal.setColor(QtGui.QPalette.Base, base)
    pal.setColor(QtGui.QPalette.AlternateBase, bg)
    pal.setColor(QtGui.QPalette.ToolTipBase, base)
    pal.setColor(QtGui.QPalette.ToolTipText, text)
    pal.setColor(QtGui.QPalette.Text, text)
    pal.setColor(QtGui.QPalette.Button, bg)
    pal.setColor(QtGui.QPalette.ButtonText, text)
    pal.setColor(QtGui.QPalette.BrightText, QtGui.QColor(255, 90, 90))
    pal.setColor(QtGui.QPalette.Highlight, accent)
    pal.setColor(QtGui.QPalette.HighlightedText, QtGui.QColor(255, 255, 255))
    pal.setColor(QtGui.QPalette.Link, accent)
    for role in (QtGui.QPalette.WindowText, QtGui.QPalette.Text,
                 QtGui.QPalette.ButtonText):
        pal.setColor(QtGui.QPalette.Disabled, role, disabled)
    app.setPalette(pal)


# ============================================================================
# %% PYTHON LOGGING -> THE DETAILED LOG PANEL
# ============================================================================
class LogBridge(QtCore.QObject):
    """Carries formatted log lines from any thread to the GUI thread.

    A :class:`logging.Handler` can be called from a worker thread or from
    inside a library, and Qt widgets may only be touched from the GUI
    thread.  Emitting a signal is the sanctioned crossing: Qt queues it
    automatically when the emitter and receiver live on different threads.
    """

    line = Signal(str)


class QtLogHandler(logging.Handler):
    """A logging handler that feeds the GUI's Detailed log tab.

    Records that arrive before the window exists are buffered and replayed
    once a sink connects, so nothing logged during start-up is lost --
    which matters here, because the noisiest moment is ezdxf building its
    font cache during the very first backend probe.
    """

    def __init__(self, bridge: LogBridge) -> None:
        super().__init__()
        self.bridge = bridge
        self._buffer: List[str] = []
        self._live = False
        self.setFormatter(logging.Formatter("%(levelname)-7s %(name)s: %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = self.format(record)
        except Exception:  # noqa: BLE001 - never let logging break the app
            return
        if self._live:
            self.bridge.line.emit(text)
        else:
            self._buffer.append(text)

    def go_live(self) -> List[str]:
        """Switch to live emission and hand back anything buffered."""
        self._live = True
        buffered, self._buffer = self._buffer, []
        return buffered


def install_logging(level: int = logging.INFO,
                    *, verbose_libs: bool = False) -> QtLogHandler:
    """Route Python logging into the GUI and silence the benign font noise.

    Parameters
    ----------
    level : int
        Root logger level.  ``INFO`` shows the engine's per-drawing lines.

    Returns
    -------
    QtLogHandler
        The handler, for :meth:`MainWindow._attach_logging` to connect.

    Notes
    -----
    Two things happen here, and they are related.

    The engine, ezdxf and fontTools all log through the standard library.
    Without a handler those messages go to stderr -- invisible to anyone
    who launched the GUI by double-clicking it, and mixed in with the
    console for anyone who did not.  Sending them to the Detailed log tab
    is what makes that tab a real diagnostic view rather than a transcript
    of what this file chose to print.

    :func:`dwg2pdf.install_noise_filters` then absorbs the two known-benign
    third-party messages -- fontTools' ``'name' table stringOffset``
    complaint and ezdxf's ``ignoring DIMTXSTY override`` -- each explained
    once instead of repeated per font and per dimension.  See
    :class:`dwg2pdf._ThirdPartyNoiseFilter` for why both are harmless.

    That was not enough, and 0.2.18 says why.  Naming individual messages
    only absorbs the ones already met: ezdxf's recover pass emits
    ``Found non-unique entity handle`` and ``Found ENDBLK without a
    preceding BLOCK`` dozens of times per drawing, neither of them on the
    list, and on a real 1762-drawing set that buried the per-drawing
    progress entirely.  So the engine's :class:`dwg2pdf._LibraryCapFilter`
    and :class:`dwg2pdf._DedupFilter` are installed here too -- the same
    two, in the same order -- which handles library noise by CLASS rather
    than by name, and so covers the next one without a code change.

    Everything else, including genuinely broken fonts and every warning
    about the drawing itself, still reaches the panel.

    Parameters
    ----------
    verbose_libs : bool, optional
        Let library loggers through at *level*, as before 0.2.18.  The
        Log tab exposes this, because occasionally the question really is
        what ezdxf did to one particular drawing.
    """
    noise = engine.install_noise_filters()
    bridge = LogBridge()
    handler = QtLogHandler(bridge)
    # Backstop: also filter at the handler, in case a library logs the same
    # thing from a module the engine's logger list does not name.  Handler
    # filters DO drop records (the level check that precedes them only
    # matters if you try to demote a level rather than reject the record).
    handler.addFilter(noise)
    # ORDER MATTERS, for the reason the engine documents: filters run in
    # the order added and the first False drops the record, so capping
    # AFTER dedup would show a tally for a message the cap then hid.
    if not verbose_libs:
        handler.addFilter(engine._LibraryCapFilter(
            engine._LIBRARY_LOGGERS, max(level, logging.WARNING)))
    handler.addFilter(engine._DedupFilter(handler))
    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(handler)
    return handler


# ============================================================================
# %% PARALLELISM
# ============================================================================
def resolve_worker_count(mode: str, percent: int, fixed: int) -> int:
    """Turn the chosen parallel mode into an integer worker count.

    Parameters
    ----------
    mode : {"cores", "jobs", "serial"}
        ``"cores"`` scales with the machine, ``"jobs"`` is an explicit
        number, ``"serial"`` is one worker.
    percent : int
        Percent of logical cores to use in ``"cores"`` mode.
    fixed : int
        Worker count for ``"jobs"`` mode.

    Returns
    -------
    int
        At least 1, at most :data:`WORKER_CAP`.

    Notes
    -----
    This is the single place the decision is made, so the Performance tab,
    the equivalent-command display and the actual run can never disagree --
    which they would if each recomputed it.
    """
    if mode == "serial":
        return 1
    if mode == "jobs":
        return max(1, min(int(fixed), WORKER_CAP))
    cores = os.cpu_count() or 1
    want = int(round(cores * (max(1, min(100, int(percent))) / 100.0)))
    return max(1, min(want, WORKER_CAP))


# ============================================================================
# %% WORKER THREAD
# ============================================================================
class ConversionWorker(QtCore.QObject):
    """Runs a batch conversion off the GUI thread.

    Signals
    -------
    progress(int done, int total, dict row)
        Emitted after each drawing.  ``row`` is a manifest row.
    message(str)
        A line for the log pane.
    finished(list rows, float seconds, bool cancelled)
        Emitted exactly once when the run ends, however it ends.

    Notes
    -----
    A batch of thousands of drawings takes minutes to hours.  Running it on
    the GUI thread would give a frozen "not responding" window for the whole
    run, so the work happens here and results arrive as queued signals -- the
    widgets are only ever touched from the GUI thread.

    Every drawing runs in a process of its own (:mod:`dwg2pdf_runner`), so
    Cancel and Skip act at once.  A finished PDF is moved into place in one
    step, so nothing half-written stays behind.
    """

    progress = Signal(int, int, dict)
    event = Signal(dict)
    message = Signal(str)
    finished = Signal(list, float, bool)

    def __init__(self, options: Dict[str, Any]) -> None:
        super().__init__()
        self._options = options
        #: Skip, retry and cancel, safe to call from the window's thread.
        self.control = runner.BatchControl()

    def cancel(self) -> None:
        """Stop the run now.  Finished PDFs stay."""
        self.control.cancel()
        self.message.emit("Cancelling...")

    # ------------------------------------------------------------------
    @Slot()
    def run(self) -> None:
        """Do the conversion.  Invoked by the thread's ``started`` signal."""
        started = time.perf_counter()
        rows: List[Dict[str, Any]] = []
        cancelled = False
        opts = self._options

        try:
            sources = opts["sources"]
            total = len(sources)
            chain_names = [c.name for c in opts["chain"]]
            workers = int(opts["workers"])

            self.message.emit("Engine chain : " + " -> ".join(chain_names))
            self.message.emit("Workers      : %d" % workers)
            self.message.emit("Output root  : %s" % opts["out_root"])
            self.message.emit("Structure    : %s"
                              % ("flattened" if opts["flat"]
                                 else "mirrors the source tree"))
            self.message.emit("Drawings     : %d" % total)

            # 0.2.17 called engine.check_decoder() explicitly here,
            # because this window did not call run_batch().  It does now
            # (0.2.19), and run_batch() performs the check itself -- and
            # its warning reaches the Detailed log tab through
            # QtLogHandler on the root logger.  Calling it again here
            # would simply print the paragraph twice, which is the defect
            # 0.4.3 fixed in the engine.

            self.message.emit("-" * 60)

            # THE SAME CALL THE CLI MAKES.  Everything below the two
            # callbacks -- the two-pass split, worker recycling, the
            # spawn context, settings propagation, the decoder check,
            # input-order restoration -- belongs to run_batch() and is
            # no longer duplicated here.  See the 0.2.19 note: the copy
            # this replaced is why check_decoder() never fired in the
            # GUI.
            def on_progress(done_n: int, total_n: int, row: dict) -> None:
                """One drawing finished.  Runs in whichever thread ran it."""
                self.progress.emit(done_n, total_n, row)

            rows = engine.run_batch(
                sources,
                opts["in_root"],
                opts["out_root"],
                opts["chain"],
                opts["spec"],
                workers=workers,
                flat=opts["flat"],
                timeout=opts["timeout"],
                skip_existing=opts["skip_existing"],
                keep_old=opts.get("keep_old", False),
                recycle_after=opts.get("recycle_after", 0),
                report_memory=opts.get("report_memory", False),
                progress=on_progress,
                control=self.control,
                events=self.event.emit,
                retry_set_aside=opts.get("retry_set_aside", True),
                autocad_workers=opts.get("autocad_workers", 2),
            )
            cancelled = self.control.cancelled

            if rows and opts.get("write_manifest", True):
                csv_path, json_path = engine.write_manifest(
                    rows, opts["out_root"], opts["spec"],
                    " -> ".join(chain_names),
                )
                self.message.emit("Manifest: %s, %s"
                                  % (csv_path.name, json_path.name))

            if rows and opts.get("merge_path"):
                # in_root is what the bookmark titles are made relative to --
                # without it the outline degrades to bare filenames and the
                # folder structure the user asked for is lost.
                merged = engine.merge_pdfs(
                    rows, Path(opts["merge_path"]),
                    in_root=opts.get("in_root"),
                    bookmarks=opts.get("merge_bookmarks", "tree"),
                )
                if merged:
                    self.message.emit("Merged PDF: %s" % merged)

            if rows and opts.get("archive_path"):
                made = self._make_archive(
                    opts["out_root"], Path(opts["archive_path"]),
                    opts.get("archive_format", "7z"),
                )
                if made:
                    self.message.emit("Archive: %s (%s)"
                                      % (made, _human(made.stat().st_size)))

        except Exception as exc:  # noqa: BLE001 - a GUI must not die silently
            self.message.emit("ERROR: %s: %s" % (type(exc).__name__, exc))
            self.message.emit(traceback.format_exc())

        self.finished.emit(rows, time.perf_counter() - started, cancelled)

    # ------------------------------------------------------------------



    def _make_archive(self, out_root: Path, target: Path,
                      fmt: str) -> Optional[Path]:
        """Package the whole output folder into one archive.

        Parameters
        ----------
        out_root : pathlib.Path
            Folder to archive.
        target : pathlib.Path
            Archive path.  Its suffix is corrected to match *fmt*.
        fmt : {"7z", "zip"}
            ``"7z"`` is tried first when requested; if no 7-Zip binary is on
            the machine the code falls back to ZIP and says so, rather than
            failing at the very end of a long run.

        Returns
        -------
        pathlib.Path or None
            The archive written, or ``None`` on failure.
        """
        import shutil

        if fmt == "7z":
            exe = (shutil.which("7z") or shutil.which("7za")
                   or shutil.which("7zz")
                   or _first_existing([
                       r"C:\Program Files\7-Zip\7z.exe",
                       r"C:\Program Files (x86)\7-Zip\7z.exe",
                   ]))
            if exe:
                target = target.with_suffix(".7z")
                if target.exists():
                    target.unlink()
                self.message.emit("Packaging with 7-Zip: %s" % exe)
                proc = subprocess.run(
                    [str(exe), "a", "-t7z", "-mx=7", str(target),
                     str(out_root / "*")],
                    capture_output=True, text=True, errors="replace",
                )
                if target.is_file() and target.stat().st_size > 0:
                    return target
                self.message.emit(
                    "7-Zip failed (rc=%d): %s -- falling back to ZIP"
                    % (proc.returncode,
                       (proc.stderr or proc.stdout).strip()[:200])
                )
            else:
                self.message.emit(
                    "No 7-Zip binary found (7z/7za/7zz). Falling back to "
                    "ZIP. Install 7-Zip from https://www.7-zip.org for .7z."
                )

        # ZIP fallback: pure standard library, always available.
        base = str(target.with_suffix(""))
        made = shutil.make_archive(base, "zip", root_dir=str(out_root))
        return Path(made)


def _first_existing(paths) -> Optional[str]:
    """Return the first path in *paths* that exists on disk, else ``None``."""
    for p in paths:
        if os.path.isfile(p):
            return p
    return None


def _human(n: float) -> str:
    """Format a byte count, e.g. ``"1.4 MiB"``."""
    for unit in ("B", "KiB", "MiB", "GiB"):
        if abs(n) < 1024.0:
            return "%.1f %s" % (n, unit)
        n /= 1024.0
    return "%.1f TiB" % n


# ============================================================================
# %% FILES BEING CONVERTED, AND FILES SET ASIDE
# ============================================================================
class ActivePane(QtWidgets.QScrollArea):
    """One line per file being converted: name, bar, stage, Skip button."""

    skip = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        body = QtWidgets.QWidget()
        self._grid = QtWidgets.QGridLayout(body)
        self._grid.setColumnStretch(1, 1)
        self._grid.setAlignment(Qt.AlignTop)
        self.setWidget(body)
        self._idle = QtWidgets.QLabel("Nothing is being converted.")
        self._grid.addWidget(self._idle, 0, 0, 1, 5)
        #: source -> its widgets
        self.lines: Dict[str, dict] = {}
        self._free: List[int] = []
        self._next = 1
        self._clock = QtCore.QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._tick)

    def start(self, source: str, label: str) -> None:
        """Add a line for a file that has just been started."""
        self.end(source)
        row = self._free.pop(0) if self._free else self._next
        if row == self._next:
            self._next += 1
        name = QtWidgets.QLabel(Path(source).name)
        name.setToolTip(source)
        bar = QtWidgets.QProgressBar()
        bar.setRange(0, 100)
        bar.setTextVisible(True)
        stage = QtWidgets.QLabel(label)
        stage.setMinimumWidth(170)
        clock = QtWidgets.QLabel("0 s")
        clock.setMinimumWidth(48)
        button = QtWidgets.QPushButton("Skip")
        button.setToolTip(
            "Stop this file now and set it aside. It is tried again after\n"
            "all the others; see the 'Set aside' tab.")
        button.clicked.connect(lambda _=False, s=source: self._skip(s))
        for column, widget in enumerate((name, bar, stage, clock, button)):
            self._grid.addWidget(widget, row, column)
        self.lines[source] = {"row": row, "bar": bar, "stage": stage,
                              "clock": clock, "button": button,
                              "began": time.monotonic(),
                              "widgets": (name, bar, stage, clock, button)}
        self._idle.hide()
        self._clock.start()

    def stage(self, source: str, text: str, fraction: float) -> None:
        """Move a file's bar."""
        line = self.lines.get(source)
        if line is None:
            return
        # A second engine starts over; the bar must not run backwards within
        # one engine.
        value = int(round(100 * max(0.0, min(1.0, fraction))))
        if text.startswith("trying ") or value > line["bar"].value():
            line["bar"].setValue(value)
        line["stage"].setText(text)

    def end(self, source: str) -> None:
        """Remove a file's line."""
        line = self.lines.pop(source, None)
        if line is None:
            return
        for widget in line["widgets"]:
            self._grid.removeWidget(widget)
            widget.hide()
            widget.deleteLater()
        self._free.append(line["row"])
        self._free.sort()
        if not self.lines:
            self._idle.show()
            self._clock.stop()

    def clear(self) -> None:
        """Remove every line."""
        for source in list(self.lines):
            self.end(source)

    def _skip(self, source: str) -> None:
        line = self.lines.get(source)
        if line is not None:
            line["button"].setEnabled(False)
            line["stage"].setText("stopping...")
        self.skip.emit(source)

    def _tick(self) -> None:
        for line in self.lines.values():
            line["clock"].setText(
                "%d s" % (time.monotonic() - line["began"]))


class AsidePane(QtWidgets.QWidget):
    """Files that were skipped or ran out of time, waiting for a new try."""

    retry = Signal(list)
    forget = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.note = QtWidgets.QLabel(
            "Files you skipped, and files that ran past the time limit. They "
            "are tried once more after all the others, with four times the "
            "limit.")
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        self.table = QtWidgets.QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Drawing", "State", "Why"])
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        head.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        head.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectRows)
        box.addWidget(self.table, 1)
        row = QtWidgets.QHBoxLayout()
        self.now_btn = QtWidgets.QPushButton("Try selected now")
        self.now_btn.setToolTip(
            "During a run: put the selected files next in line.\n"
            "After a run: convert them.\n"
            "Without a selection, all of them.")
        self.now_btn.clicked.connect(lambda: self.retry.emit(self.chosen()))
        self.drop_btn = QtWidgets.QPushButton("Remove selected")
        self.drop_btn.setToolTip("Do not try the selected files again.")
        self.drop_btn.clicked.connect(self._drop)
        row.addWidget(self.now_btn)
        row.addWidget(self.drop_btn)
        row.addStretch(1)
        box.addLayout(row)

    def _row(self, source: str) -> int:
        for i in range(self.table.rowCount()):
            if self.table.item(i, 0).data(Qt.UserRole) == source:
                return i
        return -1

    def sources(self) -> List[str]:
        """Every file in the list."""
        return [self.table.item(i, 0).data(Qt.UserRole)
                for i in range(self.table.rowCount())]

    def chosen(self) -> List[str]:
        """The selected files, or all of them."""
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        every = self.sources()
        return [every[i] for i in rows] if rows else every

    def put(self, source: str, state: str, why: str) -> None:
        """Add a file, or update its state."""
        i = self._row(source)
        if i < 0:
            i = self.table.rowCount()
            self.table.insertRow(i)
            item = QtWidgets.QTableWidgetItem(Path(source).name)
            item.setData(Qt.UserRole, source)
            item.setToolTip(source)
            self.table.setItem(i, 0, item)
        elif not why:
            why = self.table.item(i, 2).text()
        self.table.setItem(i, 1, QtWidgets.QTableWidgetItem(state))
        self.table.setItem(i, 2, QtWidgets.QTableWidgetItem(why))

    def remove(self, source: str) -> None:
        """Take a file off the list."""
        i = self._row(source)
        if i >= 0:
            self.table.removeRow(i)

    def _drop(self) -> None:
        if not self.table.selectedIndexes():
            return
        gone = self.chosen()
        for source in gone:
            self.remove(source)
        self.forget.emit(gone)

    def clear(self) -> None:
        """Empty the list."""
        self.table.setRowCount(0)


# ============================================================================
# %% DETACHABLE LOG WINDOW
# ============================================================================
class LogWindow(QtWidgets.QMainWindow):
    """A free-standing viewer onto the main window's log buffer.

    A long conversion is exactly when you want to read the log and change
    settings at the same time, which a tab cannot do.  This is a real
    top-level window, so it can be moved to a second monitor and resized
    independently.  It shares the parent's :class:`QTextDocument`, so both
    views scroll the same text with no copying and no risk of divergence.
    """

    def __init__(self, source_view: QtWidgets.QPlainTextEdit, parent=None):
        super().__init__(parent)
        self.setWindowTitle("dwg2pdf - detailed log")
        self.resize(920, 620)

        self.view = QtWidgets.QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setFont(QtGui.QFont("Monospace", 9))
        self.view.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        # Share the document rather than copy the text.
        self.view.setDocument(source_view.document())
        self.setCentralWidget(self.view)

        bar = self.addToolBar("log")
        act_bottom = bar.addAction("Scroll to end")
        act_bottom.triggered.connect(
            lambda: self.view.verticalScrollBar().setValue(
                self.view.verticalScrollBar().maximum()
            )
        )
        act_copy = bar.addAction("Copy all")
        act_copy.triggered.connect(
            lambda: QtWidgets.QApplication.clipboard().setText(
                self.view.toPlainText()
            )
        )
        act_save = bar.addAction("Save as...")
        act_save.triggered.connect(self._save)

    def _save(self) -> None:
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save log", "dwg2pdf_log.txt", "Text files (*.txt)"
        )
        if fn:
            Path(fn).write_text(self.view.toPlainText(), encoding="utf-8")


# ============================================================================
# %% MAIN WINDOW
# ============================================================================
class MainWindow(QtWidgets.QMainWindow):
    """The application window: five settings tabs plus results and log."""

    def __init__(self, log_handler: Optional["QtLogHandler"] = None) -> None:
        super().__init__()
        self.setWindowTitle(
            "dwg2pdf %s - DWG/DXF to PDF (GUI %s)"
            % (engine.__revision__, __revision__)
        )
        self._log_handler = log_handler
        self.resize(*_DEFAULT_SIZE)

        self._thread: Optional[QtCore.QThread] = None
        self._worker: Optional[ConversionWorker] = None
        self._sources: List[Path] = []
        self._log_window: Optional[LogWindow] = None
        self._dark = False

        self._build_menu()
        self._build_ui()
        self.helper = helptext.Helper(self)     # before the memory is loaded
        self.statusBar().addPermanentWidget(QtWidgets.QLabel(
            "F1 or right-click: what is this?"))
        self._attach_logging()
        self.refresh_backends()
        self.load_memory()
        self._update_command()

    # ------------------------------------------------------------------
    # %%% Construction
    # ------------------------------------------------------------------
    def _build_menu(self) -> None:
        """File / View / Help menus, including the Light/Dark switch."""
        m_file = self.menuBar().addMenu("&File")
        m_file.addAction("Add &folder...").triggered.connect(self._add_folder)
        m_file.addAction("Add f&iles...").triggered.connect(self._add_files)
        act_new = m_file.addAction("Start a &new set")
        act_new.setShortcut(QtGui.QKeySequence.New)
        act_new.triggered.connect(self.new_set)
        m_file.addSeparator()
        m_file.addAction("Re-&probe engines").triggered.connect(
            self.refresh_backends)
        m_file.addSeparator()
        act_quit = m_file.addAction("&Quit")
        act_quit.setShortcut(QtGui.QKeySequence.Quit)
        act_quit.triggered.connect(self.close)

        m_view = self.menuBar().addMenu("&View")
        self._theme_group = QtGui.QActionGroup(self)
        self._theme_group.setExclusive(True)
        for label, is_dark in (("&Light", False), ("&Dark", True)):
            act = QtGui.QAction(label, self, checkable=True)
            act.setChecked(is_dark == self._dark)
            act.triggered.connect(lambda _=False, d=is_dark: self.set_theme(d))
            self._theme_group.addAction(act)
            m_view.addAction(act)
        m_view.addSeparator()
        act_log = m_view.addAction("Open &log in window")
        act_log.setShortcut("Ctrl+L")
        act_log.triggered.connect(self.open_log_window)

        m_help = self.menuBar().addMenu("&Help")
        act_what = m_help.addAction("&What is this?  (then click a control)")
        act_what.setShortcut("Shift+F1")
        act_what.triggered.connect(lambda _=False: self.helper.ask())
        act_book = m_help.addAction("User &manual (PDF)")
        act_book.triggered.connect(self._open_manual)
        m_help.addSeparator()
        m_help.addAction("&About").triggered.connect(self._about)

    def _build_ui(self) -> None:
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        outer = QtWidgets.QVBoxLayout(central)

        split = QtWidgets.QSplitter(Qt.Vertical)
        outer.addWidget(split, 1)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._tab_files(), "Files && Output")
        self.tabs.addTab(self._tab_engine(), "Engine")
        self.tabs.addTab(self._tab_page(), "Page Setup")
        self.tabs.addTab(self._tab_performance(), "Performance")
        self.tabs.addTab(self._tab_finish(), "Finish")
        split.addWidget(self.tabs)
        split.addWidget(self._results_panel())
        split.setSizes([470, 330])

        outer.addWidget(self._command_panel())
        outer.addLayout(self._action_bar())
        self.statusBar().showMessage("Ready")

    # -- Tab 1: Files & Output ----------------------------------------
    def _tab_files(self) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)

        # --- selected inputs -----------------------------------------
        gb_in = QtWidgets.QGroupBox("Selected drawing folders and files")
        v = QtWidgets.QVBoxLayout(gb_in)
        self.in_list = QtWidgets.QListWidget()
        self.in_list.setSelectionMode(
            QtWidgets.QAbstractItemView.ExtendedSelection)
        self.in_list.setToolTip(
            "Any mix of folders and individual drawings. Folders are "
            "searched (recursively unless turned off below)."
        )
        v.addWidget(self.in_list, 1)
        row = QtWidgets.QHBoxLayout()
        for text, slot in (("Add folder...", self._add_folder),
                           ("Add files...", self._add_files),
                           ("Add from list...", self._add_list),
                           ("Remove selected", self._remove_selected),
                           ("Clear", self._clear_inputs),
                           ("Start a new set", self.new_set)):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        lay.addWidget(gb_in, 1)

        # --- filters --------------------------------------------------
        gb_f = QtWidgets.QGroupBox("Which drawings")
        f = QtWidgets.QFormLayout(gb_f)
        self.preset_combo = QtWidgets.QComboBox()
        self.preset_combo.addItem("(everything)", None)
        for key in sorted(engine.PRESETS):
            if key != "all":
                self.preset_combo.addItem(key, engine.PRESETS[key])
        self.preset_combo.setToolTip(
            "Named path filters - shorthand for a --filter regular "
            "expression.\n\nEdit PRESETS at the top of dwg2pdf.py to name "
            "the subsets you actually use; they appear here automatically."
        )
        self.preset_combo.currentIndexChanged.connect(self._rescan)
        f.addRow("Preset", self.preset_combo)

        self.filter_edit = QtWidgets.QLineEdit()
        self.filter_edit.setPlaceholderText(
            "case-insensitive regular expression; overrides the preset")
        self.filter_edit.textChanged.connect(self._rescan)
        f.addRow("Filter (regex)", self.filter_edit)

        self.pattern_edit = QtWidgets.QLineEdit()
        self.pattern_edit.setPlaceholderText("filename glob, e.g. ASSY-*.dwg")
        self.pattern_edit.textChanged.connect(self._rescan)
        f.addRow("Filename glob", self.pattern_edit)

        self.limit_spin = QtWidgets.QSpinBox()
        self.limit_spin.setRange(0, 1000000)
        self.limit_spin.setSpecialValueText("no limit")
        self.limit_spin.setToolTip("Stop after N drawings, for a trial run.")
        self.limit_spin.valueChanged.connect(self._rescan)
        f.addRow("Limit", self.limit_spin)

        hb = QtWidgets.QHBoxLayout()
        self.recursive_cb = QtWidgets.QCheckBox("Search subfolders")
        self.recursive_cb.setChecked(True)
        self.recursive_cb.stateChanged.connect(self._rescan)
        self.dxf_cb = QtWidgets.QCheckBox("Include .dxf")
        self.dxf_cb.setChecked(True)
        self.dxf_cb.stateChanged.connect(self._rescan)
        self.imgdpi_spin = QtWidgets.QSpinBox()
        self.imgdpi_spin.setRange(0, 2400)
        self.imgdpi_spin.setValue(0)
        self.imgdpi_spin.setSpecialValueText("every pixel (highest)")
        self.imgdpi_spin.setSuffix(" dpi")
        self.imgdpi_spin.setToolTip(
            "Cap the resolution of converted images (--image-max-dpi).\n"
            "Lower values shrink the PDF and the memory needed; the default\n"
            "keeps every pixel the image has."
        )
        self.imgdpi_spin.valueChanged.connect(self._update_command)

        self.imglossless_cb = QtWidgets.QCheckBox("Lossless image pages")
        self.imglossless_cb.setToolTip(
            "Embed converted images without re-encoding them as JPEG\n"
            "(--image-lossless). Larger files, no generation loss."
        )
        self.imglossless_cb.stateChanged.connect(self._update_command)

        self.images_cb = QtWidgets.QCheckBox("Also convert image files")
        self.images_cb.setToolTip(
            "Also convert any image files found in the selected folders:\n"
            "JPEG, PNG, TIFF, BMP, GIF, WebP, JPEG 2000, AVIF, ICO, Netpbm,\n"
            "Targa, PCX, EPS, and Windows metafiles (.emf/.wmf).\n"
            "\n"
            "Each becomes a PDF beside the drawings, named after the source\n"
            "file, and appears in the combined PDF's bookmarks under that\n"
            "same name. A multi-page TIFF or GIF becomes a multi-page PDF\n"
            "with one bookmark per page.\n"
            "\n"
            "Clear this if the folders also hold thumbnails, logos or\n"
            "correspondence that should not become PDFs.\n"
            "\n"
            ".emf and .wmf need Windows -- they are rendered through the\n"
            "Windows GDI, and cannot be rasterised on Linux or macOS.\n"
            "\n"
            "LARGE SCANS: if this archive holds large-format scans (240+\n"
            "megapixels is normal for an E-size sheet at archival dpi),\n"
            "install pyvips -- 'pip install pyvips pyvips-binary'. Measured\n"
            "on a 244 MP scan it needs 76 MB per worker instead of 603 MB,\n"
            "and runs twice as fast. Everything still works without it."
        )
        self.images_cb.setChecked(True)
        self.images_cb.stateChanged.connect(self._rescan)
        self.skip_cb = QtWidgets.QCheckBox("Skip already-converted")
        self.skip_cb.setChecked(True)
        self.skip_cb.setToolTip(
            "Resume: a drawing whose PDF exists and is no older than the "
            "drawing is left alone."
        )
        self.skip_cb.stateChanged.connect(self._update_command)
        self.redo_cb = QtWidgets.QCheckBox("Redo pages from older versions")
        self.redo_cb.setChecked(True)
        self.redo_cb.setToolTip(
            "Goes with 'Skip already-converted'.  Every PDF names the version "
            "of dwg2pdf that made it.\nPages made before the last fault in "
            "drawing was mended are converted again.\nA PDF from "
            "another program is not judged by this."
        )
        self.redo_cb.stateChanged.connect(self._update_command)
        self.skip_cb.toggled.connect(self.redo_cb.setEnabled)
        for cb in (self.recursive_cb, self.dxf_cb, self.images_cb,
                   self.skip_cb, self.redo_cb):
            hb.addWidget(cb)
        hb.addStretch(1)
        f.addRow("", hb)

        self.found_label = QtWidgets.QLabel("Nothing selected")
        font = self.found_label.font()
        font.setBold(True)
        self.found_label.setFont(font)
        f.addRow("Matched", self.found_label)
        lay.addWidget(gb_f)

        # --- output ---------------------------------------------------
        gb_out = QtWidgets.QGroupBox("Output")
        o = QtWidgets.QFormLayout(gb_out)
        self.out_edit = QtWidgets.QLineEdit()
        self.out_edit.setPlaceholderText("where the PDFs go")
        self.out_edit.textChanged.connect(self._refresh_preview)
        o.addRow("Output folder", self._with_browse(
            self.out_edit, self._pick_output))

        self.structure_group = QtWidgets.QButtonGroup(self)
        self.rb_mirror = QtWidgets.QRadioButton(
            "Replicate the source folder structure")
        self.rb_flat = QtWidgets.QRadioButton(
            "Flatten - every PDF in the output folder")
        self.rb_mirror.setChecked(True)
        self.rb_mirror.setToolTip(
            "The output tree mirrors the input tree, so a drawing in "
            "Sheets\\Panels lands in <output>\\Sheets\\Panels."
        )
        self.rb_flat.setToolTip(
            "Everything in one folder. Watch for name collisions - two "
            "drawings called Detail.dwg in different folders become one PDF."
        )
        self.structure_group.addButton(self.rb_mirror, 0)
        self.structure_group.addButton(self.rb_flat, 1)
        self.rb_mirror.toggled.connect(self._refresh_preview)
        sv = QtWidgets.QVBoxLayout()
        sv.addWidget(self.rb_mirror)
        sv.addWidget(self.rb_flat)
        o.addRow("Structure", sv)

        self.preview_view = QtWidgets.QPlainTextEdit()
        self.preview_view.setReadOnly(True)
        self.preview_view.setMaximumHeight(110)
        self.preview_view.setFont(QtGui.QFont("Monospace", 8))
        self.preview_view.setToolTip(
            "Where the first few PDFs will actually be written.")
        o.addRow("Preview", self.preview_view)
        lay.addWidget(gb_out)

        # --- how many at once -----------------------------------------
        line = QtWidgets.QHBoxLayout()
        line.addWidget(QtWidgets.QLabel("Convert at the same time:"))
        self.jobs_spin = QtWidgets.QSpinBox()
        self.jobs_spin.setRange(1, WORKER_CAP)
        self.jobs_spin.setValue(resolve_worker_count(
            "cores", DEFAULT_CORE_PERCENT, 1))
        self.jobs_spin.setSuffix(" file(s)")
        self.jobs_spin.setToolTip(
            "How many files are converted at once (--workers). About one per\n"
            "processor core is fastest; this machine has %d. It can be\n"
            "changed while a conversion runs." % (os.cpu_count() or 1))
        self.jobs_spin.valueChanged.connect(self._jobs_changed)
        line.addWidget(self.jobs_spin)
        line.addStretch(1)
        lay.addLayout(line)
        return w

    def _jobs_changed(self, count: int) -> None:
        """Use the new number now if a conversion runs."""
        if hasattr(self, "par_combo"):
            index = self.par_combo.findData("jobs")
            if self.par_combo.currentIndex() != index:
                self.par_combo.setCurrentIndex(index)
            else:
                self._parallel_changed()
        if self._worker is not None:
            self._worker.control.set_workers(count)

    # -- Tab 2: Engine -------------------------------------------------
    def _tab_engine(self) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)

        gb = QtWidgets.QGroupBox("Conversion strategy")
        f = QtWidgets.QFormLayout(gb)
        self.strategy_combo = QtWidgets.QComboBox()
        self.strategy_combo.addItem(
            "Without AutoCAD first, fall back to AutoCAD", "no-autocad-first")
        self.strategy_combo.addItem(
            "AutoCAD first, fall back to the rest", "autocad-first")
        self.strategy_combo.addItem(
            "AutoCAD only (no fallback)", "autocad-only")
        self.strategy_combo.addItem(
            "Never use AutoCAD", "no-autocad")
        self.strategy_combo.addItem(
            "Best available only (no fallback)", "single")
        self.strategy_combo.setToolTip(
            "The fallback is per drawing, not per run: if one sheet defeats "
            "the first engine, only that sheet goes to the next one.\n"
            "\n"
            "'Never use AutoCAD' is worth knowing about. AutoCAD is the only\n"
            "engine that starts a GUI application, checks out a licence seat,\n"
            "can raise a modal dialog, and may hand each finished PDF to a\n"
            "viewer. When the free decoder already converts almost every\n"
            "sheet, paying all of that for the last one per cent is often the\n"
            "wrong trade -- the drawings it cannot decode are then reported\n"
            "as failures you can re-run separately."
        )
        self.strategy_combo.currentIndexChanged.connect(self._update_command)
        f.addRow("Strategy", self.strategy_combo)

        self.backend_combo = QtWidgets.QComboBox()
        self.backend_combo.currentIndexChanged.connect(self._update_command)
        self.backend_combo.setToolTip(
            "Force one engine and disable the fallback chain entirely.")
        f.addRow("Force engine", self.backend_combo)

        self.acc_edit = QtWidgets.QLineEdit()
        self.acc_edit.setPlaceholderText(
            r"auto-detected; e.g. C:\Program Files\Autodesk\AutoCAD 2025\accoreconsole.exe")
        self.acc_edit.setToolTip(
            "Override the path to AutoCAD's accoreconsole.exe.\n"
            "Only needed if AutoCAD is installed somewhere unusual."
        )
        self.acc_edit.textChanged.connect(self._update_command)
        f.addRow("accoreconsole.exe", self._with_browse(
            self.acc_edit, self._pick_accore))

        self.timeout_spin = QtWidgets.QSpinBox()
        self.timeout_spin.setRange(10, 3600)
        self.timeout_spin.setValue(300)
        self.timeout_spin.setSuffix(" s")
        self.timeout_spin.valueChanged.connect(self._update_command)
        f.addRow("Timeout per drawing", self.timeout_spin)

        self.accscript_edit = QtWidgets.QLineEdit()
        self.accscript_edit.setPlaceholderText(
            "optional .scr template; '{output}' is replaced with the PDF path")
        self.accscript_edit.setToolTip(
            "Replaces the generated AutoCAD script entirely. Use if your\n"
            "AutoCAD release's -EXPORTPDF prompt sequence differs.\n\n"
            "Remember: in an AutoCAD script a SPACE is Enter, so any path\n"
            "must be in double quotes."
        )
        self.accscript_edit.textChanged.connect(self._update_command)
        f.addRow("AutoCAD script", self._with_browse(
            self.accscript_edit, self._pick_accscript))

        self.acccmd_combo = QtWidgets.QComboBox()
        self.acccmd_combo.addItem("-PLOT (recommended)", "plot")
        self.acccmd_combo.addItem("-EXPORTPDF", "exportpdf")
        self.acccmd_combo.setToolTip(
            "The AutoCAD command the core console is driven with\n"
            "(--accore-command). These two are the only ones it can use."
        )
        self.acccmd_combo.currentIndexChanged.connect(self._update_command)
        f.addRow("AutoCAD command", self.acccmd_combo)

        self.acclang_edit = QtWidgets.QLineEdit()
        self.acclang_edit.setPlaceholderText("blank = do not pass /l")
        self.acclang_edit.setToolTip(
            "AutoCAD /l language code, e.g. en-US. Leave blank unless you\n"
            "know the pack is installed: passing an absent one fails with\n"
            "'Unable to Process Configuration File', which looks like a plot\n"
            "problem and is not one."
        )
        self.acclang_edit.textChanged.connect(self._update_command)
        f.addRow("AutoCAD language", self.acclang_edit)

        self.pc3_edit = QtWidgets.QLineEdit()
        self.pc3_edit.setPlaceholderText("blank = DWG To PDF.pc3")
        self.pc3_edit.setToolTip(
            "Plotter configuration for the full-AutoCAD (acad-com) backend.\n"
            "\n"
            "THIS IS HOW YOU STOP AUTOCAD OPENING EVERY FINISHED PDF IN A\n"
            "VIEWER. 'Open in viewer when done' is a custom property of the\n"
            ".pc3 itself, not a system variable, so no SETVAR can turn it\n"
            "off from here.\n"
            "\n"
            "In AutoCAD: Plotter Manager -> copy 'DWG To PDF.pc3' ->\n"
            "Properties -> Custom Properties -> clear that box -> save the\n"
            "copy under a new name, and put that name here."
        )
        self.pc3_edit.textChanged.connect(self._update_command)
        f.addRow("AutoCAD plotter (.pc3)", self.pc3_edit)

        # System printers cannot be driven headlessly at all -- warn in
        # place rather than letting a 1800-sheet run discover it.
        self.pc3_warn = QtWidgets.QLabel("")
        self.pc3_warn.setWordWrap(True)
        self.pc3_warn.setStyleSheet("color: #b45309;")
        self.pc3_warn.hide()
        f.addRow("", self.pc3_warn)

        # -- 0.5.2 additions ------------------------------------------------
        self.device_edit = QtWidgets.QLineEdit()
        self.device_edit.setPlaceholderText("blank = measure it (calibrate)")
        self.device_edit.setToolTip(
            "Pin the accoreconsole plot-device answer and SKIP calibration.\n"
            "\n"
            "Calibration measures the answer by trying each plotter in turn.\n"
            "The winner is cached on a class attribute, so on Windows -- where\n"
            "the pool uses 'spawn' -- every respawned worker pays for it\n"
            "again. Measured on a machine with 20 plotters: 20 x 60 s per\n"
            "worker process.\n"
            "\n"
            "Once a run has reported which device won, put it here and the\n"
            "cost disappears."
        )
        self.device_edit.textChanged.connect(self._update_command)
        f.addRow("AutoCAD plot device", self.device_edit)

        self.probe_spin = QtWidgets.QSpinBox()
        self.probe_spin.setRange(5, 600)
        self.probe_spin.setValue(30)
        self.probe_spin.setSuffix(" s")
        self.probe_spin.setToolTip(
            "Time limit for LISTING accoreconsole's plot devices, as\n"
            "distinct from plotting one.\n"
            "\n"
            "Separate from 'Timeout per drawing' because a listing that\n"
            "hangs used to burn the whole per-drawing budget before\n"
            "calibration had tried a single device -- 300 s of nothing,\n"
            "then the calibration on top."
        )
        self.probe_spin.valueChanged.connect(self._update_command)
        f.addRow("Plot-device probe limit", self.probe_spin)

        oda_row = QtWidgets.QWidget()
        oda_lay = QtWidgets.QHBoxLayout(oda_row)
        oda_lay.setContentsMargins(0, 0, 0, 0)
        self.oda_edit = QtWidgets.QLineEdit()
        self.oda_edit.setPlaceholderText("blank = auto-detect, or unused")
        self.oda_edit.setToolTip(
            "Path to ODAFileConverter for the oda+ezdxf engine.\n"
            "\n"
            "NOT BUNDLED. ODA File Converter is proprietary, and for ODA\n"
            "non-members it is licensed for NON-COMMERCIAL USE ONLY --\n"
            "confirm your own position before installing it.\n"
            "\n"
            "Leaving this blank is never an error: the engine simply\n"
            "reports the backend as unavailable and carries on."
        )
        self.oda_edit.textChanged.connect(self._update_command)
        oda_browse = QtWidgets.QPushButton("Browse...")
        oda_browse.clicked.connect(self._browse_oda)
        oda_lay.addWidget(self.oda_edit, 1)
        oda_lay.addWidget(oda_browse)
        f.addRow("ODA File Converter", oda_row)

        self.exclude_edit = QtWidgets.QLineEdit()
        self.exclude_edit.setPlaceholderText("Achive; */Backup/*")
        self.exclude_edit.setToolTip(
            "Semicolon-separated globs; matching paths are skipped.\n"
            "\n"
            "Matched against the whole path AND against each folder\n"
            "name, so 'Achive' and '*/Achive/*' both work.\n"
            "\n"
            "Use it for duplicate archive trees. The GBT set carries\n"
            "ROSE_GBT\\Achive\\RoseGBT\\ -- a full copy of the live\n"
            "tree -- so a recursive run converted much of the set twice,\n"
            "which doubled a 3.1-hour run and reported each failure\n"
            "twice as if it were two drawings."
        )
        self.exclude_edit.textChanged.connect(self._update_command)
        f.addRow("Exclude", self.exclude_edit)

        # --acad-window.  A hidden AutoCAD is not an automation state every
        # release accepts: AutoCAD 2025 refused every drawing of a
        # 1876-sheet run with "Invalid execution context" on the first call
        # after the window was hidden.
        self.acadwin_combo = QtWidgets.QComboBox()
        for label, value in (
            ("Hidden, show it only if AutoCAD refuses", "auto"),
            ("Always hidden (accept the failures)", "hidden"),
            ("Visible, minimised", "visible"),
        ):
            self.acadwin_combo.addItem(label, value)
        self.acadwin_combo.setToolTip(
            "How the full-AutoCAD (acad-com) backend handles the window.\n"
            "\n"
            "A hidden AutoCAD refuses automation in some releases with\n"
            "'Invalid execution context' -- AutoCAD's own words for 'not\n"
            "in a state to accept that call'. Retrying cannot fix it, so\n"
            "the default shows the window MINIMISED on the first refusal\n"
            "and retries that drawing, once per run.\n"
            "\n"
            "Minimised, not in your way: hiding it was only ever about\n"
            "not flashing a window once per sheet."
        )
        self.acadwin_combo.currentIndexChanged.connect(self._update_command)
        f.addRow("AutoCAD window", self.acadwin_combo)

        # --no-accore-calibrate (inverted: the checkbox is the ON state).
        self.calib_cb = QtWidgets.QCheckBox(
            "Measure the plot device on the first drawing")
        self.calib_cb.setChecked(True)
        self.calib_cb.setToolTip(
            "accoreconsole's -PLOT is answered BLIND -- one scripted line\n"
            "per prompt, with nothing reading the replies. A plot device\n"
            "it cannot resolve makes the prompt REPEAT, so every later\n"
            "answer is off by one and AutoCAD exits 0 having plotted\n"
            "nothing. That failed 850 drawings in one run.\n"
            "\n"
            "With this on, the device answer is tried against the first\n"
            "drawing until a PDF actually appears, and the winner is used\n"
            "for the rest of the run. The successful attempt IS that\n"
            "drawing's conversion, so it costs nothing.\n"
            "\n"
            "Clear it only if you have named a .pc3 above."
        )
        self.calib_cb.toggled.connect(self._update_command)
        f.addRow("", self.calib_cb)

        # --accore-mode.  The fixed answer list was wrong by construction:
        # -PLOT asks "Enter paper units" for some devices and not others,
        # and one missing prompt shifts every later answer by one.
        self.accoremode_combo = QtWidgets.QComboBox()
        for label, value in (
            ("Program inside AutoCAD (recommended)", "lisp"),
            ("Answer the prompts AutoCAD asks", "prompt"),
            ("Fixed script (.scr) -- for comparison only", "script"),
        ):
            self.accoremode_combo.addItem(label, value)
        self.accoremode_combo.setToolTip(
            "How AutoCAD's core console is told to plot (--accore-mode).\n"
            "\n"
            "The program recognises the sheet from the border, plots it in\n"
            "one call and reports back. The other two answer AutoCAD's\n"
            "questions from outside, which fails when AutoCAD asks a\n"
            "different set of questions; they are kept for comparison."
        )
        self.accoremode_combo.currentIndexChanged.connect(
            self._update_command)
        f.addRow("How AutoCAD plots", self.accoremode_combo)

        self.attach_cb = QtWidgets.QCheckBox(
            "Use an already-running AutoCAD (not recommended)")
        self.attach_cb.setChecked(False)
        self.attach_cb.setToolTip(
            "Off by default since engine 0.5.0.\n"
            "\n"
            "Attaching used to be automatic, and on a 1762-drawing run\n"
            "it grabbed the session the operator was WORKING IN, plotted\n"
            "through that window, and then died with\n"
            "'FATAL ERROR: Unhandled Access Violation Reading 0x05aa'.\n"
            "\n"
            "A batch belongs in its own private instance."
        )
        self.attach_cb.toggled.connect(self._update_command)
        f.addRow("", self.attach_cb)

        self.acadrecycle_spin = QtWidgets.QSpinBox()
        self.acadrecycle_spin.setRange(0, 1000)
        self.acadrecycle_spin.setValue(50)
        self.acadrecycle_spin.setSpecialValueText("never")
        self.acadrecycle_spin.setToolTip(
            "Quit and restart AutoCAD every N drawings.\n"
            "\n"
            "An automation session accumulates state and eventually\n"
            "faults outright rather than reporting an error, so this\n"
            "makes that cost one restart instead of the run.\n"
            "\n"
            "Not every drawing: that would spend 30-60 s of AutoCAD\n"
            "start-up per sheet."
        )
        self.acadrecycle_spin.valueChanged.connect(self._update_command)
        f.addRow("Restart AutoCAD every", self.acadrecycle_spin)
        lay.addWidget(gb)

        gb2 = QtWidgets.QGroupBox("Engines detected on this machine")
        v2 = QtWidgets.QVBoxLayout(gb2)
        self.backend_view = QtWidgets.QPlainTextEdit()
        self.backend_view.setReadOnly(True)
        self.backend_view.setFont(QtGui.QFont("Monospace", 8))
        self.backend_view.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        v2.addWidget(self.backend_view)
        b = QtWidgets.QPushButton("Re-probe")
        b.clicked.connect(self.refresh_backends)
        v2.addWidget(b, 0, Qt.AlignLeft)
        lay.addWidget(gb2, 1)

        acad_note = QtWidgets.QLabel(
            "<b>Two ways to use AutoCAD.</b> <tt>accoreconsole</tt> is "
            "AutoCAD's headless core console - no window, and it "
            "parallelises. <tt>acad-com</tt> drives the <i>full</i> AutoCAD "
            "application over COM, so you get real plot styles, page "
            "setups, xrefs and SHX fonts; it is serial, and it needs "
            "<tt>pip install pywin32</tt>. It starts AutoCAD hidden, but a "
            "hidden AutoCAD refuses automation in some releases with "
            "<i>Invalid execution context</i> - so <b>AutoCAD window</b> "
            "above decides what happens then: by default the window is "
            "shown <i>minimised</i> and the drawing retried, once per run. "
            "If AutoCAD is already running it attaches to that instance and "
            "leaves your window alone rather than hiding a session you are "
            "working in. "
            "(<tt>acad.exe /b</tt> is not used: it has no headless mode.)"
        )
        acad_note.setWordWrap(True)
        acad_note.setStyleSheet("QLabel { padding: 6px; }")
        lay.addWidget(acad_note)

        note = QtWidgets.QLabel(
            "<b>DWG TrueView is deliberately excluded.</b> It was tried and it "
            "crashed - <tt>Unhandled Exception c0000027</tt> (STATUS_UNWIND) - "
            "and separately raised a modal <i>configuration file may be "
            "locked</i> dialog, which in an unattended batch is a hang. "
            "TrueView is a viewer with no plotting engine; Autodesk does not "
            "support driving it this way. Use AutoCAD, or the bundled "
            "LibreDWG, which needs no Autodesk software at all."
        )
        note.setWordWrap(True)
        note.setStyleSheet("QLabel { padding: 6px; }")
        lay.addWidget(note)
        return w

    # -- Tab 3: Page setup ---------------------------------------------
    def _tab_page(self) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        f = QtWidgets.QFormLayout(w)

        self.layouts_combo = QtWidgets.QComboBox()
        self.layouts_combo.addItem(
            "Automatic - paper space where it has content, else model", "auto")
        self.layouts_combo.addItem("Model space only", "model")
        self.layouts_combo.addItem("Paper space layouts", "paper")
        self.layouts_combo.addItem("Both", "all")
        self.layouts_combo.setToolTip(
            "Automatic decides per drawing and is the safe choice for an\n"
            "uncatalogued archive.\n\n"
            "Choosing 'Paper space layouts' on a drawing whose content is in\n"
            "model space finds AutoCAD's empty default Layout1 and renders\n"
            "nothing - a whole run of failures from one wrong setting.\n"
            "Choosing 'Model space only' on a drawing with a real title-block\n"
            "layout throws that sheet away."
        )
        self.layouts_combo.currentIndexChanged.connect(self._update_command)
        f.addRow("Layouts", self.layouts_combo)

        self.layout_name_edit = QtWidgets.QLineEdit()
        self.layout_name_edit.setPlaceholderText(
            "optional: one named layout, overrides the choice above")
        self.layout_name_edit.textChanged.connect(self._update_command)
        f.addRow("Named layout", self.layout_name_edit)

        self.paper_combo = QtWidgets.QComboBox()
        self.paper_combo.addItem(
            "AUTO - recognise the sheet from the drawing", "AUTO")
        self.paper_combo.addItem("FIT - size the page to the drawing", "FIT")
        for key, (short, long) in sorted(
                (kv for kv in engine.PAPER_SIZES_MM.items()
                 if kv[0] not in ("FIT", "AUTO")),
                key=lambda kv: (kv[0].split("_")[0] not in ("ANSI",),
                                kv[0].split("_")[0], kv[1])):
            label = "%s  -  %g x %g in  (%g x %g mm)" % (
                key.replace("_", " "), round(short / 25.4, 2),
                round(long / 25.4, 2), short, long)
            self.paper_combo.addItem(label, key)
        self.paper_combo.setToolTip(
            "AUTO recognises the standard sheet from the drawing's border\n"
            "and gives the page exactly that size, at the true scale. A\n"
            "drawing without a recognisable border is fitted instead.\n\n"
            "Any other entry forces that sheet for every drawing."
        )
        self.paper_combo.currentIndexChanged.connect(self._update_command)
        f.addRow("Paper", self.paper_combo)

        self.units_combo = QtWidgets.QComboBox()
        for label, val in (
            ("Automatic - read the drawing's own units", "auto"),
            ("Inches", "inch"), ("Feet", "ft"),
            ("Millimetres", "mm"), ("Centimetres", "cm"), ("Metres", "m"),
        ):
            self.units_combo.addItem(label, val)
        self.units_combo.setToolTip(
            "What one drawing unit means. This sets the PHYSICAL SIZE of a\n"
            "fitted page and matters more than it sounds:\n\n"
            "A DXF stores bare numbers, so a 44 x 34 unit ANSI E sheet\n"
            "becomes a 44 x 34 MILLIMETRE page unless something says those\n"
            "units were inches.\n\n"
            "Automatic reads $INSUNITS, then $MEASUREMENT (0 = English ->\n"
            "inches), then falls back to mm. Older US drawings are often\n"
            "unitless with $MEASUREMENT=0, so Automatic reads them as\n"
            "inches - turning a 54 mm page into the 1118 x 864 mm sheet\n"
            "the drawing actually is."
        )
        self.units_combo.currentIndexChanged.connect(self._update_command)
        f.addRow("Drawing units", self.units_combo)

        self.orient_combo = QtWidgets.QComboBox()
        for label, val in (("Automatic - follow the drawing", "auto"),
                           ("Landscape", "landscape"),
                           ("Portrait", "portrait")):
            self.orient_combo.addItem(label, val)
        self.orient_combo.setToolTip(
            "Applies when a sheet size is forced above (--orientation).")
        self.orient_combo.currentIndexChanged.connect(self._update_command)
        f.addRow("Orientation", self.orient_combo)

        self.resolution_combo = QtWidgets.QComboBox()
        for label, val in (
            ("Vector - sharp at any zoom, images at every pixel", 0),
            ("1200 dpi image", 1200), ("600 dpi image", 600),
            ("400 dpi image", 400), ("300 dpi image", 300),
            ("200 dpi image", 200), ("150 dpi image", 150),
        ):
            self.resolution_combo.addItem(label, val)
        self.resolution_combo.setToolTip(
            "Vector keeps lines as lines (--resolution vector) and is the\n"
            "best quality there is. The other entries turn each page into\n"
            "one image, for viewers that struggle with very dense sheets.\n"
            "An E-size sheet at 1200 dpi is 2.1 thousand megapixels."
        )
        self.resolution_combo.currentIndexChanged.connect(
            self._update_command)
        f.addRow("Resolution", self.resolution_combo)
        f.addRow("Image files", self.imgdpi_spin)
        f.addRow("", self.imglossless_cb)

        self.hidden_cb = QtWidgets.QCheckBox(
            "Remove hidden lines in views that ask for it")
        self.hidden_cb.setChecked(True)
        self.hidden_cb.setToolTip(
            "Views of 3-D models can be marked 'hide lines when plotting'.\n"
            "Clear this to see every line (--show-hidden-lines).")
        self.hidden_cb.stateChanged.connect(self._update_command)
        f.addRow("", self.hidden_cb)

        self.ocr_combo = QtWidgets.QComboBox()
        for label, val in (
            ("Automatic - drawing's own text; read scans and images", "auto"),
            ("Read every page as well", "all"),
            ("No text layer", "off"),
        ):
            self.ocr_combo.addItem(label, val)
        self.ocr_combo.setToolTip(
            "Makes the PDFs searchable (--ocr). The text is invisible and\n"
            "sits on top of the page; the picture is never changed.\n\n"
            "A drawing's own strings are known exactly and need no reading.\n"
            "Scans and images have none, so they are read (OCR)."
        )
        self.ocr_combo.currentIndexChanged.connect(self._update_command)
        f.addRow("Searchable text", self.ocr_combo)

        self.ocrengine_combo = QtWidgets.QComboBox()
        self.ocrengine_combo.addItem("Automatic", "auto")
        self.ocrengine_combo.addItem(
            "RapidOCR - best on drawings, can use a graphics card",
            "rapidocr")
        self.ocrengine_combo.addItem(
            "Tesseract - built in, faster, reads less", "tesseract")
        self.ocrengine_combo.currentIndexChanged.connect(
            self._update_command)
        f.addRow("OCR engine", self.ocrengine_combo)

        self.ocrlang_edit = QtWidgets.QLineEdit("eng")
        self.ocrlang_edit.setToolTip(
            "Tesseract language code, e.g. eng or eng+deu (--ocr-lang).\n"
            "English is included; others need their .traineddata file in\n"
            "vendor/tessdata.")
        self.ocrlang_edit.textChanged.connect(self._update_command)
        f.addRow("OCR language", self.ocrlang_edit)

        self.gpu_cb = QtWidgets.QCheckBox(
            "Let OCR use a graphics card (AMD or nVidia) if it can")
        self.gpu_cb.setChecked(True)
        self.gpu_cb.setToolTip(
            "Needs RapidOCR and the matching package (--gpu):\n"
            "  AMD or nVidia on Windows:  onnxruntime-directml\n"
            "  nVidia:                    onnxruntime-gpu\n"
            "Without one, the processor is used.")
        self.gpu_cb.stateChanged.connect(self._update_command)
        f.addRow("", self.gpu_cb)

        self.maxpage_spin = QtWidgets.QDoubleSpinBox()
        self.maxpage_spin.setRange(0.0, 10000.0)
        self.maxpage_spin.setValue(1189.0)
        self.maxpage_spin.setSuffix(" mm")
        self.maxpage_spin.setToolTip(
            "Cap on an auto-sized page. A CAD drawing is modelled at full "
            "scale, so an uncapped fit page can come out kilometres across.\n"
            "1189 mm is the long edge of A0. 0 disables the cap."
        )
        self.maxpage_spin.valueChanged.connect(self._update_command)
        f.addRow("Max page", self.maxpage_spin)

        self.margin_spin = QtWidgets.QDoubleSpinBox()
        self.margin_spin.setRange(0.0, 100.0)
        self.margin_spin.setValue(5.0)
        self.margin_spin.setSuffix(" mm")
        self.margin_spin.valueChanged.connect(self._update_command)
        f.addRow("Margin", self.margin_spin)

        self.scale_spin = QtWidgets.QDoubleSpinBox()
        self.scale_spin.setRange(0.0, 1000.0)
        self.scale_spin.setDecimals(6)
        self.scale_spin.setSingleStep(0.01)
        self.scale_spin.setValue(0.0)
        self.scale_spin.setSpecialValueText("fit to page")
        self.scale_spin.setToolTip(
            "Plot scale as a ratio: 0.02 is 1:50. Leave at 'fit to page' "
            "unless the PDFs will be measured off."
        )
        self.scale_spin.valueChanged.connect(self._update_command)
        f.addRow("Scale", self.scale_spin)

        self.mono_cb = QtWidgets.QCheckBox(
            "Monochrome (as a plotted drawing usually is)")
        self.mono_cb.setChecked(True)
        self.mono_cb.stateChanged.connect(self._update_command)
        f.addRow("", self.mono_cb)

        self.lw_spin = QtWidgets.QDoubleSpinBox()
        self.lw_spin.setRange(0.1, 10.0)
        self.lw_spin.setSingleStep(0.5)
        self.lw_spin.setValue(1.0)
        self.lw_spin.setToolTip("Try 2.0 if the lines look too thin.")
        self.lw_spin.valueChanged.connect(self._update_command)
        f.addRow("Line weight multiplier", self.lw_spin)

        self.bg_combo = QtWidgets.QComboBox()
        for label, val in (("White", "white"), ("Black", "black"),
                           ("Transparent", "off"), ("Drawing default",
                                                    "default")):
            self.bg_combo.addItem(label, val)
        self.bg_combo.currentIndexChanged.connect(self._update_command)
        f.addRow("Background", self.bg_combo)

        self.trim_cb = QtWidgets.QCheckBox(
            "Ignore stray far-flung entities when fitting the page")
        self.trim_cb.setChecked(True)
        self.trim_cb.setToolTip(
            "One entity with an absurd scale can define the page and shrink "
            "the real drawing to a speck. Measured on a real DWG: a single "
            "INSERT spanning 3,411,857 units against a median of 838.\n"
            "Nothing is deleted - the outlier just no longer sets the page.\n"
            "Recommended for an old archive."
        )
        self.trim_cb.stateChanged.connect(self._update_command)
        f.addRow("", self.trim_cb)

        self.outlier_spin = QtWidgets.QDoubleSpinBox()
        self.outlier_spin.setRange(1.0, 1000.0)
        self.outlier_spin.setValue(20.0)
        self.outlier_spin.setToolTip(
            "An entity is an outlier when its span exceeds this many times "
            "the 95th-percentile span."
        )
        self.outlier_spin.valueChanged.connect(self._update_command)
        f.addRow("Outlier factor", self.outlier_spin)
        return w

    # -- Tab 4: Performance --------------------------------------------
    def _tab_performance(self) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)

        gb = QtWidgets.QGroupBox("Parallelism")
        f = QtWidgets.QFormLayout(gb)
        self.par_combo = QtWidgets.QComboBox()
        self.par_combo.addItem("Automatic (by CPU cores)", "cores")
        self.par_combo.addItem("The number on the first tab", "jobs")
        self.par_combo.addItem("Serial (one at a time)", "serial")
        self.par_combo.currentIndexChanged.connect(self._parallel_changed)
        f.addRow("Mode", self.par_combo)

        self.core_pct_spin = QtWidgets.QSpinBox()
        self.core_pct_spin.setRange(10, 100)
        self.core_pct_spin.setValue(DEFAULT_CORE_PERCENT)
        self.core_pct_spin.setSuffix(" % of cores")
        self.core_pct_spin.valueChanged.connect(self._parallel_changed)
        f.addRow("Core usage", self.core_pct_spin)

        self.acadworkers_spin = QtWidgets.QSpinBox()
        self.acadworkers_spin.setRange(1, WORKER_CAP)
        self.acadworkers_spin.setValue(2)
        self.acadworkers_spin.setToolTip(
            "How many AutoCAD core consoles may run at once\n"
            "(--autocad-workers). Each one takes memory and, depending on\n"
            "your licence, a seat.")
        self.acadworkers_spin.valueChanged.connect(self._update_command)
        f.addRow("AutoCAD consoles at once", self.acadworkers_spin)

        self.secondtry_cb = QtWidgets.QCheckBox(
            "Try files that were set aside again at the end")
        self.secondtry_cb.setChecked(True)
        self.secondtry_cb.setToolTip(
            "Files you skipped or that ran past the time limit get one more\n"
            "try after all others, with four times the limit\n"
            "(--no-second-try switches this off).")
        self.secondtry_cb.stateChanged.connect(self._update_command)
        f.addRow("", self.secondtry_cb)

        self.workers_label = QtWidgets.QLabel()
        wf = self.workers_label.font()
        wf.setBold(True)
        self.workers_label.setFont(wf)
        f.addRow("Workers to use", self.workers_label)
        lay.addWidget(gb)

        gb2 = QtWidgets.QGroupBox("Memory")
        f2 = QtWidgets.QFormLayout(gb2)
        self.recycle_spin = QtWidgets.QSpinBox()
        self.recycle_spin.setRange(0, 10000)
        self.recycle_spin.setValue(0)
        self.recycle_spin.setSpecialValueText("never (recommended)")
        self.recycle_spin.setToolTip(
            "Replace each worker process after this many files\n"
            "(--recycle-after). Rarely needed: a worker holding more than\n"
            "1.5 GB is replaced by itself after its file."
        )
        self.recycle_spin.valueChanged.connect(self._update_command)
        f2.addRow("Recycle worker after", self.recycle_spin)

        self.verboselibs_cb = QtWidgets.QCheckBox(
            "Show library detail in the log")
        self.verboselibs_cb.setToolTip(
            "Let ezdxf and the other libraries log at full detail\n"
            "(--verbose-libs). OFF by default: ezdxf's recover pass emits\n"
            "one line per repaired structure irregularity, dozens per\n"
            "drawing, which buries the engine's own progress."
        )
        self.verboselibs_cb.stateChanged.connect(self._update_command)
        f2.addRow("", self.verboselibs_cb)

        self.logfile_edit = QtWidgets.QLineEdit()
        self.logfile_edit.setPlaceholderText("blank = log pane only")
        self.logfile_edit.setToolTip(
            "Also write the full DEBUG log to this file (--log-file).\n"
            "\n"
            "The file gets everything with no de-duplication, so it is the\n"
            "place to look when the pane has collapsed repeats."
        )
        self.logfile_edit.textChanged.connect(self._update_command)
        f2.addRow("Log file", self.logfile_edit)

        self.mem_cb = QtWidgets.QCheckBox(
            "Log resident memory every ten drawings")
        self.mem_cb.stateChanged.connect(self._update_command)
        f2.addRow("", self.mem_cb)
        lay.addWidget(gb2)

        note = QtWidgets.QLabel(PARALLEL_MODE_NOTE)
        note.setWordWrap(True)
        note.setStyleSheet("QLabel { padding: 8px; }")
        lay.addWidget(note)
        lay.addStretch(1)
        self._parallel_changed()
        return w

    # -- Tab 5: Finish -------------------------------------------------
    def _tab_finish(self) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)

        gb = QtWidgets.QGroupBox("After the conversion")
        f = QtWidgets.QFormLayout(gb)

        self.manifest_cb = QtWidgets.QCheckBox(
            "Write manifest.csv and manifest.json")
        self.manifest_cb.setChecked(True)
        self.manifest_cb.setToolTip(
            "A complete census of the input set: what converted, what did "
            "not and why, which engine produced each PDF, and the settings "
            "used. On a set of any size this is the only way to check that "
            "'the batch finished' means what it says."
        )
        self.manifest_cb.stateChanged.connect(self._update_command)
        f.addRow("", self.manifest_cb)

        self.merge_cb = QtWidgets.QCheckBox(
            "Also merge every PDF into one document")
        self.merge_cb.setToolTip(
            "Concatenate every converted sheet into a single PDF, in the "
            "order they were discovered. The merged document gets a bookmark "
            "outline so that a few hundred sheets stay navigable -- choose "
            "its shape below."
        )
        self.merge_cb.stateChanged.connect(self._merge_changed)
        f.addRow("", self.merge_cb)

        self.bookmark_combo = QtWidgets.QComboBox()
        # (label, engine value).  'tree' first: it is the engine default, and
        # the one that makes a merged archive navigate the way the folders do.
        for label, value in (
            ("Folder tree - nest each drawing under its source folders",
             "tree"),
            ("Flat list - one entry per drawing, full relative path", "flat"),
            ("No bookmarks", "none"),
        ):
            self.bookmark_combo.addItem(label, value)
        self.bookmark_combo.setToolTip(
            "How the merged PDF's bookmark outline is built.\n\n"
            "Folder tree: the outline mirrors the source folder structure, so "
            "the merged document navigates the same way the archive does. "
            "Best for a deep tree.\n\n"
            "Flat list: one entry per drawing, titled with its whole relative "
            "path. Better for a shallow tree, or when you would rather search "
            "bookmark titles than expand folders.\n\n"
            "A drawing that produced several layout PDFs gets one child entry "
            "per layout in either mode."
        )
        self.bookmark_combo.currentIndexChanged.connect(self._update_command)
        self.bookmark_combo.setEnabled(False)   # follows the merge checkbox
        f.addRow("Merge bookmarks", self.bookmark_combo)

        self.archive_cb = QtWidgets.QCheckBox(
            "Package the output folder into one archive")
        self.archive_cb.setChecked(True)
        self.archive_cb.stateChanged.connect(self._archive_changed)
        f.addRow("", self.archive_cb)

        self.archive_fmt = QtWidgets.QComboBox()
        self.archive_fmt.addItem("7z (7-Zip, smaller)", "7z")
        self.archive_fmt.addItem("zip (no extra software needed)", "zip")
        self.archive_fmt.setToolTip(
            "7z needs 7-Zip on the machine. If it is not found the run "
            "falls back to ZIP and says so rather than failing at the end "
            "of a long batch."
        )
        self.archive_fmt.currentIndexChanged.connect(self._archive_changed)
        f.addRow("Archive format", self.archive_fmt)

        self.archive_edit = QtWidgets.QLineEdit()
        self.archive_edit.setToolTip(
            "Archive path. The default name carries the engine and GUI "
            "revisions and a timestamp, so two runs never overwrite one "
            "another and any archive can be traced to the code that made it."
        )
        f.addRow("Archive file", self._with_browse(
            self.archive_edit, self._pick_archive))
        lay.addWidget(gb)

        lay.addStretch(1)
        self._archive_changed()
        return w

    # -- results + log --------------------------------------------------
    def _results_panel(self) -> QtWidgets.QWidget:
        tabs = self.lower_tabs = QtWidgets.QTabWidget()

        self.active = ActivePane()
        self.active.skip.connect(self._skip_file)
        tabs.addTab(self.active, "Converting now")
        self.aside = AsidePane()
        self.aside.retry.connect(self._retry_files)
        self.aside.forget.connect(self._forget_files)

        self.table = QtWidgets.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Drawing", "Status", "Entities", "Engine", "Detail"])
        head = self.table.horizontalHeader()
        for col in range(4):
            head.setSectionResizeMode(
                col, QtWidgets.QHeaderView.ResizeToContents)
        head.setSectionResizeMode(4, QtWidgets.QHeaderView.Stretch)
        self.table.setEditTriggers(
            QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectRows)
        tabs.addTab(self.table, "Results")
        tabs.addTab(self.aside, "Set aside")

        log_page = QtWidgets.QWidget()
        lv = QtWidgets.QVBoxLayout(log_page)
        lv.setContentsMargins(0, 0, 0, 0)
        self.log_view = QtWidgets.QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QtGui.QFont("Monospace", 8))
        self.log_view.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        self.log_view.setMaximumBlockCount(200000)
        lv.addWidget(self.log_view, 1)
        hb = QtWidgets.QHBoxLayout()
        b_open = QtWidgets.QPushButton("Open log in window")
        b_open.clicked.connect(self.open_log_window)
        b_clear = QtWidgets.QPushButton("Clear")
        b_clear.clicked.connect(self.log_view.clear)
        b_save = QtWidgets.QPushButton("Save log...")
        b_save.clicked.connect(self._save_log)
        for b in (b_open, b_clear, b_save):
            hb.addWidget(b)
        hb.addStretch(1)
        lv.addLayout(hb)
        tabs.addTab(log_page, "Detailed log")
        return tabs

    def _command_panel(self) -> QtWidgets.QWidget:
        gb = QtWidgets.QGroupBox("Equivalent command line")
        v = QtWidgets.QVBoxLayout(gb)
        self.command_view = QtWidgets.QPlainTextEdit()
        self.command_view.setReadOnly(True)
        self.command_view.setMaximumHeight(76)
        self.command_view.setFont(QtGui.QFont("Monospace", 8))
        self.command_view.setToolTip(
            "Exactly these settings, as a command. Copy it into a terminal "
            "for scripted or scheduled runs."
        )
        v.addWidget(self.command_view)
        b = QtWidgets.QPushButton("Copy command")
        b.clicked.connect(
            lambda: QtWidgets.QApplication.clipboard().setText(
                self.command_view.toPlainText()))
        v.addWidget(b, 0, Qt.AlignLeft)
        return gb

    def _action_bar(self) -> QtWidgets.QHBoxLayout:
        bar = QtWidgets.QHBoxLayout()
        self.progress = QtWidgets.QProgressBar()
        self.progress.setTextVisible(True)
        bar.addWidget(self.progress, 1)

        self.dry_btn = QtWidgets.QPushButton("Dry run")
        self.dry_btn.setToolTip("List what would be produced. Converts nothing.")
        self.dry_btn.clicked.connect(self.dry_run)
        bar.addWidget(self.dry_btn)

        self.run_btn = QtWidgets.QPushButton("Convert")
        self.run_btn.setDefault(True)
        self.run_btn.clicked.connect(self.start_run)
        bar.addWidget(self.run_btn)

        self.cancel_btn = QtWidgets.QPushButton("Cancel")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._on_cancel_clicked)
        bar.addWidget(self.cancel_btn)
        return bar

    @staticmethod
    def _with_browse(edit: QtWidgets.QLineEdit, slot) -> QtWidgets.QWidget:
        """A line edit with a Browse button glued to its right."""
        wrap = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(wrap)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(edit, 1)
        b = QtWidgets.QPushButton("Browse...")
        b.clicked.connect(slot)
        row.addWidget(b)
        return wrap

    # ------------------------------------------------------------------
    # %%% Behaviour
    # ------------------------------------------------------------------
    def set_theme(self, dark: bool) -> None:
        """Apply the light or dark palette to the whole application."""
        self._dark = dark
        apply_theme(QtWidgets.QApplication.instance(), dark)

    def _attach_logging(self) -> None:
        """Connect the log handler to the panel and replay the backlog.

        Called after the widgets exist but before the first backend probe,
        so the font-cache chatter that probe provokes lands in the panel
        rather than on a console nobody is looking at.
        """
        if self._log_handler is None:
            return
        self._log_handler.bridge.line.connect(self._log)
        for line in self._log_handler.go_live():
            self._log(line)

    def open_log_window(self) -> None:
        """Pop the log out into its own resizable top-level window."""
        if self._log_window is None:
            self._log_window = LogWindow(self.log_view, self)
        self._log_window.show()
        self._log_window.raise_()
        self._log_window.activateWindow()

    def _save_log(self) -> None:
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save log", "dwg2pdf_log.txt", "Text files (*.txt)")
        if fn:
            Path(fn).write_text(self.log_view.toPlainText(), encoding="utf-8")

    def _open_manual(self) -> None:
        """Open the manual that comes with the program."""
        found = sorted((Path(__file__).resolve().parent
                        / "Documentation").glob("*.pdf"))
        if not found:
            QtWidgets.QMessageBox.information(
                self, "User manual",
                "The folder 'Documentation' beside the program has no PDF.")
            return
        QtGui.QDesktopServices.openUrl(
            QtCore.QUrl.fromLocalFile(str(found[-1])))

    def _about(self) -> None:
        QtWidgets.QMessageBox.about(
            self, "About dwg2pdf",
            "<b>dwg2pdf</b><br>Engine revision %s, GUI revision %s<br><br>"
            "Batch conversion of 2D AutoCAD drawings, and optionally image "
            "files, to PDF.<br><br>"
            "Works with or without AutoCAD. Windows LibreDWG binaries are "
            "bundled, so a machine with no Autodesk software can still "
            "convert DWG; where AutoCAD is present it is used as a "
            "per-drawing fallback, or exclusively if you ask.<br><br>"
            "<b>Author:</b> %s<br>"
            "<b>Email:</b> <a href=\"mailto:%s\">%s</a><br>"
            "<b>Work phone:</b> %s<br><br>"
            "<small>MIT-licensed tooling around GPL-3 LibreDWG "
            "(see vendor/libredwg-win64/COPYING-LibreDWG-GPL3.txt).</small>"
            % (engine.__revision__, __revision__,
               __author__, __email__, __email__, __phone__)
        )

    # -- memory between sessions ----------------------------------------
    @staticmethod
    def _store() -> QtCore.QSettings:
        """Where the window keeps what it remembers.

        An INI file in the user's own settings folder.  DWG2PDF_SETTINGS
        points it elsewhere, which is what the tests use.
        """
        path = os.environ.get("DWG2PDF_SETTINGS")
        if path:
            return QtCore.QSettings(path, QtCore.QSettings.IniFormat)
        return QtCore.QSettings(
            QtCore.QSettings.IniFormat, QtCore.QSettings.UserScope,
            "AdaptiveElectrodynamics", "dwg2pdf")

    #: Widgets that are not remembered: they belong to one run.
    _FORGET = ("filter_edit", "pattern_edit", "limit_spin", "archive_edit",
               "layout_name_edit", "out_edit")

    def _remembered(self):
        """``(name, widget)`` for every setting that is remembered."""
        for name, widget in sorted(vars(self).items()):
            if name in self._FORGET or name.startswith("_"):
                continue
            if isinstance(widget, (QtWidgets.QCheckBox, QtWidgets.QComboBox,
                                   QtWidgets.QSpinBox, QtWidgets.QLineEdit,
                                   QtWidgets.QDoubleSpinBox,
                                   QtWidgets.QRadioButton)):
                yield name, widget

    def save_memory(self) -> None:
        """Remember folders, options and the window for next time."""
        store = self._store()
        store.setValue("folders/inputs", [
            self.in_list.item(i).text() for i in range(self.in_list.count())])
        store.setValue("folders/output", self.out_edit.text())
        store.setValue("window/geometry", self.saveGeometry())
        store.setValue("window/dark", self._dark)
        for name, w in self._remembered():
            if isinstance(w, QtWidgets.QComboBox):
                value = w.currentText()
            elif isinstance(w, QtWidgets.QLineEdit):
                value = w.text()
            elif isinstance(w, QtWidgets.QAbstractButton):
                value = w.isChecked()
            else:
                value = w.value()
            store.setValue("options/" + name, value)
        store.sync()

    def load_memory(self) -> None:
        """Put back what :meth:`save_memory` stored.

        Anything missing or out of range keeps its default: an older or
        damaged file must never stop the window from opening.
        """
        store = self._store()
        for name, w in self._remembered():
            value = store.value("options/" + name)
            if value is None:
                continue
            try:
                if isinstance(w, QtWidgets.QComboBox):
                    index = w.findText(str(value))
                    if index >= 0:
                        w.setCurrentIndex(index)
                elif isinstance(w, QtWidgets.QLineEdit):
                    w.setText(str(value))
                elif isinstance(w, QtWidgets.QAbstractButton):
                    on = str(value).lower() in ("true", "1")
                    if on or not isinstance(w, QtWidgets.QRadioButton):
                        w.setChecked(on)
                else:
                    w.setValue(type(w.value())(float(value)))
            except (TypeError, ValueError):
                continue
        inputs = store.value("folders/inputs") or []
        for path in ([inputs] if isinstance(inputs, str) else inputs):
            if path and os.path.exists(path):
                self._append_input(path)
        self.out_edit.setText(str(store.value("folders/output") or ""))
        geometry = store.value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        if str(store.value("window/dark")).lower() in ("true", "1"):
            for act in self._theme_group.actions():
                if "Dark" in act.text():
                    act.setChecked(True)
            self.set_theme(True)

    def _last_folder(self, which: str) -> str:
        """The folder a file dialog should open in."""
        path = str(self._store().value("folders/last_" + which) or "")
        return path if path and os.path.isdir(path) else ""

    def _note_folder(self, which: str, path: str) -> None:
        """Remember where a file dialog ended."""
        folder = path if os.path.isdir(path) else os.path.dirname(path)
        self._store().setValue("folders/last_" + which, folder)

    def new_set(self) -> None:
        """Clear the finished set and get ready for the next one.

        Files, filters, results and progress go.  The options stay, and the
        dialogs open where they were last used, so the next folder is a few
        clicks away and nothing of the previous run leaks into it.
        """
        self.in_list.clear()
        self.out_edit.clear()
        self.archive_edit.clear()
        for edit in (self.filter_edit, self.pattern_edit,
                     self.layout_name_edit):
            edit.clear()
        self.limit_spin.setValue(0)
        self.preset_combo.setCurrentIndex(0)
        self.table.setRowCount(0)
        self.active.clear()
        self.aside.clear()
        self._count_aside()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.scan_inputs()
        self._archive_changed()
        self.statusBar().showMessage(
            "Ready for the next set of drawings")
        self.tabs.setCurrentIndex(0)

    # -- inputs ---------------------------------------------------------
    def _add_folder(self) -> None:
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Add a drawings folder", self._last_folder("source"))
        if path:
            self._note_folder("source", path)
            self._append_input(path)
            if not self.out_edit.text().strip():
                self.out_edit.setText(str(Path(path) / "PDF"))

    def _add_files(self) -> None:
        images = " ".join("*" + x for x in sorted(engine.IMAGE_SUFFIXES))
        files, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, "Add drawings", self._last_folder("source"),
            "Drawings and images (*.dwg *.dxf %s);;Drawings (*.dwg *.dxf);;"
            "Images (%s);;All files (*)" % (images, images))
        for f in files:
            self._append_input(f)
        if files:
            self._note_folder("source", files[0])
            if not self.out_edit.text().strip():
                self.out_edit.setText(str(Path(files[0]).parent / "PDF"))

    def _add_list(self) -> None:
        """Add the drawings named in a text file (--from-list)."""
        name, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "List of drawings", self._last_folder("target"),
            "Lists (*.txt);;All files (*)")
        if name:
            self._note_folder("target", name)
            for path in runner.read_list(Path(name)):
                self._append_input(str(path))

    def _append_input(self, path: str) -> None:
        existing = {self.in_list.item(i).text()
                    for i in range(self.in_list.count())}
        if path not in existing:
            self.in_list.addItem(path)
        self._rescan()

    def _remove_selected(self) -> None:
        for item in self.in_list.selectedItems():
            self.in_list.takeItem(self.in_list.row(item))
        self._rescan()

    def _clear_inputs(self) -> None:
        self.in_list.clear()
        self._rescan()

    def _input_paths(self) -> List[Path]:
        return [Path(self.in_list.item(i).text()).expanduser()
                for i in range(self.in_list.count())]

    def _pick_output(self) -> None:
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Output folder",
            self.out_edit.text().strip() or self._last_folder("target"))
        if path:
            self._note_folder("target", path)
            self.out_edit.setText(path)

    def _pick_accore(self) -> None:
        fn, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Locate accoreconsole.exe", "",
            "accoreconsole (accoreconsole.exe);;All files (*)")
        if fn:
            self.acc_edit.setText(fn)
            self.refresh_backends()

    def _pick_accscript(self) -> None:
        fn, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "AutoCAD script template", "",
            "AutoCAD scripts (*.scr);;All files (*)")
        if fn:
            self.accscript_edit.setText(fn)

    def _pick_archive(self) -> None:
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Archive file", self.archive_edit.text(),
            "Archives (*.7z *.zip);;All files (*)")
        if fn:
            self.archive_edit.setText(fn)

    # -- probing / scanning ---------------------------------------------
    def refresh_backends(self) -> None:
        """Probe the machine and repopulate the engine list."""
        override = self.acc_edit.text().strip() if hasattr(self, "acc_edit") else ""
        # On the class, because that is what reaches the worker processes.
        engine.AcCoreConsoleBackend.exe_override = override or None

        self.backend_combo.blockSignals(True)
        self.backend_combo.clear()
        self.backend_combo.addItem("Automatic (use the strategy above)", None)

        lines: List[str] = []
        n_ok = 0
        for cls in sorted(engine.BACKEND_CLASSES, key=lambda c: c.rank):
            ok = cls.available()
            usable = ok and not cls.unreliable
            mark = "available" if usable else ("DISABLED " if cls.unreliable
                                              else "   --    ")
            lines.append("%s  %d. %-16s %s" % (mark, cls.rank, cls.name,
                                               cls.describe()))
            if usable:
                n_ok += 1
                self.backend_combo.addItem(cls.name, cls.name)
        self.backend_view.setPlainText("\n".join(lines))
        self.backend_combo.blockSignals(False)

        if n_ok == 0:
            self.statusBar().showMessage(
                "No usable conversion engine found - see the Engine tab")
            self._log(engine._no_backend_message(need_dwg=True))
        else:
            self.statusBar().showMessage("%d conversion engine(s) available"
                                         % n_ok)
        self._update_command()

    def _rescan(self) -> None:
        """Rescan the inputs, debounced so typing does not walk the tree."""
        if not hasattr(self, "_scan_timer"):
            self._scan_timer = QtCore.QTimer(self)
            self._scan_timer.setSingleShot(True)
            self._scan_timer.setInterval(350)
            self._scan_timer.timeout.connect(self.scan_inputs)
        self._scan_timer.start()

    def scan_inputs(self) -> None:
        """Discover matching drawings and report the count."""
        roots = self._input_paths()
        self._sources = []
        if not roots:
            self.found_label.setText("Nothing selected")
            self._refresh_preview()
            return
        try:
            self._sources = engine.discover_inputs(
                roots,
                recursive=self.recursive_cb.isChecked(),
                include_dxf=self.dxf_cb.isChecked(),
                pattern=self.pattern_edit.text().strip() or None,
                regex=self._active_regex(),
                include_images=self.images_cb.isChecked(),
                exclude=self._excludes() or None,
            )
        except Exception as exc:  # noqa: BLE001
            self.found_label.setText("scan failed: %s" % exc)
            return
        limit = self.limit_spin.value()
        if limit:
            self._sources = self._sources[:limit]
        n_dwg = sum(1 for p in self._sources if p.suffix.lower() == ".dwg")
        n_img = sum(1 for p in self._sources
                    if p.suffix.lower() in engine.IMAGE_SUFFIXES)
        n_dxf = len(self._sources) - n_dwg - n_img
        # Count images separately rather than folding them into the DXF
        # total: "12 files - 5 DWG, 7 DXF" when seven of them are JPEGs
        # would be a quietly wrong label.
        summary = "%d file(s) - %d DWG, %d DXF" % (
            len(self._sources), n_dwg, n_dxf)
        if n_img:
            summary += ", %d image(s)" % n_img
        self.found_label.setText(summary)
        self._refresh_preview()

    def _active_regex(self) -> Optional[str]:
        """The filter in force: an explicit regex beats the preset."""
        text = self.filter_edit.text().strip()
        return text if text else self.preset_combo.currentData()

    def _in_root(self) -> Path:
        """Common root the mirrored output tree is relative to."""
        roots = self._input_paths()
        if len(roots) == 1 and roots[0].is_dir():
            return roots[0].resolve()
        if self._sources:
            return Path(os.path.commonpath(
                [str(p.parent) for p in self._sources]))
        return Path.cwd()

    def _refresh_preview(self) -> None:
        """Show where the first few PDFs will actually land."""
        if not hasattr(self, "preview_view"):
            return
        out_text = self.out_edit.text().strip()
        if not self._sources or not out_text:
            self.preview_view.setPlainText(
                "Select drawings and an output folder to see the plan.")
            self._update_command()
            return
        out_root = Path(out_text).expanduser()
        in_root = self._in_root()
        flat = self.rb_flat.isChecked()
        lines = []
        for src in self._sources[:6]:
            d = engine.plan_output(src, in_root, out_root, flat)
            lines.append("%s\n    -> %s" % (src.name, d / (src.stem + ".pdf")))
        if len(self._sources) > 6:
            lines.append("... and %d more" % (len(self._sources) - 6))
        self.preview_view.setPlainText("\n".join(lines))
        self._update_command()

    def _parallel_changed(self) -> None:
        """Enable the relevant control and show the resolved worker count."""
        mode = self.par_combo.currentData()
        self.core_pct_spin.setEnabled(mode == "cores")
        n = resolve_worker_count(mode, self.core_pct_spin.value(),
                                 self.jobs_spin.value())
        note = ""
        try:
            chain = engine.select_backend_chain(
                self.backend_combo.currentData(), True,
                strategy=self.strategy_combo.currentData())
            prefix, needs_serial = engine.split_chain_for_parallel(chain)
            if not prefix:
                note = "  - forced serial: %s cannot run concurrently" % chain[0].name
            elif needs_serial:
                note = ("  - pass 1 parallel, failures retried serially "
                        "(%s is serial-only)"
                        % ", ".join(c.name for c in chain
                                    if not c.parallel_safe))
        except Exception:  # noqa: BLE001 - probing must never break the tab
            pass
        self.workers_label.setText(
            "%d  (this machine reports %d logical cores; cap %d)%s"
            % (n, os.cpu_count() or 1, WORKER_CAP, note)
        )
        self._update_command()

    def _merge_changed(self) -> None:
        """Enable the bookmark-style control only while merging is on.

        A bookmark style with nothing to bookmark is a control that does
        nothing, which is worse than an absent one -- it invites the reader to
        believe it had an effect.
        """
        self.bookmark_combo.setEnabled(self.merge_cb.isChecked())
        self._update_command()

    def _archive_changed(self) -> None:
        """Enable the archive controls and refresh the default name."""
        on = self.archive_cb.isChecked()
        self.archive_fmt.setEnabled(on)
        self.archive_edit.setEnabled(on)
        if on and not self.archive_edit.text().strip():
            self.archive_edit.setText(str(self._default_archive_path()))
        self._update_command()

    def _default_archive_path(self) -> Path:
        """Revision- and timestamp-stamped archive name.

        Both revisions and a timestamp are in the name so that two runs never
        overwrite one another and any archive can be traced back to the exact
        code that produced it.
        """
        ext = self.archive_fmt.currentData() if hasattr(self, "archive_fmt") else "7z"
        stamp = time.strftime("%Y%m%d-%H%M%S")
        name = "dwg2pdf_out_v%s_gui%s_%s.%s" % (
            engine.__revision__, __revision__, stamp, ext)
        out_text = self.out_edit.text().strip() if hasattr(self, "out_edit") else ""
        parent = Path(out_text).expanduser().parent if out_text else Path.cwd()
        return parent / name

    # -- settings -> engine objects -------------------------------------
    def _spec(self) -> "engine.PageSpec":
        """Build a :class:`~dwg2pdf.PageSpec` from the widgets."""
        named = self.layout_name_edit.text().strip()
        return engine.PageSpec(
            paper=self.paper_combo.currentData(),
            units=self.units_combo.currentData(),
            orientation=self.orient_combo.currentData(),
            raster_dpi=int(self.resolution_combo.currentData()),
            hidden_lines=self.hidden_cb.isChecked(),
            ocr=self.ocr_combo.currentData(),
            ocr_engine=self.ocrengine_combo.currentData(),
            ocr_lang=self.ocrlang_edit.text().strip() or "eng",
            gpu="auto" if self.gpu_cb.isChecked() else "off",
            max_page_mm=self.maxpage_spin.value(),
            trim_outliers=self.trim_cb.isChecked(),
            outlier_factor=self.outlier_spin.value(),
            margin_mm=self.margin_spin.value(),
            scale=self.scale_spin.value(),
            layouts=named if named else self.layouts_combo.currentData(),
            monochrome=self.mono_cb.isChecked(),
            lineweight_scale=self.lw_spin.value(),
            background=self.bg_combo.currentData(),
        )

    def _excludes(self) -> list:
        """The --exclude globs, split from the Exclude field.

        Semicolons rather than spaces: a real exclusion is a path, and
        Windows paths are full of spaces ("*/GBT Panel Assembly/*").
        """
        raw = self.exclude_edit.text()
        return [part.strip() for part in raw.split(";") if part.strip()]

    def _check_pc3(self) -> None:
        """Warn in place if the named plotter cannot run headlessly.

        A Windows system printer takes its output path from a modal save
        dialog, so it blocks a headless console until a human clicks it.
        Better to say so while the field is being typed than to let an
        1800-sheet run discover it.
        """
        name = self.pc3_edit.text().strip()
        if name and engine.AcCoreConsoleBackend._is_system_printer(name):
            self.pc3_warn.setText(
                "%s is a Windows printer, not a plot driver: it asks a "
                "human where to save each sheet, which will stall this "
                "run. Use DWG To PDF.pc3 -- that is Autodesk's own PDF "
                "driver, nothing to do with Adobe -- or leave this blank."
                % name)
            self.pc3_warn.show()
        else:
            self.pc3_warn.hide()

    def _apply_log_settings(self) -> None:
        """Make the 'library detail' and 'log file' controls take effect.

        Both reconfigure logging, which the window does once at start-up, so
        they are re-applied here immediately before a run.  A control that
        only changes the command preview is worse than no control at all: it
        reads as applied and is not.

        The file handler is attached to the ROOT logger at DEBUG with no
        de-duplication filter, matching the engine's own --log-file: the pane
        wants quiet, the file wants everything.
        """
        import logging as _logging

        detail = self.verboselibs_cb.isChecked()
        root = _logging.getLogger()
        for h in list(_logging.getLogger().handlers):
            if isinstance(h, _logging.FileHandler):
                _logging.getLogger().removeHandler(h)
                try:
                    h.close()
                except Exception:       # noqa: BLE001 - closing is advisory
                    pass
        path = self.logfile_edit.text().strip()
        if path:
            try:
                target = Path(path)
                target.parent.mkdir(parents=True, exist_ok=True)
                fh = _logging.FileHandler(target, mode="w", encoding="utf-8")
                fh.setLevel(_logging.DEBUG)
                fh.setFormatter(_logging.Formatter(
                    "%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
                _logging.getLogger().addHandler(fh)
                _logging.getLogger().setLevel(_logging.DEBUG)
            except OSError as exc:
                _logging.getLogger("dwg2pdf_gui").warning(
                    "cannot write log file %s: %s", path, exc)
        # The pane: its own level and its own library cap, both set afresh on
        # every run.  Until 0.3.0 the cap was removed once and never came
        # back, and the last line here reset the root logger to INFO, so the
        # log file never received the DEBUG lines it exists for.
        for h in list(root.handlers):
            if not isinstance(h, QtLogHandler):
                continue
            h.setLevel(_logging.DEBUG if detail else _logging.INFO)
            for filt in list(h.filters):
                if isinstance(filt, engine._LibraryCapFilter):
                    h.removeFilter(filt)
            if not detail:
                h.filters.insert(0, engine._LibraryCapFilter(
                    engine._LIBRARY_LOGGERS, _logging.WARNING))
        root.setLevel(_logging.DEBUG if (path or detail) else _logging.INFO)

    def _browse_oda(self) -> None:
        """Pick ODAFileConverter from disk.

        A file chooser rather than a free-text path only: the executable name
        differs between platforms and installs, and a typo here produces a
        backend that is quietly unavailable rather than an error.
        """
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Locate ODAFileConverter", self.oda_edit.text().strip() or "")
        if path:
            self.oda_edit.setText(path)

    def _update_command(self) -> None:
        """Show the command line equivalent to the current settings."""
        if not hasattr(self, "command_view"):
            return
        self._check_pc3()
        spec = self._spec()
        roots = self._input_paths()
        parts = ["python dwg2pdf.py"]
        parts += ['"%s"' % r for r in (roots or ["INPUT"])]
        parts += ["-o", '"%s"' % (self.out_edit.text().strip() or "OUTPUT")]

        forced = self.backend_combo.currentData()
        if forced:
            parts += ["--backend", forced]
        else:
            parts += ["--strategy", self.strategy_combo.currentData()]

        if spec.layouts != "auto":
            parts += ["--layouts", spec.layouts]
        if spec.paper != "AUTO":
            parts += ["--paper", spec.paper]
        if spec.orientation != "auto":
            parts += ["--orientation", spec.orientation]
        if spec.raster_dpi:
            parts += ["--resolution", str(spec.raster_dpi)]
        if not spec.hidden_lines:
            parts.append("--show-hidden-lines")
        if spec.ocr != "auto":
            parts += ["--ocr", spec.ocr]
        if spec.ocr_engine != "auto":
            parts += ["--ocr-engine", spec.ocr_engine]
        if spec.ocr_lang != "eng":
            parts += ["--ocr-lang", spec.ocr_lang]
        if spec.gpu != "auto":
            parts += ["--gpu", spec.gpu]
        if spec.units != "auto":
            parts += ["--units", spec.units]
        if spec.max_page_mm != 1189.0:
            parts += ["--max-page-mm", "%g" % spec.max_page_mm]
        if spec.margin_mm != 5.0:
            parts += ["--margin", "%g" % spec.margin_mm]
        if spec.scale:
            parts += ["--scale", "%g" % spec.scale]
        if not spec.monochrome:
            parts.append("--colour")
        if spec.lineweight_scale != 1.0:
            parts += ["--lineweight-scale", "%g" % spec.lineweight_scale]
        if spec.background != "white":
            parts += ["--background", spec.background]
        if spec.trim_outliers:
            parts.append("--trim-outliers")
        if spec.outlier_factor != 20.0:
            parts += ["--outlier-factor", "%g" % spec.outlier_factor]

        regex = self.filter_edit.text().strip()
        if regex:
            parts += ["--filter", '"%s"' % regex]
        elif self.preset_combo.currentData():
            parts += ["--preset", self.preset_combo.currentText()]
        if self.pattern_edit.text().strip():
            parts += ["--pattern", '"%s"' % self.pattern_edit.text().strip()]
        if self.limit_spin.value():
            parts += ["--limit", str(self.limit_spin.value())]
        if not self.recursive_cb.isChecked():
            parts.append("--no-recursive")
        if not self.dxf_cb.isChecked():
            parts.append("--no-dxf")
        if self.images_cb.isChecked():
            parts.append("--images")
        if self.rb_flat.isChecked():
            parts.append("--flat")
        if self.skip_cb.isChecked():
            parts.append("--skip-existing")
            if not self.redo_cb.isChecked():
                parts.append("--keep-old")
        if not self.manifest_cb.isChecked():
            parts.append("--no-manifest")
        if self.merge_cb.isChecked():
            parts += ["--merge", '"merged.pdf"']
            # 'tree' is the engine default, so showing it would be noise --
            # the command line stays the shortest one that reproduces the run.
            bookmarks = self.bookmark_combo.currentData()
            if bookmarks != "tree":
                parts += ["--merge-bookmarks", bookmarks]
        if self.mem_cb.isChecked():
            parts.append("--report-memory")
        if self.recycle_spin.value():
            parts += ["--recycle-after", str(self.recycle_spin.value())]
        if self.acadworkers_spin.value() != 2:
            parts += ["--autocad-workers", str(self.acadworkers_spin.value())]
        if not self.secondtry_cb.isChecked():
            parts.append("--no-second-try")
        if self.timeout_spin.value() != 300:
            parts += ["--timeout", str(self.timeout_spin.value())]
        if self.device_edit.text().strip():
            parts += ["--acad-device",
                      '"%s"' % self.device_edit.text().strip()]
        if self.probe_spin.value() != 30:
            parts += ["--acad-probe-timeout", str(self.probe_spin.value())]
        if self.oda_edit.text().strip():
            parts += ["--oda-exe", '"%s"' % self.oda_edit.text().strip()]
        if self.acccmd_combo.currentData() != "plot":
            parts += ["--accore-command", self.acccmd_combo.currentData()]
        if self.imgdpi_spin.value():
            parts += ["--image-max-dpi", str(self.imgdpi_spin.value())]
        if self.imglossless_cb.isChecked():
            parts.append("--image-lossless")
        if self.verboselibs_cb.isChecked():
            parts.append("--verbose-libs")
        if self.logfile_edit.text().strip():
            parts += ["--log-file", '"%s"' % self.logfile_edit.text().strip()]
        if self.accscript_edit.text().strip():
            parts += ["--accore-script",
                      '"%s"' % self.accscript_edit.text().strip()]
        if self.acclang_edit.text().strip():
            parts += ["--accore-lang", self.acclang_edit.text().strip()]
        if self.pc3_edit.text().strip():
            parts += ["--acad-pc3", '"%s"' % self.pc3_edit.text().strip()]
        for glob in self._excludes():
            parts += ["--exclude", '"%s"' % glob]
        if self.acc_edit.text().strip():
            parts += ["--accoreconsole", '"%s"' % self.acc_edit.text().strip()]
        if self.accoremode_combo.currentData() != "lisp":
            parts += ["--accore-mode", self.accoremode_combo.currentData()]
        if self.attach_cb.isChecked():
            parts += ["--acad-attach"]
        if self.acadrecycle_spin.value() != 50:
            parts += ["--acad-recycle-after",
                      str(self.acadrecycle_spin.value())]
        if self.acadwin_combo.currentData() != "auto":
            parts += ["--acad-window", self.acadwin_combo.currentData()]
        if not self.calib_cb.isChecked():
            parts += ["--no-accore-calibrate"]

        n = resolve_worker_count(self.par_combo.currentData(),
                                 self.core_pct_spin.value(),
                                 self.jobs_spin.value())
        parts += ["--workers", str(n)]
        self.command_view.setPlainText(" ".join(parts))

    def _log(self, text: str) -> None:
        self.log_view.appendPlainText(text)

    # -- running --------------------------------------------------------
    def _validate(self, only: Optional[List[Path]] = None
                  ) -> Optional[Dict[str, Any]]:
        """Check the settings and assemble the worker's option dict."""
        self.scan_inputs()
        sources = list(only) if only else self._sources
        if not sources:
            QtWidgets.QMessageBox.warning(
                self, "Nothing to convert",
                "No drawings or images matched. Check the selected folders "
                "and the filters on the Files tab.")
            return None
        out_text = self.out_edit.text().strip()
        if not out_text:
            QtWidgets.QMessageBox.warning(
                self, "No output folder",
                "Choose where the PDFs should go, on the Files tab.")
            return None

        need_dwg = any(p.suffix.lower() == ".dwg" for p in sources)
        forced = self.backend_combo.currentData()
        try:
            chain = engine.select_backend_chain(
                forced, need_dwg,
                strategy=self.strategy_combo.currentData())
        except SystemExit as exc:
            QtWidgets.QMessageBox.critical(self, "No usable engine", str(exc))
            self._log(str(exc))
            return None

        if not self._apply_engine_settings():
            return None
        self._apply_log_settings()

        out_root = Path(out_text).expanduser().resolve()
        archive = None
        if self.archive_cb.isChecked():
            archive = (self.archive_edit.text().strip()
                       or str(self._default_archive_path()))

        return {
            "sources": sources,
            "retry_set_aside": self.secondtry_cb.isChecked(),
            "autocad_workers": self.acadworkers_spin.value(),
            "in_root": self._in_root(),
            "out_root": out_root,
            "chain": chain,
            "spec": self._spec(),
            "flat": self.rb_flat.isChecked(),
            "timeout": float(self.timeout_spin.value())
            * (runner.SECOND_TRY_FACTOR if only else 1.0),
            "skip_existing": self.skip_cb.isChecked() and not only,
            "keep_old": not self.redo_cb.isChecked(),
            "workers": resolve_worker_count(
                self.par_combo.currentData(),
                self.core_pct_spin.value(),
                self.jobs_spin.value()),
            "recycle_after": self.recycle_spin.value(),
            "write_manifest": self.manifest_cb.isChecked(),
            "merge_path": (str(out_root / "merged.pdf")
                           if self.merge_cb.isChecked() else None),
            "merge_bookmarks": self.bookmark_combo.currentData(),
            "archive_path": archive,
            "archive_format": self.archive_fmt.currentData(),
        }

    def _apply_engine_settings(self) -> bool:
        """Copy the Engine tab into the backend classes."""
        # Apply the AutoCAD overrides to the backend class before the run.
        script_path = self.accscript_edit.text().strip()
        if script_path:
            try:
                engine.AcCoreConsoleBackend.script_override = Path(
                    script_path).read_text(encoding="utf-8")
            except OSError as exc:
                QtWidgets.QMessageBox.warning(
                    self, "Script template unreadable",
                    "Could not read %s:\n%s" % (script_path, exc))
                return False
        else:
            engine.AcCoreConsoleBackend.script_override = None
        engine.AcCoreConsoleBackend.language = (
            self.acclang_edit.text().strip() or None)
        # BOTH backends: accoreconsole is the one that could not resolve
        # the stock plotter name, and until 0.2.15 this field never reached
        # it at all.
        pc3 = self.pc3_edit.text().strip() or None
        engine.AcCoreConsoleBackend.pc3 = pc3
        engine.AcadComBackend.pc3 = pc3
        engine.AcCoreConsoleBackend.CALIBRATE = self.calib_cb.isChecked()
        engine.AcadComBackend.window_mode = self.acadwin_combo.currentData()
        engine.AcCoreConsoleBackend.mode = self.accoremode_combo.currentData()
        engine.AcCoreConsoleBackend.exe_override = (
            self.acc_edit.text().strip() or None)
        engine.AcadComBackend.attach = self.attach_cb.isChecked()
        engine.AcadComBackend.recycle_after = self.acadrecycle_spin.value()
        # 0.5.2.  These three must also appear in engine.BACKEND_SETTING_KEYS
        # or they will not survive the 'spawn' boundary into the workers --
        # test_gui.check_setting_keys_cover_gui() enforces that.
        device = self.device_edit.text().strip()
        engine.AcCoreConsoleBackend._device = device or None
        engine.AcCoreConsoleBackend.PROBE_TIMEOUT = float(
            self.probe_spin.value())
        oda = self.oda_edit.text().strip()
        engine.OdaEzdxfBackend.exe_override = oda or None
        engine.AcCoreConsoleBackend.command = self.acccmd_combo.currentData()
        engine.ImageBackend.MAX_OUTPUT_DPI = float(self.imgdpi_spin.value())
        engine.ImageBackend.lossless_images = self.imglossless_cb.isChecked()
        return True

    def dry_run(self) -> None:
        """Show what would be produced, without converting anything."""
        opts = self._validate()
        if not opts:
            return
        self.table.setRowCount(0)
        self._log("=" * 66)
        self._log("DRY RUN - %d drawing(s), nothing will be written."
                  % len(opts["sources"]))
        self._log("Engine chain : %s"
                  % " -> ".join(c.name for c in opts["chain"]))
        self._log("Workers      : %d" % opts["workers"])
        self._log("Structure    : %s" % ("flattened" if opts["flat"]
                                         else "mirrors the source tree"))
        self._log("=" * 66)
        for src in opts["sources"][:500]:
            out_dir = engine.plan_output(
                src, opts["in_root"], opts["out_root"], opts["flat"])
            self._add_row({
                "source": str(src), "status": "dry-run", "entity_count": 0,
                "backend": opts["chain"][0].name,
                "message": str(out_dir / (src.stem + ".pdf")),
            })
        if len(opts["sources"]) > 500:
            self._log("... and %d more" % (len(opts["sources"]) - 500))
        self.statusBar().showMessage("Dry run complete - nothing was written")

    def start_run(self, _checked: bool = False, *,
                  only: Optional[List[Path]] = None) -> None:
        """Kick off the conversion on a worker thread.

        *only* converts just those files, with four times the limit: it is
        how the Set aside tab starts a run.
        """
        opts = self._validate(only)
        if not opts:
            return
        self.save_memory()
        self.active.clear()
        if only is None:
            self.aside.clear()
        self._count_aside()
        self.lower_tabs.setCurrentWidget(self.active)

        self.table.setRowCount(0)
        self.progress.setRange(0, len(opts["sources"]))
        self.progress.setValue(0)
        self._set_running(True)

        self._thread = QtCore.QThread(self)
        self._worker = ConversionWorker(opts)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self.on_progress)
        self._worker.event.connect(self.on_event)
        self._worker.message.connect(self._log)
        self._worker.finished.connect(self.on_finished)
        self._thread.start()

    def _on_cancel_clicked(self) -> None:
        """Forward Cancel to whichever worker is currently running.

        The button is connected to this once, at construction, rather than to
        each new worker.  A stale connection to a finished worker is an easy
        bug to introduce, and PySide warns on disconnecting a signal that has
        no connections; one permanent connection avoids the whole class.
        """
        if self._worker is not None:
            self._worker.cancel()

    # -- single files -------------------------------------------------
    def _skip_file(self, source: str) -> None:
        if self._worker is not None:
            self._worker.control.skip(source)

    def _retry_files(self, sources: list) -> None:
        """'Try now' on the Set aside tab, during or after a run."""
        if self._worker is not None:
            for source in sources:
                self._worker.control.retry(source)
            return
        here = [Path(s) for s in sources if os.path.isfile(s)]
        if here:
            self.start_run(only=here)

    def _forget_files(self, sources: list) -> None:
        if self._worker is not None:
            for source in sources:
                self._worker.control.forget(source)
        self._count_aside()

    def _count_aside(self) -> None:
        """Show the number of waiting files on the tab itself."""
        n = self.aside.table.rowCount()
        self.lower_tabs.setTabText(
            self.lower_tabs.indexOf(self.aside),
            "Set aside (%d)" % n if n else "Set aside")

    @Slot(dict)
    def on_event(self, event: dict) -> None:
        """Something happened to one file."""
        kind, source = event["kind"], event.get("source", "")
        if kind == "started":
            self.active.start(source, event["label"])
            if event.get("second_try"):
                self.aside.put(source, "being tried again", "")
        elif kind == "stage":
            self.active.stage(source, event["text"], event["fraction"])
        elif kind == "later":
            self.active.end(source)
        elif kind == "set-aside":
            self.active.end(source)
            self.aside.put(source, "waiting", event["reason"])
        elif kind == "retrying":
            self.aside.put(source, "next in line", "")
        elif kind == "finished":
            self.active.end(source)
            if event["row"]["status"] == "set-aside":
                self.aside.put(source, "not converted",
                               event["row"]["message"])
            else:
                self.aside.remove(source)
        elif kind == "pass":
            self._log("Pass %d of %d, %s: %d drawing(s)" % (
                event["number"], event["of"], event["label"],
                event["count"]))
        if kind != "stage":
            self._count_aside()

    @Slot(int, int, dict)
    def on_progress(self, done: int, total: int, row: dict) -> None:
        self.progress.setValue(done)
        self._add_row(row)
        name = Path(row["source"]).name
        if row["status"] == "failed":
            self._log("[%d/%d] FAILED %s : %s"
                      % (done, total, name, row.get("message", "")))
        elif row["status"] == "retry-pending":
            self._log("[%d/%d] pass 1 could not convert %s - queued for the "
                      "serial retry with the full engine chain"
                      % (done, total, name))
        self.statusBar().showMessage("%d of %d - %s" % (done, total, name))

    @Slot(list, float, bool)
    def on_finished(self, rows: list, seconds: float, cancelled: bool) -> None:
        stats = engine.summarise(rows) if rows else {}
        summary = (
            "%d converted, %d incomplete, %d already there, %d set aside, "
            "%d failed -> %d PDF(s) in %.1f s"
            % (stats.get("ok", 0), stats.get("partial", 0),
               stats.get("skipped", 0), stats.get("set_aside", 0),
               stats.get("failed", 0), stats.get("pdfs", 0), seconds)
        )
        if cancelled:
            summary = "CANCELLED. " + summary
        self._log("-" * 60)
        self._log(summary)
        noise = engine.NOISE_FILTER.summary()
        if noise:
            self._log(noise)
        self.statusBar().showMessage(summary)
        self._set_running(False)
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait()
            self._thread = None
        self._worker = None
        self.active.clear()
        self._count_aside()
        if self.aside.table.rowCount():
            self.lower_tabs.setCurrentWidget(self.aside)
            self._log("%d file(s) set aside. 'Try selected now' on the Set "
                      "aside tab converts them; the list is also in %s in "
                      "the output folder." % (self.aside.table.rowCount(),
                                              runner.SET_ASIDE_FILE))
        else:
            self.lower_tabs.setCurrentWidget(self.table)

    def _set_running(self, running: bool) -> None:
        self.run_btn.setEnabled(not running)
        self.dry_btn.setEnabled(not running)
        self.cancel_btn.setEnabled(running)
        for i in range(self.tabs.count()):
            for child in self.tabs.widget(i).findChildren(QtWidgets.QWidget):
                # Settings are fixed for a run; the number at once is not.
                # The text field inside a number box belongs to that box.
                if child is not self.jobs_spin and not isinstance(
                        child.parent(), (QtWidgets.QAbstractSpinBox,
                                         QtWidgets.QComboBox)) \
                        and isinstance(child, (
                            QtWidgets.QAbstractButton, QtWidgets.QComboBox,
                            QtWidgets.QAbstractSpinBox, QtWidgets.QLineEdit,
                            QtWidgets.QListWidget)):
                    if running:
                        child.setProperty("d2p_was", child.isEnabled())
                        child.setEnabled(False)
                    elif child.property("d2p_was") is not None:
                        child.setEnabled(bool(child.property("d2p_was")))
                        child.setProperty("d2p_was", None)

    def _add_row(self, row: dict) -> None:
        """Append one manifest row to the results table, colour-coded."""
        i = self.table.rowCount()
        self.table.insertRow(i)
        cells = [
            Path(row["source"]).name,
            row["status"],
            str(row.get("entity_count", "")),
            row.get("backend", ""),
            " | ".join(x for x in (
                ("MISSING: " + row["problems"]) if row.get("problems")
                else "", row.get("page", ""), row.get("text", ""),
                row.get("notes", ""), row.get("message", "")) if x),
        ]
        colour = {
            "ok": QtGui.QColor(46, 140, 62),
            "partial": QtGui.QColor(200, 120, 30),
            "failed": QtGui.QColor(190, 60, 60),
            "retry-pending": QtGui.QColor(190, 140, 40),   # amber, not red
            "skipped": QtGui.QColor(140, 140, 140),
            "set-aside": QtGui.QColor(130, 90, 190),
        }.get(row["status"])
        for col, text in enumerate(cells):
            item = QtWidgets.QTableWidgetItem(text)
            if colour and col == 1:
                item.setForeground(colour)
            self.table.setItem(i, col, item)
        self.table.scrollToBottom()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """Stop a running conversion cleanly before the window goes away."""
        if self._thread is not None and self._thread.isRunning():
            ans = QtWidgets.QMessageBox.question(
                self, "Conversion running",
                "A conversion is still running. Stop it and quit?")
            if ans != QtWidgets.QMessageBox.Yes:
                event.ignore()
                return
            if self._worker is not None:
                self._worker.cancel()
            self._thread.quit()
            self._thread.wait(5000)
        if self._log_window is not None:
            self._log_window.close()
        self.save_memory()
        event.accept()


# ============================================================================
# %% ENTRY POINT
# ============================================================================
def main(argv: Optional[List[str]] = None) -> int:
    """Build the application, show the window and run the event loop."""
    app = (QtWidgets.QApplication.instance()
           or QtWidgets.QApplication(argv if argv is not None else sys.argv))
    # Required before any process pool on Windows / frozen builds: without
    # it a spawned worker can re-enter main() and open another window.
    import multiprocessing
    multiprocessing.freeze_support()

    app.setApplicationName("dwg2pdf")
    # Fusion is not cosmetic: the native Windows style paints from the OS
    # theme and ignores the application palette, so the dark palette would
    # apply to almost nothing and the Dark menu item would appear dead.
    app.setStyle("Fusion")
    apply_theme(app, dark=False)

    # Install logging BEFORE the window is built: constructing it runs the
    # first backend probe, which imports ezdxf, which builds its font cache
    # and produces the only start-up noise this program has.
    handler = install_logging()
    win = MainWindow(log_handler=handler)
    win.show()

    summary = engine.NOISE_FILTER.summary()
    if summary:
        win.statusBar().showMessage("Ready  (%s - see the Detailed log)"
                                    % summary)
    return app.exec_() if hasattr(app, "exec_") else app.exec()


if __name__ == "__main__":
    sys.exit(main())
