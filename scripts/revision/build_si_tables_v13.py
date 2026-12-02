"""Manuscript v13: compact Supplementary Tables and main-text Table 4.

Uday's request of 1 Dec 2026 (docs/revision/V13_PLAN.md, section B): the Supplementary Tables
"crisp and parsimonious and simple and easy to understand", without columns that hold a single
value, and no table deleted. This script is layered on build_si_tables_v12.py (imported, never
edited): every value comes from v12's frames, whose input files v12 checks against their runs'
manifests, and this script only reshapes them:

- a table's level, label or category becomes a block row ("§ ") instead of a first column that
  repeats it;
- a measure's values expected by chance and in equal-size samples become sub-rows ("› ") under
  the measure, and "mean (2.5th–97.5th percentiles)" and "full period" are said once, in the note;
- the sensitivity table loses its three settings columns, which repeat the analysis's name or
  hold one value (the few settings they added are in the note), and keeps "Why it was done";
- the four-level table keeps the three levels that are sensitivity analyses; its institution and
  standardized-unit blocks repeat Supplementary Table 2, which the note names;
- each note keeps the definitions a reader needs and no pointer to where a file is kept.

Every value cell of a v12 table is in the v13 table, apart from the columns and rows dropped by
design (check_values_kept), and every number a v13 note states occurs in the v12 note or cells of
the same table (check_note_numbers). Main-text Table 4 is v12's, with the ROR-only row named
with its local identifiers left out (the first author's note on v12: "+local ID?").

Writes, in manuscript_v13/: the twelve table blocks into supplementary_information.md, between
"<!-- si13:table:NAME begin ... -->" and "<!-- si13:table:NAME end -->" (a v12 block of the same
name is replaced); the same blocks as tables_si/tableN.md; tables_main/table4_sensitivity.csv
with its sources and manifest; tables_si/build_manifest.json.

Usage: build_si_tables_v13.py [--check]   (--check: fail if any written file is not current)
"""

from __future__ import annotations

import argparse
import functools
import importlib.util
import json
import re
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
V12_BUILDER = ROOT / "scripts" / "revision" / "build_si_tables_v12.py"
V13 = ROOT / "manuscript_v13"
SCRIPT_REL = "scripts/revision/build_si_tables_v13.py"
SI_NAME = "supplementary_information.md"


def _load_v12():
    spec = importlib.util.spec_from_file_location("build_si_tables_v12_for_v13", V12_BUILDER)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses of the module resolve their own annotations
    spec.loader.exec_module(mod)
    return mod


v12 = _load_v12()

BLOCK, SUB, HEADER2 = "§ ", "› ", "¶ "
DASH = "–"
# the numbers the v13 SI holds (as v12 after its renumbering)
NUMBERS = {
    "cohort": 1,
    "network": 2,
    "participation": 3,
    "within_between": 4,
    "regions": 5,
    "grants": 6,
    "sensitivity": 7,
    "hand_check": 8,
    "levels": 9,
    "labels": 10,
    "domains": 11,
    "missing": 12,
}
ROR_OLD = "Institutions with a ROR record only"
ROR_NEW = "Institutions with a ROR record only (no local identifiers)"


@dataclass
class Table:
    slug: str
    title: str
    rows: list[list[str]]  # the header row first
    note: list[str]
    sources: list[str]
    dropped: dict[str, str] = field(default_factory=dict)  # what v12 held that v13 leaves out
    n_labels: int = 1  # the label columns at the left of a body row

    @property
    def number(self) -> int:
        return NUMBERS[self.slug]


# --------------------------------------------------------------------------------------------
# Measures of the network tables: "<measure>, full period" and its values expected by chance
# and in equal-size samples


FULL = ", full period"
CHANCE = ", expected by chance, mean (2.5th–97.5th percentiles)"
SAMPLE = ", equal-size samples, mean (2.5th–97.5th percentiles)"
SUB_LABELS = {"chance": SUB + "expected by chance", "sample": SUB + "equal-size samples"}
MEASURE_LABELS = {
    "Publications with at least one institution": "Publications",
    "Publications with at least one unit": "Publications",
    "Publications": "Publications",
    "Institutions": "Institutions",
    "Standardized units": "Units",
    "Nodes": "Nodes",
    "Ties": "Ties",
    "Mean partners per institution": "Mean partners",
    "Mean partners per unit": "Mean partners",
    "Institutions with no partner, %": "No partner, %",
    "Units with no partner, %": "No partner, %",
    "In the largest component, % of institutions": "Largest component, %",
    "In the largest component, % of units": "Largest component, %",
    "In the largest component, % of nodes": "Largest component, %",
    "Clustering (transitivity)": "Clustering (transitivity)",
    "Clustering": "Clustering (transitivity)",
    "Connected components": "Components",
    "Components of two or more institutions": "Components of two or more nodes",
    "Components of two or more units": "Components of two or more nodes",
    "Components of two or more institutions whose ties all come from one publication, %": (
        "Of these, all ties from one publication, %"
    ),
    "Components of two or more units whose ties all come from one publication, %": (
        "Of these, all ties from one publication, %"
    ),
    "Mean local clustering": "Mean local clustering",
    "Ties formed on two or more publications, %": "Ties on two or more publications, %",
}


def split_measure(label: str) -> tuple[str, str]:
    """('Largest component...', 'observed' | 'chance' | 'sample') from a v12 measure label."""
    for suffix, kind in ((CHANCE, "chance"), (SAMPLE, "sample"), (FULL, "observed")):
        if label.endswith(suffix):
            return label[: -len(suffix)], kind
    return label, "observed"


def base_key(base: str) -> str:
    return base.replace(" (transitivity)", "")


def measure_rows(df: pd.DataFrame, values: list[str], where: str) -> list[list[str]]:
    """The rows of one level: each measure under its compact label, its values expected by
    chance and in equal-size samples as sub-rows directly below it."""
    out: list[list[str]] = []
    last = None
    for _, r in df.iterrows():
        base, kind = split_measure(r["Measure"])
        cells = [str(r[c]) for c in values]
        if kind == "observed":
            if base not in MEASURE_LABELS:
                raise SystemExit(f"{where}: no compact label for the measure {base!r}")
            out.append([MEASURE_LABELS[base], *cells])
            last = base_key(base)
        else:
            if last != base_key(base):
                # a sub-row must stand under its own measure; v12 orders them so
                raise SystemExit(f"{where}: {r['Measure']!r} does not follow its measure")
            out.append([SUB_LABELS[kind], *cells])
    return out


def level_blocks(df: pd.DataFrame, levels: list[tuple[str, str]], where: str) -> list[list[str]]:
    values = [c for c in df.columns if c not in ("Level", "Measure")]
    rows = [["Measure", *values]]
    for level, label in levels:
        part = df[df["Level"] == level]
        if part.empty:
            raise SystemExit(f"{where}: no rows of the level {level!r}")
        rows.append([BLOCK + label] + [""] * len(values))
        rows += measure_rows(part, values, where)
    return rows


# --------------------------------------------------------------------------------------------
# The twelve tables


