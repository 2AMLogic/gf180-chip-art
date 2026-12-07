# art

One folder per artwork: a YAML spec, its source image, and `build/`, the
committed macro (GDS, LEF, blackbox Verilog, empty Liberty), a JSON report and
predicted-appearance previews. Rebuild with `chip-art build <folder>/<name>.yaml`.

- `swatch/` — the calibration swatch, one tile per catalogue recipe
  (`chip-art swatch`). Apache-2.0.
- `owl/` — the Two AM Logic owl, 140/200/300 µm. **Not Apache-2.0:** see `owl/NOTICE`.
- `wafer_space/` — the template's wafer.space logo, reworked, 140/200 µm.
  `make_source.py` makes its key image. The mark is wafer.space's: see `wafer_space/NOTICE`.
