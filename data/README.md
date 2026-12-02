# Data

What the revision's data are, where each part is, and what was changed before publication.
Terms: `unit_id` is a listed unit (a unit as an affiliation lists it), `std_unit_id` a
standardized unit, `gold/` the reference set and `final/` the final validation set; plan step
codes (L1–L10) are decoded in [`outputs_v2/README.md`](../outputs_v2/README.md). The columns of
the label tables are listed with their types in
[`outputs_v2/l10_release/data_dictionary.md`](../outputs_v2/l10_release/data_dictionary.md), and
their SHA-256 values in [`outputs_v2/l10_release/manifest.json`](../outputs_v2/l10_release/manifest.json)
(the freeze record of plan step L10). License: CC BY 4.0 ([`LICENSE-DATA`](../LICENSE-DATA)),
except the ROR and OpenAlex archives: ROR's data (the API's responses,
`data/labels_v2/ror/archive_*.jsonl`) and OpenAlex's responses
(`data/labels_v2/openalex/archive.jsonl`) are CC0 1.0, as their publishers released them; the
authors' requests archived with them are also released under CC0 1.0. The tables derived from
them (the ROR match tables, and the tables parsed from OpenAlex, `outputs_v2/l3_openalex/` and
part `l3_openalex_parquet`) are CC BY 4.0.

## In this repository

| Path | What it holds |
| --- | --- |
| `data/labels_v2/cohort.parquet` | One row per PMID (17,006, including the records the inclusion rules exclude): year, source, series flags (16,952 in the publication series, 16,847 in the network series), counts of strings and units |
| `data/labels_v2/string_units.parquet`, `string_removals.parquet` | Each affiliation string with the units it was cleaned into, and every text the cleaning removed, with its rule. **E-mail addresses are masked** (below) |
| `data/labels_v2/units.parquet`, `unit_occurrences.parquet` | The 61,610 listed units, and each listed unit's occurrences by publication |
| `data/labels_v2/runs_v2_1/full/final_labels.parquet`, `manifest.json` | The domain label of every listed unit: both labeling passes with their confidence and notes, the adjudication and `final_code`, the labeling protocol's code before the audit; the run's manifest. The analysis applies the audit's 35 overrides (`audit_v2_1/overrides.parquet`) on top of `final_code`, as in `units_std/v2/std_units.parquet` (column `code`) |
| `data/labels_v2/audit_v2_1/` | The human audit of 200 adjudicated labels: the drawn IDs, the blank workbook given to rater A, rater A's answers as exported from the labeling page (`rater_A_page.csv`) and the 35 overrides |
| `data/labels_v2/ror/unit_institution_all.parquet`, `local_registry_v2_1.parquet` | The institution of every unit (ROR or local ID, route, parent) and the registry of the 5,787 local institutions |
| `data/labels_v2/countries_v2_1/unit_country_final.parquet` | The country of every unit, with its source and evidence |
| `data/labels_v2/funders_v2_1/publication_funding.parquet`, `grant_entries.parquet` | The funding category of every publication, and each PubMed grant entry |
| `data/labels_v2/gold/` | The reference set of 254 listed units: the draw, the blank labeling workbooks given to both raters (codebook, rules, instructions), both raters' answers as exported from the labeling page (`*_page.csv`, `page_export/`), the settlement and the lock. In the settlement, `settled_by` and `by` name the page account on which each settled code was saved; each code was agreed by the two raters together |
| `data/labels_v2/fresh/`, `fresh2/`, `final/` | Rater A's labels of the two practice rounds (`fresh/`, `fresh2/`; `fresh/fresh_1000_ids.txt` is the pool of 1,000 listed units from which both rounds were drawn) and of the final validation set (`final/`). The workbooks are the blank sheets given to the rater, whose instruction not to discuss items "with the other rater" is boilerplate in these one-rater rounds; the answers are in the page exports |
| `data/labels_v2/l1/` | The hand check of preprint duplicates (L1) |
| `data/labels_v2/checks_v2_1/` | The checks of institutions, countries and funders: the checking model's readings (Claude Opus 5.5, `reader/`, called "the AI reader" in the files), the verdicts, and rater A's verdicts on the 50 institution items: `human/blind_answers_2026-11-28/` before any model verdict was shown (the agreement the paper reports) and `human/revised_answers_2026-11-28/` and `rater_A_answers.csv` after review of the disagreements (the verdicts that stand), with rater A's notes verbatim. Human subsets of 50 country and 50 funding items were drawn but, by a recorded deviation, not rated (plan deviations, row 5). The readers' logs record a small auxiliary claude-haiku-5-5 call that Claude Code makes with each request, and the plan type of the subscription through which the models were run; every verdict comes from Claude Opus 5.5 |
| `data/labels_v2/units_std/v2/` | The standardized units: `std_units.parquet` (each listed unit with its standardized unit, name and site) and `std_unit_table.parquet` (each standardized unit with its institution, domain, display name and the names it merges), and rater A's answers to the hand check (`check_answers_A.csv`); the rules are `config/units_std_v2.yaml` with their lock file. Columns are described below |
| `data/raw_v2/fetch_manifest_block2_missing_69.json` | The manifest of the 69-PMID fetch (L1); the records themselves are not published |

