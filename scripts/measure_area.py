#!/usr/bin/env python3
"""Measure the post-layout area of every committed macro from its GDS and
write layout/area.json, the record the README's ``Area (measured,
post-layout)`` line cites.

    scripts/measure_area.py                      # rewrite layout/area.json
    scripts/measure_area.py --output OTHER.json  # write the record elsewhere

Needs the ``klayout`` and ``pyyaml`` Python packages, the committed ledger and
the CI workflow: no ``klayout`` binary and no PDK.

``klayout.db`` reads each GDS under art/*/build. Three areas are taken in
integer database units and converted exactly, with the file's database unit,
to um^2 and mm^2: the top cell's bounding box; the PR boundary (0/0), the die
area the macro reserves, which is the headline; and the PMNDMY (152/5), the
area kept free of dummy fill. On a keep-out staircase the PMNDMY is part of
the boundary, so it is never a footprint smaller than what the die reserves.

A macro is measured only against the DRC ledger, layout/pdk-drc.jsonl: the
last record for the macro's path must be clean, carry the GDS's SHA-256,
and match the CI workflow's PDK commit and KLayout version.
A macro without that record has no measured post-layout area. The run then
fails naming each such macro and writes nothing.

tests/test_committed_macros.py measures the committed macros again and
fails if the record, the GDS files, the ledger and the README's line
disagree.
"""

import argparse
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

import klayout.db as db

import check_drc_records
from pdk_drc import BOUNDARY_LAYERS, REPO_ROOT

RECORD = Path("layout/area.json")
README_KEY = "Area (measured, post-layout)"
MM2_PER_UM2 = Decimal("0.000001")
LAYERS = dict(zip(("pr_boundary", "pmndmy"), BOUNDARY_LAYERS, strict=True))
DRC_FIELDS = ("pdk_commit", "klayout_version", "verdict")
NOTE = (
    "Each macro's GDS under art/*/build, read with klayout.db. A macro is here only when the last "
    "record for its path in the DRC ledger is clean, carries the GDS's SHA-256 and matches the CI "
    "workflow's PDK commit and KLayout version. drc repeats that record's pins and verdict. Every number "
    "is exact: box_dbu and each area_dbu2 are integers in the GDS's database unit (dbu_um), and each "
    "area_um2 and area_mm2 is that integer converted with the unit, um2 = dbu2 x dbu_um^2 and "
    "mm2 = um2 x 1e-6, written as a decimal string. bbox is the top cell's bounding box over every "
    "layer, its size_um the width and height. pr_boundary (layer {pr}) is the die area the macro "
    "reserves and is the headline: readme_line, the line the README's Status block shows, gives its "
    "smallest and largest area over the macros. pmndmy (layer {pm}) is the area kept free of dummy "
    "fill; on a keep-out staircase it is part of the boundary, never a footprint smaller than what "
    "the die reserves."
).format(pr="/".join(map(str, LAYERS["pr_boundary"])), pm="/".join(map(str, LAYERS["pmndmy"])))


def _plain(value: Decimal) -> str:
    """A decimal exactly as written, without an exponent or trailing zeros:
    176.000 is ``176`` and 0.030976000 is ``0.030976``."""
    return format(value.normalize(), "f")


def area(area_dbu2: int, dbu: Decimal) -> dict:
    """An area in database units, with its exact um^2 and mm^2."""
    um2 = Decimal(area_dbu2) * dbu * dbu
    return {"area_dbu2": area_dbu2, "area_um2": _plain(um2), "area_mm2": _plain(um2 * MM2_PER_UM2)}


