"""Shared fixtures and markers."""

import hashlib
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def git_head_ok(root: Path = ROOT) -> bool:
    """True when `git rev-parse HEAD` succeeds at the root: a git work tree with a commit."""
    try:
        r = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True)
    except OSError:
        return False
    return r.returncode == 0


# The first author's given name by its SHA-256 (as scripts/revision/assemble_supplements.py
# finds it), so that a test can check a text for it without naming him (decision 13).
FIRST_AUTHOR_GIVEN_NAME_SHA256 = "7b5515975e1b8d8d5def96cd0d00c065c94761541fcc0db64cc99df716fac127"


def names_the_first_author(text: str) -> bool:
    """Whether a run of letters of the text, or a part of it at a case change, is the first
    author's given name (any case)."""
    for run in re.findall(r"[A-Za-z]{3,}", text or ""):
        for w in (run, *re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", run)):
            if hashlib.sha256(w.lower().encode()).hexdigest() == FIRST_AUTHOR_GIVEN_NAME_SHA256:
                return True
    return False


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "needs_git_head: the test runs a script that records `git rev-parse HEAD`; skipped "
        "outside a git work tree (a copy without .git, such as the Zenodo archive of a release)",
    )


def pytest_collection_modifyitems(config, items):
    # fault (29 Nov 2026): in a copy of the release without .git, five dry-run tests failed
    # with "git rev-parse failed (exit 128)" although nothing in the code was wrong
    marked = [it for it in items if it.get_closest_marker("needs_git_head")]
    if marked and not git_head_ok():
        skip = pytest.mark.skip(reason="not a git work tree: `git rev-parse HEAD` fails")
        for it in marked:
            it.add_marker(skip)

# Invented names for the de-identification tests (src/ai_diabetology/deidentify.py). The real
# list is config/local/scrub_names.txt, which is git-ignored; no test names a real person.
INVENTED_NAMES = """\
# invented, for the tests
Zorbin Quell -> the first author
Zorbin -> the first author
Vexa Tandril -> the senior author
Vexa -> the senior author
Tandril -> the senior author
Mirelle Dask -> rater B
Mirelle -> rater B
Ostrak -> a co-author
"""


@pytest.fixture
def invented_names(tmp_path_factory, monkeypatch):
    """A scrub file of invented names, used instead of config/local/scrub_names.txt."""
    path = tmp_path_factory.mktemp("scrub") / "scrub_names.txt"
    path.write_text(INVENTED_NAMES, encoding="utf-8")
    monkeypatch.setenv("AI_DIABETOLOGY_SCRUB_NAMES", str(path))
    return path


@pytest.fixture
def no_scrub_file(tmp_path_factory, monkeypatch):
    """The scrub file is missing (a public clone)."""
    path = tmp_path_factory.mktemp("noscrub") / "scrub_names.txt"
    monkeypatch.setenv("AI_DIABETOLOGY_SCRUB_NAMES", str(path))
    return path