Join keys: `pmid` (cohort, occurrences, funding), `unit_id` (units, occurrences, labels,
institutions, countries, audit), `string_id` (string tables, occurrences), `institution_id`
(ROR ID or local ID), `local_id` (local registry) and `std_unit_id` (standardized units). In
`gold/`, `fresh/`, `fresh2/`, `final/` and `audit_v2_1/`, `rater_keys.parquet` links each item of
the labeling page (`item`, `rater`) to its `unit_id`.

### Columns of the standardized-unit tables

`std_units.parquet`, one row per listed unit:

- `unit_id`, `institution_id`, `id_kind` (`ror`, `local` or `none`).
- `code`: the listed unit's domain as analyzed (`final_code` with the audit's overrides).
- `excluded`: why the listed unit is not a node at the unit level (`no_institution`,
  `unit_not_specified`, or empty); `is_node`: whether it is a node.
- `unit_name`: the unit name read from the affiliation (rule S2); `unit_name_position`,
  `unit_name_segments`, `moved_to_specific`, `parent_skipped`: how S2 chose it (the segment's
  position among the affiliation's segments, the number of segments the name covers, whether a more
  specific unit later in the text was taken, whether the name of a parent organization was skipped
  before the unit name); `site`: the named site
  (hospital or campus) of the unit, if any; `context`: the rest of the affiliation, shown in the
  hand check.
