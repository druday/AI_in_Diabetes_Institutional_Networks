#!/usr/bin/env python3
"""Clinical and technical units on the same publication, 2016-2025: a derived number for
manuscript v12 (30 Nov 2026).

The Introduction asks how often clinical or diabetes-specialty units and technical units appear on
the same publication, and whether that is changing; the validated run saved no table that answers
it directly. This script writes one, from the frozen tables the validated institution-level run
read, with the analysis's own functions (nothing about eligibility or domains is written again):

- The analysis groups are those of config/analysis_v2_1.yaml (groups): A technical and
  quantitative (V01 computing, AI and engineering; V02 health informatics; V03 statistics),
  B diabetes and complications specialties (V04-V07), C clinical medicine (V08-V12). The script
  stops if the protocol's groups A, B and C are not these codes.
- A publication's domains are the distinct V01-V22 codes of its listed units:
  ai_diabetology.analysis_v2_1.domain_matrix on the de-duplicated occurrences of
  analysis_v2_1.occurrence_table, the matrix the domain-mixing analysis (A5) counts on. The codes
  are the audited ones the validated run used: the driver's guarded_codes at its DOMAIN_SOURCE
  ("audited"), i.e. the adjudicated labels with the human audit's overrides in place. V23 ("unit
  not specified") and the procedural states carry no domain. A publication "has group A" when at
  least one of its units carries a code of group A.
- The populations are those of analysis_v2_1.eligible over the network-series publications of
  2016-2025: (i) every network-series publication (rule "all", publications without any unit
  included) and (ii) the eligible publications of the interdisciplinarity analysis (the
  protocol's rule: two or more distinct listed units).

The table (clinical_technical_cooccurrence.csv, long format), per population, year 2016-2025 and
pooled, and measure: the publications, those with the measure, the share, its Wilson 95% CI
(analysis_v2_1.wilson_clipped) and, beside it, the percentile bootstrap 95% interval the analysis
writes beside every proportion (analysis_v2_1.bootstrap_proportion; protocol uncertainty block).
The measures (MEASURES): any domain-bearing unit; any unit of A; any unit of B or C ("clinical or
diabetes-specialty unit"); both A and (B or C); A but neither B nor C; B or C but no A; neither
A nor B nor C (the last four partition the publications); V01 and (B or C); A and B; A and C.

The trend (in the manifest, results.trend), for "both A and (B or C)" among the eligible
publications (ii): the odds ratio per year of a logistic regression on the year (centered on
2020.5), unadjusted, and adjusted for the number of listed units per publication as the
interdisciplinarity analysis adjusts (A6, units only: the size strata 2, 3-4, 5-7 and 8+ as
categories, a linear year term; analysis_v2_1._fit_both, the A6 fitting routine, with the
reference size distribution of the pooled eligible publications, which also gives the
size-standardized annual shares). Both fits are unpenalized (analysis_v2_1._fit_cells). The 95%
CIs are percentile bootstraps over publications: 1,000 resamples with replacement of the eligible
publications of 2016-2025 with the protocol's bootstrap seed (uncertainty.bootstrap_seed, the
seed A6 uses), the same resamples for both models; as in A6, a resample
that leaves a year or a reference stratum empty is skipped and counted, and an adjusted slope
enters the interval only when the resample keeps the main fit's levels. The A6 model of the paper
also adds institution strata (a6_size); that variant is not computed here.

Before anything is written, the script checks against the validated run's saved outputs and stops
on a difference (check_against_run):

1. the eligible publications per year and pooled equal a5_span/span_by_year.csv (n_eligible), and
   the network-series publications equal a5_span/eligible_denominator_by_year.csv (rule "all");
2. domain-bearing units: the network-series publications with at least one domain-bearing unit
   equal eligible_denominator_by_year.csv (rule at_least_1_domain_unit) and
   domain_composition/missingness_by_year.csv (publications minus n_no_domain_unit); among the
   eligible publications, the number of distinct domains computed from the matrix gives the
   n_span_ge_2 and n_span_ge_3 of span_by_year.csv;
3. presence: the run's per-code presence (domain_composition/pub_share_by_code_year.csv, every
   V01-V22 code, network series) and its pair counts by window among eligible publications
   (a5_mixing/pair_counts_by_window.csv) are reproduced from the matrix; the groups are checked
   against the eight-group span of sensitivity s09 (a11_sensitivity/s09_eight_groups/
   span_by_year.csv: n_eligible, n_span_ge_2, n_span_ge_3 per year) and against the run's one
   saved per-group presence, the hub test's group C run as one label (a5_hub/group_C/
   paper_level): the eligible publications with a unit of group C per window, the periods and
   the pooled window (hub_by_window.csv, papers_with_domain of C; n_eligible), and those with
   V01, V02 and V03 each beside group C (pair_oe_by_window.csv, observed).

Usage:
    python scripts/revision/clinical_technical_cooccurrence_v12.py [--out DIR] [--n-boot N]
Writes (default --out outputs_v2/analysis_v2_1/derived_v12):
    clinical_technical_cooccurrence.csv            the table;
    clinical_technical_cooccurrence_MANIFEST.json  inputs with sha256 (all equal to the run's),
                                                   the run outputs checked, the script and its
                                                   sha256, the commit, the date, the checks
                                                   passed, the definitions, the trend and the
                                                   table's sha256.
The table does not depend on the date or the commit: a rebuild from the same inputs is
byte-identical. No network access. Nothing else in the output folder is touched.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import analysis_v2_1 as an  # noqa: E402
from ai_diabetology.analysis_v2_1 import GuardError  # noqa: E402

SCRIPT = "scripts/revision/clinical_technical_cooccurrence_v12.py"
DRIVER = "scripts/revision/a_run_v2_1.py"
ANALYSIS = "config/analysis_v2_1.yaml"
RUN = "outputs_v2/analysis_v2_1/institutions_validated"
OUT = "outputs_v2/analysis_v2_1/derived_v12"
TABLE = "clinical_technical_cooccurrence.csv"
MANIFEST = "clinical_technical_cooccurrence_MANIFEST.json"
MODULE = "src/ai_diabetology/analysis_v2_1.py"
# the run's outputs the table is checked against
SPAN = "a5_span/span_by_year.csv"
DENOMINATOR = "a5_span/eligible_denominator_by_year.csv"
CODE_PRESENCE = "domain_composition/pub_share_by_code_year.csv"
MISSINGNESS = "domain_composition/missingness_by_year.csv"
PAIRS = "a5_mixing/pair_counts_by_window.csv"
GROUP_SPAN = "a11_sensitivity/s09_eight_groups/span_by_year.csv"
# the hub test's group C run as one label (paper level): group C's presence and its pairs
HUB_PRESENCE = "a5_hub/group_C/paper_level/hub_by_window.csv"
HUB_PAIRS = "a5_hub/group_C/paper_level/pair_oe_by_window.csv"
RUN_FILES = (
    SPAN,
    DENOMINATOR,
    CODE_PRESENCE,
    MISSINGNESS,
    PAIRS,
    GROUP_SPAN,
    HUB_PRESENCE,
    HUB_PAIRS,
)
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
# the groups as the question defines them; the protocol's groups must be these
EXPECTED_GROUPS = {
    "A": ("V01", "V02", "V03"),
    "B": ("V04", "V05", "V06", "V07"),
    "C": ("V08", "V09", "V10", "V11", "V12"),
}
TECHNICAL_CORE = "V01"  # computing, AI and engineering
ALL_RULE = "all"  # analysis_v2_1.eligible: every network-series publication of the window
POPULATIONS = ("network_series", "eligible")
POPULATION_NAME = {
    "network_series": "all network-series publications",
    "eligible": "eligible publications of the interdisciplinarity analysis (two or more units)",
}
TREND_POPULATION = "eligible"
TREND_MEASURE = "A_and_BC"
N_BOOT = 1000
# the trend bootstrap's default seed: the protocol's (uncertainty.bootstrap_seed), which A6 uses;
# build() passes the parsed protocol's seed. (The first build used 20261201; changed by the
# verifier, 30 Nov 2026, to follow A6.)
SEED = 20261210

# measure -> (description, rule on the presence frame: columns any_domain, A, B, C, V01)
MEASURES: dict[str, tuple[str, Callable[[pd.DataFrame], pd.Series]]] = {
    "any_domain_unit": (
        "at least one unit with a V01-V22 domain",
        lambda p: p["any_domain"],
    ),
    "A": ("at least one unit of group A (technical and quantitative)", lambda p: p["A"]),
    "BC": (
        "at least one unit of group B or C (clinical or diabetes-specialty unit)",
        lambda p: p["B"] | p["C"],
    ),
    "A_and_BC": ("units of group A and of group B or C", lambda p: p["A"] & (p["B"] | p["C"])),
    "A_not_BC": ("units of group A but none of B or C", lambda p: p["A"] & ~(p["B"] | p["C"])),
    "BC_not_A": ("units of group B or C but none of A", lambda p: ~p["A"] & (p["B"] | p["C"])),
    "neither": ("no unit of group A, B or C", lambda p: ~(p["A"] | p["B"] | p["C"])),
    "V01_and_BC": (
        "a V01 unit (computing, AI and engineering) and a unit of group B or C",
        lambda p: p[TECHNICAL_CORE] & (p["B"] | p["C"]),
    ),
    "A_and_B": (
        "units of group A and of group B (C may or may not be present)",
        lambda p: p["A"] & p["B"],
    ),
    "A_and_C": (
        "units of group A and of group C (B may or may not be present)",
        lambda p: p["A"] & p["C"],
    ),
}
PARTITION = ("A_and_BC", "A_not_BC", "BC_not_A", "neither")
COLUMNS = [
    "population",
    "rule",
    "year",
    "measure",
    "n_publications",
    "n_with",
    "share",
    "wilson_lo",
    "wilson_hi",
    "boot_lo",
    "boot_hi",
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
    shares computed on another cohort or label table than the validated run's)."""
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


