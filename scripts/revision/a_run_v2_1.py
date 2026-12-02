"""The domain-only re-analysis on the codebook v2.1 labels (plan A1, A2, A5, A6, A8, A11).

Follows config/analysis_v2_1.yaml, committed before any v2.1 result existed. The computations are
in src/ai_diabetology/analysis_v2_1.py (tested in tests/test_analysis_v2_1.py); this script reads
the inputs, runs the guards, and writes every output once.

Guards, before anything is computed:
- everything under scripts/revision, config and src is committed (require_clean, as in
  l7_draw_final.py);
- the analysis protocol has status committed_before_results;
- the labeling run has finished: no unit unlabeled or awaiting adjudication, no UNCLASSIFIED code;
- the run's manifest hashes (protocol file, both rendered prompts, unit table) equal the frozen
  protocol's lock, the protocol file and the unit table on disk equal the lock, and the label
  table has one row per prepared unit;
- the L1 cohort manifest (outputs_v2/l1_cohort/manifest.json) is complete, records the preprint
  hand check as applied, and its sha256 of cohort.parquet (outputs) and of unit_occurrences.parquet
  (inputs) equal the files on disk; every occurrence PMID is in the cohort and the cohort's n_units
  equals the recomputed size (in the module);
- --stage interim never reads the audit overrides. --stage audited needs the overrides
  (unit_id, code; adjudicated units only) and the interim run's MANIFEST.json, and refuses unless
  the analysis protocol, every input other than the overrides and every module hash equal the
  interim run's, so audited and interim differ by the overrides alone;
- the main A6 fit converged.

Writes, once: outputs_v2/analysis_v2_1/<stage>/ with the subfolders domain_composition,
a1_a2_counts, a5_span, a6_size, a5_mixing and a11_sensitivity, and MANIFEST.json (sha256 of every
input and output, the protocol, the commit, the seeds, and the library versions). Files and
folders are made read-only, and each completed stage is appended to outputs_v2/analysis_v2_1/
runs.log; a stage the log records is never written again, even if its folder is gone. Prints
counts only; no unit text is read.

Usage:
    python scripts/revision/a_run_v2_1.py                 # interim (before the human audit)
    python scripts/revision/a_run_v2_1.py --stage audited
    python scripts/revision/a_run_v2_1.py --stage institutions --label provisional
    python scripts/revision/a_run_v2_1.py --stage institutions --label provisional \
        --out DIR [--n-samples N] [--workers W]           # scratch: tests and dry runs

Stage institutions (build spec docs/revision/ANALYSIS_NETWORK_SPEC.md, section 8; protocol block
institution_level, accepted by Uday on 28 Nov 2026), labels provisional, validated and frozen:

- Everything in one run (plan A12): the domain steps as the audited stage ran them, whose outputs
  must equal the audited stage's files byte for byte (the units-only A6 under
  a6_size_units_only/); the two D8 references (the unit level with the institution map); A6 with
  the institutions term (a6_size/); s05 and s08; every network step of network_v2_1 (A2, A3, A4,
  A7, A13 and the sensitivities s01, s02, s03, s06, s07 and with_meeting_abstracts); A9, the A10
  non-network parts and the missingness tables of geofund_v2_1; the A10 network parts
  (network_by_stratum); the A5 block reference (main, s03, s06) and the hub test (group C, with V08
  and v1 General Clinical Medicine as checks); the a11 network material-change rule.
- Before anything is computed: everything the audited stage checks (labeling run, lock, L1
  manifest, overrides, and the audited manifest the run log records, with the same inputs); the
  block reads accepted; the L3, L8 and L9 tables equal their manifests and the dump's md5 the L3
  manifest's; one row per unit, every ROR ID and top parent in the dump, every local ID in the
  registry, the funding PMIDs the cohort's; the five submitted graphs equal their rebuild. validated
  needs outputs_v2/checks_v2_1/score/results.json (its L3 gate result and the rule for a missed gate
  are recorded); frozen needs the L10 release record, with every input's sha256 equal to it.
- Writes once outputs_v2/analysis_v2_1/institutions_<label>/ (a2_structure/windows.csv first,
  before any subsample is drawn, with every family's m: network_v2_1's windows, then the funding
  strata's, column stratum), MANIFEST.json (sha256 of every input and output, the protocol
  block's sha256 and each item's status, the commit, seeds, library versions, run times per step
  and the label's meaning), read-only, logged in runs.log; a later label also writes
  comparison_with_<previous label>.csv (and _inputs.csv).
- One process pool per phase (8 workers by default); every task seeds its own stream, so the
  outputs do not depend on the number of workers.
- --out DIR is the scratch mode: DIR outside the project, no clean-tree check, --n-samples may cut
  the institution-level samples and bootstraps (never the domain steps'), nothing read-only.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import subprocess
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import analysis_v2_1 as an  # noqa: E402
from ai_diabetology import geofund_v2_1 as gf  # noqa: E402
from ai_diabetology import mixing_v2_1 as mx  # noqa: E402
from ai_diabetology import network_v2_1 as nw  # noqa: E402
from ai_diabetology.analysis_v2_1 import (  # noqa: E402
    GuardError,
    check_manifest,
    label_codes,
    run_all,
    settings_from_protocol,
)

ANALYSIS = ROOT / "config/analysis_v2_1.yaml"
STAGES = ("interim", "audited")
L1_MANIFEST = "outputs_v2/l1_cohort/manifest.json"
RUN_LOG = "runs.log"
from ai_diabetology.cohort_v2 import HAND_CHECK_APPLIED  # noqa: E402  (one shared status)

MODULES = (
    "src/ai_diabetology/analysis_v2_1.py",
    "src/ai_diabetology/config.py",
    "src/ai_diabetology/labeling_v2.py",
    "src/ai_diabetology/cohort_v2.py",
)


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()


def input_paths(root: Path, cfg: dict) -> dict[str, Path]:
    """Every input, from the analysis protocol and the labeling protocol it names."""
    labels = root / cfg["labels"]["run"]
    protocol = root / cfg["labels"]["protocol"]
    proto = yaml.safe_load(protocol.read_text())
    return {
        "labels": labels,
        "run_manifest": labels.parent / "manifest.json",
        "protocol": protocol,
        "lock": protocol.with_name(protocol.stem + ".lock.json"),
        "units": root / proto["units"]["table"],
        "occurrences": root / proto["units"]["occurrences"],
        "cohort": root / cfg["cohort"]["table"],
        "l1_manifest": root / L1_MANIFEST,
        "overrides": root / cfg["labels"]["human_audit"]["overrides"],
    }


def check_l1_manifest(
    root: Path, paths: dict[str, Path], hand_check: str, cohort_rules: dict | None = None
) -> list[str]:
    """Problems with the cohort and occurrence files against the L1 cohort manifest (empty when
    none): the build must be complete, the preprint hand check applied (when the protocol requires
    it), both files the ones the build wrote (cohort) and read (occurrences), and the cohort built
    under the cohort rules now in the analysis protocol."""
    if not paths["l1_manifest"].exists():
        return [f"{L1_MANIFEST} does not exist: the cohort has not been built"]
    l1 = json.loads(paths["l1_manifest"].read_text())
    problems = []
    if not (l1.get("complete") is True or l1.get("status") == "complete"):
        problems.append("the L1 cohort manifest is not marked complete")
    screen = (l1.get("preprint_duplicate_screen") or {}).get("status")
    if hand_check == "required" and screen != HAND_CHECK_APPLIED:
        problems.append(f"the L1 preprint screen is {screen!r}, not {HAND_CHECK_APPLIED!r}")
    if cohort_rules is not None and l1.get("rules") != cohort_rules:
        problems.append("the cohort was built under other cohort rules than the protocol's")
    for key, section in (("cohort", "outputs_sha256"), ("occurrences", "inputs_sha256")):
        rel = str(paths[key].relative_to(root))
        recorded = (l1.get(section) or {}).get(rel)
        if recorded is None:
            problems.append(f"the L1 manifest's {section} has no entry for {rel}")
        elif recorded != sha(paths[key]):
            problems.append(f"{rel}: the file on disk differs from the L1 manifest's {section}")
    return problems


def guarded_codes(paths: dict[str, Path], stage: str) -> tuple[pd.Series, dict[str, Any]]:
    """The final codes after every guard; the guard record for the manifest."""
    labels = pd.read_parquet(paths["labels"], columns=["unit_id", "final_code", "status"])
    manifest = json.loads(paths["run_manifest"].read_text())
    lock = json.loads(paths["lock"].read_text())
    problems = check_manifest(
        manifest,
        lock,
        paths["protocol"].name,
        units_sha256=sha(paths["units"]),
        n_labels=len(labels),
    )
    if lock.get("hashes", {}).get(paths["protocol"].name) != sha(paths["protocol"]):
        problems.append(f"{paths['protocol'].name}: the file on disk differs from the lock")
    if problems:
        raise GuardError("The labeling run is not the locked one: " + "; ".join(problems))
    overrides = None
    if stage == "audited":
        if not paths["overrides"].exists():
            raise GuardError(f"--stage audited needs {paths['overrides']}; the audit is not in.")
        overrides = pd.read_parquet(paths["overrides"], columns=["unit_id", "code"])
    codes = label_codes(labels, overrides)
    record = {
        "run": manifest.get("run"),
        "units_labeled": len(labels),
        "status_counts": labels["status"].value_counts().sort_index().to_dict(),
        "overrides_applied": 0 if overrides is None else len(overrides),
        "checks_passed": [
            "run finished (no unlabeled, awaiting_adjudication or UNCLASSIFIED)",
            "manifest hashes equal the lock (protocol, labeler and adjudicator prompts)",
            "unit table: run manifest, lock and file on disk agree",
            "protocol file on disk equals the lock",
            "one label row per prepared unit",
        ],
    }
    return codes, record


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if hasattr(obj, "item"):
        return _json_safe(obj.item())
    return obj


def write_outputs(out: dict[str, Any], target: Path) -> dict[str, str]:
    """Write each output under target; returns their sha256 by relative path."""
    hashes = {}
    for rel, obj in sorted(out.items()):
        path = target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if rel.endswith(".csv"):
            obj.to_csv(path, index=False)
        elif rel.endswith(".json"):
            path.write_text(json.dumps(_json_safe(obj), indent=2) + "\n")
        else:
            raise ValueError(f"Unknown output type: {rel}")
        hashes[rel] = sha(path)
    return hashes


def modules_sha256() -> dict[str, str]:
    """sha256 of the code that computes the results (this script and the modules it uses)."""
    me = Path(__file__).resolve()
    out = {m: sha(ROOT / m) for m in MODULES if (ROOT / m).exists()}
    out[str(me.relative_to(ROOT))] = sha(me)
    return out


def read_log(log: Path) -> list[dict[str, Any]]:
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text().splitlines() if line.strip()]


def append_log(log: Path, entry: dict[str, Any]) -> None:
    """Append one line to the run log (opened for appending only, never rewritten)."""
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")


def check_against_interim(
    interim_dir: Path,
    protocol_sha: str,
    inputs: dict[str, str],
    overrides_key: str,
    modules: dict[str, str],
) -> None:
    """--stage audited: refuse unless the interim run exists and its analysis protocol, every
    input other than the overrides, and every module hash equal this run's."""
    path = interim_dir / "MANIFEST.json"
    if not path.exists():
        raise GuardError(f"--stage audited needs the interim run ({path} does not exist).")
    interim = json.loads(path.read_text())
    problems = []
    if (interim.get("analysis_protocol") or {}).get("sha256") != protocol_sha:
        problems.append("the analysis protocol differs from the interim run's")
    theirs = {k: v for k, v in (interim.get("inputs_sha256") or {}).items() if k != overrides_key}
    mine = {k: v for k, v in inputs.items() if k != overrides_key}
    for k in sorted(set(theirs) | set(mine)):
        if theirs.get(k) != mine.get(k):
            problems.append(f"input {k} differs from the interim run's")
    if dict(interim.get("modules_sha256") or {}) != modules:
        problems.append("the code (module hashes) differs from the interim run's")
    if problems:
        raise GuardError(
            "The audited run must differ from the interim run by the overrides alone: "
            + "; ".join(problems)
            + ". Log a deviation and decide with the first author before re-running."
        )


