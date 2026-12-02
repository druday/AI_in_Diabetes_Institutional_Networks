#!/usr/bin/env python3
"""Manuscript v12: Figs. 1-4, Supplementary Figs. 1-7 and main Tables 1-3, with collaboration
reported at two levels only, institutions and standardized units, and in the terms of the v12
display plan (docs/revision/V12_BUILD_SPEC.md, sections 1, 2 and 4; first author, 30 Nov 2026).

Built on scripts/revision/make_figures_v11.py, which is imported (never edited), and through it
on v8 and v7: every panel that v12 keeps is drawn by their code, and v7 to v11 build as before.
What changes from v11:

- Fig. 1 is rebuilt for the two levels and is compact (180 mm wide, FIG1_HEIGHT tall). a is
  v8's panel a (annual publications with the strip of the share listing more than one
  affiliation). b, the share of nodes in the largest component, and c, clustering
  (transitivity), each show institutions and standardized units in one panel with the encodings
  of v11's panel d: an open marker for the full period; a filled marker on a vertical bar for
  the mean and the 2.5th-97.5th percentiles of the equal-size samples; a short line on a tinted
  band for the value expected by chance (the null model's mean and 2.5th-97.5th percentiles).
  One key serves both panels, in two rows: the levels (color and marker shape), then the three
  encodings in a neutral ink. Both panels are read from the two runs' own files through one
  table (two_levels), which main Table 2 also reads.
- Fig. 2 (v11's) and Fig. 3 (v8's) change only in wording (FIG2_WORDS, FIG3_WORDS); Fig. 4 is
  v8's, unchanged.
- Supplementary Figs. 1-6 are v8's, with the retired terms replaced where a title, a key or a
  label carried one (SFIG_WORDS, SFIG6_ROWS). A new Supplementary Figure (built as sfig7; its
  number, like the others', is set in SFIG_NUMBER until the numbering is final) holds the two
  panels that left Fig. 1: a, the largest-component share at four levels of nodes (v11's
  Fig. 1d, with "Raw affiliation text" for the finest level and the encodings' key of Fig. 1,
  which v11 gave in its panel c); b, institutions and ties by period (v11's Fig. 1b). Both are
  drawn by v11's code and moved.
- Table 1 lists the domains of each analysis group in one cell (two columns, nine rows), named
  through an explicit display-name map that is checked against the configuration at every build.
- Table 2 merges v11's Tables 2 and 3: one block per level (a "§ " row), with nodes, ties, the
  median number of partners, and the largest-component share and clustering beside the value
  expected by chance. Table 3 is v11's Table 5 in seven rows with short labels.

No figure text and no table cell may carry a term the display plan retired (RETIRED): the build
stops on one. Values are read from the output files of the institution run
(outputs_v2/analysis_v2_1/institutions_validated) and the standardized-unit run
(outputs_v2/analysis_v2_1/units_std_v2); nothing is typed in. Source-data files keep the runs'
column names (null_mean, size_matched_mean, ...): they are data, not display text.

Usage:
    python scripts/revision/make_figures_v12.py [--run DIR] [--units-run DIR] [--out DIR]
        [--figures-only | --tables-only] [--prune]
Writes (default --out manuscript_v12) figures/*.png and *.pdf, figures/source_data/*.csv,
figures/manifest.json, tables_main/table1_domains.csv, table2_networks.csv, table3_funding.csv
and tables_main/manifest.json (inputs with sha256, both runs' labels and commits, outputs with
sha256). Figure files left in figures/ by an earlier build under another name are listed, and
removed with --prune. No network access.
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
from matplotlib.legend_handler import HandlerBase
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from matplotlib.text import Text
from matplotlib.ticker import MultipleLocator

HERE = Path(__file__).resolve().parent


def _load_v11():
    """make_figures_v11 as a module (scripts/revision is not a package)."""
    name = "make_figures_v11"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


v11 = _load_v11()
v8, v7 = v11.v8, v11.v7

ROOT = v11.ROOT
RUN_DEFAULT = v11.RUN_DEFAULT
UNITS_RUN_DEFAULT = v11.UNITS_RUN_DEFAULT
OUT_DEFAULT = ROOT / "manuscript_v12"
SCRIPT = "scripts/revision/make_figures_v12.py"
PERIODS = v11.PERIODS
STRATA = v11.STRATA
EN = v11.EN
MM = v7.MM
UNITS = v11.UNITS
Out, save, source_data, one_row = v8.Out, v8.save, v8.source_data, v8.one_row

# ---------------------------------------------------------------------------------------------
# Terms (build specification, section 1): what no figure text or table cell may say
# ---------------------------------------------------------------------------------------------

EXPECTED_KEY = "Expected by chance (null model)"  # the one place a key may name the null model
RETIRED = (  # (the retired term, as reported; how it is found)
    ("affiliation unit", re.compile(r"affiliation\s+units?", re.I)),
    (
        "null model (outside 'expected by chance (null model)')",
        re.compile(r"(?<!expected by chance \()null[\s-]model", re.I),
    ),
    ("reference (for what is expected by chance)", re.compile(r"\breference\b", re.I)),
    ("size-matched", re.compile(r"size[\s-]matched", re.I)),
    ("samples of equal size", re.compile(r"samples?\s+of\s+equal\s+size", re.I)),
    ("at a common size", re.compile(r"common\s+size", re.I)),
    ("paper size", re.compile(r"paper[\s-]sizes?", re.I)),
    (
        "transitivity (outside 'clustering (transitivity)')",
        re.compile(r"(?<!clustering \()transitivity", re.I),
    ),
    ("affiliation strings", re.compile(r"affiliation\s+strings?", re.I)),
    ("affiliation text (without 'raw')", re.compile(r"(?<!raw )affiliation\s+texts?", re.I)),
    ("LCC", re.compile(r"\bLCC\b")),
    # v12 text (30 Nov 2026): the main analysis, domains per publication and the adjusted difference
    ("primary analysis", re.compile(r"\bprimary\s+analys[ie]s\b", re.I)),
    ("domain span", re.compile(r"\bdomain\s+span\b", re.I)),
    ("standardized difference", re.compile(r"\bstandardized\s+difference\b", re.I)),
)


def retired_terms(text: str) -> list[str]:
    """The retired terms a display text carries (empty when it carries none)."""
    flat = " ".join(str(text).split())
    return [name for name, pattern in RETIRED if pattern.search(flat)]


def figure_texts(fig) -> list[str]:
    """Every text a figure shows: titles, labels, tick labels, keys and annotations."""
    return [t.get_text() for t in fig.findobj(Text) if t.get_visible() and t.get_text().strip()]


def check_figure_terms(fig, name: str) -> None:
    """Stop when a text of the figure carries a retired term, or when the null model is named
    more than once (the specification allows it once, in a key)."""
    texts = figure_texts(fig)
    bad = [(term, s) for s in texts for term in retired_terms(s)]
    if bad:
        raise ValueError(f"{name}: retired terms in the figure: {bad}")
    named = [s for s in texts if re.search(r"null[\s-]model", s, re.I)]
    if len(named) > 1:
        raise ValueError(f"{name}: the null model is named {len(named)} times: {named}")


# ---------------------------------------------------------------------------------------------
# The two levels by period: one table for Fig. 1b-c and Table 2
# ---------------------------------------------------------------------------------------------

A1_PERIODS = "a1_a2_counts/periods.csv"
A2_SAMPLES = "a2_structure/subsample_summary.csv"
A3_NETWORK = "a3_network/network_by_window.csv"
A4_NULL = "a4_null/null_by_window.csv"
LEVELS = ("institutions", UNITS)  # the two levels of the main text, in the order they are shown
NODES_COLUMN = {"institutions": "n_institutions", UNITS: "n_nodes"}
LEVEL_NAME = {level: v11.LEVEL_NAME[level] for level in LEVELS}
LEVEL_COLOR = {level: v11.LEVEL_COLOR[level] for level in LEVELS}  # v11's blue and orange
LEVEL_MARKER = {level: v11.LEVEL_MARKER[level] for level in LEVELS}
METRICS = ("lcc_share", "transitivity")


def level_files(src, usrc, level: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """The network, null-model and equal-size-sample tables of one level, each from the run that
    computed the level."""
    if level == "institutions":
        return src.csv(A3_NETWORK), src.csv(A4_NULL), src.csv(A2_SAMPLES)
    if level != UNITS:
        raise ValueError(f"no run for level {level!r}")
    net, null, sub = (
        v11.level_rows(usrc.csv(rel), UNITS) for rel in (A3_NETWORK, A4_NULL, A2_SAMPLES)
    )
    return net, null, sub


def _single(values: set, what: str) -> int:
    if len(values) != 1:
        raise ValueError(f"{what}: {sorted(values)}, not one value")
    return int(next(iter(values)))


def two_levels(src, usrc) -> pd.DataFrame:
    """One row per level and period: publications, nodes, ties and the median number of
    partners, and for the largest-component share and clustering (transitivity) the full-period
    value, the value expected by chance (the null model's mean with its 2.5th-97.5th
    percentiles) and the equal-size samples (mean with their 2.5th-97.5th percentiles). The
    columns m, n_samples and n_randomizations are the same in every row: publications per
    equal-size sample, the number of samples and the number of randomized networks.

    Stops when a level's publications in a period are not the periods table's (so the two runs
    count the same publications), when the null-model file's observed value is not the network
    file's, when an interval does not contain its mean, or when the samples or the randomizations
    are not of one size."""
    periods = src.csv(A1_PERIODS)
    rows = []
    m_seen, samples_seen, null_seen = set(), set(), set()
    for level in LEVELS:
        net, null, sub = level_files(src, usrc, level)
        for p in PERIODS:
            r = one_row(net, family="period", variant="main", window=p)
            row = {
                "level": level,
                "level_label": LEVEL_NAME[level],
                "window": p,
                "n_publications": int(r["n_publications_network_series"]),
                "n_nodes": int(r[NODES_COLUMN[level]]),
                "n_edges": int(r["n_edges"]),
                "median_partners": float(r["median_partners"]),
            }
            if row["n_publications"] != int(one_row(periods, period=p)["network_series"]):
                raise ValueError(
                    f"{level} {p}: {row['n_publications']} network-series publications, not the "
                    "periods table's"
                )
            for metric in METRICS:
                nr = one_row(
                    null, family="period", variant="main", null_rows="all", window=p, metric=metric
                )
                s = v7.sub_row(sub, "period", "main", p, metric)
                if not np.isclose(float(nr["observed"]), float(r[metric]), rtol=1e-12, atol=0.0):
                    raise ValueError(
                        f"{level} {p}, {metric}: the null-model file's observed value "
                        f"({nr['observed']!r}) is not the network file's ({r[metric]!r})"
                    )
                if not nr["band_lo"] <= nr["null_mean"] <= nr["band_hi"]:
                    raise ValueError(f"{level} {p}, {metric}: the null band misses its mean")
                if not s["p2_5"] <= s["mean"] <= s["p97_5"]:
                    raise ValueError(f"{level} {p}, {metric}: the samples' range misses its mean")
                row |= {
                    metric: float(r[metric]),
                    f"{metric}_null_mean": float(nr["null_mean"]),
                    f"{metric}_null_lo": float(nr["band_lo"]),
                    f"{metric}_null_hi": float(nr["band_hi"]),
                    f"{metric}_sm_mean": float(s["mean"]),
                    f"{metric}_sm_p2_5": float(s["p2_5"]),
                    f"{metric}_sm_p97_5": float(s["p97_5"]),
                }
                m_seen.add(int(s["m"]))
                samples_seen.add(int(s["n_repeats"]))
                null_seen.add(int(nr["n_samples"]))
            rows.append(row)
    frame = pd.DataFrame(rows)
    frame["m"] = _single(m_seen, "publications per equal-size sample")
    frame["n_samples"] = _single(samples_seen, "equal-size samples per period")
    frame["n_randomizations"] = _single(null_seen, "randomized networks per period")
    return frame


# ---------------------------------------------------------------------------------------------
# Fig. 1 | Growth, and connectivity at the two levels
# ---------------------------------------------------------------------------------------------

FIG1_V8_HEIGHT = v11.FIG1_V8_HEIGHT  # the height v8 draws panel a in
FIG1_HEIGHT = 138.0  # about 5.4 in (at most 6): the figure and a 100-word legend fit one page
# v8's panel a where v11 put it (the first five points of v11's layout: the publications axes
# 45 -> 25 mm, the affiliation strip 13 -> 11 mm), in a figure of FIG1_HEIGHT. Pairs (drawn at,
# placed at), millimeters from the top.
FIG1_PANEL_A = (*v11.FIG1_LAYOUT[:5], (FIG1_V8_HEIGHT, FIG1_HEIGHT))
FIG1_KEY_LEFT = 17.0
FIG1_KEY_TOP = (53.6, 58.4)  # the key's two rows: the levels, then the three encodings
FIG1_LETTER_TOP = 64.2  # the letters b and c, above the top left of their panels
FIG1_AXES_TOP = 68.0
FIG1_AXES_HEIGHT = 62.0
FIG1_PANELS = (  # (letter, measure, letter left, axes left, axes width)
    ("b", "lcc_share", 2.0, 17.0, 70.0),
    ("c", "transitivity", 90.0, 105.0, 70.0),
)
FIG1_MEASURE = {  # y label, scale, y limits, tick step, source-data name
    "lcc_share": (
        "Share in the largest component (%)",
        100.0,
        (0.0, 100.0),
        20.0,
        "fig1b_largest_component",
    ),
    "transitivity": ("Clustering (transitivity)", 1.0, (0.2, 1.0), 0.2, "fig1c_clustering"),
}
# where a period's four symbols sit on the category axis (periods at 0, 1, ...): the two levels'
# slots SLOT apart, and in a slot the full-period value on its chance band HALF left of the slot's
# center and the equal-size mean HALF right of it
FIG1_SLOT = 0.42
FIG1_HALF = 0.09
FIG1_BAND = 0.15  # width of the chance band (its mean is a line of the same width)
KEY_FULL = "Full period"
KEY_SAMPLES = f"Equal-size samples, mean and 2.5th{EN}97.5th percentiles"
KEY_CHANCE = f"{EXPECTED_KEY}, mean and 2.5th{EN}97.5th percentiles"
# The encodings are keyed once, in a neutral ink, whatever the level: color and marker shape say
# which level a symbol belongs to (the levels' key), and this key says what an open marker, a
# filled marker on a bar and a line on a band are. The same row serves the two levels of Fig. 1
# and the four levels of the Supplementary Figure.
KEY_INK = v7.INK2
KEY_BAND = v11.NULL_TINT_KEY
ENCODINGS = (("open", KEY_FULL), ("interval", KEY_SAMPLES), ("band", KEY_CHANCE))


class Symbol:
    """A key entry for one encoding of the level panels: 'open', the full-period value;
    'interval', the mean of the equal-size samples on the bar of their percentiles; 'band', the
    mean expected by chance on the band of its percentiles. A plain class (see v8.Out on
    dataclasses in a script)."""

    def __init__(self, kind: str, label: str) -> None:
        if kind not in ("open", "interval", "band"):
            raise ValueError(f"unknown key symbol {kind!r}")
        self.kind, self.label = kind, label

    def get_label(self) -> str:
        return self.label


class SymbolHandler(HandlerBase):
    """Draws a Symbol in a key as the panels draw it, in the key's neutral ink."""

    def create_artists(
        self, legend, orig_handle, xdescent, ydescent, width, height, fontsize, trans
    ):
        cx, cy = -xdescent + width / 2, -ydescent + height / 2
        if orig_handle.kind == "band":
            w, h = 0.95 * fontsize, 0.72 * fontsize
            out = [
                Rectangle((cx - w / 2, cy - h / 2), w, h, facecolor=KEY_BAND, edgecolor="none"),
                Line2D([cx - w / 2, cx + w / 2], [cy, cy], color=KEY_INK, lw=0.9),
            ]
        else:
            filled = orig_handle.kind == "interval"
            reach = 0.8 * fontsize  # the bar shows above and below its marker
            bar = [Line2D([cx, cx], [cy - reach, cy + reach], color=KEY_INK, lw=0.8)]
            marker = Line2D(
                [cx],
                [cy],
                ls="none",
                marker="o",
                ms=4.2 if filled else 4.0,
                mfc=KEY_INK if filled else "white",
                mec="white" if filled else KEY_INK,
                mew=0.5 if filled else 0.9,
            )
            out = [*(bar if filled else []), marker]
        for a in out:
            a.set_transform(trans)
        return out


