"""Manuscript v8 figures and main tables (scripts/revision/make_figures_v8.py).

Each test comes from a fault of the v7 figures and tables, as the first author's tracked notes on
the v7 manuscript and the v8 plan (docs/revision/MANUSCRIPT_V8_PLAN.md) describe them:

- Fig. 2a showed the partner tiers as crossing lines that were hard to read ("10 or more" ran
  below "3-9"); it is now a grouped bar chart with a legend. Fig. 2b mixed lines, filled and open
  markers; it is now a bar chart of retention and entry.
- The x-axis labels of Figs. 1 and 2 were not equidistant and symmetric: v7's Fig. 2a ran its
  last period to the edge of the axes to make room for line labels, and markers sat off their
  ticks (Fig. 2b's at -0.12 and +0.14). The same rule applies to the period axes of Fig. 4a.
- Fig. 1b carried a second series (ROR institutions only), and the figures and Table 3 named
  analyses by codes (s01, s06, s11) that readers could not follow.
- The main tables stacked three values in one cell (Table 3) and carried sensitivity rows, a
  crosswalk column (Table 1) and meeting-abstract columns (Table 2).
- Rebuilt PDFs differed byte for byte only by their creation date.
- (29 Nov 2026, v10) npj's statistical guidelines ask that charts of summary statistics show
  points, not bars: Figs. 1b, 2a and 2b are dot plots with whiskers. The figures and Table 1
  used words the standard terms avoid ("labeling unit", "records", "paper level", "primary
  window", "other clinical medicine", "affiliation units").

The tests that draw the real figures and tables need the final run's output files and skip
without them; the layout helpers are tested on synthetic data.
"""

import importlib.util
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/revision/make_figures_v8.py"
RUN = ROOT / "outputs_v2/analysis_v2_1/institutions_validated"
V7_TABLES = ROOT / "manuscript_v7/tables_main"
CODE = re.compile(r"\bs(0[1-9]|1[0-2])\b")  # an analysis code (s01-s12)

pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="needs make_figures_v8.py")
needs_run = pytest.mark.skipif(
    not (RUN / "MANIFEST.json").exists(), reason="needs the final run's output files"
)


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def f8():
    mod = load("make_figures_v8")
    mod.setup_matplotlib()
    return mod


@pytest.fixture(scope="module")
def src(f8):
    return f8.sources(RUN)


@pytest.fixture()
def out(f8, tmp_path):
    return f8.Out(tmp_path)


def axes_by_label(fig) -> dict:
    return {ax.get_label(): ax for ax in fig.axes if ax.get_label()}


def bar_centers(ax) -> np.ndarray:
    return np.array(
        [p.get_x() + p.get_width() / 2 for c in ax.containers for p in getattr(c, "patches", [])]
    )


def x_offsets(ax) -> dict[int, set[float]]:
    """For each tick, the distinct x offsets (from the tick) of everything drawn on the axes:
    bars, lines and markers, and line collections (whiskers, intervals, null-mean ticks)."""
    ticks = np.asarray(ax.get_xticks())
    xs: list[float] = list(bar_centers(ax))
    for line in ax.get_lines():
        xs += [float(x) for x in np.atleast_1d(line.get_xdata())]
    for coll in ax.collections:
        for seg in getattr(coll, "get_segments", lambda: [])():
            xs.append(float(np.mean(np.asarray(seg)[:, 0])))
    out: dict[int, set[float]] = {}
    for x in xs:
        k = int(np.argmin(np.abs(ticks - x)))
        out.setdefault(k, set()).add(round(x - ticks[k], 6))
    return out


