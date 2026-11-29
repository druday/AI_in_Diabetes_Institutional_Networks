"""Plan step L3, the OpenAlex cross-check: works by PubMed ID, and their institutions beside ours.

A small client for the OpenAlex works endpoint, a parser from its archived responses to tables,
and the comparison of OpenAlex's institutions with the institutions of our labeling units.

Client (settings: config/institutions_l3b_v2_1.yaml, block openalex):
- No key and no mailto are sent: no personal address leaves the machine. The User-Agent is the
  generic one in the settings.
- `works_url` asks for up to 100 PubMed IDs with one OR filter (OpenAlex takes at most 100
  values), per_page 100, and a select of id, ids, authorships, institutions_distinct_count.
- The filter key is not documented with certainty (pmid or ids.pmid). `run_fetch` tries the
  candidates in order on the first batch and keeps the first whose answer holds at least one
  work and only works whose ids.pmid is among the PMIDs asked. A candidate is rejected only on a
  deterministic answer (a 4xx that is not retried, or a 200 that fails that check); a transient
  failure stops the run without a verdict. The key in use is read back from the archive on a
  resume, and the archive must never hold two confirmed keys.
- Every attempt is archived (`ror.Archive`, append-only JSONL), with the PMIDs asked, the filter
  key and the verdict of the check. Authorships are archived with an allowlist of fields
  (`AUTHORSHIP_KEPT`): author names, ORCIDs and raw author names are dropped before a line is
  written, so the archive holds no personal names.
- Retries (429, 5xx, network errors, a 200 without a JSON object) with backoff and Retry-After
  (`ror.RetryPolicy`); a sliding-window rate limit (`ror.RateLimiter`), preloaded from the
  archive's last window on a resume.
- Only 400, 404 and 410 (and 414 on a list call) are final answers. 401, 402 and 403 say the
  service refuses this client (access or budget), nothing about the work: the run stops at
  once and the PMID or work stays unanswered, so a fetch can never complete on them.
- Resumable: a PMID is answered once a verified, complete batch that asked it is in the archive
  (found or not found), and is never sent again.
- A batch whose meta.count exceeds the results returned (two works for one PMID pushing it past
  a page) is split in halves and asked again.
- The list view shows only the first 100 authorships, the single-work view up to 5,000. A work
  with 100 authorships listed, or with more distinct institutions counted than listed, is
  fetched again on its own.

Parsing and comparison (pure functions; the script reads and writes the files):
- `join_key` is the normalization that joins OpenAlex's raw affiliation strings to ours within
  one publication: Unicode NFC and space variants, HTML entities, e-mail addresses and the words
  that introduce them removed (the L2 rules of units_v2), whitespace collapsed, case folded,
  leading and trailing spaces and . , ; : stripped. A string that does not join that way joins
  when every unit L2's cleaning makes of it (`units_v2.clean_string`) is a unit of the same
  publication.
- OpenAlex's strings of one publication that share a join_key (with and without an e-mail, or
  spacing variants between authorships) are one string in the comparison (`collapse_variants`).
- `string_basis` says how OpenAlex ties a string to its institutions. Only the exact basis
  (affiliations[] maps it, alike wherever it occurs) enters the headline string rates; the
  authorship-level and ambiguous mappings are reported apart, and a string OpenAlex leaves
  unmapped is not compared.
- `outcome` compares two sets of ROR IDs; `related` asks whether two different ROR institutions
  lie on one hierarchy: OpenAlex's lineage, ROR's parent links in the archived dump (`RorTree`),
  or our top-level parent. Both sides are also rolled up to their top-level ROR parent (rule r3
  on the dump), the institution level of the main-text network.

The network layer is an `httpx.Client` passed in, so tests use `httpx.MockTransport`.
"""

from __future__ import annotations

import hashlib
import html
import re
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
import pandas as pd

from ai_diabetology import units_v2
from ai_diabetology.ror import (
    DEFAULT_RETRY_STATUS,
    KEPT_HEADERS,
    NEVER_FINAL,
    Archive,
    RateLimiter,
    RetryPolicy,
    follow_successor,
    short_id,
    top_parent,
)

FILTER_KEYS = ("pmid", "ids.pmid")  # the documented candidates, tried in this order
SELECT = ("id", "ids", "authorships", "institutions_distinct_count")
MAX_OR_VALUES = 100
PER_PAGE = 100
LIST_AUTHORSHIPS_SHOWN = 100
SINGLE_AUTHORSHIPS_SHOWN = 5000
# Authorship fields kept in the archive; author (name, ORCID) and raw_author_name are dropped.
AUTHORSHIP_KEPT = (
    "author_position",
    "countries",
    "institutions",
    "raw_affiliation_strings",
    "affiliations",
    "is_corresponding",
)
WORK_KEPT = SELECT
KIND_WORKS = "works"
KIND_WORK = "work"
OPENALEX_ID = re.compile(
    r"^(?:https?://(?:api\.)?openalex\.org/)?(?:works/|institutions/)?([WI]\d+)$"
)
PMID_TAIL = re.compile(r"(?:^|/)(\d{1,9})/?$")
LOCAL_ID = re.compile(r"^LOC-[0-9a-f]{10}$")
_EMAIL_RULES = [
    re.compile(p)
    for p in (
        units_v2.EMAIL_INTRO_URL,
        units_v2.EMAIL_INTRO,
        units_v2.EMAIL,
        units_v2.EMAIL_INTRO_TRAILING,
    )
]
EDGE = " .;,:"


# --------------------------------------------------------------------------------------
# Identifiers
# --------------------------------------------------------------------------------------


def pmid_of(value: Any) -> str:
    """The PubMed ID as digits from "https://pubmed.ncbi.nlm.nih.gov/12345678", "12345678" or
    12345678; "" when there is none."""
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, int):
        return str(value) if value > 0 else ""
    m = PMID_TAIL.search(str(value).strip())
    return str(int(m.group(1))) if m and int(m.group(1)) > 0 else ""


def oa_id(value: Any) -> str:
    """The short OpenAlex ID ("W2741809807", "I136199984") from its URL or short form; ""."""
    if not isinstance(value, str):
        return ""
    m = OPENALEX_ID.match(value.strip())
    return m.group(1) if m else ""


def institution_id(value: Any) -> str:
    """An institution ID as the comparison takes it: a ROR ID in its short form, or a local ID
    (LOC- and 10 hex digits); "" for an empty value. Raises ValueError on anything else, so a
    malformed ID is never compared as a different institution."""
    if value is None or (isinstance(value, float) and value != value):
        return ""
    s = str(value).strip()
    if not s:
        return ""
    if LOCAL_ID.match(s):
        return s
    rid = short_id(s)
    if not rid:
        raise ValueError(f"Not a ROR ID or a local ID: {s!r}.")
    return rid


def batch_key(pmids: Iterable[str]) -> str:
    return "b" + hashlib.sha256("|".join(sorted(pmids)).encode()).hexdigest()[:16]


def fetch_order(pmids: Iterable[Any]) -> list[str]:
    """The PMIDs in a fixed pseudo-random order (by the sha256 of each), so a pilot of the first
    N spreads over the years without a seed, and the full run continues in the same order."""
    ids = {pmid_of(p) for p in pmids} - {""}
    return sorted(ids, key=lambda p: (hashlib.sha256(p.encode()).hexdigest(), p))


# --------------------------------------------------------------------------------------
# Redaction and checks
# --------------------------------------------------------------------------------------


def work_pmid(work: Any) -> str:
    """The PubMed ID of a work from its ids.pmid; "" for anything malformed."""
    ids = work.get("ids") if isinstance(work, dict) else None
    return pmid_of(ids.get("pmid")) if isinstance(ids, dict) else ""


