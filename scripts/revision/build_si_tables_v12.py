"""Manuscript v12: main-text Table 4, the Supplementary Tables and the supplementary numbering.

v12 reports two levels only, institutions and standardized units, in four main tables and four
figures (docs/revision/V12_BUILD_SPEC.md). This script is layered on build_si_tables_v11.py
(imported, never edited, as v11 imports v10): every value is read from the saved outputs through
the v11 builder or beside it, with the SHA-256 of each file checked against its run's manifest,
and nothing is typed in. It writes:

- main-text Table 4, tables_main/table4_sensitivity.csv, in two panels: (a) analyses that change
  the networks, (b) analyses that change interdisciplinarity. Panel b's column names are a row
  whose first cell starts with a pilcrow and a space; the 2019-2025 rows carry a dagger; no cell
  is empty and none holds a dash. Its values are those of v11's main Table 6, written without a
  plus sign, with the 2019-2025 change at the standardized-unit level and the model adjusted for
  units per publication only added. table4_sensitivity_sources.md names each row's output file,
  and table4_build_manifest.json the inputs with their SHA-256;
- twelve Supplementary Tables in the terms of the specification (expected by chance, equal-size
  samples, clustering, raw affiliation text, units per publication). Ten are v11's: the table of
  network measures by period now holds both levels, each with the values expected by chance
  (mean and 2.5th-97.5th percentiles) and in equal-size samples for the largest component and
  clustering; the table of partners, retention and entry holds institutions beside the
  standardized units; the table of pairs within and between institutions holds the share of
  publications with both kinds of pair; and the four-level table is titled as a sensitivity
  analysis (the v12 text cites these tables for both levels). Two are new: v11's
  main Table 6 as "Sensitivity analyses: settings and full results" (with one row more, 2019-2025
  at the standardized-unit level), and "Publications by WHO region and period" (all six regions,
  which replaces v11's main Table 4);
- the SI references (references_si.json and its block), found by DOI in references.json.

Numbering. Each Supplementary Table has a fixed name (cohort, network, levels, participation,
within_between, missing, grants, hand_check, labels, domains, sensitivity, regions), and its
block in supplementary_information.md stands between two lines that carry that name:

    <!-- si12:table:NAME begin (scripts/revision/build_si_tables_v12.py; do not edit by hand) -->
    <!-- si12:table:NAME end -->

A table's number is the place of its block among the table blocks of the SI, and only --renumber
changes it. The notes of the tables are written with v11's numbers (the two new tables as
Supplementary Tables 11 and 12, the new figure as Supplementary Fig. 7) and are then given the
numbers the SI holds now: a table by its name, and a figure, note or data item by words of its
title (REF_TITLES; a title that loses those words stops --check, which names them). Until
--renumber is run, v11's ten tables keep their numbers and the new ones are 11 (sensitivity) and
12 (regions), so text written against v11's numbers stays right.

By hand, before the splice, in supplementary_information.md:

1. after the last table block (in the v11 SI, after the line "<!-- si11:table10 end -->"), with
   an empty line between blocks, the lines of the two new tables (the short form is read too;
   the splice writes the long one):

    <!-- si12:table:sensitivity begin -->
    <!-- si12:table:sensitivity end -->

    <!-- si12:table:regions begin -->
    <!-- si12:table:regions end -->

2. the legend of the new figure as one paragraph that starts "**Supplementary Fig. 7 | ", with
   "four levels" or "levels of nodes" in its title (the note of the levels table cites it);
3. in the paragraph that starts "**Contents.**", the counts of what the SI holds
   ("Supplementary Figures 1–7; Supplementary Tables 1–12; ..."); --renumber --write sets
   these counts itself, and --check fails on a count that is not what the SI holds.

Commands, in this order (project Python; --dir names a copy of the manuscript folder outside
the repository, and inside the repository only manuscript_v12/ is accepted):

    PY=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3
    $PY scripts/revision/build_si_tables_v12.py
        writes tables_main/table4_sensitivity.csv with its sources and manifest,
        tables_si/tableN.md, tables_si/references.md and references_si.json; the SI is only
        read, for the numbers it holds
    $PY scripts/revision/build_si_tables_v12.py --splice
        also replaces the table blocks and the references block of the SI. A block of the v11
        SI (si11:table1 to si11:table10, si11:references) is replaced by the si12 block of the
        same table. Nothing outside the blocks is touched
    $PY scripts/revision/build_si_tables_v12.py --renumber
        reports the order of first citation of every Supplementary Figure, Table, Note and Data
        item (the main text up to the Methods, the Methods, the end matter and legends, then
        the SI), the new numbers and every citation that would change; nothing is written
    $PY scripts/revision/build_si_tables_v12.py --renumber --write
        rewrites the numbers in main_text.md, methods_main.md and supplementary_information.md
        (text outside HTML comments), puts the figure legends, table blocks, notes and data
        rows of the SI in the new order, sets the counts of the Contents paragraph, and
        splices the tables again. The three files are
        first copied to tables_si/before_renumber/<time>/, and the map is added to
        tables_si/renumbering.json. Not rewritten: HTML comments, response_letter.md, the
        figure files (figures/sfigN.png and .pdf must follow a renumbered figure), and the
        deposited files that name supplementary items
    $PY scripts/revision/build_si_tables_v12.py --check
        fails when a block, Table 4, its sources, a tables_si file or references_si.json
        differs from a fresh build; when the supplementary items are not numbered in order of
        first citation, or one is not cited in the main text, Methods or end matter
        (--si-only-ok accepts an item cited only in the SI); when a citation names an item the
        SI does not hold, or a table's note cites one; when the Contents paragraph counts
        other numbers of items; when the SI's references are not cited in order; or when an
        "[SI: ...]" placeholder is left

v7 to v11 stay reproducible: this script writes only under the folder given by --dir.
"""

import argparse
import importlib.util
import json
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
V11_BUILDER = ROOT / "scripts" / "revision" / "build_si_tables_v11.py"
V12 = ROOT / "manuscript_v12"
SCRIPT_REL = "scripts/revision/build_si_tables_v12.py"


