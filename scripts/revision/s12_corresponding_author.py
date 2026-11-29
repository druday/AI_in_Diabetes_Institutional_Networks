"""Plan A9 and A11, s12: country by the corresponding author's affiliation, on the e-mail proxy's
covered subset (Prof. Benis's suggestion). A descriptive check, recorded as a deviation.

Why it runs now. The lean path cut s12 (config/analysis_v2_1.yaml,
institution_level.acceptance.s12_corresponding_author): the proxy covers 32.9% of the 2016-2025
network-series publications, below the 80% threshold of a9_geography.corresponding_author. The
first author reinstated it on 28 Nov 2026, about 14:45 CST ("lets add the corrosponding author
related analysis as well please"), as a descriptive check on the covered subset. The protocol
file is not edited; the deviation is written into summary.json and manifest.json, and the
manuscript lists it with the deviations.

The proxy (a9_geography.corresponding_author.proxy, built in
geofund_v2_1.corresponding_proxy and reused here unchanged). A publication's proxy country is the
country of the units of its affiliation strings that carried an e-mail address (string_removals
rule email or email_intro), each string linked to its units on that publication, when those
units resolve to exactly one L8 country. E-mail-bearing units in two or more countries, units
none of which resolved, or no e-mail-bearing string: no proxy. PubMed has no corresponding-author
field, so the proxy is the usual one, not a record of who the corresponding author was. The
string-to-unit links of the occurrence table are checked against data/labels_v2/string_units.parquet
(every e-mail string's (string, unit) pair on a publication is a pair string_units records).

What is computed, for the network series 2016-2025 and the publication series (each year of
1988-2025, as the run's US series; 2016-2025 primary), by year, by count-balanced period (the
run's a1_a2_counts/periods.csv) and pooled 2016-2025:

- coverage: the share of the series' publications with a proxy country, with a Wilson 95%
  interval, and the reasons for no proxy;
- proxy shares: each leading country's share of the covered publications (one country each, so
  the shares sum to 1), the rest as "other countries", with Wilson intervals; beside them, the
  whole and fractional shares of the same covered publications (all their countries), and of all
  resolved publications (for the publication series these equal the run's country_by_year.csv,
  country_by_window.csv and us_series.csv, which is checked; for the network series they are
  computed here by the run's rule);
- the US annual series on the same terms, and the annual change of each US share 2016-2025 by
  the run's log-linear OLS with a t-based 95% CI (analysis_v2_1.growth_fit, the method of
  us_growth.json); the growth of the counts beside it;
- covered against all publications: year, size (affiliation strings, units, countries per
  publication), the multinational share, coverage by size group, and the WHO-region mix.

No resampling: every interval is a Wilson interval or the t-based growth interval, so no seed.

Inputs, all read only: the five label tables (cohort, unit occurrences, string units, string
removals, L8 countries; their SHA-256 must equal the validated run's MANIFEST.json), the protocol,
and the validated run's outputs named in RUN_FILES. Guards: the run's MANIFEST.json is the one
runs.log records for the validated label; the coverage recomputed equals the run's
corresponding_author_coverage.json; the leading countries recomputed equal leading_countries.json;
the whole and fractional counts recomputed for the publication series equal the run's files; the
US count growth equals us_growth.json.

Writes, once (the script stops if the folder or its .partial exists), then read-only:
    outputs_v2/analysis_v2_1/s12_corresponding_author/summary.json
    outputs_v2/analysis_v2_1/s12_corresponding_author/coverage_by_year.csv
    outputs_v2/analysis_v2_1/s12_corresponding_author/country_by_year.csv
    outputs_v2/analysis_v2_1/s12_corresponding_author/us_series.csv
    outputs_v2/analysis_v2_1/s12_corresponding_author/manifest.json
(coverage_by_year.csv and country_by_year.csv carry the period and pooled rows too, column family.)

Usage:
    python scripts/revision/s12_corresponding_author.py            # the record, written once
    python scripts/revision/s12_corresponding_author.py --out DIR  # scratch, outside the project
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import subprocess
import sys
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import scipy
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import geofund_v2_1 as gf  # noqa: E402
from ai_diabetology.analysis_v2_1 import GuardError, growth_fit, wilson_clipped  # noqa: E402

CONFIG = "config/analysis_v2_1.yaml"
RUN = "outputs_v2/analysis_v2_1/institutions_validated"
RUN_LOG = "outputs_v2/analysis_v2_1/runs.log"
OUT = "outputs_v2/analysis_v2_1/s12_corresponding_author"
RUN_FILES = {
    "manifest": f"{RUN}/MANIFEST.json",
    "coverage": f"{RUN}/a9_geography/corresponding_author_coverage.json",
    "not_run": f"{RUN}/a11_sensitivity/s12_corresponding_author/not_run.json",
    "leading": f"{RUN}/a9_geography/leading_countries.json",
    "country_by_year": f"{RUN}/a9_geography/country_by_year.csv",
    "country_by_window": f"{RUN}/a9_geography/country_by_window.csv",
    "us_series": f"{RUN}/a9_geography/us_series.csv",
    "us_growth": f"{RUN}/a9_geography/us_growth.json",
    "periods": f"{RUN}/a1_a2_counts/periods.csv",
}
MODULES = (
    "src/ai_diabetology/geofund_v2_1.py",
    "src/ai_diabetology/analysis_v2_1.py",
    "src/ai_diabetology/labeling_v2.py",
)
OUTPUTS = ("summary.json", "coverage_by_year.csv", "country_by_year.csv", "us_series.csv")

OTHER = gf.OTHER_COUNTRIES
SERIES = ("network", "publication")
SIZE_GROUPS = (("0", 0, 0), ("1", 1, 1), ("2", 2, 2), ("3-4", 3, 4), ("5-7", 5, 7), ("8+", 8, None))
REINSTATED = (
    'reinstated by the first author, 28 Nov 2026, about 14:45 CST ("lets add the corrosponding '
    'author related analysis as well please"), as a descriptive check on the covered subset'
)
DEVIATION = {
    "step": "A11 (s12); A9 corresponding_author",
    "plan": (
        "country by the corresponding author's affiliation, run only if coverage is adequate "
        "(threshold 0.80 of 2016-2025 network-series publications); cut on the lean path "
        "(institution_level.acceptance.s12_corresponding_author)"
    ),
    "done": (
        "run as a descriptive check on the covered subset (the publications with a proxy "
        "country), beside the whole and fractional counts of all publications, which stay the "
        "main geography results"
    ),
    "reason": REINSTATED,
    "protocol_edited": False,
}

Window = tuple[str, str, int, int]  # family, label, first_year, last_year


# --------------------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------------------


def _share(k: float, n: int) -> float:
    return float(k) / n if n else float("nan")


def _wilson(k: int, n: int, name: str) -> dict[str, float]:
    lo, hi = wilson_clipped(int(k), int(n))
    return {name: _share(k, n), f"{name}_lo": lo, f"{name}_hi": hi}


def _label(window: tuple[int, int]) -> str:
    return f"{window[0]}-{window[1]}"


def year_windows(window: tuple[int, int]) -> list[Window]:
    return [("year", str(y), y, y) for y in range(int(window[0]), int(window[1]) + 1)]


def _in(p: pd.DataFrame, series: str, lo: int, hi: int) -> pd.DataFrame:
    if series not in gf.SERIES:
        raise GuardError(f"Unknown series {series!r}.")
    return p.loc[p[gf.SERIES[series]] & p["year"].between(lo, hi)]


def _json_safe(obj: Any) -> Any:
    if obj is pd.NA:
        return None
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if hasattr(obj, "item"):
        return _json_safe(obj.item())
    return obj


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------------------
# The proxy, per publication
# --------------------------------------------------------------------------------------


def email_links(
    occ: pd.DataFrame, string_units: pd.DataFrame, string_removals: pd.DataFrame
) -> dict[str, int]:
    """The string-to-unit links of the e-mail-bearing strings. Every e-mail string must be in
    string_units, and every (string, unit) pair the occurrence table gives one must be a pair
    string_units records; a string string_units gives no unit (an e-mail printed as its own
    affiliation entry) cannot reach a publication's units, and is counted."""
    gf._require(string_units, ("string_id", "unit_id"), "string_units table")
    gf._require(string_removals, ("string_id", "rule"), "string_removals table")
    gf._require(occ, ("string_id", "unit_id"), "occurrence table")
    email = set(string_removals.loc[string_removals["rule"].isin(gf.EMAIL_RULES), "string_id"])
    su = string_units.loc[string_units["string_id"].isin(email), ["string_id", "unit_id"]]
    absent = sorted(email - set(su["string_id"]))
    if absent:
        raise GuardError(
            f"{len(absent)} e-mail strings are not in string_units, e.g. {absent[:5]}."
        )
    linked = su.dropna(subset=["unit_id"]).drop_duplicates()
    pairs = set(zip(linked["string_id"], linked["unit_id"].astype(str), strict=True))
    o = occ.loc[occ["string_id"].isin(email), ["string_id", "unit_id"]].drop_duplicates()
    o_pairs = set(zip(o["string_id"], o["unit_id"].astype(str), strict=True))
    stray = sorted(o_pairs - pairs)
    if stray:
        raise GuardError(
            f"{len(stray)} (string, unit) pairs of e-mail strings in the occurrence table are not "
            f"in string_units, e.g. {stray[:3]}."
        )
    units_per_string = linked.groupby("string_id")["unit_id"].nunique()
    return {
        "n_email_strings": len(email),
        "n_with_a_unit": int(units_per_string.size),
        "n_without_a_unit": len(email) - int(units_per_string.size),
        "n_split_into_several_units": int((units_per_string > 1).sum()),
        "n_in_occurrences": int(o["string_id"].nunique()),
        "n_pairs_in_occurrences": len(o_pairs),
        "n_pairs_not_in_string_units": 0,
    }


