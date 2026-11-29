"""D8: the permutation references for domain mixing (plan A5).

The specification is config/analysis_v2_1.yaml, domain_mixing.permutation: D8 decided on 27 Nov 2026
before any mixing result, changed the same day by deviation D8-1 (13:15 CST), also before any
paper-level result. Two references are built, each a null distribution of the descriptive pair
counts (pair_counts_by_window.csv) per window:

- The PRIMARY reference, paper level (paper_level_reference): the binary publication x domain
  matrix of each window, randomized by the curveball algorithm (Strona et al. 2014) with every
  row sum (each publication's span) and every column sum (each domain's number of publications)
  fixed. It asks whether two domains share publications more or less often than the
  publications' spans and the domains' prevalences imply.
- The SECONDARY reference, unit level (unit_level_reference, decided first at 11:25 CST): the
  domain labels shuffled among the unit occurrences of the eligible papers. The adversarial review
  of 27 Nov 2026 showed that it spreads units of one domain, which cluster on papers (27.5% of
  within-paper unit pairs share a domain, 7.0% after a shuffle), so its O/E measures that
  clustering, not attraction between domains; it is reported beside the primary one.
- The within/between-institutions reference (institution_block_reference), built now and run in
  the final stage after L3: the same curveball on rows that are institution blocks, with its own
  seed 20261305 (block_spec_from_settings; institution_level.a5_within_between.seed, decided 28 Nov
  2026), so it never draws the paper-level chain's stream.
- The hub test of the institution level (hub_test_rows): a code, or a group of codes run as one
  label through a code map (merged_vocab: group C, V08-V12; v1 General Clinical Medicine through
  the crosswalk's code table, v1_group_codes), under the paper-level reference (kind all) and the
  block reference (kinds within and between, with partner papers per kind).
- run_pool runs one window per task in a spawn process pool; results do not depend on workers.

analysis_v2_1.settings_from_protocol reads and checks the settings; paper_spec_from_settings and
unit_spec_from_settings refuse anything but status decided with the paper-level reference primary.

Definitions shared by the references (each tested in tests/test_mixing_v2_1.py from the fault it
guards against):

- A slot is a unit occurrence on an eligible paper whose code is one of V01-V22. Occurrences are
  de-duplicated on (pmid, unit_id) first, as the analysis does, so a unit printed twice on one
  paper is one slot. V23, UNRESOLVED and UNCLASSIFIED occurrences are not slots and never become a
  domain.
- A stratum is a window: each count-balanced period and the pooled 2016-2025 window are randomized
  separately. The pooled window is one stratum (analysis_v2_1.PERMUTATION_POOLED_WINDOW,
  'one_stratum'): its rows (paper level) or labels (unit level) move across the periods.
- A paper holds the pair {a, b}, a != b, when it has a slot labeled a and a slot labeled b. It
  counts once per pair however many slots carry the two labels, and two slots with one label make
  no pair. This is analysis_v2_1.domain_pairs's n_papers_pair, so the observed counts of every
  reference are the descriptive ones.
- Random numbers: each window has its own numpy Generator, seeded by the key rng_key gives,
  [seed, the window's first year, its last year] (the seed of the reference's block), so a
  window's draws do not depend on which other windows are run or on any batch size.
  strata_by_window.csv records the key from the same function.
- Per pair: observed, expected (the arithmetic mean over the samples), O/E (undefined when the
  expectation is 0), the 2.5th and 97.5th percentiles of the sampled counts (numpy's linear
  interpolation) and the same band divided by the expectation, a two-sided p,
  min(1, 2 min(P(T >= t), P(T <= t))) with each tail (1 + count) / (n + 1), so it is never below
  2 / (n + 1) (about 0.002 with 1,000 samples), and whether the count equals its observed value in
  every sample (constant: its p of 1 carries no information). No multiplicity adjustment is made:
  the protocol does not specify one.
- The hub test: per domain, its partner statistics against the same samples: the papers on which
  it has at least one partner, its strength (the sum of its pair counts), its number of partners,
  its effective number of partners (the inverse Simpson index of its pair counts) and the largest
  share of its pairings taken by one partner, with the share of samples in which it ranks first.
  Ranks follow the claim's direction (rank_direction): the largest value first, except the largest
  partner's share, where the smallest (the most balanced profile) is first. A statistic that
  equals its observed value in every sample is flagged constant; under the paper-level reference
  each domain's papers (papers_with_domain, a column sum) always is.

The paper-level reference (curveball):

- Rows: the eligible papers of the window (network series, at least two distinct units) with at
  least one slot; columns: the vocabulary (V01-V22); a cell is 1 when any slot of the paper carries
  the label. A row is an integer bitmask (bit d for vocab[d]; at most MAX_LABELS labels). Rows with
  span 1 are kept: they hold margins and can trade.
- A trade picks two distinct rows A and B uniformly at random (an ordered pair). A-only and B-only
  are the labels each has that the other lacks; they are pooled, and A receives a uniformly random
  subset of the pool as large as its A-only set, B the rest. The labels A and B share stay. Row
  and column sums are kept exactly. When either set is empty the trade changes nothing (it is still
  counted as a trade).
- The chain starts from the observed matrix; burn_in_trades_per_row x n_rows trades are made
  before the first sample and thin_trades_per_row x n_rows trades between consecutive samples
  ("before the first sample" and "between samples", as the protocol says), so N samples take
  (burn_in + thin x (N - 1)) x n_rows trades. A window with fewer than two rows has no trade: each
  of its samples is the observed matrix.
- Random numbers, drawn in bulk from the window's Generator for each run of trades (the burn-in,
  then each thinning interval), in this order: the first rows (integers in [0, n_rows)), the second
  rows (integers in [0, n_rows - 1), each raised by one when it is at least the first, which makes
  the pair uniform over ordered pairs of distinct rows), and the subset indices (integers in
  [0, 2**62)). A trade gives A the subset at its index modulo the number of subsets of the pool,
  in itertools.combinations order over the pool's bits in ascending order: uniform up to a modulo
  bias below 2**-42 (at most comb(22, 11) subsets). Tables of subsets are cached per chain (the
  cache never changes a result).
- Statistics per sample: the pair counts from the sample's boolean matrix (M.T @ M), each label's
  papers with a partner and its papers (constant), and the summed span (constant: a check).
- Mixing check (reported, not a gate): for pairs expected on at least MIXING_CHECK_MIN_EXPECTED
  publications, the expectation from the first floor(N / 2) samples and from the remaining ones,
  and their difference relative to the expectation over all N; the largest per window is in
  strata_by_window.csv.
- Diagnostics beside the unit-level ones: the mean span and the papers spanning 2+ domains,
  observed and expected (equal by construction; computed from the samples as a check), and the
  share of within-paper slot pairs with one label, observed only. The paper-level reference
  randomizes the domain cells of each paper, never its units: a paper's units of one domain form
  one cell, which the reference relabels as a whole, so the share is unchanged in every sample.
  Being a convention, not a quantity drawn from the samples, its expected column is left empty
  (NaN), so every filled expected column of strata_by_window.csv is computed from the samples;
  column same_label_share_under_reference states the convention.

The unit-level reference (secondary):

- Each sample is one uniform shuffle of the stratum's slot labels (Generator.permutation), so every
  paper keeps its number of slots and every domain its number of slots in the window. An eligible
  paper with one slot (or none) cannot hold a pair, but its slot is shuffled with the others.
- With an institution map (unit occurrence -> institution id), a paper holds a within pair {a, b}
  when one of its institutions has slots labeled a and b, and a between pair when a slot labeled
  a and a slot labeled b sit at two different institutions. Slots without an institution enter
  neither kind; each slot keeps its institution, only the labels move.
- Diagnostics: the shuffle moves single occurrences, so it also changes how many papers carry each
  domain and how many distinct domains each paper spans. hub_by_window.csv adds each domain's
  papers (papers_with_domain, role 'diagnostic') and, for the count statistics, their O/E divided
  by the domain's papers O/E (oe_relative_to_papers); strata_by_window.csv adds the mean span, the
  papers spanning two or more domains and the share of within-paper slot pairs with one domain,
  observed and expected.

The within/between-institutions reference (built now, run after L3):

- Rows are institution blocks: the distinct labels of one institution's slots on one eligible
  publication (slots without an institution are in no block and are counted). The same curveball
  (the paper-level settings and the window's key) keeps each block's span and each label's number
  of blocks; blocks stay on their publication. A publication holds a within pair {a, b} when one
  of its blocks has both, a between (across-institution) pair when a is in one block and b in
  another; counted once per publication and kind, as the unit-level within and between pairs.
"""

from __future__ import annotations

import json
import math
import multiprocessing
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from itertools import combinations
from typing import Any

import numpy as np
import pandas as pd

from ai_diabetology.analysis_v2_1 import (
    DOMAINS,
    PERMUTATION_POOLED_WINDOW,
    PERMUTATION_PRIMARY,
    PERMUTATION_STRATIFY_BY,
    PERMUTATION_UNIT,
    UNIT_LEVEL_ROLE,
    GuardError,
    Settings,
)

