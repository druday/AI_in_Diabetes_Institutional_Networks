# outputs_v2: the outputs of the revision

Every folder here was written by a committed script, and most carry a manifest with the SHA-256 of
their inputs and code. The outputs are kept exactly as written, so some describe a step in the
words of the day it ran (for example "final test", "cut" or "proposed"). This page says which
folders the paper uses, which are earlier stages, and how to read the older wording.

## Folders the paper uses

| Folder | What it holds | Used for |
| --- | --- | --- |
| `analysis_v2_1/institutions_validated/` | The institution-level run: every result file with its manifest (`MANIFEST.json`) | Results, Tables 1–4, Figs. 1–4 and most Supplementary Tables |
| `analysis_v2_1/units_std_v2/` | The standardized-unit run | Results at the unit level, Tables 2 and 4, Figs. 1 and 2, Supplementary Tables 2, 3, 7 and 9 |
| `analysis_v2_1/units_std_v2_close_merged/`, `units_std_v2_common_publications/`, `units_std_v2_null_check_2019/` | Sensitivity analyses and checks of the unit level | Table 4, Supplementary Tables 2, 7 and 9 |
| `analysis_v2_1/derived_v12/` | Units per publication, listed against standardized units, technical and clinical units on one publication | Results, Methods |
| `analysis_v2_1/s12_corresponding_author_openalex/` | Countries by the corresponding author (OpenAlex's flag) | Results (Geography), Methods |
| `l1_cohort/` | The cohort and its reconciliation | Supplementary Table 1, Supplementary Fig. 1 |
| `l2_units/` | Cleaning and splitting of affiliations into listed units, with its check | Methods |
| `l3_ror/`, `l3_local/`, `l3_openalex/` | Matching to ROR (with the two blind model readings of the pilot's matches, `l3_ror/pilot_ai_check/`), the local identifiers, the OpenAlex cross-check | Methods, Supplementary Table 10 |
| `v2_1/l5_full/` | The labeling of every listed unit under codebook version 2.1 | Methods (Domains) |
| `v2_1/l5_fresh/`, `v2_1/l5_final/` | Labeling reports of the model runs on the pool of the practice rounds and on the final validation set, which Supplementary Table 11 scores | Supplementary Table 11 (through `l7_fresh*/`, `l7_final/`) |
| `v2_1/l5_gold/`, `v2_1/refine_gold/`, `v2_1/l5_gold2/`, `v2_1/refine_gold2/` | The two check runs of version 2.1 on the reference set (244, then 249 of 254, after six clarifications); `gold2` is the frozen version | Supplementary Table 11 |
| `l7_gold/` | The reference set: draw, the two raters' labels, agreement, settlement and lock | Methods, Supplementary Table 11 |
| `l7_fresh/`, `l7_fresh2/` | The two practice rounds (see below), with the review of round 1's disagreements (`l7_fresh/final_test_review/`) | Supplementary Table 11 |
| `l7_final/` | The final validation | Methods, Supplementary Table 11 |
| `l6_audit/` | The blind audit of 200 adjudicated listed units | Methods |
| `l7a_anchor/` | The comparison with the 13 broader labels of the earlier analysis | Supplementary Table 11 |
| `l8_countries/`, `l9_funders/` | Country and funding labels with their checks | Methods, Supplementary Table 10 |
| `checks_v2_1/` | The checks of the institution, country and funding labels | Methods, Supplementary Table 10 |
| `unit_std/v2/` | The standardized units (rules version 2) and their hand check | Methods, Supplementary Table 8 |
| `l10_release/` | The frozen label tables' manifest and data dictionary | Data availability |
| `plan_deviations_v11/` | The log of deviations from the revision plan (see its README) | Methods, Data availability |
| `may_run/`, `may_run_by_institution_type/` | The failures of the submitted (May 2026) labeling run by period, country and institution type | Supplementary Table 12 note; response to the reviewers |

## Earlier stages, kept as the record of how the analysis was built

| Folder | What it is |
| --- | --- |
| `analysis_v2_1/audited/` | The domain-only stage after the human audit (27 Nov 2026); its domain outputs are repeated in `institutions_validated/`, whose run reads its manifest |
| `analysis_v2_1/s12_corresponding_author/` | The e-mail proxy for the corresponding author, which identified too few publications; the paper uses `s12_corresponding_author_openalex/` (plan deviations, row 10). `institutions_validated/a11_sensitivity/s12_corresponding_author/not_run.json` records that, when the run was made, this analysis had been cut; it was reinstated afterwards on OpenAlex's flag |
| `l5_smoke/`, `l5_pilot/` | A smoke test (6 listed units) and a pilot (500) under the draft codebook, version 2.0 |
| `l7_validation/` | The first test of codebook version 2.0 on the reference set (72 of 100 random listed units) and the review of its mismatches (`first_test_review/`), which led to version 2.1 |
| `l3_ror/pass2_pilot_*` | A second ROR pass, rejected at its pilot gate (`pass2_pilot_gate.json`) and not used. Its `reader_A` and `reader_B` files are two model readings, not the human raters |
| `t0_codebook_audit/`, `codebook_decision_examples/`, `plan_draft2_checks/`, `plan_draft3_checks/` | Audits and planning checks made before the codebook and the plan were settled (one file of the codebook audit, the failures of the submitted run by codebook coverage, is cited by Supplementary Table 12) |

## How to read the older wording

- **Practice rounds.** `l7_fresh/final_test/` was planned as the final test of codebook version 2.1
  (it reads "Gate: missed", 67 of 100) and `l7_fresh2/final_test/` as a re-test (93 of 100). Before
  the second was scored, both became the two practice rounds of the paper, and a new final
  validation set was drawn (`l7_final/`: 94 of 100 random listed units, κ 0.94). Plan deviations,
  rows 22–24, record this.
- **Human checks.** The checks were planned with rater A reading 50 items of each set. Only the 50
  institution items were read by rater A; the country and funding checks were made by the checking
  model alone (plan deviations, row 5). `checks_v2_1/score/report.md` and `l9_funders/report.md`
  still name the planned human 50.
- **The 95% target.** The protocol set a target of 95% correct institution assignments. The
  estimate was 85.1% (78.5–90.0), so the target was missed (plan deviations, row 26). As the
  protocol set for a miss (row 7), every route stays in the main network and the analysis with
  institutions with a ROR record only is reported beside it (Table 4); most errors were of level,
  and the sensitivity analyses that change the nodes address them.
- **Models used.** Each labeling report lists claude-haiku-5-5 beside Claude Sonnet 5.5 or Claude
  Opus 5.5: Claude Code makes a small auxiliary call to Haiku with each request. Every label and
  every verdict comes from the named model (Sonnet 5.5 for the labeling passes, Opus 5.5 for
  adjudication and the checks). The "mean cost per batch (USD)" in the labeling reports is Claude
  Code's own estimate of an API price; the runs used a subscription, not API billing.
- **`final_code`.** In `data/labels_v2/runs_v2_1/full/final_labels.parquet` and
  `l10_release/data_dictionary.md`, `final_code` is the labeling protocol's code before the audit.
  For the 35 listed units in `data/labels_v2/audit_v2_1/overrides.parquet`, the analysis uses
  rater A's code instead (as in `data/labels_v2/units_std/v2/std_units.parquet`, column `code`).
- **Manuscript numbers.** Table, figure and Supplementary item numbers inside these outputs are
  those of the manuscript version current when the step ran (the submitted manuscript or a draft).
  The paper's own numbers are in `manuscript_v13/`.
- **Step codes.** Folder and file names use the steps of the authors' revision plan: L1 cohort, L2
  cleaning and splitting, L3 institutions, L4 codebook, L5 labeling, L6 audit, L7 reference set and
  validation, L7a comparison with the 13 broader labels, L8 countries, L9 funding, L10 frozen
  tables; A1–A13 the analysis steps (A3 networks, A4 null model, A5 pairing of domains, A6
  interdisciplinarity, A7 partners and retention, A9 geography, A10 funding, A11 sensitivity
  analyses, A13 collaboration within and between institutions); s01–s12 the sensitivity analyses of
  Table 4 and Supplementary Table 7 (for example, s01 2019–2025, s03 parent organizations, s06
  institutions with a ROR record only, s07 raw affiliation text as nodes, s12 the corresponding
  author). The plan itself (`docs/revision/TASKS.md`, `REVISION_PLAN.md`), named in some
  manifests, is the authors' internal record and is not published.
- **Names.** A given name in manifests' decision notes is the first author's (rater A); "Prof.
  Jiang" is the senior author.
  Identifiers such as `wf_…` and "the session" refer to the authors' AI-agent runs.
