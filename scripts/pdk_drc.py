#!/usr/bin/env python3
"""Run the PDK's own KLayout DRC runset (variant D: 5LM, 11K top metal) on
one GDS and fail on any violation.

    scripts/pdk_drc.py art/owl/build/gf180_chip_art__owl.gds

Needs a standalone ``klayout`` binary and $PDK_ROOT/gf180mcuD. Writes the
report next to the GDS as ``<cell>.drc.lyrdb`` and prints the counts per
rule. This is the same deck (with the same variant) that the wafer.space
precheck runs, at the PDK commit the run-3 die builds against.
"""

import os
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
    root = ET.parse(report).getroot()
    counts = Counter(item.findtext("category").strip("'") for item in root.iter("item"))
    for rule, n in sorted(counts.items()):
        print(f"  {rule}: {n}")
    total = sum(counts.values())
    print(f"{gds.name}: {total} violation(s)")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
