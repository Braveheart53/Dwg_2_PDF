#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Sheet rendering for dwg2pdf: viewports, page size, text layer, checks.

What this module adds to ezdxf's drawing add-on
-----------------------------------------------
1.  **Viewports that are not top views.**  ezdxf draws a paper-space
    VIEWPORT only when it looks straight down the z axis, and skips any
    other without failing.  The GBT weldment sheets look at a 3-D truss from
    the side, so their views came out empty.  Here the model is rotated into
    the view's own coordinate system first, after which every view IS a top
    view.

2.  **Views of R11 to R14 drawings.**  Those releases keep the view
    direction, height and centre in the extended data of the VIEWPORT (an
    ``ACAD`` record named ``MVIEW``), not in the VIEWPORT itself.  For
    R11/R12 files the DWG decoder drops that record altogether, so it is read
    here straight from the bytes of the drawing.

3.  **Page size from the drawing.**  The border is compared with the standard
    sheets; a match gives the exact sheet at the true scale.

4.  **A searchable text layer.**  ezdxf draws text as outlines, which look
    right and cannot be searched.  Every string is therefore written a second
    time, invisibly, on top of its own outline.  The outline is untouched.

5.  **Checks.**  A drawing that decoded badly still gives a PDF.  The report
    returned with every page says what is missing from it.

View transformation
-------------------
With view target :math:`\mathbf{t}`, unit view direction :math:`\hat{n}`
(from the target towards the eye) and the DXF arbitrary-axis basis
:math:`(\hat{u}, \hat{v}, \hat{n})`:

.. math::

    \hat{u} = \frac{\hat{a}\times\hat{n}}{|\hat{a}\times\hat{n}|},\quad
    \hat{v} = \hat{n}\times\hat{u},\quad
    \hat{a} = \begin{cases}\hat{y} & |n_x|,|n_y| < 1/64\\
                           \hat{z} & \text{otherwise}\end{cases}

a model point :math:`\mathbf{p}` has view coordinates

.. math::

    \mathbf{q} = \left[\hat{u}\;\hat{v}\;\hat{n}\right]^{T}
                 (\mathbf{p}-\mathbf{t})

and lands on the sheet at

.. math::

    \mathbf{s} = \mathbf{c}_{vp}
        + \frac{H_{vp}}{H_{view}}\left(R(\tau)\,\mathbf{q}_{xy}
        - \mathbf{c}_{view}\right)

where :math:`\tau` is the twist angle, :math:`H` the heights and
:math:`\mathbf{c}` the centres.
"""
# ============================================================================
# %% Header Info
# ============================================================================
# %%% Author Information
# @author: William W. Wallace
# Author Email: naval.antennas@gmail.com
# Work Phone: (304) 456-2216
# %%% Revisions
# %%%% 0.3.1: With dwg2pdf 0.8.1.  All lettering is drawn; whatever cannot be
#             drawn is reported.
# %%%% 0.3.0: With dwg2pdf 0.8.0.  Heights of R12 outlines, thickness, circles
#             and solids that hide, view layers inside blocks, title block.
# %%%% 0.2.0: With dwg2pdf 0.7.1.  A block on a frozen layer is hidden with all
# it contains; layers that do not plot are left out; compares the result with
# the extents AutoCAD stored.
# %%%% 0.1.0: First version, with dwg2pdf 0.6.0.
# ============================================================================
# %% Imports
# ============================================================================
from __future__ import annotations

import dataclasses
import logging
import math
import re
import struct
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

__author__ = "William W. Wallace"
__revision__ = "0.3.1"

_LOG = logging.getLogger("dwg2pdf")

MM_TO_POINTS = 72.0 / 25.4


# ============================================================================
# %% Report
# ============================================================================
@dataclasses.dataclass
class RenderReport:
    """What happened while one drawing was drawn.

    ``problems`` means something is missing from the page; the result is then
    "partial" and the next engine gets a chance.  ``notes`` are remarks about
    a page that is complete.
    """

    layouts: list[str] = dataclasses.field(default_factory=list)
    entities: int = 0
    primitives: int = 0
    views_total: int = 0
    views_drawn: int = 0
    text_items: int = 0
    page_sizes: list[str] = dataclasses.field(default_factory=list)
    problems: list[str] = dataclasses.field(default_factory=list)
    notes: list[str] = dataclasses.field(default_factory=list)

    def problem(self, text: str) -> None:
        """Record something missing, once."""
        if text not in self.problems:
            self.problems.append(text)

    def note(self, text: str) -> None:
        """Record a remark, once."""
        if text not in self.notes:
            self.notes.append(text)

    def score(self) -> tuple[int, int, int]:
        """Rank two imperfect results: fewer problems, then more drawn."""
        return (-len(self.problems), self.views_drawn, self.primitives)

    def as_dict(self) -> dict[str, Any]:
        """Plain dict for the manifest and the process boundary."""
        return dataclasses.asdict(self)


# ============================================================================
# %% Views of R11/R12 drawings, read from the DWG itself
# ============================================================================
@dataclasses.dataclass
class SavedView:
    """The view settings of one VIEWPORT."""

    vid: int
    center: tuple[float, float, float]      # on the sheet
    width: float
    height: float
    target: tuple[float, float, float]
    direction: tuple[float, float, float]
    twist_deg: float
    view_height: float
    view_center: tuple[float, float]
    mode: int = 0
    hide: bool = False
    frozen: tuple[str, ...] = ()


def _view_from_mview(points: list, reals: list, ints: list):
    """Decode an ``MVIEW`` record.  Returns ``None`` when it is incomplete.

    Order of the record, from the DXF reference: version, target, direction,
    twist, height, centre x, centre y, lens, front clip, back clip, view mode,
    circle zoom, fast zoom, UCS icon, snap, grid, snap style, iso pair, ...,
    hide-on-plot.  The three value types are collected separately, so only the
    order within one type matters.
    """
    if len(points) < 2 or len(reals) < 4:
        return None
    twist = math.degrees(reals[0]) % 360.0
    # A stored 2*pi means "no twist"; keep it from becoming a rotation by
    # 359.9999 degrees, which would switch on the slow path for nothing.
    if min(twist, 360.0 - twist) < 1e-3:
        twist = 0.0
    return dict(
        target=tuple(points[0]), direction=tuple(points[1]), twist_deg=twist,
        view_height=float(reals[1]), view_center=(reals[2], reals[3]),
        mode=int(ints[1]) if len(ints) > 1 else 0,
        hide=bool(ints[9]) if len(ints) > 9 else False,
    )


def r12_layer_names(data: bytes) -> list[str]:
    """Layer names of an R11/R12 drawing, in table order."""
    try:
        size, count, _flags, start = struct.unpack_from("<HHHI", data, 0x36)
        if not 33 <= size <= 512 or count > 32767:
            return []
        names = []
        for i in range(count):
            raw = data[start + i * size + 1: start + i * size + 33]
            if len(raw) < 32:
                return []
            names.append(raw.split(b"\0")[0].decode("cp1252", "replace"))
        return names
    except struct.error:
        return []


def r12_saved_views(path: Path) -> list[SavedView]:
    """Read every VIEWPORT's view settings from an R11/R12 drawing.

    The decoder reads this record but does not write it to the DXF, and for
    a drawing the decoder cannot open there is no DXF at all.  Checked
    against the decoder's own JSON output on the 16 example drawings that
    have views and that it can read: all 86 views identical.

    Returns an empty list for any other release.
    """
    try:
        data = Path(path).read_bytes()
    except OSError:
        return []
    if data[:6] not in (b"AC1009",):
        return []
    layers = r12_layer_names(data)
    views: list[SavedView] = []
    at = -1
    while True:
        at = data.find(b"MVIEW", at + 1)
        if at < 0:
            break
        # Fixed part before the text: type, flags, size(2), layer(2),
        # options(2), extra, data size(2), 0x01 + application(2), 0x00 + len.
        start = at - 16
        if start < 0 or data[start] != 24:       # 24 = VIEWPORT
            continue
        try:
            size = struct.unpack_from("<H", data, start + 2)[0]
            n_xdata = struct.unpack_from("<H", data, at - 7)[0]
            tail = data[start: start + size][-44:-2]
            cx, cy, cz, width, height, vid = struct.unpack("<5dH", tail)
            pos, end = at + 5, at - 5 + n_xdata
            points, reals, ints, frozen = [], [], [], []
            while pos < end:
                code = data[pos]
                pos += 1
                if code == 0:                    # text
                    pos += 1 + data[pos]
                elif code == 2:                  # brace
                    pos += 1
                elif code in (1, 3):             # application / layer index
                    if code == 3:
                        frozen.append(struct.unpack_from("<H", data, pos)[0])
                    pos += 2
                elif 10 <= code <= 13:
                    points.append(struct.unpack_from("<3d", data, pos))
                    pos += 24
                elif 40 <= code <= 42:
                    reals.append(struct.unpack_from("<d", data, pos)[0])
                    pos += 8
                elif code == 70:
                    ints.append(struct.unpack_from("<h", data, pos)[0])
                    pos += 2
                elif code == 71:
                    pos += 4
                else:
                    raise ValueError("unknown extended data type %d" % code)
        except (struct.error, ValueError, IndexError) as exc:
            _LOG.debug("%s: view record at %d not readable: %s",
                       Path(path).name, at, exc)
            continue
        decoded = _view_from_mview(points, reals, ints)
        if decoded is None:
            continue
        views.append(SavedView(
            vid=vid, center=(cx, cy, cz), width=width, height=height,
            frozen=tuple(layers[i] for i in frozen if i < len(layers)),
            **decoded))
    return views


# ============================================================================
# %% Put the view settings back into the document
# ============================================================================
def r12_elevations(path: Path) -> dict[Optional[int], float]:
    """Height of every flat outline (POLYLINE) in an R11/R12 drawing.

    LibreDWG reads this value but writes zero to the DXF, which moves the
    outline in every view from the side.  All other kinds of objects keep
    theirs (checked on the 122 R12 example drawings).

    Returns
    -------
    dict
        Handle -> elevation, for outlines whose elevation is not zero.  The
        key ``None`` stands for outlines stored without a handle.  Empty for
        any other release.
    """
    try:
        data = Path(path).read_bytes()
    except OSError:
        return {}
    if data[:6] != b"AC1009":
        return {}
    found: dict[Optional[int], float] = {}
    try:
        first, last, blocks, size = struct.unpack_from("<4I", data, 0x14)
        for at, end in ((first, last), (blocks, blocks + (size & 0xFFFFFF))):
            while at + 8 <= min(end, len(data)):
                kind, flags, length = struct.unpack_from("<BBH", data, at)
                if length < 4:
                    break
                if kind == 19 and flags & 0x04:     # POLYLINE with elevation
                    pos = at + 8                    # type..size, layer, options
                    if flags & 0x40:
                        extra = data[pos]
                        pos += 1
                        if extra & 2:               # extended data
                            pos += 2 + struct.unpack_from("<H", data, pos)[0]
                    pos += (flags & 1) + (flags & 2)    # colour, line type
                    height = struct.unpack_from("<d", data, pos)[0]
                    pos += 16 if flags & 8 else 8       # and thickness
                    handle = None
                    if flags & 0x20:
                        handle = int.from_bytes(
                            data[pos + 1: pos + 1 + data[pos]], "big")
                    if math.isfinite(height) and height:
                        found[handle] = height
                at += length
    except (struct.error, IndexError) as exc:
        _LOG.debug("%s: elevations not read to the end: %s",
                   Path(path).name, exc)
    return found


def restore_elevations(doc, found: dict[Optional[int], float],
                       report: "RenderReport") -> int:
    """Put outlines back at their height.  Returns how many were moved."""
    from ezdxf.math import Vec3

    moved = lost = 0
    for handle, height in found.items():
        entity = (None if handle is None
                  else doc.entitydb.get("%X" % handle))
        if entity is None or entity.dxftype() != "POLYLINE":
            lost += abs(height) > 1e-6
        elif entity.is_2d_polyline:
            before = entity.dxf.get("elevation", Vec3()).z
            if abs(before - height) > 1e-9 * max(1.0, abs(height)):
                entity.dxf.elevation = Vec3(0, 0, height)
                moved += 1
    if lost:
        report.problem("height of %d outline(s) not known" % lost)
    return moved


def _mview_from_xdata(viewport) -> Optional[tuple[dict, list[str]]]:
    """The view stored in a VIEWPORT's ``ACAD`` extended data, if any."""
    try:
        if not viewport.has_xdata("ACAD"):
            return None
        tags = viewport.get_xdata("ACAD")
    except Exception:                       # noqa: BLE001 - damaged xdata
        return None
    points, reals, ints, frozen, seen = [], [], [], [], False
    for code, value in tags:
        if code == 1000 and str(value) == "MVIEW":
            seen = True
        elif code == 1010:
            points.append(tuple(value))
        elif code == 1040:
            reals.append(float(value))
        elif code == 1070:
            ints.append(int(value))
        elif code == 1003:
            frozen.append(str(value))
    decoded = _view_from_mview(points, reals, ints) if seen else None
    return None if decoded is None else (decoded, frozen)


