"""Manuscript v11 figures and main Tables 2, 3 and 5 (scripts/revision/make_figures_v11.py).

v11 reports collaboration at two co-primary levels, institutions and standardized units. Each test
comes from a fault the new displays could carry:

- a level of the four-level table missing, or a value of that table drifting from the row of the
  run it repeats (the table is a summary written by the unit run, and Fig. 1d reads it);
- affiliation text drawn against a null model that was never computed for it;
- the new panel moving the existing panels of Fig. 1 out of their order, or overlapping them;
- Fig. 1 too tall for its legend to fit on its page (the legend ran onto the next page);
- the largest value of Fig. 1b sitting on the top of its axis;
- a standardized-unit value in Fig. 2 or Tables 2, 3 and 5 not matching its source row, or the
  institution rows changing when the unit rows are added;
- the unit run computed with another institution run, or with samples of another size.

The tests that draw the real figures and tables need the runs' output files and skip without them.
"""

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/revision/make_figures_v11.py"
RUN = ROOT / "outputs_v2/analysis_v2_1/institutions_validated"
UNITS = ROOT / "outputs_v2/analysis_v2_1/units_std_v2"

pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="needs make_figures_v11.py")
needs_runs = pytest.mark.skipif(
    not ((RUN / "MANIFEST.json").exists() and (UNITS / "MANIFEST.json").exists()),
    reason="needs the institution and standardized-unit runs' output files",
)


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def f11():
    mod = load("make_figures_v11")
    mod.v8.setup_matplotlib()
    return mod


@pytest.fixture(scope="module")
def src(f11):
    return f11.v8.sources(RUN)


@pytest.fixture(scope="module")
def usrc(f11):
    return f11.unit_sources(UNITS)


@pytest.fixture()
def out(f11, tmp_path):
    return f11.Out(tmp_path)


class Altered:
    """A Sources whose named files come back changed (a fault injected into one file)."""

    def __init__(self, base, changes: dict):
        self.base, self.changes = base, changes
        self.run, self.used = base.run, base.used

    def csv(self, rel: str) -> pd.DataFrame:
        df = self.base.csv(rel)
        return self.changes[rel](df.copy()) if rel in self.changes else df

    def __getattr__(self, name):
        return getattr(self.base, name)


def axes_by_label(fig) -> dict:
    return {ax.get_label(): ax for ax in fig.axes if ax.get_label()}


def test_level_rows_cut_a_stacked_file_and_fail_on_a_missing_level(f11):
    df = pd.DataFrame({"level": ["a", "b"], "x": [1, 2]})
    assert f11.level_rows(df, "b").to_dict("records") == [{"x": 2}]
    with pytest.raises(ValueError, match="no rows of level"):
        f11.level_rows(df, "c")
    plain = pd.DataFrame({"x": [1]})
    assert f11.level_rows(plain, "institutions") is plain  # the institution run has no level


def test_taller_figure_keeps_other_sizes_and_restores_v7(f11):
    v7 = f11.v7
    old = v7.new_figure
    with f11.taller_v7_figure(163.0, 226.0):
        tall, other = v7.new_figure(163.0), v7.new_figure(71.0)
        assert np.isclose(tall.get_size_inches()[1] / v7.MM, 226.0)
        assert np.isclose(other.get_size_inches()[1] / v7.MM, 71.0)
    assert v7.new_figure is old
    import matplotlib.pyplot as plt

    plt.close("all")


def test_tint_mixes_toward_white(f11):
    assert f11.tint("#000000", 0.25) == "#bfbfbf"
    assert f11.tint("#0072B2", 1.0).lower() == "#0072b2"
    assert f11.tint("#0072B2", 0.0) == "#ffffff"


# --- the four-level table ----------------------------------------------------------------------


@needs_runs
def test_levels_table_has_four_levels_and_matches_its_sources(f11, src, usrc):
    lv = f11.levels_table(src, usrc)
    assert list(dict.fromkeys(lv["level"])) == f11.LEVELS
    inst = f11.one_row(lv, level="institutions", window="2025-2025")
    net = f11.one_row(
        src.csv("a3_network/network_by_window.csv"),
        family="period",
        variant="main",
        window="2025-2025",
    )
    assert inst["n_nodes"] == net["n_institutions"] and inst["lcc_share"] == net["lcc_share"]


@needs_runs
def test_a_missing_level_stops_the_build(f11, src, usrc):
    bad = Altered(
        usrc,
        {"levels/levels_by_period.csv": lambda d: d[d["level"] != "institution_domain"]},
    )
    with pytest.raises(ValueError, match="levels table: levels"):
        f11.levels_table(src, bad)


