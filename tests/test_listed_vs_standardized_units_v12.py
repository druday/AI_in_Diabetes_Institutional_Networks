"""Units as listed against standardized units, publication by publication
(scripts/revision/listed_vs_standardized_units_v12.py), a check for manuscript v12. Each test
comes from a fault the table could carry:

- two spellings of one department still counted as two units, or as a within-institution pair;
- a unit without a standardized unit (coded "unit not specified", or with no institution)
  dropped or merged, when it must stay as it is and count as one unit;
- a publication left with one unit dropped from the denominator;
- a between-institution pair that changes with the counting;
- the between-institution pair with standardized units counted once copied from the pair as
  listed, so that the check that it does not change could not fail (independent check of
  30 Nov 2026: no test told the two apart);
- a listed unit keeping its own code where its standardized unit has another domain;
- the counts written again in the script instead of taken from the analysis's own functions;
- the values as listed drifting from the validated run's saved outputs, or from the four values
  the manuscript reports;
- standardized units built from other labels or another institution table than the validated
  run's, or not the standardized-unit run's own;
- the manifest's counts that explain the table (the stricter reading of a within-institution
  pair, the direction in which spans move, the units without a standardized unit) saved with no
  check of their values, or a saved manifest that is not what the script builds now (the same
  check: none of these counts had a test);
- a build under another protocol, for other run folders or on another cohort than the validated
  runs';
- the folder's MANIFEST.json, which belongs to another script, overwritten.

The synthetic tables have hand-computed answers. The tests on the saved output and on the real
tables skip without them.
"""

import hashlib
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest

from ai_diabetology import analysis_v2_1 as an

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/revision/listed_vs_standardized_units_v12.py"
RUN = ROOT / "outputs_v2/analysis_v2_1/institutions_validated"
UNIT_RUN = ROOT / "outputs_v2/analysis_v2_1/units_std_v2"
SAVED = ROOT / "outputs_v2/analysis_v2_1/derived_v12/listed_vs_standardized_units.csv"
SAVED_MANIFEST = SAVED.with_name("listed_vs_standardized_units_MANIFEST.json")
WINDOW = (2016, 2017)

pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="needs the script")
needs_saved = pytest.mark.skipif(
    not (SAVED.exists() and SAVED_MANIFEST.exists()), reason="needs the saved output"
)
needs_run = pytest.mark.skipif(
    not (
        (RUN / "MANIFEST.json").exists()
        and (UNIT_RUN / "MANIFEST.json").exists()
        and (ROOT / "data/labels_v2/cohort.parquet").exists()
        and (ROOT / "data/labels_v2/units_std/v2/std_units.parquet").exists()
        # the run drivers read the ROR dump, which ROR publishes (not in the release)
        and (ROOT / "data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip").exists()
    ),
    reason="needs the two validated runs, the frozen label tables and the ROR dump",
)


