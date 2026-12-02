"""Units per publication by year (scripts/revision/units_per_publication_v12.py), a derived
number of manuscript v12. Each test comes from a fault the number could carry:

- a publication's units counted by another rule than the analysis's paper size (a unit listed
  twice counted twice, or the count written again in the script instead of taken from
  analysis_v2_1);
- the eligible publications per year drifting from the interdisciplinarity analysis
  (a5_span/span_by_year.csv), or any of the other three saved outputs the table repeats;
- "five or more units" cutting through one of the analysis's size strata;
- the table computed on another cohort or label table than the validated run's, or checked
  against a run that is not the validated one;
- a trend that is not the slope of the yearly means, or an interval that changes from one build
  to the next.

The tests on the real tables need the validated run and the frozen label tables, and skip
without them.
"""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ai_diabetology import analysis_v2_1 as an

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/revision/units_per_publication_v12.py"
RUN = ROOT / "outputs_v2/analysis_v2_1/institutions_validated"
WINDOW = (2016, 2025)
RULE = "at_least_2_units"

pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="needs units_per_publication_v12.py")
needs_run = pytest.mark.skipif(
    not (
        (RUN / "MANIFEST.json").exists()
        and (ROOT / "data/labels_v2/cohort.parquet").exists()
        and (ROOT / "data/labels_v2/unit_occurrences.parquet").exists()
    ),
    reason="needs the validated run and the frozen label tables",
)


