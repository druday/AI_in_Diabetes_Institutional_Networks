#!/usr/bin/env python3
"""Manuscript v7 and v11: the explorer's networks as GraphML files, for the repository.

Replaces the submitted GraphML files (outputs/networks/ and outputs/networks_funding/, drawn on
raw affiliation strings; frozen, superseded). Reads the tables the explorer build wrote
(scripts/revision/build_network_explorer.py; their counts were checked there against the
validated run) and writes one file per view, with no new computation:

- institutions_<window>_<stratum>.graphml: the 24 institution views (five periods and the pooled
  2016-2025 window, each whole and by funding stratum). Nodes are institutions (ROR or local
  registry ID) with name, country, WHO region, publications, partners, tie strength, component,
  Louvain community, dominant domain group and dominant domain code (most publications with
  a unit of it, ties to the first; V23 and unresolved never dominate) and the explorer's x, y;
  ties carry the 1/(k - 1) weight and the number of shared publications.
- units_<window>.graphml: the six unit views, all publications. In a v11 build (the unit views
  draw the standardized units of rules v2) nodes are standardized units (std_unit_id) with
  their institution, country, domain (std_domain), number of member units and of written forms,
  the written forms themselves (JSON list), the name the explorer shows (personal names
  removed), publications, community and the explorer's x, y; node_kind "standardized_unit". A
  build before v11 (cleaned units, unit_id) is exported as before, node_kind "unit". Ties carry
  the 1/(n - 1) weight and the number of shared publications.

Each data table must have the sha256 the explorer build recorded (build_manifest.json,
outputs_sha256); the script stops on a mismatch. The values are written as the tables hold them.

Usage:
    python scripts/revision/export_network_graphml.py [--explorer DIR]
Writes (into DIR/graphml/, default manuscript_v11/network_explorer/graphml/):
    institutions_*.graphml, units_*.graphml, MANIFEST.json (file, nodes, ties, sha256)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
EXPLORER = ROOT / "manuscript_v11/network_explorer"
NODE_COLS = ["n_publications", "partners", "strength", "component", "community", "x", "y"]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")


def clean(value):
    """A GraphML-safe value: numpy scalars to Python, missing values left out (None)."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    if isinstance(value, np.generic):
        value = value.item()
        if isinstance(value, float) and np.isnan(value):
            return None
    return value


def add_node(g: nx.Graph, key: str, attrs: dict) -> None:
    g.add_node(key, **{k: v for k, v in ((k, clean(v)) for k, v in attrs.items()) if v is not None})


def institution_graphs(data: Path):
    nodes = pd.read_parquet(data / "nodes.parquet")
    edges = pd.read_parquet(data / "edges.parquet")
    inst = pd.read_parquet(data / "institutions.parquet").set_index("institution_id")
    for (window, stratum), nv in nodes.groupby(["window", "stratum"], sort=False):
        g = nx.Graph(window=str(window), stratum=str(stratum), node_kind="institution")
        for r in nv.itertuples(index=False):
            meta = inst.loc[r.institution_id]
            add_node(
                g,
                r.institution_id,
                {
                    "name": meta["institution_name"],
                    "id_kind": meta["id_kind"],
                    "country": meta["country_code"] or "",
                    "who_region": meta["who_region"] or "",
                    "dominant_group": r.dominant_group or "",
                    "dominant_code": r.dominant_code or "",
                    **{c: getattr(r, c) for c in NODE_COLS},
                },
            )
        ev = edges[(edges["window"] == window) & (edges["stratum"] == stratum)]
        for e in ev.itertuples(index=False):
            g.add_edge(
                e.institution_a,
                e.institution_b,
                weight=float(e.weight),
                n_publications=int(e.n_publications),
            )
        yield f"institutions_{slug(window)}_{slug(stratum)}.graphml", g


