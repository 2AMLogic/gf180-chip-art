#!/usr/bin/env python3
"""Generate source/wafer_space_v2_key.png (9-band rainbow rocket + deep-ruby wafer dies filled with a 0.770 um grating)."""

from pathlib import Path
import numpy as np
from PIL import Image

HERE = Path(__file__).parent
V1_KEY = HERE.parent / "wafer_space/source/wafer_space_key.png"
OUT = HERE / "source/wafer_space_v2_key.png"

OLD_TILES = [
    (128, 0, 255), (64, 0, 255), (0, 96, 255), (0, 200, 255), (0, 255, 160),
    (96, 255, 0), (255, 224, 0), (255, 128, 0), (255, 16, 0),
]
RAINBOW = [
    (0.00, 0.13, (136, 32, 255)),
    (0.13, 0.25, (64,  64, 255)),
    (0.25, 0.38, (0,  144, 255)),
    (0.38, 0.50, (0,  216, 255)),
    (0.50, 0.62, (0,  244, 152)),
    (0.62, 0.74, (144, 255, 24)),
    (0.74, 0.85, (255, 216, 16)),
    (0.85, 0.93, (255, 112, 0)),
    (0.93, 1.01, (200, 0,   16)),
]


def main() -> None:
    orig = np.asarray(Image.open(V1_KEY).convert("RGB"))
    h, w, _ = orig.shape
    is_rocket = (orig[..., 0] == 255) & (orig[..., 1] == 48) & (orig[..., 2] == 72)
    is_die_int = (orig[..., 0] == 240) & (orig[..., 1] == 240) & (orig[..., 2] == 240)
    is_tile_out = np.zeros((h, w), dtype=bool)
    for r, g, b in OLD_TILES:
        is_tile_out |= (orig[..., 0] == r) & (orig[..., 1] == g) & (orig[..., 2] == b)

    out = orig.copy()
    out[is_tile_out] = (0, 0, 0)
    out[is_die_int] = (184, 0, 16)

    ry, rx = np.nonzero(is_rocket)
    proj = rx.astype(float) - ry.astype(float)
    p_min, p_max = proj.min(), proj.max()
    yy, xx = np.mgrid[0:h, 0:w]
    t_axis = 1.0 - np.clip(((xx.astype(float) - yy.astype(float)) - p_min) / max(1.0, (p_max - p_min)), 0.0, 1.0)
    for lo, hi, rgb in RAINBOW:
        out[is_rocket & (t_axis >= lo) & (t_axis < hi)] = rgb

    Image.fromarray(out).save(OUT, optimize=True)


if __name__ == "__main__":
    main()
