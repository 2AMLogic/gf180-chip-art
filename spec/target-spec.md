# Target specification

Status: proposed

The seven targets this block is held to, each with the condition that tests
it and the file or CI step that scores it. The rows are carried unchanged
from the README's "Target specification" table, which was the only record of
them until this file. Proposed in #20. Nothing here is ratified: a row becomes
a requirement only when the pull request carrying this file is ratified as the
README describes, and a target value changes only through a decision record.

## Scope of the block

The block makes pictures in metal and nothing else. An artwork is floating
metal on gf180mcuD (five metal layers, 11 kA top metal), shaped like a mark
and DRC-clean under the PDK's own KLayout runset, delivered as a hard macro.
It has no via, no net and no front-end layer. An artwork's size is die area,
which is the integrating die's decision, so defaults stay small.
[DR-0001](decision-records/DR-0001-target-spec.md) records the decisions this
rests on.

## Reading a row

- **Target** is what a committed macro has to meet. **Stretch** is a value to
  aim at beyond the target; a blank stretch cell means none is set.
- A target of `—` means none is set either. Both such rows are measured on
  silicon and nothing has been seen on silicon, so they cannot be scored
  today. [Silicon rows](#silicon-rows) says what record would score them.
- The `Parameter`, `Target` and `Stretch` cells repeat the README's table cell
  for cell, in the same order. `tests/test_target_spec.py` fails when the two
  tables differ, whichever one was edited.
- **Evidence** names what scores the row: a job or step of
  [the CI workflow](../.github/workflows/ci.yml), a test, or a committed
  record.

## Targets

| ID | Parameter | Target | Stretch | Test condition | Evidence |
|---|---|---|---|---|---|
| T1 | PDK DRC, every committed macro (KLayout runset, variant D) | 0 artwork violations after the nine whole-die control adjustments, with no unexpected control findings |  | The PDK's own deck (`gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc`, variant D, flat run) is run on each committed macro and again on an empty cell with the same outline. For the nine whole-die rules (`DCF.1a`, `DCF.1b`, `M1.4` to `M5.4`, `MT.3`, `PL.8`) only findings above the empty cell's count score; every other rule counts in full and must find nothing; and no other rule may fire on the empty cell. | CI job `pdk-drc`, step "Full PDK DRC deck on every committed macro (with empty-cell control)": `scripts/pdk_drc.py` exits 0, and its `drc-reports` artifact holds the reports. The pinned verdict per macro is `layout/pdk-drc.jsonl`, which `scripts/check_drc_records.py` re-checks offline in CI job `test`, step "Check committed PDK DRC records". |
| T2 | Legaliser removals, committed artwork and randomized mixtures | 0 polygons |  | `polygons_removed_by_legaliser` is 0 on every layer of each committed build JSON (`art/*/build/*.json`), and the legaliser removes nothing from the randomized mixtures and the two swatches that `tests/test_legal.py` builds. | The committed half is asserted by `tests/test_committed_macros.py`, which reads every layer entry of the build JSONs that `src/gf180_chip_art/build.py` writes, and the randomized and swatch half by `tests/test_legal.py`; both run in CI job `test`, step "Unit tests". |
| T3 | Rebuild reproducibility (GDS, LEF, .v, .lib) | byte-identical |  | Rebuilding every committed macro from its committed spec (`chip-art build` for each `art/*/*.yaml`, then `chip-art swatch` and `chip-art corner-swatch`) leaves every GDS, LEF, Verilog and Liberty file byte-identical to the committed one. Previews and JSON reports are not compared: they carry floating-point colour and may differ in the last bit. | CI job `test`, step "Committed macros are what the generator makes": `scripts/check_committed_macros.py` rebuilds into a temporary directory and requires the same set of GDS, LEF, Verilog and Liberty files as git tracks under `art/`, each byte-identical. |
| T4 | Layers used | Metal1–Metal5 drawn, 0/0 boundary, 152/5 PMNDMY; no vias, no nets | front-end layers with full DRC coverage | Each committed macro's GDS carries drawn shapes only on Metal1 (34/0), Metal2 (36/0), Metal3 (42/0), Metal4 (46/0) and Metal5 (81/0), framed by the PR boundary (0/0) and PMNDMY (152/5), with nothing on a via or front-end layer. Its LEF declares an obstruction on every metal and no pin, its Verilog module has no ports and its Liberty cell is empty, so no net can connect to it. The stretch is scored the same way once poly, active and silicide block are drawn, each with a deck-equivalent check in `src/gf180_chip_art/legalize.py` and a clean run of T1. | Asserted by `tests/test_committed_macros.py`, run in CI job `test`, step "Unit tests". It reads every committed GDS with the KLayout API and checks each drawn layer against the IDs above and each vertex against the 5 nm grid, and reads the views that `write_macro` in `src/gf180_chip_art/build.py` emits: the LEF must declare `CLASS BLOCK`, no pin and an obstruction on every metal that matches PMNDMY, the Verilog module must have no port and the Liberty cell must be empty. The layer list and IDs live in `src/gf180_chip_art/pdk.py` (`METALS`, `PR_BOUNDARY`, `PMNDMY`). |
| T5 | Owl macro area | 140 × 140 µm (corner) | 200 and 300 µm (core) | `size_um` reads 140 × 140 µm in `art/owl/build/gf180_chip_art__owl_140.json`. The stretch scores when it reads 200 × 200 µm in `gf180_chip_art__owl_200.json` and 300 × 300 µm in `gf180_chip_art__owl_300.json`. The `SIZE` line of each LEF says the same. | Asserted by `tests/test_committed_macros.py`, run in CI job `test`, step "Unit tests": the build JSONs, which `write_macro` in `src/gf180_chip_art/build.py` writes from `size_um` in `art/owl/owl.yaml`, must read those sizes, and so must the PR boundary box of each GDS, the `SIZE` line of each LEF and the README's macro table. The corner rationale is in the README's "The owl" section and in [DR-0001](decision-records/DR-0001-target-spec.md). |
| T6 | Distinct colours under one oblique view, measured on silicon | — | ≥ 6 | Once the calibration-swatch photograph and its viewing setup are committed, count the colours in one oblique photograph of the swatch or an artwork on silicon. At least six colours in that single view must be distinct under the record's stated rule. | None yet. Unmeasurable before silicon: no artwork has been photographed and `measurements/` does not exist. It would be scored by the record described under "Silicon rows". |
| T7 | Predicted vs measured hue, swatch gratings | — | within 15 nm dominant wavelength | For each line-grating tile of the swatch, the dominant wavelength measured from a silicon photograph is within 15 nm of what the optics model predicts for the same recipe under the same view. Tiles are matched to recipes by the swatch's tile key. | None yet, as T6. It would be scored by a "Silicon rows" record that pairs each tile's measured wavelength with the model's `dominant_wavelength` for that recipe and view. |

## Silicon rows

T6 and T7 are the only rows nothing in this repository can score. Every colour
in the README and in the build previews is the optics model's prediction, and
the passivation stack over the top metal is an assumption. Neither row can be
read as met until the calibration swatch has been photographed on silicon and
the photograph and its viewing setup are committed under `measurements/`.
Once that swatch record exists, T6 takes its count from one oblique
photograph of either the swatch or an identified artwork. An artwork
photograph needs its own recorded viewing setup. T7 uses the swatch tiles.

A record that scores one of them is a directory under `measurements/` holding:

- **What was photographed.** The shuttle or run, the die, and the macro's cell
  name with the SHA-256 of the GDS it was built from, which is the hash
  `layout/pdk-drc.jsonl` records for the same file.
- **The photograph**, as shot, and any processed image derived from it.
- **The illumination and viewing setup.** Where the light comes from
  (elevation and azimuth from the normal, or ring illumination), the
  illuminant, the exposure, and the camera's aperture or numerical aperture,
  so the view can be written as the model's `View` and predicted for.
- **The score.** For T6, the count of distinct colours and the rule that
  called two colours the same. For T7, one line per grating tile with its
  measured dominant wavelength beside the predicted one, each tile named by
  its entry in the swatch's tile key (`key` in the swatch build JSON).

## Row notes

- **T1.** The empty control has the macro's outline and boundary layers and
  nothing else. Which rules are subtracted, and why only those, is decision
  D1 of [DR-0001](decision-records/DR-0001-target-spec.md).
- **T4.** PMNDMY is one box over the whole macro, except in the five macros
  built with a keep-out staircase: the four bevelled-corner variants
  (`owl_166`, `wafer_space_171`, `wafer_space_v2_171`, `deepai_166`) and the
  triangular `corner_swatch`.
- **T5.** The committed `owl_166` measures 166 × 122 µm and has a bevelled
  corner. T5 scores only the 140, 200 and 300 µm sizes. Both stretch sizes are
  committed. They stay a stretch because they spend core area.

## Open at proposal

For the reviewers to settle before ratification. Neither changes a value in
the table.

1. T6 does not say when two colours count as distinct. This draft leaves the
   rule to the record, which must state it.
2. T7 does not say whether every grating tile must be within 15 nm or only
   their average. This draft reads it per tile.