def std_unit_attrs(meta: pd.Series, r) -> dict:
    """A standardized unit's GraphML attributes (v11 builds)."""
    return {
        "institution_id": meta["institution_id"] or "",
        "country": meta["country_code"] or "",
        "std_domain": meta["std_domain"] or "",
        "n_units": meta["n_units"],
        "n_written_forms": meta["n_names"],
        "written_forms": meta["written_forms"] or "[]",
        "institution_itself": bool(meta["institution_itself"]),
        "text": meta["text"] or "",
        "text_status": meta["text_status"] or "",
        "n_publications": r.n_publications,
        "community": r.community,
        "x": r.x,
        "y": r.y,
    }


def unit_graphs(data: Path):
    un = pd.read_parquet(data / "unit_nodes.parquet")
    ut = pd.read_parquet(data / "unit_ties.parquet")
    units = pd.read_parquet(data / "units.parquet")
    if "std_unit_id" in un.columns:  # v11: standardized units
        units = units.set_index("std_unit_id")
        for window, nv in un.groupby("window", sort=False):
            g = nx.Graph(
                window=str(window), stratum="All publications", node_kind="standardized_unit"
            )
            for r in nv.itertuples(index=False):
                add_node(g, r.std_unit_id, std_unit_attrs(units.loc[r.std_unit_id], r))
            tv = ut[ut["window"] == window]
            for e in tv.itertuples(index=False):
                g.add_edge(
                    e.unit_a, e.unit_b, weight=float(e.weight), n_publications=int(e.n_publications)
                )
            yield f"units_{slug(window)}.graphml", g
        return
    units = units.set_index("unit_id")
    for window, nv in un.groupby("window", sort=False):
        g = nx.Graph(window=str(window), stratum="All publications", node_kind="unit")
        for r in nv.itertuples(index=False):
            meta = units.loc[r.unit_id]
            add_node(
                g,
                r.unit_id,
                {
                    "institution_id": meta["institution_id"] or "",
                    "route": meta["route"] or "",
                    "country": meta["country_code"] or "",
                    "code": meta["code"] or "",
                    "text": meta["text"] or "",
                    "text_status": meta["text_status"] or "",
                    "n_publications": r.n_publications,
                    "community": r.community,
                    "x": r.x,
                    "y": r.y,
                },
            )
        tv = ut[ut["window"] == window]
        for e in tv.itertuples(index=False):
            g.add_edge(
                e.unit_a, e.unit_b, weight=float(e.weight), n_publications=int(e.n_publications)
            )
        yield f"units_{slug(window)}.graphml", g


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--explorer", type=Path, default=EXPLORER)
    args = ap.parse_args(argv)
    args.explorer = args.explorer.resolve()
    data = args.explorer / "data"
    built = json.loads((args.explorer / "build_manifest.json").read_text())
    recorded = {
        rel: digest
        for rel, digest in built["outputs_sha256"].items()
        if Path(rel).parent.name == "data" and rel.endswith(".parquet")
    }
    if len(recorded) < 6:
        raise SystemExit("The explorer build's manifest does not list its data tables.")
    for rel, digest in recorded.items():
        if sha(ROOT / rel) != digest:
            raise SystemExit(f"{rel}: sha256 differs from the explorer build's manifest.")
    out = args.explorer / "graphml"
    out.mkdir(parents=True, exist_ok=True)
    files = {}
    for name, g in [*institution_graphs(data), *unit_graphs(data)]:
        path = out / name
        nx.write_graphml(g, path)
        files[name] = {
            "nodes": g.number_of_nodes(),
            "ties": g.number_of_edges(),
            "sha256": sha(path),
        }
    manifest = {
        "script": "scripts/revision/export_network_graphml.py",
        "explorer_built_at": built.get("built_at"),
        "inputs_checked": sorted(recorded),
        "files": files,
    }
    (out / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({"files": len(files), "out": str(out.relative_to(ROOT))}, indent=2))


if __name__ == "__main__":
    main()
