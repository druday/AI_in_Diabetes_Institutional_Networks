"""Plan steps L3, L8 and L9: the checks. Opus 5.5 reads every check item; Uday checks 50 of each.

Uday decided (27 Nov 2026, 11:25 CST; docs/revision/TASKS.md, config/institutions_l3b_v2_1.yaml
block checks): "Opus reads the 300 institution assignments, 200 country labels and 200 funder
labels; Uday checks a random 50 of each" (a deviation from the plan's hand checks). The settings
of this step are config/checks_v2_1.yaml; the L3 items, verdicts, strata and overall rule are
local_resolution.validation of config/institutions_l3b_v2_1.yaml.

This module holds the rules; scripts/revision/checks_v2_1.py runs them and
scripts/revision/checks_page.py builds Uday's page. Nothing here calls a model or the network:
the reader's calls go through local_institutions.run_reading with the runner the script passes.

    the country draw      country_draw, country_items (simple random over every unit)
    the reader's items    institution_items (with the merge and split lists), funder_items
    the reader            reader_batches, render_message, answer_schema, validate_answers,
                          CheckSpec (a local_institutions.ReadingSpec for the check sets)
    the blinding          blinding_problems (no route, method, flag, ID or verdict shown)
    Uday's page           page_items, store_document; read_page_answers (the import)
    the scoring           wilson_p, share, weighted_overall, agreement, score_* functions
    the settings          check_settings, PHRASES (a test holds the same table as a literal)
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ai_diabetology import funding_v2 as fv
from ai_diabetology import geography_v2 as geo
from ai_diabetology import labeling_v2, ror
from ai_diabetology import local_institutions as li
from ai_diabetology import ror_pass2 as rp

ROOT = Path(__file__).resolve().parents[2]
GuardError = li.GuardError

SETS = ("institution", "country", "funder")
# The sets Uday checks by hand (decision.lean_path, 28 Nov 2026): the institution items only.
HUMAN_SETS = ("institution",)
# Uday answers the assignment question only (28 Nov 2026, about 10:15 CST: "First question
# only"): his merge and split answers are optional, and the merge and duplicate checks are left
# out of the report (Opus's estimates stay in results.json, unreported).
MERGE_SPLIT_REPORTED = False
PROMPT_FILES = {s: f"config/prompts/checks_{s}_system.md" for s in SETS}
VERDICTS: dict[str, tuple[str, ...]] = {
    # institution: decided, local_resolution.validation.verdicts
    "institution": ("correct", "wrong_level", "wrong_institution", "unsure"),
    "country": ("correct", "wrong_country", "should_be_none_or_ambiguous", "unsure"),
    "funder": ("correct", "wrong_category", "unsure"),
}
MERGE_VERDICTS = ("all_same", "some_differ", "none_listed", "unsure")
SPLIT_VERDICTS = ("no_duplicate", "duplicate", "none_listed", "unsure")
FUNDER_CATEGORIES = tuple(fv.CATEGORIES)
NO_COUNTRY, AMBIGUOUS = "none", "ambiguous"
MODEL = "claude-opus-5-5"
EFFORT = "high"
BATCH_SIZE = 25
CONCURRENCY = 4
READ_SEEDS = {"institution": 20261246, "country": 20261247, "funder": 20261248}
CONTEXT_SEED = 20261245
N_OTHER_UNITS = 5
N_SIMILAR = 5
COUNTRY_UNITS = 61610
STRATA = tuple(li.VALIDATION_STRATA)  # first_round, offline_ror, local
BOOT_RESAMPLES, BOOT_SEED = 2000, 20261126  # as the L6 audit and L7 (l7_rater_agreement)
TARGET_L3 = 0.95  # plan L3, proposed
ITEM_PREFIX = {"institution": "v", "country": "c", "funder": "f"}
PAGE_PREFIX = {"institution": "I", "country": "C", "funder": "F"}
BATCH_PREFIX = {"institution": "ib", "country": "cb", "funder": "fb"}
RATER = "A"
ANSWER_FIELDS: dict[str, list[str]] = {
    "institution": [
        "id",
        "text_start",
        "verdict",
        "right_institution",
        "merge_verdict",
        "merge_items",
        "split_verdict",
        "split_items",
        "reason",
    ],
    "country": ["id", "text_start", "verdict", "reader_label", "reason"],
    "funder": ["id", "text_start", "verdict", "reader_category", "reason"],
}
# The fields of a reader item each set shows (besides the text, which every set shows first).
SHOWN: dict[str, tuple[str, ...]] = {
    "institution": (
        "text",
        "institution_name",
        "country_code",
        "city",
        "types",
        "parent_names",
        "others",
        "similar",
    ),
    "country": ("text", "label", "label_shown"),
    "funder": ("text", "grants", "category"),
}
COUNTRY = re.compile(r"^[A-Z]{2}$")
LOC_ID = re.compile(r"LOC-[0-9a-f]{10}")
VALIDATION_STRATA = {"first_round": 100, "offline_ror": 100, "local": 100}  # decided
DOMINANT_SHARE = 0.9  # kappa is named uninformative at or above this share of one verdict


# --------------------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------------------

# The phrases each block of config/checks_v2_1.yaml must hold (lower case, whitespace collapsed):
# each names a rule this code implements, so a text and its code cannot part silently. A test
# holds the same table as a literal (test_phrases_are_the_literal_table).
SPECIFIED = "specified 28 nov 2026, before any check reading"
PHRASES: dict[str, tuple[str, ...]] = {
    "decision.status": ("decided",),
    "decision.words": (
        "opus reads the 300 institution assignments, 200 country labels and 200 funder labels; "
        "uday checks a random 50 of each",
        "please plan, random 50 human checks of ai outputs, only opus, best performance by ai",
    ),
    "decision.record": ("docs/revision/tasks.md", "11:25 cst", "block checks"),
    "draws.status": ("decided",),
    "draws.country": ("n 200, seed 20261229, human_n 50, human_seed 20261230",),
    "draws.funder": ("n 200, seed 20261231, human_n 50, human_seed 20261232",),
    "country_draw.status": (SPECIFIED,),
    "country_draw.population": ("simple random over all 61,610 units", "every status included"),
    "country_draw.method": (
        "default_rng(20261229).choice of 200",
        "default_rng(20261230) .choice of 50",
        "items c001 to c200",
        "human items h01 to h50",
    ),
    "reader.status": (SPECIFIED,),
    "reader.call": (
        "--model claude-opus-5-5",
        "--effort high",
        '--tools ""',
        "--json-schema",
        "--max-budget-usd",
        "sign-in and billing checks",
    ),
    "reader.batches": ("ceil(n / 25)", "first 30 characters"),
    "reader.alignment": (
        "first 40 characters",
        "at least 30 characters",
        "the first grant for funders",
    ),
    "reader.retries": (
        "run again once",
        "more than 1% of a set's batches fail twice",
        "usage limit",
        "60, 120, 300, 600 and 900 seconds",
    ),
    "reader.model_check": ("claude-opus-5-5 is among the models", "no web search or web fetch"),
    "reader.masking": (
        "local_institutions.mask_text",
        "re-masking changes 1 of the 300",
        "corresponding author:",
        "an international phone number",
        "is never sent",
    ),
    "institution.status": ("decided where local_resolution.validation decides", SPECIFIED),
    "institution.verdicts": ("local_resolution.validation.verdicts",),
    "institution.false_merges": (
        "up to 5 other units under the same institution id",
        "seed 20261245",
        "all_same, some_differ, none_listed, unsure",
        "local-route items with some_differ",
    ),
    "institution.false_splits": (
        "up to 5 similar names",
        "hold at least one unit",
        "token-set jaccard",
        "every name of the assigned record",
        "no_duplicate, duplicate, none_listed, unsure",
        "by name and city only",
        "by the kind of its pair (local with ror, local with local, ror with ror)",
    ),
    "institution.blind": (
        "shown for every item alike",
        "partly reveal the kind of id",
        "limits_of_the_l3_check",
    ),
    "country.status": (SPECIFIED,),
    "country.items": ("never the source, the rule, the evidence",),
    "country.verdict_meaning": (
        "no country and ambiguous count as one label",
        "should_be_none_or_ambiguous counts as correct",
    ),
    "country.rules": ("a territory named before its sovereign", "every decided usual reading"),
    "funder.status": (SPECIFIED,),
    "funder.items": ("never the matched agencies",),
    "funder.verdict_meaning": ("us non-federal funders included",),
    "human.status": (SPECIFIED,),
    "human.page": ("page items i01 to i50", "human_seed 20261232", "not shown"),
    "human.shows": ("the numbers or letters of the units or names",),
    "human.store": ("checks/rater_a", "answers/a-<item>"),
    "human.import": (
        "saved after the page was built",
        "every item has a verdict",
        "the units or names it picks",
    ),
    "human.use": (
        "uday's verdict stands for that item",
        "opus alone, and opus with uday's verdicts on his 50",
    ),
    "scoring.status": (SPECIFIED,),
    "scoring.correct_share": ("unsure counts as not correct", "wilson 95% interval"),
    "scoring.institution": (
        "weighted by each route's share of units",
        "korn and graubard",
        "capped at the 300 items",
    ),
    "scoring.false_merges": (
        "over all 100 local-route items",
        "unsure merges counted as merges",
    ),
    "scoring.false_splits": (
        "unsure counted as duplicate",
        "by the kind of its pair",
        "holds no unit is reported apart",
    ),
    "scoring.human": (
        "2,000 resamples, seed 20261126",
        "cohen's kappa",
        "gwet's ac1",
        "90% or more",
        "on the items whose list is shown",
    ),
    "scoring.limits": ("types: (none)", "by route"),
    "scoring.gates": (
        "at least 95% correct",
        "point estimate",
        "with uday's verdicts in place on his 50",
        "named plainly",
    ),
}
# The level rules of the institution check, word for word in both institution.verdict_meaning
# and the prompt's rule 7 and wrong_level line (lower case, whitespace collapsed): the decided
# rules r1 and r3 of config/institutions_v2_1.yaml and rules 3 to 5 of the L3 readings, made one
# (review of the checks build, F1: the prompt's rule 7 said a campus's university is correct,
# its wrong_level line that a parent is wrong_level; specified 28 Nov 2026, before any check
# reading).
RULE_PHRASES: tuple[str, ...] = (
    "a school, faculty, college, campus, center, institute or system member that has its own "
    "registry record with a parent is its own institution",
    "for a school, faculty or college, its university is also correct (rule 4)",
    "for a center or institute inside a university or hospital, its host is also correct (rule 3)",
    "for a campus, a branch or a system member, its system or main record is not (rule 5): that "
    "is wrong_level",
    "a system, network or main record where the text names a campus, branch or member of it",
)
# The territory sentence of the country prompt's rule 3 (geography_v2.TERRITORY_OF: a territory
# written just before its sovereign takes the territory's code; drawn items c147 and c152 read
# "..., Hong Kong, China (Hong Kong), ..." and "..., Hong Kong, Hong Kong SAR, China").
TERRITORY_PHRASE = (
    'a territory named before its sovereign ("hong kong, china", "taiwan, republic of china", '
    '"san juan, puerto rico, usa") takes the territory\'s code.'
)


def usual_readings_sentence() -> str:
    """The country prompt's sentence of the decided usual readings, from
    geography_v2.AMBIGUOUS_NAMES (l8_countries.py SETTINGS usual_readings): every name with a
    usual reading, grouped by its country."""
    by: dict[str, list[str]] = defaultdict(list)
    for name, (_, usual, _) in geo.AMBIGUOUS_NAMES.items():
        if usual:
            by[usual].append(name)

    def join(names: list[str]) -> str:
        names = sorted(names)
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]

    parts = [
        f"{join(by[c])}: {country_name(c)} ({c})" for c in sorted(by, key=lambda c: country_name(c))
    ]
    return (
        "A few such names have a usual reading, used when nothing else settles them: "
        + "; ".join(parts)
        + ". The others stay ambiguous when nothing settles them."
    )


def _plain(text: str) -> str:
    return " ".join(str(text).replace("`", "").split()).casefold()


def prompt_problems(check_set: str, prompt: str) -> list[str]:
    """What a set's prompt must hold besides its own words: the institution prompt the level
    rules word for word (RULE_PHRASES), the country prompt every decided usual reading and the
    territory sentence."""
    text = _plain(prompt)
    if check_set == "institution":
        return [f"the institution prompt does not say {p!r}" for p in RULE_PHRASES if p not in text]
    if check_set == "country":
        out = []
        if _plain(usual_readings_sentence()) not in text:
            out.append("the country prompt does not list every decided usual reading")
        if TERRITORY_PHRASE not in text:
            out.append("the country prompt lacks the territory sentence")
        return out
    return []


def setting_text(cfg: Mapping[str, Any], path: str) -> str:
    v: Any = cfg
    for k in path.split("."):
        v = v.get(k) if isinstance(v, Mapping) else None
    if isinstance(v, list | tuple):
        v = " ".join(str(x) for x in v)
    elif isinstance(v, Mapping):
        v = " ".join(f"{k} {x}" for k, x in v.items())
    return " ".join(str(v or "").split()).casefold()


def check_settings(cfg: Mapping[str, Any], l3b: Mapping[str, Any]) -> dict[str, Any]:
    """The decided and specified settings as this code reads them; refuses a file that differs
    from what the code implements (PHRASES, the numbers, the verdict lists) or from the decided
    draws and verdicts of config/institutions_l3b_v2_1.yaml."""
    problems = []
    if cfg.get("status") != "decided":
        problems.append(f"status {cfg.get('status')!r}, not decided")
    for path, phrases in PHRASES.items():
        text = setting_text(cfg, path)
        problems += [f"{path} does not say {p!r}" for p in phrases if p not in text]
    r = cfg.get("reader") or {}
    if r.get("model") != MODEL or (l3b.get("checks") or {}).get("reader_model") != MODEL:
        problems.append("the reader model is not claude-opus-5-5 in both settings files")
    if str(r.get("tools")) != "none" or r.get("effort") != EFFORT:
        problems.append("reader tools or effort")
    if r.get("interface") != "claude_code_cli" or r.get("billing") != "subscription":
        problems.append("reader interface or billing")
    if int(r.get("batch_size", 0)) != BATCH_SIZE or int(r.get("concurrency", 0)) != CONCURRENCY:
        problems.append("reader batch_size or concurrency")
    if {k: int(v) for k, v in (r.get("seeds") or {}).items()} != READ_SEEDS:
        problems.append(f"reader seeds, expected {READ_SEEDS}")
    for s in ("country", "funder"):
        got = tuple((cfg.get(s) or {}).get("verdicts") or ())
        if got != VERDICTS[s]:
            problems.append(f"{s}.verdicts {got}, expected {VERDICTS[s]}")
    if tuple((cfg.get("funder") or {}).get("categories") or ()) != FUNDER_CATEGORIES:
        problems.append("funder.categories are not the funder rule's")
    meaning = setting_text(cfg, "institution.verdict_meaning")
    problems += [
        f"institution.verdict_meaning does not say {p!r}" for p in RULE_PHRASES if p not in meaning
    ]
    v = (l3b.get("local_resolution") or {}).get("validation") or {}
    if tuple(v.get("verdicts") or ()) != VERDICTS["institution"]:
        problems.append("local_resolution.validation.verdicts differ from the code's")
    strata = v.get("strata")
    if (
        not isinstance(strata, Mapping)
        or tuple(strata) != STRATA
        or {str(k): int(x) for k, x in strata.items()} != VALIDATION_STRATA
        or int(v.get("n", 0)) != 300
    ):
        problems.append(f"local_resolution.validation strata or n, expected {VALIDATION_STRATA}")
    if int(v.get("human_n", 0)) != 50:
        problems.append("local_resolution.validation.human_n")
    split = v.get("human_split")
    if not isinstance(split, Mapping) or {
        str(k): int(x) for k, x in split.items()
    } != li.human_split(50, STRATA):
        problems.append(
            f"local_resolution.validation.human_split, expected {li.human_split(50, STRATA)}"
        )
    checks = l3b.get("checks") or {}
    want = {
        "countries": {"n": 200, "seed": 20261229, "human_n": 50, "human_seed": 20261230},
        "funders": {"n": 200, "seed": 20261231, "human_n": 50, "human_seed": 20261232},
    }
    for k, w in want.items():
        got = {x: int(y) for x, y in (checks.get(k) or {}).items()}
        if got != w:
            problems.append(f"checks.{k} {got}, expected {w}")
    seeds = [*READ_SEEDS.values(), CONTEXT_SEED, *(w["seed"] for w in want.values())]
    if len(set(seeds)) != len(seeds):
        problems.append("the seeds are not distinct")
    if problems:
        raise GuardError("config/checks_v2_1.yaml differs from the code: " + "; ".join(problems))
    return {
        "model": MODEL,
        "effort": EFFORT,
        "batch_size": BATCH_SIZE,
        "concurrency": CONCURRENCY,
        "seeds": dict(READ_SEEDS),
        "countries": want["countries"],
        "funders": want["funders"],
        "validation": {
            "strata": {str(k): int(x) for k, x in v["strata"].items()},
            "human_split": {str(k): int(x) for k, x in (v.get("human_split") or {}).items()},
            "verdicts": list(v["verdicts"]),
        },
    }


# --------------------------------------------------------------------------------------
# Masking
# --------------------------------------------------------------------------------------


# What local_institutions.mask_text leaves, found in the texts this step sends (review of the
# checks build, F2; specified 28 Nov 2026, before any check reading): an international phone
# number with no "Tel" before it (unit u60999045d284, "..., Hong Kong, China (Hong Kong), +(852)
# 3442 8868"; 5 of the 61,610 units), a name after "Corresponding author:", "Correspondence
# to:" or "Contact:" (uc10e25457a26, "... Hebei, China. Corresponding author: Mei Jianqiang";
# 15 units, one of them among the 300 L3 items), and an initial L3 left before its [name]
# (u2236f121a94a, "K.[name] is an internal medicine house officer"): 21 units in all. "(i +
# 12)" in a name (u453db80f3055) is no phone number: a number needs 7 digits.
_INTL_PHONE = re.compile(r"(?<![\w+])\+\s?\(?\d[\d\s()./\-]{5,}\d")
_CONTACT_INTRO = (
    r"(?i:corresponding\s+authors?|correspondence(?:\s+to)?|address\s+for\s+correspondence|"
    r"contact(?:\s+author)?|reprints?(?:\s+requests?)?(?:\s+to)?)"
)
_NAME_TOKEN = r"(?:(?:[A-Z]\.)+|[A-Z][\w'\-]*\.?)"
_CONTACT_NAME = re.compile(
    r"\b(" + _CONTACT_INTRO + r"\s*:\s*)"
    r"((?:(?:Dr|Prof|Professor|Mr|Ms|Mrs)\.?\s+)?"
    + _NAME_TOKEN
    + r"(?:\s+"
    + _NAME_TOKEN
    + r"){0,4})"
)
_INITIAL_BEFORE_NAME = re.compile(r"\b(?:[A-Z]\.\s*)+\[name\]")
MIN_PHONE_DIGITS = 7


def _phones(text: str) -> list[str]:
    return [
        m.group(0)
        for m in _INTL_PHONE.finditer(text)
        if sum(c.isdigit() for c in m.group(0)) >= MIN_PHONE_DIGITS
    ]


def mask(text: Any, pattern: re.Pattern[str]) -> str:
    """The text as the L3 readings masked it (local_institutions.mask_text), then what that
    leaves: an international phone number ([phone]), a name after a contact word ([name], unless
    it holds an organization term), an initial before [name]. Refused when any of these is left
    (personal_leftovers)."""
    t = li.mask_text(text, pattern)[0]
    for p in _phones(t):
        t = t.replace(p, "[phone]")
    t = _CONTACT_NAME.sub(
        lambda m: m.group(0) if pattern.search(m.group(2)) else f"{m.group(1)}[name]", t
    )
    t = _INITIAL_BEFORE_NAME.sub("[name]", t)
    t = re.sub(r"[ \t]{2,}", " ", t).strip()
    left = personal_leftovers(t)
    if left:
        raise GuardError(f"A masked text still holds {left[0]}. Nothing is written.")
    return t


def personal_leftovers(text: str) -> list[str]:
    """What no text sent or shown may hold: an e-mail address, an international phone number, a
    name after a contact word, an initial before [name]. Without the organization-term pattern
    (the send guard): a contact word followed by anything but [name] counts."""
    out = ["an e-mail address"] if ror.has_email(text) else []
    out += [f"a phone number ({len(_phones(text))})"] if _phones(text) else []
    if _CONTACT_NAME.search(text):
        out.append("a name after a contact word")
    if _INITIAL_BEFORE_NAME.search(text):
        out.append("an initial before [name]")
    return out


# --------------------------------------------------------------------------------------
# The country draw (L8)
# --------------------------------------------------------------------------------------


def country_draw(
    table: pd.DataFrame, n: int, seed: int, human_n: int, human_seed: int
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Simple random over every unit (every status): the unit IDs sorted, n drawn without
    replacement with default_rng(seed), in unit ID order, then shuffled with the same generator
    (items c001...). The human check: human_n of them drawn with default_rng(human_seed) from the
    drawn units sorted by unit ID, then shuffled (h01...). As local_institutions.validation_draw,
    without strata."""
    if not table["unit_id"].is_unique:
        raise GuardError("The country table holds a unit twice.")
    pool = table.sort_values("unit_id").reset_index(drop=True)
    if n > len(pool):
        raise GuardError(f"Cannot draw {n} units from {len(pool)}.")
    rng = np.random.default_rng(int(seed))
    drawn = pool.iloc[sorted(rng.choice(len(pool), size=int(n), replace=False))]
    drawn = drawn.iloc[rng.permutation(len(drawn))].reset_index(drop=True)
    drawn.insert(0, "item", [f"c{i:03d}" for i in range(1, len(drawn) + 1)])
    hrng = np.random.default_rng(int(human_seed))
    hpool = drawn.sort_values("unit_id").reset_index(drop=True)
    human = hpool.iloc[sorted(hrng.choice(len(hpool), size=int(human_n), replace=False))]
    human = human.iloc[hrng.permutation(len(human))].reset_index(drop=True)
    human.insert(1, "human_item", [f"h{i:02d}" for i in range(1, len(human) + 1)])
    return drawn, human


