#!/usr/bin/env python3
"""Units as listed against standardized units, publication by publication: a check for
manuscript v12 (30 Nov 2026).

Why. Two analyses of the validated institution-level run count a publication's units as
listed, that is its distinct affiliation units before standardization: collaboration within
and between institutions (a13_within_between) and interdisciplinarity (a5_span, a6_size). Two
listed units of one institution can be the same department written in two ways. This script
counts both ways and saves what changes.

Definitions, in plain words.

- Publications. The eligible publications of the two analyses, and no others: network-series
  publications of 2016-2025 that list two or more distinct units
  (ai_diabetology.analysis_v2_1.eligible with the protocol's rule). A publication stays in the
  denominator when it is left with one unit after standardized units are counted once.
- Units as listed. The publication's distinct units (analysis_v2_1.publication_table, n_units:
  the "paper size" of the interdisciplinarity model).
- Units when standardized units are counted once ("standardized" in the column names). Each
  listed unit that belongs to a standardized unit (data/labels_v2/units_std/v2/std_units.parquet,
  rules v2; ai_diabetology.unit_level_v2.std_unit_node_map) is counted as that standardized
  unit, so two spellings of one department on one publication are one unit. A listed unit
  without a standardized unit stays as it is and counts as one unit. These are the units coded
  "unit not specified" (V23) and the units with no institution, which the rules do not
  standardize.
- A unit's institution. As listed: the institution the validated run gives the unit
  (ai_diabetology.network_v2_1.node_map, main). A standardized unit belongs to one institution,
  the institution of its listed units (unit_level_v2.std_unit_institutions; checked here).
- Within-institution pair. As listed: two distinct listed units of one institution
  (network_v2_1.unit_pair_table, has_within). When standardized units are counted once: two
  distinct counted units of one institution, by the same function. That is two different
  standardized units of the institution, or a standardized unit and a listed unit without one,
  or two listed units without one (they stay as they are, so the listed definition still holds
  for them). Two spellings of one department no longer make a pair. The manifest also gives the
  count under a stricter reading, in which a pair must hold at least one standardized unit
  (detail_pooled, within_pair_reading).
- Between-institution pair. Two units of different institutions (has_between). A standardized
  unit never joins units of two institutions, so this cannot change. The script checks that it
  does not change for any publication.
- A unit with no institution makes neither kind of pair, as in the run.
- Domains. As listed: a publication's span is the number of distinct domains (V01-V22) among
  its units' codes; "unit not specified" and unresolved units add no domain
  (analysis_v2_1.publication_table: span, span_ge_2, span_ge_3). With standardized units: each
  listed unit that has a standardized unit takes that standardized unit's domain (the most
  common domain of its member units, rule S5; unit_level_v2.std_unit_domains), and every other
  unit keeps its own code. One unit's domain can therefore change, and a span can fall or rise.

Worked example. A publication lists "Department of Endocrinology, Hospital A", "Dept. of
Endocrinology, Hospital A" and "Department of Radiology, Hospital A". As listed it has three
units and three within-institution pairs. The first two are one standardized unit, so with
standardized units counted once it has two units and one pair (endocrinology with radiology).
A publication that lists only the first two has two units and one pair as listed; counted
once it has one unit and no pair, and it stays in the denominator.

Inputs. The frozen tables the two validated runs read, named by their MANIFEST.json files
(outputs_v2/analysis_v2_1/institutions_validated and outputs_v2/analysis_v2_1/units_std_v2).
Every file read must have the sha256 the runs recorded. The guards of the runs' own drivers
are applied first (scripts/revision/a_run_v2_1.py: the labeling run finished and locked, the
cohort the one L1 built; scripts/revision/a_run_units_std_v2.py: the standardization rules
locked, the standardized-unit tables the ones the build wrote).

Checks. Nothing is written unless all of them hold; the script stops with an error otherwise.

1. Eligible publications: 12,546 pooled, and every year and the pooled count equal
   a5_span/span_by_year.csv (n_eligible).
2. Within-institution pair as listed: 58.2% pooled, and every year and the pooled count equal
   a13_within_between/pairs_by_window.csv (n_with_within; main analysis, all publications).
3. Two or more domains as listed: 82.3% pooled, and the counts equal span_by_year.csv
   (n_span_ge_2).
4. Three or more domains as listed: 49.8% pooled, and the counts equal span_by_year.csv
   (n_span_ge_3).

Also checked: the between-institution pair as listed equals pairs_by_window.csv
(n_with_between; 87.9% pooled) and is the same with standardized units counted once for every
publication; no publication gains a unit or a within-institution pair by the counting; and the
standardized units are the standardized-unit run's own. Over the network series, the
publications with at least one standardized unit, those with two or more, and the number of
standardized units equal the summary in that run's MANIFEST.json. And among the publications
with two or more standardized units (units without one left out, as that run does), those with
two standardized units of one institution, and of two institutions, equal that run's
a13_within_between/pairs_by_window.csv in every year and pooled.

Usage:
    python scripts/revision/listed_vs_standardized_units_v12.py [--out DIR]
Writes (default --out outputs_v2/analysis_v2_1/derived_v12):
    listed_vs_standardized_units.csv            one row per scope (2016-2025 pooled, then each
                                                year): eligible publications; mean and median
                                                units per publication, as listed and with
                                                standardized units counted once; and, as number
                                                and share of the eligible publications, those
                                                with fewer units counted once, those with two or
                                                more units counted once, those with a within- and
                                                a between-institution pair (both ways), and those
                                                spanning two or more and three or more domains
                                                (both ways). Shares are fractions of 1;
    listed_vs_standardized_units_MANIFEST.json  inputs with sha256 (all equal to the runs'), the
                                                script and its sha256, the commit, the date, the
                                                definitions, the four reproduction checks with
                                                their values, the further checks, counts that
                                                explain the table, and the table's sha256.
The table does not depend on the date or the commit: a rebuild from the same inputs is
byte-identical. No network access. The folder's MANIFEST.json belongs to
units_per_publication_v12.py and is not touched.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import analysis_v2_1 as an  # noqa: E402
from ai_diabetology import network_v2_1 as nw  # noqa: E402
from ai_diabetology import unit_level_v2 as ul  # noqa: E402
from ai_diabetology.analysis_v2_1 import GuardError  # noqa: E402

SCRIPT = "scripts/revision/listed_vs_standardized_units_v12.py"
DRIVER = "a_run_v2_1"  # the institution-level run's driver (scripts/revision)
UNIT_DRIVER = "a_run_units_std_v2"  # the standardized-unit run's driver
ANALYSIS = "config/analysis_v2_1.yaml"
RUN = "outputs_v2/analysis_v2_1/institutions_validated"
UNIT_RUN = "outputs_v2/analysis_v2_1/units_std_v2"
CLOSE_RUN = "outputs_v2/analysis_v2_1/units_std_v2_close_merged"  # read for its code record only
OUT = "outputs_v2/analysis_v2_1/derived_v12"
TABLE = "listed_vs_standardized_units.csv"
MANIFEST = "listed_vs_standardized_units_MANIFEST.json"
MODULES = (
    "src/ai_diabetology/analysis_v2_1.py",
    "src/ai_diabetology/network_v2_1.py",
    "src/ai_diabetology/unit_level_v2.py",
)
# the institution run's outputs the table is checked against
PAIRS = "a13_within_between/pairs_by_window.csv"
SPAN = "a5_span/span_by_year.csv"
RUN_FILES = (PAIRS, SPAN)
# the standardized-unit run's output the standardized units are checked against
UNIT_PAIRS = "a13_within_between/pairs_by_window.csv"
# the inputs of the institution run's driver that are read here (keys of its institution_inputs)
INPUT_KEYS = (
    "labels",
    "run_manifest",
    "protocol",
    "lock",
    "units",
    "occurrences",
    "cohort",
    "l1_manifest",
    "overrides",
    "institutions",
)
# the inputs both runs read: the standardized-unit run must record the same files
SHARED_KEYS = ("occurrences", "cohort", "institutions")
RULE = "at_least_2_units"  # the eligibility rule the column names assume ("two or more units")
# The values the manuscript reports for the pooled window (v12 Results; shares in percent, one
# decimal). The four reproduction checks: a table that does not give them is not written.
MANUSCRIPT = {
    "n_eligible": 12546,
    "share_within_pair_listed": 58.2,
    "share_span_ge_2_listed": 82.3,
    "share_span_ge_3_listed": 49.8,
}
MANUSCRIPT_BETWEEN = 87.9  # share with a between-institution pair, percent (not one of the four)
PAIR_COLUMNS = ["pmid", "unit_id", "year", "in_network_series"]
KINDS = ("listed", "standardized")
# number and share of the eligible publications, in the table's order
INDICATORS = (
    "fewer_units_standardized",
    "two_or_more_units_standardized",
    "within_pair_listed",
    "within_pair_standardized",
    "between_pair_listed",
    "between_pair_standardized",
    "span_ge_2_listed",
    "span_ge_2_standardized",
    "span_ge_3_listed",
    "span_ge_3_standardized",
)
COLUMNS = [
    "scope",
    "n_eligible",
    *[f"{stat}_units_{kind}" for kind in KINDS for stat in ("mean", "median")],
    *[f"{prefix}_{name}" for name in INDICATORS for prefix in ("n", "share")],
]
QUESTION = (
    "Do the two analyses that count a publication's units as listed (collaboration within and "
    "between institutions; interdisciplinarity) change when the listed units of one standardized "
    "unit are counted once?"
)
DEFINITIONS = {
    "publications": (
        "the eligible publications of the two analyses: network-series publications of the "
        "window with two or more distinct listed units (analysis_v2_1.eligible); the same "
        "denominator for every column"
    ),
    "listed": (
        "a publication's distinct units as listed, before standardization "
        "(analysis_v2_1.publication_table, n_units)"
    ),
    "standardized": (
        "the same units with the listed units of one standardized unit counted once "
        "(unit_level_v2.std_unit_node_map); a listed unit without a standardized unit (coded "
        "unit not specified, or with no institution) stays as it is and counts as one unit"
    ),
    "fewer_units_standardized": "the count with standardized units is smaller than as listed",
    "two_or_more_units_standardized": (
        "the publication still has two or more units with standardized units counted once "
        "(analysis_v2_1.eligible on that count)"
    ),
    "within_pair": (
        "two distinct units of one institution (network_v2_1.unit_pair_table, has_within). "
        "Standardized: two different standardized units of the institution, a standardized "
        "unit and a listed unit without one, or two listed units without one; two listed "
        "units of one standardized unit are not a pair"
    ),
    "between_pair": (
        "two units of different institutions (has_between); the same both ways for every "
        "publication, because a standardized unit belongs to one institution"
    ),
    "institution": (
        "network_v2_1.node_map, main; a standardized unit's institution is its listed units' "
        "(unit_level_v2.std_unit_institutions); a unit with no institution makes no pair"
    ),
    "span": (
        "distinct domains V01-V22 among the publication's units "
        "(analysis_v2_1.publication_table: span_ge_2, span_ge_3). Standardized: each listed "
        "unit with a standardized unit takes that standardized unit's domain "
        "(unit_level_v2.std_unit_domains, rule S5); every other unit keeps its own code"
    ),
    "shares": "number / n_eligible, as fractions of 1",
}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else ""


def load_script(name: str):
    """A driver of scripts/revision as a module: the runs' own input paths and guards."""
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------------------
# Inputs: the files the two validated runs read, and the outputs of theirs read here
# --------------------------------------------------------------------------------------