@needs_runs
def test_a_value_that_drifted_from_its_source_row_stops_the_build(f11, src, usrc):
    def drift(d):
        k = d.index[
            (d["level"] == "standardized_units")
            & (d["window"] == "2024-2024")
            & (d["family"] == "period")
        ]
        d.loc[k, "lcc_share"] += 0.01
        return d

    bad = Altered(usrc, {"levels/levels_by_period.csv": drift})
    with pytest.raises(ValueError, match="standardized_units 2024-2024, lcc_share"):
        f11.levels_table(src, bad)

    def null_drift(d):
        k = d.index[(d["level"] == "institutions") & (d["window"] == "2016-2019")]
        d.loc[k, "lcc_share_band_lo"] -= 0.02
        return d

    with pytest.raises(ValueError, match="institutions 2016-2019, lcc_share_band_lo"):
        f11.levels_table(src, Altered(usrc, {"levels/levels_by_period.csv": null_drift}))


@needs_runs
def test_affiliation_text_carries_no_null_model(f11, src, usrc):
    def give_null(d):
        d.loc[d["level"] == "affiliation_text", "lcc_share_null_mean"] = 0.5
        return d

    bad = Altered(usrc, {"levels/levels_by_period.csv": give_null})
    with pytest.raises(ValueError, match="affiliation text has a null value"):
        f11.levels_table(src, bad)


# --- Fig. 1 --------------------------------------------------------------------------------------


def test_compress_layout_maps_axes_texts_and_keys(f11):
    import matplotlib.pyplot as plt

    v7 = f11.v7
    fig = v7.new_figure(100.0)
    a = v7.axes_mm(fig, 10, 10, 50, 40)
    b = v7.axes_mm(fig, 10, 60, 50, 30)
    v7.letter(fig, 2, 58, "b")
    v7.key_row(fig, 10, 55, [v7.key("open", v7.INK2, label="x")])
    f11.compress_layout(fig, ((0, 0), (10, 10), (50, 30), (60, 35), (90, 50), (100, 55)))
    assert np.isclose(fig.get_size_inches()[1] / v7.MM, 55)
    for ax, top, height in ((a, 10, 20), (b, 35, 15)):
        assert np.isclose(f11.v8.top_mm(fig, ax), top)
        assert np.isclose(ax.get_position().height * 55, height)
    (letter,) = fig.texts
    assert np.isclose((1 - letter.get_position()[1]) * 55, 34.0)
    (leg,) = fig.legends
    box = leg.get_bbox_to_anchor().transformed(fig.transFigure.inverted())
    assert np.isclose((1 - box.y1) * 55, 32.5)
    with pytest.raises(ValueError, match="does not span"):
        f11.compress_layout(fig, ((0, 0), (40, 20)))
    with pytest.raises(ValueError, match="rise"):
        f11.compress_layout(fig, ((0, 0), (30, 20), (20, 25), (55, 40)))
    plt.close("all")


def test_fig1_layout_keeps_the_panel_order_and_shortens_the_figure(f11):
    drawn, placed = (np.array(v) for v in zip(*f11.FIG1_LAYOUT, strict=True))
    assert drawn[-1] == f11.FIG1_HEIGHT and (np.diff(placed) > 0).all()
    # figure and legend on one 9 in page: at 180 mm wide, at most about 170 mm tall
    assert placed[-1] <= 170


@needs_runs
def test_fig1_keeps_panels_a_to_c_in_order_and_adds_panel_d(f11, src, usrc, out):
    v8 = f11.v8
    old = v8.figure_1(src, out, keep=True)
    new = f11.figure_1(src, usrc, out, keep=True)
    tops_old = sorted(round(v8.top_mm(old, a), 3) for a in old.axes)
    tops_new = sorted(round(v8.top_mm(new, a), 3) for a in new.axes)
    want = [round(float(np.interp(y, *zip(*f11.FIG1_LAYOUT, strict=True))), 3) for y in tops_old]
    assert tops_new[: len(tops_old)] == want, "panels a-c are not where the layout puts them"
    assert len(new.axes) == len(old.axes) + 1
    assert np.isclose(new.get_size_inches()[1] / f11.v7.MM, f11.FIG1_LAYOUT[-1][1])
    # no two axes overlap vertically when they share a column
    boxes = [a.get_position() for a in new.axes]
    for i, p in enumerate(boxes):
        for q in boxes[i + 1 :]:
            if p.x0 < q.x1 and q.x0 < p.x1:
                assert p.y1 <= q.y0 + 1e-9 or q.y1 <= p.y0 + 1e-9
    (inst,) = [a for a in new.axes if a.get_ylabel() == "Institutions"]
    assert inst.get_ylim()[1] == f11.FIG1B_INSTITUTIONS_TOP
    assert max(max(line.get_ydata()) for line in inst.get_lines() if len(line.get_ydata())) < (
        0.95 * f11.FIG1B_INSTITUTIONS_TOP
    )
    letters = sorted(t.get_text() for t in new.texts if t.get_text() in "abcd")
    assert letters == ["a", "b", "c", "d"]
    ax = axes_by_label(new)["fig1d_levels"]
    assert list(ax.get_xticks()) == [0, 1, 2, 3, 4]
    lo, hi = ax.get_xlim()
    assert np.isclose(lo, -0.5) and np.isclose(hi, 4.5)
    assert new.get_size_inches()[1] / f11.v7.MM <= 247, "taller than an npj page"
    # every drawn artist of panel d lies inside the figure
    new.canvas.draw()
    bb = ax.get_tightbbox(new.canvas.get_renderer())
    assert bb.y0 >= 0
    import matplotlib.pyplot as plt

    plt.close("all")


