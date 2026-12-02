#!/usr/bin/env python3
"""Manuscript v11: one interactive explorer of the collaboration networks, by institution and by
standardized unit.

Replaces the submitted per-period pyvis files (outputs/networks_html/ and
outputs/networks_html_funding/, drawn on raw affiliation strings; frozen, superseded) with one
standalone page with two views of the same publications:

- the institution view: nodes are institutions (ROR or the local registry), ties institutions
  sharing a publication, weight 1/(k - 1) per pair for a publication with k institutions. The
  networks are rebuilt with network_v2_1 exactly as the validated institution-level run built
  them (node_map, publication_nodes, build_window, network_row, institution_table, edge_table;
  funding strata by geofund_v2_1.funding_strata), for the five periods and the pooled 2016-2025
  window, each whole and by funding stratum (24 views). The build stops unless every view's
  counts and metrics equal the run's (a3_network/network_by_window.csv,
  a10_funding/network_by_stratum.csv) and each period's institution table equals
  a3_network/institutions_by_period.csv. Unchanged from the v10 page;
- the unit view (v11; Uday, 30 Nov 2026: "when it's at a unit level, it is like a standardized
  unit"): nodes are the standardized units of rules v2 (config/units_std_v2.yaml, frozen by its
  lock; data/labels_v2/units_std/v2/, built by scripts/revision/unit_std_build.py): the units of
  one institution whose names are one after normalization, shown by their most frequent
  spelling, with their members' majority domain. Units that name no department (V23) and units
  without an institution are not nodes (S1, S6). Ties are standardized units sharing a
  publication, weight 1/(n - 1) per pair for a publication with n standardized units. Every
  unit view is the standardized-unit network network_v2_1 builds with the node set swapped
  (network_explorer.std_unit_node_map -> publication_nodes, build_window, network_row,
  edge_table, institution_table); the build stops unless, for every window and funding
  stratum, the nodes, the publications of each node, the ties, their weights and publication
  counts, strength, components, the largest component, isolates and the publications equal
  that network (network_explorer.compare_unit_view). When the unit-level run
  (outputs_v2/analysis_v2_1/units_std_v2/) exists, its network tables are compared too. The
  v10 page drew the cleaned but unstandardized units (data/labels_v2/units.parquet), so one
  department written three ways was three nodes.

Every input file read here must have the sha256 the institution run's manifest records
(outputs_v2/analysis_v2_1/institutions_validated/MANIFEST.json), and the run tables compared
against must have the manifest's output sha256. The standardized-unit tables must have the
sha256 their build's manifest records (outputs_v2/unit_std/v2/manifest.json), the rules file
the sha256 its lock records, and the inputs both builds share must be the same files.

Layouts (network_explorer.structured_layout; seeds fixed): Louvain communities (networkx,
weighted), each connected component laid out on its own, the large ones in two levels with every
community in its own disc (LinLog ForceAtlas2 with hub dissuasion places the discs, which are
then pushed apart). Institution views: the largest component in the middle and the other
components and the isolates on rings around it as separate cliques; one layout per view, periods
turned onto the pooled view and strata onto their window. Unit views: the components packed in a
grid, largest first, left to right and top to bottom (most are one publication's clique, which
rings would pack too tightly to read); one layout per window (the strata show the window's
positions and communities), and a second one with each institution's units drawn together
(grouped_layout). The page can run ForceAtlas2 live from these positions (a web worker written
into the page; LinLog attraction, the mean tie weighted 1). The page draws ties inside a
community clearly and ties between communities faintly. "Show its units" lays out one
institution's standardized units and their partner units in the browser by ForceAtlas2 on their
ties (or, arranged by institution, each partner institution's units in a group around the
middle).

Per institution the page also shows the domain mix of its units' final codes (audit overrides
applied; the cleaned units, V23 included, as the institution-level run counts them): for each
code and analysis group A-H, the number of the view's publications in which the institution has
a unit of it, its dominant group and its dominant domain code (network_explorer.dominant). Its
list of units is its standardized units with their publications in the view. A standardized
unit is shown by its display name (S7; with its site after a comma when named sites split its
name, S4), its institution, its domain (S5), its number of member units and of written forms
(the distinct spellings of its members' names, unit_std.draw_key), listed in its panel.
check.json holds the values the page must reproduce, per institution view and per unit view
(scripts/revision/check_network_explorer.mjs), with a digest of every standardized unit's
institution, domain and counts and of every unit view's nodes.

Displayed names pass network_explorer.display_unit_text (author tags, correspondence notes and
personal names removed) with three arguments (v11 review, 30 Nov 2026): the authors of the
unit's own publications (FAU and AU of data/raw, read-only), whose names are removed (a bare name
withheld, a name before a unit word or in a trailing quote cut); the gazetteer (every city and
region of the ROR dump, the institutions' cities) and the institution's own names and acronyms,
which are never read as a surname in parentheses. A unit that is the institution itself is shown
by the institution's name (S7). The build stops when two units of one institution show one name
made from different names (unless an author's name was removed) or a shown text holds a name of
an author of the unit's publications; check.json carries SHA-256 digests of every cohort
author's folded full name and lists the spans kept (eponyms, places, institution names). ROR
acronyms are shown without their language tags. No model calls and no network access; the page
loads sigma.js 2.4.0 and graphology 0.25.4 from cdnjs (jsDelivr as fallback) unless --vendor DIR
holds graphology.umd.min.js and sigma.min.js, which are then inlined so the page works offline.
The data are embedded gzip-compressed and base64-encoded: one blob for the institution views, the
units and the publications, unpacked when the page opens, and one per window for the unit
layouts, unpacked when that unit view is first opened.

Usage:
    python scripts/revision/build_network_explorer.py [--run DIR] [--units-run DIR] [--out DIR]
        [--vendor DIR] [--no-artifact-page]
Writes (into --out, default manuscript_v11/network_explorer/; manuscript_v7/ and v10/ are kept
as they are):
    network_explorer.html, network_explorer.artifact.html (not with --no-artifact-page, the
    release build: the page without its document skeleton, for a claude.ai artifact; a stale
    copy from an earlier build is removed), check.json, build_manifest.json,
    data/views.csv, data/nodes.parquet, data/edges.parquet, data/institutions.parquet,
    data/units.parquet (the standardized units), data/unit_views.csv, data/unit_nodes.parquet,
    data/unit_ties.parquet
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import io
import json
import re
import subprocess
import sys
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import geofund_v2_1 as gf  # noqa: E402
from ai_diabetology import network_explorer as ne  # noqa: E402
from ai_diabetology import network_v2_1 as nw  # noqa: E402
from ai_diabetology.analysis_v2_1 import label_codes  # noqa: E402
from ai_diabetology.geography_v2 import COUNTRY_NAME  # noqa: E402

RUN_DEFAULT = ROOT / "outputs_v2/analysis_v2_1/institutions_validated"
OUT_DEFAULT = ROOT / "manuscript_v11/network_explorer"  # v7 and v10 copies are kept as built
UNITS_RUN_DEFAULT = ROOT / "outputs_v2/analysis_v2_1/units_std_v2"
STD_DATA = ROOT / "data/labels_v2/units_std/v2"
STD_MANIFEST = ROOT / "outputs_v2/unit_std/v2/manifest.json"
STD_RULES = ROOT / "config/units_std_v2.yaml"
STD_LOCK = ROOT / "config/units_std_v2.lock.json"
RAW = ROOT / "data/raw"  # the PubMed records (read-only): the cohort's author names
TEMPLATE = ROOT / "scripts/revision/network_explorer_template.html"
ANALYSIS_YAML = ROOT / "config/analysis_v2_1.yaml"
CODEBOOK_PROMPT = ROOT / "config/prompts/codebook_v2_1_prompt.md"
CODEBOOK_DRAFT = ROOT / "docs/revision/codebook_v2_draft.md"
SEED = 20261128
POOLED = (2016, 2025)
STRATA = list(nw.FUNDING_STRATA)
STRATUM_LABELS = ["All publications", "US federal", "Non-US or international", "No grant recorded"]
CODES = [f"V{i:02d}" for i in range(1, 24)] + ["UNRESOLVED"]
GROUPS = list("ABCDEFGH")
DOMAIN_CODES = CODES[:22]  # V01-V22; V23 (unit not specified) and UNRESOLVED are not domains
CODE_LETTERS = "abcdefghijklmnopqrstuv"  # check.json: one letter per domain code, "-" for none
REGIONS = list(gf.WHO_REGIONS)
ROUTES = ["direct_id", "first_round", "offline_ror", "local", "not_identifiable"]
ROUTE_LABELS = [
    "ROR ID in the affiliation",
    "ROR affiliation match",
    "ROR dump, offline match",
    "Local registry",
    "Not identifiable",
]
# The standard name of an analysis group where the codebook draft's differs
# (docs/revision/TERMINOLOGY_V10.md: group C is always "clinical medicine"; the draft's "Other
# clinical medicine" reached the v7 page's highlight-by-group control).
GROUP_NAME_STANDARD = {"C": "Clinical medicine"}
TOP_COMMUNITIES = 10  # communities named in the legend
MINW = (0, 0.05, 0.1, 0.25, 0.5, 1, 2, 5)  # the page's minimum tie weight steps
MINW_DEFAULT = 2  # 0.1: ties from one publication with more than 11 nodes are hidden at first
LAYOUT_NOTE = (
    "Louvain communities (networkx, weighted, resolution 1); each connected component laid out "
    "on its own, those of more than 160 nodes in two levels: every community in its own disc, "
    "laid out by ForceAtlas2 (large communities split again, up to three levels), the discs "
    "placed by a LinLog ForceAtlas2 with hub dissuasion on the graph of communities and pushed "
    "apart until none overlap. Institution views: the largest component in the middle, the "
    "other components and the isolates on rings around it. Unit views: the components in a "
    "grid, largest first, left to right and top to bottom (most are the clique of one "
    f"publication's units). Seed {SEED}."
)
LIBS = {
    "graphology": (
        "graphology.umd.min.js",
        [
            "https://cdnjs.cloudflare.com/ajax/libs/graphology/0.25.4/graphology.umd.min.js",
            "https://cdn.jsdelivr.net/npm/graphology@0.25.4/dist/graphology.umd.min.js",
        ],
    ),
    "sigma": (
        "sigma.min.js",
        [
            "https://cdnjs.cloudflare.com/ajax/libs/sigma.js/2.4.0/sigma.min.js",
            "https://cdn.jsdelivr.net/npm/sigma@2.4.0/build/sigma.min.js",
        ],
    ),
}
# the run's metrics the page shows or checks
VIEW_METRICS = (
    "n_publications_network_series",
    "n_publications_no_institution",
    "n_rows",
    "n_rows_k2plus",
    "n_institutions",
    "n_isolates",
    "n_edges",
    "total_weight",
    "density",
    "mean_partners",
    "median_partners",
    "n_components",
    "lcc_size",
    "lcc_share",
    "second_component_size",
    "transitivity",
    "n_units_unidentified",
    "n_publications_with_unidentified",
)


class BuildError(RuntimeError):
    pass


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_pages(out: Path, head: str, body: str, artifact: bool = True) -> tuple[Path, Path | None]:
    """The standalone page and, unless artifact is False, the same page without the document
    skeleton, for publishing as a Claude artifact (the artifact host adds the skeleton, charset
    and viewport). Without it, a copy left by an earlier build is removed, so the folder holds
    only what the manifest lists."""
    standalone = (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        f"{head}</head>\n<body>\n{body}</body>\n</html>\n"
    )
    out.mkdir(parents=True, exist_ok=True)
    page = out / "network_explorer.html"
    page.write_text(standalone, encoding="utf-8")
    artifact_page = out / "network_explorer.artifact.html"
    if not artifact:
        artifact_page.unlink(missing_ok=True)
        return page, None
    artifact_page.write_text(head + body, encoding="utf-8")
    return page, artifact_page


def page_fields(page: Path, artifact_page: Path | None, out: Path | None = None) -> dict:
    """The manifest's page entries; artifact_page only when that variant was written. Paths as
    out_rel gives them (relative to the repository, or to out when out lies outside it)."""
    fields = {"page": out_rel(page, out), "page_bytes": page.stat().st_size}
    if artifact_page is not None:
        fields["artifact_page"] = out_rel(artifact_page, out)
    return fields


def hashed_outputs(out: Path, page: Path, artifact_page: Path | None) -> list[Path]:
    """The files whose SHA-256 the manifest records: the pages written, check.json, data/."""
    pages = [page] if artifact_page is None else [page, artifact_page]
    return [*pages, out / "check.json", *sorted((out / "data").iterdir())]


def rel(path: Path) -> str:
    """The path relative to the repository, or absolute when it lies outside (a test build)."""
    p = path.resolve()
    return str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)


def out_rel(path: Path, out: Path | None = None) -> str:
    """An output's path for the manifest: relative to the repository when --out lies inside it
    (as the shipped manifest records), else relative to --out. Fault (29 Nov 2026): a build with
    --out outside the repository wrote absolute paths, with the home folder, into
    build_manifest.json."""
    p = path.resolve()
    if p.is_relative_to(ROOT) or out is None:
        return rel(p)
    o = out.resolve()
    return p.relative_to(o).as_posix() if p.is_relative_to(o) else rel(p)


DUMP_RECORD = (
    "the ROR data dump v2.16, published by ROR (doi:10.5281/zenodo.24378467); it is not "
    "redistributed with this release"
)


def require_dump(path: Path) -> None:
    """Stops with the place to get the ROR dump from when it is not at its path. Fault (29 Nov
    2026): a public clone has no dump, and the build ended in a raw FileNotFoundError."""
    if not path.is_file():
        raise BuildError(
            f"The ROR dump is missing: {rel(path)}. The build needs {DUMP_RECORD}; place the zip "
            "at data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip."
        )


def git_head() -> str:
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return out.stdout.strip()


# --------------------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------------------


def input_paths(cfg: dict) -> dict[str, Path]:
    il = cfg["institution_level"]["inputs"]
    return {
        "labels": ROOT / cfg["labels"]["run"],
        "overrides": ROOT / cfg["labels"]["human_audit"]["overrides"],
        "units": ROOT / "data/labels_v2/units.parquet",
        "occurrences": ROOT / "data/labels_v2/unit_occurrences.parquet",
        "cohort": ROOT / cfg["cohort"]["table"],
        "institutions": ROOT / il["institutions"],
        "local_registry": ROOT / il["local_registry"],
        "ror_dump": ROOT / il["ror_dump"],
        "funding": ROOT / il["funding"],
    }


RUN_TABLES = (
    "a1_a2_counts/periods.csv",
    "a3_network/network_by_window.csv",
    "a10_funding/network_by_stratum.csv",
    "a3_network/institutions_by_period.csv",
    "a13_within_between/pairs_by_window.csv",
)


def check_inputs(run: Path, paths: dict[str, Path]) -> dict[str, Any]:
    """Every input and run table has the sha256 the run's manifest records."""
    man_path = run / "MANIFEST.json"
    man = json.loads(man_path.read_text())
    if man.get("stage") != "institutions" or man.get("label") != "validated":
        raise BuildError(f"{man_path} is not the validated institution-level run.")
    problems = []
    inputs = {}
    for path in paths.values():
        r = rel(path)
        got = sha(path)
        inputs[r] = got
        if man["inputs_sha256"].get(r) != got:
            problems.append(f"{r} differs from the run's input")
    if man["analysis_protocol"]["sha256"] != sha(ANALYSIS_YAML):
        problems.append("config/analysis_v2_1.yaml differs from the run's protocol")
    tables = {}
    for t in RUN_TABLES:
        got = sha(run / t)
        tables[t] = got
        if man["outputs_sha256"].get(t) != got:
            problems.append(f"{t} differs from the run's output")
    if problems:
        raise BuildError("Inputs are not the run's: " + "; ".join(problems))
    return {
        "run": rel(run),
        "manifest_sha256": sha(man_path),
        "commit": man["commit"],
        "created_at": man["created_at"],
        "label": man["label"],
        "inputs_sha256": inputs,
        "run_tables_sha256": tables,
    }


