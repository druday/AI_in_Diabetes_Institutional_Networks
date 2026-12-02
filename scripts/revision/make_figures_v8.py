#!/usr/bin/env python3
"""Manuscript v8: Figs. 1-4, Supplementary Figs. 1-6 and the main-text Tables 1-5 from the final
run, in the simpler layouts of docs/revision/MANUSCRIPT_V8_PLAN.md ("Main tables", "Figures").

Built on scripts/revision/make_figures_v7.py, which is imported (never edited): its helpers, its
color system and every panel that v8 keeps unchanged are v7's own code. v7's figure functions are
run with their output redirected into the v8 folder; where v8 keeps only part of a v7 figure, the
v7 figure is drawn, the panels v8 replaces are removed, and the new panels are drawn in their
place. What changes from v7:

- Fig. 1: panel a is v7's. Panel b (institutions and ties by period) is a grouped bar chart of
  the main network only, full period and size-matched (the ROR-only series is gone). Panel c
  (largest-component share and transitivity against the null band) loses the line that joined
  the size-matched means across periods of unequal length.
- Fig. 2: a, a grouped bar chart of the partner tiers (periods on the x axis, four bars per
  period: no partner, 1-2, 3-9, 10 or more partners); b, a grouped bar chart of retention and
  entry for each pair of consecutive periods. Both are size-matched, with whiskers at the
  2.5th-97.5th percentiles of the draws. The full-period markers of v7's panel b are gone.
- Fig. 3: v7's panels a-c (the v7 figure cut above its panel d). Panel d becomes Supplementary
  Fig. 6, with the sensitivity analyses named in words, not by their codes.
- Fig. 4: panel b is v7's; panel a is redrawn with the period axis of Figs. 1 and 2.
- Supplementary Figs. 1-5 are v7's Supplementary Figs. 1-5 (Supplementary Fig. 1 names its
  sensitivity analysis in words instead of its code).

Every period axis (Figs. 1b, 1c, 2a, 2b and 4a) puts its categories at equally spaced positions
0, 1, ..., n-1 with half a step of margin on both sides, and every group of bars or markers is
centered on its tick: the first author's note on v7 was that the x-axis labels must be equidistant
and symmetric (v7's Fig. 2 ran its last period to the axis edge to make room for line labels, and
its markers sat off their ticks).

Tables 1-5 take the v8 layouts: one header row, one value per cell (an estimate with its interval
counts as one value), no merged cells, no sensitivity rows and no analysis codes. Values are read
from the same output files v7 read; nothing is recomputed except unit changes and formatting.

Usage:
    python scripts/revision/make_figures_v8.py [--run DIR] [--allow-label LABEL] [--out DIR]
        [--figures-only | --tables-only]
Writes (default --out manuscript_v8):
    figures/fig{1-4}.png and sfig{1-6}.png (300 dpi) and .pdf, figures/source_data/*.csv (the
    values behind each panel) and figures/manifest.json (inputs with sha256, run label and
    commit, outputs with sha256);
    tables_main/table1_domains.csv, table2_network_size.csv, table3_connectivity.csv,
    table4_who_region.csv, table5_funding.csv and tables_main/manifest.json.
PDFs carry no creation date, so a rebuild from the same inputs is byte-identical. No network
access.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.path import Path as MPath
from matplotlib.text import Text
from matplotlib.ticker import FuncFormatter, MultipleLocator
from matplotlib.transforms import Bbox

HERE = Path(__file__).resolve().parent


def _load_v7():
    """make_figures_v7 as a module (scripts/revision is not a package)."""
    name = "make_figures_v7"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


v7 = _load_v7()

ROOT = v7.ROOT
RUN_DEFAULT = v7.RUN_DEFAULT
OUT_DEFAULT = ROOT / "manuscript_v8"
SCRIPT = "scripts/revision/make_figures_v8.py"
PERIODS = v7.PERIODS
TRANSITIONS = v7.TRANSITIONS
TIERS = v7.TIERS
STRATA = v7.STRATA
MM = v7.MM
EN = v7.EN
INK = v7.INK
FS, FS_TICK, FS_SMALL = v7.FS, v7.FS_TICK, v7.FS_SMALL
FULL_TINT = v7.ACCENT_TINT  # full-period values (light), beside the size-matched ones (dark)
PDF_METADATA = {"CreationDate": None}  # no timestamp: rebuilds are byte-identical
# where the v7 figures that v8 cuts or rebuilds are split (millimeters from the top)
FIG1_PANEL_A_BOTTOM = 70.0  # v7 Fig. 1: panel a ends at 67 mm, panel b's key starts at 75.6 mm
FIG3_PANEL_D_TOP = 155.0  # v7 Fig. 3: panel d's letter is at 157 mm, its axes at 161 mm
FIG4_PANEL_A_BOTTOM = 20.0  # v7 Fig. 4: panel a's axes start at 11 mm, panel b's at 79 mm
# the v8 headings of the funding categories (Table 5)
STRATUM_HEAD = {
    "US federal": "US federal grant",
    "non-US or international": "Non-US or international",
    "no grant recorded in PubMed": "No grant recorded in PubMed",
}
# Supplementary Fig. 6: the sensitivity analyses of v7's Fig. 3d, named in words (plan rule 2:
# no analysis codes in the figures or the SI prose)
TREND_SENSITIVITY = {
    "s01_2019_2025": "{window} only (difference {last} minus {first})",
    "s02_large_records_excluded": "Without the five publications with 50 or more affiliations",
    "s04_v23_and_unclassified_excluded": "Without “unit not specified” and unresolved units",
    "s05_healthcare_v23": (
        "“Unit not specified” at healthcare institutions\ncounted as general and internal medicine"
    ),
}
# Supplementary Fig. 1: v7's one analysis code, in words, and the standard terms
# (docs/revision/TERMINOLOGY_V10.md: "unit", not "labeling unit"; the screen of the Methods and
# Supplementary Table 1 is the diabetes-term screen)
SFIG1_WORDS = {
    "(excluded in s11)": "(excluded in one sensitivity analysis)",
    "without a labeling unit": "without a unit",
    "Failed the AI-and-diabetes screen": "Failed the diabetes-term screen",
}
# Figs. 1 and 3 and Supplementary Fig. 3: v7's words for publications and periods, in the
# standard terms (a publication, not a record or paper; "window" only for the single-year and
# rolling windows and the 2019-2025 analysis); the legends say "publication level"
FIG1_WORDS = {
    "(primary window)": "(network and trend analyses)",
    "Records listing more than one affiliation (%)": (
        "Publications listing more than one affiliation (%)"
    ),
}
FIG3_WORDS = {"Paper level": "Publication level"}
SFIG3_WORDS = {
    "Paper level: domain pairs on a publication": "Publication level: domain pairs on a publication"
}
# Table 1: the standard name of analysis group C (TERMINOLOGY_V10.md: "clinical medicine",
# always); the codebook draft names it "Other clinical medicine"
GROUP_NAME_STANDARD = {"C": "Clinical medicine"}


# ---------------------------------------------------------------------------------------------
# Output folder, saving, v7's functions redirected
# ---------------------------------------------------------------------------------------------


def rel(path: Path) -> str:
    """A path relative to the repository when it is inside it, else absolute."""
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path.resolve())


class Out:
    """The v8 output folder (figures/ and tables_main/) and the files written to it. A plain
    class, not a dataclass: a dataclass under postponed annotations needs the module in
    sys.modules, which a script loaded from its path need not be."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.outputs: list[str] = []

    @property
    def figures(self) -> Path:
        return self.root / "figures"

    @property
    def tables(self) -> Path:
        return self.root / "tables_main"

    def note(self, path: Path) -> None:
        self.outputs.append(rel(path))


