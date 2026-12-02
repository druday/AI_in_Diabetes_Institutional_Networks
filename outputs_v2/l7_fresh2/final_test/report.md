> **Practice round 2 in the paper's terms** (planned as a re-test). The paper's validation is the final validation set (`outputs_v2/l7_final/validation/`; plan deviations, rows 22–24).

# Re-test: frozen version 2.1 on a second fresh 100

Scored 2026-11-27T06:39:27+00:00. Human labels blind to every model label of these units.

Drawn from the 900 fresh units outside the fresh 100 after the final test missed (67/100). Rater A had seen the final test's 33 misses and the rules behind them, and no unit of this sample, before rating.

## Gate: met

- Exact matches: 93/100 (93.0%, 95% CI 86.3–96.6); κ 0.92 (0.87–0.98). Threshold at least 90 of 100: met.
- Cohen's κ 0.92 (95% CI 0.87–0.98), reported against 0.85, the first test's threshold: met.
- Units with no human label (counted as misses): 0.

## Descriptive (not part of the gate)

- Pass 1 alone: 87/100 (87.0%, 95% CI 79.0–92.2); κ 0.86 (0.78–0.92).
- Pass 2 alone: 86/100 (86.0%, 95% CI 77.9–91.5); κ 0.85 (0.77–0.91).
- Model labels UNRESOLVED among the 100: 0.

By how the model's label was reached (n, correct):

- adjudicated: 16/22
- agreed: 77/78

By final confidence (n, correct):

- 0.0–0.6: 7/12
- 0.6–0.8: 12/13
- 0.8–0.9: 19/19
- 0.9–1.0: 55/56

Confused pairs (human → model, count):

- V08 → V23: 2
- V08 → V18: 1
- V18 → V23: 1
- V19 → V18: 1
- V20 → V16: 1
- V21 → V23: 1

All 1000 fresh units: adjudicated 189, agreed 811; model UNRESOLVED 0.

Files: cases.csv, confusion.csv.
