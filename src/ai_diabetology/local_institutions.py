"""Plan step L3, local resolution: the units the first ROR round left without an accepted match.

Settings: config/institutions_l3b_v2_1.yaml, block local_resolution (decided by Uday, 27 Nov 2026,
15:30 CST; block revised: the second pass was rejected at its pilot gate and the web search
dropped before any search ran). The level rules r1-r4 are those of config/institutions_v2_1.yaml.
The script is scripts/revision/l3c_local.py; every step there is written once with a manifest.

1. Candidate (`rule_candidate`), shown to the readers and never used as a label: the second pass's
   segmentation and sub-unit rules (ror_pass2.unit_segments and classify, refinements (a) and (b)
   included), then the host rule (a leading center, institute, key laboratory or research group
   gives way to a later university, college, hospital, clinic, medical school or company) and
   the generic rule (a name made only of organization terms and function words gives way to the
   next segment that names an organization), with the L8 site country.
2. Readings: two independent Opus readings (r1, r2: their own seeds, unit orders, batches and
   sessions) of the masked unit text, the candidate and the site country; a third Opus reading
   (settle) for the units where they differ, which sees the text, the candidate and both answers.
   One headless `claude -p` call per batch with no tools at all, as the labeling disables them
   (labeling_v2.build_command, the labeling's CLI flags, sign-in check, environment, output
   parser and model check). `validate_read_answers` is the output check, with the alignment
   check: the answers cover exactly the batch's items and each text_start is the start of its
   own unit's text (`start_matches`: whitespace collapsed, case kept, invisible characters and
   quote forms folded, at least 30 characters); no two texts of a batch share their start
   (`distinct_batches`). A failing batch is re-run once; the run pauses when more than 1% of
   batches fail twice, on a usage limit, and after the infra waits run out (`run_reading`).
   Before the answers are used, every label file is re-derived from its archived raw output
   (`verify_reading`).
3. Normalization (`normalize`, with the explicit table ABBREVIATIONS, exported by
   `abbreviation_table`), keys (`unit_key`: name + country, a generic name also + city) and the
   offline lookup in the archived ROR dump (`RorIndex`, `lookup_name`): exactly one active record
   whose normalized ror_display, label or alias equals the tried name in the unit's country
   (several: the one in the unit's city when exactly one is); a name equal only to one
   inactive or withdrawn record follows its successor when ROR gives exactly one, and is kept
   with several (r4); an acronym, or no record: no link, after the retries (the one campus of
   the name's family in the unit's city, a System record stepping aside for another campus
   there; the folded names, ue, oe and ae read as u, o and a; last, the name less a trailing
   city or campus word). The exact lookups of every name a unit's answer gives come before any
   retry, and the city-suffix retry after every other (`lookup_answer`). The family rule: when the
   matched name is the leading part of another active record's name in the same country and
   that record is a campus of it (a multi-campus family, `RorIndex.is_campus`: the name adds
   only the record's place, "system" or a connector, or "campus" or "branch" closing it), the
   match stands only if its city is the unit's city; otherwise the one campus in the unit's
   city is taken; otherwise no link. Records that only share the leading words (a press, a
   foundation) are no family. The resolve-side round (27 Nov 2026, evening) amended these
   rules in place in the settings (block revised_2), and the revised_3 round (27 Nov 2026,
   night, before resolve) again (block revised_3: the System record, the city-suffix retry,
   the umlaut fold).
4. Local IDs: LOC- and the first 10 hex characters of sha256(key). Near-duplicate keys in one
   country (token-set Jaccard >= 0.8; one token set a subset of the other, with two tokens or
   more; equal without spaces) are joined into groups, and every pair inside a group is read by
   two Opus merge readings (resolve stops before writing a merge batch when a group holds more
   than MERGE_COMPONENT_CAP keys); a pair is merged only when both say same, and merges do not
   chain (a group needs every two of its keys read and called the same by both); a group takes
   the ID of its member key with the most units (ties: the smaller key).
5. Assembly (`assemble`): every unit of the first-round table once. Matched first-round rows keep
   their ROR ID (route direct_id or first_round); this route's rows are offline_ror, local or
   not_identifiable (the L2 unit_key, rule r5).

SPECIFIED below lists the details the settings leave open, as chosen here (27 Nov 2026, before
any reading ran); every manifest of the script records it.

6. Stage pins (`stage_code_sha256`, with the script's settings and prompt pins): each stage (read,
   settle, resolve, merge, assemble, validate, report) is pinned to its own settings, prompt and
   code (CODE_ROOTS and everything they reach; of the role tables only the stage's own roles'
   entries), so a later stage's rule, prompt or code may change while an earlier stage runs. The
   read stage never calls resolve's normalization: the candidate uses frozen prepare-time copies
   (prep_normalize and the PREP_ tables), which are never edited. What the read pin covers in
   other modules, and so must not be edited while r1 and r2 run, is listed above CODE_ROOTS.

Nothing here touches the network or starts the CLI: `run_reading` takes its runner from the
caller (the script passes `cli_runner`; the tests pass fakes and make the real runner raise).
"""

from __future__ import annotations

import bisect
import dataclasses
import dis
import enum
import fcntl
import hashlib
import inspect
import json
import math
import os
import random
import re
import signal
import socket
import subprocess
import threading
import time
import types
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ai_diabetology import geography_v2 as geo
from ai_diabetology import ror, units_v2
from ai_diabetology import ror_pass2 as rp
from ai_diabetology import websearch_l3 as wl
from ai_diabetology.labeling_v2 import (
    INFRA_PATTERNS,
    USAGE_LIMIT,
    CallResult,
    Runner,
    batch_items,
    build_command,
    call_env,
    make_batches,
    model_matches,
    now,
    parse_cli_output,
    sha256_text,
    stage_status,
)

ROOT = Path(__file__).resolve().parents[2]

READINGS = ("r1", "r2", "settle", "merge1", "merge2")
READ_PASSES = ("r1", "r2")
MERGE_PASSES = ("merge1", "merge2")
ROLE_OF = {"r1": "read", "r2": "read", "settle": "settle", "merge1": "merge", "merge2": "merge"}
PROMPT_FILES = {
    "read": "config/prompts/l3c_local_read_system.md",
    "settle": "config/prompts/l3c_local_settle_system.md",
    "merge": "config/prompts/l3c_local_merge_system.md",
}
MERGE_SEEDS = {"merge1": 20261243, "merge2": 20261244}  # local_ids.merge_check (checked)
MERGE_BATCH_SIZE = 50
MERGE_EXAMPLES = 3
# The readers are asked to copy 40 characters; the shortest copy the alignment check accepts
# (the whole text when it is shorter):
MIN_START_CHARS = 30
MERGE_FIELDS = ["id", "a_start", "b_start", "same", "reason"]
ROUTES = ("direct_id", "first_round", "offline_ror", "local", "not_identifiable")
ID_KINDS = ("ror", "local", "none")
UNIT_INSTITUTION_COLUMNS = [
    "unit_id",
    "institution_id",
    "id_kind",
    "institution_name",
    "country_code",
    "city",
    "route",
    "top_parent_id",
    "flags",
]
# The fields of the earlier local_registry block (the only field list the settings give for a
# registry), those this route cannot fill left empty, then this route's own: the key, whether it
# is generic, and the member keys a merge joined.
REGISTRY_COLUMNS = [
    "local_id",
    "institution_name",
    "country_code",
    "city",
    "institution_type",
    "parent_name",
    "parent_ror_id",
    "website",
    "evidence_urls",
    "n_units",
    "n_pubs",
    "merged_from",
    "local_key",
    "generic",
    "merged_keys",
    "flags",
]
LOCAL_ID = re.compile(r"^LOC-[0-9a-f]{10}$")
COUNTRY = re.compile(r"^[A-Z]{2}$")
COUNTRY_ALIASES = wl.COUNTRY_ALIASES  # "UK" is the United Kingdom, GB (CLAUDE.md)
INSTITUTION_FIELDS = ("institution_name", "known_official_name", "campus_or_city", "country_code")

SPECIFIED = (
    "CLI: the labeling's command (config/protocol_v2_1.yaml labeling.cli: binary, extra flags "
    'with --tools "", timeout, notional budget per call, --json-schema) and its retry and infra '
    "waits; model, effort, batch size and concurrency from local_resolution.reading; the command "
    "is refused unless the tools flag is empty and no tool is pre-approved; a call fails the "
    "output check unless the requested model is among the models its usage records (a JSON "
    "recording no model fails) and its usage records a web-request count of zero (a JSON "
    "recording no count fails); a permission denial fails it too",
    "items carry short IDs (1, 2, ...) as in the labeling: the settings' unit_id is the item id "
    "the model writes; the saved record carries the unit_id",
    "the stored and sent text: visible_text (NFKC; format characters such as right-to-left marks "
    "and zero-width spaces, and the Hangul filler letters, removed; o with a slash overlay as ø; "
    "a combining mark left on a Latin letter dropped; whitespace collapsed), then masked: e-mail "
    "addresses (units_v2's patterns, which ror.has_email uses, with their introducing words), any "
    "token with @ and a dotted domain, web links, phone numbers after tel/phone/fax, bracketed "
    "honorific names, bracketed dotted initials (not a dotted place abbreviation of "
    "PLACE_ABBREVIATIONS, (N.Y.), (D.C.), (U.K.), (U.S.A.), inside a name that goes on after it: "
    "'Glens Falls (N.Y.) Hospital'), a short segment before a job title or degree, "
    "and a leading run of up to four capitalized words before 'is/was a|an|the|currently|...' "
    "without an organization term; ror.has_email must then find nothing (else nothing is sent)",
    "the site country shown: the L8 site country when its status is resolved; a unit naming sites "
    "in several countries (L8 multi_site) shows every site's country in text order, joined by "
    "'; ' ('BE; CH'), the L8 site country last when L8's list of sites lacks it; units.parquet "
    "keeps the L8 site country (the rightmost site) for resolve",
    "the alignment check: a copy passes when, in align_form on both sides (visible_text, quote and "
    "dash forms made one, accents and the special letters folded, whitespace collapsed, a trailing "
    "'...' removed, case kept), it is the start of its own item's text with at least 30 characters "
    "(the whole text when shorter; a trailing space of the copy counts when the text goes on with "
    "a space, so a copy of exactly 30 characters ending in a space passes its own item): the "
    "settings fail a text_start that differs from its unit's text; a miscount of the 40 "
    "characters does not fail a batch",
    "batches (r1, r2, settle, merge): the labeling's seeded order (make_batches) dealt into "
    "ceil(n / batch size) batches so that no two items of a batch share the first 30 characters "
    "in align_form (for a merge pair: both names' starts); each item goes to the least-filled "
    "batch with room without its start (ties: the first); a new batch only when none is left; "
    "the merge batches (50 pairs) are written by resolve with MERGE_SEEDS",
    "a merge answer copies the starts of name A and of name B (a_start, b_start), checked as the "
    "alignment check",
    "the settle reading answers the reading's fields; the two readings are shown as A and B in an "
    "order drawn per unit with random.Random('20261242/ab')",
    "agreed units take r1's answer; campus_or_city r2's when r1 gives none; known_official_name "
    "when the two are equal after normalization or only one gives one, else r1's, with r2's in "
    "known_official_name_r2 (flag known_name_disagree; resolve looks both up); two different "
    "cities (agreement_city: compared as the family rule compares cities, by settle_city_match, "
    "the settle stage's own copy of city_match as the resolve-side round left it) send an agreed "
    "name and country to the settle reading (flag settled_city); the names are normalized as at "
    "prepare (prep_normalize), and the cities with the settle stage's copies (SETTLE_ tables), "
    "so an amendment of resolve's normalization or city variants after settle-prepare changes "
    "neither the settle batches nor the final answers",
    "the unit's country is the final answer's country_code (UK mapped to GB); a difference from "
    "the L8 site country is flagged, not overridden",
    "the unit's cities for the lookup (ror_lookup.cities): the final answer's campus_or_city "
    "(strip_campus: campus and branch words dropped) tried alone, then with the L8 city mentions "
    "of the candidate organization's own affiliation (its segment up to the first ';' after it, "
    "or up to a sub-unit segment that follows a place), recomputed from the unit's text at "
    "resolve (text_places), less a city inside the institution's own name that the text names "
    "nowhere else when another is left (outside_name); the first tier that decides wins "
    "(city_tiers). The key's city (generic and shared names): see the key entry",
    "cities are compared as city_match: normalized, a trailing si/shi/gun/gu/ku/city dropped, the "
    "native, older and English forms of the cities in CITY_VARIANTS made one (amended at resolve "
    "with Indian, Chinese and Israeli forms), ae/oe/ue read as a/o/u inside a word before a "
    "consonant (Duesseldorf, Tuebingen; not Sagae or Ueda), spaces removed; keys carry the same "
    "form",
    "the multi-campus family of the family rule: the other active records of the country with an "
    "indexed name that begins with the matched name (the settings' leading part) and adds only the "
    "record's own place (its geonames city or subdivision words, or words the L8 parser reads as "
    "a city or subdivision), 'system' or a connector (at, in, the, of, de, di, du), or 'campus' "
    "or 'branch' closing the added words (only connectors or place words after the last one); "
    "records that only share the leading words (a press, a foundation, a settlement association, "
    "a company, another university, a cancer center named after a campus) are not campuses and "
    "do not trigger the rule; a matched record in the unit's city is kept, a System record too "
    "(as decided; an exact match is unchanged by revised_3); the rule is applied to the found "
    "record before r4's successor walk",
    "the campus pick (e1) of a name with no record of its own (revised_3.system_steps_aside): of "
    "the campus members in the unit's city, a record whose ror_display ends in the word "
    "'System' (RorIndex.is_system) does not count when another member is there, so the one "
    "other member is taken (flag link_system_stepped_aside); two or more others: no link; a "
    "System record alone in the city links; ROR's parent and child links are not read",
    "the lookup tries institution_name, then known_official_name (when given and different after "
    "normalization); two different known names of an agreed unit are both looked up, and link "
    "when both reach one record or one links and the other finds nothing (finds_nothing); the "
    "exact lookups of all these names come first, the retries after them (an exact link of a "
    "known name comes before a retry link of institution_name); the city-suffix retry last, "
    "only when no name links by any other rule",
    "a name the exact lookup finds nothing for is retried, the first that links winning: the one "
    "campus in the unit's city of its campus family (e1); the folded names (fold_name: trailing "
    "legal-form words, single or split into letters, then function words, dropped on both "
    "sides, and ue, oe and ae read as u, o and a inside a word after a letter and before a "
    "consonant, per word as city_match reads them (revised_3.umlaut_fold); non-generic names "
    "only; the one-record rule); several active records of a name: the one in the unit's city "
    "when exactly one is (generic names too, as decided and kept by revised_3); an inactive "
    "record with several successors is kept (r4)",
    "the city-suffix retry (revised_3.city_suffix_retry; _city_suffix), run last and only when "
    "no name of the answer links by its exact lookup, its campus pick or its folded names, for "
    "institution_name and then the known names (two different known names: the known-names "
    "rule); a name is retried when its own exact lookup found no record (status none or "
    "acronym_only, a campus family with no one campus in the city included), not when it found "
    "several records, an inactive record, or is written as an acronym; the normalized name less "
    "a closing 'campus' or 'branch' word, then less a trailing city (one to three words) whose "
    "city_match form is one of the unit's cities, and the connectors (at, in, the, of, de, di, "
    "du) left before it; each rest is looked up by the exact rules (one record; several: the one "
    "in the city; r4) and the campus pick (System rule included), with the removed city as the "
    "only city, for every rest, generic too, not by the folded names; the link stands only when "
    "its record's city (the record found, before r4's successor walk) is the removed city; a "
    "rest of one word written as an acronym is not looked up unless it is a record's own name in "
    "the country (the acronym rule: 'SINTEF Trondheim' takes SINTEF); flag link_city_suffix, and "
    "link_by_city or link_campus_in_city too when the rest's record was taken by the city pick "
    "or the campus pick (Lookup.rest_found_by); every try is recorded (try1 to try5, link_try)",
    "acronyms never link: acronym names are not indexed, and a tried name written as an acronym "
    "(one token of 2-12 capitals, digits, &, . or -) is not looked up unless it is itself a "
    "ror_display or label of a record in the country ('RIKEN', 'SINTEF', 'INSEAD')",
    "normalization (resolve's): Unicode NFKC first; letters NFKD leaves whole (ß æ ø œ ł đ ı þ "
    "ð) are transliterated; "
    "postal codes are removed on the cased text, and digit runs of four or more as tokens, except "
    "an institution's own number after one of NUMBERED_WORDS ('CIC 1436', 'INSERM U1016', 'UMR "
    "5203', 'Centre d'Investigation Clinique 1402')",
    "generic words: the organization terms, the function words and GENERIC_WORDS (the list in the "
    "code, extended on 27 Nov 2026 before any reading with administration, government, military, "
    "traditional, chinese, education, pharmaceutical and other descriptive words, and at resolve "
    "with federal, management, information, examination, physical, life, geriatric, "
    "cardiovascular, resource, higher, pathology, neuroscience and translational)",
    "the key's name is the normalized institution_name as written; known_official_name serves the "
    "lookup only; a generic name, and a name ROR shows is shared (RorIndex.name_shared), carries "
    "its city: the reader's when L8 reads it as a city or it is a text city, else the first text "
    "city, else the reader's unless it is only a state or a country, else the first location "
    "segment, else the first other segment that reads as a place (text_places: words before a "
    "state, province or country; 'New York, NY' a city; place_like: letters only, no digit, no "
    "organization, generic, function or street word, not an acronym, its numbers dropped first); "
    "a generic name without a city keeps name|CC|, or name|CC|region:<state> when the reader's "
    "campus_or_city is a state or province or the text names one after the organization, and "
    "without a country it is keyed by the unit's L2 unit_key; a plain key whose units name two "
    "or more cities (key_spans_cities) or whose name ROR holds several times "
    "(name_shared_in_ror) is flagged",
    "merge candidates: local keys with a country; two keys of one name that carry their cities "
    "are never paired; a generic key pairs only with keys of its city (none without a city); "
    "every pair inside a group joined by candidate pairs is read too (tests 'component'); "
    "resolve stops, before any merge batch is written, when a group holds more than "
    "MERGE_COMPONENT_CAP keys (a safety bound for Uday's decision, never a partial reading); 50 "
    "pairs a batch; up to 3 example texts",
    "merge groups: keys joined by pairs both merge readings call the same form a group only when "
    "every two of them were read as a pair and both readings said same; any other component is "
    "not merged (each key keeps its ID) and is listed in merge_conflicts for review; lists of "
    "keys (merge_conflicts.keys, the registry's merged_keys) are JSON lists",
    "top_parent_id: the first round's table for its rows; ror.top_parent over the dump for "
    "offline_ror; the local ID itself for local; none for not_identifiable",
    "city of unit_institution_all: as written; ROR's for ror rows, for local rows city_mode over "
    "the units' written cities (the reader's, else the text's), empty when no unit has one (a "
    "state is never written there)",
    "validation: per stratum the units in unit_id order, drawn with numpy default_rng(seed) in the "
    "order first_round, offline_ror, local, then the 300 shuffled with the same generator; the "
    "human 50 drawn from the 300 per stratum (validation.human_split) with "
    "default_rng(human_seed), then shuffled; a blind "
    "local item shows the type its name suggests (TYPE_RULES) and no parent, so every item shows "
    "the same fields",
    "running: one run per reading at a time (run.lock, held with an exclusive flock for the "
    "run's life, which the kernel releases when the run dies; a lock file left by a run that is "
    "not alive is taken over under the flock with a log line, so two runs started at once after "
    "a crash cannot both take it; a file naming a live process on this host, another host or no "
    "process is refused); a stopped run keeps each batch's count of output failures (no third "
    "attempt), and --retry-failed resets the count of failed batches only; each call runs in its "
    "own session and process group (cli_runner), so a Ctrl-C reaches the run, not the calls: the "
    "first stops dispatching, ends the running calls' process groups (SIGTERM, SIGKILL after "
    "KILL_AFTER_S) and logs as interrupted every call that ends without valid answers, whatever "
    "its exit code (neither an output failure nor an attempt of the two), releases run.lock and "
    "exits non-zero (a SIGTERM does the same; a second Ctrl-C exits at once); a hang-up ends the "
    "run at once (exit 129) unless the run ignores hang-ups (nohup), so a run under nohup or tmux "
    "survives a closed terminal; a result text that parses as the answers JSON is never searched "
    "for limit or infra messages; in production every archived call and label file is made "
    "read-only, and settle-prepare, finalize and merge-apply re-derive every label file from its "
    "archived raw output before using it",
    "pins per stage (read: prepare, run r1, run r2; settle: settle-prepare, run settle, finalize; "
    "resolve: resolve, with the merge candidates and batches; merge: run merge1, run merge2, "
    "merge-apply; assemble; validate: validate-draw; report): a stage's settings, its prompt and "
    "its code (stage_code_sha256: the source, with defaults, of CODE_ROOTS[stage] and of every "
    "function, class and constant they reach in the project, class methods included, less what "
    "an earlier stage pins; of the role tables ROLE_OF, PROMPT_FILES, ANSWER_FIELDS, "
    "ANSWER_BOOLEANS, RENDER and VALIDATE only the stage's own roles' entries); the read stage "
    "also the script's call path of a run (l3c_local.py SCRIPT_CODE_ROOTS: call_reading, "
    "sign_in_check, cli_version, check_batches); cmd_run's dispatch around it is recorded, not "
    "pinned: each run_start log entry holds the commit, the uncommitted paths and the script's "
    "sha256; every step checks the pins of the stages before it against their first manifests "
    "and its own stage's against the first manifest of its stage (the merge stage: its first "
    "merge run); a later stage's rule, prompt or code may change while an earlier stage runs, "
    "and a run needs a commit but not a clean tree (the first merge run, which writes the merge "
    "pin, needs a clean tree)",
    "the candidate's normalization (prep_normalize, prep_clean_written, prep_city_norm, "
    "prep_is_generic, prep_term_words and the PREP_ tables) and the alignment form's special "
    "letters are frozen prepare-time copies of resolve's (27 Nov 2026, before any reading); "
    "resolve's normalize, ABBREVIATIONS, GENERIC_WORDS, CITY_VARIANTS, LEGAL_WORDS and the rest "
    "start equal to them and may be amended after prepare without changing the read stage; the "
    "PREP_ tables and prep_ functions are never edited (prepare exports the prepare-time "
    "abbreviation table, resolve its own)",
)


class GuardError(ValueError):
    """A check that must stop the step (an e-mail address in a message, a changed command)."""


# --------------------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------------------


def check_settings(lr: Mapping[str, Any]) -> dict[str, Any]:
    """The decided local_resolution block as the readings read it; refuses settings that differ
    from what this code implements. Only what every step needs is checked here, all of it read
    from status and reading (a later stage's text may change while an earlier stage runs:
    check_stage_settings). Keys and sentences added under reading are accepted (a "specified:"
    sentence, new keys such as batches or model_check, sentences added to shows or level_rules);
    the one fixed phrase is "40 characters" in reading.alignment_check (what the prompts ask the
    readers to copy). Part of the read stage's code pin: it names no later stage's constant (the
    merge seeds are checked by check_stage_settings)."""
    if lr.get("status") != "decided":
        raise GuardError(f"local_resolution reads status {lr.get('status')!r}, not decided.")
    r = lr["reading"]
    seeds = {k: int(v["seed"]) for k, v in r["readings"].items()}
    problems = []
    if set(seeds) != {"r1", "r2", "settle"}:
        problems.append(f"readings {sorted(seeds)}, expected r1, r2, settle")
    if str(r.get("tools")) != "none":
        problems.append(f"tools {r.get('tools')!r}, expected none")
    if r.get("interface") != "claude_code_cli" or r.get("billing") != "subscription":
        problems.append("interface or billing")
    fields = list(r["answer_fields"])
    if fields[:2] != ["unit_id", "text_start"] or "identifiable" not in fields:
        problems.append(f"answer_fields {fields}")
    if "40 characters" not in " ".join(str(r["alignment_check"]).split()):
        problems.append("alignment_check does not name 40 characters")
    if len(set(seeds.values())) != len(seeds):
        problems.append("seeds are not distinct")
    if problems:
        raise GuardError(
            "local_resolution differs from what the code implements: " + "; ".join(problems)
        )
    return {
        "model": str(r["model"]),
        "effort": str(r["effort"]),
        "batch_size": int(r["batch_size"]),
        "concurrency": int(r["concurrency"]),
        "seeds": seeds,
        "answer_fields": fields,
    }


# The phrases each later stage's settings text must hold (F2): each names a rule the code of
# that stage implements, with its condition (F8: a threshold, "generic too", "both reach the
# same record"), so a text and its code cannot part silently. The resolve-side round (27 Nov
# 2026, evening, before resolve) amended these texts; check_stage_settings checks them in the
# steps of the stage that pins them (the read stage's texts were not amended: its check,
# check_settings, is read-pinned). A test holds the same table as a literal, so an entry cannot
# be dropped from here unnoticed.
STAGE_PHRASES: dict[str, dict[str, tuple[str, ...]]] = {
    "settle": {
        "reading.agreement": (
            "do not give two different cities",
            "compared as the family rule compares cities",
            "changes no settle batch",
            "a city given by one reading only is no difference",
            "known_official_name_r2",
        ),
    },
    "resolve": {
        "normalization": ("unicode nfkc", "digit runs of four or more removed"),
        "key": (
            "ror shows the name is shared",
            "two or more active records with that exact name in the country",
            "the leading part of two or more campus records",
            "city_match form",
            "never a state, a province or a country",
            "reads as a place",
            "no organization-term, generic, street, sub-unit or function word",
            "generic_key_without_city",
            "generic_key_by_region",
            "l2 unit_key",
            "shared_name_key_without_city",
            # revised_3 round (F1, R3-F3)
            "the reader's campus_or_city when the l8 parser reads it as a city or it is one of "
            "the unit's text cities",
            "else the reader's city unless the parser reads it as only a state or a country",
            "nor a word with two capitals in a row before a small letter",
        ),
        "ror_lookup.accept": (
            "the one in the unit's city when exactly one is (flag link_by_city), "
            "a generic name too",
            "kept and flagged when ror gives several",
            "for non-generic names only (flag link_folded)",
            # revised_3 round (F1, Q1, Q4, Q3)
            "exactly one active record whose normalized name equals the tried name",
            "as decided and kept by revised_3",
            "ue, oe and ae inside a word, after a letter and before a consonant, read as u, o "
            "and a on both sides",
            "the city-suffix retry (flag link_city_suffix)",
            # revised_3 review (R3A-2): the folded retry's rules and the retry's place
            "with the same one-record, country, family and successor rules",
            "and last the city-suffix retry",
        ),
        "ror_lookup.family_rule": (
            "counts only campus records",
            "closing the added words",
            "it is accepted only if its city equals the unit's city",
            "link_campus_in_city",
            # revised_3 round (Q2)
            'whose ror name (ror_display) ends in "system" does not count when another campus '
            "record of the family is in the unit's city",
            "link_system_stepped_aside",
            "a system record that is the only member in the city still links",
            "an exact match is unchanged",
            "parent and child links are not used",
            # revised_3 review (R3A-2): the System rule's scope
            "in this campus pick a campus record",
        ),
        "ror_lookup.cities": (
            "campus or branch words dropped",
            "inside the institution's own name",
            "ae, oe and ue read as a, o and u inside a word before a consonant",
        ),
        "ror_lookup.retries": (
            "the exact lookups of institution_name and then of the known names come first",
            "the campus pick of family_rule (flag link_campus_in_city), then the folded retry",
            # revised_3 round (Q3)
            "last, only when no name links by any of these, the city-suffix retry of each name",
            "with the removed city as the rest's only city",
            "generic remainders too",
            "a rest of one word written as an acronym is not looked up",
            "the link stands only when its record lies in that city",
            "link_city_suffix",
            # revised_3 review (R3A-2): the rest's rules and the words removed
            "the exact rules of accept (the city pick included)",
            "the campus pick of family_rule (its system rule included)",
            "for every name, generic remainders too",
            "(institution_name, then the known names",
            'less a closing "campus" or "branch" word',
            "less a trailing city of the unit's cities (one to three words",
            "(the record found, before r4's successor walk)",
            # revised_3 review (R3A-3, R3A-4): the names retried, the acronym rule, the flags
            "whose own exact lookup found no record",
            "a campus family with no one campus in the unit's city included",
            "not a name with several records or an inactive record, or one written as an acronym",
            "not by the folded retry",
            "unless it is a record's own name in the country",
            "also link_by_city or link_campus_in_city when the rest's record was taken by the "
            "city pick or the campus pick",
            # revised_4 (campus_word_rest_city)
            'a generic rest left by removing only the closing "campus" or "branch" word links '
            "only when its record (found the same way) lies in one of the unit's cities",
        ),
        "ror_lookup.known_names": (
            "both are looked up",
            "both reach the same record",
            "finds nothing",
        ),
        "local_ids.merge_check": (
            "jaccard at least 0.8",
            "a subset of the other's with at least two tokens",
            "equal without spaces",
            "two keys of one name that carry their cities are not paired",
            "pairs only with keys of its city",
            "every pair of keys inside a group",
            "a clique",
            "never read in part",
            # revised_3 round (F1)
            "a pair is merged only when both say same institution",
            "the id of its member key with the most units",
        ),
    },
    "assemble": {"output": ("the city as written", "json lists of keys", "empty when none")},
    "report": {
        "validation.limitations": (
            "rm8",
            "od-7",
            "od-8",
            "rb9",
            "family_no_link_without_city",
            "cross_route_family",
            "r3-f3",
            "r3-q2",
            "r3-q4",
            # revised_3 review (RD1, RD2)
            "r3-q3a",
            "r3-q3b",
        ),
    },
}