def t_cohort(t) -> Table:
    df = t.df
    stage_names = {
        "Retrieved": "Retrieved from PubMed",
        "Not in the cohort": "Removed before the cohort table",
        "Excluded from both series": "Excluded from both series",
        "Publication series only": "Kept in the publication series only",
    }
    # a total stands in a block of its own, so it is not read as an item of the block above
    totals = {
        "Cohort table": "Cohort table",
        "Publication series": "Series analyzed",
        "Network series": "Series analyzed",
    }
    total_labels = {
        "Cohort table": "All PubMed records in the cohort table",
        "Publication series": "Publication series",
        "Network series": "Network series",
    }
    items = {
        "Unique PMIDs": "Unique PMIDs (total)",
        "PubMed records with an unparsed date": "Records with the year only in free date text",
    }
    rows = [["Step", "PMIDs"]]
    current = None
    for _, r in df.iterrows():
        stage, item, value = r["Stage"], re.sub(r" \(`[^`]+`\)", "", r["Item"]), str(r["PMIDs"])
        item = items.get(item, item)
        if stage in totals:
            if totals[stage] != current:
                rows.append([BLOCK + totals[stage], ""])
                current = totals[stage]
            rows.append([total_labels[stage], value])
            continue
        if stage != current:
            if stage not in stage_names:
                raise SystemExit(f"cohort: unknown stage {stage!r}")
            rows.append([BLOCK + stage_names[stage], ""])
            current = stage
        rows.append([item, value])
    note = [
        "The three retrievals overlap, so the unique PMIDs are fewer than their sum. Compared "
        "with the earlier version of this analysis, the cohort table adds two PubMed records "
        "fetched by PMID and 51 whose PubMed date the earlier code could not parse (for "
        'example, "2022 Winter"). The screen of the 76 preprints found 39 with a published '
        "version, all confirmed by rater A: 26 whose published version is in the cohort "
        "(excluded) and 13 whose journal version is outside it (kept). The network series keeps "
        "its 50 retracted publications, flagged. Derivation in Supplementary Fig. 1."
    ]
    return Table("cohort", "Cohort derivation and exclusions", rows, note, t.sources)


def t_network(t) -> Table:
    rows = level_blocks(
        t.df,
        [("Institutions", "Institutions"), ("Standardized units", "Standardized units")],
        "network",
    )
    note = [
        "Institutions and standardized units as nodes (Methods); main-text Table 2 and Fig. "
        "1b,c give the main values. Each measure is given for the full period, with its value "
        "expected by chance (mean and 2.5th–97.5th percentiles of 1,000 randomized networks per "
        "period) and, where computed, in equal-size samples (mean and 2.5th–97.5th percentiles "
        "of 1,000 samples of 2,000 publications per period; not confidence intervals) below it.",
        "Publications: those with at least one node of the level; main-text Table 2 counts all "
        "network-series publications of the period. The change in the largest component from "
        "2016–2019 to 2025 in equal-size samples is in Supplementary Table 7.",
    ]
    return Table(
        "network",
        "Network measures by period: institutions and standardized units",
        rows,
        note,
        t.sources,
    )


PARTICIPATION_LABELS = [
    (re.compile(r"^No partner, % of \w+"), "No partner, %"),
    (re.compile(r"^1–2 partners, % of \w+"), "1–2 partners, %"),
    (re.compile(r"^3–9 partners, % of \w+"), "3–9 partners, %"),
    (re.compile(r"^10 or more partners, % of \w+"), "10 or more partners, %"),
    (re.compile(r"^Present in the next period \(retention\)"), "Retention, %"),
    (re.compile(r"^Absent from the previous period \(entry\)"), "Entry, %"),
    (
        re.compile(r"^Not present in any earlier period since 2016"),
        "New since 2016, % (full periods)",
    ),
    (
        re.compile(r"^Ties joining two units of one institution"),
        "Ties within one institution, % (full periods)",
    ),
    (
        re.compile(r"^Tie weight within one institution"),
        "Tie weight within one institution, % (full periods)",
    ),
]


def participation_label(measure: str) -> str:
    found = [label for pat, label in PARTICIPATION_LABELS if pat.search(measure)]
    if len(found) != 1:
        raise SystemExit(f"participation: no single label for {measure!r}")
    if "full period" not in found[0] and "equal-size samples" not in measure:
        raise SystemExit(f"participation: {measure!r} is not of equal-size samples")
    return found[0]


def t_participation(t) -> Table:
    df = t.df
    values = [c for c in df.columns if c not in ("Level", "Measure")]
    rows = [["Measure", *values]]
    for level in ("Institutions", "Standardized units"):
        rows.append([BLOCK + level] + [""] * len(values))
        for _, r in df[df["Level"] == level].iterrows():
            rows.append([participation_label(r["Measure"]), *(str(r[c]) for c in values)])
    note = [
        "Partners: the distinct institutions or units joined to a node by a tie, in four tiers. "
        "New since 2016: the share of a period's nodes absent from every earlier period since "
        "2016. "
        "Retention: the share of a period's nodes present in the next period, shown under the "
        "earlier period; entry: the share absent from the previous period, shown under the "
        "later period (–, no next or previous period). Values are means (2.5th–97.5th "
        "percentiles) of 1,000 equal-size samples of 2,000 publications per period, except the "
        "rows marked full periods. Between full periods, retention was 34.3–47.8% among "
        "institutions and 13.3–21.0% among units. Over 2016–2025, 18,694 of 151,565 ties "
        "(12.3%) joined units of one institution and carried 19.7% of the tie weight. Main-text "
        "Fig. 2 plots retention, entry and the tiers."
    ]
    return Table(
        "participation",
        "Partners, retention and entry by period: institutions and standardized units",
        rows,
        note,
        t.sources,
    )


WITHIN_HEADER = {
    "Period": "Period",
    "Eligible publications": "Publications",
    "With a within-institution pair, % (95% CI)": "With a within-institution pair, %",
    "With a between-institution pair, % (95% CI)": "With a between-institution pair, %",
    "With both, % (95% CI)": "With both, %",
    "With a within-institution pair of two domains, % (95% CI)": (
        "With a within-institution pair of two different domains, %"
    ),
    "Pair weight within institutions, % (95% CI)": "Pair weight within institutions, %",
}


def renamed_columns(t, header: dict[str, str]) -> list[list[str]]:
    if list(t.df.columns) != list(header):
        raise SystemExit(f"{t.slug}: the columns are not v12's: {list(t.df.columns)}")
    rows = [list(header.values())]
    rows += [[str(x) for x in r] for r in t.df.itertuples(index=False)]
    return rows


def t_within_between(t) -> Table:
    note = [
        "Publications: network-series publications with two or more distinct listed units; "
        "pairs (of listed units on one publication) and their weights as in the Methods; ties "
        "of the unit network within one institution are in Supplementary Table 3. Shares of "
        "publications with Wilson 95% "
        "CIs; pair weight with percentile bootstrap 95% CIs. Odds ratio per year, 2016–2025: "
        "within-institution pair 1.036 (1.020–1.051); between-institution pair 0.981 "
        "(0.959–1.003). Where both listed units have a domain, the two had the same domain in "
        "20.6% of within-institution and 28.5% of between-institution pairs."
    ]
    return Table(
        "within_between",
        "Collaboration within and between institutions, by period",
        renamed_columns(t, WITHIN_HEADER),
        note,
        t.sources,
    )


