"""Domain-only analysis on the v2.1 labels: each test is built from the fault it guards against.
Synthetic tables only; nothing here reads the labeling run."""

import copy
import hashlib
import importlib.util
import io
import json
import math
import os
import shutil
import stat
import zipfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import networkx as nx
import numpy as np
import pandas as pd
import pytest
import yaml
from conftest import names_the_first_author
from scipy import stats

from ai_diabetology import analysis_v2_1 as a
from ai_diabetology.network_metrics import build_collaboration_graph, global_metrics

ROOT = Path(__file__).resolve().parents[1]
CFG = yaml.safe_load((ROOT / "config/analysis_v2_1.yaml").read_text())
L1_COLUMNS = a.l1_cohort_columns()
UNIT_FLAG = a.unit_table_flag(L1_COLUMNS) or "in_unit_table"


def settings(n_boot: int = 20) -> a.Settings:
    return replace(a.settings_from_protocol(CFG), n_boot=n_boot)


def _l1_defaults(row: dict, n_units: int) -> dict:
    """The columns the L1 builder adds (retraction notice, DOI duplicate, unit-table membership,
    and any other column cohort_v2 defines), filled with the values of an ordinary paper."""
    row.setdefault(a.RETRACTION_NOTICE, False)
    row.setdefault(a.DOI_DUPLICATE, None)
    row.setdefault(UNIT_FLAG, n_units > 0)
    for col in L1_COLUMNS:
        if col not in row:
            row[col] = False if col.startswith(("is_", "in_", "has_")) else None
    return row


