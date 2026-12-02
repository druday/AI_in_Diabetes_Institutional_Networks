"""Plan step L3, after the second ROR pass: AI web search for the units still unmatched, the local
registry, the assembly of every unit's institution, and the draw of the human check.

Settings: config/institutions_l3b_v2_1.yaml (amends, web_search with its cli block,
local_registry), decided by Uday on 27 Nov 2026; level rules r1-r4: config/institutions_v2_1.yaml.
Every subcommand stops unless that file reads `status: decided`; every write-once subcommand stops
unless everything under scripts/revision, config and src is committed and both prompts are files
git tracks under config/prompts. Only `run` (without --dry-run) calls a model: one `claude -p`
call per batch, on the first author's subscription, in his own terminal, with the CLI's own
WebSearch and WebFetch as the only tools (not a Google search; the CLI version is logged at each
run's start).

Subcommands:
    prepare --set S --input F   once per set (S: pilot or all). F lists the units to search
                                (a .parquet or .csv with a unit_id column, or a .txt with one ID
                                per line): the units the second pass left without a match. Texts
                                come from data/labels_v2/units.parquet; a text holding an e-mail
                                address is not sent (listed). Writes the s1 and s2 batches (their
                                own seeds and batch compositions) to data/labels_v2/ror/
                                websearch_S/ and outputs_v2/l3_websearch/prepare_S_manifest.json,
                                which pins the settings, prompts, rules, unit table and code, and
                                the sha256 of every file prepare wrote.
    run --set S --role R        R: s1, s2 or adjudicate. Resumable: done batches are kept. Every
                                call's input (stdin), raw output and error stream are archived
                                under websearch_S/R/attempts/, the command once in call_spec.json,
                                each call's models, duration, usage and notional cost and each
                                run's wall time in R/log.jsonl. A batch failing the output check
                                is re-run once; the run pauses on a usage limit (re-run later to
                                resume). adjudicate first builds its batches, once, when s1 and s2
                                are complete: each unit's text with both answers as A and B, in a
                                seeded random order per unit. --dry-run calls nothing: it writes
                                the prompt, the first pending message and the exact command and
                                prints the command line. --retry-failed re-runs failed batches.
    status --set S              batches done, failed, pending per role; call time, wall time,
                                usage and cost per unit; the agreement of the two searchers.
    finalize --set S            once, after adjudicate. Checks every ROR ID against the archived
                                v2.16 dump (md5 checked): an ID not in the dump is not accepted
                                (flag ror_id_not_in_dump); inactive records follow rule r4. Builds
                                the local registry (LOC-<10 hex>; automatic merges only on an
                                institution's own website host). If pairs for the Opus merge check
                                exist (near-duplicate names, entries on one host) it first writes
                                them as an items file (data/labels_v2/ror/local_merge_items_S.json)
                                and stops; then run finalize again with --name-merges DECISIONS
                                (see below), or --no-name-check to skip the check. Writes
                                websearch_answers_S.parquet, the local registry (all:
                                local_registry.parquet as the config names it; pilot:
                                local_registry_pilot.parquet), local_merges_S.json and
                                outputs_v2/l3_websearch/finalize_S_manifest.json (last).
    assemble --set S --second P --second-manifest M [--not-searched T]
                                once. One institution per unit of the first-round table
                                (data/labels_v2/ror/matches_S.parquet, checked against its match
                                manifest and the set's units), by precedence direct_id >
                                first_round > second_pass (P, same columns as the first round's,
                                checked against its manifest M) > web_search (the finalized
                                answers, checked against the finalize manifest). Every unit
                                neither ROR pass matched needs a web answer or a line in T (one
                                unit ID per line: units deliberately not searched). Writes
                                data/labels_v2/ror/unit_institution_S.parquet.
    human-check-draw --set S    once (decided for S = all): a random 50 of the adjudicated answers
                                (seed from the config) with the unit text, the answer and its
                                evidence links, for rater A's check (items .json and .csv).

The merge decisions file (written by the Opus merge check of the items file):
    {"items_sha256": "<sha256 of local_merge_items_S.json>",
     "decisions": [{"pair_id": "p0001", "same": true, "reason": "..."}, ...]}
one decision per pair of the items file.

--out DIR (any subcommand) is the scratch mode for dry runs: every output goes under DIR, which
must lie outside the project's tree and be empty or made by this mode (it holds a marker file);
the clean-tree and write-once checks are skipped and nothing is made read-only. Inputs (unit
table, occurrences, dump, first-round table) are the real ones.

--config FILE (scratch mode only) reads the settings from FILE instead of the decided file; the
manifests record its path and hash. Production runs always read the decided file.

Usage:
    PY=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3
    $PY scripts/revision/l3c_websearch.py prepare --set pilot --input <units to search>
    $PY scripts/revision/l3c_websearch.py run --set pilot --role s1 --dry-run
    $PY scripts/revision/l3c_websearch.py run --set pilot --role s1
    $PY scripts/revision/l3c_websearch.py run --set pilot --role s2
    $PY scripts/revision/l3c_websearch.py run --set pilot --role adjudicate
    $PY scripts/revision/l3c_websearch.py status --set pilot
    $PY scripts/revision/l3c_websearch.py finalize --set pilot
    $PY scripts/revision/l3c_websearch.py assemble --set pilot \\
        --second <second-pass matches> --second-manifest <its manifest>
    $PY scripts/revision/l3c_websearch.py human-check-draw --set all
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import labeling_v2, ror  # noqa: E402
from ai_diabetology import websearch_l3 as wl  # noqa: E402

DECIDED_CONFIG = ROOT / "config/institutions_l3b_v2_1.yaml"
CONFIG = DECIDED_CONFIG
RULES_CONFIG = ROOT / "config/institutions_v2_1.yaml"
PROMPTS_DIR = ROOT / "config/prompts"
UNITS = ROOT / "data/labels_v2/units.parquet"
OCCURRENCES = ROOT / "data/labels_v2/unit_occurrences.parquet"
ROR_DIR = ROOT / "data/labels_v2/ror"
PILOT_IDS = ROR_DIR / "pilot_units.txt"
RECORDS = ROOT / "outputs_v2/l3_websearch"
L3_RECORDS = ROOT / "outputs_v2/l3_ror"
SECOND_RECORDS = ROOT / "outputs_v2"  # the second pass's manifest lies under this folder
CLEAN_PATHS = ("scripts/revision", "config", "src")
SETS = ("pilot", "all")
SCRATCH_MARKER = ".l3c_websearch_scratch"
RUNNER = None  # tests set a fake runner here; None runs the CLI (labeling_v2.subprocess_runner)


# --------------------------------------------------------------------------------------
# Helpers (as scripts/revision/l3_ror.py)
# --------------------------------------------------------------------------------------


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def md5(path: Path) -> str:
    h = hashlib.md5()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git(*args: str) -> str:
    """git's output. Stops on any git error: a failed `git status` must never read as clean."""
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        sys.exit(f"git {args[0]} failed (exit {r.returncode}). Run this inside the project's tree.")
    return r.stdout.strip()


