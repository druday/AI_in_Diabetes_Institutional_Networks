> Columns are listed with their types; `data/README.md` describes each table, and defines the columns of the standardized-unit tables. The SHA-256 values below of the two string tables are those of the unmasked originals; the copies here have e-mail addresses masked (`RELEASE_MANIFEST.json`). `final_code` in `final_labels.parquet` is the labeling protocol's code before the audit: for the 35 listed units in `data/labels_v2/audit_v2_1/overrides.parquet`, the analysis uses rater A's code (as in `data/labels_v2/units_std/v2/std_units.parquet`, column `code`). Step codes (L1–L10) are decoded in `outputs_v2/README.md`.

# Data dictionary of the revision's label tables

## data/labels_v2/cohort.parquet

The cohort table (L1): one row per PMID, with series flags.

Rows: 17,006. SHA-256: `7c7714b02fd05f365934d11501dc519730932164eda8b5eeb19116d76a791941`.

| Column | Type | Non-null |
|---|---|---|
| pmid | int64 | 17,006 |
| year | int64 | 17,006 |
| year_source | object | 17,006 |
| source | object | 17,006 |
| cohort_origin | object | 17,006 |
| unit_table_member | bool | 17,006 |
| is_erratum | bool | 17,006 |
| is_retraction_notice | bool | 17,006 |
| is_preprint | bool | 17,006 |
| preprint_duplicate | bool | 17,006 |
| doi_duplicate_of | object | 17,006 |
| is_meeting_abstract | bool | 17,006 |
| is_retracted | bool | 17,006 |
| in_publication_series | bool | 17,006 |
| in_network_series | bool | 17,006 |
| n_raw_strings | int64 | 17,006 |
| n_units | int64 | 17,006 |

## data/labels_v2/units.parquet

Labeling units (L2): one row per cleaned affiliation unit.

Rows: 61,610. SHA-256: `b475f32d669ab1454fa3b9af8b8a63d7d4054003a38dc47f9f8fbbcb63ee15cf`.

| Column | Type | Non-null |
|---|---|---|
| unit_id | object | 61,610 |
| unit_text | object | 61,610 |
| unit_key | object | 61,610 |
| n_strings | int64 | 61,610 |
| n_pubs | int64 | 61,610 |
| first_year | int64 | 61,610 |
| last_year | int64 | 61,610 |
| n_pubs_2016_2025 | int64 | 61,610 |
| ror_ids_in_text | object | 61,610 |

## data/labels_v2/unit_occurrences.parquet

Unit occurrences (L2): unit by publication.

Rows: 77,915. SHA-256: `4cb2e26ad43e3110d867b88cff14c4815e8cffb9013efe6b03ac84b4afb24caa`.

| Column | Type | Non-null |
|---|---|---|
| pmid | object | 77,915 |
| publication_year | int64 | 77,915 |
| string_id | object | 77,915 |
| source | object | 77,915 |
| unit_id | object | 77,915 |

## data/labels_v2/string_units.parquet

Raw affiliation string to unit (L2).

Rows: 72,087. SHA-256: `709b0ee76f0612a67a605ef2ef14c975fd3115eb38b16e7fa18161f8c247bf1b`.

| Column | Type | Non-null |
|---|---|---|
| string_id | object | 72,087 |
| raw_string | object | 72,087 |
| part_index | int64 | 72,087 |
| n_parts | int64 | 72,087 |
| split_applied | bool | 72,087 |
| unit_id | object | 72,068 |
| unit_text | object | 72,068 |
| rules | object | 72,087 |
| ror_ids_in_string | object | 72,087 |

## data/labels_v2/string_removals.parquet

What the L2 cleaning removed from each string.

Rows: 18,386. SHA-256: `29eb3132cef8d899d3df1cac24ed850d78bbfa9bbb6ff6699a3db7c9d85a3d4b`.

| Column | Type | Non-null |
|---|---|---|
| string_id | object | 18,386 |
| rule | object | 18,386 |
| removed_text | object | 18,386 |

## data/labels_v2/runs_v2_1/full/final_labels.parquet

Domain labels under protocol v2.1 (L5): both passes, adjudication, the final code.

Rows: 61,610. SHA-256: `e983d7f99c48257cae5a0382e0084055ab37c43eacdf7b8193866bd849c1912c`.

| Column | Type | Non-null |
|---|---|---|
| unit_id | object | 61,610 |
| unit_text | object | 61,610 |
| code_1 | object | 61,610 |
| confidence_1 | float64 | 61,610 |
| note_1 | object | 61,610 |
| batch_id_1 | object | 61,610 |
| code_2 | object | 61,610 |
| confidence_2 | float64 | 61,610 |
| note_2 | object | 61,610 |
| batch_id_2 | object | 61,610 |
| code_adj | object | 11,749 |
| confidence_adj | float64 | 11,749 |
| unresolved_adj | object | 11,749 |
| note_adj | object | 11,749 |
| status | object | 61,610 |
| final_code | object | 61,610 |

## data/labels_v2/audit_v2_1/overrides.parquet

