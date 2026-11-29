"""Plan step L3, local resolution: the units the first ROR round left without an accepted match.

Settings: config/institutions_l3b_v2_1.yaml, block local_resolution (decided by Uday, 27 Nov 2026,
15:30 CST; block revised: the second pass rejected, the web search dropped); level rules r1-r4:
config/institutions_v2_1.yaml; the CLI, retry and infra-wait rules: config/protocol_v2_1.yaml
labeling (the readings run as the labeling does). The rules are implemented in
src/ai_diabetology/local_institutions.py; its SPECIFIED list (the details the settings leave
open) goes into every manifest.

Every subcommand stops unless the settings file and its local_resolution block read
`status: decided`. Every write-once subcommand stops unless everything under scripts/revision,
config and src is committed and the settings file, the three prompts and the test-unit list are
files git tracks; it writes each output under a .partial name, makes it read-only and renames
it, the manifest last (sha256 of every input and output, the commit, versions, the settings and
their hash, the SPECIFIED list), and refuses to overwrite. Only `run` (without --dry-run) calls
a model: one `claude -p` call per batch, on Uday's subscription, in his own terminal, with no
tools at all. `run` is not write-once: it needs a commit but not a clean tree, because the
pins (below) hold everything its calls depend on, so a later stage's code and settings may be
edited while a reading runs; each run records the commit, the uncommitted paths under
scripts/revision, config and src, and the script's sha256 in its run_start log entry. The
first merge run, which writes the merge stage's pin, needs a clean tree.

Subcommands (production paths: data/labels_v2/ror/local_v2_1/ and outputs_v2/l3_local/):
    prepare            once. The units without an accepted first-round match (status other than
                       matched in data/labels_v2/ror/matches_all.parquet), their masked texts,
                       the rule-based candidates and the L8 site country (units.parquet), the
                       prepare-time abbreviation table the candidate used (abbreviations.csv),
                       and the r1 and r2 batches with their seeds (r1/batches, r2/batches).
    run --reading R    R: r1, r2, settle, merge1 or merge2. Resumable (done batches are kept).
                       Every call's input, raw output and error stream are archived under
                       R/attempts/, the command once in R/call_spec.json, each call's models,
                       duration and usage in R/log.jsonl. The output check includes the
                       alignment check; a failing batch is re-run once; the run pauses when more
                       than 1% of batches fail twice, on a usage limit, or when the infra waits
                       run out (re-run to resume). --limit N runs at most N batches;
                       --retry-failed re-runs failed batches (two new attempts each; pending
                       batches keep their count); --dry-run calls nothing: it writes the prompt,
                       the schema, the first pending message, the exact command and a shell
                       line, and prints the command line. One run per reading at a time
                       (R/run.lock, held with flock; a lock left by a run that is not alive is
                       taken over). Ctrl-C: no new batch starts, the running calls are stopped
                       (logged as interrupted, no attempt counted), the lock is released and
                       the run exits 130; run again to resume; a second Ctrl-C exits at once.
                       A closed terminal ends a run (exit 129) unless it was started under
                       nohup or in tmux.
    status             batches done, failed and pending per reading; time and usage; the
                       agreement of r1 and r2 so far.
    settle-prepare     once, when r1 and r2 are complete: the agreement, and the settle batches
                       (seed 20261242) for the disagreements: text, candidate and both answers.
    finalize           once, when the settle reading is complete: one final answer per unit
                       (final_answers.parquet).
    resolve            once: normalization, keys, the offline lookup in the archived dump (md5
                       checked), the local keys, the merge candidates (every pair inside a group
                       of keys joined by candidate pairs; it stops when a group holds more than
                       li.MERGE_COMPONENT_CAP keys), the groups (merge_components.parquet), and
                       the merge batches of merge1 and
                       merge2 (seeds 20261243 and 20261244); resolve's abbreviation table
                       (abbreviations_resolve.csv). The unit's places are recomputed from the
                       unit's text (li.text_places).
    merge-apply        once, when merge1 and merge2 are complete: pairs both call the same are
                       merged, without chaining (a group needs every two of its keys called the
                       same by both); the key -> local ID table with its flags, the merges with
                       both readings' reasons, and the components left unmerged for review
                       (merge_conflicts.parquet, keys as JSON lists).
    assemble           once: data/labels_v2/ror/unit_institution_all.parquet (every unit of the
                       first-round table once) and data/labels_v2/ror/local_registry_v2_1.parquet.
    report             once: outputs_v2/l3_local/report.md, report.json and CSVs.
    validate-draw      once: the 300 validation items (100 per route, seed 20261227, the 200
                       scratch-test units of config/l3_local_test_units.txt left out) and the
                       human 50 drawn from them (seed 20261228; 17, 17, 16); blind items show the
                       unit text and the assigned institution's name, country, city, types and
                       parent names, never the route or method (the key lies in a separate file).

--out DIR (any subcommand) is the scratch mode for dry runs: every output goes under DIR, which
must lie outside the project's tree and be empty or made by this mode (it holds a marker file);
the clean-tree and write-once checks are skipped and nothing is made read-only. Inputs are the
real ones. In the scratch mode `run` calls no model unless --allow-model-calls is given (tests
set a fake RUNNER); --skip-auth-check and KEEP_ANTHROPIC_API_KEY=1 are refused outside the
scratch mode with a fake runner (billing: subscription).

settle-prepare, finalize and merge-apply re-derive every label file of the readings they use
from its archived raw output (local_institutions.verify_reading) and stop on any difference.

Pins per stage (stage_pin): read (prepare, run r1, run r2), settle (settle-prepare, run settle,
finalize), resolve (resolve, which also writes the merge batches), merge (run merge1, run
merge2, merge-apply), assemble, validate (validate-draw), report. A stage pins its settings
(stage_settings: the keys of SETTINGS_KEYS; the read stage the reading block, less its keys
named agreement*, settle* and merge* and reading.readings.settle, with the organization terms,
refinements (a) and (b) and the labeling CLI; the settle stage reading.agreement* and
reading.settle* and readings.settle; the merge stage reading.merge*; resolve local_ids too;
assemble revised too), its prompt, its code (local_institutions.stage_code_sha256; the read
stage also the run wrapper's call path, SCRIPT_CODE_ROOTS), its level rules of
config/institutions_v2_1.yaml (read r1-r3, assemble r5, resolve the rest) and, for read, the
input tables, for validate the test units. Every step checks the pins of the stages before it
against their first manifests, and its own stage's against the first manifest of its stage when
there is one (prepare; settle-prepare; resolve; the first merge run, merge_pin_manifest.json, or
merge-apply; assemble; validate-draw; report). So a later stage's rule, prompt or code may
change while an earlier stage runs, and a change to a stage after its first step stops that
stage and every later one. Every manifest records the whole settings file (text and sha256).
Any new sub-key under local_resolution.reading is read-pinned unless its name starts with
agreement, settle or merge; text about the settle batches belongs in such a key, text about the
merge batches under local_ids (resolve writes them).

Usage:
    PY=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3
    $PY scripts/revision/l3c_local.py prepare
    $PY scripts/revision/l3c_local.py run --reading r1 --dry-run
    $PY scripts/revision/l3c_local.py run --reading r1
    $PY scripts/revision/l3c_local.py run --reading r2
    $PY scripts/revision/l3c_local.py settle-prepare
    $PY scripts/revision/l3c_local.py run --reading settle
    $PY scripts/revision/l3c_local.py finalize
    $PY scripts/revision/l3c_local.py resolve
    $PY scripts/revision/l3c_local.py run --reading merge1
    $PY scripts/revision/l3c_local.py run --reading merge2
    $PY scripts/revision/l3c_local.py merge-apply
    $PY scripts/revision/l3c_local.py assemble
    $PY scripts/revision/l3c_local.py report
    $PY scripts/revision/l3c_local.py validate-draw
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
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import labeling_v2, ror  # noqa: E402
from ai_diabetology import local_institutions as li  # noqa: E402
from ai_diabetology import ror_pass2 as rp  # noqa: E402
from ai_diabetology import websearch_l3 as wl  # noqa: E402

CONFIG = ROOT / "config/institutions_l3b_v2_1.yaml"
RULES_CONFIG = ROOT / "config/institutions_v2_1.yaml"
PROTOCOL = ROOT / "config/protocol_v2_1.yaml"
TEST_UNITS = ROOT / "config/l3_local_test_units.txt"
PROMPTS_DIR = ROOT / "config/prompts"
UNITS = ROOT / "data/labels_v2/units.parquet"
OCCURRENCES = ROOT / "data/labels_v2/unit_occurrences.parquet"
MATCHES = ROOT / "data/labels_v2/ror/matches_all.parquet"
MATCH_MANIFEST = ROOT / "outputs_v2/l3_ror/match_all_manifest.json"
L8_TABLE = ROOT / "data/labels_v2/countries_v2_1/unit_country_text_only.parquet"
ROR_DIR = ROOT / "data/labels_v2/ror"
RECORDS = ROOT / "outputs_v2/l3_local"
CLEAN_PATHS = ("scripts/revision", "config", "src")
SCRATCH_MARKER = ".l3c_local_scratch"
UNIT_INSTITUTION_FILE = "unit_institution_all.parquet"
REGISTRY_FILE = "local_registry_v2_1.parquet"
N_TEST_UNITS = 200
RUNNER = None  # tests set a fake runner here; None runs the CLI (li.cli_runner)
PROMPT_ROOT = ROOT  # the prompts are PROMPT_ROOT / li.PROMPT_FILES (tests point it elsewhere)


# --------------------------------------------------------------------------------------
# Helpers (as scripts/revision/l3_ror.py and l3c_websearch.py)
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


def commit_or_none() -> str | None:
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def prompt_path(role: str) -> Path:
    return PROMPT_ROOT / li.PROMPT_FILES[role]


def prompt_paths() -> list[Path]:
    return [prompt_path(r) for r in sorted(li.PROMPT_FILES)]


def require_clean(what: str, scratch: bool) -> None:
    """Stop unless every revision script, config file and pipeline module is committed and the
    settings file, the prompts and the test-unit list are files git tracks (not in scratch)."""
    if scratch:
        return
    if git("status", "--porcelain", "--", *CLEAN_PATHS):
        sys.exit(f"Commit everything under {', '.join(CLEAN_PATHS)} before {what}.")
    head_commit()
    for p in [CONFIG, *(ROOT / f for f in li.PROMPT_FILES.values()), TEST_UNITS]:
        if not git("ls-files", "--", rel(p)):
            sys.exit(f"{rel(p)} is not a file git tracks. Commit it before {what}.")


def rel(path: Path) -> str:
    path = Path(path).resolve()
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def versions() -> dict[str, str]:
    import pyarrow

    return {
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "pyarrow": pyarrow.__version__,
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
    the order given (the manifest, which marks the step done, goes last)."""
    for f in paths:
        if not scratch:
            read_only(partial(f))
    for f in paths:
        os.replace(partial(f), f)


