"""L1 cohort table: each rule tested on the fault that motivated it (plan L1, cohort rules)."""

import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest

from ai_diabetology import cohort_v2 as cv

ROOT = Path(__file__).resolve().parents[1]
SCREEN = {"enabled": True, "include_terms": ["diabetes"]}
RULES = {
    "table": "data/labels_v2/cohort.parquet",
    "year": "pubmed_dp_year",
    "max_year": 2025,
    "errata": "exclude_everywhere",
    "preprints": {
        "with_published_version": "exclude_everywhere",
        "without_published_version": "publication_series_only",
    },
    "meeting_abstracts": {"pmids": [27885969], "rule": "publication_series_flagged_only"},
    "retracted": "keep_flagged",
    "retraction_notices": "exclude_everywhere",
    "doi_duplicates": "keep_lower_pmid",
    "no_affiliation": "exclude",
    "unparsed_dp": {"rule": "publication_series_only", "year_from": "dp_text", "min_year": 1988},
    "preprint_screen": {"hand_check": "required"},
}


def load_script():
    path = ROOT / "scripts/revision/l1_build_cohort.py"
    spec = importlib.util.spec_from_file_location("l1_build_cohort", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rec(
    pmid,
    title="Machine learning in diabetes",
    pt=("Journal Article",),
    dp="2020 Jan",
    ad=("Dept of Medicine, Univ X, Boston, MA, USA.",),
    au="Smith, John",
    **extra,
):
    r = {"PMID": str(pmid), "TI": title, "PT": list(pt), "DP": dp, "FAU": [au]}
    if ad is not None:
        r["AD"] = list(ad)
    r.update(extra)
    return r


def occ(rows):
    return pd.DataFrame(rows, columns=["pmid", "publication_year", "unit_id"])


def answered(cands, answer="yes", **overrides):
    """A hand check answering every candidate pair (`answer`, or overrides by preprint PMID)."""
    hc = cands.copy()
    hc["duplicate_yes_no"] = [overrides.get(p, answer) for p in hc["preprint_pmid"]]
    return hc


def table_for(records, base, additions=(), units=None, meeting=(), handcheck=None, may=None):
    by_pmid = {r["PMID"]: r for r in records}
    members, left_out = cv.cohort_members(by_pmid, base, additions, SCREEN, 2025, may or ())
    cands = cv.preprint_duplicate_candidates(by_pmid, members)
    hc = answered(cands) if handcheck is None else handcheck
    dupes = cv.duplicate_preprints(cands, cv.handcheck_answers(cands, hc))
    pairs = cv.doi_duplicates(by_pmid, members)
    doi_of = dict(zip(pairs["duplicate_pmid"], pairs["kept_pmid"], strict=True))
    sources = {p: "may" for p in by_pmid}
    units = occ(units or [])
    t = cv.cohort_table(members, by_pmid, sources, units, meeting, dupes, doi_of)
    cv.check_series(t)
    return t, cands, left_out


def row(table, pmid):
    return table.set_index("pmid").loc[int(pmid)]


def in_neither(r):
    return not r["in_publication_series"] and not r["in_network_series"]


# --- the series rules -------------------------------------------------------------------------


def test_meeting_abstract_by_pmid_leaves_the_network_even_without_the_congress_type():
    # The four meeting-abstract collections (252-636 affiliations) are typed Journal Article.
    t, _, _ = table_for([rec(27885969), rec(1)], ["27885969", "1"], meeting=[27885969])
    r = row(t, 27885969)
    assert r["is_meeting_abstract"] and r["in_publication_series"]
    assert not r["in_network_series"]
    assert row(t, 1)["in_network_series"] and not row(t, 1)["is_meeting_abstract"]


def test_erratum_is_in_neither_series():
    t, _, _ = table_for([rec(2, pt=("Published Erratum",))], ["2"])
    r = row(t, 2)
    assert r["is_erratum"] and in_neither(r)


def test_retraction_notice_is_in_neither_series_and_is_flagged():
    # 22622963 is typed only "Retraction Notice" ("Retraction. Development of a neural network
    # ..."); it sat in both series, unflagged, so s11 could not drop it either.
    notice = rec(
        22622963,
        title="Retraction. Development of a neural network for diabetes",
        pt=("Retraction Notice",),
    )
    older = rec(3, title="Retraction: a diabetes model", pt=("Retraction of Publication",))
    retracted = rec(
        4,
        title="Development of a neural network for diabetes",
        pt=("Journal Article", "Retracted Publication"),
    )
    t, _, _ = table_for([notice, older, retracted], ["22622963", "3", "4"])
    for pmid in (22622963, 3):
        r = row(t, pmid)
        assert r["is_retraction_notice"] and in_neither(r) and not r["is_retracted"]
    r = row(t, 4)
    assert not r["is_retraction_notice"] and r["in_network_series"] and r["is_retracted"]
    assert cv.series_note(row(t, 22622963)) == "retraction_notice_excluded_everywhere"


def test_preprint_with_published_version_in_neither_series_without_one_publication_only():
    published = rec(10, title="Deep learning for diabetic retinopathy", au="Lee, Ann")
    linked = rec(
        11,
        title="Deep learning for diabetic retinopathy: a preprint",
        pt=("Journal Article", "Preprint"),
        au="Lee, Ann",
        # MEDLINE wraps the link over two list items.
        UIN=["Ophthalmology. 2024 Jan;1(1):1. doi: 10.1/x. PMID:", "10"],
    )
    by_title = rec(
        12, title="Deep learning for diabetic retinopathy!", pt=("Preprint",), au="Lée, A"
    )
    alone = rec(13, title="A diabetes model nobody published", pt=("Preprint",))
    outside = rec(
        14, pt=("Preprint",), title="Another diabetes preprint", UIN=["Sci Rep. PMID: 999"]
    )
    t, cands, _ = table_for(
        [published, linked, by_title, alone, outside], ["10", "11", "12", "13", "14"]
    )
    for pmid in (11, 12):
        r = row(t, pmid)
        assert r["is_preprint"] and r["preprint_duplicate"] and in_neither(r)
    for pmid in (13, 14):
        r = row(t, pmid)
        assert r["is_preprint"] and not r["preprint_duplicate"]
        assert r["in_publication_series"] and not r["in_network_series"]
    assert row(t, 10)["in_network_series"]
    methods = cands.set_index("preprint_pmid")["methods"]
    assert methods["11"] == "update_in_pmid" and methods["12"] == "title_first_author"
    assert not cands.set_index("preprint_pmid").loc["14", "published_in_cohort"]


def test_same_title_with_another_first_author_is_not_a_candidate():
    # A preprint titled like an annual review must not match every edition: the surname is part
    # of the key (replacing it by "" left every other test passing).
    review = rec(15, title="Using digital health technology to prevent diabetes", au="Klonoff, D")
    pre = rec(
        16,
        title="Using digital health technology to prevent diabetes",
        pt=("Preprint",),
        au="Kerr, D",
    )
    t, cands, _ = table_for([review, pre], ["15", "16"])
    assert cands.empty
    assert not row(t, 16)["preprint_duplicate"] and row(t, 16)["in_publication_series"]


def test_update_of_link_on_the_published_record_finds_the_preprint():
    pre = rec(20, pt=("Preprint",), title="Preprint title on diabetes", AID=["10.1101/abc [doi]"])
    pub = rec(21, title="Journal title on diabetes", UOF=["medRxiv. doi: 10.1101/abc. PMID:", "20"])
    t, cands, _ = table_for([pre, pub], ["20", "21"])
    assert row(t, 20)["preprint_duplicate"]
    assert cands.loc[0, "methods"] == "update_of_doi|update_of_pmid"


def test_a_doi_carried_by_two_cohort_records_links_the_preprint_to_both():
    # target_by_doi kept only the last PMID per DOI, so one of the two records was never paired.
    pre = rec(
        22, pt=("Preprint",), title="A diabetes preprint", UIN=["J Periodontol. doi: 10.1902/jop.p"]
    )
    a = rec(23, title="Periodontal diabetes A", AID=["10.1902/jop.p [doi]"])
    b = rec(24, title="Periodontal diabetes B", AID=["10.1902/JOP.P [doi]"])
    by = {r["PMID"]: r for r in [pre, a, b]}
    cands = cv.preprint_duplicate_candidates(by, ["22", "23", "24"])
    assert set(cands["published_pmid"]) == {"23", "24"}
    assert set(cands["methods"]) == {"update_in_doi"}
    assert cv.pmids_by_doi(by, ["23", "24"]) == {"10.1902/jop.p": ["23", "24"]}


def test_preprint_sharing_its_own_doi_with_a_journal_record_is_a_candidate():
    pre = rec(25, pt=("Preprint",), title="Preprint on diabetes", AID=["10.5/same [doi]"])
    pub = rec(26, title="Journal version on diabetes", AID=["10.5/same [doi]"])
    t, cands, _ = table_for([pre, pub], ["25", "26"])
    assert cands.loc[0, "methods"] == "same_doi" and row(t, 25)["preprint_duplicate"]
    # and the journal record is not a DOI duplicate of the preprint
    assert row(t, 26)["doi_duplicate_of"] == "" and row(t, 26)["in_network_series"]


def test_preprint_is_not_matched_to_an_erratum_or_a_retraction_notice():
    err = rec(40, title="Same diabetes title", pt=("Published Erratum",))
    notice = rec(42, title="Same diabetes title", pt=("Retraction Notice",))
    pre = rec(41, title="Same diabetes title", pt=("Preprint",))
    t, cands, _ = table_for([err, notice, pre], ["40", "41", "42"])
    assert cands.empty and row(t, 41)["in_publication_series"]


def test_retracted_publication_kept_in_both_series_and_flagged():
    t, _, _ = table_for([rec(50, pt=("Journal Article", "Retracted Publication"))], ["50"])
    r = row(t, 50)
    assert r["is_retracted"] and r["in_publication_series"] and r["in_network_series"]


# --- DOI duplicates -----------------------------------------------------------------------------


def test_two_pmids_sharing_a_doi_keep_the_lower_one():
    # 17608612 and 29539090: same DOI, title and DP; both were kept and counted twice.
    title = "Self-reported periodontal disease: validation in an epidemiological survey"
    a = rec(
        17608612, title=title + " of diabetes", dp="2007 Jul", AID=["10.1902/jop.2007.060481 [doi]"]
    )
    b = rec(
        29539090, title=title + " of diabetes", dp="2007 Jul", LID="10.1902/JOP.2007.060481 [doi]"
    )
    t, _, _ = table_for([b, a], ["29539090", "17608612"])
    assert row(t, 17608612)["doi_duplicate_of"] == "" and row(t, 17608612)["in_network_series"]
    r = row(t, 29539090)
    assert r["doi_duplicate_of"] == "17608612" and in_neither(r)
    assert cv.series_note(r) == "doi_duplicate_excluded_everywhere"
    assert t["in_publication_series"].sum() == 1


def test_doi_duplicates_group_transitively_and_never_let_an_erratum_displace_its_article():
    a = rec(103, AID=["10.1/a [doi]"])
    b = rec(101, AID=["10.1/a [doi]", "10.1/b [doi]"])
    c = rec(102, AID=["10.1/b [doi]"])
    err = rec(5, pt=("Published Erratum",), AID=["10.1/a [doi]"])
    notice = rec(6, pt=("Retraction Notice",), AID=["10.1/a [doi]"])
    by = {r["PMID"]: r for r in [a, b, c, err, notice]}
    pairs = cv.doi_duplicates(by, ["103", "101", "102", "5", "6"])
    assert pairs[["duplicate_pmid", "kept_pmid"]].values.tolist() == [
        ["102", "101"],
        ["103", "101"],
    ]
    assert set(pairs.columns) == set(cv.DOI_DUPLICATE_COLUMNS)


# --- the hand check ---------------------------------------------------------------------------


def _pair():
    pub = rec(32927229, title="Same diabetes title")
    pre = rec(32511489, title="Same diabetes title", pt=("Preprint",))
    by = {r["PMID"]: r for r in [pub, pre]}
    return [pub, pre], cv.preprint_duplicate_candidates(by, ["32927229", "32511489"])


def test_hand_check_no_keeps_the_preprint_in_the_publication_series():
    records, cands = _pair()
    t, _, _ = table_for(records, ["32927229", "32511489"], handcheck=answered(cands, " No "))
    r = row(t, 32511489)
    assert not r["preprint_duplicate"] and r["in_publication_series"]
    t, _, _ = table_for(records, ["32927229", "32511489"], handcheck=answered(cands, "YES "))
    assert row(t, 32511489)["preprint_duplicate"]


@pytest.mark.parametrize("answer", ["N", "not a duplicate", "", "false", "nope", "y"])
def test_hand_check_with_an_answer_other_than_yes_or_no_is_refused(answer):
    # Anything but "no" used to count as a confirmed duplicate.
    _, cands = _pair()
    with pytest.raises(ValueError, match="not yes or no"):
        cv.handcheck_answers(cands, answered(cands, answer))


@pytest.mark.parametrize("mangled", ["3.2511489E7", "32511489.0", " 3,2511489"])
def test_hand_check_with_float_mangled_pmids_is_refused(mangled):
    _, cands = _pair()
    hc = answered(cands, "yes")
    hc["preprint_pmid"] = mangled
    with pytest.raises(ValueError, match="is not a PMID"):
        cv.handcheck_answers(cands, hc)
    hc = answered(cands, "yes")
    hc["preprint_pmid"] = [32511489.0]  # a float column, as pandas reads it without dtype=str
    with pytest.raises(ValueError, match="is not a PMID"):
        cv.handcheck_answers(cands, hc)


def test_hand_check_missing_extra_or_repeated_pairs_is_refused():
    _, cands = _pair()
    with pytest.raises(ValueError, match="not answered"):
        cv.handcheck_answers(cands, answered(cands).iloc[0:0])
    stale = answered(cands)
    stale["published_pmid"] = "11111111"
    with pytest.raises(ValueError, match="not candidate pairs"):
        cv.handcheck_answers(cands, stale)
    twice = pd.concat([answered(cands), answered(cands)])
    with pytest.raises(ValueError, match="answered twice"):
        cv.handcheck_answers(cands, twice)
    with pytest.raises(ValueError, match="lacks the columns"):
        cv.handcheck_answers(cands, answered(cands).drop(columns="published_doi"))
    with pytest.raises(ValueError, match="hand check"):
        cv.duplicate_preprints(cands, None)
    with pytest.raises(ValueError, match="not answered"):
        cv.duplicate_preprints(cands, {})


def test_hand_check_read_back_from_csv_keeps_pmids_and_blank_dois(tmp_path):
    mod = load_script()
    _, cands = _pair()
    path = tmp_path / "checked.csv"
    answered(cands, " yes").to_csv(path, index=False)
    answers = cv.handcheck_answers(cands, mod.read_handcheck(path))
    assert answers == {("32511489", "32927229", ""): True}


# --- membership -------------------------------------------------------------------------------


def test_unit_printed_twice_on_one_paper_counts_once():
    ads = (
        "Dept A, Univ X.",
        "Dept A, Univ X. a@example.org",
        "Dept B, Univ X.",
        " Dept B, Univ X. ",
    )
    units = [(60, 2020, "u1"), (60, 2020, "u1"), (60, 2020, "u2"), (61, 2020, "u1")]
    t, _, _ = table_for([rec(60, ad=ads), rec(61)], ["60", "61"], units=units)
    assert row(t, 60)["n_units"] == 2
    assert row(t, 60)["n_raw_strings"] == 3  # stripped strings, distinct
    assert row(t, 61)["n_units"] == 1
    units = occ([("60", 2020, "u1"), ("60", 2020, "u1"), ("60", 2020, None)])
    assert cv.units_per_publication(units).to_dict() == {"60": 1}


def test_year_cap_and_additions_rules():
    base_2026 = rec(70, dp="2026 Jan 3")
    add_ok = rec(71, dp="2022 Mar-Apr 01")
    add_2026 = rec(72, dp="2026 Feb")
    add_no_ad = rec(73, ad=None)
    add_off_topic = rec(74, title="Machine learning in cardiology")
    add_known = rec(75)
    by = {r["PMID"]: r for r in [base_2026, add_ok, add_2026, add_no_ad, add_off_topic, add_known]}
    members, left = cv.cohort_members(
        by, ["70", "75"], ["71", "72", "73", "74", "75"], SCREEN, 2025
    )
    assert members == {"75": "may2026_cohort", "71": "l1_addition"}
    assert left == {
        "70": "dated_after_2025",
        "72": "dated_after_2025",
        "73": "no_affiliation",
        "74": "failed_screening",
    }
    t = cv.cohort_table(members, by, {p: "s" for p in by}, occ([]), [], set())
    assert t["year"].max() <= 2025 and row(t, 71)["year"] == 2022


def test_may_retrieved_record_without_affiliation_is_excluded():
    # no_affiliation: exclude (as submitted), also for the May retrieval
    by = {"1": rec(1), "3": rec(3, ad=None), "4": rec(4, ad=("  ",))}
    members, left = cv.cohort_members(by, ["1"], [], SCREEN, 2025, ["1", "3", "4"])
    assert members == {"1": "may2026_cohort"}
    assert left == {"3": "no_affiliation", "4": "no_affiliation"}


def test_addition_the_may_pipeline_already_retrieved_and_dropped_is_not_readmitted(monkeypatch):
    # A May-retrieved PMID the May pipeline dropped (no extractable institution) must not enter
    # as an 'l1_addition' under the looser additions rule.
    monkeypatch.setattr(cv, "extract_affiliation_entries", lambda *a, **k: [])
    by = {"1": rec(1), "8": rec(8)}
    members, left = cv.cohort_members(by, ["1"], ["8"], SCREEN, 2025, ["1", "8"])
    assert "8" not in members and left["8"] == "affiliation_without_institution"
    members, _ = cv.cohort_members(by, ["1"], ["8"], SCREEN, 2025, ["1"])
    assert members["8"] == "l1_addition"


@pytest.mark.parametrize(
    ("dp", "year"), [("2022 Winter", 2022), ("2020 Nov/Dec", 2020), ("2025 Fall", 2025)]
)
def test_unparsed_dp_record_joins_the_publication_series_with_its_dp_text_year(dp, year):
    # 52 records passed the screening with affiliations but were dropped because the submitted
    # parser could not read "2022 Winter" or "2020 Nov/Dec"; 8 of them are from 2025.
    by = {"1": rec(1), "4": rec(4, dp=dp)}
    members, left = cv.cohort_members(by, ["1"], [], SCREEN, 2025, ["1", "4"])
    assert members == {"1": "may2026_cohort", "4": "unparsed_dp"} and left == {}
    t = cv.cohort_table(members, by, {p: "may" for p in by}, occ([("1", 2020, "u")]), [], set())
    cv.check_series(t)
    cv.check_against_units(t, occ([("1", 2020, "u")]))
    r = row(t, 4)
    assert r["year"] == year and r["year_source"] == "dp_text"
    assert r["in_publication_series"] and not r["in_network_series"]
    assert not r["unit_table_member"] and r["n_units"] == 0
    assert cv.series_note(r) == "unparsed_dp_publication_series_only"
    assert row(t, 1)["year_source"] == "dp_parsed" and row(t, 1)["unit_table_member"]


def test_unparsed_dp_after_the_cap_or_without_a_year_stays_out():
    by = {
        "1": rec(1),
        "5": rec(5, dp="2026 Winter"),
        "6": rec(6, dp="Winter"),
        "7": rec(7, dp="2019 Spring-Summer", ad=None),
    }
    members, left = cv.cohort_members(by, ["1"], ["5"], SCREEN, 2025, ["1", "6", "7"])
    assert members == {"1": "may2026_cohort"}
    assert left == {
        "5": "dated_after_2025",
        "6": "publication_date_not_parsed",
        "7": "no_affiliation",
    }


def test_may_cohort_pmid_with_an_unparsed_dp_stops_the_build():
    with pytest.raises(ValueError, match="cannot read"):
        cv.cohort_members({"1": rec(1, dp="2022 Winter")}, ["1"], [], SCREEN, 2025)


def test_unparsed_dp_record_with_units_in_the_frozen_unit_table_stops_the_build():
    by = {"1": rec(1), "4": rec(4, dp="2022 Winter")}
    members, _ = cv.cohort_members(by, ["1"], [], SCREEN, 2025, ["1", "4"])
    units = occ([("1", 2020, "u"), ("4", 2022, "u")])
    t = cv.cohort_table(members, by, {p: "may" for p in by}, units, [], set())
    with pytest.raises(ValueError, match="not unit-table members"):
        cv.check_against_units(t, units)


# --- the table and its checks -----------------------------------------------------------------


def test_table_columns_and_types_are_exact():
    t, _, _ = table_for([rec(80)], ["80"], units=[("80", 2020, "u")])
    assert list(t.columns) == cv.COHORT_COLUMNS
    for c in cv.INT_COLUMNS:
        assert str(t[c].dtype) == "int64"
    assert all(t[c].dtype == bool for c in cv.FLAG_COLUMNS)
    assert all(t[c].dtype == object and isinstance(t[c].iloc[0], str) for c in cv.STR_COLUMNS)
    assert set(cv.FLAG_COLUMNS) | set(cv.INT_COLUMNS) | set(cv.STR_COLUMNS) == set(t.columns)
    # every column is documented in the module
    assert all(f"    {c} " in cv.__doc__ for c in cv.COHORT_COLUMNS)


def test_series_that_disagree_with_the_flags_stop_the_build():
    t, _, _ = table_for([rec(81), rec(82, pt=("Retraction Notice",))], ["81", "82"])
    bad = t.copy()
    bad.loc[bad["pmid"] == 82, "in_publication_series"] = True
    with pytest.raises(ValueError, match="in_publication_series disagrees"):
        cv.check_series(bad)


def test_every_unit_pmid_must_be_in_the_cohort_with_its_year():
    t, _, _ = table_for([rec(90)], ["90"])
    cv.check_against_units(t, occ([("90", 2020, "u")]))
    with pytest.raises(ValueError, match="not in the cohort"):
        cv.check_against_units(t, occ([("91", 2020, "u")]))
    with pytest.raises(ValueError, match="another year"):
        cv.check_against_units(t, occ([("90", 2019, "u")]))


def test_protocol_with_another_rule_stops_the_build():
    cv.check_rules(RULES)
    for key in cv.EXPECTED_RULES:
        changed = json.loads(json.dumps(RULES))
        node = changed
        parts = key.split(".")
        for part in parts[:-1]:
            node = node[part]
        node[parts[-1]] = "something_else"
        with pytest.raises(ValueError, match=key):
            cv.check_rules(changed)
        del node[parts[-1]]
        with pytest.raises(ValueError, match=key):
            cv.check_rules(changed)


def test_the_committed_protocol_matches_the_implemented_rules():
    import yaml

    cv.check_rules(yaml.safe_load((ROOT / "config/analysis_v2_1.yaml").read_text())["cohort"])


def test_a_protocol_rule_the_build_does_not_implement_stops_the_build():
    # The protocol gained five cohort rules on 27 Nov 2026; a rule only the protocol knows must
    # not pass silently.
    for extra in ({"expressions_of_concern": "exclude_everywhere"}, {"unparsed_dp": {"cap": 1}}):
        changed = json.loads(json.dumps(RULES))
        for k, v in extra.items():
            changed[k] = {**changed[k], **v} if isinstance(v, dict) else v
        with pytest.raises(ValueError, match="does not implement"):
            cv.check_rules(changed)
    for key in (
        "retraction_notices",
        "doi_duplicates",
        "no_affiliation",
        "unparsed_dp.rule",
        "unparsed_dp.year_from",
        "preprint_screen.hand_check",
    ):
        assert key in cv.EXPECTED_RULES


def test_links_and_names_are_read_from_wrapped_medline_fields():
    r = {"UIN": ["J. 2024. doi: 10.1000/AB. PMID:", "123", "K. PMID: 456"], "AID": ["x [pii]"]}
    assert cv.linked_pmids(r, "UIN") == ["123", "456"]
    assert cv.linked_dois(r, "UIN") == ["10.1000/ab"]
    assert cv.record_dois({"LID": "S1 [pii] 10.2000/Q [doi]"}) == {"10.2000/q"}
    assert cv.first_author_surname({"AU": ["van der Berg AB"]}) == "van der berg"
    assert cv.first_author_surname({"CN": ["DIAMOND Group"]}) == "diamond group"
    assert cv.parquet_affiliations('["A", "A ", ""]') == ["A"]


# --- reconciliation ---------------------------------------------------------------------------


def _reconciled():
    records = {
        "1": rec(1),
        "2": rec(2, pt=("Published Erratum",)),
        "3": rec(3, ad=None),
        "4": rec(4, dp="2022 Winter"),  # dropped by the submitted date parser, now recovered
        "5": rec(5, dp="2026 Jan"),
        "6": rec(6, title="Off topic"),
        "7": rec(7),  # passes every step yet absent from the May cohort
        "8": rec(8, AID=["10.3/x [doi]"]),
        "9": rec(9, AID=["10.3/x [doi]"]),
    }
    base = ["1", "2", "8", "9"]
    members, left = cv.cohort_members(records, base, [], SCREEN, 2025, list(records))
    pairs = cv.doi_duplicates(records, members)
    doi_of = dict(zip(pairs["duplicate_pmid"], pairs["kept_pmid"], strict=True))
    t = cv.cohort_table(members, records, {p: "may" for p in records}, occ([]), [], set(), doi_of)
    return records, base, left, t, pairs


def test_reconciliation_gives_every_raw_pmid_a_place_and_adds_up():
    records, base, left, t, pairs = _reconciled()
    retrievals = {p: ["block1"] for p in records}
    summary, per = cv.reconcile(records, retrievals, base, left, t, SCREEN, [], 2025, pairs)
    per = per.set_index("pmid")
    assert per["cohort_exclusion"].to_dict() == {
        "1": "",
        "2": "",
        "3": "no_affiliation",
        "4": "",
        "5": "dated_after_2025",
        "6": "failed_screening",
        "7": "not_determined",
        "8": "",
        "9": "",
    }
    assert per.loc["4", "cohort_origin"] == "unparsed_dp" and per.loc["4", "year"] == 2022
    assert per.loc["9", "doi_duplicate_of"] == "8"
    assert per.loc["9", "series_note"] == "doi_duplicate_excluded_everywhere"
    s = summary.set_index(["step", "group"])["n_pmids"]
    assert s[("retrieval", "all_unique_pmids")] == 9
    assert s.loc["not_in_cohort"].sum() + s[("cohort_table", "all")] == 9
    assert s.loc["series"].sum() == s[("cohort_table", "all")] == 5
    assert s[("series", "erratum_excluded_everywhere")] == 1
    assert s[("series", "unparsed_dp_publication_series_only")] == 1
    assert s[("doi_duplicates", "pairs")] == 1
    assert s[("publication_series", "all")] == 3 and s[("network_series", "all")] == 2


def test_reconciliation_whose_series_disagree_with_the_notes_stops():
    # The old guard (left out + table == retrieved) held by construction and never fired.
    records, base, left, t, pairs = _reconciled()
    retrievals = {p: ["block1"] for p in records}
    bad = t.copy()
    bad.loc[bad["pmid"] == 4, "in_network_series"] = True
    with pytest.raises(ValueError, match="series disagree"):
        cv.reconcile(records, retrievals, base, left, bad, SCREEN, [], 2025, pairs)


# --- the builder script -----------------------------------------------------------------------


def _inputs(tmp_path):
    block = tmp_path / "block.jsonl"
    extra = tmp_path / "extra.jsonl"
    pre = rec(30, title="Same diabetes title", pt=("Preprint",))
    block.write_text(
        "\n".join(
            json.dumps(r)
            for r in [
                rec(1),
                rec(27885969),
                rec(5, ad=None),
                rec(29, title="Same diabetes title"),
                pre,
                rec(31, dp="2022 Winter"),
            ]
        )
    )
    extra.write_text("\n".join(json.dumps(r) for r in [rec(1), rec(9), rec(8, ad=None)]))
    ad = json.dumps(rec(1)["AD"])
    may = pd.DataFrame({"pmid": ["1", "27885969", "29", "30"], "affiliation_raw": [ad] * 4})
    units = occ([("1", 2020, "u"), ("9", 2020, "u"), ("9", 2020, "u")])
    protocol = {"screening": SCREEN, "preprocessing": {"institution_keyword_hints": []}}
    return {block: "may_block", extra: "recovered"}, may, units, protocol


def test_build_in_memory_needs_the_hand_check(tmp_path):
    mod = load_script()
    files, may, units, protocol = _inputs(tmp_path)
    with pytest.raises(ValueError, match="--handcheck"):
        mod.build(files, "recovered", may, units, RULES, protocol, None)
    cands = mod.screen(files, "recovered", may, RULES, protocol)["candidates"]
    res = mod.build(files, "recovered", may, units, RULES, protocol, answered(cands, "no"), cands)
    t = res["table"]
    assert t["pmid"].tolist() == [1, 9, 29, 30, 31, 27885969]
    assert row(t, 1)["source"] == "may_block" and row(t, 9)["source"] == "recovered"
    assert row(t, 9)["n_units"] == 1 and row(t, 9)["cohort_origin"] == "l1_addition"
    assert row(t, 31)["cohort_origin"] == "unparsed_dp" and not row(t, 31)["in_network_series"]
    assert row(t, 30)["in_publication_series"] and not row(t, 30)["preprint_duplicate"]
    assert res["counts"]["l1_additions"] == [9]
    assert res["counts"]["not_in_cohort"] == {"no_affiliation": 2}
    assert res["screen"]["answered_no_published_in_cohort"] == 1
    per = res["per_pmid"].set_index("pmid")
    assert per.loc["1", "retrievals"] == "may_block|recovered"
    other = cands.copy()
    other["published_pmid"] = "1"
    with pytest.raises(ValueError, match="screen's candidate pairs differ"):
        mod.build(files, "recovered", may, units, RULES, protocol, answered(cands), other)


def test_build_stops_when_the_string_counts_differ_from_publications_parquet(tmp_path):
    # may2026_string_count_mismatches was recorded but never stopped the build (it feeds s02).
    mod = load_script()
    files, may, units, protocol = _inputs(tmp_path)
    may.loc[0, "affiliation_raw"] = json.dumps(["A", "B"])
    cands = mod.screen(files, "recovered", may, RULES, protocol)["candidates"]
    with pytest.raises(ValueError, match="affiliation strings"):
        mod.build(files, "recovered", may, units, RULES, protocol, answered(cands), cands)


def test_screen_writes_only_the_candidates_then_the_build_needs_the_hand_check(tmp_path):
    # The first build wrote the final cohort table before the hand check, and write-once then
    # made the hand check impossible to apply.
    mod = load_script()
    files, may, units, protocol = _inputs(tmp_path)
    out, table_path = tmp_path / "out", tmp_path / "labels" / "cohort.parquet"
    args = (files, "recovered", may, RULES, protocol)

    with pytest.raises(SystemExit, match="Run --screen first"):
        mod.run_build(*args[:3], units, *args[3:], tmp_path / "x.csv", table_path, out, [])
    man = mod.run_screen(*args, out, [])
    written = sorted(p.name for p in out.iterdir())
    assert written == ["preprint_candidates.csv", "preprint_candidates_manifest.json"]
    assert not table_path.exists() and not table_path.parent.exists()
    assert man["complete"] and man["mode"] == "screen"
    assert {"numpy", "pyarrow", "pandas", "python"} <= set(man["versions"])
    with pytest.raises(SystemExit, match="write-once"):
        mod.run_screen(*args, out, [])

    with pytest.raises(SystemExit, match="--handcheck"):
        mod.run_build(*args[:3], units, *args[3:], None, table_path, out, [])
    assert not table_path.exists()

    cands = mod.read_handcheck(out / "preprint_candidates.csv")
    checked = tmp_path / "checked.csv"
    answered(cands, "maybe").to_csv(checked, index=False)
    with pytest.raises(ValueError, match="not yes or no"):
        mod.run_build(*args[:3], units, *args[3:], checked, table_path, out, [])
    assert not table_path.exists()

    hc = answered(cands, "Yes")
    hc["note"] = "same paper"
    hc.to_csv(checked, index=False)
    man = mod.run_build(*args[:3], units, *args[3:], checked, table_path, out, [checked])
    assert man["complete"] and man["mode"] == "build"
    assert {"numpy", "pyarrow"} <= set(man["versions"])
    t = pd.read_parquet(table_path)
    assert list(t.columns) == cv.COHORT_COLUMNS and row(t, 30)["preprint_duplicate"]
    dup = pd.read_csv(out / "preprint_duplicates.csv", dtype=str, keep_default_na=False)
    assert dup["duplicate_yes_no"].tolist() == ["yes"] and dup["note"].tolist() == ["same paper"]
    assert (out / "doi_duplicates.csv").exists() and (out / "manifest.json").exists()
    assert not [p for p in out.iterdir() if p.name.startswith(".l1_staging_")]
    with pytest.raises(SystemExit, match="write-once"):
        mod.run_build(*args[:3], units, *args[3:], checked, table_path, out, [])


def test_build_refuses_a_screen_file_edited_after_its_manifest(tmp_path):
    mod = load_script()
    files, may, units, protocol = _inputs(tmp_path)
    out, table_path = tmp_path / "out", tmp_path / "cohort.parquet"
    mod.run_screen(files, "recovered", may, RULES, protocol, out, [])
    cand = out / "preprint_candidates.csv"
    answered(mod.read_handcheck(cand)).to_csv(cand, index=False)  # the checker filled it in
    with pytest.raises(SystemExit, match="differs from the one its screen manifest records"):
        mod.run_build(files, "recovered", may, units, RULES, protocol, cand, table_path, out, [])


def test_a_failed_write_leaves_no_output_and_no_staging_folder(tmp_path):
    # Outputs were written one by one: a crash left a canonical table without a manifest.
    mod = load_script()
    a, b, man = (
        tmp_path / "data" / "a.parquet",
        tmp_path / "out" / "b.csv",
        tmp_path / "out" / "m.json",
    )

    def fail(_):
        raise RuntimeError("disk full")

    with pytest.raises(RuntimeError, match="disk full"):
        mod.write_atomically({a: lambda p: p.write_text("a"), b: fail}, man, {})
    assert not a.exists() and not b.exists() and not man.exists()
    assert not list((tmp_path / "data").iterdir()) and not list((tmp_path / "out").iterdir())

    written = mod.write_atomically({a: lambda p: p.write_text("a")}, man, {"x": 1})
    assert written["complete"] and json.loads(man.read_text())["complete"]
    assert written["outputs_sha256"] == {mod.rel(a): mod.sha(a)}
    with pytest.raises(SystemExit, match="write-once"):
        mod.write_atomically({a: lambda p: p.write_text("b")}, man, {})
    assert a.read_text() == "a"


def test_unparsed_dp_before_the_study_period_stays_out():
    # Review of 27 Nov 2026: PMID 3333623 has DP "1987-1988"; its first year is before 1988.
    by = {"1": rec(1), "9": rec(9, dp="1987-1988")}
    members, left = cv.cohort_members(by, ["1"], [], SCREEN, 2025, ["1", "9"])
    assert "9" not in members and left["9"] == "dated_before_1988"


def test_the_hand_check_status_is_one_shared_constant():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "a_run_v2_1", Path(__file__).resolve().parents[1] / "scripts/revision/a_run_v2_1.py"
    )
    drv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(drv)
    assert drv.HAND_CHECK_APPLIED == cv.HAND_CHECK_APPLIED
    src = (Path(__file__).resolve().parents[1] / "scripts/revision/l1_build_cohort.py").read_text()
    assert '"status": cv.HAND_CHECK_APPLIED' in src