def assert_equidistant_and_symmetric(ax, n: int) -> None:
    ticks = np.asarray(ax.get_xticks())
    assert len(ticks) == n
    assert np.allclose(np.diff(ticks), 1.0), "the categories are not equally spaced"
    lo, hi = ax.get_xlim()
    assert np.isclose(ticks[0] - lo, 0.5) and np.isclose(hi - ticks[-1], 0.5), (
        f"{ax.get_label()}: margins {ticks[0] - lo:.2f} and {hi - ticks[-1]:.2f}, not half a step"
    )
    for label in ax.get_xticklabels():
        assert label.get_ha() == "center"
    for k, offs in x_offsets(ax).items():
        assert offs == {-o for o in offs} or offs == {0.0}, (
            f"{ax.get_label()}, category {k}: items at {sorted(offs)} are not centered on the tick"
        )


def test_the_script_loads_from_its_path_without_a_sys_modules_entry():
    """A dataclass under postponed annotations raised AttributeError when the script was loaded
    by path without registering it in sys.modules."""
    spec = importlib.util.spec_from_file_location("mf8_unregistered", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.Out(ROOT).figures == ROOT / "figures"


# --- layout helpers (synthetic data) ------------------------------------------------------------


def test_category_axis_is_equidistant_with_half_step_margins(f8):
    """v7's Fig. 2a: xlim (-0.5, 4.3) to fit labels after the last period."""
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    labels = ["2016–2019", "2020–2021", "2022–2023", "2024", "2025"]
    x = f8.category_axis(ax, labels)
    assert list(x) == [0, 1, 2, 3, 4]
    assert [t.get_text() for t in ax.get_xticklabels()] == labels
    assert_equidistant_and_symmetric(ax, 5)
    plt.close(fig)


def test_grouped_bars_center_each_group_on_its_tick_with_whiskers_at_the_interval(f8):
    """v7's Fig. 2b set its two series at -0.12 and +0.14 from the tick."""
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    series = [
        {"values": [10, 20, 30], "lo": [8, 18, 27], "hi": [12, 23, 31], "color": "C0", "label": s}
        for s in ("a", "b", "c", "d")
    ]
    offs = f8.grouped_bars(ax, series)
    f8.category_axis(ax, ["x", "y", "z"])
    assert np.allclose(offs, -offs[::-1]) and np.isclose(offs.mean(), 0)
    centers = bar_centers(ax).reshape(4, 3)  # series by category
    assert np.allclose(centers.mean(axis=0), [0, 1, 2])
    assert_equidistant_and_symmetric(ax, 3)
    whiskers = [c for c in ax.containers if type(c).__name__ == "ErrorbarContainer"]
    assert len(whiskers) == 4
    segs = np.asarray(whiskers[0].lines[2][0].get_segments())
    assert np.allclose(segs[:, 0, 1], [8, 18, 27]) and np.allclose(segs[:, 1, 1], [12, 23, 31])
    plt.close(fig)


def test_grouped_points_center_each_group_on_its_tick_with_whiskers_at_the_interval(f8):
    """npj's statistical guidelines: summary statistics as points, not bars (Figs. 1b and 2)."""
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    series = [
        {"values": [10, 20, 30], "lo": [8, 18, 27], "hi": [12, 23, 31], "color": "C0", "label": s}
        for s in ("a", "b", "c")
    ] + [{"values": [11, 21, 29], "color": "C1", "label": "d", "filled": False}]
    offs = f8.grouped_points(ax, series)
    f8.category_axis(ax, ["x", "y", "z"])
    assert np.allclose(offs, -offs[::-1]) and np.isclose(offs.mean(), 0)
    assert not [p for c in ax.containers for p in getattr(c, "patches", [])]
    pts = series_points(ax)
    assert [ln.get_label() for ln in pts] == ["a", "b", "c", "d"]
    assert pts[-1].get_markerfacecolor() == "white"
    assert_equidistant_and_symmetric(ax, 3)
    whiskers = [c for c in ax.containers if type(c).__name__ == "ErrorbarContainer"]
    assert len(whiskers) == 3
    segs = np.asarray(whiskers[0].lines[2][0].get_segments())
    assert np.allclose(segs[:, 0, 1], [8, 18, 27]) and np.allclose(segs[:, 1, 1], [12, 23, 31])
    with pytest.raises(ValueError, match="does not contain"):
        f8.grouped_points(ax, [{"values": [5], "lo": [6], "hi": [7], "color": "C0", "label": "x"}])
    plt.close(fig)


def test_an_interval_that_misses_its_estimate_stops_the_figure(f8):
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    with pytest.raises(ValueError, match="does not contain"):
        f8.grouped_bars(ax, [{"values": [5], "lo": [6], "hi": [7], "color": "C0", "label": "x"}])
    plt.close(fig)


def test_pdfs_have_no_creation_date_and_rebuild_byte_identically(f8, out):
    import matplotlib.pyplot as plt

    shas = []
    for _ in range(2):
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1])
        f8.save(fig, "probe", out)
        pdf = (out.figures / "probe.pdf").read_bytes()
        assert b"CreationDate" not in pdf
        shas.append((pdf, (out.figures / "probe.png").read_bytes()))
    assert shas[0] == shas[1]


