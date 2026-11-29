"""Plan step L7a: the historical anchor. Score the May 2026 labels, and the v2.1 labels collapsed to
the 13 v1 labels through the crosswalk, against the 73 expert labels of the 100-string validation
file, on the same strings and under the same rules, once.

Settings: config/crosswalk_v2_to_v1.yaml. `crosswalk` encodes codebook v2 Section 5
(docs/revision/codebook_v2_draft.md; the codes are unchanged in v2.1) with its text branches;
`anchor` holds the scoring rules, fixed before scoring and copied into results.json and the
manifest (the script stops unless `anchor.rules` reads exactly the rules it implements):

  - An expert blank is not scored (the blank-as-Other rule is retired).
  - A failed May request is FAILED and a v2.1 UNRESOLVED stays UNRESOLVED: never a match.
  - Strings key to units by their exact raw text in the protocol's string map; otherwise through
    the L2 cleaning rules (units_v2.clean_string), so a string with and without an e-mail suffix,
    or with trailing punctuation, is the same unit or units.
  - Primary: the scored strings with exactly one unit. Secondary: every scored string; a
    multi-unit string is correct only if all its units collapse to the expert's v1 label; units
    collapsing to different labels are MIXED, a miss; units sharing one wrong label keep it.
  - V10 naming dentistry is Other. V23 naming a medical school is General_Clinical_Medicine. The
    registry branch (V23 in a healthcare organization) needs L3 and is not applied: a V23 unit the
    text branch does not decide waits on it (General_Clinical_Medicine or Other). A string is
    pending only when its match depends on that outcome; pending strings are left out of the
    headline (determinate) set and reported separately, with bounds on all strings. A string
    that misses under every outcome is a miss now.

Inputs, each checked:
  the validation file  Reports/validation/...n100_labeled.xlsx: 100 items numbered 1 to 100, the
                       expected number of expert labels, every label a v1 display name, the
                       definitions sheet naming exactly the 13 display names
  the May labels       data/llm/results/affiliation_classifications.parquet, found by exact string,
                       each against its cached response (status, label, confidence, cache key,
                       text by hash) and against the file's "AI domain (hidden)" and "AI confidence
                       (hidden)" columns; every difference is reported, without affiliation text
  the v2.1 labels      data/labels_v2/runs_v2_1/full/final_labels.parquet with the human audit's
                       overrides, through the analysis's own guards (check_manifest against the
                       frozen protocol's lock, label_codes); the run and the overrides must be the
                       ones the audit drew from and wrote (outputs_v2/l6_audit)
  the units            the protocol's string map and unit table; the units found by exact string
                       must equal the L2 rules' units; every unit must be in the run

Written once to outputs_v2/l7a_anchor/ (each file under a .partial name, then renamed and made
read-only; the manifest goes last): cases.csv (one row per item: item number, codes and labels,
no affiliation text), confusion.csv, results.json and manifest.json (sha256 of every input and
output, the commit, library versions, the settings hash). A production run needs the three
statuses in the settings to read decided and everything under scripts/revision, config and src
committed (checked at the start and again when the manifest is written), and refuses if any
output exists. run() applies these guards itself, whoever calls it.

Usage:
    python scripts/revision/l7a_anchor.py
    python scripts/revision/l7a_anchor.py --dry-run --out DIR    (no clean-tree, status or
                                                                  commit checks; DIR outside the
                                                                  project and holding none of the
                                                                  outputs; files left writable)
"""

import argparse
import hashlib
import itertools
import json
import math
import os
import random
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import openpyxl
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import analysis_v2_1, labeling_v2, units_v2  # noqa: E402
from ai_diabetology.analysis_v2_1 import (  # noqa: E402
    GuardError,
    check_manifest,
    label_codes,
    wilson_clipped,
)
from ai_diabetology.labeling_v2 import bootstrap_kappa_ci, cohen_kappa  # noqa: E402
from ai_diabetology.units_v2 import clean_string, unit_id  # noqa: E402

SETTINGS = ROOT / "config/crosswalk_v2_to_v1.yaml"
OUT_REL = Path("outputs_v2/l7a_anchor")
OUT = ROOT / OUT_REL
CLEAN_PATHS = ("scripts/revision", "config", "src")
CODES = tuple(f"V{i:02d}" for i in range(1, 24))
FAILED = "FAILED"
UNRESOLVED = "UNRESOLVED"
MIXED = "MIXED"
PENDING = "PENDING_REGISTRY"
RULES = ("primary", "secondary")
SETS = ("determinate", "all_pending_miss", "all_pending_best_case", "may_completed")
OUTPUTS = ("cases.csv", "confusion.csv", "results.json", "manifest.json")
STATUS_PATHS = (("crosswalk",), ("crosswalk", "text_branches"), ("anchor",))
STATUS_VALUES = ("proposed", "decided")
# The rules this script implements, as the settings must state them (anchor.rules).
IMPLEMENTED_RULES = {
    "expert_blank": "not_scored",
    "may_failed": "miss",
    "v2_1_unresolved": "miss",
    "string_to_units": "exact_string_then_l2_rules",
    "primary": "single_unit_strings",
    "secondary": "all_units_must_match",
    "multi_unit_shared_label": "kept",
    "v23_pending": "registry_dependent_outcome",
    "text_branches": "per_unit",
    "may_same_strings": "same_strings",
}
# The code each text branch belongs to, as Section 5 gives it.
BRANCH_CODES = {
    "V10_dentistry": "V10",
    "V23_medical_school": "V23",
    "V23_registry_healthcare": "V23",
}


# --------------------------------------------------------------------------------------
# Small helpers (the project's write-once conventions, as in l3_ror.py)
# --------------------------------------------------------------------------------------


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def text_sha(text: Any) -> str | None:
    """sha256 of a text, so a difference can be recorded without the text itself."""
    if text is None:
        return None
    return "sha256:" + hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def git(*args: str, root: Path = ROOT) -> str:
    """git's output. Stops on any git error: a failed `git status` must never read as clean."""
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        sys.exit(f"git {args[0]} failed (exit {r.returncode}). Run this inside the work tree.")
    return r.stdout.strip()


def head_commit(root: Path = ROOT) -> str:
    commit = git("rev-parse", "HEAD", root=root)
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        sys.exit("git rev-parse HEAD gave no commit. Stopping.")
    return commit


def require_clean(what: str, root: Path = ROOT) -> str:
    """Stop unless every revision script, config file and pipeline module is committed; the
    commit."""
    if git("status", "--porcelain", "--", *CLEAN_PATHS, root=root):
        sys.exit(f"Commit everything under {', '.join(CLEAN_PATHS)} before {what}.")
    return head_commit(root)


