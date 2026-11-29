"""The nine disagreement patterns of the first test, saved as a record (27 Nov 2026).

After the first test (protocol v2.0 against the locked gold set; l7_validate.py), every mismatch
(28 random, 32 enriched) was read against the gold label and grouped into nine patterns by the
diagnosis workflow of 26 Nov 2026 (wf_d252dd02-20d), whose results led to the codebook v2.1 changes
(docs/revision/codebook_v2_1_changes.md). Those results live in the workflow's journal, outside
the repository. This script re-derives the 60 mismatches from the locked gold set and the v2.0
labels the first test scored, takes from the journal each pattern's title, the convention the gold
set showed and the mismatched units the pattern covers, and writes them once to
outputs_v2/l7_validation/first_test_review/diagnosis_themes.json, with the journal's sha256. A
unit can belong to more than one pattern. No unit text is written.

Usage:
    python scripts/revision/l7_first_test_themes.py --journal PATH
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
FULL_V20 = ROOT / "data/labels_v2/runs/full"
OUT = ROOT / "outputs_v2/l7_validation/first_test_review/diagnosis_themes.json"
TITLES = {
    "T1": "An organization named with no unit",
    "T2": "Internal medicine and its divisions",
    "T3": "Statistics with epidemiology, informatics or mathematics",
    "T4": "Women's and reproductive health (V07 or V10)",
    "T5": "Research centers, institutes and laboratories",
    "T6": "Industry (V21) or another kind of body",
    "T7": "Engineering, physics and chemistry",
    "T8": "Public health, behavioral and social sciences",
    "T9": "Boundaries between clinical specialties",
}


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def first_sentences(text: str, n: int = 2) -> str:
    parts = [p.strip() for p in text.replace("\n", " ").split(". ") if p.strip()]
    out = ". ".join(parts[:n])
    return out if out.endswith(".") else out + "."


def themes_from_journal(rows: list[dict], mismatched: dict[str, str]) -> list[dict]:
    """Each pattern's proposer result: its title, the gold convention, and the mismatched units it
    covers (fixed, gold-inconsistent or left unfixed), with their sample."""
    out = {}
    for r in rows:
        v = r.get("value", r.get("result"))
        if r.get("type") != "result" or not isinstance(v, dict) or "convention" not in v:
            continue
        key = v["theme"][:2]
        units = sorted(
            {
                u if isinstance(u, str) else u.get("unit_id", "")
                for k in ("fixed", "gold_inconsistent", "left_unfixed")
                for u in v.get(k, [])
            }
        )
        covered = [u for u in units if u in mismatched]
        out[key] = {
            "key": key,
            "title": TITLES[key],
            "convention": first_sentences(v["convention"]),
            "units": covered,
            "random": sum(mismatched[u] == "random" for u in covered),
            "enriched": sum(mismatched[u] == "enriched" for u in covered),
        }
    if sorted(out) != sorted(TITLES):
        sys.exit(f"The journal holds patterns {sorted(out)}, not T1 to T9. Stopping.")
    return [out[k] for k in sorted(out)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--journal", type=Path, required=True)
    args = ap.parse_args()
    if OUT.exists():
        sys.exit(f"{OUT.relative_to(ROOT)} exists: it is written once.")
    lk, v = load("l7_lock_gold"), load("l7_validate")
    gold = lk.locked_gold()
    s = v.scored(gold, pd.read_parquet(FULL_V20 / "final_labels.parquet"))
    wrong = s.loc[~s["match"]]
    counts = wrong["sample"].value_counts().to_dict()
    if counts != {"enriched": 32, "random": 28}:
        sys.exit(
            f"The first test's mismatches are {counts}, not 28 random and 32 enriched. Stopping."
        )
    mismatched = dict(zip(wrong["unit_id"], wrong["sample"], strict=True))
    rows = [json.loads(line) for line in args.journal.read_text().splitlines() if line.strip()]
    themes = themes_from_journal(rows, mismatched)
    covered = set().union(*(set(t["units"]) for t in themes))
    record = {
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "mismatches": {"random": 28, "enriched": 32},
        "covered_by_a_pattern": len(covered),
        "in_no_pattern": sorted(set(mismatched) - covered),
        "themes": themes,
        "journal_sha256": hashlib.sha256(args.journal.read_bytes()).hexdigest(),
        "workflow": "wf_d252dd02-20d (26 Nov 2026)",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(record, indent=2) + "\n")
    OUT.chmod(0o444)
    print(json.dumps({t["key"]: (t["random"], t["enriched"]) for t in themes}))
    print("covered", len(covered), "of 60; in no pattern", len(record["in_no_pattern"]))


if __name__ == "__main__":
    main()