def institution_run_manifest(root: Path, run: str = RUN) -> dict[str, Any]:
    """The MANIFEST.json of the validated institution-level run (not a scratch run)."""
    path = root / run / "MANIFEST.json"
    if not path.exists():
        raise GuardError(f"{run}/MANIFEST.json does not exist: the validated run is not here.")
    man = json.loads(path.read_text())
    if man.get("stage") != "institutions" or man.get("label") != "validated" or man.get("scratch"):
        raise GuardError(
            f"{run} is not the validated institution-level run (stage {man.get('stage')!r}, "
            f"label {man.get('label')!r}, scratch {man.get('scratch')!r})."
        )
    return man


def unit_run_manifest(
    root: Path, run: str = UNIT_RUN, institution_run: str = RUN
) -> dict[str, Any]:
    """The MANIFEST.json of the standardized-unit run (not a scratch run), made beside this
    institution run: it must record the institution run's manifest as it is on disk."""
    path = root / run / "MANIFEST.json"
    if not path.exists():
        raise GuardError(f"{run}/MANIFEST.json does not exist: the unit-level run is not here.")
    man = json.loads(path.read_text())
    if man.get("stage") != "units_std_v2" or man.get("scratch"):
        raise GuardError(
            f"{run} is not the standardized-unit run (stage {man.get('stage')!r}, scratch "
            f"{man.get('scratch')!r})."
        )
    theirs = (man.get("inputs_sha256") or {}).get(f"{institution_run}/MANIFEST.json")
    if theirs != sha(root / institution_run / "MANIFEST.json"):
        raise GuardError(f"{run} was not computed beside the institution run in {institution_run}.")
    return man