def level_key(fig, x: float, y: float):
    """The key row naming the two levels: each level's filled marker in its color."""
    handles = [
        v7.key("point", LEVEL_COLOR[lv], LEVEL_MARKER[lv], label=LEVEL_NAME[lv]) for lv in LEVELS
    ]
    return v7.key_row(fig, x, y, handles, columnspacing=1.6)


def encoding_key(fig, x: float, y: float):
    """The key row of the three encodings (the wording of the build specification), its top
    left at x, y millimeters."""
    return v7.key_row(
        fig,
        x,
        y,
        [Symbol(kind, label) for kind, label in ENCODINGS],
        handler_map={Symbol: SymbolHandler()},
        columnspacing=1.3,
    )


def draw_levels(ax, frame: pd.DataFrame, metric: str, scale: float, levels=LEVELS) -> None:
    """A level panel: for each period and level, the band expected by chance (a tint of the
    level's hue) with its mean (a short line in the hue), the full-period value (open marker) on
    the band's position, and right of it the mean of the equal-size samples (filled marker) on
    the bar of their 2.5th-97.5th percentiles. The encodings of v11's Fig. 1d."""
    offs = v8.group_offsets(len(levels), FIG1_SLOT * len(levels))
    for i, p in enumerate(PERIODS):
        for k, level in enumerate(levels):
            r = one_row(frame, level=level, window=p)
            color, marker = LEVEL_COLOR[level], LEVEL_MARKER[level]
            x_obs, x_sm = i + offs[k] - FIG1_HALF, i + offs[k] + FIG1_HALF
            lo, hi = scale * r[f"{metric}_null_lo"], scale * r[f"{metric}_null_hi"]
            ax.bar(
                x_obs, hi - lo, bottom=lo, width=FIG1_BAND, color=v11.tint(color), lw=0, zorder=1
            )
            ax.hlines(
                scale * r[f"{metric}_null_mean"],
                x_obs - FIG1_BAND / 2,
                x_obs + FIG1_BAND / 2,
                color=color,
                lw=0.9,
                zorder=1.5,
            )
            v7.point(ax, x_obs, scale * r[metric], color, marker, filled=False, ms=4.0, z=4)
            v7.errbar(
                ax,
                [x_sm],
                [scale * r[f"{metric}_sm_mean"]],
                [scale * r[f"{metric}_sm_p2_5"]],
                [scale * r[f"{metric}_sm_p97_5"]],
                color,
                marker,
                ms=4.2,
                z=4,
            )


