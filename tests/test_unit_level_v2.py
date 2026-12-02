"""The standardized-unit level (unit_level_v2) and the four-level table: synthetic tables with
hand-computed answers, and one fault test for each rule. Nothing here reads the label tables."""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ai_diabetology import network_v2_1 as nw
from ai_diabetology import unit_level_v2 as ul
from ai_diabetology.analysis_v2_1 import GuardError

ROOT = Path(__file__).resolve().parents[1]


def std_table(rows: list[tuple]) -> pd.DataFrame:
    """std_units-like rows: (unit_id, institution_id or None, code, std_unit_id or None,
    std_domain or None). is_node follows the frozen build: an institution, not V23."""
    out = []
    for uid, iid, code, su, dom in rows:
        node = iid is not None and code != "V23"
        out.append(
            {
                "unit_id": uid,
                "institution_id": iid,
                "id_kind": "none" if iid is None else "ror",
                "code": code,
                "is_node": node,
                "std_unit_id": su,
                "std_domain": dom,
            }
        )
    return pd.DataFrame(out)


def inst_table(t: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "unit_id": t["unit_id"],
            "institution_id": t["institution_id"],
            "id_kind": t["id_kind"],
        }
    )


# Paper 1: two spellings of one department (a1, a2 -> S1) and another department (b1 -> S2) at
# institution I1, a department at I2 (c1 -> S3), and I1 itself coded V23 (v, not a node).
# Paper 2: the two spellings only. Paper 3: a unit with no institution and c1.
ROWS = [
    ("a1", "I1", "V08", "S1", "V08"),
    ("a2", "I1", "V08", "S1", "V08"),
    ("b1", "I1", "V01", "S2", "V01"),
    ("c1", "I2", "V08", "S3", "V08"),
    ("v", "I1", "V23", None, None),
    ("x", None, "V04", None, None),
]
PAPERS = {1: ["a1", "a2", "b1", "c1", "v"], 2: ["a1", "a2"], 3: ["x", "c1"]}


def papers(spec=PAPERS, year=2016):
    occ = pd.DataFrame(
        [
            {"pmid": str(p), "string_id": f"s-{u}", "unit_id": u}
            for p, us in spec.items()
            for u in us
        ]
    )
    cohort = pd.DataFrame(
        {"pmid": list(spec), "year": year, "in_network_series": True, "is_meeting_abstract": False}
    )
    return occ, cohort


def window(node_map, spec=PAPERS):
    occ, cohort = papers(spec)
    pn, pp = nw.publication_nodes(occ, node_map, cohort)
    return nw.build_window(pn, pp, "period", "2016-2019", 2016, 2019), pp


# --------------------------------------------------------------------------------------
# Node maps: each rule from its fault
# --------------------------------------------------------------------------------------


def test_std_node_map_keeps_node_units_only():
    t = std_table(ROWS)
    m = ul.std_unit_node_map(t, inst_table(t)).set_index("unit_id")
    assert m.loc["a1", "node_id"] == "S1" and m.loc["a2", "node_id"] == "S1"
    assert pd.isna(m.loc["v", "node_id"]) and pd.isna(m.loc["x", "node_id"])
    assert m.loc["v", "id_kind"] == "none" and m.loc["b1", "id_kind"] == ul.NODE_KIND


def test_v23_unit_marked_as_node_is_refused():
    # fault: "Stanford University" (V23, it names no department) would become a unit-level node
    t = std_table(ROWS)
    t.loc[t["unit_id"] == "v", ["is_node", "std_unit_id"]] = [True, "S9"]
    with pytest.raises(GuardError, match="V23"):
        ul.std_unit_node_map(t)


def test_unit_without_institution_marked_as_node_is_refused():
    # fault: a unit with no institution cannot be told apart from another institution's unit
    t = std_table(ROWS)
    t.loc[t["unit_id"] == "x", ["is_node", "std_unit_id"]] = [True, "S9"]
    with pytest.raises(GuardError, match="without an institution"):
        ul.std_unit_node_map(t)


