"""Fresh evaluation sample for protocol version 2.1 (Uday, 26 Nov 2026).

After the first test missed the gate, Uday (first author, the decision maker) decided: refine the
codebook on the gold set, then label a fresh random sample of 1,000 units with the frozen version
2.1 (two Sonnet passes, Opus adjudication), and draw 100 of those 1,000 at random for human gold
labels. If the model's final label matches the gold label on at least 90 of the 100, the protocol
is final.

The draw is made once, before any version 2.1 label exists, from the unit table the gold set and
the full run used (its sha256 is checked), without replacement, excluding every unit already
labeled for a purpose other than the full run: the 254 gold units (the refinement set), the 500
pilot units and the 6 smoke-test units. The seeds are the ones in config/evaluation_v2.yaml,
committed before the draw. No unit text is printed.

Writes, read-only:
    data/labels_v2/fresh/fresh_1000_ids.txt   the 1,000, in draw order
    data/labels_v2/fresh/fresh_100_ids.txt    the 100 for gold labels, in draw order
    outputs_v2/l7_fresh/draw_manifest.json    seeds, pool, exclusions, hashes

Usage:
    python scripts/revision/l7_draw_fresh.py
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
UNITS = ROOT / "data/labels_v2/units.parquet"
GOLD_IDS = ROOT / "data/labels_v2/gold/gold_unit_ids.txt"
RUNS = ROOT / "data/labels_v2/runs"
GOLD_DRAW_MANIFEST = ROOT / "outputs_v2/l7_gold/draw_manifest.json"
EVALUATION = ROOT / "config/evaluation_v2.yaml"
OUT = ROOT / "data/labels_v2/fresh"
MANIFEST = ROOT / "outputs_v2/l7_fresh/draw_manifest.json"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def draw(
    unit_ids: list[str], excluded: set[str], n: int, n_sub: int, seed: int, seed_sub: int
) -> tuple[list[str], list[str]]:
    """n units at random without replacement from those not excluded, then n_sub of those n."""
    pool = pd.Series(sorted(set(unit_ids) - excluded))
    if len(pool) < n or n_sub > n:
        sys.exit(f"Cannot draw {n} then {n_sub} from a pool of {len(pool)}. Stopping.")
    big = pool.sample(n=n, random_state=seed, replace=False).tolist()
    sub = pd.Series(big).sample(n=n_sub, random_state=seed_sub, replace=False).tolist()
    return big, sub


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()


def main() -> None:
    if OUT.exists() or MANIFEST.exists():
        sys.exit("The fresh sample has been drawn already. It is drawn once.")
    me = Path(__file__).resolve().relative_to(ROOT)
    if git("status", "--porcelain", "--", str(me), str(EVALUATION.relative_to(ROOT))):
        sys.exit("Commit this script and the evaluation config before drawing.")
    cfg = yaml.safe_load(EVALUATION.read_text())["validation_gate"]["fresh_sample"]
    if cfg.get("status") != "decided":
        sys.exit("The fresh sample's settings are not decided. Stopping.")
    if sha(UNITS) != json.loads(GOLD_DRAW_MANIFEST.read_text())["units_table_sha256"]:
        sys.exit("The unit table differs from the one the gold set was drawn from. Stopping.")
    units = pd.read_parquet(UNITS, columns=["unit_id"])["unit_id"].tolist()
    gold = set(GOLD_IDS.read_text().split())
    pilot = set(pd.read_parquet(RUNS / "pilot/units.parquet")["unit_id"])
    smoke = set(pd.read_parquet(RUNS / "smoke/units.parquet")["unit_id"])
    excluded = gold | pilot | smoke
    big, sub = draw(
        units,
        excluded,
        int(cfg["n_ai"]),
        int(cfg["n_gold"]),
        int(cfg["seed_ai"]),
        int(cfg["seed_gold"]),
    )
    OUT.mkdir(parents=True)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    f_big, f_sub = OUT / "fresh_1000_ids.txt", OUT / "fresh_100_ids.txt"
    f_big.write_text("\n".join(big) + "\n")
    f_sub.write_text("\n".join(sub) + "\n")
    manifest = {
        "drawn_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "decided_by": "Uday (first author), 26 Nov 2026",
        "units_table_sha256": sha(UNITS),
        "units_in_table": len(units),
        "excluded": {
            "gold": len(gold),
            "pilot": len(pilot),
            "smoke": len(smoke),
            "union": len(excluded),
        },
        "pool": len(set(units) - excluded),
        "n_ai": len(big),
        "n_gold": len(sub),
        "seed_ai": int(cfg["seed_ai"]),
        "seed_gold": int(cfg["seed_gold"]),
        "files_sha256": {
            str(f_big.relative_to(ROOT)): sha(f_big),
            str(f_sub.relative_to(ROOT)): sha(f_sub),
        },
        "script": str(me),
        "script_sha256": sha(ROOT / me),
        "commit": git("rev-parse", "HEAD"),
    }
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
    for p in (f_big, f_sub, MANIFEST):
        p.chmod(0o444)
    print(json.dumps({k: manifest[k] for k in ("drawn_at", "pool", "n_ai", "n_gold")}, indent=1))


if __name__ == "__main__":
    main()
