"""Domain-only re-analysis on the codebook v2.1 labels (plan A1, A2, A5, A6, A8, A11).

Everything here follows config/analysis_v2_1.yaml, committed before any v2.1 result existed. The
functions are pure: they take tables and the parsed protocol and return tables; the driver
(scripts/revision/a_run_v2_1.py) reads the inputs, runs the guards, and writes the outputs once.

Rules built in (each tested in tests/test_analysis_v2_1.py from the fault that motivated it):

- A publication's domains are the distinct V01-V22 codes among its units. V23 (unit not
  specified) and the procedural states UNRESOLVED and UNCLASSIFIED never count as a domain; V23
  and the procedural states are counted apart.
- Unit occurrences are de-duplicated on (pmid, unit_id) before any count, so a unit printed twice
  on one paper counts once in span and in size.
- Paper size is the number of distinct units (protocol units.size_basis); size strata are 2, 3-4,
  5-7 and 8+.
- A5 and A6 use the network series only, 2016-2025, among papers with at least two distinct units.
- The run guard refuses a label table that is not finished (unlabeled, awaiting adjudication or
  UNCLASSIFIED rows) and a run manifest whose hashes differ from the protocol lock.
- The cohort and the occurrences must be the pair L1 built: every occurrence PMID is in the
  cohort, and the cohort's n_units equals the recomputed size on every unit-table member.
- Proportions carry a Wilson 95% interval (clipped to [0, 1]) and, beside it, a percentile
  bootstrap 95% interval over the denominator's papers (plan A8).
- The material-change rule: a change of sign counts only when at least one of the two 95% CIs
  excludes no change; zero has no direction; an estimate that is not finite is not estimable.

The A6 model is fitted with sklearn's LogisticRegression without a penalty on cell counts
(year x size stratum), which gives the same maximum-likelihood estimate as a fit on publications
and makes the bootstrap over publications fast. Span >= 3 is impossible on a paper with two units,
so the protocol's structural_zero_stratum ("2") has no events and the logit's maximum-likelihood
estimate does not exist with that stratum in the model: its limit is a fit on the other strata
with probability 0 in stratum "2". Any other factor level with no events (or only events) is
handled the same way and reported.

The permutation references for domain mixing (D8, decided 27 Nov 2026; deviation D8-1 the same
day: the paper-level curveball is the main test, the unit-level shuffle a secondary reference) are
computed in ai_diabetology.mixing_v2_1, not here. settings_from_protocol reads their settings
(permutation_settings): a protocol marking D8 decided must name the paper-level reference as
primary and give exactly the settings and texts built there for both references; one marking it
open (as when the interim and audited runs were made) gives a seed only; any other status, key or
value is refused. Nothing computed in this module depends on them.

The institution level (build spec section 7, added 28 Nov 2026; protocol block institution_level,
accepted by Uday the same day) adds, at the end of the module, without changing any function's
behavior when its new arguments are left out:

- A6 with the institutions term: k, the distinct identified institutions, in the strata 0-1, 2,
  3-4 and 5+ (institution_stratum); the model on year x unit stratum x institution stratum cells,
  standardized to the joint pooled distribution (fit_size_model with institutions_term "strata",
  fit_size_model_joint); unit stratum "2" stays the structural zero. The units-only model and its
  outputs are unchanged.
- s05: V23 at a healthcare (not education) organization recoded to V08 (s05_codes). s08: each unit
  through the signed-off crosswalk with its registry branch applied, then the obstetrics and
  women's health branch written into the protocol before s08 was computed (v1_unit_labels); span
  on the v1 labels other than Other (publication_table's unit_labels).
- The annual within/between trend of a8 (annual_share_trend, within_between_trends).
- institution_level_settings parses these items and refuses what is not built.
"""

from __future__ import annotations

import math
import re
import unicodedata
import warnings
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression

from ai_diabetology.config import build_balanced_periods
from ai_diabetology.labeling_v2 import wilson

DOMAINS: tuple[str, ...] = tuple(f"V{i:02d}" for i in range(1, 23))
UNIT_NOT_SPECIFIED = "V23"
PROCEDURAL: tuple[str, ...] = ("UNRESOLVED", "UNCLASSIFIED")
ALL_CODES: tuple[str, ...] = (*DOMAINS, UNIT_NOT_SPECIFIED, *PROCEDURAL)
FINISHED_STATUSES = ("agreed", "adjudicated", "unresolved")
UNFINISHED_STATUSES = ("unlabeled", "awaiting_adjudication")
STRATA: tuple[str, ...] = ("2", "3-4", "5-7", "8+")
ELIGIBILITY_RULES = ("at_least_2_units", "at_least_1_domain_unit", "at_least_2_domain_units", "all")
LOCK_KEYS = ("labeler_system_prompt", "adjudicator_system_prompt")
COHORT_COLUMNS = (
    "pmid",
    "year",
    "in_publication_series",
    "in_network_series",
    "is_meeting_abstract",
    "is_retracted",
    "is_preprint",
    "n_raw_strings",
    "n_units",
)
BOOL_COHORT_COLUMNS = (
    "in_publication_series",
    "in_network_series",
    "is_meeting_abstract",
    "is_retracted",
    "is_preprint",
)
RETRACTION_NOTICE = "is_retraction_notice"
DOI_DUPLICATE = "doi_duplicate_of"
MIXING_TABLES = ("pair counts by window", "triple counts by window", "partner profiles by domain")
# D8 (decided 27 Nov 2026; deviation D8-1 the same day): the permutation settings mixing_v2_1
# implements, exactly. The block domain_mixing.permutation names the primary reference (the
# paper-level curveball), gives its settings (paper_level) and those of the secondary, unit-level
# reference (unit_level), and two texts (the within/between-institutions reference, built for the
# final stage after L3, and the record of the deviation).
PERMUTATION_STATUSES = ("open", "decided")
PERMUTATION_KEYS = (
    "status",
    "primary",
    "paper_level",
    "unit_level",
    "within_between_institutions_reference",
    "deviation_d8_1",
)
PERMUTATION_TEXT_KEYS = ("within_between_institutions_reference", "deviation_d8_1")
# status open (D8 undecided, as when the interim and audited runs were made: the protocol of commit
# 7b7ae84) reserves a seed only; kept so that protocol can still be read
PERMUTATION_OPEN_KEYS = ("status", "seed")
PERMUTATION_PRIMARY = "paper_level"
PERMUTATION_STRATIFY_BY = "window"
# The pooled 2016-2025 window is one stratum: its rows (paper level) or labels (unit level) move
# across the periods; the one reading built, stated in both blocks.
PERMUTATION_POOLED_WINDOW = "one_stratum"
# The paper-level reference (D8-1, decided 13:15 CST): its keys, its integer settings with their
# minimum, and the decided text of every other key (compared with whitespace collapsed). A text the
# module does not implement word for word is refused, so an edit to the decided specification
# stops the analysis until the code is reviewed against it.
PAPER_LEVEL_INTS = {
    "burn_in_trades_per_row": 1,
    "thin_trades_per_row": 1,
    "n_permutations": 1,
    "seed": 0,
}
PAPER_LEVEL_TEXT = {
    "matrix": (
        "binary publication x domain matrix per window: rows the eligible publications (network "
        "series, at least two distinct units) carrying at least one V01-V22 domain, columns "
        "V01-V22, a cell 1 when any of the publication's units carries the domain (V23 and the "
        "procedural states kept out, as in the descriptive pair counts)"
    ),
    "preserves": (
        "row sums (each publication's span)",
        "column sums (each domain's number of publications)",
    ),
    "algorithm": (
        "curveball (Strona et al. 2014, Nature Communications 5:4114): pick two rows at random "
        "and trade a random subset of the domains they do not share, keeping each row's count; "
        "samples matrices with fixed row and column sums uniformly"
    ),
    "chain": "one per window, from the observed matrix",
    "stratify_by": PERMUTATION_STRATIFY_BY,
    "pooled_window": PERMUTATION_POOLED_WINDOW,
    "statistics": (
        "for each domain pair, the number of publications carrying both, as in the descriptive "
        "pair counts; expected = the mean over the samples; observed/expected; the 2.5th and "
        "97.5th sample percentiles (linear interpolation) as the band; the two-sided p of the "
        "unit-level reference; the hub statistics against the same samples, with a statistic the "
        "margins fix (a domain's number of publications) flagged constant"
    ),
    "mixing_check": (
        "reported, not a gate: for pairs expected on at least 10 publications, the expected "
        "counts from the first and second halves of the samples, and the largest relative "
        "difference"
    ),
}
PAPER_LEVEL_KEYS = (*PAPER_LEVEL_INTS, *PAPER_LEVEL_TEXT)
# The unit-level reference (decided first, 11:25 CST; secondary since D8-1)
PERMUTATION_UNIT = (
    "unit occurrence on an eligible paper (V01-V22 only; V23 and procedural states kept out)"
)
UNIT_LEVEL_ROLE = "secondary"
UNIT_LEVEL_INTS = {"n_permutations": 1, "seed": 0}
UNIT_LEVEL_TEXT = {
    "role": UNIT_LEVEL_ROLE,
    "unit": PERMUTATION_UNIT,
    "stratify_by": PERMUTATION_STRATIFY_BY,
    "pooled_window": PERMUTATION_POOLED_WINDOW,
}
UNIT_LEVEL_KEYS = (*UNIT_LEVEL_INTS, *UNIT_LEVEL_TEXT)
GROWTH_METHOD = "log-linear OLS on annual counts, t-based 95% CI"
WILSON_Z = 1.959963984540054


class GuardError(RuntimeError):
    """An input is not the one the protocol allows; nothing is computed."""


def l1_cohort_columns() -> tuple[str, ...]:
    """The columns the L1 cohort builder (ai_diabetology.cohort_v2) defines, when it defines
    them; the loader requires every one of them."""
    try:
        from ai_diabetology import cohort_v2
    except ImportError:  # pragma: no cover - the module is in the repository
        return ()
    return tuple(getattr(cohort_v2, "COHORT_COLUMNS", ()) or ())


def unit_table_flag(columns: Iterable[str]) -> str | None:
    """The cohort column that marks membership of the unit table (named by cohort_v2), if any:
    a column other than n_units whose name holds 'unit'."""
    for c in columns:
        if c != "n_units" and "unit" in c and not c.startswith("n_"):
            return c
    return None


# --------------------------------------------------------------------------------------
# Settings from the analysis protocol
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Settings:
    domains: tuple[str, ...]
    v23: str
    procedural: tuple[str, ...]
    max_year: int
    primary: tuple[int, int]
    descriptive: tuple[int, int]
    check: tuple[int, int]
    n_bins: int
    strata: tuple[str, ...]
    eligible_rule: str
    coverage_rules: tuple[str, ...]
    n_boot: int
    seed: int
    groups: dict[str, tuple[str, ...]]
    merge: tuple[str, ...]
    meeting_abstract_pmids: tuple[int, ...]
    large_record_pmids: tuple[int, ...]
    large_record_threshold: int
    material_rule: str
    sign_change_needs_ci: bool
    structural_zero_stratum: str
    permutation_status: str
    permutation_seed: int
    institutions_term: str
    large_record_basis: str
    retracted_rule: str
    retraction_notice_rule: str
    doi_duplicate_rule: str
    hand_check: str
    growth_method: str
    mixing_tables: tuple[str, ...]
    # D8 (deviation D8-1): set only when the protocol marks the permutation decided (None while it
    # is open). permutation_seed above is the primary (paper-level) reference's seed when decided,
    # the reserved seed when open. Plain values only: the analysis manifest writes them as JSON.
    permutation_primary: str | None = None
    paper_level_n_permutations: int | None = None
    paper_level_seed: int | None = None
    paper_level_burn_in_trades_per_row: int | None = None
    paper_level_thin_trades_per_row: int | None = None
    paper_level_stratify_by: str | None = None
    paper_level_pooled_window: str | None = None
    unit_level_role: str | None = None
    unit_level_unit: str | None = None
    unit_level_n_permutations: int | None = None
    unit_level_seed: int | None = None
    unit_level_stratify_by: str | None = None
    unit_level_pooled_window: str | None = None

    @property
    def not_domains(self) -> tuple[str, ...]:
        return (self.v23, *self.procedural)


def _window(value: Any) -> tuple[int, int]:
    lo, hi = (int(v) for v in value)
    if hi < lo:
        raise ValueError(f"window {value} ends before it starts")
    return lo, hi


