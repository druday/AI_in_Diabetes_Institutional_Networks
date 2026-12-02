"""The standardized-unit level of the network analysis, and the four-level comparison table.

Uday (first author), 30 Nov 2026: collaboration is reported at two co-primary levels,
institutions (outputs_v2/analysis_v2_1/institutions_validated/, built by a_run_v2_1.py) and
standardized units (rules v2: config/units_std_v2.yaml and its lock; tables in
data/labels_v2/units_std/v2/). This script computes the unit level on the network series with the
institution level's definitions, windows, seeds and methods (config/analysis_v2_1.yaml,
institution_level; src/ai_diabetology/network_v2_1.py): only the node map changes
(src/ai_diabetology/unit_level_v2.py). Units that name no department (V23) and units with no
institution are not nodes.

Steps, each mirroring the institution run's folder of the same name:

- a3_network: network_by_window.csv (every level computed here: standardized units for the
  periods, years, two-year rolling windows, the pooled 2016-2025 window and the 2019-2025
  windows; institution x domain, and the institution and affiliation-text levels recomputed, for
  the periods, the pooled window and the 2019-2025 windows), partners_distribution.csv,
  units_by_period.csv and top_units.csv (standardized units).
- a4_null: the curveball null (1,000 samples, seed 20261302, burn-in 20 and thinning 5 trades
  per row) for the five periods and the 2019-2025 windows, at the standardized-unit and the
  institution x domain level; the k >= 2 rows check (seed 20261306) for the standardized units'
  periods. No null for the pooled window, years or rolling windows (as for institutions).
- a2_structure: samples of equal size with the institution run's m (2,000 per period, 370 per
  year, 820 per rolling window, 720 per 2019-2025 window; 1,000 draws) and the same seed streams
  as the institution run (seed 20261301, keys [seed, first year, last year]) for standardized
  units, and for the periods and 2019-2025 windows at the institution x domain and
  affiliation-text levels; draw-by-draw differences between windows of one level. Each level
  samples its own rows (2016-2019: 2,293 standardized-unit rows, 2,345 institution rows, 2,351
  affiliation-text rows), so one seed draws different publications at different levels: draws
  are independent across levels, not matched or paired samples (review, 30 Nov 2026).
- a7_participation: fixed partner tiers on full windows and the samples of equal size; retention
  and entry between consecutive periods on full periods and paired samples; tier transitions.
- a13_within_between: standardized-unit ties within one institution and between institutions
  (distinct ties, tie instances and tie weight), and the publication-level shares with Wilson and
  bootstrap intervals (seed 20261303), by window and by funding category.
- a10_funding: the standardized-unit network per funding category, full and size-matched (the
  institution run's m: 1,500 for the pooled window), pooled 2016-2025 and by period.
- levels: levels_by_period.csv, the four-level table (affiliation text, standardized units,
  institution x domain, institutions); the institution level and the affiliation-text periods are
  read from the institution run, after the recomputation here is checked equal to them.
- MANIFEST.json: inputs' SHA-256 (the rules lock included), code SHA-256, versions, seeds, m,
  run times and outputs' SHA-256. The project run's folder is then made read-only, as the
  institution run's (a_run_v2_1.make_read_only; fault, review of 30 Nov 2026: the first run's
  folder was left writable).

The "close pairs merged" sensitivity (--close-merged; after the hand check of rules v2, scored
30 Nov 2026: 39 of 64 judged close kept-apart pairs were judged the same unit). Definition, fixed
before any result: every close pair as the hand check defines it
(scripts/revision/unit_std_check.close_candidates on std_unit_table.parquet, jmin =
check.close_jaccard_min of config/units_std_v2.yaml, no exclusions: one institution, one
standardized domain, both named, both with network-series publications, unit keys without the
site with token Jaccard >= jmin) is merged transitively (union-find; unit_level_v2.
close_merged_node_map), each connected group becoming one node; every other standardized unit
keeps its node. Everything else is the run above: the standardized-unit level is computed with
this node map (its rows are labeled standardized_units_close_merged), the other levels are
recomputed and checked equal to the main run's level table, and the level table gets the
variant as a fifth level beside the main run's standardized-unit rows. It is an upper bound for
merging: it also merges close pairs that are not one unit. Written once, to
outputs_v2/analysis_v2_1/units_std_v2_close_merged/, with close_merge/ (pairs, groups, summary)
and compare_with_main.csv (the main run's standardized units and the variant side by side); the
main run's folder is read, never written.

Usage:
    python scripts/revision/a_run_units_std_v2.py [--workers 8] [--close-merged]
        [--out DIR --n-samples N]
--out writes a scratch run outside the project (then --n-samples may cut every sample count and
the clean-tree check is skipped). The project run is written once, to
outputs_v2/analysis_v2_1/units_std_v2/ (with --close-merged, units_std_v2_close_merged/).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import networkx
import numpy as np
import pandas as pd
import scipy
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import analysis_v2_1 as an  # noqa: E402
from ai_diabetology import geofund_v2_1 as gf  # noqa: E402
from ai_diabetology import mixing_v2_1 as mx  # noqa: E402
from ai_diabetology import network_v2_1 as nw  # noqa: E402
from ai_diabetology import unit_level_v2 as ul  # noqa: E402
from ai_diabetology.analysis_v2_1 import GuardError  # noqa: E402

ANALYSIS = "config/analysis_v2_1.yaml"
RULES = "config/units_std_v2.yaml"
LOCK = "config/units_std_v2.lock.json"
STD_UNITS = "data/labels_v2/units_std/v2/std_units.parquet"
STD_TABLE = "data/labels_v2/units_std/v2/std_unit_table.parquet"
STD_MANIFEST = "outputs_v2/unit_std/v2/manifest.json"
STD_SUMMARY = "outputs_v2/unit_std/v2/summary.json"
INST_RUN = "outputs_v2/analysis_v2_1/institutions_validated"
INST_FILES = (
    "a1_a2_counts/periods.csv",
    "a2_structure/windows.csv",
    "a2_structure/subsample_summary.csv",
    "a3_network/network_by_window.csv",
    "a4_null/null_by_window.csv",
    "a13_within_between/institution_domain_network.csv",
)
TARGET = "outputs_v2/analysis_v2_1/units_std_v2"
CLOSE_TARGET = "outputs_v2/analysis_v2_1/units_std_v2_close_merged"
CHECK_SCRIPT = "scripts/revision/unit_std_check.py"
# the main run's files the close-merged run reads (levels and the comparison)
MAIN_FILES = (
    "levels/levels_by_period.csv",
    "a3_network/network_by_window.csv",
    "a4_null/null_by_window.csv",
    "a2_structure/subsample_summary.csv",
    "a2_structure/subsample_differences.csv",
    "a7_participation/retention.csv",
    "a13_within_between/tie_kinds_by_window.csv",
    "a10_funding/network_by_stratum_size_matched.csv",
)
CODE = (
    "src/ai_diabetology/unit_level_v2.py",
    "src/ai_diabetology/network_v2_1.py",
    "src/ai_diabetology/analysis_v2_1.py",
    "src/ai_diabetology/mixing_v2_1.py",
    "src/ai_diabetology/geofund_v2_1.py",
    "scripts/revision/a_run_units_std_v2.py",
    "scripts/revision/a_run_v2_1.py",
)
CONFIGS = (
    "config/analysis_v2_1.yaml",
    "config/units_std_v2.yaml",
    "config/units_std_v2.lock.json",
)
STD = "standardized_units"
CLOSE = ul.CLOSE_MERGED
IDOM = "institution_domain"
TEXT = "affiliation_text"
INST = "institutions"
# which windows each level gets here (A3), and which get samples of equal size and a null
A3_FAMILIES = {
    STD: ("period", "year", "rolling", "pooled", "s01"),
    IDOM: ("period", "pooled", "s01"),
    INST: ("period", "pooled", "s01"),
    TEXT: ("period", "pooled", "s01"),
}
SUB_FAMILIES = {
    STD: ("period", "year", "rolling", "s01"),
    IDOM: ("period", "s01"),
    TEXT: ("period", "s01"),
}
NULL_FAMILIES = {STD: ("period", "s01"), IDOM: ("period", "s01")}
K2_LEVELS = (STD,)
TIE_FAMILIES = ("period", "year", "rolling", "pooled", "s01")
PAIR_FAMILIES = ("period", "year", "pooled", "s01")
STRATA_FAMILIES = ("pooled", "period")
LEVEL_WINDOW_FAMILIES = ("period", "pooled", "s01")
TOP_N = 25


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else ""


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def code_paths(close_merged: bool = False) -> list[str]:
    """Every file of code and configuration the run executes or reads as settings: the project
    modules loaded (after the institution driver is loaded, and the hand check's script for the
    close-merged run), the drivers and the configs."""
    load_script("a_run_v2_1")
    extra: tuple[str, ...] = ()
    if close_merged:
        load_script("unit_std_check")
        extra = (CHECK_SCRIPT,)
    mods = sorted(
        str(Path(m.__file__).resolve().relative_to(ROOT))
        for name, m in list(sys.modules.items())
        if name.startswith("ai_diabetology") and getattr(m, "__file__", None)
    )
    return sorted({*mods, *CODE, *CONFIGS, *extra})


def variant_of(family: str) -> str:
    """The institution run's variant name for a family: s01 windows are variant s01."""
    return "s01" if family == "s01" else "main"


