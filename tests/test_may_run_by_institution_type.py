"""Tests for scripts/revision/may_run_by_institution_type.py: the May 2026 failures by the
institution type of each affiliation's one unit. Fault (30 Nov 2026): the response letter said
this could not be computed, because the May run labeled affiliations as written; every
affiliation that gives one unit has the type of that unit's institution."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "may_run_by_institution_type", ROOT / "scripts" / "revision" / "may_run_by_institution_type.py"
)
m = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = m
SPEC.loader.exec_module(m)


def string_units(rows):
    return pd.DataFrame(rows, columns=["raw_string", "part_index", "unit_id"])


def test_one_unit_takes_its_type_and_a_split_affiliation_has_none():
    su = string_units(
        [
            ("Dept A, Univ X", 0, "u1"),
            ("Dept B, Hosp Y; Dept C, Univ X", 0, "u2"),
            ("Dept B, Hosp Y; Dept C, Univ X", 1, "u3"),
            ("Acme Inc", 0, "u4"),
            ("e-mail only", 0, None),
        ]
    )
    keys = m.units_by_affiliation(su)
    assert keys["Dept B, Hosp Y; Dept C, Univ X"] == ["u2", "u3"]
    assert keys["e-mail only"] == []
    types = {"u1": "education", "u2": "healthcare", "u3": "education", "u4": "company"}
    failed = pd.Series(
        [True, True, False, False],
        index=["Dept A, Univ X", "Dept B, Hosp Y; Dept C, Univ X", "Acme Inc", "e-mail only"],
    )
    t = m.by_institution_type(failed, keys, types).set_index("group")
    assert t.loc["education", "affiliations"] == 1 and t.loc["education", "failed"] == 1
    assert t.loc[m.SPLIT, "affiliations"] == 1  # never given a type
    assert "healthcare" not in t.index
    assert t.loc["company", "failed"] == 0
    assert t.loc[m.NO_UNIT, "affiliations"] == 1
    assert t.loc["all affiliations", "affiliations"] == 4
    assert t.loc["all affiliations", "failed"] == 2


def test_two_parts_that_are_one_unit_count_as_one_unit():
    su = string_units([("A; A", 0, "u1"), ("A; A", 1, "u1")])
    assert m.units_by_affiliation(su) == {"A; A": ["u1"]}


def test_match_collapses_white_space_and_reports_no_match():
    keys = {"Dept A,  Univ X": ["u1"]}
    got = m.match(["Dept A, Univ X", "Somewhere else"], keys)
    assert got == {"Dept A, Univ X": "Dept A,  Univ X", "Somewhere else": None}
    failed = pd.Series([False, True], index=["Dept A, Univ X", "Somewhere else"])
    t = m.by_institution_type(failed, keys, {"u1": "local ID"}).set_index("group")
    assert t.loc[m.UNMATCHED, "failed"] == 1
    assert t.loc["local ID", "failed"] == 0


def test_match_stops_when_two_keys_collapse_to_one_text():
    with pytest.raises(SystemExit):
        m.match(["A B"], {"A  B": ["u1"], "A   B": ["u2"]})


def test_unknown_status_or_repeated_affiliation_stops():
    with pytest.raises(SystemExit):
        m.failed_flags(pd.DataFrame({"affiliation_text": ["x"], "status": ["pending"]}))
    with pytest.raises(SystemExit):
        m.failed_flags(pd.DataFrame({"affiliation_text": ["x", "x"], "status": ["ok", "ok"]}))


def test_wilson_interval():
    lo, hi = m.wilson(19250, 67973)
    assert round(lo, 4) == 0.2798 and round(hi, 4) == 0.2866
