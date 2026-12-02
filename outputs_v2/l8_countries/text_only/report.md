# L8 unit country labels: stage text_only

Parser: `src/ai_diabetology/geography_v2.py` (explicit names and aliases, no fuzzy matching; the rightmost place named is the site). Text only: the registry is not used; a preview, not a finding.

## Units

- Units: 61,610
- resolved: 61,168 (99.3%)
- ambiguous: 16 (0.0%)
- none: 426 (0.7%)
- source text: 60,766
- source text_city: 402
- source none: 442
- units naming two sites in different countries (multi_site): 29 (listed in multi_site.csv; the rightmost site is kept)
- sites settled only by a name's usual reading (decided defaults): 37 (London 7, Rome 6, Lebanon 6, Oxford 4, Manchester 4, Vienna 3, Melbourne 1, Dublin 1, Florence 1, Moscow 1, Sydney 1, Salamanca 1)

## Coverage, network-series publications

| | publications | with a country | every unit resolved | submitted parser, same units |
|---|---:|---:|---:|---:|
| 2016 | 423 | 99.5% | 98.1% | 74.7% |
| 2017 | 504 | 99.6% | 98.2% | 81.5% |
| 2018 | 621 | 99.7% | 96.6% | 80.8% |
| 2019 | 805 | 99.8% | 98.0% | 79.5% |
| 2020 | 1,171 | 99.7% | 98.1% | 83.0% |
| 2021 | 1,517 | 99.9% | 98.2% | 85.7% |
| 2022 | 1,819 | 99.9% | 98.4% | 86.9% |
| 2023 | 1,827 | 99.9% | 98.7% | 86.6% |
| 2024 | 2,266 | 99.9% | 98.6% | 87.7% |
| 2025 | 3,503 | 99.9% | 99.2% | 87.3% |
| 2016-2025 | 14,456 | 99.8% | 98.5% | 85.4% |
| all | 16,847 | 99.7% | 98.5% | 84.5% |

Target (plan L8, **proposed**): at least 97.0% of publications with a country. All years: 99.7% (met); 2016-2025: 99.8% (met). Years below: 1990, 1994, 1996, 1997, 1999, 2004. All years are in coverage_by_year.csv.

## Against the submitted parser (same units)

The submitted parser read raw strings; here both read the same cleaned units, so the e-mail fault is not in this comparison.

| movement | units | share |
|---|---:|---:|
| same | 48,166 | 78.2% |
| changed | 468 | 0.8% |
| gained | 12,534 | 20.3% |
| lost | 2 | 0.0% |
| none_in_both | 440 | 0.7% |

Largest changed pairs (submitted -> new):

| submitted | new | units | unit-publication pairs |
|---|---|---:|---:|
| none | US | 4,106 | 3,920 |
| none | GB | 2,277 | 2,561 |
| none | TW | 1,290 | 1,452 |
| none | CN | 1,238 | 1,249 |
| none | NL | 651 | 700 |
| none | KR | 478 | 525 |
| CN | HK | 271 | 335 |
| none | IN | 257 | 257 |
| none | ES | 220 | 195 |
| none | PT | 160 | 7 |
| none | RU | 155 | 160 |
| none | DE | 147 | 146 |
| none | BR | 144 | 87 |
| none | HK | 140 | 155 |
| none | CA | 116 | 101 |
| none | SA | 107 | 115 |
| none | PK | 97 | 104 |
| none | AU | 94 | 91 |
| none | IR | 87 | 86 |
| none | JP | 86 | 83 |
| none | TR | 78 | 79 |
| none | IT | 66 | 70 |
| GE | US | 65 | 70 |
| none | AE | 55 | 57 |
| PL | US | 37 | 45 |