def head_commit() -> str:
    commit = git("rev-parse", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        sys.exit("git rev-parse HEAD gave no commit. Stopping.")
    return commit


def require_clean(what: str, scratch: bool, cfg: dict[str, Any] | None = None) -> None:
    """Stop unless every revision script, config file and pipeline module is committed and the
    settings file and both prompts are files git tracks (skipped in the scratch mode)."""
    if scratch:
        return
    if git("status", "--porcelain", "--", *CLEAN_PATHS):
        sys.exit(f"Commit everything under {', '.join(CLEAN_PATHS)} before {what}.")
    head_commit()
    tracked = [CONFIG, *(prompt_paths(cfg) if cfg else [])]
    for p in tracked:
        if not git("ls-files", "--", rel(p)):
            sys.exit(f"{rel(p)} is not a file git tracks. Commit it before {what}.")


def commit_or_none() -> str | None:
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def prompt_paths(cfg: dict[str, Any]) -> list[Path]:
    return [(ROOT / v).resolve() for _, v in sorted(cfg["web_search"]["cli"]["prompts"].items())]


def load_config(path: Path | None = None) -> dict[str, Any]:
    path = CONFIG if path is None else path
    try:
        cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        sys.exit(f"{Path(path).name} is not valid YAML ({str(e).splitlines()[0]} ...). Stopping.")
    if cfg.get("status") != "decided":
        sys.exit(f"{Path(path).name} reads status: {cfg.get('status')}, not decided. Stopping.")
    if "cli" not in cfg["web_search"]:
        sys.exit("web_search has no cli block. Stopping.")
    for p in prompt_paths(cfg):
        if not p.is_relative_to(PROMPTS_DIR.resolve()) or not p.is_file():
            sys.exit(f"The prompt {p} is not a file under config/prompts. Stopping.")
    return cfg


def rules_block() -> dict[str, Any]:
    return yaml.safe_load(RULES_CONFIG.read_text(encoding="utf-8"))["rules"]


def rel(path: Path) -> str:
    path = Path(path).resolve()
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def versions() -> dict[str, str]:
    import httpx

    return {
        "python": sys.version.split()[0],
        "httpx": httpx.__version__,
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "pyyaml": yaml.__version__,
    }


def read_only(*paths: Path) -> None:
    for p in paths:
        if p.exists():
            p.chmod(0o444)


def partial(path: Path) -> Path:
    return path.with_name(path.name + ".partial")


def publish(paths: list[Path], scratch: bool) -> None:
    """Make each .partial file read-only (not in the scratch mode) and rename it into place, in
    the order given (the file that marks the step done goes last)."""
    for f in paths:
        if not scratch:
            read_only(partial(f))
    for f in paths:
        os.replace(partial(f), f)


def write_partial_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str) + "\n")


def modules() -> list[Path]:
    """The code a call or an answer check depends on beyond this script."""
    src = Path(wl.__file__).parent
    return [src / n for n in ("websearch_l3.py", "labeling_v2.py", "ror.py", "units_v2.py")]


def code_record() -> dict[str, Any]:
    return {
        "script_sha256": sha(Path(__file__)),
        "modules_sha256": {f.name: sha(f) for f in modules()},
        "versions": versions(),
    }


class Ctx:
    """Where a subcommand writes. The scratch mode (--out) writes only under a folder outside
    the project's tree that is empty or holds this mode's marker, so it can never replace or
    delete a production file."""

    def __init__(self, out: Path | None) -> None:
        self.scratch = out is not None
        if out is not None:
            out = Path(out).resolve()
            if out.is_relative_to(ROOT.resolve()):
                sys.exit(f"--out must lie outside the project's tree ({out}). Stopping.")
            if out.exists() and any(out.iterdir()) and not (out / SCRATCH_MARKER).exists():
                sys.exit(f"--out {out} is not empty and was not made by the scratch mode.")
            out.mkdir(parents=True, exist_ok=True)
            (out / SCRATCH_MARKER).write_text("scratch output of l3c_websearch.py\n")
        self.out = out
        self.data = out if out else ROR_DIR
        self.records = out / "records" if out else RECORDS

    def paths(self, set_name: str, cfg: dict[str, Any] | None = None) -> dict[str, Path]:
        reg = Path((cfg or {}).get("local_registry", {}).get("file", "local_registry.parquet"))
        reg_name = reg.name if set_name == "all" else f"{reg.stem}_{set_name}{reg.suffix}"
        d, r = self.data, self.records
        return {
            "base": d / f"websearch_{set_name}",
            "prepare_manifest": r / f"prepare_{set_name}_manifest.json",
            "answers": d / f"websearch_answers_{set_name}.parquet",
            "registry": d / reg_name,
            "merges": d / f"local_merges_{set_name}.json",
            "merge_items": d / f"local_merge_items_{set_name}.json",
            "merge_items_manifest": r / f"merge_items_{set_name}_manifest.json",
            "finalize_manifest": r / f"finalize_{set_name}_manifest.json",
            "unit_institution": d / f"unit_institution_{set_name}.parquet",
            "assemble_manifest": r / f"assemble_{set_name}_manifest.json",
            "human_json": r / f"human_check_{set_name}_items.json",
            "human_csv": r / f"human_check_{set_name}_items.csv",
            "human_manifest": r / f"human_check_{set_name}_manifest.json",
        }


