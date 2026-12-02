"""The explorer's unit views draw standardized units (rules v2), not the cleaned units.

Fault (Uday, 30 Nov 2026, on the v10 explorer: "that's what I assumed, that when it's at a unit
level, it is like a standardized unit"): the v10 unit views drew the cleaned but unstandardized
units (data/labels_v2/units.parquet), so one department written three ways was three nodes, and
units that name no department (V23) or have no institution were nodes too. Each test below is
built from a piece of that fault.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ai_diabetology import network_explorer as ne
from ai_diabetology import network_v2_1 as nw

ROOT = Path(__file__).resolve().parents[1]


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# A toy cohort: institution I1's Department of Medicine written three ways (u1-u3), its
# cardiology division (u4), a unit naming no department (u5, V23), a unit without an
# institution (u6), and institution I2's statistics department (u7).
STD = pd.DataFrame(
    {
        "unit_id": ["u1", "u2", "u3", "u4", "u5", "u6", "u7"],
        "institution_id": ["I1", "I1", "I1", "I1", "I1", None, "I2"],
        "is_node": [True, True, True, True, False, False, True],
        "std_unit_id": ["suA", "suA", "suA", "suB", None, None, "suC"],
        "unit_name": [
            "Department of Medicine",
            "Dept. of Medicine",
            "department of medicine",
            "Division of Cardiology",
            "",
            "",
            "Department of Statistics",
        ],
        "n_publications": [3, 1, 1, 1, 1, 1, 2],
    }
)
OCC = pd.DataFrame(
    {
        "pmid": ["1", "1", "1", "2", "2", "2", "3", "3", "4"],
        "unit_id": ["u1", "u4", "u7", "u2", "u7", "u5", "u3", "u6", "u1"],
    }
)
COHORT = pd.DataFrame(
    {"pmid": [1, 2, 3, 4], "year": [2020, 2020, 2021, 2021], "in_network_series": True}
)


def std_network():
    snm = ne.std_unit_node_map(STD)
    pn, pp = nw.publication_nodes(OCC, snm, COHORT)
    w = nw.build_window(pn, pp, "pooled", "2016-2025", 2016, 2025)
    return pn, w


def explorer_view(ids: list[str]):
    """The unit view as the explorer builds it: each publication's standardized units."""
    idx = {k: i for i, k in enumerate(ids)}
    pn, _w = std_network()
    pn = pn.assign(s=pn["node_id"].astype(str).map(idx)).sort_values(["pmid", "s"])
    pmids = np.array([1, 2, 3, 4])
    counts = pn.groupby("pmid").size().reindex(pmids, fill_value=0).to_numpy()
    ptr = np.concatenate([[0], np.cumsum(counts)])
    lst = pn["s"].to_numpy().astype(np.int64)
    inst = np.array([0, 0, 1])  # suA, suB at I1; suC at I2
    pt = ne.unit_pairs(ptr, lst)
    return ne.unit_view(pt, ptr, lst, np.ones(4, bool), np.ones(3, bool), inst)


def test_a_department_written_three_ways_is_one_node():
    uv = explorer_view(["suA", "suB", "suC"])
    assert len(uv["nodes"]) == 3  # suA, suB, suC; the v10 page drew u1-u7 as seven nodes
    assert list(uv["pubs"]) == [4, 1, 2]  # suA is on all four publications


def test_units_naming_no_department_or_without_an_institution_are_not_nodes():
    m = ne.std_unit_node_map(STD).set_index("unit_id")["node_id"]
    assert m["u5"] is pd.NA and m["u6"] is pd.NA
    assert m["u1"] == m["u2"] == m["u3"] == "suA"
    # publication 3 holds suA and u6 (no institution): one node, no tie
    uv = explorer_view(["suA", "suB", "suC"])
    assert uv["pairs_all"]["unknown"] == 0
    assert uv["n_eligible"] == 2  # publications 1 and 2


def test_the_unit_view_equals_the_network_network_v2_1_builds_with_the_node_set_swapped():
    ids = np.array(["suA", "suB", "suC"], dtype=object)
    uv = explorer_view(list(ids))
    _pn, w = std_network()
    row = nw.network_row(w)
    assert ne.compare_unit_view(ids, uv, row, nw.edge_table(w), nw.institution_table(w)) == []
    # publication 2 has suA and suC (u5 is V23): weight 1/(2 - 1); publication 1 has three
    ties = {
        tuple(sorted((ids[a], ids[b]))): x
        for a, b, x in zip(uv["src"], uv["dst"], uv["weight"], strict=True)
    }
    assert ties[("suA", "suC")] == pytest.approx(0.5 + 1.0)