def check_inputs(
    root: Path, paths: dict[str, Path], recorded: dict[str, str], run: str
) -> dict[str, str]:
    """sha256 of the inputs read here, each equal to the one a run's manifest records (fault: a
    table computed on another cohort, label table or standardized-unit table than the validated
    runs' would not answer the question about their numbers)."""
    inputs: dict[str, str] = {}
    problems = []
    for path in paths.values():
        rel = str(path.relative_to(root))
        if not path.exists():
            problems.append(f"{rel} is missing")
            continue
        inputs[rel] = sha(path)
        if rel not in recorded:
            problems.append(f"{rel} is not an input of the run")
        elif recorded[rel] != inputs[rel]:
            problems.append(f"{rel} differs from the file the run read")
    if problems:
        raise GuardError(f"The inputs are not those of {run}: " + "; ".join(problems) + ".")
    return inputs


def check_run_outputs(
    root: Path, man: dict[str, Any], run: str = RUN, files: tuple[str, ...] = RUN_FILES
) -> dict[str, str]:
    """sha256 of a run's outputs read here, each the file the run wrote."""
    recorded = man.get("outputs_sha256") or {}
    out: dict[str, str] = {}
    for rel in files:
        path = root / run / rel
        if not path.exists() or recorded.get(rel) != sha(path):
            raise GuardError(f"{run}/{rel} is not the file the validated run wrote.")
        out[f"{run}/{rel}"] = recorded[rel]
    return out


# --------------------------------------------------------------------------------------
# What each listed unit is counted as
# --------------------------------------------------------------------------------------


def counted_unit_table(
    institutions: pd.DataFrame, std_units: pd.DataFrame, codes: pd.Series
) -> pd.DataFrame:
    """One row per listed unit, with what it is counted as when standardized units are counted
    once: unit_id; institution (the validated run's: network_v2_1.node_map, main; NA for none);
    code (the unit's own final code); std_unit_id (NA for a unit without a standardized unit);
    standardized (it has one); counted_id (the standardized unit, or the unit itself);
    counted_code (the standardized unit's domain, or the unit's own code).

    Refused: everything unit_level_v2.std_unit_node_map refuses (a V23 unit or a unit without
    an institution with a standardized unit, a standardized unit at two institutions, tables
    that list different units or give a unit two institutions); a unit without a code; a unit
    whose code in the standardized-unit table is not the validated run's (the table was built
    from other labels); a standardized unit named like a listed unit; and a standardized unit
    whose institution is not its listed units' in the validated run."""
    nodes = nw.node_map(institutions, "main")
    std = ul.std_unit_node_map(std_units, institutions)
    t = pd.DataFrame(
        {
            "unit_id": nodes["unit_id"].astype(str).to_numpy(),
            "institution": nodes["node_id"].to_numpy(),
        }
    ).astype({"institution": "string"})
    std_of = pd.Series(std["node_id"].astype(object).to_numpy(), index=std["unit_id"].astype(str))
    su = t["unit_id"].map(std_of)
    cmap = pd.Series(codes.astype(str).to_numpy(), index=codes.index.astype(str))
    if cmap.index.duplicated().any():
        raise GuardError("The codes list a unit more than once.")
    t["code"] = t["unit_id"].map(cmap)
    if t["code"].isna().any():
        raise GuardError(f"{int(t['code'].isna().sum())} units have no code.")
    theirs = pd.Series(
        std_units["code"].astype(str).to_numpy(), index=std_units["unit_id"].astype(str)
    )
    differ = t["code"].to_numpy() != t["unit_id"].map(theirs).to_numpy()
    if differ.any():
        raise GuardError(
            f"{int(differ.sum())} units have another code in the standardized-unit table than "
            "in the validated run's labels (the standardized units were built from other labels)."
        )
    has = su.notna()
    clash = sorted(set(su[has]) & set(t["unit_id"]))
    if clash:
        raise GuardError(f"A standardized unit is named like a listed unit, e.g. {clash[:3]}.")
    own = su[has].map(ul.std_unit_institutions(std_units))
    listed = t.loc[has, "institution"]
    bad = own.isna().to_numpy() | listed.isna().to_numpy()
    bad |= own.astype(str).str.strip().to_numpy() != listed.astype(str).to_numpy()
    if bad.any():
        raise GuardError(
            f"{int(bad.sum())} units belong to a standardized unit whose institution is not the "
            "unit's own in the validated run."
        )
    dom = su.map(ul.std_unit_domains(std_units))
    if dom[has].isna().any():
        raise GuardError("A standardized unit has no domain.")
    t["std_unit_id"] = su.to_numpy()
    t["standardized"] = has.to_numpy()
    t["counted_id"] = np.where(has, su, t["unit_id"])
    t["counted_code"] = np.where(has, dom, t["code"])
    return t