def refuse_existing(paths: list[Path], ctx: Ctx, what: str) -> None:
    """Write once: stop if any output (or a .partial left by a stopped write) exists. In the
    scratch mode the old outputs are removed instead, only inside the scratch folder."""
    found = [p for p in paths for q in (p, partial(p)) if q.exists()]
    if not found:
        return
    if ctx.scratch:
        for p in paths:
            for q in (p, partial(p)):
                if not q.resolve().is_relative_to(ctx.out):
                    sys.exit(f"{q} lies outside the scratch folder. Stopping.")
                if q.is_dir():
                    shutil.rmtree(q)
                elif q.exists():
                    q.unlink()
        return
    sys.exit(
        f"{what} is written once: {', '.join(rel(p) for p in found)} exist. If a write stopped "
        "part way, no manifest refers to these files: remove them (rm -rf) and run again."
    )


def fingerprint(cfg: dict[str, Any]) -> dict[str, Any]:
    """What the calls are pinned to: the settings, the level rules, both prompts, the unit table,
    this script and the modules. A run refuses if any differs from the prepare manifest."""
    ws = cfg["web_search"]
    return {
        "settings_sha256": ror.settings_sha(wl.settings_blocks(cfg)),
        "rules_sha256": ror.settings_sha(rules_block()),
        "prompts_sha256": {k: sha(ROOT / v) for k, v in sorted(ws["cli"]["prompts"].items())},
        "units_table_sha256": sha(UNITS),
        "script_sha256": sha(Path(__file__)),
        "modules_sha256": {f.name: sha(f) for f in modules()},
    }


def check_fingerprint(cfg: dict[str, Any], manifest: dict[str, Any], keys: list[str]) -> list[str]:
    now = fingerprint(cfg)
    then = manifest.get("fingerprint") or {}
    return [k for k in keys if now.get(k) != then.get(k)]


def dir_sha(folder: Path) -> str:
    """One hash over every file under a folder: sha256 of the sorted (relative path, sha256)."""
    files = sorted(p for p in Path(folder).rglob("*") if p.is_file())
    listing = "\n".join(f"{p.relative_to(folder)}\t{sha(p)}" for p in files)
    return hashlib.sha256(listing.encode()).hexdigest()


def prepared_files(base: Path) -> dict[str, str]:
    """Every file prepare writes (both passes' batches, the unit table, the not-sent list), by
    path relative to the set's folder, with its sha256."""
    files = [base / "units.parquet", base / "not_sent_email.txt"]
    for role in wl.PASSES:
        files += sorted((base / role / "batches").glob("*"))
    return {str(f.relative_to(base)): sha(f) for f in files if f.is_file()}


def check_prepared(manifest: dict[str, Any], base: Path) -> None:
    """Stop unless the prepared files are the ones prepare recorded (none changed, added or
    removed)."""
    want = manifest.get("prepared_files_sha256")
    if not want or prepared_files(base) != want:
        sys.exit("The prepared batches or unit table differ from the prepare manifest. Stopping.")


# --------------------------------------------------------------------------------------
# prepare
# --------------------------------------------------------------------------------------


def read_input(path: Path) -> list[str]:
    """The unit IDs to search. A table may carry a status column (a matches table): then no row
    may read matched, since the web search is only for units the ROR passes left unmatched."""
    path = Path(path)
    if path.suffix in (".parquet", ".csv"):
        t = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path, dtype=str)
        if "status" in t.columns and t["status"].eq("matched").any():
            sys.exit(f"{path.name} holds {int(t['status'].eq('matched').sum())} matched units.")
        ids = t["unit_id"].astype(str).tolist()
    else:
        ids = path.read_text(encoding="utf-8").split()
    if not ids:
        sys.exit(f"{path.name} lists no units. Stopping.")
    if len(set(ids)) != len(ids):
        sys.exit(f"{path.name} lists a unit more than once. Stopping.")
    return ids


