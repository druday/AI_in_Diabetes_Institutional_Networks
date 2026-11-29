"""Plan steps L5-L6: label units with Claude in headless Claude Code sessions.

Each batch is one `claude -p` call: a fresh session with no tools, the codebook as the system
prompt and the batch on standard input. Every call's input, command, raw output and error
stream are saved unchanged; every output is checked (each item ID exactly once, each code one
of the 23); a batch that fails the check is re-run once, and the run pauses when more than 1%
of batches fail twice. Rate limits and usage limits are waited out, not counted as failures.

The pure functions (batching, rendering, parsing, validation, agreement) are tested in
tests/test_labeling_v2.py; `run_batches` drives the subprocesses.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import subprocess
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]


# --------------------------------------------------------------------------------------
# Protocol and prompts
# --------------------------------------------------------------------------------------


def load_protocol_v2(path: str | Path = ROOT / "config/protocol_v2.yaml") -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def requires_frozen(run: str) -> bool:
    """The pilot (and any repeat of it, pilot2, ...), the full run and a fresh evaluation sample
    (fresh, fresh2, ...) use the frozen protocol (Uday, 24 Nov 2026: freeze before the pilot;
    26 Nov 2026: the fresh sample tests the frozen version 2.1), as does the final validation run
    (final; 27 Nov 2026). A smoke test of the command, or a refinement run on the gold set, may use
    the draft."""
    return run in ("full", "final") or run.startswith(("pilot", "fresh"))


def lock_problems(locked: dict[str, str] | None, current: dict[str, str]) -> list[str]:
    """Names of the frozen inputs that changed since the freeze (empty when nothing did)."""
    if locked is None:
        return ["no lock: run `l5_label.py freeze`"]
    names = sorted(set(locked) | set(current))
    return [n for n in names if locked.get(n) != current.get(n)]


def render_system_prompt(protocol: dict[str, Any], role: str, root: Path = ROOT) -> str:
    """The system prompt for `role` ("labeler" or "adjudicator"), codebook inserted."""
    template = (root / protocol["labeling"][role]["prompt"]).read_text(encoding="utf-8")
    codebook = (root / protocol["codebook"]["prompt_text"]).read_text(encoding="utf-8")
    if "{codebook}" not in template:
        raise ValueError(f"{role} prompt has no {{codebook}} placeholder")
    return template.replace("{codebook}", codebook.strip())


def label_schema(codes: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "labels": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "code": {"type": "string", "enum": codes},
                        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                        "note": {"type": "string"},
                    },
                    "required": ["id", "code", "confidence", "note"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["labels"],
        "additionalProperties": False,
    }


def adjudication_schema(codes: list[str]) -> dict[str, Any]:
    schema = label_schema(codes)
    item = schema["properties"]["labels"]["items"]
    item["properties"]["unresolved"] = {"type": "boolean"}
    item["required"] = ["id", "code", "confidence", "unresolved", "note"]
    schema["properties"] = {"decisions": schema["properties"]["labels"]}
    schema["required"] = ["decisions"]
    return schema


# --------------------------------------------------------------------------------------
# Batches
# --------------------------------------------------------------------------------------


def make_batches(
    unit_ids: Iterable[str], seed: int, batch_size: int, prefix: str = "b"
) -> list[dict[str, Any]]:
    """Shuffle with `seed` and cut into batches. Each unit lands in exactly one batch."""
    ids = sorted(set(unit_ids))
    random.Random(seed).shuffle(ids)
    n = math.ceil(len(ids) / batch_size) if ids else 0
    width = max(4, len(str(n)))
    return [
        {
            "batch_id": f"{prefix}{i + 1:0{width}d}",
            "unit_ids": ids[i * batch_size : (i + 1) * batch_size],
        }
        for i in range(n)
    ]


def batch_items(unit_ids: list[str], texts: dict[str, str]) -> list[dict[str, str]]:
    """Items with short local IDs ("1", "2", ...) so the model copies no long hashes."""
    return [{"id": str(i + 1), "unit_id": u, "text": texts[u]} for i, u in enumerate(unit_ids)]


def render_label_message(items: list[dict[str, str]]) -> str:
    lines = [f"{it['id']}\t{_one_line(it['text'])}" for it in items]
    return (
        f"Label these {len(items)} affiliation units. Each line is: item id, a tab, the "
        "affiliation text.\n\n" + "\n".join(lines)
    )


def render_adjudication_message(items: list[dict[str, Any]]) -> str:
    blocks = []
    for it in items:
        a, b = it["candidates"]
        blocks.append(
            f"[{it['id']}] {_one_line(it['text'])}\n"
            f"  A: {a['code']} (confidence {a['confidence']:.2f}) {a.get('note') or ''}\n"
            f"  B: {b['code']} (confidence {b['confidence']:.2f}) {b.get('note') or ''}"
        )
    return f"Adjudicate these {len(items)} items.\n\n" + "\n\n".join(blocks)


def _one_line(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip()


# --------------------------------------------------------------------------------------
# Command, output parsing and validation
# --------------------------------------------------------------------------------------


def build_command(
    protocol: dict[str, Any], role: str, system_prompt: str, schema: dict[str, Any] | None
) -> list[str]:
    cli = protocol["labeling"]["cli"]
    cfg = protocol["labeling"][role]
    binary = os.environ.get("CLAUDE_BIN") or cli["binary"]
    cmd = [binary, "-p", "--model", cfg["model"], "--effort", cfg["effort"]]
    cmd += ["--system-prompt", system_prompt]
    cmd += [str(x) for x in cli.get("extra_flags", [])]
    if cli.get("max_budget_usd_per_call"):
        cmd += ["--max-budget-usd", str(cli["max_budget_usd_per_call"])]
    if schema is not None and cli.get("use_json_schema", True):
        cmd += ["--json-schema", json.dumps(schema, separators=(",", ":"))]
    if "--fallback-model" in cmd:
        raise ValueError("A fallback model would break the one-model protocol")
    return cmd


INFRA_PATTERNS = re.compile(
    r"rate.?limit|usage limit|session limit|hit your|overloaded|\b(?:429|502|503|529)\b"
    r"|timed? ?out|ECONNRESET|ETIMEDOUT"
    r"|network|connection (?:error|refused|reset)|socket hang up|temporarily unavailable",
    re.I,
)
USAGE_LIMIT = re.compile(
    r"usage limit|session limit|hit your \w+ limit|limit reached|resets? at", re.I
)


@dataclass
class CallResult:
    ok_json: bool
    is_error: bool
    payload: dict[str, Any] | None
    result_text: str
    models: list[str]
    cost_usd: float | None
    duration_ms: int | None
    session_id: str | None
    error: str
    raw: dict[str, Any] = field(default_factory=dict)


def _parse_json_text(text: str) -> dict[str, Any] | None:
    s = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", s, re.S)
    if fence:
        s = fence.group(1)
    else:
        start, end = s.find("{"), s.rfind("}")
        if start == -1 or end <= start:
            return None
        s = s[start : end + 1]
    try:
        out = json.loads(s)
    except json.JSONDecodeError:
        return None
    return out if isinstance(out, dict) else None


def parse_cli_output(stdout: str) -> CallResult:
    """Parse the JSON that `claude -p --output-format json` prints."""
    try:
        raw = json.loads(stdout)
    except (json.JSONDecodeError, TypeError):
        return CallResult(False, True, None, stdout or "", [], None, None, None, "stdout not JSON")
    if isinstance(raw, list):  # stream form: take the final result message
        results = [m for m in raw if isinstance(m, dict) and m.get("type") == "result"]
        raw = results[-1] if results else {}
    result_text = str(raw.get("result") or "")
    payload = raw.get("structured_output")
    if not isinstance(payload, dict):
        payload = _parse_json_text(result_text) if result_text else None
    models = sorted((raw.get("modelUsage") or {}).keys())
    is_error = bool(raw.get("is_error")) or str(raw.get("subtype", "success")) != "success"
    error = result_text if is_error else ""
    return CallResult(
        ok_json=True,
        is_error=is_error,
        payload=payload,
        result_text=result_text,
        models=models,
        cost_usd=raw.get("total_cost_usd"),
        duration_ms=raw.get("duration_ms"),
        session_id=raw.get("session_id"),
        error=error,
        raw=raw,
    )


def model_matches(requested: str, used: list[str]) -> bool:
    """True when the requested model answered (usage keys may carry a suffix such as [1m])."""
    return any(m == requested or m.startswith(requested + "[") for m in used)


def validate_records(
    payload: dict[str, Any] | None,
    expected_ids: list[str],
    codes: list[str],
    key: str = "labels",
    require_unresolved: bool = False,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Check one batch's output. Returns (records, errors); records only when errors is empty."""
    if not isinstance(payload, dict) or not isinstance(payload.get(key), list):
        return [], [f"no '{key}' list in the output"]
    errors: list[str] = []
    seen: dict[str, dict[str, Any]] = {}
    expected = set(expected_ids)
    code_set = set(codes)
    for rec in payload[key]:
        if not isinstance(rec, dict):
            errors.append("an entry is not an object")
            continue
        rid = str(rec.get("id", "")).strip()
        if rid not in expected:
            errors.append(f"unexpected id {rid!r}")
            continue
        if rid in seen:
            errors.append(f"duplicate id {rid}")
            continue
        code = str(rec.get("code", "")).strip().upper()
        if code not in code_set:
            errors.append(f"id {rid}: invalid code {rec.get('code')!r}")
        conf = rec.get("confidence")
        if not isinstance(conf, int | float) or isinstance(conf, bool) or not 0 <= conf <= 1:
            errors.append(f"id {rid}: invalid confidence {conf!r}")
        if require_unresolved and not isinstance(rec.get("unresolved"), bool):
            errors.append(f"id {rid}: missing unresolved flag")
        out = {"id": rid, "code": code, "confidence": conf, "note": str(rec.get("note") or "")}
        if require_unresolved:
            out["unresolved"] = rec.get("unresolved")
        seen[rid] = out
    missing = [i for i in expected_ids if i not in seen]
    if missing:
        errors.append(f"{len(missing)} ids missing (first: {missing[:5]})")
    return ([seen[i] for i in expected_ids] if not errors else []), errors


