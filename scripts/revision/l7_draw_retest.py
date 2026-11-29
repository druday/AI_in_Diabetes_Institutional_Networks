"""Second fresh sample, the re-test of frozen version 2.1 (Uday, 26 Nov 2026).

The final test (l7_fresh_score.py) missed its gate: 67 of the fresh 100. Uday (first author, the
decision maker) then decided to draw another 100 at random from the other 900 units of the fresh
1,000, label them by hand blind to every model label, and score them the same way, with the same
gate (config/evaluation_v2.yaml, validation_gate.retest). The 900 were labeled by frozen version
2.1 in run fresh, so nothing is labeled again.

The draw is made once, from the drawn fresh files (their sha256 is checked against the first
draw's manifest), without replacement, with the seed committed in the config before the draw. No
unit text and no label is read or printed.

Writes, read-only:
    data/labels_v2/fresh2/fresh2_100_ids.txt   the 100, in draw order
    outputs_v2/l7_fresh2/draw_manifest.json    seed, pool, hashes

Usage:
    python scripts/revision/l7_draw_retest.py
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
FRESH = ROOT / "data/labels_v2/fresh"
FIRST_MANIFEST = ROOT / "outputs_v2/l7_fresh/draw_manifest.json"
EVALUATION = ROOT / "config/evaluation_v2.yaml"
OUT = ROOT / "data/labels_v2/fresh2"
MANIFEST = ROOT / "outputs_v2/l7_fresh2/draw_manifest.json"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()


def block_sha(cfg: dict) -> str:
    """The hash of the re-test's settings, recorded at the draw and checked at scoring, so the
    gate and the seed cannot change between the two (a later note elsewhere in the file can)."""
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()


def retest_pool(ids_1000: list[str], ids_100: list[str]) -> list[str]:
    """The fresh units outside the fresh 100, sorted, so the draw does not depend on file order."""
    big, used = set(ids_1000), set(ids_100)
    if len(big) != len(ids_1000) or len(used) != len(ids_100) or not used <= big:
        sys.exit("The fresh files are not a set of units and a subset of it. Stopping.")
    return sorted(big - used)


def draw(pool: list[str], n: int, seed: int) -> list[str]:
    """n units at random without replacement from the pool."""
    if len(pool) < n:
        sys.exit(f"Cannot draw {n} from a pool of {len(pool)}. Stopping.")
    return pd.Series(pool).sample(n=n, random_state=seed, replace=False).tolist()


def main() -> None:
    if OUT.exists() or MANIFEST.exists():
        sys.exit("The second fresh sample has been drawn already. It is drawn once.")
    me = Path(__file__).resolve().relative_to(ROOT)
    if git("status", "--porcelain", "--", str(me), str(EVALUATION.relative_to(ROOT))):
        sys.exit("Commit this script and the evaluation config before drawing.")
    gate = yaml.safe_load(EVALUATION.read_text())["validation_gate"]
    cfg = gate.get("retest") or {}
    if cfg.get("status") != "decided" or cfg.get("sample") != "fresh2_100":
        sys.exit("The re-test's settings are not decided. Stopping.")
    first = json.loads(FIRST_MANIFEST.read_text())
    files = {}
    for name in ("fresh_1000_ids.txt", "fresh_100_ids.txt"):
        p = FRESH / name
        if sha(p) != first["files_sha256"][str(p.relative_to(ROOT))]:
            sys.exit(f"{name} differs from the first draw's file. Stopping.")
        files[name] = p.read_text().split()
    pool = retest_pool(files["fresh_1000_ids.txt"], files["fresh_100_ids.txt"])
    picked = draw(pool, int(cfg["n_gold"]), int(cfg["seed_gold"]))
    OUT.mkdir(parents=True)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    f = OUT / "fresh2_100_ids.txt"
    f.write_text("\n".join(picked) + "\n")
    manifest = {
        "drawn_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "decided_by": "Uday (first author), 26 Nov 2026, after the final test missed",
        "drawn_from": {
            str((FRESH / n).relative_to(ROOT)): first["files_sha256"][
                str((FRESH / n).relative_to(ROOT))
            ]
            for n in ("fresh_1000_ids.txt", "fresh_100_ids.txt")
        },
        "first_draw_manifest_sha256": sha(FIRST_MANIFEST),
        "pool": len(pool),
        "n_gold": len(picked),
        "seed_gold": int(cfg["seed_gold"]),
        "files_sha256": {str(f.relative_to(ROOT)): sha(f)},
        "script": str(me),
        "script_sha256": sha(ROOT / me),
        "evaluation_config_sha256": sha(EVALUATION),
        "retest_settings": cfg,
        "retest_sha256": block_sha(cfg),
        "commit": git("rev-parse", "HEAD"),
    }
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
    for p in (f, MANIFEST):
        p.chmod(0o444)
    print(json.dumps({k: manifest[k] for k in ("drawn_at", "pool", "n_gold")}, indent=1))


if __name__ == "__main__":
    main()