def test_node_without_standardized_unit_and_non_node_with_one_are_refused():
    t = std_table(ROWS)
    t.loc[t["unit_id"] == "b1", "std_unit_id"] = None
    with pytest.raises(GuardError, match="no standardized unit"):
        ul.std_unit_node_map(t)
    t = std_table(ROWS)
    t.loc[t["unit_id"] == "v", "std_unit_id"] = "S1"
    with pytest.raises(GuardError, match="not a node carries"):
        ul.std_unit_node_map(t)


def test_standardized_unit_at_two_institutions_is_refused():
    # fault: "Department of Medicine" of two universities merged across institutions
    t = std_table(ROWS)
    t.loc[t["unit_id"] == "c1", "std_unit_id"] = "S1"
    with pytest.raises(GuardError, match="two institutions"):
        ul.std_unit_node_map(t)


def test_table_built_from_another_institution_table_is_refused():
    t = std_table(ROWS)
    other = inst_table(t)
    other.loc[other["unit_id"] == "b1", "institution_id"] = "I7"
    with pytest.raises(GuardError, match="another institution"):
        ul.std_unit_node_map(t, other)
    with pytest.raises(GuardError, match="different units"):
        ul.std_unit_node_map(t, inst_table(t).iloc[:-1])


def test_unit_listed_twice_is_refused():
    t = std_table(ROWS)
    with pytest.raises(GuardError, match="more than once"):
        ul.std_unit_node_map(pd.concat([t, t.iloc[:1]]))


# --------------------------------------------------------------------------------------
# The node-set swap
# --------------------------------------------------------------------------------------


def test_node_set_swap_institutions_versus_standardized_units():
    t = std_table(ROWS)
    w_inst, pp_inst = window(nw.node_map(inst_table(t).assign(), "main"))
    w_std, pp_std = window(ul.std_unit_node_map(t))
    # institutions: paper 1 has I1 and I2 (k = 2), paper 2 has I1 (k = 1), paper 3 has I2
    assert pp_inst.set_index("pmid")["k"].to_dict() == {1: 2, 2: 1, 3: 1}
    e = nw.edge_table(w_inst)
    assert e[["node_a", "node_b", "weight"]].values.tolist() == [["I1", "I2", 1.0]]
    # standardized units: the two spellings are one node, V23 and the unit without an
    # institution drop out: paper 1 has S1, S2, S3 (k = 3), paper 2 S1 (k = 1), paper 3 S3
    assert pp_std.set_index("pmid")["k"].to_dict() == {1: 3, 2: 1, 3: 1}
    e = nw.edge_table(w_std)
    assert e[["node_a", "node_b"]].values.tolist() == [["S1", "S2"], ["S1", "S3"], ["S2", "S3"]]
    assert np.allclose(e["weight"], 0.5)  # 1/(k-1) with k = 3
    assert (e["node_a"] != e["node_b"]).all()  # no tie between two spellings of one unit
    v = nw.metrics(w_std.indptr, w_std.indices, w_std.n_cols)
    assert v["n_institutions"] == 3 and v["n_edges"] == 3 and v["lcc_share"] == 1.0
    assert v["transitivity"] == 1.0 and v["n_rows"] == 3
    row = nw.network_row(w_std)
    assert row["n_units_unidentified"] == 2  # v and x are not nodes, counted


def test_tie_kinds_within_and_between_institutions():
    t = std_table(ROWS)
    w, _ = window(ul.std_unit_node_map(t))
    r = ul.tie_kind_row(w, ul.std_unit_institutions(t))
    assert (r["n_ties"], r["n_ties_within"], r["n_ties_between"]) == (3, 1, 2)
    assert r["share_ties_within"] == pytest.approx(1 / 3)
    assert r["tie_weight"] == pytest.approx(1.5)
    assert r["share_tie_weight_within"] == pytest.approx(1 / 3)
    assert r["n_institutions_with_a_node"] == 2