def _store(viewport, view: dict, frozen: Sequence[str]) -> None:
    """Write decoded view settings into the VIEWPORT's own attributes."""
    dxf = viewport.dxf
    dxf.view_target_point = view["target"]
    dxf.view_direction_vector = view["direction"]
    dxf.view_twist_angle = view["twist_deg"]
    dxf.view_height = view["view_height"]
    dxf.view_center_point = view["view_center"]
    viewport.frozen_layers = list(frozen)
    # Not DXF attributes: carried on the object for the report.
    viewport._d2p_mode = view["mode"]
    viewport._d2p_hide = view["hide"]


def restore_views(doc, saved: Sequence[SavedView] = ()) -> int:
    """Fill in missing view settings.  Returns how many were restored.

    Parameters
    ----------
    doc : ezdxf.document.Drawing
        Changed in place.
    saved : sequence of SavedView
        From :func:`r12_saved_views`; matched by position and size.  Views
        with no VIEWPORT on the sheet are added, which happens when the
        drawing had to be rebuilt.
    """
    restored = 0
    left = list(saved)
    sheets = [lay for lay in doc.layouts if lay.name.lower() != "model"]
    for sheet in sheets:
        for vp in sheet.query("VIEWPORT"):
            match = None
            for view in left:
                tol = 1e-6 * max(1.0, abs(view.width), abs(view.height))
                if (abs(vp.dxf.width - view.width) <= tol
                        and abs(vp.dxf.height - view.height) <= tol
                        and abs(vp.dxf.center.x - view.center[0]) <= tol
                        and abs(vp.dxf.center.y - view.center[1]) <= tol):
                    match = view
                    break
            if match is not None:
                left.remove(match)
                _store(vp, dataclasses.asdict(match), match.frozen)
                restored += 1
                continue
            if vp.dxf.hasattr("view_height") and doc.dxfversion >= "AC1015" \
                    and vp.dxf.hasattr("view_direction_vector"):
                continue
            decoded = _mview_from_xdata(vp)
            if decoded is not None:
                _store(vp, *decoded)
                restored += 1
    if left and sheets:
        sheet = max(sheets, key=len)
        for view in left:
            vp = sheet.new_entity("VIEWPORT", {
                "center": view.center, "width": view.width,
                "height": view.height, "status": max(1, view.vid),
                "id": view.vid})
            _store(vp, dataclasses.asdict(view), view.frozen)
            restored += 1
    return restored


