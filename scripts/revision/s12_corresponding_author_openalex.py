"""Plan A9 and A11, s12: country by the corresponding author's affiliation, on OpenAlex's
corresponding-author flag, with our units and our corrected country labels (Prof. Benis's
suggestion). A sensitivity check, recorded as a deviation.

Why OpenAlex. Plan A9 (docs/revision/REVISION_PLAN.md): the corresponding-author analysis "runs
only if PubMed identifies the corresponding author reliably and coverage is adequate". PubMed
does not: it has no corresponding-author field, and the usual proxy (the e-mail-bearing
affiliation, s12_corresponding_author.py) covers 32.9% of the 2016-2025 network-series
publications, below the 80% threshold of a9_geography.corresponding_author. The OpenAlex works
already archived for the L3 cross-check (data/labels_v2/openalex/archive.jsonl, retrieved 27 Nov
2026 for every network-series PMID) keep authorships[].is_corresponding and each authorship's
raw affiliation strings (openalex.AUTHORSHIP_KEPT), so the flag is read from that archive: no new
retrieval, nothing leaves the machine. The first author reinstated s12 on 28 Nov 2026 ("lets add
the corrosponding author related anakysis"; "go ahead with all the fixes"). The protocol file is
not edited; the deviation is written into summary.json and manifest.json.

The rule. A publication's corresponding-author country (ca country) is found in four steps:
1. its OpenAlex work: the one the parse step chose (openalex.parse_archive's rules: the verified
   list answer under the confirmed filter key, a cut work replaced by its single fetch, one work
   per PMID by the most authorships), checked against outputs_v2/l3_openalex/parse/works.parquet;
2. the authorships flagged is_corresponding (one or several), and every raw affiliation string
   of each (openalex.affiliation_pairs), each checked against parse/affiliations.parquet;
3. each string joined to our units within the publication as the L3 cross-check joins them
   (scripts/revision/l3d_openalex.py compare): openalex.join_key against the join keys of our
   raw strings (data/labels_v2/string_units.parquet) on the publication, else every L2 unit of
   the OpenAlex string among the publication's units (openalex.match_strings);
4. the units' countries from data/labels_v2/countries_v2_1/unit_country_final.parquet (L8, our
   corrected labels; OpenAlex's own country codes are used only as a check).
The ca country is the single resolved country of those units. No ca country, by reason:
several (units in two or more countries), none_resolved (joined units, none with a resolved
country), not_joined (no string of the flagged authors joins ours), no_string (the flagged
authors carry no affiliation string), no_flag (no authorship is flagged), not_found (OpenAlex
has no work for the PMID), not_fetched (not a network-series PMID, so never asked).

What is computed, for the network series 2016-2025 (primary; the threshold's population) and the
publication series (each year 1988-2025, as the run's US series), by year, by count-balanced
period (the run's a1_a2_counts/periods.csv) and pooled 2016-2025, with the functions of
s12_corresponding_author.py reused unchanged where the rule is the same:
- coverage, with a Wilson 95% interval, each reason for no ca country, and whether the 80%
  threshold (fixed before this script ran) is met pooled and in each year;
- the leading countries' (leading_countries.json, reported) ca shares of the covered
  publications (one country each, so they sum to 1, the rest as "other countries"), beside the
  whole and fractional shares of the same covered publications and of all resolved publications
  (for the publication series these equal the run's country_by_year.csv, country_by_window.csv
  and us_series.csv, which is checked);
- the US annual series on the same terms, and the annual change of each US share 2016-2025 by
  the run's log-linear OLS with a t-based 95% CI (analysis_v2_1.growth_fit, the method of
  us_growth.json), with the protocol's material-change rule (analysis_v2_1.material_change)
  against the whole-count measure;
- agreement with the e-mail proxy: the proxy is recomputed per publication by the e-mail step's
  own code, its tables are checked equal to outputs_v2/analysis_v2_1/s12_corresponding_author/,
  and the two countries are set side by side;
- covered against all publications (year, size, multinational share, coverage by size, WHO
  regions), and our ca country against OpenAlex's own country codes for the flagged authors.

No resampling: every interval is a Wilson interval or the t-based growth interval, so no seed.

Inputs, all read only, each hash checked or recorded: the five label tables (their SHA-256 must
equal the validated run's MANIFEST.json), the OpenAlex archive and parse tables (their SHA-256
must equal outputs_v2/l3_openalex/parse/manifest.json), the e-mail step's outputs (their SHA-256
must equal its manifest.json), the protocol, and the validated run's outputs.

Writes, once (the script stops if the folder or its .partial exists), then read-only:
    outputs_v2/analysis_v2_1/s12_corresponding_author_openalex/summary.json
    outputs_v2/analysis_v2_1/s12_corresponding_author_openalex/coverage_by_year.csv
    outputs_v2/analysis_v2_1/s12_corresponding_author_openalex/country_by_year.csv
    outputs_v2/analysis_v2_1/s12_corresponding_author_openalex/us_series.csv
    outputs_v2/analysis_v2_1/s12_corresponding_author_openalex/agreement_with_email_proxy.csv
    outputs_v2/analysis_v2_1/s12_corresponding_author_openalex/manifest.json
(the CSVs carry the period and pooled rows too, column family). Column names: "ca" is the
corresponding-author country (the e-mail step's "proxy" columns, renamed).

Usage:
    python scripts/revision/s12_corresponding_author_openalex.py            # the record, once
    python scripts/revision/s12_corresponding_author_openalex.py --out DIR  # scratch, outside
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import platform
import sys
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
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
from ai_diabetology import openalex as oa  # noqa: E402
from ai_diabetology import ror, units_v2  # noqa: E402
from ai_diabetology.analysis_v2_1 import (  # noqa: E402
    GuardError,
    growth_fit,
    material_change,
    wilson_clipped,
)

EMAIL_SCRIPT = "scripts/revision/s12_corresponding_author.py"
_spec = importlib.util.spec_from_file_location("s12_corresponding_author", ROOT / EMAIL_SCRIPT)
s12e = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s12e)  # the e-mail step: its tables, guards and writer, reused

CONFIG = s12e.CONFIG
RUN = s12e.RUN
RUN_FILES = s12e.RUN_FILES
OUT = "outputs_v2/analysis_v2_1/s12_corresponding_author_openalex"
EMAIL_OUT = s12e.OUT
EMAIL_FILES = {name: f"{EMAIL_OUT}/{name}" for name in (*s12e.OUTPUTS, "manifest.json")}
OPENALEX_FILES = {
    "archive": "data/labels_v2/openalex/archive.jsonl",
    "parse_manifest": "outputs_v2/l3_openalex/parse/manifest.json",
    "works": "outputs_v2/l3_openalex/parse/works.parquet",
    "affiliations": "outputs_v2/l3_openalex/parse/affiliations.parquet",
    "fetch_manifest": "outputs_v2/l3_openalex/fetch/manifest.json",
}
MODULES = (
    *s12e.MODULES,
    "src/ai_diabetology/openalex.py",
    "src/ai_diabetology/ror.py",
    "src/ai_diabetology/units_v2.py",
)
OUTPUTS = (
    "summary.json",
    "coverage_by_year.csv",
    "country_by_year.csv",
    "us_series.csv",
    "agreement_with_email_proxy.csv",
)

OTHER = gf.OTHER_COUNTRIES
SERIES = s12e.SERIES
REASONS = (
    "one_country",
    "several",
    "none_resolved",
    "not_joined",
    "no_string",
    "no_flag",
    "not_found",
    "not_fetched",
)
TIERS = ("normalized", "units", "none")
REINSTATED = (
    'reinstated by the first author, 28 Nov 2026 ("lets add the corrosponding author related '
    'anakysis"; "go ahead with all the fixes")'
)
DEVIATION = {
    "step": "A9 corresponding_author; A11 (s12)",
    "plan": (
        "REVISION_PLAN.md A9: the corresponding-author analysis 'runs only if PubMed identifies "
        "the corresponding author reliably and coverage is adequate' (threshold 0.80 of "
        "2016-2025 network-series publications, a9_geography.corresponding_author); cut on the "
        "lean path (institution_level.acceptance.s12_corresponding_author) because the e-mail "
        "proxy covered 32.9%"
    ),
    "done": (
        "PubMed does not identify the corresponding author, so the flag is OpenAlex's "
        "(authorships[].is_corresponding) from the archive already retrieved for the L3 "
        "cross-check (no new retrieval); the flagged authors' raw affiliation strings are "
        "joined to our units as the L3 cross-check joins them, and the country is our L8 label "
        "of those units; the e-mail proxy is kept as a check; the result is reported whatever "
        "the coverage (the first author's reinstatement), with the threshold's verdict stated"
    ),
    "reason": REINSTATED,
    "threshold_timing": (
        "the 0.80 threshold was fixed in config/analysis_v2_1.yaml for the e-mail proxy, after "
        "an earlier diagnostic had seen about 35% e-mail coverage, and is applied here "
        "unchanged; the reviewer audit of 28 Nov 2026 previewed the OpenAlex flag in a scratch "
        "script (84.6% single-country coverage on OpenAlex's own country codes, not a saved "
        "output) before this script was written, so the source was chosen after that preview"
    ),
    "protocol_edited": False,
}

_wilson = s12e._wilson
_share = s12e._share
_label = s12e._label
_in = s12e._in
_json_safe = s12e._json_safe
sha = s12e.sha


def rename_ca(obj: Any) -> Any:
    """The e-mail step's "proxy" names as "ca" (corresponding-author country): DataFrame columns,
    or the keys of nested dicts and lists."""
    if isinstance(obj, pd.DataFrame):
        return obj.rename(columns=lambda c: c.replace("proxy", "ca"))
    if isinstance(obj, dict):
        return {str(k).replace("proxy", "ca"): rename_ca(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [rename_ca(v) for v in obj]
    return obj


# --------------------------------------------------------------------------------------
# OpenAlex: the chosen work and its flagged authorships
# --------------------------------------------------------------------------------------


def chosen_works(lines: list[dict[str, Any]], pmids: Iterable[Any]) -> dict[str, dict[str, Any]]:
    """Per PMID asked, the work the parse step chose (openalex.parse_archive's rules): the
    verified list answer under the confirmed filter key; a work the list view may have cut is
    replaced by its verified single fetch; of several works, the most authorships, then the
    lowest OpenAlex number. oa_status: found, not_found (answered, no work) or not_answered."""
    key = oa.confirmed_key(lines)
    answer = oa.answering_lines(lines, key)
    singles = {
        str(x.get("key")): x["body"]
        for x in lines
        if x.get("kind") == oa.KIND_WORK and ror.is_ok(x) and x.get("verified")
    }
    out: dict[str, dict[str, Any]] = {}
    for p in oa.fetch_order(pmids):
        if p not in answer:
            out[p] = {"oa_status": "not_answered"}
            continue
        listed = [w for w in oa.works_of(lines[answer[p]]) if oa.work_pmid(w) == p]
        if not listed:
            out[p] = {"oa_status": "not_found"}
            continue
        full = []
        for w in listed:
            src = singles.get(oa.oa_id(w.get("id"))) if oa.single_reason(w) else None
            full.append({**w, "authorships": src["authorships"]} if src else w)
        chosen = oa._choose(full)  # the parse step's own rule, so the same work
        out[p] = {"oa_status": "found", "openalex_id": oa.oa_id(chosen.get("id")), "work": chosen}
    return out


STRING_COLUMNS = ["pmid", "authorship", "oa_string_id", "join_key", "unit_ids", "had_email"]


def corresponding_authorships(
    chosen: Mapping[str, Mapping[str, Any]],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per PMID: the work's status, its number of authorships, of flagged ones
    (is_corresponding true) and of ones without the field, and OpenAlex's own country codes of
    the flagged ones. Per flagged authorship: each distinct raw affiliation string
    (openalex.affiliation_pairs, the parse step's reading of an authorship), with its
    oa_string_id, join key and L2 units as the parse step computes them."""
    pubs, strings = [], []
    for p, c in chosen.items():
        row = {
            "pmid": p,
            "oa_status": c["oa_status"],
            "openalex_id": c.get("openalex_id", ""),
            "n_authorships": 0,
            "n_flagged": 0,
            "n_flag_absent": 0,
            "oa_countries": "",
        }
        if c["oa_status"] == "found":
            auths = [a if isinstance(a, dict) else {} for a in c["work"].get("authorships") or []]
            flagged = [(i, a) for i, a in enumerate(auths) if a.get("is_corresponding") is True]
            codes: set[str] = set()
            for i, a in flagged:
                codes |= {str(x).upper() for x in a.get("countries") or [] if x}
                raws = dict.fromkeys(r for r, _, _ in oa.affiliation_pairs({"authorships": [a]}))
                for raw in raws:
                    strings.append(
                        {
                            "pmid": p,
                            "authorship": i,
                            "oa_string_id": units_v2.string_id(raw),
                            "join_key": oa.join_key(raw),
                            "unit_ids": "|".join(oa.unit_ids_of(raw)),
                            "had_email": oa.has_email(raw),
                        }
                    )
            row.update(
                n_authorships=len(auths),
                n_flagged=len(flagged),
                n_flag_absent=sum("is_corresponding" not in a for a in auths),
                oa_countries="|".join(sorted(codes)),
            )
        pubs.append(row)
    return pd.DataFrame(pubs), pd.DataFrame(strings, columns=STRING_COLUMNS)


def check_against_parse(
    pubs: pd.DataFrame, strings: pd.DataFrame, works: pd.DataFrame, affiliations: pd.DataFrame
) -> dict[str, int]:
    """The chosen works are the parse step's (works.parquet, chosen), the PMIDs not found are
    its not-found ones, and every flagged author's string is a row of affiliations.parquet for
    that publication with the same join key and L2 units."""
    w = works.assign(pmid=works["pmid"].astype(str))
    if set(w["pmid"]) != set(pubs["pmid"]):
        raise GuardError("The PMIDs read from the archive differ from the parse step's.")
    ch = w.loc[w["found"].eq(True) & w["chosen"].eq(True)].set_index("pmid")["openalex_id"]
    found = pubs.loc[pubs["oa_status"].eq("found")].set_index("pmid")["openalex_id"]
    if not ch.sort_index().equals(found.sort_index()):
        raise GuardError("The works chosen here differ from the parse step's chosen works.")
    not_found = set(w.loc[w["answered"].eq(True) & w["found"].eq(False), "pmid"])
    if not_found != set(pubs.loc[pubs["oa_status"].eq("not_found"), "pmid"]):
        raise GuardError("The PMIDs without a work differ from the parse step's.")
    if pubs["oa_status"].eq("not_answered").any():
        raise GuardError("The archive leaves PMIDs unanswered.")
    a = affiliations.assign(pmid=affiliations["pmid"].astype(str))
    a = a.set_index(["pmid", "oa_string_id"])[["join_key", "unit_ids"]]
    if a.index.duplicated().any():
        raise GuardError("affiliations.parquet lists a (pmid, oa_string_id) twice.")
    s = strings.drop_duplicates(["pmid", "oa_string_id"]).set_index(["pmid", "oa_string_id"])
    missing = s.index.difference(a.index)
    if len(missing):
        raise GuardError(f"{len(missing)} flagged strings are not in the parse table.")
    j = s[["join_key", "unit_ids"]].join(a, rsuffix="_parse")
    for col in ("join_key", "unit_ids"):
        if not j[col].fillna("").eq(j[f"{col}_parse"].fillna("")).all():
            raise GuardError(f"A flagged string's {col} differs from the parse table's.")
    return {
        "works_chosen": len(found),
        "not_found": len(not_found),
        "flagged_strings_checked": len(s),
    }


# --------------------------------------------------------------------------------------
# The join to our units, and the country
# --------------------------------------------------------------------------------------


def our_string_keys(string_units: pd.DataFrame) -> dict[str, str]:
    """The join key of each of our raw strings (as l3d_openalex.py compare computes it)."""
    gf._require(string_units, ("string_id", "raw_string"), "string_units table")
    su = string_units.drop_duplicates("string_id")
    return {s: oa.join_key(r) for s, r in zip(su["string_id"], su["raw_string"], strict=True)}


def join_units(
    strings: pd.DataFrame, occ: pd.DataFrame, string_keys: Mapping[str, str]
) -> pd.DataFrame:
    """Each flagged string joined to our units within its publication (openalex.match_strings,
    the L3 cross-check's join): tier normalized (the join key equals one of our strings' on the
    publication; their units), units (every L2 unit of the OpenAlex string is a unit of the
    publication) or none."""
    o = occ.assign(pmid=occ["pmid"].astype(str))[["pmid", "string_id", "unit_id"]]
    o = o.loc[o["pmid"].isin(set(strings["pmid"]))].dropna(subset=["unit_id"]).drop_duplicates()
    ours = [
        {"pmid": p, "string_id": s, "join_key": string_keys.get(s, ""), "unit_id": str(u)}
        for p, s, u in zip(o["pmid"], o["string_id"], o["unit_id"], strict=True)
    ]
    theirs = strings.drop_duplicates(["pmid", "oa_string_id"]).to_dict("records")
    m = pd.DataFrame(
        oa.match_strings(ours, theirs),
        columns=["pmid", "oa_string_id", "tier", "string_ids", "unit_ids"],
    ).rename(columns={"string_ids": "our_string_ids", "unit_ids": "joined_unit_ids"})
    return strings.merge(m, on=["pmid", "oa_string_id"], how="left", validate="many_to_one")


def publication_table(
    cohort: pd.DataFrame,
    occ: pd.DataFrame,
    unit_country: pd.DataFrame,
    pubs: pd.DataFrame,
    joined: pd.DataFrame,
) -> pd.DataFrame:
    """One row per publication-series publication: its countries and regions
    (geofund.publication_countries), the ca country and its reason, whether it is covered, the
    ca country's WHO region, OpenAlex's own country for the flagged authors, and counts of the
    flagged authors and their strings. The ca country is kept in the column proxy_country so
    the e-mail step's tables apply unchanged (renamed "ca" on output)."""
    pc = gf.publication_countries(occ, unit_country, cohort)
    country = gf._unit_country(unit_country)["country"]
    o = pubs.assign(pmid=gf._int_column(pubs["pmid"], "archive pmid")).set_index("pmid")
    j = joined.assign(pmid=gf._int_column(joined["pmid"], "archive pmid"))
    hit = j.loc[j["tier"].ne("none")]
    u = hit.assign(unit_id=hit["joined_unit_ids"].str.split("|")).explode("unit_id")
    u = u.loc[u["unit_id"].fillna("").ne("")]
    u["country"] = u["unit_id"].map(country)
    found = (
        u.dropna(subset=["country"]).groupby("pmid")["country"].agg(lambda s: tuple(sorted(set(s))))
    )
    per = j.drop_duplicates(["pmid", "oa_string_id"])
    n_str = per.groupby("pmid").size()
    n_hit = per.loc[per["tier"].ne("none")].groupby("pmid").size()
    tiers = {t: per.loc[per["tier"].eq(t)].groupby("pmid").size() for t in TIERS}
    p = pc.copy()
    p["fetched"] = p["pmid"].isin(o.index)
    p["oa_status"] = p["pmid"].map(o["oa_status"]).fillna("not_fetched")
    for col in ("n_authorships", "n_flagged", "n_flag_absent"):
        p[col] = p["pmid"].map(o[col]).fillna(0).astype("int64")
    p["n_ca_strings"] = p["pmid"].map(n_str).fillna(0).astype("int64")
    p["n_ca_strings_joined"] = p["pmid"].map(n_hit).fillna(0).astype("int64")
    for t in TIERS:
        p[f"n_ca_strings_{t}"] = p["pmid"].map(tiers[t]).fillna(0).astype("int64")
    ca = [t if isinstance(t, tuple) else () for t in p["pmid"].map(found)]
    k = np.array([len(t) for t in ca])
    p["ca_countries"] = ca
    p["proxy_country"] = pd.array([t[0] if len(t) == 1 else pd.NA for t in ca], dtype="string")
    p["reason"] = np.select(
        [
            ~p["fetched"].to_numpy(),
            p["oa_status"].ne("found").to_numpy(),
            p["n_flagged"].to_numpy() == 0,
            p["n_ca_strings"].to_numpy() == 0,
            p["n_ca_strings_joined"].to_numpy() == 0,
            k == 0,
            k > 1,
        ],
        [
            "not_fetched",
            "not_found",
            "no_flag",
            "no_string",
            "not_joined",
            "none_resolved",
            "several",
        ],
        "one_country",
    )
    p["covered"] = p["proxy_country"].notna()
    if not p["covered"].eq(p["reason"].eq("one_country")).all():
        raise GuardError("Covered publications and the reason one_country do not coincide.")
    p["partial_join"] = p["covered"] & (p["n_ca_strings_joined"] < p["n_ca_strings"])
    regions = {c: gf.who_region(c) for c in p["proxy_country"].dropna().unique()}
    p["proxy_region"] = p["proxy_country"].map(regions).astype("string")
    oa_codes = p["pmid"].map(o["oa_countries"]).fillna("")
    p["oa_ca_country"] = pd.array(
        [c if c and "|" not in c else pd.NA for c in oa_codes], dtype="string"
    )
    raw = cohort.assign(pmid=gf._int_column(cohort["pmid"], "cohort pmid"))
    if "n_raw_strings" in raw.columns:
        p["n_raw_strings"] = p["pmid"].map(raw.set_index("pmid")["n_raw_strings"]).astype("int64")
    stray = [
        pmid
        for pmid, c, t, ok in zip(
            p["pmid"], p["proxy_country"], p["countries"], p["covered"], strict=True
        )
        if ok and c not in t
    ]
    if stray:
        raise GuardError(f"A ca country is not among its publication's countries: {stray[:5]}.")
    return p.reset_index(drop=True)


# --------------------------------------------------------------------------------------
# Tables
# --------------------------------------------------------------------------------------


def coverage_rows(
    p: pd.DataFrame, series: str, windows: Iterable[s12e.Window], threshold: float
) -> list[dict]:
    """Coverage of the series' publications in each window, each reason for no ca country, and
    the threshold met or not (on the estimate, and on the interval's lower bound)."""
    rows = []
    for fam, label, lo, hi in windows:
        g = _in(p, series, lo, hi)
        n, k = len(g), int(g["covered"].sum())
        multi = g["n_countries"] >= 2
        single = g["n_countries"] == 1
        row = {
            "series": series,
            "family": fam,
            "window": label,
            "start_year": lo,
            "end_year": hi,
            "n_publications": n,
            "n_fetched": int(g["fetched"].sum()),
            "n_work_found": int(g["oa_status"].eq("found").sum()),
            "n_flagged": int(g["n_flagged"].gt(0).sum()),
            "n_several_flagged": int(g["n_flagged"].gt(1).sum()),
            "n_with_ca": k,
            **_wilson(k, n, "coverage"),
            "threshold": float(threshold),
            "meets_threshold": bool(n and k / n >= threshold),
            "lower_bound_meets_threshold": bool(n and wilson_clipped(k, n)[0] >= threshold),
        }
        for reason in REASONS[1:]:
            row[f"n_{reason}"] = int(g["reason"].eq(reason).sum())
        row |= {
            "n_partial_join": int(g["partial_join"].sum()),
            "n_resolved": int(g["status"].eq("resolved").sum()),
            "n_single_country": int(single.sum()),
            "n_single_country_with_ca": int((single & g["covered"]).sum()),
            "coverage_single_country": _share(
                int((single & g["covered"]).sum()), int(single.sum())
            ),
            "n_multinational": int(multi.sum()),
            "n_multinational_with_ca": int((multi & g["covered"]).sum()),
            "coverage_multinational": _share(int((multi & g["covered"]).sum()), int(multi.sum())),
            "n_meeting_abstracts": int(g["is_meeting_abstract"].sum()),
            "n_meeting_abstracts_with_ca": int((g["is_meeting_abstract"] & g["covered"]).sum()),
        }
        rows.append(row)
    return rows


GROWTH_MEASURES = (
    ("ca_share", "us_proxy_share", "the US share of covered publications (ca country)"),
    ("share_whole", "us_share_whole", "the US whole-count share of all resolved publications"),
    ("share_fractional", "us_share_fractional", "the US fractional share of all resolved ones"),
    ("covered_share_whole", "us_covered_share_whole", "the US whole-count share, covered ones"),
    ("ca_count", "us_proxy", "covered publications with a US ca country (count)"),
    ("whole_count", "us_whole", "publications listing a US affiliation (count; us_growth.json)"),
)
MATERIAL = (
    ("us_share", "share_whole", "ca_share"),
    ("us_count", "whole_count", "ca_count"),
)


def growth(us: pd.DataFrame, series: str, window: tuple[int, int]) -> dict[str, Any]:
    """The annual change of each US measure over the window: log-linear OLS with a t-based 95%
    CI (analysis_v2_1.growth_fit, as us_growth.json). For a share, annual_growth is the relative
    change of the share per year. us: the e-mail step's us_rows frame (before renaming)."""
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


def material(g: Mapping[str, Any]) -> dict[str, Any]:
    """The protocol's material-change rule (analysis_v2_1.material_change) for the US share and
    count growth: the whole-count measure is the main estimate, the ca measure the sensitivity."""

    def triple(m: Mapping[str, Any]) -> tuple[float, float, float]:
        if not m.get("estimable"):
            return (float("nan"),) * 3
        return (m["annual_growth"], m["annual_growth_ci_low"], m["annual_growth_ci_high"])

    return {
        name: {
            "main": main,
            "sensitivity": sens,
            **material_change(triple(g[main]), triple(g[sens])),
        }
        for name, main, sens in MATERIAL
    }


def agreement_rows(
    p: pd.DataFrame, email: pd.DataFrame, series: str, windows: Iterable[s12e.Window]
) -> list[dict]:
    """The ca country beside the e-mail proxy country, per window: both, agreeing (Wilson
    interval), either alone, neither; and the same on multinational publications, where
    agreement is not given by construction (a single-country publication has one country for
    both)."""
    e = email[["pmid", "proxy_country", "reason"]].rename(
        columns={"proxy_country": "email_country", "reason": "email_reason"}
    )
    m = p.merge(e, on="pmid", how="left", validate="one_to_one")
    if m["email_reason"].isna().any():
        raise GuardError("The e-mail proxy table does not cover every publication.")
    rows = []
    for fam, label, lo, hi in windows:
        g = _in(m, series, lo, hi)
        ca, em = g["covered"], g["email_country"].notna()
        both = ca & em
        agree = both & g["proxy_country"].eq(g["email_country"]).fillna(False)
        multi = g["n_countries"] >= 2
        row = {
            "series": series,
            "family": fam,
            "window": label,
            "start_year": lo,
            "end_year": hi,
            "n_publications": len(g),
            "n_with_ca": int(ca.sum()),
            "n_with_email": int(em.sum()),
            "n_both": int(both.sum()),
            "n_agree": int(agree.sum()),
            **_wilson(int(agree.sum()), int(both.sum()), "agreement"),
            "n_ca_only": int((ca & ~em).sum()),
            "n_email_only": int((em & ~ca).sum()),
            "n_neither": int((~ca & ~em).sum()),
            "n_both_multinational": int((both & multi).sum()),
            "n_agree_multinational": int((agree & multi).sum()),
            **_wilson(int((agree & multi).sum()), int((both & multi).sum()), "agreement_multi"),
            **_wilson(int(both.sum()), int(em.sum()), "ca_coverage_among_email"),
        }
        for reason in REASONS[1:]:
            row[f"n_email_only_ca_{reason}"] = int((em & ~ca & g["reason"].eq(reason)).sum())
        rows.append(row)
    return rows


def disagreements(p: pd.DataFrame, email: pd.DataFrame, series: str, window: tuple[int, int]):
    """The (e-mail country, ca country) pairs where both exist and differ, with counts."""
    e = email[["pmid", "proxy_country"]].rename(columns={"proxy_country": "email_country"})
    g = _in(p.merge(e, on="pmid", how="left", validate="one_to_one"), series, *window)
    differ = g["proxy_country"].ne(g["email_country"]).fillna(False).astype(bool)
    d = g.loc[g["covered"] & g["email_country"].notna() & differ]
    pairs = d.groupby(["email_country", "proxy_country"]).size().sort_values(ascending=False)
    return [{"email_country": a, "ca_country": b, "n": int(n)} for (a, b), n in pairs.items()]


def openalex_codes_check(p: pd.DataFrame, series: str, window: tuple[int, int]) -> dict:
    """Our ca country against OpenAlex's own country code for the flagged authors (where they
    give exactly one): agreement among the covered publications."""
    g = _in(p, series, *window)
    both = g["covered"] & g["oa_ca_country"].notna()
    agree = both & g["proxy_country"].eq(g["oa_ca_country"]).fillna(False)
    n_oa_single = int(g["oa_ca_country"].notna().sum())
    return {
        "series": series,
        "window": _label(window),
        "n_with_ca": int(g["covered"].sum()),
        "n_openalex_single_code": n_oa_single,
        "n_both": int(both.sum()),
        "n_agree": int(agree.sum()),
        **_wilson(int(agree.sum()), int(both.sum()), "agreement"),
        "n_openalex_single_code_no_ca": int((g["oa_ca_country"].notna() & ~g["covered"]).sum()),
        **_wilson(
            int((g["oa_ca_country"].notna() & g["covered"]).sum()),
            n_oa_single,
            "ca_coverage_among_openalex_single",
        ),
    }


def fold_accents(text: str) -> str:
    """The text with accents removed (NFKD, combining marks dropped): "münchen" -> "munchen"."""
    s = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in s if not unicodedata.combining(c))