def country_name(code: str) -> str:
    return geo.COUNTRY_NAME.get(code, code)


def country_label(status: Any, code: Any, readings: Any) -> tuple[str, str]:
    """(the label, the label as shown): the country's name and ISO code; "no country" for the
    status none; "ambiguous" with the countries the text leaves open. Never the source, the
    rule or the evidence."""
    status = str(status)
    if status == "resolved":
        c = str(code or "")
        if not COUNTRY.match(c):
            raise GuardError(f"A resolved unit without an ISO code ({c!r}).")
        return c, f"{country_name(c)} ({c})"
    if status == "none":
        return NO_COUNTRY, "no country"
    if status == "ambiguous":
        open_ = [c for c in str(readings or "").split("|") if c]
        shown = ", ".join(f"{country_name(c)} ({c})" for c in open_)
        return AMBIGUOUS, f"ambiguous (the text leaves open: {shown})" if shown else "ambiguous"
    raise GuardError(f"Unknown country status {status!r}.")


def country_items(drawn: pd.DataFrame, texts: Mapping[str, str]) -> list[dict[str, Any]]:
    """The blind country items: item, the masked unit text, the label and how it is shown."""
    out = []
    for r in drawn.to_dict("records"):
        label, shown = country_label(r["status"], r["country_code"], r.get("text_readings"))
        out.append(
            {"item": r["item"], "text": texts[r["unit_id"]], "label": label, "label_shown": shown}
        )
    return out


