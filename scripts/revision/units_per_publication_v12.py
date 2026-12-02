#!/usr/bin/env python3
"""Units per publication by year, 2016-2025: a derived number for manuscript v12 (30 Nov 2026).

The v12 text says that publications listed more units over time. The validated run saved no
table of that (docs/revision/V12_BUILD_SPEC.md, section 5), so this script writes one, from the
frozen tables the validated institution-level run read:

- A publication's number of units is the analysis's own "paper size": the column n_units of
  ai_diabetology.analysis_v2_1.publication_table (the distinct units of the publication, counted
  on the de-duplicated unit occurrences), whose strata the interdisciplinarity model (A6)
  adjusts for. The function is called here, not written again. The units are the units as
  listed, before standardization.
- The publications are those of ai_diabetology.analysis_v2_1.eligible: every network-series
  publication of 2016-2025 (rule "all"), and the eligible publications of the
  interdisciplinarity analysis (the protocol's rule: two or more distinct units).
- The labels, the unit occurrences and the cohort are the files the run's MANIFEST.json records
  (outputs_v2/analysis_v2_1/institutions_validated). Every file read must have the sha256 the
  run recorded, and the guards of the run's own driver (scripts/revision/a_run_v2_1.py: the
  labeling run finished and locked, the cohort the one L1 built) are applied first.

Before anything is written, the table is checked against four saved outputs of the run, and the
script stops on a difference:

1. the eligible publications per year equal a5_span/span_by_year.csv (n_eligible);
2. the network-series publications per year equal a5_span/eligible_denominator_by_year.csv
   (rule "all");
3. the eligible publications with five or more units per year equal the strata 5-7 and 8+ of
   a6_size_units_only/strata_share_by_year.csv;
4. the mean over all network-series publications of 2016-2025 equals the mean of
   a10_funding/stratum_measures.csv (n_units per publication) over the three funding categories.

The trend (units_per_publication_trend.json, one line per population): the mean number of units
per publication in the first and the last year, and the slope per year of the ten yearly means
on the year (ordinary least squares). Its 95% CI is a percentile bootstrap over publications:
1,000 resamples, with replacement, of all the population's publications of 2016-2025 (seed
[20261130, k], k the population's index), as the A6 bootstrap resamples publications. The
interval of the simple linear model of the yearly means (t, 8 degrees of freedom) is written
beside it and named as such; the reported interval is the bootstrap one.

Usage:
    python scripts/revision/units_per_publication_v12.py [--out DIR]
Writes (default --out outputs_v2/analysis_v2_1/derived_v12):
    units_per_publication_by_year.csv   per population and year (and pooled 2016-2025): the
                                        publications, the mean and median number of distinct
                                        units, and the number and share with five or more;
    units_per_publication_trend.json    the trend;
    MANIFEST.json                       inputs with sha256 (all equal to the run's), the script
                                        and its sha256, the commit, the date, the checks passed
                                        and the outputs with sha256.
The two result files do not depend on the date or the commit: a rebuild from the same inputs is
byte-identical. No network access.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml
from scipy import stats

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import analysis_v2_1 as an  # noqa: E402
from ai_diabetology.analysis_v2_1 import GuardError  # noqa: E402

SCRIPT = "scripts/revision/units_per_publication_v12.py"
DRIVER = "scripts/revision/a_run_v2_1.py"
ANALYSIS = "config/analysis_v2_1.yaml"
RUN = "outputs_v2/analysis_v2_1/institutions_validated"
OUT = "outputs_v2/analysis_v2_1/derived_v12"
TABLE = "units_per_publication_by_year.csv"
TREND = "units_per_publication_trend.json"
MODULE = "src/ai_diabetology/analysis_v2_1.py"
# the run's outputs the table is checked against
SPAN = "a5_span/span_by_year.csv"
DENOMINATOR = "a5_span/eligible_denominator_by_year.csv"
STRATA_SHARES = "a6_size_units_only/strata_share_by_year.csv"
FUNDING_MEASURES = "a10_funding/stratum_measures.csv"
RUN_FILES = (SPAN, DENOMINATOR, STRATA_SHARES, FUNDING_MEASURES)
# the inputs of the run's driver that are read here (keys of a_run_v2_1.input_paths)
INPUT_KEYS = (
    "labels",
    "run_manifest",
    "protocol",
    "lock",
    "units",
    "occurrences",
    "cohort",
    "l1_manifest",
    "overrides",
)
MANY_UNITS = 5  # "five or more units"; a boundary of the analysis's size strata (many_strata)
ALL_RULE = "all"  # analysis_v2_1.eligible: every network-series publication of the window
N_BOOT = 1000
SEED = 20261130
POPULATIONS = ("network_series", "eligible")  # the order is each population's seed index
POPULATION_NAME = {
    "network_series": "all network-series publications",
    "eligible": "eligible publications of the interdisciplinarity analysis",
}
COLUMNS = [
    "population",
    "rule",
    "year",
    "n_publications",
    "mean_units",
    "median_units",
    "n_with_5_or_more_units",
    "share_with_5_or_more_units",
]


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else ""


def load_driver():
    """scripts/revision/a_run_v2_1.py as a module: the run's own input paths and guards."""
    spec = importlib.util.spec_from_file_location("a_run_v2_1", ROOT / DRIVER)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------------------
