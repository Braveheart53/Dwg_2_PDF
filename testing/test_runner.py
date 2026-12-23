#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Checks for running, stopping and retrying conversions (dwg2pdf 0.6.0).

The engines here misbehave on purpose, controlled by the drawing's name:
they hang, crash, fail, or give an incomplete page.  They run in real worker
processes, exactly as the real ones do.
"""
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %% Imports
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

from where import ROOT, WORK, clean_up    # noqa: E402,F401  (first: sets the paths)
import dwg2pdf as engine
import dwg2pdf_runner as runner

RESULTS = {"pass": 0, "fail": 0, "skip": 0}

PLUGIN = '''
import os, subprocess, sys, time
from pathlib import Path
import dwg2pdf as e
import dwg2pdf_render as render

def page(path, text):
    import pymupdf
    d = pymupdf.open(); p = d.new_page(); p.insert_text((50, 50), text)
    d.save(path); d.close()

main_put = getattr(sys.modules["__main__"], "_put_in_place", None)

class First(e.Backend):
    name, rank, reads_dwg, parallel_safe = "first", 1, True, True
    @classmethod
    def available(cls): return True
    def _convert_impl(self, source, out, spec):
        n = source.stem
        self.tell("drawing", 0.5)
        if "hang" in n:
            # With a helper program, to see whether that is stopped as well.
            child = subprocess.Popen([sys.executable, "-c",
                                      "import time; time.sleep(600)"])
            Path(os.environ["D2P_TEST_DIR"], n + ".pid").write_text(
                "%d %d" % (os.getpid(), child.pid))
            time.sleep(600)
        if "slowonce" in n:
            mark = Path(os.environ["D2P_TEST_DIR"], n + ".seen")
            if not mark.exists():
                mark.write_text("x"); time.sleep(600)
        if "crash" in n: os._exit(3)
        if "fail" in n or "third" in n: raise RuntimeError("cannot read it")
        if "work" in n: time.sleep(0.4)
        if "partial" in n:
            self.report = render.RenderReport(problems=["a view is missing"])
        if n.startswith("many"):
            # Five pages, each of which takes a while to move into place.
            main, wait = sys.modules["__main__"], main_put
            def slowly(made, target):
                time.sleep(0.12)
                return wait(made, target)
            main._put_in_place = slowly
            made = [out / ("%s__L%d.pdf" % (n, k)) for k in range(5)]
            for path in made:
                page(path, "many")
            return made, 5
        out = out / (n + ("__Layout1" if "partial" in n else "") + ".pdf")
        page(out, "first"); return [out], 1

class Second(First):
    name, rank = "second", 2
    def _convert_impl(self, source, out, spec):
        n = source.stem
        if "hang" in n or "fail" in n or "third" in n or "partial" in n:
            raise RuntimeError("second cannot either")
        page(out / (n + ".pdf"), "second"); return [out / (n + ".pdf")], 1

class Last(First):
    name, rank, parallel_safe = "last", 3, False
    def _convert_impl(self, source, out, spec):
        n = source.stem
        if "hang" in n: time.sleep(600)
        if "fail" in n or "keep" in n: raise RuntimeError("last cannot either")
        page(out / (n + ".pdf"), "last"); return [out / (n + ".pdf")], 1

for c in (First, Second, Last): e.BACKENDS_BY_NAME[c.name] = c
'''


def chk(label: str, cond: bool) -> None:
    """Record and print one assertion."""
    print(("  PASS  " if cond else "  FAIL  ") + label)
    RESULTS["pass" if cond else "fail"] += 1


def alive(pid: int) -> bool:
    """Whether a process still runs (a zombie does not)."""
    import psutil
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def setup():
    """Install the engines here and in every worker."""
    folder = Path(tempfile.mkdtemp(prefix="d2p_runner_"))
    plugin = folder / "plugin.py"
    plugin.write_text(PLUGIN)
    os.environ["DWG2PDF_PLUGIN"] = str(plugin)
    os.environ["D2P_TEST_DIR"] = str(folder)
    exec(compile(PLUGIN, str(plugin), "exec"), {"__name__": "plugin"})
    return folder


def batch(names, engines=("first", "second", "last"), **kw):
    """Convert made-up drawings.  Returns rows by name, events, folder."""
    root = Path(tempfile.mkdtemp(prefix="d2p_batch_"))
    sources = []
    for name in names:
        path = root / "in" / (name + ".dwg")
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"AC1015")
        sources.append(path)
    seen = []
    hook = kw.pop("on_event", None)

    def events(event):
        seen.append(event)
        if hook:
            hook(event)
    kw.setdefault("workers", 2)
    kw.setdefault("timeout", 60)
    rows = engine.run_batch(
        sources, root / "in", root / "out",
        [engine.BACKENDS_BY_NAME[n] for n in engines],
        engine.PageSpec(ocr="off"), events=events, **kw)
    return {Path(r["source"]).stem: r for r in rows}, seen, root


# %% Tests
def test_passes() -> None:
    """The order of the engines, and what each pass may do at once."""
    chain = [engine.BACKENDS_BY_NAME[n] for n in (
        "libredwg+ezdxf", "ezdwg+ezdxf", "accoreconsole", "acad-com")]
    got = [(p.engines, p.workers) for p in runner.plan_passes(chain, 6, 2)]
    chk("free engines first, then the core console, then AutoCAD",
        got == [(["libredwg+ezdxf", "ezdwg+ezdxf"], 6),
                (["accoreconsole"], 2), (["acad-com"], 1)])


def test_fallback() -> None:
    """Each drawing ends with the engine that can do it."""
    rows, events, root = batch(["a", "b", "third", "fail", "partial",
                                "partial-keep"])
    chk("easy drawings use the first engine",
        rows["a"]["backend"] == rows["b"]["backend"] == "first")
    chk("a drawing only the last engine reads gets there",
        rows["third"]["status"] == "ok" and rows["third"]["backend"] == "last")
    chk("a drawing nobody reads fails, with every reason",
        rows["fail"]["status"] == "failed"
        and all(w in rows["fail"]["message"] for w in
                ("cannot read it", "second cannot", "last cannot")))
    out = root / "out"
    chk("an incomplete page is replaced by a complete one",
        rows["partial"]["status"] == "ok"
        and not (out / "partial__Layout1.pdf").exists()
        and (out / "partial.pdf").exists())
    chk("and kept when nothing better comes",
        rows["partial-keep"]["status"] == "partial"
        and (out / "partial-keep__Layout1.pdf").exists())
    passes = [e["label"] for e in events if e["kind"] == "pass"]
    chk("two passes ran (%s)" % passes, passes == ["without AutoCAD", "last"])
    chk("no worker folder or half-written file is left",
        not list(out.rglob("*.part")))


def test_crash() -> None:
    """A crash costs one engine on one drawing."""
    rows, _, _ = batch(["a", "crash", "b", "c"])
    chk("the crashed drawing goes to the next engine",
        rows["crash"]["status"] == "ok"
        and rows["crash"]["backend"] == "second")
    chk("the others are not affected",
        all(rows[n]["status"] == "ok" for n in "abc"))


def test_time_limit(folder) -> None:
    """The limit stops work inside Python and the programs it started."""
    began = time.monotonic()
    rows, events, _ = batch(["hang", "a"], engines=("first",), timeout=1.5,
                            retry_set_aside=False)
    took = time.monotonic() - began
    chk("a hanging drawing is stopped (%.1f s in all)" % took, took < 15)
    chk("it is set aside, not failed", rows["hang"]["status"] == "set-aside"
        and "limit" in rows["hang"]["message"])
    pids = [int(p) for p in (folder / "hang.pid").read_text().split()]
    chk("the worker and its helper program are gone",
        not any(alive(p) for p in pids))
    rows, events, _ = batch(["slowonce"], engines=("first",), timeout=2)
    chk("a drawing that ran out of time gets a second try",
        rows["slowonce"]["status"] == "ok"
        and any(e["kind"] == "retrying" for e in events))


def test_skip(folder) -> None:
    """Skip stops one file at once; the rest carry on."""
    control = runner.BatchControl()
    order = []

    def react(event):
        if event["kind"] == "started" and "hang" in event["source"]:
            threading.Timer(0.8, control.skip, [event["source"]]).start()
        if event["kind"] in ("set-aside", "finished"):
            order.append((event["kind"], Path(event["source"]).stem))
    began = time.monotonic()
    rows, events, root = batch(
        ["hang2", "a", "b", "c"], engines=("first",), control=control,
        on_event=react, retry_set_aside=False)
    took = time.monotonic() - began
    chk("Skip ends a hanging drawing (%.1f s in all)" % took, took < 15)
    chk("it is listed as set aside", ("set-aside", "hang2") in order
        and rows["hang2"]["status"] == "set-aside")
    chk("the others are converted",
        all(rows[n]["status"] == "ok" for n in "abc"))
    listed = root / "out" / runner.SET_ASIDE_FILE
    chk("the list of unfinished drawings is written and reads back",
        [p.stem for p in runner.read_list(listed)] == ["hang2"])
    engine.run_batch(
        [root / "in" / "a.dwg"], root / "in", root / "out",
        [engine.BACKENDS_BY_NAME["first"]], engine.PageSpec(ocr="off"),
        workers=1)
    chk("a run with nothing left removes the list", not listed.exists())

    # Skipped while still waiting, then retried after the others.
    control = runner.BatchControl()
    order.clear()
    names = ["work%d" % i for i in range(6)]
    state = {"done": False}

    def skip_last(event):
        react(event)
        if event["kind"] == "started" and not state["done"]:
            state["done"] = True
            control.skip(event["source"].replace("work0", "work1"))
    rows, events, _ = batch(names, engines=("first",), control=control,
                            on_event=skip_last, workers=1)
    kinds = [k for k in order if k[1] == "work1"]
    chk("a skipped file is tried again after all others",
        kinds == [("set-aside", "work1"), ("finished", "work1")]
        and order[-1] == ("finished", "work1")
        and rows["work1"]["status"] == "ok")


def test_control() -> None:
    """Cancel, retry at once, forget, and the number at once."""
    control = runner.BatchControl()
    count = [0]

    def stop_after_three(event):
        count[0] += event["kind"] == "finished"
        if count[0] == 3:
            control.cancel()
    names = ["work%02d" % i for i in range(20)]
    rows, _, root = batch(names, engines=("first",), control=control,
                          on_event=stop_after_three)
    chk("Cancel stops the run (%d of 20 finished)" % len(rows),
        3 <= len(rows) <= 5)
    chk("finished work is returned and on disk",
        all(r["status"] == "ok" and Path(r["outputs"]).is_file()
            for r in rows.values()))
    chk("nothing exists for drawings that did not finish",
        len(list((root / "out").rglob("*.pdf"))) == len(rows))

    # Stopped at any moment, a drawing has all of its pages or none.
    halves, told = [], []
    for delay in (0.0, 0.05, 0.15, 0.3, 0.45, 0.6):
        control = runner.BatchControl()

        def skip_soon(event, wait=delay, control=control):
            if event["kind"] == "stage" and event["text"] == "drawing":
                threading.Timer(wait, control.skip, [event["source"]]).start()
        rows, _, root = batch(["many1", "many2"], engines=("first",),
                              control=control, on_event=skip_soon,
                              retry_set_aside=False)
        for name, row in rows.items():
            there = len(list((root / "out").rglob(name + "__*.pdf")))
            halves.append(there)
            told.append((row["status"] == "ok") == (there == 5))
    chk("Skip leaves five pages or none (%s)" % halves,
        set(halves) <= {0, 5} and all(told))
    halves, told = [], []
    for delay in (0.0, 0.1, 0.25, 0.4, 0.55):
        control = runner.BatchControl()

        def cancel_soon(event, wait=delay, control=control):
            if event["kind"] == "stage" and event["text"] == "drawing":
                threading.Timer(wait, control.cancel).start()
        rows, _, root = batch(["many1", "many2", "many3"], engines=("first",),
                              control=control, on_event=cancel_soon)
        for name in ("many1", "many2", "many3"):
            there = len(list((root / "out").rglob(name + "__*.pdf")))
            halves.append(there)
            told.append((name in rows) == (there == 5))
    chk("and so does Cancel (%s)" % halves,
        set(halves) <= {0, 5} and all(told))

    control = runner.BatchControl()

    def forget(event):
        if event["kind"] == "started" and "hang" in event["source"]:
            control.skip(event["source"])
        if event["kind"] == "set-aside":
            control.forget(event["source"])
    rows, events, _ = batch(["hang3", "a"], engines=("first",),
                            control=control, on_event=forget)
    chk("a forgotten file is not tried again",
        rows["hang3"]["status"] == "set-aside"
        and sum(e["kind"] == "started" and "hang3" in e["source"]
                for e in events) == 1)

    control = runner.BatchControl()
    running, most = set(), [0, 0]

    def count_running(event):
        name = event.get("source")
        if event["kind"] == "started":
            running.add(name)
        if event["kind"] == "finished":
            running.discard(name)
            most[1] += 1
            if most[1] == 3:
                control.set_workers(4)
        if most[1] < 3:
            most[0] = max(most[0], len(running))
        else:
            most.append(len(running))
    batch(["work%02d" % i for i in range(24)], engines=("first",), workers=1,
          control=control, on_event=count_running)
    chk("one at a time means one at a time", most[0] == 1)
    chk("the number can be raised while running (up to %d)" % max(most[2:]),
        max(most[2:]) == 4)


def test_messages() -> None:
    """Stages and log lines arrive from the worker."""
    import logging
    lines = []

    class Keep(logging.Handler):
        def emit(self, record):
            lines.append(record.getMessage())
    logger = logging.getLogger()
    keep, level = Keep(), logger.level
    logger.addHandler(keep)
    logger.setLevel(logging.DEBUG)
    old = dict(engine._LOG_SETTINGS)
    engine._LOG_SETTINGS["level"] = logging.DEBUG
    try:
        _rows, events, _ = batch(["work"], engines=("first",), workers=1)
    finally:
        logger.removeHandler(keep)
        logger.setLevel(level)
        engine._LOG_SETTINGS.update(old)
    chk("the progress bar gets stages with fractions",
        any(e["kind"] == "stage" and e["text"] == "drawing"
            and e["fraction"] == 0.5 for e in events))
    chk("a worker's log lines reach the parent's log",
        any("starting work.dwg with first" in x for x in lines))


def test_locked() -> None:
    """A PDF that is open elsewhere does not cost the new one."""
    folder = Path(tempfile.mkdtemp())
    made, target = folder / "new", folder / "sheet.pdf"
    made.write_bytes(b"new")
    target.write_bytes(b"old")
    real, waits = os.replace, []

    def locked(_a, _b):
        raise PermissionError("in use")
    runner.os.replace, sleep = locked, runner.time.sleep
    runner.time.sleep = waits.append
    try:
        got = runner._put_in_place(made, target)
    finally:
        runner.os.replace, runner.time.sleep = real, sleep
    chk("saved next to the locked file as %r" % got.name,
        got != target and got.read_bytes() == b"new"
        and target.read_bytes() == b"old" and sum(waits) > 3)
    chk("and into place when it is free",
        runner._put_in_place(made, target) == target
        and target.read_bytes() == b"new")


def test_ctrl_c() -> None:
    """Ctrl+C on the command line: a manifest, whole pages, no traceback."""
    import csv
    import shutil
    import signal
    import subprocess

    if os.name == "nt":
        RESULTS["skip"] += 1
        print("  SKIP  Ctrl+C (cannot be sent to one program on Windows)")
        return
    root = Path(tempfile.mkdtemp(prefix="d2p_ctrl_c_"))
    (root / "in").mkdir()
    for k in range(30):
        shutil.copy(ROOT / "testing" / "dwg_samples" / "v.dwg",
                    root / "in" / ("sheet%02d.dwg" % k))
    env = {k: v for k, v in os.environ.items() if k != "DWG2PDF_PLUGIN"}
    run = subprocess.Popen(
        [sys.executable, str(ROOT / "dwg2pdf.py"), str(root / "in"), "--out",
         str(root / "out"), "--workers", "2"], stderr=subprocess.PIPE,
        text=True, env=env)
    said = []
    for line in run.stderr:
        said.append(line)
        if "[3/30]" in line:
            run.send_signal(signal.SIGINT)
    code, said = run.wait(timeout=60), "".join(said)
    pdfs = list((root / "out").glob("*.pdf"))
    listed = root / "out" / "manifest.csv"
    with open(listed, encoding="utf-8") if listed.is_file() else open(
            os.devnull) as handle:
        rows = list(csv.DictReader(handle))
    chk("Ctrl+C stops the run early (%d of 30, code %s)" % (len(rows), code),
        code == 130 and 3 <= len(rows) < 30)
    chk("the manifest names exactly the PDFs that are there",
        len(rows) == len(pdfs) and all(r["status"] == "ok" for r in rows))
    chk("without a traceback, and with advice how to go on",
        "Traceback" not in said and "--skip-existing goes on" in said)


def main() -> int:
    """Run every check."""
    folder = setup()
    for test in (test_passes, test_fallback, test_crash,
                 lambda: test_time_limit(folder), lambda: test_skip(folder),
                 test_control, test_messages, test_locked, test_ctrl_c):
        try:
            test()
        except Exception as exc:                # noqa: BLE001
            import traceback
            traceback.print_exc()
            chk("ran to its end (%s)" % exc, False)
    print("\n  %(pass)d passed, %(fail)d failed, %(skip)d skipped" % RESULTS)
    return 1 if RESULTS["fail"] else 0


if __name__ == "__main__":
    _code = main()
    if not _code:
        clean_up()
    sys.exit(_code)