def save(fig, name: str, out: Out, bbox: Bbox | None = None) -> None:
    """PNG (300 dpi) and PDF; the PDF without a creation date. bbox (inches) crops the figure."""
    out.figures.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        path = out.figures / f"{name}.{ext}"
        extra = {"metadata": PDF_METADATA} if ext == "pdf" else {}
        fig.savefig(path, dpi=300, bbox_inches=bbox, **extra)
        out.note(path)
    plt.close(fig)


def source_data(df: pd.DataFrame, name: str, out: Out) -> None:
    folder = out.figures / "source_data"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.csv"
    df.to_csv(path, index=False)
    out.note(path)


@contextmanager
def through_v7(
    out: Out, skip: frozenset[str] = frozenset(), captured: dict | None = None
) -> Iterator[None]:
    """Run v7 figure functions writing into the v8 folder: their figures are saved by v8's
    save() (no PDF creation date) or, with `captured`, handed back unsaved by name; their
    source-data tables are written to v8's source_data/, except those named in `skip` (panels
    that v8 replaces). v7's module is restored afterwards."""
    old = (v7.FIG_DIR, v7.save, v7.source_data)

    def v7_save(fig, name: str, _outputs: list[str]) -> None:
        if captured is not None:
            captured[name] = fig
        else:
            save(fig, name, out)

    def v7_source(df: pd.DataFrame, name: str, _outputs: list[str]) -> None:
        if name not in skip:
            source_data(df, name, out)

    v7.FIG_DIR, v7.save, v7.source_data = out.figures, v7_save, v7_source
    try:
        yield
    finally:
        v7.FIG_DIR, v7.save, v7.source_data = old


def top_mm(fig, ax) -> float:
    """Millimeters from the top of the figure to the top of an axes."""
    return (1 - ax.get_position().y1) * fig.get_size_inches()[1] / MM


def reword(fig, changes: dict[str, str]) -> None:
    """Replace text in a drawn figure; every phrase must be found (a v7 change shows up here)."""
    found = set()
    for t in fig.findobj(Text):
        s = t.get_text()
        for old, new in changes.items():
            if old in s:
                s = s.replace(old, new)
                found.add(old)
        if s != t.get_text():
            t.set_text(s)
    missing = set(changes) - found
    if missing:
        raise ValueError(f"text not found in the figure: {sorted(missing)}")


def crop_below(fig, pad_mm: float = 2.0) -> Bbox:
    """The figure's full width, from its top down to pad_mm below the lowest drawn artist (inches;
    for savefig's bbox_inches)."""
    fig.canvas.draw()
    tight = fig.get_tightbbox(fig.canvas.get_renderer())
    w, h = fig.get_size_inches()
    return Bbox.from_extents(0, max(0.0, tight.y0 - pad_mm * MM), w, h)


# ---------------------------------------------------------------------------------------------
# Category axes and grouped bars
# ---------------------------------------------------------------------------------------------


def category_axis(ax, labels: list[str], fontsize: float | None = None) -> np.ndarray:
    """Equally spaced categories at 0, 1, ..., n-1, half a step of margin on both sides, each
    label centered under its tick (a label of several lines centered line by line)."""
    x = np.arange(len(labels), dtype=float)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, ha="center", multialignment="center", linespacing=1.1)
    ax.set_xlim(-0.5, len(labels) - 0.5)
    ax.tick_params(axis="x", length=0, pad=3)
    if fontsize is not None:
        ax.tick_params(axis="x", labelsize=fontsize)
    return x


def group_offsets(k: int, width: float = 0.8) -> np.ndarray:
    """Offsets of k items in a group of the given width, centered on the category's tick."""
    return (np.arange(k) - (k - 1) / 2) * width / k


def grouped_bars(ax, series: list[dict], width: float = 0.8, fill: float = 0.88) -> np.ndarray:
    """One group of len(series) bars per category, centered on its tick: series k sits at
    group_offsets(k)[k] and its bars fill `fill` of their slot. A series is a dict of values,
    color, label and, optionally, lo and hi, drawn as whiskers in ink (a thin line with short
    caps). Returns the offsets."""
    offs = group_offsets(len(series), width)
    slot = width / len(series)
    for s, off in zip(series, offs, strict=True):
        v = np.asarray(s["values"], dtype=float)
        x = np.arange(len(v)) + off
        ax.bar(x, v, width=slot * fill, color=s["color"], lw=0, zorder=2, label=s["label"])
        if s.get("lo") is not None:
            lo = np.asarray(s["lo"], dtype=float)
            hi = np.asarray(s["hi"], dtype=float)
            if (lo > v + 1e-9).any() or (hi < v - 1e-9).any():
                raise ValueError(f"{s['label']}: an interval does not contain its estimate")
            ax.errorbar(
                x,
                v,
                yerr=np.vstack([v - lo, hi - v]),
                fmt="none",
                ecolor=INK,
                elinewidth=0.6,
                capsize=1.4,
                capthick=0.6,
                zorder=3,
            )
    return offs


