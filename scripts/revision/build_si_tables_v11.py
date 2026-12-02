"""Manuscript v11: the Supplementary Tables, the SI references and main-text Table 6, with the
standardized-unit level.

v11 reports collaboration at two co-primary levels, institutions and standardized units (first
author, 30 Nov 2026). This script writes:

- main-text Table 6: v10's table (every v10 value kept) with a second primary row for the
  standardized units, directly under the institution primary row, and, in its "Network nodes"
  category, "Institution × domain as nodes" (between units and institutions; an upper bound for
  joining units) and "Standardized units with close pairs merged" (an upper bound for close
  pairs the rules kept apart). Their network values are read from the standardized-unit run
  (outputs_v2/analysis_v2_1/units_std_v2) and the close-pairs-merged run
  (units_std_v2_close_merged); their interdisciplinarity cells say that those results do not
  depend on the node definition;
- Supplementary Tables 1-10, numbered in order of first citation in the assembled manuscript
  (main text up to the Methods, the Methods, then the end matter and legends). v10's seven tables
  are rebuilt by build_si_tables_v10.py (imported, never edited) and renumbered (TABLE_NUMBERS,
  with the cross-references in their notes); three tables are new: the four levels of nodes by
  period with the close-pairs-merged level as a fifth block (3), the standardized units'
  participation, retention and ties within institutions (4), and the hand check of the
  standardized units (8). Every value is read from a saved output file whose SHA-256 is checked
  against its run's manifest; nothing is typed in;
- the SI references (the five of v10, found by DOI in manuscript_v11/references.json).

With --splice, the blocks between
    <!-- si11:tableN begin ... -->  and  <!-- si11:tableN end -->,   and
    <!-- si11:references begin ... --> and <!-- si11:references end -->
in manuscript_v11/supplementary_information.md are replaced by fresh ones. --check exits non-zero
when any block, Table 6, its sources or references_si.json differs from a fresh build, when the
SI's references are not numbered in order of first appearance, or when the supplementary items
are not numbered in order of first citation across the assembled manuscript (or a citation names
an item the SI does not hold, or an "[SI: ...]" placeholder is left).

v10 stays reproducible: this script writes only under manuscript_v11/.

Run with the project's Python:
    /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
        scripts/revision/build_si_tables_v11.py --splice
    /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
        scripts/revision/build_si_tables_v11.py --check
"""

import argparse
import importlib.util
import json
import math
import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
V10_BUILDER = ROOT / "scripts" / "revision" / "build_si_tables_v10.py"
V11 = ROOT / "manuscript_v11"
OUT_SI = V11 / "tables_si"
SI = V11 / "supplementary_information.md"
MAIN_TEXT = V11 / "main_text.md"
METHODS = V11 / "methods_main.md"
REFS_MAIN = V11 / "references.json"
REFS_SI = V11 / "references_si.json"
MAIN_T6 = V11 / "tables_main" / "table6_sensitivity.csv"
MAIN_T6_SOURCES = V11 / "tables_main" / "table6_sensitivity_sources.md"
MAIN_T6_MANIFEST = V11 / "tables_main" / "table6_build_manifest.json"
SCRIPT_REL = "scripts/revision/build_si_tables_v11.py"
UNITS_REL = "outputs_v2/analysis_v2_1/units_std_v2"
CLOSE_REL = "outputs_v2/analysis_v2_1/units_std_v2_close_merged"
COMMON_REL = "outputs_v2/analysis_v2_1/units_std_v2_common_publications"
CHECK_REL = "outputs_v2/unit_std/v2/check"
BREAKDOWN_REL = f"{CHECK_REL}/breakdown_r2/breakdown.json"


def _load_v10():
    spec = importlib.util.spec_from_file_location("build_si_tables_v10_for_v11", V10_BUILDER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


v10 = _load_v10()
v9, v8 = v10.v9, v10.v8
Inputs, Table, frame = v10.Inputs, v10.Table, v10.frame
DASH, RUN_REL, ANALYSIS_CODE = v10.DASH, v10.RUN_REL, v10.ANALYSIS_CODE
T6_CATEGORY, T6_ANALYSIS, T6_WHY = v10.T6_CATEGORY, v10.T6_ANALYSIS, v10.T6_WHY
T6_NODES, T6_PUBS, T6_DOMAINS = v10.T6_NODES, v10.T6_PUBS, v10.T6_DOMAINS
T6_LCC, T6_POS, T6_SM, T6_OR, T6_DIFF = v10.T6_LCC, v10.T6_POS, v10.T6_SM, v10.T6_OR, v10.T6_DIFF
T6_COLUMNS, RESULTS = v10.T6_COLUMNS, v10.RESULTS
PERIODS = v8.PERIODS
FIRST, LAST = PERIODS[0], PERIODS[-1]
n, pcv, dec, rng, wl = v8.n, v8.pcv, v8.dec, v8.rng, v8.wl

# --------------------------------------------------------------------------------------------
# Main-text Table 6

PRIMARY_INSTITUTIONS = "Primary analysis, institutions"
PRIMARY_UNITS = "Primary analysis, standardized units"
INSTITUTION_DOMAIN = "Institution × domain as nodes"
CLOSE_MERGED = "Standardized units with close pairs merged"
AFFILIATION_STRINGS = "Affiliation strings as nodes"
# the interdisciplinarity cells of the rows whose nodes do not enter the interdisciplinarity
# model (a publication's span counts its units' domains; the institution count is unchanged)
AS_PRIMARY = "As primary; does not depend on the nodes"
PRIMARY_WHY = {
    PRIMARY_INSTITUTIONS: "Shows where collaboration is hosted; reference for the other rows",
    PRIMARY_UNITS: (
        "Shows where collaboration is carried out; reference for standardized units with close "
        "pairs merged"
    ),
}


def new_rows_spec(close: dict) -> list[dict]:
    """The rows v11 adds: (where, level folder, level name, category, analysis, why, nodes)."""
    return [
        {
            "after": PRIMARY_INSTITUTIONS,
            "run": UNITS_REL,
            "level": "standardized_units",
            "category": "Primary analysis",
            "analysis": PRIMARY_UNITS,
            "why": PRIMARY_WHY[PRIMARY_UNITS],
            "nodes": (
                "Standardized units: departments, divisions, schools, centers, institutes and "
                "laboratories, standardized within each institution"
            ),
        },
        {
            "after": AFFILIATION_STRINGS,
            "run": UNITS_REL,
            "level": "institution_domain",
            "category": "Network nodes",
            "analysis": INSTITUTION_DOMAIN,
            "why": (
                "Tests connectivity between the unit and institution levels; an upper bound for "
                "joining units of one domain"
            ),
            "nodes": "Institution × domain: the standardized units of one institution in one "
            "domain as one node",
        },
        {
            "after": INSTITUTION_DOMAIN,
            "run": CLOSE_REL,
            "level": "standardized_units_close_merged",
            "category": "Network nodes",
            "analysis": CLOSE_MERGED,
            "why": (
                "Tests whether units that the rules kept apart but that may be one unit change "
                "connectivity; an upper bound, as chained merges also join some different units"
            ),
            "nodes": (
                "Standardized units, with close pairs (same institution and domain, similar "
                f"names) merged: {v8.n(close['standardized_units_merged_away'])} fewer units"
            ),
        },
    ]


def unit_csv(inp: Inputs, run_rel: str, rel: str, level: str | None = None) -> pd.DataFrame:
    """A file of a unit-level run (its SHA-256 recorded), cut to one level when it has several."""
    df = pd.read_csv(inp.file(f"{run_rel}/{rel}"))
    if level is not None and "level" in df.columns:
        df = df[df["level"] == level].drop(columns="level")
        if df.empty:
            raise SystemExit(f"{run_rel}/{rel}: no rows of level {level!r}")
    return df


def one(df: pd.DataFrame, **match) -> pd.Series:
    rows = df
    for k, v in match.items():
        rows = rows[rows[k] == v]
    if len(rows) != 1:
        raise SystemExit(f"expected one row for {match}, found {len(rows)}")
    return rows.iloc[0]


def position_of(r: pd.Series) -> str:
    """below / inside / above the null band (as v8 computes it)."""
    if r["observed"] < r["band_lo"]:
        return "below"
    if r["observed"] > r["band_hi"]:
        return "above"
    return "inside"


def period_label(window: str) -> str:
    """'2016-2019' as '2016–2019', '2024-2024' as '2024'."""
    a, _, b = window.partition("-")
    return a if not b or a == b else f"{a}–{b}"


def join_years(labels: list[str]) -> str:
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]