def check_groups(groups: dict[str, Any]) -> dict[str, tuple[str, ...]]:
    """The protocol's analysis groups A, B and C must be the codes the question names (fault: a
    group edited in the protocol would silently change what "clinical" or "technical" means)."""
    got = {g: tuple(groups.get(g, ())) for g in EXPECTED_GROUPS}
    if got != EXPECTED_GROUPS:
        raise GuardError(f"The protocol's groups A-C are {got}, not {EXPECTED_GROUPS}.")
    if an.HUB_GROUP != "C" or tuple(an.HUB_GROUP_CODES) != EXPECTED_GROUPS["C"]:
        raise GuardError("The hub test's group is not group C: its presence cannot be compared.")
    an.group_code_map(groups)  # every V01-V22 code in exactly one group
    return got


def analysis_tables(root: Path, cfg: dict[str, Any], paths: dict[str, Path], driver: Any):
    """The analysis's publication table and de-duplicated occurrences (audited codes), built by
    the analysis's own functions after the driver's guards. Returns (pubs, occ, settings,
    guard record)."""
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
    return an.publication_table(c, occ), occ, settings, guard


# --------------------------------------------------------------------------------------
# Presence and the table
# --------------------------------------------------------------------------------------


def presence(
    occ: pd.DataFrame, pubs: pd.DataFrame, groups: dict[str, tuple[str, ...]]
) -> pd.DataFrame:
    """One row per publication of pubs (same index): year, n_units, size_stratum, span, the
    number of distinct domains from the matrix (n_domains), any_domain, one column per V01-V22
    code (analysis_v2_1.domain_matrix) and one per group (any of its codes present)."""
    m = an.domain_matrix(occ, pubs["pmid"])
    out = pubs[["pmid", "year", "n_units", "size_stratum", "span"]].reset_index(drop=True)
    codes = m.reset_index(drop=True)
    out = pd.concat([out, codes], axis=1)
    out["n_domains"] = codes.sum(axis=1).astype("int64")
    out["any_domain"] = out["n_domains"] > 0
    for g, members in groups.items():
        out[g] = codes[list(members)].any(axis=1)
    if not (out["n_domains"] == out["span"]).all():
        raise GuardError("The domain matrix and the publication table disagree on the span.")
    out.index = pubs.index
    return out


