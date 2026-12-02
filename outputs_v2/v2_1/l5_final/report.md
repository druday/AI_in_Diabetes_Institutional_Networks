# Labeling run `final`: report

Generated 2026-11-27T06:57:27+00:00 from data/labels_v2/runs_v2_1/final.
Units: 254. Batch size: 200. Labeler: claude-sonnet-5-5 (effort medium). Adjudicator: claude-opus-5-5 (effort high).

## Batches and calls

| Stage | Batches | Done | Failed twice | Pending | Calls | Invalid outputs | Infra errors | Models used | Median s per batch | Mean cost per batch (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pass1 | 2 | 2 | 0 | 0 | 2 | 0 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 32 | 0.132 |
| pass2 | 2 | 2 | 0 | 0 | 2 | 0 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 51 | 0.133 |
| adjudication | 1 | 1 | 0 | 0 | 1 | 0 | 0 | claude-haiku-5-5, claude-opus-5-5 | 121 | 0.379 |

## Reproducibility between the two passes

Units labeled by both passes: 254 of 254.
Agreement: 237 (93.3%; 95% CI 89.5%-95.8%). Cohen's kappa 0.930 (bootstrap 95% CI 0.896-0.963).
Units where either pass gave confidence below the threshold: 48.

Agreement by code: `agreement_by_code.csv`; pass 1 by pass 2 table: `pass1_by_pass2.csv`.

## Final labels

| Status | Units |
| --- | --- |
| agreed | 205 |
| adjudicated | 49 |

| Final code | Units |
| --- | --- |
| V01 | 13 |
| V02 | 17 |
| V03 | 9 |
| V04 | 9 |
| V05 | 12 |
| V06 | 9 |
| V07 | 7 |
| V08 | 16 |
| V09 | 14 |
| V10 | 11 |
| V11 | 12 |
| V12 | 11 |
| V13 | 11 |
| V14 | 9 |
| V15 | 7 |
| V16 | 10 |
| V17 | 10 |
| V18 | 9 |
| V19 | 13 |
| V20 | 11 |
| V21 | 13 |
| V22 | 7 |
| V23 | 14 |

## Extrapolation to the full run

61,610 units, two passes: 618 batches of 200. At the median 37 s a batch and 4 at a time: about 1.6 hours of labeling. Notional cost reported by the CLI: about US$128 for labeling and US$90 for adjudication (19.3% of units). On a Claude subscription the cost is usage against its limits, not a charge.
