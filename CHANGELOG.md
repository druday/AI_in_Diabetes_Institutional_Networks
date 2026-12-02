# Changelog

## v2.0.0 (2 December 2026)

The code and data of the revised paper, *Temporal Institutional Network Analysis of the Global
Evolution of Artificial Intelligence Research in Diabetes* (in revision at *npj Digital
Medicine*). A new repository: the submitted analysis stays in release v1.0.0 of
[AI_in_Diabetes_Trends_1988_2025](https://github.com/druday/AI_in_Diabetes_Trends_1988_2025)
(doi:10.5281/zenodo.24089677), which is cited, not changed; its code is included here unchanged
as provenance.

Every label was regenerated under one frozen protocol and the whole analysis re-run on the new
labels; no result combines labels of the two analyses.

- Cohort reconciled by PMID (L1), with the 69 PMIDs the 2022–2025 retrieval block missed.
- Affiliation strings cleaned and split into 61,610 listed units (L2), with hand checks.
- Institutions: ROR v2.16 matching, a local route for units ROR does not hold, and an OpenAlex
  cross-check (L3).
- Codebook versions 2.0 and 2.1 (22 domains plus "Unit not specified"), a 254-unit reference set
  with two raters, practice rounds, a final validation set and a historical anchor (L4, L7).
- Every unit labeled in two independent passes with adjudication, and a human audit (L5, L6).
- Countries (L8) and funding categories under a revised rule (L9); checks of institutions,
  countries and funders; the freeze of the label tables (L10).
- Standardized units: listed units of one institution that name the same department, center
  or laboratory merged under rules frozen before any unit-level result, with a hand check.
- The analysis: networks of institutions and of standardized units in five count-balanced
  periods against a null model, participation and retention, within- and between-institution
  collaboration, interdisciplinarity per publication adjusted for size, the pairing of domains,
  geography, funding, and the sensitivity analyses; one driver per level writes the main result
  files, and further scripts the derived results and checks.
- Figures, tables, the Supplementary Information and an interactive explorer of the networks
  at both levels (manuscript version 13).
- Folder guides (`config/`, `src/`, `scripts/`, `outputs_v2/`, `manuscript_v13/`) that sort current,
  superseded and provenance files, and status notes on historical records.
- Release tooling: an allowlist export with de-identified copies (`scripts/release/`), and
  `make verify` against `SHA256SUMS` and the run manifests.

## v1.0.0 (9 November 2026)

The submitted analysis; see the earlier repository.