# Inputs: the files the validated run read, and the outputs it wrote
# --------------------------------------------------------------------------------------


def run_manifest(root: Path, run: str = RUN) -> dict[str, Any]:
    """The MANIFEST.json of the validated institution-level run (not a scratch run)."""
    path = root / run / "MANIFEST.json"
    if not path.exists():
        raise GuardError(f"{run}/MANIFEST.json does not exist: the validated run is not here.")
    man = json.loads(path.read_text())
    if man.get("stage") != "institutions" or man.get("label") != "validated" or man.get("scratch"):
        raise GuardError(
            f"{run} is not the validated institution-level run (stage {man.get('stage')!r}, "
            f"label {man.get('label')!r}, scratch {man.get('scratch')!r})."
        )
    return man


def check_inputs(root: Path, paths: dict[str, Path], man: dict[str, Any]) -> dict[str, str]:
    """sha256 of every input read here, each equal to the one the run's manifest records (fault:
    a table computed on another cohort or label table than the validated run's would not be the
    analysis's own number)."""
    recorded = man.get("inputs_sha256") or {}
    inputs: dict[str, str] = {}
    problems = []
    for key in INPUT_KEYS:
        path = paths[key]
        rel = str(path.relative_to(root))
        if not path.exists():
            problems.append(f"{rel} is missing")
            continue
        inputs[rel] = sha(path)
        if rel not in recorded:
            problems.append(f"{rel} is not an input of the run")
        elif recorded[rel] != inputs[rel]:
            problems.append(f"{rel} differs from the file the run read")
    if problems:
        raise GuardError("The inputs are not the validated run's: " + "; ".join(problems) + ".")
    return inputs


def check_run_outputs(root: Path, man: dict[str, Any], run: str = RUN) -> dict[str, str]:
    """sha256 of the run's outputs read here, each the file the run wrote."""
    recorded = man.get("outputs_sha256") or {}
    out: dict[str, str] = {}
    for rel in RUN_FILES:
        path = root / run / rel
        if not path.exists() or recorded.get(rel) != sha(path):
            raise GuardError(f"{run}/{rel} is not the file the validated run wrote.")
        out[f"{run}/{rel}"] = recorded[rel]
    return out


def publication_units(root: Path, cfg: dict[str, Any], paths: dict[str, Path], driver: Any):
    """The analysis's publication table (one row per cohort publication; n_units is the paper
    size of A6), built by the analysis's own functions after the driver's guards. Returns the
    table and the protocol's settings."""
    if cfg.get("status") != "committed_before_results":
        raise GuardError("The analysis protocol is not marked committed_before_results.")
    settings = an.settings_from_protocol(cfg)
    problems = driver.check_l1_manifest(root, paths, settings.hand_check, cfg["cohort"])
    if problems:
        raise GuardError("The cohort is not the one L1 built and froze: " + "; ".join(problems))
    codes, guard = driver.guarded_codes(paths, driver.DOMAIN_SOURCE)
    cohort = pd.read_parquet(paths["cohort"])
    occurrences = pd.read_parquet(paths["occurrences"], columns=["pmid", "unit_id"])
    c = an.prepare_cohort(cohort, settings.max_year)
    occ = an.occurrence_table(occurrences, codes, c)
    return an.publication_table(c, occ), settings, guard