def counted_node_map(units: pd.DataFrame) -> pd.DataFrame:
    """The node map network_v2_1.unit_pair_table takes, keyed on the counted units: a
    standardized unit, or a listed unit without one, and its institution (NA for none)."""
    m = units[["counted_id", "institution"]].drop_duplicates()
    if m["counted_id"].duplicated().any():
        raise GuardError("A standardized unit has listed units at two institutions.")
    return pd.DataFrame(
        {"unit_id": m["counted_id"].astype(str).to_numpy(), "node_id": m["institution"].to_numpy()}
    ).astype({"node_id": "string"})


def counted_occurrences(occ: pd.DataFrame, units: pd.DataFrame) -> pd.DataFrame:
    """The occurrences (analysis_v2_1.occurrence_table) with standardized units counted once:
    unit_id holds the counted unit and code its domain, de-duplicated on (pmid, counted unit),
    so that the analysis's own functions count units, pairs and domains on them."""
    u = units.set_index("unit_id")
    unit = occ["unit_id"].astype(str)
    unknown = ~unit.isin(u.index)
    if unknown.any():
        raise GuardError(
            f"{int(unit[unknown].nunique())} units on publications are not in the unit table."
        )
    out = occ.copy()
    out["unit_id"] = unit.map(u["counted_id"]).to_numpy()
    out["code"] = unit.map(u["counted_code"]).to_numpy()
    return out.drop_duplicates(["pmid", "unit_id"]).reset_index(drop=True)


# --------------------------------------------------------------------------------------
# The eligible publications, counted both ways
# --------------------------------------------------------------------------------------


def per_publication(
    cohort: pd.DataFrame,
    occ: pd.DataFrame,
    units: pd.DataFrame,
    window: tuple[int, int],
    rule: str = RULE,
) -> pd.DataFrame:
    """One row per eligible publication (as listed), counted both ways by the analysis's own
    functions: units, a within- and a between-institution pair, and the span outcomes; and
    whether its within-institution pairs with standardized units counted once include one with
    a standardized unit (within_standardized_with_std: not so when each such pair joins two
    listed units without a standardized unit).
    cohort: analysis_v2_1.prepare_cohort; occ: analysis_v2_1.occurrence_table; units:
    counted_unit_table."""
    if rule != RULE:
        raise GuardError(f"This check is written for the rule {RULE!r}; the protocol has {rule!r}.")
    pubs = an.publication_table(cohort, occ)
    elig = an.eligible(pubs, window, rule)
    counted = counted_occurrences(occ, units)
    pubs_c = an.publication_table(cohort, counted)
    still = set(an.eligible(pubs_c, window, rule)["pmid"])
    pubs_c = pubs_c.set_index("pmid")
    listed_nodes = units[["unit_id", "institution"]].rename(columns={"institution": "node_id"})
    pairs_l = nw.unit_pair_table(occ[PAIR_COLUMNS], listed_nodes).set_index("pmid")
    pairs_c = nw.unit_pair_table(counted[PAIR_COLUMNS], counted_node_map(units)).set_index("pmid")
    plain = occ.loc[occ["unit_id"].isin(units.loc[~units["standardized"], "unit_id"])]
    pairs_p = nw.unit_pair_table(plain[PAIR_COLUMNS], listed_nodes).set_index("pmid")
    pmid = elig["pmid"]
    if not pmid.isin(pairs_l.index).all():
        raise GuardError("An eligible publication has no row in the unit pair table.")
    with_std = (
        pairs_c["n_pairs_within"].reindex(pmid, fill_value=0).to_numpy()
        - pairs_p["n_pairs_within"].reindex(pmid, fill_value=0).to_numpy()
    )
    if (with_std < 0).any():
        raise GuardError("More pairs of units without a standardized unit than pairs in all.")
    return pd.DataFrame(
        {
            "pmid": pmid.to_numpy(),
            "year": elig["year"].to_numpy(),
            "n_units_listed": elig["n_units"].to_numpy(),
            "n_units_standardized": pubs_c["n_units"].reindex(pmid).to_numpy(),
            "two_or_more_units_standardized": pmid.isin(still).to_numpy(),
            "within_listed": pairs_l["has_within"].reindex(pmid).to_numpy(),
            "within_standardized": pairs_c["has_within"].reindex(pmid, fill_value=False).to_numpy(),
            "within_standardized_with_std": with_std > 0,
            "between_listed": pairs_l["has_between"].reindex(pmid).to_numpy(),
            "between_standardized": pairs_c["has_between"]
            .reindex(pmid, fill_value=False)
            .to_numpy(),
            "span_listed": elig["span"].to_numpy(),
            "span_standardized": pubs_c["span"].reindex(pmid).to_numpy(),
            "span_ge_2_listed": elig["span_ge_2"].to_numpy(),
            "span_ge_2_standardized": pubs_c["span_ge_2"].reindex(pmid).to_numpy(),
            "span_ge_3_listed": elig["span_ge_3"].to_numpy(),
            "span_ge_3_standardized": pubs_c["span_ge_3"].reindex(pmid).to_numpy(),
        }
    )


def check_per_publication(e: pd.DataFrame) -> list[str]:
    """What must hold for every publication whatever the data: counting standardized units once
    never adds a unit, leaves at least one, keeps two or more exactly when the count is two or
    more, never adds a within-institution pair, and leaves the between-institution pair as it
    is. Returns the checks passed, in words; stops on the first that fails."""
    n_l, n_s = e["n_units_listed"], e["n_units_standardized"]
    if (n_s > n_l).any() or (n_s < 1).any():
        raise GuardError("A publication has more units, or none, with standardized units counted.")
    if (e["two_or_more_units_standardized"] != (n_s >= 2)).any():
        raise GuardError("Two or more units with standardized units counted: the rule disagrees.")
    if (e["within_standardized"] & ~e["within_listed"]).any():
        raise GuardError("A publication gains a within-institution pair by the counting.")
    changed = e["between_standardized"] != e["between_listed"]
    if changed.any():
        raise GuardError(
            f"The between-institution pair changes for {int(changed.sum())} publications, e.g. "
            f"PMID {int(e.loc[changed, 'pmid'].iloc[0])}: a standardized unit joins institutions."
        )
    return [
        "no publication has more units with standardized units counted once, and none has none",
        "no publication gains a within-institution pair",
        "the between-institution pair is the same both ways for every publication",
    ]