PAPER_LEVEL = "paper_level"
UNIT_LEVEL = "unit_level"
INSTITUTION_BLOCKS = "institution_blocks"
ROLES = {PAPER_LEVEL: "primary", UNIT_LEVEL: UNIT_LEVEL_ROLE}
KINDS_PAPER = ("all",)
KINDS_INSTITUTIONS = ("all", "within", "between")
KINDS_BLOCKS = ("within", "between")
HUB_STATISTICS = (
    "partner_papers",
    "strength",
    "n_partners",
    "effective_partners",
    "max_partner_share",
)
# diagnostics reported beside the hub statistics (kind 'all' only), not part of the decided test
HUB_DIAGNOSTICS = ("papers_with_domain",)
# the submitted claim's direction: "the most balanced profile" is the smallest largest share
SMALLEST_FIRST = ("max_partner_share",)
# count statistics whose O/E is also given divided by the domain's papers O/E
RELATIVE_TO_PAPERS = ("partner_papers", "strength")
PAIR_FILE = "pair_oe_by_window.csv"
HUB_FILE = "hub_by_window.csv"
STRATA_FILE = "strata_by_window.csv"
MIXING_FILE = "mixing_check_by_window.csv"
# the protocol's mixing check: pairs expected on at least 10 publications
MIXING_CHECK_MIN_EXPECTED = 10.0
# a row is an integer bitmask of at most 22 labels (V01-V22, or fewer groups): every pool then has
# at most comb(22, 11) < 2**20 subsets, which keeps the modulo bias below 2**-42 (and the subset
# cache key's 6 bits for the pool size ample)
MAX_LABELS = 22
# k-subsets of a pool are tabulated up to this many; beyond, each is unranked when drawn (the
# fastest choice measured on the audited rows and on synthetic ones; it never changes a result)
SUBSET_TABLE_MAX = 16
# tables kept per chain before the cache is emptied (it never changes a result)
SUBSET_CACHE_MAX = 500_000
# the subset index drawn per trade is uniform on [0, SUBSET_INDEX_BOUND)
SUBSET_INDEX_BOUND = 2**62
RNG = (
    "numpy default_rng(rng_key) with rng_key = [seed, window start year, window end year]; one "
    "Generator.permutation of the window's slot labels per permutation"
)
CURVEBALL_RNG = (
    "numpy default_rng(rng_key) with rng_key = [seed, window start year, window end year], one "
    "chain per window from the observed matrix; for each run of trades (the burn-in, then each "
    "thinning interval) three arrays drawn in bulk in this order: the first rows (integers in "
    "[0, n_rows)), the second rows (integers in [0, n_rows - 1), raised by one when at least the "
    "first: uniform over ordered pairs of distinct rows) and the subset indices (integers in "
    "[0, 2**62)); the first row receives the subset of the pooled unshared domains at that index "
    "modulo the number of subsets, in itertools.combinations order over the pool's bits in "
    "ascending order (modulo bias below 2**-42), the second row the rest"
)
# The details the protocol leaves open, as built (recorded in the preview manifest)
PAPER_LEVEL_CHOICES = (
    "rows: two distinct rows drawn uniformly at random as an ordered pair (first, second); the "
    "first receives the random subset, the second the rest (the trade is symmetric in the two)",
    "chain length: the burn-in (burn_in_trades_per_row x n_rows trades) ends at the first sample "
    "and thin_trades_per_row x n_rows trades separate consecutive samples, as the protocol's "
    "'before the first sample' and 'between samples' say: N samples take "
    "(burn_in + thin x (N - 1)) x n_rows trades",
    "every drawn pair counts as a trade, including pairs whose unshared sets leave nothing to "
    "trade (one row's domains a subset of the other's); n_trades_with_a_swap counts the others",
    "random numbers drawn in bulk per run of trades (the burn-in, then each thinning interval) "
    "from the window's Generator, in a fixed order (first rows, second rows, subset indices); "
    "the subset is the index modulo the number of subsets (bias below 2**-42)",
    "rows with span 1 are kept (they hold margins and trade); a window with fewer than two rows "
    "makes no trade and each sample is the observed matrix",
    "mixing check: pairs with an expectation over all samples of at least 10 publications; halves "
    "are the first floor(N / 2) samples and the rest; the relative difference is |first-half "
    "mean - second-half mean| / the mean over all samples",
    "same-label share of within-paper slot pairs: the reference relabels a paper's domain cells, "
    "never its units, so the share is unchanged by construction; being a convention and not "
    "computed from the samples, its expected column is left empty (NaN)",
    "constant: a pair count or hub statistic equal to its observed value in every sample is "
    "flagged (each domain's papers, the column sums, always; its oe_relative_to_papers then "
    "equals its O/E)",
    "within/between-institutions reference (after L3): the same curveball settings and window "
    "key as the paper-level reference with a seed of its own, 20261305 "
    "(institution_level.a5_within_between.seed, decided 28 Nov 2026; block_spec_from_settings); "
    "slots without an institution are in no block",
)
SAME_LABEL_UNDER_PAPER_LEVEL = (
    "unchanged by construction: the reference relabels a paper's domain cells (its units of one "
    "domain are one cell) and never moves units, so every sample has the observed share; the "
    "expected column is left empty because it is a convention, not computed from the samples"
)


# --------------------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PermutationSpec:
    """The unit-level (secondary) reference's settings."""

    n_permutations: int
    seed: int
    stratify_by: str
    unit: str
    pooled_window: str = PERMUTATION_POOLED_WINDOW


@dataclass(frozen=True)
class CurveballSpec:
    """The paper-level (primary) reference's settings; the within/between-institutions reference
    uses the same."""

    n_permutations: int
    seed: int
    burn_in_trades_per_row: int
    thin_trades_per_row: int
    stratify_by: str = PERMUTATION_STRATIFY_BY
    pooled_window: str = PERMUTATION_POOLED_WINDOW


def _positive(value: Any, what: str, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int | np.integer) or value < minimum:
        raise GuardError(f"{what} must be an integer >= {minimum}: {value!r}.")
    return int(value)


def _check_spec(spec: PermutationSpec) -> None:
    if spec.stratify_by != PERMUTATION_STRATIFY_BY:
        raise GuardError(f"Only stratification by {PERMUTATION_STRATIFY_BY!r} is built.")
    if spec.pooled_window != PERMUTATION_POOLED_WINDOW:
        raise GuardError(f"Only the pooled window as {PERMUTATION_POOLED_WINDOW!r} is built.")
    if isinstance(spec.n_permutations, bool) or int(spec.n_permutations) < 1:
        raise GuardError(f"n_permutations must be >= 1: {spec.n_permutations!r}.")


def _check_curveball_spec(spec: CurveballSpec) -> None:
    if spec.stratify_by != PERMUTATION_STRATIFY_BY:
        raise GuardError(f"Only stratification by {PERMUTATION_STRATIFY_BY!r} is built.")
    if spec.pooled_window != PERMUTATION_POOLED_WINDOW:
        raise GuardError(f"Only the pooled window as {PERMUTATION_POOLED_WINDOW!r} is built.")
    _positive(spec.n_permutations, "n_permutations")
    _positive(spec.burn_in_trades_per_row, "burn_in_trades_per_row")
    _positive(spec.thin_trades_per_row, "thin_trades_per_row")
    _positive(spec.seed, "seed", 0)


def _require_decided(settings: Settings) -> None:
    if settings.permutation_status != "decided":
        raise GuardError(
            f"The permutation is {settings.permutation_status!r} in the protocol; it runs only "
            "when D8 is decided."
        )
    if settings.permutation_primary != PERMUTATION_PRIMARY:
        raise GuardError(
            f"The protocol's primary reference is {settings.permutation_primary!r}; only "
            f"{PERMUTATION_PRIMARY!r} (deviation D8-1) is built as the main test."
        )


def _override(n_permutations: int | None) -> int | None:
    if n_permutations is None:
        return None
    return _positive(n_permutations, "n_permutations")


def paper_spec_from_settings(
    settings: Settings, n_permutations: int | None = None
) -> CurveballSpec:
    """The paper-level reference's settings from the parsed protocol; refused unless D8 is decided
    with the paper-level reference primary. n_permutations overrides the protocol's number (a dry
    run with fewer); it must be >= 1."""
    _require_decided(settings)
    if settings.paper_level_n_permutations is None or settings.paper_level_seed is None:
        raise GuardError("The decided paper-level reference has no number of samples or seed.")
    spec = CurveballSpec(
        n_permutations=int(settings.paper_level_n_permutations),
        seed=int(settings.paper_level_seed),
        burn_in_trades_per_row=_positive(
            settings.paper_level_burn_in_trades_per_row, "burn_in_trades_per_row"
        ),
        thin_trades_per_row=_positive(
            settings.paper_level_thin_trades_per_row, "thin_trades_per_row"
        ),
        stratify_by=str(settings.paper_level_stratify_by),
        pooled_window=str(settings.paper_level_pooled_window),
    )
    _check_curveball_spec(spec)
    n = _override(n_permutations)
    return spec if n is None else replace(spec, n_permutations=n)


def unit_spec_from_settings(
    settings: Settings, n_permutations: int | None = None
) -> PermutationSpec:
    """The unit-level (secondary) reference's settings from the parsed protocol; refused unless D8
    is decided with the paper-level reference primary and the unit-level one secondary.
    n_permutations overrides the protocol's number (a dry run with fewer); it must be >= 1."""
    _require_decided(settings)
    if settings.unit_level_role != UNIT_LEVEL_ROLE:
        raise GuardError(
            f"The unit-level reference's role is {settings.unit_level_role!r}; only "
            f"{UNIT_LEVEL_ROLE!r} is built."
        )
    if settings.unit_level_stratify_by != PERMUTATION_STRATIFY_BY:
        raise GuardError(f"Only stratification by {PERMUTATION_STRATIFY_BY!r} is built.")
    if settings.unit_level_n_permutations is None or settings.unit_level_unit != PERMUTATION_UNIT:
        raise GuardError("The decided unit-level reference has no number of permutations or unit.")
    if settings.unit_level_pooled_window != PERMUTATION_POOLED_WINDOW:
        raise GuardError(
            f"The decided unit-level pooled window is {settings.unit_level_pooled_window!r}; "
            f"only {PERMUTATION_POOLED_WINDOW!r} is built."
        )
    spec = PermutationSpec(
        n_permutations=int(settings.unit_level_n_permutations),
        seed=int(settings.unit_level_seed),
        stratify_by=settings.unit_level_stratify_by,
        unit=settings.unit_level_unit,
        pooled_window=settings.unit_level_pooled_window,
    )
    n = _override(n_permutations)
    return spec if n is None else replace(spec, n_permutations=n)


# --------------------------------------------------------------------------------------
# Slots and strata
# --------------------------------------------------------------------------------------


