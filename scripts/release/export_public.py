"""Public export of the revision: an explicit allowlist of project files, copied into the staging
folder of the public repository (repository plan, docs/revision/REPOSITORY_PLAN.md, 28 Nov 2026).

The repository keeps the project's own relative paths (the protocol locks, the run manifests and
the Supplementary Information cite them), so every entry maps a project path to the same
repository path, except the Supplementary Information Word file (supplements/, taken from the
pinned copy release/pinned_si/01_Supplementary_Information.docx, checked by its SHA-256; the live
Word file under manuscript_v7/ is never read) and the repository's own files, whose sources are
in scripts/release/templates/ (the release date, --release-date, filled in).

Only what ALLOWLIST names is exported; nothing is exported because a rule failed to exclude it.
A path that must never be public (Reviews/, the internal plans and logs, CLAUDE.md, .env, the
frozen v1 tree, Word files other than the Supplementary Information, Office lock files, the
scrub list) is refused even when an entry names it, and the run stops.

Copies that differ from their sources, each logged with both SHA-256 values and the reason:
- e-mail addresses masked ("[e-mail address]", src/ai_diabetology/deidentify.py, the union rule,
  obfuscated shapes such as "{at}" included): every address in string_units.raw_string,
  string_removals.removed_text, the L2 hand-check sheets, the t0 audit's mapping and unit table,
  the submitted 100-string workbook (Reports/validation); and in every other text, JSON, CSV,
  Parquet, Excel and Word copy, every address off the reserved example domains (JSON and JSONL
  value by value, so that each copy still parses);
- every Excel and Word copy: the document properties creator and lastModifiedBy emptied;
- the gold-standard page export: the settling account's claude.ai ID becomes "rater A", and the
  empty ",by-others" markers of the page export are dropped;
- scripts/revision/pages/: the first author's given name becomes "rater A" (found by the
  SHA-256 of the name, as in scripts/revision/assemble_supplements.py, so no code names him),
  and "Prof. <surname>" of the senior author or a co-author becomes the role; likewise the given
  name in rater A's two notes that open with it (RATER_A_NOTES) and in the checks report
  (RATER_A_REPORTS); a SHA256SUMS shipped in the folder of a changed file gets the file's
  released SHA-256;
- absolute paths of the project become "<project-root>" in copies no manifest hashes.

After writing, every staged file is scanned (e-mail addresses off the reserved example domains,
account IDs, rater B's name, the first author's given name in the page sources, home-folder
paths, secret-like tokens, the OpenAlex agent notice, files over 50 MB); any hit stops the run.
Then RELEASE_MANIFEST.json (every file with its source, SHA-256 and whether and why it changed;
the inputs of the final run, the L10 tables and the explorer build that ship changed or not at
all, with their original SHA-256; the Zenodo data parts) and SHA256SUMS are written.

Refuses to run without the git-ignored scrub list, config/local/scrub_names.txt, and when an
exported source differs from the commit HEAD records (modified, untracked or, for code, ignored
by git), unless --allow-dirty, which records the paths in source_dirty. RELEASE_MANIFEST.json also
lists the members of the Zenodo data record that name the original SHA-256 of a file shipped
changed, and the stage manifests that record an earlier version of a shipped code, config or
prompt file, with the commits that changed it since.

Usage:
    python scripts/release/export_public.py [--out DIR] [--zenodo DIR] [--release-date YYYY-MM-DD]
                                            [--allow-dirty]
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import functools
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts/revision"))
sys.path.insert(0, str(ROOT / "scripts/release"))

from ai_diabetology import deidentify as de  # noqa: E402

STAGING = ROOT / "release/AI_in_Diabetes_Institutional_Networks"
ZENODO = ROOT / "release/zenodo_data"
TEMPLATES = ROOT / "scripts/release/templates"
REPOSITORY_URL = "https://github.com/druday/AI_in_Diabetes_Institutional_Networks"
RELEASE_TAG = "v2.0.0"
V1_DOI = "10.5281/zenodo.24089677"
MAX_BYTES = 50 * 1024 * 1024
PROJECT_ROOT_TOKEN = "<project-root>"
# The Supplementary Information is taken from a pinned copy, never from the live Word file under
# manuscript_v7/, which the first author edits (29 Nov 2026): the copy staged on 28 Nov, its
# author properties already cleared. A new pin replaces the file and this SHA-256 together.
SI_SOURCE = "release/pinned_si/01_Supplementary_Information.docx"
SI_PINNED_SHA256 = "dd1bec6634333a6b052a452b90a7dd75f50d32ca7f6072e03399ac8550eb5c3c"
SI_LIVE = "manuscript_v7/AI_Diabetes_Supplementary_Information_v7.docx"
SI_REPO = "supplements/01_Supplementary_Information.docx"
RELEASE_DATE = "2026-11-29"  # the default of --release-date; the lead re-exports on the tag date

# ----------------------------------------------------------------------------- refusals

# never public, whatever an entry says (checked on the source and on the repository path)
REFUSED_PREFIXES = (
    "Reviews/",
    "docs/revision/reviews/",
    "config/local/",
    "data/raw/",
    "data/processed/",
    "data/llm/",
    "data/llm_sync_smoke",
    "outputs/",
    "_github_publish/",
    "_github_export/",
    "M2_topics/",
    "CHI/",
    ".claude/",
    ".git/",
    "release/",
    "Supplementary_Materials/",
    "outputs_v2/x/",
    "data/labels_v2/page_stores_from_scratchpad",
)
REFUSED_FILES = {
    "CLAUDE.md",
    ".env",
    "docs/revision/TASKS.md",
    "docs/revision/REVISION_PLAN.md",
    "docs/revision/FINDINGS.md",
    "docs/revision/REPOSITORY_PLAN.md",
    "docs/revision/jiang_update_note.md",
    "docs/revision/codebook_v2_decisions_note.md",
    "IRB Outcome_Letter.pdf",
    "manuscript_v7/network_explorer/network_explorer.artifact.html",
}
REFUSED_NAME_PATTERNS = ("~$*", ".DS_Store", "RUNBOOK_*", "*.artifact.html", ".env.*")
ALLOWED_DOTENV = {".env.example"}


def refused(rel: str) -> str:
    """Why a project-relative or repository-relative path may never be exported ("" if it may)."""
    p = PurePosixPath(rel)
    rel = p.as_posix()
    if rel == SI_SOURCE:
        return ""  # the pinned copy, the one file taken from release/
    if rel in REFUSED_FILES or rel == SI_LIVE:
        return "internal or private file"
    for pre in REFUSED_PREFIXES:
        if rel.startswith(pre) or rel + "/" == pre:
            return f"under {pre}"
    name = p.name
    if name not in ALLOWED_DOTENV:
        for pat in REFUSED_NAME_PATTERNS:
            if fnmatch.fnmatchcase(name, pat):
                return f"name matches {pat}"
    if name.endswith("by-others"):
        return "claude.ai page-export marker"
    if p.suffix.lower() == ".docx" and rel not in (SI_SOURCE, SI_REPO):
        return "a Word file other than the Supplementary Information"
    return ""


# ----------------------------------------------------------------------------- the allowlist


@dataclass(frozen=True)
class Entry:
    src: str  # project-relative file or folder
    rule: str = "copy"  # copy | mask | account | pages | paths | template
    dst: str | None = None  # repository path (default: the same as src)
    glob: tuple[str, ...] = ("*",)  # for folders: the file names taken (recursive)
    exclude: tuple[str, ...] = ()  # for folders: relative paths (fnmatch) left out

    @property
    def repo(self) -> str:
        return self.dst or self.src


def _files(*paths: str, rule: str = "copy") -> list[Entry]:
    return [Entry(p, rule) for p in paths]


SRC_REVISION = [
    "analysis_v2_1", "checks_v2_1", "cohort_v2", "deidentify", "funding_v2", "geofund_v2_1",
    "geography_v2", "labeling_v2", "local_institutions", "mixing_v2_1", "network_explorer",
    "network_v2_1", "openalex", "ror", "ror_pass2", "units_v2", "websearch_l3",
]  # fmt: skip
SRC_SUBMITTED = [
    "__init__", "affiliations", "classification", "config", "funding", "geography",
    "network_metrics", "pubmed", "pipeline", "role_flow", "visualization", "classifier_loader",
    "__main__",
]  # fmt: skip
SCRIPTS_SUBMITTED = [
    "fetch_pubmed", "run_pipeline", "refresh_analysis_summary_tables",
    "generate_descriptive_table", "generate_flow_prototypes", "generate_interactive_sankey",
    "llm_classify_affiliations", "llm_compare_classifiers", "llm_extract_affiliations",
    "llm_ingest_batch_results", "llm_prepare_batch_requests", "llm_rebuild_cache_index",
    "llm_run_parallel_analysis", "llm_run_sidecar", "llm_submit_batches", "llm_sync_batch_status",
]  # fmt: skip
# scripts/revision/: every file on disk (the export refuses an uncommitted one: dirty_sources)
# except the two that build the manuscript and the plan from the authors' Word files (the built
# Supplementary Information ships instead)
# The manuscript v8 and v9 code (29 Nov 2026) waits on the lead's choice of the submitted
# version: this release documents the v7 Supplementary Information, so these builders and their
# tests stay out until the SI is re-pinned (they read manuscript_v8/ or v9/, not published).
NEXT_MANUSCRIPT_CODE = ("*_v8.py", "*_v9.py")
SCRIPTS_REVISION_EXCLUDED = ("build_manuscript_docx.py", "build_plan_docx.py", "pages/*",
                             *NEXT_MANUSCRIPT_CODE)
TESTS_EXCLUDED = ("test_api.py", "test_build_manuscript_docx.py",
                  *(f"test_{x}" for x in NEXT_MANUSCRIPT_CODE))
# the outputs_v2 folders shipped whole (plan: by glob per folder, without junk)
OUTPUT_FOLDERS = [
    "l1_cohort", "l3_local", "l3_ror", "l5_full", "l5_pilot", "l5_smoke", "l7_final",
    "l7_fresh2", "l7_validation", "l7a_anchor", "l8_countries", "l9_funders", "may_run",
    "v2_1", "codebook_decision_examples", "plan_draft3_checks",
    "plan_deviations_v7",
]  # fmt: skip
L10_TABLES = [
    "cohort.parquet", "units.parquet", "unit_occurrences.parquet",
    "runs_v2_1/full/final_labels.parquet", "audit_v2_1/overrides.parquet",
    "ror/unit_institution_all.parquet", "ror/local_registry_v2_1.parquet",
    "countries_v2_1/unit_country_final.parquet", "funders_v2_1/publication_funding.parquet",
    "funders_v2_1/grant_entries.parquet",
]  # fmt: skip
L7_GOLD_TOP = [
    "draw_manifest.json", "draw_summary.csv", "gold_lock.json", "interim_agreement_log.jsonl",
    "interim_snapshot_documents.json", "rater_A_import.json", "rater_B_import.json",
    "rater_agreement.json", "rater_agreement_by_code.csv", "rater_confusion.csv",
    "settlement_import.json",
]  # fmt: skip
CHECKS_OUTPUTS = [
    "collect_country_manifest.json", "collect_funder_manifest.json",
    "collect_institution_manifest.json", "country_draw_manifest.json", "import_manifest.json",
    "prepare_country_manifest.json", "prepare_funder_manifest.json",
    "prepare_institution_manifest.json", "score/country_items.csv", "score/funder_items.csv",
    "score/institution_items.csv", "score/report.md", "score/results.json",
    "page/page_record.json", "page/r2/page_record.json",
]  # fmt: skip
L6_OUTPUTS = [
    "audit_draw.parquet", "draw_manifest.json", "draw_summary.csv", "rater_A_import.json",
    "workbooks.json", "score/by_code.csv", "score/cases.csv", "score/confusion.csv",
    "score/results.json", "page/codebook_v2_1.json", "page/page_record.json", "page/rater_A.html",
]  # fmt: skip
# rater A's answers whose free-text note opens with the first author's given name (found by its
# SHA-256, as in the page sources): the name becomes "rater A" in the public copies
RATER_A_NOTES = [
    "data/labels_v2/checks_v2_1/human/rater_A_answers.csv",
    "data/labels_v2/checks_v2_1/human/revised_answers_2026-11-28/answers/A-I21.json",
]
# reports that name the human checker by the first author's given name; no shipped file hashes
# them (fault of 29 Nov 2026: the checks report named him 15 times as plain text)
RATER_A_REPORTS = ["outputs_v2/checks_v2_1/score/report.md"]
EXPLORER_FILES = [
    "network_explorer.html", "build_manifest.json", "check.json", "check_report.json",
    "graphml/MANIFEST.json",
]  # fmt: skip
TEMPLATE_FILES = [
    "README.md", "LICENSE", "LICENSE-DATA", "NOTICE", "CITATION.cff", ".zenodo.json",
    "CHANGELOG.md", ".github/workflows/ci.yml", "data/README.md",
    "docs/revision/README.md", "Reports/README.md",
]  # fmt: skip


def allowlist() -> list[Entry]:
    """Every entry of the export (repository plan, include list), in the plan's order."""
    e: list[Entry] = []
    e += _files(*(f"src/ai_diabetology/{m}.py" for m in SRC_REVISION + SRC_SUBMITTED))
    e += _files(*(f"src/ai_diabetology_llm/{m}.py" for m in ("__init__", "config", "pipeline")))
    e.append(Entry("sidecars/llm_affiliation_classification"))
    e += _files(*(f"scripts/{m}.py" for m in SCRIPTS_SUBMITTED))
    e.append(Entry("scripts/revision", exclude=SCRIPTS_REVISION_EXCLUDED, glob=("*.py", "*.mjs",
                                                                              "*.js", "*.html")))
    e.append(Entry("scripts/revision/pages", rule="pages"))
    e += _files("scripts/release/export_public.py", "scripts/release/verify_release.py",
                "scripts/release/build_zenodo_parts.py")
    e.append(Entry("config", exclude=("local/*",)))
    e.append(Entry("tests", glob=("*.py",), exclude=TESTS_EXCLUDED))
    e += _files(".env.example", "Makefile", "pyproject.toml", "requirements.txt",
                "requirements-dev.txt")
    e += _files(*(f"docs/revision/{n}" for n in ("codebook_v2_draft.md", "codebook_v2_1_changes.md",
                                                 "other_domain_review.md",
                                                 "ANALYSIS_NETWORK_SPEC.md")))
    # data/labels_v2: the L10 tables (two masked), the run manifest, the human labels, checks
    e += _files(*(f"data/labels_v2/{t}" for t in L10_TABLES))
    e += _files("data/labels_v2/string_units.parquet", "data/labels_v2/string_removals.parquet",
                rule="mask")
    e += _files("data/labels_v2/runs_v2_1/full/manifest.json")
    e.append(Entry("data/labels_v2/audit_v2_1", exclude=("overrides.parquet",)))
    e.append(Entry("data/labels_v2/gold", rule="account"))
    for d in ("fresh", "fresh2", "final", "l1"):
        e.append(Entry(f"data/labels_v2/{d}"))
    for d in ("human", "verdicts", "countries", "reader"):
        e.append(Entry(f"data/labels_v2/checks_v2_1/{d}"))
    e += _files("data/raw_v2/fetch_manifest_block2_missing_69.json")
    # outputs_v2
    e.append(Entry("outputs_v2/analysis_v2_1/institutions_validated"))
    e.append(Entry("outputs_v2/analysis_v2_1/audited"))
    e.append(Entry("outputs_v2/analysis_v2_1/s12_corresponding_author"))
    e.append(Entry("outputs_v2/analysis_v2_1/s12_corresponding_author_openalex"))
    e += _files("outputs_v2/analysis_v2_1/runs.log")
    e += _files("outputs_v2/l10_release/manifest.json", "outputs_v2/l10_release/data_dictionary.md")
    e.append(Entry("outputs_v2/l7_gold/record_v4"))
    e += _files(*(f"outputs_v2/l7_gold/{n}" for n in L7_GOLD_TOP))
    e += _files(*(f"outputs_v2/checks_v2_1/{n}" for n in CHECKS_OUTPUTS))
    e += _files(*(f"outputs_v2/l6_audit/{n}" for n in L6_OUTPUTS))
    e += [Entry(f"outputs_v2/{d}") for d in OUTPUT_FOLDERS]
    e.append(Entry("outputs_v2/plan_draft2_checks", rule="mask"))
    e.append(Entry("outputs_v2/l7_fresh", exclude=("final_test_review/judges_raw.json",
                                                   "final_test_review/judges_workflow.js")))
    e += _files("outputs_v2/l7_fresh/final_test_review/judges_raw.json",
                "outputs_v2/l7_fresh/final_test_review/judges_workflow.js", rule="paths")
    e.append(Entry("outputs_v2/l2_units", rule="mask"))
    e.append(Entry("outputs_v2/t0_codebook_audit", rule="mask"))
    e.append(Entry("outputs_v2/l3_openalex", glob=("*.csv", "*.md", "*.json", "*.jsonl")))
    # rater A's free-text notes and the checks report, which name the first author by his given
    # name: after their folders' entries, so that these rules win
    e += _files(*RATER_A_NOTES, *RATER_A_REPORTS, rule="rater_a")
    # manuscript_v7: generated supplements only
    e.append(Entry("manuscript_v7/figures"))
    e.append(Entry("manuscript_v7/tables/csv"))
    e.append(Entry("manuscript_v7/tables/md"))
    e += _files(*(f"manuscript_v7/tables/{n}" for n in ("build_si_tables.py", "build_manifest.json",
                                                         "inline_values.csv")))
    e.append(Entry("manuscript_v7/tables_main"))
    e += _files(*(f"manuscript_v7/network_explorer/{n}" for n in EXPLORER_FILES))
    e.append(Entry("manuscript_v7/network_explorer/data"))
    e.append(Entry(SI_SOURCE, dst=SI_REPO))
    # Reports/: only the two inputs the locked configs name
    e += _files("Reports/Draft Three/merge_v5.0_supplementary/block2_missing_69_pmids.txt")
    e += _files("Reports/validation/AI_Diabetes_LLM_Classification_Validation_n100_labeled.xlsx",
                rule="mask")
    # the repository's own files
    e += [Entry(f"scripts/release/templates/{t}", rule="template", dst=t) for t in TEMPLATE_FILES]
    # kept as "gitignore" in the project, where a .gitignore would act on templates/ itself
    e.append(Entry("scripts/release/templates/gitignore", rule="template", dst=".gitignore"))
    return e


