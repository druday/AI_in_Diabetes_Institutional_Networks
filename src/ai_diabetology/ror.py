"""Plan step L3: match labeling units to institutions in the Research Organization Registry (ROR).

A small client for the ROR v2 API and a parser from its responses to one match row per unit.

- `RateLimiter` sends no more than the configured number of requests in any sliding window.
  `RateLimiter.preload` seeds it with the sends of the archive's last window, so a run resumed
  straight after a stop cannot exceed the limit.
- `RorClient.fetch` retries 429, 5xx, network errors and a 200 without a JSON object, with
  backoff (a Retry-After header wins), sends the client ID header only when one is given, and
  archives every attempt.
- `Archive` appends one JSON line per attempt. The client ID travels only as a request header;
  a line that holds it is refused, never edited. Request headers are never archived.
- An answer is final when it is a 200 with a JSON object, or a 4xx that is not retried (400, 404,
  414 ...): the same text or ID gets the same answer, so it is never sent again.
- `run_requests` skips keys with a final answer and never sends a key twice in one run, so a
  stopped run resumes where it stopped. Only keys never tried before count toward the stop after
  repeated failures, so keys that keep failing cannot block a resume.
- `parse_affiliation` accepts only the item ROR marks chosen; otherwise the top candidate is
  recorded and the unit is unresolved.
- `follow_successor` and `top_parent` walk ROR relationships with a cycle guard;
  `needed_records` lists the records still to fetch for those walks.
- `build_matches` turns the archive into the match table, with direct matches from ROR IDs
  found in the strings (plan L2).

The network layer is an `httpx.Client` passed in, so tests use `httpx.MockTransport`. Nothing
here reads `.env`; the client ID comes from the environment variable named in the config.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from ai_diabetology.units_v2 import EMAIL

ROR_ID = re.compile(r"^0[a-z0-9]{6}[0-9]{2}$")
ROR_PREFIX = re.compile(r"^(?:https?://)?(?:www\.)?ror\.org/", re.IGNORECASE)
STATUSES = ("matched", "unresolved", "no_candidates", "error")
NEVER_FINAL = frozenset({408, 429})  # timeouts and rate limits are never a final answer
DEFAULT_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
CLIENT_ID = re.compile(r"^[A-Za-z0-9._-]{8,128}$")
DIRECT_TYPE = "DIRECT ROR ID"
KEPT_HEADERS = (
    "date",
    "content-type",
    "retry-after",
    "x-ratelimit-limit",
    "x-ratelimit-remaining",
    "x-ratelimit-reset",
)
_EMAIL = re.compile(EMAIL)

MATCH_COLUMNS = [
    "unit_id",
    "status",
    "source",
    "ror_id",
    "ror_name",
    "country_code",
    "country_name",
    "subdivision_code",
    "subdivision_name",
    "city",
    "types",
    "record_status",
    "chosen_score",
    "matching_type",
    "substring",
    "n_items",
    "top_candidate_id",
    "top_candidate_name",
    "top_candidate_score",
    "runner_up_id",
    "runner_up_name",
    "runner_up_score",
    "parent_ids",
    "matched_ror_id",
    "matched_record_status",
    "successor_rule",
    "top_parent_id",
    "top_parent_name",
    "top_parent_rule",
    "direct_ror_id",
    "direct_rule",
    "affiliation_status",
    "affiliation_ror_id",
    "normalized_name",
    "unmatched",
    "error",
    "problem",
]
_NUMERIC = {"chosen_score", "top_candidate_score", "runner_up_score"}


def short_id(value: Any) -> str:
    """The nine-character ROR ID from any accepted form ("https://ror.org/05vspf741",
    "ror.org/05vspf741", "05vspf741"); "" when it is not one."""
    if not isinstance(value, str):
        return ""
    s = ROR_PREFIX.sub("", value.strip()).strip("/").lower()
    return s if ROR_ID.match(s) else ""


def settings_sha(cfg: Any) -> str:
    """The hash of a settings block, as in scripts/revision (recorded at the draw, re-checked)."""
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()


def has_email(text: str) -> bool:
    return bool(_EMAIL.search(text or ""))


def direct_id(value: Any) -> str:
    """The one ROR ID a unit carries in its text (units.ror_ids_in_text, "|"-joined), or "".
    Raises ValueError on a value with more than one ID or one that is not a ROR ID, so no ID
    is dropped without notice."""
    if value is None or (isinstance(value, float) and value != value):
        return ""
    parts = [x.strip() for x in str(value).split("|") if x.strip()]
    if not parts:
        return ""
    if len(parts) > 1:
        raise ValueError(f"{len(parts)} ROR IDs in one unit's text; the direct rule takes one.")
    rid = short_id(parts[0])
    if not rid:
        raise ValueError(f"Not a ROR ID: {parts[0]!r}.")
    return rid


def check_client_id(value: str | None) -> str | None:
    """The client ID if it has a plausible form (8-128 letters, digits, '.', '_' or '-'), None
    if unset. Never echoes the value: a short or odd one could match ordinary text or need JSON
    escaping, so the archive check could miss it or refuse good lines."""
    if not value:
        return None
    if not CLIENT_ID.match(value):
        raise ValueError(
            "The client ID must be 8-128 letters, digits, '.', '_' or '-' (value not shown)."
        )
    return value


# --------------------------------------------------------------------------------------
# Rate limit and retries
# --------------------------------------------------------------------------------------


class RateLimiter:
    """At most `max_requests` sends in any window of `window_seconds` (sliding window)."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_requests < 1 or window_seconds <= 0:
            raise ValueError("The rate limit needs at least one request in a positive window.")
        self.max_requests = int(max_requests)
        self.window = float(window_seconds)
        self.clock = clock
        self.sleep = sleep
        self.sent: deque[float] = deque()

    def preload(self, ages: Iterable[float]) -> None:
        """Count earlier sends, given as seconds ago, as if this limiter had made them."""
        now = self.clock()
        stamps = sorted(now - float(a) for a in ages if 0 <= float(a) < self.window)
        self.sent = deque(sorted([*self.sent, *stamps]))

    def wait(self) -> float:
        """Block until one more request fits, record it, and return the seconds waited."""
        waited = 0.0
        while True:
            now = self.clock()
            while self.sent and now - self.sent[0] >= self.window:
                self.sent.popleft()
            if len(self.sent) < self.max_requests:
                self.sent.append(now)
                return waited
            # at least a microsecond, so float rounding can never leave it waiting for zero
            pause = max(self.sent[0] + self.window - now, 1e-6)
            self.sleep(pause)
            waited += pause


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 5
    retry_status: frozenset[int] = DEFAULT_RETRY_STATUS
    retry_network_errors: bool = True
    backoff_base_seconds: float = 2.0
    backoff_max_seconds: float = 120.0
    honor_retry_after: bool = True
    retry_after_max_seconds: float = 300.0

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> RetryPolicy:
        return cls(
            max_attempts=int(cfg["max_attempts"]),
            retry_status=frozenset(int(s) for s in cfg["retry_status"]),
            retry_network_errors=bool(cfg["retry_network_errors"]),
            backoff_base_seconds=float(cfg["backoff_base_seconds"]),
            backoff_max_seconds=float(cfg["backoff_max_seconds"]),
            honor_retry_after=bool(cfg["honor_retry_after"]),
            retry_after_max_seconds=float(cfg["retry_after_max_seconds"]),
        )

    def backoff(self, attempt: int, retry_after: str | None = None) -> float:
        """Seconds to wait after a failed attempt (1-based): Retry-After in seconds if given and
        honored, else base * 2^(attempt - 1), capped."""
        if self.honor_retry_after and retry_after:
            try:
                return min(max(float(retry_after), 0.0), self.retry_after_max_seconds)
            except ValueError:
                pass
        return min(self.backoff_base_seconds * 2 ** (attempt - 1), self.backoff_max_seconds)


