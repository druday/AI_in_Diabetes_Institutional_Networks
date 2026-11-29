"""Plan step L1: the cohort table, with the publication series and the network series.

The rules are those of config/analysis_v2_1.yaml (cohort) and plan L1; `EXPECTED_RULES` lists
each one, and a protocol that says otherwise stops the build (`check_rules`).

Membership (`cohort_members`):

- the May 2026 cohort (data/processed/publications.parquet), dated by the PubMed DP year that
  `affiliations.approximate_publication_date` reads, capped at max_year (2025);
- the PMIDs recovered in L1 that no May retrieval returned and that pass the screening, carry an
  affiliation and are dated within the cap (the rule the unit table, l2_build_units.py, used);
  a recovered PMID that a May retrieval did return is judged by the May pipeline's own steps;
- no_affiliation: exclude. Records without an affiliation are not in the cohort (as submitted);
- unparsed_dp: publication_series_only, year from the DP text. A retrieved record that passes
  every step of the submitted pipeline except the date parser ("2022 Winter", "2020 Nov/Dec")
  joins with the four-digit year that opens its DP text, if that year is within the cap. The
  frozen unit table was built without these records, so they are not unit-table members, have
  n_units 0 and are outside the network series.

Series (`series_from_flags`):

- errata (PT "Published Erratum") and retraction notices (PT "Retraction Notice" or "Retraction
  of Publication") are notices, not publications: in neither series;
- a preprint (PT "Preprint") whose published version is in the cohort, by the automated screen
  confirmed by the hand check of every candidate pair, is a duplicate: in neither series. A
  preprint without one is in the publication series only;
- distinct PMIDs sharing a DOI are one publication: the lowest PMID is kept, the others carry
  doi_duplicate_of (the kept PMID) and are in neither series. Errata, retraction notices and
  preprints are not grouped by DOI (preprints are matched by the preprint screen, which also
  compares DOIs);
- meeting abstracts are identified by PMID (none carries the PT "Congress"): publication series
  only, flagged;
- retracted publications (PT "Retracted Publication") stay in both series, flagged (s11 drops
  them);
- the network series also needs a unit-table member (unparsed-DP records are not).

Columns of the cohort table (`COHORT_COLUMNS`), one row per cohort PMID:

    pmid                   int64  PubMed ID
    year                   int64  DP year (parsed; for unparsed-DP records, from the DP text)
    year_source            str    "dp_parsed" or "dp_text"
    source                 str    the retrieval whose copy of the record was read
    cohort_origin          str    "may2026_cohort", "l1_addition" or "unparsed_dp"
    unit_table_member      bool   in the population the frozen unit table was built over
    is_erratum             bool   PT Published Erratum
    is_retraction_notice   bool   PT Retraction Notice / Retraction of Publication
    is_preprint            bool   PT Preprint
    preprint_duplicate     bool   preprint with a hand-confirmed published version in the cohort
    doi_duplicate_of       str    the kept (lower) PMID sharing this record's DOI, else ""
    is_meeting_abstract    bool   one of the protocol's meeting-abstract PMIDs
    is_retracted           bool   PT Retracted Publication
    in_publication_series  bool   annual counts (A1, A2), geography counts (A9)
    in_network_series      bool   every other analysis
    n_raw_strings          int64  distinct stripped affiliation strings (AD)
    n_units                int64  distinct L2 units (unit_occurrences on pmid and unit_id)

Every function here is pure: it reads records and tables passed in and writes nothing.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any

import pandas as pd

from ai_diabetology.affiliations import (
    approximate_publication_date,
    extract_affiliation_entries,
    record_passes_screening,
)

ERRATUM = "Published Erratum"
PREPRINT = "Preprint"
RETRACTED = "Retracted Publication"
# PubMed's type for a retraction notice; older records and the MeSH name use the second form
# (the raw records of May and November 2026 hold only the first).
RETRACTION_NOTICE_TYPES = frozenset({"Retraction Notice", "Retraction of Publication"})
RETRACTION_NOTICE = "Retraction Notice"
CONGRESS = "Congress"

ORIGIN_MAY = "may2026_cohort"
ORIGIN_ADDITION = "l1_addition"
ORIGIN_UNPARSED_DP = "unparsed_dp"
UNIT_TABLE_ORIGINS = frozenset({ORIGIN_MAY, ORIGIN_ADDITION})

# The rule values this module implements; a protocol that says otherwise stops the build.
EXPECTED_RULES = {
    "year": "pubmed_dp_year",
    "errata": "exclude_everywhere",
    "preprints.with_published_version": "exclude_everywhere",
    "preprints.without_published_version": "publication_series_only",
    "meeting_abstracts.rule": "publication_series_flagged_only",
    "retracted": "keep_flagged",
    "retraction_notices": "exclude_everywhere",
    "doi_duplicates": "keep_lower_pmid",
    "no_affiliation": "exclude",
    "unparsed_dp.rule": "publication_series_only",
    "unparsed_dp.year_from": "dp_text",
    "unparsed_dp.min_year": 1988,
    "preprint_screen.hand_check": "required",
}
# Protocol cohort entries that are parameters read by the build, not rules.
PARAMETER_KEYS = frozenset({"table", "max_year", "meeting_abstracts.pmids"})

# The L1 manifest's preprint-screen status once the hand check is applied (read by a_run_v2_1).
HAND_CHECK_APPLIED = "hand check applied"

COHORT_COLUMNS = [
    "pmid",
    "year",
    "year_source",
    "source",
    "cohort_origin",
    "unit_table_member",
    "is_erratum",
    "is_retraction_notice",
    "is_preprint",
    "preprint_duplicate",
    "doi_duplicate_of",
    "is_meeting_abstract",
    "is_retracted",
    "in_publication_series",
    "in_network_series",
    "n_raw_strings",
    "n_units",
]
INT_COLUMNS = ("pmid", "year", "n_raw_strings", "n_units")
STR_COLUMNS = ("year_source", "source", "cohort_origin", "doi_duplicate_of")
FLAG_COLUMNS = [c for c in COHORT_COLUMNS if c not in INT_COLUMNS and c not in STR_COLUMNS]
SERIES_COLUMNS = ("in_publication_series", "in_network_series")

CANDIDATE_COLUMNS = [
    "preprint_pmid",
    "published_pmid",
    "published_doi",
    "methods",
    "published_in_cohort",
    "preprint_title",
    "published_title",
    "preprint_first_author",
    "published_first_author",
    "duplicate_yes_no",
    "note",
]
# A candidate pair is identified by these three columns (published_doi is set only for a linked
# version with no PMID).
HANDCHECK_KEY = ("preprint_pmid", "published_pmid", "published_doi")
HANDCHECK_ANSWERS = {"yes": True, "no": False}

DOI_DUPLICATE_COLUMNS = [
    "duplicate_pmid",
    "kept_pmid",
    "shared_dois",
    "duplicate_title",
    "kept_title",
]

# Methods of the automated preprint duplicate screen (recorded in the manifests).
SCREEN_METHODS = {
    "update_in_pmid": "PMID in the preprint's PubMed 'Update in' (UIN) link",
    "update_in_doi": "DOI in the preprint's 'Update in' link equals a cohort record's DOI",
    "update_of_pmid": "a cohort record's 'Update of' (UOF) link names the preprint's PMID",
    "update_of_doi": "a cohort record's 'Update of' link names the preprint's DOI",
    "same_doi": "the preprint's own DOI equals a cohort record's own DOI",
    "title_first_author": "normalized title and first-author surname equal a cohort record's",
}

# Why a cohort PMID is outside a series, in the order the rules apply (`series_note`).
SERIES_NOTES = (
    "erratum_excluded_everywhere",
    "retraction_notice_excluded_everywhere",
    "preprint_duplicate_excluded_everywhere",
    "doi_duplicate_excluded_everywhere",
    "meeting_abstract_publication_series_only",
    "preprint_without_published_version_publication_series_only",
    "unparsed_dp_publication_series_only",
    "both_series",
)
PUBLICATION_SERIES_NOTES = frozenset(SERIES_NOTES[4:])
NETWORK_SERIES_NOTES = frozenset({"both_series"})

_PMID_LINK = re.compile(r"PMID:\s*(\d+)")
_DOI = re.compile(r"\b(10\.\d{4,9}/\S+)", re.IGNORECASE)
_TAGGED_DOI = re.compile(r"(\S+)\s*\[doi\]", re.IGNORECASE)
_LEADING_YEAR = re.compile(r"\s*(\d{4})")
_PMID_TEXT = re.compile(r"\d+")


# --- record helpers ---------------------------------------------------------------------------


def as_list(value: Any) -> list[str]:
    """A MEDLINE field as a list of strings (a single value is one item, a missing one none)."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return [str(v) for v in value if v is not None]