def test_a_unit_view_of_the_cleaned_units_is_reported_as_different():
    """The v10 view: every cleaned unit a node. compare_unit_view must not pass it."""
    ids = np.array(["suA", "suB", "suC"], dtype=object)
    uv = explorer_view(list(ids))
    _pn, w = std_network()
    row = nw.network_row(w)
    wrong = dict(uv, nodes=np.array([0, 1]), pubs=uv["pubs"][:2])
    bad = ne.compare_unit_view(ids, wrong, row, nw.edge_table(w), nw.institution_table(w))
    assert bad and bad[0].startswith("nodes 2 vs 3")
    heavier = dict(uv, weight=uv["weight"] * 2)
    bad = ne.compare_unit_view(ids, heavier, row, nw.edge_table(w), nw.institution_table(w))
    assert "tie weights" in bad and any(b.startswith("total weight") for b in bad)


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda t: t.assign(std_unit_id=t["std_unit_id"].where(t["unit_id"] != "u4")), "node"),
        (lambda t: t.assign(std_unit_id=t["std_unit_id"].fillna("suX")), "not a node"),
        (lambda t: t.assign(institution_id=t["institution_id"].replace("I2", "I1")), None),
        (
            lambda t: t.assign(std_unit_id=t["std_unit_id"].replace("suC", "suA")),
            "spans two institutions",
        ),
        (lambda t: pd.concat([t, t.iloc[:1]]), "more than once"),
    ],
)
def test_the_node_map_refuses_what_the_rules_forbid(change, message):
    if message is None:  # merging within one institution is allowed
        ne.std_unit_node_map(change(STD))
        return
    with pytest.raises(ValueError, match=message):
        ne.std_unit_node_map(change(STD))


def test_written_forms_count_spellings_as_the_table_counts_n_names():
    names = ["Department of Medicine", "department of medicine.", "Dept. of Medicine", ""]
    forms = ne.written_forms(names, [3, 1, 1, 5])
    assert forms == ["Department of Medicine", "Dept. of Medicine"]  # case and dot: one form
    assert len(forms) == len({ne.form_key(n) for n in names if n})


def test_a_site_split_unit_shows_its_site_once():
    assert ne.std_unit_label("Department of Urology", "Union Hospital", True) == (
        "Department of Urology, Union Hospital"
    )
    assert ne.std_unit_label("Department of Urology", "Union Hospital", False) == (
        "Department of Urology"
    )
    assert ne.std_unit_label("Urology, Union Hospital", "Union Hospital", True) == (
        "Urology, Union Hospital"
    )


def test_digest_is_the_form_the_page_check_recomputes():
    got = ne.digest(["su1", "su2"], np.array([3, 4]), ["V04", "V10"])
    assert got == hashlib.sha256(b"su1\t3\tV04\nsu2\t4\tV10").hexdigest()
    with pytest.raises(ValueError):
        ne.digest([1, 2], [1])


def test_the_build_refuses_standardized_units_from_other_rules(tmp_path, monkeypatch):
    bx = load("build_network_explorer")
    man = json.loads(bx.STD_MANIFEST.read_text())
    record = {"inputs_sha256": dict(man["inputs_sha256"])}
    other = dict(man, rules_sha256="0" * 64)
    fake = tmp_path / "manifest.json"
    fake.write_text(json.dumps(other))
    monkeypatch.setattr(bx, "STD_MANIFEST", fake)
    with pytest.raises(bx.BuildError, match="frozen rules"):
        bx.check_std_inputs(record)


def test_the_build_refuses_standardized_units_from_other_labels():
    bx = load("build_network_explorer")
    man = json.loads(bx.STD_MANIFEST.read_text())
    record = {"inputs_sha256": dict(man["inputs_sha256"])}
    key = next(k for k in record["inputs_sha256"] if k.endswith("final_labels.parquet"))
    record["inputs_sha256"][key] = "0" * 64
    with pytest.raises(bx.BuildError, match="built from another file"):
        bx.check_std_inputs(record)


def test_a_missing_unit_level_run_is_not_an_error_and_is_recorded(tmp_path):
    bx = load("build_network_explorer")
    assert bx.units_run_tables(tmp_path / "units_std_v2", {"tables_sha256": {}}) is None


