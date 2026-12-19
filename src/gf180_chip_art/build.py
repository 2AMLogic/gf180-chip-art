"""Write an artwork as a hard macro: GDS, LEF, blackbox Verilog, empty
Liberty, predicted-appearance previews and a JSON report.

The macro has the same shape as the wafer.space template's own logo
(``ip/gf180mcu_ws_ip__logo``), so it drops into a LibreLane ``MACROS`` entry
the same way: a PR boundary on 0/0, PMNDMY on 152/5 to keep dummy fill out,
and an OBS on every metal so the router stays clear.
"""

from __future__ import annotations

import json
from pathlib import Path

import klayout.db as db
import numpy as np
from PIL import Image

from . import optics, pdk
from .legalize import legalize


def corner_bevel_boxes(size_um: tuple[float, float], bevel: dict) -> list[tuple[float, float, float, float]]:
    """Build non-overlapping Manhattan PMNDMY/OBS staircase boxes clearing a 45-degree corner pad bevel."""
    w_um, h_um = float(size_um[0]), float(size_um[1])
    step_um = float(bevel.get("step_um", 2.0))
    corner = bevel["corner"].lower()
    boxes: list[tuple[float, float, float, float]] = []
    if corner == "se":
        max_yx = float(bevel["max_y_minus_x"])
        x = 0.0
        while x < w_um - 1e-9:
            y_cap = min(h_um, round(x + max_yx, 3))
            if y_cap >= h_um - 1e-9:
                boxes.append((round(x, 3), 0.0, round(w_um, 3), round(h_um, 3)))
                break
            x_next = min(w_um, round(x + step_um, 3))
            if y_cap > 0:
                boxes.append((round(x, 3), 0.0, round(x_next, 3), round(y_cap, 3)))
            x = x_next
    elif corner == "nw":
        max_xy = float(bevel["max_x_minus_y"])
        x = 0.0
        while x < w_um - 1e-9:
            if x < max_xy - 1e-9:
                x_next = min(w_um, round(max_xy, 3))
                boxes.append((round(x, 3), 0.0, round(x_next, 3), round(h_um, 3)))
                x = x_next
            else:
                x_next = min(w_um, round(x + step_um, 3))
                y_floor_right = max(0.0, round(x_next - max_xy, 3))
                if y_floor_right < h_um:
                    boxes.append((round(x, 3), round(y_floor_right, 3), round(x_next, 3), round(h_um, 3)))
                x = x_next
    else:
        raise ValueError(f"unsupported corner_bevel corner {corner!r}")
    return boxes


def write_macro(cell: str, shapes: dict[str, db.Region], size_px: tuple[int, int],
                pixel_um: float, margin_um: float, outdir: Path,
                size_um: tuple[float, float] | None = None,
                keepout_boxes_um: list[tuple[float, float, float, float]] | None = None) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    px = pdk.snap(pixel_um)
    margin = pdk.snap(margin_um)
    art_w, art_h = size_px[1] * px, size_px[0] * px
    if size_um:
        w, h = pdk.snap(size_um[0]), pdk.snap(size_um[1])
        if art_w + 2 * margin > w or art_h + 2 * margin > h:
            raise ValueError(f"art {art_w / 1000} x {art_h / 1000} um does not fit {size_um}")
        g = pdk.GRID_DBU
        dx, dy = (w - art_w) // 2 // g * g, (h - art_h) // 2 // g * g
    else:
        w, h = art_w + 2 * margin, art_h + 2 * margin
        dx = dy = margin
    ly = db.Layout()
    ly.dbu = pdk.DBU_UM
    top = ly.create_cell(cell)
    shift = db.Trans(dx, dy)
    for name, reg in shapes.items():
        li = ly.layer(*pdk.layer(name).gds)
        top.shapes(li).insert(reg.transformed(shift))
    bound = db.Box(0, 0, w, h)
    top.shapes(ly.layer(*pdk.PR_BOUNDARY)).insert(bound)
    if keepout_boxes_um is None:
        top.shapes(ly.layer(*pdk.PMNDMY)).insert(bound)
    else:
        pmndmy_reg = db.Region()
        for bx0, by0, bx1, by1 in keepout_boxes_um:
            pmndmy_reg.insert(db.Box(pdk.snap(bx0), pdk.snap(by0), pdk.snap(bx1), pdk.snap(by1)))
        pmndmy_reg.merge()
        top.shapes(ly.layer(*pdk.PMNDMY)).insert(pmndmy_reg)
    gds_path = outdir / f"{cell}.gds"
    opts = db.SaveLayoutOptions()
    opts.gds2_write_timestamps = False  # reproducible bytes
    opts.gds2_max_vertex_count = pdk.GDS2_MAX_VERTEX_COUNT  # every XY record fits a signed length
    ly.write(str(gds_path), opts)

    wu, hu = w * pdk.DBU_UM, h * pdk.DBU_UM
    if keepout_boxes_um is None:
        rects_str = f"        RECT 0.000 0.000 {wu:.3f} {hu:.3f} ;\n"
    else:
        rects_str = "".join(
            f"        RECT {bx0:.3f} {by0:.3f} {bx1:.3f} {by1:.3f} ;\n"
            for bx0, by0, bx1, by1 in keepout_boxes_um
        )
    obs = "".join(f"      LAYER {m} ;\n{rects_str}" for m in pdk.METALS)
    (outdir / f"{cell}.lef").write_text(
        "VERSION 5.7 ;\n  NOWIREEXTENSIONATPIN ON ;\n  DIVIDERCHAR \"/\" ;\n"
        "  BUSBITCHARS \"[]\" ;\n"
        f"MACRO {cell}\n  CLASS BLOCK ;\n  FOREIGN {cell} ;\n  ORIGIN 0.000 0.000 ;\n"
        f"  SIZE {wu:.3f} BY {hu:.3f} ;\n  OBS\n{obs}  END\nEND {cell}\nEND LIBRARY\n")
    (outdir / f"{cell}.v").write_text(f"(* blackbox *)\nmodule {cell};\nendmodule\n")
    (outdir / f"{cell}.lib").write_text(
        f"library ({cell}) {{\n  cell ({cell}) {{\n  }}\n}}\n")
    return {"cell": cell, "size_um": [round(wu, 3), round(hu, 3)], "gds": gds_path.name}