def _institution_map(institutions: pd.DataFrame) -> tuple[list[str], pd.DataFrame]:
    """The map's join keys ([pmid,] unit_id) and the map with one institution_id (text, or NA for
    none) per key. Refused: a key listed with two different institutions, a key with no pmid or
    unit_id, and an institution id that is not text (ROR ids and local ids are text; the same id
    read once as '5' and once as 5.0 would become two institutions)."""
    if "unit_id" not in institutions.columns or "institution_id" not in institutions.columns:
        raise GuardError("The institution map needs the columns unit_id and institution_id.")
    keys = ["pmid", "unit_id"] if "pmid" in institutions.columns else ["unit_id"]
    m = institutions[[*keys, "institution_id"]].copy()
    if m[keys].isna().any().any():
        raise GuardError(f"The institution map has rows with no {' or '.join(keys)}.")
    ids = m["institution_id"]
    not_text = sorted({repr(v) for v in ids[ids.notna()] if not isinstance(v, str)})
    if not_text:
        raise GuardError(
            f"Institution ids must be text (ROR ids or local ids); the map has {not_text[:5]}."
        )
    if "pmid" in keys:
        pmid = pd.to_numeric(m["pmid"], errors="coerce")
        if pmid.isna().any() or (pmid != pmid.round()).any():
            raise GuardError("The institution map has a pmid that is not an integer.")
        m["pmid"] = pmid.astype("int64")
    m["unit_id"] = m["unit_id"].astype(str)
    inst = m["institution_id"].astype("string").str.strip()
    m["institution_id"] = inst.where(inst.ne(""), pd.NA)
    m = m.drop_duplicates()
    if m.duplicated(keys).any():
        raise GuardError(
            "The institution map gives a unit occurrence more than one institution; the "
            "within/between split needs one institution per unit occurrence."
        )
    return keys, m