def redact_work(work: Mapping[str, Any]) -> dict[str, Any]:
    """The selected fields of one work, with each authorship cut to AUTHORSHIP_KEPT: no author
    name, ORCID or raw author name reaches the archive."""
    out = {k: work[k] for k in WORK_KEPT if k in work}
    if isinstance(work.get("authorships"), list):
        out["authorships"] = [
            {k: a[k] for k in AUTHORSHIP_KEPT if k in a} if isinstance(a, dict) else a
            for a in work["authorships"]
        ]
    return out


def redact_body(body: Mapping[str, Any]) -> dict[str, Any]:
    """A list answer keeps meta and the redacted results; a single work is redacted itself."""
    if isinstance(body.get("results"), list):
        return {
            "meta": body.get("meta"),
            "results": [redact_work(w) if isinstance(w, dict) else w for w in body["results"]],
        }
    return redact_work(body)


def check_batch(body: Any, asked: Iterable[str]) -> dict[str, Any]:
    """The verdict on one list answer: consistent (every result has a PubMed ID among those
    asked), nonempty, complete (meta.count no more than the results returned), verified
    (consistent and complete) and key_ok (consistent and nonempty: the filter key works)."""
    asked = set(asked)
    out = {"consistent": False, "nonempty": False, "complete": False, "check": ""}
    results = body.get("results") if isinstance(body, dict) else None
    if not isinstance(results, list):
        out["check"] = "no results list"
    else:
        got = [work_pmid(w) for w in results]
        stray = sorted({p for p in got if p not in asked})
        out["nonempty"] = bool(results)
        out["consistent"] = not stray
        count = (body.get("meta") or {}).get("count")
        out["complete"] = not isinstance(count, int) or count <= len(results)
        if stray:
            shown = ", ".join("(none)" if not p else p for p in stray[:5])
            out["check"] = f"{len(stray)} results with a PubMed ID not asked: {shown}"
        elif not out["complete"]:
            out["check"] = f"meta.count {count} exceeds the {len(results)} results returned"
        else:
            out["check"] = f"{len(results)} works for {len(asked)} PMIDs"
    out["verified"] = out["consistent"] and out["complete"]
    out["key_ok"] = out["consistent"] and out["nonempty"]
    return out


def check_single(body: Any, wid: str, pmid: str) -> dict[str, Any]:
    """The verdict on one single-work answer: the work asked (its ID, or the PMID it was asked
    for after a redirect to a merged work) with an authorship list."""
    ok = isinstance(body, dict) and isinstance(body.get("authorships"), list)
    same = ok and (oa_id(body.get("id")) == wid or work_pmid(body) == pmid)
    return {
        "verified": bool(same),
        "check": "the work asked" if same else "not the work asked or no authorship list",
    }


def listed_institutions(work: Mapping[str, Any]) -> set[str]:
    ids = set()
    for a in work.get("authorships") or []:
        for inst in (a or {}).get("institutions") or []:
            i = oa_id((inst or {}).get("id"))
            if i:
                ids.add(i)
    return ids


def single_reason(work: Mapping[str, Any]) -> str:
    """Why a work from a list answer is fetched again on its own ("" when it is not): the list
    view shows at most 100 authorships, so 100 listed may be a cut list; more distinct
    institutions counted than listed also shows a cut."""
    n = len(work.get("authorships") or [])
    if n >= LIST_AUTHORSHIPS_SHOWN:
        return f"{n} authorships listed (the list view shows {LIST_AUTHORSHIPS_SHOWN})"
    count = work.get("institutions_distinct_count")
    listed = len(listed_institutions(work))
    if isinstance(count, int) and not isinstance(count, bool) and count > listed:
        return f"institutions_distinct_count {count} exceeds the {listed} listed"
    return ""


# --------------------------------------------------------------------------------------
# Archive reading
# --------------------------------------------------------------------------------------


def _ok(line: Mapping[str, Any]) -> bool:
    return line.get("status_code") == 200 and isinstance(line.get("body"), dict)


# The same request gets the same answer: these 4xx are final.
FINAL_STATUS = frozenset({400, 404, 410})
FINAL_STATUS_LIST = FINAL_STATUS | {414}  # a URL too long, on a list call
# The service refuses this client (access, payment or budget): nothing about the work. Never an
# answer; the run stops at once.
REFUSED_STATUS = frozenset({401, 402, 403})


def is_final_error(
    line: Mapping[str, Any], retry_status: Iterable[int] = DEFAULT_RETRY_STATUS
) -> bool:
    """A final 4xx: 400, 404 or 410 (and 414 on a list call), unless retried. Any other 4xx is
    not an answer: 401, 402 and 403 stop the run (`is_refused`), the rest count as failures."""
    code = line.get("status_code")
    final = FINAL_STATUS_LIST if line.get("kind") == KIND_WORKS else FINAL_STATUS
    return (
        isinstance(code, int)
        and code in final
        and code not in set(retry_status)
        and code not in NEVER_FINAL
    )


def is_refused(line: Mapping[str, Any]) -> bool:
    """401, 402 or 403: the service refuses this client; the run stops and nothing is answered."""
    return line.get("status_code") in REFUSED_STATUS


def confirmed_key(lines: Iterable[Mapping[str, Any]]) -> str | None:
    """The filter key the archive's answers confirm (a 200 whose check was key_ok). Raises
    ValueError if two keys are confirmed: one archive holds answers under one key."""
    keys = {
        str(x.get("filter_key"))
        for x in lines
        if x.get("kind") == KIND_WORKS and _ok(x) and x.get("key_ok")
    }
    if len(keys) > 1:
        raise ValueError(f"The archive confirms more than one filter key: {sorted(keys)}.")
    return next(iter(keys), None)


def answering_lines(lines: Iterable[Mapping[str, Any]], key: str | None) -> dict[str, int]:
    """For each answered PMID, the index of the latest verified, complete list answer under the
    confirmed key that asked it."""
    out: dict[str, int] = {}
    if key is None:
        return out
    for i, x in enumerate(lines):
        if (
            x.get("kind") == KIND_WORKS
            and _ok(x)
            and x.get("verified")
            and x.get("filter_key") == key
        ):
            for p in x.get("pmids") or []:
                out[str(p)] = i
    return out


def answered_singles(
    lines: Iterable[Mapping[str, Any]], retry_status: Iterable[int] = DEFAULT_RETRY_STATUS
) -> dict[str, str]:
    """Works fetched on their own with a final answer, by short ID: "ok" (verified), else
    "final <code>" (a final 4xx, or a 200 that is not the work)."""
    out: dict[str, str] = {}
    retry = set(retry_status)
    for x in lines:
        if x.get("kind") != KIND_WORK:
            continue
        key = str(x.get("key"))
        if _ok(x) and x.get("verified"):
            out[key] = "ok"
        elif out.get(key) != "ok" and (_ok(x) or is_final_error(x, retry)):
            out[key] = f"final {x.get('status_code')}"
    return out