def tables(pubs: list[dict]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Cohort, occurrences and labels from publications given as dicts: pmid, year, codes (one per
    unit), optional unit ids (to repeat a unit) and flags."""
    cohort, occ, labels = [], [], {}
    for p in pubs:
        ids = p.get("units") or [f"u{p['pmid']}_{i}" for i in range(len(p["codes"]))]
        for i, (u, code) in enumerate(zip(ids, p["codes"], strict=True)):
            occ.append(
                {
                    "pmid": str(p["pmid"]),
                    "publication_year": p["year"],
                    "string_id": f"s{p['pmid']}_{i}",
                    "source": "cohort_may2026",
                    "unit_id": u,
                }
            )
            labels[u] = code
        network = p.get("network", True)
        row = {
            "pmid": int(p["pmid"]),
            "year": int(p["year"]),
            "source": "cohort_may2026",
            "is_erratum": False,
            "is_preprint": False,
            "preprint_duplicate": False,
            "is_meeting_abstract": p.get("meeting", False),
            "is_retracted": p.get("retracted", False),
            "in_publication_series": True,
            "in_network_series": network,
            "n_raw_strings": p.get("raw", len(p["codes"])),
            "n_units": len(set(ids)),
        }
        cohort.append(_l1_defaults(row, len(set(ids))))
    lab = pd.DataFrame(
        {
            "unit_id": list(labels),
            "final_code": list(labels.values()),
            "status": "agreed",
            "code_1": list(labels.values()),
            "code_2": list(labels.values()),
        }
    )
    return pd.DataFrame(cohort), pd.DataFrame(occ), lab


def pub_table(pubs: list[dict], **kw) -> tuple[pd.DataFrame, pd.DataFrame]:
    cohort, occ, lab = tables(pubs)
    c = a.prepare_cohort(cohort, 2025)
    o = a.occurrence_table(occ, a.label_codes(lab), c)
    return a.publication_table(c, o, **kw), o


def random_pubs(seed: int = 1, per_year: int = 60, years: tuple = (2010, 2025)) -> list[dict]:
    rng = np.random.default_rng(seed)
    codes = [*a.DOMAINS, "V23", "UNRESOLVED"]
    probs = np.r_[np.full(22, 0.85 / 22), 0.12, 0.03]
    pubs, pmid = [], 1000
    for y in range(years[0], years[1] + 1):
        for _ in range(per_year + 5 * (y - 2010)):
            k = int(rng.integers(1, 11))
            pubs.append(
                {
                    "pmid": pmid,
                    "year": y,
                    "codes": list(rng.choice(codes, size=k, p=probs)),
                    "retracted": bool(rng.random() < 0.02),
                }
            )
            pmid += 1
    return pubs


# --------------------------------------------------------------------------------------
# Domains, units, size
# --------------------------------------------------------------------------------------


def test_v23_and_procedural_states_never_count_as_domains():
    pubs, _ = pub_table([{"pmid": 1, "year": 2020, "codes": ["V08", "V23", "UNRESOLVED"]}])
    r = pubs.iloc[0]
    assert r["span"] == 1
    assert (r["n_units"], r["n_domain_units"], r["n_v23_units"], r["n_procedural_units"]) == (
        3,
        1,
        1,
        1,
    )
    # UNCLASSIFIED (refused by the run guard) is not a domain either, if it ever reached a table.
    occ = pd.DataFrame(
        {
            "pmid": [2, 2, 2],
            "unit_id": ["x", "y", "z"],
            "code": ["V08", "UNCLASSIFIED", "V23"],
            "year": 2020,
            "in_network_series": True,
        }
    )
    cohort = pd.DataFrame(
        {"pmid": [2], "year": [2020], "in_network_series": [True], "is_retracted": [False]}
    )
    assert a.publication_table(cohort, occ).iloc[0]["span"] == 1


def test_a_unit_printed_twice_on_one_paper_counts_once_in_span_and_size():
    pubs, occ = pub_table(
        [{"pmid": 1, "year": 2020, "codes": ["V08", "V08", "V10"], "units": ["a", "a", "b"]}]
    )
    r = pubs.iloc[0]
    assert (r["n_units"], r["span"], r["size_stratum"]) == (2, 2, "2")
    assert len(occ) == 2


def test_size_strata_on_distinct_units():
    s = a.size_stratum(pd.Series([0, 1, 2, 3, 4, 5, 7, 8, 40]))
    assert list(s) == [None, None, "2", "3-4", "3-4", "5-7", "5-7", "8+", "8+"]


def test_groups_map_every_domain_exactly_once_and_obgyn_is_clinical():
    m = a.group_code_map(settings().groups)
    assert sorted(m) == list(a.DOMAINS)
    assert m["V10"] == "C"  # C31: OB/GYN moved from V07 to V10, group C
    with pytest.raises(a.GuardError):
        a.group_code_map({"A": ["V01"], "B": ["V01", *a.DOMAINS[1:]]})
    with pytest.raises(a.GuardError):
        a.group_code_map({"A": list(a.DOMAINS[:-1])})
    with pytest.raises(a.GuardError):
        a.group_code_map({"A": list(a.DOMAINS), "Z": ["V23"]})


def test_s09_and_s10_count_span_on_groups_and_merged_codes():
    spec = [{"pmid": 1, "year": 2020, "codes": ["V04", "V06", "V07", "V08"]}]
    plain, _ = pub_table(spec)
    groups, _ = pub_table(spec, code_map=a.group_code_map(settings().groups))
    merged, _ = pub_table(spec, code_map=a.merge_code_map(settings().merge))
    assert (plain.iloc[0]["span"], groups.iloc[0]["span"], merged.iloc[0]["span"]) == (4, 2, 2)


def test_s04_recomputes_size_and_eligibility_after_dropping_v23_units():
    spec = [
        {"pmid": 1, "year": 2020, "codes": ["V08", "V10", "V23"]},
        {"pmid": 2, "year": 2020, "codes": ["V08", "V23"]},
        {"pmid": 3, "year": 2020, "codes": ["V08", "UNRESOLVED", "V11"]},
    ]
    main, _ = pub_table(spec)
    s04, _ = pub_table(spec, drop_codes=settings().not_domains)
    assert list(main["size_stratum"]) == ["3-4", "2", "3-4"]
    assert list(s04["n_units"]) == [2, 1, 2]
    assert list(s04["size_stratum"]) == ["2", None, "2"]
    assert list(a.eligible(main, (2016, 2025))["pmid"]) == [1, 2, 3]
    assert list(a.eligible(s04, (2016, 2025))["pmid"]) == [1, 3]
    assert list(s04["span"]) == list(main["span"])


# --------------------------------------------------------------------------------------
# Guards
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "status,code,message",
    [
        # review: every case paired the status with UNCLASSIFIED, so the status branches could be
        # deleted with the suite green; each case now carries a valid code and its own message
        ("awaiting_adjudication", "V08", "has not finished"),
        ("unlabeled", "V08", "has not finished"),
        ("pending", "V08", "Unknown statuses"),
        ("agreed", "UNCLASSIFIED", "UNCLASSIFIED units"),
    ],
)
def test_run_guard_refuses_an_unfinished_run(status, code, message):
    lab = pd.DataFrame(
        {"unit_id": ["a", "b"], "final_code": ["V08", code], "status": ["agreed", status]}
    )
    with pytest.raises(a.GuardError, match=message):
        a.label_codes(lab)


def test_run_guard_refuses_unknown_codes_and_repeated_units():
    lab = pd.DataFrame({"unit_id": ["a", "a"], "final_code": ["V08", "V08"], "status": "agreed"})
    with pytest.raises(a.GuardError):
        a.check_run_finished(lab)
    lab = pd.DataFrame({"unit_id": ["a"], "final_code": ["Clinical"], "status": ["agreed"]})
    with pytest.raises(a.GuardError):
        a.check_run_finished(lab)


def _lock_and_manifest():
    h = {
        "protocol_v2_1.yaml": "p" * 64,
        "labeler_system_prompt": "l" * 64,
        "adjudicator_system_prompt": "j" * 64,
    }
    lock = {"hashes": h | {"units_table": "u" * 64, "gold_unit_ids": "g" * 64}}
    manifest = {"run": "full", "hashes": dict(h), "units_table_sha256": "u" * 64, "units": 3}
    return lock, manifest


def test_manifest_guard_refuses_a_hash_that_differs_from_the_lock():
    lock, manifest = _lock_and_manifest()
    assert a.check_manifest(manifest, lock, "protocol_v2_1.yaml", "u" * 64, 3) == []
    for key in ("protocol_v2_1.yaml", "labeler_system_prompt", "adjudicator_system_prompt"):
        bad = json.loads(json.dumps(manifest))
        bad["hashes"][key] = "x" * 64
        assert a.check_manifest(bad, lock, "protocol_v2_1.yaml")
    bad = dict(manifest, units_table_sha256="x" * 64)
    assert a.check_manifest(bad, lock, "protocol_v2_1.yaml")
    assert a.check_manifest(manifest, lock, "protocol_v2_1.yaml", units_sha256="x" * 64)
    assert a.check_manifest(manifest, lock, "protocol_v2_1.yaml", n_labels=4)


def test_audit_overrides_replace_only_the_audited_units():
    lab = pd.DataFrame(
        {"unit_id": ["a", "b", "c"], "final_code": ["V08", "V23", "V10"], "status": "adjudicated"}
    )
    codes = a.label_codes(lab, pd.DataFrame({"unit_id": ["b"], "code": ["V12"]}))
    assert codes.to_dict() == {"a": "V08", "b": "V12", "c": "V10"}
    with pytest.raises(a.GuardError):
        a.label_codes(lab, pd.DataFrame({"unit_id": ["zz"], "code": ["V12"]}))
    with pytest.raises(a.GuardError):
        a.label_codes(lab, pd.DataFrame({"unit_id": ["a"], "code": ["UNCLASSIFIED"]}))
    with pytest.raises(a.GuardError):
        a.label_codes(lab, pd.DataFrame({"unit_id": ["a", "a"], "code": ["V12", "V13"]}))


def test_an_override_on_a_unit_that_was_not_adjudicated_is_refused():
    # review: an overrides file carrying a hand correction to an agreed unit was applied silently
    lab = pd.DataFrame(
        {
            "unit_id": ["a", "b", "c"],
            "final_code": ["V08", "V23", "UNRESOLVED"],
            "status": ["agreed", "adjudicated", "unresolved"],
        }
    )
    assert a.label_codes(lab, pd.DataFrame({"unit_id": ["b"], "code": ["V12"]}))["b"] == "V12"
    for unit in ("a", "c"):
        with pytest.raises(a.GuardError, match="not adjudicated"):
            a.label_codes(lab, pd.DataFrame({"unit_id": [unit], "code": ["V12"]}))


def test_a_unit_on_a_cohort_paper_without_a_label_stops_the_analysis():
    cohort, occ, lab = tables([{"pmid": 1, "year": 2020, "codes": ["V08", "V10"]}])
    c = a.prepare_cohort(cohort, 2025)
    with pytest.raises(a.GuardError):
        a.occurrence_table(occ, a.label_codes(lab.iloc[:1]), c)


# --------------------------------------------------------------------------------------
# Series and windows
# --------------------------------------------------------------------------------------


def test_non_network_series_publications_never_enter_a5_or_a6():
    base = random_pubs(seed=3, years=(2016, 2025))
    extra = [
        {
            "pmid": 9_000_000 + i,
            "year": 2016 + i % 10,
            "codes": list(a.DOMAINS[:9]),
            "network": False,
        }
        for i in range(30)
    ]
    s = settings(n_boot=10)
    p1, o1 = pub_table(base)
    p2, o2 = pub_table(base + extra)
    r1 = a.interdisciplinarity(p1, o1, s, s.primary)
    r2 = a.interdisciplinarity(p2, o2, s, s.primary)
    assert not a.eligible(p2, s.primary)["pmid"].ge(9_000_000).any()
    for name in (
        "span_by_year.csv",
        "strata_share_by_year.csv",
        "standardized_by_year.csv",
        "logit_units_only_coefs.csv",
        "state_shares_by_year.csv",
    ):
        pd.testing.assert_frame_equal(r1[name], r2[name])
    assert r1["trend.json"] == r2["trend.json"]


def test_meeting_abstracts_and_large_records_leave_s02():
    s = settings()
    spec = [
        {"pmid": s.large_record_pmids[0], "year": 2020, "codes": ["V08", "V10", "V11"], "raw": 60},
        {"pmid": 5, "year": 2020, "codes": ["V08", "V10"]},
    ]
    pubs, _ = pub_table(spec)
    kept = pubs.loc[~pubs["pmid"].isin(set(s.large_record_pmids) | set(s.meeting_abstract_pmids))]
    assert list(kept["pmid"]) == [5]
    check = a.large_record_check(pubs, s)
    row = check.set_index("pmid").loc[s.large_record_pmids[0]]
    assert row["listed_large_record"] and row["at_or_over_threshold"]


# --------------------------------------------------------------------------------------
# Models and intervals
# --------------------------------------------------------------------------------------


def test_growth_fit_recovers_a_known_rate():
    years = range(2016, 2026)
    exact = pd.Series({y: 400 * 1.25 ** (y - 2016) for y in years})
    g = a.growth_fit(exact, (2016, 2025))
    assert g["annual_growth"] == pytest.approx(0.25, abs=1e-9)
    assert g["doubling_years"] == pytest.approx(np.log(2) / np.log(1.25))
    rng = np.random.default_rng(0)
    noisy = exact * np.exp(rng.normal(0, 0.05, len(exact)))
    g = a.growth_fit(noisy, (2016, 2025))
    assert g["annual_growth_ci_low"] < 0.25 < g["annual_growth_ci_high"]
    assert g["df"] == 8


def _cells_frame(spec: dict[int, dict[str, tuple[int, int]]]) -> pd.DataFrame:
    """Eligible papers from {year: {stratum: (n, k)}}."""
    rows = []
    for y, strata in spec.items():
        for s, (n, k) in strata.items():
            rows += [{"year": y, "size_stratum": s, "span_ge_3": i < k} for i in range(n)]
    return pd.DataFrame(rows)


def test_standardization_is_flat_when_the_outcome_depends_only_on_size():
    # P(span >= 3) is 0 with two units (structurally), 0.1, 0.3 and 0.6 in the larger strata;
    # the size mix grows each year, so the crude share rises while the standardized one is flat.
    p = {"3-4": 0.1, "5-7": 0.3, "8+": 0.6}
    spec = {}
    for t, y in enumerate(range(2016, 2021)):
        n = {"2": 50, "3-4": 60 - 10 * t, "5-7": 30, "8+": 10 + 10 * t}
        spec[y] = {s: (n[s], round(n[s] * p.get(s, 0.0))) for s in n}
    elig = _cells_frame(spec)
    ref = a.reference_distribution(elig)
    res = a.fit_size_model(elig, (2016, 2020), ref, n_boot=50, seed=1)
    std = res["standardized"]
    expected = sum(ref[s] * p.get(s, 0.0) for s in a.STRATA)
    assert std["standardized_span_ge_3"].to_numpy() == pytest.approx(expected, abs=1e-5)
    assert std["crude_share_span_ge_3"].is_monotonic_increasing
    trend = res["trend"]
    assert trend["structural_zero_strata"] == ["2"]
    assert trend["year_linear_log_odds"] == pytest.approx(0.0, abs=1e-5)
    assert trend["standardized_diff_last_minus_first"] == pytest.approx(0.0, abs=1e-5)
    coefs = res["coefs"].set_index(["model", "term"])["log_odds"]
    logit = lambda q: np.log(q / (1 - q))  # noqa: E731
    assert coefs["categorical_year", "stratum[8+]"] == pytest.approx(
        logit(0.6) - logit(0.1), abs=1e-4
    )
    assert coefs["categorical_year", "year[2020]"] == pytest.approx(0.0, abs=1e-5)


def test_trend_model_recovers_a_known_year_effect():
    beta = 0.2
    spec = {}
    for y in range(2016, 2026):
        q = 1 / (1 + np.exp(-(-1.0 + beta * (y - 2020.5))))
        spec[y] = {
            "3-4": (1000, round(1000 * q)),
            "8+": (1000, round(1000 * 1 / (1 + np.exp(-(0.5 + beta * (y - 2020.5)))))),
        }
    elig = _cells_frame(spec)
    res = a.fit_size_model(elig, (2016, 2025), a.reference_distribution(elig), n_boot=30, seed=2)
    t = res["trend"]
    assert t["year_linear_log_odds"] == pytest.approx(beta, abs=0.01)
    assert t["year_linear_boot_lo"] < beta < t["year_linear_boot_hi"]
    assert t["standardized_diff_boot_lo"] > 0


def test_bootstrap_is_reproducible_from_the_seed():
    elig = _cells_frame({y: {"3-4": (40, 5 + y % 3), "8+": (20, 9)} for y in range(2016, 2021)})
    ref = a.reference_distribution(elig)
    r1 = a.fit_size_model(elig, (2016, 2020), ref, n_boot=25, seed=7)
    r2 = a.fit_size_model(elig, (2016, 2020), ref, n_boot=25, seed=7)
    pd.testing.assert_frame_equal(r1["standardized"], r2["standardized"])


def test_material_change_rule():
    assert not a.material_change((0.1, 0.05, 0.2), (0.12, 0.01, 0.3))["material"]
    r = a.material_change((0.1, 0.05, 0.2), (-0.1, -0.2, -0.05))
    assert r["direction_changed"] and r["material"]
    r = a.material_change((0.1, 0.05, 0.2), (0.1, -0.01, 0.2))
    assert r["material"] and r["null_exclusion_changed"] and not r["direction_changed"]


def test_material_change_needs_a_ci_excluding_null_for_a_sign_change():
    # protocol (27 Nov): a sign flip with both CIs covering 0 is noise, not a material change
    r = a.material_change((0.05, -0.1, 0.2), (-0.05, -0.2, 0.1))
    assert r["material"] is False and r["direction_changed"] is False
    assert r["reason"].startswith("sign changed")


def test_material_change_not_estimable_and_zero_has_no_direction():
    # review: np.sign(nan) != np.sign(nan) flagged a quantity estimable in neither run as material
    nan = float("nan")
    for main, sens in (
        ((nan, nan, nan), (nan, nan, nan)),
        ((0.1, 0.05, 0.2), (nan, -0.1, 0.1)),
        ((0.1, 0.05, 0.2), (0.1, float("inf"), 0.2)),
    ):
        r = a.material_change(main, sens)
        assert r["material"] is None and r["reason"] == "not estimable"
    # 0 against 1e-9 is not a change of direction
    r = a.material_change((0.0, -0.1, 0.1), (1e-9, -0.1, 0.1))
    assert r["material"] is False and r["direction_changed"] is False
    # 0 against a negative estimate whose CI excludes 0: material through the CI, not direction
    r = a.material_change((0.0, -0.1, 0.1), (-0.1, -0.2, -0.05))
    assert r["material"] is True and r["direction_changed"] is False
    assert r["reason"] == "null exclusion changed"


def test_domain_pairs_count_each_paper_once_per_pair():
    pubs, occ = pub_table(
        [
            {"pmid": 1, "year": 2020, "codes": ["V08", "V08", "V10", "V23"]},
            {"pmid": 2, "year": 2020, "codes": ["V08", "V10", "V11"]},
            {"pmid": 3, "year": 2020, "codes": ["V08", "V23"]},
        ]
    )
    periods = pd.DataFrame([{"period": "2020", "start_year": 2020, "end_year": 2020}])
    res = a.domain_pairs(occ, a.eligible(pubs, (2016, 2025)), periods)
    pairs = res["pair_counts_by_window.csv"].set_index(["domain_a", "domain_b"])
    assert pairs.loc[("V08", "V10"), "n_papers_pair"] == 2
    assert pairs.loc[("V10", "V11"), "n_papers_pair"] == 1
    assert pairs.loc[("V08", "V10"), "n_papers_a"] == 3
    assert len(pairs) == 22 * 21 // 2
    triples = res["triples_by_window.csv"].set_index(["domain_a", "domain_b", "domain_c"])
    assert len(triples) == 22 * 21 * 20 // 6
    assert triples.loc[("V08", "V10", "V11"), "n_papers_triple"] == 1
    assert triples["n_papers_triple"].sum() == 1
    assert (triples["n_papers_span_ge_3"] == 1).all()
    prof = res["partner_profiles_by_window.csv"].set_index(["domain", "partner"])
    assert prof.loc[("V08", "V10"), "share"] == 1.0  # both multi-domain V08 papers hold V10
    assert prof.loc[("V08", "V11"), "share"] == 0.5


def test_domain_composition_keeps_v23_and_procedural_apart():
    pubs, occ = pub_table(
        [
            {"pmid": 1, "year": 2020, "codes": ["V23", "UNRESOLVED"]},
            {"pmid": 2, "year": 2020, "codes": ["V08", "V23"], "units": ["a", "b"]},
            {"pmid": 3, "year": 2020, "codes": ["V08"], "units": ["a"]},
        ]
    )
    res = a.domain_composition(occ, pubs, settings())
    miss = res["missingness_by_year.csv"].set_index("year").loc["2020"]
    assert miss["share_v23_unique_units"] == pytest.approx(2 / 4)
    assert miss["share_procedural_unique_units"] == pytest.approx(1 / 4)
    assert miss["share_v23_occurrences"] == pytest.approx(2 / 5)
    assert miss["n_no_domain_unit"] == 1
    share = res["pub_share_by_code_year.csv"].set_index(["year", "code"])
    assert share.loc[("2020", "V08"), "n_with_code"] == 2


# --------------------------------------------------------------------------------------
# Cohort and occurrences: the pair L1 built
# --------------------------------------------------------------------------------------


def test_an_occurrence_pmid_missing_from_the_cohort_stops_the_analysis():
    # review: occurrences of PMIDs outside the cohort were dropped silently (a mismatched pair of
    # inputs, e.g. an L2 re-run after L1, showed up only as a summary count)
    cohort, occ, lab = tables(
        [
            {"pmid": 1, "year": 2020, "codes": ["V08", "V10"]},
            {"pmid": 2, "year": 2020, "codes": ["V08", "V11"]},
        ]
    )
    c = a.prepare_cohort(cohort.loc[cohort["pmid"] == 1], 2025)
    with pytest.raises(a.GuardError, match="not in the cohort"):
        a.occurrence_table(occ, a.label_codes(lab), c)


def test_cohort_n_units_must_equal_the_recomputed_size():
    # review: the cohort's n_units (L1) was never compared with the size recomputed here
    spec = [
        {"pmid": 1, "year": 2020, "codes": ["V08", "V10", "V08"], "units": ["a", "b", "a"]},
        {"pmid": 2, "year": 2020, "codes": []},  # in the cohort, not in the unit table
    ]
    cohort, occ, lab = tables(spec)
    c = a.prepare_cohort(cohort, 2025)
    assert len(a.occurrence_table(occ, a.label_codes(lab), c)) == 2
    for pmid, n in ((1, 3), (2, 1)):
        bad = cohort.copy()
        bad.loc[bad["pmid"] == pmid, "n_units"] = n
        with pytest.raises(a.GuardError, match="n_units"):
            a.occurrence_table(occ, a.label_codes(lab), a.prepare_cohort(bad, 2025))


def test_the_unit_table_flag_must_mark_exactly_the_pmids_with_occurrences():
    cohort, occ, lab = tables(
        [{"pmid": 1, "year": 2020, "codes": ["V08", "V10"]}, {"pmid": 2, "year": 2020, "codes": []}]
    )
    bad = cohort.copy()
    bad[UNIT_FLAG] = [False, False]
    with pytest.raises(a.GuardError, match="flag"):
        a.occurrence_table(occ, a.label_codes(lab), a.prepare_cohort(bad, 2025))


def test_cohort_loader_requires_the_l1_columns_and_the_exclusion_rules():
    cohort, _, _ = tables([{"pmid": 1, "year": 2020, "codes": ["V08", "V10"]}])
    for col in {*a.COHORT_COLUMNS, *L1_COLUMNS}:
        with pytest.raises(a.GuardError, match="lacks"):
            a.prepare_cohort(cohort.drop(columns=[col]), 2025)
    notice = cohort.assign(**{a.RETRACTION_NOTICE: True})
    with pytest.raises(a.GuardError, match="Retraction notices"):
        a.prepare_cohort(notice, 2025)
    # out of both series, a notice is accepted
    out = notice.assign(in_publication_series=False, in_network_series=False)
    assert len(a.prepare_cohort(out, 2025)) == 1
    dup = cohort.assign(**{a.DOI_DUPLICATE: "17608612"})
    with pytest.raises(a.GuardError, match="DOI duplicates"):
        a.prepare_cohort(dup, 2025)
    with pytest.raises(a.GuardError, match="after 2025"):
        a.prepare_cohort(cohort.assign(year=2026), 2025)


# --------------------------------------------------------------------------------------
# The protocol's settings
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path,value",
    [
        (("domain_mixing", "permutation", "status"), "proposed"),
        (("domain_mixing", "permutation", "primary"), "unit_level"),
        (("domain_mixing", "permutation", "unit_level", "unit"), "unit (all codes)"),
        (("domain_mixing", "permutation", "paper_level", "stratify_by"), "year"),
        (("domain_mixing", "permutation", "paper_level", "n_permutations"), 0),
        (("domain_mixing", "permutation", "paper_level", "n_permutations"), "1000"),
        (("domain_mixing", "permutation", "paper_level", "n_permutations"), True),
        (("domain_mixing", "permutation", "paper_level", "seed"), -1),
        (("domain_mixing", "permutation", "unit_level", "seed"), 1.5),
        (("domain_mixing", "permutation", "alpha"), 0.05),
        (("size_adjustment", "model", "institutions_term"), "included"),
        (("units", "large_record_basis"), "distinct_units"),
        (("cohort", "retracted"), "exclude"),
        (("uncertainty", "growth"), "Poisson regression"),
        (("size_adjustment", "structural_zero_stratum"), "3-4"),
        (("sensitivity", "material_change", "sign_change_needs_a_ci_excluding_null"), False),
        (("domain_mixing", "descriptive"), ["pair counts by window"]),
        (("cohort", "retraction_notices"), "keep_flagged"),
    ],
)
def test_settings_refuse_protocol_choices_that_are_not_built(path, value):
    # review: permutation status, institutions term, large-record basis, the retracted rule and
    # the growth method were never read, so a decided D8 would still be stamped "D8 open"
    cfg = copy.deepcopy(CFG)
    node = cfg
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(a.GuardError):
        a.settings_from_protocol(cfg)


def test_settings_read_the_protocol_values():
    s = a.settings_from_protocol(CFG)
    assert s.structural_zero_stratum == CFG["size_adjustment"]["structural_zero_stratum"] == "2"
    assert s.permutation_status == CFG["domain_mixing"]["permutation"]["status"]
    # the seed the analysis manifest records is the primary (paper-level) reference's
    assert s.permutation_seed == CFG["domain_mixing"]["permutation"]["paper_level"]["seed"]
    assert s.institutions_term == CFG["size_adjustment"]["model"]["institutions_term"]
    assert s.large_record_basis == CFG["units"]["large_record_basis"]
    assert s.retracted_rule == CFG["cohort"]["retracted"]
    assert s.growth_method == CFG["uncertainty"]["growth"]


PERM = ("domain_mixing", "permutation")


def _perm_cfg(edit) -> dict:
    cfg = copy.deepcopy(CFG)
    edit(cfg["domain_mixing"]["permutation"])
    return cfg


def test_a_decided_d8_is_read_with_the_paper_level_reference_primary():
    # 27 Nov 2026, deviation D8-1: the paper-level curveball is the main test, the unit-level
    # shuffle (decided first) a secondary reference; both are read exactly.
    perm = CFG["domain_mixing"]["permutation"]
    assert perm["status"] == "decided" and perm["primary"] == "paper_level"
    s = a.settings_from_protocol(CFG)
    pl, ul = perm["paper_level"], perm["unit_level"]
    assert s.permutation_status == "decided" and s.permutation_primary == "paper_level"
    assert (
        (
            s.paper_level_n_permutations,
            s.paper_level_seed,
            s.paper_level_burn_in_trades_per_row,
            s.paper_level_thin_trades_per_row,
            s.paper_level_stratify_by,
            s.paper_level_pooled_window,
        )
        == (
            pl["n_permutations"],
            pl["seed"],
            pl["burn_in_trades_per_row"],
            pl["thin_trades_per_row"],
            pl["stratify_by"],
            pl["pooled_window"],
        )
        == (1000, 20261212, 20, 5, "window", "one_stratum")
    )
    assert (
        s.unit_level_role,
        s.unit_level_unit,
        s.unit_level_n_permutations,
        s.unit_level_seed,
        s.unit_level_stratify_by,
        s.unit_level_pooled_window,
    ) == (ul["role"], ul["unit"], 1000, 20261211, "window", "one_stratum")
    assert ul["unit"] == a.PERMUTATION_UNIT and ul["role"] == "secondary"
    assert set(pl) == set(a.PAPER_LEVEL_KEYS) and set(ul) == set(a.UNIT_LEVEL_KEYS)
    assert s.permutation_seed == s.paper_level_seed
    # the analysis manifest writes the settings as JSON: plain values only
    json.dumps({k: v for k, v in s.__dict__.items() if "level" in k or "permutation" in k})


def test_an_open_d8_is_read_without_permutation_settings():
    # The interim and audited runs were made under status open with only a seed reserved.
    cfg = copy.deepcopy(CFG)
    cfg["domain_mixing"]["permutation"] = {"status": "open", "seed": 20261211}
    s = a.settings_from_protocol(cfg)
    assert s.permutation_status == "open" and s.permutation_seed == 20261211
    assert s.permutation_primary is None
    fields = [f for f in s.__dict__ if f.startswith(("paper_level_", "unit_level_"))]
    assert len(fields) == 12 and all(getattr(s, f) is None for f in fields)


@pytest.mark.parametrize(
    "extra",
    [
        {"n_permutations": "abc"},
        {"unit": "anything"},
        {"stratify_by": "year"},
        {"n_permutations": 1000},
        {"pooled_window": "one_stratum"},
        {"primary": "paper_level"},
        {"paper_level": {"seed": 1}},
    ],
)
def test_an_open_d8_with_settings_it_would_drop_unchecked_is_refused(extra):
    # review: under 'open' any unit, stratum or number (even 'abc') was accepted and dropped
    cfg = copy.deepcopy(CFG)
    cfg["domain_mixing"]["permutation"] = {"status": "open", "seed": 20261211} | extra
    with pytest.raises(a.GuardError, match="open permutation takes only"):
        a.settings_from_protocol(cfg)


def test_the_earlier_unit_level_only_block_is_refused():
    # D8 as first decided (11:25 CST, commit a2db6bd): the unit-level permutation as the only
    # test. D8-1 replaced it as the main test because it measured clustering; that block must
    # no longer run.
    cfg = copy.deepcopy(CFG)
    cfg["domain_mixing"]["permutation"] = {
        "status": "decided",
        "unit": a.PERMUTATION_UNIT,
        "stratify_by": "window",
        "n_permutations": 1000,
        "seed": 20261211,
    }
    with pytest.raises(a.GuardError, match="must have exactly"):
        a.settings_from_protocol(cfg)


def _set(path: tuple, value):
    def edit(block):
        node = block
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value

    return edit


def _drop(path: tuple):
    def edit(block):
        node = block
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]

    return edit


MALFORMED = [
    # the status and the primary reference
    ("status", _set(("status",), "proposed"), "status"),
    ("status none", _set(("status",), None), "status"),
    ("primary unit", _set(("primary",), "unit_level"), "primary reference"),
    ("primary list", _set(("primary",), ["paper_level"]), "primary reference"),
    ("extra key", _set(("alpha",), 0.05), "unknown"),
    # the paper-level block's numbers: strict integers with their minimum
    *(
        (f"paper {key} {value!r}", _set(("paper_level", key), value), key)
        for key in ("burn_in_trades_per_row", "thin_trades_per_row", "n_permutations")
        for value in (0, -1, "20", 20.0, True, None)
    ),
    *(
        (f"paper seed {value!r}", _set(("paper_level", "seed"), value), "seed")
        for value in (-1, 1.5, "20261212", True, None)
    ),
    # the paper-level block's texts
    ("paper stratify", _set(("paper_level", "stratify_by"), "year"), "stratify_by"),
    ("paper pooled", _set(("paper_level", "pooled_window"), "by_period"), "pooled_window"),
    ("paper pooled none", _set(("paper_level", "pooled_window"), None), "pooled_window"),
    ("paper chain", _set(("paper_level", "chain"), "one chain for all windows"), "chain"),
    (
        "paper algorithm",
        _set(("paper_level", "algorithm"), "swap (Gotelli 2000): checkerboard swaps"),
        "algorithm",
    ),
    (
        "paper matrix",
        _set(
            ("paper_level", "matrix"),
            CFG["domain_mixing"]["permutation"]["paper_level"]["matrix"].replace(
                "at least two distinct units", "at least one unit"
            ),
        ),
        "matrix",
    ),
    (
        "paper preserves",
        _set(("paper_level", "preserves"), ["row sums (each publication's span)"]),
        "preserves",
    ),
    (
        "paper statistics",
        _set(
            ("paper_level", "statistics"),
            CFG["domain_mixing"]["permutation"]["paper_level"]["statistics"].replace(
                "2.5th and 97.5th", "5th and 95th"
            ),
        ),
        "statistics",
    ),
    (
        "paper mixing check",
        _set(
            ("paper_level", "mixing_check"),
            CFG["domain_mixing"]["permutation"]["paper_level"]["mixing_check"].replace(
                "at least 10", "at least 5"
            ),
        ),
        "mixing_check",
    ),
    ("paper extra key", _set(("paper_level", "alpha"), 0.05), "unknown"),
    ("paper not a block", _set(("paper_level",), "curveball"), "paper_level block"),
    # the unit-level block
    ("unit role", _set(("unit_level", "role"), "primary"), "role"),
    ("unit unit", _set(("unit_level", "unit"), "unit (all codes)"), "unit"),
    ("unit stratify", _set(("unit_level", "stratify_by"), "year"), "stratify_by"),
    ("unit pooled", _set(("unit_level", "pooled_window"), "by_period"), "pooled_window"),
    ("unit n 0", _set(("unit_level", "n_permutations"), 0), "n_permutations"),
    ("unit n text", _set(("unit_level", "n_permutations"), "1000"), "n_permutations"),
    ("unit n bool", _set(("unit_level", "n_permutations"), True), "n_permutations"),
    ("unit seed", _set(("unit_level", "seed"), -1), "seed"),
    ("unit seed float", _set(("unit_level", "seed"), 1.5), "seed"),
    ("unit extra key", _set(("unit_level", "alpha"), 0.05), "unknown"),
    ("unit not a block", _set(("unit_level",), None), "unit_level block"),
    # the two texts
    *(
        (f"{key} {value!r}", _set((key,), value), key)
        for key in ("within_between_institutions_reference", "deviation_d8_1")
        for value in ("", "   ", None, 5, ["text"])
    ),
    # every key missing, one at a time
    *(
        (f"missing {key}", _drop((key,)), "missing")
        for key in a.PERMUTATION_KEYS
        if key != "status"
    ),
    *(
        (f"missing paper {key}", _drop(("paper_level", key)), "missing")
        for key in a.PAPER_LEVEL_KEYS
    ),
    *((f"missing unit {key}", _drop(("unit_level", key)), "missing") for key in a.UNIT_LEVEL_KEYS),
]


@pytest.mark.parametrize("name,edit,message", MALFORMED, ids=[m[0] for m in MALFORMED])
def test_every_malformed_permutation_block_is_refused_by_name(name, edit, message):
    # D8-1: anything the paper-level and unit-level references do not implement stops the
    # analysis, with a GuardError naming it
    with pytest.raises(a.GuardError, match=message):
        a.settings_from_protocol(_perm_cfg(edit))


@pytest.mark.parametrize("block", ["decided", None, ["status", "decided"], 5, 20261212])
def test_a_permutation_block_that_is_not_a_mapping_is_refused_by_name(block):
    # review: a text, null or list block stopped with an AttributeError, not a GuardError
    cfg = copy.deepcopy(CFG)
    cfg["domain_mixing"]["permutation"] = block
    with pytest.raises(a.GuardError, match="domain_mixing.permutation must be a mapping"):
        a.settings_from_protocol(cfg)
    with pytest.raises(a.GuardError, match="must be a mapping"):
        a.permutation_settings(block)


def test_a_protocol_without_the_permutation_block_is_refused_by_name():
    # review: deleting the block stopped with a bare KeyError
    cfg = copy.deepcopy(CFG)
    del cfg["domain_mixing"]["permutation"]
    with pytest.raises(a.GuardError, match="no domain_mixing.permutation block"):
        a.settings_from_protocol(cfg)


def test_decided_texts_are_compared_with_whitespace_collapsed():
    # a re-flowed YAML text is the same text; one changed word is not
    def reflow(block):
        for key in ("matrix", "algorithm", "statistics"):
            block["paper_level"][key] = "\n  ".join(block["paper_level"][key].split(" "))

    s = a.settings_from_protocol(_perm_cfg(reflow))
    assert s.permutation_primary == "paper_level"
    with pytest.raises(a.GuardError, match="algorithm"):
        a.settings_from_protocol(
            _perm_cfg(
                _set(
                    ("paper_level", "algorithm"),
                    CFG["domain_mixing"]["permutation"]["paper_level"]["algorithm"].replace(
                        "uniformly", "approximately"
                    ),
                )
            )
        )


def test_a_paper_in_the_structural_zero_stratum_with_span_3_stops_the_fit():
    elig = _cells_frame({2016: {"2": (5, 0), "3-4": (40, 8)}, 2017: {"2": (5, 0), "3-4": (40, 9)}})
    elig.loc[0, "span_ge_3"] = True
    assert elig.loc[0, "size_stratum"] == "2"
    with pytest.raises(a.GuardError, match="structural zero"):
        a.fit_size_model(elig, (2016, 2017), a.reference_distribution(elig), 5, 1)


# --------------------------------------------------------------------------------------
# Intervals and denominators, pinned to exact values
# --------------------------------------------------------------------------------------


def test_wilson_matches_the_published_interval_and_is_clipped():
    # review: Wilson replaced by p +/- 0.01 passed every test
    lo, hi = a.wilson_clipped(5, 20)
    assert (lo, hi) == pytest.approx((0.11186, 0.46871), abs=1e-4)
    assert a.wilson_clipped(0, 10)[0] == 0.0
    assert a.wilson_clipped(10, 10)[1] == 1.0
    row = a._with_wilson(0, 10, "x", (200, 1))
    assert row["x_lo"] == 0.0 and row["x_boot_lo"] == 0.0 and row["x_boot_hi"] == 0.0


def test_proportion_bootstrap_is_a_95_percent_interval():
    # a 50% interval ([25, 75]) is a third as wide as the analytic 95% width
    k, n = 300, 1000
    lo, hi = a.bootstrap_proportion(k, n, (4000, 20261210))
    analytic = 2 * 1.959964 * np.sqrt(0.3 * 0.7 / n)
    assert hi - lo == pytest.approx(analytic, rel=0.1)
    assert lo < 0.3 < hi
    assert a.bootstrap_proportion(k, n, (500, 3)) == a.bootstrap_proportion(k, n, (500, 3))


def test_growth_fit_matches_linregress_and_the_t_quantile():
    # review: setting the t critical value to 1.0 passed (the test only checked coverage)
    rng = np.random.default_rng(4)
    years = list(range(2016, 2026))
    counts = pd.Series({y: 400 * 1.2 ** (y - 2016) * np.exp(rng.normal(0, 0.1)) for y in years})
    g = a.growth_fit(counts, (2016, 2025))
    ref = stats.linregress(np.arange(10), np.log(counts.to_numpy()))
    assert g["slope_log"] == pytest.approx(ref.slope)
    assert g["slope_se"] == pytest.approx(ref.stderr)
    assert g["t_critical"] == pytest.approx(stats.t.ppf(0.975, 8))
    lo = ref.slope - stats.t.ppf(0.975, 8) * ref.stderr
    assert g["annual_growth_ci_low"] == pytest.approx(np.exp(lo) - 1)


def test_a6_bootstrap_interval_is_95_percent_wide():
    # review: percentiles [25, 75] instead of [2.5, 97.5] passed. Saturated design: one live
    # stratum, so the standardized probability is ref("3-4") x the year's share; its 95% width is
    # 2 x 1.96 x ref x sqrt(p(1 - p) / n)
    elig = _cells_frame(
        {2016: {"2": (200, 0), "3-4": (2000, 600)}, 2017: {"2": (200, 0), "3-4": (2000, 600)}}
    )
    ref = a.reference_distribution(elig)
    res = a.fit_size_model(elig, (2016, 2017), ref, n_boot=400, seed=11)
    row = res["standardized"].iloc[0]
    assert row["standardized_span_ge_3"] == pytest.approx(ref["3-4"] * 0.3, abs=1e-6)
    width = 2 * 1.959964 * ref["3-4"] * np.sqrt(0.3 * 0.7 / 2000)
    assert row["boot_hi"] - row["boot_lo"] == pytest.approx(width, rel=0.15)


def test_coverage_and_publication_share_denominators():
    # review: the coverage base counting non-network papers, or the domain-composition base
    # counting non-network and zero-unit papers, passed every test
    spec = [
        {"pmid": 1, "year": 2020, "codes": ["V08", "V10"]},
        {"pmid": 2, "year": 2020, "codes": ["V08", "V11", "V12"]},
        {"pmid": 3, "year": 2020, "codes": ["V08", "V23"]},
        {"pmid": 4, "year": 2020, "codes": ["V13"]},
        {"pmid": 5, "year": 2020, "codes": []},  # network series, no unit
        {"pmid": 6, "year": 2020, "codes": ["V08", "V09", "V10"], "network": False},
        {"pmid": 7, "year": 2020, "codes": ["V08", "V09"], "network": False},
    ]
    pubs, occ = pub_table(spec)
    cov = a.eligibility_coverage(pubs, (2020, 2020), ("at_least_2_units", "all"), (50, 1))
    cov = cov.set_index(["rule", "year"])
    assert cov.loc[("at_least_2_units", "2020"), "network_series"] == 5
    assert cov.loc[("at_least_2_units", "2020"), "n_eligible"] == 3
    assert cov.loc[("at_least_2_units", "2020"), "coverage"] == pytest.approx(3 / 5)
    assert cov.loc[("all", "2020"), "n_eligible"] == 5
    comp = a.domain_composition(occ, pubs, settings())
    share = comp["pub_share_by_code_year.csv"].set_index(["year", "code"])
    assert share.loc[("2020", "V08"), "publications"] == 4  # network papers with a unit
    assert share.loc[("2020", "V08"), "share_with_code"] == pytest.approx(3 / 4)


# --------------------------------------------------------------------------------------
# run_all wires each sensitivity to its own table
# --------------------------------------------------------------------------------------


def _expected_pooled(spec, window, exclude=lambda p: False, drop=(), cmap=None):
    """Pooled eligible count and span shares, computed here from the specification alone."""
    n = k2 = k3 = 0
    for p in spec:
        if exclude(p) or not p.get("network", True) or not window[0] <= p["year"] <= window[1]:
            continue
        ids = p.get("units") or [f"u{p['pmid']}_{i}" for i in range(len(p["codes"]))]
        units = {u: c for u, c in zip(ids, p["codes"], strict=True) if c not in drop}
        if len(units) < 2:
            continue
        doms = {(cmap or {}).get(c, c) for c in units.values() if c in a.DOMAINS}
        n += 1
        k2 += len(doms) >= 2
        k3 += len(doms) >= 3
    return n, k2 / n, k3 / n


def test_run_all_wires_each_sensitivity_to_its_own_table():
    # review: s02 on the unfiltered table, s11 keeping retracted papers, s04 without drop_codes
    # and s10 on the group map each passed the full suite
    s = settings(n_boot=5)
    spec = random_pubs(seed=12, per_year=50, years=(2016, 2025))
    spec += [
        {"pmid": s.large_record_pmids[0], "year": 2020, "codes": ["V01", "V02", "V03"], "raw": 60},
        {"pmid": 9_000_001, "year": 2021, "codes": ["V05", "V08", "V09"], "retracted": True},
        {"pmid": 9_000_002, "year": 2022, "codes": ["V08", "V23", "V23", "V23"]},
        {"pmid": 9_000_003, "year": 2023, "codes": ["V04", "V06", "V07"]},
    ]
    cohort, occ, lab = tables(spec)
    out, _ = a.run_all(cohort, occ, a.label_codes(lab), s)
    listed = set(s.large_record_pmids) | set(s.meeting_abstract_pmids)
    expected = {
        "s01_2019_2025": _expected_pooled(spec, s.check),
        "s02_large_records_excluded": _expected_pooled(
            spec, s.primary, exclude=lambda p: p["pmid"] in listed
        ),
        "s04_v23_and_unclassified_excluded": _expected_pooled(spec, s.primary, drop=s.not_domains),
        "s09_eight_groups": _expected_pooled(spec, s.primary, cmap=a.group_code_map(s.groups)),
        "s10_merged_specialties": _expected_pooled(spec, s.primary, cmap=a.merge_code_map(s.merge)),
        "s11_retracted_excluded": _expected_pooled(
            spec, s.primary, exclude=lambda p: p.get("retracted", False)
        ),
    }
    main = _expected_pooled(spec, s.primary)
    pooled = out["a5_span/span_by_year.csv"].iloc[-1]
    assert (pooled["n_eligible"], pooled["share_span_ge_2"], pooled["share_span_ge_3"]) == (
        pytest.approx(main)
    )
    for name, exp in expected.items():
        assert exp != main, name  # each sensitivity has an effect of its own here
        got = out[f"a11_sensitivity/{name}/span_by_year.csv"].iloc[-1]
        assert (got["n_eligible"], got["share_span_ge_2"], got["share_span_ge_3"]) == (
            pytest.approx(exp)
        ), name
    # s04's state shares are computed on the units it keeps (review: a V23 share above zero)
    s04 = out["a11_sensitivity/s04_v23_and_unclassified_excluded/state_shares_by_year.csv"]
    assert (s04["n_v23"] == 0).all() and (s04["n_procedural"] == 0).all()
    assert out["a5_span/state_shares_by_year.csv"]["n_v23"].sum() > 0


# --------------------------------------------------------------------------------------
# Everything together, and the driver
# --------------------------------------------------------------------------------------


def test_run_all_writes_every_planned_output():
    cohort, occ, lab = tables(random_pubs(seed=5))
    out, summary = a.run_all(cohort, occ, a.label_codes(lab), settings(n_boot=10))
    folders = {k.split("/")[0] for k in out}
    assert folders == {
        "domain_composition",
        "a1_a2_counts",
        "a5_span",
        "a6_size",
        "a5_mixing",
        "a11_sensitivity",
    }
    for name in (
        "a5_mixing/pair_counts_by_window.csv",
        "a5_mixing/triples_by_window.csv",
        "a5_mixing/partner_profiles_by_window.csv",
        "a6_size/logit_units_only_coefs.csv",
    ):
        assert name in out
    for s in a.SENSITIVITIES:
        assert f"a11_sensitivity/{s}/standardized_by_year.csv" in out
    s01 = out["a11_sensitivity/s01_2019_2025/span_by_year.csv"]
    assert s01["year"].iloc[0] == "2019"
    summ = out["a11_sensitivity/summary.csv"]
    assert set(summ["sensitivity"]) == set(a.SENSITIVITIES)
    assert len(out["a1_a2_counts/periods.csv"]) == 5
    assert summary["structural_zero_strata"] == ["2"]


def _load_driver():
    spec = importlib.util.spec_from_file_location(
        "a_run_v2_1", ROOT / "scripts/revision/a_run_v2_1.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _l1_manifest(root: Path, drv, **changes) -> None:
    """The L1 cohort manifest for the fake root: complete, hand check applied, both hashes."""
    cohort = "data/labels_v2/cohort.parquet"
    occ = "data/labels_v2/unit_occurrences.parquet"
    m = {
        "complete": True,
        "preprint_duplicate_screen": {
            "status": __import__("ai_diabetology.cohort_v2", fromlist=["x"]).HAND_CHECK_APPLIED
        },
        "inputs_sha256": {occ: drv.sha(root / occ)},
        "outputs_sha256": {cohort: drv.sha(root / cohort)},
        "rules": yaml.safe_load((root / "config/analysis_v2_1.yaml").read_text())["cohort"],
    } | changes
    path = root / "outputs_v2/l1_cohort/manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(m))


def _fake_root(tmp_path: Path, labels: pd.DataFrame, cohort, occ, unit_text=None) -> Path:
    root = tmp_path / "repo"
    for d in ("config", "data/labels_v2/runs_v2_1/full"):
        (root / d).mkdir(parents=True)
    (root / "config/analysis_v2_1.yaml").write_text(yaml.safe_dump(CFG))
    proto = root / "config/protocol_v2_1.yaml"
    proto.write_text(
        yaml.safe_dump(
            {
                "units": {
                    "table": "data/labels_v2/units.parquet",
                    "occurrences": "data/labels_v2/unit_occurrences.parquet",
                }
            }
        )
    )
    units = root / "data/labels_v2/units.parquet"
    table = pd.DataFrame({"unit_id": labels["unit_id"]})
    if unit_text is not None:  # the institution stage's s08 reads the unit text
        table["unit_text"] = table["unit_id"].map(unit_text)
    table.to_parquet(units)
    occ.to_parquet(root / "data/labels_v2/unit_occurrences.parquet")
    cohort.to_parquet(root / "data/labels_v2/cohort.parquet")
    labels.to_parquet(root / "data/labels_v2/runs_v2_1/full/final_labels.parquet")
    drv = _load_driver()
    h = {
        "protocol_v2_1.yaml": drv.sha(proto),
        "labeler_system_prompt": "l" * 64,
        "adjudicator_system_prompt": "j" * 64,
    }
    (root / "config/protocol_v2_1.lock.json").write_text(
        json.dumps({"hashes": h | {"units_table": drv.sha(units)}})
    )
    (root / "data/labels_v2/runs_v2_1/full/manifest.json").write_text(
        json.dumps(
            {
                "run": "full",
                "hashes": h,
                "units_table_sha256": drv.sha(units),
                "units": len(labels),
            }
        )
    )
    _l1_manifest(root, drv)
    return root


def _driver_root(tmp_path: Path, seed: int = 8, per_year: int = 30):
    cohort, occ, lab = tables(random_pubs(seed=seed, per_year=per_year))
    lab.loc[0, "status"] = "adjudicated"  # the unit the audit overrides
    root = _fake_root(tmp_path, lab, cohort, occ)
    return root, root / "config/analysis_v2_1.yaml", lab, _load_driver()


FAST = {"n_boot": 5}


def _write_overrides(root: Path, lab: pd.DataFrame) -> None:
    audit = root / "data/labels_v2/audit_v2_1"
    audit.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"unit_id": [lab["unit_id"].iloc[0]], "code": ["V12"]}).to_parquet(
        audit / "overrides.parquet"
    )


def _nothing_written(root: Path) -> bool:
    return not (root / "outputs_v2/analysis_v2_1").exists()


def test_driver_writes_once_with_a_manifest_and_refuses_a_second_run(tmp_path):
    root, cfg, lab, drv = _driver_root(tmp_path, per_year=40)
    final = drv.run(root, cfg, "interim", check_clean=False, settings_override=FAST)
    assert final == root / "outputs_v2/analysis_v2_1/interim"
    man = json.loads((final / "MANIFEST.json").read_text())
    assert man["stage"] == "interim" and man["guards"]["overrides_applied"] == 0
    assert "data/labels_v2/runs_v2_1/full/final_labels.parquet" in man["inputs_sha256"]
    assert "outputs_v2/l1_cohort/manifest.json" in man["inputs_sha256"]
    assert "data/labels_v2/audit_v2_1/overrides.parquet" not in man["inputs_sha256"]
    assert set(man["versions"]) >= {"python", "numpy", "pandas", "sklearn"}
    assert man["seeds"]["bootstrap"] == CFG["uncertainty"]["bootstrap_seed"]
    for rel, digest in man["outputs_sha256"].items():
        assert drv.sha(final / rel) == digest
    assert "a5_mixing/triples_by_window.csv" in man["outputs_sha256"]
    # files and folders read-only (review: folders stayed writable)
    assert not (final / "a5_span/span_by_year.csv").stat().st_mode & stat.S_IWUSR
    assert not (final / "a5_span").stat().st_mode & stat.S_IWUSR
    assert not final.stat().st_mode & stat.S_IWUSR
    log = root / "outputs_v2/analysis_v2_1/runs.log"
    entries = [json.loads(x) for x in log.read_text().splitlines()]
    assert [e["stage"] for e in entries] == ["interim"]
    assert entries[0]["manifest_sha256"] == drv.sha(final / "MANIFEST.json")
    with pytest.raises(a.GuardError, match="written once"):
        drv.run(root, cfg, "interim", check_clean=False, settings_override=FAST)
    with pytest.raises(a.GuardError, match="audit is not in"):
        drv.run(root, cfg, "audited", check_clean=False, settings_override=FAST)
    _write_overrides(root, lab)
    final = drv.run(root, cfg, "audited", check_clean=False, settings_override=FAST)
    assert json.loads((final / "MANIFEST.json").read_text())["guards"]["overrides_applied"] == 1
    assert [json.loads(x)["stage"] for x in log.read_text().splitlines()] == [
        "interim",
        "audited",
    ]


def _remove(folder: Path) -> None:
    for d, _, _ in os.walk(folder):
        os.chmod(d, 0o755)
    shutil.rmtree(folder)


def test_a_stage_the_run_log_records_is_not_written_again_after_its_folder_is_deleted(tmp_path):
    # review: rm -rf of the stage folder let a stage be re-run and replaced with no trace
    root, cfg, _, drv = _driver_root(tmp_path)
    final = drv.run(root, cfg, "interim", check_clean=False, settings_override=FAST)
    _remove(final)
    with pytest.raises(a.GuardError, match="records an earlier interim run"):
        drv.run(root, cfg, "interim", check_clean=False, settings_override=FAST)


def test_audited_stage_needs_the_interim_run(tmp_path):
    root, cfg, lab, drv = _driver_root(tmp_path)
    _write_overrides(root, lab)
    with pytest.raises(a.GuardError, match="needs the interim run"):
        drv.run(root, cfg, "audited", check_clean=False, settings_override=FAST)
    assert _nothing_written(root)


def _edit_protocol(root: Path) -> None:
    cfg = copy.deepcopy(CFG)
    cfg["written_on"] = "2026-12-01"
    (root / "config/analysis_v2_1.yaml").write_text(yaml.safe_dump(cfg))


def _edit_run_manifest(root: Path) -> None:
    path = root / "data/labels_v2/runs_v2_1/full/manifest.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"note": "re-saved"}))


@pytest.mark.parametrize(
    "edit,message",
    [
        (_edit_protocol, "analysis protocol differs"),
        (_edit_run_manifest, "differs from the interim run's"),
    ],
)
def test_audited_stage_refuses_anything_but_the_overrides_changed_since_interim(
    tmp_path, edit, message
):
    # review: after seeing interim results, an edited protocol could be run as "audited"
    root, cfg, lab, drv = _driver_root(tmp_path)
    drv.run(root, cfg, "interim", check_clean=False, settings_override=FAST)
    _write_overrides(root, lab)
    edit(root)
    with pytest.raises(a.GuardError, match=message):
        drv.run(root, cfg, "audited", check_clean=False, settings_override=FAST)
    assert not (root / "outputs_v2/analysis_v2_1/audited").exists()


def test_audited_stage_refuses_changed_code(tmp_path, monkeypatch):
    root, cfg, lab, drv = _driver_root(tmp_path)
    drv.run(root, cfg, "interim", check_clean=False, settings_override=FAST)
    _write_overrides(root, lab)
    real = drv.modules_sha256
    monkeypatch.setattr(
        drv, "modules_sha256", lambda: real() | {"src/ai_diabetology/analysis_v2_1.py": "x" * 64}
    )
    with pytest.raises(a.GuardError, match="module hashes"):
        drv.run(root, cfg, "audited", check_clean=False, settings_override=FAST)


@pytest.mark.parametrize(
    "changes,message",
    [
        ({"complete": False}, "not marked complete"),
        (
            {"preprint_duplicate_screen": {"status": "automated; hand check pending"}},
            "hand check",
        ),
        ({"outputs_sha256": {"data/labels_v2/cohort.parquet": "x" * 64}}, "cohort.parquet"),
        (
            {"inputs_sha256": {"data/labels_v2/unit_occurrences.parquet": "x" * 64}},
            "unit_occurrences.parquet",
        ),
        ({"outputs_sha256": {}}, "no entry"),
    ],
)
def test_driver_refuses_a_cohort_l1_did_not_build_and_freeze(tmp_path, changes, message):
    # review: the driver never checked cohort.parquet or unit_occurrences.parquet against the L1
    # manifest, nor the manifest's completeness or hand-check status
    root, cfg, _, drv = _driver_root(tmp_path)
    _l1_manifest(root, drv, **changes)
    with pytest.raises(a.GuardError, match=message):
        drv.run(root, cfg, "interim", check_clean=False, settings_override=FAST)
    assert _nothing_written(root)


def test_driver_refuses_without_an_l1_manifest(tmp_path):
    root, cfg, _, drv = _driver_root(tmp_path)
    (root / "outputs_v2/l1_cohort/manifest.json").unlink()
    with pytest.raises(a.GuardError, match="missing"):
        drv.run(root, cfg, "interim", check_clean=False, settings_override=FAST)


def test_driver_refuses_a_run_whose_manifest_differs_from_the_lock(tmp_path):
    root, cfg, _, drv = _driver_root(tmp_path)
    path = root / "data/labels_v2/runs_v2_1/full/manifest.json"
    m = json.loads(path.read_text())
    m["hashes"]["labeler_system_prompt"] = "x" * 64
    path.write_text(json.dumps(m))
    with pytest.raises(a.GuardError, match="labeler_system_prompt"):
        drv.run(root, cfg, "interim", check_clean=False)
    assert _nothing_written(root)


def test_driver_refuses_a_protocol_file_edited_after_the_lock(tmp_path):
    # review: the protocol-on-disk check could be deleted with the suite green
    root, cfg, _, drv = _driver_root(tmp_path)
    proto = root / "config/protocol_v2_1.yaml"
    proto.write_text(proto.read_text() + "# edited after the freeze\n")
    with pytest.raises(a.GuardError, match="file on disk differs from the lock"):
        drv.run(root, cfg, "interim", check_clean=False, settings_override=FAST)
    assert _nothing_written(root)


def test_driver_refuses_a_protocol_not_committed_before_results(tmp_path):
    root, cfg, _, drv = _driver_root(tmp_path)
    cfg.write_text(yaml.safe_dump(CFG | {"status": "proposed"}))
    with pytest.raises(a.GuardError, match="committed_before_results"):
        drv.run(root, cfg, "interim", check_clean=False, settings_override=FAST)


def test_driver_stops_on_uncommitted_code(tmp_path, monkeypatch):
    root, cfg, _, drv = _driver_root(tmp_path)
    real_load = drv.load

    def dirty_load(name):
        mod = real_load(name)
        mod.git = lambda *args: " M src/ai_diabetology/analysis_v2_1.py"
        return mod

    monkeypatch.setattr(drv, "load", dirty_load)
    with pytest.raises(SystemExit):
        drv.run(root, cfg, "interim", check_clean=True, settings_override=FAST)
    assert _nothing_written(root)


def test_driver_refuses_to_write_when_the_main_fit_did_not_converge(tmp_path, monkeypatch):
    root, cfg, _, drv = _driver_root(tmp_path)
    real = drv.run_all

    def not_converged(*args, **kw):
        out, summary = real(*args, **kw)
        out["a6_size/trend.json"] = out["a6_size/trend.json"] | {"main_fit_converged": False}
        return out, summary

    monkeypatch.setattr(drv, "run_all", not_converged)
    with pytest.raises(a.GuardError, match="did not converge"):
        drv.run(root, cfg, "interim", check_clean=False, settings_override=FAST)
    assert _nothing_written(root)


def test_driver_refuses_an_unfinished_run(tmp_path):
    cohort, occ, lab = tables(random_pubs(seed=10, per_year=30))
    lab.loc[0, ["status", "final_code"]] = ["awaiting_adjudication", "V08"]
    root = _fake_root(tmp_path, lab, cohort, occ)
    drv = _load_driver()
    with pytest.raises(a.GuardError, match="has not finished"):
        drv.run(root, root / "config/analysis_v2_1.yaml", "interim", check_clean=False)
    assert _nothing_written(root)


def test_manifest_text_is_derived_from_the_protocol():
    # review: "not run (D8 open)" and "not included" were literals in the driver
    drv = _load_driver()
    s = replace(settings(), permutation_status="open", institutions_term="after_L3")
    text = drv.manifest_text(s)
    assert "status: open" in text["seeds"]["permutation"]
    seed = CFG["domain_mixing"]["permutation"]["paper_level"]["seed"]  # the primary reference's
    assert s.permutation_seed == seed and str(seed) in text["seeds"]["permutation"]
    other = drv.manifest_text(replace(s, permutation_status="X", large_record_basis="Y"))
    assert "status: X" in other["seeds"]["permutation"]
    assert other["rules"]["large_record_basis"] == "Y"
    assert text["rules"]["structural_zero_stratum"] == "2"


def test_a_unit_table_member_may_have_no_units_but_occurrences_need_the_flag():
    # Review of 27 Nov 2026: 7 May-cohort papers have only e-mail or "." affiliation strings, so
    # no occurrences; they are members with n_units 0. A paper with occurrences must be a member.
    import pytest

    cohort = pd.DataFrame({"pmid": [1, 2], "n_units": [1, 0], "unit_table_member": [True, True]})
    occ = pd.DataFrame({"pmid": [1], "unit_id": ["u1"]})
    a.check_cohort_units(cohort, occ)
    with pytest.raises(a.GuardError, match="no 'unit_table_member' flag"):
        a.check_cohort_units(cohort.assign(unit_table_member=[False, True]), occ)
    with pytest.raises(a.GuardError, match="n_units"):
        a.check_cohort_units(cohort.assign(n_units=[1, 3]), occ)


def test_driver_check_refuses_a_cohort_built_under_other_rules(tmp_path):
    # Review of 27 Nov 2026: the cohort must be built under the cohort rules now in the protocol.
    spec = importlib.util.spec_from_file_location(
        "a_run_v2_1", Path(__file__).resolve().parents[1] / "scripts/revision/a_run_v2_1.py"
    )
    drv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(drv)
    (tmp_path / "data/labels_v2").mkdir(parents=True)
    (tmp_path / "data/labels_v2/cohort.parquet").write_bytes(b"c")
    (tmp_path / "data/labels_v2/unit_occurrences.parquet").write_bytes(b"o")
    paths = {
        "cohort": tmp_path / "data/labels_v2/cohort.parquet",
        "occurrences": tmp_path / "data/labels_v2/unit_occurrences.parquet",
        "l1_manifest": tmp_path / "outputs_v2/l1_cohort/manifest.json",
    }
    paths["l1_manifest"].parent.mkdir(parents=True)
    rules = {"errata": "exclude_everywhere"}
    paths["l1_manifest"].write_text(
        json.dumps(
            {
                "complete": True,
                "preprint_duplicate_screen": {"status": drv.HAND_CHECK_APPLIED},
                "inputs_sha256": {
                    "data/labels_v2/unit_occurrences.parquet": drv.sha(paths["occurrences"])
                },
                "outputs_sha256": {"data/labels_v2/cohort.parquet": drv.sha(paths["cohort"])},
                "rules": rules,
            }
        )
    )
    assert drv.check_l1_manifest(tmp_path, paths, "required", rules) == []
    problems = drv.check_l1_manifest(tmp_path, paths, "required", {"errata": "keep"})
    assert any("other cohort rules" in x for x in problems)


# ======================================================================================
# Institution level (build spec section 7, the integrator; section 8, the driver)
# ======================================================================================

from ai_diabetology import geofund_v2_1 as gf  # noqa: E402
from ai_diabetology import network_v2_1 as nw  # noqa: E402

ISET = a.institution_level_settings(CFG)
PERIOD_LABELS = ("2016-2019", "2020-2021", "2022-2023", "2024-2024", "2025-2025")


def _ror(i: int) -> str:
    return f"0abc{i:03d}{i % 100:02d}"


def _period_of(year: int) -> str:
    for lab in PERIOD_LABELS:
        lo, hi = (int(x) for x in lab.split("-"))
        if lo <= year <= hi:
            return lab
    return "1988-2015"


def institution_world(tmp_path: Path, seed: int = 3) -> tuple[Path, Path]:
    """A synthetic project tree with every input of the institution stage, and the interim and
    audited domain runs written by the driver (n_boot 5). Per-year counts give the five
    count-balanced periods 2016-2019, 2020-2021, 2022-2023, 2024 and 2025 (120 papers each)."""
    rng = np.random.default_rng(seed)
    n_ror, n_local = 14, 4
    countries = ("US", "GB", "CN", "DE")
    insts = [(_ror(i), "ror", countries[i % 4]) for i in range(n_ror)]
    insts += [(f"LOC-{i:04d}", "local", countries[i % 4]) for i in range(n_local)]
    codes_pool = [*a.DOMAINS, "V23", "V23", "UNRESOLVED"]
    units = []
    for i in range(360):
        r = rng.random()
        inst = insts[int(rng.integers(0, len(insts)))] if r < 0.85 else (None, "none", None)
        code = str(codes_pool[int(rng.integers(0, len(codes_pool)))])
        units.append({"unit_id": f"u{i:04d}", "code": code, "inst": inst})
    texts = {
        "V10": ("Department of Obstetrics and Gynecology", "School of Dentistry", "Dermatology"),
        "V23": ("School of Medicine", "University", "Hospital"),
    }
    for u in units:
        options = texts.get(u["code"], ("Department of Things",))
        u["text"] = f"{options[int(u['unit_id'][1:]) % len(options)]}, {u['inst'][0] or 'Nowhere'}"
    per_year = {2014: 8, 2015: 8, 2016: 30, 2017: 30, 2018: 30, 2019: 30}
    per_year |= {2020: 60, 2021: 60, 2022: 60, 2023: 60, 2024: 120, 2025: 120}
    pubs, pmid = [], 5000
    for year, n in per_year.items():
        for _ in range(n):
            k = int(rng.integers(1, 7))
            chosen = rng.choice(len(units), size=k, replace=False)
            us = [units[j] for j in chosen]
            pubs.append(
                {
                    "pmid": pmid,
                    "year": year,
                    "codes": [x["code"] for x in us],
                    "units": [x["unit_id"] for x in us],
                }
            )
            pmid += 1
    for p in CFG["cohort"]["meeting_abstracts"]["pmids"]:
        us = [units[j] for j in rng.choice(len(units), size=8, replace=False)]
        pubs.append(
            {
                "pmid": int(p),
                "year": 2016,
                "codes": [x["code"] for x in us],
                "units": [x["unit_id"] for x in us],
                "network": False,
                "meeting": True,
            }
        )
    big = CFG["sensitivity"]["s02_large_records_excluded"]["pmids_other_than_meeting_abstracts"]
    us = [units[j] for j in rng.choice(len(units), size=12, replace=False)]
    pubs.append(
        {
            "pmid": int(big[0]),
            "year": 2023,
            "codes": [x["code"] for x in us],
            "units": [x["unit_id"] for x in us],
            "raw": 60,
        }
    )
    cohort, occ, lab = tables(pubs)
    lab = lab.drop_duplicates("unit_id").reset_index(drop=True)
    lab.loc[0, "status"] = "adjudicated"
    text = {u["unit_id"]: u["text"] for u in units}
    used = set(lab["unit_id"])
    root = _fake_root(tmp_path, lab, cohort, occ, unit_text=text)
    drv = _load_driver()
    # the unit table holds the labeled units only: the label tables cover exactly these
    units = [u for u in units if u["unit_id"] in used]

    def write(rel: str, df: pd.DataFrame) -> str:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(path)
        return drv.sha(path)

    il = CFG["institution_level"]["inputs"]
    parent = {_ror(1): _ror(0), _ror(2): _ror(0)}
    inst_rows = []
    for u in units:
        iid, kind, country = u["inst"]
        inst_rows.append(
            {
                "unit_id": u["unit_id"],
                "institution_id": iid,
                "id_kind": kind,
                "institution_name": None if iid is None else f"Institution {iid}",
                "country_code": country,
                "city": None,
                "route": "direct_id" if kind == "ror" else kind,
                "top_parent_id": None if iid is None else parent.get(iid, iid),
                "flags": "",
            }
        )
    inst_sha = write(il["institutions"], pd.DataFrame(inst_rows))
    reg_sha = write(
        il["local_registry"], pd.DataFrame({"local_id": [i for i, k, _ in insts if k == "local"]})
    )
    types = (["education"], ["healthcare"], ["healthcare", "education"], ["facility"], ["company"])
    records = [
        {
            "id": f"https://ror.org/{iid}",
            "status": "active",
            "types": types[i % len(types)],
            "locations": [
                {
                    "geonames_details": {
                        "country_code": c,
                        "country_subdivision_code": f"{c}-1",
                        "country_subdivision_name": f"Region of {c}",
                    }
                }
            ],
        }
        for i, (iid, kind, c) in enumerate(insts)
        if kind == "ror"
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("v2.16-ror-data.json", json.dumps(records))
    dump = root / il["ror_dump"]
    dump.parent.mkdir(parents=True, exist_ok=True)
    dump.write_bytes(buf.getvalue())
    l3 = root / il["l3_manifest"]
    l3.parent.mkdir(parents=True, exist_ok=True)
    l3.write_text(
        json.dumps(
            {
                "outputs": {il["institutions"]: inst_sha, il["local_registry"]: reg_sha},
                "inputs": {
                    "dump": {"path": il["ror_dump"], "md5": hashlib.md5(buf.getvalue()).hexdigest()}
                },
            }
        )
    )
    country_rows = []
    for u in units:
        iid, kind, country = u["inst"]
        if kind == "none":
            country, status = ("GB", "resolved") if int(u["unit_id"][1:]) % 3 else (None, "none")
            if int(u["unit_id"][1:]) % 7 == 0:
                country, status = "US", "ambiguous"
        else:
            status = "resolved"
        country_rows.append({"unit_id": u["unit_id"], "country_code": country, "status": status})
    country_sha = write(il["countries"], pd.DataFrame(country_rows))
    l8 = root / il["l8_manifest"]
    l8.parent.mkdir(parents=True, exist_ok=True)
    rel_units, rel_occ, rel_coh = (
        "data/labels_v2/units.parquet",
        "data/labels_v2/unit_occurrences.parquet",
        "data/labels_v2/cohort.parquet",
    )
    l8.write_text(
        json.dumps(
            {
                "outputs_sha256": {il["countries"]: country_sha},
                "inputs_sha256": {
                    rel: drv.sha(root / rel)
                    for rel in (rel_units, rel_occ, rel_coh, il["institutions"])
                },
            }
        )
    )
    strata = list(nw.FUNDING_STRATA)
    fund = []
    for r in cohort.itertuples(index=False):
        cat = strata[int(r.pmid) % 3]
        detail = (
            cat
            if cat != strata[0]
            else ("US federal only" if r.pmid % 2 else "US federal and other grants")
        )
        fund.append(
            {
                "pmid": int(r.pmid),
                "year": int(r.year),
                "in_publication_series": bool(r.in_publication_series),
                "in_network_series": bool(r.in_network_series),
                "category": cat,
                "category_detail": detail,
                "n_grants": 0 if cat == strata[2] else 1,
            }
        )
    fund_sha = write(il["funding"], pd.DataFrame(fund))
    l9 = root / il["l9_manifest"]
    l9.parent.mkdir(parents=True, exist_ok=True)
    l9.write_text(
        json.dumps(
            {
                "outputs_sha256": {il["funding"]: fund_sha},
                "inputs_sha256": {rel_coh: drv.sha(root / rel_coh)},
            }
        )
    )
    su = (
        occ[["string_id", "unit_id"]]
        .drop_duplicates()
        .assign(raw_string=lambda d: "RAW|" + d["string_id"])
    )
    write(il["string_units"], su[["string_id", "raw_string", "unit_id"]])
    rem = su.loc[su.index % 3 == 0, ["string_id"]].assign(rule="email")
    write(il["string_removals"], rem.reset_index(drop=True))
    (root / il["crosswalk"]).write_text((ROOT / il["crosswalk"]).read_text())
    sub = occ.assign(raw="RAW|" + occ["string_id"]).groupby("pmid")["raw"].agg(list)
    years = cohort.set_index("pmid")["year"]
    publ = pd.DataFrame(
        {"pmid": [str(p) for p in sub.index], "institutions": [json.dumps(v) for v in sub]}
    )
    publ["publication_year"] = [float(years[int(p)]) for p in sub.index]
    publ["period"] = pd.Categorical(
        [_period_of(int(y)) for y in publ["publication_year"]],
        categories=["1988-2015", *PERIOD_LABELS],
        ordered=True,
    )
    write(il["submitted_publications"], publ)
    rows = []
    for rel in il["submitted_graphs"]:
        label = Path(rel).stem.removeprefix("institutions_").replace("_", "-")
        lists = [
            json.loads(x) for x in publ.loc[publ["period"].astype(str).eq(label), "institutions"]
        ]
        g = build_collaboration_graph(lists)
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        nx.write_graphml(g, root / rel)
        rows.append({"period": label, **global_metrics(g)})
    for rel in il["submitted_metrics"]:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows).to_csv(root / rel, index=False)
    cfg = root / "config/analysis_v2_1.yaml"
    drv.run(root, cfg, "interim", check_clean=False, settings_override=FAST)
    _write_overrides(root, lab)
    drv.run(root, cfg, "audited", check_clean=False, settings_override=FAST)
    return root, cfg


def test_institution_strata_at_0_1_2_3_4_5_and_9_institutions():
    got = a.institution_stratum(pd.Series([0, 1, 2, 3, 4, 5, 9]))
    assert got.tolist() == ["0-1", "0-1", "2", "3-4", "3-4", "5+", "5+"]
    assert a.institution_stratum(2) == "2" and a.institution_stratum(0) == "0-1"
    for bad in ([-1], [1.5], [None]):
        with pytest.raises(a.GuardError, match="whole number"):
            a.institution_stratum(pd.Series(bad))


def _joint_papers() -> pd.DataFrame:
    """Eligible papers by year x unit stratum x institution stratum. The institution mix shifts
    toward more institutions over the years; unit strata are independent of it; the outcome
    depends only on the institution stratum (and never occurs with two units, the structural
    zero). Counts are exact (n x p whole), so the maximum-likelihood fit is the truth."""
    p = {"0-1": 0.1, "2": 0.3, "3-4": 0.5, "5+": 0.7}
    rows, pmid = [], 1
    for t, year in enumerate(range(2016, 2026)):
        mix = {"0-1": 40 - 3 * t, "2": 30 - t, "3-4": 20 + 2 * t, "5+": 10 + 2 * t}
        for us in ("3-4", "5-7", "8+"):
            for inst, n in mix.items():
                k = int(round(10 * n * p[inst]))
                for j in range(10 * n):
                    rows.append((pmid, year, us, inst, j < k))
                    pmid += 1
        for j in range(50):
            rows.append((pmid, year, "2", "0-1" if j % 2 else "2", False))
            pmid += 1
    return pd.DataFrame(
        rows, columns=["pmid", "year", "size_stratum", "institution_stratum", "span_ge_3"]
    )


def test_the_institutions_term_flattens_a_series_driven_only_by_institutions():
    elig = _joint_papers()
    ref = a.reference_distribution_joint(elig)
    assert ref.sum() == pytest.approx(1.0)
    with_term = a.fit_size_model(elig, (2016, 2025), ref, 20, 20261210, institutions_term="strata")
    std = with_term["standardized"]["standardized_span_ge_3"].to_numpy()
    assert np.ptp(std) < 1e-4  # flat: the institution mix explains the whole rise
    # and at the right level: the true probabilities averaged over the joint reference (the
    # structural zero, two units, adds 0); review fault: a prediction that left out the
    # institution effect was flat too, at the "0-1" level
    p = {"0-1": 0.1, "2": 0.3, "3-4": 0.5, "5+": 0.7}
    level = sum(share * p[i] for (u, i), share in ref.items() if u != "2")
    assert std == pytest.approx(np.full(len(std), level), abs=1e-4)
    trend = with_term["trend"]
    assert trend["structural_zero_strata"] == ["2"] and trend["main_fit_converged"]
    assert abs(trend["year_linear_log_odds"]) < 1e-4
    terms = set(with_term["coefs"]["term"])
    assert {"institutions[2]", "institutions[3-4]", "institutions[5+]"} <= terms
    units_only = a.fit_size_model(elig, (2016, 2025), a.reference_distribution(elig), 20, 20261210)
    s = units_only["standardized"]["standardized_span_ge_3"].to_numpy()
    assert s[-1] - s[0] > 0.1  # not flat without the term
    # the joint reference: shares of unit stratum x institution stratum among the papers
    n = len(elig)
    assert ref[("2", "2")] == pytest.approx(250 / n) and ref[("2", "5+")] == 0.0


def test_the_joint_fit_handles_a_degenerate_institution_stratum_and_a_reference_gap():
    elig = _joint_papers()
    # no event ever with 5+ institutions: that level takes probability 0 and leaves the fit
    elig.loc[elig["institution_stratum"].eq("5+"), "span_ge_3"] = False
    ref = a.reference_distribution_joint(elig)
    fit = a.fit_size_model(elig, (2016, 2025), ref, 5, 1, institutions_term="strata")
    assert fit["trend"]["structural_zero_institution_strata"] == ["5+"]
    assert np.isfinite(fit["standardized"]["standardized_span_ge_3"]).all()
    with pytest.raises(a.GuardError, match="institution strata"):
        a.fit_size_model_joint(elig.drop(columns="institution_stratum"), (2016, 2025), ref, 5, 1)
    with pytest.raises(ValueError, match="no papers in the fit"):
        a.fit_size_model(
            elig.loc[elig["institution_stratum"].ne("3-4")], (2016, 2025), ref, 5, 1,
            institutions_term="strata",
        )  # fmt: skip


def test_the_units_only_outputs_are_unchanged_by_the_institution_counts():
    pubs = random_pubs(seed=5, per_year=40)
    plain, occ = pub_table(pubs)
    k = pd.Series(np.arange(len(plain)) % 7, index=plain["pmid"].to_numpy())
    with_k, _ = pub_table(pubs, n_institutions=k)
    assert with_k["n_institutions"].tolist() == k.tolist()
    assert with_k["institution_stratum"].tolist() == a.institution_stratum(k).tolist()
    assert with_k.drop(columns=["n_institutions", "institution_stratum"]).equals(plain)
    s = settings()
    one = a.interdisciplinarity(plain, occ, s, s.primary)
    two = a.interdisciplinarity(with_k, occ, s, s.primary)
    for name in one:
        if name.endswith(".csv"):
            assert one[name].to_csv(index=False) == two[name].to_csv(index=False), name
        else:
            assert json.dumps(one[name], sort_keys=True) == json.dumps(two[name], sort_keys=True)
    out = a.a6_with_institutions(with_k, s, s.primary)
    assert set(out) == {
        "reference_size_distribution.csv",
        "logit_coefs.csv",
        "standardized_by_year.csv",
        "trend.json",
        "institution_strata_share_by_year.csv",
    }
    assert out["reference_size_distribution.csv"]["share"].sum() == pytest.approx(1.0)
    with pytest.raises(a.GuardError, match="n_institutions"):
        a.a6_with_institutions(plain, s, s.primary)


def test_institution_level_settings_read_the_accepted_protocol():
    s = a.institution_level_settings(CFG)
    assert s.accepted and s.institutions_term == "strata"
    assert (s.block_seed, s.a6_seed, s.trend_seed) == (20261305, 20261210, 20261303)
    assert s.hub_codes == ("V08", "V09", "V10", "V11", "V12") and s.hub_min_periods == 4
    assert s.s05_target == "V08" and s.s08_label == "Pediatrics_Maternal_Health"
    assert "Other" not in s.s08_span_labels and len(s.s08_span_labels) == 12


def _il_edit(path: tuple, value=None, drop=False) -> dict:
    cfg = copy.deepcopy(CFG)
    cur = cfg["institution_level"] if path[0] != "groups" else cfg
    keys = path if path[0] != "groups" else path[1:]
    if path[0] == "groups":
        cur = cfg["groups"]
    for k in keys[:-1]:
        cur = cur[k]
    if drop:
        del cur[keys[-1]]
    else:
        cur[keys[-1]] = value
    return cfg


S08 = ("a11_deferred", "s08_v1_crosswalk")


@pytest.mark.parametrize(
    "path, value, drop, message",
    [
        (("a5_within_between", "seed", "value"), 20261212, False, "block reference seed"),
        (("a6_institutions_term", "coding", "strata"), ["0", "1", "2+"], False, "strata"),
        ((*S08, "c31_branch_patterns"), None, True, "patterns"),
        ((*S08, "c31_branch_patterns", "patterns"), ["(x"], False, "compile"),
        ((*S08, "v1_span", "labels"), list(a.V1_LABELS), False, "span"),
        (("acceptance", "s05_code"), "a unit takes V10", False, "takes V08"),
        (("groups", "C"), ["V08", "V09"], False, "Group C"),
        (("accepted_by",), "", False, None),
    ],
)  # fmt: skip
def test_institution_level_settings_refuse_what_is_not_built(path, value, drop, message):
    cfg = _il_edit(path, value, drop)
    if message is None:  # an unaccepted block is read, and reads not accepted
        assert not a.institution_level_settings(cfg).accepted
        return
    with pytest.raises(a.GuardError, match=message):
        a.institution_level_settings(cfg)


def _dump_frame(records: list[tuple[str, tuple[str, ...]]]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"ror_id": r, "status": "active", "types": "|".join(sorted(t)), "country_code": "US",
             "admin1_code": "US-CA", "admin1_name": "California", "n_locations": 1}
            for r, t in records
        ]
    )  # fmt: skip


R_HC, R_HCED, R_ED = "0hcare001", "0hcedu002", "0educa003"


def _institutions(rows: list[tuple[str, str | None, str]]) -> pd.DataFrame:
    return pd.DataFrame([{"unit_id": u, "institution_id": i, "id_kind": k} for u, i, k in rows])


def test_s05_recodes_only_v23_units_at_healthcare_not_education_records():
    inst = _institutions(
        [
            ("u1", R_HC, "ror"),  # V23 at a healthcare record: becomes V08
            ("u2", "LOC-0001", "local"),  # V23 at a local ID: no type, stays V23
            ("u3", R_HC, "ror"),  # V05 at a healthcare record: not V23, stays
            ("u4", R_HCED, "ror"),  # V23 at a record typed healthcare and education: stays
            ("u5", R_ED, "ror"),  # V23 at an education record: stays
            ("u6", None, "none"),  # V23 with no institution: stays
        ]
    )
    dump = _dump_frame([(R_HC, ("healthcare",)), (R_HCED, ("healthcare", "education")),
                        (R_ED, ("education",))])  # fmt: skip
    types = gf.unit_types(inst, dump)
    healthcare = types.loc[types["healthcare_not_education"], "unit_id"]
    assert healthcare.tolist() == ["u1", "u3"]
    codes = pd.Series(
        ["V23", "V23", "V05", "V23", "V23", "V23"], index=[f"u{i}" for i in range(1, 7)]
    )
    got = a.s05_codes(codes, healthcare, "V08")
    assert got.tolist() == ["V08", "V23", "V05", "V23", "V23", "V23"]
    assert codes.tolist() == ["V23", "V23", "V05", "V23", "V23", "V23"]  # a copy
    with pytest.raises(a.GuardError, match="not a V01-V22"):
        a.s05_codes(codes, healthcare, "V23")
    with pytest.raises(a.GuardError, match="have no code"):
        a.s05_codes(codes, ["u9"], "V08")


def _crosswalk():
    drv = _load_driver()
    l7a = drv.load("l7a_anchor")
    cfg = yaml.safe_load((ROOT / "config/crosswalk_v2_to_v1.yaml").read_text())
    return replace(l7a.Crosswalk.from_settings(cfg), registry_applied=True), l7a


def test_s08_sends_each_unit_through_the_crosswalk_and_its_branches():
    cw, l7a = _crosswalk()
    units = {
        # V23 at a healthcare record: the registry branch
        "u1": ("V23", "Kaiser Permanente", frozenset({"healthcare"})),
        # V23 at a local ID (no registry type): the medical-school text branch, else Other
        "u2": ("V23", "School of Medicine, Universidad Nacional", frozenset()),
        "u3": ("V23", "Universidad Nacional", frozenset()),
        # V10: obstetrics and women's health go to Pediatrics_Maternal_Health (C31 branch)
        "u4": ("V10", "Department of Obstetrics and Gynecology", frozenset()),
        "u5": ("V10", "Klinik für Gynäkologie und Geburtshilfe", frozenset()),
        "u6": ("V10", "Women’s Hospital, School of Medicine", frozenset()),
        # V10 dental units still go to Other; a general hospital named for women does not move
        "u7": ("V10", "Department of Obstetrics, School of Dentistry", frozenset()),
        "u8": ("V10", "Department of Dermatology, Brigham and Women's Hospital", frozenset()),
        "u9": ("V07", "Department of Pediatrics", frozenset()),
        "u10": ("UNRESOLVED", "x", frozenset()),
    }
    codes = pd.Series({u: v[0] for u, v in units.items()})
    text = pd.Series({u: v[1] for u, v in units.items()})
    types = {u: v[2] for u, v in units.items()}
    got = a.v1_unit_labels(codes, text, types, cw.collapse, ISET).set_index("unit_id")
    assert got["v1_label"].to_dict() == {
        "u1": "General_Clinical_Medicine",
        "u2": "General_Clinical_Medicine",
        "u3": "Other",
        "u4": "Pediatrics_Maternal_Health",
        "u5": "Pediatrics_Maternal_Health",
        "u6": "Pediatrics_Maternal_Health",
        "u7": "Other",
        "u8": "General_Clinical_Medicine",
        "u9": "Pediatrics_Maternal_Health",
        "u10": "UNRESOLVED",
    }
    assert got.loc["u1", "branch"] == "V23_registry_healthcare"
    assert got.loc["u2", "branch"] == "V23_medical_school"
    assert got.loc["u4", "branch"] == a.S08_OBSTETRICS_BRANCH
    assert got.loc["u7", "branch"] == "V10_dentistry"
    # the fold is the crosswalk's own
    for t in text:
        assert a.fold_text(t) == l7a.fold(t)
    # a V23 unit whose registry types are not given would fall to Other unseen: refused
    with pytest.raises(a.GuardError):
        cw.collapse("V23", "Universidad Nacional", None)


def test_s08_span_counts_the_v1_labels_other_than_other():
    # V01 + V20 is two v2.1 domains; at v1 they are Technical and Other, and Other is not a
    # domain (the submitted analysis left it out of its key fields): span 1
    pubs = [
        {"pmid": 1, "year": 2020, "codes": ["V01", "V20"]},
        {"pmid": 2, "year": 2020, "codes": ["V01", "V08", "V09", "V05"]},
    ]
    cohort, occ, lab = tables(pubs)
    c = a.prepare_cohort(cohort, 2025)
    o = a.occurrence_table(occ, a.label_codes(lab), c)
    v1 = {"V01": "Technical_AI_Informatics", "V20": "Other", "V08": "General_Clinical_Medicine",
          "V09": "General_Clinical_Medicine", "V05": "Ophthalmology_Vision"}  # fmt: skip
    labels = lab.set_index("unit_id")["final_code"].map(v1)
    p = a.publication_table(c, o, unit_labels=labels, label_domains=a.V1_SPAN_LABELS)
    assert p.set_index("pmid")["span"].to_dict() == {1: 1, 2: 3}
    assert a.publication_table(c, o).set_index("pmid")["span"].to_dict() == {1: 2, 2: 4}
    with pytest.raises(a.GuardError, match="no unit label"):
        a.publication_table(c, o, unit_labels=labels.iloc[:1], label_domains=a.V1_SPAN_LABELS)


def test_deferred_domain_sensitivities_write_s05_and_s08_beside_the_others():
    pubs = random_pubs(seed=9, per_year=30)
    cohort, occ, lab = tables(pubs)
    s = settings(n_boot=5)
    codes = a.label_codes(lab)
    healthcare = codes.index[codes.eq("V23")][::2]
    v1 = pd.DataFrame({"unit_id": codes.index, "code": codes.to_numpy(),
                       "v1_label": "Technical_AI_Informatics", "branch": "table"})  # fmt: skip
    out, rows = a.deferred_domain_sensitivities(cohort, occ, codes, s, ISET, healthcare, v1)
    assert {r["sensitivity"] for r in rows} == {"s05_healthcare_v23", "s08_v1_crosswalk"}
    rec = out["a11_sensitivity/s05_healthcare_v23/recoded_units.csv"].iloc[0]
    assert rec["n_units"] == len(healthcare)
    # one v1 label everywhere: no paper spans two domains under s08
    span = out["a11_sensitivity/s08_v1_crosswalk/span_by_year.csv"]
    assert span["n_span_ge_2"].sum() == 0
    assert "a11_sensitivity/s08_v1_crosswalk/branch_counts.csv" in out


def test_the_annual_trend_recovers_a_known_slope_and_is_seeded():
    years = list(range(2016, 2026))
    x = np.asarray(years, dtype=float) - np.mean(years)
    p = 1 / (1 + np.exp(-(-0.5 + 0.2 * x)))
    n = pd.Series(10_000, index=years)
    k = pd.Series(np.rint(10_000 * p).astype(int), index=years)
    t = a.annual_share_trend(k, n, (2016, 2025), [20261303, 2016, 2025, 131], 50)
    assert t["estimable"] and t["log_odds_slope"] == pytest.approx(0.2, abs=2e-3)
    assert t["ci_low"] < np.exp(0.2) < t["ci_high"]
    assert t == a.annual_share_trend(k, n, (2016, 2025), [20261303, 2016, 2025, 131], 50)
    none = a.annual_share_trend(k * 0, n, (2016, 2025), [1, 2, 3, 4], 5)
    assert not none["estimable"] and math.isnan(none["odds_ratio_per_year"])


# --------------------------------------------------------------------------------------
# The driver's institution stage (spec section 8), on the synthetic world
# --------------------------------------------------------------------------------------

STAGE_FILES = {
    # spec 5.2 (network_v2_1)
    "a3_network/network_by_window.csv", "a3_network/partners_distribution.csv",
    "a3_network/top_institutions.csv", "a3_network/institutions_by_period.csv",
    "a3_network/submitted_network_by_period.csv",
    "a2_structure/windows.csv", "a2_structure/subsample_summary.csv",
    "a2_structure/subsample_differences.csv", "a4_null/null_by_window.csv",
    "a4_null/chains_by_window.csv", "a7_participation/tiers_by_window.csv",
    "a7_participation/retention.csv", "a7_participation/tier_transitions.csv",
    "a13_within_between/pairs_by_window.csv", "a13_within_between/same_domain_by_kind.csv",
    "a13_within_between/submitted_ties.csv", "a13_within_between/submitted_rebuild_check.json",
    "a13_within_between/institution_domain_network.csv",
    "a13_within_between/within_between_trend.json",
    # spec 6.2 (geofund_v2_1) and the driver's A10 network parts
    "a9_geography/who_region_map.csv", "a9_geography/leading_countries.json",
    "a9_geography/corresponding_author_coverage.json", "a9_geography/us_growth.json",
    "domain_composition/missingness_by_country.csv",
    "domain_composition/missingness_by_institution_type.csv",
    "a10_funding/strata_by_year.csv", "a10_funding/stratum_measures.csv",
    "a10_funding/network_by_stratum.csv", "a10_funding/network_by_stratum_size_matched.csv",
    "a10_funding/grant_reporting_by_year.csv", "a10_funding/grant_reporting_by_country.csv",
    # spec 7 (the integrator) and 8 (the driver)
    "a6_size/trend.json", "a6_size/logit_coefs.csv", "a6_size/standardized_by_year.csv",
    "a6_size/reference_size_distribution.csv", "a6_size_units_only/trend.json",
    "a5_mixing_reference/paper_level/pair_oe_by_window.csv",
    "a5_mixing_reference/paper_level/hub_by_window.csv",
    "a5_mixing_reference/unit_level/pair_oe_by_window.csv",
    "a5_within_between/block_reference/pair_oe_by_window.csv",
    "a5_within_between/block_reference/hub_by_window.csv", "a5_hub/hub_test.csv",
    "a5_hub/group_C/paper_level/hub_by_window.csv",
    "a5_hub/group_C/block_reference/hub_by_window.csv",
    "a11_sensitivity/s05_healthcare_v23/trend.json", "a11_sensitivity/s08_v1_crosswalk/trend.json",
    "a11_sensitivity/s08_v1_crosswalk/branch_counts.csv", "a11_sensitivity/summary_deferred.csv",
    "a11_sensitivity/network_material_change.csv",
    "a11_sensitivity/s12_corresponding_author/not_run.json", "summary_quantities.csv",
}  # fmt: skip


def _run_stage(root, cfg, out, label="provisional", workers=1, **kw):
    drv = _load_driver()
    kw = {"n_samples": 10, "settings_override": FAST, "check_clean": False} | kw
    return drv.run_institutions(root, cfg, label, out=out, workers=workers, **kw), drv


def _files(folder: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(folder)): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file() and p.name != "MANIFEST.json"
    }


def test_the_institution_stage_runs_once_per_label_in_scratch_mode(tmp_path):
    root, cfg = institution_world(tmp_path)
    out = tmp_path / "scratch"
    final, drv = _run_stage(root, cfg, out)
    assert final == out / "institutions_provisional"
    files = _files(final)
    assert STAGE_FILES <= set(files), sorted(STAGE_FILES - set(files))
    man = json.loads((final / "MANIFEST.json").read_text())
    assert man["label"] == "provisional" and man["scratch"] and man["l3_gate"] is None
    assert set(man["outputs_sha256"]) == set(files)
    for rel, digest in man["outputs_sha256"].items():
        assert hashlib.sha256(files[rel]).hexdigest() == digest
    il = CFG["institution_level"]["inputs"]
    for rel in (
        il["institutions"],
        il["countries"],
        il["funding"],
        il["ror_dump"],
        *il["submitted_graphs"],
    ):
        assert rel in man["inputs_sha256"]
    block = man["protocol_block"]
    assert block["accepted"] and block["every_item_decided"] and len(block["sha256"]) == 64
    # the accepted_by text names a person: kept out
    assert not names_the_first_author(json.dumps(block))
    assert man["seeds"]["block_reference"] == 20261305 != man["seeds"]["paper_level"]
    # the domain outputs this block does not change are the audited stage's, byte for byte
    audited = root / "outputs_v2/analysis_v2_1/audited"
    assert files["a6_size_units_only/trend.json"] == (audited / "a6_size/trend.json").read_bytes()
    assert files["a5_span/span_by_year.csv"] == (audited / "a5_span/span_by_year.csv").read_bytes()
    assert len(man["guards"]["domain_outputs_equal_audited"]) == len(
        json.loads((audited / "MANIFEST.json").read_text())["outputs_sha256"]
    )
    # the m of each family was written before any draw
    assert "a2_structure/windows.csv" in man["guards"]["a2_windows_written_before_draws"]
    # ... the funding strata's family included (a2 m_rule: "the three funding strata within a
    # window"; review fault: their m were only in network_by_stratum.csv, written after the
    # draws). One m per window across its three strata, the one network_by_stratum.csv used.
    win = pd.read_csv(io.BytesIO(files["a2_structure/windows.csv"]))
    win["stratum"] = win["stratum"].fillna("")
    sw = win.loc[win["stratum"].ne("")]
    assert set(sw["stratum"]) == set(drv.nw.FUNDING_STRATA)
    assert set(zip(sw["variant"], sw["family"], strict=True)) == {
        ("main", "pooled"), ("main", "period"), ("s02", "pooled")
    }  # fmt: skip
    assert sw.groupby("window")["m"].nunique(dropna=False).eq(1).all()
    assert (sw.groupby(["variant", "window"]).size() == 3).all()
    # m by the a2 rule on the smallest of the window's three main strata (review fault: an m
    # from another stratum, or from two of the three, went unseen)
    for _lab, g in sw.loc[sw["variant"].eq("main")].groupby("window"):
        m = drv.nw.common_m(g["n_rows"].tolist())
        want = m if m >= 100 else np.nan
        assert np.allclose(g["m"].to_numpy(dtype=float), want, equal_nan=True)
    assert sw["m"].notna().any()
    nbs = pd.read_csv(io.BytesIO(files["a10_funding/network_by_stratum.csv"]))
    sm = nbs.loc[nbs["basis"].eq("size_matched")].set_index(["variant", "window", "stratum"])["m"]
    got = sw.set_index(["variant", "window", "stratum"])["m"].reindex(sm.index)
    assert len(sm) and np.array_equal(got.to_numpy(), sm.to_numpy())
    keys = sw.set_index("stratum")["seed_key"].map(json.loads).map(lambda k: k[3])
    assert keys.reset_index().drop_duplicates().set_index("stratum")["seed_key"].to_dict() == {
        s: i for i, s in enumerate(drv.nw.FUNDING_STRATA)
    }
    a2 = win.loc[win["stratum"].eq("")]
    assert set(a2["family"]) <= {"period", "year", "rolling", "s01"}
    log = [json.loads(x) for x in (out / "runs.log").read_text().splitlines()]
    assert [(e["stage"], e["label"]) for e in log] == [("institutions", "provisional")]
    assert log[0]["manifest_sha256"] == drv.sha(final / "MANIFEST.json")
    # written once
    with pytest.raises(a.GuardError, match="written once"):
        _run_stage(root, cfg, out)
    # validated needs the L3 check's score
    with pytest.raises(a.GuardError, match="Inputs missing"):
        _run_stage(root, cfg, out, "validated")
    score = root / "outputs_v2/checks_v2_1/score/results.json"
    score.parent.mkdir(parents=True)
    gate = {"met": False, "share": 0.9, "plainly": "90.0% correct (weighted): below the target"}
    score.write_text(
        json.dumps({"institution": {"gate_target": "with_uday", "gate": {"with_uday": gate}}})
    )
    final_v, drv = _run_stage(root, cfg, out, "validated")
    man_v = json.loads((final_v / "MANIFEST.json").read_text())
    assert man_v["l3_gate"]["met"] is False and man_v["l3_gate"]["rule_applied"] == drv.GATE_RULE
    assert man_v["comparison"]["previous_label"] == "provisional"
    comp = pd.read_csv(final_v / "comparison_with_provisional.csv")
    assert len(comp) == len(pd.read_csv(final / "summary_quantities.csv"))
    # the same inputs, code and seeds: nothing changes between the labels
    assert not comp["material"].eq(True).any()
    inputs = pd.read_csv(final_v / "comparison_with_provisional_inputs.csv")
    assert inputs.loc[inputs["changed"], "input"].tolist() == [
        "outputs_v2/checks_v2_1/score/results.json"
    ]
    # frozen needs the L10 release record
    with pytest.raises(a.GuardError, match="Inputs missing"):
        _run_stage(root, cfg, out, "frozen")


def test_the_institution_stage_gives_the_same_outputs_with_one_and_three_workers(tmp_path):
    root, cfg = institution_world(tmp_path, seed=4)
    one, _ = _run_stage(root, cfg, tmp_path / "one", workers=1)
    three, _ = _run_stage(root, cfg, tmp_path / "three", workers=3)
    f1, f3 = _files(one), _files(three)
    assert set(f1) == set(f3)
    for rel in f1:
        if rel == "a4_null/chains_by_window.csv":  # its seconds column holds wall times
            a1, a3 = (pd.read_csv(io.BytesIO(f[rel])).drop(columns="seconds") for f in (f1, f3))
            assert a1.equals(a3)
        else:
            assert f1[rel] == f3[rel], rel


def _rewrite(root: Path, rel: str, edit) -> None:
    path = root / rel
    df = pd.read_parquet(path)
    edit(df).to_parquet(path)


@pytest.mark.parametrize(
    "key, edit, message",
    [
        ("countries", lambda d: d.assign(status="resolved", country_code="US"), "L8 manifest"),
        ("institutions", lambda d: d.iloc[::-1].reset_index(drop=True), "L3 assemble"),
        ("funding", lambda d: d.iloc[1:], "L9 manifest"),
    ],
)
def test_the_institution_stage_refuses_a_label_table_its_manifest_did_not_write(
    tmp_path, key, edit, message
):
    root, cfg = institution_world(tmp_path)
    _rewrite(root, CFG["institution_level"]["inputs"][key], edit)
    with pytest.raises(a.GuardError, match=message):
        _run_stage(root, cfg, tmp_path / "scratch")
    assert not (tmp_path / "scratch").exists()


def test_the_institution_stage_refuses_a_dump_other_than_l3s_and_domain_outputs_that_moved(
    tmp_path,
):
    root, cfg = institution_world(tmp_path)
    dump = root / CFG["institution_level"]["inputs"]["ror_dump"]
    good = dump.read_bytes()
    dump.write_bytes(good + b"\0")
    with pytest.raises(a.GuardError, match="md5"):
        _run_stage(root, cfg, tmp_path / "scratch")
    dump.write_bytes(good)
    # another bootstrap size than the audited run's: the domain outputs differ, the stage stops
    with pytest.raises(a.GuardError, match="differ from the audited stage"):
        _run_stage(root, cfg, tmp_path / "scratch", settings_override={"n_boot": 6})
    # an unaccepted block is refused before anything is read
    text = yaml.safe_load(cfg.read_text())
    text["institution_level"]["accepted_by"] = ""
    cfg.write_text(yaml.safe_dump(text))
    with pytest.raises(a.GuardError, match="not accepted"):
        _run_stage(root, cfg, tmp_path / "scratch")


def test_the_scratch_folder_lies_outside_the_project_and_fewer_samples_need_it(tmp_path):
    drv = _load_driver()
    cfg = ROOT / "config/analysis_v2_1.yaml"
    for out in (ROOT / "outputs_v2/x", ROOT / "data/x"):
        with pytest.raises(a.GuardError, match="outside the project"):
            drv.run_institutions(ROOT, cfg, "provisional", out=out, check_clean=False)
    with pytest.raises(a.GuardError, match="scratch run"):
        drv.run_institutions(ROOT, cfg, "provisional", n_samples=5, check_clean=False)
    with pytest.raises(a.GuardError, match="Unknown label"):
        drv.run_institutions(ROOT, cfg, "draft", out=tmp_path, check_clean=False)


def test_the_join_checks_name_each_fault():
    drv = _load_driver()
    units = pd.DataFrame({"unit_id": ["u1", "u2", "u3"]})
    inst = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3"],
            "institution_id": [_ror(1), "LOC-0001", None],
            "id_kind": ["ror", "local", "none"],
            "top_parent_id": [_ror(0), "LOC-0001", None],
        }
    )
    reg = pd.DataFrame({"local_id": ["LOC-0001"]})
    countries = pd.DataFrame({"unit_id": ["u1", "u2", "u3"]})
    dump = pd.DataFrame({"ror_id": [_ror(0), _ror(1)]})
    cohort = pd.DataFrame({"pmid": [1, 2]})
    funding = pd.DataFrame({"pmid": [1, 2]})
    assert drv.check_joins(units, inst, reg, countries, dump, funding, cohort) == []
    faults = drv.check_joins(
        units,
        inst.assign(top_parent_id=[_ror(5), "LOC-0002", None]),
        reg.assign(local_id="LOC-0009"),
        pd.concat([countries, countries.iloc[:1]]),
        dump.iloc[1:],
        funding.iloc[:1],
        cohort,
    )
    text = "; ".join(faults)
    wants = (
        "country table lists a unit more than once",
        "top parents are not in the dump",
        "local IDs are not in the local registry",
        "its own ID",
        "funding PMIDs",
    )
    for want in wants:
        assert want in text, want


def test_a_partial_folder_or_a_logged_label_blocks_that_label(tmp_path):
    """Write-once: a .partial folder left by a run, or a runs.log entry whose folder is gone,
    stops the label before anything is computed."""
    root, cfg = institution_world(tmp_path)
    out = tmp_path / "scratch"
    (out / "institutions_provisional.partial").mkdir(parents=True)
    with pytest.raises(a.GuardError, match="written once"):
        _run_stage(root, cfg, out)
    (out / "institutions_provisional.partial").rmdir()
    entry = {"stage": "institutions", "label": "provisional", "folder": "gone"}
    (out / "runs.log").write_text(json.dumps(entry) + "\n")
    with pytest.raises(a.GuardError, match="records an earlier provisional run"):
        _run_stage(root, cfg, out)
    assert sorted(p.name for p in out.iterdir()) == ["runs.log"]


def test_the_institution_stage_refuses_an_l9_manifest_built_on_another_cohort(tmp_path):
    root, cfg = institution_world(tmp_path)
    path = root / CFG["institution_level"]["inputs"]["l9_manifest"]
    man = json.loads(path.read_text())
    cohort = next(k for k in man["inputs_sha256"] if k.endswith("cohort.parquet"))
    man["inputs_sha256"][cohort] = "0" * 64
    path.write_text(json.dumps(man))
    with pytest.raises(a.GuardError, match="L9 manifest's cohort input"):
        _run_stage(root, cfg, tmp_path / "scratch")


def test_the_driver_checks_the_submitted_graphs_before_the_domain_steps(tmp_path, monkeypatch):
    root, cfg = institution_world(tmp_path)
    path = root / CFG["institution_level"]["inputs"]["submitted_graphs"][1]
    g = nx.read_graphml(path)
    u, v = next(iter(g.edges))
    g[u][v]["weight"] += 1
    nx.write_graphml(g, path)
    drv = _load_driver()

    def domain_steps(*args, **kwargs):
        raise AssertionError("a domain step ran before the rebuild check")

    monkeypatch.setattr(drv, "run_all", domain_steps)
    with pytest.raises(a.GuardError, match="does not equal its rebuild"):
        drv.run_institutions(
            root, cfg, "provisional", out=tmp_path / "scratch", workers=1, n_samples=10,
            settings_override=FAST, check_clean=False,
        )  # fmt: skip
    assert not (tmp_path / "scratch" / "institutions_provisional.partial").exists()


def test_the_strata_m_comes_from_the_smallest_of_the_three_strata():
    """a10 size_matching: m by the a2 rule on the smallest stratum in the window, reused by s02;
    a window with a stratum of fewer than two rows (or an m below 100) is not size-matched.
    Strata of 300, 500 and 150 rows in 2016: m = 0.9 x 150 = 135, two figures down, 130."""
    drv = _load_driver()
    labels = list(drv.nw.FUNDING_STRATA)
    sizes = {labels[0]: 300, labels[1]: 500, labels[2]: 150}
    pmids, strata = [], {}
    for lab, n in sizes.items():
        for _ in range(n):
            pmids.append(len(pmids) + 1)
            strata[pmids[-1]] = lab
    per = pd.DataFrame({"pmid": pmids, "year": 2016, "k": 1, "n_units": 1})
    per = per.assign(n_units_unidentified=0, unidentified_units=[()] * len(per))
    pn = pd.DataFrame({"pmid": pmids, "year": 2016, "node_id": "A"})
    periods = pd.DataFrame(
        {
            "period": ["2016-2019", "2020-2021", "2022-2023", "2024", "2025"],
            "start_year": [2016, 2020, 2022, 2024, 2025],
            "end_year": [2019, 2021, 2023, 2024, 2025],
        }
    )
    wins = drv.nw.window_list(periods, (2016, 2025))
    ns = SimpleNamespace(m_fraction=0.9, m_significant_figures=2, minimum_m=100, n_repeats=5)
    s02 = (pn.loc[pn["pmid"].ne(1)], per.loc[per["pmid"].ne(1)])
    pubs = {"main": (pn, per), "s02": s02}
    windows, m_of, keys = drv.a10_plan(pubs, pd.Series(strata), wins, ns)
    assert m_of[("pooled", "2016-2025")] == 130 and m_of[("period", "2016-2019")] == 130
    assert m_of[("period", "2020-2021")] is None  # no rows: not size-matched
    assert sorted({(k[0], k[2]) for k in keys}) == [
        ("main", "2016-2019"), ("main", "2016-2025"), ("s02", "2016-2025")
    ]  # fmt: skip
    rows = drv.a10_window_rows(windows, m_of, SimpleNamespace(**vars(ns), subsample_seed=20261301))
    pooled = rows.loc[rows["window"].eq("2016-2025") & rows["variant"].eq("main")]
    assert pooled["n_rows"].tolist() == [300, 500, 150] and (pooled["m"] == 130).all()
    assert pooled["sampling_fraction"].tolist() == [130 / 300, 130 / 500, 130 / 150]
    # a variant stratum smaller than the main m stops the stage instead of changing m
    small = per.loc[~(per["pmid"].map(strata).eq(labels[2]) & per["pmid"].gt(450))]
    with pytest.raises(a.GuardError, match="fewer than m = 130"):
        drv.a10_plan({"main": (pn, per), "s02": (pn, small)}, pd.Series(strata), wins, ns)


def test_each_funding_stratum_subsample_draws_its_own_stream():
    drv = _load_driver()
    labels = list(drv.nw.FUNDING_STRATA)
    win = {("main", "pooled", "2016-2025", s): f"window {s}" for s in labels}
    keys = list(win)
    ns = SimpleNamespace(n_repeats=7, subsample_seed=20261301)
    tasks = drv.a10_draw_tasks(win, {("pooled", "2016-2025"): 120}, keys, ns)
    assert [fn for fn, _ in tasks] == [drv.nw.subsample_draws] * 3
    assert [args for _, args in tasks] == [
        (f"window {s}", 120, 7, 20261301, (i,)) for i, s in enumerate(labels)
    ]


def _material_world() -> dict[str, pd.DataFrame]:
    """Two periods P1 and P2 under main and s02: the size-matched P1-to-P2 change and each
    period's null band, by hand."""
    windows = pd.DataFrame(
        [(v, "period", w, s) for v in ("main", "s02") for w, s in (("P1", 2016), ("P2", 2020))],
        columns=["variant", "family", "window", "start_year"],
    )
    diffs = pd.DataFrame(
        [
            ("main", "period", "P1", "P2", "lcc_share", 0.10, 0.05, 0.15),
            ("main", "period", "P1", "P2", "transitivity", -0.02, -0.04, 0.01),
            ("s02", "period", "P1", "P2", "lcc_share", 0.04, -0.01, 0.09),  # CI now holds 0
            ("s02", "period", "P1", "P2", "transitivity", -0.03, -0.05, 0.02),
        ],
        columns=["variant", "family", "window_from", "window_to", "metric", "mean_difference",
                 "p2_5", "p97_5"],
    )  # fmt: skip
    null = []
    for v in ("main", "s02"):
        for w in ("P1", "P2"):
            for metric in ("lcc_share", "n_components", "transitivity"):
                obs = 0.5 if not (v == "s02" and w == "P2" and metric == "lcc_share") else 0.9
                null.append((v, "period", w, "all", metric, obs, 0.4, 0.6))
    null = pd.DataFrame(
        null,
        columns=["variant", "family", "window", "null_rows", "metric", "observed", "band_lo",
                 "band_hi"],
    )  # fmt: skip
    return {
        "a2_structure/windows.csv": windows,
        "a2_structure/subsample_differences.csv": diffs,
        "a4_null/null_by_window.csv": null,
        "a3_network/network_by_window.csv": windows,
    }


def test_the_network_material_change_rule_by_hand():
    drv = _load_driver()
    t = drv.network_material_change(_material_world(), variants=("s02",))
    d = t.loc[t["rule"].eq("decided")].set_index("quantity")
    assert d.loc["size_matched_change:lcc_share", "material"]  # the CI now includes 0
    assert d.loc["size_matched_change:lcc_share", "reason"] == "null exclusion changed"
    assert not d.loc["size_matched_change:transitivity", "material"]
    b = t.loc[t["rule"].eq("network")]
    moved = b.loc[b["material"].eq(True)]
    cols = ["quantity", "window_main", "main_position", "sensitivity_position"]
    assert moved[cols].values.tolist() == [["band_position:lcc_share", "P2", "inside", "above"]]
    assert len(b) == 6 and b["material"].eq(False).sum() == 5


def test_stratum_measures_leave_out_unknown_counts_instead_of_counting_them_as_zero():
    """Review fault: a publication with no identified institution (k = 0) entered the A10 mean of
    n_institutions as 0, and one with no resolved country entered n_countries as 0, so a stratum
    with more unidentified or unresolved papers looked less collaborative. Both are now empty."""
    drv = _load_driver()
    per_pub_net = pd.DataFrame(
        {"pmid": [1, 2, 3], "year": [2016, 2016, 2017], "k": [2, 0, 3], "n_units": [2, 2, 4]}
    )
    strata = pd.Series(["US federal"] * 3, index=[1, 2, 3])
    pc = pd.DataFrame(
        {
            "pmid": [1, 2, 3],
            "n_countries": [2, 1, 0],
            "status": ["resolved", "resolved", "units_unresolved"],
        }
    )
    pubs = pd.DataFrame(
        {"pmid": [1, 2, 3], "n_units": [2, 2, 4], "in_network_series": True, "span": [1, 2, 3]}
    )
    upt = pd.DataFrame(
        {"pmid": [1, 2, 3], "has_within": [False, True, True], "has_between": [True, False, True]}
    )
    pp, per_inst = drv.stratum_inputs({}, strata, per_pub_net, pubs, upt, pc)
    pp = pp.set_index("pmid")
    assert pp.loc[1, "n_institutions"] == 2 and np.isnan(pp.loc[2, "n_institutions"])
    assert pp.loc[3, "n_institutions"] == 3
    assert pp.loc[1, "n_countries"] == 2 and pp.loc[2, "n_countries"] == 1
    assert np.isnan(pp.loc[3, "n_countries"])
    assert per_inst.empty
    # stratum_measures then reports the mean over the known counts and their number
    rows = gf_stratum_rows(pp.reset_index(), per_inst)
    assert rows.loc["n_institutions", "n"] == 2 and rows.loc["n_institutions", "mean"] == 2.5
    assert rows.loc["n_countries", "n"] == 2 and rows.loc["n_countries", "mean"] == 1.5


def gf_stratum_rows(per_pub: pd.DataFrame, per_inst: pd.DataFrame) -> pd.DataFrame:
    from ai_diabetology import geofund_v2_1 as gf

    m = gf.stratum_measures(per_pub, per_inst, [("pooled", "2016-2025", 2016, 2025)], n_boot=20)
    m = m.loc[m["level"].eq("publication") & m["stratum"].eq("US federal")]
    return m.set_index("measure")


def test_band_positions_and_the_comparison_between_labels():
    drv = _load_driver()
    assert drv.band_position(0.2, 0.3, 0.5) == "below"
    assert drv.band_position(0.4, 0.3, 0.5) == "inside"
    assert drv.band_position(0.6, 0.3, 0.5) == "above"
    assert drv.band_position(float("nan"), 0.3, 0.5) == "undefined"
    cols = ["quantity", "rule", "estimate", "lo", "hi", "position"]
    prev = pd.DataFrame(
        [
            ("q1", "decided", 0.2, 0.1, 0.3, ""),
            ("q2", "decided", 0.2, 0.1, 0.3, ""),
            ("b1", "network", 1, 0, 2, "inside"),
            ("b2", "network", 1, 0, 2, "inside"),
        ],
        columns=cols,
    )
    curr = prev.copy()
    curr.loc[0, ["estimate", "lo", "hi"]] = [0.05, -0.1, 0.2]  # its CI now includes 0
    curr.loc[2, "position"] = "below"
    comp = drv.compare_labels(prev, curr, "provisional", "validated").set_index("quantity")
    assert comp.loc["q1", "material"] and comp.loc["q1", "reason"] == "null exclusion changed"
    assert not comp.loc["q2", "material"]
    assert comp.loc["b1", "material"] and comp.loc["b1", "reason"] == "band position changed"
    assert not comp.loc["b2", "material"]
