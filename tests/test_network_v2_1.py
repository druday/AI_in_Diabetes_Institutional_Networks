"""Institution-level network steps (plan A2 structural checks, A3, A4, A7, A13): synthetic tables
with hand-computed answers (build spec section 5.3), and fault tests from the real cases the spec
and the protocol name. Nothing here reads the label tables.

Requests to the integrator (spec section 3: a builder never edits an existing module):

- None of analysis_v2_1 or mixing_v2_1 needs to change. network_v2_1 imports GuardError, DOMAINS,
  wilson_clipped and bootstrap_proportion from analysis_v2_1, and rng_key and two_sided_p from
  mixing_v2_1, as spec section 3 says.
- run_network reads four attributes of the analysis settings: primary, check,
  meeting_abstract_pmids and large_record_pmids (analysis_v2_1.Settings carries them all).
- run_network takes one argument beyond the spec, submitted: {publications, graphs, string_units},
  the frozen record the driver reads for the A13 submitted ties and the rebuild check.
- For A10 (the driver's network_by_stratum.csv): build each stratum's window with
  build_window(..., pmids=stratum PMIDs) and draw it with subsample_draws(w, m, n, 20261301,
  extra=(stratum index,)), the index 0, 1, 2 of FUNDING_STRATA. numpy pads a key to four words
  with zeros, so stratum 0 draws the window's own stream; the pooled window has no subsample of
  its own, so nothing else draws it.
- Builder G's A10 bootstraps share the seed 20261303 with the A13 weight shares; this module's
  table index is 130 (step 13, table 0), so a geofund table index below 100 cannot collide.
"""

import copy
import itertools
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import networkx as nx
import numpy as np
import pandas as pd
import pytest
import yaml
from scipy import stats

from ai_diabetology import network_v2_1 as nw
from ai_diabetology.analysis_v2_1 import GuardError
from ai_diabetology.network_metrics import build_collaboration_graph, global_metrics

ROOT = Path(__file__).resolve().parents[1]
CFG = yaml.safe_load((ROOT / "config/analysis_v2_1.yaml").read_text())
NS = nw.network_settings(CFG)


def inst_table(rows: list[tuple]) -> pd.DataFrame:
    """unit_institution_all-like rows: (unit_id, institution_id or None, id_kind[, top_parent])."""
    out = []
    for r in rows:
        uid, iid, kind = r[:3]
        parent = r[3] if len(r) > 3 else iid
        out.append(
            {
                "unit_id": uid,
                "institution_id": iid,
                "id_kind": kind,
                "institution_name": None if iid is None else f"Name {iid}",
                "country_code": None if iid is None else "US",
                "top_parent_id": parent,
                "flags": "",
            }
        )
    return pd.DataFrame(out)