def level_source_data(frame: pd.DataFrame, metric: str) -> pd.DataFrame:
    """The values behind one level panel, in the columns of v11's source data."""
    return pd.DataFrame(
        {
            "level": frame["level"],
            "level_label": frame["level_label"],
            "window": frame["window"],
            "n_nodes": frame["n_nodes"],
            "observed": frame[metric],
            "null_mean": frame[f"{metric}_null_mean"],
            "null_band_lo": frame[f"{metric}_null_lo"],
            "null_band_hi": frame[f"{metric}_null_hi"],
            "size_matched_mean": frame[f"{metric}_sm_mean"],
            "size_matched_p2_5": frame[f"{metric}_sm_p2_5"],
            "size_matched_p97_5": frame[f"{metric}_sm_p97_5"],
            "m": frame["m"],
            "n_samples": frame["n_samples"],
            "n_randomizations": frame["n_randomizations"],
        }
    )


@contextmanager
def captured_source_data() -> Iterator[dict[str, pd.DataFrame]]:
    """Run v8's and v11's figure code without writing source data: each table is handed back by
    name (v12 writes those of the panels it keeps, under the panels' v12 names)."""
    got: dict[str, pd.DataFrame] = {}
    old = (v8.source_data, v11.source_data)

    def capture(df: pd.DataFrame, name: str, _out) -> None:
        got[name] = df

    v8.source_data = v11.source_data = capture
    try:
        yield got
    finally:
        v8.source_data, v11.source_data = old