def preview(recipes: np.ndarray, view: optics.View, stack: optics.Stack,
            scale: int = 1) -> tuple[Image.Image, float]:
    """Predicted appearance. Bright field is shown at absolute exposure (a
    perfect mirror is white); oblique views are auto-exposed so the brightest
    1% of the artwork is near white, and the gain used is returned so the
    report can say how faint the effect really is."""
    cache = {}
    h, w = recipes.shape
    xyz = np.zeros((h, w, 3))
    for idx, rec in np.ndenumerate(recipes):
        rec = _EMPTY if rec is None else rec
        if rec not in cache:
            cache[rec] = optics.spectrum_to_xyz(optics.recipe_spectrum(rec, view, stack))
        xyz[idx] = cache[rec]
    gain = view.exposure
    if view.mode != "brightfield":
        y99 = float(np.percentile(xyz[..., 1], 99.5))
        gain = view.exposure * (0.8 / y99 if y99 > 1e-6 else 1.0)
    out = np.zeros((h, w, 3))
    rgb_cache = {}
    for idx, rec in np.ndenumerate(recipes):
        rec = _EMPTY if rec is None else rec
        if rec not in rgb_cache:
            rgb_cache[rec] = optics.xyz_to_srgb(cache[rec], exposure=gain)
        out[idx] = rgb_cache[rec]
    img = Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8))
    if scale > 1:
        img = img.resize((w * scale, h * scale), Image.NEAREST)
    return img, gain


def _empty():
    from .patterns import Recipe

    return Recipe.of({})


_EMPTY = _empty()


def build(recipes: np.ndarray, cell: str, pixel_um: float, margin_um: float,
          views: list[optics.View], stack: optics.Stack, outdir: Path,
          extra: dict | None = None, size_um: tuple[float, float] | None = None,
          keepout_boxes_um: list[tuple[float, float, float, float]] | None = None) -> dict:
    shapes, reports = legalize(recipes, pixel_um)
    info = write_macro(cell, shapes, recipes.shape, pixel_um, margin_um, outdir, size_um, keepout_boxes_um)
    scale = max(1, 600 // max(recipes.shape))
    previews = []
    for i, v in enumerate(views):
        name = f"{cell}.preview-{i}.png"
        img, gain = preview(recipes, v, stack, scale)
        img.save(outdir / name)
        previews.append({"file": name, "view": v.label(), "exposure_gain": round(gain, 2)})
    info.update({
        "pixel_um": pdk.snap(pixel_um) * pdk.DBU_UM,
        "pixels": list(recipes.shape),
        "passivation_assumed_nm": list(stack.passivation),
        "layers": [{
            "layer": r.layer, "coverage_of_used_area": round(r.coverage, 4),
            "slot_cuts": r.slots, "polygons_removed_by_legaliser": r.removed,
            "area_removed_by_legaliser_um2": round(r.removed_area, 3),
            "patterns": r.patterns} for r in reports],
        "previews": previews,
    })
    if extra:
        info.update(extra)
    (outdir / f"{cell}.json").write_text(json.dumps(info, indent=2, sort_keys=True) + "\n")
    return info