def join_stats(
    joined: pd.DataFrame,
    p: pd.DataFrame,
    occ: pd.DataFrame,
    string_keys: Mapping[str, str],
    window: tuple[int, int],
) -> dict:
    """How the flagged strings of the window's network-series publications joined ours, and,
    as a post hoc diagnostic of the strings that did not join (not used for the ca country),
    how many would match one of our strings on the publication once accents are removed on
    both sides (OpenAlex often keeps the accents that PubMed's text drops)."""
    net = set(_in(p, "network", *window)["pmid"].astype(str))
    s = joined.loc[joined["pmid"].isin(net)].drop_duplicates(["pmid", "oa_string_id"])
    none = s.loc[s["tier"].eq("none")]
    o = occ.assign(pmid=occ["pmid"].astype(str))
    o = o.loc[o["pmid"].isin(set(none["pmid"]))]
    folded: dict[str, set[str]] = {}
    for pmid, sid in zip(o["pmid"], o["string_id"], strict=True):
        folded.setdefault(pmid, set()).add(fold_accents(string_keys.get(sid, "")))
    n_fold = sum(
        fold_accents(k) in folded.get(pmid, set())
        for pmid, k in zip(none["pmid"], none["join_key"], strict=True)
    )
    return {
        "window": _label(window),
        "series": "network",
        "n_flagged_strings": len(s),
        "by_tier": {t: int(s["tier"].eq(t).sum()) for t in TIERS},
        "n_with_email": int(s["had_email"].sum()),
        "not_joined_diagnostic": {
            "n_not_joined": len(none),
            "n_matching_once_accents_are_removed": int(n_fold),
            "use": (
                "post hoc, written after the coverage was seen; explains part of the strings "
                "that do not join; not used for the ca country or the coverage"
            ),
        },
    }