def settings_from_protocol(cfg: Mapping[str, Any]) -> Settings:
    """Parse config/analysis_v2_1.yaml, refusing any choice this module does not implement."""
    lab = cfg["labels"]
    domains = tuple(lab["domains"])
    if domains != DOMAINS:
        raise GuardError("The protocol's domains are not V01-V22 in order.")
    nd = lab["not_domains"]
    if nd["unit_not_specified"] != UNIT_NOT_SPECIFIED or set(nd["procedural"]) != set(PROCEDURAL):
        raise GuardError("The protocol's non-domain states are not V23, UNRESOLVED, UNCLASSIFIED.")
    units = cfg["units"]
    if list(units["dedupe_on"]) != ["pmid", "unit_id"] or units["size_basis"] != "distinct_units":
        raise GuardError("Only distinct units de-duplicated on (pmid, unit_id) are implemented.")
    inter = cfg["interdisciplinarity"]
    if inter["outcomes"]["primary"] != "span_ge_3" or inter["outcomes"]["secondary"] != "span_ge_2":
        raise GuardError("Only the outcomes span >= 3 (primary) and span >= 2 are implemented.")
    rule = inter["eligible"]["rule"]
    coverage = tuple(inter["eligible"]["report_coverage_under"])
    for r in (rule, *coverage):
        if r not in ELIGIBILITY_RULES:
            raise GuardError(f"Unknown eligibility rule {r!r}.")
    size = cfg["size_adjustment"]
    strata = tuple(str(s) for s in size["strata"])
    if strata != STRATA:
        raise GuardError(f"Only the strata {STRATA} are implemented.")
    model = size["model"]
    if model["outcome"] != "span_ge_3" or model["year"] != "categorical":
        raise GuardError("Only span >= 3 on categorical year is implemented for the A6 model.")
    if model["size"] != "strata":
        raise GuardError("Only size strata as categories are implemented for the A6 model.")
    if not str(size["standardize_to"]).startswith("pooled 2016-2025 eligible"):
        raise GuardError("Only standardization to the pooled 2016-2025 eligible papers is built.")
    unc = cfg["uncertainty"]
    boot = str(unc["standardized"])
    if "bootstrap over publications" not in boot or "percentile" not in boot:
        raise GuardError("Only the percentile bootstrap over publications is implemented.")
    n_boot = int(boot.split("resamples")[0].split(",")[-1].strip())
    if unc["proportions"] != "wilson_95":
        raise GuardError("Only Wilson 95% intervals are implemented for proportions.")
    growth = str(unc["growth"])
    if not growth.startswith(GROWTH_METHOD):
        raise GuardError(f"Only the growth method {GROWTH_METHOD!r} is implemented.")
    zero_stratum = str(size["structural_zero_stratum"])
    if zero_stratum != STRATA[0]:
        raise GuardError(
            f"Only stratum {STRATA[0]!r} can be a structural zero for span >= 3 (a paper with "
            f"two units spans at most two domains); the protocol names {zero_stratum!r}."
        )
    institutions = str(model["institutions_term"])
    if institutions != "after_L3":
        raise GuardError(
            f"The institutions term is {institutions!r}; only 'after_L3' (no institutions term "
            "until L3 exists) is implemented."
        )
    large_basis = str(units["large_record_basis"])
    if large_basis != "raw_strings":
        raise GuardError(f"Only the raw-string basis for large records is built: {large_basis!r}.")
    coh = cfg["cohort"]
    retracted = str(coh["retracted"])
    if retracted != "keep_flagged":
        raise GuardError(f"Only retracted papers kept and flagged is built: {retracted!r}.")
    notices = str(coh.get("retraction_notices", "exclude_everywhere"))
    doi_dupes = str(coh.get("doi_duplicates", "keep_lower_pmid"))
    if notices != "exclude_everywhere" or doi_dupes != "keep_lower_pmid":
        raise GuardError(
            "Only retraction notices excluded everywhere and DOI duplicates kept at the lower PMID "
            "are checked."
        )
    hand_check = str((coh.get("preprint_screen") or {}).get("hand_check", "required"))
    if hand_check != "required":
        raise GuardError(f"Unknown preprint hand-check rule {hand_check!r}.")
    mixing = cfg["domain_mixing"]
    if "permutation" not in mixing:
        # review: a protocol without the block stopped with a bare KeyError
        raise GuardError("The protocol has no domain_mixing.permutation block (D8).")
    permutation = mixing["permutation"]
    perm_status, perm = permutation_settings(permutation)
    tables = tuple(str(t) for t in mixing["descriptive"])
    if tables != MIXING_TABLES:
        raise GuardError(
            f"Only the mixing tables {MIXING_TABLES} are built; the protocol: {tables}"
        )
    win = cfg["windows"]
    periods = win["periods"]
    if periods["method"] != "build_balanced_periods" or periods["series"] != "network":
        raise GuardError("Only count-balanced periods on the network series are implemented.")
    sens = cfg["sensitivity"]
    s02 = sens["s02_large_records_excluded"]
    material_cfg = sens["material_change"]
    material = material_cfg["rule"]
    if material != "direction_or_ci_excludes_null":
        raise GuardError(f"Unknown material-change rule {material!r}.")
    if material_cfg.get("sign_change_needs_a_ci_excluding_null") is not True:
        raise GuardError("Only the rule with a sign change needing a CI excluding 0 is built.")
    if not sens["s04_v23_and_unclassified_excluded"].get("recompute_size", False):
        raise GuardError("s04 is implemented with size and eligibility recomputed only.")
    groups = {g: tuple(codes) for g, codes in cfg["groups"].items()}
    group_code_map(groups, domains)
    merge = tuple(sens["s10_merged_specialties"]["merge"])
    merge_code_map(merge, domains)
    return Settings(
        domains=domains,
        v23=UNIT_NOT_SPECIFIED,
        procedural=PROCEDURAL,
        max_year=int(cfg["cohort"]["max_year"]),
        primary=_window(win["primary"]),
        descriptive=_window(win["descriptive"]),
        check=_window(win["check"]),
        n_bins=int(periods["n_bins"]),
        strata=strata,
        eligible_rule=rule,
        coverage_rules=coverage,
        n_boot=n_boot,
        seed=int(unc["bootstrap_seed"]),
        groups=groups,
        merge=merge,
        meeting_abstract_pmids=tuple(int(p) for p in cfg["cohort"]["meeting_abstracts"]["pmids"]),
        large_record_pmids=tuple(int(p) for p in s02["pmids_other_than_meeting_abstracts"]),
        large_record_threshold=int(s02["threshold"]),
        material_rule=material,
        sign_change_needs_ci=True,
        structural_zero_stratum=zero_stratum,
        permutation_status=perm_status,
        permutation_seed=perm["seed"],
        institutions_term=institutions,
        large_record_basis=large_basis,
        retracted_rule=retracted,
        retraction_notice_rule=notices,
        doi_duplicate_rule=doi_dupes,
        hand_check=hand_check,
        growth_method=growth,
        mixing_tables=tables,
        permutation_primary=perm["primary"],
        **{f"paper_level_{k}": v for k, v in perm["paper_level"].items()},
        **{f"unit_level_{k}": v for k, v in perm["unit_level"].items()},
    )


def _strict_int(value: Any, what: str, minimum: int) -> int:
    """An integer of at least minimum, given as an integer (not a bool, float or text)."""
    if isinstance(value, bool) or not isinstance(value, int | np.integer) or value < minimum:
        raise GuardError(f"The permutation's {what} must be an integer >= {minimum}: {value!r}.")
    return int(value)


def _collapse(value: Any) -> Any:
    """Text with its whitespace collapsed (a folded YAML string and its one-line form are one
    text); a list becomes a tuple of such texts; anything else is returned as it is."""
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, list | tuple):
        return tuple(_collapse(v) for v in value)
    return value


def _exact_block(
    block: Any,
    name: str,
    ints: Mapping[str, int],
    texts: Mapping[str, Any],
    carried: tuple[str, ...],
) -> dict[str, Any]:
    """A reference's settings block: exactly the keys of ints and texts, each integer strict and
    at least its minimum, each other value the text (or list of texts) built. Returns the
    integers and the texts named in carried, by key (the values Settings carries)."""
    if not isinstance(block, Mapping):
        raise GuardError(f"The decided permutation's {name} block is missing or not a mapping.")
    keys = (*ints, *texts)
    missing = [k for k in keys if k not in block]
    unknown = sorted(set(block) - set(keys))
    if missing or unknown:
        raise GuardError(
            f"The decided permutation's {name} block must have exactly {keys}; missing "
            f"{missing}, unknown {unknown}."
        )
    out: dict[str, Any] = {k: _strict_int(block[k], f"{name}.{k}", m) for k, m in ints.items()}
    for key, want in texts.items():
        if _collapse(block[key]) != _collapse(want):
            raise GuardError(
                f"The decided permutation's {name}.{key} is not the specification "
                f"mixing_v2_1 implements: {block[key]!r}."
            )
    return out | {key: texts[key] for key in carried}


