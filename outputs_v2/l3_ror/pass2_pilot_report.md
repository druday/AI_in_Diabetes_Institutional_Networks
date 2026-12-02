> **Not used.** This second ROR pass was rejected at its pilot gate (`pass2_pilot_gate.json`); the paper states that it was piloted and not used. `reader_A` and `reader_B` in its files are two model readings, not the human raters.

# L3 second ROR pass: pilot report

Written 2026-11-27T21:15:39+00:00 by scripts/revision/l3b_ror_pass2.py from matches_pass2_pilot.parquet (sha256 35b45d617922), commit 1e0ccac412. Settings: config/institutions_l3b_v2_1.yaml (second_pass); API settings: config/institutions_v2_1.yaml.

Input: the 112 units the first round left without an accepted match. Accepted: 13; still unmatched: 99. Expected release v2.16; records modified after 2026-11-19: 0.

## Accepted by sample

The frame estimate is the random sample (pilot) or every unit (all). Common units occur on 5 or more publications.

| sample | group | units | accepted | accept_rate | ci_low | ci_high | units_sent | accept_rate_of_sent | still_unmatched | unresolved | no_candidates | not_queried | error | pubs | pubs_accepted |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| common | all | 10 | 2 | 0.2 | 0.0567 | 0.5098 | 5 | 0.4 | 8 | 3 | 0 | 5 | 0 | 54 | 10 |
| random | all | 102 | 11 | 0.1078 | 0.0613 | 0.1829 | 62 | 0.1774 | 91 | 51 | 0 | 40 | 0 | 112 | 11 |

## Why not accepted

| sample | why_code | units |
| --- | --- | --- |
| common | accepted | 2 |
| common | no_chosen_item | 3 |
| common | no_org_segment | 1 |
| common | same_as_first_round | 4 |
| random | accepted | 11 |
| random | country_mismatch | 1 |
| random | no_chosen_item | 50 |
| random | no_country | 1 |
| random | no_org_segment | 22 |
| random | same_as_first_round | 17 |

## By period of the unit's first publication

| sample | group | units | accepted | accept_rate | ci_low | ci_high | units_sent | accept_rate_of_sent | still_unmatched | unresolved | no_candidates | not_queried | error | pubs | pubs_accepted |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| frame | 1988-2015 | 5 | 0 | 0.0 | 0.0 | 0.4345 | 3 | 0.0 | 5 | 3 | 0 | 2 | 0 | 7 | 0 |
| frame | 2016-2019 | 10 | 0 | 0.0 | 0.0 | 0.2775 | 7 | 0.0 | 10 | 7 | 0 | 3 | 0 | 13 | 0 |
| frame | 2020-2021 | 18 | 1 | 0.0556 | 0.0099 | 0.2576 | 7 | 0.1429 | 17 | 6 | 0 | 11 | 0 | 19 | 1 |
| frame | 2022-2023 | 33 | 3 | 0.0909 | 0.0314 | 0.2357 | 18 | 0.1667 | 30 | 15 | 0 | 15 | 0 | 35 | 3 |
| frame | 2024-2024 | 11 | 2 | 0.1818 | 0.0514 | 0.477 | 8 | 0.25 | 9 | 6 | 0 | 3 | 0 | 13 | 2 |
| frame | 2025-2025 | 25 | 5 | 0.2 | 0.0886 | 0.3913 | 19 | 0.2632 | 20 | 14 | 0 | 6 | 0 | 25 | 5 |

## By the country the unit text names (its site)