def measure(gds: Path) -> dict:
    """One macro's GDS as ``klayout.db`` reads it: its top cell, its database
    unit, its bounding box and, on each boundary layer, the drawn area.
    Raises ``ValueError`` for a file that is not one cell with something in it."""
    ly = db.Layout()
    try:
        ly.read(str(gds))
    except RuntimeError as exc:
        raise ValueError(f"is not a GDS file KLayout can read ({exc})") from exc
    tops = ly.top_cells()
    if len(tops) != 1:
        raise ValueError(f"has top cells {sorted(cell.name for cell in tops)}")
    box = tops[0].bbox()
    if box.empty():
        raise ValueError("has nothing drawn in its top cell")
    dbu = Decimal(str(ly.dbu))
    measured = {
        "top_cell": tops[0].name,
        "dbu_um": _plain(dbu),
        "bbox": {
            "box_dbu": [box.left, box.bottom, box.right, box.top],
            "size_um": [_plain(Decimal(box.width()) * dbu), _plain(Decimal(box.height()) * dbu)],
            **area(box.width() * box.height(), dbu),
        },
    }
    for name, (layer, datatype) in LAYERS.items():
        drawn = db.Region(tops[0].begin_shapes_rec(ly.layer(layer, datatype)))
        measured[name] = {"layer": [layer, datatype], **area(drawn.area(), dbu)}
    return measured


def describe(macros: dict) -> dict:
    """What the record says of all its macros together: which area is the
    headline, its smallest and largest value, and the README line citing them."""
    by_area = sorted(macros, key=lambda path: Decimal(macros[path]["pr_boundary"]["area_um2"]))
    least, most = (macros[path]["pr_boundary"] for path in (by_area[0], by_area[-1]))
    return {
        "summary": {
            "headline": "pr_boundary",
            "macros": len(macros),
            "min": {key: least[key] for key in ("area_um2", "area_mm2")},
            "max": {key: most[key] for key in ("area_um2", "area_mm2")},
        },
        "readme_line": (f"{README_KEY}: {least['area_mm2']}–{most['area_mm2']} mm² (PR-boundary area, "
                        f"min–max over {len(macros)} macros; {RECORD.as_posix()})"),
    }


def measurements(root: Path) -> tuple[dict | None, list[str]]:
    """The area record for the macros under ``root``, or None and problems
    describing which macros have no measured post-layout area."""
    ledger = check_drc_records.LEDGER
    latest = check_drc_records.load_ledger(root / ledger, key=lambda row: row["gds"])
    if latest is None:
        return None, [f"{ledger}: a line is not a record"]
    pins = check_drc_records.ci_pins(root)
    macros, problems = {}, []
    for gds in sorted(root.glob("art/*/build/*.gds")):
        path = gds.relative_to(root).as_posix()
        digest = hashlib.sha256(gds.read_bytes()).hexdigest()
        row = latest.get(path)
        if row is None:
            problems.append(f"{path}: no DRC record, so no measured post-layout area")
            continue
        if row.get("sha256") != digest:
            problems.append(f"{path}: the latest DRC record is for SHA-256 {row.get('sha256')}, not {digest}")
            continue
        pin_problems = [
            f"{path}: the latest DRC record has {field} {row.get(field)!r}, expected CI pin {expected!r}"
            for field, expected in pins.items() if row.get(field) != expected
        ]
        if pin_problems:
            problems.extend(pin_problems)
            continue
        if not check_drc_records.clean_record(row):
            problems.append(f"{path}: the latest DRC record is incomplete or not clean")
            continue
        try:
            macros[path] = {"sha256": digest, "drc": {key: row[key] for key in DRC_FIELDS}, **measure(gds)}
        except ValueError as exc:
            problems.append(f"{path}: {exc}")
    if not macros and not problems:
        problems.append("no macro GDS under art/*/build")
    if problems:
        return None, problems
    return {"record": "post-layout area of the committed macros, measured from their GDS",
            "note": NOTE, "drc_ledger": ledger.as_posix(), **describe(macros), "macros": macros}, []


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Measure the post-layout area of every committed macro from its GDS and write the record.")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / RECORD, metavar="JSON",
                        help=f"where to write the record (default: {RECORD.as_posix()})")
    args = parser.parse_args()
    record, problems = measurements(REPO_ROOT)
    for line in problems:
        print(line, file=sys.stderr)
    if problems:
        return 1
    for path, entry in record["macros"].items():
        print(f"{path}: {entry['top_cell']}, bbox {' x '.join(entry['bbox']['size_um'])} um, "
              f"PR boundary {entry['pr_boundary']['area_um2']} um2 ({entry['pr_boundary']['area_mm2']} mm2), "
              f"PMNDMY {entry['pmndmy']['area_um2']} um2 ({entry['pmndmy']['area_mm2']} mm2)")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {args.output}: {record['readme_line']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