def tree_state(root: Path, dry_run: bool, start_commit: str | None = None) -> dict[str, Any]:
    """The commit and whether the tree is clean, found now. A production run checks the tree
    again (other sessions share it) and stops if it is dirty or HEAD moved since the start; a dry
    run records what it finds, None outside a work tree."""
    if not dry_run:
        commit = require_clean("writing the anchor's manifest", root)
        if start_commit is not None and commit != start_commit:
            sys.exit("HEAD moved while the anchor was scored. Nothing is published. Stopping.")
        return {"commit": commit, "tree_clean": True, "clean_paths": list(CLEAN_PATHS)}
    try:
        r = [
            subprocess.run(
                ["git", *a], cwd=root, capture_output=True, text=True, check=True
            ).stdout.strip()
            for a in (("rev-parse", "HEAD"), ("status", "--porcelain", "--", *CLEAN_PATHS))
        ]
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None, "tree_clean": None, "clean_paths": list(CLEAN_PATHS)}
    return {"commit": r[0], "tree_clean": not r[1], "clean_paths": list(CLEAN_PATHS)}


def rel(path: Path, root: Path = ROOT) -> str:
    path = Path(path).resolve()
    return str(path.relative_to(root)) if path.is_relative_to(root) else str(path)


def partial(path: Path) -> Path:
    """Where a write-once file is written before it is renamed into place."""
    return path.with_name(path.name + ".partial")


def publish(paths: list[Path], read_only: bool) -> None:
    """Rename each written .partial file into place, in the order given (the manifest last),
    read-only first when read_only. Never replaces a file already there."""
    there = [f for f in paths if f.exists()]
    if there:
        sys.exit(f"{there[0].name} appeared in the output folder during the run. Stopping.")
    if read_only:
        for f in paths:
            partial(f).chmod(0o444)
    for f in paths:
        os.replace(partial(f), f)


def versions() -> dict[str, str]:
    return {
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "openpyxl": openpyxl.__version__,
        "pandas": pd.__version__,
        "pyyaml": yaml.__version__,
    }


def module_hashes() -> dict[str, str]:
    """The pipeline modules this script's numbers depend on (units_v2 imports geography)."""
    mods = [analysis_v2_1, labeling_v2, units_v2]
    files = [Path(m.__file__) for m in mods] + [Path(units_v2.__file__).with_name("geography.py")]
    return {rel(f): sha(f) for f in files}


def fold(text: str) -> str:
    """Unicode folded to ASCII, casefolded, spacing collapsed: the form the text branches match."""
    t = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", t.casefold()).strip()


# --------------------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------------------


def load_settings(path: Path = SETTINGS) -> dict[str, Any]:
    return yaml.safe_load(Path(path).read_text())


