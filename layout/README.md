# Layout verification

[`pdk-drc.jsonl`](pdk-drc.jsonl) is the append-only DRC record for the GDS
files in `art/*/build/`. Each line identifies the macro by repository-relative
path, SHA-256 and top cell. It records the deck, variant, installed open_pdks
commit, KLayout executable version, raw per-rule counts for the artwork and
empty control, and the verdict. The nine whole-die rules appear in both sets
of counts, including explicit zeros.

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