def cmd_prepare(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg = load_config()
    p = ctx.paths(args.set, cfg)
    refuse_existing([p["base"], p["prepare_manifest"]], ctx, f"The {args.set} search")
    require_clean(f"preparing the {args.set} web search", ctx.scratch, cfg)
    ws = cfg["web_search"]
    ids = read_input(args.input)
    units = pd.read_parquet(UNITS, columns=["unit_id", "unit_text", "unit_key", "n_pubs"])
    chosen = units.set_index("unit_id").reindex(ids)
    if chosen["unit_text"].isna().any():
        sys.exit(f"{int(chosen['unit_text'].isna().sum())} input units are not in the unit table.")
    if args.set == "pilot":
        if not PILOT_IDS.exists():
            sys.exit("The ROR pilot has not been drawn (pilot_units.txt). Stopping.")
        outside = set(ids) - set(PILOT_IDS.read_text().split())
        if outside:
            sys.exit(f"{len(outside)} input units are not pilot units. Stopping.")
    chosen = chosen.reset_index().sort_values("unit_id").reset_index(drop=True)
    chosen["sent"] = ~chosen["unit_text"].map(ror.has_email)
    texts = dict(zip(chosen["unit_id"], chosen["unit_text"], strict=True))
    sent_ids = chosen.loc[chosen["sent"], "unit_id"].tolist()
    batches = wl.pass_batches(sent_ids, ws)
    tmp = partial(p["base"])
    for role, bs in batches.items():
        for b in bs:
            items = wl.batch_items(b["unit_ids"], texts)
            wl.render_search_message(items)  # the e-mail guard, before anything is kept
            wl.write_json(
                tmp / role / "batches" / f"{b['batch_id']}.json",
                {
                    "batch_id": b["batch_id"],
                    "role": role,
                    "seed": int(ws["searcher"]["passes"][role]["seed"]),
                    "items": items,
                },
            )
    tmp.mkdir(parents=True, exist_ok=True)
    chosen.to_parquet(tmp / "units.parquet", index=False)
    not_sent = chosen.loc[~chosen["sent"], "unit_id"].tolist()
    (tmp / "not_sent_email.txt").write_text("".join(f"{u}\n" for u in not_sent))
    if not ctx.scratch:
        for f in tmp.rglob("*"):
            if f.is_file():
                read_only(f)
    os.replace(tmp, p["base"])
    files = prepared_files(p["base"])
    manifest = {
        "set": args.set,
        "prepared_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "input": {"path": rel(args.input), "sha256": sha(args.input), "units": len(ids)},
        "units_sent": len(sent_ids),
        "units_not_sent_email": not_sent,
        "batches": {role: len(bs) for role, bs in batches.items()},
        "searcher": ws["searcher"],
        "adjudicator": ws["adjudicator"],
        "tools": ws["tools"],
        "fingerprint": fingerprint(cfg),
        "prepared_files_sha256": files,
        "files_sha256": hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
        "config": rel(CONFIG),
        "config_sha256": sha(CONFIG),
        "scratch": ctx.scratch,
        "versions": versions(),
        "commit": commit_or_none() if ctx.scratch else head_commit(),
    }
    write_partial_json(p["prepare_manifest"], manifest)
    publish([p["prepare_manifest"]], ctx.scratch)
    print(
        json.dumps({k: manifest[k] for k in ("set", "input", "units_sent", "batches")}, default=str)
    )
    print("not sent (e-mail address in the text):", len(not_sent))
    print("written:", rel(p["base"]), "and", rel(p["prepare_manifest"]))


def load_prepared(ctx: Ctx, set_name: str, cfg: dict[str, Any]) -> tuple[dict, dict[str, Path]]:
    p = ctx.paths(set_name, cfg)
    if not p["prepare_manifest"].exists():
        sys.exit(f"Prepare the {set_name} set first (prepare --set {set_name}).")
    return json.loads(p["prepare_manifest"].read_text()), p


# --------------------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------------------


def label_hashes(base: Path) -> dict[str, str]:
    out = {}
    for role in wl.PASSES:
        for f in sorted((base / role / "labels").glob("*.json")):
            out[f"{role}/labels/{f.name}"] = sha(f)
    return out


def adjudication_batch_hashes(stage: Path) -> dict[str, str]:
    return {f.name: sha(f) for f in sorted((stage / "batches").glob("*.json"))}


def check_adjudication_inputs(base: Path, record: dict[str, Any]) -> None:
    """Stop if a pass answer or an adjudication batch changed since the batches were built."""
    if record["labels_sha256"] != label_hashes(base):
        sys.exit("The s1 or s2 answers changed since the adjudication batches were built.")
    if record.get("batches_sha256") != adjudication_batch_hashes(base / "adjudicate"):
        sys.exit("The adjudication batches changed since they were built. Stopping.")


def ensure_adjudication_batches(
    base: Path, cfg: dict[str, Any], scratch: bool, build: bool = True
) -> bool:
    """Build the adjudication batches once, when both passes are complete: every sent unit with
    its text and both answers, A and B in a seeded random order per unit. On later runs, check
    that no pass answer and no batch changed since. Returns False while a pass is not complete
    (or, with build False, while the batches are not built)."""
    ws = cfg["web_search"]
    stage = base / "adjudicate"
    record = stage / "inputs.json"
    if not all(wl.role_complete(base / r) for r in wl.PASSES):
        return False
    if record.exists():
        check_adjudication_inputs(base, json.loads(record.read_text()))
        return True
    if not build:
        return False
    hashes = label_hashes(base)
    units = pd.read_parquet(base / "units.parquet")
    sent = units.loc[units["sent"], "unit_id"].tolist()
    texts = dict(zip(units["unit_id"], units["unit_text"], strict=True))
    s1, s2 = (wl.load_role_answers(base / r) for r in wl.PASSES)
    for name, ans in (("s1", s1), ("s2", s2)):
        if set(ans) != set(sent):
            sys.exit(f"{name} answers do not cover exactly the sent units. Stopping.")
    tmp = stage / "batches.partial"
    if tmp.exists():
        shutil.rmtree(tmp)
    batches = wl.build_adjudication(sent, texts, s1, s2, ws)
    for b in batches:
        wl.write_json(tmp / f"{b['batch_id']}.json", b)
    if not scratch:
        for f in tmp.iterdir():
            read_only(f)
    os.replace(tmp, stage / "batches")
    wl.write_json(
        record,
        {
            "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "batches": len(batches),
            "units": len(sent),
            "swap_seed": wl.adjudication_swap_seed(ws),
            "a_is": dict(sorted(Counter(it["a_is"] for b in batches for it in b["items"]).items())),
            "labels_sha256": hashes,
            "batches_sha256": adjudication_batch_hashes(stage),
        },
    )
    if not scratch:
        read_only(record)
    return True


def cli_version(binary: str) -> str:
    try:
        r = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=30)
        return (r.stdout or r.stderr).strip()
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return f"unavailable ({e})"


def sign_in_check(args: argparse.Namespace, ws: dict[str, Any]) -> dict[str, Any]:
    """As the labeling: the calls run on the Claude subscription, so refuse a sign-in that would
    bill an API key or a cloud provider. Records method and plan only."""
    if ws.get("billing") != "subscription":
        return {"checked": False, "reason": "billing is not 'subscription'"}
    if os.environ.get("KEEP_ANTHROPIC_API_KEY") == "1":
        return {"checked": False, "reason": "KEEP_ANTHROPIC_API_KEY=1"}
    if args.skip_auth_check:
        return {"checked": False, "reason": "--skip-auth-check"}
    binary = os.environ.get("CLAUDE_BIN") or ws["cli"]["binary"]
    auth = labeling_v2.check_auth(binary)
    if auth.ok is False:
        sys.exit(f"Sign-in check: {auth.reason}. Sign in (`claude auth login`) and run again.")
    if auth.ok is None:
        print(f"Warning: {auth.reason}. Continuing; `claude auth status` should show claude.ai.")
    return {"checked": True, "ok": auth.ok, "reason": auth.reason, **auth.recorded}


def shell_line(cmd: list[str], spec: wl.RoleSpec, files: dict[str, Path], cwd: Path) -> str:
    """The command as one shell line: the system prompt and the schema read from the files
    written beside it (the shell drops the prompt file's final newline; the exact argv is in the
    _command.json file), the batch on standard input, the variables call_env removes unset."""
    schema = cmd[cmd.index("--json-schema") + 1] if "--json-schema" in cmd else None
    parts = []
    for c in cmd:
        if c == spec.system_prompt:
            parts.append(f'"$(cat {shlex.quote(str(files["prompt"]))})"')
        elif schema is not None and c == schema:
            parts.append(f'"$(cat {shlex.quote(str(files["schema"]))})"')
        else:
            parts.append(shlex.quote(c))
    unset = " ".join(f"-u {v}" for v in ("CLAUDECODE", *labeling_v2.NON_SUBSCRIPTION_ENV))
    return (
        f"cd {shlex.quote(str(cwd))} && env {unset} "
        + " ".join(parts)
        + f" < {shlex.quote(str(files['message']))}"
    )


