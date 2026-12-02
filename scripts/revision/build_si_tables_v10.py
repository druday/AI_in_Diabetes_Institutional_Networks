"""Build the Supplementary Tables of manuscript v10, main-text Table 6, and the SI references.

v10 follows the first author's notes on v9 (29 Nov 2026):

- main-text Table 6 is grouped by what each sensitivity analysis changes (network nodes; the
  publications and years included; how domains are assigned), with the primary analysis first,
  a "why it was done" clause for every row, and the setting of each row spelled out (which
  institutions are the nodes, which publications and years enter, which domains are counted);
- the tables' titles, headers, row labels and captions use the standard terms of
  docs/revision/TERMINOLOGY_V10.md (unit, not "labeling unit"; affiliation, not "affiliation
  string"; pair weight, not "tie weight within institutions"; parent organization, not
  "roll-up"; single-year windows; samples of equal size);
- every method is described in the main Methods (npj Digital Medicine has no Supplementary
  Methods), so the captions point to the Methods for definitions, and the Supplementary Notes
  keep only records and supporting results;
- the SI's references follow Nature style (npj Digital Medicine): up to five authors, else the
  first author et al.; journal abbreviation in italics, volume in bold, pages, year in
  parentheses; datasets and preprints in Nature's form. The text is written here from each
  item's Zotero data, and the Zotero document style is http://www.zotero.org/styles/nature.

Values are never recomputed here. Each table is built by the v9 builder
(scripts/revision/build_si_tables_v9.py, never changed here, which builds on the v8 one) and only
its wording is changed, through replacements that must each match exactly once, so a change in
the v9 text fails loudly. Main Table 6 takes every value from v9's Table 6. v9 stays
reproducible, and this script writes only under manuscript_v10/.

Outputs:

- manuscript_v10/tables_si/tableN.md (N = 1-7), references.md and build_manifest.json;
- manuscript_v10/tables_main/table6_sensitivity.csv (one header row, formatted strings), with
  table6_sensitivity_sources.md beside it (the output of each row, by its protocol code, which
  the table itself never names);
- manuscript_v10/references_si.json: for each SI reference number, the Zotero item of
  manuscript_v10/references.json. Items are found by a fixed identifier (DOI or URL) in their
  text, not by their number, so a renumbered main reference list is followed.

With --splice, the blocks between
    <!-- si10:tableN begin ... -->  and  <!-- si10:tableN end -->,   and
    <!-- si10:references begin ... --> and <!-- si10:references end -->
in manuscript_v10/supplementary_information.md are replaced by fresh ones; --check exits
non-zero when any of them, Table 6 or references_si.json differs from a fresh build, or when the
SI's citations are not numbered in order of first appearance.

Run with the project's Python:
    /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
        scripts/revision/build_si_tables_v10.py --splice
"""

import argparse
import importlib.util
import json
import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
V9_BUILDER = ROOT / "scripts" / "revision" / "build_si_tables_v9.py"
V10 = ROOT / "manuscript_v10"
OUT = V10 / "tables_si"
SI = V10 / "supplementary_information.md"
MAIN_T6 = V10 / "tables_main" / "table6_sensitivity.csv"
MAIN_T6_SOURCES = V10 / "tables_main" / "table6_sensitivity_sources.md"
REFS_MAIN = V10 / "references.json"
REFS_SI = V10 / "references_si.json"
SCRIPT_REL = "scripts/revision/build_si_tables_v10.py"


