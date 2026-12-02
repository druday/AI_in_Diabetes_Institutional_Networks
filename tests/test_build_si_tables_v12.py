"""Tests of scripts/revision/build_si_tables_v12.py: main-text Table 4 in two panels, the twelve
Supplementary Tables of v12, and the numbering, splicing and renumbering of the supplementary
items.

Each test comes from a fault the v12 build could carry: a value of Table 4 that differs from
v11's Table 6 or from the specification; a dash, an empty cell or a plus sign in a main table; a
dagger on the wrong row; a retired word ("null model", "size-matched", "paper size", "affiliation
strings", "transitivity" alone) in a title, header or note; a note that still points to v11's
main Table 6 or Fig. 1d; the percentile range expected by chance missing for a level; a range
that prints as "5.49 (5.49–5.49)"; a new table block put between two tables, which shifts every
later number while the text cites the old ones; a block spliced into another table's markers; a
citation list misread ("Supplementary Table 5, 12 of which"); a note left with a figure's old
number after renumbering; a legend or a note's body left behind when its heading moves; a number
rewritten inside a comment that records another version; a v12 build that writes into
manuscript_v11/. Tests that need the saved outputs or the manuscript folders skip without them.
"""

import importlib.util
import io
import json
import math
import re
import shutil
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "outputs_v2/analysis_v2_1/institutions_validated"
UNITS = ROOT / "outputs_v2/analysis_v2_1/units_std_v2"
CLOSE = ROOT / "outputs_v2/analysis_v2_1/units_std_v2_close_merged"
V11 = ROOT / "manuscript_v11"
V12 = ROOT / "manuscript_v12"
HAVE = (
    all((p / "MANIFEST.json").exists() for p in (RUN, UNITS, CLOSE))
    and (ROOT / "outputs_v2/checks_v2_1/score/results.json").exists()
    and (ROOT / "outputs_v2/unit_std/v2/check/score.json").exists()
    and (V11 / "references.json").exists()
)
HAVE_V11_DOCS = all(
    (V11 / f).exists() for f in ("main_text.md", "methods_main.md", "supplementary_information.md")
)
needs_outputs = pytest.mark.skipif(not HAVE, reason="needs the saved outputs of the revision")
needs_v11_docs = pytest.mark.skipif(
    not (HAVE and HAVE_V11_DOCS), reason="needs the saved outputs and manuscript_v11/"
)
MINUS, EN, DAGGER = "−", "–", "†"