def make_read_only(folder: Path) -> None:
    """Files 0444, then folders 0555, deepest first, the stage folder last."""
    for p in folder.rglob("*"):
        if p.is_file():
            p.chmod(0o444)
    dirs = sorted((p for p in folder.rglob("*") if p.is_dir()), key=lambda d: -len(d.parts))
    for d in [*dirs, folder]:
        d.chmod(0o555)


def manifest_text(settings: Any) -> dict[str, Any]:
    """The manifest's description of the methods, derived from the protocol's settings."""
    return {
        "seeds": {
            "bootstrap": settings.seed,
            "permutation": (
                f"not run (protocol domain_mixing.permutation.status: "
                f"{settings.permutation_status}; seed {settings.permutation_seed} reserved)"
            ),
        },
        "rules": {
            "institutions_term_in_a6": settings.institutions_term,
            "large_record_basis": settings.large_record_basis,
            "retracted": settings.retracted_rule,
            "retraction_notices": settings.retraction_notice_rule,
            "doi_duplicates": settings.doi_duplicate_rule,
            "preprint_hand_check": settings.hand_check,
            "growth": settings.growth_method,
            "structural_zero_stratum": settings.structural_zero_stratum,
            "proportions": "wilson_95 (clipped to [0, 1]) with a percentile bootstrap 95% beside",
            "material_change": settings.material_rule
            + (
                "; a sign change counts only when a 95% CI excludes 0"
                if settings.sign_change_needs_ci
                else ""
            ),
            "mixing_tables": list(settings.mixing_tables),
        },
    }


def run(
    root: Path,
    analysis: Path,
    stage: str,
    check_clean: bool = True,
    settings_override: dict[str, Any] | None = None,
) -> Path:
    """Run the analysis for one stage and write it once; returns the output folder."""
    if stage not in STAGES:
        raise GuardError(f"Unknown stage {stage!r}; use one of {STAGES}.")
    draw = load("l7_draw_final")
    if check_clean:
        draw.require_clean("the analysis")
    cfg = yaml.safe_load(analysis.read_text())
    if cfg.get("status") != "committed_before_results":
        raise GuardError("The analysis protocol is not marked committed_before_results.")
    settings = settings_from_protocol(cfg)
    if settings_override:
        settings = replace(settings, **settings_override)
    out_dir = root / cfg["outputs"]["dir"]
    final = out_dir / stage
    partial = final.with_name(final.name + ".partial")
    if final.exists() or partial.exists():
        raise GuardError(f"{final} (or its .partial) exists: each stage is written once.")
    log = out_dir / RUN_LOG
    if any(e.get("stage") == stage for e in read_log(log)):
        raise GuardError(
            f"{log} records an earlier {stage} run whose folder is gone: "
            "each stage is written once."
        )
    paths = input_paths(root, cfg)
    used = [k for k in paths if k != "overrides" or stage == "audited"]
    if stage == "audited" and not paths["overrides"].exists():
        raise GuardError(f"--stage audited needs {paths['overrides']}; the audit is not in.")
    missing = [str(paths[k].relative_to(root)) for k in used if not paths[k].exists()]
    if missing:
        raise GuardError(f"Inputs missing: {missing}.")
    inputs = {str(paths[k].relative_to(root)): sha(paths[k]) for k in used}
    protocol_sha = sha(analysis)
    modules = modules_sha256() | {
        f"scripts/revision/{k}.py": v for k, v in draw.module_hashes(["l7_draw_final"]).items()
    }
    if stage == "audited":
        overrides_key = str(paths["overrides"].relative_to(root))
        check_against_interim(out_dir / "interim", protocol_sha, inputs, overrides_key, modules)
    problems = check_l1_manifest(root, paths, settings.hand_check, cfg["cohort"])
    if problems:
        raise GuardError("The cohort is not the one L1 built and froze: " + "; ".join(problems))
    codes, guard = guarded_codes(paths, stage)
    cohort = pd.read_parquet(paths["cohort"])
    occurrences = pd.read_parquet(paths["occurrences"], columns=["pmid", "unit_id"])
    out, summary = run_all(cohort, occurrences, codes, settings)
    if not out["a6_size/trend.json"]["main_fit_converged"]:
        raise GuardError("The main A6 fit did not converge; nothing is written.")
    partial.mkdir(parents=True)
    outputs = write_outputs(out, partial)
    me = Path(__file__).resolve()
    text = manifest_text(settings)
    manifest = {
        "stage": stage,
        "label": (
            "interim: before the human audit (D4); proposed protocol items as written"
            if stage == "interim"
            else "audited: human audit overrides applied; otherwise identical to interim"
        ),
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "script": str(me.relative_to(ROOT)),
        "commit": git("rev-parse", "HEAD"),
        "uncommitted_under_checked_paths": bool(
            git("status", "--porcelain", "--", *draw.CLEAN_PATHS)
        ),
        "analysis_protocol": {
            "path": str(analysis.relative_to(root)),
            "sha256": protocol_sha,
            "status": cfg.get("status"),
        },
        "inputs_sha256": inputs,
        "guards": guard
        | {
            "l1_cohort": "complete; preprint hand check applied; cohort and occurrences match",
            "interim_match": (
                "protocol, inputs other than overrides, and modules equal the interim run's"
                if stage == "audited"
                else None
            ),
        },
        "seeds": text["seeds"],
        "n_boot": settings.n_boot,
        "rules": text["rules"],
        "settings": _json_safe(settings.__dict__),
        "deferred": {
            "institutions_term_in_a6": settings.institutions_term,
            "within_between_institutions": cfg["domain_mixing"].get("within_between_institutions"),
            "permutation_and_hub_test": (
                f"permutation {settings.permutation_status}; hub test "
                f"{cfg['domain_mixing'].get('hub_test')}"
            ),
            "sensitivities": cfg["sensitivity"]["deferred"],
        },
        "versions": draw.versions() | _more_versions(),
        "modules_sha256": modules,
        "outputs_sha256": outputs,
        "summary": _json_safe(summary),
    }
    (partial / "MANIFEST.json").write_text(json.dumps(_json_safe(manifest), indent=2) + "\n")
    partial.rename(final)
    make_read_only(final)
    append_log(
        log,
        {
            "at": manifest["created_at"],
            "stage": stage,
            "folder": str(final.relative_to(root)),
            "commit": manifest["commit"],
            "analysis_protocol_sha256": protocol_sha,
            "manifest_sha256": sha(final / "MANIFEST.json"),
        },
    )
    return final


def _more_versions() -> dict[str, str]:
    import numpy
    import scipy
    import sklearn

    return {"numpy": numpy.__version__, "scipy": scipy.__version__, "sklearn": sklearn.__version__}


# ======================================================================================
# Stage institutions (build spec section 8; protocol institution_level, accepted by Uday on
# 28 Nov 2026): every domain step as the audited stage ran it, the two D8 references, and
# every institution-level step, written once under one label.
# ======================================================================================

