#!/usr/bin/env python3
"""Manuscript v7: the main-text figures (Figs. 1-4), Supplementary Figs. 1-5 and the main-text
tables (Tables 1-5) from the final run.

Every plotted or tabulated value is read from the institution-level run (default
outputs_v2/analysis_v2_1/institutions_validated/, whose MANIFEST.json must carry the label
"validated"); nothing is recomputed except unit changes (shares to percentages, log odds to odds
ratios), formatting, sums of counts read from one file (checked against the totals another file
gives) and the position of an observed value against its null band. Supplementary Fig. 1 reads
the cohort step's outputs (outputs_v2/l1_cohort/manifest.json and reconciliation.csv, whose
sha256 must match the manifest). Table 1 and the domain names come from the frozen protocol files:
config/prompts/codebook_v2_1_prompt.md (codes, names, covers), config/analysis_v2_1.yaml (groups
A-H), config/crosswalk_v2_to_v1.yaml (v1 labels), docs/revision/codebook_v2_draft.md section 5
(group names), with the crosswalk branches the run applied read from
a11_sensitivity/s08_v1_crosswalk/branch_counts.csv. No network access.

Usage:
    python scripts/revision/make_figures_v7.py [--run DIR] [--allow-label LABEL]
        [--figures-only | --tables-only]
Writes:
    manuscript_v7/figures/fig{1-4}.png and sfig{1-5}.png (300 dpi) and .pdf,
    source_data/fig*_*.csv and sfig*_*.csv (the values behind each panel) and manifest.json
    (inputs with sha256, run label and commit, outputs);
    manuscript_v7/tables_main/table{1-5}_*.csv, si_table30_cohesion_null_full.csv (the long form
    of Table 3, set as Supplementary Table 30) and manifest.json.

Figures follow the legends in manuscript_v7/main_text.md (Display items) and
manuscript_v7/supplementary_information.md (Supplementary Figures): 180 mm wide, one page each,
laid out in millimeters; Arial, 6-8 pt (cell values 5-5.5 pt); panels labeled in npj style (bold
lowercase a, b, ... without parentheses); white background; no decorative effects.

One color system runs through all figures (palette constants below, checked with the dataviz
skill's validator): the Okabe-Ito hues for the six WHO regions, one fixed hue each for the eight
domain groups and the three funding categories, a one-hue ramp for each ordered scale
(partnership tiers, violet; paper size, blue). The main institution network and its estimates
are blue, the ROR-only network (s06) grey, null-model and reference bands light grey; filled
markers are size-matched estimates and open markers full-period values. Series are labeled
directly where they can be, and told apart by marker shape as well as color.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml
from matplotlib.colors import LinearSegmentedColormap, LogNorm
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle
from matplotlib.ticker import FuncFormatter, MultipleLocator

ROOT = Path(__file__).resolve().parents[2]
RUN_DEFAULT = ROOT / "outputs_v2/analysis_v2_1/institutions_validated"
FIG_DIR = ROOT / "manuscript_v7/figures"
TAB_DIR = ROOT / "manuscript_v7/tables_main"
CODEBOOK_PROMPT = ROOT / "config/prompts/codebook_v2_1_prompt.md"
ANALYSIS_YAML = ROOT / "config/analysis_v2_1.yaml"
CROSSWALK_YAML = ROOT / "config/crosswalk_v2_to_v1.yaml"
CODEBOOK_DRAFT = ROOT / "docs/revision/codebook_v2_draft.md"
COHORT_MANIFEST = ROOT / "outputs_v2/l1_cohort/manifest.json"
COHORT_RECONCILIATION = ROOT / "outputs_v2/l1_cohort/reconciliation.csv"

PERIODS = ["2016-2019", "2020-2021", "2022-2023", "2024-2024", "2025-2025"]
S01_WINDOWS = ["2019", "2020-2021", "2022-2023", "2024", "2025"]
TRANSITIONS = list(zip(PERIODS[:-1], PERIODS[1:], strict=True))
DOMAINS = [f"V{i:02d}" for i in range(1, 23)]
REGIONS = ["AMRO", "EURO", "WPRO", "SEARO", "EMRO", "AFRO"]
REGION_NAMES = {
    "AFRO": "African Region (AFRO)",
    "AMRO": "Region of the Americas (AMRO)",
    "EMRO": "Eastern Mediterranean Region (EMRO)",
    "EURO": "European Region (EURO)",
    "SEARO": "South-East Asia Region (SEARO)",
    "WPRO": "Western Pacific Region (WPRO)",
}
STRATA = ["US federal", "non-US or international", "no grant recorded in PubMed"]
STRATUM_NAMES = {
    "US federal": "US federal grant",
    "non-US or international": "Non-US or international",
    "no grant recorded in PubMed": "No grant recorded in PubMed",
}
TIERS = ["no partner", "1-2 partners", "3-9 partners", "10 or more partners"]
TIER_NAMES = {
    "no partner": "No partner",
    "1-2 partners": "1–2 partners",
    "3-9 partners": "3–9 partners",
    "10 or more partners": "10 or more partners",
}

# ---------------------------------------------------------------------------------------------
# Color system (validated with the dataviz skill's validate_palette.js on a white surface:
# the six region hues pass all pairs, with marker shape and direct labels as the secondary
# encoding the CVD warning band asks for; the eight group hues pass as adjacent pairs; the two
# ramps pass the ordinal checks; blue against the greys of s06 and of "no grant recorded"
# clears the normal-vision and CVD floors, the greys being neutral on purpose)
# ---------------------------------------------------------------------------------------------
OI_BLUE, OI_VERM, OI_GREEN, OI_PURPLE = "#0072B2", "#D55E00", "#009E73", "#CC79A7"
OI_ORANGE, OI_SKY = "#E69F00", "#56B4E9"
INK, INK2, MUTED = "#1a1a1a", "#4d4d4d", "#808080"
AXIS, GRID = "#333333", "#e3e3e3"
BAND, NULL_LINE = "#d9d9d9", "#6f6f6f"  # null-model and reference bands, null-model mean
PRE_WINDOW = "#c4c4c4"  # publication years before the primary window
ACCENT = OI_BLUE  # the main institution network and the main estimates
ACCENT_TINT = "#7fb3d9"  # bars of the primary window
S06_COLOR = "#8c8c8c"  # ROR institutions only (s06)
REGION_COLOR = {
    "AMRO": OI_BLUE,
    "EURO": OI_VERM,
    "WPRO": OI_GREEN,
    "SEARO": OI_PURPLE,
    "EMRO": OI_ORANGE,
    "AFRO": OI_SKY,
}
REGION_MARKER = {"AMRO": "o", "EURO": "s", "WPRO": "^", "SEARO": "D", "EMRO": "v", "AFRO": "P"}
GROUP_COLOR = {
    "A": OI_BLUE,
    "B": OI_VERM,
    "C": OI_GREEN,
    "D": OI_ORANGE,
    "E": OI_PURPLE,
    "F": OI_SKY,
    "G": "#6A51A3",
    "H": "#A0522D",
}
STRATUM_COLOR = {
    "US federal": OI_BLUE,
    "non-US or international": OI_VERM,
    "no grant recorded in PubMed": "#8c8c8c",
}
STRATUM_MARKER = {
    "US federal": "o",
    "non-US or international": "s",
    "no grant recorded in PubMed": "^",
}
TIER_COLOR = dict(zip(TIERS, ["#baa4e2", "#9372c8", "#6e49a3", "#482971"], strict=True))
TIER_MARKER = dict(zip(TIERS, ["o", "s", "^", "D"], strict=True))
SIZE_STRATA = ["3-4", "5-7", "8+"]
SIZE_NAMES = {"3-4": "3–4 units", "5-7": "5–7 units", "8+": "8 or more units"}
SIZE_COLOR = dict(zip(SIZE_STRATA, ["#73abda", "#1777b8", "#004678"], strict=True))
SIZE_MARKER = dict(zip(SIZE_STRATA, ["^", "s", "D"], strict=True))
RETENTION_COLOR, ENTRY_COLOR = OI_BLUE, OI_VERM
STRENGTH_COLOR, PARTNER_COLOR = GROUP_COLOR["C"], "#3d3d3d"
# observed-to-expected ratios: ColorBrewer RdBu (blue, fewer than expected; red, more)
OE_CMAP = LinearSegmentedColormap.from_list(
    "oe",
    ["#2166ac", "#4393c3", "#92c5de", "#d1e5f0", "#f7f7f7", "#fddbc7", "#f4a582", "#d6604d"]
    + ["#b2182b"],
)
INSIDE_BAND = "#e8e8e8"  # heat-map cells inside the reference band
SEQ_CMAP = "Blues"

MM = 1 / 25.4
WIDTH_MM = 180.0
EN = "–"
EM = "—"
MINUS = "−"
PANEL_LABEL = "{}"  # npj house style: bold lowercase letter, no parentheses
FS = 7.0  # axis labels, titles, keys
FS_TICK = 6.5
FS_SMALL = 6.0
FS_CELL = 5.5


# ---------------------------------------------------------------------------------------------
# Inputs, formatting
# ---------------------------------------------------------------------------------------------


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Sources:
    """Reads the run's files and records each one read (path and sha256) for the manifests."""

    def __init__(self, run: Path) -> None:
        self.run = run
        self.used: dict[str, str] = {}

    def _note(self, path: Path) -> None:
        self.used[str(path.relative_to(ROOT))] = sha256(path)

    def csv(self, rel: str) -> pd.DataFrame:
        path = self.run / rel
        self._note(path)
        return pd.read_csv(path)

    def json(self, rel: str) -> dict:
        path = self.run / rel
        self._note(path)
        return json.loads(path.read_text())

    def text(self, path: Path) -> str:
        self._note(path)
        return path.read_text()

    def yaml(self, path: Path) -> dict:
        self._note(path)
        return yaml.safe_load(path.read_text())

    def csv_at(self, path: Path) -> pd.DataFrame:
        """A CSV outside the run folder (the cohort step)."""
        self._note(path)
        return pd.read_csv(path)

    def json_at(self, path: Path) -> dict:
        """A JSON file outside the run folder (the cohort step)."""
        self._note(path)
        return json.loads(path.read_text())


def one(df: pd.DataFrame, **match: object) -> pd.Series:
    """The single row of df whose columns equal the given values."""
    mask = np.ones(len(df), dtype=bool)
    for col, val in match.items():
        mask &= (df[col] == val).to_numpy()
    rows = df[mask]
    if len(rows) != 1:
        raise ValueError(f"expected one row for {match}, found {len(rows)}")
    return rows.iloc[0]


def period_label(window: str) -> str:
    a, _, b = str(window).partition("-")
    return a if not b or a == b else f"{a}{EN}{b}"


def signed(text: str) -> str:
    return text.replace("-", MINUS)


def num(x: float, d: int) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return ""
    v = round(float(x), d)
    if v == 0:
        v = 0.0
    return signed(f"{v:,.{d}f}")


def count(x: float) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return ""
    return f"{int(round(float(x))):,}"


def pct(x: float, d: int = 1) -> str:
    return num(100 * float(x), d)


def rng(lo: float, hi: float, f) -> str:
    return f"{f(lo)}{EN}{f(hi)}"


def with_ci(est: str, lo: str, hi: str) -> str:
    return f"{est} ({lo}{EN}{hi})"


def position(obs: float, lo: float, hi: float) -> str:
    if obs < lo:
        return "below"
    if obs > hi:
        return "above"
    return "inside"


# ---------------------------------------------------------------------------------------------
# Figure helpers
# ---------------------------------------------------------------------------------------------


def style() -> None:
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
            "font.size": FS,
            "axes.titlesize": FS,
            "axes.labelsize": FS,
            "xtick.labelsize": FS_TICK,
            "ytick.labelsize": FS_TICK,
            "legend.fontsize": FS_TICK,
            "legend.frameon": False,
            "legend.handlelength": 1.5,
            "legend.handletextpad": 0.45,
            "legend.columnspacing": 1.4,
            "legend.borderaxespad": 0.0,
            "legend.borderpad": 0.0,
            "axes.linewidth": 0.6,
            "axes.edgecolor": AXIS,
            "axes.labelcolor": INK,
            "axes.labelpad": 3,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.titlepad": 3,
            "axes.titlelocation": "left",
            "text.color": INK,
            "xtick.color": AXIS,
            "ytick.color": AXIS,
            "xtick.labelcolor": INK,
            "ytick.labelcolor": INK,
            "xtick.major.width": 0.6,
            "ytick.major.width": 0.6,
            "xtick.minor.width": 0.4,
            "ytick.minor.width": 0.4,
            "xtick.major.size": 2.5,
            "ytick.major.size": 2.5,
            "xtick.minor.size": 1.5,
            "ytick.minor.size": 1.5,
            "xtick.major.pad": 2,
            "ytick.major.pad": 2,
            "lines.linewidth": 1.0,
            "lines.solid_capstyle": "round",
            "lines.solid_joinstyle": "round",
            "lines.markersize": 4,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
        }
    )


def new_figure(height_mm: float):
    return plt.figure(figsize=(WIDTH_MM * MM, height_mm * MM))


def axes_mm(fig, left: float, top: float, width: float, height: float, **kw):
    """Axes placed in millimeters from the figure's top-left corner."""
    w, h = fig.get_size_inches() / MM
    return fig.add_axes([left / w, 1 - (top + height) / h, width / w, height / h], **kw)


def text_mm(fig, x: float, y: float, s: str, **kw):
    """Figure text at x, y millimeters from the top-left corner."""
    w, h = fig.get_size_inches() / MM
    return fig.text(x / w, 1 - y / h, s, **kw)


def letter(fig, x: float, y: float, s: str) -> None:
    """A panel label, its top-left corner at x, y millimeters."""
    text_mm(fig, x, y, PANEL_LABEL.format(s), fontsize=8, fontweight="bold", ha="left", va="top")


def ygrid(ax) -> None:
    ax.grid(axis="y", color=GRID, linewidth=0.5, zorder=0)
    ax.set_axisbelow(True)


def xgrid(ax) -> None:
    ax.grid(axis="x", color=GRID, linewidth=0.5, zorder=0)
    ax.set_axisbelow(True)


def thousands(ax, axis: str = "y") -> None:
    fmt = FuncFormatter(lambda v, _: f"{int(v):,}")
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(fmt)


def period_axis(ax, x=None, labels=None, two_line: bool = False) -> None:
    x = np.arange(len(PERIODS)) if x is None else np.asarray(x)
    labels = labels or [period_label(p) for p in PERIODS]
    if two_line:
        labels = [lab.replace(EN, f"{EN}\n", 1) for lab in labels]
    ax.set_xticks(x)
    ax.set_xticklabels(labels, linespacing=1.0)
    ax.set_xlim(x[0] - 0.5, x[-1] + 0.5)
    ax.tick_params(axis="x", length=0, pad=3)


def errbar(ax, x, mean, lo, hi, color, marker="o", filled=True, ms=4.2, lw=0.8, z=3.0, **kw):
    """Mean with an interval: a thin line without caps, the marker ringed in white when filled."""
    x, mean, lo, hi = (np.asarray(v, dtype=float) for v in (x, mean, lo, hi))
    ax.vlines(x, lo, hi, color=color, lw=lw, zorder=z)
    return ax.plot(
        x,
        mean,
        ls="none",
        marker=marker,
        ms=ms,
        mfc=color if filled else "white",
        mec="white" if filled else color,
        mew=0.5 if filled else 0.9,
        zorder=z + 0.1,
        **kw,
    )


def point(ax, x, y, color, marker="o", filled=True, ms=4.2, z=3.2, **kw):
    x, y = np.atleast_1d(x), np.atleast_1d(y)
    return ax.plot(
        x,
        y,
        ls="none",
        marker=marker,
        ms=ms,
        mfc=color if filled else "white",
        mec="white" if filled else color,
        mew=0.5 if filled else 0.9,
        zorder=z,
        **kw,
    )


