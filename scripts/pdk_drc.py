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
control cell: the same outline and boundary layers with nothing drawn. For
those nine rules, ``DIE_RULES``, a finding counts against the artwork when
its rule fires more often on the artwork than on the control. No other rule
is subtracted: it counts in full wherever the artwork fires it, and its
firing on the control at all fails the run too, since an empty macro
explains nothing else and a control that trips it is no baseline. Rules the
control alone explains are listed, never hidden.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Mapping
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DECK = Path("gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc")
VARIANT = "D"
BOUNDARY_LAYERS = [(0, 0), (152, 5)]
DIE_RULES = frozenset({"DCF.1a", "DCF.1b", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT.3", "PL.8"})


def read_report(report: Path) -> tuple[Counter, dict]:
    """Per-rule finding counts, and each rule's description, from a .lyrdb."""
    root = ET.parse(report).getroot()
    counts = Counter(item.findtext("category").strip("'") for item in root.iter("item"))
    desc = {c.findtext("name").strip("'"): " ".join((c.findtext("description") or "").split())
            for c in root.iter("category") if c.findtext("name")}
    return counts, desc


def run_deck(deck: Path, gds: Path, report: Path) -> tuple[Counter, dict]:
    cmd = ["klayout", "-b", "-zz", "-r", str(deck),
           "-rd", f"input={gds}", "-rd", f"report={report}",
           "-rd", f"variant={VARIANT}", "-rd", "run_mode=flat"]
    print(" ".join(cmd), flush=True)
    proc = subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL)
    if proc.returncode != 0 or not report.exists():
        raise SystemExit(f"DRC run failed on {gds.name} (exit {proc.returncode})")
    return read_report(report)


def control_for(gds: Path, out: Path) -> str:
    """Write an empty cell with the artwork's boundary layers and return its name."""
    from klayout import db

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
    return top.name


def verdict(art: Mapping[str, int], ctl: Mapping[str, int]) -> tuple[Counter, list[str]]:
    """The findings the artwork is answerable for, per rule, and the rules
    beyond ``DIE_RULES`` that the control fires."""
    hard = Counter()
    for rule, n in art.items():
        if rule in DIE_RULES:
            n -= ctl.get(rule, 0)
        if n > 0:
            hard[rule] = n
    unexpected = sorted(rule for rule, n in ctl.items() if n > 0 and rule not in DIE_RULES)
    return hard, unexpected


def summary_inputs(gds: Path, pdk_root: Path) -> dict:
    metadata = json.loads((pdk_root / "gf180mcuD/.config/nodeinfo.json").read_text())
    version = subprocess.run(["klayout", "-v"], check=True, text=True, capture_output=True)
    return {
        "gds": Path(os.path.relpath(gds, REPO_ROOT)).as_posix(),
        "sha256": hashlib.sha256(gds.read_bytes()).hexdigest(),
        "pdk_commit": metadata["commit"]["open_pdks"],
        "klayout_version": version.stdout.strip().removeprefix("KLayout "),
        "deck": DECK.as_posix(),
        "variant": VARIANT,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run variant D of the PDK DRC deck on a GDS and its empty control.")
    parser.add_argument("gds", type=Path)
    parser.add_argument("--summary", type=Path, metavar="JSONL",
                        help="append the result and toolchain provenance to a JSON Lines file")
    args = parser.parse_args()
    gds = args.gds.resolve()
    pdk_root = Path(os.environ["PDK_ROOT"])
    deck = pdk_root / DECK
    if args.summary:
        provenance = summary_inputs(gds, pdk_root)
    art, desc = run_deck(deck, gds, gds.with_suffix(".drc.lyrdb"))
    with tempfile.TemporaryDirectory() as tmp:
        ctl_gds = Path(tmp) / gds.name
        top_cell = control_for(gds, ctl_gds)
        ctl, ctl_desc = run_deck(deck, ctl_gds, Path(tmp) / "control.lyrdb")
    hard, unexpected = verdict(art, ctl)
    for rule, n in sorted(hard.items()):
        print(f"  {rule}: {n}  -- {desc.get(rule, '')}")
    for rule in unexpected:
        print(f"  {rule}: {ctl[rule]} on the empty control, not a whole-die fill or coverage rule"
              f"  -- {desc.get(rule) or ctl_desc.get(rule, '')}")
    explained = {r: n for r, n in ctl.items() if n > 0 and r in DIE_RULES}
    if explained:
        print("  also on the empty control (die-level fill and coverage rules): "
              + ", ".join(f"{r} x{n}" for r, n in sorted(explained.items())))
    total = sum(hard.values())
    summary = f"{gds.name}: {total} violation(s) caused by the artwork"
    if unexpected:
        summary += f", and {len(unexpected)} unexpected rule(s) on the empty control"
    print(summary)
    clean = total == 0 and not unexpected
    if args.summary:
        row = {
            **provenance, "top_cell": top_cell, "die_rules": sorted(DIE_RULES),
            "artwork_counts": {**dict.fromkeys(DIE_RULES, 0), **art},
            "control_counts": {**dict.fromkeys(DIE_RULES, 0), **ctl},
            "artwork_violations": total, "unexpected_control_rules": unexpected,
            "verdict": "clean" if clean else "failed",
        }
        with args.summary.open("a", encoding="utf-8") as ledger:
            ledger.write(json.dumps(row, sort_keys=True) + "\n")
    return 0 if clean else 1


if __name__ == "__main__":
    sys.exit(main())
