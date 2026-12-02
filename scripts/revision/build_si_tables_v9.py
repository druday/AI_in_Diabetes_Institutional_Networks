"""Build the Supplementary Tables of manuscript v9, main-text Table 6, and the SI references.

v9 follows the first author's review of the v8 Supplementary Information: the SI is ordered
figures, tables, notes; its tables are cut to what the main text and the reviewers need and is
not already in a main table, a figure or another SI table; the sensitivity table moves to the
main text as Table 6; and the SI's references are numbered in order of first citation and
carried with their Zotero items. v8 stays reproducible: this script imports the v8 builder
(scripts/revision/build_si_tables_v8.py, never changed here) for its inputs, checks and
formatting, and writes only under manuscript_v9/.

Outputs:

- manuscript_v9/tables_si/tableN.md (N = 1-7) and build_manifest.json: the Markdown block of
  each Supplementary Table between its "si9" markers, and the inputs read with their SHA-256;
- manuscript_v9/tables_main/table6_sensitivity.csv: main-text Table 6 (CSV conventions of
  tables_main/table1-5: one header row, formatted strings), with table6_sensitivity_sources.md
  beside it (the output file of each row, which only that file names by its protocol code);
- manuscript_v9/references_si.json: for each SI reference number, the Zotero item of
  manuscript_v9/references.json ({"uri", "itemData", "text"}), with the main-text number.

With --splice, the blocks between
    <!-- si9:tableN begin ... -->  and  <!-- si9:tableN end -->,   and
    <!-- si9:references begin ... --> and <!-- si9:references end -->
in manuscript_v9/supplementary_information.md are replaced by fresh ones; --check exits
non-zero when any of them, Table 6 or references_si.json differs from a fresh build, or when the
SI's citations are not numbered in order of first appearance.

Run with the project's Python:
    /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
        scripts/revision/build_si_tables_v9.py --splice
"""

import argparse
import importlib.util
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
V8_BUILDER = ROOT / "scripts" / "revision" / "build_si_tables_v8.py"
V9 = ROOT / "manuscript_v9"
OUT = V9 / "tables_si"
SI = V9 / "supplementary_information.md"
MAIN_T6 = V9 / "tables_main" / "table6_sensitivity.csv"
MAIN_T6_SOURCES = V9 / "tables_main" / "table6_sensitivity_sources.md"
REFS_MAIN = V9 / "references.json"
REFS_SI = V9 / "references_si.json"
SCRIPT_REL = "scripts/revision/build_si_tables_v9.py"
DASH = "–"


