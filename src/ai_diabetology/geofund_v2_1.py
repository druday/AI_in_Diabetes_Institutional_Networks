"""A9 geography, the non-network parts of A10, and residual missingness by country and by
institution type (plan A9, A10 and L5; build spec docs/revision/ANALYSIS_NETWORK_SPEC.md, section
6; protocol config/analysis_v2_1.yaml, block institution_level, accepted 28 Nov 2026).

The functions are pure: they take tables and return tables. The driver reads and checks the
inputs and writes the outputs once. Nothing here reads a file or the network.

Rules built in (each tested in tests/test_geofund_v2_1.py from the fault that motivated it):

- A unit's country is its L8 country_code where its status is resolved. Ambiguous and none units
  give no country. A publication's countries are the distinct resolved countries of its
  de-duplicated units.
- Whole counting: a publication counts once for each of its countries. Fractional counting: its
  weight 1 is split equally among its distinct countries. The denominator is the publications
  with at least one resolved country, so fractional shares sum to 1.
- A publication with no resolved country is unresolved, with its reason: no_units (no unit in
  the unit table), units_unresolved (units, none resolved) or ambiguous_only (every unit
  ambiguous). Unresolved publications are their own group and are never spread over countries.
- WHO regions come from the submitted name map (geography.WHO_REGION_MAP) reached through
  geography_v2.COUNTRY_NAME. The submitted map writes the Americas "PAHO"; the table writes one
  code, AMRO, and records "PAHO" as the submitted label. 19 codes do not reach a region by name
  and are set by hand (WHO_FIXES). A code with no reviewed region stops the run.
- Counts and shares use the publication series. Collaboration between countries and regions
  (multinational and multi-region shares, pair counts) uses the network series too.
- The four 2016 meeting abstracts stay in the publication-series counts; count tables carry
  their part, and shares are also given without them.
- The leading countries are fixed once on the pooled 2016-2025 window by whole counting, ties
  broken by fractional count, then by code. The US is reported whatever its rank.
- State or province comes from the ROR record's first location, only for ROR units whose record
  country equals the unit's L8 country. Local and unidentified units have none.
- Funding strata are the three L9 labels, verbatim. "no grant recorded in PubMed" is never
  renamed. A publication with US federal and other grants is US federal (L9 rule 5).
- The corresponding-author proxy is the one country of a publication's e-mail-bearing strings.
  Whether a string bears an e-mail is read per string on each publication, never per unit:
  a string with and without its e-mail suffix is one unit. s12 is not run (lean-path cut,
  institution_level.acceptance.s12_corresponding_author); only its coverage is reported.
- Proportions carry a Wilson 95% interval and a percentile bootstrap 95% interval beside it
  (analysis_v2_1.bootstrap_proportion). Fractional shares, means and medians carry a percentile
  bootstrap over publications. Annual trends in a share are a logistic regression on a linear
  year term with a bootstrap interval for the odds ratio per year.
- Random numbers: one numpy Generator per table and window, from
  default_rng([seed, first_year, last_year, table index, ...]); TABLES fixes the index. A
  window's draws never depend on which other windows run.
"""

from __future__ import annotations

import io
import json
import re
import warnings
import zipfile
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Any

import numpy as np
import pandas as pd
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression

from ai_diabetology.analysis_v2_1 import (
    DOMAINS,
    PROCEDURAL,
    UNIT_NOT_SPECIFIED,
    GuardError,
    bootstrap_proportion,
    growth_fit,
    wilson_clipped,
)
from ai_diabetology.geography import WHO_REGION_MAP, _normalize_token
from ai_diabetology.geography_v2 import COUNTRY_NAME, TERRITORY_OF

# --------------------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------------------

WHO_REGIONS: tuple[str, ...] = ("AFRO", "AMRO", "EMRO", "EURO", "SEARO", "WPRO")
SUBMITTED_AMERICAS = "PAHO"  # the submitted map's label for the Americas, recorded as AMRO
WHO_FIXES: dict[str, str] = {
    "CZ": "EURO", "MD": "EURO", "RU": "EURO", "TR": "EURO", "XK": "EURO",
    "LI": "EURO", "KP": "SEARO", "HK": "WPRO", "MO": "WPRO", "TW": "WPRO",
    "GG": "EURO", "GI": "EURO", "JE": "EURO", "GL": "EURO", "RE": "EURO",
    "PR": "AMRO", "CW": "AMRO", "GP": "AMRO", "GU": "WPRO",
}  # fmt: skip
# Why each hand-set code has its region (a9_geography.who_regions): a member state or SAR whose
# English name the submitted map does not hold (hand_fix); not a WHO member state, or a territory
# a regional office covers by location (by_location); a territory that follows its sovereign
# (territory, checked against geography_v2.TERRITORY_OF).
WHO_FIX_BASIS: dict[str, str] = {
    "CZ": "hand_fix", "MD": "hand_fix", "RU": "hand_fix", "TR": "hand_fix", "KP": "hand_fix",
    "HK": "hand_fix", "MO": "hand_fix",
    "XK": "by_location", "LI": "by_location", "TW": "by_location",
    "PR": "by_location", "CW": "by_location", "GP": "by_location", "GU": "by_location",
    "GG": "territory", "GI": "territory", "JE": "territory", "GL": "territory", "RE": "territory",
}  # fmt: skip
REGION_BASES = ("name_map", "name_map_renamed", "hand_fix", "by_location", "territory")

ID_KINDS = ("ror", "local", "none")
L8_STATUSES = ("resolved", "ambiguous", "none")
PUBLICATION_STATUSES = ("resolved", "no_units", "units_unresolved", "ambiguous_only")
UNRESOLVED_REASONS = PUBLICATION_STATUSES[1:]
ADMIN1_BASES = ("ror", "not_recorded", "country_differs")

# One type per unit for the missingness table (a9_geography.missingness_by_group): the record's
# first type in this order, then local ID, then not identifiable.
TYPE_ORDER = (
    "education", "healthcare", "company", "government", "facility", "nonprofit", "archive",
    "other", "funder",
)  # fmt: skip
NO_TYPE = "no type recorded"
LOCAL_TYPE = "local ID"
NONE_TYPE = "not identifiable"

FUNDING_STRATA = ("US federal", "non-US or international", "no grant recorded in PubMed")
US_FEDERAL, NON_US, NO_GRANT = FUNDING_STRATA
FUNDING_DETAILS = {
    "US federal only": US_FEDERAL,
    "US federal and other grants": US_FEDERAL,
    NON_US: NON_US,
    NO_GRANT: NO_GRANT,
}
US_FEDERAL_DETAILS = ("US federal only", "US federal and other grants")
STRATUM_KEY = {label: i for i, label in enumerate(FUNDING_STRATA)}  # a2 seed: fourth key

INSTITUTION_MEASURES = ("partners", "strength")
PUBLICATION_MEASURES = (
    "n_institutions", "n_units", "n_countries", "span", "has_within", "has_between",
)  # fmt: skip

EMAIL_RULES = ("email", "email_intro")
REMOVAL_RULES = (
    "email", "email_intro", "footnote_marker", "grid_tag", "html_entity", "isni_tag",
    "part_connector", "ringgold_tag", "ror_tag",
)  # fmt: skip
PROXY_REASONS = ("one_country", "several", "none_resolved", "no_email")

S12_NOT_RUN = "not run (lean-path cut: institution_level.acceptance.s12_corresponding_author)"

OTHER_COUNTRIES = "other countries"
NO_COUNTRY = "no country"
UNRESOLVED_GROUP = "unresolved"
ALL_GROUP = "all"

# The random-number table index (a8_uncertainty.seeds): fixed; a new table goes at the end. The
# index starts at 1: numpy pads a key shorter than four words with zeros, so a table index 0 would
# give [seed, first, last] the stream of [seed, first, last, 0], and bootstrap_proportion's
# [seed, k, n] could meet it.
TABLES = (
    "country_by_year",
    "who_region_by_window",
    "country_by_window",
    "us_series",
    "multinational_trend",
    "grant_reporting_trend",
    "stratum_measures",
)
TABLE_INDEX = {t: i + 1 for i, t in enumerate(TABLES)}

GEOFUND_SEED = 20261304  # A9 and the A10 shares
NETWORK_SEED = 20261303  # the A10 publication-level bootstraps
N_BOOT = 1000

ROR_ID = re.compile(r"^0[a-z0-9]{6}[0-9]{2}$")
ROR_PREFIX = re.compile(r"^(?:https?://)?(?:www\.)?ror\.org/", re.IGNORECASE)
LOCAL_PREFIX = "LOC-"
ALPHA2 = re.compile(r"^[A-Z]{2}$")

COHORT_NEEDS = ("pmid", "year", "in_publication_series", "in_network_series", "is_meeting_abstract")
COHORT_FLAGS = COHORT_NEEDS[2:]
SERIES = {"publication": "in_publication_series", "network": "in_network_series"}

Window = tuple[str, str, int, int]  # family, label, first_year, last_year
Boot = tuple[int, int]  # (resamples, seed), as analysis_v2_1


# --------------------------------------------------------------------------------------
# Settings from the protocol
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class GeoFundSettings:
    """The values of institution_level this module implements, and each item's status."""

    block_status: str
    accepted: bool
    primary: tuple[int, int]
    series_window: tuple[int, int]
    n_boot: int
    geofund_seed: int
    network_seed: int
    n_leading: int
    always: tuple[str, ...]
    proxy_rules: tuple[str, ...]
    proxy_threshold: float
    s12_runs: bool
    s12_decision: str
    type_order: tuple[str, ...]
    funding_strata: tuple[str, ...]
    institution_measures: tuple[str, ...]
    publication_measures: tuple[str, ...]
    statuses: tuple[tuple[str, str], ...]

    @property
    def status_map(self) -> dict[str, str]:
        return dict(self.statuses)

    @property
    def boot(self) -> Boot:
        return self.n_boot, self.geofund_seed


def _collapse(value: Any) -> str:
    return " ".join(str(value).split())


def _item(block: Mapping[str, Any], *keys: str) -> Any:
    node: Any = block
    path = []
    for k in keys:
        path.append(k)
        if not isinstance(node, Mapping) or k not in node:
            raise GuardError(f"The protocol has no institution_level item {'.'.join(path)}.")
        node = node[k]
    return node


def _need(text: Any, phrase: str, what: str) -> str:
    t = _collapse(text)
    if phrase not in t:
        raise GuardError(f"{what} no longer says {phrase!r}; this module implements only that.")
    return t


