# scripts

The scripts are kept exactly as committed (run manifests record their SHA-256). This page says
which produce the paper's results, which are provenance of the submitted analysis, and which are
earlier stages kept because later scripts import them.

## The submitted analysis (top level of `scripts/`; provenance, not used for the paper's results)

`run_pipeline.py`, `fetch_pubmed.py`, `generate_descriptive_table.py`, `generate_flow_prototypes.py`,
`generate_interactive_sankey.py`, `refresh_analysis_summary_tables.py` and the ten `llm_*.py`
scripts built the submitted results (release v1.0.0): raw affiliation strings as nodes and 13
labels from OpenAI gpt-5-mini. They write to `outputs/`, `outputs_llm/` and `data/llm/`, which are
not in this repository, and need the PubMed records. The revision uses only `fetch_pubmed.py`
(retrieval; see the notes below).

## The revised analysis (`scripts/revision/`)

| Step | Scripts |
| --- | --- |
| Cohort | `l1_build_cohort.py`, `l1_fetch_missing_pmids.py` |
| Listed units | `l2_build_units.py`, `l2_handcheck_sheets.py` |
| Institutions | `l3_ror.py`, `l3c_local.py`, `l3d_openalex.py` |
| Domains: codebook, reference set, practice rounds, validation, labeling, audit | `t0_codebook_audit.py`, `l7_draw_gold.py`, `l7_rater_page.py`, `l7_rater_agreement.py`, `l7_settlement.py`, `l7_lock_gold.py`, `l7_validate.py`, `l7_first_test_themes.py`, `l7_refine_score.py`, `l7_draw_fresh.py`, `l7_fresh_rater.py`, `l7_fresh_score.py`, `l7_draw_retest.py`, `l7_draw_final.py`, `l7_final_score.py`, `l5_label.py`, `l6_draw_audit.py`, `l6_audit_page.py`, `l6_audit_score.py`, `l7a_anchor.py` |
| Countries and funding | `l8_countries.py`, `l9_funders.py` |
| Checks of the labels | `checks_v2_1.py`, `checks_page.py` |
| Frozen tables | `l10_freeze.py` |
| Standardized units | `unit_std_build.py`, `unit_std_check.py`, `unit_std_check_breakdown.py`, `unit_std_page.py` |
| Analysis, institutions | `a_run_v2_1.py --stage institutions --label validated` |
| Analysis, standardized units | `a_run_units_std_v2.py`, `a_null_check_units_std_v2.py`, `a_levels_common_publications_units_std_v2.py` |
| Derived results | `units_per_publication_v12.py`, `listed_vs_standardized_units_v12.py`, `clinical_technical_cooccurrence_v12.py`, `s12_corresponding_author_openalex.py`, `may_run_failures.py`, `may_run_by_institution_type.py` |
| Figures, tables, explorer | `make_figures_v12.py`, `build_si_tables_v13.py`, `build_network_explorer.py`, `check_network_explorer.mjs`, `export_network_graphml.py` |

The labeling and checking pages (`pages/`, `checks_page/`, `l6_audit_page/`, `unit_std_page/`)
ran as claude.ai artifacts for the raters; opened as local files they show only a sign-in error.

## Earlier stages and scripts kept because others import them

| Scripts | Why they are here |
| --- | --- |
| `build_si_tables_v8.py`–`v12.py`, `make_figures_v7.py`, `v8.py`, `v11.py`, `manuscript_v7/tables/build_si_tables.py` | Imported, layer by layer, by `build_si_tables_v13.py` and `make_figures_v12.py`; run alone they write the folders of drafts not in this repository (`manuscript_v8/`–`v12/`). Their note texts name Supplementary Notes and Data of those drafts |
| `renumber_refs_v10.py`, `assemble_supplements.py`, `write_plan_deviations.py` | Tools of earlier drafts (reference renumbering, the supplement folder of version 7, the deviation log; see `outputs_v2/plan_deviations_v11/README.md`) |
| `l3b_ror_pass2.py` | The second ROR pass, rejected at its pilot gate and not used |
| `l3c_websearch.py` | An AI web search for unmatched institutions, dropped before any call |
| `l7_gold_record.py`, `l7_record_v2.py`, `l7_record_v3.py`, `l7_record_v5.py` | Builders of the authors' revision record, which is not published |
| `a5_permutation_preview.py`, `plan_draft2_checks.py`, `plan_draft3_checks.py`, `codebook_decision_examples.py` | Previews and planning checks made before the analysis |
| `s12_corresponding_author.py` | The e-mail proxy for the corresponding author, replaced by `s12_corresponding_author_openalex.py` |
| `a_run_v2_1.py` with `--stage interim` (the default) or `--stage audited` | The earlier stages of the domain-only analysis: `interim` is not published; `audited` (`outputs_v2/analysis_v2_1/audited/`) ships because the institutions stage reads its manifest |

`scripts/release/` holds the scripts that made this repository and the data record. They read
templates and the authors' private project and run only there; they are shown for transparency.

## Notes for rerunning

- **Labeling.** `l5_label.py` defaults to the superseded protocol version 2.0. The paper's labels
  come from run `full` under `--protocol config/protocol_v2_1.yaml`, placed before each command:
  `prepare --run full`, `run --run full --stage pass1`, `run --run full --stage pass2`,
  `adjudicate-prepare --run full`, `run --run full --stage adjudication`, `report --run full`.
- **Model calls.** The labeling, the local route and the checks call Claude Sonnet 5.5 and Claude
  Opus 5.5 through the `claude -p` command of Claude Code, signed in to a Claude subscription; the
  scripts refuse API-key billing by design. Claude Code also makes a small auxiliary call to Claude
  Haiku 5.5 with each request, which the run logs record; it gives no labels.
- **The ROR dump.** These scripts read the ROR data dump v2.16 (doi:10.5281/zenodo.24378467) at
  `data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip`: the local route and the OpenAlex
  cross-check (`l3c_local.py`, `l3d_openalex.py`), `checks_v2_1.py`, `unit_std_build.py`, both analysis drivers
  (`a_run_v2_1.py --stage institutions`, `a_run_units_std_v2.py`),
  `listed_vs_standardized_units_v12.py`, `may_run_by_institution_type.py`, `build_si_tables_v13.py`
  and `build_network_explorer.py`.
- **PubMed.** A new retrieval with `fetch_pubmed.py` returns today's PubMed, not the snapshot of
  16 May 2026, and its single search request stops at 9,999 records, which cut the 2022–2025 block
  (the 69 missing records were fetched by PMID with `l1_fetch_missing_pmids.py`). To rebuild the
  cohort exactly, fetch the PMIDs of `data/labels_v2/cohort.parquet`. `NCBI_EMAIL` is read from
  `.env` (see `.env.example`).
- **GraphML.** `export_network_graphml.py` resolves the paths in the explorer's build manifest,
  which name `manuscript_v11/network_explorer/` (the folder in which the explorer was built; the
  files are identical to those in `manuscript_v13/network_explorer/`). Link that folder name to
  `manuscript_v13/network_explorer` before running it; the GraphML files are also in the data
  record.
- **Default folders.** Some scripts default to the draft folders in which they were first run
  (for example `manuscript_v11/`); the Makefile passes the v13 folders.
- **Python.** Usage lines that name a Python installed under `/Library/Frameworks` mean any
  Python 3.12 with `requirements-dev.txt`.

Step codes, names and internal files mentioned in docstrings are explained in `config/README.md`
and `outputs_v2/README.md`.
