# config: the protocols

Every protocol file is kept exactly as it was committed, because lock files and run manifests
record its SHA-256. Some therefore describe a step in the words of the day it was written. This
page says which files the paper's results rest on, which are superseded, and how to read the
older wording.

## Files

| File | Role | Status |
| --- | --- | --- |
| `protocol_v2_1.yaml`, `protocol_v2_1.lock.json` | The labeling protocol of the paper: codebook version 2.1, two passes by Claude Sonnet 5.5, adjudication by Claude Opus 5.5 | **Used by the paper** |
| `prompts/codebook_v2_1_prompt.md` | The domain codebook, version 2.1, as given to the models (Supplementary Data 2); the analysis groups A–H of Table 1 are in `analysis_v2_1.yaml` | **Used by the paper** |
| `prompts/label_v2_1_system.md`, `prompts/adjudicate_v2_1_system.md` | The labeling and adjudication prompts of version 2.1 | **Used by the paper** |
| `evaluation_v2.yaml` | The reference set, the validation and the audit (see the terms below) | **Used by the paper** |
| `crosswalk_v2_to_v1.yaml` | The crosswalk from the 22 domains to the 13 broader labels of the earlier analysis | **Used by the paper** |
| `institutions_v2_1.yaml`, `institutions_l3b_v2_1.yaml` | Matching to ROR, the offline links and the local identifiers (`institutions_l3b_v2_1.yaml` amends the first; its `revised` block records the routes dropped) | **Used by the paper** |
| `prompts/l3c_local_read_system.md`, `l3c_local_settle_system.md`, `l3c_local_merge_system.md`, `l3_local_test_units.txt` | The local route: model readings of the units ROR's matcher left, and the 200 units used to test that route and left out of every check draw | **Used by the paper** |
| `checks_v2_1.yaml`, `prompts/checks_*_system.md` | The checks of the institution, country and funding labels | **Used by the paper** |
| `units_std_v2.yaml`, `units_std_v2.lock.json` | The unit-standardization rules, version 2 | **Used by the paper** |
| `analysis_v2_1.yaml` | The analysis protocol at both levels, with the sensitivity analyses | **Used by the paper** |
| `protocol_v2.yaml`, `protocol_v2.lock.json`, `prompts/codebook_v2_prompt.md`, `prompts/label_v2_system.md`, `prompts/adjudicate_v2_system.md` | The labeling protocol and codebook version 2.0 (draft), used for the first test, the smoke test and the pilot | Superseded by version 2.1 |
| `units_std_v1.yaml`, `units_std_v1.lock.json` | The first version of the unit-standardization rules | Superseded on 30 Nov 2026 by version 2, before any unit-level network was computed; its outputs are not published |
| `prompts/l3c_search_system.md`, `prompts/l3c_adjudicate_system.md` | Prompts of an AI web search for unmatched institutions | Never run: the web search was dropped before any call |
| `protocol.yaml` | The protocol of the submitted analysis (release v1.0.0): PubMed queries, screening, periods, 13 labels, funder rule | Submitted analysis; the revision still reads its `queries`, `entrez` and `screening` blocks (retrieval and cohort) and its 13 labels (crosswalk). Its periods, classification and funder rule are superseded. Its title line is a working title |

## How to read the older wording

- **Validation terms in `evaluation_v2.yaml`.** `first_test` is the test of codebook version 2.0
  on the reference set (72 of 100). `final_test` (67 of 100, "missed") and `retest` (93 of 100) are
  the two practice rounds of the paper; `final_validation` is the validation the paper reports
  (94 of 100, κ 0.94). See `outputs_v2/README.md` and plan deviations, rows 20–25.
- **"Proposed" items.** Items marked `status: proposed` in `analysis_v2_1.yaml` were accepted by
  the first author: the domain items on 27 Nov 2026, after the interim and audited domain results,
  unchanged; the institution-level items on 28 Nov 2026, before any institution-level result, as
  amended in review and with the answers and cuts in `institution_level.acceptance`. Targets
  described as proposed in other files were adopted as written. Later changes are in
  `outputs_v2/plan_deviations_v11/plan_deviations.csv`.