def t_regions(t) -> Table:
    df = t.df
    values = [c for c in df.columns if c not in ("WHO region", "Measure")]
    rows = [["Region", *values]]
    total = df[df["WHO region"] == "All regions"]
    if len(total) != 1:
        raise SystemExit("regions: no single row of all regions")
    rows.append(["Publications with a country", *(str(total.iloc[0][c]) for c in values)])
    for measure, label in (
        ("Whole counting, % (95% CI)", "Whole counting, % (95% CI)"),
        ("Fractional counting, % (95% CI)", "Fractional counting, % (95% CI)"),
    ):
        part = df[df["Measure"] == measure]
        if len(part) != 6:
            raise SystemExit(f"regions: {len(part)} rows of {measure!r}, not six")
        rows.append([BLOCK + label] + [""] * len(values))
        rows += [[r["WHO region"], *(str(r[c]) for c in values)] for _, r in part.iterrows()]
    note = [
        "Publication series; shares of the publications of each period with at least one "
        "country (28 of the 14,535 publications of 2016–2025 had none). Whole counting: a "
        "publication counts once for each region in which it has an affiliation, so the shares "
        "add up to more than 100% (Wilson 95% CIs). Fractional counting: a publication's weight "
        "of one is split equally among its countries, so the shares add up to 100% (percentile "
        "bootstrap 95% CIs). Main-text Fig. 4a plots these shares."
    ]
    return Table("regions", "Publications by WHO region and period", rows, note, t.sources)


def t_grants(t) -> Table:
    rows = [list(t.df.columns)] + [[str(x) for x in r] for r in t.df.itertuples(index=False)]
    note = [
        "Publication series, 2016–2025; a publication counts for each of its countries. Any "
        "grant recorded, 2016–2025: odds ratio per year 1.013 (95% CI 0.998–1.028). The "
        "funding categories by year are in Supplementary Fig. 5a."
    ]
    return Table("grants", "Grant reporting by country", rows, note, t.sources)


SENS_COLUMNS = {
    "Analysis": "Analysis",
    "Why it was done": "Why it was done",
    "In the largest component in 2025, %": "Largest component in 2025, %",
    "Largest component and clustering (transitivity) against the range expected by chance": (
        "Largest component and clustering against chance"
    ),
    "Change in the largest-component share from 2016–2019 to 2025 in equal-size samples, "
    "percentage points (2.5th–97.5th percentiles)": (
        "Change in largest component, equal-size samples, points"
    ),
    "Interdisciplinarity, odds ratio per year (95% CI)": "Interdisciplinarity, odds ratio per year",
    "Difference between 2025 and 2016, percentage points (95% CI)": (
        "Difference, 2025 − 2016, points"
    ),
}
SENS_DROPPED = ["Category", "Network nodes", "Publications and years", "Domains"]
SENS_CATEGORIES = {
    "Main analysis": "Main analysis",
    "Network nodes": "Definition of the nodes",
    "Publications and years": "Publications and years",
    "Domain assignment": "Assignment of domains",
}
SENS_CELLS = {
    "As the main analysis; does not depend on the nodes": "As institutions, main analysis",
    "As 2019–2025 only; does not depend on the nodes": "As 2019–2025 only",
}
# names of the analyses that drop or recode listed units: "unit" alone is a standardized unit
RELABEL = {
    ROR_OLD: ROR_NEW,
    'Without units coded "unit not specified"': 'Without listed units coded "unit not specified"',
    '"Unit not specified" units at healthcare institutions counted as general and internal '
    "medicine": '"Unit not specified" at healthcare institutions counted as general and internal '
    "medicine",
    "Tests whether units without domain information bias interdisciplinarity": (
        "Tests whether listed units without domain information bias interdisciplinarity"
    ),
    "Tests whether hospital units that name no field hide clinical medicine": (
        "Tests whether hospital listed units that name no field hide clinical medicine"
    ),
}


def t_sensitivity(t) -> Table:
    df = t.df
    if (
        list(df.columns)
        != SENS_DROPPED[:1] + list(SENS_COLUMNS)[:2] + SENS_DROPPED[1:] + list(SENS_COLUMNS)[2:]
    ):
        raise SystemExit(f"sensitivity: the columns are not v12's: {list(df.columns)}")
    rows = [list(SENS_COLUMNS.values())]
    current = None
    for _, r in df.iterrows():
        if r["Category"] != current:
            current = r["Category"]
            if current not in SENS_CATEGORIES:
                raise SystemExit(f"sensitivity: unknown category {current!r}")
            rows.append([BLOCK + SENS_CATEGORIES[current]] + [""] * (len(SENS_COLUMNS) - 1))
        cells = [str(r[c]) for c in SENS_COLUMNS]
        cells[0] = RELABEL.get(cells[0], cells[0])
        cells[1] = RELABEL.get(cells[1], cells[1])
        cells = [SENS_CELLS.get(c, c) for c in cells]
        rows.append(cells)
    if not any(r[0] == ROR_NEW for r in rows):
        raise SystemExit("sensitivity: no row of institutions with a ROR record only")
    note = [
        "Each row changes one setting of the main analysis (Methods); main-text Table 4 "
        "summarizes the results. Against chance: "
        "whether the full-period value lies below, inside or above the range expected by "
        "chance (2.5th–97.5th percentiles of the randomized networks) in each of the five "
        "periods. Change: in the largest component's share from 2016–2019 to 2025, in equal-size "
        "samples of 2,000 publications per period, percentage points (2.5th–97.5th "
        "percentiles). Interdisciplinarity: odds ratio "
        "per year of a publication spanning three or more domains and the adjusted difference "
        "between 2025 and 2016, percentage points (95% CIs).",
        "The 2019–2025 rows compare 2019 with 2025, in samples of 720 publications. The "
        "sensitivity analyses of "
        "interdisciplinarity are compared with the model adjusted for units per publication "
        "only (odds ratio 0.977, 95% CI 0.960–0.997; difference −4.8, −9.0 to 0.2). "
        "Rows that change only the standardized-unit or institution × domain nodes take the "
        "interdisciplinarity values of the institution row; the other definitions of the node "
        "were not re-fitted (–). The corresponding-author analysis of countries is in the "
        "Results (Sensitivity analyses). The meeting-abstract collections change only "
        "2016–2019, so their row equals the main analysis in 2025. Merging close pairs leaves "
        "3,780 fewer units over all years (Supplementary Table 9 counts those of 2016–2025).",
    ]
    return Table(
        "sensitivity",
        "Sensitivity analyses: why each was done, and full results",
        rows,
        note,
        t.sources,
        dropped={
            c: "a settings column: it repeats the analysis's name or holds one value"
            for c in SENS_DROPPED[1:]
        }
        | {"Category": "now the block rows"},
        n_labels=2,
    )