| sample | group | units | accepted | accept_rate | ci_low | ci_high | units_sent | accept_rate_of_sent | still_unmatched | unresolved | no_candidates | not_queried | error | pubs | pubs_accepted |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| frame | US | 26 | 4 | 0.1538 | 0.0615 | 0.3353 | 15 | 0.2667 | 22 | 11 | 0 | 11 | 0 | 31 | 4 |
| frame | CN | 16 | 3 | 0.1875 | 0.0659 | 0.4301 | 8 | 0.375 | 13 | 5 | 0 | 8 | 0 | 16 | 3 |
| frame | DE | 7 | 0 | 0.0 | 0.0 | 0.3543 | 4 | 0.0 | 7 | 4 | 0 | 3 | 0 | 8 | 0 |
| frame | GB | 7 | 0 | 0.0 | 0.0 | 0.3543 | 5 | 0.0 | 7 | 5 | 0 | 2 | 0 | 9 | 0 |
| frame | ES | 4 | 0 | 0.0 | 0.0 | 0.4899 | 3 | 0.0 | 4 | 3 | 0 | 1 | 0 | 4 | 0 |
| frame | IN | 4 | 0 | 0.0 | 0.0 | 0.4899 | 3 | 0.0 | 4 | 3 | 0 | 1 | 0 | 4 | 0 |
| frame | AU | 3 | 2 | 0.6667 | 0.2077 | 0.9385 | 2 | 1.0 | 1 | 0 | 0 | 1 | 0 | 3 | 2 |
| frame | IT | 3 | 0 | 0.0 | 0.0 | 0.5615 | 2 | 0.0 | 3 | 2 | 0 | 1 | 0 | 3 | 0 |
| frame | SG | 3 | 0 | 0.0 | 0.0 | 0.5615 | 2 | 0.0 | 3 | 2 | 0 | 1 | 0 | 4 | 0 |
| frame | TW | 2 | 1 | 0.5 | 0.0945 | 0.9055 | 2 | 0.5 | 1 | 1 | 0 | 0 | 0 | 2 | 1 |
| frame | IE | 2 | 0 | 0.0 | 0.0 | 0.6576 | 0 | nan | 2 | 0 | 0 | 2 | 0 | 2 | 0 |
| frame | HK | 2 | 0 | 0.0 | 0.0 | 0.6576 | 0 | nan | 2 | 0 | 0 | 2 | 0 | 2 | 0 |
| frame | FR | 2 | 0 | 0.0 | 0.0 | 0.6576 | 2 | 0.0 | 2 | 2 | 0 | 0 | 0 | 2 | 0 |
| frame | CA | 2 | 0 | 0.0 | 0.0 | 0.6576 | 2 | 0.0 | 2 | 2 | 0 | 0 | 0 | 2 | 0 |
| frame | BR | 2 | 0 | 0.0 | 0.0 | 0.6576 | 2 | 0.0 | 2 | 2 | 0 | 0 | 0 | 2 | 0 |
| frame | TZ | 1 | 0 | 0.0 | 0.0 | 0.7935 | 0 | nan | 1 | 0 | 0 | 1 | 0 | 1 | 0 |
| frame | PT | 1 | 0 | 0.0 | 0.0 | 0.7935 | 1 | 0.0 | 1 | 1 | 0 | 0 | 0 | 1 | 0 |
| frame | TR | 1 | 0 | 0.0 | 0.0 | 0.7935 | 1 | 0.0 | 1 | 1 | 0 | 0 | 0 | 2 | 0 |
| frame | SE | 1 | 0 | 0.0 | 0.0 | 0.7935 | 0 | nan | 1 | 0 | 0 | 1 | 0 | 1 | 0 |
| frame | SA | 1 | 0 | 0.0 | 0.0 | 0.7935 | 0 | nan | 1 | 0 | 0 | 1 | 0 | 1 | 0 |
| frame | QA | 1 | 0 | 0.0 | 0.0 | 0.7935 | 0 | nan | 1 | 0 | 0 | 1 | 0 | 1 | 0 |
| frame | IR | 1 | 0 | 0.0 | 0.0 | 0.7935 | 1 | 0.0 | 1 | 1 | 0 | 0 | 0 | 1 | 0 |
| frame | NL | 1 | 0 | 0.0 | 0.0 | 0.7935 | 0 | nan | 1 | 0 | 0 | 1 | 0 | 1 | 0 |
| frame | MY | 1 | 0 | 0.0 | 0.0 | 0.7935 | 1 | 0.0 | 1 | 1 | 0 | 0 | 0 | 1 | 0 |
| frame | KR | 1 | 0 | 0.0 | 0.0 | 0.7935 | 1 | 0.0 | 1 | 1 | 0 | 0 | 0 | 1 | 0 |
| frame | JP | 1 | 1 | 1.0 | 0.2065 | 1.0 | 1 | 1.0 | 0 | 0 | 0 | 0 | 0 | 1 | 1 |
| frame | BE | 1 | 0 | 0.0 | 0.0 | 0.7935 | 1 | 0.0 | 1 | 1 | 0 | 0 | 0 | 1 | 0 |
| frame | IL | 1 | 0 | 0.0 | 0.0 | 0.7935 | 1 | 0.0 | 1 | 1 | 0 | 0 | 0 | 1 | 0 |
| frame | ID | 1 | 0 | 0.0 | 0.0 | 0.7935 | 1 | 0.0 | 1 | 1 | 0 | 0 | 0 | 1 | 0 |
| frame | HR | 1 | 0 | 0.0 | 0.0 | 0.7935 | 0 | nan | 1 | 0 | 0 | 1 | 0 | 1 | 0 |
| frame | EG | 1 | 0 | 0.0 | 0.0 | 0.7935 | 1 | 0.0 | 1 | 1 | 0 | 0 | 0 | 1 | 0 |
| frame | none | 1 | 0 | 0.0 | 0.0 | 0.7935 | 0 | nan | 1 | 0 | 0 | 1 | 0 | 1 | 0 |