def publication_table(
    cohort: pd.DataFrame,
    occ: pd.DataFrame,
    string_removals: pd.DataFrame,
    unit_country: pd.DataFrame,
) -> pd.DataFrame:
    """One row per publication-series publication: its countries and regions
    (geofund.publication_countries), the proxy (geofund.corresponding_proxy), whether it is
    covered, the proxy country's WHO region, and its number of affiliation strings."""
    proxy = gf.corresponding_proxy(occ, string_removals, unit_country, cohort)
    pc = gf.publication_countries(occ, unit_country, cohort)
    p = pc.merge(
        proxy[["pmid", "n_email_strings", "proxy_country", "reason"]],
        on="pmid",
        how="left",
        validate="one_to_one",
    )
    if p["reason"].isna().any():
        raise GuardError("The proxy table does not cover every publication-series publication.")
    raw = cohort.assign(pmid=gf._int_column(cohort["pmid"], "cohort pmid"))
    if "n_raw_strings" in raw.columns:
        p["n_raw_strings"] = p["pmid"].map(raw.set_index("pmid")["n_raw_strings"]).astype("int64")
    p["covered"] = p["proxy_country"].notna()
    regions = {c: gf.who_region(c) for c in p["proxy_country"].dropna().unique()}
    p["proxy_region"] = p["proxy_country"].map(regions).astype("string")
    stray = [
        pmid
        for pmid, c, t, ok in zip(
            p["pmid"], p["proxy_country"], p["countries"], p["covered"], strict=True
        )
        if ok and c not in t
    ]
    if stray:
        raise GuardError(f"A proxy country is not among its publication's countries: {stray[:5]}.")
    return p