- `unit_key`: the normalized name (rule S3); `site_key`: the site, where it splits one key into
  several standardized units; `std_unit_id`, `std_name` (the key that merges listed units, rule
  S4), `display_name`, `std_domain` (the standardized unit's domain), `n_member_units`,
  `via_acronym` (merged through an acronym), `n_publications`.

`std_unit_table.parquet`, one row per standardized unit: `std_unit_id`, `institution_id`,
`id_kind`, `institution_name`, `country_code`, `display_name`, `std_name`, `unit_key`,
`site_key`, `site_split` (one key kept apart at two or more named sites), `site_name`,
`institution_itself` (no unit name was read, so the node is the institution's unnamed unit),
`std_domain`, `n_units`, `n_publications` (network series), `n_names` (distinct names merged),
`n_domains` and `member_domains` (the codes of its listed units), `via_acronym_units`.

## In the Zenodo data record (doi:10.5281/zenodo.24736183)

The large archives: one file per part, each holding its files at their repository paths (extract at the repository root). Every
part is listed below; checksums are also in `RELEASE_MANIFEST.json` (`zenodo_data_parts`).

| Part | Contents | License | Restores | SHA-256 |
| --- | --- | --- | --- | --- |
| `countries_text_only.tar.gz` | Country labels read from the affiliation text alone (before the registry fallback) | CC BY 4.0 | `data/labels_v2/countries_v2_1/unit_country_text_only.parquet` | `d9b52b54613005e17056c8cb6ae81cab713efaaae0e0e00c81898c3bf9718c84` |
| `graphml.tar.gz` | GraphML files of the networks of each period: 24 institution views (five periods and 2016–2025, all publications and by funding category) and 6 standardized-unit views, with MANIFEST.json | CC BY 4.0 | `manuscript_v13/network_explorer/graphml` | `bdb25fe59faf1d5887216e79d06a831a9dd4f4c601f427ad626cd0efdfe07af8` |
| `l3_openalex_parquet.tar.gz` | Parquet tables of the OpenAlex cross-check (fetch, parse, compare_final) | CC BY 4.0 | `outputs_v2/l3_openalex` | `a9ef3510be6c666fde81a90046efbb2eefa2c895e1f54b963a23e530d08f6e28` |
| `model_runs_v2_0_pilot.tar.gz` | Model run 'pilot' under labeling protocol v2.0: both labeling passes, the adjudication, inputs, outputs and manifest | CC BY 4.0 | `data/labels_v2/runs/pilot` | `243f78e4cff06ccc8cf612909dec8ec6caf7e0d5fc83ee27c7bb834bba7e9359` |
| `model_runs_v2_0_smoke.tar.gz` | Model run 'smoke' under labeling protocol v2.0: both labeling passes, the adjudication, inputs, outputs and manifest | CC BY 4.0 | `data/labels_v2/runs/smoke` | `b2e076f732ffe331953a062bcab2d420774f1a00cd18cee1dec54df503864583` |
| `model_runs_v2_1_final.tar.gz` | Model run 'final' under labeling protocol v2.1: both labeling passes, the adjudication, inputs, outputs and manifest | CC BY 4.0 | `data/labels_v2/runs_v2_1/final` | `18352d0dd4dc30ab1eedc6a1e21a5adc35a0e3668440a92d178f13da65dd1158` |
| `model_runs_v2_1_fresh.tar.gz` | Model run 'fresh' under labeling protocol v2.1: both labeling passes, the adjudication, inputs, outputs and manifest | CC BY 4.0 | `data/labels_v2/runs_v2_1/fresh` | `5fde5be7aaf174cf8040f00a08025ac61480246db7145446c22bcb073ec2160e` |
| `model_runs_v2_1_full.tar.gz` | Model run 'full' under labeling protocol v2.1: both labeling passes, the adjudication, inputs, outputs and manifest | CC BY 4.0 | `data/labels_v2/runs_v2_1/full` | `ebf063645463cf9e60f14098a7521882db3fd3dfc1f457fa8bd5716f4712c007` |
| `model_runs_v2_1_gold.tar.gz` | Model run 'gold' under labeling protocol v2.1: both labeling passes, the adjudication, inputs, outputs and manifest | CC BY 4.0 | `data/labels_v2/runs_v2_1/gold` | `6bc24b4724293a26983cffb07e4ad3127d043f05edd8ff9d0d7b7395e5892cc2` |
| `model_runs_v2_1_gold2.tar.gz` | Model run 'gold2' under labeling protocol v2.1: both labeling passes, the adjudication, inputs, outputs and manifest | CC BY 4.0 | `data/labels_v2/runs_v2_1/gold2` | `07ab0479c2450424349a5079f400ed9efd94c2cac34fc46296d82bbfd72887a7` |
| `openalex_archive.tar.gz` | The OpenAlex works responses read by the cross-check and by s12 (e-mail addresses masked; the API's usage notice removed from each response) | CC0 1.0 (third-party data released under CC0) | `data/labels_v2/openalex/archive.jsonl` | `27aa32191184ef044465c750a96fccf551018e68c3b4422924e31cf3bd4b5301` |
| `ror_archive.tar.gz` | Every ROR affiliation-matching request and response (pilot, pass-2 pilot and the full run) | CC0 1.0 (third-party data released under CC0) | `data/labels_v2/ror/archive_all.jsonl`, `data/labels_v2/ror/archive_pilot.jsonl`, `data/labels_v2/ror/archive_pass2_pilot.jsonl` | `efd23d4004048b6fc6dec80b47016d8e1bfa76e1342f887350ac6a128795b1cc` |
| `ror_matches_and_local_route.tar.gz` | ROR match tables (full run and pilots) and the local route's readings, settlements and merges (local_v2_1/) | CC BY 4.0 | `data/labels_v2/ror/matches_all.parquet`, `data/labels_v2/ror/matches_pilot.parquet`, `data/labels_v2/ror/matches_pass2_pilot.parquet`, `data/labels_v2/ror/pass2_details_pilot.parquet`, `data/labels_v2/ror/pilot_draw.parquet`, `data/labels_v2/ror/pilot_units.txt`, `data/labels_v2/ror/unmatched_after_pass2_pilot.txt`, `data/labels_v2/ror/local_v2_1` | `730bd52e68dd4720942ad6d18f591ba3d2ee9b20995473999a72a379a7bccd66` |

The model runs: `model_runs_v2_1_full` is the labeling of every listed unit that the paper uses;
`gold` and `gold2` are the two check runs of codebook version 2.1 on the reference set (`gold2`
is the frozen version); `fresh` is the run on the pool of the practice rounds; `final` is the run
on the final validation set; `v2_0_smoke` and `v2_0_pilot` are the smoke test and the pilot under
the draft codebook, version 2.0.

## Not published

- `data/raw/`, `data/raw_v2/` records and `data/processed/publications.parquet`: the PubMed
  records with abstracts, author names, ORCIDs and e-mail addresses. They are public in PubMed and
  can be retrieved with `scripts/fetch_pubmed.py` (the submitted retrieval) and
  `scripts/revision/l1_fetch_missing_pmids.py`. The final run needs `publications.parquet`, which
  it reads only for s07 and A13 (the rebuild of the submitted graphs for comparison): the run driver
  stops unless every input is present.
- `data/llm/`: the cache and inputs of the May 2026 classification run of the submitted analysis
  (its labels are in release v1.0.0 as `data/llm/results/affiliation_classifications.csv`).
- The superseded labeling run of codebook version 2.0 on every listed unit
  (`data/labels_v2/runs/full/`; its scores on the reference set are in
  `outputs_v2/l7_validation/first_test/`), and the revision records and superseded analysis
  stages (`outputs_v2/l7_gold/record_v*`, `outputs_v2/analysis_v2_1/interim/`, `preview_d8/`).
- The outputs of the submitted analysis (`outputs/`): public in release v1.0.0
  (doi:10.5281/zenodo.24089677); the seven files the final run reads are listed with their SHA-256
  in `RELEASE_MANIFEST.json`.

## What was changed before publication

- **Unit texts are as PubMed shows them.** `units.parquet` and `final_labels.parquet` keep the
  affiliation text as PubMed records it, including degrees or titles that some authors write into
  their affiliation; these are public bibliographic strings. The network explorer shows a
  redacted form of each unit text.
- **E-mail addresses are masked**, each replaced by `[e-mail address]` with one rule (the union of
  the cleaning rule, a standard address pattern and the obfuscated shapes such as
  `name{at}example.org`, `src/ai_diabetology/deidentify.py`), in every published file and every
  member of the data record (in JSON and JSONL files value by value, so that each still parses).
  The files where addresses were found are, among them, `string_units.parquet` (`raw_string`),
  `string_removals.parquet` (`removed_text`), the cleaning hand-check sheets
  (`outputs_v2/l2_units/`), the codebook audit (`outputs_v2/t0_codebook_audit/`), the plan checks
  (`outputs_v2/plan_draft2_checks/cut_rule_word_loss.csv`), the submitted 100-string workbook
  (`Reports/validation/`), and in the data record the OpenAlex archive
  (`data/labels_v2/openalex/archive.jsonl`) and the parsed OpenAlex affiliations
  (`outputs_v2/l3_openalex/parse/affiliations.parquet`, part `l3_openalex_parquet`). The full
  list, with both SHA-256 values of each file, is in `RELEASE_MANIFEST.json` (`files`) and in the
  data record's `parts.json` (`changed_members`). The same text is masked the same way
  everywhere, so tables keyed by exact strings still join.
- **Raters** are called rater A (the first author) and rater B (a trained student rater), and
  rater B is not named in this repository. The authors are named in the author lists and, as decision makers or
  (the first author, who is rater A) as rater and checker, in the protocol files, stage records,
  code and documentation.
  In the gold-standard page export, the settling account's claude.ai identifier is replaced by
  "rater A"; in rater A's answers to the institution checks
  (`data/labels_v2/checks_v2_1/human/rater_A_answers.csv` and
  `revised_answers_2026-11-28/answers/A-I21.json`, whose folder's `SHA256SUMS` is updated to
  match) a note that opened with the first author's given name opens with "rater A"; and the
  checks report (`outputs_v2/checks_v2_1/score/report.md`) names the human checker "rater A".
- **Office files**: the submitted 100-string workbook (`Reports/validation/`) and the Word file
  of the Supplementary Information have their author and last-modified-by properties emptied and
  the saved-from folder path removed; the other workbooks, written by openpyxl, carry no person's
  name (author "openpyxl") and no folder path.
- **Paths**: absolute paths of the project folder are replaced by `<project-root>` in the files
  no manifest hashes. One absolute home-folder path is kept, in
  `outputs_v2/analysis_v2_1/institutions_validated/MANIFEST.json` (`l3_gate.score`): other
  manifests hash this file, so it ships byte for byte (`RELEASE_MANIFEST.json`,
  `hashed_files_with_an_absolute_path`). The kept path contains the
  user-folder name of the machine the run was made on.

Every changed file is listed in `RELEASE_MANIFEST.json` with its source, both SHA-256 values and
the reason; masking changes the checksum, so `outputs_v2/l10_release/manifest.json` matches 10 of
the 12 tables here and the two string tables only on the private originals (`make verify` prints
which).