def grouped_points(ax, series: list[dict], width: float = 0.8) -> np.ndarray:
    """A dot plot laid out like grouped_bars: one group of len(series) points per category,
    centered on its tick, series k at group_offsets(k)[k]. A series is a dict of values, color,
    label and, optionally, lo and hi (whiskers in ink, a thin line with short caps) and filled
    (default True; False draws an open marker). Fault (29 Nov 2026): npj's statistical
    guidelines ask that a chart of summary statistics show points, not bars, so Figs. 1b and 2
    are dot plots. Returns the offsets."""
    offs = group_offsets(len(series), width)
    for s, off in zip(series, offs, strict=True):
        v = np.asarray(s["values"], dtype=float)
        x = np.arange(len(v)) + off
        if s.get("lo") is not None:
            lo = np.asarray(s["lo"], dtype=float)
            hi = np.asarray(s["hi"], dtype=float)
            if (lo > v + 1e-9).any() or (hi < v - 1e-9).any():
                raise ValueError(f"{s['label']}: an interval does not contain its estimate")
            ax.errorbar(
                x,
                v,
                yerr=np.vstack([v - lo, hi - v]),
                fmt="none",
                ecolor=INK,
                elinewidth=0.6,
                capsize=1.4,
                capthick=0.6,
                zorder=3,
            )
        v7.point(ax, x, v, s["color"], filled=s.get("filled", True), z=4, label=s["label"])
    return offs


# a capped vertical line, the shape of the bar charts' whiskers, as a legend marker
WHISKER = MPath(
    [(0, -1), (0, 1), (-0.5, 1), (0.5, 1), (-0.5, -1), (0.5, -1)],
    [MPath.MOVETO, MPath.LINETO] * 3,
)


def whisker_key(label: str) -> Line2D:
    """A legend handle for the whiskers of the bar charts."""
    return Line2D(
        [], [], color=INK, ls="none", marker=WHISKER, ms=7, mew=0.7, mfc="none", label=label
    )


def bar_key(color: str, label: str) -> Patch:
    return Patch(facecolor=color, edgecolor="none", label=label)


def size_matched_m(sub: pd.DataFrame, metrics: list[str]) -> int:
    """Publications per size-matched draw of the main network's periods (one value)."""
    rows = sub[
        (sub["family"] == "period")
        & (sub["variant"] == "main")
        & sub["window"].isin(PERIODS)
        & sub["metric"].isin(metrics)
    ]
    ms = set(rows["m"].astype(int))
    if len(ms) != 1:
        raise ValueError(f"size-matched draws of {sorted(ms)} publications, not one size")
    return ms.pop()


# ---------------------------------------------------------------------------------------------
# Fig. 1 | Growth and network connectivity
# ---------------------------------------------------------------------------------------------


