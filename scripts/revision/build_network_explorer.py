#!/usr/bin/env python3
"""Manuscript v7: one interactive explorer of the harmonized collaboration networks, by institution
and by unit.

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
  a3_network/institutions_by_period.csv;
- the unit view: nodes are the labeling units (data/labels_v2/units.parquet: the cleaned,
  deduplicated affiliations, the departments, centers, schools and hospitals) on the same
  network-series publications, including units whose institution was not identified; ties are
  units sharing a publication, weight 1/(n_units - 1) per pair, as A13 counts unit pairs
  (network_v2_1.unit_pair_table). The build stops unless, for every window and funding stratum,
  the eligible publications (two or more units) and the unit pairs within one institution,
  between institutions and with an unidentified unit equal a13_within_between/
  pairs_by_window.csv. A unit whose text holds an e-mail address is left out of the unit view
  (network_explorer.drop_unit; none in this run); the counts shown are then those of the kept
  units, and both are recorded.

Every input file read here must have the sha256 the run's manifest records (outputs_v2/
analysis_v2_1/institutions_validated/MANIFEST.json), and the run tables compared against must
have the manifest's output sha256.

Layouts (network_explorer.structured_layout; seeds fixed): Louvain communities (networkx,
weighted), each connected component laid out on its own, the large ones in two levels with every
community in its own disc (LinLog ForceAtlas2 with hub dissuasion places the discs, which are
then pushed apart). Institution views: the largest component in the middle and the other
components and the isolates on rings around it as separate cliques; one layout per view, periods
turned onto the pooled view and strata onto their window. Unit views: the components packed in a
grid, largest first, left to right and top to bottom (most are one publication's clique, which
rings would pack too tightly to read); one layout per window (the strata show the window's
positions and communities), and a second one with each institution's units drawn together
(grouped_layout). The page can run ForceAtlas2 live from these
positions (a web worker written into the page; LinLog attraction, the mean tie weighted 1). The
page draws ties inside a community clearly and ties between communities faintly (these are about
a quarter of the ties drawn but most of their length). "Show its units" lays out one institution's
units and their partner units in the browser by ForceAtlas2 on their ties, so that each
publication's units gather into a clique (or, arranged by institution, each partner institution's
units in a group around the middle).

Per institution the page also shows the domain mix of its units' final codes (audit overrides
applied): for each code and analysis group A-H, the number of the view's publications in which
the institution has a unit of it, its dominant group and its dominant domain code (the most such
publications, ties to the first; over V01-V22 only, so V23 and unresolved never dominate;
network_explorer.dominant). The map can be colored by either; the 22 code colors are tokens of
the page, chosen to be told apart (not shades of the group colors) and validated with the
dataviz palette checks. check.json holds the values the page must reproduce, per
institution view and per unit view (scripts/revision/check_network_explorer.mjs).

Unit texts are the cleaned affiliations; the page shows them after network_explorer.
display_unit_text (author tags, correspondence notes and personal names removed). ROR acronyms
are shown without their language tags ("no_lang_code: BUH; en: HUB" -> "BUH, HUB"). No model
calls and no network access; the page loads sigma.js 2.4.0 and graphology 0.25.4 from cdnjs
(jsDelivr as fallback) unless --vendor DIR holds graphology.umd.min.js and sigma.min.js, which
are then inlined so the page works offline. The data are embedded gzip-compressed and
base64-encoded: one blob for the institution views, the units and the publications, unpacked
when the page opens, and one per window for the unit layouts, unpacked when that unit view is
first opened.

Usage:
    python scripts/revision/build_network_explorer.py [--run DIR] [--out DIR] [--vendor DIR]
        [--no-artifact-page]
Writes (into --out, default manuscript_v7/network_explorer/):
    network_explorer.html, network_explorer.artifact.html (not with --no-artifact-page, the
    release build: the page without its document skeleton, for a claude.ai artifact; a stale
    copy from an earlier build is removed), check.json, build_manifest.json,
    data/views.csv, data/nodes.parquet, data/edges.parquet, data/institutions.parquet,
    data/units.parquet, data/unit_views.csv, data/unit_nodes.parquet, data/unit_ties.parquet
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
OUT_DEFAULT = ROOT / "manuscript_v7/network_explorer"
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


def page_fields(page: Path, artifact_page: Path | None) -> dict:
    """The manifest's page entries; artifact_page only when that variant was written."""
    fields = {"page": rel(page), "page_bytes": page.stat().st_size}
    if artifact_page is not None:
        fields["artifact_page"] = rel(artifact_page)
    return fields