def remove_parts(fig, axes_labels=(), letters=(), keys=()) -> None:
    """Take panels out of a drawn figure: the axes with the given labels, the panel letters, and
    the figure keys that hold one of the given entries. Every part named must be there."""
    for label in axes_labels:
        found = [a for a in fig.axes if a.get_label() == label]
        if len(found) != 1:
            raise ValueError(f"axes {label!r}: {len(found)} found, not one")
        fig.delaxes(found[0])
    for letter in letters:
        found = [t for t in fig.texts if t.get_text() == letter]
        if len(found) != 1:
            raise ValueError(f"panel letter {letter!r}: {len(found)} found, not one")
        found[0].remove()
    for entry in keys:
        found = [leg for leg in fig.legends if entry in [t.get_text() for t in leg.get_texts()]]
        if len(found) != 1:
            raise ValueError(f"key with the entry {entry!r}: {len(found)} found, not one")
        found[0].remove()


# readers of v12 (30 Nov 2026): the blue bars are the years of the network analyses; the network
# analyses themselves use the network series (the line)
FIG1_WORDS = {"(network and trend analyses)": "(years of the network analyses)"}


def figure_1(src, usrc, out: Out, keep: bool = False):
    """a, v8's panel a; b and c, the largest-component share and clustering by period at the
    two levels, against chance, with one key."""
    with captured_source_data() as got:
        fig = v8.figure_1(src, out, keep=True)
    remove_parts(
        fig,
        axes_labels=("fig1b_institutions", "fig1b_ties", "fig1c_lcc", "fig1c_transitivity"),
        letters=("b", "c"),
        keys=("Full period", "Observed, full period"),
    )
    v11.compress_layout(fig, FIG1_PANEL_A)
    v8.reword(fig, FIG1_WORDS)
    source_data(got["fig1a_annual_output"], "fig1a_annual_output", out)

    frame = two_levels(src, usrc)
    level_key(fig, FIG1_KEY_LEFT, FIG1_KEY_TOP[0])
    encoding_key(fig, FIG1_KEY_LEFT, FIG1_KEY_TOP[1])
    labels = [v7.period_label(p) for p in PERIODS]
    for letter, metric, letter_left, left, width in FIG1_PANELS:
        ylab, scale, ylim, step, name = FIG1_MEASURE[metric]
        v7.letter(fig, letter_left, FIG1_LETTER_TOP, letter)
        ax = v7.axes_mm(fig, left, FIG1_AXES_TOP, width, FIG1_AXES_HEIGHT)
        ax.set_label(name)
        draw_levels(ax, frame, metric, scale)
        v8.category_axis(ax, labels)
        ax.set_ylim(*ylim)
        ax.yaxis.set_major_locator(MultipleLocator(step))
        ax.set_ylabel(ylab)
        v7.ygrid(ax)
        source_data(level_source_data(frame, metric), name, out)
    check_figure_terms(fig, "fig1")
    if keep:
        return fig
    save(fig, "fig1", out)
    return None


# ---------------------------------------------------------------------------------------------
# Figs. 2-4 | v11's Fig. 2 and v8's Figs. 3 and 4; Figs. 2 and 3 in the v12 wording
# ---------------------------------------------------------------------------------------------

FIG2_WORDS = {
    "Distinct partners per institution, size-matched": (
        "Distinct partners per institution, equal-size samples"
    ),
    "Distinct partners per standardized unit, size-matched": (
        "Distinct partners per standardized unit, equal-size samples"
    ),
    "Consecutive periods, institutions, size-matched": (
        "Consecutive periods, institutions, equal-size samples"
    ),
    "Consecutive periods, standardized units, size-matched": (
        "Consecutive periods, standardized units, equal-size samples"
    ),
    f"2.5th{EN}97.5th percentiles of the size-matched draws": (
        f"2.5th{EN}97.5th percentiles of the equal-size samples"
    ),
}
# Fig. 3: the four wordings of the build specification (section 4). The key of panel b is set on
# two lines (on one it ran into panel c), and the count under it follows its wording ("the
# band" has no referent once the key says "range") and moves down to clear the second line.
FIG3_INSIDE = f"within the range expected by chance\n(2.5th{EN}97.5th percentiles)"
FIG3_OUTSIDE = "pairs outside the range"
FIG3_WORDS = {
    "Standardized for paper size and institutions (bootstrap 95% CI)": (
        "Adjusted for units and institutions per publication (bootstrap 95% CI)"
    ),
    "Within paper-size strata (crude, Wilson 95% CI)": (
        "By number of units per publication (unadjusted, Wilson 95% CI)"
    ),
    # readers of v12 (30 Nov 2026): one word for the unadjusted share, a plain panel title, and
    # "pair count" for the measure the Methods call the pair count of clinical medicine
    "Crude (Wilson 95% CI)": "Unadjusted (Wilson 95% CI)",
    "All eligible publications": "Publications with two or more units",
    "Strength": "Pair count",
    f"inside the reference band (2.5th{EN}97.5th)": FIG3_INSIDE,
    f"Reference, 2.5th{EN}97.5th percentiles": f"Expected by chance, 2.5th{EN}97.5th percentiles",
    "pairs outside the band": FIG3_OUTSIDE,
}
FIG3_COUNT_DOWN = 0.03  # the count's move down, in heights of the heat-map axes


def figure_2(src, usrc, out: Out, keep: bool = False):
    """v11's Fig. 2 with "equal-size samples" for "size-matched" in titles and keys."""
    fig = v11.figure_2(src, usrc, out, keep=True)
    v8.reword(fig, FIG2_WORDS)
    check_figure_terms(fig, "fig2")
    if keep:
        return fig
    save(fig, "fig2", out)
    return None


def figure_3(src, out: Out, keep: bool = False):
    """v8's Fig. 3 in the v12 wording."""
    fig, _ = v8.figure_3(src, out, keep=True)
    v8.reword(fig, FIG3_WORDS)
    moved = 0
    for t in fig.findobj(Text):
        if t.get_text().endswith(FIG3_OUTSIDE):
            x, y = t.get_position()
            t.set_position((x, y - FIG3_COUNT_DOWN))
            moved += 1
        elif t.get_text() == FIG3_INSIDE:
            t.set_linespacing(1.15)
    if moved != 1:
        raise ValueError(f"Fig. 3b: {moved} counts of pairs outside the range, not one")
    check_figure_terms(fig, "fig3")
    bbox = v8.crop_below(fig)
    if keep:
        return fig, bbox
    save(fig, "fig3", out, bbox=bbox)
    return None