HAND_LABELS = {
    "Merged pairs (merge precision)": "Merged pairs (merge precision)",
    "Merged: all named standardized units with two or more members and network-series "
    "publications, weighted by publications": (
        SUB + "all 6,723 units with two or more listed units and network-series publications, "
        "weighted by publications"
    ),
    "Close pairs kept apart (missed-merge rate)": "Close pairs kept apart (missed-merge rate)",
    "Close pairs, class (a): the same normalized name, kept apart only by the site rule": (
        SUB + "(a) same name, different named site"
    ),
    "Close pairs, class (b): spelling, plural, hyphenation or acronym": (
        SUB + "(b) spelling, plural, hyphen or acronym"
    ),
    "Close pairs, class (c): one name holds all the words of the other": (
        SUB + "(c) one name holds the other"
    ),
    "Close pairs, class (d): other wording": SUB + "(d) other wording",
    "Close pairs kept apart, sensitivity reading": "Close pairs, sensitivity reading",
}
HAND_HEADER = {
    "Kind of pair": "Pairs",
    "Pairs": "n",
    "Same": "Same",
    "Different": "Different",
    "Can't tell": "Can't tell",
    "Same, % of pairs judged (95% CI)": "Same, % (95% CI)",
}


def t_hand_check(t) -> Table:
    rows = renamed_columns(t, HAND_HEADER)
    for r in rows[1:]:
        if r[0] not in HAND_LABELS:
            raise SystemExit(f"hand_check: no label for {r[0]!r}")
        r[0] = HAND_LABELS[r[0]]
    note = [
        "Rater A judged each pair Same, Different or Can't tell, blind to whether the rules had "
        "merged it (Methods). Can't tell is left out of the denominators; counted as different, "
        "the rates are 96.0% for merged pairs, 52.0% for close pairs and 46.7% in the "
        "sensitivity reading. Wilson 95% CIs. The weighted row also counts as right the units "
        "not drawn because their listed units differ only in the address; it has no counts "
        "(–), and its interval carries over the drawn pairs' sampling error. Classes of close "
        "pairs come from the "
        "names alone: of the 4,921 close pairs at 1,245 institutions from which the 75 were "
        "drawn, 968 are of class (a), 290 of (b), 2,370 of (c) and 1,293 of (d). Class (b) can "
        "also hold different units one or two letters apart (Methods), so its 100% may overstate "
        "the class. "
        "The sensitivity reading counts as different the four pairs judged Same that name one "
        "department at two named hospitals, which the rating instructions call Different. "
        "Applied to the 4,921 close pairs of the draw, the "
        "missed-merge rate suggests that about 3,000 (2,396–3,540) are one unit; the analysis "
        "with close pairs merged (main-text Table 4) merges every close pair, also those of "
        "units drawn as merged pairs, and so bounds their effect."
    ]
    return Table("hand_check", "Hand check of the standardized units", rows, note, t.sources)


LEVELS_KEPT = [
    ("Raw affiliation text", "Raw affiliation text"),
    ("Institution × domain", "Institution × domain"),
    ("Standardized units, close pairs merged", "Standardized units, close pairs merged"),
]
LEVELS_DROPPED = ["Standardized units", "Institutions"]


def t_levels(t) -> Table:
    held = list(dict.fromkeys(t.df["Level"]))
    if sorted(held) != sorted([a for a, _ in LEVELS_KEPT] + LEVELS_DROPPED):
        raise SystemExit(f"levels: the levels are not v12's: {held}")
    rows = level_blocks(t.df, LEVELS_KEPT, "levels")
    note = [
        "Sensitivity analyses of how the node is defined (Methods; main-text Table 4); "
        "institutions and standardized units are in Supplementary Table 2. Values expected by "
        "chance and in equal-size samples as in Supplementary Table 2; neither was computed for "
        "2016–2025, and no value expected by chance for raw affiliation text (–). Supplementary "
        "Fig. 6a plots the largest component at four levels. Built only from the publications "
        "with a standardized unit, the institution and raw-affiliation-text networks change "
        "their largest-component share by at most 0.4 percentage points. Over 2016–2025, for "
        "comparison, the largest component held 93.2% of institutions and 61.2% of standardized "
        "units, with clustering 0.246 and 0.595."
    ]
    return Table(
        "levels",
        "Sensitivity analyses: network measures with other definitions of the node",
        rows,
        note,
        t.sources,
        dropped={lvl: "repeats Supplementary Table 2" for lvl in LEVELS_DROPPED},
    )


LISTED = re.compile(r"\b(?<!listed )([Uu])nit(s?)\b")


def listed(label: str) -> str:
    """'Units with a country' -> 'Listed units with a country' (Tables 10-12 count units as
    listed; the Methods reserve "unit" alone for a standardized unit)."""
    if "not specified" in label:
        return label
    return LISTED.sub(
        lambda m: ("Listed u" if m.group(1) == "U" else "listed u") + "nit" + m.group(2), label
    )


LABEL_BLOCKS = {
    "Institution": "Institutions",
    "Country": "Countries",
    "Funding category": "Funding categories",
}


def t_labels(t) -> Table:
    df = t.df
    if list(df.columns) != ["Label", "Measure", "Denominator", "% (95% CI)"]:
        raise SystemExit(f"labels: the columns are not v12's: {list(df.columns)}")
    rows = [["Measure", "Denominator", "% (95% CI)"]]
    current = None
    for _, r in df.iterrows():
        if r["Label"] != current:
            current = r["Label"]
            rows.append([BLOCK + LABEL_BLOCKS[current], "", ""])
        rows.append([listed(str(r["Measure"])), str(r["Denominator"]), str(r["% (95% CI)"])])
    note = [
        "Listed units: the 61,610 distinct ones, before standardization. Checks as in the "
        "Methods; unsure counts as not correct. Of the 19 errors of ROR's matcher, 15 "
        "were of level (for example, a unit of a university hospital matched to "
        "the university). OpenAlex: affiliations with a ROR institution on both sides. The "
        "earlier parser and funder rule are those of the earlier version of this analysis, "
        "re-run on the same listed units and grant entries. 16,948: the "
        "cohort-table publications with a listed unit; 16,953: the publications of the earlier "
        "version, on which the two funder rules are compared."
    ]
    return Table(
        "labels",
        "Institution, country and funding labels: coverage, checks and corrections",
        rows,
        note,
        t.sources,
    )


def domain_names() -> dict[str, str]:
    """'V03' -> 'V03 Statistics and biostatistics', as main-text Table 1 names the domains."""
    text = (V13 / "tables_main" / "table1_domains.csv").read_text(encoding="utf-8")
    names = dict(re.findall(r'(V\d\d) ([^;"\n]+)', text))
    if len(names) < 22:
        raise SystemExit(f"table1_domains.csv: {len(names)} domain names, not 22")
    return {code: f"{code} {name.strip()}" for code, name in names.items()}


