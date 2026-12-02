> **Practice round 1 in the paper's terms.** This round was planned as the final test of codebook version 2.1; after it missed its criterion, it became the first of two practice rounds, and the paper's validation is the final validation set (`outputs_v2/l7_final/validation/`; plan deviations, rows 22–24).

# Final test: frozen version 2.1 on the fresh 100

Scored 2026-11-27T05:31:24+00:00. Human labels blind to every model label.

## Gate: missed

- Exact matches: 67/100 (67.0%, 95% CI 57.3–75.4); κ 0.65 (0.55–0.74). Threshold at least 90 of 100: missed.
- Cohen's κ 0.65 (95% CI 0.55–0.74), reported against 0.85, the first test's threshold: not met.
- Units with no human label (counted as misses): 0.

## Descriptive (not part of the gate)

- Pass 1 alone: 71/100 (71.0%, 95% CI 61.5–79.0); κ 0.69 (0.59–0.78).
- Pass 2 alone: 70/100 (70.0%, 95% CI 60.4–78.1); κ 0.68 (0.58–0.77).
- Model labels UNRESOLVED among the 100: 0.

By how the model's label was reached (n, correct):

- adjudicated: 10/24
- agreed: 57/76

By final confidence (n, correct):

- 0.0–0.6: 2/10
- 0.6–0.8: 7/13
- 0.8–0.9: 9/16
- 0.9–1.0: 49/61

Confused pairs (human → model, count):

- V08 → V23: 5
- V02 → V01: 3
- V08 → V18: 2
- V09 → V06: 2
- V18 → V08: 2
- V21 → V23: 2
- V01 → V02: 1
- V01 → V20: 1
- V02 → V03: 1
- V02 → V17: 1
- V08 → V10: 1
- V08 → V12: 1
- V10 → V09: 1
- V11 → V10: 1
- V12 → V08: 1
- V12 → V19: 1
- V18 → V22: 1
- V18 → V23: 1
- V19 → V02: 1
- V20 → V18: 1
- V21 → V14: 1
- V21 → V22: 1
- V22 → V18: 1

All 1000 fresh units: adjudicated 189, agreed 811; model UNRESOLVED 0.

Files: cases.csv, confusion.csv.