def hashed_outputs(out: Path, page: Path, artifact_page: Path | None) -> list[Path]:
    """The files whose SHA-256 the manifest records: the pages written, check.json, data/."""
    pages = [page] if artifact_page is None else [page, artifact_page]
    return [*pages, out / "check.json", *sorted((out / "data").iterdir())]


def rel(path: Path) -> str:
    """The path relative to the repository, or absolute when it lies outside (a test build)."""
    p = path.resolve()
    return str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)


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


def code_and_group_names(cfg: dict) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    names = {}
    for line in CODEBOOK_PROMPT.read_text().splitlines():
        m = re.match(r"^\| (V\d\d) \| ([^|]+?) \| (.+?) \|$", line)
        if m:
            names[m.group(1)] = m.group(2).strip()
    names["UNRESOLVED"] = "Unresolved"
    group_names = dict(re.findall(r"\|\s*([A-H])\. ([^|]+?)\s*\|", CODEBOOK_DRAFT.read_text()))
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
        }
    ).set_index("ror_id")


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


def build(run: Path, out: Path, vendor: Path | None, artifact_page: bool = True) -> dict:
    t_start = time.perf_counter()
    times: dict[str, float] = {}
    cfg = yaml.safe_load(ANALYSIS_YAML.read_text())
    paths = input_paths(cfg)
    record = check_inputs(run, paths)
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
    units = pd.read_parquet(paths["units"], columns=["unit_id", "unit_text"])
    institutions = pd.read_parquet(paths["institutions"])
    registry = pd.read_parquet(paths["local_registry"])
    funding = pd.read_parquet(paths["funding"])
    dump = read_dump_csv(paths["ror_dump"])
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
    # Every unit on a network-series publication of the pooled window: those whose institution
    # is identified first (by institution, then publications), then the others. Every such
    # publication with a unit, its units ascending; f marks the publications of the institution
    # networks (at least one identified institution).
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
    text = units.set_index("unit_id")["unit_text"].reindex(u["unit_id"])
    if text.isna().any():
        raise BuildError("A unit has no text in units.parquet.")
    shown = [ne.display_unit_text(x) for x in text]
    u["text"] = [s for s, _ in shown]
    u["text_status"] = [k for _, k in shown]
    u["dropped"] = [ne.drop_unit(x) for x in text]
    irow = institutions.assign(unit_id=institutions["unit_id"].astype(str)).set_index("unit_id")
    u["route"] = u["unit_id"].map(irow["route"])
    if not u["route"].isin(ROUTES).all():
        raise BuildError("A unit has a route outside the five routes.")
    if (u["unidentified"] != u["route"].eq("not_identifiable")).any():
        raise BuildError("Units without an institution are not exactly the not_identifiable ones.")
    n_ident = int((~u["unidentified"]).sum())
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
    unit_ptr = np.concatenate([[0], np.cumsum(counts)])
    unit_list = oa["u"].to_numpy()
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
        ucount = sub.groupby("u").size()
        top = np.argsort(-v["inst"]["n_publications"].to_numpy(), kind="stable")[:5]
        sample = []
        for li in top:
            g = int(nodes[li])
            uu = sub.loc[sub["inst"] == g].groupby("u").size().sort_index()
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

    # --- unit views: the network, checked against A13, communities and layouts ---------
    t0 = time.perf_counter()
    inst_of_unit = u["inst"].fillna(-1).astype(np.int64).to_numpy()
    keep = ~u["dropped"].to_numpy()
    unit_country = np.array([country.iloc[i] if i >= 0 else "" for i in inst_of_unit], dtype=object)
    pt = ne.unit_pairs(unit_ptr, unit_list)
    a13 = pd.read_csv(run / "a13_within_between/pairs_by_window.csv")
    unit_windows = []
    unit_expected = []
    a13_checked = 0
    for wi, (fam, lab, _s, _e) in enumerate(wins):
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
        group = np.where(own >= 0, own, len(inst_ids) + wnodes)
        pos_i = ne.grouped_layout(n, src, dst, wt, group, order, seed=seed + 1, pack="grid")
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
        wloc = np.full(len(u), -1, np.int64)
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
            ref = a13.loc[
                (a13["family"] == fam)
                & (a13["window"] == lab)
                & (a13["variant"] == "main")
                & (a13["group_kind"] == ("all" if si == 0 else "stratum"))
                & (a13["group"] == ("all" if si == 0 else STRATA[si - 1]))
            ]
            if len(ref) != 1:
                raise BuildError(f"{what}: A13 has {len(ref)} rows for this view, not one.")
            ref = ref.iloc[0]
            got = {"n_eligible": uv["n_eligible"]} | {
                f"n_pairs_{k}": uv["pairs_all"][k] for k in ne.PAIR_KINDS
            }
            bad = [f"{k} {x} vs {ref[k]}" for k, x in got.items() if int(ref[k]) != x]
            if bad:
                raise BuildError(f"{what}: the unit pairs differ from A13 ({', '.join(bad)}).")
            a13_checked += len(got)
            if int(uv["n_shared"].sum()) != sum(uv["pairs_kept"].values()):
                raise BuildError(f"{what}: the ties do not hold every kept unit pair.")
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
                    "community_legend": [int(x) for x in legend],
                    "sample": [
                        {
                            "u": int(uv["nodes"][i]),
                            "id": u["unit_id"].iloc[int(uv["nodes"][i])],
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
        "texts_edited": int((u["text_status"] == "edited").sum()),
        "texts_withheld": int((u["text_status"] == "withheld").sum()),
        "units_dropped": int(u["dropped"].sum()),
        "no_region": no_region,
        "a13_values_checked": a13_checked,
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
        },
        "units": {
            "n_ident": n_ident,
            "id": [x[1:] if x.startswith("u") else x for x in u["unit_id"]],
            "i": ne.b64(u["inst"].fillna(65535).astype(int), "u2"),
            "c": ne.b64(u["code"].map(CODES.index), "u1"),
            "r": ne.b64(u["route"].map(ROUTES.index), "u1"),
            "t": list(u["text"]),
            "h": ne.b64((u["text_status"] == "withheld").astype(int), "u1"),
            "d": ne.b64(u["dropped"].astype(int), "u1"),
        },
    }
    if not all(x.startswith("u") for x in u["unit_id"]):
        raise BuildError("A unit ID does not start with u.")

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
    u.assign(institution_id=u["institution_id"].fillna(""), country_code=unit_country)[
        ["unit_id", "institution_id", "route", "country_code", "code", "pooled_pubs", "text",
         "text_status", "dropped"]
    ].to_parquet(out / "data/units.parquet", index=False)  # fmt: skip
    uv_rows, un_rows, ut_rows = [], [], []
    for uw in unit_windows:
        for si, m in enumerate(uw["strata"]):
            uv_rows.append(
                {
                    "window": uw["window"],
                    "stratum": STRATUM_LABELS[si],
                    **{k: x for k, x in m.items() if k not in ("pairs", "pairs_all")},
                    **{f"pairs_{k}": m["pairs"][k] for k in ne.PAIR_KINDS},
                    **{f"a13_pairs_{k}": m["pairs_all"][k] for k in ne.PAIR_KINDS},
                    "n_communities": uw["n_comm"] if si == 0 else None,
                }
            )
        ids = u["unit_id"].to_numpy()[uw["nodes"]]
        un_rows.append(
            pd.DataFrame(
                {
                    "window": uw["window"],
                    "unit_id": ids,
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
        "n_units": len(u),
        "n_units_identified": n_ident,
        "n_units_dropped": int(u["dropped"].sum()),
        "n_pubs": len(pmids_all),
        "n_pubs_institution_networks": int(pub_f.sum()),
        "n_unit_occurrences": int(len(oa)),
        "minw": list(MINW),
        "minw_default": MINW_DEFAULT,
        "views": expected,
        "unit_views": unit_expected,
    }
    (out / "check.json").write_text(json.dumps(check, indent=1))
    times["total"] = time.perf_counter() - t_start
    manifest = {
        "script": "scripts/revision/build_network_explorer.py",
        "built_at": meta["built_at"],
        "builder_commit": meta["builder_commit"],
        "source": record,
        "libraries": {k: v[1][0] for k, v in LIBS.items()},
        "libraries_inlined": inlined,
        **page_fields(page, artifact_path),
        "data_json_bytes": raw_len,
        "data_gzip_bytes": len(packed),
        "unit_data_json_bytes": [b["raw"] for b in unit_blobs],
        "unit_data_gzip_bytes": [len(b["packed"]) for b in unit_blobs],
        "values_checked_against_run": n_checked,
        "unit_values_checked_against_a13": a13_checked,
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
        "unit_texts": {
            "shown": int((u["text_status"] == "kept").sum()),
            "edited": meta["texts_edited"],
            "withheld": meta["texts_withheld"],
            "dropped_from_unit_view": meta["units_dropped"],
        },
        "countries_without_who_region": no_region,
        "seconds": {k: round(x, 2) for k, x in times.items()},
        "outputs_sha256": {rel(p): sha(p) for p in hashed_outputs(out, page, artifact_path)},
    }
    (out / "build_manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", type=Path, default=RUN_DEFAULT)
    ap.add_argument("--out", type=Path, default=OUT_DEFAULT)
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
    man = build(args.run.resolve(), out, args.vendor, artifact_page=not args.no_artifact_page)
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
    sys.exit(main())
