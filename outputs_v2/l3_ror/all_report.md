# L3 ROR matching: all report

Written 2026-11-27T21:12:12+00:00 by scripts/revision/l3_ror.py from matches_all.parquet (sha256 b162f3a0da5f), commit 1e0ccac412. Rules: config/institutions_v2_1.yaml.

Expected release v2.16; latest last_modified among the 43162 records received: 2026-11-19; records modified after 2026-11-19: 0.

## Match rate

The frame estimate is the random sample (pilot) or every unit (all). Common units occur on 5 or more publications.

| sample | group | units | matched | match_rate | ci_low | ci_high | unresolved | no_candidates | error | pubs | pubs_matched |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| all | all | 61610 | 45454 | 0.7378 | 0.7343 | 0.7412 | 16139 | 17 | 0 | 68776 | 51320 |

## By period of the unit's first publication

| sample | group | units | matched | match_rate | ci_low | ci_high | unresolved | no_candidates | error | pubs | pubs_matched |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| frame | 1988-2015 | 3412 | 2489 | 0.7295 | 0.7143 | 0.7441 | 922 | 1 | 0 | 4047 | 3023 |
| frame | 2016-2019 | 10004 | 7209 | 0.7206 | 0.7117 | 0.7293 | 2788 | 7 | 0 | 12021 | 8861 |
| frame | 2020-2021 | 10879 | 7915 | 0.7275 | 0.7191 | 0.7358 | 2958 | 6 | 0 | 12720 | 9421 |
| frame | 2022-2023 | 14933 | 11029 | 0.7386 | 0.7315 | 0.7456 | 3904 | 0 | 0 | 16637 | 12419 |
| frame | 2024-2024 | 8950 | 6757 | 0.755 | 0.746 | 0.7638 | 2191 | 2 | 0 | 9608 | 7287 |
| frame | 2025-2025 | 13432 | 10055 | 0.7486 | 0.7412 | 0.7559 | 3376 | 1 | 0 | 13743 | 10309 |

## Common versus rare

| sample | group | units | matched | match_rate | ci_low | ci_high | unresolved | no_candidates | error | pubs | pubs_matched |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| drawn | common | 272 | 240 | 0.8824 | 0.8386 | 0.9154 | 32 | 0 | 0 | 2037 | 1806 |
| drawn | rare | 61338 | 45214 | 0.7371 | 0.7336 | 0.7406 | 16107 | 17 | 0 | 66739 | 49514 |

## Direct ROR-ID matches (known-answer check)

- units_with_ror_id: 200
- direct_match: 200
- id_not_found_or_not_fetched: 0
- affiliation_matched: 188
- affiliation_same_id: 168
- affiliation_unresolved_or_none: 12

## Requests and projection to all units

- requests_sent: 61731
- requests_200: 61731
- affiliation_requests: 61610
- direct_record_requests: 2
- parent_or_successor_record_requests: 119
- median_elapsed_s: 0.261
- mean_line_bytes: 16501.0
- projected_requests_all_units: 61732
- projected_hours_at_rate_limit: 3.43
- projected_hours_sequential_at_median_latency: 4.48
- projected_archive_gb: 1.02

Other tables: all_overall.csv, all_by_status.csv, all_by_matching_type.csv, all_by_country.csv, all_by_period.csv, all_common_vs_rare.csv, all_by_type.csv.
