"""Build the eight Supplementary Tables of manuscript v8 from the saved outputs.

Every number in the tables this script writes is read from a write-once output file; none is
typed by hand. The inputs are

- the final analysis run, outputs_v2/analysis_v2_1/institutions_validated/ (each file checked
  against the SHA-256 that the run's MANIFEST.json records), with the corresponding-author check
  beside it (outputs_v2/analysis_v2_1/s12_corresponding_author_openalex/, checked against its own
  manifest, which must name the run's MANIFEST.json), and the analysis protocol
  config/analysis_v2_1.yaml for the definitions of two sensitivity analyses;
- the label outputs: the cohort reconciliation (outputs_v2/l1_cohort/), the revision record's
  data folder (outputs_v2/l7_gold/record_v4/data/, each file checked against the record's
  MANIFEST.txt), the write-once score of the checks (outputs_v2/checks_v2_1/score/results.json,
  checked against the SHA-256 the run recorded for it), the OpenAlex cross-check
  (outputs_v2/l3_openalex/compare_final/), and the agreement files of the labeling
  (outputs_v2/v2_1/l5_full/metrics.json, outputs_v2/l7_gold/rater_agreement.json,
  outputs_v2/l7_final/validation/result.json, outputs_v2/l6_audit/score/results.json).

The formatting helpers and the run-file loader are imported from the v7 table builder
(manuscript_v7/tables/build_si_tables.py), which this script reads and never changes, so that a
value shown in both versions is formatted the same way.

Each table has one header row and one value per cell. A cell that has no value says so in words
("not computed", "not applicable") or, in Supplementary Table 8, with an en dash that the caption
defines; no cell is empty.

Outputs (under manuscript_v8/tables_si/, git-ignored like the rest of manuscript_v8/):

- tableN.md: the Markdown block of each Supplementary Table, between its markers;
- build_manifest.json: the inputs read, with their SHA-256, and the files written.

With --splice, the text between the markers
    <!-- si8:tableN begin ... -->   and   <!-- si8:tableN end -->
in manuscript_v8/supplementary_information.md is replaced by the block of that table; with
--check, the script exits non-zero when any block in that file differs from a fresh build.

Run with the project's Python:
    /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
        scripts/revision/build_si_tables_v8.py --splice
"""

import argparse
import importlib.util
import json
import math
import re
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
V7_BUILDER = ROOT / "manuscript_v7" / "tables" / "build_si_tables.py"
OUT = ROOT / "manuscript_v8" / "tables_si"
SI = ROOT / "manuscript_v8" / "supplementary_information.md"
SCRIPT_REL = "scripts/revision/build_si_tables_v8.py"


def _load_v7():
    spec = importlib.util.spec_from_file_location("build_si_tables_v7_for_v8", V7_BUILDER)
    mod = importlib.util.module_from_spec(spec)
    # the v7 module defines dataclasses, which look their module up in sys.modules
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


v7 = _load_v7()
n, dec, sgn, pcv, pci, rng, vci, wl = v7.n, v7.dec, v7.sgn, v7.pcv, v7.pci, v7.rng, v7.vci, v7.wl
isna, position, sha256, md_table = v7.isna, v7.position, v7.sha256, v7.md_table
EN, MINUS = v7.EN, v7.MINUS
RUN_REL = v7.RUN_REL
S12_REL = v7.S12_REL
CONFIG_REL = "config/analysis_v2_1.yaml"
COHORT_REL = "outputs_v2/l1_cohort"
RECORD_REL = "outputs_v2/l7_gold/record_v4"
OPENALEX_REL = "outputs_v2/l3_openalex/compare_final"
L5_FULL_REL = "outputs_v2/v2_1/l5_full/metrics.json"
RATERS_REL = "outputs_v2/l7_gold/rater_agreement.json"
FINAL_REL = "outputs_v2/l7_final/validation/result.json"
AUDIT_REL = "outputs_v2/l6_audit/score/results.json"

PERIODS = v7.PERIODS  # 2016-2019, 2020-2021, 2022-2023, 2024-2024, 2025-2025
NOT_COMPUTED = "not computed"
NOT_APPLICABLE = "not applicable"
NUMBER_WORDS = {
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
    12: "twelve",
    13: "thirteen",
    22: "22",
}


def words(k: int) -> str:
    return NUMBER_WORDS.get(int(k), n(k))


# --------------------------------------------------------------------------------------------
# Inputs


class Inputs(v7.Inputs):
    """The run files (checked against the run manifest, as in v7) and the label outputs."""

    def __init__(self) -> None:
        super().__init__()
        self._record_sums: dict[str, str] | None = None

    def file(self, rel: str) -> Path:
        """A file outside the run folder; its SHA-256 is recorded in the build manifest."""
        p = ROOT / rel
        self.read[rel] = sha256(p)
        return p

    def ext_json(self, rel: str) -> dict:
        return json.loads(self.file(rel).read_text())

    def ext_csv(self, rel: str) -> pd.DataFrame:
        return pd.read_csv(self.file(rel), dtype=str, keep_default_na=False)

    def record_csv(self, name: str) -> pd.DataFrame:
        """A file of the revision record's data folder, checked against its MANIFEST.txt."""
        if self._record_sums is None:
            man = ROOT / RECORD_REL / "MANIFEST.txt"
            self.read[f"{RECORD_REL}/MANIFEST.txt"] = sha256(man)
            self._record_sums = {}
            for line in man.read_text().splitlines():
                if line.strip():
                    digest, rel = line.split(maxsplit=1)
                    self._record_sums[rel.strip()] = digest
        rel = f"data/{name}"
        p = ROOT / RECORD_REL / rel
        digest = sha256(p)
        if self._record_sums.get(rel) != digest:
            raise SystemExit(f"{RECORD_REL}/{rel}: SHA-256 differs from the record's MANIFEST.txt")
        self.read[f"{RECORD_REL}/{rel}"] = digest
        return pd.read_csv(p, dtype=str, keep_default_na=False)

    def config(self) -> dict:
        return yaml.safe_load(self.file(CONFIG_REL).read_text())


# --------------------------------------------------------------------------------------------
# Tables and their Markdown


@dataclass
class Table:
    number: int
    title: str
    df: pd.DataFrame
    caption: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"table{self.number}"


def begin_marker(key: str) -> str:
    return f"<!-- si8:{key} begin ({SCRIPT_REL}; do not edit by hand) -->"


def end_marker(key: str) -> str:
    return f"<!-- si8:{key} end -->"


def render(t: Table) -> str:
    out = [begin_marker(t.key), "", f"### Supplementary Table {t.number}. {t.title}", ""]
    out += [md_table(t.df), ""]
    for para in t.caption:
        out += [para, ""]
    if t.sources:
        out += ["<!-- source: " + "; ".join(t.sources) + " -->", ""]
    out.append(end_marker(t.key))
    return "\n".join(out)


def frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    for c in df.columns:
        bad = df[c].map(lambda v: isna(v) or str(v).strip() == "")
        if bad.any():
            raise SystemExit(f"empty cell in column {c!r}: rows {list(df.index[bad])}")
    return df


# --------------------------------------------------------------------------------------------
# Supplementary Table 1. Cohort derivation and exclusions