def geofund_settings(cfg: Mapping[str, Any]) -> GeoFundSettings:
    """Parse the protocol's institution_level block for A9 and A10, refusing any value this
    module does not implement."""
    il = _item(cfg, "institution_level")
    a9 = _item(il, "a9_geography")
    a10 = _item(il, "a10_funding")
    a8 = _item(il, "a8_uncertainty")
    statuses: list[tuple[str, str]] = []

    def status(prefix: str, block: Mapping[str, Any], key: str) -> None:
        item = _item(block, key)
        text = item.get("status", "") if isinstance(item, Mapping) else ""
        statuses.append((f"{prefix}.{key}", _collapse(text)))

    for key in a9:
        status("a9_geography", a9, key)
    for key in a10:
        status("a10_funding", a10, key)
    for key in ("proportions", "fractional_shares", "means_and_medians", "annual_trend",
                "growth", "multiplicity", "seeds"):  # fmt: skip
        status("a8_uncertainty", a8, key)

    _need(_item(a9, "unit_country", "text"), "where its status is resolved", "a9 unit_country")
    _need(
        _item(a9, "unit_country", "text"),
        "ambiguous and none units give no country",
        "a9 unit_country",
    )
    _need(
        _item(a9, "publication_countries", "recommendation"),
        "the distinct resolved countries of the publication's de-duplicated units",
        "a9 publication_countries",
    )
    _need(_item(a9, "counting", "whole"), "counts once for each of its countries", "a9 counting")
    _need(_item(a9, "counting", "fractional"), "split equally among", "a9 counting")
    den = _collapse(_item(a9, "denominator", "recommendation"))
    if den != "publications with at least one resolved country":
        raise GuardError(f"The A9 denominator {den!r} is not built.")
    _need(_item(a9, "multinational", "recommendation"), "two or more resolved countries", "a9")
    unres = _item(a9, "unresolved", "recommendation")
    _need(unres, "never spread over countries", "a9 unresolved")
    _need(
        unres,
        "no units in the unit table; units but none resolved; ambiguous units only",
        "a9 unresolved",
    )
    who = _collapse(_item(a9, "who_regions", "recommendation"))
    for phrase in ("AMRO", "PAHO", "name_map_renamed", *WHO_FIXES):
        _need(who, phrase, "a9 who_regions")
    adm = _item(a9, "admin1", "recommendation")
    _need(adm, "first location", "a9 admin1")
    _need(adm, "record country equals the unit's L8 country", "a9 admin1")
    lead = _collapse(_item(a9, "leading_countries", "recommendation"))
    m = re.search(
        r"the (\d+) countries with the most publications by whole counting over (\d{4})-(\d{4}) "
        r"in the publication series",
        lead,
    )
    if not m:
        raise GuardError("The leading-countries rule is not the one built (top n, whole, pooled).")
    _need(lead, "ties broken by fractional count, then by code", "a9 leading_countries")
    _need(lead, "the US annual series is reported whatever its rank", "a9 leading_countries")
    primary = tuple(int(v) for v in _item(cfg, "windows", "primary"))
    if (int(m.group(2)), int(m.group(3))) != primary:
        raise GuardError("The leading countries are fixed on a window other than the primary one.")
    us = _collapse(_item(a9, "us_series", "text"))
    mu = re.search(r"(\d{4})-(\d{4}) with (\d{4})-(\d{4}) primary", us)
    if not mu:
        raise GuardError("The US series window is not stated as built.")
    series_window = (int(mu.group(1)), int(mu.group(2)))
    descriptive = tuple(int(v) for v in _item(cfg, "windows", "descriptive"))
    max_year = int(_item(cfg, "cohort", "max_year"))
    if series_window != (descriptive[0], max_year) or (int(mu.group(3)), int(mu.group(4))) != (
        primary
    ):
        raise GuardError("The US series windows differ from the protocol's windows.")
    collab = _item(a9, "collaboration_by_region", "recommendation")
    _need(collab, "two or more WHO regions", "a9 collaboration_by_region")
    _need(collab, "among the leading countries", "a9 collaboration_by_region")
    _need(_item(a9, "country_by_period", "recommendation"), "other countries", "a9")
    _need(_item(a9, "meeting_abstracts_flagged", "recommendation"), "flagged", "a9")
    ca = _item(a9, "corresponding_author")
    _need(ca["proxy"], "string_removals rule email or email_intro", "a9 corresponding_author")
    _need(ca["proxy"], "resolve to exactly one country", "a9 corresponding_author")
    threshold = float(ca["threshold"])
    if not 0 < threshold <= 1:
        raise GuardError(f"The corresponding-author threshold {threshold} is not a share.")
    miss = _item(a9, "missingness_by_group", "recommendation")
    _need(miss, ", ".join(TYPE_ORDER), "a9 missingness_by_group")
    _need(miss, "then local ID, then not identifiable", "a9 missingness_by_group")

    labels = tuple(_item(a10, "strata", "labels"))
    if labels != FUNDING_STRATA:
        raise GuardError(f"The funding labels {labels} are not the three L9 labels verbatim.")
    _need(
        _item(a10, "precedence", "text"),
        "US federal if any of its awards is US federal",
        "a10 precedence",
    )
    _need(_item(a10, "windows", "recommendation"), "pooled 2016-2025 window (main", "a10 windows")
    meas = _item(a10, "medians_beside_means", "measures")
    inst_m = tuple(meas["institution_level"])
    pub_m = tuple(meas["publication_level"])
    if inst_m != INSTITUTION_MEASURES or pub_m != PUBLICATION_MEASURES:
        raise GuardError(f"The A10 measures {inst_m} and {pub_m} are not the ones built.")
    _need(
        _item(a10, "grant_reporting", "text"),
        "any grant recorded in PubMed, by year and by country",
        "a10 grant_reporting",
    )
    _need(
        _item(a10, "grant_reporting", "detail", "recommendation"),
        "publication series; by country with whole counting, for the leading countries",
        "a10 grant_reporting",
    )

    _need(_item(a8, "proportions", "text"), "Wilson 95% with a percentile bootstrap", "a8")
    frac = _need(
        _item(a8, "fractional_shares", "recommendation"),
        "percentile bootstrap over publications",
        "a8 fractional_shares",
    )
    mm = _need(
        _item(a8, "means_and_medians", "recommendation"),
        "percentile bootstrap over publications",
        "a8 means_and_medians",
    )
    _need(mm, "size-matched subsampling intervals", "a8 means_and_medians")
    n_boots = {int(x.replace(",", "")) for x in re.findall(r"([\d,]+) resamples", frac + " " + mm)}
    if len(n_boots) != 1:
        raise GuardError(f"The A8 bootstraps name {sorted(n_boots)} resamples, not one number.")
    trend = _item(a8, "annual_trend", "recommendation")
    _need(trend, "logistic regression of the publication indicator on a linear year term", "a8")
    _need(trend, "(sklearn, no penalty)", "a8 annual_trend")
    _need(_item(a8, "growth", "text"), "log-linear OLS", "a8 growth")
    seeds = _item(a8, "seeds")
    _need(seeds["recommendation"], "default_rng([seed, first_year, last_year, table index])", "a8")
    geofund_seed, network_seed = int(seeds["geofund_bootstrap"]), int(seeds["network_bootstrap"])
    if geofund_seed == network_seed:
        raise GuardError("The geography and network bootstrap seeds must differ.")

    acceptance = _item(il, "acceptance")
    s12 = _collapse(acceptance.get("s12_corresponding_author", ""))
    if not s12.startswith("cut"):
        raise GuardError("s12 is not built: only the cut (coverage reported, s12 not run) is.")
    return GeoFundSettings(
        block_status=_collapse(il.get("status", "")),
        accepted=bool(_collapse(il.get("accepted_by", ""))),
        primary=(primary[0], primary[1]),
        series_window=series_window,
        n_boot=n_boots.pop(),
        geofund_seed=geofund_seed,
        network_seed=network_seed,
        n_leading=int(m.group(1)),
        always=("US",),
        proxy_rules=EMAIL_RULES,
        proxy_threshold=threshold,
        s12_runs=False,
        s12_decision=s12,
        type_order=TYPE_ORDER,
        funding_strata=FUNDING_STRATA,
        institution_measures=inst_m,
        publication_measures=pub_m,
        statuses=tuple(statuses),
    )


# --------------------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------------------


def table_rng(seed: int, table: str, first_year: int, last_year: int, *extra: int):
    """The stream of one table and window: default_rng([seed, first, last, table index, ...])."""
    if table not in TABLES:
        raise GuardError(f"Unknown random-number table {table!r}.")
    key = [int(seed), int(first_year), int(last_year), TABLE_INDEX[table], *map(int, extra)]
    return np.random.default_rng(key)


def _share(k: float, n: int) -> float:
    return float(k) / n if n else float("nan")


def _prop(k: int, n: int, name: str, boot: Boot | None) -> dict[str, Any]:
    """A share with its Wilson 95% interval and, when boot is given, the bootstrap one beside."""
    lo, hi = wilson_clipped(int(k), int(n))
    out = {name: _share(k, n), f"{name}_lo": lo, f"{name}_hi": hi}
    if boot is not None:
        b_lo, b_hi = bootstrap_proportion(int(k), int(n), boot)
        out |= {f"{name}_boot_lo": b_lo, f"{name}_boot_hi": b_hi}
    return out


def _int_column(s: pd.Series, what: str) -> pd.Series:
    v = pd.to_numeric(s, errors="coerce")
    if v.isna().any() or (v != v.round()).any():
        raise GuardError(f"The {what} column has a value that is not an integer.")
    return v.astype("int64")


def _require(df: pd.DataFrame, cols: Iterable[str], what: str) -> None:
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise GuardError(f"The {what} lacks the columns {missing}.")


def _covered(ids: pd.Series, index: Iterable[str], what: str) -> None:
    known = set(index)
    absent = sorted(set(ids) - known)
    if absent:
        raise GuardError(f"{len(absent)} units have no row in the {what}, e.g. {absent[:5]}.")


def _years(window: tuple[int, int]) -> list[int]:
    return list(range(int(window[0]), int(window[1]) + 1))


def _label(window: tuple[int, int]) -> str:
    return f"{window[0]}-{window[1]}"


def _windows(windows: Iterable[Sequence[Any]]) -> list[Window]:
    """Windows as (family, label, first_year, last_year); a 3-tuple has family 'window'."""
    out: list[Window] = []
    for w in windows:
        if len(w) == 3:
            fam, (label, lo, hi) = "window", w
        elif len(w) == 4:
            fam, label, lo, hi = w
        else:
            raise GuardError(f"A window is (family, label, first, last), not {w!r}.")
        lo, hi = int(lo), int(hi)
        if hi < lo:
            raise GuardError(f"The window {label!r} ends before it starts.")
        out.append((str(fam), str(label), lo, hi))
    keys = [(f, lab) for f, lab, _, _ in out]
    if len(set(keys)) != len(keys):
        raise GuardError("Two windows share a family and a label.")
    return out


