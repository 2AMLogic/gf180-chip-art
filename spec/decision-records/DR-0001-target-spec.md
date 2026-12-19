# DR-0001: Decisions behind the target specification

Status: proposed

Date: 2026-12-19. Proposed in #20.

## Context

[`spec/target-spec.md`](../target-spec.md) states seven targets. Some of
them rest on choices made earlier in the generator and in the CI runner, while
the README's draft table was the only record of the targets, so the reasons
were never written down. This record states four of those choices: what was
decided, why, where it lives and what it costs, so the specification can be
reviewed against them.

Every decision here was already taken in the tree before this record was
written. None is new and none is changed by it.

## D1. An empty cell is the control, and nine whole-die rules are measured against it

**Decision.** Every committed macro is judged by the PDK's own KLayout deck
for variant D, run flat. The same deck also runs on a control: a cell with the
macro's top cell name, database unit and boundary layers (PR boundary 0/0 and
PMNDMY 152/5) and nothing drawn. For nine rules, `DCF.1a`, `DCF.1b`, `M1.4` to
`M5.4`, `MT.3` and `PL.8`, only findings above the control's count are the
artwork's. Every other rule counts in full wherever the artwork fires it, and
any other rule firing on the control fails the run.

**Rationale.** Those nine rules are about the whole die, not about a macro:
metal, COMP and poly coverage, and the requirement that open areas be filled
with dummy COMP. On a lone, mostly empty macro they always fire, as they do on
the template's own logo. On the die the flow's fill meets them and the
precheck checks them. Subtracting a measured control, rather than skipping
rules by name, keeps the control honest: a rule the empty cell trips for any
other reason is no baseline and stops the run. No rule outside the nine is
ever subtracted.