def key(kind: str, color: str = INK, marker: str = "o", label: str = "", **kw):
    """A legend handle: 'point' (filled), 'open', 'interval' (filled with a line), 'line',
    'dash', 'band' or 'tick'."""
    if kind == "band":
        return Patch(facecolor=color, edgecolor="none", label=label)
    if kind == "line":
        return Line2D([], [], color=color, lw=kw.get("lw", 1.0), label=label)
    if kind == "dash":
        return Line2D([], [], color=color, lw=1.0, ls=(0, (3, 1.5)), label=label)
    if kind == "tick":
        return Line2D([], [], color=color, lw=1.0, label=label)
    filled = kind != "open"
    return Line2D(
        [],
        [],
        ls="-" if kind == "interval" else "none",
        lw=0.8,
        color=color,
        marker=marker,
        ms=4.2,
        mfc=color if filled else "white",
        mec="white" if filled else color,
        mew=0.5 if filled else 0.9,
        label=label,
    )


def key_row(fig, x: float, y: float, handles, ncol: int | None = None, **kw):
    """A frameless legend whose top-left corner sits at x, y millimeters."""
    w, h = fig.get_size_inches() / MM
    return fig.legend(
        handles=handles,
        loc="upper left",
        bbox_to_anchor=(x / w, 1 - y / h),
        ncol=ncol or len(handles),
        fontsize=kw.pop("fontsize", FS_TICK),
        handler_map=kw.pop("handler_map", None),
        **kw,
    )


def end_labels(
    ax, items, x, x_line=None, dx_pt: float = 2.0, gap_pt: float = 7.5, fontsize=FS_TICK
) -> None:
    """Direct labels at the right end of lines. items: (y, text, color) in data coordinates;
    labels start dx_pt right of x, the lines end at x_line (default x). Labels keep at least
    gap_pt between them; a label moved off its line gets a leader in the line's color from the
    line's end. Text stays in ink."""
    fig = ax.figure
    to_px = ax.transData.transform
    px_per_pt = fig.dpi / 72
    rows = sorted(
        ((to_px((x, y))[1], y, t, c) for y, t, c in items if np.isfinite(y)), key=lambda r: r[0]
    )
    if not rows:
        return
    want = [r[0] for r in rows]
    gap = gap_pt * px_per_pt
    # clusters of colliding labels, each centered on the mean of its members' wanted positions
    clusters = [[i] for i in range(len(want))]

    def placed(c: list[int]) -> list[float]:
        mid = float(np.mean([want[i] for i in c]))
        return [mid + gap * (k - (len(c) - 1) / 2) for k in range(len(c))]

    merged = True
    while merged:
        merged = False
        for k in range(len(clusters) - 1):
            if placed(clusters[k])[-1] + gap > placed(clusters[k + 1])[0] + 1e-9:
                clusters[k] = clusters[k] + clusters.pop(k + 1)
                merged = True
                break
    pos = [y for c in clusters for y in placed(c)]
    x_line = x if x_line is None else x_line
    for (py, y, t, c), p in zip(rows, pos, strict=True):
        dy = (p - py) / px_per_pt
        dx = (to_px((x, y))[0] - to_px((x_line, y))[0]) / px_per_pt + dx_pt
        moved = abs(dy) > 1.5
        ax.annotate(
            t,
            xy=(x_line, y),
            xytext=(dx, dy),
            textcoords="offset points",
            ha="left",
            va="center",
            fontsize=fontsize,
            color=INK,
            annotation_clip=False,
            arrowprops=(
                {"arrowstyle": "-", "color": c, "lw": 0.6, "shrinkA": 3.5, "shrinkB": 1.0}
                if moved
                else None
            ),
        )


def save(fig, name: str, outputs: list[str]) -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        path = FIG_DIR / f"{name}.{ext}"
        fig.savefig(path, dpi=300)
        outputs.append(str(path.relative_to(ROOT)))
    plt.close(fig)


def source_data(df: pd.DataFrame, name: str, outputs: list[str]) -> None:
    out = FIG_DIR / "source_data"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{name}.csv"
    df.to_csv(path, index=False)
    outputs.append(str(path.relative_to(ROOT)))


def sub_row(sub: pd.DataFrame, family: str, variant: str, window: str, metric: str) -> pd.Series:
    return one(sub, family=family, variant=variant, window=window, metric=metric)


def group_bounds(groups: dict) -> tuple[dict, list[int]]:
    order = {c: k for k, c in enumerate(DOMAINS)}
    return order, sorted({order[codes[-1]] for codes in groups.values()})[:-1]


def oe_heatmap(ax, p: pd.DataFrame, groups: dict, line_w: float = 0.8):
    """Lower-triangle heat map of observed/expected domain pairs (rows V02-V22, columns
    V01-V21). Cells outside the reference 2.5th-97.5th percentiles take the ratio's color on a
    log scale clipped at 0.25 and 4 (a ratio of 0 takes the darkest blue); cells inside the band
    are light grey; cells with no expected pairs mid grey. White lines separate the groups.
    Returns the image, the outside-band (i, j) cells and the undefined cells."""
    rows_codes, cols_codes = DOMAINS[1:], DOMAINS[:-1]
    mat = np.full((len(rows_codes), len(cols_codes)), np.nan)
    inside = np.zeros_like(mat, dtype=bool)
    undefined = np.zeros_like(mat, dtype=bool)
    outside = []
    for _, r in p.iterrows():
        a, b = sorted([r["domain_a"], r["domain_b"]])
        i, j = rows_codes.index(b), cols_codes.index(a)
        if not np.isfinite(r["oe"]) or r["expected"] == 0:
            undefined[i, j] = True
        else:
            mat[i, j] = math.log2(r["oe"]) if r["oe"] > 0 else -10.0
        if r["observed"] < r["perm_p025"] or r["observed"] > r["perm_p975"]:
            outside.append((i, j))
        elif not undefined[i, j]:
            inside[i, j] = True
    shown = np.where(inside, np.nan, mat)
    cmap = OE_CMAP.copy()
    cmap.set_bad((1, 1, 1, 0))
    im = ax.imshow(shown, cmap=cmap, vmin=-2, vmax=2, interpolation="nearest", aspect="equal")
    for i, j in zip(*np.nonzero(inside), strict=True):
        ax.add_patch(Rectangle((j - 0.5, i - 0.5), 1, 1, facecolor=INSIDE_BAND, lw=0, zorder=1))
    for i, j in zip(*np.nonzero(undefined), strict=True):
        ax.add_patch(Rectangle((j - 0.5, i - 0.5), 1, 1, facecolor="#a6a6a6", lw=0, zorder=1))
    n = len(rows_codes)
    for k in range(n + 1):  # a thin white gap between all cells
        ax.plot([k - 0.5, k - 0.5], [k - 1.5, n - 0.5], color="white", lw=line_w * 0.35, zorder=2)
        ax.plot([-0.5, k - 0.5], [k - 0.5, k - 0.5], color="white", lw=line_w * 0.35, zorder=2)
    _, bounds = group_bounds(groups)
    for b in bounds:  # group boundaries: after code index b
        ax.plot([b + 0.5, b + 0.5], [b - 0.5, n - 0.5], color="white", lw=line_w * 1.6, zorder=3)
        ax.plot([-0.5, b + 0.5], [b - 0.5, b - 0.5], color="white", lw=line_w * 1.6, zorder=3)
    for side in ("left", "bottom", "top", "right"):
        ax.spines[side].set_visible(False)
    ax.set_xlim(-0.5, n - 0.5)
    ax.set_ylim(n - 0.5, -0.5)
    return im, outside, undefined


def group_strips(
    ax,
    groups: dict,
    x_axis: bool = True,
    y_axis: bool = True,
    off: float = 0.25,
    thick: float = 0.4,
    letter_off: float | None = 1.2,
    fs=FS_SMALL,
    merge_singles: bool = False,
    x_letters: bool = True,
) -> None:
    """Colored strips naming the analysis groups along the left (rows V02-V22) and bottom
    (columns V01-V21) of a domain-pair heat map, off cells from the matrix and thick cells wide,
    with the group letters letter_off cells out. With merge_singles, a run of one-code groups
    (F, G, H) shares one letter label."""
    order = {c: k for k, c in enumerate(DOMAINS)}
    n = len(DOMAINS) - 1

    def label_runs(keep) -> list[list]:
        runs: list[list] = []
        for g, codes in groups.items():
            lo, hi = order[codes[0]], order[codes[-1]]
            if not keep(lo, hi):
                continue
            if merge_singles and lo == hi and runs and runs[-1][3] and runs[-1][2] == lo - 1:
                runs[-1][0] = f"{runs[-1][0].split(EN)[0]}{EN}{g}"
                runs[-1][2] = hi
            else:
                runs.append([g, lo, hi, lo == hi])
        return runs

    for g, codes in groups.items():
        lo, hi = order[codes[0]], order[codes[-1]]
        if y_axis and hi >= 1:
            ylo, yhi = max(lo - 1, 0) - 0.5, hi - 1 + 0.5
            ax.add_patch(
                Rectangle(
                    (-0.5 - off - thick, ylo + 0.08),
                    thick,
                    yhi - ylo - 0.16,
                    facecolor=GROUP_COLOR[g],
                    lw=0,
                    clip_on=False,
                )
            )
        if x_axis and lo <= n - 1:
            xlo, xhi = lo - 0.5, min(hi, n - 1) + 0.5
            ax.add_patch(
                Rectangle(
                    (xlo + 0.08, n - 0.5 + off),
                    xhi - xlo - 0.16,
                    thick,
                    facecolor=GROUP_COLOR[g],
                    lw=0,
                    clip_on=False,
                )
            )
    if y_axis and letter_off is not None:
        for g, lo, hi, _ in label_runs(lambda lo, hi: hi >= 1):
            ylo, yhi = max(lo - 1, 0) - 0.5, hi - 1 + 0.5
            ax.text(
                -0.5 - letter_off,
                (ylo + yhi) / 2,
                g,
                ha="right",
                va="center",
                fontsize=fs,
                fontweight="bold",
                color=INK,
                clip_on=False,
            )
    if x_axis and x_letters and letter_off is not None:
        for g, lo, hi, _ in label_runs(lambda lo, hi: lo <= n - 1):
            xlo, xhi = lo - 0.5, min(hi, n - 1) + 0.5
            ax.text(
                (xlo + xhi) / 2,
                n - 0.5 + letter_off,
                g,
                ha="center",
                va="top",
                fontsize=fs,
                fontweight="bold",
                color=INK,
                clip_on=False,
            )


def oe_colorbar(fig, cax, im, title: str = "Observed/expected") -> None:
    cb = fig.colorbar(im, cax=cax, orientation="horizontal", extend="both", extendfrac=0.06)
    ticks = [0.25, 0.5, 1, 2, 4]
    cb.set_ticks([math.log2(t) for t in ticks])
    cb.set_ticklabels(["0.25", "0.5", "1", "2", "4"])
    cb.ax.tick_params(labelsize=FS_SMALL, length=2, width=0.5, pad=1.5)
    cb.outline.set_linewidth(0.4)
    cax.set_title(title, fontsize=FS_SMALL, pad=2.5, loc="center")


# ---------------------------------------------------------------------------------------------
# Fig. 1 | Growth and network cohesion
# ---------------------------------------------------------------------------------------------


