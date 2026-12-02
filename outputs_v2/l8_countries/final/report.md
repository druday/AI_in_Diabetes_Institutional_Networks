# L8 unit country labels: stage final

Parser: `src/ai_diabetology/geography_v2.py` (explicit names and aliases, no fuzzy matching; the rightmost place named is the site). Final: plan L8's rule with the registry country.

## Units

- Units: 61,610
- resolved: 61,449 (99.7%)
- ambiguous: 3 (0.0%)
- none: 158 (0.3%)
- source text: 60,766
- source text_city: 15
- source registry: 668
- source none: 161
- conflicts flagged: 131 (listed in conflicts.csv)
- units naming two sites in different countries (multi_site): 29 (listed in multi_site.csv; the rightmost site is kept)
- sites settled only by a name's usual reading (decided defaults): 37 (London 7, Rome 6, Lebanon 6, Oxford 4, Manchester 4, Vienna 3, Melbourne 1, Dublin 1, Florence 1, Moscow 1, Sydney 1, Salamanca 1)

## Coverage, network-series publications

| | publications | with a country | every unit resolved | submitted parser, same units |
|---|---:|---:|---:|---:|
| 2016 | 423 | 99.5% | 98.8% | 74.7% |
| 2017 | 504 | 99.8% | 99.0% | 81.5% |
| 2018 | 621 | 100.0% | 97.9% | 80.8% |
| 2019 | 805 | 100.0% | 99.1% | 79.5% |
| 2020 | 1,171 | 100.0% | 98.9% | 83.0% |
| 2021 | 1,517 | 100.0% | 99.0% | 85.7% |
| 2022 | 1,819 | 100.0% | 99.2% | 86.9% |
| 2023 | 1,827 | 100.0% | 99.4% | 86.6% |
| 2024 | 2,266 | 100.0% | 99.5% | 87.7% |
| 2025 | 3,503 | 100.0% | 99.6% | 87.3% |
| 2016-2025 | 14,456 | 100.0% | 99.3% | 85.4% |
| all | 16,847 | 99.9% | 99.3% | 84.5% |

Target (plan L8, **proposed**): at least 97.0% of publications with a country. All years: 99.9% (met); 2016-2025: 100.0% (met). Years below: 1997, 2004. All years are in coverage_by_year.csv.

## Against the submitted parser (same units)

The submitted parser read raw strings; here both read the same cleaned units, so the e-mail fault is not in this comparison.

| movement | units | share |
|---|---:|---:|
| same | 48,167 | 78.2% |
| changed | 468 | 0.8% |
| gained | 12,814 | 20.8% |
| lost | 1 | 0.0% |
| none_in_both | 160 | 0.3% |

Largest changed pairs (submitted -> new):

| submitted | new | units | unit-publication pairs |
|---|---|---:|---:|
| none | US | 4,222 | 4,016 |
| none | GB | 2,287 | 2,571 |
| none | TW | 1,300 | 1,462 |
| none | CN | 1,244 | 1,255 |
| none | NL | 654 | 703 |
| none | KR | 479 | 526 |
| CN | HK | 271 | 335 |
| none | IN | 258 | 258 |
| none | ES | 233 | 208 |
| none | RU | 167 | 176 |
| none | PT | 161 | 8 |
| none | DE | 154 | 153 |
| none | BR | 146 | 89 |
| none | HK | 141 | 156 |
| none | CA | 121 | 105 |
| none | SA | 111 | 119 |
| none | AU | 97 | 94 |
| none | JP | 97 | 94 |
| none | PK | 97 | 104 |
| none | IR | 88 | 87 |
| none | TR | 81 | 82 |
| none | IT | 76 | 80 |
| GE | US | 65 | 70 |
| none | AE | 55 | 57 |
| PL | US | 37 | 45 |
