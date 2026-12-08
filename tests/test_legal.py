"""Every generator output must pass the deck-equivalent checks untouched:
the legaliser's last-resort removal is a safety net, not part of the design."""

import math

import numpy as np
import pytest

from gf180_chip_art import pdk
from gf180_chip_art.build import corner_bevel_boxes
from gf180_chip_art.legalize import legalize, offgrid, violations
from gf180_chip_art.patterns import Grating, Halftone, Posts, Recipe, Solid
from gf180_chip_art.swatch import catalogue, corner_swatch_grid, swatch_grid

PATTERNS = [
    ("Metal1", Solid()),
    ("Metal1", Grating(0.566, 90)), ("Metal1", Grating(0.673, 0)),
    ("Metal1", Grating(0.6, 45)), ("Metal1", Grating(0.9, 135)),
    ("Metal2", Halftone(0.2)), ("Metal2", Halftone(0.5)), ("Metal2", Halftone(0.85)),
    ("Metal2", Halftone(0.4, 1.346)), ("Metal3", Posts(1.0)),
    ("Metal5", Solid()), ("Metal5", Grating(1.132, 90, 0.35)),
    ("Metal5", Grating(1.2, 45)), ("Metal5", Halftone(0.6)),
]


def _random_art(seed, h=90, w=110, blob=7):
    """Blobby random per-pixel recipes: neighbours of every kind meet."""
    rng = np.random.default_rng(seed)
    coarse = rng.integers(0, len(PATTERNS) + 3, size=(h // blob + 1, w // blob + 1))
    idx = np.kron(coarse, np.ones((blob, blob), dtype=int))[:h, :w]
    # Ragged edges and single-pixel noise, the hard cases.
    noise = rng.random((h, w)) < 0.04
    idx[noise] = rng.integers(0, len(PATTERNS) + 3, size=noise.sum())
    grid = np.empty((h, w), dtype=object)
    for (r, c), k in np.ndenumerate(idx):
        if k >= len(PATTERNS):
            continue
        layer, pat = PATTERNS[k]
        extra = {}
        if layer != "Metal3" and k % 3 == 0:
            extra["Metal3"] = Solid()  # mixed: a tone under a pattern
        grid[r, c] = Recipe.of({layer: pat, **extra})
    return grid


@pytest.mark.parametrize("seed", range(4))
def test_random_mixtures_need_no_removal(seed):
    shapes, reports = legalize(_random_art(seed), 0.6)
    for rep in reports:
        assert rep.removed == 0, (rep.layer, rep.removed, rep.removed_area)
    for name, reg in shapes.items():
        assert violations(reg, pdk.layer(name)).is_empty()
        assert offgrid(reg) == 0


def test_swatch_needs_no_removal():
    grid, key = swatch_grid(tile_px=24, gap_px=6)
    assert len(key) == len(catalogue())
    _, reports = legalize(grid, 0.8)
    assert all(r.removed == 0 for r in reports)


def test_corner_swatch_fits_triangle_and_needs_no_removal():
    grid, key, keepout_boxes = corner_swatch_grid()
    assert len(key) == len(catalogue())
    for entry in key:
        assert entry["x_um"][0] + entry["y_um"][0] >= 176.0
    for bx0, by0, bx1, by1 in keepout_boxes:
        assert bx0 < bx1 and by0 < by1
        assert bx0 + by0 >= 176.0
    _, reports = legalize(grid, 0.8)
    assert all(r.removed == 0 for r in reports)


def test_slotting_breaks_large_plates():
    grid = np.empty((100, 100), dtype=object)
    grid[:, :] = Recipe.of({"Metal4": Solid()})
    shapes, reports = legalize(grid, 0.5)
    assert reports[0].slots > 0
    reg = shapes["Metal4"]
    half = pdk.snap(15)
    large = reg.sized(0, -half, 2).sized(-half, 0, 2)
    assert large.is_empty()


def test_pixel_smaller_than_rules_is_refused():
    grid = np.empty((10, 10), dtype=object)
    grid[:, :] = Recipe.of({"Metal5": Solid()})
    with pytest.raises(ValueError):
        legalize(grid, 0.3)


@pytest.mark.parametrize("layer,pat", PATTERNS)
def test_realised_geometry_respects_rules(layer, pat):
    lay = pdk.layer(layer)
    if isinstance(pat, Grating):
        p, w = pat.actual(lay)
        assert w >= lay.min_width - 1e-9
        assert p - w >= lay.min_space - 1e-9
    cov = pat.coverage(lay)
    assert 0 < cov <= 1
    if isinstance(pat, Halftone) and pat.level not in (0, 1):
        assert math.isclose(cov, pat.level, abs_tol=0.2)


def test_corner_bevel_boxes_stay_clear_of_se_and_nw_bevels():
    se_boxes = corner_bevel_boxes((166.0, 122.0), {"corner": "se", "max_y_minus_x": 113.0, "step_um": 2.0})
    assert se_boxes
    for bx0, by0, bx1, by1 in se_boxes:
        assert bx0 < bx1 and by0 < by1
        assert by1 - bx0 <= 113.0 + 1e-6

    nw_boxes = corner_bevel_boxes((171.0, 142.0), {"corner": "nw", "max_x_minus_y": 140.0, "step_um": 2.0})
    assert nw_boxes
    for bx0, by0, bx1, by1 in nw_boxes:
        assert bx0 < bx1 and by0 < by1
        assert bx1 - by0 <= 140.0 + 1e-6
