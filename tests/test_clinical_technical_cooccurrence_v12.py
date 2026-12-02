"""Clinical and technical units on the same publication (scripts/revision/
clinical_technical_cooccurrence_v12.py), a derived number of manuscript v12. Each test comes from a
fault the number could carry:

- a "unit not specified" (V23) or procedural unit counted as a domain, or a publication counted
  twice in a group because two of its units share the group;
- "both" read as A and B and C, or the four exclusive measures not adding up to the publications;
- the populations drifting from the interdisciplinarity analysis (one-unit publications in the
  eligible population, publications outside the network series counted);
- the protocol's groups edited without the number noticing;
- a table that no longer reproduces the validated run's saved outputs (span, per-code presence,
  pair counts, the eight-group span of s09, the hub test's group C presence and its pairs with
  V01-V03) going out unnoticed; the first build said the run had saved no per-group presence,
  and missed a5_hub/group_C (verifier, 30 Nov 2026);
- a trend that is not the logistic slope, an adjusted trend that does not remove a rise due only to
  larger teams, or an interval that changes from one build to the next;
- the build reading another cohort, label table or run than the validated one, or touching the
  other files of derived_v12.

The tests on the real tables need the validated run and the frozen label tables, and skip
without them.
"""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from ai_diabetology import analysis_v2_1 as an
from ai_diabetology import mixing_v2_1 as mx

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/revision/clinical_technical_cooccurrence_v12.py"
RUN = ROOT / "outputs_v2/analysis_v2_1/institutions_validated"
WINDOW = (2016, 2025)
RULE = "at_least_2_units"
GROUPS = {
    "A": ("V01", "V02", "V03"),
    "B": ("V04", "V05", "V06", "V07"),
    "C": ("V08", "V09", "V10", "V11", "V12"),
    "D": ("V13", "V14", "V15", "V16", "V17"),
    "E": ("V18", "V19"),
    "F": ("V20",),
    "G": ("V21",),
    "H": ("V22",),
}

pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="needs the co-occurrence script")
needs_run = pytest.mark.skipif(
    not (
        (RUN / "MANIFEST.json").exists()
        and (ROOT / "data/labels_v2/cohort.parquet").exists()
        and (ROOT / "data/labels_v2/unit_occurrences.parquet").exists()
    ),
    reason="needs the validated run and the frozen label tables",
)


