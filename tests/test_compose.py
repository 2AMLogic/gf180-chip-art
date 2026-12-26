"""The artwork spec reader (``compose.ArtSpec``) refuses a spec that still
uses the removed ``auto`` ink mode. An unknown key on an ink is otherwise
ignored, so without the refusal such an ink would silently draw nothing."""

import pytest
import yaml

from gf180_chip_art.compose import ArtSpec

AUTO_INK = {"name": "sky", "match": ["#3ad8ff"], "auto": {"view": {"mode": "brightfield"}}}


def load(tmp_path, ink: dict) -> list[ArtSpec]:
    path = tmp_path / "spec.yaml"
    path.write_text(yaml.safe_dump({"name": "probe", "image": "probe.png", "pixel_um": 1.0,
                                    "inks": [ink]}), encoding="utf-8")
    return ArtSpec.load_all(path)


def test_ink_with_layers_loads(tmp_path):
    ink = load(tmp_path, {"name": "outline", "match": ["#3ad8ff"],
                          "layers": {"Metal5": "solid"}})[0].inks[0]
    assert list(ink.fixed) == ["Metal5"]


@pytest.mark.parametrize("auto", [{}, None, AUTO_INK["auto"]])
def test_auto_ink_is_refused(tmp_path, auto):
    # Control: the same ink loads once the key is gone.
    assert len(load(tmp_path, {"name": "sky", "match": ["#3ad8ff"]})[0].inks) == 1
    with pytest.raises(ValueError, match="ink 'sky'.*auto"):
        load(tmp_path, {**AUTO_INK, "auto": auto})
