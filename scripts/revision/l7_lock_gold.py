"""Plan step L7c, last part: lock the gold set.

Prof. Jiang agreed (e-mail, 26 Nov 2026) to lock the settled labels without reviewing the 64
settled units, keeping both raters' original labels. The lock rebuilds the gold table from the
frozen inputs with the record builder (scripts/revision/l7_gold_record.py), checks that it is
byte for byte the gold_set.csv of record version 1 (whose MANIFEST must still verify), and writes,
once:

  data/labels_v2/gold/gold_locked.parquet  one row per gold unit, read-only: sample, stratum and
                                           design probability, both raters' labels as rated, the
                                           gold label and how it was decided; no text
  outputs_v2/l7_gold/gold_lock.json        when and on whose decision, counts, and the sha256 of
                                           the lock and of every input

No model label is read. locked_gold() returns the table only while it still matches the lock
record; anything scored against the gold set reads it through that function.

Usage:
    python scripts/revision/l7_lock_gold.py lock
    python scripts/revision/l7_lock_gold.py verify
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / "data/labels_v2/gold"
OUT = ROOT / "outputs_v2/l7_gold"
LOCK = GOLD / "gold_locked.parquet"
LOCK_RECORD = OUT / "gold_lock.json"
RECORD = OUT / "record_v1"
VALIDATION = ROOT / "outputs_v2/l7_validation"
FLAGS = ("unresolved_a", "unresolved_b", "b_resaved_after_talk", "gold_unresolved")
COLUMNS = [
    "unit_id",
    "sample",
    "stratum",
    "pi_total",
    "item_a",
    "code_a",
    "unresolved_a",
    "item_b",
    "code_b",
    "unresolved_b",
    "b_resaved_after_talk",
    "gold_code",
    "gold_unresolved",
    "decided",
    "settlement_group",
    "settlement_item",
]
DECISION = {
    "date": "2026-11-26",
    "by": "Prof. Jiang, senior author (e-mail of 26 Nov 2026)",
    "terms": (
        "Lock the settled labels without the third review of the 64 settled units; keep both "
        "raters' original labels; describe the midstream clarification and the 32 re-saved "
        "labels in the Methods; report human agreement before and after it separately."
    ),
    "third_review": "not done: waived by the decision above",
}


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table_sha(df: pd.DataFrame) -> str:
    """Hash of the table's content, independent of how the parquet file encodes it."""
    buf = io.StringIO()
    df.to_csv(buf, index=False, lineterminator="\n")
    return hashlib.sha256(buf.getvalue().encode()).hexdigest()


def verify_manifest(folder: Path) -> str:
    """Stop unless every file the record's MANIFEST lists still has its hash; return the
    MANIFEST's own hash."""
    manifest = folder / "MANIFEST.txt"
    for line in manifest.read_text().splitlines():
        digest, rel = line.split("  ", 1)
        if sha(folder / rel) != digest:
            sys.exit(f"{folder.name}/{rel} differs from its MANIFEST. Stopping.")
    return sha(manifest)


def lock_table(gold_csv: pd.DataFrame, draw: pd.DataFrame, codes: list[str]) -> pd.DataFrame:
    """The locked rows: the record's gold table (flags as 'yes' or ''), with each unit's
    stratum from the draw, and no text."""
    g = gold_csv.merge(
        draw[["unit_id", "draw", "stratum"]], on="unit_id", how="left", validate="one_to_one"
    )
    if g["draw"].isna().any() or not g["draw"].eq(g["sample"]).all():
        sys.exit("The gold table and the draw disagree on a unit's sample. Stopping.")
    if g["unit_id"].duplicated().any() or len(g) != len(draw):
        sys.exit("The gold table does not hold each drawn unit once. Stopping.")
    bad = sorted(set(g["gold_code"]) - set(codes))
    if bad:
        sys.exit(f"Gold codes outside the codebook: {bad}. Stopping.")
    for c in FLAGS:
        vals = set(g[c].fillna("").astype(str))
        if not vals <= {"yes", ""}:
            sys.exit(f"{c} holds values other than 'yes' and blank: {sorted(vals)}. Stopping.")
        g[c] = g[c].fillna("").astype(str).eq("yes")
    t = g[COLUMNS].sort_values("unit_id").reset_index(drop=True)
    t["pi_total"] = t["pi_total"].astype(float)
    t[["item_a", "item_b"]] = t[["item_a", "item_b"]].astype(int)
    t["settlement_item"] = pd.to_numeric(t["settlement_item"], errors="coerce").astype("Int64")
    return t


