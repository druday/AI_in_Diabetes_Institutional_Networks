"""Plan step L3, after the second ROR pass: the AI web search for the units ROR left unmatched,
the local registry of institutions ROR does not hold, and the assembly of every unit's institution.

Settings: config/institutions_l3b_v2_1.yaml (blocks amends, web_search, local_registry), decided
by Uday on 27 Nov 2026; the level rules r1-r4 are those of config/institutions_v2_1.yaml.

- Two independent Opus searchers per unit (passes s1 and s2: their own seeds, batches and
  sessions; a batch of one pass holds unit texts only, never the other pass's output), then an
  Opus adjudicator for every unit, who sees the text and both answers with their evidence, as A
  and B in a seeded random order per unit (as the labeling's adjudication), mapped back to s1 and
  s2 in the answers table.
- Each batch is one headless `claude -p` call, as the labeling: the command builder, sign-in
  check, environment, output parser and model check of `labeling_v2` are imported, and the retry,
  pause and infra-wait rules are the labeling's. The only tools are WebSearch and WebFetch (the
  CLI's own web tools, not a Google search), made available with --tools and pre-approved with
  --allowedTools (dontAsk mode denies the rest).
- `validate_answers` checks every output against the answer fields; a batch that fails is re-run
  once. Every call's input, command and raw output are archived; the log records the models
  used, the duration, the usage and the notional cost of each call, and each run's wall time.
- `check_answer` checks each ROR ID against the archived v2.16 dump: an ID not in the dump is not
  accepted (the unit is treated as not in ROR, flag ror_id_not_in_dump); an inactive record
  follows rule r4.
- An institution not in ROR takes a local ID, LOC-<10 hex> from sha256 of its merge key
  (normalized name + country). Website hosts merge entries only when the host is the entries'
  own (not a shared portal, a government or health-system host, or a ROR record's host), every
  website is that host's homepage and the cities agree; other entries on one host, and
  near-duplicate names, are listed as pairs for an Opus merge check (r2: two hospitals are two
  institutions, related organizations are never merged). A merged group takes the ID of its
  member with the smallest merge key, so an ID changes only when a member with a smaller key
  joins. Every unit of one local ID carries that ID's registry fields.
- `assemble` gives each unit one institution, by precedence direct_id > first_round >
  second_pass > web_search; a unit with none keeps its normalized name (rule r5). Every unit the
  ROR passes left must have a web answer or be listed as not searched.

The pure functions are tested in tests/test_websearch_l3.py with a fake runner; nothing here
touches the network except `subprocess_runner`, which starts the CLI.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import random
import re
import threading
import time
import unicodedata
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import numpy as np
import pandas as pd

from ai_diabetology import ror
from ai_diabetology.labeling_v2 import (
    INFRA_PATTERNS,
    USAGE_LIMIT,
    Runner,
    batch_items,
    build_command,
    make_batches,
    model_matches,
    now,
    parse_cli_output,
    sha256_text,
    stage_status,
    subprocess_runner,
)

ROOT = Path(__file__).resolve().parents[2]

ROLES = ("s1", "s2", "adjudicate")
PASSES = ("s1", "s2")
ROLE_KIND = {"s1": "searcher", "s2": "searcher", "adjudicate": "adjudicator"}
ROR_TYPES = (
    "archive",
    "company",
    "education",
    "facility",
    "funder",
    "government",
    "healthcare",
    "nonprofit",
    "other",
)
BASIS = ("agree", "A", "B", "own")  # as the adjudicator writes it
FINAL_BASIS = ("agree", "s1", "s2", "own")  # in the answers table, A and B mapped back
ID_KINDS = ("ror", "local", "none")
ROUTES = ("direct_id", "first_round", "second_pass", "web_search", "unmatched")
UNIT_INSTITUTION_COLUMNS = [
    "unit_id",
    "institution_id",
    "id_kind",
    "institution_name",
    "country_code",
    "city",
    "types",
    "route",
    "top_parent_id",
    "flags",
]
# The columns that describe the institution (not the unit): constant within one institution_id.
INSTITUTION_LEVEL = (
    "institution_name",
    "country_code",
    "city",
    "types",
    "parent_name",
    "parent_ror_id",
    "website",
    "website_host",
    "top_parent_id",
    "top_parent_rule",
    "ror_same_host",
)
ANSWER_COLUMNS = [
    "unit_id",
    "unit_text",
    "sent",
    "identifiable",
    "in_ror",
    "institution_id",
    "id_kind",
    *INSTITUTION_LEVEL[:8],
    "successor_rule",
    *INSTITUTION_LEVEL[8:],
    "answer_ror_id",
    "answer_name",
    "answer_country_code",
    "answer_city",
    "answer_type",
    "answer_parent_name",
    "answer_parent_ror_id",
    "answer_website",
    "evidence_urls",
    "confidence",
    "basis",
    "adjudicator_a",
    "reason",
    "note",
    "s1_answer",
    "s2_answer",
    "searchers_agree",
    "searchers_agree_raw",
    "flags",
]
COUNTRY_ALIASES = {"UK": "GB"}  # "UK" is the United Kingdom (CLAUDE.md); ISO alpha-2 is GB
# Hosts that name no one institution: they never merge entries, and two entries on one of them
# are paired for the merge check only when they give the same page. GENERIC_HOSTS counts with
# its subdomains (en.wikipedia.org, pubmed.ncbi.nlm.nih.gov); GENERIC_EXACT only as the host
# itself (an NHS trust's own site, leedsth.nhs.uk, is not the nhs.uk portal).
GENERIC_HOSTS = frozenset(
    {
        "facebook.com",
        "linkedin.com",
        "twitter.com",
        "x.com",
        "instagram.com",
        "youtube.com",
        "wikipedia.org",
        "wikidata.org",
        "google.com",
        "researchgate.net",
        "ror.org",
        "ncbi.nlm.nih.gov",
        "blogspot.com",
        "wordpress.com",
    }
)
GENERIC_EXACT = frozenset({"nhs.uk", "gov.uk", "europa.eu", "who.int"})
# Hosts shared by many institutions of a health system or government: never merge entries.
SHARED_HOSTS = frozenset({"hse.ie", "ahs.ca", "nhs.scot", "nhs.wales"})
GOVERNMENT_LABELS = frozenset({"gov", "gob", "gouv", "govt", "go", "mil", "nic", "gv", "admin"})
HOMEPAGE_PATHS = frozenset(
    {"", "/index.html", "/index.htm", "/index.php", "/home", "/en", "/en-us", "/en-gb", "/english"}
)
LOCAL_ID = re.compile(r"^LOC-[0-9a-f]{10}$")
COUNTRY = re.compile(r"^[A-Z]{2}$")
URL = re.compile(r"^https?://[^\s/$.?#][^\s]*$", re.IGNORECASE)
STRING_FIELDS = (
    "ror_id",
    "institution_name",
    "country_code",
    "city",
    "institution_type",
    "parent_name",
    "parent_ror_id",
    "website",
    "note",
)
NAME_STOPWORDS = frozenset({"of", "the", "and", "de", "di", "da", "la", "le", "du", "des", "der"})
NEAR_DUPLICATE_RATIO = 0.85  # difflib ratio of the normalized names
NEAR_DUPLICATE_JACCARD = 0.75  # word sets without the stop words
MAX_EVIDENCE_URLS = 5


class GuardError(ValueError):
    """A check that must stop the step (an e-mail address in a message, a changed command)."""


# --------------------------------------------------------------------------------------
# Settings, prompts, command and schema
# --------------------------------------------------------------------------------------


def settings_blocks(cfg: Mapping[str, Any]) -> dict[str, Any]:
    """The blocks of config/institutions_l3b_v2_1.yaml that govern this step (hashed and pinned;
    the other blocks, for the OpenAlex cross-check and the checks, may change meanwhile)."""
    return {k: cfg[k] for k in ("amends", "web_search", "local_registry")}


def role_settings(ws: Mapping[str, Any], role: str) -> dict[str, Any]:
    if role not in ROLES:
        raise ValueError(f"Unknown role {role!r}; one of {ROLES}.")
    return dict(ws[ROLE_KIND[role]])


def answer_fields(ws: Mapping[str, Any], role: str) -> list[str]:
    """The fields of one answer as the model writes them. The config's unit_id is the item id
    ("1", "2", ...) in a batch, so the model copies no long IDs (as the labeling); the saved record
    carries the unit_id. The adjudicator adds basis and reason."""
    fields = ["id" if f == "unit_id" else str(f) for f in ws["answer_fields"]]
    if "id" not in fields:
        raise ValueError("answer_fields must include unit_id.")
    return fields + (["basis", "reason"] if role == "adjudicate" else [])


def answer_schema(ws: Mapping[str, Any], role: str) -> dict[str, Any]:
    """The --json-schema of one batch's output: {"answers": [one object per item]}."""
    props: dict[str, Any] = {}
    for f in answer_fields(ws, role):
        if f in ("identifiable", "in_ror"):
            props[f] = {"type": "boolean"}
        elif f == "confidence":
            props[f] = {"type": "number", "minimum": 0, "maximum": 1}
        elif f == "evidence_urls":
            props[f] = {"type": "array", "items": {"type": "string"}}
        elif f == "institution_type":
            props[f] = {"type": "string", "enum": [*ROR_TYPES, ""]}
        elif f == "basis":
            props[f] = {"type": "string", "enum": list(BASIS)}
        else:
            props[f] = {"type": "string"}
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