# --------------------------------------------------------------------------------------
# Tables
# --------------------------------------------------------------------------------------


def coverage_rows(p: pd.DataFrame, series: str, windows: Iterable[Window]) -> list[dict]:
    """Coverage of the series' publications in each window, with the reasons for no proxy."""
    rows = []
    for fam, label, lo, hi in windows:
        g = _in(p, series, lo, hi)
        n, k = len(g), int(g["covered"].sum())
        res = g["status"].eq("resolved")
        multi = g["n_countries"] >= 2
        single = g["n_countries"] == 1
        row = {
            "series": series,
            "family": fam,
            "window": label,
            "start_year": lo,
            "end_year": hi,
            "n_publications": n,
            "n_with_email_string": int(g["n_email_strings"].gt(0).sum()),
            "n_with_proxy": k,
            **_wilson(k, n, "coverage"),
        }
        for reason in gf.PROXY_REASONS[1:]:
            row[f"n_{reason}"] = int(g["reason"].eq(reason).sum())
        row |= {
            "n_resolved": int(res.sum()),
            "n_single_country": int(single.sum()),
            "n_single_country_with_proxy": int((single & g["covered"]).sum()),
            "coverage_single_country": _share(
                int((single & g["covered"]).sum()), int(single.sum())
            ),
            "n_multinational": int(multi.sum()),
            "n_multinational_with_proxy": int((multi & g["covered"]).sum()),
            "coverage_multinational": _share(int((multi & g["covered"]).sum()), int(multi.sum())),
            "n_meeting_abstracts": int(g["is_meeting_abstract"].sum()),
            "n_meeting_abstracts_with_proxy": int((g["is_meeting_abstract"] & g["covered"]).sum()),
        }
        rows.append(row)
    return rows


def _group_counts(frame: pd.DataFrame, reported: Sequence[str]) -> tuple[pd.Series, pd.Series]:
    """Whole and fractional counts of each reported country, the rest as one group, among the
    frame's publications with a resolved country (the rule of geofund.country_by_window)."""
    r = frame.loc[frame["n_countries"] > 0, ["pmid", "countries", "n_countries"]]
    if r.empty:
        return pd.Series(dtype="int64"), pd.Series(dtype=float)
    e = r.explode("countries").rename(columns={"countries": "country"})
    e["weight"] = 1.0 / e["n_countries"]
    e["group"] = e["country"].where(e["country"].isin(set(reported)), OTHER)
    pair = e.groupby(["pmid", "group"])["weight"].sum()
    return pair.groupby(level="group").size(), pair.groupby(level="group").sum()


def country_rows(
    p: pd.DataFrame, series: str, windows: Iterable[Window], reported: Sequence[str]
) -> list[dict]:
    """Per window: each reported country's proxy count and share of the covered publications
    (the rest as other countries), the covered publications' whole and fractional shares, all
    resolved publications' whole and fractional shares, the coverage among the publications
    listing the country, and the share of the covered ones listing it whose proxy it is
    (proxy_given_listing: where it is on a covered paper, is the e-mail-bearing affiliation
    there)."""
    keys = [*reported, OTHER]
    rows = []
    for fam, label, lo, hi in windows:
        g = _in(p, series, lo, hi)
        res = g.loc[g["status"].eq("resolved")]
        cov = g.loc[g["covered"]]
        n_cov, n_res = len(cov), len(res)
        grp = cov["proxy_country"].where(cov["proxy_country"].isin(set(reported)), OTHER)
        proxy_n = grp.value_counts()
        all_w, all_f = _group_counts(res, reported)
        cov_w, cov_f = _group_counts(cov, reported)
        for key in keys:
            k = int(proxy_n.get(key, 0))
            w, f = int(all_w.get(key, 0)), float(all_f.get(key, 0.0))
            cw, cf = int(cov_w.get(key, 0)), float(cov_f.get(key, 0.0))
            row = {
                "series": series,
                "family": fam,
                "window": label,
                "start_year": lo,
                "end_year": hi,
                "country_code": key,
                "who_region": gf.who_region(key) if key != OTHER else "",
                "n_with_proxy": n_cov,
                "proxy": k,
                **_wilson(k, n_cov, "proxy_share"),
                "covered_whole": cw,
                "covered_share_whole": _share(cw, n_cov),
                "covered_fractional": cf,
                "covered_share_fractional": _share(cf, n_cov),
                "n_resolved": n_res,
                "whole": w,
                **_wilson(w, n_res, "share_whole"),
                "fractional": f,
                "share_fractional": _share(f, n_res),
                "proxy_minus_share_whole": _share(k, n_cov) - _share(w, n_res),
                "proxy_minus_share_fractional": _share(k, n_cov) - _share(f, n_res),
                **_wilson(cw, w, "coverage_among_listing"),
                **_wilson(k, cw, "proxy_given_listing"),
            }
            rows.append(row)
    return rows