def test_tie_with_a_unit_without_institution_is_refused():
    t = std_table(ROWS)
    w, _ = window(ul.std_unit_node_map(t))
    with pytest.raises(GuardError, match="no institution"):
        ul.tie_kind_row(w, ul.std_unit_institutions(t).drop("S3"))


def test_publication_pairs_count_distinct_standardized_units():
    # fault: two spellings of one department on a paper counted as a within-institution pair
    t = std_table(ROWS)
    occ, cohort = papers()
    o = occ.assign(pmid=occ["pmid"].astype(int)).merge(
        cohort[["pmid", "year", "in_network_series"]], on="pmid"
    )
    so = ul.std_occurrences(o, ul.std_unit_node_map(t))
    inst = ul.std_unit_institutions(t)
    upt = nw.unit_pair_table(so, ul.institution_nodes_of(inst), ul.std_unit_domains(t))
    upt = upt.set_index("pmid")
    assert list(upt.index) == [1]  # paper 2 has one standardized unit, paper 3 one
    r = upt.loc[1]
    assert (r["n_units"], r["n_pairs_within"], r["n_pairs_between"], r["n_pairs_unknown"]) == (
        3,
        1,
        2,
        0,
    )
    assert r["w_within"] == pytest.approx(0.5) and r["n_pairs_within_cross_domain"] == 1


def test_institution_domain_nests_standardized_units():
    rows = [*ROWS, ("d1", "I1", "V01", "S4", "V01")]  # a second V01 unit at I1
    t = std_table(rows)
    m = ul.institution_domain_map(t).set_index("unit_id")["node_id"]
    assert m["b1"] == m["d1"] == "I1|V01"  # two units of one field at one institution: one node
    assert m["a1"] == "I1|V08" and m["c1"] == "I2|V08"
    assert pd.isna(m["v"]) and pd.isna(m["x"])
    s = ul.std_unit_node_map(t).set_index("unit_id")["node_id"]
    both = pd.DataFrame({"su": s, "idom": m}).dropna()
    assert both.groupby("su")["idom"].nunique().max() == 1  # each unit in one field node


def test_rename_level_columns():
    df = pd.DataFrame({"n_institutions": [1], "metric": ["n_institutions"]})
    out = ul.rename_level_columns(df)
    assert list(out.columns) == ["n_nodes", "metric"] and out["metric"][0] == "n_nodes"


# --------------------------------------------------------------------------------------
# The level table
# --------------------------------------------------------------------------------------

WINDOWS = [("period", "2016-2019"), ("pooled", "2016-2025")]


def net_rows(lcc: float, nodes: int, col: str = "n_nodes") -> pd.DataFrame:
    base = {
        "n_rows": 10,
        col: nodes,
        "n_edges": 5,
        "isolate_share": 0.1,
        "mean_partners": 2.0,
        "n_components_multi": 2,
        "lcc_share": lcc,
        "transitivity": 0.5,
        "n_components": 3,
    }
    return pd.DataFrame(
        [
            {
                "family": "period",
                "window": "2016-2019",
                "start_year": 2016,
                "end_year": 2019,
                **base,
            },
            {
                "family": "pooled",
                "window": "2016-2025",
                "start_year": 2016,
                "end_year": 2025,
                **base,
            },
        ]
    )


def null_rows(lcc: float) -> pd.DataFrame:
    rows = []
    for null, lo in (("all", 0.8), ("k2plus", 0.0)):
        for m, obs in (("lcc_share", lcc), ("transitivity", 0.5), ("n_components", 3)):
            rows.append(
                {
                    "family": "period",
                    "window": "2016-2019",
                    "null_rows": null,
                    "metric": m,
                    "observed": obs,
                    "null_mean": 0.9,
                    "band_lo": lo,
                    "band_hi": 0.95,
                    "p_two_sided": 0.002,
                }
            )
    return pd.DataFrame(rows)