STD_TABLES = ("std_units.parquet", "std_unit_table.parquet")


def check_std_inputs(record: dict, std_data: Path = STD_DATA) -> dict[str, Any]:
    """The standardized-unit tables are the ones their build recorded, built under the frozen
    rules, from the same inputs as the institution run. Fault (30 Nov 2026): the unit view must
    show the standardized units of rules v2; a table rebuilt under other rules, or from other
    labels or institution matches than the run's, would draw another network than the
    unit-level analysis."""
    man = json.loads(STD_MANIFEST.read_text())
    lock = json.loads(STD_LOCK.read_text())
    problems = []
    rules_sha = sha(STD_RULES)
    if not (rules_sha == lock["sha256"] == man["rules_sha256"] == man["lock"]["sha256"]):
        problems.append(f"{rel(STD_RULES)} is not the frozen rules its lock and build record")
    tables = {}
    for name in STD_TABLES:
        path = std_data / name
        got = sha(path)
        tables[rel(path)] = got
        if man["outputs_sha256"].get(rel(path)) != got:
            problems.append(f"{rel(path)} differs from the standardized-unit build's output")
    shared = sorted(set(man["inputs_sha256"]) & set(record["inputs_sha256"]))
    for r in shared:
        if man["inputs_sha256"][r] != record["inputs_sha256"][r]:
            problems.append(f"{r}: the standardized units were built from another file")
    if len(shared) < 6:
        problems.append(f"only {len(shared)} inputs are shared with the institution run")
    if problems:
        raise BuildError("Standardized units: " + "; ".join(problems))
    return {
        "manifest": rel(STD_MANIFEST),
        "manifest_sha256": sha(STD_MANIFEST),
        "rules": rel(STD_RULES),
        "rules_sha256": rules_sha,
        "lock": rel(STD_LOCK),
        "lock_sha256": sha(STD_LOCK),
        "build_commit": man["commit"],
        "tables_sha256": tables,
        "inputs_shared_with_run": shared,
    }


UNITS_RUN_TABLES = ("a3_network/network_by_window.csv", "a10_funding/network_by_stratum.csv")


def units_run_tables(units_run: Path, std: dict) -> dict[str, Any] | None:
    """The unit-level run's network tables, when that run exists and was built from these
    standardized-unit tables; None when it does not exist yet."""
    man_path = units_run / "MANIFEST.json"
    if not man_path.is_file():
        return None
    man = json.loads(man_path.read_text())
    ins = man.get("inputs_sha256", {})
    for r, digest in std["tables_sha256"].items():
        if r in ins and ins[r] != digest:
            raise BuildError(f"The unit-level run {rel(units_run)} read another {r}.")
    out: dict[str, Any] = {
        "run": rel(units_run),
        "manifest_sha256": sha(man_path),
        "commit": man.get("commit"),
        "tables": {},
    }
    for t in UNITS_RUN_TABLES:
        path = units_run / t
        if path.is_file():
            if man.get("outputs_sha256", {}).get(t) not in (None, sha(path)):
                raise BuildError(f"{rel(path)} differs from its run's manifest.")
            out["tables"][t] = run_names(pd.read_csv(path))
    return out


# the unit-level run names a network's nodes "nodes" (network_v2_1 says "institutions")
RUN_COLUMN_NAMES = {
    "n_nodes": "n_institutions",
    "n_publications_no_node": "n_publications_no_institution",
    "n_units_not_node": "n_units_unidentified",
    "n_occurrences_not_node": "n_occurrences_unidentified",
    "n_publications_with_not_node": "n_publications_with_unidentified",
}


def run_names(t: pd.DataFrame) -> pd.DataFrame:
    """The unit-level run's table with network_v2_1's column names, standardized-unit rows only
    (the run's network_by_window.csv holds every level of the four-level table). Fault (30 Nov
    2026): the first comparison found four rows per window, one per level, and none of the
    node counts under network_v2_1's names."""
    if "level" in t.columns:
        t = t.loc[t["level"] == "standardized_units"]
    return t.rename(columns=RUN_COLUMN_NAMES).reset_index(drop=True)


def code_and_group_names(cfg: dict) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    names = {}
    for line in CODEBOOK_PROMPT.read_text().splitlines():
        m = re.match(r"^\| (V\d\d) \| ([^|]+?) \| (.+?) \|$", line)
        if m:
            names[m.group(1)] = m.group(2).strip()
    names["UNRESOLVED"] = "Unresolved"
    group_names = dict(re.findall(r"\|\s*([A-H])\. ([^|]+?)\s*\|", CODEBOOK_DRAFT.read_text()))
    group_names.update(GROUP_NAME_STANDARD)
    group_of = {c: g for g, cs in cfg["groups"].items() for c in cs}
    missing = [c for c in CODES if c not in names] + [g for g in GROUPS if g not in group_names]
    if missing:
        raise BuildError(f"Names missing for {missing}.")
    return names, group_names, group_of


