"""Manuscript v12 figures and main Tables 1-3 (scripts/revision/make_figures_v12.py).

v12 reports collaboration at two levels only, institutions and standardized units, in the terms of
docs/revision/V12_BUILD_SPEC.md. Each test comes from a fault the new displays could carry:

- a retired term left in a figure or a table ("size-matched", "paper size", "null model" outside
  the one key that may name it, "transitivity" alone, "reference", "affiliation text" without
  "raw"), or a v8 wording that changed under v12 without the build noticing;
- Fig. 1 too tall for its page, a key running off the figure (the first draft of the key was cut
  at the right edge), the two levels' markers and bands colliding, a panel drawn from other
  values than the runs' own, or v11's panels b-d left in it;
- the reworded key of Fig. 3b running into panel c, or its count overlapping the key's second
  line;
- a Supplementary Figure or its source data written under the wrong number, files of an earlier
  build left beside the new ones, or the new Supplementary Figure losing a panel when it is cut
  out of v11's Fig. 1;
- Table 1 naming a domain or a group otherwise than the configuration, Table 2 or 3 holding a
  value that is not v11's, a block row with a value in it, an empty cell or a dash;
- v12's use of v8 and v11 changing what v11 builds.

The tests that draw the real figures and tables need the runs' output files and skip without them.
"""

import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from matplotlib.colors import to_hex

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/revision/make_figures_v12.py"
RUN = ROOT / "outputs_v2/analysis_v2_1/institutions_validated"
UNITS = ROOT / "outputs_v2/analysis_v2_1/units_std_v2"
V11 = ROOT / "manuscript_v11"
PERIOD_LABELS = ["2016–2019", "2020–2021", "2022–2023", "2024", "2025"]

pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="needs make_figures_v12.py")
needs_runs = pytest.mark.skipif(
    not ((RUN / "MANIFEST.json").exists() and (UNITS / "MANIFEST.json").exists()),
    reason="needs the institution and standardized-unit runs' output files",
)