def parts(drop: str | None = None) -> dict[str, pd.DataFrame]:
    out = {
        "affiliation_text": ul.level_part(
            "affiliation_text", "inst run", net_rows(0.01, 90, "n_institutions")
        ),
        "standardized_units": ul.level_part(
            "standardized_units", "here", net_rows(0.3, 60), null_rows(0.3)
        ),
        "institution_domain": ul.level_part("institution_domain", "here", net_rows(0.6, 40)),
        "institutions": ul.level_part(
            "institutions", "inst run", net_rows(0.85, 20, "n_institutions")
        ),
    }
    if drop:
        out.pop(drop)
    return out


def test_level_table_orders_levels_within_each_window():
    t = ul.levels_table(parts(), WINDOWS)
    assert len(t) == 8
    assert t["level"].tolist()[:4] == list(ul.LEVELS)
    assert t["window"].tolist() == ["2016-2019"] * 4 + ["2016-2025"] * 4
    assert t["level_order"].tolist()[:4] == [1, 2, 3, 4]
    assert t["n_nodes"].tolist()[:4] == [90, 60, 40, 20]  # n_institutions read as n_nodes


def test_level_table_uses_the_main_null_and_band_position():
    t = ul.levels_table(parts(), WINDOWS).set_index(["level", "window"])
    r = t.loc[("standardized_units", "2016-2019")]
    # the k2plus rows (band_lo 0) are not used: 0.3 lies below the band 0.8-0.95 of the main null
    assert r["lcc_share_band_lo"] == 0.8 and r["lcc_share_position"] == "below"
    assert r["transitivity_position"] == "below" and r["null_computed"]
    assert t.loc[("standardized_units", "2016-2025"), "lcc_share_position"] == "not computed"
    assert t.loc[("institutions", "2016-2019"), "lcc_share_position"] == "not computed"


def test_level_table_refuses_a_missing_level_or_window():
    with pytest.raises(GuardError, match="exactly the levels"):
        ul.levels_table(parts(drop="institution_domain"), WINDOWS)
    with pytest.raises(GuardError, match="lacks the windows"):
        ul.levels_table(parts(), [*WINDOWS, ("s01", "2019")])


def test_level_part_refuses_a_window_twice_and_a_null_of_another_network():
    n = net_rows(0.3, 60)
    with pytest.raises(GuardError, match="twice"):
        ul.level_part("standardized_units", "here", pd.concat([n, n.iloc[:1]]))
    with pytest.raises(GuardError, match="observed"):
        ul.level_part("standardized_units", "here", net_rows(0.31, 60), null_rows(0.3))
    with pytest.raises(GuardError, match="Unknown level"):
        ul.level_part("departments", "here", n)


def test_band_position():
    assert ul.band_position(0.1, 0.2, 0.3) == "below"
    assert ul.band_position(0.25, 0.2, 0.3) == "inside"
    assert ul.band_position(0.4, 0.2, 0.3) == "above"
    assert ul.band_position(float("nan"), 0.2, 0.3) == "undefined"


# --------------------------------------------------------------------------------------
# The driver's checks
# --------------------------------------------------------------------------------------