def t_domains(t) -> Table:
    df = t.df
    if list(df.columns) != [
        "Comparison",
        "Units",
        "Agreement or recall, % (95% CI)",
        "Cohen's κ (95% CI)",
    ]:
        raise SystemExit(f"domains: the columns are not v12's: {list(df.columns)}")
    NAMES = domain_names()
    rows = [["Comparison", "Listed units", "Agreement or recall, % (95% CI)", "Cohen's κ (95% CI)"]]
    agree = [r for _, r in df.iterrows() if not str(r["Comparison"]).startswith("Recall: ")]
    recall = [r for _, r in df.iterrows() if str(r["Comparison"]).startswith("Recall: ")]
    for label, part in (("Agreement", agree), ("Recall by domain, final validation", recall)):
        rows.append([BLOCK + label, "", "", ""])
        for r in part:
            name = listed(str(r["Comparison"]).removeprefix("Recall: "))
            code = name[:3]
            if label != "Agreement":
                if code not in NAMES:
                    raise SystemExit(f"domains: no Table 1 name for {name!r}")
                name = NAMES[code]
            rows.append([name, *(str(r[c]) for c in df.columns[1:])])
    note = [
        "Listed units, before standardization. The reference set was rated before the "
        "codebook revision, and its "
        "agreement on all listed units includes labels re-saved after the raters' discussion. "
        "Final validation: 254 new listed units (100 drawn at "
        "random, 154 drawn to fill rare domains) labeled by rater A blind to the labeling "
        "protocol. Audit: 200 adjudicated listed units drawn at random and labeled by rater A "
        "blind to every model label. Recall: the share of rater A's final-validation listed "
        "units in a domain "
        "given the same code by the labeling protocol; it was 100% in the other 14 of the 23 "
        "codes, and κ is not computed by domain (–). Wilson 95% CIs; bootstrap CIs for κ."
    ]
    return Table(
        "domains", "Domain labels: agreement, validation and recall", rows, note, t.sources
    )


MISSING_BLOCKS = {
    "All units": "All units",
    "Country, 2016–2025": "Country, 2016–2025",
    "Institution type, 2016–2025": "Institution type, 2016–2025",
    "No institution type, 2016–2025": "No institution type, 2016–2025",
}


def t_missing(t) -> Table:
    df = t.df
    if list(df.columns) != ["Breakdown", "Subgroup", "Units", "Unit not specified, %"]:
        raise SystemExit(f"missing: the columns are not v12's: {list(df.columns)}")
    rows = [["Subgroup", "Listed units", "Unit not specified, %"]]
    current = None
    for _, r in df.iterrows():
        if r["Breakdown"] != current:
            current = r["Breakdown"]
            rows.append([BLOCK + listed(MISSING_BLOCKS[current]), "", ""])
        rows.append([str(r["Subgroup"]), str(r["Units"]), str(r["Unit not specified, %"])])
    note = [
        "Distinct listed units of network-series publications. Unit not specified (V23): the "
        "text names an institution but no department or field from which a domain could be "
        "read. By year, 2016–2025, the share ranged from 7.8% (2025) to 10.6% (2017). Another 18 "
        "listed units of 2016–2025 were left unresolved by the adjudicator. Not shown: 143 "
        "listed units with no country, and those at institutions of other ROR types (archive "
        "8, other 197, funder 5)."
    ]
    return Table(
        "missing",
        "Missing domain information by country and institution type",
        rows,
        note,
        t.sources,
    )


BUILDERS: dict[str, Callable] = {
    "cohort": t_cohort,
    "network": t_network,
    "participation": t_participation,
    "within_between": t_within_between,
    "regions": t_regions,
    "grants": t_grants,
    "sensitivity": t_sensitivity,
    "hand_check": t_hand_check,
    "levels": t_levels,
    "labels": t_labels,
    "domains": t_domains,
    "missing": t_missing,
}


# --------------------------------------------------------------------------------------------
# Checks


LABEL_COLUMNS = {
    "cohort": ["Stage", "Item"],
    "network": ["Level", "Measure"],
    "participation": ["Level", "Measure"],
    "within_between": ["Period"],
    "regions": ["WHO region", "Measure"],
    "grants": ["Country"],
    "sensitivity": ["Category", "Analysis", "Why it was done"],
    "hand_check": ["Kind of pair"],
    "levels": ["Level", "Measure"],
    "labels": ["Label", "Measure"],
    "domains": ["Comparison"],
    "missing": ["Breakdown", "Subgroup"],
}


def check_values_kept(old, new: Table) -> None:
    """Every value cell of the v12 table is in the v13 table, as often, apart from the columns
    and the levels dropped by design; and v13 holds no value cell v12 did not."""
    df = old.df
    if new.slug == "levels":
        df = df[~df["Level"].isin(LEVELS_DROPPED)]
    value_cols = [c for c in df.columns if c not in LABEL_COLUMNS[new.slug]]
    value_cols = [c for c in value_cols if c not in new.dropped]
    want = Counter(SENS_CELLS.get(str(x), str(x)) for c in value_cols for x in df[c])
    body = [r for r in new.rows[1:] if not r[0].startswith(BLOCK)]
    got = Counter(c for r in body for c in r[new.n_labels :])
    if want != got:
        missing = want - got
        extra = got - want
        raise SystemExit(
            f"{new.slug}: values lost {dict(list(missing.items())[:5])} or added "
            f"{dict(list(extra.items())[:5])}"
        )


ITEM = re.compile(
    r"(?:Supplementary |[Mm]ain-text )?(?:Figs?\.|Tables?|Notes?|Data) \d+[a-z]?(?:,[a-z])*"
)
NUMBER = re.compile(r"(?<![\w.])[−-]?\d[\d,]*(?:\.\d+)?")


def numbers_of(text: str) -> set[str]:
    text = ITEM.sub(" ", text)
    return {m.group(0).replace("−", "").replace("-", "").rstrip(",") for m in NUMBER.finditer(text)}


def check_note_numbers(old, new: Table, extra: frozenset[str] = frozenset()) -> None:
    """Every number of the v13 note occurs in the v12 note or cells of the same table, or, for
    a paragraph moved from the removed Supplementary Notes, in their record (extra)."""
    cells = " ".join([*map(str, old.df.columns), *map(str, old.df.to_numpy().ravel())])
    known = numbers_of(" ".join(old.caption) + " " + cells) | {"1", "2", "3", "5"} | extra
    unknown = numbers_of(" ".join(new.note)) - known
    if unknown:
        raise SystemExit(f"{new.slug}: the note states numbers v12 did not: {sorted(unknown)}")


def check_cells(new: Table) -> None:
    width = len(new.rows[0])
    for i, r in enumerate(new.rows):
        if len(r) != width:
            raise SystemExit(f"{new.slug}: row {i} has {len(r)} cells, not {width}")
        if any("|" in c for c in r):
            raise SystemExit(f"{new.slug}: a cell holds '|'")
        if r[0].startswith(BLOCK) and any(c for c in r[1:]):
            raise SystemExit(f"{new.slug}: block row {r[0]!r} with values")
        if i and not r[0].startswith(BLOCK) and any(c.strip() == "" for c in r):
            raise SystemExit(f"{new.slug}: an empty cell in row {r[0]!r}")
    text = " ".join([new.title, *new.note, *(c for r in new.rows for c in r)])
    for pattern in (
        r"Supplementary Data [3-9]",
        r"Supplementary Data 1\d",
        "output files",
        "revision record",
        r"\bthe AI\b",
        "primary analysis",
        "domain span",
    ):
        if re.search(pattern, text):
            raise SystemExit(f"{new.slug}: holds {pattern!r}")


