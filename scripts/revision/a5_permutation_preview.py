"""Plan A5 / D8: a PREVIEW of the permutation references for domain mixing, written once.

The references are the ones config/analysis_v2_1.yaml specifies (domain_mixing.permutation: D8
decided 27 Nov 2026, deviation D8-1 the same day), computed by src/ai_diabetology/mixing_v2_1.py
(tested in tests/test_mixing_v2_1.py):

- PRIMARY, paper level (paper_level/): the binary publication x domain matrix of each window
  randomized by the curveball with every publication's span and every domain's number of
  publications fixed; 1,000 samples per window after a burn-in of 20 x n_rows trades, 5 x n_rows
  trades between samples, the paper_level seed.
- SECONDARY, unit level (unit_level/): the domain labels shuffled among the V01-V22 unit
  occurrences of the eligible papers, 1,000 times per window, the unit_level seed. Reported
  beside the primary one: it also moves units of one domain that cluster on papers (D8-1).

This is a preview without the within/between-institutions split, because the institutions (L3)
are not in yet; the final stage runs the references again with the institutions. Its numbers are
not findings.

It runs on exactly the inputs of the audited domain-only run (outputs_v2/analysis_v2_1/audited):

- everything under scripts/revision, config and src is committed (not checked with --dry-run);
- the analysis protocol is committed_before_results and marks D8 decided with the paper-level
  reference primary (analysis_v2_1.permutation_settings checks every setting);
- every input's sha256 (labels, run manifest, protocol, lock, unit table, occurrences, cohort, L1
  manifest, audit overrides) equals the audited run's MANIFEST.json; the audited run's pair
  counts, partner profiles and periods files equal its manifest's hashes; and that manifest is
  the one runs.log records for the audited stage;
- the labeling-run, L1 and override guards of a_run_v2_1.py pass (the same functions), with the
  audit's overrides applied (the audited codes, not the interim ones);
- the count-balanced periods recomputed now equal the audited periods.csv; under both references
  every observed pair count and eligible-paper count equals the audited
  pair_counts_by_window.csv, each domain's papers equal its n_papers_a / n_papers_b there, and
  each domain's papers with a partner equal partner_profiles_by_window.csv, so O/E uses the
  descriptive counts.

Writes, once: outputs_v2/analysis_v2_1/preview_d8/ with paper_level/ (pair_oe_by_window.csv,
hub_by_window.csv, strata_by_window.csv, mixing_check_by_window.csv), unit_level/
(pair_oe_by_window.csv, hub_by_window.csv, strata_by_window.csv) and MANIFEST.json (the label,
sha256 of every input and output, the audited manifest's sha256, both references' settings and the
block's hash, the choices the protocol leaves open, the commit, module hashes, library versions,
timings and a summary). Written under a .partial name and renamed; files and folders are made
read-only; a second run is refused. Prints the timing and the summary; no unit text is read.

Usage:
    python scripts/revision/a5_permutation_preview.py
    python scripts/revision/a5_permutation_preview.py --dry-run --out DIR [--n-permutations 100]

--dry-run skips the clean-tree check, writes DIR/preview_d8/ (DIR outside the project, so never
under outputs_v2 or a frozen path), leaves it writable, labels it a dry run and may use fewer
samples (both references); it projects the time for the protocol's numbers.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import analysis_v2_1 as an  # noqa: E402
from ai_diabetology import mixing_v2_1 as mx  # noqa: E402
from ai_diabetology.analysis_v2_1 import GuardError  # noqa: E402

ANALYSIS = ROOT / "config/analysis_v2_1.yaml"
FOLDER = "preview_d8"
SOURCE_STAGE = "audited"
CLEAN_PATHS = ("scripts/revision", "config", "src")
PAIRS_OUT = "a5_mixing/pair_counts_by_window.csv"
PROFILES_OUT = "a5_mixing/partner_profiles_by_window.csv"
PERIODS_OUT = "a1_a2_counts/periods.csv"
CHECKED_OUTPUTS = (PAIRS_OUT, PROFILES_OUT, PERIODS_OUT)
RUN_LOG = "runs.log"
MODULES = (
    "src/ai_diabetology/mixing_v2_1.py",
    "src/ai_diabetology/analysis_v2_1.py",
    "src/ai_diabetology/config.py",
    "src/ai_diabetology/labeling_v2.py",
    "src/ai_diabetology/cohort_v2.py",
    "scripts/revision/a_run_v2_1.py",
)
REFERENCES = (mx.PAPER_LEVEL, mx.UNIT_LEVEL)  # the primary first
PAPER_BATCH = 8  # samples counted together (the tables do not depend on it)
LABEL = (
    "PREVIEW, not a finding: D8 after deviation D8-1, the paper-level curveball reference "
    "(primary, paper_level/) and the unit-level shuffle (secondary, unit_level/), without the "
    "within/between-institutions split (L3 not done), on the audited v2.1 labels; the final "
    "stage runs them again with the institutions"
)
# review: "level" named both the references and the missing institution split; the split has a
# key of its own
INSTITUTION_SPLIT = (
    "none: no institution map (L3 not done); the within/between-institutions reference runs in "
    "the final stage after L3"
)
DRY_LABEL = "DRY RUN of the D8 preview (not the preview; may use fewer samples)"


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git(*args: str) -> str:
    """git's output. Stops on any git error: a failed `git status` must never read as clean."""
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        raise GuardError(f"git {args[0]} failed (exit {r.returncode}); run inside the work tree.")
    return r.stdout.strip()


