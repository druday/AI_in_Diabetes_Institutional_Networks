"""Plan steps L3, L8, L9: the checks. Opus 5.5 reads every check item; Uday checks 50 of each set.

Decided by Uday (27 Nov 2026, 11:25 CST; docs/revision/TASKS.md and config/
institutions_l3b_v2_1.yaml block checks): "Opus reads the 300 institution assignments, 200
country labels and 200 funder labels; Uday checks a random 50 of each" (a deviation from the
plan's hand checks). Settings: config/checks_v2_1.yaml (decided, and specified 28 Nov 2026 before
any check reading); rules: src/ai_diabetology/checks_v2_1.py. Uday's page is built by
scripts/revision/checks_page.py. The steps in order are in docs/revision/RUNBOOK_checks.md.

Subcommands (production paths: data/labels_v2/checks_v2_1/ and outputs_v2/checks_v2_1/):
    draw-countries   once. The country check draw (L8): simple random over all 61,610 units of
                     unit_country_final.parquet (n 200, seed 20261229; the human 50, seed
                     20261230); blind items (masked unit text and the label as shown) and a key
                     (item, unit ID, human item, status, country code) for scoring only.
    prepare --set S  once per set (institution, country, funder): the reader's items and batches.
                     institution: the 300 decided items (items_300.json, checked against the
                     validation manifest), each with up to 5 other units under the same
                     institution ID and up to 5 similar names of its country (the context key
                     records which; never shown). country: the 200 drawn items. funder: the 200
                     items of l9_funders.py (checked against its manifest) with their human order.
    run --set S      the Opus reading of one set: one headless `claude -p` call per batch on
                     Uday's subscription, with no tools at all (the L3 readings' call, run code,
                     archive, retries, infra waits, alignment check, model and web checks,
                     run.lock and Ctrl-C handling: local_institutions.run_reading). Resumable;
                     --retry-failed, --limit N, --workers N; --dry-run calls nothing and writes the
                     prompt, schema, first message and exact command.
    status           batches done, failed and pending per set; time and usage.
    collect --set S  once, when the set's reading is complete: every label file re-derived from
                     its archived raw output (local_institutions.verify_reading), then the set's
                     verdicts (verdicts/<set>.parquet) with a manifest.
    import --answers DIR --store FILE
                     once: Uday's page answers, from the files ArtifactData saves with out_dir
                     (DIR: <out_dir>/answers; FILE: <out_dir>/checks/rater_A.json). Stops unless
                     the stored items hash to the page's items file and the draws, every answer
                     was saved after the page was built, and every item has a verdict.
    score            once: per set Opus's verdicts with Wilson 95% intervals; L3 per stratum and
                     overall weighted by each route's share of units, false merges and false
                     splits apart, the 95% target (proposed); Opus against Uday on each 50
                     (agreement, Cohen's kappa with its bootstrap interval, the confusion table);
                     every estimate also with Uday's verdicts standing on his 50.

Every write-once subcommand stops unless everything under scripts/revision, config and src is
committed; it writes each output under a .partial name, makes it read-only and renames it, the
manifest last, and refuses to overwrite. `run` needs a commit, not a clean tree: the read pin
(the reader settings, the set's block and prompt, and the read-path code) must equal the one
prepare recorded, and the run records the uncommitted paths. Every step checks the pins of the
stages before it against their first manifests.

--out DIR (any subcommand) is the scratch mode for dry runs: every output goes under DIR, which
must lie outside the project's tree and be empty or made by this mode (it holds a marker file);
the clean-tree and write-once checks are skipped and nothing is made read-only. Inputs are the
real ones, read only. In the scratch mode `run` calls no model unless --allow-model-calls is
given (tests set a fake RUNNER); --skip-auth-check and KEEP_ANTHROPIC_API_KEY=1 are refused
outside the scratch mode with a fake runner (billing: subscription).

Usage:
    PY=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3
    $PY scripts/revision/checks_v2_1.py draw-countries
    $PY scripts/revision/checks_v2_1.py prepare --set institution   (then country, funder)
    $PY scripts/revision/checks_v2_1.py run --set institution --dry-run
    $PY scripts/revision/checks_v2_1.py run --set institution       (then country, funder)
    $PY scripts/revision/checks_v2_1.py collect --set institution   (then country, funder)
    $PY scripts/revision/checks_page.py
    $PY scripts/revision/checks_v2_1.py import --answers DIR/answers --store DIR/checks/rater_A.json
    $PY scripts/revision/checks_v2_1.py score
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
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

from ai_diabetology import checks_v2_1 as ck  # noqa: E402
from ai_diabetology import labeling_v2  # noqa: E402
from ai_diabetology import local_institutions as li  # noqa: E402
from ai_diabetology import ror_pass2 as rp  # noqa: E402
from ai_diabetology import websearch_l3 as wl  # noqa: E402

CONFIG = ROOT / "config/checks_v2_1.yaml"
L3B = ROOT / "config/institutions_l3b_v2_1.yaml"
RULES_CONFIG = ROOT / "config/institutions_v2_1.yaml"
PROTOCOL = ROOT / "config/protocol_v2_1.yaml"
UNITS = ROOT / "data/labels_v2/units.parquet"
VALIDATION = ROOT / "data/labels_v2/ror/local_v2_1/validation"
VALIDATION_MANIFEST = ROOT / "outputs_v2/l3_local/validation_manifest.json"
UNIT_INSTITUTION = ROOT / "data/labels_v2/ror/unit_institution_all.parquet"
REGISTRY = ROOT / "data/labels_v2/ror/local_registry_v2_1.parquet"
ASSEMBLE_MANIFEST = ROOT / "outputs_v2/l3_local/assemble_manifest.json"
COUNTRY_TABLE = ROOT / "data/labels_v2/countries_v2_1/unit_country_final.parquet"
L8_MANIFEST = ROOT / "outputs_v2/l8_countries/final/manifest.json"
FUNDER_ITEMS = ROOT / "outputs_v2/l9_funders/check_items.jsonl"
FUNDER_IDS = ROOT / "outputs_v2/l9_funders/check_ids.txt"
L9_MANIFEST = ROOT / "outputs_v2/l9_funders/manifest.json"
DATA = ROOT / "data/labels_v2/checks_v2_1"
RECORDS = ROOT / "outputs_v2/checks_v2_1"
CLEAN_PATHS = ("scripts/revision", "config", "src")
SCRATCH_MARKER = ".checks_v2_1_scratch"
PAGE_SOURCES = ROOT / "scripts/revision/checks_page"
RUNNER = None  # tests set a fake runner here; None runs the CLI (li.cli_runner)
PROMPT_ROOT = ROOT  # the prompts are PROMPT_ROOT / ck.PROMPT_FILES (tests point it elsewhere)


# --------------------------------------------------------------------------------------
# Helpers (as scripts/revision/l3c_local.py)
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


def commit_or_none() -> str | None:
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def rel(path: Path) -> str:
    path = Path(path).resolve()
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def require_clean(what: str, scratch: bool) -> None:
    """Stop unless every revision script, config file and pipeline module is committed and the
    settings file and the prompts are files git tracks (not in scratch)."""
    if scratch:
        return
    if git("status", "--porcelain", "--", *CLEAN_PATHS):
        sys.exit(f"Commit everything under {', '.join(CLEAN_PATHS)} before {what}.")
    for p in [CONFIG, *(ROOT / f for f in ck.PROMPT_FILES.values())]:
        if not git("ls-files", "--", rel(p)):
            sys.exit(f"{rel(p)} is not a file git tracks. Commit it before {what}.")


def partial(path: Path) -> Path:
    return path.with_name(path.name + ".partial")


def publish(paths: list[Path], scratch: bool) -> None:
    """Make each .partial file read-only (not in the scratch mode) and rename it into place, in
    the order given (the manifest, which marks the step done, goes last)."""
    for f in paths:
        if not scratch:
            partial(f).chmod(0o444)
    for f in paths:
        os.replace(partial(f), f)


def write_partial(path: Path, obj: Any) -> None:
    """Write obj under the .partial name: JSON for a dict or list, a table for a DataFrame
    (.parquet or .csv), text for a str."""
    path.parent.mkdir(parents=True, exist_ok=True)
    p = partial(path)
    if isinstance(obj, pd.DataFrame):
        obj.to_parquet(p, index=False) if path.suffix == ".parquet" else obj.to_csv(p, index=False)
    elif isinstance(obj, str):
        p.write_text(obj, encoding="utf-8")
    else:
        p.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=str) + "\n")


def versions() -> dict[str, str]:
    import pyarrow

    return {
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "pyarrow": pyarrow.__version__,
        "pyyaml": yaml.__version__,
    }


def latest_page(records: Path) -> Path:
    """The folder of the page's latest revision: page/r<N>/ with a record, else page/."""
    revs = [
        (int(d.name[1:]), d)
        for d in (records / "page").glob("r[0-9]*")
        if d.name[1:].isdigit() and (d / "page_record.json").exists()
    ]
    return max(revs)[1] if revs else records / "page"


