# L3 local resolution: report

Written 2026-11-28T12:06:57+00:00. Units: 61,610.

## by route

| route | units | pubs |
|---|---|---|
| direct_id | 200 | 322 |
| first_round | 45254 | 50998 |
| local | 8175 | 8741 |
| not_identifiable | 839 | 901 |
| offline_ror | 7142 | 7814 |

## coverage

| basis | publications | at_least_one_unit_identified | all_units_identified |
|---|---|---|---|
| ROR only | 16948 | 0.958 | 0.6652 |
| ROR and local IDs | 16948 | 0.9978 | 0.9588 |

## settle

| source | settle_matches | units |
|---|---|---|
| agree |  | 15265 |
| settle | neither | 49 |
| settle | r1 | 417 |
| settle | r2 | 425 |

## common vs rare

| freq | direct_id | first_round | local | not_identifiable | offline_ror |
|---|---|---|---|---|---|
| common | 10 | 230 | 17 | 0 | 15 |
| rare | 190 | 45024 | 8158 | 839 | 7127 |

## by period

| period | direct_id | first_round | local | not_identifiable | offline_ror |
|---|---|---|---|---|---|
| 1988-2015 | 1 | 2488 | 404 | 53 | 466 |
| 2016-2019 | 4 | 7205 | 1247 | 137 | 1411 |
| 2020-2021 | 5 | 7910 | 1423 | 176 | 1365 |
| 2022-2023 | 15 | 11014 | 2027 | 185 | 1692 |
| 2024-2024 | 82 | 6675 | 1170 | 115 | 908 |
| 2025-2025 | 93 | 9962 | 1904 | 173 | 1300 |

## agreement of r1 and r2 (percent agreement, no kappa)

```
{
 "units": 16156,
 "agree": 15265,
 "agree_share": 0.9449,
 "same_identifiable": 16031,
 "both_not_identifiable": 733,
 "both_identifiable": 15298,
 "both_identifiable_agree": 14532,
 "both_identifiable_name_differs": 653,
 "both_identifiable_same_name_country_differs": 13,
 "both_identifiable_same_name_and_country_cities_differ": 100,
 "disagree": 891
}
```

## lookup outcomes (identifiable units)

| try1_status | try1_family_rule | try2_status | try2_family_rule | link_via | units |
|---|---|---|---|---|---|
| none |  |  |  |  | 7446 |
| hit |  |  |  | institution_name | 3276 |
| none |  | hit |  | known_official_name | 2086 |
| none |  | none |  |  | 386 |
| none |  |  |  | institution_name | 352 |
| acronym_name |  | hit |  | known_official_name | 308 |
| none | member_in_city | hit |  | known_official_name | 248 |
| inactive |  |  |  | institution_name | 233 |
| hit | city_equal |  |  | institution_name | 108 |
| acronym_name |  |  |  |  | 86 |
| none | member_in_city |  |  | institution_name | 69 |
| ambiguous |  |  |  | institution_name | 61 |
| none | no_member_in_city |  |  |  | 60 |
| ambiguous |  |  |  |  | 51 |
| none | no_member_in_city | hit |  | known_official_name | 46 |
| none |  | none |  | known_official_name | 45 |
| hit | member_in_city |  |  | institution_name | 42 |
| none |  | inactive |  | known_official_name | 37 |
| inactive |  |  |  |  | 36 |
| none | several_members_in_city | hit |  | known_official_name | 32 |
| none |  | hit |  | institution_name | 29 |
| hit | no_member_in_city |  |  |  | 28 |
| acronym_name |  | none |  |  | 28 |
| none |  | none |  | institution_name | 19 |
| no_country |  |  |  |  | 19 |
| none |  | hit |  | known_official_name_r2 | 18 |
| ambiguous | city_equal |  |  | institution_name | 17 |
| none | member_in_city | none |  | institution_name | 17 |
| none |  | none |  | known_official_name_r2 | 16 |
| none |  | none | city_equal | institution_name | 11 |
| none |  | none | member_in_city | institution_name | 11 |
| acronym_name |  | hit | city_equal | known_official_name | 11 |
| acronym_only |  | none |  |  | 10 |
| inactive | member_in_city |  |  | institution_name | 9 |
| acronym_name |  | none |  | known_official_name | 9 |
| none |  | hit | city_equal | known_official_name | 8 |
| none |  | ambiguous |  |  | 7 |
| acronym_only |  | hit |  | known_official_name | 7 |
| acronym_name |  | inactive |  | known_official_name | 5 |
| acronym_only |  |  |  |  | 4 |

