"""Shared fixtures."""

import pytest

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