def slot_table(
    occ: pd.DataFrame,
    elig: pd.DataFrame,
    vocab: Sequence[str] = DOMAINS,
    code_map: Mapping[str, str] | None = None,
    institutions: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """One row per slot: the (pmid, unit_id) occurrences of eligible papers whose code is one of
    V01-V22, with the paper's year, the slot's label (the code, or code_map's label for it, which
    must be in vocab) and its institution_id (NA without one, or without a map). occ: pmid,
    unit_id, code (analysis_v2_1.occurrence_table); elig: the eligible papers (pmid, year)."""
    for col in ("pmid", "unit_id", "code"):
        if col not in occ.columns:
            raise GuardError(f"The occurrences lack {col!r}.")
    if elig["pmid"].duplicated().any():
        raise GuardError("The eligible papers list a PMID more than once.")
    o = occ[["pmid", "unit_id", "code"]].copy()
    o["pmid"] = pd.to_numeric(o["pmid"]).astype("int64")
    o["unit_id"] = o["unit_id"].astype(str)
    o["code"] = o["code"].astype(str)
    o = o.drop_duplicates()
    if o.duplicated(["pmid", "unit_id"]).any():
        raise GuardError("A unit occurrence (pmid, unit_id) carries two different codes.")
    years = elig.assign(pmid=pd.to_numeric(elig["pmid"]).astype("int64")).set_index("pmid")["year"]
    o = o.loc[o["pmid"].isin(years.index) & o["code"].isin(DOMAINS)].copy()
    o["year"] = o["pmid"].map(years).astype("int64")
    if code_map is not None:
        missing = sorted(set(o["code"]) - set(code_map))
        if missing:
            raise GuardError(f"The code map has no label for {missing}.")
        o["label"] = o["code"].map(code_map).astype(str)
    else:
        o["label"] = o["code"]
    outside = sorted(set(o["label"]) - set(vocab))
    if outside:
        raise GuardError(f"Slot labels outside the vocabulary: {outside}.")
    if institutions is None:
        o["institution_id"] = pd.Series(pd.NA, index=o.index, dtype="string")
    else:
        keys, m = _institution_map(institutions)
        o = o.merge(m, on=keys, how="left", validate="many_to_one")
    cols = ["pmid", "year", "unit_id", "code", "label", "institution_id"]
    return o[cols].sort_values(["pmid", "unit_id"]).reset_index(drop=True)


@dataclass(frozen=True)
class Stratum:
    """One window's slots: paper (index into pmids), label (index into the vocabulary) and
    institution (an index, -1 for none) of each slot, in slot order."""

    window: str
    start_year: int
    end_year: int
    n_eligible: int
    pmids: np.ndarray
    paper: np.ndarray
    label: np.ndarray
    institution: np.ndarray
    with_institutions: bool

    def slots_by_label(self, k: int) -> np.ndarray:
        return np.bincount(self.label, minlength=k)


def build_strata(
    slots: pd.DataFrame,
    elig: pd.DataFrame,
    periods: pd.DataFrame,
    vocab: Sequence[str] = DOMAINS,
    with_institutions: bool = False,
) -> list[Stratum]:
    """One stratum per window (periods: period, start_year, end_year, as domain_pairs takes them,
    the pooled window a row of its own)."""
    index = {v: i for i, v in enumerate(vocab)}
    inst_codes, _ = pd.factorize(slots["institution_id"], use_na_sentinel=True)
    slots = slots.assign(_inst=inst_codes)
    out = []
    for p in periods.itertuples(index=False):
        lo, hi = int(p.start_year), int(p.end_year)
        s = slots.loc[slots["year"].between(lo, hi)]
        pmids, paper = np.unique(s["pmid"].to_numpy(dtype=np.int64), return_inverse=True)
        out.append(
            Stratum(
                window=str(p.period),
                start_year=lo,
                end_year=hi,
                n_eligible=int(elig["year"].between(lo, hi).sum()),
                pmids=pmids,
                paper=paper.astype(np.int64),
                label=s["label"].map(index).to_numpy(dtype=np.int64),
                institution=s["_inst"].to_numpy(dtype=np.int64),
                with_institutions=with_institutions,
            )
        )
    return out


def rng_key(seed: int, stratum: Any) -> list[int]:
    """The window's random-number key: the reference's seed with the window's first and last year
    (stratum: any of the module's strata). The one place the key is made: stratum_rng uses it and
    every strata_by_window.csv records it."""
    return [int(seed), int(stratum.start_year), int(stratum.end_year)]


def stratum_rng(seed: int, stratum: Any) -> np.random.Generator:
    """The window's own stream, from rng_key."""
    return np.random.default_rng(rng_key(seed, stratum))


def draws(stratum: Stratum, n: int, seed: int) -> Iterator[np.ndarray]:
    """The n permuted label vectors of a stratum, in order: each a uniform shuffle of the
    stratum's labels over its slots (papers and institutions stay with the slots)."""
    rng = stratum_rng(seed, stratum)
    for _ in range(n):
        yield rng.permutation(stratum.label)


# --------------------------------------------------------------------------------------
# Unit level: counting pairs under one labeling, and under many
# --------------------------------------------------------------------------------------


class _Counter:
    """Precomputed index arrays for counting a stratum's pairs under any labeling of its slots."""

    def __init__(self, stratum: Stratum, n_labels: int):
        self.k = n_labels
        self.ia, self.ib = np.triu_indices(n_labels, 1)
        per_paper = np.bincount(stratum.paper, minlength=len(stratum.pmids))
        # only papers with two or more slots can hold a pair
        self.multi = per_paper[stratum.paper] >= 2
        # the slots of one-slot papers: each such paper spans one domain under any labeling
        self.single = ~self.multi
        self.n_single = int(self.single.sum())
        self.n_slot_pairs = int((per_paper * (per_paper - 1) // 2).sum())
        _, self.paper2 = np.unique(stratum.paper[self.multi], return_inverse=True)
        self.n_paper2 = int(self.paper2.max()) + 1 if self.multi.any() else 0
        self.with_institutions = stratum.with_institutions
        if not stratum.with_institutions:
            return
        has = stratum.institution >= 0
        per_paper_inst = np.bincount(stratum.paper[has], minlength=len(stratum.pmids))
        # papers with two or more slots that carry an institution can hold a within or between pair
        self.inst_mask = has & (per_paper_inst[stratum.paper] >= 2)
        self.n_groups = 0
        if not self.inst_mask.any():
            return
        pairs = np.stack([stratum.paper[self.inst_mask], stratum.institution[self.inst_mask]], 1)
        # one group per (paper, institution); np.unique sorts them by paper, so each paper's
        # groups are contiguous and reduceat sums them per paper
        groups, inverse = np.unique(pairs, axis=0, return_inverse=True)
        self.group = inverse.reshape(-1)
        self.n_groups = len(groups)
        self.starts = np.flatnonzero(np.r_[True, groups[1:, 0] != groups[:-1, 0]])

    def all_pairs(self, labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Papers holding each pair (K x K, the diagonal zero) and, per label, the papers on which
        it has a partner, under one labeling."""
        out = self.paper_counts(labels[None, :])
        return out["all"][0], out["partner_papers"][0]

    def paper_counts(self, labels: np.ndarray) -> dict[str, np.ndarray]:
        """Paper-level counts for a batch of labelings (B x n_slots):
        all (B, K, K): papers holding each pair, the diagonal zero;
        partner_papers (B, K): per label, the papers on which it has a partner;
        papers_with_domain (B, K): per label, the papers carrying it (one-slot papers included);
        span_sum (B,): the distinct labels summed over the papers with slots;
        span_2plus (B,): the papers with two or more distinct labels;
        same_pairs (B,): within-paper slot pairs whose two slots carry one label."""
        b = labels.shape[0]
        k = self.k
        lab = labels[:, self.multi]
        cell = (np.arange(b)[:, None] * self.n_paper2 + self.paper2[None, :]) * k + lab
        counts = np.bincount(cell.reshape(-1), minlength=b * self.n_paper2 * k).reshape(
            b, self.n_paper2, k
        )
        present = counts > 0
        m = present.astype(np.float32)
        # 0/1 sums below 2**24 are exact in float32
        co = np.rint(np.matmul(m.transpose(0, 2, 1), m)).astype(np.int64)
        idx = np.arange(k)
        co[:, idx, idx] = 0
        span = present.sum(axis=2)
        has_partner = span >= 2
        multi = np.rint(np.einsum("bp,bpk->bk", has_partner.astype(np.float32), m))
        single = labels[:, self.single]
        single_cell = (np.arange(b)[:, None] * k + single).reshape(-1)
        single_counts = np.bincount(single_cell, minlength=b * k).reshape(b, k)
        return {
            "all": co,
            "partner_papers": multi.astype(np.int64),
            "papers_with_domain": present.sum(axis=1).astype(np.int64) + single_counts,
            "span_sum": span.sum(axis=1).astype(np.int64) + self.n_single,
            "span_2plus": has_partner.sum(axis=1).astype(np.int64),
            "same_pairs": (counts * (counts - 1) // 2).sum(axis=(1, 2)).astype(np.int64),
        }

    def institution_pairs(self, labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Papers holding each pair within one institution and between two (K x K each), under one
        labeling."""
        within = np.zeros((self.k, self.k), dtype=np.int64)
        between = np.zeros((self.k, self.k), dtype=np.int64)
        if not self.with_institutions or self.n_groups == 0:
            return within, between
        a = np.zeros((self.n_groups, self.k), dtype=np.int32)
        a[self.group, labels[self.inst_mask]] = 1
        q = a[:, self.ia] * a[:, self.ib]
        w = np.add.reduceat(q, self.starts, axis=0)
        c = np.add.reduceat(a, self.starts, axis=0)
        win = (w > 0).sum(axis=0)
        btw = ((c[:, self.ia] * c[:, self.ib] - w) > 0).sum(axis=0)
        within[self.ia, self.ib] = win
        within[self.ib, self.ia] = win
        between[self.ia, self.ib] = btw
        between[self.ib, self.ia] = btw
        return within, between


@dataclass
class Reference:
    """A stratum's observed counts and its reference: by kind (all, within, between), K x K
    observed and (n, K, K) sampled; the paper-level counts ('partner_papers',
    'papers_with_domain': (K,) and (n, K); 'span_sum', 'span_2plus', 'same_pairs': scalars and
    (n,)); n_slot_pairs, the within-paper slot pairs (fixed by every reference); reference, which
    reference made the samples; chain, the curveball's trade counts (paper level and blocks)."""

    stratum: Any
    vocab: tuple[str, ...]
    kinds: tuple[str, ...]
    observed: dict[str, np.ndarray]
    perms: dict[str, np.ndarray]
    n_permutations: int
    seconds: float
    n_slot_pairs: int = 0
    reference: str = UNIT_LEVEL
    chain: dict[str, int] | None = None


def reference(
    stratum: Stratum,
    vocab: Sequence[str],
    spec: PermutationSpec,
    batch: int = 32,
    progress: Callable[[str, int, int], None] | None = None,
) -> Reference:
    """The observed counts and the unit-level permutation reference of one stratum."""
    _check_spec(spec)
    vocab = tuple(vocab)
    k = len(vocab)
    kinds = KINDS_INSTITUTIONS if stratum.with_institutions else KINDS_PAPER
    counter = _Counter(stratum, k)
    t0 = time.perf_counter()
    first = counter.paper_counts(stratum.label[None, :])
    observed = {key: v[0] for key, v in first.items()}
    n = spec.n_permutations
    perms = {key: np.zeros((n, *v.shape[1:]), dtype=np.int64) for key, v in first.items()}
    if stratum.with_institutions:
        observed["within"], observed["between"] = counter.institution_pairs(stratum.label)
        perms["within"] = np.zeros((n, k, k), dtype=np.int64)
        perms["between"] = np.zeros((n, k, k), dtype=np.int64)
    buf: list[np.ndarray] = []
    done = 0

    def flush() -> None:
        nonlocal done
        if not buf:
            return
        labs = np.stack(buf)
        for key, v in counter.paper_counts(labs).items():
            perms[key][done : done + len(buf)] = v
        done += len(buf)
        buf.clear()
        if progress is not None:
            progress(stratum.window, done, n)

    for i, lab in enumerate(draws(stratum, n, spec.seed)):
        if stratum.with_institutions:
            perms["within"][i], perms["between"][i] = counter.institution_pairs(lab)
        buf.append(lab)
        if len(buf) >= max(1, int(batch)):
            flush()
    flush()
    return Reference(
        stratum=stratum,
        vocab=vocab,
        kinds=kinds,
        observed=observed,
        perms=perms,
        n_permutations=n,
        seconds=time.perf_counter() - t0,
        n_slot_pairs=counter.n_slot_pairs,
        reference=UNIT_LEVEL,
    )


# --------------------------------------------------------------------------------------
# The curveball
# --------------------------------------------------------------------------------------


# Pascal's triangle up to the widest pool: _COMB[m][k] = comb(m, k)
_COMB = [[math.comb(m, k) for k in range(MAX_LABELS + 1)] for m in range(MAX_LABELS + 1)]


def unrank_combination(m: int, k: int, rank: int) -> tuple[int, ...]:
    """The rank-th k-subset of range(m) in itertools.combinations order (lexicographic)."""
    if not 0 <= k <= m <= MAX_LABELS or not 0 <= rank < _COMB[m][k]:
        raise IndexError(f"rank {rank} outside the {k}-subsets of {m}.")
    out = []
    x = 0
    for left in range(k, 0, -1):
        while True:
            c = _COMB[m - x - 1][left - 1]
            if rank < c:
                out.append(x)
                x += 1
                break
            rank -= c
            x += 1
    return tuple(out)


class _Unranked(Sequence):
    """The k-subsets of a pool not tabulated, each built from its rank when drawn, in the order
    subset_masks tabulates (itertools.combinations over the bits in ascending order)."""

    def __init__(self, bits: tuple[int, ...], k: int):
        self.bits = bits
        self.k = k
        self.n = _COMB[len(bits)][k]

    def __len__(self) -> int:
        return self.n

    def __getitem__(self, rank):  # type: ignore[override]
        bits = self.bits
        return sum(bits[p] for p in unrank_combination(len(bits), self.k, int(rank)))


def subset_masks(pool: int, k: int) -> Sequence[int]:
    """Every k-subset of the set bits of pool, as a bitmask, in itertools.combinations order over
    the bits in ascending order: a tuple up to SUBSET_TABLE_MAX subsets, else built when drawn."""
    bits = tuple(1 << b for b in range(pool.bit_length()) if pool >> b & 1)
    if _COMB[len(bits)][k] <= SUBSET_TABLE_MAX:
        return tuple(sum(c) for c in combinations(bits, k))
    return _Unranked(bits, k)


def trade(a: int, b: int, index: int) -> tuple[int, int]:
    """One curveball trade between rows a and b (bitmasks) with subset index `index`: the labels
    each has that the other lacks are pooled; a receives the subset of the pool (as large as its
    own unshared set) at index modulo the number of such subsets, b the rest. The definition the
    chain's loop inlines."""
    x = a ^ b
    ao = a & x
    if ao == 0 or ao == x:
        return a, b
    subs = subset_masks(x, ao.bit_count())
    c = subs[index % len(subs)]
    s = a & b
    return s | c, s | (x ^ c)


class Curveball:
    """The curveball chain (Strona et al. 2014) on a list of rows given as label bitmasks. trades
    counts every trade made (pairs drawn), swaps those whose two rows each had a label the other
    lacked (a trade that could change them)."""

    def __init__(self, rows: Sequence[int] | np.ndarray, rng: np.random.Generator):
        self.rows = [int(r) for r in rows]
        if any(r < 0 for r in self.rows):
            raise GuardError("A curveball row must be a non-negative bitmask.")
        self.n = len(self.rows)
        self.rng = rng
        self.trades = 0
        self.swaps = 0
        self._cache: dict[int, Sequence[int]] = {}

    def draw(self, n_trades: int) -> tuple[list[int], list[int], list[int]]:
        """The random numbers of n_trades trades, in bulk, in this order: the first rows, the
        second rows (distinct from the first, uniform over the others) and the subset indices."""
        i = self.rng.integers(0, self.n, size=n_trades)
        j = self.rng.integers(0, self.n - 1, size=n_trades)
        j += j >= i
        r = self.rng.integers(0, SUBSET_INDEX_BOUND, size=n_trades, dtype=np.int64)
        return i.tolist(), j.tolist(), r.tolist()

    def run(self, n_trades: int) -> None:
        """Make n_trades trades (none when the chain has fewer than two rows)."""
        n_trades = _positive(n_trades, "the number of trades", 0)
        if n_trades == 0 or self.n < 2:
            return
        first, second, index = self.draw(n_trades)
        rows = self.rows
        cache = self._cache
        get = cache.get
        swaps = 0
        # trade() inlined: tests/test_mixing_v2_1.py checks the two agree trade by trade
        for i, j, r in zip(first, second, index, strict=True):
            a = rows[i]
            b = rows[j]
            x = a ^ b
            ao = a & x
            if ao == 0 or ao == x:
                continue
            k = ao.bit_count()
            key = (x << 6) | k
            subs = get(key)
            if subs is None:
                if len(cache) >= SUBSET_CACHE_MAX:
                    cache.clear()
                subs = cache[key] = subset_masks(x, k)
            c = subs[r % len(subs)]
            s = a & b
            rows[i] = s | c
            rows[j] = s | (x ^ c)
            swaps += 1
        self.trades += n_trades
        self.swaps += swaps

    def masks(self) -> np.ndarray:
        return np.array(self.rows, dtype=np.int64)

    def samples(
        self, n_samples: int, burn_in_trades_per_row: int, thin_trades_per_row: int
    ) -> Iterator[np.ndarray]:
        """n_samples matrices (row bitmasks): burn_in_trades_per_row x n_rows trades before the
        first, thin_trades_per_row x n_rows between consecutive ones."""
        self.run(burn_in_trades_per_row * self.n)
        for s in range(n_samples):
            if s:
                self.run(thin_trades_per_row * self.n)
            yield self.masks()


def chain_trades(n_rows: int, spec: CurveballSpec) -> int:
    """The trades a chain of n_rows rows makes for spec's samples (0 with fewer than two rows)."""
    if n_rows < 2:
        return 0
    per_row = spec.burn_in_trades_per_row + spec.thin_trades_per_row * (spec.n_permutations - 1)
    return n_rows * per_row


def _bits(masks: np.ndarray, k: int) -> np.ndarray:
    """(..., n) bitmasks -> (..., n, k) 0/1 float32 (exact for sums below 2**24)."""
    shift = np.arange(k, dtype=np.int64)
    return ((np.asarray(masks, dtype=np.int64)[..., None] >> shift) & 1).astype(np.float32)


def mask_counts(masks: np.ndarray, k: int) -> dict[str, np.ndarray]:
    """Paper-level counts for a batch of matrices given as row bitmasks (B x n_rows): all
    (B, K, K), the rows holding each pair (M.T @ M, the diagonal zero); papers_with_domain (B, K),
    the column sums; partner_papers (B, K), the rows with the label and span >= 2; span_sum (B,)
    and span_2plus (B,)."""
    m = _bits(masks, k)
    co = np.rint(np.matmul(m.transpose(0, 2, 1), m)).astype(np.int64)
    idx = np.arange(k)
    papers = co[:, idx, idx].copy()
    co[:, idx, idx] = 0
    span = m.sum(axis=2)
    has_partner = span >= 2
    partner = np.rint(np.einsum("bn,bnk->bk", has_partner.astype(np.float32), m))
    return {
        "all": co,
        "partner_papers": partner.astype(np.int64),
        "papers_with_domain": papers,
        "span_sum": np.rint(span.sum(axis=1)).astype(np.int64),
        "span_2plus": has_partner.sum(axis=1).astype(np.int64),
    }


# --------------------------------------------------------------------------------------
# Paper level (the primary reference)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PaperStratum:
    """One window's binary publication x label matrix: the rows (eligible papers with at least one
    slot, by PMID) as bitmasks; n_slots, the unit slots per label on them; n_slot_pairs and
    same_pairs, the within-paper slot pairs and those with one label (observed)."""

    window: str
    start_year: int
    end_year: int
    n_eligible: int
    pmids: np.ndarray
    rows: np.ndarray
    n_slots: np.ndarray
    n_slot_pairs: int
    same_pairs: int

    def slots_by_label(self, k: int) -> np.ndarray:
        return self.n_slots


def paper_stratum(stratum: Stratum, k: int) -> PaperStratum:
    """The window's matrix from its slots: a cell is 1 when any slot of the paper carries the
    label."""
    if k > MAX_LABELS:
        raise GuardError(f"The paper-level matrix takes at most {MAX_LABELS} labels, not {k}.")
    rows = np.zeros(len(stratum.pmids), dtype=np.int64)
    np.bitwise_or.at(rows, stratum.paper, np.left_shift(np.int64(1), stratum.label))
    per_paper = np.bincount(stratum.paper, minlength=len(stratum.pmids))
    _, cell_counts = np.unique(stratum.paper * k + stratum.label, return_counts=True)
    return PaperStratum(
        window=stratum.window,
        start_year=stratum.start_year,
        end_year=stratum.end_year,
        n_eligible=stratum.n_eligible,
        pmids=stratum.pmids,
        rows=rows,
        n_slots=stratum.slots_by_label(k),
        n_slot_pairs=int((per_paper * (per_paper - 1) // 2).sum()),
        same_pairs=int((cell_counts * (cell_counts - 1) // 2).sum()),
    )


def _collect(
    chain: Curveball,
    spec: CurveballSpec,
    count: Callable[[np.ndarray], dict[str, np.ndarray]],
    first: dict[str, np.ndarray],
    batch: int,
    window: str,
    progress: Callable[[str, int, int], None] | None,
) -> dict[str, np.ndarray]:
    """Run the chain for spec's samples and count each (count takes B x n_rows bitmasks)."""
    n = spec.n_permutations
    perms = {key: np.zeros((n, *v.shape[1:]), dtype=np.int64) for key, v in first.items()}
    buf: list[np.ndarray] = []
    done = 0

    def flush() -> None:
        nonlocal done
        if not buf:
            return
        for key, v in count(np.stack(buf)).items():
            perms[key][done : done + len(buf)] = v
        done += len(buf)
        buf.clear()
        if progress is not None:
            progress(window, done, n)

    for masks in chain.samples(n, spec.burn_in_trades_per_row, spec.thin_trades_per_row):
        buf.append(masks)
        if len(buf) >= max(1, int(batch)):
            flush()
    flush()
    return perms


def paper_reference(
    stratum: PaperStratum,
    vocab: Sequence[str],
    spec: CurveballSpec,
    batch: int = 8,
    progress: Callable[[str, int, int], None] | None = None,
) -> Reference:
    """The observed counts and the paper-level (curveball) reference of one window."""
    _check_curveball_spec(spec)
    vocab = tuple(vocab)
    k = len(vocab)
    t0 = time.perf_counter()

    def count(masks: np.ndarray) -> dict[str, np.ndarray]:
        return mask_counts(masks, k)

    first = count(stratum.rows[None, :])
    observed: dict[str, Any] = {key: v[0] for key, v in first.items()}
    chain = Curveball(stratum.rows, stratum_rng(spec.seed, stratum))
    perms = _collect(chain, spec, count, first, batch, stratum.window, progress)
    # the reference never moves units (see the module docstring): the same-label slot pairs are
    # the observed ones in every sample by construction, so they are observed only (no samples)
    observed["same_pairs"] = np.int64(stratum.same_pairs)
    return Reference(
        stratum=stratum,
        vocab=vocab,
        kinds=KINDS_PAPER,
        observed=observed,
        perms=perms,
        n_permutations=spec.n_permutations,
        seconds=time.perf_counter() - t0,
        n_slot_pairs=stratum.n_slot_pairs,
        reference=PAPER_LEVEL,
        chain={
            "burn_in_trades": spec.burn_in_trades_per_row * chain.n if chain.n >= 2 else 0,
            "thin_trades": spec.thin_trades_per_row * chain.n if chain.n >= 2 else 0,
            "n_trades": chain.trades,
            "n_trades_with_a_swap": chain.swaps,
        },
    )


# --------------------------------------------------------------------------------------
# Institution blocks (the within/between-institutions reference, after L3)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class BlockStratum:
    """One window's institution blocks: rows (bitmasks), each block's publication (an index into
    pmids; a publication's blocks are contiguous), the slots per label in blocks, and the slots
    and papers left out for want of an institution."""

    window: str
    start_year: int
    end_year: int
    n_eligible: int
    pmids: np.ndarray
    block_paper: np.ndarray
    rows: np.ndarray
    n_slots: np.ndarray
    n_slots_without_institution: int
    n_papers_with_a_slot_without_institution: int

    def slots_by_label(self, k: int) -> np.ndarray:
        return self.n_slots


def build_block_strata(
    slots: pd.DataFrame,
    elig: pd.DataFrame,
    periods: pd.DataFrame,
    vocab: Sequence[str] = DOMAINS,
) -> list[BlockStratum]:
    """One block stratum per window from a slot table with institutions (slot_table with a map):
    a block is the distinct labels of one institution's slots on one eligible publication."""
    k = len(vocab)
    if k > MAX_LABELS:
        raise GuardError(f"The block matrix takes at most {MAX_LABELS} labels, not {k}.")
    index = {v: i for i, v in enumerate(vocab)}
    s = slots.assign(_lab=slots["label"].map(index).astype("int64"))
    out = []
    for p in periods.itertuples(index=False):
        lo, hi = int(p.start_year), int(p.end_year)
        w = s.loc[s["year"].between(lo, hi)]
        has = w["institution_id"].notna()
        inb = w.loc[has, ["pmid", "institution_id", "_lab"]].drop_duplicates()
        inb = inb.assign(_bit=np.left_shift(np.int64(1), inb["_lab"].to_numpy(dtype=np.int64)))
        blocks = inb.groupby(["pmid", "institution_id"], sort=True)["_bit"].sum().reset_index()
        pmids, block_paper = np.unique(blocks["pmid"].to_numpy(dtype=np.int64), return_inverse=True)
        out.append(
            BlockStratum(
                window=str(p.period),
                start_year=lo,
                end_year=hi,
                n_eligible=int(elig["year"].between(lo, hi).sum()),
                pmids=pmids,
                block_paper=block_paper.astype(np.int64),
                rows=blocks["_bit"].to_numpy(dtype=np.int64),
                n_slots=np.bincount(w.loc[has, "_lab"].to_numpy(dtype=np.int64), minlength=k),
                n_slots_without_institution=int((~has).sum()),
                n_papers_with_a_slot_without_institution=int(w.loc[~has, "pmid"].nunique()),
            )
        )
    return out


def block_counts(masks: np.ndarray, block_paper: np.ndarray, k: int) -> dict[str, np.ndarray]:
    """Within and between pairs for a batch of block matrices (B x n_blocks bitmasks): within
    (B, K, K), the publications with a block holding both labels; between (B, K, K), those with
    one label in one block and the other in another. For the hub test (added 28 Nov 2026),
    partner papers per kind (B, K): partner_papers_within, the publications on which the label
    shares a block with another label; partner_papers_between, those on which another label sits
    in another block."""
    b = masks.shape[0]
    within = np.zeros((b, k, k), dtype=np.int64)
    between = np.zeros((b, k, k), dtype=np.int64)
    pp_within = np.zeros((b, k), dtype=np.int64)
    pp_between = np.zeros((b, k), dtype=np.int64)
    out = {
        "within": within,
        "between": between,
        "partner_papers_within": pp_within,
        "partner_papers_between": pp_between,
    }
    if masks.shape[1] == 0:
        return out
    ia, ib = np.triu_indices(k, 1)
    # pair -> its two labels, so a publication's between pairs give each label's between partner
    ends = np.zeros((len(ia), k), dtype=np.int64)
    ends[np.arange(len(ia)), ia] = 1
    ends[np.arange(len(ia)), ib] = 1
    starts = np.flatnonzero(np.r_[True, block_paper[1:] != block_paper[:-1]])
    for t in range(b):
        m = _bits(masks[t], k).astype(np.int64)
        c = np.add.reduceat(m, starts, axis=0)
        w = np.add.reduceat(m[:, ia] * m[:, ib], starts, axis=0)
        has_b = (c[:, ia] * c[:, ib] - w) > 0
        win = (w > 0).sum(axis=0)
        btw = has_b.sum(axis=0)
        within[t, ia, ib] = within[t, ib, ia] = win
        between[t, ia, ib] = between[t, ib, ia] = btw
        multi = (m.sum(axis=1) >= 2)[:, None]
        pp_within[t] = (np.add.reduceat(m * multi, starts, axis=0) > 0).sum(axis=0)
        pp_between[t] = ((has_b.astype(np.int64) @ ends) > 0).sum(axis=0)
    return out


def block_reference(
    stratum: BlockStratum,
    vocab: Sequence[str],
    spec: CurveballSpec,
    batch: int = 8,
    progress: Callable[[str, int, int], None] | None = None,
) -> Reference:
    """The observed within and between pairs (and partner papers per kind) and their curveball
    reference on institution blocks, with the window's key from the spec's seed: the block seed
    20261305 (block_spec_from_settings, institution_level.a5_within_between.seed), so the block
    chain never draws the paper-level chain's stream."""
    _check_curveball_spec(spec)
    vocab = tuple(vocab)
    k = len(vocab)
    t0 = time.perf_counter()

    def count(masks: np.ndarray) -> dict[str, np.ndarray]:
        out = block_counts(masks, stratum.block_paper, k)
        out["span_sum"] = np.rint(_bits(masks, k).sum(axis=(1, 2))).astype(np.int64)
        return out

    first = count(stratum.rows[None, :])
    observed = {key: v[0] for key, v in first.items()}
    chain = Curveball(stratum.rows, stratum_rng(spec.seed, stratum))
    perms = _collect(chain, spec, count, first, batch, stratum.window, progress)
    return Reference(
        stratum=stratum,
        vocab=vocab,
        kinds=KINDS_BLOCKS,
        observed=observed,
        perms=perms,
        n_permutations=spec.n_permutations,
        seconds=time.perf_counter() - t0,
        reference=INSTITUTION_BLOCKS,
        chain={
            "burn_in_trades": spec.burn_in_trades_per_row * chain.n if chain.n >= 2 else 0,
            "thin_trades": spec.thin_trades_per_row * chain.n if chain.n >= 2 else 0,
            "n_trades": chain.trades,
            "n_trades_with_a_swap": chain.swaps,
        },
    )


# --------------------------------------------------------------------------------------
# Summaries
# --------------------------------------------------------------------------------------


def two_sided_p(observed: np.ndarray, perms: np.ndarray) -> np.ndarray:
    """min(1, 2 min(P(T >= t), P(T <= t))), each tail (1 + count) / (n + 1), over the
    samples where the statistic is defined; undefined where the observed one is."""
    observed = np.asarray(observed, dtype=float)
    perms = np.asarray(perms, dtype=float)
    valid = np.isfinite(perms)
    n = valid.sum(axis=0)
    ge = ((perms >= observed) & valid).sum(axis=0)
    le = ((perms <= observed) & valid).sum(axis=0)
    p = np.minimum(1.0, 2.0 * np.minimum((1.0 + ge) / (n + 1.0), (1.0 + le) / (n + 1.0)))
    return np.where(np.isfinite(observed) & (n > 0), p, np.nan)


def _ratio(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    num = np.asarray(num, dtype=float)
    den = np.asarray(den, dtype=float)
    out = np.full(np.broadcast(num, den).shape, np.nan)
    np.divide(num, den, out=out, where=den > 0)
    return out


def _band(perms: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Mean, 2.5th and 97.5th percentiles over the samples (axis 0), ignoring undefined values;
    undefined where no sample defines the statistic."""
    perms = np.asarray(perms, dtype=float)
    ok = np.isfinite(perms).any(axis=0)
    mean = np.full(perms.shape[1:], np.nan)
    lo = np.full(perms.shape[1:], np.nan)
    hi = np.full(perms.shape[1:], np.nan)
    if ok.any():
        sub = perms[:, ok]
        mean[ok] = np.nanmean(sub, axis=0)
        lo[ok], hi[ok] = np.nanpercentile(sub, [2.5, 97.5], axis=0)
    return mean, lo, hi


def _constant(observed: np.ndarray, perms: np.ndarray) -> np.ndarray:
    """Per label: the statistic is defined and equals its observed value in every sample that
    defines it, so the comparison carries no information (its p is 1)."""
    o = np.asarray(observed, dtype=float)
    t = np.asarray(perms, dtype=float)
    valid = np.isfinite(t)
    same = ((t == o) | ~valid).all(axis=0)
    return np.isfinite(o) & valid.any(axis=0) & same


def pair_rows(ref: Reference) -> pd.DataFrame:
    """One row per kind and unordered pair: observed, expected, O/E, the band (counts, and divided
    by the expectation), the two-sided p and whether the count is constant over the samples."""
    st = ref.stratum
    k = len(ref.vocab)
    ia, ib = np.triu_indices(k, 1)
    n_slots = st.slots_by_label(k)
    frames = []
    for kind in ref.kinds:
        obs = ref.observed[kind][ia, ib].astype(float)
        perm = ref.perms[kind][:, ia, ib]
        mean, lo, hi = _band(perm)
        p = two_sided_p(obs, perm)
        frames.append(
            pd.DataFrame(
                {
                    "reference": ref.reference,
                    "window": st.window,
                    "kind": kind,
                    "domain_a": [ref.vocab[i] for i in ia],
                    "domain_b": [ref.vocab[i] for i in ib],
                    "observed": obs.astype(np.int64),
                    "expected": mean,
                    "oe": _ratio(obs, mean),
                    "perm_p025": lo,
                    "perm_p975": hi,
                    "oe_band_low": _ratio(lo, mean),
                    "oe_band_high": _ratio(hi, mean),
                    "p_two_sided": p,
                    "constant": _constant(obs, perm),
                    "n_slots_a": n_slots[ia],
                    "n_slots_b": n_slots[ib],
                    "n_eligible": st.n_eligible,
                    "n_permutations": ref.n_permutations,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def hub_statistics(
    co: np.ndarray,
    partner_papers: np.ndarray | None,
    papers_with_domain: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """Per label, from pair counts (..., K, K) with a zero diagonal: strength (the sum of its pair
    counts), partners (labels it shares a paper with), effective partners (strength^2 / the sum of
    squared pair counts, the inverse Simpson index) and the largest partner's share of its
    pairings; with partner_papers (..., K) and the diagnostic papers_with_domain (..., K) when
    given."""
    co = np.asarray(co, dtype=float)
    strength = co.sum(axis=-1)
    out = {
        "strength": strength,
        "n_partners": (co > 0).sum(axis=-1).astype(float),
        "effective_partners": _ratio(strength**2, (co**2).sum(axis=-1)),
        "max_partner_share": _ratio(co.max(axis=-1), strength),
    }
    if partner_papers is not None:
        out = {"partner_papers": np.asarray(partner_papers, dtype=float)} | out
    if papers_with_domain is not None:
        out["papers_with_domain"] = np.asarray(papers_with_domain, dtype=float)
    return out


def _rank(values: np.ndarray, largest_first: bool = True) -> np.ndarray:
    """Rank 1 = the largest (or, largest_first False, the smallest); ties share the best rank;
    undefined values get no rank."""
    s = pd.Series(values)
    return s.rank(ascending=not largest_first, method="min").to_numpy()


def _rank_desc(values: np.ndarray) -> np.ndarray:
    """Rank 1 = the largest; ties share the best rank; undefined values get no rank."""
    return _rank(values, True)


def _share_first(perm: np.ndarray, largest_first: bool = True) -> np.ndarray:
    """Per label, the share of samples in which it ranks first, with the largest value (or,
    largest_first False, the smallest; ties count for each label tied), over the samples where
    any label has the statistic defined."""
    perm = np.asarray(perm, dtype=float)
    defined = np.isfinite(perm).any(axis=1)
    if not defined.any():
        return np.full(perm.shape[1], np.nan)
    sub = perm[defined]
    pick = np.nanmax if largest_first else np.nanmin
    best = pick(sub, axis=1, keepdims=True)
    return (sub == best).mean(axis=0)


def hub_rows(ref: Reference) -> pd.DataFrame:
    """One row per kind, label and hub statistic (and, kind 'all', the diagnostic
    papers_with_domain): observed, expected, O/E, for the count statistics O/E divided by the
    label's papers O/E, the band, the two-sided p, whether the statistic is constant over the
    samples, the rank direction, the label's rank by the observed value and by O/E, and the share
    of samples in which it ranks first."""
    st = ref.stratum
    k = len(ref.vocab)
    n_slots = st.slots_by_label(k)
    has_papers = "papers_with_domain" in ref.observed
    papers_oe = (
        _ratio(ref.observed["papers_with_domain"], _band(ref.perms["papers_with_domain"])[0])
        if has_papers
        else np.full(k, np.nan)
    )
    frames = []
    for kind in ref.kinds:
        paper_level = kind == "all"
        # partner papers: kind all (paper and unit level), or per kind where the reference
        # counts them (institution blocks, for the hub test)
        pkey = "partner_papers" if paper_level else f"partner_papers_{kind}"
        pkey = pkey if pkey in ref.observed else None
        dkey = "papers_with_domain" if (paper_level and has_papers) else None
        obs = hub_statistics(
            ref.observed[kind],
            ref.observed[pkey] if pkey else None,
            ref.observed[dkey] if dkey else None,
        )
        perm = hub_statistics(
            ref.perms[kind],
            ref.perms[pkey] if pkey else None,
            ref.perms[dkey] if dkey else None,
        )
        for name in (*HUB_STATISTICS, *HUB_DIAGNOSTICS):
            if name not in obs:
                continue
            o, t = obs[name], perm[name]
            largest = name not in SMALLEST_FIRST
            mean, lo, hi = _band(t)
            oe = _ratio(o, mean)
            relative = (
                _ratio(oe, papers_oe)
                if paper_level and name in RELATIVE_TO_PAPERS
                else np.full(k, np.nan)
            )
            frames.append(
                pd.DataFrame(
                    {
                        "reference": ref.reference,
                        "window": st.window,
                        "kind": kind,
                        "domain": list(ref.vocab),
                        "statistic": name,
                        "role": "diagnostic" if name in HUB_DIAGNOSTICS else "hub",
                        "observed": o,
                        "expected": mean,
                        "oe": oe,
                        "oe_relative_to_papers": relative,
                        "perm_p025": lo,
                        "perm_p975": hi,
                        "p_two_sided": two_sided_p(o, t),
                        "constant": _constant(o, t),
                        "rank_direction": "largest first" if largest else "smallest first",
                        "rank_observed": _rank(o, largest),
                        "rank_oe": _rank(oe, largest),
                        "share_permutations_ranked_first": _share_first(t, largest),
                        "n_slots": n_slots,
                        "n_eligible": st.n_eligible,
                        "n_permutations": ref.n_permutations,
                    }
                )
            )
    return pd.concat(frames, ignore_index=True)


def _mean(ref: Reference, key: str) -> float:
    return float(np.mean(ref.perms[key])) if ref.n_permutations else float("nan")


def _per(value: float, total: int) -> float:
    return value / total if total else float("nan")


def strata_row(ref: Reference, seed: int) -> dict[str, Any]:
    """The unit-level window's sizes, its random-number key and the diagnostics of what the
    shuffle changes (mean span, papers spanning 2+ domains, the share of within-paper slot pairs
    with one label: observed and expected, the mean over the permutations)."""
    st = ref.stratum
    per_paper = np.bincount(st.paper, minlength=len(st.pmids))
    has = st.institution >= 0
    n_papers = len(st.pmids)
    obs = ref.observed
    row: dict[str, Any] = {
        "reference": ref.reference,
        "window": st.window,
        "start_year": st.start_year,
        "end_year": st.end_year,
        "n_eligible": st.n_eligible,
        "n_papers_with_slots": n_papers,
        "n_papers_2plus_slots": int((per_paper >= 2).sum()),
        "n_slots": len(st.label),
        "n_slot_pairs": ref.n_slot_pairs,
        "n_permutations": ref.n_permutations,
        "rng_key": json.dumps(rng_key(seed, st)),
        "mean_span_observed": _per(float(obs["span_sum"]), n_papers),
        "mean_span_expected": _per(_mean(ref, "span_sum"), n_papers),
        "n_papers_span_2plus_observed": int(obs["span_2plus"]),
        "n_papers_span_2plus_expected": _mean(ref, "span_2plus"),
        "same_label_slot_pair_share_observed": _per(float(obs["same_pairs"]), ref.n_slot_pairs),
        "same_label_slot_pair_share_expected": _per(_mean(ref, "same_pairs"), ref.n_slot_pairs),
    }
    if st.with_institutions:
        per_paper_inst = np.bincount(st.paper[has], minlength=len(st.pmids))
        row |= {
            "n_slots_with_institution": int(has.sum()),
            "n_slots_without_institution": int((~has).sum()),
            "n_papers_with_a_slot_without_institution": int(len(np.unique(st.paper[~has]))),
            "n_papers_2plus_institution_slots": int((per_paper_inst >= 2).sum()),
        }
    return row


def mixing_check_rows(
    ref: Reference, min_expected: float = MIXING_CHECK_MIN_EXPECTED
) -> pd.DataFrame:
    """The protocol's mixing check (reported, not a gate), kind 'all': for each pair expected on at
    least min_expected publications, the expectation from the first floor(n / 2) samples and from
    the remaining ones, and their absolute difference divided by the expectation over all n
    (relative_difference; undefined with fewer than two samples)."""
    st = ref.stratum
    k = len(ref.vocab)
    ia, ib = np.triu_indices(k, 1)
    perm = ref.perms["all"][:, ia, ib].astype(float)
    n = ref.n_permutations
    half = n // 2
    expected = perm.mean(axis=0) if n else np.full(len(ia), np.nan)
    first = perm[:half].mean(axis=0) if half else np.full(len(ia), np.nan)
    second = perm[half:].mean(axis=0) if half else np.full(len(ia), np.nan)
    keep = expected >= min_expected
    return pd.DataFrame(
        {
            "reference": ref.reference,
            "window": st.window,
            "domain_a": [ref.vocab[i] for i in ia[keep]],
            "domain_b": [ref.vocab[i] for i in ib[keep]],
            "expected": expected[keep],
            "expected_first_half": first[keep],
            "expected_second_half": second[keep],
            "relative_difference": _ratio(np.abs(first - second), expected)[keep],
            "n_first_half": half,
            "n_second_half": n - half,
        }
    )


def _mixing_summary(check: pd.DataFrame) -> dict[str, Any]:
    rel = check["relative_difference"]
    if not len(check) or rel.isna().all():
        return {
            "mixing_check_n_pairs": len(check),
            "mixing_check_max_relative_difference": float("nan"),
            "mixing_check_max_pair": None,
        }
    top = check.loc[rel.idxmax()]
    return {
        "mixing_check_n_pairs": len(check),
        "mixing_check_max_relative_difference": float(rel.max()),
        "mixing_check_max_pair": f"{top['domain_a']}-{top['domain_b']}",
    }


def paper_strata_row(ref: Reference, seed: int) -> dict[str, Any]:
    """The paper-level window's sizes, its random-number key, the chain's trade counts, the
    diagnostics (mean span and papers spanning 2+ domains, observed and expected from the samples:
    equal by construction; the same-label slot-pair share, observed only: unchanged by
    construction, a convention, so its expected column is NaN) and the mixing check's largest
    relative difference."""
    st = ref.stratum
    k = len(ref.vocab)
    n_rows = len(st.rows)
    span = _bits(st.rows, k).sum(axis=1)
    obs = ref.observed
    chain = ref.chain or {}
    return {
        "reference": ref.reference,
        "window": st.window,
        "start_year": st.start_year,
        "end_year": st.end_year,
        "n_eligible": st.n_eligible,
        "n_rows": n_rows,
        "n_rows_span_1": int((span == 1).sum()),
        "n_cells": int(span.sum()),
        "n_slots": int(st.n_slots.sum()),
        "n_slot_pairs": st.n_slot_pairs,
        "n_permutations": ref.n_permutations,
        "rng_key": json.dumps(rng_key(seed, st)),
        "burn_in_trades": chain.get("burn_in_trades"),
        "thin_trades": chain.get("thin_trades"),
        "n_trades": chain.get("n_trades"),
        "n_trades_with_a_swap": chain.get("n_trades_with_a_swap"),
        "mean_span_observed": _per(float(obs["span_sum"]), n_rows),
        "mean_span_expected": _per(_mean(ref, "span_sum"), n_rows),
        "n_papers_span_2plus_observed": int(obs["span_2plus"]),
        "n_papers_span_2plus_expected": _mean(ref, "span_2plus"),
        "same_label_slot_pair_share_observed": _per(float(obs["same_pairs"]), st.n_slot_pairs),
        # a convention, not a sampled quantity (review): left empty so that every filled
        # expected column is computed from the samples
        "same_label_slot_pair_share_expected": float("nan"),
        "same_label_share_under_reference": SAME_LABEL_UNDER_PAPER_LEVEL,
    } | _mixing_summary(mixing_check_rows(ref))


def block_strata_row(ref: Reference, seed: int) -> dict[str, Any]:
    """The block window's sizes, its random-number key, the chain's trade counts and the mean
    block span (observed and expected: equal by construction)."""
    st = ref.stratum
    n_blocks = len(st.rows)
    per_pub = np.bincount(st.block_paper, minlength=len(st.pmids))
    span = _bits(st.rows, len(ref.vocab)).sum(axis=1)
    chain = ref.chain or {}
    return {
        "reference": ref.reference,
        "window": st.window,
        "start_year": st.start_year,
        "end_year": st.end_year,
        "n_eligible": st.n_eligible,
        "n_publications_with_blocks": len(st.pmids),
        "n_publications_2plus_blocks": int((per_pub >= 2).sum()),
        "n_blocks": n_blocks,
        "n_blocks_span_1": int((span == 1).sum()),
        "n_slots_with_institution": int(st.n_slots.sum()),
        "n_slots_without_institution": st.n_slots_without_institution,
        "n_papers_with_a_slot_without_institution": st.n_papers_with_a_slot_without_institution,
        "n_permutations": ref.n_permutations,
        "rng_key": json.dumps(rng_key(seed, st)),
        "burn_in_trades": chain.get("burn_in_trades"),
        "thin_trades": chain.get("thin_trades"),
        "n_trades": chain.get("n_trades"),
        "n_trades_with_a_swap": chain.get("n_trades_with_a_swap"),
        "mean_block_span_observed": _per(float(ref.observed["span_sum"]), n_blocks),
        "mean_block_span_expected": _per(_mean(ref, "span_sum"), n_blocks),
    }


# --------------------------------------------------------------------------------------
# The references over every window
# --------------------------------------------------------------------------------------


def unit_level_strata(
    occ: pd.DataFrame,
    elig: pd.DataFrame,
    periods: pd.DataFrame,
    vocab: Sequence[str] = DOMAINS,
    code_map: Mapping[str, str] | None = None,
    institutions: pd.DataFrame | None = None,
) -> list[Stratum]:
    """The unit-level reference's strata, one per window (each can run on its own)."""
    slots = slot_table(occ, elig, vocab, code_map, institutions)
    return build_strata(slots, elig, periods, vocab, with_institutions=institutions is not None)


def unit_level_tables(refs: Sequence[Reference], seed: int) -> dict[str, pd.DataFrame]:
    """The unit-level reference's tables from its windows' references, in window order."""
    return {
        PAIR_FILE: pd.concat([pair_rows(r) for r in refs], ignore_index=True),
        HUB_FILE: pd.concat([hub_rows(r) for r in refs], ignore_index=True),
        STRATA_FILE: pd.DataFrame([strata_row(r, seed) for r in refs]),
    }


def paper_level_strata(
    occ: pd.DataFrame,
    elig: pd.DataFrame,
    periods: pd.DataFrame,
    vocab: Sequence[str] = DOMAINS,
    code_map: Mapping[str, str] | None = None,
) -> list[PaperStratum]:
    """The paper-level reference's windows (each can run on its own)."""
    vocab = tuple(vocab)
    slots = slot_table(occ, elig, vocab, code_map)
    return [paper_stratum(st, len(vocab)) for st in build_strata(slots, elig, periods, vocab)]


def paper_level_tables(refs: Sequence[Reference], seed: int) -> dict[str, pd.DataFrame]:
    """The paper-level reference's tables from its windows' references, in window order."""
    return {
        PAIR_FILE: pd.concat([pair_rows(r) for r in refs], ignore_index=True),
        HUB_FILE: pd.concat([hub_rows(r) for r in refs], ignore_index=True),
        STRATA_FILE: pd.DataFrame([paper_strata_row(r, seed) for r in refs]),
        MIXING_FILE: pd.concat([mixing_check_rows(r) for r in refs], ignore_index=True),
    }


def block_level_strata(
    occ: pd.DataFrame,
    elig: pd.DataFrame,
    periods: pd.DataFrame,
    institutions: pd.DataFrame,
    vocab: Sequence[str] = DOMAINS,
    code_map: Mapping[str, str] | None = None,
) -> list[BlockStratum]:
    """The within/between-institutions reference's windows (each can run on its own)."""
    if institutions is None:
        raise GuardError("The within/between-institutions reference needs the institution map.")
    vocab = tuple(vocab)
    slots = slot_table(occ, elig, vocab, code_map, institutions)
    return build_block_strata(slots, elig, periods, vocab)


def block_level_tables(refs: Sequence[Reference], seed: int) -> dict[str, pd.DataFrame]:
    """The block reference's tables from its windows' references, in window order: pair O/E,
    the hub statistics per kind (within, between) and the windows' blocks and chains."""
    return {
        PAIR_FILE: pd.concat([pair_rows(r) for r in refs], ignore_index=True),
        HUB_FILE: pd.concat([hub_rows(r) for r in refs], ignore_index=True),
        STRATA_FILE: pd.DataFrame([block_strata_row(r, seed) for r in refs]),
    }


def unit_level_reference(
    occ: pd.DataFrame,
    elig: pd.DataFrame,
    periods: pd.DataFrame,
    spec: PermutationSpec,
    institutions: pd.DataFrame | None = None,
    vocab: Sequence[str] = DOMAINS,
    code_map: Mapping[str, str] | None = None,
    batch: int = 32,
    progress: Callable[[str, int, int], None] | None = None,
    timings: dict[str, float] | None = None,
) -> dict[str, pd.DataFrame]:
    """The unit-level (secondary) reference for every window: pair O/E (pair_oe_by_window.csv),
    the hub test (hub_by_window.csv) and the strata's sizes and diagnostics
    (strata_by_window.csv). occ: the analysis's occurrences (pmid, unit_id, code); elig: the
    eligible papers (pmid, year); periods: period, start_year, end_year, the pooled window a row
    of its own (as domain_pairs takes them); institutions: optional map (unit_id,
    institution_id[, pmid]); without it, no within/between split. The tables depend only on the
    inputs and the spec (not on batch); seconds per window go to timings when a dict is given,
    never into a table."""
    _check_spec(spec)
    strata = unit_level_strata(occ, elig, periods, vocab, code_map, institutions)
    refs = [reference(st, vocab, spec, batch, progress) for st in strata]
    if timings is not None:
        timings.update({r.stratum.window: round(r.seconds, 3) for r in refs})
    return unit_level_tables(refs, spec.seed)


def paper_level_reference(
    occ: pd.DataFrame,
    elig: pd.DataFrame,
    periods: pd.DataFrame,
    spec: CurveballSpec,
    vocab: Sequence[str] = DOMAINS,
    code_map: Mapping[str, str] | None = None,
    batch: int = 8,
    progress: Callable[[str, int, int], None] | None = None,
    timings: dict[str, float] | None = None,
) -> dict[str, pd.DataFrame]:
    """The paper-level (primary) reference for every window: pair O/E (pair_oe_by_window.csv),
    the hub test (hub_by_window.csv), the windows' sizes, chains and diagnostics
    (strata_by_window.csv) and the mixing check (mixing_check_by_window.csv). Inputs as
    unit_level_reference (no institution map: the within/between reference is
    institution_block_reference). The tables depend only on the inputs and the spec (not on
    batch); seconds per window go to timings when a dict is given, never into a table."""
    _check_curveball_spec(spec)
    vocab = tuple(vocab)
    strata = paper_level_strata(occ, elig, periods, vocab, code_map)
    refs = [paper_reference(st, vocab, spec, batch, progress) for st in strata]
    if timings is not None:
        timings.update({r.stratum.window: round(r.seconds, 3) for r in refs})
    return paper_level_tables(refs, spec.seed)


def institution_block_reference(
    occ: pd.DataFrame,
    elig: pd.DataFrame,
    periods: pd.DataFrame,
    spec: CurveballSpec,
    institutions: pd.DataFrame,
    vocab: Sequence[str] = DOMAINS,
    code_map: Mapping[str, str] | None = None,
    batch: int = 8,
    progress: Callable[[str, int, int], None] | None = None,
    timings: dict[str, float] | None = None,
) -> dict[str, pd.DataFrame]:
    """The within/between-institutions reference (protocol
    within_between_institutions_reference; run in the final stage after L3): within and between
    pair O/E (pair_oe_by_window.csv), the hub statistics per kind (hub_by_window.csv, added 28
    Nov 2026 for the hub test) and the windows' blocks and chains (strata_by_window.csv).
    institutions: the map (unit_id, institution_id[, pmid]), required."""
    _check_curveball_spec(spec)
    vocab = tuple(vocab)
    strata = block_level_strata(occ, elig, periods, institutions, vocab, code_map)
    refs = [block_reference(st, vocab, spec, batch, progress) for st in strata]
    if timings is not None:
        timings.update({r.stratum.window: round(r.seconds, 3) for r in refs})
    return block_level_tables(refs, spec.seed)


# --------------------------------------------------------------------------------------
# Institution level (build spec section 7, 28 Nov 2026): the block reference's seed, the
# hub test on a group of codes, and a process pool for the windows
# --------------------------------------------------------------------------------------

HUB_TEST_STATISTICS = ("strength", "partner_papers")


def block_spec_from_settings(
    settings: Settings, block_settings: Any, n_permutations: int | None = None
) -> CurveballSpec:
    """The within/between-institutions reference's settings: the paper-level chain's settings
    (burn-in, thinning, samples, windows) with the block seed of
    institution_level.a5_within_between.seed (block_settings: analysis_v2_1.
    institution_level_settings). Refused when the block seed equals the paper-level seed: the
    block chain would then draw the paper-level chain's stream in every window."""
    paper = paper_spec_from_settings(settings, n_permutations)
    seed = _positive(getattr(block_settings, "block_seed", None), "the block reference's seed", 0)
    if seed == paper.seed:
        raise GuardError(
            f"The block reference's seed {seed} equals the paper-level seed; it would draw the "
            "paper-level chain's stream in every window."
        )
    spec = replace(paper, seed=seed)
    _check_curveball_spec(spec)
    return spec


def merged_vocab(
    codes: Sequence[str], label: str, vocab: Sequence[str] = DOMAINS
) -> tuple[dict[str, str], tuple[str, ...]]:
    """A code map that runs a group of codes as one label (a5 hub_test: "a group is run as one
    label through a code map"): the group's codes take label, every other code stays itself. The
    vocabulary keeps the codes' order, the label at its first code's place."""
    codes = tuple(codes)
    vocab = tuple(vocab)
    if not codes or len(set(codes)) != len(codes) or not set(codes) <= set(vocab):
        raise GuardError(f"A hub group needs distinct codes of the vocabulary: {codes}.")
    if label in vocab and codes != (label,):
        raise GuardError(f"The group label {label!r} is also a code.")
    cmap = {c: (label if c in codes else c) for c in vocab}
    out: list[str] = []
    for c in vocab:
        if cmap[c] not in out:
            out.append(cmap[c])
    return cmap, tuple(out)


def v1_group_codes(crosswalk_codes: Mapping[str, Any], v1_label: str) -> tuple[str, ...]:
    """The V01-V22 codes the signed-off crosswalk's code table sends to one v1 label (the hub
    check on v1 General Clinical Medicine). The text branches (V10 dentistry, V23) are unit-level
    and are not part of a code map."""
    out = tuple(c for c in DOMAINS if crosswalk_codes.get(c) == v1_label)
    if not out:
        raise GuardError(f"No V01-V22 code maps to {v1_label!r} in the crosswalk.")
    return out


def run_pool(
    tasks: Sequence[tuple[Callable[..., Any], tuple]],
    workers: int = 1,
    cost: Sequence[float] | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> list[Any]:
    """Run (function, args) tasks, in a spawn process pool when workers > 1, and return their
    results in task order. Each task seeds its own stream (the window's key), so results do not
    depend on the number of workers or on the order tasks run in. cost: an estimate per task;
    the costliest are submitted first. Functions must be module-level ones of an importable
    module (this module's references, network_v2_1.subsample_draws)."""
    n = len(tasks)
    out: list[Any] = [None] * n
    if workers <= 1 or n <= 1:
        for i, (fn, args) in enumerate(tasks):
            out[i] = fn(*args)
            if progress is not None:
                progress(i + 1, n)
        return out
    order = sorted(range(n), key=lambda i: -(cost[i] if cost is not None else 0.0))
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=int(workers), mp_context=ctx) as ex:
        futures = {i: ex.submit(tasks[i][0], *tasks[i][1]) for i in order}
        for done, i in enumerate(order, start=1):
            out[i] = futures[i].result()
            if progress is not None:
                progress(done, n)
    return out


def hub_test_rows(
    hub: pd.DataFrame,
    label: str,
    periods: Sequence[str],
    pooled: str,
    definition: str,
    role: str,
    min_periods: int = 4,
) -> pd.DataFrame:
    """The a5 hub rule for one label (a code, or a group run as one label), per reference and
    kind of a hub table: a hub beyond its prevalence when its observed strength and partner
    papers both lie above the null band (above the 97.5th percentile) in the pooled window and in
    at least min_periods of the periods; the principal hub when it also ranks first by observed
    strength in every period. A kind without partner papers has no test (defined false)."""
    rows = []
    h = hub.loc[hub["domain"].astype(str).eq(label)].copy()
    h["window"] = h["window"].astype(str)
    for (ref, kind), g in h.groupby(["reference", "kind"], sort=False):

        def above(window: str, g: pd.DataFrame = g) -> bool | None:
            sub = g.loc[g["window"].eq(window)].set_index("statistic")
            if not all(st in sub.index for st in HUB_TEST_STATISTICS):
                return None
            return bool(
                all(
                    float(sub.loc[st, "observed"]) > float(sub.loc[st, "perm_p975"])
                    for st in HUB_TEST_STATISTICS
                )
            )

        pooled_above = above(pooled)
        per = [above(str(w)) for w in periods]
        defined = pooled_above is not None and all(v is not None for v in per)
        strength = g.loc[g["statistic"].eq("strength")].set_index("window")["rank_observed"]
        first = [strength.get(str(w)) == 1 for w in periods]
        n_above = sum(bool(v) for v in per)
        is_hub = bool(defined and pooled_above and n_above >= min_periods)
        rows.append(
            {
                "definition": definition,
                "role": role,
                "label": label,
                "reference": ref,
                "kind": kind,
                "defined": defined,
                "pooled_window": pooled,
                "pooled_above_band_both": pooled_above,
                "n_periods": len(per),
                "n_periods_above_band_both": n_above,
                "min_periods": min_periods,
                "hub_beyond_prevalence": is_hub,
                "n_periods_ranked_first_by_strength": int(sum(first)),
                "principal_hub": bool(is_hub and all(first)),
                "rule": (
                    "observed strength and partner papers both above the 97.5th null percentile "
                    f"in the pooled window and in at least {min_periods} of {len(per)} periods; "
                    "principal: also first by observed strength in every period"
                ),
            }
        )
    return pd.DataFrame(rows)
