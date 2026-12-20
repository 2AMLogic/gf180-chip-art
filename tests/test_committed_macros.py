"""The macros committed under art/*/build/, held to what spec/target-spec.md
says scores rows T2, T4 and T5, to the README's macro table, to their current
PDK DRC records and to the GDSII record bound in pdk.py, and the post-layout
area record, layout/area.json, held to the GDS files, the DRC records and the
README's Area line. Each check reads the committed files themselves, in CI's
``pytest -q``, and each has a negative control on a synthetic macro in
tmp_path that fails for that one defect."""

import hashlib
import json
import math
import re
import struct
import subprocess
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

import klayout.db as db
import pytest
import yaml

from gf180_chip_art import pdk
from gf180_chip_art.build import write_macro

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"
PREFIX = "gf180_chip_art__"
VIEWS = ("gds", "lef", "v", "lib", "json")
T4_LAYERS = frozenset({(0, 0), (152, 5), (34, 0), (36, 0), (42, 0), (46, 0), (81, 0)})
REMOVED = {"polygons_removed_by_legaliser": 0, "area_removed_by_legaliser_um2": 0.0}
OWL_SIZES = {"owl_140": (140, 140), "owl_200": (200, 200), "owl_300": (300, 300)}
STAIRCASE = {"owl_166", "wafer_space_171", "wafer_space_v2_171", "deepai_166", "corner_swatch"}
_XY_RECORD = 0x10
COMMITTED = sorted(REPO.glob("art/*/build/*.gds"))
CELL = PREFIX + "probe"


def _short(gds: Path) -> str:
    """A committed macro as the README's table names it: its cell without the prefix."""
    return gds.stem.removeprefix(PREFIX)


def _views(gds: Path) -> dict[str, Path]:
    """A macro's five files, each named after its cell."""
    return {ext: gds.with_suffix(f".{ext}") for ext in VIEWS}


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _load(path: Path) -> dict:
    return json.loads(_text(path))


def _read(gds: Path) -> db.Layout:
    ly = db.Layout()
    ly.read(str(gds))
    return ly


def _tops(ly: db.Layout) -> list[str]:
    return [cell.name for cell in ly.top_cells()]


def _region(ly: db.Layout, layer: tuple[int, int]) -> db.Region:
    """What the top cell has on one layer, merged."""
    return db.Region(ly.top_cell().begin_shapes_rec(ly.layer(*layer)))


_LEF_KEYWORDS = {"MACRO", "OBS", "END", "PIN"}
_COMMENT = re.compile(r"//[^\n]*|/\*.*?(?:\*/|\Z)", re.S)


def _dec(text) -> Decimal | None:
    """A number as the exact decimal it is written as, or None when it is not one."""
    try:
        value = Decimal(str(text))
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _lef_statements(text: str) -> list[tuple[bool, list[str]]]:
    """A LEF's statements as lists of words, each with whether it sits in an OBS
    block, whatever the line breaks: a statement ends at ``;``, and MACRO (with
    its name), OBS, END and PIN start a new one."""
    tokens = re.findall(r";|[^\s;]+", re.sub(r"#[^\n]*", " ", text))
    out: list[tuple[bool, list[str]]] = []
    words: list[str] = []
    in_obs = False

    def flush():
        if words:
            out.append((in_obs, words[:]))
            words.clear()

    i = 0
    while i < len(tokens):
        token = tokens[i]
        word = token.upper()
        if token == ";":
            flush()
        elif word in _LEF_KEYWORDS:
            flush()
            if word == "MACRO":
                out.append((False, tokens[i:i + 2]))
                i += 1
            elif word == "PIN":
                words.append(token)
            else:
                in_obs = word == "OBS"
                out.append((False, [token]))
        else:
            words.append(token)
        i += 1
    flush()
    return out


def _lef(path: Path) -> dict:
    """The LEF's statements: the names after MACRO and CLASS, each SIZE in um as
    written, each PIN's name, per layer the obstruction rectangles in um, and
    the first word of each OBS statement this reader does not understand."""
    lef: dict = {"macro": [], "class": [], "size": [], "pin": [], "obs": {}, "unsupported": []}
    layer = None
    for in_obs, words in _lef_statements(_text(path)):
        head = words[0].upper()
        if head == "MACRO":
            lef["macro"] += words[1:]
        elif head == "PIN":
            lef["pin"].append(words[1] if len(words) > 1 else "")
        elif head == "OBS":
            layer = None
        elif in_obs:
            if head == "LAYER" and len(words) == 2:
                layer = words[1]
                lef["obs"].setdefault(layer, [])
            elif (head == "RECT" and layer is not None and len(words) == 5
                  and all(_dec(n) is not None for n in words[1:])):
                lef["obs"][layer].append(tuple(_dec(n) for n in words[1:]))
            else:
                lef["unsupported"].append(head)
        elif head == "CLASS" and len(words) == 2:
            lef["class"].append(words[1])
        elif head == "SIZE" and len(words) == 4 and words[2].upper() == "BY":
            lef["size"].append((words[1], words[3]))
    return lef


def _liberty_cells(text: str) -> list[tuple[str, str]]:
    """Each ``cell (name) { ... }`` of a Liberty file with what is inside its braces."""
    cells = []
    for match in re.finditer(r"\bcell[ \t]*\([ \t]*(\S+?)[ \t]*\)[ \t]*\{", text):
        body, depth = match.end(), 1
        while depth and body < len(text):
            depth += {"{": 1, "}": -1}.get(text[body], 0)
            body += 1
        cells.append((match[1], text[match.end():body - 1]))
    return cells


def _nm(size) -> tuple[Decimal, Decimal] | None:
    """A size in um as exact nanometres, or None when it is not two numbers."""
    try:
        values = [_dec(n) for n in size] if len(size) == 2 else []
    except TypeError:
        return None
    return None if None in values or not values else tuple(v * 1000 for v in values)


def _um(size: tuple[Decimal, Decimal] | None) -> str:
    return "none" if size is None else " x ".join(format((n / 1000).normalize(), "f") for n in size)


def _shape_problems(shape: db.Shape, trans: db.ICplxTrans) -> set[str]:
    """What is wrong with a shape for row T4, as the top cell has it once ``trans``
    has placed it: nothing when it is a polygon or a box, placed without scaling or
    a turn that is not a quarter, with every vertex, a hole's too, on the 5 nm grid."""
    if shape.is_text():
        return {"a text object"}
    if not (shape.is_polygon() or shape.is_simple_polygon() or shape.is_box()):
        return {"a path or other object that is not a drawn polygon"}
    if trans.is_mag() or not trans.is_ortho():
        return {"a scaled or non-orthogonal placement"}
    poly = shape.polygon.transformed(trans.s_trans())
    points = list(poly.each_point_hull())
    for i in range(poly.holes()):
        points += list(poly.each_point_hole(i))
    off_grid = any(p.x % pdk.GRID_DBU or p.y % pdk.GRID_DBU for p in points)
    return {"a vertex off the 5 nm grid"} if off_grid else set()


def _drawn(ly: db.Layout) -> dict[tuple[int, int], set[str]]:
    """The (layer, datatype) pairs the top cell has shapes on, through every
    instance and array, each with what is wrong with those shapes for row T4
    (``_shape_problems``)."""
    drawn: dict[tuple[int, int], set[str]] = {}
    for li in ly.layer_indexes():
        info = ly.get_info(li)
        it = ly.top_cell().begin_shapes_rec(li)
        while not it.at_end():
            drawn.setdefault((info.layer, info.datatype), set()).update(_shape_problems(it.shape(), it.trans()))
            it.next()
    return drawn


def _removal_problems(cell: str, report: dict, drawn: dict[tuple[int, int], set[str]]) -> list[str]:
    """Row T2 on a build report: every metal the GDS draws has an entry, and
    the legaliser removed nothing on any entry."""
    reported = {pdk.layer(entry["layer"]).gds for entry in report["layers"]}
    problems = [f"{cell}: draws {lay.name}, which its build JSON does not report"
                for lay in pdk.METALS.values() if lay.gds in drawn and lay.gds not in reported]
    return problems + [f"{cell}: {entry['layer']} reports {field} = {entry.get(field)!r}"
                       for entry in report["layers"] for field, zero in REMOVED.items()
                       if entry.get(field) != zero]


