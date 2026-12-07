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
