import math

import numpy as np
import pytest

from gf180_chip_art import optics, pdk
from gf180_chip_art.patterns import Grating, Recipe, Solid

OBLIQUE = optics.View(mode="oblique", elevation=60, azimuth=0)


@pytest.mark.parametrize("hexcol,lo,hi", [("#2ee8f3", 480, 505), ("#efa242", 570, 595),
                                          ("#ff3020", 600, 640), ("#3050ff", 440, 480)])
def test_dominant_wavelength(hexcol, lo, hi):
    rgb = np.array([int(hexcol[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    assert lo <= optics.dominant_wavelength(rgb) <= hi


def test_tuned_pitch_obeys_grating_equation():
    rgb = np.array([0.18, 0.91, 0.95])
    t = optics.tune_grating(rgb, "Metal1", 90, OBLIQUE)
    lam = t.pitch_um * 1000 * math.sin(math.radians(60)) / t.order
    assert abs(lam - t.wavelength_nm) < 2
    # Top metal cannot reach it in first order, so it must go to a higher one.
    t5 = optics.tune_grating(rgb, "Metal5", 90, OBLIQUE)
    assert t5.order >= 2
    assert t5.pitch_um >= pdk.layer("Metal5").min_width + pdk.layer("Metal5").min_space


def test_grating_parallel_to_light_is_refused():
    with pytest.raises(ValueError):
        optics.tune_grating(np.array([0.2, 0.9, 0.9]), "Metal1", 0, OBLIQUE)


def test_oblique_light_darkens_flat_metal_and_lights_gratings():
    flat = optics.recipe_spectrum(Recipe.of({"Metal5": Solid()}), OBLIQUE, optics.Stack())
    grat = optics.recipe_spectrum(Recipe.of({"Metal1": Grating(0.566, 90)}), OBLIQUE, optics.Stack())
    assert flat.max() == 0
    peak = optics.WL[grat.argmax()]
    assert abs(peak - 566 * math.sin(math.radians(60))) < 10


def test_reflectance_physical():
    for top in [None, "Metal1", "Metal3", "Metal5"]:
        r = optics.Stack().spectrum(top)
        assert (r >= 0).all() and (r <= 1).all()


def _airy(films, ns, wl):
    """Airy recursion, independent of the transfer matrix in ``optics``.

    It uses the opposite time convention, so absorbing indices are ``n + ik``
    here. ``films`` is (index_fn, thickness_nm), top first; ``ns`` is the
    substrate index at each ``wl``."""
    indices = [np.ones_like(wl)] + [nfn(wl) for nfn, _ in films] + [ns]

    def fresnel(a, b):
        return (a - b) / (a + b)

    r = fresnel(indices[-2], indices[-1])
    for i in range(len(films), 0, -1):  # from the deepest film upwards
        phase = np.exp(4j * np.pi * indices[i] * films[i - 1][1] / wl)
        top = fresnel(indices[i - 1], indices[i])
        r = (top + r * phase) / (1 + top * r * phase)
    return np.abs(r) ** 2


@pytest.mark.parametrize("top", [None, "Metal1", "Metal2", "Metal3", "Metal4", "Metal5"])
def test_reflectance_matches_airy_recursion(top):
    films, substrate = optics.Stack().surface_films(top)
    tabulated = optics.MATERIALS[substrate](optics.WL)
    # Take n and |k| only, so the sign under test does not leak into the check.
    n, k = tabulated.real, np.abs(tabulated.imag)
    got = optics.reflectance(films, substrate)
    np.testing.assert_allclose(got, _airy(films, n + 1j * k, optics.WL), rtol=0, atol=1e-9)
    # Negative control: the other substrate sign is visibly a different answer.
    assert np.abs(got - _airy(films, n - 1j * k, optics.WL)).max() > 0.01


def test_reflectance_quarter_wave_film(monkeypatch):
    n_film, n_sub, wl = 1.38, 2.25, np.array([550.0])
    monkeypatch.setitem(optics.MATERIALS, "lossless", lambda w: np.full_like(w, n_sub, dtype=complex))
    films = [(lambda w: np.full_like(w, n_film), 550.0 / (4 * n_film))]
    expected = ((n_sub - n_film**2) / (n_sub + n_film**2)) ** 2
    assert optics.reflectance(films, "lossless", wl)[0] == pytest.approx(expected, abs=1e-12)


def test_dominant_wavelength_orders_a_rainbow():
    hexes = ["4000ff", "0060ff", "00c8ff", "00ffa0", "60ff00", "ffe000", "ff8000", "ff1000"]
    lams = [optics.dominant_wavelength(np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)]) / 255)
            for h in hexes]
    assert lams == sorted(lams), lams
    assert 585 <= lams[-2] <= 600  # orange is not mistaken for deep red