def figure_1(src, out: Out, keep: bool = False):
    """v7's Fig. 1 with panels b and c redrawn: b as a grouped dot plot of the main network (full
    period, size-matched mean with whiskers), c without the line joining periods."""
    captured: dict = {}
    skip = frozenset({"fig1b_institutions_ties", "fig1c_cohesion_null"})
    with through_v7(out, skip=skip, captured=captured):
        v7.figure_1(src, [])
    fig = captured["fig1"]
    reword(fig, FIG1_WORDS)
    for ax in [a for a in fig.axes if top_mm(fig, a) > FIG1_PANEL_A_BOTTOM]:
        fig.delaxes(ax)
    for leg in list(fig.legends):  # the key rows of v7's panels b and c
        leg.remove()
    net = src.csv("a3_network/network_by_window.csv")
    null = src.csv("a4_null/null_by_window.csv")
    sub = src.csv("a2_structure/subsample_summary.csv")
    m = size_matched_m(sub, ["n_institutions", "n_edges", "lcc_share", "transitivity"])
    labels = [v7.period_label(p) for p in PERIODS]

    # b: institutions and ties, a dot plot: full period (open) and size-matched mean (filled)
    # with whiskers
    v7.key_row(
        fig,
        17,
        75.6,
        [
            v7.key("open", v7.ACCENT, label="Full period"),
            v7.key("point", v7.ACCENT, label=f"Size-matched mean ({m:,} publications per draw)"),
            whisker_key("2.5th–97.5th percentiles of the draws"),
        ],
    )
    rows = []
    for left, metric, ylab, name in (
        (17, "n_institutions", "Institutions", "fig1b_institutions"),
        (105, "n_edges", "Ties (collaborating pairs)", "fig1b_ties"),
    ):
        ax = v7.axes_mm(fig, left, 81.5, 70, 29)
        ax.set_label(name)
        full = [one_row(net, family="period", variant="main", window=p)[metric] for p in PERIODS]
        sm = [v7.sub_row(sub, "period", "main", p, metric) for p in PERIODS]
        grouped_points(
            ax,
            [
                {"values": full, "color": v7.ACCENT, "label": "Full period", "filled": False},
                {
                    "values": [s["mean"] for s in sm],
                    "lo": [s["p2_5"] for s in sm],
                    "hi": [s["p97_5"] for s in sm],
                    "color": v7.ACCENT,
                    "label": "Size-matched mean",
                },
            ],
            width=0.7,
        )
        category_axis(ax, labels)
        ax.set_ylim(bottom=0)
        ax.set_ylabel(ylab)
        v7.thousands(ax)
        v7.ygrid(ax)
        rows += [
            {
                "metric": metric,
                "window": p,
                "full": f,
                "size_matched_mean": s["mean"],
                "size_matched_p2_5": s["p2_5"],
                "size_matched_p97_5": s["p97_5"],
                "m": s["m"],
            }
            for p, f, s in zip(PERIODS, full, sm, strict=True)
        ]
    source_data(pd.DataFrame(rows), "fig1b_institutions_ties", out)

    # c: largest-component share and transitivity: observed (open marker) on the null band
    # (left of the tick) and the size-matched mean with its percentiles (right of the tick)
    v7.key_row(
        fig,
        17,
        119.6,
        [
            v7.key("open", v7.ACCENT, label="Observed, full period"),
            v7.key("band", v7.BAND, label="Null model, 2.5th–97.5th percentiles"),
            v7.key("tick", v7.NULL_LINE, label="Null-model mean"),
            v7.key("interval", v7.ACCENT, label="Size-matched mean, 2.5th–97.5th percentiles"),
        ],
    )
    rows = []
    off_null, off_sm = group_offsets(2, 0.68)
    for left, metric, ylab, scale, name in (
        (17, "lcc_share", "Largest-component share (%)", 100.0, "fig1c_lcc"),
        (105, "transitivity", "Transitivity", 1.0, "fig1c_transitivity"),
    ):
        ax = v7.axes_mm(fig, left, 125.5, 70, 29)
        ax.set_label(name)
        for i, p in enumerate(PERIODS):
            nr = one_row(
                null, family="period", variant="main", null_rows="all", window=p, metric=metric
            )
            obs = one_row(net, family="period", variant="main", window=p)[metric]
            s = v7.sub_row(sub, "period", "main", p, metric)
            ax.bar(
                i + off_null,
                scale * (nr["band_hi"] - nr["band_lo"]),
                bottom=scale * nr["band_lo"],
                width=0.24,
                color=v7.BAND,
                lw=0,
                zorder=1,
            )
            ax.hlines(
                scale * nr["null_mean"],
                i + off_null - 0.12,
                i + off_null + 0.12,
                color=v7.NULL_LINE,
                lw=0.8,
                zorder=1.5,
            )
            v7.point(ax, i + off_null, scale * obs, v7.ACCENT, filled=False, z=4)
            v7.errbar(
                ax,
                [i + off_sm],
                [scale * s["mean"]],
                [scale * s["p2_5"]],
                [scale * s["p97_5"]],
                v7.ACCENT,
                z=4,
            )
            rows.append(
                {
                    "metric": metric,
                    "window": p,
                    "observed": obs,
                    "null_mean": nr["null_mean"],
                    "null_band_lo": nr["band_lo"],
                    "null_band_hi": nr["band_hi"],
                    "size_matched_mean": s["mean"],
                    "size_matched_p2_5": s["p2_5"],
                    "size_matched_p97_5": s["p97_5"],
                    "m": s["m"],
                }
            )
        category_axis(ax, labels)
        ax.set_ylabel(ylab)
        v7.ygrid(ax)
        if metric == "lcc_share":
            ax.set_ylim(70, 95)
            ax.yaxis.set_major_locator(MultipleLocator(5))
        else:
            ax.set_ylim(0.2, 0.8)
            ax.yaxis.set_major_locator(MultipleLocator(0.1))
    source_data(pd.DataFrame(rows), "fig1c_connectivity_null", out)
    if keep:
        return fig
    save(fig, "fig1", out)
    return None


def one_row(df: pd.DataFrame, **match: object) -> pd.Series:
    return v7.one(df, **match)


# ---------------------------------------------------------------------------------------------
# Fig. 2 | Participation and retention
# ---------------------------------------------------------------------------------------------


def figure_2(src, out: Out, keep: bool = False):
    """a, partner tiers by period; b, retention and entry between consecutive periods: grouped
    dot plots of size-matched shares with whiskers at the 2.5th-97.5th percentiles of the
    draws."""
    tiers = src.csv("a7_participation/tiers_by_window.csv")
    ret = src.csv("a7_participation/retention.csv")
    fig = v7.new_figure(78)

    # a: tiers (an ordered scale: v7's violet ramp, light for no partner to dark for 10 or more)
    ax = v7.axes_mm(fig, 15, 17, 90, 50)
    ax.set_label("fig2a")
    series, rows = [], []
    for tier in TIERS:
        t = [
            one_row(
                tiers, family="period", variant="main", basis="size_matched", window=p, tier=tier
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
                "tier": tier,
                "window": p,
                "share": r["share"],
                "p2_5": r["p2_5"],
                "p97_5": r["p97_5"],
                "m": r["m"],
            }
            for p, r in zip(PERIODS, t, strict=True)
        ]
    grouped_points(ax, series)
    category_axis(ax, [v7.period_label(p) for p in PERIODS])
    ax.set_ylim(0, 55)
    ax.yaxis.set_major_locator(MultipleLocator(10))
    ax.set_ylabel("Share of institutions (%)")
    ax.set_title("Distinct partners per institution, size-matched")
    v7.ygrid(ax)
    v7.key_row(
        fig,
        15,
        3.4,
        [v7.key("point", s["color"], label=s["label"]) for s in series],
        columnspacing=1.2,
    )
    v7.key_row(fig, 15, 8.6, [whisker_key("2.5th–97.5th percentiles of the size-matched draws")])
    v7.letter(fig, 2, 3, "a")
    source_data(pd.DataFrame(rows), "fig2a_tiers", out)

    # b: retention and entry between consecutive periods, paired size-matched draws
    ax = v7.axes_mm(fig, 121, 17, 57, 50)
    ax.set_label("fig2b")
    series, rows = [], []
    for measure, color in (("retention", v7.RETENTION_COLOR), ("entry", v7.ENTRY_COLOR)):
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
    grouped_points(ax, series, width=0.7)
    category_axis(
        ax,
        [f"{v7.period_label(a)}\nto {v7.period_label(b)}" for a, b in TRANSITIONS],
        fontsize=FS_SMALL,
    )
    ax.set_ylim(0, 80)
    ax.yaxis.set_major_locator(MultipleLocator(20))
    ax.set_ylabel("Share of institutions (%)")
    ax.set_title("Consecutive periods, size-matched")
    v7.ygrid(ax)
    v7.key_row(
        fig,
        121,
        3.4,
        [v7.key("point", s["color"], label=s["label"]) for s in series],
    )
    v7.letter(fig, 108, 3, "b")
    source_data(pd.DataFrame(rows), "fig2b_retention_entry", out)
    if keep:
        return fig
    save(fig, "fig2", out)
    return None