## family-rule decisions

```
{
 "member_in_city": 400,
 "no_member_in_city": 145,
 "city_equal": 155,
 "several_members_in_city": 33
}
```

## how the offline ROR links were found, and their flags

```
{
 "found_by": {
  "exact": 6494,
  "folded": 431,
  "campus_in_city": 89,
  "by_city": 78,
  "city_suffix": 50
 },
 "link_flags": {
  "link_by_city": 90,
  "link_campus_in_city": 107,
  "link_system_stepped_aside": 1,
  "link_folded": 431,
  "link_city_suffix": 50,
  "link_via_known_name": 2883
 }
}
```

## merges

| tests | merge1_same | merge2_same | pairs |
|---|---|---|---|
| component | False | False | 182 |
| component | False | True | 2 |
| component | True | False | 1 |
| component | True | True | 40 |
| equal_without_spaces | False | False | 1 |
| equal_without_spaces | True | True | 29 |
| jaccard>=0.8 | False | False | 5 |
| jaccard>=0.8 | True | True | 4 |
| jaccard>=0.8|subset | False | False | 21 |
| jaccard>=0.8|subset | False | True | 3 |
| jaccard>=0.8|subset | True | True | 124 |
| jaccard>=0.8|subset|equal_without_spaces | False | False | 2 |
| jaccard>=0.8|subset|equal_without_spaces | True | True | 2 |
| subset | False | False | 166 |
| subset | False | True | 1 |
| subset | True | False | 1 |
| subset | True | True | 201 |

## known limits (validation.limitations)

- RM8: the same institution written in two languages (Universidad Miguel Hernández and Miguel Hernández University) is never a merge candidate pair, so such local keys stay split; most such institutions are in ROR and link through the readers' known official names or the folded retry.
- OD-7: a school or college the first round matched to its own ROR record (Icahn School of Medicine at Mount Sinai, Duke-NUS) is a university in the local route when the readers send it to its host (rule 4), so one school can be two network nodes across the routes (about 26 local-route units).
- OD-8: a multi-campus name with no city in the unit's text or answer gets no link (Ohio State University, SINTEF); the report counts these family_no_link units without a city (family_no_link_without_city).
- RB9: a multi-campus name the first round matched to its main or System record is a campus in the local route when the unit names that campus's city (the first round gave 30 "University of Colorado, Aurora" units the University of Colorado System; the local route gives such a unit CU Anschutz), so one name can be two network nodes across the routes; the report lists these records (cross_route_family).
- R3-F3: a one-word subject of a department's name split at its commas reads as a place when the text names no city ("University of New Hampshire, Department of Agriculture, Nutrition, and Food Systems" gives the shared name the key city Nutrition); 1 of 761 local units with a key city on the proxy (rule candidates as answers; a development count).
- R3-Q2: when a System record steps aside, the campus pick takes the one other campus record in the city even where ROR holds another institution of the name there that is no campus record by the family rule's place test ("University of Puerto Rico", San Juan, takes the Medical Sciences Campus; the Río Piedras campus, also in San Juan, adds a place that is not its ROR city; "University of Arkansas", Little Rock, takes UA Little Rock, not UAMS, "for Medical Sciences"); such links carry link_system_stepped_aside. The same pick is made when the reader names Río Piedras and the text names San Juan (no family member lies in Río Piedras, so the text's San Juan decides), and for "University of Puerto Rico San Juan" through the city-suffix retry; on the proxy no unit is affected (the one Río Piedras unit names no San Juan and gets no link).
- R3-Q4: the umlaut fold makes the names of two records of one country one in 3 pairs of the v2.16 dump (Roehm and Rohm, Germany; the DOEN Foundation and the DON foundation, Stichting Diabetes Onderzoek Nederland, twice); a name that reaches either record only through the folded retry gets no link (the one-record rule); their exact names still link.
- R3-Q3a: closed by revised_4.campus_word_rest_city. A rest left by removing only a closing "campus" or "branch" word has no removed city to lie in, and a generic rest held by one record in the country linked to it wherever it was ("Medical Branch", Galveston, unit u1b75788a4a81, took College Station Medical Center, 04663jx74, whose names include "Medical"; of the 89 text segments that end in Campus or Branch, 4 linked this way and 1, this one, was wrong). Such a generic rest now links only when its record lies in one of the unit's cities; a non-generic rest keeps the rule ("Monash University Malaysia Campus" takes Monash University Malaysia).
- R3-Q3b: a generic rest ("university" of "University of Prague", "general hospital" of "General Hospital Athens") goes through the campus pick of its family, which holds every record of the country that adds a place to it ("University of <place> ..."), so it takes the one such record in the city, which can be another institution: Athens gives KAT General Hospital of Attica (04prmqc97), Prague gives the University of New York in Prague (042hb4t21), Bengaluru the University of Liverpool Bengaluru, Thessaloniki the University of Macedonia, Durham (US) the University of New Hampshire, and Frankfurt am Main the European University Viadrina of Frankfurt (Oder), the city comparison reading both as Frankfurt. Of the unit texts only one writes such a form ("Aristoteleion University of Thessaloniki", which gets no link); on the proxy the 10 links of this kind are right (University of Torino 7, University of Genova 2, University of Essen 1, the University of Duisburg-Essen).