def dry_run(spec: wl.RoleSpec, base: Path, role: str, ready: bool) -> None:
    out = base / "dry_run"
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "prompt": out / f"{role}_system_prompt.md",
        "schema": out / f"{role}_schema.json",
        "message": out / f"{role}_first_message.txt",
        "command": out / f"{role}_command.json",
        "line": out / f"{role}_command.sh",
    }
    files["prompt"].write_text(spec.system_prompt, encoding="utf-8")
    schema = spec.command[spec.command.index("--json-schema") + 1]
    files["schema"].write_text(schema, encoding="utf-8")
    files["command"].write_text(json.dumps(spec.command, indent=1, ensure_ascii=False))
    status = labeling_v2.stage_status(spec.stage_dir) if ready else {}
    pending = [b for b, s in status.items() if s == "pending"]
    if pending:
        batch = json.loads((spec.stage_dir / "batches" / f"{pending[0]}.json").read_text())
        message = spec.render(batch["items"])
        files["message"].write_text(message, encoding="utf-8")
        print(f"First pending batch {pending[0]}: {len(batch['items'])} units.")
    else:
        files["message"].write_text("", encoding="utf-8")
        print("No pending batch to show (adjudicate builds its batches once s1 and s2 are done).")
    line = shell_line(spec.command, spec, files, spec.stage_dir / "_empty_cwd")
    files["line"].write_text(line + "\n", encoding="utf-8")
    shown = [
        "<system prompt>" if c == spec.system_prompt else "<json schema>" if c == schema else c
        for c in spec.command
    ]
    print("Command:", " ".join(shlex.quote(c) for c in shown))
    print("Exact line:", rel(files["line"]))
    counts = {k: sum(v == k for v in status.values()) for k in sorted(set(status.values()))}
    print("Status:", counts)