def _load_v11():
    spec = importlib.util.spec_from_file_location("build_si_tables_v11_for_v12", V11_BUILDER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


v11 = _load_v11()
v10, v9, v8 = v11.v10, v11.v9, v11.v8
v7 = v8.v7
Inputs, frame = v11.Inputs, v11.frame
DASH, RUN_REL = v11.DASH, v11.RUN_REL
UNITS_REL, CLOSE_REL, COMMON_REL = v11.UNITS_REL, v11.CLOSE_REL, v11.COMMON_REL
PERIODS, FIRST, LAST, POOLED = v11.PERIODS, v11.FIRST, v11.LAST, v11.POOLED
n, pcv, pci, dec, rng, wl = v8.n, v8.pcv, v8.pci, v8.dec, v8.rng, v8.wl
one, period_label, join_years = v11.one, v11.period_label, v11.join_years
MINUS, EN = v8.MINUS, v8.EN
DAGGER = "†"
SECOND_HEADER = "¶ "
MAIN_TABLES, MAIN_FIGURES = 4, 4  # the main text of v12: Tables 1-4 and Figs. 1-4
SI_NAME = "supplementary_information.md"


# --------------------------------------------------------------------------------------------
# The manuscript folder


@dataclass(frozen=True)
class Folder:
    """The files of one manuscript folder: manuscript_v12/, or a copy of it elsewhere."""

    root: Path

    def __post_init__(self) -> None:
        root = self.root.resolve()
        if root != V12.resolve() and root.is_relative_to(ROOT.resolve()):
            # fault this guards against: a v12 build writing into manuscript_v11/ or a frozen path
            raise SystemExit(f"{self.root}: inside the repository only manuscript_v12/ is written")

    @property
    def si(self) -> Path:
        return self.root / SI_NAME

    @property
    def main_text(self) -> Path:
        return self.root / "main_text.md"

    @property
    def methods(self) -> Path:
        return self.root / "methods_main.md"

    @property
    def refs_main(self) -> Path:
        return self.root / "references.json"

    @property
    def refs_si(self) -> Path:
        return self.root / "references_si.json"

    @property
    def tables_si(self) -> Path:
        return self.root / "tables_si"

    @property
    def table4(self) -> Path:
        return self.root / "tables_main" / "table4_sensitivity.csv"

    @property
    def table4_sources(self) -> Path:
        return self.root / "tables_main" / "table4_sensitivity_sources.md"

    @property
    def table4_manifest(self) -> Path:
        return self.root / "tables_main" / "table4_build_manifest.json"

    def rel(self, p: Path) -> str:
        """A path for messages and manifests: from the repository root, or from the folder."""
        p = p.resolve()
        if p.is_relative_to(ROOT.resolve()):
            return str(p.relative_to(ROOT.resolve()))
        return f"{self.root.name}/{p.relative_to(self.root.resolve())}"


# --------------------------------------------------------------------------------------------
# Words and number forms of v12

PLUS = re.compile(r"\+(?=\d)")


def unsigned(cell: str) -> str:
    """A v11 cell without the plus sign of positive numbers; the minus sign (U+2212) stays:
    "+2.9 (+0.2 to +5.6)" as "2.9 (0.2 to 5.6)"."""
    return PLUS.sub("", str(cell))


# words the specification retires from display text (section 1), with what replaces them
RETIRED = [
    (re.compile(r"null[- ]models?", re.I), "expected by chance"),
    (re.compile(r"size-matched|samples? of equal size|common size", re.I), "equal-size samples"),
    (re.compile(r"paper size", re.I), "units per publication"),
    (re.compile(r"affiliation units?\b", re.I), "standardized units, then units"),
    (re.compile(r"affiliation[- ]strings?", re.I), "raw affiliation text"),
    (re.compile(r"(?<!raw )(?<!raw-)affiliation[- ]texts?\b", re.I), "raw affiliation text"),
    (re.compile(r"\bLCC\b"), "largest component"),
    (re.compile(r"largest connected component", re.I), "largest component"),
    (re.compile(r"\bprimary (?:analysis|row|level)s?\b|co-primary", re.I), "main analysis"),
    (re.compile(r"\bunits \(units\)", re.I), "units"),
    # v12 (30 Nov 2026): the labeling protocol and the checking model, not "the AI"
    (
        re.compile(r"\bAI (?:reader|pass(?:es)?|vs)\b|\bthe AI(?:'s)?(?! and)\b"),
        "the labeling protocol / the checking model",
    ),
]
CLUSTERING = re.compile(r"(?<![Ll]ocal )[Cc]lustering")
GLOSS = " (transitivity)"


def check_terms(text: str, where: str) -> None:
    """Fail on a retired word, on "transitivity" outside the gloss "clustering (transitivity)",
    and when the first "clustering" of an item (titles, headers, rows and notes in reading order)
    does not carry that gloss or a later one repeats it."""
    for pat, use in RETIRED:
        m = pat.search(text)
        if m:
            raise SystemExit(f'{where}: "{m.group(0)}" is retired in v12; use "{use}"')
    hits = list(CLUSTERING.finditer(text))
    glossed = [m for m in hits if text.startswith(GLOSS, m.end())]
    if len(re.findall("transitivity", text, re.I)) != len(glossed):
        raise SystemExit(f'{where}: "transitivity" outside "clustering (transitivity)"')
    if hits and (len(glossed) != 1 or glossed[0] is not hits[0]):
        raise SystemExit(
            f'{where}: "clustering (transitivity)" on first use in an item, then "clustering"'
        )


MAIN_POINTER = re.compile(r"[Mm]ain-text (Tables?|Figs?\.) (\d+)")


def check_main_pointers(text: str, where: str) -> None:
    """A pointer to a main table or figure names one the v12 main text holds (fault: "main-text
    Table 6" left in a note after the main tables became four)."""
    for m in MAIN_POINTER.finditer(text):
        top = MAIN_TABLES if m.group(1).startswith("Table") else MAIN_FIGURES
        if not 1 <= int(m.group(2)) <= top:
            raise SystemExit(f"{where}: {m.group(0)!r} is not a display item of v12")
    for m in re.finditer(r"(?<![Mm]ain-text )(?<!Supplementary )\b(?:Tables?|Figs?\.) \d", text):
        # fault of v10: inside the SI, a bare "Table 3" reads as Supplementary Table 3
        raise SystemExit(f"{where}: {m.group(0)!r} names neither the main text nor the SI")


# --------------------------------------------------------------------------------------------
# Reading the runs


def level_frame(inp: Inputs, run_rel: str, rel: str, level: str | None) -> pd.DataFrame:
    """A file of a run folder (SHA-256 checked against the run's manifest, window columns kept
    as text), cut to one level of nodes when the file holds several."""
    p = v11.run_file(inp, run_rel, rel)
    head = pd.read_csv(p, nrows=0).columns
    df = pd.read_csv(p, dtype={c: str for c in v7.STR_COLS if c in head})
    if level is not None and "level" in df.columns:
        df = df[df["level"] == level].drop(columns="level")
        if df.empty:
            raise SystemExit(f"{run_rel}/{rel}: no rows of level {level!r}")
    return df


def sample_sizes(inp: Inputs, run_rel: str, level: str | None) -> dict[str, tuple[int, int]]:
    """family -> (publications per equal-size sample, samples), from the run's windows."""
    win = level_frame(inp, run_rel, "a2_structure/windows.csv", level)
    win = win[win["stratum"].isna() & win["family"].isin(["period", "s01"])]
    win = win[win["variant"].isin(["main", "s01"])]
    out = {}
    for fam, d in win.groupby("family"):
        m, reps = {int(x) for x in d["m"]}, {int(x) for x in d["n_repeats"]}
        if len(m) != 1 or len(reps) != 1:
            raise SystemExit(f"{run_rel}: the equal-size samples of {fam} differ between windows")
        out[fam] = (m.pop(), reps.pop())
    return out


def windows_2019(inp: Inputs, run_rel: str, level: str | None) -> list[str]:
    """The five windows of the 2019-2025 analysis, in order."""
    win = level_frame(inp, run_rel, "a2_structure/windows.csv", level)
    win = win[(win["family"] == "s01") & win["stratum"].isna()].sort_values("start_year")
    wins = list(win["window"])
    if len(wins) != len(PERIODS) or wins[0] != "2019" or wins[-1] != "2025":
        raise SystemExit(f"{run_rel}: the 2019-2025 windows are {wins}")
    return wins


def position_words(lcc: dict[str, str], tr: dict[str, str], windows: list[str], noun: str) -> str:
    """Where the largest component and clustering lie against the range expected by chance, over
    the periods (or the 2019-2025 windows): v11's position_text with v12's word for transitivity
    and the windows named (fault of v9: "in 3 of 5" hid which periods and in which direction)."""
    if list(lcc) != windows or list(tr) != windows:
        raise SystemExit(f"positions: not one per {noun}")
    if all(v == "below" for v in lcc.values()) and all(v == "above" for v in tr.values()):
        return f"Largest component below, clustering above, every {noun}"
    words = {"inside": "inside the range", "below": "below", "above": "above"}

    def part(name: str, pos: dict[str, str], want: str) -> str:
        k = sum(v == want for v in pos.values())
        if k == len(windows):
            return f"{name} {want}, every {noun}"
        others = []
        for other in ("below", "inside", "above"):
            ps = [period_label(w) for w in windows if pos[w] == other]
            if other != want and ps:
                others.append(f"{words[other]} in {join_years(ps)}")
        return f"{name} {want} in {k} of {len(windows)} {noun}s ({'; '.join(others)})"

    return f"{part('Largest component', lcc, 'below')}; {part('clustering', tr, 'above')}"


def change_cell(d: pd.Series) -> str:
    """A change in equal-size samples in percentage points, with its 2.5th-97.5th percentiles."""
    return unsigned(v8.points(d["mean_difference"], d["p2_5"], d["p97_5"]))


def window_cells(
    inp: Inputs,
    run_rel: str,
    level: str | None,
    family: str,
    variant: str,
    windows: list[str],
    noun: str,
) -> dict[str, str]:
    """The largest component in the last window, the positions against the range expected by
    chance and the change in equal-size samples from the first to the last window, for one level
    of one run and one family of windows (v11's network_cells, which reads only the periods)."""
    net = level_frame(inp, run_rel, "a3_network/network_by_window.csv", level)
    null = level_frame(inp, run_rel, "a4_null/null_by_window.csv", level)
    diffs = level_frame(inp, run_rel, "a2_structure/subsample_differences.csv", level)
    pos = {}
    for metric in ("lcc_share", "transitivity"):
        pos[metric] = {
            w: v11.position_of(
                one(
                    null,
                    family=family,
                    variant=variant,
                    null_rows="all",
                    window=w,
                    metric=metric,
                )
            )
            for w in windows
        }
    d = one(
        diffs,
        family=family,
        variant=variant,
        window_from=windows[0],
        window_to=windows[-1],
        metric="lcc_share",
    )
    lcc = one(net, family=family, variant=variant, window=windows[-1])["lcc_share"]
    return {
        S_LCC: pcv(lcc),
        S_POS: position_words(pos["lcc_share"], pos["transitivity"], windows, noun),
        S_CHANGE: change_cell(d),
    }


# --------------------------------------------------------------------------------------------
# Sensitivity analyses: the full table (a Supplementary Table) and main-text Table 4

S_CATEGORY, S_ANALYSIS, S_WHY = "Category", "Analysis", "Why it was done"
S_NODES, S_PUBS, S_DOMAINS = "Network nodes", "Publications and years", "Domains"
S_LCC = "In the largest component in 2025, %"
S_POS = "Largest component and clustering (transitivity) against the range expected by chance"
S_CHANGE = (
    "Change in the largest-component share from 2016–2019 to 2025 in equal-size samples, "
    "percentage points (2.5th–97.5th percentiles)"
)
S_OR = "Interdisciplinarity, odds ratio per year (95% CI)"
S_DIFF = "Difference between 2025 and 2016, percentage points (95% CI)"
S_SETTINGS = [S_NODES, S_PUBS, S_DOMAINS]
S_RESULTS = [S_LCC, S_POS, S_CHANGE, S_OR, S_DIFF]
S_COLUMNS = [S_CATEGORY, S_ANALYSIS, S_WHY, *S_SETTINGS, *S_RESULTS]
# v11 column -> v12 column
COLUMN_NAMES = {
    v11.T6_CATEGORY: S_CATEGORY,
    v11.T6_ANALYSIS: S_ANALYSIS,
    v11.T6_WHY: S_WHY,
    v11.T6_NODES: S_NODES,
    v11.T6_PUBS: S_PUBS,
    v11.T6_DOMAINS: S_DOMAINS,
    v11.T6_LCC: S_LCC,
    v11.T6_POS: S_POS,
    v11.T6_SM: S_CHANGE,
    v11.T6_OR: S_OR,
    v11.T6_DIFF: S_DIFF,
}

S_MAIN_INST = "Institutions, main analysis"
S_MAIN_UNITS = "Standardized units, main analysis"
S_ROR = "Institutions with a ROR record only"
S_PARENT = "Institutions merged into their parent organization"
S_RAW = "Raw affiliation text as nodes"
S_INST_DOMAIN = "Institution × domain as nodes"
S_CLOSE = "Standardized units, close pairs merged"
S_2019 = "2019–2025 only"
S_2019_UNITS = "Standardized units, 2019–2025 only"
S_LARGE = "Without the five publications with 50 or more affiliations"
S_RETRACTED = "Without retracted publications"
S_MEETING = "With the four meeting-abstract collections added back"
S_NO_UNS = 'Without units coded "unit not specified"'
S_UNS_HEALTH = (
    '"Unit not specified" units at healthcare institutions counted as general and internal medicine'
)
S_13_V11 = "13 broader labels used in an initial version of this analysis"
S_13 = "13 broader labels used in the earlier version of this analysis"
S_MERGED = "Merged specialties"
S_EIGHT = "Eight analysis groups"
# v11 row -> v12 row, in v11's order; the rows of v11's Table 6 must be exactly these
ROW_NAMES = {
    v11.PRIMARY_INSTITUTIONS: S_MAIN_INST,
    v11.PRIMARY_UNITS: S_MAIN_UNITS,
    "ROR institutions only": S_ROR,
    S_PARENT: S_PARENT,
    v11.AFFILIATION_STRINGS: S_RAW,
    v11.INSTITUTION_DOMAIN: S_INST_DOMAIN,
    v11.CLOSE_MERGED: S_CLOSE,
    S_2019: S_2019,
    S_LARGE: S_LARGE,
    S_RETRACTED: S_RETRACTED,
    S_MEETING: S_MEETING,
    S_NO_UNS: S_NO_UNS,
    S_UNS_HEALTH: S_UNS_HEALTH,
    S_13_V11: S_13,
    S_MERGED: S_MERGED,
    S_EIGHT: S_EIGHT,
}
CATEGORY_NAMES = {"Primary analysis": "Main analysis"}
MAIN_CATEGORY = "Main analysis"
AS_MAIN = "As the main analysis; does not depend on the nodes"
AS_2019 = "As 2019–2025 only; does not depend on the nodes"
# cells of v11's Table 6 reworded for v12; each must be found exactly once
CELL_TEXT = {
    S_WHY: {
        v11.PRIMARY_WHY[v11.PRIMARY_INSTITUTIONS]: (
            "Shows where collaboration is hosted; the comparison for the other rows"
        ),
        v11.PRIMARY_WHY[v11.PRIMARY_UNITS]: (
            "Shows where collaboration is carried out; the comparison for the two other "
            "standardized-unit rows"
        ),
    },
    S_NODES: {
        "Affiliation texts, each distinct text one node": (
            "Raw affiliation text: each distinct text is one node"
        ),
    },
}
WHY_2019_UNITS = "Repeats 2019–2025 only with standardized units as nodes"
FROM_2019 = {S_2019, S_2019_UNITS}
UNITS_ONLY = "Adjusted for units per publication only"


def expected_dashes() -> set[tuple[str, str]]:
    """(analysis, column) of every dash of the full table: v11's, under the v12 names."""
    return {(ROW_NAMES[a], COLUMN_NAMES[c]) for a, c in v11.expected_dashes()}


def units_only_model(inp: Inputs) -> tuple[str, str]:
    """The odds ratio per year and the difference between 2025 and 2016 of the model adjusted
    for units per publication only, the comparison for the sensitivity rows of panel b."""
    u = inp.json("a6_size_units_only/trend.json")
    diff = v8.points(
        u["standardized_diff_last_minus_first"],
        u["standardized_diff_boot_lo"],
        u["standardized_diff_boot_hi"],
    )
    return v8.trend_odds(u), unsigned(diff)


def sensitivity_full(inp: Inputs) -> tuple[pd.DataFrame, dict]:
    """v11's main Table 6 in the terms of v12 (every value kept, positive numbers without the
    plus sign), with the 2019-2025 analysis at the standardized-unit level as a row of its own,
    and the facts its note and Table 4 need. Computed once for a set of inputs, so that Table 4
    and the Supplementary Table are read from one table."""
    if getattr(inp, "sensitivity_v12", None) is None:
        inp.sensitivity_v12 = _sensitivity_full(inp)
    df, facts = inp.sensitivity_v12
    return df.copy(), dict(facts)


def _sensitivity_full(inp: Inputs) -> tuple[pd.DataFrame, dict]:
    t11, _ = v11.main_table6(inp)
    if list(t11.columns) != list(COLUMN_NAMES) or list(t11[v11.T6_ANALYSIS]) != list(ROW_NAMES):
        raise SystemExit("sensitivity table: the rows or columns of v11's Table 6 have changed")
    used = {col: dict.fromkeys(texts, 0) for col, texts in CELL_TEXT.items()}
    sizes = sample_sizes(inp, RUN_REL, None)
    if sample_sizes(inp, UNITS_REL, "standardized_units") != sizes:
        raise SystemExit("equal-size samples: the unit-level run uses other sizes")
    rows = []
    for _, r in t11.iterrows():
        row = {COLUMN_NAMES[c]: str(r[c]) for c in t11.columns}
        row[S_CATEGORY] = CATEGORY_NAMES.get(row[S_CATEGORY], row[S_CATEGORY])
        row[S_ANALYSIS] = ROW_NAMES[row[S_ANALYSIS]]
        for col, texts in CELL_TEXT.items():
            if row[col] in texts:
                used[col][row[col]] += 1
                row[col] = texts[row[col]]
        if row[S_POS] != DASH:
            row[S_POS], k = re.subn(r"\btransitivity\b", "clustering", row[S_POS])
            if k != 1 or "the band" in row[S_POS].replace("inside the band", ""):
                raise SystemExit(f"sensitivity table: position of {row[S_ANALYSIS]!r} has changed")
            row[S_POS] = row[S_POS].replace("inside the band", "inside the range")
        row[S_CHANGE] = unsigned(row[S_CHANGE])
        for col in (S_OR, S_DIFF):
            row[col] = AS_MAIN if row[col] == v11.AS_PRIMARY else unsigned(row[col])
        rows.append(row)
        if row[S_ANALYSIS] == S_2019:
            units = next(x for x in rows if x[S_ANALYSIS] == S_MAIN_UNITS)
            wins = windows_2019(inp, UNITS_REL, "standardized_units")
            if windows_2019(inp, RUN_REL, None) != wins:
                raise SystemExit("2019-2025 windows differ between the two runs")
            rows.append(
                {
                    S_CATEGORY: row[S_CATEGORY],
                    S_ANALYSIS: S_2019_UNITS,
                    S_WHY: WHY_2019_UNITS,
                    S_NODES: units[S_NODES],
                    S_PUBS: row[S_PUBS],
                    S_DOMAINS: row[S_DOMAINS],
                    **window_cells(
                        inp, UNITS_REL, "standardized_units", "s01", "s01", wins, "window"
                    ),
                    S_OR: AS_2019,
                    S_DIFF: AS_2019,
                }
            )
    for col, counts in used.items():
        for old, k in counts.items():
            if k != 1:
                raise SystemExit(f"sensitivity table: {old!r} is {k} cells of {col!r}, not one")
    df = frame(rows)[S_COLUMNS]
    or_only, diff_only = units_only_model(inp)
    facts = {
        "units_only_or": or_only,
        "units_only_diff": diff_only,
        "m_period": sizes["period"][0],
        "m_2019": sizes["s01"][0],
        "samples": sizes["period"][1],
        "windows_2019": [period_label(w) for w in windows_2019(inp, RUN_REL, None)],
    }
    if sizes["s01"][1] != sizes["period"][1]:
        raise SystemExit("equal-size samples: the 2019-2025 windows use another number of draws")
    check_full(df)
    return df, facts


def check_full(df: pd.DataFrame) -> None:
    got = {(r[S_ANALYSIS], c) for _, r in df.iterrows() for c in S_RESULTS if r[c] == DASH}
    if got != expected_dashes():
        raise SystemExit(
            "sensitivity table: the dashes differ from those the note names: "
            f"extra {sorted(got - expected_dashes())}, missing {sorted(expected_dashes() - got)}"
        )
    if list(df[S_ANALYSIS][:2]) != [S_MAIN_INST, S_MAIN_UNITS]:
        raise SystemExit("sensitivity table: the two main rows are not first")
    if list(df[S_CATEGORY][:2]) != [MAIN_CATEGORY] * 2 or MAIN_CATEGORY in set(df[S_CATEGORY][2:]):
        raise SystemExit("sensitivity table: the main analysis is not the first two rows")
    cells = " ".join(map(str, df.to_numpy().ravel()))
    if v11.ANALYSIS_CODE.search(cells):
        raise SystemExit("sensitivity table holds an analysis code")
    if "+" in " ".join(map(str, df[[S_CHANGE, S_DIFF]].to_numpy().ravel())):
        raise SystemExit("sensitivity table: a positive number carries a plus sign")
    by = df.set_index(S_ANALYSIS)
    nodes_only = [S_MAIN_UNITS, S_INST_DOMAIN, S_CLOSE]
    if (by.loc[nodes_only, [S_OR, S_DIFF]] != AS_MAIN).to_numpy().any() or (
        by.loc[S_2019_UNITS, [S_OR, S_DIFF]] != AS_2019
    ).any():
        raise SystemExit("sensitivity table: a row that changes only the nodes reports a result")


T4_A_HEAD = [
    "a, Network connectivity",
    S_LCC,
    "Change from 2016–2019 to 2025 in equal-size samples, percentage points "
    "(2.5th–97.5th percentiles)",
]
T4_B_HEAD = [
    "b, Interdisciplinarity (publications spanning three or more domains)",
    "Odds ratio per year (95% CI)",
    S_DIFF,
]
# (row of Table 4, row of the full table)
T4_A_ROWS = [
    (S_MAIN_INST, S_MAIN_INST),
    (S_ROR, S_ROR),
    (S_PARENT, S_PARENT),
    ("Institutions, without the five publications with 50 or more affiliations", S_LARGE),
    ("Institutions, 2019–2025 only", S_2019),
    (S_MAIN_UNITS, S_MAIN_UNITS),
    (S_CLOSE, S_CLOSE),
    (S_2019_UNITS, S_2019_UNITS),
    (S_INST_DOMAIN, S_INST_DOMAIN),
    (S_RAW, S_RAW),
]
T4_B_ROWS = [
    ("Main analysis (adjusted for units and institutions per publication)", S_MAIN_INST),
    (UNITS_ONLY, UNITS_ONLY),
    (S_2019, S_2019),
    (S_LARGE, S_LARGE),
    (S_RETRACTED, S_RETRACTED),
    (S_NO_UNS, S_NO_UNS),
    (S_UNS_HEALTH, S_UNS_HEALTH),
    ("13 broader labels", S_13),
    (S_MERGED, S_MERGED),
    (S_EIGHT, S_EIGHT),
]
NUMBER = rf"{MINUS}?\d+\.\d+"
# a hyphen standing for a minus sign (U+2212) or for the en dash of a range of numbers or years
HYPHEN = re.compile(r"(?:^|[\s(])-\d|\d-\d")
T4_FORMS = {
    "share": re.compile(r"\d+\.\d"),
    "points": re.compile(rf"{NUMBER} \({NUMBER} to {NUMBER}\){DAGGER}?"),
    "odds": re.compile(rf"\d\.\d{{3}} \(\d\.\d{{3}}{EN}\d\.\d{{3}}\)"),
}


def main_table4(full: pd.DataFrame, facts: dict) -> pd.DataFrame:
    """Main-text Table 4: panel a under the header row, panel b under a second header row (its
    first cell starts with the pilcrow). Every value is a cell of the full table, or the model
    adjusted for units per publication only; the dagger marks a change or difference measured
    from 2019. A row without both values is left out (no empty cell, no dash)."""
    by = full.set_index(S_ANALYSIS)
    rows = []
    for label, src in T4_A_ROWS:
        mark = DAGGER if src in FROM_2019 else ""
        rows.append([label, by.loc[src, S_LCC], by.loc[src, S_CHANGE] + mark])
    rows.append([SECOND_HEADER + T4_B_HEAD[0], *T4_B_HEAD[1:]])
    for label, src in T4_B_ROWS:
        if src == UNITS_ONLY:
            odds, diff = facts["units_only_or"], facts["units_only_diff"]
        else:
            odds, diff = by.loc[src, S_OR], by.loc[src, S_DIFF]
        rows.append([label, odds, diff + (DAGGER if src in FROM_2019 else "")])
    df = pd.DataFrame(rows, columns=T4_A_HEAD)
    check_table4(df)
    return df


def check_table4(df: pd.DataFrame) -> None:
    """Three columns, two panels, every cell a value of its column's form, the dagger on the
    2019-2025 rows only."""
    if list(df.columns) != T4_A_HEAD:
        raise SystemExit("Table 4: header row")
    second = [i for i, v in enumerate(df.iloc[:, 0]) if str(v).startswith(SECOND_HEADER)]
    if second != [len(T4_A_ROWS)] or list(df.iloc[second[0]]) != [
        SECOND_HEADER + T4_B_HEAD[0],
        *T4_B_HEAD[1:],
    ]:
        raise SystemExit("Table 4: the second header row is not where panel b starts")
    forms = {"a": ("share", "points"), "b": ("odds", "points")}
    for i, row in enumerate(df.itertuples(index=False)):
        if i == second[0]:
            continue
        label, *values = (str(v) for v in row)
        if label.startswith(("§", "¶")) or not label.strip():
            raise SystemExit(f"Table 4, row {i + 1}: label")
        for v, form in zip(values, forms["a" if i < second[0] else "b"], strict=True):
            if not T4_FORMS[form].fullmatch(v):
                raise SystemExit(f"Table 4, {label!r}: {v!r} is not a value of this column")
        from_2019 = S_2019 in label
        if any(DAGGER in v for v in values[:-1]) or values[-1].endswith(DAGGER) != from_2019:
            raise SystemExit(f"Table 4, {label!r}: the dagger marks the 2019–2025 rows only")
    cells = [*df.columns, *map(str, df.to_numpy().ravel())]
    for text in cells:
        if HYPHEN.search(text):
            raise SystemExit(f"Table 4: a hyphen for a minus sign or an en dash in {text!r}")
    check_terms(" ".join(cells), "Table 4")


def csv_text(df: pd.DataFrame) -> str:
    return df.to_csv(index=False, lineterminator="\n")


def row_outputs() -> dict[str, str]:
    """The output behind each row of the full table (the tables themselves name no code)."""
    code9 = {label: code for label, code, _ in v9.MAIN_T6_ROWS}
    out = {}
    for _cat, analysis, label9, _why, _settings in v10.T6_ROWS:
        name = v11.PRIMARY_INSTITUTIONS if analysis == "Primary analysis" else analysis
        out[ROW_NAMES[name]] = f"{RUN_REL}: {v9.MAIN_T6_OUTPUTS[code9[label9]]}"
    same = (
        "a3_network/network_by_window.csv (2025 lcc_share), a4_null/null_by_window.csv "
        "(lcc_share and transitivity against band_lo and band_hi) and "
        "a2_structure/subsample_differences.csv (lcc_share)"
    )
    out[S_MAIN_UNITS] = f"{UNITS_REL}: level standardized_units, family period, in {same}"
    out[S_INST_DOMAIN] = f"{UNITS_REL}: level institution_domain, family period, in {same}"
    out[S_CLOSE] = (
        f"{CLOSE_REL}: level standardized_units_close_merged, family period, in {same}; "
        "close_merge/summary.json"
    )
    out[S_2019_UNITS] = (
        f"{UNITS_REL}: level standardized_units, family s01 (windows 2019 to 2025), in {same}"
    )
    out[S_RAW] += (
        f"; {UNITS_REL}: level affiliation_text, family period, in "
        "a2_structure/subsample_differences.csv (lcc_share, 2016-2019 to 2025)"
    )
    out[UNITS_ONLY] = f"{RUN_REL}: a6_size_units_only/trend.json"
    return out


def table4_sources(t4: pd.DataFrame, full: pd.DataFrame, facts: dict) -> str:
    outputs = row_outputs()
    windows = facts["windows_2019"]
    lines = [
        "# Main-text Table 4: sources",
        "",
        f"Written by `{SCRIPT_REL}`. Every value is computed as v11's main Table 6 computed it "
        "(`scripts/revision/build_si_tables_v11.py`, `main_table6`, which reads the v8 builder's "
        "`table6_sensitivity` and the unit-level runs) and is written without the plus sign of "
        "positive numbers. Two values were not cells of v11's Table 6: the change at the "
        f'standardized-unit level on 2019–2025 only ("{S_2019_UNITS}"), read from the '
        f'unit-level run as the other unit-level rows are, and the row "{UNITS_ONLY}", which '
        "v11 gave in the legend. The Supplementary Table of settings and full results "
        "(`tables_si/`, name `sensitivity`) holds every row with its settings.",
        "",
        "Facts for the legend, each read from the outputs:",
        "",
        f"- Equal-size samples: {n(facts['samples'])} samples of {n(facts['m_period'])} "
        "publications per period.",
        f"- {DAGGER} rows: the change (panel a) or the difference (panel b) is measured from "
        f"2019, over the windows {', '.join(windows[:-1])} and {windows[-1]}, in "
        f"{n(facts['samples'])} equal-size samples of {n(facts['m_2019'])} publications per "
        "window; the odds ratio of the 2019–2025 row of panel b is fitted on 2019–2025.",
        "- Panel b: every row after the first is fitted with the adjustment for units per "
        "publication only (the second row); the first row also adjusts for institutions per "
        "publication.",
        f'- Left out of the table: "{S_MEETING}" (no change in equal-size samples was computed; '
        f"its largest component in 2025 is {full.set_index(S_ANALYSIS).loc[S_MEETING, S_LCC]}%, "
        "as in the main analysis, because the collections change only 2016–2019).",
        "",
        "Each row's output:",
        "",
        "| Panel | Row | Row of the full table | Output |",
        "| --- | --- | --- | --- |",
    ]
    for panel, table_rows in (("a", T4_A_ROWS), ("b", T4_B_ROWS)):
        for label, src in table_rows:
            lines.append(f"| {panel} | {label} | {src} | {outputs[src]} |")
    lines += [
        "",
        "<!-- source: "
        f"{RUN_REL}/a11_sensitivity/summary.csv and summary_deferred.csv (odds ratio: exp of "
        "the log odds and its bounds); a11_sensitivity/network_material_change.csv; "
        "a4_null/null_by_window.csv; a3_network/network_by_window.csv; "
        "a2_structure/subsample_differences.csv and windows.csv; a6_size/trend.json; "
        f"a6_size_units_only/trend.json; {UNITS_REL}/a3_network/network_by_window.csv, "
        "a4_null/null_by_window.csv, a2_structure/subsample_differences.csv and windows.csv; "
        f"{CLOSE_REL}/a3_network/network_by_window.csv, a4_null/null_by_window.csv and "
        "a2_structure/subsample_differences.csv -->",
        "",
    ]
    if len(t4) != len(T4_A_ROWS) + len(T4_B_ROWS) + 1:
        raise SystemExit("Table 4: row count")
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------
# Supplementary Tables


@dataclass
class SITable:
    """A Supplementary Table under its fixed name; its notes cite supplementary items by their
    v11 numbers (the new tables as 11 and 12, the new figure as 7), which render() replaces by
    the numbers the SI holds."""

    slug: str
    title: str
    df: pd.DataFrame
    caption: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)