# --------------------------------------------------------------------------------------
# The funder items (L9)
# --------------------------------------------------------------------------------------


def funder_human_order(pmids: Iterable[int], human_n: int, human_seed: int) -> list[int]:
    """The order in which l9_funders.draw gives the human check's PMIDs: a pandas sample of the
    sorted sample with human_seed (l9_funders keeps them as a set; the order is re-derived)."""
    pool = sorted(int(p) for p in pmids)
    s = pd.Series(pool).sample(n=int(human_n), random_state=int(human_seed), replace=False)
    return [int(x) for x in s]


def funder_items(
    check_items: Sequence[Mapping[str, Any]], pattern: re.Pattern[str]
) -> list[dict[str, Any]]:
    """The blind funder items: item f001..., the grants as the rule reads them (one entry per
    line, masked), the first grant as the text the reader copies, and the assigned category.
    Never the matched or rejected agencies, the rule's decision, the awards or the detail."""
    out = []
    for i, it in enumerate(check_items, start=1):
        if int(it["item"]) != i:
            raise GuardError("The funder check items are not numbered 1..n in order.")
        grants = [mask(e["text"], pattern) for e in it["entries"]]
        if not grants or not all(grants):
            raise GuardError(f"Funder item {i} has no grant text.")
        if it["category"] not in FUNDER_CATEGORIES:
            raise GuardError(f"Funder item {i}: unknown category {it['category']!r}.")
        out.append(
            {
                "item": f"f{i:03d}",
                "text": grants[0],
                "grants": grants,
                "category": str(it["category"]),
            }
        )
    return out


# --------------------------------------------------------------------------------------
# The institution items (L3): the decided blind items with the merge and split lists
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class NameEntry:
    id: str
    name: str
    city: str
    names: tuple[frozenset[str], ...]


def generic_words(organization_terms: Iterable[str]) -> frozenset[str]:
    """Words that never make two names similar: the organization terms, the code's generic
    words and the function words, normalized."""
    fn = {li.normalize(w) for w in rp.FUNCTION_WORDS} - {""}
    return li.term_words(organization_terms) | li.GENERIC_WORDS | frozenset(fn)


def name_tokens(name: Any) -> frozenset[str]:
    return frozenset(li.normalize(name).split())


