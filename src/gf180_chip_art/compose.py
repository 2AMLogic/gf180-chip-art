"""From an image and an artwork spec to a recipe per pixel.

An artwork spec (YAML) names the source image, the physical size and pixel
pitch, and a list of *inks*. Each pixel of the image is given to the ink
whose ``match`` colour is nearest (CIE Lab), and the ink says what every
layer does there. Inks are where strategies mix: one ink can put a grating on
Metal5 over a solid Metal2 tone, its neighbour a halftone glow on Metal4.

Two kinds of ink go further than one fixed recipe:

* A pattern parameter can follow the pixel. ``halftone: luma`` sets each
  pixel's coverage from its lightness, quantised to ``levels`` steps, which
  turns soft edges such as a neon glow into a dot gradient.
* ``auto: {...}`` picks, for every pixel separately, whichever recipe from a
  catalogue the optics model predicts will look closest to that pixel's
  colour under a given view. This is per-pixel strategy selection: one
  region can mix interference tones, halftones and gratings as the image
  demands.

Example::

    name: owl
    image: owl.png
    width_um: 240
    pixel_um: 0.8
    crop: auto
    inks:
      - name: outline
        match: ["#3ad8ff"]
        layers: {Metal5: solid}
      - name: glow
        match: ["#0d3a4a"]
        layers: {Metal3: {halftone: luma, levels: 6, range: [0.1, 0.6]}}
      - name: background
        match: ["#14171c"]
        layers: {}
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

from . import optics, pdk
from .patterns import Grating, Halftone, Pattern, Posts, Recipe, Solid


def _hex(c: str) -> np.ndarray:
    c = c.lstrip("#")
    return np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], dtype=float) / 255.0


def parse_pattern(spec, layer_name: str = "", design: "optics.View | None" = None,
                  notes: list | None = None) -> tuple[Pattern | None, dict]:
    """-> (fixed pattern, or None if it follows the pixel; per-pixel options).

    A grating may give ``colour`` instead of ``pitch``: the pitch is then
    solved for the spec's design view (see :func:`optics.tune_grating`)."""
    if spec == "solid" or spec is True:
        return Solid(), {}
    if not isinstance(spec, dict):
        raise ValueError(f"cannot read pattern {spec!r}")
    if "halftone" in spec:
        lvl = spec["halftone"]
        cell = spec.get("cell", 0.0)
        cell = 0.0 if isinstance(cell, dict) else float(cell)
        off = bool(spec.get("offset", False))
        if isinstance(spec.get("cell"), dict):
            # A lattice pitch tuned like a grating: the dots then diffract the
            # same colour as the strokes they surround, instead of a stray one.
            c = spec["cell"]
            if design is None:
                raise ValueError("a colour-tuned halftone cell needs an oblique design view")
            t = optics.tune_grating(_hex(c["colour"]), layer_name, 90, design, 0.5,
                                    int(c.get("order", 0)))
            cell = float(t.pitch_um)
            if notes is not None:
                notes.append({"layer": layer_name, "colour": c["colour"], "halftone_cell_um": cell,
                              "order": t.order, "wavelength_nm": float(t.wavelength_nm),
                              "other_visible_orders": list(t.other_visible_orders)})
        if lvl in ("luma", "alpha", "inverse_luma"):
            return None, {"kind": "halftone", "source": lvl, "cell": cell, "offset": off,
                          "levels": int(spec.get("levels", 6)),
                          "range": tuple(spec.get("range", (0.0, 1.0)))}
        return Halftone(float(lvl), cell, off), {}
    if "grating" in spec:
        g = spec["grating"]
        angle, duty = int(g.get("angle", 0)), float(g.get("duty", 0.5))
        if "colour" in g:
            if design is None:
                raise ValueError("a colour-tuned grating needs an oblique design view")
            t = optics.tune_grating(_hex(g["colour"]), layer_name, angle, design, duty,
                                    int(g.get("order", 0)))
            if notes is not None:
                notes.append({"layer": layer_name, "colour": g["colour"], "angle": angle,
                              "pitch_um": float(t.pitch_um), "order": t.order,
                              "wavelength_nm": float(t.wavelength_nm),
                              "other_visible_orders": list(t.other_visible_orders)})
            return Grating(float(t.pitch_um), angle, duty), {}
        return Grating(float(g["pitch"]), angle, duty), {}
    if "posts" in spec:
        g = spec["posts"]
        return Posts(float(g["pitch"]), float(g.get("size", 0.0))), {}
    raise ValueError(f"unknown pattern {spec!r}")


