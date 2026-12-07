"""Turn per-pixel recipes into DRC-legal shapes, one layer at a time.

The order of operations is what makes mixing strategies pixel by pixel safe:

1. For each layer, group the pixels by the pattern they ask for there and
   merge each group into a region.
2. Pull every group's region back from its *differently patterned*
   neighbours by the layer's wide-metal spacing. A solid area keeps its true
   edge against empty space; two patterns never meet closer than the rules
   allow, because each pattern stays inside its own pulled-back region.
3. Render each pattern into its region (patterns are globally anchored, so
   pixels of the same pattern join up).
4. Slot any metal that would contain a 30 x 30 um square (MSLOT.1).
5. Check width, space, wide-metal space, minimum area, grid and angle with
   the same primitives the PDK deck uses, and remove whatever still
   violates. Removal is reported, never silent.

The final word is still the PDK's own deck (``klt drc`` or the KLayout
runset), which CI runs on every generated cell.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

import klayout.db as db

from . import pdk
from .patterns import Pattern, Solid


@dataclass
class LayerReport:
    layer: str
    patterns: dict[str, int] = field(default_factory=dict)  # description -> pixels
    slots: int = 0
    removed: int = 0
    removed_area: float = 0.0
    coverage: float = 0.0


def pixels_to_region(mask_rows, pixel_dbu: int, height: int) -> db.Region:
    """Merge a boolean pixel mask (row 0 at the top) into a region of boxes.

    ``mask_rows`` is an iterable of (row_index, [(x0, x1), ...]) runs."""
    region = db.Region()
    for r, runs in mask_rows:
        y0 = (height - 1 - r) * pixel_dbu
        for x0, x1 in runs:
            region.insert(db.Box(x0 * pixel_dbu, y0, x1 * pixel_dbu, y0 + pixel_dbu))
    region.merge()
    return region


def _runs(mask):
    """Row runs of a 2-D boolean numpy array."""
    import numpy as np

    for r in range(mask.shape[0]):
        row = mask[r].astype(np.int8)
        if not row.any():
            continue
        d = np.diff(np.concatenate(([0], row, [0])))
        starts = np.flatnonzero(d == 1)
        ends = np.flatnonzero(d == -1)
        yield r, list(zip(starts.tolist(), ends.tolist()))


def slot(region: db.Region, lay: pdk.Layer, period_um: float = 20.0) -> tuple[db.Region, int]:
    """Cut slots into any part of ``region`` containing a 30 x 30 um square.

    Slots are thin cuts (the wide-metal spacing wide) on a ``period_um``
    grid, so no square of metal larger than the period survives."""
    half = pdk.snap(pdk.MAX_UNSLOTTED_UM / 2)
    large = region.sized(0, -half, 2).sized(-half, 0, 2).sized(0, half, 2).sized(half, 0, 2)
    if large.is_empty():
        return region, 0
    p = pdk.snap(period_um)
    t = pdk.snap_up(lay.wide_space)
    box = large.bbox()
    cuts = db.Region()
    for x in range((box.left // p) * p, box.right + p, p):
        cuts.insert(db.Box(x, box.bottom, x + t, box.top))
    for y in range((box.bottom // p) * p, box.top + p, p):
        cuts.insert(db.Box(box.left, y, box.right, y + t))
    cuts = cuts & large.sized(pdk.snap(1.0))
    n = cuts.count()
    return region - cuts, n


def violations(shapes: db.Region, lay: pdk.Layer) -> db.Region:
    """Polygons of ``shapes`` that a deck-equivalent check flags."""
    euclid = db.Metrics.Euclidian
    w = pdk.snap_up(lay.min_width)
    s = pdk.snap_up(lay.min_space)
    bad = db.Region()
    bad += shapes.width_check(w, False, euclid).polygons(1)
    bad += shapes.space_check(s, False, euclid).polygons(1)
    wide = shapes.not_interacting(shapes.edges().with_length(None, pdk.snap(pdk.WIDE_UM) + 5, False))
    if not wide.is_empty():
        others = shapes - wide
        bad += others.separation_check(wide, pdk.snap_up(lay.wide_space), False, euclid).polygons(1)
    min_area = int(math.ceil(lay.min_area / pdk.DBU_UM**2))
    bad += shapes.with_area(None, min_area, False)
    # Off-grid vertices and illegal angles.
    odd = shapes.edges().with_angle(0, True).with_angle(45, True) \
        .with_angle(90, True).with_angle(-45, True)
    bad += odd.extended(1, 1, 1, 1, False)
    return shapes.interacting(bad)


def offgrid(shapes: db.Region) -> int:
    n = 0
    for poly in shapes.each():
        for p in poly.each_point_hull():
            if p.x % pdk.GRID_DBU or p.y % pdk.GRID_DBU:
                n += 1
    return n


def legalize(pixel_recipes, pixel_um: float) -> tuple[dict[str, db.Region], list[LayerReport]]:
    """``pixel_recipes`` is a 2-D array of Recipe objects (or None).

    Returns the shapes per layer and a report per layer."""
    import numpy as np

    pixel_dbu = pdk.snap(pixel_um)
    if pixel_dbu <= 0:
        raise ValueError("pixel size rounds to zero on the 5 nm grid")
    h, w = pixel_recipes.shape

    # layer -> pattern -> boolean mask
    masks: dict[str, dict[Pattern, np.ndarray]] = defaultdict(dict)
    uniq = {}
    for idx, rec in np.ndenumerate(pixel_recipes):
        if rec is not None:
            uniq.setdefault(rec, []).append(idx)
    for rec, idxs in uniq.items():
        rows, cols = zip(*idxs)
        for layer_name, pat in rec.items:
            m = masks[layer_name].setdefault(pat, np.zeros((h, w), dtype=bool))
            m[list(rows), list(cols)] = True

    out: dict[str, db.Region] = {}
    reports: list[LayerReport] = []
    for layer_name in sorted(masks):
        lay = pdk.layer(layer_name)
        if pixel_dbu < pdk.snap_up(max(lay.min_width, lay.min_space)):
            raise ValueError(
                f"{layer_name}: pixel {pixel_um} um is smaller than the layer's minimum "
                f"width/space; use pixels of at least {max(lay.min_width, lay.min_space)} um")
        rep = LayerReport(layer_name)
        gutter_px = max(1, math.ceil(lay.wide_space / (pixel_dbu * pdk.DBU_UM) - 1e-9))
        layer_masks = masks[layer_name]
        for pat, m in layer_masks.items():
            rep.patterns[pat.describe(lay)] = int(m.sum())
        cleaned = clean_masks(layer_masks, lay, gutter_px)
        union = np.zeros((h, w), dtype=bool)
        shapes = db.Region()
        for pat, m in cleaned.items():
            union |= m
            clip = pixels_to_region(_runs(m), pixel_dbu, h)
            shapes += pat.render(clip, lay)
        shapes.merge()
        min_area = int(math.ceil(lay.min_area / pdk.DBU_UM**2))
        shapes = shapes.with_area(min_area, None, False)
        shapes, rep.slots = slot(shapes, lay)
        for _ in range(3):
            bad = violations(shapes, lay)
            if bad.is_empty():
                break
            rep.removed += bad.count()
            rep.removed_area += bad.area() * pdk.DBU_UM**2
            shapes = shapes - bad
        if offgrid(shapes):
            raise RuntimeError(f"{layer_name}: off-grid vertices survived legalisation")
        area = int(union.sum()) * (pixel_dbu * pdk.DBU_UM) ** 2
        rep.coverage = shapes.area() * pdk.DBU_UM**2 / area if area else 0.0
        out[layer_name] = shapes
        reports.append(rep)
    return out, reports


# -- pixel-level cleanup --------------------------------------------------------
def _shift(m, dy, dx):
    import numpy as np

    out = np.zeros_like(m)
    h, w = m.shape
    ys, yd = (slice(0, h - dy), slice(dy, h)) if dy >= 0 else (slice(-dy, h), slice(0, h + dy))
    xs, xd = (slice(0, w - dx), slice(dx, w)) if dx >= 0 else (slice(-dx, w), slice(0, w + dx))
    out[yd, xd] = m[ys, xs]
    return out


def dilate(m, r: int):
    """Chebyshev (square) dilation by r pixels."""
    out = m.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dy or dx:
                out |= _shift(m, dy, dx)
    return out


def erode(m, r: int):
    return ~dilate(~m, r)


def break_kisses(m):
    """Clear pixels until no two set pixels touch only at a corner (a
    zero-width neck or zero spacing to the deck's Euclidean checks)."""
    m = m.copy()
    while True:
        a, b, c, d = m[:-1, :-1], m[:-1, 1:], m[1:, :-1], m[1:, 1:]
        k1 = a & d & ~b & ~c
        k2 = b & c & ~a & ~d
        if not (k1.any() or k2.any()):
            return m
        m[1:, 1:] &= ~k1
        m[1:, :-1] &= ~k2


def _rank(pat, lay):
    from .patterns import Grating, Halftone, Posts

    if isinstance(pat, Solid):
        return (0, 0.0)
    if isinstance(pat, Halftone) and pat._geometry(lay)[0] == "holes":
        return (1, -pat.coverage(lay))
    if isinstance(pat, Grating):
        return (2, -pat.coverage(lay))
    return (3, -pat.coverage(lay))


def clean_masks(layer_masks, lay, gutter_px: int):
    """Per-pattern pixel masks for one layer, made safe to draw.

    Higher-ranked patterns (solid, then halftone sheets, gratings, dots) keep
    their pixels; a lower-ranked one gives up a gutter of ``gutter_px``
    pixels wherever it borders one already placed. Solid areas have gaps
    narrower than the gutter closed (so a notch never sits next to a wide
    plate), and every mask loses diagonal corner-kisses."""
    placed = None
    out = {}
    for pat in sorted(layer_masks, key=lambda p: _rank(p, lay)):
        m = layer_masks[pat].copy()
        if isinstance(pat, Solid) and gutter_px > 1:
            m = erode(dilate(m, gutter_px - 1), gutter_px - 1) | m
            m &= dilate(layer_masks[pat], gutter_px)  # never grow past its own halo
        if placed is not None:
            m &= ~dilate(placed, gutter_px)
        m = break_kisses(m)
        out[pat] = m
        placed = m.copy() if placed is None else (placed | m)
    return out


__all__ = ["legalize", "violations", "slot", "LayerReport", "Solid"]