# ============================================================================
# %% Hidden-line removal
# ============================================================================
def visible_parts(p0, p1, triangles, tolerance: float):
    """The parts of a line that no face covers.

    Parameters
    ----------
    p0, p1 : array_like of shape (3,)
        Ends of the line in view coordinates: x and y on the sheet, z
        towards the eye.
    triangles : dict of ndarray
        From :func:`prepare_triangles`.
    tolerance : float
        A face hides a line only when it is nearer by more than this.  Every
        edge of a mesh lies ON its own faces, so without a tolerance rounding
        would erase about half of them.

    Returns
    -------
    list of (float, float)
        Parameter ranges within 0..1 that stay visible.

    Notes
    -----
    Exact, not sampled.  On the line :math:`\\mathbf{p}(t) = \\mathbf{p}_0 +
    t(\\mathbf{p}_1-\\mathbf{p}_0)` both the distance to a triangle side,
    :math:`s_i(t)`, and the height of the triangle's plane above the line,
    :math:`h(t) = z_{plane}(t) - z(t)`, are linear in :math:`t`.  The covered
    part is the intersection of the four half-lines

    .. math:: s_1(t) > 0,\\; s_2(t) > 0,\\; s_3(t) > 0,\\; h(t) > \\epsilon
    """
    import numpy as np

    if triangles is None:
        return [(0.0, 1.0)]
    lo = np.minimum(p0, p1)
    hi = np.maximum(p0, p1)
    near = np.flatnonzero(
        (triangles["max"][:, 0] > lo[0]) & (triangles["min"][:, 0] < hi[0])
        & (triangles["max"][:, 1] > lo[1]) & (triangles["min"][:, 1] < hi[1])
        & (triangles["max"][:, 2] > lo[2] + tolerance))
    if not near.size:
        return [(0.0, 1.0)]
    # Four linear functions a + b*t per triangle, positive where covered.
    a = np.empty((near.size, 4))
    b = np.empty((near.size, 4))
    normal, offset = triangles["normal"][near], triangles["offset"][near]
    a[:, :3] = normal @ p0[:2] + offset
    b[:, :3] = normal @ (p1[:2] - p0[:2])
    # Stay a hair inside the triangle, so a line that only touches a side is
    # not cut into dust.
    a[:, :3] -= tolerance
    plane = triangles["plane"][near]
    a[:, 3] = plane[:, :2] @ p0[:2] + plane[:, 2] - p0[2] - tolerance
    b[:, 3] = plane[:, :2] @ (p1[:2] - p0[:2]) - (p1[2] - p0[2])
    with np.errstate(divide="ignore", invalid="ignore"):
        root = -a / b
    start = np.where(b > 0, root, np.where(b < 0, 0.0,
                                           np.where(a > 0, 0.0, np.inf)))
    stop = np.where(b < 0, root, np.where(b > 0, 1.0,
                                          np.where(a > 0, 1.0, -np.inf)))
    t0 = np.maximum(start.max(axis=1), 0.0)
    t1 = np.minimum(stop.min(axis=1), 1.0)
    keep = t1 - t0 > 1e-9
    if not keep.any():
        return [(0.0, 1.0)]
    # The two triangles of one face share a side, and staying a hair inside
    # each leaves a hairline gap between them.  It is not a gap in the face.
    gap = 10 * tolerance / max(float(np.hypot(*(p1[:2] - p0[:2]))), 1e-30)
    parts, at = [], 0.0
    for s, e in sorted(zip(t0[keep], t1[keep])):
        if s > at + (gap if at > 0.0 else 1e-9):
            parts.append((at, float(s)))
        at = max(at, float(e))
        if at >= 1.0:
            break
    if at < 1.0 - 1e-9:
        parts.append((at, 1.0))
    return parts


def prepare_triangles(triangles: Sequence):
    """Precompute what :func:`visible_parts` needs.  ``None`` if no faces.

    *triangles* is a sequence of three (x, y, z) corners each.  Faces seen
    edge-on cover nothing and are dropped.
    """
    import numpy as np

    if not len(triangles):
        return None
    tri = np.asarray(triangles, dtype=float).reshape(-1, 3, 3)
    ab = tri[:, 1] - tri[:, 0]
    ac = tri[:, 2] - tri[:, 0]
    area = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
    size = np.abs(tri - tri.mean(axis=1, keepdims=True)).max(axis=(1, 2))
    solid = np.abs(area) > 1e-9 * np.maximum(size, 1e-30) ** 2
    if not solid.any():
        return None
    tri, ab, ac, area = tri[solid], ab[solid], ac[solid], area[solid]
    # z = px*x + py*y + pz on each plane.
    px = (ab[:, 2] * ac[:, 1] - ac[:, 2] * ab[:, 1]) / area
    py = (ac[:, 2] * ab[:, 0] - ab[:, 2] * ac[:, 0]) / area
    pz = tri[:, 0, 2] - px * tri[:, 0, 0] - py * tri[:, 0, 1]
    # Unit normals of the sides, pointing inwards.
    side = np.roll(tri, -1, axis=1)[:, :, :2] - tri[:, :, :2]
    normal = np.stack((-side[:, :, 1], side[:, :, 0]), axis=2)
    normal *= np.sign(area)[:, None, None]
    normal /= np.maximum(np.linalg.norm(normal, axis=2, keepdims=True), 1e-30)
    offset = -(normal * tri[:, :, :2]).sum(axis=2)
    return {"min": tri.min(axis=1), "max": tri.max(axis=1), "normal": normal,
            "offset": offset, "plane": np.stack((px, py, pz), axis=1)}


# ============================================================================
# %% Front end: tilted views and text capture
# ============================================================================
@dataclasses.dataclass
class TextItem:
    """One string and where it stands, in drawing coordinates.

    ``origin`` is the left end of the baseline, ``along`` its right end and
    ``up`` the point one capital height above the origin.
    """

    text: str
    origin: tuple[float, float]
    along: tuple[float, float]
    up: tuple[float, float]


def sheet_views(layout) -> tuple[list, int]:
    """The views to draw on a sheet, and how many are switched off.

    The first VIEWPORT of a sheet stands for the sheet itself and is not a
    view.  It has the id 1; files without usable ids mark it by status 1.
    """
    ports = list(layout.query("VIEWPORT"))
    if any(vp.dxf.get("id", 0) == 1 for vp in ports):
        ports = [vp for vp in ports if vp.dxf.get("id", 0) != 1]
    else:
        ports.sort(key=lambda vp: vp.dxf.get("status", 0))
        if ports and ports[0].dxf.get("status", 1) == 1:
            ports = ports[1:]
    on = [vp for vp in ports
          if vp.dxf.get("status", 1) > 0
          and not int(vp.dxf.get("flags", 0) or 0) & 0x20000]
    return on, len(ports) - len(on)


def view_hides(vp) -> bool:
    """Whether a view asks for hidden lines to be removed when plotted."""
    return bool(getattr(vp, "_d2p_hide", False)
                or int(vp.dxf.get("flags", 0) or 0) & 0x800)


#: Aids for working on a model that AutoCAD does not put on paper.
NEVER_PLOTTED = ("LIGHT", "SUN", "CAMERA")


def lay_flat(entity) -> None:
    """Make a direction that is flat but for rounding exactly flat."""
    normal = entity.dxf.get("extrusion")
    if normal is not None and 0 < abs(normal[0]) + abs(normal[1]) \
            < 1e-6 * abs(normal[2]):
        entity.dxf.extrusion = (0, 0, math.copysign(1.0, normal[2]))


#: Objects that can have a thickness, and those that hide what is behind them
#: even without one (AutoCAD help, HIDE command).
BODIES = ("LINE", "CIRCLE", "ARC", "SOLID", "TRACE", "POLYLINE", "LWPOLYLINE")
CAPPED = ("CIRCLE", "SOLID", "TRACE")


def outline_of(entity) -> tuple[list, set[int], bool]:
    """Outline of a flat object in world coordinates.

    Returns
    -------
    tuple
        The points, the numbers of the points that are corners, and whether
        the outline is closed.  Curves are given as short straight pieces.
    """
    kind = entity.dxftype()
    if kind == "LINE":
        return [entity.dxf.start, entity.dxf.end], {0, 1}, False
    if kind in ("SOLID", "TRACE"):
        points = list(entity.wcs_vertices())
        return points, set(range(len(points))), True
    if kind == "CIRCLE":
        points = list(entity.vertices([k * 7.5 for k in range(48)]))
        return points, set(), True
    from ezdxf.path import make_path

    path = make_path(entity)
    points, corners = [path.start], {0}
    for piece in path.sub_paths():
        here = piece.start
        for command in piece.commands():
            points += list(_single(here, command).flattening(
                0.01, segments=8))[1:]
            corners.add(len(points) - 1)
            here = command.end
    closed = kind != "ARC" and bool(entity.is_closed)
    if closed and len(points) > 2 and points[0].isclose(points[-1],
                                                        abs_tol=1e-9):
        corners.discard(len(points) - 1)
        points.pop()
    return points, corners, closed


