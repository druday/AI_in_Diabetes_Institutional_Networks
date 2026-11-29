"""Plan step L3: match the labeling units to ROR institutions (pilot first).

The settings are in config/institutions_v2_1.yaml, written before any match. Every subcommand
stops unless that file says `status: decided` and everything under scripts/revision, config and
src is committed. Only `match` goes online (the ROR API); it runs in Uday's own terminal.

Subcommands:
    pilot-draw            once. Draws the pilot from data/labels_v2/units.parquet with the
                          config's seed: n_random at random from every unit, n_common at random
                          from the units on 5+ publications not already drawn, and (if set)
                          every unit with a ROR ID in its text, as a known-answer check.
                          Writes data/labels_v2/ror/pilot_units.txt, pilot_draw.parquet and
                          outputs_v2/l3_ror/pilot_draw_manifest.json (read-only).
    match --set S         S is pilot or all. Sends one affiliation request per unit and one
                          record request per direct ROR ID, then fetches the records the
                          successor and parent walks need. Before the first request it writes
                          outputs_v2/l3_ror/match_S_run_start.json (read-only): the hashes of
                          the settings, the unit table, the set's unit IDs, this script and the
                          ror module, and the commit. A resume refuses if any hash differs, so
                          one archive holds answers from one set of settings. Every attempt goes
                          to data/labels_v2/ror/archive_S.jsonl (append-only; each line carries
                          the run-start id; never the client ID). Resumable: a re-run sends only
                          what has no final answer yet. When every unit has an answer and no
                          request failed, writes data/labels_v2/ror/matches_S.parquet and then
                          outputs_v2/l3_ror/match_S_manifest.json (each written under a
                          .partial name and renamed) and makes them and the archive read-only.
                          --accept-errors writes the table although some units have status
                          error or a problem (a record not fetched); the manifest lists them.
                          Client ID: the ROR_CLIENT_ID environment variable, if set.
    report --set S        once per set. Re-checks every hash in the match manifest and the
                          pilot draw (settings, config, unit table, archive, matches, pilot
                          files) before reading them. Writes outputs_v2/l3_ror/S_report.md and
                          CSVs (match
                          rate overall, by status, matching type, country, period of first
                          publication, common versus rare, direct matches, requests and the
                          projection for the full run); for the pilot, the audit sample of 100
                          (pilot_audit_100.csv: unit text beside the proposed institution, for
                          a correctness check).

Usage:
    python scripts/revision/l3_ror.py pilot-draw
    python scripts/revision/l3_ror.py match --set pilot
    python scripts/revision/l3_ror.py report --set pilot
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import ror  # noqa: E402
from ai_diabetology.analysis_v2_1 import wilson_clipped  # noqa: E402

CONFIG = ROOT / "config/institutions_v2_1.yaml"
UNITS = ROOT / "data/labels_v2/units.parquet"
ROR_DIR = ROOT / "data/labels_v2/ror"
RECORDS = ROOT / "outputs_v2/l3_ror"
PILOT_IDS = ROR_DIR / "pilot_units.txt"
PILOT_DRAW = ROR_DIR / "pilot_draw.parquet"
PILOT_MANIFEST = RECORDS / "pilot_draw_manifest.json"
CLEAN_PATHS = ("scripts/revision", "config", "src")
SETS = ("pilot", "all")
MAX_RECORD_ROUNDS = 25
REPORT_TABLES = (
    "overall",
    "by_status",
    "by_matching_type",
    "by_country",
    "by_period",
    "common_vs_rare",
    "by_type",
)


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
    """Stop unless every revision script, config file and pipeline module is committed, and
    HEAD names a commit."""
    if git("status", "--porcelain", "--", *CLEAN_PATHS):
        sys.exit(f"Commit everything under {', '.join(CLEAN_PATHS)} before {what}.")
    head_commit()


def load_config(path: Path | None = None) -> dict[str, Any]:
    path = CONFIG if path is None else path
    cfg = yaml.safe_load(Path(path).read_text())
    if cfg.get("status") != "decided":
        sys.exit(
            f"{Path(path).name} reads status: {cfg.get('status')}. The rules are proposed; "
            "Uday confirms them and the status is set to decided before any draw or request."
        )
    return cfg


def rel(path: Path) -> str:
    """The path relative to the project folder (absolute if outside it)."""
    path = Path(path).resolve()
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def versions() -> dict[str, str]:
    return {
        "python": sys.version.split()[0],
        "httpx": httpx.__version__,
        "numpy": np.__version__,
        "pandas": pd.__version__,
    }


def read_only(*paths: Path) -> None:
    for p in paths:
        if p.exists():
            p.chmod(0o444)


def partial(path: Path) -> Path:
    """Where a write-once file is written before it is renamed into place."""
    return path.with_name(path.name + ".partial")


def publish(paths: list[Path]) -> None:
    """Make each written .partial file read-only and rename it into place, in the order given
    (the file that marks the step done goes last)."""
    for f in paths:
        read_only(partial(f))
    for f in paths:
        os.replace(partial(f), f)


def settings_of(cfg: dict[str, Any]) -> dict[str, Any]:
    """Every setting in the config but its status (hashed at the run start, re-checked)."""
    return {k: v for k, v in cfg.items() if k != "status"}


def modules() -> list[Path]:
    """The code a match request depends on beyond this script."""
    return [Path(ror.__file__), Path(ror.__file__).with_name("units_v2.py")]


# --------------------------------------------------------------------------------------
# Pilot draw
# --------------------------------------------------------------------------------------


def draw_pilot(units: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
    """The pilot (unit_id, sample, pi_conditional). The frame is sorted first, so the draw
    depends only on the set of units, their publication counts and the seed.

    pi_conditional is the chance of selection in the row's own draw, given the draws before it:
    n_random / units for the random sample, n_common / pool for the common sample (pool: the
    common units not drawn at random), 1 for the direct units. It is not the marginal inclusion
    probability of a common unit, which also counts its chance in the random draw."""
    u = units.sort_values("unit_id").reset_index(drop=True)
    if u["unit_id"].duplicated().any():
        sys.exit("The unit table holds a unit twice. Stopping.")
    n_random, n_common = int(cfg["n_random"]), int(cfg["n_common"])
    rng = np.random.default_rng(int(cfg["seed"]))
    ids = u["unit_id"].to_numpy()
    if n_random > len(ids):
        sys.exit(f"Cannot draw {n_random} from {len(ids)} units. Stopping.")
    random_ids = set(rng.choice(ids, size=n_random, replace=False)) if n_random else set()
    common = u.loc[u["n_pubs"] >= int(cfg["common_min_pubs"]), "unit_id"].to_numpy()
    pool = np.array([x for x in common if x not in random_ids])
    if n_common > len(pool):
        sys.exit(f"Cannot draw {n_common} common units from {len(pool)}. Stopping.")
    common_ids = set(rng.choice(pool, size=n_common, replace=False)) if n_common else set()
    rows = []
    pi_r = n_random / len(ids)
    pi_c = n_common / len(pool) if len(pool) else 0.0
    for x in sorted(random_ids):
        rows.append({"unit_id": x, "sample": "random", "pi_conditional": pi_r})
    for x in sorted(common_ids):
        rows.append({"unit_id": x, "sample": "common", "pi_conditional": pi_c})
    if cfg.get("include_direct"):
        drawn = random_ids | common_ids
        direct = u.loc[u["ror_ids_in_text"].fillna("").ne(""), "unit_id"]
        for x in sorted(set(direct) - drawn):
            rows.append({"unit_id": x, "sample": "direct", "pi_conditional": 1.0})
    return pd.DataFrame(rows, columns=["unit_id", "sample", "pi_conditional"])


def cmd_pilot_draw(_: argparse.Namespace) -> None:
    if PILOT_IDS.exists() or PILOT_DRAW.exists() or PILOT_MANIFEST.exists():
        sys.exit("The pilot has been drawn already. It is drawn once.")
    require_clean("drawing the pilot")
    cfg = load_config()
    pcfg = cfg["pilot"]
    units = pd.read_parquet(UNITS, columns=["unit_id", "n_pubs", "ror_ids_in_text"])
    draw = draw_pilot(units, pcfg)
    if not draw.equals(draw_pilot(units, pcfg)):
        sys.exit("The draw is not reproducible. Stopping.")
    ROR_DIR.mkdir(parents=True, exist_ok=True)
    RECORDS.mkdir(parents=True, exist_ok=True)
    draw.to_parquet(PILOT_DRAW, index=False)
    PILOT_IDS.write_text("\n".join(sorted(draw["unit_id"])) + "\n")
    manifest = {
        "drawn_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "units_table_sha256": sha(UNITS),
        "units_in_table": len(units),
        "common_in_table": int((units["n_pubs"] >= int(pcfg["common_min_pubs"])).sum()),
        "direct_in_table": int(units["ror_ids_in_text"].fillna("").ne("").sum()),
        "by_sample": draw["sample"].value_counts().to_dict(),
        "total": len(draw),
        "seed": int(pcfg["seed"]),
        "pilot_settings": pcfg,
        "pilot_settings_sha256": ror.settings_sha(pcfg),
        "config_sha256": sha(CONFIG),
        "files_sha256": {rel(p): sha(p) for p in (PILOT_DRAW, PILOT_IDS)},
        "script": rel(Path(__file__)),
        "script_sha256": sha(Path(__file__)),
        "versions": versions(),
        "commit": head_commit(),
    }
    PILOT_MANIFEST.write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    read_only(PILOT_DRAW, PILOT_IDS, PILOT_MANIFEST)
    print(json.dumps({k: manifest[k] for k in ("drawn_at", "by_sample", "total")}))


def check_pilot_draw(cfg: dict[str, Any]) -> list[str]:
    """The pilot's unit IDs, after checking that the drawn files and settings are the ones
    recorded at the draw."""
    if not PILOT_MANIFEST.exists():
        sys.exit("Draw the pilot first (pilot-draw).")
    m = json.loads(PILOT_MANIFEST.read_text())
    if ror.settings_sha(cfg["pilot"]) != m["pilot_settings_sha256"]:
        sys.exit("The pilot settings changed after the draw. Stopping.")
    if sha(UNITS) != m["units_table_sha256"]:
        sys.exit("The unit table differs from the one the pilot was drawn from. Stopping.")
    for p in (PILOT_DRAW, PILOT_IDS):
        if sha(p) != m["files_sha256"][rel(p)]:
            sys.exit(f"{p.name} differs from the drawn file. Stopping.")
    return PILOT_IDS.read_text().split()


# --------------------------------------------------------------------------------------
# Match
# --------------------------------------------------------------------------------------


def paths_for(set_name: str) -> dict[str, Path]:
    return {
        "archive": ROR_DIR / f"archive_{set_name}.jsonl",
        "matches": ROR_DIR / f"matches_{set_name}.parquet",
        "manifest": RECORDS / f"match_{set_name}_manifest.json",
        "run_start": RECORDS / f"match_{set_name}_run_start.json",
        "invocations": RECORDS / f"match_{set_name}_invocations.jsonl",
    }


def check_direct_ids(units: pd.DataFrame) -> None:
    """Stop before any request if a unit's ror_ids_in_text holds more than one ID or a value that
    is not a ROR ID: the direct rule takes exactly one, and none may be dropped silently."""
    bad = []
    for uid, value in zip(units["unit_id"], units["ror_ids_in_text"], strict=True):
        try:
            ror.direct_id(value)
        except ValueError as e:
            bad.append(f"{uid}: {e}")
    if bad:
        sys.exit(
            f"{len(bad)} units have an unusable ROR ID in their text. Stopping.\n"
            + "\n".join(bad[:20])
        )


def run_fingerprint(set_name: str, cfg: dict[str, Any], units: pd.DataFrame) -> dict[str, Any]:
    """What one match run is pinned to; a resume refuses if any of it differs."""
    ids = "\n".join(sorted(map(str, units["unit_id"]))).encode()
    return {
        "set": set_name,
        "settings_sha256": ror.settings_sha(settings_of(cfg)),
        "units_table_sha256": sha(UNITS),
        "unit_ids_sha256": hashlib.sha256(ids).hexdigest(),
        "pilot_draw_manifest_sha256": sha(PILOT_MANIFEST) if set_name == "pilot" else None,
        "script_sha256": sha(Path(__file__)),
        "modules_sha256": {f.name: sha(f) for f in modules()},
    }


def open_run(set_name: str, cfg: dict[str, Any], units: pd.DataFrame, p: dict[str, Path]):
    """The run-start record: written before the first request of a set, re-checked on every
    resume. The commit is recorded, not pinned: a commit elsewhere (TASKS.md) must not block a
    multi-day run, while the code and settings that shape a request are pinned by their hashes."""
    fp = run_fingerprint(set_name, cfg, units)
    if p["run_start"].exists():
        start = json.loads(p["run_start"].read_text())
        changed = [k for k, v in fp.items() if start.get(k) != v]
        if changed:
            sys.exit(
                f"{', '.join(changed)} changed since this match run started "
                f"({start.get('started_at')}). One archive holds one run's settings: restore "
                f"them, or start the set again with a new archive. Stopping."
            )
        return start
    if partial(p["run_start"]).exists() and not p["archive"].exists():
        sys.exit(
            f"{rel(partial(p['run_start']))} is left from a start that stopped before any "
            "request. Remove it (rm -f) and run match again."
        )
    if p["archive"].exists():
        sys.exit(
            f"{p['archive'].name} exists without its run-start record, so the settings of its "
            "answers are unknown. Move it aside and start the set again. Stopping."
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
        "versions": versions(),
    }
    RECORDS.mkdir(parents=True, exist_ok=True)
    partial(p["run_start"]).write_text(json.dumps(start, indent=2, default=str) + "\n")
    publish([p["run_start"]])
    return start


def units_for(set_name: str, cfg: dict[str, Any]) -> pd.DataFrame:
    units = pd.read_parquet(UNITS, columns=["unit_id", "unit_text", "unit_key", "ror_ids_in_text"])
    if set_name == "pilot":
        ids = set(check_pilot_draw(cfg))
        units = units.loc[units["unit_id"].isin(ids)]
        if len(units) != len(ids):
            sys.exit("Some pilot units are not in the unit table. Stopping.")
    return units.sort_values("unit_id").reset_index(drop=True)


def make_client(
    cfg: dict[str, Any],
    archive_path: Path,
    http: httpx.Client | None = None,
    run_id: str | None = None,
):
    """The ROR client from the config. The client ID, if set, is read from the environment and
    used only as a request header; the archive refuses any line that holds it. The rate limiter
    starts with the sends the archive holds from the last window, so a quick resume stays under
    the limit."""
    reg = cfg["registry"]
    try:
        client_id = ror.check_client_id(os.environ.get(reg["client_id_env"]))
    except ValueError as e:
        sys.exit(f"{reg['client_id_env']}: {e}")
    limit = cfg["rate_limit"]["with_client_id" if client_id else "without_client_id"]
    timeouts = cfg["timeouts"]
    if http is None:
        http = httpx.Client(
            timeout=httpx.Timeout(timeouts["read_seconds"], connect=timeouts["connect_seconds"]),
            headers={"User-Agent": reg["user_agent"]},
            follow_redirects=False,
        )
    limiter = ror.RateLimiter(int(limit["requests"]), float(limit["window_seconds"]))
    lines, _ = ror.read_archive(archive_path)
    limiter.preload(ror.recent_send_ages(lines, limiter.window))
    client = ror.RorClient(
        http=http,
        base_url=reg["base_url"],
        archive=ror.Archive(
            archive_path, secrets=[client_id], stamp={"run_id": run_id} if run_id else None
        ),
        limiter=limiter,
        retry=ror.RetryPolicy.from_config(cfg["retries"]),
        strategy=reg.get("strategy") or None,
        client_id=client_id,
        client_id_header=reg["client_id_header"],
    )
    return client, limit


def run_match(
    client: ror.RorClient, units: pd.DataFrame, cfg: dict[str, Any], archive_path: Path
) -> dict[str, Any]:
    """Affiliation requests, then direct-ID records, then the records the walks need. Returns
    the request counts; resumable from the archive."""
    stop = int(cfg["retries"]["stop_after_consecutive_failures"])
    never_email = bool(cfg["acceptance"].get("never_send_email", True))
    retry_status = client.retry.retry_status
    lines, _ = ror.read_archive(archive_path)
    out: dict[str, Any] = {}
    pairs = list(zip(units["unit_id"], units["unit_text"], strict=True))
    done = ror.answered_keys(lines, "affiliation", retry_status)
    tried = ror.tried_keys(lines, "affiliation")
    jobs = ror.affiliation_jobs(client, pairs, never_email)
    stats = ror.run_requests(client, jobs, done, stop, tried=tried)
    out["affiliation"] = vars(stats)
    if stats.stopped:
        return out
    direct = {ror.direct_id(x) for x in units["ror_ids_in_text"]} - {""}
    attempted: set[str] = set()
    for round_no in range(MAX_RECORD_ROUNDS):
        lines, _ = ror.read_archive(archive_path)
        cache = ror.record_cache(lines)
        done = ror.answered_keys(lines, "record", retry_status)
        tried = ror.tried_keys(lines, "record")
        rows = ror.build_matches(units.to_dict("records"), lines, cache)
        start = {r["matched_ror_id"] for r in rows if r["status"] == "matched"}
        missing_direct = direct - set(cache) - done
        need = (ror.needed_records(start, cache, unavailable=done) | missing_direct) - attempted
        if not need:
            break
        attempted |= need
        jobs = ror.record_jobs(client, need)
        stats = ror.run_requests(client, jobs, done, stop, tried=tried, proper=(200, 404))
        out[f"records_round_{round_no + 1}"] = vars(stats)
        if stats.stopped:
            break
    else:
        out["records_rounds_exhausted"] = True
    return out


def match_counts(table: pd.DataFrame) -> dict[str, Any]:
    return {
        "units": len(table),
        "by_status": table["status"].value_counts().to_dict(),
        "by_source": table.loc[table["source"].ne(""), "source"].value_counts().to_dict(),
        "by_successor_rule": table["successor_rule"].replace("", "n/a").value_counts().to_dict(),
        "by_top_parent_rule": table["top_parent_rule"].replace("", "n/a").value_counts().to_dict(),
        "direct_rule": table.loc[table["direct_rule"].ne(""), "direct_rule"]
        .value_counts()
        .to_dict(),
    }


def archive_counts(lines: list[dict[str, Any]]) -> dict[str, Any]:
    df = pd.DataFrame(
        [
            {"kind": x.get("kind"), "code": str(x.get("status_code")), "sent_at": x.get("sent_at")}
            for x in lines
        ]
    )
    if df.empty:
        return {"lines": 0}
    return {
        "lines": len(df),
        "by_kind_and_status": {
            f"{k} {c}": int(n) for (k, c), n in df.groupby(["kind", "code"]).size().items()
        },
        "first_sent_at": df["sent_at"].dropna().min(),
        "last_sent_at": df["sent_at"].dropna().max(),
    }


def check_match_not_written(p: dict[str, Path]) -> None:
    """Refuse when the set's matches are written, and name a half-written state and its fix."""
    if p["manifest"].exists():
        sys.exit(
            f"The matches have been written already ({p['manifest'].name}). They are written once."
        )
    leftovers = [
        f for f in (p["matches"], partial(p["matches"]), partial(p["manifest"])) if f.exists()
    ]
    if leftovers:
        sys.exit(
            "A write of the match table stopped part way: "
            + ", ".join(rel(f) for f in leftovers)
            + f" exist without {rel(p['manifest'])}. No manifest refers to them. Remove them "
            "(they are read-only: rm -f) and run match again; the table is rebuilt from the "
            "archive and nothing is re-sent."
        )