def figure_4(src, out: Out, keep: bool = False):
    """v8's Fig. 4, unchanged (checked for retired terms like every figure)."""
    fig = v8.figure_4(src, out, keep=True)
    check_figure_terms(fig, "fig4")
    if keep:
        return fig
    save(fig, "fig4", out)
    return None


# ---------------------------------------------------------------------------------------------
# Supplementary Figures | v8's six in the v12 wording, and the panels that left Fig. 1
# ---------------------------------------------------------------------------------------------

# The number each Supplementary Figure is saved under (sfig<N>.png and .pdf, and its source data
# sfig<N>...csv), by the name it is built under. The new figure stays 7 until the numbering by
# order of first citation is final (build specification, section 4); to renumber, change the
# numbers here (they must stay 1-7, each once) and rebuild with --prune.
SFIG_NUMBER = {
    "sfig1": 1,  # cohort derivation
    "sfig2": 2,  # participation tiers between periods
    "sfig3": 3,  # domain pairs by period
    "sfig4": 4,  # countries and WHO regions
    "sfig5": 5,  # funding categories
    "sfig6": 7,  # sensitivity of the interdisciplinarity trend
    "sfig7": 6,  # four levels of nodes; institutions and ties
}
SFIG_WORDS = {  # by the name the figure is built under
    "sfig3": {
        f"Inside the reference band (2.5th{EN}97.5th percentiles)": (
            f"Within the range expected by chance (2.5th{EN}97.5th percentiles)"
        ),
        "outside the band": "outside the range",
    },
    "sfig5": {
        f"Size-matched networks: mean and 2.5th{EN}97.5th percentiles of 1,000 draws": (
            f"Networks of equal-size samples: mean and 2.5th{EN}97.5th percentiles of 1,000 samples"
        ),
        "Transitivity": "Clustering (transitivity)",
        "Domain span": "Domains per publication",
    },
    "sfig6": {
        "Sensitivity analyses, paper size only": "Sensitivity analyses, units per publication only",
        "Primary analysis": "Main analysis",
        "Standardized difference": "Adjusted difference",
    },
}
SFIG6_ROWS = {  # the rows of v8's forest plot (figure and source data) that named paper size
    "Paper size and institutions (main model)": (
        "Units and institutions per publication (main model)"
    ),
    "Paper size only": "Units per publication only",
}
SFIG7_HEIGHT = 117.0
SFIG7_LEVELS_AXES = (17.0, 15.0, 158.0, 44.0)  # left, top, width, height (millimeters)
SFIG7_B_TOP = 68.0  # panel b: letter and key
SFIG7_B_AXES = ((17.0, 74.5, 70.0, 34.0), (105.0, 74.5, 70.0, 34.0))
SFIG7_LEVEL_NAME = {"affiliation_text": "Raw affiliation text"}


def sfig7_words(m: int) -> dict[str, str]:
    """v11's texts of the two panels and their v12 wording (m publications per sample)."""
    return {
        "Affiliation text": SFIG7_LEVEL_NAME["affiliation_text"],
        "Largest-component share (%)": FIG1_MEASURE["lcc_share"][0],
        f"Size-matched mean ({m:,} publications per draw)": (
            f"Equal-size samples, mean ({m:,} publications per sample)"
        ),
        f"2.5th{EN}97.5th percentiles of the draws": f"2.5th{EN}97.5th percentiles of the samples",
    }


def sfig_name(name: str, numbers: dict[str, int] | None = None) -> str:
    """The name a Supplementary Figure, or one of its source-data files, is written under: the
    number of the name it is built under replaced by its number in SFIG_NUMBER."""
    numbers = SFIG_NUMBER if numbers is None else numbers
    if sorted(numbers.values()) != list(range(1, len(numbers) + 1)):
        raise ValueError(f"Supplementary Figure numbers {sorted(numbers.values())} are not 1-n")
    m = re.match(r"^(sfig\d+)(.*)$", name)
    if not m:
        return name
    if m.group(1) not in numbers:
        raise ValueError(f"{name}: no number for {m.group(1)}")
    return f"sfig{numbers[m.group(1)]}{m.group(2)}"


@contextmanager
def v12_supplementary_outputs() -> Iterator[None]:
    """While the context lasts, a figure that v8 (or v7 through it) saves is first put in the
    v12 wording (SFIG_WORDS) and checked for retired terms, and it and its source data are
    written under the name sfig_name gives."""
    real_save, real_source = v8.save, v8.source_data

    def save_(fig, name: str, out: Out, bbox=None) -> None:
        if name in SFIG_WORDS:
            v8.reword(fig, SFIG_WORDS[name])
        check_figure_terms(fig, name)
        real_save(fig, sfig_name(name), out, bbox=bbox)

    def source_(df: pd.DataFrame, name: str, out: Out) -> None:
        real_source(df, sfig_name(name), out)

    v8.save, v8.source_data = save_, source_
    try:
        yield
    finally:
        v8.save, v8.source_data = real_save, real_source


@contextmanager
def v12_trend_rows() -> Iterator[None]:
    """v8's rows of the trend forest plot, named in the v12 terms, while the context lasts."""
    old = v8.trend_rows

    def rows(src) -> pd.DataFrame:
        dd = old(src)
        missing = set(SFIG6_ROWS) - set(dd["row"])
        if missing:
            raise ValueError(f"rows not found in v8's forest plot: {sorted(missing)}")
        dd["row"] = dd["row"].replace(SFIG6_ROWS)
        return dd

    v8.trend_rows = rows
    try:
        yield
    finally:
        v8.trend_rows = old


def place_axes(fig, ax, left: float, top: float, width: float, height: float) -> None:
    """Put an axes at millimeters from the figure's top-left corner."""
    w, h = fig.get_size_inches() / MM
    ax.set_position([left / w, 1 - (top + height) / h, width / w, height / h])


def place_text(fig, text, x: float, y: float) -> None:
    w, h = fig.get_size_inches() / MM
    text.set_position((x / w, 1 - y / h))


def place_key(fig, legend, x: float, y: float) -> None:
    w, h = fig.get_size_inches() / MM
    legend.set_bbox_to_anchor((x / w, 1 - y / h), transform=fig.transFigure)