# --------------------------------------------------------------------------------------
# The whole step
# --------------------------------------------------------------------------------------


def run_s12(
    cohort: pd.DataFrame,
    occ: pd.DataFrame,
    string_units: pd.DataFrame,
    unit_country: pd.DataFrame,
    periods: pd.DataFrame,
    reported: Sequence[str],
    pubs: pd.DataFrame,
    strings: pd.DataFrame,
    email: pd.DataFrame,
    threshold: float,
    primary: tuple[int, int] = (2016, 2025),
    series_window: tuple[int, int] = (1988, 2025),
) -> tuple[dict[str, Any], pd.DataFrame, pd.DataFrame]:
    """Every table, keyed by file name (before renaming), the per-publication table and the
    joined strings. pubs, strings: corresponding_authorships(chosen_works(...)); email: the
    e-mail step's per-publication proxy table."""
    keys = our_string_keys(string_units)
    joined = join_units(strings, occ, keys)
    p = publication_table(cohort, occ, unit_country, pubs, joined)
    win = gf.window_list(periods, primary)
    years = {"network": s12e.year_windows(primary), "publication": s12e.year_windows(series_window)}
    cov, ctry, us, agr = [], [], [], []
    for s in SERIES:
        cov += coverage_rows(p, s, years[s] + win, threshold)
        ctry += s12e.country_rows(p, s, years[s] + win, reported)
        us += s12e.us_rows(p, s, years[s])
        agr += agreement_rows(p, email, s, years[s] + win)
    us_df = pd.DataFrame(us)
    g = {s: growth(us_df, s, primary) for s in SERIES}
    out = {
        "coverage_by_year.csv": pd.DataFrame(cov),
        "country_by_year.csv": pd.DataFrame(ctry),
        "us_series.csv": us_df,
        "agreement_with_email_proxy.csv": pd.DataFrame(agr),
        "growth": g,
        "material_change": {s: material(g[s]) for s in SERIES},
        "covered_vs_all": {
            s: s12e.covered_vs_all(p, s, primary, [w for w in win if w[0] == "period"])
            for s in SERIES
        },
        "disagreements_with_email": disagreements(p, email, "network", primary),
        "openalex_codes": openalex_codes_check(p, "network", primary),
        "join": join_stats(joined, p, occ, keys, primary),
    }
    return out, p, joined


