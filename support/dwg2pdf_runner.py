#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Runs many conversions at once, and can stop any one of them.

Why not ``concurrent.futures``
------------------------------
A process pool cannot stop a task that has started.  It can only wait for it,
or break the whole pool.  So a drawing that took forever could not be skipped,
and ``--timeout`` had no effect on work done inside Python.

Here every worker is a Python process of its own, started like any other
program and talked to over its standard input and output.  Stopping a file
means stopping its process, together with every helper it started, and
starting a fresh one in its place.  The other files do not notice.

::

    this process                          worker process (one per file)
    ------------                          -----------------------------
    job  ------------- stdin -----------> convert into a private folder
    progress, log  <-- stdout ----------- stage and fraction
    result  <--------- stdout ----------- move finished PDFs into place

Order of work
-------------
The engines are tried in **passes**.  A pass takes every drawing that still
needs a result through one group of engines before the next group starts:

1.  everything that needs no AutoCAD, on all workers
2.  the AutoCAD core console, on a few workers
3.  the full AutoCAD, one drawing at a time

A drawing that was skipped, or ran past the time limit, is **set aside**.  When
all passes are through, the ones set aside go round once more with a longer
limit.  What is left after that is written to ``dwg2pdf_set_aside.txt`` in the
output folder, which ``--from-list`` reads back.

Nothing half-written
--------------------
A worker writes into a folder of its own and moves the finished PDF into
place, so stopping it at any moment leaves either the old file or the new one.
"""
# ============================================================================
# %% Header Info
# ============================================================================
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %%% Revisions
# %%%% 0.1.2: Says why an existing PDF was made again.  Cancel, Skip and time
#             limits no longer fall between the pages of one drawing.
# %%%% 0.1.1: Shares idle cores out for text reading; moved to support/.
# %%%% 0.1.0: First version, with dwg2pdf 0.6.0.
# ============================================================================
# %% Imports
# ============================================================================
from __future__ import annotations

import collections
import dataclasses
import logging
import os
import pickle
import queue
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

__author__ = "William W. Wallace"
__revision__ = "0.1.2"

_LOG = logging.getLogger("dwg2pdf")

#: Name of the list of unfinished drawings, in the output folder.
SET_ASIDE_FILE = "dwg2pdf_set_aside.txt"

#: The second try of a drawing that was set aside gets this many times the
#: normal limit.
SECOND_TRY_FACTOR = 4.0
#: Seconds a worker may take to move finished pages before it can be stopped
#: all the same, for example when a network drive does not answer.
PLACING_PATIENCE = 30.0

#: A worker holding more memory than this is replaced after its drawing.
WORKER_MEMORY_MB = 1500

#: Libraries inside a worker use one thread; the drawings run in parallel.
#: Set in the environment BEFORE the worker starts, so the extra threads are
#: never created.
ONE_THREAD = {name: "1" for name in (
    "OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")}


# ============================================================================
# %% Messages between the two sides
# ============================================================================
def _send(stream, message) -> None:
    """One message: four bytes of length, then the pickled object."""
    data = pickle.dumps(message, protocol=4)
    stream.write(struct.pack("<I", len(data)) + data)
    stream.flush()


def _receive(stream):
    """The next message, or ``None`` at the end of the stream."""
    head = b""
    while len(head) < 4:
        part = stream.read(4 - len(head))
        if not part:
            return None
        head += part
    want, parts = struct.unpack("<I", head)[0], []
    while want:
        part = stream.read(min(want, 1 << 20))
        if not part:
            return None
        parts.append(part)
        want -= len(part)
    return pickle.loads(b"".join(parts))


# ============================================================================
# %% Worker side
# ============================================================================
def _put_in_place(made: Path, target: Path) -> Path:
    """Move a finished PDF to where it belongs.

    The old file may be open in a viewer, which on Windows locks it.  Wait a
    little; then save next to it rather than lose the work.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    beside = target.with_name(target.name + ".part")
    for wait in (0.0, 0.3, 0.7, 1.5, 3.0):
        time.sleep(wait)
        try:
            shutil.copyfile(made, beside)
            os.replace(beside, target)
            return target
        except PermissionError:
            continue
    beside.unlink(missing_ok=True)
    for number in range(1, 1000):
        other = target.with_name("%s (new %d)%s" % (
            target.stem, number, target.suffix))
        if not other.exists():
            shutil.copyfile(made, other)
            return other
    raise PermissionError("cannot write %s" % target)


