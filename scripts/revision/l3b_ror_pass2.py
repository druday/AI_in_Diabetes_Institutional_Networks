"""Plan step L3, after the first ROR round: the automatic second ROR pass on organization segments.

Settings: config/institutions_l3b_v2_1.yaml, block second_pass (decided by Uday, 27 Nov 2026,
with its refinements (a) to (d), decided at 14:00 CST that day before any second-pass request),
and the first round's API settings in config/institutions_v2_1.yaml (endpoint, strategy, rate
limit, retries, timeouts, archive rules, release; read, never changed). The rules are in
src/ai_diabetology/ror_pass2.py. Every subcommand stops unless both files read `status: decided`
and the second_pass block is one this code honors (load_settings: the acceptance rule, the
English sub-unit phrases, the other-language phrases of refinement (a) equal to
ror_pass2.SUBUNIT_PHRASES_OTHER_LANGUAGES, the group rule (b), the country reading (c) naming
geography_v2.site_names_country and the multi_site rule, and the full-set check (d): verdicts,
strata, per_stratum, seed, threshold and below_threshold); every write-once subcommand stops
unless everything under scripts/revision, config and src is committed. Only `match` goes online
(the ROR affiliation endpoint); it runs in Uday's terminal.

Subcommands:
    match --set S         S is pilot or all. Input: the first round's table
                          data/labels_v2/ror/matches_S.parquet, checked against its manifest
                          outputs_v2/l3_ror/match_S_manifest.json (and the unit table against the
                          one it was matched from); its rows with status other than matched.
                          Before the first request it writes outputs_v2/l3_ror/
                          match_pass2_S_run_start.json (read-only): the hashes of the settings
                          (second_pass block and the first round's API settings), the input
                          table, the unit table, the units, this script and the modules it runs,
                          and the country tables. A resume refuses if any differs. Requests go
                          one at a time, unit by unit, left to right over the organization
                          segments; identical queries share one request. Every attempt goes to
                          data/labels_v2/ror/archive_pass2_S.jsonl (append-only, its own archive;
                          each line carries the run-start id; never the client ID). Then the
                          parent and successor records the walks of rules r3 and r4 need.
                          For set all it first checks the pilot gate (gate below): it must
                          read accept, for the pilot's judge items as written and the rules as
                          judged. Units a first-round answer without a chosen item already
                          covers (the only query is the text it sent) are not sent again.
                          Resumable: a re-run sends only what has no final answer yet. When every
                          unit has an answer and no request failed, writes (each under a .partial
                          name, renamed, read-only):
                            data/labels_v2/ror/matches_pass2_S.parquet  the first round's columns
                                plus segment_query and country_check; accepted rows have status
                                matched and source second_pass
                            data/labels_v2/ror/pass2_details_S.parquet  per unit: segments, their
                                kinds, queries, every segment tried with its answer, the chosen
                                ID, the country check, why not accepted
                            data/labels_v2/ror/unmatched_after_pass2_S.txt  the units still
                                without a match (input to l3c_websearch.py prepare --input)
                            outputs_v2/l3_ror/match_pass2_S_manifest.json  last; marks it done
                          --accept-errors writes the tables although some units have status error
                          or a problem; the manifest lists them.
    match --set S --dry-run [--show N] [--out DIR] [--config FILE] [--every-unit]
                          no request, no client: plans every input unit (segments, kinds,
                          queries, the site's country) and prints the queries of the first N
                          units and the counts. --out writes the plan there (scratch); --config
                          reads the settings from FILE (scratch only); --every-unit plans every
                          unit of the unit table instead of the first round's unmatched units (an
                          upper bound, before the first round has finished).
    report --set S        once per set. Re-checks every hash the pass-2 manifest recorded, then
                          writes outputs_v2/l3_ror/pass2_S_report.md (last), pass2_S_report.json
                          and CSVs: accepted and still unmatched, by sample, status, reason,
                          period of first publication, the site's country, common or rare,
                          segment rank, record type and risk flag; units sent beside units in;
                          the first round and the second pass
                          together; for the pilot, the AI check's verdicts beside the accepted
                          units (not a precision measure: that is the blind judge's).
    judge-items --set pilot
                          once. outputs_v2/l3_ror/pass2_pilot_judge_items.json: every accepted
                          pilot match, in unit order, shown as the full set's items are (the unit
                          text and the matched record's name, country, city, types and parent
                          names; nothing of the segment, query or method: settings
                          second_pass.pilot, "blind to the method"), for the blind Opus reader the
                          main session runs (judge_model in the settings); then its manifest
                          (last).
    gate --set pilot --verdicts FILE --decision accept|reject
    gate --set pilot --reader-a A --reader-b B --settling C --decision accept|reject
                          once, and only on the first author's decision (settings
                          second_pass.pilot: "the full second pass runs only if Uday accepts the
                          judged precision"). Either FILE, the blind judge's final verdicts, or
                          the two-reader form of the full-set check (A, B, C as for check below:
                          the final verdict is the readers' when they agree, else the settling
                          one). Every verdict CSV has the columns item, unit_id, verdict (one row
                          per pilot item, verdicts from the settings' list). Writes
                          outputs_v2/l3_ror/pass2_pilot_gate.json: the judged precision with its
                          Wilson 95% interval, the decision, the verdict files' hashes (and, for
                          two readers, their agreement), and the pilot's rules (settings,
                          ror_pass2.py, country tables, unit table hashes). It refuses judge
                          items other than every accepted pilot match as the tables give them
                          (re-derived), and rules changed since the pilot ran. match --set all
                          refuses unless the gate reads accept, its items are the pilot's judge
                          items as written, and the rules are still the pilot's.
    judge-items --set all [--per-stratum 40 --seed 20261233]
                          once, after match --set all (refinement (d), full_set_check): a seeded
                          sample of up to per_stratum accepted matches per stratum, the strata in
                          the settings' order (the details table's risk_flags: subunit_tail,
                          generic_segment, corporate, non_english_lead, center_first,
                          key_laboratory, later_segment, and none for a match without a flag); a
                          unit is drawn once, in the first stratum that draws it. per_stratum, seed
                          and strata come from the settings; command-line values that differ are
                          refused. outputs_v2/l3_ror/pass2_all_judge_items.json shows each item's
                          unit text and matched record (name, country, city, types, parent names)
                          and nothing of the segment, query, risk flags or method (blind); its
                          manifest records each item's draw stratum and, per stratum, the accepted
                          matches, the pool left after earlier strata, the units drawn for it and
                          the drawn units holding it (inclusion counts).
                          The gate and the check re-derive the items (judge_draw) and refuse a
                          file or manifest that differs (an item dropped, added, reordered or
                          edited; other draw strata or inclusion counts).
    check --set all --reader-a A --reader-b B --settling C
                          once, after the two blind readers (A, B: item, unit_id, verdict, one row
                          per drawn item each) and the third reading settling their disagreements
                          (C: the same columns, one row for each item A and B disagree on, and
                          only those; header only when they agree throughout). The final verdict
                          is A's when A and B agree, else C's. Per stratum: judged correct /
                          judged (unsure counts as not correct; an item counts in every stratum
                          its unit holds) with its Wilson 95% interval; a stratum meets the
                          threshold (0.90) when that share is at least the threshold. An accepted
                          unit is kept only if every one of its strata (the details table's
                          risk_flags, none when empty) meets it; every other accepted unit gets
                          status rejected_by_check. The report also gives, for comparison and
                          not applied, the share over the items drawn for each stratum alone.
                          The items must be the seeded draw (re-derived before any verdict is
                          read). Writes, once (the manifest last):
                            data/labels_v2/ror/matches_pass2_all_checked.parquet  the columns of
                                matches_pass2_all.parquet plus check_stratum_result ("stratum:
                                pass|fail" for each stratum of an accepted unit; "" otherwise);
                                rejected rows have status rejected_by_check and unmatched true,
                                their record fields kept for the record (affiliation_status too:
                                it records the affiliation answer, matched)
                            data/labels_v2/ror/websearch_input_all.txt  every input unit without
                                an accepted match after the check (input to l3c_websearch.py
                                prepare --set all --input)
                            outputs_v2/l3_ror/pass2_all_check_report.md, .csv (per stratum),
                                .json, and pass2_all_check_items.csv (per item)
                            outputs_v2/l3_ror/pass2_all_check_manifest.json  input sha256s,
                                settings hash, commit, the outputs' sha256s
                          l3c_websearch.py assemble --set all then takes --second
                          data/labels_v2/ror/matches_pass2_all_checked.parquet --second-manifest
                          outputs_v2/l3_ror/pass2_all_check_manifest.json (the manifest holds the
                          checked table's sha256, as assemble's check requires), not the
                          unchecked matches_pass2_all.parquet. assemble's check (l3c_websearch.py
                          check_second) cannot tell them apart: it accepts any table whose sha256
                          is among a manifest's values, and the unchecked table passes with its
                          own manifest and with this one (which records it as an input).

--out DIR (report, judge-items, gate, check, match --dry-run) is the scratch mode: outputs go
under DIR, which must lie outside the project's tree; the clean-tree and write-once checks are
skipped and nothing is made read-only. Inputs are the real ones.

Usage:
    PY=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3
    $PY scripts/revision/l3b_ror_pass2.py match --set pilot --dry-run --show 20
    $PY scripts/revision/l3b_ror_pass2.py match --set pilot        # online; resumable
    $PY scripts/revision/l3b_ror_pass2.py report --set pilot
    $PY scripts/revision/l3b_ror_pass2.py judge-items --set pilot
    # blind judge (main session), then on the first author's decision:
    $PY scripts/revision/l3b_ror_pass2.py gate --set pilot --verdicts FILE --decision accept
    $PY scripts/revision/l3b_ror_pass2.py match --set all            # online; resumable
    $PY scripts/revision/l3b_ror_pass2.py report --set all
    $PY scripts/revision/l3b_ror_pass2.py judge-items --set all
    # two blind Opus readers and the settling reading (main session), then:
    $PY scripts/revision/l3b_ror_pass2.py check --set all --reader-a A --reader-b B --settling C
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import geography_v2 as geo  # noqa: E402
from ai_diabetology import ror  # noqa: E402
from ai_diabetology import ror_pass2 as rp  # noqa: E402


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


L3 = _load_script("l3_ror")  # the first round's client factory and report helpers

L3B_CONFIG = ROOT / "config/institutions_l3b_v2_1.yaml"
ROR_CONFIG = ROOT / "config/institutions_v2_1.yaml"
UNITS = ROOT / "data/labels_v2/units.parquet"
ROR_DIR = ROOT / "data/labels_v2/ror"
RECORDS = ROOT / "outputs_v2/l3_ror"
PILOT_DRAW = ROR_DIR / "pilot_draw.parquet"
PILOT_MANIFEST = RECORDS / "pilot_draw_manifest.json"
VERDICTS = RECORDS / "pilot_ai_check/verdicts.csv"
CLEAN_PATHS = ("scripts/revision", "config", "src")
SETS = ("pilot", "all")
MAX_RECORD_ROUNDS = 25
API_KEYS = ("registry", "acceptance", "rate_limit", "retries", "timeouts", "archive", "release")
ACCEPTANCE = "chosen_only and country_agrees"
VERDICT_OPTIONS = ["correct", "wrong_level", "wrong_institution", "unsure"]
REPORT_TABLES = (
    "overall",
    "by_status",
    "by_why",
    "by_period",
    "by_country",
    "common_vs_rare",
    "by_segment_rank",
    "by_type",
    "by_risk",
    "combined",
)
MARKER = ".l3b_ror_pass2_scratch"
GATE_NAME = "pass2_pilot_gate.json"
STRATA = (*rp.RISK_FLAGS, "none")
REJECTED = "rejected_by_check"  # the checked table's status of an accepted match its check rejects
# Refinements (second_pass.refinements, decided 27 Nov 2026): the keys this code needs and the
# words of the decided texts it implements (whitespace aside), so an edited text is refused.
REFINEMENT_KEYS = ("decided_by", "subunit_phrases_other_languages", "group_rule",
                   "country_check_reading", "full_set_check")
GROUP_RULE_WORDS = ("last word is Group", "opens with Group of, for, on or in",
                    "is a sub-unit phrase", "unless it also holds an organization term",
                    "other than the word group itself")
COUNTRY_READING_WORDS = ("the country of the site the address ends with", rp.COUNTRY_CHECK,
                         "a country name or code, a postal code, or a state or province",
                         "a city alone does not count",
                         "other countries the text names do not count",
                         "two sites in different countries", "multi_site",
                         "is not sent and goes to the web search")
FULL_SET_KEYS = ("reader_model", "readers", "verdicts", "strata", "per_stratum", "seed",
                 "threshold", "below_threshold")
BELOW_THRESHOLD_WORDS = ("every accepted second-pass match in that stratum is not accepted",
                         "go to the web search",
                         "kept only if every one of its strata meets the threshold")
# what the pilot's judged precision speaks for; match --set all needs these unchanged
RULE_PINS = ("settings_sha256", "rules_module_sha256", "country_tables_sha256",
             "units_table_sha256")


# --------------------------------------------------------------------------------------
# Plumbing (the patterns of l3_ror.py)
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


def rel(path: Path) -> str:
    path = Path(path).resolve()
    root = ROOT.resolve()
    return str(path.relative_to(root)) if path.is_relative_to(root) else str(path)


def versions() -> dict[str, str]:
    return {
        "python": sys.version.split()[0],
        "httpx": httpx.__version__,
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "pyyaml": yaml.__version__,
    }


WILSON_Z = 1.959963984540054  # the 97.5th percentile of the standard normal


def wilson95(k: int, n: int) -> tuple[float, float]:
    """Wilson 95% interval of k / n, clipped to [0, 1] and exact at k = 0 and k = n (as
    analysis_v2_1.wilson_clipped, which the first round's report uses). Kept here so that the
    intervals this script writes depend only on code its manifests hash; (nan, nan) when n is
    0."""
    k, n = int(k), int(n)
    if not n:
        return float("nan"), float("nan")
    p = k / n
    denom = 1 + WILSON_Z**2 / n
    centre = (p + WILSON_Z**2 / (2 * n)) / denom
    half = WILSON_Z * (p * (1 - p) / n + WILSON_Z**2 / (4 * n * n)) ** 0.5 / denom
    lo, hi = min(max(centre - half, 0.0), 1.0), min(max(centre + half, 0.0), 1.0)
    return (0.0 if k == 0 else lo), (1.0 if k == n else hi)


def read_only(*paths: Path) -> None:
    for p in paths:
        if p.exists():
            p.chmod(0o444)


def partial(path: Path) -> Path:
    return path.with_name(path.name + ".partial")


def publish(paths: list[Path], scratch: bool = False) -> None:
    """Rename each written .partial file into place in the order given (the file that marks the
    step done goes last), read-only unless in scratch mode."""
    if not scratch:
        for f in paths:
            read_only(partial(f))
    for f in paths:
        os.replace(partial(f), f)


def scratch_dir(out: Path | None) -> Path | None:
    """The scratch folder, outside the project's tree, made if missing; a folder that holds files
    must be one this mode made (it carries the marker)."""
    if out is None:
        return None
    out = Path(out).resolve()
    if out.is_relative_to(ROOT.resolve()):
        sys.exit("--out must lie outside the project's tree. Stopping.")
    if out.exists() and any(out.iterdir()) and not (out / MARKER).exists():
        sys.exit(f"{out} holds files this mode did not write. Use an empty folder. Stopping.")
    out.mkdir(parents=True, exist_ok=True)
    (out / MARKER).write_text("scratch output of l3b_ror_pass2.py\n")
    return out


# --------------------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------------------


def read_yaml(path: Path) -> dict[str, Any]:
    try:
        cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f" at line {mark.line + 1}" if mark is not None else ""
        sys.exit(
            f"{Path(path).name} does not parse as YAML{where} "
            f"({getattr(e, 'problem', None) or e}). Stopping."
        )
    if not isinstance(cfg, dict) or cfg.get("status") != "decided":
        got = cfg.get("status") if isinstance(cfg, dict) else None
        sys.exit(f"{Path(path).name} reads status: {got}. The settings must be decided. Stopping.")
    return cfg


def load_settings(
    l3b_path: Path | None = None, ror_path: Path | None = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The second_pass block and the first round's config, after checking that the block is one
    this code honors: its acceptance rule, its sub-unit phrases, its archive name."""
    l3b = read_yaml(L3B_CONFIG if l3b_path is None else l3b_path)
    sp = l3b.get("second_pass")
    if not isinstance(sp, dict):
        sys.exit("The settings have no second_pass block. Stopping.")
    missing = [k for k in ("organization_terms", "segments", "acceptance", "api") if k not in sp]
    if missing:
        sys.exit(f"The second_pass block lacks {missing}. Stopping.")
    if str(sp["acceptance"]).strip() != ACCEPTANCE:
        sys.exit(f"second_pass.acceptance reads {sp['acceptance']!r}; this code applies "
                 f"{ACCEPTANCE!r}. Stopping.")
    try:
        phrases = rp.settings_subunit_phrases(sp["segments"])
    except ValueError as e:
        sys.exit(f"second_pass.segments: {e} Stopping.")
    if phrases != rp.SUBUNIT_PHRASES:
        sys.exit(f"The settings' sub-unit phrases {phrases} are not the ones the code applies "
                 f"{rp.SUBUNIT_PHRASES}. Stopping.")
    if "archive_pass2_{set}.jsonl" not in " ".join(str(sp["api"]).split()):
        sys.exit("second_pass.api does not name the archive archive_pass2_{set}.jsonl. Stopping.")
    check_refinements(sp)
    rcfg = read_yaml(ROR_CONFIG if ror_path is None else ror_path)
    lost = [k for k in API_KEYS if k not in rcfg]
    if lost:
        sys.exit(f"The first round's config lacks {lost}. Stopping.")
    return sp, rcfg


def _flat(text: Any) -> str:
    return " ".join(str(text).split())


def check_refinements(sp: dict[str, Any]) -> None:
    """The refinements block is the one this code implements: (a) its other-language phrases
    are ror_pass2.SUBUNIT_PHRASES_OTHER_LANGUAGES, (b) its group rule, (c) its country reading
    names geography_v2.site_names_country and the multi_site rule, (d) its full-set check
    parses (full_set_settings)."""
    ref = sp.get("refinements")
    if not isinstance(ref, dict):
        sys.exit("The settings have no second_pass.refinements block. Stopping.")
    lost = [k for k in REFINEMENT_KEYS if k not in ref]
    if lost:
        sys.exit(f"second_pass.refinements lacks {lost}. Stopping.")
    try:
        other = rp.settings_other_language_phrases(ref["subunit_phrases_other_languages"])
    except ValueError as e:
        sys.exit(f"second_pass.refinements: {e} Stopping.")
    if other != rp.SUBUNIT_PHRASES_OTHER_LANGUAGES:
        sys.exit(f"The settings' sub-unit phrases in other languages {other} are not the ones the "
                 f"code applies {rp.SUBUNIT_PHRASES_OTHER_LANGUAGES}. Stopping.")
    for key, words in (("group_rule", GROUP_RULE_WORDS),
                       ("country_check_reading", COUNTRY_READING_WORDS)):
        text = _flat(ref[key])
        missing = [w for w in words if w not in text]
        if missing:
            sys.exit(f"second_pass.refinements.{key} does not read as the rule this code applies "
                     f"(missing {missing}). Stopping.")
    full_set_settings(sp)


def full_set_settings(sp: dict[str, Any]) -> dict[str, Any]:
    """Refinement (d), second_pass.refinements.full_set_check, as the code applies it: the
    readers' model, the verdicts (VERDICT_OPTIONS), the strata (the risk flags in the details
    table's order, then none: STRATA), per_stratum, seed, threshold and the below_threshold
    rule. Stops on any value the code does not honor."""
    fs = (sp.get("refinements") or {}).get("full_set_check")
    if not isinstance(fs, dict):
        sys.exit("The settings have no second_pass.refinements.full_set_check block. Stopping.")
    lost = [k for k in FULL_SET_KEYS if k not in fs]
    if lost:
        sys.exit(f"second_pass.refinements.full_set_check lacks {lost}. Stopping.")
    if list(fs["verdicts"] or []) != VERDICT_OPTIONS:
        sys.exit(f"full_set_check.verdicts {fs['verdicts']} are not the code's {VERDICT_OPTIONS}. "
                 "Stopping.")
    m = re.search(r"\(([^)]*)\)\s*and\s+none\s*$", _flat(fs["strata"]))
    strata = (*(s.strip() for s in m.group(1).split(",") if s.strip()), "none") if m else ()
    if strata != STRATA:
        sys.exit(f"full_set_check.strata {strata or fs['strata']!r} are not the code's risk flags "
                 f"and none {STRATA}. Stopping.")
    ints = {k: fs[k] for k in ("per_stratum", "seed")}
    if any(isinstance(v, bool) or not isinstance(v, int) for v in ints.values()) or (
        ints["per_stratum"] < 1
    ):
        sys.exit(f"full_set_check per_stratum and seed must be whole numbers ({ints}). Stopping.")
    thr = fs["threshold"]
    if isinstance(thr, bool) or not isinstance(thr, int | float) or not 0 < thr <= 1:
        sys.exit(f"full_set_check.threshold {thr!r} is not a share in (0, 1]. Stopping.")
    text = _flat(fs["below_threshold"])
    missing = [w for w in BELOW_THRESHOLD_WORDS if w not in text]
    if missing:
        sys.exit(f"full_set_check.below_threshold does not read as the rule this code applies "
                 f"(missing {missing}). Stopping.")
    return {
        "reader_model": str(fs["reader_model"]),
        "readers": _flat(fs["readers"]),
        "verdicts": list(fs["verdicts"]),
        "strata": list(strata),
        "per_stratum": int(ints["per_stratum"]),
        "seed": int(ints["seed"]),
        "threshold": float(thr),
        "below_threshold": text,
    }


def settings_of(sp: dict[str, Any], rcfg: dict[str, Any]) -> dict[str, Any]:
    """What the pass is pinned to: the second_pass block and the first round's API settings."""
    return {"second_pass": sp, "first_round_api": {k: rcfg[k] for k in API_KEYS}}


# --------------------------------------------------------------------------------------
# Paths and inputs
# --------------------------------------------------------------------------------------


def paths_for(set_name: str) -> dict[str, Path]:
    return {
        "first": ROR_DIR / f"matches_{set_name}.parquet",
        "first_manifest": RECORDS / f"match_{set_name}_manifest.json",
        "archive": ROR_DIR / f"archive_pass2_{set_name}.jsonl",
        "matches": ROR_DIR / f"matches_pass2_{set_name}.parquet",
        "details": ROR_DIR / f"pass2_details_{set_name}.parquet",
        "unmatched": ROR_DIR / f"unmatched_after_pass2_{set_name}.txt",
        "manifest": RECORDS / f"match_pass2_{set_name}_manifest.json",
        "run_start": RECORDS / f"match_pass2_{set_name}_run_start.json",
        "invocations": RECORDS / f"match_pass2_{set_name}_invocations.jsonl",
    }


def modules() -> list[Path]:
    """The code a request or a row depends on beyond this script."""
    src = Path(ror.__file__).parent
    return [
        Path(rp.__file__),
        Path(ror.__file__),
        src / "units_v2.py",
        Path(geo.__file__),
        Path(L3.__file__),
    ]


def load_first(set_name: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The first round's table for the set, after checking it is the one its manifest records
    and was matched from the current unit table."""
    p = paths_for(set_name)
    if not p["first_manifest"].exists():
        sys.exit(
            f"The first round's {set_name} table is not written yet ({rel(p['first_manifest'])} "
            "is missing). Run this after l3_ror.py match --set " + set_name + ". Stopping."
        )
    m = json.loads(p["first_manifest"].read_text())
    if m.get("set") != set_name or m.get("matches_sha256") != sha(p["first"]):
        sys.exit(f"{rel(p['first'])} is not the table its manifest records. Stopping.")
    if m.get("units_table_sha256") != sha(UNITS):
        sys.exit("The unit table differs from the one the first round matched. Stopping.")
    first = pd.read_parquet(p["first"])
    if first["unit_id"].duplicated().any():
        sys.exit("The first round's table holds a unit twice. Stopping.")
    check = {
        "path": rel(p["first"]),
        "sha256": sha(p["first"]),
        "manifest": rel(p["first_manifest"]),
        "manifest_sha256": sha(p["first_manifest"]),
        "units": len(first),
        "by_status": first["status"].value_counts().to_dict(),
    }
    return first, check


def input_units(first: pd.DataFrame) -> pd.DataFrame:
    """The units the first round left without an accepted match (status other than matched),
    with their text and key, in unit order."""
    ids = set(first.loc[first["status"].ne("matched"), "unit_id"])
    units = pd.read_parquet(UNITS, columns=["unit_id", "unit_text", "unit_key", "n_pubs"])
    units = units.loc[units["unit_id"].isin(ids)]
    if len(units) != len(ids):
        sys.exit("Some input units are not in the unit table. Stopping.")
    return units.sort_values("unit_id").reset_index(drop=True)


def lead_vocabulary(pattern) -> tuple[frozenset[str], dict[str, Any]]:
    """The known sub-unit names (ror_pass2.lead_vocabulary), from every unit of the unit table,
    so a unit's plan is the same in the pilot and the full set; with its size and hash."""
    texts = pd.read_parquet(UNITS, columns=["unit_text"])["unit_text"]
    leads = rp.lead_vocabulary(texts, pattern)
    blob = "\n".join(sorted(leads)).encode()
    return leads, {"n": len(leads), "min_units": rp.LEAD_MIN_UNITS,
                   "sha256": hashlib.sha256(blob).hexdigest()}


FIRST_ROUND_SKIP = ("unresolved", "no_candidates")  # a final answer without a chosen item


def make_plans(
    units: pd.DataFrame, sp: dict[str, Any], first: pd.DataFrame | None = None
) -> tuple[list[rp.UnitPlan], Any, dict[str, Any]]:
    """The plans, the term pattern and the lead vocabulary's record. With the first round's
    table, a unit whose first-round answer had no chosen item knows the text that round sent
    (the unit text, l3_ror.py), so a query equal to it is not sent again."""
    pattern = rp.term_pattern(sp["organization_terms"])
    leads, leads_rec = lead_vocabulary(pattern)
    status = {} if first is None else dict(zip(first["unit_id"], first["status"], strict=True))
    plans = [
        rp.plan_unit(
            uid, text, pattern, leads,
            first_round_query=text if status.get(uid) in FIRST_ROUND_SKIP else None,
        )
        for uid, text in zip(units["unit_id"], units["unit_text"], strict=True)
    ]
    return plans, pattern, leads_rec


# --------------------------------------------------------------------------------------
# Match
# --------------------------------------------------------------------------------------


def run_fingerprint(
    set_name: str,
    sp: dict[str, Any],
    rcfg: dict[str, Any],
    units: pd.DataFrame,
    first_sha: str,
    leads_rec: dict[str, Any],
) -> dict[str, Any]:
    ids = "\n".join(sorted(map(str, units["unit_id"]))).encode()
    return {
        "set": set_name,
        "settings_sha256": ror.settings_sha(settings_of(sp, rcfg)),
        "first_round_table_sha256": first_sha,
        "units_table_sha256": sha(UNITS),
        "unit_ids_sha256": hashlib.sha256(ids).hexdigest(),
        "script_sha256": sha(Path(__file__)),
        "modules_sha256": {f.name: sha(f) for f in modules()},
        "country_tables_sha256": geo.table_sha256(),
        "lead_vocabulary_sha256": leads_rec["sha256"],
    }


def rule_pins(sp: dict[str, Any], rcfg: dict[str, Any]) -> dict[str, str]:
    """What the pass's answers and acceptance depend on: settings, rules, country tables and
    the unit table (whose texts give the lead vocabulary)."""
    return {
        "settings_sha256": ror.settings_sha(settings_of(sp, rcfg)),
        "rules_module_sha256": sha(Path(rp.__file__)),
        "country_tables_sha256": geo.table_sha256(),
        "units_table_sha256": sha(UNITS),
    }


def check_gate(sp: dict[str, Any], rcfg: dict[str, Any]) -> dict[str, Any]:
    """The full set runs only once the first author accepted the blind judge's precision on the
    pilot (settings second_pass.pilot), for the items as written and the rules as judged."""
    gate = RECORDS / GATE_NAME
    if not gate.exists():
        sys.exit(
            "The full second pass runs only after the first author accepts the blind judge's "
            "precision on the pilot (second_pass.pilot). Run match, report and judge-items "
            f"--set pilot, the blind judge, then gate --set pilot; {rel(gate)} is missing. "
            "Stopping."
        )
    g = json.loads(gate.read_text())
    if g.get("decision") != "accept":
        sys.exit(f"{rel(gate)} records the decision {g.get('decision')!r}, not accept. Stopping.")
    items = RECORDS / "pass2_pilot_judge_items.json"
    jm_path = RECORDS / "pass2_pilot_judge_items_manifest.json"
    if not (items.exists() and jm_path.exists()):
        sys.exit("The pilot's judge items or their manifest are missing. Stopping.")
    jm = json.loads(jm_path.read_text())
    if not (g.get("items_sha256") == jm.get("items_sha256") == sha(items)):
        sys.exit("The gate was not recorded for the pilot's judge items as written. Stopping.")
    now = rule_pins(sp, rcfg)
    changed = [k for k in RULE_PINS if (g.get("rules") or {}).get(k) != now[k]]
    if changed:
        sys.exit(
            f"{', '.join(changed)} differ from the pilot the judge read: its precision does not "
            "speak for these rules. Run the pilot again with them (move its pass-2 files aside) "
            "and judge it, or restore the rules. Stopping."
        )
    return {"path": rel(gate), "sha256": sha(gate), "decision": g["decision"],
            "precision": g.get("precision")}


def open_run(fp: dict[str, Any], p: dict[str, Path]) -> dict[str, Any]:
    """The run-start record: written before the first request, re-checked on every resume."""
    if p["run_start"].exists():
        start = json.loads(p["run_start"].read_text())
        changed = [k for k, v in fp.items() if start.get(k) != v]
        if changed:
            sys.exit(
                f"{', '.join(changed)} changed since this second-pass run started "
                f"({start.get('started_at')}). One archive holds one run's settings: restore "
                "them, or start the set again with a new archive. Stopping."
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
        "l3b_config_sha256": sha(L3B_CONFIG),
        "ror_config_sha256": sha(ROR_CONFIG),
        "versions": versions(),
    }
    RECORDS.mkdir(parents=True, exist_ok=True)
    partial(p["run_start"]).write_text(json.dumps(start, indent=2, default=str) + "\n")
    publish([p["run_start"]])
    return start


def make_client(cfg: dict[str, Any], archive_path: Path, http=None, run_id=None):
    """The first round's client factory (l3_ror.make_client): its endpoint, strategy, client ID
    rule, rate limit (preloaded from the archive's last window), retries and timeouts."""
    return L3.make_client(cfg, archive_path, http=http, run_id=run_id)


def run_match(
    client: ror.RorClient, plans: list[rp.UnitPlan], rcfg: dict[str, Any], archive: Path
) -> dict[str, Any]:
    """Segment queries, then the records the successor and parent walks need. Resumable."""
    stop = int(rcfg["retries"]["stop_after_consecutive_failures"])
    retry = client.retry.retry_status
    lines, _ = ror.read_archive(archive)
    stats, pending = rp.run_pass2(client, plans, lines, stop)
    out: dict[str, Any] = {"affiliation": {**vars(stats), "units_pending": len(pending)}}
    if stats.stopped:
        return out
    attempted: set[str] = set()
    for round_no in range(MAX_RECORD_ROUNDS):
        lines, _ = ror.read_archive(archive)
        cache = ror.record_cache(lines)
        done = ror.answered_keys(lines, "record", retry)
        tried = ror.tried_keys(lines, "record")
        start = rp.accepted_ids(plans, lines, retry)
        need = ror.needed_records(start, cache, unavailable=done) - attempted
        if not need:
            break
        attempted |= need
        jobs = ror.record_jobs(client, need)
        rstats = ror.run_requests(client, jobs, done, stop, tried=tried, proper=(200, 404))
        out[f"records_round_{round_no + 1}"] = vars(rstats)
        if rstats.stopped:
            break
    else:
        out["records_rounds_exhausted"] = True
    return out


def match_counts(table: pd.DataFrame, details: pd.DataFrame) -> dict[str, Any]:
    return {
        "units": len(table),
        "accepted": int(table["status"].eq("matched").sum()),
        "still_unmatched": int(table["status"].ne("matched").sum()),
        "by_status": table["status"].value_counts().to_dict(),
        "by_country_check": table["country_check"].value_counts().to_dict(),
        "by_why": details["why_code"].replace("", "accepted").value_counts().to_dict(),
        "by_accepted_rank": details.loc[details["accepted_rank"].gt(0), "accepted_rank"]
        .value_counts()
        .sort_index()
        .to_dict(),
        "by_top_parent_rule": table["top_parent_rule"].replace("", "n/a").value_counts().to_dict(),
    }


def check_match_not_written(p: dict[str, Path]) -> None:
    if p["manifest"].exists():
        sys.exit(
            f"The second pass has been written already ({p['manifest'].name}). It is written once."
        )
    outs = (p["matches"], p["details"], p["unmatched"])
    leftovers = [f for f in (*outs, *map(partial, outs), partial(p["manifest"])) if f.exists()]
    if leftovers:
        sys.exit(
            "A write of the second-pass tables stopped part way: "
            + ", ".join(rel(f) for f in leftovers)
            + f" exist without {rel(p['manifest'])}. No manifest refers to them. Remove them "
            "(they are read-only: rm -f) and run match again; the tables are rebuilt from the "
            "archive and nothing is re-sent."
        )


def cmd_match(args: argparse.Namespace) -> None:
    if args.dry_run:
        return cmd_match_dry(args)
    if args.out or args.config or args.every_unit:
        sys.exit("--out, --config and --every-unit go with --dry-run only. Stopping.")
    p = paths_for(args.set)
    check_match_not_written(p)
    require_clean(f"the second pass of the {args.set} set")
    sp, rcfg = load_settings()
    gate = check_gate(sp, rcfg) if args.set == "all" else None
    first, first_check = load_first(args.set)
    units = input_units(first)
    plans, pattern, leads_rec = make_plans(units, sp, first)
    fp = run_fingerprint(args.set, sp, rcfg, units, first_check["sha256"], leads_rec)
    start = open_run(fp, p)
    client, limit = make_client(rcfg, p["archive"], run_id=start["run_id"])
    n_send = sum(1 for x in plans if not x.blocked)
    print(
        f"pass 2 {args.set}: {len(plans)} input units, {n_send} with queries to send; client ID "
        f"{'set' if client.client_id else 'not set'}; limit {limit['requests']} per "
        f"{limit['window_seconds']} s; run {start['run_id']}"
    )
    started = datetime.now(UTC).isoformat(timespec="seconds")
    with client.http:
        counts = run_match(client, plans, rcfg, p["archive"])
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
            "Stopped: queries never tried before failed in a row, so the service is not "
            "answering (see the archive). Re-run to resume; queries that failed before do not "
            "count toward this stop."
        )
    lines, bad = ror.read_archive(p["archive"])
    foreign = sum(1 for x in lines if x.get("run_id") != start["run_id"])
    if foreign:
        sys.exit(f"{foreign} archive lines do not carry this run's id {start['run_id']}. Stopping.")
    retry = client.retry.retry_status
    cache = ror.record_cache(lines)
    keys = dict(zip(units["unit_id"], units["unit_key"].fillna(""), strict=True))
    rows, det = rp.build_rows(plans, lines, keys, retry, cache, pattern)
    table = pd.DataFrame(rows, columns=rp.MATCH_COLUMNS)
    details = pd.DataFrame(det)
    problems = L3.problem_summary(table, counts)
    n_bad = int((table["status"].eq("error") | table["problem"].ne("")).sum())
    if (n_bad or problems["records_rounds_exhausted"]) and not args.accept_errors:
        print(json.dumps(match_counts(table, details), default=str))
        print(json.dumps({k: v for k, v in problems.items() if k != "units"}, default=str))
        sys.exit(
            f"{n_bad} units have status error or a problem (a request that failed)"
            + (", and the record rounds ran out" if problems["records_rounds_exhausted"] else "")
            + ". Re-run to retry them, or pass --accept-errors to write the tables with them "
            "listed in the manifest."
        )
    RECORDS.mkdir(parents=True, exist_ok=True)
    table.to_parquet(partial(p["matches"]), index=False)
    details.to_parquet(partial(p["details"]), index=False)
    still = sorted(table.loc[table["status"].ne("matched"), "unit_id"])
    partial(p["unmatched"]).write_text("".join(f"{u}\n" for u in still))
    rel_cfg = rcfg["release"]
    outputs = [p["matches"], p["details"], p["unmatched"]]
    manifest = {
        "set": args.set,
        "step": "L3 second ROR pass (l3b)",
        "run_id": start["run_id"],
        "run_started_at": start["started_at"],
        "this_invocation_started_at": started,
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **match_counts(table, details),
        "accept_errors": bool(args.accept_errors),
        "by_blocked": dict(Counter(x.blocked or "sendable" for x in plans)),
        "by_risk_flag": dict(
            Counter(f for v in details["risk_flags"] for f in str(v).split("|") if f)
        ),
        "pilot_gate": gate,
        "lead_vocabulary": leads_rec,
        "problems": problems,
        "requests_this_run": counts,
        "input": first_check,
        "archive": {
            "path": rel(p["archive"]),
            "sha256": sha(p["archive"]),
            "bytes": p["archive"].stat().st_size,
            "unparsed_lines": bad,
            "unique_queries_sent": len(ror.tried_keys(lines, "affiliation")),
            **L3.archive_counts(lines),
        },
        "registry": {k: rcfg["registry"][k] for k in ("base_url", "api_version", "strategy")},
        "client_id_used": bool(client.client_id),
        "rate_limit": limit,
        "release": {
            "expected": rel_cfg["expected"],
            "dump_file": rel_cfg["dump_file"],
            **ror.release_check(cache, rel_cfg["release_date"]),
        },
        "matches_sha256": sha(partial(p["matches"])),
        "details_sha256": sha(partial(p["details"])),
        "unmatched_sha256": sha(partial(p["unmatched"])),
        "files_sha256": {rel(f): sha(partial(f)) for f in outputs},
        "run_start_sha256": sha(p["run_start"]),
        "invocations_sha256": sha(p["invocations"]),
        "settings": settings_of(sp, rcfg),
        "settings_sha256": ror.settings_sha(settings_of(sp, rcfg)),
        "l3b_config_sha256": sha(L3B_CONFIG),
        "ror_config_sha256": sha(ROR_CONFIG),
        "units_table_sha256": sha(UNITS),
        "script_sha256": sha(Path(__file__)),
        "modules_sha256": {f.name: sha(f) for f in modules()},
        "country_tables_sha256": geo.table_sha256(),
        "rules": rule_pins(sp, rcfg),
        "versions": versions(),
        "commit": head_commit(),
    }
    partial(p["manifest"]).write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    publish([*outputs, p["manifest"]])  # the manifest last: it marks the step done
    read_only(p["invocations"])
    if rcfg["archive"].get("read_only_when_finished", True):
        read_only(p["archive"])
    print(json.dumps({k: manifest[k] for k in ("units", "accepted", "still_unmatched")}))
    print(json.dumps(manifest["release"]))


# --------------------------------------------------------------------------------------
# Dry run
# --------------------------------------------------------------------------------------

_FUNCTION_WORDS = {"of", "the", "and", "for", "de", "di", "der", "des", "du", "la", "le", "&"}


def is_generic(seg: rp.Segment) -> bool:
    """A diagnostic: the segment holds nothing but organization terms and function words
    ("School of Medicine", "Faculty of Medicine", "University Hospital")."""
    words = {w.lower() for w in re.findall(r"[^\W\d_]+", seg.text)}
    term_words = {w.lower() for t in seg.terms for w in t.split()}
    return bool(words) and not (words - term_words - _FUNCTION_WORDS)


def plan_counts(plans: list[rp.UnitPlan], pattern) -> dict[str, Any]:
    sendable = [x for x in plans if not x.blocked]
    all_q = [q.text for x in sendable for q in x.queries]
    first_q = [x.queries[0].text for x in sendable]
    kinds = Counter(s.kind for x in plans for s in x.segments)
    first_seg = {x.unit_id: x.segments[x.queries[0].seg_index] for x in sendable}
    return {
        "input_units": len(plans),
        "units_with_an_organization_segment": sum(1 for x in plans if x.queries),
        "units_without_an_organization_segment": sum(1 for x in plans if not x.queries),
        "units_blocked": Counter(x.blocked or "sendable" for x in plans),
        "units_with_queries_to_send": len(sendable),
        "organization_segments_per_unit": dict(
            sorted(Counter(len(x.queries) for x in plans).items())
        ),
        "segment_kinds": dict(kinds),
        "queries_upper_bound": len(all_q),
        "unique_queries_upper_bound": len(set(all_q)),
        "first_queries": len(first_q),
        "unique_first_queries": len(set(first_q)),
        "first_query_equals_the_unit_text": sum(
            1 for x in sendable if x.queries[0].text == x.text.strip()
        ),
        "organization_segments_cut_from_a_sub_unit_lead": sum(
            1 for x in plans for s in x.segments if s.lead
        ),
        "units_whose_queries_come_only_from_cut_leads": sum(
            1 for x in plans if x.queries and all(x.segments[q.seg_index].lead for q in x.queries)
        ),
        "segments_with_a_joined_legal_suffix": sum(
            1 for x in plans for s in x.segments
            if s.kind == "organization" and "," in s.text and not s.lead
        ),
        "segments_opening_with_an_other_language_phrase": dict(Counter(
            s.kind for x in plans for s in x.segments if rp.opens_with_other_language_phrase(s.text)
        )),
        "group_segments": dict(Counter(
            s.kind for x in plans for s in x.segments if rp.is_group(s.text)
        )),
        "first_queried_segment_generic": sum(1 for s in first_seg.values() if is_generic(s)),
        "first_queried_segment_key_laboratory": sum(
            1 for s in first_seg.values() if re.match(r"(?i)(state\s+)?key\s+lab", s.text)
        ),
        "site_level_of_sendable_units": dict(Counter(x.site.level for x in sendable)),
        "risk_flags_of_first_queries": dict(
            Counter(f for x in sendable for f in rp.risk_flags(x, x.queries[0], pattern))
        ),
    }


def show_plan(x: rp.UnitPlan) -> str:
    kinds = " ".join(
        f"[{s.kind[:3]}] {s.text}" + (f" (lead cut: {s.lead})" if s.lead else "")
        for s in x.segments
    )
    head = f"{x.unit_id}  site {x.site.code or '-'} ({x.site.level or 'none'})"
    if x.blocked:
        body = [f"    nothing sent: {x.blocked}"]
        body += [f"    (Q{q.rank} would be: {q.text})" for q in x.queries]
    else:
        body = [f"    Q{q.rank}: {q.text}" for q in x.queries]
    return "\n".join([head, f"    text: {x.text}", f"    segments: {kinds}", *body])


def cmd_match_dry(args: argparse.Namespace) -> None:
    out = scratch_dir(args.out)
    if args.config and out is None:
        sys.exit("--config needs --out (scratch mode). Stopping.")
    sp, _ = load_settings(Path(args.config) if args.config else None)
    if args.every_unit:
        units = pd.read_parquet(UNITS, columns=["unit_id", "unit_text", "unit_key", "n_pubs"])
        units = units.sort_values("unit_id").reset_index(drop=True)
        source = f"every unit of {rel(UNITS)} (upper bound)"
        first = None
    else:
        first, check = load_first(args.set)
        units = input_units(first)
        source = f"{check['path']}, status other than matched"
    plans, pattern, leads_rec = make_plans(units, sp, first)
    counts = {"set": args.set, "input": source, "lead_vocabulary": leads_rec,
              **plan_counts(plans, pattern)}
    print(f"Dry run, no request sent. Input: {source}.\n")
    for x in plans[: args.show]:
        print(show_plan(x) + "\n")
    print(json.dumps(counts, indent=2, default=str))
    if out is not None:
        rows = [
            {
                "unit_id": x.unit_id,
                "unit_text": x.text,
                "blocked": x.blocked,
                "site_country": x.site.code or "",
                "site_level": x.site.level or "",
                "segments": json.dumps([s.text for s in x.segments], ensure_ascii=False),
                "segment_kinds": json.dumps([s.kind for s in x.segments]),
                "segment_leads": json.dumps([s.lead for s in x.segments], ensure_ascii=False),
                "queries": json.dumps([q.text for q in x.queries], ensure_ascii=False),
            }
            for x in plans
        ]
        pd.DataFrame(rows).to_parquet(out / f"pass2_plan_{args.set}.parquet", index=False)
        (out / f"pass2_plan_{args.set}_counts.json").write_text(
            json.dumps(counts, indent=2, default=str) + "\n"
        )
        print(f"Plan written to {out}.")


# --------------------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------------------


def rate_rows(df: pd.DataFrame, by: str | None, label: str) -> pd.DataFrame:
    """Accepted share with its Wilson 95% interval, by a column (or overall)."""
    groups = [("all", df)] if by is None else list(df.groupby(by, sort=True))
    rows = []
    for key, g in groups:
        n, k = len(g), int(g["status"].eq("matched").sum())
        lo, hi = wilson95(k, n)
        sent = int(g["segments_tried"].gt(0).sum()) if "segments_tried" in g else n
        rows.append(
            {
                "sample": label,
                "group": key,
                "units": n,
                "accepted": k,
                "accept_rate": round(k / n, 4) if n else float("nan"),
                "ci_low": round(lo, 4),
                "ci_high": round(hi, 4),
                "units_sent": sent,
                "accept_rate_of_sent": round(k / sent, 4) if sent else float("nan"),
                "still_unmatched": n - k,
                **{s: int(g["status"].eq(s).sum()) for s in
                   ("unresolved", "no_candidates", "not_queried", "error")},
                "pubs": int(g["n_pubs"].sum()),
                "pubs_accepted": int(g.loc[g["status"].eq("matched"), "n_pubs"].sum()),
            }
        )
    return pd.DataFrame(rows)


def combined_rows(first: pd.DataFrame, second: pd.DataFrame, by: str | None, label: str):
    """The first round and the second pass together, over every unit of the set."""
    d = first[["unit_id", "status", "n_pubs", "freq", "period", "sample"]].merge(
        second[["unit_id", "status"]].rename(columns={"status": "status_2"}),
        on="unit_id",
        how="left",
        validate="one_to_one",
    )
    groups = [("all", d)] if by is None else list(d.groupby(by, sort=True))
    rows = []
    for key, g in groups:
        n = len(g)
        k1 = int(g["status"].eq("matched").sum())
        k2 = int(g["status_2"].eq("matched").sum())
        lo, hi = wilson95(k1 + k2, n)
        rows.append(
            {
                "sample": label,
                "group": key,
                "units": n,
                "matched_first_round": k1,
                "matched_second_pass": k2,
                "matched_either": k1 + k2,
                "rate_first_round": round(k1 / n, 4) if n else float("nan"),
                "rate_either": round((k1 + k2) / n, 4) if n else float("nan"),
                "ci_low": round(lo, 4),
                "ci_high": round(hi, 4),
            }
        )
    return pd.DataFrame(rows)


def report_outputs(base: Path, set_name: str) -> list[Path]:
    out = [base / f"pass2_{set_name}_{name}.csv" for name in REPORT_TABLES]
    if set_name == "pilot":
        out.append(base / "pass2_pilot_vs_ai_check.csv")
    return [*out, base / f"pass2_{set_name}_report.json", base / f"pass2_{set_name}_report.md"]


def check_pass2(set_name: str, sp: dict[str, Any], rcfg: dict[str, Any]) -> dict[str, Any]:
    """Re-check every hash the pass-2 manifest recorded before anything reads the tables."""
    p = paths_for(set_name)
    if not p["manifest"].exists():
        sys.exit(f"Run match --set {set_name} first.")
    m = json.loads(p["manifest"].read_text())
    now = {
        "matches_sha256": sha(p["matches"]),
        "details_sha256": sha(p["details"]),
        "unmatched_sha256": sha(p["unmatched"]),
        "archive_sha256": sha(p["archive"]),
        "run_start_sha256": sha(p["run_start"]),
        "settings_sha256": ror.settings_sha(settings_of(sp, rcfg)),
        "units_table_sha256": sha(UNITS),
        "first_round_table_sha256": sha(p["first"]),
    }
    recorded = {k: m.get(k) for k in now}
    recorded["archive_sha256"] = (m.get("archive") or {}).get("sha256")
    recorded["first_round_table_sha256"] = (m.get("input") or {}).get("sha256")
    changed = [k for k in now if now[k] != recorded[k]]
    if changed:
        sys.exit(
            f"{', '.join(changed)} differ from the second-pass manifest: the step would not rest "
            "on the pass as run. Stopping."
        )
    return {**now, "manifest_sha256": sha(p["manifest"]), "manifest": m}


def pilot_samples() -> pd.DataFrame:
    """The pilot draw (unit_id, sample), checked against its draw manifest."""
    d = json.loads(PILOT_MANIFEST.read_text())
    if sha(PILOT_DRAW) != d["files_sha256"][rel(PILOT_DRAW)]:
        sys.exit("pilot_draw.parquet differs from the drawn file. Stopping.")
    return pd.read_parquet(PILOT_DRAW)[["unit_id", "sample"]]


def refuse_existing(outputs: list[Path], what: str, scratch: bool) -> None:
    if scratch:
        return
    if outputs[-1].exists():
        sys.exit(f"{what} exists. It is written once.")
    left = [f for f in outputs if f.exists() or partial(f).exists()]
    if left:
        names = [rel(f if f.exists() else partial(f)) for f in left]
        sys.exit(
            f"A write of {what} stopped part way: {', '.join(names)} exist without "
            f"{rel(outputs[-1])}. Remove them (rm -f) and run again; nothing else changes."
        )


def cmd_report(args: argparse.Namespace) -> None:
    out = scratch_dir(args.out)
    scratch = out is not None
    base = out or RECORDS
    outputs = report_outputs(base, args.set)
    out_md, out_json = outputs[-1], outputs[-2]
    refuse_existing(outputs, f"The {args.set} second-pass report", scratch)
    if not scratch:
        require_clean(f"reporting the {args.set} second pass")
    sp, rcfg = load_settings()
    checked = check_pass2(args.set, sp, rcfg)
    m = checked.pop("manifest")
    p = paths_for(args.set)
    table = pd.read_parquet(p["matches"])
    details = pd.read_parquet(p["details"])
    first, first_check = load_first(args.set)
    units = pd.read_parquet(UNITS, columns=["unit_id", "n_pubs", "first_year"])
    rcfg_rep = rcfg["report"]
    pf = ROOT / rcfg_rep["periods_file"]
    if not pf.exists():
        sys.exit(f"The periods file {rcfg_rep['periods_file']} is missing. Stopping.")
    periods = pd.read_csv(pf)
    common_min = int(rcfg_rep["common_min_pubs"])

    def enrich(df: pd.DataFrame) -> pd.DataFrame:
        df = df.merge(units, on="unit_id", how="left", validate="one_to_one")
        df["freq"] = np.where(df["n_pubs"] >= common_min, "common", "rare")
        df["period"] = L3.period_of(df["first_year"], periods, rcfg_rep["before_first_period"])
        if args.set == "pilot":
            df = df.merge(pilot_samples(), on="unit_id", how="left", validate="one_to_one")
        else:
            df["sample"] = "all"
        return df

    df = enrich(table).merge(
        details[["unit_id", "why_code", "accepted_rank", "site_country", "segments_tried",
                 "risk_flags"]],
        on="unit_id",
        how="left",
        validate="one_to_one",
    )
    df1 = enrich(first[["unit_id", "status"]])
    frame = df.loc[df["sample"].isin(["random", "all"])]
    drawn = df.loc[df["sample"].isin(["random", "common", "all"])]
    acc = frame.loc[frame["status"].eq("matched")]
    risk = acc.assign(flag=acc["risk_flags"].replace("", "none").str.split("|")).explode("flag")
    tables = {
        "overall": pd.concat(
            [rate_rows(df.loc[df["sample"].eq(s)], None, s) for s in sorted(df["sample"].unique())]
        ),
        "by_status": df.groupby(["sample", "status"]).size().rename("units").reset_index(),
        "by_why": df.assign(why_code=df["why_code"].replace("", "accepted"))
        .groupby(["sample", "why_code"])
        .size()
        .rename("units")
        .reset_index(),
        "by_period": rate_rows(frame, "period", "frame"),
        "by_country": rate_rows(
            frame.assign(site_country=frame["site_country"].replace("", "none")),
            "site_country",
            "frame",
        ).sort_values("units", ascending=False),
        "common_vs_rare": rate_rows(drawn, "freq", "drawn"),
        "by_segment_rank": acc.groupby("accepted_rank").size().rename("units").reset_index(),
        "by_type": acc.groupby("types").size().rename("units").sort_values(ascending=False)
        .reset_index(),
        "by_risk": risk.groupby("flag").size().reindex(list(STRATA), fill_value=0)
        .rename("units").rename_axis("flag").reset_index(),
        "combined": pd.concat(
            [
                combined_rows(df1.loc[df1["sample"].isin(["random", "all"])], table, None, "frame"),
                combined_rows(
                    df1.loc[df1["sample"].isin(["random", "common", "all"])], table, "freq", "drawn"
                ),
                combined_rows(df1.loc[df1["sample"].isin(["random", "all"])], table, "period",
                              "frame"),
            ]
        ),
    }
    assert list(tables) == list(REPORT_TABLES)
    if not scratch:
        RECORDS.mkdir(parents=True, exist_ok=True)
    written = []
    for name, t in tables.items():
        f = base / f"pass2_{args.set}_{name}.csv"
        t.to_csv(partial(f), index=False)
        written.append(f)
    ai = None
    if args.set == "pilot":
        v = pd.read_csv(VERDICTS)[["unit_id", "ror_status", "verdict"]]
        a = df.loc[df["status"].eq("matched"), ["unit_id", "sample", "ror_id"]].merge(
            first[["unit_id", "top_candidate_id"]], on="unit_id", how="left"
        )
        a = a.merge(v, on="unit_id", how="left")
        a["same_as_first_round_top_candidate"] = a["ror_id"].eq(a["top_candidate_id"])
        a["ai_check_verdict_on_top_candidate"] = a["verdict"].fillna("not read")
        t = (
            a.groupby(["same_as_first_round_top_candidate", "ai_check_verdict_on_top_candidate"])
            .size()
            .rename("units")
            .reset_index()
        )
        f = base / "pass2_pilot_vs_ai_check.csv"
        t.to_csv(partial(f), index=False)
        written.append(f)
        ai = {"verdicts": {"path": rel(VERDICTS), "sha256": sha(VERDICTS)}, "table": t}
    commit = head_commit()
    md = [
        f"# L3 second ROR pass: {args.set} report",
        "",
        f"Written {datetime.now(UTC).isoformat(timespec='seconds')} by "
        f"scripts/revision/l3b_ror_pass2.py from matches_pass2_{args.set}.parquet (sha256 "
        f"{checked['matches_sha256'][:12]}), commit {commit[:10]}. Settings: "
        "config/institutions_l3b_v2_1.yaml (second_pass); API settings: "
        "config/institutions_v2_1.yaml.",
        "",
        f"Input: the {m['units']} units the first round left without an accepted match. "
        f"Accepted: {m['accepted']}; still unmatched: {m['still_unmatched']}. Expected release "
        f"{m['release']['expected']}; records modified after "
        f"{m['release']['expected_release_date']}: "
        f"{m['release']['records_modified_after_release_date']}.",
        "",
        "## Accepted by sample",
        "",
        "The frame estimate is the random sample (pilot) or every unit (all). Common units "
        f"occur on {common_min} or more publications.",
        "",
        L3.md_table(tables["overall"]),
        "",
        "## Why not accepted",
        "",
        L3.md_table(tables["by_why"]),
        "",
        "## By period of the unit's first publication",
        "",
        L3.md_table(tables["by_period"]),
        "",
        "## By the country the unit text names (its site)",
        "",
        L3.md_table(tables["by_country"]),
        "",
        "## Common versus rare",
        "",
        L3.md_table(tables["common_vs_rare"]),
        "",
        "## Which organization segment was accepted (1 = leftmost)",
        "",
        L3.md_table(tables["by_segment_rank"]),
        "",
        "## Accepted matches by risk flag (a match may carry several; none = no flag)",
        "",
        "The strata judge-items --set all samples for the blind judge.",
        "",
        L3.md_table(tables["by_risk"]),
        "",
        "## First round and second pass together",
        "",
        L3.md_table(tables["combined"]),
        "",
    ]
    if ai is not None:
        md += [
            "## Beside the AI check of the first-round pilot",
            "",
            "For each accepted unit: whether the second pass chose the first round's top "
            "candidate, and the AI check's verdict on that candidate (outputs_v2/l3_ror/"
            "pilot_ai_check/verdicts.csv). This is not the precision of the second pass; the "
            "blind judge of judge-items measures that.",
            "",
            L3.md_table(ai["table"]),
            "",
        ]
    md += ["Other tables: " + ", ".join(f.name for f in written) + ".", ""]
    record = {
        "set": args.set,
        "inputs_checked": checked,
        "first_round": first_check,
        "periods_file": {"path": rcfg_rep["periods_file"], "sha256": sha(pf)},
        "ai_check": None if ai is None else ai["verdicts"],
        "pilot_draw_sha256": sha(PILOT_DRAW) if args.set == "pilot" else None,
        "script_sha256": sha(Path(__file__)),
        "commit": commit,
    }
    partial(out_json).write_text(json.dumps(record, indent=2, default=str) + "\n")
    partial(out_md).write_text("\n".join(md))
    publish([*written, out_json, out_md], scratch)  # the .md last: it marks the step done
    print("\n".join(md))


# --------------------------------------------------------------------------------------
# Items for the blind judge
# --------------------------------------------------------------------------------------


def judge_paths(base: Path, set_name: str) -> tuple[Path, Path]:
    return (base / f"pass2_{set_name}_judge_items.json",
            base / f"pass2_{set_name}_judge_items_manifest.json")


def unit_strata(flags: Any) -> list[str]:
    """A unit's strata: its risk flags (the details table's risk_flags), or none when it has
    none."""
    return [f for f in str(flags or "").split("|") if f] or ["none"]


def stratified_sample(
    acc: pd.DataFrame, per_stratum: int, seed: int, strata: tuple[str, ...] | list[str] = STRATA
) -> tuple[list[tuple[str, str]], dict[str, dict[str, int]]]:
    """Up to `per_stratum` accepted units per stratum (in the order `strata`, the settings';
    a unit is drawn once, in its first stratum that draws it), seeded, then shuffled so strata
    do not run together. Returns (unit_id, draw stratum) pairs and, per stratum, the inclusion
    counts: accepted units holding it, the pool left after earlier strata, the units drawn for
    it, and the drawn units holding it (whatever stratum drew them)."""
    rng = np.random.default_rng(seed)
    flags = {
        u: unit_strata(v) for u, v in zip(acc["unit_id"], acc["risk_flags"], strict=True)
    }
    taken: set[str] = set()
    picked: list[tuple[str, str]] = []
    counts: dict[str, dict[str, int]] = {}
    for st in strata:
        members = sorted(u for u, f in flags.items() if st in f)
        pool = [u for u in members if u not in taken]
        pick = [pool[i] for i in rng.permutation(len(pool))[:per_stratum]]
        taken |= set(pick)
        picked += [(u, st) for u in pick]
        counts[st] = {"accepted": len(members), "pool_after_earlier_strata": len(pool),
                      "drawn_for_stratum": len(pick)}
    for st in strata:
        counts[st]["drawn_holding_stratum"] = sum(1 for u in taken if st in flags[u])
    return [picked[i] for i in rng.permutation(len(picked))], counts


def parent_names(row: dict[str, Any], cache: dict[str, dict[str, Any]]) -> list[str]:
    """The names of the matched record's parents (ROR parent relationships: a fetched record's
    display name, else the label the matched record gives), then its top-level parent's name
    when it is another record and not among them."""
    rid = str(row.get("ror_id") or "")
    org = cache.get(rid) or {}
    labels = {
        ror.short_id(r.get("id")): str(r.get("label") or "")
        for r in org.get("relationships") or []
        if r.get("type") == "parent"
    }
    out: list[str] = []
    for pid in [x for x in str(row.get("parent_ids") or "").split("|") if x]:
        name = ror.org_fields(cache[pid])["ror_name"] if pid in cache else labels.get(pid, "")
        if name and name not in out:
            out.append(name)
    top, top_name = str(row.get("top_parent_id") or ""), str(row.get("top_parent_name") or "")
    if top and top != rid and top_name and top_name not in out:
        out.append(top_name)
    return out


QUESTION = ("Is the matched record the institution the affiliation text names, at the level the "
            "text names it?")
DRAW_RULE = ("up to per_stratum accepted matches per stratum, in the settings' order; a unit is "
             "drawn once, in the first stratum that draws it")


def accepted_frame(p: dict[str, Path]) -> tuple[pd.DataFrame, int]:
    """The set's accepted second-pass matches (status matched) with their risk flags and unit
    text, in unit order, and the number of accepted rows."""
    table = pd.read_parquet(p["matches"])
    details = pd.read_parquet(p["details"], columns=["unit_id", "risk_flags"])
    units = pd.read_parquet(UNITS, columns=["unit_id", "unit_text"])
    acc = (
        table.loc[table["status"].eq("matched")]
        .merge(details, on="unit_id", how="left", validate="one_to_one")
        .merge(units, on="unit_id", how="left", validate="one_to_one")
        .sort_values("unit_id")
        .reset_index(drop=True)
    )
    return acc, len(acc)


def blind_items(acc: pd.DataFrame, cache: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """One item per row, numbered from 1 in the rows' order: the unit text and the matched
    record (name, country, city, types, parent names), nothing of the segment, query, risk
    flags or method (refinement (d); the pilot's reader is blind to the method too,
    second_pass.pilot)."""
    return [
        {
            "item": i,
            "unit_id": r["unit_id"],
            "unit_text": r["unit_text"],
            "matched_record": {
                "name": r["ror_name"],
                "country_code": r["country_code"],
                "country_name": r["country_name"],
                "city": r["city"],
                "types": [t for t in str(r["types"]).split("|") if t],
                "parent_names": parent_names(r, cache),
            },
        }
        for i, r in enumerate(acc.to_dict("records"), start=1)
    ]


def judge_draw(
    set_name: str, fs: dict[str, Any], p: dict[str, Path]
) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, Any]]:
    """The judge items as the current pass-2 tables give them: (items, each item's draw stratum,
    the sampling record). The pilot: every accepted match, in unit order. The full set: the
    seeded stratified draw of full_set_check (stratified_sample with its per_stratum, seed and
    strata), in the draw's order. judge-items writes these; the gate and the check re-derive
    them and refuse items that differ (an item dropped, added, reordered or edited)."""
    acc, n_acc = accepted_frame(p)
    strata: dict[str, str] = {}
    sampling: dict[str, Any] = {"frame": "every accepted match"}
    if set_name == "all":
        picked, counts = stratified_sample(acc, fs["per_stratum"], fs["seed"], fs["strata"])
        acc = acc.set_index("unit_id").loc[[u for u, _ in picked]].reset_index()
        strata = {u: st for u, st in picked}
        sampling = {
            "frame": "accepted matches, stratified by risk flag (refinement (d))",
            "per_stratum": fs["per_stratum"],
            "seed": fs["seed"],
            "strata_order": fs["strata"],
            "rule": DRAW_RULE,
            "inclusion_counts": counts,
            "stratum_sizes": {st: c["accepted"] for st, c in counts.items()},
            "accepted": n_acc,
        }
    lines, _ = ror.read_archive(p["archive"])
    items = blind_items(acc, ror.record_cache(lines))
    item_strata = {str(it["item"]): strata[it["unit_id"]] for it in items} if strata else {}
    return items, item_strata, sampling