# --------------------------------------------------------------------------------------
# Input checks
# --------------------------------------------------------------------------------------


def check_rules(root: Path) -> dict[str, Any]:
    """The rules file equals its lock, and the build's manifest records that lock and the
    standardized-unit tables as they are on disk."""
    lock = json.loads((root / LOCK).read_text())
    if sha(root / RULES) != lock["sha256"]:
        raise GuardError(f"{RULES} is not the file its lock froze.")
    man = json.loads((root / STD_MANIFEST).read_text())
    if man.get("rules_sha256") != lock["sha256"] or man["lock"]["sha256"] != lock["sha256"]:
        raise GuardError("The standardized-unit build was not made with the locked rules.")
    for rel in (STD_UNITS, STD_TABLE, STD_SUMMARY):
        if man["outputs_sha256"].get(rel) != sha(root / rel):
            raise GuardError(f"{rel} is not the file the standardized-unit build wrote.")
    stale = [r for r, h in man["inputs_sha256"].items() if sha(root / r) != h]
    if stale:
        raise GuardError(f"The standardized-unit build read other versions of {stale}.")
    return {
        "lock_sha256": lock["sha256"],
        "build_commit": man.get("commit"),
        "build_inputs_current": True,
    }


def check_institution_run(root: Path) -> dict[str, Any]:
    """The institution run's files read here are the ones its manifest records."""
    man = json.loads((root / INST_RUN / "MANIFEST.json").read_text())
    for rel in INST_FILES:
        if man["outputs_sha256"].get(rel) != sha(root / INST_RUN / rel):
            raise GuardError(f"{INST_RUN}/{rel} is not the file the institution run wrote.")
    return {"label": man.get("label"), "commit": man.get("commit"), "seeds": man.get("seeds")}


def institution_m(windows: pd.DataFrame) -> tuple[dict[str, int], dict[tuple[str, str], int]]:
    """m per family (variant main; s01 for the 2019-2025 windows) and per funding (family,
    window), as the institution run fixed them."""
    w = windows.copy()
    w["stratum"] = w["stratum"].fillna("")
    fam_m: dict[str, int] = {}
    for fam in ("period", "year", "rolling", "s01"):
        x = w.loc[(w["family"] == fam) & (w["variant"] == variant_of(fam)) & (w["stratum"] == "")]
        ms = set(x["m"].dropna().astype(int))
        if len(ms) != 1:
            raise GuardError(f"The institution run has no single m for the {fam} family: {ms}.")
        fam_m[fam] = ms.pop()
    strat_m: dict[tuple[str, str], int] = {}
    x = w.loc[(w["stratum"] != "") & (w["variant"] == "main")]
    for (fam, lab), g in x.groupby(["family", "window"]):
        ms = set(g["m"].dropna().astype(int))
        if len(ms) == 1:
            strat_m[(str(fam), str(lab))] = ms.pop()
    return fam_m, strat_m


# --------------------------------------------------------------------------------------
# The run
# --------------------------------------------------------------------------------------


class Clock:
    def __init__(self, progress: bool):
        self.t = time.perf_counter()
        self.times: dict[str, float] = {}
        self.progress = progress

    def done(self, step: str) -> None:
        now = time.perf_counter()
        self.times[step] = round(now - self.t, 3)
        self.t = now
        if self.progress:
            print(f"  {step}: {self.times[step]:.1f} s", flush=True)


def build_levels(
    occ: pd.DataFrame,
    cohort: pd.DataFrame,
    std_units: pd.DataFrame,
    institutions: pd.DataFrame,
    std_map: pd.DataFrame | None = None,
) -> dict[str, tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]]:
    """level -> (node map, publication nodes, per publication), each from network_v2_1's
    publication_nodes with that level's node map. std_map replaces the standardized-unit node
    map (the close-merged run); None is the main run's."""
    maps = {
        STD: ul.std_unit_node_map(std_units, institutions) if std_map is None else std_map,
        IDOM: ul.institution_domain_map(std_units),
        INST: nw.node_map(institutions, "main"),
    }
    out = {}
    for level, m in maps.items():
        pn, pp = nw.publication_nodes(occ, m, cohort)
        out[level] = (m, pn, pp)
    sn = nw.string_nodes(occ)
    pn, pp = nw.publication_nodes(occ, sn, cohort, by="string_id")
    out[TEXT] = (sn, pn, pp)
    return out


def network_rows(windows: dict[tuple, nw.Window]) -> pd.DataFrame:
    rows = []
    for (level, _fam, _lab), w in windows.items():
        rows.append({"level": level, **nw.network_row(w)})
    return pd.DataFrame(rows)


