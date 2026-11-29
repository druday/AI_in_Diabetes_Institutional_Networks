"""Plan step L3, the OpenAlex cross-check: fetch the network series' works, parse them, and set
their institutions beside ours.

Settings: config/institutions_l3b_v2_1.yaml, block openalex (decided by Uday, 27 Nov 2026). Every
subcommand stops unless that file reads `status: decided`; the production runs also stop unless
everything under scripts/revision, config and src is committed. Only `fetch` goes online (the
OpenAlex API, no key, no mailto); it runs in Uday's own terminal. The module is
src/ai_diabetology/openalex.py.

Subcommands:
    fetch [--limit N]     The works of every PMID of the network series
                          (data/labels_v2/cohort.parquet, in_network_series), 100 PMIDs a
                          request, in a fixed pseudo-random order (by the sha256 of each PMID),
                          so --limit 200 is a pilot spread over the years and the full run goes
                          on in the same order. The filter key is confirmed on the first request.
                          Before the first request it writes outputs_v2/l3_openalex/fetch/
                          run_start.json (read-only): the hashes of the settings block, the PMID
                          list, this script and the modules. A resume refuses if one differs.
                          Every attempt goes to the archive named in the settings
                          (data/labels_v2/openalex/archive.jsonl; append-only, author names
                          dropped, each line carrying the run id). Resumable: answered PMIDs are
                          never sent again. Each invocation is logged (invocations.jsonl). When
                          every PMID is answered and every cut work fetched on its own, writes
                          fetch/manifest.json and makes it, the log and the archive read-only.
    parse                 Once. Re-checks the archive against the fetch manifest, and writes to
                          outputs_v2/l3_openalex/parse/: works.parquet, affiliations.parquet,
                          work_institutions.parquet, institutions.parquet, manifest.json.
    compare --institutions TABLE --name NAME
                          Once per name. TABLE is one of two tables, each equal to the hash its
                          manifest records: a first-round match table,
                          data/labels_v2/ror/matches_pilot.parquet or matches_all.parquet
                          (outputs_v2/l3_ror/match_<set>_manifest.json); or the assembled table,
                          the final L3 table data/labels_v2/ror/unit_institution_all.parquet
                          (scripts/revision/l3c_local.py assemble; its hash under `outputs` in
                          outputs_v2/l3_local/assemble_manifest.json). The manifest of the
                          dropped web-search route (outputs_v2/l3_websearch/
                          assemble_<set>_manifest.json) is still read as written; a table both
                          record is refused. Re-checks the
                          parse manifest, reads ROR's hierarchy from the archived dump that
                          config/institutions_v2_1.yaml names (md5 checked), and writes to
                          outputs_v2/l3_openalex/compare_NAME/: strings.parquet,
                          publications.parquet, pub_institutions.parquet, the summary CSVs,
                          report.md and manifest.json (last).
                          Per raw string: OpenAlex's strings join ours within one publication
                          (openalex.join_key, then L2's units); its variants of one string
                          count once; outcome same, overlap, different (and whether related on
                          OpenAlex's lineage or ROR's parent links), ours_only, theirs_only,
                          neither, on ROR IDs, and the same after rolling both sides up to the
                          top-level ROR parent. The headline string tables take the exact basis
                          only (OpenAlex's affiliations[] maps the string, alike wherever it
                          occurs); strings_by_basis reports the other mappings, and an unmapped
                          string is not compared. Per publication: our ROR set against
                          OpenAlex's (shared, ours only, theirs only, Jaccard, also rolled up);
                          the agreement figure is taken where both sides name a ROR
                          institution, beside the all-compared figure. Local IDs are counted
                          apart. Only what the table fully lists is compared; a publication not
                          found, still cut after the single fetch, with no unit of ours, or
                          whose OpenAlex work names no institution (coverage) is not. By period
                          (periods.csv), country, route and basis.

Dry runs (no request, no clean-tree or write-once check, nothing in the production folders):
    fetch --dry-run [--limit N] [--out DIR]   the batches and URLs, nothing sent
    parse --dry-run --out DIR [--archive PATH]
    compare --dry-run --out DIR --institutions TABLE --name NAME [--parse-dir DIR]
DIR must lie outside the project tree (the session scratchpad, say). A dry run checks every
input before it touches DIR, and there replaces only the files of its own earlier dry run of
the same stage (its manifest or plan says so); a read-only file is never removed.

Usage:
    python scripts/revision/l3d_openalex.py fetch --limit 200
    python scripts/revision/l3d_openalex.py fetch
    python scripts/revision/l3d_openalex.py parse
    python scripts/revision/l3d_openalex.py compare \
        --institutions data/labels_v2/ror/matches_all.parquet --name first_round
    python scripts/revision/l3d_openalex.py compare \
        --institutions data/labels_v2/ror/unit_institution_all.parquet --name final
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import analysis_v2_1, ror, units_v2  # noqa: E402
from ai_diabetology import openalex as oa  # noqa: E402
from ai_diabetology.analysis_v2_1 import wilson_clipped  # noqa: E402

CONFIG = ROOT / "config/institutions_l3b_v2_1.yaml"
COHORT = ROOT / "data/labels_v2/cohort.parquet"
STRING_UNITS = ROOT / "data/labels_v2/string_units.parquet"
OCCURRENCES = ROOT / "data/labels_v2/unit_occurrences.parquet"
PERIODS = ROOT / "outputs_v2/analysis_v2_1/interim/a1_a2_counts/periods.csv"
ROR_DIR = ROOT / "data/labels_v2/ror"
ROR_RECORDS = ROOT / "outputs_v2/l3_ror"
WEB_RECORDS = ROOT / "outputs_v2/l3_websearch"  # the dropped web-search route; none written
LOCAL_RECORDS = ROOT / "outputs_v2/l3_local"  # l3c_local.py: assemble_manifest.json
LOCAL_ASSEMBLE_MANIFEST = "assemble_manifest.json"
ROR_CONFIG = ROOT / "config/institutions_v2_1.yaml"  # names the archived ROR dump (release)
FIRST_ROUND_SETS = ("pilot", "all")  # l3_ror match tables of the first round
RECORDS = ROOT / "outputs_v2/l3_openalex"
SCRIPT = "scripts/revision/l3d_openalex.py"  # named in every manifest and dry-run plan
FETCH_DIR = RECORDS / "fetch"
PARSE_DIR = RECORDS / "parse"
CLEAN_PATHS = ("scripts/revision", "config", "src")
CONNECT_SECONDS, READ_SECONDS = 10.0, 60.0
STOP_AFTER_CONSECUTIVE_FAILURES = 5
LIST_CALL_USD = 0.0001  # help.openalex.org, read 27 Nov 2026: a list call costs about $0.0001
KEYLESS_REQUESTS_PER_SECOND = 10
NAME = re.compile(r"^[a-z0-9_]{1,40}$")
PARSE_TABLES = ("works", "affiliations", "work_institutions", "institutions")
WORKS_COLUMNS = [
    "pmid",
    "answered",
    "found",
    "openalex_id",
    "chosen",
    "n_works_for_pmid",
    "n_authorships",
    "institutions_distinct_count",
    "n_institutions_listed",
    "single_reason",
    "single_status",
    "source",
    "truncated",
    "count_mismatch",
]
COLUMNS = {
    "works": WORKS_COLUMNS,
    "affiliations": [
        "pmid",
        "openalex_id",
        "oa_string_id",
        "affiliation_text",
        "had_email",
        "join_key",
        "unit_ids",
        "n_authorships",
        "institution_ids",
        "ror_ids",
        "country_codes",
        "n_institutions_without_ror",
        "mapping",
        "inconsistent",
    ],
    "work_institutions": [
        "pmid",
        "openalex_id",
        "institution_openalex_id",
        "ror_id",
        "country_code",
        "n_authorships",
    ],
    "institutions": ["openalex_id", "ror_id", "display_name", "country_code", "type", "lineage"],
}
COMPARE_TABLES = ("strings", "publications", "pub_institutions")
STRING_COLUMNS = [
    "pmid",
    "oa_string_id",
    "oa_string_ids",
    "n_oa_variants",
    "variants_disagree",
    "tier",
    "string_ids",
    "unit_ids",
    "mapping",
    "inconsistent",
    "basis",
    "n_units",
    "n_units_not_listed",
    "n_units_without_institution",
    "compared",
    "our_ror_ids",
    "our_local_ids",
    "oa_institution_ids",
    "oa_ror_ids",
    "oa_n_without_ror",
    "outcome",
    "related",
    "our_top_ids",
    "oa_top_ids",
    "outcome_top",
    "route",
    "routes",
    "country_code",
    "year",
    "period",
    "publication_status",
]
PUBLICATION_COLUMNS = [
    "pmid",
    "year",
    "period",
    "status",
    "both_with_ror",
    "n_units",
    "n_units_not_listed",
    "n_units_without_institution",
    "n_ours_ror",
    "n_ours_local",
    "n_ours_local_rolled_up",
    "n_theirs_ror",
    "n_theirs_without_ror",
    "shared",
    "ours_only",
    "theirs_only",
    "jaccard",
    "shared_top",
    "ours_only_top",
    "theirs_only_top",
    "jaccard_top",
]
PUB_INSTITUTION_COLUMNS = [
    "pmid",
    "period",
    "institution_id",
    "kind",
    "in_ours",
    "in_theirs",
    "route",
    "routes",
    "country_code",
    "in_dump",
    "top_id",
]
SUMMARIES = (
    "coverage",
    "string_tiers",
    "strings_by_basis",
    "strings_overall",
    "strings_by_period",
    "strings_by_country",
    "strings_by_route",
    "publications_overall",
    "publications_by_period",
    "institutions_by_country",
    "institutions_by_route",
    "institutions_by_period",
    "local_vs_ror",
    "unmatched_vs_ror",
)


# --------------------------------------------------------------------------------------
# Write-once helpers (as scripts/revision/l3_ror.py)
# --------------------------------------------------------------------------------------


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git(*args: str) -> str:
    """git's output. Stops on any git error: a failed `git status` must never read as clean."""
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        sys.exit(
            f"git {args[0]} failed (exit {r.returncode}). Run this inside the project's work tree."
        )
    return r.stdout.strip()