# files that hold an absolute project path but are hashed by a manifest, so ship unchanged
HASHED_WITH_PATH = {
    "outputs_v2/analysis_v2_1/institutions_validated/MANIFEST.json":
        "kept unchanged with one absolute home-folder path: l3_gate.score names the score file "
        "by its absolute path, and other manifests hash this file (the explorer's build "
        "manifest, source.manifest_sha256; the SI tables' build manifest), so replacing the "
        "path would break their checks",
    "outputs_v2/analysis_v2_1/runs.log":
        "kept unchanged with one absolute home-folder path: the run log of the final run, as "
        "written, whose one line names the score file by its absolute path; the revision "
        "record hashes this file (outputs_v2/l7_gold/record_v4/record.json and its HTML page)",
}


def resolve(entries: list[Entry], root: Path = ROOT) -> list[tuple[Path, str, str]]:
    """(source file, repository path, rule) for every file the entries take, sorted; stops on a
    missing source, a refused path or a repository path taken twice."""
    out: dict[str, tuple[Path, str, str]] = {}
    for en in entries:
        why = refused(en.src) or refused(en.repo)
        if why:
            raise SystemExit(f"refused: {en.src} ({why})")
        src = root / en.src
        if not src.exists():
            raise SystemExit(f"missing source: {en.src}")
        if src.is_file():
            pairs = [(src, en.repo)]
        else:
            pairs = []
            for f in sorted(src.rglob("*")):
                if not f.is_file() or "__pycache__" in f.parts:
                    continue
                rel = f.relative_to(src).as_posix()
                if not any(fnmatch.fnmatchcase(f.name, g) for g in en.glob):
                    continue
                if any(fnmatch.fnmatchcase(rel, x) for x in en.exclude):
                    continue
                if f.name.endswith("by-others") and f.stat().st_size == 0:
                    continue  # empty page-export markers: no data
                if f.name in (".DS_Store",) or f.name.startswith("~$"):
                    continue
                pairs.append((f, f"{en.repo}/{rel}"))
        for f, repo in pairs:
            src_rel = f.relative_to(root).as_posix()
            why = refused(src_rel) or refused(repo)
            if why:
                raise SystemExit(f"refused: {src_rel} ({why})")
            if repo in out and out[repo][0] != f:
                raise SystemExit(f"two sources for {repo}")
            # a more specific entry later in the list wins (e.g. pages/ inside scripts/revision)
            out[repo] = (f, repo, en.rule)
    return [out[k] for k in sorted(out)]