# --------------------------------------------------------------------------------------
# Archive
# --------------------------------------------------------------------------------------


class SecretInLine(ValueError):
    """A line to archive holds the client ID."""


class Archive:
    """Append-only JSONL archive, one line per attempt. The client ID is never put in a line
    (it travels only as a header); a line that holds a secret given here is refused, so it can
    never reach the file. `stamp` fields (the run-start id) are added to every line."""

    def __init__(
        self,
        path: Path,
        secrets: Iterable[str | None] = (),
        stamp: Mapping[str, Any] | None = None,
    ) -> None:
        self.path = Path(path)
        self._secrets = [s for s in secrets if s]
        self._stamp = dict(stamp or {})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and self.path.stat().st_size:
            with self.path.open("rb") as f:
                f.seek(-1, os.SEEK_END)
                last = f.read(1)
            if last != b"\n":  # a line cut by a crash stands alone; readers skip it
                with self.path.open("a", encoding="utf-8") as f:
                    f.write("\n")

    def append(self, line: Mapping[str, Any]) -> None:
        text = json.dumps({**line, **self._stamp}, ensure_ascii=False, sort_keys=True, default=str)
        if any(s in text for s in self._secrets):
            raise SecretInLine("A line to archive holds the client ID. Nothing was written.")
        with self.path.open("a", encoding="utf-8") as f:
            f.write(text + "\n")
            f.flush()
            os.fsync(f.fileno())


