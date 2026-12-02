#!/usr/bin/env python3
"""Manuscript v11: Figs. 1-4, Supplementary Figs. 1-6 and main Tables 1-5, with collaboration
reported at two co-primary levels, institutions and standardized units (first author, 30 Nov
2026).

Built on scripts/revision/make_figures_v8.py, which is imported (never edited): every figure and
table that v11 keeps is v8's own code, and v8 (and through it v7) stays reproducible. What
changes from v8 (the v11 display plan):

- Fig. 1 gains panel d: the largest-component share by period at four levels of nodes
  (affiliation text, standardized units, institution x domain, institutions), observed, against
  the null model's mean and 2.5th-97.5th percentile band where the null model was computed
  (not for affiliation text), with the means of the samples of equal size and their
  2.5th-97.5th percentiles, its symbols keyed by level and otherwise as in c. Panels a-c are
  v8's, drawn below each other as in v8 and then moved up and shortened (FIG1_LAYOUT), so that
  the figure and its legend fit one page; the institutions axis of b gets headroom above its
  largest value.
- Fig. 2 shows institutions and standardized units side by side: a, the partner tiers; b,
  retention and entry between consecutive periods (samples of equal size).
- Table 2 adds standardized units and their ties per period (full period and per 2,000
  publications).
- Table 3 holds one block per level (institutions, then standardized units) with the same
  measures, compared with the null model; a Level column names the block.
- Table 5 adds the standardized-unit network measures per funding category (samples of 1,500
  publications: largest-component share, mean partners).

Figs. 3 and 4, Supplementary Figs. 1-6 and Tables 1 and 4 are v8's. Values are read from the
output files of the institution run (outputs_v2/analysis_v2_1/institutions_validated) and the
standardized-unit run (outputs_v2/analysis_v2_1/units_std_v2); nothing is typed in. The
four-level table (levels/levels_by_period.csv) is checked, at every build, against the rows of
each run that it repeats.

Usage:
    python scripts/revision/make_figures_v11.py [--run DIR] [--units-run DIR] [--out DIR]
        [--figures-only | --tables-only]
Writes (default --out manuscript_v11) figures/*.png and *.pdf, figures/source_data/*.csv,
figures/manifest.json, tables_main/table{1-5}_*.csv and tables_main/manifest.json (inputs with
sha256, both runs' labels and commits, outputs with sha256). No network access.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.ticker import MultipleLocator

HERE = Path(__file__).resolve().parent


def _load_v8():
    """make_figures_v8 as a module (scripts/revision is not a package)."""
    name = "make_figures_v8"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


v8 = _load_v8()
v7 = v8.v7

ROOT = v8.ROOT
RUN_DEFAULT = v8.RUN_DEFAULT
UNITS_RUN_DEFAULT = ROOT / "outputs_v2/analysis_v2_1/units_std_v2"
OUT_DEFAULT = ROOT / "manuscript_v11"
SCRIPT = "scripts/revision/make_figures_v11.py"
PERIODS = v8.PERIODS
TRANSITIONS = v8.TRANSITIONS
TIERS = v8.TIERS
STRATA = v8.STRATA
EN = v8.EN
FS_SMALL = v8.FS_SMALL
Out, save, source_data, one_row = v8.Out, v8.save, v8.source_data, v8.one_row

UNITS = "standardized_units"  # the level name of the standardized units in the unit run
# the four levels of nodes of Fig. 1d, finest to coarsest (the order of the four-level table)
LEVELS = ["affiliation_text", "standardized_units", "institution_domain", "institutions"]
LEVEL_NAME = {
    "affiliation_text": "Affiliation text",
    "standardized_units": "Standardized units",
    "institution_domain": "Institution × domain",
    "institutions": "Institutions",
}
# Okabe-Ito hues, as in v10's figures (institutions keep v7's accent blue), with a marker shape
# per level as the second encoding
LEVEL_COLOR = {
    "affiliation_text": v7.OI_PURPLE,
    "standardized_units": v7.OI_VERM,
    "institution_domain": v7.OI_GREEN,
    "institutions": v7.ACCENT,
}
LEVEL_MARKER = {
    "affiliation_text": "v",
    "standardized_units": "s",
    "institution_domain": "D",
    "institutions": "o",
}
NULL_TINT_KEY = "#d0d0d0"  # the key's band: a neutral tint, as each level's band is its tint


def tint(color: str, share: float = 0.28) -> str:
    """color mixed with white (share of the color kept): the null band of a level."""
    rgb = np.array([int(color[i : i + 2], 16) for i in (1, 3, 5)], dtype=float)
    mixed = np.round(255 - share * (255 - rgb)).astype(int)
    return "#" + "".join(f"{v:02x}" for v in mixed)


FIG1_V8_HEIGHT = 163.0  # v7's Fig. 1 (v8 keeps its size)
FIG1_PANEL_D_TOP = 164.0  # panel d's letter and key, millimeters from the top
FIG1_HEIGHT = 226.0  # the height panels a-d are drawn at, before FIG1_LAYOUT
# Fig. 1 is drawn at FIG1_HEIGHT and then compressed: each element's top and bottom (millimeters
# from the top) are mapped through these points, so panel a and the axes of b-d get shorter and
# the gaps between panels narrower (fault: at 226 mm the figure left no room for its legend on
# a 9 in text page, so the legend ran onto the next page). Pairs (drawn at, placed at).
FIG1_LAYOUT = (
    (0.0, 0.0),
    (6.0, 6.0),  # panel a: top of the publications axes
    (51.0, 31.0),  # its bottom (45 -> 25 mm)
    (54.0, 34.0),  # the affiliation strip
    (67.0, 45.0),  # its bottom (13 -> 11 mm)
    (75.0, 51.0),  # panel b: letter and key
    (81.5, 57.5),  # axes
    (110.5, 83.5),  # (29 -> 26 mm)
    (119.6, 91.6),  # panel c: key
    (125.5, 97.5),  # axes
    (154.5, 123.5),  # (29 -> 26 mm)
    (164.0, 131.0),  # panel d: letter and key
    (177.0, 139.0),  # axes
    (217.0, 165.0),  # (40 -> 26 mm)
    (226.0, 170.0),  # the period labels below
)
FIG1B_INSTITUTIONS_TOP = 6000  # headroom above 2022-2023's 5,445 institutions (fault: the open
# circle sat on the top of the axis and touched the frame)
FIG2_HEIGHT = 131.0
# the columns of the four-level table that repeat a row of a run, with that row's file and column
# (fault: the table is a summary written by the unit run; a value that drifted from its source
# row would reach Fig. 1d unseen)
LEVEL_CHECKS = {
    "n_nodes": ("network", {"institutions": "n_institutions"}),
    "n_edges": ("network", {}),
    "lcc_share": ("network", {}),
    "transitivity": ("network", {}),
    "lcc_share_null_mean": ("null", ("lcc_share", "null_mean")),
    "lcc_share_band_lo": ("null", ("lcc_share", "band_lo")),
    "lcc_share_band_hi": ("null", ("lcc_share", "band_hi")),
    "sm_lcc_share_mean": ("sub", ("lcc_share", "mean")),
    "sm_lcc_share_p2_5": ("sub", ("lcc_share", "p2_5")),
    "sm_lcc_share_p97_5": ("sub", ("lcc_share", "p97_5")),
}


# ---------------------------------------------------------------------------------------------
# Sources: the institution run and the standardized-unit run
# ---------------------------------------------------------------------------------------------


def level_rows(df: pd.DataFrame, level: str) -> pd.DataFrame:
    """The rows of one level of a unit-run file (its files stack several levels in a `level`
    column; the institution run's files have none)."""
    if "level" not in df.columns:
        return df
    rows = df[df["level"] == level].drop(columns="level")
    if rows.empty:
        raise ValueError(f"no rows of level {level!r}")
    return rows


def unit_sources(run: Path):
    usrc = v7.Sources(run)
    usrc._note(run / "MANIFEST.json")
    return usrc


def merged_inputs(*srcs) -> dict[str, str]:
    used: dict[str, str] = {}
    for s in srcs:
        used.update(s.used)
    return dict(sorted(used.items()))


def levels_table(src, usrc) -> pd.DataFrame:
    """The four-level table (period rows), every repeated value checked against its source row:
    institutions against the institution run, the other levels against the unit run (affiliation
    text has no null model)."""
    lv = usrc.csv("levels/levels_by_period.csv")
    lv = lv[lv["family"] == "period"].copy()
    got = set(lv["level"])
    if got != set(LEVELS):
        raise ValueError(f"levels table: levels {sorted(got)}, not {sorted(LEVELS)}")
    if set(lv["window"]) != set(PERIODS) or len(lv) != len(LEVELS) * len(PERIODS):
        raise ValueError("levels table: not one row per level and period")
    inst = {
        "network": src.csv("a3_network/network_by_window.csv"),
        "null": src.csv("a4_null/null_by_window.csv"),
        "sub": src.csv("a2_structure/subsample_summary.csv"),
    }
    unit_files = {
        "network": usrc.csv("a3_network/network_by_window.csv"),
        "null": usrc.csv("a4_null/null_by_window.csv"),
        "sub": usrc.csv("a2_structure/subsample_summary.csv"),
    }
    for _, r in lv.iterrows():
        level, p = r["level"], r["window"]
        files = inst if level == "institutions" else unit_files
        if level == "affiliation_text":
            # the unit run copies the affiliation-text level from the institution run's variant
            net = one_row(
                files["network"].pipe(level_rows, level), family="period", variant="main", window=p
            )
        elif level == "institutions":
            net = one_row(files["network"], family="period", variant="main", window=p)
        else:
            net = one_row(
                files["network"].pipe(level_rows, level), family="period", variant="main", window=p
            )
        for col, (kind, spec) in LEVEL_CHECKS.items():
            if kind == "network":
                want = net[spec.get(level, col)]
            elif level == "affiliation_text" and kind == "null":
                if not (pd.isna(r[col]) and not bool(r["null_computed"])):
                    raise ValueError(f"levels table: affiliation text has a null value in {col}")
                continue
            elif kind == "null":
                metric, field = spec
                want = one_row(
                    level_rows(files["null"], level),
                    family="period",
                    variant="main",
                    null_rows="all",
                    window=p,
                    metric=metric,
                )[field]
            else:
                metric, field = spec
                want = v7.sub_row(level_rows(files["sub"], level), "period", "main", p, metric)[
                    field
                ]
            if not np.isclose(float(r[col]), float(want), rtol=1e-9, atol=1e-12):
                raise ValueError(
                    f"levels table, {level} {p}, {col}: {r[col]!r} differs from its source "
                    f"row ({want!r})"
                )
    return lv


# ---------------------------------------------------------------------------------------------
# Fig. 1 | v8's panels a-c and the four levels of nodes (d)
# ---------------------------------------------------------------------------------------------


@contextmanager
def taller_v7_figure(height_old: float, height_new: float) -> Iterator[None]:
    """v7.new_figure(height_old) returns a figure height_new tall while the context lasts. v7
    places everything in millimeters from the top, so the existing panels keep their place and
    the extra height opens below them."""
    old = v7.new_figure

    def new_figure(height_mm: float):
        return old(height_new if np.isclose(height_mm, height_old) else height_mm)

    v7.new_figure = new_figure
    try:
        yield
    finally:
        v7.new_figure = old


def figure_1(src, usrc, out: Out, keep: bool = False):
    """v8's Fig. 1 (panels a-c) and panel d: the largest-component share by period at the four
    levels of nodes."""
    with taller_v7_figure(FIG1_V8_HEIGHT, FIG1_HEIGHT):
        fig = v8.figure_1(src, out, keep=True)
    lv = levels_table(src, usrc)
    m = {int(v) for v in lv["size_matched_m"]}
    if len(m) != 1:
        raise ValueError(f"levels table: samples of {sorted(m)} publications, not one size")
    m = m.pop()

    top = FIG1_PANEL_D_TOP
    v7.letter(fig, 2, top, "d")
    v7.key_row(
        fig,
        17,
        top + 0.6,
        [
            v7.key("point", LEVEL_COLOR[lv_], LEVEL_MARKER[lv_], label=LEVEL_NAME[lv_])
            for lv_ in LEVELS
        ],
        columnspacing=1.6,
    )
    # the symbols (observed, null band and mean, size-matched mean) are those of c, keyed there;
    # a second key row here cost the height the legend needs
    ax = v7.axes_mm(fig, 17, top + 13.0, 158, 40)
    ax.set_label("fig1d_levels")
    offs = v8.group_offsets(len(LEVELS), 0.88)
    half = 0.05  # observed on its null band left of the level's slot, size-matched mean right
    rows = []
    for i, p in enumerate(PERIODS):
        for k, level in enumerate(LEVELS):
            r = one_row(lv, level=level, window=p)
            color, marker = LEVEL_COLOR[level], LEVEL_MARKER[level]
            x_obs, x_sm = i + offs[k] - half, i + offs[k] + half
            if bool(r["null_computed"]):
                # the band in a light tint of the level's hue and the mean in its hue, so each
                # band reads with its level's markers (a gray band sat apart from them)
                ax.bar(
                    x_obs,
                    100 * (r["lcc_share_band_hi"] - r["lcc_share_band_lo"]),
                    bottom=100 * r["lcc_share_band_lo"],
                    width=0.08,
                    color=tint(color),
                    lw=0,
                    zorder=1,
                )
                ax.hlines(
                    100 * r["lcc_share_null_mean"],
                    x_obs - 0.04,
                    x_obs + 0.04,
                    color=color,
                    lw=0.9,
                    zorder=1.5,
                )
            v7.point(ax, x_obs, 100 * r["lcc_share"], color, marker, filled=False, ms=4.0, z=4)
            v7.errbar(
                ax,
                [x_sm],
                [100 * r["sm_lcc_share_mean"]],
                [100 * r["sm_lcc_share_p2_5"]],
                [100 * r["sm_lcc_share_p97_5"]],
                color,
                marker,
                ms=4.2,
                z=4,
            )
            rows.append(
                {
                    "level": level,
                    "level_label": LEVEL_NAME[level],
                    "window": p,
                    "n_rows": int(r["n_rows"]),
                    "n_nodes": int(r["n_nodes"]),
                    "observed": r["lcc_share"],
                    "null_computed": bool(r["null_computed"]),
                    "null_mean": r["lcc_share_null_mean"],
                    "null_band_lo": r["lcc_share_band_lo"],
                    "null_band_hi": r["lcc_share_band_hi"],
                    "size_matched_mean": r["sm_lcc_share_mean"],
                    "size_matched_p2_5": r["sm_lcc_share_p2_5"],
                    "size_matched_p97_5": r["sm_lcc_share_p97_5"],
                    "m": int(r["size_matched_m"]),
                }
            )
    v8.category_axis(ax, [v7.period_label(p) for p in PERIODS])
    ax.set_ylim(-3, 100)  # room below 0 for the affiliation-text markers (0.6-5%)
    ax.set_yticks(range(0, 101, 20))
    ax.set_ylabel("Largest-component share (%)")
    v7.ygrid(ax)
    source_data(pd.DataFrame(rows), "fig1d_levels_lcc", out)
    for a in fig.axes:
        if a.get_ylabel() == "Institutions":
            a.set_ylim(0, FIG1B_INSTITUTIONS_TOP)
    compress_layout(fig, FIG1_LAYOUT)
    if keep:
        return fig
    save(fig, "fig1", out)
    return None


def compress_layout(fig, layout) -> None:
    """Move and resize every axes, figure text and figure key vertically: a position y
    millimeters from the top goes to the interpolation of `layout` at y, and the figure's height
    becomes the last point's. The layout must start at (0, 0) and end at the figure's height,
    and the points must rise."""
    old, new = (np.array(v, dtype=float) for v in zip(*layout, strict=True))
    w_in, h_in = fig.get_size_inches()
    h_old, h_new = h_in / v7.MM, new[-1]
    if old[0] != 0 or new[0] != 0 or not np.isclose(old[-1], h_old):
        raise ValueError(f"layout {old[0]}-{old[-1]} mm does not span the figure ({h_old:.1f} mm)")
    if (np.diff(old) <= 0).any() or (np.diff(new) <= 0).any():
        raise ValueError("layout points must rise")

    def f(y_mm: float) -> float:
        return float(np.interp(y_mm, old, new))

    axes = []
    for a in fig.axes:
        pos = a.get_position()
        axes.append((a, pos.x0, pos.width, (1 - pos.y1) * h_old, (1 - pos.y0) * h_old))
    texts = [(s, *s.get_position()) for s in fig.texts]
    keys = []
    for leg in fig.legends:
        b = leg.get_bbox_to_anchor().transformed(fig.transFigure.inverted())
        keys.append((leg, b.x0, (1 - b.y1) * h_old))
    fig.set_size_inches(w_in, h_new * v7.MM)
    for a, x0, width, top, bottom in axes:
        t2, b2 = f(top), f(bottom)
        a.set_position([x0, 1 - b2 / h_new, width, (b2 - t2) / h_new])
    for s, x, y in texts:
        s.set_position((x, 1 - f((1 - y) * h_old) / h_new))
    for leg, x, y in keys:
        leg.set_bbox_to_anchor((x, 1 - f(y) / h_new), transform=fig.transFigure)


# ---------------------------------------------------------------------------------------------
# Fig. 2 | Participation and retention: institutions and standardized units side by side
# ---------------------------------------------------------------------------------------------

FIG2_COLUMNS = [  # (level, axes left, width, singular noun, y label)
    ("institutions", 15.0, 72.0, "institution", "Share of institutions (%)"),
    (UNITS, 106.0, 72.0, "standardized unit", "Share of standardized units (%)"),
]


def figure_2(src, usrc, out: Out, keep: bool = False):
    """a, partner tiers by period; b, retention and entry between consecutive periods; the
    left column institutions, the right standardized units. Grouped dot plots of the means of
    the samples of equal size with whiskers at their 2.5th-97.5th percentiles."""
    files = {
        "institutions": (
            src.csv("a7_participation/tiers_by_window.csv"),
            src.csv("a7_participation/retention.csv"),
        ),
        UNITS: (
            usrc.csv("a7_participation/tiers_by_window.csv"),
            usrc.csv("a7_participation/retention.csv"),
        ),
    }
    fig = v7.new_figure(FIG2_HEIGHT)
    labels = [v7.period_label(p) for p in PERIODS]

    # a: tiers (v7's violet ramp, light for no partner to dark for 10 or more)
    v7.letter(fig, 2, 3, "a")
    v7.key_row(
        fig,
        15,
        3.4,
        [v7.key("point", v7.TIER_COLOR[t], label=v7.TIER_NAMES[t]) for t in TIERS]
        + [v8.whisker_key("2.5th–97.5th percentiles of the size-matched draws")],
        columnspacing=1.3,
    )
    rows = []
    axes_a = []
    for level, left, width, noun, ylab in FIG2_COLUMNS:
        tiers = files[level][0]
        ax = v7.axes_mm(fig, left, 15, width, 42, sharey=axes_a[0] if axes_a else None)
        ax.set_label(f"fig2a_{level}")
        axes_a.append(ax)
        series = []
        for tier in TIERS:
            t = [
                one_row(
                    tiers,
                    family="period",
                    variant="main",
                    basis="size_matched",
                    window=p,
                    tier=tier,
                )
                for p in PERIODS
            ]
            series.append(
                {
                    "values": [100 * r["share"] for r in t],
                    "lo": [100 * r["p2_5"] for r in t],
                    "hi": [100 * r["p97_5"] for r in t],
                    "color": v7.TIER_COLOR[tier],
                    "label": v7.TIER_NAMES[tier],
                }
            )
            rows += [
                {
                    "level": level,
                    "tier": tier,
                    "window": p,
                    "share": r["share"],
                    "p2_5": r["p2_5"],
                    "p97_5": r["p97_5"],
                    "m": r["m"],
                }
                for p, r in zip(PERIODS, t, strict=True)
            ]
        v8.grouped_points(ax, series)
        v8.category_axis(ax, labels)
        ax.set_title(f"Distinct partners per {noun}, size-matched")
        ax.set_ylabel(ylab)
        v7.ygrid(ax)
    axes_a[0].set_ylim(0, 65)
    axes_a[0].yaxis.set_major_locator(MultipleLocator(10))
    source_data(pd.DataFrame(rows), "fig2a_tiers", out)

    # b: retention and entry between consecutive periods, paired size-matched draws
    v7.letter(fig, 2, 68, "b")
    measures = (("retention", v7.RETENTION_COLOR), ("entry", v7.ENTRY_COLOR))
    v7.key_row(
        fig,
        15,
        68.4,
        [v7.key("point", c, label=m.capitalize()) for m, c in measures]
        + [v8.whisker_key("2.5th–97.5th percentiles of the size-matched draws")],
        columnspacing=1.3,
    )
    rows = []
    axes_b = []
    for level, left, width, noun, ylab in FIG2_COLUMNS:
        ret = files[level][1]
        ax = v7.axes_mm(fig, left, 79, width, 42, sharey=axes_b[0] if axes_b else None)
        ax.set_label(f"fig2b_{level}")
        axes_b.append(ax)
        series = []
        for measure, color in measures:
            sm = [
                one_row(
                    ret,
                    family="period",
                    variant="main",
                    basis="size_matched",
                    window_from=a,
                    window_to=b,
                )
                for a, b in TRANSITIONS
            ]
            series.append(
                {
                    "values": [100 * r[measure] for r in sm],
                    "lo": [100 * r[f"{measure}_p2_5"] for r in sm],
                    "hi": [100 * r[f"{measure}_p97_5"] for r in sm],
                    "color": color,
                    "label": measure.capitalize(),
                }
            )
            rows += [
                {
                    "level": level,
                    "measure": measure,
                    "window_from": a,
                    "window_to": b,
                    "size_matched": r[measure],
                    "size_matched_p2_5": r[f"{measure}_p2_5"],
                    "size_matched_p97_5": r[f"{measure}_p97_5"],
                    "m": r["m"],
                }
                for (a, b), r in zip(TRANSITIONS, sm, strict=True)
            ]
        v8.grouped_points(ax, series, width=0.6)
        v8.category_axis(
            ax,
            [f"{v7.period_label(a)}\nto {v7.period_label(b)}" for a, b in TRANSITIONS],
            fontsize=FS_SMALL,
        )
        ax.set_title(f"Consecutive periods, {noun}s, size-matched")
        ax.set_ylabel(ylab)
        v7.ygrid(ax)
    axes_b[0].set_ylim(0, 100)
    axes_b[0].yaxis.set_major_locator(MultipleLocator(20))
    source_data(pd.DataFrame(rows), "fig2b_retention_entry", out)
    if keep:
        return fig
    save(fig, "fig2", out)
    return None


# ---------------------------------------------------------------------------------------------
# Tables 2, 3 and 5: v8's institution rows, with the standardized units added
# ---------------------------------------------------------------------------------------------


@contextmanager
def captured_tables() -> Iterator[dict[str, pd.DataFrame]]:
    """Run v8's table builders without writing: each table is handed back by name."""
    got: dict[str, pd.DataFrame] = {}
    old = v8.write_table

    def capture(df: pd.DataFrame, name: str, _out) -> None:
        got[name] = df

    v8.write_table = capture
    try:
        yield got
    finally:
        v8.write_table = old


def v8_table(build, src) -> pd.DataFrame:
    with captured_tables() as got:
        build(src, Out(ROOT))
    if len(got) != 1:
        raise ValueError(f"{build.__name__}: wrote {sorted(got)}, not one table")
    return next(iter(got.values()))


def size_rows(net: pd.DataFrame, sub: pd.DataFrame, nodes_col: str, noun: str, plural: str):
    """Table 2's rows for one level: nodes and ties per period, full and per m publications.
    Returns {label: {period column: cell}} in order."""
    m = v8.size_matched_m(sub, ["n_nodes" if nodes_col == "n_nodes" else nodes_col, "n_edges"])
    cols = [v7.period_label(p) for p in PERIODS]
    labels = {
        "nodes": plural[0].upper() + plural[1:],
        "ties": f"Ties (pairs of collaborating {plural})",
        "nodes_sm": (
            f"{plural[0].upper() + plural[1:]} per {m:,} publications, mean "
            f"(2.5th{EN}97.5th percentile)"
        ),
        "ties_sm": (
            f"Ties between {plural} per {m:,} publications, mean (2.5th{EN}97.5th percentile)"
        ),
    }
    cells: dict[str, dict[str, str]] = {labels[k]: {} for k in labels}
    for p, col in zip(PERIODS, cols, strict=True):
        r = one_row(net, family="period", variant="main", window=p)
        cells[labels["nodes"]][col] = v7.count(r[nodes_col])
        cells[labels["ties"]][col] = v7.count(r["n_edges"])
        for key, metric in (("nodes_sm", nodes_col), ("ties_sm", "n_edges")):
            s = v7.sub_row(sub, "period", "main", p, metric)
            cells[labels[key]][col] = v8.est_interval(
                v7.count(s["mean"]), v7.count(s["p2_5"]), v7.count(s["p97_5"])
            )
    return cells


def table_2(src, usrc, out: Out) -> pd.DataFrame:
    """v8's Table 2 (publications, institutions, ties) and the standardized units and their
    ties, full period and per 2,000 publications."""
    t = v8_table(v8.table_2, src)
    unet = level_rows(usrc.csv("a3_network/network_by_window.csv"), UNITS)
    usub = level_rows(usrc.csv("a2_structure/subsample_summary.csv"), UNITS)
    inet = src.csv("a3_network/network_by_window.csv")
    for p in PERIODS:
        a = int(
            one_row(unet, family="period", variant="main", window=p)[
                "n_publications_network_series"
            ]
        )
        b = int(
            one_row(inet, family="period", variant="main", window=p)[
                "n_publications_network_series"
            ]
        )
        if a != b:
            raise ValueError(f"{p}: the unit run counts {a} network-series publications, not {b}")
    if v8.size_matched_m(usub, ["n_nodes", "n_edges"]) != v8.size_matched_m(
        src.csv("a2_structure/subsample_summary.csv"), ["n_institutions", "n_edges"]
    ):
        raise ValueError("Table 2: the two levels' samples of equal size differ in size")
    cells = size_rows(unet, usub, "n_nodes", "standardized unit", "standardized units")
    add = pd.DataFrame([{"Measure": lab, **vals} for lab, vals in cells.items()], columns=t.columns)
    df = pd.concat([t, add], ignore_index=True)
    v8.write_table(df, "table2_network_size", out)
    return df


def connectivity_rows(net: pd.DataFrame, null: pd.DataFrame, noun: str, plural: str):
    """Table 3's six rows for one level (v8's measures; nouns for the level)."""
    cols = [v7.period_label(p) for p in PERIODS]
    labels = [
        f"Partners per {noun}, mean (median)",
        f"{plural[0].upper() + plural[1:]} with no partner, %",
        f"Largest connected component, % of {plural}, observed",
        f"Largest connected component, % of {plural}, null model mean (2.5th{EN}97.5th percentile)",
        "Transitivity, observed",
        f"Transitivity, null model mean (2.5th{EN}97.5th percentile)",
    ]
    cells: dict[str, dict[str, str]] = {lab: {} for lab in labels}
    for p, col in zip(PERIODS, cols, strict=True):
        r = one_row(net, family="period", variant="main", window=p)

        def nul(metric: str, p: str = p) -> pd.Series:
            return one_row(
                null, family="period", variant="main", null_rows="all", window=p, metric=metric
            )

        lcc, tr = nul("lcc_share"), nul("transitivity")
        cells[labels[0]][col] = (
            f"{v7.num(r['mean_partners'], 1)} ({v8.median_text(r['median_partners'])})"
        )
        cells[labels[1]][col] = v7.pct(r["isolate_share"], 1)
        cells[labels[2]][col] = v7.pct(r["lcc_share"], 1)
        cells[labels[3]][col] = v8.est_interval(
            v7.pct(lcc["null_mean"]), v7.pct(lcc["band_lo"]), v7.pct(lcc["band_hi"])
        )
        cells[labels[4]][col] = v7.num(r["transitivity"], 3)
        cells[labels[5]][col] = v8.est_interval(
            v7.num(tr["null_mean"], 3), v7.num(tr["band_lo"], 3), v7.num(tr["band_hi"], 3)
        )
    return cells


def table_3(src, usrc, out: Out) -> pd.DataFrame:
    """Network connectivity by period at the institution and standardized-unit levels,
    compared with the null model: one block per level, the same measures, a Level column."""
    t = v8_table(v8.table_3, src)
    unet = level_rows(usrc.csv("a3_network/network_by_window.csv"), UNITS)
    unull = level_rows(usrc.csv("a4_null/null_by_window.csv"), UNITS)
    cells = connectivity_rows(unet, unull, "standardized unit", "standardized units")
    units = pd.DataFrame(
        [{"Measure": lab, **vals} for lab, vals in cells.items()], columns=t.columns
    )
    df = pd.concat(
        [t.assign(Level="Institutions"), units.assign(Level="Standardized units")],
        ignore_index=True,
    )
    df = df[["Level", *t.columns]]
    v8.write_table(df, "table3_connectivity", out)
    return df


# v8's labels made unambiguous beside the standardized-unit rows: the institution measure names its
# level, and the units counted per publication are affiliation units, not standardized units
# (second-round check, 30 Nov 2026)
T5_RELABEL = {
    "Largest connected component, % (size-matched)": (
        "Largest connected component, institutions, % (size-matched)"
    ),
    "Units per publication, mean": "Affiliation units per publication, mean",
}
T5_UNIT_ROWS = [
    ("lcc_share", "Largest connected component, standardized units, % (size-matched)"),
    ("mean_partners", "Partners per standardized unit, mean (size-matched)"),
]


def table_5(src, usrc, out: Out) -> pd.DataFrame:
    """v8's Table 5, with the standardized-unit network measures (samples of 1,500 publications
    per category) under the institution ones."""
    t = v8_table(v8.table_5, src)
    for old in T5_RELABEL:
        if (t["Measure"] == old).sum() != 1:
            raise ValueError(f"Table 5: row {old!r} not found once in v8's table")
    t["Measure"] = t["Measure"].replace(T5_RELABEL)
    usm = usrc.csv("a10_funding/network_by_stratum_size_matched.csv")
    ism = src.csv("a10_funding/network_by_stratum_size_matched.csv")
    pooled = {"family": "pooled", "window": "2016-2025"}
    m_seen = set()
    add = []
    for metric, label in T5_UNIT_ROWS:
        row = {"Measure": label}
        for stratum in STRATA:
            r = one_row(usm, variant="main", stratum=stratum, metric=metric, **pooled)
            ri = one_row(ism, variant="main", stratum=stratum, metric=metric, **pooled)
            m_seen |= {int(r["m"]), int(ri["m"])}
            row[v8.STRATUM_HEAD[stratum]] = (
                v7.pct(r["mean"], 1) if metric == "lcc_share" else v7.num(r["mean"], 1)
            )
        add.append(row)
    if len(m_seen) != 1:
        raise ValueError(f"Table 5: samples of {sorted(m_seen)} publications, not one size")
    at = int(np.flatnonzero(t["Measure"].str.startswith("Partners per institution"))[0]) + 1
    df = pd.concat(
        [t.iloc[:at], pd.DataFrame(add, columns=t.columns), t.iloc[at:]], ignore_index=True
    )
    v8.write_table(df, "table5_funding", out)
    return df


# ---------------------------------------------------------------------------------------------


def write_manifest(
    folder: Path, src, usrc, run_manifest: dict, unit_manifest: dict, outputs: list[str]
) -> Path:
    """Inputs (with sha256), both runs' labels and commits, and the outputs (with sha256)."""
    files = {o: v7.sha256(ROOT / o if not Path(o).is_absolute() else Path(o)) for o in outputs}
    path = folder / "manifest.json"
    path.write_text(
        json.dumps(
            {
                "script": SCRIPT,
                "run": v8.rel(src.run),
                "run_label": run_manifest.get("label"),
                "run_commit": run_manifest.get("commit"),
                "run_created_at": run_manifest.get("created_at"),
                "units_run": v8.rel(usrc.run),
                "units_run_stage": unit_manifest.get("stage"),
                "units_run_commit": unit_manifest.get("commit"),
                "units_run_created_at": unit_manifest.get("created_at"),
                "inputs": merged_inputs(src, usrc),
                "outputs": files,
            },
            indent=2,
        )
        + "\n"
    )
    return path


def draw_figures(run: Path, units_run: Path, manifests: tuple[dict, dict], out: Out) -> None:
    src, usrc = v8.sources(run), unit_sources(units_run)
    figure_1(src, usrc, out)
    figure_2(src, usrc, out)
    v8.figure_3(src, out)
    v8.figure_4(src, out)
    v8.supplementary_1_to_5(src, out)
    v8.sfigure_6(src, out)
    out.figures.mkdir(parents=True, exist_ok=True)
    write_manifest(out.figures, src, usrc, *manifests, out.outputs)


def write_tables(run: Path, units_run: Path, manifests: tuple[dict, dict], out: Out) -> None:
    src, usrc = v8.sources(run), unit_sources(units_run)
    v8.table_1(src, out)
    table_2(src, usrc, out)
    table_3(src, usrc, out)
    v8.table_4(src, out)
    table_5(src, usrc, out)
    write_manifest(out.tables, src, usrc, *manifests, out.outputs)


def check_unit_run(units_run: Path, run_manifest: dict) -> dict:
    """The unit run's manifest, which must name the institution run it was computed with."""
    man = json.loads((units_run / "MANIFEST.json").read_text())
    if man.get("stage") != "units_std_v2" or man.get("scratch"):
        raise SystemExit(f"{units_run}: not the standardized-unit run (stage {man.get('stage')})")
    inst = man.get("institution_run", {})
    if inst.get("commit") != run_manifest.get("commit") or inst.get("label") != run_manifest.get(
        "label"
    ):
        raise SystemExit("the unit run was computed with another institution run")
    return man


def main(argv: list[str] | None = None) -> list[str]:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run", type=Path, default=RUN_DEFAULT, help="institution-level run folder")
    ap.add_argument(
        "--units-run", type=Path, default=UNITS_RUN_DEFAULT, help="standardized-unit run folder"
    )
    ap.add_argument("--allow-label", default="validated", help="run label to accept")
    ap.add_argument(
        "--out", type=Path, default=OUT_DEFAULT, help="folder for figures/, tables_main/"
    )
    ap.add_argument("--figures-only", action="store_true", help="draw the figures only")
    ap.add_argument("--tables-only", action="store_true", help="write the tables only")
    args = ap.parse_args(argv)
    run, units_run = args.run.resolve(), args.units_run.resolve()
    run_manifest = json.loads((run / "MANIFEST.json").read_text())
    if run_manifest.get("label") != args.allow_label:
        raise SystemExit(f"run label is {run_manifest.get('label')!r}, not {args.allow_label!r}")
    manifests = (run_manifest, check_unit_run(units_run, run_manifest))
    v8.setup_matplotlib()
    written: list[str] = []
    if not args.tables_only:
        figs = Out(args.out)
        draw_figures(run, units_run, manifests, figs)
        written += figs.outputs
    if not args.figures_only:
        tabs = Out(args.out)
        write_tables(run, units_run, manifests, tabs)
        written += tabs.outputs
    for o in written:
        print(o)
    return written


if __name__ == "__main__":
    main()