def _single(start, command):
    """A path that consists of one command."""
    from ezdxf.path import Command, Path as Outline

    path = Outline(start)
    if command.type == Command.CURVE4_TO:
        path.curve4_to(command.end, command.ctrl1, command.ctrl2)
    elif command.type == Command.CURVE3_TO:
        path.curve3_to(command.end, command.ctrl)
    else:
        path.line_to(command.end)
    return path


def _make_frontend(doc, backend, config, report: RenderReport,
                   texts: Optional[list[TextItem]], hidden_lines: bool):
    """Build the ezdxf front end used here.

    A factory, so that ezdxf is imported only when something is drawn; the
    GUI imports this module at start-up.
    """
    import ezdxf.bbox as ezbbox
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.properties import layer_key
    from ezdxf.math import OCS, Matrix44, Vec3

    class SheetContext(RenderContext):
        """AutoCAD's layer rules where ezdxf's differ.

        * A block on a FROZEN layer is hidden with all it contains.  On a
          layer that is only switched OFF, the objects in the block that have
          a layer of their own stay visible; ezdxf does that for both.
        * What AutoCAD does not plot is not drawn: layers marked as not
          plotting, and ``Defpoints`` always.
        """

        def __init__(self, source=None, **kwargs) -> None:
            self.frozen_keys: frozenset = frozenset() if source is None else \
                frozenset(layer_key(layer.dxf.name) for layer in source.layers
                          if layer.is_frozen())
            kwargs.setdefault("export_mode", True)
            super().__init__(source, **kwargs)

        def from_viewport(self, vp):
            made = super().from_viewport(vp)
            if made is not self:
                made.frozen_keys = self.frozen_keys | {
                    layer_key(name) for name in vp.frozen_layers}
            return made

        def resolve_layer_properties(self, layer):
            found = super().resolve_layer_properties(layer)
            if layer_key(layer.dxf.name) == "defpoints":
                found.is_visible = False
            return found

        def resolve_visible(self, entity, *, resolved_layer=None):
            if entity.dxftype() == "INSERT" and layer_key(
                    resolved_layer or self.resolve_layer(entity)
                    ) in self.frozen_keys:
                return False
            return super().resolve_visible(entity,
                                           resolved_layer=resolved_layer)

    class SheetFrontend(Frontend):
        """ezdxf front end that can also look at the model sideways."""

        def __init__(self) -> None:
            super().__init__(SheetContext(doc), backend, config=config,
                             bbox_cache=ezbbox.Cache())
            #: (direction, target) -> [(rotated copy, bounding box), ...]
            self._rotated: dict = {}
            #: Lists of edges and faces while a view with hidden lines
            #: removed is being collected, else ``None``.
            self._edges: Optional[list] = None
            self._faces: list = []
            #: What is missing from the page -> the objects, each once.
            self.lost: dict[str, set] = {}
            if texts is not None:
                self._capture_text()

        def draw_entities_callback(self, ctx, entities) -> None:
            """Use the view's own layer settings for all it shows.

            ezdxf goes back to the settings of the whole drawing for the
            contents of a block, so a layer frozen in one view only was
            still drawn there when the object was part of a block.
            """
            before, self.ctx = self.ctx, ctx
            try:
                super().draw_entities_callback(ctx, entities)
            finally:
                self.ctx = before

        # -- lettering that ezdxf leaves out ---------------------------
        def draw_text_entity(self, entity, properties) -> None:
            """Lettering in space, and lettering that only seems to be.

            ezdxf leaves out all text that does not lie flat, and calls a
            text tilted as soon as its direction is not exactly (0, 0, 1).  In
            many drawings it is (2e-17, 2e-17, 1), so whole parts lists were
            missing.
            """
            lay_flat(entity)
            super().draw_text_entity(entity, properties)

        def draw_mtext_entity(self, entity, properties) -> None:
            lay_flat(entity)
            super().draw_mtext_entity(entity, properties)

        def draw_text_entity_3d(self, entity, properties) -> None:
            """Text seen at an angle, drawn as outlines in space."""
            from ezdxf.addons.text2path import make_path_from_str

            words = entity.plain_text()
            if not words.strip():
                return
            high = float(entity.dxf.height)
            outline = make_path_from_str(
                words, self.get_font_face(properties), size=high,
                align=entity.get_align_enum(), length=entity.fit_length())
            if not len(outline):
                return
            box = ezbbox.BoundingBox(outline.control_vertices())
            turn = entity.wcs_transformation_matrix()
            letters = list(outline.transform(turn).sub_paths())
            facing = abs(turn.transform_direction(Vec3(0, 0, 1)).normalize().z)
            if facing < 1e-3:               # edge on: a line, as in AutoCAD
                for letter in letters:
                    self.pipeline.draw_path(letter, properties)
                return
            self.pipeline.draw_filled_paths(letters, properties)
            if texts is not None:
                m = self.pipeline.clipping_portal.transform_matrix(turn)
                o, a, u = m.transform_vertices((
                    Vec3(box.extmin.x, 0), Vec3(box.extmax.x, 0),
                    Vec3(box.extmin.x, high)))
                texts.append(TextItem(words.strip(), (o.x, o.y), (a.x, a.y),
                                      (u.x, u.y)))

        def draw_ole2frame_entity(self, entity, properties) -> None:
            """ezdxf draws a grey box for an embedded table or picture."""
            self.lose("embedded object (OLE)", entity)
            super().draw_ole2frame_entity(entity, properties)

        def draw_image_entity(self, entity, properties) -> None:
            """A picture that is linked and not there."""
            from ezdxf.addons.drawing.frontend import _find_image_path

            linked = entity.image_def
            where = self.ctx.document_dir
            if entity.dxf.flags & entity.SHOW_IMAGE and (
                    linked is None or where is None or not Path(
                        _find_image_path(where, linked.dxf.filename)).is_file()):
                self.lose("linked picture that was not found", entity)
            if linked is not None:
                super().draw_image_entity(entity, properties)

        def draw_composite_entity(self, entity, properties) -> None:
            """An external drawing (XREF) has no content here."""
            if entity.dxftype() == "INSERT":
                block = entity.block()
                if block is None or block.block.is_xref:
                    self.lose("external drawing that is not in the file"
                              if block is not None else "missing block", entity)
                    return
            super().draw_composite_entity(entity, properties)

        # -- text ------------------------------------------------------
        def _capture_text(self) -> None:
            pipeline, original = self.pipeline, self.pipeline.draw_text

            def draw_text(text, transform, properties, cap_height,
                          dxftype="TEXT"):
                original(text, transform, properties, cap_height, dxftype)
                clean = str(text).strip()
                if not clean:
                    return
                try:
                    from ezdxf.addons.drawing.pipeline import (
                        prepare_string_for_rendering)
                    shown = prepare_string_for_rendering(text, dxftype)
                    face = properties.font or pipeline.default_font_face
                    width = pipeline.text_engine.get_text_line_width(
                        shown, face, cap_height)
                    m = pipeline.clipping_portal.transform_matrix(transform)
                    p, a, u = m.transform_vertices(
                        (Vec3(0, 0), Vec3(width, 0), Vec3(0, cap_height)))
                except Exception as exc:    # noqa: BLE001 - only the overlay
                    _LOG.debug("no text overlay for %r: %s", clean[:40], exc)
                    return
                # A string outside its view is not on the sheet.
                portal = pipeline.clipping_portal
                if portal.is_active:
                    middle = (transform.transform(
                        Vec3(width / 2, cap_height / 2))).vec2
                    if portal.clip_point(middle) is None:
                        return
                texts.append(TextItem(shown.strip(), (p.x, p.y), (a.x, a.y),
                                      (u.x, u.y)))

            pipeline.draw_text = draw_text

        # -- meshes ----------------------------------------------------
        def draw_polyline_entity(self, entity, properties) -> None:
            """Polyface meshes, with invisible edges left invisible.

            A face record marks an edge as invisible by a negative corner
            number.  ezdxf draws every edge, which on sheet 121295_27_B
            alone adds 512 diagonals that AutoCAD does not plot.
            """
            if entity.dxftype() != "POLYLINE" \
                    or not entity.is_poly_face_mesh:
                if (self._edges is not None
                        and entity.dxftype() == "POLYLINE"
                        and entity.is_polygon_mesh):
                    from ezdxf.render import MeshBuilder
                    mesh = MeshBuilder.from_polyface(entity)
                    self._faces.extend(mesh.faces_as_vertices())
                super().draw_polyline_entity(entity, properties)
                return
            corners, faces = [], []
            for vertex in entity.vertices:
                if vertex.is_face_record:
                    faces.append([int(vertex.dxf.get(k, 0) or 0) for k in
                                  ("vtx0", "vtx1", "vtx2", "vtx3")])
                elif vertex.is_poly_face_mesh_vertex:
                    corners.append(Vec3(vertex.dxf.location))
            for record in faces:
                used = [i for i in record if i]
                if len(used) < 2 or max(map(abs, used)) > len(corners):
                    continue
                points = [corners[abs(i) - 1] for i in used]
                if self._edges is not None and len(points) > 2:
                    self._faces.append(points)
                for k, index in enumerate(used):
                    following = points[(k + 1) % len(points)]
                    if index > 0 and not (len(points) == 2 and k == 1):
                        self.pipeline.draw_line(points[k], following,
                                                properties)

        def draw_solid_entity(self, entity, properties) -> None:
            """3DFACE, SOLID and TRACE.

            AutoCAD fills a SOLID only when it is seen square on and hidden
            lines are not removed; otherwise it shows the outline.
            """
            corners = list(entity.wcs_vertices())
            if entity.dxftype() == "3DFACE":
                if self._edges is not None:
                    self._faces.append(corners)
            elif len(corners) > 2:
                normal = (corners[1] - corners[0]).cross(
                    corners[2] - corners[0])
                size = normal.magnitude
                if self._edges is not None or (
                        size > 0 and abs(normal.z) < 0.99999 * size):
                    for a, b in zip(corners, corners[1:] + corners[:1]):
                        self.pipeline.draw_line(a, b, properties)
                    return
            super().draw_solid_entity(entity, properties)

        # -- thickness and opaque flat objects -------------------------
        def draw_entity(self, entity, properties) -> None:
            """Draw an object, then its sides if it has a thickness.

            Thickness is how solids were drawn before there were solids: a
            plate is its outline with a thickness.  ezdxf ignores it, so in
            every view from the side a plate was a single line.
            """
            super().draw_entity(entity, properties)
            kind = entity.dxftype()
            if kind not in BODIES or (kind == "POLYLINE"
                                      and not entity.is_2d_polyline):
                return
            thick = float(entity.dxf.get("thickness", 0) or 0)
            hiding, capped = self._edges is not None, kind in CAPPED
            if not thick and not (hiding and capped):
                return
            try:
                points, corners, closed = outline_of(entity)
            except Exception as exc:            # noqa: BLE001
                report.problem("thickness of a %s not drawn: %s" % (kind, exc))
                return
            if len(points) < 2:
                return
            if hiding and capped:
                self._faces.append(points)
            if not thick:
                return
            shift = Vec3(entity.dxf.get("extrusion", (0, 0, 1))).normalize(thick)
            above = [q + shift for q in points]
            ring = list(range(len(points))) + ([0] if closed else [])
            if hiding:
                if capped:
                    self._faces.append(above)
                self._faces.extend([points[a], points[b], above[b], above[a]]
                                   for a, b in zip(ring, ring[1:]))
            if not hiding and math.hypot(shift.x, shift.y) < 1e-6 * abs(thick):
                return                      # seen from above: nothing to add
            if kind in ("CIRCLE", "ARC"):
                # A curved side shows where it turns away from the viewer.
                side = [q.x * shift.y - q.y * shift.x for q in points]
                corners = {side.index(min(side)), side.index(max(side)),
                           *(corners if kind == "ARC" else ())}
            self.pipeline.enter_entity(entity, properties)
            for a, b in zip(ring, ring[1:]):
                self.pipeline.draw_line(above[a], above[b], properties)
            for k in sorted(corners):
                self.pipeline.draw_line(points[k], above[k], properties)
            self.pipeline.exit_entity(entity)

        def lose(self, what: str, entity) -> None:
            """Note that something is missing from the page."""
            origin = entity.source_of_copy or entity
            self.lost.setdefault(what, set()).add(
                origin.dxf.get("handle") or id(origin))

        def skip_entity(self, entity, msg: str) -> None:
            """Nothing is left out silently.

            Hidden objects are meant to be missing, and AutoCAD does not show
            lettering without height or faces without corners either.  Every
            other reason means that the page is incomplete.  An object on a
            layer that is off, not frozen, still hides what is behind it.
            """
            super().skip_entity(entity, msg)
            kind = entity.dxftype()
            if kind not in NEVER_PLOTTED and msg not in (
                    "invisible", "text height too small",
                    "missing required vertex attribute"):
                self.lose(kind, entity)
            if (self._edges is None or msg != "invisible"
                    or kind not in (*BODIES, "3DFACE")
                    or entity.dxf.get("invisible", 0)
                    or layer_key(self.ctx.resolve_layer(entity))
                    in self.ctx.frozen_keys):
                return
            if kind in ("POLYLINE", "LWPOLYLINE") and not (
                    entity.dxf.get("thickness", 0) or kind == "POLYLINE" and (
                        entity.is_poly_face_mesh or entity.is_polygon_mesh)):
                return
            before = len(self._edges)
            self.draw_entity(entity, self.ctx.resolve_all(entity))
            del self._edges[before:]

        # -- hidden lines ----------------------------------------------
        def _draw_with_hiding(self, context, entities, crumb) -> None:
            """Draw *entities*, leaving out what lies behind a face.

            The pipeline still holds 3-D points at the moment a line is
            handed to it, so lines are collected there instead of drawn,
            compared with every face, and what remains visible is drawn.
            Text, points and fills are drawn as they come.
            """
            import copy as _copy

            import numpy as np

            pipeline = self.pipeline
            plain = (pipeline.draw_line, pipeline.draw_solid_lines,
                     pipeline.draw_path)
            edges: list = []
            self._edges, self._faces = edges, []

            def draw_line(start, end, properties):
                edges.append((Vec3(start), Vec3(end), _copy.copy(properties)))

            def draw_solid_lines(lines, properties):
                for start, end in lines:
                    draw_line(start, end, properties)

            def draw_path(path, properties):
                points = list(path.flattening(0.01, segments=8)) \
                    if path.has_curves else list(path.control_vertices())
                keep = _copy.copy(properties)
                for start, end in zip(points, points[1:]):
                    edges.append((Vec3(start), Vec3(end), keep))

            try:
                pipeline.draw_line = draw_line
                pipeline.draw_solid_lines = draw_solid_lines
                pipeline.draw_path = draw_path
                pipeline.draw_entities(context, entities)
            finally:
                (pipeline.draw_line, pipeline.draw_solid_lines,
                 pipeline.draw_path) = plain
                faces, self._edges, self._faces = self._faces, None, []
            triangles = []
            for face in faces:
                for k in range(1, len(face) - 1):
                    triangles.append((face[0].xyz, face[k].xyz,
                                      face[k + 1].xyz))
            ready = prepare_triangles(triangles)
            if edges:
                ends = np.array([(a.xyz, b.xyz) for a, b, _p in edges])
                tolerance = 1e-5 * max(1e-9, float(np.ptp(
                    ends.reshape(-1, 3), axis=0).max()))
            for (start, end, properties), pair in zip(
                    edges, ends if edges else ()):
                length = start.distance(end)
                for t0, t1 in visible_parts(pair[0], pair[1], ready,
                                            tolerance):
                    # Where faces cross, rounding leaves crumbs.  Only a
                    # REMAINDER can be a crumb; a short line that nothing
                    # covers is part of the drawing and stays.
                    if t1 - t0 < 1.0 and (t1 - t0) * length < crumb:
                        continue
                    plain[0](start.lerp(end, t0), start.lerp(end, t1),
                             properties)

        # -- views -----------------------------------------------------
        def draw_view(self, vp) -> bool:
            """Draw one view.  Returns ``False`` if it cannot be drawn."""
            height = vp.dxf.get("view_height") or 0.0
            if not (height > 0.0 and vp.dxf.width > 0 and vp.dxf.height > 0):
                return False
            hide = hidden_lines and view_hides(vp)
            if vp.is_top_view and not hide:
                before = len(getattr(backend, "records", ()))
                self.pipeline.draw_viewport(vp, self.ctx, self._bbox_cache)
                vp._d2p_records = len(getattr(backend, "records", ())) - before
                return True
            flat = vp.copy()
            flat.doc = vp.doc
            # From here on the model has been turned, so the view looks
            # straight down at it.
            flat.dxf.view_target_point = (0.0, 0.0, 0.0)
            flat.dxf.view_direction_vector = (0.0, 0.0, 1.0)
            flat.frozen_layers = list(vp.frozen_layers)
            limits = flat.get_modelspace_limits()
            if flat.dxf.view_twist_angle:
                # Generous: ezdxf's limits for a twisted view are not exact,
                # and the view is clipped to its frame afterwards anyway.
                cx, cy = (limits[0] + limits[2]) / 2, (limits[1] + limits[3]) / 2
                r = math.hypot(limits[2] - limits[0], limits[3] - limits[1])
                limits = (cx - r, cy - r, cx + r, cy + r)
            pipeline = self.pipeline
            before = len(getattr(backend, "records", ()))
            if not pipeline.enter_viewport(flat):
                return False
            try:
                context = self.ctx.from_viewport(flat)
                if hide:
                    self._draw_with_hiding(context, self._visible(vp, limits),
                                           crumb=1.5e-3 * height)
                else:
                    pipeline.draw_entities(context,
                                           self._visible(vp, limits))
            finally:
                pipeline.exit_viewport()
            vp._d2p_records = len(getattr(backend, "records", ())) - before
            return True

        def _visible(self, vp, limits) -> Iterable:
            """Model entities turned towards the viewer, inside *limits*."""
            n = Vec3(vp.dxf.view_direction_vector).normalize()
            t = Vec3(vp.dxf.get("view_target_point", (0, 0, 0)))
            key = (n.round(9), t.round(9))
            if key not in self._rotated:
                ocs = OCS(n)                # the DXF arbitrary-axis basis
                turn = Matrix44.translate(-t.x, -t.y, -t.z) @ Matrix44((
                    ocs.ux.x, ocs.uy.x, ocs.uz.x, 0.0,
                    ocs.ux.y, ocs.uy.y, ocs.uz.y, 0.0,
                    ocs.ux.z, ocs.uy.z, ocs.uz.z, 0.0,
                    0.0, 0.0, 0.0, 1.0))
                turned, lost = [], 0
                for entity in vp.doc.modelspace():
                    if entity.dxftype() == "VIEWPORT":
                        continue
                    try:
                        copy = entity.copy()
                        copy.doc = entity.doc
                        copy.transform(turn)
                        box = ezbbox.extents((copy,), fast=True)
                        if box.has_data and copy.is_supported_dxf_attrib(
                                "thickness") and copy.dxf.get("thickness", 0):
                            shift = Vec3(copy.dxf.get(
                                "extrusion", (0, 0, 1))).normalize(
                                    copy.dxf.thickness)
                            box.extend([box.extmin + shift,
                                        box.extmax + shift])
                    except Exception as exc:    # noqa: BLE001
                        lost += 1
                        _LOG.debug("cannot turn %s for a tilted view: %s",
                                   entity.dxftype(), exc)
                        continue
                    turned.append((copy, box))
                if lost:
                    report.problem("%d object(s) could not be turned into a "
                                   "tilted view" % lost)
                self._rotated[key] = turned
            x0, y0, x1, y1 = limits
            for copy, box in self._rotated[key]:
                if box.has_data and (box.extmin.x > x1 or box.extmax.x < x0
                                     or box.extmin.y > y1
                                     or box.extmax.y < y0):
                    continue
                yield copy

    return SheetFrontend()