- **The human checks in `checks_v2_1.yaml`.** Its header plans a random 50 of each check set for
  rater A; by the lean path recorded in the same file, only the 50 institution items were read by
  rater A, and the country and funding checks were made by the checking model alone (plan
  deviations, row 5).
- **Details marked `confirm:` in `units_std_v2.yaml`.** These details were applied as written; the rules
  were not changed after they were frozen.
- **The corresponding author (s12).** `analysis_v2_1.yaml` and `src/ai_diabetology/geofund_v2_1.py`
  record this analysis as cut, with an e-mail proxy and an 80% threshold. It was reinstated after
  the run on OpenAlex's corresponding-author flag (78.8% of publications;
  `scripts/revision/s12_corresponding_author_openalex.py`,
  `outputs_v2/analysis_v2_1/s12_corresponding_author_openalex/`; plan deviations, row 10).
- **The healthcare branch of the crosswalk.** `V23_registry_healthcare` (`applied: false`) was not
  applied in the comparison with the 13 broader labels (`outputs_v2/l7a_anchor/`): one affiliation
  whose label depends on it was left out there, and Supplementary Table 11 states what it is by
  its institution's type. The sensitivity analysis at the 13-label resolution applies the branch.
- **Seeds.** `seed` in the labeling protocols only orders the batches; the models were run through
  an interface that exposes no sampling seed or temperature.
- **The ROR pilot.** `institutions_v2_1.yaml` describes a correctness audit of 100 pilot units;
  the paper also reports two blind model readings of the pilot's matches
  (`outputs_v2/l3_ror/pilot_ai_check/`). Its rule r5 is amended by `institutions_l3b_v2_1.yaml`.
- **Institution × domain.** `analysis_v2_1.yaml` (`a13.unit_level_network`) defines institution ×
  domain nodes from every code; the sensitivity analysis in the paper groups standardized units and
  leaves out "unit not specified" (`src/ai_diabetology/unit_level_v2.py`); both are computed and
  compared in `outputs_v2/analysis_v2_1/units_std_v2/levels/`.
- **Manuscript numbers.** Table, figure and Supplementary item numbers in these files are those of
  the submitted manuscript or of a draft, unless they say otherwise.
- **Step codes and names.** L1–L10, A1–A13 and s01–s12 are the steps of the authors' revision plan
  (decoded in `outputs_v2/README.md`); D, G, M, T, R and P codes are decisions, gates and review
  items of that plan (M codes are changes to the manuscript). A given name in dated decision notes is the first author's (rater A);
  "Prof. Jiang" is the senior author,
  "the session" or "the main session" the AI-agent session that drafted a file, and `wf_…` an AI-
  agent workflow run. The plan, `TASKS.md`, `FINDINGS.md`, `CLAUDE.md` and the runbooks named in
  these files are the authors' internal records and are not published; a due date named in a file
  is the journal's revision deadline.

## Paths named here that are not in this repository

- PubMed records (`data/raw/`, `data/raw_v2/*.jsonl`, `data/processed/publications.parquet`): not
  redistributed; see the main README.
- The submitted labels (`data/llm/results/affiliation_classifications.parquet`, in release v1.0.0
  as the `.csv` of the same content) and outputs (`outputs/`): release v1.0.0; the cache and inputs
  of the submitted classification run (`data/llm/cache/`, `data/llm/inputs/`) are not published.
- The ROR data dump: published by ROR (doi:10.5281/zenodo.24378467).
- The ROR and OpenAlex archives and match tables, and the model runs: the Zenodo data record
  (doi:10.5281/zenodo.24736183).
- The superseded labeling run of version 2.0 on every listed unit (`data/labels_v2/runs/full/`),
  interim analysis stages and the revision record: not published.
