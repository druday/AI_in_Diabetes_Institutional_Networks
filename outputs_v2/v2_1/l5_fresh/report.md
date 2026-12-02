# Labeling run `fresh`: report

Generated 2026-11-27T01:25:15+00:00 from data/labels_v2/runs_v2_1/fresh.
Units: 1000. Batch size: 200. Labeler: claude-sonnet-5-5 (effort medium). Adjudicator: claude-opus-5-5 (effort high).

## Batches and calls

| Stage | Batches | Done | Failed twice | Pending | Calls | Invalid outputs | Infra errors | Models used | Median s per batch | Mean cost per batch (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pass1 | 5 | 5 | 0 | 0 | 5 | 0 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 30 | 0.125 |
| pass2 | 5 | 5 | 0 | 0 | 5 | 0 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 54 | 0.154 |
| adjudication | 4 | 4 | 0 | 0 | 4 | 0 | 0 | claude-haiku-5-5, claude-opus-5-5 | 110 | 0.317 |

## Reproducibility between the two passes

Units labeled by both passes: 1000 of 1000.
Agreement: 929 (92.9%; 95% CI 91.1%-94.3%). Cohen's kappa 0.924 (bootstrap 95% CI 0.907-0.939).
Units where either pass gave confidence below the threshold: 181.

Agreement by code: `agreement_by_code.csv`; pass 1 by pass 2 table: `pass1_by_pass2.csv`.

## Final labels

| Status | Units |
| --- | --- |
| agreed | 811 |
| adjudicated | 189 |

| Final code | Units |
| --- | --- |
| V01 | 106 |
| V02 | 49 |
| V03 | 24 |
| V04 | 77 |
| V05 | 42 |
| V06 | 79 |
| V07 | 12 |
| V08 | 108 |
| V09 | 40 |
| V10 | 53 |
| V11 | 31 |
| V12 | 5 |
| V13 | 25 |
| V14 | 8 |
| V15 | 6 |
| V16 | 13 |
| V17 | 29 |
| V18 | 76 |
| V19 | 32 |
| V20 | 35 |
| V21 | 33 |
| V22 | 22 |
| V23 | 95 |

## Extrapolation to the full run

61,610 units, two passes: 618 batches of 200. At the median 31 s a batch and 4 at a time: about 1.3 hours of labeling. Notional cost reported by the CLI: about US$86 for labeling and US$74 for adjudication (18.9% of units). On a Claude subscription the cost is usage against its limits, not a charge.