def problem_summary(table: pd.DataFrame, counts: dict[str, Any]) -> dict[str, Any]:
    """Units with status error or a problem (a request that failed for good), by kind."""
    err = table["status"].eq("error")
    prob = table["problem"].ne("")
    kinds: dict[str, int] = {}
    for text in table.loc[prob, "problem"]:
        for piece in text.split("; "):
            k = " ".join(piece.split()[:2])
            kinds[k] = kinds.get(k, 0) + 1
    listed = table.loc[err | prob, ["unit_id", "status", "error", "problem"]]
    return {
        "units_with_status_error": int(err.sum()),
        "status_error_by_reason": table.loc[err, "error"].value_counts().to_dict(),
        "units_with_a_problem": int(prob.sum()),
        "problems_by_kind": kinds,
        "records_rounds_exhausted": bool(counts.get("records_rounds_exhausted", False)),
        "units": listed.to_dict("records"),
    }


def cmd_match(args: argparse.Namespace) -> None:
    p = paths_for(args.set)
    check_match_not_written(p)
    require_clean(f"matching the {args.set} set")
    cfg = load_config()
    units = units_for(args.set, cfg)
    check_direct_ids(units)
    start = open_run(args.set, cfg, units, p)
    client, limit = make_client(cfg, p["archive"], run_id=start["run_id"])
    print(
        f"{args.set}: {len(units)} units; client ID {'set' if client.client_id else 'not set'}; "
        f"limit {limit['requests']} per {limit['window_seconds']} s; run {start['run_id']}"
    )
    started = datetime.now(UTC).isoformat(timespec="seconds")
    with client.http:
        counts = run_match(client, units, cfg, p["archive"])
    print(json.dumps(counts))
    with p["invocations"].open("a", encoding="utf-8") as f:
        invocation = {
            "run_id": start["run_id"],
            "started_at": started,
            "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "commit": head_commit(),
            "client_id_used": bool(client.client_id),
            "rate_limit": limit,
            "requests": counts,
        }
        f.write(json.dumps(invocation, default=str) + "\n")
    if any(v.get("stopped") for v in counts.values() if isinstance(v, dict)):
        sys.exit(
            "Stopped: units never tried before failed in a row, so the service is not answering "
            "(see the archive). Re-run to resume; units that failed before do not count toward "
            "this stop."
        )
    lines, bad = ror.read_archive(p["archive"])
    foreign = sum(1 for x in lines if x.get("run_id") != start["run_id"])
    if foreign:
        sys.exit(f"{foreign} archive lines do not carry this run's id {start['run_id']}. Stopping.")
    cache = ror.record_cache(lines)
    table = pd.DataFrame(ror.build_matches(units.to_dict("records"), lines, cache))
    table = table[ror.MATCH_COLUMNS]
    problems = problem_summary(table, counts)
    n_bad = int((table["status"].eq("error") | table["problem"].ne("")).sum())
    if (n_bad or problems["records_rounds_exhausted"]) and not args.accept_errors:
        print(json.dumps(match_counts(table)))
        print(json.dumps({k: v for k, v in problems.items() if k != "units"}, default=str))
        sys.exit(
            f"{n_bad} units have status error or a problem (a request that failed)"
            + (", and the record rounds ran out" if problems["records_rounds_exhausted"] else "")
            + ". Re-run to retry them, or pass --accept-errors to write the table with them "
            "listed in the manifest."
        )
    RECORDS.mkdir(parents=True, exist_ok=True)
    table.to_parquet(partial(p["matches"]), index=False)
    rel_cfg = cfg["release"]
    manifest = {
        "set": args.set,
        "run_id": start["run_id"],
        "run_started_at": start["started_at"],
        "this_invocation_started_at": started,
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **match_counts(table),
        "accept_errors": bool(args.accept_errors),
        "problems": problems,
        "requests_this_run": counts,
        "archive": {
            "path": rel(p["archive"]),
            "sha256": sha(p["archive"]),
            "bytes": p["archive"].stat().st_size,
            "unparsed_lines": bad,
            **archive_counts(lines),
        },
        "registry": {k: cfg["registry"][k] for k in ("base_url", "api_version", "strategy")},
        "client_id_used": bool(client.client_id),
        "rate_limit": limit,
        "release": {
            "expected": rel_cfg["expected"],
            "dump_file": rel_cfg["dump_file"],
            **ror.release_check(cache, rel_cfg["release_date"]),
        },
        "matches_sha256": sha(partial(p["matches"])),
        "run_start_sha256": sha(p["run_start"]),
        "invocations_sha256": sha(p["invocations"]),
        "config_sha256": sha(CONFIG),
        "settings_sha256": ror.settings_sha(settings_of(cfg)),
        "units_table_sha256": sha(UNITS),
        "pilot_draw_manifest_sha256": sha(PILOT_MANIFEST) if args.set == "pilot" else None,
        "script_sha256": sha(Path(__file__)),
        "module_sha256": sha(Path(ror.__file__)),
        "versions": versions(),
        "commit": head_commit(),
    }
    partial(p["manifest"]).write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    publish([p["matches"], p["manifest"]])  # the manifest last: it marks the step done
    read_only(p["invocations"])
    if cfg["archive"].get("read_only_when_finished", True):
        read_only(p["archive"])
    print(json.dumps({k: manifest[k] for k in ("units", "by_status", "by_source")}))
    print(json.dumps(manifest["release"]))