@dataclass
class Ink:
    name: str
    match: list[np.ndarray]
    fixed: dict[str, Pattern] = field(default_factory=dict)
    varying: dict[str, dict] = field(default_factory=dict)
    auto: dict | None = None


@dataclass
class ArtSpec:
    name: str
    image: Path
    width_um: float
    pixel_um: float
    crop: str = "auto"
    threshold: float = 0.06  # luma above which a pixel counts as artwork, for crop
    margin_um: float = 2.0
    inks: list[Ink] = field(default_factory=list)
    views: list[optics.View] = field(default_factory=list)
    passivation: tuple[float, float] = (500.0, 600.0)
    cell: str = ""
    size_um: tuple[float, float] | None = None  # fixed macro size; art is fitted and centred
    source_size_um: tuple[float, float] | None = None  # optional pre-crop canvas before tight_ink_crop
    tight_ink_crop: bool = False  # crop recipe grid to non-empty ink pixels
    corner_bevel: dict | None = None  # bevel-safe PMNDMY/OBS staircase spec for SE/NW padring corners
    resample: str = "lanczos"  # "nearest" for key-colour images, where blends must not appear
    tuning: list = field(default_factory=list)

    @staticmethod
    def load_all(path: Path) -> list["ArtSpec"]:
        """Every build a spec file asks for: the spec itself, or one per entry
        of its ``variants`` map (name -> overrides such as ``size_um`` and
        ``pixel_um``). Each variant's cell is ``<cell>_<name>``."""
        raw = yaml.safe_load(Path(path).read_text())
        variants = raw.pop("variants", None)
        if not variants:
            return [ArtSpec._from(raw, path)]
        base_cell = raw.get("cell", f"gf180_chip_art__{raw['name']}")
        out = []
        for vname, over in variants.items():
            r = dict(raw)
            r.update(over or {})
            r["cell"] = f"{base_cell}_{vname}"
            out.append(ArtSpec._from(r, path))
        return out

    @staticmethod
    def load(path: Path) -> "ArtSpec":
        specs = ArtSpec.load_all(path)
        if len(specs) != 1:
            raise ValueError(f"{path} has {len(specs)} variants; use load_all")
        return specs[0]

    @staticmethod
    def _from(raw: dict, path: Path) -> "ArtSpec":
        base = Path(path).parent
        views = [optics.View(**v) for v in raw.get("views", [{"mode": "brightfield"}])]
        design = next((v for v in views if v.mode == "oblique" and not v.ring), None)
        if "design_view" in raw:
            design = optics.View(**raw["design_view"])
        tuning: list = []
        inks = []
        for i in raw["inks"]:
            ink = Ink(i["name"], [_hex(c) for c in i.get("match", [])])
            if "auto" in i:
                ink.auto = i["auto"] or {}
            for lname, pspec in (i.get("layers") or {}).items():
                pdk.layer(lname)
                pat, var = parse_pattern(pspec, lname, design, tuning)
                if pat is not None:
                    ink.fixed[lname] = pat
                else:
                    ink.varying[lname] = var
            inks.append(ink)
        return ArtSpec(
            name=raw["name"], image=base / raw["image"], width_um=float(raw.get("width_um", 0)),
            pixel_um=float(raw["pixel_um"]), crop=raw.get("crop", "auto"),
            threshold=float(raw.get("threshold", 0.06)),
            margin_um=float(raw.get("margin_um", 2.0)), inks=inks, views=views,
            passivation=tuple(raw.get("passivation", (500.0, 600.0))),
            cell=raw.get("cell", f"gf180_chip_art__{raw['name']}"), tuning=tuning,
            size_um=tuple(float(v) for v in raw["size_um"]) if "size_um" in raw else None,
            source_size_um=tuple(float(v) for v in raw["source_size_um"]) if "source_size_um" in raw else None,
            tight_ink_crop=bool(raw.get("tight_ink_crop", False)),
            corner_bevel=dict(raw["corner_bevel"]) if "corner_bevel" in raw and raw["corner_bevel"] else None,
            resample=raw.get("resample", "lanczos"))


