#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Where things are, for every test script.

Importing this module makes the program importable, creates a work folder in
the system's temporary folder, copies the sample drawings there and makes it
the current folder.  The tests leave nothing behind in the program folder.
"""
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %%% Revisions
# %%%% 0.1.0: First version, with dwg2pdf 0.7.0.
# %% Imports
import os
import shutil
import sys
import tempfile
from pathlib import Path

__author__ = "William W. Wallace"
__revision__ = "0.1.0"

HERE = Path(__file__).resolve().parent
#: The folder with dwg2pdf.py.
ROOT = HERE.parent
SUPPORT = ROOT / "support"
#: One folder per process, so two test runs do not disturb each other.
WORK = Path(tempfile.gettempdir()) / ("dwg2pdf_testing_%d" % os.getpid())

for folder in (HERE, ROOT, SUPPORT):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
WORK.mkdir(parents=True, exist_ok=True)
if not (WORK / "dwg_samples").is_dir():
    shutil.copytree(HERE / "dwg_samples", WORK / "dwg_samples")
os.chdir(WORK)


def clean_up() -> None:
    """Remove the work folder; called when all checks have passed."""
    os.chdir(HERE)
    shutil.rmtree(WORK, ignore_errors=True)
