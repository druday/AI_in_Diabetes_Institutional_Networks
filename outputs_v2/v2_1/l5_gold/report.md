# Labeling run `gold`: report

Generated 2026-11-27T01:02:19+00:00 from data/labels_v2/runs_v2_1/gold.
Units: 254. Batch size: 200. Labeler: claude-sonnet-5-5 (effort medium). Adjudicator: claude-opus-5-5 (effort high).

## Batches and calls

| Stage | Batches | Done | Failed twice | Pending | Calls | Invalid outputs | Infra errors | Models used | Median s per batch | Mean cost per batch (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pass1 | 2 | 2 | 0 | 0 | 2 | 0 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 21 | 0.077 |
| pass2 | 2 | 2 | 0 | 0 | 2 | 0 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 39 | 0.134 |
| adjudication | 1 | 1 | 0 | 0 | 1 | 0 | 0 | claude-haiku-5-5, claude-opus-5-5 | 43 | 0.193 |

## Reproducibility between the two passes

Units labeled by both passes: 254 of 254.
Agreement: 240 (94.5%; 95% CI 91.0%-96.7%). Cohen's kappa 0.942 (bootstrap 95% CI 0.913-0.971).
Units where either pass gave confidence below the threshold: 29.

Agreement by code: `agreement_by_code.csv`; pass 1 by pass 2 table: `pass1_by_pass2.csv`.

## Final labels

| Status | Units |
| --- | --- |
| agreed | 220 |
| adjudicated | 34 |

| Final code | Units |
| --- | --- |
| V01 | 11 |
| V02 | 15 |
| V03 | 10 |
| V04 | 14 |
| V05 | 16 |
| V06 | 15 |
| V07 | 5 |
| V08 | 24 |
| V09 | 7 |
| V10 | 6 |
| V11 | 8 |
| V12 | 9 |
| V13 | 10 |
| V14 | 9 |
| V15 | 12 |
| V16 | 10 |
| V17 | 8 |
| V18 | 8 |
| V19 | 17 |
| V20 | 8 |
| V21 | 16 |
| V22 | 10 |
| V23 | 6 |

## Extrapolation to the full run

61,610 units, two passes: 618 batches of 200. At the median 26 s a batch and 4 at a time: about 1.1 hours of labeling. Notional cost reported by the CLI: about US$108 for labeling and US$32 for adjudication (13.4% of units). On a Claude subscription the cost is usage against its limits, not a charge.
