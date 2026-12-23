#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run every test of dwg2pdf and print one line per script.

    python testing/run_tests.py            all of them
    python testing/run_tests.py images gui only these

No AutoCAD, no display and no drawings of your own are needed.  The window is
tested without being shown.  The last line says whether everything passed.
"""
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %%% Revisions
# %%%% 0.1.0: First version, with dwg2pdf 0.7.0.
# %% Imports
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

__author__ = "William W. Wallace"
__revision__ = "0.1.0"

HERE = Path(__file__).resolve().parent


# %% Entry point
def main() -> int:
    """Run the scripts one after the other; 0 when all checks passed."""
    wanted = sys.argv[1:]
    scripts = [p for p in sorted(HERE.glob("test_*.py"))
               if not wanted or any(w in p.stem for w in wanted)]
    good = bad = 0
    logs = Path(tempfile.mkdtemp(prefix="dwg2pdf_test_logs_"))
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen",
           "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1",
           # The tests must not touch the user's remembered folders.
           "DWG2PDF_SETTINGS": str(logs / "settings.ini")}
    for script in scripts:
        began = time.monotonic()
        try:
            run = subprocess.run([sys.executable, str(script)], env=env,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, timeout=900)
            text, code = run.stdout.decode("utf-8", "replace"), run.returncode
        except subprocess.TimeoutExpired as exc:
            text = (exc.stdout or b"").decode("utf-8", "replace")
            code = "no answer after 15 minutes"
        (logs / (script.stem + ".log")).write_text(text, encoding="utf-8")
        found = re.findall(r"(\d+) passed, (\d+) failed", text)
        passed, failed = map(int, found[-1]) if found else (0, 0)
        good, bad = good + passed, bad + failed
        stopped = not found or (code != 0 and not failed)
        bad += stopped
        print("%-18s %4d passed, %d failed  %5.0f s%s" % (
            script.stem, passed, failed, time.monotonic() - began,
            "  STOPPED (%s)" % code if stopped else ""), flush=True)
        for line in text.splitlines():
            if "FAIL" in line:
                print("    " + line.strip()[:150])
    print("\n%d checks passed, %d failed.  Logs: %s" % (good, bad, logs))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