def system_prompt(ws: Mapping[str, Any], role: str, root: Path = ROOT) -> str:
    text = (root / ws["cli"]["prompts"][ROLE_KIND[role]]).read_text(encoding="utf-8")
    if ror.has_email(text):
        raise GuardError(f"The {ROLE_KIND[role]} prompt holds an e-mail address. Stopping.")
    return text


def _flag_value(flags: list[str], name: str) -> str | None:
    """The value after a flag in a command, or None."""
    if name not in flags or flags.index(name) + 1 >= len(flags):
        return None
    return flags[flags.index(name) + 1]


def build_role_command(ws: Mapping[str, Any], role: str, prompt: str) -> list[str]:
    """The `claude -p` command of one role, through the labeling's builder (one model, no
    fallback). Refuses unless the tools made available and the tools pre-approved are exactly the
    config's (WebSearch and WebFetch) and the permission mode is dontAsk."""
    cli = ws["cli"]
    flags = [str(x) for x in cli.get("extra_flags", [])]
    tools = ",".join(ws["tools"])
    if _flag_value(flags, "--tools") != tools or _flag_value(flags, "--allowedTools") != tools:
        raise GuardError(f"--tools and --allowedTools must both be exactly {tools!r}.")
    if _flag_value(flags, "--permission-mode") != "dontAsk":
        raise GuardError("The permission mode must be dontAsk: only the web tools may run.")
    if "--dangerously-skip-permissions" in flags or "--allow-dangerously-skip-permissions" in flags:
        raise GuardError("Permission checks may not be skipped.")
    kind = ROLE_KIND[role]
    proto = {"labeling": {"cli": cli, kind: role_settings(ws, role)}}
    return build_command(proto, kind, prompt, answer_schema(ws, role))


# --------------------------------------------------------------------------------------
# Batches and messages
# --------------------------------------------------------------------------------------


def pass_batches(unit_ids: Iterable[str], ws: Mapping[str, Any]) -> dict[str, list[dict]]:
    """The batches of both searcher passes: each shuffled with its own seed, so the unit orders
    and batch compositions differ. Each unit lands in exactly one batch of each pass."""
    ids = sorted(set(unit_ids))
    s = ws["searcher"]
    size = int(s["batch_size"])
    seeds = {p: int(s["passes"][p]["seed"]) for p in PASSES}
    if seeds["s1"] == seeds["s2"]:
        raise ValueError("The two passes need different seeds.")
    return {p: make_batches(ids, seeds[p], size, prefix=f"{p}b") for p in PASSES}