def read_archive(path: Path) -> tuple[list[dict[str, Any]], int]:
    """Every archived line in order, and the number of lines that did not parse."""
    path = Path(path)
    if not path.exists():
        return [], 0
    lines, bad = [], 0
    with path.open(encoding="utf-8") as f:
        for raw in f:
            raw = raw.strip()
            if not raw:
                continue
            try:
                lines.append(json.loads(raw))
            except json.JSONDecodeError:
                bad += 1
    return lines, bad


def is_ok(line: Mapping[str, Any]) -> bool:
    return line.get("status_code") == 200 and isinstance(line.get("body"), dict)


def is_final(line: Mapping[str, Any], retry_status: Iterable[int] = DEFAULT_RETRY_STATUS) -> bool:
    """A final answer: a 200 with a JSON object, or a 4xx that is not retried (400, 404, 414 ...).
    Sending the same text or ID again gets the same answer, so it is never re-sent."""
    if is_ok(line):
        return True
    code = line.get("status_code")
    return (
        isinstance(code, int)
        and 400 <= code < 500
        and code not in set(retry_status)
        and code not in NEVER_FINAL
    )


def answered_keys(
    lines: Iterable[Mapping[str, Any]],
    kind: str,
    retry_status: Iterable[int] = DEFAULT_RETRY_STATUS,
) -> set[str]:
    """Keys of `kind` with a final answer in the archive (see is_final)."""
    retry = set(retry_status)
    return {
        str(line.get("key")) for line in lines if line.get("kind") == kind and is_final(line, retry)
    }


def tried_keys(lines: Iterable[Mapping[str, Any]], kind: str) -> set[str]:
    """Keys of `kind` with any line in the archive (sent, or archived as not sent)."""
    return {str(line.get("key")) for line in lines if line.get("kind") == kind}


def recent_send_ages(
    lines: Iterable[Mapping[str, Any]], window_seconds: float, now: datetime | None = None
) -> list[float]:
    """Seconds since each archived send of the last window (for RateLimiter.preload)."""
    now = datetime.now(UTC) if now is None else now
    ages = []
    for line in lines:
        if int(line.get("attempt") or 0) < 1 or not line.get("sent_at"):
            continue
        try:
            age = (now - datetime.fromisoformat(str(line["sent_at"]))).total_seconds()
        except (TypeError, ValueError):
            continue
        if 0 <= age < window_seconds:
            ages.append(age)
    return ages


# --------------------------------------------------------------------------------------
# Client
# --------------------------------------------------------------------------------------


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