## Common versus rare

| sample | group | units | accepted | accept_rate | ci_low | ci_high | units_sent | accept_rate_of_sent | still_unmatched | unresolved | no_candidates | not_queried | error | pubs | pubs_accepted |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| drawn | common | 10 | 2 | 0.2 | 0.0567 | 0.5098 | 5 | 0.4 | 8 | 3 | 0 | 5 | 0 | 54 | 10 |
| drawn | rare | 102 | 11 | 0.1078 | 0.0613 | 0.1829 | 62 | 0.1774 | 91 | 51 | 0 | 40 | 0 | 112 | 11 |

## Which organization segment was accepted (1 = leftmost)

| accepted_rank | units |
| --- | --- |
| 1 | 6 |
| 2 | 5 |

## Accepted matches by risk flag (a match may carry several; none = no flag)

The strata judge-items --set all samples for the blind judge.

| flag | units |
| --- | --- |
| subunit_tail | 0 |
| generic_segment | 0 |
| corporate | 0 |
| non_english_lead | 0 |
| center_first | 0 |
| key_laboratory | 0 |
| later_segment | 5 |
| none | 6 |

## First round and second pass together

| sample | group | units | matched_first_round | matched_second_pass | matched_either | rate_first_round | rate_either | ci_low | ci_high |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| frame | all | 400 | 298 | 11 | 309 | 0.745 | 0.7725 | 0.7289 | 0.8109 |
| drawn | common | 100 | 90 | 2 | 92 | 0.9 | 0.92 | 0.85 | 0.9589 |
| drawn | rare | 400 | 298 | 11 | 309 | 0.745 | 0.7725 | 0.7289 | 0.8109 |
| frame | 1988-2015 | 18 | 13 | 0 | 13 | 0.7222 | 0.7222 | 0.4913 | 0.875 |
| frame | 2016-2019 | 57 | 47 | 0 | 47 | 0.8246 | 0.8246 | 0.7063 | 0.9018 |
| frame | 2020-2021 | 68 | 50 | 1 | 51 | 0.7353 | 0.75 | 0.6356 | 0.8376 |
| frame | 2022-2023 | 108 | 75 | 3 | 78 | 0.6944 | 0.7222 | 0.6312 | 0.7979 |
| frame | 2024-2024 | 57 | 46 | 2 | 48 | 0.807 | 0.8421 | 0.7264 | 0.9146 |
| frame | 2025-2025 | 92 | 67 | 5 | 72 | 0.7283 | 0.7826 | 0.6879 | 0.8546 |

## Beside the AI check of the first-round pilot

For each accepted unit: whether the second pass chose the first round's top candidate, and the AI check's verdict on that candidate (outputs_v2/l3_ror/pilot_ai_check/verdicts.csv). This is not the precision of the second pass; the blind judge of judge-items measures that.

| same_as_first_round_top_candidate | ai_check_verdict_on_top_candidate | units |
| --- | --- | --- |
| False | wrong_institution | 9 |
| True | correct | 3 |
| True | wrong_level | 1 |

Other tables: pass2_pilot_overall.csv, pass2_pilot_by_status.csv, pass2_pilot_by_why.csv, pass2_pilot_by_period.csv, pass2_pilot_by_country.csv, pass2_pilot_common_vs_rare.csv, pass2_pilot_by_segment_rank.csv, pass2_pilot_by_type.csv, pass2_pilot_by_risk.csv, pass2_pilot_combined.csv, pass2_pilot_vs_ai_check.csv.