# ---------------------------------------------------------------------------------------------
# Fig. 3 | Interdisciplinarity and domain mixing (v7's panels a-c)
# ---------------------------------------------------------------------------------------------


def figure_3(src, out: Out, keep: bool = False):
    """v7's Fig. 3 cut above its panel d (which is Supplementary Fig. 6 in v8)."""
    captured: dict = {}
    with through_v7(out, skip=frozenset({"fig3d_trend_forest"}), captured=captured):
        v7.figure_3(src, [])
    fig = captured["fig3"]
    reword(fig, FIG3_WORDS)
    for ax in [a for a in fig.axes if top_mm(fig, a) >= FIG3_PANEL_D_TOP]:
        fig.delaxes(ax)
    for t in [t for t in fig.texts if t.get_text() == "d"]:
        t.remove()
    bbox = crop_below(fig)
    if keep:
        return fig, bbox
    save(fig, "fig3", out, bbox=bbox)
    return None


# ---------------------------------------------------------------------------------------------
# Fig. 4 | Geography (panel a redrawn)
# ---------------------------------------------------------------------------------------------


def figure_4(src, out: Out, keep: bool = False):
    """v7's Fig. 4 with panel a redrawn on the symmetric period axis. v7 named the regions at the
    right end of their lines, which took the space right of the last period; v8 names them in a
    key above the panel, so both margins are half a step."""
    captured: dict = {}
    with through_v7(out, skip=frozenset({"fig4a_who_regions"}), captured=captured):
        v7.figure_4(src, [])
    fig = captured["fig4"]
    for ax in [a for a in fig.axes if top_mm(fig, a) < FIG4_PANEL_A_BOTTOM]:
        fig.delaxes(ax)
    reg = src.csv("a9_geography/who_region_by_window.csv")
    x = np.arange(len(PERIODS), dtype=float)
    v7.key_row(
        fig,
        16,
        3.0,
        [v7.key("interval", v7.REGION_COLOR[r], v7.REGION_MARKER[r], label=r) for r in v7.REGIONS],
    )
    ax_w = v7.axes_mm(fig, 16, 15, 72, 41)
    ax_f = v7.axes_mm(fig, 102, 15, 72, 41, sharey=ax_w)
    ax_w.set_label("fig4a_whole")
    ax_f.set_label("fig4a_fractional")
    ax_w.set_ylim(0, 55)
    ax_w.yaxis.set_major_locator(MultipleLocator(10))
    rows = []
    for ax, kind, title in (
        (ax_w, "whole", "Whole counting (Wilson 95% CI)"),
        (ax_f, "fractional", "Fractional counting (bootstrap 95% CI)"),
    ):
        lo_col, hi_col = (
            ("share_whole_lo", "share_whole_hi")
            if kind == "whole"
            else ("share_fractional_boot_lo", "share_fractional_boot_hi")
        )
        category_axis(ax, [v7.period_label(p) for p in PERIODS])
        ax.set_title(title)
        v7.ygrid(ax)
        for region in v7.REGIONS:
            color, marker = v7.REGION_COLOR[region], v7.REGION_MARKER[region]
            r = [
                one_row(reg, family="period", window=p, region=region, denominator="resolved")
                for p in PERIODS
            ]
            share = [100 * v[f"share_{kind}"] for v in r]
            ax.plot(x, share, color=color, lw=1.0, zorder=2)
            v7.errbar(
                ax,
                x,
                share,
                [100 * v[lo_col] for v in r],
                [100 * v[hi_col] for v in r],
                color,
                marker,
                ms=4.0,
            )
            rows += [
                {
                    "region": region,
                    "window": p,
                    "counting": kind,
                    "share": v[f"share_{kind}"],
                    "lo": v[lo_col],
                    "hi": v[hi_col],
                    "n_resolved": v["n_resolved"],
                    "count": v[kind],
                }
                for p, v in zip(PERIODS, r, strict=True)
            ]
    ax_w.set_ylabel("Share of publications (%)")
    plt.setp(ax_f.get_yticklabels(), visible=False)
    source_data(pd.DataFrame(rows), "fig4a_who_regions", out)
    if keep:
        return fig
    save(fig, "fig4", out)
    return None


# ---------------------------------------------------------------------------------------------
# Supplementary Figs. 1-5 (v7's) and 6 (v7's Fig. 3d, in words)
# ---------------------------------------------------------------------------------------------


def supplementary_1_to_5(src, out: Out) -> None:
    captured: dict = {}
    with through_v7(out, captured=captured):
        v7.sfigure_1(src, [])
    fig = captured["sfig1"]
    reword(fig, SFIG1_WORDS)
    save(fig, "sfig1", out)
    captured = {}
    with through_v7(out, captured=captured):
        v7.sfigure_3(src, [])
    reword(captured["sfig3"], SFIG3_WORDS)
    save(captured["sfig3"], "sfig3", out)
    with through_v7(out):
        for draw in (v7.sfigure_2, v7.sfigure_4, v7.sfigure_5):
            draw(src, [])