# v11 number (11 and 12: the tables new in v12) -> fixed name
BASE_TABLES = {
    1: "cohort",
    2: "network",
    3: "levels",
    4: "participation",
    5: "within_between",
    6: "missing",
    7: "grants",
    8: "hand_check",
    9: "labels",
    10: "domains",
    11: "sensitivity",
    12: "regions",
}
SLUG_BASE = {slug: num for num, slug in BASE_TABLES.items()}
NEW_TABLES = ["sensitivity", "regions"]
AS_LISTED = "as listed (before standardization)"
FULL = "full period"
BY_CHANCE = "expected by chance, mean (2.5th–97.5th percentiles)"
EQUAL_SIZE = "equal-size samples, mean (2.5th–97.5th percentiles)"
OBS, NULL, SM = v8.OBS, v8.NULL, v8.SM
KIND_WORDS = {OBS: FULL, NULL: BY_CHANCE, SM: EQUAL_SIZE}
COUNT_METRICS = v8.COUNT_METRICS | {"n_rows", "n_nodes"}


def inherited(inp: Inputs) -> dict[int, object]:
    """v11's Supplementary Tables that v12 keeps with their rows, by v11 number."""
    by = {t.number: t for t in v11.renumbered_v10_tables(inp)}
    by[8] = v11.table8_hand_check(inp)
    return by


def kept(t: object, slug: str, pairs: list[tuple[str, str]] | None = None, **changes) -> SITable:
    """A v11 table under its name, its note reworded (each phrase must occur exactly once)."""
    if t.number != SLUG_BASE[slug]:
        raise SystemExit(f"table {slug!r}: v11's table came out as number {t.number}")
    if pairs:
        t = v10.reword(t, pairs)
    return SITable(
        slug,
        changes.get("title", t.title),
        changes.get("df", t.df),
        list(t.caption),
        list(t.sources) + changes.get("sources", []),
    )


def table_cohort(inp: Inputs, old: dict) -> SITable:
    return kept(old[1], "cohort")


# rows of the table of network measures: (label, metric, kinds); {n}, {ns} and {Ns} are the
# level's noun, and NODES its count of nodes
NODES = "nodes"
NETWORK_ROWS = [
    ("Publications with at least one {n}", "n_rows", (OBS,)),
    ("{count}", NODES, (OBS, SM)),
    ("Ties", "n_edges", (OBS, SM)),
    ("Mean partners per {n}", "mean_partners", (OBS, NULL, SM)),
    ("{Ns} with no partner, %", "isolate_share", (OBS, NULL, SM)),
    ("In the largest component, % of {ns}", "lcc_share", (OBS, NULL, SM)),
    ("Clustering", "transitivity", (OBS, NULL, SM)),
    ("Connected components", "n_components", (OBS, NULL, SM)),
    ("Components of two or more {ns}", "n_components_multi", (OBS,)),
    (
        "Components of two or more {ns} whose ties all come from one publication, %",
        "single_publication_component_share",
        (OBS,),
    ),
    ("Mean local clustering", "mean_local_clustering", (OBS, NULL)),
    ("Ties formed on two or more publications, %", "repeat_edge_share", (OBS, NULL)),
]
# (level of the run file or None, block label, nouns, column of the node count, run)
NETWORK_LEVELS = [
    (
        None,
        "Institutions",
        {"n": "institution", "ns": "institutions", "Ns": "Institutions", "count": "Institutions"},
        "n_institutions",
        RUN_REL,
    ),
    (
        "standardized_units",
        "Standardized units",
        {"n": "unit", "ns": "units", "Ns": "Units", "count": "Standardized units"},
        "n_nodes",
        UNITS_REL,
    ),
]


def measure_value(metric: str, v: object) -> str:
    return n(v) if metric in COUNT_METRICS else v8.fmt_value(metric, v)