def canonical(x: Any) -> str:
    """A JSON form for comparing what a file holds with what the code derives now."""
    return json.dumps(x, sort_keys=True, ensure_ascii=False, default=str)


def check_drawn_items(
    set_name: str,
    fs: dict[str, Any],
    p: dict[str, Path],
    doc: dict[str, Any],
    jm: dict[str, Any],
) -> None:
    """The judge items file and its manifest hold exactly what judge_draw derives from the
    current tables and settings: the same items in the same order (unit text and matched record
    included), the same draw strata and the same sampling record (inclusion counts included).
    From the review: an items file with the items judged not correct removed, and a manifest
    whose items_sha256 and item_strata were updated to match, passed every other guard."""
    items, item_strata, sampling = judge_draw(set_name, fs, p)
    differ = [
        name
        for name, got, want in (
            ("the items", doc.get("items"), items),
            ("n_items", (doc.get("n_items"), jm.get("n_items")), (len(items), len(items))),
            ("item_strata", jm.get("item_strata") or {}, item_strata),
            ("sampling", jm.get("sampling"), sampling),
        )
        if canonical(got) != canonical(want)
    ]
    if differ:
        what = "the seeded stratified draw" if set_name == "all" else "every accepted match"
        sys.exit(
            f"The {set_name} judge items are not {what} the current tables and settings give "
            f"({', '.join(differ)} differ): a verdict would not speak for the draw. Stopping."
        )