def read_dump_csv(path: Path) -> pd.DataFrame:
    """The ROR dump's CSV (in the same zip as the JSON the run read): display name, acronyms,
    types and the first location's subdivision, by bare ROR ID."""
    with zipfile.ZipFile(path) as z:
        name = [n for n in z.namelist() if n.endswith(".csv")]
        if len(name) != 1:
            raise BuildError(f"The dump zip holds {len(name)} CSV files, not one.")
        d = pd.read_csv(io.BytesIO(z.read(name[0])), dtype=str, keep_default_na=False)
    first = lambda s: s.str.split(";").str[0].str.strip()  # noqa: E731
    return pd.DataFrame(
        {
            "ror_id": d["id"].str.replace("https://ror.org/", "", regex=False),
            "display": d["names.types.ror_display"].str.strip(),
            # entries are "lang: ACRONYM" joined by ";" ("no_lang_code: BUH; en: HUB"): the
            # language tags are dropped
            "acronyms": d["names.types.acronym"]
            .str.replace(r"(?:^|(?<=;))\s*[a-z]{2,3}(?:_[a-z]+)*\s*:\s*", "", regex=True)
            .str.replace(r"\s*;\s*", ", ", regex=True)
            .str.strip(),
            "types": d["types"].str.replace(";", ",").str.strip(),
            "admin1": first(d["locations.geonames_details.country_subdivision_name"]),
            # every name (display, label, alias, acronym; language tags dropped), ";"-joined
            "names_all": (
                d["names.types.ror_display"]
                + ";"
                + d["names.types.label"]
                + ";"
                + d["names.types.alias"]
                + ";"
                + d["names.types.acronym"]
            ).str.replace(r"(?:^|(?<=;))\s*[a-z]{2,3}(?:_[a-z]+)*\s*:\s*", "", regex=True),
            # every location's city and region, ";"-joined (the gazetteer unit_std reads from
            # the same dump's JSON)
            "places": d["locations.geonames_details.name"]
            + ";"
            + d["locations.geonames_details.country_subdivision_name"],
        }
    ).set_index("ror_id")


def read_authors(raw: Path = RAW) -> tuple[dict[int, ne.PersonNames], ne.PersonNames, dict]:
    """The authors of every PubMed record in data/raw (read-only): per PMID their full names
    (FAU, "Surname, Forename") and short names (AU, surnames), folded
    (network_explorer.person_names_from_authors); all of them together; and the files read
    with their sha256. Fault (v11 review, 30 Nov 2026): rule S2 took an author's name as the
    unit name in 14 standardized units, and display_unit_text did not catch it."""
    files = sorted(raw.glob("*.jsonl"))
    if not files:
        raise BuildError(f"No PubMed records under {rel(raw)}.")
    by_pmid: dict[int, ne.PersonNames] = {}
    for f in files:
        with f.open(encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                pm = int(r["PMID"])
                one = ne.person_names_from_authors(r.get("FAU") or [], r.get("AU") or [])
                by_pmid[pm] = ne.PersonNames.union([by_pmid[pm], one]) if pm in by_pmid else one
    record = {"files_sha256": {rel(f): sha(f) for f in files}, "records": len(by_pmid)}
    return by_pmid, ne.PersonNames.union(by_pmid.values()), record


def name_sha(key: str) -> str:
    """check.json's digest of a folded full name (network_explorer.name_key)."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def who_region(code: Any) -> str:
    if not isinstance(code, str) or not code:
        return ""
    try:
        return gf.who_region(code)
    except Exception:  # a code with no reviewed region (e.g. one only ROR records)
        return ""


# --------------------------------------------------------------------------------------
# Views and their checks
# --------------------------------------------------------------------------------------


def windows_of(run: Path) -> list[tuple[str, str, int, int]]:
    periods = pd.read_csv(run / "a1_a2_counts/periods.csv")
    out = [
        ("period", str(p.period), int(p.start_year), int(p.end_year)) for p in periods.itertuples()
    ]
    out.sort(key=lambda w: w[2])
    out.append(("pooled", f"{POOLED[0]}-{POOLED[1]}", *POOLED))
    return out


def window_label(label: str, s: int, e: int) -> str:
    return f"{s}" if s == e else f"{s}–{e}"


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, int | np.integer) and isinstance(b, int | np.integer | float | np.floating):
        return float(a) == float(b)
    fa, fb = float(a), float(b)
    if np.isnan(fa) and np.isnan(fb):
        return True
    return bool(np.isclose(fa, fb, rtol=1e-9, atol=1e-12))


def compare_row(row: dict, ref: pd.Series, what: str) -> int:
    cols = [c for c in (*nw.METRIC_LIST, *nw.UNIDENTIFIED_COUNTS) if c in ref.index]
    bad = [c for c in cols if not _same(row[c], ref[c])]
    if bad:
        detail = ", ".join(f"{c} {row[c]} vs {ref[c]}" for c in bad[:6])
        raise BuildError(f"{what}: the rebuilt network differs from the run ({detail}).")
    return len(cols)


def check_institutions(t: pd.DataFrame, ref: pd.DataFrame, what: str) -> None:
    a = t.rename(columns={"node_id": "institution_id"}).set_index("institution_id").sort_index()
    b = ref.set_index("institution_id").sort_index()
    if list(a.index) != list(b.index):
        raise BuildError(f"{what}: the institutions differ from institutions_by_period.csv.")
    for c in ("n_publications", "n_publications_multi", "partners", "in_lcc"):
        if not (a[c].astype(float).to_numpy() == b[c].astype(float).to_numpy()).all():
            raise BuildError(f"{what}: {c} differs from institutions_by_period.csv.")
    if not np.allclose(a["strength"].to_numpy(), b["strength"].to_numpy(), rtol=1e-9, atol=1e-9):
        raise BuildError(f"{what}: strength differs from institutions_by_period.csv.")


# --------------------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------------------


def check_shown_names(
    su: pd.DataFrame,
    labels: list[str],
    forms_shown: list[list[str]],
    inst_name: pd.Series,
    inst_ids: np.ndarray,
    all_authors: ne.PersonNames,
    pn_of: dict[str, ne.PersonNames],
    gazetteer: frozenset[str],
) -> tuple[list[list[str]], list[list]]:
    """Two checks of the names the page shows (v11 review, 30 Nov 2026).

    1. Two standardized units of one institution that show one name (casefolded) must have had
    one name before display_unit_text, or have lost a cohort author's name (the same unit
    written with and without an author tag). Fault: "(Shenzhen)", "(Shanghai)" and other
    places were cut as surnames, so two units at one university read the same; refused. The
    pairs allowed are returned.

    2. No shown text or written form holds, in the shapes network_explorer.name_spans takes, the
    full name of an author of the unit's own publications (refused); a span that is another
    cohort author's full name is listed with its reason (a place, the institution's own name,
    or a name that is no author of the unit's publications: an eponym such as "<name> School of
    Medicine"), so that check_network_explorer.mjs, which tests every span against the digests
    of all the cohort's full names, accepts exactly these."""
    before = [
        (inst_name.iloc[int(g)] if it else lab).casefold()
        for g, it, lab in zip(su["inst"], su["institution_itself"], labels, strict=True)
    ]
    shown = pd.DataFrame(
        {
            "inst": su["inst"].to_numpy(),
            "text": [t.casefold() for t in su["text"]],
            "before": before,
            "edited": su["text_status"].eq("edited").to_numpy(),
            "person": su["person_removed"].to_numpy(),
            "id": su["std_unit_id"].to_numpy(),
        }
    ).loc[su["text_status"].ne("withheld").to_numpy()]
    allowed, bad = [], []
    for (_g, _t), grp in shown.groupby(["inst", "text"]):
        if len(grp) < 2 or grp["before"].nunique() < 2:
            continue
        cut = grp.loc[grp["before"] != grp["text"]]
        (allowed if cut["person"].all() else bad).append(sorted(grp["id"]))
    if bad:
        raise BuildError(
            f"{len(bad)} sets of standardized units of one institution show one name that "
            f"display_unit_text made from different names, e.g. {bad[:3]}."
        )
    digests = {name_sha(k) for k in all_authors.full_names()}
    kept, leaked = [], []
    for i, (k, text) in enumerate(zip(su["std_unit_id"], su["text"], strict=True)):
        own = None
        for fi, x in [(-1, text), *enumerate(forms_shown[i])]:
            for span in ne.name_spans(x):
                key = ne.name_key(span)
                d = name_sha(key) if key else ""
                if d not in digests:
                    continue
                if fi < 0 and su["institution_itself"].iloc[i]:
                    reason = "the institution's name"
                elif ne._is_place(span, gazetteer):
                    reason = "a place"
                else:
                    if own is None:
                        own = set(pn_of[k].full_names()) if k in pn_of else set()
                    if key in own:
                        leaked.append((k, fi))
                        continue
                    reason = "no author of the unit's publications"
                kept.append([i, fi, d, reason])
    if leaked:
        raise BuildError(
            f"{len(leaked)} shown unit texts or written forms hold the name of an author of "
            f"the unit's publications, e.g. {leaked[:3]}."
        )
    return allowed, kept


def community_names(comm: np.ndarray, owner: np.ndarray, score: np.ndarray, k: int) -> list:
    """For the k largest communities (labels ranked by size): [owner, size], owner the member
    institution (owner per node, -1 none) with the highest summed score (ties: the smaller
    index), -1 when no member has an institution."""
    out = []
    for c in range(min(k, int(comm.max()) + 1 if len(comm) else 0)):
        m = comm == c
        own = owner[m]
        ok = own >= 0
        if ok.any():
            tot = pd.Series(score[m][ok]).groupby(own[ok]).sum()
            best = int(tot[tot == tot.max()].index.min())
        else:
            best = -1
        out.append([best, int(m.sum())])
    return out