def _load_v8():
    spec = importlib.util.spec_from_file_location("build_si_tables_v8_for_v9", V8_BUILDER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


v8 = _load_v8()
v7 = v8.v7
n, dec, pcv, pci, rng, wl = v8.n, v8.dec, v8.pcv, v8.pci, v8.rng, v8.wl
Inputs, Table, frame = v8.Inputs, v8.Table, v8.frame
RUN_REL, PERIODS = v8.RUN_REL, v8.PERIODS


def begin_marker(key: str) -> str:
    return f"<!-- si9:{key} begin ({SCRIPT_REL}; do not edit by hand) -->"


def end_marker(key: str) -> str:
    return f"<!-- si9:{key} end -->"


def render(t: Table) -> str:
    out = [begin_marker(t.key), "", f"### Supplementary Table {t.number}. {t.title}", ""]
    out += [v8.md_table(t.df), ""]
    for para in t.caption:
        out += [para, ""]
    if t.sources:
        out += ["<!-- source: " + "; ".join(t.sources) + " -->", ""]
    out.append(end_marker(t.key))
    return "\n".join(out)


def keep_rows(df: pd.DataFrame, column: str, labels: list[str]) -> pd.DataFrame:
    """The rows of df whose column holds one of labels, in the order of labels."""
    out = []
    for lab in labels:
        r = df[df[column] == lab]
        if len(r) != 1:
            raise SystemExit(f"{lab!r} is not one row of the v8 table")
        out.append(r)
    return pd.concat(out).reset_index(drop=True)


# --------------------------------------------------------------------------------------------
# Supplementary Table 1. Cohort derivation (v8 Table 1 less the rows Note 1 and Fig. 1 hold)

T1_DROP = [
    "Cohort of the submitted analysis",
    "Added from the PMIDs fetched by PMID",
    "PubMed date not parsed by the submitted code; year read from the date text",
    "Retracted publications (kept and flagged)",
    "Publications without a labeling unit",
]


def table1_cohort(inp: Inputs) -> Table:
    t = v8.table1_cohort(inp)
    df = t.df[~t.df.Group.isin(T1_DROP)].reset_index(drop=True)
    if len(df) != len(t.df) - len(T1_DROP):
        raise SystemExit("table 1: a row to drop is missing from the v8 table")
    df.loc[df.Group == "All records", "Group"] = "All records in the cohort table"
    caption = [
        "The three retrieval groups overlap, so the unique PMIDs are fewer than their sum. The "
        "cohort table adds to the cohort of the earlier version of this analysis two records "
        "fetched by PMID and 51 records whose PubMed date the earlier code could not parse "
        "(Supplementary Note 1). The publication series serves annual counts, growth and "
        "geography counts; the network series serves every other analysis, and its 50 "
        "retracted publications are kept and flagged. Derivation in Supplementary Fig. 1; the "
        "reconciliation of every PMID is in Supplementary Data 10."
    ]
    rec = inp.ext_csv(f"{v8.COHORT_REL}/reconciliation.csv").set_index(["step", "group"])
    for (step, group), want in {
        ("cohort_table", "l1_addition"): 2,
        ("cohort_table", "unparsed_dp"): 51,
        ("network_series", "flag_retracted"): 50,
    }.items():
        if int(rec.loc[(step, group), "n_pmids"]) != want:
            raise SystemExit(f"table 1 caption: {group} is no longer {want}")
    return Table(1, "Cohort derivation and exclusions", df, caption, t.sources)


# --------------------------------------------------------------------------------------------
# Supplementary Table 2. Network measures not in main-text Tables 2 and 3

OBS, NULL, SM = v8.OBS, v8.NULL, v8.SM
T2_ROWS = [
    ("Partners per institution, mean", "mean_partners", (NULL, SM)),
    ("Institutions with no partner, %", "isolate_share", (NULL, SM)),
    ("Largest connected component, % of institutions", "lcc_share", (SM,)),
    ("Transitivity", "transitivity", (SM,)),
    ("Connected components", "n_components", (OBS, NULL, SM)),
    ("Components of two or more institutions", "n_components_multi", (OBS,)),
    (
        "Components of two or more institutions whose ties all come from one publication, %",
        "single_publication_component_share",
        (OBS,),
    ),
    ("Mean local clustering", "mean_local_clustering", (OBS, NULL)),
    (
        "Pairs of institutions linked on two or more publications, %",
        "repeat_edge_share",
        (OBS, NULL),
    ),
]
T2_KIND = {
    OBS: "observed",
    NULL: "null model mean (2.5th–97.5th percentile)",
    SM: "size-matched mean (2.5th–97.5th percentile)",
}


def table2_network(inp: Inputs) -> Table:
    nw = inp.csv("a3_network/network_by_window.csv")
    nl = inp.csv("a4_null/null_by_window.csv")
    ss = inp.csv("a2_structure/subsample_summary.csv")
    win = inp.csv("a2_structure/windows.csv")
    nw = nw[(nw.family == "period") & (nw.variant == "main")].set_index("window")
    nl = nl[(nl.family == "period") & (nl.variant == "main") & (nl.null_rows == "all")]
    ss = ss[(ss.family == "period") & (ss.variant == "main")]
    ms = win[(win.family == "period") & (win.variant == "main") & win.stratum.isna()]
    m = sorted({int(x) for x in ms["m"]})
    if len(m) != 1:
        raise SystemExit("size-matched m differs between periods")
    rows = []
    for label, metric, kinds in T2_ROWS:
        for kind in kinds:
            row = {"Measure": f"{label}, {T2_KIND[kind]}"}
            for w in PERIODS:
                if kind == OBS:
                    cell = v8.fmt_value(metric, nw.loc[w, metric])
                elif kind == NULL:
                    r = nl[(nl.window == w) & (nl.metric == metric)].iloc[0]
                    band = v8.fmt_band(metric, r["band_lo"], r["band_hi"])
                    mean = (
                        n(r["null_mean"])
                        if metric in v8.COUNT_METRICS
                        else v8.fmt_value(metric, r["null_mean"])
                    )
                    cell = f"{mean} ({band})"
                else:
                    r = ss[(ss.window == w) & (ss.metric == metric)].iloc[0]
                    cell = v8.with_band(metric, r["mean"], r["p2_5"], r["p97_5"])
                row[wl(w)] = cell
            rows.append(row)
    caption = [
        "Measures of the main network that main-text Tables 2 and 3 do not show; the observed "
        "values and null-model bands of partners, institutions with no partner, the largest "
        "connected component and transitivity are in Table 3, and size-matched institutions and "
        f"ties in Table 2. Null model: 1,000 randomizations per period that keep each "
        "publication's number of institutions and each institution's number of publications. "
        f"Size-matched: {n(m[0])} publications drawn without replacement from each period, "
        "1,000 draws; the percentiles describe each measure at a common size and are not "
        "confidence intervals. z-scores, empirical p values, chain diagnostics, a second null "
        "model on publications with two or more institutions, and the networks of single "
        "years, rolling windows and the sensitivity analyses are in the output files "
        "(Supplementary Data 14); methods in Supplementary Note 5."
    ]
    return Table(
        2,
        "Network measures by period: size-matched values, components and clustering",
        frame(rows),
        caption,
        [
            f"{RUN_REL}/a3_network/network_by_window.csv (family period, variant main); "
            "a4_null/null_by_window.csv (variant main, null_rows all); "
            "a2_structure/subsample_summary.csv (family period, variant main); "
            "a2_structure/windows.csv (m)"
        ],
    )


# --------------------------------------------------------------------------------------------
# Supplementary Table 3. Within and between institutions (v8 Table 3 less two columns)

T3_DROP = ["With both, % (95% CI)", "Tie weight between institutions, % (95% CI)"]


def table3_within_between(inp: Inputs) -> Table:
    t = v8.table3_within_between(inp)
    df = t.df.drop(columns=T3_DROP)
    st = inp.csv("a13_within_between/submitted_ties.csv")
    tr = inp.json("a13_within_between/within_between_trend.json")
    sub = st[(st.basis == "tie_instances") & (st.meeting_abstracts == "excluded")]
    sub = sub.assign(share=sub.share_within.astype(float)).set_index("period")
    lo, hi = sub.share.min(), sub.share.max()

    def orpy(key: str) -> str:
        x = tr[key]
        return f"{dec(x['odds_ratio_per_year'], 3)} ({rng(x['ci_low'], x['ci_high'], 3)})"

    caption = [
        "Eligible publications are network-series publications with two or more distinct "
        "labeling units. A within-institution pair is two units of one institution, a "
        "between-institution pair units of two institutions; each pair of a publication with "
        "n units weighs 1/(n − 1). Wilson 95% intervals for shares of publications; percentile "
        "bootstrap intervals over publications for the tie weight. Odds ratio per year, "
        f"2016–2025: a within-institution pair {orpy('has_within')}; a between-institution "
        f"pair {orpy('has_between')}. In the string network of the earlier version of this "
        f"analysis, {pcv(lo)}% to {pcv(hi)}% of the ties counted as between institutions "
        "joined two strings of one institution (meeting abstracts excluded). Publications "
        "with both kinds of pair, the tie weight between institutions, the funding categories, "
        "the sensitivity analyses and the institution × domain network are in the output files "
        "(Supplementary Data 14)."
    ]
    return Table(
        3,
        "Collaboration within and between institutions, by period",
        df,
        caption,
        t.sources,
    )


# --------------------------------------------------------------------------------------------
# Supplementary Table 4. Missing domain information

T4_TYPES = [
    "education",
    "healthcare",
    "company",
    "government",
    "facility",
    "nonprofit",
    "local ID",
    "not identifiable",
]


def table4_missing(inp: Inputs) -> Table:
    yr = inp.csv("domain_composition/missingness_by_year.csv").set_index("year")
    ct = inp.csv("domain_composition/missingness_by_country.csv")
    ty = inp.csv("domain_composition/missingness_by_institution_type.csv")
    names = inp.country_names()
    lead = inp.json("a9_geography/leading_countries.json")
    if list(lead["list"]) != v8.LEADING:
        raise SystemExit("leading countries differ from the expected order")
    col = "Unit not specified, %"
    rows = []
    for y, label in (("1988-2015", "1988–2015"), ("2016-2025", "2016–2025")):
        r = yr.loc[y]
        rows.append(
            {
                "Grouping": "All units",
                "Group": label,
                "Units": n(r["unique_units"]),
                col: pcv(r["share_v23_unique_units"]),
            }
        )
    ct = ct[ct.basis == "units"].set_index("group")
    for g in v8.LEADING + ["other countries"]:
        r = ct.loc[g]
        rows.append(
            {
                "Grouping": "Country, 2016–2025",
                "Group": names[g],
                "Units": n(r["n"]),
                col: pcv(r["share_v23"]),
            }
        )
    ty = ty[(ty.table == "primary_type") & (ty.basis == "units")].set_index("group")
    for g in T4_TYPES:
        r = ty.loc[g]
        rows.append(
            {
                "Grouping": "Institution type, 2016–2025",
                "Group": v8.TYPE_LABEL[g],
                "Units": n(r["n"]),
                col: pcv(r["share_v23"]),
            }
        )
    years = yr.loc[[str(y) for y in range(2016, 2026)]]
    shares = years["share_v23_unique_units"].astype(float)
    y_lo, y_hi = shares.idxmin(), shares.idxmax()
    allr = ty.loc["all"]
    unres = int(allr["n_unresolved"])
    if int(allr["n_unclassified"]) != 0:
        raise SystemExit("table 4: unclassified units; revise the caption")
    small = [g for g in ("archive", "other", "funder") if g in ty.index]
    small_n = ", ".join(f"{g} {n(ty.loc[g, 'n'])}" for g in small)
    caption = [
        "Units are distinct labeling units of network-series publications of 2016–2025 (or of "
        "1988–2015). Unit not specified "
        "(V23): the text names an organization but no department or field from which a domain "
        "could be read. By year, 2016–2025, the share ranged from "
        f"{pcv(shares[y_lo])}% ({y_lo}) to {pcv(shares[y_hi])}% ({y_hi}). Institution type is "
        "the primary type of the unit's ROR record; units with a local identifier or no "
        "identifiable institution have no ROR type. Besides these units, "
        f"{n(unres)} units of 2016–2025 were left unresolved by the adjudicator and none "
        f"unclassified. Smaller groups (ROR types {small_n} units; no country "
        f"{n(ct.loc['no country', 'n'])} units), shares by year with Wilson 95% intervals, "
        "shares by unit occurrence and publications with no domain unit are in the output files "
        "(Supplementary Data 14)."
    ]
    return Table(
        4,
        "Missing domain information by country and institution type",
        frame(rows),
        caption,
        [
            f"{RUN_REL}/domain_composition/missingness_by_year.csv (unique units); "
            "missingness_by_country.csv and missingness_by_institution_type.csv (basis units; "
            "primary_type); country names: a9_geography/who_region_map.csv; order: "
            "a9_geography/leading_countries.json"
        ],
    )


# --------------------------------------------------------------------------------------------
# Supplementary Table 5. Grant reporting by country


def table5_grants(inp: Inputs) -> Table:
    by_c = inp.csv("a10_funding/grant_reporting_by_country.csv")
    pooled = by_c[by_c.family == "pooled"].set_index("country_code")
    trend = inp.json("a10_funding/grant_reporting_trend.json")["publication"]
    names = inp.country_names()
    rows = []
    for code in v8.LEADING + ["other countries", "all"]:
        r = pooled.loc[code]
        rows.append(
            {
                "Country": "All publications" if code == "all" else names[code],
                "Publications, 2016–2025": n(r["n"]),
                "With a grant recorded, % (95% CI)": pci(r["share"], r["share_lo"], r["share_hi"]),
            }
        )
    nc = pooled.loc["no country"]
    caption = [
        "Publication series, 2016–2025; a publication counts for each of its countries. Any "
        "grant recorded, 2016–2025: odds ratio per year "
        f"{dec(trend['odds_ratio_per_year'], 3)} (95% CI "
        f"{rng(trend['ci_low'], trend['ci_high'], 3)}; percentile bootstrap over "
        "publications). The funding categories by year are in Supplementary Fig. 5a; grant "
        "reporting by year, by period for each country, and for the "
        f"{n(nc['n'])} publications with no resolved country are in the output files "
        "(Supplementary Data 14)."
    ]
    return Table(
        5,
        "Grant reporting by country",
        frame(rows),
        caption,
        [
            f"{RUN_REL}/a10_funding/grant_reporting_by_country.csv (family pooled); "
            "a10_funding/grant_reporting_trend.json"
        ],
    )


# --------------------------------------------------------------------------------------------
# Supplementary Table 6. Institution, country and funding labels (v8 Table 7, cut)


def table6_labels(inp: Inputs) -> Table:
    qr = inp.record_csv("quantified_results.csv")
    score = inp.score()
    inst = score["institution"]
    key = v7.reviewed_key(inst)
    so = inp.ext_csv(f"{v8.OPENALEX_REL}/strings_overall.csv")
    so = so[so.group == "all"].iloc[0]
    rows = []

    def add(label: str, measure: str, denom: object, cell: str) -> None:
        rows.append(
            {"Label": label, "Measure": measure, "Denominator": n(denom), "% (95% CI)": cell}
        )

    def add_qr(label: str, measure: str, qr_measure: str) -> None:
        nn, pct, ci = v8.qr_lookup(qr, qr_measure)
        add(label, measure, float(nn.replace(",", "")), f"{pct} ({ci})")

    def add_share(label: str, measure: str, d: dict) -> None:
        add(label, measure, d["n"], pci(d["share"], d["ci95"][0], d["ci95"][1]))

    inst_l, ctry, fund = "Institution", "Country", "Funding category"
    add_qr(
        inst_l,
        "Units matched to a ROR record by ROR's affiliation matcher",
        "First ROR round, all units: matched",
    )
    add_qr(inst_l, "All units: ROR institution", "All units: institution ID of kind ror")
    add_qr(
        inst_l, "All units: local institution identifier", "All units: institution ID of kind local"
    )
    add_qr(
        inst_l,
        "Publications with every unit assigned an institution",
        "Publications with every unit identified (ROR and local IDs)",
    )
    w = inst[key]["overall_weighted"]
    add(
        inst_l,
        "Check: assignments correct, weighted by each route's share of units",
        w["n"],
        pci(w["share"], w["ci95"][0], w["ci95"][1]),
    )
    for route, label in (
        ("first_round", "ROR's matcher"),
        ("offline_ror", "offline link to a ROR record"),
        ("local", "local identifier"),
    ):
        add_share(
            inst_l,
            f"Check: assignments correct, {label}",
            inst[key]["by_stratum"][route]["correct"],
        )
    for c, measure in (
        ("exact", "OpenAlex: the same ROR institutions for an affiliation string"),
        ("top_exact", "OpenAlex: the same, both rolled up to the top-level parent"),
    ):
        add(inst_l, measure, float(so["both"]), pci(so[c], so[f"{c}_ci_low"], so[f"{c}_ci_high"]))
    add_qr(ctry, "Units with a country", "Final country labels: units resolved")
    add_qr(
        ctry,
        "Network-series publications with a country, 2016–2025",
        "Network-series publications with a country, 2016-2025",
    )
    add_qr(
        ctry,
        "The same, with the parser of the earlier version on the same units",
        "Submitted parser on the same units: publications with a country, 2016-2025",
    )
    add_qr(
        ctry,
        "Units given a different country than by the earlier parser",
        "Against the submitted parser on the same units: changed",
    )
    add_qr(
        ctry,
        "Units that gained a country",
        "Against the submitted parser on the same units: gained",
    )
    add_share(ctry, "Check: country labels correct", score["country"]["opus"]["correct"])
    add_qr(fund, "Publications with a US federal grant", "Publication series: US federal")
    add_qr(
        fund,
        "Publications labeled US federal by the earlier rule that have no US federal grant",
        "Publications the submitted rule called US federal that are not US federal",
    )
    add_qr(
        fund,
        "Publications whose category changed from the earlier rule",
        "May cohort: publications whose funder category changes against the submitted rule",
    )
    add_share(fund, "Check: funding categories correct", score["funder"]["opus"]["correct"])
    counts = inst[key]["by_stratum"]["first_round"]["counts"]
    caption = [
        "Units are labeling units (cleaned affiliations), 61,610 in all. Institutions: ROR's "
        "affiliation matcher first; the units it left were read twice by an AI reader, linked "
        "offline to the archived ROR release where one record matched, and otherwise given "
        "local identifiers. Check: 100 assignments drawn from each route and read blind by an "
        "AI reader, with the first author's verdicts in place on the 50 he read; unsure counts "
        "as not correct. In the first ROR round, "
        f"{counts['wrong_level']} of the {100 - counts['correct']} errors were of level (for "
        "example, a hospital department matched to its university). OpenAlex: affiliation "
        "strings with a ROR institution on both sides. The earlier parser and funder rule are "
        "those of the earlier version of this analysis, re-run on the same units and grant "
        "entries; what was corrected is stated in Supplementary Note 4. The country and funding "
        "checks are 200 random items each, read by the AI reader. Other rows (the local "
        "route's agreement, ROR-only coverage, the first author's agreement with the AI "
        "reader) are in Supplementary Note 4."
    ]
    return Table(
        6,
        "Institution, country and funding labels: coverage, checks and corrections",
        frame(rows),
        caption,
        [
            f"{v8.RECORD_REL}/data/quantified_results.csv (institution, country and funder rows; "
            "from outputs_v2/l3_ror/all_overall.csv, outputs_v2/l3_local/assemble_manifest.json, "
            "report_coverage.csv, outputs_v2/l8_countries/final/manifest.json, "
            "coverage_by_year.csv, compare_submitted.csv, outputs_v2/l9_funders/"
            "category_counts.csv and coverage.json); outputs_v2/checks_v2_1/score/results.json "
            "(institution: reviewed verdicts in place, by_stratum, overall_weighted; "
            f"country.opus; funder.opus); {v8.OPENALEX_REL}/strings_overall.csv (group all)"
        ],
    )


# --------------------------------------------------------------------------------------------
# Supplementary Table 7. Domain labels (v8 Table 8, cut)

# v8 row label -> v9 row label
T7_KEEP = {
    "The two independent AI passes, all units": "The two independent AI passes, all units",
    "Reference set: rater A vs rater B, before discussion (rater B's first 117 units)": (
        "Reference set: rater A vs rater B, before discussion"
    ),
    "Reference set: rater A vs rater B, all units as rated, before settlement": (
        "Reference set: rater A vs rater B, all units, before settlement"
    ),
    "Final validation: AI vs rater A, random units": (
        "Final validation: AI vs rater A, random units"
    ),
    "Final validation: AI vs rater A, all units": "Final validation: AI vs rater A, all units",
    "Audit: rater A vs the adjudicated label": "Audit: rater A vs the adjudicated label",
    "Audit: rater A vs the first AI pass alone": "Audit: rater A vs the first AI pass alone",
}


def table7_domains(inp: Inputs) -> Table:
    t = v8.table8_domains(inp)
    df = t.df
    agree = keep_rows(df, "Comparison", list(T7_KEEP))
    agree["Comparison"] = agree["Comparison"].map(T7_KEEP)
    codes = inp.record_csv("final_validation_by_code.csv")
    below = codes[codes.recall.astype(float) < 1.0]
    labels = [f"Final validation, recall: {r.code} {r.domain}" for r in below.itertuples()]
    recall = keep_rows(df, "Comparison", labels)
    recall["Comparison"] = recall["Comparison"].str.replace(
        "Final validation, recall: ", "Recall: ", regex=False
    )
    out = pd.concat([agree, recall]).reset_index(drop=True)
    k_full = int((codes.recall.astype(float) == 1.0).sum())
    caption = [
        "Rater A is the first author and rater B a trained student rater. The reference set "
        "(254 units) was rated before the codebook revision (Supplementary Note 2); the final "
        "validation set (254 new units: 100 drawn at random and 154 drawn to fill rare domains) "
        "was labeled by rater A blind to the AI's labels. Audit: 200 adjudicated units drawn at "
        "random and labeled by rater A blind to every AI label. Recall: the share of rater A's "
        "final-validation units in a domain to which the AI gave the same code (units: rater "
        f"A's units in that domain); recall was 100% in the other {k_full} of the "
        f"{len(codes)} codes, and κ is not computed by domain ({DASH}). Wilson 95% intervals "
        "for agreement and recall; bootstrap intervals for κ. The rows left out here (agreement "
        "after the raters' discussion, the enriched units, the second pass alone, recall of "
        "every code, precision and design-weighted recall) are in Supplementary Note 3 and "
        "Supplementary Data 1."
    ]
    return Table(
        7,
        "Domain labels: agreement, validation and recall",
        frame(out.to_dict("records")),
        caption,
        t.sources,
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
# Main-text Table 6. Sensitivity analyses as rows, settings and results as columns

PRIMARY = {
    "Nodes": "Institutions",
    "Years": "2016–2025",
    "Records": "All",
    "Domains": "22 domains",
}
# (row label, v8 code or row, settings that differ from the primary analysis)
MAIN_T6_ROWS = [
    ("Primary analysis", "main", {}),
    ("ROR institutions only", "s06", {"Nodes": "ROR only"}),
    (
        "Institutions merged into their parent organization",
        "s03",
        {"Nodes": "Parent organizations"},
    ),
    ("2019–2025 only", "s01", {"Years": "2019–2025"}),
    (
        "Without the five records with 50 or more affiliations",
        "s02",
        {"Records": "Without ≥50 affiliations"},
    ),
    (
        "With the four meeting-abstract collections added back",
        "meeting_abstracts",
        {"Records": "With meeting abstracts"},
    ),
    ("Affiliation strings as nodes", "s07", {"Nodes": "Affiliation strings"}),
    ("Without units that name no department", "s04", {"Domains": "Without unit not specified"}),
    (
        "Such units at healthcare organizations counted as general medicine",
        "s05",
        {"Domains": "Unit not specified → general medicine"},
    ),
    ("13 broader labels (crosswalk)", "s08", {"Domains": "13 labels"}),
    ("Without retracted publications", "s11", {"Records": "Without retracted"}),
    ("Merged specialties", "s10", {"Domains": "Merged specialties"}),
    ("Eight analysis groups", "s09", {"Domains": "8 groups"}),
]
# the output of each row (named only in the sources file, never in the table)
MAIN_T6_OUTPUTS = {
    "main": "a3_network, a4_null (variant main); a6_size/trend.json",
    "s06": "variant s06_ror_only in a3_network, a4_null, a2_structure; "
    "a11_sensitivity/network_material_change.csv",
    "s03": "variant s03_parent in a3_network, a4_null, a2_structure; "
    "a11_sensitivity/network_material_change.csv",
    "s01": "family s01 in a3_network, a4_null, a2_structure; "
    "a11_sensitivity/s01_2019_2025/ and summary.csv",
    "s02": "variant s02 in a3_network, a4_null, a2_structure; "
    "a11_sensitivity/s02_large_records_excluded/ and summary.csv",
    "meeting_abstracts": "variant with_meeting_abstracts in a3_network and a4_null",
    "s07": "variant s07_strings in a3_network; a3_network/submitted_network_by_period.csv",
    "s04": "a11_sensitivity/s04_v23_and_unclassified_excluded/ and summary.csv",
    "s05": "a11_sensitivity/s05_healthcare_v23/ and summary_deferred.csv",
    "s08": "a11_sensitivity/s08_v1_crosswalk/ and summary_deferred.csv",
    "s11": "a11_sensitivity/s11_retracted_excluded/ and summary.csv",
    "s10": "a11_sensitivity/s10_merged_specialties/ and summary.csv",
    "s09": "a11_sensitivity/s09_eight_groups/ and summary.csv",
}
V8_LCC = "Largest connected component in the last window, % (null 2.5th–97.5th percentile)"
V8_BELOW = "Periods with the largest component below the null band"
V8_ABOVE = "Periods with transitivity above the null band"
V8_SM = (
    "Size-matched change in the largest-component share, first to last window, points "
    "(2.5th–97.5th percentile)"
)
V8_OR = "Odds ratio per year of spanning three or more domains (95% CI)"
V8_DIFF = "Standardized difference, last minus first year, points (95% CI)"
T6_LCC = "Largest connected component in 2025, %"
T6_POS = "Position against the null model"
T6_SM = (
    "Size-matched change in largest-component share, 2016–2019 to 2025, points "
    "(2.5th–97.5th percentile)"
)
T6_OR = "Interdisciplinarity, odds ratio per year (95% CI)"
T6_DIFF = "Standardized difference 2025 vs 2016, points (95% CI)"
EMPTY = {"not computed", "not applicable", DASH, ""}


def value_or_dash(v: str) -> str:
    return DASH if v in EMPTY else v


def ci_words(cell: str, unit: str = "") -> str:
    """'0.977 (0.960–0.997)' as '0.977, 95% CI 0.960–0.997' (unit after the estimate)."""
    est, ci = re.fullmatch(r"(\S+) \((.+)\)", cell).groups()
    return f"{est}{unit}, 95% CI {ci}"


def main_table6(inp: Inputs) -> tuple[pd.DataFrame, str]:
    """Main-text Table 6 and its caption note, read from the v8 sensitivity table so that the
    values are the same."""
    v8df = v8.table6_sensitivity(inp).df
    meeting = v8df.Analysis.str.startswith("With the meeting-abstract")
    units_only = v8df.Analysis == "Paper size only in the interdisciplinarity model"
    if meeting.sum() != 1 or units_only.sum() != 1:
        raise SystemExit("main Table 6: the v8 table's rows have changed")
    by = {r["Code"]: r for _, r in v8df[v8df.Code != "none"].iterrows()}
    by["meeting_abstracts"] = v8df[meeting].iloc[0]
    rows = []
    for label, code, settings in MAIN_T6_ROWS:
        r = by[code]
        lcc = r[V8_LCC]
        lcc = DASH if lcc in EMPTY else lcc.split(" (")[0]
        below, above = r[V8_BELOW], r[V8_ABOVE]
        if below in EMPTY or above in EMPTY:
            pos = DASH
        else:
            kb, nb = re.match(r"(\d+) of (\d+)", below).groups()
            ka, na = re.match(r"(\d+) of (\d+)", above).groups()
            unit = "window" if "windows" in below else "period"
            if kb == nb and ka == na:
                pos = f"Largest component below, transitivity above, every {unit}"
            else:
                pos = (
                    f"Largest component below in {kb} of {nb}, "
                    f"transitivity above in {ka} of {na} {unit}s"
                )
        rows.append(
            {
                "Analysis": label,
                **(PRIMARY | settings),
                T6_LCC: lcc,
                T6_POS: pos,
                T6_SM: value_or_dash(r[V8_SM]),
                T6_OR: value_or_dash(r[V8_OR]),
                T6_DIFF: value_or_dash(r[V8_DIFF]),
            }
        )
    df = frame(rows)
    if any(re.search(r"\bs(0[1-9]|1[0-2])\b", str(v)) for v in df.to_numpy().ravel()):
        raise SystemExit("main Table 6 holds an analysis code")
    u = v8df[units_only].iloc[0]
    note = (
        f"A dash ({DASH}) marks a value that was not computed for that analysis or does not "
        "apply. For 2019–2025 only, the size-matched change and the standardized difference "
        "compare 2019 with 2025, and the null-model positions are those of its five windows. "
        "The interdisciplinarity results of the sensitivity analyses come from the model "
        f"adjusted for paper size only (odds ratio {ci_words(u[V8_OR])}; difference "
        f"{ci_words(u[V8_DIFF], ' points')}); the primary analysis also adjusts for institution "
        "count. The meeting-abstract "
        "collections change only 2016–2019."
    )
    return df, note


def main_table6_sources(t6: pd.DataFrame, note: str) -> str:
    lines = [
        "# Main-text Table 6: sources",
        "",
        f"Written by `{SCRIPT_REL}` from the final run (`{RUN_REL}/`), through the v8 "
        "Supplementary Table 6 builder (`scripts/revision/build_si_tables_v8.py`, "
        "`table6_sensitivity`), so the values equal those of the v8 SI table.",
        "",
        "Suggested caption note (one line):",
        "",
        f"> {note}",
        "",
        "Each row's protocol code and output (the table itself names no code):",
        "",
        "| Row | Protocol code | Output under the final run |",
        "| --- | --- | --- |",
    ]
    for label, code, _ in MAIN_T6_ROWS:
        shown = "none" if code in ("main", "meeting_abstracts") else code
        lines.append(f"| {label} | {shown} | {MAIN_T6_OUTPUTS[code]} |")
    lines += [
        "",
        "<!-- source: "
        f"{RUN_REL}/a11_sensitivity/summary.csv and summary_deferred.csv (odds ratio: exp of "
        "the log odds and its bounds); a11_sensitivity/network_material_change.csv; "
        "a4_null/null_by_window.csv; a3_network/network_by_window.csv; "
        "a2_structure/subsample_differences.csv; a6_size/trend.json; "
        "a6_size_units_only/trend.json -->",
        "",
    ]
    if len(t6) != len(MAIN_T6_ROWS):
        raise SystemExit("main Table 6: row count")
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------
# References of the SI: numbered by first citation, carried with their Zotero items

# SI reference number -> main-text number in manuscript_v9/references.json, in order of first
# citation in the SI (figures, tables and notes, in that order of the document)
SI_REFERENCES = [
    ("ROR data release", 23),
    ("OpenAlex", 24),
    ("Korn and Graubard 1998", 25),
    ("NLM Technical Bulletin 2013", 15),
    ("Perianes-Rodriguez, Waltman and van Eck 2016", 26),
    ("Strona et al. 2014", 27),
    ("Wilson 1927", 28),
    ("Cohen 1960", 29),
    ("Gwet 2008", 30),
    ("Flanagin, Perlis and Bibbins-Domingo 2026 (AI in medical publication)", 34),
]
# a citation is one or more numbers of one or two digits in parentheses: "(4)", "(7,8)", "(4–6)";
# counts and years in parentheses ("(279)", "(2019–2025)", "(2,287)") do not match
CITATION = re.compile(r"\((\d{1,2}(?:\s*[,–]\s*\d{1,2})*)\)")


def visible(text: str) -> str:
    """The SI as read: without HTML comments, the tables, the code spans, the quoted query,
    and the References section."""
    t = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    t = t.split("## References")[0]
    t = "\n".join(
        line for line in t.splitlines() if not line.startswith("|") and not line.startswith(">")
    )
    return re.sub(r"`[^`]*`", "", t)


def citation_numbers(text: str) -> list[int]:
    """Every number cited, in reading order (ranges expanded)."""
    out = []
    for m in CITATION.finditer(visible(text)):
        for part in re.split(r"\s*,\s*", m.group(1)):
            if "–" in part:
                a, b = (int(x) for x in part.split("–"))
                out += list(range(a, b + 1))
            else:
                out.append(int(part))
    return out


def check_citations(text: str) -> None:
    cited = citation_numbers(text)
    first = list(dict.fromkeys(cited))
    want = list(range(1, len(SI_REFERENCES) + 1))
    if first != want:
        raise SystemExit(f"SI citations by first appearance are {first}, not {want}")
    if "[ref:" in text:
        raise SystemExit("the SI still holds a [ref: ...] tag")


def references_si() -> dict:
    main = json.loads(REFS_MAIN.read_text())
    refs = {}
    for i, (label, num) in enumerate(SI_REFERENCES, start=1):
        item = main["references"][str(num)]
        if not item.get("uri") or not item.get("itemData") or not item.get("text"):
            raise SystemExit(f"references.json item {num} lacks uri, itemData or text")
        refs[str(i)] = {
            "uri": item["uri"],
            "itemData": item["itemData"],
            "text": item["text"],
            "main_text_number": num,
            "label": label,
        }
    return {
        "style": main.get("style"),
        "user_library": main.get("user_library"),
        "source": "manuscript_v9/references.json (numbers of the main text)",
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


def build_all(
    inp: Inputs | None = None,
) -> tuple[list[Table], pd.DataFrame, str, dict, Inputs]:
    inp = inp or Inputs()
    tables = [b(inp) for b in SI_BUILDERS]
    t6, note = main_table6(inp)
    inp.read["manuscript_v9/references.json"] = v8.sha256(REFS_MAIN)
    return tables, t6, note, references_si(), inp


def splice(text: str, blocks: dict[str, str]) -> str:
    for key, block in blocks.items():
        pat = re.compile(
            re.escape(f"<!-- si9:{key} begin") + r".*?" + re.escape(end_marker(key)), re.S
        )
        if len(pat.findall(text)) != 1:
            raise SystemExit(f"{SI.relative_to(ROOT)}: markers of {key} not found exactly once")
        text = pat.sub(lambda _m, b=block: b, text)
    return text


def csv_text(df: pd.DataFrame) -> str:
    return df.to_csv(index=False, lineterminator="\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--splice", action="store_true", help="write the tables into the v9 SI")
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