# ----------------------------------------------------------------------------- transforms

TEXT_SUFFIXES = {".csv", ".tsv", ".json", ".jsonl", ".md", ".txt", ".yaml", ".yml", ".js",
                 ".mjs", ".py", ".html", ".htm", ".log", ".cff", ".toml", ".cfg", ""}


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def mask_text(text: str, keep_reserved: bool = False) -> tuple[str, int]:
    """E-mail addresses (deidentify's union rule, obfuscated shapes included) masked line by
    line, only on the lines that may hold one; with keep_reserved, invented addresses on the
    reserved example domains stay."""
    return de.mask_lines(text, keep_reserved=keep_reserved)


_NOT_JSON = object()


def json_style(text: str, obj=_NOT_JSON) -> dict:
    """The json.dumps settings that reproduce a JSON text exactly (a JSONL line, or a document
    with its indent), if any; else compact lines and an indent of 1 for documents."""
    obj = json.loads(text) if obj is _NOT_JSON else obj
    body = text.rstrip("\n")
    for indent in ((None,) if "\n" not in body else (1, 2, 4, None)):
        for ensure_ascii in (False, True):
            for seps in ((None, (",", ":")) if indent is None else (None,)):
                kw = {"ensure_ascii": ensure_ascii, "separators": seps, "indent": indent}
                if json.dumps(obj, **kw) == body:
                    return kw
    return {"ensure_ascii": False, "separators": None, "indent": 1 if "\n" in body else None}


def mask_json_doc(text: str, keep_reserved: bool = False, where: str = "") -> tuple[str, int]:
    """One JSON document or JSONL line with the addresses in its string values masked.

    The text mask keeps the formatting, and is kept when the result parses to the value-masked
    object; otherwise the value-masked object is written in the text's style. Fault (29 Nov
    2026): masking the raw text let the address rule start on the letter of a JSON escape ("\\r"
    or "\\u00e9" right before an address), which left a lone backslash: 2 of the 183 lines of
    the OpenAlex archive no longer parsed. Stops if a masked text does not parse."""
    if not de.may_hold_email(text):
        return text, 0
    try:
        obj = json.loads(text)
    except ValueError:
        return mask_text(text, keep_reserved)  # not JSON: masked as text
    masked, n = _mask_value(obj, keep_reserved)
    new, k = mask_text(text, keep_reserved)
    if not (n or k):
        return text, 0
    try:
        ok = json.loads(new) == masked
    except ValueError:
        ok = False
    if not ok:
        end = text[len(text.rstrip("\n")):]
        new = json.dumps(masked, **json_style(text, obj)) + end
    try:
        json.loads(new)
    except ValueError as err:  # pragma: no cover (json.dumps always parses)
        raise SystemExit(f"a masked JSON text no longer parses: {where} ({err})") from err
    return new, n or k