@needs_runs
def test_fig1d_source_data_equal_the_levels_table_and_skip_the_text_null(f11, src, usrc, out):
    f11.figure_1(src, usrc, out)
    sd = pd.read_csv(out.figures / "source_data/fig1d_levels_lcc.csv")
    assert len(sd) == 4 * 5 and list(dict.fromkeys(sd["level"])) == f11.LEVELS
    lv = f11.levels_table(src, usrc)
    for r in sd.itertuples():
        want = f11.one_row(lv, level=r.level, window=r.window)
        assert np.isclose(r.observed, want["lcc_share"])
        assert np.isclose(r.size_matched_mean, want["sm_lcc_share_mean"])
    text = sd[sd["level"] == "affiliation_text"]
    assert not text["null_computed"].any() and text["null_mean"].isna().all()
    assert sd[sd["level"] != "affiliation_text"]["null_computed"].all()


# --- Fig. 2 --------------------------------------------------------------------------------------


@needs_runs
def test_fig2_shows_both_levels_with_values_from_their_runs(f11, src, usrc, out):
    fig = f11.figure_2(src, usrc, out, keep=True)
    labels = set(axes_by_label(fig))
    assert {
        "fig2a_institutions",
        "fig2a_standardized_units",
        "fig2b_institutions",
        "fig2b_standardized_units",
    } <= labels
    import matplotlib.pyplot as plt

    plt.close(fig)
    f11.figure_2(src, usrc, out)
    tiers = pd.read_csv(out.figures / "source_data/fig2a_tiers.csv")
    ret = pd.read_csv(out.figures / "source_data/fig2b_retention_entry.csv")
    assert set(tiers["level"]) == set(ret["level"]) == {"institutions", "standardized_units"}
    ut = usrc.csv("a7_participation/tiers_by_window.csv")
    r = f11.one_row(
        ut,
        family="period",
        variant="main",
        basis="size_matched",
        window="2025-2025",
        tier="3-9 partners",
    )
    got = f11.one_row(tiers, level="standardized_units", window="2025-2025", tier="3-9 partners")
    assert np.isclose(got["share"], r["share"])
    ur = usrc.csv("a7_participation/retention.csv")
    r = f11.one_row(
        ur,
        family="period",
        variant="main",
        basis="size_matched",
        window_from="2024-2024",
        window_to="2025-2025",
    )
    got = f11.one_row(ret, level="standardized_units", measure="entry", window_from="2024-2024")
    assert np.isclose(got["size_matched"], r["entry"])
    # the institutions' values are v10's
    v10 = ROOT / "manuscript_v10/figures/source_data/fig2b_retention_entry.csv"
    if v10.exists():
        old = pd.read_csv(v10)
        new = ret[ret["level"] == "institutions"].drop(columns="level").reset_index(drop=True)
        pd.testing.assert_frame_equal(new, old[new.columns], check_dtype=False)


# --- Tables 2, 3 and 5 ---------------------------------------------------------------------------


@needs_runs
def test_table2_keeps_v8_rows_and_adds_unit_rows_from_the_unit_run(f11, src, usrc, out):
    t = f11.table_2(src, usrc, out)
    v8_rows = f11.v8_table(f11.v8.table_2, src)
    pd.testing.assert_frame_equal(t.iloc[: len(v8_rows)], v8_rows)
    assert list(t["Measure"][len(v8_rows) :]) == [
        "Standardized units",
        "Ties (pairs of collaborating standardized units)",
        "Standardized units per 2,000 publications, mean (2.5th–97.5th percentile)",
        "Ties between standardized units per 2,000 publications, mean (2.5th–97.5th percentile)",
    ]
    net = f11.level_rows(usrc.csv("a3_network/network_by_window.csv"), "standardized_units")
    r = f11.one_row(net, family="period", variant="main", window="2022-2023")
    assert t.loc[t["Measure"] == "Standardized units", "2022–2023"].item() == f"{r['n_nodes']:,}"