# ============================================================================
# %% Page size from the drawing
# ============================================================================
#: Drafting scales tried for a border drawn at full size in model space, as
#: drawing units per paper unit.
SCALE_LADDER = (1, 2, 4, 8, 10, 12, 16, 20, 24, 32, 48, 64, 96, 100, 120, 192,
                240, 480, 0.5, 0.25)

#: A border may be this much smaller or larger than its sheet.
_SHEET_MIN, _SHEET_MAX = 0.86, 1.02
#: Proportions this close mean that an outline IS a sheet, drawn larger.
_SAME_SHAPE = 0.001
#: Largest enlargement of a paper space sheet that is still recognised.
_GROWN_MAX = 4.0


def match_sheet(width: float, height: float, sheets: dict,
                units_mm: Sequence[tuple[float, str]],
                scales: Sequence[float], grown: bool = False):
    """Find the standard sheet a border was drawn for.

    Parameters
    ----------
    width, height : float
        Size of the border, in drawing units.
    sheets : dict
        ``{name: (short side, long side)}`` in millimetres.
    units_mm : sequence of (float, str)
        Millimetres per drawing unit to try, best first.
    scales : sequence of float
        Drawing units per paper unit to try, best first.
    grown : bool
        Also recognise the outline of a sheet drawn too large, as some
        draughtsmen did in paper space to keep one view at true scale: 49.5 x
        38.25 inches is ANSI E times 1.125.  The proportions must then agree
        to a thousandth, and the largest sheet that is smaller wins.

    Returns
    -------
    tuple or None
        ``(name, page width mm, page height mm, mm per drawing unit on
        paper, explanation)``.

    Notes
    -----
    For border width :math:`w`, scale :math:`S` and unit :math:`\\mu` (mm)
    the ratio to a sheet of width :math:`W` is

    .. math:: r_w = \\frac{w\\,\\mu}{S\\,W}

    A sheet fits when :math:`0.86 \\le r_w, r_h \\le 1.02` and the two ratios
    agree within 0.06.  The first scale with a fit wins and, within it, the
    sheet with the smallest :math:`|1-r_w| + |1-r_h|`.
    """
    if not (width > 0 and height > 0):
        return None
    if grown:
        plain = match_sheet(width, height, sheets, units_mm, scales)
        if plain is not None:
            fit = [width * plain[3] / plain[1], height * plain[3] / plain[2]]
            if abs(fit[0] - fit[1]) <= 0.01:
                return plain
        best = None
        for unit, unit_name in units_mm[:1]:
            for name, (a, b) in sheets.items():
                if a <= 0 or b <= 0:
                    continue
                page = (max(a, b), min(a, b)) if width >= height \
                    else (min(a, b), max(a, b))
                times = width * unit / page[0]
                if (_SHEET_MAX < times <= _GROWN_MAX
                        and abs(height * unit / page[1] / times - 1)
                        <= _SAME_SHAPE
                        and (best is None or times < best[0])):
                    best = (times, name, page, unit, unit_name)
        if best is None:
            return plain
        times, name, page, unit, unit_name = best
        return (name, page[0], page[1], unit / times,
                "border %.4g x %.4g %s, %.4g times the sheet"
                % (width, height, unit_name, times))
    for scale in scales:
        if not scale > 0:
            continue
        for unit, unit_name in units_mm:
            best = None
            mm_w, mm_h = width * unit / scale, height * unit / scale
            for name, (a, b) in sheets.items():
                if a <= 0 or b <= 0:
                    continue
                page = (max(a, b), min(a, b)) if width >= height \
                    else (min(a, b), max(a, b))
                rw, rh = mm_w / page[0], mm_h / page[1]
                if not (_SHEET_MIN <= rw <= _SHEET_MAX
                        and _SHEET_MIN <= rh <= _SHEET_MAX
                        and abs(rw - rh) <= 0.06):
                    continue
                miss = abs(1 - rw) + abs(1 - rh)
                if best is None or miss < best[0] - 1e-9:
                    best = (miss, name, page)
            if best is not None:
                _, name, page = best
                return (name, page[0], page[1], unit / scale,
                        "border %.4g x %.4g %s at 1:%g"
                        % (width / scale, height / scale, unit_name, scale))
    return None