def convert_in_private(engine, job: dict,
                       ask: Optional[Callable[[], bool]] = None) -> dict:
    """Convert one drawing in a folder of its own, then move the result.

    *ask* is called once before the first page is moved.  From the moment it
    returns ``True`` the parent leaves this process alone until all pages are
    in place, so a drawing never ends up with some of its pages only.
    """
    source, out_dir = Path(job["source"]), Path(job["out_dir"])
    again = None
    if job["skip_existing"]:
        again = engine.resume_state(source, out_dir, job["keep_old"])
        if again == "":
            return engine._convert_task(
                job["source"], job["out_dir"], job["engines"], job["spec"],
                job["timeout"], True, job["settings"], True)
    with tempfile.TemporaryDirectory(prefix="page_") as private:
        row = engine._convert_task(
            job["source"], private, job["engines"], job["spec"],
            job["timeout"], False, job["settings"])
        placed = []
        if row["outputs"] and ask is not None and not ask():
            raise InterruptedError("stopped before the pages were moved")
        for made in filter(None, row["outputs"].split(";")):
            target = out_dir / Path(made).name
            got = _put_in_place(Path(made), target)
            if got != target:
                row["notes"] = "; ".join(filter(None, (
                    row["notes"], "%s is open in another program; saved as %s"
                    % (target.name, got.name))))
            placed.append(str(got))
        row["outputs"] = ";".join(placed)
        if again and placed:
            left = [p.name for p in engine.existing_outputs(source, out_dir)
                    if str(p) not in placed]
            row["notes"] = "; ".join(filter(None, (
                row["notes"], "replaces a PDF: " + again,
                "from an earlier run and not replaced: " + ", ".join(left)
                if left else "")))
    return row


class _LogToParent(logging.Handler):
    """Hands every log line to the parent, which knows what to show."""

    def __init__(self, say: Callable) -> None:
        super().__init__(logging.DEBUG)
        self._say = say

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._say(("log", record.levelno, record.name,
                       record.getMessage()))
        except Exception:                       # noqa: BLE001
            pass


def worker_main() -> int:
    """Body of a worker process."""
    # Keep the real standard output for messages and send everything that a
    # library prints to standard error instead.
    channel = os.dup(1)
    os.dup2(2, 1)
    if os.name == "nt":
        import msvcrt

        msvcrt.setmode(channel, os.O_BINARY)
        msvcrt.setmode(0, os.O_BINARY)
    out = os.fdopen(channel, "wb", buffering=0)
    inp = sys.stdin.buffer
    lock = threading.Lock()

    def say(message) -> None:
        with lock:
            _send(out, message)

    # This file is in support/, the engine one folder up.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import dwg2pdf as engine

    if os.environ.get("DWG2PDF_PLUGIN"):
        # A Python file that adds engines; test_runner.py uses it.
        import runpy

        runpy.run_path(os.environ["DWG2PDF_PLUGIN"])

    root = logging.getLogger()
    root.handlers[:] = [_LogToParent(say)]
    last = [None, 0.0]

    def stage(text: str, fraction: float) -> None:
        now = time.monotonic()
        if text != last[0] or now - last[1] > 0.2:
            last[:] = text, now
            say(("stage", text, float(fraction)))

    engine.STAGE_HOOK = stage
    engine.HELPER_HOOK = lambda pid: say(("helper", int(pid)))
    say(("ready", os.getpid()))

    def ask() -> bool:
        say(("placing",))
        return _receive(inp) == "go"
    while True:
        job = _receive(inp)
        if job is None:
            break
        root.setLevel(int(job["settings"].get("__logging__", {}).get(
            "level", logging.INFO)))
        os.environ["DWG2PDF_OCR_THREADS"] = str(job.get("ocr_threads", 1))
        try:
            row = convert_in_private(engine, job, ask)
        except BaseException as exc:            # noqa: BLE001
            row = engine.ConversionResult(
                source=Path(job["source"]), status="failed",
                message="%s: %s" % (type(exc).__name__, exc)).as_row()
        say(("done", row, engine._rss_bytes() or 0))
    try:
        engine.AcadComBackend.shutdown()
    except Exception:                           # noqa: BLE001
        pass
    return 0