def figure_1(src: Sources, outputs: list[str]) -> None:
    ann = src.csv("a1_a2_counts/annual_counts.csv")
    cov = src.csv("a1_a2_counts/affiliation_coverage_by_year.csv")
    net = src.csv("a3_network/network_by_window.csv")
    null = src.csv("a4_null/null_by_window.csv")
    sub = src.csv("a2_structure/subsample_summary.csv")
    win = src.csv("a2_structure/windows.csv")
    m = int(
        one(win[win["stratum"].isna()], family="period", variant="main", window=PERIODS[0])["m"]
    )
    fig = new_figure(163)

    # a: annual output, both series, with the share of records listing more than one affiliation
    # in a strip below (one y scale per axes, so no right axis)
    d = ann.merge(cov, on="year", how="left")
    if not (d["publications"] == d["publication_series"]).all():
        raise ValueError("affiliation coverage is not over the publication series")
    first_year = int(d["year"].min())
    early = d["year"] < 2016
    ax = axes_mm(fig, 17, 6, 158, 45)
    ax.bar(
        d.loc[early, "year"],
        d.loc[early, "publication_series"],
        width=0.74,
        color=PRE_WINDOW,
        lw=0,
        zorder=2,
    )
    ax.bar(
        d.loc[~early, "year"],
        d.loc[~early, "publication_series"],
        width=0.74,
        color=ACCENT_TINT,
        lw=0,
        zorder=2,
    )
    ax.plot(d["year"], d["network_series"], color=INK, lw=0.8, marker="o", ms=1.7, mew=0, zorder=4)
    for yr in (2016, int(d["year"].max())):
        v = int(one(d, year=yr)["publication_series"])
        ax.annotate(
            f"{v:,}",
            xy=(yr, v),
            xytext=(0, 2.5),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=FS_SMALL,
            color=INK2,
        )
    ax.set_xlim(first_year - 0.7, 2025.7)
    ax.set_xticks(range(1990, 2026, 5))
    ax.xaxis.set_minor_locator(MultipleLocator(1))
    ax.tick_params(axis="x", which="both", labelbottom=False)
    ax.set_ylim(0, 4000)
    ax.yaxis.set_major_locator(MultipleLocator(1000))
    thousands(ax)
    ygrid(ax)
    ax.set_ylabel("Publications")
    ax.legend(
        handles=[
            key(
                "band",
                PRE_WINDOW,
                label=f"Publication series, {first_year}{EN}2015 (annual output only)",
            ),
            key("band", ACCENT_TINT, label="Publication series, 2016–2025 (primary window)"),
            Line2D([], [], color=INK, lw=0.8, marker="o", ms=1.7, mew=0, label="Network series"),
        ],
        loc="upper left",
        bbox_to_anchor=(0.01, 0.97),
        labelspacing=0.45,
    )
    letter(fig, 2, 3, "a")
    axs = axes_mm(fig, 17, 54, 158, 13, sharex=ax)
    axs.plot(
        d["year"], 100 * d["share_multi"], color=INK, lw=0.8, marker="o", ms=1.7, mew=0, zorder=3
    )
    axs.set_ylim(0, 100)
    axs.set_yticks([0, 50, 100])
    ygrid(axs)
    axs.tick_params(axis="x", which="both", labelbottom=True)
    axs.text(
        first_year,
        96,
        "Records listing more than one affiliation (%)",
        ha="left",
        va="top",
        fontsize=FS_SMALL,
        color=INK,
    )
    source_data(
        d[
            [
                "year",
                "window",
                "publication_series",
                "network_series",
                "publications",
                "n_multi",
                "share_multi",
            ]
        ],
        "fig1a_annual_output",
        outputs,
    )

    # b: institutions and distinct ties by period, full window and size-matched, main and s06
    x = np.arange(len(PERIODS))
    rows = []
    letter(fig, 2, 75, "b")
    key_row(
        fig,
        17,
        75.6,
        [
            key("band", ACCENT, label="All institutions"),
            key("band", S06_COLOR, label="ROR institutions only (s06)"),
            key("open", INK, label="Full period"),
            key("interval", INK, label=f"Size-matched mean (m = {m:,}), 2.5th–97.5th percentiles"),
        ],
    )
    axes_b = [axes_mm(fig, 17, 81.5, 70, 29), axes_mm(fig, 105, 81.5, 70, 29)]
    for ax, (metric, ylab) in zip(
        axes_b, [("n_institutions", "Institutions"), ("n_edges", "Distinct ties")], strict=True
    ):
        for variant, color, z in (("main", ACCENT, 4.0), ("s06_ror_only", S06_COLOR, 3.0)):
            full = [one(net, family="period", variant=variant, window=p)[metric] for p in PERIODS]
            sm = [sub_row(sub, "period", variant, p, metric) for p in PERIODS]
            means = [s["mean"] for s in sm]
            ax.plot(x + 0.15, means, color=color, lw=0.7, zorder=z - 1)
            errbar(
                ax, x + 0.15, means, [s["p2_5"] for s in sm], [s["p97_5"] for s in sm], color, z=z
            )
            point(ax, x - 0.15, full, color, filled=False, z=z)
            for p, f, s in zip(PERIODS, full, sm, strict=True):
                rows.append(
                    {
                        "metric": metric,
                        "variant": variant,
                        "window": p,
                        "full": f,
                        "size_matched_mean": s["mean"],
                        "size_matched_p2_5": s["p2_5"],
                        "size_matched_p97_5": s["p97_5"],
                        "m": s["m"],
                    }
                )
        period_axis(ax)
        ax.set_ylim(bottom=0)
        ax.set_ylabel(ylab)
        thousands(ax)
        ygrid(ax)
    source_data(pd.DataFrame(rows), "fig1b_institutions_ties", outputs)

    # c: largest-component share and transitivity against the null band, with size-matched values
    rows = []
    letter(fig, 2, 119, "c")
    key_row(
        fig,
        17,
        119.6,
        [
            key("open", ACCENT, label="Observed, full period"),
            key("band", BAND, label="Null model, 2.5th–97.5th percentiles"),
            key("tick", NULL_LINE, label="Null-model mean"),
            key("interval", ACCENT, label="Size-matched mean, 2.5th–97.5th percentiles"),
        ],
    )
    axes_c = [axes_mm(fig, 17, 125.5, 70, 29), axes_mm(fig, 105, 125.5, 70, 29)]
    for ax, (metric, ylab, scale) in zip(
        axes_c,
        [
            ("lcc_share", "Largest-component share (%)", 100.0),
            ("transitivity", "Transitivity", 1.0),
        ],
        strict=True,
    ):
        sm_means = []
        for i, p in enumerate(PERIODS):
            nr = one(
                null, family="period", variant="main", null_rows="all", window=p, metric=metric
            )
            obs = one(net, family="period", variant="main", window=p)[metric]
            s = sub_row(sub, "period", "main", p, metric)
            ax.bar(
                i - 0.15,
                scale * (nr["band_hi"] - nr["band_lo"]),
                bottom=scale * nr["band_lo"],
                width=0.24,
                color=BAND,
                lw=0,
                zorder=1,
            )
            ax.hlines(
                scale * nr["null_mean"], i - 0.27, i - 0.03, color=NULL_LINE, lw=0.8, zorder=1.5
            )
            point(ax, i - 0.15, scale * obs, ACCENT, filled=False, z=4)
            errbar(
                ax,
                [i + 0.15],
                [scale * s["mean"]],
                [scale * s["p2_5"]],
                [scale * s["p97_5"]],
                ACCENT,
                z=4,
            )
            sm_means.append(scale * s["mean"])
            rows.append(
                {
                    "metric": metric,
                    "window": p,
                    "observed": obs,
                    "null_mean": nr["null_mean"],
                    "null_band_lo": nr["band_lo"],
                    "null_band_hi": nr["band_hi"],
                    "position": position(obs, nr["band_lo"], nr["band_hi"]),
                    "size_matched_mean": s["mean"],
                    "size_matched_p2_5": s["p2_5"],
                    "size_matched_p97_5": s["p97_5"],
                    "m": s["m"],
                }
            )
        ax.plot(np.arange(len(PERIODS)) + 0.15, sm_means, color=ACCENT, lw=0.7, zorder=3)
        period_axis(ax)
        ax.set_ylabel(ylab)
        ygrid(ax)
    axes_c[0].set_ylim(70, 95)
    axes_c[0].yaxis.set_major_locator(MultipleLocator(5))
    axes_c[1].set_ylim(0.2, 0.8)
    axes_c[1].yaxis.set_major_locator(MultipleLocator(0.1))
    source_data(pd.DataFrame(rows), "fig1c_cohesion_null", outputs)
    save(fig, "fig1", outputs)


# ---------------------------------------------------------------------------------------------
# Fig. 2 | Participation and retention
# ---------------------------------------------------------------------------------------------


def figure_2(src: Sources, outputs: list[str]) -> None:
    tiers = src.csv("a7_participation/tiers_by_window.csv")
    ret = src.csv("a7_participation/retention.csv")
    fig = new_figure(71)
    x = np.arange(len(PERIODS))

    # a: tier shares, size-matched, with 2.5th-97.5th percentiles (an ordered scale, so one
    # violet ramp, light for no partner to dark for 10 or more)
    ax = axes_mm(fig, 15, 13, 70, 50)
    rows, ends = [], []
    for tier in TIERS:
        color, marker = TIER_COLOR[tier], TIER_MARKER[tier]
        t = [
            one(tiers, family="period", variant="main", basis="size_matched", window=p, tier=tier)
            for p in PERIODS
        ]
        mean = [100 * r["share"] for r in t]
        ax.plot(x, mean, color=color, lw=1.0, zorder=2)
        errbar(
            ax, x, mean, [100 * r["p2_5"] for r in t], [100 * r["p97_5"] for r in t], color, marker
        )
        ends.append((mean[-1], TIER_NAMES[tier], color))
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
    period_axis(ax)
    ax.set_ylim(0, 55)
    ax.yaxis.set_major_locator(MultipleLocator(10))
    ax.set_ylabel("Share of institutions (%)")
    ax.set_title("Partner tiers, size-matched (2.5th–97.5th percentiles)", fontsize=FS)
    ygrid(ax)
    ax.set_xlim(right=x[-1] + 0.3)
    end_labels(ax, ends, x[-1] + 0.3, x_line=x[-1])
    letter(fig, 2, 3, "a")
    source_data(pd.DataFrame(rows), "fig2a_tiers", outputs)

    # b: retention and entry between consecutive periods, size-matched with full-period values
    ax = axes_mm(fig, 122, 13, 56, 50)
    xt = np.arange(len(TRANSITIONS))
    rows, ends = [], []
    for measure, color, marker in (
        ("retention", RETENTION_COLOR, "o"),
        ("entry", ENTRY_COLOR, "s"),
    ):
        sm = [
            one(
                ret,
                family="period",
                variant="main",
                basis="size_matched",
                window_from=a,
                window_to=b,
            )
            for a, b in TRANSITIONS
        ]
        full = [
            one(ret, family="period", variant="main", basis="full", window_from=a, window_to=b)
            for a, b in TRANSITIONS
        ]
        means = [100 * r[measure] for r in sm]
        ax.plot(xt - 0.12, means, color=color, lw=1.0, zorder=2)
        errbar(
            ax,
            xt - 0.12,
            means,
            [100 * r[f"{measure}_p2_5"] for r in sm],
            [100 * r[f"{measure}_p97_5"] for r in sm],
            color,
            marker,
        )
        point(ax, xt + 0.14, [100 * r[measure] for r in full], color, marker, filled=False)
        ends.append((means[0], measure.capitalize(), color))
        for (a, b), s, f in zip(TRANSITIONS, sm, full, strict=True):
            rows.append(
                {
                    "measure": measure,
                    "window_from": a,
                    "window_to": b,
                    "size_matched": s[measure],
                    "size_matched_p2_5": s[f"{measure}_p2_5"],
                    "size_matched_p97_5": s[f"{measure}_p97_5"],
                    "m": s["m"],
                    "full": f[measure],
                }
            )
    ax.set_xticks(xt)
    ax.set_xticklabels(
        [f"{period_label(a)}\nto {period_label(b)}" for a, b in TRANSITIONS], linespacing=1.1
    )
    ax.tick_params(axis="x", length=0, pad=3, labelsize=FS_SMALL)
    ax.set_xlim(-0.5, len(TRANSITIONS) - 0.5)
    ax.set_ylim(25, 75)
    ax.yaxis.set_major_locator(MultipleLocator(10))
    ax.set_ylabel("Share of institutions (%)")
    ygrid(ax)
    for (y, name, _), above in zip(ends, (False, True), strict=True):  # direct labels
        ax.annotate(
            name,
            xy=(-0.12, y),
            xytext=(0, 6 if above else -6),
            textcoords="offset points",
            ha="center",
            va="bottom" if above else "top",
            fontsize=FS_TICK,
            color=INK,
        )
    key_row(
        fig,
        122,
        3.2,
        [
            key("interval", INK, label="Size-matched, paired draws (2.5th–97.5th percentiles)"),
            key("open", INK, label="Full periods"),
        ],
        ncol=1,
        fontsize=FS_SMALL,
        labelspacing=0.3,
    )
    letter(fig, 107, 3, "b")
    source_data(pd.DataFrame(rows), "fig2b_retention_entry", outputs)
    save(fig, "fig2", outputs)


# ---------------------------------------------------------------------------------------------
# Fig. 3 | Interdisciplinarity and domain mixing
# ---------------------------------------------------------------------------------------------


def year_axis(ax) -> None:
    ax.set_xlim(2015.4, 2025.6)
    ax.set_xticks([2016, 2019, 2022, 2025])
    ax.xaxis.set_minor_locator(MultipleLocator(1))


