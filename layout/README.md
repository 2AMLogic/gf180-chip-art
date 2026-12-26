# Layout verification

[`pdk-drc.jsonl`](pdk-drc.jsonl) is the append-only DRC record for the GDS
files in `art/*/build/`. Each line identifies the macro by repository-relative
path, SHA-256 and top cell. It records the deck, variant, installed open_pdks
commit, KLayout executable version, raw per-rule counts for the artwork and
empty control, and the verdict. The nine whole-die rules appear in both sets
of counts, including explicit zeros.

On 2026-12-07, `klt drc --deck gf180mcu` (curated) was verified clean on
`art/owl` and `art/swatch` at klayout-tools commit `7ccd8687` with klayout
0.30.14; it is a local check only, and the PDK's own runset runs in CI through
[`scripts/pdk_drc.py`](../scripts/pdk_drc.py), not through klt.

From the repository root, verify the current GDS files against the toolchain
pins in [the CI workflow](../.github/workflows/ci.yml). This uses Python and
PyYAML and runs offline.

```sh
python3 scripts/check_drc_records.py
```

The `pdk-drc` CI job runs the deck on every macro with `--summary` pointed at
a scratch file, then compares what it wrote with the committed records:

```sh
python3 scripts/check_drc_records.py --live live-drc.jsonl
```

Each live row must repeat the last committed record with the same path, GDS
hash and pins, field for field: top cell, deck, variant, both sets of counts,
the totals derived from them and the verdict. A differing field, or a live
row with no committed record, fails naming the GDS and the field. The
comparison only reads `pdk-drc.jsonl`; the job never appends to it.

To record a run, install the project dependencies and the workflow's KLayout
executable. Enable the pinned PDK with Ciel, then run the deck
on the changed macro.

```sh
export PDK_ROOT="$HOME/pdk"
PDK_COMMIT=$(python3 -c 'import yaml; print(yaml.safe_load(open(".github/workflows/ci.yml"))["env"]["PDK_COMMIT"])')
ciel enable "$PDK_COMMIT" --pdk-root "$PDK_ROOT" --pdk gf180mcuD
python3 scripts/pdk_drc.py art/owl/build/gf180_chip_art__owl_140.gds --summary layout/pdk-drc.jsonl
python3 scripts/check_drc_records.py
```

After a toolchain change, run the same command for every GDS. Commit the
appended lines so earlier runs remain readable. The checker uses the last
entry matching each path, hash and pair of CI pins. A failed run for those
inputs supersedes an earlier pass. The runner also writes the artwork's raw
`.drc.lyrdb` beside its GDS.

## Measured area

[`area.json`](area.json) is the post-layout area of every macro in
`art/*/build/*.gds`, read from each GDS with the `klayout` Python package by
[`scripts/measure_area.py`](../scripts/measure_area.py). For each macro it
gives the bounding box, the PR boundary (0/0), the die area the macro
reserves, and the PMNDMY (152/5), the area kept free of dummy fill, as
integer database units with exact `µm²` and `mm²`. The README's
`Area (measured, post-layout)` line is the record's `readme_line`: the
smallest and largest PR-boundary area over the macros. PMNDMY is a keep-out
area, never a smaller footprint: on a staircase macro it is part of the
boundary.

A macro enters the record only when the last record for its path in
`pdk-drc.jsonl` is clean, carries the GDS's SHA-256 and matches the PDK
commit and KLayout version pinned in the CI workflow. After changing a
macro or either pin, append fresh DRC evidence before measuring. Any macro
without an eligible record fails the run, naming it, and nothing is
written. With the project dependencies installed, from the repository root:

```sh
python3 scripts/measure_area.py
```

Commit the record with the GDS files it measures. `pytest -q` measures the
committed macros again and fails if the record, the GDS files, the DRC
ledger and the README's line disagree.