def counts(t: pd.DataFrame) -> dict:
    return {
        "units": len(t),
        "by_sample": t["sample"].value_counts().sort_index().to_dict(),
        "decided": t["decided"].value_counts().sort_index().to_dict(),
        "gold_unresolved": int(t["gold_unresolved"].sum()),
        "raters_agreed": int((t["code_a"] == t["code_b"]).sum()),
        "b_resaved_after_talk": int(t["b_resaved_after_talk"].sum()),
    }


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()


def lock_main() -> None:
    if LOCK.exists() or LOCK_RECORD.exists():
        sys.exit("The gold set is already locked. A lock is written once.")
    if VALIDATION.exists():
        sys.exit(f"{VALIDATION.name} exists: the lock must precede any scoring.")
    me = Path(__file__).resolve().relative_to(ROOT)
    if git("status", "--porcelain", "--", str(me)):
        sys.exit(f"Commit {me} before locking, so the lock names the code that wrote it.")
    rec, dg = load("l7_gold_record"), load("l7_draw_gold")
    manifest_sha = verify_manifest(RECORD)
    _, csvs = rec.build(1)
    gold_csv = csvs["data/gold_set.csv"][0]
    on_disk = RECORD / "data/gold_set.csv"
    if gold_csv.to_csv(index=False).encode() != on_disk.read_bytes():
        sys.exit("The gold table rebuilt from the frozen inputs differs from record v1. Stopping.")
    draw = pd.read_parquet(GOLD / "gold_draw.parquet")
    codes = dg.codebook_table()["code"].tolist()
    t = lock_table(pd.read_csv(on_disk, dtype=str, keep_default_na=False), draw, codes)
    t.to_parquet(LOCK, index=False)
    inputs = [
        GOLD / "rater_A_page.csv",
        GOLD / "rater_B_page.csv",
        GOLD / "settlement_page.csv",
        GOLD / "rater_keys.parquet",
        GOLD / "gold_draw.parquet",
        on_disk,
    ]
    record = {
        "locked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "decision": DECISION,
        "lock": str(LOCK.relative_to(ROOT)),
        "lock_sha256": sha(LOCK),
        "table_sha256": table_sha(pd.read_parquet(LOCK)),
        "counts": counts(t),
        "inputs_sha256": {str(p.relative_to(ROOT)): sha(p) for p in inputs},
        "record_v1_manifest_sha256": manifest_sha,
        "model_labels_read": False,
        "script": str(me),
        "script_sha256": sha(ROOT / me),
        "commit": git("rev-parse", "HEAD"),
    }
    LOCK_RECORD.write_text(json.dumps(record, indent=2) + "\n")
    for p in (LOCK, LOCK_RECORD):
        p.chmod(0o444)
    print(json.dumps({k: record[k] for k in ("locked_at", "lock_sha256", "counts")}, indent=1))


def locked_gold() -> pd.DataFrame:
    """The locked gold table, only if file and content still match the lock record."""
    if not LOCK_RECORD.exists():
        sys.exit("The gold set is not locked. Stopping.")
    record = json.loads(LOCK_RECORD.read_text())
    if sha(LOCK) != record["lock_sha256"]:
        sys.exit("gold_locked.parquet differs from the lock record. Stopping.")
    t = pd.read_parquet(LOCK)
    if table_sha(t) != record["table_sha256"]:
        sys.exit("The locked table's content differs from the lock record. Stopping.")
    return t


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["lock", "verify"])
    args = ap.parse_args()
    if args.command == "lock":
        lock_main()
    else:
        t = locked_gold()
        print(json.dumps({"verified": True, **counts(t)}, indent=1))


if __name__ == "__main__":
    main()
