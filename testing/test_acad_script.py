#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Runs the AutoCAD plot program without AutoCAD (dwg2pdf 0.6.0).

A small AutoLISP interpreter executes the very text that goes into the script
file.  ``command`` is answered by a model of AutoCAD's ``-PLOT`` dialogue: a
wrong number of answers, an unknown sheet name or a wrong plot style gives no
PDF, as in AutoCAD.  This proves the logic.  It cannot prove that a given
AutoCAD release asks exactly these questions.
"""
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %% Imports
import re
import sys
import tempfile
from pathlib import Path

from where import ROOT, WORK, clean_up    # noqa: E402,F401  (first: sets the paths)
import dwg2pdf as engine
import dwg2pdf_autocad as autocad
import dwg2pdf_render as render

RESULTS = {"pass": 0, "fail": 0, "skip": 0}


def chk(label: str, cond: bool) -> None:
    """Record and print one assertion."""
    print(("  PASS  " if cond else "  FAIL  ") + label)
    RESULTS["pass" if cond else "fail"] += 1


# %% A small AutoLISP
class Symbol(str):
    """A name, as opposed to a string."""


def parse(text):
    """Read every expression in *text*."""
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|[()\']|[^\s()\'"]+', text)
    at = 0

    def one():
        nonlocal at
        token = tokens[at]
        at += 1
        if token == "(":
            items = []
            while tokens[at] != ")":
                items.append(one())
            at += 1
            return items
        if token == "'":
            return [Symbol("quote"), one()]
        if token[0] == '"':
            return token[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        try:
            return float(token) if re.search(r"[.eE]", token) else int(token)
        except ValueError:
            return Symbol(token.lower())
    out = []
    while at < len(tokens):
        out.append(one())
    return out


class AutoCAD:
    """The interpreter, with a drawing loaded."""

    def __init__(self, *, extents, variables=None, layouts=("Layout1",),
                 broken_ctb=False, extra_question=False) -> None:
        self.extents = extents                  # tab -> (w, h)
        self.vars = {"INSUNITS": 1, "MEASUREMENT": 0, "DIMSCALE": 1.0,
                     "TILEMODE": 1, "CTAB": "Model", "PSTYLEMODE": 1,
                     "CMDACTIVE": 0, **(variables or {})}
        self.layouts, self.scope = list(layouts), [{}]
        self.functions, self.plots = {}, []
        self.broken_ctb, self.extra = broken_ctb, extra_question

    # -- the drawing editor --------------------------------------------
    def command(self, *answers):
        if not answers:
            self.vars["CMDACTIVE"] = max(0, self.vars["CMDACTIVE"] - 1)
        elif answers[0] == "_.-PLOT":
            self.plot(list(answers[1:]))

    def plot(self, a):
        model = a[1] == "Model"
        steps = ["detail", "layout", "device", "media", "units", "orient",
                 "upside", "area", "scale", "offset", "styles", "table",
                 "weights"]
        steps += ["shade"] if model else ["lwscale", "psfirst", "hide"]
        steps += (["surprise"] if self.extra else []) + [
            "file", "save", "go"]
        if len(a) != len(steps):
            self.vars["CMDACTIVE"] = 1          # still waiting for an answer
            return
        q = dict(zip(steps, a))
        names = set()
        for name, long, short, unit in autocad.MEDIA.values():
            names |= {"%s (%.2f x %.2f %s)" % (name, x, y, unit)
                      for x, y in ((long, short), (short, long))}
        good = (q["detail"] == "_Y" and q["layout"] in
                ["Model"] + self.layouts and q["device"].endswith(".pc3")
                and q["media"] in names
                and q["units"] == ("_M" if q["media"].endswith("MM)")
                                   else "_I")
                and q["orient"] in ("_L", "_P") and q["area"] == "_E"
                and q["scale"] == "_F" and q["offset"] == "_C"
                and (q["table"] == "." or (q["table"].endswith(
                    ".ctb" if self.vars["PSTYLEMODE"] == 1 else ".stb")
                    and not self.broken_ctb))
                and q["go"] == "_Y")
        if good:
            Path(q["file"]).write_bytes(b"%PDF")
            self.plots.append(q)

    def getvar(self, name):
        if name in ("EXTMIN", "EXTMAX"):
            w, h = self.extents.get(self.vars["CTAB"], (0.0, 0.0))
            return [0.0, 0.0, 0.0] if name == "EXTMIN" else [w, h, 0.0]
        return self.vars[name]

    # -- evaluation ----------------------------------------------------
    def look(self, name):
        for frame in reversed(self.scope):
            if name in frame:
                return frame[name]
        return None

    def assign(self, name, value):
        for frame in reversed(self.scope[1:]):
            if name in frame:
                frame[name] = value
                return value
        self.scope[0][name] = value
        return value

    def body(self, forms):
        value = None
        for form in forms:
            value = self.run(form)
        return value

    def call(self, name, args):
        if name in self.functions:
            params, forms = self.functions[name]
            cut = params.index("/") if "/" in params else len(params)
            assert len(args) == cut, "%s takes %d arguments" % (name, cut)
            frame = dict.fromkeys(params[cut + 1:])
            frame.update(zip(params[:cut], args))
            self.scope.append(frame)
            try:
                return self.body(forms)
            finally:
                self.scope.pop()
        true = Symbol("t")
        plain = {
            "getvar": self.getvar,
            "setvar": lambda k, v: self.vars.__setitem__(k, v),
            "command": self.command, "layoutlist": lambda: self.layouts,
            "findfile": lambda p: p if Path(p).is_file() else None,
            "open": lambda p, m: open(p, m, encoding="utf-8"),
            "close": lambda f: f.close(),
            "write-line": lambda s, f: f.write(s + "\n"),
            "princ": lambda *a: None, "list": lambda *a: list(a) or None,
            "car": lambda x: x[0] if x else None,
            "cdr": lambda x: (x or [])[1:] or None,
            "cadr": lambda x: x[1], "caddr": lambda x: x[2],
            "caar": lambda x: x[0][0], "cadar": lambda x: x[0][1],
            "nth": lambda n, x: x[n], "cons": lambda a, b: [a] + (b or []),
            "append": lambda *a: sum((x or [] for x in a), []) or None,
            "assoc": lambda k, x: next((i for i in x if i[0] == k), None),
            "strcat": lambda *a: "".join(a), "float": float, "abs": abs,
            "max": max, "min": min, "1+": lambda n: n + 1,
            "rtos": lambda v, mode, places: "%.*f" % (places, v),
            "+": lambda *a: sum(a), "-": lambda a, b: a - b,
            "*": lambda a, b: a * b, "/": lambda a, b: a / b,
            "=": lambda a, b: true if a == b else None,
            "/=": lambda a, b: true if a != b else None,
            "<": lambda a, b: true if a < b else None,
            ">": lambda a, b: true if a > b else None,
            "<=": lambda a, b: true if a <= b else None,
            ">=": lambda a, b: true if a >= b else None,
            "null": lambda a: true if a is None else None,
            "not": lambda a: true if a is None else None,
            "apply": lambda f, a: self.call(f, a or []),
        }
        return plain[name](*args)

    def run(self, form):
        if isinstance(form, Symbol):
            return {"t": Symbol("t"), "nil": None}.get(form) \
                if form in ("t", "nil") else self.look(form)
        if not isinstance(form, list):
            return form
        if not form:
            return None
        head, rest = form[0], form[1:]
        if head == "quote":
            return rest[0] or None if isinstance(rest[0], list) else rest[0]
        if head == "defun":
            self.functions[rest[0]] = (rest[1], rest[2:])
        elif head == "setq":
            value = None
            assert len(rest) % 2 == 0, "setq needs pairs: %s" % rest
            for name, what in zip(rest[::2], rest[1::2]):
                value = self.assign(name, self.run(what))
            return value
        elif head == "if":
            assert 2 <= len(rest) <= 3, "if with %d parts" % len(rest)
            return self.run(rest[1]) if self.run(rest[0]) is not None \
                else (self.run(rest[2]) if len(rest) > 2 else None)
        elif head == "progn":
            return self.body(rest)
        elif head == "cond":
            for test, *then in rest:
                value = self.run(test)
                if value is not None:
                    return self.body(then) if then else value
        elif head in ("and", "or"):
            for part in rest:
                value = self.run(part)
                if (value is None) == (head == "and"):
                    return None if head == "and" else Symbol("t")
            return Symbol("t") if head == "and" else None
        elif head == "while":
            turns = 0
            while self.run(rest[0]) is not None:
                self.body(rest[1:])
                turns += 1
                assert turns < 1000, "endless loop"
        elif head == "foreach":
            self.scope.append({rest[0]: None})
            try:
                for item in self.run(rest[1]) or []:
                    self.scope[-1][rest[0]] = item
                    self.body(rest[2:])
            finally:
                self.scope.pop()
        else:
            return self.call(head, [self.run(x) for x in rest])
        return None

    def script(self, text):
        """Run a script file: expressions, then plain commands."""
        assert "\n\n" not in text and "\n " not in text, "stray Enter"
        lisp, _, tail = text.rpartition("_.QUIT")
        assert tail == "\n_Y\n", "the script must close the drawing"
        for form in parse(lisp):
            self.run(form)


def plot(cad, name="sheet 1", **options):
    """Run the program; returns ``read_log`` and the folder."""
    folder = Path(tempfile.mkdtemp(prefix="d2p cad "))
    log = folder / "plot.log"
    cad.script(autocad.plot_script(folder / name, log, **options))
    return autocad.read_log(log), folder


# %% Tests
def test_sheets() -> None:
    """The right sheet, orientation, unit and file for each case."""
    for size, variables, want in (
            ((44.0, 34.0), {}, "ANSI E (44.00 x 34.00 Inches)"),
            ((22.0, 34.0), {}, "ANSI D (22.00 x 34.00 Inches)"),
            ((1189.0, 841.0), {"INSUNITS": 4},
             "ISO A0 (1189.00 x 841.00 MM)"),
            ((43.0 * 48, 33.0 * 48), {"DIMSCALE": 48.0},
             "ANSI E (44.00 x 34.00 Inches)"),
            ((14.77, 9.775), {}, "ANSI B (17.00 x 11.00 Inches)"),
            ((34.0 * 24, 22.0 * 24), {}, "ANSI D (34.00 x 22.00 Inches)")):
        cad = AutoCAD(extents={"Model": size}, variables=variables)
        (pdfs, sheets, failures, ended), folder = plot(cad)
        chk("%g x %g -> %s" % (*size, want),
            ended and not failures and len(pdfs) == 1
            and cad.plots[0]["media"] == want
            and cad.plots[0]["orient"] == ("_L" if size[0] >= size[1]
                                           else "_P")
            and pdfs[0] == folder / "sheet 1.pdf" and pdfs[0].is_file())
    # The same rule as the Python side, on many sizes.
    sheets = {k: v for k, v in engine.PAPER_SIZES_MM.items()
              if k in autocad.MEDIA}
    differ = 0
    for i in range(400):
        w, h = 8 + i * 0.12, 6 + (i * 7 % 400) * 0.1
        cad = AutoCAD(extents={"Model": (w, h)})
        for form in parse(autocad.plot_script(Path("x"), Path("y")).rpartition(
                "(d2p:run")[0]):
            cad.run(form)
        theirs = cad.call("d2p:match", [max(w, h) * 25.4, min(w, h) * 25.4])
        ours = render.match_sheet(max(w, h), min(w, h), sheets,
                                  [(25.4, "in")], [1])
        differ += (theirs[0] if theirs else None) != (ours[0] if ours
                                                      else None)
        # On a sheet, outlines drawn too large count as well.
        k = 1 + (i % 25) / 10
        w, h = (44 * k, 34 * k) if i % 2 else (34 * k, 22 * k)
        theirs = cad.call("d2p:sheet", [w, h, None])
        ours = render.match_sheet(w, h, sheets, [(25.4, "in")], [1],
                                  grown=True)
        differ += (theirs[0] if theirs else None) != (ours[0] if ours
                                                      else None)
    chk("AutoCAD and dwg2pdf choose the same sheet for 800 sizes",
        differ == 0)


def test_layouts() -> None:
    """Paper-space layouts get the longer list of answers."""
    size = {"Model": (900.0, 100.0), "Layout1": (44.0, 34.0),
            "Detail B": (34.0, 22.0)}
    cad = AutoCAD(extents=size, layouts=("Layout1", "Detail B"),
                  variables={"TILEMODE": 0, "CTAB": "Layout1"})
    (pdfs, _s, _f, _e), folder = plot(cad)
    chk("automatic plots the layout the drawing was saved on",
        [p.name for p in pdfs] == ["sheet 1__Layout1.pdf"])
    cad = AutoCAD(extents=size, layouts=("Layout1", "Detail B"))
    (pdfs, _s, _f, _e), folder = plot(cad, layouts="all")
    chk("'all' plots the model and every layout",
        [p.name for p in pdfs] == ["sheet 1.pdf", "sheet 1__Layout1.pdf",
                                   "sheet 1__Detail B.pdf"])
    cad = AutoCAD(extents={"Model": (44.0, 34.0)})
    (pdfs, _s, failures, _e), _ = plot(cad, layouts="paper")
    chk("an empty layout is reported", not pdfs and "nothing" in failures[0])


def test_options_and_trouble() -> None:
    """Forced sheets, missing plot styles, and a dialogue that differs."""
    cad = AutoCAD(extents={"Model": (44.0, 34.0)})
    plot(cad, paper="A3", orientation="portrait", monochrome=False)
    chk("a chosen sheet and orientation are used",
        cad.plots[0]["media"] == "ISO A3 (297.00 x 420.00 MM)"
        and cad.plots[0]["orient"] == "_P" and cad.plots[0]["table"] == ".")
    cad = AutoCAD(extents={"Model": (44.0, 34.0)},
                  variables={"PSTYLEMODE": 0})
    plot(cad)
    chk("a drawing with named plot styles gets an .stb",
        cad.plots[0]["table"] == "monochrome.stb")
    cad = AutoCAD(extents={"Model": (44.0, 34.0)}, broken_ctb=True)
    (pdfs, *_), _ = plot(cad)
    chk("a missing plot style table does not cost the sheet",
        len(pdfs) == 1 and cad.plots[0]["table"] == ".")
    cad = AutoCAD(extents={"Model": (100.0, 7.0)})
    (pdfs, sheets, *_), _ = plot(cad)
    chk("an unrecognised border still plots, and says so",
        len(pdfs) == 1 and "not recognised" in sheets[0])
    cad = AutoCAD(extents={"Model": (44.0, 34.0)}, extra_question=True)
    (pdfs, _s, failures, ended), _ = plot(cad)
    chk("an unexpected question ends in a report, not in a hang",
        not pdfs and ended and failures and cad.vars["CMDACTIVE"] == 0)
    text = autocad.explain(False, [], "AutoCAD\nCommand: error x\n")
    chk("a console that dies is quoted", "error x" in text)


def test_backend() -> None:
    """The engine starts the console with this script and believes the disk."""
    folder = Path(tempfile.mkdtemp())
    source = folder / "part.dwg"
    source.write_bytes(b"AC1015")
    backend = engine.AcCoreConsoleBackend(timeout=5)
    seen = {}

    def console(exe, src, script, timeout):
        seen["script"] = script
        AutoCAD(extents={"Model": (34.0, 22.0)}).script(script)
        return 0, "ok"
    backend._run_console = console
    real = engine.AcCoreConsoleBackend.__dict__["_exe"]
    engine.AcCoreConsoleBackend._exe = classmethod(lambda c: Path("acc.exe"))
    try:
        result = backend.convert(source, folder / "out", engine.PageSpec())
        chk("the PDF is found and the sheet is reported",
            result.status == "ok" and "ANSI_D" in result.page
            and result.outputs[0].name == "part.pdf")
        backend._run_console = lambda *a: (0, "Unknown command")
        result = backend.convert(source, folder / "none", engine.PageSpec())
        chk("exit code 0 without a PDF is a failure",
            result.status == "failed" and "Unknown command" in result.message)
    finally:
        engine.AcCoreConsoleBackend._exe = real


def main() -> int:
    """Run every check."""
    for test in (test_sheets, test_layouts, test_options_and_trouble,
                 test_backend):
        try:
            test()
        except Exception as exc:                # noqa: BLE001
            import traceback
            traceback.print_exc()
            chk("%s ran to its end (%s)" % (test.__name__, exc), False)
    print("\n  %(pass)d passed, %(fail)d failed, %(skip)d skipped" % RESULTS)
    return 1 if RESULTS["fail"] else 0


if __name__ == "__main__":
    _code = main()
    if not _code:
        clean_up()
    sys.exit(_code)