def cmd_judge_items(args: argparse.Namespace) -> None:
    if args.set == "pilot" and (args.per_stratum is not None or args.seed is not None):
        sys.exit("The pilot's judge reads every accepted match: --per-stratum and --seed go "
                 "with --set all only. Stopping.")
    out = scratch_dir(args.out)
    scratch = out is not None
    base = out or RECORDS
    items_path, man_path = judge_paths(base, args.set)
    refuse_existing([items_path, man_path], f"The {args.set} judge items", scratch)
    sp, rcfg = load_settings()
    fs = full_set_settings(sp)
    if args.set == "all":
        given = {"--per-stratum": (args.per_stratum, fs["per_stratum"]),
                 "--seed": (args.seed, fs["seed"])}
        differ = {k: v for k, (v, want) in given.items() if v is not None and v != want}
        if differ:
            sys.exit(f"{differ} differ from the decided full_set_check (per_stratum "
                     f"{fs['per_stratum']}, seed {fs['seed']}); the draw takes the settings' "
                     "values (the arguments may be left out). Stopping.")
    if not scratch:
        require_clean(f"writing the {args.set} judge items")
    checked = check_pass2(args.set, sp, rcfg)
    checked.pop("manifest")
    items, item_strata, sampling = judge_draw(args.set, fs, paths_for(args.set))
    doc = {
        "set": args.set,
        "n_items": len(items),
        "question": QUESTION,
        "verdict_options": VERDICT_OPTIONS,
        "items": items,
    }
    if not scratch:
        RECORDS.mkdir(parents=True, exist_ok=True)
    partial(items_path).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    manifest = {
        "set": args.set,
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "items": rel(items_path),
        "items_sha256": sha(partial(items_path)),
        "n_items": len(items),
        "judge_model": fs["reader_model"] if args.set == "all"
        else (sp.get("pilot") or {}).get("judge_model"),
        "readers": fs["readers"] if args.set == "all" else "one blind judge (second_pass.pilot)",
        "sampling": sampling,
        "item_strata": item_strata,
        "full_set_check": fs if args.set == "all" else None,
        "settings_sha256": ror.settings_sha(settings_of(sp, rcfg)),
        "inputs_checked": checked,
        "script_sha256": sha(Path(__file__)),
        "commit": head_commit(),
    }
    partial(man_path).write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    publish([items_path, man_path], scratch)
    print(json.dumps({k: manifest[k] for k in ("items", "n_items", "judge_model")}))
    if args.set == "all":
        print(json.dumps({"inclusion_counts": sampling["inclusion_counts"]}))


