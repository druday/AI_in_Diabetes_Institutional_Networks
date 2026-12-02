<!-- si13:table:missing begin (scripts/revision/build_si_tables_v13.py; do not edit by hand) -->

### Supplementary Table 12. Missing domain information by country and institution type

| Subgroup | Listed units | Unit not specified, % |
| --- | --- | --- |
| § All listed units |  |  |
| 1988–2015 | 3,409 | 8.2 |
| 2016–2025 | 56,404 | 8.3 |
| § Country, 2016–2025 |  |  |
| United States | 13,134 | 8.3 |
| China | 9,915 | 5.8 |
| United Kingdom | 2,900 | 14.7 |
| India | 2,413 | 6.4 |
| Australia | 1,802 | 14.7 |
| Germany | 1,654 | 5.6 |
| Italy | 1,750 | 12.9 |
| Canada | 1,521 | 9.1 |
| Spain | 2,021 | 11.1 |
| South Korea | 1,426 | 2.2 |
| Other countries | 17,725 | 8.1 |
| § Institution type, 2016–2025 |  |  |
| Education | 32,902 | 6.3 |
| Healthcare | 10,723 | 10.3 |
| Company | 714 | 1.4 |
| Government | 989 | 15.7 |
| Facility | 1,686 | 4.7 |
| Nonprofit | 957 | 14.6 |
| § No institution type, 2016–2025 |  |  |
| Local identifier (no ROR record) | 7,472 | 12.7 |
| No identifiable institution | 751 | 20.5 |

Distinct listed units of network-series publications. Unit not specified (V23): the text names an institution but no department or field from which a domain could be read. By year, 2016–2025, the share ranged from 7.8% (2025) to 10.6% (2017). Another 18 listed units of 2016–2025 were left unresolved by the adjudicator. Not shown: 143 listed units with no country, and those at institutions of other ROR types (archive 8, other 197, funder 5).

In the earlier version, GPT-5-mini returned no usable label for 19,250 of 67,973 affiliations (28.3%): each request allowed 160 output tokens, which also had to hold the model's reasoning, so 16,045 requests failed because the response stopped at this limit, and another 3,205 requests received no response, almost all because of server errors. Failures ranged from 10.7% of affiliations whose unit type the 13 labels named to 52.9% of those they did not, from 26.1% to 31.2% across that version's periods, from 20.5% to 49.5% across the 20 country labels of its parser with at least 500 affiliations, and from 7.6% at companies to 41.1% at nonprofits among institution types with at least 500 affiliations.

<!-- source: outputs_v2/analysis_v2_1/institutions_validated/domain_composition/missingness_by_year.csv (unique units); missingness_by_country.csv and missingness_by_institution_type.csv (basis units; primary_type); country names: a9_geography/who_region_map.csv; order: a9_geography/leading_countries.json; outputs_v2/may_run/summary.json; outputs_v2/may_run_by_institution_type/by_institution_type.csv; outputs_v2/t0_codebook_audit/may_failure_by_codebook_coverage.csv; docs/revision/V13_SI_NOTES_REMOVED.md -->

<!-- si13:table:missing end -->