def permutation_settings(block: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    """The protocol's domain_mixing.permutation block (D8, deviation D8-1): its status and, when
    decided, the primary reference's name and the settings of both references.

    Status 'decided' needs exactly the keys status, primary, paper_level, unit_level,
    within_between_institutions_reference and deviation_d8_1: primary 'paper_level'; a paper_level
    block with exactly its keys (burn_in_trades_per_row, thin_trades_per_row and n_permutations
    integers >= 1, seed an integer >= 0, never a bool, float or text; stratify_by 'window';
    pooled_window 'one_stratum'; matrix, preserves, algorithm, chain, statistics and
    mixing_check the decided text, whitespace collapsed); a unit_level block with exactly its keys
    (role 'secondary', the unit built, stratify_by 'window', pooled_window 'one_stratum',
    n_permutations >= 1, seed >= 0); and the two texts non-empty. Returned: status, primary, seed
    (the primary's), paper_level and unit_level (dicts of the integers and short texts).

    Status 'open' (D8 undecided: the protocol under which the interim and audited runs were made)
    takes the status and a seed only and leaves the rest unset. Any other status, key or value is
    refused with a GuardError naming it, as is a block that is not a mapping.

    History. The first guard (D8 open) refused a decided D8, which it had to; the second read the
    unit-level settings (status, unit, stratify_by, n_permutations, seed, optional pooled_window);
    deviation D8-1 (27 Nov 2026, 13:15 CST) made the paper-level curveball the main test with the
    unit-level reference beside it, so a protocol with the earlier flat, unit-level-only block is
    refused now: it would run the reference that measured clustering as the main test."""
    if not isinstance(block, Mapping):
        # review: a text, list or null block stopped with an AttributeError on .get
        raise GuardError(
            "domain_mixing.permutation must be a mapping with a status; the protocol gives "
            f"{type(block).__name__}."
        )
    status = str(block.get("status"))
    if status not in PERMUTATION_STATUSES:
        raise GuardError(
            f"The permutation status is {status!r}; only {PERMUTATION_STATUSES} are built."
        )
    out: dict[str, Any] = {"primary": None, "paper_level": {}, "unit_level": {}}
    if status == "open":
        extra = sorted(set(block) - set(PERMUTATION_OPEN_KEYS))
        if extra:
            raise GuardError(
                f"An open permutation takes only {PERMUTATION_OPEN_KEYS}; the protocol also "
                f"gives {extra}, which nothing would check."
            )
        return status, out | {"seed": _strict_int(block.get("seed"), "seed", 0)}
    missing = [k for k in PERMUTATION_KEYS if k not in block]
    unknown = sorted(set(block) - set(PERMUTATION_KEYS))
    if missing or unknown:
        raise GuardError(
            f"The decided permutation must have exactly {PERMUTATION_KEYS}; missing {missing}, "
            f"unknown {unknown}."
        )
    if block["primary"] != PERMUTATION_PRIMARY:
        raise GuardError(
            f"The decided permutation's primary reference is {block['primary']!r}; only "
            f"{PERMUTATION_PRIMARY!r} (deviation D8-1) is built as the main test."
        )
    for key in PERMUTATION_TEXT_KEYS:
        if not isinstance(block[key], str) or not block[key].strip():
            raise GuardError(f"The decided permutation's {key} must be a non-empty text.")
    paper = _exact_block(
        block["paper_level"],
        "paper_level",
        PAPER_LEVEL_INTS,
        PAPER_LEVEL_TEXT,
        ("stratify_by", "pooled_window"),
    )
    unit = _exact_block(
        block["unit_level"], "unit_level", UNIT_LEVEL_INTS, UNIT_LEVEL_TEXT, tuple(UNIT_LEVEL_TEXT)
    )
    return status, out | {
        "primary": PERMUTATION_PRIMARY,
        "seed": paper["seed"],
        "paper_level": paper,
        "unit_level": unit,
    }


def group_code_map(
    groups: Mapping[str, Iterable[str]], domains: Iterable[str] = DOMAINS
) -> dict[str, str]:
    """Code -> analysis group (s09). Every V01-V22 code must sit in exactly one group, and no
    group may hold anything else (V23 and the procedural states are not domains)."""
    domains = tuple(domains)
    out: dict[str, str] = {}
    for g, codes in groups.items():
        for c in codes:
            if c not in domains:
                raise GuardError(f"Group {g} holds {c}, which is not a V01-V22 domain.")
            if c in out:
                raise GuardError(f"{c} sits in groups {out[c]} and {g}.")
            out[c] = g
    missing = [c for c in domains if c not in out]
    if missing:
        raise GuardError(f"No group for {', '.join(missing)}.")
    return out


def merge_code_map(merge: Iterable[str], domains: Iterable[str] = DOMAINS) -> dict[str, str]:
    """Code -> code with the merged codes collapsed to one label (s10)."""
    merge = tuple(merge)
    domains = tuple(domains)
    if len(merge) < 2 or len(set(merge)) != len(merge) or not set(merge) <= set(domains):
        raise GuardError(f"Cannot merge {merge}: need two or more distinct V01-V22 codes.")
    label = "+".join(merge)
    return {c: (label if c in merge else c) for c in domains}


# --------------------------------------------------------------------------------------
# Load guards
# --------------------------------------------------------------------------------------


def check_run_finished(labels: pd.DataFrame) -> None:
    """Refuse a label table from a run that has not finished: any unit unlabeled or awaiting
    adjudication, any UNCLASSIFIED final code, an unknown status or code, or a repeated unit."""
    for col in ("unit_id", "final_code", "status"):
        if col not in labels.columns:
            raise GuardError(f"The label table has no {col!r} column.")
    if labels["unit_id"].duplicated().any():
        raise GuardError("The label table lists a unit more than once.")
    unfinished = labels["status"].isin(UNFINISHED_STATUSES)
    if unfinished.any():
        counts = labels.loc[unfinished, "status"].value_counts().to_dict()
        raise GuardError(f"The labeling run has not finished: {counts}.")
    unknown_status = ~labels["status"].isin(FINISHED_STATUSES)
    if unknown_status.any():
        raise GuardError(f"Unknown statuses: {sorted(labels.loc[unknown_status, 'status'])}.")
    if labels["final_code"].eq("UNCLASSIFIED").any():
        raise GuardError("The label table holds UNCLASSIFIED units: the run has not finished.")
    allowed = (*DOMAINS, UNIT_NOT_SPECIFIED, "UNRESOLVED")
    bad = ~labels["final_code"].isin(allowed)
    if bad.any():
        raise GuardError(f"Unknown final codes: {sorted(set(labels.loc[bad, 'final_code']))}.")


def check_manifest(
    manifest: Mapping[str, Any],
    lock: Mapping[str, Any],
    protocol_name: str,
    units_sha256: str | None = None,
    n_labels: int | None = None,
) -> list[str]:
    """Problems with a labeling run's manifest against the frozen protocol's lock (empty when
    none): the protocol file, both rendered prompts and the unit table must be the locked ones;
    units_sha256 (the unit table now on disk) and n_labels (rows of the label table) are checked
    when given."""
    problems = []
    run_hashes = manifest.get("hashes") or {}
    locked = lock.get("hashes") or {}
    for key in (protocol_name, *LOCK_KEYS):
        if key not in locked:
            problems.append(f"the lock has no hash for {key}")
        elif run_hashes.get(key) != locked[key]:
            problems.append(f"{key}: the run's hash differs from the lock")
    locked_units = locked.get("units_table")
    if locked_units is None:
        problems.append("the lock has no hash for the unit table")
    elif manifest.get("units_table_sha256") != locked_units:
        problems.append("units table: the run's hash differs from the lock")
    if units_sha256 is not None and units_sha256 != locked_units:
        problems.append("units table: the file on disk differs from the lock")
    if n_labels is not None and manifest.get("units") != n_labels:
        problems.append(f"the run prepared {manifest.get('units')} units; the table has {n_labels}")
    return problems


def label_codes(labels: pd.DataFrame, overrides: pd.DataFrame | None = None) -> pd.Series:
    """unit_id -> final code, after the run guard, with the human audit's codes in place of the
    adjudicated ones when overrides (unit_id, code) are given. An override may only name a
    labeled unit whose status is adjudicated (the audit draws from adjudicated cases, plan L6),
    once, with a code the run itself could give."""
    check_run_finished(labels)
    codes = labels.set_index("unit_id")["final_code"].astype(str)
    if overrides is None:
        return codes
    if overrides["unit_id"].duplicated().any():
        raise GuardError("The audit overrides list a unit more than once.")
    unknown = ~overrides["unit_id"].isin(codes.index)
    if unknown.any():
        raise GuardError(f"{int(unknown.sum())} audit overrides name units not in the run.")
    status = labels.set_index("unit_id")["status"]
    not_adj = status.reindex(overrides["unit_id"]).ne("adjudicated").to_numpy()
    if not_adj.any():
        found = status.reindex(overrides["unit_id"][not_adj]).value_counts().to_dict()
        raise GuardError(
            f"{int(not_adj.sum())} audit overrides name units that were not adjudicated: {found}."
        )
    bad = ~overrides["code"].isin((*DOMAINS, UNIT_NOT_SPECIFIED, "UNRESOLVED"))
    if bad.any():
        raise GuardError(
            f"Audit overrides with unknown codes: {sorted(set(overrides['code'][bad]))}."
        )
    codes = codes.copy()
    codes.loc[overrides["unit_id"].to_numpy()] = overrides["code"].astype(str).to_numpy()
    return codes


# --------------------------------------------------------------------------------------
# Cohort, occurrences, publications
# --------------------------------------------------------------------------------------


def _bool_column(c: pd.DataFrame, col: str) -> pd.Series:
    if c[col].isna().any():
        raise GuardError(f"The cohort table has missing values in {col!r}.")
    return c[col].astype(bool)


def prepare_cohort(cohort: pd.DataFrame, max_year: int) -> pd.DataFrame:
    """The cohort table with typed flags; one row per PMID, none after max_year (L1 caps the
    year). The columns cohort_v2 defines are required as well as this module's own. Retraction
    notices and DOI duplicates (columns is_retraction_notice, doi_duplicate_of, when present) are
    excluded everywhere by the protocol: a flagged row in either series stops the analysis."""
    required = list(dict.fromkeys([*COHORT_COLUMNS, *l1_cohort_columns()]))
    missing = [c for c in required if c not in cohort.columns]
    if missing:
        raise GuardError(f"The cohort table lacks {missing}.")
    c = cohort.copy()
    c["pmid"] = pd.to_numeric(c["pmid"]).astype("int64")
    if c["pmid"].duplicated().any():
        raise GuardError("The cohort table lists a PMID more than once.")
    c["year"] = pd.to_numeric(c["year"]).astype("int64")
    if (c["year"] > max_year).any():
        raise GuardError(f"The cohort table holds publications after {max_year} (L1 caps it).")
    for col in BOOL_COHORT_COLUMNS:
        c[col] = _bool_column(c, col)
    if c["in_network_series"].gt(c["in_publication_series"]).any():
        raise GuardError("The cohort table puts papers in the network series only.")
    in_series = c["in_publication_series"] | c["in_network_series"]
    if RETRACTION_NOTICE in c.columns:
        c[RETRACTION_NOTICE] = _bool_column(c, RETRACTION_NOTICE)
        if (c[RETRACTION_NOTICE] & in_series).any():
            raise GuardError("Retraction notices sit in a series; the protocol excludes them.")
    if DOI_DUPLICATE in c.columns:
        dup = c[DOI_DUPLICATE].notna() & c[DOI_DUPLICATE].astype(str).str.strip().ne("")
        if (dup & in_series).any():
            raise GuardError("DOI duplicates sit in a series; the protocol keeps the lower PMID.")
    flag = unit_table_flag(c.columns)
    if flag is not None:
        c[flag] = _bool_column(c, flag)
    c["n_raw_strings"] = pd.to_numeric(c["n_raw_strings"]).fillna(0).astype("int64")
    c["n_units"] = pd.to_numeric(c["n_units"]).fillna(0).astype("int64")
    return c.reset_index(drop=True)


def check_cohort_units(cohort: pd.DataFrame, occ: pd.DataFrame) -> None:
    """The cohort and the occurrences must be the pair L1 built: the cohort's n_units equals the
    distinct units recomputed from the de-duplicated occurrences on every unit-table member, is 0
    on every other PMID, and every PMID with occurrences carries the unit-table flag (when
    cohort_v2 defines one). A member may have no occurrences: its affiliations held only e-mail
    addresses or punctuation, so it has n_units 0 (review of 27 Nov 2026: 7 such May-cohort
    papers). occ: the de-duplicated occurrences of cohort PMIDs."""
    recomputed = occ.groupby("pmid")["unit_id"].nunique()
    in_table = cohort["pmid"].isin(recomputed.index)
    flag = unit_table_flag(cohort.columns)
    if flag is not None:
        off = in_table & ~cohort[flag].astype(bool)
        if off.any():
            raise GuardError(
                f"{int(off.sum())} cohort PMIDs have occurrences but no {flag!r} flag, e.g. "
                f"{cohort.loc[off, 'pmid'].head(5).tolist()}."
            )
    expected = cohort["pmid"].map(recomputed).fillna(0).astype("int64")
    bad = cohort["n_units"].astype("int64") != expected
    if bad.any():
        raise GuardError(
            f"{int(bad.sum())} cohort PMIDs carry an n_units that differs from the occurrences "
            f"(the cohort was not built from this unit table), e.g. "
            f"{cohort.loc[bad, 'pmid'].head(5).tolist()}."
        )


def occurrence_table(
    occurrences: pd.DataFrame, codes: pd.Series, cohort: pd.DataFrame
) -> pd.DataFrame:
    """De-duplicated (pmid, unit_id) occurrences of cohort publications with each unit's code and
    the publication's cohort year. Every occurrence PMID must be in the cohort (L1 guarantees it,
    so one that is not means a mismatched pair of inputs), the cohort's n_units must match, and
    every unit must carry a label."""
    occ = occurrences[["pmid", "unit_id"]].copy()
    occ["pmid"] = pd.to_numeric(occ["pmid"]).astype("int64")
    occ = occ.drop_duplicates(["pmid", "unit_id"])
    outside = ~occ["pmid"].isin(cohort["pmid"])
    if outside.any():
        pmids = sorted(occ.loc[outside, "pmid"].unique().tolist())
        raise GuardError(
            f"{len(pmids)} occurrence PMIDs are not in the cohort (a mismatched cohort and unit "
            f"table), e.g. {pmids[:5]}."
        )
    check_cohort_units(cohort, occ)
    unlabeled = ~occ["unit_id"].isin(codes.index)
    if unlabeled.any():
        n = occ.loc[unlabeled, "unit_id"].nunique()
        raise GuardError(f"{n} units on cohort publications have no label.")
    occ["code"] = occ["unit_id"].map(codes).astype(str)
    occ = occ.merge(cohort[["pmid", "year", "in_network_series"]], on="pmid", how="left")
    return occ.reset_index(drop=True)


def size_stratum(n_units: pd.Series) -> pd.Series:
    """Size strata on distinct units: 2, 3-4, 5-7, 8+; empty for fewer than two units."""
    out = pd.cut(n_units, bins=[1.5, 2.5, 4.5, 7.5, np.inf], labels=list(STRATA))
    return out.astype(object).where(n_units >= 2, None)


def publication_table(
    cohort: pd.DataFrame,
    occ: pd.DataFrame,
    drop_codes: Iterable[str] = (),
    code_map: Mapping[str, str] | None = None,
    n_institutions: pd.Series | None = None,
    unit_labels: pd.Series | None = None,
    label_domains: Iterable[str] | None = None,
) -> pd.DataFrame:
    """One row per cohort publication: distinct units (size), domain units, V23 and procedural
    units, span (distinct V01-V22 codes, mapped through code_map when given), size stratum and the
    two outcomes. Units with a code in drop_codes are removed before anything is counted (s04).

    Two optional arguments, added for the institution level (28 Nov 2026); without them nothing
    changes. n_institutions (pmid -> k, the distinct identified institutions) adds the columns
    n_institutions and institution_stratum (A6). unit_labels (unit_id -> label) with
    label_domains counts span on the units' labels instead of their codes: a unit is a domain
    unit when its label is in label_domains (s08, the v1 labels)."""
    drop = set(drop_codes)
    o = occ.loc[~occ["code"].isin(drop)] if drop else occ
    if unit_labels is None:
        is_dom = o["code"].isin(DOMAINS)
    else:
        if label_domains is None:
            raise GuardError("Span on unit labels needs the labels that count as domains.")
        labels = o["unit_id"].map(pd.Series(unit_labels).astype(str))
        if labels.isna().any():
            raise GuardError(f"{int(labels.isna().sum())} unit occurrences have no unit label.")
        is_dom = labels.isin(set(label_domains))
    per = pd.DataFrame(
        {
            "n_units": o.groupby("pmid")["unit_id"].nunique(),
            "n_domain_units": is_dom.groupby(o["pmid"]).sum(),
            "n_v23_units": o["code"].eq(UNIT_NOT_SPECIFIED).groupby(o["pmid"]).sum(),
            "n_procedural_units": o["code"].isin(PROCEDURAL).groupby(o["pmid"]).sum(),
        }
    )
    if unit_labels is None:
        dom = o.loc[is_dom, ["pmid", "code"]]
    else:
        dom = pd.DataFrame({"pmid": o["pmid"], "code": labels}).loc[is_dom]
    if code_map is not None:
        dom = dom.assign(code=dom["code"].map(code_map))
    per["span"] = dom.groupby("pmid")["code"].nunique()
    # The cohort table's own n_units (L1) is kept as cohort_n_units; size here is recomputed from
    # the de-duplicated occurrences (and after any drop_codes).
    base = cohort.rename(columns={c: f"cohort_{c}" for c in per.columns if c in cohort.columns})
    pubs = base.merge(per, left_on="pmid", right_index=True, how="left")
    for col in ("n_units", "n_domain_units", "n_v23_units", "n_procedural_units", "span"):
        pubs[col] = pubs[col].fillna(0).astype("int64")
    pubs["size_stratum"] = size_stratum(pubs["n_units"])
    pubs["span_ge_2"] = pubs["span"] >= 2
    pubs["span_ge_3"] = pubs["span"] >= 3
    if n_institutions is not None:
        k = pd.Series(n_institutions)
        k.index = pd.to_numeric(pd.Series(k.index)).astype("int64").to_numpy()
        if k.index.duplicated().any():
            raise GuardError("The institution counts list a PMID more than once.")
        k = pd.to_numeric(k)
        if k.isna().any() or (k < 0).any() or (k != k.round()).any():
            raise GuardError("Institution counts must be whole numbers of at least 0.")
        pubs["n_institutions"] = pubs["pmid"].map(k.astype("int64")).astype("Int64")
        stratum = pd.Series(None, index=pubs.index, dtype=object)
        has = pubs["n_institutions"].notna()
        stratum[has] = institution_stratum(pubs.loc[has, "n_institutions"].astype("int64"))
        pubs["institution_stratum"] = stratum
    return pubs


def eligible(pubs: pd.DataFrame, window: tuple[int, int], rule: str = "at_least_2_units"):
    """Network-series publications in the window that meet an eligibility rule."""
    base = pubs["in_network_series"] & pubs["year"].between(*window)
    if rule == "at_least_2_units":
        cond = pubs["n_units"] >= 2
    elif rule == "at_least_1_domain_unit":
        cond = pubs["n_domain_units"] >= 1
    elif rule == "at_least_2_domain_units":
        cond = pubs["n_domain_units"] >= 2
    elif rule == "all":
        cond = pd.Series(True, index=pubs.index)
    else:
        raise GuardError(f"Unknown eligibility rule {rule!r}.")
    return pubs.loc[base & cond]


def domain_matrix(occ: pd.DataFrame, pmids: Iterable[int]) -> pd.DataFrame:
    """Binary publication x V01-V22 matrix: True where the publication has a unit of the code."""
    pmids = pd.Index(list(pmids), name="pmid")
    d = occ.loc[occ["pmid"].isin(pmids) & occ["code"].isin(DOMAINS), ["pmid", "code"]]
    m = pd.crosstab(d["pmid"], d["code"]).gt(0)
    return m.reindex(index=pmids, columns=list(DOMAINS), fill_value=False).astype(bool)


# --------------------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------------------


def _share(k: int, n: int) -> float:
    return k / n if n else float("nan")


Boot = tuple[int, int]  # (resamples, seed) for the proportions' bootstrap intervals


def wilson_clipped(k: int, n: int) -> tuple[float, float]:
    """Wilson 95% interval clipped to [0, 1]. labeling_v2.wilson can return about -1e-17 at k = 0
    and 1 - 1e-16 at k = n, where the exact bounds are 0 and 1; those are set exactly."""
    lo, hi = wilson(int(k), int(n), z=WILSON_Z)
    if not n:
        return lo, hi
    lo, hi = min(max(lo, 0.0), 1.0), min(max(hi, 0.0), 1.0)
    return (0.0 if k == 0 else lo), (1.0 if k == n else hi)


def bootstrap_proportion(k: int, n: int, boot: Boot) -> tuple[float, float]:
    """Percentile bootstrap 95% interval of k / n over the denominator's n items (plan A8):
    papers, or unit occurrences for the occurrence shares. Resampling n items with replacement
    from n with k successes gives Binomial(n, k / n) successes, so the resamples are drawn that
    way. The seed is combined with (k, n), so an
    interval does not depend on the order in which tables are built."""
    n_boot, seed = boot
    if not n:
        return float("nan"), float("nan")
    rng = np.random.default_rng([int(seed), int(k), int(n)])
    draws = rng.binomial(int(n), k / n, size=int(n_boot)) / n
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return float(lo), float(hi)


def _with_wilson(k: int, n: int, prefix: str, boot: Boot) -> dict[str, Any]:
    lo, hi = wilson_clipped(int(k), int(n))
    b_lo, b_hi = bootstrap_proportion(int(k), int(n), boot)
    return {
        f"n_{prefix}": int(k),
        f"share_{prefix}": _share(k, n),
        f"{prefix}_lo": lo,
        f"{prefix}_hi": hi,
        f"{prefix}_boot_lo": b_lo,
        f"{prefix}_boot_hi": b_hi,
    }


def _boot(settings: Settings) -> Boot:
    return settings.n_boot, settings.seed


def _years(window: tuple[int, int]) -> list[int]:
    return list(range(window[0], window[1] + 1))


def _label(window: tuple[int, int]) -> str:
    return f"{window[0]}-{window[1]}"


# --------------------------------------------------------------------------------------
# A1 and A2: annual counts, growth, count-balanced periods
# --------------------------------------------------------------------------------------


def annual_counts(cohort: pd.DataFrame, settings: Settings) -> pd.DataFrame:
    """Annual counts by series, 1988 (or the first year) to max_year, with the flagged groups."""
    start = min(settings.descriptive[0], int(cohort["year"].min()))
    rows = []
    for y in range(start, settings.max_year + 1):
        c = cohort.loc[cohort["year"] == y]
        pub = c["in_publication_series"]
        rows.append(
            {
                "year": y,
                "window": "primary"
                if settings.primary[0] <= y <= settings.primary[1]
                else ("descriptive"),
                "publication_series": int(pub.sum()),
                "network_series": int(c["in_network_series"].sum()),
                "meeting_abstracts_flagged": int((pub & c["is_meeting_abstract"]).sum()),
                "retracted_flagged": int((pub & c["is_retracted"]).sum()),
                "preprints_publication_series_only": int(
                    (pub & c["is_preprint"] & ~c["in_network_series"]).sum()
                ),
            }
        )
    return pd.DataFrame(rows)


def growth_fit(counts: pd.Series, window: tuple[int, int]) -> dict[str, Any]:
    """Log-linear OLS of annual counts on year, with a t-based 95% CI (as in
    plan_draft2_checks.period_check). counts: year -> publications."""
    years = _years(window)
    y_counts = counts.reindex(years)
    if y_counts.isna().any() or (y_counts <= 0).any():
        raise ValueError("Every year of the window needs a positive count for a log-linear fit.")
    x = np.asarray(years, dtype=float) - years[0]
    y = np.log(y_counts.to_numpy(dtype=float))
    slope, intercept = np.polyfit(x, y, 1)
    resid = y - (slope * x + intercept)
    df = len(x) - 2
    se = math.sqrt((resid @ resid) / df / ((x - x.mean()) @ (x - x.mean())))
    t975 = float(stats.t.ppf(0.975, df))
    lo, hi = slope - t975 * se, slope + t975 * se
    return {
        "window": _label(window),
        "series": "publication",
        "n_years": len(x),
        "slope_log": float(slope),
        "slope_se": float(se),
        "t_critical": t975,
        "df": df,
        "annual_growth": float(np.exp(slope) - 1),
        "annual_growth_ci_low": float(np.exp(lo) - 1),
        "annual_growth_ci_high": float(np.exp(hi) - 1),
        "doubling_years": float(np.log(2) / slope) if slope > 0 else float("nan"),
    }


def periods_table(cohort: pd.DataFrame, settings: Settings) -> pd.DataFrame:
    """The count-balanced periods (build_balanced_periods) on the network series, primary window."""
    net = cohort.loc[cohort["in_network_series"], "year"]
    lo, hi = settings.primary
    periods = build_balanced_periods(
        net, settings.n_bins, min_year=lo, max_year=hi, min_years_per_bin=1
    )
    rows = []
    for p in periods:
        inside = cohort["year"].between(p.start_year, p.end_year)
        rows.append(
            {
                "period": p.label,
                "start_year": p.start_year,
                "end_year": p.end_year,
                "network_series": int((inside & cohort["in_network_series"]).sum()),
                "publication_series": int((inside & cohort["in_publication_series"]).sum()),
            }
        )
    return pd.DataFrame(rows)


def affiliation_coverage(cohort: pd.DataFrame, boot: Boot) -> pd.DataFrame:
    """Share of publication-series records listing more than one affiliation string, by year."""
    pub = cohort.loc[cohort["in_publication_series"]]
    rows = []
    for y, g in pub.groupby("year"):
        k = int((g["n_raw_strings"] > 1).sum())
        rows.append(
            {"year": int(y), "publications": len(g), **_with_wilson(k, len(g), "multi", boot)}
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------------------
# Domain composition by year
# --------------------------------------------------------------------------------------


def domain_composition(occ: pd.DataFrame, pubs: pd.DataFrame, settings: Settings):
    """Network-series domain composition by year (and pooled per window): unit shares on unique
    units and on de-duplicated occurrences; share of publications with at least one unit of each
    code; V23 and procedural shares; publications with no V01-V22 unit."""
    boot = _boot(settings)
    o = occ.loc[occ["in_network_series"]]
    p = pubs.loc[pubs["in_network_series"] & (pubs["n_units"] > 0)]
    spans = [(str(y), (int(y), int(y))) for y in sorted(o["year"].unique())]
    spans += [(_label(settings.descriptive), settings.descriptive)]
    spans += [(_label(settings.primary), settings.primary)]
    code_rows, pub_rows, miss_rows = [], [], []
    for label, (lo, hi) in spans:
        oy = o.loc[o["year"].between(lo, hi)]
        py = p.loc[p["year"].between(lo, hi)]
        units = oy.drop_duplicates("unit_id")
        bases = {"unique_units": units["code"], "occurrences": oy["code"]}
        for basis, codes in bases.items():
            vc = codes.value_counts()
            for code in ALL_CODES:
                k = int(vc.get(code, 0))
                code_rows.append(
                    {
                        "year": label,
                        "basis": basis,
                        "code": code,
                        "n": k,
                        "total": len(codes),
                        "share": _share(k, len(codes)),
                    }
                )
        has = oy.drop_duplicates(["pmid", "code"])["code"].value_counts()
        for code in ALL_CODES:
            pub_rows.append(
                {
                    "year": label,
                    "code": code,
                    "publications": len(py),
                    **_with_wilson(int(has.get(code, 0)), len(py), "with_code", boot),
                }
            )
        miss = {"year": label}
        for basis, codes in bases.items():
            miss[f"{basis}"] = len(codes)
            miss[f"share_v23_{basis}"] = _share(int(codes.eq(UNIT_NOT_SPECIFIED).sum()), len(codes))
            miss[f"share_procedural_{basis}"] = _share(
                int(codes.isin(PROCEDURAL).sum()), len(codes)
            )
        miss["publications"] = len(py)
        miss |= _with_wilson(
            int((py["n_domain_units"] == 0).sum()), len(py), "no_domain_unit", boot
        )
        miss |= _with_wilson(int((py["n_v23_units"] > 0).sum()), len(py), "any_v23_unit", boot)
        miss_rows.append(miss)
    prim = o.loc[o["year"].between(*settings.primary)]
    pp = prim.drop_duplicates(["pmid", "code"])["code"].value_counts()
    uu = prim.drop_duplicates("unit_id")["code"].value_counts()
    oc = prim["code"].value_counts()
    counts = pd.DataFrame(
        {
            "window": _label(settings.primary),
            "code": list(ALL_CODES),
            "unique_units": [int(uu.get(c, 0)) for c in ALL_CODES],
            "occurrences": [int(oc.get(c, 0)) for c in ALL_CODES],
            "publications": [int(pp.get(c, 0)) for c in ALL_CODES],
        }
    )
    return {
        "code_share_by_year.csv": pd.DataFrame(code_rows),
        "pub_share_by_code_year.csv": pd.DataFrame(pub_rows),
        "missingness_by_year.csv": pd.DataFrame(miss_rows),
        "fig3b_domain_counts.csv": counts,
    }


# --------------------------------------------------------------------------------------
# A5: span per publication
# --------------------------------------------------------------------------------------


def span_by_year(elig: pd.DataFrame, window: tuple[int, int], boot: Boot) -> pd.DataFrame:
    """Shares with span >= 2 and >= 3 among eligible papers, by year and pooled: Wilson 95% and
    bootstrap 95%."""
    rows = []
    for label, (lo, hi) in [(str(y), (y, y)) for y in _years(window)] + [(_label(window), window)]:
        g = elig.loc[elig["year"].between(lo, hi)]
        n = len(g)
        rows.append(
            {
                "year": label,
                "n_eligible": n,
                **_with_wilson(int(g["span_ge_2"].sum()), n, "span_ge_2", boot),
                **_with_wilson(int(g["span_ge_3"].sum()), n, "span_ge_3", boot),
            }
        )
    return pd.DataFrame(rows)


def eligibility_coverage(
    pubs: pd.DataFrame, window: tuple[int, int], rules: Iterable[str], boot: Boot
) -> pd.DataFrame:
    """For each eligibility rule and year: network-series publications, eligible papers, their
    share of the network series, and the span shares among them (Wilson 95%)."""
    rows = []
    for rule in rules:
        e = eligible(pubs, window, rule)
        for label, (lo, hi) in [(str(y), (y, y)) for y in _years(window)] + [
            (_label(window), window)
        ]:
            net = int((pubs["in_network_series"] & pubs["year"].between(lo, hi)).sum())
            g = e.loc[e["year"].between(lo, hi)]
            rows.append(
                {
                    "rule": rule,
                    "year": label,
                    "network_series": net,
                    "n_eligible": len(g),
                    "coverage": _share(len(g), net),
                    **_with_wilson(int(g["span_ge_2"].sum()), len(g), "span_ge_2", boot),
                    **_with_wilson(int(g["span_ge_3"].sum()), len(g), "span_ge_3", boot),
                }
            )
    return pd.DataFrame(rows)


def state_shares(
    occ: pd.DataFrame, elig: pd.DataFrame, window: tuple[int, int], boot: Boot
) -> pd.DataFrame:
    """Among eligible papers' de-duplicated unit occurrences, by year: the shares of V23 and of
    procedural units, kept apart, and the share of papers with any V23 unit."""
    o = occ.loc[occ["pmid"].isin(elig["pmid"])]
    rows = []
    for label, (lo, hi) in [(str(y), (y, y)) for y in _years(window)] + [(_label(window), window)]:
        oy = o.loc[o["year"].between(lo, hi)]
        g = elig.loc[elig["year"].between(lo, hi)]
        n = len(oy)
        rows.append(
            {
                "year": label,
                "occurrences": n,
                **_with_wilson(int(oy["code"].eq(UNIT_NOT_SPECIFIED).sum()), n, "v23", boot),
                **_with_wilson(int(oy["code"].isin(PROCEDURAL).sum()), n, "procedural", boot),
                "n_eligible": len(g),
                **_with_wilson(int((g["n_v23_units"] > 0).sum()), len(g), "papers_any_v23", boot),
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------------------
# A6: size strata, logit, standardization, bootstrap
# --------------------------------------------------------------------------------------


def strata_shares(elig: pd.DataFrame, window: tuple[int, int], boot: Boot) -> pd.DataFrame:
    """Span shares within each size stratum, by year and pooled (Wilson and bootstrap 95%)."""
    rows = []
    spans = [(str(y), (y, y)) for y in _years(window)] + [(_label(window), window)]
    for label, (lo, hi) in spans:
        gy = elig.loc[elig["year"].between(lo, hi)]
        for s in STRATA:
            g = gy.loc[gy["size_stratum"] == s]
            rows.append(
                {
                    "year": label,
                    "stratum": s,
                    "n_eligible": len(g),
                    **_with_wilson(int(g["span_ge_2"].sum()), len(g), "span_ge_2", boot),
                    **_with_wilson(int(g["span_ge_3"].sum()), len(g), "span_ge_3", boot),
                }
            )
    return pd.DataFrame(rows)


def reference_distribution(elig_pooled: pd.DataFrame) -> pd.Series:
    """Stratum shares among the pooled eligible papers (protocol: pooled 2016-2025)."""
    vc = elig_pooled["size_stratum"].value_counts()
    n = int(vc.sum())
    if n == 0:
        raise ValueError("No eligible papers for the reference size distribution.")
    return pd.Series({s: int(vc.get(s, 0)) / n for s in STRATA}, name="share")


def _expit(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def _exp(x: float) -> float:
    with np.errstate(over="ignore"):
        return float(np.exp(x)) if np.isfinite(x) else float("nan")


def _fit_cells(X: np.ndarray, n: np.ndarray, k: np.ndarray) -> tuple[np.ndarray, bool]:
    """Unpenalized logit on cell counts: returns [intercept, coefs...] and whether it converged."""
    ev, ne = k > 0, (n - k) > 0
    Xr = np.vstack([X[ev], X[ne]])
    yr = np.r_[np.ones(int(ev.sum())), np.zeros(int(ne.sum()))]
    w = np.r_[k[ev], (n - k)[ne]].astype(float)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ConvergenceWarning)
        m = LogisticRegression(penalty=None, solver="lbfgs", max_iter=10_000, tol=1e-10)
        m.fit(Xr, yr, sample_weight=w)
    converged = not any(issubclass(c.category, ConvergenceWarning) for c in caught)
    return np.r_[m.intercept_, m.coef_[0]], converged


@dataclass
class _CellFit:
    """One fit of both A6 models on cell counts (n, k per year x stratum)."""

    std: np.ndarray  # standardized probability by year (NaN where a year has no papers)
    cat_params: dict[str, float]
    lin_params: dict[str, float]
    structural_zero_strata: tuple[str, ...]
    structural_one_strata: tuple[str, ...]
    degenerate_years: tuple[int, ...]
    converged: bool


def _fit_both(
    n: np.ndarray,
    k: np.ndarray,
    years: list[int],
    reference: np.ndarray,
    center: float,
) -> _CellFit:
    """n, k: arrays (n_years, n_strata) of papers and papers with span >= 3. Fits
    logit ~ C(year) + C(stratum) (standardized annual probabilities) and logit ~ year + C(stratum)
    (the trend). A stratum with no events (or only events) has no finite maximum-likelihood
    estimate: it takes its limit, probability 0 (or 1), and leaves both fits, which is the limit
    of the full model's estimate. The same holds for a year in the categorical model. A year with
    papers only in such strata leaves the other strata's probability unidentified (NaN)."""
    n_s, k_s = n.sum(axis=0), k.sum(axis=0)
    if np.any((reference > 0) & (n_s == 0)):
        raise ValueError("A stratum in the reference distribution has no papers in the fit.")
    zero_s = (n_s > 0) & (k_s == 0)
    one_s = (n_s > 0) & (k_s == n_s)
    live_s = (n_s > 0) & ~zero_s & ~one_s
    present_y = n.sum(axis=1) > 0
    nl_y, kl_y = n[:, live_s].sum(axis=1), k[:, live_s].sum(axis=1)
    unident_y = present_y & (nl_y == 0)
    zero_y = (nl_y > 0) & (kl_y == 0)
    one_y = (nl_y > 0) & (kl_y == nl_y)
    live_y = (nl_y > 0) & ~zero_y & ~one_y
    ls = np.flatnonzero(live_s)
    names_s = [STRATA[j] for j in ls]
    std = np.full(len(years), np.nan)
    cat_params: dict[str, float] = {}
    lin_params: dict[str, float] = {}
    converged = True
    eff_y: dict[int, float] = {}
    eff_s: dict[int, float] = {}
    b0 = float("nan")
    ly = np.flatnonzero(live_y)
    if len(ly) and len(ls):
        yi, si = np.nonzero(np.outer(live_y, live_s))
        cn, ck = n[yi, si], k[yi, si]
        Xy = (yi[:, None] == ly[None, 1:]).astype(float)
        Xs = (si[:, None] == ls[None, 1:]).astype(float)
        beta, ok = _fit_cells(np.hstack([Xy, Xs]), cn, ck)
        converged &= ok
        b0, by, bs = float(beta[0]), beta[1 : len(ly)], beta[len(ly) :]
        cat_params["intercept"] = b0
        cat_params |= {f"year[{years[i]}]": float(b) for i, b in zip(ly[1:], by, strict=True)}
        cat_params |= {f"stratum[{s}]": float(b) for s, b in zip(names_s[1:], bs, strict=True)}
        eff_y = dict(zip(ly.tolist(), np.r_[0.0, by].tolist(), strict=True))
        eff_s = dict(zip(ls.tolist(), np.r_[0.0, bs].tolist(), strict=True))
    for i in np.flatnonzero(present_y):
        p = np.zeros(len(STRATA))
        for j in range(len(STRATA)):
            if one_s[j]:
                p[j] = 1.0
            elif not live_s[j]:
                p[j] = 0.0
            elif unident_y[i]:
                p[j] = np.nan
            elif zero_y[i]:
                p[j] = 0.0
            elif one_y[i]:
                p[j] = 1.0
            else:
                p[j] = _expit(b0 + eff_y[i] + eff_s[j])
        std[i] = float(reference @ p) if not np.isnan(p[reference > 0]).any() else np.nan
    # The linear-year model: every year with papers in a live stratum (a year's degenerate margin
    # is not a separation for a continuous year term).
    yi, si = np.nonzero(np.outer(nl_y > 0, live_s))
    cn, ck = n[yi, si], k[yi, si]
    if len(ls) and ck.sum() > 0 and (cn - ck).sum() > 0 and len(set(yi.tolist())) >= 2:
        xl = np.asarray(years, dtype=float)[yi] - center
        Xs = (si[:, None] == ls[None, 1:]).astype(float)
        beta_l, ok_l = _fit_cells(np.hstack([xl[:, None], Xs]), cn, ck)
        converged &= ok_l
        lin_params["intercept"] = float(beta_l[0])
        lin_params["year_linear"] = float(beta_l[1])
        lin_params |= {
            f"stratum[{s}]": float(b) for s, b in zip(names_s[1:], beta_l[2:], strict=True)
        }
    return _CellFit(
        std=std,
        cat_params=cat_params,
        lin_params=lin_params,
        structural_zero_strata=tuple(STRATA[j] for j in np.flatnonzero(zero_s)),
        structural_one_strata=tuple(STRATA[j] for j in np.flatnonzero(one_s)),
        degenerate_years=tuple(years[i] for i in np.flatnonzero(present_y & ~live_y)),
        converged=converged,
    )


def _cells(elig: pd.DataFrame, years: list[int]) -> tuple[np.ndarray, np.ndarray]:
    yi = elig["year"].map({y: i for i, y in enumerate(years)}).to_numpy()
    si = elig["size_stratum"].map({s: j for j, s in enumerate(STRATA)}).to_numpy()
    if pd.isna(yi).any() or pd.isna(si).any():
        raise ValueError("Every eligible paper needs a year in the window and a size stratum.")
    return (yi.astype(int) * len(STRATA) + si.astype(int)), elig["span_ge_3"].to_numpy(bool)


def fit_size_model(
    elig: pd.DataFrame,
    window: tuple[int, int],
    reference: pd.Series,
    n_boot: int,
    seed: int,
    structural_zero: str = STRATA[0],
    institutions_term: str = "after_L3",
) -> dict[str, Any]:
    """A6 on the eligible papers of a window: span >= 3 on categorical year and size strata,
    annual predicted probabilities standardized to the reference stratum distribution, a
    linear-year model with strata (the trend test), and a percentile bootstrap over publications
    (n_boot resamples, seed). The reference distribution is held fixed across resamples.
    structural_zero is the protocol's structural_zero_stratum: a paper in it with span >= 3 is
    impossible and stops the fit.

    Returns {'coefs': DataFrame, 'standardized': DataFrame, 'trend': dict}.

    institutions_term "strata" (institution_level.a6_institutions_term, 28 Nov 2026) adds the
    institution strata: cells are year x unit stratum x institution stratum, the reference is
    the joint distribution (reference_distribution_joint) and fit_size_model_joint does the work.
    Any other value is the units-only model, unchanged."""
    if institutions_term == "strata":
        return fit_size_model_joint(elig, window, reference, n_boot, seed, structural_zero)
    years = _years(window)
    ref = reference.reindex(list(STRATA)).fillna(0.0).to_numpy(float)
    if structural_zero not in STRATA:
        raise GuardError(f"Unknown structural-zero stratum {structural_zero!r}.")
    impossible = elig["size_stratum"].eq(structural_zero) & elig["span_ge_3"].astype(bool)
    if impossible.any():
        raise GuardError(
            f"{int(impossible.sum())} papers in stratum {structural_zero!r} have span >= 3, which "
            "the protocol treats as impossible (a structural zero)."
        )
    cell, y = _cells(elig, years)
    C = len(years) * len(STRATA)
    shape = (len(years), len(STRATA))
    center = (years[0] + years[-1]) / 2

    def counts(c: np.ndarray, out: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        n = np.bincount(c, minlength=C).reshape(shape)
        k = np.bincount(c, weights=out, minlength=C).reshape(shape)
        return n, k

    n, k = counts(cell, y.astype(float))
    main = _fit_both(n, k, years, ref, center)
    rng = np.random.default_rng(seed)
    N = len(cell)
    boot_std = np.full((n_boot, len(years)), np.nan)
    boot_cat: list[dict[str, float]] = []
    boot_lin: list[dict[str, float]] = []
    not_converged = 0
    skipped = 0
    changed_levels = 0
    for b in range(n_boot):
        idx = rng.integers(0, N, N)
        nb, kb = counts(cell[idx], y[idx].astype(float))
        lost_stratum = np.any((ref > 0) & (nb.sum(axis=0) == 0))
        lost_year = np.any((n.sum(axis=1) > 0) & (nb.sum(axis=1) == 0))
        if lost_stratum or lost_year:
            # A resample without any paper of a reference stratum or of a year cannot give the
            # same estimand; it is skipped and counted.
            boot_cat.append({})
            boot_lin.append({})
            skipped += 1
            continue
        fb = _fit_both(nb, kb, years, ref, center)
        same = (
            fb.structural_zero_strata == main.structural_zero_strata
            and fb.structural_one_strata == main.structural_one_strata
            and fb.degenerate_years == main.degenerate_years
        )
        changed_levels += int(not same)
        not_converged += int(not fb.converged)
        boot_std[b] = fb.std
        # Coefficients are comparable only when the same levels are in the fit (same reference
        # categories); standardized probabilities are comparable always.
        boot_cat.append(fb.cat_params if same else {})
        boot_lin.append(fb.lin_params if same else {})

    def pct(values: list[float]) -> tuple[float, float, int]:
        v = np.asarray([x for x in values if np.isfinite(x)], dtype=float)
        if not len(v):
            return float("nan"), float("nan"), 0
        lo, hi = np.percentile(v, [2.5, 97.5])
        return float(lo), float(hi), len(v)

    coef_rows = []
    for model, params, boots in (
        ("categorical_year", main.cat_params, boot_cat),
        ("linear_year", main.lin_params, boot_lin),
    ):
        for term, est in params.items():
            lo, hi, nv = pct([bd.get(term, float("nan")) for bd in boots])
            coef_rows.append(
                {
                    "model": model,
                    "term": term,
                    "log_odds": est,
                    "odds_ratio": _exp(est),
                    "boot_lo": lo,
                    "boot_hi": hi,
                    "boot_n": nv,
                }
            )
    n_y = n.sum(axis=1)
    k_y = k.sum(axis=1)
    std_rows = []
    for i, yr in enumerate(years):
        lo, hi, nv = pct(list(boot_std[:, i]))
        std_rows.append(
            {
                "year": yr,
                "n_eligible": int(n_y[i]),
                "crude_share_span_ge_3": _share(int(k_y[i]), int(n_y[i])),
                "standardized_span_ge_3": float(main.std[i]),
                "boot_lo": lo,
                "boot_hi": hi,
                "boot_n": nv,
            }
        )
    diff = main.std[-1] - main.std[0]
    d_lo, d_hi, d_n = pct(list(boot_std[:, -1] - boot_std[:, 0]))
    slope = main.lin_params.get("year_linear", float("nan"))
    s_lo, s_hi, s_n = pct([bd.get("year_linear", float("nan")) for bd in boot_lin])
    trend = {
        "window": _label(window),
        "n_eligible": int(N),
        "outcome": "span_ge_3",
        "year_linear_log_odds": slope,
        "year_linear_odds_ratio": _exp(slope),
        "year_linear_boot_lo": s_lo,
        "year_linear_boot_hi": s_hi,
        "year_linear_boot_n": s_n,
        "year_center": center,
        "standardized_first_year": float(main.std[0]),
        "standardized_last_year": float(main.std[-1]),
        "standardized_diff_last_minus_first": float(diff),
        "standardized_diff_boot_lo": d_lo,
        "standardized_diff_boot_hi": d_hi,
        "standardized_diff_boot_n": d_n,
        "reference_distribution": {s: float(r) for s, r in zip(STRATA, ref, strict=True)},
        "structural_zero_strata": list(main.structural_zero_strata),
        "structural_one_strata": list(main.structural_one_strata),
        "degenerate_years": list(main.degenerate_years),
        "main_fit_converged": bool(main.converged),
        "n_boot": n_boot,
        "seed": seed,
        "boot_not_converged": not_converged,
        "boot_skipped_missing_level": skipped,
        "boot_level_pattern_changed": changed_levels,
        "structural_zero_stratum_protocol": structural_zero,
        "institutions_term": (
            "not included (protocol: after_L3; L3 not built); interim"
            if institutions_term == "after_L3"
            else institutions_term
        ),
    }
    return {
        "coefs": pd.DataFrame(coef_rows),
        "standardized": pd.DataFrame(std_rows),
        "trend": trend,
    }


# --------------------------------------------------------------------------------------
# A5: descriptive domain mixing by window (pairs, triples, partner profiles)
# --------------------------------------------------------------------------------------


def domain_pairs(
    occ: pd.DataFrame, elig: pd.DataFrame, periods: pd.DataFrame
) -> dict[str, pd.DataFrame]:
    """Per-publication binary co-occurrence among eligible papers, by window: each unordered
    V01-V22 pair (pair_counts_by_window.csv), each unordered triple (triples_by_window.csv), and
    each domain's partner profile, the share of its multi-domain papers that also hold each partner
    (partner_profiles_by_window.csv). periods: period, start_year, end_year (the pooled window
    added by the caller as a row of its own). The permutation reference for these pair counts
    (D8) is ai_diabetology.mixing_v2_1, which counts pairs the same way."""
    pair_rows, triple_rows, prof_rows = [], [], []
    nd = len(DOMAINS)
    for p in periods.itertuples(index=False):
        g = elig.loc[elig["year"].between(p.start_year, p.end_year)]
        m = domain_matrix(occ, g["pmid"]).to_numpy(dtype=np.int64)
        co = m.T @ m
        n_dom = np.diag(co)
        multi = m[m.sum(axis=1) >= 2]
        n_multi = multi.sum(axis=0)
        n_three = int((m.sum(axis=1) >= 3).sum())
        for a in range(nd):
            for b in range(a + 1, nd):
                pair_rows.append(
                    {
                        "window": p.period,
                        "domain_a": DOMAINS[a],
                        "domain_b": DOMAINS[b],
                        "n_papers_pair": int(co[a, b]),
                        "n_papers_a": int(n_dom[a]),
                        "n_papers_b": int(n_dom[b]),
                        "n_eligible": len(g),
                    }
                )
                both = m[:, a] * m[:, b]
                tri = both @ m
                for c in range(b + 1, nd):
                    triple_rows.append(
                        {
                            "window": p.period,
                            "domain_a": DOMAINS[a],
                            "domain_b": DOMAINS[b],
                            "domain_c": DOMAINS[c],
                            "n_papers_triple": int(tri[c]),
                            "n_papers_span_ge_3": n_three,
                            "n_eligible": len(g),
                        }
                    )
            for b in range(nd):
                if a == b:
                    continue
                prof_rows.append(
                    {
                        "window": p.period,
                        "domain": DOMAINS[a],
                        "partner": DOMAINS[b],
                        "n_papers_pair": int(co[a, b]),
                        "n_multidomain_papers_with_domain": int(n_multi[a]),
                        "share": _share(int(co[a, b]), int(n_multi[a])),
                    }
                )
    return {
        "pair_counts_by_window.csv": pd.DataFrame(pair_rows),
        "triples_by_window.csv": pd.DataFrame(triple_rows),
        "partner_profiles_by_window.csv": pd.DataFrame(prof_rows),
    }


# --------------------------------------------------------------------------------------
# A11: sensitivities and the material-change rule
# --------------------------------------------------------------------------------------


def material_change(
    main: tuple[float, float, float], sens: tuple[float, float, float]
) -> dict[str, Any]:
    """The protocol's rule (direction_or_ci_excludes_null, with
    sign_change_needs_a_ci_excluding_null): material if whether the 95% CI excludes no change (0)
    differs between the runs, or if the estimate changes sign while at least one of the two CIs
    excludes 0. Zero has no direction, so only a strict flip (+ to -, - to +) is a change of sign.
    If any estimate or bound is not finite, the comparison is not estimable: material is None.
    Each argument is (estimate, lo, hi)."""
    values = [float(v) for v in (*main, *sens)]
    if not all(math.isfinite(v) for v in values):
        return {
            "direction_changed": None,
            "ci_excludes_null_main": None,
            "ci_excludes_null_sensitivity": None,
            "null_exclusion_changed": None,
            "material": None,
            "reason": "not estimable",
        }

    def excludes(lo: float, hi: float) -> bool:
        return bool(lo > 0 or hi < 0)

    flipped = bool(np.sign(main[0]) * np.sign(sens[0]) < 0)
    ex_main, ex_sens = excludes(main[1], main[2]), excludes(sens[1], sens[2])
    direction = flipped and (ex_main or ex_sens)
    exclusion = ex_main != ex_sens
    if direction and exclusion:
        reason = "direction and null exclusion changed"
    elif direction:
        reason = "direction changed"
    elif exclusion:
        reason = "null exclusion changed"
    elif flipped:
        reason = "sign changed, both CIs include 0: not material"
    else:
        reason = "no material change"
    return {
        "direction_changed": direction,
        "ci_excludes_null_main": ex_main,
        "ci_excludes_null_sensitivity": ex_sens,
        "null_exclusion_changed": exclusion,
        "material": direction or exclusion,
        "reason": reason,
    }


def interdisciplinarity(
    pubs: pd.DataFrame,
    occ: pd.DataFrame,
    settings: Settings,
    window: tuple[int, int],
) -> dict[str, Any]:
    """The A5 and A6 outputs for one publication table and window. The reference size
    distribution is the pooled primary-window (2016-2025) eligible papers of the same table. occ
    must hold the same units the table was built from (for s04, without the dropped codes)."""
    boot = _boot(settings)
    elig = eligible(pubs, window, settings.eligible_rule)
    ref = reference_distribution(eligible(pubs, settings.primary, settings.eligible_rule))
    model = fit_size_model(
        elig,
        window,
        ref,
        settings.n_boot,
        settings.seed,
        structural_zero=settings.structural_zero_stratum,
        institutions_term=settings.institutions_term,
    )
    ref_n = eligible(pubs, settings.primary, settings.eligible_rule)["size_stratum"].value_counts()
    return {
        "span_by_year.csv": span_by_year(elig, window, boot),
        "eligible_denominator_by_year.csv": eligibility_coverage(
            pubs, window, (settings.eligible_rule, *settings.coverage_rules), boot
        ),
        "state_shares_by_year.csv": state_shares(occ, elig, window, boot),
        "strata_share_by_year.csv": strata_shares(elig, window, boot),
        "reference_size_distribution.csv": pd.DataFrame(
            {
                "stratum": list(STRATA),
                "n": [int(ref_n.get(s, 0)) for s in STRATA],
                "share": ref.to_numpy(),
                "basis": f"pooled {_label(settings.primary)} eligible papers",
            }
        ),
        "logit_units_only_coefs.csv": model["coefs"],
        "standardized_by_year.csv": model["standardized"],
        "trend.json": model["trend"],
    }


def _summary_rows(name: str, main: dict[str, Any], sens: dict[str, Any]) -> list[dict[str, Any]]:
    tm, ts = main["trend.json"], sens["trend.json"]
    rows = []
    for quantity, est, lo, hi in (
        (
            "year_linear_log_odds_span_ge_3",
            "year_linear_log_odds",
            "year_linear_boot_lo",
            "year_linear_boot_hi",
        ),
        (
            "standardized_diff_last_minus_first_span_ge_3",
            "standardized_diff_last_minus_first",
            "standardized_diff_boot_lo",
            "standardized_diff_boot_hi",
        ),
    ):
        m, s = (tm[est], tm[lo], tm[hi]), (ts[est], ts[lo], ts[hi])
        rows.append(
            {
                "sensitivity": name,
                "quantity": quantity,
                "window_main": tm["window"],
                "window_sensitivity": ts["window"],
                "n_eligible_main": tm["n_eligible"],
                "n_eligible_sensitivity": ts["n_eligible"],
                "main_estimate": m[0],
                "main_lo": m[1],
                "main_hi": m[2],
                "sensitivity_estimate": s[0],
                "sensitivity_lo": s[1],
                "sensitivity_hi": s[2],
                **material_change(m, s),
            }
        )
    for outcome in ("span_ge_2", "span_ge_3"):
        pm = main["span_by_year.csv"].iloc[-1]
        ps = sens["span_by_year.csv"].iloc[-1]
        rows.append(
            {
                "sensitivity": name,
                "quantity": f"pooled_share_{outcome} (level, no rule)",
                "window_main": tm["window"],
                "window_sensitivity": ts["window"],
                "n_eligible_main": int(pm["n_eligible"]),
                "n_eligible_sensitivity": int(ps["n_eligible"]),
                "main_estimate": pm[f"share_{outcome}"],
                "main_lo": pm[f"{outcome}_lo"],
                "main_hi": pm[f"{outcome}_hi"],
                "sensitivity_estimate": ps[f"share_{outcome}"],
                "sensitivity_lo": ps[f"{outcome}_lo"],
                "sensitivity_hi": ps[f"{outcome}_hi"],
            }
        )
    return rows


def large_record_check(pubs: pd.DataFrame, settings: Settings) -> pd.DataFrame:
    """PMIDs listed for s02 against the raw-string threshold (a check, not a rule): every
    publication at or over the threshold, and every listed PMID, with both flags."""
    listed = set(settings.large_record_pmids) | set(settings.meeting_abstract_pmids)
    over = pubs.loc[pubs["n_raw_strings"] >= settings.large_record_threshold, "pmid"]
    pmids = sorted(set(over) | listed)
    sub = pubs.set_index("pmid").reindex(pmids)
    return pd.DataFrame(
        {
            "pmid": pmids,
            "in_cohort": sub["year"].notna().to_numpy(),
            "in_network_series": sub["in_network_series"].eq(True).to_numpy(),
            "n_raw_strings": sub["n_raw_strings"].to_numpy(),
            "n_units": sub["n_units"].to_numpy(),
            "listed_meeting_abstract": [p in settings.meeting_abstract_pmids for p in pmids],
            "listed_large_record": [p in settings.large_record_pmids for p in pmids],
            "at_or_over_threshold": (
                sub["n_raw_strings"] >= settings.large_record_threshold
            ).to_numpy(),
        }
    )


SENSITIVITIES = (
    "s01_2019_2025",
    "s02_large_records_excluded",
    "s04_v23_and_unclassified_excluded",
    "s09_eight_groups",
    "s10_merged_specialties",
    "s11_retracted_excluded",
)


def sensitivity_inputs(
    c: pd.DataFrame, occ: pd.DataFrame, pubs: pd.DataFrame, settings: Settings
) -> dict[str, tuple[pd.DataFrame, pd.DataFrame, tuple[int, int]]]:
    """Each sensitivity's (publication table, occurrences, window). s04 drops V23 and the
    procedural units before anything is counted, in the table and in the occurrences its state
    shares are computed on."""
    excluded_s02 = set(settings.meeting_abstract_pmids) | set(settings.large_record_pmids)
    kept_occ = occ.loc[~occ["code"].isin(settings.not_domains)]
    prim = settings.primary
    return {
        "s01_2019_2025": (pubs, occ, settings.check),
        "s02_large_records_excluded": (pubs.loc[~pubs["pmid"].isin(excluded_s02)], occ, prim),
        "s04_v23_and_unclassified_excluded": (
            publication_table(c, occ, drop_codes=settings.not_domains),
            kept_occ,
            prim,
        ),
        "s09_eight_groups": (
            publication_table(c, occ, code_map=group_code_map(settings.groups)),
            occ,
            prim,
        ),
        "s10_merged_specialties": (
            publication_table(c, occ, code_map=merge_code_map(settings.merge)),
            occ,
            prim,
        ),
        "s11_retracted_excluded": (pubs.loc[~pubs["is_retracted"]], occ, prim),
    }


def run_all(
    cohort: pd.DataFrame,
    occurrences: pd.DataFrame,
    codes: pd.Series,
    settings: Settings,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Every domain-only output, keyed by relative path (subfolder/file), and a summary of counts.
    cohort: the L1 table; occurrences: unit_occurrences; codes: unit_id -> final code."""
    c = prepare_cohort(cohort, settings.max_year)
    occ = occurrence_table(occurrences, codes, c)
    pubs = publication_table(c, occ)
    out: dict[str, Any] = {}

    counts = annual_counts(c, settings)
    out["a1_a2_counts/annual_counts.csv"] = counts
    growth = growth_fit(counts.set_index("year")["publication_series"], settings.primary)
    out["a1_a2_counts/growth.json"] = growth
    periods = periods_table(c, settings)
    out["a1_a2_counts/periods.csv"] = periods
    out["a1_a2_counts/affiliation_coverage_by_year.csv"] = affiliation_coverage(c, _boot(settings))

    for name, df in domain_composition(occ, pubs, settings).items():
        out[f"domain_composition/{name}"] = df

    main = interdisciplinarity(pubs, occ, settings, settings.primary)
    a5 = ("span_by_year.csv", "eligible_denominator_by_year.csv", "state_shares_by_year.csv")
    for name, obj in main.items():
        out[f"{'a5_span' if name in a5 else 'a6_size'}/{name}"] = obj

    elig = eligible(pubs, settings.primary, settings.eligible_rule)
    pooled = pd.DataFrame(
        [
            {
                "period": _label(settings.primary),
                "start_year": settings.primary[0],
                "end_year": settings.primary[1],
            }
        ]
    )
    pair_periods = pd.concat([periods[["period", "start_year", "end_year"]], pooled])
    for name, df in domain_pairs(occ, elig, pair_periods).items():
        out[f"a5_mixing/{name}"] = df

    summary_rows = []
    sens_converged = {}
    for name, (vp, vocc, window) in sensitivity_inputs(c, occ, pubs, settings).items():
        res = interdisciplinarity(vp, vocc, settings, window)
        sens_converged[name] = bool(res["trend.json"]["main_fit_converged"])
        for fname, obj in res.items():
            out[f"a11_sensitivity/{name}/{fname}"] = obj
        summary_rows += _summary_rows(name, main, res)
    out["a11_sensitivity/s02_large_records_excluded/large_record_check.csv"] = large_record_check(
        pubs, settings
    )
    out["a11_sensitivity/summary.csv"] = pd.DataFrame(summary_rows)

    t = main["trend.json"]
    summary = {
        "cohort_publications": len(c),
        "publication_series": int(c["in_publication_series"].sum()),
        "network_series": int(c["in_network_series"].sum()),
        "occurrences_dedup_in_cohort": len(occ),
        "units_in_cohort": int(occ["unit_id"].nunique()),
        "eligible_primary": len(elig),
        "periods": list(periods["period"]),
        "annual_growth": growth["annual_growth"],
        "structural_zero_strata": t["structural_zero_strata"],
        "main_fit_converged": bool(t["main_fit_converged"]),
        "sensitivity_fits_converged": sens_converged,
        "boot_not_converged_main": t["boot_not_converged"],
        "material_changes": [
            f"{r['sensitivity']}:{r['quantity']}" for r in summary_rows if r.get("material") is True
        ],
        "not_estimable": [
            f"{r['sensitivity']}:{r['quantity']}"
            for r in summary_rows
            if r.get("reason") == "not estimable"
        ],
    }
    return out, summary


# ======================================================================================
# Institution level (build spec section 7, the integrator's part; protocol block
# institution_level, accepted by Uday on 28 Nov 2026): the A6 institutions term, the deferred
# domain sensitivities s05 and s08, and the annual within/between trend (a8 annual_trend).
# Data from network_v2_1 and geofund_v2_1 (institution counts, healthcare unit IDs, registry
# types, a v1 label function) reach this module as plain arguments; it imports neither.
# ======================================================================================

INSTITUTION_STRATA: tuple[str, ...] = ("0-1", "2", "3-4", "5+")
A6_TERM_STRATA = "strata"
# the 13 v1 labels (config/crosswalk_v2_to_v1.yaml crosswalk.v1_labels, in its order)
V1_LABELS: tuple[str, ...] = (
    "Technical_AI_Informatics",
    "Endocrinology_Diabetes",
    "Ophthalmology_Vision",
    "Complications_Cardiometabolic_Nephrology_Neurology",
    "Pediatrics_Maternal_Health",
    "General_Clinical_Medicine",
    "Public_Health_Epidemiology",
    "Nutrition",
    "Nursing_Diabetes_Education",
    "Behavioral_Psychological",
    "Exercise_Lifestyle",
    "Industry_Digital_Health_Device",
    "Other",
)
V1_OTHER = "Other"
V1_SPAN_LABELS: tuple[str, ...] = tuple(x for x in V1_LABELS if x != V1_OTHER)
S08_OBSTETRICS_BRANCH = "V10_obstetrics_womens_health"
S08_OBSTETRICS_LABEL = "Pediatrics_Maternal_Health"
HUB_GROUP = "C"
HUB_GROUP_CODES: tuple[str, ...] = ("V08", "V09", "V10", "V11", "V12")
HUB_CHECKS: tuple[str, ...] = ("V08", "v1_General_Clinical_Medicine")
HUB_MIN_PERIODS = 4
BLOCK_SEED = 20261305
NETWORK_BOOTSTRAP_SEED = 20261303
# the A13 trend tables' fixed index under seed 20261303 (step 13; network_v2_1's weight shares
# take 130), so a table added later never changes another's draws
TREND_TABLE_INDEX = {
    "has_within": 131,
    "has_between": 132,
    "has_both": 133,
    "has_within_cross_domain": 134,
}


def institution_stratum(k: Any) -> Any:
    """Institution strata on k, the distinct identified institutions of a publication: 0-1 (no
    institution identified joins one), 2, 3-4 and 5+. A scalar gives one label; an array or
    Series gives a Series of labels on the same index."""
    scalar = np.isscalar(k)
    s = pd.Series([k] if scalar else k)
    v = pd.to_numeric(s, errors="coerce")
    if v.isna().any() or (v < 0).any() or (v != v.round()).any():
        raise GuardError("An institution count must be a whole number of at least 0.")
    low, two, mid, high = INSTITUTION_STRATA
    labels = np.select([v <= 1, v == 2, v <= 4], [low, two, mid], high)
    out = pd.Series(labels, index=s.index, dtype=object)
    return out.iloc[0] if scalar else out


@dataclass(frozen=True)
class InstitutionLevelSettings:
    """The integrator's values of institution_level: the A6 term, the A5 block reference and hub
    test, s05, s08 and the annual trend. Plain values only (the manifest writes them)."""

    institutions_term: str
    institution_strata: tuple[str, ...]
    a6_seed: int
    a6_n_boot: int
    block_seed: int
    hub_group: str
    hub_codes: tuple[str, ...]
    hub_checks: tuple[str, ...]
    hub_min_periods: int
    s05_target: str
    s08_code: str
    s08_label: str
    s08_patterns: tuple[str, ...]
    s08_exclusions: tuple[str, ...]
    s08_span_labels: tuple[str, ...]
    trend_seed: int
    accepted: bool


def _il_text(value: Any) -> str:
    return " ".join(str(value).split())


def _il_at(block: Mapping[str, Any], path: str) -> Any:
    cur: Any = block
    for part in path.split("."):
        if not isinstance(cur, Mapping) or part not in cur:
            raise GuardError(f"The protocol has no institution_level.{path}.")
        cur = cur[part]
    return cur


def _il_has(block: Mapping[str, Any], path: str, fragment: str) -> None:
    if _il_text(fragment) not in _il_text(_il_at(block, path)):
        raise GuardError(
            f"institution_level.{path} no longer says {fragment!r}; this module implements that."
        )


def institution_level_settings(cfg: Mapping[str, Any]) -> InstitutionLevelSettings:
    """Parse the integrator's items of institution_level (the whole protocol is passed): the A6
    institutions term, the A5 block seed and hub test, s05, s08 (with the obstetrics branch
    written into the protocol before s08 was computed) and the annual trend. Any value this
    module does not implement is refused, as settings_from_protocol does. The old key
    size_adjustment.model.institutions_term stays after_L3; settings_from_protocol still
    refuses anything else there."""
    il = cfg.get("institution_level")
    if not isinstance(il, Mapping):
        raise GuardError("The protocol has no institution_level block.")
    status = _il_text(il.get("status", ""))
    accepted = status == "decided_before_results" and bool(_il_text(il.get("accepted_by", "")))
    acceptance = _il_at(il, "acceptance")
    for key in ("l3_gate", "hub", "s05_code", "s08_crosswalk", "s12_corresponding_author"):
        if key not in acceptance:
            raise GuardError(f"institution_level.acceptance has no {key!r}.")
    if str(cfg["size_adjustment"]["model"]["institutions_term"]) != "after_L3":
        raise GuardError("size_adjustment.model.institutions_term must stay after_L3.")
    a6_seed = int(cfg["uncertainty"]["bootstrap_seed"])
    if a6_seed != 20261210:
        raise GuardError(f"The A6 bootstrap seed is {a6_seed}; 20261210 is decided.")
    strata = tuple(str(s) for s in _il_at(il, "a6_institutions_term.coding.strata"))
    if strata != INSTITUTION_STRATA:
        raise GuardError(f"Only the institution strata {INSTITUTION_STRATA} are built: {strata}.")
    _il_has(il, "a6_institutions_term.count.recommendation", "k, the distinct identified")
    _il_has(il, "a6_institutions_term.model.recommendation", 'unit stratum "2" stays a structural')
    _il_has(
        il,
        "a6_institutions_term.standardize_to.recommendation",
        "joint distribution over unit stratum x institution stratum",
    )
    _il_has(il, "a6_institutions_term.standardize_to.recommendation", "seed 20261210")
    _il_has(il, "a6_institutions_term.units_only.recommendation", "a6_size_units_only/")

    _il_has(il, "a5_within_between.primary_reference.text", "burn-in 20, thinning 5, 1,000")
    block_seed = _il_at(il, "a5_within_between.seed.value")
    if isinstance(block_seed, bool) or not isinstance(block_seed, int) or block_seed != BLOCK_SEED:
        raise GuardError(f"The block reference seed is {block_seed!r}; {BLOCK_SEED} is built.")
    _il_has(
        il, "a5_within_between.windows.recommendation", "the five periods and the pooled 2016-2025"
    )
    _il_has(il, "a5_within_between.institution_map.recommendation", "the A3 node of each unit")
    _il_has(il, "a5_within_between.secondary_reference.text", "seed 20261211")
    hub = "a5_within_between.hub_test.recommendation"
    _il_has(il, hub, "both lie above the null band in the pooled window and in at least four of")
    _il_has(il, hub, "the first rank by observed strength in every period")
    _il_has(il, hub, "a group is run as one label through a code map")
    _il_has(il, "acceptance.hub", "group C (V08-V12)")
    _il_has(il, "acceptance.hub", "V08 alone and v1 General Clinical Medicine are reported")
    if tuple(cfg["groups"][HUB_GROUP]) != HUB_GROUP_CODES:
        raise GuardError(f"Group {HUB_GROUP} is not {HUB_GROUP_CODES} in the protocol's groups.")

    _il_has(
        il,
        "a11_deferred.s05_healthcare_v23.registry_types.recommendation",
        "the record's types include healthcare and do not include education",
    )
    _il_has(il, "acceptance.s05_code", "takes V08")

    s08 = _il_at(il, "a11_deferred.s08_v1_crosswalk")
    _il_has(il, "a11_deferred.s08_v1_crosswalk.registry_branch.recommendation", "applied now")
    _il_has(il, "acceptance.s08_crosswalk", "obstetrics and women's health text branch")
    branch = s08.get("c31_branch_patterns")
    if not isinstance(branch, Mapping):
        raise GuardError(
            "The accepted s08 obstetrics branch has no patterns in the protocol "
            "(a11_deferred.s08_v1_crosswalk.c31_branch_patterns)."
        )
    if not _il_text(branch.get("status", "")).startswith("specified 28 Nov 2026, before results"):
        raise GuardError("The s08 obstetrics branch is not marked specified before results.")
    if branch.get("code") != "V10" or branch.get("v1_label") != S08_OBSTETRICS_LABEL:
        raise GuardError(f"The s08 obstetrics branch must send V10 to {S08_OBSTETRICS_LABEL}.")
    patterns = tuple(str(p) for p in branch.get("patterns") or ())
    exclusions = tuple(str(p) for p in branch.get("exclusions") or ())
    if not patterns:
        raise GuardError("The s08 obstetrics branch lists no pattern.")
    for p in (*patterns, *exclusions):
        try:
            re.compile(p)
        except re.error as e:
            raise GuardError(f"The s08 obstetrics pattern {p!r} does not compile: {e}.") from e
    span = s08.get("v1_span")
    if not isinstance(span, Mapping) or tuple(span.get("labels") or ()) != V1_SPAN_LABELS:
        raise GuardError(f"The s08 span labels must be the v1 labels other than Other: {span!r}.")

    _il_has(il, "a8_uncertainty.annual_trend.recommendation", "within/between")
    trend_seed = int(_il_at(il, "a8_uncertainty.seeds.network_bootstrap"))
    if trend_seed != NETWORK_BOOTSTRAP_SEED:
        raise GuardError(f"The network bootstrap seed is {trend_seed}; 20261303 is built.")
    return InstitutionLevelSettings(
        institutions_term=A6_TERM_STRATA,
        institution_strata=strata,
        a6_seed=a6_seed,
        a6_n_boot=1000,
        block_seed=int(block_seed),
        hub_group=HUB_GROUP,
        hub_codes=HUB_GROUP_CODES,
        hub_checks=HUB_CHECKS,
        hub_min_periods=HUB_MIN_PERIODS,
        s05_target="V08",
        s08_code="V10",
        s08_label=S08_OBSTETRICS_LABEL,
        s08_patterns=patterns,
        s08_exclusions=exclusions,
        s08_span_labels=V1_SPAN_LABELS,
        trend_seed=trend_seed,
        accepted=accepted,
    )


# --------------------------------------------------------------------------------------
# A6 with the institutions term
# --------------------------------------------------------------------------------------


def reference_distribution_joint(elig_pooled: pd.DataFrame) -> pd.Series:
    """Shares of unit stratum x institution stratum among the pooled eligible papers (the
    a6_institutions_term reference), indexed by (stratum, institution_stratum), every pair."""
    if "institution_stratum" not in elig_pooled.columns:
        raise GuardError("The joint reference needs institution strata (publication_table).")
    if elig_pooled["institution_stratum"].isna().any():
        raise GuardError("An eligible paper has no institution count.")
    n = len(elig_pooled)
    if n == 0:
        raise ValueError("No eligible papers for the reference size distribution.")
    vc = elig_pooled.groupby(["size_stratum", "institution_stratum"]).size()
    idx = pd.MultiIndex.from_product(
        [list(STRATA), list(INSTITUTION_STRATA)], names=["stratum", "institution_stratum"]
    )
    return pd.Series([int(vc.get(key, 0)) / n for key in idx], index=idx, name="share")


@dataclass
class _JointFit:
    """One fit of both A6 models with the institutions term on cells (year x unit stratum x
    institution stratum)."""

    std: np.ndarray
    cat_params: dict[str, float]
    lin_params: dict[str, float]
    levels: tuple[tuple[str, ...], ...]
    degenerate_years: tuple[int, ...]
    converged: bool


def _joint_levels(n: np.ndarray, k: np.ndarray) -> dict[str, np.ndarray]:
    """The unit (axis 1) and institution (axis 2) levels: live, with no events (zero), with only
    events (one), or unidentified (its papers all in the other factor's degenerate levels). A
    level with no events (or only events) has no finite estimate: it takes its limit, probability
    0 (or 1), and leaves the fit; the check repeats until no level changes."""
    live_u = n.sum(axis=(0, 2)) > 0
    live_i = n.sum(axis=(0, 1)) > 0
    zero_u = np.zeros_like(live_u)
    one_u = np.zeros_like(live_u)
    zero_i = np.zeros_like(live_i)
    one_i = np.zeros_like(live_i)
    while True:
        cell = live_u[:, None] & live_i[None, :]
        nn, kk = n * cell[None], k * cell[None]
        nu, ku = nn.sum(axis=(0, 2)), kk.sum(axis=(0, 2))
        ni, ki = nn.sum(axis=(0, 1)), kk.sum(axis=(0, 1))
        zu, ou = live_u & (nu > 0) & (ku == 0), live_u & (nu > 0) & (ku == nu)
        zi, oi = live_i & (ni > 0) & (ki == 0), live_i & (ni > 0) & (ki == ni)
        if not (zu.any() or ou.any() or zi.any() or oi.any()):
            break
        zero_u |= zu
        one_u |= ou
        zero_i |= zi
        one_i |= oi
        live_u = live_u & ~(zu | ou)
        live_i = live_i & ~(zi | oi)
    cell = live_u[:, None] & live_i[None, :]
    unid_u = live_u & ((n * cell[None]).sum(axis=(0, 2)) == 0)
    unid_i = live_i & ((n * cell[None]).sum(axis=(0, 1)) == 0)
    return {
        "live_u": live_u & ~unid_u,
        "zero_u": zero_u,
        "one_u": one_u,
        "live_i": live_i & ~unid_i,
        "zero_i": zero_i,
        "one_i": one_i,
    }


def _fit_joint(
    n: np.ndarray, k: np.ndarray, years: list[int], reference: np.ndarray, center: float
) -> _JointFit:
    """n, k: (years, unit strata, institution strata) papers and papers with span >= 3. Fits
    logit ~ C(year) + C(unit stratum) + C(institution stratum) (standardized annual
    probabilities over the joint reference) and logit ~ year + both strata (the trend), with the
    degenerate levels handled as in the units-only fit (_fit_both)."""
    ref_u, ref_i = reference.sum(axis=1), reference.sum(axis=0)
    if np.any((ref_u > 0) & (n.sum(axis=(0, 2)) == 0)) or np.any(
        (ref_i > 0) & (n.sum(axis=(0, 1)) == 0)
    ):
        raise ValueError("A stratum in the reference distribution has no papers in the fit.")
    lv = _joint_levels(n, k)
    live_u, live_i = lv["live_u"], lv["live_i"]
    cell = live_u[:, None] & live_i[None, :]
    nl_y = (n * cell[None]).sum(axis=(1, 2))
    kl_y = (k * cell[None]).sum(axis=(1, 2))
    present_y = n.sum(axis=(1, 2)) > 0
    unident_y = present_y & (nl_y == 0)
    zero_y = (nl_y > 0) & (kl_y == 0)
    one_y = (nl_y > 0) & (kl_y == nl_y)
    live_y = (nl_y > 0) & ~zero_y & ~one_y
    ly, lu, li = np.flatnonzero(live_y), np.flatnonzero(live_u), np.flatnonzero(live_i)
    cat_params: dict[str, float] = {}
    lin_params: dict[str, float] = {}
    converged = True
    eff_y: dict[int, float] = {}
    eff_u: dict[int, float] = {}
    eff_i: dict[int, float] = {}
    b0 = float("nan")

    def design(ui: np.ndarray, ii: np.ndarray) -> np.ndarray:
        xu = (ui[:, None] == lu[None, 1:]).astype(float)
        xi = (ii[:, None] == li[None, 1:]).astype(float)
        return np.hstack([xu, xi])

    if len(ly) and len(lu) and len(li):
        yi, ui, ii = np.nonzero(live_y[:, None, None] & cell[None] & (n > 0))
        xy = (yi[:, None] == ly[None, 1:]).astype(float)
        beta, ok = _fit_cells(np.hstack([xy, design(ui, ii)]), n[yi, ui, ii], k[yi, ui, ii])
        converged &= ok
        b0 = float(beta[0])
        by = beta[1 : len(ly)]
        bu = beta[len(ly) : len(ly) + len(lu) - 1]
        bi = beta[len(ly) + len(lu) - 1 :]
        cat_params["intercept"] = b0
        cat_params |= {f"year[{years[i]}]": float(b) for i, b in zip(ly[1:], by, strict=True)}
        cat_params |= {f"stratum[{STRATA[j]}]": float(b) for j, b in zip(lu[1:], bu, strict=True)}
        cat_params |= {
            f"institutions[{INSTITUTION_STRATA[j]}]": float(b)
            for j, b in zip(li[1:], bi, strict=True)
        }
        eff_y = dict(zip(ly.tolist(), np.r_[0.0, by].tolist(), strict=True))
        eff_u = dict(zip(lu.tolist(), np.r_[0.0, bu].tolist(), strict=True))
        eff_i = dict(zip(li.tolist(), np.r_[0.0, bi].tolist(), strict=True))
    std = np.full(len(years), np.nan)
    n_u, n_i = n.shape[1], n.shape[2]
    for y in np.flatnonzero(present_y):
        p = np.full((n_u, n_i), np.nan)
        for u in range(n_u):
            for i in range(n_i):
                pu = 0.0 if lv["zero_u"][u] else (1.0 if lv["one_u"][u] else None)
                pi = 0.0 if lv["zero_i"][i] else (1.0 if lv["one_i"][i] else None)
                if pu is not None and pi is not None:
                    p[u, i] = pu if pu == pi else np.nan
                elif pu is not None:
                    p[u, i] = pu
                elif pi is not None:
                    p[u, i] = pi
                elif not (live_u[u] and live_i[i]) or unident_y[y]:
                    p[u, i] = np.nan
                elif zero_y[y]:
                    p[u, i] = 0.0
                elif one_y[y]:
                    p[u, i] = 1.0
                else:
                    p[u, i] = _expit(b0 + eff_y[y] + eff_u[u] + eff_i[i])
        mass = reference > 0
        std[y] = float((reference[mass] * p[mass]).sum()) if not np.isnan(p[mass]).any() else np.nan
    yi, ui, ii = np.nonzero((nl_y > 0)[:, None, None] & cell[None] & (n > 0))
    cn, ck = n[yi, ui, ii], k[yi, ui, ii]
    if len(lu) and len(li) and ck.sum() > 0 and (cn - ck).sum() > 0 and len(set(yi.tolist())) >= 2:
        xl = np.asarray(years, dtype=float)[yi] - center
        beta_l, ok_l = _fit_cells(np.hstack([xl[:, None], design(ui, ii)]), cn, ck)
        converged &= ok_l
        lin_params["intercept"] = float(beta_l[0])
        lin_params["year_linear"] = float(beta_l[1])
        bu = beta_l[2 : 1 + len(lu)]
        bi = beta_l[1 + len(lu) :]
        lin_params |= {f"stratum[{STRATA[j]}]": float(b) for j, b in zip(lu[1:], bu, strict=True)}
        lin_params |= {
            f"institutions[{INSTITUTION_STRATA[j]}]": float(b)
            for j, b in zip(li[1:], bi, strict=True)
        }
    levels = tuple(
        tuple(names[j] for j in np.flatnonzero(lv[key]))
        for key, names in (
            ("zero_u", STRATA),
            ("one_u", STRATA),
            ("zero_i", INSTITUTION_STRATA),
            ("one_i", INSTITUTION_STRATA),
        )
    )
    return _JointFit(
        std=std,
        cat_params=cat_params,
        lin_params=lin_params,
        levels=levels,
        degenerate_years=tuple(years[i] for i in np.flatnonzero(present_y & ~live_y)),
        converged=converged,
    )


def fit_size_model_joint(
    elig: pd.DataFrame,
    window: tuple[int, int],
    reference: pd.Series,
    n_boot: int,
    seed: int,
    structural_zero: str = STRATA[0],
) -> dict[str, Any]:
    """A6 with the institutions term (institution_level.a6_institutions_term): span >= 3 on
    categorical year + the unit size strata + the institution strata, fitted on cells (year x
    unit stratum x institution stratum); annual probabilities standardized to the joint pooled
    distribution (reference_distribution_joint), held fixed across the bootstrap over
    publications (n_boot resamples, seed); the linear-year model with both strata is the trend
    test. Unit stratum "2" stays the structural zero. Returns the keys fit_size_model returns."""
    if "institution_stratum" not in elig.columns:
        raise GuardError("The institutions term needs institution strata (publication_table).")
    if elig["institution_stratum"].isna().any():
        raise GuardError("An eligible paper has no institution count.")
    years = _years(window)
    if structural_zero not in STRATA:
        raise GuardError(f"Unknown structural-zero stratum {structural_zero!r}.")
    impossible = elig["size_stratum"].eq(structural_zero) & elig["span_ge_3"].astype(bool)
    if impossible.any():
        raise GuardError(
            f"{int(impossible.sum())} papers in stratum {structural_zero!r} have span >= 3, which "
            "the protocol treats as impossible (a structural zero)."
        )
    idx = pd.MultiIndex.from_product([list(STRATA), list(INSTITUTION_STRATA)])
    ref = pd.Series(reference).reindex(idx).fillna(0.0).to_numpy(float)
    ref = ref.reshape(len(STRATA), len(INSTITUTION_STRATA))
    n_u, n_i = len(STRATA), len(INSTITUTION_STRATA)
    yi = elig["year"].map({y: i for i, y in enumerate(years)}).to_numpy()
    ui = elig["size_stratum"].map({s: j for j, s in enumerate(STRATA)}).to_numpy()
    ii = elig["institution_stratum"].map({s: j for j, s in enumerate(INSTITUTION_STRATA)})
    ii = ii.to_numpy()
    if pd.isna(yi).any() or pd.isna(ui).any() or pd.isna(ii).any():
        raise ValueError("Every eligible paper needs a year in the window and both strata.")
    cell = (yi.astype(int) * n_u + ui.astype(int)) * n_i + ii.astype(int)
    y = elig["span_ge_3"].to_numpy(bool)
    shape = (len(years), n_u, n_i)
    size = int(np.prod(shape))
    center = (years[0] + years[-1]) / 2

    def counts(c: np.ndarray, out: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        n = np.bincount(c, minlength=size).reshape(shape)
        k = np.bincount(c, weights=out, minlength=size).reshape(shape)
        return n, k

    n, k = counts(cell, y.astype(float))
    main = _fit_joint(n, k, years, ref, center)
    rng = np.random.default_rng(seed)
    N = len(cell)
    ref_u, ref_i = ref.sum(axis=1), ref.sum(axis=0)
    boot_std = np.full((n_boot, len(years)), np.nan)
    boot_cat: list[dict[str, float]] = []
    boot_lin: list[dict[str, float]] = []
    not_converged = skipped = changed_levels = 0
    for b in range(n_boot):
        idx_b = rng.integers(0, N, N)
        nb, kb = counts(cell[idx_b], y[idx_b].astype(float))
        lost = (
            np.any((ref_u > 0) & (nb.sum(axis=(0, 2)) == 0))
            or np.any((ref_i > 0) & (nb.sum(axis=(0, 1)) == 0))
            or np.any((n.sum(axis=(1, 2)) > 0) & (nb.sum(axis=(1, 2)) == 0))
        )
        if lost:
            boot_cat.append({})
            boot_lin.append({})
            skipped += 1
            continue
        fb = _fit_joint(nb, kb, years, ref, center)
        same = fb.levels == main.levels and fb.degenerate_years == main.degenerate_years
        changed_levels += int(not same)
        not_converged += int(not fb.converged)
        boot_std[b] = fb.std
        boot_cat.append(fb.cat_params if same else {})
        boot_lin.append(fb.lin_params if same else {})

    def pct(values: list[float]) -> tuple[float, float, int]:
        v = np.asarray([x for x in values if np.isfinite(x)], dtype=float)
        if not len(v):
            return float("nan"), float("nan"), 0
        lo, hi = np.percentile(v, [2.5, 97.5])
        return float(lo), float(hi), len(v)

    coef_rows = []
    for model, params, boots in (
        ("categorical_year", main.cat_params, boot_cat),
        ("linear_year", main.lin_params, boot_lin),
    ):
        for term, est in params.items():
            lo, hi, nv = pct([bd.get(term, float("nan")) for bd in boots])
            coef_rows.append(
                {
                    "model": model,
                    "term": term,
                    "log_odds": est,
                    "odds_ratio": _exp(est),
                    "boot_lo": lo,
                    "boot_hi": hi,
                    "boot_n": nv,
                }
            )
    n_y = n.sum(axis=(1, 2))
    k_y = k.sum(axis=(1, 2))
    std_rows = []
    for i, yr in enumerate(years):
        lo, hi, nv = pct(list(boot_std[:, i]))
        std_rows.append(
            {
                "year": yr,
                "n_eligible": int(n_y[i]),
                "crude_share_span_ge_3": _share(int(k_y[i]), int(n_y[i])),
                "standardized_span_ge_3": float(main.std[i]),
                "boot_lo": lo,
                "boot_hi": hi,
                "boot_n": nv,
            }
        )
    diff = main.std[-1] - main.std[0]
    d_lo, d_hi, d_n = pct(list(boot_std[:, -1] - boot_std[:, 0]))
    slope = main.lin_params.get("year_linear", float("nan"))
    s_lo, s_hi, s_n = pct([bd.get("year_linear", float("nan")) for bd in boot_lin])
    zero_u, one_u, zero_i, one_i = main.levels
    trend = {
        "window": _label(window),
        "n_eligible": int(N),
        "outcome": "span_ge_3",
        "year_linear_log_odds": slope,
        "year_linear_odds_ratio": _exp(slope),
        "year_linear_boot_lo": s_lo,
        "year_linear_boot_hi": s_hi,
        "year_linear_boot_n": s_n,
        "year_center": center,
        "standardized_first_year": float(main.std[0]),
        "standardized_last_year": float(main.std[-1]),
        "standardized_diff_last_minus_first": float(diff),
        "standardized_diff_boot_lo": d_lo,
        "standardized_diff_boot_hi": d_hi,
        "standardized_diff_boot_n": d_n,
        "reference_distribution": {
            s: {t: float(ref[a, b]) for b, t in enumerate(INSTITUTION_STRATA)}
            for a, s in enumerate(STRATA)
        },
        "structural_zero_strata": list(zero_u),
        "structural_one_strata": list(one_u),
        "structural_zero_institution_strata": list(zero_i),
        "structural_one_institution_strata": list(one_i),
        "degenerate_years": list(main.degenerate_years),
        "main_fit_converged": bool(main.converged),
        "n_boot": n_boot,
        "seed": seed,
        "boot_not_converged": not_converged,
        "boot_skipped_missing_level": skipped,
        "boot_level_pattern_changed": changed_levels,
        "structural_zero_stratum_protocol": structural_zero,
        "institutions_term": (
            "strata: k, the distinct identified institutions (A3 nodes), as 0-1, 2, 3-4, 5+ "
            "(institution_level.a6_institutions_term); reference: the joint pooled distribution "
            "of unit stratum x institution stratum"
        ),
    }
    return {
        "coefs": pd.DataFrame(coef_rows),
        "standardized": pd.DataFrame(std_rows),
        "trend": trend,
    }


def institution_strata_shares(
    elig: pd.DataFrame, window: tuple[int, int], boot: Boot
) -> pd.DataFrame:
    """Span shares within each institution stratum, by year and pooled (Wilson and bootstrap)."""
    rows = []
    spans = [(str(y), (y, y)) for y in _years(window)] + [(_label(window), window)]
    for label, (lo, hi) in spans:
        gy = elig.loc[elig["year"].between(lo, hi)]
        for s in INSTITUTION_STRATA:
            g = gy.loc[gy["institution_stratum"] == s]
            rows.append(
                {
                    "year": label,
                    "institution_stratum": s,
                    "n_eligible": len(g),
                    **_with_wilson(int(g["span_ge_2"].sum()), len(g), "span_ge_2", boot),
                    **_with_wilson(int(g["span_ge_3"].sum()), len(g), "span_ge_3", boot),
                }
            )
    return pd.DataFrame(rows)


def a6_with_institutions(
    pubs: pd.DataFrame, settings: Settings, window: tuple[int, int]
) -> dict[str, Any]:
    """The A6 result with the institutions term (a6_size/): the model's coefficients, the
    standardized annual series, the trend, the joint reference and the span shares by
    institution stratum. pubs: publication_table with n_institutions."""
    if "institution_stratum" not in pubs.columns:
        raise GuardError("The A6 institutions term needs publication_table(n_institutions=...).")
    boot = _boot(settings)
    elig = eligible(pubs, window, settings.eligible_rule)
    pooled = eligible(pubs, settings.primary, settings.eligible_rule)
    ref = reference_distribution_joint(pooled)
    model = fit_size_model(
        elig,
        window,
        ref,
        settings.n_boot,
        settings.seed,
        structural_zero=settings.structural_zero_stratum,
        institutions_term=A6_TERM_STRATA,
    )
    counts = pooled.groupby(["size_stratum", "institution_stratum"]).size()
    return {
        "reference_size_distribution.csv": pd.DataFrame(
            {
                "stratum": [u for u, _ in ref.index],
                "institution_stratum": [i for _, i in ref.index],
                "n": [int(counts.get(key, 0)) for key in ref.index],
                "share": ref.to_numpy(),
                "basis": f"pooled {_label(settings.primary)} eligible papers (joint)",
            }
        ),
        "logit_coefs.csv": model["coefs"],
        "standardized_by_year.csv": model["standardized"],
        "trend.json": model["trend"],
        "institution_strata_share_by_year.csv": institution_strata_shares(elig, window, boot),
    }


# --------------------------------------------------------------------------------------
# s05 and s08, the deferred domain sensitivities
# --------------------------------------------------------------------------------------


def s05_codes(
    codes: pd.Series, healthcare_unit_ids: Iterable[str], target: str = "V08"
) -> pd.Series:
    """s05: a copy of the codes with V23 replaced by target for the units at a healthcare
    organization (ROR types healthcare and not education, geofund_v2_1.unit_types). Local-ID and
    unidentified units are never in that list, so their V23 units stay V23."""
    if target not in DOMAINS:
        raise GuardError(f"The s05 target {target!r} is not a V01-V22 domain.")
    ids = {str(u) for u in healthcare_unit_ids}
    index = codes.index.astype(str)
    unknown = sorted(ids - set(index))
    if unknown:
        raise GuardError(f"{len(unknown)} healthcare units have no code, e.g. {unknown[:5]}.")
    out = codes.copy()
    hit = index.isin(ids) & out.astype(str).eq(UNIT_NOT_SPECIFIED).to_numpy()
    out[hit] = target
    return out


def fold_text(text: Any) -> str:
    """Unicode folded to ASCII, casefolded, spacing collapsed: the form the crosswalk's text
    branches read (scripts/revision/l7a_anchor.fold)."""
    t = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", t.casefold()).strip()


def v1_unit_labels(
    codes: pd.Series,
    unit_text: pd.Series,
    registry_types: Mapping[str, frozenset[str]],
    collapse: Any,
    isettings: InstitutionLevelSettings,
) -> pd.DataFrame:
    """s08: each unit's v1 label. collapse(code, text, registry_types) -> (label, branch) is the
    signed-off crosswalk with its registry branch applied (l7a_anchor.Crosswalk.collapse, built by
    the driver with registry_applied=True). The obstetrics and women's health branch (acceptance
    .s08_crosswalk; patterns in a11_deferred.s08_v1_crosswalk.c31_branch_patterns) then sends a
    V10 unit the crosswalk's table sent to General_Clinical_Medicine to Pediatrics_Maternal_Health
    when its folded text matches a pattern and no exclusion; the dentistry branch is untouched.
    registry_types: unit_id -> the record's ROR types (empty for local and unidentified units)."""
    patterns = [re.compile(p) for p in isettings.s08_patterns]
    exclusions = [re.compile(p) for p in isettings.s08_exclusions]
    text = pd.Series(unit_text)
    text.index = text.index.astype(str)
    rows = []
    for unit, code in zip(codes.index.astype(str), codes.astype(str), strict=True):
        if unit not in text.index:
            raise GuardError(f"Unit {unit} has no text for the s08 text branches.")
        t = text[unit]
        types = frozenset(registry_types.get(unit, frozenset()))
        label, branch = collapse(code, t, types)
        if code == isettings.s08_code and branch == "table":
            f = fold_text(t)
            if any(p.search(f) for p in patterns) and not any(x.search(f) for x in exclusions):
                label, branch = isettings.s08_label, S08_OBSTETRICS_BRANCH
        if label not in (*V1_LABELS, *PROCEDURAL):
            raise GuardError(f"The crosswalk gave unit {unit} the label {label!r}.")
        rows.append({"unit_id": unit, "code": code, "v1_label": str(label), "branch": branch})
    return pd.DataFrame(rows)


def deferred_domain_sensitivities(
    cohort: pd.DataFrame,
    occurrences: pd.DataFrame,
    codes: pd.Series,
    settings: Settings,
    isettings: InstitutionLevelSettings,
    healthcare_unit_ids: Iterable[str],
    v1_labels: pd.DataFrame,
    main: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """s05 and s08 (a11_deferred): A5 span, A6 (units only, as the other domain sensitivities)
    and the summary rows against the main units-only result. s05 recodes V23 at healthcare
    organizations to the target code; s08 counts span on the v1 labels other than Other
    (v1_unit_labels). main: the main result's trend.json and span_by_year.csv when the caller
    has them (run_all's a6_size/ and a5_span/), else computed here. Returns the outputs
    (a11_sensitivity/<name>/...) and the summary rows."""
    c = prepare_cohort(cohort, settings.max_year)
    occ = occurrence_table(occurrences, codes, c)
    if main is None:
        main = interdisciplinarity(publication_table(c, occ), occ, settings, settings.primary)
    out: dict[str, Any] = {}
    rows: list[dict[str, Any]] = []
    codes5 = s05_codes(codes, healthcare_unit_ids, isettings.s05_target)
    occ5 = occurrence_table(occurrences, codes5, c)
    pubs5 = publication_table(c, occ5)
    res5 = interdisciplinarity(pubs5, occ5, settings, settings.primary)
    name5 = "s05_healthcare_v23"
    for fname, obj in res5.items():
        out[f"a11_sensitivity/{name5}/{fname}"] = obj
    recoded = codes.astype(str).ne(codes5.astype(str))
    out[f"a11_sensitivity/{name5}/recoded_units.csv"] = pd.DataFrame(
        {
            "from_code": [UNIT_NOT_SPECIFIED],
            "to_code": [isettings.s05_target],
            "n_units": [int(recoded.sum())],
            "n_v23_units": [int(codes.astype(str).eq(UNIT_NOT_SPECIFIED).sum())],
        }
    )
    rows += _summary_rows(name5, main, res5)
    lab = v1_labels.set_index("unit_id")["v1_label"]
    pubs8 = publication_table(c, occ, unit_labels=lab, label_domains=isettings.s08_span_labels)
    res8 = interdisciplinarity(pubs8, occ, settings, settings.primary)
    name8 = "s08_v1_crosswalk"
    for fname, obj in res8.items():
        out[f"a11_sensitivity/{name8}/{fname}"] = obj
    used = v1_labels.loc[v1_labels["unit_id"].isin(set(occ["unit_id"]))]
    out[f"a11_sensitivity/{name8}/branch_counts.csv"] = (
        used.groupby(["code", "branch", "v1_label"]).size().rename("n_units").reset_index()
    )
    rows += _summary_rows(name8, main, res8)
    return out, rows


# --------------------------------------------------------------------------------------
# The annual within/between trend (a8_uncertainty.annual_trend)
# --------------------------------------------------------------------------------------


def annual_share_trend(
    k: pd.Series,
    n: pd.Series,
    window: tuple[int, int],
    key: Sequence[int],
    n_boot: int,
) -> dict[str, Any]:
    """Logistic regression of a publication indicator on a linear year term over the window
    (sklearn, no penalty, on year cells): the odds ratio per year with a percentile bootstrap 95%
    interval over publications (the cells resampled as a multinomial of the publications, from
    default_rng(key)). k, n: year -> publications with the indicator, publications."""
    years = _years(window)
    kk = k.reindex(years).fillna(0).to_numpy(dtype=np.int64)
    nn = n.reindex(years).fillna(0).to_numpy(dtype=np.int64)
    x = np.asarray(years, dtype=float) - float(np.mean(years))
    out: dict[str, Any] = {
        "window": _label(window),
        "model": "logit(indicator) ~ linear year; sklearn LogisticRegression, no penalty, cells",
        "n_publications": int(nn.sum()),
        "n_with_indicator": int(kk.sum()),
        "ci_method": f"percentile bootstrap over publications, {int(n_boot)} resamples",
        "n_boot": int(n_boot),
        "seed_key": [int(v) for v in key],
    }

    def estimable(nv: np.ndarray, kv: np.ndarray) -> bool:
        return bool((nv > 0).sum() >= 2 and 0 < kv.sum() < nv.sum())

    def slope_of(nv: np.ndarray, kv: np.ndarray) -> tuple[float, bool]:
        keep = nv > 0
        beta, ok = _fit_cells(x[keep][:, None], nv[keep], kv[keep])
        return float(beta[1]), ok

    nan = float("nan")
    if not estimable(nn, kk):
        return out | {
            "estimable": False,
            "log_odds_slope": nan,
            "odds_ratio_per_year": nan,
            "ci_low": nan,
            "ci_high": nan,
            "log_ci_low": nan,
            "log_ci_high": nan,
            "converged": False,
            "n_boot_not_estimable": int(n_boot),
        }
    slope, ok = slope_of(nn, kk)
    rng = np.random.default_rng([int(v) for v in key])
    total = int(nn.sum())
    cells = np.r_[kk, nn - kk] / total
    draws = rng.multinomial(total, cells, size=int(n_boot))
    slopes = np.full(int(n_boot), np.nan)
    converged = ok
    for i, d in enumerate(draws):
        kb, nb = d[: len(years)], d[: len(years)] + d[len(years) :]
        if estimable(nb, kb):
            slopes[i], ok_b = slope_of(nb, kb)
            converged &= ok_b
    finite = slopes[np.isfinite(slopes)]
    lo, hi = np.percentile(finite, [2.5, 97.5]) if len(finite) else (nan, nan)
    return out | {
        "estimable": True,
        "log_odds_slope": slope,
        "odds_ratio_per_year": float(np.exp(slope)),
        "ci_low": float(np.exp(lo)),
        "ci_high": float(np.exp(hi)),
        "log_ci_low": float(lo),
        "log_ci_high": float(hi),
        "converged": bool(converged),
        "n_boot_not_estimable": int(n_boot - len(finite)),
    }


def within_between_trends(
    upt: pd.DataFrame, window: tuple[int, int], seed: int, n_boot: int
) -> dict[str, Any]:
    """a8 annual_trend for A13: the annual shares of eligible publications with a within pair,
    a between pair, both, and a within pair of two different codes (when the pair table has
    codes), each with its own stream [seed, first, last, TREND_TABLE_INDEX]. upt: the unit pair
    table (network_v2_1.unit_pair_table) of the main node map."""
    sub = upt.loc[upt["year"].between(*window)]
    n = sub.groupby("year").size()
    out: dict[str, Any] = {"measure": "share of eligible publications with each kind of pair"}
    for col, index in TREND_TABLE_INDEX.items():
        if col not in sub.columns:
            continue
        k = sub.groupby("year")[col].sum()
        key = [int(seed), int(window[0]), int(window[1]), index]
        out[col] = annual_share_trend(k, n, window, key, n_boot)
    return out
