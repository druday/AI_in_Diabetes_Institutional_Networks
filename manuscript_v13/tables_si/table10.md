<!-- si13:table:labels begin (scripts/revision/build_si_tables_v13.py; do not edit by hand) -->

### Supplementary Table 10. Institution, country and funding labels: coverage, checks and corrections

| Measure | Denominator | % (95% CI) |
| --- | --- | --- |
| § Institutions |  |  |
| Listed units matched to a ROR record by ROR's affiliation matcher | 61,610 | 73.8 (73.4–74.1) |
| All listed units: ROR institution | 61,610 | 85.4 (85.1–85.6) |
| All listed units: local identifier | 61,610 | 13.3 (13.0–13.5) |
| Publications with every listed unit assigned an institution | 16,948 | 95.9 (95.6–96.2) |
| Check: assignments correct, weighted by each route's share of listed units | 300 | 85.1 (78.5–90.0) |
| Check: assignments correct, ROR's matcher | 100 | 81.0 (72.2–87.5) |
| Check: assignments correct, offline link to a ROR record | 100 | 99.0 (94.6–99.8) |
| Check: assignments correct, local identifier | 100 | 96.0 (90.2–98.4) |
| OpenAlex: the same ROR institutions for an affiliation | 49,976 | 78.4 (78.1–78.8) |
| OpenAlex: the same, both merged into their parent organizations | 49,976 | 84.6 (84.3–85.0) |
| § Countries |  |  |
| Listed units with a country | 61,610 | 99.7 (99.7–99.8) |
| Network-series publications with a country, 2016–2025 | 14,456 | 99.98 (99.9–100.0) |
| The same, with the parser of the earlier version on the same listed units | 14,456 | 85.4 (84.8–86.0) |
| Listed units given a different country than by the earlier parser | 61,610 | 0.8 (0.7–0.8) |
| Listed units that gained a country | 61,610 | 20.8 (20.5–21.1) |
| Check: country labels correct | 200 | 100.0 (98.1–100.0) |
| § Funding categories |  |  |
| Publications with a US federal grant | 16,952 | 13.3 (12.8–13.8) |
| Publications labeled US federal by the earlier rule that have no US federal grant | 2,939 | 23.0 (21.5–24.5) |
| Publications whose category changed from the earlier rule | 16,953 | 4.0 (3.7–4.3) |
| Check: funding categories correct | 200 | 100.0 (98.1–100.0) |

Listed units: the 61,610 distinct ones, before standardization. Checks as in the Methods; unsure counts as not correct. Of the 19 errors of ROR's matcher, 15 were of level (for example, a unit of a university hospital matched to the university). OpenAlex: affiliations with a ROR institution on both sides. The earlier parser and funder rule are those of the earlier version of this analysis, re-run on the same listed units and grant entries. 16,948: the cohort-table publications with a listed unit; 16,953: the publications of the earlier version, on which the two funder rules are compared.

Over all 300 institution items, the weighted share correct was 86.3% with rater A's blind verdicts on the 50 that rater A read and 84.5% with the checking model's verdicts alone; the table's 85.1% uses rater A's verdicts after review. The checking model judged 1 of 52 local identifiers to cover more than one institution; for ROR's matcher and offline links, a unit listed under the same ROR record named another institution for 35 of 92 and 13 of 93 items. It found an institution also under another identifier for 3 of 89 items of ROR's matcher, 6 of 89 offline links and 19 of 77 local identifiers; the duplicates paired a local identifier with a ROR record (22 of 164 items naming one) or with another local identifier (7 of 61), and no ROR record duplicated another (0 of 170). In the pilot of ROR's matcher, its unchosen top candidate was right for only 15 of the 102 random listed units it left unmatched. The earlier parser read Portland as Poland and Columbia as Colombia and missed "UK", Taiwan and US addresses that give only a state; the earlier funder rule matched acronyms inside longer words ("Council" for NCI, "NSFC" for NSF, "NIHR" for NIH).

<!-- source: outputs_v2/l7_gold/record_v4/data/quantified_results.csv (institution, country and funder rows; from outputs_v2/l3_ror/all_overall.csv, outputs_v2/l3_local/assemble_manifest.json, report_coverage.csv, outputs_v2/l8_countries/final/manifest.json, coverage_by_year.csv, compare_submitted.csv, outputs_v2/l9_funders/category_counts.csv and coverage.json); outputs_v2/checks_v2_1/score/results.json (institution: reviewed verdicts in place, by_stratum, overall_weighted; country.opus; funder.opus); outputs_v2/l3_openalex/compare_final/strings_overall.csv (group all); outputs_v2/checks_v2_1/score/results.json; outputs_v2/l3_ror/pilot_overall.csv; outputs_v2/l3_ror/pilot_ai_check/verdicts.csv; tests/test_geography_v2.py; tests/test_funding_v2.py; docs/revision/V13_SI_NOTES_REMOVED.md -->

<!-- si13:table:labels end -->