def mask_json_text(text: str, keep_reserved: bool = False, jsonl: bool = False,
                   where: str = "") -> tuple[str, int]:
    """A .json file (one document) or a .jsonl file (one per line) masked value by value
    (mask_json_doc); a .json file that is not one document is read line by line."""
    if not de.may_hold_email(text):
        return text, 0
    if not jsonl:
        try:
            json.loads(text)
        except ValueError:
            jsonl = True
        else:
            return mask_json_doc(text, keep_reserved, where)
    lines, n = text.split("\n"), 0
    for i, line in enumerate(lines):
        if de.may_hold_email(line):
            lines[i], k = mask_json_doc(line, keep_reserved, f"{where}, line {i + 1}")
            n += k
    return "\n".join(lines), n


def mask_copy(text: str, suffix: str, keep_reserved: bool, where: str = "") -> tuple[str, int]:
    """The e-mail mask of a text copy: value by value in JSON and JSONL, line by line in the
    rest."""
    if suffix in (".json", ".jsonl"):
        return mask_json_text(text, keep_reserved, jsonl=suffix == ".jsonl", where=where)
    return mask_text(text, keep_reserved)


def _mask_value(v, keep_reserved: bool) -> tuple[object, int]:
    """A cell (a string, or a list or struct of them) with its addresses masked."""
    if isinstance(v, str):
        return mask_text(v, keep_reserved) if de.may_hold_email(v) else (v, 0)
    if isinstance(v, list):
        out, n = [], 0
        for x in v:
            x, k = _mask_value(x, keep_reserved)
            out.append(x)
            n += k
        return out, n
    if isinstance(v, dict):
        out, n = {}, 0
        for key, x in v.items():
            out[key], k = _mask_value(x, keep_reserved)
            n += k
        return out, n
    return v, 0


def _has_strings(t) -> bool:
    import pyarrow as pa

    if pa.types.is_string(t) or pa.types.is_large_string(t):
        return True
    if pa.types.is_list(t) or pa.types.is_large_list(t):
        return _has_strings(t.value_type)
    if pa.types.is_struct(t):
        return any(_has_strings(t.field(i).type) for i in range(t.num_fields))
    return False