**Where it lives.** `scripts/pdk_drc.py` holds `DECK`, `VARIANT`,
`BOUNDARY_LAYERS` and `DIE_RULES`; `control_for()` builds the control and
`verdict()` applies the rule. `tests/test_pdk_drc.py` pins the nine names and
the arithmetic. The control replaced a list of rule names in commit `cb3677e`;
pull request #14 narrowed the subtraction to these nine rules (issue #12).
Pull request #23 added the pinned verdict per macro in `layout/pdk-drc.jsonl`
and its offline check, `scripts/check_drc_records.py` (issue #21).

**Consequences.** A macro passes alone only if its empty outline is itself
clean apart from the nine rules. A finding on any other rule is always the
artwork's to fix, and the fix is a change to the generator, never to the list
of rules. Whole-die density is not this block's to meet, and this record does
not claim it is met on a die. This is the test condition of row T1.

## D2. Floating metal only: no vias, no nets, no front-end layers

**Decision.** An artwork draws on Metal1 to Metal5 and on nothing else. It
writes no via, has no pin and no port, and connects to no net. Its only other
layers are the PR boundary (0/0) and PMNDMY (152/5) that frame it, as the
wafer.space template's own logo does.

**Rationale.** The template's logo shows the back end alone is enough to make
a picture. Front-end layers (poly, active, silicide block) would add colours
the back end cannot make, but floating poly and active need implant, well and
density handling of their own, and their own DRC coverage, before anything may
be drawn on them. Until that exists the block stays floating metal. With no
net, the artwork cannot change what the die does.

**Where it lives.** `src/gf180_chip_art/pdk.py` holds the layer list: `METALS`
with each layer's GDS number, `LAYERS`, which is the metals and nothing else,
and the two boundary layers `PR_BOUNDARY` and `PMNDMY`. `write_macro` in
`src/gf180_chip_art/build.py` emits the geometry and the views: a LEF macro of
class `BLOCK` with an obstruction on every metal and no pin, a Verilog
blackbox module with no ports, and an empty Liberty cell. The committed files
under `art/*/build/` are what it wrote.

**Consequences.** The router is kept clear of the artwork by the LEF
obstructions, and the flow's dummy fill stays out by PMNDMY. In the five
macros built with a keep-out staircase (the four bevelled-corner variants and
the triangular `corner_swatch`), PMNDMY and the obstructions are that
staircase of boxes instead of one box over the whole macro. There is nothing
to simulate and no net for LVS to compare, so the PDK deck is the whole of the
layout verification. A front-end colour waits on a roadmap item that brings
its own DRC coverage; that is the stretch of row T4.

## D3. Every vertex on the 5 nm grid, edges only at 0, 45, 90 and 135 degrees

**Decision.** Everything the generator writes has every vertex on the 5 nm
grid and every edge at 0, 45, 90 or 135 degrees. Each pattern places its
vertices on that grid. The legaliser then checks grid and angle with the
deck's own primitives, removes anything left over and reports the count.

**Rationale.** The PDK's deck flags an off-grid vertex (`OFFGRID`) and an edge
at any other angle (`ACUTE`) on every drawn layer. Snapping at the source
makes every pattern legal by construction, including where two patterns meet,
and the final check is a net rather than part of the design.

**Where it lives.** `src/gf180_chip_art/pdk.py` holds `DBU_UM`, `GRID_UM`,
`GRID_DBU`, `LEGAL_ANGLES` and the two snapping functions `snap()` and
`snap_up()`. `src/gf180_chip_art/patterns.py` anchors every pattern to the
global origin so it continues seamlessly across pixels; diagonal gratings get
square ends so no acute corner reaches the edge of a region. In
`src/gf180_chip_art/legalize.py`, `violations()` flags edges at other angles,
`offgrid()` counts off-grid vertices, and `legalize()` raises if any survive.
`tests/test_legal.py` asserts both for every layer of each random mixture.

**Consequences.** A grating can face only four ways. A line at another angle
can only be approximated by a staircase, which is a roadmap item, not
something the generator draws today. Horizontal and vertical gratings have
widths and pitches in multiples of 5 nm. For 45° and 135° gratings, the
intercept `c` of successive centre lines (`y = ±x + c`) advances by a step
that is a multiple of 10 nm. The perpendicular pitch is that step divided
by √2. For a desired width `w` (the larger of the requested line width
and the layer minimum), the generator rounds `w / (2√2)` up to the 5 nm
grid to get the offset along each axis, `h`. The perpendicular width is
`2√2 × h`.

## D4. The 140 µm owl fits a die corner

**Decision.** The default owl macro is 140 × 140 µm. Sizes of 200 × 200 µm and
300 × 300 µm are built for the core and are a stretch, not the default.

**Rationale.** The PDK's corner cell, `gf180mcu_fd_io__cor`, leaves a square
of about 144 µm free at the die corner on every drawn layer, which is why the
template's own logo is 143.25 µm. At 140 µm the owl fits that square and costs
no core area. An artwork's size is die area, and the integrating die decides
how much to spend, so the default stays small and a committed macro is not
grown without a reason.

**Where it lives.** The README's "The owl" section and the variant comments in
`art/owl/owl.yaml` state the rationale and the sizes. The committed
`size_um` in `art/owl/build/gf180_chip_art__owl_140.json`,
`gf180_chip_art__owl_200.json` and `gf180_chip_art__owl_300.json` is what
`write_macro` wrote from them; the 140 µm variant uses a 0.4 µm pixel, finer
than the 0.5 µm of the others, so the owl fits its square.

**Consequences.** A die corner takes the owl as a drop-in macro. The 200 and
300 µm sizes spend core area, so they are used only if area remains at the
freeze. The 166 × 122 µm variant with a bevelled corner is a later, tighter
corner fit that row T5 neither requires nor scores. This is row T5.

## Not decided here

- The target and stretch values. They are carried from the README's table
  unchanged.
- Ratification. It follows the repository's own process on the pull request
  that carries the specification.
- The two silicon rows, T6 and T7. They stay unmeasurable until a
  `measurements/` record exists, and the spec lists what they leave open.
- Front-end layers. They are the stretch of row T4 and need their own DRC
  coverage first.

## References

- [`spec/target-spec.md`](../target-spec.md), rows T1, T4 and T5.
- README: "Status", "How it works" and "The owl".
- `scripts/pdk_drc.py`, `scripts/check_drc_records.py` and
  `layout/pdk-drc.jsonl`.
- `src/gf180_chip_art/pdk.py`, `patterns.py`, `legalize.py` and `build.py`.
