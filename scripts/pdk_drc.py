#!/usr/bin/env python3
"""Run the PDK's own KLayout DRC runset (variant D: 5LM, 11K top metal) on
one GDS and fail on any violation.

    scripts/pdk_drc.py art/owl/build/gf180_chip_art__owl.gds

Needs a standalone ``klayout`` binary and $PDK_ROOT/gf180mcuD. Writes the
report next to the GDS as ``<cell>.drc.lyrdb`` and prints the counts per
rule. This is the same deck (with the same variant) that the wafer.space
precheck runs, at the PDK commit the run-3 die builds against.

Die-level rules are reported, not counted. The PDK's density deck
(``rule_decks/density.rb``) holds rules that measure coverage over the whole
die: Metal1-5 and top-metal coverage of at least 30%, and COMP and poly
density. On a lone macro they measure the macro's bounding box, so a
mostly-empty artwork cell, like the template's own logo, always "fails"
them. On the die they are met by the flow's fill and checked by precheck.
Their IDs are read from that file in the pinned PDK, not typed here. A rule
from it that is not a whole-die coverage rule (one that reports anything
other than the full extent) fails this run like any other.
"""

import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path


def main() -> int:
    gds = Path(sys.argv[1]).resolve()
    pdk_root = Path(os.environ["PDK_ROOT"])
    deck = pdk_root / "gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"
    report = gds.with_suffix(".drc.lyrdb")
    cmd = ["klayout", "-b", "-zz", "-r", str(deck),
           "-rd", f"input={gds}", "-rd", f"report={report}",
           "-rd", "variant=D", "-rd", "run_mode=flat"]
    print(" ".join(cmd), flush=True)
    proc = subprocess.run(cmd)
    if proc.returncode != 0 or not report.exists():
        print(f"DRC run failed (exit {proc.returncode})")
        return 2
    density_rb = deck.parent / "rule_decks/density.rb"
    die_level = set(re.findall(r"extent\.output\(\s*'([A-Za-z0-9._]+)'", density_rb.read_text()))
    root = ET.parse(report).getroot()
    counts = Counter(item.findtext("category").strip("'") for item in root.iter("item"))
    hard = {r: n for r, n in counts.items() if r not in die_level}
    soft = {r: n for r, n in counts.items() if r in die_level}
    desc = {c.findtext("name").strip("'"): (c.findtext("description") or "").strip()
            for c in root.iter("category") if c.findtext("name")}
    for rule, n in sorted(hard.items()):
        print(f"  {rule}: {n}  -- {' '.join(desc.get(rule, '').split())}")
    if soft:
        print(f"  die-level coverage rules, met by fill and checked by precheck: "
              f"{', '.join(sorted(soft))}")
    total = sum(hard.values())
    print(f"{gds.name}: {total} violation(s)")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