def test_the_new_build_goes_to_v11_and_the_check_reads_it():
    bx = load("build_network_explorer")
    assert bx.OUT_DEFAULT == ROOT / "manuscript_v11/network_explorer"
    mjs = (ROOT / "scripts/revision/check_network_explorer.mjs").read_text()
    assert '"manuscript_v11/network_explorer/network_explorer.html"' in mjs
    assert "nodes_sha256" in mjs and "std_units_sha256" in mjs
    gx = load("export_network_graphml")
    assert gx.EXPLORER == ROOT / "manuscript_v11/network_explorer"


def test_the_page_names_units_as_standardized_and_says_how():
    page = (ROOT / "scripts/revision/network_explorer_template.html").read_text()
    assert "labeling unit" not in page  # the v10 term for the cleaned units
    assert "Matching route" not in page  # a standardized unit merges units of several routes
    assert "standardized within its institution" in page
    assert "same after normalizing case, punctuation, abbreviations" in page
    assert "written forms" in page
    assert "D.units.route" not in page


def test_graphml_of_standardized_units(tmp_path):
    gx = load("export_network_graphml")
    data = tmp_path / "data"
    data.mkdir()
    pd.DataFrame(
        {
            "window": ["2016-2025"] * 2,
            "std_unit_id": ["suA", "suC"],
            "n_publications": [4, 2],
            "community": [0, 0],
            "x": [1, 2],
            "y": [3, 4],
            "x_by_institution": [0, 0],
            "y_by_institution": [0, 0],
        }
    ).to_parquet(data / "unit_nodes.parquet")
    pd.DataFrame(
        {
            "window": ["2016-2025"],
            "unit_a": ["suA"],
            "unit_b": ["suC"],
            "weight": [1.5],
            "n_publications": [2],
        }
    ).to_parquet(data / "unit_ties.parquet")
    pd.DataFrame(
        {
            "std_unit_id": ["suA", "suC"],
            "institution_id": ["I1", "I2"],
            "country_code": ["US", "CN"],
            "std_domain": ["V08", "V03"],
            "n_units": [3, 1],
            "n_names": [2, 1],
            "institution_itself": [False, False],
            "site_split": [False, False],
            "pooled_pubs": [4, 2],
            "text": ["Department of Medicine", "Department of Statistics"],
            "text_status": ["kept", "kept"],
            "written_forms": [json.dumps(["Department of Medicine", "Dept. of Medicine"]), "[]"],
        }
    ).to_parquet(data / "units.parquet")
    [(name, g)] = list(gx.unit_graphs(data))
    assert name == "units_2016_2025.graphml"
    assert g.graph["node_kind"] == "standardized_unit"
    assert g.nodes["suA"]["n_units"] == 3 and g.nodes["suA"]["std_domain"] == "V08"
    assert json.loads(g.nodes["suA"]["written_forms"])[1] == "Dept. of Medicine"
    assert g.edges["suA", "suC"]["weight"] == 1.5


def test_the_unit_level_run_table_is_read_at_its_own_level_and_under_network_v2_1_names():
    """Fault (30 Nov 2026): the run's network_by_window.csv holds every level (four rows per
    window) and names the node count n_nodes."""
    bx = load("build_network_explorer")
    t = pd.DataFrame(
        {
            "level": ["institutions", "standardized_units", "institution_domain"],
            "window": ["2016-2019"] * 3,
            "n_nodes": [3213, 6331, 5000],
            "n_units_not_node": [0, 1, 2],
        }
    )
    got = bx.run_names(t)
    assert len(got) == 1 and int(got["n_institutions"].iloc[0]) == 6331
    assert "n_units_unidentified" in got.columns and "n_nodes" not in got.columns
    untouched = bx.run_names(t.drop(columns="level"))
    assert len(untouched) == 3


# --------------------------------------------------------------------------------------
# Names shown for standardized units (v11 review, 30 Nov 2026). Fault: rule S2 took an author's
# name as the unit name in 14 standardized units (a bare "<Forename> [Initial] <Surname>", a name
# before "Department of ...", a name after an opening quote) and display_unit_text did not catch
# it; and it removed places and acronyms in parentheses as surnames ("(Shenzhen)", "(Inserm)"),
# so two units of one institution showed one name. All names below are invented.
# --------------------------------------------------------------------------------------

AUTHORS = ne.person_names_from_authors(
    ["Quent, Alma", "Varnick, Bodo R", "Ellingham-Tor, Carys", "Kong, Hong", "Trueta, Josep",
     "Quentworth, Dana", "The Example Study Group"],
    ["Quent A", "Varnick BR", "Lorrimer J"],
)  # fmt: skip