def trend_rows(src) -> pd.DataFrame:
    """The rows of the interdisciplinarity-trend forest plot (v7's Fig. 3d): the main model, the
    paper-size-only model and the four sensitivity analyses fitted with paper size only."""
    trend_main = src.json("a6_size/trend.json")
    trend_units = src.json("a6_size_units_only/trend.json")
    sens = pd.concat(
        [src.csv("a11_sensitivity/summary.csv"), src.csv("a11_sensitivity/summary_deferred.csv")]
    )
    q_or = "year_linear_log_odds_span_ge_3"
    q_sd = "standardized_diff_last_minus_first_span_ge_3"

    def model(name: str, source: str, t: dict) -> dict:
        return {
            "row": name,
            "output_id": "",
            "source": source,
            "log_odds": t["year_linear_log_odds"],
            "log_odds_lo": t["year_linear_boot_lo"],
            "log_odds_hi": t["year_linear_boot_hi"],
            "diff": t["standardized_diff_last_minus_first"],
            "diff_lo": t["standardized_diff_boot_lo"],
            "diff_hi": t["standardized_diff_boot_hi"],
        }

    rows = [
        model("Paper size and institutions (main model)", "a6_size/trend.json", trend_main),
        model("Paper size only", "a6_size_units_only/trend.json", trend_units),
    ]
    window = str(one_row(sens, sensitivity="s01_2019_2025", quantity=q_sd)["window_sensitivity"])
    if str(one_row(sens, sensitivity="s01_2019_2025", quantity=q_or)["window_sensitivity"]) != (
        window
    ):
        raise ValueError("the 2019-2025 rows name different windows")
    first, _, last = window.partition("-")
    for key, name in TREND_SENSITIVITY.items():
        ro = one_row(sens, sensitivity=key, quantity=q_or)
        rd = one_row(sens, sensitivity=key, quantity=q_sd)
        # the sensitivity rows are compared with the paper-size-only model; check that
        for r, ref in (
            (ro, trend_units["year_linear_log_odds"]),
            (rd, trend_units["standardized_diff_last_minus_first"]),
        ):
            if not np.isclose(r["main_estimate"], ref, rtol=1e-9, atol=0):
                raise ValueError(f"{key}: main estimate differs from a6_size_units_only")
        rows.append(
            {
                "row": name.format(window=v7.period_label(window), first=first, last=last),
                "output_id": key,
                "source": "a11_sensitivity/summary*.csv",
                "log_odds": ro["sensitivity_estimate"],
                "log_odds_lo": ro["sensitivity_lo"],
                "log_odds_hi": ro["sensitivity_hi"],
                "diff": rd["sensitivity_estimate"],
                "diff_lo": rd["sensitivity_lo"],
                "diff_hi": rd["sensitivity_hi"],
            }
        )
    dd = pd.DataFrame(rows)
    for c in ("", "_lo", "_hi"):
        dd[f"odds_ratio{c}"] = np.exp(dd[f"log_odds{c}"])
    return dd


def sfigure_6(src, out: Out, keep: bool = False):
    """The interdisciplinarity trend in the main model, the paper-size-only model and the
    sensitivity analyses: year odds ratio and standardized difference, last minus first year."""
    dd = trend_rows(src)
    fig = v7.new_figure(48)
    y = np.array([6.3, 5.3, 3.0, 2.0, 1.0, 0.0])
    ax_or = v7.axes_mm(fig, 70, 4, 44, 33)
    ax_sd = v7.axes_mm(fig, 125, 4, 51, 33)
    for ax, col, scale, ref, xlab in (
        (ax_or, "odds_ratio", 1.0, 1.0, "Odds ratio per year (95% CI)"),
        (
            ax_sd,
            "diff",
            100.0,
            0.0,
            "Standardized difference, last minus\nfirst year (percentage points, 95% CI)",
        ),
    ):
        r1 = dd.iloc[1]  # the paper-size-only interval, repeated behind the sensitivity rows
        ax.add_patch(
            plt.Rectangle(
                (scale * r1[f"{col}_lo"], -0.5),
                scale * (r1[f"{col}_hi"] - r1[f"{col}_lo"]),
                4.0,
                facecolor="#efefef",
                lw=0,
                zorder=0.4,
            )
        )
        ax.axvline(ref, color=v7.MUTED, lw=0.6, zorder=0.6)
        for k, r in dd.iterrows():
            marker, filled, ms = (
                (("D", True, 4.6), ("D", False, 4.4))[k] if k < 2 else ("o", True, 4.2)
            )
            ax.hlines(y[k], scale * r[f"{col}_lo"], scale * r[f"{col}_hi"], color=INK, lw=0.9)
            v7.point(ax, scale * r[col], y[k], INK, marker, filled=filled, ms=ms, z=3)
        ax.set_ylim(-0.6, 7.2)
        ax.set_xlabel(xlab, linespacing=1.15)
        ax.axhline(4.15, color=v7.GRID, lw=0.6)
        ax.spines["left"].set_visible(False)
        ax.set_yticks([])
        v7.xgrid(ax)
    ax_or.set_xlim(0.94, 1.02)
    ax_or.xaxis.set_major_locator(MultipleLocator(0.02))
    ax_sd.set_xlim(-14, 4)
    ax_sd.xaxis.set_major_locator(MultipleLocator(4))
    ax_sd.xaxis.set_major_formatter(FuncFormatter(lambda v, _: v7.signed(f"{v:g}")))
    for yy, lab in zip(y, dd["row"], strict=True):
        ax_or.text(
            -0.04,
            yy,
            lab,
            transform=ax_or.get_yaxis_transform(),
            ha="right",
            va="center",
            fontsize=FS_TICK,
        )
    for yy, lab in ((7.15, "Primary analysis"), (3.85, "Sensitivity analyses, paper size only")):
        ax_or.text(
            -0.04,
            yy,
            lab,
            transform=ax_or.get_yaxis_transform(),
            ha="right",
            va="center",
            fontsize=FS_TICK,
            fontweight="bold",
        )
    source_data(dd, "sfig6_trend_forest", out)
    if keep:
        return fig
    save(fig, "sfig6", out)
    return None


# ---------------------------------------------------------------------------------------------
# Tables (v8 layouts: one header row, one value per cell)
# ---------------------------------------------------------------------------------------------


def write_table(df: pd.DataFrame, name: str, out: Out) -> None:
    out.tables.mkdir(parents=True, exist_ok=True)
    path = out.tables / f"{name}.csv"
    if any("\n" in str(v) for v in df.to_numpy().ravel()) or any("\n" in c for c in df.columns):
        raise ValueError(f"{name}: a cell holds more than one line")
    df.to_csv(path, index=False, encoding="utf-8")
    out.note(path)