def check_recomputed(net: pd.DataFrame, existing: pd.DataFrame) -> pd.DataFrame:
    """The institution and affiliation-text networks recomputed here equal the institution run's
    (institutions: variant main for the periods and the pooled window, s01 for its windows;
    affiliation text: variant s07_strings, periods). Returns the comparison; stops on a
    difference."""
    rows = []
    cols = [c for c in nw.METRIC_LIST if c in existing.columns]
    for level, variant_for in ((INST, variant_of), (TEXT, lambda f: "s07_strings")):
        mine = net.loc[net["level"] == level]
        for r in mine.itertuples(index=False):
            v = variant_for(r.family)
            ex = existing.loc[
                (existing["variant"] == v)
                & (existing["family"] == r.family)
                & (existing["window"] == r.window)
            ]
            if not len(ex):
                rows.append(
                    {
                        "level": level,
                        "family": r.family,
                        "window": r.window,
                        "variant": v,
                        "in_institution_run": False,
                        "equal": np.nan,
                    }
                )
                continue
            a = np.array([getattr(r, c) for c in cols], dtype=float)
            b = ex.iloc[0][cols].to_numpy(dtype=float)
            eq = bool(np.allclose(a, b, rtol=1e-9, atol=1e-12, equal_nan=True))
            if not eq:
                bad = [
                    c
                    for c, x, y in zip(cols, a, b, strict=True)
                    if not np.isclose(x, y, equal_nan=True)
                ]
                raise GuardError(
                    f"The {level} network recomputed for {r.window} ({r.family}) differs from the "
                    f"institution run's in {bad}: the node-set swap does not reproduce it."
                )
            rows.append(
                {
                    "level": level,
                    "family": r.family,
                    "window": r.window,
                    "variant": v,
                    "in_institution_run": True,
                    "equal": True,
                    "n_metrics": len(cols),
                }
            )
    return pd.DataFrame(rows)


def check_main_run(root: Path) -> dict[str, Any]:
    """The main run's files read by the close-merged run are the ones its manifest records."""
    man = json.loads((root / TARGET / "MANIFEST.json").read_text())
    for rel in MAIN_FILES:
        if man["outputs_sha256"].get(rel) != sha(root / TARGET / rel):
            raise GuardError(f"{TARGET}/{rel} is not the file the main unit-level run wrote.")
    return {"folder": TARGET, "commit": man.get("commit"), "created_at": man.get("created_at")}


