"""``scripts/check_committed_macros.py`` compares file sets as well as bytes.

The comparison runs on a throwaway repository with placeholder files, so no
artwork is built here; CI runs the script itself on the real tree.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check_committed_macros.py"
_spec = importlib.util.spec_from_file_location("check_committed_macros", SCRIPT)
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)

FILES = [f"art/a/build/a{suffix}" for suffix in check.SUFFIXES]


def write(root: Path, rel: str, data: bytes = b"macro") -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_bytes(data)


@pytest.fixture
def trees(tmp_path):
    """A repository with one committed macro, and a build that matches it."""
    repo, out = tmp_path / "repo", tmp_path / "out"
    for rel in FILES:
        write(repo, rel)
        write(out, rel)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "art"], cwd=repo, check=True)
    return repo, out


def test_matching_trees_pass(trees):
    assert check.compare(*trees) == []


def test_uncommitted_macro_is_named(trees):
    repo, out = trees
    write(out, "art/a/build/b.gds")
    write(repo, "art/a/build/b.gds")  # built locally but never added
    assert check.compare(repo, out) == [
        "not committed (a spec produces it): art/a/build/b.gds"]


def test_orphaned_macro_is_named(trees):
    repo, out = trees
    (out / FILES[0]).unlink()
    assert check.compare(repo, out) == [f"orphaned (no spec produces it): {FILES[0]}"]


def test_one_changed_byte_fails(trees):
    repo, out = trees
    write(repo, FILES[0], b"macrp")
    assert check.compare(repo, out) == [f"differs from the generator's output: {FILES[0]}"]


def test_deleted_file_is_named(trees):
    repo, out = trees
    (repo / FILES[0]).unlink()
    assert check.compare(repo, out) == [f"missing from the working tree: {FILES[0]}"]


def test_previews_and_reports_are_not_compared(trees):
    repo, out = trees
    write(out, "art/a/build/a.json", b"1")
    write(out, "art/a/build/a.preview-0.png", b"2")
    write(repo, "art/a/build/a.json", b"3")
    subprocess.run(["git", "add", "art"], cwd=repo, check=True)
    assert check.compare(repo, out) == []


def test_ci_runs_the_script():
    workflow = SCRIPT.parents[1] / ".github/workflows/ci.yml"
    assert "python3 scripts/check_committed_macros.py" in workflow.read_text()