def test_author_names_are_read_folded_from_pubmed_full_and_short_names():
    assert ("alma", "quent") in AUTHORS.pairs
    assert ("bodo", "varnick") in AUTHORS.pairs  # the initial is not part of the forename
    assert ("carys", "ellingtor") not in AUTHORS.pairs
    assert ("carys", "ellinghamtor") in AUTHORS.pairs  # hyphenated surname, letters only
    assert "lorrimer" in AUTHORS.surnames  # from a short name
    assert not any("study" in s for _f, s in AUTHORS.pairs)  # a collective author is no person
    assert "bodovarnick" in AUTHORS.full_names()


def test_a_bare_author_name_is_withheld():
    for name in ("Alma Quent", "Bodo R Varnick", "Bodo R. Varnick", "Carys Ellingham-Tor"):
        assert ne.display_unit_text(name, AUTHORS) == ("", "withheld")
    for name in ("Alma Quent", "Bodo R Varnick", "Carys Ellingham-Tor"):
        assert ne.display_unit_text(name) == (name, "kept")  # rules v2 as they read it
    # a place is never a forename and a surname
    assert ne.display_unit_text("Hong Kong", AUTHORS) == ("Hong Kong", "kept")


def test_an_author_name_before_a_unit_word_is_cut():
    got = ne.shown_unit_text("Alma Quent Department of Cardiothoracic Surgery", AUTHORS)
    assert got == ("Department of Cardiothoracic Surgery", "edited", True)
    assert ne.display_unit_text("Bodo R. Varnick Division of Nephrology", AUTHORS)[0] == (
        "Division of Nephrology"
    )


def test_a_trailing_quoted_author_name_is_cut():
    got = ne.display_unit_text('Experimental Medicine Department "Alma Quent', AUTHORS)
    assert got == ("Experimental Medicine Department", "edited")


def test_eponyms_stay():
    for kept in (
        "Dr. Josep Trueta Hospital",
        "Josep Trueta University Hospital",
        "Ines Marlow School of Medicine",  # not an author of the unit's publications
        'Department of Medicine "Ines Marlow"',
    ):
        assert ne.display_unit_text(kept, AUTHORS) == (kept, "kept")


def test_places_acronyms_and_words_in_parentheses_are_not_surnames():
    places = frozenset({ne._place_key("Shenzhen"), ne._place_key("Alberta")})
    for kept in ("School of Public Health (Shenzhen)", "Ministry of Health (Alberta)"):
        assert ne.display_unit_text(kept, AUTHORS, places) == (kept, "kept")
        assert ne.display_unit_text(kept, None, places) == (kept, "kept")
    own = frozenset({ne.fold_name("INSERM")})
    t = "National Institute of Health and Medical Research (Inserm)"
    assert ne.display_unit_text(t, None, frozenset(), own) == (t, "kept")
    # with the authors, a word that is no author's surname stays
    for kept in ("BPhty (Hons)", "Example College of Engineering (Autonomous)",
                 "Departamento de Immunologia (Microbiologia I)"):  # fmt: skip
        assert ne.display_unit_text(kept, AUTHORS) == (kept, "kept")
    # a surname tag of an author is still removed, with or without the authors
    tag = "Institute of Health Policy, Management and Evaluation (Quentworth)"
    assert ne.shown_unit_text(tag, AUTHORS, places) == (
        "Institute of Health Policy, Management and Evaluation",
        "edited",
        True,
    )
    assert ne.display_unit_text(tag)[0] == "Institute of Health Policy, Management and Evaluation"
    # rules v2 read "(Shenzhen)" as a surname; the default is unchanged
    got = ne.display_unit_text("School of Public Health (Shenzhen)")[0]
    assert got == "School of Public Health"


def _shown(labels, texts, persons, itself=None):
    n = len(labels)
    return pd.DataFrame(
        {
            "std_unit_id": [f"su{i}" for i in range(n)],
            "inst": [0] * n,
            "institution_itself": itself or [False] * n,
            "text": texts,
            "text_status": [
                "kept" if t == lab else "edited" for t, lab in zip(texts, labels, strict=True)
            ],
            "person_removed": persons,
        }
    )