@dataclass
class RorClient:
    http: httpx.Client
    base_url: str
    archive: Archive
    limiter: RateLimiter
    retry: RetryPolicy = field(default_factory=RetryPolicy)
    strategy: str | None = "single_search"
    client_id: str | None = None
    client_id_header: str = "Client-Id"
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], str] = _utc_now
    timer: Callable[[], float] = time.perf_counter

    def affiliation_url(self, text: str) -> str:
        url = f"{self.base_url.rstrip('/')}/organizations?affiliation={quote(text, safe='')}"
        return url + (f"&{self.strategy}" if self.strategy else "")

    def record_url(self, ror_id: str) -> str:
        return f"{self.base_url.rstrip('/')}/organizations/{ror_id}"

    def fetch(self, kind: str, key: str, url: str) -> dict[str, Any]:
        """Send one GET with retries. Every attempt is archived; returns the last line."""
        headers = {self.client_id_header: self.client_id} if self.client_id else {}
        line: dict[str, Any] = {}
        for attempt in range(1, self.retry.max_attempts + 1):
            self.limiter.wait()
            line = {"kind": kind, "key": key, "url": url, "sent_at": self.now(), "attempt": attempt}
            t0 = self.timer()
            retry_after = None
            try:
                resp = self.http.get(url, headers=headers)
            except httpx.HTTPError as e:  # network: timeouts, refused or dropped connections
                line.update(
                    status_code=None,
                    elapsed_s=round(self.timer() - t0, 3),
                    error=f"{type(e).__name__}",
                    headers={},
                    body=None,
                )
                retryable = self.retry.retry_network_errors
            else:
                try:
                    body: Any = resp.json()
                except ValueError:
                    body = resp.text
                kept = {h: resp.headers[h] for h in KEPT_HEADERS if h in resp.headers}
                retry_after = resp.headers.get("retry-after")
                code = resp.status_code
                bad_body = code == 200 and not isinstance(body, dict)
                line.update(
                    status_code=code,
                    elapsed_s=round(self.timer() - t0, 3),
                    error=(
                        "HTTP 200 without a JSON object"
                        if bad_body
                        else None
                        if code == 200
                        else f"HTTP {code}"
                    ),
                    headers=kept,
                    body=body,
                )
                # a 200 whose body is not a JSON object (a proxy page) is treated as transient
                retryable = code in self.retry.retry_status or bad_body
            self.archive.append(line)
            if is_ok(line) or not retryable or attempt == self.retry.max_attempts:
                return line
            self.sleep(self.retry.backoff(attempt, retry_after))
        return line


@dataclass
class RunStats:
    sent: int = 0
    skipped: int = 0
    ok: int = 0  # a proper answer: 200, or a status in `proper` (404 for records)
    final_errors: int = 0  # a final 4xx that is not a proper answer (400, 414 ...)
    failed: int = 0  # no final answer (retryable failure, network error, not sent)
    failed_again: int = 0  # of those, keys that had failed in an earlier run
    stopped: bool = False


def run_requests(
    client: RorClient,
    jobs: Iterable[tuple[str, str, str | None]],
    answered: set[str],
    stop_after_consecutive_failures: int = 5,
    tried: set[str] | None = None,
    proper: Iterable[int] = (200,),
) -> RunStats:
    """Send each job (kind, key, url) whose key has no final answer yet, once per run. A url of
    None means the job must not be sent (an e-mail address in the text); it is archived as not
    sent, once. Stops after the given number of keys in a row that got no proper answer, counting
    only keys never tried before (`tried`): those test whether the service answers, while keys
    that failed before are retried without blocking the rest of a resumed run."""
    tried = set() if tried is None else tried
    proper = set(proper)
    stats, seen, in_a_row = RunStats(), set(), 0
    for kind, key, url in jobs:
        if key in answered or key in seen:
            stats.skipped += 1
            continue
        seen.add(key)
        if url is None:
            stats.failed += 1
            if key in tried:  # archived as not sent already
                stats.failed_again += 1
                continue
            client.archive.append(
                {
                    "kind": kind,
                    "key": key,
                    "url": None,
                    "sent_at": client.now(),
                    "attempt": 0,
                    "status_code": None,
                    "error": "not sent: e-mail address in the text",
                    "headers": {},
                    "body": None,
                }
            )
            continue
        line = client.fetch(kind, key, url)
        stats.sent += 1
        if is_ok(line) or line.get("status_code") in proper:
            stats.ok += 1
            in_a_row = 0
            continue
        if is_final(line, client.retry.retry_status):
            stats.final_errors += 1
        else:
            stats.failed += 1
            if key in tried:
                stats.failed_again += 1
        if key not in tried:
            in_a_row += 1
            if in_a_row >= stop_after_consecutive_failures:
                stats.stopped = True
                break
    return stats


def affiliation_jobs(
    client: RorClient, units: Iterable[tuple[str, str]], never_send_email: bool = True
) -> Iterable[tuple[str, str, str | None]]:
    for unit_id, text in units:
        blocked = never_send_email and has_email(text)
        yield "affiliation", unit_id, None if blocked else client.affiliation_url(text)


def record_jobs(client: RorClient, ror_ids: Iterable[str]) -> Iterable[tuple[str, str, str]]:
    for rid in sorted(set(ror_ids)):
        yield "record", rid, client.record_url(rid)


