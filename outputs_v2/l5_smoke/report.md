> Run under codebook version 2.0 (the draft), before version 2.1 was frozen; the paper's labels come from run `full` under version 2.1 (`outputs_v2/v2_1/l5_full/`). Claude Code makes a small auxiliary call to claude-haiku-5-5 with each request, so it is listed below; every label comes from Claude Sonnet 5.5 or Claude Opus 5.5.

# Labeling run `smoke`: report

Generated 2026-11-25T22:36:23+00:00 from data/labels_v2/runs/smoke.
Units: 6. Batch size: 200. Labeler: claude-sonnet-5-5 (effort medium). Adjudicator: claude-opus-5-5 (effort high).

## Batches and calls

| Stage | Batches | Done | Failed twice | Pending | Calls | Invalid outputs | Infra errors | Models used | Median s per batch | Mean cost per batch (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pass1 | 1 | 1 | 0 | 0 | 1 | 0 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 3 | 0.024 |
| pass2 | 1 | 1 | 0 | 0 | 1 | 0 | 0 | claude-haiku-5-5, claude-sonnet-5-5 | 5 | 0.013 |
| adjudication | 1 | 1 | 0 | 0 | 1 | 0 | 0 | claude-haiku-5-5, claude-opus-5-5 | 12 | 0.070 |

## Reproducibility between the two passes

Units labeled by both passes: 6 of 6.
Agreement: 6 (100.0%; 95% CI 61.0%-100.0%). Cohen's kappa 1.000 (bootstrap 95% CI 1.000-1.000).
Units where either pass gave confidence below the threshold: 1.

Agreement by code: `agreement_by_code.csv`; pass 1 by pass 2 table: `pass1_by_pass2.csv`.

## Final labels

| Status | Units |
| --- | --- |
| agreed | 5 |
| adjudicated | 1 |

| Final code | Units |
| --- | --- |
| V04 | 1 |
| V09 | 1 |
| V19 | 1 |
| V21 | 2 |
| V23 | 1 |

## Extrapolation to the full run

61,562 units, two passes: 616 batches of 200. At the median 4 s a batch and 4 at a time: about 0.2 hours of labeling. Notional cost reported by the CLI: about US$376 for labeling and US$14 for adjudication (16.7% of units). On a Claude subscription the cost is usage against its limits, not a charge.