def build(
    run: Path,
    out: Path,
    vendor: Path | None,
    artifact_page: bool = True,
    units_run: Path = UNITS_RUN_DEFAULT,
) -> dict:
    t_start = time.perf_counter()
    times: dict[str, float] = {}
    cfg = yaml.safe_load(ANALYSIS_YAML.read_text())
    paths = input_paths(cfg)
    require_dump(paths["ror_dump"])
    record = check_inputs(run, paths)
    std_record = check_std_inputs(record)
    units_run_info = units_run_tables(units_run, std_record)
    code_names, group_names, group_of = code_and_group_names(cfg)
    if sorted(group_of) != DOMAIN_CODES:  # the dominant code is taken over V01-V22 only
        raise BuildError(f"The analysis groups cover {sorted(group_of)}, not V01-V22.")

    labels = pd.read_parquet(paths["labels"], columns=["unit_id", "final_code", "status"])
    overrides = pd.read_parquet(paths["overrides"], columns=["unit_id", "code"])
    codes = label_codes(labels, overrides)
    unknown = sorted(set(codes) - set(CODES))
    if unknown:
        raise BuildError(f"Codes outside the codebook: {unknown}.")
    cohort = pd.read_parquet(paths["cohort"])
    occ = pd.read_parquet(paths["occurrences"], columns=["pmid", "unit_id"])
    institutions = pd.read_parquet(paths["institutions"])
    registry = pd.read_parquet(paths["local_registry"])
    funding = pd.read_parquet(paths["funding"])
    dump = read_dump_csv(paths["ror_dump"])
    std_units = pd.read_parquet(
        STD_DATA / "std_units.parquet",
        columns=[
            "unit_id",
            "std_unit_id",
            "is_node",
            "institution_id",
            "unit_name",
            "n_publications",
        ],
    )
    std_table = pd.read_parquet(STD_DATA / "std_unit_table.parquet")
    authors_of, all_authors, authors_record = read_authors()
    times["read"] = time.perf_counter() - t_start

    # --- networks, exactly as the run built them --------------------------------------
    t0 = time.perf_counter()
    nm = nw.node_map(institutions, "main")
    pn, pp = nw.publication_nodes(occ, nm, cohort)
    strata = gf.funding_strata(funding, cohort)
    by_stratum = {s: strata.index[strata.eq(s)] for s in STRATA}
    wins = windows_of(run)
    nbw = pd.read_csv(run / "a3_network/network_by_window.csv")
    nbs = pd.read_csv(run / "a10_funding/network_by_stratum.csv")
    ibp = pd.read_csv(run / "a3_network/institutions_by_period.csv")
    views = []
    n_checked = 0
    for wi, (fam, lab, s, e) in enumerate(wins):
        for si in range(len(STRATA) + 1):
            pm = None if si == 0 else by_stratum[STRATA[si - 1]]
            w = nw.build_window(pn, pp, fam, lab, s, e, pmids=pm, variant="main")
            row = nw.network_row(w)
            if si == 0:
                ref = nbw.loc[(nbw["family"] == fam) & (nbw["window"] == lab)]
                ref = ref.loc[ref["variant"] == "main"]
            else:
                ref = nbs.loc[
                    (nbs["basis"] == "full")
                    & (nbs["variant"] == "main")
                    & (nbs["family"] == fam)
                    & (nbs["window"] == lab)
                    & (nbs["stratum"] == STRATA[si - 1])
                ]
            what = f"{lab} / {STRATUM_LABELS[si]}"
            if len(ref) != 1:
                raise BuildError(f"{what}: the run has {len(ref)} rows for this view, not one.")
            n_checked += compare_row(row, ref.iloc[0], what)
            inst_t = nw.institution_table(w)
            if si == 0 and fam == "period":
                check_institutions(
                    inst_t, ibp.loc[ibp["window"] == lab].drop(columns="window"), what
                )
            edges = nw.edge_table(w)
            if not np.allclose(inst_t["strength"], inst_t["n_publications_multi"], atol=1e-9):
                raise BuildError(f"{what}: strength is not the multi-institution publications.")
            views.append(
                {
                    "wi": wi,
                    "si": si,
                    "family": fam,
                    "window": lab,
                    "start": s,
                    "end": e,
                    "w": w,
                    "row": row,
                    "inst": inst_t.reset_index(drop=True),
                    "edges": edges,
                }
            )
    times["networks_and_checks"] = time.perf_counter() - t0
    print(f"  24 institution views rebuilt; {n_checked} values equal the run's tables", flush=True)

    # --- institutions (every view's nodes are in the pooled window) --------------------
    pooled = next(v for v in views if v["family"] == "pooled" and v["si"] == 0)
    inst_ids = np.array(sorted(pooled["inst"]["node_id"].astype(str)), dtype=object)
    gidx = {k: i for i, k in enumerate(inst_ids)}
    for v in views:
        missing = set(v["inst"]["node_id"]) - set(gidx)
        if missing:
            raise BuildError(
                f"{v['window']}: {len(missing)} institutions are not in the pooled view."
            )
    names = nw.institution_names(institutions).set_index("institution_id")
    t = institutions.loc[institutions["institution_id"].notna()].copy()
    t = t.loc[t["institution_id"].isin(gidx)]

    def mode(col: str) -> pd.Series:
        x = t.loc[t[col].fillna("").astype(str).str.strip().ne(""), ["institution_id", col]]
        g = x.groupby(["institution_id", col]).size().reset_index(name="n")
        g = g.sort_values(["institution_id", "n", col], ascending=[True, False, True])
        return g.drop_duplicates("institution_id").set_index("institution_id")[col]

    city = mode("city").reindex(inst_ids).fillna("")
    parent = mode("top_parent_id").reindex(inst_ids).fillna("")
    kinds = t.drop_duplicates("institution_id").set_index("institution_id")["id_kind"]
    kind = kinds.reindex(inst_ids)
    if kind.isna().any() or not kind.isin(["ror", "local"]).all():
        raise BuildError("An institution has no ror or local kind.")
    country = names["country_code"].reindex(inst_ids).fillna("").astype(str)
    inst_name = names["institution_name"].reindex(inst_ids).fillna("").astype(str)
    is_ror = kind.eq("ror").to_numpy()
    ror_info = dump.reindex([i if r else "" for i, r in zip(inst_ids, is_ror, strict=True)])
    absent = [
        i for i, r, d in zip(inst_ids, is_ror, ror_info["display"], strict=True) if r and pd.isna(d)
    ]
    if absent:
        raise BuildError(f"{len(absent)} ROR IDs are not in the dump CSV, e.g. {absent[:3]}.")
    parent = pd.Series(
        [p if (p and p != i) else "" for p, i in zip(parent, inst_ids, strict=True)], index=inst_ids
    )
    parent_name = [
        (dump["display"].get(p, "") if p in dump.index else "") if p else "" for p in parent
    ]
    reg_ids = set(registry["local_id"].astype(str))
    bad_local = [i for i, r in zip(inst_ids, is_ror, strict=True) if not r and i not in reg_ids]
    if bad_local:
        raise BuildError(f"{len(bad_local)} local IDs are not in the local registry.")
    countries = sorted({c for c in country if c})
    cidx = {c: i for i, c in enumerate(countries)}
    country_rows = [{"c": c, "n": COUNTRY_NAME.get(c, c), "r": who_region(c)} for c in countries]
    no_region = sorted(c for c in countries if not who_region(c))
    region_rank = {r: i for i, r in enumerate(REGIONS)}

    # --- units and publications of the network series, 2016-2025 -----------------------
    # The cleaned units on a network-series publication of the pooled window give the
    # institutions' domain mix (as the institution-level run counts units: V23 included): those
    # whose institution is identified first (by institution, then publications), then the others.
    # Every such publication with a unit, its units ascending; f marks the publications of the
    # institution networks (at least one identified institution).
    t0 = time.perf_counter()
    series = pp.loc[pp["year"].between(*POOLED), ["pmid", "year"]]
    oa = occ.assign(
        pmid=pd.to_numeric(occ["pmid"]).astype("int64"), unit_id=occ["unit_id"].astype(str)
    )
    oa = oa.loc[oa["pmid"].isin(series["pmid"])].drop_duplicates(["pmid", "unit_id"])
    oa = oa.merge(nm[["unit_id", "node_id"]], on="unit_id", how="left", validate="many_to_one")
    unit_pubs = oa.groupby("unit_id").size()
    u = pd.DataFrame({"unit_id": unit_pubs.index, "pooled_pubs": unit_pubs.to_numpy()})
    u["institution_id"] = u["unit_id"].map(nm.set_index("unit_id")["node_id"])
    u["inst"] = u["institution_id"].map(gidx)
    if u.loc[u["institution_id"].notna(), "inst"].isna().any():
        raise BuildError("A unit's identified institution is not in the pooled view.")
    u["unidentified"] = u["inst"].isna()
    u = u.sort_values(
        ["unidentified", "inst", "pooled_pubs", "unit_id"], ascending=[True, True, False, True]
    ).reset_index(drop=True)
    u["code"] = u["unit_id"].map(codes)
    if u["code"].isna().any():
        raise BuildError("A unit on a network-series publication has no final code.")
    irow = institutions.assign(unit_id=institutions["unit_id"].astype(str)).set_index("unit_id")
    u["route"] = u["unit_id"].map(irow["route"])
    if not u["route"].isin(ROUTES).all():
        raise BuildError("A unit has a route outside the five routes.")
    if (u["unidentified"] != u["route"].eq("not_identifiable")).any():
        raise BuildError("Units without an institution are not exactly the not_identifiable ones.")
    uidx = {k: i for i, k in enumerate(u["unit_id"])}
    oa["u"] = oa["unit_id"].map(uidx)
    oa = oa.sort_values(["pmid", "u"]).reset_index(drop=True)
    pmids_all = np.sort(oa["pmid"].unique())
    inst_pmids = np.sort(pooled["w"].pmids)
    pub_f = np.isin(pmids_all, inst_pmids)
    if pub_f.sum() != len(inst_pmids):
        raise BuildError("A publication of the institution networks has no unit.")
    year = pp.set_index("pmid")["year"].reindex(pmids_all).to_numpy()
    pub_win = np.full(len(pmids_all), -1)
    for wi, (fam, _lab, s, e) in enumerate(wins):
        if fam == "period":
            pub_win[(year >= s) & (year <= e)] = wi
    if (pub_win < 0).any():
        raise BuildError("A publication of the series falls in no period.")
    sidx = {s: i for i, s in enumerate(STRATA)}
    pub_str = strata.reindex(pmids_all).map(sidx)
    if pub_str.isna().any():
        raise BuildError("A publication of the series has no funding stratum.")
    pub_str = pub_str.to_numpy().astype(int)
    counts = oa.groupby("pmid").size().reindex(pmids_all).to_numpy()
    mix_ptr = np.concatenate([[0], np.cumsum(counts)])
    mix_list = oa["u"].to_numpy()
    pooled_wi = len(wins) - 1

    def selection(wi: int, si: int, f_only: bool) -> np.ndarray:
        sel = np.ones(len(pmids_all), bool) if wi == pooled_wi else pub_win == wi
        if si > 0:
            sel &= pub_str == si - 1
        return sel & pub_f if f_only else sel

    for v in views:  # the page selects each institution view's publications this way
        if not np.array_equal(pmids_all[selection(v["wi"], v["si"], True)], np.sort(v["w"].pmids)):
            raise BuildError(f"{v['window']}: the page would select other publications.")
    times["units"] = time.perf_counter() - t0

    # --- standardized units: the nodes of the unit views ---------------------------------
    # Every standardized unit on a network-series publication of the pooled window, ordered by
    # institution, then publications; each publication's standardized units ascending (none on
    # a publication whose units are all V23 or without an institution).
    t0 = time.perf_counter()
    snm = ne.std_unit_node_map(std_units)
    spn, spp = nw.publication_nodes(occ, snm, cohort)
    stab = std_table.assign(std_unit_id=std_table["std_unit_id"].astype(str))
    stab = stab.set_index("std_unit_id")
    if stab.index.duplicated().any():
        raise BuildError("The standardized unit table lists a unit more than once.")
    spo = spn.loc[spn["year"].between(*POOLED), ["pmid", "node_id"]].copy()
    spo["node_id"] = spo["node_id"].astype(str)
    if not spo["pmid"].isin(pmids_all).all():
        raise BuildError("A publication with a standardized unit has no unit.")
    spubs = spo.groupby("node_id").size()
    su = pd.DataFrame({"std_unit_id": spubs.index.astype(str), "pooled_pubs": spubs.to_numpy()})
    if not su["std_unit_id"].isin(stab.index).all():
        raise BuildError("A standardized unit of the node map is not in the unit table.")
    srow_of = stab.reindex(su["std_unit_id"])
    su["institution_id"] = srow_of["institution_id"].astype(str).to_numpy()
    su["inst"] = su["institution_id"].map(gidx)
    if su["inst"].isna().any():
        raise BuildError("A standardized unit's institution is not in the pooled view.")
    su = su.sort_values(["inst", "pooled_pubs", "std_unit_id"], ascending=[True, False, True])
    su = su.reset_index(drop=True)
    srow_of = stab.reindex(su["std_unit_id"])
    su["code"] = srow_of["std_domain"].to_numpy()
    if not su["code"].isin(CODES[:22] + ["UNRESOLVED"]).all():
        raise BuildError("A standardized unit's domain is V23 or outside the codebook (S5, S6).")
    for c in ("n_units", "n_names"):
        su[c] = srow_of[c].astype(int).to_numpy()
    su["site_split"] = srow_of["site_split"].astype(bool).to_numpy()
    su["institution_itself"] = srow_of["institution_itself"].astype(bool).to_numpy()
    su["country_code"] = country.reindex(su["institution_id"]).fillna("").to_numpy()
    labels_shown = [
        ne.std_unit_label(d, n, bool(x))
        for d, n, x in zip(
            srow_of["display_name"], srow_of["site_name"], srow_of["site_split"], strict=True
        )
    ]
    su["dropped"] = [ne.drop_unit(x) for x in labels_shown]
    if su["dropped"].any():
        raise BuildError(
            f"{int(su['dropped'].sum())} standardized unit names hold an e-mail address; the "
            "unit view would no longer be the standardized-unit network."
        )
    # The names a unit text may hold without being a person's (v11 review, 30 Nov 2026): the
    # gazetteer (every city and region of the ROR dump, and the institutions' cities) and the
    # unit's institution's own names and acronyms; and the persons it may not name: the
    # authors of its member units' publications (data/raw), so that an eponym ("<name> School
    # of Medicine") that is no author of the unit's publications stays.
    gazetteer = {
        ne._place_key(x)
        for v in dump["places"]
        for x in str(v).split(";")
        if x.strip()
    } | {ne._place_key(x) for x in institutions["city"].dropna().astype(str).unique()}
    gazetteer = frozenset(gazetteer - {""})
    own_of: dict[str, frozenset[str]] = {}
    for g, iid in enumerate(inst_ids):
        nm_all = [inst_name.iloc[g]]
        if is_ror[g]:
            nm_all += str(dump["names_all"].get(iid, "")).split(";")
        own_of[iid] = frozenset(ne.fold_name(x) for x in nm_all if x.strip()) - {""}
    mem = std_units.loc[std_units["is_node"].astype(bool)].copy()
    mem["std_unit_id"] = mem["std_unit_id"].astype(str)
    mem = mem.loc[mem["std_unit_id"].isin(su["std_unit_id"])]
    occ_m = occ.assign(unit_id=occ["unit_id"].astype(str), pmid=pd.to_numeric(occ["pmid"]))
    occ_m = occ_m.merge(mem[["unit_id", "std_unit_id"]], on="unit_id", how="inner")
    pmids_of = occ_m.groupby("std_unit_id")["pmid"].unique()
    no_record = sorted({int(x) for x in occ_m["pmid"]} - set(authors_of))
    empty = ne.PersonNames(frozenset(), frozenset())

    def authors(k: str) -> ne.PersonNames:
        return ne.PersonNames.union(authors_of.get(int(x), empty) for x in pmids_of.get(k, []))

    texts, statuses, persons, pn_of = [], [], [], {}
    for i, k in enumerate(su["std_unit_id"]):
        g = int(su["inst"].iloc[i])
        if su["institution_itself"].iloc[i]:
            # S7: a unit that is the institution itself is shown by the institution's name,
            # as it is (fault: "(Guangzhou)" was cut from "The Hong Kong University of Science
            # and Technology (Guangzhou)", which then read as the main campus)
            texts.append(inst_name.iloc[g])
            statuses.append("kept")
            persons.append(False)
            continue
        pn_of[k] = authors(k)
        sh = ne.shown_unit_text(labels_shown[i], pn_of[k], gazetteer, own_of[inst_ids[g]])
        texts.append(sh.text)
        statuses.append(sh.status)
        persons.append(sh.person)
    su["text"] = texts
    su["text_status"] = statuses
    su["person_removed"] = persons
    # written forms: the distinct spellings of the members' unit names (S2), as n_names counts
    if mem.groupby("std_unit_id").size().reindex(su["std_unit_id"]).ne(su["n_units"].values).any():
        raise BuildError("A standardized unit's members differ from its n_units.")
    forms_of = {
        k: ne.written_forms(g["unit_name"].fillna("").tolist(), g["n_publications"].tolist())
        for k, g in mem.groupby("std_unit_id", sort=False)
    }
    forms = [forms_of[k] for k in su["std_unit_id"]]
    if [len(f) for f in forms] != su["n_names"].tolist():
        raise BuildError("The written forms of a standardized unit differ from its n_names.")
    forms_shown, forms_edited, forms_withheld = [], 0, 0
    for i, (k, fl) in enumerate(zip(su["std_unit_id"], forms, strict=True)):
        keep_f = []
        own = own_of[inst_ids[int(su["inst"].iloc[i])]]
        for f in fl:
            t, st = ne.display_unit_text(f, pn_of.get(k) or authors(k), gazetteer, own)
            forms_edited += st == "edited"
            forms_withheld += st == "withheld"
            if st != "withheld":
                keep_f.append(t)
        forms_shown.append(keep_f)
    same_name, person_names_kept = check_shown_names(
        su, labels_shown, forms_shown, inst_name, inst_ids, all_authors, pn_of, gazetteer
    )
    n_std = len(su)
    std_ids = su["std_unit_id"].to_numpy(dtype=object)
    stdidx = {k: i for i, k in enumerate(std_ids)}
    spl = spo.assign(s=spo["node_id"].map(stdidx)).sort_values(["pmid", "s"])
    scounts = spl.groupby("pmid").size().reindex(pmids_all, fill_value=0).to_numpy()
    unit_ptr = np.concatenate([[0], np.cumsum(scounts)])
    unit_list = spl["s"].to_numpy().astype(np.int64)
    inst_of_unit = su["inst"].astype(np.int64).to_numpy()
    keep = ~su["dropped"].to_numpy()
    unit_country = su["country_code"].to_numpy(dtype=object)
    times["standardized_units"] = time.perf_counter() - t0
    print(
        f"  {n_std} standardized units on {int((scounts > 0).sum())} publications "
        f"(of {len(pmids_all)} with a unit)",
        flush=True,
    )

    # --- domain mix per institution view (the values the page must reproduce) ----------
    t0 = time.perf_counter()
    o = oa.loc[oa["node_id"].notna() & oa["pmid"].isin(inst_pmids)].copy()
    o["node_id"] = o["node_id"].astype(str)
    o["code"] = o["unit_id"].map(codes)
    o["group"] = o["code"].map(group_of)
    o["inst"] = o["node_id"].map(gidx)
    expected = []
    for v in views:
        sub = o.loc[o["pmid"].isin(v["w"].pmids)]
        cc = sub.drop_duplicates(["pmid", "inst", "code"]).groupby(["inst", "code"]).size()
        gg = sub.loc[sub["group"].notna()].drop_duplicates(["pmid", "inst", "group"])
        gg = gg.groupby(["inst", "group"]).size()
        nodes = v["inst"]["node_id"].map(gidx).to_numpy()
        gtab = gg.unstack(fill_value=0).reindex(index=nodes, columns=GROUPS, fill_value=0)
        dom = ne.dominant(gtab.to_numpy())
        v["dominant"] = dom
        v["group_counts"] = gtab.to_numpy()
        ctab = cc.unstack(fill_value=0).reindex(index=nodes, columns=CODES, fill_value=0)
        v["code_counts"] = ctab.to_numpy()
        dcode = ne.dominant(ctab[DOMAIN_CODES].to_numpy())  # V23 and UNRESOLVED never dominate
        v["dominant_code"] = dcode
        # each standardized unit's publications in the view (the institution's list of units)
        ssub = spl.loc[spl["pmid"].isin(v["w"].pmids)]
        ucount = ssub.groupby("s").size()
        top = np.argsort(-v["inst"]["n_publications"].to_numpy(), kind="stable")[:5]
        sample = []
        for li in top:
            g = int(nodes[li])
            uu = ssub.loc[inst_of_unit[ssub["s"].to_numpy()] == g].groupby("s").size().sort_index()
            sample.append(
                {
                    "inst": g,
                    "id": inst_ids[g],
                    "codes": {c: int(x) for c, x in zip(CODES, ctab.iloc[li], strict=True) if x},
                    "groups": {k: int(x) for k, x in zip(GROUPS, gtab.iloc[li], strict=True) if x},
                    "units": {str(int(k)): int(x) for k, x in uu.items()},
                }
            )
        expected.append(
            {
                "w": v["wi"],
                "s": v["si"],
                "n_nodes": len(nodes),
                "n_edges": len(v["edges"]),
                "n_pubs": int(v["w"].n_rows),
                "lcc_size": int(v["row"]["lcc_size"]),
                "lcc_share": float(v["row"]["lcc_share"]),
                "n_components": int(v["row"]["n_components"]),
                "total_weight": float(v["edges"]["weight"].sum()),
                "code_totals": {
                    c: int(x) for c, x in zip(CODES, ctab.to_numpy().sum(axis=0), strict=True)
                },
                "group_totals": {
                    g: int(x) for g, x in zip(GROUPS, gtab.to_numpy().sum(axis=0), strict=True)
                },
                "dominant": {k: int((dom == i).sum()) for i, k in enumerate([*GROUPS, "none"])},
                "dominant_code": {
                    k: int((dcode == i).sum()) for i, k in enumerate([*DOMAIN_CODES, "none"])
                },
                "dominant_group_by_node": ne.dominant_letters(dom, "".join(GROUPS)),
                "dominant_code_by_node": ne.dominant_letters(dcode, CODE_LETTERS),
                "unit_total": int(ucount.sum()),
                "n_units": int(len(ucount)),
                "sample": sample,
            }
        )
    times["domain_mix"] = time.perf_counter() - t0

    # --- institution views: communities and layouts ------------------------------------
    t0 = time.perf_counter()
    order_key = pd.DataFrame(
        {
            "region": [region_rank.get(who_region(c), len(REGIONS)) for c in country],
            "country": country.to_numpy(),
            "name": inst_name.to_numpy(),
        }
    )
    full_pos: dict[tuple[int, int], np.ndarray] = {}  # (wi, si) -> positions by global index

    def lay_institutions(v: dict, ref: np.ndarray | None) -> None:
        nodes = v["inst"]["node_id"].map(gidx).to_numpy()
        loc = {k: i for i, k in enumerate(v["inst"]["node_id"])}
        src = v["edges"]["node_a"].map(loc).to_numpy()
        dst = v["edges"]["node_b"].map(loc).to_numpy()
        wt = v["edges"]["weight"].to_numpy()
        pubs = v["inst"]["n_publications"].to_numpy()
        ok = order_key.iloc[nodes].assign(pubs=-pubs).reset_index(drop=True)
        rank = ok.sort_values(["region", "country", "pubs", "name"]).index.to_numpy()
        order = np.empty(len(nodes), np.int64)
        order[rank] = np.arange(len(nodes))
        seed = SEED + 97 * v["wi"] + v["si"]
        comm = ne.louvain(len(nodes), src, dst, wt, seed)
        pos = ne.structured_layout(len(nodes), src, dst, wt, comm, order, seed=seed)
        if ref is not None:
            r = ref[nodes]
            pos = ne.rotate_onto(pos, r, ~np.isnan(r).any(axis=1))
        g = np.full((len(inst_ids), 2), np.nan)
        g[nodes] = pos
        full_pos[(v["wi"], v["si"])] = g
        v["xy"] = ne.quantize(pos)
        v["unit_len"] = ne.unit_length(pos)
        v["comm"] = comm
        v["comm_names"] = community_names(comm, nodes, pubs.astype(float), TOP_COMMUNITIES)
        sizes = np.bincount(comm)
        v["n_comm"] = int(len(sizes))
        v["n_comm2"] = int((sizes >= 2).sum())

    lay_institutions(pooled, None)
    for v in views:
        if v["wi"] != pooled_wi and v["si"] == 0:
            lay_institutions(v, full_pos[(pooled_wi, 0)])
    for v in views:
        if v["si"] > 0:
            lay_institutions(v, full_pos[(v["wi"], 0)])
    for v, exp in zip(views, expected, strict=True):
        exp["n_communities"] = v["n_comm"]
        exp["community_legend"] = [n for _i, n in v["comm_names"]]
    times["institution_layouts"] = time.perf_counter() - t0
    print(f"  institution layouts done in {times['institution_layouts']:.1f} s", flush=True)

    # --- unit views: the standardized-unit network, checked, communities and layouts ----
    t0 = time.perf_counter()
    pt = ne.unit_pairs(unit_ptr, unit_list)
    unit_windows = []
    unit_expected = []
    net_checked = 0
    run_checked = 0
    run_tabs = units_run_info["tables"] if units_run_info else {}
    rbw = run_tabs.get("a3_network/network_by_window.csv")
    rbs = run_tabs.get("a10_funding/network_by_stratum.csv")
    for wi, (fam, lab, s_, e_) in enumerate(wins):
        uv0 = ne.unit_view(pt, unit_ptr, unit_list, selection(wi, 0, False), keep, inst_of_unit)
        wnodes = uv0["nodes"]
        n = len(wnodes)
        src, dst, wt = uv0["src"], uv0["dst"], uv0["weight"]
        seed = SEED + 7919 + 97 * wi
        comm = ne.louvain(n, src, dst, wt, seed)
        ok = pd.DataFrame(
            {
                "region": [
                    region_rank.get(who_region(c), len(REGIONS)) for c in unit_country[wnodes]
                ],
                "country": unit_country[wnodes],
                "pubs": -uv0["pubs"],
                "u": wnodes,
            }
        )
        rank = ok.sort_values(["region", "country", "pubs", "u"]).index.to_numpy()
        order = np.empty(n, np.int64)
        order[rank] = np.arange(n)
        pos_c = ne.structured_layout(n, src, dst, wt, comm, order, seed=seed, pack="grid")
        own = inst_of_unit[wnodes]
        pos_i = ne.grouped_layout(n, src, dst, wt, own, order, seed=seed + 1, pack="grid")
        uw = {
            "wi": wi,
            "window": lab,
            "nodes": wnodes,
            "pubs": uv0["pubs"],
            "xy": ne.quantize(pos_c),
            "xy2": ne.quantize(pos_i),
            "unit_len": ne.unit_length(pos_c),
            "unit_len2": ne.unit_length(pos_i),
            "comm": comm,
            "comm_names": community_names(comm, own, np.ones(n), TOP_COMMUNITIES),
            "n_comm": int(comm.max()) + 1 if n else 0,
            "n_comm2": int((np.bincount(comm) >= 2).sum()) if n else 0,
            "ties": uv0,
            "strata": [],
        }
        wloc = np.full(n_std, -1, np.int64)
        wloc[wnodes] = np.arange(n)
        for si in range(len(STRATA) + 1):
            uv = (
                uv0
                if si == 0
                else ne.unit_view(
                    pt, unit_ptr, unit_list, selection(wi, si, False), keep, inst_of_unit
                )
            )
            what = f"units {lab} / {STRATUM_LABELS[si]}"
            # the standardized-unit network as network_v2_1 builds it, node set swapped
            pm = None if si == 0 else by_stratum[STRATA[si - 1]]
            sw = nw.build_window(spn, spp, fam, lab, s_, e_, pmids=pm, variant="main")
            srow = nw.network_row(sw)
            bad = ne.compare_unit_view(
                std_ids, uv, srow, nw.edge_table(sw), nw.institution_table(sw)
            )
            if bad:
                raise BuildError(f"{what}: differs from the standardized-unit network ({bad}).")
            net_checked += 1
            ref = None
            if si == 0 and rbw is not None:
                ref = rbw.loc[(rbw["family"] == fam) & (rbw["window"] == lab)]
                ref = ref.loc[ref["variant"] == "main"] if "variant" in ref else ref
            elif si > 0 and rbs is not None:
                ref = rbs.loc[
                    (rbs["family"] == fam)
                    & (rbs["window"] == lab)
                    & (rbs["stratum"] == STRATA[si - 1])
                ]
                for col, val in (("basis", "full"), ("variant", "main")):
                    if col in ref:
                        ref = ref.loc[ref[col] == val]
            if ref is not None:
                if len(ref) != 1:
                    raise BuildError(f"{what}: the unit-level run has {len(ref)} rows, not one.")
                run_checked += compare_row(srow, ref.iloc[0], f"{what} (unit-level run)")
            lnodes = wloc[uv["nodes"]]
            if (lnodes < 0).any():
                raise BuildError(f"{what}: a unit is not in its window's view.")
            nn = len(uv["nodes"])
            comp = ne.components_of(nn, uv["src"], uv["dst"])
            csize = np.bincount(comp) if nn else np.zeros(1, int)
            metrics = {
                "n_units": nn,
                "n_ties": len(uv["src"]),
                "total_weight": float(uv["weight"].sum()),
                "n_components": int(len(csize)) if nn else 0,
                "lcc_size": int(csize.max()) if nn else 0,
                "lcc_share": float(csize.max() / nn) if nn else float("nan"),
                "n_isolates": int((csize == 1).sum()) if nn else 0,
                "n_pubs": uv["n_pubs"],
                "n_eligible": uv["n_eligible"],
                "pairs": uv["pairs_kept"],
                "pairs_all": uv["pairs_all"],
                "n_units_unidentified": int((inst_of_unit[uv["nodes"]] < 0).sum()),
            }
            uw["strata"].append(metrics)
            legend = np.bincount(comm[lnodes], minlength=TOP_COMMUNITIES)[:TOP_COMMUNITIES]
            top = np.argsort(-uv["pubs"], kind="stable")[:5]
            deg = np.bincount(np.concatenate([uv["src"], uv["dst"]]), minlength=nn)
            stg = np.bincount(
                np.concatenate([uv["src"], uv["dst"]]),
                weights=np.concatenate([uv["weight"], uv["weight"]]),
                minlength=nn,
            )
            unit_expected.append(
                {
                    "w": wi,
                    "s": si,
                    **{k: v for k, v in metrics.items() if k != "pairs_all"},
                    "network": {
                        "n_nodes": int(srow["n_institutions"]),
                        "n_edges": int(srow["n_edges"]),
                        "n_rows": int(srow["n_rows"]),
                        "n_rows_k2plus": int(srow["n_rows_k2plus"]),
                        "n_components": int(srow["n_components"]),
                        "lcc_size": int(srow["lcc_size"]),
                        "n_isolates": int(srow["n_isolates"]),
                        "total_weight": float(srow["total_weight"]),
                        "density": float(srow["density"]),
                    },
                    "nodes_sha256": ne.digest(std_ids[uv["nodes"]], uv["pubs"], deg),
                    "strength_total": float(stg.sum()),
                    "community_legend": [int(x) for x in legend],
                    "sample": [
                        {
                            "u": int(uv["nodes"][i]),
                            "id": std_ids[int(uv["nodes"][i])],
                            "pubs": int(uv["pubs"][i]),
                            "partners": int(deg[i]),
                            "strength": float(stg[i]),
                        }
                        for i in top
                    ],
                }
            )
        unit_windows.append(uw)
        print(f"  units {lab}: {n} units, {len(src)} ties, {uw['n_comm2']} communities", flush=True)
    times["unit_views"] = time.perf_counter() - t0

    # --- the page's data blobs ----------------------------------------------------------
    period_labels = [window_label(lab, s, e) for _f, lab, s, e in wins]
    period_labels[-1] = f"{period_labels[-1]} pooled"
    blob_views = []
    for v in views:
        it = v["inst"]
        nodes = it["node_id"].map(gidx).to_numpy()
        loc = {k: i for i, k in enumerate(it["node_id"])}
        e = v["edges"]
        row = v["row"]
        blob_views.append(
            {
                "w": v["wi"],
                "s": v["si"],
                "m": {k: (None if pd.isna(row[k]) else row[k]) for k in VIEW_METRICS},
                "nd": ne.b64(nodes, "u2"),
                "x": ne.b64(v["xy"][:, 0], "i2"),
                "y": ne.b64(v["xy"][:, 1], "i2"),
                "ul": v["unit_len"],
                "p": ne.b64(it["n_publications"], "u2"),
                "st": ne.b64(it["strength"], "f4"),
                "pt": ne.b64(it["partners"], "u2"),
                "cp": ne.b64(it["component"], "u2"),
                "cm": ne.b64(v["comm"], "u2"),
                "cn": v["comm_names"],
                "nc": v["n_comm"],
                "nc2": v["n_comm2"],
                "ea": ne.b64(e["node_a"].map(loc), "u2"),
                "eb": ne.b64(e["node_b"].map(loc), "u2"),
                "ew": ne.b64(e["weight"], "f4"),
                "en": ne.b64(e["n_publications"], "u2"),
            }
        )
    meta = {
        "title": "Diabetes AI Collaboration Networks",
        "run": record["run"],
        "run_label": record["label"],
        "commit": record["commit"],
        "run_created_at": record["created_at"],
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "builder": "scripts/revision/build_network_explorer.py",
        "builder_commit": git_head(),
        "superseded": ["outputs/networks_html/", "outputs/networks_html_funding/"],
        "layout": LAYOUT_NOTE,
        "minw": list(MINW),
        "minw_default": MINW_DEFAULT,
        "texts_edited": int((su["text_status"] == "edited").sum()),
        "texts_withheld": int((su["text_status"] == "withheld").sum()),
        "texts_person_removed": int(su["person_removed"].sum()),
        "units_dropped": int(su["dropped"].sum()),
        "forms_edited": forms_edited,
        "forms_withheld": forms_withheld,
        "no_region": no_region,
        "unit_level": "standardized units, rules v2",
        "std_rules": std_record["rules"],
        "std_rules_sha256": std_record["rules_sha256"],
        "n_std_units": n_std,
        "n_std_units_merged": int((su["n_units"] >= 2).sum()),
        "n_std_units_multi_form": int((su["n_names"] >= 2).sum()),
        "n_cleaned_units": int(len(u)),
        "network_views_checked": net_checked,
        "units_run": units_run_info["run"] if units_run_info else None,
        "units_run_commit": units_run_info.get("commit") if units_run_info else None,
        "units_run_values_checked": run_checked,
    }
    blob = {
        "v": 2,
        "meta": meta,
        "windows": [
            {"k": lab, "l": period_labels[i], "s": s, "e": e, "f": fam}
            for i, (fam, lab, s, e) in enumerate(wins)
        ],
        "strata": [{"k": "all", "l": STRATUM_LABELS[0]}]
        + [{"k": s, "l": STRATUM_LABELS[i + 1]} for i, s in enumerate(STRATA)],
        "groups": [
            {"k": g, "n": group_names[g], "c": [CODES.index(c) for c in cfg["groups"][g]]}
            for g in GROUPS
        ],
        "codes": [
            {"k": c, "n": code_names[c], "g": GROUPS.index(group_of[c]) if c in group_of else -1}
            for c in CODES
        ],
        "regions": REGIONS,
        "routes": [{"k": k, "l": lab} for k, lab in zip(ROUTES, ROUTE_LABELS, strict=True)],
        "countries": country_rows,
        "inst": {
            "id": list(inst_ids),
            "nm": list(inst_name),
            "k": ne.b64(np.where(is_ror, 0, 1), "u1"),
            "co": ne.b64([cidx.get(c, 65535) for c in country], "u2"),
            "ci": list(city),
            "ad": [x if isinstance(x, str) else "" for x in ror_info["admin1"]],
            "ty": [x if isinstance(x, str) else "" for x in ror_info["types"]],
            "ac": [x if isinstance(x, str) else "" for x in ror_info["acronyms"]],
            "pa": list(parent),
            "pn": parent_name,
        },
        "views": blob_views,
        "pubs": {
            "w": ne.b64(pub_win, "u1"),
            "s": ne.b64(pub_str, "u1"),
            "f": ne.b64(pub_f.astype(int), "u1"),
            "up": ne.b64(unit_ptr, "u4"),
            "u": ne.b64(unit_list, "u4"),
            "mp": ne.b64(mix_ptr, "u4"),
            "mu": ne.b64(mix_list, "u4"),
        },
        # the standardized units: the unit views' nodes
        "units": {
            "n_ident": n_std,
            "id": [x[2:] for x in std_ids],
            "i": ne.b64(su["inst"].astype(int), "u2"),
            "c": ne.b64(su["code"].map(CODES.index), "u1"),
            "t": list(su["text"]),
            "h": ne.b64((su["text_status"] == "withheld").astype(int), "u1"),
            "d": ne.b64(su["dropped"].astype(int), "u1"),
            "nu": ne.b64(su["n_units"], "u2"),
            "nn": ne.b64(su["n_names"], "u2"),
            "it": ne.b64(su["institution_itself"].astype(int), "u1"),
            # written forms, for the standardized units with two or more: [index, [forms]]
            "f": [[i, f] for i, f in enumerate(forms_shown) if su["n_names"].iloc[i] >= 2],
        },
        # the cleaned units, for the institutions' domain mix only
        "mix": {
            "i": ne.b64(u["inst"].fillna(65535).astype(int), "u2"),
            "c": ne.b64(u["code"].map(CODES.index), "u1"),
        },
    }
    if not all(x.startswith("su") for x in std_ids):
        raise BuildError("A standardized unit ID does not start with su.")

    def pack(obj: Any) -> tuple[str, bytes, int]:
        raw = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        packed = gzip.compress(raw, compresslevel=9, mtime=0)
        return base64.b64encode(packed).decode("ascii"), packed, len(raw)

    data_b64, packed, raw_len = pack(blob)
    unit_blobs = []
    for uw in unit_windows:
        cm_kind = "u2" if uw["n_comm"] <= 65535 else "u4"
        b64s, pk, rl = pack(
            {
                "v": 2,
                "w": uw["wi"],
                "nd": ne.b64(uw["nodes"], "u4"),
                "x": ne.b64(uw["xy"][:, 0], "i2"),
                "y": ne.b64(uw["xy"][:, 1], "i2"),
                "x2": ne.b64(uw["xy2"][:, 0], "i2"),
                "y2": ne.b64(uw["xy2"][:, 1], "i2"),
                "ul": uw["unit_len"],
                "ul2": uw["unit_len2"],
                "cm": ne.b64(uw["comm"], cm_kind),
                "ck": cm_kind,
                "cn": uw["comm_names"],
                "nc": uw["n_comm"],
                "nc2": uw["n_comm2"],
                "m": uw["strata"],
            }
        )
        unit_blobs.append({"b64": b64s, "packed": pk, "raw": rl})

    # --- HTML ---------------------------------------------------------------------------
    html = TEMPLATE.read_text()
    libs = []
    inlined = False
    if vendor is not None:
        for key, (fname, _urls) in LIBS.items():
            code = (vendor / fname).read_text().replace("</script", "<\\/script")
            libs.append(f"<script>/* {key} (inlined) */\n{code}\n</script>")
        inlined = True
    lib_urls = {k: urls for k, (_f, urls) in LIBS.items()}
    html = html.replace("<!--LIBS-->", "\n".join(libs))
    html = html.replace("__LIB_URLS__", json.dumps(lib_urls))
    for marker in ("__DATA_B64__", "<!--UNIT_DATA-->"):
        if html.count(marker) != 1:
            raise BuildError(f"The template has not exactly one {marker}.")
    html = html.replace("__DATA_B64__", data_b64)
    html = html.replace(
        "<!--UNIT_DATA-->",
        "\n".join(
            f'<script id="unit-data-{i}" type="application/octet-stream">{b["b64"]}</script>'
            for i, b in enumerate(unit_blobs)
        ),
    )
    if html.count("<!--BODY-->") != 1:
        raise BuildError("The template has no single body marker.")
    head, body = html.split("<!--BODY-->")
    page, artifact_path = write_pages(out, head, body, artifact_page)
    (out / "data").mkdir(exist_ok=True)

    # --- tables beside the page ---------------------------------------------------------
    view_rows, node_rows, edge_rows = [], [], []
    for v in views:
        key = {"window": v["window"], "stratum": STRATUM_LABELS[v["si"]]}
        view_rows.append(
            {**key, **{k: v["row"][k] for k in VIEW_METRICS}, "n_communities": v["n_comm"]}
        )
        it = v["inst"]
        nd = pd.DataFrame(
            {
                **key,
                "institution_id": it["node_id"],
                "n_publications": it["n_publications"],
                "partners": it["partners"],
                "strength": it["strength"],
                "component": it["component"],
                "community": v["comm"],
                "x": v["xy"][:, 0],
                "y": v["xy"][:, 1],
                "dominant_group": [([*GROUPS, ""])[d] for d in v["dominant"]],
                "dominant_code": [([*DOMAIN_CODES, ""])[d] for d in v["dominant_code"]],
            }
        )
        for j, g in enumerate(GROUPS):
            nd[f"group_{g}"] = v["group_counts"][:, j]
        for j, c in enumerate(CODES):
            nd[f"code_{c}"] = v["code_counts"][:, j]
        node_rows.append(nd)
        e = v["edges"].rename(columns={"node_a": "institution_a", "node_b": "institution_b"})
        edge_rows.append(e.assign(**key))
    pd.DataFrame(view_rows).to_csv(out / "data/views.csv", index=False)
    pd.concat(node_rows, ignore_index=True).to_parquet(out / "data/nodes.parquet", index=False)
    pd.concat(edge_rows, ignore_index=True).to_parquet(out / "data/edges.parquet", index=False)
    pd.DataFrame(
        {
            "institution_id": inst_ids,
            "id_kind": kind.to_numpy(),
            "institution_name": inst_name.to_numpy(),
            "country_code": country.to_numpy(),
            "who_region": [who_region(c) for c in country],
            "city": city.to_numpy(),
            "top_parent_id": parent.to_numpy(),
            "top_parent_name": parent_name,
        }
    ).to_parquet(out / "data/institutions.parquet", index=False)
    su.assign(
        std_domain=su["code"],
        written_forms=[json.dumps(f, ensure_ascii=False) for f in forms_shown],
    )[
        ["std_unit_id", "institution_id", "country_code", "std_domain", "n_units", "n_names",
         "institution_itself", "site_split", "pooled_pubs", "text", "text_status",
         "written_forms"]
    ].to_parquet(out / "data/units.parquet", index=False)  # fmt: skip
    uv_rows, un_rows, ut_rows = [], [], []
    for uw in unit_windows:
        for si, m in enumerate(uw["strata"]):
            uv_rows.append(
                {
                    "window": uw["window"],
                    "stratum": STRATUM_LABELS[si],
                    **{k: x for k, x in m.items() if k not in ("pairs", "pairs_all")},
                    **{f"pairs_{k}": m["pairs"][k] for k in ne.PAIR_KINDS[:2]},
                    "n_communities": uw["n_comm"] if si == 0 else None,
                }
            )
        ids = std_ids[uw["nodes"]]
        un_rows.append(
            pd.DataFrame(
                {
                    "window": uw["window"],
                    "std_unit_id": ids,
                    "n_publications": uw["pubs"],
                    "community": uw["comm"],
                    "x": uw["xy"][:, 0],
                    "y": uw["xy"][:, 1],
                    "x_by_institution": uw["xy2"][:, 0],
                    "y_by_institution": uw["xy2"][:, 1],
                }
            )
        )
        tt = uw["ties"]
        ut_rows.append(
            pd.DataFrame(
                {
                    "window": uw["window"],
                    "unit_a": ids[tt["src"]],
                    "unit_b": ids[tt["dst"]],
                    "weight": tt["weight"],
                    "n_publications": tt["n_shared"],
                }
            )
        )
    pd.DataFrame(uv_rows).to_csv(out / "data/unit_views.csv", index=False)
    pd.concat(un_rows, ignore_index=True).to_parquet(out / "data/unit_nodes.parquet", index=False)
    pd.concat(ut_rows, ignore_index=True).to_parquet(out / "data/unit_ties.parquet", index=False)
    check = {
        "data_sha256": hashlib.sha256(packed).hexdigest(),
        "unit_data_sha256": [hashlib.sha256(b["packed"]).hexdigest() for b in unit_blobs],
        "n_institutions": len(inst_ids),
        "n_units": n_std,
        "n_units_identified": n_std,
        "n_units_dropped": int(su["dropped"].sum()),
        "n_mix_units": int(len(u)),
        "n_pubs": len(pmids_all),
        "n_pubs_institution_networks": int(pub_f.sum()),
        "n_pubs_with_std_unit": int((scounts > 0).sum()),
        "n_unit_occurrences": int(len(unit_list)),
        "n_mix_occurrences": int(len(mix_list)),
        "std_units_sha256": ne.digest(
            std_ids,
            su["institution_id"],
            su["code"],
            su["n_units"],
            su["n_names"],
            su["pooled_pubs"],
        ),
        "n_forms_listed": int(
            sum(len(f) for f, k in zip(forms_shown, su["n_names"], strict=True) if k >= 2)
        ),
        "std_unit_counts": {
            "merged": int((su["n_units"] >= 2).sum()),
            "multi_form": int((su["n_names"] >= 2).sum()),
            "institution_itself": int(su["institution_itself"].sum()),
            "by_domain": {c: int(x) for c, x in su["code"].value_counts().sort_index().items()},
        },
        "minw": list(MINW),
        "minw_default": MINW_DEFAULT,
        "views": expected,
        "unit_views": unit_expected,
        # the cohort's authors' full names, folded (network_explorer.name_key), as SHA-256
        # digests only; the spans of shown texts that are one of them and stay, with why
        # ([unit, written form or -1 for the text, digest, reason])
        "author_name_sha256": sorted({name_sha(k) for k in all_authors.full_names()}),
        "author_names_kept": person_names_kept,
    }
    (out / "check.json").write_text(json.dumps(check, indent=1))
    times["total"] = time.perf_counter() - t_start
    manifest = {
        "script": "scripts/revision/build_network_explorer.py",
        "built_at": meta["built_at"],
        "builder_commit": meta["builder_commit"],
        "source": record,
        "standardized_units": std_record,
        "author_names": authors_record
        | {
            "full_names": len(all_authors.full_names()),
            "publications_without_a_record": no_record,
        },
        "units_run": (
            {k: v for k, v in units_run_info.items() if k != "tables"}
            | {"tables": sorted(units_run_info["tables"])}
            if units_run_info
            else f"{rel(units_run)} not built yet; the unit views were checked against the "
            "standardized-unit network network_v2_1 builds here"
        ),
        "libraries": {k: v[1][0] for k, v in LIBS.items()},
        "libraries_inlined": inlined,
        **page_fields(page, artifact_path, out),
        "data_json_bytes": raw_len,
        "data_gzip_bytes": len(packed),
        "unit_data_json_bytes": [b["raw"] for b in unit_blobs],
        "unit_data_gzip_bytes": [len(b["packed"]) for b in unit_blobs],
        "values_checked_against_run": n_checked,
        "unit_views_checked_against_network": net_checked,
        "unit_values_checked_against_units_run": run_checked,
        "layout": LAYOUT_NOTE,
        "views": [
            {
                "window": v["window"],
                "stratum": STRATUM_LABELS[v["si"]],
                "n_institutions": int(v["row"]["n_institutions"]),
                "n_edges": int(v["row"]["n_edges"]),
                "lcc_share": float(v["row"]["lcc_share"]),
                "n_publications": int(v["w"].n_rows),
                "n_communities": v["n_comm"],
                "n_communities_2plus": v["n_comm2"],
            }
            for v in views
        ],
        "unit_views": [
            {
                "window": uw["window"],
                "stratum": STRATUM_LABELS[si],
                **{k: x for k, x in m.items() if k not in ("pairs", "pairs_all")},
                "pairs": m["pairs"],
                "n_communities_2plus": uw["n_comm2"] if si == 0 else None,
            }
            for uw in unit_windows
            for si, m in enumerate(uw["strata"])
        ],
        "standardized_units_shown": {
            "units": n_std,
            "merged_from_two_or_more_units": meta["n_std_units_merged"],
            "with_two_or_more_written_forms": meta["n_std_units_multi_form"],
            "written_forms_edited": forms_edited,
            "written_forms_withheld": forms_withheld,
        },
        "unit_texts": {
            "shown": int((su["text_status"] == "kept").sum()),
            "edited": meta["texts_edited"],
            "withheld": meta["texts_withheld"],
            "dropped_from_unit_view": meta["units_dropped"],
            "institution_itself_shown_by_institution_name": int(su["institution_itself"].sum()),
            "author_name_removed": sorted(su.loc[su["person_removed"], "std_unit_id"]),
            "same_name_in_one_institution_after_author_name_removed": same_name,
            "cohort_author_names_kept": {
                r: sum(1 for x in person_names_kept if x[3] == r)
                for r in sorted({x[3] for x in person_names_kept})
            },
        },
        "countries_without_who_region": no_region,
        "seconds": {k: round(x, 2) for k, x in times.items()},
        "outputs_sha256": {
            out_rel(p, out): sha(p) for p in hashed_outputs(out, page, artifact_path)
        },
    }
    (out / "build_manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", type=Path, default=RUN_DEFAULT)
    ap.add_argument("--out", type=Path, default=OUT_DEFAULT)
    ap.add_argument(
        "--units-run",
        type=Path,
        default=UNITS_RUN_DEFAULT,
        help="the unit-level run; its network tables are compared when it exists",
    )
    ap.add_argument("--vendor", type=Path, default=None, help="folder with the two library files")
    ap.add_argument(
        "--no-artifact-page",
        action="store_true",
        help="skip network_explorer.artifact.html (the claude.ai variant); the release build",
    )
    args = ap.parse_args(argv)
    out = args.out.resolve()
    for frozen in ("data", "outputs", "outputs_v2", "Reports"):
        if out.is_relative_to(ROOT / frozen):
            raise BuildError(f"--out may not lie under {frozen}/.")
    man = build(
        args.run.resolve(),
        out,
        args.vendor,
        artifact_page=not args.no_artifact_page,
        units_run=args.units_run.resolve(),
    )
    mb = man["page_bytes"] / 1e6
    print(f"  wrote {man['page']} ({mb:.1f} MB); data {man['data_gzip_bytes'] / 1e6:.1f} MB gzip")
    for v in man["views"]:
        print(
            f"  {v['window']:>9} | {v['stratum']:<24} | {v['n_institutions']:>6} institutions "
            f"| {v['n_edges']:>6} ties | LCC {v['lcc_share']:.3f} | {v['n_publications']} pubs "
            f"| {v['n_communities_2plus']} communities"
        )
    for v in man["unit_views"]:
        print(
            f"  {v['window']:>9} | {v['stratum']:<24} | {v['n_units']:>6} units "
            f"| {v['n_ties']:>6} ties | LCC {v['lcc_share']:.3f} | {v['n_pubs']} pubs"
        )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BuildError as e:  # a message, not a traceback
        sys.exit(f"build_network_explorer: {e}")
