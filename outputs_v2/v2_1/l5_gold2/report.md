# Labeling run `gold2`: report

Generated 2026-11-27T01:19:04+00:00 from data/labels_v2/runs_v2_1/gold2.
Units: 254. Batch size: 200. Labeler: claude-sonnet-5-5 (effort medium). Adjudicator: claude-opus-5-5 (effort high).

## Batches and calls

| Stage | Batches | Done | Failed twice | Pending | Calls | Invalid outputs | Infra errors | Models used | Median s per batch | Mean cost per batch (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pass1 | 2 | 2 | 0 | 0 | 2 | 0 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 21 | 0.087 |
| pass2 | 2 | 2 | 0 | 0 | 2 | 0 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 26 | 0.086 |
| adjudication | 1 | 1 | 0 | 0 | 1 | 0 | 0 | claude-haiku-5-5, claude-opus-5-5 | 39 | 0.160 |

## Reproducibility between the two passes

Units labeled by both passes: 254 of 254.
Agreement: 242 (95.3%; 95% CI 91.9%-97.3%). Cohen's kappa 0.950 (bootstrap 95% CI 0.925-0.975).
Units where either pass gave confidence below the threshold: 22.

Agreement by code: `agreement_by_code.csv`; pass 1 by pass 2 table: `pass1_by_pass2.csv`.

## Final labels

| Status | Units |
| --- | --- |
| agreed | 229 |
| adjudicated | 25 |

| Final code | Units |
| --- | --- |
| V01 | 12 |
| V02 | 15 |
| V03 | 9 |
| V04 | 13 |
| V05 | 15 |
| V06 | 15 |
| V07 | 4 |
| V08 | 24 |
| V09 | 8 |
| V10 | 6 |
| V11 | 8 |
| V12 | 9 |
| V13 | 10 |
| V14 | 9 |
| V15 | 12 |
| V16 | 10 |
| V17 | 8 |
| V18 | 8 |
| V19 | 18 |
| V20 | 8 |
| V21 | 16 |
| V22 | 10 |
| V23 | 7 |

## Extrapolation to the full run

61,610 units, two passes: 618 batches of 200. At the median 26 s a batch and 4 at a time: about 1.1 hours of labeling. Notional cost reported by the CLI: about US$105 for labeling and US$19 for adjudication (9.8% of units). On a Claude subscription the cost is usage against its limits, not a charge.
