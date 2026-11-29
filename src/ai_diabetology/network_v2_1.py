"""Institution-level network steps of the re-analysis (plan A2 structural checks, A3, A4, A7, A13).

The protocol is the block institution_level of config/analysis_v2_1.yaml, decided before any
institution-level result and accepted by Uday on 28 Nov 2026 (the lean path). The build spec is
docs/revision/ANALYSIS_NETWORK_SPEC.md, section 5. Where the two differ, the protocol wins; the
differences are listed at the end of this docstring. Functions are pure: they take frames and the
parsed protocol and return frames or dicts. Only the driver writes.

Rules built in (each tested in tests/test_network_v2_1.py from the fault it guards against):

- A node is an institution: the unit's institution_id, a ROR ID or a local ID. A unit with
  id_kind none is never a node; its units, occurrences and publications are counted. Two units of
  one institution on a paper make one node, so two departments of one institution make k = 1.
- A publication whose units have no identified institution (k = 0) is not a row; it is counted.
- Each pair of a publication's k >= 2 institutions gets 1/(k-1), so each institution gets incident
  weight 1 from the publication. Strength then equals the number of k >= 2 publications.
- Partners are distinct partner institutions. Tiers are fixed cuts on partners: 0, 1-2, 3-9, 10+.
- LCC share is over all institutions in the window, isolates included; the share among
  institutions with a partner is beside it. Transitivity is binary (3 x triangles / connected
  triples); mean local clustering is binary, over institutions with two or more partners. Both are
  undefined (NaN) when no institution has two partners, where networkx returns 0.
- A single-publication component is a component of two or more institutions fed by one k >= 2
  publication. Its share is over components of two or more institutions.
- The curveball trades rows (publications), each a Python set of column indices. A trade picks two
  distinct rows, pools the institutions they do not share, gives the first row a uniform random
  subset of the pool as large as its own unshared set, and the second the rest. Row and column
  sums stay fixed. The window's numpy Generator, from [seed, first year, last year], seeds one
  random.Random with its first integers(0, 2**63) draw; that Random drives randrange for the pair
  and sample on the sorted pool.
- Subsamples draw m rows without replacement (Generator.choice in PMID order). m is 0.9 x the
  smallest window of a family, rounded down to two significant figures, set on the main variant
  and reused by every variant of the family. A variant window smaller than m stops the stage.
- A13: every pair of a publication's distinct units is within one institution, between
  institutions, or unknown (a unit with no identified institution). Each pair gets
  1/(n_units - 1), so each unit has incident weight 1.
- The submitted ties are classed from the institutions of their two raw strings: within (both
  exactly one institution, the same), between (both at least one, none shared), partial (one
  shared, not the same single one), unknown (either has none). The frozen graphs must equal the
  rebuild from data/processed/publications.parquet, or the stage stops.

Random-number keys (numpy default_rng):

- subsampling 20261301: [seed, first, last], a fourth element for a funding stratum;
- the institution null 20261302 and the k >= 2 rows check 20261306: [seed, first, last];
- the A13 weight-share bootstrap 20261303: [seed, first, last, 130], a fifth element for a
  stratum. 130 is this table's fixed index (step 13, table 0), so an A9 or A10 table cannot take
  the same key. The shares of publications use analysis_v2_1.bootstrap_proportion.
- Sensitivity variants reuse the main stream (common random numbers). numpy pads a key to four
  words with zeros, so [s, a, b] and [s, a, b, 0] are one stream; stratum index 0 of a window
  therefore draws the window's own stream.

Where this module follows the protocol over the spec:

- VARIANTS adds with_meeting_abstracts (a11_deferred.with_meeting_abstracts, added in review).
- The null runs for the five periods and the s01 windows only (acceptance.a4_null_windows); the
  k >= 2 rows check (a4_null.k2_rows_check) runs on the five periods, seed 20261306, with a column
  null_rows (all, k2plus) in null_by_window.csv.
- null_by_window.csv adds null_median and each metric's half means (a4_null.statistics and
  mixing_check, amended in review).
- network_by_window.csv adds n_publications_with_unidentified (a3_network.unidentified_units).
- pairs_by_window.csv adds the within share among identified pairs, the count of publications
  whose pairs are all unknown, and the within cross-domain measures (a13_within_between,
  amended and added in review).
"""

from __future__ import annotations

import json
import multiprocessing
import random
import re
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal
from itertools import chain, combinations
from typing import Any, NamedTuple

import networkx as nx
import numpy as np
import pandas as pd
from scipy import sparse
from scipy.sparse.csgraph import connected_components

from ai_diabetology.analysis_v2_1 import DOMAINS, GuardError, bootstrap_proportion, wilson_clipped
from ai_diabetology.mixing_v2_1 import rng_key, two_sided_p
from ai_diabetology.network_metrics import build_collaboration_graph, global_metrics

TIER_LABELS = ("no partner", "1-2 partners", "3-9 partners", "10 or more partners")
TIER_KEYS = ("none", "low", "middle", "high")
TIER_CUTS = {"none": 0, "low": [1, 2], "middle": [3, 9], "high": 10}
ABSENT = "Absent"
NULL_DECIDED = ("lcc_share", "n_components", "transitivity")
NULL_PROPOSED = (
    "n_components_multi",
    "lcc_share_connected",
    "isolate_share",
    "mean_partners",
    "repeat_edge_share",
    "mean_local_clustering",
)
NULL_METRICS = (*NULL_DECIDED, *NULL_PROPOSED)
K2_METRICS = (
    "lcc_share",
    "lcc_share_connected",
    "n_components_multi",
    "transitivity",
    "mean_local_clustering",
    "repeat_edge_share",
    "mean_partners",
)
VARIANTS = (
    "main",
    "s01",
    "s02",
    "s03_parent",
    "s06_ror_only",
    "s07_strings",
    "with_meeting_abstracts",
)
FAMILIES = ("period", "year", "rolling", "pooled", "s01")
ID_KINDS = ("ror", "local", "none")
LOCAL_PREFIX = "LOC-"
ROR_URL = "ror.org"
METRIC_LIST = (
    "n_publications_network_series",
    "n_publications_no_institution",
    "n_rows",
    "n_rows_k1",
    "n_rows_k2plus",
    "n_unit_occurrences",
    "n_incidences",
    "n_institutions",
    "n_isolates",
    "isolate_share",
    "n_edges",
    "total_weight",
    "repeat_edge_share",
    "density",
    "mean_partners",
    "median_partners",
    "max_partners",
    "mean_strength",
    "median_strength",
    "n_components",
    "n_components_multi",
    "n_single_publication_components",
    "single_publication_component_share",
    "lcc_size",
    "lcc_share",
    "lcc_share_connected",
    "second_component_size",
    "transitivity",
    "mean_local_clustering",
)
WINDOW_COUNTS = (
    "n_publications_network_series",
    "n_publications_no_institution",
    "n_unit_occurrences",
)
STRUCTURAL = tuple(m for m in METRIC_LIST if m not in WINDOW_COUNTS)
UNIDENTIFIED_COUNTS = (
    "n_units_unidentified",
    "n_occurrences_unidentified",
    "n_publications_with_unidentified",
)
PARTNER_BINS = (
    ("0", 0, 0),
    ("1", 1, 1),
    ("2", 2, 2),
    ("3-4", 3, 4),
    ("5-9", 5, 9),
    ("10-19", 10, 19),
    ("20+", 20, np.inf),
)
FUNDING_STRATA = ("US federal", "non-US or international", "no grant recorded in PubMed")
PAIRS_TABLE_INDEX = 130
SEEDS = {
    "subsampling": 20261301,
    "institution_null": 20261302,
    "network_bootstrap": 20261303,
    "geofund_bootstrap": 20261304,
    "k2_rows_check": 20261306,
}
S01_WINDOWS = ("2019", "2020-2021", "2022-2023", "2024", "2025")

# Which steps run for which variant, by window family (spec sections 5 and 9; protocol a11).
A3_PLAN = {
    "main": ("period", "year", "rolling", "pooled"),
    "s01": ("s01",),
    "s02": ("period", "pooled"),
    "s03_parent": ("period", "pooled"),
    "s06_ror_only": ("period", "pooled"),
    "s07_strings": ("period",),
    "with_meeting_abstracts": ("period", "year", "rolling", "pooled"),  # windows holding 2016
}
SUBSAMPLE_PLAN = {
    "main": ("period", "year", "rolling"),
    "s01": ("s01",),
    "s02": ("period",),
    "s03_parent": ("period",),
    "s06_ror_only": ("period",),
}
NULL_PLAN = {
    "main": ("period",),
    "s01": ("s01",),
    "s02": ("period",),
    "s03_parent": ("period",),
    "s06_ror_only": ("period",),
    "with_meeting_abstracts": ("period",),  # the period holding 2016
}
RETENTION_PLAN = {
    "main": "period",
    "s01": "s01",
    "s02": "period",
    "s03_parent": "period",
    "s06_ror_only": "period",
    "s07_strings": "period",
}
A13_PLAN = {
    "main": ("period", "year", "pooled"),
    "s01": ("s01",),
    "s02": ("period", "pooled"),
    "s03_parent": ("period", "pooled"),
    "s06_ror_only": ("period", "pooled"),
}
TOP_VARIANTS = ("main", "s02", "s03_parent", "s06_ror_only")


# --------------------------------------------------------------------------------------
# Settings from the protocol
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class NetworkSettings:
    """The values of institution_level this module implements, and each item's status."""

    metric_list: tuple[str, ...]
    top_n: int
    rolling_years: int
    rolling_step: int
    n_repeats: int
    m_fraction: float
    m_significant_figures: int
    minimum_m: int
    subsample_seed: int
    null_seed: int
    burn_in_trades_per_row: int
    thin_trades_per_row: int
    n_samples: int
    null_families: tuple[str, ...]
    null_decided: tuple[str, ...]
    null_proposed: tuple[str, ...]
    k2_seed: int
    k2_metrics: tuple[str, ...]
    tier_labels: tuple[str, ...]
    network_bootstrap_seed: int
    geofund_bootstrap_seed: int
    n_boot: int
    s01_windows: tuple[str, ...]
    block_status: str
    accepted: bool
    statuses: tuple[tuple[str, str], ...]

    def status_of(self, item: str) -> str:
        """The status the protocol gives an item (a dotted path under institution_level)."""
        return dict(self.statuses)[item]


def _text(value: Any) -> str:
    return " ".join(str(value).split())


def _at(block: Mapping[str, Any], path: str) -> Any:
    cur: Any = block
    for part in path.split("."):
        if not isinstance(cur, Mapping) or part not in cur:
            raise GuardError(f"The protocol has no institution_level.{path}.")
        cur = cur[part]
    return cur


def _int(value: Any, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int | np.integer):
        raise GuardError(f"institution_level.{what} must be an integer: {value!r}.")
    return int(value)


def _want(value: Any, expected: Any, what: str) -> None:
    if value != expected:
        raise GuardError(
            f"institution_level.{what} is {value!r}; this module implements {expected!r} only."
        )


def _has(block: Mapping[str, Any], path: str, fragment: str) -> None:
    if _text(fragment) not in _text(_at(block, path)):
        raise GuardError(
            f"institution_level.{path} no longer says {fragment!r}; this module implements that."
        )