def test_v7_is_restored_after_its_figures_run_into_the_v8_folder(f8, out):
    """Redirecting v7's save() must not outlive the call: a later v7 run would write into v8."""
    v7 = f8.v7
    before = (v7.FIG_DIR, v7.save, v7.source_data)
    with f8.through_v7(out):
        assert v7.FIG_DIR == out.figures and v7.save is not before[1]
    assert (v7.FIG_DIR, v7.save, v7.source_data) == before


# --- figures from the final run -----------------------------------------------------------------


@needs_run
def series_points(ax) -> list:
    """The marker series of a dot plot (not the whisker caps)."""
    caps = {id(c) for eb in ax.containers if hasattr(eb, "has_yerr") for c in eb.lines[1]}
    return [
        ln
        for ln in ax.get_lines()
        if ln.get_marker() not in (None, "None", "") and id(ln) not in caps
    ]


def test_fig2a_is_a_dot_plot_of_the_four_partner_tiers(f8, src, out):
    fig = f8.figure_2(src, out, keep=True)
    ax = axes_by_label(fig)["fig2a"]
    assert not [p for c in ax.containers for p in getattr(c, "patches", [])], "bars are back"
    pts = series_points(ax)
    assert len(pts) == 4 and all(len(ln.get_xdata()) == 5 for ln in pts)
    labels = [t.get_text() for t in fig.legends[0].get_texts()]
    assert labels == ["No partner", "1–2 partners", "3–9 partners", "10 or more partners"]
    # an ordered scale: light (no partner) to dark (10 or more)
    from matplotlib.colors import to_rgb

    lum = [
        np.dot(to_rgb(h.get_markerfacecolor()), [0.299, 0.587, 0.114])
        for h in fig.legends[0].legend_handles
    ]
    assert lum == sorted(lum, reverse=True)
    assert [t.get_text() for t in ax.get_xticklabels()] == [
        "2016–2019",
        "2020–2021",
        "2022–2023",
        "2024",
        "2025",
    ]
    # whiskers at the size-matched 2.5th-97.5th percentiles of each tier
    tiers = pd.read_csv(RUN / "a7_participation/tiers_by_window.csv")
    sm = tiers[
        (tiers.family == "period") & (tiers.variant == "main") & (tiers.basis == "size_matched")
    ]
    whiskers = [c for c in ax.containers if type(c).__name__ == "ErrorbarContainer"]
    for tier, eb in zip(f8.TIERS, whiskers, strict=True):
        segs = np.asarray(eb.lines[2][0].get_segments())
        want = sm[sm.tier == tier].set_index("window").loc[f8.PERIODS]
        assert np.allclose(segs[:, 0, 1], 100 * want["p2_5"])
        assert np.allclose(segs[:, 1, 1], 100 * want["p97_5"])
    assert_equidistant_and_symmetric(ax, 5)