def close_pairs(root: Path, std_table: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    """The hand check's close pairs, with its threshold and no exclusions."""
    rules = yaml.safe_load((root / RULES).read_text())
    jmin = float(rules["check"]["close_jaccard_min"])
    pairs = load_script("unit_std_check").close_candidates(std_table, jmin)
    return pairs, jmin


def group_rows(groups: pd.DataFrame, table: pd.DataFrame) -> pd.DataFrame:
    """close_merge/groups.csv: each merged standardized unit with its group, display name,
    institution and network-series publications."""
    info = table.set_index("std_unit_id")[
        [
            "display_name",
            "institution_name",
            "country_code",
            "n_publications",
            "unit_key",
            "site_key",
        ]
    ]
    g = groups.join(info, on="std_unit_id")
    gp = g.groupby("group_id")["n_publications"].transform("sum")
    g = g.assign(group_publications_summed=gp)
    return g.sort_values(
        ["group_size", "group_publications_summed", "group_id", "n_publications", "std_unit_id"],
        ascending=[False, False, True, False, True],
    ).reset_index(drop=True)


def token_jaccard(a: str, b: str) -> float:
    """The hand check's similarity of two unit keys (close_candidates: token sets)."""
    x, y = set(str(a).split()), set(str(b).split())
    return len(x & y) / len(x | y) if x | y else float("nan")


def chaining(rows: pd.DataFrame, pairs: pd.DataFrame, jmin: float) -> tuple[pd.DataFrame, dict]:
    """How far transitive merging reaches beyond the close pairs themselves. Per group
    (close_merge/group_chaining.csv): the member pairs, those whose unit keys have a token
    Jaccard below jmin (joined only through other members: chaining), the smallest Jaccard,
    distinct unit keys and site keys, and the members' display names. Summary: those counts
    over all groups, and two kinds of direct close pair: Jaccard 1 at two different site keys
    (one name at two named sites, which the rules keep apart, S4) and pairs where one key's
    tokens are a strict subset of the other's (e.g. "department medicine" and "department
    nuclear medicine")."""
    out = []
    for gid, g in rows.groupby("group_id", sort=False):
        keys = g["unit_key"].astype(str).tolist()
        js = [token_jaccard(keys[i], keys[j]) for i in range(len(keys)) for j in range(i)]
        out.append(
            {
                "group_id": gid,
                "institution_name": g["institution_name"].iloc[0],
                "country_code": g["country_code"].iloc[0],
                "std_domain": g["std_domain"].iloc[0],
                "group_size": len(g),
                "group_publications_summed": int(g["n_publications"].sum()),
                "n_member_pairs": len(js),
                "n_member_pairs_below_jmin": int(sum(j < jmin for j in js)),
                "min_jaccard": float(min(js)),
                "n_distinct_unit_keys": int(g["unit_key"].nunique()),
                "n_distinct_site_keys": int(g["site_key"].fillna("").nunique()),
                "display_names": " | ".join(g["display_name"].astype(str)),
            }
        )
    per = pd.DataFrame(out)
    site = dict(zip(rows["std_unit_id"], rows["site_key"].fillna(""), strict=True))
    key = dict(zip(rows["std_unit_id"], rows["unit_key"].astype(str), strict=True))
    j1 = pairs["jaccard"].eq(1)
    j1_sites = int(
        sum(
            site[a] != site[b]
            for a, b in zip(pairs.loc[j1, "std_unit_a"], pairs.loc[j1, "std_unit_b"], strict=True)
        )
    )
    subset = 0
    for a, b in zip(pairs["std_unit_a"], pairs["std_unit_b"], strict=True):
        x, y = set(key[a].split()), set(key[b].split())
        subset += int(x != y and (x < y or y < x))
    big = per.loc[per["group_size"] >= 3]
    chained = per.loc[per["n_member_pairs_below_jmin"] > 0]
    summary = {
        "groups_of_three_or_more": len(big),
        "groups_with_a_member_pair_below_jmin": len(chained),
        "standardized_units_in_those_groups": int(chained["group_size"].sum()),
        "member_pairs_in_all_groups": int(per["n_member_pairs"].sum()),
        "member_pairs_below_jmin": int(per["n_member_pairs_below_jmin"].sum()),
        "share_member_pairs_below_jmin": float(
            per["n_member_pairs_below_jmin"].sum() / per["n_member_pairs"].sum()
        )
        if len(per)
        else float("nan"),
        "member_pairs_in_groups_of_three_or_more": int(big["n_member_pairs"].sum()),
        "member_pairs_below_jmin_in_groups_of_three_or_more": int(
            big["n_member_pairs_below_jmin"].sum()
        ),
        "groups_with_two_or_more_site_keys": int((per["n_distinct_site_keys"] >= 2).sum()),
        "close_pairs_jaccard_1_at_two_site_keys": j1_sites,
        "close_pairs_one_key_a_strict_token_subset": subset,
    }
    return per, summary


def merge_summary(pairs: pd.DataFrame, groups: pd.DataFrame, n_std_nodes: int) -> dict:
    sizes = groups.drop_duplicates("group_id")["group_size"].astype(int)
    return {
        "close_pairs": len(pairs),
        "close_pair_institutions": int(pairs["institution_id"].nunique()) if len(pairs) else 0,
        "close_pairs_jaccard_1": int((pairs["jaccard"] == 1).sum()) if len(pairs) else 0,
        "standardized_units_in_a_pair": len(groups),
        "groups": len(sizes),
        "standardized_units_merged_away": int(len(groups) - len(sizes)),
        "group_size_counts": {str(k): int(v) for k, v in sizes.value_counts().sort_index().items()},
        "largest_group": int(sizes.max()) if len(sizes) else 0,
        "node_standardized_units_before": n_std_nodes,
        "node_standardized_units_after": int(n_std_nodes - (len(groups) - len(sizes))),
    }


def compare_with_main(main: dict[str, pd.DataFrame], var: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """compare_with_main.csv: the main run's standardized units and the close-merged variant side
    by side, by period and pooled. main and var: the same output tables (relative path ->
    frame), the variant's standardized-unit rows still labeled standardized_units."""
    rows: list[dict[str, Any]] = []

    def add(section, fam, win, metric, stat, a, b, stratum=""):
        num = all(isinstance(x, (int, float, np.integer, np.floating)) for x in (a, b))
        rows.append(
            {
                "section": section,
                "family": fam,
                "window": win,
                "stratum": stratum,
                "metric": metric,
                "statistic": stat,
                "main": a,
                "close_merged": b,
                "difference": float(b) - float(a) if num else np.nan,
            }
        )

    def one(df: pd.DataFrame, **eq) -> pd.Series:
        x = df
        for k, v in eq.items():
            x = x.loc[x[k] == v]
        if len(x) != 1:
            raise GuardError(f"Comparison: {len(x)} rows for {eq}.")
        return x.iloc[0]

    net = "a3_network/network_by_window.csv"
    wins = [
        (r.family, r.window)
        for r in main[net].itertuples(index=False)
        if r.level == STD and r.family in ("period", "pooled")
    ]
    for fam, win in wins:
        a = one(main[net], level=STD, family=fam, window=win)
        b = one(var[net], level=STD, family=fam, window=win)
        for m in ("n_rows", "n_nodes", "n_edges", "lcc_share", "transitivity", "n_components"):
            add("network", fam, win, m, "observed", a[m], b[m])
    nb = "a4_null/null_by_window.csv"
    ss = "a2_structure/subsample_summary.csv"
    for fam, win in wins:
        if fam != "period":
            continue
        for m in ul.BAND_METRICS:
            a = one(main[nb], level=STD, family=fam, window=win, null_rows="all", metric=m)
            b = one(var[nb], level=STD, family=fam, window=win, null_rows="all", metric=m)
            for st in ("null_mean", "band_lo", "band_hi", "position"):
                add("null", fam, win, m, st, a[st], b[st])
        for m in ("n_nodes", "lcc_share", "transitivity"):
            a = one(main[ss], level=STD, family=fam, window=win, metric=m)
            b = one(var[ss], level=STD, family=fam, window=win, metric=m)
            for st in ("mean", "p2_5", "p97_5"):
                add("equal_size", fam, win, m, st, a[st], b[st])
    sd = "a2_structure/subsample_differences.csv"
    periods = [w for f, w in wins if f == "period"]
    for m in ("lcc_share", "transitivity"):
        key = dict(level=STD, family="period", window_from=periods[0], window_to=periods[-1])
        a = one(main[sd], metric=m, **key)
        b = one(var[sd], metric=m, **key)
        span = f"{periods[0]} to {periods[-1]}"
        for st in ("mean_difference", "p2_5", "p97_5"):
            add("equal_size_change", "period", span, m, st, a[st], b[st])
    rt = "a7_participation/retention.csv"
    for r in main[rt].itertuples(index=False):
        if r.family != "period" or r.basis != "size_matched":
            continue
        a = one(main[rt], family="period", basis="size_matched", window_from=r.window_from)
        b = one(var[rt], family="period", basis="size_matched", window_from=r.window_from)
        for m in ("retention", "entry"):
            for st, col in (("mean", m), ("p2_5", f"{m}_p2_5"), ("p97_5", f"{m}_p97_5")):
                add("equal_size_retention", "period", f"{r.window_from} to {r.window_to}", m, st,
                    a[col], b[col])  # fmt: skip
    tk = "a13_within_between/tie_kinds_by_window.csv"
    for fam, win in wins:
        a = one(main[tk], family=fam, window=win)
        b = one(var[tk], family=fam, window=win)
        for m in ("n_ties_within", "share_ties_within", "share_tie_weight_within"):
            add("within_institution", fam, win, m, "observed", a[m], b[m])
    fs = "a10_funding/network_by_stratum_size_matched.csv"
    pooled = main[fs].loc[(main[fs]["family"] == "pooled") & (main[fs]["metric"] == "lcc_share")]
    for r in pooled.itertuples(index=False):
        a = one(main[fs], family="pooled", window=r.window, stratum=r.stratum, metric="lcc_share")
        b = one(var[fs], family="pooled", window=r.window, stratum=r.stratum, metric="lcc_share")
        for st in ("mean", "p2_5", "p97_5"):
            add("funding_size_matched", "pooled", r.window, "lcc_share", st, a[st], b[st],
                r.stratum)  # fmt: skip
    return pd.DataFrame(rows)


def check_levels_equal(mine: pd.DataFrame, main: pd.DataFrame, exact: bool) -> None:
    """The levels recomputed by the close-merged run (all but the variant) equal the main run's
    level table: every column with full samples (exact), the network columns with --n-samples."""
    keep = [lv for lv in ul.LEVELS if lv != STD]
    a = mine.loc[mine["level"].isin(keep)].drop(columns=["level_order"]).reset_index(drop=True)
    b = main.loc[main["level"].isin(keep)].drop(columns=["level_order"]).reset_index(drop=True)
    cols = list(b.columns) if exact else ["level", "family", "window", "n_rows", "n_nodes",
                                          "n_edges", *ul.BAND_METRICS]  # fmt: skip
    if len(a) != len(b) or list(a.columns) != list(b.columns):
        raise GuardError("The recomputed levels do not have the main run's rows and columns.")
    for c in cols:
        x, y = a[c], b[c]
        if pd.api.types.is_numeric_dtype(y) and pd.api.types.is_numeric_dtype(x):
            same = np.allclose(x.to_numpy(float), y.to_numpy(float), rtol=1e-12, equal_nan=True)
        else:
            same = x.astype(str).tolist() == y.astype(str).tolist()
        if not same:
            raise GuardError(f"The recomputed levels differ from the main run's in {c!r}.")


def relabel_level(df: Any) -> Any:
    """The close-merged run's standardized-unit rows carry the variant's level name."""
    if isinstance(df, pd.DataFrame) and "level" in df.columns:
        return df.assign(level=df["level"].replace({STD: CLOSE}))
    return df


def unit_rows(w: nw.Window, table: pd.DataFrame) -> pd.DataFrame:
    """A period's standardized units: institution_table's measures with the unit's institution,
    standardized name and domain."""
    t = nw.institution_table(w).rename(columns={"node_id": "std_unit_id"})
    info = table.set_index("std_unit_id")[
        [
            "institution_id",
            "institution_name",
            "country_code",
            "display_name",
            "std_domain",
            "institution_itself",
        ]
    ]
    t = t.join(info, on="std_unit_id")
    t.insert(0, "window", w.label)
    return t.drop(columns=["component"])


def top_rows(units: pd.DataFrame, n: int) -> pd.DataFrame:
    rows = []
    for lab, g in units.groupby("window", sort=False):
        for by in ("partners", "strength"):
            top = g.sort_values([by, "std_unit_id"], ascending=[False, True]).head(n)
            for rank, r in enumerate(top.itertuples(index=False), start=1):
                rows.append(
                    {
                        "window": lab,
                        "rank_by": by,
                        "rank": rank,
                        "std_unit_id": r.std_unit_id,
                        "display_name": r.display_name,
                        "institution_name": r.institution_name,
                        "country_code": r.country_code,
                        "std_domain": r.std_domain,
                        "n_publications": int(r.n_publications),
                        "partners": int(r.partners),
                        "strength": float(r.strength),
                    }
                )
    return pd.DataFrame(rows)


def run(
    root: Path = ROOT,
    out: Path | None = None,
    workers: int = 8,
    n_samples: int | None = None,
    progress: bool = True,
    close_merged: bool = False,
) -> Path:
    clock = Clock(progress)
    scratch = out is not None
    if scratch:
        out = Path(out).resolve()
        if out.is_relative_to(ROOT.resolve()) or out.is_relative_to(Path(root).resolve()):
            raise GuardError("--out writes outside the project.")
        target = out
    else:
        if n_samples is not None:
            raise GuardError("--n-samples is for a scratch run (--out) only.")
        dirty = git("status", "--porcelain", "--", *code_paths(close_merged))
        if dirty:
            raise GuardError(f"Commit the run's code and configs first: {dirty.splitlines()}.")
        target = root / (CLOSE_TARGET if close_merged else TARGET)
    partial = target.with_name(target.name + ".partial")
    if target.exists() or partial.exists():
        raise GuardError(f"{target} (or its .partial) exists: the run is written once.")

    cfg = yaml.safe_load((root / ANALYSIS).read_text())
    settings = an.settings_from_protocol(cfg)
    nsettings = nw.network_settings(cfg)
    if not nsettings.accepted:
        raise GuardError("institution_level of the analysis protocol is not accepted.")
    n_null = nsettings.n_samples if n_samples is None else int(n_samples)
    n_rep = nsettings.n_repeats if n_samples is None else int(n_samples)
    n_boot = nsettings.n_boot if n_samples is None else int(n_samples)
    il = cfg["institution_level"]["inputs"]
    input_rel = {
        "analysis_protocol": ANALYSIS,
        "rules": RULES,
        "rules_lock": LOCK,
        "std_units": STD_UNITS,
        "std_unit_table": STD_TABLE,
        "std_manifest": STD_MANIFEST,
        "std_summary": STD_SUMMARY,
        "cohort": cfg["cohort"]["table"],
        "occurrences": "data/labels_v2/unit_occurrences.parquet",
        "institutions": il["institutions"],
        "funding": il["funding"],
        "institution_run_manifest": f"{INST_RUN}/MANIFEST.json",
        **{f"institution_run:{f}": f"{INST_RUN}/{f}" for f in INST_FILES},
    }
    if close_merged:
        input_rel |= {
            "main_run_manifest": f"{TARGET}/MANIFEST.json",
            **{f"main_run:{f}": f"{TARGET}/{f}" for f in MAIN_FILES},
        }
    missing = [r for r in input_rel.values() if not (root / r).exists()]
    if missing:
        raise GuardError(f"Inputs missing: {missing}.")
    inputs_sha = {r: sha(root / r) for r in input_rel.values()}
    rules_check = check_rules(root)
    inst_check = check_institution_run(root)
    main_check = check_main_run(root) if close_merged else None
    clock.done("input checks")

    cohort = pd.read_parquet(root / input_rel["cohort"])
    occ = pd.read_parquet(root / input_rel["occurrences"], columns=["pmid", "string_id", "unit_id"])
    std_units = pd.read_parquet(root / STD_UNITS)
    std_table = pd.read_parquet(root / STD_TABLE)
    institutions = pd.read_parquet(root / input_rel["institutions"])
    funding = pd.read_parquet(root / input_rel["funding"])
    ir = {f: pd.read_csv(root / INST_RUN / f) for f in INST_FILES}
    periods = ir["a1_a2_counts/periods.csv"]
    fam_m, strat_m = institution_m(ir["a2_structure/windows.csv"])
    strata = gf.funding_strata(funding, cohort)
    c = nw.cohort_frame(cohort)
    n_series = int(c["in_network_series"].sum())
    clock.done("read inputs")

    close_info: dict[str, Any] = {}
    if close_merged:
        pairs, jmin = close_pairs(root, std_table)
        std_map, groups = ul.close_merged_node_map(std_units, std_table, pairs, institutions)
        levels = build_levels(occ, cohort, std_units, institutions, std_map)
        inst_of = ul.node_attributes(std_map, ul.std_unit_institutions(std_units))
        std_dom = ul.node_attributes(std_map, ul.std_unit_domains(std_units))
        n_before = int(ul.std_unit_node_map(std_units)["node_id"].nunique())
        close_info = {
            "jaccard_min": jmin,
            "pairs": "scripts/revision/unit_std_check.close_candidates(std_unit_table, jmin), "
            "no exclusions",
            "merge": "transitive (union-find); a group's node is its smallest std_unit_id",
            **merge_summary(pairs, groups, n_before),
        }
        g_rows = group_rows(groups, std_table)
        g_chain, close_info["chaining"] = chaining(g_rows, pairs, jmin)
    else:
        levels = build_levels(occ, cohort, std_units, institutions)
        inst_of = ul.std_unit_institutions(std_units)
        std_dom = ul.std_unit_domains(std_units)
    wins = nw.window_list(periods, tuple(settings.primary), s01=tuple(settings.check))
    s01_labels = tuple(lab for fam, lab, _, _ in wins if fam == "s01")
    if s01_labels != tuple(nsettings.s01_windows):
        raise GuardError(f"The 2019-2025 windows {s01_labels} are not the protocol's.")
    windows: dict[tuple[str, str, str], nw.Window] = {}
    for level, fams in A3_FAMILIES.items():
        _m, pn, pp = levels[level]
        for fam, lab, s, e in wins:
            if fam in fams:
                windows[(level, fam, lab)] = nw.build_window(
                    pn, pp, fam, lab, s, e, variant=variant_of(fam)
                )
    clock.done("node maps and windows")

    outputs: dict[str, Any] = {}
    net = network_rows(windows)
    recheck = check_recomputed(net, ir["a3_network/network_by_window.csv"])
    outputs["a3_network/network_by_window.csv"] = ul.rename_level_columns(net)
    outputs["levels/recomputed_check.csv"] = recheck
    outputs["a3_network/partners_distribution.csv"] = ul.rename_level_columns(
        pd.concat(
            [
                nw.partners_distribution(w).assign(level=lv)
                for (lv, _f, _), w in windows.items()
                if lv in (STD, IDOM)
            ],
            ignore_index=True,
        )
    )
    ubp = pd.concat(
        [
            unit_rows(w, std_table)
            for (lv, f, _), w in windows.items()
            if lv == STD and f in ("period", "pooled")
        ],
        ignore_index=True,
    )
    if close_merged:
        size = groups.drop_duplicates("group_id").set_index("group_id")["group_size"]
        ubp["close_group_size"] = ubp["std_unit_id"].map(size).fillna(1).astype(int)
        outputs["close_merge/pairs.csv"] = pairs
        outputs["close_merge/groups.csv"] = g_rows
        outputs["close_merge/group_chaining.csv"] = g_chain
        outputs["close_merge/summary.json"] = close_info
    outputs["a3_network/units_by_period.csv"] = ubp
    outputs["a3_network/top_units.csv"] = top_rows(ubp, TOP_N)
    clock.done("A3")

    # A2 sizes: the institution run's m per family (and per funding window), checked against
    # every window here; the m the a2 rule would give on this level's rows is recorded beside it.
    win_rows = []
    sub_keys: list[tuple[str, str, str]] = []
    for (level, fam, lab), w in windows.items():
        if fam not in SUB_FAMILIES.get(level, ()):
            continue
        m = fam_m[fam]
        if w.n_rows < m:
            raise GuardError(f"{level} window {lab} has {w.n_rows} rows, fewer than m = {m}.")
        same = [x.n_rows for (lv, f, _), x in windows.items() if lv == level and f == fam]
        win_rows.append(
            {
                "level": level,
                "family": fam,
                "window": lab,
                "start_year": w.start_year,
                "end_year": w.end_year,
                "variant": w.variant,
                "n_rows": w.n_rows,
                "m": m,
                "m_rule_on_these_rows": nw.common_m(
                    same, nsettings.m_fraction, nsettings.m_significant_figures
                ),
                "m_source": "institution run (a2_structure/windows.csv), one size for every level",
                "sampling_fraction": m / w.n_rows,
                "n_repeats": n_rep,
                "seed_key": json.dumps(nw._key(nsettings.subsample_seed, w)),
                "stratum": "",
            }
        )
        sub_keys.append((level, fam, lab))
    labels = list(nw.FUNDING_STRATA)
    by_label = {lab: strata.index[strata.eq(lab)] for lab in labels}
    _m, pn_std, pp_std = levels[STD]
    a10_win: dict[tuple, nw.Window] = {}
    a10_m: dict[tuple, int | None] = {}
    for fam, lab, s, e in wins:
        if fam not in STRATA_FAMILIES:
            continue
        a10_m[(fam, lab)] = strat_m.get((fam, lab))
        for st in labels:
            a10_win[("main", fam, lab, st)] = nw.build_window(
                pn_std, pp_std, fam, lab, s, e, pmids=by_label[st], variant="main"
            )
    a10_keys = []
    for key, w in a10_win.items():
        m = a10_m.get((key[1], key[2]))
        if m is None:
            continue
        if w.n_rows < m:
            raise GuardError(f"Funding category {key[3]} of {key[2]} has {w.n_rows} rows < m {m}.")
        a10_keys.append(key)
        win_rows.append(
            {
                "level": STD,
                "family": key[1],
                "window": key[2],
                "start_year": w.start_year,
                "end_year": w.end_year,
                "variant": "main",
                "n_rows": w.n_rows,
                "m": m,
                "m_rule_on_these_rows": np.nan,
                "m_source": "institution run (a2_structure/windows.csv), one size for every level",
                "sampling_fraction": m / w.n_rows,
                "n_repeats": n_rep,
                "seed_key": json.dumps(
                    [nsettings.subsample_seed, w.start_year, w.end_year, labels.index(key[3])]
                ),
                "stratum": key[3],
            }
        )
    partial.mkdir(parents=True)
    windows_csv = pd.DataFrame(win_rows)
    if close_merged:
        windows_csv = relabel_level(windows_csv)
    (partial / "a2_structure").mkdir(parents=True, exist_ok=True)
    (partial / "a2_structure/windows.csv").write_bytes(windows_csv.to_csv(index=False).encode())
    outputs["a2_structure/windows.csv"] = windows_csv
    written_before_draws = datetime.now(UTC).isoformat(timespec="seconds")

    # The null chains, the samples of equal size and the funding draws, in one pool.
    null_keys: list[tuple[str, str, str, bool]] = []
    reuse: dict[tuple, tuple] = {}
    for (level, fam, lab), w in windows.items():
        if fam not in NULL_FAMILIES.get(level, ()):
            continue
        key = (level, fam, lab, False)
        if fam == "s01":
            twin = [
                k
                for k in windows
                if k[0] == level
                and k[1] == "period"
                and windows[k].start_year == w.start_year
                and windows[k].end_year == w.end_year
            ]
            if twin and nw._same_rows(windows[twin[0]], w):
                reuse[key] = (*twin[0], False)
                continue
        null_keys.append(key)
    for level, fam, lab in list(windows):
        if level in K2_LEVELS and fam == "period":
            null_keys.append((level, fam, lab, True))
    tasks: list[tuple] = []
    cost: list[float] = []
    for level, fam, lab, k2 in null_keys:
        w = windows[(level, fam, lab)]
        names = nsettings.k2_metrics if k2 else nw.NULL_METRICS
        seed = nsettings.k2_seed if k2 else nsettings.null_seed
        tasks.append(
            (
                nw.null_samples,
                (
                    w,
                    n_null,
                    nsettings.burn_in_trades_per_row,
                    nsettings.thin_trades_per_row,
                    seed,
                    names,
                    k2,
                ),
            )
        )
        cost.append(float(w.n_rows) * n_null)
    for key in sub_keys:
        w = windows[key]
        tasks.append((nw.subsample_draws, (w, fam_m[key[1]], n_rep, nsettings.subsample_seed)))
        cost.append(float(fam_m[key[1]]) * n_rep * 0.05)
    for key in a10_keys:
        w = a10_win[key]
        tasks.append(
            (
                nw.subsample_draws,
                (
                    w,
                    a10_m[(key[1], key[2])],
                    n_rep,
                    nsettings.subsample_seed,
                    (labels.index(key[3]),),
                ),
            )
        )
        cost.append(float(a10_m[(key[1], key[2])]) * n_rep * 0.05)

    def show(done: int, total: int) -> None:
        if progress and (done == total or done % 10 == 0):
            print(f"    null chains and draws: {done}/{total}", flush=True)

    t_pool = time.perf_counter()
    results = mx.run_pool(tasks, workers, cost, show)
    pool_seconds = time.perf_counter() - t_pool
    n_null_tasks = len(null_keys)
    null_res = dict(zip(null_keys, results[:n_null_tasks], strict=True))
    for key, src in reuse.items():
        null_res[key] = null_res[src]
    draws = dict(zip(sub_keys, results[n_null_tasks : n_null_tasks + len(sub_keys)], strict=True))
    a10_draws = dict(zip(a10_keys, results[n_null_tasks + len(sub_keys) :], strict=True))
    clock.done("A4 null chains, A2 samples and A10 draws (pool)")

    # A4 tables.
    nb, ch = [], []
    for key in sorted(
        null_res, key=lambda k: (ul.LEVELS.index(k[0]), k[3], k[1], windows[k[:3]].start_year)
    ):
        level, fam, lab, k2 = key
        w = windows[(level, fam, lab)]
        samples, record = null_res[key]
        names = nsettings.k2_metrics if k2 else nw.NULL_METRICS
        observed = nw.metrics(w.indptr, w.indices, w.n_cols)
        nb.append(
            nw.null_rows(w, observed, samples, names, null="k2plus" if k2 else "all").assign(
                level=level
            )
        )
        ch.append({"level": level, **nw.chain_row(w, record, samples, names)})
    null_df = pd.concat(nb, ignore_index=True)
    null_df["position"] = [
        ul.band_position(o, lo, hi)
        for o, lo, hi in zip(
            null_df["observed"], null_df["band_lo"], null_df["band_hi"], strict=True
        )
    ]
    outputs["a4_null/null_by_window.csv"] = ul.rename_level_columns(
        null_df[["level", *[c for c in null_df.columns if c != "level"]]]
    )
    outputs["a4_null/chains_by_window.csv"] = ul.rename_level_columns(pd.DataFrame(ch))

    # A2 tables.
    summ, diffs = [], []
    for (level, fam, lab), d in draws.items():
        s = nw.summarize_draws(d)
        s.insert(0, "m", fam_m[fam])
        s.insert(0, "variant", windows[(level, fam, lab)].variant)
        s.insert(0, "window", lab)
        s.insert(0, "family", fam)
        s.insert(0, "level", level)
        summ.append(s)
    for level, fams in SUB_FAMILIES.items():
        for fam in fams:
            labs = [lab for (lv, f, lab) in draws if lv == level and f == fam]
            pairs = list(zip(labs[:-1], labs[1:], strict=True))
            if len(labs) > 2:
                pairs.append((labs[0], labs[-1]))
            for a_lab, b_lab in pairs:
                d = nw.draw_differences(draws[(level, fam, a_lab)], draws[(level, fam, b_lab)])
                for i, (col, val) in enumerate(
                    (
                        ("level", level),
                        ("family", fam),
                        ("variant", variant_of(fam)),
                        ("window_from", a_lab),
                        ("window_to", b_lab),
                    )
                ):
                    d.insert(i, col, val)
                diffs.append(d)
    sub_df = pd.concat(summ, ignore_index=True)
    outputs["a2_structure/subsample_summary.csv"] = ul.rename_level_columns(sub_df)
    outputs["a2_structure/subsample_differences.csv"] = ul.rename_level_columns(
        pd.concat(diffs, ignore_index=True)
    )
    clock.done("A4 and A2 tables")

    # A7 on the standardized units.
    tiers: list[dict[str, Any]] = []
    for (level, fam, lab), w in windows.items():
        if level != STD:
            continue
        tiers += nw.tier_rows_full(w)
        if (level, fam, lab) in draws:
            tiers += nw.tier_rows_matched(w, draws[(level, fam, lab)], fam_m[fam])
    outputs["a7_participation/tiers_by_window.csv"] = ul.rename_level_columns(pd.DataFrame(tiers))
    ret = []
    for fam in ("period", "s01"):
        ws = sorted(
            (w for (lv, f, _), w in windows.items() if lv == STD and f == fam),
            key=lambda w: w.start_year,
        )
        seen: set[str] = set()
        since = {"new_since_year": min(w.start_year for w in ws)}
        for i in range(1, len(ws)):
            row = nw.transition_row(ws[i - 1], ws[i], seen)
            seen |= nw._present(ws[i - 1])
            ret.append({"family": fam, **row, **since})
            d = nw.matched_transitions(
                ws[i - 1], ws[i], fam_m[fam], n_rep, nsettings.subsample_seed, ws[: i - 1]
            )
            ret.append({"family": fam, **nw.matched_row(ws[i - 1], ws[i], d, fam_m[fam]), **since})
    outputs["a7_participation/retention.csv"] = pd.DataFrame(ret)
    main_periods = sorted(
        (w for (lv, f, _), w in windows.items() if lv == STD and f == "period"),
        key=lambda w: w.start_year,
    )
    outputs["a7_participation/tier_transitions.csv"] = ul.rename_level_columns(
        nw.tier_transition_counts(main_periods)
    )
    clock.done("A7")

    # A13: ties within one institution and between institutions.
    outputs["a13_within_between/tie_kinds_by_window.csv"] = pd.DataFrame(
        [
            {"variant": w.variant, **ul.tie_kind_row(w, inst_of)}
            for (lv, f, _), w in windows.items()
            if lv == STD and f in TIE_FAMILIES
        ]
    )
    o = nw._occurrences(occ, c).drop_duplicates(["pmid", "unit_id"])
    o = o.merge(c[["pmid", "year", "in_network_series"]], on="pmid", how="left")
    so = ul.std_occurrences(o, levels[STD][0])
    upt = nw.unit_pair_table(so, ul.institution_nodes_of(inst_of), std_dom)
    if (upt["n_pairs_unknown"] > 0).any():
        raise GuardError("A standardized-unit pair has no institution.")
    pw = [w for w in wins if w[0] in PAIR_FAMILIES]
    pairs = [nw.within_between_rows(upt, pw, None, nsettings.network_bootstrap_seed, n_boot)]
    sw = [w for w in wins if w[0] in STRATA_FAMILIES]
    pairs.append(nw.within_between_rows(upt, sw, strata, nsettings.network_bootstrap_seed, n_boot))
    outputs["a13_within_between/pairs_by_window.csv"] = pd.concat(pairs, ignore_index=True)
    clock.done("A13")

    # A10: the standardized-unit network per funding category.
    a_run = load_script("a_run_v2_1")
    ns_a10 = replace(nsettings, n_repeats=n_rep)
    outputs |= {
        k: ul.rename_level_columns(v)
        for k, v in a_run.a10_tables(a10_win, a10_m, a10_draws, ns_a10).items()
    }
    clock.done("A10")

    # The four-level table.
    ex_net = ir["a3_network/network_by_window.csv"]
    ex_null = ir["a4_null/null_by_window.csv"]
    ex_sub = ir["a2_structure/subsample_summary.csv"]
    net_l = outputs["a3_network/network_by_window.csv"]
    lw = [(f, lab) for fam in LEVEL_WINDOW_FAMILIES for f, lab, _, _ in wins if f == fam]

    def here(level: str) -> pd.DataFrame:
        return net_l.loc[(net_l["level"] == level) & net_l["family"].isin(LEVEL_WINDOW_FAMILIES)]

    def sub_here(level: str) -> pd.DataFrame:
        return sub_df.loc[sub_df["level"] == level]

    def null_here(level: str) -> pd.DataFrame:
        return null_df.loc[null_df["level"] == level]

    inst_net = pd.concat(
        [
            ex_net.loc[(ex_net["variant"] == "main") & ex_net["family"].isin(["period", "pooled"])],
            ex_net.loc[(ex_net["variant"] == "s01") & (ex_net["family"] == "s01")],
        ]
    )
    inst_null = pd.concat(
        [
            ex_null.loc[(ex_null["variant"] == "main") & (ex_null["family"] == "period")],
            ex_null.loc[(ex_null["variant"] == "s01")],
        ]
    )
    inst_sub = pd.concat(
        [
            ex_sub.loc[(ex_sub["variant"] == "main") & (ex_sub["family"] == "period")],
            ex_sub.loc[(ex_sub["variant"] == "s01")],
        ]
    )
    text_ex = ex_net.loc[(ex_net["variant"] == "s07_strings") & (ex_net["family"] == "period")]
    text_here = here(TEXT)
    text_here = text_here.loc[text_here["family"] != "period"]
    src_inst = f"{INST_RUN} (a3_network, a4_null, a2_structure; variants main and s01)"
    parts = {
        TEXT: pd.concat(
            [
                ul.level_part(
                    TEXT,
                    f"{INST_RUN}/a3_network (variant s07_strings)",
                    text_ex,
                    None,
                    sub_here(TEXT),
                ),
                ul.level_part(
                    TEXT,
                    "this run (network_v2_1.string_nodes, as s07_strings)",
                    text_here,
                    None,
                    sub_here(TEXT),
                ),
            ],
            ignore_index=True,
        ),
        STD: ul.level_part(STD, "this run", here(STD), null_here(STD), sub_here(STD)),
        IDOM: ul.level_part(
            IDOM,
            "this run (institution x standardized domain of the node units)",
            here(IDOM),
            null_here(IDOM),
            sub_here(IDOM),
        ),
        INST: ul.level_part(INST, src_inst, inst_net, inst_null, inst_sub),
    }
    if close_merged:
        main_lv = pd.read_csv(
            root / TARGET / "levels/levels_by_period.csv", float_precision="round_trip"
        )
        recomputed = ul.levels_table(parts, lw)
        check_levels_equal(recomputed, main_lv, exact=n_samples is None)
        parts[CLOSE] = ul.level_part(
            CLOSE,
            "this run (standardized units, close pairs merged)",
            here(STD),
            null_here(STD),
            sub_here(STD),
        )
        parts[STD] = (
            main_lv.loc[main_lv["level"] == STD]
            .drop(columns=["level_order"])
            .assign(source=f"{TARGET} (levels/levels_by_period.csv)")
        )
        outputs["levels/levels_by_period.csv"] = ul.levels_table(
            parts, lw, ul.LEVELS_WITH_CLOSE_MERGED
        )
        main_tabs = {
            f: pd.read_csv(root / TARGET / f, float_precision="round_trip") for f in MAIN_FILES
        }
        outputs["compare_with_main.csv"] = compare_with_main(main_tabs, outputs)
    else:
        outputs["levels/levels_by_period.csv"] = ul.levels_table(parts, lw)
    ex_idom = ir["a13_within_between/institution_domain_network.csv"].assign(
        definition="institution x final code of every unit with an institution (V23 and "
        "UNRESOLVED included; institution run a13)"
    )
    mine_idom = net_l.loc[(net_l["level"] == IDOM) & (net_l["family"] == "period")].assign(
        definition="institution x standardized domain of the node units (V23 and units without "
        "an institution are not nodes; nests the standardized units)"
    )
    keep = [
        "definition",
        "window",
        "n_rows",
        "n_nodes",
        "n_edges",
        "lcc_share",
        "transitivity",
        "n_components",
        "mean_partners",
    ]
    outputs["levels/institution_domain_definitions.csv"] = pd.concat(
        [ul.rename_level_columns(ex_idom)[keep], mine_idom[keep]], ignore_index=True
    )
    clock.done("levels")

    # Write, then the manifest.
    hashes: dict[str, str] = {}
    for rel in sorted(outputs):
        obj = outputs[rel]
        if close_merged and rel not in ("levels/levels_by_period.csv", "compare_with_main.csv"):
            obj = relabel_level(obj)
        path = partial / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        data = (
            obj.to_csv(index=False).encode()
            if rel.endswith(".csv")
            else (json.dumps(obj, indent=2) + "\n").encode()
        )
        if rel == "a2_structure/windows.csv" and path.read_bytes() != data:
            raise GuardError("a2_structure/windows.csv changed after it was written.")
        path.write_bytes(data)
        hashes[rel] = hashlib.sha256(data).hexdigest()
    lv = outputs["levels/levels_by_period.csv"]
    summary = {
        "network_series": n_series,
        "publications_with_a_standardized_unit": int((levels[STD][2]["k"] >= 1).sum()),
        "publications_with_two_or_more_standardized_units": int((levels[STD][2]["k"] >= 2).sum()),
        "standardized_units_in_network_series": int(levels[STD][1]["node_id"].nunique()),
        "levels": {
            r.level: {
                "window": r.window,
                "n_nodes": int(r.n_nodes),
                "lcc_share": float(r.lcc_share),
                "transitivity": float(r.transitivity),
            }
            for r in lv.loc[lv["family"] == "pooled"].itertuples(index=False)
        },
    }
    manifest = {
        "stage": "units_std_v2",
        "meaning": (
            "the standardized-unit level (co-primary with institutions; Uday, 30 Nov 2026) and "
            "the four-level comparison, computed with the institution level's definitions, "
            "windows, seeds and methods; only the node map differs"
        ),
        **(
            {
                "stage": "units_std_v2_close_merged",
                "meaning": (
                    "sensitivity of the standardized-unit level: every close pair of the hand "
                    "check (no exclusions) merged transitively, an upper bound for merging after "
                    "the hand check found under-merging; everything else as the main unit-level "
                    "run, whose standardized-unit rows sit beside the variant's in the level "
                    "table and compare_with_main.csv"
                ),
                "close_merged": close_info,
                "main_run": main_check,
            }
            if close_merged
            else {}
        ),
        "scratch": scratch,
        "n_samples_override": n_samples,
        "workers": workers,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "script": "scripts/revision/a_run_units_std_v2.py",
        "commit": git("rev-parse", "HEAD"),
        "uncommitted_code_or_config": bool(
            git("status", "--porcelain", "--", *code_paths(close_merged))
        ),
        "analysis_protocol": {
            "path": ANALYSIS,
            "sha256": inputs_sha[ANALYSIS],
            "block": "institution_level",
            "accepted": nsettings.accepted,
        },
        "rules": {"file": RULES, "lock": LOCK, **rules_check},
        "institution_run": {"folder": INST_RUN, **inst_check},
        "inputs_sha256": inputs_sha,
        "modules_sha256": {m: sha(ROOT / m) for m in code_paths(close_merged)},
        "versions": {
            "python": sys.version.split()[0],
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "scipy": scipy.__version__,
            "networkx": networkx.__version__,
        },
        "seeds": {
            "subsampling": nsettings.subsample_seed,
            "null": nsettings.null_seed,
            "k2_rows_check": nsettings.k2_seed,
            "network_bootstrap": nsettings.network_bootstrap_seed,
            "stream_keys": "default_rng([seed, first year, last year]) per window, a "
            "fourth element for a funding category (0 US federal, 1 non-US "
            "or international, 2 no grant recorded in PubMed); A13 bootstrap "
            "[seed, first, last, 130(, category)]: the institution run's keys",
        },
        "samples": {"null": n_null, "subsample_repeats": n_rep, "bootstrap": n_boot},
        "settings": {
            "burn_in_trades_per_row": nsettings.burn_in_trades_per_row,
            "thin_trades_per_row": nsettings.thin_trades_per_row,
            "m_by_family": fam_m,
            "m_by_funding_window": {f"{f}:{w}": m for (f, w), m in a10_m.items()},
            "a3_families": A3_FAMILIES,
            "subsample_families": SUB_FAMILIES,
            "null_families": NULL_FAMILIES,
            "k2_rows_check_levels": list(K2_LEVELS),
            "nodes": {
                STD: "std_unit_id of units marked is_node (not V23, with an institution)",
                IDOM: "institution_id|std_domain of the same node units",
                INST: "institution_id (network_v2_1.node_map, main)",
                TEXT: "string_id (network_v2_1.string_nodes, as variant s07_strings)",
            },
            "weighting": "1/(k-1) for each pair of a publication's k >= 2 distinct nodes",
            "not_computed": [
                "no null for the pooled window, single years or rolling windows (as for "
                "institutions, acceptance.a4_null_windows)",
                "no null at the affiliation-text level (none in the institution run)",
            ],
        },
        "written_before_draws": {"a2_structure/windows.csv": written_before_draws},
        "run_times_seconds": {**clock.times, "pool_wall": round(pool_seconds, 3)},
        "outputs_sha256": hashes,
        "not_reproducible": [
            "a4_null/chains_by_window.csv (column seconds)",
            "MANIFEST.json run_times_seconds",
        ],
        "summary": summary,
    }
    (partial / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    partial.rename(target)
    if not scratch:
        load_script("a_run_v2_1").make_read_only(target)
    return target


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--n-samples", type=int, default=None)
    ap.add_argument("--close-merged", action="store_true")
    args = ap.parse_args()
    t0 = time.perf_counter()
    try:
        final = run(ROOT, args.out, args.workers, args.n_samples, close_merged=args.close_merged)
    except GuardError as e:
        sys.exit(f"Stopping: {e}")
    man = json.loads((final / "MANIFEST.json").read_text())
    print(
        f"Wrote {final} ({len(man['outputs_sha256'])} outputs) in {time.perf_counter() - t0:.0f} s"
    )


if __name__ == "__main__":
    main()
