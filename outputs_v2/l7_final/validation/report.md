# Final validation: frozen version 2.1 on the final set

Scored 2026-11-27T07:42:48+00:00. Human labels (rater A) blind to every model label.

Drawn like the gold set from every unit not yet used: 100 at random and 154 enriched by keyword-tally domain. The final test (67/100) and the re-test (93/100) are interim, as decided before the re-test was scored.

## Gate (the 100 random units): met

- Exact matches: 94/100 (94.0%, 95% CI 87.5–97.2); κ 0.94 (0.88–0.98). Threshold at least 90 of 100: met.
- Cohen's κ 0.94 (95% CI 0.88–0.98), reported against 0.85: met.
- Random units with no human label (counted as misses): 0.

## Descriptive (not part of the gate)

- Enriched units: 143/154 (92.9%, 95% CI 87.7–96.0); κ 0.92 (0.88–0.97).
- All units: 237/254 (93.3%, 95% CI 89.5–95.8); κ 0.93 (0.90–0.96).
- Pass 1 alone (random): 92/100 (92.0%, 95% CI 85.0–95.9); κ 0.91 (0.85–0.97).
- Pass 2 alone (random): 86/100 (86.0%, 95% CI 77.9–91.5); κ 0.85 (0.77–0.91).
- Model labels UNRESOLVED: 0.

By how the model's label was reached, all units (n, correct):

- adjudicated: 41/49
- agreed: 196/205

By final confidence, all units (n, correct):

- 0.0–0.6: 12/19
- 0.6–0.8: 38/42
- 0.8–0.9: 54/57
- 0.9–1.0: 133/136

Codes with recall below 0.70 over all units (descriptive; named in the Limitations):

- none

Confused pairs, random units (human → model, count):

- V03 → V18: 1
- V08 → V12: 1
- V13 → V08: 1
- V21 → V01: 1
- V22 → V18: 1
- V22 → V20: 1

Confused pairs, enriched units (human → model, count):

- V08 → V12: 2
- V19 → V21: 2
- V03 → V23: 1
- V07 → V02: 1
- V08 → V18: 1
- V08 → V23: 1
- V09 → V10: 1
- V18 → V17: 1
- V19 → V10: 1

Files: by_code.csv, cases.csv, confusion_enriched.csv, confusion_random.csv.