def figure_3(src: Sources, outputs: list[str]) -> None:
    span = src.csv("a5_span/span_by_year.csv")
    std = src.csv("a6_size/standardized_by_year.csv")
    strata = src.csv("a6_size_units_only/strata_share_by_year.csv")
    oe = src.csv("a5_mixing_reference/paper_level/pair_oe_by_window.csv")
    hub_paper = src.csv("a5_hub/group_C/paper_level/hub_by_window.csv")
    hub_block = src.csv("a5_hub/group_C/block_reference/hub_by_window.csv")
    trend_main = src.json("a6_size/trend.json")
    trend_units = src.json("a6_size_units_only/trend.json")
    sens = pd.concat(
        [src.csv("a11_sensitivity/summary.csv"), src.csv("a11_sensitivity/summary_deferred.csv")]
    )
    groups = src.yaml(ANALYSIS_YAML)["groups"]
    fig = new_figure(207)
    ylab_span = "Publications spanning ≥3 domains (%)"

    # a: share spanning three or more domains, crude, standardized and within paper-size strata
    ax = axes_mm(fig, 17, 10, 72, 37)
    sp = span[span["year"] != "2016-2025"].copy()
    sp["year"] = sp["year"].astype(int)
    years = sp["year"].to_numpy()
    crude = 100 * sp["share_span_ge_3"]
    ax.plot(years - 0.14, crude, color=INK2, lw=0.8, zorder=2)
    errbar(
        ax,
        years - 0.14,
        crude,
        100 * sp["span_ge_3_lo"],
        100 * sp["span_ge_3_hi"],
        INK2,
        filled=False,
        ms=3.8,
    )
    stdv = 100 * std["standardized_span_ge_3"]
    ax.plot(std["year"] + 0.14, stdv, color=ACCENT, lw=1.0, zorder=3)
    errbar(ax, std["year"] + 0.14, stdv, 100 * std["boot_lo"], 100 * std["boot_hi"], ACCENT, z=4)
    year_axis(ax)
    ax.set_ylim(35, 60)
    ax.yaxis.set_major_locator(MultipleLocator(5))
    ax.set_ylabel(ylab_span)
    ax.set_title("All eligible publications")
    ygrid(ax)
    ax.legend(
        handles=[
            key("open", INK2, label="Crude (Wilson 95% CI)"),
            key(
                "interval",
                ACCENT,
                label="Standardized for paper size and institutions (bootstrap 95% CI)",
            ),
        ],
        loc="lower left",
        bbox_to_anchor=(0.02, 0.02),
        fontsize=FS_SMALL,
        labelspacing=0.35,
    )
    letter(fig, 2, 3, "a")
    rows_a = [
        {
            "series": "crude",
            "year": int(r["year"]),
            "share": r["share_span_ge_3"],
            "lo": r["span_ge_3_lo"],
            "hi": r["span_ge_3_hi"],
            "interval": "Wilson 95%",
            "n_eligible": r["n_eligible"],
        }
        for _, r in sp.iterrows()
    ] + [
        {
            "series": "standardized (paper size and institutions)",
            "year": int(r["year"]),
            "share": r["standardized_span_ge_3"],
            "lo": r["boot_lo"],
            "hi": r["boot_hi"],
            "interval": "bootstrap 95%",
            "n_eligible": r["n_eligible"],
        }
        for _, r in std.iterrows()
    ]
    ax = axes_mm(fig, 107, 10, 50, 37)
    ends = []
    for stratum in SIZE_STRATA:
        color, marker = SIZE_COLOR[stratum], SIZE_MARKER[stratum]
        s = strata[(strata["stratum"] == stratum) & (strata["year"] != "2016-2025")]
        yr = s["year"].astype(int).to_numpy()
        share = 100 * s["share_span_ge_3"]
        ax.plot(yr, share, color=color, lw=1.0, zorder=2)
        errbar(
            ax, yr, share, 100 * s["span_ge_3_lo"], 100 * s["span_ge_3_hi"], color, marker, ms=3.8
        )
        ends.append((float(share.iloc[-1]), SIZE_NAMES[stratum], color))
        rows_a += [
            {
                "series": f"stratum {stratum} units",
                "year": int(r["year"]),
                "share": r["share_span_ge_3"],
                "lo": r["span_ge_3_lo"],
                "hi": r["span_ge_3_hi"],
                "interval": "Wilson 95%",
                "n_eligible": r["n_eligible"],
            }
            for _, r in s.iterrows()
        ]
    year_axis(ax)
    ax.set_ylim(30, 100)
    ax.yaxis.set_major_locator(MultipleLocator(10))
    ax.set_ylabel(ylab_span)
    ax.set_title("Within paper-size strata (crude, Wilson 95% CI)")
    ygrid(ax)
    end_labels(ax, ends, 2025.3, x_line=2025)
    source_data(pd.DataFrame(rows_a), "fig3a_span", outputs)

    # b: observed-to-expected domain pairs, pooled 2016-2025, paper-level reference
    mat_left, mat_top, mat_w = 26.0, 64.0, 80.0
    ax = axes_mm(fig, mat_left, mat_top, mat_w, mat_w)
    p = oe[(oe["window"] == "2016-2025") & (oe["reference"] == "paper_level")].copy()
    if len(p) != len(DOMAINS) * (len(DOMAINS) - 1) // 2:
        raise ValueError("a domain pair is missing from pair_oe_by_window.csv")
    im, outside, undefined = oe_heatmap(ax, p, groups)
    rows_codes, cols_codes = DOMAINS[1:], DOMAINS[:-1]
    cell_pt = mat_w / len(cols_codes) / 25.4 * 72
    ax.set_xticks(range(len(cols_codes)))
    ax.set_xticklabels(cols_codes, rotation=90)
    ax.set_yticks(range(len(rows_codes)))
    ax.set_yticklabels(rows_codes)
    ax.tick_params(length=0, pad=0.85 * cell_pt, labelsize=FS_CELL)
    group_strips(ax, groups, off=0.2, thick=0.42, letter_off=0.85 + 13.5 / cell_pt)
    cax = ax.inset_axes([0.5, 0.905, 0.46, 0.03])
    oe_colorbar(fig, cax, im, "Observed/expected, pooled 2016–2025 (log scale)")
    kx, ky = 0.5, 0.80
    ax.add_patch(
        Rectangle(
            (kx, ky - 0.012),
            0.035,
            0.024,
            transform=ax.transAxes,
            facecolor=INSIDE_BAND,
            lw=0,
            clip_on=False,
        )
    )
    ax.text(
        kx + 0.05,
        ky,
        "inside the reference band (2.5th–97.5th)",
        transform=ax.transAxes,
        va="center",
        ha="left",
        fontsize=FS_SMALL,
    )
    ax.text(
        kx,
        ky - 0.05,
        f"{len(outside)} of {len(p)} pairs outside the band",
        transform=ax.transAxes,
        va="center",
        ha="left",
        fontsize=FS_SMALL,
        color=INK2,
    )
    if undefined.any():
        raise ValueError("pooled pair with no expected count; the key does not cover it")
    letter(fig, 2, 60, "b")
    p["outside_band"] = (p["observed"] < p["perm_p025"]) | (p["observed"] > p["perm_p975"])
    source_data(
        p[
            [
                "domain_a",
                "domain_b",
                "observed",
                "expected",
                "oe",
                "perm_p025",
                "perm_p975",
                "outside_band",
                "n_permutations",
            ]
        ],
        "fig3b_pair_oe",
        outputs,
    )

    # c: hub statistics of group C by period, observed/expected with the reference band
    xs = np.r_[np.arange(len(PERIODS)), len(PERIODS) + 0.5]
    windows = PERIODS + ["2016-2025"]
    rows_c = []
    refs = [
        ("Paper level", hub_paper, "paper_level", "all"),
        ("Within institutions", hub_block, "institution_blocks", "within"),
        ("Between institutions", hub_block, "institution_blocks", "between"),
    ]
    letter(fig, 112, 60, "c")
    key_row(
        fig,
        125,
        60.3,
        [
            key("point", STRENGTH_COLOR, "o", label="Strength"),
            key("point", PARTNER_COLOR, "s", label="Partner publications"),
            key("band", BAND, label="Reference, 2.5th–97.5th percentiles"),
        ],
        ncol=1,
        fontsize=FS_SMALL,
        labelspacing=0.25,
    )
    axes_c = []
    for k, (title, df, ref, kind) in enumerate(refs):
        ax = axes_mm(fig, 125, 73 + 25 * k, 52, 18)
        axes_c.append(ax)
        for statistic, color, marker, off in (
            ("strength", STRENGTH_COLOR, "o", -0.15),
            ("partner_papers", PARTNER_COLOR, "s", 0.15),
        ):
            vals = [
                one(df, reference=ref, kind=kind, window=w, domain="C", statistic=statistic)
                for w in windows
            ]
            exp = np.array([v["expected"] for v in vals])
            lo = np.array([v["perm_p025"] for v in vals]) / exp
            hi = np.array([v["perm_p975"] for v in vals]) / exp
            ax.bar(xs + off, hi - lo, bottom=lo, width=0.26, color=BAND, lw=0, zorder=1)
            point(
                ax,
                xs + off,
                [v["observed"] / v["expected"] for v in vals],
                color,
                marker,
                ms=3.9,
                z=4,
            )
            rows_c += [
                {
                    "reference": ref,
                    "kind": kind,
                    "statistic": statistic,
                    "window": w,
                    "observed": v["observed"],
                    "expected": v["expected"],
                    "perm_p025": v["perm_p025"],
                    "perm_p975": v["perm_p975"],
                    "observed_over_expected": v["observed"] / v["expected"],
                    "above_band": v["observed"] > v["perm_p975"],
                    "rank_observed": v["rank_observed"],
                }
                for w, v in zip(windows, vals, strict=True)
            ]
        ax.axhline(1, color=MUTED, lw=0.6, zorder=0.5)
        ax.axvline(len(PERIODS) - 0.25, color=GRID, lw=0.6, zorder=0.5)
        period_axis(ax, xs, [period_label(w) for w in windows], two_line=True)
        if k < 2:
            ax.tick_params(axis="x", labelbottom=False)
        ax.set_title(title, fontsize=FS_SMALL + 0.5)
        ygrid(ax)
    for ax, (lo, hi, step) in zip(
        axes_c, ((0.94, 1.08, 0.04), (0.9, 1.25, 0.1), (0.5, 1.1, 0.2)), strict=True
    ):
        ax.set_ylim(lo, hi)
        ax.yaxis.set_major_locator(MultipleLocator(step))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.2f}"))
    text_mm(
        fig,
        112.5,
        73 + (2 * 25 + 18) / 2,
        "Group C (clinical medicine): observed/expected",
        rotation=90,
        ha="center",
        va="center",
        fontsize=FS,
    )
    source_data(pd.DataFrame(rows_c), "fig3c_hub_group_c", outputs)

    # d: forest plot of the year odds ratio and the standardized difference
    q_or = "year_linear_log_odds_span_ge_3"
    q_sd = "standardized_diff_last_minus_first_span_ge_3"
    rows_d = [
        {
            "row": "Main model: paper size and institutions",
            "source": "a6_size/trend.json",
            "log_odds": trend_main["year_linear_log_odds"],
            "log_odds_lo": trend_main["year_linear_boot_lo"],
            "log_odds_hi": trend_main["year_linear_boot_hi"],
            "diff": trend_main["standardized_diff_last_minus_first"],
            "diff_lo": trend_main["standardized_diff_boot_lo"],
            "diff_hi": trend_main["standardized_diff_boot_hi"],
            "material": "",
        },
        {
            "row": "Paper size only (reference for the sensitivity analyses)",
            "source": "a6_size_units_only/trend.json",
            "log_odds": trend_units["year_linear_log_odds"],
            "log_odds_lo": trend_units["year_linear_boot_lo"],
            "log_odds_hi": trend_units["year_linear_boot_hi"],
            "diff": trend_units["standardized_diff_last_minus_first"],
            "diff_lo": trend_units["standardized_diff_boot_lo"],
            "diff_hi": trend_units["standardized_diff_boot_hi"],
            "material": "",
        },
    ]
    # s01's window (and so the years its difference spans) is read from the summary file
    s01_window = str(one(sens, sensitivity="s01_2019_2025", quantity=q_sd)["window_sensitivity"])
    s01_first, _, s01_last = s01_window.partition("-")
    if str(one(sens, sensitivity="s01_2019_2025", quantity=q_or)["window_sensitivity"]) != (
        s01_window
    ):
        raise ValueError("s01: the odds-ratio and difference rows name different windows")
    names = {
        "s01_2019_2025": (
            f"s01: {period_label(s01_window)} (difference {s01_last} minus {s01_first})"
        ),
        "s02_large_records_excluded": "s02: without the five records of ≥50 affiliations",
        "s04_v23_and_unclassified_excluded": "s04: without “unit not specified” and unresolved",
        "s05_healthcare_v23": "s05: “unit not specified” at healthcare organizations as V08",
    }
    for key_, name in names.items():
        ro = one(sens, sensitivity=key_, quantity=q_or)
        rd = one(sens, sensitivity=key_, quantity=q_sd)
        # the sensitivity rows are compared with the paper-size-only main model; check that
        for r, main_value in (
            (ro, trend_units["year_linear_log_odds"]),
            (rd, trend_units["standardized_diff_last_minus_first"]),
        ):
            if not math.isclose(r["main_estimate"], main_value, rel_tol=1e-9):
                raise ValueError(f"{key_}: main estimate differs from a6_size_units_only")
        rows_d.append(
            {
                "row": name,
                "source": "a11_sensitivity/summary*.csv",
                "log_odds": ro["sensitivity_estimate"],
                "log_odds_lo": ro["sensitivity_lo"],
                "log_odds_hi": ro["sensitivity_hi"],
                "diff": rd["sensitivity_estimate"],
                "diff_lo": rd["sensitivity_lo"],
                "diff_hi": rd["sensitivity_hi"],
                "material": "; ".join(
                    f"{lab}: {r['reason']}"
                    for lab, r in (("odds ratio", ro), ("difference", rd))
                    if str(r["material"]) == "True"
                ),
            }
        )
    dd = pd.DataFrame(rows_d)
    dd["odds_ratio"] = np.exp(dd["log_odds"])
    dd["odds_ratio_lo"] = np.exp(dd["log_odds_lo"])
    dd["odds_ratio_hi"] = np.exp(dd["log_odds_hi"])
    shown = ["Paper size and institutions (main model)", "Paper size only"] + list(names.values())
    y = np.array([6.3, 5.3, 3.0, 2.0, 1.0, 0.0])
    ax_or = axes_mm(fig, 76, 161, 44, 34)
    ax_sd = axes_mm(fig, 130, 161, 46, 34)
    for ax, est, lo, hi, scale, ref, xlab in (
        (
            ax_or,
            "odds_ratio",
            "odds_ratio_lo",
            "odds_ratio_hi",
            1.0,
            1.0,
            "Odds ratio per year (95% CI)",
        ),
        (
            ax_sd,
            "diff",
            "diff_lo",
            "diff_hi",
            100.0,
            0.0,
            "Standardized difference, last minus\nfirst year (percentage points, 95% CI)",
        ),
    ):
        r1 = dd.iloc[1]  # the paper-size-only interval, repeated behind the sensitivity rows
        ax.add_patch(
            Rectangle(
                (scale * r1[lo], -0.5),
                scale * (r1[hi] - r1[lo]),
                4.0,
                facecolor="#efefef",
                lw=0,
                zorder=0.4,
            )
        )
        ax.axvline(ref, color=MUTED, lw=0.6, zorder=0.6)
        for k, r in dd.iterrows():
            marker, filled, ms = (
                (("D", True, 4.6), ("D", False, 4.4))[k] if k < 2 else ("o", True, 4.2)
            )
            ax.hlines(y[k], scale * r[lo], scale * r[hi], color=INK, lw=0.9, zorder=2)
            point(ax, scale * r[est], y[k], INK, marker, filled=filled, ms=ms, z=3)
        ax.set_ylim(-0.6, 7.2)
        ax.set_xlabel(xlab, linespacing=1.15)
        ax.axhline(4.15, color=GRID, lw=0.6)
        ax.spines["left"].set_visible(False)
        ax.set_yticks([])
        xgrid(ax)
    ax_or.set_xlim(0.94, 1.02)
    ax_or.xaxis.set_major_locator(MultipleLocator(0.02))
    ax_sd.set_xlim(-14, 4)
    ax_sd.xaxis.set_major_locator(MultipleLocator(4))
    ax_sd.xaxis.set_major_formatter(FuncFormatter(lambda v, _: signed(f"{v:g}")))
    for yy, lab in zip(y, shown, strict=True):
        ax_or.text(
            -0.04,
            yy,
            lab,
            transform=ax_or.get_yaxis_transform(),
            ha="right",
            va="center",
            fontsize=FS_TICK,
        )
    for yy, lab in ((7.15, "Main analysis"), (3.85, "Sensitivity analyses, paper size only")):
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
    letter(fig, 2, 157, "d")
    source_data(dd, "fig3d_trend_forest", outputs)
    save(fig, "fig3", outputs)


# ---------------------------------------------------------------------------------------------
# Fig. 4 | Geography
# ---------------------------------------------------------------------------------------------


