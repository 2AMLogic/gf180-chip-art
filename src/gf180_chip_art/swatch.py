"""The calibration swatch: one tile per catalogue recipe.

The optics model's guesses (above all the unpublished passivation stack)
are replaced by photographing this cell on a real die under each view.
Tile *i* in the generated ``<cell>.json`` key is catalogue entry *i*, so a
photo can be read back into measured colours per recipe.
"""

from __future__ import annotations

import numpy as np

from .patterns import Grating, Halftone, Posts, Recipe, Solid

TOPS = ["Metal1", "Metal2", "Metal3", "Metal4", "Metal5"]


def catalogue() -> list[tuple[str, Recipe]]:
    out: list[tuple[str, Recipe]] = []
    # 1. Interference tones: each metal as the topmost reflector.
    for top in TOPS:
        out.append((f"solid {top}", Recipe.of({top: Solid()})))
    # 2. Halftone Metal5 over each lower tone and over the bare field:
    #    the top metal's brightness mixed with the colour underneath.
    for under in [None, "Metal1", "Metal2", "Metal3", "Metal4"]:
        for lvl in (0.25, 0.5, 0.75):
            m = {"Metal5": Halftone(lvl)}
            if under:
                m[under] = Solid()
            out.append((f"M5 {lvl:.0%} over {under or 'field'}", Recipe.of(m)))
    # 3. Line gratings: four orientations, pitches across the visible band
    #    for the usual 45-75 degree oblique light. Metal1 reaches the finest
    #    pitch; Metal5 is the brightest.
    for layer, pitches in (("Metal1", np.arange(0.5, 1.61, 0.1)),
                           ("Metal5", np.arange(1.0, 1.81, 0.1))):
        for angle in (0, 45, 90, 135):
            for p in pitches:
                out.append((f"{layer} grating {p:.2f} um {angle} deg",
                            Recipe.of({layer: Grating(round(float(p), 3), angle)})))
    # 4. Posts (2-D gratings), Metal1.
    for p in np.arange(0.6, 1.61, 0.1):
        out.append((f"Metal1 posts {p:.2f} um", Recipe.of({"Metal1": Posts(round(float(p), 3))})))
    # 5. Mixed: a grating on top of a solid lower tone.
    for p in (0.7, 1.0, 1.3):
        out.append((f"M1 grating {p} um over field / M3 tone",
                    Recipe.of({"Metal1": Grating(p, 45), "Metal3": Solid()})))
    return out


def swatch_grid(tile_px: int = 24, gap_px: int = 6, cols: int = 12):
    """Recipe per pixel for the swatch, plus the tile key."""
    cat = catalogue()
    rows = (len(cat) + cols - 1) // cols
    step = tile_px + gap_px
    h, w = rows * step + gap_px, cols * step + gap_px
    grid = np.empty((h, w), dtype=object)
    key = []
    for i, (name, rec) in enumerate(cat):
        r, c = divmod(i, cols)
        y, x = gap_px + r * step, gap_px + c * step
        grid[y:y + tile_px, x:x + tile_px] = rec
        key.append({"index": i, "row": r, "col": c, "name": name})
    return grid, key


def corner_swatch_grid(
    size_px: int = 220,
    tile_px: int = 10,
    gap_px: int = 3,
    margin_px: int = 3,
    pixel_um: float = 0.8,
):
    """Upper-right triangular staircase of all catalogue recipes for the NE corner marker pocket.

    At the default 220 x 220 pixels (176.0 x 176.0 um at 0.8 um/px), a 15-step
    upper-right staircase holds 15 * 16 / 2 = 120 square 8.0 x 8.0 um tiles on
    a 10.4 um pitch (all 118 catalogue recipes), with every tile and its 2.4 um
    PMNDMY/OBS staircase halo strictly inside ``x + y >= 180.8 um > 176.0 um``.
    """
    cat = catalogue()
    step = tile_px + gap_px
    max_steps = (size_px - 2 * margin_px - 2 * tile_px) // step + 1
    slots = [
        (row_step, col_from_right)
        for row_step in range(max_steps)
        for col_from_right in range(max_steps - row_step - 1, -1, -1)
    ]
    if len(slots) < len(cat):
        raise ValueError(
            f"corner swatch staircase fits {len(slots)} tiles, catalogue needs {len(cat)}"
        )

    grid = np.empty((size_px, size_px), dtype=object)
    key = []
    for idx, (name, rec) in enumerate(cat):
        j, i = slots[idx]
        r0 = margin_px + j * step
        c1 = size_px - margin_px - i * step
        c0 = c1 - tile_px
        grid[r0 : r0 + tile_px, c0:c1] = rec
        key.append(
            {
                "index": idx,
                "row_from_top": j,
                "col_from_right": i,
                "x_um": [round(c0 * pixel_um, 3), round(c1 * pixel_um, 3)],
                "y_um": [
                    round((size_px - (r0 + tile_px)) * pixel_um, 3),
                    round((size_px - r0) * pixel_um, 3),
                ],
                "name": name,
            }
        )

    # Non-overlapping Manhattan staircase boxes covering every tile + margin_px halo
    w_um = round(size_px * pixel_um, 6)
    keepout_boxes: list[tuple[float, float, float, float]] = []
    for idx_i, i in enumerate(range(max_steps - 1, -1, -1)):
        c1 = size_px - margin_px - i * step
        c0 = c1 - tile_px
        max_j = max_steps - 1 - i
        r1_bottom = margin_px + max_j * step + tile_px
        bx0 = round((c0 - margin_px) * pixel_um, 3)
        bx1 = w_um if i == 0 else round(((c1 + gap_px) - margin_px) * pixel_um, 3)
        by0 = round((size_px - r1_bottom - margin_px) * pixel_um, 3)
        by1 = w_um
        keepout_boxes.append((bx0, by0, bx1, by1))

    return grid, key, keepout_boxes