def head_commit() -> str:
    commit = git("rev-parse", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        sys.exit("git rev-parse HEAD gave no commit. Stopping.")
    return commit


def require_clean(what: str) -> None:
    if git("status", "--porcelain", "--", *CLEAN_PATHS):
        sys.exit(f"Commit everything under {', '.join(CLEAN_PATHS)} before {what}.")
    head_commit()


def commit_or_none() -> str | None:
    """The commit for a dry run's record; None outside a work tree (a dry run needs none)."""
    r = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return r.stdout.strip() if r.returncode == 0 else None


def rel(path: Path) -> str:
    path = Path(path).resolve()
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def versions() -> dict[str, str]:
    return {
        "python": sys.version.split()[0],
        "httpx": httpx.__version__,
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "pyarrow": __import__("pyarrow").__version__,
    }


def read_only(*paths: Path) -> None:
    for p in paths:
        if p.exists():
            p.chmod(0o444)


def partial(path: Path) -> Path:
    return path.with_name(path.name + ".partial")


def publish(paths: list[Path], lock: bool = True) -> None:
    """Rename each written .partial file into place, in the order given (the file that marks the
    step done goes last), read-only unless this is a dry run."""
    for f in paths:
        if lock:
            read_only(partial(f))
    for f in paths:
        os.replace(partial(f), f)


def modules(stage: str = "tables") -> list[Path]:
    """The code a stage depends on beyond this script: a request on the client (openalex.py)
    and the archive (ror.py); the tables also on L2's cleaning (units_v2.py) and the Wilson
    interval (analysis_v2_1.py)."""
    fetch = [Path(oa.__file__), Path(ror.__file__)]
    if stage == "fetch":
        return fetch
    return [*fetch, Path(units_v2.__file__), Path(analysis_v2_1.__file__)]


def module_hashes(stage: str = "tables") -> dict[str, str]:
    return {f.name: sha(f) for f in modules(stage)}


def check_write_once(outputs: list[Path], done: Path, what: str) -> None:
    """Refuse when the step is done, and name a half-written state and its fix."""
    if done.exists():
        sys.exit(f"{what} has been written already ({rel(done)}). It is written once.")
    left = [f for f in outputs if f.exists() or partial(f).exists()]
    if left:
        names = [rel(f if f.exists() else partial(f)) for f in left]
        sys.exit(
            f"A write of {what} stopped part way: {', '.join(names)} exist without {rel(done)}. "
            "No manifest refers to them. Remove them (they are read-only: rm -f) and run again."
        )


def check_dry_out(out: Path) -> Path:
    """A dry run writes only outside the project tree (the session scratchpad, say): never into
    another step's records, the data, the code or a frozen folder. Returns the resolved path;
    nothing is created or removed here."""
    resolved, root = Path(out).resolve(), ROOT.resolve()
    if resolved == root or root in resolved.parents:
        sys.exit(
            f"A dry run never writes into the project tree ({rel(resolved)}). Give an --out "
            "outside it, such as the session scratchpad."
        )
    return resolved


def prepare_dry_out(out: Path, outputs: list[Path], marker: Path, stage: str) -> None:
    """Ready --out for a dry run's files, just before they are written. A file there with the
    name of one of this run's outputs (or its .partial) is replaced only when `marker`, the
    earlier run's manifest or plan, records a dry run of this script and stage; a read-only file
    is never removed. Anything else stops the run, with nothing removed."""
    check_dry_out(out)
    out.mkdir(parents=True, exist_ok=True)
    present = [g for f in outputs for g in (f, partial(f)) if g.exists()]
    if not present:
        return
    try:
        m = json.loads(marker.read_text())
    except (OSError, ValueError):
        m = None
    ours = (
        isinstance(m, dict)
        and m.get("dry_run") is True
        and m.get("stage") == stage
        and m.get("script") == SCRIPT
    )
    names = ", ".join(g.name for g in present[:5])
    if not ours:
        sys.exit(
            f"{out} holds {names}, which no {stage} dry run of this script recorded "
            f"({marker.name}). Nothing was removed. Give an empty --out."
        )
    locked = [g.name for g in present if not os.access(g, os.W_OK)]
    if locked:
        sys.exit(f"{out} holds read-only {', '.join(locked[:5])}. Nothing was removed.")
    for g in present:
        g.unlink()


# --------------------------------------------------------------------------------------
# Settings and inputs
# --------------------------------------------------------------------------------------


def load_settings(path: Path | None = None) -> dict[str, Any]:
    """The openalex block, after checking the file is decided and the block is one this script
    can honor (no key, a rate limit within the keyless one)."""
    path = CONFIG if path is None else path
    try:
        cfg = yaml.safe_load(Path(path).read_text())
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f" at line {mark.line + 1}" if mark is not None else ""
        sys.exit(
            f"{Path(path).name} does not parse as YAML{where} "
            f"({getattr(e, 'problem', None) or e}). Stopping."
        )
    if not isinstance(cfg, dict) or cfg.get("status") != "decided":
        cfg = cfg if isinstance(cfg, dict) else {}
        sys.exit(
            f"{Path(path).name} reads status: {cfg.get('status')}. The settings must be decided "
            "before any request."
        )
    s = cfg.get("openalex")
    if not isinstance(s, dict):
        sys.exit(f"{Path(path).name} has no openalex block. Stopping.")
    missing = [k for k in ("base_url", "user_agent", "rate_limit", "archive") if k not in s]
    if missing:
        sys.exit(f"The openalex block lacks {missing}. Stopping.")
    if str(s.get("api_key", "none")).lower() not in ("none", "null", ""):
        sys.exit("The settings name an API key; this script sends none. Stopping.")
    if not str(s["base_url"]).startswith("https://"):
        sys.exit("The OpenAlex base URL must be https. Stopping.")
    rps = float(s["rate_limit"]["requests_per_second"])
    if not 0 < rps <= KEYLESS_REQUESTS_PER_SECOND:
        sys.exit(f"requests_per_second must be in (0, {KEYLESS_REQUESTS_PER_SECOND}]. Stopping.")
    if "@" in str(s["user_agent"]):
        sys.exit("The user agent must carry no e-mail address. Stopping.")
    return s


def network_pmids() -> list[str]:
    c = pd.read_parquet(COHORT, columns=["pmid", "in_network_series"])
    ids = c.loc[c["in_network_series"].astype(bool), "pmid"].astype(int).astype(str)
    if ids.duplicated().any():
        sys.exit("The cohort lists a network-series PMID twice. Stopping.")
    return sorted(ids, key=int)


def pmids_sha(pmids: list[str]) -> str:
    return hashlib.sha256("\n".join(sorted(pmids, key=int)).encode()).hexdigest()


def period_of(years: pd.Series, periods: pd.DataFrame) -> pd.Series:
    """The count-balanced period of each year (periods.csv); a year before the first period
    gets "<first year>-<first start - 1>" (1988-2015, as the l3_ror report)."""
    if periods is None or periods.empty:
        raise ValueError("No periods given.")
    first = int(periods["start_year"].min())
    before = f"{int(years.min())}-{first - 1}" if (years < first).any() else ""
    out = pd.Series(before, index=years.index, dtype=object)
    for _, r in periods.iterrows():
        out[years.between(int(r["start_year"]), int(r["end_year"]))] = str(r["period"])
    after = years > int(periods["end_year"].max())
    if after.any():
        raise ValueError(f"{int(after.sum())} years fall after the last period.")
    return out


def publication_info() -> dict[str, dict[str, Any]]:
    c = pd.read_parquet(COHORT, columns=["pmid", "year", "in_network_series"])
    c = c.loc[c["in_network_series"].astype(bool)].copy()
    if not PERIODS.exists():
        sys.exit(f"The periods file {rel(PERIODS)} is missing. Stopping.")
    c["period"] = period_of(c["year"].astype(int), pd.read_csv(PERIODS))
    return {
        str(int(p)): {"year": int(y), "period": per}
        for p, y, per in zip(c["pmid"], c["year"], c["period"], strict=True)
    }


# --------------------------------------------------------------------------------------
# Fetch
# --------------------------------------------------------------------------------------


def from_archive(fn, *args, **kwargs):
    """Call an archive reader; an archive that confirms two filter keys stops with its reason."""
    try:
        return fn(*args, **kwargs)
    except ValueError as e:
        sys.exit(f"The archive: {e} Stopping.")


def fetch_paths() -> dict[str, Path]:
    return {
        "run_start": FETCH_DIR / "run_start.json",
        "invocations": FETCH_DIR / "invocations.jsonl",
        "manifest": FETCH_DIR / "manifest.json",
    }


def archive_path(settings: dict[str, Any]) -> Path:
    return ROOT / settings["archive"]


def run_fingerprint(settings: dict[str, Any], pmids: list[str]) -> dict[str, Any]:
    """What one fetch run is pinned to; a resume refuses if any of it differs."""
    return {
        "settings_sha256": ror.settings_sha(settings),
        "network_pmids": len(pmids),
        "network_pmids_sha256": pmids_sha(pmids),
        "script_sha256": sha(Path(__file__)),
        "modules_sha256": module_hashes("fetch"),
    }


def open_run(settings: dict[str, Any], pmids: list[str], archive: Path) -> dict[str, Any]:
    p = fetch_paths()
    fp = run_fingerprint(settings, pmids)
    if p["run_start"].exists():
        start = json.loads(p["run_start"].read_text())
        changed = [k for k, v in fp.items() if start.get(k) != v]
        if changed:
            sys.exit(
                f"{', '.join(changed)} changed since this fetch run started "
                f"({start.get('started_at')}). One archive holds one run's settings: restore "
                "them, or move the archive and fetch/ aside and start again (the pilot is two "
                "requests). Stopping."
            )
        return start
    if partial(p["run_start"]).exists() and not archive.exists():
        sys.exit(
            f"{rel(partial(p['run_start']))} is left from a start that stopped before any "
            "request. Remove it (rm -f) and run fetch again."
        )
    if archive.exists():
        sys.exit(
            f"{rel(archive)} exists without its run-start record, so the settings of its answers "
            "are unknown. Move it aside and start again. Stopping."
        )
    started = datetime.now(UTC).isoformat(timespec="seconds")
    commit = head_commit()
    run_id = ror.settings_sha({**fp, "started_at": started, "commit": commit})[:16]
    start = {
        "run_id": run_id,
        **fp,
        "started_at": started,
        "commit": commit,
        "config_sha256": sha(CONFIG),
        "cohort_sha256": sha(COHORT),
        "filter_key_candidates": list(oa.FILTER_KEYS),
        "select": list(oa.SELECT),
        "authorship_fields_kept": list(oa.AUTHORSHIP_KEPT),
        "versions": versions(),
    }
    FETCH_DIR.mkdir(parents=True, exist_ok=True)
    partial(p["run_start"]).write_text(json.dumps(start, indent=2, default=str) + "\n")
    publish([p["run_start"]])
    return start


def make_client(
    settings: dict[str, Any],
    archive: Path,
    http: httpx.Client | None = None,
    run_id: str | None = None,
) -> oa.OpenAlexClient:
    """The OpenAlex client from the settings: the generic User-Agent, no key, no mailto. The rate
    limiter starts with the sends the archive holds from the last second."""
    if http is None:
        http = httpx.Client(
            timeout=httpx.Timeout(READ_SECONDS, connect=CONNECT_SECONDS),
            follow_redirects=True,
        )
    http.headers["User-Agent"] = settings["user_agent"]  # generic; no name or address
    limiter = ror.RateLimiter(int(settings["rate_limit"]["requests_per_second"]), 1.0)
    lines, _ = ror.read_archive(archive)
    limiter.preload(ror.recent_send_ages(lines, limiter.window))
    return oa.OpenAlexClient(
        http=http,
        base_url=settings["base_url"],
        archive=ror.Archive(archive, stamp={"run_id": run_id} if run_id else None),
        limiter=limiter,
        retry=ror.RetryPolicy(),
    )


def request_summary(
    lines: list[dict[str, Any]], n_pmids: int, rps: float, status: dict[str, Any]
) -> dict[str, Any]:
    """Measured requests (attempts, retries included), latency and bytes, the projection to
    every PMID from what is answered so far, and the cost of the list calls at the documented
    price (the single-work calls are counted, not priced)."""
    sent = [x for x in lines if int(x.get("attempt") or 0) >= 1]
    lists = [x for x in sent if x.get("kind") == oa.KIND_WORKS]
    singles = [x for x in sent if x.get("kind") == oa.KIND_WORK]
    elapsed = [float(x["elapsed_s"]) for x in sent if x.get("elapsed_s") is not None]
    sizes = [len(json.dumps(x, ensure_ascii=False)) for x in sent]
    answered = max(int(status.get("answered") or 0), 1)
    scale = n_pmids / answered
    proj_list = round(len(lists) * scale)
    proj_single = round(len(singles) * scale)
    by = pd.Series([f"{x.get('kind')} {x.get('status_code')}" for x in sent]).value_counts()
    return {
        "attempts": len(sent),
        "by_kind_and_status": {k: int(v) for k, v in by.items()},
        "list_attempts": len(lists),
        "single_attempts": len(singles),
        "median_elapsed_s": round(float(np.median(elapsed)), 3) if elapsed else None,
        "mean_line_bytes": round(float(np.mean(sizes))) if sizes else None,
        "list_cost_usd_at_documented_price": round(len(lists) * LIST_CALL_USD, 4),
        "projected_list_attempts_all_pmids": proj_list,
        "projected_single_attempts_all_pmids": proj_single,
        "projected_minutes_at_rate_limit": round((proj_list + proj_single) / rps / 60, 1),
        "projected_list_cost_usd": round(proj_list * LIST_CALL_USD, 4),
        "projected_archive_mb": round((proj_list + proj_single) * float(np.mean(sizes)) / 1e6, 1)
        if sizes
        else None,
    }


def fetch_plan(settings: dict[str, Any], pmids: list[str], limit: int | None) -> dict[str, Any]:
    """What a fetch would send now, from the archive as it stands; nothing is sent."""
    archive = archive_path(settings)
    lines, bad = ror.read_archive(archive)
    key = from_archive(oa.confirmed_key, lines)
    order = oa.fetch_order(pmids)
    target = order[:limit] if limit is not None else order
    answered = set(oa.answering_lines(lines, key))
    todo = [p for p in target if p not in answered]
    batches = oa.chunks(todo, oa.MAX_OR_VALUES)
    first = batches[0] if batches else []
    return {
        "network_pmids": len(pmids),
        "network_pmids_sha256": pmids_sha(pmids),
        "target": len(target),
        "already_answered": len(answered & set(target)),
        "to_send": len(todo),
        "list_requests": len(batches),
        "filter_key_confirmed": key,
        "filter_key_candidates": list(oa.FILTER_KEYS),
        "first_batch_urls": {
            k: oa.works_url(settings["base_url"], first, k) for k in oa.FILTER_KEYS if first
        },
        "user_agent": settings["user_agent"],
        "rate_limit_per_second": settings["rate_limit"]["requests_per_second"],
        "archive": rel(archive),
        "archive_lines": len(lines),
        "archive_unparsed_lines": bad,
        "list_cost_usd_at_documented_price": round(len(batches) * LIST_CALL_USD, 4),
        "target_years": None,
    }


def cmd_fetch(args: argparse.Namespace) -> None:
    settings = load_settings()
    pmids = network_pmids()
    if args.limit is not None and args.limit < 1:
        sys.exit("--limit takes a positive number.")
    if args.dry_run:
        out = check_dry_out(Path(args.out)) if args.out else None
        plan = {"stage": "fetch_plan", "dry_run": True, "script": SCRIPT}
        plan |= fetch_plan(settings, pmids, args.limit)
        info = publication_info()
        order = oa.fetch_order(pmids)
        target = order[: args.limit] if args.limit is not None else order
        years = pd.Series([info[p]["year"] for p in target])
        plan["target_years"] = {
            "min": int(years.min()),
            "median": float(years.median()),
            "max": int(years.max()),
            "by_period": pd.Series([info[p]["period"] for p in target])
            .value_counts()
            .sort_index()
            .to_dict(),
        }
        if out is not None:
            prepare_dry_out(out, [out / "fetch_plan.json"], out / "fetch_plan.json", "fetch_plan")
            (out / "fetch_plan.json").write_text(json.dumps(plan, indent=2) + "\n")
        print(json.dumps(plan, indent=2))
        return
    if args.out:
        sys.exit("--out is for a dry run only.")
    p = fetch_paths()
    if p["manifest"].exists():
        sys.exit(f"The fetch is complete ({rel(p['manifest'])}). It is written once.")
    if partial(p["manifest"]).exists():
        sys.exit(f"{rel(partial(p['manifest']))} is left from a stopped write. Remove it (rm -f).")
    require_clean("fetching from OpenAlex")
    archive = archive_path(settings)
    start = open_run(settings, pmids, archive)
    client = make_client(settings, archive, run_id=start["run_id"])
    lines, _ = ror.read_archive(archive)
    rps = float(settings["rate_limit"]["requests_per_second"])
    print(
        f"OpenAlex: {len(pmids)} network-series PMIDs; limit {args.limit or 'none'}; "
        f"{rps:g} requests a second; no key, no mailto; run {start['run_id']}"
    )
    started = datetime.now(UTC).isoformat(timespec="seconds")
    with client.http:
        stats = from_archive(
            oa.run_fetch,
            client,
            lines,
            pmids,
            limit=args.limit,
            stop_after_consecutive_failures=STOP_AFTER_CONSECUTIVE_FAILURES,
            reread=lambda: ror.read_archive(archive)[0],
        )
    with p["invocations"].open("a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "run_id": start["run_id"],
                    "started_at": started,
                    "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
                    "commit": head_commit(),
                    "limit": args.limit,
                    "stats": stats.as_dict(),
                },
                default=str,
            )
            + "\n"
        )
    print(json.dumps(stats.as_dict(), default=str))
    if stats.refused_status:
        sys.exit(
            f"OpenAlex refused the requests (HTTP {stats.refused_status}): an access or budget "
            "limit, not an answer about any work. Nothing more was sent and what was asked stays "
            "unanswered. Re-run later to resume. Stopping."
        )
    if stats.key_unconfirmed:
        sys.exit(
            "No candidate filter key was confirmed (see the probes above and the archive): "
            f"{', '.join(oa.FILTER_KEYS)} were refused or answered with works not asked. Stopping."
        )
    if stats.stopped:
        sys.exit(
            "Stopped: requests failed in a row, so the service is not answering (see the "
            "archive). Re-run to resume; answered PMIDs are not sent again."
        )
    lines, bad = ror.read_archive(archive)
    foreign = sum(1 for x in lines if x.get("run_id") != start["run_id"])
    if foreign:
        sys.exit(f"{foreign} archive lines do not carry this run's id {start['run_id']}. Stopping.")
    status = from_archive(oa.fetch_status, lines, pmids)
    reqs = request_summary(lines, len(pmids), rps, status)
    print(json.dumps({"status": status, "requests": reqs}, default=str))
    if not status["complete"]:
        print(
            f"{status['answered']} of {status['pmids']} PMIDs answered, "
            f"{status['singles_pending']} single fetches pending. The manifest is written when "
            "every PMID is answered; run fetch again (without --limit) to go on."
        )
        return
    manifest = {
        "run_id": start["run_id"],
        "run_started_at": start["started_at"],
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "status": status,
        "requests": reqs,
        "archive": {
            "path": rel(archive),
            "sha256": sha(archive),
            "bytes": archive.stat().st_size,
            "lines": len(lines),
            "unparsed_lines": bad,
        },
        "api": {
            "base_url": settings["base_url"],
            "key": None,
            "mailto": None,
            "user_agent": settings["user_agent"],
            "rate_limit_per_second": rps,
            "select": list(oa.SELECT),
            "per_page": oa.PER_PAGE,
            "max_or_values": oa.MAX_OR_VALUES,
        },
        "run_start_sha256": sha(p["run_start"]),
        "invocations_sha256": sha(p["invocations"]),
        **run_fingerprint(settings, pmids),
        "config_sha256": sha(CONFIG),
        "cohort_sha256": sha(COHORT),
        "versions": versions(),
        "commit": head_commit(),
    }
    partial(p["manifest"]).write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    publish([p["manifest"]])
    read_only(p["invocations"], archive)
    print(f"Fetch complete; filter key {status['filter_key']}; manifest {rel(p['manifest'])}.")