def populations(
    pubs: pd.DataFrame, window: tuple[int, int], eligible_rule: str
) -> dict[str, tuple[str, pd.DataFrame]]:
    """population -> (rule, its publications of the window), by analysis_v2_1.eligible."""
    rules = dict(zip(POPULATIONS, (ALL_RULE, eligible_rule), strict=True))
    return {name: (rule, an.eligible(pubs, window, rule)) for name, rule in rules.items()}


def flags(p: pd.DataFrame) -> pd.DataFrame:
    """Each measure as a boolean column; the four partition columns must cover every
    publication exactly once."""
    f = pd.DataFrame({name: rule(p).astype(bool) for name, (_, rule) in MEASURES.items()})
    if not (f[list(PARTITION)].sum(axis=1) == 1).all():
        raise GuardError("The four exclusive measures do not partition the publications.")
    return f


def measure_rows(
    population: str, rule: str, label: str, f: pd.DataFrame, boot: an.Boot
) -> list[dict[str, Any]]:
    n = len(f)
    rows = []
    for name in MEASURES:
        k = int(f[name].sum())
        lo, hi = an.wilson_clipped(k, n)
        b_lo, b_hi = an.bootstrap_proportion(k, n, boot)
        rows.append(
            {
                "population": population,
                "rule": rule,
                "year": label,
                "measure": name,
                "n_publications": n,
                "n_with": k,
                "share": k / n if n else float("nan"),
                "wilson_lo": lo,
                "wilson_hi": hi,
                "boot_lo": b_lo,
                "boot_hi": b_hi,
            }
        )
    return rows