def head_commit() -> str:
    commit = git("rev-parse", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise GuardError("git rev-parse HEAD gave no commit.")
    return commit


def require_clean(what: str) -> None:
    """Stop unless every revision script, config file and module is committed, and HEAD names a
    commit (as l3_ror.py)."""
    if git("status", "--porcelain", "--", *CLEAN_PATHS):
        raise GuardError(f"Commit everything under {', '.join(CLEAN_PATHS)} before {what}.")
    head_commit()


def load_driver():
    """a_run_v2_1.py, for its input paths and guards (the same functions the audited run used)."""
    spec = importlib.util.spec_from_file_location(
        "a_run_v2_1", ROOT / "scripts/revision/a_run_v2_1.py"
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def block_sha(block: Any) -> str:
    return hashlib.sha256(json.dumps(block, sort_keys=True, default=str).encode()).hexdigest()


def manifest_block(mixing: dict) -> dict:
    """The protocol's domain_mixing block as the manifest records it: the permutation's two free
    texts (the within/between-institutions reference and the record of deviation D8-1, which
    names a person) are replaced by their sha256, so no personal name enters the outputs; every
    setting stays, and settings_sha256 is the hash of the full block."""
    out = copy.deepcopy(mixing)
    perm = out.get("permutation") or {}
    for key in an.PERMUTATION_TEXT_KEYS:
        if key in perm:
            perm[key] = {
                "sha256": hashlib.sha256(str(perm[key]).encode()).hexdigest(),
                "text": "kept out of the outputs (free text); see the protocol",
            }
    return out


def json_safe(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [json_safe(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if hasattr(obj, "item"):
        return json_safe(obj.item())
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return obj


# --------------------------------------------------------------------------------------
# Guards
# --------------------------------------------------------------------------------------


def check_audited(root: Path, audited: Path, inputs: dict[str, str]) -> dict[str, Any]:
    """Stop unless the audited run exists, its manifest is the one the run log records for the
    audited stage, its inputs are these inputs (every key and hash), and its pair counts, partner
    profiles and periods files are the ones its manifest records. Returns the record."""
    path = audited / "MANIFEST.json"
    if not path.exists():
        raise GuardError(f"The preview needs the audited run ({path} does not exist).")
    log = audited.parent / RUN_LOG
    entries = [
        json.loads(line)
        for line in (log.read_text().splitlines() if log.exists() else [])
        if line.strip()
    ]
    logged = [e for e in entries if e.get("stage") == SOURCE_STAGE]
    if len(logged) != 1 or logged[0].get("manifest_sha256") != sha(path):
        raise GuardError(
            f"{log} does not record this audited manifest (one audited entry with its sha256)."
        )
    man = json.loads(path.read_text())
    if man.get("stage") != SOURCE_STAGE:
        raise GuardError(f"{path} is not the audited run's manifest.")
    theirs = dict(man.get("inputs_sha256") or {})
    diff = sorted(k for k in set(theirs) | set(inputs) if theirs.get(k) != inputs.get(k))
    if diff:
        raise GuardError(f"The inputs differ from the audited run's: {diff}.")
    outputs = man.get("outputs_sha256") or {}
    for rel in CHECKED_OUTPUTS:
        f = audited / rel
        if not f.exists() or outputs.get(rel) != sha(f):
            raise GuardError(f"The audited run's {rel} differs from its manifest.")
    return {
        "manifest": str(path.relative_to(root)),
        "manifest_sha256": sha(path),
        "commit": man.get("commit"),
        "analysis_protocol_sha256": (man.get("analysis_protocol") or {}).get("sha256"),
        "outputs_sha256": {rel: outputs[rel] for rel in CHECKED_OUTPUTS},
        "overrides_applied": (man.get("guards") or {}).get("overrides_applied"),
    }


def check_periods(periods: pd.DataFrame, audited_periods: pd.DataFrame) -> None:
    cols = ["period", "start_year", "end_year"]
    a = periods[cols].reset_index(drop=True).astype(str)
    b = audited_periods[cols].reset_index(drop=True).astype(str)
    if not a.equals(b):
        raise GuardError("The count-balanced periods differ from the audited run's periods.csv.")


def check_hub_observed(
    hub: pd.DataFrame, audited_pairs: pd.DataFrame, audited_profiles: pd.DataFrame
) -> int:
    """Stop unless each domain's observed papers (papers_with_domain) equal the audited
    n_papers_a / n_papers_b and its papers with a partner (partner_papers) equal the audited
    n_multidomain_papers_with_domain, for every window. Returns the rows compared."""
    mine = hub.loc[hub["kind"].eq("all")].astype({"window": str})
    keys = ["window", "domain"]
    a = audited_pairs.astype({"window": str})
    papers = pd.concat(
        [
            a[["window", "domain_a", "n_papers_a"]].set_axis([*keys, "want"], axis=1),
            a[["window", "domain_b", "n_papers_b"]].set_axis([*keys, "want"], axis=1),
        ]
    ).drop_duplicates()
    partner = (
        audited_profiles.astype({"window": str})[[*keys, "n_multidomain_papers_with_domain"]]
        .drop_duplicates()
        .set_axis([*keys, "want"], axis=1)
    )
    compared = 0
    for stat, want in (("papers_with_domain", papers), ("partner_papers", partner)):
        if want.duplicated(keys).any():
            raise GuardError(f"The audited tables give a domain two values for {stat}.")
        got = mine.loc[mine["statistic"].eq(stat), [*keys, "observed"]]
        m = got.merge(want, on=keys, how="outer", indicator=True)
        unmatched = int(m["_merge"].ne("both").sum())
        differ = int(m["observed"].ne(m["want"]).sum())
        if unmatched or differ:
            raise GuardError(
                f"The observed {stat} are not the audited descriptive ones ({unmatched} rows "
                f"unmatched, {differ} different)."
            )
        compared += len(m)
    return compared


def check_observed(pairs: pd.DataFrame, audited_pairs: pd.DataFrame) -> int:
    """Stop unless every observed paper-level pair count and eligible count equals the audited
    descriptive pair counts, for every window and pair, both ways. Returns the rows compared."""
    keys = ["window", "domain_a", "domain_b"]
    mine = pairs.loc[pairs["kind"].eq("all"), [*keys, "observed", "n_eligible"]]
    theirs = audited_pairs[[*keys, "n_papers_pair", "n_eligible"]].astype({"window": str})
    m = mine.astype({"window": str}).merge(theirs, on=keys, how="outer", indicator=True)
    unmatched = int(m["_merge"].ne("both").sum())
    differ = int(
        (m["observed"].ne(m["n_papers_pair"]) | m["n_eligible_x"].ne(m["n_eligible_y"])).sum()
    )
    if unmatched or differ:
        raise GuardError(
            f"The observed pair counts are not the audited descriptive ones ({unmatched} pairs "
            f"unmatched, {differ} different)."
        )
    return len(m)


# --------------------------------------------------------------------------------------
# The run
# --------------------------------------------------------------------------------------


def target(root: Path, cfg: dict, dry_run: bool, out: Path | None) -> Path:
    if not dry_run:
        if out is not None:
            raise GuardError("--out is for --dry-run only; the preview goes to the protocol's dir.")
        return root / cfg["outputs"]["dir"] / FOLDER
    if out is None:
        raise GuardError("--dry-run needs --out (a scratch folder outside the project).")
    out = Path(out).resolve()
    if out.is_relative_to((root / "outputs_v2").resolve()):
        raise GuardError("A dry run never writes under outputs_v2.")
    if out.is_relative_to(Path(root).resolve()):
        # review: --out accepted outputs/, data/raw/, data/llm/, Reports/ and the project root
        raise GuardError(
            "A dry run writes outside the project (frozen paths and outputs_v2 are inside it)."
        )
    return out / FOLDER


def write_once(
    tables: dict[str, pd.DataFrame], manifest: dict[str, Any], final: Path, dry_run: bool
) -> dict[str, str]:
    """Write the tables (names may hold a subfolder, as paper_level/pair_oe_by_window.csv) and
    MANIFEST.json (last, with every table's sha256) under final.partial, rename it to final and,
    unless a dry run, make the files and then the folders read-only, deepest first. Refuses if
    final or its .partial exists."""
    partial = final.with_name(final.name + ".partial")
    if final.exists() or partial.exists():
        raise GuardError(f"{final} (or its .partial) exists: the preview is written once.")
    json.dumps(json_safe(manifest))  # a manifest that cannot be written stops before any file
    partial.mkdir(parents=True)
    hashes = {}
    for name, df in sorted(tables.items()):
        path = partial / name
        if not path.resolve().is_relative_to(partial.resolve()):
            raise GuardError(f"A table name leaves the preview folder: {name!r}.")
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(path, index=False)
        hashes[name] = sha(path)
    manifest = manifest | {"outputs_sha256": hashes}
    (partial / "MANIFEST.json").write_text(json.dumps(json_safe(manifest), indent=2) + "\n")
    os.replace(partial, final)
    if not dry_run:
        for p in final.rglob("*"):
            if p.is_file():
                p.chmod(0o444)
        dirs = sorted((p for p in final.rglob("*") if p.is_dir()), key=lambda d: -len(d.parts))
        for d in [*dirs, final]:
            d.chmod(0o555)
    return hashes


def band_counts(pairs: pd.DataFrame) -> dict[str, int]:
    """Pairs (kind 'all') above the band (observed > 97.5th percentile), inside it and below it
    (observed < 2.5th percentile)."""
    p = pairs.loc[pairs["kind"].eq("all")]
    above = int((p["observed"] > p["perm_p975"]).sum())
    below = int((p["observed"] < p["perm_p025"]).sum())
    return {"pairs": len(p), "above": above, "inside": len(p) - above - below, "below": below}


def summary(tables: dict[str, pd.DataFrame], pooled: str) -> dict[str, Any]:
    """One reference's tables: counts by window; pairs above, inside and below the band by window
    and for the pooled window; for the pooled window the domain ranked first by strength (a
    preview, not a finding) and the diagnostics (mean span, papers spanning 2+ domains, the
    same-label share of within-paper slot pairs: observed and expected, the expected share null at
    paper level, where it is fixed by construction); and, paper level, the mixing check by
    window."""
    strata = tables[mx.STRATA_FILE]
    pairs = tables[mx.PAIR_FILE]
    hub = tables[mx.HUB_FILE]
    hw = hub.loc[hub["window"].eq(pooled) & hub["kind"].eq("all") & hub["statistic"].eq("strength")]
    top = hw.sort_values("rank_observed").iloc[0] if len(hw) else None
    diag = strata.loc[strata["window"].eq(pooled)]
    diag_cols = [c for c in strata.columns if c.endswith(("_observed", "_expected"))]
    sizes = [c for c in ("n_eligible", "n_rows", "n_slots", "n_papers_2plus_slots") if c in strata]
    out = {
        "windows": strata[["window", *sizes]].to_dict("records"),
        "pooled_window": pooled,
        "pooled_band": band_counts(pairs.loc[pairs["window"].eq(pooled)]),
        "band_by_window": {str(w): band_counts(g) for w, g in pairs.groupby("window", sort=False)},
        "pooled_strength_rank_1": None
        if top is None
        else {
            "domain": top["domain"],
            "oe": float(top["oe"]),
            "share_permutations_ranked_first": float(top["share_permutations_ranked_first"]),
            "rank_oe": float(top["rank_oe"]),
            "oe_relative_to_papers": float(top["oe_relative_to_papers"]),
        },
        "pooled_diagnostics": diag[diag_cols].iloc[0].to_dict() if len(diag) else None,
        "constant_hub_statistics": sorted(
            set(hub.loc[hub["window"].eq(pooled) & hub["constant"], "statistic"])
        ),
    }
    if mx.MIXING_FILE in tables:
        cols = [
            "window",
            "mixing_check_n_pairs",
            "mixing_check_max_relative_difference",
            "mixing_check_max_pair",
            "n_trades",
            "n_trades_with_a_swap",
        ]
        out["mixing_check_by_window"] = strata[cols].to_dict("records")
    return out


def projected_seconds(
    reference: str,
    by_window: dict[str, float],
    n_rows: dict[str, int],
    n: int,
    n_protocol: int,
    spec: Any,
) -> float:
    """The time the protocol's number of samples would take, from the measured windows: the
    curveball's trades grow as burn_in + thin x (n - 1) per row, the shuffle's work as n."""
    if reference != mx.PAPER_LEVEL:
        return round(sum(by_window.values()) * n_protocol / max(n, 1), 1)
    total = 0.0
    for window, seconds in by_window.items():
        now = mx.chain_trades(n_rows[window], spec)
        then = mx.chain_trades(n_rows[window], replace(spec, n_permutations=n_protocol))
        total += seconds * (then / now if now else 1.0)
    return round(total, 1)


def run(
    root: Path,
    analysis: Path,
    dry_run: bool = False,
    out: Path | None = None,
    n_permutations: int | None = None,
    batch: int = 32,
    check_clean: bool = True,
    progress: bool = False,
) -> Path:
    """Run the preview once; returns its folder."""
    if n_permutations is not None and not dry_run:
        raise GuardError("--n-permutations is for --dry-run only; the preview uses the protocol's.")
    if check_clean and not dry_run:
        require_clean("the D8 preview")
    cfg = yaml.safe_load(analysis.read_text())
    if cfg.get("status") != "committed_before_results":
        raise GuardError("The analysis protocol is not marked committed_before_results.")
    settings = an.settings_from_protocol(cfg)
    specs = {
        mx.PAPER_LEVEL: mx.paper_spec_from_settings(settings, n_permutations),
        mx.UNIT_LEVEL: mx.unit_spec_from_settings(settings, n_permutations),
    }
    final = target(root, cfg, dry_run, out)
    if final.exists() or final.with_name(final.name + ".partial").exists():
        raise GuardError(f"{final} (or its .partial) exists: the preview is written once.")
    drv = load_driver()
    paths = drv.input_paths(root, cfg)
    missing = [str(p.relative_to(root)) for p in paths.values() if not p.exists()]
    if missing:
        raise GuardError(f"Inputs missing: {missing}.")
    inputs = {str(p.relative_to(root)): sha(p) for p in paths.values()}
    audited_dir = root / cfg["outputs"]["dir"] / SOURCE_STAGE
    audited = check_audited(root, audited_dir, inputs)
    problems = drv.check_l1_manifest(root, paths, settings.hand_check, cfg["cohort"])
    if problems:
        raise GuardError("The cohort is not the one L1 built and froze: " + "; ".join(problems))
    codes, guard = drv.guarded_codes(paths, SOURCE_STAGE)
    if guard.get("overrides_applied") != audited["overrides_applied"]:
        raise GuardError(
            f"The codes carry {guard.get('overrides_applied')} audit overrides, the audited run "
            f"{audited['overrides_applied']}: they are not the audited codes."
        )

    cohort = an.prepare_cohort(pd.read_parquet(paths["cohort"]), settings.max_year)
    occurrences = pd.read_parquet(paths["occurrences"], columns=["pmid", "unit_id"])
    occ = an.occurrence_table(occurrences, codes, cohort)
    pubs = an.publication_table(cohort, occ)
    elig = an.eligible(pubs, settings.primary, settings.eligible_rule)
    periods = an.periods_table(cohort, settings)
    check_periods(periods, pd.read_csv(audited_dir / PERIODS_OUT))
    pooled = f"{settings.primary[0]}-{settings.primary[1]}"
    windows = pd.concat(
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

    def show(reference: str):
        def report(window: str, done: int, n: int) -> None:
            if progress and done == n:
                print(f"  {reference} {window}: {done}/{n} samples", flush=True)

        return report

    audited_pairs = pd.read_csv(audited_dir / PAIRS_OUT)
    audited_profiles = pd.read_csv(audited_dir / PROFILES_OUT)
    results: dict[str, dict[str, pd.DataFrame]] = {}
    timing: dict[str, Any] = {}
    compared: dict[str, str] = {}
    for name in REFERENCES:
        by_window: dict[str, float] = {}
        t0 = time.perf_counter()
        if name == mx.PAPER_LEVEL:
            tables = mx.paper_level_reference(
                occ,
                elig,
                windows,
                specs[name],
                batch=PAPER_BATCH,
                progress=show(name),
                timings=by_window,
            )
        else:
            tables = mx.unit_level_reference(
                occ,
                elig,
                windows,
                specs[name],
                batch=batch,
                progress=show(name),
                timings=by_window,
            )
        seconds = time.perf_counter() - t0
        n_pairs = check_observed(tables[mx.PAIR_FILE], audited_pairs)
        n_hub = check_hub_observed(tables[mx.HUB_FILE], audited_pairs, audited_profiles)
        compared[name] = (
            f"{n_pairs} pair rows equal the audited pair_counts_by_window.csv; {n_hub} domain "
            "rows (papers, papers with a partner) equal the audited pair counts and partner "
            "profiles"
        )
        results[name] = tables
        strata = tables[mx.STRATA_FILE].set_index("window")
        n_rows_col = "n_rows" if name == mx.PAPER_LEVEL else "n_papers_with_slots"
        n_protocol = protocol_n(settings, name)
        timing[name] = {
            "seconds_total": round(seconds, 3),
            "seconds_by_window": by_window,
            "n_permutations": specs[name].n_permutations,
            "n_permutations_protocol": n_protocol,
            "projected_seconds_for_protocol_n": projected_seconds(
                name,
                by_window,
                {str(w): int(v) for w, v in strata[n_rows_col].items()},
                specs[name].n_permutations,
                n_protocol,
                specs[name],
            ),
        }
    timing["seconds_total"] = round(sum(t["seconds_total"] for t in timing.values()), 3)
    timing["projected_seconds_total_for_protocol_n"] = round(
        sum(timing[r]["projected_seconds_for_protocol_n"] for r in REFERENCES), 1
    )
    mixing = cfg["domain_mixing"]
    me = Path(__file__).resolve()
    paper, unit = specs[mx.PAPER_LEVEL], specs[mx.UNIT_LEVEL]
    manifest = {
        "label": DRY_LABEL if dry_run else LABEL,
        "dry_run": dry_run,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "script": {"path": str(me.relative_to(ROOT)), "sha256": sha(me)},
        "commit": head_commit(),
        "uncommitted_under_checked_paths": bool(git("status", "--porcelain", "--", *CLEAN_PATHS)),
        "analysis_protocol": {
            "path": str(analysis.relative_to(root)),
            "sha256": sha(analysis),
            "status": cfg.get("status"),
            "decided_on": cfg.get("decided_on"),
        },
        "permutation": {
            "status": settings.permutation_status,
            "primary": settings.permutation_primary,
            "settings_sha256": block_sha(mixing),
            "domain_mixing_block": manifest_block(mixing),
            "institution_split": INSTITUTION_SPLIT,
            "p_value": "two-sided, min(1, 2 min(tails)), each tail (1 + count) / (n + 1)",
            "percentiles": "2.5th and 97.5th of the sampled counts, numpy linear interpolation",
            "expected": "the arithmetic mean of the sampled counts",
            "constant": "a pair count or hub statistic equal to its observed value in every "
            "sample (its p of 1 carries no information)",
            "hub_ranks": "largest first, except max_partner_share (smallest first: the most "
            "balanced profile)",
            "references": {
                mx.PAPER_LEVEL: {
                    "role": mx.ROLES[mx.PAPER_LEVEL],
                    "folder": mx.PAPER_LEVEL,
                    "n_permutations": paper.n_permutations,
                    "n_permutations_protocol": protocol_n(settings, mx.PAPER_LEVEL),
                    "seed": paper.seed,
                    "burn_in_trades_per_row": paper.burn_in_trades_per_row,
                    "thin_trades_per_row": paper.thin_trades_per_row,
                    "stratify_by": paper.stratify_by,
                    "pooled_window": paper.pooled_window,
                    "rng": mx.CURVEBALL_RNG,
                    "choices": list(mx.PAPER_LEVEL_CHOICES),
                    "mixing_check": "reported, not a gate: mixing_check_by_window.csv and the "
                    "largest relative difference per window in strata_by_window.csv",
                    "diagnostics": "mean span and papers spanning 2+ domains, observed and "
                    "expected (equal by construction, computed from the samples); the "
                    "same-label share of within-paper slot pairs, observed only (unchanged by "
                    "construction, a convention: its expected column is empty); "
                    "papers_with_domain in hub_by_window.csv (constant: the column sums)",
                },
                mx.UNIT_LEVEL: {
                    "role": mx.ROLES[mx.UNIT_LEVEL],
                    "folder": mx.UNIT_LEVEL,
                    "unit": unit.unit,
                    "n_permutations": unit.n_permutations,
                    "n_permutations_protocol": protocol_n(settings, mx.UNIT_LEVEL),
                    "seed": unit.seed,
                    "stratify_by": unit.stratify_by,
                    "pooled_window": unit.pooled_window,
                    "rng": mx.RNG,
                    "diagnostics": "not part of the test: papers_with_domain and "
                    "oe_relative_to_papers (hub_by_window.csv); mean span, papers spanning 2+ "
                    "domains and same-label slot-pair share, observed and expected "
                    "(strata_by_window.csv)",
                },
            },
        },
        "inputs_sha256": inputs,
        "audited_run": audited,
        "guards": guard
        | {
            "audited_inputs": "every input hash equals the audited run's",
            "periods": "recomputed periods equal the audited periods.csv",
            "observed_counts": compared,
            "codes": f"{SOURCE_STAGE}: the audit's overrides applied",
            "run_log": "the audited manifest is the one runs.log records",
        },
        "timing": timing,
        "modules_sha256": {m: sha(ROOT / m) for m in MODULES if (ROOT / m).exists()},
        "versions": versions(),
        "summary": {name: summary(results[name], pooled) for name in REFERENCES},
    }
    tables = {f"{name}/{file}": df for name in REFERENCES for file, df in results[name].items()}
    write_once(tables, manifest, final, dry_run)
    return final


def protocol_n(settings: Any, reference: str) -> int:
    """The protocol's number of samples for a reference."""
    if reference == mx.PAPER_LEVEL:
        return int(settings.paper_level_n_permutations or 0)
    return int(settings.unit_level_n_permutations or 0)


def versions() -> dict[str, str]:
    import numpy
    import scipy

    return {
        "python": sys.version.split()[0],
        "numpy": numpy.__version__,
        "pandas": pd.__version__,
        "scipy": scipy.__version__,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--n-permutations", type=int, default=None)
    ap.add_argument("--batch", type=int, default=32)
    args = ap.parse_args()
    try:
        final = run(
            ROOT,
            ANALYSIS,
            dry_run=args.dry_run,
            out=args.out,
            n_permutations=args.n_permutations,
            batch=args.batch,
            progress=True,
        )
    except GuardError as e:
        sys.exit(f"Stopping: {e}")
    man = json.loads((final / "MANIFEST.json").read_text())
    print(f"Wrote {final} ({'dry run' if args.dry_run else 'preview'})")
    print(json.dumps({"timing": man["timing"], "summary": man["summary"]}, indent=2))


if __name__ == "__main__":
    main()