@needs_run
def test_fig2b_is_a_dot_plot_of_retention_and_entry_for_each_pair_of_periods(f8, src, out):
    fig = f8.figure_2(src, out, keep=True)
    ax = axes_by_label(fig)["fig2b"]
    assert not [p for c in ax.containers for p in getattr(c, "patches", [])], "bars are back"
    pts = series_points(ax)
    assert len(pts) == 2 and all(len(ln.get_xdata()) == 4 for ln in pts)
    assert [t.get_text() for t in ax.get_xticklabels()] == [
        "2016–2019\nto 2020–2021",
        "2020–2021\nto 2022–2023",
        "2022–2023\nto 2024",
        "2024\nto 2025",
    ]
    keys = [[t.get_text() for t in leg.get_texts()] for leg in fig.legends]
    assert ["Retention", "Entry"] in keys
    # no full-period markers beside the size-matched points (only the two series and the caps)
    assert [ln.get_label() for ln in pts] == ["Retention", "Entry"]
    assert_equidistant_and_symmetric(ax, 4)


@needs_run
def test_period_axes_are_equidistant_and_symmetric_in_figs_1_2_and_4a(f8, src, out):
    named = {}
    for draw in (f8.figure_1, f8.figure_2, f8.figure_4):
        named.update(axes_by_label(draw(src, out, keep=True)))
    want = {
        "fig1b_institutions": 5,
        "fig1b_ties": 5,
        "fig1c_lcc": 5,
        "fig1c_transitivity": 5,
        "fig2a": 5,
        "fig2b": 4,
        "fig4a_whole": 5,
        "fig4a_fractional": 5,
    }
    for label, n in want.items():
        assert_equidistant_and_symmetric(named[label], n)


@needs_run
def test_the_symmetry_check_fails_on_the_v7_fig_2_that_motivated_it(f8, src, out):
    """The check above must catch the fault: v7's Fig. 2a (axis cut at the last period for line
    labels) and Fig. 2b (series at -0.12 and +0.14 from the tick)."""
    captured: dict = {}
    with f8.through_v7(out, captured=captured):
        f8.v7.figure_2(src, [])
    a, b = captured["fig2"].axes[:2]
    for ax, n in ((a, 5), (b, 4)):
        with pytest.raises(AssertionError):
            assert_equidistant_and_symmetric(ax, n)


@needs_run
def test_fig1b_shows_the_main_network_only(f8, src, out):
    fig = f8.figure_1(src, out, keep=True)
    texts = " ".join(t.get_text() for leg in fig.legends for t in leg.get_texts())
    assert "ROR" not in texts and not CODE.search(texts)
    for label in ("fig1b_institutions", "fig1b_ties"):
        ax = axes_by_label(fig)[label]
        assert not [p for c in ax.containers for p in getattr(c, "patches", [])], "bars are back"
        pts = series_points(ax)
        # full period (open) and size-matched (filled), no ROR-only series
        assert [ln.get_label() for ln in pts] == ["Full period", "Size-matched mean"]
        assert pts[0].get_markerfacecolor() == "white" and pts[1].get_markerfacecolor() != "white"
    shown = " ".join(t.get_text() for t in fig.findobj(f8.Text))
    assert "Publications listing more than one affiliation" in shown
    assert "Records listing" not in shown and "primary window" not in shown
    data = pd.read_csv(out.figures / "source_data/fig1b_institutions_ties.csv")
    assert "variant" not in data.columns and len(data) == 2 * 5
    # panel a is v7's: the annual series and the share of multi-affiliation records
    assert (out.figures / "source_data/fig1a_annual_output.csv").exists()