COHORT_ROWS = [
    # (step, group, stage label, row label)
    (
        "retrieval",
        "may2026_dp_1972-01-01_2022-01-01",
        "Retrieved",
        "PubMed search, publication dates 1972-01-01 to 2022-01-01 "
        "(`may2026_dp_1972-01-01_2022-01-01`)",
    ),
    (
        "retrieval",
        "may2026_dp_2022-01-02_2025-12-31",
        "Retrieved",
        "PubMed search, publication dates 2022-01-02 to 2025-12-31 "
        "(`may2026_dp_2022-01-02_2025-12-31`)",
    ),
    (
        "retrieval",
        "nov2026_l1_missing_pmids",
        "Retrieved",
        "PMIDs the second search listed but did not return, fetched by PMID (November 2026)",
    ),
    ("retrieval", "all_unique_pmids", "Retrieved", "Unique PMIDs"),
    ("not_in_cohort", "dated_after_2025", "Not in the cohort", "Dated after 2025"),
    ("not_in_cohort", "dated_before_1988", "Not in the cohort", "Dated before 1988"),
    ("not_in_cohort", "failed_screening", "Not in the cohort", "Failed the AI and diabetes screen"),
    ("not_in_cohort", "no_affiliation", "Not in the cohort", "No affiliation"),
    ("cohort_table", "may2026_cohort", "Cohort table", "Cohort of the submitted analysis"),
    ("cohort_table", "l1_addition", "Cohort table", "Added from the PMIDs fetched by PMID"),
    (
        "cohort_table",
        "unparsed_dp",
        "Cohort table",
        "PubMed date not parsed by the submitted code; year read from the date text",
    ),
    ("cohort_table", "all", "Cohort table", "All records"),
    ("series", "erratum_excluded_everywhere", "Excluded from both series", "Errata"),
    (
        "series",
        "retraction_notice_excluded_everywhere",
        "Excluded from both series",
        "Retraction notices",
    ),
    (
        "series",
        "preprint_duplicate_excluded_everywhere",
        "Excluded from both series",
        "Preprints whose published version is in the cohort",
    ),
    (
        "series",
        "doi_duplicate_excluded_everywhere",
        "Excluded from both series",
        "Second record of a DOI duplicate",
    ),
    (
        "series",
        "meeting_abstract_publication_series_only",
        "Publication series only",
        "Meeting-abstract collections",
    ),
    (
        "series",
        "preprint_without_published_version_publication_series_only",
        "Publication series only",
        "Preprints without a published version in the cohort",
    ),
    (
        "series",
        "unparsed_dp_publication_series_only",
        "Publication series only",
        "Records with an unparsed PubMed date",
    ),
    ("publication_series", "all", "Publication series", "All publications"),
    ("network_series", "all", "Network series", "All publications"),
    (
        "network_series",
        "flag_retracted",
        "Network series",
        "Retracted publications (kept and flagged)",
    ),
    ("network_series", "without_units", "Network series", "Publications without a labeling unit"),
]


def table1_cohort(inp: Inputs) -> Table:
    rec = inp.ext_csv(f"{COHORT_REL}/reconciliation.csv")
    inp.file(f"{COHORT_REL}/manifest.json")
    val = {(r.step, r.group): int(r.n_pmids) for r in rec.itertuples()}
    v = lambda s, g: val[(s, g)]  # noqa: E731
    # the table must add up, step by step
    if v("cohort_table", "may2026_cohort") + v("cohort_table", "l1_addition") + v(
        "cohort_table", "unparsed_dp"
    ) != v("cohort_table", "all"):
        raise SystemExit("cohort table: origins do not add up")
    excluded = sum(
        v("series", g)
        for g in (
            "erratum_excluded_everywhere",
            "retraction_notice_excluded_everywhere",
            "preprint_duplicate_excluded_everywhere",
            "doi_duplicate_excluded_everywhere",
        )
    )
    if v("cohort_table", "all") - excluded != v("publication_series", "all"):
        raise SystemExit("cohort table: the publication series does not add up")
    pub_only = sum(
        v("series", g)
        for g in (
            "meeting_abstract_publication_series_only",
            "preprint_without_published_version_publication_series_only",
            "unparsed_dp_publication_series_only",
        )
    )
    if v("publication_series", "all") - pub_only != v("network_series", "all"):
        raise SystemExit("cohort table: the network series does not add up")
    rows = [
        {"Stage": stage, "Group": label, "PMIDs": n(v(step, group))}
        for step, group, stage, label in COHORT_ROWS
    ]
    caption = [
        "The three retrieval groups overlap, so the unique PMIDs are fewer than their sum. The "
        "publication series serves annual counts, growth and geography counts; the network "
        "series serves every other analysis. Rules in Supplementary Note 1; derivation in "
        "Supplementary Fig. 1; the reconciliation of every PMID is in Supplementary Data 10."
    ]
    return Table(
        1,
        "Cohort derivation and exclusions",
        frame(rows),
        caption,
        [f"{COHORT_REL}/reconciliation.csv (every row; checked to add up)"],
    )


# --------------------------------------------------------------------------------------------
# Supplementary Table 2. Network measures by period

COUNT_METRICS = {"n_components", "n_components_multi", "n_institutions", "n_edges"}
SHARE_METRICS = {
    "lcc_share",
    "lcc_share_connected",
    "isolate_share",
    "repeat_edge_share",
    "single_publication_component_share",
}


def fmt_value(metric: str, v: object) -> str:
    if metric in SHARE_METRICS:
        return pcv(v)
    if metric in COUNT_METRICS or metric in {"n_rows", "n_rows_k2plus", "median_partners"}:
        return n(v)
    if metric == "mean_partners":
        return dec(v, 2)
    return dec(v, 3)


def fmt_band(metric: str, lo: object, hi: object) -> str:
    if metric in SHARE_METRICS:
        return rng(lo, hi, 1, 100)
    if metric in COUNT_METRICS:
        return rng(lo, hi, 0)
    if metric == "mean_partners":
        return rng(lo, hi, 2)
    return rng(lo, hi, 3)


def with_band(metric: str, v: object, lo: object, hi: object) -> str:
    return f"{fmt_value(metric, v)} ({fmt_band(metric, lo, hi)})"


OBS, NULL, NULL_K2, SM = "observed", "null model", "null, multi", "size-matched"
NET_ROWS = [
    # (label, metric, kinds)
    ("Publications with an identified institution", "n_rows", (OBS,)),
    ("Publications with two or more institutions", "n_rows_k2plus", (OBS,)),
    ("Institutions", "n_institutions", (OBS, SM)),
    ("Ties (pairs of collaborating institutions)", "n_edges", (OBS, SM)),
    ("Partners per institution, mean", "mean_partners", (OBS, NULL, SM)),
    ("Partners per institution, median", "median_partners", (OBS,)),
    ("Institutions with no partner, %", "isolate_share", (OBS, NULL, SM)),
    ("Connected components", "n_components", (OBS, NULL, SM)),
    ("Components of two or more institutions", "n_components_multi", (OBS, NULL, SM)),
    (
        "Components of two or more institutions whose ties all come from one publication, %",
        "single_publication_component_share",
        (OBS, SM),
    ),
    ("Largest connected component, % of all institutions", "lcc_share", (OBS, NULL, SM, NULL_K2)),
    (
        "Largest connected component, % of institutions with a partner",
        "lcc_share_connected",
        (OBS, NULL, SM),
    ),
    ("Transitivity", "transitivity", (OBS, NULL, SM, NULL_K2)),
    ("Mean local clustering", "mean_local_clustering", (OBS, NULL, SM)),
    (
        "Pairs of institutions linked on two or more publications, %",
        "repeat_edge_share",
        (OBS, NULL, SM),
    ),
]
KIND_LABEL = {
    OBS: "observed",
    NULL: "null model mean (2.5th–97.5th percentile)",
    SM: "size-matched mean (2.5th–97.5th percentile)",
    NULL_K2: "second null model mean (2.5th–97.5th percentile)",
}