# ============================================================================
# %% Parent side: one worker
# ============================================================================
def stop_process_tree(pid: int) -> None:
    """Stop a process and everything it started, at once."""
    try:
        import psutil

        try:
            parent = psutil.Process(pid)
        except psutil.NoSuchProcess:
            return
        everyone = parent.children(recursive=True) + [parent]
        for process in everyone:
            try:
                process.kill()
            except psutil.Error:
                pass
        psutil.wait_procs(everyone, timeout=5)
        return
    except ImportError:
        pass
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=0x08000000)
    else:
        try:
            os.killpg(pid, signal.SIGKILL)      # the worker leads its group
        except (ProcessLookupError, PermissionError):
            pass


class Worker:
    """One worker process and the file it is busy with."""

    def __init__(self, number: int, inbox: "queue.Queue") -> None:
        self.number = number
        self.inbox = inbox
        self.job: Optional["Job"] = None
        #: Since when finished pages are being moved into place, else 0.
        self.placing = 0.0
        self.helpers: set[int] = set()
        self.finished = 0
        self.memory = 0
        self.folder = tempfile.mkdtemp(prefix="dwg2pdf_worker_")
        env = {**os.environ, **ONE_THREAD, "PYTHONIOENCODING": "utf-8",
               "TMP": self.folder, "TEMP": self.folder, "TMPDIR": self.folder}
        options: dict[str, Any] = {}
        if os.name == "nt":
            options["creationflags"] = 0x08000000 | 0x00000200
        else:
            options["start_new_session"] = True
        self.process = subprocess.Popen(
            [sys.executable, "-u", str(Path(__file__).resolve()), "--worker"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=env,
            cwd=str(Path(__file__).resolve().parent.parent), **options)
        self.alive = True
        threading.Thread(target=self._listen, daemon=True,
                         name="dwg2pdf-worker-%d" % number).start()

    def _listen(self) -> None:
        """Pass everything the worker says on to the main loop."""
        try:
            while True:
                message = _receive(self.process.stdout)
                if message is None:
                    break
                self.inbox.put((self, message))
        except (OSError, ValueError, pickle.UnpicklingError, EOFError):
            pass
        self.inbox.put((self, ("gone",)))

    def give(self, job: "Job", payload: dict) -> bool:
        """Hand over a drawing.  ``False`` if the worker is no longer there."""
        self.job, self.placing = job, 0.0
        try:
            _send(self.process.stdin, payload)
            return True
        except (OSError, ValueError):
            self.job = None
            return False

    def let_place(self) -> None:
        """Allow the finished pages to be moved."""
        try:
            _send(self.process.stdin, "go")
            self.placing = time.monotonic()
        except (OSError, ValueError):
            pass                                # "gone" will follow

    @property
    def busy_placing(self) -> bool:
        """Whether stopping now could leave a drawing with half its pages."""
        return (self.job is not None and self.placing > 0
                and time.monotonic() - self.placing < PLACING_PATIENCE)

    def stop(self, *, now: bool) -> None:
        """End the process: politely, or at once with all its helpers."""
        if not self.alive:
            return
        self.alive = False
        if now:
            for pid in self.helpers:
                stop_process_tree(pid)
            stop_process_tree(self.process.pid)
        else:
            try:
                self.process.stdin.close()
                # Long enough for AutoCAD to close properly.
                self.process.wait(timeout=60 if self.helpers else 10)
            except (OSError, subprocess.TimeoutExpired):
                stop_process_tree(self.process.pid)
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        for stream in (self.process.stdin, self.process.stdout):
            try:
                stream.close()
            except (OSError, ValueError):
                pass
        shutil.rmtree(self.folder, ignore_errors=True)


# ============================================================================
# %% Control from outside
# ============================================================================
class BatchControl:
    """Lets another thread steer a running batch.

    All methods may be called from any thread at any time.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._skip: set[str] = set()
        self._retry: set[str] = set()
        self._forget: set[str] = set()
        self._cancel = False
        self._workers: Optional[int] = None

    def cancel(self) -> None:
        """Stop everything now.  Finished PDFs stay."""
        with self._lock:
            self._cancel = True

    def skip(self, source) -> None:
        """Stop this file and set it aside for later."""
        with self._lock:
            self._skip.add(str(source))

    def retry(self, source) -> None:
        """Take a file that was set aside and convert it as soon as possible."""
        with self._lock:
            self._retry.add(str(source))

    def forget(self, source) -> None:
        """Do not try this file again in this run."""
        with self._lock:
            self._forget.add(str(source))

    def set_workers(self, count: int) -> None:
        """Change how many files are converted at once."""
        with self._lock:
            self._workers = max(1, int(count))

    @property
    def cancelled(self) -> bool:
        return self._cancel

    def _take(self, name: str):
        with self._lock:
            value = getattr(self, name)
            setattr(self, name, set() if isinstance(value, set) else None)
            return value


# ============================================================================
# %% Jobs and passes
# ============================================================================
@dataclasses.dataclass
class Job:
    """One drawing on its way through the engines."""

    source: str
    out_dir: str
    index: int
    #: Seconds one engine may take before the drawing is stopped.
    limit: float = 300.0
    second_try: bool = False
    #: Engines that hung or crashed on this drawing.
    avoid: set = dataclasses.field(default_factory=set)
    #: Best incomplete result so far.
    best: Optional[dict] = None
    said: list = dataclasses.field(default_factory=list)
    # While running:
    engine: str = ""
    began: float = 0.0
    clock: float = 0.0
    engines: list = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class Pass:
    """One group of engines."""

    engines: list[str]
    workers: int
    label: str
    #: Never more than this many at once, whatever is asked for.
    most: int = 1000


def plan_passes(chain: Sequence, workers: int,
                autocad_workers: int = 2) -> list[Pass]:
    """Group a chain of engines into passes, keeping its order.

    Engines that need no AutoCAD and lie next to each other share a pass; the
    core console and the full AutoCAD each get one of their own.
    """
    passes: list[Pass] = []
    for cls in chain:
        if cls.name == "accoreconsole":
            passes.append(Pass([cls.name], max(1, min(workers,
                                                      autocad_workers)),
                               "AutoCAD core console", autocad_workers))
        elif not cls.parallel_safe:
            passes.append(Pass([cls.name], 1, "AutoCAD"
                               if cls.name == "acad-com" else cls.name, 1))
        elif passes and passes[-1].label == "without AutoCAD":
            passes[-1].engines.append(cls.name)
        else:
            passes.append(Pass([cls.name], workers, "without AutoCAD"))
    return passes


class Batch:
    """The main loop.  Create one per run and call :meth:`run`."""

    def __init__(self, jobs: Sequence[Job], passes: Sequence[Pass],
                 payload: dict, *, timeout: float,
                 control: Optional[BatchControl] = None,
                 on_event: Optional[Callable[[dict], None]] = None,
                 on_row: Optional[Callable[[dict], None]] = None,
                 should_cancel: Optional[Callable[[], bool]] = None,
                 retry_set_aside: bool = True,
                 recycle_after: int = 0) -> None:
        self.passes = list(passes)
        self.payload = payload
        self.timeout = float(timeout)
        self.control = control or BatchControl()
        self.on_event = on_event or (lambda event: None)
        self.on_row = on_row or (lambda row: None)
        self.should_cancel = should_cancel or (lambda: False)
        self.retry_set_aside = retry_set_aside
        self.recycle_after = recycle_after
        self.waiting: list[collections.deque] = [
            collections.deque() for _ in self.passes]
        self.waiting[0].extend(jobs)
        #: source -> (job, reason)
        self.aside: "collections.OrderedDict[str, tuple[Job, str]]" = \
            collections.OrderedDict()
        self.rows: dict[int, dict] = {}
        self.inbox: "queue.Queue" = queue.Queue()
        self.workers: list[Worker] = []
        self.number = 0
        self.many: Optional[int] = None
        #: The run is over; nobody may start to move pages any more.
        self.ending = False

    # -- small helpers -------------------------------------------------
    def _event(self, kind: str, job: Optional[Job] = None, **more) -> None:
        event = {"kind": kind, **more}
        if job is not None:
            event["source"] = job.source
        try:
            self.on_event(event)
        except Exception:                       # noqa: BLE001
            _LOG.debug("event handler failed", exc_info=True)

    def _finish(self, job: Job, row: dict) -> None:
        """A drawing has its final result."""
        self.rows[job.index] = row
        self._event("finished", job, row=row)
        self.on_row(row)

    def _set_aside(self, job: Job, reason: str) -> None:
        job.said.append(reason)
        self.aside[job.source] = (job, reason)
        _LOG.warning("%s: %s; set aside", Path(job.source).name, reason)
        self._event("set-aside", job, reason=reason)

    def _limit_reached(self, job: Job) -> Optional[str]:
        if time.monotonic() - job.clock > job.limit:
            return "ran past the limit of %.0f s" % job.limit
        return None

    # -- what happens to a drawing ---------------------------------------
    def _result(self, job: Job, row: dict, stage: int) -> None:
        """One pass has finished with a drawing."""
        later = stage + 1 < len(self.passes)
        if row["status"] == "partial" and later:
            job.best = row
            job.said.append(row["problems"])
            self.waiting[stage + 1].append(job)
            self._event("later", job, reason=row["problems"])
            return
        if row["status"] == "failed":
            job.said.append(row["message"])
            if later:
                self.waiting[stage + 1].append(job)
                self._event("later", job, reason=row["message"])
                return
            if job.best is not None:
                row = job.best
            else:
                row = {**row, "message": " | ".join(job.said)}
        elif job.best is not None and row["status"] == "ok":
            # A later engine did better.  Its file may have another name, so
            # remove the incomplete one.
            new = set(row["outputs"].split(";"))
            for old in filter(None, job.best["outputs"].split(";")):
                if old not in new:
                    Path(old).unlink(missing_ok=True)
        self._finish(job, row)

    def _interrupted(self, job: Job, stage: int, reason: str,
                     by_user: bool) -> None:
        """A drawing was stopped, or its worker died."""
        if by_user:
            self._set_aside(job, reason)
            return
        job.said.append("%s: %s" % (job.engine or "worker", reason))
        if job.engine:
            job.avoid.add(job.engine)
        if job.engine and [e for e in self.passes[stage].engines
                           if e not in job.avoid]:
            _LOG.warning("%s: %s %s; trying the next engine",
                         Path(job.source).name, job.engine, reason)
            self.waiting[stage].appendleft(job)
        elif stage + 1 < len(self.passes):
            self.waiting[stage + 1].append(job)
            self._event("later", job, reason=reason)
        else:
            self._set_aside(job, reason)

    # -- the loop ------------------------------------------------------
    def _start_jobs(self, stage: int) -> None:
        here = self.passes[stage]
        many = here.workers if self.many is None \
            else max(1, min(self.many, here.most))
        # Fewer wanted than running: let idle ones go.
        idle = [w for w in self.workers if w.job is None]
        while len(self.workers) > many and idle:
            worker = idle.pop()
            self.workers.remove(worker)
            worker.stop(now=False)
        while self.waiting[stage]:
            worker = next((w for w in self.workers if w.job is None), None)
            if worker is None:
                if len(self.workers) >= many:
                    return
                self.number += 1
                worker = Worker(self.number, self.inbox)
                self.workers.append(worker)
            job = self.waiting[stage].popleft()
            job.engines = [e for e in here.engines if e not in job.avoid] \
                or list(here.engines)
            job.engine = ""
            job.began = job.clock = time.monotonic()
            payload = {**self.payload, "source": job.source,
                       "out_dir": job.out_dir, "engines": job.engines,
                       "timeout": job.limit,
                       # The last few drawings get the idle cores as well.
                       "ocr_threads": max(1, (os.cpu_count() or 1) // max(
                           1, min(many, len(self.workers)
                                  + len(self.waiting[stage]))))}
            if worker.give(job, payload):
                self._event("started", job, worker=worker.number,
                            label=here.label, second_try=job.second_try)
            else:
                self.workers.remove(worker)
                worker.stop(now=True)
                self.waiting[stage].appendleft(job)

    def _replace(self, worker: Worker, *, now: bool) -> None:
        if worker in self.workers:
            self.workers.remove(worker)
        worker.stop(now=now)

    def _hear(self, worker: Worker, message: tuple, stage: int) -> None:
        """Act on one message from a worker."""
        kind, job = message[0], worker.job
        if kind == "log":
            _kind, level, name, text = message
            logging.getLogger(name).log(level, "%s", text)
        elif kind == "helper":
            worker.helpers.add(message[1])
        elif kind == "stage" and job is not None and worker.alive:
            text, fraction = message[1], message[2]
            if text.startswith("trying "):
                job.engine = text[7:]
                job.clock = time.monotonic()
            elif text == "reading text" and not job.engine.endswith("+text"):
                job.clock = time.monotonic()
                job.engine += "+text"
            self._event("stage", job, text=text, fraction=fraction,
                        seconds=time.monotonic() - job.began)
        elif kind == "placing" and worker.alive and not self.ending:
            worker.let_place()
        elif kind == "done" and job is not None and worker.alive:
            worker.job, worker.placing = None, 0.0
            worker.finished += 1
            worker.memory = message[2]
            job.engine = ""
            self._result(job, message[1], stage)
            if (worker.memory > WORKER_MEMORY_MB * 2 ** 20
                    or 0 < self.recycle_after <= worker.finished):
                _LOG.debug("replacing worker %d (%d MB after %d files)",
                           worker.number, worker.memory >> 20,
                           worker.finished)
                self._replace(worker, now=False)
        elif kind == "gone" and worker.alive:
            try:
                code = worker.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                code = None
            self._replace(worker, now=True)
            if job is not None:
                self._interrupted(job, stage, "stopped working (code %s)"
                                  % code, by_user=False)
            elif not worker.finished:
                raise RuntimeError(
                    "a worker process ended before it did anything (code %s);"
                    " run 'python dwg2pdf.py --probe' to see what is missing"
                    % code)

    def _obey(self, stage: int) -> None:
        """Skip buttons, retry buttons, time limits."""
        control = self.control
        many = control._take("_workers")
        if many:
            self.many = many
        for source in control._take("_skip"):
            worker = next((w for w in self.workers if w.job is not None
                           and w.job.source == source), None)
            if worker is not None:
                if worker.busy_placing:         # done in a moment
                    continue
                job = worker.job
                self._replace(worker, now=True)
                self._interrupted(job, stage, "skipped by the operator",
                                  by_user=True)
                continue
            for line in self.waiting:
                job = next((j for j in line if j.source == source), None)
                if job is not None:
                    line.remove(job)
                    self._set_aside(job, "skipped by the operator")
        for source in control._take("_retry"):
            if source in self.aside:
                job, _reason = self.aside.pop(source)
                job.second_try, job.avoid = True, set()
                job.limit = self.timeout * SECOND_TRY_FACTOR
                # Its engines start at the first pass; if that is over, it
                # waits for the second round.
                self.waiting[0].appendleft(job)
                self._event("retrying", job)
        for source in control._take("_forget"):
            if source in self.aside:
                job, reason = self.aside.pop(source)
                self._finish(job, self._aside_row(job, reason))
        for worker in list(self.workers):
            job = worker.job
            reason = self._limit_reached(job) if job is not None else None
            if reason and not worker.busy_placing:
                job.engine = job.engine.replace("+text", "")
                self._replace(worker, now=True)
                self._interrupted(job, stage, reason, by_user=False)

    def _aside_row(self, job: Job, reason: str) -> dict:
        """The final row of a drawing that was never finished."""
        if job.best is not None:
            return {**job.best, "message": "%s [%s]" % (
                job.best["message"], reason)}
        return {**self.payload["empty_row"], "source": job.source,
                "status": "set-aside", "message": "; ".join(job.said),
                "seconds": round(time.monotonic() - job.began, 3)
                if job.began else 0.0}

    def _one_pass(self, stage: int) -> bool:
        """Work until nothing waits or runs in this pass."""
        if self.waiting[stage]:
            here = self.passes[stage]
            _LOG.info("pass %d of %d, %s: %d drawing(s), %d at once",
                      stage + 1, len(self.passes), here.label,
                      len(self.waiting[stage]), here.workers)
            self._event("pass", number=stage + 1, of=len(self.passes),
                        label=here.label, count=len(self.waiting[stage]))
        while self.waiting[stage] or any(w.job for w in self.workers):
            if self.control.cancelled or self.should_cancel():
                return False
            self._start_jobs(stage)
            try:
                worker, message = self.inbox.get(timeout=0.1)
                self._hear(worker, message, stage)
                # Take what else is there without checking again each time.
                for _ in range(200):
                    worker, message = self.inbox.get_nowait()
                    self._hear(worker, message, stage)
                    if message[0] == "done":
                        break
            except queue.Empty:
                pass
            self._obey(stage)
        # AutoCAD and the free engines should not hold memory for each other.
        for worker in list(self.workers):
            if stage + 1 < len(self.passes) and self.waiting[stage + 1]:
                self._replace(worker, now=False)
        return True

    def run(self) -> dict[int, dict]:
        """Convert everything.  Returns ``{job index: row}``."""
        complete = False
        try:
            for round_number in (1, 2, 3):
                for stage in range(len(self.passes)):
                    if not self._one_pass(stage):
                        return self.rows
                again = [] if (round_number > 1 or not self.retry_set_aside) \
                    else [job for job, _r in self.aside.values()]
                for job in again:
                    self.control.retry(job.source)
                self._obey(0)
                if not any(self.waiting):
                    break
                _LOG.info("second try for %d drawing(s) that were set aside",
                          sum(map(len, self.waiting)))
            complete = True
        finally:
            # No further drawing may start to move pages; those that have
            # started may finish.
            self.ending = True
            while any(w.alive and w.busy_placing for w in self.workers):
                try:
                    self._hear(*self.inbox.get(timeout=0.1), 0)
                except queue.Empty:
                    pass
            for worker in list(self.workers):
                worker.stop(now=not complete)
            self.workers.clear()
            for job, reason in self.aside.values():
                if job.index not in self.rows:
                    self._finish(job, self._aside_row(job, reason))
            # Incomplete pages that were waiting for AutoCAD are on disk.
            for job in [j for line in self.waiting for j in line]:
                if job.best is not None and job.index not in self.rows:
                    self._finish(job, self._aside_row(
                        job, "cancelled before the next engine could try"))
        return self.rows


# ============================================================================
# %% The list of unfinished drawings
# ============================================================================
def write_set_aside(rows: Sequence[dict], out_root: Path) -> Optional[Path]:
    """Save the drawings still to do, or remove an old list."""
    path = Path(out_root) / SET_ASIDE_FILE
    left = [r for r in rows if r["status"] == "set-aside"]
    if not left:
        path.unlink(missing_ok=True)
        return None
    lines = ["# Drawings set aside by dwg2pdf, %s"
             % time.strftime("%Y-%m-%d %H:%M"),
             "# Convert them with:  python dwg2pdf.py --from-list \"%s\" "
             "-o \"%s\"" % (path, out_root)]
    for row in left:
        lines += ["# " + " ".join(str(row["message"]).split()), row["source"]]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def read_list(path: Path) -> list[Path]:
    """Read a list of drawings: one path per line, # for remarks."""
    found = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip().strip('"')
        if line and not line.startswith("#"):
            found.append(Path(line))
    return found


if __name__ == "__main__":
    if "--worker" in sys.argv[1:]:
        # Exactly one module object named dwg2pdf_runner.
        sys.modules.setdefault("dwg2pdf_runner", sys.modules["__main__"])
        raise SystemExit(worker_main())
    raise SystemExit("dwg2pdf_runner is used by dwg2pdf.py; run that instead")