def read_verdicts(
    path: Path, items: list[dict[str, Any]], label: str = "The verdicts file"
) -> pd.DataFrame:
    """One reader's verdicts: one row per item (item, unit_id, verdict), the items' own unit
    IDs, verdicts from VERDICT_OPTIONS."""
    path = Path(path)
    if not path.exists():
        sys.exit(f"{path} is missing. Stopping.")
    v = pd.read_csv(path, dtype=str, keep_default_na=False)
    lacking = sorted({"item", "unit_id", "verdict"} - set(v.columns))
    if lacking:
        sys.exit(f"{label} lacks the columns {lacking}. Stopping.")
    nums = pd.to_numeric(v["item"], errors="coerce")
    if nums.isna().any() or nums.duplicated().any():
        sys.exit(f"{label} must give each item once, by its number. Stopping.")
    v["item"] = nums.astype(int)
    want = {int(i["item"]): str(i["unit_id"]) for i in items}
    if dict(zip(v["item"], v["unit_id"], strict=True)) != want:
        sys.exit(f"{label}: the verdicts do not answer the judge items one for one (item and "
                 "unit_id). Stopping.")
    bad = sorted(set(v["verdict"]) - set(VERDICT_OPTIONS))
    if bad:
        sys.exit(f"{label}: verdicts {bad} are not among {VERDICT_OPTIONS}. Stopping.")
    return v[["item", "unit_id", "verdict"]]