def threshold_verdict(cov: pd.DataFrame, primary: tuple[int, int], threshold: float) -> dict:
    """Whether the threshold is met: pooled (the protocol's population, network series
    2016-2025) and in each year of the primary window, on the estimate and on the lower bound."""
    n = cov.loc[cov["series"].eq("network")]
    pooled = s12e._row(n, family="pooled", window=_label(primary))
    yrs = n.loc[n["family"].eq("year") & n["start_year"].between(*primary)]
    return {
        "threshold": float(threshold),
        "population": f"network-series publications, {_label(primary)}",
        "pooled": {
            "coverage": pooled["coverage"],
            "lo": pooled["coverage_lo"],
            "hi": pooled["coverage_hi"],
            "meets_threshold": bool(pooled["meets_threshold"]),
            "lower_bound_meets_threshold": bool(pooled["lower_bound_meets_threshold"]),
        },
        "years_meeting": [int(y) for y in yrs.loc[yrs["meets_threshold"], "start_year"]],
        "years_below": [int(y) for y in yrs.loc[~yrs["meets_threshold"], "start_year"]],
        "years_lower_bound_below": [
            int(y) for y in yrs.loc[~yrs["lower_bound_meets_threshold"], "start_year"]
        ],
        "years_upper_bound_below": [
            int(y) for y in yrs.loc[yrs["coverage_hi"] < threshold, "start_year"]
        ],
    }