def places_of(metric: str) -> tuple[int, float]:
    """(decimal places, scale) with which v8 prints a measure that is not a count."""
    if metric in v8.SHARE_METRICS:
        return 1, 100.0
    return (2 if metric == "mean_partners" else 3), 1.0


def extra_places(metric: str, bounds: list[tuple[float, float]]) -> int:
    """How many decimal places beyond v8's a row needs for the two percentiles of every period
    to print apart: 0, 1 or at most 2 (fault: at the unit level the randomized networks barely
    move the mean number of partners, and the row read "5.49 (5.49–5.49)")."""
    if metric in COUNT_METRICS:
        return 0
    places, scale = places_of(metric)
    for extra in range(2):
        if all(
            dec(float(lo) * scale, places + extra) != dec(float(hi) * scale, places + extra)
            for lo, hi in bounds
        ):
            return extra
    return 2


def with_range(metric: str, v: object, lo: object, hi: object, extra: int = 0) -> str:
    """A mean with its 2.5th-97.5th percentiles, as v8 prints them, or with extra decimal
    places for all three numbers."""
    if metric in COUNT_METRICS:
        return f"{n(v)} ({rng(lo, hi, 0)})"
    if extra == 0:
        return f"{v8.fmt_value(metric, v)} ({v8.fmt_band(metric, lo, hi)})"
    places, scale = places_of(metric)
    mean, a, b = (dec(float(x) * scale, places + extra) for x in (v, lo, hi))
    return f"{mean} ({a}{' to ' if float(lo) < 0 or float(hi) < 0 else EN}{b})"


def randomized_networks(inp: Inputs, run_rel: str, level: str | None) -> int:
    """The number of randomized networks drawn for each period of one level of one run."""
    nl = level_frame(inp, run_rel, "a4_null/null_by_window.csv", level)
    nl = nl[(nl.family == "period") & (nl.variant == "main") & (nl.null_rows == "all")]
    drawn = {int(x) for x in nl["n_samples"]}
    if len(drawn) != 1:
        raise SystemExit(f"{run_rel}: the number of randomized networks differs between periods")
    return drawn.pop()


def with_gloss(rows: list[dict], column: str) -> list[dict]:
    """The first row that names clustering (transitivity) says so; the later ones say
    clustering."""
    for row in rows:
        m = CLUSTERING.search(row[column])
        if m:
            row[column] = row[column][: m.end()] + GLOSS + row[column][m.end() :]
            break
    return rows


def network_block(inp: Inputs, level: str | None, label: str, nouns: dict, nodes: str, run: str):
    """The rows of one level of nodes."""
    nw = level_frame(inp, run, "a3_network/network_by_window.csv", level)
    nl = level_frame(inp, run, "a4_null/null_by_window.csv", level)
    ss = level_frame(inp, run, "a2_structure/subsample_summary.csv", level)
    nw = nw[(nw.family == "period") & (nw.variant == "main")]
    nl = nl[(nl.family == "period") & (nl.variant == "main") & (nl.null_rows == "all")]
    ss = ss[(ss.family == "period") & (ss.variant == "main")]
    rows = []
    for text, metric, kinds in NETWORK_ROWS:
        col = nodes if metric == NODES else metric
        for kind in kinds:
            row = {"Level": label, "Measure": f"{text.format(**nouns)}, {KIND_WORDS[kind]}"}
            if kind == OBS:
                for w in PERIODS:
                    row[wl(w)] = measure_value(col, one(nw, window=w)[col])
            else:
                src, keys = (
                    (nl, ("null_mean", "band_lo", "band_hi"))
                    if kind == NULL
                    else (ss, ("mean", "p2_5", "p97_5"))
                )
                by = {w: [one(src, window=w, metric=col)[k] for k in keys] for w in PERIODS}
                extra = extra_places(col, [(lo, hi) for _, lo, hi in by.values()])
                for w in PERIODS:
                    row[wl(w)] = with_range(col, *by[w], extra)
            rows.append(row)
    return rows


def table_network(inp: Inputs, old: dict) -> SITable:
    """Network measures by period at the two levels: the full-period values, the values expected
    by chance and the values in equal-size samples (specification 3.3: the percentile ranges and
    equal-size values that main-text Table 2 leaves out, for both levels)."""
    v11.check_runs(inp)
    rows, drawn, sizes, changes = [], set(), set(), []
    for level, label, nouns, nodes, run in NETWORK_LEVELS:
        rows += network_block(inp, level, label, nouns, nodes, run)
        drawn.add(randomized_networks(inp, run, level))
        sizes.add(sample_sizes(inp, run, level)["period"])
        diffs = level_frame(inp, run, "a2_structure/subsample_differences.csv", level)
        d = one(
            diffs,
            family="period",
            variant="main",
            window_from=FIRST,
            window_to=LAST,
            metric="lcc_share",
        )
        changes.append(change_cell(d))
    if len(drawn) != 1 or len(sizes) != 1:
        raise SystemExit("network table: the two levels were not randomized or sampled alike")
    m, samples = sizes.pop()

    inst, units = (re.fullmatch(r"(\S+) \((.+)\)", c).groups() for c in changes)

    caption = [
        "Institutions and standardized units as nodes (Methods). Main-text Table 2 gives the "
        "full-period numbers of nodes and ties and, for the largest component and clustering, "
        "the full-period value with the mean expected by chance; main-text Fig. 1b,c plots the "
        "largest component and clustering. Full period: every publication of the period. "
        f"Expected by chance: the mean and the 2.5th–97.5th percentiles of {n(drawn.pop())} "
        "randomized networks per period that keep each publication's number of institutions "
        "(or units) and each institution's (or unit's) number of publications. Equal-size "
        "samples: the mean and the 2.5th–97.5th "
        f"percentiles of {n(samples)} samples of {n(m)} publications drawn without replacement "
        "from each period; the percentiles describe each measure in samples of one size and are "
        "not confidence intervals. In equal-size samples, the largest component's share "
        f"changed from {wl(FIRST)} to {wl(LAST)} by {inst[0]} percentage points (2.5th–97.5th "
        f"percentiles, {inst[1]}) among institutions and by {units[0]} ({units[1]}) among "
        "standardized units.",
        "Publications with at least one institution or unit are the network-series publications "
        'that enter each network; units coded "unit not specified" or without an institution '
        "add no node to the network of units. The z-scores, empirical *P* values and chain "
        "diagnostics of the randomized networks, a second randomization of only the "
        "publications with two or more institutions or units, and the networks of single-year "
        "windows, two-year rolling windows and the sensitivity analyses are in the output files "
        "(Supplementary Data 8 and 9); definitions in Methods.",
    ]
    files = (
        "a3_network/network_by_window.csv (family period, variant main); "
        "a4_null/null_by_window.csv (variant main, null_rows all); "
        "a2_structure/subsample_summary.csv (family period, variant main); "
        "a2_structure/subsample_differences.csv (2016-2019 to 2025, lcc_share); "
        "a2_structure/windows.csv (m, n_repeats)"
    )
    return SITable(
        "network",
        "Network measures by period for institutions and standardized units: full periods, "
        "expected by chance and equal-size samples",
        frame(with_gloss(rows, "Measure")),
        caption,
        [f"{RUN_REL}/{files}", f"{UNITS_REL}: the same files, level standardized_units"],
    )


LEVELS = [
    ("affiliation_text", "Raw affiliation text"),
    ("standardized_units", "Standardized units"),
    ("institution_domain", "Institution × domain"),
    ("institutions", "Institutions"),
]
CLOSE_LEVEL = ("standardized_units_close_merged", "Standardized units, close pairs merged")
LEVEL_KINDS = {"observed": FULL, "null": BY_CHANCE, "sm": EQUAL_SIZE}
LEVEL_MEASURES = {
    "lcc_share": "In the largest component, % of nodes",
    "transitivity": "Clustering",
    "n_components": "Connected components",
}
COUNT_ROWS = {"n_rows": "Publications", "n_nodes": "Nodes", "n_edges": "Ties"}


def level_label(metric: str, kind: str) -> str:
    if metric in COUNT_ROWS:
        return COUNT_ROWS[metric]
    return f"{LEVEL_MEASURES[metric]}, {LEVEL_KINDS[kind]}"


def table_levels(inp: Inputs, old: dict) -> SITable:
    """v11's four-level table (every cell kept) in the terms of v12, titled as the sensitivity
    analysis of the definition of the node."""
    if [lv for lv, _ in v11.LEVELS] != [lv for lv, _ in LEVELS] or (
        v11.CLOSE_LEVEL[0] != CLOSE_LEVEL[0]
    ):
        raise SystemExit("levels table: the levels of v11 have changed")
    main, close = v11.levels_frames(inp)
    ms = {
        float(x)
        for src in (main, close)
        for x in src.loc[src.index.get_level_values("window") != POOLED, "size_matched_m"]
    }
    if len(ms) != 1:
        raise SystemExit("levels table: the equal-size samples differ between levels or periods")
    runs = {lv: (RUN_REL, None) if lv == "institutions" else (UNITS_REL, lv) for lv, _ in LEVELS}
    runs[CLOSE_LEVEL[0]] = (CLOSE_REL, CLOSE_LEVEL[0])
    drawn = {randomized_networks(inp, *runs[lv]) for lv in runs if lv != "affiliation_text"}
    sizes = {sample_sizes(inp, *runs[lv])["period"] for lv in runs}
    if len(drawn) != 1 or len(sizes) != 1 or next(iter(sizes))[0] != next(iter(ms)):
        raise SystemExit("levels table: the levels were not randomized or sampled alike")
    samples = next(iter(sizes))[1]
    rows = []
    for lv, label in [*LEVELS, CLOSE_LEVEL]:
        src = close if lv == CLOSE_LEVEL[0] else main
        for _name, metric, kind in v11.LEVEL_ROWS:
            if kind == "null" and lv == "affiliation_text":
                continue
            row = {"Level": label, "Measure": level_label(metric, kind)}
            for w in v11.LEVEL_WINDOWS:
                row[wl(w)] = v11.level_cell(src.loc[(lv, w)], metric, kind)
            rows.append(row)
    v11.check_common_run(inp)
    rows_by = v11.run_csv(inp, COMMON_REL, "rows_by_level.csv")
    per = rows_by[rows_by["family"] == "period"]
    fewer = -per["standardized_units_minus_institutions"]
    if (per["standardized_units"] != per["institution_domain"]).any() or (fewer <= 0).any():
        raise SystemExit(f"{COMMON_REL}: rows per level not as the note states")
    common = v11.run_csv(inp, COMMON_REL, "common_publications.csv")
    wide = common.pivot_table(
        index=["level", "family", "window"], columns="basis", values="lcc_share"
    ).dropna()
    shift = (wide["all rows"] - wide["publications with a standardized unit"]).abs().max()
    if set(wide.index.get_level_values("level")) != {"affiliation_text", "institutions"}:
        raise SystemExit(f"{COMMON_REL}: common-publication networks not of the two levels")
    caption = [
        "Sensitivity analysis of how the node is defined (main-text Table 4), with the levels "
        "from the finest to the coarsest (Methods). The fifth block merges the close pairs of "
        "standardized units; its run recomputed the other four levels, which equal the first "
        "four blocks. Publications are the network-series publications with at least one node "
        "of the level: the standardized-unit and institution × domain levels hold "
        f"{n(fewer.min())}–{n(fewer.max())} fewer per period than the institution level, those "
        'whose only units are coded "unit not specified" or have no institution. Built only '
        "from the publications with a standardized unit, the institution and "
        "raw-affiliation-text networks change their largest-component share by at most "
        f"{100 * shift:.1f} percentage points in any period or window.",
        f"Expected by chance: the mean and the 2.5th–97.5th percentiles of {n(drawn.pop())} "
        "randomized networks per period that keep each publication's number of nodes and each "
        "node's number of publications; not computed for raw affiliation text or for 2016–2025 "
        f"({DASH}). Equal-size samples: {n(ms.pop())} publications drawn without replacement "
        f"from each period at each level, {n(samples)} draws; the percentiles describe each "
        "measure in samples of one size and are not confidence intervals. The institution and "
        "standardized-unit blocks repeat values of main-text Table 2 and Supplementary Table 2 "
        "for comparison, and Supplementary Fig. 7a plots the largest-component shares of the "
        "first four blocks. The 2019–2025 windows, the second randomization of the "
        "standardized units and the partners of each node are in the output files "
        "(Supplementary Data 8).",
    ]
    return SITable(
        "levels",
        "Sensitivity analyses: network measures by period at four levels of nodes, and with "
        "close pairs of standardized units merged",
        frame(with_gloss(rows, "Measure")),
        caption,
        [
            f"{UNITS_REL}/levels/levels_by_period.csv (families period and pooled; four levels)",
            f"{CLOSE_REL}/levels/levels_by_period.csv (level standardized_units_close_merged; "
            "the other four levels checked equal to the unit-level run)",
            f"{COMMON_REL}/rows_by_level.csv (family period); common_publications.csv "
            f"(largest shift {shift:.4f})",
        ],
    )


# (block label, noun of the rows, run, level of the run's sample sizes)
PARTICIPATION_LEVELS = [
    ("Institutions", "institutions", RUN_REL, None),
    ("Standardized units", "units", UNITS_REL, "standardized_units"),
]