def us_rows(p: pd.DataFrame, series: str, windows: Iterable[Window], code: str = "US") -> list:
    """The annual series of one country (the US) on the terms of country_rows, with coverage."""
    rows = []
    for r in country_rows(p, series, windows, [code]):
        if r["country_code"] != code:
            continue
        g = _in(p, series, r["start_year"], r["end_year"])
        rows.append(
            {
                "series": series,
                "year": r["start_year"],
                "country_code": code,
                "n_publications": len(g),
                "n_with_proxy": r["n_with_proxy"],
                "coverage": _share(r["n_with_proxy"], len(g)),
                "us_proxy": r["proxy"],
                "us_proxy_share": r["proxy_share"],
                "us_proxy_share_lo": r["proxy_share_lo"],
                "us_proxy_share_hi": r["proxy_share_hi"],
                "n_resolved": r["n_resolved"],
                "us_whole": r["whole"],
                "us_share_whole": r["share_whole"],
                "us_share_whole_lo": r["share_whole_lo"],
                "us_share_whole_hi": r["share_whole_hi"],
                "us_fractional": r["fractional"],
                "us_share_fractional": r["share_fractional"],
                "us_covered_whole": r["covered_whole"],
                "us_covered_share_whole": r["covered_share_whole"],
                "us_coverage_among_listing": r["coverage_among_listing"],
                "us_coverage_among_listing_lo": r["coverage_among_listing_lo"],
                "us_coverage_among_listing_hi": r["coverage_among_listing_hi"],
                "us_proxy_given_listing": r["proxy_given_listing"],
                "us_proxy_given_listing_lo": r["proxy_given_listing_lo"],
                "us_proxy_given_listing_hi": r["proxy_given_listing_hi"],
            }
        )
    return rows


GROWTH_MEASURES = (
    ("proxy_share", "us_proxy_share", "the US share of covered publications (proxy country)"),
    ("share_whole", "us_share_whole", "the US whole-count share of all resolved publications"),
    ("share_fractional", "us_share_fractional", "the US fractional share of all resolved ones"),
    ("covered_share_whole", "us_covered_share_whole", "the US whole-count share, covered ones"),
    ("proxy_count", "us_proxy", "covered publications with a US proxy country (count)"),
    ("whole_count", "us_whole", "publications listing a US affiliation (count; us_growth.json)"),
)


def growth(us: pd.DataFrame, series: str, window: tuple[int, int]) -> dict[str, Any]:
    """The annual change of each US measure over the window: log-linear OLS with a t-based 95%
    CI (analysis_v2_1.growth_fit, as us_growth.json). For a share, annual_growth is the relative
    change of the share per year."""
    s = us.loc[us["series"].eq(series)].set_index("year")
    out: dict[str, Any] = {"series": series, "window": _label(window)}
    for name, col, what in GROWTH_MEASURES:
        try:
            if window[1] - window[0] < 2:
                raise ValueError("A log-linear fit with a t-based CI needs three or more years.")
            fit = growth_fit(s[col], window)
            fit["series"] = series
            out[name] = {"measure": what, "estimable": True, **fit}
        except ValueError as exc:
            out[name] = {
                "measure": what,
                "window": _label(window),
                "estimable": False,
                "reason": str(exc),
            }
    return out


def _stats(values: pd.Series) -> dict[str, float]:
    v = values.astype(float)
    if v.empty:
        return {
            "mean": float("nan"),
            "median": float("nan"),
            "p25": float("nan"),
            "p75": float("nan"),
        }
    return {
        "mean": float(v.mean()),
        "median": float(v.median()),
        "p25": float(v.quantile(0.25)),
        "p75": float(v.quantile(0.75)),
    }


def covered_vs_all(
    p: pd.DataFrame, series: str, window: tuple[int, int], periods: Iterable[Window]
) -> dict[str, Any]:
    """Whether the covered publications differ from all of the series' publications in the
    window: by year, size, the multinational share and the WHO-region mix."""
    g = _in(p, series, *window)
    groups = {"covered": g.loc[g["covered"]], "not_covered": g.loc[~g["covered"]], "all": g}
    out: dict[str, Any] = {"series": series, "window": _label(window)}
    out["n"] = {k: len(v) for k, v in groups.items()}
    out["year"] = {k: _stats(v["year"]) for k, v in groups.items()}
    comp = []
    for _, label, lo, hi in periods:
        row = {"period": label}
        for k, v in groups.items():
            row[f"share_of_{k}"] = _share(int(v["year"].between(lo, hi).sum()), len(v))
        comp.append(row)
    out["period_composition"] = comp
    size_cols = [c for c in ("n_raw_strings", "n_units", "n_countries") if c in g.columns]
    out["size"] = {c: {k: _stats(v[c]) for k, v in groups.items()} for c in size_cols}
    res = {k: v.loc[v["status"].eq("resolved")] for k, v in groups.items()}
    out["multinational_share_of_resolved"] = {
        k: {"n_resolved": len(v), **_wilson(int((v["n_countries"] >= 2).sum()), len(v), "share")}
        for k, v in res.items()
    }
    by_size = []
    for name, lo, hi in SIZE_GROUPS:
        m = g["n_units"].ge(lo) & (g["n_units"].le(hi) if hi is not None else True)
        sub = g.loc[m]
        by_size.append(
            {
                "units_per_publication": name,
                "n": len(sub),
                "n_with_proxy": int(sub["covered"].sum()),
                **_wilson(int(sub["covered"].sum()), len(sub), "coverage"),
            }
        )
    out["coverage_by_units_per_publication"] = by_size
    single = g.loc[g["n_countries"] == 1]
    multi = g.loc[g["n_countries"] >= 2]
    out["coverage_by_country_count"] = {
        "single_country": {
            "n": len(single),
            **_wilson(int(single["covered"].sum()), len(single), "coverage"),
        },
        "multinational": {
            "n": len(multi),
            **_wilson(int(multi["covered"].sum()), len(multi), "coverage"),
        },
        "multinational_several": int(multi["reason"].eq("several").sum()),
    }
    out["region_mix"] = region_mix(g)
    return out