@needs_run
def test_fig3_keeps_panels_a_to_c_and_its_panel_d_is_supplementary_fig_6(f8, src, out):
    fig, bbox = f8.figure_3(src, out, keep=True)
    letters = sorted(t.get_text() for t in fig.texts if re.fullmatch(r"[a-z]", t.get_text()))
    assert letters == ["a", "b", "c"]
    assert all(f8.top_mm(fig, ax) < f8.FIG3_PANEL_D_TOP for ax in fig.axes)
    assert bbox.height < fig.get_size_inches()[1]  # cut above v7's panel d
    assert not (out.figures / "source_data/fig3d_trend_forest.csv").exists()
    six = f8.sfigure_6(src, out, keep=True)
    rows = pd.read_csv(out.figures / "source_data/sfig6_trend_forest.csv")
    assert len(rows) == 6
    shown = " ".join(t.get_text() for ax in six.axes for t in ax.texts)
    assert "Without the five publications with 50 or more affiliations" in shown
    assert "records" not in shown and "organizations" not in shown
    fig3_text = " ".join(t.get_text() for t in fig.findobj(f8.Text))
    assert "Publication level" in fig3_text and "Paper level" not in fig3_text
    assert not CODE.search(shown), "Supplementary Fig. 6 names an analysis by its code"


@needs_run
def test_supplementary_fig_1_names_its_sensitivity_analysis_in_words(f8, src, out):
    f8.supplementary_1_to_5(src, out)
    for n in range(1, 6):
        assert (out.figures / f"sfig{n}.png").exists() and (out.figures / f"sfig{n}.pdf").exists()
    import matplotlib.pyplot as plt

    fig = plt.figure()
    fig.text(0, 0, "no code here")
    with pytest.raises(ValueError, match="not found"):  # a v7 change to the text shows up
        f8.reword(fig, f8.SFIG1_WORDS)
    plt.close(fig)


# --- tables from the final run ------------------------------------------------------------------


@pytest.fixture(scope="module")
def tables(f8, tmp_path_factory):
    if not (RUN / "MANIFEST.json").exists():
        pytest.skip("needs the final run's output files")
    root = tmp_path_factory.mktemp("v8")
    f8.main(["--out", str(root), "--tables-only"])
    folder = root / "tables_main"
    return {
        p.stem.split("_")[0]: pd.read_csv(p, dtype=str, keep_default_na=False)
        for p in sorted(folder.glob("table*.csv"))
    } | {"manifest": json.loads((folder / "manifest.json").read_text())}


PERIOD_COLS = ["2016–2019", "2020–2021", "2022–2023", "2024", "2025"]


def test_table_1_has_code_domain_and_group_only(tables):
    """v7's Table 1 had a Covers column and a crosswalk column of version 1 labels."""
    t = tables["table1"]
    assert list(t.columns) == ["Code", "Domain", "Analysis group"]
    assert list(t["Code"]) == [f"V{i:02d}" for i in range(1, 24)]
    assert t.iloc[-1]["Analysis group"] == "None (not a domain)"
    # analysis group C is "clinical medicine" (docs/revision/TERMINOLOGY_V10.md), not the codebook
    # draft's "other clinical medicine"
    groups = dict(zip(t["Code"], t["Analysis group"], strict=True))
    assert {groups[f"V{i:02d}"] for i in range(8, 13)} == {"C, clinical medicine"}
    assert not t.apply(lambda c: c.str.contains("crosswalk|version", case=False)).any().any()


def test_tables_2_to_5_have_the_rows_and_columns_of_the_plan(tables):
    t2 = tables["table2"]
    assert list(t2.columns) == ["Measure"] + PERIOD_COLS
    assert list(t2["Measure"]) == [
        "Publications",
        "Institutions",
        "Ties (pairs of collaborating institutions)",
        "Institutions per 2,000 publications, mean (2.5th–97.5th percentile)",
        "Ties per 2,000 publications, mean (2.5th–97.5th percentile)",
    ]
    t3 = tables["table3"]
    assert list(t3.columns) == ["Measure"] + PERIOD_COLS
    assert list(t3["Measure"]) == [
        "Partners per institution, mean (median)",
        "Institutions with no partner, %",
        "Largest connected component, % of institutions, observed",
        "Largest connected component, % of institutions, null model mean (2.5th–97.5th percentile)",
        "Transitivity, observed",
        "Transitivity, null model mean (2.5th–97.5th percentile)",
    ]
    assert list(tables["table4"].columns) == [
        "Period",
        "Leading region",
        "Share of publications, % (95% CI)",
        "Fractional share, % (95% CI)",
    ]
    t5 = tables["table5"]
    assert list(t5.columns) == [
        "Measure",
        "US federal grant",
        "Non-US or international",
        "No grant recorded in PubMed",
    ]
    assert list(t5["Measure"]) == [
        "Publications",
        "Largest connected component, % (size-matched)",
        "Partners per institution, mean (size-matched)",
        "Domains per publication, mean (95% CI)",
        "Units per publication, mean",
        "Publications with a within-institution pair, %",
        "Publications with a between-institution pair, %",
    ]