def participation_block(inp: Inputs, label: str, noun: str, run: str, level: str | None):
    """Partner tiers, retention and entry of one level by period, and its retention between
    full periods (lowest, highest) and equal-size samples (publications, draws)."""
    tiers = level_frame(inp, run, "a7_participation/tiers_by_window.csv", None)
    ret = level_frame(inp, run, "a7_participation/retention.csv", None)
    tiers = tiers[
        (tiers.family == "period") & (tiers.variant == "main") & (tiers.basis == "size_matched")
    ]
    ret = ret[(ret.family == "period") & (ret.variant == "main")]
    rows = []
    for tier, name in v11.TIERS:
        row = {"Level": label, "Measure": f"{name}, % of {noun}, {EQUAL_SIZE}"}
        for w in PERIODS:
            r = one(tiers, window=w, tier=tier)
            row[wl(w)] = v11.sm_cell(r["share"], r["p2_5"], r["p97_5"])
        rows.append(row)
    for w in PERIODS:
        if abs(tiers.loc[tiers.window == w, "share"].sum() - 1) > 1e-9:
            raise SystemExit(f"{run}: tiers of {w} do not add up to 100%")
    pairs = list(zip(PERIODS[:-1], PERIODS[1:], strict=True))
    sm, full = ret[ret.basis == "size_matched"], ret[ret.basis == "full"]
    if len(sm) != len(pairs) or len(full) != len(pairs) or (full.new_since_year != 2016).any():
        raise SystemExit(f"{run}: retention is not one row per pair of consecutive periods")
    keep = f"Present in the next period (retention), % of {noun}, {EQUAL_SIZE}"
    enter = f"Absent from the previous period (entry), % of {noun}, {EQUAL_SIZE}"
    new = f"Not present in any earlier period since 2016, % of {noun}, full periods"
    keep, enter, new = (
        {"Level": label, "Measure": m} | dict.fromkeys(map(wl, PERIODS), DASH)
        for m in (keep, enter, new)
    )
    for a, b in pairs:
        r = one(sm, window_from=a, window_to=b)
        keep[wl(a)] = v11.sm_cell(r["retention"], r["retention_p2_5"], r["retention_p97_5"])
        enter[wl(b)] = v11.sm_cell(r["entry"], r["entry_p2_5"], r["entry_p97_5"])
        new[wl(b)] = pcv(one(full, window_from=a, window_to=b)["new_since_2016"])
    size, samples = sample_sizes(inp, run, level)["period"]
    if {int(x) for x in sm["m"]} != {size}:
        raise SystemExit(f"{run}: retention was not computed in the periods' equal-size samples")
    return (
        [*rows, keep, enter, new],
        (full["retention"].min(), full["retention"].max()),
        (
            size,
            samples,
        ),
    )


def table_participation(inp: Inputs, old: dict) -> SITable:
    """v11's table of the standardized units by period (every cell kept), with the same rows
    for institutions above them: the main text and the Methods of v12 cite the table for the
    partners, retention and entry of both levels, which v11 gave for institutions in Fig. 2
    alone."""
    v11.check_runs(inp)
    rows, full, sizes = [], {}, set()
    for label, noun, run, level in PARTICIPATION_LEVELS:
        block, full[noun], size = participation_block(inp, label, noun, run, level)
        rows += block
        sizes.add(size)
    if len(sizes) != 1:
        raise SystemExit("participation table: the two levels were not sampled alike")
    size, samples = sizes.pop()
    ties = v11.run_csv(inp, UNITS_REL, "a13_within_between/tie_kinds_by_window.csv")
    ties = ties[ties.variant == "main"]
    units = PARTICIPATION_LEVELS[1][0]
    within = {"Level": units, "Measure": "Ties joining two units of one institution, % of ties"}
    weight = {"Level": units, "Measure": "Tie weight within one institution, % of tie weight"}
    for w in PERIODS:
        r = one(ties, family="period", window=w)
        within[wl(w)] = pcv(r["share_ties_within"])
        weight[wl(w)] = pcv(r["share_tie_weight_within"])
    rows += [within, weight]
    pooled = one(ties, family="pooled", window=POOLED)
    if pooled["n_ties_within"] + pooled["n_ties_between"] != pooled["n_ties"]:
        raise SystemExit("tie kinds: within and between do not add up to the ties")
    lo_i, hi_i = full["institutions"]
    lo_u, hi_u = full["units"]
    caption = [
        "Partners are the distinct institutions, or standardized units (units below), joined "
        "to an institution or unit by a tie, in four tiers by fixed numbers of partners; "
        "main-text Fig. 2 plots retention, entry and the tiers at both levels. Retention is the "
        "share of a period's institutions or units present in the next period, shown under the "
        "earlier period; entry is the share absent from the previous period, shown under the "
        f"later period ({DASH}: no next or previous period). Equal-size samples: {n(size)} "
        f"publications per period, {n(samples)} draws; the percentiles are not confidence "
        f"intervals. Between full periods, retention was {pcv(lo_i)}–{pcv(hi_i)}% among "
        f"institutions and {pcv(lo_u)}–{pcv(hi_u)}% among units.",
        "A tie within one institution joins two units of the same institution, and the tie "
        "weight sums the fractional weights of the ties (Methods). Over 2016–2025, "
        f"{n(pooled['n_ties_within'])} of {n(pooled['n_ties'])} ties "
        f"({pcv(pooled['share_ties_within'])}%) joined units of one institution and carried "
        f"{pcv(pooled['share_tie_weight_within'])}% of the tie weight. Single-year windows, "
        "two-year rolling windows and the 2019–2025 windows are in the output files "
        "(Supplementary Data 8 and 9).",
    ]
    files = (
        "a7_participation/tiers_by_window.csv (family period, variant main, basis "
        "size_matched); a7_participation/retention.csv (family period, variant main; basis "
        "size_matched: retention, entry; basis full: retention, new_since_2016)"
    )
    return SITable(
        "participation",
        "Institutions and standardized units by period: partners, retention and entry, and "
        "ties within institutions",
        frame(rows),
        caption,
        [
            f"{RUN_REL}/{files}",
            f"{UNITS_REL}: the same files; a13_within_between/tie_kinds_by_window.csv (variant "
            "main; families period and pooled)",
        ],
    )


BOTH = "With both, % (95% CI)"
BETWEEN = "With a between-institution pair, % (95% CI)"


def table_within_between(inp: Inputs, old: dict) -> SITable:
    """v11's table with two results that the text of v12 cites from it: the share of
    publications holding both kinds of pair (v9 had moved that column to the output files),
    and, in the note, how often the two units of a pair have the same domain."""
    t = old[5]
    wide = v8.table3_within_between(inp).df
    if list(wide["Eligible publications"]) != list(t.df["Eligible publications"]):
        raise SystemExit("within and between: the v8 and v11 tables hold other rows")
    df = t.df.copy()
    df.insert(list(df.columns).index(BETWEEN) + 1, BOTH, list(wide[BOTH]))
    same = inp.csv("a13_within_between/same_domain_by_kind.csv")
    same = same[(same.family == "pooled") & (same.variant == "main") & (same.window == POOLED)]
    within, between = (one(same, kind=k) for k in ("within", "between"))
    for r in (within, between):
        if abs(r["n_same_domain"] / r["n_labeled_pairs"] - r["share"]) > 1e-12:
            raise SystemExit("within and between: a same-domain share differs from its counts")
    earlier = "In the network of the earlier version of this analysis,"
    return kept(
        t,
        "within_between",
        [
            (
                "with two or more distinct units.",
                f"with two or more distinct units, counted {AS_LISTED}.",
            ),
            (
                earlier,
                f"Of the pairs of {wl(POOLED)} in which both units have a domain "
                f"({n(within['n_labeled_pairs'])} within and {n(between['n_labeled_pairs'])} "
                f"between institutions), the two units had the same domain in "
                f"{pcv(within['share'])}% of the within-institution pairs and "
                f"{pcv(between['share'])}% of the between-institution pairs. {earlier}",
            ),
            (
                "in which each distinct affiliation text was a node,",
                "in which each distinct raw affiliation text was a node,",
            ),
            (
                "Publications with both kinds of pair, the pair weight between institutions,",
                "The pair weight between institutions,",
            ),
        ],
        df=frame(df.to_dict("records")),
        sources=[
            f"{RUN_REL}/a13_within_between/same_domain_by_kind.csv (family pooled, variant "
            "main: n_labeled_pairs, n_same_domain, share)"
        ],
    )


def table_missing(inp: Inputs, old: dict) -> SITable:
    return kept(
        old[6],
        "missing",
        [
            (
                "Counts are of distinct units of network-series publications",
                f"Counts are of distinct units, {AS_LISTED}, of network-series publications",
            ),
            (
                "the text names an organization but no department or field",
                "the text names an institution but no department or field",
            ),
        ],
    )


def table_grants(inp: Inputs, old: dict) -> SITable:
    return kept(old[7], "grants")


def table_hand_check(inp: Inputs, old: dict) -> SITable:
    return kept(old[8], "hand_check", [("(main-text Table 6)", "(main-text Table 4)")])


def table_labels(inp: Inputs, old: dict) -> SITable:
    return kept(
        old[9],
        "labels",
        [
            (
                "distinct units (Supplementary Note 2).",
                "distinct units as listed, before standardization (Supplementary Note 2).",
            ),
            ("read blind by the AI reader", "read blind by the checking model"),
            ("read by the AI reader.", "read by the checking model."),
            (
                "the first author's agreement with the AI reader)",
                "the first author's agreement with the checking model)",
            ),
        ],
    )


DOMAIN_ROWS = {  # v12: the labeling protocol, not "the AI"
    "The two independent AI passes, all units": "The two independent passes, all units",
    "Final validation: AI vs rater A, random units": (
        "Final validation: labeling protocol vs rater A, random units"
    ),
    "Final validation: AI vs rater A, all units": (
        "Final validation: labeling protocol vs rater A, all units"
    ),
    "Audit: rater A vs the first AI pass alone": "Audit: rater A vs the first pass alone",
}


def table_domains(inp: Inputs, old: dict) -> SITable:
    t = old[10]
    df = v10.relabel(t.df, t.df.columns[0], DOMAIN_ROWS, "Supplementary Table (domains)")
    return kept(
        t,
        "domains",
        [
            (
                "Rater A is the first author and rater B a trained student rater.",
                f"Units are counted {AS_LISTED}. Rater A is the first author and rater B a "
                "trained student rater.",
            ),
            ("blind to the AI's labels", "blind to the labels of the labeling protocol"),
            (
                "to which the AI gave the same code",
                "to which the labeling protocol gave the same code",
            ),
        ],
        df=df,
    )


def table_sensitivity(inp: Inputs, old: dict) -> SITable:
    """v11's main Table 6 as a Supplementary Table: each analysis with its settings, why it was
    done and every result."""
    df, facts = sensitivity_full(inp)
    windows = facts["windows_2019"]
    caption = [
        "Each row repeats the main analysis with the settings shown in the columns Network "
        "nodes, Publications and years, and Domains, and rows are grouped by what they change; "
        "main-text Table 4 summarizes the results. A position says whether the full-period "
        "value lies below, inside or above the 2.5th–97.5th percentiles of the randomized "
        "networks (the range expected by chance) in each of the five periods. Changes are in "
        f"equal-size samples of {n(facts['m_period'])} publications per period. For the two "
        f"2019–2025 rows, the change in equal-size samples ({n(facts['m_2019'])} publications "
        "per window) and the difference compare 2019 with 2025, and the positions are those of "
        f"the five windows {', '.join(windows[:-1])} and {windows[-1]}.",
        f"A dash ({DASH}) marks a value that was not computed: the network results of the "
        "domain-assignment analyses and of the analysis without retracted publications; the "
        "position with raw affiliation text as nodes, for which no randomized networks were "
        "drawn, and the change in equal-size samples with the meeting-abstract collections; "
        "and the interdisciplinarity results of institutions with a ROR record only, of "
        "institutions merged into their parent organization, of raw affiliation text as nodes "
        "and of the meeting-abstract collections. The meeting-abstract collections change only "
        "2016–2019.",
        "The interdisciplinarity results of the sensitivity analyses come from the model "
        "adjusted for units per publication only (odds ratio "
        f"{v9.ci_words(facts['units_only_or'])}; difference "
        f"{v9.ci_words(facts['units_only_diff'], ' percentage points')}); the main analysis "
        "also adjusts for institutions per publication. Interdisciplinarity does not depend on "
        "how the node is defined (it counts the domains of a publication's units), so the rows "
        "that change only the nodes say so. Institution × domain joins all standardized units "
        "of one domain within an institution, and merging the close pairs joins units chained "
        "through similar names, so both are upper bounds for joining units. Further results of "
        "each analysis are in Supplementary Note 1, and the output files in Supplementary "
        "Data 8 and 10.",
    ]
    files = ", ".join(sorted({o.split(":")[0] for o in row_outputs().values()}))
    return SITable(
        "sensitivity",
        "Sensitivity analyses: settings and full results",
        df,
        caption,
        [
            f"{files} (each row's output: tables_main/table4_sensitivity_sources.md); "
            f"{RUN_REL}/a6_size_units_only/trend.json; a2_structure/windows.csv (m of the "
            "periods and of the 2019–2025 windows)"
        ],
    )


REGION_NAMES = {
    "AFRO": "African Region (AFRO)",
    "AMRO": "Region of the Americas (AMRO)",
    "EMRO": "Eastern Mediterranean Region (EMRO)",
    "EURO": "European Region (EURO)",
    "SEARO": "South-East Asia Region (SEARO)",
    "WPRO": "Western Pacific Region (WPRO)",
}
WHOLE, FRACTIONAL = "Whole counting, % (95% CI)", "Fractional counting, % (95% CI)"