def window_list(
    periods: pd.DataFrame, primary: tuple[int, int] = (2016, 2025), years: bool = False
) -> list[Window]:
    """The five periods (family period), the pooled primary window (pooled) and, when asked,
    each year of the primary window (year)."""
    _require(periods, ("period", "start_year", "end_year"), "periods table")
    out: list[Window] = []
    for r in periods.itertuples(index=False):
        lo, hi = int(r.start_year), int(r.end_year)
        if lo < primary[0] or hi > primary[1]:
            raise GuardError(f"The period {r.period} lies outside the primary window.")
        out.append(("period", str(r.period), lo, hi))
    out.append(("pooled", _label(primary), int(primary[0]), int(primary[1])))
    if years:
        out += [("year", str(y), y, y) for y in _years(primary)]
    return _windows(out)


def _short_id(value: Any) -> str:
    """The bare ROR ID from any accepted form; "" when it is not one (as ror.short_id)."""
    if not isinstance(value, str):
        return ""
    s = ROR_PREFIX.sub("", value.strip()).strip("/").lower()
    return s if ROR_ID.match(s) else ""


# --------------------------------------------------------------------------------------
# Input checks
# --------------------------------------------------------------------------------------


def _cohort(cohort: pd.DataFrame) -> pd.DataFrame:
    """The cohort's pmid, year and series flags, typed; one row per PMID."""
    _require(cohort, COHORT_NEEDS, "cohort table")
    c = cohort[list(COHORT_NEEDS)].copy()
    c["pmid"] = _int_column(c["pmid"], "cohort pmid")
    if c["pmid"].duplicated().any():
        raise GuardError("The cohort table lists a PMID more than once.")
    c["year"] = _int_column(c["year"], "cohort year")
    for col in COHORT_FLAGS:
        if c[col].isna().any() or not set(c[col].unique()) <= {True, False}:
            raise GuardError(f"The cohort column {col!r} is not true or false on every row.")
        c[col] = c[col].astype(bool)
    if (c["in_network_series"] & ~c["in_publication_series"]).any():
        raise GuardError("The cohort table puts papers in the network series only.")
    return c.sort_values("pmid").reset_index(drop=True)


def _occurrences(occ: pd.DataFrame, cohort_pmids: Iterable[int] | None = None) -> pd.DataFrame:
    """Occurrences with an int64 pmid (unit_occurrences stores it as text) and text unit IDs."""
    _require(occ, ("pmid", "unit_id"), "occurrence table")
    extra = ("string_id", "year", "in_network_series")
    keep = ["pmid", "unit_id"] + [c for c in extra if c in occ.columns]
    o = occ[keep].copy()
    o["pmid"] = _int_column(o["pmid"], "occurrence pmid")
    if o["unit_id"].isna().any():
        raise GuardError("The occurrence table has rows with no unit_id.")
    o["unit_id"] = o["unit_id"].astype(str)
    if cohort_pmids is not None:
        outside = ~o["pmid"].isin(set(cohort_pmids))
        if outside.any():
            pmids = sorted(o.loc[outside, "pmid"].unique().tolist())
            raise GuardError(
                f"{len(pmids)} occurrence PMIDs are not in the cohort, e.g. {pmids[:5]}."
            )
    return o.reset_index(drop=True)


def _unit_country(unit_country: pd.DataFrame) -> pd.DataFrame:
    """The L8 table indexed by unit_id: status and country (the code where resolved, else NA)."""
    _require(unit_country, ("unit_id", "country_code", "status"), "country table (L8)")
    u = unit_country[["unit_id", "country_code", "status"]].copy()
    if u["unit_id"].isna().any():
        raise GuardError("The country table has rows with no unit_id.")
    u["unit_id"] = u["unit_id"].astype(str)
    if u["unit_id"].duplicated().any():
        raise GuardError("The country table lists a unit more than once.")
    bad = sorted(set(u["status"].astype(str)) - set(L8_STATUSES))
    if bad:
        raise GuardError(f"The country table has statuses {bad}; only {L8_STATUSES} are known.")
    res = u["status"].eq("resolved")
    code = u["country_code"].astype("string").str.strip()
    ok = code.fillna("").str.fullmatch(ALPHA2.pattern)
    if (res & ~ok).any():
        raise GuardError("A resolved unit has no ISO alpha-2 country code.")
    u["country"] = code.where(res, pd.NA)
    return u.set_index("unit_id")[["status", "country"]]


def _institutions(institutions: pd.DataFrame) -> pd.DataFrame:
    """The L3 table's unit_id, id_kind and institution_id, checked: one row per unit, text IDs,
    bare ROR IDs, local IDs starting LOC-, an ID exactly when id_kind is ror or local."""
    _require(institutions, ("unit_id", "institution_id", "id_kind"), "institution table (L3)")
    t = institutions[["unit_id", "institution_id", "id_kind"]].copy()
    if t["unit_id"].isna().any():
        raise GuardError("The institution table has rows with no unit_id.")
    t["unit_id"] = t["unit_id"].astype(str)
    if t["unit_id"].duplicated().any():
        raise GuardError("The institution table lists a unit more than once.")
    ids = t["institution_id"]
    not_text = sorted({repr(v) for v in ids[ids.notna()] if not isinstance(v, str)})
    if not_text:
        raise GuardError(f"Institution ids must be text; the table has {not_text[:5]}.")
    inst = ids.astype("string").str.strip()
    t["institution_id"] = inst.where(inst.fillna("").ne(""), pd.NA)
    bad = sorted(set(t["id_kind"].astype(str)) - set(ID_KINDS))
    if bad:
        raise GuardError(f"The institution table has id_kind {bad}; only {ID_KINDS} are known.")
    has = t["institution_id"].notna()
    if (t["id_kind"].eq("none") & has).any():
        raise GuardError("A unit with id_kind none carries an institution ID.")
    if (t["id_kind"].isin(["ror", "local"]) & ~has).any():
        raise GuardError("A unit with id_kind ror or local has no institution ID.")
    ror = t["id_kind"].eq("ror")
    if (~t.loc[ror, "institution_id"].str.fullmatch(ROR_ID.pattern)).any():
        raise GuardError("A ROR institution ID is not a bare ROR ID.")
    if (~t.loc[t["id_kind"].eq("local"), "institution_id"].str.startswith(LOCAL_PREFIX)).any():
        raise GuardError(f"A local institution ID does not start with {LOCAL_PREFIX}.")
    return t.reset_index(drop=True)


DUMP_COLUMNS = (
    "ror_id", "status", "types", "country_code", "admin1_code", "admin1_name", "n_locations",
)  # fmt: skip


def _dump_frame(dump: pd.DataFrame) -> pd.DataFrame:
    _require(dump, DUMP_COLUMNS, "ROR dump table (read_dump)")
    d = dump[list(DUMP_COLUMNS)].copy()
    if d["ror_id"].duplicated().any():
        raise GuardError("The ROR dump lists a record more than once.")
    for col in ("types", "country_code", "admin1_code", "admin1_name"):
        d[col] = d[col].fillna("").astype(str)
    return d.set_index("ror_id")


# --------------------------------------------------------------------------------------
# WHO regions
# --------------------------------------------------------------------------------------


def _region_row(alpha2: str) -> dict[str, Any]:
    code = str(alpha2).strip()
    if code not in COUNTRY_NAME:
        raise GuardError(f"{code!r} is not a country code the L8 tables know.")
    name = COUNTRY_NAME[code]
    label = WHO_REGION_MAP.get(_normalize_token(name))
    if code in WHO_FIXES:
        if label is not None:
            raise GuardError(f"{code} reaches {label} by name and is also set by hand.")
        region, basis = WHO_FIXES[code], WHO_FIX_BASIS[code]
        if basis == "territory":
            sovereign = TERRITORY_OF.get(code)
            if sovereign is None or _region_row(sovereign)["who_region"] != region:
                raise GuardError(f"{code} is set to follow its sovereign, but its region differs.")
    elif label is None:
        raise GuardError(
            f"{code} ({name}) reaches no WHO region by name and is not in the reviewed table."
        )
    elif label == SUBMITTED_AMERICAS:
        region, basis = "AMRO", "name_map_renamed"
    else:
        region, basis = label, "name_map"
    if region not in WHO_REGIONS:
        raise GuardError(f"{code} maps to {region!r}, which is not a WHO region.")
    return {
        "alpha2": code,
        "name": name,
        "who_region": region,
        "basis": basis,
        "submitted_label": label or "",
        "sovereign": TERRITORY_OF.get(code, ""),
    }


def who_region(alpha2: str) -> str:
    """The WHO region of an ISO alpha-2 code; a code with no reviewed region is refused."""
    return _region_row(alpha2)["who_region"]


def who_region_table(codes: Iterable[str]) -> pd.DataFrame:
    """The reviewed alpha-2 to WHO region table for the codes given (who_region_map.csv)."""
    uniq = sorted({str(c).strip() for c in codes if isinstance(c, str) and c.strip()})
    cols = ["alpha2", "name", "who_region", "basis", "submitted_label", "sovereign"]
    return pd.DataFrame([_region_row(c) for c in uniq], columns=cols)


# --------------------------------------------------------------------------------------
# The ROR dump: types and states or provinces
# --------------------------------------------------------------------------------------