# --------------------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------------------


def period_of(years: pd.Series, periods: pd.DataFrame, before: str) -> pd.Series:
    """The count-balanced period of each year; years before the first period get `before`."""
    if periods is None or periods.empty:
        raise ValueError("No periods given.")
    out = pd.Series(before, index=years.index, dtype=object)
    for _, r in periods.iterrows():
        inside = years.between(int(r["start_year"]), int(r["end_year"]))
        out[inside] = str(r["period"])
    return out


def rate_rows(df: pd.DataFrame, by: str | None, label: str) -> pd.DataFrame:
    """Matched share with Wilson 95% interval, by a column (or overall)."""
    groups = [("all", df)] if by is None else list(df.groupby(by, sort=True))
    rows = []
    for key, g in groups:
        n, k = len(g), int(g["status"].eq("matched").sum())
        lo, hi = wilson_clipped(k, n)
        rows.append(
            {
                "sample": label,
                "group": key,
                "units": n,
                "matched": k,
                "match_rate": round(k / n, 4) if n else float("nan"),
                "ci_low": round(lo, 4),
                "ci_high": round(hi, 4),
                "unresolved": int(g["status"].eq("unresolved").sum()),
                "no_candidates": int(g["status"].eq("no_candidates").sum()),
                "error": int(g["status"].eq("error").sum()),
                "pubs": int(g["n_pubs"].sum()),
                "pubs_matched": int(g.loc[g["status"].eq("matched"), "n_pubs"].sum()),
            }
        )
    return pd.DataFrame(rows)