def driver():
    path = ROOT / "scripts/revision/a_run_units_std_v2.py"
    spec = importlib.util.spec_from_file_location("a_run_units_std_v2", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_recomputed_institution_network_must_equal_the_institution_run():
    d = driver()
    t = std_table(ROWS)
    w, _ = window(nw.node_map(inst_table(t), "main"))
    mine = pd.DataFrame([{"level": d.INST, **nw.network_row(w)}])
    existing = pd.DataFrame([{**nw.network_row(w), "variant": "main"}])
    assert d.check_recomputed(mine, existing)["equal"].tolist() == [True]
    existing["lcc_share"] = 0.5
    with pytest.raises(GuardError, match="does not reproduce"):
        d.check_recomputed(mine, existing)


def test_m_is_taken_from_the_institution_run_per_family():
    d = driver()
    rows = [
        {"family": f, "window": w, "variant": v, "m": m, "stratum": s}
        for f, w, v, m, s in [
            ("period", "2016-2019", "main", 2000, None),
            ("year", "2016", "main", 370, None),
            ("rolling", "2016-2017", "main", 820, None),
            ("s01", "2019", "s01", 720, None),
            ("pooled", "2016-2025", "main", 1500, "US federal"),
            ("pooled", "2016-2025", "main", 1500, "no grant recorded in PubMed"),
        ]
    ]
    fam, strat = d.institution_m(pd.DataFrame(rows))
    assert fam == {"period": 2000, "year": 370, "rolling": 820, "s01": 720}
    assert strat == {("pooled", "2016-2025"): 1500}
    bad = pd.DataFrame(
        rows
        + [
            {
                "family": "period",
                "window": "2020-2021",
                "variant": "main",
                "m": 1900,
                "stratum": None,
            }
        ]
    )
    with pytest.raises(GuardError, match="no single m"):
        d.institution_m(bad)


# --------------------------------------------------------------------------------------
# Review of the unit-level run (30 Nov 2026)
# --------------------------------------------------------------------------------------


def script(name: str):
    path = ROOT / f"scripts/revision/{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_project_run_folder_is_made_read_only(tmp_path):
    """Fault: the first unit-level run's folder was left writable."""
    src = (ROOT / "scripts/revision/a_run_units_std_v2.py").read_text()
    assert 'if not scratch:\n        load_script("a_run_v2_1").make_read_only(target)' in src
    folder = tmp_path / "run"
    (folder / "a4_null").mkdir(parents=True)
    (folder / "a4_null" / "x.csv").write_text("a\n")
    script("a_run_v2_1").make_read_only(folder)
    assert not (folder / "a4_null" / "x.csv").stat().st_mode & 0o222
    assert not folder.stat().st_mode & 0o222
    for p in (folder / "a4_null", folder):
        p.chmod(0o755)


def test_the_draws_are_described_as_independent_across_levels():
    """Fault: one seed draws different publications at different levels (2,293, 2,345 and
    2,351 rows in 2016-2019), so the levels' samples are not matched draw by draw."""
    doc = script("a_run_units_std_v2").__doc__
    assert "the same seed streams" in doc and "independent across levels" in doc
    assert "not matched or paired samples" in doc


def test_the_2019_chain_check_names_the_metric_behind_the_largest_half_difference():
    """Fault: the 2019 chain's largest half difference (0.255) was read as poor mixing of the
    whole chain; it comes from one metric, which the check now names."""
    chk = script("a_null_check_units_std_v2")
    x = np.column_stack([np.r_[np.full(50, 0.20), np.full(50, 0.24)], np.full(100, 5.0)])
    half, which = chk.largest_half(x, ["lcc_share", "mean_partners"])
    assert which == "lcc_share" and half == pytest.approx(0.04 / 0.22)
    assert [c[0] for c in chk.chains(20261302)] == ["run", "long", "long_seed2"]
    assert chk.chains(20261302)[1][1:3] == (100, 25)
    run_rows = pd.DataFrame(
        {
            "metric": ["lcc_share"],
            "observed": [0.06],
            "null_mean": [0.22],
            "null_sd": [0.06],
            "band_lo": [0.09],
            "band_hi": [0.32],
            "p_two_sided": [0.01],
        }
    )
    chk.compare_with_run(run_rows.copy(), run_rows)
    other = run_rows.assign(null_mean=0.21)
    with pytest.raises(GuardError, match="null_mean"):
        chk.compare_with_run(other, run_rows)


def test_the_table_note_gives_each_levels_rows():
    """Fault: the levels cover slightly different publications (the standardized-unit level
    leaves out publications whose only units are V23 or have no institution)."""
    cp = script("a_levels_common_publications_units_std_v2")
    net = pd.DataFrame(
        [
            {"level": lv, "family": "period", "window": "2024-2024", "basis": "all rows",
             "n_rows": n}
            for lv, n in [("affiliation_text", 2266), ("standardized_units", 2234),
                          ("institution_domain", 2234), ("institutions", 2266)]
        ]
    )  # fmt: skip
    order = ["affiliation_text", "standardized_units", "institution_domain", "institutions"]
    rows = cp.rows_table(net, order)
    assert int(rows["standardized_units_minus_institutions"].iloc[0]) == -32
    text = cp.note(rows)
    assert "2024: 2,266 affiliation text, 2,266 institutions" in text
    assert "2,234 standardized units" in text and "V23" in text


# --------------------------------------------------------------------------------------
# The "close pairs merged" sensitivity (hand check of rules v2, 30 Nov 2026)
# --------------------------------------------------------------------------------------

# Institution I1, domain V08: S1, S4, S5 named; S1-S4 and S4-S5 are close pairs (S1-S5 is not).
# S6 at I1 is the institution itself; S7 at I1 has domain V01; S3 at I2 (V08).
CLOSE_ROWS = [
    ("a1", "I1", "V08", "S1", "V08"),
    ("d1", "I1", "V08", "S4", "V08"),
    ("e1", "I1", "V08", "S5", "V08"),
    ("f1", "I1", "V08", "S6", "V08"),
    ("g1", "I1", "V01", "S7", "V01"),
    ("c1", "I2", "V08", "S3", "V08"),
    ("v", "I1", "V23", None, None),
    ("x", None, "V04", None, None),
]


def unit_table(t: pd.DataFrame, itself=("S6",)) -> pd.DataFrame:
    """std_unit_table-like rows of the node standardized units of std_table rows."""
    n = t.loc[t["is_node"]].drop_duplicates("std_unit_id")
    return pd.DataFrame(
        {
            "std_unit_id": n["std_unit_id"],
            "institution_id": n["institution_id"],
            "std_domain": n["std_domain"],
            "institution_itself": n["std_unit_id"].isin(itself),
            "n_publications": 1,
        }
    ).reset_index(drop=True)


def pair_rows(pairs: list[tuple[str, str]], table: pd.DataFrame) -> pd.DataFrame:
    info = table.set_index("std_unit_id")
    return pd.DataFrame(
        [
            {
                "institution_id": info.loc[a, "institution_id"],
                "std_domain": info.loc[a, "std_domain"],
                "std_unit_a": a,
                "std_unit_b": b,
                "jaccard": 0.5,
                "weight": 2,
            }
            for a, b in pairs
        ]
    )


def test_close_merges_are_transitive():
    """Fault: merging pair by pair would leave S1 and S5 as two nodes although S1-S4 and S4-S5
    are both close pairs (a chain is one group)."""
    t = std_table(CLOSE_ROWS)
    tab = unit_table(t)
    m, g = ul.close_merged_node_map(t, tab, pair_rows([("S4", "S5"), ("S1", "S4")], tab))
    m = m.set_index("unit_id")
    assert m.loc["a1", "node_id"] == m.loc["d1", "node_id"] == m.loc["e1", "node_id"] == "S1"
    assert g["group_size"].tolist() == [3, 3, 3] and set(g["group_id"]) == {"S1"}
    assert m.loc["c1", "node_id"] == "S3" and m.loc["g1", "node_id"] == "S7"
    # one paper with S1, S4 and S5 now has one node, so no tie among them
    w, pp = window(m.reset_index(), {1: ["a1", "d1", "e1"], 2: ["a1", "c1"]})
    assert pp["k"].tolist() == [1, 2] and len(nw.edge_table(w)) == 1


def test_close_merges_never_cross_institutions_or_domains():
    """Fault: a pair across two institutions (S1 at I1, S3 at I2) or two domains (S1 V08, S7
    V01) would join units the hand check's definition keeps apart."""
    t = std_table(CLOSE_ROWS)
    tab = unit_table(t)
    with pytest.raises(GuardError, match="two institutions"):
        ul.close_merge_groups(pair_rows([("S1", "S3")], tab), tab)
    with pytest.raises(GuardError, match="two standardized domains"):
        ul.close_merge_groups(pair_rows([("S1", "S7")], tab), tab)
    bad = pair_rows([("S1", "S4")], tab).assign(institution_id="I2")
    with pytest.raises(GuardError, match="states another institution"):
        ul.close_merge_groups(bad, tab)
    # the table and std_units disagree on a unit's institution: refused
    tab2 = tab.copy()
    tab2.loc[tab2["std_unit_id"].isin(["S1", "S4"]), "institution_id"] = "I9"
    with pytest.raises(GuardError, match="another institution in std_units"):
        ul.close_merged_node_map(t, tab2, pair_rows([("S1", "S4")], tab2))


def test_institution_itself_units_are_never_merged_by_the_close_rule():
    """Fault: "Mayo Clinic" (the institution itself) close to a named unit would absorb it."""
    t = std_table(CLOSE_ROWS)
    tab = unit_table(t)
    with pytest.raises(GuardError, match="institution itself"):
        ul.close_merged_node_map(t, tab, pair_rows([("S1", "S6")], tab))
    # the hand check's candidate function leaves it out in the first place
    chk = script("unit_std_check")
    cand = tab.assign(unit_key=["department medicine"] * 4 + ["x", "department medicine"])
    cand.loc[cand["std_unit_id"] == "S6", "unit_key"] = "department medicine"
    got = chk.close_candidates(cand, 0.5)
    assert "S6" not in set(got["std_unit_a"]) | set(got["std_unit_b"])
    assert {("S1", "S4"), ("S1", "S5"), ("S4", "S5")} == set(
        zip(got["std_unit_a"], got["std_unit_b"], strict=True)
    )


def test_v23_and_no_institution_units_are_never_close_merged_nodes():
    """Fault: a merged map built apart from std_unit_node_map could give V23 units or units
    without an institution a node; a pair naming a non-node unit is refused."""
    t = std_table(CLOSE_ROWS)
    tab = unit_table(t)
    m, _ = ul.close_merged_node_map(t, tab, pair_rows([("S1", "S4")], tab))
    m = m.set_index("unit_id")
    assert pd.isna(m.loc["v", "node_id"]) and pd.isna(m.loc["x", "node_id"])
    assert m.loc["v", "id_kind"] == "none" and m.loc["x", "id_kind"] == "none"
    t2 = t.copy()
    t2.loc[t2["unit_id"] == "v", ["is_node", "std_unit_id"]] = [True, "S9"]
    with pytest.raises(GuardError, match="V23"):
        ul.close_merged_node_map(t2, tab, pair_rows([("S1", "S4")], tab))
    tab3 = pd.concat(
        [tab, pd.DataFrame([{"std_unit_id": "S8", "institution_id": "I1", "std_domain": "V08",
                             "institution_itself": False, "n_publications": 1}])],
        ignore_index=True,
    )  # fmt: skip
    with pytest.raises(GuardError, match="not node standardized units"):
        ul.close_merged_node_map(t, tab3, pair_rows([("S1", "S8")], tab3))


def test_with_no_close_pairs_the_node_map_and_levels_are_the_main_runs():
    """Fault: the option, when off (or with nothing to merge), must not change the main run:
    the node map, the networks and the four-level table stay byte-identical."""
    t = std_table(CLOSE_ROWS)
    tab = unit_table(t)
    base = ul.std_unit_node_map(t, inst_table(t))
    m, g = ul.close_merged_node_map(t, tab, pd.DataFrame(), inst_table(t))
    assert len(g) == 0
    pd.testing.assert_frame_equal(m, base)
    assert m.to_csv(index=False) == base.to_csv(index=False)
    d = driver()
    occ, cohort = papers({1: ["a1", "d1", "c1"], 2: ["e1", "g1", "v"], 3: ["x", "c1"]})
    lv_a = d.build_levels(occ, cohort, t, inst_table(t))
    lv_b = d.build_levels(occ, cohort, t, inst_table(t), m)
    for level in lv_a:
        for x, y in zip(lv_a[level], lv_b[level], strict=True):
            assert x.to_csv(index=False) == y.to_csv(index=False)
    assert d.relabel_level(pd.DataFrame({"x": [1]})).equals(pd.DataFrame({"x": [1]}))
    four = ul.levels_table(parts(), WINDOWS)
    assert four.to_csv(index=False) == ul.levels_table(parts(), WINDOWS, ul.LEVELS).to_csv(
        index=False
    )
    src = (ROOT / "scripts/revision/a_run_units_std_v2.py").read_text()
    assert "root / (CLOSE_TARGET if close_merged else TARGET)" in src


def test_level_table_with_the_close_merged_level():
    """Fault: the variant must sit beside the main run's standardized units as its own level,
    never in place of them."""
    p = parts()
    p[ul.CLOSE_MERGED] = ul.level_part(ul.CLOSE_MERGED, "here", net_rows(0.5, 50))
    t = ul.levels_table(p, WINDOWS, ul.LEVELS_WITH_CLOSE_MERGED)
    assert t["level"].tolist()[:5] == list(ul.LEVELS_WITH_CLOSE_MERGED)
    assert t["level_order"].tolist()[:5] == [1, 2, 3, 4, 5]
    assert t["level_label"].tolist()[2] == "Standardized units, close pairs merged"
    with pytest.raises(GuardError, match="exactly the levels"):
        ul.levels_table(p, WINDOWS)
    with pytest.raises(GuardError, match="Unknown level list"):
        ul.levels_table(p, WINDOWS, ("standardized_units",))


def test_variant_rows_are_relabeled_and_main_rows_kept():
    """Fault: the variant's outputs labeled standardized_units would read as the main run's."""
    d = driver()
    df = pd.DataFrame({"level": ["standardized_units", "institution_domain"]})
    assert d.relabel_level(df)["level"].tolist() == [ul.CLOSE_MERGED, "institution_domain"]
    assert d.CLOSE_TARGET != d.TARGET and d.CLOSE_TARGET.startswith(d.TARGET + "_")


def test_chaining_counts_member_pairs_joined_only_through_others():
    """Fault: transitive merging can join units that are not a close pair themselves ("Department
    of Medicine" - "Department of Internal Medicine" - "Division of Internal Medicine");
    the report counts such member pairs instead of hiding them."""
    d = driver()
    rows = pd.DataFrame(
        {
            "std_unit_id": ["S1", "S4", "S5", "S3", "S9"],
            "group_id": ["S1", "S1", "S1", "S3", "S3"],
            "unit_key": ["department medicine", "department internal medicine",
                         "division internal medicine", "ophthalmology", "ophthalmology"],
            "site_key": ["", "", "", "hospital a", "hospital b"],
            "display_name": ["a", "b", "c", "d", "e"],
            "institution_name": ["I1", "I1", "I1", "I2", "I2"],
            "country_code": "US",
            "std_domain": "V08",
            "n_publications": 1,
        }
    )  # fmt: skip
    pairs = pd.DataFrame(
        {
            "std_unit_a": ["S1", "S4", "S3"],
            "std_unit_b": ["S4", "S5", "S9"],
            "jaccard": [2 / 3, 0.5, 1.0],
        }
    )
    per, summ = d.chaining(rows, pairs, 0.5)
    g1 = per.set_index("group_id").loc["S1"]
    # S1-S5: {department, medicine} vs {division, internal, medicine} = 1/4 < 0.5
    assert g1["n_member_pairs"] == 3 and g1["n_member_pairs_below_jmin"] == 1
    assert summ["groups_with_a_member_pair_below_jmin"] == 1
    assert summ["close_pairs_jaccard_1_at_two_site_keys"] == 1
    assert summ["close_pairs_one_key_a_strict_token_subset"] == 1  # medicine in internal medicine