# --------------------------------------------------------------------------------------
# The table
# --------------------------------------------------------------------------------------


def scopes(window: tuple[int, int]) -> list[tuple[str, tuple[int, int]]]:
    """The pooled window first, then each of its years."""
    lo, hi = window
    return [(f"{lo}-{hi}", (lo, hi))] + [(str(y), (y, y)) for y in range(lo, hi + 1)]


def summary_row(scope: str, g: pd.DataFrame) -> dict[str, Any]:
    n = len(g)
    row: dict[str, Any] = {"scope": scope, "n_eligible": n}
    for kind in KINDS:
        row[f"mean_units_{kind}"] = float(g[f"n_units_{kind}"].mean()) if n else float("nan")
        row[f"median_units_{kind}"] = float(g[f"n_units_{kind}"].median()) if n else float("nan")
    flags = {
        "fewer_units_standardized": g["n_units_standardized"] < g["n_units_listed"],
        "two_or_more_units_standardized": g["two_or_more_units_standardized"],
        "within_pair_listed": g["within_listed"],
        "within_pair_standardized": g["within_standardized"],
        "between_pair_listed": g["between_listed"],
        "between_pair_standardized": g["between_standardized"],
        "span_ge_2_listed": g["span_ge_2_listed"],
        "span_ge_2_standardized": g["span_ge_2_standardized"],
        "span_ge_3_listed": g["span_ge_3_listed"],
        "span_ge_3_standardized": g["span_ge_3_standardized"],
    }
    for name in INDICATORS:
        k = int(flags[name].sum())
        row[f"n_{name}"] = k
        row[f"share_{name}"] = k / n if n else float("nan")
    return row


def summarize(e: pd.DataFrame, window: tuple[int, int]) -> pd.DataFrame:
    """listed_vs_standardized_units.csv: one row per scope, the pooled window first."""
    rows = [
        summary_row(label, e.loc[e["year"].between(lo, hi)]) for label, (lo, hi) in scopes(window)
    ]
    return pd.DataFrame(rows, columns=COLUMNS)


def percent(k: int, n: int) -> float:
    """A share as the manuscript prints it: percent, one decimal."""
    return round(100 * k / n, 1) if n else float("nan")


def _same_counts(mine: pd.Series, theirs: pd.Series, what: str, source: str) -> None:
    """Two scope -> count series must be equal, scope by scope."""
    if theirs.index.duplicated().any():
        raise GuardError(f"{source} lists a scope more than once.")
    a = mine.astype("int64").sort_index()
    b = theirs.astype("int64").sort_index()
    if list(a.index) != list(b.index):
        raise GuardError(f"{what}: the years and the pooled window differ from {source}.")
    bad = a.index[(a != b).to_numpy()]
    if len(bad):
        s = bad[0]
        raise GuardError(
            f"{what} differ from {source} in {len(bad)} rows, e.g. {s}: {int(a[s])} here, "
            f"{int(b[s])} there."
        )


def pair_rows(pairs: pd.DataFrame, pooled: str) -> pd.DataFrame:
    """The rows of a run's pairs_by_window.csv for every year and for the pooled window, by
    window: the main analysis and all publications (not the periods, the 2019-2025 windows, a
    sensitivity analysis or a funding category)."""
    window = pairs["window"].astype(str)
    keep = (
        pairs["variant"].eq("main")
        & pairs["group_kind"].eq("all")
        & (pairs["family"].eq("year") | (pairs["family"].eq("pooled") & window.eq(pooled)))
    )
    return pairs.loc[keep].assign(window=window[keep]).set_index("window")


def check_reproduction(
    table: pd.DataFrame,
    run_files: dict[str, pd.DataFrame],
    window: tuple[int, int],
    manuscript: dict[str, float] | None = None,
    between: float | None = MANUSCRIPT_BETWEEN,
    run: str = RUN,
) -> dict[str, Any]:
    """The four reproduction checks (module docstring) and the between-institution check: the
    pooled values are the manuscript's, and every year and the pooled window equal the validated
    run's saved outputs. Returns the checks with their values; stops on the first that is off."""
    want = MANUSCRIPT if manuscript is None else manuscript
    pooled = f"{window[0]}-{window[1]}"
    t = table.assign(scope=table["scope"].astype(str)).set_index("scope")
    if t.index.duplicated().any() or pooled not in t.index:
        raise GuardError("The table needs one row per scope, the pooled window among them.")
    span = run_files[SPAN].assign(year=lambda d: d["year"].astype(str)).set_index("year")
    pairs = pair_rows(run_files[PAIRS], pooled)
    n = int(t.loc[pooled, "n_eligible"])
    if n != int(want["n_eligible"]):
        raise GuardError(
            f"Eligible publications, {pooled}: {n} here; the manuscript reports "
            f"{int(want['n_eligible'])}."
        )
    _same_counts(t["n_eligible"], span["n_eligible"], "Eligible publications", SPAN)
    _same_counts(t["n_eligible"], pairs["n_eligible"], "Eligible publications", PAIRS)
    checks = [
        {
            "check": "eligible publications (two or more distinct listed units)",
            "scope": pooled,
            "manuscript": int(want["n_eligible"]),
            "value": n,
            "saved_outputs": [
                f"{run}/{SPAN} (n_eligible): equal in every year and pooled",
                f"{run}/{PAIRS} (n_eligible; main analysis, all publications): equal in every "
                "year and pooled",
            ],
            "passed": True,
        }
    ]
    for column, what, source, theirs in (
        (
            "within_pair_listed",
            "Publications with a within-institution pair as listed",
            PAIRS,
            pairs["n_with_within"],
        ),
        (
            "span_ge_2_listed",
            "Publications spanning two or more domains as listed",
            SPAN,
            span["n_span_ge_2"],
        ),
        (
            "span_ge_3_listed",
            "Publications spanning three or more domains as listed",
            SPAN,
            span["n_span_ge_3"],
        ),
    ):
        k = int(t.loc[pooled, f"n_{column}"])
        got, expected = percent(k, n), float(want[f"share_{column}"])
        if got != expected:
            raise GuardError(
                f"{what}, {pooled}: {k} of {n}, {got}% here; the manuscript reports {expected}%."
            )
        _same_counts(t[f"n_{column}"], theirs, what, source)
        checks.append(
            {
                "check": what[0].lower() + what[1:] + ", share of the eligible publications",
                "scope": pooled,
                "manuscript_percent": expected,
                "value_percent": got,
                "n": k,
                "n_eligible": n,
                "share": k / n,
                "saved_outputs": [
                    f"{run}/{source} ({theirs.name}): equal in every year and pooled"
                ],
                "passed": True,
            }
        )
    same = t["n_between_pair_listed"] == t["n_between_pair_standardized"]
    if not same.all():
        raise GuardError(
            f"The between-institution pair changes in {list(t.index[~same.to_numpy()])} when "
            "standardized units are counted once."
        )
    _same_counts(
        t["n_between_pair_listed"],
        pairs["n_with_between"],
        "Publications with a between-institution pair as listed",
        PAIRS,
    )
    k = int(t.loc[pooled, "n_between_pair_listed"])
    if between is not None and percent(k, n) != float(between):
        raise GuardError(
            f"Publications with a between-institution pair, {pooled}: {k} of {n}, "
            f"{percent(k, n)}% here; the manuscript reports {float(between)}%."
        )
    return {
        "reproduction_checks": checks,
        "between_institution_pair": {
            "scope": pooled,
            "manuscript_percent": between,
            "value_percent": percent(k, n),
            "n_listed": k,
            "n_standardized": int(t.loc[pooled, "n_between_pair_standardized"]),
            "n_eligible": n,
            "saved_outputs": [f"{run}/{PAIRS} (n_with_between): equal in every year and pooled"],
            "same_both_ways_in_every_scope": True,
            "passed": True,
        },
    }


