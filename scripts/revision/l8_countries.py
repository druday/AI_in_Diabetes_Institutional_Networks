"""Plan step L8: the country of every labeling unit, written once per stage.

The country comes from the rewritten parser (src/ai_diabetology/geography_v2.py: explicit names
and aliases keyed by ISO 3166-1 alpha-2, no fuzzy matching; the rightmost place the unit text
names is the site). Two stages:

    text_only   the text's country alone, for every unit of data/labels_v2/units.parquet. A
                preview, written before the institution table exists.
    final       plan L8's rule, with --institutions T: a table of unit_id and the registry's
                country (ROR or local registry; --country-column, default country_code). The
                country of the reported site from the text where it can be identified; the
                registry's country where the text names no place, and where it is consistent
                with the text: it is the text's country, or one of the readings the text leaves
                open (an ambiguous place such as "Georgia", or a place settled only by its usual
                reading such as "London"). A registry country that is not consistent with the
                text is a conflict: it is flagged, and the text's label is kept (a country, a
                city's country, or the ambiguous status).

Writes, each under a .partial name, made read-only and renamed (the manifest last):
    data/labels_v2/countries_v2_1/unit_country_<stage>.parquet
        unit_id, country_code, status (resolved, ambiguous, none), source (text, text_city,
        registry, none), evidence, registry_country, conflict, text_country, text_status,
        text_level, text_rule, text_readings, countries_named, multi_site, sites
    outputs_v2/l8_countries/<stage>/
        coverage_by_year.csv   network- and publication-series publications by year: with at
                               least one unit resolved, with every unit resolved, and the same
                               under the submitted parser on the same units
        status_counts.csv      units, occurrences and publications by status, source and level
        compare_submitted.csv  units by how the label moved from the submitted parser
        compare_pairs.csv      every changed (submitted, new) pair with its units and their
                               network-series unit-publication pairs, largest first
        multi_site.csv         units that name two sites in different countries (an L2
                               limit), for the country check and A9
        conflicts.csv          final stage: units whose registry country conflicts with the
                               text, for the country check
        report.md              the summary, the 97% target (proposed) against coverage
        manifest.json          inputs, outputs, script, modules and parser tables (sha256),
                               settings and their hash, commit, library versions, counts

A stage is written once: the script stops if its files exist, and unless everything under
scripts/revision, config and src is committed. --dry-run --out DIR writes the same files under
DIR (mirroring the project layout; DIR must be outside the project), skipping both checks, to
try the script on the real data. No output holds unit texts (they can carry personal names):
units are listed by unit_id, with the matched place words as evidence.

Usage:
    python scripts/revision/l8_countries.py --stage text_only [--dry-run --out DIR]
    python scripts/revision/l8_countries.py --stage final \
        --institutions data/labels_v2/unit_institution.parquet [--country-column country_code]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import geography as submitted  # noqa: E402
from ai_diabetology import geography_v2 as geo  # noqa: E402

UNITS = ROOT / "data/labels_v2/units.parquet"
OCCURRENCES = ROOT / "data/labels_v2/unit_occurrences.parquet"
COHORT = ROOT / "data/labels_v2/cohort.parquet"
LABELS_DIR = Path("data/labels_v2/countries_v2_1")
RECORDS_DIR = Path("outputs_v2/l8_countries")
CLEAN_PATHS = ("scripts/revision", "config", "src")
STAGES = ("text_only", "final")
PRIMARY = (2016, 2025)

SETTINGS: dict[str, Any] = {
    "step": "L8",
    "version": "v2_1",
    "parser": "ai_diabetology.geography_v2: explicit names and aliases keyed by ISO 3166-1 "
    "alpha-2 (XK for Kosovo), whole-word and case-aware, no fuzzy matching",
    "site_rule": "the rightmost place the unit text names is the reported site",
    "site_check": "geography_v2.site_names_country (text_names_country's default), the ROR "
    "second pass's country check: the record's country must be the site's country, or one of "
    "the readings the site leaves open; named by a country name or code, a postal code, or a "
    "state or province (a city alone does not); other countries the text names do not count",
    "final_rule": {
        "rule": "the text's country where the site can be identified; the registry's country "
        "(ROR or local) where the text names no place, and where it is consistent with the text "
        "(the text's country, or one of the readings the text leaves open: an ambiguous site, or "
        "one settled only by its usual reading); a registry country not consistent with the text "
        "is a conflict, flagged, and the text's label is kept (its country, its city's country, "
        "or the ambiguous status)",
        "status": "decided",
        "basis": "the L8 brief (27 Nov 2026: a conflict is flagged and keeps the text country) "
        "and plan L8 (the ROR location where it is consistent with the affiliation); confirmed "
        "by Uday (first author) on 27 Nov 2026 (\"Accept all\")",
    },
    "usual_readings": {
        "readings": {k: v[1] for k, v in sorted(geo.AMBIGUOUS_NAMES.items()) if v[1]},
        "status": "decided",
        "decided_by": "Uday (first author), 27 Nov 2026 (\"Accept all\")",
        "rule": "a name with more than one reading takes the one its context names; with no "
        "context, these names take their usual reading (the others stay ambiguous); in the final "
        "stage a registry country among the other readings replaces the usual one",
    },
    "multi_site": "a unit whose address-ending country mentions name two countries that are not "
    "a territory and its sovereign; flagged and listed, the rightmost site kept",
    "territories": "ISO codes of their own (HK, MO, TW, PR, ...), as ROR records them",
    "coverage": {
        "series": ["network", "publication"],
        "publication_has_country": "at least one of its units resolved",
        "publication_all_resolved": "every one of its units resolved",
        "units_per_publication": "unit_occurrences de-duplicated on pmid and unit_id",
    },
    "target": {
        "share_of_publications_with_a_country": 0.97,
        "status": "proposed",
        "source": "plan L8 (Done when); TASKS L8 marks it proposed",
        "evaluated_on": "network-series publications, all years and 2016-2025",
    },
}


# --------------------------------------------------------------------------------------
# Helpers (the write-once conventions of l3_ror.py)
# --------------------------------------------------------------------------------------


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def settings_sha(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def git(*args: str) -> str:
    """git's output. Stops on any git error: a failed `git status` must never read as clean."""
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        sys.exit(f"git {args[0]} failed (exit {r.returncode}). Run this inside the project.")
    return r.stdout.strip()