def _gds_problems(cell: str, ly: db.Layout, staircase: bool) -> list[str]:
    """Row T4 on a GDS: drawn only on the allowed layers, by polygons on the
    5 nm grid, framed by one PR boundary box, and PMNDMY either over the whole
    boundary or, for a keep-out staircase, over part of it."""
    tops = _tops(ly)
    if tops != [cell]:
        return [f"{cell}: top cells are {tops}"]
    problems = []
    if ly.dbu != pdk.DBU_UM:
        problems.append(f"{cell}: database unit is {ly.dbu}, not {pdk.DBU_UM}")
    drawn = _drawn(ly)
    for (layer, datatype), wrongs in sorted(drawn.items()):
        where = f"{layer}/{datatype}"
        if (layer, datatype) not in T4_LAYERS:
            problems.append(f"{cell}: draws on {where}, which row T4 does not allow")
        problems += [f"{cell}: carries {wrong} on {where}" for wrong in sorted(wrongs)]
    boundary, pmndmy = _region(ly, pdk.PR_BOUNDARY), _region(ly, pdk.PMNDMY)
    for layer in (pdk.PR_BOUNDARY, pdk.PMNDMY):
        if layer not in drawn:
            problems.append(f"{cell}: carries nothing on {layer[0]}/{layer[1]}")
    if boundary.count() != 1 or not next(boundary.each()).is_box():
        problems.append(f"{cell}: PR boundary is not one box")
    if not (pmndmy - boundary).is_empty():
        problems.append(f"{cell}: PMNDMY leaves the PR boundary")
    if staircase and (boundary - pmndmy).is_empty():
        problems.append(f"{cell}: PMNDMY covers the whole boundary; a keep-out staircase leaves "
                         "part of it open")
    if not staircase and not (boundary - pmndmy).is_empty():
        problems.append(f"{cell}: PMNDMY does not cover the whole boundary")
    return problems


def _records(gds: Path) -> list[tuple[int, int]]:
    """Every record of a GDS as the stream holds it, in order: (record type,
    length in bytes with the four header bytes included)."""
    data = gds.read_bytes()
    out, pos = [], 0
    while pos < len(data):
        length, kind = struct.unpack_from(">HB", data, pos)
        assert length >= 4, f"{gds.name}: the record at byte {pos} is shorter than a header"
        out.append((kind, length))
        pos += length
    assert pos == len(data), f"{gds.name}: a record runs past the end of the file"
    return out


def _record_problems(cell: str, gds: Path) -> list[str]:
    """No record of a GDS is longer than the ``pdk.GDS2_MAX_RECORD_BYTES`` a
    signed 16-bit record length can hold. KLayout reads a longer one by taking
    the length as unsigned, so nothing that reads a macro with it would
    object; a reader that keeps it signed rejects the macro instead."""
    problems = []
    for kind, length in _records(gds):
        if length > pdk.GDS2_MAX_RECORD_BYTES:
            points = f" ({(length - 4) // 8} points)" if kind == _XY_RECORD else ""
            problems.append(f"{cell}: record type 0x{kind:02x} is {length} bytes{points}, over the "
                            f"{pdk.GDS2_MAX_RECORD_BYTES} a signed 16-bit record length can hold")
    return problems


def _lef_problems(cell: str, lef: dict, ly: db.Layout) -> list[str]:
    """Row T4 on the LEF: a BLOCK with no pin that obstructs every metal exactly
    where the GDS has PMNDMY."""
    problems = []
    if lef["macro"] != [cell]:
        problems.append(f"{cell}: LEF declares macros {lef['macro']}, not {cell}")
    if lef["class"] != ["BLOCK"]:
        problems.append(f"{cell}: LEF class is {lef['class']}, not BLOCK")
    if lef["pin"]:
        problems.append(f"{cell}: LEF declares pins {lef['pin']}")
    problems += [f"{cell}: LEF OBS holds a {word} statement, which this check does not read"
                 for word in sorted(set(lef["unsupported"]))]
    pmndmy = _region(ly, pdk.PMNDMY)
    dbu_nm = Decimal(str(ly.dbu)) * 1000
    for layer, rects in lef["obs"].items():
        if layer not in pdk.METALS:
            problems.append(f"{cell}: LEF obstructs {layer}, not one of the five metals")
        units = [[n * 1000 / dbu_nm for n in rect] for rect in rects]
        if any(u != u.to_integral_value() for rect in units for u in rect):
            problems.append(f"{cell}: LEF obstruction on {layer} has a coordinate off the database grid")
            continue
        obstruction = db.Region([db.Box(*(int(u) for u in rect)) for rect in units])
        if not (obstruction ^ pmndmy).is_empty():
            problems.append(f"{cell}: LEF obstruction on {layer} differs from PMNDMY")
    for metal in pdk.METALS:
        if not lef["obs"].get(metal):
            problems.append(f"{cell}: LEF has no obstruction on {metal}")
    return problems


def _verilog_problems(cell: str, text: str) -> list[str]:
    """Row T4 on the Verilog, comments left out: one module, named for the cell,
    with no port."""
    text = _COMMENT.sub(" ", text)
    modules = re.findall(r"^[ \t]*module[ \t]+(\w+)[ \t]*(\([^)]*\))?[ \t]*;", text, re.M)
    problems = []
    if [m[0] for m in modules] != [cell]:
        problems.append(f"{cell}: Verilog declares modules {[m[0] for m in modules]}, not {cell}")
    if any(m[1] for m in modules) or re.search(r"^[ \t]*(?:input|output|inout)\b", text, re.M):
        problems.append(f"{cell}: Verilog module has a port")
    return problems


def _liberty_problems(cell: str, text: str) -> list[str]:
    """Row T4 on the Liberty, comments left out: one cell, named for the cell,
    with nothing in it and no pin."""
    text = _COMMENT.sub(" ", text)
    cells = _liberty_cells(text)
    problems = []
    if [name for name, _ in cells] != [cell]:
        problems.append(f"{cell}: Liberty declares cells {[name for name, _ in cells]}, not {cell}")
    elif any(body.strip() for _, body in cells):
        problems.append(f"{cell}: Liberty cell {cell} is not empty")
    if re.search(r"\bpin[ \t]*\(", text):
        problems.append(f"{cell}: Liberty declares a pin")
    return problems


def _t4_problems(cell: str, views: dict[str, Path], staircase: bool) -> list[str]:
    """Row T4 on the four views of a macro."""
    ly = _read(views["gds"])
    problems = _gds_problems(cell, ly, staircase)
    if _tops(ly) == [cell]:
        problems += _lef_problems(cell, _lef(views["lef"]), ly)
    return problems + _verilog_problems(cell, _text(views["v"])) + _liberty_problems(cell, _text(views["lib"]))


def _sizes(views: dict[str, Path]) -> dict[str, tuple[int, int] | None]:
    """The macro's size in exact nm as the build JSON, the GDS PR boundary and the
    LEF SIZE line each state it."""
    ly = _read(views["gds"])
    boundary = _region(ly, pdk.PR_BOUNDARY).bbox()
    dbu_nm = Decimal(str(ly.dbu)) * 1000
    sizes = _lef(views["lef"])["size"]
    return {
        "build JSON": _nm(_load(views["json"]).get("size_um")),
        "GDS PR boundary": None if boundary.empty()
        else (boundary.width() * dbu_nm, boundary.height() * dbu_nm),
        "LEF SIZE": _nm(sizes[0]) if len(sizes) == 1 else None,
    }


def _size_problems(cell: str, views: dict[str, Path],
                   readme: tuple[float, float] | None = None) -> list[str]:
    """Row T5 and the README: every view and the README's row say one size."""
    sizes = _sizes(views)
    if readme is not None:
        sizes["README"] = _nm(readme)
    if len(set(sizes.values())) > 1:
        stated = ", ".join(f"{source} {_um(size)}" for source, size in sizes.items())
        return [f"{cell}: sizes disagree: {stated} um"]
    return []