# --------------------------------------------------------------------------------------
# The standardized units against the standardized-unit run
# --------------------------------------------------------------------------------------


def check_against_unit_run(
    cohort: pd.DataFrame,
    occ: pd.DataFrame,
    units: pd.DataFrame,
    summary: dict[str, Any],
    run: str = UNIT_RUN,
) -> dict[str, int]:
    """The standardized units counted here are the standardized-unit run's own: four counts of
    the summary in its MANIFEST.json, over the network series, recomputed from the occurrences
    and the unit table (fault: a unit table read or joined another way would give other
    standardized units than the run the manuscript reports). Returns the counts; stops on a
    difference."""
    o = occ.loc[occ["in_network_series"].astype(bool)]
    su = o["unit_id"].astype(str).map(units.set_index("unit_id")["std_unit_id"])
    k = su.groupby(o["pmid"]).nunique()
    mine = {
        "network_series": int(cohort["in_network_series"].sum()),
        "publications_with_a_standardized_unit": int((k >= 1).sum()),
        "publications_with_two_or_more_standardized_units": int((k >= 2).sum()),
        "standardized_units_in_network_series": int(su.nunique()),
    }
    for key, value in mine.items():
        if key not in summary:
            raise GuardError(f"{run}/MANIFEST.json has no summary count {key!r}.")
        if int(summary[key]) != value:
            raise GuardError(
                f"{key}: {value} here, {int(summary[key])} in {run}/MANIFEST.json (the "
                "standardized units counted here are not that run's)."
            )
    return mine


def check_unit_run_pairs(
    occ: pd.DataFrame,
    units: pd.DataFrame,
    theirs: pd.DataFrame,
    window: tuple[int, int],
    run: str = UNIT_RUN,
) -> dict[str, Any]:
    """The standardized units against a saved output of the standardized-unit run. That run
    leaves out the units without a standardized unit and counts, among the publications with two
    or more standardized units, those with two standardized units of one institution and those
    with standardized units of two institutions. The same counts from the unit table here must
    equal its a13_within_between/pairs_by_window.csv in every year and pooled. Returns the
    pooled counts; stops on a difference."""
    counted = counted_occurrences(occ, units)
    is_std = counted["unit_id"].isin(units.loc[units["standardized"], "counted_id"])
    upt = nw.unit_pair_table(counted.loc[is_std, PAIR_COLUMNS], counted_node_map(units))
    rows = []
    for label, (lo, hi) in scopes(window):
        g = upt.loc[upt["year"].between(lo, hi)]
        rows.append(
            {
                "scope": label,
                "n_eligible": len(g),
                "n_with_within": int(g["has_within"].sum()),
                "n_with_between": int(g["has_between"].sum()),
            }
        )
    mine = pd.DataFrame(rows).set_index("scope")
    pooled = f"{window[0]}-{window[1]}"
    t = pair_rows(theirs, pooled)
    source = f"{run}/{UNIT_PAIRS}"
    for column, what in (
        ("n_eligible", "Publications with two or more standardized units"),
        ("n_with_within", "Publications with two standardized units of one institution"),
        ("n_with_between", "Publications with standardized units of two institutions"),
    ):
        _same_counts(mine[column], t[column], what, source)
    return {
        "scope": pooled,
        "publications_with_two_or_more_standardized_units": int(mine.loc[pooled, "n_eligible"]),
        "with_two_standardized_units_of_one_institution": int(mine.loc[pooled, "n_with_within"]),
        "with_standardized_units_of_two_institutions": int(mine.loc[pooled, "n_with_between"]),
    }


# --------------------------------------------------------------------------------------
# Build and write
# --------------------------------------------------------------------------------------