INSTITUTION_STAGE = "institutions"
LABELS = ("provisional", "validated", "frozen")
LABEL_MEANING = {
    "provisional": (
        "provisional: run before the L3 institution check is scored (acceptance.l3_gate); every "
        "output is provisional and the stage is re-run as validated once the check is scored"
    ),
    "validated": (
        "validated: run after the L3 institution check is scored; the gate result is recorded "
        "and the rule for a missed gate is applied (acceptance.l3_gate)"
    ),
    "frozen": (
        "frozen: run after the L10 freeze; every input's sha256 equals the L10 release record"
    ),
}
SCRATCH_LABEL = "SCRATCH (dry run or test; not a result of record)"
L10_RECORD = "outputs_v2/l10_release/manifest.json"
DOMAIN_SOURCE = "audited"
# the domain outputs this block does not change: they must equal the audited stage's files
UNCHANGED_DOMAIN = ("a1_a2_counts/", "domain_composition/", "a5_span/", "a5_mixing/")
UNITS_ONLY = ("a6_size/", "a6_size_units_only/")
NEW_DOMAIN_FILES = (
    "domain_composition/missingness_by_country.csv",
    "domain_composition/missingness_by_institution_type.csv",
)
ACCEPTANCE_KEYS = (
    "l3_gate",
    "fig2",
    "hub",
    "s05_code",
    "s08_crosswalk",
    "s12_corresponding_author",
    "a4_null_windows",
)
GATE_RULE = (
    "keep every route in the main network, move the ROR-only check (s06) into the main text "
    "beside every network result, and name the miss in the Limitations (acceptance.l3_gate)"
)
INSTITUTION_MODULES = (
    "src/ai_diabetology/analysis_v2_1.py",
    "src/ai_diabetology/mixing_v2_1.py",
    "src/ai_diabetology/network_v2_1.py",
    "src/ai_diabetology/geofund_v2_1.py",
    "src/ai_diabetology/network_metrics.py",
    "src/ai_diabetology/geography.py",
    "src/ai_diabetology/geography_v2.py",
    "src/ai_diabetology/config.py",
    "src/ai_diabetology/labeling_v2.py",
    "src/ai_diabetology/cohort_v2.py",
    "scripts/revision/l7a_anchor.py",
    "scripts/revision/l7_draw_final.py",
)
WITH_VARIANT = ("main", "s03_parent", "s06_ror_only")  # A5 within/between (s03 and s06 also)
A10_VARIANTS = {"main": ("pooled", "period"), "s02": ("pooled",)}
SENSITIVITY_VARIANTS = ("s01", "s02", "s03_parent", "s06_ror_only", "s07_strings")
BAND_METRICS = ("lcc_share", "n_components", "transitivity")
DIFF_METRICS = ("lcc_share", "transitivity")
NEVER_COMPARED = ("a4_null/chains_by_window.csv",)  # holds wall times (seconds)


class Stage:
    """Wall times per step, for the manifest (never an output table)."""

    def __init__(self, progress: bool):
        self.times: dict[str, float] = {}
        self.progress = progress
        self._t = time.perf_counter()

    def done(self, step: str) -> None:
        now = time.perf_counter()
        self.times[step] = round(now - self._t, 3)
        self._t = now
        if self.progress:
            print(f"  {step}: {self.times[step]:.1f} s", flush=True)


def encode(rel: str, obj: Any) -> bytes:
    """The bytes write_outputs writes for one output (CSV without the index, or indented JSON)."""
    if rel.endswith(".csv"):
        return obj.to_csv(index=False).encode("utf-8")
    if rel.endswith(".json"):
        return (json.dumps(_json_safe(obj), indent=2) + "\n").encode("utf-8")
    raise ValueError(f"Unknown output type: {rel}")


def write_encoded(out: dict[str, Any], target: Path, skip: tuple[str, ...] = ()) -> dict[str, str]:
    """Write each output's bytes under target (except skip, already written); their sha256."""
    hashes = {}
    for rel in sorted(out):
        data = encode(rel, out[rel])
        path = target / rel
        if not path.resolve().is_relative_to(target.resolve()):
            raise GuardError(f"An output path leaves the stage folder: {rel!r}.")
        if rel in skip:
            if path.read_bytes() != data:
                raise GuardError(f"{rel} changed after it was written before the draws.")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        hashes[rel] = hashlib.sha256(data).hexdigest()
    return hashes


def institution_target(root: Path, cfg: dict, out: Path | None) -> tuple[Path, bool]:
    """The folder the stage's label folders and runs.log go in, and whether it is scratch. A
    scratch folder (--out) lies outside the project and outside the input root."""
    if out is None:
        return root / cfg["outputs"]["dir"], False
    out = Path(out).resolve()
    for inside in {Path(root).resolve(), ROOT.resolve()}:
        if out.is_relative_to(inside):
            raise GuardError(
                "--out writes outside the project and the input root (frozen paths and "
                "outputs_v2 are inside them)."
            )
    return out, True


def institution_inputs(root: Path, cfg: dict, label: str) -> dict[str, Path]:
    """Every input of the stage by key: the domain stage's and the institution level's."""
    paths = input_paths(root, cfg)
    il = cfg["institution_level"]["inputs"]
    for key in (
        "institutions",
        "local_registry",
        "ror_dump",
        "l3_manifest",
        "countries",
        "l8_manifest",
        "funding",
        "l9_manifest",
        "string_units",
        "string_removals",
        "crosswalk",
        "submitted_publications",
    ):
        paths[key] = root / il[key]
    for rel in il["submitted_graphs"]:
        paths[f"graph:{Path(rel).stem}"] = root / rel
    for rel in il["submitted_metrics"]:
        paths[f"metrics:{Path(rel).stem}"] = root / rel
    paths["audited_manifest"] = root / cfg["outputs"]["dir"] / DOMAIN_SOURCE / "MANIFEST.json"
    if label == "validated":
        paths["l3_validation_score"] = root / il["l3_validation_score"]
    if label == "frozen":
        paths["l10_record"] = root / L10_RECORD
    return paths


def check_audited_stage(root: Path, cfg: dict, inputs: dict[str, str]) -> dict[str, Any]:
    """The audited domain stage: its manifest is the one runs.log records for it, its inputs are
    this run's domain inputs (every key and hash, the overrides included)."""
    audited = root / cfg["outputs"]["dir"] / DOMAIN_SOURCE
    path = audited / "MANIFEST.json"
    if not path.exists():
        raise GuardError(f"The stage needs the audited domain run ({path} does not exist).")
    logged = [e for e in read_log(audited.parent / RUN_LOG) if e.get("stage") == DOMAIN_SOURCE]
    if len(logged) != 1 or logged[0].get("manifest_sha256") != sha(path):
        raise GuardError("runs.log does not record this audited manifest (one entry, its sha256).")
    man = json.loads(path.read_text())
    if man.get("stage") != DOMAIN_SOURCE:
        raise GuardError(f"{path} is not the audited run's manifest.")
    theirs = dict(man.get("inputs_sha256") or {})
    diff = sorted(k for k in set(theirs) | set(inputs) if theirs.get(k) != inputs.get(k))
    if diff:
        raise GuardError(f"The domain inputs differ from the audited run's: {diff}.")
    return {
        "manifest": str(path.relative_to(root)),
        "manifest_sha256": sha(path),
        "commit": man.get("commit"),
        "outputs_sha256": dict(man.get("outputs_sha256") or {}),
        "overrides_applied": (man.get("guards") or {}).get("overrides_applied"),
    }


def check_label_tables(root: Path, paths: dict[str, Path]) -> dict[str, Any]:
    """The L3, L8 and L9 tables are the ones their manifests wrote, and the L8 and L9 inputs are
    the files on disk (spec section 8). Returns the record for the manifest."""
    rel = {k: str(v.relative_to(root)) for k, v in paths.items()}
    l3 = json.loads(paths["l3_manifest"].read_text())
    problems = []
    for key in ("institutions", "local_registry"):
        if (l3.get("outputs") or {}).get(rel[key]) != sha(paths[key]):
            problems.append(f"{rel[key]} differs from the L3 assemble manifest's outputs")
    dump_md5 = hashlib.md5(paths["ror_dump"].read_bytes()).hexdigest()
    if ((l3.get("inputs") or {}).get("dump") or {}).get("md5") != dump_md5:
        problems.append("the ROR dump's md5 differs from the L3 assemble manifest's")
    l8 = json.loads(paths["l8_manifest"].read_text())
    if (l8.get("outputs_sha256") or {}).get(rel["countries"]) != sha(paths["countries"]):
        problems.append(f"{rel['countries']} differs from the L8 manifest's outputs_sha256")
    for key in ("units", "occurrences", "cohort", "institutions"):
        if (l8.get("inputs_sha256") or {}).get(rel[key]) != sha(paths[key]):
            problems.append(f"the L8 manifest's input {rel[key]} is not the file on disk")
    l9 = json.loads(paths["l9_manifest"].read_text())
    if (l9.get("outputs_sha256") or {}).get(rel["funding"]) != sha(paths["funding"]):
        problems.append(f"{rel['funding']} differs from the L9 manifest's outputs_sha256")
    if (l9.get("inputs_sha256") or {}).get(rel["cohort"]) != sha(paths["cohort"]):
        problems.append("the L9 manifest's cohort input is not the cohort on disk")
    if problems:
        raise GuardError(
            "The label tables are not the ones L3, L8 and L9 wrote: " + "; ".join(problems)
        )
    return {
        "l3": "institution and registry tables equal the assemble manifest's outputs; dump md5",
        "l8": "country table equals outputs_sha256; its four inputs equal the files on disk",
        "l9": "funding table equals outputs_sha256; cohort input equal",
        "dump_md5": dump_md5,
        "dump_sha256": sha(paths["ror_dump"]),
    }


def check_joins(
    units: pd.DataFrame,
    institutions: pd.DataFrame,
    registry: pd.DataFrame,
    countries: pd.DataFrame,
    dump: pd.DataFrame,
    funding: pd.DataFrame,
    cohort: pd.DataFrame,
) -> list[str]:
    """The key coverage spec section 8 requires (empty when every check holds): one row per unit
    in the institution and country tables, each holding the unit table's units; every ROR ID and
    top parent in the dump; every local ID in the local registry and its own top parent; the
    funding PMIDs equal to the cohort's."""
    problems = []
    unit_ids = set(units["unit_id"].astype(str))
    for name, t in (("institution", institutions), ("country", countries)):
        ids = t["unit_id"].astype(str)
        if ids.duplicated().any():
            problems.append(f"the {name} table lists a unit more than once")
        if set(ids) != unit_ids:
            problems.append(f"the {name} table's units are not the unit table's")
    ror = set(dump["ror_id"].astype(str))
    kind = institutions["id_kind"].astype(str)
    inst = institutions["institution_id"]
    parent = institutions["top_parent_id"]
    is_ror, is_local = kind.eq("ror"), kind.eq("local")
    missing = set(inst[is_ror].astype(str)) - ror
    if missing:
        problems.append(f"{len(missing)} ROR IDs are not in the dump")
    missing = set(parent[is_ror].dropna().astype(str)) - ror
    if missing:
        problems.append(f"{len(missing)} top parents are not in the dump")
    if (is_ror & parent.isna()).any():
        problems.append("a ROR unit has no top parent")
    local = set(registry["local_id"].astype(str))
    missing = set(inst[is_local].astype(str)) - local
    if missing:
        problems.append(f"{len(missing)} local IDs are not in the local registry")
    if (is_local & parent.astype("string").ne(inst.astype("string")).fillna(True)).any():
        problems.append("a local unit's top parent is not its own ID")
    f = set(pd.to_numeric(funding["pmid"]).astype("int64"))
    c = set(pd.to_numeric(cohort["pmid"]).astype("int64"))
    if f != c:
        problems.append("the funding PMIDs are not the cohort's")
    return problems


