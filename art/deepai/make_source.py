#!/usr/bin/env python3
"""Rasterize source/deepai.svg and colour geodesic diffraction bands + contour aura."""

import re
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).parent
SVG = HERE / "source/deepai.svg"
OUT = HERE / "source/deepai_key.png"

BANDS = [
    (0.00, 0.22, (152, 56, 255)),
    (0.22, 0.38, (108, 64, 255)),
    (0.38, 0.54, (56, 112, 255)),
    (0.54, 0.70, (16, 168, 255)),
    (0.70, 0.85, (0, 212, 255)),
    (0.85, 1.01, (0, 240, 208)),
]


def parse_svg_path(d: str, scale: float) -> list[tuple[float, float]]:
    tokens = re.findall(r"[MLHVCSQTAZmlhvcsqtaz]|[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?", d)
    pts: list[tuple[float, float]] = []
    i = 0
    cx = cy = sx = sy = 0.0
    cmd = ""
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
        if cmd == "M":
            cx, cy = float(tokens[i]), float(tokens[i + 1]); i += 2
            sx, sy = cx, cy
            pts.append((cx * scale, cy * scale))
            cmd = "L"
        elif cmd == "L":
            cx, cy = float(tokens[i]), float(tokens[i + 1]); i += 2
            pts.append((cx * scale, cy * scale))
        elif cmd == "H":
            cx = float(tokens[i]); i += 1
            pts.append((cx * scale, cy * scale))
        elif cmd == "V":
            cy = float(tokens[i]); i += 1
            pts.append((cx * scale, cy * scale))
        elif cmd == "C":
            x1, y1, x2, y2, x3, y3 = [float(tokens[i + k]) for k in range(6)]; i += 6
            p0, p1, p2, p3 = np.array([cx, cy]), np.array([x1, y1]), np.array([x2, y2]), np.array([x3, y3])
            for t in np.linspace(0.05, 1.0, 24):
                u = 1.0 - t
                pt = (u**3)*p0 + 3*(u**2)*t*p1 + 3*u*(t**2)*p2 + (t**3)*p3
                pts.append((float(pt[0]) * scale, float(pt[1]) * scale))
            cx, cy = x3, y3
        elif cmd in ("Z", "z"):
            pts.append((sx * scale, sy * scale))
        else:
            raise ValueError(f"Unhandled SVG cmd {cmd}")
    return pts


def main() -> None:
    root = ET.parse(SVG).getroot()
    paths = [el.attrib["d"] for el in root.iter() if el.tag.endswith("path")]
    n = 900
    scale = n / 45.0
    im_pix = Image.new("L", (n, n), 0)
    ImageDraw.Draw(im_pix).polygon(parse_svg_path(paths[0], scale), fill=255)
    im_dol = Image.new("L", (n, n), 0)
    ImageDraw.Draw(im_dol).polygon(parse_svg_path(paths[1], scale), fill=255)

    pix = np.asarray(im_pix) > 127
    dol = np.asarray(im_dol) > 127
    dark = pix | dol
    h, w = dark.shape

    dy_s, dx_s = np.nonzero(dol)
    cy_mid = 0.5 * (dy_s.min() + dy_s.max())
    nose = min([(y, x) for y, x in zip(dy_s, dx_s) if y < cy_mid + 30], key=lambda p: p[1] + 0.25 * p[0])

    gdist = np.full((h, w), -1, dtype=np.int32)
    gdist[nose] = 0
    q = deque([nose])
    while q:
        cy, cx = q.popleft()
        dn = gdist[cy, cx] + 1
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < h and 0 <= nx < w and dol[ny, nx] and gdist[ny, nx] < 0:
                gdist[ny, nx] = dn
                q.append((ny, nx))
    s_arc = gdist.astype(float) / float(gdist[dol].max())

    edist = np.full((h, w), -1, dtype=np.int32)
    eq = deque()
    for y, x in zip(*np.nonzero(dol)):
        edist[y, x] = 0
        eq.append((y, x))
    while eq:
        cy, cx = eq.popleft()
        if edist[cy, cx] >= 46:
            continue
        nd = edist[cy, cx] + 1
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < h and 0 <= nx < w and edist[ny, nx] < 0:
                edist[ny, nx] = nd
                eq.append((ny, nx))

    out = np.zeros((h, w, 3), dtype=np.uint8)
    aura = (~dark) & (edist > 0) & (edist <= 44)
    aura_t = np.clip(1.0 - (edist.astype(float) / 45.0), 0.0, 1.0)
    glow_rgb = np.array([28, 64, 156], dtype=float)
    out[aura] = (glow_rgb[None, None, :] * (0.18 + 0.82 * (aura_t[..., None] ** 1.5))).astype(np.uint8)[aura]

    for lo, hi, rgb in BANDS:
        out[dol & (s_arc >= lo) & (s_arc < hi)] = rgb

    py_s, px_s = np.nonzero(pix)
    py0, py1, px0, px1 = py_s.min(), py_s.max(), px_s.min(), px_s.max()
    yy, xx = np.mgrid[0:h, 0:w]
    out[pix] = (240, 240, 240)
    rim = pix & ((yy <= py0 + 6) | (yy >= py1 - 6) | (xx <= px0 + 6) | (xx >= px1 - 6))
    out[rim] = (255, 240, 160)

    Image.fromarray(out).save(OUT, optimize=True)


if __name__ == "__main__":
    main()