def pooled_detail(e: pd.DataFrame, occ: pd.DataFrame, units: pd.DataFrame) -> dict[str, Any]:
    """Counts over the eligible publications that explain the table (for the manifest): how many
    of their listed units have a standardized unit, by how many units publications shrink, in
    which direction spans move, and how much the within-institution share depends on counting
    pairs of two listed units without a standardized unit."""
    u = units.set_index("unit_id")
    o = occ.loc[occ["pmid"].isin(e["pmid"])]
    has = o["unit_id"].map(u["standardized"]).astype(bool)
    v23 = o["code"].eq(an.UNIT_NOT_SPECIFIED) & ~has
    no_inst = o["unit_id"].map(u["institution"]).isna().to_numpy() & ~has
    n = len(e)
    fewer = (e["n_units_listed"] - e["n_units_standardized"]).value_counts().sort_index()
    strict = int(e["within_standardized_with_std"].sum())
    return {
        "listed_units_on_eligible_publications": {
            "meaning": "publication x distinct listed unit",
            "n": len(o),
            "with_a_standardized_unit": int(has.sum()),
            "without_one": int((~has).sum()),
            "without_one_coded_unit_not_specified": int(v23.sum()),
            "without_one_with_no_institution": int(no_inst.sum()),
            "without_one_both": int((v23 & no_inst).sum()),
        },
        "publications_by_units_fewer": {str(int(k)): int(v) for k, v in fewer.items()},
        "span": {
            "publications_with_a_lower_span_standardized": int(
                (e["span_standardized"] < e["span_listed"]).sum()
            ),
            "publications_with_a_higher_span_standardized": int(
                (e["span_standardized"] > e["span_listed"]).sum()
            ),
            "why_a_span_can_rise": (
                "a listed unit takes its standardized unit's domain (the most common domain of "
                "the standardized unit's member units), which can differ from the unit's own code"
            ),
        },
        "within_pair_reading": {
            "in_the_table": (
                "two listed units without a standardized unit at one institution still count "
                "as a pair (the listed definition)"
            ),
            "n_within_pair_standardized": int(e["within_standardized"].sum()),
            "stricter_reading": (
                "a pair needs at least one standardized unit: publications whose only "
                "within-institution pairs join two listed units without a standardized unit "
                "are left out"
            ),
            "n_within_pair_standardized_stricter": strict,
            "share_within_pair_standardized_stricter": strict / n if n else float("nan"),
        },
    }


def check_std_table(std_units: pd.DataFrame, std_table: pd.DataFrame) -> int:
    """std_unit_table.parquet (one row per standardized unit) agrees with std_units.parquet
    (one row per listed unit) on the standardized units, their institution and their domain.
    Returns the number of standardized units."""
    inst = ul.std_unit_institutions(std_units)
    dom = ul.std_unit_domains(std_units)
    t = std_table.set_index(std_table["std_unit_id"].astype(str))
    if t.index.duplicated().any() or set(t.index) != set(inst.index):
        raise GuardError("The two standardized-unit tables list different standardized units.")
    if (t["institution_id"].astype(str).reindex(inst.index) != inst).any():
        raise GuardError("The two standardized-unit tables give a unit two institutions.")
    if (t["std_domain"].astype(str).reindex(dom.index) != dom).any():
        raise GuardError("The two standardized-unit tables give a unit two domains.")
    return len(inst)


def module_record(root: Path, runs: dict[str, dict[str, Any] | None]) -> dict[str, Any]:
    """sha256 of the analysis modules whose functions do the counting, and for each run whether
    its manifest records the same file (None: the run did not record that module, or is not
    here). A module changed after a run is not an error: the checks compare this script's values
    with the runs' saved outputs."""
    out: dict[str, Any] = {}
    for rel in MODULES:
        now = sha(root / rel)
        same: dict[str, bool | None] = {}
        for name, man in runs.items():
            recorded = ((man or {}).get("modules_sha256") or {}).get(rel)
            same[name] = None if recorded is None else recorded == now
        out[rel] = {"sha256": now, "same_as_recorded_by": same}
    return out


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, float) and not np.isfinite(obj):
        return None
    if hasattr(obj, "item"):
        return _json_safe(obj.item())
    return obj


