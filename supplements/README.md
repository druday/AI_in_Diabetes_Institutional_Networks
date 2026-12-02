# Supplement map

Every item of the Data availability statement of the paper (manuscript version 13), with where it is: a path in this repository (a file with its SHA-256, a folder with its number of files) or a part of the Zenodo data record (doi:10.5281/zenodo.24736183).

| Item | Where | SHA-256 or files |
| --- | --- | --- |
| Supplementary Information | [`supplements/01_Supplementary_Information.docx`](../supplements/01_Supplementary_Information.docx) | `4978772592f780397dd003b841a04e76500e11db50a9944c0dd0dd70fb99c524` |
| Supplementary Data 1: interactive network explorer | [`manuscript_v13/network_explorer/network_explorer.html`](../manuscript_v13/network_explorer/network_explorer.html) | `8206f7901b89f02a1292770838147a40e48b336b6f951d12751073d7bccec803` |
| Supplementary Data 2: domain codebook, version 2.1 | [`config/prompts/codebook_v2_1_prompt.md`](../config/prompts/codebook_v2_1_prompt.md) | `1bbefdcf46d3b27a46d3c1db56c78ecc9bbf84a1915e591f237552295c40db52` |
| PubMed identifiers of the cohort | [`data/labels_v2/cohort.parquet`](../data/labels_v2/cohort.parquet) | `7c7714b02fd05f365934d11501dc519730932164eda8b5eeb19116d76a791941` |
| Label tables with a data dictionary | [`data/labels_v2/units.parquet`](../data/labels_v2/units.parquet) | `b475f32d669ab1454fa3b9af8b8a63d7d4054003a38dc47f9f8fbbcb63ee15cf` |
|  | [`data/labels_v2/runs_v2_1/full/final_labels.parquet`](../data/labels_v2/runs_v2_1/full/final_labels.parquet) | `e983d7f99c48257cae5a0382e0084055ab37c43eacdf7b8193866bd849c1912c` |
|  | [`data/labels_v2/ror/unit_institution_all.parquet`](../data/labels_v2/ror/unit_institution_all.parquet) | `421d451ea6c837376d99f40256997d12d2a5b45a36473b91f122f1cbc9b6380c` |
|  | [`data/labels_v2/countries_v2_1/unit_country_final.parquet`](../data/labels_v2/countries_v2_1/unit_country_final.parquet) | `e835b6f880f987363dd4f7b71b1f3930bbc8a46ab08f30bb8938944b0f38f3a5` |
|  | [`data/labels_v2/funders_v2_1/publication_funding.parquet`](../data/labels_v2/funders_v2_1/publication_funding.parquet) | `448e274361c3afa71223d13c80a2fdb0a9bb414a715f9290652ab70df95e350d` |
|  | [`outputs_v2/l10_release/data_dictionary.md`](../outputs_v2/l10_release/data_dictionary.md) | `f2ac78c61e2147d43c858ae82507c2b59a42d11732848a060dee208b198be66c` |
| Domain codebook and the prompts | [`config/prompts/`](../config/prompts/) | 14 files |
| Crosswalk to the 13 broader labels | [`config/crosswalk_v2_to_v1.yaml`](../config/crosswalk_v2_to_v1.yaml) | `7450cf844e45df36be97e1dff1ee9ee07deadd0137441ef3ece67d24f80ef17d` |
| Reference and validation labels | [`data/labels_v2/gold/`](../data/labels_v2/gold/) | 585 files |
|  | [`data/labels_v2/fresh/`](../data/labels_v2/fresh/) | 5 files |
|  | [`data/labels_v2/fresh2/`](../data/labels_v2/fresh2/) | 4 files |
|  | [`data/labels_v2/final/`](../data/labels_v2/final/) | 5 files |
|  | [`data/labels_v2/audit_v2_1/`](../data/labels_v2/audit_v2_1/) | 5 files |
| Registry requests and responses | data record: `ror_archive.tar.gz` | see the data record's SHA256SUMS |
|  | data record: `openalex_archive.tar.gz` | see the data record's SHA256SUMS |
| Protocol files with the log of deviations from the plan | [`config/`](../config/) | 30 files |
|  | [`outputs_v2/plan_deviations_v11/`](../outputs_v2/plan_deviations_v11/) | 2 files |
| The model batches as returned (all but the superseded run of codebook version 2.0 on every listed unit, whose scores on the reference set are in outputs_v2/l7_validation/first_test/) | data record: `model_runs_v2_0_pilot.tar.gz`, `model_runs_v2_0_smoke.tar.gz`, `model_runs_v2_1_final.tar.gz`, `model_runs_v2_1_fresh.tar.gz`, `model_runs_v2_1_full.tar.gz`, `model_runs_v2_1_gold.tar.gz`, `model_runs_v2_1_gold2.tar.gz` | see the data record's SHA256SUMS |
| Standardization rules | [`config/units_std_v2.yaml`](../config/units_std_v2.yaml) | `ca149522fd62024fe51df68eb7357b9c1b70e84d443cd3dfbd3a10716362ebcf` |
|  | [`config/units_std_v2.lock.json`](../config/units_std_v2.lock.json) | `cbf8c40640f6afce5ed5758fea058ccddd2e788e1e86c58521f2dd4ca1ec25d8` |
| Standardized-unit tables | [`data/labels_v2/units_std/v2/`](../data/labels_v2/units_std/v2/) | 3 files |
| Analysis outputs, institutions | [`outputs_v2/analysis_v2_1/institutions_validated/`](../outputs_v2/analysis_v2_1/institutions_validated/) | 167 files |
| Analysis outputs, standardized units | [`outputs_v2/analysis_v2_1/units_std_v2/`](../outputs_v2/analysis_v2_1/units_std_v2/) | 20 files |
|  | [`outputs_v2/analysis_v2_1/units_std_v2_close_merged/`](../outputs_v2/analysis_v2_1/units_std_v2_close_merged/) | 25 files |
|  | [`outputs_v2/analysis_v2_1/units_std_v2_common_publications/`](../outputs_v2/analysis_v2_1/units_std_v2_common_publications/) | 3 files |
|  | [`outputs_v2/analysis_v2_1/units_std_v2_null_check_2019/`](../outputs_v2/analysis_v2_1/units_std_v2_null_check_2019/) | 3 files |
|  | [`outputs_v2/analysis_v2_1/derived_v12/`](../outputs_v2/analysis_v2_1/derived_v12/) | 7 files |
| Networks of each period (GraphML) | data record: `graphml.tar.gz` | see the data record's SHA256SUMS |
| Source data of the figures and tables | [`manuscript_v13/figures/`](../manuscript_v13/figures/) | 45 files |
|  | [`manuscript_v13/tables_main/`](../manuscript_v13/tables_main/) | 6 files |
|  | [`manuscript_v13/tables_si/`](../manuscript_v13/tables_si/) | 15 files |