def _statuses(block: Mapping[str, Any], prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in block.items():
        if isinstance(value, Mapping):
            path = f"{prefix}{key}"
            if "status" in value:
                out[path] = _text(value["status"])
            out.update(_statuses(value, path + "."))
    return out


def network_settings(cfg: Mapping[str, Any]) -> NetworkSettings:
    """Parse institution_level of the analysis protocol (the whole protocol mapping is passed).
    Any value this module does not implement is refused, as analysis_v2_1.settings_from_protocol
    does for the domain steps. Each item's status is recorded."""
    if "institution_level" not in cfg:
        raise GuardError("The protocol has no institution_level block.")
    b = cfg["institution_level"]
    if not isinstance(b, Mapping):
        raise GuardError("institution_level is not a mapping.")
    status = _text(b.get("status", ""))
    accepted = status == "decided_before_results" and bool(_text(b.get("accepted_by", "")))
    acceptance = _at(b, "acceptance")
    for key in ("l3_gate", "fig2", "hub", "s05_code", "s08_crosswalk", "a4_null_windows"):
        if key not in acceptance:
            raise GuardError(f"institution_level.acceptance has no {key!r}.")

    _want(_text(_at(b, "a3_network.node.status")), "decided", "a3_network.node.status")
    _want(_at(b, "a3_network.unidentified_units.value"), "excluded_and_counted", "unidentified")
    _want(_at(b, "a3_network.lcc_share_denominator.value"), "all_institutions", "lcc_share")
    _want(_at(b, "a3_network.clustering.value"), "binary_transitivity", "clustering")
    metric_list = tuple(_at(b, "a3_network.metrics.list"))
    _want(metric_list, METRIC_LIST, "a3_network.metrics.list")
    _has(b, "a3_network.weighting.text", "each pair of the publication's institutions gets 1/(k-1)")
    _has(
        b,
        "a3_network.top_institutions.recommendation",
        "the 25 institutions with the most distinct partners and the 25 with the highest strength",
    )

    _want(_int(_at(b, "a2_structural.rolling.step_years"), "rolling.step_years"), 1, "rolling")
    _has(b, "a2_structural.rolling.status", "two-year rolling windows")
    sub = _at(b, "a2_structural.subsampling")
    n_repeats = _int(sub.get("n_repeats"), "subsampling.n_repeats")
    _want(n_repeats, 1000, "a2_structural.subsampling.n_repeats")
    m_rule = _at(sub, "m_rule")
    fraction = m_rule.get("fraction")
    if isinstance(fraction, bool) or fraction != 0.9:
        raise GuardError(f"institution_level m_rule.fraction is {fraction!r}; 0.9 is built.")
    sig = _int(m_rule.get("significant_figures"), "m_rule.significant_figures")
    _want(sig, 2, "a2_structural.subsampling.m_rule.significant_figures")
    for n_min, m in dict(m_rule.get("examples", {})).items():
        if common_m([int(n_min)], float(fraction), sig) != int(m):
            raise GuardError(f"The m rule's example {n_min} -> {m} is not what it computes.")
    minimum_m = _int(_at(m_rule, "minimum_m.value"), "m_rule.minimum_m.value")
    _want(minimum_m, 100, "a2_structural.subsampling.m_rule.minimum_m.value")
    _has(b, "a2_structural.subsampling.m_rule.variants.recommendation", "stops the stage")
    sub_seed = _int(_at(sub, "seed.value"), "subsampling.seed.value")
    _want(sub_seed, SEEDS["subsampling"], "a2_structural.subsampling.seed.value")

    _has(b, "a4_null.method.text", "curveball algorithm")
    burn = _int(_at(b, "a4_null.chain.burn_in_trades_per_row"), "chain.burn_in_trades_per_row")
    thin = _int(_at(b, "a4_null.chain.thin_trades_per_row"), "chain.thin_trades_per_row")
    _want((burn, thin), (20, 5), "a4_null.chain (burn-in, thinning)")
    n_samples = _int(_at(b, "a4_null.n_samples.value"), "a4_null.n_samples.value")
    _want(n_samples, 1000, "a4_null.n_samples.value")
    if not _text(_at(b, "a4_null.windows.status")).startswith("decided"):
        raise GuardError("institution_level.a4_null.windows is not decided.")
    _has(b, "a4_null.windows.decided", "the five periods and the s01 windows")
    _has(
        b,
        "acceptance.a4_null_windows",
        "the null is computed for the five count-balanced periods and the s01 windows only",
    )
    decided = tuple(_at(b, "a4_null.metrics_compared.decided"))
    proposed = tuple(_at(b, "a4_null.metrics_compared.proposed"))
    _want(decided, NULL_DECIDED, "a4_null.metrics_compared.decided")
    _want(proposed, NULL_PROPOSED, "a4_null.metrics_compared.proposed")
    _has(b, "a4_null.statistics.recommendation", "the null median is reported too")
    null_seed = _int(_at(b, "a4_null.random_numbers.seed"), "a4_null.random_numbers.seed")
    _want(null_seed, SEEDS["institution_null"], "a4_null.random_numbers.seed")
    _has(b, "a4_null.random_numbers.recommendation", "random.sample on the sorted pool")
    k2_text = _text(_at(b, "a4_null.k2_rows_check.recommendation"))
    found = re.search(r"its own seed (\d+)", k2_text)
    if not found:
        raise GuardError("institution_level.a4_null.k2_rows_check names no seed.")
    k2_seed = int(found.group(1))
    _want(k2_seed, SEEDS["k2_rows_check"], "a4_null.k2_rows_check seed")
    _has(
        b,
        "a4_null.k2_rows_check.recommendation",
        "compared: lcc_share (isolates kept in the denominator), lcc_share_connected, "
        "n_components_multi, transitivity, mean_local_clustering, repeat_edge_share, mean_partners",
    )

    tiers = _at(b, "a7_participation.tiers")
    cuts = {k: (list(v) if isinstance(v, list | tuple) else v) for k, v in tiers["cuts"].items()}
    _want(cuts, TIER_CUTS, "a7_participation.tiers.cuts")
    labels = tuple(tiers["labels"])
    _want(labels, TIER_LABELS, "a7_participation.tiers.labels")

    seeds = _at(b, "a8_uncertainty.seeds")
    net_boot = _int(seeds.get("network_bootstrap"), "a8_uncertainty.seeds.network_bootstrap")
    geo_boot = _int(seeds.get("geofund_bootstrap"), "a8_uncertainty.seeds.geofund_bootstrap")
    _want(net_boot, SEEDS["network_bootstrap"], "a8_uncertainty.seeds.network_bootstrap")
    _want(geo_boot, SEEDS["geofund_bootstrap"], "a8_uncertainty.seeds.geofund_bootstrap")
    _has(b, "a8_uncertainty.fractional_shares.recommendation", "1,000 resamples")

    _has(b, "a13_within_between.pairs.text", "within one institution")
    _has(b, "a13_within_between.unidentified.recommendation", "unknown")
    _has(b, "a13_within_between.weighting.recommendation", "1/(n_units - 1)")
    _has(b, "a13_within_between.eligible.recommendation", "at least two distinct units")
    _has(b, "a13_within_between.submitted_ties.method.classes", "partial")

    s01 = tuple(str(w) for w in _at(b, "a11_deferred.s01_network.windows"))
    _want(s01, S01_WINDOWS, "a11_deferred.s01_network.windows")
    _has(b, "a11_deferred.s03_parent_rollup.node_source.recommendation", "top_parent_id exactly")

    return NetworkSettings(
        metric_list=metric_list,
        top_n=25,
        rolling_years=2,
        rolling_step=1,
        n_repeats=n_repeats,
        m_fraction=float(fraction),
        m_significant_figures=sig,
        minimum_m=minimum_m,
        subsample_seed=sub_seed,
        null_seed=null_seed,
        burn_in_trades_per_row=burn,
        thin_trades_per_row=thin,
        n_samples=n_samples,
        null_families=("period", "s01"),
        null_decided=decided,
        null_proposed=proposed,
        k2_seed=k2_seed,
        k2_metrics=K2_METRICS,
        tier_labels=labels,
        network_bootstrap_seed=net_boot,
        geofund_bootstrap_seed=geo_boot,
        n_boot=1000,
        s01_windows=s01,
        block_status=status,
        accepted=accepted,
        statuses=tuple(sorted(_statuses(b).items())),
    )


# --------------------------------------------------------------------------------------
# Nodes and publications
# --------------------------------------------------------------------------------------


def _text_ids(values: pd.Series, what: str) -> None:
    bad = sorted({repr(v) for v in values[values.notna()] if not isinstance(v, str)})
    if bad:
        raise GuardError(f"{what} must be text; the table has {bad[:5]}.")


def node_map(institutions: pd.DataFrame, variant: str = "main") -> pd.DataFrame:
    """unit_id -> node_id (text, or NA for no node) and id_kind, one row per unit.

    main (and s01, s02, with_meeting_abstracts): the institution_id. s03_parent: top_parent_id as
    L3 wrote it for ROR rows (never re-derived from the flags); a local ID stays itself.
    s06_ror_only: NA for local rows. Refused: a duplicated unit, an id_kind outside ror, local and
    none, an ID on a none row, a ror or local row without one, a non-text ID, a ROR ID written as
    a URL or a local ID without the LOC- prefix, and a local row whose top parent is not itself."""
    need = ["unit_id", "institution_id", "id_kind"]
    if variant == "s03_parent":
        need.append("top_parent_id")
    missing = [c for c in need if c not in institutions.columns]
    if missing:
        raise GuardError(f"The institution table lacks {missing}.")
    if variant == "s07_strings":
        raise GuardError("s07_strings has string nodes; use string_nodes(occ).")
    if variant not in VARIANTS:
        raise GuardError(f"Unknown variant {variant!r}; use one of {VARIANTS}.")
    t = institutions[need].copy()
    if t["unit_id"].isna().any():
        raise GuardError("The institution table has a row with no unit_id.")
    t["unit_id"] = t["unit_id"].astype(str)
    if t["unit_id"].duplicated().any():
        dup = t.loc[t["unit_id"].duplicated(), "unit_id"].head(5).tolist()
        raise GuardError(f"The institution table lists a unit more than once, e.g. {dup}.")
    _text_ids(t["institution_id"], "Institution IDs")
    kind = t["id_kind"].astype("string")
    bad_kind = sorted(set(kind.dropna()) - set(ID_KINDS)) + (["<NA>"] if kind.isna().any() else [])
    if bad_kind:
        raise GuardError(f"id_kind takes {ID_KINDS} only; the table has {bad_kind}.")
    inst = t["institution_id"].astype("string").str.strip()
    inst = inst.where(inst.ne(""), pd.NA)
    has_id = inst.notna()
    if (has_id & kind.eq("none")).any():
        raise GuardError("A unit with id_kind none carries an institution ID.")
    if (~has_id & kind.isin(["ror", "local"])).any():
        raise GuardError("A unit with id_kind ror or local has no institution ID.")
    ror = kind.eq("ror")
    local = kind.eq("local")
    if (ror & (inst.str.contains(ROR_URL, regex=False) | inst.str.startswith(LOCAL_PREFIX))).any():
        raise GuardError("A ROR ID is written as a URL or as a local ID; ROR IDs are bare.")
    if (local & ~inst.str.startswith(LOCAL_PREFIX).fillna(False)).any():
        raise GuardError(f"A local ID does not start with {LOCAL_PREFIX}.")
    node = inst.copy()
    if variant == "s03_parent":
        _text_ids(t["top_parent_id"], "Top parent IDs")
        parent = t["top_parent_id"].astype("string").str.strip()
        parent = parent.where(parent.ne(""), pd.NA)
        if (has_id & parent.isna()).any():
            raise GuardError("A ror or local unit has no top_parent_id (L3 writes one for each).")
        if (local & parent.ne(inst)).any():
            raise GuardError("A local unit's top_parent_id is not its own ID.")
        node = node.where(~ror, parent)
    elif variant == "s06_ror_only":
        node = node.where(~local, pd.NA)
    return pd.DataFrame(
        {
            "unit_id": t["unit_id"].to_numpy(),
            "node_id": node.to_numpy(),
            "id_kind": kind.to_numpy(),
        }
    ).astype({"node_id": "string", "id_kind": "string"})


def string_nodes(occ: pd.DataFrame) -> pd.DataFrame:
    """s07_strings: each raw string (its string_id) is its own node."""
    if "string_id" not in occ.columns:
        raise GuardError("s07_strings needs the occurrences' string_id.")
    ids = pd.Series(occ["string_id"].dropna().astype(str).unique())
    return pd.DataFrame({"string_id": ids, "node_id": ids, "id_kind": "string"}).astype(
        {"node_id": "string", "id_kind": "string"}
    )


def cohort_frame(cohort: pd.DataFrame) -> pd.DataFrame:
    """The cohort columns this module reads, typed: pmid int64, year int64, the series flags."""
    need = ["pmid", "year", "in_network_series"]
    missing = [c for c in need if c not in cohort.columns]
    if missing:
        raise GuardError(f"The cohort table lacks {missing}.")
    c = pd.DataFrame(
        {
            "pmid": pd.to_numeric(cohort["pmid"]).astype("int64"),
            "year": pd.to_numeric(cohort["year"]).astype("int64"),
        }
    )
    for col in ("in_network_series", "is_meeting_abstract"):
        if col in cohort.columns:
            if cohort[col].isna().any():
                raise GuardError(f"The cohort table has missing values in {col!r}.")
            c[col] = cohort[col].astype(bool).to_numpy()
    if "is_meeting_abstract" not in c.columns:
        c["is_meeting_abstract"] = False
    if c["pmid"].duplicated().any():
        raise GuardError("The cohort table lists a PMID more than once.")
    return c.reset_index(drop=True)


def _occurrences(occ: pd.DataFrame, cohort: pd.DataFrame, keep: Sequence[str] = ()) -> pd.DataFrame:
    """Occurrences with pmid as int64 (unit_occurrences stores it as text), unit_id as text,
    every PMID in the cohort."""
    for col in ("pmid", "unit_id", *keep):
        if col not in occ.columns:
            raise GuardError(f"The occurrences lack {col!r}.")
    o = occ[["pmid", "unit_id", *keep]].copy()
    pmid = pd.to_numeric(o["pmid"], errors="coerce")
    if pmid.isna().any() or (pmid != pmid.round()).any():
        raise GuardError("An occurrence has a pmid that is not an integer.")
    o["pmid"] = pmid.astype("int64")
    if o["unit_id"].isna().any():
        raise GuardError("An occurrence has no unit_id.")
    o["unit_id"] = o["unit_id"].astype(str)
    outside = ~o["pmid"].isin(cohort["pmid"])
    if outside.any():
        raise GuardError(
            f"{int(o.loc[outside, 'pmid'].nunique())} occurrence PMIDs are not in the cohort."
        )
    return o


def publication_nodes(
    occ: pd.DataFrame,
    nodes: pd.DataFrame,
    cohort: pd.DataFrame,
    by: str = "unit_id",
    include_pmids: Iterable[int] = (),
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(pmid, year, node_id) rows of network-series publications, de-duplicated; and one row per
    network-series publication: pmid, year, n_units, n_units_unidentified, k (distinct nodes),
    unidentified_units (a tuple of unit IDs).

    Occurrences are de-duplicated on (pmid, unit_id) first (on (pmid, string_id) for string
    nodes), then (pmid, node_id). by: the occurrence column the node map is keyed on (unit_id, or
    string_id for s07). include_pmids: publications added to the network series (the meeting
    abstracts, for with_meeting_abstracts); each must be in the cohort."""
    c = cohort_frame(cohort)
    keep = [by] if by != "unit_id" else []
    o = _occurrences(occ, c, keep)
    if o[by].isna().any():
        raise GuardError(f"An occurrence has no {by}.")
    extra = {int(p) for p in include_pmids}
    missing = sorted(extra - set(c["pmid"]))
    if missing:
        raise GuardError(f"Added PMIDs are not in the cohort: {missing[:5]}.")
    series = c.loc[c["in_network_series"] | c["pmid"].isin(extra), ["pmid", "year"]]
    o = o.loc[o["pmid"].isin(series["pmid"])]
    units = o.drop_duplicates(["pmid", "unit_id"])
    o = o.drop_duplicates(["pmid", by])
    if by not in nodes.columns or "node_id" not in nodes.columns:
        raise GuardError(f"The node map needs the columns {by} and node_id.")
    m = nodes[[by, "node_id"]].copy()
    m[by] = m[by].astype(str)
    if m[by].duplicated().any():
        raise GuardError(f"The node map lists a {by} more than once.")
    unmapped = ~o[by].astype(str).isin(m[by])
    if unmapped.any():
        raise GuardError(
            f"{int(o.loc[unmapped, by].nunique())} {by}s on network-series publications have no "
            "row in the node map (every unit has one row in the institution table)."
        )
    o = o.assign(**{by: o[by].astype(str)}).merge(m, on=by, how="left", validate="many_to_one")
    years = series.set_index("pmid")["year"]
    o["year"] = o["pmid"].map(years).astype("int64")
    ident = o["node_id"].notna()
    unident = o.loc[~ident].drop_duplicates(["pmid", "unit_id"])
    pn = (
        o.loc[ident, ["pmid", "year", "node_id"]]
        .drop_duplicates(["pmid", "node_id"])
        .sort_values(["pmid", "node_id"])
        .reset_index(drop=True)
    )
    per = series.sort_values("pmid").reset_index(drop=True)
    n_units = units.groupby("pmid")["unit_id"].size()
    per["n_units"] = per["pmid"].map(n_units).fillna(0).astype("int64")
    per["n_units_unidentified"] = (
        per["pmid"].map(unident.groupby("pmid").size()).fillna(0).astype("int64")
    )
    per["k"] = per["pmid"].map(pn.groupby("pmid").size()).fillna(0).astype("int64")
    lists = unident.sort_values("unit_id").groupby("pmid")["unit_id"].agg(tuple)
    per["unidentified_units"] = [lists.get(p, ()) for p in per["pmid"]]
    return pn, per


def institution_domain_nodes(
    occ: pd.DataFrame, nodes: pd.DataFrame, codes: pd.Series
) -> pd.DataFrame:
    """The zoom-in network's node map (a13 unit_level_network): unit_id -> "institution|code" for
    units with an identified institution (every code, V23 and UNRESOLVED included), NA otherwise.
    A unit has one institution and one code, so the node is a property of the unit."""
    if codes.index.duplicated().any():
        raise GuardError("The codes list a unit more than once.")
    used = set(occ["unit_id"].astype(str))
    unlabeled = sorted(used - set(codes.index.astype(str)))
    if unlabeled:
        raise GuardError(f"{len(unlabeled)} units have no code, e.g. {unlabeled[:5]}.")
    code = nodes["unit_id"].map(
        pd.Series(codes.astype(str).to_numpy(), index=codes.index.astype(str))
    )
    node = nodes["node_id"].astype("string") + "|" + code.astype("string")
    return pd.DataFrame(
        {"unit_id": nodes["unit_id"].to_numpy(), "node_id": node.to_numpy(), "id_kind": "inst_code"}
    ).astype({"node_id": "string", "id_kind": "string"})


# --------------------------------------------------------------------------------------
# Windows
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Window:
    """One window's network: rows are publications with k >= 1 (sorted PMIDs), columns the
    window's institutions (sorted IDs), and the CSR incidence (rows -> sorted column indices)."""

    family: str
    label: str
    start_year: int
    end_year: int
    pmids: np.ndarray
    node_ids: np.ndarray
    indptr: np.ndarray
    indices: np.ndarray
    n_publications_network_series: int
    n_publications_no_institution: int
    variant: str = "main"
    n_unit_occurrences: int = 0
    n_units_unidentified: int = 0
    n_occurrences_unidentified: int = 0
    n_publications_with_unidentified: int = 0

    @property
    def n_rows(self) -> int:
        return len(self.pmids)

    @property
    def n_cols(self) -> int:
        return len(self.node_ids)

    @property
    def k(self) -> np.ndarray:
        return np.diff(self.indptr)

    def row(self, i: int) -> np.ndarray:
        return self.indices[self.indptr[i] : self.indptr[i + 1]]


def build_window(
    pn: pd.DataFrame,
    per_pub: pd.DataFrame,
    family: str,
    label: str,
    start: int,
    end: int,
    pmids: Iterable[int] | None = None,
    variant: str = "main",
) -> Window:
    """The window [start, end] of a variant's publication nodes; pmids restricts it (a funding
    stratum, or s02 without the large records)."""
    if family not in FAMILIES:
        raise GuardError(f"Unknown window family {family!r}.")
    pp = per_pub.loc[per_pub["year"].between(start, end)]
    if pmids is not None:
        keep = pd.Index(pd.to_numeric(pd.Series(list(pmids)), errors="raise").astype("int64"))
        pp = pp.loc[pp["pmid"].isin(keep)]
    rows = np.sort(pp.loc[pp["k"] >= 1, "pmid"].to_numpy(dtype=np.int64))
    p = pn.loc[pn["pmid"].isin(rows), ["pmid", "node_id"]]
    node_ids = np.array(sorted(p["node_id"].astype(str).unique()), dtype=object)
    r = np.searchsorted(rows, p["pmid"].to_numpy(dtype=np.int64))
    col = np.searchsorted(node_ids, p["node_id"].astype(str).to_numpy(dtype=object))
    order = np.lexsort((col, r))
    r, col = r[order], col[order]
    if len(r) and ((np.diff(r) == 0) & (np.diff(col) == 0)).any():
        raise GuardError("A publication holds one institution twice after de-duplication.")
    indptr = np.zeros(len(rows) + 1, dtype=np.int64)
    np.cumsum(np.bincount(r, minlength=len(rows)), out=indptr[1:])
    unident = set(chain.from_iterable(pp["unidentified_units"])) if len(pp) else set()
    return Window(
        family=family,
        label=label,
        start_year=int(start),
        end_year=int(end),
        pmids=rows,
        node_ids=node_ids,
        indptr=indptr,
        indices=col.astype(np.int64),
        n_publications_network_series=int(len(pp)),
        n_publications_no_institution=int((pp["k"] == 0).sum()),
        variant=variant,
        n_unit_occurrences=int(pp["n_units"].sum()),
        n_units_unidentified=len(unident),
        n_occurrences_unidentified=int(pp["n_units_unidentified"].sum()),
        n_publications_with_unidentified=int((pp["n_units_unidentified"] > 0).sum()),
    )


def _label(start: int, end: int) -> str:
    return f"{start}" if start == end else f"{start}-{end}"


def window_list(
    periods: pd.DataFrame,
    primary: tuple[int, int] = (2016, 2025),
    s01: tuple[int, int] | None = None,
    rolling_years: int = 2,
    step: int = 1,
) -> list[tuple[str, str, int, int]]:
    """(family, label, first year, last year) of every window: the periods (their labels in the
    periods table), each year, the rolling windows, the pooled window, and, when s01 gives the
    check window, the periods cut to it (labels "2019", "2020-2021", ...)."""
    for col in ("period", "start_year", "end_year"):
        if col not in periods.columns:
            raise GuardError(f"The periods table lacks {col!r}.")
    lo, hi = int(primary[0]), int(primary[1])
    out: list[tuple[str, str, int, int]] = []
    spans = [(str(p.period), int(p.start_year), int(p.end_year)) for p in periods.itertuples()]
    spans.sort(key=lambda x: x[1])
    years = [y for _, s, e in spans for y in range(s, e + 1)]
    if years != list(range(lo, hi + 1)):
        raise GuardError("The periods do not tile the primary window year by year.")
    out += [("period", label, s, e) for label, s, e in spans]
    out += [("year", str(y), y, y) for y in range(lo, hi + 1)]
    out += [
        ("rolling", _label(y, y + rolling_years - 1), y, y + rolling_years - 1)
        for y in range(lo, hi - rolling_years + 2, step)
    ]
    out.append(("pooled", _label(lo, hi), lo, hi))
    if s01 is not None:
        c_lo, c_hi = int(s01[0]), int(s01[1])
        for _, s, e in spans:
            a, b = max(s, c_lo), min(e, c_hi)
            if a <= b:
                out.append(("s01", _label(a, b), a, b))
    return out


def common_m(n_rows: Sequence[int], fraction: float = 0.9, sig: int = 2) -> int:
    """m = fraction x the smallest number of rows, rounded down to sig significant figures (and to
    a whole number). Fewer than two rows is refused."""
    n_min = min(int(n) for n in n_rows) if len(n_rows) else 0
    if n_min < 2:
        raise GuardError(f"A window with {n_min} rows cannot be subsampled (two are needed).")
    x = Decimal(str(fraction)) * Decimal(n_min)
    digits = x.adjusted() + 1
    q = Decimal(10) ** (digits - sig)
    m = (x / q).to_integral_value(rounding=ROUND_FLOOR) * q
    return int(m.to_integral_value(rounding=ROUND_FLOOR))


# --------------------------------------------------------------------------------------
# The metric pass (scipy only)
# --------------------------------------------------------------------------------------


class _Pass(NamedTuple):
    values: dict[str, float]
    present: np.ndarray
    n_publications: np.ndarray
    strength: np.ndarray
    partners: np.ndarray
    labels: np.ndarray


def _incidence(indptr: np.ndarray, indices: np.ndarray, n_cols: int) -> sparse.csr_matrix:
    indptr = np.asarray(indptr, dtype=np.int64)
    indices = np.asarray(indices, dtype=np.int64)
    b = sparse.csr_matrix(
        (np.ones(len(indices), dtype=np.int64), indices, indptr), shape=(len(indptr) - 1, n_cols)
    )
    b.sum_duplicates()
    if b.nnz != len(indices):
        raise GuardError("A row holds one institution twice.")
    return b


def _offdiag(m: sparse.csr_matrix) -> sparse.csr_matrix:
    """The matrix without its diagonal and without stored zeros."""
    m.sum_duplicates()
    rows = np.repeat(np.arange(m.shape[0]), np.diff(m.indptr))
    keep = (m.indices != rows) & (m.data != 0)
    indptr = np.zeros(m.shape[0] + 1, dtype=np.int64)
    np.cumsum(np.bincount(rows[keep], minlength=m.shape[0]), out=indptr[1:])
    return sparse.csr_matrix((m.data[keep], m.indices[keep], indptr), shape=m.shape)


def _metric_pass(indptr: np.ndarray, indices: np.ndarray, n_cols: int) -> _Pass:
    b = _incidence(indptr, indices, n_cols)
    k = np.diff(b.indptr)
    n_rows = b.shape[0]
    n_pubs = np.bincount(b.indices, minlength=n_cols)
    present = n_pubs > 0
    n_inst = int(present.sum())
    multi = k >= 2
    b2 = b[multi]
    strength = np.bincount(b2.indices, minlength=n_cols)
    c = _offdiag((b2.T @ b2).tocsr())
    partners = np.diff(c.indptr)
    n_edges = c.nnz // 2
    n_repeat = int((c.data >= 2).sum()) // 2
    a = c.copy()
    a.data = np.ones_like(a.data)
    n_all, labels = connected_components(a, directed=False)
    sizes = np.bincount(labels[present], minlength=n_all)
    comp = np.sort(sizes[sizes > 0])[::-1]
    n_comp = len(comp)
    lcc = int(comp[0]) if n_comp else 0
    second = int(comp[1]) if n_comp > 1 else 0
    rows_multi = np.flatnonzero(multi)
    feeds = np.bincount(labels[b.indices[b.indptr[rows_multi]]], minlength=n_all)
    n_single = int((feeds == 1).sum())
    n_multi = int((comp >= 2).sum())
    t2 = np.asarray((a @ a).multiply(a).sum(axis=1)).ravel()  # twice the triangles at each node
    d = partners.astype(np.float64)
    triples = d * (d - 1) / 2
    n_triples = float(triples.sum())
    two = partners >= 2
    n_iso = int((present & (partners == 0)).sum())
    n_connected = n_inst - n_iso
    p_pres = partners[present]
    s_pres = strength[present]

    def ratio(num: float, den: float) -> float:
        return float(num) / float(den) if den else float("nan")

    values = {
        "n_rows": n_rows,
        "n_rows_k1": int((k == 1).sum()),
        "n_rows_k2plus": int(multi.sum()),
        "n_incidences": int(b.nnz),
        "n_institutions": n_inst,
        "n_isolates": n_iso,
        "isolate_share": ratio(n_iso, n_inst),
        "n_edges": int(n_edges),
        "total_weight": float(k[multi].sum()) / 2.0,
        "repeat_edge_share": ratio(n_repeat, n_edges),
        "density": ratio(n_edges, n_inst * (n_inst - 1) / 2) if n_inst > 1 else float("nan"),
        "mean_partners": float(p_pres.mean()) if n_inst else float("nan"),
        "median_partners": float(np.median(p_pres)) if n_inst else float("nan"),
        "max_partners": int(p_pres.max()) if n_inst else 0,
        "mean_strength": float(s_pres.mean()) if n_inst else float("nan"),
        "median_strength": float(np.median(s_pres)) if n_inst else float("nan"),
        "n_components": n_comp,
        "n_components_multi": n_multi,
        "n_single_publication_components": n_single,
        "single_publication_component_share": ratio(n_single, n_multi),
        "lcc_size": lcc,
        "lcc_share": ratio(lcc, n_inst),
        "lcc_share_connected": ratio(lcc, n_connected) if lcc >= 2 else float("nan"),
        "second_component_size": second,
        "transitivity": ratio(t2.sum() / 2.0, n_triples),
        "mean_local_clustering": float((t2[two] / (d[two] * (d[two] - 1))).mean())
        if two.any()
        else float("nan"),
    }
    return _Pass(values, present, n_pubs, strength, partners, labels)


def metrics(indptr: np.ndarray, indices: np.ndarray, n_cols: int) -> dict[str, float]:
    """The structural A3 metrics of a binary incidence (rows by institutions) in CSR form.
    Institutions with no incidence (absent from a subsample) are not counted."""
    return _metric_pass(indptr, indices, n_cols).values


def network_row(w: Window) -> dict[str, Any]:
    """A window's counts and metrics, in the protocol's order (network_by_window.csv)."""
    v = metrics(w.indptr, w.indices, w.n_cols)
    counts = {
        "n_publications_network_series": w.n_publications_network_series,
        "n_publications_no_institution": w.n_publications_no_institution,
        "n_unit_occurrences": w.n_unit_occurrences,
    }
    row: dict[str, Any] = {
        "family": w.family,
        "window": w.label,
        "start_year": w.start_year,
        "end_year": w.end_year,
        "variant": w.variant,
    }
    for name in METRIC_LIST:
        row[name] = counts[name] if name in counts else v[name]
    for name in UNIDENTIFIED_COUNTS:
        row[name] = getattr(w, name)
    return row


def _weighted(w: Window) -> tuple[sparse.csr_matrix, sparse.csr_matrix]:
    """The fractional projection (weights 1/(k-1)) and the publication counts per pair, diagonal
    removed."""
    b = _incidence(w.indptr, w.indices, w.n_cols)
    k = np.diff(b.indptr)
    multi = k >= 2
    b2 = b[multi].astype(np.float64)
    scale = sparse.diags(1.0 / (k[multi] - 1.0)) if multi.any() else sparse.diags(np.zeros(0))
    weights = _offdiag(((scale @ b2).T @ b2).tocsr())
    counts = _offdiag((b2.T @ b2).tocsr())
    return weights, counts


def edge_table(w: Window) -> pd.DataFrame:
    """node_a, node_b (node_a < node_b), weight (sum of 1/(k-1)), n_publications."""
    weights, counts = _weighted(w)
    wu = sparse.triu(weights, k=1).tocsr()
    cu = sparse.triu(counts, k=1).tocsr()
    for m in (wu, cu):
        m.sum_duplicates()
        m.sort_indices()
    if not (np.array_equal(wu.indptr, cu.indptr) and np.array_equal(wu.indices, cu.indices)):
        raise GuardError("The weighted and counted projections have different ties.")
    rows = np.repeat(np.arange(wu.shape[0]), np.diff(wu.indptr))
    out = pd.DataFrame(
        {
            "node_a": w.node_ids[rows],
            "node_b": w.node_ids[wu.indices],
            "weight": wu.data,
            "n_publications": np.rint(cu.data).astype(np.int64),
        }
    )
    return out.sort_values(["node_a", "node_b"]).reset_index(drop=True)


def tier_of(partners: np.ndarray) -> np.ndarray:
    """The fixed tier of each partner count: 0, 1-2, 3-9, 10 or more."""
    p = np.asarray(partners)
    if (p < 0).any():
        raise GuardError("A partner count is negative.")
    idx = np.digitize(p, [1, 3, 10])
    return np.array(TIER_LABELS, dtype=object)[idx]


def institution_table(w: Window) -> pd.DataFrame:
    """node_id, n_publications, n_publications_multi, partners, strength, tier, component (0 is the
    largest; ties go to the component holding the first ID), in_lcc."""
    p = _metric_pass(w.indptr, w.indices, w.n_cols)
    weights, _ = _weighted(w)
    strength = np.asarray(weights.sum(axis=1)).ravel()
    present = np.flatnonzero(p.present)
    labels = p.labels[present]
    sizes = np.bincount(labels)
    first = np.full(len(sizes), np.iinfo(np.int64).max)
    np.minimum.at(first, labels, present)
    order = np.lexsort((first, -sizes))
    used = sizes[order] > 0
    rank = np.full(len(sizes), -1)
    rank[order[used]] = np.arange(int(used.sum()))
    comp = rank[labels]
    return pd.DataFrame(
        {
            "node_id": w.node_ids[present],
            "n_publications": p.n_publications[present],
            "n_publications_multi": p.strength[present],
            "partners": p.partners[present],
            "strength": strength[present],
            "tier": tier_of(p.partners[present]),
            "component": comp,
            "in_lcc": comp == 0,
        }
    )


def partners_distribution(w: Window) -> pd.DataFrame:
    """Institutions by partner bin (0, 1, 2, 3-4, 5-9, 10-19, 20+) with shares."""
    p = _metric_pass(w.indptr, w.indices, w.n_cols)
    x = p.partners[p.present]
    rows = []
    for name, lo, hi in PARTNER_BINS:
        n = int(((x >= lo) & (x <= hi)).sum())
        rows.append(
            {
                "family": w.family,
                "window": w.label,
                "variant": w.variant,
                "partners_bin": name,
                "n_institutions": n,
                "share": n / len(x) if len(x) else float("nan"),
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------------------
# A2: size-matched subsamples
# --------------------------------------------------------------------------------------


def _key(seed: int, w: Window, extra: Sequence[int] = ()) -> list[int]:
    return [*rng_key(seed, w), *(int(x) for x in extra)]


def _draw_rows(
    w: Window, m: int, n_repeats: int, seed: int, extra: Sequence[int] = ()
) -> Iterator[np.ndarray]:
    """The rows of each subsample, in draw order: m rows without replacement, sorted."""
    if m > w.n_rows:
        raise GuardError(
            f"Window {w.label} ({w.variant}) has {w.n_rows} rows, fewer than m = {m}; m is not "
            "changed for a variant (a2 m_rule.variants)."
        )
    if m < 1:
        raise GuardError(f"m must be at least 1: {m}.")
    rng = np.random.default_rng(_key(seed, w, extra))
    for _ in range(n_repeats):
        yield np.sort(rng.choice(w.n_rows, size=m, replace=False))


def _sub_csr(w: Window, rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    starts = w.indptr[rows]
    lens = w.indptr[rows + 1] - starts
    indptr = np.zeros(len(rows) + 1, dtype=np.int64)
    np.cumsum(lens, out=indptr[1:])
    pos = np.repeat(starts - indptr[:-1], lens) + np.arange(indptr[-1])
    return indptr, w.indices[pos]


def _tier_counts(partners: np.ndarray) -> dict[str, float]:
    t = np.digitize(partners, [1, 3, 10])
    n = len(partners)
    out: dict[str, float] = {}
    for i, key in enumerate(TIER_KEYS):
        c = int((t == i).sum())
        out[f"n_tier_{key}"] = c
        out[f"share_tier_{key}"] = c / n if n else float("nan")
    return out


def subsample_draws(
    w: Window, m: int, n_repeats: int, seed: int, extra: Sequence[int] = ()
) -> pd.DataFrame:
    """One row per draw: the structural metrics and the tier counts and shares of the m-row
    subsample (institutions absent from it are not counted)."""
    rows = []
    for r, sel in enumerate(_draw_rows(w, m, n_repeats, seed, extra)):
        ip, ix = _sub_csr(w, sel)
        p = _metric_pass(ip, ix, w.n_cols)
        rows.append({"draw": r, **p.values, **_tier_counts(p.partners[p.present])})
    return pd.DataFrame(rows)


def _metric_columns(draws: pd.DataFrame) -> list[str]:
    return [c for c in draws.columns if c != "draw"]


def summarize_draws(draws: pd.DataFrame) -> pd.DataFrame:
    """metric, mean, median, p2_5, p97_5 (linear interpolation) and n_repeats, over the draws
    where the metric is defined."""
    rows = []
    for col in _metric_columns(draws):
        x = draws[col].to_numpy(dtype=float)
        x = x[np.isfinite(x)]
        lo, hi = np.percentile(x, [2.5, 97.5]) if len(x) else (np.nan, np.nan)
        rows.append(
            {
                "metric": col,
                "mean": float(x.mean()) if len(x) else float("nan"),
                "median": float(np.median(x)) if len(x) else float("nan"),
                "p2_5": float(lo),
                "p97_5": float(hi),
                "n_repeats": int(len(draws)),
                "n_defined": int(len(x)),
            }
        )
    return pd.DataFrame(rows)


def draw_differences(a: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame:
    """Draw-by-draw b - a for each metric: the mean difference and its 2.5th and 97.5th
    percentiles (draws are independent across windows)."""
    if len(a) != len(b) or not (a["draw"].to_numpy() == b["draw"].to_numpy()).all():
        raise GuardError("Draw differences need the same draws in both windows.")
    rows = []
    for col in _metric_columns(a):
        d = b[col].to_numpy(dtype=float) - a[col].to_numpy(dtype=float)
        d = d[np.isfinite(d)]
        lo, hi = np.percentile(d, [2.5, 97.5]) if len(d) else (np.nan, np.nan)
        rows.append(
            {
                "metric": col,
                "mean_difference": float(d.mean()) if len(d) else float("nan"),
                "p2_5": float(lo),
                "p97_5": float(hi),
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------------------
# A4: the curveball null on the binary publication x institution matrix
# --------------------------------------------------------------------------------------


class SetCurveball:
    """The curveball chain on rows given as sets of column indices. trades counts every trade made
    (pairs drawn); swaps counts those whose two rows each had an institution the other lacked."""

    def __init__(self, rows: Sequence[Sequence[int]], rng: np.random.Generator):
        self.rows: list[set[int]] = []
        for r in rows:
            s = {int(x) for x in r}
            if len(s) != len(r):
                raise GuardError("A curveball row holds one institution twice.")
            if any(x < 0 for x in s):
                raise GuardError("A curveball row holds a negative column index.")
            self.rows.append(s)
        self.n = len(self.rows)
        self.random = random.Random(int(rng.integers(0, 2**63)))
        self.trades = 0
        self.swaps = 0

    def run(self, n_trades: int) -> None:
        """Make n_trades trades (none when the chain has fewer than two rows)."""
        if isinstance(n_trades, bool) or not isinstance(n_trades, int | np.integer):
            raise GuardError(f"The number of trades must be an integer: {n_trades!r}.")
        if n_trades < 0:
            raise GuardError(f"The number of trades must be >= 0: {n_trades}.")
        if n_trades == 0 or self.n < 2:
            return
        rows = self.rows
        n = self.n
        n1 = n - 1
        randrange = self.random.randrange
        sample = self.random.sample
        swaps = 0
        for _ in range(int(n_trades)):
            i = randrange(n)
            j = randrange(n1)
            if j >= i:
                j += 1
            a = rows[i]
            b = rows[j]
            shared = a & b
            ns = len(shared)
            na = len(a)
            if ns == na or ns == len(b):
                continue
            pool = a ^ b
            new_a = set(sample(sorted(pool), na - ns))
            rows[i] = shared | new_a
            rows[j] = shared | (pool - new_a)
            swaps += 1
        self.trades += int(n_trades)
        self.swaps += swaps

    def csr(self) -> tuple[np.ndarray, np.ndarray]:
        """The current matrix as CSR (indptr, indices), each row's indices sorted."""
        lens = np.fromiter(map(len, self.rows), dtype=np.int64, count=self.n)
        indptr = np.zeros(self.n + 1, dtype=np.int64)
        np.cumsum(lens, out=indptr[1:])
        indices = np.fromiter(
            chain.from_iterable(map(sorted, self.rows)), dtype=np.int64, count=int(indptr[-1])
        )
        return indptr, indices


def null_samples(
    w: Window,
    n: int,
    burn_in: int,
    thin: int,
    seed: int,
    names: Sequence[str] = NULL_METRICS,
    k2_only: bool = False,
) -> tuple[np.ndarray, dict[str, Any]]:
    """n samples (rows) of the named metrics under the curveball null of the window, and the
    chain's record. burn_in and thin are trades per row: burn_in x n_rows trades before the first
    sample, thin x n_rows between samples. k2_only: the chain holds only the k >= 2 rows, and the
    k = 1 rows stay as observed in every sample (a4_null.k2_rows_check)."""
    names = tuple(names)
    unknown = sorted(set(names) - set(STRUCTURAL))
    if unknown:
        raise GuardError(f"No structural metric is named {unknown}.")
    key = _key(seed, w)
    rng = np.random.default_rng(key)
    k = w.k
    rows = [w.row(i).tolist() for i in range(w.n_rows)]
    if k2_only:
        fixed = [r for r, kk in zip(rows, k, strict=True) if kk < 2]
        moving = [r for r, kk in zip(rows, k, strict=True) if kk >= 2]
    else:
        fixed, moving = [], rows
    f_ptr = np.zeros(len(fixed) + 1, dtype=np.int64)
    np.cumsum([len(r) for r in fixed], out=f_ptr[1:])
    f_ix = np.fromiter(chain.from_iterable(fixed), dtype=np.int64, count=int(f_ptr[-1]))
    t0 = time.perf_counter()
    cb = SetCurveball(moving, rng)
    burn_trades = int(burn_in) * cb.n if cb.n >= 2 else 0
    thin_trades = int(thin) * cb.n if cb.n >= 2 else 0
    cb.run(burn_trades)
    out = np.full((int(n), len(names)), np.nan)
    for s in range(int(n)):
        if s:
            cb.run(thin_trades)
        ip, ix = cb.csr()
        if len(fixed):
            ip = np.concatenate([f_ptr, f_ptr[-1] + ip[1:]])
            ix = np.concatenate([f_ix, ix])
        v = metrics(ip, ix, w.n_cols)
        out[s] = [v[x] for x in names]
    record = {
        "n_rows": w.n_rows,
        "n_chain_rows": cb.n,
        "n_institutions": int((np.bincount(w.indices, minlength=w.n_cols) > 0).sum()),
        "burn_in_trades": burn_trades,
        "thin_trades": thin_trades,
        "n_trades": cb.trades,
        "n_trades_with_a_swap": cb.swaps,
        "seconds": time.perf_counter() - t0,
        "seed_key": json.dumps(key),
        "null_rows": "k2plus" if k2_only else "all",
    }
    return out, record


def _halves(x: np.ndarray) -> tuple[float, float]:
    half = len(x) // 2
    a, b = x[:half], x[half:]
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    return (
        float(a.mean()) if len(a) else float("nan"),
        float(b.mean()) if len(b) else float("nan"),
    )


def null_rows(
    w: Window,
    observed: Mapping[str, float],
    samples: np.ndarray,
    names: Sequence[str],
    null: str = "all",
) -> pd.DataFrame:
    """Per metric: observed, null mean, sd (ddof 1), median, z (empty and constant when the sd is
    0), the two-sided empirical p of mixing_v2_1.two_sided_p, the 2.5-97.5 band, observed over
    the null mean, and the half means of the mixing check. Samples where a metric is undefined
    are left out of that metric's statistics."""
    samples = np.asarray(samples, dtype=float)
    rows = []
    for j, name in enumerate(names):
        x = samples[:, j]
        ok = x[np.isfinite(x)]
        obs = float(observed[name])
        n_ok = len(ok)
        mean = float(ok.mean()) if n_ok else float("nan")
        sd = float(ok.std(ddof=1)) if n_ok > 1 else float("nan")
        constant = bool(n_ok > 0 and (ok == ok[0]).all())
        z = (obs - mean) / sd if (n_ok > 1 and not constant and np.isfinite(obs)) else float("nan")
        lo, hi = np.percentile(ok, [2.5, 97.5]) if n_ok else (np.nan, np.nan)
        first, second = _halves(x)
        p = float(two_sided_p(np.array([obs]), ok[:, None])[0]) if n_ok else float("nan")
        rows.append(
            {
                "family": w.family,
                "window": w.label,
                "variant": w.variant,
                "null_rows": null,
                "metric": name,
                "role": "decided" if (name in NULL_DECIDED and null == "all") else "proposed",
                "observed": obs,
                "null_mean": mean,
                "null_sd": sd,
                "null_median": float(np.median(ok)) if n_ok else float("nan"),
                "z": z,
                "p_two_sided": p,
                "band_lo": float(lo),
                "band_hi": float(hi),
                "observed_over_expected": obs / mean if (mean and np.isfinite(mean)) else np.nan,
                "constant": constant,
                "n_samples": n_ok,
                "mean_first_half": first,
                "mean_second_half": second,
                "half_difference_relative": abs(first - second) / abs(mean)
                if (mean and np.isfinite(mean))
                else float("nan"),
            }
        )
    return pd.DataFrame(rows)


def _lag1(x: np.ndarray) -> float:
    x = x[np.isfinite(x)]
    if len(x) < 3:
        return float("nan")
    d = x - x.mean()
    den = float(d @ d)
    return float(d[:-1] @ d[1:]) / den if den else float("nan")


def chain_row(
    w: Window, record: Mapping[str, Any], samples: np.ndarray, names: Sequence[str]
) -> dict[str, Any]:
    """The chain's record and its mixing check: the largest relative half difference over the
    metrics, and the lag-1 autocorrelation of lcc_share and transitivity along the chain."""
    samples = np.asarray(samples, dtype=float)
    diffs = []
    for j in range(samples.shape[1]):
        x = samples[:, j]
        ok = x[np.isfinite(x)]
        mean = ok.mean() if len(ok) else np.nan
        a, b = _halves(x)
        if mean and np.isfinite(mean) and np.isfinite(a) and np.isfinite(b):
            diffs.append(abs(a - b) / abs(mean))
    names = list(names)

    def lag(name: str) -> float:
        return _lag1(samples[:, names.index(name)]) if name in names else float("nan")

    return {
        "family": w.family,
        "window": w.label,
        "variant": w.variant,
        "null_rows": record.get("null_rows", "all"),
        "n_rows": record["n_rows"],
        "n_chain_rows": record.get("n_chain_rows", record["n_rows"]),
        "n_institutions": record["n_institutions"],
        "burn_in_trades": record["burn_in_trades"],
        "thin_trades": record["thin_trades"],
        "n_trades": record["n_trades"],
        "n_trades_with_a_swap": record["n_trades_with_a_swap"],
        "seconds": record["seconds"],
        "seed_key": record["seed_key"],
        "largest_half_difference": max(diffs) if diffs else float("nan"),
        "lag1_lcc_share": lag("lcc_share"),
        "lag1_transitivity": lag("transitivity"),
    }


# --------------------------------------------------------------------------------------
# A7: tiers, retention, transitions
# --------------------------------------------------------------------------------------


def _present(w: Window) -> set[str]:
    return set(w.node_ids[np.unique(w.indices)].tolist())


def _rates(n_from: int, n_to: int, n_both: int, n_new: int) -> dict[str, float]:
    ret = n_both / n_from if n_from else float("nan")
    return {
        "retention": ret,
        "exit": 1 - ret if n_from else float("nan"),
        "entry": (n_to - n_both) / n_to if n_to else float("nan"),
        "new_since_2016": n_new / n_to if n_to else float("nan"),
    }


def transition_row(prev: Window, curr: Window, earlier: set[str]) -> dict[str, Any]:
    """Retention (present in both / present in prev), exit, entry (present in curr and not prev /
    present in curr) and new since 2016 (present in curr and in no earlier period, prev included /
    present in curr). earlier: institutions of the primary-window periods before prev."""
    a, b = _present(prev), _present(curr)
    both = len(a & b)
    new = len(b - (set(earlier) | a))
    return {
        "window_from": prev.label,
        "window_to": curr.label,
        "variant": curr.variant,
        "basis": "full",
        "n_from": len(a),
        "n_to": len(b),
        "n_both": both,
        **_rates(len(a), len(b), both, new),
    }


def _first_year(windows: Sequence[Window]) -> int:
    return min(w.start_year for w in windows)


def matched_transitions(
    prev: Window,
    curr: Window,
    m: int,
    n_repeats: int,
    seed: int,
    earlier: Sequence[Window] = (),
) -> pd.DataFrame:
    """Size-matched retention: draw r of prev paired with draw r of curr (the A2 draws: the same
    streams), one row per pair. New since 2016 uses draw r of each earlier window too."""
    ws = [*earlier, prev, curr]
    nodes = np.unique(np.concatenate([w.node_ids.astype(str) for w in ws]))
    maps = [np.searchsorted(nodes, w.node_ids.astype(str)) for w in ws]
    gens = [_draw_rows(w, m, n_repeats, seed) for w in ws]
    rows = []
    for r in range(n_repeats):
        pres = []
        for w, g, mp in zip(ws, gens, maps, strict=True):
            _, ix = _sub_csr(w, next(g))
            pres.append(mp[np.unique(ix)])
        p, q = pres[-2], pres[-1]
        e = np.unique(np.concatenate(pres[:-1]))
        both = len(np.intersect1d(p, q, assume_unique=True))
        new = len(np.setdiff1d(q, e, assume_unique=True))
        rows.append(
            {"draw": r, "n_from": len(p), "n_to": len(q), "n_both": both}
            | _rates(len(p), len(q), both, new)
        )
    return pd.DataFrame(rows)


def matched_row(prev: Window, curr: Window, draws: pd.DataFrame, m: int) -> dict[str, Any]:
    """retention.csv's size-matched row: means over the pairs with 2.5th and 97.5th percentiles."""
    row: dict[str, Any] = {
        "window_from": prev.label,
        "window_to": curr.label,
        "variant": curr.variant,
        "basis": "size_matched",
        "m": m,
    }
    for col in ("n_from", "n_to", "n_both"):
        row[col] = float(draws[col].mean())
    for col in ("retention", "exit", "entry", "new_since_2016"):
        x = draws[col].to_numpy(dtype=float)
        x = x[np.isfinite(x)]
        row[col] = float(x.mean()) if len(x) else float("nan")
        lo, hi = np.percentile(x, [2.5, 97.5]) if len(x) else (np.nan, np.nan)
        row[f"{col}_p2_5"] = float(lo)
        row[f"{col}_p97_5"] = float(hi)
    return row


def tier_transition_counts(windows: Sequence[Window]) -> pd.DataFrame:
    """Tier-to-tier counts between consecutive windows on full windows, with an Absent state (the
    bookkeeping of role_flow.build_role_transition_counts, with the fixed tiers)."""
    tiers = []
    for w in windows:
        t = institution_table(w)
        tiers.append(dict(zip(t["node_id"], t["tier"], strict=True)))
    order = {s: i for i, s in enumerate((*TIER_LABELS, ABSENT))}
    rows = []
    for idx, (a, b) in enumerate(zip(windows[:-1], windows[1:], strict=True)):
        ta, tb = tiers[idx], tiers[idx + 1]
        counts: dict[tuple[str, str], int] = {}
        for inst in set(ta) | set(tb):
            key = (ta.get(inst, ABSENT), tb.get(inst, ABSENT))
            counts[key] = counts.get(key, 0) + 1
        for (sf, st), n in sorted(
            counts.items(), key=lambda kv: (order[kv[0][0]], order[kv[0][1]])
        ):
            rows.append(
                {
                    "pair_index": idx,
                    "window_from": a.label,
                    "window_to": b.label,
                    "state_from": sf,
                    "state_to": st,
                    "n_institutions": n,
                }
            )
    cols = ["pair_index", "window_from", "window_to", "state_from", "state_to", "n_institutions"]
    return pd.DataFrame(rows, columns=cols)


def tier_rows_full(w: Window) -> list[dict[str, Any]]:
    p = _metric_pass(w.indptr, w.indices, w.n_cols)
    c = _tier_counts(p.partners[p.present])
    return [
        {
            "family": w.family,
            "window": w.label,
            "variant": w.variant,
            "basis": "full",
            "tier": label,
            "n_institutions": c[f"n_tier_{key}"],
            "share": c[f"share_tier_{key}"],
            "p2_5": float("nan"),
            "p97_5": float("nan"),
            "m": float("nan"),
        }
        for key, label in zip(TIER_KEYS, TIER_LABELS, strict=True)
    ]


def tier_rows_matched(w: Window, draws: pd.DataFrame, m: int) -> list[dict[str, Any]]:
    out = []
    for key, label in zip(TIER_KEYS, TIER_LABELS, strict=True):
        x = draws[f"share_tier_{key}"].to_numpy(dtype=float)
        x = x[np.isfinite(x)]
        lo, hi = np.percentile(x, [2.5, 97.5]) if len(x) else (np.nan, np.nan)
        out.append(
            {
                "family": w.family,
                "window": w.label,
                "variant": w.variant,
                "basis": "size_matched",
                "tier": label,
                "n_institutions": float("nan"),
                "share": float(x.mean()) if len(x) else float("nan"),
                "p2_5": float(lo),
                "p97_5": float(hi),
                "m": m,
            }
        )
    return out


# --------------------------------------------------------------------------------------
# A13: within and between institutions
# --------------------------------------------------------------------------------------


def unit_pair_table(
    occ: pd.DataFrame, nodes: pd.DataFrame, codes: pd.Series | None = None
) -> pd.DataFrame:
    """One row per eligible publication (network series, at least two distinct units): n_units,
    n_units_unidentified, the unit pairs and their 1/(n_units - 1) weights by kind (within,
    between, unknown), has_within, has_between, has_both, all_unknown; with codes, the labeled
    and same-domain pairs of each kind and the within pairs of two different codes.
    occ: pmid, unit_id, year, in_network_series (analysis_v2_1.occurrence_table gives them)."""
    for col in ("pmid", "unit_id", "year", "in_network_series"):
        if col not in occ.columns:
            raise GuardError(f"The occurrences lack {col!r}.")
    o = occ[["pmid", "unit_id", "year", "in_network_series"]].copy()
    o["pmid"] = pd.to_numeric(o["pmid"]).astype("int64")
    o["unit_id"] = o["unit_id"].astype(str)
    o = o.loc[o["in_network_series"].astype(bool)].drop_duplicates(["pmid", "unit_id"])
    n_units = o.groupby("pmid")["unit_id"].transform("size")
    o = o.loc[n_units >= 2]
    m = nodes[["unit_id", "node_id"]].assign(unit_id=lambda d: d["unit_id"].astype(str))
    unmapped = ~o["unit_id"].isin(m["unit_id"])
    if unmapped.any():
        raise GuardError(f"{int(o.loc[unmapped, 'unit_id'].nunique())} units have no node row.")
    o = o.merge(m, on="unit_id", how="left", validate="many_to_one")
    o["ident"] = o["node_id"].notna()
    per = o.groupby("pmid").agg(
        year=("year", "first"), n_units=("unit_id", "size"), n_ident=("ident", "sum")
    )
    idn = o.loc[o["ident"]]
    c = idn.groupby(["pmid", "node_id"]).size()
    n = per["n_units"].astype("int64")
    s = per["n_ident"].astype("int64")
    within = (c * (c - 1) // 2).groupby(level=0).sum().reindex(per.index, fill_value=0)
    sumsq = (c * c).groupby(level=0).sum().reindex(per.index, fill_value=0)
    between = (s * s - sumsq) // 2
    u = n - s
    unknown = u * (n - u) + u * (u - 1) // 2
    total = n * (n - 1) // 2
    if not (within + between + unknown == total).all():
        raise GuardError("The unit pairs do not add up to n(n-1)/2.")
    out = pd.DataFrame(
        {
            "pmid": per.index.to_numpy(dtype=np.int64),
            "year": per["year"].astype("int64").to_numpy(),
            "n_units": n.to_numpy(),
            "n_units_unidentified": u.to_numpy(),
            "n_pairs": total.to_numpy(),
            "n_pairs_within": within.to_numpy(),
            "n_pairs_between": between.to_numpy(),
            "n_pairs_unknown": unknown.to_numpy(),
        }
    )
    den = (out["n_units"] - 1).astype(float)
    for kind in ("within", "between", "unknown"):
        out[f"w_{kind}"] = out[f"n_pairs_{kind}"] / den
    out["has_within"] = out["n_pairs_within"] > 0
    out["has_between"] = out["n_pairs_between"] > 0
    out["has_both"] = out["has_within"] & out["has_between"]
    out["all_unknown"] = (out["n_pairs_within"] + out["n_pairs_between"]) == 0
    if codes is not None:
        cmap = pd.Series(codes.astype(str).to_numpy(), index=codes.index.astype(str))
        idn = idn.assign(code=idn["unit_id"].map(cmap))
        if idn["code"].isna().any():
            raise GuardError("A unit on an eligible publication has no code.")
        lab = idn.loc[idn["code"].isin(DOMAINS)]
        cl = lab.groupby(["pmid", "node_id"]).size()
        cc = lab.groupby(["pmid", "node_id", "code"]).size()
        idx = per.index

        def per_pmid(x: pd.Series) -> pd.Series:
            return x.groupby(level=0).sum().reindex(idx, fill_value=0)

        w_lab = per_pmid(cl * (cl - 1) // 2)
        w_same = per_pmid(cc * (cc - 1) // 2)
        sl = per_pmid(cl)
        b_lab = (sl * sl - per_pmid(cl * cl)) // 2
        tc = cc.groupby(level=[0, 2]).sum()
        tc2 = (cc * cc).groupby(level=[0, 2]).sum()
        b_same = per_pmid((tc * tc - tc2) // 2)
        out["n_labeled_within"] = w_lab.to_numpy()
        out["n_same_within"] = w_same.to_numpy()
        out["n_labeled_between"] = b_lab.to_numpy()
        out["n_same_between"] = b_same.to_numpy()
        out["n_pairs_within_cross_domain"] = (w_lab - w_same).to_numpy()
        out["w_within_cross_domain"] = out["n_pairs_within_cross_domain"] / den
        out["has_within_cross_domain"] = out["n_pairs_within_cross_domain"] > 0
    return out


def _share_cols(k: int, n: int, prefix: str, boot: tuple[int, int]) -> dict[str, Any]:
    lo, hi = wilson_clipped(int(k), int(n))
    b_lo, b_hi = bootstrap_proportion(int(k), int(n), boot)
    return {
        f"n_{prefix}": int(k),
        f"share_{prefix}": k / n if n else float("nan"),
        f"share_{prefix}_lo": lo,
        f"share_{prefix}_hi": hi,
        f"share_{prefix}_boot_lo": b_lo,
        f"share_{prefix}_boot_hi": b_hi,
    }


def _weight_shares(
    sub: pd.DataFrame, key: list[int], n_boot: int, kinds: Sequence[str]
) -> dict[str, Any]:
    """Shares of all pair weight by kind (within + between + unknown = 1), the within share among
    identified pairs, and percentile bootstrap bounds over publications."""
    cols = [f"w_{k}" for k in kinds]
    w = sub[cols].to_numpy(dtype=float)
    total = sub["n_units"].to_numpy(dtype=float) / 2.0
    ident = sub["w_within"].to_numpy(dtype=float) + sub["w_between"].to_numpy(dtype=float)
    n = len(sub)

    def shares(ws: np.ndarray, tot: float, idn: float) -> np.ndarray:
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.append(ws / tot, ws[0] / idn)

    obs = shares(w.sum(axis=0), total.sum(), ident.sum()) if n else np.full(len(cols) + 1, np.nan)
    names = [f"weight_share_{k}" for k in kinds] + ["weight_share_within_identified"]
    out: dict[str, Any] = {}
    if n:
        rng = np.random.default_rng(key)
        boots = np.empty((n_boot, len(names)))
        for r in range(n_boot):
            idx = rng.integers(0, n, n)
            boots[r] = shares(w[idx].sum(axis=0), total[idx].sum(), ident[idx].sum())
    for j, name in enumerate(names):
        out[name] = float(obs[j])
        if n:
            x = boots[:, j]
            x = x[np.isfinite(x)]
            lo, hi = np.percentile(x, [2.5, 97.5]) if len(x) else (np.nan, np.nan)
        else:
            lo = hi = np.nan
        out[f"{name}_boot_lo"] = float(lo)
        out[f"{name}_boot_hi"] = float(hi)
    return out


def within_between_rows(
    upt: pd.DataFrame,
    windows: Sequence[tuple[str, str, int, int]],
    group: pd.Series | None = None,
    seed: int = SEEDS["network_bootstrap"],
    n_boot: int = 1000,
    variant: str = "main",
    group_order: Sequence[str] = FUNDING_STRATA,
) -> pd.DataFrame:
    """pairs_by_window.csv: per window (and per group of group, a pmid -> label series such as
    the funding strata), the shares of eligible publications with a within pair, a between pair
    and both (Wilson and bootstrap bounds, over all eligible publications), the shares of pair
    weight by kind with bootstrap bounds (key [seed, first, last, 130], a fifth element for a
    group), and the unit-pair counts by kind."""
    has_codes = "w_within_cross_domain" in upt.columns
    kinds = ("within", "between", "unknown") + (("within_cross_domain",) if has_codes else ())
    boot = (int(n_boot), int(seed))
    if group is not None:
        g = pd.Series(group)
        g.index = pd.to_numeric(pd.Series(g.index)).astype("int64").to_numpy()
        labels = sorted(set(g.dropna().astype(str)))
        outside = sorted(set(labels) - set(group_order))
        if outside:
            raise GuardError(f"Group labels outside {tuple(group_order)}: {outside}.")
    rows = []
    for family, label, start, end in windows:
        sub_w = upt.loc[upt["year"].between(start, end)]
        if group is None:
            groups = [("all", "all", sub_w, [])]
        else:
            gl = sub_w["pmid"].map(g)
            groups = [
                ("stratum", lab, sub_w.loc[gl.eq(lab)], [list(group_order).index(lab)])
                for lab in group_order
            ]
        for kind, lab, sub, extra in groups:
            n = len(sub)
            row: dict[str, Any] = {
                "family": family,
                "window": label,
                "start_year": start,
                "end_year": end,
                "variant": variant,
                "group_kind": kind,
                "group": lab,
                "n_eligible": n,
                "n_all_unknown": int(sub["all_unknown"].sum()),
            }
            for name in ("within", "between", "both") + (
                ("within_cross_domain",) if has_codes else ()
            ):
                row |= _share_cols(int(sub[f"has_{name}"].sum()), n, f"with_{name}", boot)
            key = [int(seed), int(start), int(end), PAIRS_TABLE_INDEX, *extra]
            row |= _weight_shares(sub, key, int(n_boot), kinds)
            for name in ("within", "between", "unknown") + (
                ("within_cross_domain",) if has_codes else ()
            ):
                row[f"n_pairs_{name}"] = int(sub[f"n_pairs_{name}"].sum())
            rows.append(row)
    return pd.DataFrame(rows)


def same_domain_rows(
    upt: pd.DataFrame, windows: Sequence[tuple[str, str, int, int]], variant: str = "main"
) -> pd.DataFrame:
    """same_domain_by_kind.csv: among unit pairs whose units both carry a V01-V22 code, the share
    with one code, within one institution and between institutions (observed only)."""
    if "n_labeled_within" not in upt.columns:
        raise GuardError("Same-domain shares need the unit pair table built with codes.")
    rows = []
    for family, label, start, end in windows:
        sub = upt.loc[upt["year"].between(start, end)]
        for kind in ("within", "between"):
            n = int(sub[f"n_labeled_{kind}"].sum())
            k = int(sub[f"n_same_{kind}"].sum())
            lo, hi = wilson_clipped(k, n)
            rows.append(
                {
                    "family": family,
                    "window": label,
                    "variant": variant,
                    "kind": kind,
                    "n_labeled_pairs": n,
                    "n_same_domain": k,
                    "share": k / n if n else float("nan"),
                    "share_lo": lo,
                    "share_hi": hi,
                }
            )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------------------
# A13: the submitted ties
# --------------------------------------------------------------------------------------


def string_institutions(string_units: pd.DataFrame, nodes: pd.DataFrame) -> pd.Series:
    """raw_string -> frozenset of its units' identified institutions (string_units ->
    unit_institution_all); a split string can hold several, a string without one holds none."""
    for col in ("raw_string", "unit_id"):
        if col not in string_units.columns:
            raise GuardError(f"string_units lacks {col!r}.")
    su = string_units[["raw_string", "unit_id"]].copy()
    if su["raw_string"].isna().any():
        raise GuardError("string_units has a row with no raw string.")
    has_unit = su["unit_id"].notna()
    su.loc[has_unit, "unit_id"] = su.loc[has_unit, "unit_id"].astype(str)
    m = nodes[["unit_id", "node_id"]].assign(unit_id=lambda d: d["unit_id"].astype(str))
    unmapped = has_unit & ~su["unit_id"].isin(m["unit_id"])
    if unmapped.any():
        raise GuardError(
            f"{int(unmapped.sum())} string units have no row in the institution table."
        )
    j = su.merge(m, on="unit_id", how="left")
    j = j.loc[j["node_id"].notna()]
    sets: dict[str, frozenset] = {}
    for raw, node in zip(j["raw_string"], j["node_id"], strict=True):
        sets[raw] = sets.get(raw, frozenset()) | {str(node)}
    raws = su["raw_string"].unique()
    return pd.Series(
        [sets.get(r, frozenset()) for r in raws],
        index=pd.Index(raws, name="raw_string"),
        dtype=object,
    )


def tie_class(a: frozenset, b: frozenset) -> str:
    """within (both exactly one institution, the same), between (both at least one, none shared),
    partial (one shared, not the same single one), unknown (either has none)."""
    if not a or not b:
        return "unknown"
    if len(a) == 1 and a == b:
        return "within"
    if a.isdisjoint(b):
        return "between"
    return "partial"


TIE_CLASSES = ("within", "between", "partial", "unknown")


def _period_labels(periods: Any) -> list[str]:
    if isinstance(periods, pd.DataFrame):
        return [str(p) for p in periods["period"]]
    return [str(p) for p in periods]


def rebuild_submitted(publications: pd.DataFrame, periods: Any) -> dict[str, dict[str, Any]]:
    """The submitted networks rebuilt in memory from data/processed/publications.parquet: per
    submitted period (labels, from 2016), the graph of network_metrics.build_collaboration_graph
    on the institutions column and each tie's PMIDs."""
    for col in ("pmid", "institutions", "period"):
        if col not in publications.columns:
            raise GuardError(f"The submitted publications lack {col!r}.")
    out: dict[str, dict[str, Any]] = {}
    period = publications["period"].astype(str)
    for label in _period_labels(periods):
        sub = publications.loc[period.eq(label)]
        lists = [json.loads(x) if isinstance(x, str) else list(x) for x in sub["institutions"]]
        graph = build_collaboration_graph(lists)
        ties: dict[tuple[str, str], list[int]] = {}
        for pmid, insts in zip(sub["pmid"], lists, strict=True):
            unique = list(dict.fromkeys(i for i in insts if i))
            for a, b in combinations(sorted(unique), 2):
                ties.setdefault((a, b), []).append(int(pmid))
        out[label] = {"graph": graph, "tie_pmids": ties}
    return out


def _edge_weights(g: nx.Graph) -> dict[frozenset, float]:
    return {frozenset((u, v)): float(w) for u, v, w in g.edges(data="weight", default=1)}


def check_rebuild(frozen: nx.Graph, rebuilt: nx.Graph) -> dict[str, Any]:
    """nodes_equal, edges_equal and weights_equal of a frozen graph against its rebuild, with the
    frozen graph's sizes."""
    fe, re_ = _edge_weights(frozen), _edge_weights(rebuilt)
    edges_equal = fe.keys() == re_.keys()
    return {
        "nodes_equal": set(map(str, frozen.nodes)) == set(map(str, rebuilt.nodes)),
        "edges_equal": edges_equal,
        "weights_equal": edges_equal and all(fe[e] == re_[e] for e in fe),
        "n_nodes": frozen.number_of_nodes(),
        "n_edges": frozen.number_of_edges(),
        "total_weight": float(sum(fe.values())),
    }


def require_rebuild(graphs: Mapping[str, nx.Graph], rebuilt: Mapping[str, Any]) -> dict:
    """The rebuild check for every period; the stage stops on any mismatch."""
    out = {}
    for label, frozen in graphs.items():
        if label not in rebuilt:
            raise GuardError(f"No rebuilt network for the submitted period {label}.")
        chk = check_rebuild(frozen, rebuilt[label]["graph"])
        out[label] = chk
        if not (chk["nodes_equal"] and chk["edges_equal"] and chk["weights_equal"]):
            raise GuardError(
                f"The submitted {label} graph does not equal its rebuild from "
                f"publications.parquet: {chk}."
            )
    return out


def submitted_tie_rows(
    graphs: Mapping[str, nx.Graph],
    rebuilt: Mapping[str, Any],
    string_inst: pd.Series,
    meeting_abstract_pmids: Iterable[int],
) -> pd.DataFrame:
    """submitted_ties.csv: per period, the submitted ties by class, as tie instances (edge weights)
    and as distinct edges, with and without the meeting abstracts. The rebuild check runs first."""
    require_rebuild(graphs, rebuilt)
    ma = {int(p) for p in meeting_abstract_pmids}
    lookup = string_inst.to_dict()
    empty: frozenset = frozenset()
    rows = []
    for label in graphs:
        ties = rebuilt[label]["tie_pmids"]
        tally = {
            (basis, inc): dict.fromkeys(TIE_CLASSES, 0)
            for basis in ("tie_instances", "distinct_edges")
            for inc in ("included", "excluded")
        }
        nodes = {s for e in ties for s in e}
        missing = sum(1 for s in nodes if s not in lookup)
        for (a, b), pmids in ties.items():
            cls = tie_class(lookup.get(a, empty), lookup.get(b, empty))
            n_ex = sum(1 for p in pmids if p not in ma)
            tally[("tie_instances", "included")][cls] += len(pmids)
            tally[("tie_instances", "excluded")][cls] += n_ex
            tally[("distinct_edges", "included")][cls] += 1
            tally[("distinct_edges", "excluded")][cls] += int(n_ex > 0)
        for (basis, inc), t in tally.items():
            total = sum(t.values())
            known = total - t["unknown"]
            row: dict[str, Any] = {
                "period": label,
                "basis": basis,
                "meeting_abstracts": inc,
                "n_total": total,
            }
            row |= {f"n_{c}": t[c] for c in TIE_CLASSES}
            row |= {f"share_{c}": t[c] / total if total else float("nan") for c in TIE_CLASSES}
            row["share_within_of_classified"] = t["within"] / known if known else float("nan")
            row["n_tie_strings_not_in_string_units"] = missing
            rows.append(row)
    return pd.DataFrame(rows)


def submitted_window(publications: pd.DataFrame, label: str) -> Window:
    """The submitted network of one period as a window: rows are the period's publications with
    at least one string, columns the raw strings (s07 as submitted)."""
    sub = publications.loc[publications["period"].astype(str).eq(label)]
    pmids = pd.to_numeric(sub["pmid"]).astype("int64").to_numpy()
    if len(set(pmids.tolist())) != len(pmids):
        raise GuardError(f"The submitted {label} publications list a PMID twice.")
    lists = [
        list(dict.fromkeys(i for i in (json.loads(x) if isinstance(x, str) else x) if i))
        for x in sub["institutions"]
    ]
    pairs = [(p, s) for p, ls in zip(pmids, lists, strict=True) for s in ls]
    pn = pd.DataFrame(pairs, columns=["pmid", "node_id"])
    years = sorted({int(y) for y in pd.to_numeric(sub.get("publication_year", pd.Series([])))})
    start, end = (years[0], years[-1]) if years else (0, 0)
    pn["year"] = start
    per = pd.DataFrame({"pmid": pmids, "year": start})
    per["k"] = per["pmid"].map(pn.groupby("pmid").size()).fillna(0).astype("int64")
    per["n_units"] = 0
    per["n_units_unidentified"] = 0
    per["unidentified_units"] = [()] * len(per)
    w = build_window(pn, per, "period", label, start, start, variant="s07_as_submitted")
    return Window(**{**w.__dict__, "end_year": end})


def submitted_network_rows(
    graphs: Mapping[str, nx.Graph],
    publications: pd.DataFrame,
    metrics_table: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """s07 as submitted: per period, the A3 metrics of the submitted network (raw strings as
    nodes, A3's weighting) and network_metrics.global_metrics of the frozen graph (its weighted
    clustering included). The window must have the graph's nodes and edges, and, with
    metrics_table (outputs/tables/global_network_metrics.csv), the frozen graph's global metrics
    must reproduce the submitted table, or the stage stops."""
    rows = []
    table = None if metrics_table is None else metrics_table.set_index("period")
    for label, g in graphs.items():
        w = submitted_window(publications, label)
        row = network_row(w)
        if (row["n_institutions"], row["n_edges"]) != (g.number_of_nodes(), g.number_of_edges()):
            raise GuardError(f"The submitted {label} network does not match its frozen graph.")
        gm = global_metrics(g)
        row |= {f"submitted_{k}": v for k, v in gm.items()}
        if table is not None:
            if label not in table.index:
                raise GuardError(f"The submitted table has no row for {label}.")
            for k, v in gm.items():
                want = float(table.loc[label, k])
                if not np.isclose(float(v), want, rtol=1e-9, atol=1e-12):
                    raise GuardError(
                        f"The frozen {label} graph gives {k} = {v}, the submitted table {want}."
                    )
            row["reproduces_submitted_table"] = True
        rows.append(row)
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------------------
# The stage
# --------------------------------------------------------------------------------------


def _null_task(args: tuple) -> tuple[np.ndarray, dict[str, Any]]:
    w, n, burn, thin, seed, names, k2 = args
    return null_samples(w, n, burn, thin, seed, names, k2_only=k2)


def _sub_task(args: tuple) -> pd.DataFrame:
    w, m, n_repeats, seed = args
    return subsample_draws(w, m, n_repeats, seed)


def _task(args: tuple) -> Any:
    kind, rest = args[0], args[1:]
    return _null_task(rest) if kind == "null" else _sub_task(rest)


def run_tasks(
    tasks: Sequence[tuple],
    workers: int = 1,
    progress: Callable[[str, int, int], None] | None = None,
) -> list[Any]:
    """Run ('null', ...) and ('sub', ...) tasks, in a process pool when workers > 1. Results come
    back in task order; each task seeds its own stream, so they do not depend on workers."""
    out: list[Any] = []
    total = len(tasks)
    if workers <= 1 or total <= 1:
        for i, t in enumerate(tasks):
            out.append(_task(t))
            if progress:
                progress(t[0], i + 1, total)
        return out
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=int(workers), mp_context=ctx) as ex:
        futures = [ex.submit(_task, t) for t in tasks]
        for i, f in enumerate(futures):
            out.append(f.result())
            if progress:
                progress(tasks[i][0], i + 1, total)
    return out


def _same_rows(a: Window, b: Window) -> bool:
    return (
        np.array_equal(a.pmids, b.pmids)
        and np.array_equal(a.node_ids, b.node_ids)
        and np.array_equal(a.indptr, b.indptr)
        and np.array_equal(a.indices, b.indices)
    )


def institution_names(institutions: pd.DataFrame) -> pd.DataFrame:
    """institution_id -> institution_name and country_code: the most frequent pair among the
    institution's units (ties: the first in sort order)."""
    t = institutions.loc[institutions["institution_id"].notna()]
    cols = [c for c in ("institution_name", "country_code") if c in t.columns]
    if not cols:
        return pd.DataFrame(columns=["institution_id", "institution_name", "country_code"])
    g = t.groupby(["institution_id", *cols], dropna=False).size().reset_index(name="n")
    g = g.sort_values(["institution_id", "n", *cols], ascending=[True, False, *[True] * len(cols)])
    return g.drop_duplicates("institution_id")[["institution_id", *cols]]


def top_rows(w: Window, inst: pd.DataFrame, kinds: Mapping[str, str], names: pd.DataFrame, n: int):
    """top_institutions.csv rows: the n institutions with most partners and with highest
    strength (ties: by ID)."""
    t = inst.rename(columns={"node_id": "institution_id"})
    t["id_kind"] = t["institution_id"].map(kinds)
    t = t.merge(names, on="institution_id", how="left")
    rows = []
    for by in ("partners", "strength"):
        top = t.sort_values([by, "institution_id"], ascending=[False, True]).head(n)
        for rank, r in enumerate(top.itertuples(index=False), start=1):
            rows.append(
                {
                    "window": w.label,
                    "variant": w.variant,
                    "rank_by": by,
                    "rank": rank,
                    "institution_id": r.institution_id,
                    "id_kind": r.id_kind,
                    "institution_name": getattr(r, "institution_name", None),
                    "country_code": getattr(r, "country_code", None),
                    "n_publications": int(r.n_publications),
                    "partners": int(r.partners),
                    "strength": float(r.strength),
                }
            )
    return rows


def _map_of(variant: str) -> str:
    return variant if variant in ("s03_parent", "s06_ror_only") else "main"


def _kinds(nodes: pd.DataFrame) -> dict[str, str]:
    t = nodes.loc[nodes["node_id"].notna()].drop_duplicates("node_id")
    return dict(zip(t["node_id"].astype(str), t["id_kind"].astype(str), strict=True))


def run_network(
    cohort: pd.DataFrame,
    occ: pd.DataFrame,
    codes: pd.Series,
    institutions: pd.DataFrame,
    periods: pd.DataFrame,
    settings: Any,
    nsettings: NetworkSettings,
    strata: pd.Series | None = None,
    variants: Sequence[str] = VARIANTS,
    workers: int = 1,
    progress: Callable[[str, int, int], None] | None = None,
    submitted: Mapping[str, Any] | None = None,
    on_windows: Callable[[pd.DataFrame], None] | None = None,
) -> dict[str, Any]:
    """Every output of A2 (structural), A3, A4, A7 and A13, keyed by path under the stage folder.

    cohort: the L1 cohort table; occ: unit_occurrences (pmid, string_id, unit_id); codes: unit_id
    -> final code; institutions: unit_institution_all; periods: analysis_v2_1.periods_table;
    settings: analysis_v2_1.Settings (primary and check windows, meeting abstracts, s02 records);
    strata: pmid -> funding stratum label, for A13 by stratum; submitted: publications (the
    submitted parquet), graphs (period label -> frozen graph) and string_units, for the submitted
    ties (with metrics_table, the submitted global_network_metrics.csv, for s07 as submitted).
    on_windows receives a2_structure/windows.csv before any subsample is drawn, so the driver can
    write it first (a2 m_rule). For the s01 family, retention.csv's new_since_2016 counts from
    2019, its first window (column new_since_year). run_times.json holds wall times and is the one
    output that is not reproducible."""
    variants = tuple(variants)
    unknown = sorted(set(variants) - set(VARIANTS))
    if unknown:
        raise GuardError(f"Unknown variants {unknown}; use those of {VARIANTS}.")
    if "main" not in variants:
        raise GuardError("The main variant is needed: every family's m is set on its rows.")
    times: dict[str, float] = {}
    t_all = time.perf_counter()
    c = cohort_frame(cohort)
    primary = tuple(int(x) for x in settings.primary)
    check = tuple(int(x) for x in settings.check)
    wins = window_list(periods, primary, s01=check if "s01" in variants else None)
    s01_labels = tuple(lab for fam, lab, _, _ in wins if fam == "s01")
    if "s01" in variants and s01_labels != tuple(nsettings.s01_windows):
        raise GuardError(
            f"The s01 windows from the periods {s01_labels} are not the protocol's "
            f"{tuple(nsettings.s01_windows)}."
        )

    # The submitted record is checked before anything is computed (spec section 8).
    t0 = time.perf_counter()
    rebuilt: dict[str, Any] = {}
    rebuild_check: dict[str, Any] = {}
    graphs: dict[str, nx.Graph] = {}
    if submitted is not None:
        graphs = dict(submitted["graphs"])
        rebuilt = rebuild_submitted(submitted["publications"], list(graphs))
        rebuild_check = require_rebuild(graphs, rebuilt)
    times["rebuild_check"] = time.perf_counter() - t0

    # Node maps and publication nodes per variant.
    t0 = time.perf_counter()
    maps = {"main": node_map(institutions, "main")}
    for v in ("s03_parent", "s06_ror_only"):
        if v in variants:
            maps[v] = node_map(institutions, v)
    pubs: dict[str, tuple[pd.DataFrame, pd.DataFrame]] = {}
    pubs["main"] = publication_nodes(occ, maps["main"], c)
    if "s01" in variants:
        pubs["s01"] = pubs["main"]
    if "s02" in variants:
        drop = {int(p) for p in settings.large_record_pmids}
        pn, pp = pubs["main"]
        pubs["s02"] = (pn.loc[~pn["pmid"].isin(drop)], pp.loc[~pp["pmid"].isin(drop)])
    for v in ("s03_parent", "s06_ror_only"):
        if v in variants:
            pubs[v] = publication_nodes(occ, maps[v], c)
    if "s07_strings" in variants:
        pubs["s07_strings"] = publication_nodes(occ, string_nodes(occ), c, by="string_id")
    if "with_meeting_abstracts" in variants:
        ma = [int(p) for p in settings.meeting_abstract_pmids]
        o = _occurrences(occ, c)
        absent = sorted(set(ma) - set(o["pmid"]))
        if absent:
            raise GuardError(f"Meeting abstracts with no unit occurrence: {absent}.")
        pubs["with_meeting_abstracts"] = publication_nodes(occ, maps["main"], c, include_pmids=ma)

    windows: dict[tuple[str, str, str], Window] = {}
    by_family = {f: [w for w in wins if w[0] == f] for f in FAMILIES}
    for v in variants:
        pn, pp = pubs[v]
        for fam in A3_PLAN[v]:
            for _, lab, s, e in by_family[fam]:
                if v == "with_meeting_abstracts" and not (s <= primary[0] <= e):
                    continue
                windows[(v, fam, lab)] = build_window(pn, pp, fam, lab, s, e, variant=v)
    times["windows"] = time.perf_counter() - t0

    out: dict[str, Any] = {}
    t0 = time.perf_counter()
    out["a3_network/network_by_window.csv"] = pd.DataFrame(
        [network_row(w) for w in windows.values()]
    )
    out["a3_network/partners_distribution.csv"] = pd.concat(
        [partners_distribution(w) for w in windows.values()], ignore_index=True
    )
    names = institution_names(institutions)
    inst_tables = {
        key: institution_table(w)
        for key, w in windows.items()
        if key[1] == "period" and key[0] in TOP_VARIANTS
    }
    top = []
    for (v, fam, lab), t in inst_tables.items():
        top += top_rows(windows[(v, fam, lab)], t, _kinds(maps[_map_of(v)]), names, nsettings.top_n)
    out["a3_network/top_institutions.csv"] = pd.DataFrame(top)
    ibp = []
    for (v, _fam, lab), t in inst_tables.items():
        if v == "main":
            x = t.rename(columns={"node_id": "institution_id"})
            x.insert(0, "window", lab)
            x.insert(2, "id_kind", x["institution_id"].map(_kinds(maps["main"])))
            ibp.append(x.drop(columns=["component"]))
    out["a3_network/institutions_by_period.csv"] = pd.concat(ibp, ignore_index=True)
    times["a3"] = time.perf_counter() - t0

    # A2: m per family on the main rows, then the subsample and null tasks.
    m_of: dict[str, int | None] = {}
    for fam in ("period", "year", "rolling", "s01"):
        src = "s01" if fam == "s01" else "main"
        ws = [w for (v, f, _), w in windows.items() if v == src and f == fam]
        if not ws:
            continue
        m = common_m([w.n_rows for w in ws], nsettings.m_fraction, nsettings.m_significant_figures)
        m_of[fam] = m if m >= nsettings.minimum_m else None
    sub_keys = []
    win_rows = []
    for (v, fam, lab), w in windows.items():
        if fam not in SUBSAMPLE_PLAN.get(v, ()) or fam not in m_of:
            continue
        m = m_of[fam]
        if m is not None and w.n_rows < m:
            raise GuardError(
                f"Window {lab} of {v} has {w.n_rows} rows, fewer than the family's m = {m}; m is "
                "not changed for a variant (a2 m_rule.variants)."
            )
        key = json.dumps(_key(nsettings.subsample_seed, w))
        win_rows.append(
            {
                "family": fam,
                "window": lab,
                "start_year": w.start_year,
                "end_year": w.end_year,
                "variant": v,
                "n_rows": w.n_rows,
                "m": m if m is not None else float("nan"),
                "sampling_fraction": m / w.n_rows if m is not None else float("nan"),
                "n_repeats": nsettings.n_repeats,
                "seed_key": key,
                "status": "computed"
                if m is not None
                else f"not computed: m below {nsettings.minimum_m} rows",
            }
        )
        if m is not None:
            sub_keys.append((v, fam, lab))
    out["a2_structure/windows.csv"] = pd.DataFrame(win_rows)
    if on_windows is not None:  # the protocol writes the m of each family before any draw
        on_windows(out["a2_structure/windows.csv"])

    null_keys: list[tuple[str, str, str, bool]] = []
    reuse: dict[tuple[str, str, str, bool], tuple[str, str, str, bool]] = {}
    for (v, fam, lab), w in windows.items():
        if fam not in NULL_PLAN.get(v, ()) or fam not in nsettings.null_families:
            continue
        key = (v, fam, lab, False)
        if v == "s01":
            twin = [
                k
                for k in windows
                if k[0] == "main"
                and k[1] == "period"
                and windows[k].start_year == w.start_year
                and windows[k].end_year == w.end_year
            ]
            if twin and _same_rows(windows[twin[0]], w):
                reuse[key] = (*twin[0], False)
                continue
        null_keys.append(key)
    for (v, fam, lab), _w in windows.items():
        if v == "main" and fam == "period":
            null_keys.append((v, fam, lab, True))
    tasks: list[tuple] = []
    for v, fam, lab, k2 in null_keys:
        w = windows[(v, fam, lab)]
        names_ = nsettings.k2_metrics if k2 else NULL_METRICS
        seed = nsettings.k2_seed if k2 else nsettings.null_seed
        tasks.append(
            (
                "null",
                w,
                nsettings.n_samples,
                nsettings.burn_in_trades_per_row,
                nsettings.thin_trades_per_row,
                seed,
                names_,
                k2,
            )
        )
    for v, fam, lab in sub_keys:
        w = windows[(v, fam, lab)]
        tasks.append(("sub", w, m_of[fam], nsettings.n_repeats, nsettings.subsample_seed))
    t0 = time.perf_counter()
    results = run_tasks(tasks, workers, progress)
    times["a4_null_and_a2_subsamples"] = time.perf_counter() - t0
    null_res = dict(zip(null_keys, results[: len(null_keys)], strict=True))
    for key, src in reuse.items():
        null_res[key] = null_res[src]
    draws = dict(zip(sub_keys, results[len(null_keys) :], strict=True))

    t0 = time.perf_counter()
    nb, ch = [], []

    def null_order(k: tuple[str, str, str, bool]) -> tuple:
        return (VARIANTS.index(k[0]), k[3], k[1], windows[k[:3]].start_year)

    for key in sorted(null_res, key=null_order):
        v, fam, lab, k2 = key
        w = windows[(v, fam, lab)]
        samples, record = null_res[key]
        names_ = nsettings.k2_metrics if k2 else NULL_METRICS
        observed = metrics(w.indptr, w.indices, w.n_cols)
        nb.append(null_rows(w, observed, samples, names_, null="k2plus" if k2 else "all"))
        ch.append(chain_row(w, record, samples, names_))
    out["a4_null/null_by_window.csv"] = pd.concat(nb, ignore_index=True) if nb else pd.DataFrame()
    out["a4_null/chains_by_window.csv"] = pd.DataFrame(ch)

    summ, diffs = [], []
    for (v, fam, lab), d in draws.items():
        s = summarize_draws(d)
        s.insert(0, "m", m_of[fam])
        s.insert(0, "variant", v)
        s.insert(0, "window", lab)
        s.insert(0, "family", fam)
        summ.append(s)
    for v in variants:
        for fam in SUBSAMPLE_PLAN.get(v, ()):
            labs = [lab for (vv, ff, lab) in draws if vv == v and ff == fam]
            pairs = list(zip(labs[:-1], labs[1:], strict=True))
            if len(labs) > 2:
                pairs.append((labs[0], labs[-1]))
            for a_lab, b_lab in pairs:
                d = draw_differences(draws[(v, fam, a_lab)], draws[(v, fam, b_lab)])
                d.insert(0, "window_to", b_lab)
                d.insert(0, "window_from", a_lab)
                d.insert(0, "variant", v)
                d.insert(0, "family", fam)
                diffs.append(d)
    out["a2_structure/subsample_summary.csv"] = (
        pd.concat(summ, ignore_index=True) if summ else pd.DataFrame()
    )
    out["a2_structure/subsample_differences.csv"] = (
        pd.concat(diffs, ignore_index=True) if diffs else pd.DataFrame()
    )
    times["a2_summaries"] = time.perf_counter() - t0

    # A7.
    t0 = time.perf_counter()
    tiers: list[dict[str, Any]] = []
    for (v, fam, lab), w in windows.items():
        if v in ("s07_strings", "with_meeting_abstracts"):
            continue
        tiers += tier_rows_full(w)
        if (v, fam, lab) in draws:
            tiers += tier_rows_matched(w, draws[(v, fam, lab)], m_of[fam])
    out["a7_participation/tiers_by_window.csv"] = pd.DataFrame(tiers)
    ret = []
    for v in variants:
        fam = RETENTION_PLAN.get(v)
        if fam is None:
            continue
        ws = [w for (vv, ff, _), w in windows.items() if vv == v and ff == fam]
        ws.sort(key=lambda w: w.start_year)
        seen: set[str] = set()
        for i in range(1, len(ws)):
            row = transition_row(ws[i - 1], ws[i], seen)
            seen |= _present(ws[i - 1])
            since = {"new_since_year": _first_year(ws)}
            ret.append({"family": fam, **row, **since})
            m = m_of.get(fam)
            if fam in SUBSAMPLE_PLAN.get(v, ()) and m is not None:
                d = matched_transitions(
                    ws[i - 1], ws[i], m, nsettings.n_repeats, nsettings.subsample_seed, ws[: i - 1]
                )
                ret.append({"family": fam, **matched_row(ws[i - 1], ws[i], d, m), **since})
    out["a7_participation/retention.csv"] = pd.DataFrame(ret)
    main_periods = sorted(
        (w for (v, f, _), w in windows.items() if v == "main" and f == "period"),
        key=lambda w: w.start_year,
    )
    out["a7_participation/tier_transitions.csv"] = tier_transition_counts(main_periods)
    times["a7"] = time.perf_counter() - t0

    # A13.
    t0 = time.perf_counter()
    o = _occurrences(occ, c).drop_duplicates(["pmid", "unit_id"])
    o = o.merge(c[["pmid", "year", "in_network_series"]], on="pmid", how="left")
    pair_rows, same_rows = [], []
    for v in variants:
        if v not in A13_PLAN:
            continue
        nm = maps[_map_of(v)]
        oo = o
        if v == "s02":
            oo = o.loc[~o["pmid"].isin({int(p) for p in settings.large_record_pmids})]
        upt = unit_pair_table(oo, nm, codes)
        ws = [w for w in wins if w[0] in A13_PLAN[v]]
        pair_rows.append(
            within_between_rows(
                upt, ws, None, nsettings.network_bootstrap_seed, nsettings.n_boot, variant=v
            )
        )
        if v == "main" and strata is not None:
            ws_s = [w for w in wins if w[0] in ("pooled", "period")]
            pair_rows.append(
                within_between_rows(
                    upt, ws_s, strata, nsettings.network_bootstrap_seed, nsettings.n_boot, v
                )
            )
        if v == "main":
            same_rows.append(same_domain_rows(upt, ws, v))
    out["a13_within_between/pairs_by_window.csv"] = pd.concat(pair_rows, ignore_index=True)
    out["a13_within_between/same_domain_by_kind.csv"] = pd.concat(same_rows, ignore_index=True)
    idn = institution_domain_nodes(o, maps["main"], codes)
    ipn, ipp = publication_nodes(occ, idn, c)
    out["a13_within_between/institution_domain_network.csv"] = pd.DataFrame(
        [
            network_row(build_window(ipn, ipp, "period", lab, s, e, variant="main"))
            for fam, lab, s, e in wins
            if fam == "period"
        ]
    )
    if submitted is not None:
        out["a13_within_between/submitted_rebuild_check.json"] = rebuild_check
        sinst = string_institutions(submitted["string_units"], maps["main"])
        out["a13_within_between/submitted_ties.csv"] = submitted_tie_rows(
            graphs, rebuilt, sinst, settings.meeting_abstract_pmids
        )
        if "s07_strings" in variants:
            out["a3_network/submitted_network_by_period.csv"] = submitted_network_rows(
                graphs, submitted["publications"], submitted.get("metrics_table")
            )
    times["a13"] = time.perf_counter() - t0
    times["total"] = time.perf_counter() - t_all
    out["run_times.json"] = {k: round(v, 3) for k, v in times.items()}
    return out