def test_two_units_of_one_institution_may_not_show_one_name_made_from_two():
    bx = load("build_network_explorer")
    labels = ["School of Public Health", "School of Public Health (Shenzhen)"]
    args = (pd.Series(["Example University"]), np.array(["I1"]), AUTHORS, {}, frozenset())
    su = _shown(labels, ["School of Public Health"] * 2, [False, False])
    with pytest.raises(bx.BuildError, match="show one name"):
        bx.check_shown_names(su, labels, [[], []], *args)
    # the same unit written with and without an author's surname tag
    labels = ["Example Institute", "Example Institute (Quentworth)"]
    su = _shown(labels, ["Example Institute"] * 2, [False, True])
    allowed, _kept = bx.check_shown_names(su, labels, [[], []], *args)
    assert allowed == [["su0", "su1"]]
    # one name in two cases ("NIVEL", "Nivel") is a standardization case, not a display one
    labels = ["NIVEL (Example Institute)", "Nivel (Example Institute)"]
    su = _shown(labels, labels, [False, False])
    assert bx.check_shown_names(su, labels, [[], []], *args)[0] == []


def test_the_build_refuses_an_author_name_and_lists_the_eponyms_it_keeps():
    bx = load("build_network_explorer")
    texts = ["Alma Quent", "Josep Trueta School of Medicine", "Hong Kong"]
    su = _shown(texts, texts, [False] * 3)
    own = {"su0": AUTHORS, "su1": ne.person_names_from_authors(["Quent, Alma"])}
    args = (pd.Series(["Example University"]), np.array(["I1"]), AUTHORS)
    places = frozenset({ne._place_key("Hong Kong")})
    with pytest.raises(bx.BuildError, match="name of an author"):
        bx.check_shown_names(su, texts, [[], [], []], *args, own, places)
    su = su.iloc[1:].reset_index(drop=True)
    _a, kept = bx.check_shown_names(su, texts[1:], [[], []], *args, own | {"su0": own["su1"]},
                                    places)  # fmt: skip
    reasons = {(i, fi): r for i, fi, _d, r in kept}
    assert reasons[(0, -1)] == "no author of the unit's publications"
    assert reasons[(1, -1)] == "a place"
    digests = {bx.name_sha(k) for k in AUTHORS.full_names()}
    assert all(d in digests for _i, _f, d, _r in kept)


def test_a_unit_that_is_the_institution_itself_shows_the_institutions_name():
    src = (ROOT / "scripts/revision/build_network_explorer.py").read_text()
    assert "texts.append(inst_name.iloc[g])" in src
    mjs = (ROOT / "scripts/revision/check_network_explorer.mjs").read_text()
    assert "D.units.text[u] !== D.inst.nm[D.units.inst[u]]" in mjs


def test_the_page_check_folds_and_spans_names_as_the_build_does():
    """check_network_explorer.mjs re-implements name_spans and name_key; run its code on the
    same texts and compare."""
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("node is not installed")
    mjs = (ROOT / "scripts/revision/check_network_explorer.mjs").read_text()
    start, end = mjs.index("const INITIAL"), mjs.index("const authorDigests")
    texts = [
        "Alma Quent Department of Cardiothoracic Surgery",
        'Experimental Medicine Department "Alma Quent',
        "Department of Medicine, José Ruiz-Peña, Hospital Example; Bodo R. Varnick",
        "Ines Marlow School of Medicine",
        "Søren Ålund",
    ]
    code = mjs[start:end] + (
        f"console.log(JSON.stringify({json.dumps(texts)}.map((t) => "
        "nameSpans(t).map((s) => [s, nameKey(s)]))));"
    )
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True)
    want = [[[s, ne.name_key(s)] for s in ne.name_spans(t)] for t in texts]
    assert json.loads(out.stdout) == want


def test_the_page_uses_the_standard_terms_for_self_units_and_registries():
    page = (ROOT / "scripts/revision/network_explorer_template.html").read_text()
    for gone in ("naming no department", "No department named", "with a field",
                 "Units that name no department", "ROR registry", "Local registry",
                 "project's local registry", "run’s three labels", '" pubs · "'):  # fmt: skip
        assert gone not in page, gone
    for there in ("naming only the institution", "Only the institution named",
                  "Units coded V23 (unit not specified) are not listed.",
                  "Local identifier (no ROR record)", "by a local identifier we assigned",
                  "the three funding categories", "<dt>Unit-level run</dt>",
                  "<dt>Standardization rules</dt>", 'plural(V.p[li], "pub", "pubs")'):  # fmt: skip
        assert there in page, there
