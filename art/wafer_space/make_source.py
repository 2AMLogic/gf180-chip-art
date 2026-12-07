#!/usr/bin/env python3
"""Colour the wafer.space template logo by part, for wafer_space.yaml.

The template ships its logo as one black-on-white image, so its parts cannot
be told apart by colour. This script segments it and paints each part a
distinct key colour that an ink in ``wafer_space.yaml`` matches exactly:

* the rocket, and its porthole (a white hole in the rocket);
* the planet: a circle fitted to the lower arc, whose stroke also claims the
  upper-left arc that the drawing joins to the orbit;
* the orbit: what is left of that joined piece;
* the wafer tiles: each of the nine square outlines takes the colour of the
  white interior it surrounds, so every die gets its own hue, and the
  interiors themselves become mirror-bright dies;
* the two stars;
* a dim radial glow inside the planet, whose brightness the glow ink turns
  into halftone coverage.

    python3 art/wafer_space/make_source.py   # writes source/wafer_space_key.png
"""

from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).parent
SRC = HERE / "source/wafer_space_logo.png"
OUT = HERE / "source/wafer_space_key.png"

KEY = {
    "rocket": (255, 48, 72),
    "porthole": (200, 200, 200),
    "planet": (48, 112, 255),
    "orbit": (255, 176, 48),
    "star": (255, 240, 160),
    "die": (240, 240, 240),
}
# One hue per tile, violet to red, in reading order across the wafer.
TILE_KEYS = [(128, 0, 255), (64, 0, 255), (0, 96, 255), (0, 200, 255), (0, 255, 160),
             (96, 255, 0), (255, 224, 0), (255, 128, 0), (255, 16, 0)]
GLOW_RGB = np.array([20, 50, 140], dtype=float)  # scaled by the glow's strength


def label(mask):
    lab = np.zeros(mask.shape, dtype=np.int32)
    n = 0
    h, w = mask.shape
    for y, x in zip(*np.nonzero(mask)):
        if lab[y, x]:
            continue
        n += 1
        lab[y, x] = n
        q = deque([(y, x)])
        while q:
            cy, cx = q.popleft()
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ny, nx = cy + dy, cx + dx
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not lab[ny, nx]:
                    lab[ny, nx] = n
                    q.append((ny, nx))
    return lab, n


def fit_circle(xs, ys):
    """Least-squares circle (Kasa fit)."""
    a = np.column_stack([xs, ys, np.ones_like(xs)])
    b = xs**2 + ys**2
    c = np.linalg.lstsq(a, b, rcond=None)[0]
    cx, cy = c[0] / 2, c[1] / 2
    return cx, cy, np.sqrt(c[2] + cx**2 + cy**2)


def main():
    im = np.asarray(Image.open(SRC).convert("RGBA"), dtype=float)
    lum = im[..., :3].mean(-1) * im[..., 3] / 255 + 255 * (1 - im[..., 3] / 255)
    dark = lum < 128
    lab, n = label(dark)
    comps = []
    for k in range(1, n + 1):
        ys, xs = np.nonzero(lab == k)
        comps.append((len(ys), k, xs, ys))
    comps.sort(reverse=True)
    # By size: rocket, planet-upper-arc+orbit, planet lower arc, two tile
    # groups, two stars (checked against the template image, 750 x 750).
    sizes = [c[0] for c in comps]
    assert len(comps) == 7, sizes
    (_, k_rocket, rx, ry), (_, k_joined, jx, jy), (_, k_lower, lx, ly) = comps[:3]
    tiles = [c[1] for c in comps[3:5]]
    stars = [c[1] for c in comps[5:7]]
    # The rocket reaches furthest right, the joined piece furthest left.
    assert rx.max() > jx.max() and jx.min() < lx.min()

    cx, cy, r = fit_circle(lx.astype(float), ly.astype(float))
    stroke = np.abs(np.hypot(lx - cx, ly - cy) - r).max() + 2.0

    h, w = dark.shape
    out = np.zeros((h, w, 3), dtype=np.uint8)
    yy, xx = np.mgrid[0:h, 0:w]
    dist = np.hypot(xx - cx, yy - cy)

    # The planet's glow: inside the ring, fading from the stroke inward.
    inside = dist < r - stroke
    t = np.clip((dist - 0.45 * r) / (0.55 * r - stroke), 0, 1)
    glow = (GLOW_RGB[None, None, :] * (0.25 + 0.75 * t[..., None] ** 2)).astype(np.uint8)
    out[inside] = glow[inside]

    out[lab == k_rocket] = KEY["rocket"]
    out[lab == k_lower] = KEY["planet"]
    joined = lab == k_joined
    on_ring = np.abs(dist - r) <= stroke
    out[joined & on_ring] = KEY["planet"]
    out[joined & ~on_ring] = KEY["orbit"]
    for k in stars:
        out[lab == k] = KEY["star"]

    # White holes: the porthole (inside the rocket's bounding box, top right)
    # and the nine tile interiors.
    wl, wn = label(~dark)
    holes = []
    for k in range(1, wn + 1):
        ys, xs = np.nonzero(wl == k)
        if len(ys) < 5000 and not (xs.min() == 0 or ys.min() == 0 or xs.max() == w - 1 or ys.max() == h - 1):
            holes.append((k, xs.mean(), ys.mean()))
    porthole = max(holes, key=lambda hcl: hcl[1] - hcl[2])  # furthest up-right
    out[wl == porthole[0]] = KEY["porthole"]
    tile_holes = sorted([hcl for hcl in holes if hcl is not porthole], key=lambda hcl: (hcl[2] // 40, hcl[1]))
    assert len(tile_holes) == 9, len(tile_holes)
    # Each tile-outline pixel takes the hue of the nearest interior centre.
    tile_px = np.isin(lab, tiles)
    ty, tx = np.nonzero(tile_px)
    centres = np.array([[hcl[1], hcl[2]] for hcl in tile_holes])
    nearest = np.argmin((tx[:, None] - centres[None, :, 0]) ** 2 + (ty[:, None] - centres[None, :, 1]) ** 2, axis=1)
    for i, key in enumerate(TILE_KEYS):
        sel = nearest == i
        out[ty[sel], tx[sel]] = key
        out[wl == tile_holes[i][0]] = KEY["die"]

    Image.fromarray(out).save(OUT, optimize=True)
    print(f"planet: centre ({cx:.1f}, {cy:.1f}), radius {r:.1f}, stroke {stroke:.1f}; wrote {OUT}")


if __name__ == "__main__":
    main()