def region_mix(g: pd.DataFrame) -> list[dict[str, Any]]:
    """Per WHO region, among resolved publications: the whole-count share of all and of the
    covered ones, the fractional share of all, the proxy region's share of the covered ones, and
    the coverage among the publications listing the region."""
    res = g.loc[g["status"].eq("resolved")]
    cov = res.loc[res["covered"]]
    n_res, n_cov = len(res), len(cov)
    rmap = {c: gf.who_region(c) for t in res["countries"] for c in t}

    def frac(frame: pd.DataFrame, region: str) -> float:
        return float(
            sum(sum(rmap[c] == region for c in t) / len(t) for t in frame["countries"] if len(t))
        )

    rows = []
    for region in gf.WHO_REGIONS:
        listing = res["regions"].map(lambda t, r=region: r in t)
        n_list = int(listing.sum())
        n_list_cov = int((listing & res["covered"]).sum())
        k_proxy = int(cov["proxy_region"].eq(region).sum())
        rows.append(
            {
                "who_region": region,
                **_wilson(n_list, n_res, "share_whole_all"),
                "share_whole_covered": _share(n_list_cov, n_cov),
                "share_fractional_all": _share(frac(res, region), n_res),
                **_wilson(k_proxy, n_cov, "proxy_share"),
                "n_listing": n_list,
                **_wilson(n_list_cov, n_list, "coverage_among_listing"),
            }
        )
    return rows


# --------------------------------------------------------------------------------------
# Checks against the run
# --------------------------------------------------------------------------------------


def _close(a: float, b: float) -> bool:
    return math.isclose(float(a), float(b), rel_tol=0, abs_tol=1e-9)


def check_against_run(
    country: pd.DataFrame,
    us: pd.DataFrame,
    run_by_year: pd.DataFrame,
    run_by_window: pd.DataFrame,
    run_us: pd.DataFrame,
) -> dict[str, int]:
    """The publication series' all-publication counts recomputed here equal the run's files
    (n_resolved, whole, fractional) on every row the run wrote for them."""
    mine = country.loc[country["series"].eq("publication")]
    n_checked = {}
    for name, fam, run, keycols in (
        ("country_by_year", "year", run_by_year, ["start_year", "country_code"]),
        ("country_by_window", None, run_by_window, ["family", "window", "country_code"]),
    ):
        m = mine.loc[mine["family"].eq("year")] if fam else mine.loc[mine["family"].ne("year")]
        r = run.rename(columns={"year": "start_year"}) if fam else run
        j = m.merge(r, on=keycols, how="inner", suffixes=("", "_run"))
        expected = len(m) if fam is None else len(m.loc[m["country_code"].ne(OTHER)])
        if len(j) != expected:
            raise GuardError(f"{name}: {len(j)} of {expected} rows found in the run's file.")
        for _, x in j.iterrows():
            if int(x["n_resolved"]) != int(x["n_resolved_run"]) or int(x["whole"]) != int(
                x["whole_run"]
            ):
                raise GuardError(f"{name}: counts differ from the run's at {dict(x[keycols])}.")
            if not _close(x["fractional"], x["fractional_run"]):
                raise GuardError(f"{name}: fractional count differs at {dict(x[keycols])}.")
        n_checked[name] = len(j)
    mu = us.loc[us["series"].eq("publication")].merge(
        run_us, on="year", how="inner", suffixes=("", "_run")
    )
    if len(mu) != int(us["series"].eq("publication").sum()):
        raise GuardError("us_series: years missing from the run's file.")
    for _, x in mu.iterrows():
        if (int(x["n_resolved"]), int(x["us_whole"])) != (
            int(x["n_resolved_run"]),
            int(x["whole"]),
        ):
            raise GuardError(f"us_series: counts differ from the run's in {x['year']}.")
        if not _close(x["us_fractional"], x["fractional"]):
            raise GuardError(f"us_series: the fractional count differs in {x['year']}.")
    n_checked["us_series"] = len(mu)
    return n_checked


def check_coverage(p: pd.DataFrame, run_cov: dict[str, Any], window: tuple[int, int]) -> None:
    g = _in(p, "network", *window)
    mine = {
        "n": len(g),
        "n_with_proxy": int(g["covered"].sum()),
        "counts_by_reason": {r: int(g["reason"].eq(r).sum()) for r in gf.PROXY_REASONS},
    }
    theirs = {k: run_cov[k] for k in mine}
    if mine != theirs or run_cov["window"] != _label(window) or run_cov["series"] != "network":
        raise GuardError(f"The coverage {mine} differs from the run's {theirs}.")


