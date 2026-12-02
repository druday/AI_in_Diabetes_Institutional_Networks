> Written by the v12 layer of the table builder (run through `build_si_tables_v13.py`); its rows are those of Table 4 of the paper (`table4_sensitivity.csv`), which was main Table 6 in manuscript version 11.

# Main-text Table 4: sources

Written by `scripts/revision/build_si_tables_v12.py`. Every value is computed as v11's main Table 6 computed it (`scripts/revision/build_si_tables_v11.py`, `main_table6`, which reads the v8 builder's `table6_sensitivity` and the unit-level runs) and is written without the plus sign of positive numbers. Two values were not cells of v11's Table 6: the change at the standardized-unit level on 2019–2025 only ("Standardized units, 2019–2025 only"), read from the unit-level run as the other unit-level rows are, and the row "Adjusted for units per publication only", which v11 gave in the legend. The Supplementary Table of settings and full results (`tables_si/`, name `sensitivity`) holds every row with its settings.

Facts for the legend, each read from the outputs:

- Equal-size samples: 1,000 samples of 2,000 publications per period.
- † rows: the change (panel a) or the difference (panel b) is measured from 2019, over the windows 2019, 2020–2021, 2022–2023, 2024 and 2025, in 1,000 equal-size samples of 720 publications per window; the odds ratio of the 2019–2025 row of panel b is fitted on 2019–2025.
- Panel b: every row after the first is fitted with the adjustment for units per publication only (the second row); the first row also adjusts for institutions per publication.
- Left out of the table: "With the four meeting-abstract collections added back" (no change in equal-size samples was computed; its largest component in 2025 is 86.8%, as in the main analysis, because the collections change only 2016–2019).

Each row's output:

| Panel | Row | Row of the full table | Output |
| --- | --- | --- | --- |
| a | Institutions, main analysis | Institutions, main analysis | outputs_v2/analysis_v2_1/institutions_validated: a3_network, a4_null (variant main); a6_size/trend.json |
| a | Institutions with a ROR record only (no local identifiers) | Institutions with a ROR record only (no local identifiers) | outputs_v2/analysis_v2_1/institutions_validated: variant s06_ror_only in a3_network, a4_null, a2_structure; a11_sensitivity/network_material_change.csv |
| a | Institutions merged into their parent organization | Institutions merged into their parent organization | outputs_v2/analysis_v2_1/institutions_validated: variant s03_parent in a3_network, a4_null, a2_structure; a11_sensitivity/network_material_change.csv |
| a | Institutions, without the five publications with 50 or more affiliations | Without the five publications with 50 or more affiliations | outputs_v2/analysis_v2_1/institutions_validated: variant s02 in a3_network, a4_null, a2_structure; a11_sensitivity/s02_large_records_excluded/ and summary.csv |
| a | Institutions, 2019–2025 only | 2019–2025 only | outputs_v2/analysis_v2_1/institutions_validated: family s01 in a3_network, a4_null, a2_structure; a11_sensitivity/s01_2019_2025/ and summary.csv |
| a | Standardized units, main analysis | Standardized units, main analysis | outputs_v2/analysis_v2_1/units_std_v2: level standardized_units, family period, in a3_network/network_by_window.csv (2025 lcc_share), a4_null/null_by_window.csv (lcc_share and transitivity against band_lo and band_hi) and a2_structure/subsample_differences.csv (lcc_share) |
| a | Standardized units, close pairs merged | Standardized units, close pairs merged | outputs_v2/analysis_v2_1/units_std_v2_close_merged: level standardized_units_close_merged, family period, in a3_network/network_by_window.csv (2025 lcc_share), a4_null/null_by_window.csv (lcc_share and transitivity against band_lo and band_hi) and a2_structure/subsample_differences.csv (lcc_share); close_merge/summary.json |
| a | Standardized units, 2019–2025 only | Standardized units, 2019–2025 only | outputs_v2/analysis_v2_1/units_std_v2: level standardized_units, family s01 (windows 2019 to 2025), in a3_network/network_by_window.csv (2025 lcc_share), a4_null/null_by_window.csv (lcc_share and transitivity against band_lo and band_hi) and a2_structure/subsample_differences.csv (lcc_share) |
| a | Institution × domain as nodes | Institution × domain as nodes | outputs_v2/analysis_v2_1/units_std_v2: level institution_domain, family period, in a3_network/network_by_window.csv (2025 lcc_share), a4_null/null_by_window.csv (lcc_share and transitivity against band_lo and band_hi) and a2_structure/subsample_differences.csv (lcc_share) |
| a | Raw affiliation text as nodes | Raw affiliation text as nodes | outputs_v2/analysis_v2_1/institutions_validated: variant s07_strings in a3_network; a3_network/submitted_network_by_period.csv; outputs_v2/analysis_v2_1/units_std_v2: level affiliation_text, family period, in a2_structure/subsample_differences.csv (lcc_share, 2016-2019 to 2025) |
| b | Main analysis (adjusted for units and institutions per publication) | Institutions, main analysis | outputs_v2/analysis_v2_1/institutions_validated: a3_network, a4_null (variant main); a6_size/trend.json |
| b | Adjusted for units per publication only | Adjusted for units per publication only | outputs_v2/analysis_v2_1/institutions_validated: a6_size_units_only/trend.json |
| b | 2019–2025 only | 2019–2025 only | outputs_v2/analysis_v2_1/institutions_validated: family s01 in a3_network, a4_null, a2_structure; a11_sensitivity/s01_2019_2025/ and summary.csv |
| b | Without the five publications with 50 or more affiliations | Without the five publications with 50 or more affiliations | outputs_v2/analysis_v2_1/institutions_validated: variant s02 in a3_network, a4_null, a2_structure; a11_sensitivity/s02_large_records_excluded/ and summary.csv |
| b | Without retracted publications | Without retracted publications | outputs_v2/analysis_v2_1/institutions_validated: a11_sensitivity/s11_retracted_excluded/ and summary.csv |
| b | Without listed units coded "unit not specified" | Without listed units coded "unit not specified" | outputs_v2/analysis_v2_1/institutions_validated: a11_sensitivity/s04_v23_and_unclassified_excluded/ and summary.csv |
| b | "Unit not specified" at healthcare institutions counted as general and internal medicine | "Unit not specified" at healthcare institutions counted as general and internal medicine | outputs_v2/analysis_v2_1/institutions_validated: a11_sensitivity/s05_healthcare_v23/ and summary_deferred.csv |
| b | 13 broader labels | 13 broader labels used in the earlier version of this analysis | outputs_v2/analysis_v2_1/institutions_validated: a11_sensitivity/s08_v1_crosswalk/ and summary_deferred.csv |
| b | Merged specialties | Merged specialties | outputs_v2/analysis_v2_1/institutions_validated: a11_sensitivity/s10_merged_specialties/ and summary.csv |
| b | Eight analysis groups | Eight analysis groups | outputs_v2/analysis_v2_1/institutions_validated: a11_sensitivity/s09_eight_groups/ and summary.csv |

<!-- source: outputs_v2/analysis_v2_1/institutions_validated/a11_sensitivity/summary.csv and summary_deferred.csv (odds ratio: exp of the log odds and its bounds); a11_sensitivity/network_material_change.csv; a4_null/null_by_window.csv; a3_network/network_by_window.csv; a2_structure/subsample_differences.csv and windows.csv; a6_size/trend.json; a6_size_units_only/trend.json; outputs_v2/analysis_v2_1/units_std_v2/a3_network/network_by_window.csv, a4_null/null_by_window.csv, a2_structure/subsample_differences.csv and windows.csv; outputs_v2/analysis_v2_1/units_std_v2_close_merged/a3_network/network_by_window.csv, a4_null/null_by_window.csv and a2_structure/subsample_differences.csv -->