# --------------------------------------------------------------------------------------------
# The items of the removed Supplementary Notes that are really needed (Uday, 1 Dec 2026: the SI
# keeps only figures and tables). Each table note gains its paragraph below; every number in it
# is checked against MOVED_RECORD, the six notes as they stood after two verification rounds,
# whose source comments name the saved outputs (listed again in the table's sources).

MOVED_RECORD = ROOT / "docs" / "revision" / "V13_SI_NOTES_REMOVED.md"
UNIT_YEAR_CSV = "outputs_v2/analysis_v2_1/units_std_v2/a2_structure/subsample_differences.csv"
CHECKS_RESULTS = "outputs_v2/checks_v2_1/score/results.json"
ANCHOR_RESULTS = "outputs_v2/l7a_anchor/results.json"
ANCHOR_CASES = "outputs_v2/l7a_anchor/cases.csv"
UNIT_INSTITUTION = "data/labels_v2/ror/unit_institution_all.parquet"
ROR_DUMP = "data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip"
CROSSWALK = "config/crosswalk_v2_to_v1.yaml"


@functools.cache
def anchor_left_out() -> str:
    """The one labeled affiliation with one listed unit that the anchor score leaves out, and
    what its institution's ROR type makes it. Final audit (1 Dec 2026): "70 labeled
    affiliations" did not say that 71 have one listed unit; the confirmation pass then found that
    the 71st, left out because its code (unit not specified) takes its broader label from its
    institution's ROR type, which the anchor score did not read, is a miss by that type. The type
    is read here from the ROR dump with the analysis's own reader (geofund_v2_1.read_dump) and
    the crosswalk's registry branch, for this one unit."""
    import yaml

    if str(ROOT / "src") not in sys.path:
        sys.path.insert(0, str(ROOT / "src"))
    from ai_diabetology import geofund_v2_1 as gf

    r = json.loads((ROOT / ANCHOR_RESULTS).read_text())
    det, allp = r["scores"]["primary"]["determinate"], r["scores"]["primary"]["all_pending_miss"]
    total, n = r["primary_strings"], det["v2_1"]["n"]
    if total - n != 1 or allp["v2_1_pending_registry_dependent"] != 1:
        raise SystemExit(f"{ANCHOR_RESULTS}: {total} strings, {n} scored; expected one left out")
    cases = pd.read_csv(ROOT / ANCHOR_CASES)
    left = cases[cases["primary"] & cases["pending_registry"]]
    if len(left) != 1 or left["v2_1_codes"].iloc[0] != "V23":
        raise SystemExit(f"{ANCHOR_CASES}: {len(left)} left-out cases, not one unit coded V23")
    case = left.iloc[0]
    inst = pd.read_parquet(ROOT / UNIT_INSTITUTION)
    row = inst[inst["unit_id"] == case["unit_ids"]]
    if len(row) != 1 or row["id_kind"].iloc[0] != "ror":
        raise SystemExit(f"{case['unit_ids']}: not one unit with a ROR record")
    dump = gf.read_dump((ROOT / ROR_DUMP).read_bytes()).set_index("ror_id")
    types = set(str(dump.loc[row["institution_id"].iloc[0], "types"]).split("|"))
    branches = yaml.safe_load((ROOT / CROSSWALK).read_text())["crosswalk"]["text_branches"]
    healthcare = branches["V23_registry_healthcare"]
    label = (
        healthcare["v1_label"]
        if types & set(healthcare["registry_types"])
        else branches["V23_otherwise"]
    )
    domains = "match" if label == case["expert_v1"] else "miss"
    earlier = "match" if bool(case["may_match"]) else "miss"
    last = total % 10 if total % 100 not in (11, 12, 13) else 0
    suffix = {1: "st", 2: "nd", 3: "rd"}.get(last, "th")
    return (
        f"the {total}{suffix}, left out because its broader label depends on its institution's "
        f"type in ROR, is by that type a {domains} for the domains and a {earlier} for the "
        "earlier labels"
    )


def duplicate_kinds() -> str:
    """Which identifiers the duplicates paired, read from the checks' results (the 62% cut of the
    notes dropped this sentence of v12; the final audit of 1 Dec 2026 found the main text's
    limitation pointing to Supplementary Table 10 for it)."""
    r = json.loads((ROOT / CHECKS_RESULTS).read_text())["institution"]["opus"]["false_splits"]
    lr, ll, rr = (r["by_pair_kind"][k] for k in ("local with ROR", "local with local",
                                                   "ROR with ROR"))
    if rr["k"]:
        raise SystemExit(f"{CHECKS_RESULTS}: {rr['k']} ROR records judged duplicates, not 0")
    return (
        f"the duplicates paired a local identifier with a ROR record ({lr['k']} of {lr['n']} "
        f"items naming one) or with another local identifier ({ll['k']} of {ll['n']}), and no "
        f"ROR record duplicated another (0 of {rr['n']})"
    )


def unit_year_change() -> str:
    """The standardized units' change in the largest component from 2016 to 2025 in single-year
    equal-size samples, read from the unit-level run (not in the removed notes, which gave it for
    institutions only): "1.5 (−1.3 to 7.8)"."""
    d = pd.read_csv(ROOT / UNIT_YEAR_CSV)
    r = d[
        (d["family"] == "year")
        & (d["variant"] == "main")
        & (d["metric"] == "lcc_share")
        & (d["window_from"].astype(str) == "2016")
        & (d["window_to"].astype(str) == "2025")
    ]
    if len(r) != 1:
        raise SystemExit(f"{UNIT_YEAR_CSV}: {len(r)} rows for 2016 to 2025")
    r = r.iloc[0]

    def pts(x: float) -> str:
        return f"{100 * x:.1f}".replace("-", "−")

    return f"{pts(r['mean_difference'])} ({pts(r['p2_5'])} to {pts(r['p97_5'])})"