# --------------------------------------------------------------------------------------
# Parse
# --------------------------------------------------------------------------------------


def frame(rows: list[dict[str, Any]], columns: list[str]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    for c in columns:
        if c not in df:
            df[c] = None
    return df[columns]


def parse_frames(rows: dict[str, list[dict[str, Any]]]) -> dict[str, pd.DataFrame]:
    out = {name: frame(rows[name], COLUMNS[name]) for name in PARSE_TABLES}
    w = out["works"]
    for c in ("answered", "found", "chosen", "truncated", "count_mismatch"):
        w[c] = w[c].eq(True)
    for c in ("n_works_for_pmid", "n_authorships", "institutions_distinct_count"):
        w[c] = w[c].astype("Int64")
    w["n_institutions_listed"] = w["n_institutions_listed"].astype("Int64")
    for c in ("openalex_id", "single_reason", "single_status", "source"):
        w[c] = w[c].fillna("").astype(str)
    return out


def parse_counts(f: dict[str, pd.DataFrame]) -> dict[str, Any]:
    w, a = f["works"], f["affiliations"]
    chosen = w.loc[w["chosen"]]
    pmids = w.drop_duplicates("pmid")
    return {
        "pmids": int(w["pmid"].nunique()),
        "answered": int(pmids["answered"].sum()),
        "found": int(w.loc[w["found"], "pmid"].nunique()),
        "not_found": int((pmids["answered"] & ~pmids["found"]).sum()),
        "pmids_with_several_works": int((chosen["n_works_for_pmid"] > 1).sum()),
        "works_fetched_singly": int(w["source"].eq("single").sum()),
        "single_status": w.loc[w["single_reason"].ne(""), "single_status"].value_counts().to_dict(),
        "chosen_truncated": int(chosen["truncated"].sum()),
        "chosen_count_mismatch": int(chosen["count_mismatch"].sum()),
        "affiliation_strings": len(a),
        "strings_with_email_removed": int(a["had_email"].sum()) if len(a) else 0,
        "strings_by_mapping": a["mapping"].value_counts().to_dict() if len(a) else {},
        "strings_inconsistent": int(a["inconsistent"].sum()) if len(a) else 0,
        "strings_with_ror": int(a["ror_ids"].ne("").sum()) if len(a) else 0,
        "work_institutions": len(f["work_institutions"]),
        "institutions_seen": len(f["institutions"]),
        "institutions_with_ror": int(f["institutions"]["ror_id"].ne("").sum()),
    }


def check_fetch_manifest(archive: Path) -> dict[str, Any]:
    p = fetch_paths()
    if not p["manifest"].exists():
        sys.exit("Run fetch to completion first (fetch/manifest.json is missing).")
    m = json.loads(p["manifest"].read_text())
    if sha(archive) != m["archive"]["sha256"]:
        sys.exit("The archive differs from the one the fetch manifest recorded. Stopping.")
    if sha(p["run_start"]) != m["run_start_sha256"]:
        sys.exit("run_start.json differs from the fetch manifest. Stopping.")
    return m


def cmd_parse(args: argparse.Namespace) -> None:
    settings = load_settings()
    if not args.dry_run and (args.out or args.archive):
        sys.exit("--out and --archive are for a dry run only.")
    if args.dry_run and not args.out:
        sys.exit("A dry run needs --out.")
    out = check_dry_out(Path(args.out)) if args.dry_run else PARSE_DIR
    outputs = [out / f"{n}.parquet" for n in PARSE_TABLES]
    done = out / "manifest.json"
    if args.dry_run:
        archive = Path(args.archive) if args.archive else archive_path(settings)
        fetch_manifest = None
    else:
        check_write_once(outputs, done, "The parse")
        require_clean("parsing the OpenAlex archive")
        archive = archive_path(settings)
        fetch_manifest = check_fetch_manifest(archive)
    lines, bad = ror.read_archive(archive)
    pmids = network_pmids()
    if fetch_manifest and fetch_manifest["network_pmids_sha256"] != pmids_sha(pmids):
        sys.exit("The network-series PMIDs differ from the ones fetched. Stopping.")
    status = from_archive(oa.fetch_status, lines, pmids)
    if not status["complete"] and not args.dry_run:
        sys.exit(f"The archive does not answer every PMID ({status['missing']} missing). Stopping.")
    rows = from_archive(oa.parse_archive, lines, pmids)
    frames = parse_frames(rows)
    if args.dry_run:  # every input is read and checked before --out is touched
        prepare_dry_out(out, [*outputs, done], done, "parse")
    out.mkdir(parents=True, exist_ok=True)
    for name, f in zip(PARSE_TABLES, outputs, strict=True):
        frames[name].to_parquet(partial(f), index=False)
    manifest = {
        "stage": "parse",
        "dry_run": bool(args.dry_run),
        "script": SCRIPT,
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "counts": parse_counts(frames),
        "fetch_status": status,
        "archive": {
            "path": rel(archive),
            "sha256": sha(archive) if archive.exists() else None,
            "lines": len(lines),
            "unparsed_lines": bad,
        },
        "fetch_manifest_sha256": sha(fetch_paths()["manifest"]) if fetch_manifest else None,
        "network_pmids_sha256": pmids_sha(pmids),
        "cohort_sha256": sha(COHORT),
        "join_key": "units_v2.normalize_unicode; HTML entities; L2 e-mail rules; whitespace "
        "collapsed; space before , ; . : removed; repeated marks collapsed; ' .;,:' stripped at "
        "both ends; casefold. Second tier: every L2 unit of the string is a unit of the "
        "publication",
        "files_sha256": {f.name: sha(partial(f)) for f in outputs},
        "settings_sha256": ror.settings_sha(settings),
        "script_sha256": sha(Path(__file__)),
        "modules_sha256": module_hashes(),
        "versions": versions(),
        "commit": commit_or_none() if args.dry_run else head_commit(),
    }
    partial(done).write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    publish([*outputs, done], lock=not args.dry_run)
    print(json.dumps(manifest["counts"], default=str))


# --------------------------------------------------------------------------------------
# Compare: summaries
# --------------------------------------------------------------------------------------


def rate(k: int, n: int) -> dict[str, Any]:
    lo, hi = wilson_clipped(int(k), int(n))
    return {
        "rate": round(k / n, 4) if n else float("nan"),
        "ci_low": round(lo, 4) if n else float("nan"),
        "ci_high": round(hi, 4) if n else float("nan"),
    }


def _rates(row: dict[str, Any], specs: tuple[tuple[str, int], ...], n: int) -> None:
    for name, k in specs:
        r = rate(k, n)
        row |= {name: r["rate"], f"{name}_ci_low": r["ci_low"], f"{name}_ci_high": r["ci_high"]}


def string_rows(df: pd.DataFrame, by: str | None) -> pd.DataFrame:
    """Per compared string (the caller picks the basis: the headline tables take the exact one):
    the outcome counts and the agreement rates among strings where both sides name a ROR
    institution, with Wilson 95% intervals; the same after rolling both sides up to their
    top-level ROR parent (top_*)."""
    d = df.loc[df["compared"].astype(bool)]
    groups = [("all", d)] if by is None else list(d.groupby(by, sort=True))
    rows = []
    for key, g in groups:
        n = {o: int(g["outcome"].eq(o).sum()) for o in oa.OUTCOMES}
        nt = {o: int(g["outcome_top"].eq(o).sum()) for o in ("same", "overlap", "different")}
        related = int((g["outcome"].eq("different") & g["related"].astype(bool)).sum())
        both, both_top = n["same"] + n["overlap"] + n["different"], sum(nt.values())
        theirs = g["outcome"].eq("theirs_only")
        row = {"group": key, "strings": len(g), **n, "different_related": related, "both": both}
        _rates(
            row,
            (
                ("exact", n["same"]),
                ("any_shared", n["same"] + n["overlap"]),
                ("same_or_related", n["same"] + n["overlap"] + related),
            ),
            both,
        )
        row["both_top"] = both_top
        top = (("top_exact", nt["same"]), ("top_any_shared", nt["same"] + nt["overlap"]))
        _rates(row, top, both_top)
        row["theirs_only_ours_local"] = int((theirs & g["our_local_ids"].ne("")).sum())
        row["theirs_only_ours_none"] = int((theirs & g["our_local_ids"].eq("")).sum())
        row["with_oa_variants"] = int(pd.to_numeric(g["n_oa_variants"]).gt(1).sum())
        row["inconsistent"] = int(g["inconsistent"].astype(bool).sum())
        rows.append(row)
    return pd.DataFrame(rows)


PUBLICATION_SETS = ("both_with_ror", "all_compared")  # the agreement figure first


def _publication_summary(g: pd.DataFrame) -> dict[str, Any]:
    s, o, t = (int(g[c].sum()) for c in ("shared", "ours_only", "theirs_only"))
    st, ot, tt = (int(g[c].sum()) for c in ("shared_top", "ours_only_top", "theirs_only_top"))
    j, jt = g["jaccard"].dropna(), g["jaccard_top"].dropna()

    def stat(x: pd.Series, f: str) -> float:
        return round(float(getattr(x, f)()), 4) if len(x) else float("nan")

    return {
        "publications": len(g),
        "with_ror_either_side": len(j),
        "shared": s,
        "ours_only": o,
        "theirs_only": t,
        "micro_jaccard": round(oa.jaccard(s, o, t), 4),
        "mean_jaccard": stat(j, "mean"),
        "median_jaccard": stat(j, "median"),
        "identical_sets": int(j.eq(1.0).sum()),
        "identical_share": round(float(j.eq(1.0).mean()), 4) if len(j) else float("nan"),
        "shared_top": st,
        "ours_only_top": ot,
        "theirs_only_top": tt,
        "micro_jaccard_top": round(oa.jaccard(st, ot, tt), 4),
        "mean_jaccard_top": stat(jt, "mean"),
        "median_jaccard_top": stat(jt, "median"),
        "mean_ours_ror": round(float(g["n_ours_ror"].mean()), 3) if len(g) else None,
        "mean_theirs_ror": round(float(g["n_theirs_ror"].mean()), 3) if len(g) else None,
        "ours_local": int(g["n_ours_local"].sum()),
        "ours_local_rolled_up": int(g["n_ours_local_rolled_up"].sum()),
        "theirs_without_ror": int(g["n_theirs_without_ror"].sum()),
    }


def publication_rows(df: pd.DataFrame, by: str | None) -> pd.DataFrame:
    """Per group, two populations of compared publications: both_with_ror (both sides name a
    ROR institution: the agreement figure) and all_compared (a side without one counts as
    Jaccard 0). Each: the ROR institution sets summed, micro-Jaccard (shared over the union,
    summed), mean and median per-publication Jaccard where the union is not empty, and the same
    after rolling both sides up to their top-level ROR parent (*_top)."""
    d = df.loc[df["status"].eq("compared")]
    both = d["both_with_ror"].astype(bool)
    keys = ["all"] if by is None else sorted(d[by].dropna().unique())
    rows = []
    for key in keys:
        g = d if by is None else d.loc[d[by].eq(key)]
        gb = g.loc[both.loc[g.index]]
        for name, sub in zip(PUBLICATION_SETS, (gb, g), strict=True):
            rows.append({"group": key, "set": name, **_publication_summary(sub)})
    return pd.DataFrame(rows)


def institution_rows(df: pd.DataFrame, by: str) -> pd.DataFrame:
    """Institution-publication pairs of the compared publications, by a column: shared, ours
    only, theirs only, micro-Jaccard, the share of our pairs OpenAlex also lists (confirmed)
    and of theirs we also list, with Wilson 95% intervals; local IDs counted apart."""
    d = df.copy()
    if by == "route":
        d["route"] = d["route"].replace("", "(OpenAlex only)")
    rows = []
    for key, g in d.groupby(by, sort=True):
        r = g.loc[g["kind"].eq("ror")]
        s = int((r["in_ours"] & r["in_theirs"]).sum())
        o = int((r["in_ours"] & ~r["in_theirs"]).sum())
        t = int((~r["in_ours"] & r["in_theirs"]).sum())
        conf, back = rate(s, s + o), rate(s, s + t)
        rows.append(
            {
                "group": key,
                "pairs": len(g),
                "shared": s,
                "ours_only": o,
                "theirs_only": t,
                "micro_jaccard": round(oa.jaccard(s, o, t), 4),
                "ours_confirmed": conf["rate"],
                "ours_confirmed_ci_low": conf["ci_low"],
                "ours_confirmed_ci_high": conf["ci_high"],
                "theirs_confirmed": back["rate"],
                "theirs_confirmed_ci_low": back["ci_low"],
                "theirs_confirmed_ci_high": back["ci_high"],
                "ours_local": int(g["kind"].eq("local").sum()),
            }
        )
    out = pd.DataFrame(rows)
    if by == "country_code" and len(out):
        out = out.sort_values(["pairs", "group"], ascending=[False, True])
    return out.reset_index(drop=True)


def registry_names(registry: dict[str, dict[str, Any]]) -> dict[str, str]:
    return {v["ror_id"]: v["display_name"] for v in registry.values() if v.get("ror_id")}


def unit_vs_ror(strings: pd.DataFrame, local: bool, names: dict[str, str]) -> pd.DataFrame:
    """Units (alone in their string) that we leave without a ROR institution, a local ID if
    `local`, none otherwise, where OpenAlex names a ROR institution: candidates for a check."""
    d = strings.loc[
        strings["compared"].astype(bool)
        & strings["n_units"].eq(1)
        & strings["outcome"].eq("theirs_only")
        & (strings["our_local_ids"].ne("") if local else strings["our_local_ids"].eq(""))
    ]
    d = d.assign(unit_id=d["unit_ids"])  # one unit per string here
    cols = ["unit_id", "our_local_ids", "oa_ror_ids"]
    if d.empty:
        return pd.DataFrame(columns=[*cols, "oa_names", "strings", "publications", "route"])
    g = (
        d.groupby(cols, sort=True)
        .agg(
            strings=("oa_string_id", "size"),
            publications=("pmid", "nunique"),
            route=("route", "first"),
        )
        .reset_index()
    )
    oa_names = ["|".join(names.get(r, "") for r in x.split("|")) for x in g["oa_ror_ids"]]
    g.insert(3, "oa_names", oa_names)
    g = g.sort_values(["publications", "unit_id"], ascending=[False, True])
    return g.reset_index(drop=True)


def coverage(
    pubs: pd.DataFrame,
    strings: pd.DataFrame,
    inst: pd.DataFrame,
    occ: pd.DataFrame,
    pub_inst: pd.DataFrame,
) -> pd.DataFrame:
    units = occ["unit_id"].drop_duplicates()
    rows = [("network_pmids", len(pubs))]
    rows += [(f"publications_{k}", int(v)) for k, v in pubs["status"].value_counts().items()]
    rows += [("publications_compared_both_with_ror", int(pubs["both_with_ror"].sum()))]
    rows += [("oa_strings", len(strings))]
    rows += [(f"oa_strings_tier_{k}", int(v)) for k, v in strings["tier"].value_counts().items()]
    joined = strings.loc[strings["tier"].ne("none")]
    by_basis = joined["basis"].value_counts().items()
    rows += [(f"oa_strings_joined_basis_{k}", int(v)) for k, v in by_basis]
    compared = strings.loc[strings["compared"]]
    ror_rows = pub_inst.loc[pub_inst["kind"].eq("ror")]
    off_dump = ror_rows.loc[ror_rows["in_dump"].eq(False)]
    rows += [
        ("oa_strings_compared", len(compared)),
        ("oa_strings_compared_exact_basis", int(compared["basis"].eq(oa.EXACT).sum())),
        ("oa_strings_with_variants", int(pd.to_numeric(strings["n_oa_variants"]).gt(1).sum())),
        ("oa_strings_with_unit_not_listed", int(strings["n_units_not_listed"].gt(0).sum())),
        ("ror_ids_ours_not_in_dump", off_dump.loc[off_dump["in_ours"], "institution_id"].nunique()),
        (
            "ror_ids_theirs_not_in_dump",
            off_dump.loc[off_dump["in_theirs"], "institution_id"].nunique(),
        ),
        ("our_units_in_network_series", len(units)),
        ("our_units_listed_in_table", int(units.isin(set(inst["unit_id"])).sum())),
        ("table_units", len(inst)),
        ("table_units_with_institution", int(inst["institution_id"].ne("").sum())),
        ("table_units_with_local_id", int(inst["institution_id"].str.startswith("LOC-").sum())),
    ]
    rows += [(f"table_route_{k}", int(v)) for k, v in inst["route"].value_counts().items()]
    return pd.DataFrame(rows, columns=["measure", "value"])


def md_table(t: pd.DataFrame, n: int | None = None) -> str:
    t = t if n is None else t.head(n)
    head = "| " + " | ".join(map(str, t.columns)) + " |"
    rule = "| " + " | ".join("---" for _ in t.columns) + " |"
    body = ["| " + " | ".join(map(str, r)) + " |" for r in t.itertuples(index=False)]
    return "\n".join([head, rule, *body])


# --------------------------------------------------------------------------------------
# Compare
# --------------------------------------------------------------------------------------


def check_parse(parse_dir: Path, required: bool) -> dict[str, Any] | None:
    """Re-check the parse tables against their manifest; stop if one differs."""
    f = parse_dir / "manifest.json"
    if not f.exists():
        if required:
            sys.exit("Run parse first (parse/manifest.json is missing).")
        return None
    m = json.loads(f.read_text())
    for name, want in m["files_sha256"].items():
        if sha(parse_dir / name) != want:
            sys.exit(f"{name} differs from the parse manifest. Stopping.")
    if required and m.get("dry_run"):
        sys.exit("The parse tables are a dry run's. Stopping.")
    if m.get("network_pmids_sha256") != pmids_sha(network_pmids()):
        sys.exit("The network-series PMIDs differ from the ones parsed. Stopping.")
    if required:
        fm = fetch_paths()["manifest"]
        if not fm.exists() or sha(fm) != m.get("fetch_manifest_sha256"):
            sys.exit("The fetch manifest differs from the one the parse rests on. Stopping.")
    return m


def read_manifest(man: Path) -> dict[str, Any]:
    try:
        rec = json.loads(man.read_text())
    except (OSError, ValueError) as e:
        sys.exit(f"{rel(man)} cannot be read as JSON ({type(e).__name__}). Stopping.")
    if not isinstance(rec, dict):
        sys.exit(f"{rel(man)} is not a JSON object. Stopping.")
    return rec


def assembled_records(path: Path, set_name: str) -> list[tuple[Path, dict[str, Any], Any]]:
    """The manifests that record an assembled table, each with the hash it records for it:
    the local route's (l3c_local.py assemble: outputs_v2/l3_local/assemble_manifest.json,
    stage assemble, the hash under `outputs` keyed by the table's path; it records the table
    only when that key is there) and the dropped web-search route's
    (outputs_v2/l3_websearch/assemble_<set>_manifest.json, output_sha256; read as written)."""
    found = []
    local = LOCAL_RECORDS / LOCAL_ASSEMBLE_MANIFEST
    if local.exists():
        rec = read_manifest(local)
        outputs = rec.get("outputs")
        if isinstance(outputs, dict) and rel(path) in outputs:
            if rec.get("stage") != "assemble":
                sys.exit(f"{rel(local)} is not an assemble manifest. Stopping.")
            found.append((local, rec, outputs[rel(path)]))
    web = WEB_RECORDS / f"assemble_{set_name}_manifest.json"
    if web.exists():
        rec = read_manifest(web)
        found.append((web, rec, rec.get("output_sha256")))
    return found


def check_institutions_table(path: Path, required: bool) -> dict[str, Any]:
    """The institutions table and the manifest that records it. Two kinds are taken, each equal
    to the hash its manifest records:
    - a first-round l3_ror match table, data/labels_v2/ror/matches_pilot.parquet or
      matches_all.parquet (outputs_v2/l3_ror/match_<set>_manifest.json, matches_sha256); its
      routes are first_round and direct_id;
    - the assembled table, data/labels_v2/ror/unit_institution_<set>.parquet, not a scratch
      run: the final L3 table unit_institution_all.parquet that l3c_local.py assemble writes
      (outputs_v2/l3_local/assemble_manifest.json, its hash under `outputs`; id_kind ror,
      local or none; routes first_round, direct_id, offline_ror, local, not_identifiable), or
      one the dropped web-search route would have recorded
      (outputs_v2/l3_websearch/assemble_<set>_manifest.json, output_sha256). A table both
      manifests record is refused, dry run or not: one table rests on one record.
    Another match table there is refused, dry run or not: its source "affiliation" would read
    as first_round whichever pass made it. A production run refuses any other table, and a
    table without its manifest; a dry run takes them and records what it found."""
    info: dict[str, Any] = {"path": rel(path), "sha256": sha(path), "kind": None, "manifest": None}
    in_ror_dir = path.resolve().parent == ROR_DIR.resolve()
    match = re.fullmatch(r"matches_(\w+)\.parquet", path.name)
    final = re.fullmatch(r"unit_institution_(\w+)\.parquet", path.name)
    if in_ror_dir and match:
        if match.group(1) not in FIRST_ROUND_SETS:
            sys.exit(
                f"{rel(path)} is not a first-round match table (matches_pilot or matches_all). "
                "A later pass's matches enter through the assembled unit_institution table, "
                "whose routes say which pass made each match. Stopping."
            )
        man = ROR_RECORDS / f"match_{match.group(1)}_manifest.json"
        info["kind"] = "first_round_matches"
        records = []
        if man.exists():
            rec = read_manifest(man)
            records = [(man, rec, rec.get("matches_sha256"))]
        looked = [man]
    elif in_ror_dir and final:
        info["kind"] = "assembled"
        records = assembled_records(path, final.group(1))
        looked = [
            LOCAL_RECORDS / LOCAL_ASSEMBLE_MANIFEST,
            WEB_RECORDS / f"assemble_{final.group(1)}_manifest.json",
        ]
    else:
        if required:
            sys.exit(
                f"{rel(path)} is neither a first-round match table nor an assembled "
                f"unit_institution table in {rel(ROR_DIR)}. A comparison rests only on a table "
                "a manifest records. Stopping."
            )
        return info
    if not records:
        if required:
            sys.exit(
                f"{rel(path)} has no manifest (looked in {' and '.join(rel(m) for m in looked)})."
                " Stopping."
            )
        return info
    if len(records) > 1:
        sys.exit(
            f"{rel(path)} is recorded by {len(records)} manifests "
            f"({', '.join(rel(m) for m, _, _ in records)}). One table rests on one record. "
            "Stopping."
        )
    [(man, rec, recorded)] = records
    if recorded != info["sha256"]:
        sys.exit(f"{rel(path)} differs from its manifest ({rel(man)}). Stopping.")
    if required and rec.get("scratch"):
        sys.exit(f"{rel(man)} records a scratch run. Stopping.")
    info["manifest"] = {"path": rel(man), "sha256": sha(man)}
    if man.parent == LOCAL_RECORDS:
        info["manifest"]["counts"] = rec.get("counts")
    return info


def load_ror_tree() -> tuple[oa.RorTree, dict[str, Any]]:
    """ROR's hierarchy from the archived dump that config/institutions_v2_1.yaml names
    (release: dump_path, dump_file), md5 checked against dump_md5. Read locally; nothing is
    fetched."""
    try:
        release = (yaml.safe_load(ROR_CONFIG.read_text()) or {}).get("release") or {}
    except (OSError, yaml.YAMLError) as e:
        sys.exit(f"{rel(ROR_CONFIG)} cannot be read ({type(e).__name__}). Stopping.")
    path = ROOT / str(release.get("dump_path") or "") / str(release.get("dump_file") or "")
    if not release.get("dump_file") or not path.is_file():
        sys.exit(f"The ROR dump {rel(path)} named in {rel(ROR_CONFIG)} is missing. Stopping.")
    data = path.read_bytes()
    md5 = hashlib.md5(data, usedforsecurity=False).hexdigest()
    if md5 != str(release.get("dump_md5") or ""):
        sys.exit(f"The ROR dump {rel(path)} has md5 {md5}, not the one recorded. Stopping.")
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if n.endswith(".json")]
        if len(names) != 1:
            sys.exit(f"{path.name} holds {len(names)} JSON files, not one. Stopping.")
        with z.open(names[0]) as f:
            tree = oa.RorTree(oa.ror_tree_records(json.load(f)))
    info = {
        "path": rel(path),
        "release": release.get("expected"),
        "md5": md5,
        "sha256": hashlib.sha256(data).hexdigest(),
        "records": len(tree.records),
    }
    return tree, info


