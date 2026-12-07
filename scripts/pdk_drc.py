#!/usr/bin/env python3
"""Run the PDK's own KLayout DRC runset (variant D: 5LM, 11K top metal) on
one GDS and fail on any violation the artwork causes.

    scripts/pdk_drc.py art/owl/build/gf180_chip_art__owl_140.gds

Needs a standalone ``klayout`` binary, the ``klayout`` Python package, and
$PDK_ROOT/gf180mcuD. This is the same deck and variant the wafer.space
precheck runs, at the PDK commit the run-3 die builds against.

**Empty-cell control.** Some rules are about the whole die, not about a
macro: metal, COMP and poly coverage, and the requirement that open areas be
filled with dummy COMP (DCF.1a). On a lone, mostly empty artwork macro they
always fire, as they do on the template's own logo; on the die the flow's
fill meets them and precheck checks them. So the deck is also run on a
control cell: the same outline and boundary layers with nothing drawn. A
finding counts against the artwork when its rule fires more often on the
artwork than on the control. Rules the control alone explains are listed,
never hidden.
"""

import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import klayout.db as db

BOUNDARY_LAYERS = [(0, 0), (152, 5)]


def run_deck(deck: Path, gds: Path, report: Path) -> tuple[Counter, dict]:
    cmd = ["klayout", "-b", "-zz", "-r", str(deck),
           "-rd", f"input={gds}", "-rd", f"report={report}",
           "-rd", "variant=D", "-rd", "run_mode=flat"]
    print(" ".join(cmd), flush=True)
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL)
    if proc.returncode != 0 or not report.exists():
        raise SystemExit(f"DRC run failed on {gds.name} (exit {proc.returncode})")
    root = ET.parse(report).getroot()
    counts = Counter(item.findtext("category").strip("'") for item in root.iter("item"))
    desc = {c.findtext("name").strip("'"): " ".join((c.findtext("description") or "").split())
            for c in root.iter("category") if c.findtext("name")}
    return counts, desc


def control_for(gds: Path, out: Path) -> None:
    """An empty cell with the artwork's top-cell name and boundary layers."""
    src = db.Layout()
    src.read(str(gds))
    top = src.top_cell()
    ly = db.Layout()
    ly.dbu = src.dbu
    c = ly.create_cell(top.name)
    for l, d in BOUNDARY_LAYERS:
        li_src = src.find_layer(l, d)
        if li_src is None:
            continue
        c.shapes(ly.layer(l, d)).insert(db.Region(top.begin_shapes_rec(li_src)))
    ly.write(str(out))


def main() -> int:
    gds = Path(sys.argv[1]).resolve()
    deck = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"
    art, desc = run_deck(deck, gds, gds.with_suffix(".drc.lyrdb"))
    with tempfile.TemporaryDirectory() as tmp:
        ctl_gds = Path(tmp) / gds.name
        control_for(gds, ctl_gds)
        ctl, _ = run_deck(deck, ctl_gds, Path(tmp) / "control.lyrdb")
    hard = {r: n - ctl.get(r, 0) for r, n in art.items() if n > ctl.get(r, 0)}
    for rule, n in sorted(hard.items()):
        print(f"  {rule}: {n}  -- {desc.get(rule, '')}")
    if ctl:
        print("  also on the empty control (die-level fill and coverage rules): "
              + ", ".join(f"{r} x{n}" for r, n in sorted(ctl.items())))
    total = sum(hard.values())
    print(f"{gds.name}: {total} violation(s) caused by the artwork")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