def table(
    pres: pd.DataFrame,
    pubs: pd.DataFrame,
    window: tuple[int, int],
    eligible_rule: str,
    boot: an.Boot,
) -> pd.DataFrame:
    """Per population, year (and pooled over the window) and measure: the publications, those
    with the measure, the share, Wilson 95% and bootstrap 95%."""
    rows = []
    years = list(range(window[0], window[1] + 1))
    pooled = f"{window[0]}-{window[1]}"
    for name, (rule, g) in populations(pubs, window, eligible_rule).items():
        f = flags(pres.loc[g.index])
        yr = pres.loc[g.index, "year"]
        for y in years:
            rows += measure_rows(name, rule, str(y), f.loc[(yr == y).to_numpy()], boot)
        rows += measure_rows(name, rule, pooled, f, boot)
    return pd.DataFrame(rows, columns=COLUMNS)


# --------------------------------------------------------------------------------------
# Checks against the validated run
# --------------------------------------------------------------------------------------


def _same(mine: pd.Series, theirs: pd.Series, what: str, source: str) -> None:
    """Two label -> count series must be equal, label by label."""
    a = mine.astype("int64").sort_index()
    b = theirs.astype("int64").sort_index()
    if list(a.index) != list(b.index):
        raise GuardError(f"{what}: the rows differ from {source} ({list(a.index)} here).")
    bad = a.index[(a != b).to_numpy()]
    if len(bad):
        y = bad[0]
        raise GuardError(
            f"{what} differ from {source} in {len(bad)} rows, e.g. {y}: {int(a[y])} here, "
            f"{int(b[y])} there."
        )


def _by_label(df: pd.DataFrame, col: str = "year") -> pd.DataFrame:
    return df.assign(**{col: df[col].astype(str)}).set_index(col)