def adjudication_batches(unit_ids: Iterable[str], ws: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The adjudication batches: the units in unit_id order (the IDs are hashes, so the order is
    unrelated to either pass), cut at the adjudicator's batch size."""
    ids = sorted(set(unit_ids))
    size = int(ws["adjudicator"]["batch_size"])
    n = -(-len(ids) // size) if ids else 0
    width = max(4, len(str(n)))
    return [
        {"batch_id": f"ab{i + 1:0{width}d}", "unit_ids": ids[i * size : (i + 1) * size]}
        for i in range(n)
    ]


def adjudication_swap_seed(ws: Mapping[str, Any]) -> int:
    """The seed of the A/B order: the labeling's rule (scripts/revision/l5_label.py), the second
    pass's seed plus one. The config gives the adjudicator no seed of its own."""
    return int(ws["searcher"]["passes"]["s2"]["seed"]) + 1


def _one_line(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text)).strip()


def _guard(message: str) -> str:
    if ror.has_email(message):
        raise GuardError("A message to send holds an e-mail address. Nothing was sent.")
    return message


def render_search_message(items: list[dict[str, Any]]) -> str:
    lines = [f"{it['id']}\t{_one_line(it['text'])}" for it in items]
    return _guard(
        f"Identify the institution named in each of these {len(items)} affiliation units. Each "
        "line is: item id, a tab, the affiliation text.\n\n" + "\n".join(lines)
    )


def candidate_view(rec: Mapping[str, Any], fields: Iterable[str]) -> dict[str, Any]:
    """A searcher's answer as the adjudicator sees it: every answer field but the item id."""
    return {f: rec.get(f) for f in fields if f != "id"}


def render_adjudication_message(items: list[dict[str, Any]]) -> str:
    blocks = []
    for it in items:
        a, b = it["candidates"]
        blocks.append(
            f"[{it['id']}] {_one_line(it['text'])}\n"
            f"A: {json.dumps(a, ensure_ascii=False)}\n"
            f"B: {json.dumps(b, ensure_ascii=False)}"
        )
    return _guard(
        f"Adjudicate these {len(items)} units. Each block: [item id] the affiliation text, then "
        "searcher A's and searcher B's answers as JSON.\n\n" + "\n\n".join(blocks)
    )


# --------------------------------------------------------------------------------------
# Output check
# --------------------------------------------------------------------------------------


def _scrub(value: Any) -> tuple[Any, int]:
    """Drop e-mail addresses from an answer before it is saved or shown to the adjudicator:
    a string holding one becomes "", a list loses the entries holding one."""
    if isinstance(value, str):
        return ("", 1) if ror.has_email(value) else (value, 0)
    if isinstance(value, list):
        kept = [v for v in value if not (isinstance(v, str) and ror.has_email(v))]
        return kept, len(value) - len(kept)
    return value, 0


def validate_answers(
    payload: dict[str, Any] | None,
    expected_ids: list[str],
    fields: list[str],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Check one batch's output: an "answers" list with each item id exactly once, every field of
    the right type and form (ROR IDs as nine characters, ISO alpha-2 country codes, ROR types,
    http(s) URLs), and the answers consistent (in_ror needs a ROR ID; no ROR ID without in_ror;
    an identifiable unit has a name; an unidentifiable one is not in ROR). Returns (records,
    errors); records only when errors is empty, normalized (short IDs, upper-case codes). The
    country code is kept as written ("UK" too): the alias is mapped, and flagged, at finalize."""
    if not isinstance(payload, dict) or not isinstance(payload.get("answers"), list):
        return [], ["no 'answers' list in the output"]
    errors: list[str] = []
    seen: dict[str, dict[str, Any]] = {}
    expected = set(expected_ids)
    adjudicate = "basis" in fields
    for rec in payload["answers"]:
        if not isinstance(rec, dict):
            errors.append("an answer is not an object")
            continue
        rid = str(rec.get("id", "")).strip()
        if rid not in expected:
            errors.append(f"unexpected id {rid!r}")
            continue
        if rid in seen:
            errors.append(f"duplicate id {rid}")
            continue
        missing = [f for f in fields if f not in rec]
        if missing:
            errors.append(f"id {rid}: missing {missing}")
            continue
        out: dict[str, Any] = {"id": rid}
        scrubbed = 0
        errs: list[str] = []
        for f in ("identifiable", "in_ror"):
            if not isinstance(rec[f], bool):
                errs.append(f"{f} is not true or false")
            out[f] = rec[f]
        for f in [*STRING_FIELDS, *(["basis", "reason"] if adjudicate else [])]:
            if f not in fields:
                continue
            if not isinstance(rec[f], str):
                errs.append(f"{f} is not a string")
                out[f] = ""
                continue
            out[f], n = _scrub(rec[f].strip())
            scrubbed += n
        urls = rec.get("evidence_urls")
        if not isinstance(urls, list) or not all(isinstance(u, str) for u in urls):
            errs.append("evidence_urls is not a list of strings")
            urls = []
        urls, n = _scrub([u.strip() for u in urls])
        scrubbed += n
        bad_urls = [u for u in urls if not URL.match(u)]
        if bad_urls:
            errs.append(f"evidence_urls not http(s): {bad_urls[:2]}")
        out["evidence_urls"] = list(dict.fromkeys(urls))[:MAX_EVIDENCE_URLS]
        conf = rec.get("confidence")
        if not isinstance(conf, int | float) or isinstance(conf, bool) or not 0 <= conf <= 1:
            errs.append(f"invalid confidence {conf!r}")
        out["confidence"] = conf
        for f in ("ror_id", "parent_ror_id"):
            raw = out.get(f, "")
            out[f] = ror.short_id(raw) if raw else ""
            if raw and not out[f]:
                errs.append(f"{f} {raw!r} is not a ROR ID")
        out["country_code"] = out.get("country_code", "").upper()
        if out["country_code"] and not COUNTRY.match(out["country_code"]):
            errs.append(f"country_code {out['country_code']!r} is not ISO alpha-2")
        out["institution_type"] = out.get("institution_type", "").lower()
        if out["institution_type"] and out["institution_type"] not in ROR_TYPES:
            errs.append(f"institution_type {out['institution_type']!r} is not a ROR type")
        if out.get("website") and not URL.match(out["website"]):
            errs.append(f"website {out['website']!r} is not an http(s) URL")
        if out["in_ror"] is True and not out["ror_id"]:
            errs.append("in_ror is true without a ROR ID")
        if out["in_ror"] is False and out["ror_id"]:
            errs.append("a ROR ID with in_ror false")
        if out["identifiable"] is False and out["in_ror"] is True:
            errs.append("not identifiable but in ROR")
        if out["identifiable"] is True and not out.get("institution_name"):
            errs.append("identifiable without an institution_name")
        if adjudicate and out.get("basis") not in BASIS:
            errs.append(f"basis {out.get('basis')!r} is not one of {BASIS}")
        if out["identifiable"] is False:  # an unidentifiable unit carries no institution
            for f in STRING_FIELDS:
                if f != "note":
                    out[f] = ""
        out["email_scrubbed"] = scrubbed
        errors += [f"id {rid}: {e}" for e in errs]
        seen[rid] = out
    missing_ids = [i for i in expected_ids if i not in seen]
    if missing_ids:
        errors.append(f"{len(missing_ids)} ids missing (first: {missing_ids[:5]})")
    return ([seen[i] for i in expected_ids] if not errors else []), errors


# --------------------------------------------------------------------------------------
# Running one role
# --------------------------------------------------------------------------------------


@dataclass
class RoleSpec:
    role: str
    stage_dir: Path
    command: list[str]
    system_prompt: str
    fields: list[str]
    model: str
    tools: tuple[str, ...]
    render: Callable[[list[dict[str, Any]]], str]


def role_spec(ws: Mapping[str, Any], role: str, stage_dir: Path, root: Path = ROOT) -> RoleSpec:
    prompt = system_prompt(ws, role, root)
    return RoleSpec(
        role=role,
        stage_dir=Path(stage_dir),
        command=build_role_command(ws, role, prompt),
        system_prompt=prompt,
        fields=answer_fields(ws, role),
        model=str(role_settings(ws, role)["model"]),
        tools=tuple(ws["tools"]),
        render=render_adjudication_message if role == "adjudicate" else render_search_message,
    )


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    tmp.replace(path)


def call_usage(raw: Mapping[str, Any]) -> dict[str, Any]:
    """What one call used, from the CLI's JSON: tokens, web requests, turns, API time, the
    notional cost by model, and the permission denials (none expected)."""
    u = raw.get("usage") or {}
    stu = u.get("server_tool_use") or {}
    keep = (
        "inputTokens",
        "outputTokens",
        "cacheReadInputTokens",
        "cacheCreationInputTokens",
        "webSearchRequests",
        "costUSD",
    )
    by_model = {
        m: {k: v.get(k) for k in keep if k in v}
        for m, v in (raw.get("modelUsage") or {}).items()
        if isinstance(v, dict)
    }
    model_searches = [
        v["webSearchRequests"]
        for v in by_model.values()
        if isinstance(v.get("webSearchRequests"), int)
    ]
    return {
        "duration_api_ms": raw.get("duration_api_ms"),
        "num_turns": raw.get("num_turns"),
        "input_tokens": u.get("input_tokens"),
        "output_tokens": u.get("output_tokens"),
        "cache_creation_input_tokens": u.get("cache_creation_input_tokens"),
        "cache_read_input_tokens": u.get("cache_read_input_tokens"),
        "web_search_requests": stu.get("web_search_requests"),
        "web_fetch_requests": stu.get("web_fetch_requests"),
        "web_search_requests_by_model": sum(model_searches) if model_searches else None,
        "model_usage": by_model,
        "permission_denials": [
            str(d.get("tool_name"))
            for d in raw.get("permission_denials") or []
            if isinstance(d, dict)
        ],
        "terminal_reason": raw.get("terminal_reason"),
        "subtype": raw.get("subtype"),
    }


def web_requests(usage: Mapping[str, Any] | None) -> int | None:
    """The web requests one call recorded (searches and fetches, from either count the CLI
    gives), or None when the call's JSON records none of these counts."""
    keys = ("web_search_requests", "web_fetch_requests", "web_search_requests_by_model")
    known = [(usage or {}).get(k) for k in keys]
    known = [v for v in known if isinstance(v, int) and not isinstance(v, bool)]
    return sum(known) if known else None


def check_call_spec(spec: RoleSpec) -> dict[str, Any]:
    """The role's call record (command, prompt and model), written at its first run and compared
    on every resume: one role's answers come from one command."""
    current = {
        "role": spec.role,
        "model": spec.model,
        "tools": list(spec.tools),
        "command": spec.command,
        "command_sha256": sha256_text(json.dumps(spec.command)),
        "system_prompt_sha256": sha256_text(spec.system_prompt),
    }
    path = spec.stage_dir / "call_spec.json"
    if path.exists():
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved != current:
            changed = sorted(k for k in current if saved.get(k) != current[k])
            raise GuardError(f"The {spec.role} call changed since it started ({changed}).")
        return saved
    write_json(path, current)
    return current


class RunPaused(Exception):
    pass


def run_role(
    ws: Mapping[str, Any],
    spec: RoleSpec,
    *,
    workers: int | None = None,
    retry_failed: bool = False,
    limit: int | None = None,
    runner: Runner = subprocess_runner,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """Run every pending batch of one role, as the labeling's run_stage: safe to stop and re-run
    (done batches are kept); a batch failing the output check is re-run once; the run pauses on a
    usage limit, on repeated infrastructure errors, or when more than the set share of batches
    fail twice; rate limits and overload are waited out, not counted. The log ends each run with
    a run_end event that gives its wall time."""
    cli = ws["cli"]
    call = check_call_spec(spec)
    timeout = int(cli.get("timeout_seconds", 3600))
    max_attempts = int(cli["retry"]["max_output_attempts"])
    waits = [float(w) for w in cli["infra_retry"]["waits_seconds"]]
    pause_share = float(cli["retry"]["pause_if_share_failing_twice_exceeds"])
    cwd = spec.stage_dir / "_empty_cwd"
    cwd.mkdir(parents=True, exist_ok=True)
    status = stage_status(spec.stage_dir)
    todo = [b for b, s in status.items() if s == "pending" or (retry_failed and s == "failed")]
    if limit is not None:
        todo = todo[:limit]
    n_total = len(status)
    lock = threading.Lock()
    paused = threading.Event()
    counters = {"failed_twice": 0 if retry_failed else sum(s == "failed" for s in status.values())}
    log_path = spec.stage_dir / "log.jsonl"
    run_t0 = clock()

    def append_log(entry: dict[str, Any]) -> None:
        with lock, log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")

    def one(batch_id: str) -> str:
        batch = json.loads((spec.stage_dir / "batches" / f"{batch_id}.json").read_text())
        items = batch["items"]
        message = spec.render(items)
        expected = [it["id"] for it in items]
        attempt = len(list((spec.stage_dir / "attempts").glob(f"{batch_id}.a*.stdout.json")))
        output_failures = infra_waits = 0
        while output_failures < max_attempts:
            if paused.is_set():
                return "skipped"
            attempt += 1
            stem = spec.stage_dir / "attempts" / f"{batch_id}.a{attempt}"
            stem.parent.mkdir(parents=True, exist_ok=True)
            Path(f"{stem}.stdin.txt").write_text(message, encoding="utf-8")
            started = now()
            t0 = clock()
            code, out, err = runner(spec.command, message, cwd, timeout)
            elapsed = round(clock() - t0, 1)
            Path(f"{stem}.stdout.json").write_text(out, encoding="utf-8")
            Path(f"{stem}.stderr.txt").write_text(err, encoding="utf-8")
            res = parse_cli_output(out)
            usage = call_usage(res.raw)
            entry = {
                "batch_id": batch_id,
                "role": spec.role,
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
            problem = res.error or (err if code != 0 else "")
            text = f"{problem} {err} {out[:2000]}"
            if (not res.ok_json or res.is_error or code != 0) and INFRA_PATTERNS.search(text):
                entry["status"] = "infra_error"
                entry["errors"] = [problem[:500]]
                append_log(entry)
                if USAGE_LIMIT.search(text):
                    paused.set()
                    log(f"[{spec.role}] usage limit reached at {batch_id}: pausing the run")
                    return "paused"
                if infra_waits >= len(waits):
                    paused.set()
                    log(f"[{spec.role}] repeated infrastructure errors at {batch_id}: pausing")
                    return "paused"
                sleep(waits[infra_waits])
                infra_waits += 1
                continue
            errors: list[str] = []
            if not res.ok_json:
                errors.append("output was not the CLI's JSON (see stdout/stderr files)")
            elif res.is_error:
                errors.append(f"CLI reported an error: {res.error[:300]}")
            if res.ok_json and res.models and not model_matches(spec.model, res.models):
                errors.append(f"model mismatch: requested {spec.model}, used {res.models}")
            denied = sorted(set(usage["permission_denials"]) & set(spec.tools))
            if denied:
                errors.append(f"tools denied: {denied}")
            if not errors:
                records, errors = validate_answers(res.payload, expected, spec.fields)
            if not errors:
                by_id = {it["id"]: it for it in items}
                saved = [
                    {**r, "unit_id": by_id[r["id"]]["unit_id"], "batch_id": batch_id}
                    for r in records
                ]
                write_json(
                    spec.stage_dir / "labels" / f"{batch_id}.json",
                    {
                        "batch_id": batch_id,
                        "role": spec.role,
                        "attempt": attempt,
                        "model_requested": spec.model,
                        "models_used": res.models,
                        "answered_at": started,
                        "elapsed_s": elapsed,
                        "cost_usd": res.cost_usd,
                        "usage": usage,
                        "records": saved,
                    },
                )
                failed_marker = spec.stage_dir / "failed" / f"{batch_id}.json"
                if failed_marker.exists():
                    failed_marker.unlink()
                entry["status"] = "ok"
                append_log(entry)
                return "done"
            output_failures += 1
            entry["status"] = "invalid_output"
            entry["errors"] = errors[:20]
            append_log(entry)
        write_json(
            spec.stage_dir / "failed" / f"{batch_id}.json",
            {"batch_id": batch_id, "failed_at": now(), "attempts": attempt},
        )
        with lock:
            counters["failed_twice"] += 1
            if n_total and counters["failed_twice"] / n_total > pause_share:
                paused.set()
                log(
                    f"[{spec.role}] {counters['failed_twice']} of {n_total} batches failed twice "
                    f"(more than {pause_share:.0%}): pausing for review"
                )
        return "failed"

    results: dict[str, int] = {}
    n_workers = int(workers or cli.get("concurrency", 4))
    log(f"[{spec.role}] {len(todo)} batches to run of {n_total}, {n_workers} at a time")
    with ThreadPoolExecutor(max_workers=n_workers) as ex:
        futures = {ex.submit(one, b): b for b in todo}
        for i, fut in enumerate(as_completed(futures), 1):
            r = fut.result()
            results[r] = results.get(r, 0) + 1
            log(f"[{spec.role}] {i}/{len(todo)} {futures[fut]}: {r}")
    append_log(
        {
            "event": "run_end",
            "role": spec.role,
            "at": now(),
            "wall_s": round(clock() - run_t0, 1),
            "workers": n_workers,
            "ran": len(todo),
            "results": results,
            "paused": paused.is_set(),
        }
    )
    summary = {"role": spec.role, "ran": len(todo), **results, "paused": paused.is_set()}
    summary["status_after"] = dict(Counter(stage_status(spec.stage_dir).values()))
    return summary


def read_log(stage_dir: Path) -> list[dict[str, Any]]:
    path = Path(stage_dir) / "log.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def usage_summary(stage_dir: Path) -> dict[str, Any]:
    """Time and usage of one role from its log: every call (retries included), and per unit
    answered. call_s sums the calls' own durations (calls run side by side, so it is call
    time, not elapsed time); wall_s sums the runs' wall-clock time (run_end events), which is
    what a projection of the full run needs. Costs are notional (API list prices; the calls run
    on the subscription)."""
    entries = read_log(stage_dir)
    calls = [e for e in entries if "batch_id" in e]
    runs = [e for e in entries if e.get("event") == "run_end"]
    ok = [e for e in calls if e.get("status") == "ok"]

    def total(entries: list[dict[str, Any]], get: Callable[[dict[str, Any]], Any]) -> float:
        return float(sum(v for v in (get(e) for e in entries) if isinstance(v, int | float)))

    units = int(sum(int(e.get("n_items") or 0) for e in ok))
    u = lambda e, k: (e.get("usage") or {}).get(k)  # noqa: E731
    out = {
        "calls": len(calls),
        "calls_ok": len(ok),
        "calls_invalid_output": sum(e.get("status") == "invalid_output" for e in calls),
        "calls_infra_error": sum(e.get("status") == "infra_error" for e in calls),
        "units_answered": units,
        "runs": len(runs),
        "call_s": round(total(calls, lambda e: e.get("elapsed_s")), 1),
        "wall_s": round(total(runs, lambda e: e.get("wall_s")), 1),
        "cost_usd_notional": round(total(calls, lambda e: e.get("cost_usd")), 4),
        "output_tokens": int(total(calls, lambda e: u(e, "output_tokens"))),
        "input_tokens": int(total(calls, lambda e: u(e, "input_tokens"))),
        "cache_read_input_tokens": int(total(calls, lambda e: u(e, "cache_read_input_tokens"))),
        "cache_creation_input_tokens": int(
            total(calls, lambda e: u(e, "cache_creation_input_tokens"))
        ),
        "web_search_requests": int(total(calls, lambda e: u(e, "web_search_requests"))),
        "web_fetch_requests": int(total(calls, lambda e: u(e, "web_fetch_requests"))),
        "ok_calls_without_web_requests": sum(web_requests(e.get("usage")) == 0 for e in ok),
        "ok_calls_web_requests_unknown": sum(web_requests(e.get("usage")) is None for e in ok),
        "permission_denials": sum(len(u(e, "permission_denials") or []) for e in calls),
        "models_used": dict(Counter(m for e in calls for m in e.get("models_used") or [])),
    }
    if units:
        for k in ("call_s", "cost_usd_notional", "web_search_requests", "web_fetch_requests"):
            out[f"{k}_per_unit"] = round(out[k] / units, 4)
        if out["wall_s"]:
            out["wall_s_per_unit"] = round(out["wall_s"] / units, 4)
        out["output_tokens_per_unit"] = round(out["output_tokens"] / units, 1)
    return out


def load_role_answers(stage_dir: Path) -> dict[str, dict[str, Any]]:
    """Every saved answer of one role, by unit_id (a unit answered twice is an error)."""
    out: dict[str, dict[str, Any]] = {}
    for f in sorted((Path(stage_dir) / "labels").glob("*.json")):
        for rec in json.loads(f.read_text(encoding="utf-8"))["records"]:
            if rec["unit_id"] in out:
                raise GuardError(f"{Path(stage_dir).name}: {rec['unit_id']} answered twice.")
            out[rec["unit_id"]] = rec
    return out


def units_without_web_requests(stage_dir: Path) -> set[str]:
    """The units answered in a call that recorded zero web requests (a count of zero, not a
    missing count): their answers may come from memory, which the protocol does not allow, so
    finalize flags them."""
    out: set[str] = set()
    for f in sorted((Path(stage_dir) / "labels").glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        if web_requests(data.get("usage")) == 0:
            out |= {r["unit_id"] for r in data["records"]}
    return out


def role_complete(stage_dir: Path) -> bool:
    st = stage_status(stage_dir)
    return bool(st) and all(v == "done" for v in st.values())


def adjudication_items(
    unit_ids: list[str],
    texts: Mapping[str, str],
    s1: Mapping[str, Mapping[str, Any]],
    s2: Mapping[str, Mapping[str, Any]],
    fields: list[str],
    rng: random.Random,
) -> list[dict[str, Any]]:
    """Items of one adjudication batch: the text and both searchers' answers as A and B, in an
    order drawn per item with `rng` (a_is: the pass shown as A), as the labeling does."""
    items = batch_items(unit_ids, dict(texts))
    for it in items:
        u = it["unit_id"]
        c1, c2 = candidate_view(s1[u], fields), candidate_view(s2[u], fields)
        swap = rng.random() < 0.5
        it["candidates"] = [c2, c1] if swap else [c1, c2]
        it["a_is"] = "s2" if swap else "s1"
    return items


def build_adjudication(
    unit_ids: Iterable[str],
    texts: Mapping[str, str],
    s1: Mapping[str, Mapping[str, Any]],
    s2: Mapping[str, Mapping[str, Any]],
    ws: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Every adjudication batch with its items, the A/B order drawn with the swap seed over the
    batches in order (each message passes the e-mail guard)."""
    fields = answer_fields(ws, "s1")
    rng = random.Random(adjudication_swap_seed(ws))
    out = []
    for b in adjudication_batches(unit_ids, ws):
        items = adjudication_items(b["unit_ids"], texts, s1, s2, fields, rng)
        render_adjudication_message(items)
        out.append({"batch_id": b["batch_id"], "items": items})
    return out


def adjudicator_order(stage_dir: Path) -> dict[str, str]:
    """unit_id -> the pass shown to the adjudicator as A ("s1" or "s2"), from its batches."""
    out: dict[str, str] = {}
    for f in sorted((Path(stage_dir) / "batches").glob("*.json")):
        for it in json.loads(f.read_text(encoding="utf-8"))["items"]:
            if it.get("a_is") not in PASSES:
                raise GuardError(f"{f.name}: item {it.get('id')} has no A/B order.")
            out[it["unit_id"]] = it["a_is"]
    return out


def final_basis(basis: str, a_is: str) -> str:
    """The adjudicator's basis with A and B mapped back to the passes."""
    if basis == "A":
        return a_is
    if basis == "B":
        return "s2" if a_is == "s1" else "s1"
    return basis


def answer_key(rec: Mapping[str, Any], dump: Mapping[str, Mapping[str, Any]] | None = None) -> str:
    """What an answer names, for the agreement of the searchers: none, ror:<id> or local:<key>.
    The country alias is mapped (UK is GB). With the dump, an inactive ROR ID follows rule r4 and
    an ID not in the dump counts as a local answer, as check_answer treats them."""
    if not rec.get("identifiable"):
        return "none"
    rid = str(rec.get("ror_id") or "") if rec.get("in_ror") else ""
    if rid and dump is not None:
        rid = ror.follow_successor(rid, dump)[0] if rid in dump else ""
    if rid:
        return f"ror:{rid}"
    cc = str(rec.get("country_code") or "").strip().upper()
    cc = COUNTRY_ALIASES.get(cc, cc)
    return f"local:{merge_key(rec.get('institution_name') or '', cc)}"


def raw_answer_key(rec: Mapping[str, Any]) -> str:
    """answer_key without any normalization: the ROR ID and the country as written."""
    if not rec.get("identifiable"):
        return "none"
    if rec.get("in_ror") and rec.get("ror_id"):
        return f"ror:{rec['ror_id']}"
    return (
        f"local:{normalize_name(rec.get('institution_name') or '')}|{rec.get('country_code') or ''}"
    )


def searcher_agreement(
    s1: Mapping[str, Mapping[str, Any]],
    s2: Mapping[str, Mapping[str, Any]],
    dump: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Agreement of the two searchers on the units both answered: same_answer with the country
    alias mapped (and, with the dump, rule r4 applied), same_answer_raw as written."""
    both = sorted(set(s1) & set(s2))
    if not both:
        return {"units": 0}
    same = [answer_key(s1[u], dump) == answer_key(s2[u], dump) for u in both]
    raw = [raw_answer_key(s1[u]) == raw_answer_key(s2[u]) for u in both]
    both_ror = [bool(s1[u].get("in_ror") and s2[u].get("in_ror")) for u in both]
    return {
        "units": len(both),
        "normalized": "country alias" + (", rule r4" if dump is not None else ""),
        "same_answer": int(sum(same)),
        "same_answer_share": round(sum(same) / len(both), 4),
        "same_answer_raw": int(sum(raw)),
        "same_answer_raw_share": round(sum(raw) / len(both), 4),
        "same_identifiable": sum(
            s1[u].get("identifiable") == s2[u].get("identifiable") for u in both
        ),
        "same_in_ror": sum(s1[u].get("in_ror") == s2[u].get("in_ror") for u in both),
        "both_ror": int(sum(both_ror)),
        "both_ror_same_id": int(sum(s and b for s, b in zip(same, both_ror, strict=True))),
    }


def _rows(df: pd.DataFrame) -> list[dict[str, Any]]:
    return df.to_dict("records")


# --------------------------------------------------------------------------------------
# The ROR dump and the ROR-ID check
# --------------------------------------------------------------------------------------


DUMP_FIELDS = ("id", "status", "types", "names", "locations", "relationships", "links", "admin")


def load_dump(zip_path: Path) -> dict[str, dict[str, Any]]:
    """Every record of the archived ROR dump (the JSON file in the zip), by short ID, with the
    fields the checks use. Read locally; nothing is fetched."""
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n.endswith(".json")]
        if len(names) != 1:
            raise GuardError(f"{Path(zip_path).name} holds {len(names)} JSON files, not one.")
        with z.open(names[0]) as f:
            records = json.load(f)
    out: dict[str, dict[str, Any]] = {}
    for r in records:
        rid = ror.short_id(r.get("id"))
        if rid:
            out[rid] = {k: r.get(k) for k in DUMP_FIELDS}
    return out


def dump_country_codes(dump: Mapping[str, Mapping[str, Any]]) -> set[str]:
    return {ror.org_fields(r)["country_code"] for r in dump.values()} - {""}


def _split_url(url: Any):
    if not isinstance(url, str) or not url.strip():
        return None
    s = url.strip()
    if "://" not in s:
        s = "http://" + s
    return urlsplit(s)


def website_host(url: Any) -> str:
    """The host of a website URL, lower case, without a port or a leading www."""
    parts = _split_url(url)
    if parts is None:
        return ""
    host = (parts.hostname or "").lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def page_key(url: Any) -> str:
    """A URL without scheme, www., port, case of the host or a final slash: two entries giving
    the same page have the same key."""
    parts = _split_url(url)
    if parts is None:
        return ""
    query = f"?{parts.query}" if parts.query else ""
    return website_host(url) + parts.path.rstrip("/") + query


def is_homepage(url: Any) -> bool:
    """The URL is a site's homepage: no query and an empty path (or index, home, en)."""
    parts = _split_url(url)
    if parts is None or parts.query:
        return False
    return parts.path.rstrip("/").lower() in HOMEPAGE_PATHS


def _domains(host: str) -> list[str]:
    """The host and each parent domain of at least two labels (a.b.c.uk: a.b.c.uk, b.c.uk,
    c.uk)."""
    labels = host.split(".")
    return [".".join(labels[i:]) for i in range(len(labels) - 1)]


def host_kind(host: str, ror_host_set: Iterable[str] = (), generic: Iterable[str] = GENERIC_HOSTS):
    """generic (a host naming no institution), shared (a portal of a health system or a
    government, or the host of a ROR record, or a subdomain of either: many institutions may
    sit on it) or own (the institution's own site)."""
    generic, ror_host_set = set(generic), set(ror_host_set)
    doms = _domains(host)
    if host in GENERIC_EXACT or any(d in generic for d in doms):
        return "generic"
    if any(d in SHARED_HOSTS or d in ror_host_set for d in doms):
        return "shared"
    if set(host.split(".")) & GOVERNMENT_LABELS:
        return "shared"
    return "own"


def ror_hosts(dump: Mapping[str, Mapping[str, Any]]) -> dict[str, list[str]]:
    """Website host -> the ROR IDs whose records give a website on that host."""
    out: dict[str, set[str]] = {}
    for rid, r in dump.items():
        for link in r.get("links") or []:
            if link.get("type") == "website":
                h = website_host(link.get("value"))
                if h:
                    out.setdefault(h, set()).add(rid)
    return {h: sorted(v) for h, v in out.items()}


SUCCESSOR_FLAGS = {
    "followed": "successor_followed",
    "no successor": "inactive_no_successor",
    "several successors": "inactive_several_successors",
    "cycle": "successor_cycle",
    "missing record": "successor_missing",
}
PARENT_FLAGS = {
    "several parents": "several_parents",
    "cycle": "parent_cycle",
    "missing record": "parent_missing",
}


def normalize_country(code: Any, known: set[str] | None) -> tuple[str, list[str]]:
    cc = str(code or "").strip().upper()
    flags = []
    if cc in COUNTRY_ALIASES:
        cc = COUNTRY_ALIASES[cc]
        flags.append("country_code_alias")
    if cc and known is not None and cc not in known:
        flags.append("country_code_unknown")
    return cc, flags


def record_view(rid: str, dump: Mapping[str, Mapping[str, Any]]) -> dict[str, str]:
    """The institution fields of one ROR record: name, country, city, types, parents (IDs and
    names) and website."""
    rec = dump[rid]
    f = ror.org_fields(rec)
    parents = [p for p in f["parent_ids"].split("|") if p]
    site = next(
        (
            str(link.get("value") or "")
            for link in rec.get("links") or []
            if link.get("type") == "website"
        ),
        "",
    )
    return {
        "institution_name": f["ror_name"],
        "country_code": f["country_code"],
        "city": f["city"],
        "types": f["types"],
        "parent_ror_id": "|".join(parents),
        "parent_name": "|".join(ror.org_fields(dump[p])["ror_name"] for p in parents if p in dump),
        "website": site,
        "website_host": website_host(site),
    }


def check_answer(
    ans: Mapping[str, Any],
    dump: Mapping[str, Mapping[str, Any]],
    countries: set[str] | None = None,
    hosts: Mapping[str, list[str]] | None = None,
) -> dict[str, Any]:
    """One adjudicated answer checked against the dump. Returns the institution fields, the
    answer's own fields (answer_*) and flags: id_kind ror (the record's fields, after rule r4),
    local (not in ROR: the answer's fields and a local key, before merges), or none (not
    identifiable, or no name). An ROR ID not in the dump is not accepted: the answer is treated
    as not in ROR, with the flag ror_id_not_in_dump."""
    cc, flags = normalize_country(ans.get("country_code"), countries)
    out: dict[str, Any] = {
        "id_kind": "none",
        "institution_id": None,
        "institution_name": "",
        "country_code": "",
        "city": "",
        "types": "",
        "parent_name": "",
        "parent_ror_id": "",
        "website": "",
        "website_host": "",
        "successor_rule": "",
        "top_parent_id": None,
        "top_parent_rule": "",
        "ror_same_host": "",
        "local_key": "",
        "answer_ror_id": str(ans.get("ror_id") or ""),
        "answer_name": str(ans.get("institution_name") or ""),
        "answer_country_code": str(ans.get("country_code") or ""),
        "answer_city": str(ans.get("city") or ""),
        "answer_type": str(ans.get("institution_type") or ""),
        "answer_parent_name": str(ans.get("parent_name") or ""),
        "answer_parent_ror_id": str(ans.get("parent_ror_id") or ""),
        "answer_website": str(ans.get("website") or ""),
    }
    if not ans.get("identifiable"):
        out["flags"] = ["not_identifiable"]
        return out
    rid = ror.short_id(ans.get("ror_id") or "")
    if ans.get("in_ror") and rid and rid not in dump:
        flags.append("ror_id_not_in_dump")
    elif ans.get("in_ror") and rid:
        final, srule = ror.follow_successor(rid, dump)
        if srule in SUCCESSOR_FLAGS:
            flags.append(SUCCESSOR_FLAGS[srule])
        view = record_view(final, dump)
        top, trule = ror.top_parent(final, dump)
        if trule in PARENT_FLAGS:
            flags.append(PARENT_FLAGS[trule])
        if cc and view["country_code"] and cc != view["country_code"]:
            flags.append("country_differs_from_ror")
        if not view["country_code"]:
            flags.append("ror_record_no_country")
        out.update(
            view,
            id_kind="ror",
            institution_id=final,
            successor_rule=srule,
            top_parent_id=top,
            top_parent_rule=trule,
        )
        out["flags"] = sorted(set(flags))
        return out
    name = str(ans.get("institution_name") or "").strip()
    if not name:
        flags.append("no_institution_name")
        out["flags"] = sorted(set(flags))
        return out
    prid = ror.short_id(ans.get("parent_ror_id") or "")
    if prid and prid not in dump:
        flags.append("parent_ror_id_not_in_dump")
        prid = ""
    if prid:
        prid, _ = ror.follow_successor(prid, dump)
    if not cc:
        flags.append("country_missing")
    host = website_host(ans.get("website"))
    if hosts and host and host in hosts:
        flags.append("website_host_in_ror")
        out["ror_same_host"] = "|".join(hosts[host][:5])
    key = merge_key(name, cc)
    out.update(
        id_kind="local",
        institution_id=local_id(key),
        institution_name=name,
        country_code=cc,
        city=str(ans.get("city") or ""),
        types=str(ans.get("institution_type") or ""),
        parent_name=str(ans.get("parent_name") or ""),
        parent_ror_id=prid,
        website=str(ans.get("website") or ""),
        website_host=host,
        local_key=key,
    )
    out["flags"] = sorted(set(flags))
    return out


def local_top_parent(
    local: str,
    institution_type: str,
    parent_ror_id: str,
    dump: Mapping[str, Mapping[str, Any]],
) -> tuple[str, str, list[str]]:
    """The top parent of a local institution, for the roll-up in sensitivity s03: the ROR top
    parent (rule r3) of its parent when it has a ROR parent, else its own ID. A hospital is not
    rolled up into a university (r2: a hospital is its own institution, and a university it
    teaches for is a related organization, not its owner). Returns (id, rule, flags)."""
    if not parent_ror_id or parent_ror_id not in dump:
        return local, "own id", []
    ptypes = set(str(ror.org_fields(dump[parent_ror_id])["types"]).split("|"))
    if institution_type == "healthcare" and "education" in ptypes and "healthcare" not in ptypes:
        return (
            local,
            "own id: a hospital is not rolled up into a university",
            ["parent_not_rolled_up"],
        )
    top, rule = ror.top_parent(parent_ror_id, dump)
    flags = [PARENT_FLAGS[rule]] if rule in PARENT_FLAGS else []
    return top, f"via parent: {rule}", flags


# --------------------------------------------------------------------------------------
# Local registry
# --------------------------------------------------------------------------------------


def normalize_name(name: Any) -> str:
    """Case, accents, punctuation, '&' and a leading 'the' do not change an institution's name."""
    s = unicodedata.normalize("NFKD", str(name or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.casefold().replace("&", " and ")
    s = re.sub(r"[\W_]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return re.sub(r"^the ", "", s)


def merge_key(name: Any, country_code: Any) -> str:
    return f"{normalize_name(name)}|{str(country_code or '').strip().upper()}"


def local_id(key: str) -> str:
    """LOC-<10 hex>: the first ten hex digits of sha256 of the merge key (stable on re-runs)."""
    return "LOC-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:10]


class _UnionFind:
    def __init__(self, items: Iterable[str]) -> None:
        self.parent = {x: x for x in items}

    def find(self, x: str) -> str:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        self.parent[max(ra, rb)] = min(ra, rb)
        return True

    def groups(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for x in sorted(self.parent):
            out.setdefault(self.find(x), []).append(x)
        return out


def _mode(values: Iterable[Any]) -> Any:
    vals = [v for v in values if v not in ("", None)]
    if not vals:
        return ""
    counts = Counter(vals)
    best = max(counts.values())
    return sorted(str(v) for v, n in counts.items() if n == best)[0]


def _entries(cands: pd.DataFrame, pubs: Mapping[str, set[str]]) -> dict[str, dict[str, Any]]:
    """One entry per merge key (pre-merge local ID): the most common value of each field among
    its units, the union of the evidence URLs, the unit and publication counts. Two merge keys
    with one ID (a collision of the ten hex digits) stop the step."""
    out: dict[str, dict[str, Any]] = {}
    for lid, g in cands.groupby("institution_id", sort=True):
        keys = sorted(set(g["local_key"]))
        if len(keys) != 1:
            raise GuardError(f"Local ID {lid} stands for {len(keys)} merge keys. Stopping.")
        urls = sorted({u for x in g["evidence_urls"] for u in (x or [])})
        units = sorted(g["unit_id"])
        out[str(lid)] = {
            "local_id": str(lid),
            "local_key": keys[0],
            "institution_name": _mode(g["institution_name"]),
            "country_code": str(g["country_code"].iloc[0]),
            "city": _mode(g["city"]),
            "institution_type": _mode(g["types"]),
            "parent_name": _mode(g["parent_name"]),
            "parent_ror_id": _mode(g["parent_ror_id"]),
            "website": _mode(g["website"]),
            "website_host": _mode(g["website_host"]),
            "evidence_urls": urls,
            "units": units,
            "pmids": set().union(*(pubs.get(u, set()) for u in units)),
        }
    return out


def _tokens(name: str) -> set[str]:
    return set(name.split()) - NAME_STOPWORDS


def _name_similarity(a: str, b: str) -> tuple[float, float]:
    """(difflib ratio, word Jaccard) of two normalized names; the ratio is 0 when the quick
    bounds already show it is under the threshold."""
    ta, tb = _tokens(a), _tokens(b)
    jac = len(ta & tb) / len(ta | tb) if ta | tb else 0.0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    ratio = 0.0
    if sm.real_quick_ratio() >= NEAR_DUPLICATE_RATIO and sm.quick_ratio() >= NEAR_DUPLICATE_RATIO:
        ratio = sm.ratio()
    return round(ratio, 4), round(jac, 4)


def _view(e: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "local_id": e["local_id"],
        "institution_name": e["institution_name"],
        "city": e["city"],
        "parent_name": e["parent_name"],
        "website": e["website"],
        "units": len(e["units"]) if isinstance(e["units"], list | set | tuple) else e["units"],
    }


def near_duplicate_pairs(entries: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Pairs of local entries in one country whose normalized names are close (difflib ratio at
    least NEAR_DUPLICATE_RATIO, or word-set Jaccard at least NEAR_DUPLICATE_JACCARD without stop
    words), for the Opus merge check. Pair IDs follow (country, id a, id b) order."""
    found = _name_pairs(list(entries))
    return _number_pairs(found)


def _name_pairs(entries: list[Mapping[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    by_cc: dict[str, list[Mapping[str, Any]]] = {}
    for e in entries:
        by_cc.setdefault(str(e["country_code"]), []).append(e)
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for cc in sorted(by_cc):
        group = sorted(by_cc[cc], key=lambda e: e["local_id"])
        names = [normalize_name(e["institution_name"]) for e in group]
        for j in range(len(group)):
            for i in range(j):
                ratio, jac = _name_similarity(names[i], names[j])
                if ratio >= NEAR_DUPLICATE_RATIO or jac >= NEAR_DUPLICATE_JACCARD:
                    found[(group[i]["local_id"], group[j]["local_id"])] = {
                        "country_code": cc,
                        "a": _view(group[i]),
                        "b": _view(group[j]),
                        "why": ["similar names"],
                        "name_ratio": ratio,
                        "word_jaccard": jac,
                    }
    return found


def _number_pairs(found: Mapping[tuple[str, str], dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    keys = sorted(found, key=lambda k: (found[k]["country_code"], k[0], k[1]))
    for n, k in enumerate(keys, 1):
        out.append({"pair_id": f"p{n:04d}", **found[k]})
    return out


@dataclass
class RegistryBuild:
    registry: pd.DataFrame  # one row per local institution (the config's fields)
    unit_map: dict[str, str]  # unit -> final local ID
    merges: list[dict[str, Any]]  # every merge with its reason
    entries: dict[str, dict[str, Any]]  # the pre-merge entries, by pre-merge local ID
    pairs: list[dict[str, Any]]  # the pairs for the Opus merge check (before name merges)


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
]


def build_registry(
    cands: pd.DataFrame,
    pubs: Mapping[str, set[str]],
    name_merges: Iterable[tuple[str, str, str]] = (),
    generic_hosts: Iterable[str] = GENERIC_HOSTS,
    ror_host_set: Iterable[str] = (),
) -> RegistryBuild:
    """The local registry from the units answered 'not in ROR' (one row per unit with
    institution_id = pre-merge local ID, local_key, name and the other fields).

    Merges (local_registry.merge_also):
    - Website host, automatic: entries in one country on one host merge when the host is their
      own (host_kind own: not generic, not a shared portal or government host, not a ROR
      record's host), each entry's website is the homepage, and their cities are the same. A
      host alone never merges entries otherwise: two hospitals of one health system share a
      host, and so do the branches of one hospital group in two cities.
    - The other entries on one host are pairs for the Opus merge check when they give one page,
      or (not on a generic host) name one city, or (on an own host) one of them names no city.
      Two entries in two known cities are two institutions (r2: branches of a hospital group
      are different hospitals) unless they give one page. Near-duplicate names in one country
      are pairs too.
    - The Opus merge check's decisions (`name_merges`: (id a, id b, reason)) merge the pairs it
      judged the same institution.

    A merged group takes the ID of its member with the smallest merge key (so it changes only
    when a member with a smaller key joins) and the fields of its member with the most
    publications (then the most units, then the smallest key)."""
    entries = _entries(cands, pubs)
    ror_host_set = set(ror_host_set)
    uf = _UnionFind(entries)
    reasons: dict[tuple[str, str], str] = {}
    by_host: dict[tuple[str, str], list[str]] = {}
    for lid, e in entries.items():
        h = e["website_host"]
        if h and e["country_code"]:
            by_host.setdefault((e["country_code"], h), []).append(lid)
    pending_host_pairs: list[tuple[str, str, str, str]] = []
    for (cc, h), ids in sorted(by_host.items()):
        if len(ids) < 2:
            continue
        ids = sorted(ids)
        kind = host_kind(h, ror_host_set, generic_hosts)
        cities = {normalize_name(entries[i]["city"]) for i in ids}
        homepages = all(is_homepage(entries[i]["website"]) for i in ids)
        if kind == "own" and homepages and len(cities) == 1:
            for other in ids[1:]:
                if uf.union(ids[0], other):
                    reasons[(ids[0], other)] = f"same website host {h} in {cc}"
            continue
        for j in range(len(ids)):
            for i in range(j):
                a, b = entries[ids[i]], entries[ids[j]]
                same_page = page_key(a["website"]) == page_key(b["website"])
                cities_known = bool(a["city"]) and bool(b["city"])
                same_city = cities_known and normalize_name(a["city"]) == normalize_name(b["city"])
                if (
                    same_page
                    or (kind != "generic" and same_city)
                    or (kind == "own" and not cities_known)
                ):
                    pending_host_pairs.append((ids[i], ids[j], h, kind))

    def group_id(members: Iterable[str]) -> str:
        return min(members, key=lambda m: entries[m]["local_key"])

    def rank(lid: str) -> tuple[int, int, str]:
        e = entries[lid]
        return (-len(e["pmids"]), -len(e["units"]), e["local_key"])

    # Pairs for the Opus check, between the groups after the automatic merges.
    groups0 = uf.groups()
    heads0 = {}
    for members in groups0.values():
        gid, best = group_id(members), sorted(members, key=rank)[0]
        units = sorted({u for m in members for u in entries[m]["units"]})
        heads0[gid] = {**entries[best], "local_id": gid, "units": units}
    gid_of = {m: group_id(ms) for ms in groups0.values() for m in ms}
    found = _name_pairs(list(heads0.values()))
    for a, b, h, kind in pending_host_pairs:
        ga, gb = sorted((gid_of[a], gid_of[b]))
        if ga == gb:
            continue
        why = f"same website host {h} ({kind} host)"
        if (ga, gb) in found:
            if why not in found[(ga, gb)]["why"]:
                found[(ga, gb)]["why"].append(why)
            continue
        ratio, jac = _name_similarity(
            normalize_name(heads0[ga]["institution_name"]),
            normalize_name(heads0[gb]["institution_name"]),
        )
        found[(ga, gb)] = {
            "country_code": heads0[ga]["country_code"],
            "a": _view(heads0[ga]),
            "b": _view(heads0[gb]),
            "why": [why],
            "name_ratio": ratio,
            "word_jaccard": jac,
        }
    pairs = _number_pairs(found)

    for a, b, why in name_merges:
        if a not in entries or b not in entries:
            raise GuardError(f"A name merge names an unknown local ID ({a}, {b}).")
        if uf.union(a, b):
            reasons[(a, b)] = f"Opus merge check: {why}"

    unit_map: dict[str, str] = {}
    rows, merges = [], []
    for members in uf.groups().values():
        gid = group_id(members)
        head = entries[sorted(members, key=rank)[0]]
        units = sorted({u for m in members for u in entries[m]["units"]})
        pmids = set().union(*(entries[m]["pmids"] for m in members))
        for u in units:
            unit_map[u] = gid
        for m in sorted(members):
            if m == gid:
                continue
            why = [r for (a, b), r in reasons.items() if m in (a, b)]
            merges.append(
                {
                    "local_id": gid,
                    "institution_name": head["institution_name"],
                    "merged_id": m,
                    "merged_name": entries[m]["institution_name"],
                    "country_code": head["country_code"],
                    "reason": "; ".join(sorted(why)) or "merged through another member",
                }
            )
        rows.append(
            {
                "local_id": gid,
                "institution_name": head["institution_name"],
                "country_code": head["country_code"],
                "city": head["city"],
                "institution_type": head["institution_type"],
                "parent_name": head["parent_name"],
                "parent_ror_id": head["parent_ror_id"],
                "website": head["website"],
                "evidence_urls": "|".join(
                    sorted({u for m in members for u in entries[m]["evidence_urls"]})
                ),
                "n_units": len(units),
                "n_pubs": len(pmids),
                "merged_from": "|".join(sorted(m for m in members if m != gid)),
            }
        )
    registry = (
        pd.DataFrame(rows, columns=REGISTRY_COLUMNS).sort_values("local_id").reset_index(drop=True)
    )
    merges.sort(key=lambda m: (m["local_id"], m["merged_id"]))
    return RegistryBuild(registry, unit_map, merges, entries, pairs)


# --------------------------------------------------------------------------------------
# Finalize: the web-search answers table
# --------------------------------------------------------------------------------------


@dataclass
class Finalized:
    answers: pd.DataFrame
    registry: pd.DataFrame
    merges: list[dict[str, Any]]
    pairs: list[dict[str, Any]]
    counts: dict[str, Any]


def inconsistent_ids(
    df: pd.DataFrame, columns: Iterable[str], kinds: Iterable[str] = ("ror", "local")
) -> dict[str, list[str]]:
    """institution_id -> the columns that take more than one value among its rows."""
    d = df.loc[df["id_kind"].isin(list(kinds)) & df["institution_id"].notna()]
    out: dict[str, list[str]] = {}
    cols = [c for c in columns if c in d.columns]
    for iid, g in d.groupby("institution_id"):
        bad = [c for c in cols if g[c].fillna("").astype(str).nunique() > 1]
        if bad:
            out[str(iid)] = bad
    return out


def finalize_answers(
    units: pd.DataFrame,
    adjudicated: Mapping[str, Mapping[str, Any]],
    s1: Mapping[str, Mapping[str, Any]],
    s2: Mapping[str, Mapping[str, Any]],
    dump: Mapping[str, Mapping[str, Any]],
    pubs: Mapping[str, set[str]],
    a_is: Mapping[str, str],
    name_merges: Iterable[tuple[str, str, str]] = (),
    no_web: Mapping[str, set[str]] | None = None,
    generic_hosts: Iterable[str] = GENERIC_HOSTS,
) -> Finalized:
    """The web-search answers table (one row per unit of the set; `units` has unit_id, unit_text
    and sent), the local registry, the merges and the pairs for the Opus merge check (found
    after the automatic host merges, before the name merges).

    A unit not sent (an e-mail address in its text) has no answer and the flag not_sent_email.
    `a_is` gives, per unit, the pass the adjudicator saw as A: basis A and B are mapped back to
    s1 and s2. `no_web` (role -> units answered in a call with zero web requests) and an
    identifiable answer without evidence URLs are flagged. Every unit of one local ID takes that
    ID's registry fields and one top parent (local_top_parent); the answer's own values stay in
    the answer_* columns."""
    countries = dump_country_codes(dump)
    hosts = ror_hosts(dump)
    sent_ids = set(units.loc[units["sent"].astype(bool), "unit_id"])
    missing = sorted(sent_ids - set(adjudicated))
    if missing:
        raise GuardError(f"{len(missing)} sent units have no adjudicated answer. Stopping.")
    no_order = sorted(sent_ids - set(a_is))
    if no_order:
        raise GuardError(f"{len(no_order)} sent units have no A/B order. Stopping.")
    no_web = no_web or {}
    rows: list[dict[str, Any]] = []
    for u in _rows(units.sort_values("unit_id")):
        uid = str(u["unit_id"])
        row: dict[str, Any] = {c: "" for c in ANSWER_COLUMNS}
        row.update(
            unit_id=uid,
            unit_text=str(u["unit_text"]),
            sent=uid in sent_ids,
            identifiable=None,
            in_ror=None,
            confidence=None,
            institution_id=None,
            top_parent_id=None,
            id_kind="none",
            searchers_agree=False,
            searchers_agree_raw=False,
            _flags=[],
            _urls=[],
            local_key="",
        )
        if uid not in sent_ids:
            row["_flags"] = ["not_sent_email"]
            rows.append(row)
            continue
        a = adjudicated[uid]
        chk = check_answer(a, dump, countries, hosts)
        row.update({k: v for k, v in chk.items() if k in ANSWER_COLUMNS})
        k1 = answer_key(s1[uid], dump) if uid in s1 else ""
        k2 = answer_key(s2[uid], dump) if uid in s2 else ""
        r1 = raw_answer_key(s1[uid]) if uid in s1 else ""
        r2 = raw_answer_key(s2[uid]) if uid in s2 else ""
        flags = list(chk["flags"])
        if k1 and k2 and k1 != k2:
            flags.append("searchers_differ")
        urls = list(a.get("evidence_urls") or [])
        if a.get("identifiable") and not urls:
            flags.append("no_evidence_url")
        flags += [f"no_web_requests_{role}" for role in ROLES if uid in no_web.get(role, set())]
        row.update(
            identifiable=bool(a["identifiable"]),
            in_ror=bool(a["in_ror"]),
            confidence=float(a["confidence"]),
            basis=final_basis(str(a.get("basis") or ""), a_is[uid]),
            adjudicator_a=a_is[uid],
            reason=str(a.get("reason") or ""),
            note=str(a.get("note") or ""),
            s1_answer=k1,
            s2_answer=k2,
            searchers_agree=bool(k1 and k1 == k2),
            searchers_agree_raw=bool(r1 and r1 == r2),
            local_key=chk["local_key"],
            _flags=flags,
            _urls=urls,
        )
        rows.append(row)
    local_rows = [r for r in rows if r["id_kind"] == "local"]
    cands = pd.DataFrame(
        [{**r, "evidence_urls": r["_urls"]} for r in local_rows],
        columns=[*ANSWER_COLUMNS, "local_key"],
    )
    build = build_registry(cands, pubs, name_merges, generic_hosts, set(hosts))
    reg = build.registry.set_index("local_id")
    tops = {
        lid: local_top_parent(lid, r["institution_type"], r["parent_ror_id"], dump)
        for lid, r in reg.iterrows()
    }
    for r in local_rows:
        final = build.unit_map[r["unit_id"]]
        if final != r["institution_id"]:
            r["_flags"].append("local_id_merged")
        g = reg.loc[final]
        host = website_host(g["website"])
        top, trule, tflags = tops[final]
        r["_flags"] = [f for f in r["_flags"] if f != "website_host_in_ror"] + tflags
        if host and host in hosts:
            r["_flags"].append("website_host_in_ror")
        r.update(
            institution_id=final,
            institution_name=g["institution_name"],
            country_code=g["country_code"],
            city=g["city"],
            types=g["institution_type"],
            parent_name=g["parent_name"],
            parent_ror_id=g["parent_ror_id"],
            website=g["website"],
            website_host=host,
            ror_same_host="|".join(hosts.get(host, [])[:5]) if host else "",
            top_parent_id=top,
            top_parent_rule=trule,
        )
    for r in rows:
        r["flags"] = "|".join(sorted(set(r.pop("_flags"))))
        r["evidence_urls"] = "|".join(r.pop("_urls"))
        r.pop("local_key", None)
    df = pd.DataFrame(rows, columns=ANSWER_COLUMNS)
    df["identifiable"] = df["identifiable"].astype("boolean")
    df["in_ror"] = df["in_ror"].astype("boolean")
    df["confidence"] = pd.to_numeric(df["confidence"], errors="coerce")
    bad = inconsistent_ids(df, INSTITUTION_LEVEL)
    if bad:
        raise GuardError(f"{len(bad)} institution IDs carry different fields: {sorted(bad)[:3]}")
    counts = {
        "units": len(df),
        "sent": int(df["sent"].sum()),
        "by_id_kind": df["id_kind"].value_counts().to_dict(),
        "by_basis": df.loc[df["basis"].ne(""), "basis"].value_counts().to_dict(),
        "adjudicator_a": df.loc[df["adjudicator_a"].ne(""), "adjudicator_a"]
        .value_counts()
        .to_dict(),
        "flags": dict(Counter(f for x in df["flags"] for f in x.split("|") if f)),
        "local_entries_before_merges": len(build.entries),
        "local_institutions": len(build.registry),
        "merges": len(build.merges),
        "merge_check_pairs": len(build.pairs),
        "searchers_agree": int(df["searchers_agree"].sum()),
        "searchers_agree_raw": int(df["searchers_agree_raw"].sum()),
    }
    return Finalized(df, build.registry, build.merges, build.pairs, counts)


# --------------------------------------------------------------------------------------
# Assemble: one institution per unit
# --------------------------------------------------------------------------------------


def _match_flags(r: Mapping[str, Any]) -> list[str]:
    f = []
    s = str(r.get("successor_rule") or "")
    t = str(r.get("top_parent_rule") or "")
    for rule, flag in SUCCESSOR_FLAGS.items():
        if s.startswith(rule):
            f.append(flag)
    for rule, flag in PARENT_FLAGS.items():
        if t.startswith(rule):
            f.append(flag)
    if str(r.get("problem") or ""):
        f.append("request_problem")
    return f


def _unique(df: pd.DataFrame, name: str) -> pd.DataFrame:
    if df["unit_id"].duplicated().any():
        raise GuardError(f"The {name} table holds a unit twice. Stopping.")
    return df.set_index("unit_id")


def assemble(
    first: pd.DataFrame,
    second: pd.DataFrame,
    web: pd.DataFrame,
    unit_keys: Mapping[str, str],
    not_searched: Iterable[str] = (),
) -> pd.DataFrame:
    """One row per unit of the first-round table: the institution of the first route that holds
    one, by precedence direct_id (a ROR ID in the text) > first_round > second_pass > web_search;
    otherwise route unmatched, no institution ID, and the unit's normalized name (L2 unit_key,
    rule r5). A later route's answer for a unit an earlier route matched is ignored and flagged.

    Every unit neither ROR pass matched must have a web answer, or be listed in `not_searched`
    (flag not_searched): a unit left out of the web search by mistake stops the step. A local ID
    with different fields on two units stops it too."""
    f = _unique(first, "first-round")
    s = _unique(second, "second-pass")
    w = _unique(web, "web-search")
    for name, t in (("second-pass", s), ("web-search", w)):
        extra = sorted(set(t.index) - set(f.index))
        if extra:
            raise GuardError(f"{len(extra)} units of the {name} table are not in the first round.")
    skipped = set(not_searched)
    matched = set(f.index[f["status"].eq("matched")]) | set(s.index[s["status"].eq("matched")])
    left = set(f.index) - matched
    if skipped - left:
        raise GuardError(f"{len(skipped - left)} units listed as not searched are not leftovers.")
    both = skipped & set(w.index)
    if both:
        raise GuardError(f"{len(both)} units listed as not searched have web answers.")
    no_answer = sorted(left - set(w.index) - skipped)
    if no_answer:
        raise GuardError(
            f"{len(no_answer)} units neither ROR pass matched have no web answer and are not "
            f"listed as not searched (first: {no_answer[:3]}). Stopping."
        )
    rows = []
    for uid in sorted(f.index):
        r = f.loc[uid].to_dict()
        sr = s.loc[uid].to_dict() if uid in s.index else None
        wr = w.loc[uid].to_dict() if uid in w.index else None
        flags: list[str] = []
        row: dict[str, Any] = {"unit_id": uid}
        matched_first = r.get("status") == "matched"
        matched_second = sr is not None and sr.get("status") == "matched"
        web_found = wr is not None and wr.get("id_kind") in ("ror", "local")
        if matched_first or matched_second:
            m = r if matched_first else sr
            route = (
                "direct_id"
                if matched_first and r.get("source") == "direct_ror_id"
                else "first_round"
                if matched_first
                else "second_pass"
            )
            row.update(
                institution_id=ror.short_id(m.get("ror_id")) or None,
                id_kind="ror",
                institution_name=str(m.get("ror_name") or ""),
                country_code=str(m.get("country_code") or ""),
                city=str(m.get("city") or ""),
                types=str(m.get("types") or ""),
                route=route,
                top_parent_id=ror.short_id(m.get("top_parent_id")) or None,
            )
            flags += _match_flags(m)
            if row["institution_id"] is None:
                raise GuardError(f"{uid}: a matched row without a ROR ID. Stopping.")
            if matched_first and matched_second:
                flags.append("second_pass_ignored")
            if wr is not None:
                flags.append("web_answer_ignored")
        elif web_found:
            iid = str(wr.get("institution_id") or "")
            kind = str(wr["id_kind"])
            fits = ror.short_id(iid) if kind == "ror" else LOCAL_ID.match(iid)
            if not fits:
                raise GuardError(f"{uid}: web answer ID {iid!r} does not fit id_kind {kind}.")
            row.update(
                institution_id=iid,
                id_kind=kind,
                institution_name=str(wr.get("institution_name") or ""),
                country_code=str(wr.get("country_code") or ""),
                city=str(wr.get("city") or ""),
                types=str(wr.get("types") or ""),
                route="web_search",
                top_parent_id=str(wr.get("top_parent_id") or "") or iid,
            )
            flags += [x for x in str(wr.get("flags") or "").split("|") if x]
        else:
            row.update(
                institution_id=None,
                id_kind="none",
                institution_name=str(unit_keys.get(uid, "")),
                country_code="",
                city="",
                types="",
                route="unmatched",
                top_parent_id=None,
            )
            if uid in skipped:
                flags.append("not_searched")
            else:
                flags += [x for x in str(wr.get("flags") or "").split("|") if x]
        row["flags"] = "|".join(sorted(set(flags)))
        rows.append(row)
    out = pd.DataFrame(rows, columns=UNIT_INSTITUTION_COLUMNS)
    if not set(out["route"]) <= set(ROUTES) or not set(out["id_kind"]) <= set(ID_KINDS):
        raise GuardError("An unknown route or id_kind. Stopping.")
    cols = ("institution_name", "country_code", "city", "types", "top_parent_id")
    bad = inconsistent_ids(out, cols, kinds=("local",))
    if bad:
        raise GuardError(f"{len(bad)} local IDs carry different fields: {sorted(bad)[:3]}")
    return out


def empty_matches() -> pd.DataFrame:
    """A second-pass table with no rows (when the second pass matched nothing)."""
    return pd.DataFrame({c: pd.Series(dtype=object) for c in ror.MATCH_COLUMNS})


# --------------------------------------------------------------------------------------
# The human check
# --------------------------------------------------------------------------------------


HUMAN_CHECK_COLUMNS = [
    "item",
    "unit_id",
    "unit_text",
    "identifiable",
    "in_ror",
    "answer_ror_id",
    "answer_name",
    "answer_country_code",
    "answer_city",
    "answer_type",
    "answer_parent_name",
    "answer_website",
    "institution_id",
    "id_kind",
    "institution_name",
    "country_code",
    "city",
    "types",
    "evidence_urls",
    "basis",
    "reason",
    "flags",
]


def draw_human_check(answers: pd.DataFrame, n: int, seed: int) -> pd.DataFrame:
    """A random n of the adjudicated answers (units sent), drawn with the seed from the answers
    in unit_id order, shown with the unit text, the answer and its evidence links, and blank
    columns for the reviewer."""
    d = answers.loc[answers["sent"].astype(bool)].sort_values("unit_id").reset_index(drop=True)
    if n > len(d):
        raise GuardError(f"Cannot draw {n} from {len(d)} adjudicated answers.")
    rng = np.random.default_rng(int(seed))
    picked = rng.choice(len(d), size=int(n), replace=False)
    out = d.iloc[picked].reset_index(drop=True)
    out.insert(0, "item", range(1, len(out) + 1))
    out = out[HUMAN_CHECK_COLUMNS].copy()
    out["correct_yes_no"] = ""
    out["error_kind"] = ""  # wrong institution | wrong level | wrong ROR ID | not identifiable ...
    out["right_institution"] = ""
    out["reviewer_note"] = ""
    return out