def sfigure_7(src, usrc, out: Out, keep: bool = False):
    """The panels that left Fig. 1, drawn by v11's Fig. 1 code and moved: a, the largest-component
    share by period at four levels of nodes (v11's panel d), with a key for its symbols; b,
    institutions and ties by period, full period and equal-size samples (v11's panel b)."""
    with captured_source_data() as got:
        fig = v11.figure_1(src, usrc, out, keep=True)
    by_label = {a.get_label(): a for a in fig.axes}
    panel_a = [a.get_label() for a in fig.axes if not a.get_label().startswith("fig1")]
    if len(panel_a) != 2 or any(panel_a):
        raise ValueError("v11's Fig. 1: panel a is not two unlabeled axes")
    for ax in [a for a in fig.axes if not a.get_label().startswith("fig1")]:
        fig.delaxes(ax)
    remove_parts(
        fig,
        axes_labels=("fig1c_lcc", "fig1c_transitivity"),
        letters=("a", "c"),
        keys=("Observed, full period",),
    )
    (letter_a,) = [t for t in fig.texts if t.get_text() == "d"]
    (letter_b,) = [t for t in fig.texts if t.get_text() == "b"]
    (key_levels,) = [
        g for g in fig.legends if "Institutions" in [t.get_text() for t in g.get_texts()]
    ]
    (key_b,) = [g for g in fig.legends if "Full period" in [t.get_text() for t in g.get_texts()]]
    m = _single({int(v) for v in got["fig1b_institutions_ties"]["m"]}, "publications per sample")
    v8.reword(fig, sfig7_words(m))
    letter_a.set_text("a")
    fig.set_size_inches(fig.get_size_inches()[0], SFIG7_HEIGHT * MM)
    left = SFIG7_LEVELS_AXES[0]
    place_text(fig, letter_a, 2.0, 3.0)
    place_key(fig, key_levels, left, 3.6)
    encoding_key(fig, left, 8.4)
    place_axes(fig, by_label["fig1d_levels"], *SFIG7_LEVELS_AXES)
    place_text(fig, letter_b, 2.0, SFIG7_B_TOP)
    place_key(fig, key_b, left, SFIG7_B_TOP + 0.6)
    for label, box in zip(("fig1b_institutions", "fig1b_ties"), SFIG7_B_AXES, strict=True):
        place_axes(fig, by_label[label], *box)
    levels = got["fig1d_levels_lcc"].copy()
    levels["level_label"] = levels["level"].map(SFIG7_LEVEL_NAME).fillna(levels["level_label"])
    name = sfig_name("sfig7")
    source_data(levels, f"{name}a_largest_component_by_level", out)
    source_data(got["fig1b_institutions_ties"], f"{name}b_institutions_ties", out)
    check_figure_terms(fig, "sfig7")
    if keep:
        return fig
    save(fig, name, out)
    return None


def supplementary_figures(src, usrc, out: Out) -> None:
    """Supplementary Figs. 1-6 (v8's, in the v12 wording) and the new one."""
    with v12_supplementary_outputs():
        v8.supplementary_1_to_5(src, out)
        with v12_trend_rows():
            v8.sfigure_6(src, out)
    sfigure_7(src, usrc, out)


# ---------------------------------------------------------------------------------------------
# Tables 1-3 (CSV conventions of the build specification, section 2)
# ---------------------------------------------------------------------------------------------

BLOCK = "§ "  # a block row: this marker and the block's name in the first cell, the rest empty
SECOND_HEADER = "¶ "  # a second header row (Table 4 only; never in Tables 1-3)
PROTOCOL_YAML = ROOT / "config/protocol_v2_1.yaml"
# Table 1: the name each domain is shown under (the codebook's name in sentence case, with "and"
# for "&"), and each analysis group's. table1_configuration reads what the configuration says;
# table1_check stops the build when a code, a name or a group no longer matches these maps.
TABLE1_DOMAINS = {
    "V01": "Computing, AI and engineering",
    "V02": "Biomedical and health informatics",
    "V03": "Statistics and biostatistics",
    "V04": "Endocrinology, diabetes and metabolism",
    "V05": "Ophthalmology and vision",
    "V06": "Diabetes complications specialties",
    "V07": "Pediatrics and maternal health",
    "V08": "General and internal medicine, primary care",
    "V09": "Surgery, anesthesia and critical care",
    "V10": "Other medical specialties",
    "V11": "Diagnostic imaging and laboratory medicine",
    "V12": "Traditional and integrative medicine",
    "V13": "Nursing and diabetes education",
    "V14": "Nutrition and dietetics",
    "V15": "Exercise, rehabilitation and lifestyle",
    "V16": "Behavioral and mental health",
    "V17": "Pharmacy and pharmacology",
    "V18": "Public health, epidemiology and health services",
    "V19": "Clinical and translational research",
    "V20": "Basic and life sciences",
    "V21": "Industry",
    "V22": "Other fields",
    "V23": "Unit not specified",
}
TABLE1_GROUPS = {
    "A": "Technical and quantitative",
    "B": "Diabetes and complications specialties",
    "C": "Clinical medicine",
    "D": "Allied health and pharmacy",
    "E": "Population health and research methods",
    "F": "Life sciences",
    "G": "Industry",
    "H": "Other fields",
}
TABLE1_NOT_A_DOMAIN = "Not a domain"
TABLE1_COLUMNS = ["Analysis group", "Domains"]
TABLE2_BLOCK = {"institutions": "Institutions", UNITS: "Standardized units"}
TABLE2_NOUN = {"institutions": "institution", UNITS: "unit"}
TABLE2_CHANCE = "(expected by chance)"
TABLE3_ROWS = (  # (label, where the value comes from)
    ("Publications", "publications"),
    ("Institutions in the largest component, %", ("institutions", "lcc_share")),
    ("Partners per institution, mean", ("institutions", "mean_partners")),
    ("Standardized units in the largest component, %", (UNITS, "lcc_share")),
    ("Partners per unit, mean", (UNITS, "mean_partners")),
    ("Domains per publication, mean", "span"),
    ("Units per publication, mean", "n_units"),
)
A10_NETWORK = "a10_funding/network_by_stratum.csv"
A10_SAMPLES = "a10_funding/network_by_stratum_size_matched.csv"
A10_MEASURES = "a10_funding/stratum_measures.csv"
NO_VALUE = re.compile(r"^\s*(?:[-–—−]+|n/?a|nan|not computed)?\s*$", re.I)
# a hyphen standing for a minus sign (U+2212) or for the en dash of a range of numbers or years
HYPHEN = re.compile(r"(?:^|[\s(])-\d|\d-\d")


