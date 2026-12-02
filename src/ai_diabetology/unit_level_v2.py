"""The standardized-unit level of the network analysis, and the four-level comparison.

Decision of the first author (Uday, 30 Nov 2026): collaboration is reported at two co-primary
levels, institutions (network_v2_1 on unit_institution_all) and standardized units (departments,
divisions, centers, institutes and laboratories named in affiliations, standardized within each
institution by rules v2: config/units_std_v2.yaml and its lock, unit_std.py, unit_std_build.py).
The paper's story has three levels plus a check: affiliation text as nodes (naming noise
exaggerates fragmentation), institutions (aggregation exaggerates integration), standardized
units (closest to where collaboration is carried out), and institution x domain ("field within
institution", an upper bound for units, a sensitivity analysis).

Nothing here re-implements a network measure. A level is a node map, unit_id -> node_id (NA for
no node), handed to network_v2_1.publication_nodes; every window, metric, null chain, subsample,
tier and retention count then comes from network_v2_1 exactly as for institutions. Swapping the
node map is the only difference between the levels.

Rules built in (each tested in tests/test_unit_level_v2.py from the fault it guards against):

- A unit-level node is a standardized unit (std_unit_id). A unit is a node only when the frozen
  build marked it is_node; a unit coded V23 (it names no department, S6) or with no institution
  (S1) is never a node, whatever the flag says. A node unit without a standardized unit, or a
  non-node unit with one, is refused.
- A standardized unit belongs to one institution, and that institution is the unit's own in the
  institution table the network level reads (unit_institution_all); a standardized-unit table
  built from another institution table is refused.
- Two units merged into one standardized unit on one paper are one node (k counts distinct
  standardized units), so two spellings of one department never make a tie.
- Institution x domain nests the standardized units: its node is (institution, standardized
  domain) of the same node units, so each standardized unit lies inside exactly one
  institution x domain node and each of those inside one institution.
- A tie between two standardized units is within one institution when both units belong to the
  same institution and between institutions otherwise; ties are counted as distinct pairs and as
  fractional tie weight (the sum over publications of 1/(k-1), k distinct standardized units).
- The level table takes the affiliation-text level from the s07_strings variant and the
  institution level from the main variant (s01 for the 2019-2025 windows) of the institution
  run, and refuses a level or window that is missing or given twice.
- The "close pairs merged" sensitivity (an upper bound for merging, after the hand check found
  under-merging: 39 of 64 judged close kept-apart pairs were judged the same unit): every close
  pair as the hand check defines it (scripts/revision/unit_std_check.close_candidates, no
  exclusions) is merged transitively (union-find), each connected group of close pairs becomes
  one node named by its smallest std_unit_id, and every other standardized unit keeps its node.
  A pair across two institutions or two standardized domains, a pair with an institution_itself
  unit, and a pair with a unit that is not a node are refused; with no pairs the node map is the
  standardized-unit node map itself.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd

from ai_diabetology import network_v2_1 as nw
from ai_diabetology.analysis_v2_1 import GuardError

LEVELS = ("affiliation_text", "standardized_units", "institution_domain", "institutions")
CLOSE_MERGED = "standardized_units_close_merged"
LEVELS_WITH_CLOSE_MERGED = (
    "affiliation_text",
    "standardized_units",
    CLOSE_MERGED,
    "institution_domain",
    "institutions",
)
LEVEL_LABELS = {
    "affiliation_text": "Affiliation text as nodes",
    "standardized_units": "Standardized units",
    CLOSE_MERGED: "Standardized units, close pairs merged",
    "institution_domain": "Institution x domain",
    "institutions": "Institutions",
}
CLOSE_PAIR_COLUMNS = ("institution_id", "std_domain", "std_unit_a", "std_unit_b")
UNIT_NOT_SPECIFIED = "V23"
NODE_KIND = "std_unit"
INST_DOMAIN_KIND = "inst_domain"
STD_UNIT_COLUMNS = ("unit_id", "institution_id", "id_kind", "code", "is_node", "std_unit_id")
# network_v2_1 names its node counts after institutions; at the unit level they count nodes.
RENAME = {
    "n_institutions": "n_nodes",
    "n_publications_no_institution": "n_publications_no_node",
    "n_units_unidentified": "n_units_not_node",
    "n_occurrences_unidentified": "n_occurrences_not_node",
    "n_publications_with_unidentified": "n_publications_with_not_node",
}
BAND_METRICS = ("lcc_share", "transitivity", "n_components")
SIZE_MATCHED_METRICS = ("n_institutions", "n_edges", "lcc_share", "transitivity")
LEVEL_FAMILIES = ("period", "pooled", "s01")


# --------------------------------------------------------------------------------------
# Node maps
# --------------------------------------------------------------------------------------


def _std_frame(std_units: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in STD_UNIT_COLUMNS if c not in std_units.columns]
    if missing:
        raise GuardError(f"The standardized-unit table lacks {missing}.")
    t = std_units[list(STD_UNIT_COLUMNS) + (["std_domain"] if "std_domain" in std_units else [])]
    t = t.copy()
    if t["unit_id"].isna().any():
        raise GuardError("The standardized-unit table has a row with no unit_id.")
    t["unit_id"] = t["unit_id"].astype(str)
    if t["unit_id"].duplicated().any():
        dup = t.loc[t["unit_id"].duplicated(), "unit_id"].head(5).tolist()
        raise GuardError(f"The standardized-unit table lists a unit more than once, e.g. {dup}.")
    if t["is_node"].isna().any():
        raise GuardError("The standardized-unit table has a missing is_node flag.")
    t["is_node"] = t["is_node"].astype(bool)
    for col in ("institution_id", "std_unit_id", "code", "id_kind"):
        s = t[col].astype("string").str.strip()
        t[col] = s.where(s.ne(""), pd.NA)
    return t


def std_unit_node_map(
    std_units: pd.DataFrame, institutions: pd.DataFrame | None = None
) -> pd.DataFrame:
    """unit_id -> node_id (the standardized unit, NA for no node) and id_kind, one row per unit.

    Refused: a V23 unit or a unit without an institution marked as a node; a node unit without a
    standardized unit, or a non-node unit with one; a standardized unit at two institutions; and,
    with institutions (unit_institution_all), a unit whose institution differs from that table's
    or a unit that table does not list."""
    t = _std_frame(std_units)
    node = t["is_node"]
    v23 = t["code"].eq(UNIT_NOT_SPECIFIED).fillna(False)
    no_inst = t["institution_id"].isna() | t["id_kind"].eq("none").fillna(False)
    if (node & v23).any():
        raise GuardError("A unit coded V23 (it names no department) is marked as a node.")
    if (node & no_inst).any():
        raise GuardError("A unit without an institution is marked as a node.")
    if (node & t["std_unit_id"].isna()).any():
        raise GuardError("A node unit has no standardized unit.")
    if (~node & t["std_unit_id"].notna()).any():
        raise GuardError("A unit that is not a node carries a standardized unit.")
    std_unit_institutions(t)
    if institutions is not None:
        check_institutions(t, institutions)
    return pd.DataFrame(
        {
            "unit_id": t["unit_id"].to_numpy(),
            "node_id": t["std_unit_id"].where(node).to_numpy(),
            "id_kind": np.where(node, NODE_KIND, "none"),
        }
    ).astype({"node_id": "string", "id_kind": "string"})


def check_institutions(std_units: pd.DataFrame, institutions: pd.DataFrame) -> None:
    """Every unit of the standardized-unit table has the institution the institution level gives
    it (unit_institution_all), and both tables list the same units."""
    t = _std_frame(std_units)
    for col in ("unit_id", "institution_id"):
        if col not in institutions.columns:
            raise GuardError(f"The institution table lacks {col!r}.")
    inst = institutions[["unit_id", "institution_id"]].copy()
    inst["unit_id"] = inst["unit_id"].astype(str)
    if inst["unit_id"].duplicated().any():
        raise GuardError("The institution table lists a unit more than once.")
    a, b = set(t["unit_id"]), set(inst["unit_id"])
    if a != b:
        raise GuardError(
            f"The standardized-unit and institution tables list different units "
            f"({len(a - b)} only in the first, {len(b - a)} only in the second)."
        )
    s = inst["institution_id"].astype("string").str.strip()
    inst["institution_id"] = s.where(s.ne(""), pd.NA)
    m = t[["unit_id", "institution_id"]].merge(
        inst, on="unit_id", suffixes=("", "_inst"), validate="one_to_one"
    )
    differ = ~(
        (m["institution_id"] == m["institution_id_inst"]).fillna(False)
        | (m["institution_id"].isna() & m["institution_id_inst"].isna())
    )
    if differ.any():
        raise GuardError(
            f"{int(differ.sum())} units have another institution in the standardized-unit table "
            "than in the institution table (it was built from another institution table)."
        )


def std_unit_institutions(std_units: pd.DataFrame) -> pd.Series:
    """std_unit_id -> institution_id of the node units; a standardized unit at two institutions
    is refused."""
    t = std_units
    if "is_node" not in t.columns or "std_unit_id" not in t.columns:
        raise GuardError("The standardized-unit table needs is_node and std_unit_id.")
    n = t.loc[
        t["is_node"].astype(bool) & t["std_unit_id"].notna(), ["std_unit_id", "institution_id"]
    ]
    n = n.astype(str).drop_duplicates()
    if n["std_unit_id"].duplicated().any():
        dup = n.loc[n["std_unit_id"].duplicated(), "std_unit_id"].head(5).tolist()
        raise GuardError(f"A standardized unit belongs to two institutions, e.g. {dup}.")
    return n.set_index("std_unit_id")["institution_id"].sort_index()


def std_unit_domains(std_units: pd.DataFrame) -> pd.Series:
    """std_unit_id -> std_domain of the node units; a standardized unit with two domains is
    refused (the build resolves members' domains to one, S5)."""
    if "std_domain" not in std_units.columns:
        raise GuardError("The standardized-unit table lacks std_domain.")
    t = std_units.loc[std_units["is_node"].astype(bool), ["std_unit_id", "std_domain"]]
    if t["std_domain"].isna().any():
        raise GuardError("A node unit has no standardized domain.")
    t = t.astype(str).drop_duplicates()
    if t["std_unit_id"].duplicated().any():
        raise GuardError("A standardized unit carries two standardized domains.")
    return t.set_index("std_unit_id")["std_domain"].sort_index()


def institution_domain_map(std_units: pd.DataFrame) -> pd.DataFrame:
    """unit_id -> "institution|standardized domain" for the node units (NA otherwise): the
    institution x domain level, nesting the standardized units."""
    nodes = std_unit_node_map(std_units)
    dom = std_unit_domains(_std_frame(std_units))
    inst = std_unit_institutions(_std_frame(std_units))
    su = nodes["node_id"]
    node = inst.reindex(su.astype(object)).to_numpy(dtype=object)
    d = dom.reindex(su.astype(object)).to_numpy(dtype=object)
    key = pd.Series(node, dtype="string") + "|" + pd.Series(d, dtype="string")
    key = key.where(su.notna().to_numpy())
    return pd.DataFrame(
        {
            "unit_id": nodes["unit_id"].to_numpy(),
            "node_id": key.to_numpy(),
            "id_kind": np.where(su.notna(), INST_DOMAIN_KIND, "none"),
        }
    ).astype({"node_id": "string", "id_kind": "string"})


def close_merge_groups(pairs: pd.DataFrame, table: pd.DataFrame) -> pd.DataFrame:
    """The transitive merge of close pairs: one row per standardized unit in some pair, with its
    group (the smallest std_unit_id of its connected group of close pairs) and the group's size.

    pairs: close_candidates' rows (institution_id, std_domain, std_unit_a, std_unit_b);
    table: std_unit_table (std_unit_id, institution_id, std_domain, institution_itself). Refused:
    a pair unit the table does not list, a pair unit that is the institution itself, and a pair
    whose units, or whose stated institution or domain, differ in institution or domain."""
    cols = ["std_unit_id", "group_id", "group_size", "institution_id", "std_domain"]
    missing = [c for c in CLOSE_PAIR_COLUMNS if c not in pairs.columns]
    if len(pairs) and missing:
        raise GuardError(f"The close pairs lack {missing}.")
    if not len(pairs):
        return pd.DataFrame({c: pd.Series(dtype="string") for c in cols}).astype(
            {"group_size": "int64"}
        )
    for c in ("std_unit_id", "institution_id", "std_domain", "institution_itself"):
        if c not in table.columns:
            raise GuardError(f"The standardized-unit table lacks {c!r}.")
    info = table.set_index(table["std_unit_id"].astype(str))
    if info.index.duplicated().any():
        raise GuardError("The standardized-unit table lists a standardized unit twice.")
    a = pairs["std_unit_a"].astype(str).to_numpy()
    b = pairs["std_unit_b"].astype(str).to_numpy()
    ids = pd.Index(np.unique(np.r_[a, b]))
    unknown = ids.difference(info.index)
    if len(unknown):
        raise GuardError(f"{len(unknown)} close-pair units are not in the table: {unknown[:3]}.")
    if (a == b).any():
        raise GuardError("A close pair joins a standardized unit with itself.")
    if info.loc[ids, "institution_itself"].astype(bool).any():
        raise GuardError("A close pair holds a unit that is the institution itself.")
    inst = info["institution_id"].astype(str)
    dom = info["std_domain"].astype(str)
    if (inst.loc[a].to_numpy() != inst.loc[b].to_numpy()).any():
        raise GuardError("A close pair joins two institutions.")
    if (dom.loc[a].to_numpy() != dom.loc[b].to_numpy()).any():
        raise GuardError("A close pair joins two standardized domains.")
    if (pairs["institution_id"].astype(str).to_numpy() != inst.loc[a].to_numpy()).any() or (
        pairs["std_domain"].astype(str).to_numpy() != dom.loc[a].to_numpy()
    ).any():
        raise GuardError("A close pair states another institution or domain than its units'.")
    parent = {x: x for x in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for x, y in zip(a, b, strict=True):
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[max(rx, ry)] = min(rx, ry)
    root = pd.Series([find(x) for x in ids], index=ids)
    first = root.groupby(root).transform(lambda g: min(g.index))
    out = pd.DataFrame(
        {
            "std_unit_id": ids.to_numpy(),
            "group_id": first.to_numpy(),
            "institution_id": inst.loc[ids].to_numpy(),
            "std_domain": dom.loc[ids].to_numpy(),
        }
    )
    out["group_size"] = out.groupby("group_id")["std_unit_id"].transform("size").astype("int64")
    out = out.sort_values(["group_id", "std_unit_id"]).reset_index(drop=True)
    return out[cols].astype({c: "string" for c in cols if c != "group_size"})


def close_merged_node_map(
    std_units: pd.DataFrame,
    table: pd.DataFrame,
    pairs: pd.DataFrame,
    institutions: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The "close pairs merged" node map (unit_id -> node_id, id_kind) and its groups
    (close_merge_groups). Starts from std_unit_node_map (its refusals apply: V23 units and units
    without an institution are never nodes); a unit whose standardized unit is in a group takes
    the group's node, every other unit keeps its standardized unit. A close-pair unit that is
    not a node, or whose institution or domain in std_units differs from the table's, is
    refused. With no pairs the result is std_unit_node_map's, unchanged."""
    base = std_unit_node_map(std_units, institutions)
    groups = close_merge_groups(pairs, table)
    if not len(groups):
        return base, groups
    t = _std_frame(std_units)
    inst_of = std_unit_institutions(t)
    dom_of = std_unit_domains(t)
    g = groups.set_index(groups["std_unit_id"].astype(str))
    not_node = g.index.difference(inst_of.index)
    if len(not_node):
        raise GuardError(f"{len(not_node)} close-pair units are not node standardized units.")
    if (inst_of.loc[g.index].to_numpy() != g["institution_id"].astype(str).to_numpy()).any():
        raise GuardError("A close-pair unit has another institution in std_units than the table.")
    if (dom_of.loc[g.index].to_numpy() != g["std_domain"].astype(str).to_numpy()).any():
        raise GuardError("A close-pair unit has another domain in std_units than the table.")
    to_group = g["group_id"].astype(str)
    node = base["node_id"].astype(object)
    mapped = node.map(to_group)
    new = mapped.where(mapped.notna(), node)
    out = base.copy()
    out["node_id"] = pd.array(new.to_numpy(), dtype="string")
    return out, groups


def node_attributes(nodes: pd.DataFrame, of: pd.Series) -> pd.Series:
    """std_unit_id -> institution (or domain), cut to the node ids of a node map. A merged
    node is named by one of its standardized units, which shares the group's institution and
    domain (close_merged_node_map checks it), so the value is the node's."""
    m = nodes.loc[nodes["node_id"].notna(), ["node_id"]].copy()
    m["std_unit_id"] = m["node_id"].astype(str)
    ids = sorted(set(m["std_unit_id"]))
    missing = [x for x in ids if x not in of.index]
    if missing:
        raise GuardError(f"{len(missing)} nodes have no value, e.g. {missing[:3]}.")
    return of.loc[ids]


def std_occurrences(occ: pd.DataFrame, nodes: pd.DataFrame) -> pd.DataFrame:
    """Occurrences at the standardized-unit level for network_v2_1.unit_pair_table: the column
    unit_id holds the standardized unit; units that are not nodes are left out and the rows are
    de-duplicated on (pmid, standardized unit). occ: pmid, unit_id, year, in_network_series."""
    for col in ("pmid", "unit_id", "year", "in_network_series"):
        if col not in occ.columns:
            raise GuardError(f"The occurrences lack {col!r}.")
    m = nodes[["unit_id", "node_id"]].assign(unit_id=lambda d: d["unit_id"].astype(str))
    o = occ.assign(unit_id=occ["unit_id"].astype(str))
    unmapped = ~o["unit_id"].isin(m["unit_id"])
    if unmapped.any():
        raise GuardError(f"{int(o.loc[unmapped, 'unit_id'].nunique())} units have no node row.")
    o = o.merge(m, on="unit_id", how="left", validate="many_to_one")
    o = o.loc[o["node_id"].notna()]
    o = o.assign(unit_id=o["node_id"].astype(str)).drop(columns=["node_id"])
    return o.drop_duplicates(["pmid", "unit_id"]).reset_index(drop=True)


def institution_nodes_of(inst_of: pd.Series) -> pd.DataFrame:
    """The node map unit_pair_table takes, keyed on standardized units: std_unit_id ->
    institution_id (every standardized unit has one)."""
    return pd.DataFrame(
        {"unit_id": inst_of.index.astype(str), "node_id": inst_of.to_numpy()}
    ).astype({"node_id": "string"})


# --------------------------------------------------------------------------------------
# Ties within one institution and between institutions
# --------------------------------------------------------------------------------------


def tie_kind_row(w: nw.Window, inst_of: pd.Series) -> dict[str, Any]:
    """A window's standardized-unit ties split by kind: within one institution (both units at
    one institution) or between institutions. Counts distinct ties, tie instances (publications
    per tie, summed) and fractional tie weight (sum of 1/(k-1))."""
    e = nw.edge_table(w)
    ia = e["node_a"].map(inst_of)
    ib = e["node_b"].map(inst_of)
    if ia.isna().any() or ib.isna().any():
        raise GuardError("A standardized unit in the window has no institution.")
    within = (ia == ib).to_numpy()
    n = len(e)
    weight = e["weight"].to_numpy(dtype=float)
    pubs = e["n_publications"].to_numpy(dtype=float)

    def share(x: float, tot: float) -> float:
        return float(x) / float(tot) if tot else float("nan")

    return {
        "family": w.family,
        "window": w.label,
        "start_year": w.start_year,
        "end_year": w.end_year,
        "n_ties": n,
        "n_ties_within": int(within.sum()),
        "n_ties_between": int((~within).sum()),
        "share_ties_within": share(within.sum(), n),
        "share_ties_between": share((~within).sum(), n),
        "tie_instances": float(pubs.sum()),
        "tie_instances_within": float(pubs[within].sum()),
        "share_tie_instances_within": share(pubs[within].sum(), pubs.sum()),
        "tie_weight": float(weight.sum()),
        "tie_weight_within": float(weight[within].sum()),
        "tie_weight_between": float(weight[~within].sum()),
        "share_tie_weight_within": share(weight[within].sum(), weight.sum()),
        "share_tie_weight_between": share(weight[~within].sum(), weight.sum()),
        "n_institutions_with_a_node": int(pd.Series(w.node_ids).map(inst_of).nunique()),
    }


# --------------------------------------------------------------------------------------
# Output naming
# --------------------------------------------------------------------------------------


def rename_level_columns(df: pd.DataFrame) -> pd.DataFrame:
    """network_v2_1's institution names for node counts, renamed for a node level (columns, and
    the metric column's values in long tables)."""
    out = df.rename(columns=RENAME)
    if "metric" in out.columns:
        out["metric"] = out["metric"].replace(RENAME)
    return out


def band_position(observed: float, lo: float, hi: float) -> str:
    """below, inside or above the null's 2.5-97.5 band; undefined when any value is not finite
    (the institution run's definition)."""
    if not all(np.isfinite([observed, lo, hi])):
        return "undefined"
    return "below" if observed < lo else ("above" if observed > hi else "inside")


# --------------------------------------------------------------------------------------
# The four-level table
# --------------------------------------------------------------------------------------


def _node_col(df: pd.DataFrame) -> str:
    for c in ("n_nodes", "n_institutions"):
        if c in df.columns:
            return c
    raise GuardError("A network table has no node count (n_nodes or n_institutions).")


def level_part(
    level: str,
    source: str,
    network: pd.DataFrame,
    null: pd.DataFrame | None = None,
    subsample: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """One level's rows of the table: one row per window of network (already cut to the level's
    variant), with the null's band for BAND_METRICS where null has the window (null_rows "all"
    only) and the size-matched means and 2.5-97.5 percentiles where subsample has it."""
    if level not in LEVEL_LABELS:
        raise GuardError(f"Unknown level {level!r}; use one of {tuple(LEVEL_LABELS)}.")
    if network[["family", "window"]].duplicated().any():
        raise GuardError(f"Level {level} lists a window twice.")
    nodes = _node_col(network)
    rows = []
    for r in network.itertuples(index=False):
        rd = r._asdict()
        row: dict[str, Any] = {
            "level": level,
            "level_label": LEVEL_LABELS[level],
            "family": rd["family"],
            "window": rd["window"],
            "start_year": int(rd["start_year"]),
            "end_year": int(rd["end_year"]),
            "source": source,
            "n_rows": int(rd["n_rows"]),
            "n_nodes": int(rd[nodes]),
            "n_edges": int(rd["n_edges"]),
            "isolate_share": float(rd["isolate_share"]),
            "mean_partners": float(rd["mean_partners"]),
            "n_components_multi": int(rd["n_components_multi"]),
        }
        for m in BAND_METRICS:
            row[m] = float(rd[m])
        nr = pd.DataFrame()
        if null is not None and len(null):
            nr = null.loc[
                (null["family"] == rd["family"])
                & (null["window"] == rd["window"])
                & (null["null_rows"] == "all")
            ]
        row["null_computed"] = bool(len(nr))
        for m in BAND_METRICS:
            x = nr.loc[nr["metric"] == m] if len(nr) else nr
            if len(x) > 1:
                raise GuardError(f"Level {level}, window {rd['window']}: {m} has two null rows.")
            if len(x):
                x = x.iloc[0]
                if not np.isclose(float(x["observed"]), row[m], rtol=1e-9, equal_nan=True):
                    raise GuardError(
                        f"Level {level}, window {rd['window']}: the null's observed {m} is not "
                        "the network's."
                    )
                row[f"{m}_null_mean"] = float(x["null_mean"])
                row[f"{m}_band_lo"] = float(x["band_lo"])
                row[f"{m}_band_hi"] = float(x["band_hi"])
                row[f"{m}_position"] = band_position(
                    row[m], row[f"{m}_band_lo"], row[f"{m}_band_hi"]
                )
                row[f"{m}_p_two_sided"] = float(x["p_two_sided"])
            else:
                for s in ("null_mean", "band_lo", "band_hi", "p_two_sided"):
                    row[f"{m}_{s}"] = float("nan")
                row[f"{m}_position"] = "not computed"
        sr = pd.DataFrame()
        if subsample is not None and len(subsample):
            sr = subsample.loc[
                (subsample["family"] == rd["family"]) & (subsample["window"] == rd["window"])
            ]
        row["size_matched_m"] = float(sr["m"].iloc[0]) if len(sr) else float("nan")
        for m in SIZE_MATCHED_METRICS:
            name = "n_nodes" if m == "n_institutions" else m
            x = sr.loc[sr["metric"].isin([m, RENAME.get(m, m)])] if len(sr) else sr
            if len(x) > 1:
                raise GuardError(f"Level {level}, window {rd['window']}: {m} summarized twice.")
            for col, s in (("mean", "mean"), ("p2_5", "p2_5"), ("p97_5", "p97_5")):
                row[f"sm_{name}_{s}"] = float(x.iloc[0][col]) if len(x) else float("nan")
        rows.append(row)
    return pd.DataFrame(rows)


def levels_table(
    parts: Mapping[str, pd.DataFrame],
    windows: Sequence[tuple[str, str]],
    levels: Sequence[str] = LEVELS,
) -> pd.DataFrame:
    """levels/levels_by_period.csv: every level's row for every window, in the order of levels
    (LEVELS, or LEVELS_WITH_CLOSE_MERGED for the close-merged sensitivity) within each window.
    parts: level -> level_part(...); windows: (family, window) in the order wanted. A level
    missing, a level outside levels, or a window a level lacks is refused."""
    levels = tuple(levels)
    if levels not in (LEVELS, LEVELS_WITH_CLOSE_MERGED):
        raise GuardError(f"Unknown level list {levels}.")
    if set(parts) != set(levels):
        raise GuardError(f"The level table needs exactly the levels {levels}; got {sorted(parts)}.")
    frames = []
    for level in levels:
        p = parts[level]
        if not (p["level"] == level).all():
            raise GuardError(f"The rows given for {level} hold another level.")
        have = set(zip(p["family"], p["window"], strict=True))
        lacking = [w for w in windows if w not in have]
        if lacking:
            raise GuardError(f"Level {level} lacks the windows {lacking}.")
        frames.append(p)
    t = pd.concat(frames, ignore_index=True)
    order = {w: i for i, w in enumerate(windows)}
    t = t.loc[[(f, w) in order for f, w in zip(t["family"], t["window"], strict=True)]]
    t = t.assign(
        _w=[order[(f, w)] for f, w in zip(t["family"], t["window"], strict=True)],
        _l=t["level"].map({lv: i for i, lv in enumerate(levels)}),
    )
    t = t.sort_values(["_w", "_l"]).drop(columns=["_w", "_l"]).reset_index(drop=True)
    t.insert(1, "level_order", t["level"].map({lv: i + 1 for i, lv in enumerate(levels)}))
    return t