def mask_parquet(data: bytes, keep_reserved: bool = False) -> tuple[bytes, int]:
    """A parquet table with the addresses in its string columns (and in lists and structs of
    strings) masked; the bytes unchanged when there is none."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = pq.read_table(io.BytesIO(data))
    n = 0
    cols = []
    for name in table.column_names:
        col = table.column(name)
        if _has_strings(col.type):
            new, k_col = [], 0
            for v in col.to_pylist():
                v, k = _mask_value(v, keep_reserved)
                k_col += k
                new.append(v)
            if k_col:
                col = pa.chunked_array([pa.array(new, type=col.type)])
                n += k_col
        cols.append(col)
    if not n:
        return data, 0
    out = io.BytesIO()
    pq.write_table(pa.Table.from_arrays(cols, schema=table.schema), out)
    return out.getvalue(), n


PEOPLE_TAGS = ("dc:creator", "cp:lastModifiedBy")
ABS_PATH = re.compile(r"<x15ac:absPath\b[^>]*/>")


def office_copy(data: bytes, mask: bool, keep_reserved: bool = False) -> tuple[bytes, int, int]:
    """A Word or Excel file with the creator and last-modified-by properties emptied and the
    e-mail addresses in its XML text masked (all with mask, else those off the reserved example
    domains); member order and times kept."""
    n_mail = n_props = 0
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(out, "w") as zout:
        for info in zin.infolist():
            body = zin.read(info.filename)
            if info.filename == "docProps/core.xml":
                xml = body.decode("utf-8")
                for tag in PEOPLE_TAGS:
                    xml, k = re.subn(rf"<{tag}>[^<]+</{tag}>", f"<{tag}></{tag}>", xml)
                    n_props += k
                body = xml.encode("utf-8")
            elif info.filename == "xl/workbook.xml" and b"absPath" in body:
                # the folder the workbook was last saved from (a home-folder path)
                xml, k = ABS_PATH.subn("", body.decode("utf-8"))
                n_props += k
                body = xml.encode("utf-8")
            elif info.filename.endswith(".xml") and de.may_hold_email(
                    body.decode("utf-8", "ignore")):
                text, k = mask_text(body.decode("utf-8"), keep_reserved=not mask)
                if k:
                    n_mail += k
                    body = text.encode("utf-8")
            zout.writestr(info, body, compress_type=info.compress_type)
    if not (n_mail or n_props):
        return data, 0, 0
    return out.getvalue(), n_mail, n_props


def rater_a_given_name(word: str) -> bool:
    import assemble_supplements as asm

    return asm._rater(word) == "[rater A]"


def replace_first_author_given_name(text: str) -> tuple[str, int]:
    """The first author's given name (recognized by its SHA-256) replaced by "rater A" in the
    page sources: whole runs of letters only, so identifiers are never cut."""
    import assemble_supplements as asm

    n = 0

    def one(m: re.Match) -> str:
        nonlocal n
        if rater_a_given_name(m.group(0)):
            n += 1
            return "rater A"
        return m.group(0)

    text = re.sub(r"(?<![A-Za-z0-9_])[A-Za-z]{3,}(?![A-Za-z0-9_])", one, text)
    if n:
        text = text.replace("Rater A · rater A", "Rater A")
        text = re.sub(r'(^|[.!?]\s+|")rater A(?= [a-z])', r"\1Rater A", text)
    # a name inside an identifier would be a code change, not a copy: refuse it
    left = [h for h in asm._name_hits(text) if asm._rater(h) == "[rater A]"]
    if left:
        raise SystemExit(f"the first author's given name is left inside {len(left)} token(s)")
    return text, n


COAUTHOR_ROLES = ("the senior author", "a co-author")


def _coauthor_rules():
    """The scrub list's rules for the authors who did not rate (the senior author, a co-author):
    a name of two or more words anywhere, a one-word name only after "Prof."/"Professor" or
    before its role in brackets (assemble_supplements._name_rule)."""
    import assemble_supplements as asm

    return [(asm._name_rule(e.name, e.role), e.role) for e in de.require_scrub_names()
            if e.role in COAUTHOR_ROLES]


def replace_coauthor_names(text: str) -> tuple[str, int]:
    """In the page sources, "Prof. <surname>" of the senior author or a co-author becomes the
    role ("the senior author"). Fault (29 Nov 2026): the settlement page named the senior author
    four times, although scripts/revision/pages/ is otherwise pseudonymized."""
    n = 0
    for rule, role in _coauthor_rules():
        text, k = rule.subn(role, text)
        n += k
    if n:
        roles = "|".join(re.escape(r) for r in COAUTHOR_ROLES)
        text = re.sub(rf'(^|[.!?]\s+|")({roles})\b', lambda m: m.group(1) + m.group(2)[0].upper()
                      + m.group(2)[1:], text)
    return text, n


def account_roles(root: Path) -> dict[str, str]:
    """The claude.ai account IDs in the gold-standard page export; exactly one (rater A's, who
    settled the disagreements) is expected."""
    ids: set[str] = set()
    for f in (root / "data/labels_v2/gold").rglob("*"):
        if f.is_file() and f.suffix in (".csv", ".json"):
            ids |= set(de.ACCOUNT.findall(f.read_text(encoding="utf-8", errors="ignore")))
    if len(ids) > 1:
        raise SystemExit(f"{len(ids)} distinct account IDs in data/labels_v2/gold; expected 1")
    return {i: "rater A" for i in ids}


def replace_project_paths(text: str, root: Path = ROOT) -> tuple[str, int]:
    base = str(root).rstrip("/")
    n = text.count(base)
    return text.replace(base, PROJECT_ROOT_TOKEN), n


def transform(src: Path, rule: str, roles: dict[str, str], root: Path = ROOT) -> tuple[bytes, str]:
    """The bytes to publish and, if they differ from the source, why.

    Every text, JSON, CSV, Parquet, Excel and Word copy passes through the e-mail mask: under
    the "mask" rule every address is masked; under every other rule the addresses off the
    reserved example domains are (the invented ones in code and tests stay), after the rule's
    own change. Fault (29 Nov 2026): six addresses written with "{at}" reached the OpenAlex
    archive and the l3_openalex parquet part, because the rule had no such shape and the copies
    were masked only where an "@" was."""
    data = src.read_bytes()
    suffix = src.suffix.lower()
    reasons: list[str] = []
    keep = rule != "mask"
    if suffix in (".xlsx", ".docx"):
        new, n_mail, n_props = office_copy(data, mask=rule == "mask")
        if n_mail:
            reasons.append(f"{n_mail} e-mail addresses masked")
        if n_props:
            reasons.append("document properties (creator, lastModifiedBy, the saved-from folder) "
                           "emptied")
        return new, "; ".join(reasons)
    if suffix == ".parquet":
        new, n = mask_parquet(data, keep_reserved=keep)
        return new, (f"{n} e-mail addresses masked" if n else "")
    if suffix not in TEXT_SUFFIXES:
        return data, ""
    text = data.decode("utf-8", errors="surrogateescape")
    new = text
    try:
        where = src.relative_to(root).as_posix()
    except ValueError:
        where = src.name
    if rule == "mask":
        new, n = mask_copy(new, suffix, False, where)
        if n:
            reasons.append(f"{n} e-mail addresses masked")
    elif rule == "rater_a":
        new, n = replace_first_author_given_name(new)
        new = re.sub(r"(?m)^rater A(?= [a-z])", "Rater A", new)
        if n:
            what = ("the checks report" if src.name.endswith(".md") else "rater A's notes")
            reasons.append(f"{n} mentions of the first author's given name in {what} replaced by "
                           "'rater A'")
    elif rule == "account":
        new, n = de.scrub_account_ids(new, roles)
        if n:
            reasons.append(f"{n} claude.ai account IDs replaced by 'rater A'")
    elif rule == "pages":
        new, n = replace_first_author_given_name(new)
        if n:
            reasons.append(f"{n} mentions of the first author's given name replaced by 'rater A'")
        new, n = replace_coauthor_names(new)
        if n:
            reasons.append(f"{n} mentions of the senior author or a co-author by name replaced by "
                           "the role")
    elif rule == "paths":
        new, n = replace_project_paths(new, root)
        if n:
            reasons.append(f"{n} absolute project paths replaced by '{PROJECT_ROOT_TOKEN}'")
    if rule != "mask":
        new, n = mask_copy(new, suffix, True, where)
        if n:
            reasons.append(f"{n} e-mail addresses masked")
    if new == text:
        return data, ""
    return new.encode("utf-8", errors="surrogateescape"), "; ".join(reasons)


# ----------------------------------------------------------------------------- the scan

# an absolute path in a home folder ("/Users/<name>/"); the stand-in names of the tests are not,
# nor a path segment of a web address ("https://www.example.ch/home/..."): fault of 29 Nov 2026,
# the ROR dump, published as ROR released it, holds 86 institution URLs with a "/home/" segment
HOME_PATH = re.compile(
    r"(?<![\w.-])/(?:Users|home)/(?!(?:someone|user|runner|example)/)[A-Za-z0-9._-]+/"
)
SECRETS = re.compile(
    r"(?<![\w./-])sk-(?:ant-|proj-)?(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{20,}"
    r"|\bghp_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}"
    r"|\bAKIA[0-9A-Z]{16}\b|-----BEGIN [A-Z ]*PRIVATE KEY-----|\bxox[bap]-[A-Za-z0-9-]{20,}"
)
DOTENV_VALUE = re.compile(r"(?m)^(?:NCBI_EMAIL|NCBI_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY|"
                          r"ROR_CLIENT_ID)=(?!\s*$|<|your|YOUR|replace|changeme)(\S+)")
AGENT_NOTICE = re.compile(r"api\.openalex\.org/api-keys|help\.openalex\.org/llms\.txt")


def _rater_b_rules():
    """Rules that find rater B's name: her given name by SHA-256 (assemble_supplements) and the
    scrub list's entries under the role "rater B" (multi-word anywhere, one-word only after a
    title or before the role in brackets: assemble_supplements._name_rule)."""
    import assemble_supplements as asm

    entries = [e for e in de.require_scrub_names() if e.role == "rater B"]
    return [asm._name_rule(e.name, e.role) for e in entries]


def _readable(path: Path, data: bytes) -> str:
    """The text a scan reads: the file's text; a parquet file's string values; an Office file's
    XML; an HTML page with its encoded data blocks decoded."""
    import assemble_supplements as asm

    suffix = path.suffix.lower()
    if suffix == ".parquet":
        import pyarrow.parquet as pq

        t = pq.read_table(io.BytesIO(data))
        parts = []
        for name in t.column_names:
            col = t.column(name)
            if str(col.type) in ("string", "large_string"):
                parts.extend(v for v in col.to_pylist() if isinstance(v, str))
            elif "string" in str(col.type) or "struct" in str(col.type):
                parts.append(json.dumps(col.to_pylist(), default=str))
        meta = t.schema.metadata or {}
        parts.extend(v.decode("utf-8", "ignore") for v in meta.values())
        return "\n".join(parts)
    if suffix in (".xlsx", ".docx", ".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return "\n".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist()
                             if n.endswith((".xml", ".rels", ".txt", ".csv", ".json")))
    text = data.decode("utf-8", errors="ignore")
    if suffix in (".html", ".htm"):
        text = asm.html_text(text)
    return text


@functools.lru_cache(maxsize=1)
def _given_names() -> tuple[tuple[str, str], ...]:
    """The raters' given names (lower case) with their labels, found among the words of the scrub
    list by assemble_supplements' SHA-256 values; kept in memory only."""
    import assemble_supplements as asm

    out = {}
    for e in de.require_scrub_names():
        for w in e.name.split():
            label = asm._rater(w)
            if label:
                out[w.lower()] = label
    return tuple(sorted(out.items()))


def rater_hits(text: str) -> dict[str, int]:
    """How often each rater's given name occurs ("[rater A]", "[rater B]"), as
    assemble_supplements.rater_names finds it (any case, inside a token at a case change), but
    read only around a case-insensitive match of the name, so that large files scan fast."""
    import assemble_supplements as asm

    names = _given_names()
    if {label for _n, label in names} != set(asm.RATER_NAME_SHA256.values()):
        return asm.rater_names(text)  # a rater's name is not in the scrub list: the slow way
    hits: dict[str, int] = {}
    plain = asm.BLOB.sub(" ", text)
    for name, label in names:
        for m in re.finditer(re.escape(name), plain, re.I):
            window = plain[max(0, m.start() - 40) : m.end() + 40]
            if any(asm._rater(h) == label for h in asm._name_hits(window)):
                hits[label] = hits.get(label, 0) + 1
    return hits


def personal_emails(text: str) -> list[str]:
    """The addresses (deidentify.EMAIL, obfuscated shapes included) not on a reserved example
    domain, read only around each "@" or bracketed "at" (deidentify.email_spans)."""
    found = (text[a:b] for a, b in de.email_spans(text))
    return [a for a in found if not de.is_reserved(a)]