def build(root: Path = ROOT) -> dict[str, Any]:
    """Everything that is written, after every check: the table and the manifest's record of
    inputs, definitions and checks. Also the per-publication rows (not written)."""
    driver = load_script(DRIVER)
    unit_driver = load_script(UNIT_DRIVER)
    theirs = (unit_driver.INST_RUN, unit_driver.TARGET, unit_driver.CLOSE_TARGET)
    if theirs != (RUN, UNIT_RUN, CLOSE_RUN):
        raise GuardError("The standardized-unit driver names other run folders than this script.")
    analysis = root / ANALYSIS
    cfg = yaml.safe_load(analysis.read_text())
    if cfg.get("status") != "committed_before_results":
        raise GuardError("The analysis protocol is not marked committed_before_results.")
    settings = an.settings_from_protocol(cfg)
    man = institution_run_manifest(root)
    uman = unit_run_manifest(root)
    protocol = man.get("analysis_protocol") or {}
    if protocol.get("path") != ANALYSIS or protocol.get("sha256") != sha(analysis):
        raise GuardError(f"{ANALYSIS} is not the protocol the validated run followed.")
    all_paths = driver.institution_inputs(root, cfg, "validated")
    paths = {key: all_paths[key] for key in INPUT_KEYS}
    inputs = check_inputs(root, paths, man.get("inputs_sha256") or {}, RUN)
    std_paths = {
        "analysis_protocol": analysis,
        "rules": root / unit_driver.RULES,
        "rules_lock": root / unit_driver.LOCK,
        "std_units": root / unit_driver.STD_UNITS,
        "std_unit_table": root / unit_driver.STD_TABLE,
        "std_manifest": root / unit_driver.STD_MANIFEST,
        "std_summary": root / unit_driver.STD_SUMMARY,
        **{key: paths[key] for key in SHARED_KEYS},
    }
    inputs |= check_inputs(root, std_paths, uman.get("inputs_sha256") or {}, UNIT_RUN)
    run_outputs = check_run_outputs(root, man)
    run_outputs |= check_run_outputs(root, uman, UNIT_RUN, (UNIT_PAIRS,))
    rules = unit_driver.check_rules(root)
    problems = driver.check_l1_manifest(root, paths, settings.hand_check, cfg["cohort"])
    if problems:
        raise GuardError("The cohort is not the one L1 built and froze: " + "; ".join(problems))
    codes, guard = driver.guarded_codes(paths, driver.DOMAIN_SOURCE)

    cohort = pd.read_parquet(paths["cohort"])
    occurrences = pd.read_parquet(paths["occurrences"], columns=["pmid", "unit_id"])
    institutions = pd.read_parquet(paths["institutions"])
    std_units = pd.read_parquet(std_paths["std_units"])
    std_table = pd.read_parquet(std_paths["std_unit_table"])
    c = an.prepare_cohort(cohort, settings.max_year)
    occ = an.occurrence_table(occurrences, codes, c)
    units = counted_unit_table(institutions, std_units, codes)
    n_std = check_std_table(std_units, std_table)
    unit_run_counts = check_against_unit_run(c, occ, units, uman.get("summary") or {})
    unit_run_pairs = check_unit_run_pairs(
        occ, units, pd.read_csv(root / UNIT_RUN / UNIT_PAIRS), settings.primary
    )
    e = per_publication(c, occ, units, settings.primary, settings.eligible_rule)
    invariants = check_per_publication(e)
    table = summarize(e, settings.primary)
    checks = check_reproduction(
        table, {rel: pd.read_csv(root / RUN / rel) for rel in RUN_FILES}, settings.primary
    )
    close = root / CLOSE_RUN / "MANIFEST.json"
    modules = module_record(
        root,
        {
            RUN: man,
            UNIT_RUN: uman,
            CLOSE_RUN: json.loads(close.read_text()) if close.exists() else None,
        },
    )
    return {
        "table": table,
        "per_publication": e,
        "record": {
            "question": QUESTION,
            "runs": {
                "institutions": {
                    "folder": RUN,
                    "label": man.get("label"),
                    "commit": man.get("commit"),
                    "created_at": man.get("created_at"),
                    "manifest_sha256": sha(root / RUN / "MANIFEST.json"),
                },
                "standardized_units": {
                    "folder": UNIT_RUN,
                    "stage": uman.get("stage"),
                    "commit": uman.get("commit"),
                    "created_at": uman.get("created_at"),
                    "manifest_sha256": sha(root / UNIT_RUN / "MANIFEST.json"),
                },
            },
            "analysis_protocol": {"path": ANALYSIS, "sha256": sha(analysis)},
            "inputs_sha256": inputs,
            "inputs_equal_the_runs": True,
            "run_outputs_checked_sha256": run_outputs,
            "guards": {
                "labeling": guard,
                "standardization_rules": rules,
                "standardized_unit_tables": (
                    f"std_units.parquet and std_unit_table.parquet agree on {n_std} "
                    "standardized units, their institutions and their domains; each unit's "
                    "code and institution are the validated run's"
                ),
            },
            "window": list(settings.primary),
            "eligible_rule": settings.eligible_rule,
            "definitions": DEFINITIONS,
            "unit_table": {
                "listed_units": len(units),
                "with_a_standardized_unit": int(units["standardized"].sum()),
                "standardized_units": int(units.loc[units["standardized"], "counted_id"].nunique()),
                "without_one": int((~units["standardized"]).sum()),
            },
            **checks,
            "checks_for_every_publication": invariants,
            "standardized_unit_run_check": {
                "network_series": {
                    "meaning": (
                        "over the network series, recomputed here from the occurrences and the "
                        f"unit table; each equals the summary of {UNIT_RUN}/MANIFEST.json"
                    ),
                    **unit_run_counts,
                },
                "pairs_by_window": {
                    "meaning": (
                        "units without a standardized unit left out, as in that run; each count "
                        f"equals {UNIT_RUN}/{UNIT_PAIRS} (n_eligible, n_with_within, "
                        "n_with_between) in every year and pooled"
                    ),
                    **unit_run_pairs,
                },
                "passed": True,
            },
            "detail_pooled": pooled_detail(e, occ, units),
            "analysis_modules": modules,
        },
    }


def write(result: dict[str, Any], out: Path) -> dict[str, str]:
    """The table and its manifest under out; returns the table's sha256. Never writes the
    folder's MANIFEST.json (units_per_publication_v12.py's)."""
    out.mkdir(parents=True, exist_ok=True)
    result["table"].to_csv(out / TABLE, index=False)
    outputs = {TABLE: sha(out / TABLE)}
    me = Path(__file__).resolve()
    now = datetime.now(UTC)
    manifest = {
        "script": SCRIPT,
        "script_sha256": sha(me),
        "drivers": {
            f"scripts/revision/{name}.py": sha(ROOT / f"scripts/revision/{name}.py")
            for name in (DRIVER, UNIT_DRIVER)
        },
        "created_at": now.isoformat(timespec="seconds"),
        "created_at_local": now.astimezone().isoformat(timespec="seconds"),
        "commit": git("rev-parse", "HEAD"),
        "script_committed_unchanged": bool(git("ls-files", "--", SCRIPT))
        and not git("status", "--porcelain", "--", SCRIPT),
        **result["record"],
        "versions": {
            "python": sys.version.split()[0],
            "numpy": np.__version__,
            "pandas": pd.__version__,
        },
        "outputs_sha256": outputs,
    }
    (out / MANIFEST).write_text(json.dumps(_json_safe(manifest), indent=2) + "\n")
    return outputs


def main(argv: list[str] | None = None) -> dict[str, Any]:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=ROOT / OUT, help="folder for the outputs")
    args = ap.parse_args(argv)
    result = build()
    out = args.out.resolve()
    write(result, out)
    pooled = result["table"].iloc[0]
    print(f"Wrote {out / TABLE} and {out / MANIFEST}")
    print(f"{pooled['scope']}: {int(pooled['n_eligible']):,} eligible publications")
    for name in INDICATORS:
        k, share = int(pooled[f"n_{name}"]), 100 * float(pooled[f"share_{name}"])
        print(f"  {name}: {k:,} ({share:.2f}%)")
    for kind in KINDS:
        print(
            f"  units per publication, {kind}: mean {pooled[f'mean_units_{kind}']:.3f}, median "
            f"{pooled[f'median_units_{kind}']:g}"
        )
    for check in result["record"]["reproduction_checks"]:
        value = check.get("value_percent", check.get("value"))
        print(f"checked: {check['check']}: {value}")
    return result


if __name__ == "__main__":
    main()