def moved() -> dict[str, tuple[str, list[str]]]:
    return {
        "cohort": (
            "Cohort table: the 17,006 records that pass the cohort rules, before the exclusions "
            "of the two series. Of the 69 records fetched by PMID, 65 had already been retrieved "
            "by the first search; of the other four, the two with an affiliation entered the "
            "cohort.",
            ["outputs_v2/l1_cohort/reconciliation.csv", "outputs_v2/l2_units/summary.json"],
        ),
        "network": (
            "In every chain of randomized networks, the first and second halves differed by "
            "0.075 of the null mean or less, except one: the share of ties on two or more "
            "publications, whose null mean is near zero, for standardized units in the 2019 "
            "window of the 2019–2025 analysis (0.255). Run again with five times the burn-in "
            "and thinning, from its seed and a second one, every measure kept its position "
            "against chance. In equal-size samples, the largest component in 2024 did not differ "
            "from that of either neighboring period, at either level.",
            [
                "outputs_v2/analysis_v2_1/units_std_v2_null_check_2019/null_2019.csv",
                "outputs_v2/analysis_v2_1/units_std_v2/a4_null/null_by_window.csv",
                "outputs_v2/analysis_v2_1/units_std_v2_close_merged/a4_null/null_by_window.csv",
                "outputs_v2/analysis_v2_1/institutions_validated/a4_null/null_by_window.csv",
                "outputs_v2/analysis_v2_1/institutions_validated/a2_structure/subsample_differences.csv",
                UNIT_YEAR_CSV,
            ],
        ),
        "sensitivity": (
            "Further results. Among the institution analyses, only the number of components (not "
            "shown) changed its position against chance: from above the range to inside it in "
            "2016–2019 with parent organizations and with the meeting-abstract collections, and "
            "from inside to above in 2020–2021, 2022–2023 and 2024 with ROR records only; for "
            "standardized units, positions were the same in the main analysis, with close pairs "
            "merged and on 2019–2025 only. Added back, the meeting-abstract collections raised "
            "the institution ties of 2016–2019 from 11,638 to 180,156 and clustering from 0.403 "
            "to 0.929, but the largest component (85.7%) stayed below chance. Without the five "
            "publications with 50 or more affiliations, the institutions' largest component "
            "changed by at most 0.5 percentage points in any period, and their clustering fell "
            "most in 2022–2023, from 0.557 to 0.337, still above the 0.243 expected by chance "
            "for that network. In two-year rolling windows (samples of 820 publications), the "
            "largest component changed from 2016–2017 to 2024–2025 by 0.2 percentage points "
            "(−6.4 to 6.7) among institutions and by 5.6 (0.5 to 14.2) among standardized units, "
            "5.5 (−1.6 to 15.5) with close pairs merged; in single years (samples of 370), from "
            f"2016 to 2025, by 0.9 (−19.1 to 16.8) among institutions and by {unit_year_change()} "
            "among standardized units. Retention between consecutive periods in equal-size "
            "samples was 47.9–51.2% for institutions with a ROR record only, against 38.1–41.4% "
            "in the main analysis, and 16.7–18.8% for standardized units with close pairs "
            "merged, against 13.7–15.3%; between full periods, it was 3.1–5.1% with raw "
            "affiliation text as nodes, against 34.3–47.8% for institutions.",
            [
                "outputs_v2/analysis_v2_1/institutions_validated/a11_sensitivity/network_material_change.csv",
                "outputs_v2/analysis_v2_1/institutions_validated/a3_network/network_by_window.csv",
                "outputs_v2/analysis_v2_1/institutions_validated/a4_null/null_by_window.csv",
                "outputs_v2/analysis_v2_1/institutions_validated/a2_structure/subsample_differences.csv",
                UNIT_YEAR_CSV,
                "outputs_v2/analysis_v2_1/units_std_v2_close_merged/a2_structure/subsample_differences.csv",
                "outputs_v2/analysis_v2_1/institutions_validated/a7_participation/retention.csv",
                "outputs_v2/analysis_v2_1/units_std_v2/a7_participation/retention.csv",
                "outputs_v2/analysis_v2_1/units_std_v2_close_merged/a7_participation/retention.csv",
            ],
        ),
        "hand_check": (
            "Reading the 175 pairs showed faults of the name rule, recorded and not corrected: "
            'two units joined by "and" taken as one name (8 pairs), the institution\'s own name '
            "taken as the unit's name (5), a name cut at a comma or run into the next unit's "
            "name (4), another organization named before the institution taken as the unit (2), "
            "and six single faults.",
            ["outputs_v2/unit_std/v2/check/breakdown_r2/breakdown.json (s2_faults)"],
        ),
        "levels": (
            "Merging every close pair formed 2,641 groups, 636 of three or more units; in 382 of "
            "them, a pair of members is joined only through a chain.",
            ["outputs_v2/analysis_v2_1/units_std_v2_close_merged/close_merge/summary.json"],
        ),
        "labels": (
            "Over all 300 institution items, the weighted share correct was 86.3% with rater A's "
            "blind verdicts on the 50 that rater A read and 84.5% with the checking model's "
            "verdicts alone; the table's 85.1% uses rater A's verdicts after review. The checking "
            "model judged 1 of 52 local identifiers to cover more than one institution; for ROR's "
            "matcher and offline links, a unit listed under the same ROR record named another "
            "institution for 35 of 92 and 13 of 93 items. It found an institution also under "
            "another identifier for 3 of 89 items of ROR's matcher, 6 of 89 offline links and 19 "
            f"of 77 local identifiers; {duplicate_kinds()}. In the pilot of ROR's matcher, "
            "its unchosen top candidate was right for only 15 of the 102 random listed units it "
            "left unmatched. The earlier parser read Portland as Poland and Columbia as Colombia "
            'and missed "UK", Taiwan and US addresses that give only a state; the earlier funder '
            'rule matched acronyms inside longer words ("Council" for NCI, "NSFC" for NSF, '
            '"NIHR" for NIH).',
            [
                "outputs_v2/checks_v2_1/score/results.json",
                "outputs_v2/l3_ror/pilot_overall.csv",
                "outputs_v2/l3_ror/pilot_ai_check/verdicts.csv",
                "tests/test_geography_v2.py",
                "tests/test_funding_v2.py",
            ],
        ),
        "domains": (
            "Under the draft codebook, the labeling protocol matched 72 of the 100 random listed "
            "units of the reference set (κ 0.70) and 122 of the 154 enriched ones; 45 changes, the "
            "last six of them clarifications, gave the refined codebook, which matched 249 of the "
            "254 it was refined on (Methods). In two practice rounds of 100 new listed units "
            "before the final validation, it matched rater A on 67 (κ 0.65) and 93 (κ 0.92). Its "
            "confidence "
            "tracked its accuracy: in the final validation, it matched on 12 of 19 listed units "
            "with a confidence below 0.6 and on 133 of 136 at 0.9 or above. Design-weighted "
            "recall was lowest for V03 (55%) and V22 (61%), estimates that rest on 2 and 3 random "
            "listed units. Collapsed to the 13 broader labels, the domains matched one blinded "
            "expert's labels on 62 of the 70 labeled affiliations with one listed unit "
            "(κ 0.87), and the earlier labels on 60 (κ 0.84; exact McNemar *P* = 0.75); "
            f"{anchor_left_out()}. These "
            "affiliations were read while the codebook was drafted, so this is a historical "
            "comparison, not a held-out test.",
            [
                "outputs_v2/l7_validation/first_test/validation.json",
                "outputs_v2/v2_1/refine_gold2/scores.json",
                "docs/revision/codebook_v2_1_changes.md",
                "outputs_v2/l7_fresh/final_test/result.json",
                "outputs_v2/l7_fresh2/final_test/result.json",
                "outputs_v2/l7_final/validation/result.json",
                "outputs_v2/l7_final/validation/by_code.csv",
                "outputs_v2/l7a_anchor/results.json",
                ANCHOR_CASES,
                UNIT_INSTITUTION,
                ROR_DUMP,
                CROSSWALK,
            ],
        ),
        "missing": (
            "In the earlier version, GPT-5-mini returned no usable label for 19,250 of 67,973 "
            "affiliations (28.3%): each request allowed 160 output tokens, which also had to hold "
            "the model's reasoning, so 16,045 requests failed because the response stopped at "
            "this limit, and another 3,205 requests received no response, almost all because of "
            "server errors. Failures ranged from 10.7% of affiliations whose unit type the 13 "
            "labels named to 52.9% of those they did not, from 26.1% to 31.2% across that "
            "version's periods, from 20.5% to 49.5% across the 20 country labels of its parser "
            "with at least 500 affiliations, and from 7.6% at companies to 41.1% at nonprofits "
            "among institution types with at least 500 affiliations.",
            [
                "outputs_v2/may_run/summary.json",
                "outputs_v2/may_run_by_institution_type/by_institution_type.csv",
                "outputs_v2/t0_codebook_audit/may_failure_by_codebook_coverage.csv",
            ],
        ),
    }


