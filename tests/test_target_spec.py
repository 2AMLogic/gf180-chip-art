"""The README's target table is a summary of spec/target-spec.md. The two
must say the same thing, and every spec row must say how it is scored."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
SPEC = ROOT / "spec" / "target-spec.md"
COMPARED = ("Parameter", "Target", "Stretch")
SCORED = ("Test condition", "Evidence")


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _table(path: Path, *columns: str) -> tuple[list[str], list[list[str]]]:
    """The one table in ``path`` whose header names ``columns``: the header
    and the rows, each a list of stripped cells. Fenced code is not read."""
    lines, fenced = [], False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced:
            lines.append(line)
    for i, line in enumerate(lines):
        if line.startswith("|") and all(name in _cells(line) for name in columns):
            break
    else:
        pytest.fail(f"{path.relative_to(ROOT)}: no table whose header names {', '.join(columns)}")
    assert re.fullmatch(r"\|(\s*:?-+:?\s*\|)+", lines[i + 1]), f"{path.name}: no separator row under the header"
    header = _cells(line)
    rows = []
    for row in lines[i + 2:]:
        if not row.startswith("|"):
            break
        rows.append(_cells(row))
    assert all(len(row) == len(header) for row in rows), f"{path.name}: a row lacks one of the header's cells"
    return header, rows


def _cell(header: list[str], row: list[str], name: str) -> str:
    return row[header.index(name)]


def test_spec_repeats_the_readme_table():
    readme_header, readme = _table(README, *COMPARED)
    spec_header, spec = _table(SPEC, *COMPARED)
    assert len(spec) == len(readme) > 0, f"README has {len(readme)} rows, spec has {len(spec)}"
    for n, (readme_row, spec_row) in enumerate(zip(readme, spec), 1):
        parameter = _cell(readme_header, readme_row, "Parameter")
        for name in COMPARED:
            expected = _cell(readme_header, readme_row, name)
            assert _cell(spec_header, spec_row, name) == expected, f"row {n} ({parameter!r}): {name}"


def test_every_spec_row_says_how_it_is_scored():
    header, rows = _table(SPEC, *COMPARED, *SCORED)
    for row in rows:
        for name in SCORED:
            assert _cell(header, row, name), f"{_cell(header, row, 'Parameter')!r}: empty {name} cell"
