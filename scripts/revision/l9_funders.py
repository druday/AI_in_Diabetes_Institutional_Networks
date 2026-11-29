"""Plan step L9: re-derive the funder labels under the revised rule, once.

The rule is `ai_diabetology.funding_v2` (its docstring states it: whole words only, PubMed's grant
country used where recorded, the identity of each matched US federal agency checked, wrapped
MEDLINE grant lines joined back). The submitted rule (`ai_diabetology.funding`) is read only for
the comparison, unchanged.

For every cohort publication (data/labels_v2/cohort.parquet), the grant entries are read from the
raw MEDLINE record (for a PMID of a May retrieval, the first May retrieval that returned it; for
an L1 addition, the L1 retrieval, as l1_build_cohort.py) and classified.

Written once:
    data/labels_v2/funders_v2_1/publication_funding.parquet  one row per cohort PMID: pmid, year,
        in_publication_series, in_network_series, category, category_detail, mixed,
        mixed_entries, n_grants (awards), n_grant_entries, n_grant_lines, agencies,
        us_federal_agencies, grant_countries, has_us_nonfederal, nih_number_only
    data/labels_v2/funders_v2_1/grant_entries.parquet         one row per distinct grant entry,
        with its award index within the publication (-1 if not counted)
    outputs_v2/l9_funders/
        category_counts.csv          categories (and the detail) by series
        by_year.csv                  grant reporting and categories by year, by series
        grant_country.csv            grant entries by PubMed's grant country (publication series)
        grant_country_by_year.csv    the same by year
        agencies.csv                 US federal agencies named (most specific per entry)
        identity_rejections.csv      federal-name matches the identity check rejected, by reason
        comparison_submitted.csv     submitted category x new category, May cohort
        comparison_reasons.csv       why publications changed category
        agency_list.csv              the rule's agency list (Supplementary Method S4)
        check_items.jsonl            the funder check sample (see below)
        check_ids.txt                its PMIDs, in item order
        coverage.json                counts behind every table
        report.md                    the summary
        manifest.json                sha256 of every input and output, commit, versions, settings
                                     hash (written last)

The check sample: n grant-bearing publications of the publication series drawn at random with
the seed of config/institutions_l3b_v2_1.yaml (checks.funders), each with its raw GR lines, the
entries as read and the assigned category, for the later check by the AI reader; the human_n of
them for the human check are drawn from the sample's PMIDs with human_seed and marked
in_human_check. No model is called here.

Production needs everything under scripts/revision, config and src committed, and refuses if any
output (or a .partial left by a stopped write) exists, both before the build and again before
writing. Every output is written under a .partial name, made read-only and linked into place
(a link fails if the target exists, so a concurrent run cannot overwrite), the manifest last.

Usage:
    python scripts/revision/l9_funders.py
    python scripts/revision/l9_funders.py --dry-run --out DIR [--settings FILE]
        the same outputs under DIR (outside the project), without the clean-tree and write-once
        checks; --settings reads the check settings from another copy of the settings file
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import funding as submitted  # noqa: E402
from ai_diabetology import funding_v2 as fv  # noqa: E402

RETRIEVALS = [
    ROOT / "data/raw/pubmed_records_ai_diabetes_1972_2012.jsonl",
    ROOT / "data/raw/pubmed_records_ai_diabetes_2022_2025.jsonl",
    ROOT / "data/raw_v2/pubmed_records_block2_missing_69.jsonl",
]
COHORT = ROOT / "data/labels_v2/cohort.parquet"
MAY = ROOT / "data/processed/publications.parquet"
PROTOCOL = ROOT / "config/protocol.yaml"
SETTINGS = ROOT / "config/institutions_l3b_v2_1.yaml"
LABELS = Path("data/labels_v2/funders_v2_1")
RECORDS = Path("outputs_v2/l9_funders")
CLEAN_PATHS = ("scripts/revision", "config", "src")
SERIES = {"publication": "in_publication_series", "network": "in_network_series"}
SUBMITTED_NAMES = {
    submitted.FUNDING_US_FEDERAL: fv.CATEGORY_US_FEDERAL,
    submitted.FUNDING_NON_US: fv.CATEGORY_OTHER,
    submitted.FUNDING_NONE: fv.CATEGORY_NONE,
}
OUTPUT_NAMES = {
    "publication_funding": LABELS / "publication_funding.parquet",
    "grant_entries": LABELS / "grant_entries.parquet",
    "category_counts": RECORDS / "category_counts.csv",
    "by_year": RECORDS / "by_year.csv",
    "grant_country": RECORDS / "grant_country.csv",
    "grant_country_by_year": RECORDS / "grant_country_by_year.csv",
    "agencies": RECORDS / "agencies.csv",
    "identity_rejections": RECORDS / "identity_rejections.csv",
    "comparison_submitted": RECORDS / "comparison_submitted.csv",
    "comparison_reasons": RECORDS / "comparison_reasons.csv",
    "agency_list": RECORDS / "agency_list.csv",
    "check_items": RECORDS / "check_items.jsonl",
    "check_ids": RECORDS / "check_ids.txt",
    "coverage": RECORDS / "coverage.json",
    "report": RECORDS / "report.md",
}
MANIFEST = RECORDS / "manifest.json"


# --- write-once conventions (as l3_ror.py) ---------------------------------------------------


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def settings_sha(block: Any) -> str:
    return hashlib.sha256(json.dumps(block, sort_keys=True, default=str).encode()).hexdigest()


def git(*args: str) -> str:
    """git's output. Stops on any git error: a failed `git status` must never read as clean."""
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        sys.exit(
            f"git {args[0]} failed (exit {r.returncode}). Run this inside the project's work tree."
        )
    return r.stdout.strip()