# --------------------------------------------------------------------------------------
# Records and relationships
# --------------------------------------------------------------------------------------


def _related(org: Mapping[str, Any], kind: str) -> list[str]:
    ids = {short_id(r.get("id")) for r in org.get("relationships") or [] if r.get("type") == kind}
    return sorted(ids - {""})


def org_fields(org: Mapping[str, Any]) -> dict[str, Any]:
    """The fields L3 stores from one ROR v2 record."""
    names = org.get("names") or []
    display = next(
        (n.get("value", "") for n in names if "ror_display" in (n.get("types") or [])), ""
    )
    locations = org.get("locations") or []
    geo = (locations[0].get("geonames_details") or {}) if locations else {}
    modified = ((org.get("admin") or {}).get("last_modified") or {}).get("date", "")
    return {
        "ror_id": short_id(org.get("id")),
        "ror_name": display,
        "country_code": geo.get("country_code") or "",
        "country_name": geo.get("country_name") or "",
        "subdivision_code": geo.get("country_subdivision_code") or "",
        "subdivision_name": geo.get("country_subdivision_name") or "",
        "city": geo.get("name") or "",
        "types": "|".join(sorted(org.get("types") or [])),
        "record_status": org.get("status") or "",
        "parent_ids": "|".join(_related(org, "parent")),
        "last_modified": modified,
    }