def publication_types(record: Mapping[str, Any]) -> set[str]:
    return {t.strip() for t in as_list(record.get("PT")) if t.strip()}


def is_retraction_notice(types: set[str]) -> bool:
    return bool(types & RETRACTION_NOTICE_TYPES)


def dp_year(record: Mapping[str, Any]) -> int | None:
    """The PubMed DP year as the submitted pipeline read it (None when the date is not parsed)."""
    date = approximate_publication_date(record.get("DP"))
    return None if pd.isna(date) else int(date.year)


def dp_year_text(record: Mapping[str, Any]) -> int | None:
    """The four-digit year that opens the DP text (the year of an unparsed-DP record)."""
    m = _LEADING_YEAR.match(str(record.get("DP") or ""))
    return int(m.group(1)) if m else None


def affiliation_strings(value: Any) -> list[str]:
    """Distinct non-empty affiliation strings, stripped, in order of first appearance. A
    record's AD may be one string or a list; publications.parquet holds a JSON list."""
    seen: dict[str, None] = {}
    for ad in as_list(value):
        if ad.strip():
            seen.setdefault(ad.strip(), None)
    return list(seen)


def parquet_affiliations(value: Any) -> list[str]:
    """affiliation_raw as publications.parquet stores it (a JSON list) -> distinct strings."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            value = [value]
    return affiliation_strings(value)


def normalize_title(text: Any) -> str:
    folded = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", folded.lower())).strip()


def first_author_surname(record: Mapping[str, Any]) -> str:
    """The first author's surname, normalized: from FAU ("Surname, Given"), else AU ("Surname
    AB"), else the collective name (CN); empty when the record has none."""
    fau = as_list(record.get("FAU"))
    if fau:
        return normalize_title(fau[0].split(",")[0])
    au = as_list(record.get("AU"))
    if au:
        parts = au[0].strip().rsplit(" ", 1)
        return normalize_title(parts[0] if len(parts) > 1 else au[0])
    cn = as_list(record.get("CN"))
    return normalize_title(cn[0]) if cn else ""


