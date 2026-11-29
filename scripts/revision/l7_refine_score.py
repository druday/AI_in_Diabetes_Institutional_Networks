"""Refinement runs of codebook v2.1 on the gold set, scored against the locked gold labels.

Uday (26 Nov 2026) decided to refine the codebook on the whole gold set. Each refinement run
labels the 254 gold units with the draft version 2.1 (l5_label.py --protocol
config/protocol_v2_1.yaml, run gold, gold2, ...). This scores a run's final labels against the
locked gold set (read through l7_lock_gold.locked_gold()), with the same matching rule as the
first test (a blank or UNRESOLVED label never matches), and lists every mismatch for the next
round. These figures are diagnostics of a codebook fitted to these same units: they are not a
validation result. The validation is the fresh sample (l7_draw_fresh.py).

Writes outputs_v2/v2_1/refine_<run>/ (scores.json, mismatches.csv, confusion.csv) and prints
the scores.

Usage:
    python scripts/revision/l7_refine_score.py --run gold
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "data/labels_v2/runs_v2_1"
OUT = ROOT / "outputs_v2/v2_1"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True)
    args = ap.parse_args()
    lk, v, ag, rec = (
        load("l7_lock_gold"),
        load("l7_validate"),
        load("l7_rater_agreement"),
        load("l7_gold_record"),
    )
    gold = lk.locked_gold()
    final_path = RUNS / args.run / "final_labels.parquet"
    if not final_path.exists():
        sys.exit(f"No final labels for run {args.run!r}; run l5_label.py report first.")
    final = pd.read_parquet(final_path)
    if set(final["unit_id"]) != set(gold["unit_id"]):
        sys.exit("The run did not label exactly the 254 gold units. Stopping.")
    s = v.scored(gold, final)
    out = OUT / f"refine_{args.run}"
    out.mkdir(parents=True, exist_ok=True)
    res = {
        "scored_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "run": args.run,
        "final_labels_sha256": hashlib.sha256(final_path.read_bytes()).hexdigest(),
        "manifest": json.loads((RUNS / args.run / "manifest.json").read_text())["hashes"],
        "note": "diagnostic: the codebook was fitted to these units; not a validation result",
    }
    for name, sub in (
        ("all", s),
        ("random", s[s["sample"] == "random"]),
        ("enriched", s[s["sample"] == "enriched"]),
    ):
        res[name] = v.agreement(ag, sub["model_code"].tolist(), sub["gold_code"].tolist())
    res["by_status"] = v.by_group(s, "status")
    (out / "scores.json").write_text(json.dumps(res, indent=2) + "\n")
    units = pd.read_parquet(ROOT / "data/labels_v2/units.parquet", columns=["unit_id", "unit_text"])
    mis = s.loc[~s["match"]].merge(units, on="unit_id", how="left", suffixes=("", "_u"))
    mis["text"] = mis["unit_text"].map(rec.mask)
    mis["model_note"] = mis.apply(
        lambda r: r["note_adj"] if r["status"] != "agreed" else r["note_1"], axis=1
    )
    cols = ["unit_id", "sample", "text", "gold_code", "model_code", "status", "code_1", "code_2"]
    mis[[*cols, "code_adj", "model_note"]].sort_values(["gold_code", "model_code"]).to_csv(
        out / "mismatches.csv", index=False
    )
    v.confusion(s).to_csv(out / "confusion.csv", index=False)
    for name in ("all", "random", "enriched"):
        print(f"{name}: {v.fmt(rec, res[name])}")
    print(f"{len(mis)} mismatches -> {out.relative_to(ROOT)}/mismatches.csv")


if __name__ == "__main__":
    main()