def est_interval(est: str, lo: str, hi: str) -> str:
    return f"{est} ({lo}{EN}{hi})"


def median_text(v: float) -> str:
    return v7.num(v, 0) if float(v).is_integer() else v7.num(v, 1)


TABLE1_COLUMNS = ["Code", "Domain", "Analysis group"]


def table_1(src, out: Out) -> pd.DataFrame:
    """Code, Domain, Analysis group for V01-V23 (no crosswalk column, no version wording)."""
    codes = {}
    for line in src.text(v7.CODEBOOK_PROMPT).splitlines():
        m = re.match(r"^\| (V\d\d) \| ([^|]+?) \| (.+?) \|$", line)
        if m:
            codes[m.group(1)] = m.group(2).strip()
    groups = src.yaml(v7.ANALYSIS_YAML)["groups"]
    group_of = {c: g for g, cs in groups.items() for c in cs}
    group_names = dict(re.findall(r"\|\s*([A-H])\. ([^|]+?)\s*\|", src.text(v7.CODEBOOK_DRAFT)))
    group_names.update(GROUP_NAME_STANDARD)
    rows = []
    for code in [f"V{i:02d}" for i in range(1, 24)]:
        g = group_of.get(code)
        rows.append(
            {
                "Code": code,
                "Domain": codes[code],
                "Analysis group": f"{g}, {group_names[g].lower()}" if g else "None (not a domain)",
            }
        )
    df = pd.DataFrame(rows, columns=TABLE1_COLUMNS)
    write_table(df, "table1_domains", out)
    return df


def table_2(src, out: Out) -> pd.DataFrame:
    """Publications, institutions and ties by period, with the size-matched means and their
    2.5th-97.5th percentiles (main network only)."""
    net = src.csv("a3_network/network_by_window.csv")
    sub = src.csv("a2_structure/subsample_summary.csv")
    periods = src.csv("a1_a2_counts/periods.csv")
    m = size_matched_m(sub, ["n_institutions", "n_edges"])
    cols = [v7.period_label(p) for p in PERIODS]
    labels = {
        "pubs": "Publications",
        "inst": "Institutions",
        "ties": "Ties (pairs of collaborating institutions)",
        "inst_sm": f"Institutions per {m:,} publications, mean (2.5th{EN}97.5th percentile)",
        "ties_sm": f"Ties per {m:,} publications, mean (2.5th{EN}97.5th percentile)",
    }
    cells: dict[str, dict[str, str]] = {k: {} for k in labels}
    for p, col in zip(PERIODS, cols, strict=True):
        r = one_row(net, family="period", variant="main", window=p)
        if int(one_row(periods, period=p)["network_series"]) != int(
            r["n_publications_network_series"]
        ):
            raise ValueError(f"{p}: periods.csv and network_by_window.csv disagree")
        cells["pubs"][col] = v7.count(r["n_publications_network_series"])
        cells["inst"][col] = v7.count(r["n_institutions"])
        cells["ties"][col] = v7.count(r["n_edges"])
        for key, metric in (("inst_sm", "n_institutions"), ("ties_sm", "n_edges")):
            s = v7.sub_row(sub, "period", "main", p, metric)
            cells[key][col] = est_interval(
                v7.count(s["mean"]), v7.count(s["p2_5"]), v7.count(s["p97_5"])
            )
    df = pd.DataFrame(
        [{"Measure": labels[k], **cells[k]} for k in labels], columns=["Measure"] + cols
    )
    write_table(df, "table2_network_size", out)
    return df


def table_3(src, out: Out) -> pd.DataFrame:
    """Connectivity by period: partners, isolates, largest-component share and transitivity,
    observed and under the null model (mean with its 2.5th-97.5th percentiles)."""
    net = src.csv("a3_network/network_by_window.csv")
    null = src.csv("a4_null/null_by_window.csv")
    cols = [v7.period_label(p) for p in PERIODS]
    labels = [
        "Partners per institution, mean (median)",
        "Institutions with no partner, %",
        "Largest connected component, % of institutions, observed",
        f"Largest connected component, % of institutions, null model mean (2.5th{EN}97.5th "
        "percentile)",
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
            f"{v7.num(r['mean_partners'], 1)} ({median_text(r['median_partners'])})"
        )
        cells[labels[1]][col] = v7.pct(r["isolate_share"], 1)
        cells[labels[2]][col] = v7.pct(r["lcc_share"], 1)
        cells[labels[3]][col] = est_interval(
            v7.pct(lcc["null_mean"]), v7.pct(lcc["band_lo"]), v7.pct(lcc["band_hi"])
        )
        cells[labels[4]][col] = v7.num(r["transitivity"], 3)
        cells[labels[5]][col] = est_interval(
            v7.num(tr["null_mean"], 3), v7.num(tr["band_lo"], 3), v7.num(tr["band_hi"], 3)
        )
    df = pd.DataFrame(
        [{"Measure": lab, **cells[lab]} for lab in labels], columns=["Measure"] + cols
    )
    write_table(df, "table3_connectivity", out)
    return df


def table_4(src, out: Out) -> pd.DataFrame:
    """The WHO region with the most publications in each period, by whole counting, with its
    whole and fractional shares; the fractional leader must be the same region."""
    reg = src.csv("a9_geography/who_region_by_window.csv")
    rows = []
    for p in PERIODS:
        r = reg[
            (reg["family"] == "period") & (reg["window"] == p) & (reg["denominator"] == "resolved")
        ]
        if set(r["region"]) != set(v7.REGIONS):
            raise ValueError(f"{p}: unexpected regions {sorted(set(r['region']))}")
        top = r.sort_values(["whole", "fractional"], ascending=False).iloc[0]
        top_frac = r.sort_values("fractional", ascending=False).iloc[0]["region"]
        if top_frac != top["region"]:
            raise ValueError(f"{p}: the leading region differs between whole and fractional counts")
        rows.append(
            {
                "Period": v7.period_label(p),
                "Leading region": v7.REGION_NAMES[top["region"]],
                "Share of publications, % (95% CI)": est_interval(
                    v7.pct(top["share_whole"]),
                    v7.pct(top["share_whole_lo"]),
                    v7.pct(top["share_whole_hi"]),
                ),
                "Fractional share, % (95% CI)": est_interval(
                    v7.pct(top["share_fractional"]),
                    v7.pct(top["share_fractional_boot_lo"]),
                    v7.pct(top["share_fractional_boot_hi"]),
                ),
            }
        )
    df = pd.DataFrame(rows)
    write_table(df, "table4_who_region", out)
    return df