def _clean_doi(doi: str) -> str:
    return doi.strip().rstrip(".,;)]").lower()


def linked_pmids(record: Mapping[str, Any], field: str) -> list[str]:
    """PMIDs named in a link field (UIN, UOF, ...). MEDLINE wraps a long link over two list
    items ("... PMID:", "42062540"), so the items are joined before matching."""
    return list(dict.fromkeys(_PMID_LINK.findall(" ".join(as_list(record.get(field))))))


def linked_dois(record: Mapping[str, Any], field: str) -> list[str]:
    text = " ".join(as_list(record.get(field)))
    return list(dict.fromkeys(_clean_doi(d) for d in _DOI.findall(text)))


def record_dois(record: Mapping[str, Any]) -> set[str]:
    """The record's own DOIs (AID and LID entries tagged [doi])."""
    text = " ".join(as_list(record.get("AID")) + as_list(record.get("LID")))
    return {_clean_doi(d) for d in _TAGGED_DOI.findall(text)}


def pmids_by_doi(records: Mapping[str, Mapping[str, Any]], pmids: Iterable[str]) -> dict:
    """Each DOI with every PMID (of `pmids`) that carries it, in the order given."""
    out: dict[str, list[str]] = {}
    for p in pmids:
        for doi in sorted(record_dois(records[p])):
            out.setdefault(doi, []).append(p)
    return out


# --- cohort membership ------------------------------------------------------------------------


def _leaves(node: Mapping[str, Any], prefix: str = "") -> list[str]:
    out: list[str] = []
    for k, v in node.items():
        key = f"{prefix}{k}"
        out.extend(_leaves(v, f"{key}.") if isinstance(v, Mapping) else [key])
    return out


def check_rules(cohort_cfg: Mapping[str, Any]) -> None:
    """Stop unless the protocol's cohort rules are the ones this module implements: every
    EXPECTED_RULES value must be the protocol's, and the protocol may hold no rule this module
    does not know (besides the parameters in PARAMETER_KEYS and the series descriptions)."""
    unknown = [
        k
        for k in _leaves(cohort_cfg)
        if k not in EXPECTED_RULES and k not in PARAMETER_KEYS and not k.startswith("series.")
    ]
    if unknown:
        raise ValueError(f"cohort rules this build does not implement: {unknown}.")
    for key, expected in EXPECTED_RULES.items():
        value: Any = cohort_cfg
        for part in key.split("."):
            value = (value or {}).get(part) if isinstance(value, Mapping) else None
        if value != expected:
            raise ValueError(f"cohort.{key} is {value!r}; this build implements {expected!r}.")


def exclusion_reason(
    record: Mapping[str, Any],
    screening_cfg: Mapping[str, Any] | None,
    max_year: int,
    keyword_hints: list[str] | None = None,
    require_institution: bool = False,
) -> str | None:
    """Why a retrieved record is not in the cohort (None: nothing excludes it), in the order of
    the submitted pipeline: screening, affiliation (no_affiliation: exclude; and, for the May
    pipeline, an institution extracted from it), then the date and the year cap."""
    if not record_passes_screening(dict(record), screening_cfg=dict(screening_cfg or {})):
        return "failed_screening"
    ads = affiliation_strings(record.get("AD"))
    if not ads:
        return "no_affiliation"
    if require_institution:
        entries = extract_affiliation_entries(
            ads, keyword_hints=keyword_hints or [], extraction_mode="exact_affiliation"
        )
        if not any(e["institution"] for e in entries):
            return "affiliation_without_institution"
    year = dp_year(record)
    if year is None:
        return "publication_date_not_parsed"
    if year > max_year:
        return f"dated_after_{max_year}"
    return None


UNPARSED_DP_MIN_YEAR = EXPECTED_RULES["unparsed_dp.min_year"]


