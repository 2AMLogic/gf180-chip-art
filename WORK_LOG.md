# Work Log

Chronological record of completed work in this repository, maintained by the Guide role.

Entries are grouped by date, newest first. Each entry references the merged PR or closed issue.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

## Archives

## Entries

### 2026-12-25

- **PR #60**: fix(optics): correct the substrate absorption sign in the bright-field reflectance model
- **PR #57**: refactor: remove dead _drop_small and leftover import indirection
- **PR #58**: ci: catch uncommitted and orphaned macros in the rebuild check
- **Issue #53** (closed): Fix the substrate absorption sign in the bright-field reflectance model and test it independently
- **Issue #56** (closed): Remove the dead _drop_small helper and leftover import indirection in the generator
- **Issue #54** (closed): Make the macro rebuild check in CI catch uncommitted and orphaned macros

### 2026-12-24

- **PR #52**: refactor: remove the unused halftone offset option and design_view override
- **PR #50**: fix: remove dead helpers and the non-functional alpha halftone source
- **Issue #51** (closed): Remove the unused halftone 'offset' option and 'design_view' spec override
- **Issue #49** (closed): Remove dead helpers and the non-functional 'alpha' halftone source

### 2026-12-22

- **PR #46**: fix: bound and retry the KLayout download in the pdk-drc CI job
- **PR #47**: docs: write the roadmap
- **Issue #45** (closed): CI flake: KLayout download timed out in pdk-drc

### 2026-12-20

- **PR #42**: feat: record measured post-layout area per macro and cite it in README
- **Issue #40** (closed): Measure post-layout GDS area across all 15 DRC-clean macros and bind README Area status to committed record

### 2026-12-19

- **PR #39**: fix: keep every GDS record within a signed 16-bit length
- **Issue #37** (closed): Committed deepai_200 GDS carries an XY record above the 0x8000 length ceiling
- **PR #36**: test: gate committed macros against spec rows T2, T4 and T5
- **Issue #35** (closed): Gate committed macro build artifacts against spec rows T2, T4 and T5 in pytest and CI
- **PR #34**: docs: align the README Area definition with the netless LVS reading
- **Issue #32** (closed): README: the Area field's definition still requires an LVS match a netless macro cannot make
- **PR #31**: docs: advance design stage and record the netless LVS reading
- **Issue #25** (closed): Decide whether the committed DRC evidence advances Design stage, and reconcile the README prose with the field
- **PR #27**: docs: propose target spec and DR-0001 with a README table guard
- **PR #28**: feat(drc): compare live deck counts with the committed ledger
- **Issue #20** (closed): Draft spec/target-spec.md and DR-0001 (Status: proposed) from the README draft table, with a test condition per row
- **Issue #24** (closed): Cross-check the committed DRC ledger counts against the live pinned deck run in CI
- **PR #23**: feat(drc): record and verify pinned results for each macro
- **Issue #21** (closed): Record the PDK DRC verdict per committed macro and gate it in CI; bring the README macro list in line with art/

### 2026-12-17

- **PR #17**: Bump Repo Skills 0.28.1 -> 0.29.20

### 2026-12-15

- **PR #14**: fix(drc): subtract only the nine whole-die rules from the control
- **Issue #12** (closed): drc: restrict pdk_drc.py control subtraction to expected whole-die fill/coverage rules and add unit tests
- **PR #10**: docs: pin deepai provenance and record v2 literal-pitch wavelengths
- **Issue #8** (closed): docs: pin art/deepai/NOTICE provenance and record the v2 literal-pitch wavelengths
- **PR #7**: feat(art): add wafer_space_v2 (rainbow rocket + deep-ruby dies) and deepai corner artwork

### 2026-12-08

- **PR #5**: feat(corners): add tight-cropped bevel-safe owl_166 (+55%) and wafer_space_171 (+24%) variants
- **PR #4**: feat(corner-swatch): add triangular NE corner-marker calibration swatch macro

### 2026-12-07

- **PR #3**: feat: owl size variants, a reworked wafer.space logo, CIE dominant wavelength
- **PR #1**: fix(ci): run the PDK DRC job on Ubuntu 24.04
- **PR #2**: chore: install Repo Skills v0.28.1
