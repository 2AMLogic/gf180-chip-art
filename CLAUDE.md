# gf180-chip-art — agent instructions

Open-source canary block: multi-layer chip artwork on the gf180mcu PDK,
designed and verified by AI agents. The block is a **generator**
(`src/gf180_chip_art`) plus the artwork it builds (`art/`): each artwork is
a hard macro (GDS, LEF, blackbox Verilog, empty Liberty) shaped like the
wafer.space template's own logo, so a die integrates it as a pinned macro.

- **PDK**: gf180mcuD (5 metal layers, 11 kA top metal), the variant the
  wafer.space shuttle uses. Rule values the generator relies on live in
  `src/gf180_chip_art/pdk.py`, each traced to the PDK deck file it comes from;
  `tests/test_pdk_facts.py` re-reads them from an installed PDK.
- **DRC is the product.** A generated cell that is not clean under the PDK's
  own KLayout runset (`scripts/pdk_drc.py`, run by CI on every committed
  macro) is a bug in the generator, never something to waive. "Clean"
  means no finding beyond what the same runset reports on an empty cell
  with the macro's outline: on a lone macro that control always trips the
  nine whole-die fill and coverage rules (DCF.1a, DCF.1b, M1.4 to M5.4,
  MT.3, PL.8), which the die's fill meets and the die's precheck checks.
  The runner prints them on every run, and any count above the control
  fails. That is the whole exception: no rule is ever skipped by name. The
  legaliser's last-resort removal (`polygons_removed_by_legaliser` in each
  build's JSON) must stay at zero for committed artwork; the randomized tests
  in `tests/test_legal.py` hold the generator to that. Fix the cause, don't
  raise the tolerance.
- **Layout through klayout-tools where it fits.** `klt drc --deck gf180mcu`
  is the fast local check. Where klayout-tools is awkward, missing a
  capability or wrong, file an issue at `2AMLogic/klayout-tools` describing
  the tool gap generically, with no design-specific detail.
- **Say what is modelled and what is measured.** The optics model
  (`optics.py`) predicts colours from textbook constants and the PDK's
  heights; the passivation stack is an assumption. Previews are predictions.
  Never present a predicted colour as a measured one: a colour is measured
  only once the calibration swatch has been photographed on silicon and the
  photo is committed under `measurements/` with the view it was taken in.
- **Committed macros are reproducible.** After changing the generator, run
  `chip-art build` for every spec and `chip-art swatch`, and commit the
  outputs: CI runs `scripts/check_committed_macros.py`, which rebuilds them
  and fails on any byte difference in GDS, LEF, Verilog or Liberty, and on a
  macro that is produced but not committed or committed but not produced.
- **Mind the licence split.** Everything is Apache-2.0 except the marks:
  `art/owl/` (Two AM Logic), `art/wafer_space/` and `art/wafer_space_v2/`
  (wafer.space's logo, derived from the template's Apache-2.0 image) and
  `art/deepai/` (DeepAI, Inc.), each under its own NOTICE.
  Never copy a mark into examples, tests or other artwork, and never
  relicense one.
- Spec changes go through `spec/` with a decision record. Agents do not relax
  the ratified spec to make a result pass.
- **Ratification is a merged PR, and the status line merges with it.**
  Open the record's PR with `Status: proposed`. When ready, set
  `Status: RATIFIED` or mark only the ratified rows for a partial ratification.
  Push the status change in the ratifying PR before requesting any review.
  A change to a spec row or bound needs an EE review and a market review; a
  process record (no spec row or bound) needs only the EE review, and a record
  whose classification is unclear gets both. The reviewers must be distinct,
  and neither may have authored the PR or the design. They follow
  centrally pinned instructions and record their reviews against that head.
  Once the operator ratifies and `2am/ratification` turns green, merge that
  head. If you push again, repeat the reviews that apply on the new head
  before the operator ratifies it. Keep reviewer files out of this repo.
- **Scope discipline.** This block makes pictures in metal and nothing else:
  no vias, no connection to any net, no front-end layers until the roadmap
  item for them lands with its own DRC coverage. Floating metal only. The
  likeliest mistake is spending die area: an artwork's size is the
  integrating die's decision, so keep defaults small and never grow a
  committed macro without a reason in the PR.

## Harness bootstrap

The DRC half comes from the wafer.space template itself: the logo macro in
`gf180-ws-run3/ip/gf180mcu_ws_ip__logo` (its `make_gds.py` and Makefile DRC
call) is the pattern this generator extends, and CI runs the same PDK deck at
the PDK commit `gf180-ws-run3` pins. There is no simulation half: the block
has no circuit.

## Direction

Where this project is going, and what is next, is in [`ROADMAP.md`](ROADMAP.md).
Read it before proposing or planning work. `WORK_PLAN.md` is a generated
snapshot of the tracker, not direction.

<!-- BEGIN LOOM ORCHESTRATION -->
This repository uses [Loom](https://github.com/2AMLogic/loom) for AI-powered development orchestration — see the Loom repository for the full guide (roles, labels, worktrees, configuration). When installed, Loom also writes a locally-substituted copy of that guide to `.loom/CLAUDE.md`.

Work is coordinated through `loom:` labels on issues and pull requests, and the same roles run either under `loom-daemon` or by hand in an attended session — daemon mode is optional. Create the labels once with `.loom/scripts/sync-labels.sh` (an install ships `.github/labels.yml` but does not create the labels on the forge). A pull request ready for review carries `loom:review-requested`; Judge reviews it and applies `loom:pr` (approved) or `loom:changes-requested`; Doctor fixes a `loom:changes-requested` pull request and returns it to `loom:review-requested`. Only a `loom:pr` pull request gets merged, and always via this repo's merge script (`.loom/scripts/merge-pr.sh`) — never a raw forge merge command such as `gh pr merge`. Full state machine: `.loom/docs/label-state-machine.md`.
<!-- END LOOM ORCHESTRATION -->

<!-- BEGIN REPO-SKILLS -->
This repository has [Repo Skills](https://github.com/2AMLogic/repo) v0.29.20 installed —
general repository hygiene and environment commands invoked as `/repo:<command>`. Run
`/repo:help` for the command list, or see `.claude/skills/repo/SKILL.md` for the full
guide. Hygiene commands apply safe, reversible fixes by default and report each
change; run with `--ask` to review first, and `--prune` to allow irreversible
removals. Managed by `install.sh` — edit outside the markers only.
<!-- END REPO-SKILLS -->
