# L3 ROR matching: pilot report

Written 2026-11-27T15:38:51+00:00 by scripts/revision/l3_ror.py from matches_pilot.parquet (sha256 6e150a860c0c), commit 95b434e751. Rules: config/institutions_v2_1.yaml.

Expected release v2.16; latest last_modified among the 3890 records received: 2026-11-19; records modified after 2026-11-19: 0.

## Match rate

The frame estimate is the random sample (pilot) or every unit (all). Common units occur on 5 or more publications.

| sample | group | units | matched | match_rate | ci_low | ci_high | unresolved | no_candidates | error | pubs | pubs_matched |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| common | all | 100 | 90 | 0.9 | 0.8256 | 0.9448 | 10 | 0 | 0 | 712 | 658 |
| direct | all | 196 | 196 | 1.0 | 0.9808 | 1.0 | 0 | 0 | 0 | 288 | 288 |
| random | all | 400 | 298 | 0.745 | 0.7001 | 0.7852 | 102 | 0 | 0 | 441 | 329 |

## By period of the unit's first publication

| sample | group | units | matched | match_rate | ci_low | ci_high | unresolved | no_candidates | error | pubs | pubs_matched |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| frame | 1988-2015 | 18 | 13 | 0.7222 | 0.4913 | 0.875 | 5 | 0 | 0 | 20 | 13 |
| frame | 2016-2019 | 57 | 47 | 0.8246 | 0.7063 | 0.9018 | 10 | 0 | 0 | 67 | 54 |
| frame | 2020-2021 | 68 | 50 | 0.7353 | 0.6199 | 0.8255 | 18 | 0 | 0 | 77 | 58 |
| frame | 2022-2023 | 108 | 75 | 0.6944 | 0.6021 | 0.7734 | 33 | 0 | 0 | 118 | 83 |
| frame | 2024-2024 | 57 | 46 | 0.807 | 0.6866 | 0.8887 | 11 | 0 | 0 | 64 | 51 |
| frame | 2025-2025 | 92 | 67 | 0.7283 | 0.6296 | 0.8086 | 25 | 0 | 0 | 95 | 70 |

## Common versus rare

| sample | group | units | matched | match_rate | ci_low | ci_high | unresolved | no_candidates | error | pubs | pubs_matched |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| drawn | common | 100 | 90 | 0.9 | 0.8256 | 0.9448 | 10 | 0 | 0 | 712 | 658 |
| drawn | rare | 400 | 298 | 0.745 | 0.7001 | 0.7852 | 102 | 0 | 0 | 441 | 329 |

## Direct ROR-ID matches (known-answer check)

- units_with_ror_id: 200
- direct_match: 200
- id_not_found_or_not_fetched: 0
- affiliation_matched: 188
- affiliation_same_id: 168
- affiliation_unresolved_or_none: 12

## Requests and projection to all units

- requests_sent: 737
- requests_200: 737
- affiliation_requests: 696
- direct_record_requests: 3
- parent_or_successor_record_requests: 38
- median_elapsed_s: 0.263
- mean_line_bytes: 15868.0
- projected_requests_all_units: 64978
- projected_hours_at_rate_limit: 3.61
- projected_hours_sequential_at_median_latency: 4.75
- projected_archive_gb: 1.03

Other tables: pilot_overall.csv, pilot_by_status.csv, pilot_by_matching_type.csv, pilot_by_country.csv, pilot_by_period.csv, pilot_common_vs_rare.csv, pilot_by_type.csv, pilot_audit_100.csv.