class Ctx:
    """Where a subcommand writes. The scratch mode (--out) writes only under a folder outside the
    project's tree that is empty or holds this mode's marker."""

    def __init__(self, out: Path | None) -> None:
        self.scratch = out is not None
        if out is not None:
            out = Path(out).resolve()
            if out.is_relative_to(ROOT.resolve()):
                sys.exit(f"--out must lie outside the project's tree ({out}). Stopping.")
            if out.exists() and any(out.iterdir()) and not (out / SCRATCH_MARKER).exists():
                sys.exit(f"--out {out} is not empty and was not made by the scratch mode.")
            out.mkdir(parents=True, exist_ok=True)
            (out / SCRATCH_MARKER).write_text("scratch output of checks_v2_1.py\n")
        self.out = out
        self.data = out / "data" if out else DATA
        self.records = out / "records" if out else RECORDS

    def paths(self) -> dict[str, Path]:
        d, r = self.data, self.records
        return {
            "countries": d / "countries",
            "country_items": d / "countries/items_200.json",
            "country_human": d / "countries/items_human_50.json",
            "country_key": d / "countries/key.csv",
            "country_draw_manifest": r / "country_draw_manifest.json",
            "human": d / "human",
            "store": d / "human/rater_A_store.json",
            "page_key": d / "human/page_key.csv",
            "answers": d / "human/rater_A_answers.csv",
            "page": r / "page",
            # the latest revision of the page (checks_page.py --revision), else the first build
            "page_html": latest_page(r) / "checks_A.html",
            "page_record": latest_page(r) / "page_record.json",
            "import_manifest": r / "import_manifest.json",
            "score": r / "score",
        }

    def reader(self, s: str) -> Path:
        return self.data / "reader" / s

    def reader_paths(self, s: str) -> dict[str, Path]:
        d = self.reader(s)
        return {
            "items": d / "items.json",
            "key": d / ("context_key.csv" if s == "institution" else "key.csv"),
            "prepare_manifest": self.records / f"prepare_{s}_manifest.json",
            "verdicts": self.data / "verdicts" / f"{s}.parquet",
            "collect_manifest": self.records / f"collect_{s}_manifest.json",
        }


def refuse_existing(paths: Iterable[Path], ctx: Ctx, what: str) -> None:
    """Write once: stop if any output (or a .partial left by a stopped write) exists. In the
    scratch mode the old outputs are removed instead, only inside the scratch folder."""
    found = [q for p in paths for q in (p, partial(p)) if q.exists()]
    if not found:
        return
    if ctx.scratch:
        for q in found:
            if not q.resolve().is_relative_to(ctx.out):
                sys.exit(f"{q} lies outside the scratch folder. Stopping.")
            shutil.rmtree(q) if q.is_dir() else q.unlink()
        return
    sys.exit(
        f"{what} is written once: {', '.join(rel(p) for p in found)} exist. If a write stopped "
        "part way, no manifest refers to these files: remove them and run again."
    )


def load_manifest(path: Path, what: str) -> dict[str, Any]:
    if not path.exists():
        sys.exit(f"{what} first ({rel(path)} is missing).")
    return json.loads(path.read_text(encoding="utf-8"))


def check_file(path: Path, want: str | None, what: str) -> None:
    if want is None or not Path(path).is_file() or sha(path) != want:
        sys.exit(f"{rel(path)} differs from the one {what} recorded. Stopping.")


# --------------------------------------------------------------------------------------
# Settings and pins
# --------------------------------------------------------------------------------------