def table_5(src, out: Out) -> pd.DataFrame:
    """Collaboration by funding category, pooled 2016-2025, main analysis only."""
    net = src.csv("a10_funding/network_by_stratum.csv")
    sm = src.csv("a10_funding/network_by_stratum_size_matched.csv")
    meas = src.csv("a10_funding/stratum_measures.csv")
    pairs = src.csv("a13_within_between/pairs_by_window.csv")
    labels = [
        "Publications",
        "Largest connected component, % (size-matched)",
        "Partners per institution, mean (size-matched)",
        "Domains per publication, mean (95% CI)",
        "Units per publication, mean",
        "Publications with a within-institution pair, %",
        "Publications with a between-institution pair, %",
    ]
    pooled = {"family": "pooled", "window": "2016-2025"}
    cells: dict[str, dict[str, str]] = {lab: {} for lab in labels}
    m_seen = set()
    for stratum in STRATA:
        col = STRATUM_HEAD[stratum]
        f = one_row(net, stratum=stratum, basis="full", variant="main", **pooled)
        lcc = one_row(sm, variant="main", stratum=stratum, metric="lcc_share", **pooled)
        partners = one_row(sm, variant="main", stratum=stratum, metric="mean_partners", **pooled)
        m_seen |= {int(lcc["m"]), int(partners["m"])}
        span = one_row(meas, stratum=stratum, level="publication", measure="span", **pooled)
        units = one_row(meas, stratum=stratum, level="publication", measure="n_units", **pooled)
        q = one_row(pairs, variant="main", group_kind="stratum", group=stratum, **pooled)
        cells[labels[0]][col] = v7.count(f["n_publications_network_series"])
        cells[labels[1]][col] = v7.pct(lcc["mean"], 1)
        cells[labels[2]][col] = v7.num(partners["mean"], 1)
        cells[labels[3]][col] = est_interval(
            v7.num(span["mean"], 2), v7.num(span["mean_lo"], 2), v7.num(span["mean_hi"], 2)
        )
        cells[labels[4]][col] = v7.num(units["mean"], 2)
        cells[labels[5]][col] = v7.pct(q["share_with_within"], 1)
        cells[labels[6]][col] = v7.pct(q["share_with_between"], 1)
    if len(m_seen) != 1:
        raise ValueError(f"size-matched draws of {sorted(m_seen)} publications, not one size")
    heads = [STRATUM_HEAD[s] for s in STRATA]
    df = pd.DataFrame(
        [{"Measure": lab, **cells[lab]} for lab in labels], columns=["Measure"] + heads
    )
    write_table(df, "table5_funding", out)
    return df


# ---------------------------------------------------------------------------------------------


def write_manifest(folder: Path, src, run_manifest: dict, outputs: list[str]) -> Path:
    """Inputs (with sha256), the run's label and commit, and the outputs (with sha256)."""
    files = {o: v7.sha256(ROOT / o if not Path(o).is_absolute() else Path(o)) for o in outputs}
    path = folder / "manifest.json"
    path.write_text(
        json.dumps(
            {
                "script": SCRIPT,
                "run": rel(src.run),
                "run_label": run_manifest.get("label"),
                "run_commit": run_manifest.get("commit"),
                "run_created_at": run_manifest.get("created_at"),
                "inputs": dict(sorted(src.used.items())),
                "outputs": files,
            },
            indent=2,
        )
        + "\n"
    )
    return path


def setup_matplotlib() -> None:
    plt.switch_backend("agg")
    v7.style()


def sources(run: Path):
    src = v7.Sources(run)
    src._note(run / "MANIFEST.json")
    return src


def draw_figures(run: Path, run_manifest: dict, out: Out) -> None:
    src = sources(run)
    figure_1(src, out)
    figure_2(src, out)
    figure_3(src, out)
    figure_4(src, out)
    supplementary_1_to_5(src, out)
    sfigure_6(src, out)
    out.figures.mkdir(parents=True, exist_ok=True)
    write_manifest(out.figures, src, run_manifest, out.outputs)


def write_tables(run: Path, run_manifest: dict, out: Out) -> None:
    src = sources(run)
    for build in (table_1, table_2, table_3, table_4, table_5):
        build(src, out)
    write_manifest(out.tables, src, run_manifest, out.outputs)


def main(argv: list[str] | None = None) -> list[str]:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run", type=Path, default=RUN_DEFAULT, help="institution-level run folder")
    ap.add_argument("--allow-label", default="validated", help="run label to accept")
    ap.add_argument(
        "--out", type=Path, default=OUT_DEFAULT, help="folder for figures/, tables_main/"
    )
    ap.add_argument("--figures-only", action="store_true", help="draw the figures only")
    ap.add_argument("--tables-only", action="store_true", help="write the tables only")
    args = ap.parse_args(argv)
    run = args.run.resolve()
    run_manifest = json.loads((run / "MANIFEST.json").read_text())
    if run_manifest.get("label") != args.allow_label:
        raise SystemExit(f"run label is {run_manifest.get('label')!r}, not {args.allow_label!r}")
    setup_matplotlib()
    written: list[str] = []
    if not args.tables_only:
        figs = Out(args.out)
        draw_figures(run, run_manifest, figs)
        written += figs.outputs
    if not args.figures_only:
        tabs = Out(args.out)
        write_tables(run, run_manifest, tabs)
        written += tabs.outputs
    for o in written:
        print(o)
    return written


if __name__ == "__main__":
    main()