def table2_network(inp: Inputs) -> Table:
    nw = inp.csv("a3_network/network_by_window.csv")
    nl = inp.csv("a4_null/null_by_window.csv")
    ss = inp.csv("a2_structure/subsample_summary.csv")
    win = inp.csv("a2_structure/windows.csv")
    nw = nw[(nw.family == "period") & (nw.variant == "main")].set_index("window")
    nl = nl[(nl.family == "period") & (nl.variant == "main")]
    ss = ss[(ss.family == "period") & (ss.variant == "main")]
    ms = win[(win.family == "period") & (win.variant == "main") & win.stratum.isna()]
    m = sorted({int(x) for x in ms["m"]})
    if len(m) != 1:
        raise SystemExit("size-matched m differs between periods")
    rows = []
    for label, metric, kinds in NET_ROWS:
        for kind in kinds:
            row = {"Measure": f"{label}, {KIND_LABEL[kind]}" if len(kinds) > 1 else label}
            for w in PERIODS:
                if kind == OBS:
                    cell = fmt_value(metric, nw.loc[w, metric])
                elif kind in (NULL, NULL_K2):
                    which = "all" if kind == NULL else "k2plus"
                    r = nl[(nl.window == w) & (nl.null_rows == which) & (nl.metric == metric)]
                    r = r.iloc[0]
                    if metric in COUNT_METRICS:
                        band = fmt_band(metric, r["band_lo"], r["band_hi"])
                        cell = f"{n(r['null_mean'])} ({band})"
                    else:
                        cell = with_band(metric, r["null_mean"], r["band_lo"], r["band_hi"])
                else:
                    r = ss[(ss.window == w) & (ss.metric == metric)].iloc[0]
                    cell = with_band(metric, r["mean"], r["p2_5"], r["p97_5"])
                row[wl(w)] = cell
            rows.append(row)
    caption = [
        "Main network: institutions as nodes, fractionally counted ties, network-series "
        "publications with an identified institution. Null model: 1,000 curveball "
        "randomizations of each period's publication × institution matrix, keeping each "
        "publication's number of institutions and each institution's number of publications; "
        "the second null model randomizes only publications with two or more institutions and "
        f"keeps institutions that only publish alone as isolates. Size-matched: {n(m[0])} "
        "publications drawn without replacement from each period, 1,000 draws; the percentiles "
        "describe each measure at a common size and are not confidence intervals. Transitivity "
        "is that of the binary network. Single-year and rolling-window networks, the null "
        "model's z-scores and empirical p values, the chain diagnostics and the network of each "
        "sensitivity analysis are in the output files (Supplementary Data 14); methods in "
        "Supplementary Note 5."
    ]
    return Table(
        2,
        "Network measures by period: observed, null model and size-matched values (main network)",
        frame(rows),
        caption,
        [
            f"{RUN_REL}/a3_network/network_by_window.csv (family period, variant main); "
            "a4_null/null_by_window.csv (variant main; null_rows all and k2plus); "
            "a2_structure/subsample_summary.csv (family period, variant main); "
            "a2_structure/windows.csv (m)"
        ],
    )


# --------------------------------------------------------------------------------------------
# Supplementary Table 3. Collaboration within and between institutions


def table3_within_between(inp: Inputs) -> Table:
    pw = inp.csv("a13_within_between/pairs_by_window.csv")
    pw = pw[(pw.variant == "main") & (pw.group_kind == "all")]
    st = inp.csv("a13_within_between/submitted_ties.csv")
    tr = inp.json("a13_within_between/within_between_trend.json")
    rows = []
    for fam, w in [("period", p) for p in PERIODS] + [("pooled", "2016-2025")]:
        r = pw[(pw.family == fam) & (pw.window == w)]
        if len(r) != 1:
            raise SystemExit(f"pairs_by_window: {fam} {w} is not one row")
        r = r.iloc[0]

        def share(col: str, r=r) -> str:
            return pci(r[col], r[f"{col}_lo"], r[f"{col}_hi"])

        def weight(col: str, r=r) -> str:
            return pci(r[col], r[f"{col}_boot_lo"], r[f"{col}_boot_hi"])

        rows.append(
            {
                "Window": wl(w),
                "Eligible publications": n(r["n_eligible"]),
                "With a within-institution pair, % (95% CI)": share("share_with_within"),
                "With a between-institution pair, % (95% CI)": share("share_with_between"),
                "With both, % (95% CI)": share("share_with_both"),
                "With a within-institution pair of two domains, % (95% CI)": share(
                    "share_with_within_cross_domain"
                ),
                "Tie weight within institutions, % (95% CI)": weight("weight_share_within"),
                "Tie weight between institutions, % (95% CI)": weight("weight_share_between"),
            }
        )
    sub = st[(st.basis == "tie_instances") & (st.meeting_abstracts == "excluded")]
    sub = sub.assign(share=sub.share_within.astype(float)).set_index("period")
    lo, hi = sub.share.min(), sub.share.max()
    p_lo, p_hi = sub.share.idxmin(), sub.share.idxmax()

    def orpy(key: str) -> str:
        t = tr[key]
        return f"{dec(t['odds_ratio_per_year'], 3)} ({rng(t['ci_low'], t['ci_high'], 3)})"

    caption = [
        "Eligible publications are network-series publications with two or more distinct "
        "labeling units. A within-institution pair is two units of one institution, a "
        "between-institution pair units of two institutions; each pair of a publication with "
        "n units weighs 1/(n − 1), and pairs with a unit of no identified institution make up "
        "the rest of the tie weight. Wilson 95% intervals for shares of publications; percentile "
        "bootstrap intervals over publications (1,000 resamples) for tie-weight shares. Odds "
        "ratio per year, 2016–2025: a within-institution pair "
        f"{orpy('has_within')}; a between-institution pair {orpy('has_between')}; both "
        f"{orpy('has_both')}. Placed under the harmonized institutions, {pcv(lo)}% "
        f"({wl(p_lo)}) to {pcv(hi)}% ({wl(p_hi)}) of the ties of the submitted string network "
        "joined two strings of one institution (meeting abstracts excluded). By funding "
        "category, for the sensitivity analyses and for the institution × domain network, see "
        "the output files (Supplementary Data 14)."
    ]
    return Table(
        3,
        "Collaboration within and between institutions, by period",
        frame(rows),
        caption,
        [
            f"{RUN_REL}/a13_within_between/pairs_by_window.csv (variant main, group all); "
            "a13_within_between/within_between_trend.json; a13_within_between/submitted_ties.csv "
            "(basis tie_instances, meeting abstracts excluded)"
        ],
    )


# --------------------------------------------------------------------------------------------
# Supplementary Table 4. Missing domain information

TYPE_LABEL = {
    "education": "Education",
    "healthcare": "Healthcare",
    "company": "Company",
    "government": "Government",
    "facility": "Facility",
    "nonprofit": "Nonprofit",
    "archive": "Archive",
    "other": "Other",
    "funder": "Funder",
    "local ID": "Local identifier (no ROR record)",
    "not identifiable": "No identifiable institution",
}
LEADING = ["US", "CN", "GB", "IN", "AU", "DE", "IT", "CA", "ES", "KR"]