def test_every_cell_holds_one_value_and_no_analysis_code(tables):
    """v7's Table 3 stacked observed, null and size-matched values on three lines of one cell,
    with band positions ("below") and sensitivity rows named s01-s06."""
    for name in ("table1", "table2", "table3", "table4", "table5"):
        t = tables[name]
        cells = [str(c) for c in list(t.columns) + t.to_numpy().ravel().tolist()]
        assert not any("\n" in c for c in cells), name
        assert not any(CODE.search(c) for c in cells), name
        assert not any(w in " ".join(cells) for w in ("below", "above", "inside", "ROR", "meeting"))


@pytest.mark.skipif(not V7_TABLES.exists(), reason="needs the v7 main tables")
def test_values_are_v7s_values_in_the_new_layout(tables):
    """Plan rule 6: numbers are reused from v7, not recomputed."""
    v7_2 = pd.read_csv(V7_TABLES / "table2_network_size.csv", dtype=str, keep_default_na=False)

    def v7_row(label: str) -> list[str]:  # the main network's row (the first of its name)
        return list(v7_2[v7_2["Measure"] == label].iloc[0][PERIOD_COLS])

    t2 = tables["table2"].set_index("Measure")
    assert list(t2.loc["Publications", PERIOD_COLS]) == v7_row("Network-series publications")
    assert list(t2.loc["Institutions", PERIOD_COLS]) == v7_row("Institutions")
    ties = t2.loc["Ties (pairs of collaborating institutions)", PERIOD_COLS]
    assert list(ties) == v7_row("Distinct ties")
    means = [c.split(" (")[0] for c in t2.iloc[3][PERIOD_COLS]]
    assert means == v7_row("Institutions, size-matched mean")
    v7_4 = pd.read_csv(V7_TABLES / "table4_who_region.csv", dtype=str, keep_default_na=False)
    t4 = tables["table4"]
    assert list(t4["Share of publications, % (95% CI)"]) == list(
        v7_4["Whole-count share, % (Wilson 95% CI)"]
    )
    assert list(t4["Leading region"]) == list(v7_4["Leading WHO region"])
    v7_3 = pd.read_csv(V7_TABLES / "table3_cohesion_null.csv", dtype=str, keep_default_na=False)
    lcc = [cell.split("\n") for cell in v7_3.iloc[:5]["Largest-component share (%)"]]
    t3 = tables["table3"].set_index("Measure")
    observed = t3.loc["Largest connected component, % of institutions, observed", PERIOD_COLS]
    assert list(observed) == [lines[0].split(",")[0] for lines in lcc]


def test_the_manifest_records_each_input_and_output_with_its_checksum(tables):
    m = tables["manifest"]
    assert m["script"] == "scripts/revision/make_figures_v8.py"
    assert m["run_label"] == "validated"
    assert "outputs_v2/analysis_v2_1/institutions_validated/MANIFEST.json" in m["inputs"]
    assert all(re.fullmatch(r"[0-9a-f]{64}", s) for s in m["inputs"].values())
    assert sorted(Path(o).name for o in m["outputs"]) == [
        "table1_domains.csv",
        "table2_network_size.csv",
        "table3_connectivity.csv",
        "table4_who_region.csv",
        "table5_funding.csv",
    ]