def _unparsed_dp(record: Mapping[str, Any], max_year: int) -> tuple[str | None, str | None]:
    """(origin, reason) for a record whose only failing step is the date parser. Its year is the
    first the DP text gives, kept only within the study period (review of 27 Nov 2026: a DP of
    '1987-1988' is 1987, before the period)."""
    year = dp_year_text(record)
    if year is None:
        return None, "publication_date_not_parsed"
    if year > max_year:
        return None, f"dated_after_{max_year}"
    if year < UNPARSED_DP_MIN_YEAR:
        return None, f"dated_before_{UNPARSED_DP_MIN_YEAR}"
    return ORIGIN_UNPARSED_DP, None


def cohort_members(
    records: Mapping[str, Mapping[str, Any]],
    base_pmids: Iterable[str],
    addition_pmids: Iterable[str],
    screening_cfg: Mapping[str, Any] | None,
    max_year: int,
    may_retrieved_pmids: Iterable[str] = (),
    keyword_hints: list[str] | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    """The cohort's PMIDs with their origin, and every other PMID of `may_retrieved_pmids` and
    `addition_pmids` with the reason it is left out.

    - May-cohort PMIDs are kept unless dated after the cap. One whose DP the submitted parser
      cannot read cannot be in the May cohort, so it stops the build.
    - A May-retrieved PMID outside the May cohort is judged by the May pipeline's steps
      (screening, affiliation, institution, date); one that fails only the date parser joins
      as 'unparsed_dp' with its DP-text year (unparsed_dp: publication_series_only).
    - A recovered PMID that no May retrieval returned joins as 'l1_addition' if it passes the
      screening, carries an affiliation and is dated within the cap (the unit table's rule);
      with an unparsed DP it joins as 'unparsed_dp'.
    """
    members: dict[str, str] = {}
    left_out: dict[str, str] = {}
    base = list(dict.fromkeys(str(p) for p in base_pmids))
    for pmid in base:
        if pmid not in records:
            raise ValueError(f"PMID {pmid} of the May cohort has no raw record.")
        year = dp_year(records[pmid])
        if year is None:
            raise ValueError(f"PMID {pmid} of the May cohort has a DP the parser cannot read.")
        if year > max_year:
            left_out[pmid] = f"dated_after_{max_year}"
        else:
            members[pmid] = ORIGIN_MAY
    known = set(base)
    may_retrieved = list(dict.fromkeys(str(p) for p in may_retrieved_pmids))
    judged = known | set(may_retrieved)
    groups = [
        (may_retrieved, True),
        ([p for p in dict.fromkeys(str(p) for p in addition_pmids) if p not in judged], False),
    ]
    for pmids, may_pipeline in groups:
        for pmid in pmids:
            if pmid in known:
                continue
            reason = exclusion_reason(
                records[pmid], screening_cfg, max_year, keyword_hints, may_pipeline
            )
            origin = None
            if reason is None:
                origin, reason = (
                    (None, "not_determined") if may_pipeline else (ORIGIN_ADDITION, None)
                )
            elif reason == "publication_date_not_parsed":
                origin, reason = _unparsed_dp(records[pmid], max_year)
            if origin is None:
                left_out[pmid] = str(reason)
            else:
                members[pmid] = origin
    return members, left_out


# --- preprint duplicate screen ----------------------------------------------------------------


def screen_targets(records: Mapping[str, Mapping[str, Any]], cohort_pmids: Iterable[str]) -> list:
    """Cohort records a preprint can be the earlier version of: not preprints, errata or
    retraction notices."""
    out = []
    for p in cohort_pmids:
        types = publication_types(records[p])
        if PREPRINT not in types and ERRATUM not in types and not is_retraction_notice(types):
            out.append(str(p))
    return out


def preprint_duplicate_candidates(
    records: Mapping[str, Mapping[str, Any]], cohort_pmids: Iterable[str]
) -> pd.DataFrame:
    """Candidate (preprint, published version) pairs for every preprint in the cohort, by the
    PubMed links between the records, by shared DOI and by normalized title plus first-author
    surname. The published side is matched only against `screen_targets`; `published_in_cohort`
    says whether it is one. A link to a version outside the cohort is listed with
    published_in_cohort False. The hand-check columns are left empty."""
    cohort = [str(p) for p in cohort_pmids]
    preprints = [p for p in cohort if PREPRINT in publication_types(records[p])]
    targets = screen_targets(records, cohort)
    target_set = set(targets)
    preprint_set = set(preprints)
    target_by_doi = pmids_by_doi(records, targets)
    preprint_by_doi = pmids_by_doi(records, preprints)
    pairs: dict[tuple[str, str, str], set[str]] = {}

    def add(pre: str, pub: str, doi: str, method: str) -> None:
        pairs.setdefault((pre, pub, doi), set()).add(method)

    for pre in preprints:
        rec = records[pre]
        pmids = linked_pmids(rec, "UIN")
        for pub in pmids:
            add(pre, pub, "", "update_in_pmid")
        for doi in linked_dois(rec, "UIN"):
            if doi in target_by_doi:
                for pub in target_by_doi[doi]:
                    add(pre, pub, "", "update_in_doi")
            elif not pmids:
                add(pre, "", doi, "update_in_doi")
        for doi in record_dois(rec):
            for pub in target_by_doi.get(doi, []):
                add(pre, pub, "", "same_doi")
    for pub in targets:
        rec = records[pub]
        for pre in linked_pmids(rec, "UOF"):
            if pre in preprint_set:
                add(pre, pub, "", "update_of_pmid")
        for doi in linked_dois(rec, "UOF"):
            for pre in preprint_by_doi.get(doi, []):
                add(pre, pub, "", "update_of_doi")
    by_key: dict[tuple[str, str], list[str]] = {}
    for pub in targets:
        title = normalize_title(records[pub].get("TI"))
        if title:
            by_key.setdefault((title, first_author_surname(records[pub])), []).append(pub)
    for pre in preprints:
        key = (normalize_title(records[pre].get("TI")), first_author_surname(records[pre]))
        for pub in by_key.get(key, []) if key[0] else []:
            add(pre, pub, "", "title_first_author")

    rows = []
    for (pre, pub, doi), methods in sorted(pairs.items()):
        other = records.get(pub, {}) if pub else {}
        rows.append(
            {
                "preprint_pmid": pre,
                "published_pmid": pub,
                "published_doi": doi,
                "methods": "|".join(sorted(methods)),
                "published_in_cohort": pub in target_set,
                "preprint_title": str(records[pre].get("TI", "")),
                "published_title": str(other.get("TI", "")),
                "preprint_first_author": first_author_surname(records[pre]),
                "published_first_author": first_author_surname(other) if other else "",
                "duplicate_yes_no": "",
                "note": "",
            }
        )
    return pd.DataFrame(rows, columns=CANDIDATE_COLUMNS)


def cell_text(value: Any) -> str:
    return "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value)


def candidate_keys(candidates: pd.DataFrame) -> list[tuple[str, str, str]]:
    """The (preprint_pmid, published_pmid, published_doi) key of every candidate pair."""
    return [
        (cell_text(a).strip(), cell_text(b).strip(), cell_text(c).strip().lower())
        for a, b, c in zip(*(candidates[k] for k in HANDCHECK_KEY), strict=True)
    ]


def handcheck_answers(
    candidates: pd.DataFrame, handcheck: pd.DataFrame
) -> dict[tuple[str, str, str], bool]:
    """The hand check's answer for every candidate pair (True: the same publication).

    The hand check must answer exactly the candidate pairs: each row's duplicate_yes_no is "yes"
    or "no" (case-insensitive, stripped); PMIDs are digits only (a spreadsheet round trip that
    turns 32927229 into 3.2927229E7 or 32927229.0 is refused); a pair missing, extra or repeated
    is refused. Raises ValueError on any of these."""
    need = [*HANDCHECK_KEY, "duplicate_yes_no"]
    absent = [c for c in need if c not in handcheck.columns]
    if absent:
        raise ValueError(f"The hand check lacks the columns {absent}.")
    answers: dict[tuple[str, str, str], bool] = {}
    problems: list[str] = []
    for i, r in enumerate(handcheck[need].itertuples(index=False), start=2):
        pre, pub = cell_text(r[0]).strip(), cell_text(r[1]).strip()
        doi, answer = cell_text(r[2]).strip().lower(), cell_text(r[3]).strip().lower()
        if not _PMID_TEXT.fullmatch(pre):
            problems.append(f"row {i}: preprint_pmid {cell_text(r[0])!r} is not a PMID")
        if pub and not _PMID_TEXT.fullmatch(pub):
            problems.append(f"row {i}: published_pmid {cell_text(r[1])!r} is not a PMID")
        if answer not in HANDCHECK_ANSWERS:
            problems.append(f"row {i}: duplicate_yes_no {cell_text(r[3])!r} is not yes or no")
        key = (pre, pub, doi)
        if key in answers:
            problems.append(f"row {i}: the pair {key} is answered twice")
        answers[key] = HANDCHECK_ANSWERS.get(answer, False)
    expected = set(candidate_keys(candidates))
    missing = sorted(expected - set(answers))
    extra = sorted(set(answers) - expected)
    if missing:
        problems.append(f"{len(missing)} candidate pairs are not answered: {missing[:5]}")
    if extra:
        problems.append(f"{len(extra)} pairs are not candidate pairs: {extra[:5]}")
    if problems:
        raise ValueError("The hand check is refused: " + "; ".join(problems[:10]))
    return answers


def duplicate_preprints(
    candidates: pd.DataFrame, answers: Mapping[tuple[str, str, str], bool] | None
) -> set[str]:
    """Preprints with a published version in the cohort that the hand check confirms (answer
    "yes"). The hand check is required (preprint_screen.hand_check: required)."""
    if answers is None:
        raise ValueError("The preprint duplicates need the hand check of every candidate pair.")
    keys = candidate_keys(candidates)
    unanswered = [k for k in keys if k not in answers]
    if unanswered:
        raise ValueError(f"{len(unanswered)} candidate pairs are not answered: {unanswered[:5]}")
    in_cohort = candidates["published_in_cohort"].astype(bool).tolist()
    return {k[0] for k, inside in zip(keys, in_cohort, strict=True) if inside and answers[k]}


# --- DOI duplicates ---------------------------------------------------------------------------


def doi_duplicates(
    records: Mapping[str, Mapping[str, Any]], cohort_pmids: Iterable[str]
) -> pd.DataFrame:
    """Distinct cohort PMIDs sharing a DOI (doi_duplicates: keep_lower_pmid). Records linked by
    any shared DOI form one group (transitively); the lowest PMID is kept and each other one is
    a row (columns DOI_DUPLICATE_COLUMNS). Errata, retraction notices and preprints are left out
    of the grouping: an erratum or notice can carry its article's DOI and must not displace it,
    and preprints are matched by the preprint screen."""
    pmids = screen_targets(records, cohort_pmids)
    by_doi = pmids_by_doi(records, pmids)
    parent = {p: p for p in pmids}

    def root(p: str) -> str:
        while parent[p] != p:
            parent[p] = parent[parent[p]]
            p = parent[p]
        return p

    for group in by_doi.values():
        for p in group[1:]:
            a, b = root(group[0]), root(p)
            if a != b:
                parent[max(a, b, key=int)] = min(a, b, key=int)
    groups: dict[str, list[str]] = {}
    for p in pmids:
        groups.setdefault(root(p), []).append(p)
    rows = []
    for members in groups.values():
        if len(members) < 2:
            continue
        kept = min(members, key=int)
        kept_dois = record_dois(records[kept])
        for dup in sorted((m for m in members if m != kept), key=int):
            shared = sorted(record_dois(records[dup]) & kept_dois) or sorted(
                d for d in record_dois(records[dup]) if len(by_doi.get(d, [])) > 1
            )
            rows.append(
                {
                    "duplicate_pmid": dup,
                    "kept_pmid": kept,
                    "shared_dois": "|".join(shared),
                    "duplicate_title": str(records[dup].get("TI", "")),
                    "kept_title": str(records[kept].get("TI", "")),
                }
            )
    out = pd.DataFrame(rows, columns=DOI_DUPLICATE_COLUMNS)
    return out.sort_values("duplicate_pmid", key=lambda s: s.astype("int64")).reset_index(drop=True)


# --- the table --------------------------------------------------------------------------------


def units_per_publication(occurrences: pd.DataFrame) -> pd.Series:
    """Distinct L2 units per PMID: occurrences de-duplicated on pmid and unit_id (a unit printed
    twice on one paper counts once)."""
    occ = occurrences.dropna(subset=["unit_id"]).assign(pmid=lambda d: d["pmid"].astype(str))
    return occ.drop_duplicates(["pmid", "unit_id"]).groupby("pmid").size()


def series_from_flags(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """(in_publication_series, in_network_series) from the flags, by the protocol's rules."""
    pub = (
        ~df["is_erratum"].astype(bool)
        & ~df["is_retraction_notice"].astype(bool)
        & ~df["preprint_duplicate"].astype(bool)
        & df["doi_duplicate_of"].astype(str).eq("")
    )
    net = (
        pub
        & ~df["is_preprint"].astype(bool)
        & ~df["is_meeting_abstract"].astype(bool)
        & df["unit_table_member"].astype(bool)
    )
    return pub, net


def cohort_table(
    members: Mapping[str, str],
    records: Mapping[str, Mapping[str, Any]],
    sources: Mapping[str, str],
    occurrences: pd.DataFrame,
    meeting_abstract_pmids: Iterable[int | str],
    duplicates: Iterable[str],
    doi_duplicate_of: Mapping[str, str] | None = None,
) -> pd.DataFrame:
    """One row per cohort PMID with the flags and both series (columns COHORT_COLUMNS).
    `members` maps each PMID to its origin; `doi_duplicate_of` maps a DOI duplicate to the
    PMID kept in its place."""
    meeting = {str(p) for p in meeting_abstract_pmids}
    dupes = {str(p) for p in duplicates}
    doi_of = {str(k): str(v) for k, v in (doi_duplicate_of or {}).items()}
    n_units = units_per_publication(occurrences)
    rows = []
    for pmid, origin in members.items():
        rec = records[pmid]
        types = publication_types(rec)
        parsed = dp_year(rec)
        if origin == ORIGIN_UNPARSED_DP:
            year, year_source = dp_year_text(rec), "dp_text"
            if parsed is not None or year is None:
                raise ValueError(f"PMID {pmid} is 'unparsed_dp' but its DP is {rec.get('DP')!r}.")
        elif origin in UNIT_TABLE_ORIGINS:
            year, year_source = parsed, "dp_parsed"
            if year is None:
                raise ValueError(f"PMID {pmid} is a member without a parsed DP year.")
        else:
            raise ValueError(f"PMID {pmid} has an unknown origin {origin!r}.")
        is_preprint = PREPRINT in types
        rows.append(
            {
                "pmid": int(pmid),
                "year": year,
                "year_source": year_source,
                "source": sources[pmid],
                "cohort_origin": origin,
                "unit_table_member": origin in UNIT_TABLE_ORIGINS,
                "is_erratum": ERRATUM in types,
                "is_retraction_notice": is_retraction_notice(types),
                "is_preprint": is_preprint,
                "preprint_duplicate": is_preprint and pmid in dupes,
                "doi_duplicate_of": doi_of.get(pmid, ""),
                "is_meeting_abstract": pmid in meeting,
                "is_retracted": RETRACTED in types,
                "n_raw_strings": len(affiliation_strings(rec.get("AD"))),
                "n_units": int(n_units.get(pmid, 0)),
            }
        )
    df = pd.DataFrame(rows, columns=[c for c in COHORT_COLUMNS if c not in SERIES_COLUMNS])
    df["in_publication_series"], df["in_network_series"] = series_from_flags(df)
    df = df[COHORT_COLUMNS].sort_values("pmid").reset_index(drop=True)
    for col in INT_COLUMNS:
        df[col] = df[col].astype("int64")
    for col in FLAG_COLUMNS:
        df[col] = df[col].astype(bool)
    for col in STR_COLUMNS:
        df[col] = df[col].astype(str)
    return df


def check_series(table: pd.DataFrame) -> None:
    """Stop unless both series follow from the flags by the protocol's rules."""
    pub, net = series_from_flags(table)
    for col, expected in (("in_publication_series", pub), ("in_network_series", net)):
        off = table.loc[table[col].astype(bool) != expected, "pmid"]
        if len(off):
            raise ValueError(f"{col} disagrees with the rules for {len(off)} PMIDs: {off[:10]}")


def check_against_units(table: pd.DataFrame, occurrences: pd.DataFrame) -> None:
    """Stop unless every PMID of the unit table is a unit-table member of the cohort with the
    same year, and every cohort record outside the unit-table population has no units."""
    occ = occurrences.assign(pmid=occurrences["pmid"].astype("int64"))
    missing = sorted(set(occ["pmid"]) - set(table["pmid"]))
    if missing:
        raise ValueError(
            f"{len(missing)} PMIDs of the unit table are not in the cohort: {missing[:10]}"
        )
    outside = table.loc[~table["unit_table_member"].astype(bool), "pmid"]
    stray = sorted(set(occ["pmid"]) & set(outside))
    if stray:
        raise ValueError(
            f"{len(stray)} PMIDs of the unit table are not unit-table members: {stray[:10]}"
        )
    with_units = table.loc[~table["unit_table_member"].astype(bool) & (table["n_units"] != 0)]
    if len(with_units):
        raise ValueError(f"Records outside the unit table carry units: {with_units['pmid'][:10]}")
    years = occ.drop_duplicates("pmid").set_index("pmid")["publication_year"]
    mine = table.set_index("pmid")["year"].reindex(years.index)
    off = years[years.astype("int64") != mine]
    if len(off):
        raise ValueError(
            f"{len(off)} PMIDs carry another year in the unit table: {off.index[:10].tolist()}"
        )


def series_note(row: Mapping[str, Any]) -> str:
    """Why a cohort PMID is outside a series (first rule that applies), else 'both_series'."""
    if row["is_erratum"]:
        return SERIES_NOTES[0]
    if row["is_retraction_notice"]:
        return SERIES_NOTES[1]
    if row["preprint_duplicate"]:
        return SERIES_NOTES[2]
    if str(row["doi_duplicate_of"]):
        return SERIES_NOTES[3]
    if row["is_meeting_abstract"]:
        return SERIES_NOTES[4]
    if row["is_preprint"]:
        return SERIES_NOTES[5]
    if not row["unit_table_member"]:
        return SERIES_NOTES[6]
    return SERIES_NOTES[7]


def reconcile(
    records: Mapping[str, Mapping[str, Any]],
    retrievals: Mapping[str, list[str]],
    base_pmids: Iterable[str],
    left_out: Mapping[str, str],
    table: pd.DataFrame,
    screening_cfg: Mapping[str, Any] | None,
    keyword_hints: list[str],
    max_year: int,
    doi_pairs: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Every raw unique PMID from retrieval to the two series.

    Returns (summary, per_pmid). per_pmid has one row per raw unique PMID with the retrievals
    that returned it, its DP, its origin and year in the cohort, or its reason for not being in
    the cohort (from `left_out`; else the first failing step of the submitted May pipeline;
    'not_determined' if none fails), the PMID it duplicates by DOI, and its series. summary
    counts PMIDs per (step, group); the cohort exclusions and the series notes are exclusive.
    Raises unless the exclusions and the series notes add up to the retrieval total, the notes
    to the cohort, and the series to the notes that put a PMID in them."""
    base = {str(p) for p in base_pmids}
    in_table = table.assign(pmid=table["pmid"].astype(str)).set_index("pmid")
    rows = []
    for pmid, rec in records.items():
        row: dict[str, Any] = {
            "pmid": pmid,
            "retrievals": "|".join(retrievals.get(pmid, [])),
            "dp": str(rec.get("DP") or ""),
            "dp_year_text": dp_year_text(rec),
            "in_may2026_cohort": pmid in base,
            "in_cohort_table": pmid in in_table.index,
        }
        if pmid in in_table.index:
            t = in_table.loc[pmid]
            row.update(
                cohort_exclusion="",
                cohort_origin=str(t["cohort_origin"]),
                year=int(t["year"]),
                doi_duplicate_of=str(t["doi_duplicate_of"]),
                in_publication_series=bool(t["in_publication_series"]),
                in_network_series=bool(t["in_network_series"]),
                series_note=series_note(t),
            )
        else:
            reason = left_out.get(pmid) or exclusion_reason(
                rec, screening_cfg, max_year, keyword_hints, require_institution=True
            )
            row.update(
                cohort_exclusion=reason or "not_determined",
                cohort_origin="",
                year=None,
                doi_duplicate_of="",
                in_publication_series=False,
                in_network_series=False,
                series_note="not_in_cohort",
            )
        rows.append(row)
    per = pd.DataFrame(rows).sort_values("pmid", key=lambda s: s.astype("int64"))
    per = per.reset_index(drop=True)
    per["year"] = per["year"].astype("Int64")

    summary: list[dict[str, Any]] = []

    def put(step: str, group: str, n: int, note: str = "") -> None:
        summary.append({"step": step, "group": group, "n_pmids": int(n), "note": note})

    for name in dict.fromkeys(r for rs in retrievals.values() for r in rs):
        put("retrieval", name, sum(name in rs for rs in retrievals.values()))
    put("retrieval", "all_unique_pmids", len(per))
    out = per[~per["in_cohort_table"]]
    n_out = 0
    for reason, n in out["cohort_exclusion"].value_counts().sort_index().items():
        put("not_in_cohort", str(reason), n)
        n_out += int(n)
    origins = table["cohort_origin"].value_counts()
    for origin in (ORIGIN_MAY, ORIGIN_ADDITION, ORIGIN_UNPARSED_DP):
        put("cohort_table", origin, int(origins.get(origin, 0)))
    put("cohort_table", "all", len(table))
    notes = per.loc[per["in_cohort_table"], "series_note"].value_counts()
    n_notes = 0
    for note in SERIES_NOTES:
        put("series", note, int(notes.get(note, 0)))
        n_notes += int(notes.get(note, 0))
    if doi_pairs is not None:
        put("doi_duplicates", "pairs", len(doi_pairs), "outputs_v2/l1_cohort/doi_duplicates.csv")
    pub = table[table["in_publication_series"]]
    net = table[table["in_network_series"]]
    put("publication_series", "all", len(pub))
    put("publication_series", "flag_meeting_abstract", pub["is_meeting_abstract"].sum())
    put("publication_series", "flag_retracted", pub["is_retracted"].sum())
    put(
        "publication_series",
        "flag_preprint",
        pub["is_preprint"].sum(),
        "preprints without a published version in the cohort",
    )
    put("publication_series", "year_from_dp_text", (pub["year_source"] == "dp_text").sum())
    put("network_series", "all", len(net))
    put(
        "network_series", "flag_retracted", net["is_retracted"].sum(), "excluded in sensitivity s11"
    )
    put("network_series", "without_units", (net["n_units"] == 0).sum())

    n_pub_notes = sum(int(notes.get(n, 0)) for n in PUBLICATION_SERIES_NOTES)
    n_net_notes = sum(int(notes.get(n, 0)) for n in NETWORK_SERIES_NOTES)
    if n_notes != len(table) or n_out + n_notes != len(per):
        raise ValueError(
            f"The reconciliation does not add up: {n_out} left out + {n_notes} series notes, "
            f"{len(table)} in the cohort, {len(per)} retrieved."
        )
    if n_pub_notes != len(pub) or n_net_notes != len(net):
        raise ValueError(
            f"The series disagree with the notes: publication {len(pub)} vs {n_pub_notes}, "
            f"network {len(net)} vs {n_net_notes}."
        )
    return pd.DataFrame(summary, columns=["step", "group", "n_pmids", "note"]), per