#: "D10306M019": the number of a drawing that starts with its size.
_NUMBERED = re.compile(r"^([A-F])\s?\d{5}[A-Z0-9-]*$")
#: "1=2", "SCALE: 1:5", "4 : 1".
_SCALED = re.compile(r"^(?:SCALE\W*)?(\d+(?:\.\d+)?)\s*[=:]\s*(\d+(?:\.\d+)?)$",
                     re.IGNORECASE)


def sheet_hints(texts: Sequence[TextItem]) -> tuple[list[str], list[float]]:
    """What the title block says about the sheet.

    B and D size have the same proportions, and so have A, C and E.  A border
    of 29.55 x 19.55 inches is therefore D at 1:1 as well as B at 1:2, and
    only the lettering can tell.

    Returns
    -------
    tuple
        Size letters, most likely first: the letter under the word SIZE, then
        letters that lead a drawing number, tallest lettering first.  And the
        stated scales, as drawing units per paper unit.
    """
    def height(item) -> float:
        return math.dist(item.origin, item.up)

    letters, scales = [], []
    single = [t for t in texts if len(t.text) == 1 and t.text in "ABCDEF"]
    for label in texts:
        if label.text.upper().strip(" .:") != "SIZE":
            continue
        reach = 6 * height(label)
        near = sorted((math.dist(label.origin, t.origin), t.text) for t in single
                      if math.dist(label.origin, t.origin) <= reach)
        letters += [text for _far, text in near[:1]]
    numbered = [(-height(t), _NUMBERED.match(t.text)) for t in texts]
    letters += [m.group(1) for _h, m in sorted(
        (pair for pair in numbered if pair[1]), key=lambda pair: pair[0])]
    for item in texts:
        found = _SCALED.match(item.text.strip())
        if found and float(found.group(1)) > 0 and float(found.group(2)) > 0:
            scales.append(float(found.group(2)) / float(found.group(1)))
    return list(dict.fromkeys(letters)), list(dict.fromkeys(scales))