def _load():
    path = ROOT / "scripts/revision/build_si_tables_v12.py"
    spec = importlib.util.spec_from_file_location("build_si_tables_v12_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


b12 = _load()
v11 = b12.v11


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    """A manuscript folder outside the repository, with v11's reference list."""
    root = tmp_path_factory.mktemp("v12") / "manuscript_v12"
    root.mkdir()
    shutil.copy2(V11 / "references.json", root / "references.json")
    return b12.Folder(root)


@pytest.fixture(scope="module")
def built(folder):
    return b12.build_all(folder)


@pytest.fixture(scope="module")
def full(built):
    return built.tables["sensitivity"].df


# --------------------------------------------------------------------------------------------
# Words and number forms


def test_unsigned_drops_the_plus_sign_and_keeps_the_minus_sign():
    assert b12.unsigned("+2.9 (+0.2 to +5.6)") == "2.9 (0.2 to 5.6)"
    assert b12.unsigned(f"{MINUS}4.7 ({MINUS}8.9 to +0.2)") == f"{MINUS}4.7 ({MINUS}8.9 to 0.2)"
    assert b12.unsigned("0.976 (0.959–0.995)") == "0.976 (0.959–0.995)"
    # a plus that is not a sign stays
    assert b12.unsigned("ROR + local") == "ROR + local"


@pytest.mark.parametrize(
    "text",
    [
        "Position against the null model",
        "the null-model band",
        "Size-matched change in the largest component",
        "Samples of equal size: 2,000 publications",
        "each measure at a common size",
        "adjusted for paper size",
        "Affiliation units per publication",
        "Affiliation strings as nodes",
        "Affiliation text as nodes",
        "the LCC share",
        "Largest connected component, % of nodes",
        "Primary analysis, institutions",
        "two co-primary levels",
    ],
)
def test_retired_words_fail(text):
    with pytest.raises(SystemExit, match="retired"):
        b12.check_terms(text, "x")


def test_the_terms_of_v12_pass():
    b12.check_terms(
        "Raw affiliation text as nodes; expected by chance; equal-size samples; units per "
        "publication; raw-affiliation-text networks; largest component; main analysis; "
        "clustering (transitivity), then clustering and mean local clustering",
        "x",
    )


def test_clustering_carries_its_gloss_on_first_use_only():
    with pytest.raises(SystemExit, match="first use"):
        b12.check_terms("Clustering above; clustering (transitivity) below", "x")
    with pytest.raises(SystemExit, match="first use"):
        b12.check_terms("Clustering (transitivity); clustering (transitivity)", "x")
    with pytest.raises(SystemExit, match="outside"):
        b12.check_terms("Transitivity, full period", "x")
    # mean local clustering is another measure and needs no gloss
    b12.check_terms("Mean local clustering, full period", "x")


def test_pointers_to_the_main_text_name_items_of_v12():
    b12.check_main_pointers("main-text Table 4; Main-text Table 2; main-text Fig. 1b,c", "x")
    b12.check_main_pointers("Supplementary Table 9 and Supplementary Fig. 5a", "x")
    with pytest.raises(SystemExit, match="not a display item"):
        b12.check_main_pointers("(main-text Table 6)", "x")
    with pytest.raises(SystemExit, match="not a display item"):
        b12.check_main_pointers("main-text Fig. 5", "x")
    # fault of v10: a bare "Table 3" inside the SI reads as Supplementary Table 3
    with pytest.raises(SystemExit, match="neither"):
        b12.check_main_pointers("are in Table 3, and", "x")


def test_position_words_name_the_windows_that_differ():
    w = ["2019", "2020-2021", "2022-2023", "2024", "2025"]
    below, above = dict.fromkeys(w, "below"), dict.fromkeys(w, "above")
    assert b12.position_words(below, above, w, "window") == (
        "Largest component below, clustering above, every window"
    )
    tr = above | {"2024": "below", "2025": "inside"}
    assert b12.position_words(below, tr, w, "window") == (
        "Largest component below, every window; clustering above in 3 of 5 windows "
        "(below in 2024; inside the range in 2025)"
    )
    with pytest.raises(SystemExit):
        b12.position_words({"2025": "below"}, tr, w, "window")


def test_a_range_whose_two_percentiles_print_alike_takes_more_places():
    """Fault: at the unit level the randomized networks barely move the mean number of partners,
    and the row read "5.49 (5.49–5.49)"."""
    tight = [(5.490760, 5.492655), (7.150850, 7.152468), (7.834688, 7.836165)]
    assert b12.extra_places("mean_partners", tight) == 1
    assert b12.with_range("mean_partners", 5.491893, *tight[0], 1) == "5.492 (5.491–5.493)"
    # every period of a row takes the same number of places
    assert b12.with_range("mean_partners", 7.835500, *tight[2], 1) == "7.835 (7.835–7.836)"
    wide = [(8.303766, 8.339247)]
    assert b12.extra_places("mean_partners", wide) == 0
    assert b12.with_range("mean_partners", 8.322761, *wide[0]) == "8.32 (8.30–8.34)"
    assert b12.extra_places("repeat_edge_share", [(0.0, 0.000345)]) == 1
    assert b12.with_range("repeat_edge_share", 0.000139, 0.0, 0.000345, 1) == "0.01 (0.00–0.03)"
    assert b12.with_range("n_components", 289.4, 262, 314) == "289 (262–314)"
    assert b12.with_range("lcc_share", 0.873, 0.860, 0.887) == "87.3 (86.0–88.7)"


# --------------------------------------------------------------------------------------------
# Main-text Table 4

# the rows of the specification (docs/revision/V12_BUILD_SPEC.md, section 2), with v11's values
SPEC_A = [
    ("Institutions, main analysis", "86.8", "2.9 (0.2 to 5.6)"),
    ("Institutions with a ROR record only", "87.3", "3.6 (1.0 to 6.3)"),
    ("Institutions merged into their parent organization", "87.1", "1.8 (−0.9 to 4.5)"),
    (
        "Institutions, without the five publications with 50 or more affiliations",
        "86.8",
        "2.8 (0.02 to 5.5)",
    ),
    ("Institutions, 2019–2025 only", "86.8", "−0.7 (−8.2 to 6.2)†"),
    ("Standardized units, main analysis", "31.7", "−3.0 (−9.4 to 3.7)"),
    ("Standardized units, close pairs merged", "43.4", "−6.8 (−12.7 to −1.0)"),
    ("Standardized units, 2019–2025 only", "31.7", "0.8 (−4.0 to 7.4)†"),
    ("Institution × domain as nodes", "68.5", "1.6 (−2.7 to 5.8)"),
    ("Raw affiliation text as nodes", "5.2", "1.8 (0.3 to 3.8)"),
]
SPEC_B = [
    (
        "Main analysis (adjusted for units and institutions per publication)",
        "0.976 (0.959–0.995)",
        "−4.7 (−8.9 to 0.2)",
    ),
    ("Adjusted for units per publication only", "0.977 (0.960–0.997)", "−4.8 (−9.0 to 0.2)"),
    ("2019–2025 only", "0.988 (0.965–1.012)", "−1.2 (−4.1 to 2.0)†"),
    (
        "Without the five publications with 50 or more affiliations",
        "0.977 (0.961–0.996)",
        "−4.8 (−9.4 to −0.1)",
    ),
    ("Without retracted publications", "0.977 (0.958–0.996)", "−5.1 (−9.8 to −0.3)"),
    ('Without units coded "unit not specified"', "0.960 (0.943–0.978)", "−7.8 (−12.2 to −3.4)"),
    (
        '"Unit not specified" units at healthcare institutions counted as general and internal '
        "medicine",
        "0.975 (0.958–0.995)",
        "−5.1 (−9.4 to −0.3)",
    ),
    ("13 broader labels", "0.968 (0.951–0.986)", "−5.1 (−9.7 to −0.1)"),
    ("Merged specialties", "0.977 (0.961–0.997)", "−3.7 (−8.0 to 1.2)"),
    ("Eight analysis groups", "0.976 (0.959–0.994)", "−3.9 (−8.7 to 1.4)"),
]
SPEC_HEAD_A = [
    "a, Network connectivity",
    "In the largest component in 2025, %",
    "Change from 2016–2019 to 2025 in equal-size samples, percentage points "
    "(2.5th–97.5th percentiles)",
]
SPEC_HEAD_B = [
    "¶ b, Interdisciplinarity (publications spanning three or more domains)",
    "Odds ratio per year (95% CI)",
    "Difference between 2025 and 2016, percentage points (95% CI)",
]


@needs_outputs
def test_table4_is_the_table_of_the_specification(built):
    t4 = built.table4
    assert list(t4.columns) == SPEC_HEAD_A
    rows = [tuple(r) for r in t4.itertuples(index=False)]
    assert rows[: len(SPEC_A)] == SPEC_A
    assert list(rows[len(SPEC_A)]) == SPEC_HEAD_B
    assert rows[len(SPEC_A) + 1 :] == SPEC_B


@needs_outputs
def test_table4_csv_follows_the_conventions_of_the_main_tables(built):
    """Line 1 is the header; panel b's header is the one row that starts with the pilcrow and a
    space; no cell is empty, a dash or words in place of a number; true minus signs."""
    text = b12.csv_text(built.table4)
    back = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
    assert back.shape == (21, 3) and list(back.columns) == SPEC_HEAD_A
    first = list(back.iloc[:, 0])
    assert [i for i, v in enumerate(first) if v.startswith("¶ ")] == [10]
    assert not any(v.startswith("§") for v in first)
    cells = [str(v) for v in back.to_numpy().ravel()]
    assert all(v.strip() for v in cells)
    assert not any(v in {EN, "-", "—", "not computed", "not applicable"} for v in cells)
    assert "+" not in text and "As the main analysis" not in text
    assert "-" not in "".join(v for v in cells if re.match(r"^[\d−]", v))
    daggered = [first[i] for i in range(len(back)) if back.iloc[i, 2].endswith(DAGGER)]
    assert daggered == [
        "Institutions, 2019–2025 only",
        "Standardized units, 2019–2025 only",
        "2019–2025 only",
    ]
    assert DAGGER not in "".join(back.iloc[:, 1])


@needs_outputs
def test_table4_values_are_those_of_v11_table6(built):
    """Every value that v11's main Table 6 held is kept, without the plus sign; the comparison
    is with the saved v11 table when it is there, and with a fresh v11 build."""
    t6, _ = v11.main_table6(v11.Inputs())
    saved = V11 / "tables_main/table6_sensitivity.csv"
    if saved.exists():
        assert saved.read_text() == v11.csv_text(t6)
    by6 = t6.set_index(v11.T6_ANALYSIS)
    t4 = built.table4.set_index(b12.T4_A_HEAD[0])
    back = {new: old for old, new in b12.ROW_NAMES.items()}
    for label, src in b12.T4_A_ROWS:
        if src == b12.S_2019_UNITS:
            continue
        old = by6.loc[back[src]]
        assert t4.loc[label, b12.T4_A_HEAD[1]] == old[v11.T6_LCC], label
        assert t4.loc[label, b12.T4_A_HEAD[2]].rstrip(DAGGER) == b12.unsigned(old[v11.T6_SM])
    for label, src in b12.T4_B_ROWS:
        if src == b12.UNITS_ONLY:
            continue
        old = by6.loc[back[src]]
        assert t4.loc[label, b12.T4_A_HEAD[1]] == old[v11.T6_OR], label
        assert t4.loc[label, b12.T4_A_HEAD[2]].rstrip(DAGGER) == b12.unsigned(old[v11.T6_DIFF])


@needs_outputs
def test_the_two_values_new_to_the_table_are_read_from_their_outputs(built):
    """The 2019-2025 change at the standardized-unit level and the model adjusted for units per
    publication only were not cells of v11's Table 6."""
    t4 = built.table4.set_index(b12.T4_A_HEAD[0])
    d = pd.read_csv(UNITS / "a2_structure/subsample_differences.csv", dtype=str)
    r = d[
        (d.level == "standardized_units")
        & (d.family == "s01")
        & (d.window_from == "2019")
        & (d.window_to == "2025")
        & (d.metric == "lcc_share")
    ]
    assert len(r) == 1
    est, lo, hi = (100 * float(r.iloc[0][c]) for c in ("mean_difference", "p2_5", "p97_5"))
    assert t4.loc[b12.S_2019_UNITS, b12.T4_A_HEAD[2]] == (
        f"{est:.1f} ({lo:.1f} to {hi:.1f})".replace("-", MINUS) + DAGGER
    )
    nw = pd.read_csv(UNITS / "a3_network/network_by_window.csv", dtype=str)
    lcc = nw[(nw.level == "standardized_units") & (nw.family == "s01") & (nw.window == "2025")]
    assert t4.loc[b12.S_2019_UNITS, b12.T4_A_HEAD[1]] == f"{100 * float(lcc.lcc_share.iloc[0]):.1f}"
    u = json.loads((RUN / "a6_size_units_only/trend.json").read_text())
    odds = (
        f"{u['year_linear_odds_ratio']:.3f} ({math.exp(u['year_linear_boot_lo']):.3f}{EN}"
        f"{math.exp(u['year_linear_boot_hi']):.3f})"
    )
    assert t4.loc[b12.UNITS_ONLY, b12.T4_A_HEAD[1]] == odds
    # the same model as the row of v8's sensitivity table
    v8row = b12.v8.table6_sensitivity(v11.Inputs()).df
    v8row = v8row[v8row.Analysis == "Paper size only in the interdisciplinarity model"].iloc[0]
    assert v8row[b12.v9.V8_OR] == odds
    assert b12.unsigned(v8row[b12.v9.V8_DIFF]) == t4.loc[b12.UNITS_ONLY, b12.T4_A_HEAD[2]]


@needs_outputs
def test_window_cells_rebuild_the_rows_v11_computed(full):
    """The reader of the 2019-2025 windows gives v11's cells for the rows v11 computed, at both
    levels and for both families of windows, so the new row is computed and written as they are."""
    inp = v11.Inputs()
    by = full.set_index(b12.S_ANALYSIS)
    cols = [b12.S_LCC, b12.S_POS, b12.S_CHANGE]
    cases = [
        (b12.S_MAIN_INST, b12.RUN_REL, None, "period", "main", b12.PERIODS, "period"),
        (
            b12.S_MAIN_UNITS,
            b12.UNITS_REL,
            "standardized_units",
            "period",
            "main",
            b12.PERIODS,
            "period",
        ),
        (
            b12.S_INST_DOMAIN,
            b12.UNITS_REL,
            "institution_domain",
            "period",
            "main",
            b12.PERIODS,
            "period",
        ),
        (
            b12.S_2019,
            b12.RUN_REL,
            None,
            "s01",
            "s01",
            b12.windows_2019(inp, b12.RUN_REL, None),
            "window",
        ),
    ]
    for row, run, level, family, variant, windows, noun in cases:
        cells = b12.window_cells(inp, run, level, family, variant, windows, noun)
        assert [cells[c] for c in cols] == list(by.loc[row, cols]), row


def test_check_table4_fails_on_a_dash_a_misplaced_dagger_or_a_lost_second_header():
    rows = [[label, "86.8", "2.9 (0.2 to 5.6)"] for label, _ in b12.T4_A_ROWS]
    rows.append([b12.SECOND_HEADER + b12.T4_B_HEAD[0], *b12.T4_B_HEAD[1:]])
    rows += [[label, "0.976 (0.959–0.995)", "−4.7 (−8.9 to 0.2)"] for label, _ in b12.T4_B_ROWS]
    for r in rows:
        if "2019–2025 only" in r[0]:
            r[2] += DAGGER
    good = pd.DataFrame(rows, columns=b12.T4_A_HEAD)
    b12.check_table4(good)
    for row, col, value, message in (
        (0, 2, EN, "not a value"),
        (0, 1, "", "not a value"),
        (3, 2, "+2.8 (+0.02 to +5.5)", "not a value"),
        (11, 1, "As the main analysis; does not depend on the nodes", "not a value"),
        (0, 2, "2.9 (0.2 to 5.6)" + DAGGER, "dagger"),
        (4, 2, "−0.7 (−8.2 to 6.2)", "dagger"),
        (10, 0, "b, Interdisciplinarity", "second header"),
        (0, 0, "Institutions, main analysis of 2016-2025", "hyphen"),
        (1, 2, "-3.6 (1.0 to 6.3)", "not a value"),
    ):
        bad = good.copy()
        bad.iloc[row, col] = value
        with pytest.raises(SystemExit, match=message):
            b12.check_table4(bad)


@needs_outputs
def test_table4_sources_name_every_row_and_the_sample_sizes(built):
    text = built.sources
    for label, _ in [*b12.T4_A_ROWS, *b12.T4_B_ROWS]:
        assert f"| {label} |" in text
    assert "1,000 samples of 2,000 publications per period" in text
    assert "720 publications per window" in text
    assert "units_std_v2_close_merged" in text and "a6_size_units_only/trend.json" in text
    assert b12.SCRIPT_REL in text


# --------------------------------------------------------------------------------------------
# The Supplementary Table of settings and full results


@needs_outputs
def test_full_table_keeps_v11_table6_and_names_the_raw_affiliation_text(full):
    t6, _ = v11.main_table6(v11.Inputs())
    assert list(full.columns) == b12.S_COLUMNS and len(full.columns) == 11
    assert len(full) == len(t6) + 1 == 17
    kept = full[full[b12.S_ANALYSIS] != b12.S_2019_UNITS].reset_index(drop=True)
    assert list(kept[b12.S_ANALYSIS]) == [b12.ROW_NAMES[a] for a in t6[v11.T6_ANALYSIS]]
    assert b12.S_RAW == "Raw affiliation text as nodes" and b12.S_RAW in set(kept[b12.S_ANALYSIS])
    for old, new in b12.COLUMN_NAMES.items():
        if old in (v11.T6_LCC, v11.T6_PUBS, v11.T6_DOMAINS):
            assert list(kept[new]) == list(t6[old]), new
        if old in (v11.T6_SM, v11.T6_OR, v11.T6_DIFF):
            want = [b12.AS_MAIN if v == v11.AS_PRIMARY else b12.unsigned(v) for v in t6[old]]
            assert list(kept[new]) == want, new
    words = (("transitivity", "clustering"), ("the band", "the range"))
    pos = [v.replace(*words[0]).replace(*words[1]) for v in t6[v11.T6_POS]]
    assert list(kept[b12.S_POS]) == pos
    assert list(full[b12.S_CATEGORY][:2]) == ["Main analysis"] * 2
    assert list(dict.fromkeys(full[b12.S_CATEGORY])) == [
        "Main analysis",
        "Network nodes",
        "Publications and years",
        "Domain assignment",
    ]


@needs_outputs
def test_the_added_row_stands_under_2019_2025_and_reports_no_interdisciplinarity(full):
    names = list(full[b12.S_ANALYSIS])
    i = names.index(b12.S_2019)
    assert names[i + 1] == b12.S_2019_UNITS
    row = full.iloc[i + 1]
    assert row[b12.S_CATEGORY] == "Publications and years"
    assert row[b12.S_PUBS] == "Network series, 2019–2025"
    assert row[b12.S_NODES] == full.set_index(b12.S_ANALYSIS).loc[b12.S_MAIN_UNITS, b12.S_NODES]
    assert row[b12.S_OR] == row[b12.S_DIFF] == b12.AS_2019
    assert row[b12.S_POS] == (
        "Largest component below, every window; clustering above in 3 of 5 windows "
        "(below in 2024 and 2025)"
    )
    bad = full.copy()
    bad.loc[bad[b12.S_ANALYSIS] == b12.S_2019_UNITS, b12.S_OR] = b12.DASH
    with pytest.raises(SystemExit, match="dashes differ"):
        b12.check_full(bad)


@needs_outputs
def test_check_full_fails_on_a_plus_sign_a_moved_main_row_or_an_analysis_code(full):
    b12.check_full(full)
    plus = full.copy()
    plus.loc[0, b12.S_CHANGE] = "+2.9 (+0.2 to +5.6)"
    with pytest.raises(SystemExit, match="plus sign"):
        b12.check_full(plus)
    moved = pd.concat([full.iloc[[1, 0]], full.iloc[2:]], ignore_index=True)
    with pytest.raises(SystemExit, match="two main rows"):
        b12.check_full(moved)
    coded = full.copy()
    coded.loc[2, b12.S_WHY] = "Variant s06 of the run"
    with pytest.raises(SystemExit, match="analysis code"):
        b12.check_full(coded)
    result = full.copy()
    result.loc[result[b12.S_ANALYSIS] == b12.S_CLOSE, b12.S_DIFF] = "−4.7 (−8.9 to 0.2)"
    with pytest.raises(SystemExit, match="changes only the nodes"):
        b12.check_full(result)


@needs_outputs
def test_every_value_of_table4_is_in_the_full_table_or_its_note(built, full):
    cells = set(map(str, full.to_numpy().ravel()))
    note = " ".join(
        b12.renumber_note(c, b12.Numbering(dict(b12.SLUG_BASE)))
        for c in built.tables["sensitivity"].caption
    )
    for row in built.table4.itertuples(index=False):
        if str(row[0]).startswith("¶ "):
            continue
        for v in row[1:]:
            v = str(v).rstrip(DAGGER)
            if row[0] == b12.UNITS_ONLY:
                est, interval = re.fullmatch(r"(\S+) \((.+)\)", v).groups()
                assert est in note and interval in note
            else:
                assert v in cells, (row[0], v)
    assert "720 publications per window" in note and "2,000 publications per period" in note
    assert "Supplementary Note 1" in note and "Supplementary Data 8 and 10" in note


# --------------------------------------------------------------------------------------------
# The Supplementary Tables


@needs_outputs
def test_twelve_tables_under_fixed_names_with_the_new_ones_last(built):
    assert list(built.tables) == list(b12.BASE_TABLES.values())
    assert list(b12.BASE_TABLES) == list(range(1, 13))
    assert b12.NEW_TABLES == ["sensitivity", "regions"]
    titles = {s: t.title for s, t in built.tables.items()}
    assert titles["sensitivity"] == "Sensitivity analyses: settings and full results"
    assert titles["regions"] == "Publications by WHO region and period"
    assert titles["levels"].startswith("Sensitivity analyses: network measures by period at four")
    assert titles["network"].startswith("Network measures by period for institutions and stand")
    assert titles["cohort"] == "Cohort derivation and exclusions"
    assert titles["participation"].startswith("Institutions and standardized units by period:")


@needs_outputs
def test_every_table_uses_the_terms_of_v12_and_points_to_v12_items(built):
    numbering = b12.Numbering(dict(b12.SLUG_BASE))
    for slug, t in built.tables.items():
        text = " ".join([t.title, *t.df.columns, *map(str, t.df.to_numpy().ravel()), *t.caption])
        b12.check_terms(text, slug)
        b12.check_main_pointers(text, slug)
        block = b12.render(t, numbering)
        assert not re.search(r"\bs(?:0[1-9]|1[0-2])\b", re.sub(r"<!--.*?-->", "", block))
        for word in ("prespecified", "during revision", r"\bgate\b", r"\bplanned\b"):
            assert not re.search(word, text, re.I), (slug, word)
    hand = " ".join(built.tables["hand_check"].caption)
    assert "(main-text Table 4)" in hand and "Table 6" not in hand
    levels = " ".join(built.tables["levels"].caption)
    assert "main-text Table 4" in levels and "main-text Table 2 and Supplementary Table 2" in levels
    assert "Supplementary Fig. 7a" in levels and "Fig. 1d" not in levels


@needs_outputs
def test_network_table_gives_both_levels_by_chance_and_in_equal_size_samples(built):
    """Specification 3.3: for both levels and every period, the mean expected by chance with its
    2.5th-97.5th percentiles and the equal-size mean with its percentiles, for the largest
    component and for clustering; v11 gave them for both levels only in its four-level table."""
    df = built.tables["network"].df
    assert list(dict.fromkeys(df.Level)) == ["Institutions", "Standardized units"]
    counts = df.groupby("Level").size()
    assert counts["Institutions"] == counts["Standardized units"] == 26
    periods = [b12.wl(p) for p in b12.PERIODS]
    assert list(df.columns) == ["Level", "Measure", *periods]
    with_range = re.compile(r"[\d.,]+ \([\d.,]+–[\d.,]+\)")
    for level, noun in (("Institutions", "institutions"), ("Standardized units", "units")):
        d = df[df.Level == level]
        d = d.assign(Measure=d.Measure.str.replace(" (transitivity)", "", regex=False))
        d = d.set_index("Measure")
        for measure in (f"In the largest component, % of {noun}", "Clustering"):
            assert re.fullmatch(r"[\d.]+", d.loc[f"{measure}, {b12.FULL}", "2025"])
            for kind in (b12.BY_CHANCE, b12.EQUAL_SIZE):
                row = d.loc[f"{measure}, {kind}"]
                assert all(with_range.fullmatch(row[p]) for p in periods), (level, measure, kind)
    # the gloss stands once, on the first clustering row
    assert sum("(transitivity)" in m for m in df.Measure) == 1
    assert df[df.Measure.str.contains("Clustering")].Measure.iloc[0] == (
        "Clustering (transitivity), full period"
    )


@needs_outputs
def test_network_table_repeats_v11s_values_at_both_levels(built):
    """The institution rows are v11's Supplementary Table 2 and main Tables 2 and 3; the
    standardized-unit rows are v11's four-level table."""
    df = built.tables["network"].df
    periods = [b12.wl(p) for p in b12.PERIODS]
    inst = df[df.Level == "Institutions"].set_index("Measure")
    units = df[df.Level == "Standardized units"].set_index("Measure")
    inp = v11.Inputs()
    t2 = {t.number: t for t in v11.renumbered_v10_tables(inp)}[2].df.set_index("Measure")
    old = "null model mean (2.5th–97.5th percentile)", "size-matched mean (2.5th–97.5th percentile)"
    pairs = {
        f"Mean partners per institution, {b12.BY_CHANCE}": f"Partners per institution, mean, "
        f"{old[0]}",
        f"Mean partners per institution, {b12.EQUAL_SIZE}": f"Partners per institution, mean, "
        f"{old[1]}",
        f"Institutions with no partner, %, {b12.BY_CHANCE}": f"Institutions with no partner, %, "
        f"{old[0]}",
        f"In the largest component, % of institutions, {b12.EQUAL_SIZE}": "Largest connected "
        f"component, % of institutions, {old[1]}",
        f"Clustering, {b12.EQUAL_SIZE}": f"Transitivity, {old[1]}",
        f"Connected components, {b12.BY_CHANCE}": f"Connected components, {old[0]}",
        f"Mean local clustering, {b12.BY_CHANCE}": f"Mean local clustering, {old[0]}",
        f"Ties formed on two or more publications, %, {b12.BY_CHANCE}": "Ties formed on two or "
        f"more publications, %, {old[0]}",
        f"Components of two or more institutions, {b12.FULL}": "Components of two or more "
        "institutions, observed",
    }
    for ours, theirs in pairs.items():
        assert list(inst.loc[ours, periods]) == list(t2.loc[theirs, periods]), ours
    levels = v11.table3_levels(inp).df
    for level, block in (("Standardized units", units), ("Institutions", inst)):
        lv = levels[levels.Level == level].set_index("Measure")
        noun = "units" if level == "Standardized units" else "institutions"
        for ours, theirs in {
            f"In the largest component, % of {noun}, {b12.BY_CHANCE}": f"{v11.LCC_LABEL}, "
            f"{v11.NULL_LABEL}",
            f"In the largest component, % of {noun}, {b12.EQUAL_SIZE}": f"{v11.LCC_LABEL}, "
            f"{v11.SM_LABEL}",
            f"Clustering, {b12.BY_CHANCE}": f"Transitivity, {v11.NULL_LABEL}",
            f"Clustering, {b12.EQUAL_SIZE}": f"Transitivity, {v11.SM_LABEL}",
        }.items():
            assert list(block.loc[ours, periods]) == list(lv.loc[theirs, periods]), (level, ours)
    for name, table in (("table2_network_size.csv", None), ("table3_connectivity.csv", "Level")):
        path = V11 / "tables_main" / name
        if not path.exists():
            continue
        main = pd.read_csv(path, dtype=str)
        if table is None:
            m = main.set_index("Measure")
            assert list(inst.loc[f"Institutions, {b12.EQUAL_SIZE}", periods]) == list(
                m.loc["Institutions per 2,000 publications, mean (2.5th–97.5th percentile)"]
            )
            assert list(units.loc[f"Ties, {b12.EQUAL_SIZE}", periods]) == list(
                m.loc[
                    "Ties between standardized units per 2,000 publications, mean "
                    "(2.5th–97.5th percentile)"
                ]
            )
            assert list(units.loc[f"Standardized units, {b12.FULL}", periods]) == list(
                m.loc["Standardized units"]
            )
        else:
            m = main[main.Level == "Institutions"].set_index("Measure")
            assert list(
                inst.loc[f"In the largest component, % of institutions, {b12.BY_CHANCE}", periods]
            ) == list(
                m.loc[
                    "Largest connected component, % of institutions, null model mean "
                    "(2.5th–97.5th percentile)",
                    periods,
                ]
            )
            assert list(inst.loc[f"Institutions with no partner, %, {b12.FULL}", periods]) == list(
                m.loc["Institutions with no partner, %", periods]
            )


@needs_outputs
def test_network_table_unit_rows_are_read_from_the_unit_level_run(built):
    """The rows that no v11 table held for the standardized units, against the run's files."""
    df = built.tables["network"].df
    units = df[df.Level == "Standardized units"].set_index("Measure")
    nw = pd.read_csv(UNITS / "a3_network/network_by_window.csv", dtype={"window": str})
    nw = nw[(nw.level == "standardized_units") & (nw.family == "period")].set_index("window")
    nl = pd.read_csv(UNITS / "a4_null/null_by_window.csv", dtype={"window": str})
    nl = nl[
        (nl.level == "standardized_units")
        & (nl.family == "period")
        & (nl.null_rows == "all")
        & (nl.metric == "mean_partners")
    ].set_index("window")
    for p in b12.PERIODS:
        col, r = b12.wl(p), nw.loc[p]
        assert units.loc[f"Publications with at least one unit, {b12.FULL}", col] == f"{r.n_rows:,}"
        assert units.loc[f"Mean partners per unit, {b12.FULL}", col] == f"{r.mean_partners:.2f}"
        assert units.loc[f"Units with no partner, %, {b12.FULL}", col] == (
            f"{100 * r.isolate_share:.1f}"
        )
        assert units.loc[f"Components of two or more units, {b12.FULL}", col] == (
            f"{int(r.n_components_multi):,}"
        )
        one_publication = (
            "Components of two or more units whose ties all come from one publication, %, "
            f"{b12.FULL}"
        )
        assert units.loc[one_publication, col] == (
            f"{100 * r.single_publication_component_share:.1f}"
        )
        # the two percentiles of the randomized networks print apart, with three places
        x = nl.loc[p]
        assert units.loc[f"Mean partners per unit, {b12.BY_CHANCE}", col] == (
            f"{x.null_mean:.3f} ({x.band_lo:.3f}{EN}{x.band_hi:.3f})"
        )
    assert units.loc[one_publication, "2025"] == "85.8"
    for m in units.index:
        for col in units.columns[1:]:
            cell = re.fullmatch(r"[\d.,]+ \(([\d.,]+)–([\d.,]+)\)", units.loc[m, col])
            assert cell is None or cell.group(1) != cell.group(2), (m, col)


@needs_outputs
def test_network_note_gives_the_change_shown_in_table4(built):
    note = built.tables["network"].caption[0]
    t4 = built.table4.set_index(b12.T4_A_HEAD[0])
    for row in (b12.S_MAIN_INST, b12.S_MAIN_UNITS):
        est, interval = re.fullmatch(r"(\S+) \((.+)\)", t4.loc[row, b12.T4_A_HEAD[2]]).groups()
        assert est in note and interval in note
    assert "Main-text Table 2" in note and "main-text Fig. 1b,c" in note
    assert "1,000 randomized networks per period" in note
    assert "1,000 samples of 2,000 publications" in note


@needs_outputs
def test_levels_and_units_tables_keep_every_cell_of_v11(built):
    inp = v11.Inputs()
    periods = [b12.wl(p) for p in b12.PERIODS]
    old, new = v11.table3_levels(inp).df, built.tables["levels"].df
    assert new.drop(columns=["Level", "Measure"]).equals(old.drop(columns=["Level", "Measure"]))
    assert list(dict.fromkeys(new.Level))[0] == "Raw affiliation text"
    assert not new.Measure.str.contains("null model|size-matched|Transitivity").any()
    assert sum("(transitivity)" in m for m in new.Measure) == 1
    old, new = v11.table4_units(inp).df, built.tables["participation"].df
    units = new[new.Level == "Standardized units"].reset_index(drop=True)
    assert units[periods].equals(old[periods]) and len(units) == 9
    assert all("% of units" in m or "% of tie" in m for m in units.Measure)


@needs_outputs
def test_participation_table_gives_institutions_beside_the_standardized_units(built):
    """The main text and the Methods of v12 cite this table for the partners, retention and
    entry of both levels; v11's table held the standardized units only (fault: a value cited
    from a table that does not hold it)."""
    df = built.tables["participation"].df
    periods = [b12.wl(p) for p in b12.PERIODS]
    assert list(dict.fromkeys(df.Level)) == ["Institutions", "Standardized units"]
    inst = df[df.Level == "Institutions"].set_index("Measure")
    units = df[df.Level == "Standardized units"].set_index("Measure")
    assert len(inst) == 7 and len(units) == 9
    assert [m.replace("institutions", "units") for m in inst.index] == list(units.index[:7])
    tiers = pd.read_csv(RUN / "a7_participation/tiers_by_window.csv", dtype={"window": str})
    tiers = tiers[
        (tiers.family == "period") & (tiers.variant == "main") & (tiers.basis == "size_matched")
    ]
    ret = pd.read_csv(RUN / "a7_participation/retention.csv", dtype=str)
    ret = ret[(ret.family == "period") & (ret.variant == "main")]
    for p in b12.PERIODS:
        total = 0.0
        for tier, label in v11.TIERS:
            r = tiers[(tiers.window == p) & (tiers.tier == tier)].iloc[0]
            cell = inst.loc[f"{label}, % of institutions, {b12.EQUAL_SIZE}", b12.wl(p)]
            assert cell == (f"{100 * r.share:.1f} ({100 * r.p2_5:.1f}{EN}{100 * r.p97_5:.1f})"), (
                p,
                tier,
            )
            total += r.share
        assert abs(total - 1) < 1e-9
    keep = f"Present in the next period (retention), % of institutions, {b12.EQUAL_SIZE}"
    enter = f"Absent from the previous period (entry), % of institutions, {b12.EQUAL_SIZE}"
    new_ = "Not present in any earlier period since 2016, % of institutions, full periods"
    assert inst.loc[keep, "2025"] == b12.DASH and inst.loc[enter, "2016–2019"] == b12.DASH
    assert inst.loc[new_, "2016–2019"] == b12.DASH
    for a, b in zip(b12.PERIODS[:-1], b12.PERIODS[1:], strict=True):
        sm = ret[(ret.window_from == a) & (ret.window_to == b) & (ret.basis == "size_matched")]
        full = ret[(ret.window_from == a) & (ret.window_to == b) & (ret.basis == "full")]
        assert inst.loc[keep, b12.wl(a)].startswith(f"{100 * float(sm.retention.iloc[0]):.1f} (")
        assert inst.loc[enter, b12.wl(b)].startswith(f"{100 * float(sm.entry.iloc[0]):.1f} (")
        assert inst.loc[new_, b12.wl(b)] == f"{100 * float(full.new_since_2016.iloc[0]):.1f}"
    # the values the main text of v12 gives for institutions
    ten = f"10 or more partners, % of institutions, {b12.EQUAL_SIZE}"
    assert inst.loc[ten, "2016–2019"].startswith("20.3 (") and inst.loc[ten, "2025"].startswith(
        "24.5 ("
    )
    kept = sorted(float(inst.loc[keep, p].split()[0]) for p in periods[:-1])
    assert (kept[0], kept[-1]) == (38.1, 41.4)
    note = " ".join(built.tables["participation"].caption)
    assert "34.3–47.8% among institutions and 13.3–21.0% among units" in note
    assert "main-text Fig. 2" in note and "Supplementary Data 8 and 9" in note
    # the same shares with no partner as the network table gives
    network = built.tables["network"].df
    network = network[network.Level == "Institutions"].set_index("Measure")
    assert list(inst.loc[f"No partner, % of institutions, {b12.EQUAL_SIZE}", periods]) == list(
        network.loc[f"Institutions with no partner, %, {b12.EQUAL_SIZE}", periods]
    )


@needs_outputs
def test_within_between_table_holds_the_share_with_both_kinds_of_pair(built):
    """The main text of v12 cites this table for the share of publications with both kinds of
    pair, which v9 had moved to the output files."""
    df = built.tables["within_between"].df
    cols = list(df.columns)
    assert cols.index(b12.BOTH) == cols.index(b12.BETWEEN) + 1 and len(cols) == 7
    pw = pd.read_csv(RUN / "a13_within_between/pairs_by_window.csv", dtype={"window": str})
    r = pw[
        (pw.variant == "main")
        & (pw.group_kind == "all")
        & (pw.family == "pooled")
        & (pw.window == "2016-2025")
    ].iloc[0]
    want = (
        f"{100 * r.share_with_both:.1f} ({100 * r.share_with_both_lo:.1f}{EN}"
        f"{100 * r.share_with_both_hi:.1f})"
    )
    assert df.set_index("Period").loc["2016–2025", b12.BOTH] == want
    note = " ".join(built.tables["within_between"].caption)
    assert "Publications with both kinds of pair" not in note
    assert b12.AS_LISTED in note
    # the Methods of v12 cite this table for the pairs whose two units have the same domain
    same = pd.read_csv(RUN / "a13_within_between/same_domain_by_kind.csv", dtype={"window": str})
    same = same[(same.family == "pooled") & (same.variant == "main")].set_index("kind")
    for kind in ("within", "between"):
        r = same.loc[kind]
        assert f"{int(r.n_labeled_pairs):,} {kind}" in note
        assert f"{100 * r.n_same_domain / r.n_labeled_pairs:.1f}% of the {kind}-institution" in note
    assert "20.6% of the within-institution pairs and 28.5% of the between-institution" in note


@needs_outputs
def test_regions_table_gives_all_six_regions_by_both_countings(built):
    df = built.tables["regions"].df
    periods = [b12.wl(p) for p in b12.PERIODS]
    assert list(df.columns) == ["WHO region", "Measure", *periods] and len(df) == 13
    assert list(dict.fromkeys(df["WHO region"]))[1:] == list(b12.REGION_NAMES.values())
    reg = pd.read_csv(RUN / "a9_geography/who_region_by_window.csv", dtype={"window": str})
    reg = reg[(reg.family == "period") & (reg.denominator == "resolved")]
    for p in b12.PERIODS:
        d = reg[reg.window == p]
        assert abs(d.share_fractional.sum() - 1) < 1e-9 and d.share_whole.sum() > 1
        frac = df[df.Measure == b12.FRACTIONAL][b12.wl(p)]
        assert abs(sum(float(v.split()[0]) for v in frac) - 100) < 0.35
        assert df.iloc[0][b12.wl(p)] == f"{int(d.n_resolved.iloc[0]):,}"
    r = reg[(reg.window == "2025-2025") & (reg.region == "SEARO")].iloc[0]
    row = df[(df["WHO region"] == b12.REGION_NAMES["SEARO"]) & (df.Measure == b12.WHOLE)]
    assert row["2025"].item() == (
        f"{100 * r.share_whole:.1f} ({100 * r.share_whole_lo:.1f}{EN}{100 * r.share_whole_hi:.1f})"
    )
    note = " ".join(built.tables["regions"].caption)
    assert "the Region of the Americas led until 2020–2021" in note
    assert "the Western Pacific Region from 2022–2023" in note
    assert "split equally among its countries" in note and "Main-text Fig. 4a" in note


@needs_outputs
def test_regions_table_repeats_the_leading_regions_of_v11s_main_table4(built):
    path = V11 / "tables_main/table4_who_region.csv"
    if not path.exists():
        pytest.skip("manuscript_v11/tables_main not built")
    old = pd.read_csv(path, dtype=str)
    df = built.tables["regions"].df
    for r in old.itertuples(index=False):
        rows = df[df["WHO region"] == r[1]].set_index("Measure")
        assert rows.loc[b12.WHOLE, r[0]] == r[2] and rows.loc[b12.FRACTIONAL, r[0]] == r[3]


@needs_outputs
def test_tables_that_count_units_as_listed_say_so(built):
    for slug in ("within_between", "missing", "domains"):
        assert b12.AS_LISTED in " ".join(built.tables[slug].caption), slug
    assert "as listed, before standardization" in " ".join(built.tables["labels"].caption)
    assert "names an institution but no department" in " ".join(built.tables["missing"].caption)


@needs_outputs
def test_building_v12_leaves_the_v11_builder_as_it_was(built):
    assert v11.V11 == ROOT / "manuscript_v11" and v11.SI == V11 / "supplementary_information.md"
    assert v11.v10.REFS_MAIN == ROOT / "manuscript_v10" / "references.json"
    assert v11.NEW_TABLE_NUMBERS == {"levels": 3, "units": 4, "hand_check": 8}
    assert v11.LEVELS[0] == ("affiliation_text", "Affiliation text")
    if (V11 / "tables_main/table6_sensitivity.csv").exists():
        t6, _ = v11.main_table6(v11.Inputs())
        assert (V11 / "tables_main/table6_sensitivity.csv").read_text() == v11.csv_text(t6)


def test_only_manuscript_v12_is_written_inside_the_repository(tmp_path):
    b12.Folder(ROOT / "manuscript_v12")
    b12.Folder(tmp_path / "manuscript_v11")
    for name in ("manuscript_v11", "manuscript_v10", "outputs_v2", "Reports"):
        with pytest.raises(SystemExit, match="only manuscript_v12"):
            b12.Folder(ROOT / name)
    with pytest.raises(SystemExit):
        b12.main(["--dir", str(ROOT / "manuscript_v11")])


# --------------------------------------------------------------------------------------------
# Citations of supplementary items


def cites(text):
    return [(m.group(1), m.group(2)) for m in b12.CITE.finditer(text)]


def test_a_citation_list_has_commas_only_before_a_final_and():
    assert cites("Supplementary Tables 8, 9 and 10.") == [("Tables", "8, 9 and 10")]
    assert cites("(Supplementary Notes 2–4; Supplementary Fig. 5a)") == [
        ("Notes", "2–4"),
        ("Fig.", "5a"),
    ]
    assert cites("Supplementary Figures 1–7; Supplementary Data 1–15") == [
        ("Figures", "1–7"),
        ("Data", "1–15"),
    ]
    # fault: "5, 12 of which" read as Tables 5 and 12
    assert cites("(Supplementary Table 5, 12 of which were merged)") == [("Table", "5")]
    assert cites("Supplementary Table 7 and 3 further rows") == [("Table", "7 and 3")]
    assert cites("Supplementary Table 12") == [("Table", "12")]
    assert cites("main-text Table 4 and Table 2") == []


def recite(text, maps, whole=False):
    mapper = b12.Mapper(maps, "test")
    return b12.CITE.sub(lambda m: b12.recite(m, mapper, mapper.whole if whole else None), text)


def test_recite_maps_single_numbers_lists_ranges_and_panel_letters():
    maps = {"Table": {1: 1, 2: 4, 3: 2, 4: 3, 5: 5}, "Fig.": {5: 2, 2: 5}, "Note": {}, "Data": {}}
    assert recite("Supplementary Table 2", maps) == "Supplementary Table 4"
    assert recite("Supplementary Fig. 5a", maps) == "Supplementary Fig. 2a"
    # a list is put in ascending order
    assert recite("Supplementary Tables 2 and 3", maps) == "Supplementary Tables 2 and 4"
    # a range whose items still follow one another stays a range
    assert recite("Supplementary Tables 3–4", maps) == "Supplementary Tables 2–3"
    # a broken range becomes a list, runs of three or more as ranges
    assert recite("Supplementary Tables 2–3", maps) == "Supplementary Tables 2 and 4"
    assert recite("Supplementary Tables 1–4", maps) == "Supplementary Tables 1–4"
    maps2 = {"Table": {1: 1, 2: 2, 3: 3, 4: 6, 5: 4, 6: 5}}
    assert recite("Supplementary Tables 1–4", maps2) == "Supplementary Tables 1–3 and 6"
    with pytest.raises(SystemExit, match="does not hold"):
        recite("Supplementary Table 9", maps)


def test_a_range_of_every_item_still_names_every_item():
    """ "Supplementary Data 1–15" lists all the data items: with one removed it reads 1–14."""
    maps = {"Data": {1: 1, 2: 3, 3: 2, 5: 4}}
    assert recite("Supplementary Data 1–5", maps, whole=True) == "Supplementary Data 1–4"
    assert recite("Supplementary Data 1–3", maps, whole=True) == "Supplementary Data 1–3"


def test_mask_blanks_comments_and_keeps_offsets():
    text = "a <!-- Supplementary Table 9\nmore --> b Supplementary Table 2\n"
    masked = b12.mask(text)
    assert len(masked) == len(text) and masked.count("\n") == text.count("\n")
    assert cites(masked) == [("Table", "2")]
    assert masked.index("Supplementary Table 2") == text.index("Supplementary Table 2")


# --------------------------------------------------------------------------------------------
# A small manuscript: blocks, numbers, splice, order of first citation, renumbering

FIGS = [
    "Cohort derivation",
    "Funding categories",
    "Largest component at four levels of nodes",
]
NOTES = [
    "Sensitivity analyses: detailed results",
    "Affiliations, units and the domain codebook: records",
    "Domain labeling and validation: records",
]
DATA = ["Revision record", "Standardized units", "Outputs of the institution-level run"]


def block(slug, number=None, gen=12):
    """A table block: of v12 under the table's name, or of v11 under its number; empty (the
    two marker lines) when it holds no table yet."""
    if gen == 11:
        begin = f"<!-- si11:table{number} begin (v11; do not edit by hand) -->"
        end = f"<!-- si11:table{number} end -->"
    else:
        begin, end = b12.begin_marker(b12.table_key(slug)), b12.end_marker(b12.table_key(slug))
    if number is None:
        return f"{begin}\n{end}"
    head = f"### Supplementary Table {number}. Title of {slug}"
    return f"{begin}\n\n{head}\n\nrows of {slug}\n\n{end}"


def small_si(order=None, extra_fig="", note1="Body of note one, see Supplementary Fig. 3a."):
    order = order or list(b12.BASE_TABLES.values())
    out = [
        "# Supplementary Information",
        "",
        "<!-- history: v11 added Supplementary Table 3 and Note 5 -->",
        "",
        f"**Contents.** Supplementary Figures 1–{len(FIGS)}; Supplementary Tables 1–{len(order)}; "
        f"Supplementary Notes 1–{len(NOTES)}; the list of Supplementary Data 1–{len(DATA)}.",
        "",
        "## Supplementary Figures",
        "",
        "Each figure is drawn from the output files.",
        "",
    ]
    for i, title in enumerate(FIGS, start=1):
        out += [f"**Supplementary Fig. {i} | {title}.** Legend {i}. <!-- source: f{i} -->", ""]
    out += [extra_fig, "---", "", "## Supplementary Tables", ""]
    for i, slug in enumerate(order, start=1):
        out += [block(slug, i), ""]
    out += ["---", "", "## Supplementary Notes", ""]
    bodies = [note1, "Body of note two.\n\n- a list item\n- another", "Body of note three."]
    for i, (title, body) in enumerate(zip(NOTES, bodies, strict=True), start=1):
        out += [f"### Supplementary Note {i}. {title}", "", body, ""]
    out += [
        "---",
        "",
        "## Supplementary Data",
        "",
        "| Item | What | Where |",
        "| --- | --- | --- |",
    ]
    for i, title in enumerate(DATA, start=1):
        out.append(f"| **Supplementary Data {i}. {title}** | what {i} | `where{i}` |")
    out += ["", "## References", "", "1. A reference.", ""]
    return "\n".join(out)


MAIN = """# Title

## Results

The cohort (Supplementary Fig. 1; Supplementary Table 1). Networks (Supplementary Table 2).
Regions (Supplementary Table 12). Funding (Supplementary Fig. 2). Sensitivity (Supplementary
Table 11; Supplementary Note 1). Levels (Supplementary Table 3; Supplementary Fig. 3).
<!-- an old pointer: Supplementary Table 3 -->

## Discussion

Units (Supplementary Tables 4 and 5) and labels (Supplementary Tables 6–10).

## Methods

<!-- placed by the builder -->

## Data availability

All files are deposited (Supplementary Data 1–3).
"""
METHODS = """# Methods

Outputs are in Supplementary Data 3; the record is Supplementary Data 1 (Supplementary Note 3
and Supplementary Note 2). The units are in Supplementary Data 2.
"""


def test_blocks_read_a_v11_block_as_the_block_of_the_same_table():
    text = "\n\n".join([block("cohort", 1, gen=11), block("network", 2, gen=11), block("regions")])
    found = b12.blocks(text)
    assert [(b.key, b.number) for b in found] == [
        ("table:cohort", 1),
        ("table:network", 2),
        ("table:regions", None),
    ]
    with pytest.raises(SystemExit, match="2 blocks"):
        b12.blocks(text + "\n\n" + block("regions"))
    with pytest.raises(SystemExit, match="not a table of v12"):
        b12.blocks("<!-- si12:table:other begin -->\n<!-- si12:table:other end -->")
    with pytest.raises(SystemExit, match="does not know"):
        b12.blocks("<!-- si11:table11 begin -->\n<!-- si11:table11 end -->")


def test_a_table_takes_the_number_of_its_place_and_new_blocks_go_last():
    assert b12.table_numbers(None, complete=True) == b12.SLUG_BASE
    ten = [block(s, n, gen=11) for n, s in b12.BASE_TABLES.items() if n <= 10]
    v11_si = "\n\n".join(ten)
    # the v11 SI, not yet spliced: v11's numbers, then the new tables
    assert b12.table_numbers(v11_si, complete=False) == b12.SLUG_BASE
    with pytest.raises(SystemExit) as exc:
        b12.table_numbers(v11_si, complete=True)
    for slug in b12.NEW_TABLES:
        assert b12.marker_lines(slug) in str(exc.value)
    appended = "\n\n".join([*ten, block("regions"), block("sensitivity")])
    numbers = b12.table_numbers(appended, complete=True)
    assert numbers["regions"] == 11 and numbers["sensitivity"] == 12 and numbers["domains"] == 10
    # fault: a new block between two tables shifts every later number
    between = "\n\n".join([*ten[:3], block("sensitivity"), *ten[3:], block("regions")])
    with pytest.raises(SystemExit, match="--renumber"):
        b12.table_numbers(between, complete=True)


def test_marker_lines_are_the_lines_the_splice_reads():
    assert b12.marker_lines("sensitivity") == (
        "<!-- si12:table:sensitivity begin (scripts/revision/build_si_tables_v12.py; do not edit "
        "by hand) -->\n<!-- si12:table:sensitivity end -->"
    )
    found = b12.blocks(b12.marker_lines("regions"))
    assert [(b.key, b.number) for b in found] == [("table:regions", None)]
    # the short form of the begin line is read too
    short = "<!-- si12:table:regions begin -->\n<!-- si12:table:regions end -->"
    assert [b.key for b in b12.blocks(short)] == ["table:regions"]


def test_splice_replaces_each_block_in_place_and_nothing_else():
    text = (
        "intro\n\n"
        + block("cohort", 1, gen=11)
        + "\n\nbetween\n\n"
        + block("regions")
        + "\n\n<!-- si11:references begin (x) -->\nold\n<!-- si11:references end -->\ntail\n"
    )
    rendered = {"table:cohort": "[COHORT]", "table:regions": "[REGIONS]", "references": "[REFS]"}
    assert (
        b12.splice(text, rendered) == "intro\n\n[COHORT]\n\nbetween\n\n[REGIONS]\n\n[REFS]\ntail\n"
    )
    with pytest.raises(SystemExit, match="no block for table:units"):
        b12.splice(text, rendered | {"table:units": "[UNITS]"})


def test_notes_take_the_numbers_the_si_holds_by_name_and_by_title():
    """Fault: a note left with a figure's or a table's old number after the items were
    renumbered."""
    si = small_si()
    si = si.replace("Fig. 1 | Cohort", "Fig. 9 | Cohort").replace(
        "Data 3. Outputs", "Data 7. Outputs"
    )
    numbering = b12.Numbering({s: 13 - n for s, n in b12.SLUG_BASE.items()}, b12.held_items(si))
    note = (
        "See Supplementary Table 2 and Supplementary Tables 3 and 4; derivation in Supplementary "
        "Fig. 1; files in Supplementary Data 9; panels in Supplementary Fig. 5a."
    )
    assert b12.renumber_note(note, numbering) == (
        "See Supplementary Table 11 and Supplementary Tables 9 and 10; derivation in "
        "Supplementary Fig. 9; files in Supplementary Data 7; panels in Supplementary Fig. 2a."
    )
    assert numbering.missing == []
    # an item the SI does not hold yet keeps its number and is reported
    assert b12.renumber_note("Supplementary Data 13", numbering) == "Supplementary Data 13"
    assert len(numbering.missing) == 1 and "label tables" in numbering.missing[0]
    # without an SI, v11's numbers stand
    assert b12.renumber_note(note, b12.Numbering(dict(b12.SLUG_BASE))) == note
    with pytest.raises(SystemExit, match="REF_TITLES"):
        b12.renumber_note("Supplementary Fig. 3", numbering)
    twice = si.replace("Data 2. Standardized units", "Data 2. Revision record, copy")
    with pytest.raises(SystemExit, match="2 titles"):
        b12.renumber_note("Supplementary Data 7", b12.Numbering({}, b12.held_items(twice)))
    # another item's title may hold the words, but not at its start
    other = si.replace("Data 1. Revision record", "Data 1. Units as listed and standardized units")
    other = b12.Numbering({}, b12.held_items(other))
    assert b12.renumber_note("Supplementary Data 8", other) == "Supplementary Data 2"


def test_held_items_are_read_outside_comments_with_their_titles():
    si = small_si() + "\n<!-- ### Supplementary Note 9. Dropped -->\n"
    held = b12.held_items(si)
    assert [i.number for i in held["Note"]] == [1, 2, 3]
    assert [i.title for i in held["Fig."]] == [f"{t}." for t in FIGS]
    assert [i.title for i in held["Data"]] == DATA
    assert [i.number for i in held["Table"]] == list(range(1, 13))


def test_order_of_first_citation_reads_the_methods_after_the_discussion():
    o = b12.citation_order(MAIN, METHODS, small_si())
    assert o.order["Table"] == [1, 2, 12, 11, 3, 4, 5, 6, 7, 8, 9, 10]
    assert o.order["Fig."] == [1, 2, 3]
    # Note 1 in the Results, then Notes 3 and 2 in the Methods
    assert o.order["Note"] == [1, 3, 2]
    # Data 3 and 1 in the Methods; "Supplementary Data 1–3" names all and orders none
    assert o.order["Data"] == [3, 1, 2]
    assert o.where[("Data", 3)] == "Methods: Methods"
    assert o.where[("Table", 12)] == "main text: Results"
    assert o.in_manuscript["Data"] == {1, 2, 3}
    assert o.unknown == []
    # an item's own heading or legend, and the list of contents, are not citations
    assert o.in_si["Table"] == set() and o.in_si["Fig."] == {3}


def test_an_item_cited_only_in_the_si_follows_the_others():
    main = MAIN.replace("Supplementary Fig. 2", "Supplementary Fig. 3").replace(
        "; Supplementary Fig. 3)", ")"
    )
    si = small_si(note1="Body of note one, see Supplementary Fig. 2.")
    o = b12.citation_order(main, METHODS, si)
    assert o.order["Fig."] == [1, 3, 2]
    assert o.where[("Fig.", 2)].startswith("SI: Supplementary Note 1")
    assert o.in_manuscript["Fig."] == {1, 3} and o.in_si["Fig."] == {2}


def renumbered():
    texts = {"main_text.md": MAIN, "methods_main.md": METHODS, b12.SI_NAME: small_si()}
    return texts, b12.renumber_plan(texts)


def test_check_numbering_fails_until_the_items_are_renumbered():
    with pytest.raises(SystemExit, match="first citation are"):
        b12.check_numbering(MAIN, METHODS, small_si())
    _, plan = renumbered()
    new = plan.texts
    counts = b12.check_numbering(new["main_text.md"], new["methods_main.md"], new[b12.SI_NAME])
    assert counts == {"Fig.": 3, "Table": 12, "Note": 3, "Data": 3}


def test_renumbering_rewrites_citations_and_leaves_comments():
    texts, plan = renumbered()
    assert plan.needed
    assert plan.order.maps()["Table"] == {1: 1, 2: 2, 12: 3, 11: 4, 3: 5, 4: 6, 5: 7} | {
        k: k + 2 for k in range(6, 11)
    }
    main = plan.texts["main_text.md"]
    assert "Regions (Supplementary Table 3)" in main
    assert "Levels (Supplementary Table 5; Supplementary Fig. 3)" in main
    assert "Units (Supplementary Tables 6 and 7) and labels (Supplementary Tables 8–12)" in main
    assert "(Supplementary Data 1–3)" in main
    # a comment may record another version's number: it is left and reported
    assert "<!-- an old pointer: Supplementary Table 3 -->" in main
    assert plan.comments["main_text.md"] == ["line 8: Supplementary Table 3"]
    methods = plan.texts["methods_main.md"]
    assert "Outputs are in Supplementary Data 1; the record is Supplementary Data 2" in methods
    assert "(Supplementary Note 2\nand Supplementary Note 3)" in methods
    assert "The units are in Supplementary Data 3." in methods
    assert "v11 added Supplementary Table 3 and Note 5" in plan.texts[b12.SI_NAME]
    assert "Supplementary Table 12 -> Supplementary Table 3" in plan.changes["main_text.md"]


def test_a_citation_that_runs_over_a_line_break_is_read_and_rewritten_in_place():
    """Fault: in a wrapped paragraph "Supplementary\\nTable 11" was not read as a citation, so
    the table kept its old number in the text and was ordered as if cited later."""
    assert "Sensitivity (Supplementary\nTable 11; Supplementary Note 1)" in MAIN
    assert cites("see Supplementary\nTable 11 and Supplementary Notes 2\nand 3") == [
        ("Table", "11"),
        ("Notes", "2\nand 3"),
    ]
    # a paragraph break ends a citation
    assert cites("Supplementary\n\nTable 11") == []
    _, plan = renumbered()
    assert (
        "Sensitivity (Supplementary\nTable 4; Supplementary Note 1)" in plan.texts["main_text.md"]
    )
    assert plan.order.where[("Table", 11)] == "main text: Results"


def test_renumbering_moves_each_item_whole_and_in_order():
    """Fault: a legend, a note's body or a data row left behind when its label moves."""
    _, plan = renumbered()
    si = plan.texts[b12.SI_NAME]
    held = b12.held_items(si)
    assert [i.number for i in held["Note"]] == [1, 2, 3]
    assert [i.title for i in held["Note"]] == [NOTES[0], NOTES[2], NOTES[1]]
    two = si.index("### Supplementary Note 2. Domain labeling")
    three = si.index("### Supplementary Note 3. Affiliations, units")
    assert two < si.index("Body of note three.") < three < si.index("Body of note two.")
    assert si.index("- another") < si.index("## Supplementary Data")
    assert [i.title for i in held["Data"]] == [DATA[2], DATA[0], DATA[1]]
    assert "| **Supplementary Data 1. Outputs of the institution-level run** | what 3 |" in si
    order = [b.key.removeprefix("table:") for b in b12.blocks(si)]
    assert order[:5] == ["cohort", "network", "regions", "sensitivity", "levels"]
    assert [b.number for b in b12.blocks(si)] == list(range(1, 13))
    assert "### Supplementary Table 3. Title of regions\n\nrows of regions" in si
    # the list of contents and the text between the items stay where they were
    assert "Supplementary Figures 1–3; Supplementary Tables 1–12; Supplementary Notes 1–3" in si
    assert si.index("Each figure is drawn") < si.index("**Supplementary Fig. 1 |")
    again = b12.renumber_plan(plan.texts)
    assert not again.needed and again.texts == plan.texts


def test_renumbering_figures_moves_the_legends_and_reports_the_files():
    main = MAIN.replace(
        "Funding (Supplementary Fig. 2)", "Funding (Supplementary Fig. 3a)"
    ).replace("; Supplementary Fig. 3)", "; Supplementary Fig. 2)")
    texts = {"main_text.md": main, "methods_main.md": METHODS, b12.SI_NAME: small_si()}
    plan = b12.renumber_plan(texts)
    assert plan.order.changed()["Fig."] == {3: 2, 2: 3}
    si = plan.texts[b12.SI_NAME]
    assert f"**Supplementary Fig. 2 | {FIGS[2]}.** Legend 3. <!-- source: f3 -->" in si
    assert f"**Supplementary Fig. 3 | {FIGS[1]}.** Legend 2. <!-- source: f2 -->" in si
    assert si.index("Legend 3.") < si.index("Legend 2.")
    assert "see Supplementary Fig. 2a." in si
    assert "Funding (Supplementary Fig. 2a)" in plan.texts["main_text.md"]
    report = b12.plan_report(plan, b12.numbering_of(texts[b12.SI_NAME], complete=True))
    assert "sfig2 -> sfig3, sfig3 -> sfig2" in report and "SFIG_NUMBER" in report
    assert "response_letter.md" in report and "write_plan_deviations.py" in report


def test_renumbering_sets_the_counts_of_the_contents_paragraph():
    """Faults: "Supplementary Tables 1–10" with twelve tables held was a range of ten of them,
    and renumbering rewrote it as a list of numbers; a count corrected by hand after a note was
    removed ("Notes 1–2" with Notes 1 and 3 held) was read as a citation of the missing Note 2."""
    stale = small_si().replace("Supplementary Tables 1–12;", "Supplementary Tables 1–10;")
    stale = stale.replace("Supplementary Figures 1–3;", "Supplementary Figures 1–2;")
    texts = {"main_text.md": MAIN, "methods_main.md": METHODS, b12.SI_NAME: stale}
    plan = b12.renumber_plan(texts)
    si = plan.texts[b12.SI_NAME]
    assert "Supplementary Figures 1–3; Supplementary Tables 1–12; Supplementary Notes 1–3" in si
    assert "Supplementary Tables 1–10 -> Supplementary Tables 1–12" in plan.changes[b12.SI_NAME]
    # the counts alone are a reason to write
    main, methods, done = (
        b12.renumber_plan(
            {"main_text.md": MAIN, "methods_main.md": METHODS, b12.SI_NAME: small_si()}
        ).texts[k]
        for k in ("main_text.md", "methods_main.md", b12.SI_NAME)
    )
    only = b12.renumber_plan(
        {
            "main_text.md": main,
            "methods_main.md": methods,
            b12.SI_NAME: done.replace("Supplementary Tables 1–12;", "Supplementary Tables 1–10;"),
        }
    )
    assert only.needed and not any(only.order.changed().values())
    assert only.texts[b12.SI_NAME] == done
    numbering = b12.numbering_of(done, complete=True)
    assert "only the counts of the Contents change" in b12.plan_report(only, numbering)
    # a note removed, and the count corrected by hand
    gone = re.sub(
        r"### Supplementary Note 2\..*?(?=### Supplementary Note 3\.)", "", done, flags=re.S
    )
    gone = gone.replace("Supplementary Notes 1–3", "Supplementary Notes 1–2")
    methods2 = methods.replace(
        "(Supplementary Note 2\nand Supplementary Note 3)", "(Supplementary Note 3)"
    )
    closed = b12.renumber_plan(
        {"main_text.md": main, "methods_main.md": methods2, b12.SI_NAME: gone}
    )
    assert closed.order.maps()["Note"] == {1: 1, 3: 2}
    assert "(Supplementary Note 2)" in closed.texts["methods_main.md"]
    assert "Supplementary Notes 1–2;" in closed.texts[b12.SI_NAME]
    assert [i.number for i in b12.held_items(closed.texts[b12.SI_NAME])["Note"]] == [1, 2]


def test_renumbering_stops_on_a_citation_of_an_item_the_si_does_not_hold():
    texts = {"main_text.md": MAIN + "\nSee Supplementary Note 7.\n", "methods_main.md": METHODS}
    texts[b12.SI_NAME] = small_si()
    with pytest.raises(SystemExit, match="Supplementary Note 7"):
        b12.renumber_plan(texts)
    texts["main_text.md"] = MAIN
    texts[b12.SI_NAME] = small_si().replace("si12:table:regions", "si11:table9")
    with pytest.raises(SystemExit, match="--splice"):
        b12.renumber_plan(texts)


def test_numbering_fails_on_a_placeholder_an_uncited_item_or_stale_contents():
    _, plan = renumbered()
    main, methods, si = (plan.texts[k] for k in ("main_text.md", "methods_main.md", b12.SI_NAME))
    with pytest.raises(SystemExit, match="placeholder"):
        b12.check_numbering(main + "[SI: regions table]", methods, si)
    b12.check_numbering(main + "<!-- [SI: old] -->", methods, si)
    # an item cited only in the SI: accepted only when asked
    lone = main.replace("; Supplementary Fig. 3)", ")")
    with pytest.raises(SystemExit, match="Supplementary Fig. 3: not cited in the main text"):
        b12.check_numbering(lone, methods, si)
    b12.check_numbering(lone, methods, si, si_only_ok=True)
    nowhere = si.replace("see Supplementary Fig. 3a.", "see the figure.")
    with pytest.raises(SystemExit, match="not cited"):
        b12.check_numbering(lone, methods, nowhere, si_only_ok=True)
    stale = si.replace("Supplementary Tables 1–12;", "Supplementary Tables 1–10;")
    with pytest.raises(SystemExit, match="Contents"):
        b12.check_numbering(main, methods, stale)
    with pytest.raises(SystemExit, match="not held"):
        b12.check_numbering(main + "\nSupplementary Table 13.\n", methods, si)


# --------------------------------------------------------------------------------------------
# The whole way on a copy of a manuscript folder


def v12_copy(tmp_path):
    """v11's manuscript as the start of v12, as manuscript_v12/ began: the v11 SI with its si11
    blocks, and a main text that cites the two new tables and the new figure by the numbers
    they have before renumbering (Tables 11 and 12, Fig. 7)."""
    root = tmp_path / "manuscript_v12"
    root.mkdir()
    for name in ("main_text.md", "methods_main.md", b12.SI_NAME, "references.json"):
        shutil.copy2(V11 / name, root / name)
    main = (root / "main_text.md").read_text()
    anchor = "\n## Discussion\n"
    assert main.count(anchor) == 1
    cited = (
        "\nThe regions (Supplementary Table 12), every sensitivity analysis (Supplementary "
        "Table 11) and the four levels (Supplementary Fig. 7).\n"
    )
    (root / "main_text.md").write_text(main.replace(anchor, cited + anchor))
    si = (root / b12.SI_NAME).read_text()
    fig6 = re.search(r"^\*\*Supplementary Fig\. 6 \|.*$", si, re.M)
    legend = (
        "\n\n**Supplementary Fig. 7 | Largest component at four levels of nodes.** **a**, By "
        "period. <!-- source: test -->"
    )
    si = si[: fig6.end()] + legend + si[fig6.end() :]
    si = si.replace("Supplementary Figures 1–6;", "Supplementary Figures 1–7;")
    si = si.replace("Supplementary Tables 1–10;", "Supplementary Tables 1–12;")
    (root / b12.SI_NAME).write_text(si)
    return b12.Folder(root)


@needs_v11_docs
def test_the_whole_way_write_splice_renumber_check(tmp_path, capsys):
    folder = v12_copy(tmp_path)
    before = {p.name: p.read_text() for p in (folder.si, folder.main_text, folder.methods)}
    args = ["--dir", str(folder.root)]

    # 1. the tables are written; the SI is only read
    b12.main(args)
    assert folder.si.read_text() == before[b12.SI_NAME]
    names = sorted(p.name for p in folder.tables_si.glob("table*.md"))
    assert names == sorted(f"table{i}.md" for i in range(1, 13))
    assert (
        "### Supplementary Table 11. Sensitivity analyses: settings and full results"
        in (folder.tables_si / "table11.md").read_text()
    )
    t4 = pd.read_csv(folder.table4, dtype=str, keep_default_na=False)
    assert t4.shape == (21, 3)
    manifest = json.loads(folder.table4_manifest.read_text())
    assert manifest["script"] == b12.SCRIPT_REL and len(manifest["inputs_sha256"]) > 40
    assert set(manifest["outputs_sha256"]) == {
        "manuscript_v12/tables_main/table4_sensitivity.csv",
        "manuscript_v12/tables_main/table4_sensitivity_sources.md",
    }
    refs = json.loads(folder.refs_si.read_text())
    assert (
        refs["source"].startswith("manuscript_v12/references.json") and len(refs["references"]) == 5
    )

    # 2. the splice needs the marker lines of the two new tables
    with pytest.raises(SystemExit, match="no block for sensitivity, regions"):
        b12.main([*args, "--splice"])
    si = before[b12.SI_NAME]
    last = "<!-- si11:table10 end -->"
    lines = "\n\n".join(b12.marker_lines(s) for s in b12.NEW_TABLES)
    folder.si.write_text(si.replace(last, f"{last}\n\n{lines}"))
    b12.main([*args, "--splice"])
    spliced = folder.si.read_text()
    assert "<!-- si11:" not in spliced
    # nothing outside the blocks has changed
    assert b12.BLOCK.sub("[BLOCK]", spliced) == b12.BLOCK.sub(
        "[BLOCK]", si.replace(last, f"{last}\n\n{lines}")
    )
    assert [b.number for b in b12.blocks(spliced) if b.key != "references"] == list(range(1, 13))
    assert folder.main_text.read_text() == before["main_text.md"]

    # 3. not yet in order of first citation: the check fails and says how to go on
    with pytest.raises(SystemExit, match="--renumber"):
        b12.main([*args, "--check"])
    capsys.readouterr()
    b12.main([*args, "--renumber"])
    report = capsys.readouterr().out
    assert "Nothing was written" in report and "[regions]" in report
    assert folder.si.read_text() == spliced

    # 4. renumbered: the text, the SI and the notes of the tables follow
    b12.main([*args, "--renumber", "--write"])
    out = capsys.readouterr().out
    assert "Now run --check" in out
    b12.main([*args, "--check"])
    assert "numbered in order of first citation: Fig. 1–7, Table 1–12" in capsys.readouterr().out
    main = folder.main_text.read_text()
    numbers = b12.table_numbers(folder.si.read_text(), complete=True)
    sens, regions, levels = (numbers[s] for s in ("sensitivity", "regions", "levels"))
    assert regions < sens < 11 and (sens, regions) != (11, 12)
    assert f"The regions (Supplementary Table {regions}), every sensitivity analysis" in main
    held = {i.title: i.number for i in b12.held_items(folder.si.read_text())["Fig."]}
    fig = held["Largest component at four levels of nodes."]
    assert f"and the four levels (Supplementary Fig. {fig})." in main
    levels_block = (folder.tables_si / f"table{levels}.md").read_text()
    assert f"Supplementary Fig. {fig}a plots" in levels_block
    assert f"Supplementary Table {numbers['network']} for comparison" in levels_block
    saved = list((folder.tables_si / "before_renumber").iterdir())
    assert len(saved) == 1
    assert (saved[0] / "main_text.md").read_text() == before["main_text.md"]
    assert (saved[0] / b12.SI_NAME).read_text() == spliced
    log = json.loads((folder.tables_si / "renumbering.json").read_text())
    assert log["applied"][0]["old_to_new"]["Table"]["12"] == regions
    assert log["applied"][0]["tables"]["regions"] == regions

    # 5. a second run finds nothing to do, and the check still passes
    b12.main([*args, "--renumber", "--write"])
    assert "nothing to renumber" in capsys.readouterr().out
    assert len(json.loads((folder.tables_si / "renumbering.json").read_text())["applied"]) == 1
    b12.main([*args, "--check"])


@needs_v11_docs
def test_the_check_fails_when_a_block_or_a_file_is_edited(tmp_path, capsys):
    folder = v12_copy(tmp_path)
    args = ["--dir", str(folder.root)]
    si = folder.si.read_text()
    last = "<!-- si11:table10 end -->"
    lines = "\n\n".join(b12.marker_lines(s) for s in b12.NEW_TABLES)
    folder.si.write_text(si.replace(last, f"{last}\n\n{lines}"))
    b12.main([*args, "--splice"])
    b12.main([*args, "--renumber", "--write"])
    b12.main([*args, "--check"])
    good = folder.si.read_text()
    folder.si.write_text(
        good.replace("86.8 | Largest component below", "86.9 | Largest component below")
    )
    with pytest.raises(SystemExit, match="stale: manuscript_v12/supplementary_information.md"):
        b12.main([*args, "--check"])
    folder.si.write_text(good)
    folder.table4.write_text(folder.table4.read_text().replace("86.8", "86.9", 1))
    with pytest.raises(
        SystemExit, match="stale: manuscript_v12/tables_main/table4_sensitivity.csv"
    ):
        b12.main([*args, "--check"])
    # a figure retitled so that a note no longer finds it
    b12.main(args)
    folder.si.write_text(good.replace("four levels of nodes.**", "several kinds of node.**"))
    with pytest.raises(SystemExit, match="note cites an item the SI does not hold"):
        b12.main([*args, "--check"])
    capsys.readouterr()


@pytest.mark.skipif(not HAVE_V11_DOCS, reason="needs manuscript_v11/")
def test_the_v11_manuscript_reads_as_v11s_own_check_reads_it():
    """v12's reading of citations (a list needs its final "and"; a range of every item orders
    none; the Contents paragraph is a list) must not change what the v11 manuscript says: the
    same items, cited in the same order, each first cited in the same place."""
    main, methods, si = (
        (V11 / f).read_text() for f in ("main_text.md", "methods_main.md", b12.SI_NAME)
    )
    want = {"Fig.": 6, "Table": 10, "Note": 6, "Data": 15}
    assert v11.check_numbering(main, methods, si) == want
    assert b12.check_numbering(main, methods, si) == want
    o = b12.citation_order(main, methods, si)
    assert not any(o.changed().values()) and o.unknown == []
    theirs = v11.first_citations(main, methods)
    for key, where in o.where.items():
        if not where.startswith("SI:"):
            assert theirs[key] == where, key
    # every citation v11's pattern reads, v12's reads too, with the same numbers
    for text in (main, methods, si):
        visible = b12.mask(text)
        old = [(k, x) for k, x, _ in v11.cited(visible)]
        new = []
        for m in b12.CITE.finditer(visible):
            kind = b12.KINDS[m.group(1)]
            if m.group(1).startswith("Figure"):
                continue  # "Supplementary Figures 1–6" of the Contents: not read by v11
            for a, _la, b, _lb in b12.elements(m):
                new += [(kind, x) for x in ([a] if b is None else range(a, b + 1))]
        assert new == old


@needs_v11_docs
def test_title_words_find_each_item_of_the_v11_si_under_its_v11_number():
    """REF_TITLES names the figures, notes and data items that the notes cite; on the v11 SI
    each must find exactly the item of that number (the new figure is not in the v11 SI)."""
    held = b12.held_items((V11 / b12.SI_NAME).read_text())
    numbering = b12.Numbering(dict(b12.SLUG_BASE), held)
    for (kind, base), _words in b12.REF_TITLES.items():
        if (kind, base) == ("Fig.", 7):
            continue
        assert numbering.number(kind, base) == base, (kind, base)
    assert numbering.missing == []


@needs_outputs
def test_every_item_a_note_cites_has_title_words(built):
    numbering = b12.Numbering(dict(b12.SLUG_BASE))
    cited = set()
    for t in built.tables.values():
        for c in t.caption:
            b12.renumber_note(c, numbering)  # fails on an item without title words
            for m in b12.CITE.finditer(c):
                kind = b12.KINDS[m.group(1)]
                cited |= {(kind, a) for a, _la, _b, _lb in b12.elements(m) if kind != "Table"}
    assert cited == set(b12.REF_TITLES)


# --------------------------------------------------------------------------------------------
# manuscript_v12/ as it stands


@needs_outputs
def test_the_written_table4_is_current(built):
    if not b12.Folder(V12).table4.exists():
        pytest.skip("manuscript_v12/tables_main/table4_sensitivity.csv not built")
    live = b12.Folder(V12)
    assert live.table4.read_text() == b12.csv_text(built.table4)
    assert live.table4_sources.read_text() == built.sources


@needs_outputs
def test_the_spliced_v12_si_is_current_and_numbered():
    """Once the tables are spliced into manuscript_v12/, its blocks, files and numbering must
    stay current (the --check of the script; whether an item may be cited in the SI only is
    the author's call, so that is not asked here)."""
    live = b12.Folder(V12)
    docs = (live.si, live.main_text, live.methods, live.refs_main)
    if not all(p.exists() for p in docs) or "<!-- si12:table:" not in live.si.read_text():
        pytest.skip("manuscript_v12/supplementary_information.md not spliced yet")
    b12.run_check(live, b12.build_all(live), si_only_ok=True)
