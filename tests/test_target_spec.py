"""The README's target table is a summary of spec/target-spec.md. The two
must say the same thing, and every spec row must say how it is scored."""

from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from cmarkgfm import github_flavored_markdown_to_html

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
SPEC = ROOT / "spec" / "target-spec.md"
COMPARED = ("Parameter", "Target", "Stretch")
SCORED = ("Test condition", "Evidence")


def _table(path: Path, *columns: str) -> tuple[list[str], list[list[str]]]:
    """Read the cells of the rendered GFM table with the named columns."""
    html = github_flavored_markdown_to_html(path.read_text(encoding="utf-8"))
    matches = []
    for table in BeautifulSoup(html, "html.parser").find_all("table"):
        header = [cell.get_text().strip() for cell in table.select("thead th")]
        if all(header.count(name) == 1 for name in columns):
            rows = [
                [cell.get_text().strip() for cell in row.find_all("td", recursive=False)]
                for row in table.select("tbody > tr")
            ]
            matches.append((header, rows))
    assert len(matches) == 1, f"{path.name}: found {len(matches)} tables with columns {columns}, expected one"
    return matches[0]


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


def test_table_includes_rows_without_outer_pipes(tmp_path):
    path = tmp_path / "targets.md"
    path.write_text(
        "| Parameter | Target | Stretch |\n"
        "|---|---|---|\n"
        "| Original | 0 |  |\n"
        "Additional parameter | 1 | 2\n",
        encoding="utf-8",
    )
    _, rows = _table(path, *COMPARED)
    assert rows == [["Original", "0", ""], ["Additional parameter", "1", "2"]]


def test_table_rejects_a_short_delimiter(tmp_path):
    path = tmp_path / "targets.md"
    path.write_text(
        "| Parameter | Target | Stretch |\n"
        "|---|---|\n"
        "| Original | 0 |  |\n",
        encoding="utf-8",
    )
    with pytest.raises(AssertionError, match="found 0 tables"):
        _table(path, *COMPARED)