def load_pixels(spec: ArtSpec) -> np.ndarray:
    """RGB float image at the target pixel grid, cropped as asked."""
    img = Image.open(spec.image).convert("RGBA")
    bg = Image.new("RGBA", img.size, (0, 0, 0, 255))
    img = Image.alpha_composite(bg, img).convert("RGB")
    a = np.asarray(img, dtype=float) / 255.0
    if spec.crop == "auto":
        luma = a @ np.array([0.2126, 0.7152, 0.0722])
        ys, xs = np.nonzero(luma > spec.threshold)
        if len(xs):
            pad = 2
            a = a[max(ys.min() - pad, 0):ys.max() + pad + 1, max(xs.min() - pad, 0):xs.max() + pad + 1]
    h, w = a.shape[:2]
    pix = pdk.snap(spec.pixel_um) * pdk.DBU_UM
    target_size = spec.source_size_um or spec.size_um
    if target_size:
        # Largest art that fits the fixed macro inside its margin.
        room_w = (target_size[0] - 2 * spec.margin_um) / pix
        room_h = (target_size[1] - 2 * spec.margin_um) / pix
        k = min(room_w / w, room_h / h)
        px_w, px_h = max(1, int(w * k)), max(1, int(h * k))
    else:
        px_w = max(1, int(round(spec.width_um / pix)))
        px_h = max(1, int(round(h * px_w / w)))
    filt = {"lanczos": Image.LANCZOS, "nearest": Image.NEAREST}[spec.resample]
    im = Image.fromarray((a * 255).astype(np.uint8)).resize((px_w, px_h), filt)
    return np.asarray(im, dtype=float) / 255.0


def default_catalogue() -> list[Recipe]:
    """Every recipe the swatch measures; ``auto`` inks choose among these."""
    from .swatch import catalogue

    return [r for _, r in catalogue()]


def compose(spec: ArtSpec, pixels: np.ndarray | None = None):
    """-> (recipes: object array HxW, ink index HxW, pixels)."""
    px = load_pixels(spec) if pixels is None else pixels
    lab = optics.srgb_to_lab(px)
    h, w = px.shape[:2]
    # Nearest ink by Lab distance to any of its match colours.
    best = np.full((h, w), np.inf)
    which = np.full((h, w), -1, dtype=int)
    for k, ink in enumerate(spec.inks):
        for c in ink.match:
            d = np.linalg.norm(lab - optics.srgb_to_lab(c), axis=-1)
            closer = d < best
            best[closer] = d[closer]
            which[closer] = k
    luma = px @ np.array([0.2126, 0.7152, 0.0722])
    recipes = np.empty((h, w), dtype=object)
    stack = optics.Stack(passivation=spec.passivation)
    for k, ink in enumerate(spec.inks):
        sel = which == k
        if not sel.any():
            continue
        if ink.auto is not None:
            _auto(ink, px, sel, recipes, stack)
            continue
        if not ink.varying:
            rec = Recipe.of(ink.fixed) if ink.fixed else None
            recipes[sel] = rec if rec is not None else None
            continue
        # Per-pixel parameters: quantise, then build one recipe per level.
        levels = {}
        for lname, var in ink.varying.items():
            src = luma if var["source"] in ("luma", "inverse_luma") else np.ones_like(luma)
            if var["source"] == "inverse_luma":
                src = 1.0 - src
            lo, hi = var["range"]
            t = np.clip((src - lo) / max(hi - lo, 1e-9), 0, 1)
            levels[lname] = np.round(t * var["levels"]).astype(int)
        for idx in zip(*np.nonzero(sel)):
            m = dict(ink.fixed)
            for lname, var in ink.varying.items():
                q = levels[lname][idx]
                if q <= 0:
                    continue
                m[lname] = Halftone(q / var["levels"], var["cell"], var["offset"])
            recipes[idx] = Recipe.of(m) if m else None
    if spec.tight_ink_crop:
        mask = np.frompyfunc(lambda x: x is not None, 1, 1)(recipes).astype(bool)
        ys, xs = np.nonzero(mask)
        if len(xs):
            y0, y1 = int(ys.min()), int(ys.max()) + 1
            x0, x1 = int(xs.min()), int(xs.max()) + 1
            recipes = recipes[y0:y1, x0:x1]
            which = which[y0:y1, x0:x1]
            px = px[y0:y1, x0:x1]
    return recipes, which, px


def _auto(ink, px, sel, recipes, stack):
    view = optics.View(**ink.auto.get("view", {}))
    cat = default_catalogue()
    allow = ink.auto.get("layers")
    if allow:
        cat = [r for r in cat if set(r.layers()) <= set(allow)]
    cols = np.array([optics.recipe_rgb(r, view, stack) for r in cat])
    cat_lab = optics.srgb_to_lab(cols)
    want = optics.srgb_to_lab(px[sel])
    d = np.linalg.norm(want[:, None, :] - cat_lab[None, :, :], axis=-1)
    pick = d.argmin(axis=1)
    out = np.empty(len(pick), dtype=object)
    for i, p in enumerate(pick):
        out[i] = cat[p]
    recipes[sel] = out
