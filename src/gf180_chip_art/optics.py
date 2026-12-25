"""Predict what a recipe looks like under a microscope.

Two mechanisms, two lighting modes:

* **Bright field** (light and camera both along the normal, as a metallurgical
  microscope): colour is thin-film interference in the dielectric stack above
  whichever reflector is on top. Computed with a transfer-matrix model at
  normal incidence and averaged over a spread of film thicknesses, because
  real wafers are not uniform and that spread is what washes thick-stack
  colours out.
* **Dark field / oblique** (light at ``elevation`` degrees from the normal,
  camera along the normal): flat surfaces send their reflection away from the
  camera and go dark, and gratings diffract the wavelength
  ``lambda = pitch * sin(theta) * |cos(phi - psi)| / m`` straight up. Their
  colour is set by pitch and orientation alone.

What is measured and what is assumed:

* Layer heights come from the PDK's 2.5D view (``pdk.py``).
* Optical constants are textbook (Sellmeier fused silica; Philipp nitride;
  Rakic aluminium and Green silicon, tabulated below).
* The **passivation above the top metal is not published** for this process.
  ``Stack.passivation`` is an assumption and is the main reason predicted
  bright-field colours can be wrong. The calibration swatch (``art/swatch``)
  exists to replace these guesses with photographs of real dies.

Nothing here should be read as a promise of colour on silicon until the
swatch has been photographed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import pdk
from .patterns import Grating, Halftone, Posts

WL = np.arange(380.0, 781.0, 5.0)  # nm


# -- colour science ------------------------------------------------------------
def _g(x, mu, s1, s2):
    s = np.where(x < mu, s1, s2)
    return np.exp(-0.5 * ((x - mu) / s) ** 2)


def cmf(wl=WL):
    """CIE 1931 2-degree observer, multi-lobe fit (Wyman, Sloan, Shirley 2013)."""
    x = (1.056 * _g(wl, 599.8, 37.9, 31.0) + 0.362 * _g(wl, 442.0, 16.0, 26.7)
         - 0.065 * _g(wl, 501.1, 20.4, 26.2))
    y = 0.821 * _g(wl, 568.8, 46.9, 40.5) + 0.286 * _g(wl, 530.9, 16.3, 31.1)
    z = 1.217 * _g(wl, 437.0, 11.8, 36.0) + 0.681 * _g(wl, 459.0, 26.0, 13.8)
    return np.stack([x, y, z], axis=1)


def illuminant(wl=WL, kelvin=5600.0):
    """Planckian source; 5600 K is a typical white LED / halogen-with-filter
    microscope lamp. Normalised to 1 at 560 nm."""
    c2 = 1.4388e7  # nm K
    b = wl ** -5 / (np.exp(c2 / (wl * kelvin)) - 1)
    return b / np.interp(560.0, wl, b)


_CMF = cmf()
_ILL = illuminant()
_NORM = float((_ILL * _CMF[:, 1]).sum())

_M = np.array([[3.2406, -1.5372, -0.4986],
               [-0.9689, 1.8758, 0.0415],
               [0.0557, -0.2040, 1.0570]])


def spectrum_to_xyz(r):
    """Reflectance spectrum (len(WL)) -> XYZ with Y = 1 for a perfect mirror."""
    return (_ILL[:, None] * _CMF * np.asarray(r)[:, None]).sum(axis=0) / _NORM


def xyz_to_srgb(xyz, exposure=1.0):
    rgb = _M @ (np.asarray(xyz) * exposure)
    rgb = np.clip(rgb, 0.0, None)
    peak = rgb.max()
    if peak > 1.0:  # keep hue when over-exposed
        rgb = rgb / peak
    a = 0.055
    return np.where(rgb <= 0.0031308, 12.92 * rgb, (1 + a) * rgb ** (1 / 2.4) - a)


def srgb_to_lab(rgb):
    rgb = np.asarray(rgb, dtype=float)
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    xyz = lin @ np.linalg.inv(_M).T
    xyz = xyz / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]),
                     200 * (f[..., 1] - f[..., 2])], axis=-1)


# -- materials -----------------------------------------------------------------
def n_sio2(wl):
    l2 = (wl / 1000.0) ** 2
    return np.sqrt(1 + 0.6961663 * l2 / (l2 - 0.0684043**2)
                   + 0.4079426 * l2 / (l2 - 0.1162414**2)
                   + 0.8974794 * l2 / (l2 - 9.896161**2))


def n_si3n4(wl):
    l2 = (wl / 1000.0) ** 2
    return np.sqrt(1 + 2.8939 * l2 / (l2 - 0.13967**2))


_AL = np.array([[380, .43, 4.62], [420, .53, 5.12], [460, .64, 5.62], [500, .77, 6.08],
                [540, .93, 6.55], [580, 1.10, 7.01], [620, 1.31, 7.48], [660, 1.56, 7.92],
                [700, 1.83, 8.31], [740, 2.12, 8.62], [780, 2.40, 8.80]])
_SI = np.array([[380, 6.71, 1.01], [420, 4.93, 0.17], [460, 4.62, 0.11], [500, 4.30, 0.073],
                [540, 4.12, 0.042], [580, 3.99, 0.029], [620, 3.91, 0.020], [660, 3.85, 0.015],
                [700, 3.79, 0.012], [740, 3.75, 0.009], [780, 3.71, 0.007]])


def _tab(t, wl):
    return np.interp(wl, t[:, 0], t[:, 1]) - 1j * np.interp(wl, t[:, 0], t[:, 2])


MATERIALS = {"Al": lambda wl: _tab(_AL, wl), "Si": lambda wl: _tab(_SI, wl)}


def reflectance(films, substrate, wl=WL):
    """Normal-incidence reflectance of air / films... / substrate.

    ``films`` is a list of (index_fn, thickness_nm), top first.

    Complex indices are written ``n - ik`` (``k >= 0`` absorbs), here and in
    ``MATERIALS``: the sign that goes with the ``+1j`` terms of the layer
    matrix below. ``n + ik`` would give the wrong reflection phase."""
    n0 = np.ones_like(wl, dtype=complex)
    ns = MATERIALS[substrate](wl)
    m11 = np.ones_like(wl, dtype=complex)
    m12 = np.zeros_like(wl, dtype=complex)
    m21 = np.zeros_like(wl, dtype=complex)
    m22 = np.ones_like(wl, dtype=complex)
    for nfn, d in films:
        n = nfn(wl).astype(complex)
        delta = 2 * np.pi * n * d / wl
        c, s = np.cos(delta), np.sin(delta)
        a11, a12, a21, a22 = c, 1j * s / n, 1j * n * s, c
        m11, m12, m21, m22 = (m11 * a11 + m12 * a21, m11 * a12 + m12 * a22,
                              m21 * a11 + m22 * a21, m21 * a12 + m22 * a22)
    b = m11 + m12 * ns
    cc = m21 + m22 * ns
    r = (n0 * b - cc) / (n0 * b + cc)
    return np.abs(r) ** 2


# -- the stack ----------------------------------------------------------------
@dataclass
class Stack:
    """Dielectric above the metals. ``passivation`` is (oxide_nm, nitride_nm)
    over the top metal and is an ASSUMPTION until calibrated."""

    passivation: tuple[float, float] = (500.0, 600.0)
    spread: float = 0.03  # relative 1-sigma film-thickness variation
    samples: int = 9
    _cache: dict = field(default_factory=dict, repr=False)

    def surface_films(self, top: str | None):
        """Films above the reflector ``top`` (a layer name, or None = field)."""
        ox, nit = self.passivation
        if top == "Metal5":
            return [(n_si3n4, nit), (n_sio2, ox)], "Al"
        if top is None:
            depth = pdk.M5_BOTTOM_UM * 1000.0
            return [(n_si3n4, nit), (n_sio2, ox + depth)], "Si"
        z = pdk.layer(top).z_top
        return [(n_si3n4, nit), (n_sio2, ox + (pdk.M5_BOTTOM_UM - z) * 1000.0)], "Al"

    def spectrum(self, top: str | None):
        if top in self._cache:
            return self._cache[top]
        films, sub = self.surface_films(top)
        # Average over a Gaussian spread of film thicknesses.
        ks = np.linspace(-2, 2, self.samples)
        wts = np.exp(-0.5 * ks**2)
        acc = np.zeros_like(WL)
        for k, wgt in zip(ks, wts):
            f = [(n, d * (1 + self.spread * k)) for n, d in films]
            acc += wgt * reflectance(f, sub)
        spec = acc / wts.sum()
        self._cache[top] = spec
        return spec


ORDER = ["Metal5", "Metal4", "Metal3", "Metal2", "Metal1"]


@dataclass
class View:
    """How the die is looked at.

    ``mode`` is ``brightfield`` or ``oblique``. For ``oblique`` light arrives
    at ``elevation`` degrees from the normal from ``azimuth`` degrees (0 = +x),
    or from every azimuth when ``ring`` is set; the camera looks straight down
    with numerical aperture ``na``."""

    mode: str = "brightfield"
    elevation: float = 60.0
    azimuth: float = 0.0
    ring: bool = False
    na: float = 0.05  # a macro lens or stereo microscope; 0.15+ washes grating colour out
    exposure: float = 1.0

    def label(self):
        if self.mode == "brightfield":
            return "bright field"
        where = "ring" if self.ring else f"azimuth {self.azimuth:g} deg"
        return f"oblique {self.elevation:g} deg, {where}, NA {self.na:g}"


def _visible_fractions(recipe):
    """Area fraction whose topmost reflector is each layer (None = field),
    treating layer coverages as independent."""
    layers = recipe.layers()
    remaining = 1.0
    out = []
    for name in ORDER:
        if name not in layers:
            continue
        c = layers[name].coverage(pdk.layer(name))
        out.append((name, remaining * c, layers[name]))
        remaining *= 1.0 - c
    out.append((None, remaining, None))
    return out


def recipe_spectrum(recipe, view: View, stack: Stack):
    """Spectrum (reflectance into the camera) for a recipe."""
    fractions = _visible_fractions(recipe)
    total = np.zeros_like(WL)
    for top, frac, pat in fractions:
        if frac <= 0:
            continue
        if view.mode == "brightfield":
            spec = stack.spectrum(top)
            if isinstance(pat, Grating):
                p, _ = pat.actual(pdk.layer(top))
                # Wavelengths below the pitch lose light to the first order.
                spec = spec * np.where(WL < p * 1000.0, 0.6, 1.0)
            total += frac * spec
        else:
            total += frac * _oblique(top, pat, view)
    return total


def _oblique(top, pat, view):
    if pat is None or top is None:
        return np.zeros_like(WL)  # specular goes past the camera
    lay = pdk.layer(top)
    if isinstance(pat, Grating):
        p, w = pat.actual(lay)
        psis = [math.radians(pat.angle % 180 + 90)]
        duty = w / p
    elif isinstance(pat, (Posts, Halftone)):
        mode, cell, size = (pat._ht(lay) if isinstance(pat, Posts) else pat)._geometry(lay)
        p = cell * pdk.DBU_UM
        psis = [0.0, math.pi / 2]
        duty = size / cell
    else:
        return np.zeros_like(WL)
    # Thin binary amplitude grating: order m carries (sin(pi m d) / (pi m))^2,
    # so a 50% duty grating has no even orders at all.
    s = math.sin(math.radians(view.elevation))
    phis = np.radians(np.arange(0, 360, 5)) if view.ring else [math.radians(view.azimuth)]
    out = np.zeros_like(WL)
    al = np.abs((MATERIALS["Al"](WL) - 1) / (MATERIALS["Al"](WL) + 1)) ** 2
    for psi in psis:
        for phi in phis:
            for m in (1, 2, 3):
                lam = p * 1000.0 * s * abs(math.cos(phi - psi)) / m
                if lam < WL[0] - 40 or lam > WL[-1] + 40:
                    continue
                eff = (math.sin(math.pi * m * duty) / (math.pi * m)) ** 2
                bw = max(4.0, p * 1000.0 * view.na / m)
                out += eff * np.exp(-0.5 * ((WL - lam) / bw) ** 2)
    out *= al / len(phis)
    return out


def recipe_rgb(recipe, view: View | None = None, stack: Stack | None = None):
    view = view or View()
    stack = stack or Stack()
    gain = 1.0 if view.mode == "brightfield" else 4.0
    return xyz_to_srgb(spectrum_to_xyz(recipe_spectrum(recipe, view, stack)),
                       exposure=view.exposure * gain)


# -- grating design ----------------------------------------------------------
def dominant_wavelength(rgb) -> float:
    """Dominant wavelength (nm) of an sRGB colour: where the ray from the
    D65 white point through the colour's CIE xy chromaticity meets the
    spectral locus. Non-spectral purples, which have none, map to the nearer
    end of the visible band (violet or red)."""
    rgb = np.asarray(rgb, dtype=float)
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    xyz = np.linalg.inv(_M) @ lin
    if xyz.sum() <= 0:
        return 550.0
    x, y = xyz[0] / xyz.sum(), xyz[1] / xyz.sum()
    wx, wy = 0.3127, 0.3290
    ang = math.atan2(y - wy, x - wx)
    # The analytic CMF fit's tails fold back past ~660 nm (x falls again),
    # while the true locus has already converged to one point there: search
    # only where the fit is faithful.
    lams = np.arange(400.0, 661.0, 1.0)
    loc = cmf(lams)
    lx, ly = loc[:, 0] / loc.sum(1), loc[:, 1] / loc.sum(1)
    angs = np.arctan2(ly - wy, lx - wx)
    d = np.abs((angs - ang + np.pi) % (2 * np.pi) - np.pi)
    best = int(np.argmin(d))
    # A purple's ray points into the line of purples, away from every
    # spectral direction by a wide margin: choose the nearer band end.
    if d[best] > math.radians(20):
        return 400.0 if d[0] < d[-1] else 660.0
    return float(lams[best])


@dataclass(frozen=True)
class Tuned:
    pitch_um: float
    order: int
    wavelength_nm: float
    other_visible_orders: tuple[int, ...]


def tune_grating(rgb, layer_name: str, angle: int, view: View, duty: float = 0.4,
                 order: int = 0) -> Tuned:
    """Pitch that diffracts ``rgb``'s hue straight up under ``view``.

    Picks the lowest order m whose pitch the layer can draw, or ``order``. Orders that
    would also land in the visible band are reported, because they tint the
    colour."""
    lay = pdk.layer(layer_name)
    lam = dominant_wavelength(rgb)
    psi = math.radians(angle % 180 + 90)
    geo = math.sin(math.radians(view.elevation)) * abs(math.cos(math.radians(view.azimuth) - psi))
    if geo < 1e-3:
        raise ValueError(f"a {angle} deg grating sends nothing to the camera under {view.label()}")
    min_pitch = (lay.min_width + lay.min_space) * 1.02
    for m in ([order] if order else range(1, 6)):
        p = m * lam / 1000.0 / geo
        if p < min_pitch:
            continue
        # The line must be at least min_width and the gap min_space.
        if p * duty < lay.min_width:
            duty_ok = lay.min_width / p
        else:
            duty_ok = duty
        if p * (1 - duty_ok) < lay.min_space:
            continue
        others = tuple(k for k in range(1, 6) if k != m
                       and 380.0 <= p * 1000.0 * geo / k <= 780.0)
        return Tuned(round(p, 3), m, lam, others)
    raise ValueError(f"no order of {layer_name} reaches {lam:.0f} nm")