def position_text(lcc: dict[str, str], tr: dict[str, str]) -> str:
    """The null-model position cell from the positions by period: v9's wording when the largest
    component is below and transitivity above in every period; otherwise each measure on its own,
    with the periods that differ named (fault: v9's 'in k of n' form hid that transitivity fell
    below the band in 2024 and 2025 at the unit level)."""
    n = len(PERIODS)
    if set(lcc) != set(PERIODS) or set(tr) != set(PERIODS):
        raise SystemExit("null-model positions: not one per period")
    if all(v == "below" for v in lcc.values()) and all(v == "above" for v in tr.values()):
        return "Largest component below, transitivity above, every period"

    def part(name: str, pos: dict[str, str], want: str) -> str:
        k = sum(v == want for v in pos.values())
        if k == n:
            return f"{name} {want}, every period"
        words = {"inside": "inside the band", "below": "below", "above": "above"}
        others = []
        for other in ("below", "inside", "above"):
            if other == want:
                continue
            ps = [period_label(p) for p in PERIODS if pos[p] == other]
            if ps:
                others.append(f"{words[other]} in {join_years(ps)}")
        return f"{name} {want} in {k} of {n} periods ({'; '.join(others)})"

    return f"{part('Largest component', lcc, 'below')}; {part('transitivity', tr, 'above')}"


def network_cells(inp: Inputs, run_rel: str, level: str) -> dict[str, str]:
    """Largest component in 2025, null-model positions and the size-matched change for one
    level of a unit-level run, formatted as v9/v10 format the institution rows."""
    net = unit_csv(inp, run_rel, "a3_network/network_by_window.csv", level)
    null = unit_csv(inp, run_rel, "a4_null/null_by_window.csv", level)
    diffs = unit_csv(inp, run_rel, "a2_structure/subsample_differences.csv", level)
    lcc = one(net, family="period", variant="main", window=LAST)["lcc_share"]
    pos = {}
    for metric in ("lcc_share", "transitivity"):
        pos[metric] = {
            p: position_of(
                one(null, family="period", variant="main", null_rows="all", window=p, metric=metric)
            )
            for p in PERIODS
        }
    d = one(
        diffs,
        family="period",
        variant="main",
        window_from=FIRST,
        window_to=LAST,
        metric="lcc_share",
    )
    return {
        T6_LCC: v8.pcv(lcc),
        T6_POS: position_text(pos["lcc_share"], pos["transitivity"]),
        T6_SM: v8.points(d["mean_difference"], d["p2_5"], d["p97_5"]),
    }


AFFILIATION_STRINGS = "Affiliation strings as nodes"


def affiliation_text_change(inp: Inputs) -> str:
    """The size-matched change in the largest-component share, 2016-2019 to 2025, with
    affiliation strings as nodes, from the unit-level run's affiliation-text level (fault: v10's
    Table 6 left it as not computed after Fig. 1d had come to plot it)."""
    diffs = unit_csv(inp, UNITS_REL, "a2_structure/subsample_differences.csv", "affiliation_text")
    d = one(
        diffs,
        family="period",
        variant="main",
        window_from=FIRST,
        window_to=LAST,
        metric="lcc_share",
    )
    return v8.points(d["mean_difference"], d["p2_5"], d["p97_5"])


RETRACTED = "Without retracted publications"


def retracted_in_years(ann: pd.DataFrame, first: int, last: int) -> int:
    """Retracted network-series publications of the years first-last, from the annual counts."""
    years = ann["year"].astype(int)
    return int(ann.loc[years.between(first, last), "retracted_flagged"].sum())


def retracted_cell(inp: Inputs) -> tuple[str, str]:
    """(v10's cell, v11's cell) of the publications and years of the analysis without retracted
    publications. Fault (30 Nov 2026): the cell read "Network series, 2016–2025, without the 50
    retracted publications", but 50 is the count of the whole network series (1988-2025); the
    analysis re-fits only 2016-2025, which holds 46. The whole-series count of the run's annual
    counts must equal the cohort reconciliation's, which v10's cell reads."""
    ann = inp.csv("a1_a2_counts/annual_counts.csv")
    total = v10.retracted_count(inp)
    if retracted_in_years(ann, int(ann["year"].min()), int(ann["year"].max())) != total:
        raise SystemExit("annual counts: retracted publications differ from the reconciliation")
    first, last = int(FIRST[:4]), int(LAST[-4:])
    k = retracted_in_years(ann, first, last)
    old = f"Network series, {first}–{last}, without the {n(total)} retracted publications"
    new = (
        f"Network series, {first}–{last}, without the {n(k)} retracted publications of those years"
    )
    return old, new


def close_summary(inp: Inputs) -> dict:
    return json.loads(inp.file(f"{CLOSE_REL}/close_merge/summary.json").read_text())


def check_runs(inp: Inputs) -> None:
    """Both unit-level runs were computed with the institution run of the v10 rows."""
    inst = json.loads(inp.file(f"{RUN_REL}/MANIFEST.json").read_text())
    for rel in (UNITS_REL, CLOSE_REL):
        man = json.loads(inp.file(f"{rel}/MANIFEST.json").read_text())
        ir = man.get("institution_run") or {}
        if ir.get("commit") != inst.get("commit") or man.get("scratch"):
            raise SystemExit(f"{rel}: computed with another institution run")