# --------------------------------------------------------------------------------------
# The table
# --------------------------------------------------------------------------------------


def populations(
    pubs: pd.DataFrame, window: tuple[int, int], eligible_rule: str
) -> dict[str, tuple[str, pd.DataFrame]]:
    """population -> (rule, its publications of the window), by analysis_v2_1.eligible."""
    rules = dict(zip(POPULATIONS, (ALL_RULE, eligible_rule), strict=True))
    return {name: (rule, an.eligible(pubs, window, rule)) for name, rule in rules.items()}


def summary_row(population: str, rule: str, label: str, g: pd.DataFrame) -> dict[str, Any]:
    n = len(g)
    many = int((g["n_units"] >= MANY_UNITS).sum())
    return {
        "population": population,
        "rule": rule,
        "year": label,
        "n_publications": n,
        "mean_units": float(g["n_units"].mean()) if n else float("nan"),
        "median_units": float(g["n_units"].median()) if n else float("nan"),
        "n_with_5_or_more_units": many,
        "share_with_5_or_more_units": many / n if n else float("nan"),
    }


def by_year(pubs: pd.DataFrame, window: tuple[int, int], eligible_rule: str) -> pd.DataFrame:
    """Per population and year, and pooled over the window: publications, mean and median
    number of distinct units per publication, and the number and share with five or more."""
    rows = []
    years = list(range(window[0], window[1] + 1))
    pooled = f"{window[0]}-{window[1]}"
    for name, (rule, g) in populations(pubs, window, eligible_rule).items():
        for y in years:
            rows.append(summary_row(name, rule, str(y), g.loc[g["year"] == y]))
        rows.append(summary_row(name, rule, pooled, g))
    return pd.DataFrame(rows, columns=COLUMNS)


def many_strata(threshold: int = MANY_UNITS) -> tuple[str, ...]:
    """The size strata of the analysis (analysis_v2_1.size_stratum) that hold exactly the
    publications with `threshold` or more units; stops when the threshold cuts a stratum."""
    sizes = pd.Series(range(2, 500))
    strata = an.size_stratum(sizes)
    many = set(strata[sizes >= threshold])
    if many & set(strata[sizes < threshold]):
        raise GuardError(f"{threshold} units is not a boundary of the size strata {an.STRATA}.")
    return tuple(s for s in an.STRATA if s in many)


def _same_counts(mine: pd.Series, theirs: pd.Series, what: str, source: str) -> None:
    """Two year -> count series must be equal, year by year."""
    a = mine.astype("int64").sort_index()
    b = theirs.astype("int64").sort_index()
    if list(a.index) != list(b.index):
        raise GuardError(f"{what}: the years differ from {source}.")
    bad = a.index[(a != b).to_numpy()]
    if len(bad):
        y = bad[0]
        raise GuardError(
            f"{what} differ from {source} in {len(bad)} rows, e.g. {y}: {int(a[y])} here, "
            f"{int(b[y])} there."
        )


