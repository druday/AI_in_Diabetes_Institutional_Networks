"""Checks behind the numbers added to revision plan Draft 3.

Prof. Jiang noted (comment on plan L7, 23 November 2026) that about 10 reference cases per
domain give a wide recall interval. This script computes the Wilson score intervals quoted in
L7 for the sample sizes the gold standard can afford.

Usage:
    python scripts/revision/plan_draft3_checks.py
Output:
    outputs_v2/plan_draft3_checks/wilson_intervals.csv
"""

from __future__ import annotations

import csv
import math
from pathlib import Path

OUT = Path("outputs_v2/plan_draft3_checks")
Z = 1.959963984540054  # two-sided 95%


def wilson(k: int, n: int, z: float = Z) -> tuple[float, float]:
    """Wilson score interval for k successes in n trials."""
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cases = [(10, 10), (9, 10), (8, 10), (7, 10), (15, 15), (14, 15), (20, 20), (18, 20)]
    cases += [(90, 100), (95, 100)]
    rows = []
    for k, n in cases:
        lo, hi = wilson(k, n)
        rows.append(
            {
                "correct": k,
                "n": n,
                "estimate": round(k / n, 3),
                "wilson_low": round(lo, 3),
                "wilson_high": round(hi, 3),
            }
        )
    path = OUT / "wilson_intervals.csv"
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(
            f"{r['correct']:>3}/{r['n']:<3}  {r['estimate']:.2f}  "
            f"95% CI {r['wilson_low']:.2f}-{r['wilson_high']:.2f}"
        )
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