def scan_text(text: str, repo: str) -> dict[str, int]:
    """The checks of scan_file on a text."""
    import assemble_supplements as asm

    found: dict[str, int] = {}
    n = len(personal_emails(text))
    if n:
        found["e-mail addresses"] = n
    if de.ACCOUNT.search(text):
        found["account ids"] = len(de.ACCOUNT.findall(text))
    names = rater_hits(text)
    if names.get("[rater B]"):
        found["rater B's given name"] = names["[rater B]"]
    if repo.startswith("scripts/revision/pages/") and names.get("[rater A]"):
        found["the first author's given name in a page source"] = names["[rater A]"]
    if repo.startswith("scripts/revision/pages/"):
        k = sum(len(rule.findall(text)) for rule, _role in _coauthor_rules())
        if k:
            found["a co-author's name in a page source"] = k
    plain = asm.BLOB.sub(" ", text)
    for rule in _rater_b_rules():
        if rule.search(plain):
            found["rater B's name (scrub list)"] = found.get("rater B's name (scrub list)", 0) + 1
    if repo not in HASHED_WITH_PATH and HOME_PATH.search(text):
        found["home-folder paths"] = len(HOME_PATH.findall(text))
    if SECRETS.search(text):
        found["secret-like tokens"] = len(SECRETS.findall(text))
    if PurePosixPath(repo).name.startswith(".env") and DOTENV_VALUE.search(text):
        found["values in an .env file"] = 1
    if AGENT_NOTICE.search(text):
        found["OpenAlex agent notice"] = 1
    return found


def scan_file(path: Path, repo: str) -> dict[str, int]:
    """What would make the staged file unfit to publish."""

    data = path.read_bytes()
    found: dict[str, int] = {}
    if len(data) > MAX_BYTES:
        found["over 50 MB"] = 1
    if path.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".pdf", ".gz"):
        text = data.decode("latin-1")
        emails = personal_emails(text)
        if emails:
            found["e-mail addresses"] = len(emails)
        if HOME_PATH.search(text):
            found["home-folder paths"] = len(HOME_PATH.findall(text))
        return found
    text = _readable(path, data)
    found.update(scan_text(text, repo))
    return found


# ----------------------------------------------------------------------------- manifests


