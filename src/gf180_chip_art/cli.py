"""``chip-art`` command line.

    chip-art build art/owl/owl.yaml                   # GDS + LEF + views + previews
    chip-art swatch -o art/swatch/build               # the calibration swatch
    chip-art corner-swatch -o art/corner_swatch/build # NE corner marker-pocket swatch
    chip-art catalogue                                # list catalogue recipes
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import optics, pdk


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="chip-art", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build an artwork from its YAML spec")
    b.add_argument("spec", type=Path)
    b.add_argument("-o", "--out", type=Path, help="output dir (default: <spec dir>/build)")
    s = sub.add_parser("swatch", help="build the calibration swatch")
    s.add_argument("-o", "--out", type=Path, default=Path("art/swatch/build"))
    s.add_argument("--tile-um", type=float, default=19.2)
    s.add_argument("--pixel-um", type=float, default=0.8)
    cs = sub.add_parser("corner-swatch", help="build the NE corner marker-pocket calibration swatch")
    cs.add_argument("-o", "--out", type=Path, default=Path("art/corner_swatch/build"))
    cs.add_argument("--size-um", type=float, default=176.0)
    cs.add_argument("--tile-um", type=float, default=8.0)
    cs.add_argument("--gap-um", type=float, default=2.4)
    cs.add_argument("--margin-um", type=float, default=2.4)
    cs.add_argument("--pixel-um", type=float, default=0.8)
    sub.add_parser("catalogue", help="list the catalogue recipes")
    a = ap.parse_args(argv)

    if a.cmd == "build":
        from .build import build, corner_bevel_boxes
        from .compose import ArtSpec, compose

        for spec in ArtSpec.load_all(a.spec):
            recipes, which, _ = compose(spec)
            counts = {ink.name: int((which == k).sum()) for k, ink in enumerate(spec.inks)}
            keepout = corner_bevel_boxes(spec.size_um, spec.corner_bevel) if (spec.corner_bevel and spec.size_um) else None
            extra = {"ink_pixels": counts, "grating_tuning": spec.tuning}
            if keepout is not None:
                extra["keepout_boxes_um"] = [list(b) for b in keepout]
            info = build(recipes, spec.cell, spec.pixel_um, spec.margin_um, spec.views,
                         optics.Stack(passivation=spec.passivation),
                         a.out or a.spec.parent / "build",
                         extra=extra,
                         size_um=spec.size_um,
                         keepout_boxes_um=keepout)
            print(json.dumps({k: info[k] for k in ("cell", "size_um", "gds")}))
            for lay in info["layers"]:
                print(f"  {lay['layer']}: {lay['coverage_of_used_area']:.0%} metal, "
                      f"{lay['slot_cuts']} slot cuts, {lay['polygons_removed_by_legaliser']} removed "
                      f"({lay['area_removed_by_legaliser_um2']} um2)")
        return 0
    if a.cmd == "swatch":
        from .build import build
        from .swatch import swatch_grid

        tile = max(1, round(a.tile_um / a.pixel_um))
        grid, key = swatch_grid(tile_px=tile, gap_px=max(1, round(4.8 / a.pixel_um)))
        views = [optics.View(), optics.View(mode="oblique", elevation=60, azimuth=0),
                 optics.View(mode="oblique", elevation=60, azimuth=45)]
        info = build(grid, "gf180_chip_art__swatch", a.pixel_um, 2.0, views, optics.Stack(),
                     a.out, extra={"key": key})
        print(json.dumps({k: info[k] for k in ("cell", "size_um", "gds")}))
        return 0
    if a.cmd == "corner-swatch":
        from .build import build
        from .swatch import corner_swatch_grid

        size_px = max(1, round(a.size_um / a.pixel_um))
        tile_px = max(1, round(a.tile_um / a.pixel_um))
        gap_px = max(1, round(a.gap_um / a.pixel_um))
        margin_px = max(1, round(a.margin_um / a.pixel_um))
        grid, key, keepout_boxes = corner_swatch_grid(
            size_px=size_px,
            tile_px=tile_px,
            gap_px=gap_px,
            margin_px=margin_px,
            pixel_um=a.pixel_um,
        )
        views = [optics.View(), optics.View(mode="oblique", elevation=60, azimuth=0),
                 optics.View(mode="oblique", elevation=60, azimuth=45)]
        info = build(
            grid,
            "gf180_chip_art__corner_swatch",
            a.pixel_um,
            0.0,
            views,
            optics.Stack(),
            a.out,
            extra={"key": key, "keepout_boxes_um": [list(b) for b in keepout_boxes]},
            size_um=(a.size_um, a.size_um),
            keepout_boxes_um=keepout_boxes,
        )
        print(json.dumps({k: info[k] for k in ("cell", "size_um", "gds")}))
        return 0
    if a.cmd == "catalogue":
        from .swatch import catalogue

        for i, (name, rec) in enumerate(catalogue()):
            desc = ", ".join(f"{l}: {p.describe(pdk.layer(l))}" for l, p in rec.items)
            print(f"{i:3d}  {name:40s} {desc}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