def _inventory_problems(root: Path, table: dict[str, tuple[float, float]]) -> list[str]:
    """Every macro has all five views committed, and the README's table lists
    the committed macros and no other. A macro name is committed in one folder only."""
    bundles: dict[tuple[Path, str], set[str]] = {}
    for path in root.glob("art/*/build/*.*"):
        if path.suffix[1:] in VIEWS:
            bundles.setdefault((path.parent, path.stem), set()).add(path.suffix[1:])
    problems = [f"{stem}: no {', '.join('.' + ext for ext in VIEWS if ext not in present)}"
                for (_, stem), present in sorted(bundles.items()) if present != set(VIEWS)]
    where: dict[str, list[str]] = {}
    for folder, stem in sorted(bundles):
        where.setdefault(stem.removeprefix(PREFIX), []).append(folder.relative_to(root).as_posix())
    problems += [f"{name} is committed more than once: {', '.join(folders)}"
                 for name, folders in where.items() if len(folders) > 1]
    problems += [f"README lists {name}, which is not committed" for name in sorted(set(table) - set(where))]
    return problems + [f"{name} is committed but not in the README table"
                       for name in sorted(set(where) - set(table))]


def _drc_problems(root: Path, records) -> list[str]:
    """The ledger's last record for each committed GDS, at its current bytes
    and the CI pins, is clean and names the macro's cell."""
    pins = yaml.safe_load((root / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["env"]
    latest = records.load_ledger(root / records.LEDGER)
    if latest is None:
        return [f"{records.LEDGER}: a line is not a record"]
    problems = []
    for gds in sorted(root.glob("art/*/build/*.gds")):
        path = gds.relative_to(root).as_posix()
        digest = hashlib.sha256(gds.read_bytes()).hexdigest()
        row = latest.get((path, digest, pins["PDK_COMMIT"], pins["KLAYOUT_VERSION"]))
        if row is None:
            problems.append(f"{path}: no DRC record for its bytes and the CI pins")
        elif not records.clean_record(row):
            problems.append(f"{path}: latest DRC record is incomplete or not clean")
        elif row["top_cell"] != gds.stem:
            problems.append(f"{path}: DRC record is for top cell {row['top_cell']}, not {gds.stem}")
    return problems


def _readme_table(gfm, path: Path = REPO / "README.md") -> dict[str, tuple[float, float]]:
    """The README's macro table: each macro's name after the prefix and its size in um."""
    header, rows = gfm(path, "Macro name after the prefix", "Size in µm, in the same order")
    table = {}
    for row in rows:
        names = [n.strip() for n in row[header.index("Macro name after the prefix")].split(",")]
        sizes = [tuple(float(n) for n in size.split("×"))
                 for size in row[header.index("Size in µm, in the same order")].split(",")]
        assert len(names) == len(sizes), f"README macro table: {len(names)} names but {len(sizes)} sizes"
        for name, size in zip(names, sizes):
            assert name not in table, f"README macro table lists {name} more than once"
            table[name] = size
    return table


@pytest.fixture(scope="module")
def gfm():
    """``_table`` of test_target_spec.py: the reader of a rendered GFM table."""
    sys.path.insert(0, str(REPO / "tests"))
    import test_target_spec
    return test_target_spec._table


@pytest.fixture(scope="module")
def records():
    """``scripts/check_drc_records.py``, the offline checker of the DRC ledger."""
    sys.path.insert(0, str(SCRIPTS))
    import check_drc_records
    return check_drc_records


@pytest.fixture(scope="module")
def table(gfm) -> dict[str, tuple[float, float]]:
    """The README's macro table."""
    return _readme_table(gfm)


@pytest.mark.parametrize("gds", COMMITTED, ids=_short)
def test_committed_report_removed_nothing(gds):
    assert _removal_problems(gds.stem, _load(gds.with_suffix(".json")), _drawn(_read(gds))) == []


@pytest.mark.parametrize("gds", COMMITTED, ids=_short)
def test_committed_macro_is_floating_metal_no_net_can_reach(gds):
    assert _t4_problems(gds.stem, _views(gds), _short(gds) in STAIRCASE) == []


@pytest.mark.parametrize("gds", COMMITTED, ids=_short)
def test_committed_views_and_readme_agree_on_the_size(gds, table):
    assert _size_problems(gds.stem, _views(gds), table.get(_short(gds))) == []


@pytest.mark.parametrize("name, size", OWL_SIZES.items(), ids=list(OWL_SIZES))
def test_the_owl_sizes_row_t5_scores(name, size):
    views = _views(REPO / "art/owl/build" / f"{PREFIX}{name}.gds")
    assert set(_sizes(views).values()) == {(size[0] * 1000, size[1] * 1000)}


def test_committed_macros_are_the_readme_table(table):
    assert _inventory_problems(REPO, table) == []


def test_the_staircase_macros_are_committed():
    assert STAIRCASE <= {_short(gds) for gds in COMMITTED}


def test_every_committed_gds_has_a_clean_current_drc_record(records):
    assert _drc_problems(REPO, records) == []


@pytest.mark.parametrize("gds", COMMITTED, ids=_short)
def test_every_record_of_a_committed_gds_fits_a_signed_record_length(gds):
    assert _record_problems(gds.stem, gds) == []


def test_t4_layer_ids_are_what_pdk_holds():
    assert T4_LAYERS == {pdk.PR_BOUNDARY, pdk.PMNDMY, *(m.gds for m in pdk.METALS.values())}


def test_rows_t2_t4_and_t5_cite_this_suite(gfm):
    header, rows = gfm(REPO / "spec" / "target-spec.md", "ID", "Evidence")
    evidence = {row[header.index("ID")]: row[header.index("Evidence")] for row in rows}
    for row_id in ("T2", "T4", "T5"):
        assert f"tests/{Path(__file__).name}" in evidence[row_id], row_id


def _synthetic(out: Path, **write) -> dict[str, Path]:
    """A macro as ``write_macro`` and ``build`` write it: a Metal1 square in a
    4 x 3 um cell, a build JSON beside it, unless ``write`` says otherwise."""
    info = write_macro(CELL, {"Metal1": db.Region([db.Box(0, 0, 1000, 1000)])}, (2, 2), 0.5, 1.0, out, **write)
    (out / f"{CELL}.json").write_text(
        json.dumps({**info, "layers": [{**REMOVED, "layer": "Metal1"}]}), encoding="utf-8")
    return _views(out / f"{CELL}.gds")


def _redraw(path: Path, draw) -> None:
    """Write a GDS again after ``draw(layout, top_cell)`` has changed the layout."""
    ly = _read(path)
    draw(ly, ly.top_cell())
    ly.write(str(path))


@pytest.fixture
def probe(tmp_path) -> dict[str, Path]:
    return _synthetic(tmp_path / "art" / "probe" / "build", size_um=(4.0, 3.0))


@pytest.fixture
def steps(tmp_path_factory) -> dict[str, Path]:
    """A macro whose PMNDMY and obstructions are a two-step keep-out staircase."""
    out = tmp_path_factory.mktemp("steps") / "art" / "probe" / "build"
    return _synthetic(out, size_um=(4.0, 3.0), keepout_boxes_um=[(0.0, 0.0, 2.0, 3.0), (2.0, 1.0, 4.0, 3.0)])


def test_the_synthetic_macro_passes_every_check(probe, tmp_path):
    assert _removal_problems(CELL, _load(probe["json"]), _drawn(_read(probe["gds"]))) == []
    assert _record_problems(CELL, probe["gds"]) == []
    assert _size_problems(CELL, probe, (4.0, 3.0)) == []
    assert _t4_problems(CELL, probe, staircase=False) == []
    assert _inventory_problems(tmp_path, {"probe": (4.0, 3.0)}) == []


@pytest.mark.parametrize("field, value", [
    ("polygons_removed_by_legaliser", 1), ("area_removed_by_legaliser_um2", 0.5)])
def test_a_report_of_a_removal_fails(probe, field, value):
    report = _load(probe["json"])
    report["layers"][0][field] = value
    probe["json"].write_text(json.dumps(report), encoding="utf-8")
    assert _removal_problems(CELL, _load(probe["json"]), _drawn(_read(probe["gds"]))) == [
        f"{CELL}: Metal1 reports {field} = {value!r}"]


def test_a_report_that_leaves_a_drawn_metal_out_fails(probe):
    probe["json"].write_text(json.dumps({**_load(probe["json"]), "layers": []}), encoding="utf-8")
    assert _removal_problems(CELL, _load(probe["json"]), _drawn(_read(probe["gds"]))) == [
        f"{CELL}: draws Metal1, which its build JSON does not report"]


def _via(ly, top):
    top.shapes(ly.layer(68, 0)).insert(db.Box(0, 0, 100, 100))


def _text_object(ly, top):
    top.shapes(ly.layer(34, 0)).insert(db.Text("label", db.Trans(100, 100)))


def _path(ly, top):
    top.shapes(ly.layer(34, 0)).insert(db.Path([db.Point(0, 0), db.Point(1000, 0)], 100))


def _offgrid(ly, top):
    top.shapes(ly.layer(34, 0)).insert(db.Box(1, 1, 1001, 1001))


def _outside(ly, top):
    top.shapes(ly.layer(*pdk.PMNDMY)).insert(db.Box(0, 0, 5000, 100))


def _placed(*instances):
    """A draw that puts a 100 x 100 DBU Metal1 box in a child cell and places the child
    with each of ``instances``, which take the child's cell index."""
    def draw(ly, top):
        child = ly.create_cell("child")
        child.shapes(ly.layer(34, 0)).insert(db.Box(0, 0, 100, 100))
        for instance in instances:
            top.insert(instance(child.cell_index()))
    return draw


def _at(x, y):
    return lambda index: db.CellInstArray(index, db.Trans(x, y))


def _array(pitch):
    return lambda index: db.CellInstArray(index, db.Trans(0, 0), db.Vector(pitch, 0), db.Vector(0, 0), 2, 1)


def _scaled(index):
    return db.CellInstArray(index, db.ICplxTrans(2.5, 0, False, 0, 0))


def _turned(index):
    return db.CellInstArray(index, db.ICplxTrans(1.0, 45, False, 0, 0))


def _second_boundary_box(ly, top):
    top.shapes(ly.layer(*pdk.PR_BOUNDARY)).insert(db.Box(-100, 0, 0, 100))


@pytest.mark.parametrize("draw, problem", [
    (_via, "draws on 68/0, which row T4 does not allow"),
    (_text_object, "carries a text object on 34/0"),
    (_path, "carries a path or other object that is not a drawn polygon on 34/0"),
    (_offgrid, "carries a vertex off the 5 nm grid on 34/0"),
    (_outside, "PMNDMY leaves the PR boundary"),
])
def test_a_gds_that_breaks_t4_fails(probe, draw, problem):
    _redraw(probe["gds"], draw)
    assert _gds_problems(CELL, _read(probe["gds"]), staircase=False) == [f"{CELL}: {problem}"]


@pytest.mark.parametrize("draw, problems", [
    (_placed(_at(1, 0)), ["carries a vertex off the 5 nm grid on 34/0"]),
    (_placed(_at(1000, 0), _at(0, 1000)), []),
    (_placed(_array(1003)), ["carries a vertex off the 5 nm grid on 34/0"]),
    (_placed(_array(1000)), []),
    (_placed(_scaled), ["carries a scaled or non-orthogonal placement on 34/0"]),
    (_placed(_turned), ["carries a scaled or non-orthogonal placement on 34/0"]),
])
def test_a_placed_child_is_held_to_the_grid_where_it_lands(probe, draw, problems):
    _redraw(probe["gds"], draw)
    assert _gds_problems(CELL, _read(probe["gds"]), staircase=False) == [f"{CELL}: {p}" for p in problems]


def test_a_child_placed_off_the_grid_in_a_child_fails(probe):
    def draw(ly, top):
        _placed(_at(1, 0))(ly, ly.create_cell("middle"))
        top.insert(db.CellInstArray(ly.cell_by_name("middle"), db.Trans(5, 0)))
    _redraw(probe["gds"], draw)
    assert _gds_problems(CELL, _read(probe["gds"]), staircase=False) == [
        f"{CELL}: carries a vertex off the 5 nm grid on 34/0"]


def test_a_pr_boundary_that_is_not_one_box_fails(probe):
    _redraw(probe["gds"], _second_boundary_box)
    assert _gds_problems(CELL, _read(probe["gds"]), staircase=False) == [
        f"{CELL}: PR boundary is not one box", f"{CELL}: PMNDMY does not cover the whole boundary"]


def test_a_gds_without_pmndmy_fails(probe):
    _redraw(probe["gds"], lambda ly, top: top.shapes(ly.layer(*pdk.PMNDMY)).clear())
    assert _gds_problems(CELL, _read(probe["gds"]), staircase=False) == [
        f"{CELL}: carries nothing on 152/5", f"{CELL}: PMNDMY does not cover the whole boundary"]


def test_a_gds_at_another_database_unit_fails(probe):
    _redraw(probe["gds"], lambda ly, top: setattr(ly, "dbu", 0.0005))
    assert _gds_problems(CELL, _read(probe["gds"]), staircase=False) == [
        f"{CELL}: database unit is 0.0005, not 0.001"]


def test_a_gds_whose_top_cell_is_not_the_macro_fails(probe):
    assert _gds_problems(CELL + "s", _read(probe["gds"]), staircase=False) == [
        f"{CELL}s: top cells are ['{CELL}']"]


def test_a_staircase_must_leave_part_of_the_boundary_open(steps, probe):
    assert _t4_problems(CELL, steps, staircase=True) == []
    assert _gds_problems(CELL, _read(steps["gds"]), staircase=False) == [
        f"{CELL}: PMNDMY does not cover the whole boundary"]
    assert _gds_problems(CELL, _read(probe["gds"]), staircase=True) == [
        f"{CELL}: PMNDMY covers the whole boundary; a keep-out staircase leaves part of it open"]


_OBS_UNIT = "      LAYER {} ;\n        RECT 0.000 0.000 4.000 3.000 ;\n"


@pytest.mark.parametrize("old, new, problem", [
    (f"MACRO {CELL}", "MACRO other", f"LEF declares macros ['other'], not {CELL}"),
    ("CLASS BLOCK", "CLASS CORE", "LEF class is ['CORE'], not BLOCK"),
    ("  OBS\n", "  PIN a\n    DIRECTION INPUT ;\n    PORT\n      LAYER Metal1 ;\n"
     "      RECT 0.000 0.000 1.000 1.000 ;\n    END\n  END a\n  OBS\n", "LEF declares pins ['a']"),
    (_OBS_UNIT.format("Metal3"), "", "LEF has no obstruction on Metal3"),
    (_OBS_UNIT.format("Metal2"), _OBS_UNIT.format("Metal2").replace("4.000 3.000", "4.000 2.000"),
     "LEF obstruction on Metal2 differs from PMNDMY"),
    ("  END\nEND", "      LAYER Poly ;\n        RECT 0.000 0.000 4.000 3.000 ;\n  END\nEND",
     "LEF obstructs Poly, not one of the five metals"),
])
def test_a_lef_a_net_could_reach_fails(probe, old, new, problem):
    probe["lef"].write_text(_text(probe["lef"]).replace(old, new), encoding="utf-8")
    assert _lef_problems(CELL, _lef(probe["lef"]), _read(probe["gds"])) == [f"{CELL}: {problem}"]


@pytest.mark.parametrize("old, new, problem", [
    ("probe;", "probe (a);", "Verilog module has a port"),
    ("probe;", "other;", "Verilog declares modules ['gf180_chip_art__other'], not " + CELL),
    ("probe;\n", "probe;\ninput a;\n", "Verilog module has a port"),
])
def test_a_verilog_port_fails(probe, old, new, problem):
    path = probe["v"]
    path.write_text(_text(path).replace(old, new), encoding="utf-8")
    assert _verilog_problems(CELL, _text(path)) == [f"{CELL}: {problem}"]


@pytest.mark.parametrize("inside, problems", [
    ("    pin (a) {\n      direction : input ;\n    }\n",
     [f"{CELL}: Liberty cell {CELL} is not empty", f"{CELL}: Liberty declares a pin"]),
    ("    area : 0 ;\n", [f"{CELL}: Liberty cell {CELL} is not empty"]),
])
def test_a_liberty_cell_with_something_in_it_fails(probe, inside, problems):
    probe["lib"].write_text(_text(probe["lib"]).replace("  }", inside + "  }"), encoding="utf-8")
    assert _liberty_problems(CELL, _text(probe["lib"])) == problems


@pytest.mark.parametrize("wrap", [
    lambda t: f"/*\n{t}*/\n",
    lambda t: "".join(f"// {line}\n" for line in t.splitlines()),
    lambda t: f"/*\n{t}",
])
def test_a_commented_out_module_fails(probe, wrap):
    probe["v"].write_text(wrap(_text(probe["v"])), encoding="utf-8")
    assert _verilog_problems(CELL, _text(probe["v"])) == [f"{CELL}: Verilog declares modules [], not {CELL}"]


def test_a_commented_out_port_is_no_port(probe):
    text = _text(probe["v"]).replace(f"{CELL};", f"{CELL}; /* input a; */ // output b;")
    assert _verilog_problems(CELL, text) == []


@pytest.mark.parametrize("wrap", [
    lambda t: t.replace("  cell", "  /* cell").replace("  }\n}", "  } */\n}"),
    lambda t: t.replace("  cell", "  // cell"),
])
def test_a_commented_out_liberty_cell_fails(probe, wrap):
    probe["lib"].write_text(wrap(_text(probe["lib"])), encoding="utf-8")
    assert _liberty_problems(CELL, _text(probe["lib"])) == [f"{CELL}: Liberty declares cells [], not {CELL}"]


def test_a_commented_out_liberty_pin_is_no_pin(probe):
    text = _text(probe["lib"]).replace("  }", "    /* pin (a) { } */\n  }")
    assert _liberty_problems(CELL, text) == []


def test_a_liberty_cell_of_another_name_fails(probe):
    path = probe["lib"]
    path.write_text(_text(path).replace(f"cell ({CELL})", "cell (other)"), encoding="utf-8")
    assert _liberty_problems(CELL, _text(path)) == [f"{CELL}: Liberty declares cells ['other'], not {CELL}"]


def _json_size(views):
    report = _load(views["json"])
    report["size_um"] = [5.0, 3.0]
    views["json"].write_text(json.dumps(report), encoding="utf-8")


@pytest.mark.parametrize("old, new, problem", [
    ("SIZE 4.000 BY 3.000 ;", "SIZE 4.000 BY 3.000 ; PIN signal", "LEF declares pins ['signal']"),
    ("LAYER Metal2 ;\n", "LAYER Metal2 ;\n        POLYGON 0 0 4 0 4 3 0 3 ;\n",
     "LEF OBS holds a POLYGON statement, which this check does not read"),
    ("LAYER Metal2 ;\n", "LAYER Metal2 ;\n        VIA 1 1 via12 ;\n",
     "LEF OBS holds a VIA statement, which this check does not read"),
    ("LAYER Metal2 ;\n        RECT 0.000 0.000 4.000 3.000", "LAYER Metal2 ;\n        RECT 0.000 0.000 3.9996 3.000",
     "LEF obstruction on Metal2 has a coordinate off the database grid"),
])
def test_a_lef_read_across_line_breaks_fails(probe, old, new, problem):
    probe["lef"].write_text(_text(probe["lef"]).replace(old, new, 1), encoding="utf-8")
    assert _lef_problems(CELL, _lef(probe["lef"]), _read(probe["gds"])) == [f"{CELL}: {problem}"]


def test_a_rect_this_check_cannot_read_fails(probe):
    probe["lef"].write_text(_text(probe["lef"]).replace(
        "LAYER Metal2 ;\n        RECT 0.000 0.000 4.000 3.000", "LAYER Metal2 ;\n        RECT 0.000 0.000 4.000"),
        encoding="utf-8")
    assert _lef_problems(CELL, _lef(probe["lef"]), _read(probe["gds"])) == [
        f"{CELL}: LEF OBS holds a RECT statement, which this check does not read",
        f"{CELL}: LEF obstruction on Metal2 differs from PMNDMY", f"{CELL}: LEF has no obstruction on Metal2"]


def test_a_staircase_lef_with_an_extra_obstruction_fails(steps):
    steps["lef"].write_text(_text(steps["lef"]).replace("LAYER Metal2 ;", "LAYER Metal2 ; RECT 2 0 4 1 ;"),
                            encoding="utf-8")
    assert _t4_problems(CELL, steps, staircase=True) == [
        f"{CELL}: LEF obstruction on Metal2 differs from PMNDMY"]


def test_a_commented_or_wrapped_lef_still_reads_the_same(probe):
    text = _text(probe["lef"]).replace("  SIZE 4.000 BY 3.000 ;", "  # PIN a\n  SIZE 4.000\n    BY 3.000 ;")
    text = text.replace("RECT 0.000 0.000 4.000 3.000 ;\n      LAYER Metal3", "RECT 0.000\n 0.000 4.000 3.000 ;\n      LAYER Metal3")
    probe["lef"].write_text(text, encoding="utf-8")
    assert _t4_problems(CELL, probe, staircase=False) == []
    assert _size_problems(CELL, probe, (4.0, 3.0)) == []


def _lef_size(views):
    views["lef"].write_text(_text(views["lef"]).replace("BY 3.000", "BY 4.000"), encoding="utf-8")


def _gds_size(views):
    _redraw(views["gds"], lambda ly, top: top.shapes(ly.layer(0, 0)).insert(db.Box(-100, 0, 0, 100)))


def _json_size_off_grid(views):
    report = _load(views["json"])
    report["size_um"] = [4.0004, 3.0]
    views["json"].write_text(json.dumps(report), encoding="utf-8")


def _lef_size_off_grid(views):
    views["lef"].write_text(_text(views["lef"]).replace("SIZE 4.000", "SIZE 4.0004"), encoding="utf-8")


@pytest.mark.parametrize("mutate, stated", [
    (_json_size_off_grid, "build JSON 4.0004 x 3, GDS PR boundary 4 x 3, LEF SIZE 4 x 3"),
    (_lef_size_off_grid, "build JSON 4 x 3, GDS PR boundary 4 x 3, LEF SIZE 4.0004 x 3"),
    (_json_size, "build JSON 5 x 3, GDS PR boundary 4 x 3, LEF SIZE 4 x 3"),
    (_lef_size, "build JSON 4 x 3, GDS PR boundary 4 x 3, LEF SIZE 4 x 4"),
    (_gds_size, "build JSON 4 x 3, GDS PR boundary 4.1 x 3, LEF SIZE 4 x 3"),
])
def test_views_that_disagree_on_the_size_fail(probe, mutate, stated):
    mutate(probe)
    assert _size_problems(CELL, probe) == [f"{CELL}: sizes disagree: {stated} um"]


@pytest.mark.parametrize("readme, stated", [((4.0, 4.0), "4 x 4"), ((4.0004, 3.0), "4.0004 x 3")])
def test_a_readme_size_that_disagrees_fails(probe, readme, stated):
    assert _size_problems(CELL, probe, readme) == [
        f"{CELL}: sizes disagree: build JSON 4 x 3, GDS PR boundary 4 x 3, LEF SIZE 4 x 3, README {stated} um"]


def test_a_macro_missing_a_view_fails(probe, tmp_path):
    probe["lef"].unlink()
    assert _inventory_problems(tmp_path, {"probe": (4.0, 3.0)}) == [f"{CELL}: no .lef"]


def test_an_orphan_view_fails(probe, tmp_path):
    probe["v"].with_name(f"{PREFIX}ghost.v").write_text("", encoding="utf-8")
    assert _inventory_problems(tmp_path, {"probe": (4.0, 3.0)}) == [
        f"{PREFIX}ghost: no .gds, .lef, .lib, .json", "ghost is committed but not in the README table"]


def test_a_report_in_another_folder_for_the_same_name_fails(probe, tmp_path):
    other = tmp_path / "art" / "second" / "build"
    other.mkdir(parents=True)
    (other / f"{CELL}.json").write_text(json.dumps({"layers": [{**REMOVED, "layer": "Metal1"}]}), encoding="utf-8")
    assert _inventory_problems(tmp_path, {"probe": (4.0, 3.0)}) == [
        f"{CELL}: no .gds, .lef, .v, .lib", "probe is committed more than once: art/probe/build, art/second/build"]


def test_a_whole_second_bundle_for_the_same_name_fails(probe, tmp_path):
    other = tmp_path / "art" / "second" / "build"
    other.mkdir(parents=True)
    for path in probe.values():
        (other / path.name).write_bytes(path.read_bytes())
    assert _inventory_problems(tmp_path, {"probe": (4.0, 3.0)}) == [
        "probe is committed more than once: art/probe/build, art/second/build"]


@pytest.mark.parametrize("rows", [
    "| A | `probe` | 9 × 9 |\n| B | `probe` | 4 × 3 |\n",
    "| A | `probe`, `probe` | 4 × 3, 4 × 3 |\n",
])
def test_a_readme_naming_a_macro_twice_fails(gfm, tmp_path, rows):
    readme = tmp_path / "README.md"
    readme.write_text("| Artwork | Macro name after the prefix | Size in µm, in the same order |\n|---|---|---|\n"
                      + rows, encoding="utf-8")
    with pytest.raises(AssertionError, match="probe more than once"):
        _readme_table(gfm, readme)


@pytest.mark.parametrize("readme, problem", [
    ({"probe": (4.0, 3.0), "ghost": (1.0, 1.0)}, "README lists ghost, which is not committed"),
    ({}, "probe is committed but not in the README table"),
])
def test_a_readme_row_and_the_committed_macros_must_match(probe, tmp_path, readme, problem):
    assert _inventory_problems(tmp_path, readme) == [problem]


def test_a_readme_row_naming_more_macros_than_sizes_fails(gfm, tmp_path):
    readme = tmp_path / "README.md"
    readme.write_text(
        "| Artwork | Macro name after the prefix | Size in µm, in the same order |\n"
        "|---|---|---|\n| Owl | `owl_140`, `owl_200` | 140 × 140 |\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="2 names but 1 sizes"):
        _readme_table(gfm, readme)


def _pins(root: Path) -> dict[str, str]:
    pins = {"PDK_COMMIT": "a" * 40, "KLAYOUT_VERSION": "0.30.14"}
    workflow = root / ".github/workflows/ci.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text(json.dumps({"env": pins}), encoding="utf-8")
    return pins


def _record(root: Path, records, gds: Path, pins: dict[str, str], **changes) -> None:
    """Append to ``root``'s ledger the clean record a deck run writes for
    ``gds`` at ``pins``, edited by ``changes``."""
    row = {
        "gds": gds.relative_to(root).as_posix(), "sha256": hashlib.sha256(gds.read_bytes()).hexdigest(),
        "pdk_commit": pins["PDK_COMMIT"], "klayout_version": pins["KLAYOUT_VERSION"],
        "top_cell": gds.stem, "deck": records.DECK.as_posix(), "variant": records.VARIANT,
        "die_rules": sorted(records.DIE_RULES),
        "artwork_counts": dict.fromkeys(records.DIE_RULES, 0),
        "control_counts": dict.fromkeys(records.DIE_RULES, 0),
        "artwork_violations": 0, "unexpected_control_rules": [], "verdict": "clean", **changes,
    }
    ledger = root / records.LEDGER
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8") as fp:
        fp.write(json.dumps(row) + "\n")


def test_the_last_record_for_the_current_bytes_and_pins_is_what_counts(probe, records, tmp_path):
    pins = _pins(tmp_path)
    gds = probe["gds"]
    path = gds.relative_to(tmp_path).as_posix()
    none = f"{path}: no DRC record for its bytes and the CI pins"
    assert _drc_problems(tmp_path, records) == [none]
    _record(tmp_path, records, gds, pins)
    assert _drc_problems(tmp_path, records) == []
    _redraw(gds, _via)
    assert _drc_problems(tmp_path, records) == [none]
    _record(tmp_path, records, gds, pins)
    assert _drc_problems(tmp_path, records) == []
    _record(tmp_path, records, gds, pins, verdict="failed")
    assert _drc_problems(tmp_path, records) == [f"{path}: latest DRC record is incomplete or not clean"]
    _record(tmp_path, records, gds, pins)
    assert _drc_problems(tmp_path, records) == []
    with (tmp_path / records.LEDGER).open("a", encoding="utf-8") as fp:
        fp.write("{not json\n")
    assert _drc_problems(tmp_path, records) == [f"{records.LEDGER}: a line is not a record"]


def test_a_drc_record_for_another_cell_fails(probe, records, tmp_path):
    pins = _pins(tmp_path)
    _record(tmp_path, records, probe["gds"], pins, top_cell="other")
    path = probe["gds"].relative_to(tmp_path).as_posix()
    assert _drc_problems(tmp_path, records) == [f"{path}: DRC record is for top cell other, not {CELL}"]


def _star(vertices: int) -> db.Polygon:
    """A star-shaped polygon of radius 10 um, centred at (10, 10) um, with
    exactly ``vertices`` vertices, an even number."""
    return db.Polygon([
        db.Point(10000 + round((10000 if i % 2 == 0 else 5000) * math.cos(2 * math.pi * i / vertices)),
                 10000 + round((10000 if i % 2 == 0 else 5000) * math.sin(2 * math.pi * i / vertices)))
        for i in range(vertices)])


def _star_macro(out: Path, star: db.Polygon) -> tuple[Path, db.Layout]:
    """A macro as ``write_macro`` writes it with ``star`` on Metal1, inside a
    20 x 20 um cell: its GDS, and that GDS as KLayout reads it."""
    write_macro(CELL, {"Metal1": db.Region(star)}, (40, 40), 0.5, 1.0, out)
    gds = out / f"{CELL}.gds"
    return gds, _read(gds)


def _xy_lengths(gds: Path) -> list[int]:
    return [length for kind, length in _records(gds) if kind == _XY_RECORD]


def test_the_vertex_bound_is_the_largest_whose_record_fits_a_signed_length():
    """KLayout ends a polygon's XY record by repeating its first point, so one
    vertex more than the bound would make that record too long."""
    record = 4 + 8 * (pdk.GDS2_MAX_VERTEX_COUNT + 1)
    assert record <= pdk.GDS2_MAX_RECORD_BYTES < record + 8


def test_a_polygon_at_the_vertex_bound_is_written_whole(tmp_path):
    """A polygon with exactly the bound's vertices is the largest one
    ``write_macro`` writes in one piece."""
    star = _star(pdk.GDS2_MAX_VERTEX_COUNT)
    gds, ly = _star_macro(tmp_path / "art" / "probe" / "build", star)
    assert _record_problems(CELL, gds) == []
    assert _region(ly, pdk.layer("Metal1").gds).count() == 1
    assert max(_xy_lengths(gds)) == 4 + 8 * (pdk.GDS2_MAX_VERTEX_COUNT + 1)


def test_a_polygon_over_the_vertex_bound_is_split_without_losing_any_of_it(tmp_path):
    """``write_macro`` writes a polygon with two vertices too many as pieces,
    each inside the bound, whose union is the polygon."""
    star = _star(pdk.GDS2_MAX_VERTEX_COUNT + 2)
    gds, ly = _star_macro(tmp_path / "art" / "probe" / "build", star)
    assert _record_problems(CELL, gds) == []
    drawn = _region(ly, pdk.layer("Metal1").gds)
    assert drawn.count() > 1
    margin = pdk.snap(1.0)
    assert (drawn ^ db.Region(star).transformed(db.Trans(margin, margin))).is_empty()


def test_a_gds_whose_polygon_overruns_the_vertex_bound_fails(tmp_path):
    """Written with the writer's default options, as ``write_macro`` wrote
    before it set the bound: the polygon is one record no signed length can hold."""
    gds = tmp_path / f"{CELL}.gds"
    ly = db.Layout()
    ly.dbu = pdk.DBU_UM
    ly.create_cell(CELL).shapes(ly.layer(*pdk.layer("Metal1").gds)).insert(_star(pdk.GDS2_MAX_VERTEX_COUNT + 2))
    ly.write(str(gds))
    points = pdk.GDS2_MAX_VERTEX_COUNT + 3
    assert _record_problems(CELL, gds) == [
        f"{CELL}: record type 0x{_XY_RECORD:02x} is {4 + 8 * points} bytes ({points} points), over the "
        f"{pdk.GDS2_MAX_RECORD_BYTES} a signed 16-bit record length can hold"]


AREA = "layout/area.json"
AREA_KEY = "Area (measured, post-layout)"
STAGE_KEY = "Design stage"
_STATUS = re.compile(r"^## Status\n+```\n(.*?)\n```", re.M | re.S)
_README = "intro\n\n## Status\n\n```\n{}\n```\n\n## How it works\n\n```\na ──► b\n```\n"
_STAGE_LINE = "Design stage: layout-DRC-LVS-clean"
_WHOLE_4X3 = {"area_dbu2": 12000000, "area_um2": "12", "area_mm2": "0.000012"}
_AREA_LINE = ("Area (measured, post-layout): 0.000012–0.000012 mm² "
              "(PR-boundary area, min–max over 1 macros; layout/area.json)")


@pytest.fixture(scope="module")
def area():
    """``scripts/measure_area.py``, the post-layout area measurement behind layout/area.json."""
    sys.path.insert(0, str(SCRIPTS))
    import measure_area

    return measure_area


def _sha(gds: Path) -> str:
    return hashlib.sha256(gds.read_bytes()).hexdigest()


def _differences(was, now, where: str) -> list[str]:
    """Where ``was``, the committed area record, and ``now``, what the GDS files
    measure, differ: one line per value that does not match."""
    if isinstance(was, dict) and isinstance(now, dict):
        only_was = [f"{where}.{key}: in the committed record, not in what the GDS files measure"
                    for key in sorted(set(was) - set(now))]
        only_now = [f"{where}.{key}: in what the GDS files measure, not in the committed record"
                    for key in sorted(set(now) - set(was))]
        return only_was + only_now + [line for key in sorted(set(was) & set(now))
                                      for line in _differences(was[key], now[key], f"{where}.{key}")]
    return [] if was == now else [f"{where}: committed {was!r}, measured {now!r}"]


def _area_problems(root: Path, area) -> list[str]:
    """The committed area record under ``root`` is what the GDS files there
    measure now, each macro bound to the clean DRC record for its bytes."""
    fresh, problems = area.measurements(root)
    if problems:
        return problems
    try:
        committed = _load(root / AREA)
    except (OSError, ValueError) as exc:
        return [f"{AREA}: not a record ({exc})"]
    return _differences(committed, fresh, AREA)


def _status_block(text: str) -> list[str] | None:
    """The lines of the fenced block under ``## Status``, or None without one."""
    block = _STATUS.search(text)
    return None if block is None else block[1].split("\n")


def _readme_area_problems(text: str, record: dict) -> list[str]:
    """The README's status block keeps its two keys and their order, and its
    Area line says what the committed area record's ``readme_line`` says."""
    lines = _status_block(text)
    if lines is None:
        return ["README.md: no fenced status block under ## Status"]
    keys = [line.partition(":")[0] for line in lines]
    if keys != [AREA_KEY, STAGE_KEY]:
        return [f"README.md: the status keys are {keys}, not {[AREA_KEY, STAGE_KEY]}"]
    said = lines[0].removeprefix(AREA_KEY + ": ")
    cited = str(record.get("readme_line", "")).removeprefix(AREA_KEY + ": ")
    return [] if said == cited else [f"README.md: {AREA_KEY}: says {said!r}; the record says {cited!r}"]


def test_the_committed_area_record_is_what_the_gds_files_measure(area):
    assert _area_problems(REPO, area) == []


def test_every_committed_macro_is_measured_against_a_clean_drc_record_for_its_bytes():
    record = _load(REPO / AREA)
    assert sorted(record["macros"]) == [gds.relative_to(REPO).as_posix() for gds in COMMITTED]
    for gds in COMMITTED:
        entry = record["macros"][gds.relative_to(REPO).as_posix()]
        assert (entry["sha256"], entry["drc"]["verdict"], entry["top_cell"]) == (_sha(gds), "clean", gds.stem)


def test_the_committed_area_record_is_byte_for_byte_what_the_script_writes(area, tmp_path):
    out = tmp_path / "area.json"
    proc = subprocess.run([sys.executable, str(SCRIPTS / "measure_area.py"), "--output", str(out)],
                          check=False, capture_output=True, text=True)
    assert (proc.returncode, proc.stderr) == (0, "")
    assert out.read_bytes() == (REPO / AREA).read_bytes()


def test_the_readme_area_line_cites_the_committed_record():
    assert _readme_area_problems(_text(REPO / "README.md"), _load(REPO / AREA)) == []


def test_the_readme_line_says_what_the_record_says_and_keeps_its_keys():
    record = _load(REPO / AREA)
    line = record["readme_line"]
    value = line.removeprefix(AREA_KEY + ": ")
    stale = _readme_area_problems(_text(REPO / "README.md").replace(line, f"{AREA_KEY}: not yet measured"), record)
    assert stale == [f"README.md: {AREA_KEY}: says 'not yet measured'; the record says {value!r}"]
    for text, problem in [
        (_README.format(f"{line}\n{_STAGE_LINE}"), []),
        (_README.format(f"{line}0\n{_STAGE_LINE}"),
         [f"README.md: {AREA_KEY}: says {value + '0'!r}; the record says {value!r}"]),
        (_README.format(f"{_STAGE_LINE}\n{line}"),
         [f"README.md: the status keys are ['{STAGE_KEY}', '{AREA_KEY}'], not ['{AREA_KEY}', '{STAGE_KEY}']"]),
        (_README.format(f"{line}\n{_STAGE_LINE}\nextra: 1"),
         [f"README.md: the status keys are ['{AREA_KEY}', '{STAGE_KEY}', 'extra'], not ['{AREA_KEY}', '{STAGE_KEY}']"]),
        ("## Status\n\nNothing fenced.\n", ["README.md: no fenced status block under ## Status"]),
    ]:
        assert _readme_area_problems(text, record) == problem, text
    assert _readme_area_problems(_README.format(f"{line}\n{_STAGE_LINE}"), {}) == [
        f"README.md: {AREA_KEY}: says {value!r}; the record says ''"]


def _measured(root: Path, area) -> dict:
    """What ``area`` measures under ``root``, where every macro must be measurable."""
    record, problems = area.measurements(root)
    assert problems == []
    return record


def test_a_macro_is_measured_against_the_clean_drc_record_for_its_bytes(probe, records, area, tmp_path):
    gds, pins = probe["gds"], _pins(tmp_path)
    path = gds.relative_to(tmp_path).as_posix()
    assert area.measurements(tmp_path) == (None, [f"{path}: no DRC record, so no measured post-layout area"])
    _record(tmp_path, records, gds, pins)
    record = _measured(tmp_path, area)
    assert record["macros"] == {path: {
        "sha256": _sha(gds), "top_cell": CELL, "dbu_um": "0.001",
        "drc": {"pdk_commit": pins["PDK_COMMIT"], "klayout_version": pins["KLAYOUT_VERSION"], "verdict": "clean"},
        "bbox": {"box_dbu": [0, 0, 4000, 3000], "size_um": ["4", "3"], **_WHOLE_4X3},
        "pr_boundary": {"layer": [0, 0], **_WHOLE_4X3},
        "pmndmy": {"layer": [152, 5], **_WHOLE_4X3},
    }}
    assert record["summary"] == {"headline": "pr_boundary", "macros": 1,
                                 "min": {"area_um2": "12", "area_mm2": "0.000012"},
                                 "max": {"area_um2": "12", "area_mm2": "0.000012"}}
    assert record["readme_line"] == _AREA_LINE


@pytest.mark.parametrize("rows, problem", [
    ([], "no DRC record, so no measured post-layout area"),
    ([{"verdict": "failed"}], "the latest DRC record is incomplete or not clean"),
    ([{"artwork_violations": 1}], "the latest DRC record is incomplete or not clean"),
    ([{"unexpected_control_rules": ["pr_bndry_ACUTE"]}], "the latest DRC record is incomplete or not clean"),
    ([{"sha256": "c" * 64}], "the latest DRC record is for SHA-256 " + "c" * 64 + ", not {sha}"),
    ([{}, {"verdict": "failed"}], "the latest DRC record is incomplete or not clean"),
    ([{"sha256": "c" * 64}, {}], None),
    ([{}, {"sha256": "c" * 64}], "the latest DRC record is for SHA-256 " + "c" * 64 + ", not {sha}"),
])
def test_the_last_drc_record_for_a_path_decides_what_is_measured(probe, records, area, tmp_path, rows, problem):
    pins = _pins(tmp_path)
    for row in rows:
        _record(tmp_path, records, probe["gds"], pins, **row)
    path = probe["gds"].relative_to(tmp_path).as_posix()
    if problem is None:
        assert path in _measured(tmp_path, area)["macros"]
    else:
        assert area.measurements(tmp_path) == (None, [f"{path}: {problem.format(sha=_sha(probe['gds']))}"])


@pytest.mark.parametrize("field, value", [
    ("pdk_commit", "b" * 40),
    ("klayout_version", "0.30.13"),
    ("pdk_commit", None),
    ("klayout_version", None),
])
def test_a_wrong_or_missing_pin_on_the_last_drc_record_prevents_publication(
        probe, records, area, tmp_path, monkeypatch, capsys, field, value):
    gds, pins = probe["gds"], _pins(tmp_path)
    path = gds.relative_to(tmp_path).as_posix()
    _record(tmp_path, records, gds, pins)
    out = tmp_path / "area.json"
    monkeypatch.setattr(area, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["measure_area.py", "--output", str(out)])
    assert area.main() == 0
    original = out.read_bytes()
    capsys.readouterr()

    ledger = tmp_path / records.LEDGER
    row = json.loads(_text(ledger).splitlines()[-1])
    if value is None:
        del row[field]
    else:
        row[field] = value
    with ledger.open("a", encoding="utf-8") as fp:
        fp.write(json.dumps(row) + "\n")

    problem = f"{path}: the latest DRC record has {field} {value!r}, expected CI pin {pins[field.upper()]!r}"
    assert area.measurements(tmp_path) == (None, [problem])
    assert area.main() == 1
    assert capsys.readouterr().err.splitlines() == [problem]
    assert out.read_bytes() == original


def _commit(root: Path, area) -> dict:
    """Write what ``area`` measures under ``root`` as its committed record."""
    record = _measured(root, area)
    (root / AREA).parent.mkdir(parents=True, exist_ok=True)
    (root / AREA).write_text(json.dumps(record), encoding="utf-8")
    return record


def test_a_committed_record_that_drifts_from_the_gds_files_fails_field_by_field(probe, records, area, tmp_path):
    gds, pins = probe["gds"], _pins(tmp_path)
    path = gds.relative_to(tmp_path).as_posix()
    _record(tmp_path, records, gds, pins)
    assert _area_problems(tmp_path, area) == [f"{AREA}: not a record ([Errno 2] No such file or directory: "
                                              f"'{tmp_path / AREA}')"]
    record = _commit(tmp_path, area)
    assert _area_problems(tmp_path, area) == []

    entry = record["macros"][path]
    entry["pmndmy"]["area_um2"] = "11"
    (tmp_path / AREA).write_text(json.dumps(record), encoding="utf-8")
    assert _area_problems(tmp_path, area) == [f"{AREA}.macros.{path}.pmndmy.area_um2: committed '11', measured '12'"]

    del record["macros"][path]
    record["macros"]["art/ghost/build/ghost.gds"] = entry
    (tmp_path / AREA).write_text(json.dumps(record), encoding="utf-8")
    assert _area_problems(tmp_path, area) == [
        f"{AREA}.macros.art/ghost/build/ghost.gds: in the committed record, not in what the GDS files measure",
        f"{AREA}.macros.{path}: in what the GDS files measure, not in the committed record"]

    (tmp_path / AREA).write_text("{not json\n", encoding="utf-8")
    problems = _area_problems(tmp_path, area)
    assert len(problems) == 1 and problems[0].startswith(f"{AREA}: not a record (")


def test_the_record_follows_the_gds_bytes_even_where_no_area_moves(probe, records, area, tmp_path):
    gds, pins = probe["gds"], _pins(tmp_path)
    path = gds.relative_to(tmp_path).as_posix()
    _record(tmp_path, records, gds, pins)
    _commit(tmp_path, area)
    was = _sha(gds)
    _redraw(gds, _via)
    now = _sha(gds)
    assert _area_problems(tmp_path, area) == [f"{path}: the latest DRC record is for SHA-256 {was}, not {now}"]
    _record(tmp_path, records, gds, pins)
    assert _area_problems(tmp_path, area) == [
        f"{AREA}.macros.{path}.sha256: committed '{was}', measured '{now}'"]
    _record(tmp_path, records, gds, pins, verdict="failed")
    assert _area_problems(tmp_path, area) == [f"{path}: the latest DRC record is incomplete or not clean"]


def _metal_outside(ly, top):
    top.shapes(ly.layer(34, 0)).insert(db.Box(-100, 0, 0, 100))


def test_a_bounding_box_larger_than_the_boundary_leaves_the_headline_alone(probe, records, area, tmp_path):
    gds, pins = probe["gds"], _pins(tmp_path)
    path = gds.relative_to(tmp_path).as_posix()
    _redraw(gds, _metal_outside)
    _record(tmp_path, records, gds, pins)
    record = _measured(tmp_path, area)
    assert record["macros"][path]["bbox"] == {
        "box_dbu": [-100, 0, 4000, 3000], "size_um": ["4.1", "3"], "area_dbu2": 12300000,
        "area_um2": "12.3", "area_mm2": "0.0000123"}
    assert record["macros"][path]["pr_boundary"] == {"layer": [0, 0], **_WHOLE_4X3}
    assert record["summary"]["max"] == {"area_um2": "12", "area_mm2": "0.000012"}
    assert record["readme_line"] == _AREA_LINE


def test_a_staircase_reports_its_keep_out_area_inside_the_reserved_area(steps, records, area):
    root = steps["gds"].parents[3]
    _record(root, records, steps["gds"], _pins(root))
    record = _measured(root, area)
    entry = record["macros"][steps["gds"].relative_to(root).as_posix()]
    assert {name: entry[name]["area_um2"] for name in ("bbox", "pr_boundary", "pmndmy")} == {
        "bbox": "12", "pr_boundary": "12", "pmndmy": "10"}
    assert record["summary"]["max"] == {"area_um2": "12", "area_mm2": "0.000012"}


def test_an_area_is_converted_exactly_from_its_database_units(probe, records, area, tmp_path):
    def draw(ly, top):
        top.shapes(ly.layer(*pdk.PMNDMY)).clear()
        top.shapes(ly.layer(*pdk.PMNDMY)).insert(db.Box(0, 0, 1000, 1505))

    gds = probe["gds"]
    _redraw(gds, draw)
    _record(tmp_path, records, gds, _pins(tmp_path))
    pmndmy = _measured(tmp_path, area)["macros"][gds.relative_to(tmp_path).as_posix()]["pmndmy"]
    assert pmndmy == {"layer": [152, 5], "area_dbu2": 1505000, "area_um2": "1.505", "area_mm2": "0.000001505"}


def test_a_gds_that_is_not_one_cell_with_something_in_it_is_not_measured(probe, records, area, tmp_path):
    _redraw(probe["gds"], lambda ly, top: ly.create_cell("other"))
    empty = tmp_path / "art" / "empty" / "build" / f"{PREFIX}empty.gds"
    empty.parent.mkdir(parents=True)
    ly = db.Layout()
    ly.dbu = pdk.DBU_UM
    ly.create_cell(empty.stem)
    ly.write(str(empty))
    pins = _pins(tmp_path)
    for gds in (probe["gds"], empty):
        _record(tmp_path, records, gds, pins)
    assert area.measurements(tmp_path) == (None, [
        f"art/empty/build/{empty.stem}.gds: has nothing drawn in its top cell",
        f"{probe['gds'].relative_to(tmp_path).as_posix()}: has top cells ['{CELL}', 'other']"])


def test_the_script_writes_nothing_while_a_macro_has_no_measured_area(probe, area, tmp_path, monkeypatch, capsys):
    _pins(tmp_path)
    out = tmp_path / "area.json"
    monkeypatch.setattr(area, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["measure_area.py", "--output", str(out)])
    assert area.main() == 1
    assert capsys.readouterr().err.splitlines() == [
        f"{probe['gds'].relative_to(tmp_path).as_posix()}: no DRC record, so no measured post-layout area"]
    assert not out.exists()
