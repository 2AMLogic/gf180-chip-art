# gf180-chip-art

Multi-layer chip artwork on the [gf180mcu](https://github.com/google/gf180mcu-pdk)
open PDK, designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the open-source
flow.

It turns an image into a DRC-clean hard macro for a die, choosing for every
pixel among the three ways metal on a chip makes colour: **thin-film
interference** (which layer reflects, under how much glass), **halftones**
(how much of it), and **diffraction gratings** (lines near the wavelength of
light, whose colour depends on their pitch and on where the light comes
from). Strategies mix freely, pixel by pixel and layer by layer.

## Status

```
Area (measured, post-layout): 0.0196–0.09 mm² (PR-boundary area, min–max over 15 macros; layout/area.json)
Design stage: layout-DRC-LVS-clean
```

<!-- The two fields above are a fixed-location summary a chip-level
     integrator reads without parsing the prose below, so the keys, their
     spelling, and their order do not change.

     Area (measured, post-layout): the as-built area of a DRC-clean layout
     that is LVS-matched wherever LVS applies, as a number with units, taken
     from this repo's own committed measurement. LVS is inapplicable only to
     a floating-metal macro with no nets, the reading decided in #25 and
     recorded below for layout-DRC-LVS-clean. A layout with a net is
     measured only with an LVS match against its own schematic.
     Never a target, a plan, or an estimate.

     What the line shows: the smallest and largest PR-boundary (0/0) area
     over the committed macros, in mm², the die area each macro reserves.
     It is the readme_line of layout/area.json, the record that
     scripts/measure_area.py writes from each GDS with KLayout, binding
     every macro to the latest DRC record for its path, which must be clean,
     match its GDS's SHA-256 and match the CI toolchain pins. Change the
     line only by re-running that script: tests/test_committed_macros.py
     fails if the line, the record, the GDS files and the DRC ledger
     disagree.

     Design stage: exactly one token, from this ladder, in order —
     spec | schematic-sim | layout-DRC-LVS-clean | extracted-verified | silicon
     — describing what this repo has produced and recorded evidence for.

     The LVS half of layout-DRC-LVS-clean (decided in #25): LVS is
     inapplicable only to a floating-metal macro with no nets. Every committed
     macro here is one, so the rung is met by a clean verdict under the
     pinned PDK deck, recorded in layout/pdk-drc.jsonl and repeated by CI.
     No LVS comparison was performed. A macro with a net is not covered: it
     takes this rung only with an LVS match against its own schematic. -->

The 15 committed macros are listed below. Each GDS filename and top cell
starts with `gf180_chip_art__`.

| Artwork | Macro name after the prefix | Size in µm, in the same order |
|---|---|---|
| Owl | `owl_140`, `owl_166`, `owl_200`, `owl_300` | 140 × 140, 166 × 122, 200 × 200, 300 × 300 |
| wafer.space | `wafer_space_140`, `wafer_space_171`, `wafer_space_200` | 140 × 140, 171 × 142, 200 × 200 |
| wafer.space v2 | `wafer_space_v2_140`, `wafer_space_v2_171`, `wafer_space_v2_200` | 140 × 140, 171 × 142, 200 × 200 |
| DeepAI | `deepai_140`, `deepai_166`, `deepai_200` | 140 × 140, 166 × 142, 200 × 200 |
| Calibration swatch | `swatch` | 296.8 × 248.8 |
| Corner swatch | `corner_swatch` | 176 × 176 |

Every macro reserves its whole outline. Its PR boundary (0/0) is that area,
0.0196 mm² for a 140 × 140 µm macro up to 0.09 mm² for `owl_300`, and the
[area record](layout/area.json) holds it for each macro, bound to the clean
DRC record for the GDS's SHA-256. On `owl_166`, `deepai_166`,
`wafer_space_171`, `wafer_space_v2_171` and `corner_swatch` the PMNDMY
(152/5), which keeps the flow's dummy fill out, is a staircase that leaves
a corner open and so covers less than the boundary. That smaller figure is
the keep-out area, not the footprint: the die still reserves the whole
outline.

All 15 passed the PDK's own KLayout runset for variant D with zero
artwork-caused violations and zero unexpected findings on the empty control.
This runset covers slotting, wide-metal spacing and top-metal rules omitted
by the curated `klt drc --deck gf180mcu` check. CI checks the committed
[DRC ledger](layout/pdk-drc.jsonl) and reruns the PDK deck. On that evidence
the design stage is `layout-DRC-LVS-clean`: a clean result recorded for every
macro and repeated by CI.

The control has the same outline as the artwork. For nine whole-die fill
and coverage rules (DCF.1a, DCF.1b, M1.4 to M5.4, MT.3, PL.8), only
counts above the control's count against the artwork. All other artwork
findings count in full, and any other rule firing on the control fails the
check. The cells are floating metal with no nets, so LVS has nothing to
compare and is inapplicable: no LVS comparison was performed.

**What is not here yet, on purpose:**

- **Nothing has been seen on silicon.** Every colour in this README is the
  optics model's prediction. The passivation stack over the top metal is not
  published for this process, so bright-field colours especially are
  guesses. The swatch exists to replace them with photographs.
- **Front-end layers** (poly, active, silicide block) would add colours the
  back end cannot make. They need implant, well and density handling and
  their own DRC coverage first.
- **Gratings at any angle.** The PDK allows only 0, 45, 90 and 135 degree
  edges, so a grating can face only four ways. Staircase approximations of
  other angles are a roadmap item.

## How it works

```
image ──► inks (nearest colour, CIE Lab) ──► a recipe per pixel
                                              │  layer → solid | halftone | grating | posts
                                              ▼
                     pixel-level cleanup (rank, gutter, close notches, break corner-kisses)
                                              ▼
       whole-feature rendering (dots/holes fully inside, gratings as full-width segments)
                                              ▼
            slotting (MSLOT.1) ► deck-equivalent checks ► GDS + LEF + .v + .lib + previews
```

- **Patterns** (`patterns.py`) are anchored to the global origin, so the same
  pattern in neighbouring pixels continues seamlessly. Every vertex lands on
  the 5 nm grid, every edge is at a legal angle, and diagonal gratings get
  square ends, so no acute corner reaches the region edge.
- **The legaliser** (`legalize.py`) works on pixel masks before anything
  becomes geometry. Pixels must be at least as large as the layer's width and
  space rules (it refuses otherwise). On each layer, patterns are ranked
  (solid, then halftone sheets, gratings, dots). A lower-ranked pattern
  leaves a wide-metal-spacing gutter wherever it meets a higher-ranked one.
  Diagonal corner-kisses are broken, and one-pixel notches in solids are
  closed. Each pattern then draws only whole features inside its pixels. A
  final pass checks width, space, wide-metal space, area, grid and angle the
  way the PDK deck does. It would remove anything left over and report it,
  but for committed artwork and for the randomized stress tests that count
  is zero.
- **The optics model** (`optics.py`) gives bright field (a transfer-matrix
  thin-film stack over each reflector, averaged over thickness variation)
  and oblique / dark-field light (grating equation with per-order binary
  efficiency). Oblique views default to a 0.05 NA camera (a macro lens or
  stereo microscope); a wider aperture accepts a wider band from each
  grating and washes its colour toward white. **Colour-tuned gratings** take a colour instead of a pitch.
  The library finds the colour's dominant wavelength and solves
  `m·λ = p·sin θ·|cos(φ − ψ)|` for the spec's design view. It picks the
  lowest order the layer can draw and reports any other order that would
  also land in the visible band.
- **`auto` inks** choose, for every pixel separately, whichever catalogue
  recipe the model predicts is closest to that pixel's colour under a given
  view.

## The owl

`art/owl` is the Two AM Logic mark, built as a dual image. In bright field
it is pale metal on the grey field. Under light from 60° along +x, the flat
metal goes dark and the owl lights up in neon. The strokes are first-order
Metal1 gratings, tuned to cyan (0.566 µm), orange (0.673 µm) and red
(0.703 µm). The glow is a Metal2 dot lattice tuned to the same colours in
the second order, so it is dimmer than the stroke, with coverage that follows
the image's brightness, so it fades outward. With the light turned to +y the
strokes vanish and only the glow remains.

| bright field | oblique 60°, light along +x | oblique 60°, light along +y |
|---|---|---|
| ![](art/owl/build/gf180_chip_art__owl_200.preview-0.png) | ![](art/owl/build/gf180_chip_art__owl_200.preview-1.png) | ![](art/owl/build/gf180_chip_art__owl_200.preview-2.png) |

These are model predictions, auto-exposed for the oblique views (the gain is
in the build JSON). The owl is **not** under this repository's Apache
licence: see [`art/owl/NOTICE`](art/owl/NOTICE).

It comes in four sizes. **140 µm** fits a die corner: the PDK's corner
cell (`gf180mcu_fd_io__cor`) leaves a square of about 144 µm free at the die
corner on every drawn layer, which is why the template's own logo is
143.25 µm. The **166 × 122 µm** variant has a bevelled corner.
**200 and 300 µm** are for the core, if area remains.

## The wafer.space logo

`art/wafer_space` reworks the template's black-and-white die logo.
[`make_source.py`](art/wafer_space/make_source.py) segments the template
image into parts and paints each a key colour. It finds the rocket and its
porthole, fits a circle to the planet to separate the ring from the orbit
the drawing joins it to, and gives each wafer tile the hue of the white die
it surrounds. The spec then gives every part its own strategy:

- **The wafer is a spectrum.** Each of the nine tiles is a Metal1 grating
  tuned to its own wavelength, 445 to 610 nm, so under oblique light the
  wafer reads violet to red. The dies inside the tiles are solid Metal5,
  mirror-bright under a normal microscope.
- The rocket is orange-red, the ring blue and the orbit gold, each a tuned
  Metal1 grating. The porthole is a Metal5 mirror.
- **The planet glows:** a Metal2 dot lattice tuned to the ring's blue in the
  second order, with coverage following a radial fade.
- **The stars are 2-D post lattices,** so they light from +x and +y alike.

| bright field | oblique 60°, light along +x | oblique 60°, light along +y |
|---|---|---|
| ![](art/wafer_space/build/gf180_chip_art__wafer_space_200.preview-0.png) | ![](art/wafer_space/build/gf180_chip_art__wafer_space_200.preview-1.png) | ![](art/wafer_space/build/gf180_chip_art__wafer_space_200.preview-2.png) |

The 140 µm version is a drop-in for the template's 143.25 µm logo corner.
The wafer.space name and logo are wafer.space's marks: see
[`art/wafer_space/NOTICE`](art/wafer_space/NOTICE).

## The calibration swatch

`art/swatch` holds one tile per catalogue recipe: every metal as an
interference tone, Metal5 halftones over each tone, line gratings on Metal1
and Metal5 at four orientations across the visible band, 2-D post lattices,
and gratings over tones. The tile key is in the build JSON. Photographed on a
real die under each view, it turns the model's guesses into measured colours
per recipe.

## Use

```sh
pip install -e '.[test]'
chip-art build art/owl/owl.yaml     # -> art/owl/build/
chip-art swatch -o art/swatch/build
chip-art corner-swatch -o art/corner_swatch/build
chip-art catalogue                  # every recipe the swatch measures
pytest -q
python3 scripts/check_committed_macros.py  # committed macros == what the specs make
```

A spec is a short YAML file: see the docstring of `compose.py` and
[`art/owl/owl.yaml`](art/owl/owl.yaml). To put a macro on a die, add its
GDS, LEF, Verilog and Liberty as a LibreLane macro, as the wafer.space
template does for its logo. The macro carries PMNDMY (152/5) over its
whole area, so the flow's dummy fill stays out of it.

## Built agent-native

Every specification, decision record, testbench, and line of documentation in
this repo is produced by AI agents working from a ratified spec and an
append-only evidence trail — not human-authored work that agents merely
assisted with. Verification is the product: every claim traces to a recorded
result. Where the agents hit friction with the open-source tooling — most often
[klayout-tools](https://github.com/2AMLogic/klayout-tools) — that friction gets
filed as a public issue against the tool itself, so the fix benefits everyone
using gf180mcu, not just this repo.

## Target specification (DRAFT — engineering to ratify)

| Parameter | Target | Stretch |
|---|---|---|
| PDK DRC, every committed macro (KLayout runset, variant D) | 0 artwork violations after the nine whole-die control adjustments, with no unexpected control findings | |
| Legaliser removals, committed artwork and randomized mixtures | 0 polygons | |
| Rebuild reproducibility (GDS, LEF, .v, .lib) | byte-identical | |
| Layers used | Metal1–Metal5 drawn, 0/0 boundary, 152/5 PMNDMY; no vias, no nets | front-end layers with full DRC coverage |
| Owl macro area | 140 × 140 µm (corner) | 200 and 300 µm (core) |
| Distinct colours under one oblique view, measured on silicon | — | ≥ 6 |
| Predicted vs measured hue, swatch gratings | — | within 15 nm dominant wavelength |

This table is a summary. [`spec/target-spec.md`](spec/target-spec.md) carries
the same rows with a test condition and an evidence source for each, and
[`spec/decision-records/DR-0001-target-spec.md`](spec/decision-records/DR-0001-target-spec.md)
records the decisions behind them. Both are `Status: proposed`, drafted in
issue #20, and `tests/test_target_spec.py` fails if the two tables diverge.

The pull request that carries `spec/` takes this target spec through review.
A separate EE reviewer and a separate market reviewer, neither the author of
the PR or of the design, read centrally pinned instructions and record their
reviews against the PR's current head; the operator then ratifies, and the
`2am/ratification` status turns green. The review instructions are not stored
in this repo, and a new push to the PR starts the reviews over.

## Repo layout

```
src/gf180_chip_art/  the generator: pdk facts, patterns, legaliser, optics, builder, CLI
art/                 artwork specs and committed macros (art/owl, art/wafer_space, art/wafer_space_v2 and art/deepai are marks: see each NOTICE)
scripts/             PDK DRC runner, area measurement and offline record check used by CI
tools/               (pointer only: the generator is in src/)
tests/               legality stress tests, optics, PDK fact checks, spec table guard
layout/              PDK DRC ledger, measured area record and klt toolchain pin
spec/                target spec and decision records (proposed until ratified)
WORK_LOG.md          merged PRs and closed issues, maintained by the Guide role
WORK_PLAN.md         backlog snapshot from label state, maintained by the Guide role
```

## License

Apache License 2.0 — see [LICENSE](LICENSE) — except `art/owl/`, a Two AM
Logic mark under its own [NOTICE](art/owl/NOTICE); `art/wafer_space/` and
`art/wafer_space_v2/`, derived from the wafer.space template's Apache-2.0
logo image, whose mark belongs to wafer.space
([NOTICE](art/wafer_space/NOTICE), [NOTICE](art/wafer_space_v2/NOTICE)); and
`art/deepai/`, a DeepAI, Inc. mark under its own
[NOTICE](art/deepai/NOTICE).
