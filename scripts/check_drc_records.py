#!/usr/bin/env python3
"""Check the latest pinned DRC evidence for each committed macro: offline, or
the rows a live deck run wrote against the committed records (``--live``)."""

import argparse
import hashlib
import json
import sys
from collections.abc import Iterator
from pathlib import Path

import yaml
from pdk_drc import DECK, DIE_RULES, REPO_ROOT, VARIANT, verdict

LEDGER = Path("layout/pdk-drc.jsonl")
COMPARED = ("top_cell", "deck", "variant", "artwork_counts", "control_counts",
            "artwork_violations", "unexpected_control_rules", "verdict")


def record_key(row: dict) -> tuple:
    """What a record is matched on: the macro's path, GDS hash and both pins."""
    return row["gds"], row["sha256"], row["pdk_commit"], row["klayout_version"]


def load_ledger(ledger: Path, key=record_key) -> dict | None:
    """The last record for each value of ``key``, or None when a line is not a
    record (reported on stderr). A record is matched by ``record_key`` unless
    ``key`` says otherwise, as the area measurement's per-path binding does."""
    latest = {}
    if ledger.exists():
        with ledger.open(encoding="utf-8") as records:
            for number, line in enumerate(records, 1):
                try:
                    row = json.loads(line)
                    latest[key(row)] = row
                except (ValueError, KeyError, TypeError) as exc:
                    print(f"{ledger}:{number}: invalid record ({exc})", file=sys.stderr)
                    return None
    return latest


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


def ci_pins(root: Path) -> dict[str, str]:
    """The workflow's DRC toolchain pins, named as in a ledger record."""
    env = yaml.safe_load((root / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["env"]
    return {"pdk_commit": env["PDK_COMMIT"], "klayout_version": env["KLAYOUT_VERSION"]}


def macro_inputs(root: Path) -> Iterator[tuple[Path, str, str]]:
    """Each committed macro's GDS under ``root``, in sorted order: the file, the
    repository-relative POSIX path a record names it by, and the SHA-256 of its
    bytes, hashed as each is reached."""
    for gds in sorted(root.glob("art/*/build/*.gds")):
        yield gds, gds.relative_to(root).as_posix(), hashlib.sha256(gds.read_bytes()).hexdigest()


def check_records(root: Path) -> int:
    pins = ci_pins(root)
    latest = load_ledger(root / LEDGER)
    if latest is None:
        return 1

    failed = False
    for _, path, digest in macro_inputs(root):
        row = latest.get((path, digest, pins["pdk_commit"], pins["klayout_version"]))
        if row is None:
            print(f"{path}: missing DRC record for SHA-256 {digest} and the CI pins", file=sys.stderr)
            failed = True
        elif not clean_record(row):
            print(f"{path}: latest matching DRC record is incomplete or not clean", file=sys.stderr)
            failed = True
    return int(failed)


def differing(was: dict, now: dict) -> tuple[dict, dict]:
    """The entries of two count dicts that the other does not repeat."""
    return ({rule: n for rule, n in was.items() if now.get(rule) != n},
            {rule: n for rule, n in now.items() if was.get(rule) != n})


def compare_live(committed: dict | None, live: dict) -> list[str]:
    """Why the row a live deck run wrote does not reproduce the committed
    record for the same GDS bytes and pins: one line per differing field,
    none when it does."""
    if committed is None:
        missing = (f"{live['gds']}: no committed DRC record for SHA-256 {live['sha256']}, "
                   f"PDK commit {live['pdk_commit']} and KLayout {live['klayout_version']}")
        return [missing]
    lines = []
    for field in COMPARED:
        was, now = committed.get(field), live.get(field)
        if was == now:
            continue
        if isinstance(was, dict) and isinstance(now, dict):
            was, now = differing(was, now)
        lines.append(f"{live['gds']}: {field} differs (committed {was!r}, live {now!r})")
    return lines


def check_live(ledger: Path, live: Path) -> int:
    """Match each row a deck run appended to ``live`` against the last
    committed record with the same key."""
    committed = load_ledger(ledger)
    rows = load_ledger(live)
    if committed is None or rows is None:
        return 1
    if not rows:
        print(f"{live}: no live DRC records to compare", file=sys.stderr)
        return 1
    failed = False
    for row in rows.values():
        for line in compare_live(committed.get(record_key(row)), row):
            print(line, file=sys.stderr)
            failed = True
    return int(failed)


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the committed PDK DRC records.")
    parser.add_argument("--live", type=Path, metavar="JSONL",
                        help="compare the rows a deck run appended to this file (--summary) with the "
                             "committed records")
    args = parser.parse_args()
    if args.live is None:
        return check_records(REPO_ROOT)
    return check_live(REPO_ROOT / LEDGER, args.live)


if __name__ == "__main__":
    sys.exit(main())