family_no_link units without a city (OD-8): 17

## records the local route passed over for a campus, held by first-round units (RB9)

| record | members | local_units | first_round_units |
|---|---|---|---|
| 00363z010 | 04gs6xd08 | 2 | 6 |
| 00gqase94 | 02n1cyj49|04r6zx259 | 3 | 1 |
| 00jc20583 | 02hh7en24|03wmf1y16 | 10 | 37 |
| 01kg8sb98 | 03eftgw80 | 14 | 28 |
| 01wjejq96 | 0160gc229 | 3 | 86 |
| 02495e989 | 02ygek028 | 3 | 11 |
| 02qp3tb03 | 03jp40720|03zzw1w08 | 2 | 224 |
| 033ztpr93 | 052r2q311 | 1 | 7 |
| 047426m28 | 02mpq6x41 | 3 | 37 |

## by country (top 30)

| country_code | direct_id | first_round | local | offline_ror | total |
|---|---|---|---|---|---|
| US | 16 | 11203 | 1524 | 2125 | 14868 |
| CN | 25 | 7668 | 1554 | 519 | 9766 |
| GB | 4 | 2563 | 248 | 362 | 3177 |
| IN | 20 | 1404 | 730 | 303 | 2457 |
| ES | 0 | 1357 | 415 | 427 | 2199 |
| AU | 17 | 1571 | 141 | 195 | 1924 |
| IT | 1 | 1143 | 438 | 291 | 1873 |
| DE | 5 | 1180 | 286 | 301 | 1772 |
| CA | 8 | 1389 | 79 | 167 | 1643 |
| KR | 4 | 1251 | 81 | 176 | 1512 |
| TW | 4 | 1036 | 115 | 142 | 1297 |
| FR | 2 | 584 | 240 | 355 | 1181 |
| JP | 10 | 917 | 117 | 129 | 1173 |
| NL | 0 | 670 | 97 | 123 | 890 |
| BR | 0 | 667 | 116 | 96 | 879 |
| IR | 37 | 758 | 49 | 24 | 868 |
| SA | 1 | 669 | 83 | 49 | 802 |
| SG | 9 | 601 | 59 | 90 | 759 |
| PT | 4 | 499 | 134 | 71 | 708 |
| DK | 0 | 530 | 42 | 76 | 648 |
| SE | 0 | 463 | 52 | 47 | 562 |
| CH | 2 | 315 | 67 | 76 | 460 |
| IL | 1 | 320 | 65 | 70 | 456 |
| MX | 6 | 321 | 68 | 60 | 455 |
| TR | 0 | 334 | 77 | 33 | 444 |
| HK | 0 | 393 | 31 | 11 | 435 |
| PK | 0 | 253 | 50 | 85 | 388 |
| GR | 0 | 260 | 65 | 20 | 345 |
| NO | 0 | 313 | 13 | 18 | 344 |
| PL | 0 | 257 | 56 | 24 | 337 |