class NameIndex:
    """Every active ROR record of the dump (by any of its ror_display, label and alias names)
    and every local ID of the registry, by country, with an inverted index of their words, and
    every entry's names by its ID (names_by_id)."""

    def __init__(self, dump: Mapping[str, Mapping[str, Any]], registry: pd.DataFrame) -> None:
        self.entries: dict[str, list[NameEntry]] = defaultdict(list)
        self.words: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
        self.names_by_id: dict[str, tuple[str, ...]] = {}
        for rid in sorted(dump):
            rec = dump[rid]
            if rec.get("status") != "active":
                continue
            f = ror.org_fields(rec)
            names = [
                str(n.get("value") or "")
                for n in rec.get("names") or []
                if set(n.get("types") or []) & li.INDEXED_NAME_TYPES
            ]
            self._add(f["country_code"], rid, f["ror_name"], f["city"], names)
        for r in registry.sort_values("local_id").to_dict("records"):
            name = str(r["institution_name"] or "")
            self._add(
                str(r["country_code"] or ""), str(r["local_id"]), name, str(r["city"] or ""), []
            )

    def _add(self, cc: str, eid: str, name: str, city: str, names: list[str]) -> None:
        self.names_by_id[eid] = tuple(dict.fromkeys(x for x in [name, *names] if x))
        sets = tuple(sorted({name_tokens(x) for x in [name, *names]} - {frozenset()}, key=sorted))
        if not cc or not sets:
            return
        lst = self.entries[cc]
        lst.append(NameEntry(eid, name, city, sets))
        for w in sorted(set().union(*sets)):
            self.words[cc][w].append(len(lst) - 1)

    def similar(
        self,
        names: str | Sequence[str],
        cc: str,
        own_id: str,
        generic: frozenset[str],
        n: int,
        keep: Collection[str] | None = None,
    ) -> list[tuple[NameEntry, float]]:
        """Up to n entries of the country, own_id left out (and, with `keep`, only the IDs in
        it), ranked by the best token-set Jaccard over every pair of a query name and an entry
        name that share a word that is not generic (then name, then ID). `names`: one name, or
        every name of the assigned record (review of the checks build, RD3: "Universities of
        Montpellier" is 0.2 from "Université de Montpellier", 0.5 from its alias "University of
        Montpellier")."""
        queries = [name_tokens(x) for x in ([names] if isinstance(names, str) else names)]
        queries = [q for q in dict.fromkeys(queries) if q - generic]
        if not queries or cc not in self.entries:
            return []
        scored = []
        cand = {i for q in queries for w in q - generic for i in self.words[cc].get(w, ())}
        for i in sorted(cand):
            e = self.entries[cc][i]
            if e.id == own_id or (keep is not None and e.id not in keep):
                continue
            best = max(
                (len(q & s) / len(q | s) for q in queries for s in e.names if s & (q - generic)),
                default=0.0,
            )
            if best > 0:
                scored.append((-best, e.name.casefold(), e.id, e))
        scored.sort(key=lambda x: (x[0], x[1], x[2]))
        return [(e, -s) for s, _, _, e in scored[:n]]


def other_units(
    item_units: Sequence[tuple[str, str, str]],
    table: pd.DataFrame,
    n: int,
    seed: int,
) -> dict[str, list[str]]:
    """For each (item, unit, institution ID) in item order, up to n other units under the same
    institution ID, drawn with one default_rng(seed) from those units sorted by unit ID, in unit
    ID order."""
    by_id: dict[str, list[str]] = defaultdict(list)
    t = table.loc[table["institution_id"].notna(), ["unit_id", "institution_id"]]
    for u, iid in sorted(zip(t["unit_id"], t["institution_id"], strict=True)):
        by_id[str(iid)].append(str(u))
    rng = np.random.default_rng(int(seed))
    out = {}
    for item, unit, iid in item_units:
        pool = [u for u in by_id.get(str(iid), []) if u != unit]
        k = min(int(n), len(pool))
        picks = sorted(rng.choice(len(pool), size=k, replace=False)) if k else []
        out[item] = [pool[i] for i in picks]
    return out


def id_kind(institution_id: Any) -> str:
    """local for a local ID (LOC-...), ror for a ROR ID."""
    return "local" if LOC_ID.fullmatch(str(institution_id)) else "ror"


def units_by_id(table: pd.DataFrame) -> dict[str, int]:
    """How many units each institution ID holds (unit_institution_all.parquet)."""
    t = table.loc[table["institution_id"].notna(), "institution_id"].astype(str)
    return {str(k): int(v) for k, v in t.value_counts().items()}


def institution_items(
    blind: Sequence[Mapping[str, Any]],
    key: pd.DataFrame,
    table: pd.DataFrame,
    raw_texts: Mapping[str, str],
    index: NameIndex,
    pattern: re.Pattern[str],
    generic: frozenset[str],
    n_other: int = N_OTHER_UNITS,
    n_similar: int = N_SIMILAR,
    seed: int = CONTEXT_SEED,
) -> tuple[list[dict[str, Any]], pd.DataFrame, int]:
    """The reader's institution items: the decided blind fields (the text masked again: 1 of
    the 300 changes), up to n_other other units under the same institution ID (masked) and up
    to n_similar similar names of the country (name and city) among the IDs that hold at least
    one unit of `table`, queried with every name of the assigned record. Returns (items, the
    context key: which units and IDs were listed, with each listed ID's kind and units, never
    shown; how many texts re-masking changed)."""
    k = key.set_index("item")
    order = [str(b["item"]) for b in blind]
    if set(order) != set(k.index) or len(order) != len(k):
        raise GuardError("The key does not cover the blind items once each.")
    units = [(i, str(k.at[i, "unit_id"]), str(k.at[i, "institution_id"])) for i in order]
    others = other_units(units, table, n_other, seed)
    held = units_by_id(table)
    items, rows, changed = [], [], 0
    for b, (item, unit, iid) in zip(blind, units, strict=True):
        text = mask(b["unit_text"], pattern)
        changed += text != b["unit_text"]
        queries = [str(b["institution_name"] or ""), *index.names_by_id.get(iid, ())]
        sim = index.similar(
            queries, str(b["country_code"] or ""), iid, generic, n_similar, keep=held
        )
        items.append(
            {
                "item": item,
                "text": text,
                "institution_name": str(b["institution_name"] or ""),
                "country_code": str(b["country_code"] or ""),
                "city": str(b["city"] or ""),
                "types": str(b["types"] or ""),
                "parent_names": str(b["parent_names"] or ""),
                "others": [mask(raw_texts[u], pattern) for u in others[item]],
                "similar": [{"name": e.name, "city": e.city} for e, _ in sim],
            }
        )
        rows.append(
            {
                "item": item,
                "unit_id": unit,
                "other_unit_ids": json.dumps(others[item]),
                "similar_ids": json.dumps([e.id for e, _ in sim]),
                "similar_scores": json.dumps([round(s, 4) for _, s in sim]),
                "similar_kinds": json.dumps([id_kind(e.id) for e, _ in sim]),
                "similar_units": json.dumps([held.get(e.id, 0) for e, _ in sim]),
                "id_kind": id_kind(iid),
            }
        )
    return items, pd.DataFrame(rows), int(changed)


# --------------------------------------------------------------------------------------
# The reader: batches, messages, schema, output check
# --------------------------------------------------------------------------------------


def reader_batches(
    check_set: str, items: Sequence[Mapping[str, Any]], seed: int, size: int = BATCH_SIZE
) -> list[dict[str, Any]]:
    """A set's batches: its items in the seeded order dealt so that no two items of a batch share
    their first 30 characters in the alignment form (local_institutions.distinct_batches). Each
    batch item: the in-batch id 1, 2, ..., the item (as unit_id, the field the L3 run code
    saves), and the shown fields. Every message passes the e-mail guard."""
    by = {str(it["item"]): it for it in items}
    if len(by) != len(items):
        raise GuardError(f"{check_set}: an item is listed twice.")
    out = []
    for b in li.distinct_batches(
        list(by),
        int(seed),
        int(size),
        BATCH_PREFIX[check_set],
        lambda i: li.start_key(by[i]["text"]),
    ):
        bitems = [
            {"id": str(k), "unit_id": i, **{f: by[i][f] for f in SHOWN[check_set]}}
            for k, i in enumerate(b["unit_ids"], start=1)
        ]
        render_message(check_set, bitems)
        out.append(
            {"batch_id": b["batch_id"], "set": check_set, "seed": int(seed), "items": bitems}
        )
    return out


def _f(value: Any) -> str:
    s = li.collapse(value)
    return s or "(none)"


def _types(value: Any) -> str:
    return _f(", ".join(t for t in str(value or "").split("|") if t))


def _parents(value: Any) -> str:
    return _f("; ".join(t for t in str(value or "").split("|") if t))


def letters(n: int) -> list[str]:
    return [chr(ord("a") + i) for i in range(n)]


def institution_block(it: Mapping[str, Any]) -> str:
    lines = [
        f"[{it['id']}] {li.collapse(it['text'])}",
        f"assigned institution: {_f(it['institution_name'])} | country: "
        f"{_f(it['country_code'])} | city: {_f(it['city'])} | types: {_types(it['types'])} | "
        f"parents: {_parents(it['parent_names'])}",
    ]
    if it["others"]:
        lines.append("other units under the same institution ID:")
        lines += [f"  ({k}) {li.collapse(t)}" for k, t in enumerate(it["others"], start=1)]
    else:
        lines.append("other units under the same institution ID: (none)")
    if it["similar"]:
        lines.append("similar names in the same country (other institution IDs):")
        lines += [
            f"  ({c}) {_f(s['name'])} | city: {_f(s['city'])}"
            for c, s in zip(letters(len(it["similar"])), it["similar"], strict=True)
        ]
    else:
        lines.append("similar names in the same country (other institution IDs): (none)")
    return "\n".join(lines)


def country_block(it: Mapping[str, Any]) -> str:
    return f"[{it['id']}] {li.collapse(it['text'])}\nassigned country: {it['label_shown']}"


def funder_block(it: Mapping[str, Any]) -> str:
    first, *rest = it["grants"]
    if li.collapse(first) != li.collapse(it["text"]):
        raise GuardError("A funder item's text is not its first grant.")
    lines = [f"[{it['id']}] {li.collapse(first)}", *(f"    {li.collapse(g)}" for g in rest)]
    return "\n".join([*lines, f"assigned category: {it['category']}"])