def table_regions(inp: Inputs, old: dict) -> SITable:
    """All six WHO regions by period, by whole and by fractional counting (v11's main Table 4
    gave only the leading region of each period)."""
    reg = inp.csv("a9_geography/who_region_by_window.csv")
    per = reg[reg["family"] == "period"]
    res = per[per["denominator"] == "resolved"]
    if set(res["region"]) != set(REGION_NAMES) or len(res) != len(REGION_NAMES) * len(PERIODS):
        raise SystemExit(f"WHO regions: unexpected rows {sorted(set(res['region']))}")
    count = {"WHO region": "All regions", "Measure": "Publications with a country"}
    leaders = {}
    for w in PERIODS:
        d = res[res["window"] == w]
        resolved = {int(x) for x in d["n_resolved"]}
        if len(resolved) != 1 or abs(d["share_fractional"].sum() - 1) > 1e-9:
            raise SystemExit(f"WHO regions, {w}: fractional shares do not add up to 100%")
        if d["share_whole"].sum() <= 1:
            raise SystemExit(f"WHO regions, {w}: whole shares do not exceed 100%, as the note says")
        k = resolved.pop()
        if not (d["whole"] / k - d["share_whole"]).abs().lt(1e-12).all():
            raise SystemExit(f"WHO regions, {w}: a share does not follow from its count")
        count[wl(w)] = n(k)
        top = d.sort_values("share_whole", ascending=False).iloc[0]["region"]
        if d.sort_values("share_fractional", ascending=False).iloc[0]["region"] != top:
            raise SystemExit(f"WHO regions, {w}: the leading region differs between countings")
        leaders[w] = top
    rows = [count]
    for code, name in REGION_NAMES.items():
        whole = {"WHO region": name, "Measure": WHOLE}
        frac = {"WHO region": name, "Measure": FRACTIONAL}
        for w in PERIODS:
            r = one(res, window=w, region=code)
            whole[wl(w)] = pci(r["share_whole"], r["share_whole_lo"], r["share_whole_hi"])
            frac[wl(w)] = pci(
                r["share_fractional"],
                r["share_fractional_boot_lo"],
                r["share_fractional_boot_hi"],
            )
        rows += [whole, frac]
    pooled = one(reg, family="pooled", window=POOLED, region="unresolved")
    inp.path("a9_geography/who_region_map.csv")  # the countries of each region, named below
    lead = list(dict.fromkeys(leaders.values()))
    if len(lead) != 2 or [leaders[w] for w in PERIODS] != sorted(leaders.values(), key=lead.index):
        raise SystemExit("WHO regions: the leading region changed more than once")
    change = next(w for w in PERIODS if leaders[w] == lead[1])

    def region(code: str) -> str:
        return "the " + REGION_NAMES[code].split(" (")[0]

    caption = [
        "Publication series; shares are of the publications of each period with at least one "
        f"country ({n(pooled['whole'])} of the {n(pooled['n_publication_series'])} publications "
        "of 2016–2025 had none). Whole counting: a publication counts once for each region in "
        "which it has an affiliation, so the six shares add up to more than 100%; Wilson 95% "
        "intervals. Fractional counting: a publication's weight of one is split equally among "
        "its countries, and each region takes the parts of its countries, so the six shares "
        "add up to 100%; percentile bootstrap 95% intervals over publications. By whole and by "
        f"fractional counting, {region(lead[0])} led until "
        f"{wl(PERIODS[PERIODS.index(change) - 1])} and {region(lead[1])} from {wl(change)}. "
        "Main-text Fig. 4a plots these shares; the countries of each region are listed in the "
        "output files, with the shares by year and for 2016–2025 (Supplementary Data 9).",
    ]
    return SITable(
        "regions",
        "Publications by WHO region and period",
        frame(rows),
        caption,
        [
            f"{RUN_REL}/a9_geography/who_region_by_window.csv (family period, denominator "
            "resolved: n_resolved, share_whole with share_whole_lo and share_whole_hi, "
            "share_fractional with its bootstrap bounds; family pooled, region unresolved); "
            "a9_geography/who_region_map.csv (the countries of each region)"
        ],
    )


# name -> builder, in v11's order with the two new tables last
SI_BUILDERS = {
    "cohort": table_cohort,
    "network": table_network,
    "levels": table_levels,
    "participation": table_participation,
    "within_between": table_within_between,
    "missing": table_missing,
    "grants": table_grants,
    "hand_check": table_hand_check,
    "labels": table_labels,
    "domains": table_domains,
    "sensitivity": table_sensitivity,
    "regions": table_regions,
}


def build_si_tables(inp: Inputs) -> dict[str, SITable]:
    if list(SI_BUILDERS) != list(BASE_TABLES.values()):
        raise SystemExit("the builders and the names of the tables differ")
    old = inherited(inp)
    tables = {}
    for slug, build in SI_BUILDERS.items():
        t = build(inp, old)
        if t.slug != slug:
            raise SystemExit(f"table {slug!r} came out as {t.slug!r}")
        where = f"Supplementary Table ({slug})"
        cells = [*t.df.columns, *map(str, t.df.to_numpy().ravel())]
        text = " ".join([t.title, *cells, *t.caption])
        if v11.ANALYSIS_CODE.search(text):
            raise SystemExit(f"{where} holds an analysis code")
        if CITE.search(" ".join([t.title, *cells])):
            raise SystemExit(f"{where}: a title or cell cites a supplementary item by number")
        check_terms(text, where)
        check_main_pointers(text, where)
        tables[slug] = t
    return tables


# --------------------------------------------------------------------------------------------
# Supplementary items: what the SI holds, and citations

KINDS = {"Table": "Table", "Tables": "Table", "Fig.": "Fig.", "Figs.": "Fig."}
KINDS |= {"Figure": "Fig.", "Figures": "Fig.", "Note": "Note", "Notes": "Note", "Data": "Data"}
KIND_ORDER = ["Fig.", "Table", "Note", "Data"]
ELEMENT = r"\d+[a-z]?(?:–\d+[a-z]?)?"
SPACE = r"(?:[ \t]+|[ \t]*\n[ \t]*)"  # a space, or one line break inside a paragraph
# "Supplementary Table 3", "Supplementary Fig. 5a", "Supplementary Notes 2–4", "Supplementary
# Tables 8, 9 and 10": a list has commas only before a final "and" (fault this avoids: reading
# "Supplementary Table 5, 12 of which" as Tables 5 and 12). A citation may run over a line
# break (fault: "Supplementary\nTable 11" left with its old number in a wrapped paragraph).
CITE = re.compile(
    rf"Supplementary{SPACE}(Tables?|Figs?\.|Figures?|Notes?|Data){SPACE}"
    rf"({ELEMENT}(?:(?:,{SPACE}{ELEMENT})*{SPACE}and{SPACE}{ELEMENT})?)(?!\d)"
)
HELD = {
    "Fig.": re.compile(r"^\*\*Supplementary Fig\. (\d+) \| (.+?)\*\*", re.M),
    "Table": re.compile(r"^### Supplementary Table (\d+)\. (.+)$", re.M),
    "Note": re.compile(r"^### Supplementary Note (\d+)\. (.+)$", re.M),
    "Data": re.compile(r"^\| \*\*Supplementary Data (\d+)\. (.+?)\*\*", re.M),
}
HEADING = re.compile(r"^#{1,3} (.+)$", re.M)
COMMENT = re.compile(r"<!--.*?-->", re.S)
# Figures, notes and data items that the notes of the tables cite, by v11 number (Fig. 7: the
# figure new in v12), with words of the title by which the SI's item is found. The titles are
# the lead's, so an item is found by a few words that say what it is, never by its number; the
# words stand at the start of the title where another item's title could hold them too (fault:
# a data item "Units as listed against standardized units" read as the standardized units).
REF_TITLES = {
    ("Fig.", 1): r"^cohort derivation",
    ("Fig.", 5): r"^funding categor",
    ("Fig.", 7): r"levels of nodes?|four (?:levels|definitions)|definitions? of (?:the|a) node|"
    r"node definitions?|raw affiliation text",
    ("Note", 1): r"^sensitivity analyses",
    ("Note", 2): r"codebook",
    ("Note", 3): r"^domain labeling",
    ("Note", 4): r"^institutions, countries and funding",
    ("Data", 7): r"^revision record",
    ("Data", 8): r"^standardized units",
    ("Data", 9): r"^outputs of the institution-level",
    ("Data", 10): r"^sensitivity outputs",
    ("Data", 13): r"^label tables",
}


def mask(text: str) -> str:
    """text with every HTML comment blanked out (same length, line breaks kept), so that what
    is found in it is visible text and its offsets are those of text."""
    return COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


@dataclass(frozen=True)
class Item:
    kind: str
    number: int
    title: str
    start: int  # offset of the line that holds the item's label
    label: int  # offset of "Supplementary ..." in that line


def held_items(si_text: str) -> dict[str, list[Item]]:
    """The figures, tables, notes and data items the SI holds, in the order of the document."""
    visible = mask(si_text)
    out = {}
    for kind in KIND_ORDER:
        out[kind] = [
            Item(
                kind,
                int(m.group(1)),
                m.group(2).strip(),
                m.start(),
                m.start() + m.group(0).index("Supplementary"),
            )
            for m in HELD[kind].finditer(visible)
        ]
    return out


def parse_element(e: str) -> tuple[int, str, int | None, str]:
    a, la, b, lb = re.fullmatch(r"(\d+)([a-z]?)(?:–(\d+)([a-z]?))?", e).groups()
    return int(a), la, (int(b) if b else None), lb or ""


def elements(m: re.Match) -> list[tuple[int, str, int | None, str]]:
    return [parse_element(e) for e in re.split(r",\s+|\s+and\s+", m.group(2))]