def works_of(line: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [w for w in (line.get("body") or {}).get("results") or [] if isinstance(w, dict)]


def needed_singles(
    lines: list[dict[str, Any]], key: str | None, pmids: Iterable[str] | None = None
) -> dict[str, tuple[str, str]]:
    """Works of the answering lines (for the PMIDs given, or all) that need a single fetch:
    short ID -> (PMID, reason)."""
    answer = answering_lines(lines, key)
    want = set(answer) if pmids is None else set(pmids) & set(answer)
    out: dict[str, tuple[str, str]] = {}
    for idx in sorted({answer[p] for p in want}):
        for w in works_of(lines[idx]):
            p = work_pmid(w)
            wid = oa_id(w.get("id"))
            reason = single_reason(w)
            if p in want and wid and reason:
                out[wid] = (p, reason)
    return out


# --------------------------------------------------------------------------------------
# Client
# --------------------------------------------------------------------------------------


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def works_url(
    base_url: str,
    pmids: list[str],
    key: str,
    per_page: int = PER_PAGE,
    select: Iterable[str] = SELECT,
) -> str:
    """GET {base}/works?filter=<key>:<pmid>|<pmid>...&per_page=<n>&select=<fields>."""
    if not pmids or len(pmids) > MAX_OR_VALUES:
        raise ValueError(f"An OR filter takes 1 to {MAX_OR_VALUES} values, not {len(pmids)}.")
    if any(not str(p).isdigit() for p in pmids):
        raise ValueError("A PubMed ID is digits only.")
    if key not in FILTER_KEYS:
        raise ValueError(f"Not a candidate filter key: {key!r}.")
    return (
        f"{base_url.rstrip('/')}/works?filter={key}:{'|'.join(map(str, pmids))}"
        f"&per_page={int(per_page)}&select={','.join(select)}"
    )


def work_url(base_url: str, wid: str, select: Iterable[str] = SELECT) -> str:
    """GET {base}/works/<W id>?select=<fields> (the single-work view: up to 5,000 authorships)."""
    if not oa_id(wid).startswith("W"):
        raise ValueError(f"Not an OpenAlex work ID: {wid!r}.")
    return f"{base_url.rstrip('/')}/works/{oa_id(wid)}?select={','.join(select)}"


def _kept_headers(headers: httpx.Headers) -> dict[str, str]:
    kept = {h: headers[h] for h in KEPT_HEADERS if h in headers}
    for h, v in headers.items():
        if h.lower().startswith(("x-ratelimit", "ratelimit", "x-api-")):
            kept[h.lower()] = v
    return kept


@dataclass
class OpenAlexClient:
    http: httpx.Client
    base_url: str
    archive: Archive
    limiter: RateLimiter
    retry: RetryPolicy = field(default_factory=RetryPolicy)
    per_page: int = PER_PAGE
    select: tuple[str, ...] = SELECT
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], str] = _utc_now
    timer: Callable[[], float] = time.perf_counter

    def works_url(self, pmids: list[str], key: str) -> str:
        return works_url(self.base_url, pmids, key, self.per_page, self.select)

    def work_url(self, wid: str) -> str:
        return work_url(self.base_url, wid, self.select)

    def fetch(
        self, base: Mapping[str, Any], url: str, check: Callable[[Any], dict[str, Any]]
    ) -> dict[str, Any]:
        """Send one GET with retries; archive every attempt (body redacted, with the check's
        verdict on a 200); return the last line."""
        line: dict[str, Any] = {}
        for attempt in range(1, self.retry.max_attempts + 1):
            self.limiter.wait()
            line = {**base, "url": url, "sent_at": self.now(), "attempt": attempt}
            t0 = self.timer()
            retry_after = None
            try:
                resp = self.http.get(url)
            except httpx.HTTPError as e:  # timeouts, refused or dropped connections
                line.update(
                    status_code=None,
                    elapsed_s=round(self.timer() - t0, 3),
                    error=type(e).__name__,
                    headers={},
                    body=None,
                )
                retryable = self.retry.retry_network_errors
            else:
                try:
                    body: Any = resp.json()
                except ValueError:
                    body = resp.text[:2000]
                code = resp.status_code
                retry_after = resp.headers.get("retry-after")
                bad_body = code == 200 and not isinstance(body, dict)
                if code == 200 and isinstance(body, dict):
                    line.update(check(body))
                    body = redact_body(body)
                final_url = str(resp.url) if resp.history else None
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
                    headers=_kept_headers(resp.headers),
                    body=body,
                    final_url=final_url,
                )
                retryable = code in self.retry.retry_status or bad_body
            self.archive.append(line)
            if _ok(line) or not retryable or attempt == self.retry.max_attempts:
                return line
            self.sleep(self.retry.backoff(attempt, retry_after))
        return line

    def fetch_batch(self, pmids: list[str], key: str, probe: bool = False) -> dict[str, Any]:
        base = {
            "kind": KIND_WORKS,
            "key": batch_key(pmids),
            "pmids": list(pmids),
            "filter_key": key,
            "probe": probe,
        }
        return self.fetch(base, self.works_url(pmids, key), lambda b: check_batch(b, pmids))

    def fetch_single(self, wid: str, pmid: str) -> dict[str, Any]:
        base = {"kind": KIND_WORK, "key": wid, "pmid": pmid}
        return self.fetch(base, self.work_url(wid), lambda b: check_single(b, wid, pmid))


@dataclass
class FetchStats:
    filter_key: str | None = None
    probes: list[dict[str, Any]] = field(default_factory=list)
    key_unconfirmed: bool = False
    pmids_target: int = 0
    pmids_answered_before: int = 0
    pmids_answered_now: int = 0
    list_requests: int = 0  # requests (each with its retries) to the list endpoint
    single_requests: int = 0
    attempts: int = 0
    batches_ok: int = 0
    batches_split: int = 0
    batches_failed: int = 0
    singles_ok: int = 0
    singles_final_errors: int = 0
    singles_failed: int = 0
    stopped: bool = False
    refused_status: int | None = None  # 401, 402 or 403: the service refused this client

    def as_dict(self) -> dict[str, Any]:
        return dict(vars(self))


def chunks(items: list[str], size: int) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _probe(
    client: OpenAlexClient, batch: list[str], candidates: Iterable[str], stats: FetchStats
) -> dict[str, Any] | None:
    """Try each candidate key on the batch; the line of the first confirmed key, else None.
    Sets stats.stopped when a transient failure leaves the question open."""
    for cand in candidates:
        line = client.fetch_batch(batch, cand, probe=True)
        stats.list_requests += 1
        stats.attempts += int(line.get("attempt") or 0)
        stats.probes.append(
            {"filter_key": cand, "status_code": line.get("status_code"), "check": line.get("check")}
        )
        if _ok(line) and line.get("key_ok"):
            stats.filter_key = cand
            return line
        if is_refused(line):  # access or budget, not a verdict on the key
            stats.stopped, stats.refused_status = True, line.get("status_code")
            return None
        if _ok(line) or is_final_error(line, client.retry.retry_status):
            continue  # this key is refused, or answers with works not asked: try the next
        stats.stopped = True  # no answer at all: the question stays open
        return None
    stats.key_unconfirmed = True
    return None