@pytest.fixture(scope="module")
def ctc():
    spec = importlib.util.spec_from_file_location("clinical_technical_cooccurrence_v12", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["clinical_technical_cooccurrence_v12"] = mod
    spec.loader.exec_module(mod)
    return mod


# --- synthetic tables ----------------------------------------------------------------------------

L1_COLUMNS = an.l1_cohort_columns()
UNIT_FLAG = an.unit_table_flag(L1_COLUMNS) or "in_unit_table"


def tables(pubs: list[dict], overrides: pd.DataFrame | None = None):
    """(cohort, occurrences, publication table) built by the analysis's own functions from
    publications given as dicts: pmid, year, units (a list of (unit_id, code), repeats allowed)
    and network (in the network series; default True). With overrides (unit_id, code), the
    units they name are adjudicated and take the override's code."""
    cohort, occ, codes = [], [], {}
    for p in pubs:
        for i, (u, code) in enumerate(p["units"]):
            occ.append({"pmid": str(p["pmid"]), "string_id": f"s{p['pmid']}_{i}", "unit_id": u})
            codes[u] = code
        n = len({u for u, _ in p["units"]})
        row = {
            "pmid": int(p["pmid"]),
            "year": int(p["year"]),
            "source": "cohort_may2026",
            "is_erratum": False,
            "is_preprint": False,
            "preprint_duplicate": False,
            "is_meeting_abstract": False,
            "is_retracted": False,
            "in_publication_series": True,
            "in_network_series": p.get("network", True),
            "n_raw_strings": len(p["units"]),
            "n_units": n,
            an.RETRACTION_NOTICE: False,
            an.DOI_DUPLICATE: None,
            UNIT_FLAG: n > 0,
        }
        for col in L1_COLUMNS:
            if col not in row:
                row[col] = False if col.startswith(("is_", "in_", "has_")) else None
        cohort.append(row)
    status = ["agreed"] * len(codes)
    if overrides is not None:
        named = set(overrides["unit_id"])
        status = ["adjudicated" if u in named else "agreed" for u in codes]
    labels = pd.DataFrame(
        {"unit_id": list(codes), "final_code": list(codes.values()), "status": status}
    )
    occurrences = pd.DataFrame(occ, columns=["pmid", "string_id", "unit_id"])
    c = an.prepare_cohort(pd.DataFrame(cohort), 2025)
    o = an.occurrence_table(occurrences, an.label_codes(labels, overrides), c)
    return c, o, an.publication_table(c, o)


def presence_of(ctc, pubs_spec: list[dict], overrides=None) -> pd.DataFrame:
    c, occ, pubs = tables(pubs_spec, overrides)
    return ctc.presence(occ, an.eligible(pubs, WINDOW, "all"), GROUPS)


CODES = [*an.DOMAINS, "V23", "UNRESOLVED"]


def random_spec(seed: int = 11) -> list[dict]:
    rng = np.random.default_rng(seed)
    spec, pmid = [], 1
    for y in range(2016, 2026):
        for _ in range(25 + 4 * (y - 2016)):
            k = int(rng.integers(1, 7))
            units = [(f"u{pmid}_{i}", CODES[int(rng.integers(0, len(CODES)))]) for i in range(k)]
            if k > 1 and rng.random() < 0.2:
                units.append(units[0])  # a unit listed twice
            spec.append(
                {"pmid": pmid, "year": y, "units": units, "network": bool(rng.random() > 0.05)}
            )
            pmid += 1
    return spec


@pytest.fixture(scope="module")
def synthetic(ctc):
    c, occ, pubs = tables(random_spec())
    net = an.eligible(pubs, WINDOW, "all")
    pres = ctc.presence(occ, net, GROUPS)
    tab = ctc.table(pres, pubs, WINDOW, RULE, (200, 5))
    return {"c": c, "occ": occ, "pubs": pubs, "pres": pres, "table": tab}


def run_files_from_analysis(ctc, s) -> dict[str, pd.DataFrame]:
    """The eight run outputs the table is checked against, written by the analysis's own
    functions from the same synthetic publications (the hub test's group C tables by the
    paper-level reference with group C run as one label, as the run's driver calls it)."""
    boot = (50, 3)
    pubs, occ, c = s["pubs"], s["occ"], s["c"]
    elig = an.eligible(pubs, WINDOW, RULE)
    settings = SimpleNamespace(n_boot=50, seed=3, descriptive=(1988, 2015), primary=WINDOW)
    comp = an.domain_composition(occ, pubs, settings)
    periods = pd.DataFrame(
        {
            "period": ["2016-2019", "2020-2023", "2024-2025", "2016-2025"],
            "start_year": [2016, 2020, 2024, 2016],
            "end_year": [2019, 2023, 2025, 2025],
        }
    )
    grouped = an.publication_table(c, occ, code_map=an.group_code_map(GROUPS))
    cmap, vocab = mx.merged_vocab(GROUPS["C"], "C")
    spec = mx.CurveballSpec(
        n_permutations=3, seed=1, burn_in_trades_per_row=1, thin_trades_per_row=1
    )
    hub = mx.paper_level_reference(occ, elig, periods, spec, vocab, cmap)
    return {
        ctc.SPAN: an.span_by_year(elig, WINDOW, boot),
        ctc.DENOMINATOR: an.eligibility_coverage(
            pubs, WINDOW, (RULE, "at_least_1_domain_unit", "all"), boot
        ),
        ctc.CODE_PRESENCE: comp["pub_share_by_code_year.csv"],
        ctc.MISSINGNESS: comp["missingness_by_year.csv"],
        ctc.PAIRS: an.domain_pairs(occ, elig, periods)["pair_counts_by_window.csv"],
        ctc.GROUP_SPAN: an.span_by_year(an.eligible(grouped, WINDOW, RULE), WINDOW, boot),
        ctc.HUB_PRESENCE: hub["hub_by_window.csv"],
        ctc.HUB_PAIRS: hub["pair_oe_by_window.csv"],
    }


def check(ctc, s, files):
    return ctc.check_against_run(s["table"], s["pres"], s["pubs"], WINDOW, RULE, GROUPS, files)


# --- presence and the measures -------------------------------------------------------------------


def test_v23_and_procedural_units_carry_no_domain(ctc):
    pres = presence_of(
        ctc,
        [
            {"pmid": 1, "year": 2016, "units": [("a", "V23"), ("b", "UNRESOLVED")]},
            {"pmid": 2, "year": 2016, "units": [("c", "V23"), ("d", "V01")]},
        ],
    )
    f = ctc.flags(pres).set_index(pres["pmid"])
    assert not f.loc[1, "any_domain_unit"] and f.loc[1, "neither"]
    assert f.loc[2, "any_domain_unit"] and f.loc[2, "A_not_BC"]


def test_two_units_of_one_group_and_a_unit_listed_twice_count_once(ctc):
    pres = presence_of(
        ctc,
        [
            {
                "pmid": 1,
                "year": 2016,
                "units": [("a", "V01"), ("a", "V01"), ("b", "V02"), ("c", "V04")],
            }
        ],
    )
    assert pres["n_units"].iloc[0] == 3 and pres["n_domains"].iloc[0] == 3
    f = ctc.flags(pres)
    assert f.iloc[0][["A", "BC", "A_and_BC", "V01_and_BC", "A_and_B"]].all()
    assert not f.iloc[0]["A_and_C"]


@pytest.mark.parametrize(
    "codes, expected",
    [
        (["V01", "V04"], "A_and_BC"),  # A with B
        (["V03", "V12"], "A_and_BC"),  # A with C
        (["V02", "V05", "V09"], "A_and_BC"),  # A with B and C
        (["V01", "V13"], "A_not_BC"),  # A with a group-D domain
        (["V04", "V08"], "BC_not_A"),  # B and C without A
        (["V13", "V20"], "neither"),
        (["V23"], "neither"),
    ],
)
def test_the_four_exclusive_measures(ctc, codes, expected):
    pres = presence_of(
        ctc, [{"pmid": 1, "year": 2020, "units": [(f"u{i}", c) for i, c in enumerate(codes)]}]
    )
    f = ctc.flags(pres).iloc[0]
    assert [m for m in ctc.PARTITION if f[m]] == [expected]


def test_v01_alone_and_a_with_b_or_c_only(ctc):
    pres = presence_of(
        ctc,
        [
            {"pmid": 1, "year": 2020, "units": [("a", "V02"), ("b", "V04")]},  # A (not V01) + B
            {"pmid": 2, "year": 2020, "units": [("c", "V01"), ("d", "V10")]},  # V01 + C
        ],
    )
    f = ctc.flags(pres).set_index(pres["pmid"])
    assert f.loc[1, "A_and_B"] and not f.loc[1, "A_and_C"] and not f.loc[1, "V01_and_BC"]
    assert f.loc[2, "A_and_C"] and not f.loc[2, "A_and_B"] and f.loc[2, "V01_and_BC"]


def test_each_measure_matches_its_definition_on_random_publications(ctc, synthetic):
    """Every measure, the non-exclusive ones included (any A; any B or C; V01 with B or C; A with
    B; A with C), against its definition written out on each publication's set of codes. Fault
    (verifier, 30 Nov 2026): only the partition and a few single-publication cases were tested,
    so "B or C" read as B alone, A read as V01 alone or "A with C" read as A with C and no B went
    unnoticed."""
    occ, pres = synthetic["occ"], synthetic["pres"]
    sets = occ.groupby("pmid")["code"].agg(set)
    expected = {
        "any_domain_unit": lambda s: bool(s & set(an.DOMAINS)),
        "A": lambda s: bool(s & {"V01", "V02", "V03"}),
        "BC": lambda s: bool(s & {"V04", "V05", "V06", "V07", "V08", "V09", "V10", "V11", "V12"}),
        "A_and_BC": lambda s: expected["A"](s) and expected["BC"](s),
        "A_not_BC": lambda s: expected["A"](s) and not expected["BC"](s),
        "BC_not_A": lambda s: expected["BC"](s) and not expected["A"](s),
        "neither": lambda s: not expected["A"](s) and not expected["BC"](s),
        "V01_and_BC": lambda s: "V01" in s and expected["BC"](s),
        "A_and_B": lambda s: expected["A"](s) and bool(s & {"V04", "V05", "V06", "V07"}),
        "A_and_C": lambda s: expected["A"](s) and bool(s & {"V08", "V09", "V10", "V11", "V12"}),
    }
    assert set(expected) == set(ctc.MEASURES)
    f = ctc.flags(pres).set_index(pres["pmid"].to_numpy())
    seen = dict.fromkeys(expected, 0)
    for pmid in f.index:
        codes = sets.get(pmid, set())
        for m, rule in expected.items():
            assert bool(f.loc[pmid, m]) == rule(codes), (pmid, m, sorted(codes))
            seen[m] += int(rule(codes))
    # the random publications exercise every measure, and A with B differs from A with C
    assert all(v > 0 for v in seen.values()), seen
    assert (f["A_and_B"] != f["A_and_C"]).any() and (f["A_and_B"] & f["A_and_C"]).any()


def test_the_audit_override_decides_the_domain(ctc):
    spec = [{"pmid": 1, "year": 2020, "units": [("a", "V01"), ("b", "V13")]}]
    assert ctc.flags(presence_of(ctc, spec)).iloc[0]["A_not_BC"]
    overrides = pd.DataFrame({"unit_id": ["b"], "code": ["V08"]})
    assert ctc.flags(presence_of(ctc, spec, overrides)).iloc[0]["A_and_BC"]


def test_the_populations_are_those_of_the_analysis(ctc):
    spec = [
        {"pmid": 1, "year": 2016, "units": [("a", "V01")]},  # one unit: network series only
        {"pmid": 2, "year": 2016, "units": [("b", "V01"), ("c", "V04")]},
        {"pmid": 3, "year": 2016, "units": [("d", "V01"), ("e", "V04")], "network": False},
        {"pmid": 4, "year": 2015, "units": [("f", "V01"), ("g", "V04")]},  # outside the window
        {"pmid": 5, "year": 2016, "units": []},  # no unit: network series, no domain
    ]
    c, occ, pubs = tables(spec)
    pres = ctc.presence(occ, an.eligible(pubs, WINDOW, "all"), GROUPS)
    tab = ctc.table(pres, pubs, WINDOW, RULE, (50, 1))
    row = tab.set_index(["population", "year", "measure"])
    assert row.loc[("network_series", "2016", "A"), ["n_publications", "n_with"]].tolist() == [3, 2]
    assert row.loc[("eligible", "2016", "A"), ["n_publications", "n_with"]].tolist() == [1, 1]
    assert row.loc[("network_series", "2016", "neither"), "n_with"] == 1
    assert row.loc[("network_series", "2017", "A"), "n_publications"] == 0
    assert np.isnan(row.loc[("network_series", "2017", "A"), "share"])


def test_shares_carry_the_analysis_wilson_and_bootstrap_intervals(ctc, synthetic):
    tab = synthetic["table"]
    assert list(tab.columns) == ctc.COLUMNS
    for r in tab.loc[tab["n_publications"] > 0].sample(30, random_state=1).itertuples():
        assert r.share == r.n_with / r.n_publications
        assert (r.wilson_lo, r.wilson_hi) == an.wilson_clipped(r.n_with, r.n_publications)
        assert (r.boot_lo, r.boot_hi) == an.bootstrap_proportion(
            r.n_with, r.n_publications, (200, 5)
        )
    for (pop, year), g in tab.groupby(["population", "year"]):
        part = g.set_index("measure").loc[list(ctc.PARTITION), "n_with"].sum()
        assert part == g["n_publications"].iloc[0], (pop, year)
    pooled = tab.loc[tab["year"] == "2016-2025"].set_index(["population", "measure"])["n_with"]
    yearly = tab.loc[tab["year"] != "2016-2025"].groupby(["population", "measure"])["n_with"].sum()
    assert (pooled.sort_index() == yearly.sort_index()).all()


def test_the_groups_must_be_those_the_question_names(ctc):
    assert ctc.check_groups(GROUPS)["C"] == GROUPS["C"]
    moved = {**GROUPS, "B": ("V04", "V05", "V06"), "D": (*GROUPS["D"], "V07")}
    with pytest.raises(an.GuardError, match="groups A-C"):
        ctc.check_groups(moved)


# --- the checks against the run ------------------------------------------------------------------


def test_a_table_equal_to_the_runs_outputs_passes_every_check(ctc, synthetic):
    passed = check(ctc, synthetic, run_files_from_analysis(ctc, synthetic))
    assert len(passed) == 9


def _bump(df: pd.DataFrame, where: pd.Series, col: str) -> pd.DataFrame:
    df = df.copy()
    df.loc[where.to_numpy(), col] += 1
    return df


@pytest.mark.parametrize(
    "rel, column, select, message",
    [
        ("SPAN", "n_eligible", lambda d: d["year"].astype(str) == "2019", "Eligible publications"),
        ("SPAN", "n_span_ge_3", lambda d: d["year"].astype(str) == "2025", "three or more domains"),
        (
            "DENOMINATOR",
            "n_eligible",
            lambda d: (d["rule"] == "at_least_1_domain_unit") & (d["year"].astype(str) == "2018"),
            "domain-bearing unit",
        ),
        (
            "MISSINGNESS",
            "n_no_domain_unit",
            lambda d: d["year"].astype(str) == "2021",
            "domain-bearing unit",
        ),
        (
            "CODE_PRESENCE",
            "n_with_code",
            lambda d: (d["code"] == "V09") & (d["year"].astype(str) == "2022"),
            "with V09",
        ),
        (
            "PAIRS",
            "n_papers_pair",
            lambda d: (d["domain_a"] == "V01") & (d["domain_b"] == "V04"),
            "n_papers_pair",
        ),
        (
            "GROUP_SPAN",
            "n_span_ge_2",
            lambda d: d["year"].astype(str) == "2016",
            "two or more groups",
        ),
        (
            "HUB_PRESENCE",
            "observed",
            lambda d: (
                (d["domain"] == "C")
                & (d["statistic"] == "papers_with_domain")
                & (d["window"] == "2020-2023")
            ),
            "unit of group C",
        ),
        (
            "HUB_PAIRS",
            "observed",
            lambda d: (
                (d["domain_a"] == "V03") & (d["domain_b"] == "C") & (d["window"] == "2016-2025")
            ),
            "V01, V02 or V03 unit and a unit of group C",
        ),
    ],
)
def test_each_saved_output_that_drifts_stops_the_build(
    ctc, synthetic, rel, column, select, message
):
    files = run_files_from_analysis(ctc, synthetic)
    key = getattr(ctc, rel)
    files[key] = _bump(files[key], select(files[key]), column)
    with pytest.raises(an.GuardError, match=message):
        check(ctc, synthetic, files)


def test_group_c_presence_is_compared_with_the_hub_tables(ctc, synthetic):
    """The hub tables count group C's presence and its pairs with V01-V03; the synthetic check
    must actually compare non-zero counts in every window."""
    files = run_files_from_analysis(ctc, synthetic)
    hub = files[ctc.HUB_PRESENCE]
    c = hub.loc[(hub["domain"] == "C") & (hub["statistic"] == "papers_with_domain")]
    assert set(c["window"]) == {"2016-2019", "2020-2023", "2024-2025", "2016-2025"}
    assert (c["observed"] > 0).all()
    pe = synthetic["pres"].loc[an.eligible(synthetic["pubs"], WINDOW, RULE).index]
    pooled = c.set_index("window").loc["2016-2025"]
    assert pooled["observed"] == pe["C"].sum() and pooled["n_eligible"] == len(pe)
    # group C read as B (a presence on the wrong group) is caught
    swapped = synthetic["pres"].assign(C=synthetic["pres"]["B"])
    with pytest.raises(an.GuardError, match="group C|groups"):
        ctc.check_against_run(
            synthetic["table"], swapped, synthetic["pubs"], WINDOW, RULE, GROUPS, files
        )


def test_a_group_map_other_than_the_runs_fails_the_group_span_check(ctc, synthetic):
    files = run_files_from_analysis(ctc, synthetic)
    pubs, occ = synthetic["pubs"], synthetic["occ"]
    other = {**GROUPS, "A": ("V01", "V02"), "D": (*GROUPS["D"], "V03")}
    pres = ctc.presence(occ, an.eligible(pubs, WINDOW, "all"), other)
    tab = ctc.table(pres, pubs, WINDOW, RULE, (200, 5))
    with pytest.raises(an.GuardError, match="groups"):
        ctc.check_against_run(tab, pres, pubs, WINDOW, RULE, other, files)


# --- the trend -----------------------------------------------------------------------------------


def _frame(rows: list[tuple[int, str, int, int]]) -> tuple[pd.DataFrame, pd.Series]:
    """(year, stratum, publications, with the outcome) cells -> publications and outcome."""
    years, strata, out = [], [], []
    for y, s, n, k in rows:
        years += [y] * n
        strata += [s] * n
        out += [True] * k + [False] * (n - k)
    g = pd.DataFrame({"year": years, "size_stratum": strata})
    return g, pd.Series(out, index=g.index)


def test_the_odds_ratio_per_year_is_the_logistic_slope(ctc):
    # two consecutive years in one stratum: the slope is the log of the two years' odds ratio
    g, y = _frame([(2016, "2", 200, 40), (2017, "2", 300, 90)])
    t = ctc.trend(g, y, WINDOW, n_boot=50, seed=1)
    expected = (90 / 210) / (40 / 160)
    assert np.isclose(t["unadjusted"]["odds_ratio_per_year"], expected, rtol=1e-6)
    assert np.isclose(t["adjusted_for_size_strata"]["odds_ratio_per_year"], expected, rtol=1e-6)
    # one stratum: the two models are the same model, and on the same resamples their intervals
    # are the same (fault: an interval built from other slopes than the estimate's model)
    u, a = t["unadjusted"], t["adjusted_for_size_strata"]
    assert u["boot_n"] == a["boot_n"] == 50
    for end in ("odds_ratio_boot_lo", "odds_ratio_boot_hi"):
        assert np.isclose(u[end], a[end], rtol=1e-6)


def test_the_adjusted_trend_removes_a_rise_due_only_to_larger_teams(ctc):
    # within each size stratum the share never changes (20% and 60%); only the mix of sizes moves
    rows = []
    for i, y in enumerate(range(2016, 2026)):
        rows += [(y, "2", 100, 20), (y, "8+", 10 + 20 * i, (10 + 20 * i) * 3 // 5)]
    g, y = _frame(rows)
    t = ctc.trend(g, y, WINDOW, n_boot=200, seed=2)
    u, a = t["unadjusted"], t["adjusted_for_size_strata"]
    assert u["odds_ratio_boot_lo"] > 1.05
    assert abs(a["odds_ratio_per_year"] - 1) < 1e-4
    assert a["odds_ratio_boot_lo"] < 1 < a["odds_ratio_boot_hi"]
    assert np.isclose(a["stratum_log_odds"]["stratum[8+]"], np.log(1.5 / 0.25), rtol=1e-4)
    # standardized to a fixed size mix, every year has the same share
    std = [r["standardized_share"] for r in t["standardized_by_year"]]
    assert np.allclose(std, std[0], atol=1e-6)


def test_the_trend_interval_is_seeded_and_covers_the_estimate(ctc):
    rng = np.random.default_rng(4)
    rows = [(y, s, 40, int(rng.integers(5, 30))) for y in range(2016, 2026) for s in an.STRATA]
    g, y = _frame(rows)
    a = ctc.trend(g, y, WINDOW, n_boot=100, seed=9)
    b = ctc.trend(g, y, WINDOW, n_boot=100, seed=9)
    c = ctc.trend(g, y, WINDOW, n_boot=100, seed=10)
    assert a == b
    # the seed must reach the resamples, not only the record (fault: a == c except for "seed")
    for model in ("unadjusted", "adjusted_for_size_strata"):
        assert a[model]["odds_ratio_boot_lo"] != c[model]["odds_ratio_boot_lo"]
    for model in ("unadjusted", "adjusted_for_size_strata"):
        m = a[model]
        assert m["odds_ratio_boot_lo"] < m["odds_ratio_per_year"] < m["odds_ratio_boot_hi"]
        assert m["boot_n"] == 100
    assert a["boot_skipped_missing_level"] == 0


def test_a_resample_that_empties_a_year_is_skipped_and_counted(ctc):
    # 2016 holds one publication, so about a third of the resamples leave it out
    rows = [(2016, "2", 1, 0)]
    rows += [(y, s, 30, 10) for y in range(2017, 2026) for s in an.STRATA]
    g, y = _frame(rows)
    t = ctc.trend(g, y, WINDOW, n_boot=60, seed=3)
    skipped = t["boot_skipped_missing_level"]
    assert 5 < skipped < 60
    assert t["unadjusted"]["boot_n"] == 60 - skipped
    assert t["adjusted_for_size_strata"]["boot_n"] + t["boot_level_pattern_changed"] == 60 - skipped


def test_a_publication_without_a_stratum_or_outside_the_window_stops_the_trend(ctc):
    g, y = _frame([(2016, "2", 10, 3), (2026, "2", 10, 3)])
    with pytest.raises(an.GuardError, match="year in the window"):
        ctc.trend(g, y, WINDOW, n_boot=5)


# --- inputs and the run --------------------------------------------------------------------------


def sha_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def test_inputs_must_be_the_files_the_validated_run_read(ctc, tmp_path):
    paths = {}
    for key in ctc.INPUT_KEYS:
        paths[key] = tmp_path / f"{key}.bin"
        paths[key].write_text(key)
    man = {"inputs_sha256": {f"{key}.bin": sha_text(key) for key in ctc.INPUT_KEYS}}
    assert ctc.check_inputs(tmp_path, paths, man) == man["inputs_sha256"]
    paths["overrides"].write_text("another audit")
    with pytest.raises(an.GuardError, match="overrides.bin differs from the file the run read"):
        ctc.check_inputs(tmp_path, paths, man)


def test_only_the_validated_run_is_accepted(ctc, tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    good = {"stage": "institutions", "label": "validated", "scratch": False}
    for bad in ({"label": "provisional"}, {"scratch": True}, {"stage": "audited"}):
        (run / "MANIFEST.json").write_text(json.dumps(good | bad))
        with pytest.raises(an.GuardError, match="not the validated institution-level run"):
            ctc.run_manifest(tmp_path, "run")


def test_the_runs_outputs_must_be_the_files_it_wrote(ctc, tmp_path):
    run = tmp_path / "run"
    for rel in ctc.RUN_FILES:
        (run / rel).parent.mkdir(parents=True, exist_ok=True)
        (run / rel).write_text(rel)
    man = {"outputs_sha256": {rel: sha_text(rel) for rel in ctc.RUN_FILES}}
    assert set(ctc.check_run_outputs(tmp_path, man, "run")) == {f"run/{r}" for r in ctc.RUN_FILES}
    (run / ctc.PAIRS).write_text("edited")
    with pytest.raises(an.GuardError, match="pair_counts_by_window.csv is not the file"):
        ctc.check_run_outputs(tmp_path, man, "run")


# --- the real tables -----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def built(ctc):
    return ctc.build()


@needs_run
def test_eligible_counts_per_year_equal_the_span_table(built):
    tab = built["table"]
    span = pd.read_csv(RUN / "a5_span/span_by_year.csv")
    mine = tab.loc[(tab["population"] == "eligible") & (tab["measure"] == "A")]
    mine = mine.set_index("year")["n_publications"]
    theirs = span.assign(year=span["year"].astype(str)).set_index("year")["n_eligible"]
    assert len(mine) == 11 and mine.to_dict() == theirs.to_dict()


@needs_run
def test_real_table_shape_and_the_audited_labels(built, ctc):
    tab = built["table"]
    years = [str(y) for y in range(2016, 2026)] + ["2016-2025"]
    assert len(tab) == 2 * len(years) * len(ctc.MEASURES)
    for (pop, measure), g in tab.groupby(["population", "measure"]):
        assert list(g["year"]) == years, (pop, measure)
    rec = built["record"]
    run_man = json.loads((RUN / "MANIFEST.json").read_text())
    assert rec["labeling_guards"]["overrides_applied"] == run_man["guards"]["overrides_applied"]
    assert rec["labeling_guards"]["overrides_applied"] > 0
    assert rec["inputs_equal_the_run"] is True and len(rec["checks_passed"]) == 9
    # every eligible publication is in the network series: no count can be larger in (ii)
    t = tab.set_index(["population", "year", "measure"])["n_with"]
    assert (t.xs("eligible") <= t.xs("network_series")).all()


@needs_run
def test_the_real_trend(built):
    t = built["trend"]
    elig = built["table"].query("population == 'eligible' and year == '2016-2025'")
    assert t["n_publications"] == int(elig["n_publications"].iloc[0])
    assert t["n_with_outcome"] == int(elig.set_index("measure").loc["A_and_BC", "n_with"])
    for model in ("unadjusted", "adjusted_for_size_strata"):
        m = t[model]
        assert m["main_fit_converged"] and m["boot_n"] >= 990
        assert m["odds_ratio_boot_lo"] < m["odds_ratio_per_year"] < m["odds_ratio_boot_hi"]
    assert t["adjusted_for_size_strata"]["structural_zero_strata"] == []


@needs_run
def test_main_writes_the_table_and_its_manifest_only(ctc, built, tmp_path):
    (tmp_path / "MANIFEST.json").write_text("another script's manifest")
    ctc.main(["--out", str(tmp_path)])
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        ["MANIFEST.json", ctc.TABLE, ctc.MANIFEST]
    )
    assert (tmp_path / "MANIFEST.json").read_text() == "another script's manifest"
    man = json.loads((tmp_path / ctc.MANIFEST).read_text())
    run_man = json.loads((RUN / "MANIFEST.json").read_text())
    assert man["script"] == "scripts/revision/clinical_technical_cooccurrence_v12.py"
    assert man["script_sha256"] == hashlib.sha256(SCRIPT.read_bytes()).hexdigest()
    assert man["run_label"] == "validated" and man["run_commit"] == run_man["commit"]
    for rel, digest in man["inputs_sha256"].items():
        assert run_man["inputs_sha256"][rel] == digest
    assert (
        man["outputs_sha256"][ctc.TABLE]
        == hashlib.sha256((tmp_path / ctc.TABLE).read_bytes()).hexdigest()
    )
    saved = pd.read_csv(tmp_path / ctc.TABLE, dtype={"year": str})
    pd.testing.assert_frame_equal(saved, built["table"], check_dtype=False)
    assert man["results"]["trend"]["n_boot"] == 1000


@needs_run
def test_the_saved_output_equals_a_rebuild(ctc, built, tmp_path):
    """A stale table under outputs_v2 (inputs or script changed since it was written) fails."""
    saved = ROOT / ctc.OUT
    if not (saved / ctc.TABLE).exists():
        pytest.skip("the derived number has not been written yet")
    ctc.write(built, tmp_path)
    assert (saved / ctc.TABLE).read_bytes() == (tmp_path / ctc.TABLE).read_bytes()
    old = json.loads((saved / ctc.MANIFEST).read_text())["results"]["trend"]
    new = json.loads((tmp_path / ctc.MANIFEST).read_text())["results"]["trend"]
    assert old == new