def figure_4(src: Sources, outputs: list[str]) -> None:
    reg = src.csv("a9_geography/who_region_by_window.csv")
    cty = src.csv("a9_geography/country_by_year.csv")
    lead = src.json("a9_geography/leading_countries.json")
    region_map = src.csv("a9_geography/who_region_map.csv").set_index("alpha2")
    names = region_map["name"].to_dict()
    region_of = region_map["who_region"].to_dict()
    countries = list(lead["reported"])
    first = [c for c in ("US", "CN") if c in countries]
    others = [c for c in countries if c not in first]
    if len(others) > 8:
        raise ValueError("more than ten leading countries; the layout holds eight small panels")
    fig = new_figure(193)

    # a: WHO region shares by period, whole and fractional counting
    x = np.arange(len(PERIODS))
    rows = []
    ax_w = axes_mm(fig, 16, 11, 66, 45)
    ax_f = axes_mm(fig, 102, 11, 66, 45, sharey=ax_w)
    for ax, kind, title in (
        (ax_w, "whole", "Whole counting (Wilson 95% CI)"),
        (ax_f, "fractional", "Fractional counting (bootstrap 95% CI)"),
    ):
        lo_col, hi_col = (
            ("share_whole_lo", "share_whole_hi")
            if kind == "whole"
            else ("share_fractional_boot_lo", "share_fractional_boot_hi")
        )
        ends = []
        for region in REGIONS:
            color, marker = REGION_COLOR[region], REGION_MARKER[region]
            r = [
                one(reg, family="period", window=p, region=region, denominator="resolved")
                for p in PERIODS
            ]
            share = [100 * v[f"share_{kind}"] for v in r]
            ax.plot(x, share, color=color, lw=1.0, zorder=2)
            errbar(
                ax,
                x,
                share,
                [100 * v[lo_col] for v in r],
                [100 * v[hi_col] for v in r],
                color,
                marker,
                ms=4.0,
            )
            ends.append((share[-1], region, color))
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
        period_axis(ax)
        ax.set_xlim(right=x[-1] + 0.3)
        ax.set_title(title)
        ygrid(ax)
        end_labels(ax, ends, x[-1] + 0.3, x_line=x[-1], gap_pt=7.0)
    ax_w.set_ylim(0, 55)
    ax_w.yaxis.set_major_locator(MultipleLocator(10))
    ax_w.set_ylabel("Share of publications (%)")
    plt.setp(ax_f.get_yticklabels(), visible=False)
    letter(fig, 2, 3, "a")
    source_data(pd.DataFrame(rows), "fig4a_who_regions", outputs)

    # b: annual shares of the leading countries, whole and fractional counting, each country in
    # the color of its WHO region
    rows = []
    years = np.arange(2016, 2026)
    letter(fig, 2, 67, "b")
    key_row(
        fig,
        16,
        67.6,
        [
            key("line", INK, label="Whole counting (Wilson 95% CI)"),
            key("dash", INK, label="Fractional counting (bootstrap 95% CI)"),
        ],
    )
    slots = [(16, 79, 70, 36), (102, 79, 70, 36)]
    slots += [(16 + 43 * (k % 4), 128 + 34 * (k // 4), 34, 24) for k in range(len(others))]
    axes = []
    for k, (code, slot) in enumerate(zip(first + others, slots, strict=True)):
        share_y = axes[0] if k == 1 else (axes[2] if k > 2 else None)
        ax = axes_mm(fig, *slot, sharey=share_y)
        axes.append(ax)
        c = cty[(cty["country_code"] == code) & cty["year"].between(2016, 2025)].sort_values("year")
        if list(c["year"]) != list(years):
            raise ValueError(f"{code}: country_by_year.csv lacks a year in 2016-2025")
        color = REGION_COLOR[region_of[code]]
        for kind, ls, alpha, lo_col, hi_col in (
            ("whole", "-", 0.17, "share_whole_lo", "share_whole_hi"),
            (
                "fractional",
                (0, (3, 1.5)),
                0.10,
                "share_fractional_boot_lo",
                "share_fractional_boot_hi",
            ),
        ):
            ax.fill_between(
                years, 100 * c[lo_col], 100 * c[hi_col], color=color, alpha=alpha, lw=0, zorder=1
            )
            ax.plot(
                years,
                100 * c[f"share_{kind}"],
                color=color,
                ls=ls,
                lw=1.0 if kind == "whole" else 0.9,
                marker="o" if kind == "whole" else None,
                ms=2.6,
                mfc=color,
                mec="white",
                mew=0.4,
                zorder=3,
            )
            rows += [
                {
                    "country": code,
                    "year": int(r["year"]),
                    "counting": kind,
                    "share": r[f"share_{kind}"],
                    "lo": r[lo_col],
                    "hi": r[hi_col],
                    "n_resolved": r["n_resolved"],
                    "count": r[kind],
                }
                for _, r in c.iterrows()
            ]
        if k == 0:
            end_labels(
                ax,
                [
                    (100 * float(c["share_whole"].iloc[-1]), "Whole", color),
                    (100 * float(c["share_fractional"].iloc[-1]), "Fractional", color),
                ],
                2025.25,
                x_line=2025,
            )
        ax.set_title(
            f"{lead['ranks'][code]}. {names.get(code, code)} ({region_of[code]})",
            fontsize=FS if k < 2 else FS_TICK,
        )
        ax.set_xlim(2015.5, 2025.5)
        ax.set_xticks([2016, 2019, 2022, 2025])
        ax.xaxis.set_minor_locator(MultipleLocator(1))
        ygrid(ax)
        if k in (0, 2, 6):
            ax.set_ylabel("Share (%)")
        else:
            plt.setp(ax.get_yticklabels(), visible=False)
        if 2 <= k < 6:
            plt.setp(ax.get_xticklabels(), visible=False)
    axes[0].set_ylim(0, 50)
    axes[0].yaxis.set_major_locator(MultipleLocator(10))
    axes[2].set_ylim(0, 18)
    axes[2].yaxis.set_major_locator(MultipleLocator(5))
    source_data(pd.DataFrame(rows), "fig4b_leading_countries", outputs)
    save(fig, "fig4", outputs)


# ---------------------------------------------------------------------------------------------
# Supplementary Fig. 1 | Cohort derivation
# ---------------------------------------------------------------------------------------------

FLOW_LINE_MM = 3.1
FLOW_EDGE = "#4d4d4d"
FLOW_SIDE = "#f3f3f3"
FLOW_SIDE_EDGE = "#a6a6a6"
FLOW_PAD = 1.6


def flow_height(lines) -> float:
    return 2 * FLOW_PAD + FLOW_LINE_MM * (1 + len(lines)) - 0.6


def flow_box(
    ax, cx: float, top: float, w: float, title: str, lines=(), side: bool = False
) -> float:
    """A box of width w mm centered on cx with its top at top (mm): a bold title line and
    plain lines below; side boxes (records leaving a series) are grey. Returns the bottom."""
    h = flow_height(lines)
    ax.add_patch(
        Rectangle(
            (cx - w / 2, top - h),
            w,
            h,
            facecolor=FLOW_SIDE if side else "white",
            edgecolor=FLOW_SIDE_EDGE if side else FLOW_EDGE,
            lw=0.6,
        )
    )
    x = cx - w / 2 + 2.0
    ax.text(x, top - FLOW_PAD, title, ha="left", va="top", fontweight="bold", fontsize=FS_TICK)
    for k, line in enumerate(lines):
        ax.text(
            x,
            top - FLOW_PAD - FLOW_LINE_MM * (k + 1),
            line,
            ha="left",
            va="top",
            fontsize=FS_TICK,
            color=INK,
        )
    return top - h


def flow_arrow(ax, x0: float, y0: float, x1: float, y1: float) -> None:
    ax.annotate(
        "",
        xy=(x1, y1),
        xytext=(x0, y0),
        arrowprops={
            "arrowstyle": "-|>",
            "lw": 0.6,
            "color": FLOW_EDGE,
            "shrinkA": 0,
            "shrinkB": 0,
            "mutation_scale": 5.5,
        },
    )


def sfigure_1(src: Sources, outputs: list[str]) -> None:
    man = src.json_at(COHORT_MANIFEST)
    rec = src.csv_at(COHORT_RECONCILIATION)
    rel = str(COHORT_RECONCILIATION.relative_to(ROOT))
    if not man.get("complete") or man["outputs_sha256"].get(rel) != sha256(COHORT_RECONCILIATION):
        raise ValueError("reconciliation.csv does not match the cohort manifest")
    ann = src.csv("a1_a2_counts/annual_counts.csv")
    periods = src.csv("a1_a2_counts/periods.csv")
    c = man["counts"]

    def r(step: str, group: str) -> int:
        return int(one(rec, step=step, group=group)["n_pmids"])

    # retrieval groups, in the manifest's order, with their PMIDs from the reconciliation table
    retrievals = list(dict.fromkeys(man["retrievals"].values()))
    n_retr = {g: r("retrieval", g) for g in retrievals}
    unique = r("retrieval", "all_unique_pmids")
    not_in = [
        ("Dated after 2025", "dated_after_2025"),
        ("Dated before 1988", "dated_before_1988"),
        ("Failed the AI-and-diabetes screen", "failed_screening"),
        ("No affiliation", "no_affiliation"),
    ]
    n_not = {k: r("not_in_cohort", k) for _, k in not_in}
    origins = [
        ("in the May 2026 cohort", "may2026_cohort", "origin_may2026_cohort"),
        ("added by PMID in the revision", "l1_addition", "origin_l1_addition"),
        ("with an unparsed PubMed date", "unparsed_dp", "origin_unparsed_dp"),
    ]
    n_orig = {k: r("cohort_table", k) for _, k, _ in origins}
    cohort = r("cohort_table", "all")
    everywhere = [
        ("Errata", "erratum_excluded_everywhere", c["is_erratum"]),
        ("Retraction notices", "retraction_notice_excluded_everywhere", c["is_retraction_notice"]),
        (
            "Preprints whose published version is in the cohort",
            "preprint_duplicate_excluded_everywhere",
            c["preprint_duplicate"],
        ),
        (
            "DOI duplicate (lower PMID kept)",
            "doi_duplicate_excluded_everywhere",
            c["doi_duplicates"],
        ),
    ]
    pub_only = [
        (
            "Meeting-abstract collections (flagged)",
            "meeting_abstract_publication_series_only",
            c["is_meeting_abstract"],
        ),
        (
            "Preprints without a published version in the cohort",
            "preprint_without_published_version_publication_series_only",
            c["is_preprint"] - c["preprint_duplicate"],
        ),
        (
            "Unparsed PubMed date (year from the date text)",
            "unparsed_dp_publication_series_only",
            c["origin_unparsed_dp"],
        ),
    ]
    n_every = {k: r("series", k) for _, k, _ in everywhere}
    n_pub_only = {k: r("series", k) for _, k, _ in pub_only}
    pub = r("publication_series", "all")
    net = r("network_series", "all")
    retracted = r("network_series", "flag_retracted")
    no_units = r("network_series", "without_units")

    # the two cohort files must agree, and every step must add up
    checks = [
        (unique, c["raw_unique_pmids"]),
        (cohort, c["cohort"]),
        (pub, c["publication_series"]),
        (net, c["network_series"]),
        (r("series", "both_series"), c["network_series"]),
        (retracted, c["is_retracted"]),
        (no_units, c["network_series_without_units"]),
        (unique - sum(n_not.values()), cohort),
        (sum(n_orig.values()), cohort),
        (cohort - sum(n_every.values()), pub),
        (pub - sum(n_pub_only.values()), net),
    ]
    checks += [(n_not[k], c["not_in_cohort"][k]) for k in n_not]
    checks += [(n_orig[k], c[key]) for _, k, key in origins]
    checks += [(n_every[k], v) for _, k, v in everywhere]
    checks += [(n_pub_only[k], v) for _, k, v in pub_only]
    for got, want in checks:
        if int(got) != int(want):
            raise ValueError(f"cohort counts disagree: {got} != {want}")
    net_window = int(periods["network_series"].sum())
    early = ann[ann["year"] < int(periods["start_year"].min())]
    net_early = int(early["network_series"].sum())
    if net_window + net_early != net:
        raise ValueError("annual network-series counts do not add up to the network series")
    first_year, last_year = int(periods["start_year"].min()), int(periods["end_year"].max())

    def block_name(group: str) -> tuple[str, str]:
        m = re.match(r"^([a-z]{3})(\d{4})_dp_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)$", group)
        if m:
            month = m.group(1).capitalize()
            return (
                f"PubMed search, {month} {m.group(2)}",
                f"publication dates {m.group(3)} to {m.group(4)}",
            )
        m = re.match(r"^([a-z]{3})(\d{4})_", group)
        if m and "pmid" in group:
            return (f"Fetched by PMID, {m.group(1).capitalize()} {m.group(2)}", "listed as missing")
        return (group, "")

    H = 200.0  # drawn on a tall canvas, then cropped to what was drawn (mm scale kept)
    fig = new_figure(H)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, WIDTH_MM)
    ax.set_ylim(0, H)
    ax.axis("off")
    mx, mw = 47.0, 86.0  # main column
    sx, sw = 134.0, 80.0  # side column (records leaving a series)
    top = H - 3
    span_l, span_r, gap = mx - mw / 2, sx + sw / 2, 4.0  # retrieval boxes span both columns
    bw = (span_r - span_l - gap * (len(retrievals) - 1)) / len(retrievals)
    xs = [span_l + bw / 2 + k * (bw + gap) for k in range(len(retrievals))]
    bottoms = []
    for x, g in zip(xs, retrievals, strict=True):
        name, dates = block_name(g)
        lines = [dates] if dates else []
        bottoms.append(flow_box(ax, x, top, bw, f"{name}: {n_retr[g]:,}", lines))
    ybar = min(bottoms) - 3.0
    for x, b in zip(xs, bottoms, strict=True):
        ax.plot([x, x], [b, ybar], color=FLOW_EDGE, lw=0.6)
    ax.plot([xs[0], xs[-1]], [ybar, ybar], color=FLOW_EDGE, lw=0.6)
    top = ybar - 3.5
    flow_arrow(ax, mx, ybar, mx, top)

    def step(top: float, title: str, lines, side_title: str, side_lines) -> float:
        """A main box, then an arrow down with a side box of the records leaving it."""
        bottom = flow_box(ax, mx, top, mw, title, lines)
        sh = flow_height(side_lines)
        nxt = bottom - (sh + 5.0)
        ymid = (bottom + nxt) / 2
        flow_arrow(ax, mx, bottom, mx, nxt)
        flow_arrow(ax, mx, ymid, sx - sw / 2, ymid)
        flow_box(ax, sx, ymid + sh / 2, sw, side_title, side_lines, side=True)
        return nxt

    top = step(
        top,
        f"Unique PMIDs: {unique:,}",
        [],
        f"Not in the cohort table: {sum(n_not.values()):,}",
        [f"{name}: {n_not[k]:,}" for name, k in not_in],
    )
    top = step(
        top,
        f"Cohort table: {cohort:,}",
        [f"{n_orig[k]:,} {name}" for name, k, _ in origins],
        f"Excluded everywhere: {sum(n_every.values()):,}",
        [f"{name}: {n_every[k]:,}" for name, k, _ in everywhere],
    )
    top = step(
        top,
        f"Publication series: {pub:,}",
        ["annual counts, growth and geography counts"],
        f"Publication series only: {sum(n_pub_only.values()):,}",
        [f"{name}: {n_pub_only[k]:,}" for name, k, _ in pub_only],
    )
    net_lines = [
        "network, participation, interdisciplinarity and mixing analyses",
        f"includes {retracted:,} flagged retracted (excluded in s11)",
        f"and {no_units:,} without a labeling unit",
    ]
    side = [f"years before {first_year}: annual output only"]
    top = step(
        top,
        f"Network series: {net:,}",
        net_lines,
        f"Network series, {int(early['year'].min())}{EN}{first_year - 1}: {net_early:,}",
        side,
    )
    per = "; ".join(
        f"{period_label(p)}, {int(n):,}"
        for p, n in zip(periods["period"], periods["network_series"], strict=True)
    )
    left, right = mx - mw / 2, sx + sw / 2
    bottom = flow_box(
        ax,
        (left + right) / 2,
        top,
        right - left,
        f"Network series, {first_year}{EN}{last_year}: {net_window:,} in five count-balanced "
        "periods",
        [per],
    )
    crop = H - (bottom - 2.0)
    fig.set_size_inches(WIDTH_MM * MM, crop * MM)
    ax.set_ylim(H - crop, H)
    rows = (
        [{"box": "retrieval", "item": g, "n": n_retr[g]} for g in retrievals]
        + [{"box": "retrieval", "item": "all_unique_pmids", "n": unique}]
        + [{"box": "not_in_cohort", "item": k, "n": n_not[k]} for _, k in not_in]
        + [{"box": "cohort_table", "item": k, "n": n_orig[k]} for _, k, _ in origins]
        + [{"box": "cohort_table", "item": "all", "n": cohort}]
        + [{"box": "excluded_everywhere", "item": k, "n": n_every[k]} for _, k, _ in everywhere]
        + [{"box": "publication_series", "item": "all", "n": pub}]
        + [
            {"box": "publication_series_only", "item": k, "n": n_pub_only[k]}
            for _, k, _ in pub_only
        ]
        + [
            {"box": "network_series", "item": "all", "n": net},
            {"box": "network_series", "item": "flag_retracted", "n": retracted},
            {"box": "network_series", "item": "without_units", "n": no_units},
            {"box": "network_series", "item": f"years_before_{first_year}", "n": net_early},
        ]
        + [
            {"box": "network_series_periods", "item": p, "n": int(n)}
            for p, n in zip(periods["period"], periods["network_series"], strict=True)
        ]
        + [{"box": "network_series_periods", "item": "all", "n": net_window}]
    )
    source_data(pd.DataFrame(rows), "sfig1_cohort_flow", outputs)
    save(fig, "sfig1", outputs)


# ---------------------------------------------------------------------------------------------


# ---------------------------------------------------------------------------------------------
# Supplementary Fig. 2 | Alluvial chart of participation tiers
# ---------------------------------------------------------------------------------------------


def ribbon(ax, x0, x1, b0, t0, b1, t1, color, alpha=0.45, zorder=2) -> None:
    """A smooth band from [b0, t0] at x0 to [b1, t1] at x1."""
    t = np.linspace(0, 1, 60)
    s = t * t * (3 - 2 * t)
    x = x0 + (x1 - x0) * t
    ax.fill_between(
        x, b0 + (b1 - b0) * s, t0 + (t1 - t0) * s, color=color, alpha=alpha, lw=0, zorder=zorder
    )


def sfigure_2(src: Sources, outputs: list[str]) -> None:
    tr = src.csv("a7_participation/tier_transitions.csv")
    tiers = src.csv("a7_participation/tiers_by_window.csv")
    ret = src.csv("a7_participation/retention.csv")
    absent = "Absent"
    if set(tr["state_from"]) | set(tr["state_to"]) != set(TIERS) | {absent}:
        raise ValueError("tier_transitions.csv holds unexpected states")
    full = {
        p: {
            t: int(
                one(tiers, family="period", variant="main", basis="full", window=p, tier=t)[
                    "n_institutions"
                ]
            )
            for t in TIERS
        }
        for p in PERIODS
    }

    def flow(a: str, b: str, s: str, d: str) -> int:
        return int(one(tr, window_from=a, window_to=b, state_from=s, state_to=d)["n_institutions"])

    summary = []
    for a, b in TRANSITIONS:
        rr = one(ret, family="period", variant="main", basis="full", window_from=a, window_to=b)
        for t in TIERS:
            out = sum(flow(a, b, t, d) for d in TIERS + [absent])
            inn = sum(flow(a, b, s, t) for s in TIERS + [absent])
            if out != full[a][t] or inn != full[b][t]:
                raise ValueError(f"{a} to {b}, {t}: transitions do not match the tier counts")
        both = sum(flow(a, b, s, d) for s in TIERS for d in TIERS)
        left = sum(flow(a, b, s, absent) for s in TIERS)
        entered = sum(flow(a, b, absent, d) for d in TIERS)
        if (both, both + left, both + entered) != (rr["n_both"], rr["n_from"], rr["n_to"]):
            raise ValueError(f"{a} to {b}: transitions do not match retention.csv")
        summary.append(
            {"window_from": a, "window_to": b, "retained": both, "left": left, "entered": entered}
        )

    fig = new_figure(106)
    ax = axes_mm(fig, 4, 13, 172, 70)
    gap = 110  # institutions of space between stacked tiers
    w, stub = 0.13, 0.05
    left_c, entered_c = "#7f7f7f", "#cfcfcf"
    stack = TIERS[::-1]  # 10 or more partners at the bottom, no partner on top
    seg = {}
    for i, p in enumerate(PERIODS):
        y = 0.0
        for t in stack:
            n = full[p][t]
            seg[(p, t)] = (y, y + n)
            ax.add_patch(Rectangle((i - w / 2, y), w, n, facecolor=TIER_COLOR[t], lw=0, zorder=4))
            y += n + gap
        ax.text(
            i,
            y - gap + 60,
            f"{sum(full[p].values()):,}",
            ha="center",
            va="bottom",
            fontsize=FS_TICK,
        )
    for t in TIERS:  # tiers named once, beside the first column
        lo, hi = seg[(PERIODS[0], t)]
        ax.text(
            -w / 2 - 0.05, (lo + hi) / 2, TIER_NAMES[t], ha="right", va="center", fontsize=FS_TICK
        )
    rows = []
    for k, (a, b) in enumerate(TRANSITIONS):
        x0, x1 = k + w / 2, k + 1 - w / 2
        # right side of a: within each tier from the top, flows to no partner ... 10+, then exits
        out_pos, in_pos = {}, {}
        for s in TIERS:
            top = seg[(a, s)][1]
            for d in TIERS + [absent]:
                n = flow(a, b, s, d)
                out_pos[(s, d)] = (top - n, top)
                top -= n
        for d in TIERS:
            top = seg[(b, d)][1]
            for s in TIERS + [absent]:
                n = flow(a, b, s, d)
                in_pos[(s, d)] = (top - n, top)
                top -= n
        for s in TIERS:
            for d in TIERS:
                (b0, t0), (b1, t1) = out_pos[(s, d)], in_pos[(s, d)]
                ribbon(ax, x0, x1, b0, t0, b1, t1, TIER_COLOR[s], alpha=0.42)
            lo, hi = out_pos[(s, absent)]
            ax.add_patch(Rectangle((x0, lo), stub, hi - lo, facecolor=left_c, lw=0, zorder=3))
        for d in TIERS:
            lo, hi = in_pos[(absent, d)]
            ax.add_patch(
                Rectangle((x1 - stub, lo), stub, hi - lo, facecolor=entered_c, lw=0, zorder=3)
            )
        rows += [
            {
                "window_from": a,
                "window_to": b,
                "state_from": s,
                "state_to": d,
                "n_institutions": flow(a, b, s, d),
            }
            for s in TIERS + [absent]
            for d in TIERS + [absent]
            if not (s == absent and d == absent)
        ]
    period_axis(ax)
    ax.tick_params(axis="x", labelsize=FS, pad=5)
    ax.set_xlim(-0.95, len(PERIODS) - 0.55)
    ax.set_ylim(0, max(seg.values(), key=lambda v: v[1])[1] + 450)
    # counts below the axis, one column for each pair of periods
    tr_ = ax.get_xaxis_transform()
    for j, (name, col) in enumerate(
        (("Retained", "retained"), ("Left", "left"), ("Entered", "entered"))
    ):
        yy = -0.135 - 0.062 * j
        ax.text(
            -w / 2 - 0.05,
            yy,
            name,
            transform=tr_,
            ha="right",
            va="center",
            fontsize=FS_TICK,
            color=INK2,
        )
        for k, sm in enumerate(summary):
            ax.text(
                k + 0.5,
                yy,
                f"{sm[col]:,}",
                transform=tr_,
                ha="center",
                va="center",
                fontsize=FS_TICK,
            )
    # tiers are stacked with gaps, so a scale bar replaces the y axis
    scale = 1000
    xb = len(PERIODS) - 0.68
    ax.plot([xb, xb], [0, scale], color=INK, lw=1.0, solid_capstyle="butt")
    ax.text(
        xb + 0.03,
        0,
        f"{scale:,} institutions",
        ha="left",
        va="bottom",
        rotation=90,
        fontsize=FS_SMALL,
    )
    ax.set_yticks([])
    for side in ("left", "bottom"):
        ax.spines[side].set_visible(False)
    key_row(
        fig,
        30,
        3.5,
        [
            Patch(
                facecolor=TIER_COLOR["3-9 partners"],
                alpha=0.42,
                lw=0,
                label="Present in both periods, colored by tier in the earlier period",
            ),
            Patch(facecolor=left_c, lw=0, label="Absent from the next period (left)"),
            Patch(facecolor=entered_c, lw=0, label="Absent from the previous period (entered)"),
        ],
        ncol=2,
    )
    source_data(pd.DataFrame(rows), "sfig2_tier_transitions", outputs)
    save(fig, "sfig2", outputs)


# ---------------------------------------------------------------------------------------------
# Supplementary Fig. 3 | Domain-pair observed-to-expected heat maps by period
# ---------------------------------------------------------------------------------------------


def sfigure_3(src: Sources, outputs: list[str]) -> None:
    counts = src.csv("a5_mixing/pair_counts_by_window.csv")
    paper = src.csv("a5_mixing_reference/paper_level/pair_oe_by_window.csv")
    block = src.csv("a5_within_between/block_reference/pair_oe_by_window.csv")
    block = block[block["variant"] == "main"]
    groups = src.yaml(ANALYSIS_YAML)["groups"]
    # the paper-level reference must count the same pairs as the pair-count file
    chk = paper.merge(
        counts, on=["window", "domain_a", "domain_b"], how="outer", validate="one_to_one"
    )
    if chk["observed"].isna().any() or not (chk["observed"] == chk["n_papers_pair"]).all():
        raise ValueError("pair_oe_by_window.csv and pair_counts_by_window.csv disagree")

    refs = [
        ("a", "Paper level: domain pairs on a publication", paper, "paper_level", "all"),
        (
            "b",
            "Within institutions: unit pairs of one institution",
            block,
            "institution_blocks",
            "within",
        ),
        (
            "c",
            "Between institutions: unit pairs of two institutions",
            block,
            "institution_blocks",
            "between",
        ),
    ]
    rows_codes = DOMAINS[1:]
    n_pairs = len(rows_codes) * (len(rows_codes) + 1) // 2
    fig = new_figure(151)
    left, size, gap = 9.5, 32.0, 2.1
    row_top = [22.0, 67.0, 112.0]
    rows, im, any_undefined = [], None, False
    for ri, (lett, title, df, ref, kind) in enumerate(refs):
        letter(fig, 2, row_top[ri] - 6.2, lett)
        text_mm(fig, 7, row_top[ri] - 5.9, title, ha="left", va="top", fontsize=FS)
        for ci, w in enumerate(PERIODS):
            ax = axes_mm(fig, left + ci * (size + gap), row_top[ri], size, size)
            p = df[(df["reference"] == ref) & (df["kind"] == kind) & (df["window"] == w)]
            if len(p) != n_pairs:
                raise ValueError(f"{ref} {kind} {w}: expected {n_pairs} pairs, found {len(p)}")
            im, outside, undefined = oe_heatmap(ax, p, groups, line_w=0.6)
            any_undefined |= bool(undefined.any())
            for _, r in p.iterrows():
                rows.append(
                    {
                        "reference": ref,
                        "kind": kind,
                        "window": w,
                        "domain_a": r["domain_a"],
                        "domain_b": r["domain_b"],
                        "observed": r["observed"],
                        "expected": r["expected"],
                        "oe": r["oe"],
                        "perm_p025": r["perm_p025"],
                        "perm_p975": r["perm_p975"],
                        "outside_band": bool(
                            r["observed"] < r["perm_p025"] or r["observed"] > r["perm_p975"]
                        ),
                        "n_permutations": r["n_permutations"],
                    }
                )
            ax.set_xticks([])
            ax.set_yticks([])
            group_strips(
                ax,
                groups,
                y_axis=ci == 0,
                off=0.25,
                thick=0.6,
                letter_off=1.35,
                fs=FS_CELL,
                merge_singles=True,
                x_letters=ri == len(refs) - 1,
            )
            ax.text(
                0.99,
                0.99,
                period_label(w),
                transform=ax.transAxes,
                ha="right",
                va="top",
                fontsize=FS,
                fontweight="bold",
            )
            ax.text(
                0.99,
                0.875,
                f"{len(outside)} of {len(p)}\noutside the band",
                transform=ax.transAxes,
                ha="right",
                va="top",
                fontsize=FS_SMALL - 0.5,
                color=INK2,
                linespacing=1.1,
            )
    cax = axes_mm(fig, 118, 5.5, 56, 1.8)
    oe_colorbar(fig, cax, im, "Observed/expected (log scale)")
    keys = [
        Patch(
            facecolor=INSIDE_BAND,
            lw=0,
            label="Inside the reference band (2.5th–97.5th percentiles)",
        )
    ]
    if any_undefined:
        keys.append(Patch(facecolor="#a6a6a6", lw=0, label="No expected pairs"))
    key_row(fig, 9.5, 3.0, keys, ncol=1, fontsize=FS_SMALL, labelspacing=0.3)
    source_data(pd.DataFrame(rows), "sfig3_pair_oe_by_period", outputs)
    save(fig, "sfig3", outputs)


# ---------------------------------------------------------------------------------------------
# Supplementary Fig. 4 | WHO-region and country collaboration by period
# ---------------------------------------------------------------------------------------------


def pair_heatmap(ax, codes, pairs, window, norm, fontsize):
    """Lower-triangle heat map of the share of resolved publications holding each pair; a pair
    absent from the file has no publication (pairs_by_window writes only pairs it counted)."""
    p = pairs[(pairs["family"] == "period") & (pairs["window"] == window)]
    if p["n_resolved"].nunique() != 1:
        raise ValueError(f"{window}: more than one denominator")
    n_res = int(p["n_resolved"].iloc[0])
    if not set(p["a"]) | set(p["b"]) <= set(codes):
        raise ValueError(f"{window}: a pair names a code outside {codes}")
    lookup = {
        tuple(sorted([a, b])): int(n)
        for a, b, n in zip(p["a"], p["b"], p["n_publications"], strict=True)
    }
    k = len(codes)
    rows = []
    cmap = plt.get_cmap(SEQ_CMAP)
    for i in range(1, k):
        for j in range(i):
            n = lookup.get(tuple(sorted([codes[i], codes[j]])), 0)
            share = 100 * n / n_res
            rows.append(
                {
                    "window": window,
                    "a": codes[j],
                    "b": codes[i],
                    "n_publications": n,
                    "n_resolved": n_res,
                    "share": n / n_res,
                }
            )
            cell = {"lw": 0.8, "edgecolor": "white"}  # a white gap between cells
            if n == 0:
                ax.add_patch(Rectangle((j - 0.5, i - 0.5), 1, 1, facecolor="#efefef", **cell))
                ax.text(j, i, "0", ha="center", va="center", fontsize=fontsize, color=MUTED)
                continue
            v = norm(share)
            ax.add_patch(Rectangle((j - 0.5, i - 0.5), 1, 1, facecolor=cmap(v), **cell))
            ax.text(
                j,
                i,
                f"{share:.1f}" if share >= 0.05 else "<0.1",
                ha="center",
                va="center",
                fontsize=fontsize,
                color="white" if v > 0.6 else INK,
            )
    ax.set_xlim(-0.5, k - 1.5)
    ax.set_ylim(k - 0.5, 0.5)
    ax.set_aspect("equal")
    for side in ("left", "bottom", "top", "right"):
        ax.spines[side].set_visible(False)
    ax.set_xticks(range(k - 1))
    ax.set_yticks(range(1, k))
    ax.tick_params(length=0, pad=1.5)
    return rows, n_res


def nice_bounds(lo: float, hi: float) -> tuple[float, float]:
    """The largest 1-2-5 value at or below lo and the smallest at or above hi."""
    e_lo, e_hi = 10.0 ** math.floor(math.log10(lo)), 10.0 ** math.floor(math.log10(hi))
    return (
        max(m * e_lo for m in (1, 2, 5) if m * e_lo <= lo),
        min(m * e_hi for m in (1, 2, 5, 10) if m * e_hi >= hi),
    )


def share_colorbar(fig, cax, norm, lo: float, hi: float) -> None:
    cb = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=SEQ_CMAP), cax=cax)
    decades = [10.0**e for e in range(math.ceil(math.log10(lo)), math.floor(math.log10(hi)) + 1)]
    cb.set_ticks(sorted({lo, hi, *decades}))
    cb.minorticks_off()
    cb.ax.tick_params(labelsize=FS_SMALL, length=2, width=0.5, pad=1.5)
    cb.outline.set_linewidth(0.4)
    cb.ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    cb.set_label("Share of publications (%), log scale", fontsize=FS_SMALL, labelpad=3)