@needs_runs
def test_table2_stops_when_the_unit_run_counts_other_publications(f11, src, usrc, out):
    def fewer(d):
        d.loc[d["level"] == "standardized_units", "n_publications_network_series"] -= 1
        return d

    bad = Altered(usrc, {"a3_network/network_by_window.csv": fewer})
    with pytest.raises(ValueError, match="network-series publications"):
        f11.table_2(src, bad, out)


@needs_runs
def test_table3_has_one_block_per_level_with_the_same_measures(f11, src, usrc, out):
    t = f11.table_3(src, usrc, out)
    assert list(t.columns[:2]) == ["Level", "Measure"]
    assert list(dict.fromkeys(t["Level"])) == ["Institutions", "Standardized units"]
    inst, units = t[t["Level"] == "Institutions"], t[t["Level"] == "Standardized units"]
    assert len(inst) == len(units) == 6
    v8_rows = f11.v8_table(f11.v8.table_3, src)
    pd.testing.assert_frame_equal(inst.drop(columns="Level").reset_index(drop=True), v8_rows)
    # the same generic rows rebuild v8's institution block (no drift between the two blocks)
    cells = f11.connectivity_rows(
        src.csv("a3_network/network_by_window.csv"),
        src.csv("a4_null/null_by_window.csv"),
        "institution",
        "institutions",
    )
    assert [list(v.values()) for v in cells.values()] == v8_rows.iloc[:, 1:].values.tolist()
    net = f11.level_rows(usrc.csv("a3_network/network_by_window.csv"), "standardized_units")
    r = f11.one_row(net, family="period", variant="main", window="2025-2025")
    row = units[units["Measure"].str.endswith("% of standardized units, observed")]
    assert row["2025"].item() == f"{100 * r['lcc_share']:.1f}"
    assert not units["Measure"].str.contains("institution").any()


@needs_runs
def test_table5_adds_unit_rows_under_the_institution_rows(f11, src, usrc, out):
    t = f11.table_5(src, usrc, out)
    m = list(t["Measure"])
    i = m.index("Partners per institution, mean (size-matched)")
    assert m[i + 1 : i + 3] == [label for _, label in f11.T5_UNIT_ROWS]
    assert "Largest connected component, institutions, % (size-matched)" in m
    usm = usrc.csv("a10_funding/network_by_stratum_size_matched.csv")
    r = f11.one_row(
        usm,
        family="pooled",
        window="2016-2025",
        variant="main",
        stratum="no grant recorded in PubMed",
        metric="lcc_share",
    )
    cell = t.loc[t["Measure"] == f11.T5_UNIT_ROWS[0][1], "No grant recorded in PubMed"].item()
    assert cell == f"{100 * r['mean']:.1f}"


@needs_runs
def test_table5_names_the_units_counted_per_publication(f11, src, usrc, out):
    """Second-round check, 30 Nov 2026: under the standardized-unit rows, "Units per
    publication" read as standardized units, but it counts affiliation units."""
    m = list(f11.table_5(src, usrc, out)["Measure"])
    assert "Affiliation units per publication, mean" in m
    assert "Units per publication, mean" not in m


@needs_runs
def test_table5_stops_when_the_samples_differ_in_size(f11, src, usrc, out):
    def other_m(d):
        d["m"] = 1000
        return d

    bad = Altered(usrc, {"a10_funding/network_by_stratum_size_matched.csv": other_m})
    with pytest.raises(ValueError, match="not one size"):
        f11.table_5(src, bad, out)


@needs_runs
def test_the_unit_run_must_name_the_institution_run(f11, tmp_path):
    man = json.loads((UNITS / "MANIFEST.json").read_text())
    inst = json.loads((RUN / "MANIFEST.json").read_text())
    assert f11.check_unit_run(UNITS, inst)["stage"] == "units_std_v2"
    man["institution_run"]["commit"] = "0" * 40
    (tmp_path / "MANIFEST.json").write_text(json.dumps(man))
    with pytest.raises(SystemExit, match="another institution run"):
        f11.check_unit_run(tmp_path, inst)


@needs_runs
def test_manifest_records_both_runs_and_every_output(f11, tmp_path):
    written = f11.main(["--out", str(tmp_path), "--tables-only"])
    man = json.loads((tmp_path / "tables_main/manifest.json").read_text())
    assert man["script"] == "scripts/revision/make_figures_v11.py"
    assert man["units_run"].endswith("units_std_v2") and man["units_run_commit"]
    assert any(k.startswith("outputs_v2/analysis_v2_1/units_std_v2/") for k in man["inputs"])
    assert set(man["outputs"]) == set(written)