@pytest.fixture(scope="module")
def upp():
    spec = importlib.util.spec_from_file_location("units_per_publication_v12", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["units_per_publication_v12"] = mod
    spec.loader.exec_module(mod)
    return mod


# --- synthetic tables ----------------------------------------------------------------------------

L1_COLUMNS = an.l1_cohort_columns()
UNIT_FLAG = an.unit_table_flag(L1_COLUMNS) or "in_unit_table"


def publication_table(pubs: list[dict]) -> pd.DataFrame:
    """The analysis's publication table from publications given as dicts: pmid, year, units (the
    unit ids as listed, repeats allowed) and network (in the network series; default True)."""
    cohort, occ, codes = [], [], {}
    for p in pubs:
        for i, u in enumerate(p["units"]):
            occ.append({"pmid": str(p["pmid"]), "string_id": f"s{p['pmid']}_{i}", "unit_id": u})
            codes[u] = "V01"
        n = len(set(p["units"]))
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
    labels = pd.DataFrame(
        {"unit_id": list(codes), "final_code": list(codes.values()), "status": "agreed"}
    )
    occurrences = pd.DataFrame(occ, columns=["pmid", "string_id", "unit_id"])
    c = an.prepare_cohort(pd.DataFrame(cohort), 2025)
    return an.publication_table(c, an.occurrence_table(occurrences, an.label_codes(labels), c))


def sized(pmid: int, year: int, k: int, **kw) -> dict:
    return {"pmid": pmid, "year": year, "units": [f"u{pmid}_{i}" for i in range(k)], **kw}


def every_year(sizes_by_year: dict[int, list[int]]) -> pd.DataFrame:
    pubs, pmid = [], 1
    for year, sizes in sizes_by_year.items():
        for k in sizes:
            pubs.append(sized(pmid, year, k))
            pmid += 1
    return publication_table(pubs)


def consistent_run_files(upp, pubs: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """The four run outputs the table is checked against, written from the same publications."""
    years = [str(y) for y in range(WINDOW[0], WINDOW[1] + 1)]
    pooled = f"{WINDOW[0]}-{WINDOW[1]}"
    net = an.eligible(pubs, WINDOW, "all")
    elig = an.eligible(pubs, WINDOW, RULE)

    def rows_of(g: pd.DataFrame, label: str) -> pd.DataFrame:
        return g if label == pooled else g.loc[g["year"] == int(label)]

    span, den, strata = [], [], []
    for label in [*years, pooled]:
        e, n = rows_of(elig, label), rows_of(net, label)
        span.append({"year": label, "n_eligible": len(e)})
        den.append({"rule": "all", "year": label, "network_series": len(n), "n_eligible": len(n)})
        den.append({"rule": RULE, "year": label, "network_series": len(n), "n_eligible": len(e)})
        for s in an.STRATA:
            strata.append(
                {"year": label, "stratum": s, "n_eligible": int((e["size_stratum"] == s).sum())}
            )
    funding = []
    for k, name in enumerate(("a", "b", "c")):
        g = net.iloc[k::3]
        funding.append(
            {
                "family": "pooled",
                "window": pooled,
                "stratum": name,
                "level": "publication",
                "measure": "n_units",
                "n": len(g),
                "mean": g["n_units"].mean(),
            }
        )
    return {
        upp.SPAN: pd.DataFrame(span),
        upp.DENOMINATOR: pd.DataFrame(den),
        upp.STRATA_SHARES: pd.DataFrame(strata),
        upp.FUNDING_MEASURES: pd.DataFrame(funding),
    }


@pytest.fixture(scope="module")
def synthetic():
    rng = np.random.default_rng(7)
    return every_year(
        {y: [int(k) for k in rng.integers(1, 12, 30 + 3 * (y - 2016))] for y in range(2016, 2026)}
    )


# --- the count and the two populations -----------------------------------------------------------


def test_units_are_the_analysis_paper_size_and_a_repeated_unit_counts_once(upp):
    pubs = publication_table(
        [
            {"pmid": 1, "year": 2016, "units": ["a", "a", "b"]},  # a unit listed twice: 2 units
            sized(2, 2016, 6),
            sized(3, 2016, 1),  # one unit: in the network series, not eligible
            {"pmid": 4, "year": 2016, "units": []},  # no unit: counted with 0 units
            sized(5, 2016, 9, network=False),  # outside the network series: never counted
            sized(6, 2017, 5),
            sized(7, 2015, 8),  # before the window
        ]
    )
    table = upp.by_year(pubs, (2016, 2017), RULE)
    assert list(table.columns) == upp.COLUMNS and len(table) == 2 * 3
    t = table.set_index(["population", "year"])
    net, elig = t.loc[("network_series", "2016")], t.loc[("eligible", "2016")]
    assert (net["n_publications"], net["mean_units"], net["median_units"]) == (4, 9 / 4, 1.5)
    assert (elig["n_publications"], elig["mean_units"], elig["median_units"]) == (2, 4.0, 4.0)
    assert net["n_with_5_or_more_units"] == elig["n_with_5_or_more_units"] == 1
    assert net["share_with_5_or_more_units"] == 0.25 and elig["share_with_5_or_more_units"] == 0.5
    assert t.loc[("eligible", "2017"), "share_with_5_or_more_units"] == 1.0
    pooled = t.loc[("network_series", "2016-2017")]
    assert pooled["n_publications"] == 5 and pooled["mean_units"] == 14 / 5
    assert set(t["rule"]) == {"all", RULE}


def test_the_populations_are_those_of_the_analysis(upp, synthetic):
    pops = upp.populations(synthetic, WINDOW, RULE)
    assert list(pops) == list(upp.POPULATIONS)
    pd.testing.assert_frame_equal(pops["eligible"][1], an.eligible(synthetic, WINDOW, RULE))
    pd.testing.assert_frame_equal(pops["network_series"][1], an.eligible(synthetic, WINDOW, "all"))


def test_five_or_more_units_is_a_boundary_of_the_size_strata(upp):
    assert upp.many_strata(5) == ("5-7", "8+")
    assert upp.many_strata(3) == ("3-4", "5-7", "8+")
    assert upp.many_strata(2) == an.STRATA
    with pytest.raises(an.GuardError, match="not a boundary"):
        upp.many_strata(6)


# --- consistency with the run's saved outputs ----------------------------------------------------


def test_a_table_equal_to_the_runs_outputs_passes_four_checks(upp, synthetic):
    table = upp.by_year(synthetic, WINDOW, RULE)
    checks = upp.check_against_run(table, consistent_run_files(upp, synthetic))
    assert len(checks) == 4 and "a5_span/span_by_year.csv (n_eligible)" in checks[0]


def test_eligible_counts_that_drift_from_the_span_table_stop_the_build(upp, synthetic):
    table = upp.by_year(synthetic, WINDOW, RULE)
    files = consistent_run_files(upp, synthetic)
    files[upp.SPAN].loc[files[upp.SPAN]["year"] == "2019", "n_eligible"] += 1
    with pytest.raises(an.GuardError, match=r"Eligible publications differ from a5_span.*2019"):
        upp.check_against_run(table, files)


def test_each_other_output_the_table_repeats_is_checked(upp, synthetic):
    table = upp.by_year(synthetic, WINDOW, RULE)

    def altered(rel: str, change) -> dict:
        files = consistent_run_files(upp, synthetic)
        change(files[rel])
        return files

    def fewer_network(d):
        d.loc[(d["rule"] == "all") & (d["year"] == "2020"), ["network_series", "n_eligible"]] -= 1

    with pytest.raises(an.GuardError, match="Network-series publications differ"):
        upp.check_against_run(table, altered(upp.DENOMINATOR, fewer_network))

    def move_between_strata(d):
        d.loc[(d["year"] == "2021") & (d["stratum"] == "3-4"), "n_eligible"] -= 1
        d.loc[(d["year"] == "2021") & (d["stratum"] == "5-7"), "n_eligible"] += 1

    with pytest.raises(an.GuardError, match="five or more units differ"):
        upp.check_against_run(table, altered(upp.STRATA_SHARES, move_between_strata))

    def other_mean(d):
        d.loc[d["stratum"] == "a", "mean"] += 0.001

    with pytest.raises(an.GuardError, match="Network-series publications, 2016-2025"):
        upp.check_against_run(table, altered(upp.FUNDING_MEASURES, other_mean))

    def other_strata(d):
        d["stratum"] = d["stratum"].replace({"5-7": "5-9"})

    with pytest.raises(an.GuardError, match="size strata are not"):
        upp.check_against_run(table, altered(upp.STRATA_SHARES, other_strata))


# --- the inputs must be the validated run's ------------------------------------------------------


def sha_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def test_inputs_must_be_the_files_the_validated_run_read(upp, tmp_path):
    paths = {}
    for key in upp.INPUT_KEYS:
        paths[key] = tmp_path / f"{key}.bin"
        paths[key].write_text(key)
    man = {"inputs_sha256": {f"{key}.bin": sha_text(key) for key in upp.INPUT_KEYS}}
    assert upp.check_inputs(tmp_path, paths, man) == man["inputs_sha256"]
    paths["cohort"].write_text("another cohort")
    with pytest.raises(an.GuardError, match="cohort.bin differs from the file the run read"):
        upp.check_inputs(tmp_path, paths, man)
    paths["cohort"].write_text("cohort")
    del man["inputs_sha256"]["occurrences.bin"]
    with pytest.raises(an.GuardError, match="occurrences.bin is not an input of the run"):
        upp.check_inputs(tmp_path, paths, man)
    paths["labels"].unlink()
    with pytest.raises(an.GuardError, match="labels.bin is missing"):
        upp.check_inputs(tmp_path, paths, man)


def test_only_the_validated_run_is_accepted(upp, tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    with pytest.raises(an.GuardError, match="does not exist"):
        upp.run_manifest(tmp_path, "run")
    good = {"stage": "institutions", "label": "validated", "scratch": False}
    for bad in ({"label": "provisional"}, {"scratch": True}, {"stage": "units_std_v2"}):
        (run / "MANIFEST.json").write_text(json.dumps(good | bad))
        with pytest.raises(an.GuardError, match="not the validated institution-level run"):
            upp.run_manifest(tmp_path, "run")
    (run / "MANIFEST.json").write_text(json.dumps(good))
    assert upp.run_manifest(tmp_path, "run")["label"] == "validated"


def test_the_runs_outputs_must_be_the_files_it_wrote(upp, tmp_path):
    run = tmp_path / "run"
    for rel in upp.RUN_FILES:
        (run / rel).parent.mkdir(parents=True, exist_ok=True)
        (run / rel).write_text(rel)
    man = {"outputs_sha256": {rel: sha_text(rel) for rel in upp.RUN_FILES}}
    assert set(upp.check_run_outputs(tmp_path, man, "run")) == {f"run/{r}" for r in upp.RUN_FILES}
    (run / upp.SPAN).write_text("edited")
    with pytest.raises(an.GuardError, match="span_by_year.csv is not the file"):
        upp.check_run_outputs(tmp_path, man, "run")


# --- the trend -----------------------------------------------------------------------------------


def test_trend_is_the_slope_of_the_yearly_means_not_of_the_publications(upp):
    # every publication of year y lists 2 + (y - 2016) units: the yearly means lie on a line of
    # slope 1, and no resample can move them
    exact = every_year({y: [2 + (y - 2016)] * (3 + (y % 3)) for y in range(2016, 2026)})
    t = upp.trend(an.eligible(exact, WINDOW, "all"), WINDOW, n_boot=50)
    assert np.isclose(t["slope_per_year"], 1.0)
    assert np.isclose(t["slope_boot_lo"], 1.0) and np.isclose(t["slope_boot_hi"], 1.0)
    assert (t["mean_first_year"], t["mean_last_year"]) == (2.0, 11.0)
    assert np.isclose(t["linear_model_of_yearly_means"]["slope_se"], 0.0, atol=1e-12)
    # years of very different size: the slope of the yearly means differs from the slope over
    # publications, and the yearly means' is the one reported
    sizes = {y: [2] * 4 for y in range(2016, 2025)} | {2025: [12] * 200}
    uneven = an.eligible(every_year(sizes), WINDOW, "all")
    t = upp.trend(uneven, WINDOW, n_boot=20)
    years = np.arange(2016, 2026)
    means = uneven.groupby("year")["n_units"].mean().to_numpy()
    assert np.isclose(t["slope_per_year"], np.polyfit(years, means, 1)[0])
    over_publications = np.polyfit(uneven["year"], uneven["n_units"], 1)[0]
    assert not np.isclose(t["slope_per_year"], over_publications)


def test_trend_interval_is_seeded_and_covers_the_estimate(upp, synthetic):
    g = an.eligible(synthetic, WINDOW, "all")
    a = upp.trend(g, WINDOW, n_boot=200, seed=(1, 0))
    b = upp.trend(g, WINDOW, n_boot=200, seed=(1, 0))
    c = upp.trend(g, WINDOW, n_boot=200, seed=(1, 1))
    assert a == b, "the same seed must give the same interval"
    assert (a["slope_boot_lo"], a["slope_boot_hi"]) != (c["slope_boot_lo"], c["slope_boot_hi"])
    assert a["slope_boot_lo"] < a["slope_per_year"] < a["slope_boot_hi"]
    assert a["difference_boot_lo"] < a["difference_last_minus_first"] < a["difference_boot_hi"]
    assert a["boot_n"] == 200 and a["boot_skipped_empty_year"] == 0
    line = upp.trend_line("network_series", a)
    assert "percentile bootstrap over publications" in line and "slope of the yearly means" in line
    assert f"{a['mean_first_year']:.2f} in 2016" in line


def test_the_interval_is_the_2_5th_and_97_5th_percentiles_of_the_resampled_slopes(upp, synthetic):
    """Fault: another pair of percentiles (a 90% interval reported as 95%), or resamples drawn
    otherwise than the script says. The resampling is done again here as the script's docstring
    describes it (publications drawn with replacement, as many as the population has; the yearly
    means and their slope computed again), with other code for the means and the slope."""
    g = an.eligible(synthetic, WINDOW, "all").reset_index(drop=True)
    t = upp.trend(g, WINDOW, n_boot=200, seed=(7, 0))
    assert t["boot_n"] == 200
    rng = np.random.default_rng([7, 0])
    slopes, diffs = [], []
    for _ in range(200):
        means = g.iloc[rng.integers(0, len(g), len(g))].groupby("year")["n_units"].mean()
        assert len(means) == 10
        slopes.append(np.polyfit(means.index.to_numpy(float), means.to_numpy(float), 1)[0])
        diffs.append(means.loc[2025] - means.loc[2016])
    assert np.allclose(
        [t["slope_boot_lo"], t["slope_boot_hi"]], np.percentile(slopes, [2.5, 97.5]), rtol=1e-9
    )
    assert np.allclose(
        [t["difference_boot_lo"], t["difference_boot_hi"]],
        np.percentile(diffs, [2.5, 97.5]),
        rtol=1e-9,
    )
    assert not np.allclose(
        [t["slope_boot_lo"], t["slope_boot_hi"]], np.percentile(slopes, [5, 95]), rtol=1e-6
    )


def test_a_resample_that_empties_a_year_is_skipped_and_counted(upp):
    sizes = {y: [3] * 40 for y in range(2016, 2026)} | {2020: [4]}  # one publication in 2020
    g = an.eligible(every_year(sizes), WINDOW, "all")
    t = upp.trend(g, WINDOW, n_boot=300, seed=(5,))
    assert t["boot_skipped_empty_year"] > 0
    assert t["boot_n"] + t["boot_skipped_empty_year"] == 300


def test_a_year_without_publications_has_no_trend(upp):
    g = an.eligible(every_year({y: [3, 4] for y in range(2016, 2025)}), WINDOW, "all")
    with pytest.raises(an.GuardError, match="has no publication"):
        upp.trend(g, WINDOW, n_boot=10)


# --- the real tables -----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def built(upp):
    return upp.build()


@needs_run
def test_eligible_counts_per_year_equal_the_span_table(built):
    """The consistency test of the build specification (section 5)."""
    table = built["table"]
    span = pd.read_csv(RUN / "a5_span/span_by_year.csv")
    mine = table.loc[table["population"] == "eligible"].set_index("year")["n_publications"]
    theirs = span.assign(year=span["year"].astype(str)).set_index("year")["n_eligible"]
    assert len(mine) == 11 and mine.to_dict() == theirs.to_dict()


@needs_run
def test_real_table_has_two_populations_ten_years_and_a_pooled_row(built):
    table = built["table"]
    assert list(table.columns) == [
        "population",
        "rule",
        "year",
        "n_publications",
        "mean_units",
        "median_units",
        "n_with_5_or_more_units",
        "share_with_5_or_more_units",
    ]
    years = [str(y) for y in range(2016, 2026)] + ["2016-2025"]
    for population in ("network_series", "eligible"):
        g = table.loc[table["population"] == population].set_index("year")
        assert list(g.index) == years
        assert g["n_publications"].iloc[:-1].sum() == g["n_publications"].iloc[-1]
        assert g["n_with_5_or_more_units"].iloc[:-1].sum() == g["n_with_5_or_more_units"].iloc[-1]
    net = table.loc[table["population"] == "network_series"].set_index("year")
    elig = table.loc[table["population"] == "eligible"].set_index("year")
    # a publication with five or more units is eligible (two or more), so the counts are equal
    assert (net["n_with_5_or_more_units"] == elig["n_with_5_or_more_units"]).all()
    assert (elig["n_publications"] < net["n_publications"]).all()
    assert (elig["mean_units"] > net["mean_units"]).all()
    assert len(built["record"]["checks_passed"]) == 4
    assert built["record"]["inputs_equal_the_run"] is True


@needs_run
def test_each_trend_is_its_own_populations(built):
    """Fault: the trend of one population written under the other's name (the two differ only in
    the publications with one unit or none). Each trend must repeat its population's rows of the
    table: the publications, the first and last yearly means, and the slope of the ten means."""
    table = built["table"]
    years = np.arange(2016, 2026)
    seen = {}
    for k, population in enumerate(("network_series", "eligible")):
        t = built["trend"]["populations"][population]
        g = table.loc[table["population"] == population].set_index("year")
        means = g.loc[[str(y) for y in years], "mean_units"].to_numpy(float)
        assert t["rule"] == g["rule"].iloc[0] and t["seed"] == [20261130, k]
        assert t["n_publications"] == g.loc["2016-2025", "n_publications"]
        assert np.isclose(t["mean_first_year"], means[0], rtol=1e-12, atol=0)
        assert np.isclose(t["mean_last_year"], means[-1], rtol=1e-12, atol=0)
        assert np.isclose(t["slope_per_year"], np.polyfit(years, means, 1)[0], rtol=1e-9, atol=0)
        assert t["slope_boot_lo"] < t["slope_per_year"] < t["slope_boot_hi"]
        model = t["linear_model_of_yearly_means"]
        assert model["slope_lo"] < t["slope_per_year"] < model["slope_hi"]
        seen[population] = (t["slope_per_year"], t["slope_boot_lo"], t["slope_boot_hi"])
    assert seen["network_series"] != seen["eligible"]


@needs_run
def test_the_build_counts_units_with_the_analysis_functions(upp, monkeypatch):
    """The count must be analysis_v2_1's, not a second implementation in the script."""
    calls = {"table": 0, "rules": []}
    table, eligible = an.publication_table, an.eligible

    def spy_table(*args, **kw):
        calls["table"] += 1
        return table(*args, **kw)

    def spy_eligible(pubs, window, rule="at_least_2_units"):
        calls["rules"].append(rule)
        return eligible(pubs, window, rule)

    monkeypatch.setattr(upp.an, "publication_table", spy_table)
    monkeypatch.setattr(upp.an, "eligible", spy_eligible)
    result = upp.build(n_boot=5)
    assert calls["table"] == 1
    assert set(calls["rules"]) == {"all", "at_least_2_units"}
    assert result["trend"]["n_boot"] == 5


@needs_run
def test_main_writes_the_table_the_trend_and_a_manifest(upp, built, tmp_path):
    upp.main(["--out", str(tmp_path)])
    man = json.loads((tmp_path / "MANIFEST.json").read_text())
    run_man = json.loads((RUN / "MANIFEST.json").read_text())
    assert man["script"] == "scripts/revision/units_per_publication_v12.py"
    assert man["run_label"] == "validated" and man["run_commit"] == run_man["commit"]
    assert (
        man["created_at"]
        and man["script_sha256"] == hashlib.sha256(SCRIPT.read_bytes()).hexdigest()
    )
    for rel, digest in man["inputs_sha256"].items():
        assert run_man["inputs_sha256"][rel] == digest
    for name, digest in man["outputs_sha256"].items():
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == digest
    saved = pd.read_csv(tmp_path / "units_per_publication_by_year.csv", dtype={"year": str})
    pd.testing.assert_frame_equal(saved, built["table"], check_dtype=False)
    trend = json.loads((tmp_path / "units_per_publication_trend.json").read_text())
    for population in ("network_series", "eligible"):
        t = trend["populations"][population]
        assert t["boot_n"] == 1000 and t["slope_boot_lo"] < t["slope_per_year"] < t["slope_boot_hi"]
        assert t["line"].startswith("Mean units per publication")


@needs_run
def test_the_saved_output_equals_a_rebuild(upp, built, tmp_path):
    """A stale table under outputs_v2 (inputs or script changed since it was written) fails."""
    saved = ROOT / upp.OUT
    if not (saved / upp.TABLE).exists():
        pytest.skip("the derived number has not been written yet")
    upp.write(built, tmp_path)
    for name in (upp.TABLE, upp.TREND):
        assert (saved / name).read_bytes() == (tmp_path / name).read_bytes(), name