def headline(out: dict[str, Any], primary: tuple[int, int]) -> dict:
    """The numbers the manuscript text uses, read from the tables (before renaming)."""
    cov, ctry, us = out["coverage_by_year.csv"], out["country_by_year.csv"], out["us_series.csv"]
    agr = out["agreement_with_email_proxy.csv"]
    pooled = _label(primary)
    h: dict[str, Any] = {}
    for s in SERIES:
        c = s12e._row(cov, series=s, family="pooled", window=pooled)
        yr = cov.loc[
            cov["series"].eq(s) & cov["family"].eq("year") & cov["start_year"].between(*primary)
        ]
        lo_row, hi_row = yr.loc[yr["coverage"].idxmin()], yr.loc[yr["coverage"].idxmax()]
        per = cov.loc[cov["series"].eq(s) & cov["family"].eq("period")]
        pc = ctry.loc[ctry["series"].eq(s) & ctry["family"].eq("pooled")]
        rank = pc.loc[pc["country_code"].ne(OTHER)]
        yrs = ctry.loc[
            ctry["series"].eq(s) & ctry["family"].eq("year") & ctry["start_year"].between(*primary)
        ]

        def years_cn_above_us(col: str, frame: pd.DataFrame = yrs) -> list[int]:
            w = frame.pivot(index="start_year", columns="country_code", values=col)
            return [int(y) for y in w.index if w.loc[y, "CN"] > w.loc[y, "US"]]

        us_s = us.loc[us["series"].eq(s)].set_index("year")
        a = s12e._row(agr, series=s, family="pooled", window=pooled)
        h[s] = {
            "coverage_pooled": {
                k: c[k]
                for k in (
                    "n_publications",
                    "n_fetched",
                    "n_work_found",
                    "n_flagged",
                    "n_several_flagged",
                    "n_with_ca",
                    "coverage",
                    "coverage_lo",
                    "coverage_hi",
                    *[f"n_{r}" for r in REASONS[1:]],
                    "n_partial_join",
                    "coverage_single_country",
                    "coverage_multinational",
                )
            },
            "coverage_by_year": {
                str(int(r["start_year"])): {
                    "n": int(r["n_publications"]),
                    "k": int(r["n_with_ca"]),
                    "coverage": r["coverage"],
                    "lo": r["coverage_lo"],
                    "hi": r["coverage_hi"],
                }
                for _, r in yr.iterrows()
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
                    "k": int(r["n_with_ca"]),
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
            "rank_by_proxy": rank.sort_values(["proxy", "country_code"], ascending=[False, True])[
                "country_code"
            ].tolist(),
            "rank_by_whole": rank.sort_values(["whole", "country_code"], ascending=[False, True])[
                "country_code"
            ].tolist(),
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
                        "us_share_whole_lo",
                        "us_share_whole_hi",
                        "us_share_fractional",
                        "us_coverage_among_listing",
                        "us_proxy_given_listing",
                    )
                }
                for y in primary
            },
            "cn_first_last": {
                str(y): {
                    k: s12e._row(yrs, start_year=y, country_code="CN")[k]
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
            "agreement_with_email_pooled": {
                k: a[k]
                for k in (
                    "n_with_ca",
                    "n_with_email",
                    "n_both",
                    "n_agree",
                    "agreement",
                    "agreement_lo",
                    "agreement_hi",
                    "n_ca_only",
                    "n_email_only",
                    "n_neither",
                    "n_both_multinational",
                    "n_agree_multinational",
                    "agreement_multi",
                    "agreement_multi_lo",
                    "agreement_multi_hi",
                    "ca_coverage_among_email",
                )
            },
        }
    return h


# --------------------------------------------------------------------------------------
# Checks of the inputs
# --------------------------------------------------------------------------------------


def check_openalex_record(root: Path) -> dict[str, Any]:
    """The archive and the parse tables have the SHA-256 the parse manifest records."""
    f = {k: root / v for k, v in OPENALEX_FILES.items()}
    m = json.loads(f["parse_manifest"].read_text())
    if m.get("dry_run") is not False or m.get("stage") != "parse":
        raise GuardError("The parse manifest is not the production parse record.")
    if sha(f["archive"]) != m["archive"]["sha256"]:
        raise GuardError("The OpenAlex archive differs from the one the parse step read.")
    if m["archive"]["path"] != OPENALEX_FILES["archive"]:
        raise GuardError("The parse manifest names another archive.")
    for name in ("works", "affiliations"):
        if sha(f[name]) != m["files_sha256"][f"{name}.parquet"]:
            raise GuardError(f"{name}.parquet differs from the parse manifest's record.")
    if sha(f["fetch_manifest"]) != m["fetch_manifest_sha256"]:
        raise GuardError("The fetch manifest differs from the one the parse step checked.")
    if not m["fetch_status"].get("complete"):
        raise GuardError("The OpenAlex fetch was not complete.")
    return {
        "archive": OPENALEX_FILES["archive"],
        "archive_sha256": m["archive"]["sha256"],
        "archive_lines": m["archive"]["lines"],
        "filter_key": m["fetch_status"]["filter_key"],
        "pmids": m["counts"]["pmids"],
        "found": m["counts"]["found"],
        "parse_commit": m.get("commit"),
        "network_pmids_sha256": m["network_pmids_sha256"],
    }


def check_email_record(root: Path) -> dict[str, Any]:
    """The e-mail step's outputs have the SHA-256 its manifest records."""
    m = json.loads((root / EMAIL_FILES["manifest.json"]).read_text())
    for name in s12e.OUTPUTS:
        if sha(root / EMAIL_FILES[name]) != m["outputs_sha256"][name]:
            raise GuardError(f"The e-mail step's {name} differs from its manifest's record.")
    return {
        "folder": EMAIL_OUT,
        "commit": m.get("commit"),
        "created_at": m.get("created_at"),
        "script_sha256": m.get("script_sha256"),
        "manifest_sha256": sha(root / EMAIL_FILES["manifest.json"]),
    }


def check_email_tables(out_e: Mapping[str, Any], root: Path) -> dict[str, int]:
    """The e-mail proxy recomputed here by the e-mail step's code equals its saved tables, so the
    per-publication proxy set beside the ca country is the one behind those tables."""
    checked = {}
    for name in ("coverage_by_year.csv", "country_by_year.csv", "us_series.csv"):
        saved = pd.read_csv(root / EMAIL_FILES[name])
        mine = out_e[name].reset_index(drop=True)
        if list(saved.columns) != list(mine.columns) or len(saved) != len(mine):
            raise GuardError(f"The e-mail step's {name} has another shape than recomputed here.")
        for col in saved.columns:
            a, b = saved[col], mine[col]
            if pd.api.types.is_numeric_dtype(a) and pd.api.types.is_numeric_dtype(b):
                x, y = a.to_numpy(dtype=float), b.to_numpy(dtype=float)
                same = np.isclose(x, y, rtol=0, atol=1e-12) | (np.isnan(x) & np.isnan(y))
            else:
                same = a.fillna("").astype(str).to_numpy() == b.fillna("").astype(str).to_numpy()
            if not np.all(same):
                raise GuardError(f"The e-mail step's {name} differs from recomputed ({col}).")
        checked[name] = len(saved)
    return checked


# --------------------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, help="scratch folder outside the project")
    args = ap.parse_args(argv)
    if args.out is not None:
        target = args.out.resolve() / "s12_corresponding_author_openalex"
        if target.is_relative_to(ROOT.resolve()):
            raise GuardError("--out writes outside the project.")
    else:
        target = ROOT / OUT
    partial = target.with_name(target.name + ".partial")
    if target.exists() or partial.exists():
        raise GuardError(f"{target} (or its .partial) exists: the folder is written once.")

    cfg = yaml.safe_load((ROOT / CONFIG).read_text())
    gs = gf.geofund_settings(cfg)
    paths = s12e.label_tables(ROOT, cfg)
    run = s12e.check_run_record(ROOT, paths)
    openalex_record = check_openalex_record(ROOT)
    email_record = check_email_record(ROOT)
    rf = {k: ROOT / v for k, v in RUN_FILES.items()}
    leading = json.loads(rf["leading"].read_text())
    run_growth = json.loads(rf["us_growth"].read_text())
    run_cov = json.loads(rf["coverage"].read_text())
    periods = pd.read_csv(rf["periods"])

    cohort = pd.read_parquet(paths["cohort"])
    occ = pd.read_parquet(paths["occurrences"], columns=["pmid", "string_id", "unit_id"])
    string_units = pd.read_parquet(
        paths["string_units"], columns=["string_id", "unit_id", "raw_string"]
    )
    removals = pd.read_parquet(paths["string_removals"], columns=["string_id", "rule"])
    countries = pd.read_parquet(paths["countries"], columns=["unit_id", "country_code", "status"])

    pc = gf.publication_countries(occ, countries, cohort)
    lead = gf.leading_countries(pc, gs.primary, gs.n_leading, gs.always)
    if lead["reported"] != leading["reported"]:
        raise GuardError("The leading countries recomputed differ from leading_countries.json.")
    reported = leading["reported"]

    # the e-mail proxy, per publication, by the e-mail step's own code; checked against its record
    out_e, p_e = s12e.run_s12(
        cohort,
        occ,
        string_units[["string_id", "unit_id"]],
        removals,
        countries,
        periods,
        reported,
        gs.primary,
        gs.series_window,
    )
    s12e.check_coverage(p_e, run_cov, gs.primary)
    email_checked = check_email_tables(out_e, ROOT)

    # OpenAlex: the flagged authors of the chosen works
    net_pmids = cohort.loc[cohort["in_network_series"].astype(bool), "pmid"].astype(int)
    if openalex_record["network_pmids_sha256"] != sha_text(sorted(net_pmids.astype(str), key=int)):
        raise GuardError("The network-series PMIDs differ from the ones fetched from OpenAlex.")
    lines, bad = ror.read_archive(ROOT / OPENALEX_FILES["archive"])
    if bad or len(lines) != openalex_record["archive_lines"]:
        raise GuardError("The OpenAlex archive does not read back as the parse step read it.")
    chosen = chosen_works(lines, net_pmids.astype(str))
    del lines
    pubs, strings = corresponding_authorships(chosen)
    del chosen
    parse_checked = check_against_parse(
        pubs,
        strings,
        pd.read_parquet(ROOT / OPENALEX_FILES["works"]),
        pd.read_parquet(ROOT / OPENALEX_FILES["affiliations"]),
    )

    out, p, joined = run_s12(
        cohort,
        occ,
        string_units,
        countries,
        periods,
        reported,
        pubs,
        strings,
        p_e,
        gs.proxy_threshold,
        gs.primary,
        gs.series_window,
    )
    checked = s12e.check_against_run(
        out["country_by_year.csv"],
        out["us_series.csv"],
        pd.read_csv(rf["country_by_year"]),
        pd.read_csv(rf["country_by_window"]),
        pd.read_csv(rf["us_series"]),
    )
    mine = out["growth"]["publication"]["whole_count"]
    for k in ("annual_growth", "annual_growth_ci_low", "annual_growth_ci_high"):
        if not s12e._close(mine[k], run_growth["whole"][k]):
            raise GuardError(f"The US count growth ({k}) differs from us_growth.json.")

    flags = pubs.loc[pubs["oa_status"].eq("found")]
    verdict = threshold_verdict(out["coverage_by_year.csv"], gs.primary, gs.proxy_threshold)
    met = bool(verdict["pooled"]["meets_threshold"])
    summary = {
        "analysis": (
            "s12: country by the corresponding author's affiliation (OpenAlex's "
            "corresponding-author flag; our units and L8 country labels)"
        ),
        "status": (
            "sensitivity check on a source other than the plan's (deviation); coverage "
            + ("meets" if met else "is below")
            + f" the {gs.proxy_threshold:.2f} threshold (a9_geography.corresponding_author)"
            + ("" if met else ", so it is reported as a descriptive check on the covered subset")
            + "; the whole and fractional counts of all publications stay the main geography "
            "results"
        ),
        "deviation": DEVIATION,
        "rule": (
            "the flagged authorships (is_corresponding true) of the work the L3 parse step chose; "
            "their raw affiliation strings joined to our units within the publication "
            "(openalex.join_key against our raw strings, else every L2 unit of the string among "
            "the publication's units; openalex.match_strings, as l3d_openalex.py compare); the "
            "ca country is the single resolved L8 country of the joined units; several "
            "countries, none resolved, no join, no string, no flag, no work, or not fetched: no "
            "ca country"
        ),
        "reasons": {
            "one_country": "the joined units resolve to exactly one country (covered)",
            "several": "the joined units resolve to two or more countries",
            "none_resolved": "strings joined, but none of their units has a resolved country",
            "not_joined": "no string of the flagged authors joins our strings or units",
            "no_string": "the flagged authors carry no raw affiliation string",
            "no_flag": "no authorship of the work is flagged is_corresponding",
            "not_found": "OpenAlex has no work for the PMID",
            "not_fetched": "not a network-series PMID, so not asked of OpenAlex",
            "partial_join": "covered, but some strings of the flagged authors did not join",
        },
        "column_names": (
            "ca: the corresponding-author country; the tables are the e-mail step's "
            "(s12_corresponding_author.py) with proxy renamed ca"
        ),
        "denominators": {
            "coverage": "the series' publications in the window",
            "ca_share": "the covered publications (one ca country each; shares sum to 1)",
            "covered_share_whole": "the covered publications, every country they list",
            "share_whole": "all resolved publications of the series (the run's A9 denominator)",
            "coverage_among_listing": "the publications listing the country",
            "ca_given_listing": (
                "the covered publications listing the country (the share whose corresponding "
                "author is there)"
            ),
            "agreement": "publications with both a ca country and an e-mail proxy country",
        },
        "threshold": verdict,
        "flags": {
            "works_found": len(flags),
            "works_with_a_flag": int(flags["n_flagged"].gt(0).sum()),
            "works_with_several_flags": int(flags["n_flagged"].gt(1).sum()),
            "authorships": int(flags["n_authorships"].sum()),
            "authorships_without_the_field": int(flags["n_flag_absent"].sum()),
            "flagged_strings": int(strings.drop_duplicates(["pmid", "oa_string_id"]).shape[0]),
        },
        "join": out["join"],
        "leading_countries": reported,
        "headline": rename_ca(headline(out, gs.primary)),
        "us_growth": rename_ca(out["growth"]),
        "material_change": out["material_change"],
        "covered_vs_all": rename_ca(out["covered_vs_all"]),
        "agreement_with_email": {
            "disagreements_network_pooled": out["disagreements_with_email"],
            "note": (
                "OpenAlex may itself use the e-mail address to set the flag, so agreement is "
                "not an independent validation; on a single-country publication both give its "
                "one country by construction, so agreement_multi (multinational ones) is the "
                "informative figure"
            ),
        },
        "openalex_country_codes": out["openalex_codes"],
        "email_proxy_run": email_record,
        "openalex_record": openalex_record,
        "intervals": (
            "Wilson 95% for every share; the growth rates' 95% CI is t-based (log-linear OLS, "
            "analysis_v2_1.growth_fit, as us_growth.json); no resampling, so no seed"
        ),
        "checks": {
            "run_manifest": "the one runs.log records for the validated label",
            "label_tables": "SHA-256 equal to the validated run's inputs_sha256",
            "openalex_archive_and_parse": "SHA-256 equal to the parse manifest's record",
            "chosen_works_and_strings": parse_checked,
            "email_outputs": "SHA-256 equal to the e-mail step's manifest",
            "email_tables_recomputed": email_checked,
            "email_coverage": "equal to the run's corresponding_author_coverage.json",
            "leading_countries": "recomputed, equal to leading_countries.json (reported)",
            "publication_series_counts": checked,
            "us_count_growth": "equal to us_growth.json (whole)",
        },
        "limits": [
            "OpenAlex sets the flag from publisher and Crossref metadata and its own reading of "
            "the article; how it does so is not documented per work, and it may rest on the "
            "e-mail address",
            "the flagged author's strings are joined to our units; a string that joins neither "
            "by key nor by units gives no unit, so a covered publication may rest on some of "
            "the flagged author's strings only (partial_join)",
            "for a single-country publication the ca country equals that country by "
            "construction; the ca share differs from whole counting only through multinational "
            "publications and through which publications are covered",
            "publications outside the network series were not fetched from OpenAlex",
        ],
    }
    tables = {
        name: rename_ca(out[name])
        for name in (
            "coverage_by_year.csv",
            "country_by_year.csv",
            "us_series.csv",
            "agreement_with_email_proxy.csv",
        )
    }
    objs = {"summary.json": summary, **tables}
    script = Path(__file__).resolve()
    rel_script = str(script.relative_to(ROOT))
    watched = [
        rel_script,
        "tests/test_s12_corresponding_author_openalex.py",
        EMAIL_SCRIPT,
        *MODULES,
    ]
    manifest_head = {
        "step": "s12_corresponding_author_openalex (plan A9 and A11; Prof. Benis's suggestion)",
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "script": rel_script,
        "script_sha256": sha(script),
        "commit": s12e.git("rev-parse", "HEAD"),
        "uncommitted_under_checked_paths": s12e.git(
            "status", "--porcelain", "--", *watched
        ).splitlines(),
        "modules_sha256": {m: sha(ROOT / m) for m in (EMAIL_SCRIPT, *MODULES)},
        "deviation": DEVIATION,
        "run": run,
        "inputs_sha256": {
            **{str(v.relative_to(ROOT)): sha(v) for v in paths.values()},
            CONFIG: sha(ROOT / CONFIG),
            cfg["labels"]["protocol"]: sha(ROOT / cfg["labels"]["protocol"]),
            **{v: sha(ROOT / v) for v in RUN_FILES.values()},
            **{v: sha(ROOT / v) for v in OPENALEX_FILES.values()},
            **{v: sha(ROOT / v) for v in EMAIL_FILES.values()},
        },
        "retrieval": "none (the archive retrieved for L3 on 27 Nov 2026 is read; nothing is sent)",
        "seeds": "none (no resampling)",
        "versions": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "scipy": scipy.__version__,
        },
        "scratch": args.out is not None,
    }
    hashes = s12e.write_once(objs, target)
    manifest = {**manifest_head, "outputs_sha256": hashes}
    (target / "manifest.json").write_text(json.dumps(_json_safe(manifest), indent=2) + "\n")
    if args.out is None:
        s12e.make_read_only(target)
    t = summary["threshold"]["pooled"]
    print(
        f"s12 (OpenAlex) written to {target}: coverage {t['coverage']:.1%} "
        f"({t['lo']:.1%}-{t['hi']:.1%}), network series {_label(gs.primary)}; threshold "
        f"{gs.proxy_threshold:.0%} {'met' if t['meets_threshold'] else 'not met'}"
    )


def sha_text(pmids: list[str]) -> str:
    """The parse step's hash of a PMID list (l3d_openalex.pmids_sha)."""
    return hashlib.sha256("\n".join(pmids).encode()).hexdigest()


if __name__ == "__main__":
    main()