def trimmed_box(backend, factor: float = 20.0, share: float = 0.02):
    """The extents of the drawing without a few far-flung strays.

    Works on what was DRAWN, not on the objects in the file.  Until 0.6.0 it
    counted objects, visible or not; on ``120524_01_B`` the whole sheet is one
    inserted block, which looked like one object far from seven others, so
    the sheet itself was cut away and the page came out blank.

    Parameters
    ----------
    factor : float
        How many times the typical spread away from the middle counts as
        stray.
    share : float
        Never leave out more than this share of the lines.  A group of
        hundreds of lines somewhere else is part of the drawing.

    Returns
    -------
    tuple
        ``(box or None, note)``; ``None`` means nothing was left out.
    """
    import numpy as np
    from ezdxf.math import BoundingBox2d, Vec2

    boxes = [b for b in (record.bbox() for record in backend.records)
             if b.has_data]
    if len(boxes) < 50:
        return None, ""
    data = np.array([(b.extmin.x, b.extmin.y, b.extmax.x, b.extmax.y)
                     for b in boxes])
    centre = (data[:, :2] + data[:, 2:]) / 2
    size = (data[:, 2:] - data[:, :2]).max(axis=1)
    middle = np.median(centre, axis=0)
    away = np.abs(centre - middle)
    spread = np.maximum(np.median(away, axis=0), 1e-9)
    stray = (away > factor * spread).any(axis=1)
    typical = np.percentile(size, 95)
    stray |= size > factor * max(typical, 1e-9)
    count = int(stray.sum())
    if not count or count > max(1, share * len(boxes)):
        return None, ""
    kept = data[~stray]
    low, high = kept[:, :2].min(axis=0), kept[:, 2:].max(axis=0)
    # Something large and long, such as a border line, may be "stray" by its
    # middle and still belong to the sheet.  It costs nothing to keep it.
    before = data[:, 2:].max(axis=0) - data[:, :2].min(axis=0)
    after = high - low
    if (after > 0.8 * before).all():
        return None, ""
    return (BoundingBox2d([Vec2(low), Vec2(high)]),
            "%d stray line(s) left outside the page; extents %.4g x %.4g -> "
            "%.4g x %.4g" % (count, *before, *after))


def page_is_blank(data: bytes) -> bool:
    """Whether a finished page shows nothing at all."""
    import pymupdf

    with pymupdf.open("pdf", data) as doc:
        page = doc[0]
        dpi = max(18, min(72, int(72 * 900 / max(page.rect.width,
                                                 page.rect.height))))
        return page.get_pixmap(dpi=dpi, alpha=False).is_unicolor


# ============================================================================
# %% Invisible text layer
# ============================================================================
#: Capital height of Helvetica as a share of the font size.
_CAP_SHARE = 0.718

#: Drafting symbols that the standard font encoding lacks, by nearest match.
_TEXT_MAP = str.maketrans({
    "\u2205": "\u00d8", "\u2300": "\u00d8", "\u03c6": "\u00f8",
    "\u2212": "-", "\u2264": "<=", "\u2265": ">=", "\u2220": "<",
    "\u21a7": " ", "\u2334": " ", "\u2335": " ", "\u25a1": " ",
    "\u2032": "'", "\u2033": '"',
})


def _pdf_string(text: str) -> bytes:
    """A PDF literal string in the WinAnsi encoding."""
    raw = text.translate(_TEXT_MAP).encode("cp1252", "replace")
    out = bytearray(b"(")
    for byte in raw:
        if byte in b"()\\":
            out += b"\\" + bytes([byte])
        elif byte < 32 or byte > 126:
            out += b"\\%03o" % byte
        else:
            out.append(byte)
    return bytes(out + b")")


def add_text_layer(doc, page, items: Iterable[TextItem]) -> int:
    """Write *items* on a page as invisible text (render mode 3).

    The items must be in PDF points with the origin at the top left of the
    unrotated page.  Nothing that is already on the page changes: the text
    goes into a content stream of its own, after the existing ones.

    Returns the number of strings written.
    """
    import pymupdf

    height = page.mediabox.height
    parts = [b"q BT 3 Tr"]
    count = 0
    for item in items:
        ux, uy = item.along[0] - item.origin[0], item.along[1] - item.origin[1]
        vx, vy = item.up[0] - item.origin[0], item.up[1] - item.origin[1]
        width, cap = math.hypot(ux, uy), math.hypot(vx, vy)
        text = " ".join(item.text.split())
        if not text or width < 1e-3 or cap < 1e-3 \
                or not all(map(math.isfinite, (width, cap, *item.origin))):
            continue
        size = cap / _CAP_SHARE
        natural = pymupdf.get_text_length(
            text.translate(_TEXT_MAP).encode("cp1252", "replace")
            .decode("cp1252"), "helv", size)
        stretch = 100.0 * width / natural if natural > 1e-6 else 100.0
        # Text space to page space.  y is negated because PDF counts it from
        # the bottom of the page.
        parts.append(b"/D2Ptx %.4f Tf %.3f Tz %.5f %.5f %.5f %.5f %.4f %.4f Tm "
                     b"%s Tj" % (
                         size, min(max(stretch, 1.0), 1000.0),
                         ux / width, -uy / width, vx / cap, -vy / cap,
                         item.origin[0], height - item.origin[1],
                         _pdf_string(text)))
        count += 1
    if not count:
        return 0
    parts.append(b"ET Q")
    _helvetica(doc, page)
    page.wrap_contents()
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, b"\n".join(parts))
    refs = " ".join("%d 0 R" % x for x in [*page.get_contents(), xref])
    doc.xref_set_key(page.xref, "Contents", "[%s]" % refs)
    return count


def _helvetica(doc, page) -> None:
    """Make Helvetica available to the page under the name ``D2Ptx``."""
    font = doc.get_new_xref()
    doc.update_object(font, "<</Type/Font/Subtype/Type1/BaseFont/Helvetica"
                            "/Encoding/WinAnsiEncoding>>")
    # Resources may be a separate object, and Font inside it another one.
    owner, key = page.xref, "Resources"
    kind, value = doc.xref_get_key(owner, key)
    if kind == "xref":
        owner, key = int(value.split()[0]), ""
    elif kind != "dict":
        doc.xref_set_key(owner, key, "<<>>")
    fonts = (key + "/Font") if key else "Font"
    kind, value = doc.xref_get_key(owner, fonts)
    if kind == "xref":
        owner, fonts = int(value.split()[0]), ""
    doc.xref_set_key(owner, (fonts + "/D2Ptx") if fonts else "D2Ptx",
                     "%d 0 R" % font)


