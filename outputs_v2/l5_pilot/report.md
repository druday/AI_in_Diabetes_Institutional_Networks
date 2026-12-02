> Run under codebook version 2.0 (the draft), before version 2.1 was frozen; the paper's labels come from run `full` under version 2.1 (`outputs_v2/v2_1/l5_full/`). Claude Code makes a small auxiliary call to claude-haiku-5-5 with each request, so it is listed below; every label comes from Claude Sonnet 5.5 or Claude Opus 5.5.

# Labeling run `pilot`: report

Generated 2026-11-25T22:46:44+00:00 from data/labels_v2/runs/pilot.
Units: 500. Batch size: 200. Labeler: claude-sonnet-5-5 (effort medium). Adjudicator: claude-opus-5-5 (effort high).

## Batches and calls

| Stage | Batches | Done | Failed twice | Pending | Calls | Invalid outputs | Infra errors | Models used | Median s per batch | Mean cost per batch (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pass1 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 32 | 0.100 |
| pass2 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 31 | 0.087 |
| adjudication | 2 | 2 | 0 | 0 | 2 | 0 | 0 | claude-haiku-5-5, claude-opus-5-5 | 68 | 0.186 |

## Reproducibility between the two passes

Units labeled by both passes: 500 of 500.
Agreement: 469 (93.8%; 95% CI 91.3%-95.6%). Cohen's kappa 0.933 (bootstrap 95% CI 0.909-0.955).
Units where either pass gave confidence below the threshold: 76.

Agreement by code: `agreement_by_code.csv`; pass 1 by pass 2 table: `pass1_by_pass2.csv`.

## Final labels

| Status | Units |
| --- | --- |
| agreed | 423 |
| adjudicated | 76 |
| unresolved | 1 |

| Final code | Units |
| --- | --- |
| UNRESOLVED | 1 |
| V01 | 64 |
| V02 | 19 |
| V03 | 6 |
| V04 | 39 |
| V05 | 24 |
| V06 | 32 |
| V07 | 16 |
| V08 | 30 |
| V09 | 24 |
| V10 | 17 |
| V11 | 12 |
| V12 | 5 |
| V13 | 6 |
| V14 | 7 |
| V15 | 5 |
| V16 | 4 |
| V17 | 16 |
| V18 | 37 |
| V19 | 8 |
| V20 | 33 |
| V21 | 20 |
| V22 | 7 |
| V23 | 68 |

## Extrapolation to the full run

61,610 units, two passes: 618 batches of 200. At the median 32 s a batch and 4 at a time: about 1.4 hours of labeling. Notional cost reported by the CLI: about US$73 for labeling and US$35 for adjudication (15.4% of units). On a Claude subscription the cost is usage against its limits, not a charge.
