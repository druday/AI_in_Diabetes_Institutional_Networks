# src: the Python packages

Two packages. Their files are kept exactly as committed, because run manifests record their
SHA-256, so they are sorted here instead of in each file.

## The revised analysis (used by the paper)

`ai_diabetology/`: `cohort_v2.py`, `units_v2.py` (cleaning and splitting into listed units),
`ror.py`, `local_institutions.py`, `openalex.py` (institutions and the OpenAlex cross-check),
`labeling_v2.py` (domain labeling), `geography_v2.py`, `funding_v2.py`, `geofund_v2_1.py`
(countries, regions and funding), `checks_v2_1.py`, `network_v2_1.py` (networks and the null
model), `mixing_v2_1.py` (pairing of domains), `analysis_v2_1.py`, `unit_std.py` (unit
standardization), `unit_level_v2.py` (the unit level and the other definitions of the node),
`network_explorer.py` (Supplementary Data 1) and `deidentify.py` (the masking of this release).

## The submitted analysis (release v1.0.0; provenance, not used for the paper's results)

These modules built the submitted results: raw affiliation strings as nodes, 13 labels from
OpenAI gpt-5-mini, communities and percentile tiers. They are kept so the submitted results can be
traced; the revision does not run them.

- `ai_diabetology/pipeline.py`, `__main__.py` (`python -m ai_diabetology` runs the submitted
  pipeline, not the revision), `classifier_loader.py`, `role_flow.py`, `visualization.py`.
- `ai_diabetology_llm/` (the OpenAI classifier of the submitted analysis; see
  `sidecars/llm_affiliation_classification/README.md`).
- Partly reused by the revision: `affiliations.py` (record reading, date parsing, and the screening
  rule and institution extraction that decide cohort membership), `config.py` (protocol loading, and the count-balanced periods), `classification.py`
  (only the validation of the protocol's classification block when the protocol is loaded),
  `geography.py` (the WHO region map, and the submitted country parser, which runs inside the cohort
  build, its result unused, and serves as the comparison for the new one), `pubmed.py`
  (retrieval), `network_metrics.py` (rebuilds the submitted networks for the comparison with raw
  affiliation text as nodes) and `funding.py` (the submitted funder rule, kept as the comparison
  for the corrected rule, and its category order, used in protocol validation).

## Revision code for routes that were not used

- `ai_diabetology/ror_pass2.py`: an automatic second ROR pass, rejected at its pilot gate
  (`outputs_v2/l3_ror/pass2_pilot_gate.json`); its segmenting and name-classifying helpers are
  reused by the local route (`local_institutions.py`) and the checks (`checks_v2_1.py`).
- `ai_diabetology/websearch_l3.py`: an AI web search for unmatched institutions, dropped before
  any call; some helpers are reused, among them `load_dump`, the reader of the ROR dump used by the
  local route and the checks, and the country aliases.

## Reading the comments

Docstrings and comments name the steps of the authors' revision plan (L1–L10, A1–A13, s01–s12),
the first author by given name and internal files that are not published; see
`config/README.md` and `outputs_v2/README.md` for how to read them. Where a comment and the paper
differ, the paper and the outputs hold; for example, the paper has two levels of nodes,
institutions and standardized units, and treats the other definitions of the node as
sensitivity analyses.