def head_commit() -> str:
    commit = git("rev-parse", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        sys.exit("git rev-parse HEAD gave no commit. Stopping.")
    return commit


def require_clean(what: str) -> None:
    if git("status", "--porcelain", "--", *CLEAN_PATHS):
        sys.exit(f"Commit everything under {', '.join(CLEAN_PATHS)} before {what}.")
    head_commit()


def rel(path: Path) -> str:
    path = Path(path).resolve()
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def versions() -> dict[str, str]:
    return {
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "pyarrow": pyarrow.__version__,
        "pyyaml": yaml.__version__,
    }


def partial(path: Path) -> Path:
    return path.with_name(path.name + ".partial")


def publish(paths: list[Path]) -> None:
    """Make each written .partial file read-only and move it into place, in the order given
    (the manifest last). The move is a hard link plus unlink, not a rename: a link fails if the
    target exists, so an output written meanwhile by another run is never overwritten."""
    for f in paths:
        partial(f).chmod(0o444)
    for f in paths:
        try:
            os.link(partial(f), f)
        except FileExistsError:
            sys.exit(f"{rel(f)} appeared while this run was writing (write-once). Stopping.")
        os.unlink(partial(f))


def destinations(base: Path) -> tuple[dict[str, Path], Path]:
    return {k: base / v for k, v in OUTPUT_NAMES.items()}, base / MANIFEST


def refuse_existing(paths: Iterable[Path]) -> None:
    there = [rel(p) for p in paths if p.exists() or partial(p).exists()]
    if there:
        sys.exit(
            "Already written (write-once), or a .partial left by a stopped write: "
            f"{', '.join(there)}. Stopping."
        )


def load_settings(path: Path = SETTINGS) -> dict[str, Any]:
    try:
        cfg = yaml.safe_load(Path(path).read_text())
    except yaml.YAMLError as err:
        sys.exit(f"{rel(Path(path))} is not valid YAML ({str(err).splitlines()[0]}). Stopping.")
    if cfg.get("status") != "decided":
        sys.exit(f"{Path(path).name} reads status: {cfg.get('status')}, not decided. Stopping.")
    block = (cfg.get("checks") or {}).get("funders")
    need = ("n", "seed", "human_n", "human_seed")
    if not isinstance(block, dict) or any(not isinstance(block.get(k), int) for k in need):
        sys.exit(f"{Path(path).name}: checks.funders needs integer {', '.join(need)}. Stopping.")
    if not 0 < block["human_n"] <= block["n"]:
        sys.exit("checks.funders: human_n must be between 1 and n. Stopping.")
    return {
        "funders": dict(block),
        "reader_model": (cfg.get("checks") or {}).get("reader_model"),
    }


# --- inputs ----------------------------------------------------------------------------------


def read_records(files: Iterable[Path]) -> tuple[dict[str, dict], dict[str, int]]:
    """Records by PMID, the first retrieval's copy kept; and counts (copies, GR disagreements)."""
    records: dict[str, dict] = {}
    counts = Counter()
    for path in files:
        with Path(path).open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                rec = json.loads(line)
                pmid = str(rec.get("PMID", "")).strip()
                if not pmid:
                    continue
                counts["lines"] += 1
                if pmid in records:
                    counts["later_copies"] += 1
                    if fv.gr_lines(records[pmid]) != fv.gr_lines(rec):
                        counts["later_copies_gr_differs"] += 1
                else:
                    records[pmid] = rec
    counts["unique_pmids"] = len(records)
    return records, dict(counts)


def as_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, np.ndarray):
        return value.tolist()
    return list(value)


def frozen_entries(value: Any) -> list[dict]:
    """The submitted table's grant_entries cell (a JSON string in the frozen parquet)."""
    if isinstance(value, str):
        return json.loads(value) if value.strip() else []
    return as_list(value)


# --- the labels ------------------------------------------------------------------------------