def read_dump(zip_bytes: bytes) -> pd.DataFrame:
    """The ROR dump's records (the one JSON file in the zip): ror_id, status, types (sorted,
    "|"-joined), the first location's country and subdivision, and the number of locations."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        names = [n for n in z.namelist() if n.endswith(".json")]
        if len(names) != 1:
            raise GuardError(f"The dump zip holds {len(names)} JSON files, not one.")
        records = json.loads(z.read(names[0]))
    rows = []
    for r in records:
        rid = _short_id(r.get("id"))
        if not rid:
            raise GuardError(f"A dump record has no ROR ID: {r.get('id')!r}.")
        locations = r.get("locations") or []
        geo = (locations[0].get("geonames_details") or {}) if locations else {}
        rows.append(
            {
                "ror_id": rid,
                "status": r.get("status") or "",
                "types": "|".join(sorted(r.get("types") or [])),
                "country_code": geo.get("country_code") or "",
                "admin1_code": geo.get("country_subdivision_code") or "",
                "admin1_name": geo.get("country_subdivision_name") or "",
                "n_locations": len(locations),
            }
        )
    d = pd.DataFrame(rows, columns=list(DUMP_COLUMNS))
    if d["ror_id"].duplicated().any():
        raise GuardError("The ROR dump lists a record more than once.")
    return d


def _primary_type(types: frozenset[str]) -> str:
    unknown = sorted(types - set(TYPE_ORDER))
    if unknown:
        raise GuardError(f"ROR types {unknown} are not in the fixed type order.")
    return next((t for t in TYPE_ORDER if t in types), NO_TYPE)


def unit_types(institutions: pd.DataFrame, dump: pd.DataFrame) -> pd.DataFrame:
    """Each unit's ROR types ("" for local and none), whether its record is healthcare and not
    education (s05), and its one type for the missingness table."""
    t = _institutions(institutions)
    d = _dump_frame(dump)
    ror = t["id_kind"].eq("ror")
    absent = sorted(set(t.loc[ror, "institution_id"]) - set(d.index))
    if absent:
        raise GuardError(f"{len(absent)} ROR IDs are not in the dump, e.g. {absent[:5]}.")
    types = t["institution_id"].map(d["types"]).where(ror, "").fillna("").astype(str)
    sets = types.map(lambda s: frozenset(x for x in s.split("|") if x))
    primary = sets.map(_primary_type).where(ror, "")
    primary = primary.mask(t["id_kind"].eq("local"), LOCAL_TYPE)
    primary = primary.mask(t["id_kind"].eq("none"), NONE_TYPE)
    return pd.DataFrame(
        {
            "unit_id": t["unit_id"],
            "id_kind": t["id_kind"],
            "institution_id": t["institution_id"],
            "types": types,
            "healthcare_not_education": ror
            & sets.map(lambda s: "healthcare" in s and "education" not in s).astype(bool),
            "primary_type": primary,
        }
    )


def unit_admin1(
    institutions: pd.DataFrame, dump: pd.DataFrame, unit_country: pd.DataFrame
) -> pd.DataFrame:
    """Each unit's state or province from its ROR record's first location, kept only when the
    record's country equals the unit's L8 country. basis: ror, not_recorded (local, unidentified,
    or a record with no subdivision) or country_differs (the record's country is not the unit's,
    or the unit has no resolved country); detail says which."""
    t = _institutions(institutions)
    d = _dump_frame(dump)
    uc = _unit_country(unit_country)
    _covered(t["unit_id"], uc.index, "country table (L8)")
    ror = t["id_kind"].eq("ror")
    absent = sorted(set(t.loc[ror, "institution_id"]) - set(d.index))
    if absent:
        raise GuardError(f"{len(absent)} ROR IDs are not in the dump, e.g. {absent[:5]}.")
    country = t["unit_id"].map(uc["country"])
    rec = d.reindex(t["institution_id"].where(ror).fillna("")).reset_index(drop=True)
    rec_country = rec["country_code"].fillna("").where(ror.to_numpy(), "")
    code = rec["admin1_code"].fillna("").where(ror.to_numpy(), "")
    name = rec["admin1_name"].fillna("").where(ror.to_numpy(), "")
    same = ror & country.notna() & rec_country.eq(country.fillna("")).to_numpy()
    detail = np.select(
        [
            t["id_kind"].eq("local"),
            t["id_kind"].eq("none"),
            ror & country.isna(),
            ror & ~same,
            same & (code == ""),
        ],
        [
            "local_id",
            "not_identifiable",
            "unit_country_not_resolved",
            "record_country_differs",
            "no_subdivision_in_record",
        ],  # fmt: skip
        "ror",
    )
    basis = np.select(
        [pd.Series(detail).isin(["local_id", "not_identifiable", "no_subdivision_in_record"]),
         pd.Series(detail).isin(["unit_country_not_resolved", "record_country_differs"])],
        ["not_recorded", "country_differs"],
        "ror",
    )  # fmt: skip
    keep = basis == "ror"
    return pd.DataFrame(
        {
            "unit_id": t["unit_id"],
            "id_kind": t["id_kind"],
            "country_code": country.astype("string"),
            "admin1_code": np.where(keep, code, ""),
            "admin1_name": np.where(keep, name, ""),
            "basis": basis,
            "detail": detail,
        }
    )


# --------------------------------------------------------------------------------------
# Publication countries
# --------------------------------------------------------------------------------------


def publication_countries(
    occ: pd.DataFrame, unit_country: pd.DataFrame, cohort: pd.DataFrame
) -> pd.DataFrame:
    """One row per publication-series publication: its distinct resolved countries and WHO
    regions, and status resolved, no_units, units_unresolved or ambiguous_only."""
    c = _cohort(cohort)
    o = _occurrences(occ, c["pmid"]).drop_duplicates(["pmid", "unit_id"])
    uc = _unit_country(unit_country)
    _covered(o["unit_id"], uc.index, "country table (L8)")
    wt = who_region_table(uc["country"].dropna())
    rmap = dict(zip(wt["alpha2"], wt["who_region"], strict=True))
    o = o.join(uc, on="unit_id")
    n_units = o.groupby("pmid")["unit_id"].size()
    n_amb = o["status"].eq("ambiguous").groupby(o["pmid"]).sum()
    res = o.loc[o["country"].notna()]
    countries = res.groupby("pmid")["country"].agg(lambda s: tuple(sorted(set(s))))
    p = c.loc[c["in_publication_series"]].copy()
    p["n_units"] = p["pmid"].map(n_units).fillna(0).astype("int64")
    p["n_ambiguous_units"] = p["pmid"].map(n_amb).fillna(0).astype("int64")
    p["countries"] = [t if isinstance(t, tuple) else () for t in p["pmid"].map(countries)]
    p["n_countries"] = p["countries"].map(len).astype("int64")
    p["regions"] = [tuple(sorted({rmap[x] for x in t})) for t in p["countries"]]
    p["n_regions"] = p["regions"].map(len).astype("int64")
    p["status"] = np.select(
        [p["n_countries"] > 0, p["n_units"] == 0, p["n_ambiguous_units"] == p["n_units"]],
        ["resolved", "no_units", "ambiguous_only"],
        "units_unresolved",
    )
    return p.reset_index(drop=True)


def _series(pc: pd.DataFrame, series: str, window: tuple[int, int] | None = None) -> pd.DataFrame:
    if series not in SERIES:
        raise GuardError(f"Unknown series {series!r}.")
    p = pc.loc[pc[SERIES[series]]]
    if window is not None:
        p = p.loc[p["year"].between(*window)]
    return p


def _explode(p: pd.DataFrame) -> pd.DataFrame:
    """One row per (publication, country) of resolved publications, with the fractional weight
    1 / n_countries and the country's WHO region."""
    r = p.loc[p["n_countries"] > 0, ["pmid", "year", "countries", "n_countries"]]
    e = r.explode("countries").rename(columns={"countries": "country"})
    e["weight"] = 1.0 / e["n_countries"]
    regions = {c: who_region(c) for c in e["country"].unique()}
    e["region"] = e["country"].map(regions)
    return e.reset_index(drop=True)


