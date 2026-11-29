"""Plan step L6: draw the human audit of adjudicated labels (D4), once, from the whole-frame run.

Settings in config/evaluation_v2.yaml, human_audit_v2_1, decided in full before the draw (27 Nov
2026): rater A audits 200 units drawn by simple
random sampling from the units the adjudicator labeled in run
full under frozen protocol v2.1 (status adjudicated: the disagreements and the low-confidence
agreements). The units left unresolved are not in the pool; they stay unresolved and are reported
separately. Every unit rater A has labeled or seen beside a model label is excluded: gold, pilot,
smoke, the fresh 1,000, the final validation's 254 and units shown beside a model label (exact
text match). The exclusions reuse l7_draw_final.frame_strata.

The route of each drawn unit (disagreement when the two passes gave different codes, else
low_confidence_agreement) is kept in the draw for the report. It is never shown to the rater, and
no code, confidence or note of the run is written to a file the rater sees.

Refuses unless the run is finished (every batch of both passes and the adjudication done, the
label table finished and equal to the table the batch files give), the run's manifest hashes equal
the v2.1 lock, and everything under scripts/revision, config and src is committed.

Refuses too while the settings block, or any "status" inside it, is not "decided" (review of
27 Nov 2026: a proposed rule inside the hashed block would lock scoring out once settled).

Writes, read-only:
    data/labels_v2/audit_v2_1/audit_ids.txt       the drawn unit IDs, sorted (the rater tools'
                                                  input; no route)
    outputs_v2/l6_audit/audit_draw.parquet        unit_id, route (kept away from the workbook)
    outputs_v2/l6_audit/draw_summary.csv          route counts in the pool and in the draw
    outputs_v2/l6_audit/draw_manifest.json        settings and their hash, pool, exclusions,
                                                  hashes of the run and every input, commit
Prints the pool size and n only: the route mix stays in the files, out of the rater's terminal.

Usage:
    python scripts/revision/l6_draw_audit.py
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology.analysis_v2_1 import (  # noqa: E402
    GuardError,
    check_manifest,
    check_run_finished,
)
from ai_diabetology.labeling_v2 import stage_status  # noqa: E402

EVALUATION = ROOT / "config/evaluation_v2.yaml"
FINAL_IDS = ROOT / "data/labels_v2/final/final_ids.txt"
FINAL_MANIFEST = ROOT / "outputs_v2/l7_final/draw_manifest.json"
OUT = ROOT / "data/labels_v2/audit_v2_1"
RECORDS = ROOT / "outputs_v2/l6_audit"
KEY = "human_audit_v2_1"
STAGES = ("pass1", "pass2", "adjudication")
ROUTES = ("disagreement", "low_confidence_agreement")
DRAW_COLUMNS = ["unit_id", "route"]
COMPARED = ["unit_id", "status", "final_code", "code_1", "code_2"]
MODULES = [
    "l6_draw_audit",
    "l7_draw_final",
    "l7_draw_gold",
    "l7_draw_retest",
    "l5_label",
    "t0_codebook_audit",
]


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


def ids_sha(ids) -> str:
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()


def not_decided(block, where: str = KEY) -> list[str]:
    """Every "status" in the block, at any depth, that is not "decided", by its place."""
    found = []
    if isinstance(block, dict):
        for k, v in block.items():
            if k == "status" and v != "decided":
                found.append(f"{where}: {v}")
            else:
                found += not_decided(v, f"{where}.{k}")
    elif isinstance(block, list):
        for i, v in enumerate(block):
            found += not_decided(v, f"{where}[{i}]")
    return found


def settings(ev: dict) -> dict:
    """The audit's settings, only if every part is decided, the decision is recorded, and the
    design is the one implemented here. The whole block is hashed at the draw and re-checked at
    scoring, so nothing in it may still be open at the draw."""
    cfg = ev.get(KEY) or {}
    if cfg.get("status") != "decided":
        sys.exit("The human audit's settings are not decided. Stopping.")
    open_items = not_decided(cfg)
    if open_items:
        sys.exit(
            "Parts of the human audit's settings are not decided ("
            + "; ".join(open_items)
            + "). Settle them before the draw. Stopping."
        )
    if not str(cfg.get("decided_by") or "").strip():
        sys.exit("The human audit's settings do not say who decided them. Stopping.")
    if cfg.get("pool_status") != "adjudicated" or cfg.get("design") != "simple_random":
        sys.exit("Only a simple random draw from the adjudicated units is implemented. Stopping.")
    return cfg


def check_batches(statuses: dict[str, dict[str, str]]) -> dict[str, int]:
    """Stop unless both passes and the adjudication have batches and every one is done: a failed
    or pending batch leaves units unlabeled or awaiting adjudication."""
    counts = {}
    for stage in STAGES:
        st = statuses.get(stage) or {}
        if not st:
            sys.exit(f"The run has no {stage} batches. Stopping.")
        c = Counter(st.values())
        if set(c) != {"done"}:
            sys.exit(f"The run's {stage} has batches not done ({dict(c)}). Stopping.")
        counts[stage] = len(st)
    return counts


def check_labels(labels: pd.DataFrame, rebuilt: pd.DataFrame) -> None:
    """Stop unless the label table is finished (the analysis's own guard) and is the table the
    run's batch files give now (a report written before the last batch would be stale)."""
    try:
        check_run_finished(labels)
    except GuardError as e:
        sys.exit(f"{e} Stopping.")
    a = labels[COMPARED].sort_values("unit_id").reset_index(drop=True)
    b = rebuilt[COMPARED].sort_values("unit_id").reset_index(drop=True)
    if not a.equals(b):
        sys.exit("final_labels.parquet is not the table the run's batch files give. Stopping.")


def check_lock(
    manifest: dict, lock: dict, protocol_name: str, protocol_sha: str, units_sha: str, n: int
) -> None:
    """Stop unless the run was labeled with the locked protocol, prompts and unit table."""
    problems = check_manifest(manifest, lock, protocol_name, units_sha256=units_sha, n_labels=n)
    if (lock.get("hashes") or {}).get(protocol_name) != protocol_sha:
        problems.append(f"{protocol_name}: the file on disk differs from the lock")
    if problems:
        sys.exit("The run is not the locked one: " + "; ".join(problems) + ". Stopping.")


def routes(labels: pd.DataFrame) -> pd.Series:
    """disagreement where the two passes gave different codes, else low_confidence_agreement
    (an adjudicated unit whose passes agreed had a confidence below the threshold)."""
    differ = labels["code_1"].astype(str).ne(labels["code_2"].astype(str))
    return pd.Series(np.where(differ, ROUTES[0], ROUTES[1]), index=labels.index)


def excluded_sets(cfg: dict, df) -> tuple[dict[str, set[str]], dict]:
    """The units rater A has labeled or seen beside a model label, by reason, and the hashes of
    the files that decide them. The final validation's exclusions come from
    l7_draw_final.frame_strata (df); the final validation's own units are added, checked against
    its draw manifest."""
    base = {
        "strata": "t0_keyword_tally",
        "exclude": [e for e in cfg["exclude"] if e != "final_validation"],
        "shown_with_labels_files": cfg["shown_with_labels_files"],
    }
    _, excluded, inputs = df.frame_strata(base)
    drawn = json.loads(FINAL_MANIFEST.read_text())["files_sha256"]
    if sha(FINAL_IDS) != drawn.get(str(FINAL_IDS.relative_to(ROOT))):
        sys.exit("final_ids.txt differs from the drawn file. Stopping.")
    excluded["final_validation"] = set(FINAL_IDS.read_text().split())
    if set(cfg["exclude"]) != set(excluded):
        sys.exit("The exclusions are not the decided ones. Stopping.")
    record = {
        "units_table_sha256": inputs["units_table_sha256"],
        "excluded_sets": {k: len(v) for k, v in excluded.items()},
        "exclusion_inputs_sha256": inputs["inputs_sha256"]
        | {str(p.relative_to(ROOT)): sha(p) for p in (FINAL_IDS, FINAL_MANIFEST)},
    }
    return excluded, record


def audit_pool(labels: pd.DataFrame, excluded: dict[str, set[str]]) -> tuple[pd.DataFrame, dict]:
    """The adjudicated units outside every excluded set, sorted by unit ID, with their route;
    counts by reason of the adjudicated units each set removes."""
    adj = labels.loc[labels["status"].eq("adjudicated")].copy()
    adj["route"] = routes(adj)
    used = set().union(*excluded.values()) if excluded else set()
    pool = adj.loc[~adj["unit_id"].isin(used), DRAW_COLUMNS]
    pool = pool.sort_values("unit_id").reset_index(drop=True)
    counts = {
        "run_units": len(labels),
        "status_counts": labels["status"].value_counts().sort_index().to_dict(),
        "adjudicated": len(adj),
        "unresolved_not_in_pool": int(labels["status"].eq("unresolved").sum()),
        "adjudicated_excluded": {k: int(adj["unit_id"].isin(v).sum()) for k, v in excluded.items()}
        | {"union": int(adj["unit_id"].isin(used).sum())},
        "pool": len(pool),
        "pool_by_route": {r: int(pool["route"].eq(r).sum()) for r in ROUTES},
        "pool_ids_sha256": ids_sha(pool["unit_id"]),
    }
    return pool, counts


def draw_audit(pool: pd.DataFrame, n: int, seed: int, dr) -> pd.DataFrame:
    """n units at random without replacement from the sorted pool (l7_draw_retest.draw), so the
    draw depends only on the pool and the seed; sorted by unit ID."""
    pool = pool.sort_values("unit_id").reset_index(drop=True)
    ids = set(dr.draw(pool["unit_id"].tolist(), n, seed))
    return pool.loc[pool["unit_id"].isin(ids), DRAW_COLUMNS].reset_index(drop=True)


def check_disjoint(ids, excluded: dict[str, set[str]]) -> None:
    """Stop if a drawn unit is in an excluded set."""
    used = set().union(*excluded.values()) if excluded else set()
    if set(ids) & used:
        sys.exit("The drawn set holds units already used. Stopping.")


def check_draw(design: pd.DataFrame, expected: pd.DataFrame, excluded: dict[str, set[str]]):
    """Stop unless the drawn table is the seeded draw from the pool, unit and route, and shares no
    unit with the excluded sets."""
    check_disjoint(design["unit_id"], excluded)
    a = design[DRAW_COLUMNS].sort_values("unit_id").reset_index(drop=True)
    b = expected[DRAW_COLUMNS].sort_values("unit_id").reset_index(drop=True)
    if not a.equals(b):
        sys.exit("The drawn set is not the seeded draw from the pool. Stopping.")


def derive(cfg: dict) -> dict:
    """Every check and the seeded draw, from the run, the exclusions and the settings. The draw
    and the scoring both call this; its record must be the same at both."""
    l5, dr, df = load("l5_label"), load("l7_draw_retest"), load("l7_draw_final")
    protocol_path = ROOT / cfg["protocol"]
    l5.select_protocol(protocol_path)
    protocol = l5.load_protocol_v2(protocol_path)
    if protocol.get("status") != "frozen":
        sys.exit("Protocol version 2.1 is not frozen. Stopping.")
    l5.check_frozen(protocol, cfg["run"])
    rd = l5.run_dir(protocol, cfg["run"])
    manifest = json.loads((rd / "manifest.json").read_text())
    if manifest.get("run") != cfg["run"]:
        sys.exit(f"The run's manifest is not run {cfg['run']}. Stopping.")
    lock = json.loads(l5.LOCK.read_text())
    labels = pd.read_parquet(rd / "final_labels.parquet")
    units_table = ROOT / protocol["units"]["table"]
    check_lock(
        manifest, lock, protocol_path.name, sha(protocol_path), sha(units_table), len(labels)
    )
    batches = check_batches({s: stage_status(rd / s) for s in STAGES})
    check_labels(labels, l5.final_table(protocol, rd))
    excluded, ex_record = excluded_sets(cfg, df)
    pool, counts = audit_pool(labels, excluded)
    expected = draw_audit(pool, int(cfg["n"]), int(cfg["seed"]), dr)
    check_disjoint(expected["unit_id"], excluded)
    record = {
        "run": cfg["run"],
        "protocol": cfg["protocol"],
        "protocol_sha256": sha(protocol_path),
        "lock_sha256": sha(l5.LOCK),
        "run_manifest_sha256": sha(rd / "manifest.json"),
        "final_labels_sha256": sha(rd / "final_labels.parquet"),
        "batches_done": batches,
        **ex_record,
        **counts,
    }
    return {"labels": labels, "excluded": excluded, "expected": expected, "record": record}


def summary_table(pool: dict, draw: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"route": r, "pool": pool["pool_by_route"][r], "drawn": int(draw["route"].eq(r).sum())}
            for r in ROUTES
        ]
    )