def git_head(root: Path = ROOT) -> str:
    try:
        return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def dirty_sources(sources: list[str], root: Path = ROOT) -> list[str]:
    """The export's sources (project-relative) that differ from the commit HEAD records: modified,
    added, deleted or renamed tracked files, and untracked files git does not ignore. Ignored
    files (the data and outputs, kept out of git by design) are not listed. Fault (29 Nov 2026):
    the staging was written from an uncommitted working tree, and RELEASE_MANIFEST.json named a
    commit that did not hold 25 of the exported files."""
    if not sources:
        return []
    wanted = set(sources)
    try:
        r = subprocess.run(["git", "-C", str(root), "status", "--porcelain=v1", "-z",
                            "--untracked-files=all"], capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as err:
        raise SystemExit(f"git status failed in {root}: the source commit cannot be checked "
                         f"({err})") from err
    out = []
    fields = r.stdout.decode("utf-8", "surrogateescape").split("\0")
    i = 0
    while i < len(fields):
        entry = fields[i]
        i += 1
        if len(entry) < 4:
            continue
        status, path = entry[:2], entry[3:]
        if status[0] in "RC":  # a rename or copy: the next field is the old path
            old = fields[i]
            i += 1
            if old in wanted:
                out.append(old)
        if path in wanted:
            out.append(path)
    # code that git ignores would ship under a commit that does not hold it (the data and
    # outputs are ignored by design and are recorded by their own manifests)
    code = [s for s in sources if s.startswith(CODE_PREFIXES) or "/" not in s]
    if code:
        r = subprocess.run(["git", "-C", str(root), "check-ignore", "--stdin", "-z"],
                           input="\0".join(code).encode("utf-8", "surrogateescape"),
                           capture_output=True)
        out += [s for s in r.stdout.decode("utf-8", "surrogateescape").split("\0") if s]
    return sorted(set(out))


CODE_PREFIXES = ("src/", "scripts/", "tests/", "config/", "sidecars/", "docs/")


def where_to_check(path: str) -> str:
    if path.startswith("outputs/"):
        return f"release v1.0.0 of the submitted analysis (doi:{V1_DOI}), byte-identical"
    if path.startswith("data/labels_v2/ror/dump/"):
        return ("ROR data dump v2.16 (doi:10.5281/zenodo.24378467), also part "
                "v2.16-2026-11-19-ror-data.zip of the Zenodo data record; place it at this path")
    if path == "data/processed/publications.parquet":
        return ("withheld (PubMed records with abstracts, author names and e-mail addresses); "
                "rebuilt from PubMed by scripts/fetch_pubmed.py and the submitted pipeline")
    return "withheld"


def input_rows(files: dict[str, dict], root: Path = ROOT) -> list[dict]:
    """Every input named by the run, L10 and explorer manifests, with its status in the release:
    unchanged (shipped as hashed), changed (shipped as a de-identified copy) or absent."""
    sources = [
        ("outputs_v2/analysis_v2_1/institutions_validated/MANIFEST.json", "inputs_sha256"),
        ("outputs_v2/l10_release/manifest.json", "files_sha256"),
    ]
    rows: dict[str, dict] = {}
    for mpath, key in sources:
        m = json.loads((root / mpath).read_text())
        for path, sha in m[key].items():
            r = rows.setdefault(path, {"path": path, "sha256": sha, "named_by": []})
            r["named_by"].append(mpath)
    bm = json.loads((root / "manuscript_v7/network_explorer/build_manifest.json").read_text())
    for path, sha in bm["source"]["inputs_sha256"].items():
        r = rows.setdefault(path, {"path": path, "sha256": sha, "named_by": []})
        r["named_by"].append("manuscript_v7/network_explorer/build_manifest.json")
    for path, sha in bm["outputs_sha256"].items():
        if path not in files:
            r = rows.setdefault(path, {"path": path, "sha256": sha, "named_by": []})
            r["named_by"].append("manuscript_v7/network_explorer/build_manifest.json (output)")
    out = []
    for path, r in sorted(rows.items()):
        f = files.get(path)
        if f is None:
            r["status"] = "absent"
            r["check_at"] = (
                "not published: the claude.ai artifact copy of network_explorer.html (the same "
                "page with an artifact wrapper)"
                if path.endswith(".artifact.html")
                else ("part of the Zenodo data record" if path.startswith("data/labels_v2/")
                      and "dump" not in path else where_to_check(path))
            )
        elif f["sha256"] == r["sha256"]:
            r["status"] = "unchanged"
        else:
            r["status"] = "changed"
            r["released_sha256"] = f["sha256"]
            r["why"] = f["why"] or "changed since the manifest was written"
        out.append(r)
    return out


def manifests_naming(files: dict[str, dict], out: Path) -> dict[str, list[str]]:
    """For each file shipped changed, the shipped manifests and records that name its source's
    SHA-256 (so they match only the private original)."""
    wanted = {v["source_sha256"]: k for k, v in files.items() if v["changed"]
              and v["rule"] != "template"}
    found: dict[str, list[str]] = {}
    for repo in sorted(files):
        # .html too: the revision record names the original SHA-256 of files it lists
        if PurePosixPath(repo).suffix.lower() not in (".json", ".txt", ".md", ".csv", ".jsonl",
                                                       ".html"):
            continue
        text = (out / repo).read_text(encoding="utf-8", errors="ignore")
        for sha, changed in wanted.items():
            if sha in text and repo != changed:
                found.setdefault(changed, []).append(repo)
    return found


NAMING_SUFFIXES = (".json", ".txt", ".md", ".csv", ".jsonl", ".html")


def zenodo_members_naming(files: dict[str, dict], root: Path = ROOT,
                          members: dict[str, str] | None = None) -> dict[str, list[str]]:
    """For each file shipped changed, the members of the Zenodo data record (as "<part>:
    <path>") that name its source's SHA-256. Fault (29 Nov 2026): 10 members of
    superseded_records named the original SHA-256 of 8 files the repository ships changed, and
    no record said so. A member's SHA-256 values are not changed by the parts' de-identification,
    so its source is read; members over 64 MB (the API archives) hold no checksums of ours and
    are skipped."""
    wanted = {v["source_sha256"]: k for k, v in files.items() if v["changed"]
              and v["rule"] != "template"}
    members = zenodo_members(root) if members is None else members
    found: dict[str, list[str]] = {}
    for rel, part in sorted(members.items()):
        p = root / rel
        if p.suffix.lower() not in NAMING_SUFFIXES or p.stat().st_size > 64 * 1024 * 1024:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for sha, changed in wanted.items():
            if sha in text:
                found.setdefault(changed, []).append(f"{part}: {rel}")
    return found


# ----------------------------------------------------------------------------- earlier versions

SHA_RE = re.compile(r"^[0-9a-f]{64}$")
# the shipped files whose earlier versions a stage manifest may record: code, configs, prompts
VERSIONED_PREFIXES = ("src/", "scripts/", "config/", "tests/", "docs/revision/",
                      "manuscript_v7/tables/build_si_tables.py")
VERSIONED_FILES = {"Makefile", "pyproject.toml", "requirements.txt", "requirements-dev.txt"}


def _hash_pairs(obj, keys=()):
    """(path, SHA-256) for every hash a manifest records: {path: sha} and {path: {sha256: sha}}
    and {"path": p, "sha256": sha}."""
    if isinstance(obj, dict):
        if isinstance(obj.get("path"), str) and isinstance(obj.get("sha256"), str) \
                and SHA_RE.match(obj["sha256"]):
            yield obj["path"], obj["sha256"]
        for k, v in obj.items():
            if isinstance(v, str) and SHA_RE.match(v):
                if k in ("sha256", "source_sha256") and keys:
                    yield keys[-1], v
                else:
                    yield k, v
            elif isinstance(v, (dict, list)):
                yield from _hash_pairs(v, (*keys, k))
    elif isinstance(obj, list):
        for v in obj:
            yield from _hash_pairs(v, keys)


def _commit_history(rel: str, recorded: str, root: Path) -> dict:
    """The commits of the project's history that changed a file after the version a manifest
    recorded (newest last), and the commit that held the recorded version, if one did."""
    try:
        log = subprocess.run(["git", "-C", str(root), "log", "--format=%H", "--", rel],
                             capture_output=True, text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        return {"recorded_version_in": None, "changed_in": []}
    for i, c in enumerate(log):
        blob = subprocess.run(["git", "-C", str(root), "show", f"{c}:{rel}"], capture_output=True)
        if blob.returncode == 0 and sha256_bytes(blob.stdout) == recorded:
            return {"recorded_version_in": c[:7], "changed_in": [x[:7] for x in reversed(log[:i])]}
    return {"recorded_version_in": None, "changed_in": [x[:7] for x in reversed(log)]}


def earlier_versions(files: dict[str, dict], out: Path, root: Path = ROOT) -> list[dict]:
    """Every shipped manifest (JSON under outputs_v2/, data/labels_v2/ and manuscript_v7/) that
    records a SHA-256 for a shipped code, config or prompt file other than the one shipped,
    because a later commit changed the file: manifest, file, the recorded and the shipped
    SHA-256, and the commits that changed it since (commits of the private working repository).
    Fault (29 Nov 2026): 11 such files were recorded at earlier versions by the stage manifests,
    and the README explained only a_run_v2_1.py."""
    base = str(root).rstrip("/") + "/"
    rows, history = [], {}
    for repo in sorted(files):
        if not repo.startswith(("outputs_v2/", "data/labels_v2/", "manuscript_v7/")) or \
                PurePosixPath(repo).suffix not in (".json", ".jsonl"):
            continue
        text = (out / repo).read_text(encoding="utf-8", errors="ignore")
        if not re.search(r"[0-9a-f]{64}", text):
            continue
        docs = []
        try:
            docs = [json.loads(text)]
        except ValueError:
            for line in text.splitlines():
                try:
                    docs.append(json.loads(line))
                except ValueError:
                    continue
        seen = set()
        for doc in docs:
            for path, sha in _hash_pairs(doc):
                path = path[len(base):] if path.startswith(base) else path
                f = files.get(path)
                if f is None or not (path.startswith(VERSIONED_PREFIXES)
                                     or path in VERSIONED_FILES):
                    continue
                if sha in (f["source_sha256"], f["sha256"]) or (path, sha) in seen:
                    continue
                seen.add((path, sha))
                if (path, sha) not in history:
                    history[(path, sha)] = _commit_history(path, sha, root)
                rows.append({"manifest": repo, "file": path, "recorded_sha256": sha,
                             "shipped_sha256": f["sha256"], **history[(path, sha)]})
    return rows


def zenodo_members(root: Path = ROOT) -> dict[str, str]:
    """Each project file the Zenodo data record holds, with its part (build_zenodo_parts)."""
    import build_zenodo_parts as bz

    out = {}
    for part in bz.parts(root):
        for f in bz.members(part, root):
            out[f.relative_to(root).as_posix()] = part.name
    return out


def zenodo_rows(zdir: Path) -> list[dict]:
    sums = zdir / "SHA256SUMS"
    parts = zdir / "parts.json"
    if not sums.is_file():
        return []
    meta = json.loads(parts.read_text()) if parts.is_file() else {}
    rows = []
    for line in sums.read_text().splitlines():
        sha, _, name = line.partition("  ")
        if name in ("README.md", "parts.json"):
            continue
        p = zdir / name
        rows.append({"part": name, "sha256": sha, "bytes": p.stat().st_size if p.exists() else None,
                     **meta.get(name, {})})
    return rows


def zenodo_table(rows: list[dict]) -> str:
    if not rows:
        return "(Listed here once built by scripts/release/build_zenodo_parts.py.)"
    lines = ["| Part | Contents | License | Restores | SHA-256 |",
             "| --- | --- | --- | --- | --- |"]
    for r in rows:
        paths = ", ".join(f"`{p}`" for p in r.get("paths", []))
        lines.append(f"| `{r['part']}` | {r.get('title', '')} | {r.get('license', '')} | {paths} "
                     f"| `{r['sha256']}` |")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- export


def long_date(iso: str) -> str:
    """"2026-11-29" as "29 November 2026"."""
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B')} {d.year}"


def fill_template(data: bytes, release_date: str, zparts: list[dict]) -> tuple[bytes, list[str]]:
    """A template with its placeholders filled: the release date (ISO and long form) and the
    table of the Zenodo data parts."""
    why = []
    if b"{{RELEASE_DATE" in data:
        data = (data.replace(b"{{RELEASE_DATE}}", release_date.encode())
                .replace(b"{{RELEASE_DATE_LONG}}", long_date(release_date).encode()))
        why.append(f"the release date ({release_date}) filled in")
    if b"{{ZENODO_PARTS_TABLE}}" in data:
        data = data.replace(b"{{ZENODO_PARTS_TABLE}}", zenodo_table(zparts).encode("utf-8"))
        why.append("the table of the Zenodo data parts filled in from release/zenodo_data/")
    return data, why


SUMS_LINE = re.compile(r"^([0-9a-f]{64})(  |\s\*)(.+)$")


def update_folder_sums(out: Path, files: dict[str, dict]) -> list[str]:
    """Each shipped SHA256SUMS below the repository root that lists a file shipped changed gets
    that file's released SHA-256, so that `shasum -c` passes in the public copy; returns the
    SHA256SUMS files rewritten (recorded in RELEASE_MANIFEST.json with the reason)."""
    done = []
    for repo in sorted(files):
        if PurePosixPath(repo).name != "SHA256SUMS" or "/" not in repo:
            continue
        folder = PurePosixPath(repo).parent.as_posix()
        path = out / repo
        lines = path.read_text(encoding="utf-8").split("\n")
        n = 0
        for i, line in enumerate(lines):
            m = SUMS_LINE.match(line)
            if not m:
                continue
            target = f"{folder}/{m.group(3)}"
            f = files.get(target)
            if f and f["changed"] and f["sha256"] != m.group(1):
                lines[i] = f"{f['sha256']}{m.group(2)}{m.group(3)}"
                n += 1
        if n:
            data = "\n".join(lines).encode("utf-8")
            path.write_bytes(data)
            rec = files[repo]
            rec["sha256"] = sha256_bytes(data)
            rec["bytes"] = len(data)
            rec["changed"] = rec["sha256"] != rec["source_sha256"]
            why = f"{n} line(s) updated to the released SHA-256 of the files changed in this folder"
            rec["why"] = "; ".join(x for x in (rec["why"], why) if x)
            done.append(repo)
    return done


def export(out: Path = STAGING, zdir: Path = ZENODO, root: Path = ROOT,
           release_date: str = RELEASE_DATE, allow_dirty: bool = False) -> dict:
    de.require_scrub_names()  # stops without the scrub list
    dt.date.fromisoformat(release_date)  # stops on a date that is not YYYY-MM-DD
    o, r = out.resolve(), root.resolve()
    if (o == r or r in o.parents) and (r / "release") not in o.parents:
        raise SystemExit(f"--out must lie outside the project or under release/: {out}")
    plan = resolve(allowlist(), root)
    dirty = dirty_sources([src.relative_to(root).as_posix() for src, _r, _u in plan], root)
    if dirty and not allow_dirty:
        raise SystemExit(f"{len(dirty)} exported source(s) differ from the commit HEAD records; "
                         "commit them first (or pass --allow-dirty, which records them in "
                         "RELEASE_MANIFEST.json source_dirty):\n  " + "\n  ".join(dirty))
    pinned = root / SI_SOURCE
    if not pinned.is_file() or sha256_file(pinned) != SI_PINNED_SHA256:
        raise SystemExit(f"{SI_SOURCE} is missing or is not the pinned copy (SHA-256 "
                         f"{SI_PINNED_SHA256}); the live Word file is never read")
    roles = account_roles(root)
    if out.exists():
        if (out / ".git").exists():
            raise SystemExit(f"{out} is a git working copy; the export never writes into one")
        shutil.rmtree(out)
    out.mkdir(parents=True)
    files: dict[str, dict] = {}
    zparts = zenodo_rows(zdir)
    for src, repo, rule in plan:
        data, why = transform(src, rule, roles, root)
        if rule == "template":
            data, filled = fill_template(data, release_date, zparts)
            why = "; ".join(x for x in (why, *filled) if x)
        dst = out / repo
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        src_sha = sha256_file(src)
        sha = sha256_bytes(data)
        files[repo] = {
            "source": src.relative_to(root).as_posix(),
            "sha256": sha,
            "source_sha256": src_sha,
            "changed": sha != src_sha,
            "why": why if sha != src_sha else "",
            "rule": rule,
            "bytes": len(data),
        }
    sums_updated = update_folder_sums(out, files)
    # supplements/README.md: the supplement map, built by assemble_supplements
    import assemble_supplements as asm

    members = zenodo_members(root)
    readme = asm.repo_index(out, version=7, files=files, zenodo=members,
                            part_sha={z["part"]: z["sha256"] for z in zparts})
    (out / "supplements/README.md").write_text(readme, encoding="utf-8")
    files["supplements/README.md"] = {
        "source": "scripts/revision/assemble_supplements.py (repo_index)",
        "sha256": sha256_file(out / "supplements/README.md"),
        "changed": False, "why": "", "rule": "generated",
        "bytes": (out / "supplements/README.md").stat().st_size,
    }
    # the scan of every staged file
    problems = {}
    for repo in sorted(files):
        found = scan_file(out / repo, repo)
        if found:
            problems[repo] = found
    if problems:
        shutil.rmtree(out)
        raise SystemExit("scan failed; nothing staged:\n" + json.dumps(problems, indent=1))
    manifest = {
        "release": RELEASE_TAG,
        "repository": REPOSITORY_URL,
        "source_commit": git_head(root),
        "source_dirty": dirty,
        "written_at": dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat(),
        "script": "scripts/release/export_public.py",
        "masking": {
            "e-mail": "src/ai_diabetology/deidentify.py EMAIL (the union of the L2 rule and the "
                      f"standard address regex), each address replaced by '{de.EMAIL_TOKEN}'",
            "account ids": "the settling account's claude.ai ID in data/labels_v2/gold replaced "
                           "by 'rater A'",
            "names": "the first author's given name replaced by 'rater A' in "
                     "scripts/revision/pages/, in rater A's notes ("
                     + ", ".join(RATER_A_NOTES) + ") and in the checks report ("
                     + ", ".join(RATER_A_REPORTS) + "); in scripts/revision/pages/ the senior "
                     "author and the co-authors named after 'Prof.' replaced by their role; no "
                     "rater is named in any file, except that the two files of "
                     "hashed_files_with_an_absolute_path keep the user-folder name of the "
                     "machine the final run was made on",
            "folder checksums": "a SHA256SUMS inside a shipped folder gets the released SHA-256 "
                                "of the files changed in that folder: " + ", ".join(sums_updated),
            "office files": "docProps/core.xml creator and lastModifiedBy emptied",
            "paths": f"absolute project paths replaced by '{PROJECT_ROOT_TOKEN}' in copies no "
                     "manifest hashes",
        },
        "release_date": release_date,
        "supplementary_information": {"source": SI_SOURCE, "sha256": SI_PINNED_SHA256,
                                      "note": "the pinned copy staged on 28 Nov 2026; the live "
                                              "Word file under manuscript_v7/ is not read"},
        "source_commit_note": "source_commit, the run MANIFEST's commit and the explorer's "
                              "builder_commit are commits of the private working repository; "
                              "they are not in this repository's history",
        "hashed_files_with_an_absolute_path": HASHED_WITH_PATH,
        "files": files,
        "inputs": input_rows(files, root),
        "manifests_naming_changed_files": manifests_naming(files, out),
        "zenodo_members_naming_changed_files": zenodo_members_naming(files, root, members),
        "manifests_recording_earlier_versions": earlier_versions(files, out, root),
        "earlier_versions_note": "stage manifests record the code, configs and prompts as they "
                                 "were when the stage ran; a later commit (changed_in) changed "
                                 "the shipped file, so the recorded SHA-256 matches only the "
                                 "earlier version (recorded_version_in, when it was committed)",
        "zenodo_data_parts": zparts,
        "scan": {"files": len(files), "problems": 0},
    }
    (out / "RELEASE_MANIFEST.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False)
                                               + "\n", encoding="utf-8")
    write_sums(out)
    return manifest


def write_sums(out: Path) -> None:
    # sorted by the path as text, as the supplement map's folder digests are, so that a grep of
    # SHA256SUMS gives the lines in the digest's order
    paths = sorted((p for p in out.rglob("*")
                    if p.is_file() and ".git" not in p.relative_to(out).parts
                    and p != out / "SHA256SUMS"), key=lambda p: p.relative_to(out).as_posix())
    (out / "SHA256SUMS").write_text(
        "".join(f"{sha256_file(p)}  {p.relative_to(out).as_posix()}\n" for p in paths),
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=STAGING)
    ap.add_argument("--zenodo", type=Path, default=ZENODO)
    ap.add_argument("--allow-dirty", action="store_true",
                    help="export although sources differ from HEAD (recorded in source_dirty)")
    ap.add_argument("--release-date", default=RELEASE_DATE,
                    help="date-released, publication_date and the CHANGELOG date (YYYY-MM-DD; "
                         "re-export on the tag date)")
    args = ap.parse_args(argv)
    m = export(args.out, args.zenodo, release_date=args.release_date,
               allow_dirty=args.allow_dirty)
    changed = {k: v["why"] for k, v in m["files"].items() if v["changed"]}
    print(json.dumps({
        "staging": str(args.out),
        "files": len(m["files"]),
        "bytes": sum(v["bytes"] for v in m["files"].values()),
        "changed_from_source": len(changed),
        "inputs": {s: sum(r["status"] == s for r in m["inputs"])
                   for s in ("unchanged", "changed", "absent")},
        "zenodo_parts": len(m["zenodo_data_parts"]),
    }, indent=1))


if __name__ == "__main__":
    main()