def read_settling(path: Path, disagreements: dict[int, str]) -> pd.DataFrame:
    """The settling reading: one row (item, unit_id, verdict) for each item the two readers
    disagree on, and only those; verdicts from VERDICT_OPTIONS."""
    path = Path(path)
    if not path.exists():
        sys.exit(f"{path} is missing. Stopping.")
    s = pd.read_csv(path, dtype=str, keep_default_na=False)
    lacking = sorted({"item", "unit_id", "verdict"} - set(s.columns))
    if lacking:
        sys.exit(f"The settling file lacks the columns {lacking}. Stopping.")
    nums = pd.to_numeric(s["item"], errors="coerce")
    if nums.isna().any() or nums.duplicated().any():
        sys.exit("The settling file must give each item once, by its number. Stopping.")
    s["item"] = nums.astype(int)
    got = dict(zip(s["item"], s["unit_id"], strict=True))
    if got != disagreements:
        extra = sorted(set(got) - set(disagreements))
        lacking_items = sorted(set(disagreements) - set(got))
        sys.exit(
            "The settling file must answer exactly the items the two readers disagree on "
            f"(item and unit_id): {len(disagreements)} disagreements; items not settled "
            f"{lacking_items[:10]}, items settled without a disagreement {extra[:10]}"
            + ("" if lacking_items or extra else ", or a unit_id differs")
            + ". Stopping."
        )
    bad = sorted(set(s["verdict"]) - set(VERDICT_OPTIONS))
    if bad:
        sys.exit(f"Settling verdicts {bad} are not among {VERDICT_OPTIONS}. Stopping.")
    return s[["item", "unit_id", "verdict"]]


