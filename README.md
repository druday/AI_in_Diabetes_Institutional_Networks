# AI in Diabetes: Institutional Networks

Code, data and supplementary materials of the revised paper

> **Temporal Institutional Network Analysis of the Global Evolution of Artificial Intelligence Research in Diabetes**
> Uday Pratap Singh, Anoop Misra, Kamlesh Khunti, Philip R. Orlander, Neel Shah, Arriel Benis, Xiaoqian Jiang.
> Status: in revision at *npj Digital Medicine*. Article DOI: pending.

Release **v2.0.0**. Data record: [doi:10.5281/zenodo.24736183](https://doi.org/10.5281/zenodo.24736183) (the large archives; see [Data](#data)).

The study analyzes 16,952 PubMed-indexed AI-related diabetes publications (1988–2025) and maps collaboration in 2016–2025 at two levels: institutions, and the departments, divisions, centers and laboratories within them, with different spellings of one unit counted as one (standardized units). Each affiliation was cleaned and split into listed units (61,610), each listed unit was matched to an institution (a Research Organization Registry record, ROR v2.16, or a local identifier) and given one of 22 disciplinary domains under a frozen codebook (two independent model passes, adjudication, a human audit and a human-labeled validation set), a country and a funding category. The networks of five count-balanced periods were compared with randomized networks. Two drivers, one per level, write every result file from the frozen label tables, and every table and figure is drawn only from those files.

This repository supersedes, for the revision, the repository of the submitted analysis (see [Relation to the earlier repository](#relation-to-the-earlier-repository)).

## Supplements

| Item | Where |
| --- | --- |
| Supplementary Information (Word) | [`supplements/01_Supplementary_Information.docx`](supplements/01_Supplementary_Information.docx) |
| Supplementary Data 1: interactive network explorer (institution and standardized-unit views of every period) | [`manuscript_v13/network_explorer/network_explorer.html`](manuscript_v13/network_explorer/network_explorer.html) |
| Supplementary Data 2: domain codebook, version 2.1 (22 domains, definitions and decision rules) | [`config/prompts/codebook_v2_1_prompt.md`](config/prompts/codebook_v2_1_prompt.md) |
| Source data of the figures and tables | [`manuscript_v13/figures/`](manuscript_v13/figures/), [`manuscript_v13/tables_main/`](manuscript_v13/tables_main/), [`manuscript_v13/tables_si/`](manuscript_v13/tables_si/) |

[`supplements/README.md`](supplements/README.md) maps every item of the paper's Data availability statement to its files here or in the data record. The network explorer opens in any current browser; it loads two chart libraries (graphology and sigma.js) from public CDNs and its fonts from Google Fonts, so it needs an internet connection (see [`NOTICE`](NOTICE)).

## What is here

The repository keeps the project's own relative paths, because the protocol locks and the run manifests cite files by these paths.

| Folder | Contents |
| --- | --- |
| `src/ai_diabetology/` | The revision modules (cohort, units, institutions, OpenAlex, labeling, countries, funding, networks, domain pairing, unit standardization, the explorer, de-identification) and the submitted pipeline's modules |
| `src/ai_diabetology_llm/`, `sidecars/` | The May 2026 classification sidecar of the submitted analysis (provenance; not re-run) |
| `scripts/` | The submitted retrieval and pipeline |
| `scripts/revision/` | One script per step of the revision, each with its inputs and outputs in its docstring |
| `scripts/release/` | How this repository and the data record were made from the project, and `verify_release.py` |
| `config/` | The protocols as committed (labeling, institutions, unit standardization, checks, analysis) with their lock files, the crosswalk and every system prompt |
| `tests/` | Unit tests (`pytest`); tests that need files not in this repository are skipped |
| `data/labels_v2/` | The frozen label tables, the standardized-unit tables, the human labels and the check readings; see [`data/README.md`](data/README.md) |
| `outputs_v2/` | The outputs of the revision: cohort, units, institutions, labeling, validation and audit, countries, funders, checks, the hand check of the standardized units, and the analysis runs at both levels with their sensitivity analyses |
| `manuscript_v13/` | Generated materials of the paper: figures with source data, main and supplementary tables, the network explorer |
| `supplements/` | The Supplementary Information and the supplement map |
| `docs/revision/`, `Reports/` | The codebook drafts and the analysis specification; the two submission files the locked protocols read |

## Reproduce

Environment: Python 3.12 (the runs used 3.12.3) with the pinned packages, and Node.js 18 or later for the explorer check.

```
python -m pip install -r requirements-dev.txt
make test        # unit tests
make verify      # every file against SHA256SUMS and the run manifests
make figures     # Figs. 1-4, Supplementary Figs. 1-7 and Tables 1-3 from the two analysis runs
node scripts/revision/check_network_explorer.mjs manuscript_v13/network_explorer/network_explorer.html
```

`make figures` rewrites `manuscript_v13/figures/` and `tables_main/`; rebuilt PDFs differ from the shipped ones only in their creation date, so run `git checkout -- manuscript_v13` before `make verify`. Table 4 and the Supplementary Tables were built by `scripts/revision/build_si_tables_v13.py` (layered on the v12 builder; manifest `manuscript_v13/tables_si/build_manifest.json`), which also read the revision record and the authors' record of the Supplementary Notes removed from the paper; these are not in this release, and `RELEASE_MANIFEST.json` lists them under `inputs`. `make explorer` also needs the ROR data dump v2.16 (doi:10.5281/zenodo.24378467), placed at `data/labels_v2/ror/dump/`, and the PubMed records in `data/raw/` (`scripts/fetch_pubmed.py`), which give the author names of the explorer's publication lists.

The run order, from retrieval to the paper. Steps marked **online** query a public service, **paid** call a language model (Claude Sonnet 5.5 and Claude Opus 5.5, run in Claude Code), **human** were done by the raters, and **restricted** need files that are not published (PubMed records with abstracts, author names and e-mail addresses, the May 2026 classification cache, the unmasked string tables). Each script's docstring gives its inputs, outputs and options.

| Step | What | Script | Marks |
| --- | --- | --- | --- |
| Cohort | Cohort reconciled by PMID, with the 69 PMIDs the second search block missed | `scripts/revision/l1_fetch_missing_pmids.py`, `l1_build_cohort.py` | online, restricted |
| Listed units | Affiliations cleaned and split into listed units; hand checks | `l2_build_units.py`, `l2_handcheck_sheets.py` | restricted, human |
| Institutions | ROR matching, the local route, the OpenAlex cross-check | `l3_ror.py`, `l3c_local.py`, `l3d_openalex.py` | online, paid; needs the ROR dump |
| Domains | Codebook 2.1, reference set, practice rounds, final validation, labeling of every listed unit, audit | `l7_*.py`, `l5_label.py`, `l6_*.py` | human, paid |
| Countries, funding, checks | Country and funding labels, and their checks | `l8_countries.py`, `l9_funders.py`, `checks_v2_1.py` | restricted, paid, human |
| Freeze | The frozen label tables | `l10_freeze.py` | |
| Standardized units | The rules, the build and the hand check | `unit_std_build.py`, `unit_std_check.py`, `unit_std_check_breakdown.py` | human |
| Analysis, institutions | Every result file at the institution level, with the sensitivity analyses | `a_run_v2_1.py --stage institutions --label validated` | restricted (the driver stops unless every input is present) |
| Analysis, units | Every result file at the standardized-unit level, with close pairs merged | `a_run_units_std_v2.py`, `a_levels_common_publications_units_std_v2.py`, `a_null_check_units_std_v2.py` | |
| Derived results | Units per publication, listed vs standardized units, clinical and technical units on one publication | `units_per_publication_v12.py`, `listed_vs_standardized_units_v12.py`, `clinical_technical_cooccurrence_v12.py` | |
| Corresponding author | Country by the corresponding author (OpenAlex) | `s12_corresponding_author_openalex.py` | restricted |
| Figures, tables | Figures and main tables; Supplementary Tables | `make figures`; `build_si_tables_v13.py` (reads the SI's source text, not published) | |
| Explorer | Network explorer and GraphML | `make explorer`, `export_network_graphml.py` | restricted: needs the ROR dump and the PubMed records |

## What `make verify` checks

`scripts/release/verify_release.py` checks every file in `SHA256SUMS`, the output files of the institution-level run against its `MANIFEST.json`, and the inputs of that run and of the label freeze that ship unchanged. It prints, from `RELEASE_MANIFEST.json`, the inputs that ship changed (de-identified copies, with both checksums) and those that are absent (with where each can be checked). The commit hashes the manifests record are commits of the authors' private working repository, not of this repository's history.

## Data

- **In this repository**: the frozen label tables, the standardized-unit tables, the human labels, the outputs of the revision that the paper uses and its generated materials. E-mail addresses are replaced by `[e-mail address]` wherever they were found, and rater B, a trained student rater, is never named; the authors are named in the author lists and, as decision makers or (the first author, who is rater A) as rater and checker, in the protocol files, stage records, code and documentation. `RELEASE_MANIFEST.json` lists every file that differs from its source, with both checksums and the reason. See [`data/README.md`](data/README.md).
- **Zenodo data record** ([doi:10.5281/zenodo.24736183](https://doi.org/10.5281/zenodo.24736183)): the large archives, one part each with its SHA-256: every ROR request and response, the ROR match tables and the local route, the OpenAlex responses and tables, the labeling runs of codebook version 2.1 and the smoke test and pilot of version 2.0 (each batch's input and output; the superseded run of version 2.0 on every listed unit is not archived, and its scores on the reference set are in `outputs_v2/l7_validation/first_test/`), the GraphML files of the networks, and the country labels read from the text alone. Extract a part at the repository root to restore its files at their paths; an archive saved as `zenodo_data/<part>` is checked against its SHA-256 by `make verify`. The ROR data dump v2.16 is not repeated there; it is published by ROR (doi:10.5281/zenodo.24378467).
- **Not published**: the PubMed records with abstracts, author names and e-mail addresses (`data/raw/`, `data/processed/`); they can be retrieved from PubMed with `scripts/fetch_pubmed.py`.

## Relation to the earlier repository

The submitted analysis is in release v1.0.0 of [AI_in_Diabetes_Trends_1988_2025](https://github.com/druday/AI_in_Diabetes_Trends_1988_2025) (doi:[10.5281/zenodo.24089677](https://doi.org/10.5281/zenodo.24089677)). It built its networks on raw affiliation text, with 13 domain labels; the revision replaced every label under one frozen protocol and re-ran the whole analysis on the new labels, so no result here combines the two. The earlier repository is cited, not copied; the only bridge between the two label sets is the crosswalk to the 13 labels (`config/crosswalk_v2_to_v1.yaml`).

## Licenses

- Code: MIT ([`LICENSE`](LICENSE)).
- Data, outputs and supplementary materials: CC BY 4.0 ([`LICENSE-DATA`](LICENSE-DATA)), except the ROR and OpenAlex archives of the data record: ROR's and OpenAlex's responses are CC0 1.0, as their publishers released them, and the authors' requests archived with them are also released under CC0 1.0. The tables derived from them are CC BY 4.0.
- Third-party credits and terms: [`NOTICE`](NOTICE).

## Citation

Please cite the paper, this release and the data record; [`CITATION.cff`](CITATION.cff) has the metadata. Until the article is published:

> Singh UP, Misra A, Khunti K, Orlander PR, Shah N, Benis A, Jiang X. Temporal Institutional Network Analysis of the Global Evolution of Artificial Intelligence Research in Diabetes: code and data, release v2.0.0. 2026. https://github.com/druday/AI_in_Diabetes_Institutional_Networks; data record doi:10.5281/zenodo.24736183.