def run_fetch(
    client: OpenAlexClient,
    lines: list[dict[str, Any]],
    pmids: Iterable[Any],
    limit: int | None = None,
    stop_after_consecutive_failures: int = 5,
    candidates: Iterable[str] = FILTER_KEYS,
    batch_size: int = MAX_OR_VALUES,
    reread: Callable[[], list[dict[str, Any]]] | None = None,
) -> FetchStats:
    """Fetch the works of every PMID without an answer in the archive (`lines`), in fetch order,
    the first `limit` only if given; then the works that need a single fetch. `reread` returns
    the archive's lines again (after the batches); by default the lines given are extended with
    what this run sent."""
    stats = FetchStats()
    order = fetch_order(pmids)
    target = order[:limit] if limit is not None else order
    stats.pmids_target = len(target)
    key = confirmed_key(lines)
    answered = set(answering_lines(lines, key))
    stats.pmids_answered_before = len(answered & set(target))
    todo = [p for p in target if p not in answered]
    queue = chunks(todo, min(batch_size, MAX_OR_VALUES, client.per_page))
    sent: list[dict[str, Any]] = []
    in_a_row = 0
    while queue and not stats.stopped:
        batch = queue.pop(0)
        if key is None:
            line = _probe(client, batch, candidates, stats)
            if line is None:
                return stats
            key = stats.filter_key
        else:
            line = client.fetch_batch(batch, key)
            stats.list_requests += 1
            stats.attempts += int(line.get("attempt") or 0)
        sent.append(line)
        if _ok(line) and line.get("verified"):
            stats.batches_ok += 1
            stats.pmids_answered_now += len(batch)
            in_a_row = 0
        elif _ok(line) and line.get("consistent") and not line.get("complete") and len(batch) > 1:
            half = len(batch) // 2
            queue[:0] = [batch[:half], batch[half:]]
            stats.batches_split += 1
            in_a_row = 0
        else:
            stats.batches_failed += 1
            if is_refused(line):
                stats.stopped, stats.refused_status = True, line.get("status_code")
                break
            in_a_row += 1
            if in_a_row >= stop_after_consecutive_failures:
                stats.stopped = True
    stats.filter_key = key
    if stats.stopped:
        return stats
    now_lines = reread() if reread is not None else [*lines, *sent]
    need = needed_singles(now_lines, key, target)
    done = answered_singles(now_lines, client.retry.retry_status)
    in_a_row = 0
    for wid in sorted(set(need) - set(done)):
        line = client.fetch_single(wid, need[wid][0])
        stats.single_requests += 1
        stats.attempts += int(line.get("attempt") or 0)
        if _ok(line) and line.get("verified"):
            stats.singles_ok += 1
            in_a_row = 0
        elif _ok(line) or is_final_error(line, client.retry.retry_status):
            stats.singles_final_errors += 1
            in_a_row = 0
        else:
            stats.singles_failed += 1
            if is_refused(line):
                stats.stopped, stats.refused_status = True, line.get("status_code")
                break
            in_a_row += 1
            if in_a_row >= stop_after_consecutive_failures:
                stats.stopped = True
                break
    return stats


def fetch_status(
    lines: list[dict[str, Any]],
    pmids: Iterable[Any],
    retry_status: Iterable[int] = DEFAULT_RETRY_STATUS,
) -> dict[str, Any]:
    """What the archive answers for the PMIDs: answered, missing, and the single fetches done
    and pending. Complete when nothing is missing or pending."""
    key = confirmed_key(lines)
    target = fetch_order(pmids)
    answer = answering_lines(lines, key)
    missing = [p for p in target if p not in answer]
    need = needed_singles(lines, key, target)
    done = answered_singles(lines, retry_status)
    pending = sorted(set(need) - set(done))
    return {
        "filter_key": key,
        "pmids": len(target),
        "answered": len(target) - len(missing),
        "missing": len(missing),
        "missing_first": missing[:20],
        "singles_needed": len(need),
        "singles_ok": sum(1 for w in need if done.get(w) == "ok"),
        "singles_final_error": sorted(w for w in need if w in done and done[w] != "ok"),
        "singles_pending": len(pending),
        "complete": not missing and not pending and key is not None,
    }


# --------------------------------------------------------------------------------------
# Normalization
# --------------------------------------------------------------------------------------


def has_email(text: str) -> bool:
    """Whether an L2 e-mail rule (an address, or the words that introduce one) matches."""
    s = units_v2.normalize_unicode(text or "")
    return any(pat.search(s) for pat in _EMAIL_RULES)


def _tidy_spacing(s: str) -> str:
    """Whitespace collapsed, a space before , ; . : removed, a repeated mark collapsed."""
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s+([,;.:])", r"\1", s)
    return re.sub(r"([.,;:])(?:\s*\1)+", r"\1", s).strip()


def strip_emails(text: str) -> str:
    """For display: the text with e-mail addresses (and the words that introduce them) removed
    by the L2 rules, and the spacing left where one stood tidied ("USA. ." -> "USA."). A text
    without an address only has its whitespace collapsed. Words are never touched."""
    s = units_v2.normalize_unicode(text or "")
    if not has_email(s):
        return re.sub(r"\s+", " ", s).strip()
    for pat in _EMAIL_RULES:
        s = pat.sub(" ", s)
    return _tidy_spacing(s)


def join_key(text: str) -> str:
    """The key that joins an OpenAlex raw affiliation string to ours, the same steps on both
    sides: Unicode NFC and space variants, HTML entities, e-mail addresses and the words that
    introduce them removed (L2's rules), whitespace collapsed, a space before , ; . : removed, a
    repeated mark collapsed, " .;,:" stripped at both ends, case folded. A string with and
    without its e-mail suffix, its trailing period, its case or its spacing is one key."""
    s = units_v2.normalize_unicode(text or "")
    if "&" in s:
        s = units_v2.normalize_unicode(html.unescape(s))
    for pat in _EMAIL_RULES:
        s = pat.sub(" ", s)
    return _tidy_spacing(s).strip(EDGE).casefold()


def unit_ids_of(text: str) -> list[str]:
    """The L2 unit IDs of a raw string (units_v2.clean_string, then unit_id), in order."""
    return list(dict.fromkeys(units_v2.unit_id(u) for u in units_v2.clean_string(text).units))


# --------------------------------------------------------------------------------------
# Parsing the archive
# --------------------------------------------------------------------------------------


def _join(values: Iterable[str]) -> str:
    return "|".join(sorted({v for v in values if v}))


def institution_registry(
    lines: Iterable[Mapping[str, Any]], key: str | None = None
) -> dict[str, dict[str, Any]]:
    """Every institution seen in an authorship of an accepted answer (a verified list answer
    under the confirmed key, or a verified single work), by short OpenAlex ID (later answers
    win): ROR ID, name, country, type and lineage. A refused probe's works are not used."""
    lines = list(lines)
    key = confirmed_key(lines) if key is None else key
    reg: dict[str, dict[str, Any]] = {}
    for x in lines:
        if not _ok(x) or not x.get("verified"):
            continue
        if x.get("kind") == KIND_WORKS and x.get("filter_key") != key:
            continue
        if x.get("kind") not in (KIND_WORKS, KIND_WORK):
            continue
        works = works_of(x) if x.get("kind") == KIND_WORKS else [x["body"]]
        for w in works:
            for a in w.get("authorships") or []:
                for inst in (a or {}).get("institutions") or []:
                    i = oa_id((inst or {}).get("id"))
                    if not i:
                        continue
                    lineage = [oa_id(v) for v in inst.get("lineage") or []]
                    reg[i] = {
                        "openalex_id": i,
                        "ror_id": short_id(inst.get("ror") or ""),
                        "display_name": inst.get("display_name") or "",
                        "country_code": (inst.get("country_code") or "").upper(),
                        "type": inst.get("type") or "",
                        "lineage": _join([*lineage, i]),
                    }
    return reg