def main_table6(inp: Inputs) -> tuple[pd.DataFrame, str]:
    """v10's Table 6 (every value kept) with the standardized-unit primary row and the two
    node-level rows added, and its legend note."""
    t10, note10 = v10.main_table6(inp)
    check_runs(inp)
    if (t10[T6_ANALYSIS] == "Primary analysis").sum() != 1:
        raise SystemExit("main Table 6: v10's primary row has changed")
    t = t10.copy()
    first = t.index[t[T6_ANALYSIS] == "Primary analysis"][0]
    t.loc[first, T6_ANALYSIS] = PRIMARY_INSTITUTIONS
    t.loc[first, T6_WHY] = PRIMARY_WHY[PRIMARY_INSTITUTIONS]
    primary = t.loc[first]
    for spec in new_rows_spec(close_summary(inp)):
        row = {
            T6_CATEGORY: spec["category"],
            T6_ANALYSIS: spec["analysis"],
            T6_WHY: spec["why"],
            T6_NODES: spec["nodes"],
            T6_PUBS: primary[T6_PUBS],
            T6_DOMAINS: primary[T6_DOMAINS],
            **network_cells(inp, spec["run"], spec["level"]),
            T6_OR: AS_PRIMARY,
            T6_DIFF: AS_PRIMARY,
        }
        at = t.index[t[T6_ANALYSIS] == spec["after"]]
        if len(at) != 1:
            raise SystemExit(f"main Table 6: row {spec['after']!r} not found once")
        k = t.index.get_loc(at[0]) + 1
        t = pd.concat([t.iloc[:k], pd.DataFrame([row]), t.iloc[k:]], ignore_index=True)
    strings = t.index[t[T6_ANALYSIS] == AFFILIATION_STRINGS]
    if len(strings) != 1 or t.loc[strings[0], T6_SM] != DASH:
        raise SystemExit(f"main Table 6: v10's row {AFFILIATION_STRINGS!r} has changed")
    t.loc[strings[0], T6_SM] = affiliation_text_change(inp)
    retracted = t.index[t[T6_ANALYSIS] == RETRACTED]
    old, new = retracted_cell(inp)
    if len(retracted) != 1 or t.loc[retracted[0], T6_PUBS] != old:
        raise SystemExit(f"main Table 6: v10's row {RETRACTED!r} has changed")
    t.loc[retracted[0], T6_PUBS] = new
    df = frame(t.to_dict("records"))[T6_COLUMNS]
    if any(ANALYSIS_CODE.search(str(v)) for v in df.to_numpy().ravel()):
        raise SystemExit("main Table 6 holds an analysis code")
    if list(df[T6_ANALYSIS][:2]) != [PRIMARY_INSTITUTIONS, PRIMARY_UNITS]:
        raise SystemExit("main Table 6: the two primary rows are not first")
    check_dashes(df)
    return df, legend_note(note10)


def expected_dashes() -> set[tuple[str, str]]:
    """v10's dashes, under v11's name for the institution primary row (it has none), less the
    size-matched change with affiliation strings as nodes, which the unit-level run computed."""
    return v10.expected_dashes() - {(AFFILIATION_STRINGS, T6_SM)}


def check_dashes(df: pd.DataFrame) -> None:
    got = {(r[T6_ANALYSIS], c) for _, r in df.iterrows() for c in RESULTS if r[c] == DASH}
    if got != expected_dashes():
        raise SystemExit(
            "main Table 6: the dashes differ from those the legend names: "
            f"extra {sorted(got - expected_dashes())}, missing {sorted(expected_dashes() - got)}"
        )
    added = df[df[T6_ANALYSIS].isin([PRIMARY_UNITS, INSTITUTION_DOMAIN, CLOSE_MERGED])]
    if len(added) != 3 or (added[[T6_OR, T6_DIFF]] != AS_PRIMARY).to_numpy().any():
        raise SystemExit(
            "main Table 6: an added row's interdisciplinarity cell is not 'as primary'"
        )


def legend_note(note10: str) -> str:
    """v10's note, with the two primary rows, the dash list narrowed to the analyses it names,
    and the meaning of the added rows."""
    note = v10.retext(
        note10,
        [
            (
                "the interdisciplinarity results of the network-node analyses",
                "the interdisciplinarity results of ROR institutions only, of institutions merged "
                "into their parent organization, of affiliation strings as nodes",
            ),
            (
                # the unit-level run fills the size-matched change with affiliation strings as
                # nodes, so only its null-model position is left a dash (second-round check)
                "the null-model position and size-matched change with affiliation strings as nodes",
                "the null-model position with affiliation strings as nodes",
            ),
            (
                "each repeats the primary analysis",
                "each repeats the primary analysis at the institution level, or, for standardized "
                "units with close pairs merged, at the standardized-unit level,",
            ),
        ],
        "main Table 6 note (v11)",
    )
    return (
        note + " The two primary rows report the network series at two levels of nodes: "
        "institutions show where collaboration is hosted, standardized units where it is "
        "carried out. Interdisciplinarity does not depend on these node definitions (a "
        "publication's span counts the domains of its units), so the standardized-unit row and "
        'the institution × domain and close-pairs-merged rows read "' + AS_PRIMARY + '". '
        "Institution × domain joins all standardized units of one domain within an institution, "
        "and merging the close pairs joins units chained through similar names, so both are "
        "upper bounds for joining units."
    )