HEADERS = {
    "institution": "Check these {n} institution assignments. Each block: [item id] the unit text, "
    "the assigned institution, other units under the same institution ID, and similar names in "
    "the same country.",
    "country": "Check these {n} country labels. Each block: [item id] the unit text, then the "
    "assigned country.",
    "funder": "Check these {n} funding categories. Each block: [item id] the grants PubMed "
    "records for one publication, one per line, then the assigned category.",
}
BLOCKS = {"institution": institution_block, "country": country_block, "funder": funder_block}


def render_message(check_set: str, items: Sequence[Mapping[str, Any]]) -> str:
    """One batch's message. Refused when it holds an e-mail address, an international phone
    number, a name after a contact word or an initial before [name] (personal_leftovers):
    nothing is sent."""
    body = "\n\n".join(BLOCKS[check_set](it) for it in items)
    message = HEADERS[check_set].format(n=len(items)) + "\n\n" + body
    left = personal_leftovers(message)
    if left:
        raise GuardError(f"A message to send holds {', '.join(left)}. Nothing was sent.")
    return message


def answer_schema(check_set: str) -> dict[str, Any]:
    """The --json-schema of a set's answers: every field a string, the verdicts as enums."""
    enums = {"verdict": VERDICTS[check_set]}
    if check_set == "institution":
        enums |= {"merge_verdict": MERGE_VERDICTS, "split_verdict": SPLIT_VERDICTS}
    if check_set == "funder":
        enums["reader_category"] = ("", *FUNDER_CATEGORIES)
    props = {
        f: {"type": "string", **({"enum": list(enums[f])} if f in enums else {})}
        for f in ANSWER_FIELDS[check_set]
    }
    item = {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"answers": {"type": "array", "items": item}},
        "required": ["answers"],
        "additionalProperties": False,
    }


