#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Headless functional test of dwg2pdf_gui 0.2.0 and the dwg2pdf engine.

Runs against an offscreen Qt platform, so it needs no display.  Everything
below is inside ``run_test`` and behind an ``if __name__`` guard: a process
pool on the 'spawn' start method re-imports the entry module in every worker,
and an unguarded test would run itself once per worker.  That is not
hypothetical -- it happened, and finding it is what prompted the explicit
multiprocessing context in the GUI and engine.
"""
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216

# %% Imports
import os
import sys
import time
import shutil

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path                     # noqa: E402

os.environ.setdefault("QT_PREFERRED_BINDING", "PySide6")
# The window remembers its settings; the tests must not touch the real ones.
import tempfile                              # noqa: E402
_SETTINGS = tempfile.mkdtemp(prefix="d2p_gui_")
os.environ["DWG2PDF_SETTINGS"] = os.path.join(_SETTINGS, "settings.ini")
from Qt import QtWidgets                     # noqa: E402

from where import ROOT, WORK, clean_up    # noqa: E402,F401  (first: sets the paths)
import dwg2pdf as engine                     # noqa: E402


# %% Fixture bootstrap
def _ensure_fixtures() -> None:
    """Generate the test fixtures if this is a clean unpack.

    The suites must pass straight out of the archive; requiring the
    operator to run a generator first is how a release ends up looking
    broken when it is merely un-bootstrapped.
    """
    try:
        import make_test_drawings
    except Exception as exc:                               # noqa: BLE001
        print("  NOTE  cannot bootstrap fixtures: %s" % exc)
        return
    try:
        make_test_drawings.ensure_fixtures()
    except Exception as exc:                               # noqa: BLE001
        print("  NOTE  fixture generation failed: %s" % exc)

import dwg2pdf_gui as gui                    # noqa: E402

# %% State
RESULTS = {"pass": 0, "fail": 0, "skip": 0}


# %% Helpers
def chk(label: str, cond: bool) -> None:
    """Record and print one assertion."""
    print(("  PASS  " if cond else "  FAIL  ") + label)
    RESULTS["pass" if cond else "fail"] += 1


def skip(label: str, why: str) -> None:
    """Record an assertion that could not be run HERE, and say why.

    A skip is counted and printed, never silent.  0.5.2 added this after
    ``test_no_syntax_warnings`` was found to ``continue`` past a module that
    was not on disk: it printed nothing, recorded nothing, and reported PASS
    for a file it had never compiled -- which is how the ``\\A`` invalid
    escape shipped in 0.5.1 with a green suite.  A test that cannot run must
    say so in the summary line, or it is indistinguishable from one that
    passed.
    """
    print("  SKIP  %s -- %s" % (label, why))
    RESULTS["skip"] += 1


def dwg_backend_available() -> bool:
    """Can this HOST decode DWG at all?

    The vendor tree ships Windows x86-64 LibreDWG binaries, so a Linux test
    host legitimately has no DWG decoder (0.5.2 stopped _find_tool handing
    back a .exe that cannot execute).  The conversion tests are then skipped
    rather than aborting the suite: everything that does not need a decoder
    is still worth checking.
    """
    try:
        for cls in engine.available_backends():
            if getattr(cls, "reads_dwg", False):
                return True
    except Exception:       # noqa: BLE001 - availability probing is best-effort
        pass
    return False


# %% Test body
# %% 0.4.x parity: every engine fix must be reachable from this window
def check_engine_fix_coverage() -> None:
    """The GUI must expose, or at least not defeat, every engine fix.

    Written because one was silently missing.  The GUI drives
    ``engine._convert_task()`` in its own loop and never calls
    ``engine.run_batch()`` -- so ``engine.check_decoder()``, the
    out-of-date LibreDWG warning, never fired in the GUI at all.  A GUI
    operator got no hint that pass 1 was running on a 2020 decoder,
    which is exactly the failure that cost a field run.

    The lesson generalises: anything ``run_batch()`` does for the CLI is
    a thing this window has to do for itself, so it gets a check.
    """
    import inspect
    import pickle

    src = inspect.getsource(gui)
    # Strip comment-only lines: this module's revision history quotes the
    # very calls some checks below assert are GONE, so grepping the whole
    # source would test the changelog rather than the code.
    code = "\n".join(ln for ln in src.splitlines()
                      if not ln.lstrip().startswith("#"))

    # 0.5.0 -- all four field-run fixes need a surface here.
    chk("--accore-mode is exposed (0.5.0)", "--accore-mode" in code)
    chk("prompt mode reaches the engine",
        "AcCoreConsoleBackend.mode" in code)
    chk("--acad-attach is exposed, and defaults OFF",
        "--acad-attach" in code and "setChecked(False)" in code)
    chk("attaching reaches the engine", "AcadComBackend.attach" in code)
    chk("--acad-recycle-after is exposed",
        "--acad-recycle-after" in code)
    chk("recycling reaches the engine",
        "AcadComBackend.recycle_after" in code)

    # 0.4.4 -- library log noise. The GUI's Detailed log tab had the same
    # flood the CLI did, and naming individual messages was not enough.
    chk("the Qt handler caps library loggers (0.4.4)",
        "_LibraryCapFilter" in src)
    chk("the Qt handler collapses repeats",
        "_DedupFilter" in src)
    chk("library detail can still be turned back on",
        "verbose_libs" in src)

    # 0.4.5 -- THE structural fix. The GUI must call run_batch(), not
    # reimplement it: that duplication is why check_decoder() (0.4.3)
    # never fired here, and it would have hidden the next fix too.
    chk("the GUI calls engine.run_batch() (0.4.5)",
        "engine.run_batch(" in src)
    chk("it passes a cancel hook rather than owning the loop",
        "control=self.control" in src)
    chk("it passes a progress callback", "progress=on_progress" in src)
    chk("the duplicated serial loop is gone",
        "def _run_serial" not in code)
    chk("the duplicated process pool is gone",
        "def _run_parallel" not in code)
    chk("the duplicated pass-2 retry is gone",
        "def _serial_retry" not in code)
    chk("nothing drives _convert_task directly any more",
        "engine._convert_task(" not in code)

    # 0.4.3 -- and so the decoder warning now arrives via run_batch(),
    # reaching the log pane through QtLogHandler on the root logger.
    # Calling it here as well would print the paragraph twice.
    chk("check_decoder() is not called a second time here",
        "engine.check_decoder()" not in code)

    # 0.4.2 -- --exclude, and the system-printer guard.
    chk("--exclude is exposed (0.4.2)", "--exclude" in src)
    chk("excludes reach discover_inputs",
        "exclude=self._excludes()" in src)
    chk("a system printer is caught in the .pc3 field",
        "_is_system_printer" in src)

    # 0.4.1 / 0.4.0 -- the .pc3 override must reach BOTH backends, and
    # the window mode and calibration switch must reach the engine.
    chk("the .pc3 override reaches accoreconsole (0.4.1)",
        "AcCoreConsoleBackend.pc3" in src)
    chk("the .pc3 override reaches acad-com",
        "AcadComBackend.pc3" in src)
    chk("--acad-window is exposed (0.4.0)", "window_mode" in src)
    chk("calibration can be switched off", "CALIBRATE" in src)

    # 0.4.0 -- all of it must survive the trip to a spawned worker, and
    # that is now run_batch's responsibility rather than this window's.
    # Asserted on the ENGINE, because the GUI no longer has a call site
    # to get wrong.
    import inspect as _inspect
    chk("run_batch takes the settings snapshot for both code paths",
        "settings = backend_settings()"
        in _inspect.getsource(engine.run_batch))
    chk("run_batch accepts the cancel hook the GUI relies on",
        "should_cancel" in _inspect.signature(engine.run_batch).parameters)
    keys = engine.BACKEND_SETTING_KEYS
    chk("the snapshot covers both AutoCAD backends",
        "accoreconsole" in keys and "acad-com" in keys)
    snap = engine.backend_settings()
    chk("the snapshot is picklable, as spawn requires",
        pickle.loads(pickle.dumps(snap)) == snap)


def check_log_noise_is_filtered() -> None:
    """The Qt handler must collapse the flood, not merely import filters.

    Reproduces what a real drawing does: ezdxf's recover pass emitting
    dozens of identical lines between two per-drawing progress lines.
    """
    import logging

    captured = []
    handler = gui.install_logging(logging.INFO)
    handler.bridge.line.connect(captured.append)
    # The handler buffers until a sink connects, so nothing logged during
    # start-up is lost; go_live() is what MainWindow calls.
    captured.extend(handler.go_live())
    try:
        ez = logging.getLogger("ezdxf")
        eng = logging.getLogger(engine._LOG.name)
        eng.info("[1/1762] a.dwg -> 1 page file(s)")
        for _ in range(53):
            ez.info("Found non-unique entity handle #A1, "
                    "data validation is required.")
        for _ in range(54):
            ez.info("Found ENDBLK without a preceding BLOCK, "
                    "ignoring content.")
        eng.info("[2/1762] b.dwg -> 1 page file(s)")
        ez.warning("a real ezdxf warning")
    finally:
        logging.getLogger().removeHandler(handler)

    text = "\n".join(captured)
    chk("107 library lines do not reach the log pane",
        "non-unique" not in text and "ENDBLK" not in text)
    chk("both progress lines still reach the log pane",
        text.count("/1762]") == 2)
    chk("a real library WARNING still reaches the log pane",
        "a real ezdxf warning" in text)
    chk("the log pane stays readable",
        len([ln for ln in captured if ln.strip()]) < 8)


# %% 0.5.2 parity gates
#: Engine flags that deliberately have no GUI control, with the reason.
#: An entry here is a DECISION, not a backlog item -- anything not listed
#: fails check_cli_gui_parity() and blocks the release.
CLI_ONLY_FLAGS = {
    "--version": "the window shows the revision in its title bar",
    "--probe": "the Engine tab has a live backend probe panel instead",
    "--dry-run": "the output preview pane is a continuous dry run",
    "--landscape": "older spelling of --orientation landscape",
    "--from-list": "the button 'Add from list...' on the first tab",
}


def check_cli_gui_parity() -> None:
    """Every engine option must be reachable from the window.

    Enforced mechanically rather than by review.  Parity has been broken
    silently before -- an option added to argparse and not to the window is
    invisible to a GUI operator, and nothing fails -- so this reads both
    sources and compares them.  The exemption list above is the only escape,
    and it requires a stated reason.

    Deliberately a SOURCE comparison, not a runtime one: a control that is
    built but never consulted would still pass a runtime check, and the flag
    string appearing in the GUI is what proves the control is wired into the
    command the engine is actually given.
    """
    import re

    eng_src = (ROOT / "dwg2pdf.py").read_text(encoding="utf-8")
    gui_src = (ROOT / "dwg2pdf_gui.py").read_text(encoding="utf-8")
    flags = sorted(set(re.findall(
        r'add_argument\(\s*\n?\s*"(--[a-z0-9-]+)"', eng_src)))
    chk("engine exposes a plausible number of options", len(flags) >= 40)

    missing = [f for f in flags
               if f not in gui_src and f not in CLI_ONLY_FLAGS]
    for f in missing:
        print("     no GUI control for %s" % f)
    chk("every engine option is reachable from the GUI (%d checked)"
        % len(flags), not missing)

    stale = [f for f in CLI_ONLY_FLAGS if f not in flags]
    chk("no stale entries in CLI_ONLY_FLAGS", not stale)


def check_setting_keys_cover_gui() -> None:
    """Anything the GUI assigns to a backend must survive 'spawn'.

    On Windows the pool re-imports the engine in each worker, so a class
    attribute set by the window exists ONLY in the parent unless it is listed
    in engine.BACKEND_SETTING_KEYS and therefore travels in the
    backend_settings() snapshot.

    This is not hypothetical.  It is the 0.4.x defect: settings chosen in the
    window silently reverted to their defaults in every worker, so a whole run
    used a configuration nobody had selected, and nothing anywhere said so.
    Every attribute added since is a fresh opportunity to repeat it, which is
    why this is a gate and not a comment.
    """
    import re

    gui_src = (ROOT / "dwg2pdf_gui.py").read_text(encoding="utf-8")
    by_class = {cls.__name__: name
                for name, cls in engine.BACKENDS_BY_NAME.items()}

    assigned = re.findall(
        r"engine\.([A-Za-z_]+Backend)\.([A-Za-z_][A-Za-z0-9_]*)\s*=", gui_src)
    chk("the GUI assigns backend settings at all", len(assigned) >= 5)

    unregistered = []
    for class_name, attr in sorted(set(assigned)):
        backend = by_class.get(class_name)
        if backend is None:
            continue
        if attr not in engine.BACKEND_SETTING_KEYS.get(backend, ()):
            unregistered.append("%s.%s (backend %r)"
                                % (class_name, attr, backend))
    for u in unregistered:
        print("     not in BACKEND_SETTING_KEYS: %s" % u)
    chk("every GUI-set backend attribute survives spawn (%d checked)"
        % len(set(assigned)), not unregistered)


def check_new_controls_present() -> None:
    """The 0.5.2 controls exist and are wired to the command the engine gets."""
    gui_src = (ROOT / "dwg2pdf_gui.py").read_text(encoding="utf-8")
    for widget, flag in (
        ("device_edit", "--acad-device"),
        ("probe_spin", "--acad-probe-timeout"),
        ("oda_edit", "--oda-exe"),
        ("acccmd_combo", "--accore-command"),
        ("imgdpi_spin", "--image-max-dpi"),
        ("imglossless_cb", "--image-lossless"),
        ("verboselibs_cb", "--verbose-libs"),
        ("logfile_edit", "--log-file"),
    ):
        chk("%s exists and emits %s" % (widget, flag),
            ("self.%s = " % widget) in gui_src and flag in gui_src)



def check_pop_up_help(app) -> None:
    """Every control explains itself, in three ways."""
    import dwg2pdf_help as helptext
    from Qt import QtCore, QtGui, QtTest, QtWidgets

    win = gui.MainWindow()
    win.show()
    app.processEvents()
    helper, popup = win.helper, win.helper.popup
    controls = helper.controls()
    # A Skip button exists only while something is being converted.
    line = win.active
    chk("the window has its controls (%d)" % len(controls),
        len(controls) > 80)

    def called(widget) -> str:
        caption = widget.text() if hasattr(widget, "text") else ""
        return helper.names.get(id(widget)) or "%s %r" % (
            type(widget).__name__, caption)
    silent = [called(w) for w in controls if helper.topic(w) is None
              or len(helper.text(w)) < 25 or not w.toolTip()]
    chk("every control has an explanation, none without (%s)" % silent,
        not silent)
    options = {o for action in engine.build_parser()._actions
               for o in action.option_strings}
    wrong = [t.option for t in helptext.TOPICS.values()
             if t.option and t.option not in options]
    chk("every option named in the help exists (%s)" % wrong, not wrong)
    used = {id(helper.topic(w)) for w in controls}
    idle = [k for k, t in helptext.TOPICS.items()
            if id(t) not in used and k != "Skip"]
    chk("no explanation without a control (%s)" % idle, not idle)
    chk("the Skip buttons have one", '"Skip"' in
        Path(gui.__file__).read_text(encoding="utf-8")
        and line is not None and "Skip" in helptext.TOPICS)
    same = [w for w in controls if called(w).endswith("'Remove selected'")]
    chk("two buttons with one caption are told apart", len(same) == 2 and
        helper.topic(same[0]).title != helper.topic(same[1]).title)

    # F1 on the control that has the focus.
    win.tabs.setCurrentIndex(2)
    win.activateWindow()
    win.paper_combo.setCurrentIndex(win.paper_combo.findData("ANSI_D"))
    win.paper_combo.setFocus()
    app.processEvents()
    QtGui.QCursor.setPos(win.mapToGlobal(QtCore.QPoint(-50, -50)))
    QtTest.QTest.keyClick(win.paper_combo, QtCore.Qt.Key_F1)
    said = popup.view.toPlainText()
    chk("F1 explains the page size, with default, value and option",
        popup.isVisible() and "Page size" in said and "--paper" in said
        and "Default" in said and " ".join(
            win.paper_combo.currentText().split()) in " ".join(said.split()))
    popup.close()
    # Shift+F1, then a click: explains the box and does not tick it.
    before = win.mono_cb.isChecked()
    helper.ask()
    QtTest.QTest.mouseClick(win.mono_cb, QtCore.Qt.LeftButton)
    chk("'What is this?' and a click explains the box and leaves it alone",
        popup.isVisible() and "Black and white" in popup.view.toPlainText()
        and win.mono_cb.isChecked() == before and not helper.asking
        and QtWidgets.QApplication.overrideCursor() is None)
    popup.close()
    QtTest.QTest.mouseClick(win.mono_cb, QtCore.Qt.LeftButton, pos=QtCore.QPoint(
        8, win.mono_cb.height() // 2))
    chk("the next click works as always", win.mono_cb.isChecked() != before
        and not popup.isVisible())
    helper.ask()
    QtTest.QTest.keyClick(win.mono_cb, QtCore.Qt.Key_Escape)
    chk("Escape leaves it", not helper.asking)
    # Right-click, on a box and on a number with a text field inside.
    for widget, word in ((win.mono_cb, "Black and white"),
                         (win.margin_spin, "Margin")):
        spot = QtCore.QPoint(5, 5)
        app.sendEvent(widget, QtGui.QContextMenuEvent(
            QtGui.QContextMenuEvent.Mouse, spot, widget.mapToGlobal(spot)))
        menu = QtWidgets.QApplication.activePopupWidget()
        entry = [a for a in menu.actions() if a.text() == "What is this?"] \
            if menu else []
        if entry:
            entry[0].trigger()
            menu.close()
        chk("right-click on %s offers its explanation" % word,
            bool(entry) and word in popup.view.toPlainText())
        popup.close()
    label = [x for x in win.findChildren(QtWidgets.QLabel)
             if x.buddy() is win.margin_spin]
    chk("the name in front of a field works, too",
        bool(label) and helper.show_for(label[0])
        and "Margin" in popup.view.toPlainText())
    win.close()
    app.processEvents()


def _change(widget):
    """Move a control to another value; ``None`` if it cannot be moved."""
    if isinstance(widget, QtWidgets.QComboBox):
        if widget.count() < 2:
            return None
        widget.setCurrentIndex((widget.currentIndex() + 1) % widget.count())
    elif isinstance(widget, QtWidgets.QAbstractButton):
        widget.setChecked(not widget.isChecked())
    elif isinstance(widget, QtWidgets.QLineEdit):
        widget.setText("deu" if "lang" in (widget.toolTip() or "")
                       else "x1.pc3")
    elif isinstance(widget, QtWidgets.QDoubleSpinBox):
        widget.setValue(widget.value() + 2 * widget.singleStep())
    else:
        widget.setValue(widget.value() + 1 if widget.value()
                        < widget.maximum() else widget.value() - 1)
    return True


def check_controls_reach_the_engine(win) -> None:
    """Move every control and look at what the ENGINE then holds.

    The check this replaces looked for the flag's name in the source text.
    It passed 0.5.2 with two controls that were never put on the window, one
    that accepted only values the engine refuses, and one that was replaced
    by another control of the same name.

    Here each control is moved on its own.  The command line the window
    shows is then given to the engine's own parser, and both routes must end
    in the same page options and the same backend settings.
    """
    import shlex

    #: Controls that steer the window or the end of a run, not the engine.
    window_only = {"backend_combo", "acadworkers_spin",
                   "secondtry_cb", "archive_cb", "archive_fmt",
                   "bookmark_combo", "jobs_spin", "core_pct_spin",
                   "accscript_edit", "preset_combo", "oda_edit"}
    off_window = [n for n, w in win._remembered() if w.window() is not win]
    chk("every control is on the window %s" % (off_window or ""),
        not off_window)

    def state_from_window():
        win._apply_engine_settings()
        return win._spec(), engine.backend_settings()

    def state_from_command():
        words = shlex.split(win.command_view.toPlainText(), posix=True)[2:]
        args = engine.build_parser().parse_args(words)
        error = engine.apply_args(args)
        assert error is None, error
        return engine.spec_from_args(args), engine.backend_settings()

    names = [n for n, _w in win._remembered() if n not in window_only]
    silent, different = [], []
    for name in names:
        widget = getattr(win, name)
        before_text = win.command_view.toPlainText()
        if not widget.isEnabled() or _change(widget) is None:
            continue
        win._update_command()
        if win.command_view.toPlainText() == before_text:
            silent.append(name)
        try:
            theirs = state_from_command()
        except (SystemExit, AssertionError) as exc:
            different.append("%s: refused (%s)" % (name, exc))
            continue
        ours = state_from_window()
        if ours != theirs:
            different.append(name)
    for line in different:
        print("     window and command line disagree after: %s" % line)
    chk("moving any control changes the command (%d moved) %s"
        % (len(names), silent or ""), not silent)
    chk("window and command line give the engine the same settings",
        not different)


def check_memory_and_new_set(app) -> None:
    """Folders and options come back; a new set starts clean."""
    root = Path(_SETTINGS)
    src, out = root / "drawings", root / "pdf"
    src.mkdir(exist_ok=True)
    shutil.copy("dwg_samples/v.dwg", src / "v.dwg")
    first = gui.MainWindow()
    first.new_set()                  # an earlier window may have saved some
    first._append_input(str(src))
    first.out_edit.setText(str(out))
    first.paper_combo.setCurrentIndex(first.paper_combo.findData("ANSI_E"))
    first.jobs_spin.setValue(3)
    first._note_folder("source", str(src))
    first.close()
    app.processEvents()

    second = gui.MainWindow()
    chk("the source folder is remembered",
        [str(p) for p in second._input_paths()] == [str(src)])
    chk("the target folder is remembered", second.out_edit.text() == str(out))
    chk("the options are remembered",
        second.paper_combo.currentData() == "ANSI_E"
        and second.jobs_spin.value() == 3)
    chk("the file dialogs open where they were last used",
        second._last_folder("source") == str(src))
    second._add_row({"source": "a.dwg", "status": "ok"})
    second.new_set()
    chk("a new set starts empty",
        second.in_list.count() == 0 and second.out_edit.text() == ""
        and second.table.rowCount() == 0 and not second._sources)
    chk("a new set keeps the options",
        second.paper_combo.currentData() == "ANSI_E")
    second.close()
    Path(os.environ["DWG2PDF_SETTINGS"]).write_text("[options]\njobs_spin=x\n")
    third = gui.MainWindow()
    chk("a damaged settings file does not stop the window",
        third.jobs_spin.value() >= 1)
    third.close()
    os.unlink(os.environ["DWG2PDF_SETTINGS"])


def check_skip_and_queue(app) -> None:
    """Drive a real run: watch the bars, press Skip, use the queue.

    The engines come from test_runner.py: a drawing with "hang" in its name
    never finishes, "slowonce" only hangs the first time.
    """
    import test_runner

    folder = test_runner.setup()
    src = folder / "in"
    src.mkdir()
    for name in ("hang-a", "slowonce-b", "work-c", "work-d", "work-e"):
        (src / (name + ".dwg")).write_bytes(b"AC1015")
    win = gui.MainWindow()
    win.new_set()
    win.resize(1200, 900)
    win.show()
    win.archive_cb.setChecked(False)
    win.secondtry_cb.setChecked(False)
    win.ocr_combo.setCurrentIndex(win.ocr_combo.findData("off"))
    win.jobs_spin.setValue(3)
    win._append_input(str(src))
    win.out_edit.setText(str(folder / "out"))
    real = engine.select_backend_chain
    engine.select_backend_chain = \
        lambda *a, **k: [engine.BACKENDS_BY_NAME["first"]]

    def wait(until, seconds=20.0) -> bool:
        end = time.time() + seconds
        while time.time() < end:
            app.processEvents()
            if until():
                return True
            time.sleep(0.01)
        return False

    def line(part):
        return next((v for k, v in win.active.lines.items() if part in k),
                    None)
    try:
        win.start_run()
        chk("each running file has its own line",
            wait(lambda: line("hang-a") and line("slowonce-b")))
        chk("its bar follows the stages",
            wait(lambda: line("hang-a")["bar"].value() == 50))
        wait(lambda: win.table.rowCount() == 3)
        app.processEvents()
        win.grab().save("gui_converting.png")
        chk("the settings are locked, the number at once is not",
            not win.paper_combo.isEnabled() and win.jobs_spin.isEnabled()
            and win.jobs_spin.lineEdit().isEnabled())
        chk("the other files are not held up", win.table.rowCount() == 3)
        line("hang-a")["button"].click()
        line("slowonce-b")["button"].click()
        chk("Skip ends the run of a hanging file",
            wait(lambda: win._thread is None))
        chk("skipped files are on the Set aside tab",
            len(win.aside.sources()) == 2
            and win.lower_tabs.currentWidget() is win.aside
            and "(2)" in win.lower_tabs.tabText(
                win.lower_tabs.indexOf(win.aside)))
        chk("the settings are open again", win.paper_combo.isEnabled())
        win.grab().save("gui_set_aside.png")
        win.aside.table.selectRow([
            "slowonce" in s for s in win.aside.sources()].index(True))
        win.aside.now_btn.click()
        chk("'Try selected now' converts it",
            wait(lambda: win._thread is None and win.aside.table.rowCount()
                 == 1) and (folder / "out" / "slowonce-b.pdf").is_file())
        win.aside.table.selectRow(0)
        win.aside.drop_btn.click()
        chk("'Remove selected' takes a file off the list",
            win.aside.table.rowCount() == 0)
        win.start_run()
        wait(lambda: line("hang-a"))
        win.cancel_btn.click()
        chk("Cancel ends the run at once", wait(
            lambda: win._thread is None, 6))
        # And straight on to another folder in the same window.
        other = folder / "in2"
        other.mkdir()
        (other / "work-z.dwg").write_bytes(b"AC1015")
        win.new_set()
        win._append_input(str(other))
        win.out_edit.setText(str(folder / "out2"))
        win.archive_cb.setChecked(False)
        win.start_run()
        chk("a second set converts without a restart",
            wait(lambda: win._thread is None and win.table.rowCount() == 1)
            and (folder / "out2" / "work-z.pdf").is_file())
    finally:
        engine.select_backend_chain = real
        os.environ.pop("DWG2PDF_PLUGIN", None)
        if win._worker is not None:
            win._worker.cancel()
            wait(lambda: win._thread is None, 10)
        win.close()


def run_test() -> int:
    """Build the window, drive it, and verify a real conversion."""
    _ensure_fixtures()
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    gui.apply_theme(app, dark=False)
    w = gui.MainWindow()
    w.resize(1200, 900)
    w.show()
    app.processEvents()

    print("GUI FUNCTIONAL TEST")
    chk("window builds", w.isVisible())
    chk("five settings tabs", w.tabs.count() == 5)
    chk("tab names as designed",
        [w.tabs.tabText(i) for i in range(5)] ==
        ["Files && Output", "Engine", "Page Setup", "Performance", "Finish"])

    # -- parallelism resolution --------------------------------------
    chk("cores mode resolves", gui.resolve_worker_count("cores", 75, 4) >= 1)
    chk("jobs mode honours the number",
        gui.resolve_worker_count("jobs", 75, 3) == 3)
    chk("serial mode is one worker",
        gui.resolve_worker_count("serial", 75, 8) == 1)
    chk("worker cap enforced",
        gui.resolve_worker_count("jobs", 100, 999) == gui.WORKER_CAP)

    # -- TrueView must be gone ---------------------------------------
    combo = [w.backend_combo.itemData(i)
             for i in range(w.backend_combo.count())]
    chk("TrueView not selectable", "trueview" not in combo)
    chk("probe marks TrueView disabled",
        "DISABLED" in w.backend_view.toPlainText())
    strategies = [w.strategy_combo.itemData(i)
                  for i in range(w.strategy_combo.count())]
    chk("AutoCAD-only strategy offered", "autocad-only" in strategies)
    chk("no-AutoCAD strategy offered", "no-autocad" in strategies)
    chk("all five strategies offered", len(strategies) == 5)

    # -- page setup ---------------------------------------------------
    papers = [w.paper_combo.itemData(i)
              for i in range(w.paper_combo.count())]
    chk("AUTO paper detection is the default", papers[0] == "AUTO")
    chk("FIT still offered", "FIT" in papers)
    layouts = [w.layouts_combo.itemData(i)
               for i in range(w.layouts_combo.count())]
    chk("layouts AUTO is the default", layouts[0] == "auto")
    chk("all four layout modes offered", len(layouts) == 4)
    chk("AutoCAD script override field present",
        hasattr(w, "accscript_edit"))
    chk("AutoCAD language field present", hasattr(w, "acclang_edit"))
    chk("AutoCAD plotter (.pc3) field present", hasattr(w, "pc3_edit"))
    unit_vals = [w.units_combo.itemData(i)
                 for i in range(w.units_combo.count())]
    chk("drawing-units control present, auto by default",
        unit_vals[0] == "auto" and "inch" in unit_vals)

    # -- multi-directory input + structure preview --------------------
    w._append_input(str(Path("dwg_samples").resolve()))
    w._append_input(str(Path("test_drawings").resolve()))
    w.out_edit.setText(str(Path("gui_out2").resolve()))
    w.scan_inputs()
    app.processEvents()
    print("  found:", w.found_label.text())
    chk("two folders scanned into 8 drawings",
        "8 file(s)" in w.found_label.text())
    chk("image checkbox present and on by default (0.6.0)",
        hasattr(w, "images_cb") and w.images_cb.isChecked())
    w.images_cb.setChecked(False)
    w.scan_inputs()
    chk("no image count shown while images are off",
        "image(s)" not in w.found_label.text())
    chk("input list shows both folders", w.in_list.count() == 2)
    chk("output preview populated", "->" in w.preview_view.toPlainText())

    mirrored = w.preview_view.toPlainText()
    w.rb_flat.setChecked(True)
    app.processEvents()
    chk("flatten changes the preview",
        w.preview_view.toPlainText() != mirrored)
    w.rb_mirror.setChecked(True)
    app.processEvents()

    # -- detachable log ----------------------------------------------
    w.open_log_window()
    app.processEvents()
    chk("log opens in its own window",
        w._log_window is not None and w._log_window.isVisible())
    w._log("shared-buffer probe line")
    app.processEvents()
    chk("detached log shares the buffer",
        "shared-buffer probe line" in w._log_window.view.toPlainText())

    # -- equivalent command ------------------------------------------
    w.trim_cb.setChecked(True)
    w.paper_combo.setCurrentIndex(0)
    app.processEvents()
    cmd = w.command_view.toPlainText()
    chk("command shows --trim-outliers", "--trim-outliers" in cmd)
    chk("AUTO is the default, so the command does not repeat it",
        "--paper" not in cmd and w._spec().paper == "AUTO")
    chk("layouts auto is implicit (not in the command)",
        "--layouts" not in cmd)
    chk("command shows --workers", "--workers" in cmd)
    chk("command lists both input folders",
        cmd.count("dwg_samples") == 1 and cmd.count("test_drawings") == 1)

    # -- archive naming -----------------------------------------------
    # -- merge bookmarks ----------------------------------------------
    bm = [w.bookmark_combo.itemData(i)
          for i in range(w.bookmark_combo.count())]
    chk("bookmark modes offered, tree by default",
        bm == ["tree", "flat", "none"])
    chk("bookmark control disabled until merging is on",
        not w.bookmark_combo.isEnabled())
    w.merge_cb.setChecked(True)
    app.processEvents()
    chk("bookmark control enabled with merging on",
        w.bookmark_combo.isEnabled())
    chk("tree is the engine default, so not in the command",
        "--merge-bookmarks" not in w.command_view.toPlainText())
    w.bookmark_combo.setCurrentIndex(1)          # flat
    app.processEvents()
    chk("a non-default bookmark mode reaches the command",
        "--merge-bookmarks flat" in w.command_view.toPlainText())
    w.merge_cb.setChecked(False)
    app.processEvents()

    chk("archive name carries both revisions",
        ("v" + engine.__revision__) in w.archive_edit.text()
        and ("gui" + gui.__revision__) in w.archive_edit.text())
    chk("archive defaults to 7z", w.archive_edit.text().endswith(".7z"))

    w.grab().save("gui2_light.png")
    w.set_theme(True)
    app.processEvents()
    w.grab().save("gui2_dark.png")
    w.set_theme(False)
    app.processEvents()

    # -- a real parallel conversion, then packaging -------------------
    shutil.rmtree("gui_out2", ignore_errors=True)
    for stale in Path(".").glob("gui_archive_test.*"):
        stale.unlink()
    w.par_combo.setCurrentIndex(1)       # fixed job count
    w.jobs_spin.setValue(3)
    w.skip_cb.setChecked(False)
    w.archive_cb.setChecked(True)
    w.archive_edit.setText(str(Path("gui_archive_test.7z").resolve()))
    app.processEvents()

    w.start_run()
    deadline = time.time() + 300
    while w._thread is not None and time.time() < deadline:
        app.processEvents()
        time.sleep(0.05)
    app.processEvents()

    statuses = [w.table.item(r, 1).text() for r in range(w.table.rowCount())]
    print("  statuses:", statuses)
    if "failed" in statuses:
        for r in range(w.table.rowCount()):
            if w.table.item(r, 1).text() == "failed":
                print("     failure:", w.table.item(r, 0).text(),
                      "->", w.table.item(r, 4).text()[:160])

    # The 5 DWG fixtures need a DWG decoder; the 3 generated DXF ones do not.
    # On a host with no decoder the DWG rows legitimately fail, so assert what
    # this host can actually prove and SKIP the rest, loudly.
    if dwg_backend_available():
        # Three of the samples hold a 3-D solid, regions and a tolerance
        # frame, which cannot be drawn without AutoCAD.
        chk("parallel run converted 8 of 8, 3 of them incomplete",
            statuses.count("ok") == 5 and statuses.count("partial") == 3)
        chk("progress bar completed", w.progress.value() == 8)
        chk("8 PDFs on disk",
            len(list(Path("gui_out2").rglob("*.pdf"))) == 8)
    else:
        why = "no DWG decoder on this host (vendor/ ships win64 binaries)"
        chk("every DXF fixture converted", statuses.count("ok") >= 3)
        chk("progress bar completed", w.progress.value() == 8)
        skip("parallel run converted 8 of 8", why)
        skip("8 PDFs on disk", why)
    chk("manifest written", Path("gui_out2/manifest.csv").is_file())
    # Two input roots, so their common parent is the mirror root: the tree
    # becomes gui_out2/<folder name>/...  A single root would give
    # gui_out2/sub directly.  Assert the real shape, not a guess at it.
    if dwg_backend_available():
        chk("source structure mirrored under each root",
            Path("gui_out2/dwg_samples").is_dir()
            and Path("gui_out2/test_drawings/sub").is_dir())
    else:
        # Nothing under dwg_samples converted, so no mirror directory is
        # created for it.  The DXF half still proves the mirroring logic.
        chk("source structure mirrored under each root",
            Path("gui_out2/test_drawings/sub").is_dir())
    archive = Path("gui_archive_test.7z")
    chk("7z archive created",
        archive.is_file() and archive.stat().st_size > 1000)
    chk("worker thread cleaned up", w._thread is None)
    check_engine_fix_coverage()
    check_cli_gui_parity()
    check_setting_keys_cover_gui()
    check_new_controls_present()
    probe = gui.MainWindow()
    check_controls_reach_the_engine(probe)
    probe.deleteLater()
    check_pop_up_help(app)
    check_memory_and_new_set(app)
    check_skip_and_queue(app)
    check_log_noise_is_filtered()
    w.grab().save("gui2_results.png")

    print("\n  %d passed, %d failed, %d skipped"
          % (RESULTS["pass"], RESULTS["fail"], RESULTS["skip"]))
    return 0 if RESULTS["fail"] == 0 else 1


# %% Entry point
if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    # os._exit, not sys.exit: PySide6 running offscreen segfaults in its own
    # teardown AFTER run_test() has printed its summary, which turns a green
    # suite into exit 139 and makes the exit code useless for gating a
    # release.  The verdict is already computed; leave before Qt unwinds.
    _code = run_test()
    if not _code:
        clean_up()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_code)
