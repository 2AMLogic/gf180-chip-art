"""Re-read the rule values in pdk.py from an installed PDK, when there is one
(PDK_ROOT/gf180mcuD or ~/.ciel/gf180mcuD). CI installs it; locally the test
skips without one."""

import os
import re
from pathlib import Path

import pytest

from gf180_chip_art import pdk


def _deck():
    for root in [os.environ.get("PDK_ROOT"), str(Path.home() / ".ciel")]:
        if root:
            d = Path(root) / "gf180mcuD/libs.tech/klayout/tech/drc"
            if d.is_dir():
                return d
    pytest.skip("no gf180mcuD PDK installed")


def test_lower_metal_rules():
    text = (_deck() / "rule_decks/metal.rb").read_text()
    for i in range(1, 6):
        m = re.search(rf"{i} => {{ metal_drawn: 'metal{i}_drawn', min_width: ([\d.]+), min_space: ([\d.]+) }}", text)
        assert m, i
        if i < 5:  # Metal5 is the top metal in a 5LM stack: MT rules apply
            lay = pdk.layer(f"Metal{i}")
            assert (lay.min_width, lay.min_space) == (float(m[1]), float(m[2]))
    assert "0.1444" in text


def test_top_metal_11k_rules():
    text = (_deck() / "rule_decks/metaltop.rb").read_text()
    sec = text[text.index("9k/11k"):]
    m5 = pdk.layer("Metal5")
    assert f"width({m5.min_width}.um" in sec
    assert f"space({m5.min_space}.um" in sec
    assert f"{m5.wide_space}.um" in sec
    assert f"{m5.min_area}.um" in sec


def test_d_variant_is_5lm_11k():
    text = (_deck() / "options.rb").read_text()
    assert re.search(r"'gf180mcuD' => \{ metal_top: '11K', mim_option: 'B', metal_level: '5LM' \}", text)
