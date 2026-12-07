"""Patterns: what one layer does inside one ink's region.

A pattern turns a clip region (the pixels an ink owns on a layer, already
pulled back from its neighbours) into legal shapes. Three families, one per
optical mechanism:

* ``Solid``    - the layer is fully present. Colour comes from the thin-film
                 stack above whichever reflector is on top (interference).
* ``Halftone`` - a dot or hole screen at a chosen coverage. Changes how much
                 light the layer reflects (tone), and lets the layer below
                 show through.
* ``Grating``  - parallel lines at a pitch near the wavelength of light.
                 Colour comes from diffraction and changes with viewing angle.

Every pattern is anchored to the global origin, never to the region, so two
neighbouring pixels with the same pattern continue it seamlessly and a pattern
looks the same wherever it is placed. Every vertex lands on the 5 nm grid and
every edge is at 0, 45, 90 or 135 degrees.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import klayout.db as db

from . import pdk


def _drop_small(region: db.Region, min_area_um2: float) -> db.Region:
    min_area = int(math.ceil(min_area_um2 / (pdk.DBU_UM**2)))
    return region.with_area(min_area, None, False)


class Pattern:
    """Base class. Subclasses are frozen dataclasses so they hash: the
    legalizer groups pixels by (layer, pattern)."""

    def render(self, clip: db.Region, lay: pdk.Layer) -> db.Region:  # pragma: no cover
        raise NotImplementedError

    def coverage(self, lay: pdk.Layer) -> float:
        """Fraction of the area covered, as realised on the grid."""
        raise NotImplementedError  # pragma: no cover

    def describe(self, lay: pdk.Layer) -> str:  # pragma: no cover
        return type(self).__name__


@dataclass(frozen=True)
class Solid(Pattern):
    def render(self, clip, lay):
        return clip.dup()

    def coverage(self, lay):
        return 1.0

    def describe(self, lay):
        return "solid"


@dataclass(frozen=True)
class Halftone(Pattern):
    """A square screen with ``cell_um`` period at ``level`` coverage.

    Low coverage draws square dots; high coverage draws square holes in a
    solid sheet. Each is sized to the grid and clamped to the layer's minimum
    width and spacing, so the coverage actually realised is reported by
    :meth:`coverage` and can differ slightly from the requested ``level``.
    """

    level: float
    cell_um: float = 0.0  # 0 = the smallest legal cell for the layer
    offset: bool = False  # shift alternate rows by half a cell (hex-like)

    def _cell(self, lay):
        if self.cell_um:
            return pdk.snap(self.cell_um)
        # Smallest cell that still leaves room for a range of dot sizes.
        return pdk.snap_up(2 * (lay.min_width + lay.min_space))

    def _geometry(self, lay):
        """-> (mode, cell, size) with size the dot or hole edge, in dbu."""
        cell = self._cell(lay)
        wmin, smin = pdk.snap_up(lay.min_width), pdk.snap_up(lay.min_space)
        lvl = min(max(self.level, 0.0), 1.0)
        # Dot: needs size >= wmin, cell - size >= smin.
        dot = int(round(cell * math.sqrt(lvl) / pdk.GRID_DBU)) * pdk.GRID_DBU
        if lvl <= 0.5:
            size = max(wmin, min(dot, cell - smin))
            # Area too: a dot must meet the layer's minimum area.
            while (size * pdk.DBU_UM) ** 2 < lay.min_area and size < cell - smin:
                size += pdk.GRID_DBU
            return ("dots", cell, size)
        hole = int(round(cell * math.sqrt(1.0 - lvl) / pdk.GRID_DBU)) * pdk.GRID_DBU
        size = max(smin, min(hole, cell - wmin))
        return ("holes", cell, size)

    def coverage(self, lay):
        mode, cell, size = self._geometry(lay)
        frac = (size / cell) ** 2
        return frac if mode == "dots" else 1.0 - frac

    def render(self, clip, lay):
        if self.level <= 0.0:
            return db.Region()
        if self.level >= 1.0:
            return clip.dup()
        mode, cell, size = self._geometry(lay)
        box = clip.bbox()
        if box.empty():
            return db.Region()
        lattice = db.Region()
        i0, i1 = box.left // cell - 1, box.right // cell + 1
        j0, j1 = box.bottom // cell - 1, box.top // cell + 1
        inset = ((cell - size) // 2) // pdk.GRID_DBU * pdk.GRID_DBU
        for j in range(j0, j1 + 1):
            shift = (cell // 2) // pdk.GRID_DBU * pdk.GRID_DBU if (self.offset and j % 2) else 0
            y = j * cell + inset
            for i in range(i0, i1 + 1):
                x = i * cell + inset + shift
                lattice.insert(db.Box(x, y, x + size, y + size))
        if mode == "dots":
            # Whole dots only: a dot cut by the region edge would be a sliver.
            return lattice.inside(clip)
        # Whole holes only, and only where a full minimum-width rim of metal
        # remains between the hole and the region edge.
        rim = pdk.snap_up(lay.min_width)
        holes = lattice.inside(clip.sized(-rim))
        return clip - holes

    def describe(self, lay):
        mode, cell, size = self._geometry(lay)
        return (f"halftone {self.coverage(lay):.0%} ({mode} {size * pdk.DBU_UM:.3f} um"
                f" on {cell * pdk.DBU_UM:.3f} um)")


@dataclass(frozen=True)
class Grating(Pattern):
    """Parallel lines: ``pitch_um`` period, ``angle`` in {0, 45, 90, 135}
    degrees (the direction the lines run), ``duty`` the line fraction.

    For 45 and 135 degree lines the period is realised on the grid as a
    multiple of 10 nm along x, so the true perpendicular pitch is that over
    sqrt(2); :meth:`actual` reports what was built. Diagonal lines are cut
    into segments with square ends, so no acute corner ever appears where a
    line meets the edge of its region.
    """

    pitch_um: float
    angle: int = 0
    duty: float = 0.5

    def __post_init__(self):
        if self.angle % 180 not in pdk.LEGAL_ANGLES:
            raise ValueError(f"grating angle {self.angle} not in {pdk.LEGAL_ANGLES}")

    # -- geometry ---------------------------------------------------------
    def _ortho(self, lay):
        p = pdk.snap(self.pitch_um)
        w = max(pdk.snap_up(lay.min_width), pdk.snap(self.pitch_um * self.duty))
        if p - w < pdk.snap_up(lay.min_space):
            raise ValueError(
                f"{lay.name}: grating pitch {self.pitch_um} um at duty {self.duty} "
                f"leaves less than the {lay.min_space} um minimum space")
        return p, w

    def _diag(self, lay):
        g2 = 2 * pdk.GRID_DBU
        # Step of the line intercept c in y = +-x + c, a multiple of 10 nm.
        step = max(g2, int(round(self.pitch_um * math.sqrt(2) / (g2 * pdk.DBU_UM))) * g2)
        # Half-extent h of the perpendicular offset vector (h, -h): the line
        # width is 2*h*sqrt(2). h on the 5 nm grid keeps every corner on it.
        want_w = max(lay.min_width, self.pitch_um * self.duty)
        h = pdk.snap_up(want_w / (2 * math.sqrt(2)))
        width_um = 2 * h * math.sqrt(2) * pdk.DBU_UM
        pitch_um = step / math.sqrt(2) * pdk.DBU_UM
        if pitch_um - width_um < lay.min_space - 1e-9:
            raise ValueError(
                f"{lay.name}: diagonal grating pitch {self.pitch_um} um at duty "
                f"{self.duty} leaves less than the {lay.min_space} um minimum space")
        return step, h, pitch_um, width_um

    def actual(self, lay) -> tuple[float, float]:
        """(pitch_um, line_width_um) as realised on the grid."""
        if self.angle % 180 in (0, 90):
            p, w = self._ortho(lay)
            return p * pdk.DBU_UM, w * pdk.DBU_UM
        _, _, p, w = self._diag(lay)
        return p, w

    def coverage(self, lay):
        p, w = self.actual(lay)
        return w / p

    def describe(self, lay):
        p, w = self.actual(lay)
        return f"grating {p:.3f} um pitch, {w:.3f} um lines, {self.angle % 180} deg"

    # -- rendering --------------------------------------------------------
    def render(self, clip, lay):
        box = clip.bbox()
        if box.empty():
            return db.Region()
        a = self.angle % 180
        if a in (0, 90):
            return self._render_ortho(clip, lay, box, horizontal=(a == 0))
        return self._render_diag(clip, lay, box, rising=(a == 45))

    def _render_ortho(self, clip, lay, box, horizontal):
        p, w = self._ortho(lay)
        # A line occupies [k*p, k*p + w] across its run. Erode the region by
        # that span (intersection of translates finer than any gap) so that
        # where the line's lower edge is inside, its whole width is too.
        step = 50
        inner = clip.dup()
        for t in list(range(step, w, step)) + [w]:
            inner &= clip.moved(0, -t) if horizontal else clip.moved(-t, 0)
        edges = db.Edges()
        if horizontal:
            for k in range(box.bottom // p - 1, box.top // p + 2):
                edges.insert(db.Edge(box.left - p, k * p, box.right + p, k * p))
        else:
            for k in range(box.left // p - 1, box.right // p + 2):
                edges.insert(db.Edge(k * p, box.bottom - p, k * p, box.top + p))
        min_len = max(pdk.snap_up(lay.min_width),
                      int(math.ceil(lay.min_area / (w * pdk.DBU_UM) / pdk.GRID_UM)) * pdk.GRID_DBU)
        out = db.Region()
        for e in (edges & inner).each():
            if horizontal:
                xa, xb = sorted((e.p1.x, e.p2.x))
                if xb - xa >= min_len:
                    out.insert(db.Box(xa, e.p1.y, xb, e.p1.y + w))
            else:
                ya, yb = sorted((e.p1.y, e.p2.y))
                if yb - ya >= min_len:
                    out.insert(db.Box(e.p1.x, ya, e.p1.x + w, yb))
        return out

    def _render_diag(self, clip, lay, box, rising):
        step, h, _, _ = self._diag(lay)
        g2 = 2 * pdk.GRID_DBU
        # Pull the clip in so a line's full width fits wherever its centre
        # line does, then cut each centre line to the clip.
        inner = clip.sized(-h)
        if inner.is_empty():
            return db.Region()
        s = 1 if rising else -1
        # Intercepts: y = s*x + c. Range covering the box.
        corners = [(box.left, box.bottom), (box.left, box.top),
                   (box.right, box.bottom), (box.right, box.top)]
        cs = [y - s * x for x, y in corners]
        c0, c1 = min(cs) // step - 1, max(cs) // step + 1
        centre = db.Edges()
        for k in range(c0, c1 + 1):
            c = k * step
            x0, x1 = box.left - step, box.right + step
            centre.insert(db.Edge(x0, s * x0 + c, x1, s * x1 + c))
        segments = centre & inner
        min_len = max(lay.min_width, lay.min_area / (2 * h * math.sqrt(2) * pdk.DBU_UM))
        # Square-end gap along the line, in x: the ends must be min_space
        # apart measured along the line (a 45 degree run of dx is dx*sqrt(2)).
        min_gap_x = -(-int(math.ceil(lay.min_space / math.sqrt(2) / pdk.DBU_UM)) // g2) * g2
        by_line: dict[int, list[tuple[int, int]]] = {}
        for e in segments.each():
            xa, xb = sorted((e.p1.x, e.p2.x))
            # Snap ends inward to the 10 nm lattice so the square-end corners,
            # (x +- h, y -+ s*h), are on the 5 nm grid.
            xa = -(-xa // g2) * g2
            xb = (xb // g2) * g2
            by_line.setdefault(e.p1.y - s * e.p1.x, []).append((xa, xb))
        out = db.Region()
        for c, runs in by_line.items():
            kept: list[tuple[int, int]] = []
            for xa, xb in sorted(runs):
                if kept and xa - kept[-1][1] < min_gap_x:
                    xa = kept[-1][1] + min_gap_x  # trim this run's start
                if xb <= xa or (xb - xa) * math.sqrt(2) * pdk.DBU_UM < min_len:
                    continue
                kept.append((xa, xb))
            for xa, xb in kept:
                ya, yb = s * xa + c, s * xb + c
                # Offset vector perpendicular to the line: (h, -s*h).
                pts = [db.Point(xa + h, ya - s * h), db.Point(xb + h, yb - s * h),
                       db.Point(xb - h, yb + s * h), db.Point(xa - h, ya + s * h)]
                out.insert(db.Polygon(pts))
        return out


@dataclass(frozen=True)
class Posts(Pattern):
    """A square lattice of square posts: a two-dimensional grating.

    It diffracts along both lattice axes, so it shows colour from any of the
    four principal azimuths, where a line grating shows it from two.
    """

    pitch_um: float
    size_um: float = 0.0  # 0 = half the pitch

    def _ht(self, lay):
        size = self.size_um or self.pitch_um / 2
        return Halftone(level=(size / self.pitch_um) ** 2, cell_um=self.pitch_um)

    def render(self, clip, lay):
        return self._ht(lay).render(clip, lay)

    def coverage(self, lay):
        return self._ht(lay).coverage(lay)

    def describe(self, lay):
        mode, cell, size = self._ht(lay)._geometry(lay)
        return f"posts {size * pdk.DBU_UM:.3f} um on {cell * pdk.DBU_UM:.3f} um"


@dataclass(frozen=True)
class Recipe:
    """What one ink puts on each layer: a sorted tuple of (layer, pattern)."""

    items: tuple[tuple[str, Pattern], ...] = field(default_factory=tuple)

    @staticmethod
    def of(mapping: dict[str, Pattern]) -> "Recipe":
        for name in mapping:
            pdk.layer(name)
        return Recipe(tuple(sorted(mapping.items(), key=lambda kv: kv[0])))

    def layers(self):
        return dict(self.items)