def cohen_kappa(a: pd.Series, b: pd.Series) -> float | None:
    n = len(a)
    if not n:
        return None
    po = float((a.to_numpy() == b.to_numpy()).mean())
    pe = sum(float((a == o).mean()) * float((b == o).mean()) for o in VERDICT_OPTIONS)
    return None if pe >= 1 else round((po - pe) / (1 - pe), 4)


def final_verdicts(
    items: list[dict[str, Any]], reader_a: Path, reader_b: Path, settling: Path
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The final verdict per item from two blind readers and the settling reading: the readers'
    verdict where they agree, else the settling one. Returns the per-item table (item, unit_id,
    verdict_a, verdict_b, verdict_settling, verdict, source) and a record of the files and the
    readers' agreement."""
    if Path(reader_a).resolve() == Path(reader_b).resolve():
        sys.exit("--reader-a and --reader-b name the same file: two independent readers are "
                 "two files. Stopping.")
    a = read_verdicts(reader_a, items, "Reader A's file")
    b = read_verdicts(reader_b, items, "Reader B's file")
    m = a.rename(columns={"verdict": "verdict_a"}).merge(
        b[["item", "verdict"]].rename(columns={"verdict": "verdict_b"}),
        on="item", how="inner", validate="one_to_one",
    )
    dis = m.loc[m["verdict_a"].ne(m["verdict_b"])]
    s = read_settling(settling, dict(zip(dis["item"], dis["unit_id"], strict=True)))
    m = m.merge(
        s[["item", "verdict"]].rename(columns={"verdict": "verdict_settling"}),
        on="item", how="left", validate="one_to_one",
    )
    m["verdict_settling"] = m["verdict_settling"].fillna("")
    agree = m["verdict_a"].eq(m["verdict_b"])
    m["verdict"] = np.where(agree, m["verdict_a"], m["verdict_settling"])
    m["source"] = np.where(agree, "agreed", "settled")
    m = m.sort_values("item").reset_index(drop=True)
    confusion = pd.crosstab(m["verdict_a"], m["verdict_b"]).reindex(
        index=VERDICT_OPTIONS, columns=VERDICT_OPTIONS, fill_value=0
    )
    record = {
        "form": "two_readers",
        "rule": "the readers' verdict where they agree, else the settling verdict",
        "reader_a": {"path": rel(reader_a), "sha256": sha(reader_a), "rows": len(a)},
        "reader_b": {"path": rel(reader_b), "sha256": sha(reader_b), "rows": len(b)},
        "settling": {"path": rel(settling), "sha256": sha(settling), "rows": len(s)},
        "readers_identical_files": sha(reader_a) == sha(reader_b),
        "agreement": {
            "items": len(m),
            "agreed": int(agree.sum()),
            "settled": int((~agree).sum()),
            "share_agreed": round(float(agree.mean()), 4) if len(m) else None,
            "cohen_kappa": cohen_kappa(m["verdict_a"], m["verdict_b"]),
            "confusion_a_rows_b_columns": {
                r: {c: int(confusion.loc[r, c]) for c in VERDICT_OPTIONS}
                for r in VERDICT_OPTIONS
            },
        },
    }
    return m, record


def share(k: int, n: int) -> dict[str, Any]:
    lo, hi = wilson95(k, n)
    return {"k": int(k), "n": int(n), "rate": round(k / n, 4) if n else None,
            "ci_low": round(lo, 4) if n else None, "ci_high": round(hi, 4) if n else None}


def verdict_form(args: argparse.Namespace) -> str:
    """single (--verdicts) or two_readers (--reader-a, --reader-b, --settling), never both."""
    readers = [args.reader_a, args.reader_b, args.settling]
    if args.verdicts is not None and any(x is not None for x in readers):
        sys.exit("Give either --verdicts or --reader-a, --reader-b and --settling, not both. "
                 "Stopping.")
    if args.verdicts is not None:
        return "single"
    if all(x is not None for x in readers):
        return "two_readers"
    sys.exit("Give --verdicts FILE (one judge's final verdicts), or --reader-a, --reader-b and "
             "--settling (two blind readers and the settling reading). Stopping.")


def cmd_gate(args: argparse.Namespace) -> None:
    form = verdict_form(args)
    out = scratch_dir(args.out)
    scratch = out is not None
    gate_path = (out or RECORDS) / GATE_NAME
    refuse_existing([gate_path], "The pilot gate", scratch)
    if not scratch:
        require_clean("recording the pilot gate")
    sp, rcfg = load_settings()
    checked = check_pass2("pilot", sp, rcfg)
    m = checked.pop("manifest")
    items_path, jm_path = judge_paths(RECORDS, "pilot")
    if not (items_path.exists() and jm_path.exists()):
        sys.exit("Run judge-items --set pilot (and the blind judge) first. Stopping.")
    jm = json.loads(jm_path.read_text())
    if jm.get("items_sha256") != sha(items_path):
        sys.exit("pass2_pilot_judge_items.json differs from the file its manifest records. "
                 "Stopping.")
    if (jm.get("inputs_checked") or {}).get("matches_sha256") != checked["matches_sha256"]:
        sys.exit("The judge items were not written from the current pilot table. Stopping.")
    now = rule_pins(sp, rcfg)
    if m.get("rules") != now:
        sys.exit("The settings, rules, country tables or unit table changed since the pilot "
                 "ran: the judged precision would not speak for the current rules. Stopping.")
    doc = json.loads(items_path.read_text())
    if not doc["items"]:
        sys.exit("The pilot has no accepted match to judge. Stopping.")
    check_drawn_items("pilot", full_set_settings(sp), paths_for("pilot"), doc, jm)
    if form == "single":
        verdicts = Path(args.verdicts)
        v = read_verdicts(verdicts, doc["items"])
        vrec: dict[str, Any] = {"form": "single", "path": rel(verdicts), "sha256": sha(verdicts),
                                "rows": len(v)}
    else:
        v, vrec = final_verdicts(doc["items"], args.reader_a, args.reader_b, args.settling)
        vrec["rows"] = len(v)
    counts = v["verdict"].value_counts().reindex(VERDICT_OPTIONS, fill_value=0)
    n, k = len(v), int(counts["correct"])
    record = {
        "set": "pilot",
        "decision": args.decision,
        "decided_by": "the first author; this script records the decision and does not make it",
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "rule": "second_pass.pilot: the full second pass runs only if the first author accepts "
        "the judged precision",
        "judge_model": jm.get("judge_model"),
        "items": rel(items_path),
        "items_sha256": jm["items_sha256"],
        "items_manifest_sha256": sha(jm_path),
        "verdicts": vrec,
        "verdict_counts": {o: int(counts[o]) for o in VERDICT_OPTIONS},
        "precision": {
            "correct_of_all_items": share(k, n),
            "correct_of_items_not_unsure": share(k, n - int(counts["unsure"])),
        },
        "rules": now,
        "pass2_pilot_manifest_sha256": checked["manifest_sha256"],
        "inputs_checked": checked,
        "script_sha256": sha(Path(__file__)),
        "commit": head_commit(),
    }
    if not scratch:
        RECORDS.mkdir(parents=True, exist_ok=True)
    partial(gate_path).write_text(json.dumps(record, indent=2, default=str) + "\n")
    publish([gate_path], scratch)
    print(json.dumps({k_: record[k_] for k_ in ("decision", "verdict_counts", "precision")}))


# --------------------------------------------------------------------------------------
# The full set's check (refinement (d))
# --------------------------------------------------------------------------------------


def check_outputs(out: Path | None) -> dict[str, Path]:
    data, rec = (out, out) if out is not None else (ROR_DIR, RECORDS)
    return {
        "checked": data / "matches_pass2_all_checked.parquet",
        "websearch_input": data / "websearch_input_all.txt",
        "strata_csv": rec / "pass2_all_check_report.csv",
        "items_csv": rec / "pass2_all_check_items.csv",
        "report_json": rec / "pass2_all_check_report.json",
        "report_md": rec / "pass2_all_check_report.md",
        "manifest": rec / "pass2_all_check_manifest.json",  # last: it marks the step done
    }


def stratum_results(
    final: pd.DataFrame,
    item_flags: dict[int, list[str]],
    acc_flags: dict[str, list[str]],
    fs: dict[str, Any],
    drawn_for: dict[int, str],
) -> list[dict[str, Any]]:
    """Per stratum (the settings' order): judged correct / judged over every item whose unit
    holds the stratum (unsure counts as not correct), its Wilson 95% interval, and the result:
    pass when the share is at least the threshold, fail below it, empty when no accepted unit
    holds the stratum. For comparison only (not the rule), the same share over the items drawn
    for the stratum alone (correct_drawn_for_stratum / items_drawn_for_stratum)."""
    thr = Fraction(str(fs["threshold"]))
    rows = []
    for st in fs["strata"]:
        members = sum(1 for f in acc_flags.values() if st in f)
        sel = final.loc[final["item"].map(lambda i, st=st: st in item_flags[int(i)])]
        n, k = len(sel), int(sel["verdict"].eq("correct").sum())
        if members and not n:
            sys.exit(f"Stratum {st} holds {members} accepted units and no judged item: the draw "
                     "does not cover the table. Stopping.")
        result = "empty" if not members else "pass" if Fraction(k, n) >= thr else "fail"
        lo, hi = wilson95(k, n)
        counts = sel["verdict"].value_counts()
        own = final.loc[final["item"].map(lambda i, st=st: drawn_for.get(int(i)) == st)]
        n_own, k_own = len(own), int(own["verdict"].eq("correct").sum())
        rows.append({
            "stratum": st,
            "accepted_units": members,
            "items_drawn_for_stratum": n_own,
            "judged": n,
            **{o: int(counts.get(o, 0)) for o in VERDICT_OPTIONS},
            "share_correct": round(k / n, 4) if n else None,
            "ci_low": round(lo, 4) if n else None,
            "ci_high": round(hi, 4) if n else None,
            "threshold": fs["threshold"],
            "result": result,
            "correct_drawn_for_stratum": k_own,
            "share_correct_drawn_for_stratum": round(k_own / n_own, 4) if n_own else None,
        })
    return rows


def apply_check(
    table: pd.DataFrame, acc_flags: dict[str, list[str]], results: dict[str, str]
) -> pd.DataFrame:
    """The checked table: the pass-2 table's columns plus check_stratum_result. An accepted unit
    is kept only if every one of its strata passed; otherwise its status becomes
    rejected_by_check and unmatched true. Every other field stays, for the record: the ROR
    record's fields, and affiliation_status, which (as in the first round, ror.build_matches)
    records what the affiliation answer gave (matched), not the check's outcome."""
    t = table.copy()
    res, keep = [], []
    for uid, status in zip(t["unit_id"], t["status"], strict=True):
        if status != "matched":
            res.append("")
            keep.append(True)
            continue
        st = acc_flags[uid]
        res.append("|".join(f"{s}:{results[s]}" for s in st))
        keep.append(all(results[s] == "pass" for s in st))
    t["check_stratum_result"] = res
    rejected = ~pd.Series(keep, index=t.index)
    t.loc[rejected, "status"] = REJECTED
    t.loc[rejected, "unmatched"] = True
    return t


def cmd_check(args: argparse.Namespace) -> None:
    out = scratch_dir(args.out)
    scratch = out is not None
    o = check_outputs(out)
    outputs = list(o.values())
    refuse_existing(outputs, "The full set's check", scratch)
    if not scratch:
        require_clean("checking the full set's second pass")
    sp, rcfg = load_settings()
    fs = full_set_settings(sp)
    checked_in = check_pass2("all", sp, rcfg)
    m2 = checked_in.pop("manifest")
    items_path, jm_path = judge_paths(RECORDS, "all")
    if not (items_path.exists() and jm_path.exists()):
        sys.exit("Run judge-items --set all (and the two readers and the settling reading) "
                 "first. Stopping.")
    jm = json.loads(jm_path.read_text())
    if jm.get("set") != "all" or jm.get("items_sha256") != sha(items_path):
        sys.exit("pass2_all_judge_items.json differs from the file its manifest records. "
                 "Stopping.")
    if (jm.get("inputs_checked") or {}).get("matches_sha256") != checked_in["matches_sha256"]:
        sys.exit("The judge items were not drawn from the current full-set table. Stopping.")
    if jm.get("full_set_check") != fs:
        sys.exit("The full_set_check settings differ from the ones the items were drawn "
                 "with. Stopping.")
    doc = json.loads(items_path.read_text())
    items = doc["items"]
    if not items:
        sys.exit("The full set has no accepted match to check. Stopping.")
    p = paths_for("all")
    # the items must be the seeded draw itself: re-derived from the tables and the settings
    check_drawn_items("all", fs, p, doc, jm)
    drawn_for = {int(k): v for k, v in jm["item_strata"].items()}
    final, vrec = final_verdicts(items, args.reader_a, args.reader_b, args.settling)
    table = pd.read_parquet(p["matches"])
    if list(table.columns) != rp.MATCH_COLUMNS:
        sys.exit("matches_pass2_all.parquet does not have the second pass's columns. Stopping.")
    details = pd.read_parquet(p["details"], columns=["unit_id", "risk_flags"])
    acc_ids = set(table.loc[table["status"].eq("matched"), "unit_id"])
    flags_of = dict(zip(details["unit_id"], details["risk_flags"], strict=True))
    acc_flags = {u: unit_strata(flags_of[u]) for u in sorted(acc_ids)}
    item_flags = {int(i["item"]): acc_flags[str(i["unit_id"])] for i in items}
    rows = stratum_results(final, item_flags, acc_flags, fs, drawn_for)
    results = {r["stratum"]: r["result"] for r in rows}
    checked = apply_check(table, acc_flags, results)
    rejected = checked["status"].eq(REJECTED)
    for r in rows:
        held = [u for u, f in acc_flags.items() if r["stratum"] in f]
        r["units_rejected_holding_stratum"] = int(
            checked.set_index("unit_id").loc[held, "status"].eq(REJECTED).sum()
        ) if held else 0
    websearch = sorted(checked.loc[checked["status"].ne("matched"), "unit_id"])
    unmatched_before = p["unmatched"].read_text().split()
    if set(websearch) != set(unmatched_before) | set(checked.loc[rejected, "unit_id"]):
        sys.exit("The web-search list is not the units the second pass left plus the rejected "
                 "ones. Stopping.")
    strata_df = pd.DataFrame(rows)
    final_out = final.assign(
        stratum_drawn_for=final["item"].map(drawn_for),
        strata=final["item"].map(lambda i: "|".join(item_flags[int(i)])),
    )
    counts = {
        "input_units": len(checked),
        "accepted_before_check": len(acc_ids),
        "kept": int(checked["status"].eq("matched").sum()),
        "rejected_by_check": int(rejected.sum()),
        "unmatched_before_check": len(unmatched_before),
        "websearch_input_units": len(websearch),
        "items": len(final),
        "strata_passed": [r["stratum"] for r in rows if r["result"] == "pass"],
        "strata_failed": [r["stratum"] for r in rows if r["result"] == "fail"],
        "strata_empty": [r["stratum"] for r in rows if r["result"] == "empty"],
        "final_verdicts": {
            o_: int(final["verdict"].eq(o_).sum()) for o_ in VERDICT_OPTIONS
        },
    }
    rule = {
        "threshold": fs["threshold"],
        "share": "judged correct / judged, unsure counted as not correct; an item counts in "
        "every stratum its unit holds (the details table's risk_flags, none when empty)",
        "meets": "share >= threshold",
        "below_threshold": fs["below_threshold"],
        "final_verdict": vrec["rule"],
        "for_comparison": "share_correct_drawn_for_stratum: the share over the items drawn for "
        "the stratum alone; reported, not applied",
        "draw_checked": "the items are the seeded draw re-derived from the tables and settings",
        "affiliation_status": "kept as the affiliation answer gave it (matched) on rejected rows",
    }
    if not scratch:
        RECORDS.mkdir(parents=True, exist_ok=True)
    checked.to_parquet(partial(o["checked"]), index=False)
    partial(o["websearch_input"]).write_text("".join(f"{u}\n" for u in websearch))
    strata_df.to_csv(partial(o["strata_csv"]), index=False)
    final_out.to_csv(partial(o["items_csv"]), index=False)
    commit = head_commit()
    inputs = {
        "matches_pass2_all": {"path": rel(p["matches"]), "sha256": checked_in["matches_sha256"]},
        "pass2_details_all": {"path": rel(p["details"]), "sha256": checked_in["details_sha256"]},
        "unmatched_after_pass2_all": {"path": rel(p["unmatched"]),
                                      "sha256": checked_in["unmatched_sha256"]},
        "match_pass2_all_manifest": {"path": rel(p["manifest"]),
                                     "sha256": checked_in["manifest_sha256"]},
        "judge_items": {"path": rel(items_path), "sha256": sha(items_path)},
        "judge_items_manifest": {"path": rel(jm_path), "sha256": sha(jm_path)},
        "reader_a": vrec["reader_a"],
        "reader_b": vrec["reader_b"],
        "settling": vrec["settling"],
        "units_table": {"path": rel(UNITS), "sha256": sha(UNITS)},
    }
    for_assemble = {"--second": rel(o["checked"]), "--second-manifest": rel(o["manifest"])}
    report = {
        "set": "all",
        "step": "L3 second ROR pass: the full set's check (refinement (d))",
        "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "reader_model": fs["reader_model"],
        "readers": fs["readers"],
        "rule": rule,
        "counts": counts,
        "strata": rows,
        "verdicts": vrec,
        "pass2_run_id": m2.get("run_id"),
        "for_assemble": for_assemble,
    }
    partial(o["report_json"]).write_text(json.dumps(report, indent=2, default=str) + "\n")
    md = [
        "# L3 second ROR pass: the full set's check",
        "",
        f"Written {report['checked_at']} by scripts/revision/l3b_ror_pass2.py check --set all, "
        f"commit {commit[:10]}, from matches_pass2_all.parquet (sha256 "
        f"{checked_in['matches_sha256'][:12]}) and the blind readers' verdicts on "
        f"{len(final)} drawn items (settings: config/institutions_l3b_v2_1.yaml, "
        "second_pass.refinements.full_set_check).",
        "",
        f"Rule: per stratum, judged correct / judged (unsure counts as not correct; an item "
        f"counts in every stratum its unit holds); a stratum meets the threshold when that share "
        f"is at least {fs['threshold']}. Below it: {fs['below_threshold']}. Final verdict: "
        f"{vrec['rule']}. The items are the seeded draw, re-derived from the tables and the "
        "settings before any verdict was read. The last two columns, the share over the items "
        "drawn for the stratum alone, are for comparison and are not applied.",
        "",
        f"Accepted before the check: {counts['accepted_before_check']}; kept: {counts['kept']}; "
        f"rejected by the check: {counts['rejected_by_check']}. Units for the web search: "
        f"{counts['websearch_input_units']} (the {counts['unmatched_before_check']} the second "
        "pass left without a match, and the rejected ones).",
        "",
        "## By stratum",
        "",
        L3.md_table(strata_df),
        "",
        "## The two readers",
        "",
        f"Items {vrec['agreement']['items']}; agreed {vrec['agreement']['agreed']}; settled by "
        f"the third reading {vrec['agreement']['settled']}; share agreed "
        f"{vrec['agreement']['share_agreed']}; Cohen's kappa {vrec['agreement']['cohen_kappa']}.",
        "",
        "## Next step",
        "",
        "l3c_websearch.py prepare --set all --input " + rel(o["websearch_input"]) + "; later "
        "assemble --set all --second " + for_assemble["--second"] + " --second-manifest "
        + for_assemble["--second-manifest"] + " (the checked table, not "
        "matches_pass2_all.parquet).",
        "",
    ]
    partial(o["report_md"]).write_text("\n".join(md))
    files = [o[k] for k in ("checked", "websearch_input", "strata_csv", "items_csv",
                            "report_json", "report_md")]
    manifest = {
        "set": "all",
        "step": report["step"],
        "checked_at": report["checked_at"],
        "counts": counts,
        "strata_results": results,
        "rule": rule,
        "full_set_check": fs,
        "inputs": inputs,
        "checked_sha256": sha(partial(o["checked"])),
        "websearch_input_sha256": sha(partial(o["websearch_input"])),
        "files_sha256": {rel(f): sha(partial(f)) for f in files},
        "for_assemble": for_assemble,
        "settings": settings_of(sp, rcfg),
        "settings_sha256": ror.settings_sha(settings_of(sp, rcfg)),
        "l3b_config_sha256": sha(L3B_CONFIG),
        "script_sha256": sha(Path(__file__)),
        "modules_sha256": {f.name: sha(f) for f in modules()},
        "versions": versions(),
        "commit": commit,
    }
    partial(o["manifest"]).write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    publish([*files, o["manifest"]], scratch)  # the manifest last: it marks the step done
    print("\n".join(md))
    print(json.dumps({"checked": rel(o["checked"]), "manifest": rel(o["manifest"]),
                      **{k: counts[k] for k in ("kept", "rejected_by_check",
                                                "websearch_input_units")}}))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("match")
    m.add_argument("--set", choices=SETS, required=True)
    m.add_argument("--accept-errors", action="store_true")
    m.add_argument("--dry-run", action="store_true")
    m.add_argument("--show", type=int, default=20)
    m.add_argument("--out", type=Path)
    m.add_argument("--config", type=Path)
    m.add_argument("--every-unit", action="store_true")
    r = sub.add_parser("report")
    r.add_argument("--set", choices=SETS, required=True)
    r.add_argument("--out", type=Path)
    j = sub.add_parser("judge-items")
    j.add_argument("--set", choices=SETS, required=True)
    j.add_argument("--per-stratum", type=int)
    j.add_argument("--seed", type=int)
    j.add_argument("--out", type=Path)
    g = sub.add_parser("gate")
    g.add_argument("--set", choices=("pilot",), required=True)
    g.add_argument("--verdicts", type=Path)
    g.add_argument("--reader-a", type=Path)
    g.add_argument("--reader-b", type=Path)
    g.add_argument("--settling", type=Path)
    g.add_argument("--decision", choices=("accept", "reject"), required=True)
    g.add_argument("--out", type=Path)
    c = sub.add_parser("check")
    c.add_argument("--set", choices=("all",), required=True)
    c.add_argument("--reader-a", type=Path, required=True)
    c.add_argument("--reader-b", type=Path, required=True)
    c.add_argument("--settling", type=Path, required=True)
    c.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    cmds = {"match": cmd_match, "report": cmd_report, "judge-items": cmd_judge_items,
            "gate": cmd_gate, "check": cmd_check}
    cmds[args.cmd](args)


if __name__ == "__main__":
    main()