# --------------------------------------------------------------------------------------
# Running batches
# --------------------------------------------------------------------------------------

Runner = Callable[[list[str], str, Path, int], tuple[int, str, str]]


# Variables that would send the calls to API billing or a cloud provider instead of the
# signed-in Claude subscription (decision of 24 Nov 2026: the labeling runs on the subscription).
NON_SUBSCRIPTION_ENV = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
)


def call_env(environ: dict[str, str] | None = None) -> dict[str, str]:
    """The environment for each `claude` process. In print mode an ANTHROPIC_API_KEY overrides
    the signed-in subscription, so it and the other non-subscription variables are removed
    unless KEEP_ANTHROPIC_API_KEY=1. CLAUDECODE is removed so the call is not treated as
    nested in this session."""
    environ = dict(os.environ if environ is None else environ)
    drop = {"CLAUDECODE"}
    if environ.get("KEEP_ANTHROPIC_API_KEY") != "1":
        drop.update(NON_SUBSCRIPTION_ENV)
    return {k: v for k, v in environ.items() if k not in drop}


@dataclass
class AuthCheck:
    ok: bool | None  # True: subscription sign-in; False: refuse; None: could not tell
    reason: str
    recorded: dict[str, Any]  # method, provider and plan only: no e-mail or organization


def interpret_auth_status(returncode: int, stdout: str) -> AuthCheck:
    """Read `claude auth status` (JSON) and decide whether the calls will use the subscription."""
    data = _parse_json_text(stdout or "")
    if data is None:
        if returncode != 0:
            return AuthCheck(False, "not signed in (`claude auth status` failed)", {})
        text = (stdout or "").casefold()
        if "claude.ai" in text:
            return AuthCheck(True, "signed in with claude.ai", {"text": "claude.ai"})
        return AuthCheck(None, "could not read `claude auth status`", {})
    rec = {
        k: data.get(k)
        for k in ("loggedIn", "authMethod", "apiProvider", "subscriptionType")
        if k in data
    }
    if data.get("loggedIn") is False or returncode != 0:
        return AuthCheck(False, "not signed in", rec)
    method = str(data.get("authMethod") or "").casefold()
    provider = str(data.get("apiProvider") or "").casefold()
    if provider and provider not in {"firstparty", "first_party", "anthropic"}:
        return AuthCheck(False, f"calls would go to the provider {data['apiProvider']!r}", rec)
    if "api" in method or "console" in method:
        return AuthCheck(False, f"signed in with {data['authMethod']!r}, not the subscription", rec)
    if "claude.ai" in method or "oauth" in method:
        return AuthCheck(True, f"signed in with {data['authMethod']}", rec)
    return AuthCheck(None, f"unrecognized sign-in method {data.get('authMethod')!r}", rec)


