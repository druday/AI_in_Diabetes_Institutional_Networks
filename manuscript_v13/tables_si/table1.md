<!-- si13:table:cohort begin (scripts/revision/build_si_tables_v13.py; do not edit by hand) -->

### Supplementary Table 1. Cohort derivation and exclusions

| Step | PMIDs |
| --- | --- |
| § Retrieved from PubMed |  |
| PubMed search, publication dates 1972-01-01 to 2022-01-01 | 8,650 |
| PubMed search, publication dates 2022-01-02 to 2025-12-31 | 9,999 |
| PMIDs the second search listed but did not return, fetched by PMID (November 2026) | 69 |
| Unique PMIDs (total) | 18,137 |
| § Removed before the cohort table |  |
| Dated after 2025 | 279 |
| Dated before 1988 | 1 |
| Failed the diabetes-term screen | 254 |
| No affiliation | 597 |
| § Cohort table |  |
| All PubMed records in the cohort table | 17,006 |
| § Excluded from both series |  |
| Errata | 24 |
| Retraction notices | 3 |
| Preprints whose published version is in the cohort | 26 |
| Second PubMed record of a DOI duplicate | 1 |
| § Kept in the publication series only |  |
| Meeting-abstract collections | 4 |
| Preprints without a published version in the cohort | 50 |
| Records with the year only in free date text | 51 |
| § Series analyzed |  |
| Publication series | 16,952 |
| Network series | 16,847 |

The three retrievals overlap, so the unique PMIDs are fewer than their sum. Compared with the earlier version of this analysis, the cohort table adds two PubMed records fetched by PMID and 51 whose PubMed date the earlier code could not parse (for example, "2022 Winter"). The screen of the 76 preprints found 39 with a published version, all confirmed by rater A: 26 whose published version is in the cohort (excluded) and 13 whose journal version is outside it (kept). The network series keeps its 50 retracted publications, flagged. Derivation in Supplementary Fig. 1.

Cohort table: the 17,006 records that pass the cohort rules, before the exclusions of the two series. Of the 69 records fetched by PMID, 65 had already been retrieved by the first search; of the other four, the two with an affiliation entered the cohort.

<!-- source: outputs_v2/l1_cohort/reconciliation.csv (every row; checked to add up); outputs_v2/l1_cohort/manifest.json (counts.is_preprint; preprint_duplicate_screen: candidate_pairs, answered_yes, pairs_with_published_version_in_cohort, preprints_with_published_version_in_cohort); config/protocol.yaml (screening.include_terms); outputs_v2/l1_cohort/reconciliation.csv; outputs_v2/l2_units/summary.json; docs/revision/V13_SI_NOTES_REMOVED.md -->

<!-- si13:table:cohort end -->