def _boot_means(w: np.ndarray, n_boot: int, rng: np.random.Generator) -> np.ndarray:
    """Bootstrap means of the rows of w (publications x keys): each resample draws n
    publications with replacement (as multinomial counts). Returns n_boot x keys."""
    n = w.shape[0]
    out = np.empty((n_boot, w.shape[1]))
    p = np.full(n, 1.0 / n)
    chunk = max(1, min(n_boot, 2_000_000 // max(n, 1)))
    for s in range(0, n_boot, chunk):
        m = min(chunk, n_boot - s)
        out[s : s + m] = rng.multinomial(n, p, size=m) @ w / n
    return out


def _share_rows(
    den: pd.DataFrame,
    ex: pd.DataFrame,
    key: str,
    keys: Sequence[str],
    boot: Boot,
    rng: np.random.Generator | None,
) -> list[dict[str, Any]]:
    """Whole and fractional counts and shares of each key among the denominator publications,
    with the meeting abstracts' part. ex: (pmid, key, weight) rows of those publications."""
    den = den.sort_values("pmid")
    n = len(den)
    ma = set(den.loc[den["is_meeting_abstract"], "pmid"])
    pair = (
        ex.loc[ex["pmid"].isin(set(den["pmid"]))]
        .groupby(["pmid", key], as_index=False)["weight"]
        .sum()
    )
    whole = pair.groupby(key).size()
    frac = pair.groupby(key)["weight"].sum()
    is_ma = pair["pmid"].isin(ma)
    whole_ma = pair.loc[is_ma].groupby(key).size()
    frac_ma = pair.loc[is_ma].groupby(key)["weight"].sum()
    f_lo = f_hi = np.full(len(keys), np.nan)
    if rng is not None and n:
        w = (
            pair.pivot(index="pmid", columns=key, values="weight")
            .reindex(index=den["pmid"], columns=list(keys))
            .fillna(0.0)
            .to_numpy(dtype=float)
        )
        f_lo, f_hi = np.percentile(_boot_means(w, boot[0], rng), [2.5, 97.5], axis=0)
    n_ma = len(ma)
    rows = []
    for j, k in enumerate(keys):
        wk, fk = int(whole.get(k, 0)), float(frac.get(k, 0.0))
        wm, fm = int(whole_ma.get(k, 0)), float(frac_ma.get(k, 0.0))
        rows.append(
            {
                key: k,
                "n_resolved": n,
                "whole": wk,
                "fractional": fk,
                **_prop(wk, n, "share_whole", boot),
                "share_fractional": _share(fk, n),
                "share_fractional_boot_lo": float(f_lo[j]),
                "share_fractional_boot_hi": float(f_hi[j]),
                "n_resolved_meeting_abstracts": n_ma,
                "whole_meeting_abstracts": wm,
                "fractional_meeting_abstracts": fm,
                "share_whole_without_meeting_abstracts": _share(wk - wm, n - n_ma),
                "share_fractional_without_meeting_abstracts": _share(fk - fm, n - n_ma),
            }
        )
    return rows


# --------------------------------------------------------------------------------------
# A9 tables
# --------------------------------------------------------------------------------------


def country_status_by_year(pc: pd.DataFrame, window: tuple[int, int]) -> pd.DataFrame:
    """Publications by year and series, split by country status."""
    rows = []
    for series in SERIES:
        p = _series(pc, series, window)
        for y in _years(window):
            g = p.loc[p["year"] == y]
            n = len(g)
            row = {"year": y, "series": series, "n_publications": n}
            for s in PUBLICATION_STATUSES:
                row[f"n_{s}"] = int(g["status"].eq(s).sum())
            for s in PUBLICATION_STATUSES:
                row[f"share_{s}"] = _share(row[f"n_{s}"], n)
            row["n_meeting_abstracts"] = int(g["is_meeting_abstract"].sum())
            rows.append(row)
    return pd.DataFrame(rows)


def unresolved_by_year(
    pc: pd.DataFrame, window: tuple[int, int], boot: Boot | None = None
) -> pd.DataFrame:
    """Publication-series publications with no resolved country, by year and reason."""
    p = _series(pc, "publication", window)
    rows = []
    for y in _years(window):
        g = p.loc[p["year"] == y]
        unres = g["status"].ne("resolved")
        k = int(unres.sum())
        row = {"year": y, "n_publication_series": len(g), "n_unresolved": k}
        for s in UNRESOLVED_REASONS:
            row[f"n_{s}"] = int(g["status"].eq(s).sum())
        row |= _prop(k, len(g), "share_unresolved", boot)
        row["n_unresolved_meeting_abstracts"] = int((unres & g["is_meeting_abstract"]).sum())
        rows.append(row)
    return pd.DataFrame(rows)


def country_by_year(
    pc: pd.DataFrame,
    window: tuple[int, int],
    seed: int = GEOFUND_SEED,
    n_boot: int = N_BOOT,
) -> pd.DataFrame:
    """Each country's whole and fractional count and share of the year's resolved
    publication-series publications, for every country seen in the window."""
    p = _series(pc, "publication", window)
    den_all = p.loc[p["status"].eq("resolved")]
    ex = _explode(den_all)
    keys = sorted(ex["country"].unique())
    rows = []
    for y in _years(window):
        rng = table_rng(seed, "country_by_year", y, y)
        den = den_all.loc[den_all["year"] == y]
        for r in _share_rows(den, ex.loc[ex["year"] == y], "country", keys, (n_boot, seed), rng):
            rows.append({"year": y, **r})
    df = pd.DataFrame(rows).rename(columns={"country": "country_code"})
    if df.empty:
        return df
    df.insert(2, "who_region", df["country_code"].map(who_region))
    return df


def multinational_by_year(
    pc: pd.DataFrame,
    window: tuple[int, int],
    seed: int = GEOFUND_SEED,
    n_boot: int = N_BOOT,
) -> pd.DataFrame:
    """Resolved publications with two or more countries (and two or more WHO regions), by year,
    on the network series (the collaboration measure) and the publication series beside it."""
    boot = (n_boot, seed)
    rows = []
    for series in ("network", "publication"):
        p = _series(pc, series, window)
        p = p.loc[p["status"].eq("resolved")]
        for y in _years(window):
            g = p.loc[p["year"] == y]
            n = len(g)
            multi = g["n_countries"] >= 2
            k, kr = int(multi.sum()), int((g["n_regions"] >= 2).sum())
            rows.append(
                {
                    "year": y,
                    "series": series,
                    "n_resolved": n,
                    "n_multinational": k,
                    **_prop(k, n, "share_multinational", boot),
                    "n_multiregion": kr,
                    **_prop(kr, n, "share_multiregion", boot),
                    "n_resolved_meeting_abstracts": int(g["is_meeting_abstract"].sum()),
                    "n_multinational_meeting_abstracts": int(
                        (multi & g["is_meeting_abstract"]).sum()
                    ),
                }
            )
    return pd.DataFrame(rows)


def region_by_window(
    pc: pd.DataFrame,
    windows: Iterable[Sequence[Any]],
    seed: int = GEOFUND_SEED,
    n_boot: int = N_BOOT,
) -> pd.DataFrame:
    """WHO region whole and fractional counts and shares of the resolved publication-series
    publications per window, and the unresolved publications as their own group (their share is
    of all publication-series publications in the window)."""
    p = _series(pc, "publication")
    ex = _explode(p.loc[p["status"].eq("resolved")])[["pmid", "year", "region", "weight"]]
    boot = (n_boot, seed)
    rows = []
    for fam, label, lo, hi in _windows(windows):
        pw = p.loc[p["year"].between(lo, hi)]
        den = pw.loc[pw["status"].eq("resolved")]
        head = {"family": fam, "window": label, "start_year": lo, "end_year": hi}
        rng = table_rng(seed, "who_region_by_window", lo, hi)
        exw = ex.loc[ex["year"].between(lo, hi)]
        for r in _share_rows(den, exw, "region", WHO_REGIONS, boot, rng):
            rows.append({**head, "denominator": "resolved", "n_publication_series": len(pw), **r})
        unres = pw["status"].ne("resolved")
        k = int(unres.sum())
        rows.append(
            {
                **head,
                "denominator": "publication_series",
                "n_publication_series": len(pw),
                "region": UNRESOLVED_GROUP,
                "n_resolved": len(den),
                "whole": k,
                **_prop(k, len(pw), "share_whole", boot),
                "whole_meeting_abstracts": int((unres & pw["is_meeting_abstract"]).sum()),
            }
        )
    return pd.DataFrame(rows)


def _grouped(ex: pd.DataFrame, reported: Sequence[str]) -> pd.DataFrame:
    keep = set(reported)
    return ex.assign(group=ex["country"].where(ex["country"].isin(keep), OTHER_COUNTRIES))


def country_by_window(
    pc: pd.DataFrame,
    windows: Iterable[Sequence[Any]],
    reported: Sequence[str],
    seed: int = GEOFUND_SEED,
    n_boot: int = N_BOOT,
) -> pd.DataFrame:
    """The reported countries' whole and fractional shares per window, the rest grouped as
    "other countries" (the submitted Fig. 4b; a9_geography.country_by_period)."""
    p = _series(pc, "publication")
    ex = _grouped(_explode(p.loc[p["status"].eq("resolved")]), reported)
    keys = [*reported, OTHER_COUNTRIES]
    rows = []
    for fam, label, lo, hi in _windows(windows):
        den = p.loc[p["year"].between(lo, hi) & p["status"].eq("resolved")]
        rng = table_rng(seed, "country_by_window", lo, hi)
        exw = ex.loc[ex["year"].between(lo, hi), ["pmid", "group", "weight"]]
        for r in _share_rows(den, exw, "group", keys, (n_boot, seed), rng):
            r["country_code"] = r.pop("group")
            rows.append({"family": fam, "window": label, "start_year": lo, "end_year": hi, **r})
    return pd.DataFrame(rows)


def multiregion_by_window(
    pc: pd.DataFrame,
    windows: Iterable[Sequence[Any]],
    seed: int = GEOFUND_SEED,
    n_boot: int = N_BOOT,
) -> pd.DataFrame:
    """Per window, the share of resolved network-series publications spanning two or more
    countries and two or more WHO regions."""
    p = _series(pc, "network")
    p = p.loc[p["status"].eq("resolved")]
    boot = (n_boot, seed)
    rows = []
    for fam, label, lo, hi in _windows(windows):
        g = p.loc[p["year"].between(lo, hi)]
        n = len(g)
        k, kr = int((g["n_countries"] >= 2).sum()), int((g["n_regions"] >= 2).sum())
        rows.append(
            {
                "family": fam,
                "window": label,
                "start_year": lo,
                "end_year": hi,
                "series": "network",
                "n_resolved": n,
                "n_multinational": k,
                **_prop(k, n, "share_multinational", boot),
                "n_multiregion": kr,
                **_prop(kr, n, "share_multiregion", boot),
            }
        )
    return pd.DataFrame(rows)


def pairs_by_window(
    pc: pd.DataFrame,
    windows: Iterable[Sequence[Any]],
    level: str,
    keep: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Publications on each unordered pair of distinct regions (level region) or countries
    (level country, only among keep when given), resolved network-series publications."""
    col = {"region": "regions", "country": "countries"}.get(level)
    if col is None:
        raise GuardError(f"Unknown pair level {level!r}; region or country.")
    keep_set = None if keep is None else set(keep)
    p = _series(pc, "network")
    p = p.loc[p["status"].eq("resolved")]
    rows = []
    for fam, label, lo, hi in _windows(windows):
        g = p.loc[p["year"].between(lo, hi)]
        counter: Counter[tuple[str, str]] = Counter()
        for items in g[col]:
            xs = sorted(x for x in items if keep_set is None or x in keep_set)
            counter.update(combinations(xs, 2))
        for (a, b), n in sorted(counter.items()):
            rows.append(
                {
                    "family": fam,
                    "window": label,
                    "start_year": lo,
                    "end_year": hi,
                    "a": a,
                    "b": b,
                    "n_publications": n,
                    "n_resolved": len(g),
                }
            )
    cols = ["family", "window", "start_year", "end_year", "a", "b", "n_publications", "n_resolved"]
    return pd.DataFrame(rows, columns=cols)


def leading_countries(
    pc: pd.DataFrame,
    window: tuple[int, int] = (2016, 2025),
    n: int = 10,
    always: Iterable[str] = ("US",),
) -> dict[str, Any]:
    """The n countries with the most publication-series publications by whole counting over the
    window, fixed once; ties broken by fractional count, then by code. Codes in always are
    reported whatever their rank."""
    p = _series(pc, "publication", window)
    p = p.loc[p["status"].eq("resolved")]
    ex = _explode(p)
    whole = ex.groupby("country").size()
    frac = ex.groupby("country")["weight"].sum()
    order = sorted(whole.index, key=lambda c: (-int(whole[c]), -round(float(frac[c]), 9), c))
    ranks = {c: i + 1 for i, c in enumerate(order)}
    top = order[:n]
    always = [str(a) for a in always]
    reported = top + [a for a in always if a not in top]
    return {
        "rule": (
            f"the {n} countries with the most publications by whole counting over "
            f"{_label(window)} in the publication series, fixed once; ties broken by fractional "
            "count, then by code; " + ", ".join(always) + " reported whatever the rank"
        ),
        "window": _label(window),
        "series": "publication",
        "n": n,
        "n_resolved": len(p),
        "list": top,
        "always": always,
        "reported": reported,
        "ranks": {c: ranks.get(c) for c in [*order, *[a for a in always if a not in ranks]]},
        "whole": {c: int(whole.get(c, 0)) for c in order},
        "fractional": {c: float(frac.get(c, 0.0)) for c in order},
    }


def us_series(
    pc: pd.DataFrame,
    window: tuple[int, int],
    growth_window: tuple[int, int] = (2016, 2025),
    seed: int = GEOFUND_SEED,
    n_boot: int = N_BOOT,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The annual US series (whole, fractional beside) and its log-linear growth rate with a
    t-based 95% CI (analysis_v2_1.growth_fit) on growth_window."""
    p = _series(pc, "publication", window)
    den_all = p.loc[p["status"].eq("resolved")]
    ex = _explode(den_all)
    ex = ex.loc[ex["country"].eq("US")]
    rows = []
    for y in _years(window):
        rng = table_rng(seed, "us_series", y, y)
        den = den_all.loc[den_all["year"] == y]
        (r,) = _share_rows(den, ex.loc[ex["year"] == y], "country", ["US"], (n_boot, seed), rng)
        r.pop("country")
        rows.append({"year": y, "country_code": "US", **r})
    df = pd.DataFrame(rows)
    growth: dict[str, Any] = {"country": "US", "series": "publication"}
    for basis in ("whole", "fractional"):
        try:
            growth[basis] = growth_fit(df.set_index("year")[basis], growth_window)
        except ValueError as exc:
            growth[basis] = {
                "window": _label(growth_window),
                "estimable": False,
                "reason": str(exc),
            }
    return df, growth


def admin1_tables(
    occ: pd.DataFrame,
    admin1: pd.DataFrame,
    pc: pd.DataFrame,
    leading: Sequence[str],
    windows: Iterable[Sequence[Any]],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """States or provinces of the reported countries per window (whole counting over the
    country's publications) and their coverage: the share of the country's publications with at
    least one unit of that country carrying a state or province."""
    need = ("unit_id", "id_kind", "country_code", "admin1_code", "admin1_name", "basis")
    _require(admin1, need, "admin1 table")
    o = _occurrences(occ).drop_duplicates(["pmid", "unit_id"])[["pmid", "unit_id"]]
    a = admin1.set_index(admin1["unit_id"].astype(str))
    _covered(o["unit_id"], a.index, "admin1 table")
    o = o.join(a.drop(columns="unit_id"), on="unit_id")
    o["country_code"] = o["country_code"].astype("string")
    p = _series(pc, "publication")
    by_rows, cov_rows = [], []
    for fam, label, lo, hi in _windows(windows):
        pw = p.loc[p["year"].between(lo, hi)]
        for c in leading:
            pmids = set(pw.loc[pw["countries"].map(lambda t, c=c: c in t), "pmid"])
            n_pub = len(pmids)
            oc = o.loc[o["pmid"].isin(pmids) & o["country_code"].eq(c).fillna(False)]
            with_ror = oc.loc[oc["id_kind"].eq("ror"), "pmid"].nunique()
            wa = oc.loc[oc["basis"].eq("ror") & oc["admin1_code"].fillna("").ne("")]
            n_adm = wa["pmid"].nunique()
            head = {"country_code": c, "family": fam, "window": label}
            cov_rows.append(
                {
                    **head,
                    "n_publications": n_pub,
                    "n_with_ror_unit_in_country": int(with_ror),
                    "n_with_admin1": int(n_adm),
                    "coverage": _share(n_adm, n_pub),
                }
            )
            whole = wa.groupby("admin1_code")["pmid"].nunique()
            names = wa.groupby("admin1_code")["admin1_name"].agg(lambda s: sorted(set(s))[0])
            for code in sorted(whole.index):
                k = int(whole[code])
                by_rows.append(
                    {
                        **head,
                        "admin1_code": code,
                        "admin1_name": names[code],
                        "whole": k,
                        "share_within_country": _share(k, n_adm),
                        "share_of_country_publications": _share(k, n_pub),
                    }
                )
            by_rows.append(
                {
                    **head,
                    "admin1_code": "",
                    "admin1_name": "not recorded",
                    "whole": n_pub - int(n_adm),
                    "share_within_country": float("nan"),
                    "share_of_country_publications": _share(n_pub - int(n_adm), n_pub),
                }
            )
    by_cols = ["country_code", "family", "window", "admin1_code", "admin1_name", "whole",
               "share_within_country", "share_of_country_publications"]  # fmt: skip
    return pd.DataFrame(by_rows, columns=by_cols), pd.DataFrame(cov_rows)


# --------------------------------------------------------------------------------------
# Corresponding-author proxy (coverage only: s12 is cut)
# --------------------------------------------------------------------------------------


def corresponding_proxy(
    occ: pd.DataFrame,
    string_removals: pd.DataFrame,
    unit_country: pd.DataFrame,
    cohort: pd.DataFrame,
) -> pd.DataFrame:
    """Per publication in either series: its e-mail-bearing strings, and the proxy country when
    their units resolve to exactly one country. reason: one_country, several, none_resolved or
    no_email. A string bears an e-mail when string_removals lists rule email or email_intro for
    it. A string with no unit has no occurrence, so it cannot be linked to a publication."""
    _require(string_removals, ("string_id", "rule"), "string_removals table")
    bad = sorted(set(string_removals["rule"].astype(str)) - set(REMOVAL_RULES))
    if bad:
        raise GuardError(f"string_removals has rules {bad}; only {REMOVAL_RULES} are known.")
    c = _cohort(cohort)
    o = _occurrences(occ, c["pmid"])
    if "string_id" not in o.columns:
        raise GuardError("The occurrence table lacks string_id; the proxy needs it.")
    o = o.drop_duplicates(["pmid", "string_id", "unit_id"])
    uc = _unit_country(unit_country)
    _covered(o["unit_id"], uc.index, "country table (L8)")
    email = set(string_removals.loc[string_removals["rule"].isin(EMAIL_RULES), "string_id"])
    e = o.loc[o["string_id"].isin(email)].join(uc["country"], on="unit_id")
    n_strings = e.groupby("pmid")["string_id"].nunique()
    countries = (
        e.dropna(subset=["country"]).groupby("pmid")["country"].agg(lambda s: tuple(sorted(set(s))))
    )
    p = c.loc[c["in_publication_series"], ["pmid", "year", "in_network_series"]].copy()
    p["n_email_strings"] = p["pmid"].map(n_strings).fillna(0).astype("int64")
    found = [t if isinstance(t, tuple) else () for t in p["pmid"].map(countries)]
    k = np.array([len(t) for t in found])
    p["proxy_country"] = pd.array([t[0] if len(t) == 1 else pd.NA for t in found], dtype="string")
    p["reason"] = np.select(
        [p["n_email_strings"].to_numpy() == 0, k == 1, k > 1],
        ["no_email", "one_country", "several"],
        "none_resolved",
    )
    return p.reset_index(drop=True)


def corresponding_coverage(
    proxy: pd.DataFrame,
    cohort: pd.DataFrame,
    window: tuple[int, int],
    threshold: float,
) -> dict[str, Any]:
    """The share of the window's network-series publications with a proxy country. s12 is not
    run whatever the coverage (lean-path cut); runs is always false."""
    c = _cohort(cohort)
    net = set(c.loc[c["in_network_series"] & c["year"].between(*window), "pmid"])
    p = proxy.loc[proxy["pmid"].isin(net)]
    if len(p) != len(net):
        raise GuardError("The proxy table does not cover every network-series publication.")
    n, k = len(p), int(p["proxy_country"].notna().sum())
    coverage = _share(k, n)
    return {
        "definition": (
            "the country of the units of a publication's e-mail-bearing affiliation strings "
            "(string_removals rule email or email_intro), when they resolve to exactly one country"
        ),
        "window": _label(window),
        "series": "network",
        "threshold": float(threshold),
        "n": n,
        "n_with_proxy": k,
        "coverage": coverage,
        "counts_by_reason": {r: int(p["reason"].eq(r).sum()) for r in PROXY_REASONS},
        "meets_threshold": bool(n and coverage >= threshold),
        "runs": False,
        "s12": S12_NOT_RUN,
    }


# --------------------------------------------------------------------------------------
# Residual missingness by country and by institution type
# --------------------------------------------------------------------------------------

_STATES = (
    ("v23", (UNIT_NOT_SPECIFIED,)),
    ("unresolved", ("UNRESOLVED",)),
    ("unclassified", ("UNCLASSIFIED",)),
    ("not_domain", (UNIT_NOT_SPECIFIED, *PROCEDURAL)),
)


def _state_row(codes: pd.Series, boot: Boot | None) -> dict[str, Any]:
    n = len(codes)
    row: dict[str, Any] = {"n": n}
    for name, states in _STATES:
        k = int(codes.isin(states).sum())
        row[f"n_{name}"] = k
        row |= _prop(k, n, f"share_{name}", boot)
    return row


def missingness_by_group(
    occ: pd.DataFrame,
    codes: pd.Series,
    unit_country: pd.DataFrame,
    unit_types: pd.DataFrame,
    leading: Sequence[str],
    window: tuple[int, int],
    boot: Boot | None = None,
) -> dict[str, pd.DataFrame]:
    """Shares of units and of unit occurrences coded V23, UNRESOLVED and UNCLASSIFIED on the
    window's network-series publications, by country group (each reported country, other
    countries, no country) and by institution type: one type per unit (primary_type) and,
    beside it, every type a record carries (overlapping, a unit counted under each)."""
    _require(occ, ("pmid", "unit_id", "year", "in_network_series"), "occurrence table")
    o = _occurrences(occ).drop_duplicates(["pmid", "unit_id"])
    o = o.loc[o["in_network_series"].astype(bool) & o["year"].between(*window)].copy()
    if codes.index.duplicated().any():
        raise GuardError("The label table lists a unit more than once.")
    _covered(o["unit_id"], codes.index.astype(str), "label table")
    o["code"] = o["unit_id"].map(pd.Series(codes.to_numpy(), index=codes.index.astype(str)))
    known = set(DOMAINS) | {UNIT_NOT_SPECIFIED, *PROCEDURAL}
    bad = sorted(set(o["code"].astype(str)) - known)
    if bad:
        raise GuardError(f"Unknown codes {bad[:5]} in the label table.")
    uc = _unit_country(unit_country)
    _covered(o["unit_id"], uc.index, "country table (L8)")
    ut = unit_types.set_index(unit_types["unit_id"].astype(str))
    _covered(o["unit_id"], ut.index, "unit type table")
    country = o["unit_id"].map(uc["country"])
    lead = set(leading)
    o["country_group"] = np.where(
        country.isna(),
        NO_COUNTRY,
        np.where(country.isin(lead), country.fillna(""), OTHER_COUNTRIES),
    )
    o["type_group"] = o["unit_id"].map(ut["primary_type"]).to_numpy()
    o["type_set"] = o["unit_id"].map(
        ut["types"].fillna("").map(lambda s: frozenset(x for x in s.split("|") if x))
    )
    o["id_kind"] = o["unit_id"].map(ut["id_kind"])
    units = o.drop_duplicates("unit_id")
    country_groups = [*leading, OTHER_COUNTRIES, NO_COUNTRY]
    type_groups = [*TYPE_ORDER, NO_TYPE, LOCAL_TYPE, NONE_TYPE]
    by_country, by_type = [], []
    for basis, f in (("units", units), ("occurrences", o)):
        for g in [*country_groups, ALL_GROUP]:
            sub = f if g == ALL_GROUP else f.loc[f["country_group"].eq(g)]
            by_country.append({"basis": basis, "group": g, **_state_row(sub["code"], boot)})
        for g in [*type_groups, ALL_GROUP]:
            sub = f if g == ALL_GROUP else f.loc[f["type_group"].eq(g)]
            by_type.append(
                {"table": "primary_type", "basis": basis, "group": g,
                 **_state_row(sub["code"], boot)}
            )  # fmt: skip
        for g in [*TYPE_ORDER, LOCAL_TYPE, NONE_TYPE]:
            if g == LOCAL_TYPE:
                sub = f.loc[f["id_kind"].eq("local")]
            elif g == NONE_TYPE:
                sub = f.loc[f["id_kind"].eq("none")]
            else:
                sub = f.loc[f["type_set"].map(lambda s, g=g: g in s)]
            by_type.append(
                {"table": "all_types_overlapping", "basis": basis, "group": g,
                 **_state_row(sub["code"], boot)}
            )  # fmt: skip
    return {
        "missingness_by_country.csv": pd.DataFrame(by_country),
        "missingness_by_institution_type.csv": pd.DataFrame(by_type),
    }


# --------------------------------------------------------------------------------------
# A10: funding strata, measures, grant reporting
# --------------------------------------------------------------------------------------


def _funding(funding: pd.DataFrame, cohort: pd.DataFrame) -> pd.DataFrame:
    """The L9 table checked against the cohort, with the cohort's year and series flags."""
    _require(funding, ("pmid", "category"), "funding table (L9)")
    f = funding.copy()
    f["pmid"] = _int_column(f["pmid"], "funding pmid")
    if f["pmid"].duplicated().any():
        raise GuardError("The funding table lists a PMID more than once.")
    bad = sorted(set(f["category"].astype(str)) - set(FUNDING_STRATA))
    if f["category"].isna().any() or bad:
        raise GuardError(f"Funding labels {bad} are not the three L9 labels verbatim.")
    c = _cohort(cohort)
    outside = sorted(set(f["pmid"]) - set(c["pmid"]))
    if outside:
        raise GuardError(f"{len(outside)} funding PMIDs are not in the cohort, e.g. {outside[:5]}.")
    absent = sorted(set(c["pmid"]) - set(f["pmid"]))
    if absent:
        raise GuardError(f"{len(absent)} cohort PMIDs have no funding row, e.g. {absent[:5]}.")
    if "category_detail" in f.columns:
        detail = f["category_detail"].map(FUNDING_DETAILS)
        if detail.isna().any() or (detail != f["category"]).any():
            raise GuardError("A funding category_detail does not agree with its category.")
    if "n_grants" in f.columns:
        none = f["category"].eq(NO_GRANT)
        if (none != pd.to_numeric(f["n_grants"]).eq(0)).any():
            raise GuardError("A funding row's category and its grant count disagree.")
    f = f.drop(columns=[x for x in COHORT_NEEDS[1:] if x in f.columns], errors="ignore").merge(
        c, on="pmid", how="left"
    )
    if any(x in funding.columns for x in COHORT_NEEDS[1:4]):
        own = funding.assign(pmid=_int_column(funding["pmid"], "funding pmid")).set_index("pmid")
        for col in [x for x in COHORT_NEEDS[1:4] if x in funding.columns]:
            if (own[col].reindex(f["pmid"]).to_numpy() != f[col].to_numpy()).any():
                raise GuardError(f"The funding table's {col} differs from the cohort's.")
    return f


def funding_strata(funding: pd.DataFrame, cohort: pd.DataFrame) -> pd.Series:
    """pmid -> funding stratum, the three L9 labels exactly."""
    f = _funding(funding, cohort)
    return f.set_index("pmid")["category"].astype(str).rename("stratum").sort_index()


def strata_by_year(
    funding: pd.DataFrame,
    cohort: pd.DataFrame,
    seed: int = GEOFUND_SEED,
    n_boot: int = N_BOOT,
    window: tuple[int, int] | None = None,
) -> pd.DataFrame:
    """Each stratum's share of the year's publications, per series, and the category_detail split
    of US federal (level detail)."""
    f = _funding(funding, cohort)
    boot = (n_boot, seed)
    if window is None:
        window = (int(f["year"].min()), int(f["year"].max()))
    has_detail = "category_detail" in f.columns
    rows = []
    for series, flag in SERIES.items():
        s = f.loc[f[flag] & f["year"].between(*window)]
        for y in _years(window):
            g = s.loc[s["year"] == y]
            n = len(g)
            levels = [("category", "category", FUNDING_STRATA)]
            if has_detail:
                levels.append(("detail", "category_detail", US_FEDERAL_DETAILS))
            for level, col, labels in levels:
                for lab in labels:
                    hit = g[col].eq(lab)
                    k = int(hit.sum())
                    rows.append(
                        {
                            "year": y,
                            "series": series,
                            "level": level,
                            "stratum": lab,
                            "n_series": n,
                            "n": k,
                            **_prop(k, n, "share", boot),
                            "n_meeting_abstracts": int((hit & g["is_meeting_abstract"]).sum()),
                        }
                    )
    return pd.DataFrame(rows)


def _values(s: pd.Series) -> np.ndarray:
    """The non-missing values of a measure as floats (true is 1, false is 0)."""
    v = pd.to_numeric(s.astype(object).where(s.notna(), np.nan).map(float), errors="coerce")
    return v.dropna().to_numpy(dtype=float)


def _boot_mean_median(
    values: np.ndarray, n_boot: int, rng: np.random.Generator
) -> tuple[float, float, float, float]:
    """Percentile bootstrap 95% bounds of the mean and the median over the values (resampled with
    replacement, as multinomial counts over the distinct values)."""
    v, cnt = np.unique(values, return_counts=True)
    n = int(cnt.sum())
    p = cnt / n
    lo_pos, hi_pos = (n - 1) // 2, n // 2
    means, medians = np.empty(n_boot), np.empty(n_boot)
    chunk = max(1, min(n_boot, 4_000_000 // max(len(v), 1)))
    for s in range(0, n_boot, chunk):
        m = min(chunk, n_boot - s)
        draws = rng.multinomial(n, p, size=m)
        means[s : s + m] = draws @ v / n
        cum = np.cumsum(draws, axis=1)
        medians[s : s + m] = (
            v[(cum > lo_pos).argmax(axis=1)] + v[(cum > hi_pos).argmax(axis=1)]
        ) / 2
    m_lo, m_hi = np.percentile(means, [2.5, 97.5])
    d_lo, d_hi = np.percentile(medians, [2.5, 97.5])
    return float(m_lo), float(m_hi), float(d_lo), float(d_hi)


def stratum_measures(
    per_pub: pd.DataFrame,
    per_inst: pd.DataFrame,
    windows: Iterable[Sequence[Any]],
    seed: int = NETWORK_SEED,
    n_boot: int = N_BOOT,
) -> pd.DataFrame:
    """Means beside medians per window and stratum. Publication level (per_pub: pmid, year,
    stratum and the publication measures): percentile bootstrap over publications. Institution
    level (per_inst: window, stratum, partners, strength): no bounds here; their intervals are
    the size-matched subsampling ones (network_by_stratum.csv). A missing value leaves that
    measure; fewer than two values give empty bounds."""
    _require(per_pub, ("pmid", "year", "stratum", *PUBLICATION_MEASURES), "per-publication table")
    _require(per_inst, ("window", "stratum", *INSTITUTION_MEASURES), "per-institution table")
    for name, t in (("per-publication", per_pub), ("per-institution", per_inst)):
        bad = sorted(set(t["stratum"].astype(str)) - set(FUNDING_STRATA))
        if bad:
            raise GuardError(f"The {name} table has strata {bad}, not the three L9 labels.")
    if per_pub["pmid"].duplicated().any():
        raise GuardError("The per-publication table lists a PMID more than once.")
    rows = []
    nan = float("nan")
    for fam, label, lo, hi in _windows(windows):
        pw = per_pub.loc[per_pub["year"].between(lo, hi)]
        iw = per_inst.loc[per_inst["window"].astype(str).eq(label)]
        if "family" in iw.columns:
            iw = iw.loc[iw["family"].astype(str).eq(fam)]
        head = {"family": fam, "window": label, "start_year": lo, "end_year": hi}
        for stratum in FUNDING_STRATA:
            si = iw.loc[iw["stratum"].eq(stratum)]
            for measure in INSTITUTION_MEASURES:
                v = _values(si[measure])
                rows.append(
                    {
                        **head,
                        "stratum": stratum,
                        "level": "institution",
                        "measure": measure,
                        "n": len(v),
                        "mean": float(v.mean()) if len(v) else nan,
                        "mean_lo": nan,
                        "mean_hi": nan,
                        "median": float(np.median(v)) if len(v) else nan,
                        "median_lo": nan,
                        "median_hi": nan,
                        "interval": "size-matched subsampling (network_by_stratum.csv)",
                    }
                )
            sp = pw.loc[pw["stratum"].eq(stratum)]
            for j, measure in enumerate(PUBLICATION_MEASURES):
                v = _values(sp[measure])
                b = (nan, nan, nan, nan)
                if len(v) >= 2:
                    rng = table_rng(seed, "stratum_measures", lo, hi, STRATUM_KEY[stratum], j)
                    b = _boot_mean_median(v, n_boot, rng)
                rows.append(
                    {
                        **head,
                        "stratum": stratum,
                        "level": "publication",
                        "measure": measure,
                        "n": len(v),
                        "mean": float(v.mean()) if len(v) else nan,
                        "mean_lo": b[0],
                        "mean_hi": b[1],
                        "median": float(np.median(v)) if len(v) else nan,
                        "median_lo": b[2],
                        "median_hi": b[3],
                        "interval": "percentile bootstrap over publications",
                    }
                )
    return pd.DataFrame(rows)


def grant_reporting(
    funding: pd.DataFrame,
    pc: pd.DataFrame,
    cohort: pd.DataFrame,
    leading: Sequence[str],
    seed: int = GEOFUND_SEED,
    n_boot: int = N_BOOT,
    windows: Iterable[Sequence[Any]] | None = None,
    window: tuple[int, int] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The share of publication-series publications with any grant recorded in PubMed, by year,
    and by country (whole counting; the reported countries, other countries, no country, all)
    and window."""
    f = _funding(funding, cohort)
    f = f.loc[f["in_publication_series"]]
    boot = (n_boot, seed)
    if window is None:
        window = (int(f["year"].min()), int(f["year"].max()))
    grant = f.set_index("pmid")["category"].ne(NO_GRANT)
    by_year = []
    for y in _years(window):
        g = f.loc[f["year"] == y]
        hit = g["category"].ne(NO_GRANT)
        k, n = int(hit.sum()), len(g)
        by_year.append(
            {
                "year": y,
                "series": "publication",
                "n": n,
                "n_with_grant": k,
                **_prop(k, n, "share", boot),
                "n_meeting_abstracts": int(g["is_meeting_abstract"].sum()),
                "n_with_grant_meeting_abstracts": int((hit & g["is_meeting_abstract"]).sum()),
            }
        )
    p = _series(pc, "publication")
    lead = list(leading)
    lead_set = set(lead)
    by_country = []
    for fam, label, lo, hi in _windows(windows or [("pooled", "2016-2025", 2016, 2025)]):
        pw = p.loc[p["year"].between(lo, hi)]
        groups: list[tuple[str, pd.Series]] = [
            (c, pw["countries"].map(lambda t, c=c: c in t)) for c in lead
        ]
        other = pw["countries"].map(lambda t: any(x not in lead_set for x in t))
        groups.append((OTHER_COUNTRIES, other))
        groups.append((NO_COUNTRY, pw["status"].ne("resolved")))
        groups.append((ALL_GROUP, pd.Series(True, index=pw.index)))
        for g, mask in groups:
            pm = pw.loc[mask.astype(bool), "pmid"]
            hit = grant.reindex(pm).fillna(False).astype(bool)
            k, n = int(hit.sum()), len(pm)
            by_country.append(
                {
                    "family": fam,
                    "window": label,
                    "start_year": lo,
                    "end_year": hi,
                    "country_code": g,
                    "n": n,
                    "n_with_grant": k,
                    **_prop(k, n, "share", boot),
                }
            )
    return pd.DataFrame(by_year), pd.DataFrame(by_country)


# --------------------------------------------------------------------------------------
# Annual trend in a share (a8_uncertainty.annual_trend)
# --------------------------------------------------------------------------------------


def _logit_slope(x: np.ndarray, n: np.ndarray, k: np.ndarray) -> tuple[float, bool]:
    """The year slope of an unpenalized logit on cell counts (sklearn), and whether it converged."""
    ev, ne = k > 0, (n - k) > 0
    xr = np.r_[x[ev], x[ne]][:, None]
    yr = np.r_[np.ones(int(ev.sum())), np.zeros(int(ne.sum()))]
    w = np.r_[k[ev], (n - k)[ne]].astype(float)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ConvergenceWarning)
        m = LogisticRegression(penalty=None, solver="lbfgs", max_iter=10_000, tol=1e-10)
        m.fit(xr, yr, sample_weight=w)
    ok = not any(issubclass(c.category, ConvergenceWarning) for c in caught)
    return float(m.coef_[0][0]), ok


def _estimable(n: np.ndarray, k: np.ndarray) -> bool:
    return bool((n > 0).sum() >= 2 and 0 < k.sum() < n.sum())


def share_trend(
    k: pd.Series,
    n: pd.Series,
    window: tuple[int, int],
    seed: int,
    table: str,
    n_boot: int = N_BOOT,
) -> dict[str, Any]:
    """Logistic regression of a publication indicator on a linear year term over the window: the
    odds ratio per year with a percentile bootstrap 95% interval over publications. k, n: year ->
    publications with the indicator, publications."""
    years = _years(window)
    kk = k.reindex(years).fillna(0).to_numpy(dtype=np.int64)
    nn = n.reindex(years).fillna(0).to_numpy(dtype=np.int64)
    x = np.asarray(years, dtype=float) - float(np.mean(years))
    out: dict[str, Any] = {
        "window": _label(window),
        "model": "logit(indicator) ~ linear year; sklearn LogisticRegression, no penalty, cells",
        "n_publications": int(nn.sum()),
        "n_with_indicator": int(kk.sum()),
        "ci_method": f"percentile bootstrap over publications, {n_boot} resamples",
        "n_boot": int(n_boot),
        "seed_key": [int(seed), years[0], years[-1], TABLE_INDEX[table]],
    }
    if not _estimable(nn, kk):
        nan = float("nan")
        return out | {"estimable": False, "odds_ratio_per_year": nan, "log_odds_slope": nan,
                      "ci_low": nan, "ci_high": nan, "converged": False,
                      "n_boot_not_estimable": int(n_boot)}  # fmt: skip
    slope, ok = _logit_slope(x, nn, kk)
    rng = table_rng(seed, table, years[0], years[-1])
    total = int(nn.sum())
    cells = np.r_[kk, nn - kk] / total
    draws = rng.multinomial(total, cells, size=int(n_boot))
    slopes = np.full(int(n_boot), np.nan)
    converged_all = ok
    for i, d in enumerate(draws):
        kb, nb = d[: len(years)], d[: len(years)] + d[len(years) :]
        if _estimable(nb, kb):
            slopes[i], ok_b = _logit_slope(x, nb, kb)
            converged_all &= ok_b
    finite = slopes[np.isfinite(slopes)]
    lo, hi = np.percentile(finite, [2.5, 97.5]) if len(finite) else (np.nan, np.nan)
    return out | {
        "estimable": True,
        "log_odds_slope": slope,
        "odds_ratio_per_year": float(np.exp(slope)),
        "ci_low": float(np.exp(lo)),
        "ci_high": float(np.exp(hi)),
        "converged": bool(converged_all),
        "n_boot_not_estimable": int(n_boot - len(finite)),
    }


# --------------------------------------------------------------------------------------
# The whole step
# --------------------------------------------------------------------------------------


def run_geofund(
    cohort: pd.DataFrame,
    occ: pd.DataFrame,
    codes: pd.Series,
    institutions: pd.DataFrame,
    unit_country: pd.DataFrame,
    funding: pd.DataFrame,
    string_removals: pd.DataFrame,
    dump: pd.DataFrame,
    periods: pd.DataFrame,
    settings: Any,
    gsettings: GeoFundSettings,
    per_pub: pd.DataFrame | None = None,
    per_inst: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Every A9 output, the non-network A10 outputs and the two missingness tables, keyed by
    relative path. settings: analysis_v2_1.Settings (its primary window must match). dump: the
    read_dump table. stratum_measures.csv is added when the driver passes per_pub and per_inst."""
    g = gsettings
    if settings is not None and tuple(settings.primary) != g.primary:
        raise GuardError(
            "The analysis settings and the institution-level block differ on the window."
        )
    c = _cohort(cohort)
    o = _occurrences(occ, c["pmid"])
    inst = _institutions(institutions)
    uc = _unit_country(unit_country)
    if set(inst["unit_id"]) != set(uc.index):
        raise GuardError("The institution and country tables do not hold the same units.")
    _covered(o["unit_id"], uc.index, "country table (L8)")
    boot = g.boot
    seed, n_boot = g.geofund_seed, g.n_boot
    primary, series_window = g.primary, g.series_window
    pc = publication_countries(o, unit_country, c)
    win = window_list(periods, primary)  # the periods and the pooled window
    win_years = window_list(periods, primary, years=True)
    leading = leading_countries(pc, primary, g.n_leading, g.always)
    reported = leading["reported"]
    out: dict[str, Any] = {}

    out["a9_geography/who_region_map.csv"] = who_region_table(uc["country"].dropna())
    out["a9_geography/country_status_by_year.csv"] = country_status_by_year(pc, series_window)
    out["a9_geography/unresolved_by_year.csv"] = unresolved_by_year(pc, series_window, boot)
    out["a9_geography/country_by_year.csv"] = country_by_year(pc, series_window, seed, n_boot)
    multi = multinational_by_year(pc, series_window, seed, n_boot)
    out["a9_geography/multinational_by_year.csv"] = multi
    trends = {}
    for series in ("network", "publication"):
        m = multi.loc[multi["series"].eq(series)].set_index("year")
        trends[series] = share_trend(
            m["n_multinational"], m["n_resolved"], primary, seed, "multinational_trend", n_boot
        )
    out["a9_geography/multinational_trend.json"] = {"measure": "multinational", **trends}
    out["a9_geography/who_region_by_window.csv"] = region_by_window(pc, win_years, seed, n_boot)
    out["a9_geography/country_by_window.csv"] = country_by_window(pc, win, reported, seed, n_boot)
    out["a9_geography/multiregion_by_window.csv"] = multiregion_by_window(pc, win, seed, n_boot)
    out["a9_geography/region_pairs_by_window.csv"] = pairs_by_window(pc, win, "region")
    out["a9_geography/country_pairs_by_window.csv"] = pairs_by_window(
        pc, win, "country", keep=reported
    )
    out["a9_geography/leading_countries.json"] = leading
    us, growth = us_series(pc, series_window, primary, seed, n_boot)
    out["a9_geography/us_series.csv"] = us
    out["a9_geography/us_growth.json"] = growth
    admin1 = unit_admin1(institutions, dump, unit_country)
    by_admin1, coverage = admin1_tables(o, admin1, pc, reported, win)
    out["a9_geography/admin1_by_window.csv"] = by_admin1
    out["a9_geography/admin1_coverage.csv"] = coverage
    proxy = corresponding_proxy(o, string_removals, unit_country, c)
    out["a9_geography/corresponding_author_coverage.json"] = corresponding_coverage(
        proxy, c, primary, g.proxy_threshold
    )

    types = unit_types(institutions, dump)
    occ_y = o.drop_duplicates(["pmid", "unit_id"])[["pmid", "unit_id"]].merge(
        c[["pmid", "year", "in_network_series"]], on="pmid"
    )
    for name, df in missingness_by_group(
        occ_y, codes, unit_country, types, reported, primary, boot
    ).items():
        out[f"domain_composition/{name}"] = df

    out["a10_funding/strata_by_year.csv"] = strata_by_year(funding, c, seed, n_boot, series_window)
    a10_windows = [w for w in win if w[0] == "pooled"] + [w for w in win if w[0] == "period"]
    by_year, by_country = grant_reporting(
        funding, pc, c, reported, seed, n_boot, a10_windows, series_window
    )
    out["a10_funding/grant_reporting_by_year.csv"] = by_year
    out["a10_funding/grant_reporting_by_country.csv"] = by_country
    gy = by_year.set_index("year")
    out["a10_funding/grant_reporting_trend.json"] = {
        "measure": "any grant recorded in PubMed",
        "publication": share_trend(
            gy["n_with_grant"], gy["n"], primary, seed, "grant_reporting_trend", n_boot
        ),
    }
    if per_pub is not None and per_inst is not None:
        out["a10_funding/stratum_measures.csv"] = stratum_measures(
            per_pub, per_inst, a10_windows, g.network_seed, n_boot
        )
    return out