def check_auth(binary: str, timeout: int = 60) -> AuthCheck:
    """Run `claude auth status` with the same environment as the labeling calls."""
    try:
        p = subprocess.run(
            [binary, "auth", "status"],
            capture_output=True,
            text=True,
            env=call_env(),
            timeout=timeout,
        )
    except FileNotFoundError:
        return AuthCheck(False, f"Claude Code CLI not found ({binary!r}); install it first", {})
    except subprocess.TimeoutExpired:
        return AuthCheck(None, "`claude auth status` timed out", {})
    return interpret_auth_status(p.returncode, p.stdout)


def subprocess_runner(cmd: list[str], stdin: str, cwd: Path, timeout: int) -> tuple[int, str, str]:
    """Run one call, with the environment from `call_env`."""
    env = call_env()
    try:
        p = subprocess.run(
            cmd,
            input=stdin,
            capture_output=True,
            text=True,
            cwd=cwd,
            env=env,
            timeout=timeout,
        )
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        return -9, e.stdout or "", f"timed out after {timeout} s"
    except FileNotFoundError as e:
        return -127, "", f"CLI not found: {e}"


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass
class StageSpec:
    """One stage of a run: pass1, pass2 or adjudication."""

    name: str
    role: str  # "labeler" or "adjudicator"
    stage_dir: Path
    key: str  # "labels" or "decisions"
    render: Callable[[list[dict[str, Any]]], str]
    schema: dict[str, Any]
    require_unresolved: bool = False