def affiliation_pairs(work: Mapping[str, Any]) -> list[tuple[str, list[str], str]]:
    """(raw string, OpenAlex institution IDs, mapping) for every authorship's strings. The
    affiliations list maps each string to its institutions ("affiliations"); without it, one
    string takes the authorship's institutions ("authorship"), several strings each take them
    all ("authorship_ambiguous"); a string in raw_affiliation_strings missing from the
    affiliations list takes none ("unmapped")."""
    out: list[tuple[str, list[str], str]] = []
    for a in work.get("authorships") or []:
        a = a or {}
        raws = [r for r in a.get("raw_affiliation_strings") or [] if isinstance(r, str) and r]
        affs = [f for f in a.get("affiliations") or [] if isinstance(f, dict)]
        if affs:
            seen = set()
            for f in affs:
                raw = f.get("raw_affiliation_string") or ""
                if not raw:
                    continue
                seen.add(raw)
                ids = [oa_id(i) for i in f.get("institution_ids") or []]
                out.append((raw, [i for i in ids if i], "affiliations"))
            out.extend((r, [], "unmapped") for r in raws if r not in seen)
        else:
            ids = [oa_id((i or {}).get("id")) for i in a.get("institutions") or []]
            ids = [i for i in ids if i]
            mapping = "authorship" if len(raws) == 1 else "authorship_ambiguous"
            out.extend((r, ids, mapping) for r in raws)
    return out


def _choose(works: list[dict[str, Any]]) -> dict[str, Any] | None:
    """One work per PMID: the most authorships, then the lowest OpenAlex number."""
    if not works:
        return None
    return sorted(
        works,
        key=lambda w: (-len(w.get("authorships") or []), int(oa_id(w.get("id"))[1:] or 0)),
    )[0]


def parse_archive(
    lines: list[dict[str, Any]],
    pmids: Iterable[Any],
    retry_status: Iterable[int] = DEFAULT_RETRY_STATUS,
) -> dict[str, list[dict[str, Any]]]:
    """Rows for the works, affiliation-string, work-institution and institution tables, for the
    PMIDs given (see the script for the columns). A work fetched on its own takes that answer's
    authorships."""
    key = confirmed_key(lines)
    answer = answering_lines(lines, key)
    singles: dict[str, dict[str, Any]] = {}
    single_status = answered_singles(lines, retry_status)
    for x in lines:
        if x.get("kind") == KIND_WORK and _ok(x) and x.get("verified"):
            singles[str(x.get("key"))] = x["body"]
    reg = institution_registry(lines, key)
    works_rows, aff_rows, inst_rows = [], [], []
    for p in fetch_order(pmids):
        if p not in answer:
            works_rows.append({"pmid": p, "answered": False, "found": False})
            continue
        listed = [w for w in works_of(lines[answer[p]]) if work_pmid(w) == p]
        if not listed:
            works_rows.append({"pmid": p, "answered": True, "found": False})
            continue
        full = []
        for w in listed:
            wid = oa_id(w.get("id"))
            reason = single_reason(w)
            src = singles.get(wid) if reason else None
            use = {**w, "authorships": src["authorships"]} if src else w
            n = len(use.get("authorships") or [])
            count = use.get("institutions_distinct_count")
            n_listed = len(listed_institutions(use))
            cap = SINGLE_AUTHORSHIPS_SHOWN if src else LIST_AUTHORSHIPS_SHOWN
            full.append(use)
            works_rows.append(
                {
                    "pmid": p,
                    "answered": True,
                    "found": True,
                    "openalex_id": wid,
                    "n_works_for_pmid": len(listed),
                    "n_authorships": n,
                    "institutions_distinct_count": count if isinstance(count, int) else None,
                    "n_institutions_listed": n_listed,
                    "single_reason": reason,
                    "single_status": (single_status.get(wid, "pending") if reason else ""),
                    "source": "single" if src else "list",
                    "truncated": n >= cap,
                    "count_mismatch": isinstance(count, int) and count > n_listed,
                }
            )
        chosen = _choose(full)
        cid = oa_id(chosen.get("id")) if chosen else ""
        for r in works_rows[-len(listed) :]:
            r["chosen"] = r.get("openalex_id") == cid
        aff: dict[str, dict[str, Any]] = {}
        insts: dict[str, int] = defaultdict(int)
        for a in chosen.get("authorships") or []:
            here = {oa_id((i or {}).get("id")) for i in (a or {}).get("institutions") or []}
            for f in (a or {}).get("affiliations") or []:
                here |= {oa_id(i) for i in (f or {}).get("institution_ids") or []}
            for i in here - {""}:
                insts[i] += 1
        for raw, ids, mapping in affiliation_pairs(chosen):
            sid = units_v2.string_id(raw)
            row = aff.get(sid)
            if row is None:
                row = aff[sid] = {
                    "pmid": p,
                    "openalex_id": cid,
                    "oa_string_id": sid,
                    "affiliation_text": strip_emails(raw),
                    "had_email": has_email(raw),
                    "join_key": join_key(raw),
                    "unit_ids": "|".join(unit_ids_of(raw)),
                    "n_authorships": 0,
                    "_ids": None,
                    "_maps": set(),
                    "inconsistent": False,
                }
            row["n_authorships"] += 1
            if mapping != "unmapped":  # an unmapped occurrence names no institution at all
                ids_set = frozenset(ids)
                if row["_ids"] is not None and row["_ids"] != ids_set:
                    row["inconsistent"] = True  # two authorships map it differently
                row["_ids"] = ids_set if row["_ids"] is None else row["_ids"] | ids_set
            row["_maps"].add(mapping)
        for row in aff.values():
            ids = sorted(row.pop("_ids") or ())
            maps = row.pop("_maps")
            rors = [reg.get(i, {}).get("ror_id", "") for i in ids]
            row["institution_ids"] = "|".join(ids)
            row["ror_ids"] = _join(rors)
            row["country_codes"] = _join(reg.get(i, {}).get("country_code", "") for i in ids)
            row["n_institutions_without_ror"] = sum(1 for r in rors if not r)
            row["mapping"] = "|".join(sorted(maps))
            aff_rows.append(row)
        for i, n in sorted(insts.items()):
            info = reg.get(i, {})
            inst_rows.append(
                {
                    "pmid": p,
                    "openalex_id": cid,
                    "institution_openalex_id": i,
                    "ror_id": info.get("ror_id", ""),
                    "country_code": info.get("country_code", ""),
                    "n_authorships": n,
                }
            )
    return {
        "works": works_rows,
        "affiliations": aff_rows,
        "work_institutions": inst_rows,
        "institutions": [reg[i] for i in sorted(reg)],
    }


# --------------------------------------------------------------------------------------
# Comparison
# --------------------------------------------------------------------------------------

OUTCOMES = ("same", "overlap", "different", "ours_only", "theirs_only", "neither")


def outcome(ours: set[str], theirs: set[str]) -> str:
    """Two sets of ROR IDs: same, overlap (some shared), different (none shared), ours_only,
    theirs_only or neither."""
    if ours and theirs:
        if ours == theirs:
            return "same"
        return "overlap" if ours & theirs else "different"
    if ours:
        return "ours_only"
    return "theirs_only" if theirs else "neither"


ROR_LINKS_KEPT = ("parent", "successor")


