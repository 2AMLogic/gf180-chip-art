# Roadmap

gf180-chip-art turns an image into a DRC-clean hard macro of floating metal
on gf180mcuD, choosing for every pixel among thin-film interference,
halftones and diffraction gratings ([README](README.md)). It is driving
toward two things: a ratified target specification whose seven rows
([`spec/target-spec.md`](spec/target-spec.md), T1 to T7) are each scored by
recorded evidence, and colours that are measured rather than predicted, which
needs the calibration swatch photographed on silicon and committed under
`measurements/`. Until a colour is measured that way, it is the optics
model's prediction.

The block draws metal only today: no vias, no nets, no front-end layers.
Front-end layers have their own prerequisites (see [Later](#later)), and
whether to schedule them before silicon is an
[open question](#open-direction-questions).

Status as of 2026-12-22, `main` @ `74710d9`. This file orders the work. It
is not evidence: the records are [`layout/pdk-drc.jsonl`](layout/pdk-drc.jsonl),
[`layout/area.json`](layout/area.json), the build JSONs under `art/*/build/`
and the CI workflow, and the targets are in [`spec/`](spec/README.md).
`WORK_PLAN.md` is a generated snapshot of the tracker, not direction.

## Where it stands

Done and evidenced on `main`:

- **15 committed macros** in six artworks (owl, wafer.space, wafer.space v2,
  DeepAI, calibration swatch, corner swatch), listed in the
  [README's Status section](README.md#status).
- **Design stage `layout-DRC-LVS-clean`** (#25). Every macro is clean under
  the PDK's own KLayout runset for variant D against an empty-cell control,
  recorded per macro in [`layout/pdk-drc.jsonl`](layout/pdk-drc.jsonl) (#21)
  and repeated and cross-checked by CI (#24). The macros are floating metal
  with no nets, so LVS is inapplicable and no LVS comparison was performed.
- **Measured area** 0.0196–0.09 mm² (PR-boundary area, smallest to largest
  macro), in [`layout/area.json`](layout/area.json), bound to the clean DRC
  record for each GDS (#40).
- **Spec rows T1 to T5 are scored by CI**: T1 by the `pdk-drc` job, T3 by the
  rebuild-and-diff step, T2, T4 and T5 by `tests/test_committed_macros.py`
  (#35). The T5 stretch sizes (200 and 300 µm owl) are committed.
- **The target spec and DR-0001 are written** (#20), with a guard that keeps
  the README table and the spec table identical.

Not done:

- **The spec is not ratified.** [`spec/target-spec.md`](spec/target-spec.md)
  and [DR-0001](spec/decision-records/DR-0001-target-spec.md) are both
  `Status: proposed`; nothing in `spec/` is a ratified requirement yet
  ([`spec/README.md`](spec/README.md)).
- **Nothing has been seen on silicon.** `measurements/` does not exist, so
  T6 and T7 cannot be scored and bright-field colours especially are guesses
  ([README](README.md#status)).

## Now

- **Keep CI honest on `main`.** The `pdk-drc` job failed on timed-out
  KLayout downloads (#45). The download host answers again as of 2026-12-22;
  a fix that bounds and retries the download is in review in #46.

The tracker holds no other open work item. What follows is ordered from what
the repository's own documents say comes after, and none of it has an issue
yet.

## Next

- **Ratify the target spec.** The process is in the
  [README](README.md#target-specification-draft--engineering-to-ratify) and
  [`CLAUDE.md`](CLAUDE.md): a pull request sets the status, an EE reviewer and
  a market reviewer record their reviews against its head, and the operator
  ratifies. The two points listed under
  [Open at proposal](spec/target-spec.md#open-at-proposal) (when two colours
  count as distinct for T6; per tile or average for T7) are for the reviewers
  to settle first.

## Later

Both are named as roadmap items in the README and DR-0001, with no issue and
no design yet:

- **Front-end layers** (poly, active, silicide block), the stretch of T4.
  They add colours the back end cannot make, and need implant, well and
  density handling and their own DRC coverage before anything is drawn on
  them (DR-0001 D2).
- **Gratings at any angle**, by staircase approximation. The PDK allows only
  0, 45, 90 and 135 degree edges, so a grating faces only four ways today
  (DR-0001 D3).

## Blocked and waiting

- **Measured colour (T6, T7), and the `silicon` design stage.** Blocked on a
  photograph of the calibration swatch on a real die. The record it needs
  (what was photographed, the photograph, the viewing setup, the score) is
  specified under [Silicon rows](spec/target-spec.md#silicon-rows). No agent
  can produce it.
- **Ratification** waits on the operator, after the reviews above.

## Not planned

Ruled out by [`CLAUDE.md`](CLAUDE.md) and DR-0001:

- **Vias, pins, ports or any connection to a net.** Floating metal only.
- **Waiving or skipping a DRC rule by name**, or accepting a non-zero
  legaliser removal count on committed artwork. A finding is a generator bug.
- **Growing a committed macro without a reason in the PR.** An artwork's size
  is the integrating die's decision; defaults stay small.
- **Presenting a predicted colour as measured.**
- **Relicensing a mark, or copying one** into examples, tests or other
  artwork.
- **Relaxing the spec to make a result pass.** A target changes only through
  a decision record.
- **A simulation flow.** The block has no circuit.

## Open direction questions

1. The spec PR (#27) merged with `Status: proposed`. Should a ratifying pull
   request for `spec/target-spec.md` and DR-0001 be opened now, or does
   ratification wait for something else first?
2. Is there a die and a run on which the calibration swatch (`swatch` or
   `corner_swatch`) will be fabricated and photographed, and who commits the
   `measurements/` record? The repository names no run.
3. Of the two "Later" items, front-end layers and staircase gratings at any
   angle, which comes first, and should either be started before silicon
   measurements exist to calibrate the optics model?
4. The design-stage ladder has `extracted-verified` between the current rung
   and `silicon`. What, if anything, does that rung mean for a netless
   floating-metal macro, in the way #25 decided the LVS reading?
5. Is more artwork (new marks or new sizes) wanted, or is the committed set
   of 15 macros the intended set until silicon comes back?
