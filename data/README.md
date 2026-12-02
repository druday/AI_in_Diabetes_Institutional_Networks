# Data

What the revision's data are, where each part is, and what was changed before publication.
The columns of the label tables are described in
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
| `data/labels_v2/cohort.parquet` | One row per PMID (17,006): year, source, series flags (publication series, network series), counts of strings and units |
| `data/labels_v2/string_units.parquet`, `string_removals.parquet` | Each affiliation string with the units it was cleaned into, and every text the cleaning removed, with its rule. **E-mail addresses are masked** (below) |
| `data/labels_v2/units.parquet`, `unit_occurrences.parquet` | The 61,610 labeling units, and each unit's occurrences by publication |
| `data/labels_v2/runs_v2_1/full/final_labels.parquet`, `manifest.json` | The domain label of every unit: both labeling passes with their confidence and notes, the adjudication, the final code; the run's manifest |
| `data/labels_v2/audit_v2_1/` | The human audit of 200 adjudicated labels: the drawn IDs, rater A's answers and the 35 overrides |
| `data/labels_v2/ror/unit_institution_all.parquet`, `local_registry_v2_1.parquet` | The institution of every unit (ROR or local ID, route, parent) and the registry of the 5,787 local institutions |
| `data/labels_v2/countries_v2_1/unit_country_final.parquet` | The country of every unit, with its source and evidence |
| `data/labels_v2/funders_v2_1/publication_funding.parquet`, `grant_entries.parquet` | The funding category of every publication, and each PubMed grant entry |
| `data/labels_v2/gold/` | The 254-unit gold standard: the draw, both raters' answers (sheets and page exports), the settlement and the lock |
| `data/labels_v2/fresh/`, `fresh2/`, `final/` | Rater A's labels of the two practice rounds and of the final validation set |
| `data/labels_v2/l1/` | The hand check of preprint duplicates (L1) |
| `data/labels_v2/checks_v2_1/` | The checks of institutions, countries and funders: the human items, the Opus readings (`reader/`) and the verdicts |
| `data/labels_v2/units_std/v2/` | The standardized units: `std_units.parquet` (each listed unit with its standardized unit, name and site) and `std_unit_table.parquet` (each standardized unit with its institution, domain, display name and the names it merges), and rater A's answers to the hand check (`check_answers_A.csv`); the rules are `config/units_std_v2.yaml` with their lock file |
| `data/raw_v2/fetch_manifest_block2_missing_69.json` | The manifest of the 69-PMID fetch (L1); the records themselves are not published |

Join keys: `pmid` (cohort, occurrences, funding), `unit_id` (units, occurrences, labels,
institutions, countries, audit), `string_id` (string tables, occurrences), `institution_id`
(ROR ID or local ID) and `local_id` (local registry).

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

## Not published

- `data/raw/`, `data/raw_v2/` records and `data/processed/publications.parquet`: the PubMed
  records with abstracts, author names, ORCIDs and e-mail addresses. They are public in PubMed and
  can be retrieved with `scripts/fetch_pubmed.py` (the submitted retrieval) and
  `scripts/revision/l1_fetch_missing_pmids.py`. The final run needs `publications.parquet`, which
  it reads only for s07 (the rebuild of the submitted graphs for comparison): the run driver
  stops unless every input is present.
- `data/llm/`: the cache of the May 2026 classification run of the submitted analysis.
- The superseded labeling run of codebook version 2.0 on every listed unit
  (`data/labels_v2/runs/`; its scores on the reference set are in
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
  rater B is never named. The authors are named in the author lists and, as decision makers or
  (the first author, who is rater A) as rater and checker, in the protocol files, stage records,
  code and documentation.
  In the gold-standard page export, the settling account's claude.ai identifier is replaced by
  "rater A"; in rater A's answers to the institution checks
  (`data/labels_v2/checks_v2_1/human/rater_A_answers.csv` and
  `revised_answers_2026-11-28/answers/A-I21.json`, whose folder's `SHA256SUMS` is updated to
  match) a note that opened with the first author's given name opens with "rater A"; and the
  checks report (`outputs_v2/checks_v2_1/score/report.md`) names the human checker "rater A".
- **Office files** (Excel workbooks and the Word file of the Supplementary Information) have
  their author and last-modified-by properties emptied.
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