def record_cache(lines: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Every ROR record seen in successful responses, by short ID. Records fetched by ID win
    over the copies inside affiliation results; within a kind the latest wins."""
    from_items: dict[str, dict[str, Any]] = {}
    from_records: dict[str, dict[str, Any]] = {}
    for line in lines:
        if not is_ok(line):
            continue
        body = line["body"]
        if line.get("kind") == "affiliation":
            for item in body.get("items") or []:
                org = item.get("organization") or {}
                rid = short_id(org.get("id"))
                if rid:
                    from_items[rid] = org
        elif line.get("kind") == "record":
            rid = short_id(body.get("id"))
            if rid:
                from_records[rid] = body
    return from_items | from_records


def follow_successor(ror_id: str, cache: Mapping[str, Mapping[str, Any]]) -> tuple[str, str]:
    """Rule r4: an inactive or withdrawn record goes to its successor where ROR gives exactly
    one, step by step. Returns (id, rule): rule is active, followed, no successor, several
    successors, cycle or missing record; the id is the original unless the rule is followed."""
    cur, seen = ror_id, {ror_id}
    while True:
        org = cache.get(cur)
        if org is None:
            return ror_id, "missing record"
        if org.get("status") == "active":
            return (ror_id, "active") if cur == ror_id else (cur, "followed")
        succ = _related(org, "successor")
        if not succ:
            return ror_id, "no successor"
        if len(succ) > 1:
            return ror_id, "several successors"
        if succ[0] in seen:
            return ror_id, "cycle"
        seen.add(succ[0])
        cur = succ[0]


def top_parent(ror_id: str, cache: Mapping[str, Mapping[str, Any]]) -> tuple[str, str]:
    """Rule r3: walk parent links to the top. Returns (id, rule): rule self (no parent),
    followed, several parents (stops at the last record with one parent path), cycle (returns
    the start) or missing record (stops at the last record held)."""
    prev, cur, seen = ror_id, ror_id, {ror_id}
    while True:
        org = cache.get(cur)
        if org is None:
            return prev, "missing record"
        parents = _related(org, "parent")
        if not parents:
            return (cur, "self") if cur == ror_id else (cur, "followed")
        if len(parents) > 1:
            return cur, "several parents"
        if parents[0] in seen:
            return ror_id, "cycle"
        seen.add(parents[0])
        prev, cur = cur, parents[0]


def missing_on_walk(start: str, cache: Mapping[str, Mapping[str, Any]], link: str) -> str:
    """The first record the walk from `start` reaches but does not hold, or "". It takes the
    same steps as follow_successor (link "successor") or top_parent (link "parent"): one link at
    a time, and it stops at an active record (successor), at zero or several links, or a cycle."""
    cur, seen = start, {start}
    while True:
        org = cache.get(cur)
        if org is None:
            return cur
        if link == "successor" and org.get("status") == "active":
            return ""
        nxt = _related(org, link)
        if len(nxt) != 1 or nxt[0] in seen:
            return ""
        seen.add(nxt[0])
        cur = nxt[0]


def walk_gaps(start: str, cache: Mapping[str, Mapping[str, Any]]) -> set[str]:
    """Records not held that build_matches needs for `start`: on the successor walk, then on the
    parent walk from where the successor walk ends."""
    gaps = {missing_on_walk(start, cache, "successor")}
    final, _ = follow_successor(start, cache)
    gaps.add(missing_on_walk(final, cache, "parent"))
    return gaps - {""}


def needed_records(
    start_ids: Iterable[str],
    cache: Mapping[str, Mapping[str, Any]],
    unavailable: Iterable[str] = (),
) -> set[str]:
    """Record IDs to fetch next so that every successor and parent walk from start_ids can go on:
    those the walks reach but are not held, less those known unavailable (a final answer). A
    record with several parents or successors ends its walk, so their links are not fetched."""
    need: set[str] = set()
    for s in start_ids:
        if s:
            need |= walk_gaps(s, cache)
    return need - set(unavailable)


# --------------------------------------------------------------------------------------
# Parser and match table
# --------------------------------------------------------------------------------------


def blank_row(unit_id: str) -> dict[str, Any]:
    row: dict[str, Any] = {c: "" for c in MATCH_COLUMNS}
    row.update({c: float("nan") for c in _NUMERIC})
    row.update(unit_id=unit_id, n_items=0, unmatched=True)
    return row


def _score(item: Mapping[str, Any]) -> float:
    try:
        return float(item.get("score"))
    except (TypeError, ValueError):
        return float("nan")


def _rank_key(item: Mapping[str, Any]) -> float:
    s = _score(item)
    return s if s == s else float("-inf")


def parse_affiliation(unit_id: str, body: Any) -> dict[str, Any]:
    """One match row from one affiliation response. Only the item ROR marks chosen is
    accepted; otherwise the top candidate is recorded and the unit is unresolved."""
    row = blank_row(unit_id)
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list):
        row.update(status="error", error="response has no items list")
        return row
    row["n_items"] = len(items)
    chosen = [it for it in items if it.get("chosen") is True]
    ranked = sorted(items, key=_rank_key, reverse=True)  # stable: ROR's order breaks ties
    if len(chosen) > 1:
        row.update(status="error", error=f"{len(chosen)} items marked chosen")
        return row
    if chosen:
        c = chosen[0]
        fields = org_fields(c.get("organization") or {})
        fields.pop("last_modified")
        row.update(fields)
        row.update(
            status="matched",
            source="affiliation",
            chosen_score=_score(c),
            matching_type=c.get("matching_type") or "",
            substring=c.get("substring") or "",
            unmatched=False,
        )
        runner = next((it for it in ranked if it is not c), None)
        if runner is not None:
            org = runner.get("organization") or {}
            row.update(
                runner_up_id=short_id(org.get("id")),
                runner_up_name=org_fields(org)["ror_name"],
                runner_up_score=_score(runner),
            )
        return row
    if items:
        top = ranked[0]
        org = top.get("organization") or {}
        row.update(
            status="unresolved",
            matching_type=top.get("matching_type") or "",
            substring=top.get("substring") or "",
            top_candidate_id=short_id(org.get("id")),
            top_candidate_name=org_fields(org)["ror_name"],
            top_candidate_score=_score(top),
        )
        return row
    row["status"] = "no_candidates"
    return row


def _last_lines(lines: Iterable[Mapping[str, Any]], kind: str) -> dict[str, Mapping[str, Any]]:
    """Per key, the successful line if there is one (the latest), else the latest line."""
    last: dict[str, Mapping[str, Any]] = {}
    for line in lines:
        if line.get("kind") != kind:
            continue
        key = str(line.get("key"))
        if is_ok(line) or not (key in last and is_ok(last[key])):
            last[key] = line
    return last


def _apply_record(row: dict[str, Any], org: Mapping[str, Any]) -> None:
    fields = org_fields(org)
    fields.pop("last_modified")
    row.update(fields)


def _fetch_failure(rec: Mapping[str, Mapping[str, Any]], rid: str) -> str:
    """Why a record is missing: "" when its request got a 404 (the ID does not exist), else the
    failure (the last error, or "no request sent")."""
    line = rec.get(rid)
    if line is None:
        return "no request sent"
    if line.get("status_code") == 404:
        return ""
    return str(line.get("error") or f"HTTP {line.get('status_code')}")


def build_matches(
    units: Iterable[Mapping[str, Any]],
    lines: list[Mapping[str, Any]],
    cache: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """The match table: one row per unit (unit_id, unit_key, ror_ids_in_text) from the archive.
    A ROR ID found in the string wins (direct match); the affiliation result stays beside it.
    Matched records follow rule r4 (successor) and then r3 (top-level parent).

    `problem` names what a failed request left out of a row whose status is not error: a direct
    ID whose record was not fetched, a successor or parent record not fetched (a 404 is an
    answer, not a problem), or a failed affiliation request beside a direct match."""
    cache = record_cache(lines) if cache is None else cache
    aff = _last_lines(lines, "affiliation")
    rec = _last_lines(lines, "record")
    rows = []
    for u in units:
        uid = str(u["unit_id"])
        problems: list[str] = []
        line = aff.get(uid)
        if line is None:
            row = blank_row(uid)
            row.update(status="error", error="no request sent")
        elif is_ok(line):
            row = parse_affiliation(uid, line["body"])
        else:
            row = blank_row(uid)
            code = line.get("status_code")
            row.update(status="error", error=line.get("error") or f"HTTP {code}")
        row["affiliation_status"] = row["status"]
        row["affiliation_ror_id"] = row["ror_id"] if row["status"] == "matched" else ""
        direct = direct_id(u.get("ror_ids_in_text"))
        row["direct_ror_id"] = direct
        if direct:
            if direct in cache:
                aff_error = row["error"]
                _apply_record(row, cache[direct])
                row.update(
                    status="matched",
                    source="direct_ror_id",
                    matching_type=DIRECT_TYPE,
                    chosen_score=float("nan"),
                    substring="",
                    unmatched=False,
                    error=f"affiliation: {aff_error}" if aff_error else "",
                    direct_rule="direct match",
                )
                if aff_error:
                    problems.append(f"affiliation request failed ({aff_error})")
            else:
                why = _fetch_failure(rec, direct)
                if why:
                    row["direct_rule"] = "record not fetched; affiliation result kept"
                    problems.append(f"direct record {direct} not fetched ({why})")
                else:
                    row["direct_rule"] = "id not found; affiliation result kept"
        if row["status"] == "matched":
            row["matched_ror_id"] = row["ror_id"]
            row["matched_record_status"] = row["record_status"]
            final, srule = follow_successor(row["ror_id"], cache)
            if srule == "missing record":
                gap = missing_on_walk(row["ror_id"], cache, "successor")
                why = _fetch_failure(rec, gap)
                srule = f"missing record: {'not fetched' if why else 'not found'}"
                if why:
                    problems.append(f"successor record {gap} not fetched ({why})")
            row["successor_rule"] = srule
            if final != row["ror_id"]:
                _apply_record(row, cache[final])
            top, trule = top_parent(row["ror_id"], cache)
            if trule == "missing record":
                gap = missing_on_walk(row["ror_id"], cache, "parent")
                why = _fetch_failure(rec, gap)
                trule = f"missing record: {'not fetched' if why else 'not found'}"
                if why:
                    problems.append(f"parent record {gap} not fetched ({why})")
            row["top_parent_id"] = top
            row["top_parent_name"] = org_fields(cache[top])["ror_name"] if top in cache else ""
            row["top_parent_rule"] = trule
        row["normalized_name"] = str(u.get("unit_key") or "")
        row["unmatched"] = row["status"] != "matched"
        row["problem"] = "; ".join(problems)
        rows.append(row)
    return rows


def release_check(cache: Mapping[str, Mapping[str, Any]], release_date: str) -> dict[str, Any]:
    """What the received records say about the release the API served: the latest
    admin.last_modified.date and how many records were modified after the expected release."""
    dates = [org_fields(o)["last_modified"] for o in cache.values()]
    dates = [d for d in dates if d]
    after = [d for d in dates if d > str(release_date)]
    return {
        "records_seen": len(cache),
        "latest_last_modified": max(dates) if dates else None,
        "expected_release_date": str(release_date),
        "records_modified_after_release_date": len(after),
    }