def main_table6_sources(t6: pd.DataFrame, note: str, inp: Inputs) -> str:
    v10_rows = t6[~t6[T6_ANALYSIS].isin([PRIMARY_UNITS, INSTITUTION_DOMAIN, CLOSE_MERGED])]
    base = v10.retext(
        v10.main_table6_sources(v10_rows, note),
        [
            (
                f"Written by `{v10.SCRIPT_REL}`",
                f"Written by `{SCRIPT_REL}` (through `{v10.SCRIPT_REL}`)",
            ),
            (
                "| Primary analysis | Primary analysis | none |",
                f"| Primary analysis | {PRIMARY_INSTITUTIONS} | none |",
            ),
        ],
        "main Table 6 sources (v11)",
    )
    close = close_summary(inp)
    lines = [
        base.rstrip("\n"),
        "",
        "Rows added in v11 (values read by `network_cells` from the unit-level runs; the "
        'interdisciplinarity cells read "' + AS_PRIMARY + '"):',
        "",
        "| Category | Row | Output |",
        "| --- | --- | --- |",
        f"| Primary analysis | {PRIMARY_UNITS} | {UNITS_REL}: a3_network/network_by_window.csv "
        "(level standardized_units, family period, variant main, 2025 lcc_share); "
        "a4_null/null_by_window.csv (lcc_share and transitivity, observed against band_lo and "
        "band_hi, five periods); a2_structure/subsample_differences.csv (2016-2019 to 2025, "
        "lcc_share) |",
        f"| Network nodes | {INSTITUTION_DOMAIN} | {UNITS_REL}: the same files, level "
        "institution_domain |",
        f"| Network nodes | {AFFILIATION_STRINGS} (size-matched change only) | {UNITS_REL}: "
        "a2_structure/subsample_differences.csv (level affiliation_text, family period, variant "
        "main, 2016-2019 to 2025, lcc_share) |",
        f"| Network nodes | {CLOSE_MERGED} | {CLOSE_REL}: the same files, level "
        "standardized_units_close_merged; close_merge/summary.json (standardized_units_merged_"
        f"away {close['standardized_units_merged_away']}, close_pairs {close['close_pairs']}, "
        f"node standardized units {close['node_standardized_units_before']} to "
        f"{close['node_standardized_units_after']}) |",
        "",
        f"Changed in v11: the Publications and years cell of {RETRACTED.lower()} counts the "
        "retracted publications of the years analyzed, not of the whole network series "
        f'("{retracted_cell(inp)[1]}"), from {RUN_REL}/a1_a2_counts/annual_counts.csv '
        "(retracted_flagged summed over 2016-2025; over all years it equals "
        "outputs_v2/l1_cohort/reconciliation.csv, network_series flag_retracted).",
        "",
        f"<!-- source: {UNITS_REL}/a3_network/network_by_window.csv; "
        f"{UNITS_REL}/a4_null/null_by_window.csv; {UNITS_REL}/a2_structure/"
        f"subsample_differences.csv; {CLOSE_REL}/a3_network/network_by_window.csv; "
        f"{CLOSE_REL}/a4_null/null_by_window.csv; {CLOSE_REL}/a2_structure/"
        f"subsample_differences.csv; {CLOSE_REL}/close_merge/summary.json -->",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------
# Supplementary Tables: v10's seven tables renumbered, and three new ones

# v10 number -> v11 number, in order of first citation in the assembled v11 manuscript: the
# four-level table (3) and the standardized units by period (4) are first cited in the Results
# before collaboration within and between institutions, and the hand check (8) in the
# sensitivity analyses, before the label checks of the Discussion.
TABLE_NUMBERS = {1: 1, 2: 2, 3: 5, 4: 6, 5: 7, 6: 9, 7: 10}
# The note on the standardized units (5) is first cited in the Discussion, before v10's Note 5
# (reproducibility), which the Methods cite first.
NOTE_NUMBERS = {1: 1, 2: 2, 3: 3, 4: 4, 5: 6}
NEW_TABLE_NUMBERS = {"levels": 3, "units": 4, "hand_check": 8}
NEW_NOTE_NUMBER = 5
SI_RENUMBER = re.compile(r"Supplementary (Tables?|Notes?) (\d+)((?:(?:–|, | and )\d+)*)(?!\d)")
# v10 Supplementary Data number -> v11 number, in order of first citation: the standardized units
# (v10's new item 15) are first cited in the Methods' Standardized units, right after Data 7
# (fault: the Methods named the file of the rules without citing it, so the full rules could not
# be found from the Methods)
DATA_NUMBERS = {**{i: i for i in range(1, 8)}, **{i: i + 1 for i in range(8, 15)}, 15: 8}


def renumber_data(text: str) -> str:
    """text with every v10 Supplementary Data number replaced by its v11 number (a list such as
    "8 and 14" is renumbered item by item and put in ascending order; a range such as "1–15" is
    left alone, as it covers every item)."""

    def one(m: re.Match) -> str:
        nums = sorted(DATA_NUMBERS[int(x)] for x in [m.group(1), *re.findall(r"\d+", m.group(2))])
        seps = re.findall(r", | and ", m.group(2))
        out = str(nums[0])
        for sep, x in zip(seps, nums[1:], strict=True):
            out += sep + str(x)
        return f"Supplementary Data {out}"

    return v10.DATA_CITE.sub(one, text)


def renumber_si(text: str) -> str:
    """text with every v10 Supplementary Table and Note number replaced by its v11 number (lists
    item by item; a range must stay a range of the same length). Figures and Data keep their
    numbers."""

    def one(m: re.Match) -> str:
        table = m.group(1).startswith("Table")
        mapping = TABLE_NUMBERS if table else NOTE_NUMBERS
        nums = [int(x) for x in re.findall(r"\d+", m.group(2) + m.group(3))]
        seps = re.findall(r"–|, | and ", m.group(3))
        new = [mapping[x] for x in nums]
        for i, sep in enumerate(seps):
            if sep == "–" and new[i + 1] - new[i] != nums[i + 1] - nums[i]:
                raise SystemExit(f"{m.group(0)!r}: the range is not a range after renumbering")
        out = str(new[0])
        for sep, x in zip(seps, new[1:], strict=True):
            out += sep + str(x)
        return f"Supplementary {m.group(1)} {out}"

    return SI_RENUMBER.sub(one, text)


def run_file(inp: Inputs, run_rel: str, rel: str) -> Path:
    """A file of a run folder, checked against the SHA-256 its MANIFEST.json records."""
    man = inp.ext_json(f"{run_rel}/MANIFEST.json")
    p = inp.file(f"{run_rel}/{rel}")
    if man.get("outputs_sha256", {}).get(rel) != inp.read[f"{run_rel}/{rel}"]:
        raise SystemExit(f"{run_rel}/{rel}: SHA-256 differs from the run manifest")
    return p


def run_csv(inp: Inputs, run_rel: str, rel: str) -> pd.DataFrame:
    return pd.read_csv(run_file(inp, run_rel, rel), keep_default_na=True)


def check_common_run(inp: Inputs) -> None:
    """The rows-per-level check was computed from this unit-level run."""
    man = inp.ext_json(f"{COMMON_REL}/MANIFEST.json")
    if man["run"]["manifest_sha256"] != v8.sha256(ROOT / UNITS_REL / "MANIFEST.json"):
        raise SystemExit(f"{COMMON_REL}: computed from another unit-level run")


POOLED = "2016-2025"
LEVEL_WINDOWS = [*PERIODS, POOLED]
LEVELS = [
    ("affiliation_text", "Affiliation text"),
    ("standardized_units", "Standardized units"),
    ("institution_domain", "Institution × domain"),
    ("institutions", "Institutions"),
]
CLOSE_LEVEL = ("standardized_units_close_merged", "Standardized units, close pairs merged")
NULL_LABEL = "null model mean (2.5th–97.5th percentile)"
SM_LABEL = "size-matched mean (2.5th–97.5th percentile)"
LCC_LABEL = "Largest connected component, % of nodes"
LEVEL_ROWS = [
    # (label, metric, kind)
    ("Publications", "n_rows", "observed"),
    ("Nodes", "n_nodes", "observed"),
    ("Ties", "n_edges", "observed"),
    (f"{LCC_LABEL}, observed", "lcc_share", "observed"),
    (f"{LCC_LABEL}, {NULL_LABEL}", "lcc_share", "null"),
    (f"{LCC_LABEL}, {SM_LABEL}", "lcc_share", "sm"),
    ("Transitivity, observed", "transitivity", "observed"),
    (f"Transitivity, {NULL_LABEL}", "transitivity", "null"),
    (f"Transitivity, {SM_LABEL}", "transitivity", "sm"),
    ("Connected components, observed", "n_components", "observed"),
    (f"Connected components, {NULL_LABEL}", "n_components", "null"),
]
COUNTS = {"n_rows", "n_nodes", "n_edges", "n_components"}
# compared between the two runs' levels tables (the close-merged run recomputes the four levels)
LEVEL_COMPARE = [
    "n_rows",
    "n_nodes",
    "n_edges",
    "lcc_share",
    "transitivity",
    "n_components",
    "lcc_share_null_mean",
    "transitivity_null_mean",
    "sm_lcc_share_mean",
    "sm_transitivity_mean",
]


def value(metric: str, v: object) -> str:
    if metric in COUNTS:
        return n(v)
    return pcv(v) if metric == "lcc_share" else dec(v, 3)


def band(metric: str, lo: object, hi: object) -> str:
    if metric in COUNTS:
        return rng(lo, hi, 0)
    return rng(lo, hi, 1, 100) if metric == "lcc_share" else rng(lo, hi, 3)


def level_cell(r: pd.Series, metric: str, kind: str) -> str:
    if kind == "observed":
        return value(metric, r[metric])
    if kind == "null":
        if not bool(r["null_computed"]):
            return DASH
        return (
            f"{value(metric, r[f'{metric}_null_mean'])} "
            f"({band(metric, r[f'{metric}_band_lo'], r[f'{metric}_band_hi'])})"
        )
    if pd.isna(r["size_matched_m"]):
        return DASH
    pre = f"sm_{metric}"
    return (
        f"{value(metric, r[f'{pre}_mean'])} ({band(metric, r[f'{pre}_p2_5'], r[f'{pre}_p97_5'])})"
    )


def levels_frames(inp: Inputs) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The four-level table of the unit-level run and the five-level table of the close-pairs-
    merged run, cut to the periods and the pooled window; the close-merged run's four levels must
    equal the unit-level run's (fault: a fifth block read beside levels of another run)."""
    main = run_csv(inp, UNITS_REL, "levels/levels_by_period.csv")
    close = run_csv(inp, CLOSE_REL, "levels/levels_by_period.csv")
    keep = lambda d: d[d["family"].isin(["period", "pooled"])].set_index(["level", "window"])  # noqa: E731
    main, close = keep(main), keep(close)
    want = {(lv, w) for lv, _ in LEVELS for w in LEVEL_WINDOWS}
    if set(main.index) != want:
        raise SystemExit(f"{UNITS_REL}: levels table does not hold the four levels by window")
    if set(close.index) != want | {(CLOSE_LEVEL[0], w) for w in LEVEL_WINDOWS}:
        raise SystemExit(f"{CLOSE_REL}: levels table does not hold the five levels by window")
    a = main[LEVEL_COMPARE].sort_index()
    b = close.loc[a.index, LEVEL_COMPARE]
    same = (a.isna() & b.isna()) | ((a - b).abs() <= 1e-12)
    if not same.to_numpy().all():
        raise SystemExit("the close-merged run's four levels differ from the unit-level run's")
    for lv, _ in [*LEVELS, CLOSE_LEVEL]:
        src = close if lv == CLOSE_LEVEL[0] else main
        nulls = {w: bool(src.loc[(lv, w), "null_computed"]) for w in LEVEL_WINDOWS}
        want_null = lv != "affiliation_text"
        if any(nulls[w] != want_null for w in PERIODS) or nulls[POOLED]:
            raise SystemExit(f"levels table: null model of {lv} not as the caption states")
    return main, close


def table3_levels(inp: Inputs) -> Table:
    main, close = levels_frames(inp)
    ms = {
        float(x)
        for src in (main, close)
        for x in src.loc[src.index.get_level_values("window") != POOLED, "size_matched_m"]
    }
    if len(ms) != 1:
        raise SystemExit("levels table: the size-matched m differs between levels or periods")
    rows = []
    for lv, label in [*LEVELS, CLOSE_LEVEL]:
        src = close if lv == CLOSE_LEVEL[0] else main
        for name, metric, kind in LEVEL_ROWS:
            if kind == "null" and lv == "affiliation_text":
                continue
            row = {"Level": label, "Measure": name}
            for w in LEVEL_WINDOWS:
                row[wl(w)] = level_cell(src.loc[(lv, w)], metric, kind)
            rows.append(row)
    check_common_run(inp)
    rows_by = run_csv(inp, COMMON_REL, "rows_by_level.csv")
    per = rows_by[rows_by["family"] == "period"]
    fewer = -per["standardized_units_minus_institutions"]
    if (per["standardized_units"] != per["institution_domain"]).any() or (fewer <= 0).any():
        raise SystemExit(f"{COMMON_REL}: rows per level not as the caption states")
    common = run_csv(inp, COMMON_REL, "common_publications.csv")
    wide = common.pivot_table(
        index=["level", "family", "window"], columns="basis", values="lcc_share"
    ).dropna()
    shift = (wide["all rows"] - wide["publications with a standardized unit"]).abs().max()
    if set(wide.index.get_level_values("level")) != {"affiliation_text", "institutions"}:
        raise SystemExit(f"{COMMON_REL}: common-publication networks not of the two levels")
    caption = [
        "Levels of nodes from the finest to the coarsest (Methods). The fifth block is the "
        "sensitivity analysis with close pairs of standardized units merged (main-text Table 6); "
        "its run recomputed the other four levels, which equal the first four blocks. "
        "Publications are the network-series publications with at least one node of the level: "
        f"the standardized-unit and institution × domain levels hold {n(fewer.min())}–"
        f"{n(fewer.max())} fewer per period than the institution level, those whose only units "
        'are coded "unit not specified" or have no institution. Built only from the publications '
        "with a standardized unit, the institution and affiliation-text networks change their "
        f"largest-component share by at most {100 * shift:.1f} percentage points in any period "
        "or window.",
        "Null model: 1,000 randomizations per period that keep each publication's number of "
        "nodes and each node's number of publications; not computed for affiliation text or for "
        f"2016–2025 ({DASH}). Samples of equal size (size-matched): {n(ms.pop())} publications "
        "drawn without replacement from each period at each level, 1,000 draws; the percentiles "
        "describe each measure at a common size and are not confidence intervals. The "
        "institution and standardized-unit rows repeat values of main-text Tables 2 and 3 and "
        "Supplementary Table 2 for comparison, and main-text Fig. 1d plots the largest-component "
        "shares of the first four blocks. The 2019–2025 windows, the second null model of the "
        "standardized units and the partners of each node are in the output files "
        "(Supplementary Data 8).",
    ]
    return Table(
        NEW_TABLE_NUMBERS["levels"],
        "Network measures by period at four levels of nodes, and with close pairs of "
        "standardized units merged",
        frame(rows),
        caption,
        [
            f"{UNITS_REL}/levels/levels_by_period.csv (families period and pooled; four levels)",
            f"{CLOSE_REL}/levels/levels_by_period.csv (level standardized_units_close_merged; "
            "the other four levels checked equal to the unit-level run)",
            f"{COMMON_REL}/rows_by_level.csv (family period); common_publications.csv "
            f"(largest shift {shift:.4f})",
        ],
    )


TIERS = [
    ("no partner", "No partner"),
    ("1-2 partners", "1–2 partners"),
    ("3-9 partners", "3–9 partners"),
    ("10 or more partners", "10 or more partners"),
]


def sm_cell(share: object, lo: object, hi: object) -> str:
    return f"{pcv(share)} ({rng(lo, hi, 1, 100)})"


def table4_units(inp: Inputs) -> Table:
    tiers = run_csv(inp, UNITS_REL, "a7_participation/tiers_by_window.csv")
    ret = run_csv(inp, UNITS_REL, "a7_participation/retention.csv")
    ties = run_csv(inp, UNITS_REL, "a13_within_between/tie_kinds_by_window.csv")
    tiers = tiers[
        (tiers.family == "period") & (tiers.variant == "main") & (tiers.basis == "size_matched")
    ]
    ret = ret[(ret.family == "period") & (ret.variant == "main")]
    ties = ties[ties.variant == "main"]
    rows = []
    for tier, label in TIERS:
        row = {"Measure": f"{label}, % of standardized units, {SM_LABEL}"}
        for w in PERIODS:
            r = one(tiers, window=w, tier=tier)
            row[wl(w)] = sm_cell(r["share"], r["p2_5"], r["p97_5"])
        rows.append(row)
    for w in PERIODS:
        total = tiers.loc[tiers.window == w, "share"].sum()
        if abs(total - 1) > 1e-9:
            raise SystemExit(f"tiers of {w} do not add up to 100%")
    pairs = list(zip(PERIODS[:-1], PERIODS[1:], strict=True))
    sm = ret[ret.basis == "size_matched"]
    full = ret[ret.basis == "full"]
    if len(sm) != len(pairs) or len(full) != len(pairs) or (full.new_since_year != 2016).any():
        raise SystemExit("retention: not one row per pair of consecutive periods")
    keep = {"Measure": f"Present in the next period (retention), %, {SM_LABEL}"}
    enter = {"Measure": f"Absent from the previous period (entry), %, {SM_LABEL}"}
    new = {"Measure": "Not present in any earlier period since 2016, %, full periods"}
    for d in (keep, enter, new):
        d.update(dict.fromkeys(map(wl, PERIODS), DASH))
    for a, b in pairs:
        r = one(sm, window_from=a, window_to=b)
        keep[wl(a)] = sm_cell(r["retention"], r["retention_p2_5"], r["retention_p97_5"])
        enter[wl(b)] = sm_cell(r["entry"], r["entry_p2_5"], r["entry_p97_5"])
        new[wl(b)] = pcv(one(full, window_from=a, window_to=b)["new_since_2016"])
    rows += [keep, enter, new]
    within = {"Measure": "Ties joining two standardized units of one institution, % of ties"}
    weight = {"Measure": "Tie weight within one institution, % of tie weight"}
    for w in PERIODS:
        r = one(ties, family="period", window=w)
        within[wl(w)] = pcv(r["share_ties_within"])
        weight[wl(w)] = pcv(r["share_tie_weight_within"])
    rows += [within, weight]
    pooled = one(ties, family="pooled", window=POOLED)
    if pooled["n_ties_within"] + pooled["n_ties_between"] != pooled["n_ties"]:
        raise SystemExit("tie kinds: within and between do not add up to the ties")
    full_ret = full["retention"]
    m = {int(x) for x in sm["m"]}
    if len(m) != 1:
        raise SystemExit("retention: the size-matched m differs between periods")
    caption = [
        "Standardized units of the network series. Partners are the distinct standardized units "
        "joined to a standardized unit by a tie, in the tiers used for institutions; main-text "
        "Fig. 2 shows the tiers, retention and entry beside the institutions'. Retention is the "
        "share of a period's standardized units present in the next period, shown under the "
        "earlier period; entry is the share of a period's standardized units absent from the "
        "previous period, shown under the later period. Samples of equal size (size-matched): "
        f"{n(m.pop())} publications per period, 1,000 draws; the percentiles are not confidence "
        f"intervals. Between full periods, retention was {pcv(full_ret.min())}–"
        f"{pcv(full_ret.max())}%.",
        "A tie within one institution joins two standardized units of the same institution, and "
        "the tie weight sums the fractional weights of the ties (Methods). Over 2016–2025, "
        f"{n(pooled['n_ties_within'])} of {n(pooled['n_ties'])} ties "
        f"({pcv(pooled['share_ties_within'])}%) joined standardized units of one institution and "
        f"carried {pcv(pooled['share_tie_weight_within'])}% of the tie weight. Single-year "
        "windows, two-year rolling windows and the 2019–2025 windows are in the output files "
        "(Supplementary Data 8).",
    ]
    return Table(
        NEW_TABLE_NUMBERS["units"],
        "Standardized units by period: partners, retention and entry, and ties within institutions",
        frame(rows),
        caption,
        [
            f"{UNITS_REL}/a7_participation/tiers_by_window.csv (family period, variant main, "
            "basis size_matched); a7_participation/retention.csv (family period; basis "
            "size_matched: retention, entry; basis full: retention, new_since_2016); "
            "a13_within_between/tie_kinds_by_window.csv (variant main; families period and "
            "pooled)"
        ],
    )


def wilson(k: int, total: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Wilson score interval of k of total."""
    p = k / total
    den = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / den
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / den
    return centre - half, centre + half


CLASS_LABELS = {
    # fault (30 Nov 2026): "the same normalized name at different sites" read as every pair at
    # two sites, but class (a) is identical keys kept apart by the site rule: of its 7 pairs
    # judged Same, one names one site spelled two ways and two have a side with no site, so the
    # sensitivity reading recounts only 4 (breakdown_r2/breakdown.json, class_a_note)
    "a": "the same normalized name, kept apart only by the site rule",
    "b": "spelling, plural, hyphenation or acronym",
    "c": "one name holds all the words of the other",
    "d": "other wording",
}


def verdict_row(label: str, d: dict, *, check: bool = True) -> dict:
    """One row of the hand-check table; the interval in the file is recomputed from its counts
    (fault: an interval carried from another row or rounded twice)."""
    judged = d["same"] + d["different"]
    if judged != d.get("judged", judged) or d["same"] + d["different"] + d["cant_tell"] != d.get(
        "pairs", d["same"] + d["different"] + d["cant_tell"]
    ):
        raise SystemExit(f"hand check: counts of {label!r} do not add up")
    lo, hi = d["wilson95"]
    if check:
        wlo, whi = wilson(d["same"], judged)
        if (
            abs(wlo - lo) > 6e-5
            or abs(whi - hi) > 6e-5
            or abs(d["same"] / judged - d["share_same"]) > 6e-5
        ):
            raise SystemExit(f"hand check: the interval of {label!r} differs from its counts")
    return {
        "Kind of pair": label,
        "Pairs": n(d["same"] + d["different"] + d["cant_tell"]),
        "Same": n(d["same"]),
        "Different": n(d["different"]),
        "Can't tell": n(d["cant_tell"]),
        "Same, % of pairs judged (95% CI)": f"{pcv(d['share_same'])} ({rng(lo, hi, 1, 100)})",
    }


def table8_hand_check(inp: Inputs) -> Table:
    score = inp.ext_json(f"{CHECK_REL}/score.json")
    br = inp.ext_json(BREAKDOWN_REL)
    draw = inp.ext_json(f"{CHECK_REL}/draw_manifest.json")
    if not score.get("complete"):
        raise SystemExit("hand check: the score is not complete")
    if br["inputs_sha256"]["score.json"] != inp.read[f"{CHECK_REL}/score.json"]:
        raise SystemExit("hand check: the breakdown was written from another score.json")
    if not br["official_score_rederived"]["equal_to_score_json"]:
        raise SystemExit("hand check: the breakdown does not re-derive the score")
    mp, mm = score["merge_precision"], score["missed_merge_rate"]
    cp, sens, pop = br["close_pairs"], br["sensitivity_page_rule"], br["population_estimate"]
    total = cp["total"]
    if any(total[k] != mm[k] for k in ("pairs", "same", "different", "cant_tell")):
        raise SystemExit("hand check: the classes' total differs from the missed-merge rate")
    for k in ("pairs", "same", "different", "cant_tell"):
        if sum(cp["by_class"][c][k] for c in CLASS_LABELS) != total[k]:
            raise SystemExit(f"hand check: the classes do not add up ({k})")
    moved = len(sens["items_recounted"])
    if (sens["same"], sens["different"], sens["cant_tell"]) != (
        mm["same"] - moved,
        mm["different"] + moved,
        mm["cant_tell"],
    ):
        raise SystemExit("hand check: the sensitivity reading moves other verdicts")
    if mp["pairs"] != draw["merged_pairs"] or mm["pairs"] != draw["close_pairs"]:
        raise SystemExit("hand check: the score and the draw differ in their pairs")
    if pop["close_pairs"] != draw["eligible"]["close_pairs"]:
        raise SystemExit("hand check: the estimate and the draw differ in their frame")
    allm = score["merge_precision_all_multi_member"]
    rows = [
        verdict_row("Merged pairs (merge precision)", mp),
        {
            # fault: the estimate covers every named standardized unit with two or more members
            # and network-series publications, those whose members all look alike included
            "Kind of pair": "Merged: all named standardized units with two or more members and "
            "network-series publications, weighted by publications",
            "Pairs": DASH,
            "Same": DASH,
            "Different": DASH,
            "Can't tell": DASH,
            "Same, % of pairs judged (95% CI)": f"{pcv(allm['estimate'])} "
            f"({rng(*allm['wilson95_carried'], 1, 100)})",
        },
        verdict_row("Close pairs kept apart (missed-merge rate)", mm),
    ]
    for c, label in CLASS_LABELS.items():
        rows.append(verdict_row(f"Close pairs, class ({c}): {label}", cp["by_class"][c]))
    sens_d = {**sens, "pairs": mm["pairs"]}
    rows.append(verdict_row("Close pairs kept apart, sensitivity reading", sens_d))
    frame_by = pop["close_pairs_by_class"]
    if sum(frame_by.values()) != pop["close_pairs"]:
        raise SystemExit("hand check: the frame's classes do not add up")
    about = int(round(pop["estimated_close_pairs_one_unit"], -2))
    lo_e, hi_e = pop["estimated_close_pairs_one_unit_wilson95_carried"]
    caption = [
        "One rater (rater A) judged each pair Same, Different or Can't tell, blind to whether the "
        "rules had merged it; the draw and the definitions are in the Methods. Can't tell is "
        "left out of the denominators; counted as not the same unit, the rates are "
        f"{pcv(mp['share_same_counting_cant_tell_as_not_same'])}% for merged pairs, "
        f"{pcv(mm['share_same_counting_cant_tell_as_not_same'])}% for close pairs and "
        f"{pcv(sens['share_same_counting_cant_tell_as_not_same'])}% in the sensitivity reading. "
        "Wilson 95% intervals; in the second row, which counts the standardized units whose "
        "members all look alike as right, the interval of the drawn merge precision is carried "
        "over.",
        "The classes of close pairs are assigned from the normalized names alone, not from the "
        f"verdicts. Of the {n(pop['close_pairs'])} close pairs at "
        f"{n(pop['close_pair_institutions'])} institutions from which the 75 were drawn, "
        f"{n(frame_by['a'])} are of class (a), {n(frame_by['b'])} of class (b), "
        f"{n(frame_by['c'])} of class (c) and {n(frame_by['d'])} of class (d). The test of class "
        "(b) cannot tell two different names one or two letters apart from a typo (for example, "
        '"Department of Pediatric Hematology" and "Department of Pediatric Rheumatology"), so '
        "its rate is an upper bound for that class in the frame. In the sensitivity reading, "
        f"which is not the official result, the {words(moved)} close pairs judged Same that "
        "name one department at two different named hospitals of one university count as "
        "Different, as the rating page's rule for different named sites states.",
        f"Applied to the {n(pop['close_pairs'])} close pairs, the missed-merge rate suggests that "
        f"about {n(about)} are one unit ({n(pop['estimated_close_pairs_one_unit'])}; "
        f"{n(lo_e)}–{n(hi_e)} with the interval carried over), "
        f"{n(pop['class_weighted_estimate']['point'])} when each class takes its own rate and "
        f"{n(pop['estimated_under_sensitivity_reading'])} under the sensitivity reading. Pairs "
        "are not units, and these estimates are approximate. The analysis with close pairs "
        "merged (main-text Table 6) uses all close pairs, including those of the standardized "
        "units drawn as merged pairs. Every pair, with its verdict and class, is in the revision "
        "record (Supplementary Data 7).",
    ]
    return Table(
        NEW_TABLE_NUMBERS["hand_check"],
        "Hand check of the standardized units",
        frame(rows),
        caption,
        [
            f"{CHECK_REL}/score.json (merge_precision; merge_precision_all_multi_member; "
            f"missed_merge_rate); {BREAKDOWN_REL} (close_pairs.by_class; sensitivity_page_rule; "
            f"population_estimate); {CHECK_REL}/draw_manifest.json (merged_pairs, close_pairs, "
            "eligible.close_pairs)"
        ],
    )


def words(k: int) -> str:
    return v8.words(k)


def renumbered_v10_tables(inp: Inputs) -> list[Table]:
    """v10's seven tables, with v10's Data renumbering, then v11's Table and Note numbers."""
    out = []
    for i, build in enumerate(v10.SI_BUILDERS, start=1):
        t = build(inp)
        if t.number != i:
            raise SystemExit(f"v10 Supplementary Table {i} came out as {t.number}")
        caption = [renumber_si(renumber_data(v10.renumber_data(c))) for c in t.caption]
        out.append(replace(t, number=TABLE_NUMBERS[i], caption=caption))
    by = {t.number: t for t in out}
    by[2] = v10.reword(
        by[2],
        [
            ("Measures of the main network that", "Measures of the institution network that"),
            # fault: inside the SI, a bare "Table 3" reads as Supplementary Table 3
            (
                "are in Table 3, and size-matched institutions and ties in Table 2.",
                "are in main-text Table 3, and size-matched institutions and ties in main-text "
                "Table 2.",
            ),
        ],
    )
    by[5] = v10.reword(
        by[5],
        [
            (
                "and the institution × domain network are in the output files (Supplementary "
                "Data 9).",
                "and a network of institution × domain nodes that also counts units coded "
                '"unit not specified" are in the output files (Supplementary Data 9); the '
                "institution × domain level of Supplementary Table 3 leaves those units out, and "
                "ties within institutions at the standardized-unit level are in Supplementary "
                "Table 4.",
            )
        ],
    )
    return list(by.values())


# The Supplementary Table builders of v11 (Inputs -> Table, or a list of them): v10's seven
# tables renumbered, and the three new ones. This fills the extension point of the display step.
SI_BUILDERS = [renumbered_v10_tables, table3_levels, table4_units, table8_hand_check]


def build_si_tables(inp: Inputs) -> list[Table]:
    tables = []
    for build in SI_BUILDERS:
        out = build(inp)
        tables += out if isinstance(out, list) else [out]
    tables.sort(key=lambda t: t.number)
    if [t.number for t in tables] != list(range(1, len(tables) + 1)):
        raise SystemExit(f"SI tables are numbered {[t.number for t in tables]}")
    for t in tables:
        text = " ".join([t.title, *t.caption, *map(str, t.df.to_numpy().ravel())])
        if ANALYSIS_CODE.search(text):
            raise SystemExit(f"Supplementary Table {t.number} holds an analysis code")
    return tables


# --------------------------------------------------------------------------------------------
# Rendering, references, splicing


def begin_marker(key: str) -> str:
    return f"<!-- si11:{key} begin ({SCRIPT_REL}; do not edit by hand) -->"


def end_marker(key: str) -> str:
    return f"<!-- si11:{key} end -->"


def render(t: Table) -> str:
    out = [begin_marker(t.key), "", f"### Supplementary Table {t.number}. {t.title}", ""]
    out += [v8.md_table(t.df), ""]
    for para in t.caption:
        out += [para, ""]
    if t.sources:
        out += ["<!-- source: " + "; ".join(t.sources) + " -->", ""]
    out.append(end_marker(t.key))
    return "\n".join(out)


def references_si(inp: Inputs) -> dict:
    """v10's five SI references, found by DOI in the v11 main reference list."""
    v10.REFS_MAIN = REFS_MAIN
    refs = v10.references_si()
    refs["source"] = refs["source"].replace("manuscript_v10/", "manuscript_v11/")
    inp.read["manuscript_v11/references.json"] = v8.sha256(REFS_MAIN)
    return refs


def references_block(refs: dict) -> str:
    out = [begin_marker("references"), ""]
    for k, v in refs["references"].items():
        out.append(f"{k}. {v['text']}")
    out += ["", end_marker("references")]
    return "\n".join(out)


def splice(text: str, blocks: dict[str, str]) -> str:
    for key, block in blocks.items():
        pat = re.compile(
            re.escape(f"<!-- si11:{key} begin") + r".*?" + re.escape(end_marker(key)), re.S
        )
        if len(pat.findall(text)) != 1:
            raise SystemExit(f"{SI.relative_to(ROOT)}: markers of {key} not found exactly once")
        text = pat.sub(lambda _m, b=block: b, text)
    if "<!-- si10:" in text:
        raise SystemExit(f"{SI.relative_to(ROOT)}: still holds si10 markers")
    return text


# --------------------------------------------------------------------------------------------
# Numbering of the supplementary items across the assembled manuscript

KINDS = {"Table": "Table", "Tables": "Table", "Fig.": "Fig.", "Figs.": "Fig.", "Note": "Note"}
KINDS |= {"Notes": "Note", "Data": "Data"}
SI_CITE = re.compile(
    r"Supplementary (Tables?|Figs?\.|Notes?|Data) (\d+)[a-z]?((?:(?:–|, | and )\d+[a-z]?)*)(?!\d)"
)
SI_HELD = {
    "Fig.": re.compile(r"^\*\*Supplementary Fig\. (\d+) \|", re.M),
    "Table": re.compile(r"^### Supplementary Table (\d+)\. ", re.M),
    "Note": re.compile(r"^### Supplementary Note (\d+)\. ", re.M),
    "Data": re.compile(r"^\| \*\*Supplementary Data (\d+)\. ", re.M),
}
HEADING = re.compile(r"^#{1,3} (.+)$", re.M)


def visible(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def cited(text: str) -> list[tuple[str, int, int]]:
    """(kind, number, offset) of every supplementary item cited, in reading order (ranges and
    lists expanded)."""
    out = []
    for m in SI_CITE.finditer(text):
        kind = KINDS[m.group(1)]
        nums = [int(x) for x in re.findall(r"\d+", m.group(2) + re.sub(r"[a-z]", "", m.group(3)))]
        seps = re.findall(r"–|, | and ", m.group(3))
        expanded = [nums[0]]
        for sep, x in zip(seps, nums[1:], strict=True):
            expanded += list(range(expanded[-1] + 1, x + 1)) if sep == "–" else [x]
        out += [(kind, x, m.start()) for x in expanded]
    return out


def assembled(main_text: str, methods: str) -> list[tuple[str, str]]:
    """The manuscript in reading order: the main text up to the Methods, the Methods, then the
    end matter and legends (the Methods sit after the Discussion; fault: numbering by file order
    put the Data availability statement's new item before the Methods' items)."""
    head, sep, tail = visible(main_text).partition("\n## Methods\n")
    if not sep:
        raise SystemExit("main text: no Methods heading")
    return [("main text", head), ("Methods", visible(methods)), ("end matter", tail)]


def first_citations(main_text: str, methods: str) -> dict[tuple[str, int], str]:
    """For each supplementary item, where it is first cited: the part and its last heading."""
    first: dict[tuple[str, int], str] = {}
    for part, text in assembled(main_text, methods):
        heads = [(m.start(), m.group(1).strip()) for m in HEADING.finditer(text)]
        for kind, num, at in cited(text):
            if (kind, num) not in first:
                head = [h for pos, h in heads if pos < at]
                first[(kind, num)] = f"{part}: {head[-1] if head else '(top)'}"
    return first


def held(si_text: str) -> dict[str, list[int]]:
    t = visible(si_text)
    return {kind: [int(x) for x in pat.findall(t)] for kind, pat in SI_HELD.items()}


def check_numbering(main_text: str, methods: str, si_text: str) -> dict[str, int]:
    """Every supplementary item numbered in order of first citation across the assembled
    manuscript, each held once by the SI in order, every citation (manuscript and SI) naming an
    item the SI holds, and no "[SI: ...]" placeholder left."""
    for name, text in (("main text", main_text), ("Methods", methods), ("SI", si_text)):
        if "[SI:" in visible(text):
            raise SystemExit(f"{name}: an [SI: ...] placeholder is left")
    items = held(si_text)
    order: dict[str, list[int]] = {k: [] for k in SI_HELD}
    for _part, text in assembled(main_text, methods):
        for kind, num, _ in cited(text):
            if num not in order[kind]:
                order[kind].append(num)
    for kind, nums in items.items():
        if nums != list(range(1, len(nums) + 1)):
            raise SystemExit(f"SI: Supplementary {kind} items are held as {nums}")
        if order[kind] != nums:
            raise SystemExit(
                f"Supplementary {kind} items by first citation are {order[kind]}, not {nums}"
            )
    for kind, num, _ in cited(visible(si_text).split("## References")[0]):
        if num not in items[kind]:
            raise SystemExit(f"SI cites Supplementary {kind} {num}, which it does not hold")
    return {k: len(v) for k, v in items.items()}


# --------------------------------------------------------------------------------------------
# Build and main


def build_all(inp: Inputs | None = None) -> tuple[list[Table], pd.DataFrame, str, Inputs]:
    inp = inp or Inputs()
    tables = build_si_tables(inp)
    t6, note = main_table6(inp)
    return tables, t6, note, inp


def csv_text(df: pd.DataFrame) -> str:
    return df.to_csv(index=False, lineterminator="\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--splice", action="store_true", help="write the tables into the v11 SI")
    ap.add_argument("--check", action="store_true", help="fail if any output is stale")
    args = ap.parse_args()
    tables, t6, note, inp = build_all()
    refs = references_si(inp)
    sources = main_table6_sources(t6, note, inp)
    blocks = {t.key: render(t) for t in tables}
    blocks["references"] = references_block(refs)
    refs_text = json.dumps(refs, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        text = SI.read_text()
        stale = []
        if splice(text, blocks) != text:
            stale.append(str(SI.relative_to(ROOT)))
        for p, want in ((MAIN_T6, csv_text(t6)), (MAIN_T6_SOURCES, sources), (REFS_SI, refs_text)):
            if not p.exists() or p.read_text() != want:
                stale.append(str(p.relative_to(ROOT)))
        v10.check_citations(text)
        counts = check_numbering(MAIN_TEXT.read_text(), METHODS.read_text(), text)
        if stale:
            raise SystemExit("stale: " + ", ".join(stale))
        print(
            f"{len(tables)} SI tables, main Table 6 ({len(t6)} rows) and "
            f"{len(refs['references'])} references current; supplementary items numbered in "
            "order of first citation: " + ", ".join(f"{k} 1–{v}" for k, v in counts.items())
        )
        return
    OUT_SI.mkdir(parents=True, exist_ok=True)
    for old in OUT_SI.glob("table*.md"):
        old.unlink()
    written = []
    for key, block in blocks.items():
        p = OUT_SI / f"{key}.md"
        p.write_text(block + "\n")
        written.append(p)
    MAIN_T6.parent.mkdir(parents=True, exist_ok=True)
    MAIN_T6.write_text(csv_text(t6))
    MAIN_T6_SOURCES.write_text(sources)
    REFS_SI.write_text(refs_text)
    MAIN_T6_MANIFEST.write_text(
        json.dumps(
            {
                "script": SCRIPT_REL,
                "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "run": {
                    "folder": RUN_REL,
                    "label": inp.manifest["label"],
                    "commit": inp.manifest["commit"],
                },
                "inputs_sha256": dict(sorted(inp.read.items())),
                "outputs_sha256": {
                    str(p.relative_to(ROOT)): v8.sha256(p) for p in (MAIN_T6, MAIN_T6_SOURCES)
                },
                "rows": {"main_table6": len(t6)},
            },
            indent=2,
        )
        + "\n"
    )
    if args.splice:
        text = splice(SI.read_text(), blocks)
        v10.check_citations(text)
        SI.write_text(text)
    (OUT_SI / "build_manifest.json").write_text(
        json.dumps(
            {
                "script": SCRIPT_REL,
                "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "run": {
                    "folder": RUN_REL,
                    "label": inp.manifest["label"],
                    "commit": inp.manifest["commit"],
                    "created_at": inp.manifest["created_at"],
                },
                "inputs_sha256": dict(sorted(inp.read.items())),
                "written": [str(p.relative_to(ROOT)) for p in written + [REFS_SI]],
                "outputs_sha256": {
                    str(p.relative_to(ROOT)): v8.sha256(p) for p in [*written, REFS_SI]
                },
                "spliced_into": str(SI.relative_to(ROOT)) if args.splice else None,
                "rows": {t.key: len(t.df) for t in tables},
            },
            indent=2,
        )
        + "\n"
    )
    print(
        f"{len(tables)} SI tables ({', '.join(f'{t.key}: {len(t.df)} rows' for t in tables)}); "
        f"main Table 6: {len(t6)} rows; references: {len(refs['references'])}; "
        f"spliced: {'yes' if args.splice else 'no'}"
    )


if __name__ == "__main__":
    main()