def _setting_text(lr: Mapping[str, Any], path: str) -> str:
    v: Any = lr
    for k in path.split("."):
        v = v.get(k) if isinstance(v, Mapping) else None
    if isinstance(v, list | tuple):
        v = " ".join(str(x) for x in v)
    elif isinstance(v, Mapping):
        v = " ".join(f"{k} {x}" for k, x in v.items())
    return " ".join(str(v or "").split()).casefold()


def check_stage_settings(lr: Mapping[str, Any], stage: str) -> None:
    """The checks of a later stage's settings, run only by the steps of that stage: the phrases
    of STAGE_PHRASES; the merge seeds named in local_ids.merge_check and distinct from the
    readings' seeds, and the component cap named there (resolve writes the merge batches with
    MERGE_SEEDS and MERGE_COMPONENT_CAP); the validation strata named as VALIDATION_STRATA and
    summing to n, and validation.human_split splitting human_n over them (validate-draw). The
    read stage has none (its steps run check_settings)."""
    problems = []
    for path, phrases in STAGE_PHRASES.get(stage, {}).items():
        text = _setting_text(lr, path)
        problems += [f"{path} does not say {p!r}" for p in phrases if p not in text]
    if stage in ("resolve", "merge"):
        merge_text = " ".join(str(lr["local_ids"]["merge_check"]).split())
        for s in MERGE_SEEDS.values():
            if str(s) not in merge_text:
                problems.append(f"merge seed {s} not in local_ids.merge_check")
        read_seeds = [int(v["seed"]) for v in lr["reading"]["readings"].values()]
        all_seeds = [*read_seeds, *MERGE_SEEDS.values()]
        if len(set(all_seeds)) != len(all_seeds):
            problems.append("the merge seeds are not distinct from the readings' seeds")
    if stage == "resolve":
        cap = f"more than {MERGE_COMPONENT_CAP} keys"
        if cap not in _setting_text(lr, "local_ids.merge_check"):
            problems.append(f"local_ids.merge_check does not say {cap!r}")
    if stage == "validate":
        v = lr["validation"]
        strata = {str(k): int(x) for k, x in v["strata"].items()}
        if set(strata) != set(VALIDATION_STRATA):
            problems.append(f"validation strata {sorted(strata)}, not {list(VALIDATION_STRATA)}")
        if int(v["n"]) != sum(strata.values()):
            problems.append("validation strata do not sum to n")
        split = v.get("human_split")
        if not isinstance(split, Mapping):
            problems.append("validation.human_split is missing")
        else:
            split = {str(k): int(x) for k, x in split.items()}
            if set(split) != set(strata) or sum(split.values()) != int(v["human_n"]):
                problems.append("validation.human_split does not split human_n over the strata")
            elif any(split[k] > strata[k] for k in split):
                problems.append("validation.human_split draws more than a stratum holds")
    if problems:
        raise GuardError(
            "local_resolution differs from what the code implements: " + "; ".join(problems)
        )


def human_split(n: int, strata: Sequence[str]) -> dict[str, int]:
    """The human check's split over the strata: n as even as possible, the remainder to the
    first strata (50 over three: 17, 17, 16, as the settings give it)."""
    base, extra = divmod(int(n), len(strata))
    return {s: base + (1 if i < extra else 0) for i, s in enumerate(strata)}


# --------------------------------------------------------------------------------------
# Masking (before anything is written or sent)
# --------------------------------------------------------------------------------------

_EMAIL_INTRO_URL = re.compile(units_v2.EMAIL_INTRO_URL)
_EMAIL_INTRO = re.compile(units_v2.EMAIL_INTRO)
_EMAIL = re.compile(units_v2.EMAIL)
_EMAIL_INTRO_TRAILING = re.compile(units_v2.EMAIL_INTRO_TRAILING)
_AT_DOMAIN = re.compile(r"[^\s,;()\[\]]*@[^\s,;()\[\]]*\.[^\s,;()\[\]]+")
_URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
_HONORIFIC = re.compile(r"[(\[]\s*(?:mr|ms|mrs|miss|dr|prof)\.?\s[^)\]]*(?:[)\]]|$)", re.I)
_INITIALS = re.compile(
    r"[(\[]\s*(?:[A-Z][a-z]?\.\s*-?\s*){1,4}(?:[,;]\s*(?:[A-Z][a-z]?\.\s*-?\s*){1,4})*(?:[)\]]|$)"
)
# Dotted place abbreviations in brackets inside a written name are not a person's initials:
# "Glens Falls (N.Y.) Hospital" was the one place among the 205 masked spans of the real units
# (verification of 27 Nov 2026). A bracket holding exactly one of these is kept when the name
# goes on after it; at the end of a segment it stays masked ("..., United Kingdom (D.C.)" holds
# an author's initials).
PLACE_ABBREVIATIONS = frozenset(
    "N.Y. N.J. N.C. S.C. N.H. N.M. N.D. S.D. R.I. D.C. W.Va. U.K. U.S. U.S.A. U.A.E.".split()
)
_NAME_GOES_ON = re.compile(r"\s*[^\W\d_]")


def _initials_or_place(m: re.Match[str]) -> str:
    inner = re.sub(r"[\s()\[\]]", "", m.group(0))
    goes_on = _NAME_GOES_ON.match(m.string, m.end()) is not None
    return m.group(0) if inner in PLACE_ABBREVIATIONS and goes_on else "[initials]"


TITLES = frozenset(
    {
        "biostatistician",
        "statistician",
        "consultant",
        "professor",
        "researcher",
        "student",
        "physician",
        "independent researcher",
        "independent consultant",
    }
)
_DEGREES = frozenset(d.casefold() for d in geo.DEGREES)
# "<First M. Last> is a doctoral student in ...": a leading run of one to four capitalized
# words or initials, at the start or after a comma, semicolon or full stop (". <Name> is
# working on ..." after a country keeps the country), before "is/was a|an|the|currently|..."
_NAME_SENTENCE = re.compile(
    r"(?:^|(?<=[,;.]))(\s*)((?:\[(?:initials|name)\]\s*)?(?:(?:[A-Z][\w'\-]*|[A-Z]\.)\s+){1,4})"
    r"(?=(?:is|was)\s+(?:a|an|the|currently|"
    r"working|employed|based|with|now)\b)"
)
_PHONE = re.compile(
    r"(?i)\b(?:tel|telephone|phone|ph|fax|mobile|cell)\b\.?\s*(?:no\.?|number)?\s*[:.]?\s*"
    r"\+?\(?\d[\d\s()./\-]{5,}\d"
)
# Invisible letters that NFKC keeps (Hangul fillers, the Braille blank), removed with the
# format characters (category Cf: right-to-left marks, zero-width spaces, soft hyphens).
_INVISIBLE = frozenset("\u115f\u1160\u3164\uffa0\u2800")
_OVERLAY = {"o\u0337": "ø", "o\u0338": "ø", "O\u0337": "Ø", "O\u0338": "Ø"}


def visible_text(text: Any) -> str:
    """The text as it is stored, shown to the readers and compared: NFKC (fullwidth forms to
    ASCII), format characters and invisible filler letters removed, an o with a slash overlay
    written ø, a combining mark that is left on a Latin letter after composition dropped,
    whitespace collapsed. Found in the real units: a right-to-left mark at the start, Hangul
    fillers, fullwidth parentheses and commas, "Ho\u0337rsholm"."""
    t = unicodedata.normalize("NFKC", str(text or ""))
    for k, v in _OVERLAY.items():
        t = t.replace(k, v)
    out: list[str] = []
    for c in t:
        if c in _INVISIBLE or unicodedata.category(c) == "Cf":
            continue
        if unicodedata.combining(c) and out and ord(out[-1]) < 0x250:
            continue
        out.append(c)
    return " ".join("".join(out).split())


def mask_text(text: Any, pattern: re.Pattern[str]) -> tuple[str, tuple[str, ...]]:
    """The text as it may be written or sent (visible_text, then masked), and what was masked
    (email, url, phone, name, initials). `pattern` is the organization-term pattern (a segment
    holding a term is never a name)."""
    t = visible_text(text)
    what: list[str] = []

    def sub(p: re.Pattern[str], repl: Any, label: str) -> None:
        nonlocal t
        new = p.sub(repl, t)
        if new != t:
            what.append(label)
            t = new

    sub(_EMAIL_INTRO_URL, "[email]", "email")
    sub(_EMAIL_INTRO, "", "email")
    sub(_EMAIL, "[email]", "email")
    sub(_EMAIL_INTRO_TRAILING, "", "email")
    sub(_AT_DOMAIN, "[email]", "email")
    sub(_URL, "[url]", "url")
    sub(_PHONE, "[phone]", "phone")
    sub(_HONORIFIC, "[name]", "name")
    sub(_INITIALS, _initials_or_place, "initials")
    sub(
        _NAME_SENTENCE,
        lambda m: m.group(0) if pattern.search(m.group(2)) else f"{m.group(1)}[name] ",
        "name",
    )
    parts = t.split(",")
    for i in range(len(parts) - 1):
        nxt = parts[i + 1].strip().strip(".").casefold()
        if (
            (nxt in TITLES or nxt in _DEGREES)
            and not pattern.search(parts[i])
            and 1 <= len(parts[i].split()) <= 4
            and parts[i].strip() != "[name]"
        ):
            parts[i] = " [name]" if i else "[name]"
            what.append("name")
    t = re.sub(r"[ \t]{2,}", " ", ",".join(parts)).strip()
    if ror.has_email(t):
        raise GuardError("A masked text still holds an e-mail address. Nothing is written.")
    return t, tuple(sorted(set(what)))


# --------------------------------------------------------------------------------------
# Normalization, generic names, keys
# --------------------------------------------------------------------------------------

# Two sets of the same rules. The prepare-time set (PREP_ tables, prep_ functions) belongs to the
# read stage: the candidate (rule_candidate, vocabulary) and the alignment form use it, and its
# output is frozen in units.parquet and the batches at prepare. Resolve's set (ABBREVIATIONS,
# GENERIC_WORDS, CITY_VARIANTS, normalize, city_norm, is_generic, ...) is local_resolution's
# normalization and key, read by the agreement, resolve and later steps; it starts as a copy of
# the prepare-time set and may be amended after prepare without changing the read stage's pin
# (stage_code_sha256). The read stage never calls resolve's set. Never edit a PREP_ table or a
# prep_ function: they are what prepare froze (a test holds their snapshot); amend resolve's.