def _block(cfg: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    b: Any = cfg
    for k in keys:
        b = (b or {}).get(k) if isinstance(b, dict) else None
    return b if isinstance(b, dict) else {}


def without_status(cfg: dict[str, Any]) -> dict[str, Any]:
    """The settings without the three status fields (and nothing else)."""
    out = json.loads(json.dumps(cfg))
    for keys in STATUS_PATHS:
        _block(out, keys).pop("status", None)
    return out


def settings_sha(cfg: dict[str, Any]) -> str:
    """sha256 of every setting but the three statuses, in canonical JSON."""
    blob = json.dumps(without_status(cfg), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def statuses(cfg: dict[str, Any]) -> dict[str, Any]:
    return {".".join(keys): _block(cfg, keys).get("status") for keys in STATUS_PATHS}


def require_decided(cfg: dict[str, Any]) -> None:
    s = statuses(cfg)
    if any(v != "decided" for v in s.values()):
        sys.exit(
            f"The settings read {s}. Proposed rules are confirmed by Uday and every status is set "
            "to decided before the production run. (--dry-run skips this.)"
        )


def v1_labels_of_protocol(protocol: dict[str, Any]) -> list[str]:
    """The 13 v1 labels: the submitted protocol's categories and its fallback label."""
    c = protocol["classification"]
    return [x["label"] for x in c["categories"]] + [c["fallback_label"]]


def check_settings(cfg: dict[str, Any], v1_protocol_labels: list[str]) -> None:
    """Stop unless the settings are complete and are what this script implements: one crosswalk
    row per code V01-V23, every target a v1 label (V23 alone conditional), a display name per v1
    label, the v1 labels those of the submitted protocol, each text branch on Section 5's code,
    the registry branch not applied (this script does not read L3's table yet), the rules exactly
    the implemented ones, and the bootstrap settings whole numbers."""
    for name, value in statuses(cfg).items():
        if value not in STATUS_VALUES:
            sys.exit(f"The status of {name} reads {value!r}, not one of {STATUS_VALUES}.")
    cw = cfg["crosswalk"]
    labels = list(cw["v1_labels"])
    if sorted(labels) != sorted(v1_protocol_labels) or len(labels) != 13:
        sys.exit("The crosswalk's v1 labels are not the 13 of config/protocol.yaml. Stopping.")
    if tuple(cw["codes"]) != CODES:
        sys.exit("The crosswalk does not list the codes V01 to V23, once each, in order. Stopping.")
    for code, target in cw["codes"].items():
        if code == "V23":
            if target is not None:
                sys.exit("V23 has no fixed v1 label: its text and registry branches decide.")
        elif target not in labels:
            sys.exit(f"{code} crosswalks to {target!r}, not a v1 label. Stopping.")
    names = cw["display_names"]
    if sorted(names) != sorted(labels) or len(set(names.values())) != len(labels):
        sys.exit("The display names are not one distinct name per v1 label. Stopping.")
    tb = cw["text_branches"]
    for key, code in BRANCH_CODES.items():
        if tb[key].get("code") != code:
            got = tb[key].get("code")
            sys.exit(f"The {key} branch is Section 5's branch of {code}, not {got}. Stopping.")
        if tb[key]["v1_label"] not in labels:
            sys.exit(f"The {key} branch targets a label that is not v1. Stopping.")
    if tb["V23_otherwise"] not in labels:
        sys.exit("The V23 otherwise branch targets a label that is not v1. Stopping.")
    applied = tb["V23_registry_healthcare"].get("applied")
    if not isinstance(applied, bool):
        sys.exit(f"The registry branch's `applied` reads {applied!r}: it must be true or false.")
    if applied:
        sys.exit(
            "The registry branch reads applied: true, but this script does not yet read L3's "
            "unit-institution table or pass each unit's registry types: every V23 unit outside "
            "the medical-school branch would fall to Other. Add that first. Stopping."
        )
    for p in tb["V10_dentistry"]["patterns"]:
        re.compile(p)
    MedicalSchool.from_settings(tb["V23_medical_school"])
    a = cfg["anchor"]
    if a.get("rules") != IMPLEMENTED_RULES:
        sys.exit(
            f"anchor.rules reads {a.get('rules')}; this script implements {IMPLEMENTED_RULES}. "
            "A rule changed in the settings alone would be recorded but not applied. Stopping."
        )
    if set(a.get("rules_text") or {}) != set(IMPLEMENTED_RULES):
        sys.exit("anchor.rules_text does not describe each rule once. Stopping.")
    boot = a["bootstrap"]
    if any(type(boot.get(k)) is not int or boot[k] < 1 for k in ("resamples", "seed", "min_n")):
        sys.exit("The bootstrap settings must be positive whole numbers. Stopping.")
    if set(a.get("notes") or {}) != {"not_held_out", "paired_difference"}:
        sys.exit("anchor.notes must hold not_held_out and paired_difference. Stopping.")


# --------------------------------------------------------------------------------------
# The crosswalk
# --------------------------------------------------------------------------------------


def _alt(words: list[str]) -> str:
    """A regex alternation of literal phrases, longest first."""
    return "|".join(re.escape(w) for w in sorted(set(words), key=len, reverse=True))


@dataclass(frozen=True)
class SchoolOfFields:
    """'<school> of <fields>' with medicine among the fields and none excluded, in any order."""

    pattern: re.Pattern[str]
    medicine: re.Pattern[str]
    excluded: re.Pattern[str]

    @classmethod
    def from_settings(cls, s: dict[str, Any]) -> "SchoolOfFields":
        if not s["medicine"]:
            raise GuardError("A medical-school field list needs at least one medicine term.")
        fields = [*s["medicine"], *s["other_fields"], *s["excluded_fields"]]
        item = _alt(fields)
        sep = f"(?:{_alt(s['separators'])})"
        if s["medicine_before_separator"]:
            # "medical" alone only when another listed field follows it
            item = f"(?:{item}|(?:{_alt(s['medicine_before_separator'])})(?={sep}(?:{item})\\b))"
        else:
            item = f"(?:{item})"
        if not isinstance(s["name_word_before_join"], bool):
            raise GuardError("name_word_before_join must be true or false.")
        word = r"(?: [a-z]+)?" if s["name_word_before_join"] else ""
        body = (
            rf"\b(?:{_alt(s['schools'])}){word} (?:{_alt(s['joins'])}) "
            rf"(?P<fields>{item}\b(?:{sep}{item}\b)*)"
        )
        medicine = [*s["medicine"], *s["medicine_before_separator"]]
        return cls(
            pattern=re.compile(body),
            medicine=re.compile(rf"\b(?:{_alt(medicine)})\b"),
            excluded=re.compile(rf"\b(?:{_alt(s['excluded_fields'])})\b"),
        )

    def search(self, text: str) -> str | None:
        for m in self.pattern.finditer(text):
            f = m.group("fields")
            if self.medicine.search(f) and not self.excluded.search(f):
                return m.group(0)
        return None


@dataclass(frozen=True)
class MedicalSchool:
    """Whether a folded unit text names a medical school: a name pattern, or a school of fields."""

    names: tuple[re.Pattern[str], ...]
    of_fields: tuple[SchoolOfFields, ...]

    @classmethod
    def from_settings(cls, b: dict[str, Any]) -> "MedicalSchool":
        return cls(
            names=tuple(re.compile(p) for p in b["name_patterns"]),
            of_fields=tuple(SchoolOfFields.from_settings(g) for g in b["of_fields"]),
        )

    def search(self, text: str) -> str | None:
        """The medical school's name as matched in the folded text, None when there is none."""
        for p in self.names:
            m = p.search(text)
            if m:
                return m.group(0)
        for g in self.of_fields:
            hit = g.search(text)
            if hit:
                return hit
        return None


@dataclass(frozen=True)
class Crosswalk:
    codes: dict[str, str | None]
    dentistry: re.Pattern[str]
    medical_school: MedicalSchool
    registry_types: frozenset[str]
    registry_applied: bool
    v23_otherwise: str
    v10_dentistry_label: str
    v23_school_label: str
    v23_registry_label: str

    @classmethod
    def from_settings(cls, cfg: dict[str, Any]) -> "Crosswalk":
        cw = cfg["crosswalk"]
        tb = cw["text_branches"]
        reg = tb["V23_registry_healthcare"]
        if not isinstance(reg["applied"], bool):
            raise GuardError(f"The registry branch's `applied` reads {reg['applied']!r}.")
        return cls(
            codes=dict(cw["codes"]),
            dentistry=re.compile("|".join(tb["V10_dentistry"]["patterns"])),
            medical_school=MedicalSchool.from_settings(tb["V23_medical_school"]),
            registry_types=frozenset(reg["registry_types"]),
            registry_applied=reg["applied"],
            v23_otherwise=tb["V23_otherwise"],
            v10_dentistry_label=tb["V10_dentistry"]["v1_label"],
            v23_school_label=tb["V23_medical_school"]["v1_label"],
            v23_registry_label=reg["v1_label"],
        )

    def collapse(
        self, code: str, text: str, registry_types: frozenset[str] | None = None
    ) -> tuple[str, str]:
        """(v1 label, branch) for one unit. UNRESOLVED stays UNRESOLVED. A V23 unit the text
        branch does not decide is PENDING_REGISTRY while the registry branch is not applied; once
        it is applied, its registry types must be given (an empty set: no registry type)."""
        if code == UNRESOLVED:
            return UNRESOLVED, "unresolved"
        if code not in self.codes:
            raise GuardError(f"Unknown code {code!r}: the crosswalk covers V01-V23 only.")
        t = fold(text)
        if code == "V10" and self.dentistry.search(t):
            return self.v10_dentistry_label, "V10_dentistry"
        if code == "V23":
            if self.medical_school.search(t):
                return self.v23_school_label, "V23_medical_school"
            if not self.registry_applied:
                return PENDING, "V23_pending_registry"
            if registry_types is None:
                raise GuardError(
                    "The registry branch is applied but this unit's registry types were not "
                    "given: it would fall to Other unseen."
                )
            if registry_types & self.registry_types:
                return self.v23_registry_label, "V23_registry_healthcare"
            return self.v23_otherwise, "V23_otherwise"
        return str(self.codes[code]), "table"

    def registry_outcomes(self) -> tuple[str, str]:
        """The labels a pending unit can still take: registry healthcare, or otherwise."""
        return (self.v23_registry_label, self.v23_otherwise)


def string_label(unit_labels: list[str]) -> str:
    """One label per string: its units' common label, MIXED when they differ, PENDING_REGISTRY
    when any unit waits on the registry."""
    if not unit_labels:
        raise GuardError("A string with no unit cannot be scored.")
    if PENDING in unit_labels:
        return PENDING
    return unit_labels[0] if len(set(unit_labels)) == 1 else MIXED


def resolutions(unit_labels: list[str], cw: Crosswalk) -> list[str]:
    """Every label the string can still take once the registry decides each pending unit
    (healthcare or otherwise), sorted; one label when no unit is pending."""
    pend = [i for i, x in enumerate(unit_labels) if x == PENDING]
    if not pend:
        return [string_label(unit_labels)]
    out = set()
    for choice in itertools.product(cw.registry_outcomes(), repeat=len(pend)):
        labs = list(unit_labels)
        for i, c in zip(pend, choice, strict=True):
            labs[i] = c
        out.add(string_label(labs))
    return sorted(out)


def settled_label(unit_labels: list[str], cw: Crosswalk) -> str:
    """The string's label: the one it takes under every registry outcome, else PENDING_REGISTRY."""
    possible = resolutions(unit_labels, cw)
    return possible[0] if len(possible) == 1 else PENDING


def best_case(unit_labels: list[str], expert: str, cw: Crosswalk) -> str:
    """The expert's label when some registry outcome gives it, else the settled label."""
    return expert if expert in resolutions(unit_labels, cw) else settled_label(unit_labels, cw)


def registry_dependent(unit_labels: list[str], expert: str, cw: Crosswalk) -> bool:
    """Whether the string's match with the expert depends on the registry branch: some outcome
    matches and some does not."""
    possible = resolutions(unit_labels, cw)
    return len(possible) > 1 and expert in possible


# --------------------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Paths:
    root: Path
    settings: Path
    v1_protocol: Path
    validation: Path
    may_results: Path
    cache_dir: Path
    run: Path
    run_manifest: Path
    protocol: Path
    lock: Path
    units: Path
    string_units: Path
    overrides: Path
    audit_draw_manifest: Path
    audit_score: Path

    @classmethod
    def from_settings(cls, root: Path, settings: Path, cfg: dict[str, Any]) -> "Paths":
        a = cfg["anchor"]
        v2 = a["v2_1_labels"]
        protocol = root / v2["protocol"]
        proto = yaml.safe_load(protocol.read_text())
        run = root / v2["run"]
        return cls(
            root=root,
            settings=settings,
            v1_protocol=root / cfg["crosswalk"]["v1_protocol"],
            validation=root / a["validation_file"],
            may_results=root / a["may_labels"]["results"],
            cache_dir=root / a["may_labels"]["cache_dir"],
            run=run,
            run_manifest=run.parent / "manifest.json",
            protocol=protocol,
            lock=protocol.with_name(protocol.stem + ".lock.json"),
            units=root / proto["units"]["table"],
            string_units=root / proto["units"]["string_map"],
            overrides=root / v2["overrides"],
            audit_draw_manifest=root / v2["audit_draw_manifest"],
            audit_score=root / v2["audit_score"],
        )

    def inputs(self) -> dict[str, Path]:
        names = (
            "settings v1_protocol validation may_results run run_manifest protocol lock units "
            "string_units overrides audit_draw_manifest audit_score"
        ).split()
        return {n: getattr(self, n) for n in names}


def read_validation(path: Path, cfg: dict[str, Any]) -> pd.DataFrame:
    """The validation sheet as item, string, expert (v1 label or ''), file_may_display and
    file_may_confidence, after every check of the file's shape."""
    a, cw = cfg["anchor"], cfg["crosswalk"]
    col = a["columns"]
    names = cw["display_names"]
    to_v1 = {v: k for k, v in names.items()}
    defs = pd.read_excel(path, sheet_name=a["definitions_sheet"])
    shown = sorted(defs.iloc[:, 0].dropna().astype(str).str.strip())
    if shown != sorted(names.values()):
        sys.exit("The definitions sheet does not name exactly the 13 v1 display names. Stopping.")
    v = pd.read_excel(path, sheet_name=a["sheet"])
    missing = [c for c in col.values() if c not in v.columns]
    if missing:
        sys.exit(f"The validation sheet lacks the columns {missing}. Stopping.")
    items = pd.to_numeric(v[col["item"]], errors="coerce")
    if len(v) != int(a["n_items"]) or sorted(items) != list(range(1, int(a["n_items"]) + 1)):
        sys.exit(f"The validation sheet is not items 1 to {a['n_items']}, once each. Stopping.")
    expert = v[col["expert"]].map(lambda x: "" if pd.isna(x) else str(x).strip())
    unknown = sorted(set(expert[expert.ne("")]) - set(to_v1))
    if unknown:
        sys.exit(f"Expert labels that are not v1 display names: {unknown}. Stopping.")
    if int(expert.ne("").sum()) != int(a["expected_expert_labels"]):
        sys.exit(
            f"The file holds {int(expert.ne('').sum())} expert labels, not the "
            f"{a['expected_expert_labels']} expected. Stopping."
        )
    out = pd.DataFrame(
        {
            "item": items.astype(int),
            "string": v[col["string"]].astype(str),
            "expert_v1": expert.map(lambda x: to_v1.get(x, "")),
            "file_may_display": v[col["may_label"]].map(
                lambda x: "" if pd.isna(x) else str(x).strip()
            ),
            "file_may_confidence": pd.to_numeric(v[col["may_confidence"]], errors="coerce"),
        }
    )
    return out.sort_values("item").reset_index(drop=True)


def cache_file(response_path: str, root: Path, cache_rel: str) -> Path:
    """The cached response, re-rooted under this project's cache directory: the results table
    records absolute paths, from wherever the May run was made."""
    p = str(response_path).replace("\\", "/")
    marker = "/" + cache_rel.strip("/") + "/"
    if marker not in p:
        raise GuardError(f"A recorded response path lies outside {cache_rel}.")
    return root / cache_rel / p.rsplit(marker, 1)[1]


def may_labels(
    val: pd.DataFrame, results: pd.DataFrame, root: Path, cache_rel: str, failed_status: str
) -> tuple[pd.DataFrame, list[dict[str, Any]], dict[str, str]]:
    """Per item: the May status, the recorded label and confidence, and the label as scored (FAILED
    for a failed request); the differences between the results table and each cached response
    (an affiliation text by its sha256 only); and the sha256 of every cached response read."""
    if not results["affiliation_text"].is_unique:
        sys.exit("The May results list a string more than once. Stopping.")
    r = results.set_index("affiliation_text")
    missing = sorted(val.loc[~val["string"].isin(r.index), "item"])
    if missing:
        sys.exit(f"Items {missing} have no May label by exact string. Stopping.")
    rows, diffs, hashes = [], [], {}
    for item, s in zip(val["item"], val["string"], strict=True):
        x = r.loc[s]
        f = cache_file(x["response_path"], root, cache_rel)
        if not f.exists():
            sys.exit(f"Item {item}: the cached response is missing. Stopping.")
        hashes[rel(f, root)] = sha(f)
        c = json.loads(f.read_text())
        parsed = c.get("parsed") or {}
        checks = {
            "status": (x["status"], c.get("status")),
            "label": (x["label"], parsed.get("label")),
            "cache_key": (x["cache_key"], c.get("cache_key")),
        }
        if f.stem != x["cache_key"]:
            checks["file_name"] = (x["cache_key"], f.stem)
        for field, (want, got) in checks.items():
            if want != got:
                diffs.append({"item": int(item), "field": field, "results": want, "cache": got})
        if c.get("affiliation_text") != s:
            diffs.append(
                {
                    "item": int(item),
                    "field": "affiliation_text",
                    "results": text_sha(s),
                    "cache": text_sha(c.get("affiliation_text")),
                }
            )
        conf = parsed.get("confidence")
        if conf is None or not np.isclose(float(conf), float(x["confidence"]), atol=1e-9):
            diffs.append(
                {
                    "item": int(item),
                    "field": "confidence",
                    "results": x["confidence"],
                    "cache": conf,
                }
            )
        failed = x["status"] == failed_status
        rows.append(
            {
                "item": int(item),
                "may_status": str(x["status"]),
                "may_recorded": str(x["label"]),
                "may_confidence": float(x["confidence"]),
                "may_v1": FAILED if failed else str(x["label"]),
            }
        )
    return pd.DataFrame(rows), diffs, hashes


def may_vs_file(val: pd.DataFrame, may: pd.DataFrame, cfg: dict[str, Any]) -> list[dict]:
    """Every difference between the May label recorded in the results table and the validation
    file's hidden model columns (label as display name, confidence)."""
    names = cfg["crosswalk"]["display_names"]
    m = val.merge(may, on="item", validate="one_to_one")
    out = []
    for _, x in m.iterrows():
        shown = names.get(x["may_recorded"], x["may_recorded"])
        if shown != x["file_may_display"]:
            out.append(
                {
                    "item": int(x["item"]),
                    "field": "label",
                    "file": x["file_may_display"],
                    "results": shown,
                }
            )
        fc = x["file_may_confidence"]
        if pd.isna(fc) or not np.isclose(float(fc), float(x["may_confidence"]), atol=1e-9):
            out.append(
                {
                    "item": int(x["item"]),
                    "field": "confidence",
                    "file": None if pd.isna(fc) else float(fc),
                    "results": float(x["may_confidence"]),
                }
            )
    return out


def string_units_for(
    val: pd.DataFrame, string_map: pd.DataFrame, unit_ids: set[str]
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Per item: its units in order and how they were found. An exact raw string in the string map
    gives its parts; otherwise the L2 rules give them. For an exact string the two must agree;
    every unit must be in the unit table."""
    hits = string_map.loc[string_map["raw_string"].isin(set(val["string"]))]
    by_raw = {
        raw: list(g.sort_values("part_index")["unit_id"])
        for raw, g in hits.groupby("raw_string", sort=False)
    }
    rows, agree = [], 0
    for item, s in zip(val["item"], val["string"], strict=True):
        by_rules = [unit_id(u) for u in clean_string(s).units]
        if s in by_raw:
            ids, route = by_raw[s], "exact"
            if ids != by_rules:
                sys.exit(f"Item {item}: the string map and the L2 rules disagree. Stopping.")
            agree += 1
        else:
            ids, route = by_rules, "l2_rules"
        if not ids:
            sys.exit(f"Item {item}: the string has no unit (e-mail only?). Stopping.")
        unknown = [u for u in ids if u not in unit_ids]
        if unknown:
            sys.exit(f"Item {item}: units {unknown} are not in the unit table. Stopping.")
        rows.append({"item": int(item), "unit_ids": ids, "key_route": route})
    out = pd.DataFrame(rows)
    counts = {
        "exact": int(out["key_route"].eq("exact").sum()),
        "l2_rules": int(out["key_route"].eq("l2_rules").sum()),
        "exact_equal_to_l2_rules": agree,
    }
    return out, counts


def v2_1_codes(p: Paths) -> tuple[pd.Series, pd.DataFrame, dict[str, Any]]:
    """unit_id -> final code with the audit's overrides, after the analysis's guards; the
    overrides; and the record of the checks."""
    labels = pd.read_parquet(p.run, columns=["unit_id", "final_code", "status"])
    manifest = json.loads(p.run_manifest.read_text())
    lock = json.loads(p.lock.read_text())
    problems = check_manifest(
        manifest, lock, p.protocol.name, units_sha256=sha(p.units), n_labels=len(labels)
    )
    if (lock.get("hashes") or {}).get(p.protocol.name) != sha(p.protocol):
        problems.append(f"{p.protocol.name}: the file on disk differs from the lock")
    drawn = json.loads(p.audit_draw_manifest.read_text()).get("derived") or {}
    if drawn.get("final_labels_sha256") != sha(p.run):
        problems.append("the run's labels differ from the ones the human audit drew from")
    written = json.loads(p.audit_score.read_text()).get("files") or {}
    if written.get(rel(p.overrides, p.root)) != sha(p.overrides):
        problems.append("the overrides differ from the ones the human audit wrote")
    if problems:
        sys.exit("The v2.1 labels are not the locked, audited ones: " + "; ".join(problems))
    overrides = pd.read_parquet(p.overrides, columns=["unit_id", "code"])
    try:
        codes = label_codes(labels, overrides)
    except GuardError as e:
        sys.exit(f"The analysis's guard refuses the labels: {e} Stopping.")
    record = {
        "run": manifest.get("run"),
        "units_labeled": len(labels),
        "status_counts": labels["status"].value_counts().sort_index().to_dict(),
        "overrides_in_file": len(overrides),
        "checks_passed": [
            "run finished; one row per prepared unit (analysis_v2_1.check_run_finished)",
            "run manifest hashes equal the frozen protocol's lock; unit table on disk equals it",
            "protocol file on disk equals the lock",
            "labels are the ones the human audit drew from (l6 draw manifest)",
            "overrides are the ones the human audit wrote (l6 score results)",
            "overrides accepted by analysis_v2_1.label_codes",
        ],
    }
    return codes, overrides, record


# --------------------------------------------------------------------------------------
# Cases and scores
# --------------------------------------------------------------------------------------


def build_cases(
    val: pd.DataFrame,
    units_of: pd.DataFrame,
    may: pd.DataFrame,
    codes: pd.Series,
    unit_text: pd.Series,
    overridden: set[str],
    cw: Crosswalk,
) -> pd.DataFrame:
    """One row per item: whether it is scored, its units' codes and v1 labels, the labels the
    string can still take, its v2.1 and May labels, and whether each matches the expert."""
    if cw.registry_applied:
        sys.exit("The registry branch is applied, but no unit's registry types are read. Stopping.")
    m = val.merge(units_of, on="item", validate="one_to_one").merge(
        may, on="item", validate="one_to_one"
    )
    rows = []
    for _, x in m.iterrows():
        ids = list(x["unit_ids"])
        missing = [u for u in ids if u not in codes.index]
        if missing:
            sys.exit(f"Item {x['item']}: units {missing} have no v2.1 label. Stopping.")
        unit_codes = [str(codes[u]) for u in ids]
        collapsed = [cw.collapse(c, unit_text[u]) for c, u in zip(unit_codes, ids, strict=True)]
        unit_v1 = [lab for lab, _ in collapsed]
        expert = str(x["expert_v1"])
        scored = expert != ""
        label = settled_label(unit_v1, cw)
        pending = scored and registry_dependent(unit_v1, expert, cw)
        rows.append(
            {
                "item": int(x["item"]),
                "scored": scored,
                "expert_v1": expert,
                "n_units": len(ids),
                "key_route": x["key_route"],
                "unit_ids": ";".join(ids),
                "v2_1_codes": ";".join(unit_codes),
                "overrides_applied": sum(u in overridden for u in ids),
                "v2_1_unit_v1": ";".join(unit_v1),
                "v2_1_branches": ";".join(b for _, b in collapsed),
                "has_v23": "V23" in unit_codes,
                "registry_units": sum(lab == PENDING for lab in unit_v1),
                "v2_1_possible": ";".join(resolutions(unit_v1, cw)),
                "pending_registry": pending,
                "v2_1_v1": label,
                "v2_1_best_case": best_case(unit_v1, expert, cw) if scored else label,
                "may_status": x["may_status"],
                "may_recorded": x["may_recorded"],
                "may_v1": x["may_v1"],
                "primary": scored and len(ids) == 1,
                "secondary": scored,
                "v2_1_match": scored and label == expert,
                "may_match": scored and x["may_v1"] == expert,
            }
        )
    return pd.DataFrame(rows).sort_values("item").reset_index(drop=True)


def agreement(x: list[str], y: list[str], boot: dict[str, Any]) -> dict[str, Any]:
    """Exact agreement with its Wilson 95% CI and Cohen's kappa with its bootstrap 95% CI (from
    boot['min_n'] strings), unrounded, for two label lists in item order."""
    n = len(x)
    k = int(sum(a == b for a, b in zip(x, y, strict=True)))
    out: dict[str, Any] = {"n": n, "agree": k, "agreement": k / n if n else None}
    if n:
        out["agreement_ci95"] = list(wilson_clipped(k, n))
        out["kappa"] = cohen_kappa(x, y)
    if n >= int(boot["min_n"]):
        out["kappa_ci95"] = list(
            bootstrap_kappa_ci(x, y, n_boot=int(boot["resamples"]), seed=int(boot["seed"]))
        )
    return out


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value: the binomial test of b against b + c at one half."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2**n
    return min(1.0, 2 * tail)


def paired(expert: list[str], v: list[str], m: list[str], boot: dict[str, Any]) -> dict[str, Any]:
    """The two label sets against the expert on the same strings: the 2 x 2 counts, the difference
    in agreement (v2.1 minus May) with its paired bootstrap 95% CI (resampling strings, as
    labeling_v2.bootstrap_kappa_ci does, from boot['min_n'] strings), and the exact McNemar test."""
    a = [int(e == x) for e, x in zip(expert, v, strict=True)]
    b = [int(e == x) for e, x in zip(expert, m, strict=True)]
    n = len(a)
    counts = {
        "both_correct": sum(x & y for x, y in zip(a, b, strict=True)),
        "only_v2_1": sum(x & (1 - y) for x, y in zip(a, b, strict=True)),
        "only_may": sum((1 - x) & y for x, y in zip(a, b, strict=True)),
        "neither": sum((1 - x) & (1 - y) for x, y in zip(a, b, strict=True)),
    }
    out: dict[str, Any] = {
        **counts,
        "v2_1_minus_may": (sum(a) - sum(b)) / n if n else None,
        "mcnemar_exact_p": mcnemar_exact(counts["only_v2_1"], counts["only_may"]),
    }
    if n >= int(boot["min_n"]):
        rng = random.Random(int(boot["seed"]))
        d = [x - y for x, y in zip(a, b, strict=True)]
        vals = sorted(
            sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(int(boot["resamples"]))
        )
        out["v2_1_minus_may_ci95"] = [
            vals[int(0.025 * len(vals))],
            vals[min(len(vals) - 1, int(0.975 * len(vals)))],
        ]
    return out


def set_rows(cases: pd.DataFrame, rule: str, name: str) -> tuple[pd.DataFrame, str]:
    """The strings of one rule and set, and the v2.1 label column it scores."""
    base = cases.loc[cases[rule]]
    if name == "determinate":
        return base.loc[~base["pending_registry"]], "v2_1_v1"
    if name == "all_pending_miss":
        return base, "v2_1_v1"
    if name == "all_pending_best_case":
        return base, "v2_1_best_case"
    if name == "may_completed":
        d = base.loc[~base["pending_registry"]]
        return d.loc[d["may_v1"].ne(FAILED)], "v2_1_v1"
    raise ValueError(name)


def scores(cases: pd.DataFrame, boot: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for rule in RULES:
        out[rule] = {}
        for name in SETS:
            s, col = set_rows(cases, rule, name)
            expert, v, m = s["expert_v1"].tolist(), s[col].tolist(), s["may_v1"].tolist()
            out[rule][name] = {
                "items": s["item"].astype(int).tolist(),
                "v2_1": agreement(expert, v, boot),
                "may": agreement(expert, m, boot),
                "paired": paired(expert, v, m, boot),
                "v2_1_mixed": int(s[col].eq(MIXED).sum()),
                "v2_1_unresolved": int(s[col].eq(UNRESOLVED).sum()),
                "v2_1_pending": int(s[col].eq(PENDING).sum()),
                "v2_1_pending_registry_dependent": int(s["pending_registry"].sum()),
                "may_failed": int(s["may_v1"].eq(FAILED).sum()),
            }
    return out


def v23_block(cases: pd.DataFrame) -> dict[str, Any]:
    """The strings with a V23 unit, reported separately: branch, labels and outcome."""
    v = cases.loc[cases["has_v23"]]
    rows = [
        {
            "item": int(x["item"]),
            "scored": bool(x["scored"]),
            "expert_v1": x["expert_v1"],
            "v2_1_codes": x["v2_1_codes"],
            "branches": x["v2_1_branches"],
            "v2_1_possible": x["v2_1_possible"],
            "v2_1_v1": x["v2_1_v1"],
            "v2_1_best_case": x["v2_1_best_case"],
            "may_v1": x["may_v1"],
            "pending_registry": bool(x["pending_registry"]),
        }
        for _, x in v.iterrows()
    ]
    sc = v.loc[v["scored"]]
    waits = sc["registry_units"].gt(0)
    return {
        "registry_branch": "not applied: needs the ROR organization type of each unit (plan L3)",
        "strings_with_v23": len(v),
        "scored_strings_with_v23": len(sc),
        "scored_by_medical_school_branch": int(
            (sc["v2_1_branches"].str.contains("V23_medical_school") & ~waits).sum()
        ),
        "scored_with_a_unit_waiting_on_registry": int(waits.sum()),
        "scored_pending_registry": int(sc["pending_registry"].sum()),
        "scored_miss_under_every_registry_outcome": int(
            (waits & ~sc["pending_registry"] & ~sc["v2_1_match"]).sum()
        ),
        "scored_determinate_correct": int((sc["v2_1_match"] & ~sc["pending_registry"]).sum()),
        "strings": rows,
    }


def confusion(cases: pd.DataFrame) -> pd.DataFrame:
    """Expert v1 label by model label, per rule and source, over all strings of the rule (a
    v2.1 string whose label is still open as PENDING_REGISTRY)."""
    parts = []
    for rule in RULES:
        base = cases.loc[cases[rule]]
        for source, col in (("v2_1", "v2_1_v1"), ("may", "may_v1")):
            c = base.groupby(["expert_v1", col]).size().rename("n").reset_index()
            c = c.rename(columns={col: "model_v1"})
            c.insert(0, "source", source)
            c.insert(0, "rule", rule)
            parts.append(c)
    out = pd.concat(parts, ignore_index=True)
    out["match"] = out["expert_v1"].eq(out["model_v1"])
    return out.sort_values(
        ["rule", "source", "match", "n", "expert_v1"], ascending=[True, False, True, False, True]
    ).reset_index(drop=True)


def submitted_check(
    cases: pd.DataFrame, reported: dict[str, Any], failed_status: str
) -> dict[str, Any]:
    """The four figures the submitted Supplementary Materials gave from this file, recomputed with
    the May labels as recorded (a failed request as "Other") and, where that rule said so, a blank
    as "Other". For the reproduction only: the blank-as-Other rule is retired."""
    blank_other = cases["expert_v1"].replace("", "Other")
    done = cases["may_status"].ne(failed_status)
    subsets = {
        "blank_as_other_all_100": (pd.Series(True, index=cases.index), blank_other),
        "explicit_labels_73": (cases["scored"], cases["expert_v1"]),
        "model_labeled_72_blank_as_other": (done, blank_other),
        "both_labeled_64": (cases["scored"] & done, cases["expert_v1"]),
    }
    out = {}
    for name, (mask, expert) in subsets.items():
        x, y = expert[mask].tolist(), cases.loc[mask, "may_recorded"].tolist()
        k = int(sum(a == b for a, b in zip(x, y, strict=True)))
        kappa = cohen_kappa(x, y)
        rep = reported.get(name) or {}
        out[name] = {
            "n": len(x),
            "agree": k,
            "kappa": kappa,
            "reported": rep,
            "reproduced": bool(
                rep
                and rep.get("n") == len(x)
                and rep.get("agree") == k
                and round(kappa, 2) == round(float(rep.get("kappa")), 2)
            ),
        }
    return out


# --------------------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------------------


def check_out(out: Path, dry_run: bool, root: Path = ROOT) -> None:
    """A production run writes root/outputs_v2/l7a_anchor only, and refuses any output already
    written (or left as .partial). A dry run writes outside the project folder (so a typo cannot
    reach another step's record), and never into a folder that holds any of its outputs."""
    o = out.resolve()
    if dry_run:
        for base in {ROOT.resolve(), root.resolve()}:
            if o == base or o.is_relative_to(base):
                sys.exit(f"A dry run writes outside the project folder, not to {rel(out)}.")
    elif o != (root / OUT_REL).resolve():
        sys.exit(f"A production run writes {OUT_REL} only, not {rel(out)}. Stopping.")
    found = [f for n in OUTPUTS for f in (out / n, partial(out / n)) if f.exists()]
    if found:
        if dry_run:
            sys.exit(f"{found[0]} exists. A dry run never overwrites: give a new, empty folder.")
        sys.exit(f"The anchor has been scored already ({rel(found[0])}). It is scored once.")


def run(paths: Paths, cfg: dict[str, Any], out: Path, dry_run: bool) -> dict[str, Any]:
    """Every check, the cases and the scores; writes the four outputs to out. A production run
    (dry_run False) needs every status decided and a clean tree, here as in main()."""
    check_out(out, dry_run, paths.root)
    start_commit = None
    file_matches = load_settings(paths.settings) == cfg
    if not dry_run:
        require_decided(cfg)
        if not file_matches:
            sys.exit("The settings given differ from the settings file. Stopping.")
        start_commit = require_clean("scoring the anchor", paths.root)
    check_settings(cfg, v1_labels_of_protocol(yaml.safe_load(paths.v1_protocol.read_text())))
    cw = Crosswalk.from_settings(cfg)
    a = cfg["anchor"]

    val = read_validation(paths.validation, cfg)
    results = pd.read_parquet(paths.may_results)
    may, cache_diffs, cache_hashes = may_labels(
        val, results, paths.root, a["may_labels"]["cache_dir"], a["may_labels"]["failed_status"]
    )
    file_diffs = may_vs_file(val, may, cfg)

    units = pd.read_parquet(paths.units, columns=["unit_id", "unit_text"])
    string_map = pd.read_parquet(
        paths.string_units, columns=["raw_string", "part_index", "unit_id"]
    )
    units_of, routes = string_units_for(val, string_map, set(units["unit_id"]))
    codes, overrides, run_record = v2_1_codes(paths)
    unit_text = units.set_index("unit_id")["unit_text"]
    cases = build_cases(val, units_of, may, codes, unit_text, set(overrides["unit_id"]), cw)

    boot = a["bootstrap"]
    multi = cases.loc[cases["scored"] & cases["n_units"].gt(1)]
    rules = {"values": a["rules"], "text": a["rules_text"]}
    res: dict[str, Any] = {
        "step": "L7a historical anchor",
        "dry_run": dry_run,
        "scored_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "settings_status": statuses(cfg),
        "rules": rules,
        "notes": a["notes"],
        "crosswalk": {
            "source": cfg["crosswalk"]["source"],
            "codes": cfg["crosswalk"]["codes"],
            "text_branches": without_status(cfg)["crosswalk"]["text_branches"],
            "registry_branch_applied": cw.registry_applied,
        },
        "bootstrap": {**boot, "order": "item number"},
        "items": len(cases),
        "scored": int(cases["scored"].sum()),
        "not_scored_blank": int((~cases["scored"]).sum()),
        "primary_strings": int(cases["primary"].sum()),
        "secondary_strings": int(cases["secondary"].sum()),
        "multi_unit_scored_items": multi["item"].astype(int).tolist(),
        "multi_unit_shared_wrong_label": int(
            (multi["v2_1_unit_v1"].map(lambda s: len(set(s.split(";"))) == 1)
             & ~multi["v2_1_match"]).sum()
        ),
        "scores": scores(cases, boot),
        "v23": v23_block(cases),
        "checks": {
            "may_vs_validation_file": {
                "compared": len(val),
                "differences": len(file_diffs),
                "rows": file_diffs,
            },
            "may_vs_cache": {
                "compared": len(val),
                "differences": len(cache_diffs),
                "rows": cache_diffs,
            },
            "may_status_counts": may["may_status"].value_counts().sort_index().to_dict(),
            "may_failed_among_scored": int(
                (cases["scored"] & cases["may_v1"].eq(FAILED)).sum()
            ),
            "strings_to_units": {
                **routes,
                "units": int(cases["n_units"].sum()),
                "distinct_units": len({u for s in cases["unit_ids"] for u in s.split(";")}),
            },
            "v2_1_run": run_record,
            "overrides_on_anchor_units": int(cases["overrides_applied"].sum()),
            "v2_1_unresolved_items": cases.loc[
                cases["v2_1_codes"].str.contains(UNRESOLVED), "item"
            ]
            .astype(int)
            .tolist(),
        },
        "submitted_reproduction": submitted_check(
            cases, a["submitted"], a["may_labels"]["failed_status"]
        ),
    }

    out.mkdir(parents=True, exist_ok=True)
    files = [out / n for n in OUTPUTS]
    f_cases, f_conf, f_res, f_man = files
    cases.to_csv(partial(f_cases), index=False)
    confusion(cases).to_csv(partial(f_conf), index=False)
    partial(f_res).write_text(json.dumps(res, indent=2, default=str) + "\n")

    here = Path(__file__).resolve()
    manifest = {
        "step": "L7a historical anchor",
        "dry_run": dry_run,
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **tree_state(paths.root, dry_run, start_commit),
        "settings": {
            "path": rel(paths.settings, paths.root),
            "sha256": sha(paths.settings),
            "settings_sha256": settings_sha(cfg),
            "status": statuses(cfg),
            "settings_used_equal_the_file": file_matches,
        },
        "rules": rules,
        "notes": a["notes"],
        "registry_branch": "not applied (needs L3)",
        "inputs_sha256": {rel(f, paths.root): sha(f) for f in paths.inputs().values()},
        "may_cached_responses": {
            "n": len(cache_hashes),
            "sha256_of_listing": hashlib.sha256(
                "\n".join(f"{k} {v}" for k, v in sorted(cache_hashes.items())).encode()
            ).hexdigest(),
            "files_sha256": cache_hashes,
        },
        "outputs_sha256": {n.name: sha(partial(n)) for n in files[:3]},
        "script": {"path": rel(here, ROOT), "sha256": sha(here)},
        "modules_sha256": module_hashes(),
        "versions": versions(),
    }
    partial(f_man).write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    publish(files, read_only=not dry_run)
    return res


def summary(res: dict[str, Any]) -> dict[str, Any]:
    def short(d: dict[str, Any]) -> str:
        if not d["n"]:
            return "n 0"
        k = f"kappa {d['kappa']:.3f}" if "kappa" in d else ""
        return f"{d['agree']}/{d['n']} {k}".strip()

    s = res["scores"]
    return {
        rule: {
            name: {
                "v2_1": short(s[rule][name]["v2_1"]),
                "may": short(s[rule][name]["may"]),
                "mcnemar_p": round(s[rule][name]["paired"]["mcnemar_exact_p"], 3),
            }
            for name in SETS
        }
        for rule in RULES
    } | {
        "may_vs_file_differences": res["checks"]["may_vs_validation_file"]["differences"],
        "may_vs_cache_differences": res["checks"]["may_vs_cache"]["differences"],
        "submitted_reproduced": {
            k: v["reproduced"] for k, v in res["submitted_reproduction"].items()
        },
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="skip the clean-tree, status and "
                    "commit checks; write to --out")
    ap.add_argument("--out", type=Path, help="output folder for a dry run (outside the project)")
    args = ap.parse_args(argv)
    if args.dry_run and args.out is None:
        sys.exit("--dry-run needs --out DIR (a new scratch folder outside the project).")
    if not args.dry_run and args.out is not None:
        sys.exit(f"--out is for a dry run; the production run writes {OUT_REL}.")
    cfg = load_settings(SETTINGS)
    if not args.dry_run:
        require_decided(cfg)
        require_clean("scoring the anchor")
    paths = Paths.from_settings(ROOT, SETTINGS, cfg)
    res = run(paths, cfg, args.out if args.dry_run else OUT, args.dry_run)
    print(json.dumps(summary(res), indent=1))


if __name__ == "__main__":
    main()