def project_path(path: Path, root: Path = ROOT) -> str:
    """A path as the run records it: relative to the project root (POSIX form), so that a
    manifest names no machine's folders; a path outside the root is kept as given."""
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return str(path)


def check_gate(score_path: Path, root: Path = ROOT) -> dict[str, Any]:
    """validated: the L3 gate result of the checks step's score (results.json) and the rule
    applied on a miss (acceptance.l3_gate). The score's path is recorded relative to the project
    root (the first validated run, 28 Nov 2026, recorded it absolute)."""
    res = json.loads(score_path.read_text())
    inst = res.get("institution") or {}
    target = inst.get("gate_target")
    gate = (inst.get("gate") or {}).get(target)
    if not isinstance(gate, dict) or "met" not in gate:
        raise GuardError(f"{score_path} records no L3 gate result for its target.")
    met = bool(gate["met"])
    return {
        "score": project_path(score_path, root),
        "score_sha256": sha(score_path),
        "target": target,
        "met": met,
        "share": gate.get("share"),
        "plainly": gate.get("plainly"),
        "rule_applied": "gate met: no rule applied" if met else GATE_RULE,
        "s06_role": "supplement" if met else "main text, beside every network result",
    }


def check_l10(record_path: Path, inputs: dict[str, str], root: Path = ROOT) -> dict[str, Any]:
    """frozen: every input's sha256 equals the L10 release record's."""
    rec = json.loads(record_path.read_text())
    files = {}
    for key in ("files_sha256", "inputs_sha256", "outputs_sha256"):
        files |= dict(rec.get(key) or {})
    diff = sorted(k for k, v in inputs.items() if files.get(k) != v)
    if diff:
        raise GuardError(f"Inputs differ from the L10 release record (or are not in it): {diff}.")
    return {
        "record": project_path(record_path, root),
        "record_sha256": sha(record_path),
        "inputs_equal": True,
    }


def compare_domain(
    out: dict[str, Any], audited: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, str]]:
    """The domain outputs with the units-only A6 renamed to a6_size_units_only/; every file this
    block does not change must equal the audited stage's file byte for byte (or the run stops).
    Returns the renamed outputs and the files compared."""
    old, new = UNITS_ONLY
    renamed: dict[str, Any] = {}
    for rel, obj in out.items():
        renamed[new + rel[len(old) :] if rel.startswith(old) else rel] = obj
    theirs = audited["outputs_sha256"]
    compared, problems = {}, []
    for rel, digest in sorted(theirs.items()):
        mine = new + rel[len(old) :] if rel.startswith(old) else rel
        if not (rel.startswith((*UNCHANGED_DOMAIN, old)) or rel.startswith("a11_sensitivity/")):
            continue
        if mine not in renamed:
            problems.append(f"{mine} is not produced")
            continue
        got = hashlib.sha256(encode(mine, renamed[mine])).hexdigest()
        if got != digest:
            problems.append(f"{mine} differs from the audited {rel}")
        compared[mine] = digest
    extra = sorted(r for r in renamed if r not in compared)
    if extra:
        problems.append(f"domain outputs the audited stage did not write: {extra[:5]}")
    if problems:
        raise GuardError(
            "Domain outputs this block does not change differ from the audited stage: "
            + "; ".join(problems[:10])
        )
    return renamed, compared


# --------------------------------------------------------------------------------------
# A10 network parts, A5 references and the hub test (driver tasks for the pool)
# --------------------------------------------------------------------------------------


def a10_windows(
    wins: list[tuple[str, str, int, int]], variant: str
) -> list[tuple[str, str, int, int]]:
    fams = A10_VARIANTS[variant]
    return [w for f in fams for w in wins if w[0] == f]


def a10_plan(
    pubs_by_variant: dict[str, tuple[pd.DataFrame, pd.DataFrame]],
    strata: pd.Series,
    wins: list[tuple[str, str, int, int]],
    nsettings: Any,
) -> tuple[dict[tuple, Any], dict[tuple, int | None], list[tuple]]:
    """The funding strata's windows (A10, network_per_stratum): per variant, window and stratum,
    the stratum's network-series publications; m per window by the a2 rule on the smallest
    stratum of the main variant (not computed below minimum_m), reused by s02. Returns the
    windows, m per (family, window) and the subsample tasks' keys."""
    labels = list(nw.FUNDING_STRATA)
    by_label = {lab: strata.index[strata.eq(lab)] for lab in labels}
    windows: dict[tuple, Any] = {}
    for variant in A10_VARIANTS:
        pn, pp = pubs_by_variant[variant]
        for fam, lab, s, e in a10_windows(wins, variant):
            for stratum in labels:
                windows[(variant, fam, lab, stratum)] = nw.build_window(
                    pn, pp, fam, lab, s, e, pmids=by_label[stratum], variant=variant
                )
    m_of: dict[tuple, int | None] = {}
    keys = []
    for fam, lab, _s, _e in a10_windows(wins, "main"):
        rows = [windows[("main", fam, lab, st)].n_rows for st in labels]
        if min(rows) < 2:
            m_of[(fam, lab)] = None
            continue
        m = nw.common_m(rows, nsettings.m_fraction, nsettings.m_significant_figures)
        m_of[(fam, lab)] = m if m >= nsettings.minimum_m else None
    for key, w in windows.items():
        variant, fam, lab, stratum = key
        m = m_of.get((fam, lab))
        if m is None:
            continue
        if w.n_rows < m:
            raise GuardError(
                f"Stratum {stratum} of window {lab} ({variant}) has {w.n_rows} rows, fewer than "
                f"m = {m}; m is not changed for a variant (a2 m_rule.variants)."
            )
        keys.append(key)
    return windows, m_of, keys


def a10_window_rows(
    windows: dict[tuple, Any], m_of: dict[tuple, int | None], nsettings: Any
) -> pd.DataFrame:
    """The funding strata's rows of a2_structure/windows.csv. The a2 m rule counts the three
    strata of a window as one family and writes its m there before any subsample is drawn; the
    rows have the columns of network_v2_1's rows plus stratum."""
    labels = list(nw.FUNDING_STRATA)
    rows = []
    for (variant, fam, lab, stratum), w in windows.items():
        m = m_of.get((fam, lab))
        rows.append(
            {
                "family": fam,
                "window": lab,
                "start_year": w.start_year,
                "end_year": w.end_year,
                "variant": variant,
                "n_rows": w.n_rows,
                "m": m if m is not None else float("nan"),
                "sampling_fraction": m / w.n_rows if m is not None else float("nan"),
                "n_repeats": nsettings.n_repeats,
                "seed_key": json.dumps(
                    [nsettings.subsample_seed, w.start_year, w.end_year, labels.index(stratum)]
                ),
                "status": "computed"
                if m is not None
                else f"not computed: m below {nsettings.minimum_m} rows",
                "stratum": stratum,
            }
        )
    return pd.DataFrame(rows)


def a10_draw_tasks(
    windows: dict[tuple, Any], m_of: dict[tuple, int | None], keys: list[tuple], nsettings: Any
) -> list[tuple[Any, tuple]]:
    """The funding strata's subsample tasks: each stratum draws its own stream, the a2 key
    [20261301, first, last] with the stratum's index (0 US federal, 1 non-US or international,
    2 no grant recorded in PubMed) as the fourth element, the seed_key windows.csv records."""
    labels = list(nw.FUNDING_STRATA)
    return [
        (
            nw.subsample_draws,
            (
                windows[key],
                m_of[(key[1], key[2])],
                nsettings.n_repeats,
                nsettings.subsample_seed,
                (labels.index(key[3]),),
            ),
        )
        for key in keys
    ]


def windows_with_strata(frame: pd.DataFrame, strata_rows: pd.DataFrame) -> pd.DataFrame:
    """a2_structure/windows.csv: network_v2_1's windows (stratum empty), then the funding strata."""
    return pd.concat([frame.assign(stratum=""), strata_rows], ignore_index=True)


def a10_tables(
    windows: dict[tuple, Any],
    m_of: dict[tuple, int | None],
    draws: dict[tuple, pd.DataFrame],
    nsettings: Any,
) -> dict[str, pd.DataFrame]:
    """network_by_stratum.csv (full networks, and size-matched draw means with m) and
    network_by_stratum_size_matched.csv (each metric's mean, median and 2.5-97.5 percentiles
    over the draws)."""
    labels = list(nw.FUNDING_STRATA)
    wide, long = [], []
    for key, w in windows.items():
        variant, fam, lab, stratum = key
        m = m_of.get((fam, lab))
        seed_key = json.dumps(
            [nsettings.subsample_seed, w.start_year, w.end_year, labels.index(stratum)]
        )
        row = nw.network_row(w)
        wide.append({"stratum": stratum, "basis": "full", **row, "m": np.nan, "n_repeats": 0})
        if key in draws:
            summ = nw.summarize_draws(draws[key])
            means = dict(zip(summ["metric"], summ["mean"], strict=True))
            sm = {
                k: v
                for k, v in row.items()
                if k in ("family", "window", "start_year", "end_year", "variant")
            }
            sm |= {name: means.get(name, np.nan) for name in nw.METRIC_LIST if name in means}
            wide.append(
                {
                    "stratum": stratum,
                    "basis": "size_matched",
                    **sm,
                    "m": m,
                    "n_repeats": nsettings.n_repeats,
                }
            )
            summ.insert(0, "seed_key", seed_key)
            summ.insert(0, "m", m)
            summ.insert(0, "stratum", stratum)
            summ.insert(0, "variant", variant)
            summ.insert(0, "window", lab)
            summ.insert(0, "family", fam)
            long.append(summ)
        else:
            reason = "not computed: m below minimum_m" if m is None else "not drawn"
            long.append(
                pd.DataFrame(
                    [
                        {
                            "family": fam,
                            "window": lab,
                            "variant": variant,
                            "stratum": stratum,
                            "m": np.nan,
                            "seed_key": seed_key,
                            "metric": "",
                            "status": reason,
                        }
                    ]
                )
            )
    return {
        "a10_funding/network_by_stratum.csv": pd.DataFrame(wide),
        "a10_funding/network_by_stratum_size_matched.csv": pd.concat(long, ignore_index=True),
    }


