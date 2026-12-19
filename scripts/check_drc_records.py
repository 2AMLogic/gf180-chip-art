#!/usr/bin/env python3
"""Check the latest pinned DRC evidence for each committed macro, offline."""

import hashlib
import json
import sys
from pathlib import Path

import yaml
from pdk_drc import DECK, DIE_RULES, REPO_ROOT, VARIANT, verdict


def clean_record(row: dict) -> bool:
    expected = {
        "deck": DECK.as_posix(), "variant": VARIANT, "die_rules": sorted(DIE_RULES),
        "verdict": "clean", "artwork_violations": 0, "unexpected_control_rules": [],
    }
    if not row.get("top_cell") or any(row.get(key) != value for key, value in expected.items()):
        return False
    art, ctl = row.get("artwork_counts"), row.get("control_counts")
    for counts in (art, ctl):
        if not isinstance(counts, dict) or not DIE_RULES.issubset(counts):
            return False
        if any(type(n) is not int or n < 0 for n in counts.values()):
            return False
    hard, unexpected = verdict(art, ctl)
    return not hard and not unexpected


def check_records(root: Path) -> int:
    pins = yaml.safe_load((root / ".github/workflows/ci.yml").read_text())["env"]
    ledger = root / "layout/pdk-drc.jsonl"
    latest = {}
    if ledger.exists():
        with ledger.open(encoding="utf-8") as records:
            for number, line in enumerate(records, 1):
                try:
                    row = json.loads(line)
                    latest[row["gds"], row["sha256"], row["pdk_commit"], row["klayout_version"]] = row
                except (ValueError, KeyError, TypeError) as exc:
                    print(f"{ledger}:{number}: invalid record ({exc})", file=sys.stderr)
                    return 1

    failed = False
    for gds in sorted(root.glob("art/*/build/*.gds")):
        path = gds.relative_to(root).as_posix()
        digest = hashlib.sha256(gds.read_bytes()).hexdigest()
        row = latest.get((path, digest, pins["PDK_COMMIT"], pins["KLAYOUT_VERSION"]))
        if row is None:
            print(f"{path}: missing DRC record for SHA-256 {digest} and the CI pins", file=sys.stderr)
            failed = True
        elif not clean_record(row):
            print(f"{path}: latest matching DRC record is incomplete or not clean", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(check_records(REPO_ROOT))