The first author's audit (L6): adjudicated labels replaced by his code.

Rows: 35. SHA-256: `1eddce7754049242ea70c52b564a74885b1931e8689b42b1e75347aecc830fcf`.

| Column | Type | Non-null |
|---|---|---|
| unit_id | object | 35 |
| code | object | 35 |
| adjudicated_code | object | 35 |
| route | object | 35 |
| rater_unresolved | bool | 35 |
| source | object | 35 |

## data/labels_v2/ror/unit_institution_all.parquet

Institutions (L3): one row per unit, ROR or local ID, with route and flags.

Rows: 61,610. SHA-256: `421d451ea6c837376d99f40256997d12d2a5b45a36473b91f122f1cbc9b6380c`.

| Column | Type | Non-null |
|---|---|---|
| unit_id | object | 61,610 |
| institution_id | object | 60,771 |
| id_kind | object | 61,610 |
| institution_name | object | 61,610 |
| country_code | object | 61,610 |
| city | object | 61,610 |
| route | object | 61,610 |
| top_parent_id | object | 60,771 |
| flags | object | 61,610 |

## data/labels_v2/ror/local_registry_v2_1.parquet

The local institution registry (L3).

Rows: 5,787. SHA-256: `e12dfaa425549e75417d33a4ca8f11e869d77c9e8f6d924dfdf4ea82daa97446`.

| Column | Type | Non-null |
|---|---|---|
| local_id | object | 5,787 |
| institution_name | object | 5,787 |
| country_code | object | 5,787 |
| city | object | 5,787 |
| institution_type | object | 5,787 |
| parent_name | object | 5,787 |
| parent_ror_id | object | 5,787 |
| website | object | 5,787 |
| evidence_urls | object | 5,787 |
| n_units | int64 | 5,787 |
| n_pubs | int64 | 5,787 |
| merged_from | object | 5,787 |
| local_key | object | 5,787 |
| generic | bool | 5,787 |
| merged_keys | object | 5,787 |
| flags | object | 5,787 |

## data/labels_v2/countries_v2_1/unit_country_final.parquet

Country of each unit (L8, final).

Rows: 61,610. SHA-256: `e835b6f880f987363dd4f7b71b1f3930bbc8a46ab08f30bb8938944b0f38f3a5`.

| Column | Type | Non-null |
|---|---|---|
| unit_id | object | 61,610 |
| country_code | object | 61,449 |
| status | object | 61,610 |
| source | object | 61,610 |
| evidence | object | 61,610 |
| registry_country | object | 60,751 |
| conflict | boolean | 61,610 |
| text_country | object | 61,168 |
| text_status | object | 61,610 |
| text_level | object | 61,168 |
| text_rule | object | 61,184 |
| text_readings | object | 61,184 |
| countries_named | object | 60,769 |
| multi_site | bool | 61,610 |
| sites | object | 56,700 |

## data/labels_v2/funders_v2_1/publication_funding.parquet

Funding category of each publication (L9).

Rows: 17,006. SHA-256: `448e274361c3afa71223d13c80a2fdb0a9bb414a715f9290652ab70df95e350d`.

| Column | Type | Non-null |
|---|---|---|
| pmid | int64 | 17,006 |
| year | int64 | 17,006 |
| in_publication_series | bool | 17,006 |
| in_network_series | bool | 17,006 |
| category | object | 17,006 |
| category_detail | object | 17,006 |
| mixed | bool | 17,006 |
| mixed_entries | bool | 17,006 |
| n_grants | int64 | 17,006 |
| n_grant_entries | int64 | 17,006 |
| n_grant_lines | int64 | 17,006 |
| agencies | object | 17,006 |
| us_federal_agencies | object | 17,006 |
| grant_countries | object | 17,006 |
| has_us_nonfederal | bool | 17,006 |
| nih_number_only | bool | 17,006 |

## data/labels_v2/funders_v2_1/grant_entries.parquet

Grant entries as read (L9).

Rows: 12,132. SHA-256: `463358f49379e748aecd956ca41ce0c469e743414e002154e58f3efca5e81e66`.

| Column | Type | Non-null |
|---|---|---|
| pmid | int64 | 12,132 |
| entry | int64 | 12,132 |
| award | int64 | 12,132 |
| text | object | 12,132 |
| n_lines | int64 | 12,132 |
| n_copies | int64 | 12,132 |
| grant_id | object | 12,132 |
| acronym | object | 12,132 |
| agency | object | 12,132 |
| country | object | 12,132 |
| country_class | object | 12,132 |
| complete | bool | 12,132 |
| is_placeholder | bool | 12,132 |
| is_no_funding_statement | bool | 12,132 |
| counted | bool | 12,132 |
| us_federal | bool | 12,132 |
| federal_primary | object | 12,132 |
| federal_matches | object | 12,132 |
| rejected_matches | object | 12,132 |
| us_nonfederal | object | 12,132 |
| us_marker | bool | 12,132 |
| nih_number_format | bool | 12,132 |
| award_keys | object | 12,132 |
| decision | object | 12,132 |