def stratum_inputs(
    windows: dict[tuple, Any],
    strata: pd.Series,
    per_pub_net: pd.DataFrame,
    pubs: pd.DataFrame,
    upt: pd.DataFrame,
    pc: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """geofund_v2_1.stratum_measures' inputs: per network-series publication (pmid, year,
    stratum, n_institutions, n_units, n_countries, span, has_within, has_between; the last three
    empty where the publication is not eligible) and per institution of each stratum's full
    main network (family, window, stratum, node_id, partners, strength).

    A count that is unknown is empty, never 0 (stratum_measures then leaves it out and reports
    its n): n_institutions where no institution is identified (k = 0, not a network row, a3), and
    n_countries where no country is resolved (an unresolved publication is its own group, a9).
    Counting them as 0 would pull a stratum's mean and median down by its share of unidentified
    or unresolved publications, which differs between strata."""
    pp = per_pub_net[["pmid", "year", "k", "n_units"]].rename(columns={"k": "n_institutions"})
    pp = pp.assign(stratum=pp["pmid"].map(strata))
    pp["n_institutions"] = pp["n_institutions"].where(pp["n_institutions"] > 0)
    pcx = pc.set_index("pmid")
    resolved = pp["pmid"].map(pcx["status"]).eq("resolved")
    pp["n_countries"] = pp["pmid"].map(pcx["n_countries"]).where(resolved)
    elig = pubs.set_index("pmid")
    eligible = pp["pmid"].map(elig["n_units"]).ge(2) & pp["pmid"].map(elig["in_network_series"]).eq(
        True
    )
    pp["span"] = pp["pmid"].map(elig["span"]).where(eligible)
    u = upt.set_index("pmid")
    for col in ("has_within", "has_between"):
        pp[col] = pp["pmid"].map(u[col].astype(float)).where(eligible)
    insts = []
    for (variant, fam, lab, stratum), w in windows.items():
        if variant != "main":
            continue
        t = nw.institution_table(w)[["node_id", "partners", "strength"]]
        insts.append(t.assign(family=fam, window=lab, stratum=stratum))
    cols = ["family", "window", "stratum", "node_id", "partners", "strength"]
    per_inst = pd.concat(insts, ignore_index=True)[cols] if insts else pd.DataFrame(columns=cols)
    return pp.reset_index(drop=True), per_inst


def institution_map(nodes: pd.DataFrame) -> pd.DataFrame:
    """unit_id -> institution_id (the node; NA for none) for mixing_v2_1's institution map."""
    return pd.DataFrame(
        {
            "unit_id": nodes["unit_id"].astype(str),
            "institution_id": nodes["node_id"].astype("string"),
        }
    )


def reference_jobs(
    occ: pd.DataFrame,
    elig: pd.DataFrame,
    wins_df: pd.DataFrame,
    maps: dict[str, pd.DataFrame],
    specs: dict[str, Any],
    hub_groups: dict[str, tuple[str, tuple[str, ...]]],
) -> list[tuple[str, Any, tuple]]:
    """Every A5 reference window as (job name, function, args): the two D8 references (paper
    level on the codes; unit level with the institution map, its within and between pairs on the
    same shuffles), the block reference for each node map, and the paper-level and block
    references of each hub group run as one label."""
    D = tuple(an.DOMAINS)
    jobs: list[tuple[str, Any, tuple]] = []
    for st in mx.paper_level_strata(occ, elig, wins_df):
        jobs.append(("paper_level", mx.paper_reference, (st, D, specs["paper"], 8)))
    for st in mx.unit_level_strata(occ, elig, wins_df, D, None, institution_map(maps["main"])):
        jobs.append(("unit_level", mx.reference, (st, D, specs["unit"], 32)))
    for v in WITH_VARIANT:
        for st in mx.block_level_strata(occ, elig, wins_df, institution_map(maps[v])):
            jobs.append((f"block:{v}", mx.block_reference, (st, D, specs["block"], 8)))
    for name, (label, codes) in hub_groups.items():
        cmap, vocab = mx.merged_vocab(codes, label)
        for st in mx.paper_level_strata(occ, elig, wins_df, vocab, cmap):
            jobs.append((f"hub_paper:{name}", mx.paper_reference, (st, vocab, specs["paper"], 8)))
        for st in mx.block_level_strata(
            occ, elig, wins_df, institution_map(maps["main"]), vocab, cmap
        ):
            jobs.append((f"hub_block:{name}", mx.block_reference, (st, vocab, specs["block"], 8)))
    return jobs


def _job_cost(fn: Any, args: tuple) -> float:
    st = args[0]
    n = len(getattr(st, "rows", getattr(st, "label", [])))
    if fn is nw.subsample_draws:
        return float(args[1]) * 0.5
    return float(n) * (2.0 if fn is mx.block_reference else 1.0)


def reference_tables(
    jobs: list[tuple[str, Any, tuple]],
    refs: list[Any],
    specs: dict[str, Any],
    hub_groups: dict[str, tuple[str, tuple[str, ...]]],
    periods: list[str],
    pooled: str,
    min_periods: int,
) -> dict[str, pd.DataFrame]:
    """The A5 tables from the references (in window order per job name) and the hub test."""
    by: dict[str, list[Any]] = {}
    for (name, _fn, _args), ref in zip(jobs, refs, strict=True):
        by.setdefault(name, []).append(ref)
    out: dict[str, pd.DataFrame] = {}
    base = "a5_mixing_reference"
    for file, df in mx.paper_level_tables(by["paper_level"], specs["paper"].seed).items():
        out[f"{base}/paper_level/{file}"] = df
    for file, df in mx.unit_level_tables(by["unit_level"], specs["unit"].seed).items():
        out[f"{base}/unit_level/{file}"] = df
    blocks: dict[str, list[pd.DataFrame]] = {}
    for v in WITH_VARIANT:
        for file, df in mx.block_level_tables(by[f"block:{v}"], specs["block"].seed).items():
            blocks.setdefault(file, []).append(df.assign(variant=v))
    for file, frames in blocks.items():
        out[f"a5_within_between/block_reference/{file}"] = pd.concat(frames, ignore_index=True)
    tests = []
    code_paper = out[f"{base}/paper_level/{mx.HUB_FILE}"]
    code_block = blocks[mx.HUB_FILE][0]
    for name, (label, _codes) in hub_groups.items():
        paper = mx.paper_level_tables(by[f"hub_paper:{name}"], specs["paper"].seed)
        block = mx.block_level_tables(by[f"hub_block:{name}"], specs["block"].seed)
        for file, df in paper.items():
            out[f"a5_hub/{name}/paper_level/{file}"] = df
        for file, df in block.items():
            out[f"a5_hub/{name}/block_reference/{file}"] = df
        role = "test" if name.startswith("group_") else "check"
        hub = pd.concat([paper[mx.HUB_FILE], block[mx.HUB_FILE]], ignore_index=True)
        tests.append(mx.hub_test_rows(hub, label, periods, pooled, name, role, min_periods))
    hub = pd.concat([code_paper, code_block], ignore_index=True)
    tests.append(mx.hub_test_rows(hub, "V08", periods, pooled, "V08", "check", min_periods))
    out["a5_hub/hub_test.csv"] = pd.concat(tests, ignore_index=True)
    return out


def check_reference_observed(tables: dict[str, pd.DataFrame], descriptive: pd.DataFrame) -> int:
    """The paper-level reference's observed pair counts and eligible counts equal the descriptive
    pair counts (a5_mixing/pair_counts_by_window.csv), every window and pair, both ways."""
    keys = ["window", "domain_a", "domain_b"]
    pairs = tables["a5_mixing_reference/paper_level/" + mx.PAIR_FILE]
    mine = pairs.loc[pairs["kind"].eq("all"), [*keys, "observed", "n_eligible"]]
    theirs = descriptive[[*keys, "n_papers_pair", "n_eligible"]].astype({"window": str})
    m = mine.astype({"window": str}).merge(theirs, on=keys, how="outer", indicator=True)
    bad = int(m["_merge"].ne("both").sum()) + int(
        (m["observed"].ne(m["n_papers_pair"]) | m["n_eligible_x"].ne(m["n_eligible_y"])).sum()
    )
    if bad:
        raise GuardError(
            "The paper-level reference's observed counts are not the descriptive ones."
        )
    return len(m)


# --------------------------------------------------------------------------------------
# Summary quantities, the network material-change rule, the comparison between labels
# --------------------------------------------------------------------------------------


def band_position(observed: float, lo: float, hi: float) -> str:
    """below, inside or above the null's 2.5-97.5 band; undefined when any value is not finite."""
    if not all(np.isfinite([observed, lo, hi])):
        return "undefined"
    return "below" if observed < lo else ("above" if observed > hi else "inside")


def _q(
    quantity: str, rule: str, est: Any, lo: Any = np.nan, hi: Any = np.nan, pos: str = ""
) -> dict:
    return {
        "quantity": quantity,
        "rule": rule,
        "estimate": float(est) if est is not None else np.nan,
        "lo": float(lo) if lo is not None else np.nan,
        "hi": float(hi) if hi is not None else np.nan,
        "position": pos,
    }


def _diff_rows(out: dict[str, Any], variant: str, family: str) -> dict[str, tuple]:
    d = out["a2_structure/subsample_differences.csv"]
    if not len(d):
        return {}
    d = d.loc[d["variant"].eq(variant) & d["family"].eq(family)]
    w = out["a2_structure/windows.csv"]
    if "stratum" in w.columns:  # the funding strata's rows are not windows of a family
        w = w.loc[w["stratum"].fillna("").astype(str).eq("")]
    labs = w.loc[w["variant"].eq(variant) & w["family"].eq(family)].sort_values("start_year")[
        "window"
    ]
    labs = list(dict.fromkeys(labs))
    if len(labs) < 2:
        return {}
    sub = d.loc[
        d["window_from"].astype(str).eq(str(labs[0])) & d["window_to"].astype(str).eq(str(labs[-1]))
    ]
    sub = sub.set_index("metric")
    return {
        m: (
            float(sub.loc[m, "mean_difference"]),
            float(sub.loc[m, "p2_5"]),
            float(sub.loc[m, "p97_5"]),
            labs[0],
            labs[-1],
        )
        for m in DIFF_METRICS
        if m in sub.index
    }


def _band_rows(out: dict[str, Any], variant: str, family: str) -> list[tuple]:
    nb = out["a4_null/null_by_window.csv"]
    if not len(nb):
        return []
    sel = nb.loc[nb["variant"].eq(variant) & nb["family"].eq(family) & nb["null_rows"].eq("all")]
    sel = sel.loc[sel["metric"].isin(BAND_METRICS)]
    nw_rows = out["a3_network/network_by_window.csv"]
    starts = nw_rows.loc[nw_rows["variant"].eq(variant) & nw_rows["family"].eq(family)]
    order = dict(zip(starts["window"].astype(str), starts["start_year"], strict=False))
    rows = []
    for r in sel.itertuples(index=False):
        rows.append(
            (
                str(r.window),
                order.get(str(r.window), 0),
                r.metric,
                band_position(r.observed, r.band_lo, r.band_hi),
                r.observed,
                r.band_lo,
                r.band_hi,
            )
        )
    return sorted(rows, key=lambda x: (x[1], x[2]))


def _log(v: Any) -> float:
    return float(np.log(v)) if v is not None and np.isfinite(v) and v > 0 else float("nan")


def summary_quantities(out: dict[str, Any]) -> pd.DataFrame:
    """The summary quantities compared between labels: rule decided (sensitivity.material_change:
    the A6 trends, the size-matched first-to-last changes of lcc_share and transitivity, and the
    annual trends on the log-odds scale) and rule network (a11_deferred.material_change_network:
    each period's position of the observed lcc_share, n_components and transitivity against the
    null band)."""
    rows = []
    for name, rel in (
        ("a6_institutions_term", "a6_size/trend.json"),
        ("a6_units_only", "a6_size_units_only/trend.json"),
    ):
        t = out[rel]
        rows.append(
            _q(
                f"{name}:year_linear_log_odds",
                "decided",
                t["year_linear_log_odds"],
                t["year_linear_boot_lo"],
                t["year_linear_boot_hi"],
            )
        )
        rows.append(
            _q(
                f"{name}:standardized_diff_last_minus_first",
                "decided",
                t["standardized_diff_last_minus_first"],
                t["standardized_diff_boot_lo"],
                t["standardized_diff_boot_hi"],
            )
        )
    for m, (est, lo, hi, a, b) in _diff_rows(out, "main", "period").items():
        rows.append(_q(f"a2_size_matched:{m}:{a}_to_{b}", "decided", est, lo, hi))
    for window, _s, metric, pos, obs, lo, hi in _band_rows(out, "main", "period"):
        rows.append(_q(f"a4_band:{metric}:{window}", "network", obs, lo, hi, pos))
    trends = [
        ("a13_within_between/within_between_trend.json", ("has_within", "has_between", "has_both")),
        ("a9_geography/multinational_trend.json", ("network", "publication")),
        ("a10_funding/grant_reporting_trend.json", ("publication",)),
    ]
    for rel, keys in trends:
        obj = out.get(rel) or {}
        for key in keys:
            t = obj.get(key)
            if not isinstance(t, dict):
                continue
            rows.append(
                _q(
                    f"trend:{rel.split('/')[-1][:-5]}:{key}:log_odds_per_year",
                    "decided",
                    t.get("log_odds_slope"),
                    _log(t.get("ci_low")),
                    _log(t.get("ci_high")),
                )
            )
    return pd.DataFrame(rows)


def network_material_change(
    out: dict[str, Any],
    variants: tuple[str, ...] = SENSITIVITY_VARIANTS + ("with_meeting_abstracts",),
) -> pd.DataFrame:
    """a11_deferred.material_change_network for each network sensitivity against the main run:
    the decided rule on the size-matched first-to-last change of lcc_share and transitivity (the
    2.5-97.5 percentiles of the draw-by-draw differences standing in for the 95% CI), and, per
    period in order, a change in the position of the observed lcc_share, n_components and
    transitivity against the null band. A quantity a run does not compute is not estimable."""
    main_d = _diff_rows(out, "main", "period")
    main_b = _band_rows(out, "main", "period")
    rows = []
    for v in variants:
        fam = "s01" if v == "s01" else "period"
        d = _diff_rows(out, v, fam)
        for m in DIFF_METRICS:
            base = {"sensitivity": v, "quantity": f"size_matched_change:{m}", "rule": "decided"}
            if m not in main_d or m not in d:
                rows.append(base | {"material": None, "reason": "not estimable"})
                continue
            a, b = main_d[m], d[m]
            rows.append(
                base
                | {
                    "window_main": f"{a[3]} to {a[4]}",
                    "window_sensitivity": f"{b[3]} to {b[4]}",
                    "main_estimate": a[0],
                    "main_lo": a[1],
                    "main_hi": a[2],
                    "sensitivity_estimate": b[0],
                    "sensitivity_lo": b[1],
                    "sensitivity_hi": b[2],
                }
                | an.material_change(a[:3], b[:3])
            )
        sb = _band_rows(out, v, fam)
        by_metric_main: dict[str, list] = {}
        by_metric_sens: dict[str, list] = {}
        for r in main_b:
            by_metric_main.setdefault(r[2], []).append(r)
        for r in sb:
            by_metric_sens.setdefault(r[2], []).append(r)
        for metric in BAND_METRICS:
            mains, senss = by_metric_main.get(metric, []), by_metric_sens.get(metric, [])
            if v == "with_meeting_abstracts":
                mains = [r for r in mains if any(r[0] == s[0] for s in senss)]
            if not senss:
                rows.append(
                    {
                        "sensitivity": v,
                        "quantity": f"band_position:{metric}",
                        "rule": "network",
                        "material": None,
                        "reason": "not estimable",
                    }
                )
                continue
            for a, b in zip(mains, senss, strict=False):
                changed = a[3] != b[3]
                undefined = "undefined" in (a[3], b[3])
                rows.append(
                    {
                        "sensitivity": v,
                        "quantity": f"band_position:{metric}",
                        "rule": "network",
                        "window_main": a[0],
                        "window_sensitivity": b[0],
                        "main_estimate": a[4],
                        "main_lo": a[5],
                        "main_hi": a[6],
                        "main_position": a[3],
                        "sensitivity_estimate": b[4],
                        "sensitivity_lo": b[5],
                        "sensitivity_hi": b[6],
                        "sensitivity_position": b[3],
                        "material": None if undefined else changed,
                        "reason": "not estimable"
                        if undefined
                        else ("band position changed" if changed else "no material change"),
                    }
                )
    return pd.DataFrame(rows)


def compare_labels(
    prev: pd.DataFrame, curr: pd.DataFrame, prev_label: str, label: str
) -> pd.DataFrame:
    """comparison_with_<previous label>.csv: each summary quantity under both labels and the
    material-change flag (the decided rule, or the network rule's band position)."""
    m = prev.merge(
        curr, on=["quantity", "rule"], how="outer", suffixes=(f"_{prev_label}", f"_{label}")
    )
    rows = []
    for r in m.to_dict("records"):
        a = tuple(r.get(f"{k}_{prev_label}", np.nan) for k in ("estimate", "lo", "hi"))
        b = tuple(r.get(f"{k}_{label}", np.nan) for k in ("estimate", "lo", "hi"))
        if r["rule"] == "network":
            pa, pb = r.get(f"position_{prev_label}"), r.get(f"position_{label}")
            ok = isinstance(pa, str) and isinstance(pb, str) and "undefined" not in (pa, pb)
            flag = {
                "material": (pa != pb) if ok else None,
                "reason": ("band position changed" if pa != pb else "no material change")
                if ok
                else "not estimable",
            }
        else:
            flag = an.material_change(a, b)
        rows.append(r | flag)
    return pd.DataFrame(rows)


def previous_label(target: Path, label: str) -> str | None:
    """The latest earlier label the run log records in this folder (provisional before
    validated before frozen), whose folder exists."""
    done = {
        e.get("label") for e in read_log(target / RUN_LOG) if e.get("stage") == INSTITUTION_STAGE
    }
    earlier = [x for x in LABELS[: LABELS.index(label)] if x in done]
    for x in reversed(earlier):
        if (target / f"institutions_{x}" / "summary_quantities.csv").exists():
            return x
    return None


def protocol_record(cfg: dict, nsettings: Any, gsettings: Any) -> dict[str, Any]:
    """The protocol block's sha256 and each item's status (the acceptance overrides a proposed
    item's own status: every item reads decided once the block is accepted). The free text of
    accepted_by is kept out of the outputs (it names a person)."""
    il = cfg["institution_level"]
    block_sha = hashlib.sha256(json.dumps(il, sort_keys=True, default=str).encode()).hexdigest()
    statuses = dict(nsettings.statuses) | dict(gsettings.statuses)
    accepted = bool(nsettings.accepted and gsettings.accepted)
    # an item the integrator specified before results (the s08 patterns) keeps its own status
    effective = {
        k: v
        if v.startswith(("decided", "specified")) or not accepted
        else "decided (accepted 28 Nov 2026)"
        for k, v in sorted(statuses.items())
    }
    return {
        "block": "institution_level",
        "sha256": block_sha,
        "status": il.get("status"),
        "accepted": accepted,
        "accepted_by": "filled (see the protocol)" if il.get("accepted_by") else None,
        "acceptance_keys": sorted(il.get("acceptance") or {}),
        "items_status_as_written": dict(sorted(statuses.items())),
        "items_status_effective": effective,
        "every_item_decided": all(
            v.startswith(("decided", "specified")) for v in effective.values()
        ),
    }


def read_graphs(paths: dict[str, Path]) -> dict[str, Any]:
    """The submitted graphs from 2016 by period label (institutions_2024_2024 -> 2024-2024)."""
    import networkx as nx

    out = {}
    for key, path in paths.items():
        if key.startswith("graph:"):
            label = path.stem.removeprefix("institutions_").replace("_", "-")
            out[label] = nx.read_graphml(path)
    return out


def run_institutions(
    root: Path,
    analysis: Path,
    label: str,
    out: Path | None = None,
    workers: int = 8,
    n_samples: int | None = None,
    check_clean: bool = True,
    settings_override: dict[str, Any] | None = None,
    progress: bool = False,
) -> Path:
    """Run the institution-level stage once under a label and write it once; returns its folder.
    out: a scratch folder (tests and dry runs) outside the project and the input root; then the
    clean-tree check is skipped, n_samples may cut the institution-level samples and bootstraps
    (never the domain steps', which must equal the audited stage), and nothing is made
    read-only."""
    if label not in LABELS:
        raise GuardError(f"Unknown label {label!r}; use one of {LABELS}.")
    clock = Stage(progress)
    cfg = yaml.safe_load(analysis.read_text())
    target, scratch = institution_target(root, cfg, out)
    if not scratch and (n_samples is not None or settings_override):
        raise GuardError("Fewer samples and overrides are for a scratch run (--out) only.")
    if check_clean and not scratch:
        draw = load("l7_draw_final")
        draw.require_clean("the institution-level stage")
    if cfg.get("status") != "committed_before_results":
        raise GuardError("The analysis protocol is not marked committed_before_results.")
    il = cfg.get("institution_level") or {}
    acceptance = il.get("acceptance") or {}
    missing_acc = [k for k in ACCEPTANCE_KEYS if k not in acceptance]
    settings = settings_from_protocol(cfg)
    if settings_override:
        settings = replace(settings, **settings_override)
    nsettings = nw.network_settings(cfg)
    gsettings = gf.geofund_settings(cfg)
    isettings = an.institution_level_settings(cfg)
    if not (nsettings.accepted and gsettings.accepted and isettings.accepted) or missing_acc:
        raise GuardError(
            "institution_level is not accepted (status decided_before_results, accepted_by "
            f"filled, the acceptance answers {ACCEPTANCE_KEYS}); missing: {missing_acc}."
        )
    n_boot_inst = nsettings.n_boot
    if n_samples is not None:
        n = int(n_samples)
        if n < 2:
            raise GuardError("n_samples must be at least 2.")
        nsettings = replace(nsettings, n_samples=n, n_repeats=n, n_boot=n)
        gsettings = replace(gsettings, n_boot=n)
        n_boot_inst = n
    final = target / f"institutions_{label}"
    partial = final.with_name(final.name + ".partial")
    if final.exists() or partial.exists():
        raise GuardError(f"{final} (or its .partial) exists: each label is written once.")
    log = target / RUN_LOG
    if any(e.get("stage") == INSTITUTION_STAGE and e.get("label") == label for e in read_log(log)):
        raise GuardError(f"{log} records an earlier {label} run: each label is written once.")

    paths = institution_inputs(root, cfg, label)
    missing = [str(p.relative_to(root)) for p in paths.values() if not p.exists()]
    if missing:
        raise GuardError(f"Inputs missing: {missing}.")
    domain_keys = list(input_paths(root, cfg))
    inputs = {str(paths[k].relative_to(root)): sha(paths[k]) for k in paths}
    domain_inputs = {
        str(paths[k].relative_to(root)): inputs[str(paths[k].relative_to(root))]
        for k in domain_keys
    }
    audited = check_audited_stage(root, cfg, domain_inputs)
    problems = check_l1_manifest(root, paths, settings.hand_check, cfg["cohort"])
    if problems:
        raise GuardError("The cohort is not the one L1 built and froze: " + "; ".join(problems))
    codes, guard = guarded_codes(paths, DOMAIN_SOURCE)
    if guard.get("overrides_applied") != audited["overrides_applied"]:
        raise GuardError("The codes do not carry the audited run's overrides.")
    tables_check = check_label_tables(root, paths)
    gate = check_gate(paths["l3_validation_score"], root) if label == "validated" else None
    if (
        label == "validated"
        and not protocol_record(cfg, nsettings, gsettings)["every_item_decided"]
    ):
        raise GuardError("The validated label needs every item of institution_level decided.")
    l10 = (
        check_l10(
            paths["l10_record"],
            {k: v for k, v in inputs.items() if not k.startswith("outputs_v2/l10")},
            root,
        )
        if label == "frozen"
        else None
    )
    clock.done("input checks")

    cohort = pd.read_parquet(paths["cohort"])
    occurrences = pd.read_parquet(paths["occurrences"], columns=["pmid", "string_id", "unit_id"])
    units = pd.read_parquet(paths["units"], columns=["unit_id", "unit_text"])
    institutions = pd.read_parquet(paths["institutions"])
    registry = pd.read_parquet(paths["local_registry"], columns=["local_id"])
    countries = pd.read_parquet(paths["countries"], columns=["unit_id", "country_code", "status"])
    funding = pd.read_parquet(paths["funding"])
    string_units = pd.read_parquet(
        paths["string_units"], columns=["string_id", "raw_string", "unit_id"]
    )
    removals = pd.read_parquet(paths["string_removals"], columns=["string_id", "rule"])
    dump = gf.read_dump(paths["ror_dump"].read_bytes())
    problems = check_joins(units, institutions, registry, countries, dump, funding, cohort)
    if problems:
        raise GuardError("The label tables do not join as required: " + "; ".join(problems))
    publications = pd.read_parquet(
        paths["submitted_publications"],
        columns=["pmid", "institutions", "period", "publication_year"],
    )
    graphs = read_graphs(paths)
    metrics_table = pd.read_csv(paths["metrics:global_network_metrics"])
    # the submitted graphs must equal their rebuild before anything is computed (spec section 8;
    # run_network checks it again before its own steps)
    rebuild = nw.require_rebuild(graphs, nw.rebuild_submitted(publications, list(graphs)))
    clock.done("read inputs and the rebuild check")

    dom, summary = run_all(cohort, occurrences, codes, settings)
    if not dom["a6_size/trend.json"]["main_fit_converged"]:
        raise GuardError("The main A6 fit did not converge; nothing is written.")
    out_all, compared = compare_domain(dom, audited)
    clock.done("domain steps (equal to the audited stage)")

    c = an.prepare_cohort(cohort, settings.max_year)
    occ = an.occurrence_table(occurrences, codes, c)
    periods = dom["a1_a2_counts/periods.csv"]
    strata = gf.funding_strata(funding, cohort)
    maps = {"main": nw.node_map(institutions, "main")}
    for v in ("s03_parent", "s06_ror_only"):
        maps[v] = nw.node_map(institutions, v)
    pn, per_pub_net = nw.publication_nodes(occurrences, maps["main"], cohort)
    k = per_pub_net.set_index("pmid")["k"]
    pubs = an.publication_table(c, occ, n_institutions=k)
    for rel, obj in an.a6_with_institutions(pubs, settings, settings.primary).items():
        out_all[f"a6_size/{rel}"] = obj
    if not out_all["a6_size/trend.json"]["main_fit_converged"]:
        raise GuardError(
            "The A6 fit with the institutions term did not converge; nothing is written."
        )
    clock.done("A6 institutions term")

    types = gf.unit_types(institutions, dump)
    healthcare = types.loc[types["healthcare_not_education"], "unit_id"]
    registry_types = {
        u: frozenset(t.split("|")) if t else frozenset()
        for u, t in zip(types["unit_id"], types["types"], strict=True)
    }
    l7a = load("l7a_anchor")
    cw = replace(
        l7a.Crosswalk.from_settings(yaml.safe_load(paths["crosswalk"].read_text())),
        registry_applied=True,
    )
    text = units.set_index("unit_id")["unit_text"]
    v1 = an.v1_unit_labels(codes, text, registry_types, cw.collapse, isettings)
    main_dom = {
        "trend.json": dom["a6_size/trend.json"],
        "span_by_year.csv": dom["a5_span/span_by_year.csv"],
    }
    deferred, deferred_rows = an.deferred_domain_sensitivities(
        cohort, occurrences, codes, settings, isettings, healthcare, v1, main=main_dom
    )
    out_all |= deferred
    out_all["a11_sensitivity/summary_deferred.csv"] = pd.DataFrame(deferred_rows)
    del text, units
    clock.done("s05 and s08")

    # The funding strata's windows and m (a10 size_matching, by the a2 rule), fixed before any
    # draw: a2 m_rule writes every family's m, the strata's included, to windows.csv first.
    wins = nw.window_list(periods, tuple(settings.primary))
    drop = {int(p) for p in settings.large_record_pmids}
    pubs_v = {
        "main": (pn, per_pub_net),
        "s02": (pn.loc[~pn["pmid"].isin(drop)], per_pub_net.loc[~per_pub_net["pmid"].isin(drop)]),
    }
    a10_win, m_of, a10_keys = a10_plan(pubs_v, strata, wins, nsettings)
    strata_rows = a10_window_rows(a10_win, m_of, nsettings)

    partial.mkdir(parents=True)
    written_early: dict[str, str] = {}
    windows_table: list[pd.DataFrame] = []

    def on_windows(frame: pd.DataFrame) -> None:
        rel = "a2_structure/windows.csv"
        table = windows_with_strata(frame, strata_rows)
        path = partial / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encode(rel, table))
        windows_table.append(table)
        written_early[rel] = datetime.now(UTC).isoformat(timespec="seconds")

    submitted = {
        "publications": publications,
        "graphs": graphs,
        "string_units": string_units,
        "metrics_table": metrics_table,
    }
    net = nw.run_network(
        cohort,
        occurrences,
        codes,
        institutions,
        periods,
        settings,
        nsettings,
        strata=strata,
        workers=workers,
        submitted=submitted,
        on_windows=on_windows,
    )
    network_times = net.pop("run_times.json")
    if len(windows_table) != 1:
        raise GuardError(
            "network_v2_1 did not hand over a2_structure/windows.csv before its draws."
        )
    net["a2_structure/windows.csv"] = windows_table[0]
    out_all |= net
    del graphs, publications
    clock.done("network steps (A2, A3, A4, A7, A13, s01-s03, s06, s07)")

    o_net = occ.loc[:, ["pmid", "unit_id", "year", "in_network_series"]]
    upt = nw.unit_pair_table(o_net, maps["main"], codes)
    out_all["a13_within_between/within_between_trend.json"] = an.within_between_trends(
        upt, tuple(settings.primary), isettings.trend_seed, n_boot_inst
    )
    elig = an.eligible(pubs, settings.primary, settings.eligible_rule)
    pooled = f"{settings.primary[0]}-{settings.primary[1]}"
    wins_df = pd.concat(
        [
            periods[["period", "start_year", "end_year"]],
            pd.DataFrame(
                [
                    {
                        "period": pooled,
                        "start_year": settings.primary[0],
                        "end_year": settings.primary[1],
                    }
                ]
            ),
        ],
        ignore_index=True,
    )
    specs = {
        "paper": mx.paper_spec_from_settings(settings, n_samples),
        "unit": mx.unit_spec_from_settings(settings, n_samples),
        "block": mx.block_spec_from_settings(settings, isettings, n_samples),
    }
    crosswalk_codes = yaml.safe_load(paths["crosswalk"].read_text())["crosswalk"]["codes"]
    hub_groups = {
        f"group_{isettings.hub_group}": (isettings.hub_group, isettings.hub_codes),
        "v1_General_Clinical_Medicine": (
            "General_Clinical_Medicine",
            mx.v1_group_codes(crosswalk_codes, "General_Clinical_Medicine"),
        ),
    }
    jobs = reference_jobs(occ, elig, wins_df, maps, specs, hub_groups)
    a10_tasks = a10_draw_tasks(a10_win, m_of, a10_keys, nsettings)
    tasks = [(fn, args) for _n, fn, args in jobs] + a10_tasks
    cost = [_job_cost(fn, args) for fn, args in tasks]

    def show(done: int, total: int) -> None:
        if progress and (done == total or done % 10 == 0):
            print(f"    A5 references and A10 draws: {done}/{total}", flush=True)

    results = mx.run_pool(tasks, workers, cost, show)
    refs, a10_draws = results[: len(jobs)], dict(zip(a10_keys, results[len(jobs) :], strict=True))
    periods_labels = [str(p) for p in periods["period"]]
    ref_tables = reference_tables(
        jobs, refs, specs, hub_groups, periods_labels, pooled, isettings.hub_min_periods
    )
    n_checked = check_reference_observed(ref_tables, out_all["a5_mixing/pair_counts_by_window.csv"])
    out_all |= ref_tables
    out_all |= a10_tables(a10_win, m_of, a10_draws, nsettings)
    clock.done("A5 references, hub test and A10 strata")

    pc = gf.publication_countries(occurrences, countries, cohort)
    per_pub, per_inst = stratum_inputs(a10_win, strata, per_pub_net, pubs, upt, pc)
    geo = gf.run_geofund(
        cohort,
        occurrences,
        codes,
        institutions,
        countries,
        funding,
        removals,
        dump,
        periods,
        settings,
        gsettings,
        per_pub=per_pub,
        per_inst=per_inst,
    )
    clash = sorted(set(geo) & set(out_all))
    if clash:
        raise GuardError(f"Two steps write the same output: {clash}.")
    out_all |= geo
    cov = geo["a9_geography/corresponding_author_coverage.json"]
    out_all["a11_sensitivity/s12_corresponding_author/not_run.json"] = {
        "sensitivity": "s12_corresponding_author",
        "runs": False,
        "reason": gsettings.s12_decision,
        "coverage": cov,
    }
    clock.done("A9, A10 and missingness by group")

    out_all["a11_sensitivity/network_material_change.csv"] = network_material_change(out_all)
    quantities = summary_quantities(out_all)
    out_all["summary_quantities.csv"] = quantities
    prev = previous_label(target, label)
    comparison = None
    if prev is not None:
        prev_dir = target / f"institutions_{prev}"
        prev_q = pd.read_csv(prev_dir / "summary_quantities.csv")
        out_all[f"comparison_with_{prev}.csv"] = compare_labels(prev_q, quantities, prev, label)
        prev_inputs = (
            json.loads((prev_dir / "MANIFEST.json").read_text()).get("inputs_sha256") or {}
        )
        out_all[f"comparison_with_{prev}_inputs.csv"] = pd.DataFrame(
            [
                {
                    "input": k,
                    f"sha256_{prev}": prev_inputs.get(k),
                    f"sha256_{label}": inputs.get(k),
                    "changed": prev_inputs.get(k) != inputs.get(k),
                }
                for k in sorted(set(prev_inputs) | set(inputs))
            ]
        )
        comparison = {
            "previous_label": prev,
            "previous_manifest_sha256": sha(prev_dir / "MANIFEST.json"),
        }
    clock.done("summaries and comparison")

    outputs = write_encoded(out_all, partial, skip=tuple(written_early))
    me = Path(__file__).resolve()
    modules = {m: sha(ROOT / m) for m in INSTITUTION_MODULES if (ROOT / m).exists()}
    modules[str(me.relative_to(ROOT))] = sha(me)
    manifest = {
        "stage": INSTITUTION_STAGE,
        "label": label,
        "label_meaning": SCRATCH_LABEL + "; " + LABEL_MEANING[label]
        if scratch
        else LABEL_MEANING[label],
        "scratch": scratch,
        "n_samples_override": n_samples,
        "workers": workers,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "script": str(me.relative_to(ROOT)),
        "commit": git("rev-parse", "HEAD"),
        "uncommitted_under_checked_paths": bool(
            git("status", "--porcelain", "--", "scripts/revision", "config", "src")
        ),
        "analysis_protocol": {
            "path": str(analysis.relative_to(root))
            if analysis.is_relative_to(root)
            else str(analysis),
            "sha256": sha(analysis),
            "status": cfg.get("status"),
        },
        "protocol_block": protocol_record(cfg, nsettings, gsettings),
        "inputs_sha256": inputs,
        "guards": guard
        | {
            "audited_stage": {k: v for k, v in audited.items() if k != "outputs_sha256"},
            "domain_outputs_equal_audited": sorted(compared),
            "label_tables": tables_check,
            "joins": (
                "one row per unit in the institution and country tables; every ROR ID and top "
                "parent in the dump; every local ID in the registry; funding PMIDs equal the "
                "cohort's"
            ),
            "submitted_rebuild": {
                "text": (
                    "the five submitted graphs equal their rebuild from publications.parquet "
                    "(a13_within_between/submitted_rebuild_check.json), checked before anything "
                    "was computed"
                ),
                "periods": sorted(rebuild),
            },
            "submitted_table": (
                "s07 as submitted reproduces outputs/tables/global_network_metrics.csv"
            ),
            "paper_level_observed": (
                f"{n_checked} pair rows equal a5_mixing/pair_counts_by_window.csv"
            ),
            "a2_windows_written_before_draws": written_early,
        },
        "l3_gate": gate,
        "l10": l10,
        "seeds": {
            "a6_bootstrap": settings.seed,
            "paper_level": specs["paper"].seed,
            "unit_level": specs["unit"].seed,
            "block_reference": specs["block"].seed,
            "subsampling": nsettings.subsample_seed,
            "institution_null": nsettings.null_seed,
            "k2_rows_check": nsettings.k2_seed,
            "network_bootstrap": nsettings.network_bootstrap_seed,
            "geofund_bootstrap": gsettings.geofund_seed,
        },
        "samples": {
            "null": nsettings.n_samples,
            "subsample_repeats": nsettings.n_repeats,
            "bootstrap": n_boot_inst,
            "permutations": specs["paper"].n_permutations,
            "a6_bootstrap": settings.n_boot,
        },
        "settings": {
            "network": _json_safe(nsettings.__dict__ | {"statuses": None}),
            "institution_level": _json_safe(isettings.__dict__),
            "geofund": _json_safe({k: v for k, v in gsettings.__dict__.items() if k != "statuses"}),
        },
        "versions": load("l7_draw_final").versions()
        | _more_versions()
        | {"networkx": __import__("networkx").__version__},
        "modules_sha256": modules,
        "run_times_seconds": clock.times | {"network_steps": network_times},
        "comparison": comparison,
        "outputs_sha256": outputs,
        "not_reproducible": [
            "a4_null/chains_by_window.csv (column seconds)",
            "MANIFEST.json run_times_seconds",
        ],
        "summary": _json_safe(summary) | {"n_outputs": len(outputs)},
    }
    (partial / "MANIFEST.json").write_text(json.dumps(_json_safe(manifest), indent=2) + "\n")
    partial.rename(final)
    if not scratch:
        make_read_only(final)
    append_log(
        log,
        {
            "at": manifest["created_at"],
            "stage": INSTITUTION_STAGE,
            "label": label,
            "scratch": scratch,
            "folder": str(final),
            "commit": manifest["commit"],
            "analysis_protocol_sha256": manifest["analysis_protocol"]["sha256"],
            "manifest_sha256": sha(final / "MANIFEST.json"),
        },
    )
    return final


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stage", choices=(*STAGES, INSTITUTION_STAGE), default="interim")
    ap.add_argument("--label", choices=LABELS, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--n-samples", type=int, default=None)
    args = ap.parse_args()
    try:
        if args.stage == INSTITUTION_STAGE:
            if args.label is None:
                raise GuardError("--stage institutions needs --label provisional|validated|frozen.")
            t0 = time.perf_counter()
            final = run_institutions(
                ROOT,
                ANALYSIS,
                args.label,
                out=args.out,
                workers=args.workers,
                n_samples=args.n_samples,
                progress=True,
            )
            man = json.loads((final / "MANIFEST.json").read_text())
            n_out = len(man["outputs_sha256"])
            took = time.perf_counter() - t0
            print(f"Wrote {final} ({args.label}; {n_out} outputs) in {took:.0f} s")
            return
        if args.label or args.out or args.n_samples:
            raise GuardError("--label, --out and --n-samples are for --stage institutions.")
        final = run(ROOT, ANALYSIS, args.stage)
    except GuardError as e:
        sys.exit(f"Stopping: {e}")
    summary = json.loads((final / "MANIFEST.json").read_text())["summary"]
    print(f"Wrote {final.relative_to(ROOT)} ({args.stage})")
    for k, v in summary.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