@pytest.fixture(scope="module")
def lvs():
    spec = importlib.util.spec_from_file_location("listed_vs_standardized_units_v12", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["listed_vs_standardized_units_v12"] = mod
    spec.loader.exec_module(mod)
    return mod


# --- a small world with hand-computed answers ----------------------------------------------------

# unit, institution, its own code, standardized unit, the standardized unit's domain
UNITS = [
    ("endo_a", "I1", "V04", "S_endo", "V04"),  # "Department of Endocrinology, Hospital A"
    ("endo_b", "I1", "V08", "S_endo", "V04"),  # "Dept. of Endocrinology, Hospital A", coded V08
    ("radio", "I1", "V11", "S_radio", "V11"),  # "Department of Radiology, Hospital A"
    ("cs", "I2", "V01", "S_cs", "V01"),  # a department of another institution
    ("hosp", "I1", "V23", None, None),  # "Hospital A": unit not specified, not standardized
    ("hosp_b", "I1", "V23", None, None),  # "Hospital A, City": the same, written another way
    ("lone", None, "V16", None, None),  # no institution, so no standardized unit
    ("med", "I3", "V08", "S_med", "V10"),  # coded V08; its standardized unit's domain is V10
    ("gp", "I2", "V08", "S_gp", "V08"),
]
# pmid, year, units as listed, in the network series
PUBS = [
    (1, 2016, ["endo_a", "endo_b", "radio"], True),  # two spellings and another department of I1
    (2, 2016, ["radio", "cs"], True),  # units of two institutions
    (3, 2017, ["endo_a", "endo_b"], True),  # the two spellings only
    (4, 2017, ["hosp", "endo_a"], True),  # unit not specified and a department, one institution
    (5, 2017, ["hosp", "hosp_b"], True),  # two units without a standardized unit, one institution
    (6, 2017, ["lone", "cs"], True),  # a unit with no institution
    (7, 2017, ["med", "gp"], True),  # two institutions; one unit's domain changes
    (8, 2016, ["cs"], True),  # one unit: not eligible
    (9, 2015, ["radio", "cs"], True),  # before the window
    (10, 2016, ["radio", "cs"], False),  # outside the network series
]
# pmid -> units listed, units standardized, within listed, within standardized, between (both
# ways), span listed, span standardized
EXPECTED = {
    1: (3, 2, True, True, False, 3, 2),
    2: (2, 2, False, False, True, 2, 2),
    3: (2, 1, True, False, False, 2, 1),
    4: (2, 2, True, True, False, 1, 1),
    5: (2, 2, True, True, False, 0, 0),
    6: (2, 2, False, False, False, 2, 2),
    7: (2, 2, False, False, True, 1, 2),
}

L1_COLUMNS = an.l1_cohort_columns()
UNIT_FLAG = an.unit_table_flag(L1_COLUMNS) or "in_unit_table"


def raw_tables(units=UNITS, pubs=PUBS):
    """The frozen inputs in small: cohort, occurrences, codes, the institution table and the
    standardized-unit table (is_node as the build sets it: an institution, and not V23)."""
    cohort, occ = [], []
    for pmid, year, listed, network in pubs:
        for i, u in enumerate(listed):
            occ.append({"pmid": str(pmid), "string_id": f"s{pmid}_{i}", "unit_id": u})
        row = {
            "pmid": pmid,
            "year": year,
            "source": "cohort_may2026",
            "is_erratum": False,
            "is_preprint": False,
            "preprint_duplicate": False,
            "is_meeting_abstract": False,
            "is_retracted": False,
            "in_publication_series": True,
            "in_network_series": network,
            "n_raw_strings": len(listed),
            "n_units": len(set(listed)),
            an.RETRACTION_NOTICE: False,
            an.DOI_DUPLICATE: None,
            UNIT_FLAG: True,
        }
        for col in L1_COLUMNS:
            if col not in row:
                row[col] = False if col.startswith(("is_", "in_", "has_")) else None
        cohort.append(row)
    labels = pd.DataFrame(
        {"unit_id": [u[0] for u in units], "final_code": [u[2] for u in units], "status": "agreed"}
    )
    institutions = pd.DataFrame(
        {
            "unit_id": [u[0] for u in units],
            "institution_id": [u[1] for u in units],
            "id_kind": ["none" if u[1] is None else "ror" for u in units],
        }
    )
    std_units = institutions.assign(
        code=[u[2] for u in units],
        is_node=[u[1] is not None and u[2] != "V23" for u in units],
        std_unit_id=[u[3] for u in units],
        std_domain=[u[4] for u in units],
    )
    occurrences = pd.DataFrame(occ, columns=["pmid", "string_id", "unit_id"])
    return pd.DataFrame(cohort), occurrences, an.label_codes(labels), institutions, std_units


def world(lvs, units=UNITS, pubs=PUBS):
    """The prepared cohort, the occurrences and the unit table, as the script's build makes them."""
    cohort, occurrences, codes, institutions, std_units = raw_tables(units, pubs)
    c = an.prepare_cohort(cohort, 2025)
    occ = an.occurrence_table(occurrences, codes, c)
    return c, occ, lvs.counted_unit_table(institutions, std_units, codes)


@pytest.fixture(scope="module")
def rows(lvs):
    c, occ, units = world(lvs)
    return lvs.per_publication(c, occ, units, WINDOW).set_index("pmid")


def pair(family, window, n, within, between, variant="main", group_kind="all") -> dict:
    """One row of a run's pairs_by_window.csv (the columns read here)."""
    return {
        "family": family,
        "window": window,
        "variant": variant,
        "group_kind": group_kind,
        "n_eligible": n,
        "n_with_within": within,
        "n_with_between": between,
    }


def run_outputs(lvs) -> dict[str, pd.DataFrame]:
    """The two saved outputs of the institution run for the small world, written by hand, with
    rows of pairs_by_window.csv that must not be read (a period, a sensitivity, a funding group,
    another pooled window)."""
    span = pd.DataFrame(
        [
            {"year": "2016", "n_eligible": 2, "n_span_ge_2": 2, "n_span_ge_3": 1},
            {"year": "2017", "n_eligible": 5, "n_span_ge_2": 2, "n_span_ge_3": 0},
            {"year": "2016-2017", "n_eligible": 7, "n_span_ge_2": 4, "n_span_ge_3": 1},
        ]
    )
    pairs = pd.DataFrame(
        [
            pair("period", "2016-2017", 70, 40, 20),
            pair("year", "2016", 2, 1, 1),
            pair("year", "2017", 5, 3, 1),
            pair("pooled", "2016-2017", 7, 4, 2),
            pair("pooled", "2016-2017", 6, 3, 2, variant="s02"),
            pair("pooled", "2016-2017", 3, 2, 1, group_kind="stratum"),
            pair("pooled", "2014-2017", 9, 5, 3),
        ]
    )
    return {lvs.SPAN: span, lvs.PAIRS: pairs}


def unit_run_pairs() -> pd.DataFrame:
    """pairs_by_window.csv of the standardized-unit run for the small world, written by hand.
    That run counts standardized units only: publications 1, 2 and 7 have two or more (1: two of
    one institution; 2 and 7: of two institutions). With rows that must not be read."""
    return pd.DataFrame(
        [
            pair("period", "2016-2017", 30, 10, 20),
            pair("year", "2016", 2, 1, 1),
            pair("year", "2017", 1, 0, 1),
            pair("pooled", "2016-2017", 3, 1, 2),
            pair("s01", "2017", 9, 9, 9),
            pair("pooled", "2016-2017", 2, 1, 1, group_kind="stratum"),
        ]
    )


# what the manuscript would report for the small world: 7 publications; 4 of 7, 4 of 7, 1 of 7
SMALL = {
    "n_eligible": 7,
    "share_within_pair_listed": 57.1,
    "share_span_ge_2_listed": 57.1,
    "share_span_ge_3_listed": 14.3,
}
SMALL_BETWEEN = 28.6  # 2 of 7


# --- the counts, publication by publication -------------------------------------------------------


def test_every_publication_has_its_hand_computed_counts(rows):
    assert list(rows.index) == list(EXPECTED), "the eligible publications as listed, no others"
    for pmid, (n_l, n_s, w_l, w_s, between, span_l, span_s) in EXPECTED.items():
        r = rows.loc[pmid]
        assert (r["n_units_listed"], r["n_units_standardized"]) == (n_l, n_s), pmid
        assert (r["within_listed"], r["within_standardized"]) == (w_l, w_s), pmid
        assert (r["between_listed"], r["between_standardized"]) == (between, between), pmid
        assert (r["span_listed"], r["span_standardized"]) == (span_l, span_s), pmid
        assert r["two_or_more_units_standardized"] == (n_s >= 2), pmid
        assert (r["span_ge_2_listed"], r["span_ge_3_listed"]) == (span_l >= 2, span_l >= 3), pmid
        assert (r["span_ge_2_standardized"], r["span_ge_3_standardized"]) == (
            span_s >= 2,
            span_s >= 3,
        ), pmid


def test_two_spellings_of_one_department_are_one_unit_and_no_pair(rows):
    # with another department of the institution: three units as listed, two counted once, and
    # the pair that is left joins endocrinology and radiology
    a = rows.loc[1]
    assert (a["n_units_listed"], a["n_units_standardized"]) == (3, 2)
    assert a["within_listed"] and a["within_standardized"] and not a["between_listed"]
    # alone: two units and a pair as listed; one unit and no pair counted once
    b = rows.loc[3]
    assert (b["n_units_listed"], b["n_units_standardized"]) == (2, 1)
    assert b["within_listed"] and not b["within_standardized"]


def test_a_publication_left_with_one_unit_stays_in_the_denominator(lvs, rows):
    assert 3 in rows.index and not rows.loc[3, "two_or_more_units_standardized"]
    table = lvs.summarize(rows.reset_index(), WINDOW).set_index("scope")
    assert table.loc["2016-2017", "n_eligible"] == 7
    assert table.loc["2017", "n_eligible"] == 5
    assert table.loc["2017", "n_two_or_more_units_standardized"] == 4


def test_units_of_two_institutions_make_a_between_pair_both_ways(rows):
    for pmid in (2, 7):
        r = rows.loc[pmid]
        assert r["between_listed"] and r["between_standardized"]
        assert not r["within_listed"] and not r["within_standardized"]
        assert r["n_units_listed"] == r["n_units_standardized"] == 2


def test_the_between_pair_counted_once_is_read_from_the_counted_units(lvs, monkeypatch):
    """Fault: copied from the pair table as listed, the between-institution pair with
    standardized units counted once would be "unchanged" whatever the counting does. Here the
    pair table of the counted units (the call whose units are standardized units) loses
    publication 2's between-institution pair: the row must show it and the check must stop."""
    c, occ, units = world(lvs)
    real = lvs.nw.unit_pair_table
    calls = []

    def no_between_on_counted_units(o, nodes, *args, **kw):
        out = real(o, nodes, *args, **kw)
        counted = bool(o["unit_id"].isin(["S_radio", "S_cs"]).any())
        calls.append(counted)
        if counted:
            out.loc[out["pmid"] == 2, "has_between"] = False
        return out

    monkeypatch.setattr(lvs.nw, "unit_pair_table", no_between_on_counted_units)
    e = lvs.per_publication(c, occ, units, WINDOW)
    assert calls.count(True) == 1, "one pair table on the counted units"
    r = e.set_index("pmid")
    assert r.loc[2, "between_listed"] and not r.loc[2, "between_standardized"]
    assert r.loc[7, "between_listed"] and r.loc[7, "between_standardized"]
    with pytest.raises(an.GuardError, match="between-institution pair changes for 1.*PMID 2"):
        lvs.check_per_publication(e)


def test_units_without_a_standardized_unit_stay_as_they_are(lvs, rows):
    _, _, units = world(lvs)
    u = units.set_index("unit_id")
    for unit in ("hosp", "hosp_b", "lone"):
        assert not u.loc[unit, "standardized"] and u.loc[unit, "counted_id"] == unit
        assert u.loc[unit, "counted_code"] == u.loc[unit, "code"]
    assert u.loc["endo_a", "counted_id"] == u.loc["endo_b", "counted_id"] == "S_endo"
    # "unit not specified" with a department of the same institution: a pair both ways
    assert rows.loc[4, "within_listed"] and rows.loc[4, "within_standardized"]
    assert rows.loc[4, "within_standardized_with_std"]
    # two such units of one institution: still two units and a pair (the listed definition), but
    # not a pair that holds a standardized unit
    assert rows.loc[5, "n_units_standardized"] == 2 and rows.loc[5, "within_standardized"]
    assert not rows.loc[5, "within_standardized_with_std"]
    # a unit with no institution makes no pair, and keeps its domain
    assert not rows.loc[6, "within_standardized"] and not rows.loc[6, "between_standardized"]
    assert rows.loc[6, "span_standardized"] == 2


def test_a_listed_unit_takes_its_standardized_units_domain(lvs, rows):
    _, _, units = world(lvs)
    u = units.set_index("unit_id")
    assert (u.loc["endo_b", "code"], u.loc["endo_b", "counted_code"]) == ("V08", "V04")
    assert (u.loc["med", "code"], u.loc["med", "counted_code"]) == ("V08", "V10")
    assert (rows.loc[1, "span_listed"], rows.loc[1, "span_standardized"]) == (3, 2)  # falls
    assert (rows.loc[3, "span_listed"], rows.loc[3, "span_standardized"]) == (2, 1)  # falls
    assert (rows.loc[7, "span_listed"], rows.loc[7, "span_standardized"]) == (1, 2)  # rises
    assert rows.loc[5, "span_standardized"] == 0  # "unit not specified" adds no domain


# --- the table ------------------------------------------------------------------------------------


def test_table_has_each_count_by_scope_pooled_first(lvs, rows):
    table = lvs.summarize(rows.reset_index(), WINDOW)
    assert list(table.columns) == lvs.COLUMNS
    assert list(table["scope"]) == ["2016-2017", "2016", "2017"]
    t = table.set_index("scope")
    expected = {
        "2016-2017": {
            "n_eligible": 7,
            "mean_units_listed": 15 / 7,
            "median_units_listed": 2.0,
            "mean_units_standardized": 13 / 7,
            "median_units_standardized": 2.0,
            "n_fewer_units_standardized": 2,
            "n_two_or_more_units_standardized": 6,
            "n_within_pair_listed": 4,
            "n_within_pair_standardized": 3,
            "n_between_pair_listed": 2,
            "n_between_pair_standardized": 2,
            "n_span_ge_2_listed": 4,
            "n_span_ge_2_standardized": 4,
            "n_span_ge_3_listed": 1,
            "n_span_ge_3_standardized": 0,
        },
        "2016": {
            "n_eligible": 2,
            "mean_units_listed": 2.5,
            "median_units_listed": 2.5,
            "mean_units_standardized": 2.0,
            "median_units_standardized": 2.0,
            "n_fewer_units_standardized": 1,
            "n_two_or_more_units_standardized": 2,
            "n_within_pair_listed": 1,
            "n_within_pair_standardized": 1,
            "n_between_pair_listed": 1,
            "n_between_pair_standardized": 1,
            "n_span_ge_2_listed": 2,
            "n_span_ge_2_standardized": 2,
            "n_span_ge_3_listed": 1,
            "n_span_ge_3_standardized": 0,
        },
        "2017": {
            "n_eligible": 5,
            "mean_units_listed": 2.0,
            "median_units_listed": 2.0,
            "mean_units_standardized": 1.8,
            "median_units_standardized": 2.0,
            "n_fewer_units_standardized": 1,
            "n_two_or_more_units_standardized": 4,
            "n_within_pair_listed": 3,
            "n_within_pair_standardized": 2,
            "n_between_pair_listed": 1,
            "n_between_pair_standardized": 1,
            "n_span_ge_2_listed": 2,
            "n_span_ge_2_standardized": 2,
            "n_span_ge_3_listed": 0,
            "n_span_ge_3_standardized": 0,
        },
    }
    for scope, values in expected.items():
        n = values["n_eligible"]
        for column, value in values.items():
            assert t.loc[scope, column] == pytest.approx(value), (scope, column)
            if column.startswith("n_") and column != "n_eligible":
                share = t.loc[scope, "share_" + column[2:]]
                assert share == pytest.approx(value / n), (scope, column)


def test_table_columns_are_the_ones_the_manuscript_reads(lvs):
    assert lvs.COLUMNS == [
        "scope",
        "n_eligible",
        "mean_units_listed",
        "median_units_listed",
        "mean_units_standardized",
        "median_units_standardized",
        "n_fewer_units_standardized",
        "share_fewer_units_standardized",
        "n_two_or_more_units_standardized",
        "share_two_or_more_units_standardized",
        "n_within_pair_listed",
        "share_within_pair_listed",
        "n_within_pair_standardized",
        "share_within_pair_standardized",
        "n_between_pair_listed",
        "share_between_pair_listed",
        "n_between_pair_standardized",
        "share_between_pair_standardized",
        "n_span_ge_2_listed",
        "share_span_ge_2_listed",
        "n_span_ge_2_standardized",
        "share_span_ge_2_standardized",
        "n_span_ge_3_listed",
        "share_span_ge_3_listed",
        "n_span_ge_3_standardized",
        "share_span_ge_3_standardized",
    ]
    assert lvs.scopes((2016, 2025))[0] == ("2016-2025", (2016, 2025))
    assert [s for s, _ in lvs.scopes((2016, 2025))[1:]] == [str(y) for y in range(2016, 2026)]


def test_the_counts_come_from_the_analysis_functions(lvs, monkeypatch):
    """Eligibility, a unit's institution, pairs and domains must be the analysis's own, not a
    second implementation in the script."""
    calls: Counter = Counter()

    def spy(module, name):
        real = getattr(module, name)

        def wrapped(*args, **kw):
            calls[name] += 1
            return real(*args, **kw)

        monkeypatch.setattr(module, name, wrapped)

    for module, name in (
        (lvs.an, "publication_table"),
        (lvs.an, "eligible"),
        (lvs.nw, "node_map"),
        (lvs.nw, "unit_pair_table"),
        (lvs.ul, "std_unit_node_map"),
        (lvs.ul, "std_unit_institutions"),
        (lvs.ul, "std_unit_domains"),
    ):
        spy(module, name)
    c, occ, units = world(lvs)
    assert calls["node_map"] == 1 and calls["std_unit_node_map"] == 1
    assert calls["std_unit_institutions"] >= 1 and calls["std_unit_domains"] >= 1
    before = dict(calls)
    lvs.per_publication(c, occ, units, WINDOW)
    # as listed and with standardized units counted once: units and domains, eligibility, pairs
    assert calls["publication_table"] - before.get("publication_table", 0) == 2
    assert calls["eligible"] - before.get("eligible", 0) == 2
    assert calls["unit_pair_table"] - before.get("unit_pair_table", 0) == 3


def test_only_the_rule_two_or_more_units_is_counted(lvs):
    c, occ, units = world(lvs)
    with pytest.raises(an.GuardError, match="written for the rule"):
        lvs.per_publication(c, occ, units, WINDOW, "at_least_1_domain_unit")


# --- what must hold for every publication ---------------------------------------------------------


def test_a_between_pair_that_changes_stops_the_build(lvs, rows):
    e = rows.reset_index()
    assert len(lvs.check_per_publication(e)) == 3
    changed = e.copy()
    changed.loc[changed["pmid"] == 2, "between_standardized"] = False
    with pytest.raises(an.GuardError, match="between-institution pair changes for 1.*PMID 2"):
        lvs.check_per_publication(changed)


def test_counting_once_never_adds_a_unit_or_a_within_pair(lvs, rows):
    e = rows.reset_index()
    more = e.copy()
    more.loc[more["pmid"] == 4, "n_units_standardized"] = 3
    with pytest.raises(an.GuardError, match="more units"):
        lvs.check_per_publication(more)
    gained = e.copy()
    gained.loc[gained["pmid"] == 6, "within_standardized"] = True
    with pytest.raises(an.GuardError, match="gains a within-institution pair"):
        lvs.check_per_publication(gained)
    rule = e.copy()
    rule.loc[rule["pmid"] == 3, "two_or_more_units_standardized"] = True
    with pytest.raises(an.GuardError, match="the rule disagrees"):
        lvs.check_per_publication(rule)


# --- the unit table's guards ----------------------------------------------------------------------


def test_standardized_units_built_from_other_labels_are_refused(lvs):
    cohort, occurrences, codes, institutions, std_units = raw_tables()
    other = std_units.copy()
    other.loc[other["unit_id"] == "radio", "code"] = "V05"
    with pytest.raises(an.GuardError, match="another code in the standardized-unit table"):
        lvs.counted_unit_table(institutions, other, codes)


def test_standardized_units_built_from_another_institution_table_are_refused(lvs):
    cohort, occurrences, codes, institutions, std_units = raw_tables()
    other = institutions.copy()
    other.loc[other["unit_id"] == "radio", "institution_id"] = "I9"
    with pytest.raises(an.GuardError, match="another institution"):
        lvs.counted_unit_table(other, std_units, codes)


def test_a_unit_not_specified_with_a_standardized_unit_is_refused(lvs):
    cohort, occurrences, codes, institutions, std_units = raw_tables()
    wrong = std_units.copy()
    wrong.loc[wrong["unit_id"] == "hosp", ["is_node", "std_unit_id", "std_domain"]] = [
        True,
        "S_hosp",
        "V08",
    ]
    with pytest.raises(an.GuardError, match="V23"):
        lvs.counted_unit_table(institutions, wrong, codes)


def test_a_standardized_unit_named_like_a_listed_unit_is_refused(lvs):
    # fault: "cs" as a standardized unit would be counted together with the listed unit "cs"
    units = [(u, i, c, "cs" if s == "S_radio" else s, d) for u, i, c, s, d in UNITS]
    cohort, occurrences, codes, institutions, std_units = raw_tables(units)
    with pytest.raises(an.GuardError, match="named like a listed unit"):
        lvs.counted_unit_table(institutions, std_units, codes)


def test_a_unit_on_a_publication_must_be_in_the_unit_table(lvs):
    c, occ, units = world(lvs)
    with pytest.raises(an.GuardError, match="1 units on publications are not in the unit table"):
        lvs.counted_occurrences(occ, units.loc[units["unit_id"] != "radio"])


def test_every_unit_needs_one_code(lvs):
    # fault: a unit without a code, or with two, would get a domain by accident of the join
    cohort, occurrences, codes, institutions, std_units = raw_tables()
    with pytest.raises(an.GuardError, match="1 units have no code"):
        lvs.counted_unit_table(institutions, std_units, codes.drop("radio"))
    twice = pd.concat([codes, codes.loc[["radio"]]])
    with pytest.raises(an.GuardError, match="codes list a unit more than once"):
        lvs.counted_unit_table(institutions, std_units, twice)


def test_a_standardized_unit_at_two_institutions_stops_the_counting(lvs):
    """Fault: a standardized unit that joins listed units of two institutions would turn a
    between-institution pair into no pair. The pair is unchanged by construction only because
    this is refused, in the frozen tables and in the unit table the pairs are counted on."""
    moved = [(u, "I2" if u == "endo_b" else i, code, s, d) for u, i, code, s, d in UNITS]
    cohort, occurrences, codes, institutions, std_units = raw_tables(moved)
    with pytest.raises(an.GuardError, match="belongs to two institutions"):
        lvs.counted_unit_table(institutions, std_units, codes)
    c, occ, units = world(lvs)
    units = units.copy()
    units.loc[units["unit_id"] == "endo_b", "institution"] = "I2"
    with pytest.raises(an.GuardError, match="listed units at two institutions"):
        lvs.counted_node_map(units)
    with pytest.raises(an.GuardError, match="listed units at two institutions"):
        lvs.per_publication(c, occ, units, WINDOW)


def test_the_two_standardized_unit_tables_must_agree(lvs):
    cohort, occurrences, codes, institutions, std_units = raw_tables()
    nodes = std_units.loc[std_units["is_node"]]
    table = nodes.drop_duplicates("std_unit_id")[["std_unit_id", "institution_id", "std_domain"]]
    assert lvs.check_std_table(std_units, table) == 5
    other = table.copy()
    other.loc[other["std_unit_id"] == "S_med", "std_domain"] = "V08"
    with pytest.raises(an.GuardError, match="two domains"):
        lvs.check_std_table(std_units, other)
    other = table.copy()
    other.loc[other["std_unit_id"] == "S_med", "institution_id"] = "I1"
    with pytest.raises(an.GuardError, match="two institutions"):
        lvs.check_std_table(std_units, other)
    with pytest.raises(an.GuardError, match="different standardized units"):
        lvs.check_std_table(std_units, table.iloc[1:])


def test_the_standardized_units_must_be_the_unit_level_runs(lvs):
    c, occ, units = world(lvs)
    # network series: publications 1-9; a standardized unit on all but 5; two or more on 1, 2, 7
    # and 9; S_endo, S_radio, S_cs, S_med and S_gp
    summary = {
        "network_series": 9,
        "publications_with_a_standardized_unit": 8,
        "publications_with_two_or_more_standardized_units": 4,
        "standardized_units_in_network_series": 5,
    }
    assert lvs.check_against_unit_run(c, occ, units, summary) == summary
    with pytest.raises(an.GuardError, match="two_or_more_standardized_units: 4 here, 5 in"):
        lvs.check_against_unit_run(
            c, occ, units, summary | {"publications_with_two_or_more_standardized_units": 5}
        )
    del summary["standardized_units_in_network_series"]
    with pytest.raises(an.GuardError, match="no summary count"):
        lvs.check_against_unit_run(c, occ, units, summary)


def test_the_standardized_units_reproduce_the_unit_level_runs_pair_table(lvs):
    """The standardized half has no value in the manuscript to reproduce; it is tied to the
    standardized-unit run's saved pair table instead, year by year."""
    c, occ, units = world(lvs)
    assert lvs.check_unit_run_pairs(occ, units, unit_run_pairs(), WINDOW) == {
        "scope": "2016-2017",
        "publications_with_two_or_more_standardized_units": 3,
        "with_two_standardized_units_of_one_institution": 1,
        "with_standardized_units_of_two_institutions": 2,
    }

    def altered(family: str, window: str, column: str) -> pd.DataFrame:
        theirs = unit_run_pairs()
        row = theirs["family"].eq(family) & theirs["window"].eq(window)
        row &= theirs["group_kind"].eq("all")
        assert row.sum() == 1
        theirs.loc[row, column] += 1
        return theirs

    for family, window, column, message in (
        ("pooled", "2016-2017", "n_eligible", "two or more standardized units differ.*2016-2017"),
        ("year", "2017", "n_with_within", "two standardized units of one institution differ.*2017"),
        ("year", "2016", "n_with_between", "standardized units of two institutions differ.*2016"),
    ):
        with pytest.raises(an.GuardError, match=message):
            lvs.check_unit_run_pairs(occ, units, altered(family, window, column), WINDOW)
    # the rows read are the years and the pooled window of the main analysis, all publications
    read = lvs.pair_rows(unit_run_pairs(), "2016-2017")
    assert list(read.index) == ["2016", "2017", "2016-2017"]
    assert list(read["n_eligible"]) == [2, 1, 3]


# --- the four reproduction checks -----------------------------------------------------------------


def test_a_table_equal_to_the_run_and_the_manuscript_passes_four_checks(lvs, rows):
    table = lvs.summarize(rows.reset_index(), WINDOW)
    out = lvs.check_reproduction(table, run_outputs(lvs), WINDOW, SMALL, SMALL_BETWEEN)
    checks = out["reproduction_checks"]
    assert len(checks) == 4 and all(c["passed"] for c in checks)
    assert [c.get("value", c.get("value_percent")) for c in checks] == [7, 57.1, 57.1, 14.3]
    assert [c.get("manuscript", c.get("manuscript_percent")) for c in checks] == [
        7,
        57.1,
        57.1,
        14.3,
    ]
    assert [c.get("n") for c in checks[1:]] == [4, 4, 1]
    between = out["between_institution_pair"]
    assert (between["n_listed"], between["n_standardized"], between["value_percent"]) == (
        2,
        2,
        28.6,
    )


def test_values_that_are_not_the_manuscripts_stop_the_build(lvs, rows):
    table = lvs.summarize(rows.reset_index(), WINDOW)
    files = run_outputs(lvs)
    for key, value, message in (
        ("n_eligible", 8, "Eligible publications, 2016-2017: 7 here; the manuscript reports 8"),
        ("share_within_pair_listed", 58.2, "within-institution pair as listed.*57.1% here.*58.2%"),
        ("share_span_ge_2_listed", 82.3, "two or more domains as listed.*57.1% here.*82.3%"),
        ("share_span_ge_3_listed", 49.8, "three or more domains as listed.*14.3% here.*49.8%"),
    ):
        with pytest.raises(an.GuardError, match=message):
            lvs.check_reproduction(table, files, WINDOW, SMALL | {key: value}, SMALL_BETWEEN)
    with pytest.raises(an.GuardError, match="between-institution pair.*28.6% here.*87.9%"):
        lvs.check_reproduction(table, files, WINDOW, SMALL, 87.9)
    # the real table cannot be this small: the manuscript's own values are the default
    with pytest.raises(an.GuardError, match="the manuscript reports 12546"):
        lvs.check_reproduction(table, files, WINDOW)
    assert lvs.MANUSCRIPT == {
        "n_eligible": 12546,
        "share_within_pair_listed": 58.2,
        "share_span_ge_2_listed": 82.3,
        "share_span_ge_3_listed": 49.8,
    }
    assert lvs.MANUSCRIPT_BETWEEN == 87.9


def test_counts_that_drift_from_the_runs_saved_outputs_stop_the_build(lvs, rows):
    table = lvs.summarize(rows.reset_index(), WINDOW)

    def altered(rel: str, where: dict, column: str) -> dict:
        files = run_outputs(lvs)
        d = files[rel]
        mask = pd.Series(True, index=d.index)
        for key, value in where.items():
            mask &= d[key].eq(value)
        assert mask.sum() == 1
        d.loc[mask, column] += 1
        return files

    def check(files):
        return lvs.check_reproduction(table, files, WINDOW, SMALL, SMALL_BETWEEN)

    with pytest.raises(an.GuardError, match=r"Eligible publications differ from a5_span.*2017"):
        check(altered(lvs.SPAN, {"year": "2017"}, "n_eligible"))
    year_2016 = {"family": "year", "window": "2016", "variant": "main", "group_kind": "all"}
    with pytest.raises(an.GuardError, match=r"Eligible publications differ from a13_within"):
        check(altered(lvs.PAIRS, year_2016, "n_eligible"))
    with pytest.raises(an.GuardError, match=r"within-institution pair as listed differ.*2016"):
        check(altered(lvs.PAIRS, year_2016, "n_with_within"))
    with pytest.raises(an.GuardError, match=r"between-institution pair as listed differ.*2016"):
        check(altered(lvs.PAIRS, year_2016, "n_with_between"))
    with pytest.raises(an.GuardError, match=r"two or more domains as listed differ.*2017"):
        check(altered(lvs.SPAN, {"year": "2017"}, "n_span_ge_2"))
    with pytest.raises(an.GuardError, match=r"three or more domains as listed differ.*2016"):
        check(altered(lvs.SPAN, {"year": "2016"}, "n_span_ge_3"))
    # a year missing from the run's output is a difference, not a pass
    files = run_outputs(lvs)
    files[lvs.SPAN] = files[lvs.SPAN].loc[files[lvs.SPAN]["year"] != "2016"]
    with pytest.raises(an.GuardError, match="the years and the pooled window differ"):
        check(files)


def test_a_between_pair_count_that_differs_in_the_table_stops_the_build(lvs, rows):
    table = lvs.summarize(rows.reset_index(), WINDOW)
    table.loc[table["scope"] == "2017", "n_between_pair_standardized"] = 0
    with pytest.raises(an.GuardError, match=r"between-institution pair changes in \['2017'\]"):
        lvs.check_reproduction(table, run_outputs(lvs), WINDOW, SMALL, SMALL_BETWEEN)


def test_a_scope_listed_twice_or_missing_stops_the_build(lvs, rows):
    # fault: with a year listed twice, a comparison by scope would take whichever row came first
    table = lvs.summarize(rows.reset_index(), WINDOW)

    def check(t, files):
        return lvs.check_reproduction(t, files, WINDOW, SMALL, SMALL_BETWEEN)

    files = run_outputs(lvs)
    files[lvs.SPAN] = pd.concat([files[lvs.SPAN], files[lvs.SPAN].iloc[[0]]], ignore_index=True)
    with pytest.raises(an.GuardError, match="span_by_year.csv lists a scope more than once"):
        check(table, files)
    files = run_outputs(lvs)
    main_2016 = files[lvs.PAIRS].loc[files[lvs.PAIRS]["window"].eq("2016")]
    files[lvs.PAIRS] = pd.concat([files[lvs.PAIRS], main_2016], ignore_index=True)
    with pytest.raises(an.GuardError, match="pairs_by_window.csv lists a scope more than once"):
        check(table, files)
    twice = pd.concat([table, table.iloc[[1]]], ignore_index=True)
    with pytest.raises(an.GuardError, match="one row per scope"):
        check(twice, run_outputs(lvs))
    with pytest.raises(an.GuardError, match="one row per scope"):
        check(table.iloc[1:], run_outputs(lvs))  # without the pooled window


# --- the counts that explain the table (the manifest's detail_pooled) ----------------------------


def test_the_counts_that_explain_the_table_are_hand_computed(lvs):
    """Fault: the manifest gives the within-institution count under the stricter reading, the
    direction in which spans move and the units without a standardized unit; quoted from there,
    none of them had a test of its value. One more unit and publication than the small world:
    "nowhere" is coded unit not specified and has no institution."""
    units = [*UNITS, ("nowhere", None, "V23", None, None)]
    pubs = [*PUBS, (11, 2017, ["nowhere", "hosp"], True)]
    c, occ, unit_table = world(lvs, units, pubs)
    e = lvs.per_publication(c, occ, unit_table, WINDOW)
    assert list(e["pmid"]) == [1, 2, 3, 4, 5, 6, 7, 11]
    d = lvs.pooled_detail(e, occ, unit_table)
    # publication x listed unit: 3 + 2 + 2 + 2 + 2 + 2 + 2 + 2; with a standardized unit: all of
    # publications 1, 2, 3 and 7, endo_a on 4 and cs on 6; without: hosp (4), hosp and hosp_b (5),
    # lone (6), nowhere and hosp (11)
    assert d["listed_units_on_eligible_publications"] == {
        "meaning": "publication x distinct listed unit",
        "n": 17,
        "with_a_standardized_unit": 11,
        "without_one": 6,
        "without_one_coded_unit_not_specified": 5,  # all but lone
        "without_one_with_no_institution": 2,  # lone and nowhere
        "without_one_both": 1,  # nowhere
    }
    assert d["publications_by_units_fewer"] == {"0": 6, "1": 2}  # one fewer on 1 and 3
    assert d["span"]["publications_with_a_lower_span_standardized"] == 2  # 1 and 3
    assert d["span"]["publications_with_a_higher_span_standardized"] == 1  # 7
    reading = d["within_pair_reading"]
    assert reading["n_within_pair_standardized"] == 3  # 1, 4 and 5, as in the table
    assert lvs.summarize(e, WINDOW).iloc[0]["n_within_pair_standardized"] == 3
    # stricter: 5 is left out (hosp and hosp_b, neither with a standardized unit); 11 has no
    # pair either way, because nowhere has no institution
    assert reading["n_within_pair_standardized_stricter"] == 2
    assert reading["share_within_pair_standardized_stricter"] == pytest.approx(2 / 8)


# --- the inputs must be the validated runs' -------------------------------------------------------


def sha_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def test_inputs_must_be_the_files_the_runs_read(lvs, tmp_path):
    paths = {}
    for key in ("cohort", "std_units"):
        paths[key] = tmp_path / f"{key}.bin"
        paths[key].write_text(key)
    recorded = {f"{key}.bin": sha_text(key) for key in paths}
    assert lvs.check_inputs(tmp_path, paths, recorded, "run") == recorded
    paths["std_units"].write_text("another build")
    with pytest.raises(an.GuardError, match="std_units.bin differs from the file the run read"):
        lvs.check_inputs(tmp_path, paths, recorded, "run")
    paths["std_units"].write_text("std_units")
    with pytest.raises(an.GuardError, match="cohort.bin is not an input of the run"):
        lvs.check_inputs(tmp_path, paths, {"std_units.bin": recorded["std_units.bin"]}, "run")
    paths["cohort"].unlink()
    with pytest.raises(an.GuardError, match="cohort.bin is missing"):
        lvs.check_inputs(tmp_path, paths, recorded, "run")


def test_only_the_two_validated_runs_are_accepted(lvs, tmp_path):
    inst, unit = tmp_path / "inst", tmp_path / "unit"
    inst.mkdir()
    unit.mkdir()
    with pytest.raises(an.GuardError, match="does not exist"):
        lvs.institution_run_manifest(tmp_path, "inst")
    good = {"stage": "institutions", "label": "validated", "scratch": False}
    for bad in ({"label": "provisional"}, {"scratch": True}, {"stage": "units_std_v2"}):
        (inst / "MANIFEST.json").write_text(json.dumps(good | bad))
        with pytest.raises(an.GuardError, match="not the validated institution-level run"):
            lvs.institution_run_manifest(tmp_path, "inst")
    (inst / "MANIFEST.json").write_text(json.dumps(good))
    assert lvs.institution_run_manifest(tmp_path, "inst")["label"] == "validated"

    with pytest.raises(an.GuardError, match="does not exist"):
        lvs.unit_run_manifest(tmp_path, "unit", "inst")
    beside = {"inst/MANIFEST.json": sha_text(json.dumps(good))}
    ok = {"stage": "units_std_v2", "scratch": False, "inputs_sha256": beside}
    for bad in ({"stage": "units_std_v2_close_merged"}, {"scratch": True}):
        (unit / "MANIFEST.json").write_text(json.dumps(ok | bad))
        with pytest.raises(an.GuardError, match="not the standardized-unit run"):
            lvs.unit_run_manifest(tmp_path, "unit", "inst")
    # computed beside another institution run than the one on disk
    (unit / "MANIFEST.json").write_text(
        json.dumps(ok | {"inputs_sha256": {"inst/MANIFEST.json": "0" * 64}})
    )
    with pytest.raises(an.GuardError, match="not computed beside the institution run"):
        lvs.unit_run_manifest(tmp_path, "unit", "inst")
    (unit / "MANIFEST.json").write_text(json.dumps(ok))
    assert lvs.unit_run_manifest(tmp_path, "unit", "inst")["stage"] == "units_std_v2"


def test_the_runs_outputs_must_be_the_files_it_wrote(lvs, tmp_path):
    run = tmp_path / "run"
    for rel in lvs.RUN_FILES:
        (run / rel).parent.mkdir(parents=True, exist_ok=True)
        (run / rel).write_text(rel)
    man = {"outputs_sha256": {rel: sha_text(rel) for rel in lvs.RUN_FILES}}
    assert set(lvs.check_run_outputs(tmp_path, man, "run")) == {f"run/{r}" for r in lvs.RUN_FILES}
    (run / lvs.PAIRS).write_text("edited")
    with pytest.raises(an.GuardError, match="pairs_by_window.csv is not the file"):
        lvs.check_run_outputs(tmp_path, man, "run")
    # the standardized-unit run's pair table is checked the same way, against its own manifest
    assert lvs.check_run_outputs(tmp_path, man, "run", (lvs.SPAN,)) == {
        f"run/{lvs.SPAN}": sha_text(lvs.SPAN)
    }
    with pytest.raises(an.GuardError, match="pairs_by_window.csv is not the file"):
        lvs.check_run_outputs(tmp_path, {"outputs_sha256": {}}, "run", (lvs.UNIT_PAIRS,))


def test_a_module_changed_after_a_run_is_recorded_not_hidden(lvs):
    now = {rel: lvs.sha(ROOT / rel) for rel in lvs.MODULES}
    first, last = lvs.MODULES[0], lvs.MODULES[-1]
    runs = {
        "same": {"modules_sha256": dict(now)},
        "older": {"modules_sha256": {first: now[first], last: "0" * 64}},
        "absent": None,
    }
    record = lvs.module_record(ROOT, runs)
    assert record[first]["sha256"] == now[first]
    assert record[first]["same_as_recorded_by"] == {"same": True, "older": True, "absent": None}
    assert record[last]["same_as_recorded_by"] == {"same": True, "older": False, "absent": None}
    assert record[lvs.MODULES[1]]["same_as_recorded_by"]["older"] is None  # not recorded by it


# --- writing --------------------------------------------------------------------------------------


def test_write_makes_the_table_and_its_manifest_and_leaves_the_other_manifest(lvs, rows, tmp_path):
    table = lvs.summarize(rows.reset_index(), WINDOW)
    checks = lvs.check_reproduction(table, run_outputs(lvs), WINDOW, SMALL, SMALL_BETWEEN)
    out = tmp_path / "derived_v12"
    out.mkdir()
    other = out / "MANIFEST.json"  # units_per_publication_v12.py's
    other.write_text("another script's manifest\n")
    (out / "units_per_publication_by_year.csv").write_text("another script's table\n")
    outputs = lvs.write({"table": table, "record": {"inputs_sha256": {"x": "y"}, **checks}}, out)
    assert sorted(p.name for p in out.iterdir()) == [
        "MANIFEST.json",
        "listed_vs_standardized_units.csv",
        "listed_vs_standardized_units_MANIFEST.json",
        "units_per_publication_by_year.csv",
    ]
    assert other.read_text() == "another script's manifest\n"
    assert (out / "units_per_publication_by_year.csv").read_text() == "another script's table\n"
    saved = out / lvs.TABLE
    assert outputs == {lvs.TABLE: hashlib.sha256(saved.read_bytes()).hexdigest()}
    pd.testing.assert_frame_equal(pd.read_csv(saved, dtype={"scope": str}), table)
    man = json.loads((out / lvs.MANIFEST).read_text())
    assert man["script"] == "scripts/revision/listed_vs_standardized_units_v12.py"
    assert man["script_sha256"] == hashlib.sha256(SCRIPT.read_bytes()).hexdigest()
    assert man["created_at"][:2] == "20" and man["created_at"].endswith("+00:00")
    assert man["inputs_sha256"] == {"x": "y"} and man["outputs_sha256"] == outputs
    assert len(man["reproduction_checks"]) == 4
    # a rebuild writes the same table, whatever the date
    assert lvs.write({"table": table, "record": {}}, out) == outputs


# --- the saved output -----------------------------------------------------------------------------


@needs_saved
def test_saved_output_reproduces_the_four_values_of_the_manuscript():
    t = pd.read_csv(SAVED, dtype={"scope": str}).set_index("scope")
    assert list(t.index) == ["2016-2025", *[str(y) for y in range(2016, 2026)]]
    pooled = t.loc["2016-2025"]
    assert pooled["n_eligible"] == 12546
    assert round(100 * pooled["share_within_pair_listed"], 1) == 58.2
    assert round(100 * pooled["share_span_ge_2_listed"], 1) == 82.3
    assert round(100 * pooled["share_span_ge_3_listed"], 1) == 49.8
    assert round(100 * pooled["share_between_pair_listed"], 1) == 87.9
    # unchanged by construction, in every year
    assert (t["n_between_pair_listed"] == t["n_between_pair_standardized"]).all()
    counts = [c for c in t.columns if c.startswith("n_")]
    for column in counts:
        assert t[column].iloc[1:].sum() == pooled[column], column
        if column != "n_eligible":
            share = t["share_" + column[2:]]
            assert (share - t[column] / t["n_eligible"]).abs().max() < 1e-12, column
    # counting once can only remove units and within-institution pairs, and a publication left
    # with one unit is one of those with fewer units
    assert (t["n_within_pair_standardized"] <= t["n_within_pair_listed"]).all()
    assert (t["mean_units_standardized"] <= t["mean_units_listed"]).all()
    left_with_one = t["n_eligible"] - t["n_two_or_more_units_standardized"]
    assert (left_with_one <= t["n_fewer_units_standardized"]).all()


@needs_saved
def test_saved_manifest_records_the_four_checks_the_inputs_and_the_table():
    man = json.loads(SAVED_MANIFEST.read_text())
    checks = man["reproduction_checks"]
    assert len(checks) == 4 and all(c["passed"] for c in checks)
    assert [c.get("manuscript", c.get("manuscript_percent")) for c in checks] == [
        12546,
        58.2,
        82.3,
        49.8,
    ]
    assert [c.get("value", c.get("value_percent")) for c in checks] == [12546, 58.2, 82.3, 49.8]
    t = pd.read_csv(SAVED, dtype={"scope": str}).set_index("scope")
    assert [c["n"] for c in checks[1:]] == [
        t.loc["2016-2025", "n_within_pair_listed"],
        t.loc["2016-2025", "n_span_ge_2_listed"],
        t.loc["2016-2025", "n_span_ge_3_listed"],
    ]
    between = man["between_institution_pair"]
    assert between["n_listed"] == between["n_standardized"] and between["value_percent"] == 87.9
    assert man["script"] == "scripts/revision/listed_vs_standardized_units_v12.py"
    assert man["created_at"] and man["inputs_equal_the_runs"] is True
    table_sha = hashlib.sha256(SAVED.read_bytes()).hexdigest()
    assert man["outputs_sha256"] == {"listed_vs_standardized_units.csv": table_sha}
    inputs = man["inputs_sha256"]
    for rel in (
        "data/labels_v2/cohort.parquet",
        "data/labels_v2/unit_occurrences.parquet",
        "data/labels_v2/ror/unit_institution_all.parquet",
        "data/labels_v2/units_std/v2/std_units.parquet",
        "data/labels_v2/units_std/v2/std_unit_table.parquet",
    ):
        assert len(inputs[rel]) == 64, rel


@needs_saved
@pytest.mark.skipif(not (RUN / "a5_span/span_by_year.csv").exists(), reason="needs the run")
def test_saved_yearly_counts_equal_the_runs_span_and_pair_tables():
    t = pd.read_csv(SAVED, dtype={"scope": str}).set_index("scope")
    span = pd.read_csv(RUN / "a5_span/span_by_year.csv", dtype={"year": str}).set_index("year")
    assert t["n_eligible"].to_dict() == span["n_eligible"].to_dict()
    assert t["n_span_ge_2_listed"].to_dict() == span["n_span_ge_2"].to_dict()
    assert t["n_span_ge_3_listed"].to_dict() == span["n_span_ge_3"].to_dict()
    p = pd.read_csv(RUN / "a13_within_between/pairs_by_window.csv", dtype={"window": str})
    p = p.loc[(p["variant"] == "main") & (p["group_kind"] == "all")]
    p = p.loc[p["family"].isin(["year", "pooled"])].set_index("window")
    assert t["n_within_pair_listed"].to_dict() == p["n_with_within"].to_dict()
    assert t["n_between_pair_listed"].to_dict() == p["n_with_between"].to_dict()


# --- the real tables ------------------------------------------------------------------------------


@needs_run
def test_the_build_on_the_real_tables_passes_its_checks_and_equals_the_saved_output(lvs, tmp_path):
    result = lvs.build()
    table, record = result["table"], result["record"]
    assert list(table.columns) == lvs.COLUMNS and len(table) == 11
    assert len(record["reproduction_checks"]) == 4
    assert record["standardized_unit_run_check"]["passed"] is True
    assert record["inputs_equal_the_runs"] is True
    e = result["per_publication"]
    assert len(e) == 12546 and e["pmid"].is_unique
    assert (e["between_listed"] == e["between_standardized"]).all()
    # the record's counts are the frozen table's and the per-publication rows'
    std_units = pd.read_parquet(
        ROOT / "data/labels_v2/units_std/v2/std_units.parquet", columns=["unit_id", "std_unit_id"]
    )
    has = std_units["std_unit_id"].notna()
    assert record["unit_table"] == {
        "listed_units": len(std_units),
        "with_a_standardized_unit": int(has.sum()),
        "standardized_units": int(std_units.loc[has, "std_unit_id"].nunique()),
        "without_one": int((~has).sum()),
    }
    detail = record["detail_pooled"]
    listed = detail["listed_units_on_eligible_publications"]
    assert listed["n"] == int(e["n_units_listed"].sum())
    assert listed["with_a_standardized_unit"] + listed["without_one"] == listed["n"]
    fewer = {int(k): v for k, v in detail["publications_by_units_fewer"].items()}
    assert sum(fewer.values()) == len(e)
    assert sum(k * v for k, v in fewer.items()) == int(
        (e["n_units_listed"] - e["n_units_standardized"]).sum()
    )
    reading = detail["within_pair_reading"]
    assert reading["n_within_pair_standardized"] == int(table.iloc[0]["n_within_pair_standardized"])
    stricter = reading["n_within_pair_standardized_stricter"]
    assert stricter == int(e["within_standardized_with_std"].sum())
    assert 0 < stricter <= reading["n_within_pair_standardized"]
    if SAVED.exists():
        assert table.to_csv(index=False) == SAVED.read_text(), (
            "the saved table is not what the script builds now: run the script again"
        )
    if SAVED.exists() and SAVED_MANIFEST.exists():
        # every part of the saved manifest that the build decides (not the date, the commit, the
        # code hashes or the versions) is what the script builds now
        lvs.write(result, tmp_path)
        rebuilt = json.loads((tmp_path / lvs.MANIFEST).read_text())
        saved = json.loads(SAVED_MANIFEST.read_text())
        stale = [k for k in record if k != "analysis_modules" and saved.get(k) != rebuilt[k]]
        assert not stale, (
            f"the saved manifest is not what the script builds now ({stale}): run the script again"
        )
        assert saved["outputs_sha256"] == rebuilt["outputs_sha256"]


@needs_run
def test_the_build_refuses_another_protocol_other_run_folders_or_another_cohort(lvs, monkeypatch):
    """Fault: a table built under a protocol that is not the one the validated run followed, for
    other run folders than the standardized-unit driver's, or on a cohort that is not the one L1
    froze would not answer the question about the validated runs' numbers. Each guard of build()
    is tripped in turn; nothing is written."""
    real_yaml, real_manifest, real_load = lvs.yaml, lvs.institution_run_manifest, lvs.load_script

    class DraftYaml:
        @staticmethod
        def safe_load(text):
            return real_yaml.safe_load(text) | {"status": "draft"}

    with monkeypatch.context() as m:
        m.setattr(lvs, "yaml", DraftYaml)
        with pytest.raises(an.GuardError, match="not marked committed_before_results"):
            lvs.build()

    def another_protocol(root):
        other = {"path": lvs.ANALYSIS, "sha256": "0" * 64}
        return real_manifest(root) | {"analysis_protocol": other}

    with monkeypatch.context() as m:
        m.setattr(lvs, "institution_run_manifest", another_protocol)
        with pytest.raises(an.GuardError, match="not the protocol the validated run followed"):
            lvs.build()

    with monkeypatch.context() as m:
        m.setattr(lvs, "CLOSE_RUN", "outputs_v2/analysis_v2_1/elsewhere")
        with pytest.raises(an.GuardError, match="names other run folders"):
            lvs.build()

    def another_cohort(name):
        driver = real_load(name)
        if name == lvs.DRIVER:
            driver.check_l1_manifest = lambda *args, **kw: ["the cohort file differs"]
        return driver

    with monkeypatch.context() as m:
        m.setattr(lvs, "load_script", another_cohort)
        with pytest.raises(an.GuardError, match="not the one L1 built.*the cohort file differs"):
            lvs.build()
    assert lvs.build()["table"].iloc[0]["n_eligible"] == 12546  # and unguarded, it builds
