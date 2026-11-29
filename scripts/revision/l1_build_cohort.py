"""Plan step L1: build the cohort table, reconciled by PMID from retrieval to both series.

The rules are config/analysis_v2_1.yaml (cohort), implemented in `ai_diabetology.cohort_v2`
(its docstring lists them and the table's columns); a protocol whose rules differ from the
module's EXPECTED_RULES stops the run.

Publication types, DOIs and PubMed links are read from the raw MEDLINE records: for a PMID of a
May retrieval, the first May retrieval that returned it; for an addition, the L1 retrieval.

The run has two modes, both write-once (a mode stops if any of its outputs exists):

1. --screen: the automated preprint duplicate screen (PubMed 'Update in' / 'Update of' links by
   PMID and DOI, a shared DOI, and normalized title plus first-author surname, against cohort
   records that are neither preprints, errata nor retraction notices). Writes only the candidate
   pairs and a small screen manifest. No cohort table is written.
2. --handcheck FILE: the full build. FILE is a copy of preprint_candidates.csv with
   duplicate_yes_no answered "yes" or "no" for every pair (preprint_screen.hand_check:
   required). The pairs must equal the screen's exactly; a missing, extra or malformed answer,
   or a PMID a spreadsheet turned into a float, stops the build. The full build refuses to run
   without it, and without a complete screen whose pairs equal the recomputed ones.

Writes are atomic: every output goes to a temporary folder beside its final place, then the
outputs are moved into place and the manifest (with "complete": true) last. An output set
without a complete manifest is not a finished build.

Everything under scripts/revision, config and src must be committed.

Usage:
    python scripts/revision/l1_build_cohort.py --screen
    python scripts/revision/l1_build_cohort.py --handcheck CHECKED.csv

Inputs (read only):
    data/raw/pubmed_records_*.jsonl                    the May 2026 retrievals
    data/raw_v2/pubmed_records_block2_missing_69.jsonl the L1 retrieval of the missing PMIDs
    data/processed/publications.parquet                the May cohort (16,953 publications)
    data/labels_v2/unit_occurrences.parquet            the L2 units per publication (build)
    config/analysis_v2_1.yaml (cohort), config/protocol.yaml (screening, keyword hints)
Outputs of --screen (write-once):
    outputs_v2/l1_cohort/preprint_candidates.csv           candidate pairs for the hand check
    outputs_v2/l1_cohort/preprint_candidates_manifest.json input sha256s, methods, counts
Outputs of the build (write-once):
    data/labels_v2/cohort.parquet                      one row per cohort PMID
    outputs_v2/l1_cohort/reconciliation.csv            PMID counts per step and reason
    outputs_v2/l1_cohort/reconciliation_pmids.csv      every raw unique PMID with its reason
    outputs_v2/l1_cohort/preprint_duplicates.csv       the candidate pairs with the answers
    outputs_v2/l1_cohort/doi_duplicates.csv            PMIDs sharing a DOI, with the kept PMID
    outputs_v2/l1_cohort/manifest.json                 input sha256s, commit, methods, counts
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import cohort_v2 as cv  # noqa: E402
from ai_diabetology.affiliations import read_jsonl_records  # noqa: E402

ANALYSIS = ROOT / "config/analysis_v2_1.yaml"
PROTOCOL = ROOT / "config/protocol.yaml"
MAY_COHORT = ROOT / "data/processed/publications.parquet"
OCCURRENCES = ROOT / "data/labels_v2/unit_occurrences.parquet"
OUT = ROOT / "outputs_v2/l1_cohort"

# The retrievals, in the order their records are read, named by their date windows (plan L1:
# the first May block's file name, 1972_2012, does not match its window).
RETRIEVALS = {
    ROOT
    / "data/raw/pubmed_records_ai_diabetes_1972_2012.jsonl": "may2026_dp_1972-01-01_2022-01-01",
    ROOT
    / "data/raw/pubmed_records_ai_diabetes_2022_2025.jsonl": "may2026_dp_2022-01-02_2025-12-31",
}
ADDITIONS = ROOT / "data/raw_v2/pubmed_records_block2_missing_69.jsonl"
ADDITIONS_NAME = "nov2026_l1_missing_pmids"
MODULES = ["src/ai_diabetology/cohort_v2.py", "src/ai_diabetology/affiliations.py"]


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


def rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path.resolve())


def versions() -> dict[str, str]:
    return {
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "pyarrow": pyarrow.__version__,
    }


def provenance(inputs: Iterable[Path]) -> dict[str, Any]:
    return {
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": git("rev-parse", "HEAD"),
        "script": rel(Path(__file__)),
        "script_sha256": sha(Path(__file__).resolve()),
        "modules_sha256": {m: sha(ROOT / m) for m in MODULES},
        "inputs_sha256": {rel(p): sha(p) for p in inputs},
        "versions": versions(),
    }


# --- outputs ----------------------------------------------------------------------------------


def screen_outputs(out: Path) -> dict[str, Path]:
    return {
        "candidates": out / "preprint_candidates.csv",
        "manifest": out / "preprint_candidates_manifest.json",
    }


def outputs(table_path: Path, out: Path) -> dict[str, Path]:
    return {
        "cohort": table_path,
        "reconciliation": out / "reconciliation.csv",
        "reconciliation_pmids": out / "reconciliation_pmids.csv",
        "preprint_duplicates": out / "preprint_duplicates.csv",
        "doi_duplicates": out / "doi_duplicates.csv",
        "manifest": out / "manifest.json",
    }


def refuse_existing(paths: Iterable[Path] | dict[str, Path]) -> None:
    """Write-once: stop if any output already exists."""
    items = paths.values() if isinstance(paths, dict) else paths
    there = [rel(p) for p in items if p.exists()]
    if there:
        sys.exit(f"Already written (write-once): {', '.join(there)}. Stopping.")


def write_atomically(
    writers: dict[Path, Callable[[Path], None]], manifest_path: Path, manifest: dict[str, Any]
) -> dict[str, Any]:
    """Write every output to a temporary folder beside its final place, then the manifest (with
    the outputs' sha256s and "complete": true); then move the outputs into place, the manifest
    last. A move never replaces an existing file (write-once). The temporary folders are removed
    whatever happens. Returns the manifest written."""
    finals = [*writers, manifest_path]
    if len({p.resolve() for p in finals}) != len(finals):
        raise ValueError("Two outputs share a path.")
    refuse_existing(finals)
    stage: dict[Path, Path] = {}

    def staged(final: Path) -> Path:
        parent = final.parent
        if parent not in stage:
            parent.mkdir(parents=True, exist_ok=True)
            stage[parent] = Path(tempfile.mkdtemp(prefix=".l1_staging_", dir=parent))
        return stage[parent] / final.name

    try:
        temps = {}
        for final, write in writers.items():
            temps[final] = staged(final)
            write(temps[final])
        manifest = {
            **manifest,
            "outputs_sha256": {rel(f): sha(t) for f, t in temps.items()},
            "complete": True,
        }
        tmp_manifest = staged(manifest_path)
        tmp_manifest.write_text(json.dumps(manifest, indent=2, default=str))
        refuse_existing(finals)
        for final, tmp in [*temps.items(), (manifest_path, tmp_manifest)]:
            os.link(tmp, final)  # fails if the final path exists; never overwrites
    finally:
        for folder in stage.values():
            shutil.rmtree(folder, ignore_errors=True)
    return manifest


def csv_writer(df: pd.DataFrame) -> Callable[[Path], None]:
    return lambda p: df.to_csv(p, index=False)


def read_handcheck(path: Path) -> pd.DataFrame:
    """The hand-checked candidate file, every cell as text (no NA conversion)."""
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def read_screen(paths: dict[str, Path]) -> pd.DataFrame:
    """The candidate pairs a complete --screen run wrote; stops if there is none."""
    man = paths["manifest"]
    if not man.exists() or not json.loads(man.read_text()).get("complete"):
        sys.exit(f"No complete preprint screen ({rel(man)}). Run --screen first.")
    cand = paths["candidates"]
    if sha(cand) != json.loads(man.read_text())["outputs_sha256"].get(rel(cand)):
        sys.exit(f"{rel(cand)} differs from the one its screen manifest records. Stopping.")
    return read_handcheck(cand)


# --- the computation --------------------------------------------------------------------------


def read_retrievals(
    files: dict[Path, str],
) -> tuple[dict[str, dict], dict[str, str], dict[str, list[str]]]:
    """Records by PMID (the first retrieval's copy), the retrieval each copy came from, and
    every retrieval that returned each PMID."""
    records: dict[str, dict] = {}
    source: dict[str, str] = {}
    returned: dict[str, list[str]] = {}
    for path, name in files.items():
        for rec in read_jsonl_records(path):
            pmid = str(rec.get("PMID", "")).strip()
            if not pmid:
                continue
            if pmid not in records:
                records[pmid], source[pmid] = rec, name
            if name not in returned.setdefault(pmid, []):
                returned[pmid].append(name)
    return records, source, returned


def prepare(
    files: dict[Path, str],
    additions_name: str,
    may_cohort: pd.DataFrame,
    cohort_cfg: dict[str, Any],
    protocol: dict[str, Any],
) -> dict[str, Any]:
    """The records, the cohort's members and the preprint candidate pairs (nothing written)."""
    cv.check_rules(cohort_cfg)
    max_year = int(cohort_cfg["max_year"])
    screening = protocol.get("screening") or {}
    hints = (protocol.get("preprocessing") or {}).get("institution_keyword_hints", [])
    records, source, returned = read_retrievals(files)
    base = may_cohort["pmid"].astype(str).tolist()
    additions = [p for p, names in returned.items() if additions_name in names]
    may_retrieved = [p for p, names in returned.items() if set(names) - {additions_name}]
    members, left_out = cv.cohort_members(
        records, base, additions, screening, max_year, may_retrieved, hints
    )
    candidates = cv.preprint_duplicate_candidates(records, members)
    return {
        "records": records,
        "source": source,
        "returned": returned,
        "base": base,
        "members": members,
        "left_out": left_out,
        "candidates": candidates,
        "max_year": max_year,
        "screening": screening,
        "hints": hints,
    }


def screen_summary(candidates: pd.DataFrame) -> dict[str, Any]:
    return {
        "methods": cv.SCREEN_METHODS,
        "matched_against": "cohort records neither preprints, errata nor retraction notices",
        "candidate_pairs": len(candidates),
        "pairs_by_method": candidates["methods"].str.split("|").explode().value_counts().to_dict()
        if len(candidates)
        else {},
        "pairs_with_published_version_in_cohort": int(candidates["published_in_cohort"].sum()),
        "preprints_in_a_pair": int(candidates["preprint_pmid"].nunique()),
    }


def screen(
    files: dict[Path, str],
    additions_name: str,
    may_cohort: pd.DataFrame,
    cohort_cfg: dict[str, Any],
    protocol: dict[str, Any],
) -> dict[str, Any]:
    """The --screen mode, in memory: the candidate pairs only."""
    prep = prepare(files, additions_name, may_cohort, cohort_cfg, protocol)
    return {"candidates": prep["candidates"], "screen": screen_summary(prep["candidates"])}


def build(
    files: dict[Path, str],
    additions_name: str,
    may_cohort: pd.DataFrame,
    occurrences: pd.DataFrame,
    cohort_cfg: dict[str, Any],
    protocol: dict[str, Any],
    handcheck: pd.DataFrame | None,
    screened: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Everything the full build writes, computed in memory (nothing is written here). Raises
    without a hand check answering exactly the candidate pairs, and if `screened` (the pairs the
    --screen run wrote) differs from the recomputed pairs."""
    if handcheck is None:
        raise ValueError("The full build needs --handcheck (preprint_screen.hand_check: required).")
    prep = prepare(files, additions_name, may_cohort, cohort_cfg, protocol)
    records, members, candidates = prep["records"], prep["members"], prep["candidates"]
    max_year = prep["max_year"]
    if screened is not None and set(cv.candidate_keys(screened)) != set(
        cv.candidate_keys(candidates)
    ):
        raise ValueError("The screen's candidate pairs differ from the recomputed ones.")
    answers = cv.handcheck_answers(candidates, handcheck)
    dupes = cv.duplicate_preprints(candidates, answers)
    doi_pairs = cv.doi_duplicates(records, members)
    doi_of = dict(zip(doi_pairs["duplicate_pmid"], doi_pairs["kept_pmid"], strict=True))
    meeting = [str(p) for p in cohort_cfg["meeting_abstracts"]["pmids"]]
    table = cv.cohort_table(
        members, records, prep["source"], occurrences, meeting, dupes, doi_duplicate_of=doi_of
    )
    cv.check_series(table)
    cv.check_against_units(table, occurrences)
    missing_meeting = sorted(set(meeting) - set(members))
    if missing_meeting:
        raise ValueError(f"Meeting-abstract PMIDs not in the cohort: {missing_meeting}")

    # The May cohort's affiliation strings, as stored in publications.parquet, against the raw
    # records the table counts from (n_raw_strings feeds the large-record sensitivity, s02).
    stored = may_cohort.set_index(may_cohort["pmid"].astype(str))["affiliation_raw"]
    n_stored = stored.map(lambda v: len(cv.parquet_affiliations(v)))
    n_table = table.set_index(table["pmid"].astype(str))["n_raw_strings"].reindex(n_stored.index)
    string_mismatch = sorted(n_stored.index[n_stored != n_table].tolist())
    if string_mismatch:
        raise ValueError(
            f"{len(string_mismatch)} May-cohort PMIDs have another number of affiliation strings "
            f"than publications.parquet: {string_mismatch[:10]}"
        )

    summary, per_pmid = cv.reconcile(
        records,
        prep["returned"],
        prep["base"],
        prep["left_out"],
        table,
        prep["screening"],
        prep["hints"],
        max_year,
        doi_pairs,
    )
    checked = candidates.copy()
    keys = cv.candidate_keys(candidates)
    checked["duplicate_yes_no"] = ["yes" if answers[k] else "no" for k in keys]
    notes = {
        k: cv.cell_text(n).strip()
        for k, n in zip(
            cv.candidate_keys(handcheck),
            handcheck["note"] if "note" in handcheck.columns else [""] * len(handcheck),
            strict=True,
        )
    }
    checked["note"] = [notes.get(k, "") for k in keys]
    types = {p: cv.publication_types(records[p]) for p in members}
    bool_counts = [c for c in cv.FLAG_COLUMNS if c not in cv.SERIES_COLUMNS]
    counts = {
        "raw_unique_pmids": len(records),
        "cohort": len(table),
        **{
            f"origin_{o}": int((table["cohort_origin"] == o).sum())
            for o in (cv.ORIGIN_MAY, cv.ORIGIN_ADDITION, cv.ORIGIN_UNPARSED_DP)
        },
        "l1_additions": sorted(int(p) for p, v in members.items() if v == cv.ORIGIN_ADDITION),
        "publication_series": int(table["in_publication_series"].sum()),
        "network_series": int(table["in_network_series"].sum()),
        **{c: int(table[c].sum()) for c in bool_counts},
        "doi_duplicates": int((table["doi_duplicate_of"] != "").sum()),
        "network_series_without_units": int(
            (table["in_network_series"] & (table["n_units"] == 0)).sum()
        ),
        "not_in_cohort": per_pmid.loc[~per_pmid["in_cohort_table"], "cohort_exclusion"]
        .value_counts()
        .sort_index()
        .to_dict(),
        "retraction_notices": sorted(
            int(p) for p in table.loc[table["is_retraction_notice"], "pmid"]
        ),
        "congress_typed_in_cohort": sorted(int(p) for p, t in types.items() if cv.CONGRESS in t),
        "may2026_string_count_mismatches": 0,
    }
    inside = candidates["published_in_cohort"].astype(bool).tolist()
    screen_info = {
        **screen_summary(candidates),
        "status": cv.HAND_CHECK_APPLIED,
        "duplicate_rule": "a pair whose published version is in the cohort, answered yes",
        "answered_yes": int(sum(answers[k] for k in keys)),
        "answered_no": int(sum(not answers[k] for k in keys)),
        "answered_no_published_in_cohort": int(
            sum(not answers[k] and i for k, i in zip(keys, inside, strict=True))
        ),
        "preprints_with_published_version_in_cohort": len(dupes),
    }
    return {
        "table": table,
        "summary": summary,
        "per_pmid": per_pmid,
        "candidates": checked,
        "doi_pairs": doi_pairs,
        "counts": counts,
        "screen": screen_info,
    }


# --- the two modes ----------------------------------------------------------------------------


def run_screen(
    files: dict[Path, str],
    additions_name: str,
    may_cohort: pd.DataFrame,
    cohort_cfg: dict[str, Any],
    protocol: dict[str, Any],
    out: Path,
    inputs: list[Path],
) -> dict[str, Any]:
    """--screen: write the candidate pairs and the screen manifest, atomically and once."""
    paths = screen_outputs(out)
    refuse_existing(paths)
    res = screen(files, additions_name, may_cohort, cohort_cfg, protocol)
    manifest = {
        **provenance(inputs),
        "mode": "screen",
        "retrievals": {rel(p): n for p, n in files.items()},
        "preprint_duplicate_screen": res["screen"],
        "next_step": "answer duplicate_yes_no (yes/no) for every row of a copy of the candidate "
        "file, then run the build with --handcheck that copy",
    }
    return write_atomically(
        {paths["candidates"]: csv_writer(res["candidates"])}, paths["manifest"], manifest
    )


def run_build(
    files: dict[Path, str],
    additions_name: str,
    may_cohort: pd.DataFrame,
    occurrences: pd.DataFrame,
    cohort_cfg: dict[str, Any],
    protocol: dict[str, Any],
    handcheck_path: Path | None,
    table_path: Path,
    out: Path,
    inputs: list[Path],
) -> dict[str, Any]:
    """The full build: needs the hand check and a complete screen; writes atomically and once."""
    if handcheck_path is None:
        sys.exit("The full build needs --handcheck CHECKED.csv (run --screen first). Stopping.")
    paths = outputs(table_path, out)
    refuse_existing(paths)
    spaths = screen_outputs(out)
    screened = read_screen(spaths)
    handcheck = read_handcheck(handcheck_path)
    res = build(
        files, additions_name, may_cohort, occurrences, cohort_cfg, protocol, handcheck, screened
    )
    manifest = {
        **provenance([*inputs, handcheck_path, spaths["candidates"]]),
        "mode": "build",
        "retrievals": {rel(p): n for p, n in files.items()},
        "rules": {k: cohort_cfg.get(k) for k in cohort_cfg},
        "expected_rules": cv.EXPECTED_RULES,
        "columns": cv.COHORT_COLUMNS,
        "preprint_duplicate_screen": res["screen"],
        "doi_duplicate_pairs": res["doi_pairs"][["duplicate_pmid", "kept_pmid"]].to_dict("records"),
        "counts": res["counts"],
    }
    table = res["table"]
    writers = {
        paths["cohort"]: lambda p: table.to_parquet(p, index=False),
        paths["reconciliation"]: csv_writer(res["summary"]),
        paths["reconciliation_pmids"]: csv_writer(res["per_pmid"]),
        paths["preprint_duplicates"]: csv_writer(res["candidates"]),
        paths["doi_duplicates"]: csv_writer(res["doi_pairs"]),
    }
    return write_atomically(writers, paths["manifest"], manifest)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--screen", action="store_true", help="write the candidate pairs only")
    mode.add_argument("--handcheck", type=Path, default=None, help="the answered candidate file")
    args = ap.parse_args()

    cfg = yaml.safe_load(ANALYSIS.read_text())
    cohort_cfg = cfg["cohort"]
    cv.check_rules(cohort_cfg)
    if args.screen:
        refuse_existing(screen_outputs(OUT))
    else:
        refuse_existing(outputs(ROOT / cohort_cfg["table"], OUT))
    load("l7_draw_final").require_clean("building the cohort table")
    protocol = yaml.safe_load(PROTOCOL.read_text())
    files = {**RETRIEVALS, ADDITIONS: ADDITIONS_NAME}
    may = pd.read_parquet(MAY_COHORT, columns=["pmid", "affiliation_raw"])
    inputs = [*files, MAY_COHORT, ANALYSIS, PROTOCOL]
    if args.screen:
        man = run_screen(files, ADDITIONS_NAME, may, cohort_cfg, protocol, OUT, inputs)
        print(json.dumps(man["preprint_duplicate_screen"], indent=2, default=str))
        return
    occ = pd.read_parquet(OCCURRENCES, columns=["pmid", "publication_year", "unit_id"])
    man = run_build(
        files,
        ADDITIONS_NAME,
        may,
        occ,
        cohort_cfg,
        protocol,
        args.handcheck,
        ROOT / cohort_cfg["table"],
        OUT,
        [*inputs, OCCURRENCES],
    )
    print(
        json.dumps({"counts": man["counts"], "screen": man["preprint_duplicate_screen"]}, indent=2)
    )


if __name__ == "__main__":
    main()