@pytest.fixture(scope="module")
def f12():
    spec = importlib.util.spec_from_file_location("make_figures_v12", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["make_figures_v12"] = mod
    spec.loader.exec_module(mod)
    mod.v8.setup_matplotlib()
    return mod


@pytest.fixture(scope="module")
def src(f12):
    return f12.v8.sources(RUN)


@pytest.fixture(scope="module")
def usrc(f12):
    return f12.v11.unit_sources(UNITS)


@pytest.fixture()
def out(f12, tmp_path):
    return f12.Out(tmp_path)


@pytest.fixture(scope="module")
def built(f12, tmp_path_factory):
    """One whole build (figures and tables) in a temporary folder."""
    folder = tmp_path_factory.mktemp("v12")
    written = f12.main(["--out", str(folder)])
    return folder, written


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


def close_all():
    import matplotlib.pyplot as plt

    plt.close("all")


def axes_by_label(fig) -> dict:
    return {ax.get_label(): ax for ax in fig.axes if ax.get_label()}


def mm_boxes(fig, artists) -> list[tuple[float, float, float, float]]:
    """left, top, right, bottom of each drawn artist, in millimeters from the figure's top left."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    w, h = fig.get_size_inches() * 25.4
    boxes = []
    for artist in artists:
        bb = artist.get_window_extent(renderer).transformed(fig.transFigure.inverted())
        boxes.append((bb.x0 * w, (1 - bb.y1) * h, bb.x1 * w, (1 - bb.y0) * h))
    return boxes


def overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def key_entries(fig) -> list[list[str]]:
    return [[t.get_text() for t in leg.get_texts()] for leg in fig.legends]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- terms ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Size-matched mean (2,000 publications per draw)",
        "Consecutive periods, institutions, size-matched",
        "Null model, 2.5th–97.5th percentiles",
        "Null-model mean",
        "Transitivity",
        "Within paper-size strata (crude, Wilson 95% CI)",
        "Standardized for paper size and institutions (bootstrap 95% CI)",
        "inside the reference band (2.5th–97.5th)",
        "Reference, 2.5th–97.5th percentiles",
        "Affiliation units per publication, mean",
        "Affiliation text",
        "Affiliation strings as nodes",
        "means of samples of equal size",
        "compared at a common size",
        "LCC share (%)",
    ],
)
def test_a_retired_term_is_found(f12, text):
    assert f12.retired_terms(text), text


@pytest.mark.parametrize(
    "text",
    [
        "Expected by chance (null model), mean and 2.5th–97.5th percentiles",
        "Clustering (transitivity)",
        "Clustering (expected by chance)",
        "Raw affiliation text",
        "Equal-size samples, mean and 2.5th–97.5th percentiles",
        "Units per publication, mean",
        "By number of units per publication (unadjusted, Wilson 95% CI)",
        "Share in the largest component (%)",
        "Standardized units",
        "within the range expected by chance\n(2.5th–97.5th percentiles)",
    ],
)
def test_the_v12_wordings_carry_no_retired_term(f12, text):
    assert f12.retired_terms(text) == []


def test_a_figure_with_a_retired_term_or_two_null_models_stops(f12):
    fig = f12.v7.new_figure(40)
    ax = f12.v7.axes_mm(fig, 20, 5, 100, 25)
    ax.set_title("Distinct partners per institution, equal-size samples")
    ax.set_ylabel("Clustering (transitivity)")
    f12.check_figure_terms(fig, "ok")
    key = f12.v7.key_row(fig, 20, 1, [f12.v7.key("point", label=f12.KEY_CHANCE)])
    f12.check_figure_terms(fig, "one key names the null model")
    ax.set_xlabel("Expected by chance (null model)")
    with pytest.raises(ValueError, match="null model is named 2 times"):
        f12.check_figure_terms(fig, "twice")
    ax.set_xlabel("")
    key.remove()
    ax.set_title("Distinct partners per institution, size-matched")
    with pytest.raises(ValueError, match="retired terms in the figure.*size-matched"):
        f12.check_figure_terms(fig, "fig2")
    close_all()


@needs_runs
def test_the_build_stops_on_a_retired_term_in_a_figure_or_a_table(f12, src, usrc, out, monkeypatch):
    """Fault: the checks exist but a figure or a table is written without passing them. A v8
    wording left as it was (no entry in the v12 word lists), a retired label in Fig. 1 and a
    retired row label in a table must each stop the build before the file is written."""
    with monkeypatch.context() as m:
        measure = dict(f12.FIG1_MEASURE)
        measure["transitivity"] = ("Transitivity", *measure["transitivity"][1:])
        m.setattr(f12, "FIG1_MEASURE", measure)
        with pytest.raises(ValueError, match="fig1: retired terms in the figure"):
            f12.figure_1(src, usrc, out)
    assert not (out.figures / "fig1.png").exists()
    close_all()
    with monkeypatch.context() as m:
        m.setattr(f12, "SFIG_WORDS", {})
        with pytest.raises(ValueError, match="sfig3: retired terms in the figure"):
            f12.supplementary_figures(src, usrc, out)
    assert not (out.figures / "sfig3.png").exists()
    assert f12.v8.save is f12.save, "v8's save function is put back after the stop"
    close_all()
    with monkeypatch.context() as m:
        rows = list(f12.TABLE3_ROWS)
        rows[-1] = ("Affiliation units per publication, mean", "n_units")
        m.setattr(f12, "TABLE3_ROWS", tuple(rows))
        with pytest.raises(ValueError, match="table3_funding: retired terms"):
            f12.table_3(src, usrc, out)
    assert not (out.tables / "table3_funding.csv").exists()


# --- the two levels by period --------------------------------------------------------------------


@needs_runs
def test_two_levels_holds_each_runs_own_values(f12, src, usrc):
    frame = f12.two_levels(src, usrc)
    assert list(dict.fromkeys(frame["level"])) == ["institutions", "standardized_units"]
    assert len(frame) == 2 * 5 and set(frame["window"]) == set(f12.PERIODS)
    net = src.csv("a3_network/network_by_window.csv")
    unet = f12.v11.level_rows(usrc.csv("a3_network/network_by_window.csv"), "standardized_units")
    for level, table, nodes in (
        ("institutions", net, "n_institutions"),
        ("standardized_units", unet, "n_nodes"),
    ):
        for p in f12.PERIODS:
            r = f12.one_row(frame, level=level, window=p)
            want = f12.one_row(table, family="period", variant="main", window=p)
            assert r["n_nodes"] == want[nodes] and r["n_edges"] == want["n_edges"]
            assert r["lcc_share"] == want["lcc_share"]
            assert r["transitivity"] == want["transitivity"]
            assert r["median_partners"] == want["median_partners"]
    # the four-level table of the unit run repeats both levels: the same values, by another path
    lv = f12.v11.levels_table(src, usrc)
    for r in frame.itertuples():
        want = f12.one_row(lv, level=r.level, window=r.window)
        for mine, theirs in (
            ("lcc_share_null_mean", "lcc_share_null_mean"),
            ("lcc_share_null_lo", "lcc_share_band_lo"),
            ("lcc_share_sm_mean", "sm_lcc_share_mean"),
            ("lcc_share_sm_p97_5", "sm_lcc_share_p97_5"),
            ("transitivity_null_mean", "transitivity_null_mean"),
            ("transitivity_null_hi", "transitivity_band_hi"),
            ("transitivity_sm_mean", "sm_transitivity_mean"),
            ("transitivity_sm_p2_5", "sm_transitivity_p2_5"),
        ):
            assert np.isclose(getattr(r, mine), want[theirs], rtol=1e-12, atol=0), (r.level, mine)
    assert set(frame["m"]) == {2000}
    assert set(frame["n_samples"]) == {1000} and set(frame["n_randomizations"]) == {1000}


@needs_runs
def test_two_levels_stops_on_inconsistent_inputs(f12, src, usrc):
    def fewer(d):
        d.loc[d["level"] == "standardized_units", "n_publications_network_series"] -= 1
        return d

    with pytest.raises(ValueError, match="network-series publications"):
        f12.two_levels(src, Altered(usrc, {"a3_network/network_by_window.csv": fewer}))

    def drift(d):
        k = d.index[
            (d["level"] == "standardized_units")
            & (d["window"] == "2024-2024")
            & (d["metric"] == "transitivity")
            & (d["null_rows"] == "all")
        ]
        d.loc[k, "observed"] += 0.01
        return d

    with pytest.raises(ValueError, match="standardized_units 2024-2024, transitivity"):
        f12.two_levels(src, Altered(usrc, {"a4_null/null_by_window.csv": drift}))

    def other_m(d):
        d.loc[(d["window"] == "2025-2025") & (d["metric"] == "lcc_share"), "m"] = 1500
        return d

    with pytest.raises(ValueError, match="publications per equal-size sample"):
        f12.two_levels(Altered(src, {"a2_structure/subsample_summary.csv": other_m}), usrc)

    def band_misses(d):
        d.loc[(d["window"] == "2016-2019") & (d["metric"] == "lcc_share"), "band_lo"] = 0.99
        return d

    with pytest.raises(ValueError, match="null band misses its mean"):
        f12.two_levels(Altered(src, {"a4_null/null_by_window.csv": band_misses}), usrc)


# --- Fig. 1 --------------------------------------------------------------------------------------


@pytest.fixture()
def fig1(f12, src, usrc, out):
    fig = f12.figure_1(src, usrc, out, keep=True)
    yield fig
    close_all()


def panel_marks(f12, ax) -> dict:
    """What a level panel draws, by level color: open and filled markers, bars and bands."""
    marks = {}
    for level in f12.LEVELS:
        color = f12.LEVEL_COLOR[level].lower()
        lines = [ln for ln in ax.lines if ln.get_marker() == f12.LEVEL_MARKER[level]]
        open_ = [ln for ln in lines if to_hex(ln.get_mec()) == color]
        filled = [ln for ln in lines if to_hex(ln.get_mfc()) == color]
        segments = [
            seg
            for coll in ax.collections
            if to_hex(coll.get_colors()[0]) == color
            for seg in coll.get_segments()
        ]
        marks[level] = {
            "open": sorted((float(ln.get_xdata()[0]), float(ln.get_ydata()[0])) for ln in open_),
            "filled": sorted((float(ln.get_xdata()[0]), float(ln.get_ydata()[0])) for ln in filled),
            "bars": sorted((s[0][0], s[0][1], s[1][1]) for s in segments if s[0][0] == s[1][0]),
            "means": sorted((s[0][0], s[1][0], s[0][1]) for s in segments if s[0][1] == s[1][1]),
            "bands": sorted(
                (p.get_x(), p.get_x() + p.get_width(), p.get_y(), p.get_y() + p.get_height())
                for p in ax.patches
                if to_hex(p.get_facecolor()) == f12.v11.tint(f12.LEVEL_COLOR[level]).lower()
            ),
            "lines": lines,
        }
    return marks


@needs_runs
def test_fig1_is_compact_and_holds_a_b_and_c_only(f12, fig1):
    w, h = fig1.get_size_inches()
    assert np.isclose(w * 25.4, 180.0) and np.isclose(h * 25.4, f12.FIG1_HEIGHT)
    assert h <= 6.0, "taller than the page leaves room for (at most about 6 in)"
    labels = axes_by_label(fig1)
    assert set(labels) == {"fig1b_largest_component", "fig1c_clustering"}
    assert len(fig1.axes) == 4, "panel a (two axes) and the two level panels"
    assert sorted(t.get_text() for t in fig1.texts) == ["a", "b", "c"]
    b, c = labels["fig1b_largest_component"], labels["fig1c_clustering"]
    # b and c side by side, below a
    (pb, pc) = (b.get_position(), c.get_position())
    assert np.isclose(pb.y0, pc.y0) and np.isclose(pb.y1, pc.y1) and pb.x1 < pc.x0
    for a in fig1.axes:
        if not a.get_label():
            assert a.get_position().y0 > pb.y1
    assert b.get_ylabel() == "Share in the largest component (%)"
    assert c.get_ylabel() == "Clustering (transitivity)"
    # the scales the legend states: b from zero, c from 0.2 (points and intervals, not bars)
    assert b.get_ylim() == (0.0, 100.0) and c.get_ylim() == (0.2, 1.0)
    for ax in (b, c):
        assert [t.get_text() for t in ax.get_xticklabels()] == PERIOD_LABELS
        assert list(ax.get_xticks()) == [0, 1, 2, 3, 4] and ax.get_xlim() == (-0.5, 4.5)
    # nothing is drawn outside the figure
    fig1.canvas.draw()
    tight = fig1.get_tightbbox(fig1.canvas.get_renderer())
    assert tight.x0 >= 0 and tight.y0 >= 0 and tight.x1 <= w and tight.y1 <= h


@needs_runs
def test_fig1_panel_a_is_where_v11_put_it(f12, src, usrc, out, fig1):
    old = f12.v11.figure_1(src, usrc, out, keep=True)

    def panel_a(fig) -> list[tuple[float, float]]:
        """(top, height) in millimeters of the two axes of panel a."""
        h = fig.get_size_inches()[1] * 25.4
        return sorted(
            (round(f12.v8.top_mm(fig, a), 3), round(a.get_position().height * h, 3))
            for a in fig.axes
            if not a.get_label()
        )

    assert panel_a(fig1) == panel_a(old) == [(6.0, 25.0), (34.0, 11.0)]


@needs_runs
def test_fig1_has_one_key_in_the_wording_of_the_specification(f12, fig1):
    assert key_entries(fig1) == [
        ["Institutions", "Standardized units"],
        [
            "Full period",
            "Equal-size samples, mean and 2.5th–97.5th percentiles",
            "Expected by chance (null model), mean and 2.5th–97.5th percentiles",
        ],
    ]
    w = fig1.get_size_inches()[0] * 25.4
    boxes = mm_boxes(fig1, fig1.legends)
    panels = mm_boxes(fig1, fig1.axes)
    letters = mm_boxes(fig1, fig1.texts)
    a_bottom = max(p[3] for p, a in zip(panels, fig1.axes, strict=True) if not a.get_label())
    bc_top = min(p[1] for p, a in zip(panels, fig1.axes, strict=True) if a.get_label())
    for box in boxes:
        assert box[0] >= 2 and box[2] <= w - 2, "a key runs off the figure"
        assert a_bottom < box[1] and box[3] < bc_top, "the key is not between a and b-c"
        assert not any(overlap(box, other) for other in panels + letters)
    assert not overlap(*boxes)
    # institutions in v11's blue with circles, standardized units in v11's orange with squares
    handles = fig1.legends[0].legend_handles
    assert [to_hex(h.get_mfc()) for h in handles] == ["#0072b2", "#d55e00"]
    assert [h.get_marker() for h in handles] == ["o", "s"]
    assert f12.LEVEL_COLOR["institutions"] == f12.v7.ACCENT
    assert f12.LEVEL_COLOR["standardized_units"] == f12.v7.OI_VERM


@needs_runs
def test_fig1_panels_draw_the_runs_values_in_the_encodings_of_v11s_panel_d(f12, src, usrc, fig1):
    frame = f12.two_levels(src, usrc)
    for name, metric, scale in (
        ("fig1b_largest_component", "lcc_share", 100.0),
        ("fig1c_clustering", "transitivity", 1.0),
    ):
        marks = panel_marks(f12, axes_by_label(fig1)[name])
        for level in f12.LEVELS:
            rows = [f12.one_row(frame, level=level, window=p) for p in f12.PERIODS]
            m = marks[level]
            assert len(m["open"]) == len(m["filled"]) == len(m["bars"]) == 5
            assert len(m["means"]) == len(m["bands"]) == 5
            for i, r in enumerate(rows):
                assert np.isclose(m["open"][i][1], scale * r[metric])
                assert np.isclose(m["filled"][i][1], scale * r[f"{metric}_sm_mean"])
                assert np.allclose(
                    m["bars"][i][1:],
                    [scale * r[f"{metric}_sm_p2_5"], scale * r[f"{metric}_sm_p97_5"]],
                )
                assert np.isclose(m["means"][i][2], scale * r[f"{metric}_null_mean"])
                assert np.allclose(
                    m["bands"][i][2:],
                    [scale * r[f"{metric}_null_lo"], scale * r[f"{metric}_null_hi"]],
                )
                # the full-period value sits on its band's position; the equal-size mean on its
                # bar, right of it; all four inside the period's slot
                band_mid = (m["bands"][i][0] + m["bands"][i][1]) / 2
                assert np.isclose(m["open"][i][0], band_mid)
                assert np.isclose(m["filled"][i][0], m["bars"][i][0])
                assert i - 0.5 < m["bands"][i][0] < m["open"][i][0] < m["filled"][i][0] < i + 0.5
        # institutions left of standardized units in every period
        for i in range(5):
            assert marks["institutions"]["filled"][i][0] < marks["standardized_units"]["open"][i][0]


@needs_runs
def test_fig1_levels_do_not_collide(f12, fig1):
    """No two markers overlap, and no marker of one level sits on the other level's band."""
    fig1.canvas.draw()
    px = fig1.dpi / 72
    for name in ("fig1b_largest_component", "fig1c_clustering"):
        ax = axes_by_label(fig1)[name]
        marks = panel_marks(f12, ax)
        to_px = ax.transData.transform
        discs = []
        for level in f12.LEVELS:
            for ln in marks[level]["lines"]:
                center = to_px((ln.get_xdata()[0], ln.get_ydata()[0]))
                radius = (ln.get_markersize() / 2 + ln.get_markeredgewidth() / 2) * px
                discs.append((level, center, radius))
        for i, (_, c1, r1) in enumerate(discs):
            for _, c2, r2 in discs[i + 1 :]:
                assert np.hypot(*(c1 - c2)) > r1 + r2, f"{name}: two markers overlap"
        for level, other in (f12.LEVELS, f12.LEVELS[::-1]):
            for x0, x1, y0, y1 in marks[other]["bands"]:
                (bx0, by0), (bx1, by1) = to_px((x0, y0)), to_px((x1, y1))
                for lv, (cx, cy), r in discs:
                    if lv != level:
                        continue
                    dx = max(bx0 - cx, 0, cx - bx1)
                    dy = max(by0 - cy, 0, cy - by1)
                    assert np.hypot(dx, dy) > r, f"{name}: a {level} marker on a {other} band"
        low, high = ax.get_ylim()
        ys = [y for lv in f12.LEVELS for _, y0, y1 in marks[lv]["bars"] for y in (y0, y1)]
        ys += [y for lv in f12.LEVELS for b in marks[lv]["bands"] for y in b[2:]]
        assert low < min(ys) and max(ys) < high, f"{name}: a symbol is cut by the axis"


@needs_runs
def test_fig1_source_data_are_the_two_levels_and_not_v11s_panels(f12, src, usrc, out):
    f12.figure_1(src, usrc, out)
    folder = out.figures / "source_data"
    assert sorted(p.name for p in folder.glob("*.csv")) == [
        "fig1a_annual_output.csv",
        "fig1b_largest_component.csv",
        "fig1c_clustering.csv",
    ]
    # every column against the runs' own files, read here and not through two_levels (fault: a
    # column of the source data filled from another one, which no comparison with the table
    # that also fills the panels would show)
    runs = {
        "institutions": (RUN, None, "n_institutions"),
        "standardized_units": (UNITS, "standardized_units", "n_nodes"),
    }

    def run_row(level: str, rel: str, **where) -> pd.Series:
        run, in_file, _ = runs[level]
        d = pd.read_csv(run / rel)
        if in_file is not None:
            d = d[d["level"] == in_file]
        for column, value in {"family": "period", "variant": "main", **where}.items():
            d = d[d[column] == value]
        assert len(d) == 1, (level, rel, where)
        return d.iloc[0]

    for name, metric in (
        ("fig1b_largest_component", "lcc_share"),
        ("fig1c_clustering", "transitivity"),
    ):
        sd = pd.read_csv(folder / f"{name}.csv")
        assert len(sd) == 10 and list(dict.fromkeys(sd["level_label"])) == [
            "Institutions",
            "Standardized units",
        ]
        assert sorted(set(sd["window"])) == sorted(f12.PERIODS)
        for r in sd.itertuples():
            net = run_row(r.level, "a3_network/network_by_window.csv", window=r.window)
            null = run_row(
                r.level,
                "a4_null/null_by_window.csv",
                window=r.window,
                null_rows="all",
                metric=metric,
            )
            sub = run_row(
                r.level, "a2_structure/subsample_summary.csv", window=r.window, metric=metric
            )
            assert r.n_nodes == net[runs[r.level][2]]
            for mine, theirs in (
                (r.observed, net[metric]),
                (r.null_mean, null["null_mean"]),
                (r.null_band_lo, null["band_lo"]),
                (r.null_band_hi, null["band_hi"]),
                (r.size_matched_mean, sub["mean"]),
                (r.size_matched_p2_5, sub["p2_5"]),
                (r.size_matched_p97_5, sub["p97_5"]),
            ):
                assert np.isclose(mine, theirs, rtol=1e-12, atol=0), (name, r.level, r.window)
            assert r.null_band_lo < r.null_mean < r.null_band_hi
            assert r.size_matched_p2_5 < r.size_matched_mean < r.size_matched_p97_5
            assert (r.m, r.n_samples, r.n_randomizations) == (
                sub["m"],
                sub["n_repeats"],
                null["n_samples"],
            )
            assert (r.m, r.n_samples, r.n_randomizations) == (2000, 1000, 1000)
    v11_a = V11 / "figures/source_data/fig1a_annual_output.csv"
    if v11_a.exists():
        assert (folder / "fig1a_annual_output.csv").read_bytes() == v11_a.read_bytes()


# --- Figs. 2-4 -----------------------------------------------------------------------------------


@needs_runs
def test_fig2_says_equal_size_samples_and_keeps_v11s_values(f12, src, usrc, out, tmp_path):
    fig = f12.figure_2(src, usrc, out, keep=True)
    texts = f12.figure_texts(fig)
    for title in (
        "Distinct partners per institution, equal-size samples",
        "Distinct partners per standardized unit, equal-size samples",
        "Consecutive periods, institutions, equal-size samples",
        "Consecutive periods, standardized units, equal-size samples",
    ):
        assert texts.count(title) == 1
    assert texts.count("2.5th–97.5th percentiles of the equal-size samples") == 2
    assert not any("size-matched" in t.lower() for t in texts)
    old_out = f12.Out(tmp_path / "v11")
    old = f12.v11.figure_2(src, usrc, old_out, keep=True)
    # only the five reworded strings differ from v11's figure
    changed = set(f12.figure_texts(old)) - set(texts)
    assert changed == set(f12.FIG2_WORDS)
    for name in ("fig2a_tiers", "fig2b_retention_entry"):
        new = (out.figures / f"source_data/{name}.csv").read_bytes()
        assert new == (old_out.figures / f"source_data/{name}.csv").read_bytes()
    close_all()


@needs_runs
def test_fig3_has_the_four_wordings_and_its_key_clears_panel_c(f12, src, out, tmp_path):
    fig, bbox = f12.figure_3(src, out, keep=True)
    texts = [" ".join(t.split()) for t in f12.figure_texts(fig)]
    for wording in (
        "Adjusted for units and institutions per publication (bootstrap 95% CI)",
        "By number of units per publication (unadjusted, Wilson 95% CI)",
        "within the range expected by chance (2.5th–97.5th percentiles)",
        "Expected by chance, 2.5th–97.5th percentiles",
        "Unadjusted (Wilson 95% CI)",
        "Publications with two or more units",
        "Pair count",
    ):
        assert texts.count(wording) == 1, wording
    assert not any(
        w in texts for w in ("Strength", "Crude (Wilson 95% CI)", "All eligible publications")
    )
    (count,) = [t for t in texts if t.endswith("pairs outside the range")]
    assert re.fullmatch(r"\d+ of 231 pairs outside the range", count)
    from matplotlib.text import Text

    by_text = {t.get_text(): t for t in fig.findobj(Text) if t.get_text().strip()}
    left_axes = next(
        a for a in fig.axes if a.get_title(loc="left") == "Publications with two or more units"
    )
    inside, outside, group_c, letter_c, legend_box, axes_box, title = mm_boxes(
        fig,
        [
            by_text[f12.FIG3_INSIDE],
            next(t for s, t in by_text.items() if s.endswith(f12.FIG3_OUTSIDE)),
            by_text["Group C (clinical medicine): observed/expected"],
            by_text["c"],
            left_axes.get_legend(),
            left_axes,
            by_text["By number of units per publication (unadjusted, Wilson 95% CI)"],
        ],
    )
    assert inside[2] < min(group_c[0], letter_c[0]) - 1, "the key of panel b runs into panel c"
    assert outside[2] < group_c[0] - 1
    assert outside[1] - inside[3] > 1.5, "the count crowds the key's second line"
    # the key of panel a stays inside its axes; the right panel's title inside the figure
    assert axes_box[0] <= legend_box[0] and legend_box[2] <= axes_box[2]
    assert title[2] < fig.get_size_inches()[0] * 25.4 - 2
    # everything else is v8's Fig. 3: the same axes in the same places, the same crop
    old, old_bbox = f12.v8.figure_3(src, f12.Out(tmp_path / "v8"), keep=True)
    assert [tuple(np.round(a.get_position().bounds, 6)) for a in fig.axes] == [
        tuple(np.round(a.get_position().bounds, 6)) for a in old.axes
    ]
    assert np.allclose(bbox.extents, old_bbox.extents)
    changed = {" ".join(t.split()) for t in f12.figure_texts(old)} - set(texts)
    # five retired terms, and three labels the readers of v12 asked for (30 Nov 2026)
    readers = {"Crude (Wilson 95% CI)", "All eligible publications", "Strength"}
    assert readers <= changed
    assert len(changed) == 8
    assert all(f12.retired_terms(t) or "the band" in t for t in changed - readers)
    close_all()


@needs_runs
def test_fig4_is_v8s(f12, built):
    folder, _ = built
    v11_png = V11 / "figures/fig4.png"
    if not v11_png.exists():
        pytest.skip("needs manuscript_v11/figures")
    for ext in ("png", "pdf"):
        assert sha(folder / f"figures/fig4.{ext}") == sha(V11 / f"figures/fig4.{ext}")


# --- Supplementary Figures -----------------------------------------------------------------------


@needs_runs
def test_supplementary_figs_1_to_6_change_only_the_retired_terms(
    f12, src, usrc, out, tmp_path, monkeypatch
):
    # the figures are compared under the names they are built under, whatever SFIG_NUMBER says
    monkeypatch.setattr(f12, "SFIG_NUMBER", {f"sfig{k}": k for k in range(1, 8)})
    seen_new, seen_old = {}, {}

    def spy(seen):
        def save(fig, name, out, bbox=None):
            seen[name] = f12.figure_texts(fig)
            close_all()

        return save

    real = f12.v8.save
    try:
        f12.v8.save = spy(seen_old)
        f12.v8.supplementary_1_to_5(src, f12.Out(tmp_path / "v8"))
        f12.v8.sfigure_6(src, f12.Out(tmp_path / "v8"))
        f12.v8.save = spy(seen_new)
        with f12.v12_supplementary_outputs():
            f12.v8.supplementary_1_to_5(src, out)
            with f12.v12_trend_rows():
                f12.v8.sfigure_6(src, out)
    finally:
        f12.v8.save = real
    assert sorted(seen_new) == sorted(seen_old) == [f"sfig{k}" for k in range(1, 7)]
    for name in ("sfig1", "sfig2", "sfig4"):
        assert seen_new[name] == seen_old[name], f"{name} must not change"
    changed = {n: sorted(set(seen_old[n]) - set(seen_new[n])) for n in ("sfig3", "sfig5", "sfig6")}
    assert all(
        f12.retired_terms(t) or "outside the band" in t for ts in changed.values() for t in ts
    )
    assert "Within the range expected by chance (2.5th–97.5th percentiles)" in seen_new["sfig3"]
    assert sum(t.endswith("outside the range") for t in seen_new["sfig3"]) == 15
    assert (
        "Networks of equal-size samples: mean and 2.5th–97.5th percentiles of 1,000 samples"
        in seen_new["sfig5"]
    )
    assert seen_new["sfig5"].count("Clustering (transitivity)") == 1
    for row in (
        "Units and institutions per publication (main model)",
        "Units per publication only",
        "Sensitivity analyses, units per publication only",
    ):
        assert seen_new["sfig6"].count(row) == 1
    for texts in seen_new.values():
        assert not [t for t in texts if f12.retired_terms(t)]
    # v8 is as it was
    assert f12.v8.save is real and f12.v8.trend_rows.__module__ == "make_figures_v8"


@needs_runs
def test_sfig6_source_data_carry_the_new_row_names_and_v8s_values(f12, src, built):
    folder, _ = built
    name = f12.sfig_name("sfig6_trend_forest")
    new = pd.read_csv(folder / f"figures/source_data/{name}.csv")
    old = f12.v8.trend_rows(src)
    assert list(new["row"][:2]) == [
        "Units and institutions per publication (main model)",
        "Units per publication only",
    ]
    assert list(new["row"][2:]) == list(old["row"][2:])
    assert np.allclose(new["odds_ratio"], old["odds_ratio"]) and np.allclose(
        new["diff"], old["diff"]
    )


@needs_runs
def test_sfig7_holds_the_four_levels_and_the_institutions_and_ties(f12, src, usrc, out, tmp_path):
    fig = f12.sfigure_7(src, usrc, out, keep=True)
    labels = axes_by_label(fig)
    assert set(labels) == {"fig1d_levels", "fig1b_institutions", "fig1b_ties"}
    assert len(fig.axes) == 3 and sorted(t.get_text() for t in fig.texts) == ["a", "b"]
    assert key_entries(fig) == [
        [
            "Full period",
            "Equal-size samples, mean (2,000 publications per sample)",
            "2.5th–97.5th percentiles of the samples",
        ],
        ["Raw affiliation text", "Standardized units", "Institution × domain", "Institutions"],
        [
            "Full period",
            "Equal-size samples, mean and 2.5th–97.5th percentiles",
            "Expected by chance (null model), mean and 2.5th–97.5th percentiles",
        ],
    ]
    assert labels["fig1d_levels"].get_ylabel() == "Share in the largest component (%)"
    w, h = fig.get_size_inches() * 25.4
    assert np.isclose(w, 180.0) and np.isclose(h, f12.SFIG7_HEIGHT)
    boxes = mm_boxes(fig, [*fig.axes, *fig.legends, *fig.texts])
    for i, box in enumerate(boxes):
        assert box[0] >= 1.5 and box[2] <= w - 2 and box[1] >= 0 and box[3] <= h
        assert not any(overlap(box, other) for other in boxes[i + 1 :])
    # panel a above panel b; the two axes of b side by side
    a_box, *b_boxes = mm_boxes(
        fig, [labels[k] for k in ("fig1d_levels", "fig1b_institutions", "fig1b_ties")]
    )
    assert a_box[3] < min(b[1] for b in b_boxes) and b_boxes[0][2] < b_boxes[1][0]
    # the panels are v11's: the same marks as in v11's Fig. 1d and 1b
    old = axes_by_label(f12.v11.figure_1(src, usrc, f12.Out(tmp_path / "v11"), keep=True))
    for label, ax in labels.items():
        assert len(ax.lines) == len(old[label].lines)
        assert len(ax.patches) == len(old[label].patches)
        assert ax.get_ylim() == old[label].get_ylim()
        for new_line, old_line in zip(ax.lines, old[label].lines, strict=True):
            assert np.array_equal(new_line.get_ydata(), old_line.get_ydata())
    assert not [t for t in f12.figure_texts(fig) if f12.retired_terms(t)]
    # source data: v11's two tables under the figure's name, the finest level renamed
    v11_out = f12.Out(tmp_path / "v11")
    name = f12.sfig_name("sfig7")
    levels = pd.read_csv(out.figures / f"source_data/{name}a_largest_component_by_level.csv")
    old_levels = pd.read_csv(v11_out.figures / "source_data/fig1d_levels_lcc.csv")
    assert list(dict.fromkeys(levels["level_label"])) == [
        "Raw affiliation text",
        "Standardized units",
        "Institution × domain",
        "Institutions",
    ]
    pd.testing.assert_frame_equal(
        levels.drop(columns="level_label"), old_levels.drop(columns="level_label")
    )
    assert (out.figures / f"source_data/{name}b_institutions_ties.csv").read_bytes() == (
        v11_out.figures / "source_data/fig1b_institutions_ties.csv"
    ).read_bytes()
    close_all()


def test_sfig_name_follows_the_numbering(f12):
    assert f12.sfig_name("sfig3") == "sfig3" and f12.sfig_name("fig3a_span") == "fig3a_span"
    numbers = f12.SFIG_NUMBER | {"sfig7": 2, "sfig2": 3, "sfig3": 4, "sfig4": 5, "sfig5": 6}
    numbers["sfig6"] = 7
    assert f12.sfig_name("sfig7", numbers) == "sfig2"
    assert f12.sfig_name("sfig5b_size_matched_networks", numbers) == "sfig6b_size_matched_networks"
    assert f12.sfig_name("sfig1_cohort_flow", numbers) == "sfig1_cohort_flow"
    with pytest.raises(ValueError, match="are not 1-n"):
        f12.sfig_name("sfig1", f12.SFIG_NUMBER | {"sfig7": f12.SFIG_NUMBER["sfig1"]})
    with pytest.raises(ValueError, match="no number for sfig9"):
        f12.sfig_name("sfig9")
    # whatever the final numbering, the seven figures take the numbers 1-7, each once
    assert sorted(f12.SFIG_NUMBER) == [f"sfig{k}" for k in range(1, 8)]
    assert sorted(f12.SFIG_NUMBER.values()) == list(range(1, 8))


@needs_runs
def test_a_renumbered_supplementary_figure_takes_its_source_data_along(
    f12, src, usrc, out, monkeypatch
):
    numbers = {f"sfig{k}": k + 1 for k in range(1, 7)} | {"sfig7": 1}
    monkeypatch.setattr(f12, "SFIG_NUMBER", numbers)
    f12.supplementary_figures(src, usrc, out)
    figures = sorted(p.name for p in out.figures.glob("sfig*.png"))
    assert figures == [f"sfig{k}.png" for k in range(1, 8)]
    data = sorted(p.name for p in (out.figures / "source_data").glob("sfig*.csv"))
    assert data == [
        "sfig1a_largest_component_by_level.csv",
        "sfig1b_institutions_ties.csv",
        "sfig2_cohort_flow.csv",
        "sfig3_tier_transitions.csv",
        "sfig4_pair_oe_by_period.csv",
        "sfig5a_multinational_multiregion.csv",
        "sfig5b_region_pairs.csv",
        "sfig5c_country_pairs.csv",
        "sfig6a_categories_by_year.csv",
        "sfig6b_size_matched_networks.csv",
        "sfig6c_per_publication.csv",
        "sfig7_trend_forest.csv",
    ]
    assert len(data) == len(SFIG_DATA)


# --- Table 1 -------------------------------------------------------------------------------------


def test_display_name_is_sentence_case_with_and(f12):
    assert f12.display_name("Computing, AI & Engineering") == "Computing, AI and engineering"
    assert f12.display_name("General & Internal Medicine, Primary Care") == (
        "General and internal medicine, primary care"
    )
    assert f12.display_name("Unit Not Specified") == "Unit not specified"
    assert f12.display_name("Industry") == "Industry"


def test_table1_map_matches_the_two_configuration_files(f12):
    """A code, a name or a group that changes in the configuration must fail here."""
    protocol = yaml.safe_load((ROOT / "config/protocol_v2_1.yaml").read_text())
    analysis = yaml.safe_load((ROOT / "config/analysis_v2_1.yaml").read_text())
    assert protocol["codebook"]["codes"] == list(f12.TABLE1_DOMAINS)
    codebook = (ROOT / protocol["codebook"]["prompt_text"]).read_text()
    names = dict(re.findall(r"^\| (V\d\d) \| ([^|]+?) \|", codebook, flags=re.M))
    assert list(names) == list(f12.TABLE1_DOMAINS)
    for code, shown in f12.TABLE1_DOMAINS.items():
        assert f12.display_name(names[code]) == shown, code
        assert "&" not in shown and shown[1:] == shown[1:].lower().replace(" ai ", " AI ")
    assert list(analysis["groups"]) == list(f12.TABLE1_GROUPS)
    grouped = [c for codes in analysis["groups"].values() for c in codes]
    assert grouped == analysis["labels"]["domains"] == list(f12.TABLE1_DOMAINS)[:-1]
    assert analysis["labels"]["not_domains"]["unit_not_specified"] == list(f12.TABLE1_DOMAINS)[-1]


def test_table1_stops_when_the_configuration_leaves_the_map(f12):
    cfg = f12.table1_configuration(f12.v7.Sources(RUN))
    f12.table1_check(cfg)
    renamed = cfg | {"names": cfg["names"] | {"V05": "Ophthalmology & Optometry"}}
    with pytest.raises(ValueError, match="V05 is 'Ophthalmology & Optometry'"):
        f12.table1_check(renamed)
    with pytest.raises(ValueError, match="protocol's codes"):
        f12.table1_check(cfg | {"codes": [*cfg["codes"], "V24"]})
    with pytest.raises(ValueError, match="analysis groups .* are not the map's"):
        f12.table1_check(cfg | {"groups": cfg["groups"] | {"I": ["V22"]}})
    with pytest.raises(ValueError, match="group C is 'Other clinical medicine'"):
        f12.table1_check(
            cfg | {"group_names": cfg["group_names"] | {"C": "Other clinical medicine"}}
        )
    moved = {g: list(cs) for g, cs in cfg["groups"].items()}
    moved["A"].remove("V03")
    moved["B"].insert(0, "V03")
    f12.table1_check(cfg | {"groups": moved})  # the same domains in the same order: still valid
    moved["B"].remove("V03")
    with pytest.raises(ValueError, match="do not hold each domain once"):
        f12.table1_check(cfg | {"groups": moved})


# the table as the build specification gives it (section 2)
TABLE1_DOMAINS_QUOTED = [
    "V01 Computing, AI and engineering; V02 Biomedical and health informatics; "
    "V03 Statistics and biostatistics",
    "V04 Endocrinology, diabetes and metabolism; V05 Ophthalmology and vision; "
    "V06 Diabetes complications specialties; V07 Pediatrics and maternal health",
    "V08 General and internal medicine, primary care; V09 Surgery, anesthesia and critical care; "
    "V10 Other medical specialties; V11 Diagnostic imaging and laboratory medicine; "
    "V12 Traditional and integrative medicine",
    "V13 Nursing and diabetes education; V14 Nutrition and dietetics; "
    "V15 Exercise, rehabilitation and lifestyle; V16 Behavioral and mental health; "
    "V17 Pharmacy and pharmacology",
    "V18 Public health, epidemiology and health services; V19 Clinical and translational research",
    "V20 Basic and life sciences",
    "V21 Industry",
    "V22 Other fields",
    "V23 Unit not specified",
]


def test_table1_lists_each_groups_domains_in_one_cell(f12, out):
    src = f12.v7.Sources(RUN)
    t = f12.table_1(src, out)
    assert list(t.columns) == ["Analysis group", "Domains"] and len(t) == 9
    assert list(t["Analysis group"]) == [
        "A. Technical and quantitative",
        "B. Diabetes and complications specialties",
        "C. Clinical medicine",
        "D. Allied health and pharmacy",
        "E. Population health and research methods",
        "F. Life sciences",
        "G. Industry",
        "H. Other fields",
        "Not a domain",
    ]
    assert list(t["Domains"]) == TABLE1_DOMAINS_QUOTED
    cells = [item for cell in t["Domains"] for item in cell.split("; ")]
    assert [c[:3] for c in cells] == [f"V{k:02d}" for k in range(1, 24)]
    assert [c[4:] for c in cells] == list(f12.TABLE1_DOMAINS.values())
    saved = pd.read_csv(out.tables / "table1_domains.csv", dtype=str, keep_default_na=False)
    pd.testing.assert_frame_equal(saved, t)
    assert set(src.used) >= {
        "config/protocol_v2_1.yaml",
        "config/analysis_v2_1.yaml",
        "config/prompts/codebook_v2_1_prompt.md",
    }


# --- Tables 2 and 3 ------------------------------------------------------------------------------

TABLE2_ROWS = [
    "Publications",
    "§ Institutions",
    "Institutions",
    "Ties",
    "Partners per institution, median",
    "In the largest component, % (expected by chance)",
    "Clustering (expected by chance)",
    "§ Standardized units",
    "Standardized units",
    "Ties",
    "Partners per unit, median",
    "In the largest component, % (expected by chance)",
    "Clustering (expected by chance)",
]
# the v11 values the build specification quotes for the first and the last period. One differs:
# the specification gives 0.29 for the institutions' clustering expected by chance in 2016-2019,
# from v11's three-decimal 0.285; the run's value is 0.284984, which is 0.28 to two decimals.
TABLE2_QUOTED = [
    ("2,353", "3,503"),
    None,
    ("3,213", "5,279"),
    ("11,638", "25,828"),
    ("4", "5"),
    ("80.4 (87.3)", "86.8 (89.7)"),
    ("0.40 (0.28)", "0.37 (0.29)"),
    None,
    ("6,331", "11,725"),
    ("16,167", "37,629"),
    ("4", "4"),
    ("27.6 (59.9)", "31.7 (55.8)"),
    ("0.81 (0.72)", "0.74 (0.79)"),
]
TABLE3_QUOTED = {
    "Publications": ["1,778", "1,875", "10,803"],
    "Institutions in the largest component, %": ["97.4", "87.5", "74.7"],
    "Partners per institution, mean": ["16.6", "10.2", "7.5"],
    "Standardized units in the largest component, %": ["78.8", "26.9", "8.3"],
    "Partners per unit, mean": ["10.1", "7.3", "5.7"],
    "Domains per publication, mean": ["3.39", "3.04", "2.66"],
    "Units per publication, mean": ["5.27", "4.92", "4.10"],
}
TABLE3_FROM_V11 = {  # v12 row -> v11's Table 5 row
    "Publications": "Publications",
    "Institutions in the largest component, %": (
        "Largest connected component, institutions, % (size-matched)"
    ),
    "Partners per institution, mean": "Partners per institution, mean (size-matched)",
    "Standardized units in the largest component, %": (
        "Largest connected component, standardized units, % (size-matched)"
    ),
    "Partners per unit, mean": "Partners per standardized unit, mean (size-matched)",
    "Domains per publication, mean": "Domains per publication, mean (95% CI)",
    "Units per publication, mean": "Affiliation units per publication, mean",
}


@needs_runs
def test_table2_has_one_block_per_level_and_the_values_the_specification_quotes(
    f12, src, usrc, out
):
    t = f12.table_2(src, usrc, out)
    assert list(t.columns) == ["Measure", *PERIOD_LABELS]
    assert list(t["Measure"]) == TABLE2_ROWS
    for label, quoted, (_, row) in zip(TABLE2_ROWS, TABLE2_QUOTED, t.iterrows(), strict=True):
        if quoted is None:
            assert label.startswith("§ ") and list(row.iloc[1:]) == [""] * 5
        else:
            assert (row["2016–2019"], row["2025"]) == quoted, label
    saved = pd.read_csv(out.tables / "table2_networks.csv", dtype=str, keep_default_na=False)
    pd.testing.assert_frame_equal(saved, t)
    text = (out.tables / "table2_networks.csv").read_text(encoding="utf-8")
    assert text.splitlines()[2] == "§ Institutions,,,,,"


@needs_runs
def test_table2_values_are_v11s_tables_2_and_3(f12, src, usrc, out, tmp_path):
    t = f12.table_2(src, usrc, out).set_index(
        pd.Index([f"{k}:{m}" for k, m in enumerate(TABLE2_ROWS)])
    )
    scratch = f12.Out(tmp_path / "v11")
    size = f12.v11.table_2(src, usrc, scratch).set_index("Measure")
    conn = f12.v11.table_3(src, usrc, scratch)
    frame = f12.two_levels(src, usrc)
    for col in PERIOD_LABELS:
        assert t.loc["0:Publications", col] == size.loc["Publications", col]
        for block, level, nodes, ties, noun, plural in (
            (2, "Institutions", "Institutions", "institutions", "institution", "institutions"),
            (
                8,
                "Standardized units",
                "Standardized units",
                "standardized units",
                "standardized unit",
                "standardized units",
            ),
        ):
            rows = [f"{block + k}:{TABLE2_ROWS[block + k]}" for k in range(5)]
            c = conn[conn["Level"] == level].set_index("Measure")[col]
            assert t.loc[rows[0], col] == size.loc[nodes, col]
            assert t.loc[rows[1], col] == size.loc[f"Ties (pairs of collaborating {ties})", col]
            partners = c[f"Partners per {noun}, mean (median)"]
            assert t.loc[rows[2], col] == re.search(r"\(([\d.]+)\)", partners).group(1)
            observed = c[f"Largest connected component, % of {plural}, observed"]
            chance = c[
                f"Largest connected component, % of {plural}, null model mean "
                "(2.5th–97.5th percentile)"
            ].split(" ")[0]
            assert t.loc[rows[3], col] == f"{observed} ({chance})"
            # clustering: v11 printed three decimals, v12 two, each rounded from the run's value
            mine = [float(v) for v in re.findall(r"[\d.]+", t.loc[rows[4], col])]
            theirs = [
                float(c["Transitivity, observed"]),
                float(c["Transitivity, null model mean (2.5th–97.5th percentile)"].split(" ")[0]),
            ]
            assert np.allclose(mine, theirs, atol=0.005 + 1e-9, rtol=0)
            key = "institutions" if level == "Institutions" else "standardized_units"
            window = f12.PERIODS[PERIOD_LABELS.index(col)]
            r = f12.one_row(frame, level=key, window=window)
            assert t.loc[rows[4], col] == (
                f"{round(r['transitivity'], 2):.2f} ({round(r['transitivity_null_mean'], 2):.2f})"
            )


@needs_runs
def test_table3_has_seven_rows_with_v11s_values(f12, src, usrc, out, tmp_path):
    t = f12.table_3(src, usrc, out)
    heads = ["US federal grant", "Non-US or international", "No grant recorded in PubMed"]
    assert list(t.columns) == ["Measure", *heads]
    assert list(t["Measure"]) == list(TABLE3_QUOTED)
    for _, row in t.iterrows():
        assert list(row.iloc[1:]) == TABLE3_QUOTED[row["Measure"]], row["Measure"]
    old = f12.v11.table_5(src, usrc, f12.Out(tmp_path / "v11")).set_index("Measure")
    for _, row in t.iterrows():
        theirs = [str(v).split(" ")[0] for v in old.loc[TABLE3_FROM_V11[row["Measure"]], heads]]
        assert list(row[heads]) == theirs, row["Measure"]
    means, m, n = f12.funding_samples(src, usrc)
    assert (m, n) == (1500, 1000) and len(means) == 2 * 2 * 3


@needs_runs
def test_table3_stops_when_the_samples_differ_in_size(f12, src, usrc, out):
    def other_m(d):
        d["m"] = 1000
        return d

    bad = Altered(usrc, {"a10_funding/network_by_stratum_size_matched.csv": other_m})
    with pytest.raises(ValueError, match="publications per equal-size sample"):
        f12.table_3(src, bad, out)


@needs_runs
def test_the_tables_equal_the_saved_v11_csvs(f12, built):
    """Every value of Tables 2 and 3 against manuscript_v11/tables_main (the saved files)."""
    if not (V11 / "tables_main/table5_funding.csv").exists():
        pytest.skip("needs manuscript_v11/tables_main")
    folder, _ = built

    def read(path):
        return pd.read_csv(path, dtype=str, keep_default_na=False)

    t3 = read(folder / "tables_main/table3_funding.csv").set_index("Measure")
    v11_t5 = read(V11 / "tables_main/table5_funding.csv").set_index("Measure")
    for label, old_label in TABLE3_FROM_V11.items():
        assert list(t3.loc[label]) == [v.split(" ")[0] for v in v11_t5.loc[old_label]]
    t2 = read(folder / "tables_main/table2_networks.csv")
    v11_t2 = read(V11 / "tables_main/table2_network_size.csv").set_index("Measure")
    v11_t3 = read(V11 / "tables_main/table3_connectivity.csv")
    assert list(t2.iloc[0, 1:]) == list(v11_t2.loc["Publications"])
    assert list(t2.iloc[2, 1:]) == list(v11_t2.loc["Institutions"])
    assert list(t2.iloc[3, 1:]) == list(v11_t2.loc["Ties (pairs of collaborating institutions)"])
    assert list(t2.iloc[8, 1:]) == list(v11_t2.loc["Standardized units"])
    assert list(t2.iloc[9, 1:]) == list(
        v11_t2.loc["Ties (pairs of collaborating standardized units)"]
    )
    for start, level in ((4, "Institutions"), (10, "Standardized units")):
        block = v11_t3[v11_t3["Level"] == level].reset_index(drop=True)
        for col in PERIOD_LABELS:
            assert t2.loc[start, col] == re.search(r"\(([\d.]+)\)", block.loc[0, col]).group(1)
            assert t2.loc[start + 1, col] == (
                f"{block.loc[2, col]} ({block.loc[3, col].split(' ')[0]})"
            )
            mine = [float(v) for v in re.findall(r"[\d.]+", t2.loc[start + 2, col])]
            theirs = [float(block.loc[4, col]), float(block.loc[5, col].split(" ")[0])]
            assert np.allclose(mine, theirs, atol=0.005 + 1e-9, rtol=0)


def test_check_table_enforces_the_csv_conventions(f12):
    cols = ["Measure", "2024", "2025"]
    good = pd.DataFrame([["Publications", "1", "2"], ["§ Institutions", "", ""]], columns=cols)
    f12.check_table(good, "ok")
    for rows, message in (
        ([["§ Institutions", "", "5"]], "block row .* holds more than its name"),
        ([["§ ", "", ""]], "block row .* holds more than its name"),
        ([["Ties", "", "2"]], "empty cell or a dash"),
        ([["Ties", "–", "2"]], "empty cell or a dash"),
        ([["Ties", "1", "not computed"]], "empty cell or a dash"),
        ([["Ties", "1", float("nan")]], "empty cell or a dash"),
        ([["Transitivity, observed", "1", "2"]], "retired terms"),
        ([["Partners, mean (size-matched)", "1", "2"]], "retired terms"),
        ([["¶ b, Interdisciplinarity", "x", "y"]], "second header row"),
    ):
        with pytest.raises(ValueError, match=message):
            f12.check_table(pd.DataFrame(rows, columns=cols), "bad")
    with pytest.raises(ValueError, match="retired terms"):
        f12.check_table(pd.DataFrame([["a", "1"]], columns=["Measure", "Null model"]), "bad")
    for cell in ("-3.0", "2.9 (-0.2 to 5.6)", "0.96-0.99"):
        with pytest.raises(ValueError, match="hyphen for a minus sign or an en dash"):
            f12.check_table(pd.DataFrame([["Change", cell, "1"]], columns=cols), "bad")
    with pytest.raises(ValueError, match="hyphen for a minus sign or an en dash"):
        f12.check_table(pd.DataFrame([["a", "1"]], columns=["Measure", "2016-2019"]), "bad")
    f12.check_table(
        pd.DataFrame(
            [["Equal-size change", "−3.0 (−9.4 to 3.7)", "0.96–0.99"]],
            columns=["Measure", "2016–2019", "2025"],
        ),
        "ok",
    )
    with pytest.raises(ValueError, match="no name of its own"):
        f12.check_table(pd.DataFrame([["a", "1", "2"]], columns=["Measure", "x", "x"]), "bad")
    assert not f12.NO_VALUE.match("−3.0 (−9.4 to 3.7)") and not f12.NO_VALUE.match("0")


# --- the whole build -----------------------------------------------------------------------------


# the source data of the Supplementary Figures, by the names they are built under
SFIG_DATA = [
    "sfig1_cohort_flow",
    "sfig2_tier_transitions",
    "sfig3_pair_oe_by_period",
    "sfig4a_multinational_multiregion",
    "sfig4b_region_pairs",
    "sfig4c_country_pairs",
    "sfig5a_categories_by_year",
    "sfig5b_size_matched_networks",
    "sfig5c_per_publication",
    "sfig6_trend_forest",
    "sfig7a_largest_component_by_level",
    "sfig7b_institutions_ties",
]


@needs_runs
def test_the_build_writes_every_figure_table_and_manifest(f12, built):
    folder, written = built
    figures = sorted(p.name for p in (folder / "figures").iterdir() if p.is_file())
    want = [f"{stem}.{ext}" for stem in ("fig1", "fig2", "fig3", "fig4") for ext in ("pdf", "png")]
    want += [f"sfig{k}.{ext}" for k in range(1, 8) for ext in ("pdf", "png")]
    assert figures == sorted([*want, "manifest.json"])
    data = sorted(p.name for p in (folder / "figures/source_data").iterdir())
    main_data = [
        "fig1a_annual_output",
        "fig1b_largest_component",
        "fig1c_clustering",
        "fig2a_tiers",
        "fig2b_retention_entry",
        "fig3a_span",
        "fig3b_pair_oe",
        "fig3c_hub_group_c",
        "fig4a_who_regions",
        "fig4b_leading_countries",
    ]
    assert data == sorted(f"{f12.sfig_name(n)}.csv" for n in [*main_data, *SFIG_DATA])
    assert sorted(p.name for p in (folder / "tables_main").iterdir()) == [
        "manifest.json",
        "table1_domains.csv",
        "table2_networks.csv",
        "table3_funding.csv",
    ]
    listed = set()
    for sub in ("figures", "tables_main"):
        man = json.loads((folder / sub / "manifest.json").read_text())
        assert man["script"] == "scripts/revision/make_figures_v12.py"
        assert man["run_label"] == "validated" and man["units_run_stage"] == "units_std_v2"
        assert any(k.startswith("outputs_v2/analysis_v2_1/units_std_v2/") for k in man["inputs"])
        assert man["samples"] == {
            "periods": {
                "publications_per_equal_size_sample": 2000,
                "equal_size_samples": 1000,
                "randomized_networks": 1000,
            },
            "funding_categories_2016_2025": {
                "publications_per_equal_size_sample": 1500,
                "equal_size_samples": 1000,
            },
        }
        for path, digest in man["outputs"].items():
            assert sha(Path(path)) == digest
        listed |= set(man["outputs"])
    assert listed == set(written)
    figures_man = json.loads((folder / "figures/manifest.json").read_text())
    assert figures_man["supplementary_figure_numbers"] == f12.SFIG_NUMBER
    # the figures unchanged from v11 are v11's files, byte for byte
    if (V11 / "figures/sfig4.png").exists():
        for name in ("fig4", "sfig1", "sfig2", "sfig4"):
            for ext in ("png", "pdf"):
                new = folder / f"figures/{f12.sfig_name(name)}.{ext}"
                assert sha(new) == sha(V11 / f"figures/{name}.{ext}"), name


@needs_runs
def test_a_rebuild_is_byte_identical(f12, built, tmp_path):
    folder, written = built
    f12.main(["--out", str(tmp_path)])
    for path in written:
        rel = Path(path).relative_to(folder)
        assert sha(tmp_path / rel) == sha(folder / rel), rel


@needs_runs
def test_files_of_an_earlier_build_are_listed_and_pruned_on_request(
    f12, tmp_path, capsys, monkeypatch
):
    """Fault: v12's figures folder began as a copy of v11's, whose Fig. 1 source data (panels b,
    c and d) v12 no longer writes; the supplements take every (s)fig*.csv of the folder."""
    figures = tmp_path / "figures"
    (figures / "source_data").mkdir(parents=True)
    stale = [
        figures / "sfig8.png",
        figures / "source_data/fig1d_levels_lcc.csv",
        figures / "source_data/fig1c_connectivity_null.csv",
    ]
    kept = [figures / "notes.txt", figures / "source_data/readme.md", tmp_path / "fig9.png"]
    for p in [*stale, *kept]:
        p.write_text("x")
    assert f12.leftover_files(f12.Out(tmp_path), []) == sorted(stale)
    assert f12.leftover_files(f12.Out(tmp_path), [str(stale[0])]) == sorted(stale[1:])
    # without --prune the files are named and left (a build that writes nothing stands in)
    with monkeypatch.context() as m:
        m.setattr(f12, "draw_figures", lambda *args: None)
        f12.main(["--out", str(tmp_path), "--figures-only"])
    printed = capsys.readouterr().out
    for p in stale:
        assert p.exists() and f"left by an earlier build: {p.resolve()}" in printed
    f12.main(["--out", str(tmp_path), "--figures-only", "--prune"])
    printed = capsys.readouterr().out
    assert not any(p.exists() for p in stale) and all(p.exists() for p in kept)
    assert printed.count("removed: ") == 3
    assert (figures / "fig1.png").exists() and (
        figures / "source_data/fig1b_largest_component.csv"
    ).exists()
    assert f12.leftover_files(f12.Out(tmp_path), [str(p) for p in figures.rglob("*.*")]) == []


@needs_runs
def test_v11_still_builds_its_saved_outputs_after_v12_ran(f12, built, tmp_path):
    """v12 runs v8's and v11's code with their save and source-data functions replaced for a
    while; afterwards v11 must build exactly what it built before."""
    v8, v11 = f12.v8, f12.v11
    assert v8.save is f12.save and v8.source_data is f12.source_data
    assert v11.source_data is f12.source_data
    assert v8.trend_rows.__module__ == "make_figures_v8"
    if not (V11 / "figures/manifest.json").exists():
        pytest.skip("needs manuscript_v11 (the saved v11 outputs)")
    v11.main(["--out", str(tmp_path)])
    for sub in ("figures", "tables_main"):
        man = json.loads((V11 / sub / "manifest.json").read_text())
        for rel, digest in man["outputs"].items():
            assert sha(tmp_path / Path(rel).relative_to("manuscript_v11")) == digest, rel