def check_table(df: pd.DataFrame, name: str) -> None:
    """The CSV conventions: a block row holds its marker and name and nothing else; every other
    cell holds a value (no empty cell, no dash for "not computed"); no cell or header carries a
    retired term, or a hyphen for a minus sign or for the en dash of a range; Tables 1-3 have no
    second header row."""
    if df.columns.duplicated().any() or any(not str(c).strip() for c in df.columns):
        raise ValueError(f"{name}: a column has no name of its own")
    for text in [*df.columns, *df.to_numpy().ravel()]:
        bad = retired_terms(str(text))
        if bad:
            raise ValueError(f"{name}: retired terms {bad} in {text!r}")
        if HYPHEN.search(str(text)):
            raise ValueError(f"{name}: a hyphen for a minus sign or an en dash in {text!r}")
    for _, row in df.iterrows():
        first, rest = str(row.iloc[0]), [str(v) for v in row.iloc[1:]]
        if first.startswith(SECOND_HEADER):
            raise ValueError(f"{name}: a second header row ({first!r}) in a table without one")
        if first.startswith(BLOCK):
            if any(rest) or not first[len(BLOCK) :].strip():
                raise ValueError(f"{name}: the block row {first!r} holds more than its name")
        elif any(NO_VALUE.match(v) for v in [first, *rest]):
            raise ValueError(f"{name}: the row {first!r} has an empty cell or a dash for a value")


def write_table(df: pd.DataFrame, name: str, out: Out) -> None:
    check_table(df, name)
    v8.write_table(df, name, out)


def display_name(name: str) -> str:
    """A codebook name as Table 1 shows it: sentence case, "and" for "&". A word written in
    capitals (AI) stays as it is."""
    words = name.replace("&", "and").split()
    rest = [w if w.strip(",").isupper() and len(w.strip(",")) > 1 else w.lower() for w in words[1:]]
    return " ".join([words[0], *rest])


def table1_configuration(src) -> dict:
    """What the configuration says about the domains: the codes (labeling protocol), each code's
    name (the codebook the protocol names), the analysis groups, the domains and the code that
    is not a domain (analysis protocol), and the groups' names (the codebook draft, with the
    standard name of group C, as in v8's Table 1)."""
    protocol = src.yaml(PROTOCOL_YAML)
    names = {}
    for line in src.text(ROOT / protocol["codebook"]["prompt_text"]).splitlines():
        m = re.match(r"^\| (V\d\d) \| ([^|]+?) \| (.+?) \|$", line)
        if m:
            names[m.group(1)] = m.group(2).strip()
    analysis = src.yaml(v7.ANALYSIS_YAML)
    group_names = dict(re.findall(r"\|\s*([A-H])\. ([^|]+?)\s*\|", src.text(v7.CODEBOOK_DRAFT)))
    group_names.update(v8.GROUP_NAME_STANDARD)
    return {
        "codes": [str(c) for c in protocol["codebook"]["codes"]],
        "names": names,
        "groups": {str(g): [str(c) for c in cs] for g, cs in analysis["groups"].items()},
        "domains": [str(c) for c in analysis["labels"]["domains"]],
        "not_a_domain": str(analysis["labels"]["not_domains"]["unit_not_specified"]),
        "group_names": group_names,
    }


def table1_check(cfg: dict) -> None:
    """Stop when the configuration no longer matches the display-name maps: another set or order
    of codes, a code whose codebook name does not give the name shown, another set of groups or
    group names, or groups that do not hold each domain once."""
    if cfg["codes"] != list(TABLE1_DOMAINS):
        raise ValueError(f"Table 1: the protocol's codes {cfg['codes']} are not the map's")
    for code, shown in TABLE1_DOMAINS.items():
        if code not in cfg["names"]:
            raise ValueError(f"Table 1: the codebook names no domain {code}")
        if display_name(cfg["names"][code]) != shown:
            raise ValueError(
                f"Table 1: {code} is {cfg['names'][code]!r} in the codebook, which is not the "
                f"name shown ({shown!r})"
            )
    if list(cfg["groups"]) != list(TABLE1_GROUPS):
        raise ValueError(f"Table 1: the analysis groups {list(cfg['groups'])} are not the map's")
    for g, shown in TABLE1_GROUPS.items():
        if cfg["group_names"].get(g) != shown:
            raise ValueError(
                f"Table 1: group {g} is {cfg['group_names'].get(g)!r} in the configuration, not "
                f"{shown!r}"
            )
    grouped = [c for cs in cfg["groups"].values() for c in cs]
    if grouped != cfg["domains"] or [*grouped, cfg["not_a_domain"]] != cfg["codes"]:
        raise ValueError("Table 1: the analysis groups do not hold each domain once, in order")


def table_1(src, out: Out) -> pd.DataFrame:
    """One row per analysis group with its domains in one cell ("code name", separated by
    semicolons), and a last row for the code that is not a domain."""
    cfg = table1_configuration(src)
    table1_check(cfg)

    def cell(codes: list[str]) -> str:
        return "; ".join(f"{c} {TABLE1_DOMAINS[c]}" for c in codes)

    rows = [
        {"Analysis group": f"{g}. {TABLE1_GROUPS[g]}", "Domains": cell(codes)}
        for g, codes in cfg["groups"].items()
    ]
    rows.append({"Analysis group": TABLE1_NOT_A_DOMAIN, "Domains": cell([cfg["not_a_domain"]])})
    df = pd.DataFrame(rows, columns=TABLE1_COLUMNS)
    write_table(df, "table1_domains", out)
    return df


def table_2(src, usrc, out: Out) -> pd.DataFrame:
    """Collaboration networks by period at the two levels: publications, then one block per
    level with nodes, ties, the median number of partners, and the largest-component share and
    clustering, each beside the value expected by chance (the null model's mean)."""
    frame = two_levels(src, usrc)
    cols = [v7.period_label(p) for p in PERIODS]

    def row(label: str, level: str, cell) -> dict:
        values = {
            c: cell(one_row(frame, level=level, window=p))
            for p, c in zip(PERIODS, cols, strict=True)
        }
        return {"Measure": label, **values}

    def beside(metric: str, fmt):
        return lambda r: f"{fmt(r[metric])} ({fmt(r[f'{metric}_null_mean'])})"

    rows = [row("Publications", LEVELS[0], lambda r: v7.count(r["n_publications"]))]
    for level in LEVELS:
        noun = TABLE2_NOUN[level]
        rows += [
            {"Measure": f"{BLOCK}{TABLE2_BLOCK[level]}", **{c: "" for c in cols}},
            row(TABLE2_BLOCK[level], level, lambda r: v7.count(r["n_nodes"])),
            row("Ties", level, lambda r: v7.count(r["n_edges"])),
            row(
                f"Partners per {noun}, median",
                level,
                lambda r: v8.median_text(r["median_partners"]),
            ),
            row(
                f"In the largest component, % {TABLE2_CHANCE}",
                level,
                beside("lcc_share", lambda v: v7.pct(v, 1)),
            ),
            row(
                f"Clustering {TABLE2_CHANCE}",
                level,
                beside("transitivity", lambda v: v7.num(v, 2)),
            ),
        ]
    df = pd.DataFrame(rows, columns=["Measure", *cols])
    write_table(df, "table2_networks", out)
    return df