def publish_dir(tmp: Path, final: Path, scratch: bool) -> None:
    if not scratch:
        for f in tmp.rglob("*"):
            if f.is_file():
                read_only(f)
    os.replace(tmp, final)


def write_partial_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str) + "\n")


def write_partial_parquet(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(partial(path), index=False)


def write_partial_csv(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(partial(path), index=False)


def modules() -> list[Path]:
    src = Path(li.__file__).parent
    return [
        src / n
        for n in (
            "local_institutions.py",
            "labeling_v2.py",
            "websearch_l3.py",
            "ror.py",
            "ror_pass2.py",
            "geography_v2.py",
            "units_v2.py",
        )
    ]


class Ctx:
    """Where a subcommand writes. The scratch mode (--out) writes only under a folder outside
    the project's tree that is empty or holds this mode's marker."""

    def __init__(self, out: Path | None) -> None:
        self.scratch = out is not None
        if out is not None:
            out = Path(out).resolve()
            if out.is_relative_to(ROOT.resolve()):
                sys.exit(f"--out must lie outside the project's tree ({out}). Stopping.")
            if out.exists() and any(out.iterdir()) and not (out / SCRATCH_MARKER).exists():
                sys.exit(f"--out {out} is not empty and was not made by the scratch mode.")
            out.mkdir(parents=True, exist_ok=True)
            (out / SCRATCH_MARKER).write_text("scratch output of l3c_local.py\n")
        self.out = out
        self.data = out / "data" if out else ROR_DIR
        self.records = out / "records" if out else RECORDS

    def paths(self) -> dict[str, Path]:
        d, r = self.data, self.records
        base = d / "local_v2_1"
        return {
            "base": base,
            "units": base / "units.parquet",
            "abbreviations": base / "abbreviations.csv",
            "abbreviations_resolve": base / "abbreviations_resolve.csv",
            "final": base / "final_answers.parquet",
            "resolved": base / "resolved.parquet",
            "entries": base / "local_entries.parquet",
            "pairs": base / "merge_candidates.parquet",
            "components": base / "merge_components.parquet",
            "key_ids": base / "key_ids.parquet",
            "merges": base / "merges.parquet",
            "decisions": base / "merge_decisions.parquet",
            "conflicts": base / "merge_conflicts.parquet",
            "validation": base / "validation",
            "unit_institution": d / UNIT_INSTITUTION_FILE,
            "registry": d / REGISTRY_FILE,
            "prepare_manifest": r / "prepare_manifest.json",
            "settle_manifest": r / "settle_prepare_manifest.json",
            "finalize_manifest": r / "finalize_manifest.json",
            "resolve_manifest": r / "resolve_manifest.json",
            "merge_manifest": r / "merge_apply_manifest.json",
            "merge_pin_manifest": r / "merge_pin_manifest.json",
            "assemble_manifest": r / "assemble_manifest.json",
            "report_md": r / "report.md",
            "report_json": r / "report.json",
            "report_manifest": r / "report_manifest.json",
            "validation_manifest": r / "validation_manifest.json",
        }

    def stage(self, reading: str) -> Path:
        return self.paths()["base"] / reading


def refuse_existing(paths: list[Path], ctx: Ctx, what: str) -> None:
    """Write once: stop if any output (or a .partial left by a stopped write) exists. In the
    scratch mode the old outputs are removed instead, only inside the scratch folder."""
    found = [q for p in paths for q in (p, partial(p)) if q.exists()]
    if not found:
        return
    if ctx.scratch:
        for q in found:
            if not q.resolve().is_relative_to(ctx.out):
                sys.exit(f"{q} lies outside the scratch folder. Stopping.")
            if q.is_dir():
                shutil.rmtree(q)
            else:
                q.unlink()
        return
    sys.exit(
        f"{what} is written once: {', '.join(rel(p) for p in found)} exist. If a write stopped "
        "part way, no manifest refers to these files: remove them and run again."
    )


# --------------------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------------------


def load_config(
    stage: str = "read", step: str = ""
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """(the settings file, the protocol, the checked reading settings) for a step of `stage`.
    Every step checks what the readings need (li.check_settings); a later stage's own checks run
    only in that stage's steps, so a later rule's text may change while an earlier stage runs.
    A key of local_resolution that is in no stage (SETTINGS_KEYS) stops prepare and every step
    after the readings until the code assigns it (run r1 and r2 do not use it)."""
    try:
        cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        sys.exit(f"{CONFIG.name} is not valid YAML ({str(e).splitlines()[0]} ...). Stopping.")
    if cfg.get("status") != "decided" or "revised" not in cfg:
        sys.exit(f"{CONFIG.name} is not decided or has no revised block. Stopping.")
    lr = cfg.get("local_resolution") or {}
    try:
        settings = li.check_settings(lr)
        li.check_stage_settings(lr, stage)
    except li.GuardError as e:
        sys.exit(str(e))
    unknown = sorted(set(lr) - {k for ks in SETTINGS_KEYS.values() for k in ks})
    if unknown and (step == "prepare" or stage != "read"):
        sys.exit(
            f"local_resolution.{', local_resolution.'.join(unknown)} is in no stage: add it to "
            f"SETTINGS_KEYS in {rel(Path(__file__))} before {step or 'this step'}."
        )
    phrases = rp.settings_other_language_phrases(
        cfg["second_pass"]["refinements"]["subunit_phrases_other_languages"]
    )
    if phrases != rp.SUBUNIT_PHRASES_OTHER_LANGUAGES:
        sys.exit("The refinement (a) phrases differ from ror_pass2's. Stopping.")
    if stage in ("assemble", "validate", "report"):
        out_text = " ".join(str(lr["output"]).split())
        if f"data/labels_v2/ror/{UNIT_INSTITUTION_FILE}" not in out_text:
            sys.exit("local_resolution.output does not name the unit institution file. Stopping.")
        if lr["local_ids"]["file"] != f"data/labels_v2/ror/{REGISTRY_FILE}":
            sys.exit("local_resolution.local_ids.file is not the registry file. Stopping.")
    protocol = yaml.safe_load(PROTOCOL.read_text(encoding="utf-8"))
    prompts_dir = (PROMPT_ROOT / "config/prompts").resolve()
    for p in prompt_paths():
        if not p.resolve().is_relative_to(prompts_dir) or not p.is_file():
            sys.exit(f"The prompt {rel(p)} is not a file under config/prompts. Stopping.")
    return cfg, protocol, settings


def cli_settings(protocol: dict[str, Any]) -> dict[str, Any]:
    lab = protocol["labeling"]
    return {"cli": lab["cli"], "retry": lab["retry"], "infra_retry": lab["infra_retry"]}


def settings_blocks(cfg: dict[str, Any], protocol: dict[str, Any]) -> dict[str, Any]:
    """Every settings block the step's rules come from (recorded in every manifest; each stage
    pins its own part: stage_settings)."""
    sp = cfg["second_pass"]
    return {
        "revised": cfg["revised"],
        "local_resolution": cfg["local_resolution"],
        "organization_terms": sp["organization_terms"],
        "refinements": {
            k: sp["refinements"][k] for k in ("subunit_phrases_other_languages", "group_rule")
        },
        "labeling_cli": cli_settings(protocol),
    }


def dump_path() -> tuple[Path, str]:
    rel_cfg = yaml.safe_load(RULES_CONFIG.read_text(encoding="utf-8"))["release"]
    return ROOT / rel_cfg["dump_path"] / rel_cfg["dump_file"], str(rel_cfg["dump_md5"])


def rules_block() -> dict[str, Any]:
    return yaml.safe_load(RULES_CONFIG.read_text(encoding="utf-8"))["rules"]


# --------------------------------------------------------------------------------------
# Stage pins
# --------------------------------------------------------------------------------------

# The keys of local_resolution each stage pins. The read stage also pins the organization terms,
# refinements (a) and (b) and the labeling's CLI rules; of reading, every key except those
# READING_KEY_STAGES gives to a later stage (by the start of its name) and readings.settle,
# which the settle stage pins. So any new sub-key under reading is read-pinned unless its name
# starts with agreement, settle or merge. local_ids is resolve's: resolve writes the merge
# candidates and batches by local_ids.merge_check. The assemble stage pins revised (the route).
# A dotted key names a sub-key: the report pins validation.limitations, which it prints with
# their counts (the validate stage pins the whole validation block).
SETTINGS_KEYS: dict[str, tuple[str, ...]] = {
    "read": ("status", "input", "candidate", "reading"),
    "resolve": ("normalization", "key", "ror_lookup", "not_identifiable", "local_ids"),
    "merge": (),
    "assemble": ("output",),
    "validate": ("validation",),
    "report": ("sensitivity", "validation.limitations"),
}
READING_KEY_STAGES = (("agreement", "settle"), ("settle", "settle"), ("merge", "merge"))
# The level rules of config/institutions_v2_1.yaml each stage pins, by the start of the rule's
# key; every other rule (r4_inactive_records, and any added later) is resolve's.
RULE_STAGES = {"read": ("r1_", "r2_", "r3_"), "assemble": ("r5_",)}
# The script's run path a call of a reading goes through, pinned with the read stage (with the
# read stage's view of the role tables). cmd_run's dispatch around it is recorded, not pinned:
# each run_start log entry holds the commit, the uncommitted paths and the script's sha256.
SCRIPT_CODE_ROOTS: dict[str, tuple[str, ...]] = {
    "read": ("call_reading", "sign_in_check", "cli_version", "check_batches"),
}
READING_STAGE = {
    "r1": "read",
    "r2": "read",
    "settle": "settle",
    "merge1": "merge",
    "merge2": "merge",
}
PIN_PARTS = {
    "settings_sha256": "settings",
    "prompt_sha256": "prompt",
    "code_sha256": "code",
    "script_code_sha256": "run wrapper code",
    "rules_sha256": "level rules (config/institutions_v2_1.yaml rules)",
    "units_table_sha256": "unit table",
    "matches_sha256": "first-round table",
    "l8_table_sha256": "L8 country table",
    "test_units_sha256": "test-unit list",
}


def reading_key_stage(key: str) -> str:
    """The stage that pins local_resolution.reading.<key> (READING_KEY_STAGES; else read)."""
    for start, stage in READING_KEY_STAGES:
        if str(key).startswith(start):
            return stage
    return "read"


def settings_value(lr: dict[str, Any], key: str) -> Any:
    """local_resolution's value at a SETTINGS_KEYS key ("validation.limitations": a sub-key)."""
    v: Any = lr
    for k in key.split("."):
        v = v.get(k) if isinstance(v, dict) else None
    return v


def stage_settings(cfg: dict[str, Any], protocol: dict[str, Any], stage: str) -> dict[str, Any]:
    """The settings a stage pins (SETTINGS_KEYS, READING_KEY_STAGES)."""
    lr = cfg.get("local_resolution") or {}
    r = dict(lr.get("reading") or {})
    readings = dict(r.get("readings") or {})
    own = {f"reading.{k}": v for k, v in r.items() if reading_key_stage(k) == stage}
    if stage == "read":
        reading = {k: v for k, v in r.items() if reading_key_stage(k) == "read"}
        if "readings" in reading:
            reading["readings"] = {k: v for k, v in readings.items() if k != "settle"}
        sp = cfg["second_pass"]
        return {
            "local_resolution": {
                **{k: lr.get(k) for k in SETTINGS_KEYS["read"] if k != "reading"},
                "reading": reading,
            },
            "organization_terms": sp["organization_terms"],
            "refinements": {
                k: sp["refinements"][k] for k in ("subunit_phrases_other_languages", "group_rule")
            },
            "labeling_cli": cli_settings(protocol),
        }
    if stage == "settle":
        return {**own, "reading.readings.settle": readings.get("settle")}
    out = {**{k: settings_value(lr, k) for k in SETTINGS_KEYS[stage]}, **own}
    if stage == "assemble":
        out["revised"] = cfg.get("revised")
    return out


def stage_rules(stage: str) -> dict[str, Any] | None:
    """The level rules a stage pins (RULE_STAGES; resolve every rule no other stage takes)."""
    rules = rules_block()
    taken = {k for starts in RULE_STAGES.values() for k in rules if str(k).startswith(starts)}
    if stage in RULE_STAGES:
        return {k: v for k, v in rules.items() if str(k).startswith(RULE_STAGES[stage])}
    if stage == "resolve":
        return {k: v for k, v in rules.items() if k not in taken}
    return None


def script_code_items(stage: str) -> dict[str, str]:
    """The script's code a stage pins (SCRIPT_CODE_ROOTS, with that stage's view of the role
    tables), less what the stage's module code pin already holds (li.stage_code)."""
    roots = SCRIPT_CODE_ROOTS.get(stage)
    if not roots:
        return {}
    items = li.code_items(roots, namespace=globals(), stage=stage)
    for k in li.stage_code(stage):
        items.pop(k, None)
    return items


def stage_pin(cfg: dict[str, Any], protocol: dict[str, Any], stage: str) -> dict[str, Any]:
    """What a stage's outputs depend on: its settings, its prompt, its code (li.stage_code; for
    the read stage also the run wrapper's call path), its level rules, and for the read stage
    the input tables, for validate the test units."""
    pin: dict[str, Any] = {
        "settings_sha256": ror.settings_sha(stage_settings(cfg, protocol, stage))
    }
    role = li.STAGE_PROMPTS.get(stage)
    if role:
        pin["prompt_sha256"] = sha(prompt_path(role))
    if stage in li.CODE_ROOTS:
        pin["code_sha256"] = li.stage_code_sha256(stage)
    if stage in SCRIPT_CODE_ROOTS:
        pin["script_code_sha256"] = li.pin_of(script_code_items(stage))
    rules = stage_rules(stage)
    if rules is not None:
        pin["rules_sha256"] = ror.settings_sha(rules)
    if stage == "read":
        pin["units_table_sha256"] = sha(UNITS)
        pin["matches_sha256"] = sha(MATCHES)
        pin["l8_table_sha256"] = sha(L8_TABLE)
    if stage == "validate":
        pin["test_units_sha256"] = sha(TEST_UNITS)
    return pin


def stage_manifest(ctx: Ctx, stage: str) -> tuple[dict[str, Any] | None, Path]:
    """The first manifest of a stage, which holds its pin (None while it has none). The merge
    stage's is written by its first merge run, or by merge-apply when no merge reading ran."""
    p = ctx.paths()
    names = {
        "read": ["prepare_manifest"],
        "settle": ["settle_manifest"],
        "resolve": ["resolve_manifest"],
        "merge": ["merge_pin_manifest", "merge_manifest"],
        "assemble": ["assemble_manifest"],
        "validate": ["validation_manifest"],
        "report": ["report_manifest"],
    }[stage]
    for n in names:
        if p[n].exists():
            return json.loads(p[n].read_text(encoding="utf-8")), p[n]
    return None, p[names[0]]


def pin_changes(stage: str, then: dict[str, Any] | None, now_: dict[str, Any]) -> list[str]:
    if then is None:
        return [f"{stage} stage (its manifest holds no pin)"]
    return [
        f"{stage} {PIN_PARTS.get(k, k)}"
        for k in sorted(set(then) | set(now_))
        if then.get(k) != now_.get(k)
    ]


def check_pins(
    ctx: Ctx, cfg: dict[str, Any], protocol: dict[str, Any], stage: str, step: str, note=False
) -> None:
    """Stop unless the pins of the stages before `stage` are the ones their first manifests
    recorded and, when the stage has a first manifest already, its own pin is too. With note
    (a dry run), only print what changed."""
    changed: list[str] = []
    since: list[str] = []
    for s in (*li.UPSTREAM[stage], stage):
        m, path = stage_manifest(ctx, s)
        if m is None:
            if s == stage:
                continue
            sys.exit(f"{step}: the {s} stage has not run ({rel(path)} is missing).")
        diff = pin_changes(s, (m.get("pins") or {}).get(s), stage_pin(cfg, protocol, s))
        if diff:
            changed += diff
            since.append(str(m.get("step")))
    if not changed:
        return
    msg = (
        f"{', '.join(changed)} changed since {', '.join(dict.fromkeys(since))} recorded it. A "
        "stage's steps and every later stage use what the stage's first step recorded: revert "
        "the change, or redo the stage from its first step."
    )
    if note:
        print("Note:", msg)
        return
    sys.exit(f"{step}: {msg}")


def manifest_base(step: str, stage: str, ctx: Ctx, cfg, protocol) -> dict[str, Any]:
    """The common part of every manifest: the whole settings file (text and sha256), the blocks
    the rules come from, the pins of the step's stage and the stages before it, what the
    stage's code pin covers, and the record of the script, modules and prompts."""
    return {
        "step": step,
        "stage": stage,
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "scratch": ctx.scratch,
        "config": rel(CONFIG),
        "config_sha256": sha(CONFIG),
        "config_text": CONFIG.read_text(encoding="utf-8"),
        "settings": settings_blocks(cfg, protocol),
        "pins": {s: stage_pin(cfg, protocol, s) for s in (*li.UPSTREAM[stage], stage)},
        "code_items": {stage: li.stage_code_items(stage)} if stage in li.CODE_ROOTS else {},
        "script_code_items": {stage: sorted(script_code_items(stage))}
        if stage in SCRIPT_CODE_ROOTS
        else {},
        "record": {
            "script_sha256": sha(Path(__file__)),
            "modules_sha256": {f.name: sha(f) for f in modules()},
            "prompts_sha256": {li.PROMPT_FILES[r]: sha(prompt_path(r)) for r in li.PROMPT_FILES},
        },
        "specified": list(li.SPECIFIED),
        "versions": versions(),
        "commit": commit_or_none() if ctx.scratch else head_commit(),
    }


def files_sha(paths: Iterable[Path]) -> dict[str, str]:
    return {rel(p): sha(p) for p in paths if Path(p).is_file()}


def batches_sha(stage: Path) -> dict[str, str]:
    return {f.name: sha(f) for f in sorted((stage / "batches").glob("*.json"))}


def labels_sha(stage: Path) -> dict[str, str]:
    return {f.name: sha(f) for f in sorted((stage / "labels").glob("*.json"))}


def load_manifest(path: Path, what: str) -> dict[str, Any]:
    if not path.exists():
        sys.exit(f"{what} first ({rel(path)} is missing).")
    return json.loads(path.read_text(encoding="utf-8"))


def check_outputs(manifest: dict[str, Any], paths: Iterable[Path]) -> None:
    """Stop unless each file is the one the manifest recorded."""
    rec = manifest.get("outputs") or {}
    for p in paths:
        if rec.get(rel(p)) != (sha(p) if Path(p).is_file() else None):
            sys.exit(f"{rel(p)} differs from the one {manifest.get('step')} wrote. Stopping.")


def load_checked_dump() -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    zpath, want = dump_path()
    got = md5(zpath)
    if got != want:
        sys.exit(f"The dump's md5 {got} is not the archived release's {want}. Stopping.")
    dump = wl.load_dump(zpath)
    return dump, {"path": rel(zpath), "md5": got, "records": len(dump)}


def test_units() -> list[str]:
    ids = TEST_UNITS.read_text(encoding="utf-8").split()
    if len(ids) != N_TEST_UNITS or len(set(ids)) != len(ids):
        sys.exit(f"{rel(TEST_UNITS)} must list {N_TEST_UNITS} distinct unit IDs. Stopping.")
    return ids


def read_first() -> pd.DataFrame:
    first = pd.read_parquet(MATCHES)
    if MATCH_MANIFEST.exists():
        want = json.loads(MATCH_MANIFEST.read_text()).get("matches_sha256")
        if want and want != sha(MATCHES):
            sys.exit("matches_all.parquet differs from its match manifest. Stopping.")
    return first


# --------------------------------------------------------------------------------------
# prepare
# --------------------------------------------------------------------------------------


def prepare_units(cfg: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The prepared unit table: masked text, candidate, text city and the L8 site country of
    every unit without an accepted first-round match."""
    first = read_first()
    units = pd.read_parquet(UNITS)
    left = set(first.loc[first["status"].ne("matched"), "unit_id"])
    vocab = li.vocabulary(cfg["second_pass"]["organization_terms"], units["unit_text"])
    l8 = pd.read_parquet(L8_TABLE).set_index("unit_id")
    u = units.loc[units["unit_id"].isin(left)].sort_values("unit_id").reset_index(drop=True)
    missing = sorted(left - set(u["unit_id"]))
    if missing:
        sys.exit(f"{len(missing)} unmatched units are not in the unit table. Stopping.")
    no_l8 = sorted(set(u["unit_id"]) - set(l8.index))
    if no_l8:
        sys.exit(f"{len(no_l8)} units have no L8 country row. Stopping.")
    rows = []
    for r in u.to_dict("records"):
        text, masked = li.mask_text(r["unit_text"], vocab.pattern)
        cand = li.rule_candidate(r["unit_text"], vocab)
        c8 = l8.loc[r["unit_id"]]
        site, shown = li.site_countries(
            c8["country_code"], c8["status"], c8["multi_site"], c8.get("sites")
        )
        flags = [f"{m}_masked" for m in masked]
        if bool(c8["multi_site"]):
            flags.append("multi_site")
        cand_name = li.mask_text(cand.name, vocab.pattern)[0] if cand.name else ""
        rows.append(
            {
                "unit_id": r["unit_id"],
                "text": text,
                "unit_key": r["unit_key"],
                "n_pubs": int(r["n_pubs"]),
                "first_year": int(r["first_year"]),
                "site_country": site,
                "site_countries": shown,
                "site_status": str(c8["status"]),
                "multi_site": bool(c8["multi_site"]),
                "candidate": cand_name,
                "candidate_rule": cand.rule,
                "candidate_identifiable": cand.identifiable,
                "n_org_segments": cand.n_org_segments,
                "text_city": cand.city,
                "text_cities": "|".join(cand.cities),
                "flags": "|".join(sorted(flags)),
            }
        )
    out = pd.DataFrame(rows)
    counts = {
        "units": len(out),
        "units_on_one_publication": int((out["n_pubs"] == 1).sum()),
        "candidates_identifiable_by_rule": int(out["candidate_identifiable"].sum()),
        "candidate_rules": out["candidate_rule"].value_counts().to_dict(),
        "site_country_none": int(out["site_country"].eq("").sum()),
        "multi_site": int(out["multi_site"].sum()),
        "site_countries_several": int(out["site_countries"].str.contains("; ").sum()),
        "masked": dict(
            Counter(f for x in out["flags"] for f in x.split("|") if f.endswith("_masked"))
        ),
        "text_city_found": int(out["text_city"].ne("").sum()),
        "lead_vocabulary": len(vocab.leads),
    }
    return out, counts


def cmd_prepare(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, protocol, settings = load_config("read", "prepare")
    p = ctx.paths()
    refuse_existing([p["base"], p["prepare_manifest"]], ctx, "prepare")
    require_clean("preparing the local resolution", ctx.scratch)
    tests = test_units()
    units, counts = prepare_units(cfg)
    outside = sorted(set(tests) - set(units["unit_id"]))
    if outside:
        sys.exit(f"{len(outside)} test units are not among the units to read. Stopping.")
    by_id = units.set_index("unit_id").to_dict("index")
    ids = list(units["unit_id"])
    tmp = partial(p["base"])
    if tmp.exists():
        shutil.rmtree(tmp)
    batches = {}
    for reading in li.READ_PASSES:
        seed = settings["seeds"][reading]
        batches[reading] = li.reading_batches(ids, by_id, reading, seed, settings["batch_size"])
        for b in batches[reading]:
            wl.write_json(tmp / reading / "batches" / f"{b['batch_id']}.json", b)
    units.to_parquet(tmp / "units.parquet", index=False)
    li.abbreviation_table(li.PREP_ABBREVIATIONS).to_csv(tmp / "abbreviations.csv", index=False)
    publish_dir(tmp, p["base"], ctx.scratch)
    written = [p["units"], p["abbreviations"]]
    m = manifest_base("prepare", "read", ctx, cfg, protocol)
    m.update(
        inputs={**files_sha([UNITS, MATCHES, L8_TABLE, TEST_UNITS]), "settings": rel(CONFIG)},
        outputs=files_sha(written),
        batches_sha256={r: batches_sha(ctx.stage(r)) for r in li.READ_PASSES},
        seeds={r: settings["seeds"][r] for r in li.READ_PASSES},
        batch_size=settings["batch_size"],
        counts={
            **counts,
            "batches": {r: len(b) for r, b in batches.items()},
            "test_units": len(tests),
        },
    )
    write_partial_json(p["prepare_manifest"], m)
    publish([p["prepare_manifest"]], ctx.scratch)
    print(json.dumps(m["counts"], indent=2))
    print("written:", rel(p["base"]), "and", rel(p["prepare_manifest"]))


# --------------------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------------------


def batch_manifest(ctx: Ctx, reading: str) -> tuple[dict[str, Any], Path]:
    """The manifest that built a reading's batches."""
    p = ctx.paths()
    if reading in li.READ_PASSES:
        return load_manifest(p["prepare_manifest"], "Run prepare"), p["prepare_manifest"]
    if reading == "settle":
        return load_manifest(p["settle_manifest"], "Run settle-prepare"), p["settle_manifest"]
    return load_manifest(p["resolve_manifest"], "Run resolve"), p["resolve_manifest"]


def check_batches(ctx: Ctx, reading: str, manifest: dict[str, Any]) -> None:
    want = (manifest.get("batches_sha256") or {}).get(reading)
    if want is None or batches_sha(ctx.stage(reading)) != want:
        sys.exit(f"The {reading} batches differ from the ones {manifest['step']} wrote. Stopping.")


def cli_version(binary: str) -> str:
    try:
        r = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=30)
        return (r.stdout or r.stderr).strip()
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return f"unavailable ({e})"


def sign_in_check(
    args: argparse.Namespace, cfg: dict[str, Any], cli: dict, fake_runner: bool = False
) -> dict[str, Any]:
    """As the labeling: the calls run on the Claude subscription, so a sign-in that would bill an
    API key or a cloud provider is refused. Records method and plan only. The escape hatches
    (KEEP_ANTHROPIC_API_KEY=1, --skip-auth-check) work only with a fake runner in the scratch
    mode: billing is decided as subscription, and CLAUDE.md asks before spending money."""
    if cfg["local_resolution"]["reading"].get("billing") != "subscription":
        sys.exit("local_resolution.reading.billing is not 'subscription'. Stopping.")
    if os.environ.get("KEEP_ANTHROPIC_API_KEY") == "1":
        if not fake_runner:
            sys.exit(
                "KEEP_ANTHROPIC_API_KEY=1 would bill the API key; the readings run on the "
                "subscription. Unset it and run again."
            )
        return {"checked": False, "reason": "KEEP_ANTHROPIC_API_KEY=1 (fake runner)"}
    if args.skip_auth_check:
        if not fake_runner:
            sys.exit("--skip-auth-check is only for the scratch mode with a fake runner.")
        return {"checked": False, "reason": "--skip-auth-check (fake runner)"}
    auth = labeling_v2.check_auth(os.environ.get("CLAUDE_BIN") or cli["binary"])
    if auth.ok is False:
        sys.exit(f"Sign-in check: {auth.reason}. Sign in (`claude auth login`) and run again.")
    if auth.ok is None:
        print(f"Warning: {auth.reason}. Continuing; `claude auth status` should show claude.ai.")
    return {"checked": True, "ok": auth.ok, "reason": auth.reason, **auth.recorded}


def shell_line(spec: li.ReadingSpec, files: dict[str, Path], cwd: Path) -> str:
    """The command as one shell line: the prompt and the schema read from the files beside it
    (the exact argv is in the _command.json file), the batch on standard input, and the
    variables call_env removes unset."""
    cmd = spec.command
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


def dry_run(spec: li.ReadingSpec, base: Path) -> None:
    out = base / "dry_run"
    out.mkdir(parents=True, exist_ok=True)
    r = spec.reading
    files = {
        "prompt": out / f"{r}_system_prompt.md",
        "schema": out / f"{r}_schema.json",
        "message": out / f"{r}_first_message.txt",
        "command": out / f"{r}_command.json",
        "line": out / f"{r}_command.sh",
    }
    files["prompt"].write_text(spec.system_prompt, encoding="utf-8")
    schema = spec.command[spec.command.index("--json-schema") + 1]
    files["schema"].write_text(schema, encoding="utf-8")
    files["command"].write_text(json.dumps(spec.command, indent=1, ensure_ascii=False))
    status = labeling_v2.stage_status(spec.stage_dir)
    pending = [b for b, s in status.items() if s == "pending"]
    if pending:
        batch = json.loads((spec.stage_dir / "batches" / f"{pending[0]}.json").read_text())
        files["message"].write_text(spec.render(batch["items"]), encoding="utf-8")
        print(f"First pending batch {pending[0]}: {len(batch['items'])} items.")
    else:
        files["message"].write_text("", encoding="utf-8")
        print("No pending batch to show.")
    line = shell_line(spec, files, spec.stage_dir / "_empty_cwd")
    files["line"].write_text(line + "\n", encoding="utf-8")
    shown = [
        "<system prompt>" if c == spec.system_prompt else "<json schema>" if c == schema else c
        for c in spec.command
    ]
    print("Command:", " ".join(shlex.quote(c) for c in shown))
    print("Exact line:", rel(files["line"]))
    print("Status:", dict(Counter(status.values())))


def pin_merge_stage(ctx: Ctx, cfg, protocol) -> None:
    """The first merge run writes the merge stage's pin (merge_pin_manifest.json), so that the
    merge prompt and code may still change after resolve and before merge1 starts. Created
    exclusively from a temporary file of this process (a run that starts at the same time
    writes its own and, when it links second, reads the first one's)."""
    p = ctx.paths()
    path = p["merge_pin_manifest"]
    if path.exists():
        return
    m = manifest_base("merge-pin (first merge run)", "merge", ctx, cfg, protocol)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.partial")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.unlink(missing_ok=True)  # left by a run of this process ID stopped between the writes
    tmp.write_text(json.dumps(m, indent=2, ensure_ascii=False, default=str) + "\n")
    if not ctx.scratch:
        read_only(tmp)
    try:
        os.link(tmp, path)
    except FileExistsError:
        pass
    finally:
        tmp.unlink(missing_ok=True)


def tree_record(ctx: Ctx) -> dict[str, Any]:
    """The commit and the uncommitted paths under CLEAN_PATHS, as `git status --porcelain`
    gives them, and the script's sha256: the record of a run's wrapper (run_start). None when
    git is not there (the scratch mode outside a repository)."""
    if ctx.scratch:
        r = subprocess.run(
            ["git", "status", "--porcelain", "--", *CLEAN_PATHS],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        status = r.stdout if r.returncode == 0 else None
        commit = commit_or_none()
    else:
        status = git("status", "--porcelain", "--", *CLEAN_PATHS)
        commit = head_commit()
    return {
        "commit": commit,
        "uncommitted": None if status is None else [x for x in status.splitlines() if x],
        "script_sha256": sha(Path(__file__)),
        "modules_sha256": {f.name: sha(f) for f in modules()},
    }


def call_reading(
    args: argparse.Namespace,
    ctx: Ctx,
    cfg: dict[str, Any],
    protocol: dict[str, Any],
    settings: dict[str, Any],
    spec: li.ReadingSpec,
    runner: Any,
    record: dict[str, Any],
    before_calls: Any = None,
) -> dict[str, Any]:
    """What every call of a reading goes through (pinned with the read stage: SCRIPT_CODE_ROOTS):
    the scratch mode calls no model without a fake runner or --allow-model-calls; the sign-in
    check (billing: subscription); the run_start record; li.run_reading with the real runner
    (li.cli_runner) unless a test passes a fake, and read-only archives in production."""
    cli = protocol["labeling"]["cli"]
    fake = runner is not None
    if ctx.scratch and not fake and not args.allow_model_calls:
        sys.exit(
            "The scratch mode calls no model: use --dry-run, or --allow-model-calls to call the "
            "CLI on the real texts (ask Uday first)."
        )
    auth = sign_in_check(args, cfg, cli, fake_runner=fake and ctx.scratch)
    if before_calls is not None:
        before_calls()
    # with a fake runner the CLI binary is never started, not even for its version
    version = "fake runner" if fake else cli_version(os.environ.get("CLAUDE_BIN") or cli["binary"])
    li.append_jsonl(
        spec.stage_dir / "log.jsonl",
        {
            "event": "run_start",
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "cli_version": version,
            "tools": [],
            "billing": cfg["local_resolution"]["reading"].get("billing"),
            "auth": auth,
            "workers": args.workers or settings["concurrency"],
            **record,
            "fake_runner": fake,
        },
    )
    print("Claude Code CLI:", version)
    rs = li.run_settings(protocol, args.workers or settings["concurrency"])
    try:
        return li.run_reading(
            spec,
            rs,
            runner=runner if fake else li.cli_runner,
            retry_failed=args.retry_failed,
            limit=args.limit,
            read_only=not ctx.scratch,
        )
    except li.GuardError as e:
        sys.exit(str(e))


def cmd_run(args: argparse.Namespace) -> None:
    """A reading's run. Not write-once, so it needs a commit but not a clean tree: the pins
    (check_pins) hold the settings, prompt and code its calls depend on, and the run records the
    uncommitted paths (tree_record). The first merge run writes the merge stage's pin and so
    needs a clean tree, as every first manifest does."""
    ctx = Ctx(args.out)
    stage = READING_STAGE[args.reading]
    step = f"run --reading {args.reading}"
    cfg, protocol, settings = load_config(stage, step)
    manifest, _ = batch_manifest(ctx, args.reading)
    check_batches(ctx, args.reading, manifest)
    check_pins(ctx, cfg, protocol, stage, step, note=args.dry_run)
    cli = protocol["labeling"]["cli"]
    spec = li.reading_spec(args.reading, ctx.stage(args.reading), cli, settings, root=PROMPT_ROOT)
    if args.dry_run:
        dry_run(spec, ctx.paths()["base"])
        return
    first_merge = stage == "merge" and not ctx.paths()["merge_pin_manifest"].exists()
    if first_merge:
        require_clean(f"the first merge run ({args.reading})", ctx.scratch)
    record = tree_record(ctx)
    if record["uncommitted"]:
        print(
            f"Note: {len(record['uncommitted'])} uncommitted path(s) under "
            f"{', '.join(CLEAN_PATHS)}; the {stage} pins hold, so the run goes on (recorded in "
            "its run_start log entry)."
        )

    def merge_pin() -> None:
        pin_merge_stage(ctx, cfg, protocol)
        check_pins(ctx, cfg, protocol, stage, step)  # against the pin, also another run's

    summary = call_reading(
        args,
        ctx,
        cfg,
        protocol,
        settings,
        spec,
        RUNNER,
        record,
        before_calls=merge_pin if stage == "merge" else None,
    )
    print(json.dumps(summary, indent=2))
    print(json.dumps(li.usage_summary(spec.stage_dir), indent=2))
    if summary.get("interrupted"):
        again = shlex.join(
            [
                "scripts/revision/l3c_local.py",
                "run",
                "--reading",
                args.reading,
                *(["--out", str(args.out)] if args.out else []),
            ]
        )
        print(
            "Interrupted (Ctrl-C). run.lock is released; every unfinished batch stays pending "
            "and an interrupted call counts as no attempt. To resume, run again:\n"
            f"    $PY {again}",
            file=sys.stderr,
        )
        raise SystemExit(130)
    if summary.get("paused"):
        sys.exit("Paused (usage limit, repeated errors or failed batches). Re-run to resume.")


# --------------------------------------------------------------------------------------
# status
# --------------------------------------------------------------------------------------


def cmd_status(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    load_config()
    out: dict[str, Any] = {}
    for r in li.READINGS:
        d = ctx.stage(r)
        if (d / "batches").exists():
            st = labeling_v2.stage_status(d)
            out[r] = {
                "batches": {
                    k: sum(v == k for v in st.values()) for k in ("done", "failed", "pending")
                },
                "usage": li.usage_summary(d),
            }
    if all((ctx.stage(r) / "labels").exists() for r in li.READ_PASSES):
        r1, r2 = (li.load_answers(ctx.stage(r)) for r in li.READ_PASSES)
        out["agreement_r1_r2"] = li.agreement(r1, r2)
    print(json.dumps(out, indent=2, default=str))


# --------------------------------------------------------------------------------------
# settle-prepare, finalize
# --------------------------------------------------------------------------------------


def prepared(ctx: Ctx) -> tuple[dict[str, Any], pd.DataFrame]:
    """The prepare manifest and the prepared units, checked against it (the pins: check_pins)."""
    p = ctx.paths()
    m = load_manifest(p["prepare_manifest"], "Run prepare")
    check_outputs(m, [p["units"], p["abbreviations"]])
    return m, pd.read_parquet(p["units"])


def verified(ctx: Ctx, protocol, settings, readings: Iterable[str]) -> dict[str, Any]:
    """Re-derive every label file of the readings from the archive (verify_reading); stop on
    any difference. Returns each reading's verification and production record."""
    out = {}
    for r in readings:
        cli = protocol["labeling"]["cli"]
        spec = li.reading_spec(r, ctx.stage(r), cli, settings, root=PROMPT_ROOT)
        try:
            check = li.verify_reading(spec)
        except li.GuardError as e:
            sys.exit(str(e))
        out[r] = {**check, **li.reading_record(ctx.stage(r))}
    return out


def cmd_settle_prepare(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, protocol, settings = load_config("settle", "settle-prepare")
    p = ctx.paths()
    stage = ctx.stage("settle")
    refuse_existing([stage, p["settle_manifest"]], ctx, "settle-prepare")
    require_clean("preparing the settle reading", ctx.scratch)
    check_pins(ctx, cfg, protocol, "settle", "settle-prepare")
    _, units = prepared(ctx)
    for r in li.READ_PASSES:
        if not li.reading_complete(ctx.stage(r)):
            sys.exit(f"Run {r} to completion first (status shows what is left).")
    readings = verified(ctx, protocol, settings, li.READ_PASSES)
    r1, r2 = (li.load_answers(ctx.stage(r)) for r in li.READ_PASSES)
    ids = list(units["unit_id"])
    for name, ans in (("r1", r1), ("r2", r2)):
        if set(ans) != set(ids):
            sys.exit(f"{name} answers do not cover exactly the prepared units. Stopping.")
    differ = sorted(u for u in ids if not li.readings_agree(r1[u], r2[u]))
    by_id = units.set_index("unit_id").to_dict("index")
    seed = settings["seeds"]["settle"]
    batches = li.settle_batches(differ, by_id, r1, r2, seed, settings["batch_size"])
    tmp = partial(stage)
    if tmp.exists():
        shutil.rmtree(tmp)
    (tmp / "batches").mkdir(parents=True)
    for b in batches:
        wl.write_json(tmp / "batches" / f"{b['batch_id']}.json", b)
    publish_dir(tmp, stage, ctx.scratch)
    m = manifest_base("settle-prepare", "settle", ctx, cfg, protocol)
    m.update(
        inputs={
            "r1_labels_sha256": labels_sha(ctx.stage("r1")),
            "r2_labels_sha256": labels_sha(ctx.stage("r2")),
        },
        outputs={},
        batches_sha256={"settle": batches_sha(stage)},
        seed=seed,
        ab_order=f"random.Random('{seed}/ab'), one draw per unit in batch order",
        agreement=li.agreement(r1, r2),
        readings=readings,
        counts={
            "disagreements": len(differ),
            "batches": len(batches),
            "a_is": dict(Counter(it["a_is"] for b in batches for it in b["items"])),
        },
    )
    write_partial_json(p["settle_manifest"], m)
    publish([p["settle_manifest"]], ctx.scratch)
    print(json.dumps({"agreement": m["agreement"], **m["counts"]}, indent=2))


def cmd_finalize(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, protocol, settings = load_config("settle", "finalize")
    p = ctx.paths()
    refuse_existing([p["final"], p["finalize_manifest"]], ctx, "finalize")
    require_clean("finalizing the readings", ctx.scratch)
    sm = load_manifest(p["settle_manifest"], "Run settle-prepare")
    check_pins(ctx, cfg, protocol, "settle", "finalize")
    _, units = prepared(ctx)
    check_batches(ctx, "settle", sm)
    for r in li.READ_PASSES:
        if labels_sha(ctx.stage(r)) != sm["inputs"][f"{r}_labels_sha256"]:
            sys.exit(f"The {r} answers changed since settle-prepare. Stopping.")
    stage = ctx.stage("settle")
    if sm["counts"]["batches"] and not li.reading_complete(stage):
        sys.exit("Run the settle reading to completion first (status shows what is left).")
    used = [*li.READ_PASSES, "settle"] if sm["counts"]["batches"] else list(li.READ_PASSES)
    readings = verified(ctx, protocol, settings, used)
    r1, r2 = (li.load_answers(ctx.stage(r)) for r in li.READ_PASSES)
    settle = li.load_answers(stage) if sm["counts"]["batches"] else {}
    a_is = {
        it["unit_id"]: it["a_is"]
        for f in sorted((stage / "batches").glob("*.json"))
        for it in json.loads(f.read_text())["items"]
    }
    try:
        final = li.final_answers(units["unit_id"], r1, r2, settle, a_is)
    except li.GuardError as e:
        sys.exit(str(e))
    write_partial_parquet(p["final"], final)
    publish([p["final"]], ctx.scratch)
    m = manifest_base("finalize", "settle", ctx, cfg, protocol)
    m.update(
        inputs={
            "r1_labels_sha256": labels_sha(ctx.stage("r1")),
            "r2_labels_sha256": labels_sha(ctx.stage("r2")),
            "settle_labels_sha256": labels_sha(stage),
        },
        outputs=files_sha([p["final"]]),
        counts={
            "units": len(final),
            "by_source": final["source"].value_counts().to_dict(),
            "identifiable": int(final["identifiable"].sum()),
            "settle_matches": final.loc[final["source"].eq("settle"), "settle_matches"]
            .value_counts()
            .to_dict(),
            "flags": dict(Counter(f for x in final["flags"] for f in x.split("|") if f)),
        },
        usage={r: li.usage_summary(ctx.stage(r)) for r in ("r1", "r2", "settle")},
        readings=readings,
    )
    write_partial_json(p["finalize_manifest"], m)
    publish([p["finalize_manifest"]], ctx.scratch)
    print(json.dumps(m["counts"], indent=2))


# --------------------------------------------------------------------------------------
# resolve
# --------------------------------------------------------------------------------------


def publications(unit_ids: Iterable[str]) -> dict[str, set[str]]:
    ids = set(unit_ids)
    occ = pd.read_parquet(OCCURRENCES, columns=["unit_id", "pmid"])
    occ = occ.loc[occ["unit_id"].isin(ids)]
    return {u: set(g.astype(str)) for u, g in occ.groupby("unit_id")["pmid"]}


def unit_places(cfg: dict[str, Any], unit_ids: Iterable[str]) -> list[str]:
    """The places of each unit (li.text_places, as JSON), recomputed from its text in the L2
    unit table with the candidate's vocabulary as prepare builds it (the organization terms, and
    the sub-unit names over every unit text)."""
    units = pd.read_parquet(UNITS, columns=["unit_id", "unit_text"])
    vocab = li.vocabulary(cfg["second_pass"]["organization_terms"], units["unit_text"])
    text = dict(zip(units["unit_id"], units["unit_text"], strict=True))
    return [json.dumps(li.text_places(text[u], vocab), ensure_ascii=False) for u in unit_ids]


def resolve_counts(res: pd.DataFrame) -> dict[str, Any]:
    ident = res.loc[res["identifiable"]]
    linked = ident["ror_id"].ne("")
    flags = Counter(f for x in ident["flags"] for f in x.split("|") if f)
    return {
        "units": len(res),
        "identifiable": len(ident),
        "offline_ror_links": int(linked.sum()),
        "local_units": int((~linked).sum()),
        "local_keys": int(ident.loc[~linked, "key"].nunique()),
        "link_via": ident.loc[linked, "link_via"].value_counts().to_dict(),
        "found_by": ident.loc[linked, "found_by"].value_counts().to_dict(),
        "link_flags": li.link_flag_counts(ident["flags"]),
        "key_kinds_local_units": ident.loc[~linked, "key_kind"].value_counts().to_dict(),
        "known_name_disagree": flags.get("known_name_disagree", 0),
        "known_name_disagree_no_link": flags.get("known_name_disagree_no_link", 0),
        "settled_city": flags.get("settled_city", 0),
        "try1": ident.groupby(["try1_status", "try1_family_rule"])
        .size()
        .rename("units")
        .reset_index()
        .to_dict("records"),
        "try2": ident.loc[ident["try2_field"].ne("")]
        .groupby(["try2_status", "try2_family_rule"])
        .size()
        .rename("units")
        .reset_index()
        .to_dict("records"),
        "successor_followed": int(ident["flags"].str.contains("successor_followed").sum()),
        "generic_keys": int(ident.loc[ident["generic"], "key"].nunique()),
        "prefix_records_not_campus": int(
            ident["flags"].str.contains("prefix_records_not_campus").sum()
        ),
        "name_shared_in_ror_local_units": int(
            ident.loc[~linked, "flags"].str.contains("name_shared_in_ror").sum()
        ),
        "city_disagree": int(ident["flags"].str.contains("city_disagree").sum()),
        "city_disagree_generic_or_family": int(
            (
                ident["flags"].str.contains("city_disagree")
                & (
                    ident["generic"]
                    | ident["try1_family_rule"].ne("")
                    | ident["try2_family_rule"].ne("")
                )
            ).sum()
        ),
        "flags": dict(Counter(f for x in res["flags"] for f in x.split("|") if f)),
    }


def cmd_resolve(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, protocol, _ = load_config("resolve", "resolve")
    p = ctx.paths()
    stages = [ctx.stage(r) for r in li.MERGE_PASSES]
    refuse_existing(
        [
            p["resolved"],
            p["entries"],
            p["pairs"],
            p["components"],
            p["abbreviations_resolve"],
            *stages,
            p["merge_pin_manifest"],
            p["resolve_manifest"],
        ],
        ctx,
        "resolve",
    )
    require_clean("resolving the final answers", ctx.scratch)
    fm = load_manifest(p["finalize_manifest"], "Run finalize")
    check_pins(ctx, cfg, protocol, "resolve", "resolve")
    _, units = prepared(ctx)
    check_outputs(fm, [p["final"]])
    final = pd.read_parquet(p["final"])
    dump, dump_record = load_checked_dump()
    index = li.build_index(dump)
    terms = li.term_words(cfg["second_pass"]["organization_terms"])
    units = units.assign(places=unit_places(cfg, units["unit_id"]))
    res = li.resolve(final, units, index, terms)
    pubs = publications(units["unit_id"])
    texts = dict(zip(units["unit_id"], units["text"], strict=True))
    entries = li.local_entries(res, texts, {u: len(v) for u, v in pubs.items()})
    try:
        pairs = li.merge_candidates(entries)  # stops on a group above li.MERGE_COMPONENT_CAP
    except li.GuardError as e:
        sys.exit(str(e))
    components = li.merge_components(pairs)
    for path, df in (
        (p["resolved"], res),
        (p["entries"], entries),
        (p["pairs"], pd.DataFrame(pairs, columns=li.PAIR_COLUMNS)),
        (p["components"], components),
    ):
        write_partial_parquet(path, df)
    write_partial_csv(p["abbreviations_resolve"], li.abbreviation_table())
    n_batches = {}
    for reading, stage in zip(li.MERGE_PASSES, stages, strict=True):
        bs = li.merge_batches(pairs, entries, reading, li.MERGE_SEEDS[reading])
        tmp = partial(stage)
        if tmp.exists():
            shutil.rmtree(tmp)
        (tmp / "batches").mkdir(parents=True)
        for b in bs:
            wl.write_json(tmp / "batches" / f"{b['batch_id']}.json", b)
        publish_dir(tmp, stage, ctx.scratch)
        n_batches[reading] = len(bs)
    written = [p["resolved"], p["entries"], p["pairs"], p["components"], p["abbreviations_resolve"]]
    publish(written, ctx.scratch)
    m = manifest_base("resolve", "resolve", ctx, cfg, protocol)
    m.update(
        inputs={**files_sha([p["final"], p["units"], OCCURRENCES, UNITS]), "dump": dump_record},
        outputs=files_sha(written),
        batches_sha256={r: batches_sha(s) for r, s in zip(li.MERGE_PASSES, stages, strict=True)},
        seeds={r: li.MERGE_SEEDS[r] for r in li.MERGE_PASSES},
        merge_batch_size=li.MERGE_BATCH_SIZE,
        merge_component_cap=li.MERGE_COMPONENT_CAP,
        counts={
            **resolve_counts(res),
            "local_key_flags": dict(
                Counter(f for x in entries["flags"] for f in str(x).split("|") if f)
            ),
            "local_keys_by_kind": entries["key_kind"].value_counts().to_dict(),
            "merge_candidate_pairs": int(sum(x["tests"] != "component" for x in pairs)),
            "merge_pairs_read": len(pairs),
            "pairs_by_tests": dict(Counter(x["tests"] for x in pairs)),
            "merge_components": len(components),
            "merge_component_sizes": {
                str(k): int(v) for k, v in components["size"].value_counts().sort_index().items()
            },
            "merge_batches": n_batches,
        },
    )
    write_partial_json(p["resolve_manifest"], m)
    publish([p["resolve_manifest"]], ctx.scratch)
    print(json.dumps(m["counts"], indent=2, default=str))


# --------------------------------------------------------------------------------------
# merge-apply, assemble
# --------------------------------------------------------------------------------------


def conflict_key_set(conflicts: pd.DataFrame) -> set[str]:
    """The keys of the components left unmerged (merge_conflicts.keys: JSON lists). The keys
    hold "|" ("name|CC", "name|CC|city"), so a "|"-joined list split on "|" flagged no key
    (RM9: merge_conflict was set on 0 of 1,545 keys in 133 conflict components)."""
    return {k for x in conflicts["keys"] for k in json.loads(x)}


def cmd_merge_apply(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, protocol, settings = load_config("merge", "merge-apply")
    p = ctx.paths()
    outs = [p["key_ids"], p["merges"], p["decisions"], p["conflicts"]]
    refuse_existing([*outs, p["merge_manifest"]], ctx, "merge-apply")
    require_clean("applying the merges", ctx.scratch)
    rm = load_manifest(p["resolve_manifest"], "Run resolve")
    check_outputs(rm, [p["resolved"], p["entries"], p["pairs"]])
    check_pins(ctx, cfg, protocol, "merge", "merge-apply")
    for r in li.MERGE_PASSES:
        check_batches(ctx, r, rm)
        if rm["counts"]["merge_batches"][r] and not li.reading_complete(ctx.stage(r)):
            sys.exit(f"Run {r} to completion first (status shows what is left).")
    readings = verified(
        ctx, protocol, settings, [r for r in li.MERGE_PASSES if rm["counts"]["merge_batches"][r]]
    )
    entries = pd.read_parquet(p["entries"])
    pairs = pd.read_parquet(p["pairs"]).to_dict("records")
    m1, m2 = (
        li.load_answers(ctx.stage(r), key="pair_id") if rm["counts"]["merge_batches"][r] else {}
        for r in li.MERGE_PASSES
    )
    n_units = dict(zip(entries["key"], entries["n_units"], strict=True))
    try:
        key_map, merges, decisions, conflicts = li.merge_groups(
            entries["key"], n_units, pairs, m1, m2
        )
    except li.GuardError as e:
        sys.exit(str(e))
    conflict_keys = conflict_key_set(conflicts)
    entry_flags = dict(zip(entries["key"], entries["flags"], strict=True))

    def key_flags(k: str) -> str:
        f = {x for x in str(entry_flags.get(k) or "").split("|") if x}
        if k in conflict_keys:
            f.add("merge_conflict")
        return "|".join(sorted(f))

    key_ids = (
        pd.DataFrame(
            {
                "key": list(key_map),
                "key_local_id": [li.local_id(k) for k in key_map],
                "local_id": list(key_map.values()),
                "flags": [key_flags(k) for k in key_map],
            }
        )
        .sort_values("key")
        .reset_index(drop=True)
    )
    for path, df in zip(outs, (key_ids, merges, decisions, conflicts), strict=True):
        write_partial_parquet(path, df)
    publish(outs, ctx.scratch)
    m = manifest_base("merge-apply", "merge", ctx, cfg, protocol)
    m.update(
        inputs={
            **files_sha([p["entries"], p["pairs"]]),
            **{f"{r}_labels_sha256": labels_sha(ctx.stage(r)) for r in li.MERGE_PASSES},
        },
        outputs=files_sha(outs),
        counts={
            "local_keys": len(key_ids),
            "local_ids": int(key_ids["local_id"].nunique()),
            "pairs": len(decisions),
            "pairs_merged": int(decisions["merged"].sum()) if len(decisions) else 0,
            "pairs_both_same": int(decisions["both_same"].sum()) if len(decisions) else 0,
            "pairs_one_reading_same": int(
                (decisions["merge1_same"] ^ decisions["merge2_same"]).sum()
            )
            if len(decisions)
            else 0,
            "member_keys_merged": len(merges),
            "conflict_components": len(conflicts),
            "conflict_keys": len(conflict_keys),
        },
        usage={r: li.usage_summary(ctx.stage(r)) for r in li.MERGE_PASSES},
        readings=readings,
    )
    write_partial_json(p["merge_manifest"], m)
    publish([p["merge_manifest"]], ctx.scratch)
    print(json.dumps(m["counts"], indent=2))


def cmd_assemble(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, protocol, _ = load_config("assemble", "assemble")
    p = ctx.paths()
    outs = [p["unit_institution"], p["registry"]]
    refuse_existing([*outs, p["assemble_manifest"]], ctx, "assemble")
    require_clean("assembling the institution table", ctx.scratch)
    load_manifest(p["merge_manifest"], "Run merge-apply")
    check_pins(ctx, cfg, protocol, "assemble", "assemble")
    prepared(ctx)
    rm = load_manifest(p["resolve_manifest"], "Run resolve")
    check_outputs(rm, [p["resolved"]])
    mm = load_manifest(p["merge_manifest"], "Run merge-apply")
    check_outputs(mm, [p["key_ids"]])
    first = read_first()
    resolved = pd.read_parquet(p["resolved"])
    key_ids = pd.read_parquet(p["key_ids"])
    dump, dump_record = load_checked_dump()
    unit_keys = pd.read_parquet(UNITS, columns=["unit_id", "unit_key"])
    pubs = publications(resolved["unit_id"])
    try:
        table, registry = li.assemble(
            first,
            resolved,
            dict(zip(key_ids["key"], key_ids["local_id"], strict=True)),
            dict(zip(unit_keys["unit_id"], unit_keys["unit_key"], strict=True)),
            dump,
            lambda us: len(set().union(*(pubs.get(u, set()) for u in us))),
            dict(zip(key_ids["key"], key_ids["flags"], strict=True)),
        )
    except li.GuardError as e:
        sys.exit(str(e))
    for path, df in zip(outs, (table, registry), strict=True):
        write_partial_parquet(path, df)
    publish(outs, ctx.scratch)
    m = manifest_base("assemble", "assemble", ctx, cfg, protocol)
    m.update(
        inputs={**files_sha([MATCHES, p["resolved"], p["key_ids"], UNITS]), "dump": dump_record},
        outputs=files_sha(outs),
        counts={
            "units": len(table),
            "by_route": table["route"].value_counts().to_dict(),
            "by_id_kind": table["id_kind"].value_counts().to_dict(),
            "local_institutions": len(registry),
            "local_institution_flags": dict(
                Counter(f for x in registry["flags"] for f in str(x).split("|") if f)
            ),
            "ror_institutions": int(
                table.loc[table["id_kind"].eq("ror"), "institution_id"].nunique()
            ),
        },
    )
    write_partial_json(p["assemble_manifest"], m)
    publish([p["assemble_manifest"]], ctx.scratch)
    print(json.dumps(m["counts"], indent=2))


# --------------------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------------------


def period_of(years: pd.Series, periods: pd.DataFrame, before: str) -> pd.Series:
    out = pd.Series(before, index=years.index, dtype=object)
    for _, r in periods.iterrows():
        out[years.between(int(r["start_year"]), int(r["end_year"]))] = str(r["period"])
    return out


def md_table(t: pd.DataFrame) -> str:
    cols = list(t.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for r in t.itertuples(index=False):
        lines.append("| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |")
    return "\n".join(lines)


def coverage(table: pd.DataFrame) -> pd.DataFrame:
    occ = pd.read_parquet(OCCURRENCES, columns=["pmid", "unit_id"]).drop_duplicates()
    kind = table.set_index("unit_id")["id_kind"]
    occ["ror"] = occ["unit_id"].map(kind).eq("ror")
    occ["any"] = occ["unit_id"].map(kind).isin(["ror", "local"])
    g = occ.groupby("pmid")
    rows = []
    for basis, col in (("ROR only", "ror"), ("ROR and local IDs", "any")):
        rows.append(
            {
                "basis": basis,
                "publications": g.ngroups,
                "at_least_one_unit_identified": round(float(g[col].any().mean()), 4),
                "all_units_identified": round(float(g[col].all().mean()), 4),
            }
        )
    return pd.DataFrame(rows)


def cmd_report(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, protocol, _ = load_config("report", "report")
    p = ctx.paths()
    rdir = ctx.records
    csvs = {
        n: rdir / f"report_{n}.csv"
        for n in (
            "by_route",
            "by_period",
            "by_country",
            "common_vs_rare",
            "lookup",
            "coverage",
            "settle",
            "merges",
        )
    }
    outs = [*csvs.values(), p["report_json"], p["report_md"]]
    refuse_existing([*outs, p["report_manifest"]], ctx, "report")
    require_clean("reporting the local resolution", ctx.scratch)
    am = load_manifest(p["assemble_manifest"], "Run assemble")
    check_pins(ctx, cfg, protocol, "report", "report")
    check_outputs(am, [p["unit_institution"], p["registry"]])
    check_outputs(
        load_manifest(p["resolve_manifest"], "Run resolve"), [p["resolved"], p["components"]]
    )
    check_outputs(load_manifest(p["finalize_manifest"], "Run finalize"), [p["final"]])
    check_outputs(load_manifest(p["merge_manifest"], "Run merge-apply"), [p["decisions"]])
    table = pd.read_parquet(p["unit_institution"])
    registry = pd.read_parquet(p["registry"])
    resolved = pd.read_parquet(p["resolved"])
    final = pd.read_parquet(p["final"])
    decisions = pd.read_parquet(p["decisions"])
    components = pd.read_parquet(p["components"])
    cross_route = li.cross_route_family(resolved, table)
    units = pd.read_parquet(UNITS, columns=["unit_id", "n_pubs", "first_year"])
    rc = yaml.safe_load(RULES_CONFIG.read_text(encoding="utf-8"))["report"]
    periods = pd.read_csv(ROOT / rc["periods_file"])
    df = table.merge(units, on="unit_id", how="left", validate="one_to_one")
    df["period"] = period_of(df["first_year"], periods, rc["before_first_period"])
    df["freq"] = np.where(df["n_pubs"] >= int(rc["common_min_pubs"]), "common", "rare")
    r1, r2 = (li.load_answers(ctx.stage(r)) for r in li.READ_PASSES)
    ident = resolved.loc[resolved["identifiable"]]
    tables = {
        "by_route": df.groupby("route")
        .agg(units=("unit_id", "size"), pubs=("n_pubs", "sum"))
        .reset_index(),
        "by_period": df.pivot_table(
            index="period", columns="route", values="unit_id", aggfunc="size", fill_value=0
        ).reset_index(),
        "by_country": df.loc[df["country_code"].ne("")]
        .pivot_table(
            index="country_code", columns="route", values="unit_id", aggfunc="size", fill_value=0
        )
        .assign(total=lambda t: t.sum(axis=1))
        .sort_values("total", ascending=False)
        .reset_index(),
        "common_vs_rare": df.pivot_table(
            index="freq", columns="route", values="unit_id", aggfunc="size", fill_value=0
        ).reset_index(),
        "lookup": ident.groupby(
            ["try1_status", "try1_family_rule", "try2_status", "try2_family_rule", "link_via"],
            dropna=False,
        )
        .size()
        .rename("units")
        .reset_index()
        .sort_values("units", ascending=False),
        "coverage": coverage(table),
        "settle": final.groupby(["source", "settle_matches"]).size().rename("units").reset_index(),
        "merges": decisions.groupby(["tests", "merge1_same", "merge2_same"])
        .size()
        .rename("pairs")
        .reset_index()
        if len(decisions)
        else pd.DataFrame(columns=["tests", "merge1_same", "merge2_same", "pairs"]),
    }
    family = Counter(r for c in ("try1_family_rule", "try2_family_rule") for r in ident[c] if r)
    summary = {
        "units": len(table),
        "by_route": table["route"].value_counts().to_dict(),
        "agreement_r1_r2_percent": li.agreement(r1, r2),
        "settle": final.loc[final["source"].eq("settle"), "settle_matches"]
        .value_counts()
        .to_dict(),
        "family_rule_decisions": dict(family),
        "link_via": ident.loc[ident["ror_id"].ne(""), "link_via"].value_counts().to_dict(),
        "found_by": ident.loc[ident["ror_id"].ne(""), "found_by"].value_counts().to_dict(),
        "link_flags": li.link_flag_counts(ident["flags"]),
        "local_institutions": len(registry),
        "local_institutions_2plus_units": int((registry["n_units"] >= 2).sum()),
        "merge_pairs": len(decisions),
        "merge_pairs_merged": int(decisions["merged"].sum()) if len(decisions) else 0,
        "merge_pairs_in_conflicts": int(decisions["group_conflict"].sum()) if len(decisions) else 0,
        "local_institution_flags": dict(
            Counter(f for x in registry["flags"] for f in str(x).split("|") if f)
        ),
        "lookup_flags": dict(
            Counter(
                f
                for x in ident["flags"]
                for f in x.split("|")
                if f.startswith(
                    (
                        "family_",
                        "prefix_",
                        "name_shared",
                        "generic_",
                        "city_",
                        "link_",
                        "shared_",
                        "known_",
                        "inactive_",
                        "key_is_",
                        "settled_",
                    )
                )
            )
        ),
        "merge_component_sizes": {
            str(k): int(v) for k, v in components["size"].value_counts().sort_index().items()
        },
        "limitations": settings_value(cfg["local_resolution"], "validation.limitations"),
        "family_no_link_without_city": li.family_no_link_without_city(resolved),
        "cross_route_family": {
            "records": len(cross_route),
            "first_round_units": int(cross_route["first_round_units"].sum()),
            "local_units": int(cross_route["local_units"].sum()),
            "by_record": cross_route.to_dict("records"),
        },
        "coverage": tables["coverage"].to_dict("records"),
        "usage": {r: li.usage_summary(ctx.stage(r)) for r in li.READINGS},
    }
    for n, path in csvs.items():
        write_partial_csv(path, tables[n])
    write_partial_json(p["report_json"], summary)
    md = [
        "# L3 local resolution: report",
        "",
        f"Written {datetime.now(UTC).isoformat(timespec='seconds')}. Units: {len(table):,}.",
        "",
    ]
    for n in ("by_route", "coverage", "settle", "common_vs_rare", "by_period"):
        md += [f"## {n.replace('_', ' ')}", "", md_table(tables[n]), ""]
    md += [
        "## agreement of r1 and r2 (percent agreement, no kappa)",
        "",
        "```",
        json.dumps(summary["agreement_r1_r2_percent"], indent=1),
        "```",
        "",
        "## lookup outcomes (identifiable units)",
        "",
        md_table(tables["lookup"].head(40)),
        "",
        "## family-rule decisions",
        "",
        "```",
        json.dumps(dict(family), indent=1),
        "```",
        "",
        "## how the offline ROR links were found, and their flags",
        "",
        "```",
        json.dumps({k: summary[k] for k in ("found_by", "link_flags")}, indent=1),
        "```",
        "",
        "## merges",
        "",
        md_table(tables["merges"]),
        "",
        "## known limits (validation.limitations)",
        "",
        *[f"- {' '.join(str(x).split())}" for x in summary["limitations"] or []],
        "",
        f"family_no_link units without a city (OD-8): {summary['family_no_link_without_city']}",
        "",
        "## records the local route passed over for a campus, held by first-round units (RB9)",
        "",
        md_table(cross_route),
        "",
        "## by country (top 30)",
        "",
        md_table(tables["by_country"].head(30)),
        "",
    ]
    partial(p["report_md"]).write_text("\n".join(md) + "\n", encoding="utf-8")
    publish(outs, ctx.scratch)
    m = manifest_base("report", "report", ctx, cfg, protocol)
    m.update(
        inputs=files_sha(
            [
                p["unit_institution"],
                p["registry"],
                p["resolved"],
                p["components"],
                p["final"],
                p["decisions"],
                UNITS,
                OCCURRENCES,
            ]
        ),
        outputs=files_sha(outs),
    )
    write_partial_json(p["report_manifest"], m)
    publish([p["report_manifest"]], ctx.scratch)
    print(json.dumps({k: summary[k] for k in summary if k != "usage"}, indent=2, default=str))


# --------------------------------------------------------------------------------------
# validate-draw
# --------------------------------------------------------------------------------------


def cmd_validate_draw(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, protocol, _ = load_config("validate", "validate-draw")
    p = ctx.paths()
    v = cfg["local_resolution"]["validation"]
    vdir = p["validation"]
    outs = {
        n: vdir / n
        for n in (
            "items_300.json",
            "items_300.csv",
            "items_human_50.json",
            "items_human_50.csv",
            "key.csv",
        )
    }
    refuse_existing([*outs.values(), p["validation_manifest"]], ctx, "validate-draw")
    require_clean("drawing the validation items", ctx.scratch)
    am = load_manifest(p["assemble_manifest"], "Run assemble")
    check_outputs(am, [p["unit_institution"]])
    check_pins(ctx, cfg, protocol, "validate", "validate-draw")
    table = pd.read_parquet(p["unit_institution"])
    pm, units = prepared(ctx)
    if (pm.get("inputs") or {}).get(rel(TEST_UNITS)) != sha(TEST_UNITS):
        sys.exit(f"{rel(TEST_UNITS)} differs from the list prepare checked. Stopping.")
    first = read_first()
    try:
        drawn, human = li.validation_draw(
            table,
            test_units(),
            v["strata"],
            int(v["seed"]),
            int(v["human_n"]),
            int(v["human_seed"]),
            v["human_split"],
        )
    except li.GuardError as e:
        sys.exit(str(e))
    # the masked texts: prepared ones for this route, the first round's masked here alike
    texts = dict(zip(units["unit_id"], units["text"], strict=True))
    pattern = rp.term_pattern(cfg["second_pass"]["organization_terms"])
    raw = pd.read_parquet(UNITS, columns=["unit_id", "unit_text"]).set_index("unit_id")
    for u in drawn["unit_id"]:
        if u not in texts:
            texts[u] = li.mask_text(raw.at[u, "unit_text"], pattern)[0]
    dump, dump_record = load_checked_dump()
    items = li.blind_items(drawn, texts, dump, first)
    hitems = li.blind_items(human, texts, dump, first).assign(item=list(human["human_item"]))
    key = drawn[["item", "unit_id", "route", "institution_id", "id_kind"]].merge(
        human[["item", "human_item"]], on="item", how="left"
    )
    vdir.mkdir(parents=True, exist_ok=True)
    blind = {"verdicts": v["verdicts"], "reader_model": v["reader_model"]}
    partial(outs["items_300.json"]).write_text(
        json.dumps({**blind, "items": items.to_dict("records")}, indent=1, ensure_ascii=False)
    )
    write_partial_csv(outs["items_300.csv"], items)
    partial(outs["items_human_50.json"]).write_text(
        json.dumps({**blind, "items": hitems.to_dict("records")}, indent=1, ensure_ascii=False)
    )
    write_partial_csv(outs["items_human_50.csv"], hitems)
    write_partial_csv(outs["key.csv"], key)
    publish(list(outs.values()), ctx.scratch)
    m = manifest_base("validate-draw", "validate", ctx, cfg, protocol)
    m.update(
        inputs={**files_sha([p["unit_institution"], TEST_UNITS, p["units"]]), "dump": dump_record},
        outputs=files_sha(outs.values()),
        draw={
            "strata": v["strata"],
            "seed": v["seed"],
            "human_n": v["human_n"],
            "human_seed": v["human_seed"],
            "human_split": v["human_split"],
            "excluded_test_units": N_TEST_UNITS,
        },
        counts={
            "items": len(items),
            "by_route": drawn["route"].value_counts().to_dict(),
            "human": len(human),
            "human_by_route": human["route"].value_counts().to_dict(),
        },
    )
    write_partial_json(p["validation_manifest"], m)
    publish([p["validation_manifest"]], ctx.scratch)
    print(json.dumps(m["counts"], indent=2))


# --------------------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--out", type=Path, default=None, help="scratch mode: write under DIR")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare", parents=[common])
    rn = sub.add_parser("run", parents=[common])
    rn.add_argument("--reading", required=True, choices=li.READINGS)
    rn.add_argument("--limit", type=int, default=None)
    rn.add_argument("--dry-run", action="store_true")
    rn.add_argument("--retry-failed", action="store_true")
    rn.add_argument("--workers", type=int, default=None)
    rn.add_argument("--skip-auth-check", action="store_true")
    rn.add_argument("--allow-model-calls", action="store_true", help="scratch mode: call the CLI")
    for name in (
        "status",
        "settle-prepare",
        "finalize",
        "resolve",
        "merge-apply",
        "assemble",
        "report",
        "validate-draw",
    ):
        sub.add_parser(name, parents=[common])
    args = ap.parse_args(argv)
    {
        "prepare": cmd_prepare,
        "run": cmd_run,
        "status": cmd_status,
        "settle-prepare": cmd_settle_prepare,
        "finalize": cmd_finalize,
        "resolve": cmd_resolve,
        "merge-apply": cmd_merge_apply,
        "assemble": cmd_assemble,
        "report": cmd_report,
        "validate-draw": cmd_validate_draw,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