def check_against_run(
    tab: pd.DataFrame,
    pres: pd.DataFrame,
    pubs: pd.DataFrame,
    window: tuple[int, int],
    eligible_rule: str,
    groups_all: dict[str, tuple[str, ...]],
    run_files: dict[str, pd.DataFrame],
) -> list[str]:
    """The consistency checks of the module docstring. Returns the checks passed, in words; stops
    on the first difference."""
    years = [str(y) for y in range(window[0], window[1] + 1)]
    pooled = f"{window[0]}-{window[1]}"
    labels = [*years, pooled]
    t = tab.set_index(["population", "measure", "year"]).sort_index()
    n_of = {p: t.xs((p, "any_domain_unit"))["n_publications"].reindex(labels) for p in POPULATIONS}
    k_of = {p: t.xs((p, "any_domain_unit"))["n_with"].reindex(labels) for p in POPULATIONS}

    # 1. the populations
    span = _by_label(run_files[SPAN]).reindex(labels)
    _same(n_of["eligible"], span["n_eligible"], "Eligible publications", SPAN)
    den = run_files[DENOMINATOR]
    den_all = _by_label(den.loc[den["rule"] == ALL_RULE]).reindex(labels)
    _same(
        n_of["network_series"],
        den_all["network_series"],
        "Network-series publications",
        DENOMINATOR,
    )

    # 2. domain-bearing units
    den_dom = _by_label(den.loc[den["rule"] == "at_least_1_domain_unit"]).reindex(labels)
    _same(
        k_of["network_series"],
        den_dom["n_eligible"],
        "Network-series publications with a domain-bearing unit",
        f"{DENOMINATOR} (rule at_least_1_domain_unit)",
    )
    miss = _by_label(run_files[MISSINGNESS]).reindex(labels)
    _same(
        k_of["network_series"],
        miss["publications"] - miss["n_no_domain_unit"],
        "Network-series publications with a domain-bearing unit",
        f"{MISSINGNESS} (publications - n_no_domain_unit)",
    )
    elig = an.eligible(pubs, window, eligible_rule)
    pe = pres.loc[elig.index]

    def per_label(values: pd.Series, frame: pd.DataFrame) -> pd.Series:
        y = frame["year"].astype(str)
        s = values.groupby(y).sum().reindex(years, fill_value=0)
        return pd.concat([s, pd.Series({pooled: int(values.sum())})])

    _same(
        per_label(pe["n_domains"] >= 2, pe),
        span["n_span_ge_2"],
        "Eligible publications with two or more domains (from the matrix)",
        SPAN,
    )
    _same(
        per_label(pe["n_domains"] >= 3, pe),
        span["n_span_ge_3"],
        "Eligible publications with three or more domains (from the matrix)",
        SPAN,
    )

    # 3a. per-code presence, network series
    net = an.eligible(pubs, window, ALL_RULE)
    pn = pres.loc[net.index]
    cp = run_files[CODE_PRESENCE].assign(year=lambda d: d["year"].astype(str))
    cp = cp.loc[cp["year"].isin(labels)]
    with_units = pn.loc[pn["n_units"] > 0]
    n_codes = 0
    for code in an.DOMAINS:
        theirs = cp.loc[cp["code"] == code].set_index("year").reindex(labels)
        _same(
            per_label(pn[code], pn),
            theirs["n_with_code"],
            f"Network-series publications with {code}",
            CODE_PRESENCE,
        )
        _same(
            per_label(with_units["n_units"] > 0, with_units),
            theirs["publications"],
            "Network-series publications with a unit",
            CODE_PRESENCE,
        )
        n_codes += 1

    # 3b. pair counts by window, eligible publications
    pairs = run_files[PAIRS]
    n_pairs = 0
    for w, g in pairs.groupby("window"):
        lo, hi = (int(v) for v in str(w).split("-"))
        pw = pe.loc[pe["year"].between(lo, hi)]
        m = pw[list(an.DOMAINS)].to_numpy(dtype=np.int64)
        co = m.T @ m
        idx = {c: i for i, c in enumerate(an.DOMAINS)}
        a = g["domain_a"].map(idx).to_numpy()
        b = g["domain_b"].map(idx).to_numpy()
        mine = pd.DataFrame(
            {
                "n_papers_pair": co[a, b],
                "n_papers_a": co[a, a],
                "n_papers_b": co[b, b],
                "n_eligible": len(pw),
            },
            index=g.index,
        )
        for col in mine.columns:
            _same(mine[col], g[col], f"{col}, window {w}", PAIRS)
        n_pairs += len(g)

    # 3c. groups: the eight-group span of s09
    gs = _by_label(run_files[GROUP_SPAN]).reindex(labels)
    n_groups = pe[list(groups_all)].sum(axis=1)
    _same(
        per_label(pd.Series(True, index=pe.index), pe),
        gs["n_eligible"],
        "Eligible publications",
        GROUP_SPAN,
    )
    _same(
        per_label(n_groups >= 2, pe),
        gs["n_span_ge_2"],
        "Eligible publications with two or more groups",
        GROUP_SPAN,
    )
    _same(
        per_label(n_groups >= 3, pe),
        gs["n_span_ge_3"],
        "Eligible publications with three or more groups",
        GROUP_SPAN,
    )

    # 3d. group C's presence and its pairs with V01, V02 and V03 (hub test, group C as one label)
    hub = run_files[HUB_PRESENCE]
    hub = hub.loc[(hub["domain"] == "C") & (hub["statistic"] == "papers_with_domain")]
    hp = run_files[HUB_PAIRS]
    windows = list(dict.fromkeys(hub["window"].astype(str)))
    if not windows or pooled not in windows:
        raise GuardError(f"{HUB_PRESENCE} has no group C row for the pooled window {pooled}.")
    mine_c, theirs_c, mine_n, theirs_n = {}, {}, {}, {}
    mine_p, theirs_p = {}, {}
    for w in windows:
        lo, hi = (int(v) for v in w.split("-"))
        pw = pe.loc[pe["year"].between(lo, hi)]
        row = hub.loc[hub["window"].astype(str) == w]
        if len(row) != 1:
            raise GuardError(f"{HUB_PRESENCE}: {len(row)} group C rows for window {w}.")
        mine_c[w], theirs_c[w] = int(pw["C"].sum()), int(row["observed"].iloc[0])
        mine_n[w], theirs_n[w] = len(pw), int(row["n_eligible"].iloc[0])
        for code in EXPECTED_GROUPS["A"]:
            sel = (hp["window"].astype(str) == w) & (
                ((hp["domain_a"] == code) & (hp["domain_b"] == "C"))
                | ((hp["domain_a"] == "C") & (hp["domain_b"] == code))
            )
            if int(sel.sum()) != 1:
                raise GuardError(f"{HUB_PAIRS}: {int(sel.sum())} rows for {code} and C, {w}.")
            mine_p[f"{w} {code}"] = int((pw[code] & pw["C"]).sum())
            theirs_p[f"{w} {code}"] = int(hp.loc[sel, "observed"].iloc[0])
    _same(pd.Series(mine_n), pd.Series(theirs_n), "Eligible publications", HUB_PRESENCE)
    _same(
        pd.Series(mine_c),
        pd.Series(theirs_c),
        "Eligible publications with a unit of group C",
        f"{HUB_PRESENCE} (papers_with_domain, C)",
    )
    _same(
        pd.Series(mine_p),
        pd.Series(theirs_p),
        "Eligible publications with a V01, V02 or V03 unit and a unit of group C",
        f"{HUB_PAIRS} (observed)",
    )

    return [
        f"eligible publications per year and pooled equal {SPAN} (n_eligible)",
        f"network-series publications per year and pooled equal {DENOMINATOR} (rule all)",
        "network-series publications with a domain-bearing unit equal "
        f"{DENOMINATOR} (rule at_least_1_domain_unit) and {MISSINGNESS} "
        "(publications - n_no_domain_unit)",
        "eligible publications with two and with three or more distinct domains, from the "
        f"matrix, equal {SPAN} (n_span_ge_2, n_span_ge_3)",
        f"network-series presence of each of the {n_codes} V01-V22 codes per year and pooled "
        f"equals {CODE_PRESENCE} (n_with_code; publications)",
        f"all {n_pairs} pair counts of {PAIRS} (n_papers_pair, n_papers_a, n_papers_b, "
        "n_eligible) are reproduced from the matrix",
        "eligible publications with two and with three or more of the eight analysis groups, "
        f"from the group presence, equal {GROUP_SPAN} (n_eligible, n_span_ge_2, n_span_ge_3)",
        f"eligible publications with a unit of group C in each of the {len(windows)} windows "
        f"({', '.join(windows)}) equal the run's saved group C presence, {HUB_PRESENCE} "
        f"(papers_with_domain of C, n_eligible), and those with V01, V02 and V03 each beside "
        f"group C equal {HUB_PAIRS} (observed)",
        f"the four exclusive measures ({', '.join(PARTITION)}) partition every population",
    ]