def load_config() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """(this step's settings, the L3b settings, the protocol, the checked settings)."""
    try:
        cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
        l3b = yaml.safe_load(L3B.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        sys.exit(f"A settings file is not valid YAML ({str(e).splitlines()[0]} ...). Stopping.")
    try:
        settings = ck.check_settings(cfg, l3b)
    except ck.GuardError as e:
        sys.exit(str(e))
    protocol = yaml.safe_load(PROTOCOL.read_text(encoding="utf-8"))
    return cfg, l3b, protocol, settings


def prompt_path(s: str) -> Path:
    return PROMPT_ROOT / ck.PROMPT_FILES[s]


# The script's run path every call of a reading goes through, pinned with the read stage (as
# l3c_local.py SCRIPT_CODE_ROOTS), with everything it reaches in the project: the sign-in and
# billing checks, the tree record, the CLI version, local_institutions.run_reading and its web
# and model checks (websearch_l3), ror.has_email and units_v2's patterns. cmd_run's dispatch
# around it is recorded, not pinned: each run_start log entry holds the commit, the uncommitted
# paths and the script's sha256. Review of the checks build (F4): a run went on after its
# sign-in check and web counter were edited.
# Only the run's call path, as l3c_local.py does: read_pin, check_pin and prepared reached
# local_institutions._PIN_CACHE, whose text differs from one process to the next, so a run in a
# new process stopped after prepare (final check of the build, 28 Nov 2026).
SCRIPT_CODE_ROOTS = (
    "call_reading",
    "sign_in_check",
    "cli_version",
    "tree_record",
)


def script_code_sha() -> str:
    return li.pin_of(li.code_items(SCRIPT_CODE_ROOTS, namespace=globals()))


def read_pin(cfg: dict[str, Any], protocol: dict[str, Any], s: str) -> dict[str, Any]:
    """The read pin of set s: the decision and reader blocks, the set's block, the labeling CLI
    rules, the set's prompt, the read-path code of the module and the script's run path
    (SCRIPT_CODE_ROOTS)."""
    extra = {
        "script:run_path": script_code_sha(),
        f"config:{s}": ck.sha256_text(json.dumps(cfg.get(s), sort_keys=True, default=str)),
        "config:labeling_cli": ck.sha256_text(
            json.dumps(
                {k: protocol["labeling"][k] for k in ("cli", "retry", "infra_retry")},
                sort_keys=True,
            )
        ),
        ck.PROMPT_FILES[s]: sha(prompt_path(s)),
    }
    return ck.stage_pin(cfg, "read", extra)


def draw_pin(cfg: dict[str, Any]) -> dict[str, Any]:
    return ck.stage_pin(cfg, "draw")


def page_pin(cfg: dict[str, Any]) -> dict[str, Any]:
    files = [*sorted(PAGE_SOURCES.glob("*")), ROOT / "scripts/revision/checks_page.py"]
    return ck.stage_pin(cfg, "page", {rel(f): sha(f) for f in files if f.is_file()})


def check_pin(then: dict[str, Any] | None, now: dict[str, Any], what: str) -> None:
    if then is None:
        sys.exit(f"{what}: no pin recorded. Stopping.")
    changed = sorted(k for k in set(then) | set(now) if then.get(k) != now.get(k))
    if changed:
        sys.exit(
            f"{what}: the settings, prompt or code it depends on changed since it was written "
            f"({', '.join(changed)}). Stopping."
        )


def manifest_base(step: str, ctx: Ctx, pins: dict[str, Any]) -> dict[str, Any]:
    here = Path(__file__).resolve()
    return {
        "step": step,
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "scratch": ctx.scratch,
        "commit": commit_or_none(),
        "config": rel(CONFIG),
        "config_sha256": sha(CONFIG),
        "config_text": CONFIG.read_text(encoding="utf-8"),
        "l3b_config_sha256": sha(L3B),
        "pins": pins,
        "record": {
            "script_sha256": sha(here),
            "module_sha256": sha(Path(ck.__file__)),
            "prompts_sha256": {f: sha(PROMPT_ROOT / f) for f in ck.PROMPT_FILES.values()},
        },
        "versions": versions(),
    }


def term_pattern(l3b: dict[str, Any]):
    return rp.term_pattern(l3b["second_pass"]["organization_terms"])


def dump_path() -> tuple[Path, str]:
    r = yaml.safe_load(RULES_CONFIG.read_text(encoding="utf-8"))["release"]
    return ROOT / r["dump_path"] / r["dump_file"], str(r["dump_md5"])


def load_checked_dump() -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    zpath, want = dump_path()
    got = md5(zpath)
    if got != want:
        sys.exit(f"The dump's md5 {got} is not the archived release's {want}. Stopping.")
    dump = wl.load_dump(zpath)
    return dump, {"path": rel(zpath), "md5": got, "records": len(dump)}


def masked_texts(unit_ids: Iterable[str], pattern) -> tuple[dict[str, str], int]:
    """The masked texts of the units (local_institutions.mask_text), and how many differ from
    the stored text."""
    want = set(unit_ids)
    raw = pd.read_parquet(UNITS, columns=["unit_id", "unit_text"])
    raw = raw.loc[raw["unit_id"].isin(want)]
    if set(raw["unit_id"]) != want:
        sys.exit("A unit of the check is not in units.parquet. Stopping.")
    out, changed = {}, 0
    for u, t in zip(raw["unit_id"], raw["unit_text"], strict=True):
        out[u] = ck.mask(t, pattern)
        changed += out[u] != li.visible_text(t)
    return out, changed


# --------------------------------------------------------------------------------------
# draw-countries
# --------------------------------------------------------------------------------------


def checked_country_table() -> pd.DataFrame:
    m = load_manifest(L8_MANIFEST, "Run l8_countries.py --stage final")
    check_file(COUNTRY_TABLE, (m.get("outputs_sha256") or {}).get(rel(COUNTRY_TABLE)), "L8 final")
    table = pd.read_parquet(COUNTRY_TABLE)
    if len(table) != ck.COUNTRY_UNITS:
        sys.exit(f"The country table holds {len(table)} units, not {ck.COUNTRY_UNITS}. Stopping.")
    return table


def cmd_draw_countries(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, l3b, _, settings = load_config()
    p = ctx.paths()
    outs = [p["country_items"], p["country_human"], p["country_key"]]
    refuse_existing([*outs, p["country_draw_manifest"]], ctx, "draw-countries")
    require_clean("the country draw", ctx.scratch)
    table = checked_country_table()
    c = settings["countries"]
    try:
        drawn, human = ck.country_draw(table, c["n"], c["seed"], c["human_n"], c["human_seed"])
        texts, changed = masked_texts(drawn["unit_id"], term_pattern(l3b))
        items = ck.country_items(drawn, texts)
    except ck.GuardError as e:
        sys.exit(str(e))
    by_item = {it["item"]: it for it in items}
    hitems = [
        {**by_item[i], "item": h} for i, h in zip(human["item"], human["human_item"], strict=True)
    ]
    key = drawn[["item", "unit_id", "status", "country_code"]].merge(
        human[["item", "human_item"]], on="item", how="left"
    )
    write_partial(p["country_items"], {"set": "country", "n": len(items), "items": items})
    write_partial(p["country_human"], {"set": "country", "n": len(hitems), "items": hitems})
    write_partial(p["country_key"], key)
    publish(outs, ctx.scratch)
    m = manifest_base("draw-countries", ctx, {"draw": draw_pin(cfg)})
    m.update(
        inputs={rel(COUNTRY_TABLE): sha(COUNTRY_TABLE), rel(L8_MANIFEST): sha(L8_MANIFEST)},
        outputs={rel(f): sha(f) for f in outs},
        draw={**c, "population": len(table), "method": cfg["country_draw"]["method"]},
        counts={
            "items": len(items),
            "human": len(hitems),
            "by_status": dict(Counter(drawn["status"])),
            "human_by_status": dict(Counter(human["status"])),
            "texts_changed_by_masking": changed,
        },
    )
    write_partial(p["country_draw_manifest"], m)
    publish([p["country_draw_manifest"]], ctx.scratch)
    print(json.dumps(m["counts"], indent=2))


# --------------------------------------------------------------------------------------
# prepare
# --------------------------------------------------------------------------------------


def institution_inputs(ctx: Ctx, l3b: dict[str, Any]):
    """The decided validation items and key, checked against the validation and assemble
    manifests, and the masked texts and name index of the context lists."""
    vm = load_manifest(VALIDATION_MANIFEST, "Run l3c_local.py validate-draw")
    files = {n: VALIDATION / n for n in ("items_300.json", "items_human_50.json", "key.csv")}
    for f in files.values():
        check_file(f, (vm.get("outputs") or {}).get(rel(f)), "validate-draw")
    am = load_manifest(ASSEMBLE_MANIFEST, "Run l3c_local.py assemble")
    for f in (UNIT_INSTITUTION, REGISTRY):
        check_file(f, (am.get("outputs") or {}).get(rel(f)), "assemble")
    blind = json.loads(files["items_300.json"].read_text(encoding="utf-8"))["items"]
    key = pd.read_csv(files["key.csv"], dtype=str, keep_default_na=False)
    return vm, files, blind, key


def human_order_institution(files: dict[str, Path], key: pd.DataFrame, blind: list) -> list[str]:
    """The v-items in the order of items_human_50.json (h01...), each checked to show the same
    fields as its item of the 300."""
    human = json.loads(files["items_human_50.json"].read_text(encoding="utf-8"))["items"]
    hk = key.loc[key["human_item"].ne(""), ["item", "human_item"]].set_index("human_item")
    by = {b["item"]: b for b in blind}
    order = []
    for h in human:
        v = str(hk.at[h["item"], "item"])
        if {k: x for k, x in by[v].items() if k != "item"} != {
            k: x for k, x in h.items() if k != "item"
        }:
            sys.exit(f"Human item {h['item']} does not show what item {v} shows. Stopping.")
        order.append(v)
    return order


def prepare_institution(ctx: Ctx, cfg, l3b) -> tuple[list, pd.DataFrame, dict, list[str]]:
    _, files, blind, key = institution_inputs(ctx, l3b)
    table = pd.read_parquet(UNIT_INSTITUTION)
    registry = pd.read_parquet(REGISTRY)
    dump, dump_record = load_checked_dump()
    pattern = term_pattern(l3b)
    generic = ck.generic_words(l3b["second_pass"]["organization_terms"])
    raw = pd.read_parquet(UNITS, columns=["unit_id", "unit_text"])
    raw_texts = dict(zip(raw["unit_id"], raw["unit_text"], strict=True))
    try:
        items, context, changed = ck.institution_items(
            blind, key, table, raw_texts, ck.NameIndex(dump, registry), pattern, generic
        )
    except ck.GuardError as e:
        sys.exit(str(e))
    order = human_order_institution(files, key, blind)
    info = {
        "inputs": {
            **{rel(f): sha(f) for f in files.values()},
            rel(VALIDATION_MANIFEST): sha(VALIDATION_MANIFEST),
            rel(UNIT_INSTITUTION): sha(UNIT_INSTITUTION),
            rel(REGISTRY): sha(REGISTRY),
            rel(UNITS): sha(UNITS),
            "dump": dump_record,
        },
        "counts": {
            "items": len(items),
            "items_text_changed_by_masking": changed,
            "items_with_other_units": sum(bool(it["others"]) for it in items),
            "other_units_listed": sum(len(it["others"]) for it in items),
            "items_with_similar_names": sum(bool(it["similar"]) for it in items),
            "similar_names_listed": sum(len(it["similar"]) for it in items),
            "similar_names_by_kind": dict(
                Counter(k for v in context["similar_kinds"] for k in json.loads(v))
            ),
            "similar_names_holding_no_unit": sum(
                int(x) == 0 for v in context["similar_units"] for x in json.loads(v)
            ),
        },
    }
    human = pd.DataFrame({"item": order, "human_item": [f"h{i:02d}" for i in range(1, 51)]})
    context = context.merge(human, on="item", how="left").fillna({"human_item": ""})
    return items, context, info, order


def prepare_country(ctx: Ctx, cfg) -> tuple[list, pd.DataFrame, dict, list[str]]:
    p = ctx.paths()
    dm = load_manifest(p["country_draw_manifest"], "Run draw-countries")
    check_pin(dm["pins"].get("draw"), draw_pin(cfg), "the country draw")
    for f in (p["country_items"], p["country_human"], p["country_key"]):
        check_file(f, dm["outputs"].get(rel(f)), "draw-countries")
    items = json.loads(p["country_items"].read_text(encoding="utf-8"))["items"]
    key = pd.read_csv(p["country_key"], dtype=str, keep_default_na=False)
    hk = key.loc[key["human_item"].ne("")].sort_values("human_item")
    order = hk["item"].tolist()
    info = {
        "inputs": {rel(f): sha(f) for f in (p["country_items"], p["country_key"])},
        "counts": {
            "items": len(items),
            "by_label": dict(
                Counter(
                    "a country" if ck.COUNTRY.match(it["label"]) else it["label"] for it in items
                )
            ),
        },
    }
    return items, key[["item", "human_item"]], info, order


def prepare_funder(ctx: Ctx, cfg, l3b, settings) -> tuple[list, pd.DataFrame, dict, list[str]]:
    m = load_manifest(L9_MANIFEST, "Run l9_funders.py")
    for f in (FUNDER_ITEMS, FUNDER_IDS):
        check_file(f, (m.get("outputs_sha256") or {}).get(rel(f)), "l9_funders.py")
    raw = [json.loads(x) for x in FUNDER_ITEMS.read_text(encoding="utf-8").splitlines() if x]
    ids = [int(x) for x in FUNDER_IDS.read_text(encoding="utf-8").split()]
    if [int(r["pmid"]) for r in raw] != ids:
        sys.exit("check_items.jsonl and check_ids.txt list different PMIDs. Stopping.")
    f = settings["funders"]
    order_pmids = ck.funder_human_order(ids, f["human_n"], f["human_seed"])
    if set(order_pmids) != {int(r["pmid"]) for r in raw if r["in_human_check"]}:
        sys.exit("The re-derived human 50 are not the ones l9_funders.py marked. Stopping.")
    try:
        items = ck.funder_items(raw, term_pattern(l3b))
    except ck.GuardError as e:
        sys.exit(str(e))
    item_of = {int(r["pmid"]): it["item"] for r, it in zip(raw, items, strict=True)}
    order = [item_of[p] for p in order_pmids]
    hmap = {v: f"h{i:02d}" for i, v in enumerate(order, start=1)}
    key = pd.DataFrame(
        {
            "item": [it["item"] for it in items],
            "pmid": [int(r["pmid"]) for r in raw],
            "human_item": [hmap.get(it["item"], "") for it in items],
        }
    )
    changed = sum(
        g != li.visible_text(e["text"])
        for r, it in zip(raw, items, strict=True)
        for g, e in zip(it["grants"], r["entries"], strict=True)
    )
    info = {
        "inputs": {
            rel(FUNDER_ITEMS): sha(FUNDER_ITEMS),
            rel(FUNDER_IDS): sha(FUNDER_IDS),
            rel(L9_MANIFEST): sha(L9_MANIFEST),
        },
        "counts": {
            "items": len(items),
            "grants": sum(len(it["grants"]) for it in items),
            "grants_changed_by_masking": int(changed),
            "by_category": dict(Counter(it["category"] for it in items)),
        },
    }
    return items, key, info, order


def check_blind(s: str, items: list[dict[str, Any]], batches: list[dict[str, Any]], ids) -> None:
    """Stop unless no reader input holds a route label, a local or institution ID, and no
    message's structure a word of the blinding list; the items hold only the shown fields."""
    allowed = {"item", *ck.SHOWN[s]}
    for it in items:
        if set(it) != allowed:
            sys.exit(f"A {s} item holds the fields {sorted(set(it) - allowed)}. Stopping.")
    prompt = ck.system_prompt(s, PROMPT_ROOT)
    problems = ck.blinding_problems(prompt, prompt, ids)
    for b in batches:
        msg = ck.render_message(s, b["items"])
        problems += ck.blinding_problems(msg, ck.message_structure(s, b["items"]), ids)
    if problems:
        sys.exit(f"The {s} reader input is not blind: {sorted(set(problems))[:5]}. Stopping.")


def cmd_prepare(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, l3b, protocol, settings = load_config()
    s = args.set
    rp_ = ctx.reader_paths(s)
    stage = ctx.reader(s)
    # the whole stage: in the scratch mode a new prepare also clears an earlier run's attempts
    # and labels, which would otherwise read as done batches
    refuse_existing([stage, rp_["prepare_manifest"]], ctx, f"prepare --set {s}")
    require_clean(f"prepare --set {s}", ctx.scratch)
    if s == "institution":
        items, key, info, order = prepare_institution(ctx, cfg, l3b)
        ids = set(pd.read_csv(VALIDATION / "key.csv", dtype=str)["institution_id"].dropna())
        ids |= {x for v in key["similar_ids"] for x in json.loads(v)}
    elif s == "country":
        items, key, info, order = prepare_country(ctx, cfg)
        ids = set()
    else:
        items, key, info, order = prepare_funder(ctx, cfg, l3b, settings)
        ids = set()
    try:
        batches = ck.reader_batches(s, items, settings["seeds"][s], settings["batch_size"])
    except ck.GuardError as e:
        sys.exit(str(e))
    check_blind(s, items, batches, ids)
    doc = {
        "set": s,
        "n": len(items),
        "items_sha256": ck.canonical_sha(items),
        "items": items,
        "human_order": order,
    }
    write_partial(rp_["items"], doc)
    write_partial(rp_["key"], key)
    tmp = stage / "batches.partial"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    for b in batches:
        (tmp / f"{b['batch_id']}.json").write_text(
            json.dumps(b, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
    publish([rp_["items"], rp_["key"]], ctx.scratch)
    if not ctx.scratch:
        for f in tmp.iterdir():
            f.chmod(0o444)
    os.replace(tmp, stage / "batches")
    pins = {"read": read_pin(cfg, protocol, s)}
    if s == "country":
        pins["draw"] = draw_pin(cfg)
    m = manifest_base(f"prepare --set {s}", ctx, pins)
    m.update(
        set=s,
        inputs=info["inputs"],
        outputs={rel(rp_["items"]): sha(rp_["items"]), rel(rp_["key"]): sha(rp_["key"])},
        items_sha256=doc["items_sha256"],
        human_order=order,
        batches_sha256={f.name: sha(f) for f in sorted((stage / "batches").glob("*.json"))},
        counts={
            **info["counts"],
            "batches": len(batches),
            "batch_sizes": sorted(len(b["items"]) for b in batches),
        },
    )
    write_partial(rp_["prepare_manifest"], m)
    publish([rp_["prepare_manifest"]], ctx.scratch)
    print(json.dumps(m["counts"], indent=2))


# --------------------------------------------------------------------------------------
# run, status
# --------------------------------------------------------------------------------------


def prepared(ctx: Ctx, cfg, protocol, s: str) -> dict[str, Any]:
    """The set's prepare manifest, its pins and batches checked as they are now."""
    m = load_manifest(ctx.reader_paths(s)["prepare_manifest"], f"Run prepare --set {s}")
    check_pin(m["pins"].get("read"), read_pin(cfg, protocol, s), f"the {s} reading")
    if s == "country":
        check_pin(m["pins"].get("draw"), draw_pin(cfg), "the country draw")
    got = {f.name: sha(f) for f in sorted((ctx.reader(s) / "batches").glob("*.json"))}
    if got != m["batches_sha256"]:
        sys.exit(f"The {s} batches differ from the ones prepare wrote. Stopping.")
    return m


def cli_version(binary: str) -> str:
    try:
        r = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=30)
        return (r.stdout or r.stderr).strip()
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return f"unavailable ({e})"


def sign_in_check(args: argparse.Namespace, cfg: dict, cli: dict, fake_runner: bool) -> dict:
    """As l3c_local.py: the calls run on the Claude subscription, so a sign-in that would bill an
    API key or a cloud provider is refused. The escape hatches (KEEP_ANTHROPIC_API_KEY=1,
    --skip-auth-check) work only with a fake runner in the scratch mode."""
    if cfg["reader"].get("billing") != "subscription":
        sys.exit("reader.billing is not 'subscription'. Stopping.")
    if os.environ.get("KEEP_ANTHROPIC_API_KEY") == "1":
        if not fake_runner:
            sys.exit(
                "KEEP_ANTHROPIC_API_KEY=1 would bill the API key; the checks run on the "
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


def tree_record(ctx: Ctx) -> dict[str, Any]:
    r = subprocess.run(
        ["git", "status", "--porcelain", "--", *CLEAN_PATHS],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if not ctx.scratch and r.returncode != 0:
        sys.exit("git status failed. Run this inside the project's tree.")
    commit = commit_or_none()
    if not ctx.scratch and not commit:
        sys.exit("No commit: commit the checks code before a reading.")
    return {
        "commit": commit,
        "uncommitted": [x for x in r.stdout.splitlines() if x] if r.returncode == 0 else None,
        "script_sha256": sha(Path(__file__)),
        "module_sha256": sha(Path(ck.__file__)),
    }


def dry_run(spec: ck.CheckSpec) -> None:
    out = spec.stage_dir / "dry_run"
    out.mkdir(parents=True, exist_ok=True)
    schema = spec.command[spec.command.index("--json-schema") + 1]
    files = {
        "prompt": out / "system_prompt.md",
        "schema": out / "schema.json",
        "message": out / "first_message.txt",
        "command": out / "command.json",
        "line": out / "command.sh",
    }
    files["prompt"].write_text(spec.system_prompt, encoding="utf-8")
    files["schema"].write_text(schema, encoding="utf-8")
    files["command"].write_text(json.dumps(spec.command, indent=1, ensure_ascii=False))
    status = labeling_v2.stage_status(spec.stage_dir)
    pending = [b for b, st in status.items() if st == "pending"]
    if pending:
        batch = json.loads((spec.stage_dir / "batches" / f"{pending[0]}.json").read_text())
        files["message"].write_text(spec.render(batch["items"]), encoding="utf-8")
        print(f"First pending batch {pending[0]}: {len(batch['items'])} items.")
    else:
        files["message"].write_text("", encoding="utf-8")
    parts = []
    for c in spec.command:
        if c == spec.system_prompt:
            parts.append(f'"$(cat {shlex.quote(str(files["prompt"]))})"')
        elif c == schema:
            parts.append(f'"$(cat {shlex.quote(str(files["schema"]))})"')
        else:
            parts.append(shlex.quote(c))
    unset = " ".join(f"-u {v}" for v in ("CLAUDECODE", *labeling_v2.NON_SUBSCRIPTION_ENV))
    cwd = spec.stage_dir / "_empty_cwd"
    files["line"].write_text(
        f"cd {shlex.quote(str(cwd))} && env {unset} "
        + " ".join(parts)
        + f" < {shlex.quote(str(files['message']))}\n",
        encoding="utf-8",
    )
    shown = [
        "<system prompt>" if c == spec.system_prompt else "<json schema>" if c == schema else c
        for c in spec.command
    ]
    print("Command:", " ".join(shlex.quote(c) for c in shown))
    print("Exact line:", rel(files["line"]))
    print("Status:", dict(Counter(status.values())))


def call_reading(
    args: argparse.Namespace,
    ctx: Ctx,
    cfg: dict[str, Any],
    protocol: dict[str, Any],
    settings: dict[str, Any],
    spec: ck.CheckSpec,
    runner: Any,
) -> dict[str, Any]:
    """What every call of a reading goes through (pinned with the read pin: SCRIPT_CODE_ROOTS):
    the scratch mode's refusal to call a model, the tree record, the sign-in and billing checks
    (their escape hatches only with a fake runner in the scratch mode), the run_start log entry
    and local_institutions.run_reading, with the real CLI runner unless `runner` (a fake) is
    given."""
    fake = runner is not None
    if ctx.scratch and not fake and not args.allow_model_calls:
        sys.exit(
            "The scratch mode calls no model: use --dry-run, or --allow-model-calls to call the "
            "CLI on the real texts (ask Uday first)."
        )
    cli = protocol["labeling"]["cli"]
    record = tree_record(ctx)
    if record["uncommitted"]:
        print(
            f"Note: {len(record['uncommitted'])} uncommitted path(s); the read pin holds, so "
            "the run goes on (recorded in its run_start log entry)."
        )
    auth = sign_in_check(args, cfg, cli, fake_runner=fake and ctx.scratch)
    version = "fake runner" if fake else cli_version(os.environ.get("CLAUDE_BIN") or cli["binary"])
    workers = args.workers or settings["concurrency"]
    li.append_jsonl(
        spec.stage_dir / "log.jsonl",
        {
            "event": "run_start",
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "cli_version": version,
            "tools": [],
            "billing": cfg["reader"].get("billing"),
            "auth": auth,
            "workers": workers,
            **record,
            "fake_runner": fake,
        },
    )
    print("Claude Code CLI:", version)
    try:
        return li.run_reading(
            spec,
            li.run_settings(protocol, workers),
            runner=runner if fake else li.cli_runner,
            retry_failed=args.retry_failed,
            limit=args.limit,
            read_only=not ctx.scratch,
        )
    except ck.GuardError as e:
        sys.exit(str(e))


def cmd_run(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, _, protocol, settings = load_config()
    s = args.set
    prepared(ctx, cfg, protocol, s)
    try:
        spec = ck.check_spec(s, ctx.reader(s), protocol["labeling"]["cli"], PROMPT_ROOT)
    except ck.GuardError as e:
        sys.exit(str(e))
    if args.dry_run:
        dry_run(spec)
        return
    summary = call_reading(args, ctx, cfg, protocol, settings, spec, RUNNER)
    print(json.dumps(summary, indent=2))
    print(json.dumps(li.usage_summary(spec.stage_dir), indent=2))
    if summary.get("interrupted"):
        again = [
            "scripts/revision/checks_v2_1.py",
            "run",
            "--set",
            s,
            *(["--out", str(args.out)] if args.out else []),
        ]
        print(
            "Interrupted (Ctrl-C). run.lock is released; every unfinished batch stays pending and "
            f"an interrupted call counts as no attempt. To resume:\n    $PY {shlex.join(again)}",
            file=sys.stderr,
        )
        raise SystemExit(130)
    if summary.get("paused"):
        sys.exit("Paused (usage limit, repeated errors or failed batches). Run again to resume.")


def cmd_status(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    out: dict[str, Any] = {}
    for s in ck.SETS:
        d = ctx.reader(s)
        if (d / "batches").exists():
            st = labeling_v2.stage_status(d)
            out[s] = {
                "batches": {
                    k: sum(v == k for v in st.values()) for k in ("done", "failed", "pending")
                },
                "usage": li.usage_summary(d),
                "collected": ctx.reader_paths(s)["collect_manifest"].exists(),
            }
    print(json.dumps(out, indent=2, default=str))


# --------------------------------------------------------------------------------------
# collect
# --------------------------------------------------------------------------------------


def cmd_collect(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, _, protocol, _ = load_config()
    s = args.set
    rp_ = ctx.reader_paths(s)
    refuse_existing([rp_["verdicts"], rp_["collect_manifest"]], ctx, f"collect --set {s}")
    require_clean(f"collect --set {s}", ctx.scratch)
    pm = prepared(ctx, cfg, protocol, s)
    stage = ctx.reader(s)
    if not li.reading_complete(stage):
        sys.exit(f"The {s} reading is not complete (status). Run it to the end first.")
    spec = ck.check_spec(s, stage, protocol["labeling"]["cli"], PROMPT_ROOT)
    try:
        verified = li.verify_reading(spec)
        answers = li.load_answers(stage)
    except ck.GuardError as e:
        sys.exit(str(e))
    items = json.loads(rp_["items"].read_text(encoding="utf-8"))["items"]
    if set(answers) != {it["item"] for it in items}:
        sys.exit(f"The {s} answers do not cover the items once each. Stopping.")
    table = ck.verdict_table(s, answers)
    write_partial(rp_["verdicts"], table)
    publish([rp_["verdicts"]], ctx.scratch)
    m = manifest_base(f"collect --set {s}", ctx, pm["pins"])
    m.update(
        set=s,
        prepare_manifest_sha256=sha(rp_["prepare_manifest"]),
        reading={**verified, **li.reading_record(stage)},
        usage=li.usage_summary(stage),
        outputs={rel(rp_["verdicts"]): sha(rp_["verdicts"])},
        counts={"items": len(table), "labels_verified": verified["labels_verified"]},
        verdict_counts=dict(Counter(table["verdict"])),
    )
    write_partial(rp_["collect_manifest"], m)
    publish([rp_["collect_manifest"]], ctx.scratch)
    # counts only: Uday may still be rating, so no verdict leaves this step on screen
    print(json.dumps(m["counts"], indent=2))


# --------------------------------------------------------------------------------------
# import
# --------------------------------------------------------------------------------------


def checked_page(ctx: Ctx, cfg, protocol) -> tuple[dict[str, Any], dict[str, Any]]:
    """The page record and the items file, checked: the page's files hash to the record, the
    page pin and every set's read pin hold, and the items file is the record's."""
    p = ctx.paths()
    rec = load_manifest(p["page_record"], "Build the page (checks_page.py)")
    check_pin(rec["pins"].get("page"), page_pin(cfg), "the page")
    for s in ck.SETS:
        pm = prepared(ctx, cfg, protocol, s)
        if rec["prepare_manifests_sha256"].get(s) != sha(ctx.reader_paths(s)["prepare_manifest"]):
            sys.exit(f"The page was not built from the {s} items prepared. Stopping.")
        if rec["items_sha256_by_set"].get(s) != pm["items_sha256"]:
            sys.exit(f"The page's {s} items are not the prepared ones. Stopping.")
    for name in ("page_html", "store", "page_key"):
        check_file(p[name], rec["files_sha256"].get(rel(p[name])), "the page build")
    doc = json.loads(p["store"].read_text(encoding="utf-8"))
    if (
        doc["items_sha256"] != ck.canonical_sha(doc["items"])
        or doc["items_sha256"] != rec["items_sha256"]
    ):
        sys.exit("The page's items file does not hash to its record. Stopping.")
    return rec, doc


def read_answers(folder: Path, items: list[dict[str, Any]], built: str) -> pd.DataFrame:
    """Uday's answers through ck.read_page_answers, unchanged. While the merge and duplicate
    checks are not reported (ck.MERGE_SPLIT_REPORTED; Uday, 28 Nov 2026, about 10:15 CST: "First
    question only"), his merge and split answers are left out first: a copy of each answer
    without them is read against the items with their two lists emptied, so the assignment
    verdict alone is required. The page and its pins are unchanged."""
    if ck.MERGE_SPLIT_REPORTED:
        return ck.read_page_answers(folder, items, built)
    drop = ("merge", "merge_items", "split", "split_items")
    with tempfile.TemporaryDirectory() as tmp:
        for f in sorted(folder.glob("*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            for k in drop:
                d.pop(k, None)
            (Path(tmp) / f.name).write_text(json.dumps(d), encoding="utf-8")
        bare = [
            {**it, "others": [], "similar": []} if it["set"] == "institution" else it
            for it in items
        ]
        return ck.read_page_answers(Path(tmp), bare, built)


def cmd_import(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, _, protocol, _ = load_config()
    p = ctx.paths()
    if p["score"].exists():
        sys.exit("The checks have been scored; Uday's answers are not imported again. Stopping.")
    refuse_existing([p["answers"], p["import_manifest"]], ctx, "import")
    require_clean("the import", ctx.scratch)
    rec, doc = checked_page(ctx, cfg, protocol)
    try:
        ck.check_store(json.loads(Path(args.store).read_text(encoding="utf-8")), doc)
        built = rec.get("first_built_at", rec["built_at"])  # answers on any revision count
        answers = read_answers(Path(args.answers), doc["items"], built)
    except ck.GuardError as e:
        sys.exit(str(e))
    write_partial(p["answers"], answers)
    publish([p["answers"]], ctx.scratch)
    ats = sorted(a for a in answers["at"] if a)
    m = manifest_base("import", ctx, {"page": rec["pins"]["page"]})
    m.update(
        page_record_sha256=sha(p["page_record"]),
        store_file_sha256=sha(Path(args.store)),
        items_sha256=doc["items_sha256"],
        outputs={rel(p["answers"]): sha(p["answers"])},
        counts={
            "items": len(answers),
            "by_set": {
                s: dict(Counter(answers.loc[answers["set"].eq(s), "verdict"])) for s in ck.SETS
            },
            "with_note": int(answers["note"].ne("").sum()),
            "earliest_last_save": ats[0] if ats else "",
            "last_save": ats[-1] if ats else "",
        },
    )
    write_partial(p["import_manifest"], m)
    publish([p["import_manifest"]], ctx.scratch)
    print(json.dumps({k: m["counts"][k] for k in ("items", "with_note")}, indent=2))


# --------------------------------------------------------------------------------------
# score
# --------------------------------------------------------------------------------------


def route_weights() -> tuple[dict[str, int], dict[str, int]]:
    """Units per validated route, and the routes outside the draw (named apart)."""
    t = pd.read_parquet(UNIT_INSTITUTION, columns=["route"])
    counts = t["route"].value_counts().to_dict()
    inside = {s: int(counts.get(s, 0)) for s in ck.STRATA}
    outside = {r: int(n) for r, n in counts.items() if r not in ck.STRATA}
    return inside, outside


def context_of(ctx: Ctx) -> dict[str, dict[str, Any]]:
    """The context key by item: the assigned ID's kind, each listed similar ID's kind and units
    (never shown; for the split pairs only)."""
    c = pd.read_csv(ctx.reader_paths("institution")["key"], dtype=str, keep_default_na=False)
    return {
        r["item"]: {
            "id_kind": r["id_kind"],
            "similar_kinds": json.loads(r["similar_kinds"]),
            "similar_units": json.loads(r["similar_units"]),
        }
        for r in c.to_dict("records")
    }


def l3_limits(items: list[dict[str, Any]], route: dict[str, str]) -> dict[str, Any]:
    """The limits of the L3 check by route (scoring.limits): how often a route shows what
    partly reveals the kind of ID. Counts only, no unit text."""

    def city_in_text(it: dict[str, Any]) -> bool:
        city = li.normalize(it["city"])
        return bool(city) and f" {city} " in f" {li.normalize(it['text'])} "

    tests = {
        "types_none": lambda it: not str(it["types"] or "").strip("|"),
        "no_parent": lambda it: not str(it["parent_names"] or "").strip("|"),
        "no_other_units": lambda it: not it["others"],
        "no_similar_names": lambda it: not it["similar"],
        "city_in_text": city_in_text,
    }
    out: dict[str, Any] = {}
    for name, test in tests.items():
        out[name] = {
            s: int(sum(1 for it in items if route[it["item"]] == s and test(it))) for s in ck.STRATA
        }
    out["items"] = {s: int(sum(1 for it in items if route[it["item"]] == s)) for s in ck.STRATA}
    return out


def score_institution(
    opus: pd.DataFrame,
    human: pd.DataFrame,
    page_key: pd.DataFrame,
    ctx: Ctx,
    items: list[dict[str, Any]],
) -> tuple[dict[str, Any], pd.DataFrame]:
    key = pd.read_csv(VALIDATION / "key.csv", dtype=str, keep_default_na=False)
    route = dict(zip(key["item"], key["route"], strict=True))
    inside, outside = route_weights()
    context = context_of(ctx)
    by_item = {it["item"]: it for it in items}
    o = opus.set_index("item")
    hmap = page_key.loc[page_key["set"].eq("institution")].set_index("page_item")["item"]
    h = human.loc[human["set"].eq("institution")].set_index("item")
    hv = {hmap[i]: h.at[i, "verdict"] for i in h.index}
    # Uday's merge and split answers are used only while they are reported (MERGE_SPLIT_REPORTED)
    lists = ck.MERGE_SPLIT_REPORTED
    hm = {hmap[i]: h.at[i, "merge_verdict"] for i in h.index} if lists else {}
    hs = {hmap[i]: h.at[i, "split_verdict"] for i in h.index} if lists else {}
    hsi = {hmap[i]: h.at[i, "split_items"] for i in h.index} if lists else {}
    ov, om, os_, osi = (
        dict(o[c]) for c in ("verdict", "merge_verdict", "split_verdict", "split_items")
    )
    res: dict[str, Any] = {
        "route_units": inside,
        "routes_outside_the_draw": outside,
        "opus": ck.institution_estimates(ov, om, os_, route, inside, osi, context),
        "with_uday": ck.institution_estimates(
            ck.with_human(ov, hv),
            ck.with_human(om, hm),
            ck.with_human(os_, hs),
            route,
            inside,
            ck.with_human(osi, hsi),
            context,
        ),
    }
    on50 = list(hv)
    res["agreement"] = {
        "verdict": ck.agreement(
            [ov[i] for i in on50], [hv[i] for i in on50], ck.VERDICTS["institution"]
        ),
    }
    if lists:
        # the merge and split verdicts only where a list is shown (ck.list_agreement)
        res["agreement"]["merge_verdict"] = ck.list_agreement(
            om, hm, {i: bool(by_item[i]["others"]) for i in on50}, ck.MERGE_VERDICTS
        )
        res["agreement"]["split_verdict"] = ck.list_agreement(
            os_, hs, {i: bool(by_item[i]["similar"]) for i in on50}, ck.SPLIT_VERDICTS
        )
    res["gate"] = {
        "opus": ck.gate_l3(res["opus"]["overall_weighted"]),
        "with_uday": ck.gate_l3(res["with_uday"]["overall_weighted"]),
    }
    # the target reads the with-Uday figure, unsure counted as not correct (scoring.gates)
    res["gate_target"] = "with_uday"
    res["limits_of_the_l3_check"] = l3_limits(items, route)
    cases = pd.DataFrame(
        {
            "item": list(ov),
            "stratum": [route[i] for i in ov],
            "opus_verdict": list(ov.values()),
            "opus_merge": [om[i] for i in ov],
            "opus_split": [os_[i] for i in ov],
            "opus_split_items": [osi[i] for i in ov],
            "uday_verdict": [hv.get(i, "") for i in ov],
            "uday_merge": [hm.get(i, "") for i in ov],
            "uday_split": [hs.get(i, "") for i in ov],
            "uday_split_items": [hsi.get(i, "") for i in ov],
        }
    )
    return res, cases


def score_simple(
    s: str,
    opus: pd.DataFrame,
    human: pd.DataFrame,
    page_key: pd.DataFrame,
    items: list[dict[str, Any]],
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Countries and funders: Opus's verdicts and with Uday's, the agreement on his 50."""
    label = {it["item"]: it.get("label", it.get("category", "")) for it in items}
    norm = (lambda i, v: ck.country_verdict(v, label[i])) if s == "country" else (lambda i, v: v)
    ov = {i: norm(i, v) for i, v in zip(opus["item"], opus["verdict"], strict=True)}
    hmap = page_key.loc[page_key["set"].eq(s)].set_index("page_item")["item"]
    h = human.loc[human["set"].eq(s)]
    hv = {hmap[i]: norm(hmap[i], v) for i, v in zip(h["item"], h["verdict"], strict=True)}
    comb = ck.with_human(ov, hv)
    group = (
        (lambda i: "a country" if ck.COUNTRY.match(label[i]) else "no single country")
        if (s == "country")
        else (lambda i: label[i])
    )
    groups = sorted({group(i) for i in ov})
    res = {
        "opus": ck.correct_shares(list(ov.values())),
        "with_uday": ck.correct_shares(list(comb.values())),
        "opus_by_label": {
            g: ck.correct_shares([ov[i] for i in ov if group(i) == g]) for g in groups
        },
        "agreement": ck.agreement([ov[i] for i in hv], [hv[i] for i in hv], ck.VERDICTS[s]),
        "gate": "no accuracy target is decided; reported as it is",
    }
    cases = pd.DataFrame(
        {
            "item": list(ov),
            "label_group": [group(i) for i in ov],
            "opus_verdict": list(ov.values()),
            "uday_verdict": [hv.get(i, "") for i in ov],
        }
    )
    return res, cases


def pct(x: dict[str, Any]) -> str:
    if not x.get("n"):
        return "no items"
    lo, hi = x["ci95"]
    return f"{100 * x['share']:.1f}% (95% CI {100 * lo:.1f} to {100 * hi:.1f})"


def ci(x: dict[str, Any], key: str) -> str:
    lo_hi = x.get(f"{key}_ci95")
    return f" (95% CI {lo_hi[0]:.2f} to {lo_hi[1]:.2f})" if lo_hi else ""


def agreement_lines(a: dict[str, Any], what: str) -> list[str]:
    """Agreement, kappa and AC1, the items either side called other than the reference, the
    plain note when kappa is uninformative, and the confusion table (rows Opus, columns Uday)."""
    if not a.get("n"):
        return [f"- {what}: no items."]
    nr = a["not_reference"]
    agree = pct({"share": a["agreement"], "n": a["n"], "ci95": a["agreement_ci95"]})
    lines = [
        f"- {what}: {a['agree']}/{a['n']} agree, {agree}; kappa {a['kappa']:.2f}"
        f"{ci(a, 'kappa')}; Gwet's AC1 {a['ac1']:.2f}{ci(a, 'ac1')}. Called other than "
        f"{nr['reference']}: {nr['either']} items by either side (Opus {nr['opus']}, Uday "
        f"{nr['uday']}).",
    ]
    if a.get("kappa_uninformative"):
        d = a["dominant"]
        lines.append(
            f"  - Kappa says little here: {d['verdict']} makes up {100 * d['share']:.0f}% of the "
            "verdicts, so read the counts and AC1."
        )
    cats = list(a["confusion"])
    lines += [
        "",
        "  | Opus \\ Uday | " + " | ".join(cats) + " |",
        "  |---|" + "---|" * len(cats),
        *(f"  | {x} | " + " | ".join(str(a["confusion"][x][y]) for y in cats) + " |" for x in cats),
        "",
    ]
    return lines


def report_md(res: dict[str, Any]) -> str:
    i, c, f = res["institution"], res["country"], res["funder"]
    lines = [
        "# Checks of L3 institutions, L8 countries and L9 funders",
        "",
        f"Scored {res['scored_at']}. Opus 5.5 read every item; Uday checked 50 of each set. "
        "Where they differ, Uday's verdict stands for that item; each estimate is given "
        "both ways.",
        "",
        "## L3 institutions (300 items, 100 per route)",
        "",
    ]
    for who in ("opus", "with_uday"):
        e = i[who]
        lines.append(
            f"- {'Opus alone' if who == 'opus' else 'With Uday' + chr(39) + 's verdicts'}: "
            f"weighted overall {pct(e['overall_weighted'])}; "
            + "; ".join(
                f"{s} {e['by_stratum'][s]['correct']['k']}/{e['by_stratum'][s]['correct']['n']}"
                for s in ck.STRATA
            )
        )
        lines.append(f"  - {i['gate'][who]['plainly']}")
        if not ck.MERGE_SPLIT_REPORTED:
            continue
        fm = e["false_merges"]["local_keys"]
        lines.append(
            f"  - False merges (local keys): {fm['k']} of {fm['n']} local-route items with other "
            f"units listed, {pct(fm)}; {fm['per_item']['k']} of {fm['per_item']['n']} "
            f"local-route items in all, {pct(fm['per_item'])}; with the {fm['unsure']} unsure "
            f"counted as merges, {pct(fm['unsure_as_merge'])}."
        )
        fs = e["false_splits"]["by_route"]
        lines.append(
            "  - False splits by route: "
            + "; ".join(
                f"{s} {fs[s]['k']}/{fs[s]['n']} (with unsure "
                f"{fs[s]['unsure_as_duplicate']['k']}/{fs[s]['n']})"
                for s in ck.STRATA
            )
            + "."
        )
        pk = e["false_splits"].get("by_pair_kind") or {}
        if pk:
            lines.append(
                "  - False splits by the kind of pair (items with a duplicate in the data, over "
                "items listing a name of that kind): "
                + "; ".join(
                    f"{k} {v['k']}/{v['n']}"
                    + (
                        f" (and {v['other_id_holds_no_unit']} whose other ID holds no unit)"
                        if v["other_id_holds_no_unit"]
                        else ""
                    )
                    for k, v in pk.items()
                )
                + "."
            )
    lines += ["", "### Opus against Uday on his 50", ""]
    if "agreement_blind" in i:
        lines += [
            "Uday reviewed the items where he and Opus differed after seeing Opus's verdicts and "
            f"changed {len(i['revised_after_review'])} "
            f"({', '.join(i['revised_after_review'])}). The blind agreement is the primary one; "
            "the estimates with Uday's verdicts use the reviewed ones.",
            "",
        ]
        lines += agreement_lines(i["agreement_blind"], "Assignment verdicts, blind")
        lines.append(
            f"- With Uday's blind verdicts, weighted overall: {pct(i['with_uday_blind'])}."
        )
        lines += agreement_lines(i["agreement"]["verdict"], "Assignment verdicts, after review")
    else:
        lines += agreement_lines(i["agreement"]["verdict"], "Assignment verdicts")
    for key, what in (("merge_verdict", "Merge verdicts"), ("split_verdict", "Split verdicts")):
        if key not in i["agreement"]:
            continue
        a = i["agreement"][key]
        lines += agreement_lines(
            a, f"{what} (items with a list; {a['items_with_nothing_listed']} with none left out)"
        )
    lim = i["limits_of_the_l3_check"]
    names = {
        "types_none": 'show "types: (none)"',
        "no_parent": "show no parent",
        "no_other_units": "list no other unit",
        "no_similar_names": "list no similar name",
        "city_in_text": "hold the assigned city in their text",
    }
    lines += [
        "",
        "### Limits of the L3 check",
        "",
        "The items show only the decided fields and the two lists, yet these partly reveal the "
        "kind of ID. Items that, by route ("
        + ", ".join(f"{lim['items'][s]} {s}" for s in ck.STRATA)
        + " items):",
        "",
        *(f"- {names[k]}: " + ", ".join(f"{s} {lim[k][s]}" for s in ck.STRATA) for k in names),
        "",
    ]
    for name, r in (("L8 countries (200 units)", c), ("L9 funders (200 publications)", f)):
        lines += [
            f"## {name}",
            "",
            f"- Opus alone: {pct(r['opus']['correct'])} correct.",
            f"- With Uday's verdicts: {pct(r['with_uday']['correct'])} correct.",
            f"- Target: {r['gate']}.",
            "",
            "### Opus against Uday on his 50",
            "",
            *agreement_lines(r["agreement"], "Verdicts"),
        ]
    return "\n".join(lines) + "\n"


def cmd_score(args: argparse.Namespace) -> None:
    ctx = Ctx(args.out)
    cfg, _, protocol, _ = load_config()
    p = ctx.paths()
    out = p["score"]
    refuse_existing([out], ctx, "score")
    require_clean("scoring", ctx.scratch)
    rec, doc = checked_page(ctx, cfg, protocol)
    im = load_manifest(p["import_manifest"], "Run import")
    check_file(p["answers"], im["outputs"].get(rel(p["answers"])), "import")
    if im["page_record_sha256"] != sha(p["page_record"]):
        sys.exit("The answers were not imported against this page. Stopping.")
    human = pd.read_csv(p["answers"], dtype=str, keep_default_na=False)
    page_key = pd.read_csv(p["page_key"], dtype=str, keep_default_na=False)
    vm = load_manifest(VALIDATION_MANIFEST, "Run l3c_local.py validate-draw")
    check_file(
        VALIDATION / "key.csv", vm["outputs"].get(rel(VALIDATION / "key.csv")), "validate-draw"
    )
    am = load_manifest(ASSEMBLE_MANIFEST, "Run l3c_local.py assemble")
    check_file(UNIT_INSTITUTION, am["outputs"].get(rel(UNIT_INSTITUTION)), "assemble")
    opus, collected = {}, {}
    for s in ck.SETS:
        rp_ = ctx.reader_paths(s)
        cm = load_manifest(rp_["collect_manifest"], f"Run collect --set {s}")
        check_file(rp_["verdicts"], cm["outputs"].get(rel(rp_["verdicts"])), f"collect {s}")
        if cm["prepare_manifest_sha256"] != sha(rp_["prepare_manifest"]):
            sys.exit(f"The {s} verdicts were not collected from these batches. Stopping.")
        opus[s] = pd.read_parquet(rp_["verdicts"])
        collected[s] = sha(rp_["collect_manifest"])
    items = {s: json.loads(ctx.reader_paths(s)["items"].read_text())["items"] for s in ck.SETS}
    res: dict[str, Any] = {"scored_at": datetime.now(UTC).isoformat(timespec="seconds")}
    res["institution"], ic = score_institution(
        opus["institution"], human, page_key, ctx, items["institution"]
    )
    blind_sha = None
    if args.blind_answers:
        # the blind answers: the primary agreement; the imported (reviewed) ones: the estimates
        folder = Path(args.blind_answers)
        try:
            blind = read_answers(folder, doc["items"], rec.get("first_built_at", rec["built_at"]))
        except ck.GuardError as e:
            sys.exit(str(e))
        bres, _ = score_institution(opus["institution"], blind, page_key, ctx, items["institution"])
        res["institution"]["agreement_blind"] = bres["agreement"]["verdict"]
        res["institution"]["with_uday_blind"] = bres["with_uday"]["overall_weighted"]
        changed = sorted(
            set(zip(blind["item"], blind["verdict"], strict=True))
            ^ set(zip(human["item"], human["verdict"], strict=True))
        )
        res["institution"]["revised_after_review"] = sorted({i for i, _ in changed})
        blind_sha = {
            rel(f) if f.is_relative_to(ROOT) else f.name: sha(f)
            for f in sorted(folder.glob("*.json"))
        }
    res["country"], cc = score_simple("country", opus["country"], human, page_key, items["country"])
    res["funder"], fc = score_simple("funder", opus["funder"], human, page_key, items["funder"])
    res["rules"] = {k: cfg["scoring"][k] for k in cfg["scoring"]} | {"use": cfg["human"]["use"]}
    res["bootstrap"] = {"resamples": ck.BOOT_RESAMPLES, "seed": ck.BOOT_SEED}
    target = res["institution"]["gate"][res["institution"]["gate_target"]]
    res["failed_gates"] = [] if target["met"] else [target["plainly"]]
    res["inputs"] = {
        "collect_manifests_sha256": collected,
        "import_manifest_sha256": sha(p["import_manifest"]),
        "page_record_sha256": sha(p["page_record"]),
        "validation_key_sha256": sha(VALIDATION / "key.csv"),
        "unit_institution_sha256": sha(UNIT_INSTITUTION),
        **({"blind_answers_sha256": blind_sha} if blind_sha else {}),
    }
    pins = {"score": ck.stage_pin(cfg, "score"), "page": rec["pins"]["page"]}
    meta = manifest_base("score", ctx, pins)
    tmp = out.with_name(out.name + ".partial")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    ic.to_csv(tmp / "institution_items.csv", index=False)
    cc.to_csv(tmp / "country_items.csv", index=False)
    fc.to_csv(tmp / "funder_items.csv", index=False)
    (tmp / "report.md").write_text(report_md(res), encoding="utf-8")
    (tmp / "results.json").write_text(
        json.dumps({**res, "manifest": meta}, indent=2, default=str) + "\n"
    )
    if not ctx.scratch:
        for f in tmp.iterdir():
            f.chmod(0o444)
        for f in (p["answers"], p["import_manifest"]):
            f.chmod(0o444)
    os.replace(tmp, out)
    for g in res["failed_gates"]:
        print("GATE MISSED:", g)
    print((out / "report.md").read_text())


# --------------------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--out", type=Path, default=None, help="scratch mode: write under DIR")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("draw-countries", parents=[common])
    for name in ("prepare", "collect"):
        sp = sub.add_parser(name, parents=[common])
        sp.add_argument("--set", required=True, choices=ck.SETS)
    rn = sub.add_parser("run", parents=[common])
    rn.add_argument("--set", required=True, choices=ck.SETS)
    rn.add_argument("--limit", type=int, default=None)
    rn.add_argument("--dry-run", action="store_true")
    rn.add_argument("--retry-failed", action="store_true")
    rn.add_argument("--workers", type=int, default=None)
    rn.add_argument("--skip-auth-check", action="store_true")
    rn.add_argument("--allow-model-calls", action="store_true", help="scratch mode: call the CLI")
    sub.add_parser("status", parents=[common])
    im = sub.add_parser("import", parents=[common])
    im.add_argument("--answers", type=Path, required=True)
    im.add_argument("--store", type=Path, required=True)
    sc = sub.add_parser("score", parents=[common])
    sc.add_argument(
        "--blind-answers",
        default=None,
        help="Uday's answers as saved before he saw any AI verdict (a folder of A-<item>.json), "
        "when the imported ones were revised after review: their agreement with Opus is reported "
        "as the primary agreement, beside the one after review",
    )
    args = ap.parse_args(argv)
    {
        "draw-countries": cmd_draw_countries,
        "prepare": cmd_prepare,
        "run": cmd_run,
        "status": cmd_status,
        "collect": cmd_collect,
        "import": cmd_import,
        "score": cmd_score,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