def _load_v9():
    spec = importlib.util.spec_from_file_location("build_si_tables_v9_for_v10", V9_BUILDER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


v9 = _load_v9()
v8 = v9.v8
Inputs, Table, frame, n = v9.Inputs, v9.Table, v9.frame, v9.n
RUN_REL, DASH = v9.RUN_REL, v9.DASH
T6_LCC, T6_POS, T6_SM, T6_OR, T6_DIFF = v9.T6_LCC, v9.T6_POS, v9.T6_SM, v9.T6_OR, v9.T6_DIFF
ANALYSIS_CODE = re.compile(r"\bs(?:0[1-9]|1[0-2])\b")


def begin_marker(key: str) -> str:
    return f"<!-- si10:{key} begin ({SCRIPT_REL}; do not edit by hand) -->"


def end_marker(key: str) -> str:
    return f"<!-- si10:{key} end -->"


def render(t: Table) -> str:
    out = [begin_marker(t.key), "", f"### Supplementary Table {t.number}. {t.title}", ""]
    out += [v8.md_table(t.df), ""]
    for para in t.caption:
        out += [para, ""]
    if t.sources:
        out += ["<!-- source: " + "; ".join(t.sources) + " -->", ""]
    out.append(end_marker(t.key))
    return "\n".join(out)


def retext(text: str, pairs: list[tuple[str, str]], where: str) -> str:
    """text with each old replaced by its new; every old must occur exactly once."""
    for old, new in pairs:
        k = text.count(old)
        if k != 1:
            raise SystemExit(f"{where}: {old!r} occurs {k} times, not once")
        text = text.replace(old, new)
    return text


def relabel(df: pd.DataFrame, column: str, mapping: dict[str, str], where: str) -> pd.DataFrame:
    """df with the cells of column renamed by mapping; every old label must be one row (or,
    with a trailing '*', the prefix of at least one row)."""
    df = df.copy()
    for old, new in mapping.items():
        if old.endswith("*"):
            hit = df[column].str.startswith(old[:-1])
            if not hit.any():
                raise SystemExit(f"{where}: no row starts with {old[:-1]!r}")
            df.loc[hit, column] = new + df.loc[hit, column].str[len(old) - 1 :]
        else:
            hit = df[column] == old
            if hit.sum() != 1:
                raise SystemExit(f"{where}: {old!r} is not one row")
            df.loc[hit, column] = new
    return df


def reword(t: Table, caption: list[tuple[str, str]], **changes) -> Table:
    where = f"Supplementary Table {t.number}"
    text = retext("\n\n".join(t.caption), caption, where)
    return replace(t, caption=text.split("\n\n"), **changes)


# --------------------------------------------------------------------------------------------
# Supplementary Tables 1-7: the v9 tables in the standard terms


def table1_cohort(inp: Inputs) -> Table:
    t = v9.table1_cohort(inp)
    df = relabel(
        t.df,
        "Group",
        {
            "All records in the cohort table": "All PubMed records in the cohort table",
            "Second record of a DOI duplicate": "Second PubMed record of a DOI duplicate",
            "Records with an unparsed PubMed date": "PubMed records with an unparsed date",
            # config/protocol.yaml screening: diabetes terms only (title, abstract, MeSH)
            "Failed the AI and diabetes screen": "Failed the diabetes-term screen",
        },
        "Supplementary Table 1",
    )
    if "Group" not in df.columns:
        raise SystemExit("Supplementary Table 1: the v9 columns have changed")
    # "group" is kept for the analysis groups of domains
    df = df.rename(columns={"Group": "Item"})
    man = inp.ext_json(f"{v8.COHORT_REL}/manifest.json")
    scr, counts = man["preprint_duplicate_screen"], man["counts"]
    if scr["answered_yes"] != scr["candidate_pairs"] or scr["answered_no"] != 0:
        raise SystemExit("Supplementary Table 1: not every candidate pair was confirmed")
    # preprints kept in the publication series, and those of them with a journal version that
    # is not in the cohort (the candidate pairs whose published version lies outside it)
    kept = counts["is_preprint"] - scr["preprints_with_published_version_in_cohort"]
    outside = scr["candidate_pairs"] - scr["pairs_with_published_version_in_cohort"]
    t = reword(
        t,
        [
            (
                "two records fetched by PMID and 51 records whose PubMed date the earlier code "
                "could not parse (Supplementary Note 1).",
                "two PubMed records fetched by PMID and 51 whose PubMed date the earlier code "
                'could not parse (for example, "2022 Winter"). The screen of the '
                f"{n(counts['is_preprint'])} preprints for a published version found "
                f"{n(scr['candidate_pairs'])} candidate pairs, and rater A confirmed all "
                f"{n(scr['answered_yes'])} by hand. Of the {n(kept)} preprints kept in the "
                f"publication series, {n(outside)} have a journal version outside the cohort.",
            ),
            ("growth and geography counts;", "growth and country counts;"),
            ("The three retrieval groups overlap,", "The three retrievals overlap,"),
            (
                "Derivation in Supplementary Fig. 1;",
                "Rules in Methods; derivation in Supplementary Fig. 1;",
            ),
        ],
        df=df,
    )
    return replace(
        t,
        sources=[
            *t.sources,
            f"{v8.COHORT_REL}/manifest.json (counts.is_preprint; preprint_duplicate_screen: "
            "candidate_pairs, answered_yes, pairs_with_published_version_in_cohort, "
            "preprints_with_published_version_in_cohort); config/protocol.yaml "
            "(screening.include_terms)",
        ],
    )


def table2_network(inp: Inputs) -> Table:
    t = v9.table2_network(inp)
    df = relabel(
        t.df,
        "Measure",
        {
            "Pairs of institutions linked on two or more publications, %*": (
                "Ties formed on two or more publications, %"
            )
        },
        "Supplementary Table 2",
    )
    return reword(
        t,
        [
            ("Size-matched: 2,000", "Samples of equal size (size-matched): 2,000"),
            # Nature style: a capital, italic P, as in the main-text Table 3 legend
            ("empirical p values", "empirical *P* values"),
            (
                "the networks of single years, rolling windows and the sensitivity analyses",
                "the networks of single-year windows, two-year rolling windows and the "
                "sensitivity analyses",
            ),
            ("methods in Supplementary Note 5.", "definitions in Methods."),
            # Fault (fifth check, 30 Nov 2026): main Table 3 gives null-model bands only for the
            # largest connected component and transitivity; this table carries the others
            (
                "the observed values and null-model bands of partners, institutions with no "
                "partner, the largest connected component and transitivity are in Table 3",
                "the observed partners and institutions with no partner, and the observed values "
                "and null-model bands of the largest connected component and transitivity, are in "
                "Table 3",
            ),
        ],
        df=df,
        # TERMINOLOGY_V10: "samples of equal size" in prose and titles; "size-matched" only in
        # headers and legends after that definition
        title="Network measures by period: samples of equal size, components and clustering",
    )


def table3_within_between(inp: Inputs) -> Table:
    t = v9.table3_within_between(inp)
    cols = {
        "Window": "Period",
        "Tie weight within institutions, % (95% CI)": "Pair weight within institutions, % (95% CI)",
    }
    if not set(cols) <= set(t.df.columns):
        raise SystemExit("Supplementary Table 3: the v9 columns have changed")
    df = t.df.rename(columns=cols)
    return reword(
        t,
        [
            ("two or more distinct labeling units.", "two or more distinct units."),
            (
                "A within-institution pair is two units of one institution, a "
                "between-institution pair units of two institutions;",
                "A within-institution pair is two units of the same institution on a "
                "publication, a between-institution pair two units of different institutions;",
            ),
            (
                "intervals over publications for the tie weight.",
                "intervals over publications for the pair weight.",
            ),
            (
                "In the string network of the earlier version of this analysis,",
                "In the network of the earlier version of this analysis, in which each "
                "distinct affiliation text was a node,",
            ),
            ("joined two strings of one institution", "joined two affiliations of one institution"),
            ("the tie weight between institutions,", "the pair weight between institutions,"),
        ],
        df=df,
    )


NO_TYPE_SUBGROUPS = ("Local identifier (no ROR record)", "No identifiable institution")


def table4_missing(inp: Inputs) -> Table:
    t = v9.table4_missing(inp)
    cols = {"Grouping": "Breakdown", "Group": "Subgroup"}
    if not set(cols) <= set(t.df.columns):
        raise SystemExit("Supplementary Table 4: the v9 columns have changed")
    df = t.df.rename(columns=cols)
    # Fault (fourth check, 30 Nov 2026): the Methods give units with a local identifier or none
    # no institution type, but the table listed them under "Institution type"
    untyped = df["Subgroup"].isin(NO_TYPE_SUBGROUPS)
    if untyped.sum() != len(NO_TYPE_SUBGROUPS) or set(df.loc[untyped, "Breakdown"]) != {
        "Institution type, 2016–2025"
    }:
        raise SystemExit("Supplementary Table 4: the rows without an institution type changed")
    df.loc[untyped, "Breakdown"] = "No institution type, 2016–2025"
    return reword(
        t,
        [
            ("Units are distinct labeling units of", "Counts are of distinct units of"),
            # the definition of institution type is a method and sits in the Methods (Geography
            # and funding analyses); Fault (30 Nov 2026): the table note was its only definition
            (
                "Institution type is the primary type of the unit's ROR record; units with a "
                "local identifier or no identifiable institution have no ROR type.",
                "Institution type as defined in the Methods.",
            ),
            ("Smaller groups (ROR types", "Smaller subgroups (ROR types"),
            ("publications with no domain unit", "publications with no unit that has a domain"),
        ],
        df=df,
    )


def table5_grants(inp: Inputs) -> Table:
    return v9.table5_grants(inp)


def table6_labels(inp: Inputs) -> Table:
    t = v9.table6_labels(inp)
    df = relabel(
        t.df,
        "Measure",
        {
            "All units: local institution identifier": "All units: local identifier",
            "OpenAlex: the same ROR institutions for an affiliation string": (
                "OpenAlex: the same ROR institutions for an affiliation"
            ),
            "OpenAlex: the same, both rolled up to the top-level parent": (
                "OpenAlex: the same, both merged into their parent organizations"
            ),
        },
        "Supplementary Table 6",
    )
    return reword(
        t,
        [
            (
                "Units are labeling units (cleaned affiliations), 61,610 in all.",
                "Units: the 61,610 distinct units (Supplementary Note 2).",
            ),
            (
                "(for example, a hospital department matched to its university)",
                "(for example, a unit of a university hospital matched to the university)",
            ),
            (
                "OpenAlex: affiliation strings with a ROR institution on both sides.",
                "OpenAlex: affiliations with a ROR institution on both sides.",
            ),
            ("ROR-only coverage,", "coverage with ROR institutions only,"),
            # the routes are a method, described in the Methods; the note names them only
            (
                "Institutions: ROR's affiliation matcher first; the units it left were read twice "
                "by an AI reader, linked offline to the archived ROR release where one record "
                "matched, and otherwise given local identifiers.",
                "Institutions: the three routes (ROR's matcher, offline links to a ROR record and "
                "local identifiers) are described in the Methods.",
            ),
            # SI Terms: "the AI reader" is Claude Opus 5.5 reading the check samples
            ("read blind by an AI reader,", "read blind by the AI reader,"),
            # the Methods name this route "ROR's matcher"
            (
                "In the first ROR round, 15 of the 19 errors were of level",
                "Of the 19 errors of ROR's matcher, 15 were of level",
            ),
        ],
        df=df,
    )


RATER_AGREEMENT_REL = "outputs_v2/l7_gold/rater_agreement.json"


def table7_domains(inp: Inputs) -> Table:
    """Fault (30 Nov 2026): the row "all units, before settlement" read as independent of the
    raters' discussion, although rater B re-saved some of the first labels after it."""
    t = v9.table7_domains(inp)
    hist = inp.ext_json(RATER_AGREEMENT_REL)["by_history"]["b_items_1_to_split"]
    first, resaved = hist["before_talk"]["n"], hist["resaved_after_snapshot"]
    return reword(
        t,
        [
            (
                "was rated before the codebook revision (Supplementary Note 2); the final "
                "validation set",
                "was rated before the codebook revision (Supplementary Note 2), and agreement on "
                f"all its units before settlement includes {n(resaved)} of rater B's first "
                f"{n(first)} labels re-saved after the raters' discussion, so it is not "
                "independent of the discussion (Supplementary Note 3). The final validation set",
            ),
        ],
        sources=[
            *t.sources,
            f"{RATER_AGREEMENT_REL} (by_history.b_items_1_to_split: before_talk.n, "
            "resaved_after_snapshot)",
        ],
    )


SI_BUILDERS = [
    table1_cohort,
    table2_network,
    table3_within_between,
    table4_missing,
    table5_grants,
    table6_labels,
    table7_domains,
]


# --------------------------------------------------------------------------------------------
# Main-text Table 6: the sensitivity analyses grouped by what they change

T6_CATEGORY = "Category"
T6_ANALYSIS = "Analysis"
T6_WHY = "Why it was done"
T6_NODES = "Network nodes"
T6_PUBS = "Publications and years"
T6_DOMAINS = "Domains"
SETTINGS = [T6_NODES, T6_PUBS, T6_DOMAINS]
RESULTS = [T6_LCC, T6_POS, T6_SM, T6_OR, T6_DIFF]
T6_COLUMNS = [T6_CATEGORY, T6_ANALYSIS, T6_WHY, *SETTINGS, *RESULTS]
CATEGORIES = ["Primary analysis", "Network nodes", "Publications and years", "Domain assignment"]

PRIMARY_SETTINGS = {
    T6_NODES: "Institutions: ROR records and local identifiers",
    T6_PUBS: "Network series, 2016–2025",
    T6_DOMAINS: "22 domains",
}
# (category, analysis, v9 row label, why it was done, settings that differ from the primary
# analysis); {k_retracted} is filled from the cohort reconciliation
T6_ROWS = [
    (
        "Primary analysis",
        "Primary analysis",
        "Primary analysis",
        "Reference for every other row",
        {},
    ),
    (
        "Network nodes",
        "ROR institutions only",
        "ROR institutions only",
        "Tests whether errors in local identifiers change the results",
        {T6_NODES: "Institutions with a ROR record only"},
    ),
    (
        "Network nodes",
        "Institutions merged into their parent organization",
        "Institutions merged into their parent organization",
        # fault (30 Nov 2026): the reason named hospitals and universities, but the example
        # (Massachusetts General Hospital under Mass General Brigham) is a health system
        "Tests whether counting hospitals and institutes apart from their university or health "
        "system changes connectivity",
        {T6_NODES: "Parent organizations; local identifiers unchanged"},
    ),
    (
        "Network nodes",
        "Affiliation strings as nodes",
        "Affiliation strings as nodes",
        "Tests how much matching affiliations to institutions changes connectivity",
        {T6_NODES: "Affiliation texts, each distinct text one node"},
    ),
    (
        "Publications and years",
        "2019–2025 only",
        "2019–2025 only",
        "Tests whether incomplete indexing of affiliations in early years drives the trends",
        {T6_PUBS: "Network series, 2019–2025"},
    ),
    (
        "Publications and years",
        "Without the five publications with 50 or more affiliations",
        "Without the five records with 50 or more affiliations",
        "Tests whether a few very large publications drive the results",
        {T6_PUBS: "Network series, 2016–2025, without the five publications with ≥50 affiliations"},
    ),
    (
        "Publications and years",
        "Without retracted publications",
        "Without retracted publications",
        "Tests whether retracted publications change the results",
        {T6_PUBS: "Network series, 2016–2025, without the {k_retracted} retracted publications"},
    ),
    (
        "Publications and years",
        "With the four meeting-abstract collections added back",
        "With the four meeting-abstract collections added back",
        "Tests whether leaving out the meeting-abstract collections changes connectivity",
        {
            T6_PUBS: "Network series, 2016–2025, with the four meeting-abstract collections "
            "added back"
        },
    ),
    (
        "Domain assignment",
        'Without units coded "unit not specified"',
        "Without units that name no department",
        "Tests whether units without domain information bias interdisciplinarity",
        {T6_DOMAINS: '22 domains; "unit not specified" and unresolved units left out'},
    ),
    (
        "Domain assignment",
        '"Unit not specified" units at healthcare institutions counted as general and '
        "internal medicine",
        "Such units at healthcare organizations counted as general medicine",
        "Tests whether hospital units that name no field hide clinical medicine",
        {T6_DOMAINS: '22 domains; "unit not specified" at healthcare institutions counted as V08'},
    ),
    (
        "Domain assignment",
        "13 broader labels used in an initial version of this analysis",
        "13 broader labels (crosswalk)",
        "Tests whether the finer domains of the codebook drive the trend",
        {T6_DOMAINS: "13 broader labels, through a fixed crosswalk"},
    ),
    (
        "Domain assignment",
        "Merged specialties",
        "Merged specialties",
        "Tests whether splitting closely related specialties inflates interdisciplinarity",
        {
            T6_DOMAINS: "Endocrinology, diabetes and metabolism (V04), diabetes complications "
            "specialties (V06), and pediatrics and maternal health (V07) as one domain"
        },
    ),
    (
        "Domain assignment",
        "Eight analysis groups",
        "Eight analysis groups",
        "Tests whether the trend holds when domains are grouped more coarsely",
        {T6_DOMAINS: "Eight analysis groups (A–H) in place of domains"},
    ),
]


def retracted_count(inp: Inputs) -> int:
    rec = inp.ext_csv(f"{v8.COHORT_REL}/reconciliation.csv").set_index(["step", "group"])
    return int(rec.loc[("network_series", "flag_retracted"), "n_pmids"])


def main_table6(inp: Inputs) -> tuple[pd.DataFrame, str]:
    """Main-text Table 6, every value taken from v9's Table 6, and its suggested legend note."""
    t9, note9 = v9.main_table6(inp)
    by9 = t9.set_index("Analysis")
    if len(by9) != len(T6_ROWS) or set(by9.index) != {r[2] for r in T6_ROWS}:
        raise SystemExit("main Table 6: the v9 rows have changed")
    fill = {"k_retracted": n_text(retracted_count(inp))}
    rows = []
    for category, analysis, label9, why, settings in T6_ROWS:
        r = by9.loc[label9]
        cells = PRIMARY_SETTINGS | {k: v.format(**fill) for k, v in settings.items()}
        rows.append(
            {
                T6_CATEGORY: category,
                T6_ANALYSIS: analysis,
                T6_WHY: why,
                **cells,
                **{c: r[c] for c in RESULTS},
            }
        )
    df = frame(rows)[T6_COLUMNS]
    if any(ANALYSIS_CODE.search(str(v)) for v in df.to_numpy().ravel()):
        raise SystemExit("main Table 6 holds an analysis code")
    if any(not r[T6_PUBS].startswith("Network series, ") for r in rows):
        # fault (30 Nov 2026): three rows began "2016–2025, ...", so they did not show that
        # only one setting changed
        raise SystemExit("main Table 6: a Publications and years cell omits the network series")
    note = retext(
        note9,
        [
            (
                f"A dash ({DASH}) marks",
                "Rows are grouped by what each analysis changes; each repeats the primary "
                "analysis with the settings shown in the columns Network nodes, Publications and "
                f"years, and Domains. A dash ({DASH}) marks",
            ),
            (
                "the model adjusted for paper size only",
                "the model adjusted for paper size (the number of distinct units on a "
                "publication) only",
            ),
        ],
        "main Table 6 note",
    )
    # fault (30 Nov 2026): "not computed ... or does not apply" left the reader to guess which
    # cells; the dashes are now named, and checked against the table, so a new dash fails here
    dash_old = (
        f"A dash ({DASH}) marks a value that was not computed for that analysis or does not apply."
    )
    dash_new = f"A dash ({DASH}) marks a value that was not computed: {DASHES}."
    note = retext(note, [(dash_old, dash_new)], "main Table 6 note")
    check_dashes(df)
    return df, note


# the cells of main Table 6 that hold a dash, by row and column, as the legend names them
DASHES = (
    "the network results of the domain-assignment analyses and of the analysis without "
    "retracted publications; the null-model position and size-matched change with affiliation "
    "strings as nodes, and the size-matched change with the meeting-abstract collections; and "
    "the interdisciplinarity results of the network-node analyses and of the meeting-abstract "
    "collections"
)


def expected_dashes() -> set[tuple[str, str]]:
    """(analysis, column) of every dash that DASHES names."""
    network = [T6_LCC, T6_POS, T6_SM]
    interdisciplinarity = [T6_OR, T6_DIFF]
    want = set()
    for category, analysis, *_ in T6_ROWS:
        if category == "Domain assignment" or analysis == "Without retracted publications":
            want |= {(analysis, c) for c in network}
        if category == "Network nodes":
            want |= {(analysis, c) for c in interdisciplinarity}
    want |= {("Affiliation strings as nodes", c) for c in (T6_POS, T6_SM)}
    meeting = "With the four meeting-abstract collections added back"
    want |= {(meeting, c) for c in (T6_SM, *interdisciplinarity)}
    return want


def check_dashes(df: pd.DataFrame) -> None:
    got = {(r[T6_ANALYSIS], c) for _, r in df.iterrows() for c in RESULTS if r[c] == DASH}
    if got != expected_dashes():
        raise SystemExit(
            "main Table 6: the dashes differ from those the legend names: "
            f"extra {sorted(got - expected_dashes())}, missing {sorted(expected_dashes() - got)}"
        )


def n_text(k: int) -> str:
    return v8.n(k)


def main_table6_sources(t6: pd.DataFrame, note: str) -> str:
    lines = [
        "# Main-text Table 6: sources",
        "",
        f"Written by `{SCRIPT_REL}` from the final run (`{RUN_REL}/`). Every value is taken "
        "from v9's Table 6 (`scripts/revision/build_si_tables_v9.py`, `main_table6`), which "
        "reads the v8 Supplementary Table 6 builder (`scripts/revision/build_si_tables_v8.py`, "
        "`table6_sensitivity`), so the values equal those of v8 and v9. v10 groups the rows by "
        "what each analysis changes, adds why each was done and spells out each row's settings.",
        "",
        "Suggested legend note:",
        "",
        f"> {note}",
        "",
        "Each row's protocol code and output (the table itself names no code):",
        "",
        "| Category | Row | Protocol code | Output under the final run |",
        "| --- | --- | --- | --- |",
    ]
    code9 = {r[0]: r[1] for r in v9.MAIN_T6_ROWS}
    for category, analysis, label9, _, _ in T6_ROWS:
        code = code9[label9]
        shown = "none" if code in ("main", "meeting_abstracts") else code
        lines.append(f"| {category} | {analysis} | {shown} | {v9.MAIN_T6_OUTPUTS[code]} |")
    lines += [
        "",
        "<!-- source: "
        f"{RUN_REL}/a11_sensitivity/summary.csv and summary_deferred.csv (odds ratio: exp of "
        "the log odds and its bounds); a11_sensitivity/network_material_change.csv; "
        "a4_null/null_by_window.csv; a3_network/network_by_window.csv; "
        "a2_structure/subsample_differences.csv; a6_size/trend.json; "
        "a6_size_units_only/trend.json; outputs_v2/l1_cohort/reconciliation.csv "
        "(network_series flag_retracted) -->",
        "",
    ]
    if len(t6) != len(T6_ROWS):
        raise SystemExit("main Table 6: row count")
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------
# References of the SI: numbered by first citation, found in the main list by DOI, written in
# Nature style

NATURE_STYLE = "http://www.zotero.org/styles/nature"
# (label, DOI of the item in manuscript_v10/references.json), in order of first citation in the
# SI. The Methods now hold every method, so the SI cites only what its own text names: the
# interval methods in "Terms used throughout" and, in Supplementary Note 4, the registry, the
# cross-check source and Gwet's AC1.
SI_REFERENCES = [
    ("Wilson 1927", "10.1080/01621459.1927.10502953"),
    ("Cohen 1960", "10.1177/001316446002000104"),
    ("ROR data release", "10.5281/zenodo.24378467"),
    ("OpenAlex", "10.48550/arXiv.2205.01833"),
    ("Gwet 2008", "10.1348/000711006X126600"),
]
# Nature's journal abbreviations (ISO 4, with full stops), for the journals the SI cites
JOURNAL_ABBREVIATIONS = {
    "Journal of the American Statistical Association": "J. Am. Stat. Assoc.",
    "Educational and Psychological Measurement": "Educ. Psychol. Meas.",
    "British Journal of Mathematical and Statistical Psychology": "Br. J. Math. Stat. Psychol.",
}
MAX_AUTHORS = 5  # Nature: up to five authors, otherwise the first author et al.


def check_citations(text: str) -> None:
    cited = v9.citation_numbers(text)
    first = list(dict.fromkeys(cited))
    want = list(range(1, len(SI_REFERENCES) + 1))
    if first != want:
        raise SystemExit(f"SI citations by first appearance are {first}, not {want}")
    if "[ref:" in text:
        raise SystemExit("the SI still holds a [ref: ...] tag")


def find_reference(main: dict, doi: str) -> str:
    hits = [
        k
        for k, v in main["references"].items()
        if str(v.get("itemData", {}).get("DOI", "")).lower() == doi.lower()
    ]
    if len(hits) != 1:
        raise SystemExit(f"references.json: DOI {doi!r} is in {len(hits)} items, not one")
    return hits[0]


def initials(given: str) -> str:
    """'Edwin B.' -> 'E. B.'; 'Kilem Li' -> 'K. L.'; 'J' -> 'J.'; 'Jean-Paul' -> 'J.-P.'."""
    out = []
    for word in given.replace(".", " ").split():
        out.append("-".join(f"{part[0]}." for part in word.split("-") if part))
    return " ".join(out)


def nature_authors(authors: list[dict]) -> str:
    names = []
    for a in authors:
        if "literal" in a:
            names.append(a["literal"])
        else:
            names.append(f"{a['family']}, {initials(a.get('given', ''))}".rstrip(", "))
    if len(names) > MAX_AUTHORS:
        return f"{names[0]} *et al.*"
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " & " + names[-1]


def nature_text(item: dict) -> str:
    """One reference in Nature style, with Markdown italics and bold, from its CSL item."""
    year = item["issued"]["date-parts"][0][0]
    authors = nature_authors(item["author"])
    if not authors.endswith("."):
        authors += "."
    title = item["title"].rstrip(".")
    kind = item["type"]
    if kind == "article-journal":
        journal = JOURNAL_ABBREVIATIONS.get(item["container-title"])
        if journal is None:
            raise SystemExit(f"no Nature abbreviation for {item['container-title']!r}")
        pages = str(item["page"]).replace("-", "–")
        return f"{authors} {title}. *{journal}* **{item['volume']}**, {pages} ({year})."
    if kind == "dataset":
        return f"{authors} {title}. {item['publisher']} https://doi.org/{item['DOI']} ({year})."
    if kind == "article":  # a preprint
        return f"{authors} {title}. Preprint at https://doi.org/{item['DOI']} ({year})."
    raise SystemExit(f"no Nature form for item type {kind!r}")


def references_si() -> dict:
    main = json.loads(REFS_MAIN.read_text())
    refs = {}
    for i, (label, doi) in enumerate(SI_REFERENCES, start=1):
        num = find_reference(main, doi)
        item = main["references"][num]
        if not item.get("uri") or not item.get("itemData"):
            raise SystemExit(f"references.json item {num} lacks uri or itemData")
        refs[str(i)] = {
            "uri": item["uri"],
            "itemData": item["itemData"],
            "text": nature_text(item["itemData"]),
            "main_text_number": int(num),
            "label": label,
        }
    return {
        "style": NATURE_STYLE,
        "user_library": main.get("user_library"),
        "source": "manuscript_v10/references.json (Zotero items, found by DOI; numbers of the "
        "main text at the time of the build); text in Nature style",
        "references": refs,
    }


def references_block(refs: dict) -> str:
    out = [begin_marker("references"), ""]
    for k, v in refs["references"].items():
        out.append(f"{k}. {v['text']}")
    out += ["", end_marker("references")]
    return "\n".join(out)


# --------------------------------------------------------------------------------------------
# Build, splice, check


# Supplementary Data numbers of v9 (and of the first v10 draft) -> v10 numbers, in order of
# first citation in the assembled main text (the network explorer in the Discussion, then the
# Methods: codebook, its first draft, crosswalk, prompts, human labels, revision record, outputs
# of the final run, sensitivity outputs, protocol files, deviations, label tables, registry
# archive and model batches, earlier labels). Fault (29 Nov 2026): the main text first cited
# Supplementary Data 13, and the Methods none.
DATA_RENUMBER = {
    13: 1,
    4: 2,
    3: 3,
    5: 4,
    6: 5,
    11: 6,
    1: 7,
    14: 8,
    8: 9,
    7: 10,
    9: 11,
    10: 12,
    12: 13,
    2: 14,
}
DATA_CITE = re.compile(r"Supplementary Data (\d+)((?:(?:, | and )\d+)*)(?![\d–])")


def renumber_data(text: str) -> str:
    """text with every Supplementary Data number of v9 replaced by its v10 number (a list such as
    "8 and 14" is renumbered item by item; a range such as "1–14" is left alone)."""

    def one(m: re.Match) -> str:
        rest = re.sub(r"\d+", lambda k: str(DATA_RENUMBER[int(k.group())]), m.group(2))
        return f"Supplementary Data {DATA_RENUMBER[int(m.group(1))]}{rest}"

    return DATA_CITE.sub(one, text)


def build_all(
    inp: Inputs | None = None,
) -> tuple[list[Table], pd.DataFrame, str, dict, Inputs]:
    inp = inp or Inputs()
    tables = [b(inp) for b in SI_BUILDERS]
    tables = [replace(t, caption=[renumber_data(c) for c in t.caption]) for t in tables]
    t6, note = main_table6(inp)
    inp.read["manuscript_v10/references.json"] = v8.sha256(REFS_MAIN)
    return tables, t6, note, references_si(), inp


def splice(text: str, blocks: dict[str, str]) -> str:
    for key, block in blocks.items():
        pat = re.compile(
            re.escape(f"<!-- si10:{key} begin") + r".*?" + re.escape(end_marker(key)), re.S
        )
        if len(pat.findall(text)) != 1:
            raise SystemExit(f"{SI.relative_to(ROOT)}: markers of {key} not found exactly once")
        text = pat.sub(lambda _m, b=block: b, text)
    return text


def csv_text(df: pd.DataFrame) -> str:
    return df.to_csv(index=False, lineterminator="\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--splice", action="store_true", help="write the tables into the v10 SI")
    ap.add_argument("--check", action="store_true", help="fail if any output is stale")
    args = ap.parse_args()
    tables, t6, note, refs, inp = build_all()
    blocks = {t.key: render(t) for t in tables}
    blocks["references"] = references_block(refs)
    refs_text = json.dumps(refs, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        text = SI.read_text()
        stale = []
        if splice(text, blocks) != text:
            stale.append(str(SI.relative_to(ROOT)))
        if not MAIN_T6.exists() or MAIN_T6.read_text() != csv_text(t6):
            stale.append(str(MAIN_T6.relative_to(ROOT)))
        if not MAIN_T6_SOURCES.exists() or MAIN_T6_SOURCES.read_text() != main_table6_sources(
            t6, note
        ):
            stale.append(str(MAIN_T6_SOURCES.relative_to(ROOT)))
        if not REFS_SI.exists() or REFS_SI.read_text() != refs_text:
            stale.append(str(REFS_SI.relative_to(ROOT)))
        check_citations(text)
        if stale:
            raise SystemExit("stale: " + ", ".join(stale))
        print(
            f"{len(tables)} SI tables, main Table 6 and {len(refs['references'])} references "
            "current"
        )
        return
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("table*.md"):
        old.unlink()
    written = []
    for key, block in blocks.items():
        p = OUT / f"{key}.md"
        p.write_text(block + "\n")
        written.append(str(p.relative_to(ROOT)))
    MAIN_T6.write_text(csv_text(t6))
    MAIN_T6_SOURCES.write_text(main_table6_sources(t6, note))
    REFS_SI.write_text(refs_text)
    written += [str(p.relative_to(ROOT)) for p in (MAIN_T6, MAIN_T6_SOURCES, REFS_SI)]
    if args.splice:
        text = splice(SI.read_text(), blocks)
        check_citations(text)
        SI.write_text(text)
    manifest = {
        "script": SCRIPT_REL,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "run": {
            "folder": RUN_REL,
            "label": inp.manifest["label"],
            "commit": inp.manifest["commit"],
            "created_at": inp.manifest["created_at"],
        },
        "inputs_sha256": dict(sorted(inp.read.items())),
        "written": written,
        "outputs_sha256": {str(p.relative_to(ROOT)): v8.sha256(p) for p in (MAIN_T6, REFS_SI)},
        "spliced_into": str(SI.relative_to(ROOT)) if args.splice else None,
        "rows": {t.key: len(t.df) for t in tables} | {"main_table6": len(t6)},
    }
    (OUT / "build_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        f"{len(tables)} SI tables ({', '.join(f'{t.key}: {len(t.df)} rows' for t in tables)}); "
        f"main Table 6: {len(t6)} rows; references: {len(refs['references'])}; "
        f"spliced: {'yes' if args.splice else 'no'}"
    )


if __name__ == "__main__":
    main()