# --------------------------------------------------------------------------------------
# The trend
# --------------------------------------------------------------------------------------


def _unadjusted(n_y: np.ndarray, k_y: np.ndarray, x: np.ndarray) -> tuple[float, bool]:
    """Logit of the outcome on the centered year (cell counts, unpenalized)."""
    live = n_y > 0
    beta, ok = an._fit_cells(x[live, None], n_y[live], k_y[live])
    return float(beta[1]), ok


def trend(
    g: pd.DataFrame,
    outcome: pd.Series,
    window: tuple[int, int],
    n_boot: int = N_BOOT,
    seed: int = SEED,
) -> dict[str, Any]:
    """The yearly trend of a binary outcome among publications g (columns year, size_stratum):
    the odds ratio per year, unadjusted and adjusted for the size strata (the A6 routine
    analysis_v2_1._fit_both, linear-year model), with percentile bootstrap 95% CIs over
    publications, and the size-standardized annual shares (the A6 categorical model)."""
    years = list(range(window[0], window[1] + 1))
    center = (years[0] + years[-1]) / 2
    x = np.asarray(years, dtype=float) - center
    n_years, n_strata = len(years), len(an.STRATA)
    yi = g["year"].map({y: i for i, y in enumerate(years)}).to_numpy()
    si = g["size_stratum"].map({s: j for j, s in enumerate(an.STRATA)}).to_numpy()
    if pd.isna(yi).any() or pd.isna(si).any():
        raise GuardError("Every publication of the trend needs a year in the window and a stratum.")
    cell = yi.astype(int) * n_strata + si.astype(int)
    y = outcome.reindex(g.index).to_numpy(bool).astype(float)
    C = n_years * n_strata

    def counts(c: np.ndarray, out: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        n = np.bincount(c, minlength=C).reshape(n_years, n_strata).astype(float)
        k = np.bincount(c, weights=out, minlength=C).reshape(n_years, n_strata)
        return n, k

    ref = an.reference_distribution(g).reindex(list(an.STRATA)).fillna(0.0).to_numpy(float)
    n, k = counts(cell, y)
    crude_slope, crude_ok = _unadjusted(n.sum(axis=1), k.sum(axis=1), x)
    main = an._fit_both(n, k, years, ref, center)
    adj_slope = main.lin_params.get("year_linear", float("nan"))

    rng = np.random.default_rng(seed)
    N = len(cell)
    crude_b, adj_b, std_b = [], [], []
    skipped = not_converged = changed = 0
    for _ in range(int(n_boot)):
        idx = rng.integers(0, N, N)
        nb, kb = counts(cell[idx], y[idx])
        if np.any((ref > 0) & (nb.sum(axis=0) == 0)) or np.any(
            (n.sum(axis=1) > 0) & (nb.sum(axis=1) == 0)
        ):
            skipped += 1
            continue
        cs, cok = _unadjusted(nb.sum(axis=1), kb.sum(axis=1), x)
        fb = an._fit_both(nb, kb, years, ref, center)
        not_converged += int(not (cok and fb.converged))
        crude_b.append(cs)
        std_b.append(fb.std)
        same = (
            fb.structural_zero_strata == main.structural_zero_strata
            and fb.structural_one_strata == main.structural_one_strata
            and fb.degenerate_years == main.degenerate_years
        )
        changed += int(not same)
        if same:
            adj_b.append(fb.lin_params.get("year_linear", float("nan")))

    def pct(v: list[float] | np.ndarray) -> tuple[float, float, int]:
        a = np.asarray([z for z in v if np.isfinite(z)], dtype=float)
        if not len(a):
            return float("nan"), float("nan"), 0
        lo, hi = np.percentile(a, [2.5, 97.5])
        return float(lo), float(hi), len(a)

    def odds(slope: float, boots: list[float], converged: bool) -> dict[str, Any]:
        lo, hi, nb = pct(boots)
        return {
            "log_odds_per_year": float(slope),
            "odds_ratio_per_year": an._exp(slope),
            "odds_ratio_boot_lo": an._exp(lo),
            "odds_ratio_boot_hi": an._exp(hi),
            "boot_n": nb,
            "main_fit_converged": bool(converged),
        }

    std_arr = np.asarray(std_b) if std_b else np.full((0, n_years), np.nan)
    n_y, k_y = n.sum(axis=1), k.sum(axis=1)
    standardized = []
    for i, yr in enumerate(years):
        lo, hi, nb = pct(std_arr[:, i])
        standardized.append(
            {
                "year": yr,
                "n_publications": int(n_y[i]),
                "crude_share": float(k_y[i] / n_y[i]) if n_y[i] else float("nan"),
                "standardized_share": float(main.std[i]),
                "boot_lo": lo,
                "boot_hi": hi,
                "boot_n": nb,
            }
        )
    d_lo, d_hi, d_n = pct(std_arr[:, -1] - std_arr[:, 0]) if len(std_arr) else (np.nan,) * 3
    return {
        "window": f"{window[0]}-{window[1]}",
        "n_publications": int(N),
        "n_with_outcome": int(y.sum()),
        "year_center": center,
        "unadjusted": odds(crude_slope, crude_b, crude_ok),
        "adjusted_for_size_strata": {
            **odds(adj_slope, adj_b, main.converged),
            "stratum_log_odds": {
                t: float(v) for t, v in main.lin_params.items() if t.startswith("stratum")
            },
            "reference_stratum": an.STRATA[0],
            "structural_zero_strata": list(main.structural_zero_strata),
            "structural_one_strata": list(main.structural_one_strata),
            "degenerate_years": list(main.degenerate_years),
        },
        "standardized_by_year": standardized,
        "standardized_diff_last_minus_first": float(main.std[-1] - main.std[0]),
        "standardized_diff_boot_lo": d_lo,
        "standardized_diff_boot_hi": d_hi,
        "standardized_diff_boot_n": d_n,
        "reference_distribution": {s: float(r) for s, r in zip(an.STRATA, ref, strict=True)},
        "n_boot": int(n_boot),
        "seed": int(seed),
        "boot_skipped_missing_level": skipped,
        "boot_level_pattern_changed": changed,
        "boot_not_converged": not_converged,
    }


def trend_lines(t: dict[str, Any]) -> list[str]:
    u, a = t["unadjusted"], t["adjusted_for_size_strata"]
    return [
        f"Both A and (B or C), eligible publications {t['window']} (n = {t['n_publications']:,}): "
        f"odds ratio per year {u['odds_ratio_per_year']:.3f} (95% CI "
        f"{u['odds_ratio_boot_lo']:.3f} to {u['odds_ratio_boot_hi']:.3f}), unadjusted;",
        f"  {a['odds_ratio_per_year']:.3f} (95% CI {a['odds_ratio_boot_lo']:.3f} to "
        f"{a['odds_ratio_boot_hi']:.3f}) adjusted for the size strata "
        f"(percentile bootstrap over publications, {a['boot_n']:,} resamples).",
    ]


# --------------------------------------------------------------------------------------
# Building and writing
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
    """Everything that is written, after every check."""
    driver = load_driver()
    analysis = root / ANALYSIS
    cfg = yaml.safe_load(analysis.read_text())
    man = run_manifest(root, run)
    protocol = man.get("analysis_protocol") or {}
    if protocol.get("path") != ANALYSIS or protocol.get("sha256") != sha(analysis):
        raise GuardError(f"{ANALYSIS} is not the protocol the validated run followed.")
    if driver.DOMAIN_SOURCE != "audited":
        raise GuardError("The run's domain source is not the audited labels.")
    paths = driver.input_paths(root, cfg)
    inputs = check_inputs(root, paths, man)
    run_outputs = check_run_outputs(root, man, run)
    pubs, occ, settings, guard = analysis_tables(root, cfg, paths, driver)
    recorded_overrides = (man.get("guards") or {}).get("overrides_applied")
    if guard.get("overrides_applied") != recorded_overrides:
        raise GuardError(
            f"{guard.get('overrides_applied')} audit overrides applied here, "
            f"{recorded_overrides} in the validated run."
        )
    groups = check_groups(settings.groups)
    groups_all = {g: tuple(c) for g, c in settings.groups.items()}
    window = settings.primary
    net = an.eligible(pubs, window, ALL_RULE)
    pres = presence(occ, net, groups_all)
    boot = (settings.n_boot, settings.seed)
    tab = table(pres, pubs, window, settings.eligible_rule, boot)
    checks = check_against_run(
        tab,
        pres,
        pubs,
        window,
        settings.eligible_rule,
        groups_all,
        {rel: pd.read_csv(root / run / rel) for rel in RUN_FILES},
    )
    elig = an.eligible(pubs, window, settings.eligible_rule)
    pe = pres.loc[elig.index]
    tr = trend(pe, MEASURES[TREND_MEASURE][1](pe), window, n_boot, settings.seed)
    module_now = sha(root / MODULE)
    return {
        "table": tab,
        "trend": tr,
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
                "groups": {g: list(c) for g, c in groups.items()},
                "domains": "distinct V01-V22 codes of a publication's listed units "
                "(analysis_v2_1.domain_matrix on the de-duplicated occurrences); audited codes "
                f"(driver DOMAIN_SOURCE {driver.DOMAIN_SOURCE!r}, "
                f"{guard.get('overrides_applied')} overrides); V23 and procedural states carry "
                "no domain",
                "populations": {
                    "network_series": f"analysis_v2_1.eligible, rule {ALL_RULE!r}: "
                    + POPULATION_NAME["network_series"],
                    "eligible": f"analysis_v2_1.eligible, rule {settings.eligible_rule!r}: "
                    + POPULATION_NAME["eligible"],
                },
                "window": list(window),
                "measures": {name: desc for name, (desc, _) in MEASURES.items()},
                "partition": list(PARTITION),
                "intervals": "wilson_lo/hi: Wilson 95% (analysis_v2_1.wilson_clipped); "
                "boot_lo/hi: percentile bootstrap 95% (analysis_v2_1.bootstrap_proportion, "
                f"{settings.n_boot} resamples, protocol seed {settings.seed})",
            },
            "analysis_module": {
                "path": MODULE,
                "sha256": module_now,
                "equals_the_run": (man.get("modules_sha256") or {}).get(MODULE) == module_now,
            },
            "checks_passed": checks,
        },
    }