# The explicit abbreviation table (local_resolution.normalization): a token, casefolded and
# without punctuation, is replaced by its expansion. Spelling variants of one word are listed as
# well (centre, organisation, programme). Exported with the outputs (abbreviation_table).
PREP_ABBREVIATIONS: dict[str, str] = {
    "univ": "university",
    "univers": "university",
    "hosp": "hospital",
    "hosps": "hospitals",
    "inst": "institute",
    "instit": "institute",
    "insts": "institutes",
    "med": "medical",
    "ctr": "center",
    "cntr": "center",
    "centre": "center",
    "centres": "centers",
    "natl": "national",
    "coll": "college",
    "sch": "school",
    "schl": "school",
    "fac": "faculty",
    "dept": "department",
    "depts": "departments",
    "div": "division",
    "lab": "laboratory",
    "labs": "laboratories",
    "res": "research",
    "sci": "science",
    "scis": "sciences",
    "assoc": "association",
    "soc": "society",
    "acad": "academy",
    "fdn": "foundation",
    "gen": "general",
    "intl": "international",
    "mem": "memorial",
    "hlth": "health",
    "svc": "service",
    "svcs": "services",
    "dist": "district",
    "mt": "mount",
    "st": "saint",
    "ste": "sainte",
    "organisation": "organization",
    "organisations": "organizations",
    "programme": "program",
}
# Letters NFKD does not decompose: transliterated before the ASCII step ("Łódź" is "lodz").
PREP_SPECIAL_LETTERS = str.maketrans(
    {
        "ß": "ss",
        "æ": "ae",
        "Æ": "AE",
        "ø": "o",
        "Ø": "O",
        "œ": "oe",
        "Œ": "OE",
        "ł": "l",
        "Ł": "L",
        "đ": "d",
        "Đ": "D",
        "ı": "i",
        "þ": "th",
        "Þ": "Th",
        "ð": "d",
    }
)
_PREP_BRACKETS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|\([^()]*$|\[[^\[\]]*$")
PREP_POSTAL_CODES = (
    re.compile(r"\b[A-Z]{1,3}[- ]?\d{4,6}(?:[- ]\d{3,4})?\b"),  # D-80333, CH-4031
    re.compile(r"\b\d{3}[- ]?\d{2,4}\b(?=\s*$)"),  # 171 77 at the end
    re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b"),  # UK postcode
    re.compile(r"\b[A-Z]\d[A-Z]\s?\d[A-Z]\d\b"),  # Canadian postcode
    re.compile(r"\b\d{4,}(?:[- ]\d+)?\b"),  # bare digit runs of four or more
)
_PREP_NON_ALNUM = re.compile(r"[^a-z0-9]+")
# A number after one of these words is the institution's own number, never a postal code
# ("Centre d'Investigation Clinique 1436", "CIC 1402", "INSERM U1016", "UMR 5203").
PREP_NUMBERED_WORDS = frozenset(
    "cic u umr umrs ums ea ur ura upr erl fre uar inserm unit unite unité clinique no nr "
    "number".split()
)
_PREP_LEAD_WORD = re.compile(r"^([^\W\d_]+)")
_PREP_TRAILING_WORD = re.compile(r"([^\W\d_]+)\.?[\s\-]*$")

# The code's listed generic words (local_resolution.key): with the organization terms and the
# function words, a name made only of these needs its city ("university hospital", "ministry
# of health", "general hospital", "medical college", "government medical college", "veterans
# administration medical center", "hospital of traditional chinese medicine").
PREP_GENERIC_WORDS = frozenset(
    """
medical medicine general teaching regional district central clinical research children
childrens child women womens maternity community county provincial municipal affiliated
first second third fourth fifth sixth seventh eighth ninth tenth people peoples graduate school
faculty health sciences science public private state national technical technology eye heart
cancer diabetes care services service unit main memorial veterans affairs va s university
hospital hospitals center centre institute college clinic academic integrated sanitaria
administration engineering government civil military army naval navy air force police railway
maternal kidney dental nursing pediatric paediatric psychiatric rehabilitation referral
tertiary polyclinic biomedical traditional chinese salud saude hospitalier universitaire
universitario universitaria universitatsklinikum universitatsspital azienda ospedaliera
policlinico universitair ziekenhuis fakultat facultad faculdade medizinische chu city town
rural urban disease diseases control prevention hygiene station bureau commission specialty
speciality specialist multispecialty primary family infirmary dispensary oncology cardiology
ophthalmology orthopedic orthopaedic trauma emergency surgical surgery internal education
pharmaceutical pharmacy
""".split()
)


# Cities: the normalized name, a trailing administrative word dropped ("Goyang-si", "Mexico
# City") and the native and English forms of a few cities made one; compared without spaces
# ("Ha Noi" and "Hanoi").
PREP_CITY_SUFFIXES = frozenset({"si", "shi", "gun", "gu", "ku", "city"})
PREP_CITY_VARIANTS = {
    "munchen": "munich",
    "muenchen": "munich",
    "koln": "cologne",
    "koeln": "cologne",
    "wien": "vienna",
    "roma": "rome",
    "milano": "milan",
    "napoli": "naples",
    "torino": "turin",
    "firenze": "florence",
    "genova": "genoa",
    "venezia": "venice",
    "padova": "padua",
    "praha": "prague",
    "warszawa": "warsaw",
    "cracow": "krakow",
    "lisboa": "lisbon",
    "bruxelles": "brussels",
    "brussel": "brussels",
    "antwerpen": "antwerp",
    "gent": "ghent",
    "louvain": "leuven",
    "den haag": "hague",
    "s gravenhage": "hague",
    "kobenhavn": "copenhagen",
    "goteborg": "gothenburg",
    "sevilla": "seville",
    "geneve": "geneva",
    "genf": "geneva",
    "zuerich": "zurich",
    "beograd": "belgrade",
    "bucuresti": "bucharest",
    "athina": "athens",
    "moskva": "moscow",
    "sankt peterburg": "saint petersburg",
    "kiev": "kyiv",
    "nurnberg": "nuremberg",
    "hannover": "hanover",
    "frankfurt am main": "frankfurt",
    "ciudad de mexico": "mexico",
    "teheran": "tehran",
    "peking": "beijing",
    "bombay": "mumbai",
    "madras": "chennai",
    "calcutta": "kolkata",
    "bangalore": "bengaluru",
    "gurgaon": "gurugram",
    "saigon": "ho chi minh",
}


PREP_LEGAL_WORDS = frozenset(
    "co ltd inc llc llp corp corporation company limited plc gmbh ag pvt pty private sa bv as "
    "srl spa kk".split()
)


def _prep_keep_number(m: re.Match[str]) -> bool:
    lead = _PREP_LEAD_WORD.match(m.group(0))
    if lead and lead.group(1).casefold() in PREP_NUMBERED_WORDS:
        return True
    before = _PREP_TRAILING_WORD.search(m.string[: m.start()])
    return bool(before) and before.group(1).casefold() in PREP_NUMBERED_WORDS


def prep_clean_written(text: Any) -> str:
    """clean_written as at prepare: the candidate's (read stage)."""
    t = _EMAIL.sub(" ", rp.nfc(str(text or "")))
    t = _URL.sub(" ", t)
    t = _PREP_BRACKETS.sub(" ", t)
    for p in PREP_POSTAL_CODES:
        t = p.sub(lambda m: m.group(0) if _prep_keep_number(m) else " ", t)
    return " ".join(t.split()).strip(" ,;:-–—/.&")


def prep_normalize(text: Any) -> str:
    """normalize as at prepare: the candidate's (read stage)."""
    t = prep_clean_written(text).translate(PREP_SPECIAL_LETTERS).replace("&", " and ")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(" " if unicodedata.category(c)[0] in "PSZ" else c for c in t)
    t = t.encode("ascii", "ignore").decode("ascii").casefold()
    words = [PREP_ABBREVIATIONS.get(w, w) for w in _PREP_NON_ALNUM.sub(" ", t).split()]
    words = [
        w
        for i, w in enumerate(words)
        if not (w.isdigit() and len(w) >= 4 and (i == 0 or words[i - 1] not in PREP_NUMBERED_WORDS))
    ]
    while words and words[0] == "the":
        words = words[1:]
    return " ".join(words)


def prep_city_norm(text: Any) -> str:
    """city_norm as at prepare: the candidate's text cities (read stage)."""
    words = prep_normalize(text).split()
    while len(words) > 1 and words[-1] in PREP_CITY_SUFFIXES:
        words = words[:-1]
    c = " ".join(words)
    return PREP_CITY_VARIANTS.get(c, c)


def prep_term_words(terms: Iterable[str]) -> frozenset[str]:
    """term_words as at prepare: the candidate's generic rule (read stage)."""
    return frozenset(w for t in terms for w in prep_normalize(t).split())


_PREP_FUNCTION_WORDS = frozenset(prep_normalize(w) for w in rp.FUNCTION_WORDS) - {""}


def prep_is_generic(name_norm: str, terms: frozenset[str]) -> bool:
    """is_generic as at prepare: the candidate's generic rule (read stage)."""
    words = name_norm.split()
    return bool(words) and all(
        w in terms or w in _PREP_FUNCTION_WORDS or w in PREP_GENERIC_WORDS for w in words
    )


# Resolve's normalization, keys and generic words (local_resolution.normalization and key; stage
# resolve). They start as copies of the prepare-time tables; amend these, never the PREP_ ones,
# after prepare. The settle stage's agreement uses the PREP_ forms (reading_key, agreement_city).
ABBREVIATIONS: dict[str, str] = dict(PREP_ABBREVIATIONS)
SPECIAL_LETTERS: dict[int, str] = dict(PREP_SPECIAL_LETTERS)
_BRACKETS = _PREP_BRACKETS
POSTAL_CODES = PREP_POSTAL_CODES
_NON_ALNUM = _PREP_NON_ALNUM
NUMBERED_WORDS = PREP_NUMBERED_WORDS
_LEAD_WORD = _PREP_LEAD_WORD
_TRAILING_WORD = _PREP_TRAILING_WORD
# Amended in the resolve-side round (27 Nov 2026, evening, before resolve; RM6): descriptive words
# whose names several institutions share in different cities ("Federal Medical Centre" in
# Abeokuta and in Umuahia, "Health Management Center", "College of Life Sciences", "Rural Health
# Resource Center", "Higher Institute of Engineering and Technology"), and "translational": a
# CTSI ("Clinical and Translational Science Institute") is one of many, one per university, so
# its local key carries its city. Being generic does not keep a name from the decided city pick
# (ror_lookup.accept): Tufts' CTSI, Boston, takes Boston University's CTSI record (04hs54263), the
# only Boston one, a known wrong pick that Uday kept as decided (revised_3.city_pick_generic_names).
GENERIC_WORDS = PREP_GENERIC_WORDS | frozenset(
    """
federal management information examination physical life geriatric cardiovascular resource
resources higher pathology neuroscience neurosciences translational
""".split()
)
CITY_SUFFIXES = PREP_CITY_SUFFIXES
# Amended in the resolve-side round (RM10, OD-5): renamed and older English names of cities, and
# the forms ROR and the units spell differently, made one (compared as city_match, which also
# folds the German ue/oe/ae transliterations; ß is ss already). The settle stage's agreement
# compares cities with its own literal copy of this table (_SETTLE_ROUND_VARIANTS), so this
# table may be amended after settle-prepare without changing the settle pin.
RESOLVE_CITY_VARIANTS: dict[str, str] = {
    "calicut": "kozhikode",
    "trichy": "tiruchirappalli",
    "tiruchchirappalli": "tiruchirappalli",
    "tiruchirapalli": "tiruchirappalli",
    "trichinopoly": "tiruchirappalli",
    "poona": "pune",
    "baroda": "vadodara",
    "mysore": "mysuru",
    "mangalore": "mangaluru",
    "belgaum": "belagavi",
    "hubli": "hubballi",
    "trivandrum": "thiruvananthapuram",
    "cochin": "kochi",
    "pondicherry": "puducherry",
    "benares": "varanasi",
    "banaras": "varanasi",
    "allahabad": "prayagraj",
    "cawnpore": "kanpur",
    "simla": "shimla",
    "tanjore": "thanjavur",
    "tuticorin": "thoothukudi",
    "quilon": "kollam",
    "alleppey": "alappuzha",
    "palghat": "palakkad",
    "cannanore": "kannur",
    "trichur": "thrissur",
    "gauhati": "guwahati",
    "vizag": "visakhapatnam",
    "new delhi": "delhi",
    "amoy": "xiamen",
    "tientsin": "tianjin",
    "nanking": "nanjing",
    "chungking": "chongqing",
    "be er sheva": "beer sheva",
    "beersheba": "beer sheva",
    "dae": "daegu",  # "Dae-gu": the "gu" suffix is dropped first
}
CITY_VARIANTS: dict[str, str] = {**PREP_CITY_VARIANTS, **RESOLVE_CITY_VARIANTS}
LEGAL_WORDS = PREP_LEGAL_WORDS
# The folded retry of the lookup (ror_lookup.accept): legal-form words a company's name may end
# with, single ("Medtronic, Inc.", "Bayer AG", "Antaros Medical AB") and split by the
# normalization into letters ("S.A.", "B.V.", "L.L.C.", "A/S").
FOLD_LEGAL_WORDS = LEGAL_WORDS | frozenset(
    "ab oy oyj asa kg kgaa se nv sarl sas lda ltda bhd sdn pte incorporated limited llp".split()
)
FOLD_LEGAL_SEQUENCES = (
    ("s", "p", "a"),
    ("s", "a", "s"),
    ("s", "r", "l"),
    ("l", "l", "c"),
    ("s", "a"),
    ("s", "l"),
    ("b", "v"),
    ("n", "v"),
    ("a", "s"),
    ("a", "g"),
)
# The German transliterations ae, oe and ue read as a, o and u inside a word, after a letter and
# before a consonant ("duesseldorf", "tuebingen", "goettingen", "koeln"): RB8 found that a fold of
# every ae, oe and ue, across words and at their ends, made three pairs of Japanese ROR cities one
# (Saga and Sagae, Saka and Sakae Ku, Uda Shi and Ueda) and folded across word boundaries
# ("reggio emilia"); this form makes no two cities of one country in the v2.16 dump one.
_DIGRAPH_FOLD = re.compile(r"(?<=[a-z])(ae|oe|ue)(?=[b-df-hj-np-tv-xz])")


def _keep_number(m: re.Match[str]) -> bool:
    lead = _LEAD_WORD.match(m.group(0))
    if lead and lead.group(1).casefold() in NUMBERED_WORDS:
        return True
    before = _TRAILING_WORD.search(m.string[: m.start()])
    return bool(before) and before.group(1).casefold() in NUMBERED_WORDS


def clean_written(text: Any) -> str:
    """A name as written, cleaned: Unicode NFKC first (full-width brackets and digits are then
    removed like their ASCII forms: 'Ｔｏｋｙｏ Univ （ＪＰ）'; F14), e-mails and links out,
    bracketed text and postal codes removed (not an institution's own number: NUMBERED_WORDS),
    whitespace collapsed, edge punctuation stripped."""
    t = _EMAIL.sub(" ", unicodedata.normalize("NFKC", rp.nfc(str(text or ""))))
    t = _URL.sub(" ", t)
    t = _BRACKETS.sub(" ", t)
    for p in POSTAL_CODES:
        t = p.sub(lambda m: m.group(0) if _keep_number(m) else " ", t)
    return " ".join(t.split()).strip(" ,;:-–—/.&")


def normalize(text: Any) -> str:
    """Unicode NFKD to ASCII, casefold, "&" to "and", bracketed text removed, punctuation to
    spaces, the abbreviation table, a leading "the" dropped, postal codes removed, whitespace
    collapsed. One function for unit names, ROR names and cities."""
    t = clean_written(text).translate(SPECIAL_LETTERS).replace("&", " and ")
    t = unicodedata.normalize("NFKD", t)
    # punctuation, symbols and separators outside ASCII become spaces before the ASCII step, so
    # "Necker–Enfants" (an en dash) is two words; combining accents are then dropped
    t = "".join(" " if unicodedata.category(c)[0] in "PSZ" else c for c in t)
    t = t.encode("ascii", "ignore").decode("ascii").casefold()
    words = [ABBREVIATIONS.get(w, w) for w in _NON_ALNUM.sub(" ", t).split()]
    words = [
        w
        for i, w in enumerate(words)
        if not (w.isdigit() and len(w) >= 4 and (i == 0 or words[i - 1] not in NUMBERED_WORDS))
    ]
    while words and words[0] == "the":
        words = words[1:]
    return " ".join(words)


def city_norm(text: Any) -> str:
    """A city as keys and comparisons use it (see CITY_SUFFIXES and CITY_VARIANTS)."""
    words = normalize(text).split()
    while len(words) > 1 and words[-1] in CITY_SUFFIXES:
        words = words[:-1]
    c = " ".join(words)
    return CITY_VARIANTS.get(c, c)


def _fold_digraphs(word: str) -> str:
    return _DIGRAPH_FOLD.sub(lambda m: m.group(1)[0], word)


def city_match(text: Any) -> str:
    """The form two cities are compared in, and the city of a key: city_norm, the German
    transliterations ae, oe and ue read as a, o and u inside each word (_DIGRAPH_FOLD:
    'Duesseldorf' and 'Düsseldorf', 'Tuebingen' and 'Tübingen'; not 'Sagae', 'Ueda'), spaces
    removed. Both sides are folded alike, so equal cities stay equal."""
    return "".join(_fold_digraphs(w) for w in city_norm(text).split())


# The settle stage's own copy of the city comparison (reading.agreement: the cities "compared as
# the family rule compares cities"), as the resolve-side round left city_match: the prepare-time
# normalization (prep_normalize, frozen), the city suffixes, this round's variants and the
# digraph fold. Pinned with the settle stage, so a later amendment of resolve's city_match,
# normalize or CITY_VARIANTS changes no settle batch and no final answer (F6).
# The variants are a literal copy of RESOLVE_CITY_VARIANTS as the resolve-side round left it, not
# a reference to it: built from that table at import, one entry added to it later changed this
# value and so the settle pin, which after settle-prepare would stop every later step (final
# check of the round, 27 Nov 2026). Resolve may amend its own table; this copy stays.
_SETTLE_ROUND_VARIANTS: dict[str, str] = {
    "calicut": "kozhikode",
    "trichy": "tiruchirappalli",
    "tiruchchirappalli": "tiruchirappalli",
    "tiruchirapalli": "tiruchirappalli",
    "trichinopoly": "tiruchirappalli",
    "poona": "pune",
    "baroda": "vadodara",
    "mysore": "mysuru",
    "mangalore": "mangaluru",
    "belgaum": "belagavi",
    "hubli": "hubballi",
    "trivandrum": "thiruvananthapuram",
    "cochin": "kochi",
    "pondicherry": "puducherry",
    "benares": "varanasi",
    "banaras": "varanasi",
    "allahabad": "prayagraj",
    "cawnpore": "kanpur",
    "simla": "shimla",
    "tanjore": "thanjavur",
    "tuticorin": "thoothukudi",
    "quilon": "kollam",
    "alleppey": "alappuzha",
    "palghat": "palakkad",
    "cannanore": "kannur",
    "trichur": "thrissur",
    "gauhati": "guwahati",
    "vizag": "visakhapatnam",
    "new delhi": "delhi",
    "amoy": "xiamen",
    "tientsin": "tianjin",
    "nanking": "nanjing",
    "chungking": "chongqing",
    "be er sheva": "beer sheva",
    "beersheba": "beer sheva",
    "dae": "daegu",  # "Dae-gu": the "gu" suffix is dropped first
}
SETTLE_CITY_VARIANTS: dict[str, str] = {**PREP_CITY_VARIANTS, **_SETTLE_ROUND_VARIANTS}
_SETTLE_DIGRAPH_FOLD = re.compile(r"(?<=[a-z])(ae|oe|ue)(?=[b-df-hj-np-tv-xz])")
_SETTLE_CAMPUS_WORDS = frozenset({"campus", "campuses", "branch"})
_SETTLE_CONNECTORS = frozenset({"at", "in", "the", "of", "de", "di", "du"})


def settle_city_match(value: Any) -> str:
    """A reading's campus_or_city as the agreement compares it: campus and branch words and the
    connectors left at the ends dropped (as strip_campus), then city_match's steps on the
    prepare-time normalization ('Shabestar Branch' is Shabestar; 'New Delhi' is Delhi;
    'Duesseldorf' is Düsseldorf)."""
    words = [w for w in prep_normalize(value).split() if w not in _SETTLE_CAMPUS_WORDS]
    while words and words[0] in _SETTLE_CONNECTORS:
        words = words[1:]
    while words and words[-1] in _SETTLE_CONNECTORS:
        words = words[:-1]
    while len(words) > 1 and words[-1] in PREP_CITY_SUFFIXES:
        words = words[:-1]
    c = " ".join(words)
    c = SETTLE_CITY_VARIANTS.get(c, c)
    return "".join(_SETTLE_DIGRAPH_FOLD.sub(lambda m: m.group(1)[0], w) for w in c.split())


def abbreviation_table(table: Mapping[str, str] | None = None) -> pd.DataFrame:
    """The abbreviation table as exported: resolve's (ABBREVIATIONS) by default; prepare exports
    the prepare-time table the candidate used (PREP_ABBREVIATIONS), resolve its own, which may
    have been amended after prepare."""
    rows = sorted((ABBREVIATIONS if table is None else table).items())
    return pd.DataFrame(rows, columns=["token", "expansion"])


def term_words(terms: Iterable[str]) -> frozenset[str]:
    """The normalized words of the organization terms (second_pass.organization_terms)."""
    return frozenset(w for t in terms for w in normalize(t).split())


_FUNCTION_WORDS = frozenset(normalize(w) for w in rp.FUNCTION_WORDS) - {""}


def is_generic(name_norm: str, terms: frozenset[str]) -> bool:
    """A name made only of organization terms, function words and the listed generic words."""
    words = name_norm.split()
    return bool(words) and all(
        w in terms or w in _FUNCTION_WORDS or w in GENERIC_WORDS for w in words
    )


def unit_key(name_norm: str, country: str, city: str, with_city: bool) -> str:
    """normalized name | country (ISO-2); a key that carries its city (a generic name, a shared
    name with a city: resolve_unit) also | city (the city_match form)."""
    key = f"{name_norm}|{country}"
    return f"{key}|{city}" if with_city else key


def local_id(key: str) -> str:
    """LOC- and the first 10 hex characters of sha256(key)."""
    return "LOC-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:10]


def normalize_country(code: Any) -> tuple[str, list[str]]:
    cc = str(code or "").strip().upper()
    if cc in COUNTRY_ALIASES:
        return COUNTRY_ALIASES[cc], ["country_code_alias"]
    return cc, []


_ACRONYM = re.compile(r"^[A-Z0-9&.\-]{2,12}$")


def is_acronym(written: Any) -> bool:
    """A name written as an acronym: one token of 2-12 capitals, digits, &, . or -, with two
    letters or more ("UCSF", "AIIMS", "U.C.L.A.")."""
    w = clean_written(written).strip(" .,")
    return bool(_ACRONYM.match(w)) and sum(c.isalpha() for c in w) >= 2


# --------------------------------------------------------------------------------------
# The rule-based candidate
# --------------------------------------------------------------------------------------

_LEADING = re.compile(r"^[\W\d_]+")
CENTER_LEAD = re.compile(
    r"^(?:the\s+)?(?:center|centre|centro|institute|institut|instituto|istituto)\s+"
    r"(?:for|of|de|di|für|fur|on)(?!\w)",
    re.IGNORECASE,
)
KEY_LAB = re.compile(r"^(?:the\s+)?(?:state\s+)?key\s+lab", re.IGNORECASE)
RESEARCH_GROUP = re.compile(r"(?<!\w)(?:research|study|working)\s+group(?!\w)", re.IGNORECASE)
GROUP_LEAD = re.compile(r"^(?:the\s+)?group\s+(?:of|for|on|in)(?!\w)", re.IGNORECASE)
HOST_TERM = re.compile(
    r"(?<!\w)(?:universit(?:y|ies)|universidad|universidade|universit[aà]|universit[äa]t"
    r"|universit[ée]|universiteit|universitet|uniwersytet|college|hospital|h[ôo]pital|ospedale"
    r"|clinic|clinique|klinik|klinikum|medical\s+school|school\s+of\s+medicine"
    r"|inc|ltd|llc|gmbh|ag|corporation|company)(?!\w)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Vocabulary:
    pattern: re.Pattern[str]  # the organization terms (second_pass.organization_terms)
    leads: frozenset[str]  # the sub-unit names (ror_pass2.lead_vocabulary over every unit)
    terms: frozenset[str]  # the terms' normalized words (generic names, prep_term_words)


def vocabulary(organization_terms: Iterable[str], unit_texts: Iterable[str]) -> Vocabulary:
    terms = list(organization_terms)
    pattern = rp.term_pattern(terms)
    return Vocabulary(pattern, rp.lead_vocabulary(unit_texts, pattern), prep_term_words(terms))


@dataclass(frozen=True)
class Candidate:
    identifiable: bool
    name: str  # the chosen organization as written, cleaned; "" when none
    rule: str  # leftmost | host, + generic_next | generic_kept | legal_suffix_joined; none
    segment: int  # index of the chosen segment, -1 for none
    n_org_segments: int
    city: str  # the text's city for a generic key, prep_city_norm ("" when none)
    cities: tuple[str, ...] = ()  # the L8 city mentions of the chosen organization (prep_)


def is_host_lead(text: str) -> bool:
    """A leading center, institute, key laboratory or research group."""
    body = _LEADING.sub("", rp.nfc(text).strip())
    return bool(
        CENTER_LEAD.match(body)
        or KEY_LAB.match(body)
        or RESEARCH_GROUP.search(body)
        or GROUP_LEAD.match(body)
    )


def _segments(text: str, vocab: Vocabulary) -> tuple[list[rp.Segment], list[geo.Mention]]:
    t = rp.nfc(text)
    ms = geo.mentions(t)
    segs = []
    for i, (seg, a, b, bare) in enumerate(rp.unit_segments(t)):
        x = rp.classify(seg, a, b, bare, ms, vocab.pattern, vocab.leads)
        segs.append(rp.Segment(i, x.text, x.start, x.end, x.kind, x.terms, x.lead, x.query_text))
    return segs, ms


def _country_only(x: rp.Segment, ms: Sequence[geo.Mention]) -> bool:
    inside = [m for m in ms if m.start < x.end and m.end > x.start]
    return bool(inside) and all(m.level == "country" for m in inside)


def org_window(segs: Sequence[rp.Segment], s: rp.Segment | None, text: str) -> tuple[int, int, int]:
    """The chosen organization's own affiliation in the unit's text: from its segment to the
    first ";" after it, or to a sub-unit segment that follows a place (a second affiliation
    joined by a comma: "..., Bibinagar, India, Department of Physiology, ..."), else to the end.
    Returns (start, end, index of the first segment at or after end). Without a chosen
    segment: the whole text. On the real units this keeps the city of "The Second Xiangya
    Hospital, Central South University, Changsha" (a later organization of one address) and
    drops the city of a second affiliation."""
    if s is None:
        return 0, len(text), len(segs)
    semi = text.find(";", s.end)
    end = semi if semi >= 0 else len(text)
    seen_place = False
    for x in segs[s.index + 1 :]:
        if x.start >= end:
            break
        if x.kind == "location":
            seen_place = True
        elif x.kind == "subunit" and seen_place:
            end = x.start
            break
    stop = next((x.index for x in segs[s.index + 1 :] if x.start >= end), len(segs))
    return s.start, end, stop


def text_city(
    segs: Sequence[rp.Segment],
    ms: Sequence[geo.Mention],
    s: rp.Segment | None,
    generic: bool,
    text: str = "",
) -> str:
    """The first L8 city mention in the chosen organization's affiliation (org_window); else
    the first location segment after it there that is not only a country; else, for a generic
    name, the first other segment there that is not only a country. prep_city_norm."""
    start, end, stop = org_window(segs, s, text)
    for m in ms:
        if m.level == "city" and start <= m.start < end:
            return prep_city_norm(m.text)
    if s is None:
        return ""
    later = segs[s.index + 1 : stop]
    loc = next((x for x in later if x.kind == "location" and not _country_only(x, ms)), None)
    if loc is None and generic:
        loc = next((x for x in later if x.kind == "other" and not _country_only(x, ms)), None)
    return prep_city_norm(loc.text) if loc is not None else ""


def text_cities(
    ms: Sequence[geo.Mention],
    s: rp.Segment | None,
    segs: Sequence[rp.Segment] = (),
    text: str = "",
) -> tuple[str, ...]:
    """Every L8 city mention in the chosen organization's affiliation (org_window: all of the
    text without a chosen segment), prep_city_norm, in text order; the city of a second affiliation
    of the unit is not one of them ("..., AIIMS, Bibinagar, ...; ..., Dr S N Medical College,
    Jodhpur")."""
    start, end, _ = org_window(segs, s, text)
    out = (prep_city_norm(m.text) for m in ms if m.level == "city" and start <= m.start < end)
    return tuple(dict.fromkeys(c for c in out if c))


def rule_candidate(text: str, vocab: Vocabulary) -> Candidate:
    """The rule-based institution name of one unit (shown to the readers, not a label)."""
    t = rp.nfc(text)
    segs, ms = _segments(t, vocab)
    orgs = [s for s in segs if s.kind == "organization"]
    if not orgs:
        return Candidate(
            False,
            "",
            "none",
            -1,
            0,
            text_city(segs, ms, None, False, t),
            text_cities(ms, None, segs, t),
        )
    i, rule = 0, "leftmost"
    if is_host_lead(orgs[0].org_text):
        j = next((k for k in range(1, len(orgs)) if HOST_TERM.search(orgs[k].org_text)), None)
        if j is not None:
            i, rule = j, "host"
    if not rp.names_an_organization(orgs[i].org_text, vocab.pattern):
        j = next(
            (
                k
                for k in range(i + 1, len(orgs))
                if rp.names_an_organization(orgs[k].org_text, vocab.pattern)
            ),
            None,
        )
        if j is not None:
            i, rule = j, rule + "+generic_next"
        else:
            rule += "+generic_kept"
    s = orgs[i]
    name = s.org_text
    norm = prep_normalize(name)
    if s.index > 0 and norm and set(norm.split()) <= PREP_LEGAL_WORDS:
        # a legal suffix the comma split cut off ("Mercer Health and Benefits, LLC (...)")
        name = t[segs[s.index - 1].start : s.end]
        rule += "+legal_suffix_joined"
    written = prep_clean_written(name)
    if not prep_normalize(written):
        return Candidate(
            False,
            "",
            "empty_after_cleaning",
            s.index,
            len(orgs),
            "",
            text_cities(ms, s, segs, t),
        )
    generic = prep_is_generic(prep_normalize(written), vocab.terms)
    return Candidate(
        True,
        written,
        rule,
        s.index,
        len(orgs),
        text_city(segs, ms, s, generic, t),
        text_cities(ms, s, segs, t),
    )


# --------------------------------------------------------------------------------------
# The offline ROR index and the lookup
# --------------------------------------------------------------------------------------

INDEXED_NAME_TYPES = frozenset({"ror_display", "label", "alias"})
OFFICIAL_NAME_TYPES = frozenset({"ror_display", "label"})
LOOKUP_STATUSES = (
    "hit",  # exactly one active record
    "inactive",  # exactly one inactive or withdrawn record, no active one
    "ambiguous",  # several active records
    "inactive_ambiguous",  # no active record, several inactive ones
    "acronym_only",  # equal only to an acronym (acronyms are not used)
    "none",
    "no_country",
    "no_name",
    "acronym_name",  # the tried name is written as an acronym (and is no record's own name)
)
FAMILY_RULES = (
    "",
    "city_equal",
    "member_in_city",
    "no_member_in_city",
    "several_members_in_city",
)
# How a lookup found its record (Lookup.found_by): the tried name's own record ("exact"); one of
# several active records of the name, the one in the unit's city ("by_city", flag link_by_city);
# the one campus in the unit's city of a name with no record of its own ("campus_in_city", flag
# link_campus_in_city); the folded names ("folded", flag link_folded). The first two are the
# exact lookup of the tried name, the others its retries (EXACT_FOUND_BY; lookup_answer).
# The city-suffix retry ("city_suffix", flag link_city_suffix; revised_3.city_suffix_retry) runs
# last, after every other lookup of every name (lookup_answer). A campus pick in which a System
# record stepped aside also carries link_system_stepped_aside (Lookup.system_aside;
# revised_3.system_steps_aside). LINK_FLAGS lists every flag a link may carry (the report).
FOUND_BY = ("", "exact", "by_city", "campus_in_city", "folded", "city_suffix")
EXACT_FOUND_BY = frozenset({"exact", "by_city"})
FOUND_BY_FLAGS = {
    "by_city": "link_by_city",
    "campus_in_city": "link_campus_in_city",
    "folded": "link_folded",
    "city_suffix": "link_city_suffix",
}
SYSTEM_ASIDE_FLAG = "link_system_stepped_aside"
LINK_FLAGS = (
    "link_by_city",
    "link_campus_in_city",
    "link_system_stepped_aside",
    "link_folded",
    "link_city_suffix",
    "link_via_known_name",
)
# Words a campus record's name may add to the family's name besides its place: "University of
# Illinois at Chicago", "Islamic Azad University of Mashhad", "University of Illinois System".
CAMPUS_CONNECTORS = frozenset(
    {"at", "in", "the", "of", "de", "di", "du", "campus", "branch", "system"}
)
CAMPUS_WORDS = frozenset({"campus", "branch"})
_PLACE_CONNECTORS = CAMPUS_CONNECTORS - CAMPUS_WORDS - {"system"}
# A known official name "finds nothing" when ROR holds no record of it (ror_lookup.known_names).
NOTHING_STATUSES = frozenset({"none", "acronym_only", "acronym_name", "no_name"})


def fold_name(name_norm: str) -> str:
    """A normalized name as the folded retry compares it (ror_lookup.accept): trailing
    legal-form words dropped ("medtronic inc", "bayer ag", "novo nordisk a s", "merck and co"),
    then every function word ("medical university of plovdiv" is "medical university plovdiv");
    the name itself when nothing would be left. Then, per word, ue, oe and ae inside a word
    after a letter and before a consonant read as u, o and a, as city_match reads them
    (_fold_digraphs; revised_3.umlaut_fold): "university tuebingen" and ROR's "University of
    Tübingen" are both "university tubingen"; "queen" and "sagae" stay as they are. Both sides
    are folded alike (build_index folds the ROR names), so a fold that makes two records' names
    one leaves the name to the one-record rule ("Roehm" and "Rohm", two German companies)."""
    words = name_norm.split()
    while len(words) > 1:
        seq = next(
            (
                s
                for s in FOLD_LEGAL_SEQUENCES
                if len(words) > len(s) and tuple(words[-len(s) :]) == s
            ),
            None,
        )
        if seq is not None:
            words = words[: -len(seq)]
        elif words[-1] in FOLD_LEGAL_WORDS or words[-1] in _FUNCTION_WORDS:
            words = words[:-1]
        else:
            break
    kept = [w for w in words if w not in _FUNCTION_WORDS]
    return " ".join(_fold_digraphs(w) for w in kept or words)


@dataclass
class RorIndex:
    active: dict[tuple[str, str], set[str]]
    inactive: dict[tuple[str, str], set[str]]
    acronym: dict[tuple[str, str], set[str]]
    names: dict[str, list[str]]  # country -> sorted indexed names of active records
    name_ids: dict[str, list[str]]  # country -> the record of each name in `names`
    city: dict[str, str]  # record -> its city as compared (city_match)
    dump: Mapping[str, Mapping[str, Any]]
    place: dict[str, frozenset[str]] = field(default_factory=dict)  # record -> city words
    rec_names: dict[str, tuple[str, ...]] = field(default_factory=dict)  # indexed names
    official_acronyms: set[tuple[str, str]] = field(default_factory=set)  # "RIKEN", "SINTEF"
    folded_active: dict[tuple[str, str], set[str]] = field(default_factory=dict)  # fold_name
    folded_inactive: dict[tuple[str, str], set[str]] = field(default_factory=dict)

    def family(self, name: str, cc: str) -> set[str]:
        """Active records in `cc` with an indexed name whose tokens begin with `name`'s (every
        record with a name continuing `name` after a space)."""
        names = self.names.get(cc, [])
        lo = bisect.bisect_left(names, name + " ")
        hi = bisect.bisect_left(names, name + "!")  # "!" sorts just after " "
        return set(self.name_ids.get(cc, [])[lo:hi])

    def is_campus(self, rid: str, name: str) -> bool:
        """A campus or branch of the family `name` (ror_lookup.family_rule): one of the record's
        indexed names begins with `name` and the rest is only the record's own place (the
        words of its geonames city and subdivision, or a place the L8 parser reads as a city or
        subdivision), "system" or a connector, or holds "campus" or "branch" closing it (only
        connectors or place words after the last one: "University of Colorado Anschutz Medical
        Campus", "Islamic Azad University Science and Research Branch"). Not a campus:
        "Northwestern University Settlement Association", "Harvard University Press",
        "Karolinska Institutet Innovations", "Shandong University of Science and Technology",
        "UCI Medical Center", "University of Colorado Anschutz Medical Campus Cancer Center"
        (RM2, OD-3), "Chinese Academy of Sciences Chengdu Branch Staff University"."""
        place = self.place.get(rid, frozenset())
        for m in self.rec_names.get(rid, ()):
            if not m.startswith(name + " "):
                continue
            added = m[len(name) :].split()
            last = max((i for i, w in enumerate(added) if w in CAMPUS_WORDS), default=-1)
            if last >= 0:
                tail = [w for w in added[last + 1 :] if w not in CAMPUS_CONNECTORS]
                if not tail or all(w in place for w in tail) or _place_words(tail):
                    return True
            rest = [w for w in added if w not in CAMPUS_CONNECTORS]
            if all(w in place for w in rest):
                return True
            if _place_words(rest):
                return True
        return False

    def is_system(self, rid: str) -> bool:
        """A record whose ROR name (ror_display) ends in the word "System" ("University of
        Wisconsin System", "The University of Texas System"): in the campus pick it steps aside
        for another campus record in the unit's city (revised_3.system_steps_aside)."""
        words = normalize(ror.org_fields(self.dump.get(rid) or {})["ror_name"]).split()
        return bool(words) and words[-1] == "system"

    def campus_family(self, name: str, cc: str, rec: str) -> tuple[set[str], set[str]]:
        """(the campus members of the family of `name` other than `rec`, the other records whose
        name only begins with `name`)."""
        prefix = self.family(name, cc) - {rec}
        campus = {m for m in prefix if self.is_campus(m, name)}
        return campus, prefix - campus

    def name_shared(self, name: str, cc: str) -> bool:
        """ROR shows the name is shared (local_resolution.key): two or more active records with
        that exact name in the country, or the name is the leading part of two or more campus
        records ("royal hospital for sick children" in Edinburgh and Glasgow; "university of
        texas")."""
        if len(self.active.get((name, cc), ())) >= 2:
            return True
        return sum(1 for m in self.family(name, cc) if self.is_campus(m, name)) >= 2


def _place_words(words: Sequence[str]) -> bool:
    """The words name places only: the L8 parser reads them all as cities or subdivisions."""
    if not words:
        return False
    ms = geo.mentions(" ".join(words).title())
    covered = sum(len(m.text.split()) for m in ms if m.level in ("city", "subdivision"))
    return (
        bool(ms) and all(m.level in ("city", "subdivision") for m in ms) and covered >= len(words)
    )


def build_index(dump: Mapping[str, Mapping[str, Any]]) -> RorIndex:
    """The offline index of the archived dump: active records by every normalized ror_display,
    label and alias with their country (locations[0]); inactive and withdrawn records apart;
    acronyms apart (never a link); the same names folded (fold_name, the folded retry); each
    record's city and place words."""
    active: dict[tuple[str, str], set[str]] = defaultdict(set)
    inactive: dict[tuple[str, str], set[str]] = defaultdict(set)
    acronym: dict[tuple[str, str], set[str]] = defaultdict(set)
    folded_active: dict[tuple[str, str], set[str]] = defaultdict(set)
    folded_inactive: dict[tuple[str, str], set[str]] = defaultdict(set)
    pairs: dict[str, set[tuple[str, str]]] = defaultdict(set)
    city: dict[str, str] = {}
    place: dict[str, frozenset[str]] = {}
    rec_names: dict[str, tuple[str, ...]] = {}
    official: set[tuple[str, str]] = set()
    for rid, rec in dump.items():
        f = ror.org_fields(rec)
        cc = f["country_code"]
        city[rid] = city_match(f["city"])
        place[rid] = frozenset(city_norm(f["city"]).split()) | frozenset(
            normalize(f["subdivision_name"]).split()
        )
        is_active = rec.get("status") == "active"
        own: set[str] = set()
        for nm in rec.get("names") or []:
            types = set(nm.get("types") or [])
            n = normalize(nm.get("value"))
            if not n:
                continue
            if types & INDEXED_NAME_TYPES:
                (active if is_active else inactive)[(n, cc)].add(rid)
                (folded_active if is_active else folded_inactive)[(fold_name(n), cc)].add(rid)
                own.add(n)
                if is_active:
                    pairs[cc].add((n, rid))
                if types & OFFICIAL_NAME_TYPES and is_acronym(nm.get("value")):
                    official.add((n, cc))
            elif "acronym" in types:
                acronym[(n, cc)].add(rid)
        rec_names[rid] = tuple(sorted(own))
    names, name_ids = {}, {}
    for cc, ps in pairs.items():
        ordered = sorted(ps)
        names[cc] = [n for n, _ in ordered]
        name_ids[cc] = [r for _, r in ordered]
    return RorIndex(
        dict(active),
        dict(inactive),
        dict(acronym),
        names,
        name_ids,
        city,
        dump,
        place,
        rec_names,
        official,
        dict(folded_active),
        dict(folded_inactive),
    )


@dataclass(frozen=True)
class Lookup:
    tried: str  # the normalized name tried
    status: str  # LOOKUP_STATUSES (the exact lookup of the tried name)
    matched: str  # the matched record(s), "|"-joined
    family_rule: str  # FAMILY_RULES ("" when the matched name has no campus family)
    family: str  # the campus members of the family, "|"-joined
    successor_rule: str  # r4 walk of an inactive record ("" for an active one)
    ror_id: str  # the link, "" for none
    prefix_only: str = ""  # records whose name only begins with the matched name, "|"-joined
    found_by: str = ""  # FOUND_BY: how the linked record was found ("" without a link)
    record: str = ""  # the record taken before r4's successor walk ("" without a link)
    system_aside: str = ""  # the System records that stepped aside in the campus pick, "|"-joined
    # the city-suffix retry: how the rest's record was found (EXACT_FOUND_BY or campus_in_city)
    rest_found_by: str = ""

    @property
    def linked(self) -> bool:
        return bool(self.ror_id)


def city_tiers(first: Iterable[str], rest: Iterable[str]) -> list[frozenset[str]]:
    """The unit's cities in the order the family rule and the city picks try them
    (ror_lookup.cities): the reader's campus_or_city alone, then together with the L8 text
    cities; city_match forms. The first tier that decides wins."""
    a = frozenset(city_match(c) for c in first if c) - {""}
    b = a | (frozenset(city_match(c) for c in rest if c) - {""})
    out = [a] if a else []
    if b and b != a:
        out.append(b)
    return out


def _one_in_city(index: RorIndex, recs: Iterable[str], tiers: Sequence[frozenset[str]]):
    """(the one record of recs in the unit's city, or ""; how many the first tier holding any
    of them holds)."""
    recs = list(recs)
    for t in tiers:
        found = sorted(r for r in recs if index.city.get(r) and index.city[r] in t)
        if found:
            return (found[0] if len(found) == 1 else ""), len(found)
    return "", 0


def _family_pick(
    index: RorIndex, rec: str, fam: set[str], tiers: Sequence[frozenset[str]]
) -> tuple[str, str]:
    """The family rule (ror_lookup.family_rule), tier by tier: the matched record when its city
    is the unit's (a System record too, as decided: 'University of Colorado' in Boulder keeps
    the University of Colorado System, its exact match; revised_3 lets a System step aside only
    in the campus pick of a name with no record, _campus_pick); else the one campus member in
    the unit's city; else no link. Returns (the record taken or "", the family rule)."""
    if not fam:
        return rec, ""
    for t in tiers:
        members = sorted(m for m in fam if index.city.get(m) and index.city[m] in t)
        if index.city.get(rec) and index.city[rec] in t:
            return rec, "city_equal"
        if len(members) == 1:
            return members[0], "member_in_city"
        if members:
            return "", "several_members_in_city"
    return "", "no_member_in_city"


def _lookup(
    n: str,
    status: str,
    matched: Iterable[str] = (),
    frule: str = "",
    fam: Iterable[str] = (),
    srule: str = "",
    rid: str = "",
    other: Iterable[str] = (),
    found_by: str = "",
    record: str = "",
) -> Lookup:
    return Lookup(
        n,
        status,
        "|".join(sorted(matched)),
        frule,
        "|".join(sorted(fam)),
        srule,
        rid,
        "|".join(sorted(other)),
        found_by if rid else "",
        record if rid else "",
    )


def _take(
    index: RorIndex,
    n: str,
    status: str,
    rec: str,
    matched: Iterable[str],
    fam: set[str],
    other: set[str],
    tiers: Sequence[frozenset[str]],
    found_by: str,
) -> Lookup:
    """The family rule on the found record, then r4: an inactive record follows its one
    successor; with several successors (a split) it is kept and flagged; with none, no link."""
    matched = set(matched)
    chosen, frule = _family_pick(index, rec, fam, tiers)
    if not chosen:
        return _lookup(n, status, matched, frule, fam, other=other)
    srule, final = "", chosen
    if (index.dump.get(chosen) or {}).get("status") != "active":
        final, srule = ror.follow_successor(chosen, index.dump)
        if srule not in ("followed", "several successors"):
            return _lookup(n, status, matched, frule, fam, srule, other=other)
    return _lookup(n, status, matched, frule, fam, srule, final, other, found_by, chosen)


def _exact(index: RorIndex, n: str, cc: str, tiers: Sequence[frozenset[str]]) -> Lookup:
    """The exact lookup of a normalized name: one active record, or the one of several in the
    unit's city when exactly one is (link_by_city; decision ror_by_city (3), generic names too:
    'Federal Medical Centre' with Abeokuta takes the Abeokuta record of four); else one inactive
    record (r4); the family rule."""
    act = index.active.get((n, cc), set())
    found_by = "exact"
    if len(act) > 1:
        pick = _one_in_city(index, act, tiers)[0]
        if not pick:
            return _lookup(n, "ambiguous", act)
        status, rec, found_by = "ambiguous", pick, "by_city"
    elif act:
        status, rec = "hit", next(iter(act))
    else:
        ina = index.inactive.get((n, cc), set())
        if len(ina) > 1:
            return _lookup(n, "inactive_ambiguous", ina)
        if not ina:
            return _lookup(n, "acronym_only" if index.acronym.get((n, cc)) else "none")
        status, rec = "inactive", next(iter(ina))
    fam, other = index.campus_family(n, cc, rec)
    matched = act if found_by == "by_city" else {rec}
    return _take(index, n, status, rec, matched, fam, other, tiers, found_by)


def _campus_pick(
    index: RorIndex, fam: Iterable[str], tiers: Sequence[frozenset[str]]
) -> tuple[str, int, list[str]]:
    """The campus pick's choice, tier by tier as _one_in_city: of the family's members in the
    unit's city, a System record (RorIndex.is_system) does not count when another member is
    there (revised_3.system_steps_aside: "University of Wisconsin", Madison, has UW-Madison and
    the University of Wisconsin System office there and takes UW-Madison); a System record
    alone in the city counts. Returns (the one member that counts, or ""; how many count; the
    System records that stepped aside for the pick)."""
    fam = list(fam)
    for t in tiers:
        found = sorted(r for r in fam if index.city.get(r) and index.city[r] in t)
        if not found:
            continue
        others = [r for r in found if not index.is_system(r)]
        count = others or found
        aside = sorted(set(found) - set(count)) if len(count) == 1 else []
        return (count[0] if len(count) == 1 else ""), len(count), aside
    return "", 0, []


def _campus_in_city(
    index: RorIndex, n: str, cc: str, tiers: Sequence[frozenset[str]], status: str
) -> Lookup | None:
    """A name with no record of its own whose campus family has exactly one member in the
    unit's city takes that member (decision e1: "University of North Carolina", Chapel Hill;
    "Imperial College", London), a System record stepping aside for another member there
    (_campus_pick; flag link_system_stepped_aside). None when the name has no campus family."""
    prefix = index.family(n, cc)
    fam = {m for m in prefix if index.is_campus(m, n)}
    if not fam:
        return None
    pick, k, aside = _campus_pick(index, fam, tiers)
    if not pick:
        frule = "several_members_in_city" if k else "no_member_in_city"
        return _lookup(n, status, (), frule, fam, other=prefix - fam)
    found = _lookup(
        n, status, (), "member_in_city", fam, "", pick, prefix - fam, "campus_in_city", pick
    )
    return dataclasses.replace(found, system_aside="|".join(aside))


def _folded(
    index: RorIndex,
    n: str,
    cc: str,
    tiers: Sequence[frozenset[str]],
    terms: frozenset[str],
    status: str,
) -> Lookup | None:
    """The folded retry (decision folded_retry): the tried name and the ROR names compared with
    trailing legal-form words and the function words removed (fold_name), for non-generic names
    only, with the one-record, country, family and successor rules ("Medtronic, Inc." takes
    Medtronic; "Medical University of Plovdiv" takes Medical University Plovdiv)."""
    f = fold_name(n)
    if not f or is_generic(n, terms) or is_generic(f, terms):
        return None
    act = index.folded_active.get((f, cc), set())
    if len(act) > 1:
        return None
    if act:
        rec = next(iter(act))
    else:
        ina = index.folded_inactive.get((f, cc), set())
        if len(ina) != 1:
            return None
        rec = next(iter(ina))
    fam: set[str] = set()
    other: set[str] = set()
    for m in index.rec_names.get(rec, ()):
        if fold_name(m) == f:
            a, b = index.campus_family(m, cc, rec)
            fam |= a
            other |= b
    return _take(index, n, status, rec, {rec}, fam, other, tiers, "folded")


def _written_acronym(written: Any, word: str) -> bool:
    """The one-word rest `word` (normalized) is written as an acronym in the name as written
    ("IIT" of "IIT Delhi", "NIPER" of "NIPER Guwahati")."""
    return any(normalize(w) == word and is_acronym(w) for w in str(written or "").split())


def _city_suffix(
    index: RorIndex,
    written: Any,
    n: str,
    cc: str,
    tiers: Sequence[frozenset[str]],
    status: str,
    terms: frozenset[str] = frozenset(),
) -> Lookup | None:
    """The city-suffix retry (revised_3.city_suffix_retry; ror_lookup.retries): the normalized
    name `n` less a closing "campus" or "branch" word ("Monash University Malaysia Campus",
    "Amity University Dubai Campus"), then less a trailing city of the unit's cities, one to
    three words, with the connectors left before it ("University of Torino", Torino, is
    "university" in Torino); each rest looked up by the exact rules (one record; several: the
    one in the city, link_by_city's rule; r4) and the campus pick (e1, the System rule
    included), for every rest, generic too ("Federal Medical Centre Umuahia" is the Umuahia
    record of "Federal Medical Centre"; "National Institute of Pharmaceutical Education and
    Research Guwahati" the Guwahati record of NIPER, 04p9b6182). With a city removed, that city
    is the rest's only city, and the link stands only when its record lies in it. A generic rest
    left by removing only the closing "campus" or "branch" word links only when its record lies
    in one of the unit's cities (revised_4.campus_word_rest_city: "Medical Branch", Galveston,
    took College Station Medical Center, 04663jx74; `terms`: the organization terms' words, for
    is_generic). A rest of one
    word written as an acronym is not looked up (acronyms never link), unless it is a record's
    own name in the country, as the acronym rule says ("SINTEF Trondheim" takes SINTEF,
    01f677e56). Not the folded names: the rest is a shortened name, and the retry is the last
    and loosest one. The link keeps how the rest's record was found (rest_found_by: a city pick
    or a campus pick also carries its own flag). None without a link."""
    words = n.split()
    rests: list[tuple[str, str]] = []
    if len(words) > 1 and words[-1] in CAMPUS_WORDS:
        words = words[:-1]
        rests.append((" ".join(words), ""))
    cities = frozenset().union(*tiers) if tiers else frozenset()
    for k in (3, 2, 1):
        tail = city_match(" ".join(words[-k:])) if len(words) > k else ""
        if tail and tail in cities:
            base = words[:-k]
            while len(base) > 1 and base[-1] in _PLACE_CONNECTORS:
                base = base[:-1]
            rests.append((" ".join(base), tail))
            break
    for rest, city in rests:
        if not rest or all(w in _FUNCTION_WORDS for w in rest.split()):
            continue
        if " " not in rest and _written_acronym(written, rest):
            if (rest, cc) not in index.official_acronyms:
                continue
        t = [frozenset({city})] if city else list(tiers)
        r = _exact(index, rest, cc, t)
        if not r.linked and r.status in ("none", "acronym_only"):
            r = _campus_in_city(index, rest, cc, t, r.status) or r
        if r.linked and not city and is_generic(rest, terms):
            if index.city.get(r.record) not in cities:
                continue
        if r.linked and (not city or index.city.get(r.record) == city):
            return dataclasses.replace(
                r, tried=n, status=status, found_by="city_suffix", rest_found_by=r.found_by
            )
    return None


def lookup_name(
    index: RorIndex,
    written: Any,
    cc: str,
    cities: Iterable[str],
    terms: frozenset[str] | None = None,
    first_cities: Iterable[str] = (),
) -> Lookup:
    """The offline lookup of one name in the unit's country (ror_lookup.accept, family_rule,
    retries): the exact lookup (one active record; several: the one in the unit's city when
    exactly one is, link_by_city; one inactive record: r4), with the family rule. A name that
    matches nothing: the one campus of its family in the unit's city (e1,
    link_campus_in_city), else the folded names (link_folded). The unit's cities: first_cities
    (the reader's), then those with `cities` (city_tiers). `terms`: the organization terms'
    words (is_generic; without them, GENERIC_WORDS and the function words alone).

    A generic name with one record in the country links by the decided accept rule whatever the
    unit's city (a city test for generic names was tried and dropped: on the real units it
    blocked National Cancer Institute, Rockville; National Research Council, Bologna; Ministry
    of Health, Abha); of several records of a name, generic or not, the one in the unit's city
    is taken when exactly one is (decision ror_by_city (3))."""
    n = normalize(written)
    tiers = city_tiers(first_cities, cities)
    terms = frozenset() if terms is None else terms
    if not str(written or "").strip() or not n:
        return _lookup(n, "no_name")
    if not cc:
        return _lookup(n, "no_country")
    if is_acronym(written) and (n, cc) not in index.official_acronyms:
        return _lookup(n, "acronym_name")
    res = _exact(index, n, cc, tiers)
    if res.status not in ("none", "acronym_only"):
        return res
    family = _campus_in_city(index, n, cc, tiers, res.status)
    if family is not None and family.linked:
        return family
    r = _folded(index, n, cc, tiers, terms, res.status)
    if r is not None and r.linked:
        return r
    return family or res


def finds_nothing(r: Lookup) -> bool:
    """No record of the name at all (ror_lookup.known_names): not a link, an ambiguity or a
    family's no-link."""
    return (
        not r.linked
        and r.status in NOTHING_STATUSES
        and r.family_rule not in ("no_member_in_city", "several_members_in_city")
    )


KNOWN_FIELDS = ("known_official_name", "known_official_name_r2")


def lookup_answer(
    index: RorIndex,
    answer: Mapping[str, Any],
    cc: str,
    cities: Iterable[str],
    terms: frozenset[str] | None = None,
    first_cities: Iterable[str] = (),
) -> tuple[Lookup | None, list[tuple[str, Lookup]]]:
    """Try institution_name, then the known official names (ror_lookup.known_names): the agreed
    known_official_name, and known_official_name_r2 when the two readings gave two different
    ones (OD-1). Two different known names are both looked up: the link stands when both reach
    the same record, or one links and the other finds nothing (finds_nothing); otherwise no
    link through them. The exact lookups of all these names come before any retry (RB4): a
    known name's exact link is taken before a link institution_name reaches only by a retry
    (e1 or the folded names), so 'Jiangsu Provincial People's Hospital', Nanjing, whose campus
    pick is the Shengze branch hospital, takes the reader's 'Jiangsu Province Hospital'.
    Last, only when no name links by any of these, the city-suffix retry of each name in the
    same order (_city_suffix; revised_3.city_suffix_retry), the known names by the known-names
    rule; its link is added to the tries. A name is retried so only when its own exact lookup
    found no record (status none or acronym_only; a campus family with no one campus in the
    unit's city included: 'Institute of Engineering Pulchowk' takes the Institute of
    Engineering, 03ny67e60); not a name with several records, an inactive record, or written
    as an acronym. Returns (the link or None, every try with its field)."""
    cities, first = list(cities), list(first_cities)

    def look(w: str) -> Lookup:
        return lookup_name(index, w, cc, cities, terms, first)

    tries: list[tuple[str, Lookup]] = []
    written = str(answer.get("institution_name") or "").strip()
    res = look(written)
    tries.append(("institution_name", res))
    if res.linked and res.found_by in EXACT_FOUND_BY:
        return res, tries
    known: list[tuple[str, str]] = []
    for f in KNOWN_FIELDS:
        w = str(answer.get(f) or "").strip()
        if w and normalize(w) not in {normalize(x) for _, x in known}:
            known.append((f, w))
    results: list[Lookup] = []
    for f, w in known:
        if normalize(w) == res.tried:  # the written name again: its result, not tried again
            results.append(res)
            continue
        r = look(w)
        tries.append((f, r))
        results.append(r)
    link = _known_link(results, exact_only=True)
    if link is None and res.linked:
        link = res
    if link is None:
        link = _known_link(results, exact_only=False)
    if link is not None or not cc:
        return link, tries
    tiers = city_tiers(first, cities)

    def suffix(w: str, r: Lookup) -> Lookup | None:
        if r.linked or r.status not in ("none", "acronym_only"):
            return None
        return _city_suffix(index, w, r.tried, cc, tiers, r.status, terms or frozenset())

    s = suffix(written, res)
    if s is not None:
        tries.append(("institution_name", s))
        return s, tries
    after: list[Lookup] = []
    for (f, w), r in zip(known, results, strict=True):
        s = suffix(w, r) if r is not res else None
        if s is not None:
            tries.append((f, s))
        after.append(s or r)
    return _known_link(after, exact_only=False), tries


def _known_link(results: Sequence[Lookup], exact_only: bool) -> Lookup | None:
    """The link of the known names (ror_lookup.known_names), counting only exact links when
    exact_only (EXACT_FOUND_BY): one name, its link; two different ones, the link both reach,
    or the one link when the other name finds nothing (finds_nothing: also by the retries)."""

    def ok(r: Lookup) -> bool:
        return r.linked and (not exact_only or r.found_by in EXACT_FOUND_BY)

    if len(results) == 1:
        return results[0] if ok(results[0]) else None
    if len(results) == 2:
        a, b = results
        if a.linked and b.linked:
            return a if a.ror_id == b.ror_id and ok(a) and ok(b) else None
        if ok(a) and finds_nothing(b):
            return a
        if ok(b) and finds_nothing(a):
            return b
    return None


# --------------------------------------------------------------------------------------
# Readings: schema, command, messages
# --------------------------------------------------------------------------------------


def read_answer_fields(settings_fields: Sequence[str]) -> list[str]:
    """The fields of a reading's (and the settle reading's) answer as the model writes them:
    the settings' unit_id is the item id."""
    fields = ["id" if f == "unit_id" else str(f) for f in settings_fields]
    if "id" not in fields:
        raise ValueError("answer_fields must include unit_id.")
    return fields


def merge_answer_fields(settings_fields: Sequence[str]) -> list[str]:
    """The fields of a merge answer: id, a_start, b_start, same, reason."""
    return list(MERGE_FIELDS)


# By role, so that the read stage's code names the settle and merge functions without depending
# on their code (stage_code_sha256 hashes a table of functions by their names).
ANSWER_FIELDS = {
    "read": read_answer_fields,
    "settle": read_answer_fields,
    "merge": merge_answer_fields,
}


def answer_fields(settings_fields: Sequence[str], role: str) -> list[str]:
    """The fields one answer holds as the model writes them (ANSWER_FIELDS of the role)."""
    return ANSWER_FIELDS[role](settings_fields)


# The true-or-false fields of each role's answer (every other field is a string). By role, so
# that a merge field is no part of the read stage's code (answer_schema names none).
ANSWER_BOOLEANS: dict[str, tuple[str, ...]] = {
    "read": ("identifiable",),
    "settle": ("identifiable",),
    "merge": ("same",),
}


def answer_schema(fields: Sequence[str], booleans: Iterable[str]) -> dict[str, Any]:
    """The --json-schema of a role's answers: an object with an answers list, each answer an
    object with exactly `fields`, those in `booleans` (ANSWER_BOOLEANS of the role) true or
    false, the others strings."""
    flags = frozenset(booleans)
    props: dict[str, Any] = {}
    for f in fields:
        props[f] = {"type": "boolean"} if f in flags else {"type": "string"}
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


def system_prompt(role: str, root: Path = ROOT) -> str:
    text = (root / PROMPT_FILES[role]).read_text(encoding="utf-8")
    if ror.has_email(text):
        raise GuardError(f"The {role} prompt holds an e-mail address. Stopping.")
    return text


def _flag_value(flags: list[str], name: str) -> str | None:
    if name not in flags or flags.index(name) + 1 >= len(flags):
        return None
    return flags[flags.index(name) + 1]


def reading_command(
    cli: Mapping[str, Any], model: str, effort: str, prompt: str, schema: dict[str, Any]
) -> list[str]:
    """The `claude -p` command of a reading, through the labeling's builder (one model, no
    fallback). Refused unless no tool is available (--tools ""), none is pre-approved, and the
    permission mode is dontAsk."""
    flags = [str(x) for x in cli.get("extra_flags", [])]
    if _flag_value(flags, "--tools") != "":
        raise GuardError('The tools flag must be --tools "" (no tools at all).')
    if any(f.startswith(("--allowedTools", "--allowed-tools")) for f in flags):
        raise GuardError("No tool may be pre-approved.")
    if _flag_value(flags, "--permission-mode") != "dontAsk":
        raise GuardError("The permission mode must be dontAsk.")
    if any("dangerously" in f for f in flags):
        raise GuardError("Permission checks may not be skipped.")
    proto = {"labeling": {"cli": dict(cli), "reader": {"model": model, "effort": effort}}}
    return build_command(proto, "reader", prompt, schema)


def collapse(text: Any) -> str:
    return " ".join(rp.nfc(str(text or "")).split())


# Quote and dash forms a copy may change without changing the text.
_QUOTES_DASHES = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "\u2032": "'",
        "`": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u201f": '"',
        "\u2033": '"',
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
    }
)


def align_form(text: Any) -> str:
    """The form in which the alignment check compares a copy with its item's text, applied to
    both sides: visible_text (NFKC, invisible and format characters removed), quote and dash
    forms made one, the letters of PREP_SPECIAL_LETTERS transliterated and accents dropped,
    whitespace collapsed, a trailing "..." removed. Case is kept."""
    t = visible_text(text).translate(_QUOTES_DASHES).translate(PREP_SPECIAL_LETTERS)
    t = unicodedata.normalize("NFKD", t)
    t = unicodedata.normalize("NFC", "".join(c for c in t if not unicodedata.combining(c)))
    t = " ".join(t.split())
    while t.endswith("..."):
        t = t[:-3].rstrip()
    return t


def start_key(text: Any) -> str:
    """What two items of one batch may not share (reading_batches): the first MIN_START_CHARS
    characters in align_form. Within a batch an accepted copy then fits one item only."""
    return align_form(text)[:MIN_START_CHARS]


def start_matches(copy: Any, text: Any) -> bool:
    """The alignment check for one answer: the copy, in align_form, is the start of its item's
    text in align_form, with at least MIN_START_CHARS characters (the whole text when it is
    shorter). A copy of 39, 41 or 45 characters of its own text passes; a copy of another
    item's start does not (the settings: a text_start that differs from its unit's text).
    align_form drops a trailing space, so the copy's own trailing space is counted when the
    text goes on with a space: an exact copy of 30 characters ending in a space ("Department of
    Otolaryngology, ") failed its own item 3,534 times in the 32,312 r1 and r2 items."""
    c, t = align_form(copy), align_form(text)
    if not c or not t.startswith(c):
        return False
    n = len(c)
    if str(copy)[-1:].isspace() and t.startswith(c + " "):
        n += 1
    return n >= min(MIN_START_CHARS, len(t))


def _guard(message: str) -> str:
    if ror.has_email(message):
        raise GuardError("A message to send holds an e-mail address. Nothing was sent.")
    return message


def _answer_view(rec: Mapping[str, Any]) -> dict[str, Any]:
    return {f: rec.get(f) for f in ("identifiable", *INSTITUTION_FIELDS, "note")}


def render_read_message(items: list[dict[str, Any]]) -> str:
    blocks = [
        f"[{it['id']}] {collapse(it['text'])}\n"
        f"candidate: {it.get('candidate') or '(none)'} | site country: "
        f"{it.get('site_country') or '(none)'}"
        for it in items
    ]
    return _guard(
        f"Read these {len(items)} affiliation units. Each block: [item id] the unit text, then "
        "the rule-based candidate and the site country an address parser read.\n\n"
        + "\n\n".join(blocks)
    )


def render_settle_message(items: list[dict[str, Any]]) -> str:
    blocks = []
    for it in items:
        a, b = it["readings"]
        blocks.append(
            f"[{it['id']}] {collapse(it['text'])}\n"
            f"candidate: {it.get('candidate') or '(none)'} | site country: "
            f"{it.get('site_country') or '(none)'}\n"
            f"A: {json.dumps(a, ensure_ascii=False)}\n"
            f"B: {json.dumps(b, ensure_ascii=False)}"
        )
    return _guard(
        f"Settle these {len(items)} units. Each block: [item id] the unit text, the rule-based "
        "candidate and the site country, then reading A's and reading B's answers as JSON.\n\n"
        + "\n\n".join(blocks)
    )


def _side(e: Mapping[str, Any]) -> str:
    ex = " || ".join(collapse(x) for x in e.get("examples") or [])
    return (
        f"name: {e['name']} | city: {e.get('city') or '(none)'} | units: {e.get('n_units')}\n"
        f"   examples: {ex}"
    )


def render_merge_message(items: list[dict[str, Any]]) -> str:
    blocks = [
        f"[{it['id']}] country: {it['country_code']}\nA: {_side(it['a'])}\nB: {_side(it['b'])}"
        for it in items
    ]
    return _guard(
        f"Judge these {len(items)} pairs. Each block: [item id] the country, then institution A "
        "and institution B: the name, the city, the number of units and example unit texts.\n\n"
        + "\n\n".join(blocks)
    )


RENDER = {
    "read": render_read_message,
    "settle": render_settle_message,
    "merge": render_merge_message,
}


# --------------------------------------------------------------------------------------
# Output check (with the alignment check)
# --------------------------------------------------------------------------------------


def _scrub(value: str) -> tuple[str, int]:
    return ("", 1) if ror.has_email(value) else (value, 0)


def _cover(payload: Any, expected: list[str]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """The answers by item id: each expected id exactly once, no other."""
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


def alignment_errors(
    answers: Mapping[str, Mapping[str, Any]],
    items: list[dict[str, Any]],
    copy_field: str = "text_start",
    source: str = "text",
) -> list[str]:
    """The alignment check: each answer's copy is the start of its own item's text
    (start_matches). `source` is "text", or "a" or "b" for the names of a merge pair."""
    errors = []
    for it in items:
        rec = answers.get(it["id"])
        if rec is None:
            continue
        src = it[source] if source == "text" else it[source]["name"]
        if not start_matches(rec.get(copy_field), src):
            errors.append(
                f"id {it['id']}: {copy_field} is not its item's (an answer for another item?)"
            )
    return errors


def validate_read_answers(
    payload: Any, items: list[dict[str, Any]], fields: Sequence[str]
) -> tuple[list[dict[str, Any]], list[str]]:
    """One batch's output check (readings and settle): every item answered once and no other,
    every field of the right type, the alignment check, ISO alpha-2 country codes, a name for an
    identifiable unit. Returns (records in item order, errors); records only when no error."""
    expected = [it["id"] for it in items]
    seen, errors = _cover(payload, expected)
    out: dict[str, dict[str, Any]] = {}
    for rid, rec in seen.items():
        missing = [f for f in fields if f not in rec]
        if missing:
            errors.append(f"id {rid}: missing {missing}")
            continue
        errs: list[str] = []
        if not isinstance(rec["identifiable"], bool):
            errs.append("identifiable is not true or false")
        clean: dict[str, Any] = {"id": rid, "identifiable": rec["identifiable"]}
        scrubbed = 0
        for f in fields:
            if f in ("id", "identifiable"):
                continue
            if not isinstance(rec[f], str):
                errs.append(f"{f} is not a string")
                clean[f] = ""
                continue
            clean[f], k = _scrub(rec[f].strip())
            scrubbed += k
        cc = clean.get("country_code", "").upper()
        clean["country_code"] = cc
        if cc and not COUNTRY.match(cc):
            errs.append(f"country_code {cc!r} is not ISO alpha-2")
        if clean["identifiable"] is True and not clean.get("institution_name"):
            errs.append("identifiable without an institution_name")
        if clean["identifiable"] is False:
            for f in INSTITUTION_FIELDS:
                clean[f] = ""
        clean["email_scrubbed"] = scrubbed
        errors += [f"id {rid}: {e}" for e in errs]
        out[rid] = clean
    errors += alignment_errors(seen, items)
    return ([out[i] for i in expected] if not errors else []), errors


def validate_merge_answers(
    payload: Any, items: list[dict[str, Any]], fields: Sequence[str] = MERGE_FIELDS
) -> tuple[list[dict[str, Any]], list[str]]:
    """A merge batch's output check: every pair once, same true or false, a reason, and a_start
    and b_start the starts of names A and B (the alignment check on pairs: a key that is A in
    many pairs of one batch is caught by B)."""
    expected = [it["id"] for it in items]
    seen, errors = _cover(payload, expected)
    out = {}
    for rid, rec in seen.items():
        missing = [f for f in fields if f not in rec]
        if missing:
            errors.append(f"id {rid}: missing {missing}")
            continue
        if not isinstance(rec["same"], bool):
            errors.append(f"id {rid}: same is not true or false")
        reason = rec.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            errors.append(f"id {rid}: no reason")
            reason = ""
        out[rid] = {
            "id": rid,
            "same": rec["same"],
            "reason": _scrub(reason.strip())[0],
            "a_start": str(rec.get("a_start") or ""),
            "b_start": str(rec.get("b_start") or ""),
        }
    errors += alignment_errors(seen, items, copy_field="a_start", source="a")
    errors += alignment_errors(seen, items, copy_field="b_start", source="b")
    return ([out[i] for i in expected] if not errors else []), errors


VALIDATE = {
    "read": validate_read_answers,
    "settle": validate_read_answers,
    "merge": validate_merge_answers,
}


# --------------------------------------------------------------------------------------
# Running one reading
# --------------------------------------------------------------------------------------


@dataclass
class RunSettings:
    timeout: int
    max_attempts: int
    waits: list[float]
    pause_share: float
    workers: int


def run_settings(protocol: Mapping[str, Any], concurrency: int) -> RunSettings:
    """The labeling's retry and infra-wait rules (config/protocol_v2_1.yaml labeling), with the
    reading's concurrency."""
    lab = protocol["labeling"]
    return RunSettings(
        timeout=int(lab["cli"].get("timeout_seconds", 1800)),
        max_attempts=int(lab["retry"]["max_output_attempts"]),
        waits=[float(w) for w in lab["infra_retry"]["waits_seconds"]],
        pause_share=float(lab["retry"]["pause_if_share_failing_twice_exceeds"]),
        workers=int(concurrency),
    )


@dataclass
class ReadingSpec:
    reading: str
    stage_dir: Path
    command: list[str]
    system_prompt: str
    fields: list[str]
    model: str

    @property
    def role(self) -> str:
        return ROLE_OF[self.reading]

    def render(self, items: list[dict[str, Any]]) -> str:
        return RENDER[self.role](items)

    def validate(self, payload: Any, items: list[dict[str, Any]]):
        return VALIDATE[self.role](payload, items, self.fields)


def reading_spec(
    reading: str,
    stage_dir: Path,
    cli: Mapping[str, Any],
    settings: Mapping[str, Any],
    root: Path = ROOT,
) -> ReadingSpec:
    role = ROLE_OF[reading]
    prompt = system_prompt(role, root)
    fields = ANSWER_FIELDS[role](settings["answer_fields"])
    schema = answer_schema(fields, ANSWER_BOOLEANS[role])
    cmd = reading_command(cli, settings["model"], settings["effort"], prompt, schema)
    return ReadingSpec(reading, Path(stage_dir), cmd, prompt, fields, settings["model"])


def check_call_spec(spec: ReadingSpec) -> dict[str, Any]:
    """The reading's call record (command, prompt, model), written at its first run and compared
    on every resume: one reading's answers come from one command."""
    current = {
        "reading": spec.reading,
        "model": spec.model,
        "tools": [],
        "command": spec.command,
        "command_sha256": sha256_text(json.dumps(spec.command)),
        "system_prompt_sha256": sha256_text(spec.system_prompt),
    }
    path = spec.stage_dir / "call_spec.json"
    if path.exists():
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved != current:
            changed = sorted(k for k in current if saved.get(k) != current[k])
            raise GuardError(f"The {spec.reading} call changed since it started ({changed}).")
        return saved
    wl.write_json(path, current)
    return current


# Usage-limit messages the labeling's USAGE_LIMIT does not catch ("You've hit your limit ·
# resets 3pm", "Weekly limit reached"); HTTP statuses of the CLI's api_error_status that are
# transient (waited for, as INFRA_PATTERNS).
LIMIT_EXTRA = re.compile(
    r"hit your (?:\w+ )?limit|(?:5-hour|weekly|daily|session|usage) limit|limit reached"
    r"|out of (?:extra )?usage",
    re.I,
)
INFRA_STATUS = frozenset({408, 429, 500, 502, 503, 504, 529})


_FENCED_JSON = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.S)


def is_answers_text(text: Any) -> bool:
    """The text is an answers JSON: an object with an answers list (bare, fenced, or with words
    around it, as parse_cli_output reads a result)."""
    s = str(text or "").strip()
    fence = _FENCED_JSON.search(s)
    if fence:
        s = fence.group(1)
    else:
        start, end = s.find("{"), s.rfind("}")
        if start < 0 or end <= start:
            return False
        s = s[start : end + 1]
    try:
        obj = json.loads(s)
    except json.JSONDecodeError:
        return False
    return isinstance(obj, dict) and isinstance(obj.get("answers"), list)


def call_failure(res: CallResult, code: int, err: str) -> str:
    """What a call without a valid answers payload ran into: "usage_limit" (pause the run),
    "infra" (wait and call again) or "" (an output failure). Read from the result text and the
    error stream, and from the CLI's api_error_status, never from numbers elsewhere in the
    JSON (an output_tokens of 503 is not an HTTP 503), and never from a result text that is the
    answers JSON (an answer's note "national research network" made an error call infra, so
    the batch was waited on and paused for ever instead of failed). A usage limit is tested
    first."""
    if res.ok_json and not res.is_error and code == 0 and isinstance(res.payload, dict):
        return ""
    result = "" if is_answers_text(res.result_text) else res.result_text
    text = f"{result} {err}"
    if USAGE_LIMIT.search(text) or LIMIT_EXTRA.search(text):
        return "usage_limit"
    status = res.raw.get("api_error_status") if res.ok_json else None
    if (isinstance(status, int) and status in INFRA_STATUS) or INFRA_PATTERNS.search(text):
        return "infra"
    return ""


def append_jsonl(path: Path, entry: Mapping[str, Any]) -> None:
    """Append one JSON line; a line cut off by a killed run is closed first, so it never
    swallows the next entry."""
    line = json.dumps(entry, ensure_ascii=False, default=str) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab+") as f:
        f.seek(0, os.SEEK_END)
        if f.tell():
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                line = "\n" + line
        f.write(line.encode("utf-8"))


def read_log(stage_dir: Path) -> list[dict[str, Any]]:
    return wl.read_log(stage_dir)


def prior_output_failures(entries: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """Output failures per batch since the batch was last marked failed (a run that stopped
    part way keeps its count, so no batch gets a third attempt; --retry-failed starts anew)."""
    out: dict[str, int] = defaultdict(int)
    for e in entries:
        if e.get("event") == "batch_failed":
            out[str(e.get("batch"))] = 0
        elif e.get("status") == "invalid_output" and "batch_id" in e:
            out[str(e["batch_id"])] += 1
    return dict(out)


def saved_records(
    records: list[dict[str, Any]], items: list[dict[str, Any]], key: str, batch_id: str
) -> list[dict[str, Any]]:
    by_id = {it["id"]: it for it in items}
    return [{**r, key: by_id[r["id"]][key], "batch_id": batch_id} for r in records]


def _read_only(*paths: Path) -> None:
    for p in paths:
        if Path(p).exists():
            Path(p).chmod(0o444)


def _text(value: Any) -> str:
    """A runner's output as text: subprocess's TimeoutExpired keeps what a timed-out call
    printed as bytes even in text mode, and write_text of bytes crashed the run."""
    if value is None:
        return ""
    if isinstance(value, bytes | bytearray):
        return bytes(value).decode("utf-8", "replace")
    return str(value)


# --------------------------------------------------------------------------------------
# The calls' processes, Ctrl-C and the run lock
# --------------------------------------------------------------------------------------


class _Control:
    """What a running reading shares with its calls and its signal handler: `stop` (set by the
    first Ctrl-C: no new call starts), the live call processes, and the run's lock file."""

    def __init__(self, lock_path: Path | None = None) -> None:
        self.stop = threading.Event()
        self.mutex = threading.RLock()
        self.procs: set[subprocess.Popen] = set()
        self.signals = 0
        self.lock_path = lock_path

    def started(self, proc: subprocess.Popen) -> None:
        with self.mutex:
            self.procs.add(proc)
            stopping = self.stop.is_set()
        if stopping:  # a Ctrl-C came while this call was starting
            _kill_group(proc, signal.SIGTERM)

    def finished(self, proc: subprocess.Popen) -> None:
        with self.mutex:
            self.procs.discard(proc)

    def kill_all(self, sig: int) -> int:
        with self.mutex:
            procs = list(self.procs)
        for p in procs:
            _kill_group(p, sig)
        return len(procs)

    def release_lock(self) -> None:
        """Remove the lock file if this process holds it (the second Ctrl-C exits at once)."""
        if self.lock_path is None:
            return
        try:
            if _lock_holder(self.lock_path)[0] == os.getpid():
                self.lock_path.unlink()
        except OSError:
            pass


class _Current:
    """The reading this process is running, if any (one at a time): process_runner registers
    its calls with it."""

    control: _Control | None = None


_CURRENT = _Current()


def _kill_group(proc: subprocess.Popen, sig: int) -> None:
    """Signal a call's whole process group (its own session: process group ID = its PID)."""
    if proc.returncode is not None:
        return
    try:
        os.killpg(proc.pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def process_runner(
    cmd: list[str], stdin: str, cwd: Path, timeout: int, env: Mapping[str, str] | None = None
) -> tuple[int, str, str]:
    """Run one call as a child in its own session and process group (start_new_session): a
    Ctrl-C in the terminal reaches only this Python process, which ends the calls' groups itself
    (run_reading). A timeout kills the call's whole group. The output is always text (bytes a
    timed-out call printed are decoded). With a Ctrl-C already given, no call starts."""
    ctl = _CURRENT.control
    if ctl is not None and ctl.stop.is_set():
        return -int(signal.SIGTERM), "", "interrupted before the call started"
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=cwd,
            env=None if env is None else dict(env),
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
    except FileNotFoundError as e:
        return -127, "", f"CLI not found: {e}"
    if ctl is not None:
        ctl.started(proc)
    try:
        try:
            out, err = proc.communicate(stdin, timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_group(proc, signal.SIGKILL)
            try:
                out, _ = proc.communicate(timeout=30)
            except subprocess.TimeoutExpired as e:
                out = e.stdout
            return -9, _text(out), f"timed out after {timeout} s"
        return proc.returncode, _text(out), _text(err)
    finally:
        if ctl is not None:
            ctl.finished(proc)
        if proc.poll() is None:  # never leave a call running
            _kill_group(proc, signal.SIGKILL)


def cli_runner(cmd: list[str], stdin: str, cwd: Path, timeout: int) -> tuple[int, str, str]:
    """The real runner of the readings: process_runner with the labeling's environment
    (labeling_v2.call_env: the non-subscription variables and CLAUDECODE removed)."""
    return process_runner(cmd, stdin, cwd, timeout, env=call_env())


def _say(message: str) -> None:
    try:
        os.write(2, message.encode("utf-8", "replace"))
    except OSError:
        pass


KILL_AFTER_S = 10.0  # after the first Ctrl-C, a call still running gets SIGKILL


def _install_signals(ctl: _Control) -> dict[int, Any] | None:
    """The run's signal handlers (main thread only). The first Ctrl-C (or a SIGTERM) sets stop:
    no new call starts, the running calls' process groups get SIGTERM (SIGKILL after
    KILL_AFTER_S), and the run ends once its threads return. A second one kills the calls and
    exits at once (exit 130), removing the lock. A hang-up does that at once (exit 129), unless
    the run was started to ignore hang-ups (nohup): then a closed terminal leaves it running, as
    the labeling's runs survived one."""
    if threading.current_thread() is not threading.main_thread():
        return None

    def on_stop(signum: int, frame: Any) -> None:
        ctl.signals += 1
        if ctl.signals == 1:
            ctl.stop.set()
            n = ctl.kill_all(signal.SIGTERM)
            timer = threading.Timer(KILL_AFTER_S, ctl.kill_all, args=(signal.SIGKILL,))
            timer.daemon = True
            timer.start()
            _say(
                f"\nInterrupted: no new batch starts; stopping {n} running call(s). "
                "Press Ctrl-C again to exit at once.\n"
            )
            return
        ctl.kill_all(signal.SIGKILL)
        ctl.release_lock()
        _say("\nInterrupted twice: exiting now; unfinished batches stay pending.\n")
        os._exit(130)

    def on_hangup(signum: int, frame: Any) -> None:
        ctl.kill_all(signal.SIGKILL)
        ctl.release_lock()
        os._exit(129)

    handlers = {signal.SIGINT: on_stop, signal.SIGTERM: on_stop, signal.SIGHUP: on_hangup}
    if signal.getsignal(signal.SIGHUP) is signal.SIG_IGN:  # nohup: keep ignoring hang-ups
        del handlers[signal.SIGHUP]
    previous = {s: signal.getsignal(s) for s in handlers}
    for s, h in handlers.items():
        signal.signal(s, h)
    return previous


def _restore_signals(previous: dict[int, Any] | None) -> None:
    for s, h in (previous or {}).items():
        signal.signal(s, h)


def _lock_holder(path: Path) -> tuple[int | None, str | None]:
    """(process ID, host) a run.lock names. The lock is JSON ({"pid", "host", "started_at"});
    an older lock holds "<pid> <time>". (None, None) when it names no process."""
    return _parse_holder(Path(path).read_text(encoding="utf-8", errors="replace"))


def _parse_holder(text: str) -> tuple[int | None, str | None]:
    text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict):
        pid = data.get("pid")
        host = data.get("host")
        ok = isinstance(pid, int) and not isinstance(pid, bool) and pid > 0
        return (pid if ok else None), (str(host) if host else None)
    first = text.split()[0] if text.split() else ""
    return (int(first) if first.isdigit() and int(first) > 0 else None), None


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # a process of another user
    return True


def _same_file(fd: int, path: Path) -> bool:
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return False
    own = os.fstat(fd)
    return (st.st_dev, st.st_ino) == (own.st_dev, own.st_ino)


def _another_run(lock_path: Path, reading: str, pid: int | None) -> GuardError:
    named = f"process {pid} on this host" if pid else "a process"
    return GuardError(
        f"{lock_path}: another run of {reading} is going ({named} holds the lock). Wait for it "
        "to end, or stop it with Ctrl-C in its terminal."
    )


def _take_lock(lock_path: Path, reading: str, log: Callable[[str], None]) -> int:
    """Take run.lock (one run per reading at a time) and hold it until release_lock: an
    exclusive flock on the file, which the kernel releases when the holder dies. A lock file
    whose flock is held is a live run and is refused. A lock file left by a run that is no
    longer alive (a killed run) is taken over with a log line, under the flock, so two runs
    started at once after a crash cannot both take it, and neither removes the other's live
    lock (a read-then-unlink race of the earlier lock). A file that names a live process on
    this host, another host, or no process is refused as before. The file is re-checked after
    the flock (a run that ended may have removed the file it held)."""
    for _ in range(5):
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            try:
                pid, _ = _lock_holder(lock_path)
            except FileNotFoundError:
                pid = None
            raise _another_run(lock_path, reading, pid) from None
        except OSError:
            os.close(fd)
            raise
        if not _same_file(fd, lock_path):
            os.close(fd)  # the run that held it removed it on its way out: take the new file
            continue
        try:
            text = os.pread(fd, 4096, 0).decode("utf-8", "replace")
            pid, host = _parse_holder(text)
            if text.strip():
                if pid is None:
                    raise GuardError(
                        f"{lock_path} exists and names no process. Make sure no run of "
                        f"{reading} is going, remove the file and run again."
                    )
                if host and host != socket.gethostname():
                    raise GuardError(
                        f"{lock_path} was taken by process {pid} on another host; whether that "
                        "run is going cannot be told from here. Make sure it is not, remove the "
                        "file and run again."
                    )
                if _pid_alive(pid):
                    raise GuardError(
                        f"{lock_path}: another run of {reading} is going (process {pid} on "
                        "this host is alive). Wait for it to end, or stop it with Ctrl-C in its "
                        "terminal. If that process is not a run of this script, remove the file "
                        "and run again."
                    )
                log(f"[{reading}] removed a stale run.lock: process {pid} is not running")
                append_jsonl(
                    lock_path.parent / "log.jsonl",
                    {"event": "stale_lock_removed", "reading": reading, "pid": pid, "at": now()},
                )
            record = {"pid": os.getpid(), "host": socket.gethostname(), "started_at": now()}
            os.ftruncate(fd, 0)
            os.pwrite(fd, (json.dumps(record) + "\n").encode(), 0)
            return fd
        except BaseException:
            os.close(fd)
            raise
    raise GuardError(f"{lock_path} could not be taken. Run again.")


def _release_lock(fd: int, lock_path: Path) -> None:
    """Remove run.lock while its flock is still held (so a run waiting on the old file finds it
    gone and takes a new one), and only when the file there is the one this run holds."""
    try:
        if _same_file(fd, lock_path):
            lock_path.unlink()
    except OSError:
        pass
    finally:
        os.close(fd)


def run_reading(
    spec: ReadingSpec,
    rs: RunSettings,
    *,
    runner: Runner,
    retry_failed: bool = False,
    limit: int | None = None,
    read_only: bool = False,
    sleep: Callable[[float], Any] | None = None,
    log: Callable[[str], None] = print,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """Run every pending batch of one reading (the labeling's rules): resumable (done batches
    are kept); every call's input, raw output and error stream archived; a batch failing the
    output check (the alignment check included) re-run once; a pause on a usage limit, after the
    infra waits run out, or when more than the set share of batches fail twice. The log records
    each call's models, duration and usage, and each run's wall time.

    `runner` has no default: only the script passes the real CLI runner (cli_runner). One run
    at a time holds the stage (run.lock; a stale lock is removed). With read_only (production),
    every archived call and label file is made read-only once written. A call that made a web
    request, or tried a tool, fails the output check (the settings: tools none). Ctrl-C: see
    _install_signals; the summary then says interrupted, and every unfinished batch stays
    pending. `sleep` (the infra waits) defaults to a wait that a Ctrl-C ends."""
    call = check_call_spec(spec)
    cwd = spec.stage_dir / "_empty_cwd"
    cwd.mkdir(parents=True, exist_ok=True)
    lock_path = spec.stage_dir / "run.lock"
    fd = _take_lock(lock_path, spec.reading, log)
    ctl = _Control(lock_path)
    previous = None
    try:
        _CURRENT.control = ctl
        previous = _install_signals(ctl)
        return _run_reading(
            spec, rs, call, cwd, runner, retry_failed, limit, read_only, sleep, log, clock, ctl
        )
    finally:
        _restore_signals(previous)
        _CURRENT.control = None
        _release_lock(fd, lock_path)


def _run_reading(
    spec, rs, call, cwd, runner, retry_failed, limit, read_only, sleep, log, clock, ctl
):
    status = stage_status(spec.stage_dir)
    todo = [b for b, s in status.items() if s == "pending" or (retry_failed and s == "failed")]
    if limit is not None:
        todo = todo[: int(limit)]
    n_total = len(status)
    lock = threading.Lock()
    paused = threading.Event()
    counters = {"failed_twice": 0 if retry_failed else sum(s == "failed" for s in status.values())}
    log_path = spec.stage_dir / "log.jsonl"
    prior = prior_output_failures(read_log(spec.stage_dir))
    wait_for = sleep if sleep is not None else ctl.stop.wait
    run_t0 = clock()

    def append_log(entry: dict[str, Any]) -> None:
        with lock:
            append_jsonl(log_path, entry)

    def mark_failed(batch_id: str, attempt: int) -> str:
        wl.write_json(
            spec.stage_dir / "failed" / f"{batch_id}.json",
            {"batch_id": batch_id, "failed_at": now(), "attempts": attempt},
        )
        append_log({"event": "batch_failed", "batch": batch_id, "attempts": attempt, "at": now()})
        with lock:
            counters["failed_twice"] += 1
            if n_total and counters["failed_twice"] / n_total > rs.pause_share:
                paused.set()
                log(
                    f"[{spec.reading}] {counters['failed_twice']} of {n_total} batches failed "
                    f"twice (more than {rs.pause_share:.0%}): pausing for review"
                )
        return "failed"

    def log_interrupted(entry: dict[str, Any], why: str) -> str:
        # stopped by the Ctrl-C: neither an output failure nor an attempt of the two
        entry["status"] = "interrupted"
        entry["errors"] = [why[:300]]
        append_log(entry)
        return "stopped"

    def one(batch_id: str) -> str:
        if ctl.stop.is_set():
            return "not_started"
        batch = json.loads((spec.stage_dir / "batches" / f"{batch_id}.json").read_text())
        items = batch["items"]
        message = spec.render(items)
        attempt = len(list((spec.stage_dir / "attempts").glob(f"{batch_id}.a*.stdout.json")))
        # --retry-failed gives a failed batch two new attempts; a pending batch keeps the output
        # failures it already has (a stopped run never gives it a third)
        fresh = retry_failed and status.get(batch_id) == "failed"
        output_failures = 0 if fresh else prior.get(batch_id, 0)
        infra_waits = 0
        if output_failures >= rs.max_attempts:
            return mark_failed(batch_id, attempt)
        while output_failures < rs.max_attempts:
            if paused.is_set():
                return "skipped"
            if ctl.stop.is_set():
                return "stopped"
            attempt += 1
            stem = spec.stage_dir / "attempts" / f"{batch_id}.a{attempt}"
            stem.parent.mkdir(parents=True, exist_ok=True)
            Path(f"{stem}.stdin.txt").write_text(message, encoding="utf-8")
            started = now()
            t0 = clock()
            code, out, err = runner(spec.command, message, cwd, rs.timeout)
            out, err = _text(out), _text(err)
            elapsed = round(clock() - t0, 1)
            Path(f"{stem}.stdout.json").write_text(out, encoding="utf-8")
            Path(f"{stem}.stderr.txt").write_text(err, encoding="utf-8")
            if read_only:
                _read_only(
                    *(Path(f"{stem}.{x}") for x in ("stdin.txt", "stdout.json", "stderr.txt"))
                )
            res = parse_cli_output(out)
            usage = wl.call_usage(res.raw)
            entry = {
                "batch_id": batch_id,
                "reading": spec.reading,
                "attempt": attempt,
                "started_at": started,
                "elapsed_s": elapsed,
                "exit_code": code,
                "model_requested": spec.model,
                "models_used": res.models,
                "cost_usd": res.cost_usd,
                "duration_ms": res.duration_ms,
                "session_id": res.session_id,
                "n_items": len(items),
                "usage": usage,
                "command_sha256": call["command_sha256"],
                "prompt_sha256": call["system_prompt_sha256"],
                "message_sha256": sha256_text(message),
            }
            if ctl.stop.is_set() and code != 0:
                return log_interrupted(entry, err or "stopped by Ctrl-C")
            failure = call_failure(res, code, err)
            if failure:
                entry["status"] = "infra_error"
                entry["failure"] = failure
                entry["errors"] = [(res.error or err or res.result_text)[:500]]
                append_log(entry)
                if failure == "usage_limit":
                    paused.set()
                    log(f"[{spec.reading}] usage limit reached at {batch_id}: pausing the run")
                    return "paused"
                if infra_waits >= len(rs.waits):
                    paused.set()
                    log(f"[{spec.reading}] repeated infrastructure errors at {batch_id}: pausing")
                    return "paused"
                wait_for(rs.waits[infra_waits])
                infra_waits += 1
                continue
            errors: list[str] = []
            if not res.ok_json:
                errors.append("output was not the CLI's JSON (see stdout/stderr files)")
            elif res.is_error:
                errors.append(f"CLI reported an error: {res.error[:300]}")
            if res.ok_json and not model_matches(spec.model, res.models):
                # the settings: accepted only when the model is among those the usage records
                # (a JSON that records no model passes no longer)
                errors.append(f"model mismatch: requested {spec.model}, used {res.models}")
            if usage["permission_denials"]:
                errors.append(f"tool use attempted and denied: {usage['permission_denials']}")
            web = wl.web_requests(usage)
            if web:
                errors.append(f"the call made {web} web requests (tools: none)")
            elif res.ok_json and web is None:
                errors.append("the call's usage records no web-request count (tools: none)")
            records: list[dict[str, Any]] = []
            if not errors:
                records, errors = spec.validate(res.payload, items)
            if errors and ctl.stop.is_set():
                # a call the Ctrl-C reached that ended without valid answers, whatever its exit
                # code (a CLI that catches SIGTERM may exit 0 with an error JSON)
                return log_interrupted(entry, f"stopped by Ctrl-C, no valid answers: {errors[0]}")
            if not errors:
                key = "pair_id" if spec.role == "merge" else "unit_id"
                label = spec.stage_dir / "labels" / f"{batch_id}.json"
                wl.write_json(
                    label,
                    {
                        "batch_id": batch_id,
                        "reading": spec.reading,
                        "attempt": attempt,
                        "model_requested": spec.model,
                        "models_used": res.models,
                        "answered_at": started,
                        "elapsed_s": elapsed,
                        "duration_ms": res.duration_ms,
                        "cost_usd": res.cost_usd,
                        "usage": usage,
                        "records": saved_records(records, items, key, batch_id),
                    },
                )
                if read_only:
                    _read_only(label)
                marker = spec.stage_dir / "failed" / f"{batch_id}.json"
                if marker.exists():
                    marker.unlink()
                entry["status"] = "ok"
                append_log(entry)
                return "done"
            output_failures += 1
            entry["status"] = "invalid_output"
            entry["errors"] = errors[:20]
            append_log(entry)
        return mark_failed(batch_id, attempt)

    results: dict[str, int] = {}
    log(f"[{spec.reading}] {len(todo)} batches to run of {n_total}, {rs.workers} at a time")
    with ThreadPoolExecutor(max_workers=max(1, rs.workers)) as ex:
        futures = {ex.submit(one, b): b for b in todo}
        pending = set(futures)
        i = 0
        while pending:
            # a short wait, so that the signal handler (main thread) runs within half a second
            done, pending = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
            for fut in sorted(done, key=lambda f: futures[f]):
                r = fut.result()
                results[r] = results.get(r, 0) + 1
                i += 1
                if r != "not_started":
                    log(f"[{spec.reading}] {i}/{len(todo)} {futures[fut]}: {r}")
    interrupted = ctl.stop.is_set()
    append_log(
        {
            "event": "run_end",
            "reading": spec.reading,
            "at": now(),
            "wall_s": round(clock() - run_t0, 1),
            "workers": rs.workers,
            "ran": len(todo),
            "results": results,
            "paused": paused.is_set(),
            "interrupted": interrupted,
        }
    )
    if interrupted:
        log(
            f"[{spec.reading}] interrupted: {results.get('stopped', 0)} running call(s) "
            "stopped and logged as interrupted (not output failures), "
            f"{results.get('not_started', 0)} batch(es) not started; unfinished batches stay "
            "pending. Run the same command again to resume."
        )
    summary = {
        "reading": spec.reading,
        "ran": len(todo),
        **results,
        "paused": paused.is_set(),
        "interrupted": interrupted,
    }
    summary["status_after"] = dict(Counter(stage_status(spec.stage_dir).values()))
    return summary


def load_answers(stage_dir: Path, key: str = "unit_id") -> dict[str, dict[str, Any]]:
    """Every saved answer of one reading by unit (or pair); an item answered twice stops."""
    out: dict[str, dict[str, Any]] = {}
    for f in sorted((Path(stage_dir) / "labels").glob("*.json")):
        for rec in json.loads(f.read_text(encoding="utf-8"))["records"]:
            if rec[key] in out:
                raise GuardError(f"{Path(stage_dir).name}: {rec[key]} answered twice.")
            out[rec[key]] = rec
    return out


def reading_complete(stage_dir: Path) -> bool:
    st = stage_status(stage_dir)
    return bool(st) and all(v == "done" for v in st.values())


def verify_reading(spec: ReadingSpec) -> dict[str, Any]:
    """Re-derive every label file of a reading from its archive (before the answers are used):
    each batch has one label file and exactly one ok log entry, of the label's attempt; the
    archived input is the batch's message as rendered now and as logged; the archived raw
    output, parsed and checked again, gives exactly the label's records. A label edited by
    hand, or removed and answered again, stops the step. Returns the counts; raises
    GuardError listing the problems."""
    stage = spec.stage_dir
    key = "pair_id" if spec.role == "merge" else "unit_id"
    ok: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in read_log(stage):
        if "batch_id" in e and e.get("status") == "ok":
            ok[str(e["batch_id"])].append(e)
    problems: list[str] = []
    batch_ids = [b.stem for b in sorted((stage / "batches").glob("*.json"))]
    labels = {f.stem for f in (stage / "labels").glob("*.json")}
    for extra in sorted(labels - set(batch_ids)):
        problems.append(f"{extra}: a label file without a batch")
    for bid in batch_ids:
        label = stage / "labels" / f"{bid}.json"
        if not label.exists():
            problems.append(f"{bid}: no label file")
            continue
        lab = json.loads(label.read_text(encoding="utf-8"))
        entries = ok.get(bid, [])
        if len(entries) != 1:
            problems.append(f"{bid}: {len(entries)} ok log entries, not one")
            continue
        att = lab.get("attempt")
        if entries[0].get("attempt") != att:
            problems.append(f"{bid}: the label's attempt is not the logged one")
            continue
        stem = stage / "attempts" / f"{bid}.a{att}"
        stdin, stdout = Path(f"{stem}.stdin.txt"), Path(f"{stem}.stdout.json")
        if not stdin.exists() or not stdout.exists():
            problems.append(f"{bid}: attempt {att} is not archived")
            continue
        items = json.loads((stage / "batches" / f"{bid}.json").read_text())["items"]
        sent = sha256_text(stdin.read_text(encoding="utf-8"))
        if not (sent == entries[0].get("message_sha256") == sha256_text(spec.render(items))):
            problems.append(f"{bid}: the archived input is not the batch's message")
            continue
        res = parse_cli_output(stdout.read_text(encoding="utf-8"))
        records, errors = spec.validate(res.payload, items)
        if errors:
            problems.append(f"{bid}: the archived output fails the check ({errors[0]})")
            continue
        if saved_records(records, items, key, bid) != lab.get("records"):
            problems.append(f"{bid}: the label's records are not the archived output's")
    if problems:
        raise GuardError(
            f"{spec.reading}: {len(problems)} label files do not match the archive: "
            + "; ".join(problems[:5])
        )
    return {"batches": len(batch_ids), "labels_verified": len(batch_ids)}


def usage_summary(stage_dir: Path) -> dict[str, Any]:
    """Calls, time and usage of one reading from its log (websearch_l3.usage_summary): the web
    counts are kept as the per-call evidence that no tool ran (they must be zero)."""
    return wl.usage_summary(stage_dir)


def reading_record(stage_dir: Path) -> dict[str, Any]:
    """How one reading's answers were produced, for the manifests: the sha256 of its
    call_spec.json, the CLI versions and sign-in records of its runs, and a sha256 over the
    names and contents of every archived call."""
    stage = Path(stage_dir)
    spec = stage / "call_spec.json"
    runs = [e for e in read_log(stage) if e.get("event") == "run_start"]
    h = hashlib.sha256()
    files = sorted((stage / "attempts").glob("*")) if (stage / "attempts").exists() else []
    for f in files:
        h.update(f.name.encode() + b"\0" + hashlib.sha256(f.read_bytes()).digest())
    return {
        "call_spec_sha256": hashlib.sha256(spec.read_bytes()).hexdigest()
        if spec.exists()
        else None,
        "cli_versions": sorted({str(e.get("cli_version")) for e in runs}),
        "auth": [e.get("auth") for e in runs],
        "runs": len(runs),
        "attempt_files": len(files),
        "attempts_sha256": h.hexdigest(),
    }


# --------------------------------------------------------------------------------------
# Stage pins: the code each stage depends on
# --------------------------------------------------------------------------------------

# The stages of the script's steps, in order, and the stages each one's steps depend on. A step
# checks the pins of its upstream stages against their first manifests and its own stage's
# against the first manifest of its stage (the script holds the settings and prompt pins).
STAGES = ("read", "settle", "resolve", "merge", "assemble", "validate", "report")
UPSTREAM: dict[str, tuple[str, ...]] = {
    "read": (),
    "settle": ("read",),
    "resolve": ("read", "settle"),
    "merge": ("read", "settle", "resolve"),
    "assemble": ("read", "settle", "resolve", "merge"),
    "validate": ("read", "settle", "resolve", "merge", "assemble"),
    "report": ("read", "settle", "resolve", "merge", "assemble"),
}
STAGE_PROMPTS = {"read": "read", "settle": "settle", "merge": "merge"}  # stage -> prompt role
# The role tables, and the roles whose entries each stage's code pin holds (_role_view): the
# read pin holds ROLE_OF's r1 and r2 and the read entries of the others, so a new role or
# reading (a third merge reading, say) or a change to another role's entry leaves it as it is.
ROLE_TABLES = ("ROLE_OF", "PROMPT_FILES", "ANSWER_FIELDS", "ANSWER_BOOLEANS", "RENDER", "VALIDATE")
STAGE_ROLES: dict[str, frozenset[str]] = {
    "read": frozenset({"read"}),
    "settle": frozenset({"settle"}),
    "merge": frozenset({"merge"}),
}
# The roots of the code each stage pins (names in this module); stage_code follows every
# function, class and constant they reach through the project's modules. The read stage: what
# prepare freezes into units.parquet and the batches (the masked text, the candidate, the site
# country, the batches), the settings check every step runs (check_settings) and everything a
# call of r1 or r2 depends on in this module (message, schema, command, runner, output and
# alignment check, retries, the lock and Ctrl-C); the script adds the run wrapper's call path
# (l3c_local.py SCRIPT_CODE_ROOTS). The settle stage: the settle message and batches, the
# agreement, the final answers and the re-derivation of the labels. The resolve stage: the
# unit's places (text_places), the normalization, keys, offline lookup, local keys, merge
# candidates and groups, and the merge batches (resolve writes them). The merge stage: the
# merge message and answer check. Assemble, validate
# and report code is recorded by the commit in their manifests, not pinned.
#
# While r1 and r2 run, everything the read pin covers must stay as it is (a test compares the
# pin with the value recorded when the round that started the readings was committed; the
# production prepare manifest is compared too once it exists). Besides this module's read
# path, the read pin covers code in other modules: geography_v2.mentions and every table it
# reads, ror_pass2's segmentation (unit_segments, classify, FUNCTION_WORDS, is_corporate_suffix,
# term_pattern, nfc, ...), labeling_v2 (build_command, parse_cli_output, make_batches,
# batch_items, call_env, stage_status, check_auth, ...), websearch_l3 (call_usage, web_requests,
# write_json, read_log), ror.has_email and units_v2's e-mail patterns. A later round that changes
# resolve, merge or assemble rules therefore never edits those modules, PREP_ tables or prep_
# functions while the readings run: it adds or amends resolve-side copies in this module
# (normalize, ABBREVIATIONS, GENERIC_WORDS, CITY_VARIANTS, LEGAL_WORDS, _FUNCTION_WORDS, its own
# city functions instead of geography_v2's) and new functions of its own. The read stage pins
# only its own entries of the role tables (ROLE_TABLES), so a new role or reading may be added.
CODE_ROOTS: dict[str, tuple[str, ...]] = {
    "read": (
        "check_settings",
        "visible_text",
        "mask_text",
        "vocabulary",
        "rule_candidate",
        "site_countries",
        "read_items",
        "distinct_batches",
        "reading_batches",
        "start_key",
        "render_read_message",
        "validate_read_answers",
        "alignment_errors",
        "start_matches",
        "align_form",
        "read_answer_fields",
        "answer_schema",
        "system_prompt",
        "reading_command",
        "reading_spec",
        "ReadingSpec",
        "check_call_spec",
        "run_settings",
        "run_reading",
        "cli_runner",
        "process_runner",
        "call_failure",
        "prior_output_failures",
        "saved_records",
        "append_jsonl",
        "read_log",
        "COUNTRY",
        "INSTITUTION_FIELDS",
        "MIN_START_CHARS",
        "KILL_AFTER_S",
        *ROLE_TABLES,
    ),
    "settle": (
        "render_settle_message",
        "_answer_view",
        "settle_ab_rng",
        "settle_batches",
        "reading_key",
        "readings_agree",
        "final_answer_row",
        "final_answers",
        "FINAL_COLUMNS",
        "verify_reading",
        "load_answers",
        "reading_complete",
        *ROLE_TABLES,
    ),
    "resolve": (
        "resolve",
        "build_index",
        "term_words",
        "abbreviation_table",
        "text_places",
        "local_entries",
        "merge_candidates",
        "merge_components",
        "pair_tests",
        "merge_batches",
        "MERGE_BATCH_SIZE",
        "MERGE_EXAMPLES",
        "MERGE_SEEDS",
        "MERGE_COMPONENT_CAP",
        "PAIR_COLUMNS",
        "COMPONENT_COLUMNS",
    ),
    "merge": (
        "render_merge_message",
        "_side",
        "validate_merge_answers",
        "merge_answer_fields",
        "MERGE_FIELDS",
        *ROLE_TABLES,
    ),
}
_PIN_DIRS = ("src/", "scripts/", "tests/")


def _role_view(name: str, table: Mapping[str, Any], stage: str) -> dict[str, Any]:
    """A stage's own entries of a role table: ROLE_OF's readings of the stage's roles, the
    other tables' entries of its roles."""
    roles = STAGE_ROLES[stage]
    if name == "ROLE_OF":
        return {k: v for k, v in table.items() if v in roles}
    return {k: v for k, v in table.items() if k in roles}


_PIN_CACHE: dict[tuple[str, int], tuple[Any, Any]] = {}


def _cached(kind: str, obj: Any, compute: Callable[[Any], Any]) -> Any:
    """compute(obj), kept for the life of the process: a function's or class's source, the
    names its code reads, a constant's text. The object is held, so its id is not reused; a
    replaced object (another function, another table) is computed anew. A step computes its
    pins at its start, from the code it has loaded. clear_pin_cache() forgets everything."""
    key = (kind, id(obj))
    hit = _PIN_CACHE.get(key)
    if hit is None or hit[0] is not obj:
        hit = (obj, compute(obj))
        _PIN_CACHE[key] = hit
    return hit[1]


def clear_pin_cache() -> None:
    _PIN_CACHE.clear()


def _relative_source(f: Any) -> str | None:
    """A source file's path relative to the project when it lies under src, scripts or tests."""
    if not f:
        return None
    p = Path(f).resolve()
    if not p.is_relative_to(ROOT):
        return None
    r = p.relative_to(ROOT).as_posix()
    return r if r.startswith(_PIN_DIRS) and "site-packages" not in r else None


def _source_file(obj: Any) -> str | None:
    try:
        f = inspect.getsourcefile(obj)
    except TypeError:
        return None
    return _relative_source(f)


def _project_file(obj: Any) -> str | None:
    """The file under the project's src, scripts or tests that defines obj, relative to the
    project; None for the standard library and installed packages (recorded by the manifests'
    versions, not pinned)."""
    return _cached("file", obj, _source_file)


def _pattern_form(node: Any) -> Any:
    """A parsed regular expression as nested tuples, the alternatives of each branch and the
    members of each character set sorted: ror_pass2 builds _OTHER_LEAD from a set, so its
    pattern string (not what it matches) followed the string hash seed. A reordering of
    alternatives alone therefore leaves a pin unchanged."""
    if isinstance(node, re._parser.SubPattern):
        return tuple(_pattern_form(x) for x in node.data)
    if isinstance(node, tuple) and len(node) == 2 and isinstance(node[0], int):
        op, av = node
        name = str(op)
        if name == "BRANCH":
            return (name, tuple(sorted((_pattern_form(x) for x in av[1]), key=repr)))
        if name == "IN":
            return (name, tuple(sorted((_pattern_form(x) for x in av), key=repr)))
        return (name, _pattern_form(av))
    if isinstance(node, list | tuple):
        return tuple(_pattern_form(x) for x in node)
    return node


def _pattern_text(p: re.Pattern[str]) -> str:
    try:
        form = _pattern_form(re._parser.parse(p.pattern, p.flags))
    except Exception:  # noqa: BLE001 - any parser trouble: fall back to the pattern string
        return f"re.compile({p.pattern!r}, {int(p.flags)})"
    return f"re.compile(<{form!r}>, {int(p.flags)})"


def _stable(v: Any, depth: int = 0) -> str:
    """A constant as stage_code hashes it, the same in every process: sets and mappings sorted
    (a frozenset's repr follows the string hash seed), project paths relative to the project,
    functions and classes by name, other objects by their type."""
    if depth > 30:
        raise ValueError("a constant nested too deeply to pin")
    d = depth + 1
    if v is None or isinstance(v, bool | int | float | complex | str | bytes):
        return repr(v)
    if isinstance(v, re.Pattern):
        return _pattern_text(v)
    if isinstance(v, enum.Enum):
        return f"{type(v).__qualname__}.{v.name}"
    if isinstance(v, Path):
        if v.is_absolute() and v.is_relative_to(ROOT):
            return f"Path(<project>/{v.relative_to(ROOT).as_posix()!r})"
        return f"Path({v.as_posix()!r})"
    if isinstance(v, types.ModuleType):
        return f"<module {v.__name__}>"
    if isinstance(v, type) or (callable(v) and hasattr(v, "__qualname__")):
        return f"<{getattr(v, '__module__', '?')}.{v.__qualname__}>"
    if dataclasses.is_dataclass(v):
        fs = ",".join(f"{f.name}={_stable(getattr(v, f.name), d)}" for f in dataclasses.fields(v))
        return f"{type(v).__qualname__}({fs})"
    if isinstance(v, tuple) and hasattr(v, "_fields"):
        return f"{type(v).__qualname__}{_stable(tuple(v), d)}"
    if isinstance(v, list | tuple):
        inner = ",".join(_stable(x, d) for x in v)
        return f"[{inner}]" if isinstance(v, list) else f"({inner})"
    if isinstance(v, set | frozenset):
        return f"{type(v).__name__}({{{','.join(sorted(_stable(x, d) for x in v))}}})"
    if isinstance(v, Mapping):
        pairs = sorted(f"{_stable(k, d)}:{_stable(x, d)}" for k, x in v.items())
        return "{" + ",".join(pairs) + "}"
    return f"<{type(v).__module__}.{type(v).__qualname__} object>"


def _object_text(obj: Any) -> str:
    """A function's or class's source (with a function's default values)."""
    try:
        src = inspect.getsource(obj)
    except (OSError, TypeError):
        src = "<no source>"
    if isinstance(obj, types.FunctionType):
        src += f"\ndefaults={_stable(obj.__defaults__)}\nkwdefaults={_stable(obj.__kwdefaults__)}"
    return src


def _code_names(fn: types.FunctionType) -> tuple[tuple[str, str | None], ...]:
    """The global names a function's code (nested code included) loads, each with the
    attribute loaded right after it (rp.nfc: ("rp", "nfc")), read from its bytecode."""
    out: list[tuple[str, str | None]] = []

    def walk(code: types.CodeType) -> None:
        ins = list(dis.get_instructions(code))
        for i, x in enumerate(ins):
            if x.opname in ("LOAD_GLOBAL", "LOAD_NAME"):
                nxt = ins[i + 1] if i + 1 < len(ins) else None
                attr = nxt.argval if nxt is not None and nxt.opname == "LOAD_ATTR" else None
                out.append((str(x.argval), attr))
        for c in code.co_consts:
            if isinstance(c, types.CodeType):
                walk(c)

    walk(fn.__code__)
    return tuple(out)


def _class_functions(cls: type) -> list[types.FunctionType]:
    out = []
    for attr in vars(cls).values():
        for f in (
            getattr(attr, "__func__", None),
            getattr(attr, "fget", None),
            getattr(attr, "fset", None),
            attr,
        ):
            if isinstance(f, types.FunctionType) and _project_file(f) is not None:
                out.append(f)
    return out


def _references(obj: Any) -> list[tuple[str | None, str | None, Any]]:
    """(file, name, value) of what a function's code reads, looked up now: its globals (file:
    the function's own, whose globals they are), and the attributes it reads of the project's
    modules (rp.nfc, ror.has_email: file of that module); a class: what its methods read, and
    its base classes. The file comes from the function itself, not from sys.modules, so a script
    loaded by path (l3c_local.py) has its constants pinned too."""
    if isinstance(obj, type):
        out: list[tuple[str | None, str | None, Any]] = [
            (None, None, base) for base in obj.__bases__
        ]
        for f in _class_functions(obj):
            out += _references(f)
        return out
    g = obj.__globals__
    own = _project_file(obj)
    out = []
    for name, attr in _cached("names", obj, _code_names):
        if name not in g:
            continue
        val = g[name]
        if isinstance(val, types.ModuleType):
            mod_file = _project_file(val)
            if attr is not None and mod_file is not None and hasattr(val, attr):
                out.append((mod_file, attr, getattr(val, attr)))
            continue
        out.append((own, name, val))
    for v in (*(obj.__defaults__ or ()), *(obj.__kwdefaults__ or {}).values()):
        if isinstance(v, types.FunctionType | type):
            out.append((None, None, v))
    return out


_THIS_FILE = _relative_source(__file__)


def code_items(
    roots: Iterable[str], namespace: Mapping[str, Any] | None = None, stage: str | None = None
) -> dict[str, str]:
    """file:name -> text of every function, class and constant in the project that the roots
    reach: functions and classes by their source (with a function's defaults), constants by
    _stable. The roots are names in `namespace` (default: this module; the script passes its
    globals()). With a stage, this module's role tables (ROLE_TABLES) count only with that
    stage's entries (_role_view; key "file:NAME[stage]"). Names are looked up when called, so a
    changed or replaced name counts."""
    ns = globals() if namespace is None else namespace
    root_file = _relative_source(ns.get("__file__"))
    queue: list[tuple[str | None, str | None, Any]] = [(root_file, n, ns[n]) for n in roots]
    items: dict[str, str] = {}
    explored: set[int] = set()
    while queue:
        file, name, obj = queue.pop(0)
        if isinstance(obj, types.FunctionType):
            obj = inspect.unwrap(obj)
        if isinstance(obj, types.ModuleType):
            continue
        if isinstance(obj, types.FunctionType | type):
            f = _project_file(obj)
            if f is None or id(obj) in explored:
                continue
            explored.add(id(obj))
            qual = obj.__qualname__
            key = f"{f}:{name if '<lambda>' in qual and name else qual}"
            items[key] = _cached("text", obj, _object_text)
            queue += _references(obj)
            continue
        if file is None or not name:
            continue
        if stage in STAGE_ROLES and file == _THIS_FILE and name in ROLE_TABLES:
            items.setdefault(f"{file}:{name}[{stage}]", _stable(_role_view(name, obj, stage)))
        else:
            items.setdefault(f"{file}:{name}", _cached("stable", obj, _stable))
    return items


def stage_code(stage: str) -> dict[str, str]:
    """The code a stage pins: what CODE_ROOTS[stage] reach, less what an upstream stage pins
    (that stage's pin covers it, and every later step checks it)."""
    if stage not in CODE_ROOTS:
        return {}
    own = code_items(CODE_ROOTS[stage], stage=stage)
    for s in UPSTREAM[stage]:
        if s in CODE_ROOTS:
            for k in code_items(CODE_ROOTS[s], stage=s):
                own.pop(k, None)
    return own


def pin_of(items: Mapping[str, str]) -> str:
    return sha256_text("\n\0".join(f"{k}\n{items[k]}" for k in sorted(items)))


def stage_code_sha256(stage: str) -> str:
    """The stage's code pin (pin_of(stage_code(stage)))."""
    return pin_of(stage_code(stage))


def stage_code_items(stage: str) -> list[str]:
    """The names of what the stage's code pin covers (recorded in the manifests)."""
    return sorted(stage_code(stage))


# --------------------------------------------------------------------------------------
# Batches
# --------------------------------------------------------------------------------------


def read_items(unit_ids: list[str], units: Mapping[str, Mapping[str, Any]]) -> list[dict]:
    """Items of one reading batch: short id, unit_id, masked text, candidate, and the site
    country shown (site_countries: every site's country of a multi-site unit; else the L8
    site country)."""
    items = batch_items(unit_ids, {u: units[u]["text"] for u in unit_ids})
    for it in items:
        u = units[it["unit_id"]]
        shown = u.get("site_countries")
        it["candidate"] = u.get("candidate") or ""
        it["site_country"] = str((shown if shown is not None else u.get("site_country")) or "")
    return items


def site_countries(code: Any, status: Any, multi_site: Any, sites: Any) -> tuple[str, str]:
    """(the L8 site country, the site country shown to the readers). The site country is L8's
    country when its status is resolved (the rightmost site, as L8 keeps it). A unit naming
    sites in several countries (multi_site) shows every site's country in text order, joined by
    "; ": "HL7 Europe Foundation, ..., Brussels, Belgium; ..., Switzerland" showed CH alone,
    while the readers take the first organization, which is in BE. L8 lists the countries
    named as countries; its site country, read from the rightmost mention (a state code, say),
    ends the list when the list lacks it."""
    site = str(code or "") if str(status) == "resolved" else ""
    shown = site
    if bool(multi_site) and isinstance(sites, str):
        listed = [s for s in sites.split("|") if s]
        if site and site not in listed:
            listed.append(site)
        if listed:
            shown = "; ".join(listed)
    return site, shown


def distinct_batches(
    ids: Iterable[str], seed: int, size: int, prefix: str, key: Callable[[str], Any]
) -> list[dict[str, Any]]:
    """The labeling's seeded order (make_batches: sorted, shuffled with `seed`) dealt into
    ceil(n / size) batches so that no two items of a batch share key(id): each id in turn goes
    to the least-filled batch (ties: the first) with room that holds no item of its key; a new
    batch only when none is left. Every id lands in exactly one batch of at most `size` items.
    Found in the real units: 48 of 162 batches held two texts with the same first 40
    characters, which the alignment check cannot tell apart."""
    ids = list(ids)
    order = make_batches(ids, seed, max(1, len(ids)))[0]["unit_ids"] if ids else []
    n = math.ceil(len(order) / size) if order else 0
    batches: list[list[str]] = [[] for _ in range(n)]
    keys: list[set[Any]] = [set() for _ in range(n)]
    for u in order:
        k = key(u)
        best = -1
        for i, b in enumerate(batches):
            if len(b) < size and k not in keys[i] and (best < 0 or len(b) < len(batches[best])):
                best = i
        if best < 0:
            batches.append([])
            keys.append(set())
            best = len(batches) - 1
        batches[best].append(u)
        keys[best].add(k)
    width = max(4, len(str(len(batches))))
    return [
        {"batch_id": f"{prefix}{i + 1:0{width}d}", "unit_ids": b} for i, b in enumerate(batches)
    ]


def reading_batches(
    unit_ids: Iterable[str],
    units: Mapping[str, Mapping[str, Any]],
    reading: str,
    seed: int,
    size: int,
) -> list[dict[str, Any]]:
    """The batches of r1 or r2: the units in the reading's seeded order, cut so that no two
    texts of a batch share their start (distinct_batches, start_key); every message passes the
    e-mail guard."""
    out = []
    key = lambda u: start_key(units[u]["text"])  # noqa: E731
    for b in distinct_batches(unit_ids, seed, size, f"{reading}b", key):
        items = read_items(b["unit_ids"], units)
        render_read_message(items)
        out.append({"batch_id": b["batch_id"], "reading": reading, "seed": seed, "items": items})
    return out


def reading_key(rec: Mapping[str, Any]) -> str:
    """What a reading names, for the agreement: none, or normalized name | country. The name is
    normalized as at prepare (prep_normalize), so resolve's normalization may still be amended
    after settle-prepare without changing which units went to the settle reading."""
    if not rec.get("identifiable"):
        return "none"
    cc, _ = normalize_country(rec.get("country_code"))
    return f"{prep_normalize(rec.get('institution_name') or '')}|{cc}"


def agreement_city(value: Any) -> str:
    """A reading's campus_or_city as the agreement compares it (reading.agreement, decision
    settle_and_merge (1): "compared as the family rule compares cities"): settle_city_match, the
    settle stage's copy of city_match (F6: the prepare-time forms sent 'New Delhi' against
    'Delhi', 'Calicut' against 'Kozhikode' and 'Duesseldorf' against 'Düsseldorf' to the settle
    reading although the family rule reads each pair as one city)."""
    return settle_city_match(value)


def cities_differ(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Both readings give a city, and the two differ (agreement_city)."""
    ca, cb = (agreement_city(x.get("campus_or_city")) for x in (a, b))
    return bool(ca and cb and ca != cb)


def readings_agree(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """r1 and r2 agree when both say not identifiable, or both say identifiable with the same
    normalized name and the same country and do not give two different cities (cities_differ;
    decision settle_and_merge (1): for a multi-campus or a generic name the city decides the
    link or the key)."""
    if reading_key(a) != reading_key(b):
        return False
    return not (a.get("identifiable") and cities_differ(a, b))


def agreement(r1: Mapping[str, Mapping], r2: Mapping[str, Mapping]) -> dict[str, Any]:
    """Percent agreement of the two readings (no kappa), on the units both answered."""
    both = sorted(set(r1) & set(r2))
    if not both:
        return {"units": 0}
    agree = [readings_agree(r1[u], r2[u]) for u in both]
    ident = [bool(r1[u].get("identifiable")) == bool(r2[u].get("identifiable")) for u in both]
    both_id = [bool(r1[u].get("identifiable")) and bool(r2[u].get("identifiable")) for u in both]
    same_name = [
        prep_normalize(r1[u].get("institution_name"))
        == prep_normalize(r2[u].get("institution_name"))
        for u in both
    ]
    same_key = [reading_key(r1[u]) == reading_key(r2[u]) for u in both]
    n = len(both)
    return {
        "units": n,
        "agree": int(sum(agree)),
        "agree_share": round(sum(agree) / n, 4),
        "same_identifiable": int(sum(ident)),
        "both_not_identifiable": int(
            sum(not r1[u].get("identifiable") and not r2[u].get("identifiable") for u in both)
        ),
        "both_identifiable": int(sum(both_id)),
        "both_identifiable_agree": int(sum(a and b for a, b in zip(agree, both_id, strict=True))),
        "both_identifiable_name_differs": int(
            sum(b and not s for b, s in zip(both_id, same_name, strict=True))
        ),
        "both_identifiable_same_name_country_differs": int(
            sum(b and s and not k for k, b, s in zip(same_key, both_id, same_name, strict=True))
        ),
        "both_identifiable_same_name_and_country_cities_differ": int(
            sum(b and k and not a for a, b, k in zip(agree, both_id, same_key, strict=True))
        ),
        "disagree": n - int(sum(agree)),
    }


def settle_ab_rng(seed: int) -> random.Random:
    return random.Random(f"{int(seed)}/ab")


def settle_batches(
    unit_ids: Iterable[str],
    units: Mapping[str, Mapping[str, Any]],
    r1: Mapping[str, Mapping[str, Any]],
    r2: Mapping[str, Mapping[str, Any]],
    seed: int,
    size: int,
) -> list[dict[str, Any]]:
    """The settle batches: the disagreements in the settle seed's order, cut as the readings'
    (distinct_batches: no two texts of a batch share their start); each item holds the text,
    candidate, site country and both readings as A and B, in an order drawn per unit (a_is: the
    reading shown as A)."""
    rng = settle_ab_rng(seed)
    out = []
    key = lambda u: start_key(units[u]["text"])  # noqa: E731
    for b in distinct_batches(unit_ids, seed, size, "stb", key):
        items = read_items(b["unit_ids"], units)
        for it in items:
            u = it["unit_id"]
            v1, v2 = _answer_view(r1[u]), _answer_view(r2[u])
            swap = rng.random() < 0.5
            it["readings"] = [v2, v1] if swap else [v1, v2]
            it["a_is"] = "r2" if swap else "r1"
        render_settle_message(items)
        out.append({"batch_id": b["batch_id"], "reading": "settle", "seed": seed, "items": items})
    return out


FINAL_COLUMNS = [
    "unit_id",
    "identifiable",
    "institution_name",
    "known_official_name",
    "known_official_name_r2",
    "campus_or_city",
    "country_code",
    "note",
    "source",
    "r1_key",
    "r2_key",
    "settle_key",
    "settle_matches",
    "settle_a_is",
    "flags",
]


def final_answer_row(
    uid: str,
    a: Mapping[str, Any],
    b: Mapping[str, Any],
    s: Mapping[str, Any] | None,
    a_is: str = "",
) -> dict[str, Any]:
    """The final answer of one unit: the agreed answer (r1's, with the rules of SPECIFIED) or
    the settle reading's. Two different known official names of an agreed unit are both kept
    (known_official_name r1's, known_official_name_r2 r2's; flag known_name_disagree), and
    resolve looks both up (OD-1: dropping both lost a correct link in 6 of 188 agreed scratch-test
    units: Grigore T. Popa Iasi, Rouen Normandy, Miguel Hernandez, Complutense, Xiangya and West
    China Hospital). settle_matches compares the name, the country and the city."""
    flags: list[str] = []
    row = {
        "unit_id": uid,
        "r1_key": reading_key(a),
        "r2_key": reading_key(b),
        "settle_key": "",
        "settle_matches": "",
        "settle_a_is": a_is,
        "known_official_name_r2": "",
    }
    if readings_agree(a, b):
        known_a, known_b = (str(x.get("known_official_name") or "") for x in (a, b))
        if prep_normalize(known_a) == prep_normalize(known_b) or not known_b:
            known = known_a
        elif not known_a:
            known = known_b
        else:
            known = known_a
            row["known_official_name_r2"] = known_b
            flags.append("known_name_disagree")
        city_a, city_b = (str(x.get("campus_or_city") or "") for x in (a, b))
        if a.get("identifiable") and cities_differ(a, b):  # not reached: such units are settled
            flags.append("city_disagree")
        row.update(
            identifiable=bool(a.get("identifiable")),
            institution_name=str(a.get("institution_name") or ""),
            known_official_name=known,
            campus_or_city=city_a or city_b,
            country_code=str(a.get("country_code") or ""),
            note=str(a.get("note") or ""),
            source="agree",
        )
    else:
        if s is None:
            raise GuardError(f"{uid}: the readings differ and there is no settle answer.")
        sk = reading_key(s)

        def same(x: Mapping[str, Any]) -> bool:
            return reading_key(x) == sk and not (s.get("identifiable") and cities_differ(x, s))

        row.update(
            identifiable=bool(s.get("identifiable")),
            institution_name=str(s.get("institution_name") or ""),
            known_official_name=str(s.get("known_official_name") or ""),
            campus_or_city=str(s.get("campus_or_city") or ""),
            country_code=str(s.get("country_code") or ""),
            note=str(s.get("note") or ""),
            source="settle",
            settle_key=sk,
            settle_matches="r1" if same(a) else "r2" if same(b) else "neither",
        )
        flags.append("settled")
        if reading_key(a) == reading_key(b):
            flags.append("settled_city")  # r1 and r2 differed only by the city
    if not row["identifiable"]:
        for f in (*INSTITUTION_FIELDS, "known_official_name_r2"):
            row[f] = ""
    row["flags"] = "|".join(sorted(flags))
    return row


def final_answers(
    unit_ids: Iterable[str],
    r1: Mapping[str, Mapping[str, Any]],
    r2: Mapping[str, Mapping[str, Any]],
    settle: Mapping[str, Mapping[str, Any]],
    a_is: Mapping[str, str] | None = None,
) -> pd.DataFrame:
    """One final answer per unit; every unit needs both readings, and a disagreement needs a
    settle answer (and nothing else may have one)."""
    ids = sorted(set(unit_ids))
    for name, ans in (("r1", r1), ("r2", r2)):
        if set(ans) != set(ids):
            raise GuardError(f"{name} answers do not cover exactly the units. Stopping.")
    differ = {u for u in ids if not readings_agree(r1[u], r2[u])}
    if set(settle) != differ:
        raise GuardError("The settle answers do not cover exactly the disagreements. Stopping.")
    a_is = a_is or {}
    rows = [final_answer_row(u, r1[u], r2[u], settle.get(u), a_is.get(u, "")) for u in ids]
    return pd.DataFrame(rows, columns=FINAL_COLUMNS)


# --------------------------------------------------------------------------------------
# Resolve: normalize, key, lookup
# --------------------------------------------------------------------------------------

RESOLVED_COLUMNS = [
    "unit_id",
    "identifiable",
    "institution_name",
    "name_norm",
    "known_official_name",
    "known_official_name_r2",
    "country_code",
    "site_country",
    "reader_city",
    "cities",
    "city",
    "key_city",
    "generic",
    "key_kind",
    "key",
    "key_local_id",
    "ror_id",
    "link_via",
    "found_by",
    "try1_field",
    "try1_status",
    "try1_family_rule",
    "try1_successor_rule",
    "try1_matched",
    "try2_field",
    "try2_status",
    "try2_family_rule",
    "try2_successor_rule",
    "try2_matched",
    "try3_field",
    "try3_status",
    "try3_family_rule",
    "try3_successor_rule",
    "try3_matched",
    # the city-suffix retry's tries (revised_3 round, R3A-4): institution_name and two known
    # names give at most three tries, and the retry at most two more (lookup_answer)
    "try4_field",
    "try4_status",
    "try4_family_rule",
    "try4_successor_rule",
    "try4_matched",
    "try5_field",
    "try5_status",
    "try5_family_rule",
    "try5_successor_rule",
    "try5_matched",
    "link_try",  # the number of the try that linked, 0 without a link
    "flags",
]
TRY_SLOTS = 5
KEY_KINDS = ("plain", "generic", "shared", "unit_key")


def _place_before(text: str, start: int, end: int, region: Sequence[int]) -> str:
    """A segment's words before its first state, province or country mention (all of it
    without one), bracketed text and words without a letter left out ("Austin, TX 78712" gives
    Austin; "NJ (Kundu)" gives nothing)."""
    stop = min([end, *(r for r in region if start <= r < end)])
    part = _BRACKETS.sub(" ", text[start:stop])
    words = [w for w in part.split() if any(c.isalpha() for c in w)]
    return " ".join(words).strip(" ,;:.-–—/()[]")


# Cities the L8 parser reads only as the state or province they share a name with; a segment
# naming one is the city when the next place segment holds a state code or a postal code ("New
# York, NY 10021", "Washington, DC"), never otherwise ("Pullman, Washington, USA").
CITIES_NAMED_AS_REGIONS = frozenset({"new york", "washington", "quebec"})
# Words an "other" segment that names a place does not hold (place_like; RB6): streets and
# buildings, sub-units, and English function words ("York Avenue", "Gustave L. Levy Place",
# "Executive Division", "Architecture and Fine Arts"); and word parts of organizations written
# as one word ("Onze Lieve Vrouwziekenhuis", "Universitätsspital").
NOT_PLACE_WORDS = frozenset(
    """
street road rd avenue ave av place pl plaza boulevard blvd drive lane ln way square sq strasse
str via viale rue calle avenida rua piazza platz weg gasse building bldg floor room suite box
division department dept section office program programme group lab laboratory team
directorate headquarters executive and for of on und et
""".split()
)
NOT_PLACE_PARTS = (
    "universit",
    "hospital",
    "ziekenhuis",
    "spital",
    "klinik",
    "krankenhaus",
    "clinic",
    "institut",
    "college",
    "school",
    "academ",
    "foundation",
    "ministry",
    "laborator",
)
# Words of the generic list that place names hold ("Quezon City", "Orange County").
PLACE_GENERIC_WORDS = frozenset({"city", "town", "county", "district"})


_GLUED_NUMBER = re.compile(r"^([^\W\d_]{3,})\d+$")
# A word with two or more capitals in a row and then a small letter is an organization written
# as an acronym run into a word, not a place: "CIBERehd" (a Spanish research network), and in the
# other segments of the 16,156 units only "UCLouvain", "UBPoint" and "IRBLleida" besides it
# (specified 27 Nov 2026, night, before resolve; R3-F3).
_CAPITALS_THEN_SMALL = re.compile(r"[A-Z]{2,}[a-z]")


def without_numbers(value: Any) -> str:
    """A segment without its postal codes and numbers: a token holding a digit is dropped, a
    word with digits glued to its end keeps the word ("A-6800 Feldkirch" is Feldkirch,
    "Beijing100142" is Beijing)."""
    out = []
    for w in str(value or "").split():
        m = _GLUED_NUMBER.match(w)
        if m:
            out.append(m.group(1))
        elif not any(c.isdigit() for c in w):
            out.append(w)
    return " ".join(out)


def place_like(value: Any, terms: frozenset[str]) -> bool:
    """An "other" segment that reads as a place the L8 parser does not know (RB6: "Mayagüez",
    "Río Piedras", "Shabestar", "Peabody"): one to four words, letters only (no digit), not an
    acronym ("UCL", "IDIBAPS", "H.P") nor a word with two capitals in a row before a small letter
    ("CIBERehd", "UCLouvain"; R3-F3), and no organization-term, generic, street, sub-unit or
    function word ("Mills-Peninsula Health Services", "Buraydah Private Colleges", "Beijing100142"
    are none). A one-word subject of a department's name split at its commas ("Department of
    Agriculture, Nutrition, and Food Systems") still passes: a known limit (R3-F3)."""
    t = " ".join(str(value or "").split())
    words = normalize(t).split()
    if not words or len(t.split()) > 4 or any(c.isdigit() for c in t) or is_acronym(t):
        return False
    if any(is_acronym(w) for w in t.split() if sum(c.isalpha() for c in w) >= 2):
        return False
    if any(_CAPITALS_THEN_SMALL.search(w) for w in t.split()):
        return False
    bad = terms | (GENERIC_WORDS - PLACE_GENERIC_WORDS) | NOT_PLACE_WORDS
    if any(w in bad for w in words):
        return False
    return not any(p in w for w in words for p in NOT_PLACE_PARTS)


def text_places(text: str, vocab: Vocabulary) -> dict[str, Any]:
    """The places of a unit's text that resolve uses (ror_lookup.cities, key), recomputed from
    the unit's text with the candidate's segmentation (rule_candidate, _segments and org_window,
    read-stage code called as it is): the L8 city mentions of the candidate organization's own
    affiliation as written ("cities"; those whose every mention lies inside the organization's
    own segment also in "named"), and the fallback segments after the organization there, as
    written: the first location segment ("location") and the first other segment that reads as
    a place ("other", place_like, campus and branch words dropped: RB6), with words before any
    state, province or country they name (_place_before: "Austin, TX 78712" gives Austin; in
    "University of Texas, Austin, TX" the segment TX is no city, RM11 and F15);
    CITIES_NAMED_AS_REGIONS before a state or postal code are cities ("New York, NY 10021");
    and the first state or province the L8 parser reads after the organization there
    ("region": "National Institute of Technology, Goa, India" gives Goa; RB5)."""
    t = rp.nfc(text)
    cand = rule_candidate(text, vocab)
    segs, ms = _segments(t, vocab)
    s = segs[cand.segment] if 0 <= cand.segment < len(segs) else None
    start, end, stop = org_window(segs, s, t)
    found = [m for m in ms if m.level == "city" and start <= m.start < end]
    cities = list(dict.fromkeys(m.text for m in found))
    places: dict[str, Any] = {
        "cities": cities,
        "named": [],
        "location": "",
        "other": "",
        "region": "",
    }
    if s is None:
        return places
    in_org = defaultdict(list)
    for m in found:
        in_org[city_match(m.text)].append(s.start <= m.start < s.end)
    places["named"] = [c for c in cities if all(in_org[city_match(c)])]
    places["region"] = next(
        (m.text for m in ms if m.level == "subdivision" and s.end <= m.start < end), ""
    )
    later = list(segs[s.index + 1 : stop])

    def inside(x: rp.Segment) -> list[geo.Mention]:
        return [m for m in ms if m.start < x.end and m.end > x.start]

    for i, x in enumerate(later):
        slot = "location" if x.kind == "location" else "other" if x.kind == "other" else ""
        if not slot or places[slot]:
            continue
        ins = inside(x)
        region = [m.start for m in ins if m.level in ("subdivision", "country")]
        rest = _place_before(t, x.start, x.end, region)
        if not rest and city_norm(x.text) in CITIES_NAMED_AS_REGIONS:
            nxt = next((y for y in later[i + 1 :] if y.kind == "location"), None)
            codes = [m for m in (inside(nxt) if nxt is not None else []) if m.start >= nxt.start]
            if any(m.level == "subdivision" or m.kind == "postal" for m in codes):
                rest = " ".join(t[x.start : x.end].split())
        if slot == "other":
            rest = strip_campus(without_numbers(rest))
            if not place_like(rest, vocab.terms):
                continue
        if rest:
            places[slot] = rest
    return places


def _unit_places(unit: Mapping[str, Any]) -> dict[str, Any]:
    """The unit's places: resolve's text_places (column "places", JSON), else the prepare-time
    columns (text_cities, text_city), as the tests give them."""
    raw = unit.get("places")
    if isinstance(raw, str) and raw:
        return json.loads(raw)
    if isinstance(raw, Mapping):
        return dict(raw)
    cities = [c for c in str(unit.get("text_cities") or "").split("|") if c]
    return {
        "cities": cities,
        "location": str(unit.get("text_city") or ""),
        "other": "",
        "region": "",
    }


def strip_campus(value: Any) -> str:
    """A reader's campus_or_city without "campus" or "branch" and the connectors around them
    ("Shabestar Branch" is Shabestar, "Campus Benjamin Franklin" Benjamin Franklin)."""
    words = re.sub(r"(?i)\b(?:campus(?:es)?|branch)\b", " ", str(value or "")).split()
    while words and words[0].casefold() in _PLACE_CONNECTORS:
        words = words[1:]
    while words and words[-1].casefold() in _PLACE_CONNECTORS:
        words = words[:-1]
    return " ".join(words).strip(" ,;:-–—/.")


def _l8_levels(value: str) -> tuple[set[str], bool]:
    """(the levels of the L8 mentions in a short place text, whether they cover all its words)."""
    ms = geo.mentions(value)
    covered = sum(len(m.text.split()) for m in ms)
    return {m.level for m in ms}, bool(ms) and covered >= len(value.split())


def outside_name(
    cities: Sequence[str], name_norm: str, named: Iterable[str] | None = None
) -> list[str]:
    """The unit's text cities less those inside the institution's own name, when another one is
    left (RM3, OD-6: 'Manipal University, Jaipur' is in Jaipur, not Manipal; 'Penn State College
    of Medicine', Hershey, not State College); a city the text also names outside the
    organization's own segment stays ('Universidad de Guayaquil, ..., Guayaquil'): `named`, the
    cities whose every mention lies inside that segment (text_places; None: every city); one per
    city_match form, in text order."""
    padded = f" {name_norm} "
    only_in_org = None if named is None else {city_match(c) for c in named}
    seen: dict[str, str] = {}
    for c in cities:
        m = city_match(c)
        if m and m not in seen:
            seen[m] = c
    inside = {
        m
        for m, c in seen.items()
        if (only_in_org is None or m in only_in_org)
        and (f" {normalize(c)} " in padded or f" {city_norm(c)} " in padded)
    }
    keep = [c for m, c in seen.items() if m not in inside]
    return keep or list(seen.values())


def resolve_unit(
    answer: Mapping[str, Any],
    unit: Mapping[str, Any],
    index: RorIndex,
    terms: frozenset[str],
) -> dict[str, Any]:
    """One unit's final answer normalized, keyed and looked up. `unit` carries the unit's
    places (text_places, as JSON in "places"; else the prepare-time text_cities and text_city),
    its L2 unit_key, the L8 site_country and the unit's flags from prepare.

    The unit's cities (ror_lookup.cities): the reader's campus_or_city (campus and branch words
    dropped), then together with the L8 text cities outside the institution's own name
    (city_tiers). The key (local_resolution.key): name|CC; a generic name, and a name ROR shows
    is shared (RorIndex.name_shared) without a link, name|CC|city with the city in the
    city_match form: the reader's city when the L8 parser reads it as a city or it is one of
    the text cities, else the first text city, else the reader's city unless it is only a state
    or a country, else the first location segment, else the first other segment that reads as
    a place (text_places, place_like; RB6); a generic name with no city keeps name|CC| (flag
    generic_key_without_city), name|CC|region:<state> when the reader's campus_or_city or the
    text names a state or province (flag generic_key_by_region; RB5: NIT Goa and NIT Meghalaya
    were one key), and with no country it is keyed by the unit's own L2 unit_key; a shared name
    with no city keeps name|CC (flag shared_name_key_without_city). `city` is the city as
    written that the key or the registry shows."""
    row: dict[str, Any] = {c: "" for c in RESOLVED_COLUMNS}
    flags = [f for f in str(answer.get("flags") or "").split("|") if f]
    flags += [f for f in str(unit.get("flags") or "").split("|") if f]
    site = str(unit.get("site_country") or "")
    row.update(
        unit_id=str(answer["unit_id"]),
        identifiable=bool(answer.get("identifiable")),
        site_country=site,
        generic=False,
        link_try=0,
    )
    if not row["identifiable"]:
        row["flags"] = "|".join(sorted(set([*flags, "not_identifiable"])))
        return row
    cc, cflags = normalize_country(answer.get("country_code"))
    flags += cflags
    if not cc:
        flags.append("country_missing")
    elif site and cc != site:
        flags.append("country_differs_from_text")
    name = str(answer.get("institution_name") or "").strip()
    norm = normalize(name)
    if not norm:  # nothing left after cleaning: the raw name, casefolded, punctuation to spaces
        norm = " ".join(_NON_ALNUM.sub(" ", name.casefold()).split()) or name.casefold()
        flags.append("name_empty_after_normalization")
    places = _unit_places(unit)
    reader = strip_campus(answer.get("campus_or_city"))
    reader_m = city_match(reader)
    text_c = outside_name(
        [str(c) for c in places.get("cities") or []],
        norm,
        places.get("named") if "named" in places else None,
    )
    first = [reader] if reader_m else []
    link, tries = lookup_answer(index, answer, cc, text_c, terms, first)
    if len(tries) > TRY_SLOTS:
        raise GuardError(
            f"{len(tries)} tries for unit {answer['unit_id']}, not at most {TRY_SLOTS}."
        )
    row["link_try"] = next((i for i, (_, r) in enumerate(tries, 1) if r is link), 0)
    for i, (f, res) in enumerate(tries, 1):
        row.update(
            {
                f"try{i}_field": f,
                f"try{i}_status": res.status,
                f"try{i}_family_rule": res.family_rule,
                f"try{i}_successor_rule": res.successor_rule,
                f"try{i}_matched": res.matched,
            }
        )
    if any(r.prefix_only for _, r in tries):
        flags.append("prefix_records_not_campus")
    if link is not None:
        via = next(f for f, r in tries if r is link)
        flags.append(f"family_{link.family_rule}" if link.family_rule else "")
        flags.append(FOUND_BY_FLAGS.get(link.found_by, ""))
        # a city pick or campus pick inside the city-suffix retry carries its own flag too
        flags.append(FOUND_BY_FLAGS.get(link.rest_found_by, ""))
        if link.system_aside:
            flags.append(SYSTEM_ASIDE_FLAG)
        if link.successor_rule == "followed":
            flags.append("successor_followed")
        if link.successor_rule == "several successors":
            flags.append("inactive_several_successors")
        if via != "institution_name":
            flags.append("link_via_known_name")
        row.update(ror_id=link.ror_id, link_via=via, found_by=link.found_by)
    else:
        if any(r.family_rule in ("no_member_in_city", "several_members_in_city") for _, r in tries):
            flags.append("family_no_link")
        # the name is shared by several ROR records in the country
        shared_status = ("ambiguous", "inactive_ambiguous")
        if "family_no_link" in flags or any(r.status in shared_status for _, r in tries):
            flags.append("name_shared_in_ror")
        if str(answer.get("known_official_name_r2") or "") and any(
            r.linked for f, r in tries if f in KNOWN_FIELDS
        ):
            flags.append("known_name_disagree_no_link")
    gen = is_generic(norm, terms)
    shared = not gen and link is None and bool(cc) and index.name_shared(norm, cc)
    keyed = gen or shared
    text_m = {city_match(c) for c in text_c}
    chain = []
    if reader_m and (reader_m in text_m or _l8_levels(reader) == ({"city"}, True)):
        chain.append(reader)
    chain += text_c[:1]
    if reader_m:
        levels, covered = _l8_levels(reader)
        if not (covered and levels <= {"subdivision", "country"}):
            chain.append(reader)
    chain.append(str(places.get("location") or ""))
    if keyed:  # an other segment only for a keyed name, and only one that reads as a place (RB6)
        chain.append(str(places.get("other") or ""))
    city = next((c for c in chain if city_match(c)), "")
    kc = city_match(city) if keyed else ""
    if gen:
        kind, key = "generic", unit_key(norm, cc, kc, True)
        flags.append("generic_key")
        if not kc:
            flags.append("generic_key_without_city")
            levels, covered = _l8_levels(reader) if reader_m else (set(), False)
            region = reader if covered and levels == {"subdivision"} else ""
            region = city_match(region or str(places.get("region") or ""))
            if not cc and str(unit.get("unit_key") or ""):
                kind, key = "unit_key", str(unit["unit_key"])
                flags.append("key_is_unit_key")
            elif cc and region:
                key = unit_key(norm, cc, f"region:{region}", True)
                flags.append("generic_key_by_region")
    elif shared:
        kind, key = "shared", unit_key(norm, cc, kc, bool(kc))
        flags.append("shared_name_key")
        if not kc:
            flags.append("shared_name_key_without_city")
    else:
        kind, key = "plain", unit_key(norm, cc, "", False)
    tier_cities = city_tiers(first, text_c)
    row.update(
        institution_name=name,
        name_norm=norm,
        known_official_name=str(answer.get("known_official_name") or ""),
        known_official_name_r2=str(answer.get("known_official_name_r2") or ""),
        country_code=cc,
        reader_city=reader,
        cities="|".join(
            dict.fromkeys([*([reader_m] if reader_m else []), *(city_match(c) for c in text_c)])
        )
        if tier_cities
        else "",
        city=city,
        key_city=kc,
        generic=gen,
        key_kind=kind,
        key=key,
        key_local_id=local_id(key),
        flags="|".join(sorted({f for f in flags if f})),
    )
    return row


def resolve(
    final: pd.DataFrame, units: pd.DataFrame, index: RorIndex, terms: frozenset[str]
) -> pd.DataFrame:
    u = units.set_index("unit_id")
    missing = sorted(set(final["unit_id"]) - set(u.index))
    if missing:
        raise GuardError(f"{len(missing)} final answers are not prepared units. Stopping.")
    rows = [
        resolve_unit(a, u.loc[a["unit_id"]].to_dict(), index, terms)
        for a in final.sort_values("unit_id").to_dict("records")
    ]
    out = pd.DataFrame(rows, columns=RESOLVED_COLUMNS)
    out["identifiable"] = out["identifiable"].astype(bool)
    out["generic"] = out["generic"].astype(bool)
    out["link_try"] = out["link_try"].astype(int)
    return out


# --------------------------------------------------------------------------------------
# Local keys: merge candidates, merge readings, groups
# --------------------------------------------------------------------------------------


def _mode(values: Iterable[Any]) -> str:
    vals = [str(v) for v in values if v not in ("", None)]
    if not vals:
        return ""
    counts = Counter(vals)
    best = max(counts.values())
    return sorted(v for v, n in counts.items() if n == best)[0]


def city_mode(values: Iterable[Any]) -> str:
    """The city of a local institution as written (local_resolution.output): of the cities its
    units name (their resolved city, as written), the group that compares equal (city_match)
    with the most units (ties: the smaller form), then that group's spelling most often written
    (ties: the first in character order); empty when no unit has one. The units' city_match
    forms are never a fallback (RB5: NIT Goa and NIT Meghalaya wrote the state 'goa' there)."""
    vals = [str(v) for v in values if v not in ("", None) and city_match(v)]
    if not vals:
        return ""
    groups: dict[str, list[str]] = defaultdict(list)
    for v in vals:
        groups[city_match(v)].append(v)
    best = min(groups, key=lambda k: (-len(groups[k]), k))
    return _mode(groups[best])


LOCAL_ENTRY_COLUMNS = [
    "key",
    "local_id",
    "name",
    "name_norm",
    "country_code",
    "city",
    "key_city",
    "generic",
    "key_kind",
    "n_units",
    "units",
    "examples",
    "unit_cities",
    "flags",
]


def local_entries(
    resolved: pd.DataFrame,
    texts: Mapping[str, str],
    n_pubs: Mapping[str, int],
) -> pd.DataFrame:
    """One entry per local key (identifiable units without a ROR link): the name most often
    written, the country, the city as written (city_mode), the key's city, generic, the key's
    kind, the units, every city its units name (city_match forms) and example texts (masked,
    the units on most publications first). Flags: key_spans_cities (a key without a city whose
    units' first cities differ under city_match: the key may hold several institutions) and
    name_shared_in_ror (ROR holds several records of the name in the country)."""
    d = resolved.loc[resolved["identifiable"] & resolved["ror_id"].eq("")]
    rows = []
    for key, g in d.groupby("key", sort=True):
        units = sorted(g["unit_id"], key=lambda u: (-int(n_pubs.get(u, 0)), u))
        firsts = sorted({str(c).split("|")[0] for c in g["cities"] if c})
        every = sorted({x for c in g["cities"] for x in str(c).split("|") if x})
        generic = bool(g["generic"].iloc[0])
        kind = str(g["key_kind"].iloc[0] or ("generic" if generic else "plain"))
        kc = str(g["key_city"].iloc[0] or "")
        flags = set()
        if kind == "plain" and len(firsts) > 1:
            flags.add("key_spans_cities")
        if g["flags"].str.contains("name_shared_in_ror").any():
            flags.add("name_shared_in_ror")
        rows.append(
            {
                "key": key,
                "local_id": local_id(key),
                "name": _mode(g["institution_name"]),
                "name_norm": str(g["name_norm"].iloc[0]),
                "country_code": str(g["country_code"].iloc[0]),
                "city": city_mode(g["city"]),
                "key_city": kc,
                "generic": generic,
                "key_kind": kind,
                "n_units": len(units),
                "units": units,
                "examples": [texts[u] for u in units[:MERGE_EXAMPLES] if u in texts],
                "unit_cities": "|".join(every),
                "flags": "|".join(sorted(flags)),
            }
        )
    return pd.DataFrame(rows, columns=LOCAL_ENTRY_COLUMNS)


def pair_tests(a: str, b: str) -> list[str]:
    """The near-duplicate tests two normalized names pass: token-set Jaccard at least 0.8; one
    token set a subset of the other with at least two tokens; equal without spaces."""
    ta, tb = set(a.split()), set(b.split())
    out = []
    if ta and tb and len(ta & tb) / len(ta | tb) >= 0.8:
        out.append("jaccard>=0.8")
    if (ta <= tb and len(ta) >= 2) or (tb <= ta and len(tb) >= 2):
        out.append("subset")
    if a.replace(" ", "") == b.replace(" ", ""):
        out.append("equal_without_spaces")
    return out


# A safety bound on the groups of keys joined by candidate pairs (local_ids.merge_check, specified
# 27 Nov 2026, evening, before resolve): decision settle_and_merge (2) reads every pair inside a
# group, so a group of more than this many keys stops resolve before any merge batch is written,
# for Uday's decision (its 1,225 pairs or more are about 25 batches a merge reading); it never
# reads a group in part (F5). On the proxy (rule candidates as answers; development counts, not
# results) the largest group held 24 keys (276 pairs), so 50 does not bind there.
MERGE_COMPONENT_CAP = 50


def _key_city(row: Mapping[str, Any]) -> str:
    """The city a key carries (a generic or shared key: its key_city; the tests' entries: the
    city of a generic entry)."""
    kc = str(row.get("key_city") or "")
    if kc:
        return kc
    return city_match(row.get("city")) if bool(row.get("generic")) else ""


def _key_cities(row: Mapping[str, Any]) -> frozenset[str]:
    """The cities of a key's units: its own city when it carries one, else every city its units
    name (and its written city)."""
    kc = _key_city(row)
    if kc:
        return frozenset({kc})
    c = {x for x in str(row.get("unit_cities") or "").split("|") if x}
    c.add(city_match(row.get("city")))
    return frozenset(c - {""})


def merge_candidates(entries: pd.DataFrame) -> list[dict[str, Any]]:
    """The pairs of local keys the merge readings read (local_ids.merge_check).

    Candidate pairs: keys in one country with near-duplicate names (pair_tests). Keys without a
    country are not paired. Two keys of one name that carry their cities (generic or shared
    names) are not paired: they differ only by the city, and by the key rule such a name names
    an institution only with its city ("university hospital" in Essen and in Bonn are two). A
    generic key with a city pairs only with keys of its city (RM12: "medical center|US|
    birmingham" was in 98 pairs, a hub joining unrelated keys); a generic key without a city
    pairs with none. Then every pair inside a group of keys joined by candidate pairs (a
    connected component) is read too (tests "component"), so a group merges only as a clique
    (decision settle_and_merge (2)); a group of more than MERGE_COMPONENT_CAP keys stops the
    step (GuardError) instead of being read in part. Pair IDs follow (country, key a, key b)
    order, key a < key b; each pair carries its component's number and size."""
    e = entries.loc[entries["country_code"].ne("")].reset_index(drop=True)
    names = list(e["name_norm"])
    toks = [frozenset(n.split()) for n in names]
    freq = Counter(w for ts in toks for w in ts)
    inv: dict[tuple[str, str], list[int]] = defaultdict(list)
    nospace: dict[tuple[str, str], list[int]] = defaultdict(list)
    ccs = list(e["country_code"])
    recs = e.to_dict("records")
    kcity = [_key_city(r) for r in recs]
    kcities = [_key_cities(r) for r in recs]
    generic = [bool(r["generic"]) for r in recs]
    keys = list(e["key"])
    for i, (ts, cc, nm) in enumerate(zip(toks, ccs, names, strict=True)):
        for w in ts:
            inv[(cc, w)].append(i)
        nospace[(cc, nm.replace(" ", ""))].append(i)

    def allowed(a: int, b: int) -> bool:
        if kcity[a] and kcity[b] and names[a] == names[b]:
            return False  # one name, two cities
        if generic[a] and generic[b] and names[a] == names[b]:
            return False  # one generic name: with and without a city
        for x, y in ((a, b), (b, a)):
            if generic[x] and (not kcity[x] or kcity[x] not in kcities[y]):
                return False
        return True

    found: dict[tuple[int, int], list[str]] = {}
    for i, (ts, cc, nm) in enumerate(zip(toks, ccs, names, strict=True)):
        order = sorted(ts, key=lambda w: (freq[w], w))
        # prefix filter: a Jaccard of 0.8 needs one of the first p tokens; a subset needs the
        # rarest token of the smaller set (always in its first p)
        p = max(len(order) - math.ceil(0.8 * len(order)) + 1, 1)
        cand: set[int] = set(nospace[(cc, nm.replace(" ", ""))])
        for w in order[:p]:
            cand.update(inv[(cc, w)])
        for j in cand:
            if j == i:
                continue
            a, b = (i, j) if keys[i] < keys[j] else (j, i)
            if (a, b) in found:
                continue
            tests = pair_tests(names[a], names[b])
            if not tests or not allowed(a, b):
                continue
            found[(a, b)] = tests
    uf = _UnionFind([str(i) for i in range(len(keys))])
    for a, b in found:
        uf.union(str(a), str(b))
    members = [sorted(int(x) for x in g) for g in uf.groups() if len(g) > 1]
    members.sort(key=lambda g: (ccs[g[0]], min(keys[i] for i in g)))
    large = [g for g in members if len(g) > MERGE_COMPONENT_CAP]
    if large:
        g = max(large, key=len)
        raise GuardError(
            f"{len(large)} groups of keys joined by candidate pairs hold more than "
            f"{MERGE_COMPONENT_CAP} keys (the largest {len(g)} keys, {len(g) * (len(g) - 1) // 2} "
            f"pairs: {sorted(keys[i] for i in g)[:3]} ...). The decided merge check reads every "
            "pair inside a group; ask Uday before reading them. Stopping."
        )
    comp_of: dict[int, tuple[int, int]] = {}
    for c, g in enumerate(members, 1):
        for i in g:
            comp_of[i] = (c, len(g))
        for x in range(len(g)):
            for y in range(x + 1, len(g)):
                a, b = sorted((g[x], g[y]), key=lambda k: keys[k])
                found.setdefault((a, b), ["component"])
    out = []
    for n, (a, b) in enumerate(sorted(found, key=lambda k: (ccs[k[0]], keys[k[0]], keys[k[1]])), 1):
        out.append(
            {
                "pair_id": f"p{n:05d}",
                "country_code": ccs[a],
                "key_a": keys[a],
                "key_b": keys[b],
                "tests": "|".join(found[(a, b)]),
                "component": comp_of[a][0],
                "component_size": comp_of[a][1],
            }
        )
    return out


PAIR_COLUMNS = ["pair_id", "country_code", "key_a", "key_b", "tests", "component", "component_size"]
COMPONENT_COLUMNS = [
    "component",
    "country_code",
    "size",
    "keys",
    "candidate_pairs",
    "pairs",
    "every_pair_read",
]


def merge_components(pairs: list[dict[str, Any]]) -> pd.DataFrame:
    """Every group of keys the candidate pairs join (merge_candidates' components): its size,
    its keys (a JSON list), its candidate pairs, the pairs read, and whether every pair of its
    keys is read (a check: merge_candidates reads every pair of a group or stops)."""
    by: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for p in pairs:
        by[int(p["component"])].append(p)
    rows = []
    for c in sorted(by):
        ps = by[c]
        ks = sorted({k for p in ps for k in (p["key_a"], p["key_b"])})
        n = len(ks)
        rows.append(
            {
                "component": c,
                "country_code": ps[0]["country_code"],
                "size": n,
                "keys": json.dumps(ks, ensure_ascii=False),
                "candidate_pairs": sum(p["tests"] != "component" for p in ps),
                "pairs": len(ps),
                "every_pair_read": len(ps) == n * (n - 1) // 2,
            }
        )
    return pd.DataFrame(rows, columns=COMPONENT_COLUMNS)


def merge_batches(
    pairs: list[dict[str, Any]],
    entries: pd.DataFrame,
    reading: str,
    seed: int,
    size: int = MERGE_BATCH_SIZE,
) -> list[dict[str, Any]]:
    """The batches of one merge reading: the pairs in its seed's order, cut so that no two pairs
    of a batch share both name starts (distinct_batches); each item shows the country and both
    keys' names, cities, unit counts and example texts. Written by resolve and pinned with it
    (resolve stage): every item's text passes the e-mail guard here, and the message is rendered
    by the merge stage's render_merge_message when the reading runs."""
    by_key = entries.set_index("key")
    by_pair = {p["pair_id"]: p for p in pairs}

    def side(key: str) -> dict[str, Any]:
        r = by_key.loc[key]
        return {
            "key": key,
            "name": r["name"],
            "city": r["city"],
            "n_units": int(r["n_units"]),
            "examples": list(r["examples"]),
        }

    out = []
    pair_key = lambda pid: (  # noqa: E731
        start_key(by_key.at[by_pair[pid]["key_a"], "name"]),
        start_key(by_key.at[by_pair[pid]["key_b"], "name"]),
    )
    for b in distinct_batches(by_pair, seed, size, f"{reading}b", pair_key):
        items = []
        for k, pid in enumerate(b["unit_ids"], 1):
            p = by_pair[pid]
            items.append(
                {
                    "id": str(k),
                    "pair_id": pid,
                    "country_code": p["country_code"],
                    "a": side(p["key_a"]),
                    "b": side(p["key_b"]),
                }
            )
        _guard(json.dumps(items, ensure_ascii=False))
        out.append({"batch_id": b["batch_id"], "reading": reading, "seed": seed, "items": items})
    return out


class _UnionFind:
    def __init__(self, items: Iterable[str]) -> None:
        self.parent = {x: x for x in items}

    def find(self, x: str) -> str:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)

    def groups(self) -> list[list[str]]:
        out: dict[str, list[str]] = defaultdict(list)
        for x in sorted(self.parent):
            out[self.find(x)].append(x)
        return list(out.values())


def group_key(members: Iterable[str], n_units: Mapping[str, int]) -> str:
    """The member key whose ID a merged group takes: the most units, ties the smaller key."""
    return min(members, key=lambda k: (-int(n_units[k]), k))


MERGE_DECISION_COLUMNS = [
    "pair_id",
    "country_code",
    "key_a",
    "key_b",
    "tests",
    "merge1_same",
    "merge1_reason",
    "merge2_same",
    "merge2_reason",
    "both_same",
    "merged",
    "group_conflict",
]
MERGE_COLUMNS = [
    "local_id",
    "group_key",
    "member_key",
    "member_local_id",
    "pair_ids",
    "merge1_reasons",
    "merge2_reasons",
]
CONFLICT_COLUMNS = ["component", "keys", "both_same_pairs", "pairs_not_both_same", "pairs_not_read"]


def merge_groups(
    keys: Iterable[str],
    n_units: Mapping[str, int],
    pairs: list[dict[str, Any]],
    m1: Mapping[str, Mapping[str, Any]],
    m2: Mapping[str, Mapping[str, Any]],
) -> tuple[dict[str, str], pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Merge the keys both merge readings call the same institution.

    A pair is merged only when both readings say same (local_ids.merge_check), so merges do
    not chain: the keys joined by both-same pairs form a group only when every two of its keys
    were read as a pair and both readings said same (a clique). A component that is not one
    ("university of illinois" both-same with the Chicago key and with the Urbana key, which
    were never paired; a-b and b-c same, a-c not) is not merged: each key keeps its own ID and
    the component is listed for review (merge_conflicts; its keys a JSON list, since a key holds
    "|"). merge_candidates sends every pair inside a group joined by candidate pairs, so no
    pair of a both-same component is unread. Returns (key -> final local ID, the merges: one
    row per merged member with both readings' reasons, the pair decisions, the conflicts)."""
    keys = sorted(set(keys))
    missing = [p["pair_id"] for p in pairs if p["pair_id"] not in m1 or p["pair_id"] not in m2]
    if missing:
        raise GuardError(f"{len(missing)} pairs lack a merge answer (first: {missing[:3]}).")
    uf = _UnionFind(keys)
    both_of: dict[frozenset[str], bool] = {}
    pid_of: dict[frozenset[str], str] = {}
    rows = []
    for p in pairs:
        a1, a2 = m1[p["pair_id"]], m2[p["pair_id"]]
        both = bool(a1["same"]) and bool(a2["same"])
        pk = frozenset((p["key_a"], p["key_b"]))
        both_of[pk] = both
        pid_of[pk] = p["pair_id"]
        if both:
            uf.union(p["key_a"], p["key_b"])
        rows.append(
            {
                **{c: p[c] for c in ("pair_id", "country_code", "key_a", "key_b", "tests")},
                "merge1_same": bool(a1["same"]),
                "merge1_reason": a1["reason"],
                "merge2_same": bool(a2["same"]),
                "merge2_reason": a2["reason"],
                "both_same": both,
            }
        )
    key_map: dict[str, str] = {}
    merged_keys: set[str] = set()
    conflict_keys: set[str] = set()
    merges, conflicts = [], []
    for members in uf.groups():
        if len(members) == 1:
            key_map[members[0]] = local_id(members[0])
            continue
        two = [frozenset((x, y)) for i, x in enumerate(members) for y in members[i + 1 :]]
        if all(both_of.get(pk) for pk in two):
            head = group_key(members, n_units)
            gid = local_id(head)
            merged_keys.update(members)
            for m in members:
                key_map[m] = gid
                if m == head:
                    continue
                why = [r for r in rows if r["both_same"] and m in (r["key_a"], r["key_b"])]
                merges.append(
                    {
                        "local_id": gid,
                        "group_key": head,
                        "member_key": m,
                        "member_local_id": local_id(m),
                        "pair_ids": "|".join(r["pair_id"] for r in why),
                        "merge1_reasons": " || ".join(r["merge1_reason"] for r in why),
                        "merge2_reasons": " || ".join(r["merge2_reason"] for r in why),
                    }
                )
            continue
        conflict_keys.update(members)
        for m in members:
            key_map[m] = local_id(m)
        conflicts.append(
            {
                "component": len(conflicts) + 1,
                "keys": json.dumps(members, ensure_ascii=False),  # keys hold "|" (RM9)
                "both_same_pairs": "|".join(sorted(pid_of[pk] for pk in two if both_of.get(pk))),
                "pairs_not_both_same": "|".join(
                    sorted(pid_of[pk] for pk in two if pk in both_of and not both_of[pk])
                ),
                "pairs_not_read": int(sum(pk not in both_of for pk in two)),
            }
        )
    for r in rows:
        r["merged"] = r["both_same"] and r["key_a"] in merged_keys
        r["group_conflict"] = r["key_a"] in conflict_keys
    decisions = pd.DataFrame(rows, columns=MERGE_DECISION_COLUMNS)
    return (
        key_map,
        pd.DataFrame(merges, columns=MERGE_COLUMNS),
        decisions,
        pd.DataFrame(conflicts, columns=CONFLICT_COLUMNS),
    )


# --------------------------------------------------------------------------------------
# Assemble
# --------------------------------------------------------------------------------------


def _first_round_flags(r: Mapping[str, Any]) -> list[str]:
    f = []
    s = str(r.get("successor_rule") or "")
    t = str(r.get("top_parent_rule") or "")
    for rule, flag in wl.SUCCESSOR_FLAGS.items():
        if s.startswith(rule):
            f.append(flag)
    for rule, flag in wl.PARENT_FLAGS.items():
        if t.startswith(rule):
            f.append(flag)
    if str(r.get("problem") or ""):
        f.append("request_problem")
    return f


def assemble(
    first: pd.DataFrame,
    resolved: pd.DataFrame,
    key_map: Mapping[str, str],
    unit_keys: Mapping[str, str],
    dump: Mapping[str, Mapping[str, Any]],
    n_pubs_of: Callable[[Iterable[str]], int],
    key_flags: Mapping[str, str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """unit_institution_all (one row per unit of the first-round table) and the local registry.

    Matched first-round rows keep their ROR ID (route direct_id for a ROR ID in the text, else
    first_round) and the first round's top parent. Every other unit must have exactly one
    resolved row: offline_ror (the dump record, its top parent by ror.top_parent), local (the
    final local ID of its key, the registry's fields) or not_identifiable (the L2 unit_key,
    r5). A resolved row for a matched unit, or a unit with none, stops the step. key_flags
    (key -> "|"-joined flags: merge_conflict, key_spans_cities, name_shared_in_ror) go to the
    registry row of the key's local ID and to its units."""
    key_flags = key_flags or {}
    if first["unit_id"].duplicated().any() or resolved["unit_id"].duplicated().any():
        raise GuardError("A table holds a unit twice. Stopping.")
    f = first.set_index("unit_id")
    rs = resolved.set_index("unit_id")
    matched = set(f.index[f["status"].eq("matched")])
    left = set(f.index) - matched
    if set(rs.index) & matched:
        raise GuardError(
            f"{len(set(rs.index) & matched)} resolved units were matched in the "
            "first round. Stopping."
        )
    if set(rs.index) - set(f.index):
        raise GuardError("Resolved units that are not in the first-round table. Stopping.")
    if left - set(rs.index):
        raise GuardError(
            f"{len(left - set(rs.index))} units have no first-round match and no "
            "resolved row. Stopping."
        )
    local = rs.loc[rs["identifiable"] & rs["ror_id"].eq("")]
    unmapped = sorted(set(local["key"]) - set(key_map))
    if unmapped:
        raise GuardError(f"{len(unmapped)} local keys have no local ID. Stopping.")
    # the registry: one row per final local ID
    local = local.assign(final_id=local["key"].map(key_map))
    reg_rows = []
    for gid, g in local.groupby("final_id", sort=True):
        keys = sorted(set(g["key"]))
        head = group_key(keys, g.groupby("key").size().to_dict())
        if local_id(head) != gid:
            raise GuardError(f"{gid}: the group's ID is not its head key's. Stopping.")
        units = sorted(g.index)
        gflags = sorted({f for k in keys for f in str(key_flags.get(k, "")).split("|") if f})
        reg_rows.append(
            {
                "local_id": gid,
                "institution_name": _mode(g["institution_name"]),
                "country_code": _mode(g["country_code"]),
                "city": city_mode(g["city"]),
                "institution_type": "",
                "parent_name": "",
                "parent_ror_id": "",
                "website": "",
                "evidence_urls": "",
                "n_units": len(units),
                "n_pubs": int(n_pubs_of(units)),
                "merged_from": "|".join(sorted(local_id(k) for k in keys if k != head)),
                "local_key": head,
                "generic": bool(g.loc[g["key"].eq(head), "generic"].iloc[0]),
                "merged_keys": json.dumps([k for k in keys if k != head], ensure_ascii=False),
                "flags": "|".join(gflags),
            }
        )
    registry = pd.DataFrame(reg_rows, columns=REGISTRY_COLUMNS)
    reg = registry.set_index("local_id")
    # an offline link to a record the first round also matched takes the first round's fields,
    # so one ROR ID carries one name, country and city in the table
    first_fields = {
        ror.short_id(r["ror_id"]): (
            str(r["ror_name"] or ""),
            str(r["country_code"] or ""),
            str(r["city"] or ""),
        )
        for r in f.loc[sorted(matched), ["ror_id", "ror_name", "country_code", "city"]].to_dict(
            "records"
        )
    }
    f_rows = f.to_dict("index")
    rs_rows = rs.to_dict("index")
    rows = []
    for uid in sorted(f_rows):
        if uid in matched:
            r = f_rows[uid]
            rid = ror.short_id(r.get("ror_id"))
            if not rid:
                raise GuardError(f"{uid}: a matched row without a ROR ID. Stopping.")
            rows.append(
                {
                    "unit_id": uid,
                    "institution_id": rid,
                    "id_kind": "ror",
                    "institution_name": str(r.get("ror_name") or ""),
                    "country_code": str(r.get("country_code") or ""),
                    "city": str(r.get("city") or ""),
                    "route": "direct_id" if r.get("source") == "direct_ror_id" else "first_round",
                    "top_parent_id": ror.short_id(r.get("top_parent_id")) or rid,
                    "flags": "|".join(sorted(set(_first_round_flags(r)))),
                }
            )
            continue
        x = rs_rows[uid]
        flags = {s for s in str(x.get("flags") or "").split("|") if s}
        if not x["identifiable"]:
            rows.append(
                {
                    "unit_id": uid,
                    "institution_id": None,
                    "id_kind": "none",
                    "institution_name": str(unit_keys.get(uid, "")),
                    "country_code": "",
                    "city": "",
                    "route": "not_identifiable",
                    "top_parent_id": None,
                    "flags": "|".join(sorted(flags | {"not_identifiable"})),
                }
            )
        elif x["ror_id"]:
            rid = str(x["ror_id"])
            if rid not in dump:
                raise GuardError(f"{uid}: offline link {rid} is not in the dump. Stopping.")
            view = wl.record_view(rid, dump)
            name, cc, city = first_fields.get(
                rid, (view["institution_name"], view["country_code"], view["city"])
            )
            top, trule = ror.top_parent(rid, dump)
            if trule in wl.PARENT_FLAGS:
                flags.add(wl.PARENT_FLAGS[trule])
            rows.append(
                {
                    "unit_id": uid,
                    "institution_id": rid,
                    "id_kind": "ror",
                    "institution_name": name,
                    "country_code": cc,
                    "city": city,
                    "route": "offline_ror",
                    "top_parent_id": top,
                    "flags": "|".join(sorted(flags)),
                }
            )
        else:
            gid = key_map[x["key"]]
            g = reg.loc[gid]
            if gid != x["key_local_id"]:
                flags.add("local_id_merged")
            flags.update(f for f in str(key_flags.get(x["key"], "")).split("|") if f)
            rows.append(
                {
                    "unit_id": uid,
                    "institution_id": gid,
                    "id_kind": "local",
                    "institution_name": g["institution_name"],
                    "country_code": g["country_code"],
                    "city": g["city"],
                    "route": "local",
                    "top_parent_id": gid,
                    "flags": "|".join(sorted(flags)),
                }
            )
    out = pd.DataFrame(rows, columns=UNIT_INSTITUTION_COLUMNS)
    if len(out) != len(f) or out["unit_id"].duplicated().any():
        raise GuardError("The assembled table does not hold every unit exactly once. Stopping.")
    if not set(out["route"]) <= set(ROUTES) or not set(out["id_kind"]) <= set(ID_KINDS):
        raise GuardError("An unknown route or id_kind. Stopping.")
    bad = wl.inconsistent_ids(out, ("institution_name", "country_code", "city"))
    if bad:
        raise GuardError(f"{len(bad)} institution IDs carry different fields: {sorted(bad)[:3]}")
    return out, registry


# --------------------------------------------------------------------------------------
# Report counts of the known limits (local_resolution.validation.limitations)
# --------------------------------------------------------------------------------------


def link_flag_counts(flags: Iterable[Any]) -> dict[str, int]:
    """How many units carry each flag of LINK_FLAGS (the resolve counts and the report), from
    the units' "|"-joined flags (revised_3 review, R3A-1: the counts' values had no test)."""
    seen = Counter(f for x in flags for f in str(x or "").split("|") if f)
    return {f: int(seen.get(f, 0)) for f in LINK_FLAGS}


def _flagged(resolved: pd.DataFrame, flag: str) -> pd.Series:
    return resolved["flags"].fillna("").map(lambda x: flag in str(x).split("|"))


def family_no_link_without_city(resolved: pd.DataFrame) -> int:
    """OD-8's count: identifiable units whose multi-campus name gave no link (flag
    family_no_link) and that have no city at all (no reader's city, no text city)."""
    r = resolved.loc[resolved["identifiable"].astype(bool)]
    none = r["reader_city"].fillna("").eq("") & r["cities"].fillna("").eq("")
    return int((_flagged(r, "family_no_link") & none).sum())


CROSS_ROUTE_COLUMNS = ["record", "members", "local_units", "first_round_units"]


def cross_route_family(resolved: pd.DataFrame, table: pd.DataFrame) -> pd.DataFrame:
    """RB9's count: the records the local route passed over for one of their campuses (the
    tried name matched record X exactly, and the family rule took X's campus in the unit's
    city: member_in_city) that the first round gave to other units ('University of Colorado',
    Aurora: the first round matched 30 such texts to the University of Colorado System, the
    local route takes CU Anschutz), so one name can be two nodes across the routes. One row per
    record X: its campuses taken, the local-route units, X's first-round units."""
    r = resolved.loc[resolved["identifiable"].astype(bool) & resolved["ror_id"].ne("")]
    rows: dict[str, dict[str, Any]] = {}
    for x in r.to_dict("records"):
        if x.get("found_by") != "exact":
            continue
        i = next(
            (k for k in (1, 2, 3) if x.get(f"try{k}_field") == x.get("link_via")),
            None,
        )
        if i is None or x.get(f"try{i}_family_rule") != "member_in_city":
            continue
        rec = str(x.get(f"try{i}_matched") or "")
        if not rec or "|" in rec or rec == x["ror_id"]:
            continue
        row = rows.setdefault(rec, {"record": rec, "members": set(), "local_units": 0})
        row["members"].add(str(x["ror_id"]))
        row["local_units"] += 1
    first = table.loc[table["route"].isin(("first_round", "direct_id"))]
    n_first = first["institution_id"].value_counts().to_dict()
    out = [
        {
            **v,
            "members": "|".join(sorted(v["members"])),
            "first_round_units": int(n_first.get(k, 0)),
        }
        for k, v in sorted(rows.items())
    ]
    df = pd.DataFrame(out, columns=CROSS_ROUTE_COLUMNS)
    return df.loc[df["first_round_units"].gt(0)].reset_index(drop=True)


# --------------------------------------------------------------------------------------
# Validation draw (blind)
# --------------------------------------------------------------------------------------

VALIDATION_STRATA = ("first_round", "offline_ror", "local")
BLIND_COLUMNS = [
    "item",
    "unit_text",
    "institution_name",
    "country_code",
    "city",
    "types",
    "parent_names",
]


def validation_draw(
    assembled: pd.DataFrame,
    exclude: Iterable[str],
    strata: Mapping[str, int],
    seed: int,
    human_n: int,
    human_seed: int,
    split: Mapping[str, int] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The validation draw: per stratum (route) the given number of units, in unit_id order,
    drawn with default_rng(seed), the test units left out; the items shuffled with the same
    generator. The human check: human_n of them, split as the settings' validation.human_split
    (`split`; without it, as human_split), drawn per stratum with default_rng(human_seed), then
    shuffled. Strata other than VALIDATION_STRATA, or a split that does not fit them, stop the
    draw (F11: a renamed stratum that still summed to 300 gave a 200-item draw). Returns (the
    drawn rows with item and route, the human rows)."""
    ex = set(exclude)
    if set(strata) != set(VALIDATION_STRATA):
        raise GuardError(f"validation strata {sorted(strata)}, expected {list(VALIDATION_STRATA)}.")
    order = list(VALIDATION_STRATA)
    rng = np.random.default_rng(int(seed))
    picked = []
    for s in order:
        pool = assembled.loc[assembled["route"].eq(s) & ~assembled["unit_id"].isin(ex)]
        pool = pool.sort_values("unit_id").reset_index(drop=True)
        n = int(strata[s])
        if n > len(pool):
            raise GuardError(f"Cannot draw {n} {s} units from {len(pool)}.")
        picked.append(pool.iloc[sorted(rng.choice(len(pool), size=n, replace=False))])
    drawn = pd.concat(picked, ignore_index=True)
    drawn = drawn.iloc[rng.permutation(len(drawn))].reset_index(drop=True)
    drawn.insert(0, "item", [f"v{i:03d}" for i in range(1, len(drawn) + 1)])
    split = {k: int(v) for k, v in (split or human_split(human_n, order)).items()}
    if set(split) != set(order) or sum(split.values()) != int(human_n):
        raise GuardError(f"validation.human_split {split} does not split {human_n} over {order}.")
    hrng = np.random.default_rng(int(human_seed))
    hp = []
    for s in order:
        pool = drawn.loc[drawn["route"].eq(s)].sort_values("unit_id").reset_index(drop=True)
        hp.append(pool.iloc[sorted(hrng.choice(len(pool), size=split[s], replace=False))])
    human = pd.concat(hp, ignore_index=True)
    human = human.iloc[hrng.permutation(len(human))].reset_index(drop=True)
    human.insert(1, "human_item", [f"h{i:02d}" for i in range(1, len(human) + 1)])
    return drawn, human


# The type a blind local item shows, read from its name (ROR's type words), so that local
# items show the same fields as ROR items; the first rule that matches wins.
TYPE_RULES = (
    (
        "healthcare",
        r"hospital|h[oô]pital|ospedale|klinik|clinic|infirmary|medical cent(?:er|re)"
        r"|health (?:cent(?:er|re)|service|system|care)|polyclinic|sanatorium|dispensary",
    ),
    ("education", r"universit|college|school|faculty|facult|academy|polytechnic"),
    ("company", r"\b(?:inc|ltd|llc|gmbh|ag|plc|corp|corporation|company|limited|pvt|s\.?a)\b"),
    ("government", r"ministry|government|department of health|agency|bureau|commission|council"),
    ("nonprofit", r"foundation|association|society|trust|charity"),
    ("facility", r"institute|institut|cent(?:er|re)|laborator|observatory"),
)
_TYPE_RULES = [(t, re.compile(p, re.I)) for t, p in TYPE_RULES]


def name_type(name: Any) -> str:
    """The ROR type word a local institution's name suggests (TYPE_RULES), or "" for none."""
    text = str(name or "")
    return next((t for t, p in _TYPE_RULES if p.search(text)), "")


def blind_items(
    drawn: pd.DataFrame,
    texts: Mapping[str, str],
    dump: Mapping[str, Mapping[str, Any]],
    first: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """What the blind reader sees: the unit text and the assigned institution's name, country,
    city, types and parent names; never the route, the method or the ID. Every item fills the
    same fields: a ROR item its record's types and parent names, a local item the type its name
    suggests (name_type) and no parent (a local institution has none recorded)."""
    f = first.set_index("unit_id") if first is not None else None
    rows = []
    for r in drawn.to_dict("records"):
        types = parents = ""
        iid = r.get("institution_id")
        if r["id_kind"] == "ror" and iid in dump:
            view = wl.record_view(iid, dump)
            types, parents = view["types"], view["parent_name"]
        elif r["id_kind"] == "ror" and f is not None and r["unit_id"] in f.index:
            types = str(f.at[r["unit_id"], "types"] or "")
        elif r["id_kind"] == "local":
            types = name_type(r["institution_name"])
        rows.append(
            {
                "item": r["item"],
                "unit_text": texts[r["unit_id"]],
                "institution_name": r["institution_name"],
                "country_code": r["country_code"],
                "city": r["city"],
                "types": types,
                "parent_names": parents,
            }
        )
    return pd.DataFrame(rows, columns=BLIND_COLUMNS)