def moved_inputs() -> dict[str, str]:
    """The SHA-256 of the record of the removed notes and of every source of the moved
    paragraphs (confirmation pass, 1 Dec 2026: the builder read them without recording them)."""
    paths = {MOVED_RECORD.relative_to(ROOT).as_posix()}
    for _, sources in moved().values():
        paths |= {s.split(" ")[0] for s in sources}
    return {p: v12.v8.sha256(ROOT / p) for p in sorted(paths)}


def moved_numbers() -> set[str]:
    text = re.sub(r"<!--.*?-->", "", MOVED_RECORD.read_text(encoding="utf-8"), flags=re.S)
    return numbers_of(text)


# --------------------------------------------------------------------------------------------
# Rendering, splicing and main


def md_rows(rows: list[list[str]]) -> list[str]:
    head, *body = rows
    out = ["| " + " | ".join(head) + " |", "| " + " | ".join("---" for _ in head) + " |"]
    out += ["| " + " | ".join(r) + " |" for r in body]
    return out


def begin_marker(slug: str) -> str:
    return f"<!-- si13:table:{slug} begin ({SCRIPT_REL}; do not edit by hand) -->"


def end_marker(slug: str) -> str:
    return f"<!-- si13:table:{slug} end -->"


def render(t: Table) -> str:
    out = [begin_marker(t.slug), "", f"### Supplementary Table {t.number}. {t.title}", ""]
    out += md_rows(t.rows) + [""]
    for para in t.note:
        out += [para, ""]
    if t.sources:
        out += ["<!-- source: " + "; ".join(t.sources) + " -->", ""]
    out.append(end_marker(t.slug))
    return "\n".join(out)


BLOCK_RE = re.compile(
    r"<!-- si1[23]:table:(?P<slug>\w+) begin[^>]*-->.*?<!-- si1[23]:table:(?P=slug) end -->", re.S
)


def splice(si_text: str, rendered: dict[str, str]) -> str:
    found = {m.group("slug"): m for m in BLOCK_RE.finditer(si_text)}
    lacking = [s for s in rendered if s not in found]
    if lacking:
        raise SystemExit(f"the SI has no block for {', '.join(lacking)}")
    out = si_text
    for slug, m in sorted(found.items(), key=lambda kv: kv[1].start(), reverse=True):
        if slug not in rendered:
            raise SystemExit(f"the SI holds a block {slug!r} that v13 does not build")
        out = out[: m.start()] + rendered[slug] + out[m.end() :]
    return out


@dataclass
class Built:
    tables: dict[str, Table]
    table4: pd.DataFrame
    table4_sources: str
    inputs: dict[str, str]


def build() -> Built:
    inp = v12.Inputs()
    old = v12.build_si_tables(inp)
    if set(old) != set(BUILDERS):
        raise SystemExit(f"v12 builds the tables {sorted(old)}, not {sorted(BUILDERS)}")
    tables = {}
    moves = moved()
    for slug, make in BUILDERS.items():
        new = make(old[slug])
        extra: frozenset[str] = frozenset()
        if slug in moves:
            text, sources = moves[slug]
            new.note.append(text)
            new.sources = [*new.sources, *sources, MOVED_RECORD.relative_to(ROOT).as_posix()]
            # the record's numbers, and the values read here from their output files
            extra = frozenset(
                moved_numbers()
                | numbers_of(unit_year_change())
                | numbers_of(duplicate_kinds())
                | numbers_of(anchor_left_out())
            )
        check_cells(new)
        check_values_kept(old[slug], new)
        check_note_numbers(old[slug], new, extra)
        tables[slug] = new
    full, facts = v12.sensitivity_full(inp)
    if not full.equals(old["sensitivity"].df):
        raise SystemExit("Table 4 and the Supplementary Table of full results differ")
    t4 = v12.main_table4(full, facts)
    sources = v12.table4_sources(t4, full, facts)
    first = t4.columns[0]
    hits = t4[first] == ROR_OLD
    if hits.sum() != 1:
        raise SystemExit(f"Table 4: {hits.sum()} rows named {ROR_OLD!r}")
    t4 = t4.copy()
    t4[first] = [RELABEL.get(x, x) for x in t4[first]]
    if sources.count(ROR_OLD) < 1:
        raise SystemExit("Table 4 sources: the ROR-only row is not named")
    for old_name, new_name in RELABEL.items():
        sources = sources.replace(old_name, new_name)
    return Built(tables, t4, sources, dict(sorted(inp.read.items())))


def outputs(folder: Path, built: Built) -> dict[Path, str]:
    out = {}
    for t in built.tables.values():
        out[folder / "tables_si" / f"table{t.number}.md"] = render(t) + "\n"
    out[folder / "tables_main" / "table4_sensitivity.csv"] = v12.csv_text(built.table4)
    out[folder / "tables_main" / "table4_sensitivity_sources.md"] = built.table4_sources
    si = folder / SI_NAME
    out[si] = splice(
        si.read_text(encoding="utf-8"), {s: render(t) for s, t in built.tables.items()}
    )
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dir", type=Path, default=V13, help="the manuscript folder (manuscript_v13)")
    ap.add_argument("--check", action="store_true", help="fail if any written file is not current")
    args = ap.parse_args(argv)
    folder = args.dir
    if folder.resolve().is_relative_to(ROOT.resolve()) and folder.resolve() != V13.resolve():
        raise SystemExit(f"{folder}: inside the repository only manuscript_v13/ is written")
    built = build()
    files = outputs(folder, built)
    if args.check:
        stale = [str(p) for p, text in files.items() if not p.exists() or p.read_text() != text]
        if stale:
            raise SystemExit("stale: " + ", ".join(stale))
        print(f"{len(built.tables)} SI tables and main Table 4 current")
        return
    for old in (folder / "tables_si").glob("table*.md"):
        old.unlink()
    for p, text in files.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    manifest = {
        "script": SCRIPT_REL,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "layered_on": "scripts/revision/build_si_tables_v12.py",
        "inputs_sha256": {**built.inputs, **moved_inputs()},
        "outputs_sha256": {
            str(p.relative_to(folder)): v12.v8.sha256(p) for p in files if p.name != SI_NAME
        },
        "tables": {
            t.number: {
                "slug": s,
                "rows": len(t.rows) - 1,
                "columns": len(t.rows[0]),
                "dropped": t.dropped,
            }
            for s, t in built.tables.items()
        },
    }
    (folder / "tables_si" / "build_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        "written: "
        + ", ".join(f"{t.number} {s} ({len(t.rows) - 1} rows)" for s, t in built.tables.items())
        + "; main Table 4"
    )


if __name__ == "__main__":
    main()