def audit_sample(df: pd.DataFrame, n: int, seed: int) -> pd.DataFrame:
    """n units in four cells (matched or not, common or rare), n/4 each; a short cell is
    filled from the others in a fixed order. Shown with the text and the proposed institution
    (a correctness check, not blind labeling)."""
    rng = np.random.default_rng(seed)
    d = df.sort_values("unit_id").copy()
    d["cell"] = np.where(d["status"].eq("matched"), "matched", "not matched") + " / " + d["freq"]
    order = ["matched / common", "matched / rare", "not matched / common", "not matched / rare"]
    pools = {c: list(d.loc[d["cell"].eq(c), "unit_id"]) for c in order}
    take = {c: min(n // 4, len(pools[c])) for c in order}
    left = n - sum(take.values())
    while left > 0 and any(len(pools[c]) > take[c] for c in order):
        for c in order:
            if left and len(pools[c]) > take[c]:
                take[c] += 1
                left -= 1
    picked = []
    for c in order:
        if take[c]:
            picked += list(rng.choice(pools[c], size=take[c], replace=False))
    out = d.set_index("unit_id").loc[picked].reset_index()
    out = out.iloc[rng.permutation(len(out))].reset_index(drop=True)
    out.insert(0, "audit_item", range(1, len(out) + 1))
    cols = [
        "audit_item",
        "unit_id",
        "cell",
        "n_pubs",
        "unit_text",
        "status",
        "source",
        "ror_id",
        "ror_name",
        "country_name",
        "subdivision_name",
        "types",
        "matching_type",
        "top_candidate_name",
        "runner_up_name",
        "top_parent_name",
    ]
    out = out[cols].rename(
        columns={"ror_id": "proposed_ror_id", "ror_name": "proposed_institution"}
    )
    out["correct_yes_no"] = ""
    out["error_kind"] = ""  # false merge | false split | wrong institution | should be unresolved
    out["right_institution"] = ""
    out["note"] = ""
    return out


def request_summary(
    lines: list[dict[str, Any]],
    n_set: int,
    direct_set: set[str],
    n_frame: int,
    n_direct_frame: int,
    limit: dict[str, Any],
) -> dict[str, Any]:
    """Measured requests (attempts, retries included), latency and bytes, and the projection
    to the whole unit table: affiliation requests per unit, direct-ID records per direct unit,
    and parent or successor records per unit. Parents are shared across units and cached, so
    the record part is an upper bound for the full run."""
    sent = [x for x in lines if x.get("attempt", 0) >= 1]
    ok = [x for x in sent if x.get("status_code") == 200]
    aff = [x for x in sent if x.get("kind") == "affiliation"]
    rec_direct = [x for x in sent if x.get("kind") == "record" and x.get("key") in direct_set]
    rec_other = [x for x in sent if x.get("kind") == "record" and x.get("key") not in direct_set]
    elapsed = [float(x["elapsed_s"]) for x in ok if x.get("elapsed_s") is not None]
    sizes = [len(json.dumps(x, ensure_ascii=False)) for x in sent]
    rate = float(limit["requests"]) / float(limit["window_seconds"])
    median = float(np.median(elapsed)) if elapsed else float("nan")
    per = lambda k, n: k / n if n else 0.0  # noqa: E731
    proj = (
        per(len(aff), n_set) * n_frame
        + per(len(rec_direct), len(direct_set)) * n_direct_frame
        + per(len(rec_other), n_set) * n_frame
    )
    return {
        "requests_sent": len(sent),
        "requests_200": len(ok),
        "affiliation_requests": len(aff),
        "direct_record_requests": len(rec_direct),
        "parent_or_successor_record_requests": len(rec_other),
        "median_elapsed_s": round(median, 3),
        "mean_line_bytes": round(float(np.mean(sizes)), 0) if sizes else None,
        "projected_requests_all_units": round(proj),
        "projected_hours_at_rate_limit": round(proj / rate / 3600, 2),
        "projected_hours_sequential_at_median_latency": round(
            proj * max(median, 1 / rate) / 3600, 2
        ),
        "projected_archive_gb": round(proj * float(np.mean(sizes)) / 1e9, 2) if sizes else None,
    }


def md_table(t: pd.DataFrame) -> str:
    """A Markdown table without extra dependencies."""
    head = "| " + " | ".join(map(str, t.columns)) + " |"
    rule = "| " + " | ".join("---" for _ in t.columns) + " |"
    body = ["| " + " | ".join(map(str, r)) + " |" for r in t.itertuples(index=False)]
    return "\n".join([head, rule, *body])


def report_outputs(set_name: str) -> list[Path]:
    """Every file the report writes; the .md goes last and marks the step done."""
    out = [RECORDS / f"{set_name}_{name}.csv" for name in REPORT_TABLES]
    if set_name == "pilot":
        out.append(RECORDS / "pilot_audit_100.csv")
    return [*out, RECORDS / f"{set_name}_report.json", RECORDS / f"{set_name}_report.md"]


def check_report_inputs(set_name: str, cfg: dict[str, Any], m: dict[str, Any]) -> dict[str, Any]:
    """Re-check every hash the match manifest recorded, and the pilot draw, before the report
    reads anything: the report must rest on the inputs and settings of the match, and the audit
    seed and size must be the ones hashed at the draw. Returns what was checked."""
    p = paths_for(set_name)
    now = {
        "matches_sha256": sha(p["matches"]),
        "archive_sha256": sha(p["archive"]),
        "run_start_sha256": sha(p["run_start"]) if p["run_start"].exists() else None,
        "settings_sha256": ror.settings_sha(settings_of(cfg)),
        "config_sha256": sha(CONFIG),
        "units_table_sha256": sha(UNITS),
        "pilot_draw_manifest_sha256": sha(PILOT_MANIFEST) if set_name == "pilot" else None,
    }
    recorded = {k: m.get(k) for k in now}
    recorded["archive_sha256"] = (m.get("archive") or {}).get("sha256")
    changed = [k for k in now if now[k] != recorded[k]]
    if changed:
        sys.exit(
            f"{', '.join(changed)} differ from the match manifest: the report would not rest on "
            "the match as run. Stopping."
        )
    if set_name == "pilot":
        check_pilot_draw(cfg)  # the drawn files and the pilot settings, audit seed and n included
        d = json.loads(PILOT_MANIFEST.read_text())
        now["pilot_settings_sha256"] = d["pilot_settings_sha256"]
        now["pilot_files_sha256"] = d["files_sha256"]
    return now


def cmd_report(args: argparse.Namespace) -> None:
    p = paths_for(args.set)
    outputs = report_outputs(args.set)
    out_md, out_json = outputs[-1], outputs[-2]
    if out_md.exists():
        sys.exit(f"The {args.set} report exists. It is written once.")
    leftovers = [f for f in outputs if f.exists() or partial(f).exists()]
    if leftovers:
        names = [rel(f if f.exists() else partial(f)) for f in leftovers]
        sys.exit(
            f"A write of the {args.set} report stopped part way: {', '.join(names)} exist without "
            f"{rel(out_md)}. Remove them (rm -f) and run report again; nothing else changes."
        )
    if not p["manifest"].exists():
        sys.exit(f"Run match --set {args.set} first.")
    require_clean(f"reporting the {args.set} set")
    cfg = load_config()
    m = json.loads(p["manifest"].read_text())
    checked = check_report_inputs(args.set, cfg, m)
    table = pd.read_parquet(p["matches"])
    units = pd.read_parquet(UNITS, columns=["unit_id", "unit_text", "n_pubs", "first_year"])
    df = table.merge(units, on="unit_id", how="left", validate="one_to_one")
    rcfg = cfg["report"]
    common_min = int(rcfg["common_min_pubs"])
    df["freq"] = np.where(df["n_pubs"] >= common_min, "common", "rare")
    pf = ROOT / rcfg["periods_file"]
    if not pf.exists():
        sys.exit(f"The periods file {rcfg['periods_file']} is missing. Stopping.")
    periods = pd.read_csv(pf)
    df["period"] = period_of(df["first_year"], periods, rcfg["before_first_period"])
    if args.set == "pilot":
        draw = pd.read_parquet(PILOT_DRAW)
        df = df.merge(draw[["unit_id", "sample"]], on="unit_id", how="left")
    else:
        df["sample"] = "all"
    frame = df.loc[df["sample"].isin(["random", "all"])]
    drawn = df.loc[df["sample"].isin(["random", "common", "all"])]
    tables = {
        "overall": pd.concat(
            [rate_rows(df.loc[df["sample"].eq(s)], None, s) for s in sorted(df["sample"].unique())]
        ),
        "by_status": df.groupby(["sample", "status"]).size().rename("units").reset_index(),
        "by_matching_type": df.groupby(["sample", "matching_type"])
        .size()
        .rename("units")
        .reset_index(),
        "by_country": frame.loc[frame["status"].eq("matched")]
        .groupby(["country_code", "country_name"])
        .size()
        .rename("units")
        .sort_values(ascending=False)
        .reset_index(),
        "by_period": rate_rows(frame, "period", "frame"),
        "common_vs_rare": rate_rows(drawn, "freq", "drawn"),
        "by_type": frame.loc[frame["status"].eq("matched")]
        .groupby("types")
        .size()
        .rename("units")
        .sort_values(ascending=False)
        .reset_index(),
    }
    d = df.loc[df["direct_ror_id"].ne("")]
    direct = {
        "units_with_ror_id": len(d),
        "direct_match": int(d["source"].eq("direct_ror_id").sum()),
        "id_not_found_or_not_fetched": int(d["direct_rule"].str.contains("kept").sum()),
        "affiliation_matched": int(d["affiliation_status"].eq("matched").sum()),
        "affiliation_same_id": int((d["affiliation_ror_id"] == d["direct_ror_id"]).sum()),
        "affiliation_unresolved_or_none": int(
            d["affiliation_status"].isin(["unresolved", "no_candidates"]).sum()
        ),
    }
    lines, _ = ror.read_archive(p["archive"])
    all_units = pd.read_parquet(UNITS, columns=["unit_id", "ror_ids_in_text"])
    n_direct_frame = int(all_units["ror_ids_in_text"].fillna("").ne("").sum())
    direct_set = set(d["direct_ror_id"])
    reqs = request_summary(
        lines, len(df), direct_set, len(all_units), n_direct_frame, m["rate_limit"]
    )
    RECORDS.mkdir(parents=True, exist_ok=True)
    assert list(tables) == list(REPORT_TABLES)
    written = []
    for name, t in tables.items():
        f = RECORDS / f"{args.set}_{name}.csv"
        t.to_csv(partial(f), index=False)
        written.append(f)
    audit_settings = None
    if args.set == "pilot":
        acfg = cfg["pilot"]["audit"]
        audit_settings = {"n": int(acfg["n"]), "seed": int(acfg["seed"])}
        audit = audit_sample(drawn, audit_settings["n"], audit_settings["seed"])
        f = RECORDS / "pilot_audit_100.csv"
        audit.to_csv(partial(f), index=False)
        written.append(f)
    commit = head_commit()
    md = [
        f"# L3 ROR matching: {args.set} report",
        "",
        f"Written {datetime.now(UTC).isoformat(timespec='seconds')} by scripts/revision/l3_ror.py"
        f" from matches_{args.set}.parquet (sha256 {m['matches_sha256'][:12]}), commit "
        f"{commit[:10]}. Rules: config/institutions_v2_1.yaml.",
        "",
        f"Expected release {m['release']['expected']}; latest last_modified among the "
        f"{m['release']['records_seen']} records received: {m['release']['latest_last_modified']}"
        f"; records modified after {m['release']['expected_release_date']}: "
        f"{m['release']['records_modified_after_release_date']}.",
        "",
        "## Match rate",
        "",
        "The frame estimate is the random sample (pilot) or every unit (all). Common units "
        f"occur on {common_min} or more publications.",
        "",
        md_table(tables["overall"]),
        "",
        "## By period of the unit's first publication",
        "",
        md_table(tables["by_period"]),
        "",
        "## Common versus rare",
        "",
        md_table(tables["common_vs_rare"]),
        "",
        "## Direct ROR-ID matches (known-answer check)",
        "",
        "\n".join(f"- {k}: {v}" for k, v in direct.items()),
        "",
        "## Requests and projection to all units",
        "",
        "\n".join(f"- {k}: {v}" for k, v in reqs.items()),
        "",
        "Other tables: " + ", ".join(f.name for f in written) + ".",
        "",
    ]
    record = {
        "direct": direct,
        "requests": reqs,
        "inputs_checked": checked,
        "periods_file": {"path": rcfg["periods_file"], "sha256": sha(pf)},
        "audit": audit_settings,
        "script_sha256": sha(Path(__file__)),
        "commit": commit,
    }
    partial(out_json).write_text(json.dumps(record, indent=2, default=str) + "\n")
    partial(out_md).write_text("\n".join(md))
    publish([*written, out_json, out_md])  # the .md last: it marks the step done
    print("\n".join(md))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pilot-draw")
    m = sub.add_parser("match")
    m.add_argument("--set", choices=SETS, required=True)
    m.add_argument("--accept-errors", action="store_true")
    r = sub.add_parser("report")
    r.add_argument("--set", choices=SETS, required=True)
    args = ap.parse_args(argv)
    {"pilot-draw": cmd_pilot_draw, "match": cmd_match, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    main()