# --------------------------------------------------------------------------------------
# The whole step
# --------------------------------------------------------------------------------------


def run_s12(
    cohort: pd.DataFrame,
    occ: pd.DataFrame,
    string_units: pd.DataFrame,
    string_removals: pd.DataFrame,
    unit_country: pd.DataFrame,
    periods: pd.DataFrame,
    reported: Sequence[str],
    primary: tuple[int, int] = (2016, 2025),
    series_window: tuple[int, int] = (1988, 2025),
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Every s12 table, keyed by file name, and the per-publication table. reported: the run's
    leading countries (leading_countries.json, reported)."""
    links = email_links(occ, string_units, string_removals)
    p = publication_table(cohort, occ, string_removals, unit_country)
    win = gf.window_list(periods, primary)  # the periods and the pooled window
    years = {"network": year_windows(primary), "publication": year_windows(series_window)}
    cov, ctry, us = [], [], []
    for s in SERIES:
        cov += coverage_rows(p, s, years[s] + win)
        ctry += country_rows(p, s, years[s] + win, reported)
        us += us_rows(p, s, years[s])
    coverage = pd.DataFrame(cov)
    country = pd.DataFrame(ctry)
    us_df = pd.DataFrame(us)
    out = {
        "coverage_by_year.csv": coverage,
        "country_by_year.csv": country,
        "us_series.csv": us_df,
        "growth": {s: growth(us_df, s, primary) for s in SERIES},
        "covered_vs_all": {
            s: covered_vs_all(p, s, primary, [w for w in win if w[0] == "period"]) for s in SERIES
        },
        "links": links,
    }
    return out, p


def _row(df: pd.DataFrame, **eq: Any) -> dict[str, Any]:
    m = pd.Series(True, index=df.index)
    for k, v in eq.items():
        m &= df[k].eq(v)
    rows = df.loc[m]
    if len(rows) != 1:
        raise GuardError(f"{len(rows)} rows match {eq}.")
    return rows.iloc[0].to_dict()


def headline(out: dict[str, Any], reported: Sequence[str], primary: tuple[int, int]) -> dict:
    """The numbers the manuscript text uses, read from the tables."""
    cov, ctry, us = out["coverage_by_year.csv"], out["country_by_year.csv"], out["us_series.csv"]
    pooled = _label(primary)
    h: dict[str, Any] = {}
    for s in SERIES:
        c = _row(cov, series=s, family="pooled", window=pooled)
        yr = cov.loc[
            cov["series"].eq(s) & cov["family"].eq("year") & cov["start_year"].between(*primary)
        ]
        lo_row = yr.loc[yr["coverage"].idxmin()]
        hi_row = yr.loc[yr["coverage"].idxmax()]
        per = cov.loc[cov["series"].eq(s) & cov["family"].eq("period")]
        pc = ctry.loc[ctry["series"].eq(s) & ctry["family"].eq("pooled")]
        prox_rank = pc.loc[pc["country_code"].ne(OTHER)].sort_values(
            ["proxy", "country_code"], ascending=[False, True]
        )
        whole_rank = pc.loc[pc["country_code"].ne(OTHER)].sort_values(
            ["whole", "country_code"], ascending=[False, True]
        )
        yrs = ctry.loc[
            ctry["series"].eq(s) & ctry["family"].eq("year") & ctry["start_year"].between(*primary)
        ]

        def years_cn_above_us(col: str, frame: pd.DataFrame = yrs) -> list[int]:
            w = frame.pivot(index="start_year", columns="country_code", values=col)
            return [int(y) for y in w.index if w.loc[y, "CN"] > w.loc[y, "US"]]

        us_s = us.loc[us["series"].eq(s)].set_index("year")
        h[s] = {
            "coverage_pooled": {
                k: c[k]
                for k in (
                    "n_publications",
                    "n_with_proxy",
                    "coverage",
                    "coverage_lo",
                    "coverage_hi",
                    "n_several",
                    "n_none_resolved",
                    "n_no_email",
                    "n_with_email_string",
                )
            },
            "coverage_by_year_min": {
                "year": int(lo_row["start_year"]),
                "coverage": float(lo_row["coverage"]),
            },
            "coverage_by_year_max": {
                "year": int(hi_row["start_year"]),
                "coverage": float(hi_row["coverage"]),
            },
            "coverage_by_period": {
                r["window"]: {
                    "n": int(r["n_publications"]),
                    "k": int(r["n_with_proxy"]),
                    "coverage": r["coverage"],
                    "lo": r["coverage_lo"],
                    "hi": r["coverage_hi"],
                }
                for _, r in per.iterrows()
            },
            "pooled_shares": {
                r["country_code"]: {
                    k: r[k]
                    for k in (
                        "proxy",
                        "proxy_share",
                        "proxy_share_lo",
                        "proxy_share_hi",
                        "covered_share_whole",
                        "share_whole",
                        "share_whole_lo",
                        "share_whole_hi",
                        "share_fractional",
                        "coverage_among_listing",
                        "coverage_among_listing_lo",
                        "coverage_among_listing_hi",
                        "proxy_given_listing",
                        "proxy_given_listing_lo",
                        "proxy_given_listing_hi",
                    )
                }
                for _, r in pc.iterrows()
            },
            "rank_by_proxy": prox_rank["country_code"].tolist(),
            "rank_by_whole": whole_rank["country_code"].tolist(),
            "years_cn_share_above_us": {
                "proxy": years_cn_above_us("proxy_share"),
                "whole": years_cn_above_us("share_whole"),
                "fractional": years_cn_above_us("share_fractional"),
            },
            "us_first_last": {
                str(y): {
                    k: us_s.loc[y, k]
                    for k in (
                        "n_with_proxy",
                        "us_proxy",
                        "us_proxy_share",
                        "us_proxy_share_lo",
                        "us_proxy_share_hi",
                        "us_share_whole",
                        "us_share_fractional",
                        "us_coverage_among_listing",
                    )
                }
                for y in primary
            },
            "cn_first_last": {
                str(y): {
                    k: _row(yrs, start_year=y, country_code="CN")[k]
                    for k in (
                        "proxy_share",
                        "proxy_share_lo",
                        "proxy_share_hi",
                        "share_whole",
                        "share_fractional",
                        "coverage_among_listing",
                    )
                }
                for y in primary
            },
        }
    return h


# --------------------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------------------


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()


def label_tables(root: Path, cfg: dict) -> dict[str, Path]:
    """The label tables, from the analysis protocol and the labeling protocol it names."""
    il = cfg["institution_level"]["inputs"]
    proto = yaml.safe_load((root / cfg["labels"]["protocol"]).read_text())
    return {
        "cohort": root / cfg["cohort"]["table"],
        "occurrences": root / proto["units"]["occurrences"],
        "string_units": root / il["string_units"],
        "string_removals": root / il["string_removals"],
        "countries": root / il["countries"],
    }


def check_run_record(root: Path, paths: dict[str, Path]) -> dict[str, Any]:
    """The run's MANIFEST.json is the one runs.log records for the validated label, and every
    label table read here has the SHA-256 that manifest records."""
    manifest_path = root / RUN_FILES["manifest"]
    m = json.loads(manifest_path.read_text())
    log = [json.loads(x) for x in (root / RUN_LOG).read_text().splitlines() if x.strip()]
    logged = [e for e in log if e.get("label") == "validated"]
    if not logged or logged[-1].get("manifest_sha256") != sha(manifest_path):
        raise GuardError("The validated run's MANIFEST.json is not the one runs.log records.")
    recorded = m.get("inputs_sha256") or {}
    for key, path in paths.items():
        rel = str(path.relative_to(root))
        if recorded.get(rel) != sha(path):
            raise GuardError(f"{rel} ({key}) differs from the validated run's input.")
    return {
        "folder": RUN,
        "label": m.get("label"),
        "commit": m.get("commit"),
        "created_at": m.get("created_at"),
        "manifest_sha256": sha(manifest_path),
    }


def make_read_only(folder: Path) -> None:
    for f in folder.iterdir():
        f.chmod(0o444)
    folder.chmod(0o555)


def write_once(objs: dict[str, Any], target: Path) -> dict[str, str]:
    """Write each file into target.partial, then rename it to target; refuse if either exists."""
    partial = target.with_name(target.name + ".partial")
    if target.exists() or partial.exists():
        raise GuardError(f"{target} (or its .partial) exists: the folder is written once.")
    partial.mkdir(parents=True)
    hashes = {}
    for rel, obj in objs.items():
        path = partial / rel
        if rel.endswith(".csv"):
            obj.to_csv(path, index=False)
        else:
            path.write_text(json.dumps(_json_safe(obj), indent=2) + "\n")
        hashes[rel] = sha(path)
    partial.rename(target)
    return hashes


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, help="scratch folder outside the project")
    args = ap.parse_args(argv)
    if args.out is not None:
        target = args.out.resolve() / "s12_corresponding_author"
        if target.is_relative_to(ROOT.resolve()):
            raise GuardError("--out writes outside the project.")
    else:
        target = ROOT / OUT

    cfg = yaml.safe_load((ROOT / CONFIG).read_text())
    gs = gf.geofund_settings(cfg)
    paths = label_tables(ROOT, cfg)
    run = check_run_record(ROOT, paths)
    rf = {k: ROOT / v for k, v in RUN_FILES.items()}
    run_cov = json.loads(rf["coverage"].read_text())
    not_run = json.loads(rf["not_run"].read_text())
    leading = json.loads(rf["leading"].read_text())
    run_growth = json.loads(rf["us_growth"].read_text())
    periods = pd.read_csv(rf["periods"])

    cohort = pd.read_parquet(paths["cohort"])
    occ = pd.read_parquet(paths["occurrences"], columns=["pmid", "string_id", "unit_id"])
    string_units = pd.read_parquet(paths["string_units"], columns=["string_id", "unit_id"])
    removals = pd.read_parquet(paths["string_removals"], columns=["string_id", "rule"])
    countries = pd.read_parquet(paths["countries"], columns=["unit_id", "country_code", "status"])

    pc = gf.publication_countries(occ, countries, cohort)
    lead = gf.leading_countries(pc, gs.primary, gs.n_leading, gs.always)
    if lead["reported"] != leading["reported"]:
        raise GuardError("The leading countries recomputed differ from leading_countries.json.")
    reported = leading["reported"]

    out, p = run_s12(
        cohort,
        occ,
        string_units,
        removals,
        countries,
        periods,
        reported,
        gs.primary,
        gs.series_window,
    )
    check_coverage(p, run_cov, gs.primary)
    checked = check_against_run(
        out["country_by_year.csv"],
        out["us_series.csv"],
        pd.read_csv(rf["country_by_year"]),
        pd.read_csv(rf["country_by_window"]),
        pd.read_csv(rf["us_series"]),
    )
    mine = out["growth"]["publication"]["whole_count"]
    for k in ("annual_growth", "annual_growth_ci_low", "annual_growth_ci_high"):
        if not _close(mine[k], run_growth["whole"][k]):
            raise GuardError(f"The US count growth ({k}) differs from us_growth.json.")

    summary = {
        "analysis": "s12: country by the corresponding author's affiliation (e-mail proxy)",
        "status": (
            "descriptive check on the covered subset; deviation from the lean-path cut "
            "(institution_level.acceptance.s12_corresponding_author) and from the 0.80 coverage "
            "threshold (a9_geography.corresponding_author.threshold)"
        ),
        "deviation": DEVIATION,
        "proxy_rule": (
            "the country of the units of a publication's e-mail-bearing affiliation strings "
            "(string_removals rule email or email_intro; each string linked to its units on that "
            "publication, the links checked against string_units), when they resolve to exactly "
            "one L8 country; units in two or more countries, units none of which resolved, or no "
            "e-mail-bearing string: no proxy (geofund_v2_1.corresponding_proxy)"
        ),
        "denominators": {
            "coverage": "the series' publications in the window",
            "proxy_share": "the covered publications (one proxy country each; shares sum to 1)",
            "covered_share_whole": "the covered publications, every country they list",
            "share_whole": "all resolved publications of the series (the run's A9 denominator)",
            "coverage_among_listing": "the publications listing the country",
            "proxy_given_listing": (
                "the covered publications listing the country (the share whose e-mail-bearing "
                "affiliation is in it)"
            ),
        },
        "threshold": gs.proxy_threshold,
        "run_coverage": {
            k: run_cov[k]
            for k in ("window", "series", "n", "n_with_proxy", "coverage", "counts_by_reason")
        },
        "run_s12_was": not_run.get("reason"),
        "email_links": out["links"],
        "leading_countries": reported,
        "headline": headline(out, reported, gs.primary),
        "us_growth": out["growth"],
        "covered_vs_all": out["covered_vs_all"],
        "intervals": (
            "Wilson 95% for every share; the growth rates' 95% CI is t-based (log-linear OLS, "
            "analysis_v2_1.growth_fit, as us_growth.json); no resampling, so no seed"
        ),
        "checks": {
            "run_manifest": "the one runs.log records for the validated label",
            "label_tables": "SHA-256 equal to the validated run's inputs_sha256",
            "coverage": "equal to the run's corresponding_author_coverage.json",
            "leading_countries": "recomputed, equal to leading_countries.json (reported)",
            "publication_series_counts": checked,
            "us_count_growth": "equal to us_growth.json (whole)",
            "email_links": "every e-mail string's (string, unit) pair on a publication is in "
            "string_units",
        },
        "limits": [
            "PubMed has no corresponding-author field; the proxy assumes the e-mail-bearing "
            "affiliation is the corresponding author's",
            "a string split into several units passes the e-mail to every unit of the string",
            "an e-mail printed as its own affiliation entry links to no unit and gives no proxy",
            "for a single-country publication the proxy country equals that country by "
            "construction; the proxy differs from whole counting only on multinational ones",
        ],
    }
    objs = {
        "summary.json": summary,
        "coverage_by_year.csv": out["coverage_by_year.csv"],
        "country_by_year.csv": out["country_by_year.csv"],
        "us_series.csv": out["us_series.csv"],
    }
    script = Path(__file__).resolve()
    rel_script = str(script.relative_to(ROOT))
    watched = [rel_script, "tests/test_s12_corresponding_author.py", *MODULES]
    manifest_head = {
        "step": "s12_corresponding_author (plan A9 and A11; Prof. Benis's suggestion)",
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "script": rel_script,
        "script_sha256": sha(script),
        "commit": git("rev-parse", "HEAD"),
        "uncommitted_under_checked_paths": git(
            "status", "--porcelain", "--", *watched
        ).splitlines(),
        "modules_sha256": {m: sha(ROOT / m) for m in MODULES},
        "deviation": DEVIATION,
        "run": run,
        "inputs_sha256": {
            **{str(v.relative_to(ROOT)): sha(v) for v in paths.values()},
            CONFIG: sha(ROOT / CONFIG),
            cfg["labels"]["protocol"]: sha(ROOT / cfg["labels"]["protocol"]),
            **{v: sha(ROOT / v) for v in RUN_FILES.values()},
        },
        "seeds": "none (no resampling)",
        "versions": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "scipy": scipy.__version__,
        },
        "scratch": args.out is not None,
    }
    hashes = write_once(objs, target)
    manifest = {**manifest_head, "outputs_sha256": hashes}
    (target / "manifest.json").write_text(json.dumps(_json_safe(manifest), indent=2) + "\n")
    if args.out is None:
        make_read_only(target)
    h = summary["headline"]["network"]["coverage_pooled"]
    print(
        f"s12 written to {target}: coverage {h['n_with_proxy']}/{h['n_publications']} "
        f"({h['coverage']:.1%}), network series {_label(gs.primary)}"
    )


if __name__ == "__main__":
    main()