def papers(spec: dict[int, list[str]], year: int = 2016) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Occurrences (pmid as text, as unit_occurrences stores it) and a cohort from
    {pmid: [unit ids]}."""
    occ = [
        {"pmid": str(p), "string_id": f"s-{u}", "unit_id": u} for p, us in spec.items() for u in us
    ]
    cohort = pd.DataFrame(
        {"pmid": list(spec), "year": year, "in_network_series": True, "is_meeting_abstract": False}
    )
    return pd.DataFrame(occ), cohort


def window_of(spec, inst_rows, year=2016, variant="main"):
    occ, cohort = papers(spec, year)
    nodes = nw.node_map(inst_table(inst_rows), variant)
    pn, pp = nw.publication_nodes(occ, nodes, cohort)
    return nw.build_window(pn, pp, "period", f"{year}", year, year, variant=variant), pp


def csr_window(
    rows: list[list[int]], n_cols: int | None = None, label: str = "w", years=(2016, 2016)
):
    rows = [sorted(set(r)) for r in rows]
    n_cols = n_cols if n_cols is not None else (max(max(r) for r in rows) + 1)
    indptr = np.zeros(len(rows) + 1, dtype=np.int64)
    np.cumsum([len(r) for r in rows], out=indptr[1:])
    return nw.Window(
        family="period",
        label=label,
        start_year=years[0],
        end_year=years[1],
        pmids=np.arange(len(rows), dtype=np.int64),
        node_ids=np.array([f"N{i:03d}" for i in range(n_cols)], dtype=object),
        indptr=indptr,
        indices=np.array(list(itertools.chain.from_iterable(rows)), dtype=np.int64),
        n_publications_network_series=len(rows),
        n_publications_no_institution=0,
    )


# --------------------------------------------------------------------------------------
# 5.3 test 1: each institution gets incident weight 1
# --------------------------------------------------------------------------------------

FIX1 = {1: ["a1", "b1", "c1"], 2: ["a1", "b1"], 3: ["d1"], 4: ["a2", "a3"]}
INST1 = [("a1", "A", "ror"), ("b1", "B", "ror"), ("c1", "C", "ror"), ("d1", "D", "ror"),
         ("a2", "A", "ror"), ("a3", "A", "ror")]  # fmt: skip


def test_incident_weight_one():
    w, pp = window_of(FIX1, INST1)
    assert dict(zip(pp["pmid"], pp["k"], strict=True)) == {1: 3, 2: 2, 3: 1, 4: 1}
    e = nw.edge_table(w)
    got = {(r.node_a, r.node_b): (r.weight, r.n_publications) for r in e.itertuples()}
    assert got == {("A", "B"): (1.5, 2), ("A", "C"): (0.5, 1), ("B", "C"): (0.5, 1)}
    t = nw.institution_table(w).set_index("node_id")
    assert t["strength"].to_dict() == {"A": 2.0, "B": 2.0, "C": 1.0, "D": 0.0}
    assert t["partners"].to_dict() == {"A": 2, "B": 2, "C": 2, "D": 0}
    assert (t["strength"] == t["n_publications_multi"]).all()
    assert t.loc["A", "n_publications"] == 3  # P4 is a node observation with no edge
    r = nw.network_row(w)
    assert r["n_rows"] == 4 and r["n_rows_k1"] == 2 and r["n_rows_k2plus"] == 2
    assert r["n_components"] == 2 and r["n_components_multi"] == 1
    assert r["lcc_size"] == 3 and r["lcc_share"] == 0.75 and r["lcc_share_connected"] == 1.0
    assert r["transitivity"] == 1.0 and r["mean_local_clustering"] == 1.0
    assert r["isolate_share"] == 0.25
    assert r["repeat_edge_share"] == pytest.approx(1 / 3)
    assert r["total_weight"] == 2.5 and r["n_edges"] == 3
    assert r["n_single_publication_components"] == 0  # P1 and P2 both feed ABC
    assert r["single_publication_component_share"] == 0.0
    assert r["n_incidences"] == 7 and r["n_unit_occurrences"] == 8
    assert list(r)[5 : 5 + len(nw.METRIC_LIST)] == list(nw.METRIC_LIST)


def test_single_publication_component_counted_over_multi_components():
    # {X, Y} fed by one paper only; {A, B} by two; Z an isolate (never a single-paper component).
    w = csr_window([[0, 1], [2, 3], [2, 3], [4]])
    v = nw.metrics(w.indptr, w.indices, w.n_cols)
    assert v["n_components"] == 3 and v["n_components_multi"] == 2
    assert v["n_single_publication_components"] == 1
    assert v["single_publication_component_share"] == 0.5
    assert v["second_component_size"] == 2


# --------------------------------------------------------------------------------------
# 5.3 test 2: the scipy pass equals networkx
# --------------------------------------------------------------------------------------


def test_scipy_pass_equals_networkx():
    rng = np.random.default_rng(5)
    for _ in range(50):
        n_rows, n_cols = int(rng.integers(3, 16)), int(rng.integers(4, 13))
        rows = [
            sorted(rng.choice(n_cols, size=int(rng.integers(1, 5)), replace=False).tolist())
            for _ in range(n_rows)
        ]
        w = csr_window(rows, n_cols)
        v = nw.metrics(w.indptr, w.indices, w.n_cols)
        g = nx.Graph()
        g.add_nodes_from({c for r in rows for c in r})
        for r in rows:
            g.add_edges_from(itertools.combinations(r, 2))
        assert v["n_institutions"] == g.number_of_nodes()
        assert v["n_edges"] == g.number_of_edges()
        assert v["n_components"] == nx.number_connected_components(g)
        assert v["lcc_size"] == max(len(c) for c in nx.connected_components(g))
        two = [n for n, d in g.degree() if d >= 2]
        if two:
            assert v["transitivity"] == pytest.approx(nx.transitivity(g), abs=1e-12)
            assert v["mean_local_clustering"] == pytest.approx(
                nx.average_clustering(g, nodes=two), abs=1e-12
            )
        else:  # undefined here, where networkx returns 0
            assert np.isnan(v["transitivity"]) and np.isnan(v["mean_local_clustering"])
        assert v["density"] == pytest.approx(nx.density(g), abs=1e-12)
        assert v["mean_partners"] == pytest.approx(2 * g.number_of_edges() / g.number_of_nodes())


def test_metrics_ignore_institutions_absent_from_a_subsample():
    w = csr_window([[0, 1], [1, 2]], n_cols=6)  # columns 3-5 absent
    v = nw.metrics(w.indptr, w.indices, w.n_cols)
    assert v["n_institutions"] == 3 and v["n_components"] == 1 and v["lcc_share"] == 1.0


def test_metric_pass_refuses_an_institution_twice_on_a_row():
    with pytest.raises(GuardError, match="twice"):
        nw.metrics(np.array([0, 2]), np.array([1, 1]), 3)


# --------------------------------------------------------------------------------------
# 5.3 tests 3-5: the curveball
# --------------------------------------------------------------------------------------


def test_curveball_keeps_both_margins():
    rng = np.random.default_rng(3)
    rows = [rng.choice(40, size=int(rng.integers(1, 9)), replace=False).tolist() for _ in range(30)]
    cb = nw.SetCurveball(rows, np.random.default_rng(11))
    cb.run(10_000)
    ip, ix = cb.csr()
    assert cb.trades == 10_000 and 0 < cb.swaps <= 10_000
    assert np.diff(ip).tolist() == [len(r) for r in rows]
    assert (np.bincount(ix, minlength=40) == np.bincount(np.concatenate(rows), minlength=40)).all()
    for i in range(30):
        row = ix[ip[i] : ip[i + 1]]
        assert len(set(row.tolist())) == len(row) and (np.diff(row) > 0).all()


def test_curveball_refuses_a_duplicated_institution():
    with pytest.raises(GuardError, match="twice"):
        nw.SetCurveball([[1, 1, 2]], np.random.default_rng(0))


def test_curveball_samples_uniformly():
    rows = [[0, 1], [2], [0, 2]]  # A B / C / A C: rows 2, 1, 2; columns A 2, B 1, C 2
    target_rows, target_cols = (2, 1, 2), (2, 1, 2)
    space = []
    for cells in itertools.product([0, 1], repeat=9):
        m = np.array(cells).reshape(3, 3)
        if tuple(m.sum(axis=1)) == target_rows and tuple(m.sum(axis=0)) == target_cols:
            space.append(tuple(tuple(np.flatnonzero(r).tolist()) for r in m))
    assert len(space) >= 3
    cb = nw.SetCurveball(rows, np.random.default_rng(20261302))
    cb.run(20 * 3)
    counts = dict.fromkeys(space, 0)
    for s in range(20_000):
        if s:
            cb.run(5 * 3)
        counts[tuple(tuple(sorted(r)) for r in cb.rows)] += 1
    observed = np.array(list(counts.values()))
    assert observed.sum() == 20_000
    assert stats.chisquare(observed).pvalue > 0.001


def test_null_samples_are_deterministic_and_window_independent():
    w1 = csr_window([[0, 1], [1, 2], [3], [0, 3, 4], [2, 5]], label="w1", years=(2016, 2019))
    w2 = csr_window([[0, 1, 2], [3, 4], [4], [5, 0]], label="w2", years=(2020, 2021))
    a, ra = nw.null_samples(w1, 40, 20, 5, 20261302)
    b, rb = nw.null_samples(w1, 40, 20, 5, 20261302)
    assert np.array_equal(a, b, equal_nan=True)
    assert ra["seed_key"] == json.dumps([20261302, 2016, 2019])
    task = ("null", w1, 40, 20, 5, 20261302, nw.NULL_METRICS, False)
    other = ("null", w2, 40, 20, 5, 20261302, nw.NULL_METRICS, False)
    alone = nw.run_tasks([task])[0][0]
    after = nw.run_tasks([other, task])[1][0]
    assert np.array_equal(alone, a, equal_nan=True) and np.array_equal(after, a, equal_nan=True)


def test_tasks_give_the_same_results_with_one_and_three_workers():
    w1 = csr_window([[0, 1], [1, 2], [3], [0, 3, 4], [2, 5]], label="w1", years=(2016, 2019))
    w2 = csr_window([[0, 1, 2], [3, 4], [4], [5, 0]], label="w2", years=(2020, 2021))
    tasks = [
        ("null", w1, 15, 20, 5, 20261302, nw.NULL_METRICS, False),
        ("null", w2, 15, 20, 5, 20261302, nw.NULL_METRICS, True),
        ("sub", w1, 3, 10, 20261301),
        ("sub", w2, 3, 10, 20261301),
    ]
    one = nw.run_tasks(tasks, workers=1)
    three = nw.run_tasks(tasks, workers=3)
    for x, y in zip(one[:2], three[:2], strict=True):
        assert np.array_equal(x[0], y[0], equal_nan=True)
        assert {k: v for k, v in x[1].items() if k != "seconds"} == {
            k: v for k, v in y[1].items() if k != "seconds"
        }
    for x, y in zip(one[2:], three[2:], strict=True):
        pd.testing.assert_frame_equal(x, y)


def test_k2_rows_check_keeps_single_institution_institutions_isolated():
    # institutions 4 and 5 appear only on k = 1 rows; in the k >= 2 null they stay isolates.
    w = csr_window([[0, 1], [1, 2], [2, 3], [0, 3], [4], [5], [0], [1, 2, 3]])
    names = ("isolate_share", "lcc_share")
    s_k2, rec = nw.null_samples(w, 60, 20, 5, 20261306, names, k2_only=True)
    s_all, _ = nw.null_samples(w, 60, 20, 5, 20261302, names)
    observed = nw.metrics(w.indptr, w.indices, w.n_cols)["isolate_share"]
    assert (s_k2[:, 0] == observed).all()
    assert len(set(s_all[:, 0])) > 1
    assert rec["n_chain_rows"] == 5 and rec["null_rows"] == "k2plus"
    assert rec["burn_in_trades"] == 20 * 5 and rec["thin_trades"] == 5 * 5


def test_chain_with_one_row_makes_no_trade():
    w = csr_window([[0, 1, 2]])
    s, rec = nw.null_samples(w, 3, 20, 5, 1, ("lcc_share",))
    assert rec["n_trades"] == 0 and (s[:, 0] == 1.0).all()


# --------------------------------------------------------------------------------------
# 5.3 tests 6-8: ties of a three-institution paper, a two-department paper, split strings
# --------------------------------------------------------------------------------------

UNITS6 = {"u1": "V05", "u2": "V08", "u3": "V01", "u4": "V23"}


def occ_a13(spec: dict[int, list[str]], year: int = 2016) -> pd.DataFrame:
    occ, _ = papers(spec, year)
    return occ.assign(year=year, in_network_series=True)


def test_three_institution_paper():
    inst = [("u1", "A", "ror"), ("u2", "A", "ror"), ("u3", "B", "ror"), ("u4", "C", "ror")]
    w, pp = window_of({1: list(UNITS6)}, inst)
    assert pp["k"].tolist() == [3]
    e = nw.edge_table(w)
    assert e["weight"].tolist() == [0.5, 0.5, 0.5] and len(e) == 3
    codes = pd.Series(UNITS6)
    upt = nw.unit_pair_table(occ_a13({1: list(UNITS6)}), nw.node_map(inst_table(inst)), codes)
    r = upt.iloc[0]
    assert r["n_units"] == 4 and r["n_pairs"] == 6
    assert r["n_pairs_within"] == 1 and r["n_pairs_between"] == 5 and r["n_pairs_unknown"] == 0
    assert r["w_within"] == pytest.approx(1 / 3) and r["w_between"] == pytest.approx(5 / 3)
    # within: u1-u2 (V05, V08) is labeled and of two codes; between labeled: u1-u3 and u2-u3
    assert r["n_labeled_within"] == 1 and r["n_same_within"] == 0
    assert r["n_pairs_within_cross_domain"] == 1 and r["has_within_cross_domain"]
    assert r["n_labeled_between"] == 2 and r["n_same_between"] == 0

    inst_u = [("u1", "A", "ror"), ("u2", "A", "ror"), ("u3", "B", "ror"), ("u4", None, "none")]
    upt = nw.unit_pair_table(occ_a13({1: list(UNITS6)}), nw.node_map(inst_table(inst_u)), codes)
    r = upt.iloc[0]
    assert r["w_within"] == pytest.approx(1 / 3)
    assert r["w_between"] == pytest.approx(2 / 3)
    assert r["w_unknown"] == pytest.approx(1.0)
    w, pp = window_of({1: list(UNITS6)}, inst_u)
    assert pp["k"].tolist() == [2]
    e = nw.edge_table(w)
    assert e[["node_a", "node_b", "weight"]].values.tolist() == [["A", "B", 1.0]]


def test_two_department_paper():
    inst = [("oph", "05stanford", "ror"), ("med", "05stanford", "ror")]
    w, pp = window_of({1: ["oph", "med"]}, inst)
    assert pp["k"].tolist() == [1] and w.n_cols == 1 and len(nw.edge_table(w)) == 0
    nodes = nw.node_map(inst_table(inst))
    upt = nw.unit_pair_table(
        occ_a13({1: ["oph", "med"]}), nodes, pd.Series({"oph": "V05", "med": "V08"})
    )
    r = upt.iloc[0]
    assert r["n_pairs_within"] == 1 and r["w_within"] == 1.0 and r["n_pairs_between"] == 0
    su = pd.DataFrame(
        {
            "raw_string": [
                "Department of Ophthalmology, Stanford",
                "Department of Medicine, Stanford",
            ],
            "unit_id": ["oph", "med"],
        }
    )
    si = nw.string_institutions(su, nodes)
    assert nw.tie_class(si.iloc[0], si.iloc[1]) == "within"


def test_split_strings_in_the_submitted_ties():
    inst = [("ua", "A", "ror"), ("ub", "B", "ror"), ("ua2", "A", "ror"), ("uc", "C", "ror"),
            ("un", None, "none")]  # fmt: skip
    su = pd.DataFrame(
        {
            "raw_string": ["s1", "s1", "s2", "s3", "s4", "s5", "s6"],
            "unit_id": ["ua", "ub", "ua", "uc", "un", "ua2", None],
        }
    )
    si = nw.string_institutions(su, nw.node_map(inst_table(inst)))
    assert si["s1"] == frozenset({"A", "B"}) and si["s4"] == frozenset() and si["s6"] == frozenset()
    assert nw.tie_class(si["s1"], si["s2"]) == "partial"
    assert nw.tie_class(si["s1"], si["s3"]) == "between"
    assert nw.tie_class(si["s2"], si["s3"]) == "between"
    assert nw.tie_class(si["s2"], si["s5"]) == "within"  # two different strings, both only at A
    for s in ("s1", "s2", "s3", "s5"):
        assert nw.tie_class(si[s], si["s4"]) == "unknown"


# --------------------------------------------------------------------------------------
# 5.3 test 9: the rebuild check stops on a mismatch; the submitted ties
# --------------------------------------------------------------------------------------


def submitted_fixture():
    pubs = pd.DataFrame(
        {
            "pmid": ["11", "12", "13", "14"],
            "institutions": [
                json.dumps(["s1", "s2", "s3"]),
                json.dumps(["s2", "s3", "s2"]),
                json.dumps(["s1", "s4"]),
                json.dumps(["s5", "s6"]),
            ],
            "period": ["2016-2019", "2016-2019", "2016-2019", "2020-2021"],
        }
    )
    su = pd.DataFrame(
        {
            "raw_string": ["s1", "s1", "s2", "s3", "s4", "s5", "s6"],
            "unit_id": ["ua", "ub", "ua2", "uc", "un", "ua", "ua2"],
        }
    )
    inst = [("ua", "A", "ror"), ("ub", "B", "ror"), ("ua2", "A", "ror"), ("uc", "C", "ror"),
            ("un", None, "none")]  # fmt: skip
    return pubs, su, nw.node_map(inst_table(inst))


def test_rebuild_check_reads_graphml_and_stops_on_a_mismatch(tmp_path):
    pubs, su, nodes = submitted_fixture()
    rebuilt = nw.rebuild_submitted(pubs, ["2016-2019", "2020-2021"])
    graphs = {}
    for label, r in rebuilt.items():
        path = tmp_path / f"institutions_{label.replace('-', '_')}.graphml"
        nx.write_graphml(build_collaboration_graph(
            [json.loads(x) for x in pubs.loc[pubs["period"] == label, "institutions"]]
        ), path)  # fmt: skip
        graphs[label] = nx.read_graphml(path)
        chk = nw.check_rebuild(graphs[label], r["graph"])
        assert chk["nodes_equal"] and chk["edges_equal"] and chk["weights_equal"]
    assert rebuilt["2016-2019"]["tie_pmids"][("s2", "s3")] == [11, 12]
    bad = copy.deepcopy(graphs)
    bad["2016-2019"]["s2"]["s3"]["weight"] = 3
    chk = nw.check_rebuild(bad["2016-2019"], rebuilt["2016-2019"]["graph"])
    assert chk["edges_equal"] and not chk["weights_equal"]
    with pytest.raises(GuardError, match="does not equal its rebuild"):
        nw.submitted_tie_rows(bad, rebuilt, nw.string_institutions(su, nodes), [])
    extra = copy.deepcopy(graphs)
    extra["2020-2021"].add_node("s9")
    assert not nw.check_rebuild(extra["2020-2021"], rebuilt["2020-2021"]["graph"])["nodes_equal"]


def test_submitted_ties_by_class_with_and_without_meeting_abstracts():
    pubs, su, nodes = submitted_fixture()
    rebuilt = nw.rebuild_submitted(pubs, ["2016-2019", "2020-2021"])
    graphs = {k: v["graph"].copy() for k, v in rebuilt.items()}
    rows = nw.submitted_tie_rows(graphs, rebuilt, nw.string_institutions(su, nodes), [12])
    r = rows.set_index(["period", "basis", "meeting_abstracts"])
    # 2016-2019 ties: s1-s2 partial (1), s1-s3 between (1), s2-s3 between (2: PMIDs 11, 12),
    # s1-s4 unknown (1). 12 is a meeting abstract.
    inc = r.loc[("2016-2019", "tie_instances", "included")]
    assert (inc["n_total"], inc["n_partial"], inc["n_between"], inc["n_unknown"]) == (5, 1, 3, 1)
    exc = r.loc[("2016-2019", "tie_instances", "excluded")]
    assert (exc["n_total"], exc["n_between"]) == (4, 2)
    edges = r.loc[("2016-2019", "distinct_edges", "excluded")]
    assert edges["n_total"] == 4 and edges["n_between"] == 2
    w = r.loc[("2020-2021", "tie_instances", "included")]
    assert w["n_within"] == 1 and w["share_within"] == 1.0


# --------------------------------------------------------------------------------------
# 5.3 tests 10-13: tiers, retention, the m rule, null statistics
# --------------------------------------------------------------------------------------


def test_tiers():
    got = nw.tier_of(np.array([0, 1, 2, 3, 9, 10, 250])).tolist()
    assert got == ["no partner", "1-2 partners", "1-2 partners", "3-9 partners", "3-9 partners",
                   "10 or more partners", "10 or more partners"]  # fmt: skip
    assert NS.tier_labels == nw.TIER_LABELS


def test_retention():
    t = csr_window([[0], [1], [2], [3]], n_cols=4)
    t1 = nw.Window(**{**t.__dict__, "node_ids": np.array(["A", "B", "C", "D"], dtype=object)})
    u = csr_window([[0], [1], [2]], n_cols=3)
    u1 = nw.Window(**{**u.__dict__, "node_ids": np.array(["B", "C", "E"], dtype=object),
                      "label": "t1"})  # fmt: skip
    r = nw.transition_row(t1, u1, set())
    assert (r["retention"], r["exit"], r["entry"]) == (0.5, 0.5, pytest.approx(1 / 3))
    assert r["new_since_2016"] == pytest.approx(1 / 3)
    assert nw.transition_row(t1, u1, {"E"})["new_since_2016"] == 0.0


def test_m_rule():
    assert [nw.common_m([n]) for n in (2264, 427, 931, 95)] == [2000, 380, 830, 85]
    assert nw.common_m([3700, 2264, 2900]) == 2000
    assert nw.common_m([1000]) == 900 and nw.common_m([2]) == 1
    for n in ([1], [0], []):
        with pytest.raises(GuardError, match="cannot be subsampled"):
            nw.common_m(n)


def test_null_statistics():
    w = csr_window([[0, 1]])
    s = np.array([[3.0, 4.0], [4.0, 4.0], [5.0, 4.0], [6.0, 4.0], [7.0, 4.0]])
    rows = nw.null_rows(
        w, {"lcc_share": 5.0, "n_components": 5.0}, s, ["lcc_share", "n_components"]
    )
    a, b = rows.iloc[0], rows.iloc[1]
    assert a["z"] == 0 and a["p_two_sided"] == 1.0 and not a["constant"]
    assert a["null_mean"] == 5 and a["null_median"] == 5
    assert a["null_sd"] == pytest.approx(np.std([3, 4, 5, 6, 7], ddof=1))
    assert (a["band_lo"], a["band_hi"]) == (pytest.approx(3.1), pytest.approx(6.9))
    assert a["role"] == "decided" and a["observed_over_expected"] == 1.0
    assert np.isnan(b["z"]) and b["constant"] and b["null_sd"] == 0
    # two-sided p never falls below 2 / (n + 1)
    low = nw.null_rows(w, {"lcc_share": 0.0}, s[:, :1], ["lcc_share"]).iloc[0]
    assert low["p_two_sided"] == pytest.approx(2 / 6)


def test_null_statistics_skip_undefined_samples():
    w = csr_window([[0, 1]])
    s = np.array([[np.nan], [0.5], [0.7]])
    r = nw.null_rows(w, {"transitivity": 0.6}, s, ["transitivity"]).iloc[0]
    assert r["n_samples"] == 2 and r["null_mean"] == pytest.approx(0.6)


# --------------------------------------------------------------------------------------
# 5.3 tests 14-15: variants, unidentified units
# --------------------------------------------------------------------------------------


def test_variants_change_nodes_not_the_unit_table():
    t = inst_table([("u1", "05abcde12", "ror", "02parent9"), ("u2", "LOC-0001", "local"),
                    ("u3", None, "none"), ("u4", "03zzzzz00", "ror")])  # fmt: skip
    before = t.copy()
    s03 = nw.node_map(t, "s03_parent").set_index("unit_id")["node_id"]
    s06 = nw.node_map(t, "s06_ror_only").set_index("unit_id")["node_id"]
    main = nw.node_map(t).set_index("unit_id")["node_id"]
    pd.testing.assert_frame_equal(t, before)
    assert list(s03.index) == list(s06.index) == list(main.index) == ["u1", "u2", "u3", "u4"]
    assert s03["u1"] == "02parent9" and s03["u2"] == "LOC-0001" and s03["u4"] == "03zzzzz00"
    assert pd.isna(s06["u2"]) and s06["u1"] == "05abcde12" and pd.isna(main["u3"])


def test_s03_uses_the_top_parent_as_written_whatever_the_flags():
    # a record with one parent whose own parent has several parents carries several_parents and
    # rolls up where L3's walk stopped (a11 s03_parent_rollup.node_source)
    t = inst_table([("u1", "05child000", "ror", "04parent00")])
    t["flags"] = "several_parents"
    assert nw.node_map(t, "s03_parent")["node_id"].tolist() == ["04parent00"]


def test_unidentified_units_are_counted_never_nodes():
    inst = [("a", "A", "ror"), ("b", "B", "ror"), ("x", None, "none"), ("y", None, "none")]
    spec = {1: ["a", "b", "x"], 2: ["x", "y"], 3: ["a"]}
    w, pp = window_of(spec, inst)
    assert set(w.node_ids) == {"A", "B"}
    assert w.n_rows == 2 and w.pmids.tolist() == [1, 3]
    assert pp.set_index("pmid")["k"].to_dict() == {1: 2, 2: 0, 3: 1}
    r = nw.network_row(w)
    assert r["n_publications_network_series"] == 3 and r["n_publications_no_institution"] == 1
    assert r["n_units_unidentified"] == 2 and r["n_occurrences_unidentified"] == 3
    assert r["n_publications_with_unidentified"] == 2 and r["n_unit_occurrences"] == 6


# --------------------------------------------------------------------------------------
# Fault tests from the real tables' formats and the protocol
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([("u1", "A", "ror"), ("u1", "A", "ror")], "more than once"),
        ([("u1", "A", "registry")], "id_kind takes"),
        ([("u1", "A", "none")], "id_kind none carries"),
        ([("u1", None, "ror")], "has no institution ID"),
        ([("u1", "https://ror.org/05abc", "ror")], "bare"),
        ([("u1", "LOC-1", "ror")], "bare"),
        ([("u1", "0001", "local")], "LOC-"),
    ],
)
def test_node_map_refusals(rows, message):
    with pytest.raises(GuardError, match=message):
        nw.node_map(inst_table(rows))


def test_node_map_refuses_a_non_text_institution_id():
    t = inst_table([("u1", "A", "ror")])
    t["institution_id"] = t["institution_id"].astype(object)
    t.loc[0, "institution_id"] = 5.0
    with pytest.raises(GuardError, match="must be text"):
        nw.node_map(t)


def test_s03_refuses_a_local_unit_whose_parent_is_not_itself():
    with pytest.raises(GuardError, match="not its own ID"):
        nw.node_map(inst_table([("u1", "LOC-1", "local", "LOC-2")]), "s03_parent")


def test_text_pmids_join_the_cohort():
    occ = pd.DataFrame({"pmid": ["101", "101"], "unit_id": ["a", "b"]})
    cohort = pd.DataFrame({"pmid": [101], "year": [2020], "in_network_series": [True]})
    pn, pp = nw.publication_nodes(
        occ, nw.node_map(inst_table([("a", "A", "ror"), ("b", "B", "ror")])), cohort
    )
    assert pp["k"].tolist() == [2] and pn["pmid"].dtype == np.int64


def test_occurrences_outside_the_cohort_or_without_a_node_row_are_refused():
    nodes = nw.node_map(inst_table([("a", "A", "ror")]))
    cohort = pd.DataFrame({"pmid": [1], "year": [2020], "in_network_series": [True]})
    with pytest.raises(GuardError, match="not in the cohort"):
        nw.publication_nodes(pd.DataFrame({"pmid": ["2"], "unit_id": ["a"]}), nodes, cohort)
    with pytest.raises(GuardError, match="no row in the node map"):
        nw.publication_nodes(pd.DataFrame({"pmid": ["1"], "unit_id": ["zz"]}), nodes, cohort)


def test_duplicate_occurrences_count_once():
    occ = pd.DataFrame({"pmid": ["1", "1", "1"], "unit_id": ["a", "a", "b"]})
    cohort = pd.DataFrame({"pmid": [1], "year": [2020], "in_network_series": [True]})
    nodes = nw.node_map(inst_table([("a", "A", "ror"), ("b", "A", "ror")]))
    _, pp = nw.publication_nodes(occ, nodes, cohort)
    assert pp["n_units"].tolist() == [2] and pp["k"].tolist() == [1]


def test_meeting_abstracts_stay_out_unless_added():
    occ, cohort = papers({1: ["a", "b"], 2: ["a", "c"]})
    cohort.loc[cohort["pmid"] == 2, ["in_network_series", "is_meeting_abstract"]] = [False, True]
    nodes = nw.node_map(inst_table([("a", "A", "ror"), ("b", "B", "ror"), ("c", "C", "ror")]))
    _, pp = nw.publication_nodes(occ, nodes, cohort)
    assert pp["pmid"].tolist() == [1]
    _, pp = nw.publication_nodes(occ, nodes, cohort, include_pmids=[2])
    assert pp["pmid"].tolist() == [1, 2]


def test_a_130_unit_record_gives_8385_pairs_with_incident_weight_one():
    units = [f"u{i:03d}" for i in range(130)]
    inst = [(u, f"I{i % 40:02d}", "ror") for i, u in enumerate(units)]
    upt = nw.unit_pair_table(occ_a13({1: units}), nw.node_map(inst_table(inst)))
    r = upt.iloc[0]
    assert r["n_pairs"] == 8385 == r["n_pairs_within"] + r["n_pairs_between"]
    assert r["w_within"] + r["w_between"] == pytest.approx(65.0)


def test_strings_are_nodes_in_s07():
    occ = pd.DataFrame(
        {"pmid": ["1", "1", "1"], "string_id": ["s1", "s2", "s1"], "unit_id": ["a", "a", "b"]}
    )
    cohort = pd.DataFrame({"pmid": [1], "year": [2020], "in_network_series": [True]})
    pn, pp = nw.publication_nodes(occ, nw.string_nodes(occ), cohort, by="string_id")
    assert sorted(pn["node_id"]) == ["s1", "s2"] and pp["k"].tolist() == [2]
    assert pp["n_units"].tolist() == [2]  # s1 splits into a and b: both units are counted


def test_unit_pair_table_needs_a_node_row_for_every_unit():
    with pytest.raises(GuardError, match="no node row"):
        nw.unit_pair_table(occ_a13({1: ["a", "zz"]}), nw.node_map(inst_table([("a", "A", "ror")])))


def test_within_between_rows_shares_and_bounds():
    inst = [("a1", "A", "ror"), ("a2", "A", "ror"), ("b1", "B", "ror"), ("x", None, "none")]
    spec = {1: ["a1", "a2"], 2: ["a1", "b1"], 3: ["x", "a1"], 4: ["a1", "a2", "b1"]}
    upt = nw.unit_pair_table(occ_a13(spec), nw.node_map(inst_table(inst)))
    rows = nw.within_between_rows(upt, [("pooled", "2016", 2016, 2016)], n_boot=200)
    r = rows.iloc[0]
    assert r["n_eligible"] == 4 and r["n_all_unknown"] == 1
    assert r["n_with_within"] == 2 and r["share_with_within"] == 0.5
    assert r["n_with_between"] == 2 and r["n_with_both"] == 1
    # weights: P1 within 1; P2 between 1; P3 unknown 1; P4 within 1/2, between 1
    total = 1 + 1 + 1 + 1.5
    assert r["weight_share_within"] == pytest.approx(1.5 / total)
    assert r["weight_share_between"] == pytest.approx(2 / total)
    assert r["weight_share_unknown"] == pytest.approx(1 / total)
    assert r["weight_share_within_identified"] == pytest.approx(1.5 / 3.5)
    assert (
        r["weight_share_within_boot_lo"]
        <= r["weight_share_within"]
        <= r["weight_share_within_boot_hi"]
    )
    assert 0 <= r["share_with_within_lo"] <= 0.5 <= r["share_with_within_hi"] <= 1
    again = nw.within_between_rows(upt, [("pooled", "2016", 2016, 2016)], n_boot=200)
    pd.testing.assert_frame_equal(rows, again)
    strata = pd.Series(["US federal", "US federal", "non-US or international", "US federal"],
                       index=[1, 2, 3, 4])  # fmt: skip
    g = nw.within_between_rows(upt, [("pooled", "2016", 2016, 2016)], strata, n_boot=50)
    assert g["group"].tolist() == list(nw.FUNDING_STRATA)
    assert g["n_eligible"].tolist() == [3, 1, 0]
    with pytest.raises(GuardError, match="outside"):
        nw.within_between_rows(
            upt, [("pooled", "2016", 2016, 2016)], strata.replace("US federal", "NIH")
        )


def test_same_domain_rows():
    inst = [("u1", "A", "ror"), ("u2", "A", "ror"), ("u3", "B", "ror"), ("u5", "B", "ror")]
    codes = pd.Series({"u1": "V05", "u2": "V05", "u3": "V05", "u5": "V23"})
    upt = nw.unit_pair_table(
        occ_a13({1: ["u1", "u2", "u3", "u5"]}), nw.node_map(inst_table(inst)), codes
    )
    rows = nw.same_domain_rows(upt, [("period", "2016", 2016, 2016)]).set_index("kind")
    assert rows.loc["within", "n_labeled_pairs"] == 1 and rows.loc["within", "n_same_domain"] == 1
    assert rows.loc["between", "n_labeled_pairs"] == 2 and rows.loc["between", "share"] == 1.0


# --------------------------------------------------------------------------------------
# Windows, subsamples, transitions
# --------------------------------------------------------------------------------------

PERIODS = pd.DataFrame(
    {
        "period": ["2016-2019", "2020-2021", "2022-2023", "2024-2024", "2025-2025"],
        "start_year": [2016, 2020, 2022, 2024, 2025],
        "end_year": [2019, 2021, 2023, 2024, 2025],
    }
)


def test_window_list():
    wins = nw.window_list(PERIODS, (2016, 2025), s01=(2019, 2025))
    fam = {f: [w[1] for w in wins if w[0] == f] for f in nw.FAMILIES}
    assert fam["period"] == list(PERIODS["period"])
    assert fam["year"] == [str(y) for y in range(2016, 2026)]
    assert (
        fam["rolling"] == [f"{y}-{y + 1}" for y in range(2016, 2025)] and len(fam["rolling"]) == 9
    )
    assert fam["pooled"] == ["2016-2025"]
    assert tuple(fam["s01"]) == NS.s01_windows == nw.S01_WINDOWS
    with pytest.raises(GuardError, match="tile"):
        nw.window_list(PERIODS.iloc[1:], (2016, 2025))


def test_subsample_draws_and_matched_transitions_share_the_draws():
    rng = np.random.default_rng(9)
    rows_a = [
        rng.choice(30, size=int(rng.integers(1, 5)), replace=False).tolist() for _ in range(40)
    ]
    rows_b = [
        rng.choice(30, size=int(rng.integers(1, 5)), replace=False).tolist() for _ in range(50)
    ]
    a = csr_window(rows_a, 30, "a", (2016, 2019))
    b = csr_window(rows_b, 30, "b", (2020, 2021))
    d = nw.subsample_draws(a, 30, 25, 20261301)
    assert len(d) == 25 and (d["n_rows"] == 30).all()
    assert (d[[f"n_tier_{k}" for k in nw.TIER_KEYS]].sum(axis=1) == d["n_institutions"]).all()
    pd.testing.assert_frame_equal(d, nw.subsample_draws(a, 30, 25, 20261301))
    assert not d.equals(nw.subsample_draws(a, 30, 25, 20261301, extra=(1,)))
    mt = nw.matched_transitions(a, b, 30, 25, 20261301)
    db = nw.subsample_draws(b, 30, 25, 20261301)
    assert (mt["n_from"].to_numpy() == d["n_institutions"].to_numpy()).all()
    assert (mt["n_to"].to_numpy() == db["n_institutions"].to_numpy()).all()
    s = nw.summarize_draws(d).set_index("metric")
    assert (
        s.loc["n_rows", "mean"] == 30 and s.loc["lcc_share", "p2_5"] <= s.loc["lcc_share", "p97_5"]
    )
    diff = nw.draw_differences(d, db).set_index("metric")
    assert diff.loc["lcc_share", "mean_difference"] == pytest.approx(
        (db["lcc_share"] - d["lcc_share"]).mean()
    )
    with pytest.raises(GuardError, match="fewer than m"):
        nw.subsample_draws(a, 41, 2, 20261301)


def test_tier_transition_counts_include_absent():
    p1 = csr_window([[0, 1], [2]], 3, "p1")
    p1 = nw.Window(**{**p1.__dict__, "node_ids": np.array(["A", "B", "C"], dtype=object)})
    p2 = csr_window([[0, 1, 2]], 3, "p2")
    p2 = nw.Window(**{**p2.__dict__, "node_ids": np.array(["A", "B", "D"], dtype=object)})
    t = nw.tier_transition_counts([p1, p2])
    got = {(r.state_from, r.state_to): r.n_institutions for r in t.itertuples()}
    assert got == {("1-2 partners", "1-2 partners"): 2, ("no partner", "Absent"): 1,
                   ("Absent", "1-2 partners"): 1}  # fmt: skip


# --------------------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------------------


def test_network_settings_read_the_accepted_protocol():
    assert NS.accepted and NS.block_status == "decided_before_results"
    assert (NS.burn_in_trades_per_row, NS.thin_trades_per_row, NS.n_samples) == (20, 5, 1000)
    assert (NS.subsample_seed, NS.null_seed, NS.k2_seed) == (20261301, 20261302, 20261306)
    assert (NS.network_bootstrap_seed, NS.geofund_bootstrap_seed) == (20261303, 20261304)
    assert NS.null_families == ("period", "s01") and NS.minimum_m == 100
    assert NS.null_decided == nw.NULL_DECIDED and NS.null_proposed == nw.NULL_PROPOSED
    assert NS.status_of("a3_network.node") == "decided"
    assert NS.status_of("a4_null.windows").startswith("decided (lean path")


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        ("a4_null.chain.burn_in_trades_per_row", 10, "burn-in"),
        ("a4_null.n_samples.value", 500, "n_samples"),
        ("a7_participation.tiers.cuts.middle", [3, 8], "tiers.cuts"),
        ("a3_network.clustering.value", "weighted", "clustering"),
        ("a2_structural.subsampling.m_rule.fraction", 0.8, "fraction"),
        ("a2_structural.subsampling.m_rule.minimum_m.value", 50, "minimum_m"),
        ("a11_deferred.s01_network.windows", ["2019", "2020-2021"], "s01"),
        ("a4_null.random_numbers.seed", 1, "random_numbers"),
        ("a8_uncertainty.seeds.network_bootstrap", 20261302, "network_bootstrap"),
        ("a2_structural.subsampling.n_repeats", 1000.0, "integer"),
    ],
)
def test_network_settings_refuse_values_not_built(path, value, message):
    cfg = copy.deepcopy(CFG)
    cur = cfg["institution_level"]
    *head, last = path.split(".")
    for p in head:
        cur = cur[p]
    cur[last] = value
    with pytest.raises(GuardError, match=message):
        nw.network_settings(cfg)


def test_network_settings_refuse_a_changed_metric_list_or_missing_block():
    cfg = copy.deepcopy(CFG)
    cfg["institution_level"]["a3_network"]["metrics"]["list"].remove("density")
    with pytest.raises(GuardError, match="metrics.list"):
        nw.network_settings(cfg)
    with pytest.raises(GuardError, match="no institution_level"):
        nw.network_settings({})


def test_network_settings_refuse_a_null_beyond_the_lean_cut():
    cfg = copy.deepcopy(CFG)
    cfg["institution_level"]["acceptance"]["a4_null_windows"] = "the null runs for every window"
    with pytest.raises(GuardError, match="a4_null_windows"):
        nw.network_settings(cfg)


def test_an_unaccepted_block_is_recorded_as_such():
    cfg = copy.deepcopy(CFG)
    cfg["institution_level"]["accepted_by"] = ""
    assert not nw.network_settings(cfg).accepted


# --------------------------------------------------------------------------------------
# The stage on a synthetic cohort
# --------------------------------------------------------------------------------------


def synthetic_stage(seed: int = 4, per_year: int = 24):
    """A small cohort over 2016-2025 with ROR, local and unidentified units, meeting abstracts,
    the five large records of s02, funding strata and the submitted record."""
    rng = np.random.default_rng(seed)
    inst_rows = []
    for i in range(90):
        if i < 60:
            parent = f"0par{i % 5:04d}" if i < 15 else f"0ror{i:04d}"
            inst_rows.append((f"u{i:03d}", f"0ror{i:04d}", "ror", parent))
        elif i < 78:
            loc = f"LOC-{(i - 60) % 9:04d}"
            inst_rows.append((f"u{i:03d}", loc, "local", loc))
        else:
            inst_rows.append((f"u{i:03d}", None, "none", None))
    inst = inst_table(inst_rows)
    units = inst["unit_id"].tolist()
    codes = pd.Series(
        rng.choice([*[f"V{i:02d}" for i in range(1, 23)], "V23", "UNRESOLVED"], size=len(units)),
        index=units,
    )
    occ, cohort, subs = [], [], []
    pmid = 1000
    for year in range(2016, 2026):
        for _ in range(per_year):
            pmid += 1
            n = int(rng.choice([1, 1, 2, 2, 3, 4, 6]))
            us = rng.choice(units, size=n, replace=False).tolist()
            cohort.append((pmid, year, True, False))
            strings = []
            for u in us:
                sid = f"s{u}-{int(rng.integers(0, 2))}"
                occ.append({"pmid": str(pmid), "string_id": sid, "unit_id": u})
                strings.append(sid)
            subs.append((pmid, year, strings))
    for ma in (1, 2):  # meeting abstracts in 2016, outside the network series
        us = rng.choice(units, size=8, replace=False).tolist()
        cohort.append((ma, 2016, False, True))
        occ += [{"pmid": str(ma), "string_id": f"s{u}-0", "unit_id": u} for u in us]
        subs.append((ma, 2016, [f"s{u}-0" for u in us]))
    cohort = pd.DataFrame(
        cohort, columns=["pmid", "year", "in_network_series", "is_meeting_abstract"]
    )
    occ = pd.DataFrame(occ)
    labels = np.array(nw.FUNDING_STRATA, dtype=object)
    strata = pd.Series(labels[rng.integers(0, 3, len(cohort))], index=cohort["pmid"].to_numpy())
    settings = SimpleNamespace(
        primary=(2016, 2025),
        check=(2019, 2025),
        meeting_abstract_pmids=(1, 2),
        large_record_pmids=(1001, 1002, 1100, 1150, 1200),
    )
    sub = pd.DataFrame(subs, columns=["pmid", "year", "strings"])
    lab = {y: p for p, s, e in PERIODS.itertuples(index=False) for y in range(s, e + 1)}
    pubs = pd.DataFrame(
        {
            "pmid": sub["pmid"].astype(str),
            "institutions": [json.dumps(s) for s in sub["strings"]],
            "period": sub["year"].map(lab),
        }
    )
    su = occ.drop_duplicates("string_id").rename(columns={"string_id": "raw_string"})
    graphs = {
        p: build_collaboration_graph(
            [json.loads(x) for x in pubs.loc[pubs["period"] == p, "institutions"]]
        )
        for p in PERIODS["period"]
    }
    submitted = {
        "publications": pubs,
        "graphs": graphs,
        "string_units": su[["raw_string", "unit_id"]],
    }
    ns = replace(NS, n_samples=12, n_repeats=10, n_boot=40, minimum_m=5)
    return cohort, occ, codes, inst, settings, ns, strata, submitted


@pytest.fixture(scope="module")
def stage():
    cohort, occ, codes, inst, settings, ns, strata, submitted = synthetic_stage()
    out = nw.run_network(
        cohort, occ, codes, inst, PERIODS, settings, ns, strata=strata, submitted=submitted
    )
    return out, (cohort, occ, codes, inst, settings, ns, strata, submitted)


def test_stage_outputs_and_plans(stage):
    out, _ = stage
    expected = {
        "a3_network/network_by_window.csv",
        "a3_network/partners_distribution.csv",
        "a3_network/top_institutions.csv",
        "a3_network/institutions_by_period.csv",
        "a3_network/submitted_network_by_period.csv",
        "a2_structure/windows.csv",
        "a2_structure/subsample_summary.csv",
        "a2_structure/subsample_differences.csv",
        "a4_null/null_by_window.csv",
        "a4_null/chains_by_window.csv",
        "a7_participation/tiers_by_window.csv",
        "a7_participation/retention.csv",
        "a7_participation/tier_transitions.csv",
        "a13_within_between/pairs_by_window.csv",
        "a13_within_between/same_domain_by_kind.csv",
        "a13_within_between/submitted_ties.csv",
        "a13_within_between/submitted_rebuild_check.json",
        "a13_within_between/institution_domain_network.csv",
        "run_times.json",
    }
    assert set(out) == expected
    net = out["a3_network/network_by_window.csv"]
    ma = net.loc[net["variant"] == "with_meeting_abstracts", "window"].tolist()
    assert ma == ["2016-2019", "2016", "2016-2017", "2016-2025"]
    # a rolling window and a period can share a label (2020-2021): rows are keyed by family too
    main = net.set_index(["variant", "family", "window"]).sort_index()
    assert main.index.is_unique
    n = "n_publications_network_series"
    assert main.loc[("with_meeting_abstracts", "year", "2016"), n] == (
        main.loc[("main", "year", "2016"), n] + 2
    )
    s02 = main.loc[("s02", "period", "2016-2019"), n]
    assert s02 == main.loc[("main", "period", "2016-2019"), n] - 2  # 1001 and 1002 are in 2016
    nb = out["a4_null/null_by_window.csv"]
    assert set(nb["family"]) == {"period", "s01"}  # lean path: no null for years or rolling
    k2 = nb.loc[nb["null_rows"] == "k2plus"]
    assert set(k2["variant"]) == {"main"} and set(k2["metric"]) == set(nw.K2_METRICS)
    assert set(nb.loc[nb["variant"] == "with_meeting_abstracts", "window"]) == {"2016-2019"}
    s01 = nb.loc[nb["variant"] == "s01"].set_index(["window", "metric"])
    mp = nb.loc[(nb["variant"] == "main") & (nb["null_rows"] == "all")].set_index(
        ["window", "metric"]
    )
    assert (
        s01.loc[("2020-2021", "lcc_share"), "null_mean"]
        == mp.loc[("2020-2021", "lcc_share"), "null_mean"]
    )
    ch = out["a4_null/chains_by_window.csv"]
    assert (ch["n_trades"] == ch["burn_in_trades"] + ch["thin_trades"] * 11).all()
    win = out["a2_structure/windows.csv"]
    assert set(zip(win["variant"], win["family"], strict=True)) == {
        ("main", "period"), ("main", "year"), ("main", "rolling"), ("s01", "s01"),
        ("s02", "period"), ("s03_parent", "period"), ("s06_ror_only", "period"),
    }  # fmt: skip
    assert win.groupby("family")["m"].nunique().eq(1).all()
    ret = out["a7_participation/retention.csv"]
    assert set(ret.loc[ret["variant"] == "s07_strings", "basis"]) == {"full"}
    assert {"full", "size_matched"} <= set(ret.loc[ret["variant"] == "main", "basis"])
    tiers = out["a7_participation/tiers_by_window.csv"]
    full = (
        tiers.loc[tiers["basis"] == "full"].groupby(["variant", "family", "window"])["share"].sum()
    )
    assert np.allclose(full, 1.0)
    pairs = out["a13_within_between/pairs_by_window.csv"]
    assert set(pairs.loc[pairs["group_kind"] == "stratum", "group"]) == set(nw.FUNDING_STRATA)
    tot = pairs[["weight_share_within", "weight_share_between", "weight_share_unknown"]].sum(axis=1)
    assert np.allclose(tot[pairs["n_eligible"] > 0], 1.0)
    chk = out["a13_within_between/submitted_rebuild_check.json"]
    assert all(v["weights_equal"] for v in chk.values())
    top = out["a3_network/top_institutions.csv"]
    assert set(top["rank_by"]) == {"partners", "strength"}
    assert top.groupby(["variant", "window", "rank_by"]).size().max() <= 25


def test_stage_is_the_same_with_three_workers(stage):
    out1, args = stage
    cohort, occ, codes, inst, settings, ns, strata, submitted = args
    out3 = nw.run_network(
        cohort,
        occ,
        codes,
        inst,
        PERIODS,
        settings,
        ns,
        strata=strata,
        submitted=submitted,
        workers=3,
    )
    for key, v in out1.items():
        if key == "run_times.json":
            continue
        if isinstance(v, pd.DataFrame):
            a, b = v, out3[key]
            if "seconds" in a.columns:
                a, b = a.drop(columns="seconds"), b.drop(columns="seconds")
            assert a.to_csv(index=False) == b.to_csv(index=False), key
        else:
            assert v == out3[key], key


def test_stage_refuses_a_changed_submitted_graph(stage):
    _, args = stage
    cohort, occ, codes, inst, settings, ns, strata, submitted = args
    bad = {**submitted, "graphs": {k: g.copy() for k, g in submitted["graphs"].items()}}
    g = bad["graphs"]["2020-2021"]
    u, v = next(iter(g.edges))
    g[u][v]["weight"] += 1

    def progress(step, done, total):
        raise AssertionError("a chain ran before the rebuild check")

    with pytest.raises(GuardError, match="does not equal its rebuild"):
        nw.run_network(
            cohort, occ, codes, inst, PERIODS, settings, ns, variants=("main",), submitted=bad,
            progress=progress,
        )  # fmt: skip


def test_stage_refuses_a_variant_window_smaller_than_m():
    cohort, occ, codes, inst, settings, ns, strata, _ = synthetic_stage()
    # every unit of the 2024 period at a local ID: s06 leaves that window with no rows
    late = cohort.loc[cohort["year"] == 2024, "pmid"].astype(str)
    occ = occ.copy()
    occ.loc[occ["pmid"].isin(late), "unit_id"] = "u070"
    with pytest.raises(GuardError, match="fewer than"):
        nw.run_network(
            cohort, occ, codes, inst, PERIODS, settings, ns, variants=("main", "s06_ror_only")
        )


def test_stage_needs_the_main_variant_and_known_variants():
    cohort, occ, codes, inst, settings, ns, _, _ = synthetic_stage(per_year=4)
    with pytest.raises(GuardError, match="main variant"):
        nw.run_network(cohort, occ, codes, inst, PERIODS, settings, ns, variants=("s02",))
    with pytest.raises(GuardError, match="Unknown variants"):
        nw.run_network(cohort, occ, codes, inst, PERIODS, settings, ns, variants=("main", "s12"))


def test_a_family_below_the_minimum_m_is_not_size_matched():
    cohort, occ, codes, inst, settings, ns, _, _ = synthetic_stage(per_year=10)
    out = nw.run_network(
        cohort, occ, codes, inst, PERIODS, settings, replace(ns, minimum_m=100), variants=("main",)
    )
    win = out["a2_structure/windows.csv"]
    assert win["status"].str.startswith("not computed").all() and win["m"].isna().all()
    assert out["a2_structure/subsample_summary.csv"].empty


def test_empty_window_has_no_metric_error():
    w = csr_window([[0]], n_cols=1)
    e = nw.Window(**{**w.__dict__, "pmids": np.zeros(0, dtype=np.int64),
                     "node_ids": np.zeros(0, dtype=object), "indptr": np.zeros(1, dtype=np.int64),
                     "indices": np.zeros(0, dtype=np.int64)})  # fmt: skip
    v = nw.network_row(e)
    assert v["n_institutions"] == 0 and v["n_components"] == 0 and np.isnan(v["lcc_share"])


def test_submitted_network_rows_reproduce_the_submitted_table():
    pubs, _, _ = submitted_fixture()
    pubs = pubs.assign(publication_year=[2016.0, 2017.0, 2019.0, 2020.0])
    rebuilt = nw.rebuild_submitted(pubs, ["2016-2019", "2020-2021"])
    graphs = {k: v["graph"] for k, v in rebuilt.items()}
    table = pd.DataFrame([{"period": k, **global_metrics(g)} for k, g in graphs.items()])
    rows = nw.submitted_network_rows(graphs, pubs, table).set_index("window")
    assert rows.loc["2016-2019", "n_institutions"] == 4 and rows.loc["2016-2019", "n_edges"] == 4
    assert rows.loc["2016-2019", "start_year"] == 2016 and rows.loc["2016-2019", "end_year"] == 2019
    assert rows["reproduces_submitted_table"].all()
    assert rows.loc["2016-2019", "submitted_edges"] == 4
    # s2 and s3 share PMIDs 11 and 12: full counting (submitted) gives weight 2; A3 gives
    # 1/2 (k = 3) + 1 (k = 2)
    assert rows.loc["2016-2019", "total_weight"] == pytest.approx(1.5 + 1 + 1)
    bad = table.copy()
    bad.loc[0, "density"] += 0.01
    with pytest.raises(GuardError, match="submitted table"):
        nw.submitted_network_rows(graphs, pubs, bad)


def test_stage_hands_the_windows_table_over_before_any_draw():
    cohort, occ, codes, inst, settings, ns, _, _ = synthetic_stage(per_year=12)
    seen = []

    def on_windows(frame):
        seen.append(frame.copy())

    def progress(step, done, total):
        assert seen, "a draw ran before the windows table was handed over"

    out = nw.run_network(
        cohort, occ, codes, inst, PERIODS, settings, ns, variants=("main", "s01"),
        progress=progress, on_windows=on_windows,
    )  # fmt: skip
    pd.testing.assert_frame_equal(seen[0], out["a2_structure/windows.csv"])
    ret = out["a7_participation/retention.csv"]
    assert set(ret.loc[ret["family"] == "s01", "new_since_year"]) == {2019}
    assert set(ret.loc[ret["family"] == "period", "new_since_year"]) == {2016}


# --------------------------------------------------------------------------------------
# Whole-stage review (28 Nov 2026): hand-computed answers for rules the tests above did not pin
# (each was found by a mutant that passed them)
# --------------------------------------------------------------------------------------


def test_null_statistics_off_centre_by_hand():
    """Observed 9 against samples 3, 4, 5, 6, 7: z = (9 - 5) / sd(ddof 1) > 0, p = 2 x 1/6."""
    w = csr_window([[0, 1]])
    s = np.array([[3.0], [4.0], [5.0], [6.0], [7.0]])
    r = nw.null_rows(w, {"lcc_share": 9.0}, s, ["lcc_share"]).iloc[0]
    assert r["z"] == pytest.approx(4 / np.sqrt(2.5)) and r["z"] > 0
    assert r["p_two_sided"] == pytest.approx(2 / 6)
    assert r["observed_over_expected"] == pytest.approx(9 / 5)
    low = nw.null_rows(w, {"lcc_share": 1.0}, s, ["lcc_share"]).iloc[0]
    assert low["z"] == pytest.approx(-4 / np.sqrt(2.5))


def test_tier_counts_and_full_window_tier_rows_by_hand():
    """Rows {A, B}, {C}, {D, E, F, G}: C has no partner, A and B one, D-G three (3-9 tier)."""
    c = nw._tier_counts(np.array([0, 1, 2, 3, 9, 10]))
    assert [c[f"n_tier_{k}"] for k in nw.TIER_KEYS] == [1, 2, 2, 1]
    w = csr_window([[0, 1], [2], [3, 4, 5, 6]], 7)
    t = pd.DataFrame(nw.tier_rows_full(w)).set_index("tier")
    assert t["n_institutions"].tolist() == [1, 2, 4, 0]
    assert t.loc["3-9 partners", "share"] == pytest.approx(4 / 7)


def test_matched_retention_with_m_equal_to_every_window_is_the_full_retention():
    """When m equals the number of rows, every draw is the whole window, so each size-matched
    rate equals the full-window rate, new since 2016 included (prev counts as earlier)."""
    names = np.array(["A", "B", "C", "D", "E", "F"], dtype=object)

    def win(rows, label, years):
        w = csr_window(rows, 6, label, years)
        return nw.Window(**{**w.__dict__, "node_ids": names})

    e0 = win([[0], [1], [5]], "e0", (2016, 2019))  # A, B, F
    t = win([[0, 1], [2], [3]], "t", (2020, 2021))  # A, B, C, D
    u = win([[1, 4], [2], [5]], "u", (2022, 2023))  # B, C, E, F
    full = nw.transition_row(t, u, nw._present(e0))
    mt = nw.matched_transitions(t, u, 3, 4, 20261301, [e0])
    for col in ("retention", "exit", "entry", "new_since_2016"):
        assert np.allclose(mt[col], full[col]), col
    # B and C stay of A-D; E is new (F was in the earlier period)
    assert full["retention"] == 0.5 and full["entry"] == 0.5 and full["new_since_2016"] == 0.25


def test_two_split_strings_with_the_same_institutions_are_partial_not_within():
    """within needs both strings to hold exactly one institution, the same (a13 classes)."""
    ab = frozenset({"A", "B"})
    assert nw.tie_class(ab, frozenset({"B", "A"})) == "partial"
    assert nw.tie_class(frozenset({"A"}), frozenset({"A"})) == "within"


def test_an_edge_only_on_a_meeting_abstract_leaves_the_distinct_edges_without_them():
    pubs, su, nodes = submitted_fixture()
    rebuilt = nw.rebuild_submitted(pubs, ["2016-2019", "2020-2021"])
    graphs = {k: v["graph"].copy() for k, v in rebuilt.items()}
    rows = nw.submitted_tie_rows(graphs, rebuilt, nw.string_institutions(su, nodes), [12, 14])
    r = rows.set_index(["period", "basis", "meeting_abstracts"])
    assert r.loc[("2020-2021", "distinct_edges", "included"), "n_total"] == 1
    assert r.loc[("2020-2021", "distinct_edges", "excluded"), "n_total"] == 0
    assert r.loc[("2016-2019", "distinct_edges", "excluded"), "n_total"] == 4  # s2-s3 also on 11


def test_within_pairs_of_two_codes_by_hand():
    """u1 A V05, u2 A V08, u3 A V05, u4 B V05: within pairs u1-u2 and u2-u3 cross domains,
    u1-u3 does not; between pairs u4-u1 and u4-u3 share V05, u4-u2 does not."""
    inst = [("u1", "A", "ror"), ("u2", "A", "ror"), ("u3", "A", "ror"), ("u4", "B", "ror")]
    codes = pd.Series({"u1": "V05", "u2": "V08", "u3": "V05", "u4": "V05"})
    upt = nw.unit_pair_table(
        occ_a13({1: ["u1", "u2", "u3", "u4"]}), nw.node_map(inst_table(inst)), codes
    )
    r = upt.iloc[0]
    assert (r["n_labeled_within"], r["n_same_within"]) == (3, 1)
    assert (r["n_labeled_between"], r["n_same_between"]) == (3, 2)
    assert r["n_pairs_within_cross_domain"] == 2 and r["w_within_cross_domain"] == 2 / 3
    rows = nw.within_between_rows(upt, [("pooled", "2016", 2016, 2016)], n_boot=20).iloc[0]
    assert rows["n_with_within_cross_domain"] == 1
    assert rows["weight_share_within_cross_domain"] == pytest.approx((2 / 3) / 2)


def test_each_stratum_draws_its_own_weight_share_stream():
    """Two strata holding identical publications get different bootstrap draws: the stratum's
    index is part of the key [seed, first, last, 130, index] (a8 seeds)."""
    inst = [("a1", "A", "ror"), ("a2", "A", "ror"), ("b1", "B", "ror"), ("b2", "B", "ror")]
    spec = {}
    for i in range(30):
        spec[2 * i + 1] = ["a1", "a2"] if i % 3 else ["a1", "b1"]
        spec[2 * i + 2] = ["a1", "a2"] if i % 3 else ["a1", "b1"]
    upt = nw.unit_pair_table(occ_a13(spec), nw.node_map(inst_table(inst)))
    strata = pd.Series(
        ["US federal" if p % 2 else "non-US or international" for p in spec], index=list(spec)
    )
    g = nw.within_between_rows(upt, [("pooled", "2016", 2016, 2016)], strata, n_boot=200)
    g = g.set_index("group")
    a, b = g.loc["US federal"], g.loc["non-US or international"]
    assert a["weight_share_within"] == b["weight_share_within"]
    draws = []
    for idx in (0, 1):
        sub = upt.loc[upt["pmid"].map(strata).eq(nw.FUNDING_STRATA[idx])]
        key = [nw.SEEDS["network_bootstrap"], 2016, 2016, nw.PAIRS_TABLE_INDEX, idx]
        draws.append(nw._weight_shares(sub, key, 200, ("within", "between", "unknown")))
    assert a["weight_share_within_boot_lo"] == draws[0]["weight_share_within_boot_lo"]
    assert b["weight_share_within_boot_lo"] == draws[1]["weight_share_within_boot_lo"]
    assert (a["weight_share_within_boot_lo"], a["weight_share_within_boot_hi"]) != (
        b["weight_share_within_boot_lo"],
        b["weight_share_within_boot_hi"],
    )