def main() -> None:
    if OUT.exists() or RECORDS.exists():
        sys.exit("The human audit has been drawn already. It is drawn once.")
    here = Path(__file__).resolve()
    me = here.relative_to(here.parents[2])
    df, dr = load("l7_draw_final"), load("l7_draw_retest")
    df.require_clean("drawing")
    cfg = settings(yaml.safe_load(EVALUATION.read_text()))
    d = derive(cfg)
    draw, rec = d["expected"], d["record"]
    if len(draw) != int(cfg["n"]):
        sys.exit("The draw does not hold the decided number of units. Stopping.")
    OUT.mkdir(parents=True)
    RECORDS.mkdir(parents=True)
    f_draw, f_ids = RECORDS / "audit_draw.parquet", OUT / "audit_ids.txt"
    draw.to_parquet(f_draw, index=False)
    f_ids.write_text("\n".join(sorted(draw["unit_id"])) + "\n")
    f_sum = RECORDS / "draw_summary.csv"
    summary_table(rec, draw).to_csv(f_sum, index=False)
    manifest = {
        "drawn_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "decided_by": cfg["decided_by"],
        "derived": rec,
        "n": len(draw),
        "drawn_by_route": {r: int(draw["route"].eq(r).sum()) for r in ROUTES},
        "seed": int(cfg["seed"]),
        "settings": cfg,
        "settings_sha256": dr.block_sha(cfg),
        "files_sha256": {str(p.relative_to(ROOT)): sha(p) for p in (f_draw, f_ids)},
        "draw_summary_sha256": sha(f_sum),
        "script": str(me),
        "modules_sha256": df.module_hashes(MODULES),
        "versions": df.versions(),
        "evaluation_config_sha256": sha(EVALUATION),
        "commit": git("rev-parse", "HEAD"),
    }
    (RECORDS / "draw_manifest.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    for p in (f_draw, f_ids, f_sum, RECORDS / "draw_manifest.json"):
        p.chmod(0o444)
    # the pool size and n only: the route mix is in the manifest, not on the rater's screen
    print(json.dumps({"drawn_at": manifest["drawn_at"], "pool": rec["pool"], "n": len(draw)}))


if __name__ == "__main__":
    main()