def trend_record(tr: dict[str, Any]) -> dict[str, Any]:
    return {
        "population": TREND_POPULATION,
        "measure": TREND_MEASURE,
        "description": MEASURES[TREND_MEASURE][0],
        "unadjusted_model": "logit(outcome) ~ (year - center); unpenalized "
        "(analysis_v2_1._fit_cells on year cells)",
        "adjusted_model": "logit(outcome) ~ (year - center) + C(size stratum 2, 3-4, 5-7, 8+): "
        "the A6 linear-year model, units only (analysis_v2_1._fit_both); the standardized "
        "annual shares are its categorical-year model standardized to the pooled eligible "
        "publications' stratum distribution",
        "interval": "percentile bootstrap over publications, 2.5th and 97.5th percentiles; the "
        "same resamples for both models; a resample that empties a year or a reference stratum "
        "is skipped and counted; an adjusted slope is kept only when the resample keeps the "
        "main fit's levels",
        **tr,
        "lines": trend_lines(tr),
    }


def write(result: dict[str, Any], out: Path) -> dict[str, str]:
    """The table and its manifest under out; returns the table's sha256. Nothing else in out is
    touched."""
    out.mkdir(parents=True, exist_ok=True)
    result["table"].to_csv(out / TABLE, index=False)
    outputs = {TABLE: sha(out / TABLE)}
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
        "results": {"trend": trend_record(result["trend"])},
        "versions": {
            "python": sys.version.split()[0],
            "numpy": np.__version__,
            "pandas": pd.__version__,
        },
        "outputs_sha256": outputs,
    }
    (out / MANIFEST).write_text(json.dumps(_json_safe(manifest), indent=2) + "\n")
    return outputs


def main(argv: list[str] | None = None) -> dict[str, Any]:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=ROOT / OUT, help="folder for the outputs")
    ap.add_argument("--n-boot", type=int, default=N_BOOT, help="bootstrap resamples (trend)")
    args = ap.parse_args(argv)
    result = build(n_boot=args.n_boot)
    write(result, args.out.resolve())
    for line in trend_lines(result["trend"]):
        print(line)
    for check in result["record"]["checks_passed"]:
        print(f"checked: {check}")
    return result


if __name__ == "__main__":
    main()
