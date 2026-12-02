# Labeling run `full`: report

Generated 2026-11-27T11:48:52+00:00 from data/labels_v2/runs_v2_1/full.
Units: 61610. Batch size: 200. Labeler: claude-sonnet-5-5 (effort medium). Adjudicator: claude-opus-5-5 (effort high).

## Batches and calls

| Stage | Batches | Done | Failed twice | Pending | Calls | Invalid outputs | Infra errors | Models used | Median s per batch | Mean cost per batch (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pass1 | 309 | 309 | 0 | 0 | 313 | 4 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 55 | 0.158 |
| pass2 | 309 | 309 | 0 | 0 | 312 | 3 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 54 | 0.156 |
| adjudication | 235 | 235 | 0 | 0 | 237 | 2 | 0 | claude-haiku-5-5, claude-opus-5-5 | 111 | 0.305 |

## Reproducibility between the two passes

Units labeled by both passes: 61610 of 61610.
Agreement: 57244 (92.9%; 95% CI 92.7%-93.1%). Cohen's kappa 0.924 (bootstrap 95% CI 0.922-0.926).
Units where either pass gave confidence below the threshold: 11070.

Agreement by code: `agreement_by_code.csv`; pass 1 by pass 2 table: `pass1_by_pass2.csv`.

## Final labels

| Status | Units |
| --- | --- |
| agreed | 49861 |
| adjudicated | 11731 |
| unresolved | 18 |

| Final code | Units |
| --- | --- |
| UNRESOLVED | 18 |
| V01 | 7083 |
| V02 | 2991 |
| V03 | 996 |
| V04 | 4675 |
| V05 | 3006 |
| V06 | 4434 |
| V07 | 1005 |
| V08 | 6540 |
| V09 | 2367 |
| V10 | 2862 |
| V11 | 1605 |
| V12 | 499 |
| V13 | 1052 |
| V14 | 524 |
| V15 | 700 |
| V16 | 997 |
| V17 | 1426 |
| V18 | 4442 |
| V19 | 2234 |
| V20 | 2752 |
| V21 | 2309 |
| V22 | 1470 |
| V23 | 5623 |

## Extrapolation to the full run

61,610 units, two passes: 618 batches of 200. At the median 55 s a batch and 4 at a time: about 2.3 hours of labeling. Notional cost reported by the CLI: about US$97 for labeling and US$72 for adjudication (19.1% of units). On a Claude subscription the cost is usage against its limits, not a charge.