class RunPaused(Exception):
    pass


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def stage_status(stage_dir: Path) -> dict[str, str]:
    """batch_id -> "done" | "failed" | "pending", from the files on disk."""
    out: dict[str, str] = {}
    for b in sorted((stage_dir / "batches").glob("*.json")):
        bid = b.stem
        if (stage_dir / "labels" / f"{bid}.json").exists():
            out[bid] = "done"
        elif (stage_dir / "failed" / f"{bid}.json").exists():
            out[bid] = "failed"
        else:
            out[bid] = "pending"
    return out


def run_stage(
    protocol: dict[str, Any],
    spec: StageSpec,
    *,
    workers: int | None = None,
    retry_failed: bool = False,
    limit: int | None = None,
    runner: Runner = subprocess_runner,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Run every pending batch of one stage. Safe to stop and re-run: done batches are kept."""
    lab = protocol["labeling"]
    codes = protocol["codebook"]["codes"]
    system_prompt = render_system_prompt(protocol, spec.role)
    cmd = build_command(protocol, spec.role, system_prompt, spec.schema)
    requested = lab[spec.role]["model"]
    timeout = int(lab["cli"].get("timeout_seconds", 1800))
    max_attempts = int(lab["retry"]["max_output_attempts"])
    waits = list(lab["infra_retry"]["waits_seconds"])
    pause_share = float(lab["retry"]["pause_if_share_failing_twice_exceeds"])
    cwd = spec.stage_dir / "_empty_cwd"
    cwd.mkdir(parents=True, exist_ok=True)

    status = stage_status(spec.stage_dir)
    todo = [b for b, s in status.items() if s == "pending" or (retry_failed and s == "failed")]
    if limit is not None:
        todo = todo[:limit]
    n_total = len(status)
    lock = threading.Lock()
    paused = threading.Event()
    counters = {"failed_twice": sum(1 for s in status.values() if s == "failed")}
    if retry_failed:
        counters["failed_twice"] = 0
    log_path = spec.stage_dir / "log.jsonl"

    def append_log(entry: dict[str, Any]) -> None:
        with lock, log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def one(batch_id: str) -> str:
        batch = json.loads((spec.stage_dir / "batches" / f"{batch_id}.json").read_text())
        items = batch["items"]
        message = spec.render(items)
        expected = [it["id"] for it in items]
        prior = len(list((spec.stage_dir / "attempts").glob(f"{batch_id}.a*.stdout.json")))
        output_failures = 0
        attempt = prior
        infra_waits = 0
        while output_failures < max_attempts:
            if paused.is_set():
                return "skipped"
            attempt += 1
            stem = spec.stage_dir / "attempts" / f"{batch_id}.a{attempt}"
            stem.parent.mkdir(parents=True, exist_ok=True)
            started = now()
            t0 = time.monotonic()
            code, out, err = runner(cmd, message, cwd, timeout)
            elapsed = round(time.monotonic() - t0, 1)
            Path(f"{stem}.stdout.json").write_text(out, encoding="utf-8")
            Path(f"{stem}.stderr.txt").write_text(err, encoding="utf-8")
            res = parse_cli_output(out)
            entry = {
                "batch_id": batch_id,
                "attempt": attempt,
                "started_at": started,
                "elapsed_s": elapsed,
                "exit_code": code,
                "model_requested": requested,
                "models_used": res.models,
                "cost_usd": res.cost_usd,
                "duration_ms": res.duration_ms,
                "session_id": res.session_id,
                "n_items": len(items),
                "prompt_sha256": sha256_text(system_prompt),
                "message_sha256": sha256_text(message),
            }
            problem = res.error or (err if code != 0 else "")
            if (not res.ok_json or res.is_error or code != 0) and INFRA_PATTERNS.search(
                f"{problem} {err} {out[:2000]}"
            ):
                entry["status"] = "infra_error"
                entry["errors"] = [problem[:500]]
                append_log(entry)
                if USAGE_LIMIT.search(f"{problem} {err} {out[:2000]}"):
                    paused.set()
                    log(f"[{spec.name}] usage limit reached at {batch_id}: pausing the run")
                    return "paused"
                if infra_waits >= len(waits):
                    paused.set()
                    log(f"[{spec.name}] repeated infrastructure errors at {batch_id}: pausing")
                    return "paused"
                sleep(waits[infra_waits])
                infra_waits += 1
                continue
            errors: list[str] = []
            if not res.ok_json:
                errors.append("output was not the CLI's JSON (see stdout/stderr files)")
            elif res.is_error:
                errors.append(f"CLI reported an error: {res.error[:300]}")
            if res.ok_json and res.models and not model_matches(requested, res.models):
                errors.append(f"model mismatch: requested {requested}, used {res.models}")
            records, verrs = validate_records(
                res.payload, expected, codes, spec.key, spec.require_unresolved
            )
            errors += verrs if not errors else []
            if not errors:
                by_id = {it["id"]: it for it in items}
                labelled = [
                    {**r, "unit_id": by_id[r["id"]]["unit_id"], "batch_id": batch_id}
                    for r in records
                ]
                _write_json(
                    spec.stage_dir / "labels" / f"{batch_id}.json",
                    {
                        "batch_id": batch_id,
                        "attempt": attempt,
                        "model_requested": requested,
                        "models_used": res.models,
                        "labeled_at": started,
                        "records": labelled,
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
        _write_json(
            spec.stage_dir / "failed" / f"{batch_id}.json",
            {"batch_id": batch_id, "failed_at": now(), "attempts": attempt},
        )
        with lock:
            counters["failed_twice"] += 1
            if n_total and counters["failed_twice"] / n_total > pause_share:
                paused.set()
                log(
                    f"[{spec.name}] {counters['failed_twice']} of {n_total} batches failed twice "
                    f"(more than {pause_share:.0%}): pausing for review"
                )
        return "failed"

    results: dict[str, int] = {}
    n_workers = int(workers or lab.get("concurrency", 4))
    log(f"[{spec.name}] {len(todo)} batches to run of {n_total}, {n_workers} at a time")
    with ThreadPoolExecutor(max_workers=n_workers) as ex:
        futures = {ex.submit(one, b): b for b in todo}
        for i, fut in enumerate(as_completed(futures), 1):
            r = fut.result()
            results[r] = results.get(r, 0) + 1
            log(f"[{spec.name}] {i}/{len(todo)} {futures[fut]}: {r}")
    summary = {"stage": spec.name, "ran": len(todo), **results, "paused": paused.is_set()}
    summary["status_after"] = _count(stage_status(spec.stage_dir).values())
    return summary


def _count(values: Iterable[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return out


# --------------------------------------------------------------------------------------
# Agreement
# --------------------------------------------------------------------------------------


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (centre - half, centre + half)


def cohen_kappa(a: list[str], b: list[str]) -> float:
    if len(a) != len(b) or not a:
        raise ValueError("need two equal, non-empty label lists")
    n = len(a)
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    cats = set(a) | set(b)
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def bootstrap_kappa_ci(
    a: list[str], b: list[str], n_boot: int = 1000, seed: int = 7
) -> tuple[float, float]:
    rng = random.Random(seed)
    n = len(a)
    vals = []
    for _ in range(n_boot):
        idx = [rng.randrange(n) for _ in range(n)]
        aa, bb = [a[i] for i in idx], [b[i] for i in idx]
        try:
            vals.append(cohen_kappa(aa, bb))
        except ValueError:
            continue
    vals.sort()
    lo = vals[int(0.025 * len(vals))]
    hi = vals[min(len(vals) - 1, int(0.975 * len(vals)))]
    return (lo, hi)


def needs_adjudication(
    code1: str, conf1: float, code2: str, conf2: float, threshold: float
) -> bool:
    return code1 != code2 or min(conf1, conf2) < threshold