def sfigure_4(src: Sources, outputs: list[str]) -> None:
    multi = src.csv("a9_geography/multiregion_by_window.csv")
    rp = src.csv("a9_geography/region_pairs_by_window.csv")
    cp = src.csv("a9_geography/country_pairs_by_window.csv")
    lead = src.json("a9_geography/leading_countries.json")
    countries = list(lead["reported"])
    fig = new_figure(213)

    # a: publications with two or more countries and two or more WHO regions, by period
    ax = axes_mm(fig, 17, 9, 86, 33)
    windows = PERIODS + ["2016-2025"]
    xs = np.r_[np.arange(len(PERIODS)), len(PERIODS) + 0.5]
    rows, ends = [], []
    for col, name, color, marker in (
        ("multinational", "Two or more countries", INK2, "o"),
        ("multiregion", "Two or more WHO regions", MUTED, "s"),
    ):
        v = [one(multi, window=w, series="network") for w in windows]
        sh = [100 * r[f"share_{col}"] for r in v]
        ax.plot(xs[:-1], sh[:-1], color=color, lw=1.0, zorder=2)
        errbar(
            ax,
            xs,
            sh,
            [100 * r[f"share_{col}_lo"] for r in v],
            [100 * r[f"share_{col}_hi"] for r in v],
            color,
            marker,
        )
        ends.append((sh[2], name, color))
        rows += [
            {
                "measure": col,
                "window": w,
                "n_resolved": r["n_resolved"],
                "n": r[f"n_{col}"],
                "share": r[f"share_{col}"],
                "lo": r[f"share_{col}_lo"],
                "hi": r[f"share_{col}_hi"],
                "interval": "Wilson 95%",
            }
            for w, r in zip(windows, v, strict=True)
        ]
    ax.axvline(len(PERIODS) - 0.25, color=GRID, lw=0.6, zorder=1)
    period_axis(ax, xs, [period_label(w) for w in windows])
    ax.set_xlim(-0.5, xs[-1] + 0.5)
    ax.set_ylim(0, 35)
    ax.yaxis.set_major_locator(MultipleLocator(10))
    ax.set_ylabel("Share of publications (%)")
    ax.set_title("Network series, Wilson 95% CI")
    ygrid(ax)
    for (y, name, _), above in zip(ends, (True, False), strict=True):  # direct labels
        ax.annotate(
            name,
            xy=(2.0, y),
            xytext=(0, 7 if above else -9),
            textcoords="offset points",
            ha="center",
            va="bottom" if above else "top",
            fontsize=FS_TICK,
        )
    letter(fig, 2, 3, "a")
    source_data(pd.DataFrame(rows), "sfig4a_multinational_multiregion", outputs)

    # b, c: pairs of WHO regions and of the leading countries, by period
    layouts = {
        "b": [(17 + 30.5 * c, 61, 27) for c in range(len(PERIODS))],
        "c": [(17 + 57.0 * (c % 3), 106 + 56 * (c // 3), 44) for c in range(len(PERIODS))],
    }
    cbar = {"b": (167, 61, 2.4, 27), "c": (133, 162, 2.4, 44)}
    for lett, codes, pairs, fs, name in (
        ("b", REGIONS, rp, FS_CELL, "region"),
        ("c", countries, cp, 5.0, "country"),
    ):
        shares = []
        for w in PERIODS:
            p = pairs[(pairs["family"] == "period") & (pairs["window"] == w)]
            shares += list(100 * p["n_publications"] / p["n_resolved"])
        lo, hi = nice_bounds(min(shares), max(shares))
        norm = LogNorm(vmin=lo, vmax=hi)
        rows = []
        for ci, w in enumerate(PERIODS):
            x0, y0, size = layouts[lett][ci]
            ax = axes_mm(fig, x0, y0, size, size)
            r, n_res = pair_heatmap(ax, codes, pairs, w, norm, fs)
            rows += r
            ax.set_xticklabels(codes[:-1], rotation=90, fontsize=FS_SMALL)
            first_col = ci == 0 if lett == "b" else ci % 3 == 0
            ax.set_yticklabels(codes[1:] if first_col else [], fontsize=FS_SMALL)
            ax.set_title(f"{period_label(w)} (n = {n_res:,})", fontsize=FS_SMALL + 0.5)
        letter(fig, 2, layouts[lett][0][1] - 5, lett)
        share_colorbar(fig, axes_mm(fig, *cbar[lett]), norm, lo, hi)
        source_data(pd.DataFrame(rows), f"sfig4{lett}_{name}_pairs", outputs)
    save(fig, "sfig4", outputs)


# ---------------------------------------------------------------------------------------------
# Supplementary Fig. 5 | Funding categories
# ---------------------------------------------------------------------------------------------


def sfigure_5(src: Sources, outputs: list[str]) -> None:
    by_year = src.csv("a10_funding/strata_by_year.csv")
    sm = src.csv("a10_funding/network_by_stratum_size_matched.csv")
    meas = src.csv("a10_funding/stratum_measures.csv")
    windows = PERIODS + ["2016-2025"]
    xs = np.r_[np.arange(len(PERIODS)), len(PERIODS) + 0.5]
    offs = dict(zip(STRATA, (-0.2, 0.0, 0.2), strict=True))
    fig = new_figure(214)

    # a: category shares by year, publication series
    ax = axes_mm(fig, 17, 10, 100, 33)
    years = np.arange(2016, 2026)
    rows, ends = [], []
    for s in STRATA:
        color, marker = STRATUM_COLOR[s], STRATUM_MARKER[s]
        d = by_year[
            (by_year["series"] == "publication")
            & (by_year["level"] == "category")
            & (by_year["stratum"] == s)
            & by_year["year"].between(2016, 2025)
        ].sort_values("year")
        if list(d["year"]) != list(years):
            raise ValueError(f"{s}: strata_by_year.csv lacks a year in 2016-2025")
        ax.plot(d["year"], 100 * d["share"], color=color, lw=1.0, zorder=2)
        errbar(
            ax,
            d["year"],
            100 * d["share"],
            100 * d["share_lo"],
            100 * d["share_hi"],
            color,
            marker,
            ms=3.8,
        )
        ends.append((100 * float(d["share"].iloc[-1]), STRATUM_NAMES[s], color))
        rows += [
            {
                "stratum": s,
                "year": int(r["year"]),
                "n_series": r["n_series"],
                "n": r["n"],
                "share": r["share"],
                "lo": r["share_lo"],
                "hi": r["share_hi"],
                "interval": "Wilson 95%",
            }
            for _, r in d.iterrows()
        ]
    ax.set_xlim(2015.5, 2025.3)
    ax.set_xticks(range(2016, 2026))
    ax.set_ylim(0, 100)
    ax.yaxis.set_major_locator(MultipleLocator(20))
    ax.set_ylabel("Share of publications (%)")
    ygrid(ax)
    ax.set_title("Funding category by year (publication series, Wilson 95% CI)")
    end_labels(ax, ends, 2025.3, x_line=2025)
    letter(fig, 2, 3, "a")
    source_data(pd.DataFrame(rows), "sfig5a_categories_by_year", outputs)

    key_row(
        fig,
        17,
        55,
        [key("point", STRATUM_COLOR[s], STRATUM_MARKER[s], label=STRATUM_NAMES[s]) for s in STRATA],
    )
    grid = [(17, 0), (104, 0), (17, 1), (104, 1)]

    def period_panel(ax, ylab: str) -> None:
        ax.axvline(len(PERIODS) - 0.25, color=GRID, lw=0.6, zorder=1)
        period_axis(ax, xs, [period_label(w) for w in windows], two_line=True)
        ax.tick_params(axis="x", labelsize=FS_SMALL)
        ax.set_ylabel(ylab)
        ygrid(ax)

    # b: size-matched network measures by period and pooled
    rows = []
    metrics_b = [
        ("density", "Density", 1.0),
        ("mean_partners", "Mean partners", 1.0),
        ("lcc_share", "Largest component (%)", 100.0),
        ("transitivity", "Transitivity", 1.0),
    ]
    letter(fig, 2, 61, "b")
    text_mm(
        fig,
        7,
        61.3,
        "Size-matched networks: mean and 2.5th–97.5th percentiles of 1,000 draws",
        ha="left",
        va="top",
        fontsize=FS,
    )
    for k, (metric, ylab, scale) in enumerate(metrics_b):
        x0, r_ = grid[k]
        ax = axes_mm(fig, x0, 69 + 36 * r_, 72, 26)
        for s in STRATA:
            color, marker = STRATUM_COLOR[s], STRATUM_MARKER[s]
            v = [
                one(
                    sm,
                    family=("pooled" if w == "2016-2025" else "period"),
                    window=w,
                    variant="main",
                    stratum=s,
                    metric=metric,
                )
                for w in windows
            ]
            errbar(
                ax,
                xs + offs[s],
                [scale * r["mean"] for r in v],
                [scale * r["p2_5"] for r in v],
                [scale * r["p97_5"] for r in v],
                color,
                marker,
                ms=3.6,
            )
            rows += [
                {
                    "metric": metric,
                    "stratum": s,
                    "window": w,
                    "m": r["m"],
                    "mean": r["mean"],
                    "p2_5": r["p2_5"],
                    "p97_5": r["p97_5"],
                    "n_repeats": r["n_repeats"],
                }
                for w, r in zip(windows, v, strict=True)
            ]
        period_panel(ax, ylab)
        if metric == "lcc_share":
            ax.set_ylim(0, 100)
            ax.yaxis.set_major_locator(MultipleLocator(25))
    source_data(pd.DataFrame(rows), "sfig5b_size_matched_networks", outputs)

    # c: publication-level means with bootstrap intervals, by period and pooled
    rows = []
    metrics_c = [
        ("n_institutions", "Institutions"),
        ("n_units", "Units"),
        ("n_countries", "Countries"),
        ("span", "Domain span"),
    ]
    letter(fig, 2, 138, "c")
    text_mm(
        fig,
        7,
        138.3,
        "Per publication: mean (percentile bootstrap 95% CI)",
        ha="left",
        va="top",
        fontsize=FS,
    )
    for k, (measure, ylab) in enumerate(metrics_c):
        x0, r_ = grid[k]
        ax = axes_mm(fig, x0, 146 + 36 * r_, 72, 26)
        for s in STRATA:
            color, marker = STRATUM_COLOR[s], STRATUM_MARKER[s]
            v = [
                one(meas, window=w, stratum=s, level="publication", measure=measure)
                for w in windows
            ]
            errbar(
                ax,
                xs + offs[s],
                [r["mean"] for r in v],
                [r["mean_lo"] for r in v],
                [r["mean_hi"] for r in v],
                color,
                marker,
                ms=3.6,
            )
            rows += [
                {
                    "measure": measure,
                    "stratum": s,
                    "window": w,
                    "n": r["n"],
                    "mean": r["mean"],
                    "mean_lo": r["mean_lo"],
                    "mean_hi": r["mean_hi"],
                    "median": r["median"],
                    "interval": r["interval"],
                }
                for w, r in zip(windows, v, strict=True)
            ]
        period_panel(ax, ylab)
    source_data(pd.DataFrame(rows), "sfig5c_per_publication", outputs)
    save(fig, "sfig5", outputs)


# ---------------------------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------------------------


def write_table(df: pd.DataFrame, name: str, outputs: list[str]) -> None:
    TAB_DIR.mkdir(parents=True, exist_ok=True)
    path = TAB_DIR / f"{name}.csv"
    df.to_csv(path, index=False, encoding="utf-8")
    outputs.append(str(path.relative_to(ROOT)))


def table_1(src: Sources, outputs: list[str]) -> None:
    prompt = src.text(CODEBOOK_PROMPT)
    codes = {}
    for line in prompt.splitlines():
        m = re.match(r"^\| (V\d\d) \| ([^|]+?) \| (.+?) \|$", line)
        if m:
            codes[m.group(1)] = (m.group(2).strip(), m.group(3).strip())
    groups = src.yaml(ANALYSIS_YAML)["groups"]
    group_of = {c: g for g, cs in groups.items() for c in cs}
    cw = src.yaml(CROSSWALK_YAML)["crosswalk"]
    display = cw["display_names"]
    draft = src.text(CODEBOOK_DRAFT)
    group_names = dict(re.findall(r"\|\s*([A-H])\. ([^|]+?)\s*\|", draft))
    branches = src.csv("a11_sensitivity/s08_v1_crosswalk/branch_counts.csv")
    # crosswalk branches applied by the run (s08 alone adds the obstetrics branch; not shown)
    applied = set(branches.loc[branches["branch"] != "table", "branch"])
    rows = []
    for code in [f"V{i:02d}" for i in range(1, 24)]:
        name, covers = codes[code]
        v1 = display[cw["codes"][code]] if cw["codes"][code] else ""
        if code == "V10" and "V10_dentistry" in applied:
            v1 = f"{v1} (dentistry: {display[cw['text_branches']['V10_dentistry']['v1_label']]})"
        if code == "V23":
            parts = []
            if "V23_registry_healthcare" in applied:
                parts.append("a healthcare organization in ROR")
            if "V23_medical_school" in applied:
                parts.append("a unit naming a medical school")
            target = display[cw["text_branches"]["V23_medical_school"]["v1_label"]]
            otherwise = cw["text_branches"]["V23_otherwise"]
            v1 = f"{target} for {' or '.join(parts)}; otherwise {otherwise}"
        g = group_of.get(code)
        rows.append(
            {
                "Code": code,
                "Domain": name,
                "Covers": covers,
                "Analysis group": f"{g}, {group_names[g].lower()}" if g else "None (not a domain)",
                "Version 1 label (crosswalk)": v1,
            }
        )
    write_table(pd.DataFrame(rows), "table1_codebook", outputs)


def table_2(src: Sources, outputs: list[str]) -> None:
    """Table 2, set on a portrait page as v6.1's Table 2: one row per measure, one column per
    period (and one for 2016-2019 with the meeting-abstract records added back); the main
    network's rows, then the ROR-only network's (s06). Size-matched means and their 2.5th-97.5th
    percentiles are rows of their own, so that no interval wraps in a cell. The number of
    publications per size-matched draw (2,000, the same in every row) is stated in the legend,
    not as a column."""
    net = src.csv("a3_network/network_by_window.csv")
    sub = src.csv("a2_structure/subsample_summary.csv")
    periods_csv = src.csv("a1_a2_counts/periods.csv")
    extra = ("with_meeting_abstracts", PERIODS[0])
    columns = (
        ["Measure"]
        + [period_label(p) for p in PERIODS]
        + [f"{period_label(PERIODS[0])}, meeting abstracts added back"]
    )
    full = [
        ("n_publications_network_series", "Network-series publications"),
        ("n_incidences", "Institution mentions"),
        ("n_unit_occurrences", "Unit occurrences"),
        ("n_institutions", "Institutions"),
        ("n_edges", "Distinct ties"),
        ("n_publications_no_institution", "Publications with no identified institution"),
        ("n_units_unidentified", "Unidentified units"),
    ]
    m_seen: set[str] = set()

    def cells(variant: str, windows: list[str]) -> dict[str, dict[str, str]]:
        """Formatted values of one network variant: {row label: {period label: value}}."""
        out: dict[str, dict[str, str]] = {}
        for p in windows:
            r = one(net, family="period", variant=variant, window=p)
            if variant == "main":
                pc = one(periods_csv, period=p)
                if int(pc["network_series"]) != int(r["n_publications_network_series"]):
                    raise ValueError(f"{p}: periods.csv and network_by_window.csv disagree")
            col = period_label(p)
            for metric, label in full:
                out.setdefault(label, {})[col] = count(r[metric])
                if metric not in ("n_institutions", "n_edges"):
                    continue
                hit = sub[
                    (sub["family"] == "period")
                    & (sub["variant"] == variant)
                    & (sub["window"] == p)
                    & (sub["metric"] == metric)
                ]
                if len(hit) == 1:
                    s = hit.iloc[0]
                    out.setdefault(f"{label}, size-matched mean", {})[col] = count(s["mean"])
                    out.setdefault(f"{label}, size-matched 2.5th{EN}97.5th", {})[col] = rng(
                        s["p2_5"], s["p97_5"], count
                    )
                    m_seen.add(count(s["m"]))
        return out

    main = cells("main", PERIODS)
    added = cells(extra[0], [extra[1]])
    s06 = cells("s06_ror_only", PERIODS)
    order = [
        "Network-series publications",
        "Institution mentions",
        "Unit occurrences",
        "Institutions",
        "Institutions, size-matched mean",
        f"Institutions, size-matched 2.5th{EN}97.5th",
        "Distinct ties",
        "Distinct ties, size-matched mean",
        f"Distinct ties, size-matched 2.5th{EN}97.5th",
        "Publications with no identified institution",
        "Unidentified units",
    ]
    # the legend states that the s06 network keeps the main network's publications and units
    for label in ("Network-series publications", "Unit occurrences"):
        if s06[label] != main[label]:
            raise ValueError(f"s06: {label} differs from the main network")
    if m_seen != {"2,000"}:
        raise ValueError(f"size-matched draws of {sorted(m_seen)} publications, not 2,000")
    blank = {c: "" for c in columns[1:]}
    rows = [{"Measure": "*All institutions (main network)*", **blank}]
    for label in order:
        row = {"Measure": label}
        row.update({c: main[label].get(c, "") for c in columns[1:-1]})
        row[columns[-1]] = added.get(label, {}).get(columns[1], EM)
        rows.append(row)
    rows.append({"Measure": "*ROR institutions only (s06)*", **blank})
    for label in order:
        if label in ("Network-series publications", "Unit occurrences"):
            continue
        row = {"Measure": label}
        row.update({c: s06[label].get(c, "") for c in columns[1:-1]})
        row[columns[-1]] = EM
        rows.append(row)
    write_table(pd.DataFrame(rows)[columns], "table2_network_size", outputs)


TABLE3_MEASURES = [
    ("mean_partners", "Mean distinct partners", lambda v: num(v, 2)),
    ("median_partners", "Median distinct partners", lambda v: num(v, 1)),
    ("isolate_share", "Isolated institutions (%)", lambda v: pct(v, 1)),
    ("n_components", "Components (all)", count),
    ("n_components_multi", "Components of two or more institutions", count),
    (
        "single_publication_component_share",
        "Components of two or more drawing all ties from one publication (%)",
        lambda v: pct(v, 1),
    ),
    ("lcc_share", "Largest-component share of all institutions (%)", lambda v: pct(v, 1)),
    (
        "lcc_share_connected",
        "Largest-component share of institutions with a partner (%)",
        lambda v: pct(v, 1),
    ),
    ("transitivity", "Transitivity (binary network)", lambda v: num(v, 3)),
]
# the measures of the compact main-text Table 3 (column headings); the full set, for every
# network variant, is Supplementary Table 30
TABLE3_COMPACT = [
    ("mean_partners", "Mean distinct partners"),
    ("median_partners", "Median distinct partners"),
    ("isolate_share", "Isolated institutions (%)"),
    ("n_components", "Components"),
    ("lcc_share", "Largest-component share (%)"),
    ("transitivity", "Transitivity"),
]
# the sensitivity rows of the compact table: the variant, its label and the window shown (s01's
# 2025 window is the main network's 2025, so its own first window is shown)
TABLE3_SENSITIVITY_ROWS = [
    ("s06_ror_only", "ROR institutions only (s06)", "2025-2025"),
    ("s03_parent", "Rolled up to the top-level ROR parent (s03)", "2025-2025"),
    ("s01", "Windows of 2019–2025 (s01)", "2019"),
    ("s02", "Without the five records of 50 or more affiliations (s02)", "2025-2025"),
    ("with_meeting_abstracts", "Meeting-abstract records added back", "2016-2019"),
]
TABLE3_LONG = "si_table30_cohesion_null_full"


def join_words(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def band_flag(changes: list[tuple[str, str, str]]) -> str:
    """The compact Table 3's note on a measure under the prespecified rule: "unchanged", or
    where its position against the null band differs from the main network's."""
    if not changes:
        return "unchanged"
    groups: dict[tuple[str, str], list[str]] = {}
    for window, main_pos, sens_pos in changes:
        groups.setdefault((main_pos, sens_pos), []).append(period_label(window))
    return "; ".join(
        f"{sens_pos} in {join_words(ws)} (main: {main_pos})"
        for (main_pos, sens_pos), ws in groups.items()
    )


def table_3(src: Sources, outputs: list[str]) -> None:
    """Table 3 in the main text, compact (one row per period of the main network, the cohesion
    measures as columns, and one row per sensitivity analysis), and its full long form, every
    measure of every network variant by window, as Supplementary Table 30."""
    net = src.csv("a3_network/network_by_window.csv")
    null = src.csv("a4_null/null_by_window.csv")
    sub = src.csv("a2_structure/subsample_summary.csv")
    mat = src.csv("a11_sensitivity/network_material_change.csv")
    plan = [
        ("period", "main", "Main (institutions)", PERIODS, None),
        ("period", "s06_ror_only", "ROR institutions only (s06)", PERIODS, "s06_ror_only"),
        (
            "period",
            "s03_parent",
            "Rolled up to the top-level ROR parent (s03)",
            PERIODS,
            "s03_parent",
        ),
        ("s01", "s01", "2019–2025 (s01)", S01_WINDOWS, "s01"),
        (
            "period",
            "s02",
            "Without the five records of 50 or more affiliations (s02)",
            PERIODS,
            "s02",
        ),
        (
            "period",
            "with_meeting_abstracts",
            "Meeting-abstract records added back",
            PERIODS[:1],
            "with_meeting_abstracts",
        ),
    ]
    fmt = {metric: f for metric, _, f in TABLE3_MEASURES}
    rows = []
    rec: dict[tuple[str, str, str], dict] = {}  # (variant, window, metric) -> values
    m_seen: set[str] = set()
    for family, variant, label, windows, sens_key in plan:
        for w in windows:
            r = one(net, family=family, variant=variant, window=w)
            for metric, name, f in TABLE3_MEASURES:
                obs = r[metric]
                v = {"obs": obs, "null": None, "pos": None, "sm": None}
                row = {
                    "Network": label,
                    "Period": period_label(w),
                    "Measure": name,
                    "Observed": f(obs),
                }
                nh = null[
                    (null["family"] == family)
                    & (null["variant"] == variant)
                    & (null["null_rows"] == "all")
                    & (null["window"] == w)
                    & (null["metric"] == metric)
                ]
                if len(nh) == 1:
                    n = nh.iloc[0]
                    row["Null mean"] = f(n["null_mean"])
                    row["Null 2.5th–97.5th"] = rng(n["band_lo"], n["band_hi"], f)
                    row["Against the null band"] = position(obs, n["band_lo"], n["band_hi"])
                    v.update(null=n, pos=row["Against the null band"])
                else:
                    row["Null mean"] = row["Null 2.5th–97.5th"] = ""
                    row["Against the null band"] = "no null model"
                sh = sub[
                    (sub["family"] == family)
                    & (sub["variant"] == variant)
                    & (sub["window"] == w)
                    & (sub["metric"] == metric)
                ]
                if len(sh) == 1:
                    s = sh.iloc[0]
                    row["Size-matched mean"] = f(s["mean"])
                    row["Size-matched 2.5th–97.5th"] = rng(s["p2_5"], s["p97_5"], f)
                    row["Size-matched m"] = count(s["m"])
                    if variant == "main":
                        m_seen.add(count(s["m"]))
                    v["sm"] = s
                else:
                    row["Size-matched mean"] = row["Size-matched 2.5th–97.5th"] = ""
                    row["Size-matched m"] = ""
                flag = ""
                v["changes"] = None
                if sens_key is not None:
                    flag = "not under the rule"
                    mh = mat[
                        (mat["sensitivity"] == sens_key)
                        & (mat["quantity"] == f"band_position:{metric}")
                        & (mat["window_sensitivity"] == w)
                    ]
                    if len(mh) == 1:
                        mm = mh.iloc[0]
                        changed = str(mm["material"]) == "True"
                        v["changes"] = (
                            [(w, mm["main_position"], mm["sensitivity_position"])]
                            if changed
                            else []
                        )
                        flag = (
                            f"changed: {mm['main_position']} in the main network, "
                            f"{mm['sensitivity_position']} here"
                            if changed
                            else "unchanged"
                        )
                row["Band position against the main network (prespecified rule)"] = flag
                rows.append(row)
                rec[(variant, w, metric)] = v
    # every size-matched draw of the main network holds 2,000 publications (stated in the
    # legend of the compact table, which shows size-matched means for the main network only;
    # the long table keeps the column, since s01's 2019 window draws fewer)
    if m_seen != {"2,000"}:
        raise ValueError(f"size-matched draws of {sorted(m_seen)} publications, not 2,000")
    write_table(pd.DataFrame(rows), TABLE3_LONG, outputs)

    # the compact main-text table
    first = "Period"
    compact = []
    for w in PERIODS:
        row = {first: f"{period_label(w)}\nnull model\nsize-matched"}
        for metric, name in TABLE3_COMPACT:
            v, f = rec[("main", w, metric)], fmt[metric]
            obs = f(v["obs"]) + (f", {v['pos']}" if v["pos"] else "")
            n = v["null"]
            null_line = (
                f"{f(n['null_mean'])} ({rng(n['band_lo'], n['band_hi'], f)})"
                if n is not None
                else EM
            )
            sm_line = f(v["sm"]["mean"]) if v["sm"] is not None else EM
            row[name] = f"{obs}\n{null_line}\n{sm_line}"
        compact.append(row)
    compact.append({first: "*Sensitivity analyses*", **{name: "" for _, name in TABLE3_COMPACT}})
    windows_of = {variant: windows for _, variant, _, windows, _ in plan}
    for variant, label, shown in TABLE3_SENSITIVITY_ROWS:
        row = {first: f"{label}\n{period_label(shown)}"}
        for metric, name in TABLE3_COMPACT:
            v, f = rec[(variant, shown, metric)], fmt[metric]
            text = f(v["obs"]) + (f", {v['pos']}" if v["pos"] else "")
            per_window = [rec[(variant, w, metric)]["changes"] for w in windows_of[variant]]
            if any(c is not None for c in per_window):  # a measure under the prespecified rule
                if any(c is None for c in per_window):
                    raise ValueError(f"{variant} {metric}: the rule covers only some windows")
                text += f"\n*{band_flag([x for c in per_window for x in c])}*"
            row[name] = text
        compact.append(row)
    write_table(pd.DataFrame(compact), "table3_cohesion_null", outputs)


def table_4(src: Sources, outputs: list[str]) -> None:
    reg = src.csv("a9_geography/who_region_by_window.csv")
    rows = []
    for p in PERIODS:
        r = reg[
            (reg["family"] == "period") & (reg["window"] == p) & (reg["denominator"] == "resolved")
        ]
        if set(r["region"]) != set(REGIONS):
            raise ValueError(f"{p}: unexpected regions {sorted(set(r['region']))}")
        top = r.sort_values(["whole", "fractional"], ascending=False).iloc[0]
        top_frac = r.sort_values("fractional", ascending=False).iloc[0]["region"]
        rows.append(
            {
                "Period": period_label(p),
                "Publications with a resolved country": count(top["n_resolved"]),
                "Leading WHO region": REGION_NAMES[top["region"]],
                "Publications (whole count)": count(top["whole"]),
                "Whole-count share, % (Wilson 95% CI)": with_ci(
                    pct(top["share_whole"]), pct(top["share_whole_lo"]), pct(top["share_whole_hi"])
                ),
                "Fractional count": num(top["fractional"], 1),
                "Fractional share, % (bootstrap 95% CI)": with_ci(
                    pct(top["share_fractional"]),
                    pct(top["share_fractional_boot_lo"]),
                    pct(top["share_fractional_boot_hi"]),
                ),
                "Leading region by fractional count": REGION_NAMES[top_frac],
            }
        )
    write_table(pd.DataFrame(rows), "table4_who_region", outputs)


def table_5(src: Sources, outputs: list[str]) -> None:
    net = src.csv("a10_funding/network_by_stratum.csv")
    sm = src.csv("a10_funding/network_by_stratum_size_matched.csv")
    meas = src.csv("a10_funding/stratum_measures.csv")
    pairs = src.csv("a13_within_between/pairs_by_window.csv")
    metrics = [
        ("density", "Density", lambda v: num(v, 4)),
        ("mean_partners", "Mean partners", lambda v: num(v, 1)),
        ("median_partners", "Median partners", lambda v: num(v, 1)),
        ("lcc_share", "Largest-component share (%)", lambda v: pct(v, 1)),
        ("transitivity", "Transitivity", lambda v: num(v, 3)),
    ]
    per_pub = [
        ("n_institutions", "Institutions"),
        ("n_units", "Units"),
        ("n_countries", "Countries"),
        ("span", "Domain span"),
    ]
    rows = []
    m_seen: set[str] = set()  # publications per size-matched draw: stated in the legend
    for variant, label in (("main", "Main"), ("s02", "Without the five large records (s02)")):
        for stratum in STRATA:
            f = one(
                net,
                stratum=stratum,
                basis="full",
                family="pooled",
                window="2016-2025",
                variant=variant,
            )
            row = {
                "Funding category": STRATUM_NAMES[stratum],
                "Analysis": label,
                "Network-series publications": count(f["n_publications_network_series"]),
            }
            for metric, name, fmt in metrics:
                s = one(
                    sm,
                    family="pooled",
                    window="2016-2025",
                    variant=variant,
                    stratum=stratum,
                    metric=metric,
                )
                row[name] = fmt(f[metric])
                # mean and percentiles in rows of their own (the table is set transposed), so
                # that no interval wraps in a portrait column
                row[f"{name}, size-matched mean"] = fmt(s["mean"])
                row[f"{name}, size-matched 2.5th–97.5th"] = rng(s["p2_5"], s["p97_5"], fmt)
                m_seen.add(count(s["m"]))
            for measure, name in per_pub:
                hit = meas[
                    (meas["family"] == "pooled")
                    & (meas["window"] == "2016-2025")
                    & (meas["stratum"] == stratum)
                    & (meas["measure"] == measure)
                ]
                if variant == "main" and len(hit) == 1:
                    h = hit.iloc[0]
                    row[f"{name} per publication, mean (95% CI)"] = with_ci(
                        num(h["mean"], 2), num(h["mean_lo"], 2), num(h["mean_hi"], 2)
                    )
                    row[f"{name} per publication, median (95% CI)"] = with_ci(
                        num(h["median"], 0), num(h["median_lo"], 0), num(h["median_hi"], 0)
                    )
                else:
                    row[f"{name} per publication, mean (95% CI)"] = EM
                    row[f"{name} per publication, median (95% CI)"] = EM
            ph = pairs[
                (pairs["family"] == "pooled")
                & (pairs["variant"] == variant)
                & (pairs["group_kind"] == "stratum")
                & (pairs["group"] == stratum)
            ]
            if len(ph) == 1:
                q = ph.iloc[0]
                row["Eligible publications (two or more units)"] = count(q["n_eligible"])
                for kind, name in (
                    ("within", "within one institution"),
                    ("between", "between institutions"),
                ):
                    row[f"With a unit pair {name}, % (Wilson 95% CI)"] = with_ci(
                        pct(q[f"share_with_{kind}"]),
                        pct(q[f"share_with_{kind}_lo"]),
                        pct(q[f"share_with_{kind}_hi"]),
                    )
            else:
                row["Eligible publications (two or more units)"] = EM
                for name in ("within one institution", "between institutions"):
                    row[f"With a unit pair {name}, % (Wilson 95% CI)"] = EM
            rows.append(row)
    if m_seen != {"1,500"}:
        raise ValueError(f"size-matched draws of {sorted(m_seen)} publications, not 1,500")
    write_table(pd.DataFrame(rows), "table5_funding", outputs)


# ---------------------------------------------------------------------------------------------


def write_manifest(path: Path, src: Sources, run_manifest: dict, outputs: list[str]) -> None:
    files = {o: sha256(ROOT / o) for o in outputs}
    path.write_text(
        json.dumps(
            {
                "script": "scripts/revision/make_figures_v7.py",
                "run": str(src.run.relative_to(ROOT)),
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


def draw_figures(run: Path, run_manifest: dict, fig_out: list[str]) -> None:
    src = Sources(run)
    src._note(run / "MANIFEST.json")
    figure_1(src, fig_out)
    figure_2(src, fig_out)
    figure_3(src, fig_out)
    figure_4(src, fig_out)
    sfigure_1(src, fig_out)
    sfigure_2(src, fig_out)
    sfigure_3(src, fig_out)
    sfigure_4(src, fig_out)
    sfigure_5(src, fig_out)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    write_manifest(FIG_DIR / "manifest.json", src, run_manifest, fig_out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run", type=Path, default=RUN_DEFAULT, help="institution-level run folder")
    ap.add_argument("--allow-label", default="validated", help="run label to accept")
    ap.add_argument(
        "--figures-only", action="store_true", help="draw the figures; leave the tables as they are"
    )
    ap.add_argument(
        "--tables-only", action="store_true", help="write the tables; leave the figures as they are"
    )
    args = ap.parse_args()
    run = args.run.resolve()
    run_manifest = json.loads((run / "MANIFEST.json").read_text())
    if run_manifest.get("label") != args.allow_label:
        raise SystemExit(f"run label is {run_manifest.get('label')!r}, not {args.allow_label!r}")
    plt.switch_backend("agg")
    style()

    fig_out: list[str] = []
    if not args.tables_only:
        draw_figures(run, run_manifest, fig_out)
    if args.figures_only:
        for o in fig_out:
            print(o)
        return

    tsrc = Sources(run)
    tsrc._note(run / "MANIFEST.json")
    tab_out: list[str] = []
    table_1(tsrc, tab_out)
    table_2(tsrc, tab_out)
    table_3(tsrc, tab_out)
    table_4(tsrc, tab_out)
    table_5(tsrc, tab_out)
    write_manifest(TAB_DIR / "manifest.json", tsrc, run_manifest, tab_out)
    for o in fig_out + tab_out:
        print(o)


if __name__ == "__main__":
    main()
