#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Pop-up help for every control of the dwg2pdf window.

Three ways to ask: press F1 while the mouse is over a control, right-click it
and choose *What is this?*, or press Shift+F1 and click it.  The pop-up says
what the control does, its default, its value now, and the option that does
the same on the command line.

:data:`TOPICS` has one entry for each control.  A control's own tool tip is
the text of the pop-up; ``Topic.text`` is for the ones that have none, and
becomes their tool tip.  ``testing/test_gui.py`` fails when a control is added
without an explanation, or when an entry names an option the command line does
not have.
"""
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %%% Revision history
# %%%% 0.1.0: First version, with dwg2pdf 0.8.0.
# %% Imports
from __future__ import annotations

import html
from typing import NamedTuple, Optional

from Qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt

__revision__ = "0.1.0"


# %% The explanations
class Topic(NamedTuple):
    """What the pop-up says about one control."""

    title: str
    option: str = ""
    text: str = ""


#: Attribute name in the window -> topic.  Buttons without a name of their own
#: are listed by their caption, with ``@`` and the start of the box they are in
#: where one caption is used twice.
TOPICS: dict[str, Topic] = {
    # -- Files & Output ------------------------------------------------
    "in_list": Topic("Selected folders and files"),
    "Add folder...": Topic("Add a folder", "", (
        "Adds a folder of drawings. Several folders can be in the list. The "
        "dialog opens where you were last time.")),
    "Add files...": Topic("Add single files", "", (
        "Adds single drawings or images. The dialog opens where you were last "
        "time.")),
    "Add from list...": Topic("Add from a list", "--from-list", (
        "Reads a text file with one path per line and adds those files, for "
        "example the list of files that were set aside in an earlier run.")),
    "Remove selected@Selected": Topic("Remove from the list", "", (
        "Takes the marked entries out of the list. No file is deleted.")),
    "Clear@Selected": Topic("Empty the list", "", (
        "Takes everything out of the list. No file is deleted.")),
    "Start a new set": Topic("Start a new set", "", (
        "Empties the list, the filters, the output folder, the results and "
        "the files set aside, so that another folder can be converted "
        "without closing the program. The settings on the other tabs stay, "
        "and so do the PDFs already made.")),
    "preset_combo": Topic("Preset filter", "--preset"),
    "filter_edit": Topic("Filter by expression", "--filter", (
        "Only files whose path matches this regular expression are "
        "converted. Upper and lower case are the same. The path counts from "
        "the selected folder, so names of subfolders can be used. It "
        "replaces the preset above. Example: weldment.*2[0-9]{3}")),
    "pattern_edit": Topic("Filter by name", "--pattern", (
        "Only files whose name matches are converted; * stands for any "
        "characters and ? for one. Example: 1212*_0*.dwg")),
    "limit_spin": Topic("Only the first files", "--limit"),
    "recursive_cb": Topic("Search subfolders", "--no-recursive", (
        "Also takes the drawings in folders inside the selected folders. "
        "Without it only the selected folder itself is searched.")),
    "dxf_cb": Topic("Include DXF files", "--no-dxf", (
        "Converts .dxf files as well as .dwg files. Switch it off when the "
        "folder has a DXF copy of each DWG and you want each sheet once.")),
    "images_cb": Topic("Convert image files", "--images"),
    "skip_cb": Topic("Skip already-converted", "--skip-existing"),
    "redo_cb": Topic("Redo pages from older versions", "--keep-old"),
    "out_edit": Topic("Output folder", "--out", (
        "The folder for the PDFs. It is created if it does not exist. It is "
        "remembered for next time.")),
    "Browse...": Topic("Choose in a dialog", "", (
        "Chooses the file or folder in a dialog instead of typing it into "
        "the field on the left.")),
    "rb_mirror": Topic("Keep the folder structure"),
    "rb_flat": Topic("One folder for all", "--flat"),
    "preview_view": Topic("What will be converted", "--dry-run"),
    "jobs_spin": Topic("Files at once", "--workers"),
    # -- Page Setup ----------------------------------------------------
    "layouts_combo": Topic("Which layouts", "--layouts"),
    "layout_name_edit": Topic("One named layout", "--layouts", (
        "The exact name of one layout, for example Layout2. It overrides the "
        "choice above. Drawings without a layout of that name are reported "
        "as failed. Leave it empty to use the choice above.")),
    "paper_combo": Topic("Page size", "--paper"),
    "units_combo": Topic("Drawing units", "--units"),
    "orient_combo": Topic("Orientation", "--orientation"),
    "resolution_combo": Topic("Resolution of drawings", "--resolution"),
    "imgdpi_spin": Topic("Resolution of images", "--image-max-dpi"),
    "imglossless_cb": Topic("Lossless image pages", "--image-lossless"),
    "hidden_cb": Topic("Remove hidden lines", "--show-hidden-lines"),
    "ocr_combo": Topic("Text recognition (OCR)", "--ocr"),
    "ocrengine_combo": Topic("Reader for OCR", "--ocr-engine", (
        "The program that reads the lettering of scans. RapidOCR finds more "
        "on drawings and can use a graphics card; Tesseract is built in and "
        "faster. Automatic takes RapidOCR when it is installed.")),
    "ocrlang_edit": Topic("Language for Tesseract", "--ocr-lang"),
    "gpu_cb": Topic("Graphics card for OCR", "--gpu"),
    "maxpage_spin": Topic("Largest page", "--max-page-mm"),
    "margin_spin": Topic("Margin", "--margin", (
        "Free space between the drawing and the edge of the page, on all "
        "sides, in millimetres. Where a border was recognised the page is "
        "the standard sheet and the border sits where it was drawn; the "
        "margin then has no effect.")),
    "scale_spin": Topic("Plot scale", "--scale"),
    "mono_cb": Topic("Black and white", "--colour", (
        "Draws every line in black, as a plotted drawing usually is. Switch "
        "it off to keep the colours of the drawing; on the command line that "
        "is --colour. Yellow and other light colours are hard to see on "
        "white paper.")),
    "lw_spin": Topic("Line width factor", "--lineweight-scale"),
    "bg_combo": Topic("Background", "--background", (
        "The colour of the page. White is right for printing. Black looks "
        "like the AutoCAD screen and needs coloured lines, so switch "
        "'Monochrome' off with it. Transparent paints nothing behind the "
        "drawing. Drawing default is what the drawing asks for, which for a "
        "model is usually black.")),
    "trim_cb": Topic("Ignore stray objects", "--trim-outliers"),
    "outlier_spin": Topic("How far is stray", "--outlier-factor"),
    # -- Engine --------------------------------------------------------
    "strategy_combo": Topic("Order of the engines", "--strategy"),
    "backend_combo": Topic("One engine only", "--backend"),
    "acc_edit": Topic("AutoCAD core console", "--accoreconsole"),
    "timeout_spin": Topic("Time limit", "--timeout", (
        "How long one engine may work on one drawing. After that it is "
        "stopped and the next engine tries. A file that ran out of time in "
        "all of them is set aside and gets one more try at the end with four "
        "times the limit.")),
    "accscript_edit": Topic("Own AutoCAD script", "--accore-script"),
    "acccmd_combo": Topic("AutoCAD plot command", "--accore-command"),
    "acclang_edit": Topic("Language of AutoCAD", "--accore-lang"),
    "pc3_edit": Topic("Plotter configuration", "--acad-pc3"),
    "device_edit": Topic("Plot device", "--acad-device"),
    "probe_spin": Topic("Time limit for the device test",
                        "--acad-probe-timeout"),
    "oda_edit": Topic("ODA File Converter", "--oda-exe"),
    "exclude_edit": Topic("Leave out folders", "--exclude"),
    "acadwin_combo": Topic("AutoCAD window", "--acad-window"),
    "calib_cb": Topic("Measure the plot device", "--no-accore-calibrate"),
    "accoremode_combo": Topic("How the core console is driven",
                              "--accore-mode"),
    "attach_cb": Topic("Use the running AutoCAD", "--acad-attach"),
    "acadrecycle_spin": Topic("Restart AutoCAD", "--acad-recycle-after"),
    "backend_view": Topic("Engines on this computer", "--probe", (
        "What was found on this computer: which engines can be used, and for "
        "the others what is missing.")),
    "Re-probe": Topic("Look again", "--probe", (
        "Looks for the engines again, for example after installing one while "
        "this window was open.")),
    # -- Performance ---------------------------------------------------
    "par_combo": Topic("How many files at once", "--workers", (
        "Automatic uses the share of the processor cores set below. 'The "
        "number on the first tab' uses the figure beside the Convert button. "
        "Serial converts one file after the other, which needs the least "
        "memory.")),
    "core_pct_spin": Topic("Share of the cores", "--workers", (
        "With 'Automatic': the share of the processor cores used for "
        "converting. 75 % leaves room for other work on the computer; 100 % "
        "is faster while you are away.")),
    "acadworkers_spin": Topic("AutoCAD consoles at once",
                              "--autocad-workers"),
    "secondtry_cb": Topic("Second try", "--no-second-try"),
    "recycle_spin": Topic("Replace workers", "--recycle-after"),
    "verboselibs_cb": Topic("Library detail", "--verbose-libs"),
    "logfile_edit": Topic("Log file", "--log-file"),
    "mem_cb": Topic("Log the memory in use", "--report-memory", (
        "Writes the memory in use to the log after every ten files. Useful "
        "when a long run gets slower or the computer runs out of memory.")),
    # -- Finish --------------------------------------------------------
    "manifest_cb": Topic("Lists of the results", "--no-manifest"),
    "merge_cb": Topic("One PDF of everything", "--merge"),
    "bookmark_combo": Topic("Bookmarks of the merged PDF",
                            "--merge-bookmarks"),
    "archive_cb": Topic("Pack the output", "", (
        "Packs the whole output folder into one archive when everything is "
        "converted, for handing it on. The folder itself stays.")),
    "archive_fmt": Topic("Kind of archive"),
    "archive_edit": Topic("Name of the archive"),
    # -- Lower half ----------------------------------------------------
    "Skip": Topic("Skip this file", "", (
        "Stops this file at once and goes on with the next. The file goes to "
        "'Set aside' and is tried again after all others, or when you ask "
        "for it there.")),
    "table": Topic("Results", "", (
        "One line for each finished file: how it ended, which engine made "
        "the page, how long it took and what there is to know about it. "
        "'Incomplete' means that something of the drawing is missing from "
        "the page.")),
    "AsideTable": Topic("Files set aside", "", (
        "Files you skipped and files that ran out of time. They are tried "
        "again after all others. The list is also written to the output "
        "folder, so that it can be loaded with 'Add from list...' later.")),
    "Try selected now": Topic("Try again now"),
    "Remove selected": Topic("Do not try again"),
    "log_view": Topic("Detailed log", "--verbose", (
        "Everything the program reports while it works. The newest line is "
        "at the end.")),
    "Open log in window": Topic("Log in its own window", "", (
        "Shows the log in a window of its own that can stay open beside this "
        "one, and can be copied or saved from there.")),
    "Clear": Topic("Empty the log", "", (
        "Empties the log on this page. A log file on disk is not touched.")),
    "Save log...": Topic("Save the log", "--log-file", (
        "Saves the log shown here as a text file.")),
    "command_view": Topic("The same on the command line"),
    "Copy command": Topic("Copy the command", "", (
        "Copies the command line to the clipboard, ready to paste into "
        "PowerShell or a terminal.")),
    "dry_btn": Topic("Dry run", "--dry-run"),
    "run_btn": Topic("Convert", "", (
        "Starts converting everything in the list with the settings of all "
        "tabs. The window stays usable meanwhile.")),
    "cancel_btn": Topic("Cancel", "", (
        "Stops at once, including the files being converted. PDFs already "
        "finished stay, and with 'Skip already-converted' the next run goes "
        "on from there.")),
}

CONTROLS = (QtWidgets.QAbstractButton, QtWidgets.QComboBox,
            QtWidgets.QAbstractSpinBox, QtWidgets.QLineEdit,
            QtWidgets.QAbstractItemView, QtWidgets.QPlainTextEdit)


# %% Which controls, and what they hold
def is_control(widget) -> bool:
    """Whether the user can set or press *widget*.

    Leaves out what Qt builds into its own widgets: the list of a combo box,
    the text field of a spin box, table headers and the arrows of a tab bar.
    """
    if not isinstance(widget, CONTROLS) or isinstance(
            widget, QtWidgets.QHeaderView):
        return False
    if widget.objectName().startswith("qt_"):
        return False
    inside = (QtWidgets.QComboBox, QtWidgets.QAbstractSpinBox,
              QtWidgets.QTabBar, QtWidgets.QAbstractItemView,
              QtWidgets.QMainWindow, QtWidgets.QHeaderView)
    above = widget.parentWidget()
    if type(widget) is QtWidgets.QAbstractButton:     # corner of a table
        return False
    if isinstance(widget, QtWidgets.QPushButton):     # Skip, in a table
        return True
    if isinstance(above, inside):
        return False
    # The pop-up list of a combo box sits in a private frame.
    return above is None or "QComboBoxPrivateContainer" not in \
        above.metaObject().className()


def value_of(widget) -> str:
    """What the control is set to, in words; empty if it holds no value."""
    if isinstance(widget, (QtWidgets.QCheckBox, QtWidgets.QRadioButton)):
        return "on" if widget.isChecked() else "off"
    if isinstance(widget, QtWidgets.QComboBox):
        return widget.currentText()
    if isinstance(widget, QtWidgets.QAbstractSpinBox):
        return widget.text()
    if isinstance(widget, QtWidgets.QLineEdit):
        return widget.text() or "empty"
    return ""


# %% The pop-up
class HelpPopup(QtWidgets.QDialog):
    """A small window that explains one control.  Escape closes it."""

    def __init__(self, parent) -> None:
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle("What is this?")
        self.view = QtWidgets.QTextBrowser()
        self.view.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.view.setOpenExternalLinks(False)
        close = QtWidgets.QPushButton("Close")
        close.clicked.connect(self.close)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)
        box = QtWidgets.QVBoxLayout(self)
        box.addWidget(self.view)
        box.addLayout(row)

    def explain(self, topic: Topic, text: str, default: str, now: str,
                near) -> None:
        """Fill the window and put it beside the control *near*."""
        parts = ["<h3>%s</h3>" % html.escape(topic.title)]
        for block in text.split("\n\n"):
            parts.append("<p>%s</p>" % html.escape(block).replace("\n", " "))
        rows = [("Default", default), ("Now", now),
                ("Command line", topic.option)]
        parts.append("<table cellspacing='4'>%s</table>" % "".join(
            "<tr><td><b>%s</b></td><td>%s</td></tr>"
            % (name, html.escape(value)) for name, value in rows if value))
        self.view.setHtml("".join(parts))
        self.view.document().setTextWidth(420)
        high = int(self.view.document().size().height())
        self.resize(460, min(520, high + 80))
        corner = near.mapToGlobal(QtCore.QPoint(0, near.height() + 6))
        screen = near.screen().availableGeometry()
        self.move(max(screen.left(), min(corner.x(),
                                         screen.right() - self.width())),
                  max(screen.top(), min(corner.y(),
                                        screen.bottom() - self.height())))
        self.show()
        self.raise_()


# %% Listening for F1, right-click and "What is this?"
class Helper(QtCore.QObject):
    """Connects the explanations with the window.

    Create it after the window is built and before remembered settings are
    loaded, because it notes the defaults.
    """

    def __init__(self, window) -> None:
        super().__init__(window)
        self.window, self.popup = window, HelpPopup(window)
        self.asking = False
        self.names = {id(w): name for name, w in vars(window).items()
                      if isinstance(w, QtWidgets.QWidget)}
        self.defaults = {}
        for widget in self.controls():
            self.defaults[id(widget)] = value_of(widget)
            self.add_tip(widget)
        QtWidgets.QApplication.instance().installEventFilter(self)

    def controls(self) -> list:
        """Every control of the window."""
        return [w for w in self.window.findChildren(QtWidgets.QWidget)
                if is_control(w) and not self.popup.isAncestorOf(w)]

    # -- finding the text ----------------------------------------------
    def topic(self, widget) -> Optional[Topic]:
        """The entry for one control."""
        name = self.names.get(id(widget))
        if name in TOPICS:
            return TOPICS[name]
        if isinstance(widget, QtWidgets.QTableWidget):
            return TOPICS["AsideTable"]
        caption = widget.text() if isinstance(
            widget, QtWidgets.QAbstractButton) else ""
        above = widget.parentWidget()
        while above is not None:
            if isinstance(above, QtWidgets.QGroupBox):
                found = TOPICS.get("%s@%s" % (
                    caption, above.title().split(" ")[0]))
                if found:
                    return found
            above = above.parentWidget()
        return TOPICS.get(caption)

    def add_tip(self, widget) -> None:
        """Give a control without a tool tip the text of its topic."""
        topic = self.topic(widget)
        if topic and topic.text and not widget.toolTip():
            # Rich text, because Qt breaks the lines of nothing else.
            widget.setToolTip("<p>%s</p>" % html.escape(topic.text))

    def text(self, widget) -> str:
        """The explanation of one control as plain text."""
        topic = self.topic(widget)
        return (topic.text if topic and topic.text else widget.toolTip())

    def control_at(self, widget):
        """The control that *widget* is, belongs to, or is the label of."""
        while widget is not None:
            if isinstance(widget, QtWidgets.QLabel) and widget.buddy():
                widget = widget.buddy()
            if is_control(widget) and self.topic(widget):
                return widget
            if widget is self.window:
                return None
            widget = widget.parentWidget()
        return None

    # -- showing it ----------------------------------------------------
    def show_for(self, widget) -> bool:
        """Open the pop-up for a control; ``False`` if there is none."""
        control = self.control_at(widget)
        if control is None:
            return False
        self.popup.explain(self.topic(control), self.text(control),
                           self.defaults.get(id(control), ""),
                           value_of(control), control)
        return True

    def ask(self) -> None:
        """Explain the next control that is clicked."""
        if not self.asking:
            self.asking = True
            QtWidgets.QApplication.setOverrideCursor(
                QtGui.QCursor(Qt.WhatsThisCursor))

    def stop_asking(self) -> None:
        """Back to the normal mouse pointer."""
        if self.asking:
            self.asking = False
            QtWidgets.QApplication.restoreOverrideCursor()

    def _menu(self, control, where) -> None:
        """The usual menu of a control, with "What is this?" at the end."""
        field = control
        if isinstance(control, QtWidgets.QAbstractSpinBox):
            field = control.findChild(QtWidgets.QLineEdit)
        menu = field.createStandardContextMenu() if hasattr(
            field, "createStandardContextMenu") else QtWidgets.QMenu(control)
        if menu.actions():
            menu.addSeparator()
        menu.addAction("What is this?").triggered.connect(
            lambda _=False: self.show_for(control))
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.popup(where)

    def eventFilter(self, target, event) -> bool:
        """See the module's description for what is caught."""
        kind = event.type()
        if kind not in (QtCore.QEvent.KeyPress, QtCore.QEvent.ContextMenu,
                        QtCore.QEvent.MouseButtonPress,
                        QtCore.QEvent.MouseButtonRelease) \
                or not isinstance(target, QtWidgets.QWidget) \
                or target.window() is not self.window:
            return False
        if kind == QtCore.QEvent.KeyPress:
            if self.asking and event.key() == Qt.Key_Escape:
                self.stop_asking()
                return True
            if event.key() == Qt.Key_F1 and not event.modifiers():
                under = QtWidgets.QApplication.widgetAt(QtGui.QCursor.pos())
                if under is None or under.window() is not self.window:
                    under = None
                return self.show_for(under) or self.show_for(
                    QtWidgets.QApplication.focusWidget())
            return False
        if self.asking:
            if kind == QtCore.QEvent.MouseButtonPress:
                self.show_for(target)
            elif kind == QtCore.QEvent.MouseButtonRelease:
                self.stop_asking()
            return True
        if kind == QtCore.QEvent.ContextMenu:
            control = self.control_at(target)
            if control is None:
                return False
            self._menu(control, event.globalPos())
            return True
        return False