def check_against_run(table: pd.DataFrame, run_files: dict[str, pd.DataFrame]) -> list[str]:
    """The four consistency checks against the validated run's saved outputs (module docstring).
    Returns the checks passed, in words; stops on the first difference."""
    t = table.assign(year=table["year"].astype(str)).set_index(["population", "year"])
    elig, net = t.xs("eligible"), t.xs("network_series")
    pooled = [y for y in net.index if "-" in y]
    if len(pooled) != 1:
        raise GuardError("The table needs one pooled row per population.")
    pooled = pooled[0]

    span = run_files[SPAN].assign(year=lambda d: d["year"].astype(str)).set_index("year")
    _same_counts(elig["n_publications"], span["n_eligible"], "Eligible publications", SPAN)

    den = run_files[DENOMINATOR]
    den = den.loc[den["rule"] == ALL_RULE].assign(year=lambda d: d["year"].astype(str))
    den = den.set_index("year")
    if not (den["n_eligible"] == den["network_series"]).all():
        raise GuardError(f"{DENOMINATOR}: rule {ALL_RULE!r} is not the whole network series.")
    _same_counts(
        net["n_publications"], den["network_series"], "Network-series publications", DENOMINATOR
    )

    st = run_files[STRATA_SHARES].assign(
        year=lambda d: d["year"].astype(str), stratum=lambda d: d["stratum"].astype(str)
    )
    if set(st["stratum"]) != set(an.STRATA):
        raise GuardError(f"{STRATA_SHARES}: the size strata are not {an.STRATA}.")
    large = many_strata()
    many = st.loc[st["stratum"].isin(large)].groupby("year")["n_eligible"].sum()
    _same_counts(
        elig["n_with_5_or_more_units"],
        many,
        "Eligible publications with five or more units",
        STRATA_SHARES,
    )
    _same_counts(
        elig["n_publications"],
        st.groupby("year")["n_eligible"].sum(),
        "Eligible publications",
        STRATA_SHARES,
    )

    m = run_files[FUNDING_MEASURES]
    m = m.loc[
        (m["family"] == "pooled")
        & (m["window"] == pooled)
        & (m["level"] == "publication")
        & (m["measure"] == "n_units")
    ]
    if len(m) != 3 or m["stratum"].nunique() != 3:
        raise GuardError(f"{FUNDING_MEASURES}: not one pooled n_units row per funding category.")
    n_funding = int(m["n"].sum())
    mean_funding = float((m["n"] * m["mean"]).sum() / n_funding)
    mine = net.loc[pooled]
    if n_funding != int(mine["n_publications"]) or not np.isclose(
        mean_funding, float(mine["mean_units"]), rtol=1e-12, atol=0.0
    ):
        raise GuardError(
            f"Network-series publications, {pooled}: {int(mine['n_publications'])} with a mean "
            f"of {float(mine['mean_units'])!r} units here; {n_funding} with {mean_funding!r} in "
            f"{FUNDING_MEASURES}."
        )
    return [
        f"eligible publications per year and pooled equal {SPAN} (n_eligible)",
        f"network-series publications per year and pooled equal {DENOMINATOR} (rule all)",
        "eligible publications with five or more units per year and pooled equal the strata "
        f"{' and '.join(large)} of {STRATA_SHARES}",
        f"the pooled mean over network-series publications equals {FUNDING_MEASURES} "
        "(n_units per publication, the three funding categories)",
    ]


# --------------------------------------------------------------------------------------
# The trend
# --------------------------------------------------------------------------------------


def ols_slope(x: np.ndarray, y: np.ndarray) -> float:
    """The least-squares slope of y on x."""
    dx = x - x.mean()
    return float((dx * (y - y.mean())).sum() / (dx * dx).sum())


def yearly_means(year_index: np.ndarray, units: np.ndarray, n_years: int) -> np.ndarray:
    """Mean units per publication of each year (NaN for a year without publications)."""
    n = np.bincount(year_index, minlength=n_years).astype(float)
    total = np.bincount(year_index, weights=units, minlength=n_years)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(n > 0, total / n, np.nan)