def cmd_run(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg = load_config()
    ws = cfg["web_search"]
    manifest, p = load_prepared(ctx, args.set, cfg)
    base = p["base"]
    if not args.dry_run:
        require_clean(f"running {args.role} on the {args.set} set", ctx.scratch, cfg)
    check_prepared(manifest, base)
    changed = check_fingerprint(cfg, manifest, list(fingerprint(cfg)))
    if changed:
        msg = f"{', '.join(changed)} changed since the {args.set} set was prepared."
        if not args.dry_run:
            sys.exit(msg + " One set's calls use one set of settings, prompts and code. Stopping.")
        print("Note:", msg)
    ready = True
    if args.role == "adjudicate":
        ready = ensure_adjudication_batches(base, cfg, ctx.scratch, build=not args.dry_run)
        if not ready and not args.dry_run:
            sys.exit("Run s1 and s2 to completion first (status shows what is left).")
    spec = wl.role_spec(ws, args.role, base / args.role)
    if args.dry_run:
        dry_run(spec, base, args.role, ready)
        return
    auth = sign_in_check(args, ws)
    binary = os.environ.get("CLAUDE_BIN") or ws["cli"]["binary"]
    version = cli_version(binary)
    spec.stage_dir.mkdir(parents=True, exist_ok=True)
    with (spec.stage_dir / "log.jsonl").open("a", encoding="utf-8") as f:
        event = {
            "event": "run_start",
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "cli_version": version,
            "search_tools": ws["tools"],
            "billing": ws.get("billing"),
            "auth": auth,
            "workers": args.workers,
            "commit": commit_or_none(),
        }
        f.write(json.dumps(event) + "\n")
    print("Claude Code CLI:", version)
    try:
        summary = wl.run_role(
            ws,
            spec,
            workers=args.workers,
            retry_failed=args.retry_failed,
            limit=args.limit,
            runner=RUNNER or labeling_v2.subprocess_runner,
        )
    except wl.GuardError as e:
        sys.exit(str(e))
    print(json.dumps(summary, indent=2))
    print(json.dumps(wl.usage_summary(spec.stage_dir), indent=2))
    if summary.get("paused"):
        sys.exit("Paused (usage limit, repeated errors or failed batches). Re-run to resume.")


# --------------------------------------------------------------------------------------
# status
# --------------------------------------------------------------------------------------


def cmd_status(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg = load_config()
    manifest, p = load_prepared(ctx, args.set, cfg)
    base = p["base"]
    out: dict[str, Any] = {
        "set": args.set,
        "prepared_files_unchanged": prepared_files(base) == manifest.get("prepared_files_sha256"),
    }
    for role in wl.ROLES:
        d = base / role
        if (d / "batches").exists():
            st = labeling_v2.stage_status(d)
            out[role] = {
                "batches": {k: sum(v == k for v in st.values()) for k in ("done", "failed")}
                | {"pending": sum(v == "pending" for v in st.values())},
                "usage": wl.usage_summary(d),
            }
    s1, s2 = (wl.load_role_answers(base / r) for r in wl.PASSES)
    # Without the dump: the country alias is mapped, rule r4 not applied (finalize applies it).
    out["searcher_agreement"] = wl.searcher_agreement(s1, s2)
    print(json.dumps(out, indent=2, default=str))


# --------------------------------------------------------------------------------------
# finalize
# --------------------------------------------------------------------------------------


def dump_path() -> tuple[Path, str]:
    rel_cfg = yaml.safe_load(RULES_CONFIG.read_text(encoding="utf-8"))["release"]
    return ROOT / rel_cfg["dump_path"] / rel_cfg["dump_file"], str(rel_cfg["dump_md5"])


def load_checked_dump() -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """The archived ROR dump, after its md5 is checked against the release in the rules file."""
    zpath, want_md5 = dump_path()
    got_md5 = md5(zpath)
    if got_md5 != want_md5:
        sys.exit(f"The dump's md5 {got_md5} is not the archived release's {want_md5}. Stopping.")
    dump = wl.load_dump(zpath)
    return dump, {"path": rel(zpath), "md5": got_md5, "records": len(dump)}


def publications(unit_ids: set[str]) -> dict[str, set[str]]:
    occ = pd.read_parquet(OCCURRENCES, columns=["unit_id", "pmid"])
    occ = occ.loc[occ["unit_id"].isin(unit_ids)]
    return {u: set(g.astype(str)) for u, g in occ.groupby("unit_id")["pmid"]}


def read_decisions(path: Path, items_path: Path, pairs: list[dict[str, Any]]) -> list[tuple]:
    """The Opus merge check's decisions: one per pair of the items file, which must be unchanged
    (its sha256 is in the decisions file) and equal to the pairs derived now."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("items_sha256") != sha(items_path):
        sys.exit("The decisions file was not made from the current items file. Stopping.")
    items = json.loads(items_path.read_text(encoding="utf-8"))
    if items["pairs"] != json.loads(json.dumps(pairs, default=str)):
        sys.exit("The pairs for the merge check differ from the items file. Stopping.")
    by_pair = {x["pair_id"]: x for x in items["pairs"]}
    decided: dict[str, dict[str, Any]] = {}
    for d in data.get("decisions") or []:
        pid = d.get("pair_id")
        if pid not in by_pair or pid in decided:
            sys.exit(f"Decision for an unknown or repeated pair {pid!r}. Stopping.")
        if not isinstance(d.get("same"), bool) or not str(d.get("reason") or "").strip():
            sys.exit(f"Decision {pid}: needs same (true or false) and a reason. Stopping.")
        decided[pid] = d
    if set(decided) != set(by_pair):
        sys.exit(f"{len(set(by_pair) - set(decided))} pairs have no decision. Stopping.")
    return [
        (by_pair[pid]["a"]["local_id"], by_pair[pid]["b"]["local_id"], str(d["reason"]).strip())
        for pid, d in sorted(decided.items())
        if d["same"]
    ]


MERGE_TASK = (
    "For each pair: are a and b the same institution? Answer with {pair_id, same, reason}. Two "
    "names of one organization are the same. Different campuses, the hospitals of one "
    "university or health system, the branches of one hospital group in different cities, and "
    "related organizations are not the same (rules r2, r3)."
)


def cmd_finalize(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg = load_config()
    manifest, p = load_prepared(ctx, args.set, cfg)
    outputs = [p["answers"], p["registry"], p["merges"], p["finalize_manifest"]]
    refuse_existing(outputs, ctx, f"The {args.set} web-search answers")
    require_clean(f"finalizing the {args.set} web search", ctx.scratch, cfg)
    changed = check_fingerprint(
        cfg, manifest, ["settings_sha256", "rules_sha256", "prompts_sha256", "units_table_sha256"]
    )
    if changed:
        sys.exit(f"{', '.join(changed)} changed since the {args.set} set was prepared. Stopping.")
    base = p["base"]
    check_prepared(manifest, base)
    if not wl.role_complete(base / "adjudicate"):
        sys.exit("The adjudication is not complete (status shows what is left).")
    inputs = json.loads((base / "adjudicate" / "inputs.json").read_text())
    check_adjudication_inputs(base, inputs)
    dump, dump_record = load_checked_dump()
    units = pd.read_parquet(base / "units.parquet")
    adjudicated = wl.load_role_answers(base / "adjudicate")
    s1, s2 = (wl.load_role_answers(base / r) for r in wl.PASSES)
    a_is = wl.adjudicator_order(base / "adjudicate")
    no_web = {r: wl.units_without_web_requests(base / r) for r in wl.ROLES}
    pubs = publications(set(units["unit_id"]))

    def finalize(merges_in: list[tuple]) -> wl.Finalized:
        try:
            return wl.finalize_answers(
                units, adjudicated, s1, s2, dump, pubs, a_is, merges_in, no_web
            )
        except wl.GuardError as e:
            sys.exit(str(e))

    first = finalize([])
    name_check: dict[str, Any]
    merges_in: list[tuple] = []
    if args.name_merges:
        if not p["merge_items_manifest"].exists():
            sys.exit("No merge items were written for this set; run finalize without it first.")
        merges_in = read_decisions(args.name_merges, p["merge_items"], first.pairs)
        name_check = {
            "mode": "opus_decisions",
            "items_sha256": sha(p["merge_items"]),
            "decisions_path": rel(args.name_merges),
            "decisions_sha256": sha(args.name_merges),
            "pairs": len(first.pairs),
            "pairs_same": len(merges_in),
        }
    elif first.pairs and not args.no_name_check:
        items_out = [p["merge_items"], p["merge_items_manifest"]]
        if p["merge_items_manifest"].exists() and not ctx.scratch:
            sys.exit(
                f"The merge items are written ({rel(p['merge_items'])}). Run the Opus merge check "
                "and pass its decisions with --name-merges, or pass --no-name-check."
            )
        refuse_existing(items_out, ctx, "The merge items")
        write_partial_json(
            p["merge_items"], {"set": args.set, "task": MERGE_TASK, "pairs": first.pairs}
        )
        items_manifest = {
            "set": args.set,
            "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "pairs": len(first.pairs),
            "pairs_by_why": dict(
                sorted(Counter(w.split(" (")[0] for x in first.pairs for w in x["why"]).items())
            ),
            "items_sha256": sha(partial(p["merge_items"])),
            "rule": {
                "name_ratio": wl.NEAR_DUPLICATE_RATIO,
                "word_jaccard": wl.NEAR_DUPLICATE_JACCARD,
                "host_pairs": "one page; or one city (own or shared host); or a city missing "
                "(own host)",
            },
            "counts_before_name_check": first.counts,
            "dump": dump_record,
            "fingerprint_now": fingerprint(cfg),
            **code_record(),
            "commit": commit_or_none() if ctx.scratch else head_commit(),
        }
        write_partial_json(p["merge_items_manifest"], items_manifest)
        publish(items_out, ctx.scratch)
        print(json.dumps(first.counts, indent=2, default=str))
        print(
            f"{len(first.pairs)} pairs for the merge check written to {rel(p['merge_items'])}. "
            f"Run the Opus merge check, then: finalize --set {args.set} --name-merges "
            "<decisions.json>."
        )
        return
    else:
        name_check = {"mode": "skipped" if first.pairs else "no pairs", "pairs": len(first.pairs)}
    result = finalize(merges_in) if merges_in else first
    p["answers"].parent.mkdir(parents=True, exist_ok=True)
    result.answers.to_parquet(partial(p["answers"]), index=False)
    result.registry.to_parquet(partial(p["registry"]), index=False)
    write_partial_json(p["merges"], {"set": args.set, "merges": result.merges})
    record = {
        "set": args.set,
        "finalized_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "counts": result.counts,
        "name_check": name_check,
        "searcher_agreement": wl.searcher_agreement(s1, s2, dump),
        "usage": {r: wl.usage_summary(base / r) for r in wl.ROLES},
        "dump": dump_record,
        "inputs_sha256": {
            "prepare_manifest": sha(p["prepare_manifest"]),
            "units": sha(base / "units.parquet"),
            "adjudicate_inputs": sha(base / "adjudicate" / "inputs.json"),
            **{f"{r}_dir": dir_sha(base / r / "labels") for r in wl.ROLES},
            "occurrences": sha(OCCURRENCES),
        },
        "outputs_sha256": {
            rel(f): sha(partial(f)) for f in (p["answers"], p["registry"], p["merges"])
        },
        "fingerprint_now": fingerprint(cfg),
        "config": rel(CONFIG),
        "config_sha256": sha(CONFIG),
        "scratch": ctx.scratch,
        **code_record(),
        "commit": commit_or_none() if ctx.scratch else head_commit(),
    }
    write_partial_json(p["finalize_manifest"], record)
    publish(outputs, ctx.scratch)
    print(json.dumps(result.counts, indent=2, default=str))
    print("written:", ", ".join(rel(f) for f in outputs))


# --------------------------------------------------------------------------------------
# assemble
# --------------------------------------------------------------------------------------


def recorded_sha(manifest: Path, key_path: str, path: Path) -> str | None:
    """The sha256 a manifest records for a file, or None when it records none for that file."""
    if not manifest.exists():
        return None
    m = json.loads(manifest.read_text())
    if key_path == "matches":
        return m.get("matches_sha256")
    return (m.get("outputs_sha256") or {}).get(rel(path))


def _string_values(obj: Any) -> set[str]:
    if isinstance(obj, dict):
        return set().union(*(_string_values(v) for v in obj.values())) if obj else set()
    if isinstance(obj, list):
        return set().union(*(_string_values(v) for v in obj)) if obj else set()
    return {obj} if isinstance(obj, str) else set()


def check_first(args: argparse.Namespace) -> tuple[Path, dict[str, Any]]:
    """The first-round table: data/labels_v2/ror/matches_S.parquet, the table its match
    manifest records, holding exactly the set's units (pilot: the drawn pilot; all: every unit
    of the unit table)."""
    canonical = ROR_DIR / f"matches_{args.set}.parquet"
    first = Path(args.first) if args.first else canonical
    if first.resolve() != canonical.resolve():
        sys.exit(f"--first must be {rel(canonical)}, the table the first round wrote. Stopping.")
    manifest = L3_RECORDS / f"match_{args.set}_manifest.json"
    if not manifest.exists():
        sys.exit(f"{rel(manifest)} does not exist: the first round has not finished. Stopping.")
    m = json.loads(manifest.read_text())
    if m.get("set") != args.set or m.get("matches_sha256") != sha(first):
        sys.exit(f"{rel(first)} is not the table its match manifest records. Stopping.")
    return first, {"path": rel(first), "manifest": rel(manifest), "manifest_sha256": sha(manifest)}


def set_units(set_name: str) -> set[str]:
    if set_name == "pilot":
        return set(PILOT_IDS.read_text().split())
    return set(pd.read_parquet(UNITS, columns=["unit_id"])["unit_id"])


def check_second(args: argparse.Namespace, ctx: Ctx) -> dict[str, Any]:
    """The second-pass table must be one its manifest records: --second-manifest names a JSON
    file (under outputs_v2/ in production) for this set whose values hold the table's sha256."""
    m_path = Path(args.second_manifest).resolve()
    if not ctx.scratch and not m_path.is_relative_to(SECOND_RECORDS.resolve()):
        sys.exit(f"--second-manifest must lie under {rel(SECOND_RECORDS)}. Stopping.")
    if not m_path.is_file():
        sys.exit(f"{m_path} does not exist. Stopping.")
    m = json.loads(m_path.read_text())
    if m.get("set") not in (None, args.set):
        sys.exit(f"{rel(m_path)} is the manifest of the {m.get('set')} set. Stopping.")
    want = sha(args.second)
    if want not in _string_values(m):
        sys.exit(f"{rel(args.second)} is not a table its manifest {rel(m_path)} records.")
    return {"path": rel(args.second), "manifest": rel(m_path), "manifest_sha256": sha(m_path)}


def cmd_assemble(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg = load_config()
    p = ctx.paths(args.set, cfg)
    outputs = [p["unit_institution"], p["assemble_manifest"]]
    refuse_existing(outputs, ctx, f"The {args.set} unit institutions")
    require_clean(f"assembling the {args.set} institutions", ctx.scratch, cfg)
    first_path, first_check = check_first(args)
    second_check = check_second(args, ctx)
    web_path = Path(args.web) if args.web else p["answers"]
    want = recorded_sha(p["finalize_manifest"], "outputs", web_path)
    if want is None or want != sha(web_path):
        sys.exit(f"{rel(web_path)} is not the answers table the {args.set} finalize recorded.")
    checks = {
        "first": first_check,
        "second": second_check,
        "web": {"path": rel(web_path), "manifest": rel(p["finalize_manifest"])},
    }
    first = pd.read_parquet(first_path)
    if set(first["unit_id"]) != set_units(args.set) or first["unit_id"].duplicated().any():
        sys.exit(f"The first-round table does not hold exactly the {args.set} units. Stopping.")
    second = pd.read_parquet(args.second)
    web = pd.read_parquet(web_path)
    not_searched: list[str] = []
    if args.not_searched:
        not_searched = Path(args.not_searched).read_text(encoding="utf-8").split()
        checks["not_searched"] = {
            "path": rel(args.not_searched),
            "sha256": sha(args.not_searched),
            "units": len(not_searched),
        }
    keys = pd.read_parquet(UNITS, columns=["unit_id", "unit_key"])
    keys = keys.loc[keys["unit_id"].isin(set(first["unit_id"]))]
    try:
        unit_keys = dict(zip(keys["unit_id"], keys["unit_key"], strict=True))
        table = wl.assemble(first, second, web, unit_keys, not_searched)
    except wl.GuardError as e:
        sys.exit(str(e))
    ror_mixed = wl.inconsistent_ids(
        table, ("institution_name", "country_code", "city", "types", "top_parent_id"), ("ror",)
    )
    p["unit_institution"].parent.mkdir(parents=True, exist_ok=True)
    table.to_parquet(partial(p["unit_institution"]), index=False)
    record = {
        "set": args.set,
        "assembled_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "units": len(table),
        "by_route": table["route"].value_counts().to_dict(),
        "by_id_kind": table["id_kind"].value_counts().to_dict(),
        "institutions": int(table["institution_id"].dropna().nunique()),
        "flags": table["flags"]
        .str.split("|")
        .explode()
        .replace("", np.nan)
        .dropna()
        .value_counts()
        .to_dict(),
        # A ROR ID whose fields differ between routes (first round from the API records, web
        # search from the dump): counted here, not changed.
        "ror_ids_with_differing_fields": {
            "n": len(ror_mixed),
            "first": dict(list(ror_mixed.items())[:20]),
        },
        "inputs": {
            k: {"path": rel(v), "sha256": sha(v)}
            for k, v in (("first", first_path), ("second", args.second), ("web", web_path))
        },
        "input_checks": checks,
        "units_table_sha256": sha(UNITS),
        "output_sha256": sha(partial(p["unit_institution"])),
        "config": rel(CONFIG),
        "config_sha256": sha(CONFIG),
        "scratch": ctx.scratch,
        **code_record(),
        "commit": commit_or_none() if ctx.scratch else head_commit(),
    }
    write_partial_json(p["assemble_manifest"], record)
    publish(outputs, ctx.scratch)
    print(json.dumps({k: record[k] for k in ("units", "by_route", "by_id_kind", "institutions")}))


# --------------------------------------------------------------------------------------
# human-check-draw
# --------------------------------------------------------------------------------------


def reviewer_label(value: Any) -> str:
    """The reviewer as a role only ("rater A"): no personal name goes into an output."""
    m = re.search(r"rater [A-Z]\b", str(value or ""))
    return m.group(0) if m else "rater A"


def cmd_human_check_draw(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg = load_config()
    p = ctx.paths(args.set, cfg)
    outputs = [p["human_json"], p["human_csv"], p["human_manifest"]]
    refuse_existing(outputs, ctx, f"The {args.set} human check")
    require_clean(f"drawing the {args.set} human check", ctx.scratch, cfg)
    want = recorded_sha(p["finalize_manifest"], "outputs", p["answers"])
    if want is None or not p["answers"].exists() or want != sha(p["answers"]):
        sys.exit(f"Finalize the {args.set} set first; its answers must be the recorded ones.")
    hc = cfg["web_search"]["human_check"]
    answers = pd.read_parquet(p["answers"])
    n_sent = int(answers["sent"].sum())
    n = int(hc["n"]) if args.set == "all" else min(int(hc["n"]), n_sent)
    try:
        items = wl.draw_human_check(answers, n, int(hc["seed"]))
    except wl.GuardError as e:
        sys.exit(str(e))
    if not items.equals(wl.draw_human_check(answers, n, int(hc["seed"]))):
        sys.exit("The draw is not reproducible. Stopping.")
    recs = items.to_dict("records")
    for r in recs:
        r["evidence_urls"] = [u for u in str(r["evidence_urls"]).split("|") if u]
    p["human_json"].parent.mkdir(parents=True, exist_ok=True)
    write_partial_json(
        p["human_json"],
        {
            "set": args.set,
            "reviewer": reviewer_label(hc.get("reviewer")),
            "shows": hc.get("shows"),
            "n": n,
            "seed": int(hc["seed"]),
            "items": recs,
        },
    )
    items.to_csv(partial(p["human_csv"]), index=False)
    record = {
        "set": args.set,
        "drawn_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "n": n,
        "seed": int(hc["seed"]),
        "frame": n_sent,
        "human_check_settings_sha256": ror.settings_sha(hc),
        "answers_sha256": sha(p["answers"]),
        "finalize_manifest_sha256": sha(p["finalize_manifest"]),
        "outputs_sha256": {rel(f): sha(partial(f)) for f in (p["human_json"], p["human_csv"])},
        "unit_ids": items["unit_id"].tolist(),
        "config": rel(CONFIG),
        "config_sha256": sha(CONFIG),
        "scratch": ctx.scratch,
        **code_record(),
        "commit": commit_or_none() if ctx.scratch else head_commit(),
    }
    write_partial_json(p["human_manifest"], record)
    publish(outputs, ctx.scratch)
    print(json.dumps({k: record[k] for k in ("set", "n", "seed", "frame")}))
    print("written:", ", ".join(rel(f) for f in outputs))


# --------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--set", choices=SETS, required=True)
    common.add_argument("--out", type=Path, help="scratch mode: write everything under this folder")
    common.add_argument("--config", type=Path, help="scratch mode only: another settings file")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("prepare", parents=[common])
    pr.add_argument("--input", type=Path, required=True)
    rn = sub.add_parser("run", parents=[common])
    rn.add_argument("--role", choices=wl.ROLES, required=True)
    rn.add_argument("--workers", type=int)
    rn.add_argument("--limit", type=int)
    rn.add_argument("--retry-failed", action="store_true")
    rn.add_argument("--dry-run", action="store_true")
    rn.add_argument("--skip-auth-check", action="store_true")
    sub.add_parser("status", parents=[common])
    fz = sub.add_parser("finalize", parents=[common])
    fz.add_argument("--name-merges", type=Path)
    fz.add_argument("--no-name-check", action="store_true")
    asm = sub.add_parser("assemble", parents=[common])
    asm.add_argument("--first", type=Path, help="default and only allowed: matches_S.parquet")
    asm.add_argument("--second", type=Path, required=True)
    asm.add_argument("--second-manifest", type=Path, required=True)
    asm.add_argument("--web", type=Path, help="default: websearch_answers_S.parquet")
    asm.add_argument("--not-searched", type=Path)
    sub.add_parser("human-check-draw", parents=[common])
    args = ap.parse_args(argv)
    global CONFIG
    CONFIG = DECIDED_CONFIG
    if args.config:
        if args.out is None:
            sys.exit("--config is for the scratch mode only (with --out). Stopping.")
        CONFIG = args.config.resolve()
    {
        "prepare": cmd_prepare,
        "run": cmd_run,
        "status": cmd_status,
        "finalize": cmd_finalize,
        "assemble": cmd_assemble,
        "human-check-draw": cmd_human_check_draw,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