def label(records: dict[str, dict], cohort: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The publication table and the grant-entry table for every cohort PMID."""
    missing = [p for p in cohort["pmid"].astype(str) if p not in records]
    if missing:
        sys.exit(f"{len(missing)} cohort PMIDs have no raw record (e.g. {missing[:3]}). Stopping.")
    pubs, ents = [], []
    for row in cohort.itertuples(index=False):
        rec = records[str(row.pmid)]
        lines = fv.gr_lines(rec)
        entries = fv.grant_entries(lines)
        pf = fv.classify_publication(entries)
        pubs.append(
            {
                "pmid": int(row.pmid),
                "year": int(row.year),
                "in_publication_series": bool(row.in_publication_series),
                "in_network_series": bool(row.in_network_series),
                "category": pf.category,
                "category_detail": pf.category_detail,
                "mixed": pf.mixed,
                "mixed_entries": pf.mixed_entries,
                "n_grants": pf.n_grants,
                "n_grant_entries": pf.n_grant_entries,
                "n_grant_lines": len(lines),
                "agencies": list(pf.agencies),
                "us_federal_agencies": list(pf.us_federal_agencies),
                "grant_countries": list(pf.grant_countries),
                "has_us_nonfederal": pf.has_us_nonfederal,
                "nih_number_only": pf.nih_number_only,
            }
        )
        for i, (e, award) in enumerate(zip(entries, pf.award_of, strict=True), start=1):
            ents.append({"pmid": int(row.pmid), "entry": i, "award": award, **e.as_row()})
    pub = pd.DataFrame(pubs).sort_values("pmid", kind="stable").reset_index(drop=True)
    cols = ["pmid", "entry", "award", *fv.EntryResult.__dataclass_fields__]
    ent = pd.DataFrame(ents, columns=cols)
    ent = ent.sort_values(["pmid", "entry"], kind="stable").reset_index(drop=True)
    return pub, ent


# --- descriptive tables ----------------------------------------------------------------------


def category_counts(pub: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for series, col in SERIES.items():
        s = pub.loc[pub[col]]
        for level, values in (("category", fv.CATEGORIES), ("category_detail",
                                                             fv.CATEGORY_DETAILS)):
            for v in values:
                n = int((s[level] == v).sum())
                rows.append(
                    {"series": series, "level": level, "value": v, "n": n,
                     "share": n / len(s) if len(s) else np.nan, "n_series": len(s)}
                )
    return pd.DataFrame(rows)


def by_year(pub: pd.DataFrame, ent: pd.DataFrame) -> pd.DataFrame:
    counted = ent.loc[ent["counted"]]
    with_country = set(counted.loc[counted["country"].ne(""), "pmid"])
    rows = []
    for series, col in SERIES.items():
        s = pub.loc[pub[col]]
        for year, g in s.groupby("year"):
            n = len(g)
            n_grant = int(g["n_grants"].gt(0).sum())
            n_fed = int(g["category"].eq(fv.CATEGORY_US_FEDERAL).sum())
            rows.append(
                {
                    "series": series,
                    "year": int(year),
                    "n_pubs": n,
                    "n_with_grant": n_grant,
                    "share_with_grant": n_grant / n,
                    "n_us_federal": n_fed,
                    "n_non_us_or_international": int(g["category"].eq(fv.CATEGORY_OTHER).sum()),
                    "n_no_grant_recorded": int(g["category"].eq(fv.CATEGORY_NONE).sum()),
                    "share_us_federal": n_fed / n,
                    "share_us_federal_of_grant_bearing": n_fed / n_grant if n_grant else np.nan,
                    "n_mixed": int(g["mixed"].sum()),
                    "n_mixed_entries": int(g["mixed_entries"].sum()),
                    "n_with_grant_country_recorded": int(g["pmid"].isin(with_country).sum()),
                    "mean_grants_with_grant": float(g.loc[g["n_grants"].gt(0), "n_grants"].mean())
                    if n_grant
                    else np.nan,
                }
            )
    return pd.DataFrame(rows)


def _country_label(country: str) -> str:
    return country if country else "(not recorded)"


def grant_country(pub: pd.DataFrame, ent: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Counted grant entries of the publication series by PubMed's grant country; and by year
    and country class."""
    ps = pub.loc[pub["in_publication_series"], ["pmid", "year"]]
    e = ent.loc[ent["counted"]].merge(ps, on="pmid", how="inner")
    e = e.assign(grant_country=e["country"].map(_country_label))
    total = len(e)
    t1 = (
        e.groupby("grant_country")
        .agg(
            n_entries=("pmid", "size"),
            n_pubs=("pmid", "nunique"),
            n_us_federal_entries=("us_federal", "sum"),
        )
        .reset_index()
        .sort_values(["n_entries", "grant_country"], ascending=[False, True])
    )
    t1["share_of_entries"] = t1["n_entries"] / total if total else np.nan
    t2 = (
        e.groupby(["year", "country_class"])
        .agg(n_entries=("pmid", "size"), n_pubs=("pmid", "nunique"))
        .reset_index()
    )
    per_year = e.groupby("year")["pmid"].size().rename("n_entries_year")
    t2 = t2.merge(per_year, on="year")
    t2["share_of_year_entries"] = t2["n_entries"] / t2["n_entries_year"]
    return t1.reset_index(drop=True), t2


def agencies(pub: pd.DataFrame, ent: pd.DataFrame) -> pd.DataFrame:
    ps = set(pub.loc[pub["in_publication_series"], "pmid"])
    e = ent.loc[ent["us_federal"] & ent["pmid"].isin(ps)]
    dept = {a.key: a.department for a in fv.US_FEDERAL_AGENCIES}
    name = {a.key: a.name for a in fv.US_FEDERAL_AGENCIES}
    t = (
        e.groupby("federal_primary")
        .agg(n_entries=("pmid", "size"), n_pubs=("pmid", "nunique"))
        .reset_index()
        .rename(columns={"federal_primary": "agency"})
    )
    t.insert(1, "name", t["agency"].map(name))
    t.insert(2, "department", t["agency"].map(dept))
    return t.sort_values(["n_pubs", "agency"], ascending=[False, True]).reset_index(drop=True)


def identity_rejections(ent: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for r in ent.loc[ent["rejected_matches"].map(len).gt(0)].itertuples(index=False):
        for x in r.rejected_matches:
            key, reason = x.split(":", 1)
            rows.append(
                {"agency": key, "reason": reason.split(":", 1)[0], "detail": reason,
                 "pmid": r.pmid, "entry_country_class": r.country_class,
                 "entry_us_federal": r.us_federal}
            )
    if not rows:
        return pd.DataFrame(
            columns=["agency", "reason", "n_entries", "n_pubs", "n_entries_still_us_federal"]
        )
    d = pd.DataFrame(rows)
    return (
        d.groupby(["agency", "reason"])
        .agg(
            n_entries=("pmid", "size"),
            n_pubs=("pmid", "nunique"),
            n_entries_still_us_federal=("entry_us_federal", "sum"),
        )
        .reset_index()
        .sort_values(["n_entries", "agency"], ascending=[False, True])
        .reset_index(drop=True)
    )


# --- comparison with the submitted rule ------------------------------------------------------


def submitted_config(protocol: dict[str, Any]) -> dict[str, Any]:
    return {**submitted.default_funding_config(), **(protocol.get("funding") or {})}


def _word(kw: str, text: str) -> bool:
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", text))


def submitted_triggers(entries: list[dict], keywords: list[str]) -> tuple[set[str], set[str]]:
    """The submitted keywords that made its entries US federal: those found only inside longer
    words, and those found as whole words (case-insensitive, as the submitted rule read text)."""
    sub, word = set(), set()
    for e in entries:
        if not submitted._is_us_federal(e, keywords):
            continue
        text = " ".join(str(e.get(k, "")) for k in ("raw", "agency", "country")).lower()
        for kw in keywords:
            if kw in text:
                (word if _word(kw, text) else sub).add(kw)
    return sub - word, word


def _new_disposition(kw: str, new_entries: pd.DataFrame) -> str:
    """How the new rule read the entries holding a whole-word submitted keyword."""
    hits = new_entries.loc[new_entries["text"].str.lower().map(lambda t: _word(kw, t))]
    if hits.empty:
        return "entry read differently (rejoined lines)"
    reasons = []
    for r in hits.itertuples(index=False):
        if r.country_class == fv.COUNTRY_FOREIGN:
            reasons.append(f"grant country {r.country}")
        elif len(r.rejected_matches):
            kinds = sorted({x.split(":")[1] for x in r.rejected_matches})
            reasons.append("identity check: " + ", ".join(kinds))
        elif not r.counted:
            reasons.append("not a grant (placeholder or no-funding statement)")
        else:
            reasons.append("not a US federal agency name or acronym in the new list")
    return Counter(reasons).most_common(1)[0][0]


def compare_submitted(
    pub: pd.DataFrame, ent: pd.DataFrame, may: pd.DataFrame, protocol: dict[str, Any]
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    cfg = submitted_config(protocol)
    keywords = [str(k).strip().lower() for k in cfg["us_federal_keywords"] if str(k).strip()]
    may = may.assign(pmid=may["pmid"].astype(int))
    recomputed = [
        submitted.classify_funding(frozen_entries(g), cfg)[0] for g in may["grant_entries"]
    ]
    reproduced = int((pd.Series(recomputed, index=may.index) == may["funding_category"]).sum())
    m = may[["pmid", "funding_category", "grant_entries"]].merge(
        pub[["pmid", "category", "in_publication_series", "in_network_series"]],
        on="pmid",
        how="left",
        validate="one_to_one",
    )
    not_in_new = int(m["category"].isna().sum())
    m = m.loc[m["category"].notna()].copy()
    m["submitted"] = m["funding_category"].map(SUBMITTED_NAMES)
    cross = (
        m.groupby(["submitted", "category"]).size().rename("n").reset_index()
        .rename(columns={"category": "new"})
    )
    cross["changed"] = cross["submitted"] != cross["new"]
    ent_by = dict(tuple(ent.groupby("pmid")))
    empty = ent.iloc[0:0]
    rows = []
    for r in m.loc[m["submitted"] != m["category"]].itertuples(index=False):
        transition = f"{r.submitted} -> {r.category}"
        new_e = ent_by.get(r.pmid, empty)
        reasons: list[str] = []
        if r.submitted == fv.CATEGORY_US_FEDERAL:
            sub, word = submitted_triggers(frozen_entries(r.grant_entries), keywords)
            reasons += [f"'{kw}' only inside a longer word" for kw in sorted(sub)]
            reasons += [f"'{kw}' as a word: {_new_disposition(kw, new_e)}" for kw in sorted(word)]
            if not reasons:
                reasons = ["submitted hint rule (US text plus an agency fragment)"]
        elif r.category == fv.CATEGORY_US_FEDERAL:
            keys = sorted(set(new_e.loc[new_e["us_federal"], "federal_primary"]))
            reasons = [f"agency named, missed by the submitted list: {k}" for k in keys]
        elif r.category == fv.CATEGORY_NONE:
            reasons = ["only a placeholder or a no-funding statement"]
        else:
            reasons = ["grant lines read differently"]
        for i, reason in enumerate(reasons):
            rows.append({"transition": transition, "reason": reason, "pmid": r.pmid,
                         "primary": i == 0})
    if rows:
        d = pd.DataFrame(rows)
        reasons_t = (
            d.groupby(["transition", "reason"])
            .agg(n_pubs=("pmid", "nunique"), n_pubs_primary=("primary", "sum"))
            .reset_index()
            .sort_values(["transition", "n_pubs", "reason"], ascending=[True, False, True])
            .reset_index(drop=True)
        )
    else:
        reasons_t = pd.DataFrame(columns=["transition", "reason", "n_pubs", "n_pubs_primary"])
    sub_us = m["submitted"].eq(fv.CATEGORY_US_FEDERAL)
    summary = {
        "may_publications": len(may),
        "submitted_rule_reproduced": reproduced,
        "submitted_rule_not_reproduced": len(may) - reproduced,
        "may_not_in_cohort": not_in_new,
        "compared": len(m),
        "changed": int((m["submitted"] != m["category"]).sum()),
        "by_transition": {
            f"{a} -> {b}": int(n)
            for (a, b), n in m.loc[m["submitted"] != m["category"]]
            .groupby(["submitted", "category"]).size().items()
        },
        "submitted_us_federal": int(sub_us.sum()),
        "submitted_us_federal_still_us_federal": int(
            (sub_us & m["category"].eq(fv.CATEGORY_US_FEDERAL)).sum()
        ),
        "submitted_us_federal_now_other": int(
            (sub_us & ~m["category"].eq(fv.CATEGORY_US_FEDERAL)).sum()
        ),
    }
    if summary["submitted_us_federal"]:
        summary["share_of_submitted_us_federal_now_other"] = (
            summary["submitted_us_federal_now_other"] / summary["submitted_us_federal"]
        )
    yr = m.merge(pub[["pmid", "year"]], on="pmid")
    y25 = yr.loc[yr["year"].eq(2025) & yr["submitted"].eq(fv.CATEGORY_US_FEDERAL)]
    summary["submitted_us_federal_2025"] = len(y25)
    summary["submitted_us_federal_2025_now_other"] = int(
        (~y25["category"].eq(fv.CATEGORY_US_FEDERAL)).sum()
    )
    return cross, reasons_t, summary


# --- the check sample ------------------------------------------------------------------------


def draw(pool: list[int], n: int, seed: int) -> list[int]:
    """n PMIDs at random without replacement from the sorted pool, in the order drawn."""
    pool = sorted(pool)
    if len(pool) < n:
        sys.exit(f"Cannot draw {n} from a pool of {len(pool)}. Stopping.")
    return [int(x) for x in pd.Series(pool).sample(n=n, random_state=seed, replace=False)]


def check_items(
    pub: pd.DataFrame, ent: pd.DataFrame, records: dict[str, dict], block: dict[str, int]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    frame = pub.loc[pub["in_publication_series"] & pub["n_grants"].gt(0), "pmid"].tolist()
    ids = draw(frame, block["n"], block["seed"])
    human = set(draw(ids, block["human_n"], block["human_seed"]))
    by_pmid = pub.set_index("pmid")
    ent_by = dict(tuple(ent.groupby("pmid")))
    keep = ["text", "grant_id", "acronym", "agency", "country", "counted", "us_federal",
            "federal_matches", "rejected_matches", "award", "decision"]
    items = []
    for i, pmid in enumerate(ids, start=1):
        rec = records[str(pmid)]
        p = by_pmid.loc[pmid]
        es = ent_by[pmid][keep].to_dict("records")
        for e in es:
            e["federal_matches"] = as_list(e["federal_matches"])
            e["rejected_matches"] = as_list(e["rejected_matches"])
        items.append(
            {
                "item": i,
                "pmid": int(pmid),
                "year": int(p["year"]),
                "title": fv.normalize_text(rec.get("TI", "")),
                "journal": fv.normalize_text(rec.get("TA", "")),
                "grant_lines": fv.gr_lines(rec),
                "entries": es,
                "category": p["category"],
                "category_detail": p["category_detail"],
                "us_federal_agencies": as_list(p["us_federal_agencies"]),
                "grant_countries": as_list(p["grant_countries"]),
                "in_human_check": pmid in human,
            }
        )
    record = {
        "frame": "publication series, at least one grant recorded",
        "frame_size": len(frame),
        "n": block["n"],
        "seed": block["seed"],
        "human_n": block["human_n"],
        "human_seed": block["human_seed"],
        "method": "pandas Series(sorted frame).sample(n, random_state=seed); the human check "
        "the same draw from the sample's PMIDs",
        "by_category": dict(Counter(it["category"] for it in items)),
    }
    return items, record


# --- coverage and report ---------------------------------------------------------------------


def coverage(
    pub: pd.DataFrame, ent: pd.DataFrame, raw_counts: dict[str, int], cohort: pd.DataFrame
) -> dict[str, Any]:
    ps = pub.loc[pub["in_publication_series"]]
    e_ps = ent.loc[ent["pmid"].isin(set(ps["pmid"]))]
    return {
        "raw": raw_counts,
        "cohort_pmids": len(cohort),
        "series_sizes": {k: int(pub[c].sum()) for k, c in SERIES.items()},
        "grant_lines": int(pub["n_grant_lines"].sum()),
        "entries_distinct": len(ent),
        "entries_joined_from_wrapped_lines": int(ent["n_lines"].gt(1).sum()),
        "entries_duplicated_in_record": int(ent["n_copies"].gt(1).sum()),
        "entries_incomplete": int((~ent["complete"]).sum()),
        "entries_placeholder": int(ent["is_placeholder"].sum()),
        "entries_no_funding_statement": int(ent["is_no_funding_statement"].sum()),
        "entries_counted": int(ent["counted"].sum()),
        "entries_us_federal": int(ent["us_federal"].sum()),
        "entries_by_country_class": {
            k: int(v) for k, v in ent.loc[ent["counted"], "country_class"].value_counts().items()
        },
        "entries_by_decision": {k: int(v) for k, v in ent["decision"].value_counts().items()},
        "publication_series": {
            "n": len(ps),
            "with_grant": int(ps["n_grants"].gt(0).sum()),
            "by_category": {k: int((ps["category"] == k).sum()) for k in fv.CATEGORIES},
            "by_category_detail": {
                k: int((ps["category_detail"] == k).sum()) for k in fv.CATEGORY_DETAILS
            },
            "mixed": int(ps["mixed"].sum()),
            "mixed_entries": int(ps["mixed_entries"].sum()),
            "awards": int(ps["n_grants"].sum()),
            "has_us_nonfederal": int(ps["has_us_nonfederal"].sum()),
            "has_us_nonfederal_in_non_us_category": int(
                (ps["has_us_nonfederal"] & ps["category"].eq(fv.CATEGORY_OTHER)).sum()
            ),
            "nih_number_only": int(ps["nih_number_only"].sum()),
            "entries_counted": int(e_ps["counted"].sum()),
            "entries_merged_into_an_award": int(e_ps["counted"].sum() - ps["n_grants"].sum()),
        },
    }


def md_table(t: pd.DataFrame) -> str:
    cols = list(t.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in t.itertuples(index=False):
        cells = [f"{v:.3f}" if isinstance(v, float) else str(v) for v in r]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def report(
    cov: dict[str, Any], counts: pd.DataFrame, comp: dict[str, Any], reasons: pd.DataFrame,
    draw_record: dict[str, Any], meta: dict[str, Any],
) -> str:
    c = counts.loc[counts["level"].eq("category_detail")].copy()
    c["share"] = c["share"].round(4)
    top = reasons.sort_values("n_pubs_primary", ascending=False).head(12)
    ps = cov["publication_series"]
    return "\n".join(
        [
            "# L9 funder labels (rule " + fv.RULE_VERSION + ")",
            "",
            f"Written {meta['built_at']} by scripts/revision/l9_funders.py, commit "
            f"{meta['commit'][:10]}; {'dry run' if meta['dry_run'] else 'production run'}; "
            f"tree {'clean' if meta['tree_clean'] else 'not clean'} under "
            f"{', '.join(CLEAN_PATHS)}. Rule fingerprint {meta['rule_fingerprint'][:12]}.",
            "",
            "## Categories",
            "",
            md_table(c[["series", "value", "n", "share", "n_series"]]),
            "",
            f"Publication series: {ps['with_grant']} of {ps['n']} publications have a grant "
            f"recorded in PubMed; {ps['mixed']} US federal publications also carry another award "
            f"({ps['mixed_entries']} counted by entries, before the publisher's copies of an NIH "
            f"award are merged with NLM's; {ps['entries_merged_into_an_award']} entries were "
            f"merged); {ps['has_us_nonfederal_in_non_us_category']} in the non-US or "
            "international category carry an identified US non-federal grant (the category "
            "holds every grant-bearing publication without a US federal grant, US non-federal "
            f"funders included); {ps['nih_number_only']} have an NIH-format grant number but "
            "name no federal agency.",
            "",
            "## Against the submitted rule (May cohort)",
            "",
            f"The submitted rule, re-run from the frozen grant entries, reproduces "
            f"{comp['submitted_rule_reproduced']} of {comp['may_publications']} submitted "
            f"labels. {comp['changed']} of {comp['compared']} publications change category. Of "
            f"the {comp['submitted_us_federal']} the submitted rule labeled US federal, "
            f"{comp['submitted_us_federal_now_other']} are not US federal under the new rule "
            f"({comp['submitted_us_federal_2025_now_other']} of "
            f"{comp['submitted_us_federal_2025']} in 2025).",
            "",
            "\n".join(f"- {k}: {v}" for k, v in comp["by_transition"].items()),
            "",
            "Top reasons (each publication counted once, under its first reason):",
            "",
            md_table(top[["transition", "reason", "n_pubs_primary", "n_pubs"]]),
            "",
            "## Grant field",
            "",
            f"{cov['grant_lines']} GR lines; {cov['entries_distinct']} distinct entries after "
            f"{cov['entries_joined_from_wrapped_lines']} wrapped entries were joined back; "
            f"{cov['entries_placeholder']} placeholders and "
            f"{cov['entries_no_funding_statement']} no-funding statements are not counted as "
            "grants. Entries by PubMed grant country class: "
            + ", ".join(f"{k} {v}" for k, v in cov["entries_by_country_class"].items())
            + ".",
            "",
            "Caution: grant_country.csv counts grant entries by PubMed's grant-country field, "
            "which NLM fills mainly for the funders it curates (most of them US agencies); a "
            "publisher-supplied grant has no country. It is not grant reporting by the "
            "publication's country (plan L9 and A10); that table needs the L8 country labels "
            "(a join on pmid with publication_funding.parquet).",
            "",
            "Grant text in grant_entries.parquet and check_items.jsonl is kept as PubMed records "
            "it and can hold investigators' names; whether the public release keeps it is "
            "decided at L10.",
            "",
            "## Check sample",
            "",
            f"{draw_record['n']} of {draw_record['frame_size']} grant-bearing publications of "
            f"the publication series (seed {draw_record['seed']}); {draw_record['human_n']} "
            f"of them marked for the human check (seed {draw_record['human_seed']}). "
            "By category: "
            + ", ".join(f"{k} {v}" for k, v in draw_record["by_category"].items())
            + ".",
            "",
        ]
    )


# --- main ------------------------------------------------------------------------------------


def writers(tables: dict[str, Any]) -> dict[str, Callable[[Path], None]]:
    def parquet(df: pd.DataFrame) -> Callable[[Path], None]:
        return lambda p: df.to_parquet(p, index=False)

    def csv(df: pd.DataFrame) -> Callable[[Path], None]:
        return lambda p: df.to_csv(p, index=False)

    def text(s: str) -> Callable[[Path], None]:
        return lambda p: p.write_text(s, encoding="utf-8")

    def jsonl(items: list[dict]) -> Callable[[Path], None]:
        body = "".join(json.dumps(it, ensure_ascii=False, default=str) + "\n" for it in items)
        return text(body)

    out: dict[str, Callable[[Path], None]] = {}
    for k, v in tables.items():
        if k in ("publication_funding", "grant_entries"):
            out[k] = parquet(v)
        elif k == "check_items":
            out[k] = jsonl(v)
        elif k == "check_ids":
            out[k] = text("".join(f"{x}\n" for x in v))
        elif k == "coverage":
            out[k] = text(json.dumps(v, indent=2, default=str) + "\n")
        elif k == "report":
            out[k] = text(v)
        else:
            out[k] = csv(v)
    return out


def build(settings: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    records, raw_counts = read_records(RETRIEVALS)
    cohort = pd.read_parquet(COHORT)
    may = pd.read_parquet(MAY, columns=["pmid", "funding_category", "grant_entries"])
    protocol = yaml.safe_load(PROTOCOL.read_text())
    pub, ent = label(records, cohort)
    counts = category_counts(pub)
    gc, gcy = grant_country(pub, ent)
    cross, reasons, comp = compare_submitted(pub, ent, may, protocol)
    items, draw_record = check_items(pub, ent, records, settings["funders"])
    cov = coverage(pub, ent, raw_counts, cohort)
    cov["comparison"] = comp
    cov["check_draw"] = draw_record
    tables = {
        "publication_funding": pub,
        "grant_entries": ent,
        "category_counts": counts,
        "by_year": by_year(pub, ent),
        "grant_country": gc,
        "grant_country_by_year": gcy,
        "agencies": agencies(pub, ent),
        "identity_rejections": identity_rejections(ent),
        "comparison_submitted": cross,
        "comparison_reasons": reasons,
        "agency_list": pd.DataFrame(fv.agency_table()),
        "check_items": items,
        "check_ids": [it["pmid"] for it in items],
        "coverage": cov,
    }
    extra = {"counts": counts, "comp": comp, "reasons": reasons, "draw": draw_record, "cov": cov}
    return tables, extra


def inputs(settings_path: Path) -> list[Path]:
    return [*RETRIEVALS, COHORT, MAY, PROTOCOL, settings_path]


def run(dry_run: bool, out: Path | None, settings_path: Path | None = None) -> dict[str, Any]:
    if dry_run:
        if out is None:
            sys.exit("--dry-run needs --out DIR (outside the project folder).")
        base = Path(out).resolve()
        if base.is_relative_to(ROOT):
            sys.exit("--out must be outside the project folder. Stopping.")
    else:
        if out is not None or settings_path is not None:
            sys.exit("--out and --settings are for --dry-run only. Stopping.")
        base = ROOT
    settings_path = SETTINGS if settings_path is None else Path(settings_path).resolve()
    dests, manifest_path = destinations(base)
    if not dry_run:
        refuse_existing([*dests.values(), manifest_path])
        require_clean("writing the L9 funder labels")
    settings = load_settings(settings_path)
    commit = head_commit()
    status = git("status", "--porcelain", "--", *CLEAN_PATHS)
    in_sha = {rel(p): sha(p) for p in inputs(settings_path)}
    here = Path(__file__).resolve()
    meta = {
        "step": "L9 funder labels",
        "rule_version": fv.RULE_VERSION,
        "rule_fingerprint": fv.rule_fingerprint(),
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "dry_run": dry_run,
        "commit": commit,
        "tree_clean": not status,
        "script": rel(here),
        "script_sha256": sha(here),
        "modules_sha256": {
            rel(Path(fv.__file__)): sha(Path(fv.__file__)),
            rel(Path(submitted.__file__)): sha(Path(submitted.__file__)),
        },
        "inputs_sha256": in_sha,
        "settings": {
            "file": rel(settings_path),
            "block": "checks.funders",
            "values": settings["funders"],
            "sha256": settings_sha(settings["funders"]),
            "reader_model": settings["reader_model"],
        },
        "versions": versions(),
    }
    tables, extra = build(settings)
    tables["report"] = report(
        extra["cov"], extra["counts"], extra["comp"], extra["reasons"], extra["draw"], meta
    )
    if {rel(p): sha(p) for p in inputs(settings_path)} != in_sha:
        sys.exit("An input changed while the labels were built. Stopping; nothing written.")
    if not dry_run:
        # again, just before writing: another run may have written meanwhile
        refuse_existing([*dests.values(), manifest_path])
    w = writers(tables)
    for key, path in dests.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if dry_run and partial(path).exists():
            partial(path).unlink()
        w[key](partial(path))
    manifest = {
        **meta,
        "outputs_sha256": {str(OUTPUT_NAMES[k]): sha(partial(p)) for k, p in dests.items()},
        "counts": {
            "publication_series": extra["cov"]["publication_series"]["by_category"],
            "changed_vs_submitted": extra["comp"]["changed"],
            "check_items": len(tables["check_items"]),
        },
        "complete": True,
    }
    if dry_run and partial(manifest_path).exists():
        partial(manifest_path).unlink()
    partial(manifest_path).write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    if dry_run:
        for p in [*dests.values(), manifest_path]:
            if p.exists():
                p.chmod(0o644)
                p.unlink()
    publish([*dests.values(), manifest_path])
    return manifest


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--settings", type=Path, help="dry run only: another copy of the settings")
    args = ap.parse_args(argv)
    m = run(args.dry_run, args.out, args.settings)
    print(json.dumps({"counts": m["counts"], "dry_run": m["dry_run"]}, indent=2))


if __name__ == "__main__":
    main()