def funding_samples(src, usrc) -> tuple[dict[tuple[str, str, str], float], int, int]:
    """The means of the equal-size samples per funding category, pooled 2016-2025, at both levels
    ((level, measure, category) -> mean), with the publications per sample and the number of
    samples, each one value over both levels."""
    files = {
        "institutions": src.csv(A10_SAMPLES),
        UNITS: usrc.csv(A10_SAMPLES),
    }
    means: dict[tuple[str, str, str], float] = {}
    m_seen, n_seen = set(), set()
    for level, sm in files.items():
        for metric in ("lcc_share", "mean_partners"):
            for stratum in STRATA:
                r = one_row(
                    sm,
                    family="pooled",
                    window="2016-2025",
                    variant="main",
                    stratum=stratum,
                    metric=metric,
                )
                means[(level, metric, stratum)] = float(r["mean"])
                m_seen.add(int(r["m"]))
                n_seen.add(int(r["n_repeats"]))
    return (
        means,
        _single(m_seen, "publications per equal-size sample (funding categories)"),
        _single(n_seen, "equal-size samples per funding category"),
    )


def table_3(src, usrc, out: Out) -> pd.DataFrame:
    """Collaboration by funding category, pooled 2016-2025: the values of v11's Table 5 in seven
    rows (the four network rows are means of the equal-size samples)."""
    net = src.csv(A10_NETWORK)
    meas = src.csv(A10_MEASURES)
    means, _, _ = funding_samples(src, usrc)
    pooled = {"family": "pooled", "window": "2016-2025"}
    rows = []
    for label, what in TABLE3_ROWS:
        row = {"Measure": label}
        for stratum in STRATA:
            if what == "publications":
                r = one_row(net, stratum=stratum, basis="full", variant="main", **pooled)
                cell = v7.count(r["n_publications_network_series"])
            elif isinstance(what, tuple):
                level, metric = what
                v = means[(level, metric, stratum)]
                cell = v7.pct(v, 1) if metric == "lcc_share" else v7.num(v, 1)
            else:
                r = one_row(meas, stratum=stratum, level="publication", measure=what, **pooled)
                cell = v7.num(r["mean"], 2)
            row[v8.STRATUM_HEAD[stratum]] = cell
        rows.append(row)
    df = pd.DataFrame(rows, columns=["Measure", *[v8.STRATUM_HEAD[s] for s in STRATA]])
    write_table(df, "table3_funding", out)
    return df


# ---------------------------------------------------------------------------------------------


def write_manifest(
    folder: Path,
    src,
    usrc,
    run_manifest: dict,
    unit_manifest: dict,
    outputs: list[str],
    extra: dict | None = None,
) -> Path:
    """Inputs (with sha256), both runs' labels and commits, and the outputs (with sha256); extra
    holds what a legend states that no table cell shows (sample sizes, the figures' numbers)."""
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
                **(extra or {}),
                "inputs": v11.merged_inputs(src, usrc),
                "outputs": files,
            },
            indent=2,
        )
        + "\n"
    )
    return path


def sample_facts(src, usrc) -> dict:
    """The sizes a legend states: publications per equal-size sample, samples and randomized
    networks (periods), and the same for the funding categories."""
    frame = two_levels(src, usrc)
    _, m_funding, n_funding = funding_samples(src, usrc)
    return {
        "periods": {
            "publications_per_equal_size_sample": int(frame["m"].iloc[0]),
            "equal_size_samples": int(frame["n_samples"].iloc[0]),
            "randomized_networks": int(frame["n_randomizations"].iloc[0]),
        },
        "funding_categories_2016_2025": {
            "publications_per_equal_size_sample": m_funding,
            "equal_size_samples": n_funding,
        },
    }


FIGURE_FILE = re.compile(r"^s?fig\d+\.(?:png|pdf)$")
SOURCE_FILE = re.compile(r"^s?fig\d+\w*\.csv$")


def leftover_files(out: Out, written: list[str]) -> list[Path]:
    """Figure files (fig<N> and sfig<N>, PNG and PDF) and source-data files in the figures folder
    that this build did not write: output of an earlier build under another name."""
    mine = {(ROOT / o if not Path(o).is_absolute() else Path(o)).resolve() for o in written}
    found = [p for p in sorted(out.figures.glob("*")) if FIGURE_FILE.match(p.name)]
    found += [
        p for p in sorted((out.figures / "source_data").glob("*")) if SOURCE_FILE.match(p.name)
    ]
    return [p for p in found if p.resolve() not in mine]


def draw_figures(run: Path, units_run: Path, manifests: tuple[dict, dict], out: Out) -> None:
    src, usrc = v8.sources(run), v11.unit_sources(units_run)
    figure_1(src, usrc, out)
    figure_2(src, usrc, out)
    figure_3(src, out)
    figure_4(src, out)
    supplementary_figures(src, usrc, out)
    out.figures.mkdir(parents=True, exist_ok=True)
    extra = {"supplementary_figure_numbers": SFIG_NUMBER, "samples": sample_facts(src, usrc)}
    write_manifest(out.figures, src, usrc, *manifests, out.outputs, extra)


def write_tables(run: Path, units_run: Path, manifests: tuple[dict, dict], out: Out) -> None:
    src, usrc = v8.sources(run), v11.unit_sources(units_run)
    table_1(src, out)
    table_2(src, usrc, out)
    table_3(src, usrc, out)
    write_manifest(
        out.tables, src, usrc, *manifests, out.outputs, {"samples": sample_facts(src, usrc)}
    )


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
    ap.add_argument(
        "--prune",
        action="store_true",
        help="remove figure and source-data files an earlier build left under another name",
    )
    args = ap.parse_args(argv)
    run, units_run = args.run.resolve(), args.units_run.resolve()
    run_manifest = json.loads((run / "MANIFEST.json").read_text())
    if run_manifest.get("label") != args.allow_label:
        raise SystemExit(f"run label is {run_manifest.get('label')!r}, not {args.allow_label!r}")
    manifests = (run_manifest, v11.check_unit_run(units_run, run_manifest))
    v8.setup_matplotlib()
    written: list[str] = []
    if not args.tables_only:
        figs = Out(args.out)
        draw_figures(run, units_run, manifests, figs)
        written += figs.outputs
        for path in leftover_files(figs, figs.outputs):
            if args.prune:
                path.unlink()
            print(f"{'removed' if args.prune else 'left by an earlier build'}: {v8.rel(path)}")
    if not args.figures_only:
        tabs = Out(args.out)
        write_tables(run, units_run, manifests, tabs)
        written += tabs.outputs
    for o in written:
        print(o)
    plt.close("all")
    return written


if __name__ == "__main__":
    main()