def join_elements(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def recite(
    m: re.Match,
    number: Callable[[str, int], int],
    whole: Callable[[str, int, int], tuple[int, int] | None] | None = None,
) -> str:
    """The citation m with every number replaced by number(kind, old). A list is put in ascending
    order; a range stays a range when its items still follow one another, and becomes a list
    (runs of three or more as ranges) when they do not. whole(kind, a, b) gives the new range
    when a-b names every item of its kind (it then still does), else None. The words before the
    numbers are kept as written, a line break among them included."""
    kind = KINDS[m.group(1)]
    out, broken = [], False
    for a, la, b, lb in elements(m):
        if b is None:
            out.append((number(kind, a), la, None, ""))
        elif whole and whole(kind, a, b):
            lo, hi = whole(kind, a, b)
            out.append((lo, "", hi, ""))
        else:
            new = sorted(number(kind, x) for x in range(a, b + 1))
            if not (la or lb) and new == list(range(new[0], new[0] + len(new))):
                out.append((new[0], "", new[-1], ""))
            else:
                broken = True
                out += [(x, "", None, "") for x in new]
    out.sort(key=lambda e: e[0])
    if broken:
        singles, out, i = out, [], 0
        while i < len(singles):
            j = i
            while (
                j + 1 < len(singles)
                and singles[j + 1][0] == singles[j][0] + 1
                and not (singles[j][1] or singles[j + 1][1] or singles[j][2] or singles[j + 1][2])
            ):
                j += 1
            if j - i >= 2:
                out.append((singles[i][0], "", singles[j][0], ""))
            else:
                out += singles[i : j + 1]
            i = j + 1
    parts = [f"{a}{la}" if b is None else f"{a}{la}{EN}{b}{lb}" for a, la, b, lb in out]
    return m.group(0)[: m.start(2) - m.start()] + join_elements(parts)


@dataclass
class Numbering:
    """The numbers the SI holds now: of each Supplementary Table by its name, and of the
    figures, notes and data items by their titles (held is None when no SI was read: v11's
    numbers then stand)."""

    tables: dict[str, int]
    held: dict[str, list[Item]] | None = None
    missing: list[str] = field(default_factory=list)

    def number(self, kind: str, base: int) -> int:
        """The number now of the item that v11 held as Supplementary <kind> <base>."""
        if kind == "Table":
            if base not in BASE_TABLES:
                raise SystemExit(f"a note cites Supplementary Table {base}, which has no name")
            return self.tables[BASE_TABLES[base]]
        words = REF_TITLES.get((kind, base))
        if words is None:
            raise SystemExit(
                f"a note cites Supplementary {kind} {base} (v11 number), for which REF_TITLES "
                "gives no words of its title"
            )
        if self.held is None:
            return base
        hits = [i.number for i in self.held[kind] if re.search(words, i.title, re.I)]
        if len(hits) > 1:
            raise SystemExit(
                f"Supplementary {kind}: {len(hits)} titles in the SI match /{words}/ (numbers "
                f"{hits}); make REF_TITLES tell them apart"
            )
        if not hits:
            note = f"Supplementary {kind} {base} of v11's numbering (a title with /{words}/)"
            if note not in self.missing:
                self.missing.append(note)
            return base
        return hits[0]


def renumber_note(text: str, numbering: Numbering) -> str:
    """A note written with v11's numbers, with the numbers the SI holds now."""
    return CITE.sub(lambda m: recite(m, numbering.number), text)


# --------------------------------------------------------------------------------------------
# Blocks of the SI, rendering and splicing

BLOCK = re.compile(
    r"<!-- si(?P<gen>1[12]):(?P<key>[A-Za-z0-9_:]+) begin\b[^>]*-->"
    r"(?P<body>.*?)<!-- si(?P=gen):(?P=key) end -->",
    re.S,
)
BLOCK_HEADING = re.compile(r"^### Supplementary Table (\d+)\. ", re.M)
REFERENCES = "references"


def table_key(slug: str) -> str:
    return f"table:{slug}"


def begin_marker(key: str) -> str:
    return f"<!-- si12:{key} begin ({SCRIPT_REL}; do not edit by hand) -->"


def end_marker(key: str) -> str:
    return f"<!-- si12:{key} end -->"


def marker_lines(slug: str) -> str:
    """The two lines that make room for a table in the SI."""
    return f"{begin_marker(table_key(slug))}\n{end_marker(table_key(slug))}"


@dataclass(frozen=True)
class Block:
    key: str  # "table:<name>" or "references"
    start: int
    end: int
    number: int | None  # of the table the block holds now; None for an empty block


def blocks(si_text: str) -> list[Block]:
    """The generated blocks of the SI in order. A block of the v11 SI (si11:tableN) is read as
    the block of the same table."""
    out = []
    for m in BLOCK.finditer(si_text):
        key = m.group("key")
        if m.group("gen") == "11":
            old = re.fullmatch(r"table(\d+)", key)
            if old and int(old.group(1)) in BASE_TABLES and int(old.group(1)) <= 10:
                key = table_key(BASE_TABLES[int(old.group(1))])
            elif key != REFERENCES:
                raise SystemExit(f"the SI holds a block si11:{key}, which v12 does not know")
        elif key != REFERENCES and not (
            key.startswith("table:") and key.removeprefix("table:") in SLUG_BASE
        ):
            raise SystemExit(
                f"the SI holds a block si12:{key}, which is not a table of v12; the blocks are "
                f"si12:table:NAME, with NAME one of {', '.join(SLUG_BASE)}"
            )
        head = BLOCK_HEADING.search(m.group("body"))
        out.append(Block(key, m.start(), m.end(), int(head.group(1)) if head else None))
    keys = [b.key for b in out]
    for key in set(keys):
        if keys.count(key) != 1:
            raise SystemExit(f"the SI holds {keys.count(key)} blocks of {key}")
    return out


def table_numbers(si_text: str | None, complete: bool) -> dict[str, int]:
    """name -> number: the place of each table's block among the table blocks of the SI. A block
    that already holds a table must stand at its number (fault: a new block put between two
    tables shifts every later number while the text still cites the old ones; only --renumber
    changes a number). Without an SI, or for a table without a block when the SI need not be
    complete, v11's numbers and then the new tables' follow."""
    if si_text is None:
        return dict(SLUG_BASE)
    found = [b for b in blocks(si_text) if b.key != REFERENCES]
    numbers = {}
    for place, b in enumerate(found, start=1):
        slug = b.key.removeprefix("table:")
        if b.number is not None and b.number != place:
            raise SystemExit(
                f"the SI holds table {slug!r} as Supplementary Table {b.number}, but its block "
                f"stands in place {place}: put a new block after the last table block, and "
                "change the order of the tables only with --renumber"
            )
        numbers[slug] = place
    lacking = [slug for slug in SLUG_BASE if slug not in numbers]
    if lacking and complete:
        lines = "\n\n".join(marker_lines(s) for s in lacking)
        raise SystemExit(
            f"the SI has no block for {', '.join(lacking)}; put these lines after the last "
            f"table block, with an empty line between blocks:\n\n{lines}"
        )
    for slug in lacking:
        numbers[slug] = len(numbers) + 1
    return numbers


def numbering_of(si_text: str | None, complete: bool) -> Numbering:
    if si_text is None:
        return Numbering(dict(SLUG_BASE))
    return Numbering(table_numbers(si_text, complete), held_items(si_text))


def render(t: SITable, numbering: Numbering) -> str:
    key = table_key(t.slug)
    number = numbering.tables[t.slug]
    out = [begin_marker(key), "", f"### Supplementary Table {number}. {t.title}", ""]
    out += [v8.md_table(t.df), ""]
    for para in t.caption:
        out += [renumber_note(para, numbering), ""]
    if t.sources:
        out += ["<!-- source: " + "; ".join(t.sources) + " -->", ""]
    out.append(end_marker(key))
    return "\n".join(out)


# (label, DOI of the item in references.json), in order of first citation in the SI
SI_REFERENCES = list(v10.SI_REFERENCES)


def references_si(folder: Folder, inp: Inputs | None = None) -> dict:
    """The SI's references, found by DOI in the folder's main reference list (as v10 and v11)."""
    main = json.loads(folder.refs_main.read_text())
    refs = {}
    for i, (label, doi) in enumerate(SI_REFERENCES, start=1):
        num = v10.find_reference(main, doi)
        item = main["references"][num]
        if not item.get("uri") or not item.get("itemData"):
            raise SystemExit(f"references.json item {num} lacks uri or itemData")
        refs[str(i)] = {
            "uri": item["uri"],
            "itemData": item["itemData"],
            "text": v10.nature_text(item["itemData"]),
            "main_text_number": int(num),
            "label": label,
        }
    if inp is not None:
        inp.read[folder.rel(folder.refs_main)] = v8.sha256(folder.refs_main)
    return {
        "style": v10.NATURE_STYLE,
        "user_library": main.get("user_library"),
        "source": f"{folder.root.name}/references.json (Zotero items, found by DOI; numbers of "
        "the main text at the time of the build); text in Nature style",
        "references": refs,
    }


def references_block(refs: dict) -> str:
    out = [begin_marker(REFERENCES), ""]
    for k, v in refs["references"].items():
        out.append(f"{k}. {v['text']}")
    out += ["", end_marker(REFERENCES)]
    return "\n".join(out)


def splice(si_text: str, rendered: dict[str, str]) -> str:
    """si_text with each generated block replaced by its fresh text; a block of the v11 SI is
    replaced by the si12 block of the same table. Nothing outside the blocks is touched."""
    found = blocks(si_text)
    lacking = [k for k in rendered if k not in {b.key for b in found}]
    if lacking:
        raise SystemExit(f"the SI has no block for {', '.join(lacking)}")
    out = si_text
    for b in reversed(found):
        out = out[: b.start] + rendered[b.key] + out[b.end :]
    if "<!-- si11:" in out or "<!-- si10:" in out:
        raise SystemExit("the SI still holds markers of an earlier version")
    return out


# --------------------------------------------------------------------------------------------
# Numbering of the supplementary items by first citation


def assembled(main_text: str, methods: str) -> list[tuple[str, str]]:
    """The manuscript in reading order, comments blanked: the main text up to the Methods, the
    Methods, then the end matter and legends (as v11: the Methods sit after the Discussion)."""
    head, sep, tail = mask(main_text).partition("\n## Methods\n")
    if not sep:
        raise SystemExit("main text: no Methods heading")
    return [("main text", head), ("Methods", mask(methods)), ("end matter", tail)]


def si_body(si_text: str) -> str:
    """The SI's visible text before its References."""
    return mask(si_text).split("\n## References")[0]


@dataclass
class Order:
    held: dict[str, list[int]]  # numbers as the SI holds them, in the order of the document
    order: dict[str, list[int]]  # the same numbers by first citation
    where: dict[tuple[str, int], str]  # where each item is first cited
    in_manuscript: dict[str, set[int]]
    in_si: dict[str, set[int]]
    unknown: list[str]  # citations of items the SI does not hold

    def maps(self) -> dict[str, dict[int, int]]:
        return {k: {old: i for i, old in enumerate(v, start=1)} for k, v in self.order.items()}

    def changed(self) -> dict[str, dict[int, int]]:
        return {k: {a: b for a, b in m.items() if a != b} for k, m in self.maps().items()}


def citation_order(main_text: str, methods: str, si_text: str) -> Order:
    """Every supplementary item by first citation: across the main text up to the Methods, the
    Methods and the end matter, then the SI; an item cited nowhere keeps its place after the
    others. A range that names every item of its kind ("Supplementary Data 1–15") cites them
    all but orders none. In the SI, the Contents paragraph is a list, not a citation, and an
    item's own heading or legend is not a citation of it."""
    items = held_items(si_text)
    held = {k: [i.number for i in v] for k, v in items.items()}
    for kind, nums in held.items():
        if len(set(nums)) != len(nums):
            raise SystemExit(f"SI: Supplementary {kind} items are held as {nums}")
    labels = {i.label for v in items.values() for i in v}
    contents = contents_span(si_text)
    order = {k: [] for k in held}
    where, unknown = {}, []
    in_ms, in_si = {k: set() for k in held}, {k: set() for k in held}
    parts = [*assembled(main_text, methods), ("SI", si_body(si_text))]
    for name, text in parts:
        heads = [(m.start(), m.group(1).strip()) for m in HEADING.finditer(text)]
        for m in CITE.finditer(text):
            if name == "SI" and (m.start() in labels or contents[0] <= m.start() < contents[1]):
                continue
            kind = KINDS[m.group(1)]
            for a, _la, b, _lb in elements(m):
                all_of_kind = bool(
                    b is not None and held[kind] and a <= min(held[kind]) and b >= max(held[kind])
                )
                for x in [a] if b is None else range(a, b + 1):
                    if x not in held[kind]:
                        if not all_of_kind:
                            unknown.append(f"Supplementary {kind} {x} ({name})")
                        continue
                    if name != "SI":
                        in_ms[kind].add(x)
                    elif not all_of_kind:
                        in_si[kind].add(x)
                    if not all_of_kind and x not in order[kind]:
                        order[kind].append(x)
                        head = [h for pos, h in heads if pos < m.start()]
                        where[(kind, x)] = f"{name}: {head[-1] if head else '(top)'}"
    for kind, nums in held.items():
        order[kind] += [x for x in nums if x not in order[kind]]
    return Order(held, order, where, in_ms, in_si, list(dict.fromkeys(unknown)))


CONTENTS = re.compile(r"^\*\*Contents\.\*\*.*$", re.M)
CONTENTS_RANGE = re.compile(r"Supplementary (Figures|Figs\.|Tables|Notes|Data) 1–(\d+)")


def contents_span(si_text: str) -> tuple[int, int]:
    """Where the Contents paragraph of the SI stands ((0, 0) when there is none)."""
    m = CONTENTS.search(mask(si_text))
    return (m.start(), m.end()) if m else (0, 0)


def check_contents(si_text: str, held: dict[str, list[int]]) -> None:
    """The Contents paragraph of the SI counts the items the SI holds (fault: "Supplementary
    Tables 1–10" left after two tables were added)."""
    m = CONTENTS.search(mask(si_text))
    if not m:
        return
    for r in CONTENTS_RANGE.finditer(m.group(0)):
        kind = KINDS[r.group(1)]
        if int(r.group(2)) != len(held[kind]):
            raise SystemExit(
                f'SI Contents: "{r.group(0)}", but the SI holds {len(held[kind])} items of '
                "that kind"
            )


def check_numbering(
    main_text: str, methods: str, si_text: str, si_only_ok: bool = False
) -> dict[str, int]:
    """Every supplementary item numbered in order of first citation and held once by the SI in
    that order; every citation naming an item the SI holds; every item cited in the manuscript
    (or, with si_only_ok, at least in the SI); the Contents counting what the SI holds; and no
    "[SI: ...]" placeholder left."""
    for name, text in (("main text", main_text), ("Methods", methods), ("SI", si_text)):
        if "[SI:" in mask(text):
            raise SystemExit(f"{name}: an [SI: ...] placeholder is left")
    o = citation_order(main_text, methods, si_text)
    if o.unknown:
        raise SystemExit("cited, but not held by the SI: " + "; ".join(o.unknown))
    for kind in KIND_ORDER:
        nums = o.held[kind]
        if nums != list(range(1, len(nums) + 1)):
            raise SystemExit(f"SI: Supplementary {kind} items are held as {nums}")
        if o.order[kind] != nums:
            raise SystemExit(
                f"Supplementary {kind} items by first citation are {o.order[kind]}, not {nums} "
                "(--renumber reports and applies the new numbers)"
            )
        ok = o.in_manuscript[kind] | (o.in_si[kind] if si_only_ok else set())
        lost = [x for x in nums if x not in ok]
        if lost:
            raise SystemExit(
                f"Supplementary {kind} {join_elements([str(x) for x in lost])}: not cited in "
                "the main text, the Methods or the end matter"
                + ("" if si_only_ok else " (--si-only-ok accepts an item cited only in the SI)")
            )
    check_contents(si_text, o.held)
    return {k: len(o.held[k]) for k in KIND_ORDER}


def check_si_references(si_text: str) -> None:
    """The SI's reference citations are numbered in order of first appearance (as v10)."""
    first = list(dict.fromkeys(v9.citation_numbers(si_text)))
    want = list(range(1, len(SI_REFERENCES) + 1))
    if first != want:
        raise SystemExit(f"SI citations by first appearance are {first}, not {want}")
    if "[ref:" in si_text:
        raise SystemExit("the SI still holds a [ref: ...] tag")


# --------------------------------------------------------------------------------------------
# Renumbering


class Mapper:
    """old number -> new number for one text; fails on an item the SI does not hold."""

    def __init__(self, maps: dict[str, dict[int, int]], where: str) -> None:
        self.maps, self.where = maps, where

    def __call__(self, kind: str, old: int) -> int:
        m = self.maps[kind]
        if old not in m:
            raise SystemExit(
                f"{self.where}: cites Supplementary {kind} {old}, which the SI does not hold"
            )
        return m[old]

    def whole(self, kind: str, a: int, b: int) -> tuple[int, int] | None:
        """The new range of a range that names every item of its kind, else None."""
        m = self.maps[kind]
        if m and a <= min(m) and b >= max(m):
            return min(m.values()), max(m.values())
        return None


def rewrite(
    text: str,
    maps: dict[str, dict[int, int]],
    where: str,
    contents: tuple[int, int] = (0, 0),
) -> tuple[str, list[str]]:
    """text with every citation of a supplementary item outside HTML comments renumbered, and
    the changes made ("old -> new"). Between the offsets of contents (the Contents paragraph of
    the SI), "1–k" lists every item of its kind and is set to the number the SI holds (faults:
    "Supplementary Tables 1–10" with twelve held rewritten as a list of numbers; a count
    corrected by hand after an item was removed read as a citation of a missing item)."""
    mapper = Mapper(maps, where)
    out, last, changes = [], 0, []
    for m in CITE.finditer(mask(text)):
        listed = CONTENTS_RANGE.fullmatch(m.group(0))
        if listed and contents[0] <= m.start() < contents[1]:
            new = m.group(0)[: m.start(2) - m.start()] + f"1{EN}{len(maps[KINDS[m.group(1)]])}"
        else:
            new = recite(m, mapper, mapper.whole)
        if new != m.group(0):
            out += [text[last : m.start()], new]
            last = m.end()
            changes.append(f"{m.group(0)} -> {new}")
    out.append(text[last:])
    return "".join(out), changes


def in_comments(text: str, maps: dict[str, dict[int, int]]) -> list[str]:
    """Citations inside HTML comments that name a renumbered item (comments are not rewritten:
    they hold sources and history, where a number may be that of another version)."""
    out = []
    for c in COMMENT.finditer(text):
        for m in CITE.finditer(c.group(0)):
            kind = KINDS[m.group(1)]
            nums = [x for a, _la, b, _lb in elements(m) for x in ([a] if b is None else [a, b])]
            if any(maps[kind].get(x, x) != x for x in nums):
                line = text.count("\n", 0, c.start() + m.start()) + 1
                out.append(f"line {line}: {m.group(0)}")
    return out


def item_spans(si_text: str, kind: str) -> list[tuple[int, int, int]]:
    """(start, end, number) of each held item of a kind, in order: a figure's legend paragraph, a
    table's block, a note's section up to the next heading or rule, a data item's row."""
    visible = mask(si_text)
    if kind == "Table":
        found = [b for b in blocks(si_text) if b.key != REFERENCES]
        if any(b.number is None for b in found):
            raise SystemExit("the SI holds an empty table block: run --splice first")
        return [(b.start, b.end, b.number) for b in found]
    out = []
    for item in held_items(si_text)[kind]:
        if kind == "Note":
            stop = re.compile(r"^(?:#{1,3} |---\s*$)", re.M).search(visible, item.start + 1)
        elif kind == "Fig.":
            stop = re.compile(r"\n[ \t]*\n").search(visible, item.start)
        else:
            stop = re.compile(r"\n").search(visible, item.start)
        end = stop.start() if stop else len(si_text)
        end = item.start + len(si_text[item.start : end].rstrip())
        out.append((item.start, end, item.number))
    return out


def reorder(si_text: str) -> str:
    """The SI with the items of each kind in ascending order: the items, sorted by number, take
    the places the items of their kind hold now."""
    for kind in KIND_ORDER:
        spans = item_spans(si_text, kind)
        if any(a[1] > b[0] for a, b in zip(spans, spans[1:], strict=False)):
            raise SystemExit(f"SI: the Supplementary {kind} items overlap")
        texts = [si_text[s:e] for s, e, _ in sorted(spans, key=lambda x: x[2])]
        for (s, e, _), new in reversed(list(zip(spans, texts, strict=True))):
            si_text = si_text[:s] + new + si_text[e:]
    return si_text


@dataclass
class Plan:
    order: Order
    before: dict[str, str]  # file name -> text as it is
    texts: dict[str, str]  # file name -> text with the new numbers (the SI not yet spliced)
    changes: dict[str, list[str]]
    comments: dict[str, list[str]]

    @property
    def needed(self) -> bool:
        return self.texts != self.before


def renumber_plan(texts: dict[str, str]) -> Plan:
    """The new numbers of the supplementary items, and the three texts with them. texts: the
    main text, the Methods and the SI by file name."""
    main, methods, si = (texts[k] for k in ("main_text.md", "methods_main.md", SI_NAME))
    if "<!-- si11:" in si:
        raise SystemExit("the SI still holds blocks of v11: run --splice first")
    table_numbers(si, complete=True)
    o = citation_order(main, methods, si)
    if o.unknown:
        raise SystemExit("cited, but not held by the SI: " + "; ".join(o.unknown))
    maps = o.maps()
    new, changes, comments = {}, {}, {}
    for name, text in texts.items():
        span = contents_span(text) if name == SI_NAME else (0, 0)
        new[name], changes[name] = rewrite(text, maps, name, span)
        comments[name] = in_comments(text, maps)
    new[SI_NAME] = reorder(new[SI_NAME])
    after = citation_order(new["main_text.md"], new["methods_main.md"], new[SI_NAME])
    for kind in KIND_ORDER:
        nums = list(range(1, len(o.held[kind]) + 1))
        if after.held[kind] != nums or after.order[kind] != nums:
            raise SystemExit(f"renumbering Supplementary {kind} items did not put them in order")
    check_contents(new[SI_NAME], after.held)
    return Plan(o, dict(texts), new, changes, comments)


ELSEWHERE = (
    "Not rewritten, to be brought into line by hand or by their own scripts: HTML comments "
    "(listed above when they name a renumbered item); response_letter.md; the plan deviations "
    "of the Supplementary Data (scripts/revision/write_plan_deviations.py), which name "
    "Supplementary Notes and Tables; and any deposited file or page that names a supplementary "
    "item by its number."
)


def plan_report(plan: Plan, numbering: Numbering) -> str:
    o, maps = plan.order, plan.order.maps()
    names = {num: slug for slug, num in numbering.tables.items()}
    lines = ["Supplementary items by first citation (manuscript, then SI):"]
    for kind in KIND_ORDER:
        lines.append(f"  {kind}: {len(o.held[kind])} held")
        for old in o.order[kind]:
            new = maps[kind][old]
            if old in o.in_manuscript[kind]:
                at = o.where.get((kind, old), "named only in a list of all items")
            elif old in o.in_si[kind]:
                at = o.where[(kind, old)] + " (not cited in the manuscript)"
            else:
                at = "not cited"
            name = f" [{names[old]}]" if kind == "Table" and old in names else ""
            arrow = f"{old} -> {new}" if old != new else f"{old} stays"
            lines.append(f"    {arrow}{name}: {at}")
    if not plan.needed:
        lines.append("Every item is numbered in order of first citation; nothing to renumber.")
        return "\n".join(lines)
    if not any(plan.order.changed().values()):
        lines.append("Every item keeps its number; only the counts of the Contents change.")
    lines.append("Citations to rewrite:")
    for name, changes in plan.changes.items():
        lines.append(f"  {name}: {len(changes)}")
        lines += [f"    {c}" for c in dict.fromkeys(changes)]
    for name, found in plan.comments.items():
        if found:
            lines.append(f"  {name}, in HTML comments (left as they are):")
            lines += [f"    {c}" for c in found]
    figs = plan.order.changed()["Fig."]
    if figs:
        moves = ", ".join(f"sfig{a} -> sfig{b}" for a, b in sorted(figs.items()))
        lines.append(
            f"Figure files that must follow (figures/, .png and .pdf): {moves}. In SFIG_NUMBER "
            "of scripts/revision/make_figures_v12.py, replace each of these numbers by its new "
            "number and rebuild with --prune; until then the SI would show a figure under "
            "another figure's legend."
        )
    lines.append(ELSEWHERE)
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------
# Build and main


@dataclass
class Built:
    tables: dict[str, SITable]
    table4: pd.DataFrame
    sources: str
    refs: dict
    inp: Inputs

    def rendered(self, numbering: Numbering) -> dict[str, str]:
        out = {table_key(slug): render(t, numbering) for slug, t in self.tables.items()}
        out[REFERENCES] = references_block(self.refs)
        return out

    @property
    def refs_text(self) -> str:
        return json.dumps(self.refs, indent=2, ensure_ascii=False) + "\n"


def build_all(folder: Folder, inp: Inputs | None = None) -> Built:
    inp = inp or Inputs()
    tables = build_si_tables(inp)
    full, facts = sensitivity_full(inp)
    if not full.equals(tables["sensitivity"].df):
        raise SystemExit("Table 4 and the Supplementary Table of full results differ")
    t4 = main_table4(full, facts)
    return Built(tables, t4, table4_sources(t4, full, facts), references_si(folder, inp), inp)


def files_of(folder: Folder, built: Built, numbering: Numbering) -> dict[Path, str]:
    """Every file the build writes, with its text (the manifests apart)."""
    out = {}
    for key, block in built.rendered(numbering).items():
        if key == REFERENCES:
            out[folder.tables_si / "references.md"] = block + "\n"
        else:
            number = numbering.tables[key.removeprefix("table:")]
            out[folder.tables_si / f"table{number}.md"] = block + "\n"
    out[folder.table4] = csv_text(built.table4)
    out[folder.table4_sources] = built.sources
    out[folder.refs_si] = built.refs_text
    return out


def write_outputs(folder: Folder, built: Built, numbering: Numbering, spliced: bool) -> None:
    files = files_of(folder, built, numbering)
    folder.tables_si.mkdir(parents=True, exist_ok=True)
    folder.table4.parent.mkdir(parents=True, exist_ok=True)
    for old in folder.tables_si.glob("table*.md"):
        old.unlink()
    for p, text in files.items():
        p.write_text(text)
    inp = built.inp
    head = {
        "script": SCRIPT_REL,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "run": {
            "folder": RUN_REL,
            "label": inp.manifest["label"],
            "commit": inp.manifest["commit"],
            "created_at": inp.manifest["created_at"],
        },
        "inputs_sha256": dict(sorted(inp.read.items())),
    }
    main = [folder.table4, folder.table4_sources]
    folder.table4_manifest.write_text(
        json.dumps(
            head
            | {
                "outputs_sha256": {folder.rel(p): v8.sha256(p) for p in main},
                "rows": {"panel_a": len(T4_A_ROWS), "panel_b": len(T4_B_ROWS)},
            },
            indent=2,
        )
        + "\n"
    )
    si = [p for p in files if p not in main]
    (folder.tables_si / "build_manifest.json").write_text(
        json.dumps(
            head
            | {
                "written": [folder.rel(p) for p in si],
                "outputs_sha256": {folder.rel(p): v8.sha256(p) for p in si},
                "spliced_into": folder.rel(folder.si) if spliced else None,
                "numbers": dict(sorted(numbering.tables.items(), key=lambda kv: kv[1])),
                "not_held_by_the_si": numbering.missing,
                "rows": {slug: len(t.df) for slug, t in built.tables.items()},
            },
            indent=2,
        )
        + "\n"
    )


def summary(built: Built, numbering: Numbering) -> str:
    order = sorted(built.tables, key=numbering.tables.get)
    rows = ", ".join(f"{numbering.tables[s]} {s}: {len(built.tables[s].df)} rows" for s in order)
    return (
        f"{len(built.tables)} SI tables ({rows}); main Table 4: {len(T4_A_ROWS)} and "
        f"{len(T4_B_ROWS)} rows; references: {len(built.refs['references'])}"
    )


def warn_missing(numbering: Numbering) -> None:
    for note in numbering.missing:
        print(f"NOTE: a table's note cites {note}, which the SI does not hold yet")


def run_check(folder: Folder, built: Built, si_only_ok: bool) -> str:
    text = folder.si.read_text()
    if "<!-- si11:" in text:
        raise SystemExit(f"{folder.rel(folder.si)}: still holds blocks of v11; run --splice")
    numbering = numbering_of(text, complete=True)
    stale = []
    if splice(text, built.rendered(numbering)) != text:
        stale.append(folder.rel(folder.si))
    for p, want in files_of(folder, built, numbering).items():
        if not p.exists() or p.read_text() != want:
            stale.append(folder.rel(p))
    extra = set(folder.tables_si.glob("table*.md")) - set(files_of(folder, built, numbering))
    stale += [folder.rel(p) for p in sorted(extra)]
    check_si_references(text)
    counts = check_numbering(
        folder.main_text.read_text(), folder.methods.read_text(), text, si_only_ok
    )
    if numbering.missing:
        raise SystemExit(
            "a table's note cites an item the SI does not hold: " + "; ".join(numbering.missing)
        )
    if stale:
        raise SystemExit("stale: " + ", ".join(stale))
    return (
        f"{len(built.tables)} SI tables, main Table 4 and {len(built.refs['references'])} "
        "references current; supplementary items numbered in order of first citation: "
        + ", ".join(f"{k} 1–{v}" for k, v in counts.items())
    )


def run_splice(folder: Folder, built: Built) -> Numbering:
    text = folder.si.read_text()
    numbering = numbering_of(text, complete=True)
    new = splice(text, built.rendered(numbering))
    try:
        check_si_references(new)
    except SystemExit as exc:
        print(f"NOTE (the splice goes on; --check will fail on it): {exc}")
    folder.si.write_text(new)
    write_outputs(folder, built, numbering, spliced=True)
    return numbering


def run_renumber(folder: Folder, built: Built, write: bool) -> str:
    paths = {"main_text.md": folder.main_text, "methods_main.md": folder.methods}
    paths[SI_NAME] = folder.si
    texts = {name: p.read_text() for name, p in paths.items()}
    before = numbering_of(texts[SI_NAME], complete=True)
    if splice(texts[SI_NAME], built.rendered(before)) != texts[SI_NAME]:
        raise SystemExit("the table blocks of the SI are not current: run --splice first")
    plan = renumber_plan(texts)
    report = plan_report(plan, before)
    if not write or not plan.needed:
        return report + ("" if write else "\nNothing was written (add --write to apply).")
    after = numbering_of(plan.texts[SI_NAME], complete=True)
    plan.texts[SI_NAME] = splice(plan.texts[SI_NAME], built.rendered(after))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup = folder.tables_si / "before_renumber" / stamp
    backup.mkdir(parents=True, exist_ok=False)
    for name, p in paths.items():
        shutil.copy2(p, backup / name)
    for name, p in paths.items():
        p.write_text(plan.texts[name])
    write_outputs(folder, built, after, spliced=True)
    log = folder.tables_si / "renumbering.json"
    done = json.loads(log.read_text()) if log.exists() else {"script": SCRIPT_REL, "applied": []}
    done["applied"].append(
        {
            "at": stamp,
            "old_to_new": {
                k: {str(a): b for a, b in m.items()} for k, m in plan.order.maps().items()
            },
            "first_cited": {f"{k} {x}": w for (k, x), w in plan.order.where.items()},
            "citations_rewritten": {name: len(c) for name, c in plan.changes.items()},
            "tables": dict(sorted(after.tables.items(), key=lambda kv: kv[1])),
            "copies_of_the_files_before": folder.rel(backup),
        }
    )
    log.write_text(json.dumps(done, indent=2, ensure_ascii=False) + "\n")
    warn_missing(after)
    return report + f"\nWritten; the files as they were: {folder.rel(backup)}. Now run --check."


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dir", type=Path, default=V12, help="the manuscript folder")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--splice", action="store_true", help="write the tables into the SI")
    mode.add_argument("--check", action="store_true", help="fail if any output is stale")
    mode.add_argument(
        "--renumber", action="store_true", help="report the numbers by first citation"
    )
    ap.add_argument("--write", action="store_true", help="with --renumber: apply the numbers")
    ap.add_argument(
        "--si-only-ok",
        action="store_true",
        help="with --check: accept an item cited only in the SI",
    )
    args = ap.parse_args(argv)
    if args.write and not args.renumber:
        ap.error("--write goes with --renumber")
    folder = Folder(args.dir)
    built = build_all(folder)
    if args.check:
        print(run_check(folder, built, args.si_only_ok))
    elif args.renumber:
        print(run_renumber(folder, built, args.write))
    elif args.splice:
        numbering = run_splice(folder, built)
        warn_missing(numbering)
        print(summary(built, numbering) + "; spliced: yes")
    else:
        text = folder.si.read_text() if folder.si.exists() else None
        numbering = numbering_of(text, complete=False)
        write_outputs(folder, built, numbering, spliced=False)
        warn_missing(numbering)
        print(summary(built, numbering) + "; spliced: no")


if __name__ == "__main__":
    main()
