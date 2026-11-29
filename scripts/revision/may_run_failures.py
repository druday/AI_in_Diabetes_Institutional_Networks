"""The May 2026 labeling run of the submitted analysis: why requests failed, the settings the run
used, and the failure rate by submitted period and by submitted country.

Read-only re-derivation, in the pipeline, of what the diagnostics of 23 November 2026
(Reviews/verification_2026-11-23/, scripts 01, 04 and 12) reported. Every value it writes is read
from the archive of the run; nothing is typed in.

Inputs (frozen, read only, each checked against the others):
  data/llm/results/affiliation_classifications.parquet  the May labels: one row per unique string
  data/llm/cache/cache_index.parquet                     the cache index; must equal the labels
  data/llm/inputs/unique_affiliations.parquet            the request set; same strings and keys
  data/llm/cache/responses/<model>/<prompt>/<schema>/<cache_key>.json
                                                          the saved request and API response of
                                                          every string (the last attempt)
  data/llm/inputs/affiliation_occurrences.parquet        string occurrences by publication
  data/processed/publications.parquet                    the submitted cohort: the submitted
                                                          period of each publication and the
                                                          submitted country of each string
                                                          (institution_country_pairs)

Outcome of each string (from the saved response, cross-checked against the label row):
  completed                  status ok, response completed
  completed_at_token_limit   status ok, response incomplete at max_output_tokens, but its answer
                             parsed
  failed_token_limit         status failed, response incomplete at max_output_tokens; split into
                             no answer text and a truncated, unparsable answer
  failed_no_response         status failed, no response saved; split by the recorded error
                             (HTTP 500, HTTP 503, read time-out)
Any other combination stops the script.

Periods and countries are the submitted ones. The country labels of the submitted parser are per
string (each string carries one label in every publication; checked), so they are used as
recorded: lower case, without alias merging ("usa" and "united states" stay two labels), and an
empty label is "(none assigned)". The L8 labels are not used. Publication strings are matched to
the May strings by exact text, else with runs of white space collapsed (both checked unique).

Units: "strings" are distinct affiliation strings, the unit each request labeled; a string counts
once in every period in which it appears. "Mentions" are distinct publication-string pairs.
Proportions carry Wilson 95% intervals. The country range is read over countries with at least
MIN_STRINGS_FOR_RANGE strings (set before the rates were computed, so that the interval of a rate
near 30% is about +/-4 points or narrower).

Outputs, written to outputs_v2/may_run/ (each file under a .partial name, then renamed):
  summary.json             counts, settings, timing, token use, period and country ranges, checks
  by_period_country.csv    failure counts and rates overall, by period, by country, and by
                           period x country

Usage: python scripts/revision/may_run_failures.py [project_root]
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

MIN_STRINGS_FOR_RANGE = 500
NO_COUNTRY = "(none assigned)"
LIMIT_REASON = "max_output_tokens"

RESULTS = "data/llm/results/affiliation_classifications.parquet"
CACHE_INDEX = "data/llm/cache/cache_index.parquet"
UNIQUE = "data/llm/inputs/unique_affiliations.parquet"
OCCURRENCES = "data/llm/inputs/affiliation_occurrences.parquet"
RESPONSES = "data/llm/cache/responses"
PUBLICATIONS = "data/processed/publications.parquet"
OUT_DIR = "outputs_v2/may_run"

NO_RESPONSE_KINDS = {
    "Server error '500 Internal Server Error'": "http_500_internal_server_error",
    "Server error '503 Service Unavailable'": "http_503_service_unavailable",
    "The read operation timed out": "read_timeout",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (centre - half, centre + half)


def collapse_ws(text: str) -> str:
    return " ".join(text.split())


def as_recorded(value) -> str:
    """A setting as its JSON text (160, 1.0, true), so pandas never recasts it."""
    return value if isinstance(value, str) else json.dumps(value)


def counter_dict(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for key, n in sorted(Counter(values).items(), key=lambda kv: (-kv[1], str(kv[0]))):
        out["not recorded" if key is None else str(key)] = int(n)
    return out


def answer_text(response: dict) -> str:
    parts = []
    for item in response.get("output") or []:
        if item.get("type") != "message":
            continue
        for content in item.get("content") or []:
            if content.get("type") == "output_text":
                parts.append(content.get("text") or "")
    return "".join(parts)


def iso(ts: float | int | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, tz=UTC).isoformat()


def read_responses(root: Path, labels: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """One row per string: the saved request and response, classified. Stops on any mismatch."""
    rows = []
    corpus = hashlib.sha256()
    for r in labels.itertuples(index=False):
        rel = (
            Path(RESPONSES) / r.model / r.prompt_version / r.schema_version / f"{r.cache_key}.json"
        )
        if not str(r.response_path).endswith(str(rel)):
            raise SystemExit(f"response_path does not end in {rel}")
        raw = (root / rel).read_bytes()
        corpus.update(r.cache_key.encode() + b"\0" + hashlib.sha256(raw).digest())
        j = json.loads(raw)
        for field in ("cache_key", "affiliation_text", "status", "error", "classified_at"):
            if j.get(field) != getattr(r, field):
                raise SystemExit(f"{rel}: {field} differs from the label row")
        req = j.get("request") or {}
        resp = j.get("response")
        system = [m["content"] for m in req.get("input", []) if m.get("role") == "system"]
        fmt = (req.get("text") or {}).get("format") or {}
        row = {
            "cache_key": r.cache_key,
            "affiliation_text": r.affiliation_text,
            "status": r.status,
            "error_first_line": (r.error or "").split("\n")[0],
            "classified_at": r.classified_at,
            "req_keys": ",".join(sorted(k for k in req if k != "input")),
            "req_model": req.get("model"),
            "req_max_output_tokens": as_recorded(req.get("max_output_tokens")),
            "req_has_temperature": as_recorded("temperature" in req),
            "req_has_top_p": as_recorded("top_p" in req),
            "req_has_seed": as_recorded("seed" in req),
            "req_has_reasoning": as_recorded("reasoning" in req),
            "req_format_type": fmt.get("type"),
            "req_format_strict": as_recorded(fmt.get("strict")),
            "req_system_prompt_sha256": hashlib.sha256(system[0].encode()).hexdigest()
            if len(system) == 1
            else None,
            "has_response": isinstance(resp, dict) and bool(resp),
        }
        if row["has_response"]:
            usage = resp.get("usage") or {}
            text = answer_text(resp)
            try:
                json.loads(text)
                parsable = bool(text)
            except ValueError:
                parsable = False
            row.update(
                {
                    "resp_status": resp.get("status"),
                    "resp_incomplete_reason": (resp.get("incomplete_details") or {}).get("reason"),
                    "resp_model": resp.get("model"),
                    "resp_temperature": as_recorded(resp.get("temperature")),
                    "resp_top_p": as_recorded(resp.get("top_p")),
                    "resp_reasoning_effort": (resp.get("reasoning") or {}).get("effort"),
                    "resp_max_output_tokens": as_recorded(resp.get("max_output_tokens")),
                    "resp_verbosity": (resp.get("text") or {}).get("verbosity"),
                    "resp_service_tier": resp.get("service_tier"),
                    "resp_truncation": resp.get("truncation"),
                    "resp_store": as_recorded(resp.get("store")),
                    "resp_has_seed": as_recorded("seed" in resp),
                    "resp_created_at": resp.get("created_at"),
                    "output_tokens": usage.get("output_tokens"),
                    "reasoning_tokens": (usage.get("output_tokens_details") or {}).get(
                        "reasoning_tokens"
                    ),
                    "answer_present": bool(text),
                    "answer_parsable": parsable,
                }
            )
        rows.append(row)
    return pd.DataFrame(rows), corpus.hexdigest()


def classify(d: pd.DataFrame) -> pd.DataFrame:
    at_limit = (d.resp_status == "incomplete") & (d.resp_incomplete_reason == LIMIT_REASON)
    ok, failed = d.status == "ok", d.status == "failed"
    d["outcome"] = None
    d.loc[ok & d.has_response & (d.resp_status == "completed"), "outcome"] = "completed"
    d.loc[ok & d.has_response & at_limit, "outcome"] = "completed_at_token_limit"
    d.loc[failed & d.has_response & at_limit, "outcome"] = "failed_token_limit"
    d.loc[failed & ~d.has_response, "outcome"] = "failed_no_response"
    if d.outcome.isna().any():
        raise SystemExit(f"{int(d.outcome.isna().sum())} strings have an unexpected outcome")
    d["detail"] = ""
    lim = d.outcome == "failed_token_limit"
    d.loc[lim & ~d.answer_present.eq(True), "detail"] = "no_answer_text"
    d.loc[
        lim & d.answer_present.eq(True) & ~d.answer_parsable.eq(True),
        "detail",
    ] = "truncated_answer"
    if (lim & (d.detail == "")).any():
        raise SystemExit("a token-limit failure returned a parsable answer")
    # Cross-check against the recorded error text.
    no_text = d.error_first_line.str.contains("No structured text content", regex=False)
    if not ((d.detail == "no_answer_text") == (lim & no_text)).all():
        raise SystemExit("no-answer failures disagree with the recorded errors")
    nores = d.outcome == "failed_no_response"
    for needle, kind in NO_RESPONSE_KINDS.items():
        d.loc[nores & d.error_first_line.str.contains(needle, regex=False), "detail"] = kind
    if (nores & (d.detail == "")).any():
        raise SystemExit("a failure without a response has an unrecognized error")
    if not d.loc[ok, "answer_parsable"].eq(True).all():
        raise SystemExit("a completed string has no parsable answer")
    return d


def mentions_table(root: Path, labels: pd.DataFrame, checks: dict) -> pd.DataFrame:
    """Distinct (pmid, May string) pairs with the submitted period and country."""
    pubs = pd.read_parquet(
        root / PUBLICATIONS, columns=["pmid", "period", "institutions", "institution_country_pairs"]
    )
    period_order = [str(p) for p in pubs.period.cat.categories]
    rows = []
    for r in pubs.itertuples(index=False):
        insts = json.loads(r.institutions) if r.institutions else []
        pairs = json.loads(r.institution_country_pairs) if r.institution_country_pairs else []
        if sorted(insts) != sorted(p["institution"] for p in pairs):
            raise SystemExit(f"pmid {r.pmid}: institutions and country pairs differ")
        for p in pairs:
            rows.append((r.pmid, str(r.period), p["institution"], p["country"] or NO_COUNTRY))
    m = pd.DataFrame(rows, columns=["pmid", "period", "pub_string", "country"])
    m = m.drop_duplicates(["pmid", "pub_string"])

    exact = set(labels.affiliation_text)
    key = labels.affiliation_text.map(collapse_ws)
    if key.duplicated().any():
        raise SystemExit("two May strings collapse to the same text")
    by_key = dict(zip(key, labels.affiliation_text, strict=True))
    m["affiliation_text"] = [s if s in exact else by_key.get(collapse_ws(s)) for s in m.pub_string]
    if m.affiliation_text.isna().any():
        raise SystemExit(f"{int(m.affiliation_text.isna().sum())} mentions match no May string")
    checks["mentions_matched_exactly"] = int(m.pub_string.isin(exact).sum())
    checks["mentions_matched_after_collapsing_white_space"] = int((~m.pub_string.isin(exact)).sum())
    m = m.drop_duplicates(["pmid", "affiliation_text"])
    missing = exact - set(m.affiliation_text)
    if missing:
        raise SystemExit(f"{len(missing)} May strings appear in no publication")

    per_string = m.groupby("affiliation_text").country.nunique()
    if (per_string > 1).any():
        raise SystemExit("a string carries more than one submitted country label")
    checks["strings_with_one_submitted_country_label"] = int((per_string == 1).sum())

    occ = pd.read_parquet(root / OCCURRENCES).drop_duplicates(["pmid", "affiliation_text"])
    joined = occ.merge(m, on=["pmid", "affiliation_text"], how="outer", indicator=True)
    if not (joined._merge == "both").all():
        raise SystemExit("mentions differ from data/llm/inputs/affiliation_occurrences.parquet")
    if not (joined.period_x.astype(str) == joined.period_y).all():
        raise SystemExit("periods differ from data/llm/inputs/affiliation_occurrences.parquet")
    checks["mentions_equal_llm_occurrences"] = int(len(joined))
    m["period"] = pd.Categorical(m.period, categories=period_order, ordered=True)
    return m


def group_rows(m: pd.DataFrame, keys: list[str], breakdown: str) -> list[dict]:
    rows = []
    groups = m.groupby(keys, observed=True) if keys else [((), m)]
    for name, g in groups:
        name = name if isinstance(name, tuple) else (name,)
        labels = dict(zip(keys, name, strict=True))
        s = g.drop_duplicates("affiliation_text")
        n, k = len(s), int(s.failed.sum())
        lo, hi = wilson(k, n)
        mk = int(g.failed.sum())
        rows.append(
            {
                "breakdown": breakdown,
                "period": str(labels.get("period", "all")),
                "country": labels.get("country", "all"),
                "strings": n,
                "failed": k,
                "failed_token_limit": int((s.outcome == "failed_token_limit").sum()),
                "failed_no_response": int((s.outcome == "failed_no_response").sum()),
                "failure_rate": round(k / n, 6),
                "failure_rate_ci_low": round(lo, 6),
                "failure_rate_ci_high": round(hi, 6),
                "mentions": len(g),
                "failed_mentions": mk,
                "mention_failure_rate": round(mk / len(g), 6),
            }
        )
    return rows


def describe(series: pd.Series) -> dict:
    s = series.dropna()
    return {
        "n": int(len(s)),
        "min": float(s.min()),
        "median": float(s.median()),
        "max": float(s.max()),
    }


def write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".partial")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def main(root: Path) -> None:
    checks: dict = {}
    labels = pd.read_parquet(root / RESULTS)
    index = pd.read_parquet(root / CACHE_INDEX)
    unique = pd.read_parquet(root / UNIQUE)
    if not labels.equals(index):
        raise SystemExit("the cache index differs from the May labels")
    if labels.affiliation_text.duplicated().any() or labels.cache_key.duplicated().any():
        raise SystemExit("May strings or cache keys are not unique")
    if set(zip(labels.affiliation_text, labels.cache_key, strict=True)) != set(
        zip(unique.affiliation_text, unique.cache_key, strict=True)
    ):
        raise SystemExit("the May labels and the request set differ")
    checks["cache_index_equals_labels"] = True
    checks["labels_equal_request_set"] = True

    d, corpus_sha = read_responses(root, labels)
    d = classify(d)
    checks["responses_read"] = int(len(d))

    n = len(d)
    outcome = d.outcome.value_counts()
    failed = int(d.status.eq("failed").sum())
    lo, hi = wilson(failed, n)
    with_resp = d[d.has_response]

    settings = {
        "requests": {
            "n": int(n),
            "parameters_sent_besides_input": counter_dict(d.req_keys),
            "model_requested": counter_dict(d.req_model),
            "max_output_tokens": counter_dict(d.req_max_output_tokens),
            "temperature_sent": counter_dict(d.req_has_temperature),
            "top_p_sent": counter_dict(d.req_has_top_p),
            "seed_sent": counter_dict(d.req_has_seed),
            "reasoning_sent": counter_dict(d.req_has_reasoning),
            "output_format": counter_dict(d.req_format_type),
            "output_format_strict": counter_dict(d.req_format_strict),
            "distinct_system_prompts": int(d.req_system_prompt_sha256.nunique()),
            "system_prompt_sha256": counter_dict(d.req_system_prompt_sha256),
            "prompt_version": counter_dict(labels.prompt_version),
            "schema_version": counter_dict(labels.schema_version),
        },
        "responses": {
            "n": int(len(with_resp)),
            "model_snapshot": counter_dict(with_resp.resp_model),
            "temperature": counter_dict(with_resp.resp_temperature),
            "top_p": counter_dict(with_resp.resp_top_p),
            "reasoning_effort": counter_dict(with_resp.resp_reasoning_effort),
            "max_output_tokens": counter_dict(with_resp.resp_max_output_tokens),
            "verbosity": counter_dict(with_resp.resp_verbosity),
            "service_tier": counter_dict(with_resp.resp_service_tier),
            "truncation": counter_dict(with_resp.resp_truncation),
            "store": counter_dict(with_resp.resp_store),
            "seed_recorded": counter_dict(with_resp.resp_has_seed),
        },
    }

    ts = pd.to_datetime(d.classified_at, utc=True)
    timing = {
        "classified_at_first": ts.min().isoformat(),
        "classified_at_last": ts.max().isoformat(),
        "response_created_first": iso(with_resp.resp_created_at.min()),
        "response_created_last": iso(with_resp.resp_created_at.max()),
        "by_outcome": {
            o: {
                "first": ts[d.outcome == o].min().isoformat(),
                "last": ts[d.outcome == o].max().isoformat(),
            }
            for o in sorted(d.outcome.unique())
        },
        "strings_by_utc_date_and_status": {
            f"{day} {status}": int(c)
            for (day, status), c in d.groupby([ts.dt.strftime("%Y-%m-%d"), d.status]).size().items()
        },
    }
    tokens = {
        o: {
            "reasoning_tokens": describe(with_resp.loc[with_resp.outcome == o, "reasoning_tokens"]),
            "output_tokens": describe(with_resp.loc[with_resp.outcome == o, "output_tokens"]),
        }
        for o in sorted(with_resp.outcome.unique())
    }

    m = mentions_table(root, labels, checks)
    m = m.merge(d[["affiliation_text", "status", "outcome"]], on="affiliation_text", how="left")
    m["failed"] = m.status.eq("failed")
    country_of = m.drop_duplicates("affiliation_text").set_index("affiliation_text").country
    checks["strings_by_country_sum"] = int(country_of.size)

    rows = (
        group_rows(m, [], "all")
        + group_rows(m, ["period"], "period")
        + group_rows(m, ["country"], "country")
        + group_rows(m, ["period", "country"], "period_x_country")
    )
    table = pd.DataFrame(rows)
    is_country = table.breakdown == "country"
    table["in_country_range"] = (
        is_country & (table.country != NO_COUNTRY) & (table.strings >= MIN_STRINGS_FOR_RANGE)
    )
    order = {"all": 0, "period": 1, "country": 2, "period_x_country": 3}
    periods = list(m.period.cat.categories)
    table = (
        table.assign(
            _b=table.breakdown.map(order),
            _p=table.period.map({p: i for i, p in enumerate(["all", *periods])}),
            _s=-table.strings,
        )
        .sort_values(["_b", "_p", "_s", "country"])
        .drop(columns=["_b", "_p", "_s"])
        .reset_index(drop=True)
    )
    is_country = table.breakdown == "country"

    if int(table.loc[table.breakdown == "all", "failed"].iloc[0]) != failed:
        raise SystemExit("the overall row does not reproduce the failure count")
    if int(table.loc[is_country, "strings"].sum()) != n:
        raise SystemExit("the country rows do not add up to all strings")

    per = table[table.breakdown == "period"]
    rng = table[table.in_country_range].sort_values("failure_rate")
    none_row = table[is_country & (table.country == NO_COUNTRY)]

    def brief(r: pd.Series) -> dict:
        return {
            "strings": int(r.strings),
            "failed": int(r.failed),
            "failure_rate": float(r.failure_rate),
            "ci": [float(r.failure_rate_ci_low), float(r.failure_rate_ci_high)],
            "mentions": int(r.mentions),
            "mention_failure_rate": float(r.mention_failure_rate),
        }

    summary = {
        "script": "scripts/revision/may_run_failures.py",
        "script_sha256": sha256_file(Path(__file__)),
        "inputs": {
            p: sha256_file(root / p)
            for p in (RESULTS, CACHE_INDEX, UNIQUE, OCCURRENCES, PUBLICATIONS)
        }
        | {RESPONSES: {"files_read": int(n), "corpus_sha256": corpus_sha}},
        "definitions": {
            "strings": "distinct affiliation strings, the unit each request labeled",
            "mentions": "distinct publication-string pairs",
            "period": "submitted period of the publication (data/processed/publications.parquet)",
            "country": "submitted country label of the string "
            "(institution_country_pairs), as recorded; empty is '(none assigned)'",
            "ci": "Wilson 95% interval",
            "min_strings_for_country_range": MIN_STRINGS_FOR_RANGE,
        },
        "strings": int(n),
        "outcomes": {
            "completed": int(outcome.get("completed", 0)),
            "completed_at_token_limit": int(outcome.get("completed_at_token_limit", 0)),
            "failed_token_limit": int(outcome.get("failed_token_limit", 0)),
            "failed_no_response": int(outcome.get("failed_no_response", 0)),
            "failed_total": failed,
            "failed_share": round(failed / n, 6),
            "failed_share_ci": [round(lo, 6), round(hi, 6)],
        },
        "failed_token_limit_detail": counter_dict(
            d.loc[d.outcome == "failed_token_limit", "detail"]
        ),
        "failed_no_response_detail": counter_dict(
            d.loc[d.outcome == "failed_no_response", "detail"]
        ),
        "failed_no_response_errors": counter_dict(
            d.loc[d.outcome == "failed_no_response", "error_first_line"]
        ),
        "settings": settings,
        "timing": timing,
        "tokens_by_outcome": tokens,
        "by_period": {r.period: brief(r) for _, r in per.iterrows()},
        "period_range": {
            "lowest": {
                "period": per.loc[per.failure_rate.idxmin(), "period"],
                **brief(per.loc[per.failure_rate.idxmin()]),
            },
            "highest": {
                "period": per.loc[per.failure_rate.idxmax(), "period"],
                **brief(per.loc[per.failure_rate.idxmax()]),
            },
        },
        "country_range": {
            "countries_in_range": int(len(rng)),
            "strings_in_range": int(rng.strings.sum()),
            "lowest": {"country": rng.iloc[0].country, **brief(rng.iloc[0])},
            "highest": {"country": rng.iloc[-1].country, **brief(rng.iloc[-1])},
            "countries": {r.country: brief(r) for _, r in rng.iterrows()},
        },
        "no_country_assigned": brief(none_row.iloc[0]),
        "checks": checks,
    }

    out = root / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    write(out / "summary.json", json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    write(out / "by_period_country.csv", table.to_csv(index=False))
    print(json.dumps({k: summary[k] for k in ("outcomes", "period_range")}, indent=2))
    print(
        "country range:",
        summary["country_range"]["countries_in_range"],
        "countries;",
        rng.iloc[0].country,
        rng.iloc[0].failure_rate,
        "to",
        rng.iloc[-1].country,
        rng.iloc[-1].failure_rate,
    )


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve())