def head_commit() -> str:
    commit = git("rev-parse", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        sys.exit("git rev-parse HEAD gave no commit. Stopping.")
    return commit


def tree_dirty() -> bool:
    return bool(git("status", "--porcelain", "--", *CLEAN_PATHS))


def require_clean(what: str) -> None:
    if tree_dirty():
        sys.exit(f"Commit everything under {', '.join(CLEAN_PATHS)} before {what}.")
    head_commit()


def rel(path: Path, base: Path | None = None) -> str:
    """A path as recorded: relative to the project, or to `base` (a dry run's --out); a file
    elsewhere by its name only, so no account path enters a manifest."""
    path = Path(path).resolve()
    for root in (ROOT, base):
        if root is not None and path.is_relative_to(root):
            return str(path.relative_to(root))
    return f"<outside the project>/{path.name}"


def versions() -> dict[str, str]:
    return {
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "pyarrow": pyarrow.__version__,
    }


def partial(path: Path) -> Path:
    return path.with_name(path.name + ".partial")


def publish(paths: list[Path]) -> None:
    """Make each written .partial file read-only and rename it into place, in order (the
    manifest, which marks the stage done, goes last)."""
    for f in paths:
        partial(f).chmod(0o444)
    for f in paths:
        os.replace(partial(f), f)


def targets(stage: str, base: Path) -> dict[str, Path]:
    out = base / RECORDS_DIR / stage
    paths = {
        "labels": base / LABELS_DIR / f"unit_country_{stage}.parquet",
        "coverage": out / "coverage_by_year.csv",
        "status": out / "status_counts.csv",
        "compare": out / "compare_submitted.csv",
        "pairs": out / "compare_pairs.csv",
        "multi_site": out / "multi_site.csv",
    }
    if stage == "final":
        paths["conflicts"] = out / "conflicts.csv"
    return paths | {"report": out / "report.md", "manifest": out / "manifest.json"}


def refuse_existing(paths: dict[str, Path]) -> None:
    """A stage is written once: stop if any of its files, or a .partial left by a stopped run,
    exists."""
    there = [rel(p) for p in paths.values() for q in (p, partial(p)) if q.exists()]
    if there:
        sys.exit(f"The stage has been written already ({', '.join(sorted(set(there)))}). It is "
                 "written once.")


def clear_for_dry_run(paths: dict[str, Path]) -> None:
    for p in paths.values():
        for q in (p, partial(p)):
            if q.exists():
                q.chmod(0o644)
                q.unlink()


# --------------------------------------------------------------------------------------
# Labels
# --------------------------------------------------------------------------------------


def text_labels(units: pd.DataFrame) -> pd.DataFrame:
    """The text's country for each unit: code, status, level, evidence and every country the
    text names."""
    rows = []
    for uid, text in zip(units["unit_id"], units["unit_text"], strict=True):
        r = geo.resolve(text)
        rows.append(
            {
                "unit_id": uid,
                "text_country": r.code,
                "text_status": r.status,
                "text_level": r.level if r.status == "resolved" else None,
                "text_evidence": r.evidence,
                "text_rule": r.rule,
                "text_readings": "|".join(r.readings) or None,
                "countries_named": "|".join(r.named) or None,
                "multi_site": r.multi_site,
                "sites": "|".join(r.sites) or None,
            }
        )
    return pd.DataFrame(rows)


def names_country(level: str | None) -> bool:
    """Whether the deciding mention names a country (a city alone does not)."""
    return level in ("country", "subdivision")


def stage_text_only(t: pd.DataFrame) -> pd.DataFrame:
    src = np.where(
        t["text_status"].ne("resolved"),
        "none",
        np.where(t["text_level"].map(names_country), "text", "text_city"),
    )
    out = pd.DataFrame(
        {
            "unit_id": t["unit_id"],
            "country_code": t["text_country"],
            "status": t["text_status"],
            "source": src,
            "evidence": t["text_evidence"],
            "registry_country": pd.Series([None] * len(t), dtype=object),
            "conflict": pd.array([pd.NA] * len(t), dtype="boolean"),
        }
    )
    return finish(out, t)


def combine(t: pd.DataFrame, registry: pd.Series) -> pd.DataFrame:
    """Plan L8's rule for the final stage (SETTINGS final_rule). `registry` maps unit_id to the
    registry's country (missing or None: no registry country).

    - no registry country: the text's label (source text, text_city, or none);
    - the text names no place: the registry's country;
    - the registry's country is consistent with the text (the text's country, or a reading the
      text leaves open): the text's country where the text names it (source text), else the
      registry's (source registry), no conflict;
    - otherwise a conflict: flagged, and the text's label kept (its country, its city's
      country, or the ambiguous status); the registry's country is recorded beside it."""
    reg = t["unit_id"].map(registry).astype(object)
    reg = reg.where(reg.notna(), None)
    rows = []
    for uid, code, status, level, ev, readings, r in zip(
        t["unit_id"], t["text_country"], t["text_status"], t["text_level"],
        t["text_evidence"], t["text_readings"], reg, strict=True,
    ):
        text_source = "text" if names_country(level) else "text_city"
        if r is None:
            if status == "resolved":
                rows.append((uid, code, "resolved", text_source, ev, None, False))
            else:
                rows.append((uid, None, status, "none", ev, None, False))
        elif status == "none":
            rows.append((uid, r, "resolved", "registry", f"registry {r}; text: {ev}", r, False))
        elif r in str(readings or "").split("|"):
            if status == "resolved" and r == code and names_country(level):
                rows.append((uid, code, "resolved", "text", ev, r, False))
            else:
                rows.append((uid, r, "resolved", "registry", f"registry {r}; text: {ev}", r,
                             False))
        elif status == "resolved":
            rows.append((uid, code, "resolved", text_source,
                         f"conflict, registry {r}; text: {ev}", r, True))
        else:
            rows.append((uid, None, "ambiguous", "none", f"conflict, registry {r}; text: {ev}",
                         r, True))
    out = pd.DataFrame(rows, columns=["unit_id", "country_code", "status", "source", "evidence",
                                      "registry_country", "conflict"])
    out["conflict"] = out["conflict"].astype("boolean")
    return finish(out, t)


def finish(out: pd.DataFrame, t: pd.DataFrame) -> pd.DataFrame:
    extra = t[["unit_id", "text_country", "text_status", "text_level", "text_rule",
               "text_readings", "countries_named", "multi_site", "sites"]]
    out = out.merge(extra, on="unit_id", how="left", validate="one_to_one")
    return out.sort_values("unit_id").reset_index(drop=True)


def read_registry(path: Path, column: str, units: pd.DataFrame) -> pd.Series:
    """unit_id -> the registry's country, one per unit, every unit in the unit table, every code
    a known ISO 3166-1 alpha-2 code (or XK)."""
    reg = pd.read_parquet(path)
    if "unit_id" not in reg or column not in reg:
        sys.exit(f"{rel(path)} needs the columns unit_id and {column}. Stopping.")
    reg = reg[["unit_id", column]].copy()
    # an empty string, NaN or None is no registry country (the ROR tables store "" for an
    # unmatched row); normalized before any row is compared
    col = reg[column].astype(object)
    keep = col.notna() & col.astype(str).str.strip().ne("")
    reg[column] = col.where(keep, None)
    unknown = sorted(set(reg["unit_id"]) - set(units["unit_id"]))
    if unknown:
        sys.exit(f"{len(unknown)} units of {rel(path)} are not in the unit table. Stopping.")
    bad = sorted({c for c in reg[column].dropna() if c not in geo.COUNTRY_NAME})
    if bad:
        sys.exit(f"Registry countries that are not ISO 3166-1 alpha-2 codes: {bad[:20]}. Stopping.")
    countries = reg.dropna(subset=[column]).groupby("unit_id")[column].nunique()
    if (countries > 1).any():
        n = int((countries > 1).sum())
        sys.exit(f"{n} units have more than one registry country. One per unit. Stopping.")
    first = reg.dropna(subset=[column]).drop_duplicates("unit_id").set_index("unit_id")[column]
    ids = pd.Index(reg["unit_id"].drop_duplicates())
    return first.reindex(ids).astype(object).where(lambda x: x.notna(), None)


# --------------------------------------------------------------------------------------
# The submitted parser, on the same units
# --------------------------------------------------------------------------------------

# The submitted parser returns a key of its WHO_REGION_MAP; most read directly in the new table.
SUBMITTED_KEYS = {"usa": "US", "georgia": "GE", "congo": "CG", "lebanon": "LB", "benin": "BJ"}


def submitted_code(name: str | None) -> str | None:
    if not name:
        return None
    if name in SUBMITTED_KEYS:
        return SUBMITTED_KEYS[name]
    entry = geo.NAMES.get(name)
    if entry is None or len(entry.candidates) != 1:
        raise KeyError(f"submitted parser key without an ISO code: {name}")
    return entry.candidates[0]


def submitted_labels(units: pd.DataFrame) -> pd.Series:
    return pd.Series(
        [submitted_code(submitted.extract_country_from_affiliation(x)) for x in units["unit_text"]],
        index=units["unit_id"].to_numpy(),
        dtype=object,
    )


def movement(old: str | None, new: str | None) -> str:
    if old is None and new is None:
        return "none_in_both"
    if old is None:
        return "gained"
    if new is None:
        return "lost"
    return "same" if old == new else "changed"


def compare(labels: pd.DataFrame, old: pd.Series, pubs_per_unit: pd.Series) -> tuple:
    d = pd.DataFrame({"unit_id": labels["unit_id"], "new": labels["country_code"]})
    d["old"] = d["unit_id"].map(old)
    d = d.astype(object).where(d.notna(), None)
    d["move"] = [movement(o, n) for o, n in zip(d["old"], d["new"], strict=True)]
    d["n_pubs"] = d["unit_id"].map(pubs_per_unit).fillna(0).astype(int)
    summary = (
        d.groupby("move")
        .agg(units=("unit_id", "size"), unit_publication_pairs=("n_pubs", "sum"))
        .reindex(["same", "changed", "gained", "lost", "none_in_both"], fill_value=0)
        .reset_index()
    )
    summary["share_of_units"] = summary["units"] / len(d)
    ch = d[d["move"].ne("same") & d["move"].ne("none_in_both")]
    pairs = (
        ch.fillna({"old": "none", "new": "none"})
        .groupby(["old", "new", "move"])
        .agg(units=("unit_id", "size"), unit_publication_pairs=("n_pubs", "sum"))
        .reset_index()
        .sort_values(["units", "old", "new"], ascending=[False, True, True])
        .reset_index(drop=True)
    )
    pairs = pairs.rename(columns={"old": "submitted", "new": "new_parser"})
    return summary, pairs, d


# --------------------------------------------------------------------------------------
# Coverage
# --------------------------------------------------------------------------------------


def publication_units(occ: pd.DataFrame) -> pd.DataFrame:
    p = occ[["pmid", "unit_id"]].drop_duplicates().copy()
    p["pmid"] = p["pmid"].astype(int)
    return p


def network_pubs_per_unit(pu: pd.DataFrame, network: set[int]) -> pd.Series:
    """unit_id -> the number of network-series publications it occurs in."""
    return pu[pu["pmid"].isin(network)].groupby("unit_id")["pmid"].nunique()


def coverage(cohort: pd.DataFrame, pu: pd.DataFrame, resolved: pd.Series,
             old_resolved: pd.Series) -> pd.DataFrame:
    """By series and year: publications, those with units, with at least one unit resolved,
    with every unit resolved, and with at least one under the submitted parser."""
    x = pu.assign(ok=pu["unit_id"].map(resolved).fillna(False).astype(bool),
                  old_ok=pu["unit_id"].map(old_resolved).fillna(False).astype(bool))
    per = x.groupby("pmid").agg(n_units=("unit_id", "size"), any_ok=("ok", "any"),
                                all_ok=("ok", "all"), old_any=("old_ok", "any"))
    frames = []
    for series, flag in (("network", "in_network_series"),
                         ("publication", "in_publication_series")):
        c = cohort.loc[cohort[flag].astype(bool), ["pmid", "year"]].copy()
        c = c.merge(per, left_on="pmid", right_index=True, how="left")
        c["has_units"] = c["n_units"].fillna(0).gt(0)
        for col in ("any_ok", "all_ok", "old_any"):
            c[col] = c[col].astype("boolean").fillna(False).astype(bool) & c["has_units"]
        blocks = [(str(y), g) for y, g in c.groupby("year")]
        lo, hi = PRIMARY
        blocks.append((f"{lo}-{hi}", c[c["year"].between(lo, hi)]))
        blocks.append(("all", c))
        for label, g in blocks:
            n = len(g)
            frames.append(
                {
                    "series": series,
                    "year": label,
                    "publications": n,
                    "with_units": int(g["has_units"].sum()),
                    "with_a_country": int(g["any_ok"].sum()),
                    "share_with_a_country": g["any_ok"].mean() if n else np.nan,
                    "all_units_resolved": int(g["all_ok"].sum()),
                    "share_all_units_resolved": g["all_ok"].mean() if n else np.nan,
                    "submitted_with_a_country": int(g["old_any"].sum()),
                    "submitted_share_with_a_country": g["old_any"].mean() if n else np.nan,
                }
            )
    return pd.DataFrame(frames)


def status_counts(labels: pd.DataFrame, occ: pd.DataFrame, pu: pd.DataFrame,
                  network: set[int]) -> pd.DataFrame:
    occ_n = occ.groupby("unit_id").size()
    pubs_n = network_pubs_per_unit(pu, network)
    d = labels.assign(
        occurrences=labels["unit_id"].map(occ_n).fillna(0).astype(int),
        network_publications=labels["unit_id"].map(pubs_n).fillna(0).astype(int),
        text_level=labels["text_level"].fillna("-"),
        conflict=labels["conflict"].astype(object).where(labels["conflict"].notna(), "n/a"),
    )
    keys = ["status", "source", "text_level", "conflict", "multi_site"]
    g = d.groupby(keys, dropna=False).agg(
        units=("unit_id", "size"),
        occurrences=("occurrences", "sum"),
        unit_publication_pairs=("network_publications", "sum"),
    )
    g = g.reset_index().sort_values("units", ascending=False).reset_index(drop=True)
    g["share_of_units"] = g["units"] / len(d)
    return g


# --------------------------------------------------------------------------------------
# Report and run
# --------------------------------------------------------------------------------------


def unit_list(labels: pd.DataFrame, mask: pd.Series, pubs: pd.Series) -> pd.DataFrame:
    """The units `mask` selects, by unit_id with their labels and evidence (no unit text),
    the most frequent first."""
    cols = ["unit_id", "country_code", "status", "source", "text_country", "text_status",
            "text_level", "text_rule", "text_readings", "registry_country", "conflict", "sites",
            "countries_named", "evidence"]
    d = labels.loc[mask, cols].copy()
    d.insert(1, "network_publications", d["unit_id"].map(pubs).fillna(0).astype(int))
    return d.sort_values(["network_publications", "unit_id"], ascending=[False, True])


def usual_reading_sites(labels: pd.DataFrame) -> pd.Series:
    """Units whose site was settled only by a name's usual reading, by that name."""
    d = labels[labels["text_rule"].eq("default")]
    names = d["evidence"].str.extract(r'"([^"]+)"@', expand=False)
    return names.value_counts()


def pct(x: float) -> str:
    return "n/a" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{100 * x:.1f}%"


def target_check(cov: pd.DataFrame) -> dict[str, Any]:
    t = SETTINGS["target"]["share_of_publications_with_a_country"]
    net = cov[cov["series"].eq("network")].set_index("year")
    out = {"target": t, "status": SETTINGS["target"]["status"]}
    for label in ("all", f"{PRIMARY[0]}-{PRIMARY[1]}"):
        share = float(net.loc[label, "share_with_a_country"])
        out[label] = {"share_with_a_country": share, "meets_target": share >= t}
    years = net.drop(index=["all", f"{PRIMARY[0]}-{PRIMARY[1]}"])
    out["years_below_target"] = [y for y, s in years["share_with_a_country"].items() if s < t]
    return out


def report(stage: str, labels: pd.DataFrame, cov: pd.DataFrame, summary: pd.DataFrame,
           pairs: pd.DataFrame, tgt: dict[str, Any], dry_run: bool) -> str:
    n = len(labels)
    st = labels["status"].value_counts()
    src = labels["source"].value_counts()
    net = cov[cov["series"].eq("network")].set_index("year")
    primary = f"{PRIMARY[0]}-{PRIMARY[1]}"
    lines = [
        f"# L8 unit country labels: stage {stage}" + (" (dry run)" if dry_run else ""),
        "",
        "Parser: `src/ai_diabetology/geography_v2.py` (explicit names and aliases, no fuzzy "
        "matching; the rightmost place named is the site)."
        + (" Text only: the registry is not used; a preview, not a finding." if
           stage == "text_only" else " Final: plan L8's rule with the registry country."),
        "",
        "## Units",
        "",
        f"- Units: {n:,}",
    ]
    for s in ("resolved", "ambiguous", "none"):
        lines.append(f"- {s}: {int(st.get(s, 0)):,} ({pct(st.get(s, 0) / n)})")
    for s in ("text", "text_city", "registry", "none"):
        if s in src:
            lines.append(f"- source {s}: {int(src[s]):,}")
    if stage == "final":
        lines.append(f"- conflicts flagged: {int(labels['conflict'].fillna(False).sum()):,} "
                     "(listed in conflicts.csv)")
    lines.append(f"- units naming two sites in different countries (multi_site): "
                 f"{int(labels['multi_site'].sum()):,} (listed in multi_site.csv; the rightmost "
                 "site is kept)")
    usual = usual_reading_sites(labels)
    lines.append(
        f"- sites settled only by a name's usual reading (decided defaults): {int(usual.sum()):,}"
        + (" (" + ", ".join(f"{k} {v}" for k, v in usual.head(12).items()) + ")"
           if len(usual) else "")
    )
    lines += [
        "",
        "## Coverage, network-series publications",
        "",
        "| | publications | with a country | every unit resolved | submitted parser, same "
        "units |",
        "|---|---:|---:|---:|---:|",
    ]
    for y in [*[str(y) for y in range(PRIMARY[0], PRIMARY[1] + 1)], primary, "all"]:
        if y in net.index:
            r = net.loc[y]
            lines.append(
                f"| {y} | {int(r['publications']):,} | {pct(r['share_with_a_country'])} | "
                f"{pct(r['share_all_units_resolved'])} | "
                f"{pct(r['submitted_share_with_a_country'])} |"
            )
    lines += [
        "",
        f"Target (plan L8, **{tgt['status']}**): at least {pct(tgt['target'])} of publications "
        f"with a country. All years: {pct(tgt['all']['share_with_a_country'])} "
        f"({'met' if tgt['all']['meets_target'] else 'not met'}); {primary}: "
        f"{pct(tgt[primary]['share_with_a_country'])} "
        f"({'met' if tgt[primary]['meets_target'] else 'not met'}). Years below: "
        f"{', '.join(tgt['years_below_target']) or 'none'}. All years are in "
        "coverage_by_year.csv.",
        "",
        "## Against the submitted parser (same units)",
        "",
        "The submitted parser read raw strings; here both read the same cleaned units, so the "
        "e-mail fault is not in this comparison.",
        "",
        "| movement | units | share |",
        "|---|---:|---:|",
    ]
    for _, r in summary.iterrows():
        lines.append(f"| {r['move']} | {int(r['units']):,} | {pct(r['share_of_units'])} |")
    lines += ["", "Largest changed pairs (submitted -> new):", "",
              "| submitted | new | units | unit-publication pairs |", "|---|---|---:|---:|"]
    for _, r in pairs.head(25).iterrows():
        lines.append(f"| {r['submitted']} | {r['new_parser']} | {int(r['units']):,} | "
                     f"{int(r['unit_publication_pairs']):,} |")
    return "\n".join(lines) + "\n"


def run(stage: str, base: Path, institutions: Path | None, column: str, dry_run: bool) -> dict:
    paths = targets(stage, base)
    if stage == "final" and institutions is None:
        sys.exit("The final stage needs --institutions (unit_id and the registry country).")
    if dry_run:
        clear_for_dry_run(paths)
    else:
        refuse_existing(paths)
        require_clean(f"writing the {stage} country labels")
        if institutions is not None and not Path(institutions).resolve().is_relative_to(ROOT):
            sys.exit("The registry table must be a project file (data/labels_v2/...). Stopping.")
    units = pd.read_parquet(UNITS, columns=["unit_id", "unit_text"])
    if units["unit_id"].duplicated().any():
        sys.exit("The unit table holds a unit twice. Stopping.")
    occ = pd.read_parquet(OCCURRENCES, columns=["pmid", "unit_id"])
    cohort = pd.read_parquet(COHORT, columns=["pmid", "year", "in_network_series",
                                              "in_publication_series"])
    t = text_labels(units)
    inputs = [UNITS, OCCURRENCES, COHORT]
    if stage == "final":
        labels = combine(t, read_registry(institutions, column, units))
        inputs.append(institutions)
    else:
        labels = stage_text_only(t)

    pu = publication_units(occ)
    network = set(cohort.loc[cohort["in_network_series"].astype(bool), "pmid"].astype(int))
    old = submitted_labels(units)
    pubs_per_unit = network_pubs_per_unit(pu, network)
    summary, pairs, _ = compare(labels, old, pubs_per_unit)
    resolved = labels.set_index("unit_id")["status"].eq("resolved")
    cov = coverage(cohort, pu, resolved, old.notna())
    tgt = target_check(cov)
    counts = status_counts(labels, occ, pu, network)

    for p in paths.values():
        p.parent.mkdir(parents=True, exist_ok=True)
    labels.to_parquet(partial(paths["labels"]), index=False)
    cov.to_csv(partial(paths["coverage"]), index=False)
    counts.to_csv(partial(paths["status"]), index=False)
    summary.to_csv(partial(paths["compare"]), index=False)
    pairs.to_csv(partial(paths["pairs"]), index=False)
    unit_list(labels, labels["multi_site"].astype(bool), pubs_per_unit).to_csv(
        partial(paths["multi_site"]), index=False)
    if "conflicts" in paths:
        unit_list(labels, labels["conflict"].fillna(False).astype(bool), pubs_per_unit).to_csv(
            partial(paths["conflicts"]), index=False)
    partial(paths["report"]).write_text(report(stage, labels, cov, summary, pairs, tgt, dry_run))
    written = [k for k in paths if k != "manifest"]
    out_base = base if dry_run else None
    usual = usual_reading_sites(labels)
    manifest = {
        "step": "L8",
        "stage": stage,
        "dry_run": dry_run,
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": head_commit(),
        "tree_dirty": tree_dirty(),
        "settings": SETTINGS,
        "settings_sha256": settings_sha(SETTINGS),
        "parser_tables_sha256": geo.table_sha256(),
        "registry_column": column if stage == "final" else None,
        "inputs_sha256": {rel(p): sha(p) for p in inputs},
        "outputs_sha256": {rel(paths[k], out_base): sha(partial(paths[k])) for k in written},
        "outputs_relative_to": "the dry run's --out" if dry_run else "the project",
        "script": rel(Path(__file__)),
        "script_sha256": sha(Path(__file__)),
        "modules_sha256": {rel(Path(m.__file__)): sha(Path(m.__file__)) for m in (geo, submitted)},
        "versions": versions(),
        "counts": {
            "units": len(labels),
            "by_status": labels["status"].value_counts().to_dict(),
            "by_source": labels["source"].value_counts().to_dict(),
            "conflicts": int(labels["conflict"].fillna(False).sum()),
            "multi_site": int(labels["multi_site"].sum()),
            "site_by_usual_reading": int(usual.sum()),
            "by_text_rule": labels["text_rule"].fillna("none").value_counts().to_dict(),
            "compared_with_submitted": dict(zip(summary["move"], summary["units"].astype(int),
                                                strict=True)),
        },
        "target": tgt,
    }
    partial(paths["manifest"]).write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    publish([paths[k] for k in written] + [paths["manifest"]])
    return manifest


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--stage", choices=STAGES, required=True)
    ap.add_argument("--institutions", type=Path, help="final stage: unit_id and registry country")
    ap.add_argument("--country-column", default="country_code")
    ap.add_argument("--dry-run", action="store_true", help="write under --out, no checks")
    ap.add_argument("--out", type=Path, help="with --dry-run: the folder to write under")
    a = ap.parse_args(argv)
    if a.dry_run != (a.out is not None):
        sys.exit("--dry-run and --out go together.")
    base = ROOT
    if a.dry_run:
        base = a.out.resolve()
        if base.is_relative_to(ROOT):
            sys.exit("A dry run writes outside the project (its data, outputs, frozen folders "
                     "and code alike).")
    if a.stage == "text_only" and a.institutions is not None:
        sys.exit("--institutions belongs to the final stage.")
    inst = a.institutions.resolve() if a.institutions else None
    m = run(a.stage, base, inst, a.country_column, a.dry_run)
    print(json.dumps({"stage": m["stage"], "dry_run": m["dry_run"], "counts": m["counts"],
                      "target": m["target"]}, indent=1, default=str))


if __name__ == "__main__":
    main()