def ror_tree_records(records: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """The records of a ROR v2 dump cut to what the hierarchy needs, by short ID: status, and
    the parent and successor links (rules r3 and r4 of config/institutions_v2_1.yaml)."""
    out: dict[str, dict[str, Any]] = {}
    for r in records:
        rid = short_id(r.get("id") or "")
        if not rid:
            continue
        links = [
            {"type": x.get("type"), "id": x.get("id")}
            for x in r.get("relationships") or []
            if isinstance(x, dict) and x.get("type") in ROR_LINKS_KEPT
        ]
        out[rid] = {"status": r.get("status"), "relationships": links}
    return out


@dataclass
class RorTree:
    """ROR's hierarchy from the archived dump (records as `ror_tree_records` gives them). An ID
    the dump lacks is its own current record and its own top."""

    records: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._ancestors: dict[str, frozenset[str]] = {}

    def __contains__(self, rid: object) -> bool:
        return rid in self.records

    def current(self, rid: str) -> str:
        """Rule r4 (ror.follow_successor): an inactive record's one successor, step by step."""
        return follow_successor(rid, self.records)[0] if rid in self.records else rid

    def top(self, rid: str) -> str:
        """Rule r3 (ror.top_parent) from the current record: the top-level parent."""
        cur = self.current(rid)
        return top_parent(cur, self.records)[0] if cur in self.records else cur

    def parents(self, rid: str) -> list[str]:
        links = (self.records.get(rid) or {}).get("relationships") or []
        ids = {short_id(x.get("id") or "") for x in links if x.get("type") == "parent"}
        return sorted(ids - {""})

    def ancestors(self, rid: str) -> frozenset[str]:
        """Every record above the current record of `rid` on ROR's parent links (any path)."""
        cur = self.current(rid)
        if cur not in self._ancestors:
            seen: set[str] = set()
            todo = [cur]
            while todo:
                for p in self.parents(todo.pop()):
                    p = self.current(p)
                    if p != cur and p not in seen:
                        seen.add(p)
                        todo.append(p)
            self._ancestors[cur] = frozenset(seen)
        return self._ancestors[cur]

    def related(self, a: str, b: str) -> bool:
        """The same current record, or one above the other on ROR's parent links."""
        ca, cb = self.current(a), self.current(b)
        return ca == cb or ca in self.ancestors(cb) or cb in self.ancestors(ca)


@dataclass
class Lineage:
    """OpenAlex's institution hierarchy, as seen in the archive, our top-level parents, and
    ROR's hierarchy from the archived dump."""

    registry: Mapping[str, Mapping[str, Any]]
    top_parent: Mapping[str, str] = field(default_factory=dict)
    tree: RorTree | None = None

    def __post_init__(self) -> None:
        self.oa_of_ror: dict[str, set[str]] = defaultdict(set)
        self.lineage: dict[str, set[str]] = {}
        for i, info in self.registry.items():
            if info.get("ror_id"):
                self.oa_of_ror[info["ror_id"]].add(i)
            self.lineage[i] = set(str(info.get("lineage") or "").split("|")) - {""} | {i}

    def related(self, ours: Iterable[str], theirs_oa: Iterable[str]) -> bool:
        """Whether one of our ROR institutions and one of OpenAlex's (by OpenAlex ID) are the
        same, or one lies above the other on OpenAlex's lineage or on ROR's parent links (the
        dump: our institution need not appear in any authorship), or theirs is our top-level
        parent."""
        theirs = [t for t in theirs_oa if self.registry.get(t, {}).get("ror_id")]
        for r in ours:
            mine = self.oa_of_ror.get(r, set())
            above_mine = set().union(*(self.lineage.get(o, {o}) for o in mine)) if mine else set()
            for t in theirs:
                tr = self.registry[t]["ror_id"]
                if tr == r or (self.top_parent.get(r) and self.top_parent[r] == tr):
                    return True
                if mine & self.lineage.get(t, {t}) or t in above_mine:
                    return True
                if self.tree is not None and self.tree.related(r, tr):
                    return True
        return False


def match_strings(
    ours: Iterable[Mapping[str, Any]], theirs: Iterable[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Join OpenAlex's strings to ours within each publication. `ours`: pmid, string_id,
    join_key, unit_id (one row per string and unit); `theirs`: pmid, oa_string_id, join_key,
    unit_ids ("|"). Returns one row per OpenAlex string: tier ("normalized", "units" or "none"),
    the string_ids and unit_ids matched."""
    by_key: dict[tuple[str, str], set[str]] = defaultdict(set)
    units_of: dict[tuple[str, str], set[str]] = defaultdict(set)
    pub_units: dict[str, set[str]] = defaultdict(set)
    for r in ours:
        p, s = str(r["pmid"]), str(r["string_id"])
        by_key[(p, str(r["join_key"]))].add(s)
        units_of[(p, s)].add(str(r["unit_id"]))
        pub_units[p].add(str(r["unit_id"]))
    out = []
    for t in theirs:
        p = str(t["pmid"])
        strings = by_key.get((p, str(t["join_key"])), set())
        oa_units = [u for u in str(t.get("unit_ids") or "").split("|") if u]
        if strings:
            tier = "normalized"
            units = set().union(*(units_of[(p, s)] for s in strings))
        elif oa_units and set(oa_units) <= pub_units.get(p, set()):
            tier, units = "units", set(oa_units)
        else:
            tier, units = "none", set()
        out.append(
            {
                "pmid": p,
                "oa_string_id": t["oa_string_id"],
                "tier": tier,
                "string_ids": _join(strings),
                "unit_ids": _join(units),
            }
        )
    return out


def jaccard(shared: int, ours_only: int, theirs_only: int) -> float:
    union = shared + ours_only + theirs_only
    return shared / union if union else float("nan")


# The match tables of l3_ror.py name the route in `source`; anything else is refused, so a new
# source is never counted under a wrong route.
ROUTE_OF_SOURCE = {"affiliation": "first_round", "direct_ror_id": "direct_id"}
UNMATCHED = "unmatched"
NOT_LISTED = "not_listed"
MIXED = "mixed"  # a string (or an institution in one publication) reached by several routes


def route_label(routes: set[str]) -> str:
    routes = routes - {""}
    if not routes:
        return ""
    return next(iter(routes)) if len(routes) == 1 else MIXED


def our_institutions(table: Any) -> Any:
    """unit_id, institution_id, route, country_code, top_parent_id, one row per unit, from
    either the final table (unit_id, institution_id, route, and optionally country_code and
    top_parent_id) or an l3_ror match table (unit_id, status, ror_id, source, ...: a matched
    unit takes its ror_id; route first_round for source affiliation, direct_id for
    direct_ror_id; any other status is unmatched). An empty institution_id is a unit without an
    institution; its route is kept (unmatched when empty). Raises ValueError on a unit given
    twice, an ID that is not a ROR or local ID, or an unknown source."""
    cols = set(table.columns)
    if {"unit_id", "institution_id", "route"} <= cols:
        df = pd.DataFrame(
            {
                "unit_id": table["unit_id"].astype(str),
                "institution_id": table["institution_id"],
                "route": table["route"].fillna("").astype(str),
            }
        )
    elif {"unit_id", "status", "ror_id", "source"} <= cols:
        matched = table["status"].eq("matched")
        unknown = sorted(set(table.loc[matched, "source"].fillna("")) - set(ROUTE_OF_SOURCE))
        if unknown:
            raise ValueError(f"Unknown match source(s) {unknown}; no route is assumed for them.")
        df = pd.DataFrame(
            {
                "unit_id": table["unit_id"].astype(str),
                "institution_id": table["ror_id"].where(matched, ""),
                "route": table["source"].map(ROUTE_OF_SOURCE).where(matched, UNMATCHED),
            }
        )
    else:
        raise ValueError(
            "The institutions table needs unit_id, institution_id and route, or the columns of "
            "an l3_ror match table (unit_id, status, ror_id, source)."
        )
    if df["unit_id"].duplicated().any():
        dup = df.loc[df["unit_id"].duplicated(), "unit_id"].head(5).tolist()
        raise ValueError(f"Units given more than once: {dup}.")
    ids, bad = [], []
    for uid, v in zip(df["unit_id"], df["institution_id"], strict=True):
        try:
            ids.append(institution_id(v))
        except ValueError as e:
            ids.append("")
            bad.append(f"{uid}: {e}")
    if bad:
        raise ValueError(f"{len(bad)} unusable institution IDs: " + "; ".join(bad[:5]))
    df["institution_id"] = ids
    if "id_kind" in cols and "institution_id" in cols:  # the assembled table says what each ID is
        want = ["local" if i.startswith("LOC-") else "ror" if i else "none" for i in ids]
        kinds = table["id_kind"].fillna("none").astype(str).tolist()
        off = [u for u, k, w in zip(df["unit_id"], kinds, want, strict=True) if k != w]
        if off:
            raise ValueError(f"{len(off)} units whose id_kind does not fit their ID: {off[:5]}.")
    df.loc[df["institution_id"].eq("") & df["route"].eq(""), "route"] = UNMATCHED
    if (df["institution_id"].ne("") & df["route"].eq("")).any():
        raise ValueError("A unit with an institution has no route.")
    for c in ("country_code", "top_parent_id"):
        v = table[c].fillna("").astype(str).to_numpy() if c in cols else [""] * len(df)
        df[c] = v
    df["country_code"] = df["country_code"].str.upper()
    df["top_parent_id"] = [short_id(v) for v in df["top_parent_id"]]
    return df.reset_index(drop=True)


def _split(value: Any) -> list[str]:
    if value is None or (isinstance(value, float) and value != value):
        return []
    return [v for v in str(value).split("|") if v]


def _one(values: set[str]) -> str:
    """One label for a set: the value, "multiple", or "unknown"."""
    values = values - {""}
    if len(values) == 1:
        return next(iter(values))
    return "multiple" if values else "unknown"


EXACT = "exact"
BASES = (EXACT, "inconsistent", "authorship", "authorship_ambiguous", "mixed", "unmapped")


def string_basis(mapping: Any, inconsistent: Any) -> str:
    """How OpenAlex ties one raw string to its institutions, from the parse columns mapping
    ("|"-joined over the string's occurrences) and inconsistent: exact (affiliations[] maps it,
    alike in every authorship), inconsistent (affiliations[] maps it, differently in two
    authorships or variants), authorship (no affiliations[]; the authorship's only string takes
    its institutions), authorship_ambiguous (no affiliations[]; one of several strings, each
    given all the authorship's institutions), unmapped (in raw_affiliation_strings, missing from
    affiliations[]: no institution given) or mixed (occurrences of several kinds)."""
    maps = set(_split(mapping))
    if maps == {"affiliations"}:
        return "inconsistent" if bool(inconsistent) else EXACT
    if len(maps) == 1:
        return next(iter(maps))
    return "mixed" if maps else "unmapped"


def collapse_variants(
    rows: Iterable[Mapping[str, Any]], registry: Mapping[str, Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """OpenAlex's strings of one publication that share a join_key (the same text with and
    without an e-mail, or a spacing variant between raw_affiliation_strings and affiliations[])
    as one row, so one string of ours is never counted twice: the union of their institutions,
    units and mappings; oa_string_id is the first by ID, oa_string_ids all of them,
    n_oa_variants their number, and variants_disagree (also making the row inconsistent) when
    the variants that map an institution name different ones. A string with an empty join_key
    is never merged."""
    groups: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for r in rows:
        k = str(r.get("join_key") or "")
        groups[(str(r["pmid"]), k or "\0" + str(r["oa_string_id"]))].append(r)
    out = []
    for (p, _), rs in groups.items():
        rs = sorted(rs, key=lambda r: str(r["oa_string_id"]))
        ids = sorted({i for r in rs for i in _split(r.get("institution_ids"))})
        mapped = {
            frozenset(_split(r.get("institution_ids")))
            for r in rs
            if set(_split(r.get("mapping"))) != {"unmapped"}
        }
        disagree = len(mapped) > 1
        rors = [registry.get(i, {}).get("ror_id", "") or "" for i in ids]
        out.append(
            {
                "pmid": p,
                "oa_string_id": str(rs[0]["oa_string_id"]),
                "oa_string_ids": "|".join(str(r["oa_string_id"]) for r in rs),
                "n_oa_variants": len(rs),
                "join_key": str(rs[0].get("join_key") or ""),
                "unit_ids": _join(u for r in rs for u in _split(r.get("unit_ids"))),
                "institution_ids": "|".join(ids),
                "ror_ids": _join(rors),
                "country_codes": _join(c for r in rs for c in _split(r.get("country_codes"))),
                "n_institutions_without_ror": sum(1 for x in rors if not x),
                "mapping": _join(m for r in rs for m in _split(r.get("mapping"))),
                "inconsistent": disagree or any(bool(r.get("inconsistent")) for r in rs),
                "variants_disagree": disagree,
            }
        )
    return out


@dataclass
class Comparison:
    strings: list[dict[str, Any]]
    pub_institutions: list[dict[str, Any]]
    publications: list[dict[str, Any]]


def compare(
    occurrences: Any,
    string_keys: Mapping[str, str],
    publications: Mapping[str, Mapping[str, Any]],
    works: Any,
    affiliations: Any,
    work_institutions: Any,
    registry: Mapping[str, Mapping[str, Any]],
    institutions: Any,
    tree: RorTree | None = None,
) -> Comparison:
    """Our institutions beside OpenAlex's, per raw string and per publication.

    occurrences: pmid, string_id, unit_id (our strings and units per publication);
    string_keys: string_id -> join_key of our raw string; publications: pmid -> {year, period};
    works, affiliations, work_institutions: the parse tables; registry: OpenAlex institution
    -> its row of the parse institutions table; institutions: our_institutions(...); tree: ROR's
    hierarchy from the archived dump (`RorTree`; without it, only OpenAlex's lineage and our
    top-level parents relate institutions, and an ID is its own top).

    Strings: OpenAlex's variants of one string are one row (`collapse_variants`); each row
    carries its basis (`string_basis`). A string is compared when it joins one of ours, every
    unit of it is in our table, and OpenAlex maps it to institutions at all (not unmapped).

    Publications: compared when found, not cut after the single fetch (truncated; its strings
    are still compared), with a unit of ours (else no_units), with an institution in OpenAlex's
    chosen work (else oa_no_institutions: coverage, not disagreement) and with every unit in our
    table (else units_not_listed). both_with_ror marks a compared publication where both sides
    name a ROR institution: the population of the agreement figure. The *_top columns compare
    both sides rolled up to their top-level ROR parent; a local ID of ours whose top-level
    parent is a ROR institution rolls up to it."""
    tree = RorTree() if tree is None else tree
    inst = institutions.set_index("unit_id")
    listed = set(inst.index)
    inst_of = inst["institution_id"].to_dict()
    route_of = inst["route"].to_dict()
    country_of_unit = inst["country_code"].to_dict()
    pairs = list(zip(inst["institution_id"], inst["top_parent_id"], strict=True))
    our_top_parent = {i: t for i, t in pairs if i and t and not i.startswith("LOC-")}
    local_top = {i: t for i, t in pairs if i.startswith("LOC-") and t}
    country_of_inst: dict[str, str] = {}
    for i, c in zip(inst["institution_id"], inst["country_code"], strict=True):
        if i and c:
            country_of_inst.setdefault(i, c)
    for info in registry.values():  # OpenAlex's country for a ROR ID we give no country
        if info.get("ror_id") and info.get("country_code"):
            country_of_inst.setdefault(info["ror_id"], info["country_code"])
    lineage = Lineage(registry, our_top_parent, tree)

    def up(rid: str) -> str:
        """The top-level ROR parent: the dump's (rule r3), else our table's, else itself."""
        return tree.top(rid if rid in tree else (our_top_parent.get(rid) or rid))

    def ours_up(ids: Iterable[str]) -> set[str]:
        out = set()
        for i in ids:
            if i and not i.startswith("LOC-"):
                out.add(up(i))
            elif i and local_top.get(i):
                out.add(up(local_top[i]))
        return out

    occ = occurrences.assign(pmid=occurrences["pmid"].astype(str))
    ours_rows = [
        {"pmid": p, "string_id": s, "join_key": string_keys.get(s, ""), "unit_id": u}
        for p, s, u in zip(occ["pmid"], occ["string_id"], occ["unit_id"], strict=True)
    ]
    units_of_pub: dict[str, set[str]] = defaultdict(set)
    for r in ours_rows:
        units_of_pub[r["pmid"]].add(r["unit_id"])
    pick = works["chosen"] if "chosen" in works else pd.Series(False, index=works.index)
    chosen = works.loc[works["found"].eq(True) & pick.eq(True)]
    oa_listed = set(work_institutions["pmid"].astype(str))  # works naming any institution
    status: dict[str, str] = {}
    for p, ans, found in zip(works["pmid"], works["answered"], works["found"], strict=True):
        status.setdefault(str(p), "not_answered" if not ans else "not_found" if not found else "")
    truncated = {str(p): bool(t) for p, t in zip(chosen["pmid"], chosen["truncated"], strict=True)}
    for p in truncated:
        if truncated[p]:
            status[p] = "truncated"
        elif not units_of_pub.get(p):
            status[p] = "no_units"  # no affiliation string of ours: nothing to set beside theirs
        elif p not in oa_listed:
            status[p] = "oa_no_institutions"  # OpenAlex's coverage, not a disagreement
        elif units_of_pub.get(p, set()) - listed:
            status[p] = "units_not_listed"
        else:
            status[p] = "compared"

    aff_rows = collapse_variants(affiliations.to_dict("records"), registry)
    aff = {(r["pmid"], r["oa_string_id"]): r for r in aff_rows}
    strings = []
    for m in match_strings(ours_rows, aff_rows):
        a = aff[(m["pmid"], m["oa_string_id"])]
        units = _split(m["unit_ids"])
        ids = {inst_of.get(u, "") for u in units}
        our_ror = {i for i in ids if i and not i.startswith("LOC-")}
        our_local = {i for i in ids if i.startswith("LOC-")}
        theirs_oa = _split(a["institution_ids"])
        their_ror = set(_split(a["ror_ids"]))
        not_listed = sum(1 for u in units if u not in listed)
        basis = string_basis(a["mapping"], a["inconsistent"])
        compared = m["tier"] != "none" and not not_listed and basis != "unmapped"
        res = outcome(our_ror, their_ror) if compared else ""
        our_top, their_top = ours_up(ids), {up(r) for r in their_ror}
        routes = {route_of.get(u, NOT_LISTED) for u in units}
        countries = {country_of_inst.get(i, "") or "" for i in ids if i}
        countries |= {country_of_unit.get(u, "") for u in units if inst_of.get(u)}
        if not countries - {""}:
            countries = set(_split(a["country_codes"]))
        pub = publications.get(m["pmid"], {})
        strings.append(
            {
                **m,
                "oa_string_ids": a["oa_string_ids"],
                "n_oa_variants": a["n_oa_variants"],
                "variants_disagree": a["variants_disagree"],
                "mapping": a["mapping"],
                "inconsistent": bool(a["inconsistent"]),
                "basis": basis,
                "n_units": len(units),
                "n_units_not_listed": not_listed,
                "n_units_without_institution": sum(1 for u in units if not inst_of.get(u)),
                "compared": compared,
                "our_ror_ids": _join(our_ror),
                "our_local_ids": _join(our_local),
                "oa_institution_ids": "|".join(theirs_oa),
                "oa_ror_ids": _join(their_ror),
                "oa_n_without_ror": int(a["n_institutions_without_ror"]),
                "outcome": res,
                "related": bool(res == "different" and lineage.related(our_ror, theirs_oa)),
                "our_top_ids": _join(our_top),
                "oa_top_ids": _join(their_top),
                "outcome_top": outcome(our_top, their_top) if compared else "",
                "route": route_label(routes),
                "routes": "+".join(sorted(routes)),
                "country_code": _one(countries),
                "year": pub.get("year"),
                "period": pub.get("period", ""),
                "publication_status": status.get(m["pmid"], "not_answered"),
            }
        )

    theirs_of_pub: dict[str, dict[str, str]] = defaultdict(dict)
    no_ror_of_pub: dict[str, int] = defaultdict(int)
    for p, r, c in zip(
        work_institutions["pmid"].astype(str),
        work_institutions["ror_id"],
        work_institutions["country_code"],
        strict=True,
    ):
        if r:
            theirs_of_pub[p][r] = c or ""
        else:
            no_ror_of_pub[p] += 1
    pub_inst, pub_rows = [], []
    for p in sorted(publications, key=lambda x: (len(x), x)):
        info = publications[p]
        st = status.get(p, "not_answered")
        units = units_of_pub.get(p, set())
        ours: dict[str, set[str]] = defaultdict(set)
        for u in units:
            i = inst_of.get(u, "")
            if i:
                ours[i].add(route_of.get(u, ""))
        our_ror = {i for i in ours if not i.startswith("LOC-")}
        their = theirs_of_pub.get(p, {}) if st == "compared" else {}
        row = {
            "pmid": p,
            "year": info.get("year"),
            "period": info.get("period", ""),
            "status": st,
            "n_units": len(units),
            "n_units_not_listed": len(units - listed),
            "n_units_without_institution": sum(1 for u in units if not inst_of.get(u)),
            "n_ours_ror": len(our_ror),
            "n_ours_local": len(set(ours) - our_ror),
            "n_ours_local_rolled_up": sum(1 for i in ours if local_top.get(i)),
            "n_theirs_ror": len(their),
            "n_theirs_without_ror": no_ror_of_pub.get(p, 0) if st == "compared" else 0,
        }
        if st == "compared":
            shared = our_ror & set(their)
            row.update(
                both_with_ror=bool(our_ror and their),
                shared=len(shared),
                ours_only=len(our_ror - set(their)),
                theirs_only=len(set(their) - our_ror),
            )
            row["jaccard"] = jaccard(row["shared"], row["ours_only"], row["theirs_only"])
            our_top, their_top = ours_up(ours), {up(r) for r in their}
            row.update(
                shared_top=len(our_top & their_top),
                ours_only_top=len(our_top - their_top),
                theirs_only_top=len(their_top - our_top),
            )
            row["jaccard_top"] = jaccard(
                row["shared_top"], row["ours_only_top"], row["theirs_only_top"]
            )
            for i in sorted(set(ours) | set(their)):
                local = i.startswith("LOC-")
                top_id = up(i) if not local else up(local_top[i]) if i in local_top else ""
                pub_inst.append(
                    {
                        "pmid": p,
                        "period": info.get("period", ""),
                        "institution_id": i,
                        "kind": "local" if local else "ror",
                        "in_ours": i in ours,
                        "in_theirs": i in their,
                        "route": route_label(ours[i]) if i in ours else "",
                        "routes": "+".join(sorted(ours[i] - {""})) if i in ours else "",
                        "country_code": country_of_inst.get(i) or their.get(i) or "unknown",
                        "in_dump": (i in tree) if not local else None,
                        "top_id": top_id,
                    }
                )
        else:
            row.update(
                both_with_ror=False,
                shared=None,
                ours_only=None,
                theirs_only=None,
                jaccard=float("nan"),
                shared_top=None,
                ours_only_top=None,
                theirs_only_top=None,
                jaccard_top=float("nan"),
            )
        pub_rows.append(row)
    return Comparison(strings, pub_inst, pub_rows)