# ============================================================================
# %% Draw one layout
# ============================================================================
def draw_layout(doc, layout, config, report: RenderReport, *,
                want_text: bool = True, hidden_lines: bool = True,
                tell=None):
    """Draw a layout, views included.

    *tell* is called with the share done so far, 0 to 1.

    Returns
    -------
    tuple
        ``(backend, texts)``: the recorded page and its strings, both in
        drawing coordinates.
    """
    from ezdxf.addons.drawing.pymupdf import PyMuPdfBackend

    backend = PyMuPdfBackend()
    texts: Optional[list[TextItem]] = [] if want_text else None
    front = _make_frontend(doc, backend, config, report, texts, hidden_lines)
    total, seen = max(1, len(layout)), [0]
    # On a sheet with views the views are most of the work.
    share = 0.3 if layout.name.lower() != "model" \
        and sheet_views(layout)[0] else 1.0

    def wanted(entity) -> bool:
        seen[0] += 1
        if tell is not None and seen[0] % 25 == 0:
            tell(share * min(1.0, seen[0] / total))
        return entity.dxftype() != "VIEWPORT"
    front.draw_layout(layout, finalize=False, filter_func=wanted)
    if layout.name.lower() != "model":
        views, off = sheet_views(layout)
        report.views_total += len(views)
        bad = hidden = perspective = clipped = empty = 0
        for number, vp in enumerate(views):
            if tell is not None:
                tell(share + (1.0 - share) * number / len(views))
            try:
                drawn = front.draw_view(vp)
            except Exception as exc:            # noqa: BLE001
                _LOG.warning("view %s of %s failed: %s: %s",
                             vp.dxf.get("id"), layout.name,
                             type(exc).__name__, exc)
                drawn = False
            if not drawn:
                bad += 1
                continue
            report.views_drawn += 1
            hidden += view_hides(vp)
            mode = int(getattr(vp, "_d2p_mode", vp.dxf.get("flags", 0) or 0))
            perspective += bool(mode & 1)
            clipped += bool(mode & 6)
            empty += not getattr(vp, "_d2p_records", 1)
        if bad:
            report.problem("%d of %d view(s) on %s could not be drawn"
                           % (bad, len(views), layout.name))
        if hidden:
            report.note(("%d view(s) drawn with hidden lines removed, as "
                         "the drawing asks" if hidden_lines else
                         "%d view(s) ask for hidden lines to be removed; "
                         "every line is shown") % hidden)
        if perspective:
            report.note("%d perspective view(s) drawn without perspective"
                        % perspective)
        if clipped:
            report.note("%d view(s) use a front or back clipping plane; "
                        "nothing is cut away" % clipped)
        if empty:
            report.note("%d view(s) show nothing" % empty)
        if off:
            report.note("%d view(s) are switched off in the drawing" % off)
    if front.lost:
        report.problem("not drawn: " + ", ".join(
            "%d %s" % (len(objects), what) for what, objects
            in sorted(front.lost.items())))
    front.pipeline.finalize()
    report.primitives += len(backend.records)
    return backend, texts or []


def finish_page(backend, texts: Sequence[TextItem], page, settings,
                render_box, *, title: str = "", dpi: int = 0) -> bytes:
    """Turn a recorded layout into a one-page PDF.

    Parameters
    ----------
    dpi : int
        0 keeps the page as vectors.  Anything else turns the picture into
        one image at that resolution; the text layer stays searchable.
    """
    import copy as _copy

    import pymupdf
    from ezdxf.addons.drawing import layout as dwg_layout
    from ezdxf.addons.drawing.pymupdf import get_coordinate_output_space

    if render_box is None:
        render_box = backend.player().bbox()
    if not render_box.has_data:
        raise ValueError("empty bounding box")

    # The placement ezdxf is about to use, worked out the same way it does,
    # so the text layer lands exactly on the outlines.
    placer = dwg_layout.Layout(render_box, flip_y=backend._init_flip_y)
    final = placer.get_final_page(page, settings)
    placed = _copy.copy(settings)
    placed.output_coordinate_space = get_coordinate_output_space(final)
    matrix = placer.get_placement_matrix(final, settings=placed,
                                         top_origin=True)

    data = backend.get_pdf_bytes(page, settings=settings,
                                 render_box=render_box)
    from ezdxf.math import Vec3

    def move(point):
        q = matrix.transform(Vec3(point[0], point[1]))
        return q.x, q.y

    items = [TextItem(t.text, move(t.origin), move(t.along), move(t.up))
             for t in texts]
    with pymupdf.open("pdf", data) as pdf:
        sheet = pdf[0]
        if dpi > 0:
            size = sheet.rect
            pix = sheet.get_pixmap(dpi=dpi, alpha=False)
            flat = pymupdf.open()
            flat_page = flat.new_page(width=size.width, height=size.height)
            flat_page.insert_image(flat_page.rect, pixmap=pix)
            del pix
            add_text_layer(flat, flat_page, items)
            out = flat
        else:
            add_text_layer(pdf, sheet, items)
            out = pdf
        if title:
            out.set_toc([[1, title, 1]])
            out.set_metadata({**(out.metadata or {}), "title": title})
        result = out.tobytes(garbage=3, deflate=True)
        if out is not pdf:
            out.close()
        return result


# ============================================================================
# %% Checks on the decoded drawing
# ============================================================================
def dxf_is_cut_off(path: Path) -> bool:
    """Whether a DXF file stops before its end marker.

    A decoder that hits a damaged table can stop writing and still report
    success.  Every complete text DXF ends with ``EOF``.
    """
    try:
        with open(path, "rb") as handle:
            head = handle.read(22)
            if head.startswith(b"AutoCAD Binary DXF"):
                return False
            handle.seek(0, 2)
            handle.seek(max(0, handle.tell() - 64))
            return b"EOF" not in handle.read()
    except OSError:
        return True


def check_document(doc, report: RenderReport) -> None:
    """Look for signs that the drawing was decoded badly."""
    loose = 0
    for block in doc.blocks:
        loose += sum(1 for e in block if e.dxftype() == "VERTEX")
    if loose:
        report.problem("%d polyline point(s) lost their polyline" % loose)


def beyond_stored_extents(doc, layout, box) -> str:
    """A remark when the drawing reaches past the extents AutoCAD stored.

    AutoCAD writes into every file how far the visible objects reach, and
    that value only ever grows until the drawing is regenerated.  Something
    drawn outside of it is something AutoCAD does not show.  This is how two
    sheets with blocks on frozen layers would have been noticed.
    """
    def usable(low, high) -> bool:
        try:
            values = [float(v) for v in (*tuple(low)[:2], *tuple(high)[:2])]
        except (TypeError, ValueError):
            return False
        return (all(math.isfinite(v) and abs(v) < 1e19 for v in values)
                and values[2] > values[0] and values[3] > values[1]
                # What a new drawing starts with, never brought up to date.
                and values not in ([0, 0, 420, 297], [0, 0, 12, 9]))

    pairs = []
    if layout.is_modelspace:
        pairs.append((doc.header.get("$EXTMIN"), doc.header.get("$EXTMAX")))
    else:
        dxf = layout.dxf_layout.dxf
        pairs.append((dxf.get("extmin"), dxf.get("extmax")))
        if len(doc.layouts) == 2:
            pairs.append((doc.header.get("$PEXTMIN"),
                          doc.header.get("$PEXTMAX")))
    for low, high in pairs:
        if not usable(low, high):
            continue
        size = max(high[0] - low[0], high[1] - low[1])
        over = max(low[0] - box.extmin.x, low[1] - box.extmin.y,
                   box.extmax.x - high[0], box.extmax.y - high[1]) / size
        if over > 0.02:
            return ("reaches %.0f %% past the extents AutoCAD stored; perhaps "
                    "something is shown that AutoCAD hides" % (100 * over))
        return ""
    return ""


def census(layout) -> Counter:
    """Entity types on a layout, most frequent first."""
    return Counter(e.dxftype() for e in layout)