def table4_missing(inp: Inputs) -> Table:
    yr = inp.csv("domain_composition/missingness_by_year.csv").set_index("year")
    ct = inp.csv("domain_composition/missingness_by_country.csv")
    ty = inp.csv("domain_composition/missingness_by_institution_type.csv")
    names = inp.country_names()
    lead = inp.json("a9_geography/leading_countries.json")
    if list(lead["list"]) != LEADING:
        raise SystemExit("leading countries differ from the expected order")
    rows = []
    for y in [str(y) for y in range(2016, 2026)] + ["1988-2015", "2016-2025"]:
        r = yr.loc[y]
        rows.append(
            {
                "Grouping": "Year",
                "Group": wl(y) if "-" in y else y,
                "Units": n(r["unique_units"]),
                "Unit not specified, %": pcv(r["share_v23_unique_units"]),
                "Unresolved, %": dec(100 * float(r["share_procedural_unique_units"]), 2),
            }
        )
    ct = ct[ct.basis == "units"].set_index("group")
    for g in LEADING + ["other countries", "no country"]:
        r = ct.loc[g]
        rows.append(
            {
                "Grouping": "Country, 2016–2025",
                "Group": names[g],
                "Units": n(r["n"]),
                "Unit not specified, %": pcv(r["share_v23"]),
                "Unresolved, %": dec(100 * float(r["share_unresolved"]), 2),
            }
        )
        if int(r["n_unclassified"]) != 0:
            raise SystemExit(f"{g}: unclassified units; the table shows unresolved only")
    ty = ty[(ty.table == "primary_type") & (ty.basis == "units")].set_index("group")
    for g, label in TYPE_LABEL.items():
        r = ty.loc[g]
        rows.append(
            {
                "Grouping": "Institution type, 2016–2025",
                "Group": label,
                "Units": n(r["n"]),
                "Unit not specified, %": pcv(r["share_v23"]),
                "Unresolved, %": dec(100 * float(r["share_unresolved"]), 2),
            }
        )
        if int(r["n_unclassified"]) != 0:
            raise SystemExit(f"{g}: unclassified units; the table shows unresolved only")
    if int(ty.loc["no type recorded", "n"]) != 0:
        raise SystemExit("units with a ROR record but no type: the table leaves that row out")
    allr = ty.loc["all"]
    caption = [
        "Units are distinct labeling units of the publications of each year, or of 2016–2025 "
        "for countries and institution types. Unit not specified (V23): the text names no "
        "organization or field from which a domain could be read. Unresolved: units the "
        "adjudicator could not resolve, kept as such (no unit was left unclassified). "
        "Institution type is the primary type of the unit's ROR record; units with a local "
        "identifier or no identifiable institution have no ROR type. Of the "
        f"{n(allr['n'])} units of 2016–2025, {pcv(allr['share_v23'])}% were unit not "
        "specified. Wilson 95% intervals for countries and institution types, shares by unit "
        "occurrence and the share of publications with no domain unit by year are in the output "
        "files (Supplementary Data 14)."
    ]
    return Table(
        4,
        "Missing domain information by year, country and institution type",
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
# Supplementary Table 5. Grant reporting by year and country


def table5_grants(inp: Inputs) -> Table:
    by_year = inp.csv("a10_funding/grant_reporting_by_year.csv")
    by_year = by_year[by_year.series == "publication"].set_index("year")
    strata = inp.csv("a10_funding/strata_by_year.csv")
    strata = strata[(strata.series == "publication") & (strata.level == "category")]
    by_c = inp.csv("a10_funding/grant_reporting_by_country.csv")
    pooled = by_c[by_c.family == "pooled"].set_index("country_code")
    trend = inp.json("a10_funding/grant_reporting_trend.json")["publication"]
    names = inp.country_names()
    rows = []
    for y in [str(y) for y in range(2016, 2026)]:
        r = by_year.loc[y]
        s = strata[strata.year == y].set_index("stratum")
        rows.append(
            {
                "Grouping": "Year",
                "Group": y,
                "Publications": n(r["n"]),
                "With a grant recorded, % (95% CI)": pci(r["share"], r["share_lo"], r["share_hi"]),
                "US federal grant, % (95% CI)": pci(
                    s.loc["US federal", "share"],
                    s.loc["US federal", "share_lo"],
                    s.loc["US federal", "share_hi"],
                ),
            }
        )
        if int(s.loc["US federal", "n_series"]) != int(r["n"]):
            raise SystemExit(f"{y}: funding categories and grant reporting count differently")
    for code in LEADING + ["other countries", "no country", "all"]:
        r = pooled.loc[code]
        rows.append(
            {
                "Grouping": "Country, 2016–2025",
                "Group": "All publications" if code == "all" else names[code],
                "Publications": n(r["n"]),
                "With a grant recorded, % (95% CI)": pci(r["share"], r["share_lo"], r["share_hi"]),
                "US federal grant, % (95% CI)": "–",
            }
        )
    caption = [
        "Publication series. A publication counts for each of its countries. US federal: at "
        "least one grant entry of a US federal agency (rule in Supplementary Note 4); the other "
        "grant-bearing publications are non-US or international. A dash: the funding categories "
        "were not split by country. Any grant recorded, 2016–2025: odds ratio per "
        f"year {dec(trend['odds_ratio_per_year'], 3)} "
        f"(95% CI {rng(trend['ci_low'], trend['ci_high'], 3)}; percentile bootstrap over "
        "publications). Shares by period for each country, and each category by year with "
        "its intervals (Supplementary Fig. 5a), are in the output files (Supplementary "
        "Data 14)."
    ]
    return Table(
        5,
        "Grant reporting and funding categories by year and country",
        frame(rows),
        caption,
        [
            f"{RUN_REL}/a10_funding/grant_reporting_by_year.csv (series publication); "
            "a10_funding/strata_by_year.csv (series publication, level category); "
            "a10_funding/grant_reporting_by_country.csv (family pooled); "
            "a10_funding/grant_reporting_trend.json"
        ],
    )


# --------------------------------------------------------------------------------------------
# Supplementary Table 6. Sensitivity analyses


def ci_excludes(lo: float, hi: float, null: float = 0.0) -> bool:
    return (lo > null and hi > null) or (lo < null and hi < null)


@dataclass
class SensRow:
    analysis: str
    code: str
    changes: str
    lcc: str = NOT_COMPUTED
    lcc_below: str = NOT_COMPUTED
    trans_above: str = NOT_COMPUTED
    sm_change: str = NOT_COMPUTED
    odds: str = NOT_COMPUTED
    diff: str = NOT_COMPUTED
    conclusion: str = "No"

    def as_dict(self) -> dict:
        return {
            "Analysis": self.analysis,
            "Code": self.code,
            "What it changes": self.changes,
            "Largest connected component in the last window, % (null 2.5th–97.5th "
            "percentile)": self.lcc,
            "Periods with the largest component below the null band": self.lcc_below,
            "Periods with transitivity above the null band": self.trans_above,
            "Size-matched change in the largest-component share, first to last window, points "
            "(2.5th–97.5th percentile)": self.sm_change,
            "Odds ratio per year of spanning three or more domains (95% CI)": self.odds,
            "Standardized difference, last minus first year, points (95% CI)": self.diff,
            "Main conclusions change": self.conclusion,
        }


def odds_from_log(est: float, lo: float, hi: float) -> str:
    return f"{dec(math.exp(est), 3)} ({rng(math.exp(lo), math.exp(hi), 3)})"


def trend_odds(t: dict) -> str:
    """The odds ratio per year of a trend.json, with its bootstrap bounds as odds ratios."""
    lo, hi = math.exp(t["year_linear_boot_lo"]), math.exp(t["year_linear_boot_hi"])
    return f"{dec(t['year_linear_odds_ratio'], 3)} ({rng(lo, hi, 3)})"


def points(est: float, lo: float, hi: float) -> str:
    return f"{sgn(100 * est, 1)} ({rng(lo, hi, 1, 100, signed=True)})"


SENS_TEXT = {
    # code: (analysis in words, what it changes)
    "s01": (
        "2019–2025 only",
        "Starts in 2019, when {multi_2019}% of publications listed more than one "
        "affiliation; windows 2019, 2020–2021, 2022–2023, 2024 and 2025",
    ),
    "s02": (
        "Without the {k_large} records with {thr} or more affiliations",
        "Leaves out the {k_large} records with {thr} or more affiliations, beyond the "
        "{k_meet} meeting-abstract collections",
    ),
    "s03": (
        "Institutions merged into their parent organization",
        "Rolls each campus, school or system member with its own ROR record up to its "
        "top-level ROR parent",
    ),
    "s04": (
        "Without unit-not-specified and unresolved units",
        "Leaves those units out and recomputes paper size",
    ),
    "s05": (
        "Unit not specified at healthcare organizations counted as general medicine",
        "Codes unit-not-specified units at organizations of ROR type healthcare as V08; "
        "medical schools left out",
    ),
    "s06": (
        "ROR institutions only",
        "Keeps only units matched to a ROR record; units with a local or no identifier "
        "leave the network",
    ),
    "s07": (
        "Affiliation strings as nodes",
        "Uses each cleaned affiliation string as a node, as in the submission, on the "
        "revised cohort with fractional counting",
    ),
    "s08": (
        "Domains collapsed to the 13 submitted labels",
        "Maps the 22 domains to the 13 labels of the submitted analysis through the crosswalk",
    ),
    "s09": (
        "Domains collapsed to the eight analysis groups",
        "Counts span over the analysis groups A–H instead of the 22 domains",
    ),
    "s10": (
        "Specialty domains merged",
        "Merges endocrinology, diabetes complications and pediatric and maternal health "
        "(V04, V06, V07), as in the submitted merged-domain check",
    ),
    "s11": (
        "Without retracted publications",
        "Leaves out the {k_retracted} retracted publications",
    ),
    "s12": (
        "Corresponding-author country",
        "Gives each publication the country of its corresponding author (OpenAlex's flag "
        "joined to our units and country labels) instead of all its countries",
    ),
}
DOMAIN_CODES = {
    "s01": "s01_2019_2025",
    "s02": "s02_large_records_excluded",
    "s04": "s04_v23_and_unclassified_excluded",
    "s05": "s05_healthcare_v23",
    "s08": "s08_v1_crosswalk",
    "s09": "s09_eight_groups",
    "s10": "s10_merged_specialties",
    "s11": "s11_retracted_excluded",
}
NETWORK_CODES = {"s01": "s01", "s02": "s02", "s03": "s03_parent", "s06": "s06_ror_only"}


def table6_sensitivity(inp: Inputs) -> Table:
    cfg = inp.config()
    s02cfg = cfg["sensitivity"]["s02_large_records_excluded"]
    k_large = len(s02cfg["pmids_other_than_meeting_abstracts"])
    k_meet = len(cfg["cohort"]["meeting_abstracts"]["pmids"])
    rec = inp.ext_csv(f"{COHORT_REL}/reconciliation.csv").set_index(["step", "group"])
    k_retracted = int(rec.loc[("network_series", "flag_retracted"), "n_pmids"])
    cov = inp.csv("a1_a2_counts/affiliation_coverage_by_year.csv").set_index("year")
    fill = {
        "multi_2019": pcv(cov.loc["2019", "share_multi"]),
        "k_large": words(k_large),
        "thr": n(s02cfg["threshold"]),
        "k_meet": words(k_meet),
        "k_retracted": n(k_retracted),
    }

    nw = inp.csv("a3_network/network_by_window.csv")
    nl = inp.csv("a4_null/null_by_window.csv")
    nmc = inp.csv("a11_sensitivity/network_material_change.csv")
    diffs = inp.csv("a2_structure/subsample_differences.csv")
    win = inp.csv("a2_structure/windows.csv")
    summ = pd.concat(
        [inp.csv("a11_sensitivity/summary.csv"), inp.csv("a11_sensitivity/summary_deferred.csv")]
    )
    main_trend = inp.json("a6_size/trend.json")
    units_trend = inp.json("a6_size_units_only/trend.json")
    s12 = inp.side_json(S12_REL, "summary.json")

    def null_row(family: str, window: str, variant: str, metric: str) -> pd.Series:
        r = nl[
            (nl.family == family)
            & (nl.window == window)
            & (nl.variant == variant)
            & (nl.null_rows == "all")
            & (nl.metric == metric)
        ]
        if len(r) != 1:
            raise SystemExit(f"null_by_window: {family} {window} {variant} {metric}")
        return r.iloc[0]

    def lcc_cell(family: str, window: str, variant: str) -> str:
        r = null_row(family, window, variant, "lcc_share")
        return f"{pcv(r['observed'])} ({rng(r['band_lo'], r['band_hi'], 1, 100)})"

    def count_positions(variant: str, metric: str, want: str) -> str:
        if variant == "main":
            d = nl[
                (nl.family == "period")
                & (nl.variant == "main")
                & (nl.null_rows == "all")
                & (nl.metric == metric)
            ]
            pos = [position(r.observed, r.band_lo, r.band_hi) for r in d.itertuples()]
        else:
            d = nmc[(nmc.sensitivity == variant) & (nmc.quantity == f"band_position:{metric}")]
            pos = list(d["sensitivity_position"])
        if len(pos) != 5:
            raise SystemExit(f"{variant} {metric}: expected five windows, found {len(pos)}")
        return f"{sum(p == want for p in pos)} of {len(pos)}"

    def sm_change(variant: str) -> tuple[str, float, float]:
        if variant == "main":
            r = nmc[(nmc.sensitivity == "s01") & (nmc.quantity == "size_matched_change:lcc_share")]
            r = r.iloc[0]
            est, lo, hi = r.main_estimate, r.main_lo, r.main_hi
        else:
            r = nmc[
                (nmc.sensitivity == variant) & (nmc.quantity == "size_matched_change:lcc_share")
            ]
            r = r.iloc[0]
            est, lo, hi = r.sensitivity_estimate, r.sensitivity_lo, r.sensitivity_hi
        return points(est, lo, hi), float(lo), float(hi)

    def dom(code: str) -> dict:
        d = summ[summ.sensitivity == DOMAIN_CODES[code]].set_index("quantity")
        y = d.loc["year_linear_log_odds_span_ge_3"]
        s = d.loc["standardized_diff_last_minus_first_span_ge_3"]
        return {
            "odds": odds_from_log(y.sensitivity_estimate, y.sensitivity_lo, y.sensitivity_hi),
            "diff": points(s.sensitivity_estimate, s.sensitivity_lo, s.sensitivity_hi),
            "y": (float(y.sensitivity_estimate), float(y.sensitivity_lo), float(y.sensitivity_hi)),
            "s": (float(s.sensitivity_estimate), float(s.sensitivity_lo), float(s.sensitivity_hi)),
            "main_y": (float(y.main_estimate), float(y.main_lo), float(y.main_hi)),
        }

    rows: list[SensRow] = []
    # the main analysis and the comparison model of the domain-level analyses
    m_sm, m_lo, m_hi = sm_change("main")
    rows.append(
        SensRow(
            "Main analysis",
            "main",
            "Institutions as nodes, fractional counting, five periods of 2016–2025; "
            "interdisciplinarity adjusted for unit and institution strata",
            lcc_cell("period", "2025-2025", "main"),
            count_positions("main", "lcc_share", "below") + " periods",
            count_positions("main", "transitivity", "above") + " periods",
            m_sm,
            trend_odds(main_trend),
            points(
                main_trend["standardized_diff_last_minus_first"],
                main_trend["standardized_diff_boot_lo"],
                main_trend["standardized_diff_boot_hi"],
            ),
            "Reference",
        )
    )
    u = units_trend
    if not math.isclose(
        u["year_linear_log_odds"], dom("s02")["main_y"][0], rel_tol=0, abs_tol=1e-12
    ):
        raise SystemExit("the domain-level analyses are not compared with the unit-strata model")
    rows.append(
        SensRow(
            "Paper size only in the interdisciplinarity model",
            "none",
            "Adjusts for unit strata only; the comparison for the domain-level analyses below",
            odds=trend_odds(u),
            diff=points(
                u["standardized_diff_last_minus_first"],
                u["standardized_diff_boot_lo"],
                u["standardized_diff_boot_hi"],
            ),
        )
    )
    for code in [
        "s01",
        "s02",
        "s03",
        "s04",
        "s05",
        "s06",
        "s07",
        "s08",
        "s09",
        "s10",
        "s11",
        "s12",
    ]:
        analysis, changes = (t.format(**fill) for t in SENS_TEXT[code])
        row = SensRow(analysis, code, changes)
        if code in NETWORK_CODES:
            var = NETWORK_CODES[code]
            fam, w = ("s01", "2025") if code == "s01" else ("period", "2025-2025")
            row.lcc = lcc_cell(fam, w, var)
            unit = "windows" if code == "s01" else "periods"
            row.lcc_below = count_positions(var, "lcc_share", "below") + f" {unit}"
            row.trans_above = count_positions(var, "transitivity", "above") + f" {unit}"
            row.sm_change, lo, hi = sm_change(var)
        if code in DOMAIN_CODES:
            d = dom(code)
            row.odds, row.diff = d["odds"], d["diff"]
        if code == "s12":
            for attr in ("lcc", "lcc_below", "trans_above", "sm_change", "odds", "diff"):
                setattr(row, attr, NOT_APPLICABLE)
        rows.append(row)
    by = {r.code: r for r in rows}

    # conclusions, each checked against the output files
    d01 = dom("s01")
    _, lo01, hi01 = sm_change("s01")
    if ci_excludes(lo01, hi01) or ci_excludes(d01["y"][1], d01["y"][2]):
        raise SystemExit("s01: the conclusion text no longer fits the output files")
    by["s01"].conclusion = (
        "No; the small size-matched rise in the largest component and the slight decline in "
        "interdisciplinarity are not detectable within 2019–2025"
    )
    _, lo03, hi03 = sm_change("s03_parent")
    if ci_excludes(lo03, hi03) or not ci_excludes(m_lo, m_hi):
        raise SystemExit("s03: the conclusion text no longer fits the output files")
    by["s03"].conclusion = "No; the size-matched rise in the largest component includes no change"
    d04 = dom("s04")
    main_diff = main_trend["standardized_diff_last_minus_first"]
    if not (ci_excludes(*d04["s"][1:]) and d04["s"][0] < main_diff):
        raise SystemExit("s04: the conclusion text no longer fits the output files")
    by["s04"].conclusion = "No; the decline in interdisciplinarity is larger"
    for code in ("s02", "s05", "s08", "s09", "s10", "s11"):
        d = dom(code)
        if d["y"][0] >= 0 or (ci_excludes(d["s"][1], d["s"][2]) and d["s"][0] > 0):
            raise SystemExit(f"{code}: the conclusion text no longer fits the output files")
    for code in ("s02", "s06"):
        var = NETWORK_CODES[code]
        if (
            count_positions(var, "lcc_share", "below") != "5 of 5"
            or count_positions(var, "transitivity", "above") != "5 of 5"
        ):
            raise SystemExit(f"{code}: band positions changed; revise the conclusion text")
    s07 = nw[(nw.family == "period") & (nw.variant == "s07_strings") & (nw.window == "2025-2025")]
    by["s07"].lcc = f"{pcv(s07.iloc[0]['lcc_share'])} (no null model)"
    by["s07"].conclusion = (
        "Yes, by design: strings split each institution into many nodes, which reproduces the "
        "fragmentation reported in the submission"
    )
    years = s12["headline"]["publication"]["years_cn_share_above_us"]
    mat = s12["material_change"]["publication"]
    if years["ca"] != years["whole"] or mat["us_share"]["material"] or mat["us_count"]["material"]:
        raise SystemExit("s12: the conclusion text no longer fits the output files")
    by["s12"].conclusion = (
        f"No; the US share fell, and China's exceeded it from {years['ca'][0]}, as by whole "
        "counting"
    )

    # the meeting abstracts added back, single years and rolling windows
    ma = nmc[(nmc.sensitivity == "with_meeting_abstracts") & (nmc.rule == "network")]
    ma = ma.set_index("quantity")
    ma_lcc = ma.loc["band_position:lcc_share"]
    ma_tr = ma.loc["band_position:transitivity"]
    if ma_lcc.sensitivity_position != "below" or ma_tr.sensitivity_position != "above":
        raise SystemExit("meeting abstracts: band positions changed; revise the row")
    later = [p for p in PERIODS if p != "2016-2019"]
    later_rows = nw[(nw.family == "period") & (nw.variant == "with_meeting_abstracts")]
    if set(later_rows.window) != {"2016-2019"}:
        raise SystemExit("meeting abstracts: the variant covers more than 2016-2019")
    main_lcc_pos = [
        position(*null_row("period", p, "main", "lcc_share")[["observed", "band_lo", "band_hi"]])
        for p in later
    ]
    main_tr_pos = [
        position(*null_row("period", p, "main", "transitivity")[["observed", "band_lo", "band_hi"]])
        for p in later
    ]
    k_lcc = int(ma_lcc.sensitivity_position == "below") + sum(p == "below" for p in main_lcc_pos)
    k_tr = int(ma_tr.sensitivity_position == "above") + sum(p == "above" for p in main_tr_pos)
    rows.append(
        SensRow(
            "With the meeting-abstract collections added back",
            "none",
            f"Adds back the {words(k_meet)} meeting-abstract collections of 2016, which "
            "change only 2016–2019",
            lcc_cell("period", "2025-2025", "main"),
            f"{k_lcc} of 5 periods",
            f"{k_tr} of 5 periods",
            NOT_COMPUTED,
            NOT_COMPUTED,
            NOT_COMPUTED,
            "No; in 2016–2019 the largest component held "
            f"{pcv(ma_lcc.sensitivity_estimate)}% (null "
            f"{rng(ma_lcc.sensitivity_lo, ma_lcc.sensitivity_hi, 1, 100)}), still below the band",
        )
    )
    for fam, label, first, last in (
        ("year", "Single-year networks", "2016", "2025"),
        ("rolling", "Two-year rolling windows", "2016-2017", "2024-2025"),
    ):
        ws = win[(win.family == fam) & (win.variant == "main") & win.stratum.isna()]
        m = sorted({int(x) for x in ws["m"]})
        if len(m) != 1:
            raise SystemExit(f"{fam}: size-matched m differs between windows")
        d = diffs[
            (diffs.family == fam)
            & (diffs.variant == "main")
            & (diffs.window_from == first)
            & (diffs.window_to == last)
            & (diffs.metric == "lcc_share")
        ].iloc[0]
        if ci_excludes(float(d.p2_5), float(d.p97_5)):
            raise SystemExit(f"{fam}: the conclusion text no longer fits the output files")
        lastrow = nw[(nw.family == fam) & (nw.variant == "main") & (nw.window == last)].iloc[0]
        n_w = len(ws)
        changes = (
            f"One network per year, {wl(first)} to {wl(last)}, size-matched to {n(m[0])} "
            "publications"
            if fam == "year"
            else f"{words(n_w).capitalize()} overlapping two-year windows, {wl(first)} to "
            f"{wl(last)}, size-matched to {n(m[0])} publications"
        )
        lcc = (
            lcc_cell("period", "2025-2025", "main")
            if fam == "year"
            else f"{pcv(lastrow['lcc_share'])} (no null model)"
        )
        rows.append(
            SensRow(
                label,
                "none",
                changes,
                lcc,
                NOT_COMPUTED,
                NOT_COMPUTED,
                points(d.mean_difference, d.p2_5, d.p97_5),
                NOT_APPLICABLE,
                NOT_APPLICABLE,
                "No; the change from the first to the last window includes no change",
            )
        )
    caption = [
        "One row for each sensitivity analysis fixed in the analysis protocol, the main analysis "
        "and its paper-size-only model, and the structural checks. The code is the protocol's "
        "name of each analysis and of its output folder or variant (Supplementary Data 8 and "
        "14); it is used only here. Last window: 2025, or 2024–2025 for the rolling windows. "
        "First to last window: 2016–2019 to 2025 for the periods, 2019 to 2025 for 2019–2025 "
        "only, 2016 to 2025 for single years and 2016–2017 to 2024–2025 for rolling windows. "
        "The null model was computed for the five periods (and the 2019–2025 windows); the 2025 "
        "single-year network is the 2025 period. The domain-level analyses re-fit the model "
        "adjusted for unit strata only and are compared with it; the last minus first year is "
        "2025 minus 2016 (2025 minus 2019 for 2019–2025 only). Not computed: the analysis was "
        "not run on that quantity. Not applicable: the quantity does not change under the "
        "analysis. A change is material when a trend or difference changes direction with an "
        "interval excluding no change, when an interval changes in whether it excludes no "
        "change, or when a network measure moves between below, inside and above its null band "
        "(Supplementary Note 6); the conclusions column states whether the main conclusions "
        "hold."
    ]
    return Table(
        6,
        "Sensitivity analyses: what each changes and what it shows",
        frame([r.as_dict() for r in rows]),
        caption,
        [
            f"{RUN_REL}/a11_sensitivity/summary.csv and summary_deferred.csv (year term as odds "
            "ratio, exp of the log odds and its bounds; standardized difference); "
            "a11_sensitivity/network_material_change.csv; a4_null/null_by_window.csv; "
            "a3_network/network_by_window.csv; a2_structure/subsample_differences.csv and "
            "windows.csv; a6_size/trend.json; a6_size_units_only/trend.json; "
            f"{S12_REL}/summary.json (headline.publication.years_cn_share_above_us; "
            f"material_change.publication); {CONFIG_REL} (sensitivity.s02_large_records_excluded; "
            f"cohort.meeting_abstracts); {COHORT_REL}/reconciliation.csv (retracted)"
        ],
    )


# --------------------------------------------------------------------------------------------
# Supplementary Table 7. Institution, country and funding labels


def qr_lookup(qr: pd.DataFrame, measure: str) -> tuple[str, str, str]:
    """(n, percent, interval) of a row of the record's quantified_results.csv, by measure."""
    r = qr[qr.measure == measure]
    if len(r) != 1:
        raise SystemExit(f"quantified_results.csv: {measure!r} is not one row")
    r = r.iloc[0]
    m = re.search(r"\(([\d.]+)%\)|^([\d.]+)%", r["value"])
    if not m:
        raise SystemExit(f"quantified_results.csv: no percentage in {r['value']!r}")
    pct = m.group(1) or m.group(2)
    ci = r["ci95"].replace("-", EN)
    if not ci:
        raise SystemExit(f"quantified_results.csv: no interval for {measure!r}")
    return r["n"], pct, ci


def table7_labels(inp: Inputs) -> Table:
    qr = inp.record_csv("quantified_results.csv")
    score = inp.score()
    inst = score["institution"]
    key = v7.reviewed_key(inst)
    so = inp.ext_csv(f"{OPENALEX_REL}/strings_overall.csv")
    so = so[so.group == "all"].iloc[0]
    rows = []

    def add(label: str, measure: str, denom: object, cell: str) -> None:
        rows.append(
            {"Label": label, "Measure": measure, "Denominator": n(denom), "% (95% CI)": cell}
        )

    def add_qr(label: str, measure: str, qr_measure: str) -> None:
        nn, pct, ci = qr_lookup(qr, qr_measure)
        add(label, measure, float(nn.replace(",", "")), f"{pct} ({ci})")

    def add_share(label: str, measure: str, d: dict) -> None:
        add(label, measure, d["n"], pci(d["share"], d["ci95"][0], d["ci95"][1]))

    I, C, F = "Institution", "Country", "Funding category"  # noqa: E741
    add_qr(
        I,
        "Units matched to a ROR record by ROR's affiliation matcher",
        "First ROR round, all units: matched",
    )
    add_qr(
        I,
        "Units the matcher left: the two AI readings named the same institution",
        "Local route: the two Opus readings agreed (percent agreement)",
    )
    add_qr(
        I,
        "Units the matcher left: an identifiable institution named",
        "Local route: units naming an identifiable institution",
    )
    add_qr(I, "All units: ROR institution", "All units: institution ID of kind ror")
    add_qr(I, "All units: local institution identifier", "All units: institution ID of kind local")
    add_qr(I, "All units: no identifiable institution", "All units: institution ID of kind none")
    add_qr(
        I,
        "Publications with every unit assigned an institution",
        "Publications with every unit identified (ROR and local IDs)",
    )
    add_qr(
        I,
        "Publications with every unit assigned a ROR institution",
        "Publications with every unit identified (ROR only)",
    )
    w = inst[key]["overall_weighted"]
    add(
        I,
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
            I, f"Check: assignments correct, {label}", inst[key]["by_stratum"][route]["correct"]
        )
    ab = inst["agreement_blind"]
    add(
        I,
        "Check: the first author and the AI reader agreed, blind",
        ab["n"],
        pci(ab["agreement"], ab["agreement_ci95"][0], ab["agreement_ci95"][1]),
    )
    for col, measure in (
        ("exact", "OpenAlex: the same ROR institutions for an affiliation string"),
        ("any_shared", "OpenAlex: at least one ROR institution shared"),
        (
            "top_exact",
            "OpenAlex: the same institutions after rolling both up to the top-level parent",
        ),
    ):
        add(I, measure, float(so["both"]), pci(so[col], so[f"{col}_ci_low"], so[f"{col}_ci_high"]))
    add_qr(C, "Units with a country", "Final country labels: units resolved")
    add_qr(
        C,
        "Units with a country from their text alone",
        "Text alone (before the registry country): units resolved",
    )
    add_qr(
        C,
        "Network-series publications with a country, 2016–2025",
        "Network-series publications with a country, 2016-2025",
    )
    add_qr(
        C,
        "The same, with the submitted parser on the same units",
        "Submitted parser on the same units: publications with a country, 2016-2025",
    )
    add_qr(
        C,
        "Units with the same country as by the submitted parser",
        "Against the submitted parser on the same units: same",
    )
    add_qr(
        C,
        "Units with a different country",
        "Against the submitted parser on the same units: changed",
    )
    add_qr(
        C, "Units that gained a country", "Against the submitted parser on the same units: gained"
    )
    add_share(C, "Check: country labels correct", score["country"]["opus"]["correct"])
    add_qr(F, "Publications with a US federal grant", "Publication series: US federal")
    add_qr(
        F,
        "Publications with non-US or international grants only",
        "Publication series: non-US or international",
    )
    add_qr(
        F,
        "Publications with no grant recorded in PubMed",
        "Publication series: no grant recorded in PubMed",
    )
    add_qr(
        F,
        "Publications whose category changed from the submitted rule",
        "May cohort: publications whose funder category changes against the submitted rule",
    )
    add_qr(
        F,
        "Publications the submitted rule called US federal that have no US federal grant",
        "Publications the submitted rule called US federal that are not US federal",
    )
    add_qr(F, "The same, publications of 2025", "The same, publications of 2025")
    add_share(F, "Check: funding categories correct", score["funder"]["opus"]["correct"])
    counts = inst[key]["by_stratum"]["first_round"]["counts"]
    caption = [
        "Units are labeling units (cleaned affiliations), 61,610 in all. Institutions: ROR's "
        "affiliation matcher first; the units it left were read twice by an AI reader, linked "
        "offline to the archived ROR release where one record matched, and otherwise given "
        "local identifiers (Supplementary Note 4). Check: 100 assignments drawn from each route "
        "and read blind by an AI reader, with the first author's verdicts in place on the 50 "
        "he read; an unsure verdict counts as not correct, and the weighted interval is the "
        "Wilson interval at the effective sample size. In the first ROR round, "
        f"{counts['wrong_level']} of the {100 - counts['correct']} errors were of level (for "
        "example, a hospital department matched to its university). OpenAlex: affiliation "
        "strings with a ROR institution on both sides. Countries and funding categories: "
        "re-derived by the corrected parser and funder rule; the submitted parser and rule were "
        "re-run on the same units and grant entries for the comparison. The country and funding "
        "checks are 200 items each, drawn at random and read by the AI reader."
    ]
    return Table(
        7,
        "Institution, country and funding labels: routes, coverage, checks and changes from "
        "the submitted rules",
        frame(rows),
        caption,
        [
            f"{RECORD_REL}/data/quantified_results.csv (institution, country and funder rows; "
            "from outputs_v2/l3_ror/all_overall.csv, outputs_v2/l3_local/report.json, "
            "finalize_manifest.json, assemble_manifest.json, report_coverage.csv, "
            "outputs_v2/l8_countries/final/manifest.json, text_only/manifest.json, "
            "coverage_by_year.csv, compare_submitted.csv, outputs_v2/l9_funders/"
            "category_counts.csv and coverage.json); outputs_v2/checks_v2_1/score/results.json "
            "(institution: reviewed verdicts in place, by_stratum, overall_weighted, "
            f"agreement_blind; country.opus; funder.opus); {OPENALEX_REL}/strings_overall.csv "
            "(group all)"
        ],
    )


# --------------------------------------------------------------------------------------------
# Supplementary Table 8. Domain labels


def half_up(x: object, d: int, scale: int = 1) -> str:
    """x rounded half up on its decimal form, as the revision record rounds (0.825 -> 0.83);
    Python's format rounds the binary value, which for some stored decimals goes down."""
    q = Decimal(1).scaleb(-d)
    v = (Decimal(repr(float(x))) * scale).quantize(q, rounding=ROUND_HALF_UP)
    s = f"{abs(v):,.{d}f}"
    return (MINUS if v < 0 else "") + s


def agree_row(
    label: str,
    d: dict,
    kappa_d: int = 2,
    ci_key: str = "agreement_ci95",
    kappa_ci_key: str = "kappa_ci95",
    n_key: str = "n",
) -> dict:
    a_lo, a_hi = d[ci_key]
    k_lo, k_hi = d[kappa_ci_key]
    return {
        "Comparison": label,
        "Units": n(d[n_key]),
        "Agreement or recall, % (95% CI)": f"{half_up(d['agreement'], 1, 100)} "
        f"({half_up(a_lo, 1, 100)}{EN}{half_up(a_hi, 1, 100)})",
        "Cohen's κ (95% CI)": f"{half_up(d['kappa'], kappa_d)} "
        f"({half_up(k_lo, kappa_d)}{EN}{half_up(k_hi, kappa_d)})",
    }


def table8_domains(inp: Inputs) -> Table:
    l5 = inp.ext_json(L5_FULL_REL)["reproducibility"]
    raters = inp.ext_json(RATERS_REL)
    final = inp.ext_json(FINAL_REL)
    audit = inp.ext_json(AUDIT_REL)
    codes = inp.record_csv("final_validation_by_code.csv")
    rows = [
        agree_row(
            "The two independent AI passes, all units",
            l5,
            3,
            "agreement_ci",
            "kappa_ci",
            "units_both_passes",
        )
    ]
    hist = raters["by_history"]
    rows.append(
        agree_row(
            "Reference set: rater A vs rater B, before discussion (rater B's first 117 units)",
            hist["b_items_1_to_split"]["before_talk"],
            kappa_ci_key="kappa_bootstrap_ci95",
        )
    )
    rows.append(
        agree_row(
            "Reference set: rater A vs rater B, units rater B labeled after discussion",
            hist["b_items_after_split"],
            kappa_ci_key="kappa_bootstrap_ci95",
        )
    )
    rows.append(
        agree_row(
            "Reference set: rater A vs rater B, all units as rated, before settlement",
            raters["overall"],
            kappa_ci_key="kappa_bootstrap_ci95",
        )
    )
    for k, label in (
        ("random", "Final validation: AI vs rater A, random units"),
        ("enriched", "Final validation: AI vs rater A, units drawn to fill rare domains"),
        ("all", "Final validation: AI vs rater A, all units"),
        ("pass1_random", "Final validation: first AI pass alone vs rater A, random units"),
        ("pass2_random", "Final validation: second AI pass alone vs rater A, random units"),
    ):
        rows.append(agree_row(label, final[k]))
    for k, label in (
        ("adjudicated", "Audit: rater A vs the adjudicated label"),
        ("rater_vs_pass1", "Audit: rater A vs the first AI pass alone"),
        ("rater_vs_pass2", "Audit: rater A vs the second AI pass alone"),
    ):
        rows.append(agree_row(label, audit[k]))
    for r in codes.itertuples():
        rows.append(
            {
                "Comparison": f"Final validation, recall: {r.code} {r.domain}",
                "Units": n(int(r.gold_all)),
                "Agreement or recall, % (95% CI)": pci(
                    float(r.recall), float(r.recall_lo), float(r.recall_hi)
                ),
                "Cohen's κ (95% CI)": EN,
            }
        )
    if final["random"]["agree"] != 94 or final["random"]["n"] != 100:
        raise SystemExit("the final validation no longer reads 94 of 100; revise the text")
    caption = [
        "Rater A is the first author and rater B a trained student rater. The reference set "
        "(254 units) was rated before the codebook revision (Supplementary Note 2); the final "
        "validation set (254 new units: 100 drawn at random and 154 drawn to bring each domain "
        "of a keyword tally to about 10 expected units) was labeled by rater A blind to the AI's "
        "labels. Audit: 200 adjudicated units drawn at random and labeled by rater A blind to "
        "every AI label. Recall: the share of rater A's units in a domain to which the AI gave "
        "the same code, over all 254 final-validation units (units: rater A's units in that "
        "domain); κ is not computed by domain (–). Wilson 95% intervals for agreement and "
        "recall; bootstrap 95% intervals for κ (2,000 resamples). Precision and design-weighted "
        "recall by domain, the practice rounds and the agreement of the passes by domain are in "
        "Supplementary Data 1."
    ]
    return Table(
        8,
        "Domain labels: agreement, validation and recall by domain",
        frame(rows),
        caption,
        [
            f"{L5_FULL_REL} (reproducibility); {RATERS_REL} (overall; by_history); "
            f"{FINAL_REL} (random, enriched, all, pass1_random, pass2_random); {AUDIT_REL} "
            f"(adjudicated, rater_vs_pass1, rater_vs_pass2); {RECORD_REL}/data/"
            "final_validation_by_code.csv (gold_all, recall, recall_lo, recall_hi)"
        ],
    )


# --------------------------------------------------------------------------------------------
# Build, splice, check

BUILDERS = [
    table1_cohort,
    table2_network,
    table3_within_between,
    table4_missing,
    table5_grants,
    table6_sensitivity,
    table7_labels,
    table8_domains,
]


def build_all(inp: Inputs | None = None) -> tuple[list[Table], Inputs]:
    inp = inp or Inputs()
    return [b(inp) for b in BUILDERS], inp


def splice(text: str, blocks: dict[str, str]) -> str:
    for key, block in blocks.items():
        pat = re.compile(
            re.escape(f"<!-- si8:{key} begin") + r".*?" + re.escape(end_marker(key)), re.S
        )
        if len(pat.findall(text)) != 1:
            raise SystemExit(f"{SI.relative_to(ROOT)}: markers of {key} not found exactly once")
        text = pat.sub(lambda _m, b=block: b, text)
    return text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--splice", action="store_true", help="write the tables into the SI")
    ap.add_argument("--check", action="store_true", help="fail if the SI's tables are stale")
    args = ap.parse_args()
    tables, inp = build_all()
    blocks = {t.key: render(t) for t in tables}
    if args.check:
        text = SI.read_text()
        if splice(text, blocks) != text:
            raise SystemExit(f"{SI.relative_to(ROOT)}: tables differ from a fresh build")
        print(f"{len(blocks)} tables current in {SI.relative_to(ROOT)}")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    written = []
    for key, block in blocks.items():
        p = OUT / f"{key}.md"
        p.write_text(block + "\n")
        written.append(str(p.relative_to(ROOT)))
    if args.splice:
        SI.write_text(splice(SI.read_text(), blocks))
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
        "spliced_into": str(SI.relative_to(ROOT)) if args.splice else None,
        "rows": {t.key: len(t.df) for t in tables},
    }
    (OUT / "build_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        f"{len(tables)} tables ({', '.join(f'{t.key}: {len(t.df)} rows' for t in tables)}); "
        f"inputs: {len(inp.read)}; spliced: {'yes' if args.splice else 'no'}"
    )


if __name__ == "__main__":
    main()
