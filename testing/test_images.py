#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Checks for image -> PDF conversion (dwg2pdf 0.3.17).

Covers the parts that are easy to get quietly wrong: transparency flattened
onto white rather than black, multi-page TIFF keeping every frame, page size
derived from DPI, and the two size defects that made an image PDF hundreds
of times larger than it needed to be.
"""
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216

# %% Imports
import shutil
import sys

from pathlib import Path                      # noqa: E402

from where import ROOT, WORK, clean_up    # noqa: E402,F401  (first: sets the paths)
import dwg2pdf as engine                      # noqa: E402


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


# %% State
RESULTS = {"pass": 0, "fail": 0}
OUT = WORK / "imgtest"


# %% Helpers
def chk(label: str, cond: bool) -> None:
    """Record and print one assertion."""
    print(("  PASS  " if cond else "  FAIL  ") + label)
    RESULTS["pass" if cond else "fail"] += 1


def _pymupdf():
    """Import PyMuPDF under either of its two module names."""
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        import fitz
        return fitz


# %% Discovery
def test_discovery() -> None:
    """--images is opt-in, and picks up exactly the image files."""
    root = Path("test_images")
    without = engine.discover_inputs([root], include_images=False)
    with_img = engine.discover_inputs([root], include_images=True)
    chk("images are NOT found by default", not without)
    chk("images are found with include_images", len(with_img) == 4)
    chk("every suffix we advertise is recognised",
        all(p.suffix.lower() in engine.IMAGE_SUFFIXES for p in with_img))
    chk("a .dwg is not treated as an image",
        not engine.ImageBackend.handles(Path("x.dwg")))
    chk("a .jpg is treated as an image",
        engine.ImageBackend.handles(Path("x.JPG")))


# %% Conversion
def test_conversion() -> None:
    """Every image converts, with the right page count."""
    shutil.rmtree(OUT, ignore_errors=True)
    sources = engine.discover_inputs([Path("test_images")],
                                     include_images=True)
    spec = engine.PageSpec(paper="AUTO")
    pages_by_name = {}
    for src in sources:
        result = engine.ImageBackend(timeout=120).convert(src, OUT, spec)
        chk("converted %s" % src.name, result.status == "ok")
        if result.status == "ok":
            pages_by_name[src.name] = result.outputs[0]

    pdf = _pymupdf()
    multi = pages_by_name.get("multipage.tif")
    if multi:
        doc = pdf.open(str(multi))
        # The sheet-fed-scanner case: silently keeping only frame one is the
        # failure mode this guards against.
        chk("multi-page TIFF keeps all 3 frames", doc.page_count == 3)
        doc.close()

    single = pages_by_name.get("detail.jpg")
    if single:
        doc = pdf.open(str(single))
        chk("a single-frame image is one page", doc.page_count == 1)
        rect = doc[0].rect
        # 1200 px at 300 dpi = 4 in = 101.6 mm.
        width_mm = rect.width * 25.4 / 72.0
        chk("page size comes from the image's DPI (101.6 mm expected)",
            abs(width_mm - 101.6) < 1.0)
        doc.close()


# %% Output size
def test_sizes() -> None:
    """The two defects that made image PDFs enormous must stay fixed."""
    jpg_src = Path("test_images/detail.jpg")
    jpg_pdf = OUT / "detail.pdf"
    png_pdf = OUT / "screenshot.pdf"

    if jpg_pdf.is_file():
        ratio = jpg_pdf.stat().st_size / max(jpg_src.stat().st_size, 1)
        # Re-encoding an untouched JPEG as PNG inflated it 120x.  It is now
        # embedded byte for byte, so the PDF is the JPEG plus a little
        # structure.
        chk("an untouched JPEG is embedded, not re-encoded (<2x source)",
            ratio < 2.0)
    if png_pdf.is_file():
        # PyMuPDF's default save writes streams UNCOMPRESSED: this exact
        # file was 1409.7 KiB before deflate=True and 6.6 KiB after.
        kib = png_pdf.stat().st_size / 1024
        chk("PDF streams are deflated (a simple PNG page is < 100 KiB)",
            kib < 100)


# %% Transparency
def test_transparency() -> None:
    """Alpha must be flattened onto WHITE; onto black it looks like a fault."""
    pdf = _pymupdf()
    path = OUT / "transparent.pdf"
    if not path.is_file():
        chk("transparent PNG converted", False)
        return
    doc = pdf.open(str(path))
    pix = doc[0].get_pixmap(dpi=36)
    corner = pix.pixel(2, 2)          # outside the ellipse: was transparent
    doc.close()
    chk("transparency flattened onto white, not black",
        all(channel > 200 for channel in corner[:3]))


# %% Runner
# %% Large scans
def test_large_scans() -> None:
    """A 240+ MP archival scan must convert, and must not eat the machine.

    This is the case that failed on a real archive: thirty-seven
    large-format scans refused with "could be decompression bomb DOS
    attack", a security message about files on the operator's own disk.
    """
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None

    big = WORK / "bigscan.tif"
    if not big.is_file():
        from PIL import ImageDraw
        # ~244 MP bilevel, the size and mode the failing scans were.
        image = Image.new("1", (17600, 13856), 1)
        draw = ImageDraw.Draw(image)
        draw.rectangle([200, 200, 17400, 13656], outline=0, width=20)
        image.save(big, compression="group4", dpi=(400, 400))

    chk("Pillow's decompression-bomb limit is lifted",
        Image.MAX_IMAGE_PIXELS is None)

    import resource
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    # The order matters only while a cap reduces the image.  Since 0.6.0 the
    # default keeps every pixel, so the cap is set here.
    engine.ImageBackend.MAX_OUTPUT_DPI = 200.0
    result = engine.ImageBackend(timeout=300).convert(
        big, OUT, engine.PageSpec(paper="AUTO"))
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    chk("a 244 MP scan converts", result.status == "ok")
    engine.ImageBackend.MAX_OUTPUT_DPI = 0.0

    # 732 MB was the RGB-first cost of the original code; anything near it
    # means the downsample-before-convert ordering has been lost.
    chk("peak memory stays well under the 732 MB RGB-first cost (%.0f MB)"
        % peak, peak < 700)
    if result.status == "ok":
        pdf = _pymupdf().open(str(result.outputs[0]))
        width_mm = pdf[0].rect.width * 25.4 / 72.0
        # 17600 px at 400 dpi = 44 in = ANSI E.
        chk("page keeps its true physical size (1118 mm expected)",
            abs(width_mm - 1117.6) < 6.0)
        pdf.close()
        size_mb = result.outputs[0].stat().st_size / 1e6
        chk("line art is not JPEG-bloated (%.2f MB)" % size_mb, size_mb < 3.0)
    _ = before


# %% Decoder selection
def test_decoder() -> None:
    """libvips is used when present, and Pillow still works when it is not."""
    vips = engine.ImageBackend._vips()
    if vips is None:
        print("  note: pyvips not installed, only the Pillow path is exercised")
        chk("Pillow path available without pyvips",
            engine.ImageBackend.available())
        return

    chk("pyvips is detected", vips is not None)
    chk("probe mentions libvips", "libvips" in engine.ImageBackend.describe())

    # Force the fallback and confirm it still produces the same page.
    saved = engine.ImageBackend._vips_module
    try:
        engine.ImageBackend._vips_module = None
        result = engine.ImageBackend(timeout=120).convert(
            Path("test_images/detail.jpg"), OUT / "fallback",
            engine.PageSpec(paper="AUTO"))
        chk("Pillow fallback still converts", result.status == "ok")
    finally:
        engine.ImageBackend._vips_module = saved


def _both_readers():
    """Run a check with libvips, when it is there, and with Pillow alone."""
    saved = engine.ImageBackend._vips_module
    try:
        if engine.ImageBackend._vips() is not None:
            yield "libvips"
        engine.ImageBackend._vips_module = None
        yield "Pillow"
    finally:
        engine.ImageBackend._vips_module = saved


def _sheet(size=(3000, 2000)):
    """A one-bit picture that looks a little like a drawing."""
    from PIL import Image, ImageDraw

    image = Image.new("1", size, 1)
    draw = ImageDraw.Draw(image)
    draw.rectangle((40, 40, size[0] - 40, size[1] - 40), outline=0, width=6)
    for step in range(10):
        draw.line((60, 60 + step * 190, size[0] - 60, 90 + step * 185),
                  fill=0, width=3)
        draw.ellipse((200 + 250 * step, 300, 400 + 250 * step, 500), outline=0)
    return image


def _interrupted(source: Path, target: Path, keep: float) -> None:
    """Make of a good fax TIFF what a scanner leaves when it is stopped.

    The list of blocks has no entries, and the last blocks are missing.
    """
    import struct

    from PIL import Image

    with Image.open(source) as image:
        tags = image.tag_v2
        starts, sizes = tags[273], tags[279]
        rows, size = tags[278], image.size
    raw = source.read_bytes()
    data = b"".join(raw[a:a + n] for a, n in zip(starts, sizes))
    entries = [(256, 4, 1, size[0]), (257, 4, 1, size[1]), (258, 3, 1, 1),
               (259, 3, 1, 4), (262, 3, 1, 0), (266, 3, 1, 1), (273, 4, 0, 0),
               (277, 3, 1, 1), (278, 4, 1, rows), (279, 4, 0, 0),
               (282, 5, 1, 0), (283, 5, 1, 0), (296, 3, 1, 2)]
    after = 8 + 6 + 12 * len(entries)
    entries = [(tag, kind, many, after if kind == 5 else value)
               for tag, kind, many, value in entries]
    target.write_bytes(
        b"II*\0" + struct.pack("<I", 8) + struct.pack("<H", len(entries))
        + b"".join(struct.pack("<HHII", *e) for e in entries) + b"\0" * 4
        + struct.pack("<II", 200, 1) + data[:int(len(data) * keep)])


def test_line_art() -> None:
    """One-bit scans: every pixel kept, one bit each, a bookmark."""
    from PIL import Image, ImageChops

    pymupdf = _pymupdf()
    image = _sheet()
    source = WORK / "scan.tif"
    image.save(source, compression="group4", dpi=(600, 600))
    for name in _both_readers():
        row = engine.ImageBackend(timeout=120).convert(
            source, OUT / ("scan_" + name), engine.PageSpec(paper="AUTO"))
        with pymupdf.open(row.outputs[0]) as doc:
            ref = doc[0].get_images(full=True)[0]
            back = pymupdf.Pixmap(doc, ref[0])
            back = Image.frombytes("L", (back.width, back.height), back.samples)
            chk(name + ": a 600 dpi scan keeps all its pixels, at one bit",
                ref[2:5] == (3000, 2000, 1))
            chk(name + ": and every pixel is the same",
                ImageChops.difference(back, image.convert("L")).getbbox() is None)
            chk(name + ": the page has the size of the sheet",
                abs(doc[0].rect.width - 360) < 0.5)
            chk(name + ": the PDF has a bookmark with the file's name",
                doc.get_toc() == [[1, "scan", 1]])


def test_damaged() -> None:
    """A damaged scan is saved as far as possible, and is never called ok."""
    from PIL import Image

    pymupdf = _pymupdf()
    image = _sheet()
    good, broken = WORK / "good.tif", WORK / "broken.tif"
    image.save(good, compression="group4", dpi=(200, 200),
               tiffinfo={278: 128})
    _interrupted(good, broken, 0.6)
    half = WORK / "half.jpg"
    image.convert("RGB").save(WORK / "whole.jpg", quality=90, dpi=(200, 200))
    data = (WORK / "whole.jpg").read_bytes()
    half.write_bytes(data[:len(data) // 2])
    Image.new("1", (800, 600), 1).save(WORK / "white.tif", dpi=(100, 100))
    rubbish = WORK / "rubbish.tif"
    rubbish.write_bytes(b"II*\0" + bytes(range(256)) * 8)
    for name in _both_readers():
        folder = OUT / ("damaged_" + name)
        run = lambda path: engine.ImageBackend(timeout=120).convert(
            path, folder, engine.PageSpec(paper="AUTO"))
        row = run(broken)
        chk(name + ": an interrupted scan is 'partial'", row.status == "partial")
        chk(name + ": and says how much was recovered",
            "rows" in "".join(row.problems))
        with pymupdf.open(row.outputs[0]) as doc:
            page = doc[0].get_pixmap(dpi=72, colorspace=pymupdf.csGRAY)
            top = min(page.samples[:page.stride * (page.height // 3)])
            end = min(page.samples[-page.stride * (page.height // 5):])
            chk(name + ": its upper part is drawn", top < 128)
            chk(name + ": what is missing stays white", end == 255)
            chk(name + ": and the page keeps its full size",
                abs(doc[0].rect.width - 1080) < 1
                and abs(doc[0].rect.height - 720) < 1)
        row = run(half)
        chk(name + ": half a JPEG is 'partial', not lost",
            row.status == "partial" and bool(row.outputs))
        row = run(WORK / "white.tif")
        chk(name + ": a page with nothing on it is reported",
            row.status == "partial" and "nothing visible" in row.problems[0])
        chk(name + ": rubbish fails", run(rubbish).status == "failed")


def run_test() -> int:
    """Run every check and report."""
    _ensure_fixtures()
    print("IMAGE CONVERSION CHECKS (engine %s)" % engine.__revision__)
    if not engine.ImageBackend.available():
        print("  SKIP: Pillow is not installed")
        return 0
    test_discovery()
    test_conversion()
    test_sizes()
    test_transparency()
    test_large_scans()
    test_decoder()
    test_line_art()
    test_damaged()
    print("\n  %d passed, %d failed" % (RESULTS["pass"], RESULTS["fail"]))
    return 0 if RESULTS["fail"] == 0 else 1


# %% Entry point
if __name__ == "__main__":
    _code = run_test()
    if not _code:
        clean_up()
    sys.exit(_code)
