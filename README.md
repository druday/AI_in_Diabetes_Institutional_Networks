# AI in Diabetes: Institutional Networks

Code, data and supplementary materials of the revised paper

> **Temporal Institutional Network Analysis of the Global Evolution of Artificial Intelligence Research in Diabetes**
> Uday Pratap Singh, Anoop Misra, Kamlesh Khunti, Philip R. Orlander, Neel Shah, Arriel Benis, Xiaoqian Jiang.
> Status: in revision at *npj Digital Medicine*. Article DOI: pending.

Release **v2.0.0**. Data record: [doi:10.5281/zenodo.24736183](https://doi.org/10.5281/zenodo.24736183) (the large archives; see [Data](#data)).

The study analyzes 16,952 PubMed-indexed AI-related diabetes publications (1988–2025) and maps collaboration in 2016–2025 at two levels: institutions, and the departments, divisions, centers and laboratories within them, with different spellings of one unit counted as one (standardized units). Each affiliation was cleaned and split into listed units (61,610), each listed unit was matched to an institution (a Research Organization Registry record, ROR v2.16, or a local identifier) and given one of 22 disciplinary domains under a frozen codebook (two independent model passes, adjudication, a human audit and a human-labeled validation set) and a country; each publication was given a funding category. The networks of five count-balanced periods were compared with randomized networks. Two drivers, one per level, write the main result files from the frozen label tables, further scripts write the derived results, the corresponding-author analysis and the unit-level checks, and every table and figure is drawn from the files in `outputs_v2/`, apart from the unpublished inputs that `RELEASE_MANIFEST.json` lists.

The repository also keeps, as provenance, the code of the submitted analysis (OpenAI gpt-5-mini, 13 labels, raw affiliation strings as nodes) and the earlier stages of the revision. Each folder's README says which files the paper uses: [`config/`](config/README.md), [`src/`](src/README.md), [`scripts/`](scripts/README.md), [`outputs_v2/`](outputs_v2/README.md), [`manuscript_v13/`](manuscript_v13/README.md).

This repository supersedes, for the revision, the repository of the submitted analysis (see [Relation to the earlier repository](#relation-to-the-earlier-repository)).

## Supplements

| Item | Where |
| --- | --- |
| Supplementary Information (Word) | [`supplements/01_Supplementary_Information.docx`](supplements/01_Supplementary_Information.docx) |
| Supplementary Data 1: interactive network explorer (institution and standardized-unit views of every period) | [`manuscript_v13/network_explorer/network_explorer.html`](manuscript_v13/network_explorer/network_explorer.html) |
| Supplementary Data 2: domain codebook, version 2.1, as given to the models (22 domains and "unit not specified", definitions and decision rules; the analysis groups A–H of Table 1 are in `config/analysis_v2_1.yaml`) | [`config/prompts/codebook_v2_1_prompt.md`](config/prompts/codebook_v2_1_prompt.md) |
| Source data of the figures and tables | [`manuscript_v13/figures/`](manuscript_v13/figures/), [`manuscript_v13/tables_main/`](manuscript_v13/tables_main/), [`manuscript_v13/tables_si/`](manuscript_v13/tables_si/) |

[`supplements/README.md`](supplements/README.md) maps every item of the paper's Data availability statement to its files here or in the data record. The network explorer opens in any current browser; it loads two chart libraries (graphology and sigma.js) from public CDNs and its fonts from Google Fonts, so it needs an internet connection (see [`NOTICE`](NOTICE)).

## What is here

The repository keeps the project's own relative paths, because the protocol locks and the run manifests cite files by these paths.

| Folder | Contents |
| --- | --- |
| `src/ai_diabetology/` | The revision modules (cohort, units, institutions, OpenAlex, labeling, countries, funding, networks, domain pairing, unit standardization, the explorer, de-identification) and, as provenance, the submitted pipeline's modules; [`src/README.md`](src/README.md) sorts them |
| `src/ai_diabetology_llm/`, `sidecars/` | The OpenAI classifier of the submitted analysis (May 2026; provenance, not used by the revision, not re-run) |
| `scripts/` | The scripts of the submitted analysis (provenance; not used for the revised results, except `fetch_pubmed.py` for retrieval); [`scripts/README.md`](scripts/README.md) |
| `scripts/revision/` | The scripts of the revision, each with its inputs and outputs in its docstring; earlier builders are kept because later ones import them, and a few scripts are of routes not used (listed in [`scripts/README.md`](scripts/README.md)) |
| `scripts/release/` | How this repository and the data record were made (they run only in the authors' private project and are shown for transparency), and `verify_release.py` |
| `config/` | The protocols as committed (labeling, institutions, unit standardization, checks, analysis) with their lock files, the crosswalk and every system prompt, including superseded versions; [`config/README.md`](config/README.md) |
| `tests/` | Unit tests (`pytest`); tests that need files not in this repository are skipped |
| `data/labels_v2/` | The frozen label tables, the standardized-unit tables, the human labels and the check readings; see [`data/README.md`](data/README.md) |
| `outputs_v2/` | The outputs of the revision and its earlier stages; [`outputs_v2/README.md`](outputs_v2/README.md) says which the paper uses and how to read the step codes (L1–L10, A1–A13, s01–s12) |
| `manuscript_v13/` | Generated materials of the paper: figures with source data, main and supplementary tables, the network explorer; [`manuscript_v13/README.md`](manuscript_v13/README.md) |
| `manuscript_v7/` | One file, the first Supplementary Table builder, which the later builders import |
| `supplements/` | The Supplementary Information and the supplement map |
| `docs/revision/`, `Reports/` | Historical records (the codebook drafts and their changes, the audit behind codebook version 2, the analysis build specification), each with a status note; the two files of the submitted analysis that the locked protocols read |

## Reproduce

Environment: Python 3.12 (the runs used 3.12.3) with the pinned packages, and Node.js 18 or later for the explorer check.

```
python -m pip install -r requirements-dev.txt
make test        # unit tests
make verify      # every file against SHA256SUMS and the run manifests
make figures     # Figs. 1-4, Supplementary Figs. 1-7 and Tables 1-3 from the two analysis runs
node scripts/revision/check_network_explorer.mjs manuscript_v13/network_explorer/network_explorer.html
```

`make figures` rewrites `manuscript_v13/figures/` and `tables_main/`; the rebuilt figures and tables are identical to the shipped ones, but the two manifests are rewritten with `manuscript_v13/` paths (the shipped ones name the folder of the previous draft), so restore them (`git checkout -- manuscript_v13` in a clone) before `make verify`. Table 4 and the Supplementary Tables were built by `scripts/revision/build_si_tables_v13.py` (layered on the v12 builder; manifest `manuscript_v13/tables_si/build_manifest.json`), which also read the revision record and the authors' record of the Supplementary Notes removed from the paper; these are not in this release, and `RELEASE_MANIFEST.json` lists them under `inputs`. `make explorer` also needs the ROR data dump v2.16 (doi:10.5281/zenodo.24378467), placed at `data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip`, and the PubMed records in `data/raw/` (`scripts/fetch_pubmed.py`), which the build reads to keep personal names out of the displayed unit names.

The run order, from retrieval to the paper. Steps marked **online** query a public service, **paid** call a language model (Claude Sonnet 5.5 and Claude Opus 5.5, through the `claude -p` command of Claude Code signed in to a Claude subscription; the scripts refuse API-key billing), **human** were done by the raters, and **restricted** need files that are not published (PubMed records with abstracts, author names and e-mail addresses, the May 2026 classification cache, the unmasked string tables). Each script's docstring gives its inputs, outputs and options.

| Step | What | Script | Marks |
| --- | --- | --- | --- |
| Cohort | Cohort reconciled by PMID, with the 69 PMIDs the second search block missed | `scripts/revision/l1_fetch_missing_pmids.py`, `l1_build_cohort.py` | online, restricted |
| Listed units | Affiliations cleaned and split into listed units; hand checks | `l2_build_units.py`, `l2_handcheck_sheets.py` | restricted, human |
| Institutions | ROR matching, the local route, the OpenAlex cross-check | `l3_ror.py`, `l3c_local.py`, `l3d_openalex.py` | online, paid, restricted: `l3c_local.py` and `l3d_openalex.py` need the ROR dump, and `l3d_openalex.py` reads `outputs_v2/analysis_v2_1/interim/a1_a2_counts/periods.csv`, which is not published (the same file, byte for byte, is `outputs_v2/analysis_v2_1/audited/a1_a2_counts/periods.csv`) |
| Domains | Codebook 2.1, reference set, practice rounds, final validation, labeling of every listed unit, audit | `l7_*.py`, `l5_label.py --protocol config/protocol_v2_1.yaml` (its default is the superseded version 2.0; see `scripts/README.md`), `l6_*.py` | human, paid |
| Countries, funding, checks | Country and funding labels, and their checks | `l8_countries.py`, `l9_funders.py`, `checks_v2_1.py` | restricted, paid, human; the checks need the ROR dump |
| Freeze | The frozen label tables | `l10_freeze.py` | |
| Standardized units | The rules, the build and the hand check | `unit_std_build.py`, `unit_std_check.py`, `unit_std_check_breakdown.py` | human; needs the ROR dump |
| Analysis, institutions | Every result file at the institution level, with the sensitivity analyses | `a_run_v2_1.py --stage institutions --label validated` | restricted (the driver stops unless every input is present); needs the ROR dump |
| Analysis, units | Every result file at the standardized-unit level, with close pairs merged | `a_run_units_std_v2.py` (needs the ROR dump), `a_levels_common_publications_units_std_v2.py`, `a_null_check_units_std_v2.py` | |
| Derived results | Units per publication, listed vs standardized units, clinical and technical units on one publication | `units_per_publication_v12.py`, `listed_vs_standardized_units_v12.py` (needs the ROR dump), `clinical_technical_cooccurrence_v12.py` | |
| Corresponding author | Country by the corresponding author (OpenAlex) | `s12_corresponding_author_openalex.py` | restricted |
| Failures of the submitted run | The May 2026 labeling failures by period, country and institution type | `may_run_failures.py`, `may_run_by_institution_type.py` | restricted (the May 2026 labels as parquet, the classification cache and inputs, and the submitted cohort; the second also needs the unmasked string table and the ROR dump) |
| Figures, tables | Figures and main tables; Supplementary Tables and Table 4 | `make figures`; `build_si_tables_v13.py` (reads the SI's source text and records not published, and the ROR dump) | |
| Explorer | Network explorer and GraphML | `make explorer`, `export_network_graphml.py` (see `scripts/README.md`) | restricted: `make explorer` needs the ROR dump and the PubMed records |

## What `make verify` checks

`scripts/release/verify_release.py` checks every file in `SHA256SUMS`, the output files of the institution-level run against its `MANIFEST.json`, and the inputs of that run and of the label freeze that ship unchanged. It prints, from `RELEASE_MANIFEST.json`, the inputs that ship changed (de-identified copies, with both checksums) and those that are absent (with where each can be checked). The commit hashes the manifests record are commits of the authors' private working repository, not of this repository's history.

## Data

- **In this repository**: the frozen label tables, the standardized-unit tables, the human labels, the outputs of the revision that the paper uses and its generated materials. E-mail addresses are replaced by `[e-mail address]` wherever they were found, and rater B, a trained student rater, is not named in this repository; the authors are named in the author lists and, as decision makers or (the first author, who is rater A) as rater and checker, in the protocol files, stage records, code and documentation. `RELEASE_MANIFEST.json` lists every file that differs from its source, with both checksums and the reason. See [`data/README.md`](data/README.md).
- **Zenodo data record** ([doi:10.5281/zenodo.24736183](https://doi.org/10.5281/zenodo.24736183)): the large archives, one part each with its SHA-256: every ROR request and response, the ROR match tables and the local route, the OpenAlex responses and tables, the labeling runs of codebook version 2.1 and the smoke test and pilot of version 2.0 (each batch's input and output; the superseded run of version 2.0 on every listed unit is not archived, and its scores on the reference set are in `outputs_v2/l7_validation/first_test/`), the GraphML files of the networks, and the country labels read from the text alone. Extract a part at the repository root to restore its files at their paths; an archive saved as `zenodo_data/<part>` is checked against its SHA-256 by `make verify`. The ROR data dump v2.16 is not repeated there; it is published by ROR (doi:10.5281/zenodo.24378467).
- **Not published**: the PubMed records with abstracts, author names and e-mail addresses (`data/raw/`, `data/processed/`). They can be retrieved from PubMed by the PMIDs of `data/labels_v2/cohort.parquet`; a new search with `scripts/fetch_pubmed.py` returns today's PubMed and stops at 9,999 records per request (see `scripts/README.md`).

## Relation to the earlier repository

The submitted analysis is in release v1.0.0 of [AI_in_Diabetes_Trends_1988_2025](https://github.com/druday/AI_in_Diabetes_Trends_1988_2025) (doi:[10.5281/zenodo.24089677](https://doi.org/10.5281/zenodo.24089677)). It built its networks on raw affiliation text, with 13 domain labels; the revision replaced every label under one frozen protocol and re-ran the whole analysis on the new labels, so no result here combines the two. The code that built the submitted results is included here unchanged as provenance (the files listed under `extend-exclude` in `pyproject.toml`, and the code of the submitted scripts and sidecar); its outputs and data are cited, not copied, except the two files in `Reports/` that the revision's protocols read. The only bridge between the two label sets is the crosswalk to the 13 labels (`config/crosswalk_v2_to_v1.yaml`).

## Licenses

- Code: MIT ([`LICENSE`](LICENSE)).
- Data, outputs and supplementary materials: CC BY 4.0 ([`LICENSE-DATA`](LICENSE-DATA)), except the ROR and OpenAlex archives of the data record: ROR's and OpenAlex's responses are CC0 1.0, as their publishers released them, and the authors' requests archived with them are also released under CC0 1.0. The tables derived from them are CC BY 4.0.
- Third-party credits and terms: [`NOTICE`](NOTICE).

## Citation

Please cite the paper, this release and the data record; [`CITATION.cff`](CITATION.cff) has the metadata. Until the article is published:

> Singh UP, Misra A, Khunti K, Orlander PR, Shah N, Benis A, Jiang X. Temporal Institutional Network Analysis of the Global Evolution of Artificial Intelligence Research in Diabetes: code and data, release v2.0.0. 2026. https://github.com/druday/AI_in_Diabetes_Institutional_Networks; data record doi:10.5281/zenodo.24736183.