def read_table(path: Path) -> pd.DataFrame:
    if path.suffix == ".parquet":
        return pd.read_parquet(path)
    if path.suffix == ".csv":
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    sys.exit("The institutions table must be .parquet or .csv.")


def compare_outputs(out: Path) -> list[Path]:
    tables = [out / f"{n}.parquet" for n in COMPARE_TABLES]
    csvs = [out / f"{n}.csv" for n in SUMMARIES]
    return [*tables, *csvs, out / "report.md", out / "manifest.json"]


def cmd_compare(args: argparse.Namespace) -> None:
    settings = load_settings()
    if not NAME.match(args.name or ""):
        sys.exit("--name takes 1-40 lowercase letters, digits or underscores.")
    if not args.dry_run and (args.out or args.parse_dir):
        sys.exit("--out and --parse-dir are for a dry run only.")
    if args.dry_run and not args.out:
        sys.exit("A dry run needs --out.")
    inst_path = Path(args.institutions)
    inst_path = inst_path if inst_path.is_absolute() else ROOT / inst_path
    if not inst_path.exists():
        sys.exit(f"{args.institutions} does not exist.")
    out = check_dry_out(Path(args.out)) if args.dry_run else RECORDS / f"compare_{args.name}"
    outputs = compare_outputs(out)
    done = outputs[-1]
    if not args.dry_run:
        check_write_once(outputs[:-1], done, f"The comparison {args.name}")
        require_clean("comparing with OpenAlex")
    parse_dir = Path(args.parse_dir) if args.parse_dir else PARSE_DIR
    parse_manifest = check_parse(parse_dir, required=not args.dry_run)
    inst_info = check_institutions_table(inst_path, required=not args.dry_run)
    try:
        inst = oa.our_institutions(read_table(inst_path))
    except ValueError as e:
        sys.exit(f"The institutions table: {e} Stopping.")
    tree, dump_info = load_ror_tree()

    pubs = publication_info()
    occ = pd.read_parquet(OCCURRENCES, columns=["pmid", "string_id", "unit_id"])
    occ = occ.assign(pmid=occ["pmid"].astype(str))
    occ = occ.loc[occ["pmid"].isin(set(pubs))].drop_duplicates().reset_index(drop=True)
    su = pd.read_parquet(STRING_UNITS, columns=["string_id", "raw_string"])
    su = su.drop_duplicates("string_id")
    su = su.loc[su["string_id"].isin(set(occ["string_id"]))]
    keys = {s: oa.join_key(r) for s, r in zip(su["string_id"], su["raw_string"], strict=True)}
    t = {n: pd.read_parquet(parse_dir / f"{n}.parquet") for n in PARSE_TABLES}
    for n in ("works", "affiliations", "work_institutions"):
        t[n] = t[n].assign(pmid=t[n]["pmid"].astype(str))
    registry = {r["openalex_id"]: r for r in t["institutions"].to_dict("records")}
    comp = oa.compare(
        occ,
        keys,
        pubs,
        t["works"],
        t["affiliations"],
        t["work_institutions"],
        registry,
        inst,
        tree=tree,
    )
    strings = pd.DataFrame(comp.strings, columns=STRING_COLUMNS)
    publications = pd.DataFrame(comp.publications, columns=PUBLICATION_COLUMNS)
    pub_inst = pd.DataFrame(comp.pub_institutions, columns=PUB_INSTITUTION_COLUMNS)
    for c in ("compared", "related", "inconsistent", "variants_disagree"):
        strings[c] = strings[c].eq(True)
    publications["both_with_ror"] = publications["both_with_ror"].eq(True)
    exact = strings.loc[strings["basis"].eq(oa.EXACT)]  # the headline string tables
    names = registry_names(registry)
    summaries = {
        "coverage": coverage(publications, strings, inst, occ, pub_inst),
        "string_tiers": strings.groupby(["period", "tier"]).size().rename("strings").reset_index(),
        "strings_by_basis": string_rows(strings, "basis"),
        "strings_overall": string_rows(exact, None),
        "strings_by_period": string_rows(exact, "period"),
        "strings_by_country": string_rows(exact, "country_code"),
        "strings_by_route": string_rows(exact, "route"),
        "publications_overall": publication_rows(publications, None),
        "publications_by_period": publication_rows(publications, "period"),
        "institutions_by_country": institution_rows(pub_inst, "country_code"),
        "institutions_by_route": institution_rows(pub_inst, "route"),
        "institutions_by_period": institution_rows(pub_inst, "period"),
        "local_vs_ror": unit_vs_ror(exact, True, names),
        "unmatched_vs_ror": unit_vs_ror(exact, False, names),
    }
    assert list(summaries) == list(SUMMARIES)
    if args.dry_run:  # every input is read and checked before --out is touched
        prepare_dry_out(out, outputs, done, "compare")
    out.mkdir(parents=True, exist_ok=True)
    for name, df in (
        ("strings", strings),
        ("publications", publications),
        ("pub_institutions", pub_inst),
    ):
        df.to_parquet(partial(out / f"{name}.parquet"), index=False)
    for name, df in summaries.items():
        df.to_csv(partial(out / f"{name}.csv"), index=False)
    commit = commit_or_none() if args.dry_run else head_commit()
    so, po = summaries["strings_overall"], summaries["publications_overall"]
    pb = po.loc[po["set"].eq("both_with_ror")] if len(po) else po
    pa = po.loc[po["set"].eq("all_compared")] if len(po) else po
    md = [
        f"# L3 OpenAlex cross-check: {args.name}" + (" (dry run)" if args.dry_run else ""),
        "",
        f"Written {datetime.now(UTC).isoformat(timespec='seconds')} by {SCRIPT}, commit "
        f"{(commit or 'none')[:10]}. Our institutions: {inst_info['path']} (sha256 "
        f"{inst_info['sha256'][:12]}; recorded by "
        f"{(inst_info['manifest'] or {}).get('path') or 'no manifest'}). OpenAlex: "
        f"{rel(parse_dir)} (filter key "
        f"{(parse_manifest or {}).get('fetch_status', {}).get('filter_key')}). ROR hierarchy: "
        f"{dump_info['path']} ({dump_info['release']}).",
        "",
        "Strings join within a publication: first on the normalized raw string (case, spacing, "
        "trailing punctuation and e-mail addresses ignored), then on L2's units of OpenAlex's "
        "string. OpenAlex's variants of one string (one join key) count once. Only strings and "
        "publications whose every unit is in our table are compared. ROR IDs only; local IDs "
        "are counted apart.",
        "",
        "## Coverage",
        "",
        md_table(summaries["coverage"]),
        "",
        "## Per raw affiliation string",
        "",
        "Exact basis only: OpenAlex's affiliations[] maps the string to its institutions, alike "
        "wherever it occurs. exact: the same ROR set; any_shared: at least one ROR ID shared; "
        "same_or_related: also a different institution above or below ours on OpenAlex's "
        "lineage or ROR's parent links, or our top-level parent; top_*: both sides rolled up to "
        "their top-level ROR parent. Rates among strings where both name a ROR institution; "
        "Wilson 95% intervals.",
        "",
        md_table(so),
        "",
        "### By how OpenAlex maps the string (all compared strings)",
        "",
        "authorship: no affiliations[], the authorship's only string; authorship_ambiguous: no "
        "affiliations[], several strings each given all the authorship's institutions; "
        "inconsistent: mapped differently in two authorships or variants; mixed: several kinds. "
        "Unmapped strings are not compared.",
        "",
        md_table(summaries["strings_by_basis"]),
        "",
        "### By route",
        "",
        md_table(summaries["strings_by_route"]),
        "",
        "### By period",
        "",
        md_table(summaries["strings_by_period"]),
        "",
        "## Per publication (ROR institution sets)",
        "",
        "both_with_ror, the agreement figure: compared publications where both sides name a ROR "
        "institution. all_compared adds those where one side names none (Jaccard 0). A work "
        "OpenAlex lists without any institution is coverage (status oa_no_institutions), not "
        "compared. *_top: both sides rolled up to their top-level ROR parent (a local ID of "
        "ours with a ROR top-level parent rolls up to it).",
        "",
        md_table(po),
        "",
        md_table(summaries["publications_by_period"]),
        "",
        "## Institution-publication pairs by route",
        "",
        md_table(summaries["institutions_by_route"]),
        "",
        "## By country (20 largest)",
        "",
        md_table(summaries["institutions_by_country"], 20),
        "",
        f"Units with a local ID where OpenAlex names a ROR institution (exact basis): "
        f"{len(summaries['local_vs_ror'])}; units without an institution where it does: "
        f"{len(summaries['unmatched_vs_ror'])} (local_vs_ror.csv, unmatched_vs_ror.csv).",
        "",
    ]
    partial(out / "report.md").write_text("\n".join(md))
    written = outputs[:-1]

    def first(t: pd.DataFrame, col: str) -> Any:
        """The first row's value as a JSON value (numpy scalars made native, NaN null)."""
        if not len(t):
            return None
        v = t[col].iloc[0]
        v = v.item() if hasattr(v, "item") else v
        return None if isinstance(v, float) and v != v else v

    manifest = {
        "stage": "compare",
        "name": args.name,
        "dry_run": bool(args.dry_run),
        "script": SCRIPT,
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "institutions_table": inst_info,
        "institutions_by_route": inst["route"].value_counts().to_dict(),
        "headline": {
            "strings_compared": int(strings["compared"].sum()),
            "strings_compared_exact_basis": int(exact["compared"].sum()),
            "string_exact": first(so, "exact"),
            "string_any_shared": first(so, "any_shared"),
            "string_top_exact": first(so, "top_exact"),
            "publications_compared": int(publications["status"].eq("compared").sum()),
            "publications_both_with_ror": first(pb, "publications"),
            "publication_micro_jaccard": first(pb, "micro_jaccard"),
            "publication_micro_jaccard_top": first(pb, "micro_jaccard_top"),
            "publication_micro_jaccard_all_compared": first(pa, "micro_jaccard"),
            "publications_oa_no_institutions": int(
                publications["status"].eq("oa_no_institutions").sum()
            ),
        },
        "parse_manifest_sha256": sha(parse_dir / "manifest.json")
        if (parse_dir / "manifest.json").exists()
        else None,
        "parse_files_sha256": {
            f"{n}.parquet": sha(parse_dir / f"{n}.parquet") for n in PARSE_TABLES
        },
        "ror_dump": dump_info,
        "inputs_sha256": {
            rel(p): sha(p) for p in (COHORT, STRING_UNITS, OCCURRENCES, PERIODS, ROR_CONFIG)
        },
        "files_sha256": {f.name: sha(partial(f)) for f in written},
        "settings_sha256": ror.settings_sha(settings),
        "script_sha256": sha(Path(__file__)),
        "modules_sha256": module_hashes(),
        "versions": versions(),
        "commit": commit,
    }
    partial(done).write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    publish(outputs, lock=not args.dry_run)
    print(json.dumps(manifest["headline"], default=str))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--limit", type=int, default=None)
    f.add_argument("--dry-run", action="store_true")
    f.add_argument("--out", default=None)
    p = sub.add_parser("parse")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--out", default=None)
    p.add_argument("--archive", default=None)
    c = sub.add_parser("compare")
    c.add_argument("--institutions", required=True)
    c.add_argument("--name", required=True)
    c.add_argument("--dry-run", action="store_true")
    c.add_argument("--out", default=None)
    c.add_argument("--parse-dir", default=None)
    args = ap.parse_args(argv)
    {"fetch": cmd_fetch, "parse": cmd_parse, "compare": cmd_compare}[args.cmd](args)


if __name__ == "__main__":
    main()