def _cover(payload: Any, expected: list[str]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """The answers by item id: each expected id exactly once, no other (as the L3 readings)."""
    if not isinstance(payload, dict) or not isinstance(payload.get("answers"), list):
        return {}, ["no 'answers' list in the output"]
    errors: list[str] = []
    seen: dict[str, dict[str, Any]] = {}
    want = set(expected)
    for rec in payload["answers"]:
        if not isinstance(rec, dict):
            errors.append("an answer is not an object")
            continue
        rid = str(rec.get("id", "")).strip()
        if rid not in want:
            errors.append(f"unexpected id {rid!r}")
        elif rid in seen:
            errors.append(f"duplicate id {rid}")
        else:
            seen[rid] = rec
    missing = [i for i in expected if i not in seen]
    if missing:
        errors.append(f"{len(missing)} ids missing (first: {missing[:5]})")
    return seen, errors


def listed_tokens(value: str) -> list[str]:
    """The numbers or letters an answer lists ("2, 4", "b and d")."""
    return [t for t in re.split(r"[^a-z0-9]+", value.casefold()) if t and t != "and"]


def _list_check(
    verdicts: tuple[str, ...], listed: int, verdict: str, items_text: str, kind: str
) -> list[str]:
    """A merge or split verdict against its list: none_listed exactly when nothing is listed;
    some_differ or duplicate names at least one listed entry, each within the list."""
    name = "merge" if kind == "number" else "split"
    if verdict not in verdicts:
        return [f"{name}_verdict {verdict!r} is not one of {list(verdicts)}"]
    if not listed:
        return [] if verdict == "none_listed" else [f"{name}_verdict must be none_listed"]
    if verdict == "none_listed":
        return [f"{name}_verdict none_listed, but {listed} are listed"]
    if verdict in ("some_differ", "duplicate"):
        allowed = (
            {str(k) for k in range(1, listed + 1)} if kind == "number" else set(letters(listed))
        )
        got = listed_tokens(items_text)
        if not got or any(t not in allowed for t in got):
            return [f"{name}_items {items_text!r} does not list entries 1..{listed}"]
    return []


def _institution_errors(rec: dict[str, Any], it: Mapping[str, Any]) -> list[str]:
    errs = []
    errs += _list_check(
        MERGE_VERDICTS, len(it["others"]), rec["merge_verdict"], rec["merge_items"], "number"
    )
    errs += _list_check(
        SPLIT_VERDICTS, len(it["similar"]), rec["split_verdict"], rec["split_items"], "letter"
    )
    return errs


def _country_errors(rec: dict[str, Any], it: Mapping[str, Any]) -> list[str]:
    v, label = rec["verdict"], it["label"]
    if v == "wrong_country":
        rec["reader_label"] = rec["reader_label"].upper()
        if not COUNTRY.match(rec["reader_label"]):
            return [f"reader_label {rec['reader_label']!r} is not an ISO alpha-2 code"]
        if rec["reader_label"] == label:
            return ["wrong_country gives the assigned country"]
    if v == "should_be_none_or_ambiguous":
        rec["reader_label"] = rec["reader_label"].casefold()
        if rec["reader_label"] not in ("", NO_COUNTRY, AMBIGUOUS):
            return [f"reader_label {rec['reader_label']!r} is not none or ambiguous"]
    return []


def _funder_errors(rec: dict[str, Any], it: Mapping[str, Any]) -> list[str]:
    if rec["verdict"] == "wrong_category":
        c = rec["reader_category"]
        if c not in FUNDER_CATEGORIES:
            return [f"reader_category {c!r} is not a category"]
        if c == it["category"]:
            return ["wrong_category gives the assigned category"]
    return []


SET_ERRORS = {
    "institution": _institution_errors,
    "country": _country_errors,
    "funder": _funder_errors,
}


def validate_answers(
    check_set: str, payload: Any, items: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[str]]:
    """One batch's output check: every item answered once and no other, every field a string,
    the verdict one of the set's, a reason, the set's own checks (the merge and split lists; a
    country code; a category), and the alignment check of the L3 readings. Returns (records in
    item order, errors); records only when there is no error."""
    fields = ANSWER_FIELDS[check_set]
    expected = [it["id"] for it in items]
    by_id = {it["id"]: it for it in items}
    seen, errors = _cover(payload, expected)
    out: dict[str, dict[str, Any]] = {}
    for rid, rec in seen.items():
        missing = [f for f in fields if f not in rec]
        if missing:
            errors.append(f"id {rid}: missing {missing}")
            continue
        errs: list[str] = []
        clean: dict[str, Any] = {"id": rid}
        scrubbed = 0
        for f in fields[1:]:
            v = rec[f]
            if not isinstance(v, str):
                errs.append(f"{f} is not a string")
                v = ""
            v = v.strip()
            if f != "text_start" and ror.has_email(v):
                v, scrubbed = "", scrubbed + 1
            clean[f] = v
        if clean["verdict"] not in VERDICTS[check_set]:
            errs.append(f"verdict {clean['verdict']!r} is not one of {list(VERDICTS[check_set])}")
        if not clean["reason"]:
            errs.append("no reason")
        if not errs:
            errs += SET_ERRORS[check_set](clean, by_id[rid])
        clean["email_scrubbed"] = scrubbed
        errors += [f"id {rid}: {e}" for e in errs]
        out[rid] = clean
    errors += li.alignment_errors(seen, items)
    return ([out[i] for i in expected] if not errors else []), errors


@dataclass
class CheckSpec(li.ReadingSpec):
    """A check set's reading for local_institutions.run_reading and verify_reading: the L3
    readings' run (archive, retries, infra waits, lock, model and web checks) with this set's
    message and output check."""

    check_set: str = ""

    @property
    def role(self) -> str:
        return f"check_{self.check_set}"

    def render(self, items: list[dict[str, Any]]) -> str:
        return render_message(self.check_set, items)

    def validate(self, payload: Any, items: list[dict[str, Any]]):
        return validate_answers(self.check_set, payload, items)


def system_prompt(check_set: str, root: Path = ROOT) -> str:
    text = (Path(root) / PROMPT_FILES[check_set]).read_text(encoding="utf-8")
    if ror.has_email(text):
        raise GuardError(f"The {check_set} prompt holds an e-mail address. Stopping.")
    problems = prompt_problems(check_set, text)
    if problems:
        raise GuardError("; ".join(problems) + ". Stopping.")
    return text


def check_spec(
    check_set: str, stage_dir: Path, cli: Mapping[str, Any], root: Path = ROOT
) -> CheckSpec:
    """The set's call: the L3 readings' command (local_institutions.reading_command: one model,
    no fallback, --tools "", dontAsk, the labeling's flags and budget) with this set's prompt
    and schema."""
    prompt = system_prompt(check_set, root)
    cmd = li.reading_command(cli, MODEL, EFFORT, prompt, answer_schema(check_set))
    return CheckSpec(
        f"check_{check_set}",
        Path(stage_dir),
        cmd,
        prompt,
        list(ANSWER_FIELDS[check_set]),
        MODEL,
        check_set,
    )


def verdict_table(check_set: str, answers: Mapping[str, Mapping[str, Any]]) -> pd.DataFrame:
    """A set's verdicts by item, from local_institutions.load_answers (keyed by item)."""
    cols = ["item", *ANSWER_FIELDS[check_set][2:], "batch_id"]
    rows = [{"item": k, **{c: v.get(c, "") for c in cols[1:]}} for k, v in answers.items()]
    return pd.DataFrame(rows, columns=cols).sort_values("item").reset_index(drop=True)


# --------------------------------------------------------------------------------------
# Blinding
# --------------------------------------------------------------------------------------

# Nothing a reader or Uday sees may hold these: the route labels as the tables write them, the
# words of the route, method, flags and lookup, the L8 source and evidence, the L9 rule's
# working, the key's columns, or a model's verdict. Checked as whole words in the structure of a
# message or the page (every data value blanked), and the route labels and IDs in the full text.
ROUTE_VALUES = ("first_round", "offline_ror", "direct_id", "not_identifiable")
STRUCTURE_WORDS = (
    *ROUTE_VALUES,
    "route",
    "routes",
    "method",
    "flag",
    "flags",
    "lookup",
    "link_\\w*",
    "found_by",
    "id_kind",
    "institution_id",
    "unit_id",
    "human_item",
    "ror id",
    "ror ids",
    "local id",
    "local ids",
    "offline",
    "first round",
    "registry_country",
    "text_city",
    "conflict",
    "multi_site",
    "multi-site",
    "evidence",
    "source",
    "category_detail",
    "federal_matches",
    "rejected_matches",
    "us_federal_agencies",
    "grant_countries",
    "in_human_check",
    "opus",
    "opus_verdict",
)
_STRUCTURE = re.compile(r"(?i)(?<![\w-])(?:" + "|".join(STRUCTURE_WORDS) + r")(?![\w-])")
_ROUTE = re.compile(r"(?<![\w-])(?:" + "|".join(ROUTE_VALUES) + r")(?![\w-])")


def blinding_problems(
    text: str, structure: str | None = None, ids: Iterable[str] = ()
) -> list[str]:
    """What a text shown to a reader or to Uday must not hold: a route label or a local ID
    anywhere; any of the given institution IDs; and in its structure (`structure`: the same
    text with every data value blanked) a word of STRUCTURE_WORDS."""
    problems = []
    if m := _ROUTE.search(text):
        problems.append(f"the route label {m.group(0)!r}")
    if m := LOC_ID.search(text):
        problems.append(f"a local ID ({m.group(0)})")
    problems += [f"the institution ID {i!r}" for i in sorted(set(ids)) if i and i in text]
    if structure is not None and (m := _STRUCTURE.search(structure)):
        problems.append(f"the word {m.group(0)!r}")
    return problems


def blank_values(obj: Any) -> Any:
    """The same JSON shape with every string value replaced by "x" (the structure)."""
    if isinstance(obj, Mapping):
        return {k: blank_values(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [blank_values(v) for v in obj]
    return "x" if isinstance(obj, str) else obj


def message_structure(check_set: str, items: Sequence[Mapping[str, Any]]) -> str:
    """A batch's message with every data value blanked: what the code itself writes."""
    blank = []
    for it in items:
        b = blank_values(dict(it))
        b["id"] = it["id"]
        if check_set == "country":
            b["label_shown"] = "x"
        blank.append(b)
    return render_message(check_set, blank)


# --------------------------------------------------------------------------------------
# Uday's page: the store document
# --------------------------------------------------------------------------------------

PAGE_FIELDS: dict[str, tuple[str, ...]] = {
    "institution": SHOWN["institution"],
    "country": ("text", "label_shown"),
    "funder": ("grants", "category"),
}


def content_sha(items: Any) -> str:
    """sha256 of the JSON with sorted keys: equal for equal content in any key order."""
    b = json.dumps(items, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    return hashlib.sha256(b).hexdigest()


def canonical_sha(items: Any) -> str:
    """sha256 of the canonical JSON (as l7_rater_page.py hashes a rater's items)."""
    b = json.dumps(items, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(b).hexdigest()


def page_items(
    reader_items: Mapping[str, Sequence[Mapping[str, Any]]],
    human_orders: Mapping[str, Sequence[str]],
) -> list[dict[str, Any]]:
    """The page's items: per set of `human_orders` (HUMAN_SETS), in its human order, the fields
    the reader sees (the country label as shown, the funder grants and category), as I01...,
    C01..., F01..."""
    out = []
    for s in [x for x in SETS if x in human_orders]:
        by = {str(it["item"]): it for it in reader_items[s]}
        order = list(human_orders[s])
        if len(order) != 50 or len(set(order)) != 50 or not set(order) <= set(by):
            raise GuardError(f"The {s} human order is not 50 distinct items of the reader's.")
        for k, item in enumerate(order, start=1):
            it = by[item]
            out.append(
                {"item": f"{PAGE_PREFIX[s]}{k:02d}", "set": s, **{f: it[f] for f in PAGE_FIELDS[s]}}
            )
    return out


def store_document(items: list[dict[str, Any]]) -> dict[str, Any]:
    """The checks/rater_A document the page reads: rater, n, items_sha256, sections, items."""
    sections = []
    for s in [x for x in SETS if any(it["set"] == x for it in items)]:
        ids = [it["item"] for it in items if it["set"] == s]
        sections.append({"set": s, "n": len(ids), "first": ids[0], "last": ids[-1]})
    return {
        "rater": RATER,
        "n": len(items),
        "items_sha256": canonical_sha(items),
        "sections": sections,
        "items": items,
    }


# --------------------------------------------------------------------------------------
# Import of Uday's answers
# --------------------------------------------------------------------------------------


def saved_at(value: Any) -> datetime | None:
    """A save time with its time zone, or None (as l7_rater_page.saved_at)."""
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo is not None else None


def check_store(stored: Mapping[str, Any], doc: Mapping[str, Any]) -> None:
    """Stop unless the items the page served are the page's items file, unchanged."""
    items = stored.get("items")
    if (
        stored.get("rater") != RATER
        or not isinstance(items, list)
        # the store returns each item's fields in alphabetical order (28 Nov 2026): the content
        # is compared, not the raw text
        or content_sha(items) != content_sha(doc["items"])
        or stored.get("items_sha256") != doc["items_sha256"]
        or stored.get("n") != doc["n"]
    ):
        raise GuardError("The page's stored items are not the page's items file. Stopping.")


def read_page_answers(
    folder: Path, items: Sequence[Mapping[str, Any]], not_before: str
) -> pd.DataFrame:
    """Uday's answers, one row per page item: item, set, verdict, merge_verdict, merge_items,
    split_verdict, split_items, note, at. Stops on a document that is not an answer to a page
    item, an answer saved before the page was built (or with no time), a verdict that is not the
    section's, units or names picked that are not listed (or picked without Some differ or
    Duplicate), and any item without a verdict (or, for an institution item with a list,
    without a merge or split verdict, or without the units or names it picks for Some differ or
    Duplicate)."""
    start = saved_at(not_before)
    if start is None:
        raise GuardError("The page record has no build time with a zone.")
    by = {str(it["item"]): it for it in items}
    files = sorted(Path(folder).glob("*.json"))
    if not files:
        raise GuardError(
            f"No answer documents in {folder} (ArtifactData saves <out_dir>/answers/)."
        )
    got: dict[str, dict[str, Any]] = {}
    problems: list[str] = []
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        item = str(d.get("item") or "")
        if item not in by or f.stem != f"{RATER}-{item}" or d.get("rater") != RATER:
            raise GuardError(f"{f.name}: not an answer of rater {RATER} to a page item.")
        it = by[item]
        if d.get("set") != it["set"]:
            raise GuardError(f"{f.name}: set {d.get('set')!r}, expected {it['set']}.")
        at = saved_at(d.get("at"))
        if at is None or at < start:
            raise GuardError(
                f"{f.name}: saved {d.get('at') or 'at no time'}, before the page was built "
                f"({not_before}): an answer to other items. Stopping."
            )
        verdict = str(d.get("verdict") or "").strip()
        if verdict and verdict not in VERDICTS[it["set"]]:
            raise GuardError(f"{f.name}: verdict {verdict!r} is not one of {it['set']}'s.")
        row = {
            "item": item,
            "set": it["set"],
            "verdict": verdict,
            "merge_verdict": "",
            "merge_items": "",
            "split_verdict": "",
            "split_items": "",
            "note": re.sub(r"\s+", " ", str(d.get("note") or "")).strip(),
            "at": str(d.get("at") or ""),
        }
        if it["set"] == "institution":
            for name, lst, allowed, kind, flagged in (
                ("merge", it["others"], MERGE_VERDICTS, "number", "some_differ"),
                ("split", it["similar"], SPLIT_VERDICTS, "letter", "duplicate"),
            ):
                v = str(d.get(name) or "").strip()
                picked = str(d.get(f"{name}_items") or "").strip()
                if not lst:
                    if v not in ("", "none_listed") or picked:
                        raise GuardError(f"{f.name}: a {name} verdict where nothing is listed.")
                    v = "none_listed"
                elif v and (v not in allowed or v == "none_listed"):
                    raise GuardError(f"{f.name}: {name} verdict {v!r} is not allowed here.")
                elif picked and v != flagged:
                    raise GuardError(f"{f.name}: {name} items picked without {flagged}.")
                elif picked and _list_check(allowed, len(lst), v, picked, kind):
                    raise GuardError(f"{f.name}: {name} items {picked!r} are not listed.")
                row[f"{name}_verdict"], row[f"{name}_items"] = v, picked
        got[item] = row
    for item, it in by.items():
        r = got.get(item)
        if r is None or not r["verdict"]:
            problems.append(f"{item}: no verdict")
        elif it["set"] == "institution" and not (r["merge_verdict"] and r["split_verdict"]):
            problems.append(f"{item}: no merge or split verdict")
        elif it["set"] == "institution" and (
            (r["merge_verdict"] == "some_differ" and not r["merge_items"])
            or (r["split_verdict"] == "duplicate" and not r["split_items"])
        ):
            problems.append(f"{item}: Some differ or Duplicate without the units or names")
    if problems:
        raise GuardError(
            f"{len(problems)} page items lack a verdict ({'; '.join(problems[:8])}). Give each "
            "item a verdict on the page (unsure where unsure) and import again."
        )
    return pd.DataFrame([got[i] for i in by])


# --------------------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------------------

Z95 = 1.959963984540054


def wilson_p(p: float, n: float, z: float = Z95) -> tuple[float, float]:
    """The Wilson interval for a share p at sample size n (n may be an effective size)."""
    if n <= 0:
        return (float("nan"), float("nan"))
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(max(p * (1 - p), 0.0) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def share(k: int, n: int) -> dict[str, Any]:
    """k of n with the Wilson 95% interval (labeling_v2.wilson)."""
    out: dict[str, Any] = {"k": int(k), "n": int(n), "share": (k / n) if n else None}
    if n:
        out["ci95"] = list(labeling_v2.wilson(int(k), int(n)))
    return out


def weighted_overall(
    strata: Mapping[str, tuple[int, int]], weights: Mapping[str, float]
) -> dict[str, Any]:
    """The overall share weighted by each route's share of units: p = sum w_s p_s. Its 95%
    interval is the Wilson interval at the effective sample size of Korn and Graubard,
    p(1 - p) / sum w_s^2 p_s (1 - p_s) / n_s, capped at the items read (the items read when that
    variance is 0)."""
    total_w = sum(weights[s] for s in strata)
    w = {s: weights[s] / total_w for s in strata}
    p = sum(w[s] * k / n for s, (k, n) in strata.items())
    var = sum(w[s] ** 2 * (k / n) * (1 - k / n) / n for s, (k, n) in strata.items())
    n_total = sum(n for _, n in strata.values())
    n_eff = float(n_total) if var == 0 else min(float(n_total), p * (1 - p) / var)
    return {
        "share": p,
        "ci95": list(wilson_p(p, n_eff)),
        "n_effective": n_eff,
        "n": n_total,
        "weights": w,
    }


def gwet_ac1(a: Sequence[str], b: Sequence[str], categories: Sequence[str]) -> float:
    """Gwet's AC1 for two raters on a fixed list of q categories: (po - pe) / (1 - pe), pe =
    sum_k pi_k (1 - pi_k) / (q - 1), pi_k the share of category k in both raters' verdicts. Unlike
    kappa it stays near the agreement when one verdict dominates (49 of 50 agree, all but one
    correct: kappa 0, AC1 0.98)."""
    a, b = list(a), list(b)
    if len(a) != len(b) or not a or len(categories) < 2:
        raise ValueError("need two equal, non-empty label lists and two categories")
    n = len(a)
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    both = Counter(a) + Counter(b)
    pe = sum((both[c] / (2 * n)) * (1 - both[c] / (2 * n)) for c in categories)
    pe /= len(categories) - 1
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def bootstrap_ci(
    stat: Callable[[list[str], list[str]], float],
    a: Sequence[str],
    b: Sequence[str],
    n_boot: int = BOOT_RESAMPLES,
    seed: int = BOOT_SEED,
) -> tuple[float, float]:
    """The 95% bootstrap interval of stat(a, b): the resampling of
    labeling_v2.bootstrap_kappa_ci (random.Random(seed), n draws with replacement each time)."""
    rng = random.Random(seed)
    a, b = list(a), list(b)
    n = len(a)
    vals = []
    for _ in range(n_boot):
        idx = [rng.randrange(n) for _ in range(n)]
        try:
            vals.append(stat([a[i] for i in idx], [b[i] for i in idx]))
        except ValueError:
            continue
    vals.sort()
    return (vals[int(0.025 * len(vals))], vals[min(len(vals) - 1, int(0.975 * len(vals)))])


def agreement(
    a: Sequence[str], b: Sequence[str], categories: Sequence[str], reference: str | None = None
) -> dict[str, Any]:
    """Opus (a) against Uday (b) in a fixed order: agreement with the Wilson 95% interval,
    Cohen's kappa with its bootstrap 95% interval (2,000 resamples, seed 20261126, from 10
    items), Gwet's AC1 with its bootstrap interval (the same resamples) beside it, the confusion
    table (rows Opus, columns Uday), the items either side gave a verdict other than
    `reference` (default: the first category), and whether one verdict makes up 90% or more of
    the two raters' verdicts (kappa then uninformative)."""
    a, b = list(a), list(b)
    n = len(a)
    ref = categories[0] if reference is None else reference
    k = int(sum(x == y for x, y in zip(a, b, strict=True)))
    out: dict[str, Any] = {"n": n, "agree": k, **({"agreement": k / n} if n else {})}
    if n:
        out["agreement_ci95"] = list(labeling_v2.wilson(k, n))
        out["kappa"] = labeling_v2.cohen_kappa(a, b)
        out["ac1"] = gwet_ac1(a, b, categories)
        top, count = Counter(a + b).most_common(1)[0]
        out["dominant"] = {"verdict": top, "share": count / (2 * n)}
        out["kappa_uninformative"] = count / (2 * n) >= DOMINANT_SHARE
    if n >= 10:
        out["kappa_ci95"] = list(
            labeling_v2.bootstrap_kappa_ci(a, b, n_boot=BOOT_RESAMPLES, seed=BOOT_SEED)
        )
        out["ac1_ci95"] = list(bootstrap_ci(lambda x, y: gwet_ac1(x, y, categories), a, b))
    out["not_reference"] = {
        "reference": ref,
        "either": int(sum(x != ref or y != ref for x, y in zip(a, b, strict=True))),
        "opus": int(sum(x != ref for x in a)),
        "uday": int(sum(y != ref for y in b)),
    }
    out["confusion"] = {
        x: {
            y: int(sum(1 for u, v in zip(a, b, strict=True) if u == x and v == y))
            for y in categories
        }
        for x in categories
    }
    return out


def list_agreement(
    opus: Mapping[str, str],
    uday: Mapping[str, str],
    listed: Mapping[str, bool],
    verdicts: Sequence[str],
) -> dict[str, Any]:
    """Opus against Uday on a merge or split verdict, on Uday's items whose list is shown only,
    none_listed left out of the categories: where nothing is listed both sides are none_listed
    by rule, and counting those items would only add agreement (review of the checks build, F3:
    33 of 39 listed items agreeing read as 44 of 50)."""
    items = [i for i in uday if listed[i]]
    cats = tuple(c for c in verdicts if c != "none_listed")
    return {
        **agreement([opus[i] for i in items], [uday[i] for i in items], cats),
        "items_with_nothing_listed": len(uday) - len(items),
    }


def country_verdict(verdict: str, label: str) -> str:
    """On a no-country or ambiguous item, should_be_none_or_ambiguous is correct (settings)."""
    if verdict == "should_be_none_or_ambiguous" and label in (NO_COUNTRY, AMBIGUOUS):
        return "correct"
    return verdict


def correct_shares(verdicts: Sequence[str]) -> dict[str, Any]:
    """Correct over all items read (unsure counts as not correct), and over the items not
    called unsure; the verdict counts."""
    v = list(verdicts)
    n, k, unsure = len(v), sum(x == "correct" for x in v), sum(x == "unsure" for x in v)
    return {
        "correct": share(k, n),
        "correct_excluding_unsure": share(k, n - unsure),
        "counts": {x: v.count(x) for x in sorted(set(v))},
    }


def with_human(opus: Mapping[str, str], human: Mapping[str, str]) -> dict[str, str]:
    """Opus's verdicts with Uday's in their place on his items (Uday's verdict stands)."""
    out = dict(opus)
    for item, v in human.items():
        if item not in out:
            raise GuardError(f"Uday's item {item} is not among the read items.")
        out[item] = v
    return out


PAIR_KINDS = ("local with ROR", "local with local", "ROR with ROR")


def pair_kind(a: str, b: str) -> str:
    """The kind of a pair of IDs (id_kind of each): local with ROR, local with local, ROR with
    ROR."""
    kinds = {a, b}
    if kinds == {"local", "ror"}:
        return "local with ROR"
    return "local with local" if kinds == {"local"} else "ROR with ROR"


def named(value: str, kind: str, listed: int) -> list[int]:
    """The 0-based positions an answer's merge_items ("2, 4") or split_items ("b") name."""
    toks = listed_tokens(value)
    if kind == "number":
        return [int(t) - 1 for t in toks if t.isdigit() and 1 <= int(t) <= listed]
    return [ord(t) - ord("a") for t in toks if len(t) == 1 and t in letters(listed)]


def institution_estimates(
    verdicts: Mapping[str, str],
    merges: Mapping[str, str],
    splits: Mapping[str, str],
    route: Mapping[str, str],
    weights: Mapping[str, float],
    split_items: Mapping[str, str] | None = None,
    context: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Per stratum, the weighted overall, the false merges and the false splits, from one set of
    verdicts keyed by item. False merges per route: some_differ over the items with other units
    listed (the keys with more than one unit), over all the route's items, and with unsure
    counted as some_differ (the conservative bound). False splits per route: duplicate over the
    items with similar names listed, and with unsure counted; with `split_items` and `context`
    (item -> id_kind, similar_kinds, similar_units, from the context key) each named duplicate
    by the kind of its pair, a duplicate whose other ID holds no unit reported apart."""
    strata = {}
    for s in STRATA:
        items = [i for i in verdicts if route[i] == s]
        strata[s] = correct_shares([verdicts[i] for i in items])
    kn = {s: (strata[s]["correct"]["k"], strata[s]["correct"]["n"]) for s in STRATA}
    out = {
        "by_stratum": strata,
        "overall_weighted": weighted_overall(kn, weights),
        "overall_unweighted": correct_shares(list(verdicts.values())),
    }
    fm, fs = {}, {}
    for s in STRATA:
        all_s = [i for i in verdicts if route[i] == s]
        listed_m = [i for i in all_s if merges[i] != "none_listed"]
        k = sum(merges[i] == "some_differ" for i in listed_m)
        unsure = sum(merges[i] == "unsure" for i in listed_m)
        fm[s] = {
            **share(k, len(listed_m)),
            "unsure": unsure,
            "per_item": share(k, len(all_s)),
            "unsure_as_merge": share(k + unsure, len(listed_m)),
        }
        listed_s = [i for i in all_s if splits[i] != "none_listed"]
        k = sum(splits[i] == "duplicate" for i in listed_s)
        unsure = sum(splits[i] == "unsure" for i in listed_s)
        fs[s] = {
            **share(k, len(listed_s)),
            "unsure": unsure,
            "unsure_as_duplicate": share(k + unsure, len(listed_s)),
        }
    out["false_merges"] = {"local_keys": fm["local"], "by_route": fm}
    out["false_splits"] = {"by_route": fs}
    if split_items is not None and context is not None:
        out["false_splits"]["by_pair_kind"] = split_pairs(splits, split_items, context)
    return out


def split_pairs(
    splits: Mapping[str, str],
    split_items: Mapping[str, str],
    context: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Each kind of pair (local with ROR, local with local, ROR with ROR): the items with a
    named duplicate of that kind whose other ID holds units (a split in the data), over the
    items that list a name of that kind; the named duplicates whose other ID holds no unit,
    apart (no split in the data: a registry link missed, or two records of one institution)."""
    listing: dict[str, set[str]] = {p: set() for p in PAIR_KINDS}
    in_data: dict[str, set[str]] = {p: set() for p in PAIR_KINDS}
    no_unit: dict[str, set[str]] = {p: set() for p in PAIR_KINDS}
    for item, c in context.items():
        if item not in splits:
            continue
        kinds, held = list(c["similar_kinds"]), list(c["similar_units"])
        for kind in kinds:
            listing[pair_kind(c["id_kind"], kind)].add(item)
        if splits[item] != "duplicate":
            continue
        for j in named(split_items.get(item, ""), "letter", len(kinds)):
            p = pair_kind(c["id_kind"], kinds[j])
            (in_data if int(held[j]) > 0 else no_unit)[p].add(item)
    return {
        p: {**share(len(in_data[p]), len(listing[p])), "other_id_holds_no_unit": len(no_unit[p])}
        for p in PAIR_KINDS
    }


def gate_l3(estimate: Mapping[str, Any]) -> dict[str, Any]:
    """The 95% target (plan L3, proposed) on the point estimate of the weighted overall."""
    p = float(estimate["share"])
    met = p >= TARGET_L3
    return {
        "target": TARGET_L3,
        "status": "proposed (plan L3)",
        "share": p,
        "met": bool(met),
        "plainly": (
            f"{100 * p:.1f}% correct (weighted): the 95% target is met."
            if met
            else f"{100 * p:.1f}% correct (weighted): below the 95% target; the target is missed."
        ),
    }


# --------------------------------------------------------------------------------------
# Pins: what each stage's outputs depend on
# --------------------------------------------------------------------------------------

STAGE_BLOCKS = {
    "draw": ("decision", "draws", "country_draw"),
    "read": ("decision", "reader"),
    "page": ("human",),
    "score": ("scoring",),
}
STAGE_CODE: dict[str, tuple[str, ...]] = {
    "draw": ("country_draw", "country_label", "country_items", "country_name", "mask"),
    "read": (
        "mask",
        "personal_leftovers",
        "funder_items",
        "funder_human_order",
        "generic_words",
        "name_tokens",
        "NameIndex",
        "other_units",
        "id_kind",
        "units_by_id",
        "institution_items",
        "reader_batches",
        # the functions held in tables (BLOCKS, SET_ERRORS), which code_items pins by name only
        "institution_block",
        "country_block",
        "funder_block",
        "_institution_errors",
        "_country_errors",
        "_funder_errors",
        "render_message",
        "answer_schema",
        "validate_answers",
        "CheckSpec",
        "system_prompt",
        "prompt_problems",
        "check_spec",
        "verdict_table",
    ),
    "page": (
        "page_items",
        "store_document",
        "canonical_sha",
        "check_store",
        "read_page_answers",
        "saved_at",
        "blinding_problems",
        "blank_values",
    ),
    "score": (
        "wilson_p",
        "share",
        "weighted_overall",
        "agreement",
        "list_agreement",
        "gwet_ac1",
        "bootstrap_ci",
        "country_verdict",
        "correct_shares",
        "with_human",
        "institution_estimates",
        "split_pairs",
        "gate_l3",
    ),
}
# The tables each stage's outputs depend on, besides those its functions read (a later stage's
# table may change while an earlier stage runs: TARGET_L3 is no part of the read pin).
STAGE_CONSTANTS: dict[str, tuple[str, ...]] = {
    "draw": ("COUNTRY_UNITS", "NO_COUNTRY", "AMBIGUOUS"),
    "read": (
        "MODEL",
        "EFFORT",
        "VERDICTS",
        "MERGE_VERDICTS",
        "SPLIT_VERDICTS",
        "FUNDER_CATEGORIES",
        "ANSWER_FIELDS",
        "SHOWN",
        "HEADERS",
        "READ_SEEDS",
        "CONTEXT_SEED",
        "N_OTHER_UNITS",
        "N_SIMILAR",
        "BATCH_SIZE",
        "BATCH_PREFIX",
        "ITEM_PREFIX",
    ),
    "page": (
        "VERDICTS",
        "MERGE_VERDICTS",
        "SPLIT_VERDICTS",
        "PAGE_FIELDS",
        "PAGE_PREFIX",
        "RATER",
        "ROUTE_VALUES",
        "STRUCTURE_WORDS",
    ),
    "score": (
        "VERDICTS",
        "STRATA",
        "BOOT_RESAMPLES",
        "BOOT_SEED",
        "TARGET_L3",
        "DOMINANT_SHARE",
        "PAIR_KINDS",
    ),
}
# Files a stage pins whole besides the code its functions reach: the read stage's run code
# (local_institutions.py, labeling_v2.py), which is frozen.
STAGE_FILES = {"read": (li, labeling_v2)}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def stage_code_items(stage: str) -> dict[str, str]:
    """file:name -> text of every function, class and table the stage's code reaches in the
    project (local_institutions.code_items: the stage's functions and tables, and what they
    read in this and the other project modules: ror.has_email, local_institutions.mask_text
    and its patterns, ...)."""
    return li.code_items((*STAGE_CODE[stage], *STAGE_CONSTANTS[stage]), namespace=globals())


def code_sha(stage: str) -> str:
    """sha256 over the code the stage reaches (stage_code_items); the read stage also over the
    whole files of the L3 run code it calls (STAGE_FILES)."""
    parts = [li.pin_of(stage_code_items(stage))]
    parts += [
        hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()
        for m in STAGE_FILES.get(stage, ())
    ]
    return sha256_text("\n".join(parts))


def stage_pin(cfg: Mapping[str, Any], stage: str, extra: Mapping[str, str] | None = None) -> dict:
    """A stage's pin: the sha256 of its settings blocks, its code, and the files it names
    (`extra`: path -> sha256, such as the read stage's prompt or the page's sources)."""
    blocks = {b: cfg.get(b) for b in STAGE_BLOCKS[stage]}
    return {
        "settings_sha256": sha256_text(json.dumps(blocks, sort_keys=True, default=str)),
        "code_sha256": code_sha(stage),
        "files_sha256": dict(sorted((extra or {}).items())),
    }
