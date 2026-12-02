"""Build the result tables of the Supplementary Information from the saved outputs.

Every number in the tables this script writes is read from a write-once output file; none is
typed by hand. The inputs are

- the validated institution-level run, outputs_v2/analysis_v2_1/institutions_validated/
  (each file is checked against the SHA-256 that the run's MANIFEST.json records), and
- the write-once score of the checks, outputs_v2/checks_v2_1/score/results.json (checked
  against the SHA-256 that the same manifest records under l3_gate.score_sha256), and
- the corresponding-author check (s12), outputs_v2/analysis_v2_1/s12_corresponding_author_openalex/
  and the e-mail proxy beside it, outputs_v2/analysis_v2_1/s12_corresponding_author/ (each file
  checked against the SHA-256 its folder's manifest.json records, and each manifest against
  the SHA-256 of the run's MANIFEST.json), and
- for the code names only, the revision record's final_validation_by_code.csv, and
- for Supplementary Table 30 (the long form of main-text Table 3), the CSV that
  scripts/revision/make_figures_v7.py writes from the same run,
  manuscript_v7/tables_main/si_table30_cohesion_null_full.csv (checked against the SHA-256
  that manuscript_v7/tables_main/manifest.json records, whose run commit must be this run's).

Outputs (all under manuscript_v7/tables/):

- csv/<table>.csv: each displayed table as shown (formatted strings), one file per part;
- md/<table>.md: the Markdown fragment of each Supplementary Table;
- inline_values.csv: formatted values cited in the prose of the Supplementary Information;
- build_manifest.json: the inputs read, with their SHA-256, and the files written.

With --splice, the text between the markers
    <!-- generated:KEY begin ... -->   and   <!-- generated:KEY end -->
in manuscript_v7/supplementary_information.md is replaced by the fragment md/KEY.md.

Run with the project's Python:
    /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
        manuscript_v7/tables/build_si_tables.py --splice
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RUN_REL = "outputs_v2/analysis_v2_1/institutions_validated"
RUN = ROOT / RUN_REL
SCORE_REL = "outputs_v2/checks_v2_1/score/results.json"
CODES_REL = "outputs_v2/l7_gold/record_v4/data/final_validation_by_code.csv"
S12_REL = "outputs_v2/analysis_v2_1/s12_corresponding_author_openalex"
S12_EMAIL_REL = "outputs_v2/analysis_v2_1/s12_corresponding_author"
TABLES_MAIN_REL = "manuscript_v7/tables_main"
OUT = ROOT / "manuscript_v7" / "tables"
SI = ROOT / "manuscript_v7" / "supplementary_information.md"

MINUS = "\u2212"
EN = "\u2013"
STR_COLS = (
    "year",
    "window",
    "window_from",
    "window_to",
    "window_main",
    "window_sensitivity",
    "start_year",
    "end_year",
    "pooled_window",
)

# --------------------------------------------------------------------------------------------
# Formatting


def isna(x: object) -> bool:
    if x is None:
        return True
    if isinstance(x, float) and math.isnan(x):
        return True
    try:
        return bool(pd.isna(x))
    except (TypeError, ValueError):
        return False


def _num(x: float, d: int) -> str:
    s = f"{abs(float(x)):,.{d}f}"
    nonzero = any(ch not in "0.," for ch in s)
    return (MINUS if float(x) < 0 and nonzero else "") + s


def n(x: object) -> str:
    """A count with thousands separators."""
    if isna(x):
        return ""
    return _num(round(float(x)), 0)


def dec(x: object, d: int) -> str:
    if isna(x):
        return ""
    return _num(float(x), d)


def sgn(x: object, d: int) -> str:
    """A signed number: + for positive, the minus sign for negative."""
    if isna(x):
        return ""
    s = _num(float(x), d)
    if not s.startswith(MINUS) and any(ch not in "0.," for ch in s):
        s = "+" + s
    return s


def pcv(x: object, d: int = 1) -> str:
    """A share as a percentage, without the % sign."""
    if isna(x):
        return ""
    return _num(100 * float(x), d)


def pc(x: object, d: int = 1) -> str:
    if isna(x):
        return ""
    return pcv(x, d) + "%"


def _places(x: float, d: int) -> int:
    """d, or more places (up to d + 2) when a nonzero bound would round to zero."""
    k = d
    while x != 0 and k < d + 2 and float(f"{abs(x):.{k}f}") == 0:
        k += 1
    return k


def rng(lo: object, hi: object, d: int, scale: float = 1.0, signed: bool = False) -> str:
    """An interval: lo-hi with an en dash, or 'lo to hi' when a bound is negative or signed."""
    if isna(lo) or isna(hi):
        return ""
    a, b = float(lo) * scale, float(hi) * scale
    da, db = _places(a, d), _places(b, d)
    if signed:
        return f"{sgn(a, da)} to {sgn(b, db)}"
    if a < 0 or b < 0:
        return f"{_num(a, da)} to {_num(b, db)}"
    return f"{_num(a, da)}{EN}{_num(b, db)}"


def pci(x: object, lo: object, hi: object, d: int = 1) -> str:
    """A share and its interval, in percent without the % sign: 25.7 (22.3-29.1)."""
    if isna(x):
        return ""
    return f"{pcv(x, d)} ({rng(lo, hi, d, 100)})"


def vci(x: object, lo: object, hi: object, d: int, signed: bool = False) -> str:
    if isna(x):
        return ""
    v = sgn(x, d) if signed else dec(x, d)
    return f"{v} ({rng(lo, hi, d, 1.0, signed)})"


def wl(w: object) -> str:
    """A window label: 2024-2024 -> 2024; 2016-2019 -> 2016-2019 with an en dash."""
    s = str(w)
    m = re.fullmatch(r"(\d{4})-(\d{4})", s)
    if m:
        a, b = m.groups()
        return a if a == b else f"{a}{EN}{b}"
    return s.replace("-", EN) if re.fullmatch(r"\d{4}-\d{4}", s) else s


def dash(label: object) -> str:
    """Numeric ranges in a label (1-2 partners, 3-4 units) with an en dash."""
    return re.sub(r"(?<=\d)-(?=\d)", EN, str(label))


def yesno(x: object) -> str:
    if isna(x):
        return ""
    if isinstance(x, str):
        return {"true": "Yes", "false": "No"}.get(x.strip().lower(), x)
    return "Yes" if bool(x) else "No"


def position(obs: object, lo: object, hi: object) -> str:
    if isna(obs) or isna(lo) or isna(hi):
        return ""
    o = float(obs)
    if o < float(lo):
        return "below"
    if o > float(hi):
        return "above"
    return "inside"


def mark(obs: object, lo: object, hi: object) -> str:
    p = position(obs, lo, hi)
    return {"below": MINUS, "above": "+"}.get(p, "")


# --------------------------------------------------------------------------------------------
# Inputs, checked against the manifests


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Inputs:
    def __init__(self) -> None:
        mpath = RUN / "MANIFEST.json"
        self.manifest = json.loads(mpath.read_text())
        self.expected = self.manifest["outputs_sha256"]
        self.read: dict[str, str] = {f"{RUN_REL}/MANIFEST.json": sha256(mpath)}
        if self.manifest.get("label") != "validated" or self.manifest.get("scratch"):
            raise SystemExit("the run folder is not the validated, non-scratch run")

    def path(self, rel: str) -> Path:
        p = RUN / rel
        digest = sha256(p)
        if self.expected.get(rel) != digest:
            raise SystemExit(f"{rel}: SHA-256 differs from the run manifest")
        self.read[f"{RUN_REL}/{rel}"] = digest
        return p

    def csv(self, rel: str) -> pd.DataFrame:
        p = self.path(rel)
        head = pd.read_csv(p, nrows=0).columns
        return pd.read_csv(p, dtype={c: str for c in STR_COLS if c in head})

    def json(self, rel: str) -> dict:
        return json.loads(self.path(rel).read_text())

    def score(self) -> dict:
        p = ROOT / SCORE_REL
        digest = sha256(p)
        if self.manifest["l3_gate"]["score_sha256"] != digest:
            raise SystemExit("score results.json differs from the SHA-256 the run recorded")
        self.read[SCORE_REL] = digest
        return json.loads(p.read_text())

    def side(self, folder_rel: str, name: str) -> Path:
        """A file of a write-once record made from this run (s12), checked against the SHA-256
        its folder's manifest.json records; the manifest must name this run's MANIFEST.json."""
        folder = ROOT / folder_rel
        mpath = folder / "manifest.json"
        man = json.loads(mpath.read_text())
        if man.get("scratch") or man["run"]["manifest_sha256"] != sha256(RUN / "MANIFEST.json"):
            raise SystemExit(f"{folder_rel}: not a non-scratch record of the validated run")
        p = folder / name
        digest = sha256(p)
        if man["outputs_sha256"].get(name) != digest:
            raise SystemExit(f"{folder_rel}/{name}: SHA-256 differs from its manifest")
        self.read[f"{folder_rel}/manifest.json"] = sha256(mpath)
        self.read[f"{folder_rel}/{name}"] = digest
        return p

    def side_csv(self, folder_rel: str, name: str) -> pd.DataFrame:
        p = self.side(folder_rel, name)
        head = pd.read_csv(p, nrows=0).columns
        return pd.read_csv(p, dtype={c: str for c in STR_COLS if c in head})

    def side_json(self, folder_rel: str, name: str) -> dict:
        return json.loads(self.side(folder_rel, name).read_text())

    def main_table(self, name: str) -> pd.DataFrame:
        """A table that make_figures_v7.py wrote from this run (manuscript_v7/tables_main/),
        checked against the SHA-256 its manifest records; the manifest must name this run."""
        mpath = ROOT / TABLES_MAIN_REL / "manifest.json"
        man = json.loads(mpath.read_text())
        if man.get("run") != RUN_REL or man.get("run_commit") != self.manifest.get("commit"):
            raise SystemExit(f"{TABLES_MAIN_REL}/manifest.json: not made from the validated run")
        rel = f"{TABLES_MAIN_REL}/{name}"
        digest = sha256(ROOT / rel)
        if man["outputs"].get(rel) != digest:
            raise SystemExit(f"{rel}: SHA-256 differs from its manifest")
        self.read[f"{TABLES_MAIN_REL}/manifest.json"] = sha256(mpath)
        self.read[rel] = digest
        return pd.read_csv(ROOT / rel, dtype=str, keep_default_na=False)

    def code_names(self) -> dict[str, str]:
        p = ROOT / CODES_REL
        self.read[CODES_REL] = sha256(p)
        d = pd.read_csv(p, dtype=str)
        names = dict(zip(d["code"], d["domain"], strict=True))
        names.update(
            {"UNRESOLVED": "Unresolved (procedural)", "UNCLASSIFIED": "Unclassified (procedural)"}
        )
        return names

    def country_names(self) -> dict[str, str]:
        d = self.csv("a9_geography/who_region_map.csv")
        names = dict(zip(d["alpha2"], d["name"], strict=True))
        names.update(
            {"other countries": "Other countries", "no country": "No country", "all": "All"}
        )
        return names


# --------------------------------------------------------------------------------------------
# Tables


@dataclass
class Part:
    key: str
    caption: str
    df: pd.DataFrame
    note: str = ""


@dataclass
class Table:
    key: str
    heading: str
    parts: list[Part]
    intro: str = ""
    notes: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)


def md_cell(v: object) -> str:
    if isna(v):
        return ""
    return str(v).replace("|", "\\|").replace("\n", " ")


def md_table(df: pd.DataFrame) -> str:
    cols = [md_cell(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join(md_cell(v) for v in row) + " |")
    return "\n".join(lines)


def render(t: Table) -> str:
    out = [
        f"<!-- generated:{t.key} begin (manuscript_v7/tables/build_si_tables.py; do not edit "
        "by hand) -->",
        "",
    ]
    if t.heading:
        out += [t.heading, ""]
    if t.intro:
        out += [t.intro, ""]
    for p in t.parts:
        if p.caption:
            out += [f"**{p.caption}**", ""]
        out += [md_table(p.df), ""]
        if p.note:
            out += [p.note, ""]
    for note in t.notes:
        out += [note, ""]
    if t.sources:
        out += ["<!-- source: " + "; ".join(t.sources) + " -->", ""]
    out.append(f"<!-- generated:{t.key} end -->")
    return "\n".join(out)


VERD_O = "Opus alone: correct / wrong level / wrong institution / unsure"
VERD_U = "Reviewed verdicts in place: correct / wrong level / wrong institution / unsure"
ROUTES = [
    ("first_round", "First ROR round"),
    ("offline_ror", "Offline ROR link"),
    ("local", "Local ID"),
]
PERIODS = ["2016-2019", "2020-2021", "2022-2023", "2024-2024", "2025-2025"]
YEARS = [str(y) for y in range(2016, 2026)]
STRATA = ["US federal", "non-US or international", "no grant recorded in PubMed"]
STRATA_LABEL = {
    "US federal": "US federal",
    "non-US or international": "Non-US or international",
    "no grant recorded in PubMed": "No grant recorded in PubMed",
    "US federal only": "US federal only",
    "US federal and other grants": "US federal and other grants",
}
VARIANT_LABEL = {
    "main": "Main",
    "s01": "s01 (2019–2025)",
    "s02": "s02 (large records excluded)",
    "s03_parent": "s03 (parent roll-up)",
    "s06_ror_only": "s06 (ROR institutions only)",
    "s07_strings": "s07 (string nodes, revised cohort)",
    "with_meeting_abstracts": "Meeting abstracts added back",
}


def reviewed_key(d: dict, blind: bool = False) -> str:
    """The score output's key for the first author's reviewed (or blind) verdicts,
    "with_<rater A>" or "with_<rater A>_blind", found by its form so that no code names him."""
    keys = [k for k in d if k.startswith("with_") and k.endswith("_blind") == blind]
    if len(keys) != 1:
        raise ValueError(f"expected one reviewed-verdict key in the score output, not {len(keys)}")
    return keys[0]


def t11_checks(inp: Inputs) -> Table:
    r = inp.score()
    ins = r["institution"]
    verdicts = ["correct", "wrong_level", "wrong_institution", "unsure"]
    weights = ins[reviewed_key(ins)]["overall_weighted"]["weights"]
    rows = []
    for key, label in ROUTES:
        o = ins["opus"]["by_stratum"][key]
        u = ins[reviewed_key(ins)]["by_stratum"][key]
        rows.append(
            {
                "Route": label,
                "Units": n(ins["route_units"][key]),
                "Weight, %": pcv(weights[key]),
                "Items": n(u["correct"]["n"]),
                VERD_O: " / ".join(n(o["counts"].get(v, 0)) for v in verdicts),
                VERD_U: " / ".join(n(u["counts"].get(v, 0)) for v in verdicts),
                "Correct, reviewed verdicts, % (95% CI)": pci(
                    u["correct"]["share"], *u["correct"]["ci95"]
                ),
                "Correct among items not called unsure, % (95% CI)": pci(
                    u["correct_excluding_unsure"]["share"], *u["correct_excluding_unsure"]["ci95"]
                ),
            }
        )
    ou, uu = ins["opus"]["overall_unweighted"], ins[reviewed_key(ins)]["overall_unweighted"]
    rows.append(
        {
            "Route": "All three routes, unweighted",
            "Units": "",
            "Weight, %": "",
            "Items": n(uu["correct"]["n"]),
            VERD_O: " / ".join(n(ou["counts"].get(v, 0)) for v in verdicts),
            VERD_U: " / ".join(n(uu["counts"].get(v, 0)) for v in verdicts),
            "Correct, reviewed verdicts, % (95% CI)": pci(
                uu["correct"]["share"], *uu["correct"]["ci95"]
            ),
            "Correct among items not called unsure, % (95% CI)": pci(
                uu["correct_excluding_unsure"]["share"], *uu["correct_excluding_unsure"]["ci95"]
            ),
        }
    )
    a = pd.DataFrame(rows)

    gate = ins["gate"]
    wrows = []
    for label, est, g in [
        (
            "Opus, with the first author's reviewed verdicts on his 50 items (the gate)",
            ins[reviewed_key(ins)]["overall_weighted"],
            gate[reviewed_key(gate)],
        ),
        (
            "Opus, with the first author's blind verdicts on his 50 items",
            ins[reviewed_key(ins, blind=True)],
            None,
        ),
        ("Opus alone", ins["opus"]["overall_weighted"], gate["opus"]),
    ]:
        wrows.append(
            {
                "Verdicts": label,
                "Items": n(est["n"]),
                "Weighted correct, % (95% CI)": pci(est["share"], *est["ci95"]),
                "Effective sample size": dec(est["n_effective"], 1),
                "Target of 95% met": yesno(g["met"]) if g else "not assessed",
            }
        )
    b = pd.DataFrame(wrows)

    arows = []
    for label, ag in [
        ("Blind", ins["agreement_blind"]),
        (
            f"After review ({len(ins['revised_after_review'])} verdicts changed)",
            ins["agreement"]["verdict"],
        ),
    ]:
        arows.append(
            {
                "First author vs Opus, his 50 items": label,
                "n": n(ag["n"]),
                "Agree": n(ag["agree"]),
                "% (95% CI)": pci(ag["agreement"], *ag["agreement_ci95"]),
                "Gwet's AC1 (95% CI)": vci(ag["ac1"], *ag["ac1_ci95"], 2),
                "κ (95% CI)": vci(ag["kappa"], *ag["kappa_ci95"], 2),
                "Most frequent verdict, % of all verdicts": f"{ag['dominant']['verdict']}, "
                f"{pcv(ag['dominant']['share'], 0)}",
                "κ uninformative": yesno(ag["kappa_uninformative"]),
            }
        )
    c = pd.DataFrame(arows)

    crows = []
    for label, ag in [
        ("Blind", ins["agreement_blind"]),
        ("After review", ins["agreement"]["verdict"]),
    ]:
        for ov in verdicts:
            row = {"Comparison": label, "Opus verdict": ov.replace("_", " ")}
            for uv in verdicts:
                row[f"First author: {uv.replace('_', ' ')}"] = n(ag["confusion"][ov][uv])
            crows.append(row)
    d = pd.DataFrame(crows)

    erows = []
    cv = list(r["country"]["agreement"]["confusion"].keys())
    fv = list(r["funder"]["agreement"]["confusion"].keys())

    def check_row(label: str, block: dict, cats: list[str]) -> dict:
        counts = block["counts"]
        return {
            "Check": label,
            "Items": n(block["correct"]["n"]),
            "Opus verdicts": "; ".join(
                f"{c.replace('_', ' ')} {n(counts.get(c, 0))}" for c in cats
            ),
            "Correct, % (95% CI)": pci(block["correct"]["share"], *block["correct"]["ci95"]),
        }

    erows.append(check_row("Country labels, units drawn at random", r["country"]["opus"], cv))
    erows.append(
        check_row(
            "Funding categories, grant-bearing publications drawn at random",
            r["funder"]["opus"],
            fv,
        )
    )
    for lab, blk in r["funder"]["opus_by_label"].items():
        erows.append(check_row(f"Funding categories: labeled {lab}", blk, fv))
    e = pd.DataFrame(erows)

    return Table(
        key="si11",
        heading="### Supplementary Table 11. The checks of institution, country and funder labels",
        parts=[
            Part(
                "si11a_institution_by_route",
                "a. Institution assignments by route (300 items, 100 per route)",
                a,
            ),
            Part(
                "si11b_institution_weighted",
                "b. Correctness weighted by each route's share of units",
                b,
            ),
            Part(
                "si11c_human_agreement",
                "c. The first author against Opus on his 50 institution items",
                c,
            ),
            Part(
                "si11d_human_confusion",
                "d. Verdicts of the first author (columns) against "
                "Opus (rows) on his 50 institution items",
                d,
            ),
            Part(
                "si11e_country_funder",
                "e. Country and funder checks (Opus only; no human check on the lean path)",
                e,
            ),
        ],
        notes=[
            "Unsure counts as not correct. The weighted interval is the Wilson interval at the "
            "Korn–Graubard effective sample size. Weights are each route's units over the units "
            "of the three routes; the units matched directly by a ROR ID in their text and those "
            f"with no identifiable institution ({n(ins['routes_outside_the_draw']['direct_id'])} "
            f"and {n(ins['routes_outside_the_draw']['not_identifiable'])}) lie outside the draw. "
            "The first author's verdict stands where it differs from Opus's. κ is named "
            "uninformative when one verdict makes up 90% or more of the verdicts; read the counts "
            "and AC1. False merges and false splits are kept in the score output and not reported "
            "(Supplementary Table 28, row 27).",
        ],
        sources=[
            f"{SCORE_REL} (institution: opus, with_<rater A>, with_<rater A>_blind, "
            "agreement_blind, agreement, gate, route_units; country; funder)"
        ],
    )


def t15_country(inp: Inputs, cn: dict[str, str]) -> Table:
    g = inp.csv("a10_funding/grant_reporting_by_country.csv")
    tr = inp.json("a10_funding/grant_reporting_trend.json")["publication"]
    order = list(dict.fromkeys(g["country_code"]))
    rows = []
    for code in order:
        row = {"Country": cn.get(code, code)}
        p = g[(g.family == "pooled") & (g.country_code == code)].iloc[0]
        row["Publications, 2016–2025"] = n(p["n"])
        row["With a grant"] = n(p["n_with_grant"])
        row["%, 2016–2025 (95% CI)"] = pci(p["share"], p["share_lo"], p["share_hi"])
        for w in PERIODS:
            q = g[(g.family == "period") & (g.window == w) & (g.country_code == code)]
            row[f"%, {wl(w)}"] = pcv(q.iloc[0]["share"]) if len(q) else ""
        rows.append(row)
    a = pd.DataFrame(rows)
    trend = (
        f"Any grant recorded, 2016–2025 (publication series, {n(tr['n_publications'])} "
        f"publications, {n(tr['n_with_indicator'])} with a grant): odds ratio per year "
        f"{dec(tr['odds_ratio_per_year'], 3)} (95% CI {rng(tr['ci_low'], tr['ci_high'], 3)}; "
        f"log odds {sgn(tr['log_odds_slope'], 3)}); percentile bootstrap over publications, "
        f"{n(tr['n_boot'])} resamples."
    )
    return Table(
        key="si15_country",
        heading="",
        parts=[
            Part(
                "si15b_grant_reporting_by_country",
                "b. Grant reporting by the publications' own countries (publication series; a "
                "publication counts for each of its countries)",
                a,
                trend,
            )
        ],
        sources=[
            f"{RUN_REL}/a10_funding/grant_reporting_by_country.csv; "
            f"{RUN_REL}/a10_funding/grant_reporting_trend.json"
        ],
    )


def t16_counts(inp: Inputs) -> Table:
    ac = inp.csv("a1_a2_counts/annual_counts.csv")
    cov = inp.csv("a1_a2_counts/affiliation_coverage_by_year.csv")
    per = inp.csv("a1_a2_counts/periods.csv")
    win = inp.csv("a2_structure/windows.csv")
    gr = inp.json("a1_a2_counts/growth.json")
    us = inp.json("a9_geography/us_growth.json")
    m = ac.merge(cov, on="year", how="left", validate="one_to_one")
    if not (m["publications"] == m["publication_series"]).all():
        raise SystemExit("affiliation coverage denominator is not the publication series")
    a = pd.DataFrame(
        {
            "Year": m["year"],
            "Publication series": m["publication_series"].map(n),
            "Network series": m["network_series"].map(n),
            "Meeting abstracts (flagged)": m["meeting_abstracts_flagged"].map(n),
            "Retracted (flagged)": m["retracted_flagged"].map(n),
            "Preprints, publication series only": m["preprints_publication_series_only"].map(n),
            "More than one affiliation, n": m["n_multi"].map(n),
            "More than one affiliation, % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(m["share_multi"], m["multi_lo"], m["multi_hi"], strict=True)
            ],
        }
    )
    pw = win[(win.family == "period") & (win.variant == "main") & win.stratum.isna()].set_index(
        "window"
    )
    b = pd.DataFrame(
        {
            "Period": per["period"].map(wl),
            "Network series": per["network_series"].map(n),
            "Publication series": per["publication_series"].map(n),
            "Network publications with an identified institution": [
                n(pw.loc[w, "n_rows"]) for w in per["period"]
            ],
            "Size-matched m": [n(pw.loc[w, "m"]) for w in per["period"]],
        }
    )
    rows = []
    for label, g in [
        ("All publications", gr),
        ("United States, whole counting", us["whole"]),
        ("United States, fractional counting", us["fractional"]),
    ]:
        rows.append(
            {
                "Series (publication series, 2016–2025)": label,
                "Annual growth, % (95% CI)": pci(
                    g["annual_growth"], g["annual_growth_ci_low"], g["annual_growth_ci_high"]
                ),
                "Doubling time, years": dec(g["doubling_years"], 1),
                "Years": n(g["n_years"]),
            }
        )
    c = pd.DataFrame(rows)
    return Table(
        key="si16",
        heading="### Supplementary Table 16. Annual publication counts 1988–2025, growth "
        "2016–2025 and affiliation coverage by year",
        parts=[
            Part(
                "si16a_annual_counts",
                "a. Annual counts and the share of publications listing "
                "more than one affiliation (publication series)",
                a,
            ),
            Part("si16b_periods", "b. The five count-balanced periods", b),
            Part(
                "si16c_growth",
                "c. Log-linear growth of annual counts",
                c,
                "Growth is exp(slope) − 1 of a least-squares fit of log annual counts on year, "
                "with a t-based 95% interval (8 degrees of freedom).",
            ),
        ],
        sources=[
            f"{RUN_REL}/a1_a2_counts/annual_counts.csv, affiliation_coverage_by_year.csv, "
            "periods.csv and growth.json; a2_structure/windows.csv (m); "
            "a9_geography/us_growth.json"
        ],
    )


def t17_missingness(inp: Inputs, names: dict[str, str], cn: dict[str, str]) -> Table:
    my = inp.csv("domain_composition/missingness_by_year.csv")
    a = pd.DataFrame(
        {
            "Year": my["year"].map(wl),
            "Unique units": my["unique_units"].map(n),
            "V23, % of units": my["share_v23_unique_units"].map(pcv),
            "Procedural, % of units": [pcv(x, 2) for x in my["share_procedural_unique_units"]],
            "Unit occurrences": my["occurrences"].map(n),
            "V23, % of occurrences": my["share_v23_occurrences"].map(pcv),
            "Publications": my["publications"].map(n),
            "With no domain unit, % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(
                    my["share_no_domain_unit"],
                    my["no_domain_unit_lo"],
                    my["no_domain_unit_hi"],
                    strict=True,
                )
            ],
            "With any V23 unit, % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(
                    my["share_any_v23_unit"],
                    my["any_v23_unit_lo"],
                    my["any_v23_unit_hi"],
                    strict=True,
                )
            ],
        }
    )
    it = inp.csv("domain_composition/missingness_by_institution_type.csv")
    it = it[(it.table == "primary_type") & (it.basis == "units")]
    b = pd.DataFrame(
        {
            "Institution type (ROR primary type)": it["group"],
            "Units, 2016–2025": it["n"].map(n),
            "V23, n": it["n_v23"].map(n),
            "V23, % (95% CI)": [
                pci(x, lo, hi) if v > 0 else ""
                for x, lo, hi, v in zip(
                    it["share_v23"], it["share_v23_lo"], it["share_v23_hi"], it["n"], strict=True
                )
            ],
            "V23 or procedural, % (95% CI)": [
                pci(x, lo, hi) if v > 0 else ""
                for x, lo, hi, v in zip(
                    it["share_not_domain"],
                    it["share_not_domain_lo"],
                    it["share_not_domain_hi"],
                    it["n"],
                    strict=True,
                )
            ],
        }
    )
    mc = inp.csv("domain_composition/missingness_by_country.csv")
    mc = mc[mc.basis == "units"]
    c = pd.DataFrame(
        {
            "Country": mc["group"].map(lambda g: cn.get(g, g)),
            "Units, 2016–2025": mc["n"].map(n),
            "V23, % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(
                    mc["share_v23"], mc["share_v23_lo"], mc["share_v23_hi"], strict=True
                )
            ],
            "V23 or procedural, % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(
                    mc["share_not_domain"],
                    mc["share_not_domain_lo"],
                    mc["share_not_domain_hi"],
                    strict=True,
                )
            ],
        }
    )
    cs = inp.csv("domain_composition/code_share_by_year.csv")
    cs = cs[cs.basis == "occurrences"]
    cols = ["1988-2015"] + YEARS + ["2016-2025"]
    rows = []
    for code in dict.fromkeys(cs["code"]):
        row = {"Code": code, "Domain": names.get(code, code)}
        for y in cols:
            v = cs[(cs.code == code) & (cs.year == y)]
            row[wl(y)] = pcv(v.iloc[0]["share"]) if len(v) else ""
        rows.append(row)
    tot = {"Code": "", "Domain": "Unit occurrences (denominator)"}
    for y in cols:
        tot[wl(y)] = n(cs[cs.year == y]["total"].iloc[0])
    rows.append(tot)
    d = pd.DataFrame(rows)
    dc = inp.csv("domain_composition/fig3b_domain_counts.csv")
    dc = dc[dc.window == "2016-2025"]
    e = pd.DataFrame(
        {
            "Code": dc["code"],
            "Domain": dc["code"].map(lambda c: names.get(c, c)),
            "Distinct units": dc["unique_units"].map(n),
            "Unit occurrences": dc["occurrences"].map(n),
            "Publications": dc["publications"].map(n),
        }
    )
    return Table(
        key="si17",
        heading="### Supplementary Table 17. Residual missingness of domains by year, country and "
        "institution type, and domain composition",
        parts=[
            Part(
                "si17a_missingness_by_year",
                "a. Units coded Unit not specified (V23) or left in a "
                "procedural state, and publications without a domain unit, by publication year",
                a,
            ),
            Part(
                "si17b_missingness_by_institution_type",
                "b. By institution type, units of 2016–2025",
                b,
            ),
            Part(
                "si17c_missingness_by_country",
                "c. By country (the ten leading countries), units of 2016–2025",
                c,
            ),
            Part(
                "si17d_code_share_by_year",
                "d. Domain composition: share of unit occurrences by code and year, %",
                d,
            ),
            Part(
                "si17e_domain_counts",
                "e. Domain counts, 2016–2025: distinct units, unit occurrences and publications "
                "by code (the counts shown as bars in submitted Fig. 3b)",
                e,
                "A publication counts once under each code among its units, so the publication "
                "counts do not add up to the number of publications.",
            ),
        ],
        notes=[
            "Procedural states are Unresolved (not resolvable after adjudication) and "
            "Unclassified (no completed label); neither is a domain. Units with a local "
            "institution ID or with no identifiable institution have no ROR type and are listed "
            "as their own rows in part b."
        ],
        sources=[
            f"{RUN_REL}/domain_composition/missingness_by_year.csv, "
            "missingness_by_institution_type.csv (primary_type, units), "
            "missingness_by_country.csv (units), code_share_by_year.csv (occurrences) and "
            f"fig3b_domain_counts.csv (window 2016-2025); code names: {CODES_REL}"
        ],
    )


NET_ROWS: list[tuple[str, str, Callable[[pd.Series], str]]] = [
    (
        "Publications in the network series",
        "n_publications_network_series",
        lambda r: n(r["n_publications_network_series"]),
    ),
    (
        "Publications with no identified institution",
        "n_publications_no_institution",
        lambda r: n(r["n_publications_no_institution"]),
    ),
    ("Publications with an identified institution", "n_rows", lambda r: n(r["n_rows"])),
    ("Publications with one institution (k = 1)", "n_rows_k1", lambda r: n(r["n_rows_k1"])),
    (
        "Publications with two or more institutions",
        "n_rows_k2plus",
        lambda r: n(r["n_rows_k2plus"]),
    ),
    ("Institutions", "n_institutions", lambda r: n(r["n_institutions"])),
    (
        "Isolates, n (%)",
        "n_isolates",
        lambda r: f"{n(r['n_isolates'])} ({pcv(r['isolate_share'])})",
    ),
    ("Edges (institution pairs)", "n_edges", lambda r: n(r["n_edges"])),
    ("Density", "density", lambda r: dec(r["density"], 4)),
    (
        "Partners per institution, mean / median",
        "mean_partners",
        lambda r: f"{dec(r['mean_partners'], 1)} / {dec(r['median_partners'], 0)}",
    ),
    ("Partners, maximum", "max_partners", lambda r: n(r["max_partners"])),
    (
        "Strength, mean / median",
        "mean_strength",
        lambda r: f"{dec(r['mean_strength'], 2)} / {dec(r['median_strength'], 0)}",
    ),
    ("Connected components", "n_components", lambda r: n(r["n_components"])),
    (
        "Components with two or more institutions",
        "n_components_multi",
        lambda r: n(r["n_components_multi"]),
    ),
    (
        "Of these, ties all from one publication, n (%)",
        "n_single_publication_components",
        lambda r: (
            f"{n(r['n_single_publication_components'])} "
            f"({pcv(r['single_publication_component_share'])})"
        ),
    ),
    ("Largest component, institutions", "lcc_size", lambda r: n(r["lcc_size"])),
    ("Largest component, % of all institutions", "lcc_share", lambda r: pcv(r["lcc_share"])),
    (
        "Largest component, % of institutions with a partner",
        "lcc_share_connected",
        lambda r: pcv(r["lcc_share_connected"]),
    ),
    (
        "Second component, institutions",
        "second_component_size",
        lambda r: n(r["second_component_size"]),
    ),
    (
        "Pairs linked on two or more publications, %",
        "repeat_edge_share",
        lambda r: pcv(r["repeat_edge_share"]),
    ),
    ("Transitivity (binary)", "transitivity", lambda r: dec(r["transitivity"], 3)),
    (
        "Mean local clustering",
        "mean_local_clustering",
        lambda r: dec(r["mean_local_clustering"], 3),
    ),
    (
        "Units with no identified institution",
        "n_units_unidentified",
        lambda r: n(r["n_units_unidentified"]),
    ),
    (
        "Publications with such a unit",
        "n_publications_with_unidentified",
        lambda r: n(r["n_publications_with_unidentified"]),
    ),
]

NULL_LABEL = {
    "lcc_share": "Largest component, % of all institutions",
    "n_components": "Connected components",
    "transitivity": "Transitivity",
    "n_components_multi": "Components with two or more institutions",
    "lcc_share_connected": "Largest component, % of institutions with a partner",
    "isolate_share": "Isolates, %",
    "mean_partners": "Partners per institution, mean",
    "repeat_edge_share": "Pairs linked on two or more publications, %",
    "mean_local_clustering": "Mean local clustering",
}
SHARE_METRICS = {"lcc_share", "lcc_share_connected", "isolate_share", "repeat_edge_share"}


def fmt_metric(metric: str, v: object) -> str:
    if isna(v):
        return ""
    if metric in SHARE_METRICS:
        return pcv(v)
    if metric in {"n_components", "n_components_multi", "n_institutions"}:
        return dec(v, 0) if float(v).is_integer() else dec(v, 1)
    if metric == "mean_partners":
        return dec(v, 2)
    return dec(v, 3)


def fmt_band(metric: str, lo: object, hi: object) -> str:
    if metric in SHARE_METRICS:
        return rng(lo, hi, 1, 100)
    if metric in {"n_components", "n_components_multi"}:
        return rng(lo, hi, 0)
    if metric == "mean_partners":
        return rng(lo, hi, 2)
    return rng(lo, hi, 3)


def null_rows(d: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for _, r in d.iterrows():
        rows.append(
            {
                "Window": wl(r["window"]),
                "Metric": NULL_LABEL[r["metric"]],
                "Status": r["role"],
                "Observed": fmt_metric(r["metric"], r["observed"]),
                "Null mean (SD)": f"{fmt_metric(r['metric'], r['null_mean'])} "
                f"({fmt_metric(r['metric'], r['null_sd'])})",
                "Null 2.5th–97.5th percentile": fmt_band(r["metric"], r["band_lo"], r["band_hi"]),
                "Position": position(r["observed"], r["band_lo"], r["band_hi"]),
                "z": sgn(r["z"], 1),
                "Observed / expected": dec(r["observed_over_expected"], 2),
                "Empirical p (two-sided)": dec(r["p_two_sided"], 3),
                "Chain halves, relative difference": dec(r["half_difference_relative"], 4),
            }
        )
    return pd.DataFrame(rows)


def t18_network(inp: Inputs) -> Table:
    nw = inp.csv("a3_network/network_by_window.csv")
    cols = [("period", w, "main") for w in PERIODS] + [("pooled", "2016-2025", "main")]
    cols += [
        ("period", "2016-2019", "with_meeting_abstracts"),
        ("pooled", "2016-2025", "with_meeting_abstracts"),
    ]
    rows = []
    for label, _key, f in NET_ROWS:
        row = {"Measure": label}
        for fam, w, var in cols:
            r = nw[(nw.family == fam) & (nw.window == w) & (nw.variant == var)].iloc[0]
            head = wl(w) if var == "main" else f"{wl(w)}, with meeting abstracts"
            row[head] = f(r)
        rows.append(row)
    a = pd.DataFrame(rows)
    nl = inp.csv("a4_null/null_by_window.csv")
    main_all = nl[(nl.variant == "main") & (nl.null_rows == "all")]
    s01_2019 = nl[(nl.variant == "s01") & (nl.window == "2019") & (nl.null_rows == "all")]
    b = null_rows(pd.concat([main_all, s01_2019]))
    c = null_rows(nl[(nl.variant == "main") & (nl.null_rows == "k2plus")])
    ch = inp.csv("a4_null/chains_by_window.csv")
    ch = ch[ch.variant.isin(["main", "s01"])]
    e = pd.DataFrame(
        {
            "Window": ch["window"].map(wl),
            "Variant": ch["variant"].map(VARIANT_LABEL),
            "Null rows": ch["null_rows"],
            "Publications in the chain": ch["n_chain_rows"].map(n),
            "Burn-in trades": ch["burn_in_trades"].map(n),
            "Trades between samples": ch["thin_trades"].map(n),
            "Trades, total": ch["n_trades"].map(n),
            "Largest relative difference, chain halves": ch["largest_half_difference"].map(
                lambda v: dec(v, 4)
            ),
        }
    )
    return Table(
        key="si18",
        heading="### Supplementary Table 18. Institution network metrics by window, with the "
        "curveball null model for the five periods and the s01 windows",
        parts=[
            Part(
                "si18a_network_by_window",
                "a. Fractionally counted institution networks: the "
                "five periods, the pooled window, and the main network with the four meeting "
                "abstracts added back",
                a,
            ),
            Part(
                "si18b_null_all",
                "b. Observed metrics against the curveball null (1,000 samples "
                "per window; all network-series publications with an institution)",
                b,
                "The s01 windows 2020–2021, 2022–2023, 2024 and 2025 are the periods above, with "
                "identical results; only the 2019 window of s01 is added.",
            ),
            Part(
                "si18c_null_k2plus",
                "c. The second null, on multi-institution publications only "
                "(institutions that publish only alone kept as isolates)",
                c,
            ),
            Part("si18d_null_chains", "d. Curveball chains", e),
        ],
        notes=[
            "Position: the observed value below, inside or above the null's 2.5th–97.5th "
            "percentile band. A value is called above or below the null only from the band and "
            "the empirical p; z is a descriptive distance. Status: decided metrics were fixed "
            "in the protocol before results, proposed ones were added as written. The string "
            "network as submitted (s07) is in Supplementary Table 27e."
        ],
        sources=[
            f"{RUN_REL}/a3_network/network_by_window.csv; a4_null/null_by_window.csv; "
            "a4_null/chains_by_window.csv"
        ],
    )


def t19_structure(inp: Inputs) -> Table:
    win = inp.csv("a2_structure/windows.csv")
    win = win[
        win.stratum.isna()
        & win.family.isin(["period", "year", "rolling", "s01"])
        & win.variant.isin(["main", "s01"])
    ]
    a = pd.DataFrame(
        {
            "Family": win["family"],
            "Window": win["window"].map(wl),
            "Publications with an institution": win["n_rows"].map(n),
            "m": win["m"].map(n),
            "Sampling fraction, %": win["sampling_fraction"].map(pcv),
            "Draws": win["n_repeats"].map(n),
        }
    )
    nw = inp.csv("a3_network/network_by_window.csv")
    sub = nw[nw.family.isin(["year", "rolling"]) & (nw.variant == "main")]
    b = pd.DataFrame(
        {
            "Family": sub["family"],
            "Window": sub["window"].map(wl),
            "Publications with an institution": sub["n_rows"].map(n),
            "Institutions": sub["n_institutions"].map(n),
            "Components": sub["n_components"].map(n),
            "Largest component, %": sub["lcc_share"].map(pcv),
            "Largest component, % of connected": sub["lcc_share_connected"].map(pcv),
            "Transitivity": sub["transitivity"].map(lambda v: dec(v, 3)),
            "Partners, mean": sub["mean_partners"].map(lambda v: dec(v, 1)),
        }
    )
    ss = inp.csv("a2_structure/subsample_summary.csv")
    metrics = [
        ("n_institutions", "Institutions"),
        ("n_components", "Components"),
        ("lcc_share", "Largest component, %"),
        ("lcc_share_connected", "Largest component, % of connected"),
        ("transitivity", "Transitivity"),
        ("isolate_share", "Isolates, %"),
        ("mean_partners", "Partners, mean"),
    ]
    rows = []
    keys = ss[ss.variant.isin(["main", "s01"])][["family", "window", "variant", "m"]]
    for _, k in keys.drop_duplicates().iterrows():
        g = ss[(ss.family == k.family) & (ss.window == k.window) & (ss.variant == k.variant)]
        row = {"Family": k.family, "Window": wl(k.window), "m": n(k.m)}
        for met, lab in metrics:
            r = g[g.metric == met].iloc[0]
            if met in SHARE_METRICS:
                row[lab] = pci(r["mean"], r["p2_5"], r["p97_5"])
            elif met in {"n_institutions", "n_components"}:
                row[lab] = f"{dec(r['mean'], 0)} ({rng(r['p2_5'], r['p97_5'], 0)})"
            elif met == "mean_partners":
                row[lab] = vci(r["mean"], r["p2_5"], r["p97_5"], 1)
            else:
                row[lab] = vci(r["mean"], r["p2_5"], r["p97_5"], 3)
        rows.append(row)
    c = pd.DataFrame(rows)
    sd = inp.csv("a2_structure/subsample_differences.csv")
    sd = sd[sd.variant.isin(["main", "s01"])]
    rows = []
    for _, k in sd[["family", "window_from", "window_to"]].drop_duplicates().iterrows():
        g = sd[
            (sd.family == k.family)
            & (sd.window_from == k.window_from)
            & (sd.window_to == k.window_to)
        ]

        def one(met: str, scale: float, d: int, g: pd.DataFrame = g) -> str:
            r = g[g.metric == met].iloc[0]
            return (
                f"{sgn(r['mean_difference'] * scale, d)} "
                f"({rng(r['p2_5'], r['p97_5'], d, scale, True)})"
            )

        rows.append(
            {
                "Family": k.family,
                "From": wl(k.window_from),
                "To": wl(k.window_to),
                "Largest component, points": one("lcc_share", 100, 1),
                "Largest component, % of connected, points": one("lcc_share_connected", 100, 1),
                "Transitivity": one("transitivity", 1, 3),
                "Components": one("n_components", 1, 1),
            }
        )
    d = pd.DataFrame(rows)
    return Table(
        key="si19",
        heading="### Supplementary Table 19. Structural checks: single years, two-year rolling "
        "windows and size-matched subsamples",
        parts=[
            Part(
                "si19a_windows",
                "a. Windows and subsample size m (90% of the smallest window "
                "of each family, rounded down to two significant figures)",
                a,
            ),
            Part(
                "si19b_years_rolling",
                "b. Full networks of single years and two-year rolling windows",
                b,
            ),
            Part(
                "si19c_size_matched",
                "c. Size-matched subsamples: mean over 1,000 draws (2.5th–97.5th percentile)",
                c,
            ),
            Part(
                "si19d_differences",
                "d. Differences between windows at a common size: mean of "
                "the draw-by-draw differences (2.5th–97.5th percentile)",
                d,
            ),
        ],
        notes=[
            "The percentiles of the size-matched draws describe each metric at a common size; "
            "they are not confidence intervals for the full-window value, and their widths are "
            "not compared across windows because the sampling fraction differs. The s02, s03 "
            "and s06 variants are summarized in Supplementary Table 27."
        ],
        sources=[
            f"{RUN_REL}/a2_structure/windows.csv, subsample_summary.csv and "
            "subsample_differences.csv; a3_network/network_by_window.csv (year, rolling)"
        ],
    )


def t20_participation(inp: Inputs) -> Table:
    tb = inp.csv("a7_participation/tiers_by_window.csv")
    rows = []
    for fam, var in [
        ("period", "main"),
        ("pooled", "main"),
        ("s01", "s01"),
        ("period", "s06_ror_only"),
        ("pooled", "s06_ror_only"),
    ]:
        g = tb[(tb.family == fam) & (tb.variant == var)]
        for w in dict.fromkeys(g["window"]):
            for tier in dict.fromkeys(g["tier"]):
                full = g[(g.window == w) & (g.tier == tier) & (g.basis == "full")].iloc[0]
                sm = g[(g.window == w) & (g.tier == tier) & (g.basis == "size_matched")]
                rows.append(
                    {
                        "Family": "Pooled"
                        if (fam, var) == ("pooled", "main")
                        else VARIANT_LABEL[var],
                        "Window": wl(w),
                        "Tier (distinct partners)": dash(tier),
                        "Institutions": n(full["n_institutions"]),
                        "Full window, %": pcv(full["share"]),
                        "Size-matched, % (2.5th–97.5th)": pci(
                            sm.iloc[0]["share"], sm.iloc[0]["p2_5"], sm.iloc[0]["p97_5"]
                        )
                        if len(sm)
                        else "",
                        "m": n(sm.iloc[0]["m"]) if len(sm) else "",
                    }
                )
    a = pd.DataFrame(rows)
    rt = inp.csv("a7_participation/retention.csv")
    rt = rt[rt.variant.isin(["main", "s01", "s06_ror_only"])]
    rows = []
    for _, r in rt.iterrows():
        sm = r["basis"] == "size_matched"

        def cell(col: str, r: pd.Series = r, sm: bool = sm) -> str:
            if sm:
                return pci(r[col], r[f"{col}_p2_5"], r[f"{col}_p97_5"])
            return pcv(r[col])

        rows.append(
            {
                "Variant": VARIANT_LABEL[r["variant"]],
                "From": wl(r["window_from"]),
                "To": wl(r["window_to"]),
                "Basis": "size-matched (m = " + n(r["m"]) + ")" if sm else "full",
                "Institutions, from / to / both": f"{dec(r['n_from'], 0 if not sm else 1)} / "
                f"{dec(r['n_to'], 0 if not sm else 1)} / "
                f"{dec(r['n_both'], 0 if not sm else 1)}",
                "Retention, %": cell("retention"),
                "Exit, %": cell("exit"),
                "Entry, %": cell("entry"),
                "New since " + "first window, %": cell("new_since_2016"),
                "First window": str(r["new_since_year"]),
            }
        )
    b = pd.DataFrame(rows)
    tt = inp.csv("a7_participation/tier_transitions.csv")
    states = list(dict.fromkeys(tt["state_from"]))
    rows = []
    for (wf, wt), g in tt.groupby(["window_from", "window_to"], sort=False):
        for s in states:
            row = {"Periods": f"{wl(wf)} → {wl(wt)}", "Tier in the first period": dash(s)}
            for s2 in states:
                v = g[(g.state_from == s) & (g.state_to == s2)]
                row[f"→ {dash(s2)}"] = n(v.iloc[0]["n_institutions"]) if len(v) else ""
            rows.append(row)
    c = pd.DataFrame(rows)
    return Table(
        key="si20",
        heading="### Supplementary Table 20. Participation tiers on fixed thresholds, retention "
        "and entry between consecutive periods, and tier transitions",
        parts=[
            Part("si20a_tiers", "a. Institutions by tier of distinct partners", a),
            Part(
                "si20b_retention",
                "b. Retention, exit and entry between consecutive windows",
                b,
                "Retention: share of the first window's institutions present in the next; exit: "
                "its complement; entry: share of the next window's institutions absent from the "
                "first; new: share absent from every window since the first window named. "
                "Size-matched values are means over paired draws with their 2.5th–97.5th "
                "percentiles.",
            ),
            Part(
                "si20c_transitions",
                "c. Tier transitions between consecutive periods "
                "(institutions; Absent: not present in that period)",
                c,
            ),
        ],
        sources=[
            f"{RUN_REL}/a7_participation/tiers_by_window.csv, retention.csv and "
            "tier_transitions.csv"
        ],
    )


def t21_within_between(inp: Inputs) -> Table:
    pb = inp.csv("a13_within_between/pairs_by_window.csv")

    def share(r: pd.Series, k: str) -> str:
        return pci(r[f"share_with_{k}"], r[f"share_with_{k}_lo"], r[f"share_with_{k}_hi"])

    def wshare(r: pd.Series, k: str) -> str:
        return pci(
            r[f"weight_share_{k}"], r[f"weight_share_{k}_boot_lo"], r[f"weight_share_{k}_boot_hi"]
        )

    def rowfor(r: pd.Series) -> dict:
        return {
            "Eligible publications": n(r["n_eligible"]),
            "With a within pair, % (95% CI)": share(r, "within"),
            "With a between pair, % (95% CI)": share(r, "between"),
            "With both, % (95% CI)": share(r, "both"),
            "With a within pair of two domains, % (95% CI)": share(r, "within_cross_domain"),
            "Tie weight within, % (95% CI)": wshare(r, "within"),
            "Tie weight between, % (95% CI)": wshare(r, "between"),
            "Tie weight unknown, % (95% CI)": wshare(r, "unknown"),
        }

    main = pb[(pb.variant == "main") & (pb.group_kind == "all")]
    a = pd.DataFrame(
        [
            {"Family": r["family"], "Window": wl(r["window"]), **rowfor(r)}
            for _, r in main.iterrows()
        ]
    )
    st = pb[(pb.variant == "main") & (pb.group_kind == "stratum")]
    b = pd.DataFrame(
        [
            {
                "Window": wl(r["window"]),
                "Funding category": STRATA_LABEL[r["group"]],
                "Eligible publications": n(r["n_eligible"]),
                "With a within pair, % (95% CI)": share(r, "within"),
                "With a between pair, % (95% CI)": share(r, "between"),
                "With both, % (95% CI)": share(r, "both"),
            }
            for _, r in st.iterrows()
        ]
    )
    var = pb[(pb.variant != "main") & (pb.group_kind == "all")]
    c = pd.DataFrame(
        [
            {
                "Variant": VARIANT_LABEL[r["variant"]],
                "Window": wl(r["window"]),
                "Eligible publications": n(r["n_eligible"]),
                "With a within pair, % (95% CI)": share(r, "within"),
                "With a between pair, % (95% CI)": share(r, "between"),
                "With both, % (95% CI)": share(r, "both"),
            }
            for _, r in var.iterrows()
        ]
    )
    tr = inp.json("a13_within_between/within_between_trend.json")
    lab = {
        "has_within": "With a within pair",
        "has_between": "With a between pair",
        "has_both": "With both",
        "has_within_cross_domain": "With a within pair of two domains",
    }
    d = pd.DataFrame(
        [
            {
                "Indicator (2016–2025)": lab[k],
                "Publications": n(v["n_publications"]),
                "With the indicator": n(v["n_with_indicator"]),
                "Odds ratio per year (95% CI)": vci(
                    v["odds_ratio_per_year"], v["ci_low"], v["ci_high"], 3
                ),
                "Log odds per year (95% CI)": vci(
                    v["log_odds_slope"], v["log_ci_low"], v["log_ci_high"], 3, True
                ),
                "Fit converged": yesno(v["converged"]),
            }
            for k, v in tr.items()
            if k in lab
        ]
    )
    sd = inp.csv("a13_within_between/same_domain_by_kind.csv")
    sd = sd[sd.family.isin(["period", "pooled"])]
    rows = []
    for w in dict.fromkeys(sd["window"]):
        wi = sd[(sd.window == w) & (sd.kind == "within")].iloc[0]
        be = sd[(sd.window == w) & (sd.kind == "between")].iloc[0]
        rows.append(
            {
                "Window": wl(w),
                "Within pairs with two domain labels": n(wi["n_labeled_pairs"]),
                "Within: same domain, % (95% CI)": pci(wi["share"], wi["share_lo"], wi["share_hi"]),
                "Between pairs with two domain labels": n(be["n_labeled_pairs"]),
                "Between: same domain, % (95% CI)": pci(
                    be["share"], be["share_lo"], be["share_hi"]
                ),
            }
        )
    e = pd.DataFrame(rows)
    stt = inp.csv("a13_within_between/submitted_ties.csv")
    f = pd.DataFrame(
        {
            "Period": stt["period"].map(wl),
            "Basis": stt["basis"].map(
                {"tie_instances": "tie instances", "distinct_edges": "distinct edges"}
            ),
            "Meeting abstracts": stt["meeting_abstracts"],
            "Ties": stt["n_total"].map(n),
            "Within one institution": stt["n_within"].map(n),
            "Between institutions": stt["n_between"].map(n),
            "Partly within": stt["n_partial"].map(n),
            "Unknown": stt["n_unknown"].map(n),
            "Within, % of all": stt["share_within"].map(pcv),
            "Within, % of classified": stt["share_within_of_classified"].map(pcv),
        }
    )
    rb = inp.json("a13_within_between/submitted_rebuild_check.json")
    rebuilt = all(v["nodes_equal"] and v["edges_equal"] and v["weights_equal"] for v in rb.values())
    idn = inp.csv("a13_within_between/institution_domain_network.csv")
    g = pd.DataFrame(
        {
            "Period": idn["window"].map(wl),
            "Nodes (institution × domain)": idn["n_institutions"].map(n),
            "Edges": idn["n_edges"].map(n),
            "Partners, mean": idn["mean_partners"].map(lambda v: dec(v, 1)),
            "Components": idn["n_components"].map(n),
            "Largest component, %": idn["lcc_share"].map(pcv),
            "Transitivity": idn["transitivity"].map(lambda v: dec(v, 3)),
        }
    )
    return Table(
        key="si21",
        heading="### Supplementary Table 21. Collaboration within and between institutions, by "
        'period, year and funding category, and the submitted "inter-institutional" ties',
        parts=[
            Part(
                "si21a_by_window",
                "a. Eligible publications (two or more distinct units) with "
                "each kind of unit pair, and shares of fractional tie weight",
                a,
            ),
            Part("si21b_by_funding", "b. By funding category", b),
            Part("si21c_variants", "c. Sensitivity variants", c),
            Part("si21d_trends", "d. Annual trends, logistic regression on a linear year term", d),
            Part(
                "si21e_same_domain", "e. Same-domain share of unit pairs with two domain labels", e
            ),
            Part(
                "si21f_submitted_ties",
                "f. The submitted string network's ties placed under the harmonized institutions",
                f,
                "The submitted 2016–2025 string networks rebuild exactly from the frozen data "
                f"(nodes, edges and weights equal in every period: {yesno(rebuilt)}). With "
                "meeting abstracts included, as submitted, the 2016–2019 network is dominated by "
                "the four meeting-abstract records; the rows without them are comparable across "
                "periods (no meeting abstract falls after 2016).",
            ),
            Part(
                "si21g_institution_domain_network",
                "g. The zoom-in network whose nodes are institution × domain pairs",
                g,
            ),
        ],
        notes=[
            "A within pair is two units of one institution; a between pair, units of two "
            "institutions; unknown, a pair with a unit of no identified institution. Each pair "
            "of a publication with n units weighs 1/(n − 1). Wilson 95% intervals for "
            "publication shares; percentile bootstrap intervals over publications (1,000 "
            "resamples) for tie-weight shares and odds ratios."
        ],
        sources=[
            f"{RUN_REL}/a13_within_between/pairs_by_window.csv, within_between_trend.json, "
            "same_domain_by_kind.csv, submitted_ties.csv, submitted_rebuild_check.json and "
            "institution_domain_network.csv"
        ],
    )


def t22_span(inp: Inputs) -> Table:
    sp = inp.csv("a5_span/span_by_year.csv")
    a = pd.DataFrame(
        {
            "Year": sp["year"].map(wl),
            "Eligible publications": sp["n_eligible"].map(n),
            "Span ≥ 2, n": sp["n_span_ge_2"].map(n),
            "Span ≥ 2, % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(
                    sp["share_span_ge_2"], sp["span_ge_2_lo"], sp["span_ge_2_hi"], strict=True
                )
            ],
            "Span ≥ 3, n": sp["n_span_ge_3"].map(n),
            "Span ≥ 3, % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(
                    sp["share_span_ge_3"], sp["span_ge_3_lo"], sp["span_ge_3_hi"], strict=True
                )
            ],
        }
    )
    ed = inp.csv("a5_span/eligible_denominator_by_year.csv")
    rules = {
        "at_least_2_units": "Two or more units (primary)",
        "at_least_1_domain_unit": "One or more domain units",
        "at_least_2_domain_units": "Two or more domain units",
        "all": "All network-series publications",
    }
    rows = []
    for y in dict.fromkeys(ed["year"]):
        g = ed[ed.year == y]
        row = {"Year": wl(y), "Network series": n(g.iloc[0]["network_series"])}
        for rk, rlab in rules.items():
            r = g[g.rule == rk].iloc[0]
            row[f"{rlab}: eligible (% of series)"] = f"{n(r['n_eligible'])} ({pcv(r['coverage'])})"
            row[f"{rlab}: span ≥ 3, %"] = pcv(r["share_span_ge_3"])
        rows.append(row)
    b = pd.DataFrame(rows)
    us = inp.csv("a6_size_units_only/strata_share_by_year.csv")
    rows = []
    for y in dict.fromkeys(us["year"]):
        row = {"Year": wl(y)}
        for s in dict.fromkeys(us["stratum"]):
            r = us[(us.year == y) & (us.stratum == s)].iloc[0]
            row[f"{dash(s)} units: n, span ≥ 3 %"] = (
                f"{n(r['n_eligible'])}, {pcv(r['share_span_ge_3'])}"
            )
        rows.append(row)
    c = pd.DataFrame(rows)
    ist = inp.csv("a6_size/institution_strata_share_by_year.csv")
    rows = []
    for y in dict.fromkeys(ist["year"]):
        row = {"Year": wl(y)}
        for s in dict.fromkeys(ist["institution_stratum"]):
            r = ist[(ist.year == y) & (ist.institution_stratum == s)].iloc[0]
            row[f"{dash(s)} institutions: n, span ≥ 3 %"] = (
                f"{n(r['n_eligible'])}, {pcv(r['share_span_ge_3'])}"
            )
        rows.append(row)
    d = pd.DataFrame(rows)
    st = inp.csv("a6_size/standardized_by_year.csv")
    su = inp.csv("a6_size_units_only/standardized_by_year.csv").set_index("year")
    e = pd.DataFrame(
        {
            "Year": st["year"],
            "Eligible publications": st["n_eligible"].map(n),
            "Crude span ≥ 3, %": st["crude_share_span_ge_3"].map(pcv),
            "Standardized, units and institutions (main), % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(
                    st["standardized_span_ge_3"], st["boot_lo"], st["boot_hi"], strict=True
                )
            ],
            "Standardized, units only, % (95% CI)": [
                pci(su.loc[y, "standardized_span_ge_3"], su.loc[y, "boot_lo"], su.loc[y, "boot_hi"])
                for y in st["year"]
            ],
        }
    )
    tm = inp.json("a6_size/trend.json")
    tu = inp.json("a6_size_units_only/trend.json")
    t1 = inp.json("a11_sensitivity/s01_2019_2025/trend.json")
    rows = []
    for lab, t in [
        ("Units and institutions (main), 2016–2025", tm),
        ("Units only, 2016–2025", tu),
        ("Units only, 2019–2025 (s01)", t1),
    ]:
        rows.append(
            {
                "Model": lab,
                "Eligible publications": n(t["n_eligible"]),
                "Year term, log odds (95% CI)": trend_year(t),
                "Odds ratio per year": dec(t["year_linear_odds_ratio"], 3),
                "Standardized, first year, %": pcv(t["standardized_first_year"]),
                "Standardized, last year, %": pcv(t["standardized_last_year"]),
                "Last minus first, points (95% CI)": trend_diff(t),
                "Fit converged / bootstrap fits not converged": (
                    f"{yesno(t['main_fit_converged'])} / {n(t['boot_not_converged'])}"
                ),
            }
        )
    f = pd.DataFrame(rows)
    lc = inp.csv("a6_size/logit_coefs.csv")
    g = pd.DataFrame(
        {
            "Model": lc["model"].map(
                {"categorical_year": "Year categorical", "linear_year": "Year linear (trend test)"}
            ),
            "Term": lc["term"],
            "Log odds (95% CI)": [
                vci(x, lo, hi, 3, True)
                for x, lo, hi in zip(lc["log_odds"], lc["boot_lo"], lc["boot_hi"], strict=True)
            ],
            "Odds ratio": lc["odds_ratio"].map(lambda v: dec(v, 3)),
        }
    )
    rd = inp.csv("a6_size/reference_size_distribution.csv")
    rows = []
    for s in dict.fromkeys(rd["stratum"]):
        row = {"Units": dash(s)}
        for k in dict.fromkeys(rd["institution_stratum"]):
            r = rd[(rd.stratum == s) & (rd.institution_stratum == k)].iloc[0]
            row[f"{dash(k)} institutions, n (%)"] = f"{n(r['n'])} ({pcv(r['share'])})"
        rows.append(row)
    h = pd.DataFrame(rows)
    ss = inp.csv("a5_span/state_shares_by_year.csv")
    i = pd.DataFrame(
        {
            "Year": ss["year"].map(wl),
            "Unit occurrences": ss["occurrences"].map(n),
            "V23, % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(ss["share_v23"], ss["v23_lo"], ss["v23_hi"], strict=True)
            ],
            "Procedural, %": [pcv(x, 2) for x in ss["share_procedural"]],
            "Eligible publications": ss["n_eligible"].map(n),
            "With any V23 unit, % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(
                    ss["share_papers_any_v23"],
                    ss["papers_any_v23_lo"],
                    ss["papers_any_v23_hi"],
                    strict=True,
                )
            ],
        }
    )
    return Table(
        key="si22",
        heading="### Supplementary Table 22. Interdisciplinarity per publication by size stratum, "
        "and annual size-standardized estimates",
        parts=[
            Part(
                "si22a_span_by_year",
                "a. Domain span of eligible publications (two or more distinct units), by year",
                a,
            ),
            Part(
                "si22b_eligibility", "b. Coverage and span under alternative eligibility rules", b
            ),
            Part(
                "si22c_by_unit_stratum",
                "c. Span ≥ 3 by stratum of distinct units",
                c,
                "A publication with two units cannot span three domains, so that stratum is zero "
                "by construction and enters the standardization with probability zero.",
            ),
            Part(
                "si22d_by_institution_stratum", "d. Span ≥ 3 by stratum of distinct institutions", d
            ),
            Part(
                "si22e_standardized",
                "e. Annual shares spanning three or more domains, crude and "
                "standardized to the pooled 2016–2025 distribution",
                e,
            ),
            Part(
                "si22f_trend",
                "f. Trend: linear year term and the standardized difference, last year minus first",
                f,
            ),
            Part(
                "si22g_coefficients",
                "g. Logistic model of span ≥ 3, units and institutions "
                "(main); reference levels 2016, 3–4 units, 0–1 institutions",
                g,
            ),
            Part(
                "si22h_reference_distribution",
                "h. Reference distribution of the "
                "standardization (pooled 2016–2025 eligible publications)",
                h,
            ),
            Part(
                "si22i_state_shares",
                "i. Unit not specified (V23) and procedural states among "
                "the units of eligible publications",
                i,
            ),
        ],
        notes=[
            "Intervals of standardized shares, differences and coefficients are percentile "
            "bootstrap intervals over publications (1,000 resamples, seed 20261210); intervals "
            "of crude shares are Wilson intervals. Version 2.1 has more domains than version 1, "
            "so levels are not compared across codebooks."
        ],
        sources=[
            f"{RUN_REL}/a5_span/span_by_year.csv, eligible_denominator_by_year.csv and "
            "state_shares_by_year.csv; a6_size/ (institution_strata_share_by_year.csv, "
            "standardized_by_year.csv, trend.json, logit_coefs.csv, "
            "reference_size_distribution.csv); a6_size_units_only/ (strata_share_by_year.csv, "
            "standardized_by_year.csv, trend.json); a11_sensitivity/s01_2019_2025/trend.json"
        ],
    )


def t23_mixing(inp: Inputs, names: dict[str, str]) -> Table:
    ht = inp.csv("a5_hub/hub_test.csv")
    deflab = {
        "group_C": "Group C (V08–V12)",
        "V08": "V08 alone",
        "v1_General_Clinical_Medicine": "Version 1 General Clinical Medicine",
    }
    reflab = {
        ("paper_level", "all"): "Paper level",
        ("institution_blocks", "within"): "Within institutions",
        ("institution_blocks", "between"): "Between institutions",
    }
    a = pd.DataFrame(
        {
            "Definition": ht["definition"].map(deflab),
            "Role": ht["role"],
            "Reference": [reflab[(r, k)] for r, k in zip(ht["reference"], ht["kind"], strict=True)],
            "Pooled 2016–2025: both above the band": ht["pooled_above_band_both"].map(yesno),
            "Periods with both above the band (of 5)": ht["n_periods_above_band_both"].map(n),
            "Hub beyond prevalence": ht["hub_beyond_prevalence"].map(yesno),
            "Periods ranked first by observed strength": ht[
                "n_periods_ranked_first_by_strength"
            ].map(n),
            "Principal hub": ht["principal_hub"].map(yesno),
        }
    )
    hp = inp.csv("a5_hub/group_C/paper_level/hub_by_window.csv")
    hb = inp.csv("a5_hub/group_C/block_reference/hub_by_window.csv")
    allh = pd.concat([hp, hb])
    rows = []
    for (ref, kind), lab in reflab.items():
        for w in PERIODS + ["2016-2025"]:
            g = allh[
                (allh.reference == ref)
                & (allh.kind == kind)
                & (allh.window == w)
                & (allh.domain == "C")
            ]
            s = g[g.statistic == "strength"].iloc[0]
            p = g[g.statistic == "partner_papers"].iloc[0]
            rows.append(
                {
                    "Reference": lab,
                    "Window": wl(w),
                    "Strength: observed": n(s["observed"]),
                    "Strength: expected (2.5th–97.5th)": f"{dec(s['expected'], 1)} "
                    f"({rng(s['perm_p025'], s['perm_p975'], 1)})",
                    "Strength: O/E": dec(s["oe"], 2),
                    "Strength: position": position(s["observed"], s["perm_p025"], s["perm_p975"]),
                    "Partner papers: observed": n(p["observed"]),
                    "Partner papers: expected (2.5th–97.5th)": f"{dec(p['expected'], 1)} "
                    f"({rng(p['perm_p025'], p['perm_p975'], 1)})",
                    "Partner papers: position": position(
                        p["observed"], p["perm_p025"], p["perm_p975"]
                    ),
                    "Rank by observed strength": n(s["rank_observed"]),
                }
            )
    b = pd.DataFrame(rows)
    rows = []
    pool = allh[(allh.window == "2016-2025") & (allh.statistic == "strength")]
    for dom in dict.fromkeys(hp[hp.statistic == "strength"]["domain"]):
        row = {
            "Domain": dom,
            "Name": "Clinical medicine, group C (V08–V12)" if dom == "C" else names.get(dom, dom),
        }
        for (ref, kind), lab in reflab.items():
            r = pool[(pool.reference == ref) & (pool.kind == kind) & (pool.domain == dom)]
            if len(r):
                r = r.iloc[0]
                row[f"{lab}: strength, O/E (rank)"] = (
                    f"{n(r['observed'])}, {dec(r['oe'], 2)}"
                    f"{mark(r['observed'], r['perm_p025'], r['perm_p975'])} "
                    f"({n(r['rank_observed'])})"
                )
            else:
                row[f"{lab}: strength, O/E (rank)"] = ""
        rows.append(row)
    c = pd.DataFrame(rows)
    pp = inp.csv("a5_mixing_reference/paper_level/pair_oe_by_window.csv")
    pu = inp.csv("a5_mixing_reference/unit_level/pair_oe_by_window.csv")
    pw = inp.csv("a5_within_between/block_reference/pair_oe_by_window.csv")
    pp, pu = pp[pp.window == "2016-2025"], pu[(pu.window == "2016-2025") & (pu.kind == "all")]
    pw = pw[(pw.window == "2016-2025") & (pw.variant == "main")]

    def oe_cell(r: pd.Series) -> str:
        return (
            f"{dec(r['oe'], 2)} ({rng(r['oe_band_low'], r['oe_band_high'], 2)})"
            f"{mark(r['observed'], r['perm_p025'], r['perm_p975'])}"
        )

    def idx(df: pd.DataFrame) -> dict:
        return {(r.domain_a, r.domain_b): r for _, r in df.iterrows()}

    iu, iw, ib = idx(pu), idx(pw[pw.kind == "within"]), idx(pw[pw.kind == "between"])
    rows = []
    for _, r in pp.iterrows():
        k = (r["domain_a"], r["domain_b"])
        rows.append(
            {
                "Pair": f"{k[0]} × {k[1]}",
                "Publications with the pair": n(r["observed"]),
                "Paper-level reference: O/E (band)": oe_cell(r),
                "Unit-level reference: O/E (band)": oe_cell(iu[k]) if k in iu else "",
                "Within institutions: pairs, O/E (band)": (
                    f"{n(iw[k]['observed'])}, {oe_cell(iw[k])}" if k in iw else ""
                ),
                "Between institutions: pairs, O/E (band)": (
                    f"{n(ib[k]['observed'])}, {oe_cell(ib[k])}" if k in ib else ""
                ),
            }
        )
    d = pd.DataFrame(rows)
    return Table(
        key="si23",
        heading="### Supplementary Table 23. Domain mixing and the hub test: observed-to-expected "
        "domain pairs at the paper level, within and between institutions, with the "
        "unit-level reference beside them",
        parts=[
            Part(
                "si23a_hub_test",
                "a. Hub test (rule: observed strength and partner papers both "
                "above the 97.5th null percentile in the pooled window and in at least four of the "
                "five periods; principal hub: also first by observed strength in every period)",
                a,
            ),
            Part(
                "si23b_group_c_by_window",
                "b. Clinical medicine (group C) by window and reference",
                b,
            ),
            Part(
                "si23c_strength_by_domain",
                "c. Strength by domain, pooled 2016–2025 (group C collapsed to one label)",
                c,
            ),
            Part("si23d_pairs_pooled", "d. Domain pairs, pooled 2016–2025", d),
        ],
        notes=[
            "Expected values and bands come from 1,000 curveball samples of each window's "
            "binary publication × domain matrix (paper level) or of the institution blocks "
            "within publications (within and between institutions), and from 1,000 shuffles of "
            "domain labels among units (unit level). O/E: observed over expected; band: the "
            "2.5th–97.5th percentiles of the reference as O/E; + above and − below the band. "
            "Strength: the sum of the domain's pair counts; partner papers: publications on "
            "which the domain occurs with another domain (within institutions: in the same "
            "institution's block; between: in another institution's block). Codes as in "
            "Supplementary Table 4. Pair tables for each period, which Supplementary Fig. 3 "
            "draws, are in the same output files."
        ],
        sources=[
            f"{RUN_REL}/a5_hub/hub_test.csv; a5_hub/group_C/paper_level/hub_by_window.csv; "
            "a5_hub/group_C/block_reference/hub_by_window.csv; "
            "a5_mixing_reference/paper_level/pair_oe_by_window.csv; "
            "a5_mixing_reference/unit_level/pair_oe_by_window.csv; "
            "a5_within_between/block_reference/pair_oe_by_window.csv (variant main)"
        ],
    )


def t24_geography(inp: Inputs, cn: dict[str, str]) -> Table:
    lc = inp.json("a9_geography/leading_countries.json")
    cw = inp.csv("a9_geography/country_by_window.csv")
    pool = cw[cw.family == "pooled"]
    rows = []
    for code in list(lc["list"]) + ["other countries"]:
        r = pool[pool.country_code == code].iloc[0]
        rows.append(
            {
                "Rank": n(lc["ranks"][code]) if code in lc["ranks"] else "",
                "Country": cn.get(code, code),
                "Whole count": n(r["whole"]),
                "Whole, % (95% CI)": pci(
                    r["share_whole"], r["share_whole_lo"], r["share_whole_hi"]
                ),
                "Fractional count": dec(r["fractional"], 1),
                "Fractional, % (95% CI)": pci(
                    r["share_fractional"],
                    r["share_fractional_boot_lo"],
                    r["share_fractional_boot_hi"],
                ),
            }
        )
    a = pd.DataFrame(rows)
    cy = inp.csv("a9_geography/country_by_year.csv")
    rows_w, rows_f = [], []
    for code in lc["list"]:
        rw, rf = {"Country": cn.get(code, code)}, {"Country": cn.get(code, code)}
        for y in YEARS:
            r = cy[(cy.year == y) & (cy.country_code == code)].iloc[0]
            rw[y] = n(r["whole"])
            rf[y] = dec(r["fractional"], 1)
        rows_w.append(rw)
        rows_f.append(rf)
    resolved = {"Country": "Publications with a resolved country"}
    for y in YEARS:
        resolved[y] = n(cy[cy.year == y]["n_resolved"].iloc[0])
    rows_w.append(resolved)
    b, b2 = pd.DataFrame(rows_w), pd.DataFrame(rows_f)
    us = inp.csv("a9_geography/us_series.csv")
    us = us[us.year.isin(YEARS)]
    ug = inp.json("a9_geography/us_growth.json")
    c = pd.DataFrame(
        {
            "Year": us["year"],
            "Publications with a resolved country": us["n_resolved"].map(n),
            "US, whole": us["whole"].map(n),
            "US, whole, % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(
                    us["share_whole"], us["share_whole_lo"], us["share_whole_hi"], strict=True
                )
            ],
            "US, fractional": us["fractional"].map(lambda v: dec(v, 1)),
            "US, fractional, % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(
                    us["share_fractional"],
                    us["share_fractional_boot_lo"],
                    us["share_fractional_boot_hi"],
                    strict=True,
                )
            ],
        }
    )
    uw, uf = ug["whole"], ug["fractional"]
    unote = (
        f"US annual growth 2016–2025: whole counting "
        f"{pc(uw['annual_growth'])} (95% CI "
        f"{rng(uw['annual_growth_ci_low'], uw['annual_growth_ci_high'], 1, 100)}"
        f"; doubling every {dec(uw['doubling_years'], 1)} years); fractional counting "
        f"{pc(uf['annual_growth'])} "
        f"({rng(uf['annual_growth_ci_low'], uf['annual_growth_ci_high'], 1, 100)}"
        f"; {dec(uf['doubling_years'], 1)} years). The US series for 1988–2015 "
        "is in the output file."
    )
    wr = inp.csv("a9_geography/who_region_by_window.csv")
    wr = wr[wr.family.isin(["period", "pooled"])]
    rows = []
    for reg in dict.fromkeys(wr["region"]):
        row = {"WHO region": reg}
        for w in PERIODS + ["2016-2025"]:
            r = wr[(wr.window == w) & (wr.region == reg)].iloc[0]
            row[f"{wl(w)}: whole, % (95% CI)"] = pci(
                r["share_whole"], r["share_whole_lo"], r["share_whole_hi"]
            )
            row[f"{wl(w)}: fractional, %"] = pcv(r["share_fractional"])
        rows.append(row)
    d = pd.DataFrame(rows)
    mn = inp.csv("a9_geography/multinational_by_year.csv")
    mn = mn[mn.year.isin(YEARS)]
    e = pd.DataFrame(
        {
            "Year": mn["year"],
            "Series": mn["series"],
            "Publications with a resolved country": mn["n_resolved"].map(n),
            "Multinational, n": mn["n_multinational"].map(n),
            "Multinational, % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(
                    mn["share_multinational"],
                    mn["share_multinational_lo"],
                    mn["share_multinational_hi"],
                    strict=True,
                )
            ],
            "Two or more WHO regions, % (95% CI)": [
                pci(x, lo, hi)
                for x, lo, hi in zip(
                    mn["share_multiregion"],
                    mn["share_multiregion_lo"],
                    mn["share_multiregion_hi"],
                    strict=True,
                )
            ],
        }
    ).sort_values(["Series", "Year"])
    mt = inp.json("a9_geography/multinational_trend.json")
    enote = " ".join(
        f"Trend, {s} series ({n(v['n_publications'])} publications): odds ratio per year "
        f"{dec(v['odds_ratio_per_year'], 3)} (95% CI {rng(v['ci_low'], v['ci_high'], 3)}); the "
        f"output records the point fit as {'converged' if v['converged'] else 'not converged'}."
        for s, v in mt.items()
        if isinstance(v, dict)
    )
    ur = inp.csv("a9_geography/unresolved_by_year.csv")
    ur = ur[ur.year.isin(YEARS)]
    f = pd.DataFrame(
        {
            "Year": ur["year"],
            "Publication series": ur["n_publication_series"].map(n),
            "No resolved country, n": ur["n_unresolved"].map(n),
            "No resolved country, % (95% CI)": [
                pci(x, lo, hi, 2)
                for x, lo, hi in zip(
                    ur["share_unresolved"],
                    ur["share_unresolved_lo"],
                    ur["share_unresolved_hi"],
                    strict=True,
                )
            ],
            "Reason: no units": ur["n_no_units"].map(n),
            "Reason: units unresolved": ur["n_units_unresolved"].map(n),
            "Reason: ambiguous only": ur["n_ambiguous_only"].map(n),
        }
    )
    ad = inp.csv("a9_geography/admin1_coverage.csv")
    ad = ad[ad.family == "pooled"]
    g = pd.DataFrame(
        {
            "Country": ad["country_code"].map(lambda c_: cn.get(c_, c_)),
            "Publications, 2016–2025": ad["n_publications"].map(n),
            "With a ROR unit in the country": ad["n_with_ror_unit_in_country"].map(n),
            "With a state or province": ad["n_with_admin1"].map(n),
            "Coverage, %": ad["coverage"].map(pcv),
        }
    )
    s12 = inp.side_json(S12_REL, "summary.json")["threshold"]
    return Table(
        key="si24",
        heading="### Supplementary Table 24. Geography: the ten leading countries (whole and "
        "fractional counts), the US series, WHO regions, multinational publications and "
        "unresolved countries",
        parts=[
            Part(
                "si24a_leading_countries",
                f"a. The ten leading countries, fixed once by whole "
                f"counts over 2016–2025 (publication series; {n(lc['n_resolved'])} publications "
                "with a resolved country)",
                a,
            ),
            Part(
                "si24b_country_by_year_whole",
                "b. Annual whole counts of the ten leading countries",
                b,
            ),
            Part(
                "si24c_country_by_year_fractional",
                "c. Annual fractional counts of the ten leading countries",
                b2,
            ),
            Part("si24d_us_series", "d. The US series", c, unote),
            Part(
                "si24e_who_regions",
                "e. WHO regions by period (share of publications with a "
                "resolved country; unresolved: share of the publication series)",
                d,
            ),
            Part(
                "si24f_multinational",
                "f. Multinational publications (two or more countries) by year",
                e,
                enote,
            ),
            Part(
                "si24g_unresolved",
                "g. Publications with no resolved country, by year and reason (publication series)",
                f,
            ),
            Part(
                "si24h_admin1",
                "h. Coverage of states and provinces from the ROR record, pooled 2016–2025",
                g,
            ),
        ],
        notes=[
            "Whole counting: a publication counts once for each of its countries; fractional: "
            "its weight is split equally among them. Shares are over publications with at least "
            "one resolved country. Country by corresponding author (s12; OpenAlex's "
            "corresponding-author flag joined to our units, "
            f"{pc(s12['pooled']['coverage'])} of 2016–2025 network-series publications): "
            "Supplementary Table 27f–j."
        ],
        sources=[
            f"{RUN_REL}/a9_geography/leading_countries.json, country_by_window.csv, "
            "country_by_year.csv, us_series.csv, us_growth.json, who_region_by_window.csv, "
            "multinational_by_year.csv, multinational_trend.json, unresolved_by_year.csv, "
            "admin1_coverage.csv, who_region_map.csv (country names)",
            f"{S12_REL}/summary.json (threshold.pooled.coverage)",
        ],
    )


def t25_funding(inp: Inputs) -> Table:
    win = inp.csv("a2_structure/windows.csv")
    win = win[win.stratum.notna() & (win.variant == "main")]
    mnote = "; ".join(f"{wl(w)}, {n(g.iloc[0]['m'])}" for w, g in win.groupby("window", sort=False))
    sy = inp.csv("a10_funding/strata_by_year.csv")
    sy = sy[(sy.series == "publication") & sy.year.isin(YEARS)]
    rows = []
    for y in YEARS:
        g = sy[sy.year == y]
        row = {"Year": y, "Publications": n(g.iloc[0]["n_series"])}
        for s in STRATA + ["US federal only", "US federal and other grants"]:
            r = g[g.stratum == s].iloc[0]
            row[f"{STRATA_LABEL[s]}, n (%)"] = f"{n(r['n'])} ({pcv(r['share'])})"
        rows.append(row)
    a = pd.DataFrame(rows)
    nb = inp.csv("a10_funding/network_by_stratum.csv")
    nb = nb[nb.variant == "main"]
    b = pd.DataFrame(
        {
            "Window": nb["window"].map(wl),
            "Funding category": nb["stratum"].map(STRATA_LABEL),
            "Basis": nb["basis"].map({"full": "full", "size_matched": "size-matched, mean"}),
            "Publications with an institution": nb["n_rows"].map(n),
            "Institutions": nb["n_institutions"].map(
                lambda v: dec(v, 0 if float(v).is_integer() else 1)
            ),
            "Isolates, %": nb["isolate_share"].map(pcv),
            "Density": nb["density"].map(lambda v: dec(v, 4)),
            "Partners, mean / median": [
                f"{dec(x, 1)} / {dec(y, 1 if not float(y).is_integer() else 0)}"
                for x, y in zip(nb["mean_partners"], nb["median_partners"], strict=True)
            ],
            "Strength, mean": nb["mean_strength"].map(lambda v: dec(v, 2)),
            "Components": nb["n_components"].map(
                lambda v: dec(v, 0 if float(v).is_integer() else 1)
            ),
            "Largest component, %": nb["lcc_share"].map(pcv),
            "Transitivity": nb["transitivity"].map(lambda v: dec(v, 3)),
        }
    )
    sm = inp.csv("a10_funding/network_by_stratum_size_matched.csv")
    sm = sm[(sm.variant == "main") & (sm.family == "pooled")]
    rows = []
    for s in STRATA:
        g = sm[sm.stratum == s]
        row = {"Funding category (pooled 2016–2025)": STRATA_LABEL[s], "m": n(g.iloc[0]["m"])}
        for met, lab in [
            ("n_institutions", "Institutions"),
            ("lcc_share", "Largest component, %"),
            ("transitivity", "Transitivity"),
            ("mean_partners", "Partners, mean"),
            ("n_components", "Components"),
        ]:
            r = g[g.metric == met].iloc[0]
            if met in SHARE_METRICS:
                row[lab] = pci(r["mean"], r["p2_5"], r["p97_5"])
            elif met in {"n_institutions", "n_components"}:
                row[lab] = f"{dec(r['mean'], 0)} ({rng(r['p2_5'], r['p97_5'], 0)})"
            elif met == "mean_partners":
                row[lab] = vci(r["mean"], r["p2_5"], r["p97_5"], 1)
            else:
                row[lab] = vci(r["mean"], r["p2_5"], r["p97_5"], 3)
        rows.append(row)
    c = pd.DataFrame(rows)
    ms = inp.csv("a10_funding/stratum_measures.csv")
    ms = ms[(ms.family == "pooled") & (ms.level == "publication")]
    mlab = {
        "n_institutions": "Institutions per publication",
        "n_units": "Units per publication",
        "n_countries": "Countries per publication",
        "span": "Domain span (eligible)",
        "has_within": "Share with a within pair (eligible)",
        "has_between": "Share with a between pair (eligible)",
    }
    rows = []
    for met, lab in mlab.items():
        row = {"Measure, pooled 2016–2025": lab}
        for s in STRATA:
            r = ms[(ms.measure == met) & (ms.stratum == s)].iloc[0]
            if met.startswith("has_"):
                row[STRATA_LABEL[s]] = (
                    f"{pc(r['mean'])} ({rng(r['mean_lo'], r['mean_hi'], 1, 100)}), n {n(r['n'])}"
                )
            else:
                row[STRATA_LABEL[s]] = (
                    f"mean {vci(r['mean'], r['mean_lo'], r['mean_hi'], 2)}; "
                    f"median {dec(r['median'], 0)}; n {n(r['n'])}"
                )
        rows.append(row)
    d = pd.DataFrame(rows)
    return Table(
        key="si25",
        heading="### Supplementary Table 25. Funding categories: shares by year and institution "
        "networks by category, with medians beside means",
        parts=[
            Part("si25a_strata_by_year", "a. Funding categories by year (publication series)", a),
            Part(
                "si25b_network_by_stratum",
                "b. Institution networks of each category's "
                "network-series publications, full and size-matched",
                b,
            ),
            Part(
                "si25c_size_matched",
                "c. Size-matched networks, pooled 2016–2025: mean over "
                "1,000 draws (2.5th–97.5th percentile)",
                c,
            ),
            Part(
                "si25d_publication_measures",
                "d. Publication-level measures, pooled 2016–2025 "
                "(percentile bootstrap 95% intervals over publications)",
                d,
            ),
        ],
        notes=[
            "The categories are compared descriptively, without tests. PubMed records grants "
            "unevenly (Supplementary Table 15). Size-matched m is 90% of the smallest "
            "category's count in each window, rounded down to two significant figures: "
            + mnote
            + ". Within- and between-institution shares by category are in "
            "Supplementary Table 21b."
        ],
        sources=[
            f"{RUN_REL}/a10_funding/strata_by_year.csv, network_by_stratum.csv, "
            "network_by_stratum_size_matched.csv and stratum_measures.csv; "
            "a2_structure/windows.csv (m)"
        ],
    )


def t26_top(inp: Inputs, cn: dict[str, str]) -> Table:
    ti = inp.csv("a3_network/top_institutions.csv")
    ti = ti[(ti.variant == "main") & (ti.rank_by == "partners")]
    rows = []
    for rank in sorted(ti["rank"].unique()):
        row = {"Rank": n(rank)}
        for w in PERIODS:
            r = ti[(ti.window == w) & (ti["rank"] == rank)]
            if len(r):
                r = r.iloc[0]
                row[wl(w)] = f"{r['institution_name']} ({r['country_code']}; {n(r['partners'])})"
            else:
                row[wl(w)] = ""
        rows.append(row)
    a = pd.DataFrame(rows)
    return Table(
        key="si26",
        heading="### Supplementary Table 26. Leading institutions by distinct partners, on "
        "harmonized institutions (exploratory)",
        parts=[Part("si26a_top_by_partners", "", a)],
        notes=[
            "Each cell: institution (country code; distinct partner institutions in the "
            "period). Ties in partners are listed in the order of the output file. Rankings by "
            "strength and for the sensitivity variants are in the same output file."
        ],
        sources=[f"{RUN_REL}/a3_network/top_institutions.csv (variant main, rank_by partners)"],
    )


SENS = [
    ("s01", "2016–2025 replaced by 2019–2025", "Main text", "s01_2019_2025", "s01"),
    (
        "s02",
        "Records with 50 or more affiliations excluded",
        "Main text",
        "s02_large_records_excluded",
        "s02",
    ),
    (
        "s03",
        "Institutions rolled up to their top-level ROR parent",
        "Main text",
        None,
        "s03_parent",
    ),
    (
        "s04",
        '"Unit not specified", "Unresolved" and "Unclassified" units excluded, size recomputed',
        "Main text",
        "s04_v23_and_unclassified_excluded",
        None,
    ),
    (
        "s05",
        '"Unit not specified" units at healthcare organizations (by ROR type) coded V08; '
        "medical schools left out",
        "Main text",
        "s05_healthcare_v23",
        None,
    ),
    (
        "s06",
        "Registry-matched (ROR) units only",
        "Main text (moved from the supplement because the institution check missed its target)",
        None,
        "s06_ror_only",
    ),
    ("s07", "String-level network as submitted, for comparison", "Supplement", None, "s07_strings"),
    (
        "s08",
        "Domains collapsed to the 13 version 1 labels through the crosswalk (obstetrics and "
        "women's health V10 units mapped to Pediatrics_Maternal_Health for s08 only)",
        "Supplement",
        "s08_v1_crosswalk",
        None,
    ),
    (
        "s09",
        "Domains collapsed to the eight analysis groups A–H",
        "Supplement",
        "s09_eight_groups",
        None,
    ),
    (
        "s10",
        "V04, V06 and V07 merged (as submitted Table S11)",
        "Supplement",
        "s10_merged_specialties",
        None,
    ),
    ("s11", "Retracted publications excluded", "Supplement", "s11_retracted_excluded", None),
]
QLAB = {
    "year_linear_log_odds_span_ge_3": "year term (log odds of span ≥ 3)",
    "standardized_diff_last_minus_first_span_ge_3": "standardized difference in span ≥ 3, last "
    "minus first year (points)",
    "pooled_share_span_ge_2 (level, no rule)": "pooled share with span ≥ 2, % (level; no rule)",
    "pooled_share_span_ge_3 (level, no rule)": "pooled share with span ≥ 3, % (level; no rule)",
    "size_matched_change:lcc_share": "size-matched change in the largest-component share, first "
    "to last window (points)",
    "size_matched_change:transitivity": "size-matched change in transitivity, first to last window",
}


def trend_year(t: dict) -> str:
    """The linear year term of a trend.json, signed, with its bootstrap interval."""
    return vci(
        t["year_linear_log_odds"], t["year_linear_boot_lo"], t["year_linear_boot_hi"], 3, True
    )


def trend_diff(t: dict) -> str:
    """The standardized difference, last minus first year, in points, with its interval."""
    lo, hi = t["standardized_diff_boot_lo"], t["standardized_diff_boot_hi"]
    return f"{sgn(100 * t['standardized_diff_last_minus_first'], 1)} ({rng(lo, hi, 1, 100, True)})"


def wpair(w: object) -> str:
    """'2016-2019 to 2025-2025' -> '2016-2019 to 2025' with en dashes."""
    return " to ".join(wl(x) for x in str(w).split(" to "))


def dom_value(q: str, est: object, lo: object, hi: object) -> str:
    if q.startswith("year_linear"):
        return vci(est, lo, hi, 3, True)
    if q.startswith("standardized_diff"):
        return f"{sgn(100 * float(est), 1)} ({rng(lo, hi, 1, 100, True)})"
    return pci(est, lo, hi)


def net_value(q: str, est: object, lo: object, hi: object) -> str:
    if isna(est):
        return ""
    if q == "size_matched_change:lcc_share":
        return f"{sgn(100 * float(est), 1)} ({rng(lo, hi, 1, 100, True)})"
    if q == "size_matched_change:transitivity":
        return vci(est, lo, hi, 3, True)
    metric = q.split(":", 1)[1]
    return f"{fmt_metric(metric, est)} (band {fmt_band(metric, lo, hi)})"


NUMBER_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}


def s12_check(inp: Inputs) -> tuple[str, list[Part], list[str]]:
    """The corresponding-author check (s12): its result in part a, parts f-j, their sources.

    The prose of the notes states the record's verdicts (coverage below the threshold, no
    material change, the same years with China ahead); each is checked here, so a record
    that said otherwise stops the build instead of printing a wrong sentence."""
    sm = inp.side_json(S12_REL, "summary.json")
    cov = inp.side_csv(S12_REL, "coverage_by_year.csv")
    cby = inp.side_csv(S12_REL, "country_by_year.csv")
    us = inp.side_csv(S12_REL, "us_series.csv")
    ag = inp.side_csv(S12_REL, "agreement_with_email_proxy.csv")
    ecby = inp.side_csv(S12_EMAIL_REL, "country_by_year.csv")
    cn = inp.country_names()
    lc = inp.json("a9_geography/leading_countries.json")
    th = sm["threshold"]
    pooled = th["pooled"]
    gp = sm["us_growth"]["publication"]
    mc = sm["material_change"]["publication"]
    above = sm["headline"]["publication"]["years_cn_share_above_us"]
    if pooled["meets_threshold"] or pooled["lower_bound_meets_threshold"]:
        raise SystemExit("s12: the text assumes coverage below the threshold")
    if any(
        mc[k][f] for k in ("us_share", "us_count") for f in ("material", "direction_changed")
    ) or any(mc[k]["null_exclusion_changed"] for k in ("us_share", "us_count")):
        raise SystemExit("s12: the text assumes no material change in the US share or count")
    if not above["ca"] == above["whole"] == above["fractional"]:
        raise SystemExit("s12: the text assumes the same years with China ahead in all counts")

    def growth(key: str) -> str:
        g = gp[key]
        lo, hi = g["annual_growth_ci_low"], g["annual_growth_ci_high"]
        return f"{sgn(100 * g['annual_growth'], 1)}% ({rng(lo, hi, 1, 100, signed=True)})"

    def years(ys: list) -> str:
        ys = [str(y) for y in ys]
        return ys[0] if len(ys) == 1 else ", ".join(ys[:-1]) + " and " + ys[-1]

    thr = pc(th["threshold"], 0)
    result = (
        f"Coverage {pc(pooled['coverage'])} ({rng(pooled['lo'], pooled['hi'], 1, 100)}) of "
        f"2016–2025 network-series publications, below the {thr} threshold, so a descriptive "
        "check on the covered publications; annual change in the US share "
        f"{growth('ca_share')} against {growth('share_whole')} by whole counting, not "
        "material; annual growth in publications with a US corresponding author "
        f"{growth('ca_count')} against {growth('whole_count')} for US-affiliated "
        f"publications, not material; China's share exceeded the US share in "
        f"{years(above['ca'])}, as by whole and fractional counting."
    )

    net = cov[cov.series == "network"]
    keep = net[
        (net.family == "year")
        | ((net.family == "period") & (net.start_year != net.end_year))
        | (net.family == "pooled")
    ]
    reasons = ["n_several", "n_none_resolved", "n_not_joined", "n_no_string", "n_no_flag"]
    reasons += ["n_not_found", "n_not_fetched"]
    if not (keep[reasons].sum(axis=1) == keep.n_publications - keep.n_with_ca).all():
        raise SystemExit("s12: the reasons do not add up to the publications without a country")
    if (keep[["n_no_string", "n_not_fetched"]] != 0).any().any():
        raise SystemExit("s12: part f has no column for a string-less or unfetched publication")
    f = pd.DataFrame(
        {
            "Window": keep["window"].map(wl),
            "Network-series publications": keep["n_publications"].map(n),
            "With a flagged corresponding author": keep["n_flagged"].map(n),
            "With a corresponding-author country, n (%, 95% CI)": [
                f"{n(r.n_with_ca)} ({pcv(r.coverage)}, {rng(r.coverage_lo, r.coverage_hi, 1, 100)})"
                for r in keep.itertuples()
            ],
            f"{thr} met": keep["meets_threshold"].map(yesno),
            "Flagged authors in two or more countries": keep["n_several"].map(n),
            "Flagged strings joined none of ours": keep["n_not_joined"].map(n),
            "No author flagged": keep["n_no_flag"].map(n),
            "No OpenAlex work": keep["n_not_found"].map(n),
            "Joined units without a country": keep["n_none_resolved"].map(n),
            "Covered on part of the flagged strings": keep["n_partial_join"].map(n),
        }
    )
    single = [
        wl(w) for w in net[(net.family == "period") & (net.start_year == net.end_year)].window
    ]
    fnote = (
        f"The periods {years(single)} are the single years above. The threshold ({thr} of "
        "2016–2025 network-series publications) was fixed before this check ran, for the "
        f'e-mail proxy; "{thr} met" compares the estimate with it, and no lower bound reaches it.'
    )

    pub = cby[(cby.series == "publication") & cby.family.isin(["period", "pooled"])]
    epub = ecby[(ecby.series == "publication") & ecby.family.isin(["period", "pooled"])]

    def at(df: pd.DataFrame, w: str, code: str) -> pd.Series:
        return df[(df.window == w) & (df.country_code == code)].iloc[0]

    rows = []
    for w in dict.fromkeys(pub["window"]):
        row = {"Window": wl(w)}
        for code, lab in [("US", "US"), ("CN", "China")]:
            r, e = at(pub, w, code), at(epub, w, code)
            row[f"{lab}, corresponding author, % (95% CI)"] = pci(
                r["ca_share"], r["ca_share_lo"], r["ca_share_hi"]
            )
            row[f"{lab}, whole, %"] = pcv(r["share_whole"])
            row[f"{lab}, fractional, %"] = pcv(r["share_fractional"])
            row[f"{lab}, e-mail proxy, % (95% CI)"] = pci(
                e["proxy_share"], e["proxy_share_lo"], e["proxy_share_hi"]
            )
        rows.append(row)
    g = pd.DataFrame(rows)
    n_email = epub[(epub.family == "pooled") & (epub.country_code == "US")].iloc[0]
    gnote = (
        "Corresponding author: share of the covered publications (one country each). Whole and "
        "fractional: shares of all publications with a resolved country, as in Supplementary "
        f"Table 24. E-mail proxy: share of the {n(n_email['n_with_proxy'])} publications whose "
        "e-mail-bearing affiliation strings resolve to one country."
    )

    u = us[(us.series == "publication") & us.year.isin(YEARS)]
    cy = cby[(cby.series == "publication") & (cby.family == "year") & (cby.country_code == "CN")]
    cy = cy.set_index("window")
    h = pd.DataFrame(
        {
            "Year": u["year"],
            "Covered publications": u["n_with_ca"].map(n),
            "US corresponding author, n": u["us_ca"].map(n),
            "US corresponding-author share, % (95% CI)": [
                pci(r.us_ca_share, r.us_ca_share_lo, r.us_ca_share_hi) for r in u.itertuples()
            ],
            "US-affiliated publications (whole)": u["us_whole"].map(n),
            "US whole share, % (95% CI)": [
                pci(r.us_share_whole, r.us_share_whole_lo, r.us_share_whole_hi)
                for r in u.itertuples()
            ],
            "US fractional share, %": u["us_share_fractional"].map(pcv),
            "US-affiliated publications covered, %": u["us_coverage_among_listing"].map(pcv),
            "China corresponding-author share, % (95% CI)": [
                pci(*cy.loc[y, ["ca_share", "ca_share_lo", "ca_share_hi"]]) for y in u["year"]
            ],
            "China whole share, %": [pcv(cy.loc[y, "share_whole"]) for y in u["year"]],
        }
    )
    hnote = (
        "Annual change 2016–2025 (log-linear least squares, t-based 95% CI; for a share, the "
        f"relative change per year): US corresponding-author share {growth('ca_share')}; US "
        f"whole share {growth('share_whole')}; US fractional share "
        f"{growth('share_fractional')}; US share of covered publications by whole counting "
        f"{growth('covered_share_whole')}; publications with a US corresponding author "
        f"{growth('ca_count')}; US-affiliated publications {growth('whole_count')}, as in "
        "Supplementary Table 24. Against whole counting, neither the share's nor the count's "
        "change is material by the prespecified rule (direction and exclusion of no change "
        "unchanged)."
    )

    pl = cby[(cby.series == "publication") & (cby.family == "pooled")].set_index("country_code")
    rows = []
    for code in list(lc["reported"]) + ["other countries"]:
        r = pl.loc[code]
        rows.append(
            {
                "Country": cn.get(code, code),
                "Corresponding author, n": n(r["ca"]),
                "Corresponding-author share, % (95% CI)": pci(
                    r["ca_share"], r["ca_share_lo"], r["ca_share_hi"]
                ),
                "Whole, %": pcv(r["share_whole"]),
                "Fractional, %": pcv(r["share_fractional"]),
                "Publications listing the country that are covered, % (95% CI)": pci(
                    r["coverage_among_listing"],
                    r["coverage_among_listing_lo"],
                    r["coverage_among_listing_hi"],
                ),
                "Covered publications listing it whose corresponding author is there, % "
                "(95% CI)": pci(
                    r["ca_given_listing"], r["ca_given_listing_lo"], r["ca_given_listing_hi"]
                ),
            }
        )
    i = pd.DataFrame(rows)
    n_cov = pl["n_with_ca"].iloc[0]
    if pl["ca"].sum() != n_cov or not (pl["n_with_ca"] == n_cov).all():
        raise SystemExit("s12: the corresponding-author counts do not add up to the covered ones")
    inote = (
        "Countries in the order of Supplementary Table 24 (whole counts, 2016–2025). "
        f"Corresponding-author shares sum to 100% over the {n(n_cov)} covered publications; "
        "whole shares sum to more because a publication counts once for each country."
    )

    an = ag[(ag.series == "network") & ag.family.isin(["period", "pooled"])]
    j = pd.DataFrame(
        {
            "Window": an["window"].map(wl),
            "E-mail proxy country": an["n_with_email"].map(n),
            "Both": an["n_both"].map(n),
            "Both agree, n (%, 95% CI)": [
                f"{n(r.n_agree)} ({pcv(r.agreement)}, "
                f"{rng(r.agreement_lo, r.agreement_hi, 1, 100)})"
                for r in an.itertuples()
            ],
            "Both, multinational": an["n_both_multinational"].map(n),
            "Agree, multinational, n (%, 95% CI)": [
                f"{n(r.n_agree_multinational)} ({pcv(r.agreement_multi)}, "
                f"{rng(r.agreement_multi_lo, r.agreement_multi_hi, 1, 100)})"
                for r in an.itertuples()
            ],
            "E-mail proxy only": an["n_email_only"].map(n),
            "Corresponding author only": an["n_ca_only"].map(n),
        }
    )
    dis = sm["agreement_with_email"]["disagreements_network_pooled"]
    k = sum(d["n"] for d in dis)
    pooled_ag = an[an.family == "pooled"].iloc[0]
    if k != pooled_ag["n_both"] - pooled_ag["n_agree"]:
        raise SystemExit("s12: the listed disagreements do not match part j")

    def name(code: str) -> str:
        c = cn.get(code, code)
        return f"the {c}" if c in {"United States", "United Kingdom", "Netherlands"} else c

    pairs = [
        f"{name(d['email_country'])} against {name(d['ca_country'])}"
        + (f" ({n(d['n'])})" if d["n"] > 1 else "")
        for d in dis
    ]
    jnote = (
        "On a single-country publication both give its one country by construction, so the "
        "multinational columns are the informative ones. OpenAlex may itself use the e-mail "
        "address to set the flag, so agreement is not an independent validation. The "
        f"{NUMBER_WORDS.get(k, n(k))} disagreements (2016–2025) were {years(pairs)} "
        "(e-mail proxy first)."
    )

    parts = [
        Part(
            "si27f_s12_coverage",
            "f. s12: coverage of the corresponding-author country, network series, 2016–2025",
            f,
            fnote,
        ),
        Part(
            "si27g_s12_us_china_by_period",
            "g. s12: shares of the United States and China by period (publication series)",
            g,
            gnote,
        ),
        Part(
            "si27h_s12_us_series",
            "h. s12: the annual US series, with China's corresponding-author share "
            "(publication series)",
            h,
            hnote,
        ),
        Part(
            "si27i_s12_leading_countries",
            "i. s12: the ten leading countries, pooled 2016–2025 (publication series)",
            i,
            inote,
        ),
        Part(
            "si27j_s12_agreement_email",
            "j. s12: agreement with the e-mail proxy (network series)",
            j,
            jnote,
        ),
    ]
    sources = [
        f"s12 (part a, row s12, and parts f–j): {S12_REL}/summary.json (threshold; us_growth."
        "publication; material_change.publication; headline.publication."
        "years_cn_share_above_us; agreement_with_email), coverage_by_year.csv, "
        "country_by_year.csv, us_series.csv and agreement_with_email_proxy.csv; the e-mail "
        f"proxy in part g: {S12_EMAIL_REL}/country_by_year.csv; leading countries: "
        f"{RUN_REL}/a9_geography/leading_countries.json (reported); names: who_region_map.csv"
    ]
    return result, parts, sources


def t27_sensitivity(inp: Inputs) -> tuple[Table, dict[str, str]]:
    ds = pd.concat(
        [inp.csv("a11_sensitivity/summary.csv"), inp.csv("a11_sensitivity/summary_deferred.csv")]
    )
    tu = inp.json("a6_size_units_only/trend.json")
    yl = ds[ds.quantity == "year_linear_log_odds_span_ge_3"]
    if not ((yl["main_estimate"] - tu["year_linear_log_odds"]).abs() < 1e-12).all():
        raise SystemExit("domain sensitivity rows are not compared with the units-only model")
    nm = inp.csv("a11_sensitivity/network_material_change.csv")
    s12_result, s12_parts, s12_sources = s12_check(inp)
    sub = inp.csv("a3_network/submitted_network_by_period.csv")
    nw = inp.csv("a3_network/network_by_window.csv")
    nl = inp.csv("a4_null/null_by_window.csv")

    rows_b = []
    for _, r in ds.iterrows():
        q = r["quantity"]
        rule = "(level, no rule)" not in q
        rows_b.append(
            {
                "Analysis": r["sensitivity"].split("_")[0],
                "Quantity": QLAB.get(q, q),
                "Eligible, main / sensitivity": f"{n(r['n_eligible_main'])} / "
                f"{n(r['n_eligible_sensitivity'])}",
                "Main (95% CI)": dom_value(q, r["main_estimate"], r["main_lo"], r["main_hi"]),
                "Sensitivity (95% CI)": dom_value(
                    q, r["sensitivity_estimate"], r["sensitivity_lo"], r["sensitivity_hi"]
                ),
                "Excludes no change: main / sensitivity": (
                    f"{yesno(r['ci_excludes_null_main'])} / "
                    f"{yesno(r['ci_excludes_null_sensitivity'])}"
                    if rule
                    else ""
                ),
                "Material": yesno(r["material"]) if rule else "",
                "Reason": r["reason"] if rule else "",
            }
        )
    b = pd.DataFrame(rows_b)

    rows_c = []
    for _, r in nm.iterrows():
        q = r["quantity"]
        if r["reason"] == "not estimable":
            mv, sv = "", ""
        else:
            mv = net_value(q, r["main_estimate"], r["main_lo"], r["main_hi"])
            sv = net_value(q, r["sensitivity_estimate"], r["sensitivity_lo"], r["sensitivity_hi"])
        rows_c.append(
            {
                "Analysis": VARIANT_LABEL.get(r["sensitivity"], r["sensitivity"]).split(" (")[0]
                if r["sensitivity"] != "with_meeting_abstracts"
                else "Meeting abstracts added back",
                "Quantity": QLAB.get(
                    q, "null-band position: " + NULL_LABEL.get(q.split(":", 1)[-1], q).lower()
                ),
                "Window, main → sensitivity": (
                    f"{wpair(r['window_main'])} → {wpair(r['window_sensitivity'])}"
                    if not isna(r["window_main"])
                    else ""
                ),
                "Main": mv,
                "Sensitivity": sv,
                "Band position, main → sensitivity": (
                    f"{r['main_position']} → {r['sensitivity_position']}"
                    if not isna(r["main_position"])
                    else ""
                ),
                "Material": yesno(r["material"]),
                "Reason": r["reason"],
            }
        )
    c = pd.DataFrame(rows_c)

    rows_d = []
    for var in [
        "main",
        "s02",
        "s03_parent",
        "s06_ror_only",
        "s07_strings",
        "with_meeting_abstracts",
    ]:
        for w in PERIODS:
            r = nw[(nw.family == "period") & (nw.window == w) & (nw.variant == var)]
            if not len(r):
                continue
            r = r.iloc[0]
            pos = {}
            for met in ["lcc_share", "n_components", "transitivity"]:
                z = nl[
                    (nl.variant == var)
                    & (nl.window == w)
                    & (nl.null_rows == "all")
                    & (nl.metric == met)
                ]
                pos[met] = (
                    position(z.iloc[0]["observed"], z.iloc[0]["band_lo"], z.iloc[0]["band_hi"])
                    if len(z)
                    else "no null"
                )
            rows_d.append(
                {
                    "Variant": VARIANT_LABEL[var],
                    "Window": wl(w),
                    "Nodes": n(r["n_institutions"]),
                    "Edges": n(r["n_edges"]),
                    "Components": n(r["n_components"]),
                    "Largest component, %": pcv(r["lcc_share"]),
                    "Largest component, % of connected": pcv(r["lcc_share_connected"]),
                    "Transitivity": dec(r["transitivity"], 3),
                    "Null position: largest component / components / transitivity": (
                        f"{pos['lcc_share']} / {pos['n_components']} / {pos['transitivity']}"
                    ),
                }
            )
    d = pd.DataFrame(rows_d)
    e = pd.DataFrame(
        {
            "Period": sub["window"].map(wl),
            "Publications": sub["n_rows"].map(n),
            "String nodes": sub["submitted_nodes"].map(n),
            "Edges": sub["submitted_edges"].map(n),
            "Density": sub["submitted_density"].map(lambda v: dec(v, 4)),
            "Degree, mean / median": [
                f"{dec(x, 1)} / {dec(y, 0)}"
                for x, y in zip(
                    sub["submitted_avg_degree"], sub["submitted_median_degree"], strict=True
                )
            ],
            "Weighted clustering (as submitted)": sub["submitted_avg_clustering_weighted"].map(
                lambda v: dec(v, 3)
            ),
            "Components": sub["n_components"].map(n),
            "Largest component, nodes": sub["submitted_largest_connected_component_size"].map(n),
            "Largest component, % of nodes": sub["lcc_share"].map(pcv),
            "Reproduces the submitted table": sub["reproduces_submitted_table"].map(yesno),
        }
    )

    # The Result column of the index, written from the rows above.
    results: dict[str, str] = {}
    for sid, _desc, _place, dname, vname in SENS:
        bits = []
        if dname:
            g = ds[ds.sensitivity == dname]
            for _, r in g.iterrows():
                q = r["quantity"]
                if "(level, no rule)" in q:
                    continue
                flag = f"material ({r['reason']})" if bool(r["material"]) else "not material"
                val = dom_value(
                    q, r["sensitivity_estimate"], r["sensitivity_lo"], r["sensitivity_hi"]
                )
                bits.append(f"{QLAB[q]}: {val}, {flag}")
        if vname:
            g = nm[nm.sensitivity == vname]
            sm = g[g.quantity.str.startswith("size_matched")]
            for _, r in sm.iterrows():
                if r["reason"] == "not estimable":
                    continue
                flag = f"material ({r['reason']})" if bool(r["material"]) else "not material"
                val = net_value(
                    r["quantity"],
                    r["sensitivity_estimate"],
                    r["sensitivity_lo"],
                    r["sensitivity_hi"],
                )
                bits.append(f"{QLAB[r['quantity']]}: {val}, {flag}")
            bp = g[g.quantity.str.startswith("band_position")]
            est = bp[bp.reason != "not estimable"]
            if len(est):
                changed = "; ".join(
                    f"{NULL_LABEL[q.split(':', 1)[1]].lower()} in {wl(w)}, {mp} → {sp}"
                    for q, w, mp, sp, mat in zip(
                        est["quantity"],
                        est["window_main"],
                        est["main_position"],
                        est["sensitivity_position"],
                        est["material"],
                        strict=True,
                    )
                    if bool(mat)
                )
                bits.append(
                    f"null-band position changed, material: {changed}"
                    if changed
                    else "null-band positions unchanged in every window"
                )
            elif len(bp):
                bits.append(
                    "material-change rule not estimable (no null model or size-matched "
                    "draws for this network)"
                )
            if vname == "s07_strings":
                s0, s1 = sub.iloc[0], sub.iloc[-1]
                bits.append(
                    f"as submitted, the largest component held {pc(s0['lcc_share'])} of "
                    f"string nodes in {wl(s0['window'])} and {pc(s1['lcc_share'])} in "
                    f"{wl(s1['window'])} (part e)"
                )
        results[sid] = "; ".join(bits) + "."
        results[sid] = results[sid][0].upper() + results[sid][1:]
    results["s12"] = s12_result
    rows_a = [
        {"ID": sid, "Analysis": desc, "Placement": place, "Result": results[sid]}
        for sid, desc, place, _d, _v in SENS
    ]
    rows_a.append(
        {
            "ID": "s12",
            "Analysis": "Country by the corresponding author's affiliation (OpenAlex's "
            "corresponding-author flag, joined to our units; our country labels)",
            "Placement": "Main text (parts f–j)",
            "Result": results["s12"],
        }
    )
    a = pd.DataFrame(rows_a)
    table = Table(
        key="si27",
        heading="### Supplementary Table 27. Sensitivity analyses fixed in advance (A11)",
        parts=[
            Part(
                "si27a_index",
                "a. The twelve sensitivity analyses and their material-change flags",
                a,
            ),
            Part(
                "si27b_domain_quantities",
                "b. Interdisciplinarity quantities: main against each sensitivity analysis",
                b,
                "The domain-level sensitivity analyses re-fit the model adjusted for unit strata "
                "only, and are compared with that model's main estimate (Supplementary Table 22f); "
                "the main model with the institution term is not re-fitted in them.",
            ),
            Part(
                "si27c_network_quantities",
                "c. Network quantities: main against each sensitivity analysis",
                c,
            ),
            Part("si27d_network_variants", "d. Network measures of each variant by period", d),
            Part(
                "si27e_submitted_string_network",
                "e. The string-level network as submitted (s07), rebuilt from the frozen data",
                e,
            ),
            *s12_parts,
        ],
        notes=[
            "Material change (fixed in advance): the direction of a trend or difference changes "
            "with at least one of the two 95% intervals excluding no change, or an interval "
            "changes in whether it excludes no change; for network measures also a move between "
            "below, inside and above the null band. Domain intervals are percentile bootstrap "
            "intervals; network changes are 2.5th–97.5th percentiles of paired size-matched "
            "draws. s01 compares 2019 with 2025; the main network comparison is 2016–2019 with "
            "2025. Reasons as recorded: null exclusion changed, the interval changed in whether "
            "it excludes no change; band position changed, the observed value moved between "
            "below, inside and above the null band; not estimable, the variant has no null "
            "model or no size-matched draws."
        ],
        sources=[
            f"{RUN_REL}/a11_sensitivity/summary.csv, summary_deferred.csv and "
            "network_material_change.csv; "
            "a6_size_units_only/trend.json; a3_network/network_by_window.csv and "
            "submitted_network_by_period.csv; a4_null/null_by_window.csv",
            *s12_sources,
            "analyses and placement (text of part a, columns 1-3): config/analysis_v2_1.yaml "
            "(sensitivity; a11_deferred; institution_level.acceptance: l3_gate, s05_code, "
            "s08_crosswalk, s12_corresponding_author); docs/revision/REVISION_PLAN.md (A11 list); "
            f"s12 as run: {S12_REL}/summary.json (rule; deviation)",
        ],
    )
    return table, results


# --------------------------------------------------------------------------------------------
# Inline values for the prose


def t30_cohesion_full(inp: Inputs) -> Table:
    """The long form of main-text Table 3: every cohesion measure of the main network and of
    each network sensitivity analysis, by window, against the null model and on size-matched
    subsamples, one part for each network. A column empty in a part (the band-position rule
    for the main network; size-matched values where none were drawn) is left out of it."""
    df = inp.main_table("si_table30_cohesion_null_full.csv")
    parts = []
    for i, (net, g) in enumerate(df.groupby("Network", sort=False)):
        letter = "abcdefghij"[i]
        g = g.drop(columns=["Network"]).reset_index(drop=True)
        g = g[[c for c in g.columns if (g[c] != "").any()]]
        caption = f"{letter}. {net}"
        m = sorted(set(g.get("Size-matched m", pd.Series(dtype=str))) - {""})
        if len(m) == 1:  # one draw size in the part: stated in its label, not as a column
            g = g.drop(columns=["Size-matched m"])
            caption += f"; size-matched draws of {m[0]} publications"
        g = g.rename(columns={"Size-matched m": "Size-matched draw (publications)"})
        slug = re.sub(r"[^a-z0-9]+", "_", net.lower()).strip("_")
        parts.append(Part(f"si30{letter}_{slug}"[:48], caption, g))
    return Table(
        key="si30",
        heading="### Supplementary Table 30. Network cohesion by window against the institution "
        "null model, for the main network and each network sensitivity analysis (all values of "
        "main-text Table 3)",
        parts=parts,
        notes=[
            "Null model: 1,000 randomizations that keep every publication's number of "
            "institutions and every institution's number of publications; against the null "
            "band, the observed value below, inside or above its 2.5th–97.5th percentiles. "
            "Size-matched: the mean and 2.5th–97.5th percentiles of 1,000 draws of the stated "
            "number of publications. Band position against the main network: under the "
            "prespecified rule (Supplementary Note 11), for the number of components, the "
            "largest-component share of all institutions and transitivity, whether the "
            "position against the null band is the main network's in the same window (s01's "
            "2019 window is compared with 2016–2019); the other measures are not under the rule."
        ],
        sources=[
            f"{TABLES_MAIN_REL}/si_table30_cohesion_null_full.csv (scripts/revision/"
            f"make_figures_v7.py, from {RUN_REL}/a3_network/network_by_window.csv; "
            "a4_null/null_by_window.csv; a2_structure/subsample_summary.csv; "
            "a11_sensitivity/network_material_change.csv)"
        ],
    )


def inline_values(inp: Inputs) -> list[dict]:
    out: list[dict] = []

    def add(key: str, value: str, source: str) -> None:
        out.append({"key": key, "value": value, "source": source})

    cov = inp.csv("a1_a2_counts/affiliation_coverage_by_year.csv").set_index("year")
    add(
        "affiliation_coverage",
        "; ".join(
            f"{pc(cov.loc[y, 'share_multi'])} in {y}"
            for y in ["2012", "2013", "2014", "2015", "2016", "2019", "2025"]
        ),
        f"{RUN_REL}/a1_a2_counts/affiliation_coverage_by_year.csv",
    )
    g = inp.json("a1_a2_counts/growth.json")
    add(
        "growth",
        f"{pc(g['annual_growth'])} a year, 95% CI "
        f"{rng(g['annual_growth_ci_low'], g['annual_growth_ci_high'], 1, 100)}; doubling "
        f"every {dec(g['doubling_years'], 1)} years",
        f"{RUN_REL}/a1_a2_counts/growth.json",
    )
    per = inp.csv("a1_a2_counts/periods.csv")
    add(
        "periods",
        "; ".join(
            f"{wl(p)}, {n(c)}" for p, c in zip(per["period"], per["network_series"], strict=True)
        ),
        f"{RUN_REL}/a1_a2_counts/periods.csv",
    )
    win = inp.csv("a2_structure/windows.csv")
    ms = []
    for fam, var in [("period", "main"), ("year", "main"), ("rolling", "main"), ("s01", "s01")]:
        v = sorted(set(win[(win.family == fam) & (win.variant == var) & win.stratum.isna()]["m"]))
        ms.append(f"{fam}: {', '.join(n(x) for x in v)}")
    fs = win[win.stratum.notna() & (win.variant == "main")]
    ms.append(
        "funding pooled: " + ", ".join(n(x) for x in sorted(set(fs[fs.family == "pooled"]["m"])))
    )
    ms.append(
        "funding periods: " + ", ".join(n(x) for x in sorted(set(fs[fs.family == "period"]["m"])))
    )
    add("m", "; ".join(ms), f"{RUN_REL}/a2_structure/windows.csv")
    tm = inp.json("a6_size/trend.json")
    add(
        "a6_main",
        f"n {n(tm['n_eligible'])}; year {trend_year(tm)}; "
        f"first {pc(tm['standardized_first_year'])}, last {pc(tm['standardized_last_year'])}; "
        f"diff {trend_diff(tm)}",
        f"{RUN_REL}/a6_size/trend.json",
    )
    tu = inp.json("a6_size_units_only/trend.json")
    add(
        "a6_units_only",
        f"year {trend_year(tu)}; diff {trend_diff(tu)}",
        f"{RUN_REL}/a6_size_units_only/trend.json",
    )
    t1 = inp.json("a11_sensitivity/s01_2019_2025/trend.json")
    add(
        "s01_trend",
        f"n {n(t1['n_eligible'])}; year {trend_year(t1)}; diff {trend_diff(t1)}",
        f"{RUN_REL}/a11_sensitivity/s01_2019_2025/trend.json",
    )
    sp = inp.csv("a5_span/span_by_year.csv").set_index("year")
    add(
        "crude_span3",
        "; ".join(
            f"{wl(y)} {pci(*sp.loc[y, ['share_span_ge_3', 'span_ge_3_lo', 'span_ge_3_hi']])}"
            for y in ["2016", "2025", "2016-2025"]
        ),
        f"{RUN_REL}/a5_span/span_by_year.csv",
    )
    ca = inp.json("a9_geography/corresponding_author_coverage.json")
    add(
        "corresponding_author",
        f"{n(ca['n_with_proxy'])} of {n(ca['n'])} ({pc(ca['coverage'])}); "
        f"threshold {pc(ca['threshold'], 0)}",
        f"{RUN_REL}/a9_geography/corresponding_author_coverage.json",
    )
    s12 = inp.side_json(S12_REL, "summary.json")
    cp = s12["headline"]["network"]["coverage_pooled"]
    add(
        "s12_coverage",
        f"{n(cp['n_with_ca'])} of {n(cp['n_publications'])} ({pc(cp['coverage'])}, "
        f"{rng(cp['coverage_lo'], cp['coverage_hi'], 1, 100)}); flagged {n(cp['n_flagged'])}; "
        f"threshold {pc(s12['threshold']['threshold'], 0)}",
        f"{S12_REL}/summary.json (headline.network.coverage_pooled; threshold)",
    )
    v = inp.manifest["versions"]
    add(
        "versions",
        ", ".join(f"{k} {val}" for k, val in v.items())
        + f"; commit {inp.manifest['commit'][:7]}; created {inp.manifest['created_at']}",
        f"{RUN_REL}/MANIFEST.json (versions, commit, created_at)",
    )
    r = inp.score()
    ins = r["institution"]
    wu, wb, wo = (
        ins[reviewed_key(ins)]["overall_weighted"],
        ins[reviewed_key(ins, blind=True)],
        ins["opus"]["overall_weighted"],
    )
    ab, aa = ins["agreement_blind"], ins["agreement"]["verdict"]
    add(
        "l3_check",
        f"reviewed {pc(wu['share'])} ({rng(*wu['ci95'], 1, 100)}); blind "
        f"{pc(wb['share'])} ({rng(*wb['ci95'], 1, 100)}); Opus alone {pc(wo['share'])} "
        f"({rng(*wo['ci95'], 1, 100)}); routes "
        + ", ".join(
            f"{ins[reviewed_key(ins)]['by_stratum'][k]['correct']['k']}/"
            f"{ins[reviewed_key(ins)]['by_stratum'][k]['correct']['n']}"
            for k, _ in ROUTES
        )
        + f"; blind agreement {ab['agree']}/{ab['n']} ({pc(ab['agreement'])}, "
        f"{rng(*ab['agreement_ci95'], 1, 100)}; AC1 {dec(ab['ac1'], 2)}, "
        f"{rng(*ab['ac1_ci95'], 2)}); after review {aa['agree']}/{aa['n']} "
        f"({pc(aa['agreement'])}, {rng(*aa['agreement_ci95'], 1, 100)}; AC1 "
        f"{dec(aa['ac1'], 2)}, {rng(*aa['ac1_ci95'], 2)})",
        f"{SCORE_REL} (institution)",
    )
    for key in ["country", "funder"]:
        o = r[key]["opus"]
        add(
            f"{key}_check",
            f"{o['correct']['k']} of {o['correct']['n']} correct "
            f"({pc(o['correct']['share'])}, 95% CI {rng(*o['correct']['ci95'], 1, 100)}); "
            "counts " + ", ".join(f"{k} {v}" for k, v in o["counts"].items()),
            f"{SCORE_REL} ({key}.opus)",
        )
    for lab, blk in r["funder"]["opus_by_label"].items():
        add(
            f"funder_check_{lab}",
            f"{blk['correct']['k']} of {blk['correct']['n']} "
            f"({rng(*blk['correct']['ci95'], 1, 100)})",
            f"{SCORE_REL} (funder.opus_by_label)",
        )
    return out


# --------------------------------------------------------------------------------------------
# Writing and splicing


def splice(fragments: dict[str, str]) -> list[str]:
    text = SI.read_text()
    done = []
    for key, frag in fragments.items():
        pat = re.compile(
            r"<!-- generated:" + re.escape(key) + r" begin[^>]*-->.*?"
            r"<!-- generated:" + re.escape(key) + r" end -->",
            re.S,
        )
        if len(pat.findall(text)) != 1:
            raise SystemExit(f"marker {key}: expected exactly one block in {SI.name}")
        text = pat.sub(lambda _m, f=frag: f, text)
        done.append(key)
    SI.write_text(text)
    return done


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--splice",
        action="store_true",
        help="replace the generated blocks in supplementary_information.md",
    )
    args = ap.parse_args()

    inp = Inputs()
    names = inp.code_names()
    cn = inp.country_names()
    t27, _results = t27_sensitivity(inp)
    tables = [
        t11_checks(inp),
        t15_country(inp, cn),
        t16_counts(inp),
        t17_missingness(inp, names, cn),
        t18_network(inp),
        t19_structure(inp),
        t20_participation(inp),
        t21_within_between(inp),
        t22_span(inp),
        t23_mixing(inp, names),
        t24_geography(inp, cn),
        t25_funding(inp),
        t26_top(inp, cn),
        t27,
        t30_cohesion_full(inp),
    ]
    (OUT / "csv").mkdir(parents=True, exist_ok=True)
    (OUT / "md").mkdir(parents=True, exist_ok=True)
    written = []
    fragments = {}
    for t in tables:
        for p in t.parts:
            path = OUT / "csv" / f"{p.key}.csv"
            p.df.to_csv(path, index=False)
            written.append(str(path.relative_to(ROOT)))
        frag = render(t)
        path = OUT / "md" / f"{t.key}.md"
        path.write_text(frag + "\n")
        written.append(str(path.relative_to(ROOT)))
        fragments[t.key] = frag
    iv = pd.DataFrame(inline_values(inp))
    iv.to_csv(OUT / "inline_values.csv", index=False)
    written.append(str((OUT / "inline_values.csv").relative_to(ROOT)))
    spliced = splice(fragments) if args.splice else []
    manifest = {
        "script": str(Path(__file__).resolve().relative_to(ROOT)),
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "run": {
            "folder": RUN_REL,
            "label": inp.manifest["label"],
            "commit": inp.manifest["commit"],
            "created_at": inp.manifest["created_at"],
        },
        "inputs_sha256": dict(sorted(inp.read.items())),
        "written": written,
        "spliced_into": str(SI.relative_to(ROOT)) if spliced else None,
        "spliced_blocks": spliced,
    }
    (OUT / "build_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        f"{len(tables)} tables, {len(written)} files; inputs checked: {len(inp.read)}; "
        f"spliced: {', '.join(spliced) or 'none'}"
    )


if __name__ == "__main__":
    main()