def trend(
    g: pd.DataFrame, window: tuple[int, int], n_boot: int = N_BOOT, seed: tuple[int, ...] = (SEED,)
) -> dict[str, Any]:
    """The trend of one population (module docstring): the first and last yearly means, the
    least-squares slope of the yearly means on the year, the percentile bootstrap over
    publications (a resample that leaves a year empty is skipped and counted) and, beside it, the
    interval of the simple linear model of the yearly means."""
    years = np.arange(window[0], window[1] + 1, dtype=float)
    k = len(years)
    yi = (g["year"].to_numpy() - window[0]).astype(int)
    if len(g) == 0 or yi.min() < 0 or yi.max() >= k:
        raise GuardError("The trend needs publications, all of them inside the window.")
    units = g["n_units"].to_numpy(float)
    means = yearly_means(yi, units, k)
    if np.isnan(means).any():
        raise GuardError("A year of the window has no publication; the trend is not defined.")
    slope = ols_slope(years, means)
    resid = means - (means.mean() + slope * (years - years.mean()))
    sxx = float(((years - years.mean()) ** 2).sum())
    se = float(np.sqrt((resid**2).sum() / (k - 2) / sxx))
    t = float(stats.t.ppf(0.975, k - 2))
    total_ss = float(((means - means.mean()) ** 2).sum())

    rng = np.random.default_rng(list(seed))
    n = len(g)
    slopes, diffs, skipped = [], [], 0
    for _ in range(int(n_boot)):
        idx = rng.integers(0, n, n)
        mb = yearly_means(yi[idx], units[idx], k)
        if np.isnan(mb).any():
            skipped += 1
            continue
        slopes.append(ols_slope(years, mb))
        diffs.append(float(mb[-1] - mb[0]))
    if not slopes:
        raise GuardError("No bootstrap resample kept every year of the window.")
    s_lo, s_hi = (float(v) for v in np.percentile(slopes, [2.5, 97.5]))
    d_lo, d_hi = (float(v) for v in np.percentile(diffs, [2.5, 97.5]))
    return {
        "n_publications": int(n),
        "first_year": int(window[0]),
        "last_year": int(window[1]),
        "mean_first_year": float(means[0]),
        "mean_last_year": float(means[-1]),
        "difference_last_minus_first": float(means[-1] - means[0]),
        "difference_boot_lo": d_lo,
        "difference_boot_hi": d_hi,
        "slope_per_year": slope,
        "slope_boot_lo": s_lo,
        "slope_boot_hi": s_hi,
        "boot_n": len(slopes),
        "boot_skipped_empty_year": skipped,
        "seed": [int(s) for s in seed],
        "linear_model_of_yearly_means": {
            "n_points": int(k),
            "slope_se": se,
            "slope_lo": slope - t * se,
            "slope_hi": slope + t * se,
            "degrees_of_freedom": int(k - 2),
            "r_squared": float(1 - (resid**2).sum() / total_ss) if total_ss else float("nan"),
        },
    }


def trend_line(population: str, t: dict[str, Any]) -> str:
    """The trend in one line, with its method."""
    return (
        f"Mean units per publication, {POPULATION_NAME[population]} (n = "
        f"{t['n_publications']:,}): {t['mean_first_year']:.2f} in {t['first_year']} and "
        f"{t['mean_last_year']:.2f} in {t['last_year']}; slope of the yearly means "
        f"{t['slope_per_year']:.3f} per year (95% CI {t['slope_boot_lo']:.3f} to "
        f"{t['slope_boot_hi']:.3f}; percentile bootstrap over publications, "
        f"{t['boot_n']:,} resamples)."
    )


def trends(
    pubs: pd.DataFrame, window: tuple[int, int], eligible_rule: str, n_boot: int = N_BOOT
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    pops = populations(pubs, window, eligible_rule)
    for k, name in enumerate(POPULATIONS):
        rule, g = pops[name]
        t = trend(g, window, n_boot, (SEED, k))
        out[name] = {"rule": rule, **t, "line": trend_line(name, t)}
    return {
        "window": f"{window[0]}-{window[1]}",
        "units": (
            "distinct units of a publication, as listed (before standardization): n_units of "
            "ai_diabetology.analysis_v2_1.publication_table, the paper size of A6"
        ),
        "estimate": "least-squares slope of the yearly means on the year",
        "interval_reported": (
            "percentile bootstrap over publications (2.5th and 97.5th percentiles): each "
            "resample draws, with replacement, as many publications as the population has in "
            "the window, and the yearly means and their slope are computed again"
        ),
        "interval_beside_it": (
            "linear_model_of_yearly_means: the t interval of the simple linear model of the "
            "yearly means (it reflects the scatter of the yearly means about the line, not the "
            "sampling of publications)"
        ),
        "n_boot": int(n_boot),
        "populations": out,
    }


# --------------------------------------------------------------------------------------
# Writing
# --------------------------------------------------------------------------------------


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, float) and not np.isfinite(obj):
        return None
    if hasattr(obj, "item"):
        return _json_safe(obj.item())
    return obj


def build(root: Path = ROOT, run: str = RUN, n_boot: int = N_BOOT) -> dict[str, Any]:
    """Everything that is written, after every check: the table, the trend and the manifest's
    record of inputs and checks."""
    driver = load_driver()
    analysis = root / ANALYSIS
    cfg = yaml.safe_load(analysis.read_text())
    man = run_manifest(root, run)
    protocol = man.get("analysis_protocol") or {}
    if protocol.get("path") != ANALYSIS or protocol.get("sha256") != sha(analysis):
        raise GuardError(f"{ANALYSIS} is not the protocol the validated run followed.")
    paths = driver.input_paths(root, cfg)
    inputs = check_inputs(root, paths, man)
    run_outputs = check_run_outputs(root, man, run)
    pubs, settings, guard = publication_units(root, cfg, paths, driver)
    table = by_year(pubs, settings.primary, settings.eligible_rule)
    checks = check_against_run(table, {rel: pd.read_csv(root / run / rel) for rel in RUN_FILES})
    module_now = sha(root / MODULE)
    return {
        "table": table,
        "trend": trends(pubs, settings.primary, settings.eligible_rule, n_boot),
        "record": {
            "run": run,
            "run_label": man.get("label"),
            "run_commit": man.get("commit"),
            "run_created_at": man.get("created_at"),
            "run_manifest_sha256": sha(root / run / "MANIFEST.json"),
            "analysis_protocol": {"path": ANALYSIS, "sha256": sha(analysis)},
            "inputs_sha256": inputs,
            "inputs_equal_the_run": True,
            "run_outputs_checked_sha256": run_outputs,
            "labeling_guards": guard,
            "definition": {
                "units": "analysis_v2_1.publication_table: n_units (distinct units on the "
                "de-duplicated occurrences), the paper size of A6",
                "populations": {
                    "network_series": f"analysis_v2_1.eligible, rule {ALL_RULE!r}",
                    "eligible": f"analysis_v2_1.eligible, rule {settings.eligible_rule!r}",
                },
                "window": list(settings.primary),
                "many_units": MANY_UNITS,
            },
            "analysis_module": {
                "path": MODULE,
                "sha256": module_now,
                "equals_the_run": (man.get("modules_sha256") or {}).get(MODULE) == module_now,
            },
            "checks_passed": checks,
            "bootstrap": {"n_boot": int(n_boot), "seed": SEED, "streams": "[seed, population]"},
        },
    }


def write(result: dict[str, Any], out: Path) -> dict[str, str]:
    """The table, the trend and MANIFEST.json under out; returns the outputs' sha256."""
    out.mkdir(parents=True, exist_ok=True)
    result["table"].to_csv(out / TABLE, index=False)
    (out / TREND).write_text(json.dumps(_json_safe(result["trend"]), indent=2) + "\n")
    outputs = {name: sha(out / name) for name in (TABLE, TREND)}
    me = Path(__file__).resolve()
    manifest = {
        "script": SCRIPT,
        "script_sha256": sha(me),
        "driver": {"path": DRIVER, "sha256": sha(ROOT / DRIVER)},
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": git("rev-parse", "HEAD"),
        "script_committed_unchanged": bool(git("ls-files", "--", SCRIPT))
        and not git("status", "--porcelain", "--", SCRIPT),
        **result["record"],
        "versions": {
            "python": sys.version.split()[0],
            "numpy": np.__version__,
            "pandas": pd.__version__,
        },
        "outputs_sha256": outputs,
    }
    (out / "MANIFEST.json").write_text(json.dumps(_json_safe(manifest), indent=2) + "\n")
    return outputs


def main(argv: list[str] | None = None) -> dict[str, Any]:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=ROOT / OUT, help="folder for the outputs")
    args = ap.parse_args(argv)
    result = build()
    write(result, args.out.resolve())
    for name in POPULATIONS:
        print(result["trend"]["populations"][name]["line"])
    for check in result["record"]["checks_passed"]:
        print(f"checked: {check}")
    return result


if __name__ == "__main__":
    main()
