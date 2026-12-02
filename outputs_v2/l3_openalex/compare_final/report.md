# L3 OpenAlex cross-check: final

Written 2026-11-28T16:00:41+00:00 by scripts/revision/l3d_openalex.py, commit 57a729dbb8. Our institutions: data/labels_v2/ror/unit_institution_all.parquet (sha256 421d451ea6c8; recorded by outputs_v2/l3_local/assemble_manifest.json). OpenAlex: outputs_v2/l3_openalex/parse (filter key pmid). ROR hierarchy: data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip (v2.16).

Strings join within a publication: first on the normalized raw string (case, spacing, trailing punctuation and e-mail addresses ignored), then on L2's units of OpenAlex's string. OpenAlex's variants of one string (one join key) count once. Only strings and publications whose every unit is in our table are compared. ROR IDs only; local IDs are counted apart.

## Coverage

| measure | value |
| --- | --- |
| network_pmids | 16847 |
| publications_compared | 16526 |
| publications_oa_no_institutions | 297 |
| publications_not_found | 17 |
| publications_no_units | 7 |
| publications_compared_both_with_ror | 16081 |
| oa_strings | 79885 |
| oa_strings_tier_normalized | 54563 |
| oa_strings_tier_none | 21365 |
| oa_strings_tier_units | 3957 |
| oa_strings_joined_basis_exact | 58190 |
| oa_strings_joined_basis_inconsistent | 330 |
| oa_strings_compared | 58520 |
| oa_strings_compared_exact_basis | 58190 |
| oa_strings_with_variants | 6682 |
| oa_strings_with_unit_not_listed | 0 |
| ror_ids_ours_not_in_dump | 0 |
| ror_ids_theirs_not_in_dump | 0 |
| our_units_in_network_series | 59601 |
| our_units_listed_in_table | 59601 |
| table_units | 61610 |
| table_units_with_institution | 60771 |
| table_units_with_local_id | 8175 |
| table_route_first_round | 45254 |
| table_route_local | 8175 |
| table_route_offline_ror | 7142 |
| table_route_not_identifiable | 839 |
| table_route_direct_id | 200 |

## Per raw affiliation string

Exact basis only: OpenAlex's affiliations[] maps the string to its institutions, alike wherever it occurs. exact: the same ROR set; any_shared: at least one ROR ID shared; same_or_related: also a different institution above or below ours on OpenAlex's lineage or ROR's parent links, or our top-level parent; top_*: both sides rolled up to their top-level ROR parent. Rates among strings where both name a ROR institution; Wilson 95% intervals.

| group | strings | same | overlap | different | ours_only | theirs_only | neither | different_related | both | exact | exact_ci_low | exact_ci_high | any_shared | any_shared_ci_low | any_shared_ci_high | same_or_related | same_or_related_ci_low | same_or_related_ci_high | both_top | top_exact | top_exact_ci_low | top_exact_ci_high | top_any_shared | top_any_shared_ci_low | top_any_shared_ci_high | theirs_only_ours_local | theirs_only_ours_none | with_oa_variants | inconsistent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| all | 58190 | 39194 | 9689 | 1093 | 404 | 3348 | 4462 | 450 | 49976 | 0.7843 | 0.7806 | 0.7878 | 0.9781 | 0.9768 | 0.9794 | 0.9871 | 0.9861 | 0.9881 | 49976 | 0.8464 | 0.8432 | 0.8495 | 0.9877 | 0.9867 | 0.9886 | 3250 | 98 | 5685 | 0 |

### By how OpenAlex maps the string (all compared strings)

authorship: no affiliations[], the authorship's only string; authorship_ambiguous: no affiliations[], several strings each given all the authorship's institutions; inconsistent: mapped differently in two authorships or variants; mixed: several kinds. Unmapped strings are not compared.

| group | strings | same | overlap | different | ours_only | theirs_only | neither | different_related | both | exact | exact_ci_low | exact_ci_high | any_shared | any_shared_ci_low | any_shared_ci_high | same_or_related | same_or_related_ci_low | same_or_related_ci_high | both_top | top_exact | top_exact_ci_low | top_exact_ci_high | top_any_shared | top_any_shared_ci_low | top_any_shared_ci_high | theirs_only_ours_local | theirs_only_ours_none | with_oa_variants | inconsistent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| exact | 58190 | 39194 | 9689 | 1093 | 404 | 3348 | 4462 | 450 | 49976 | 0.7843 | 0.7806 | 0.7878 | 0.9781 | 0.9768 | 0.9794 | 0.9871 | 0.9861 | 0.9881 | 49976 | 0.8464 | 0.8432 | 0.8495 | 0.9877 | 0.9867 | 0.9886 | 3250 | 98 | 5685 | 0 |
| inconsistent | 330 | 13 | 233 | 12 | 0 | 72 | 0 | 1 | 258 | 0.0504 | 0.0297 | 0.0843 | 0.9535 | 0.9205 | 0.9732 | 0.9574 | 0.9253 | 0.976 | 258 | 0.3256 | 0.2713 | 0.385 | 0.9612 | 0.9301 | 0.9788 | 62 | 10 | 330 | 330 |

### By route

| group | strings | same | overlap | different | ours_only | theirs_only | neither | different_related | both | exact | exact_ci_low | exact_ci_high | any_shared | any_shared_ci_low | any_shared_ci_high | same_or_related | same_or_related_ci_low | same_or_related_ci_high | both_top | top_exact | top_exact_ci_low | top_exact_ci_high | top_any_shared | top_any_shared_ci_low | top_any_shared_ci_high | theirs_only_ours_local | theirs_only_ours_none | with_oa_variants | inconsistent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| direct_id | 254 | 206 | 36 | 5 | 7 | 0 | 0 | 1 | 247 | 0.834 | 0.7826 | 0.8752 | 0.9798 | 0.9535 | 0.9913 | 0.9838 | 0.9591 | 0.9937 | 247 | 0.8988 | 0.8549 | 0.9305 | 0.9838 | 0.9591 | 0.9937 | 0 | 0 | 14 | 0 |
| first_round | 43109 | 33590 | 8418 | 859 | 242 | 0 | 0 | 269 | 42867 | 0.7836 | 0.7797 | 0.7875 | 0.98 | 0.9786 | 0.9812 | 0.9862 | 0.9851 | 0.9873 | 42867 | 0.8427 | 0.8392 | 0.8461 | 0.9869 | 0.9858 | 0.9879 | 0 | 0 | 4500 | 0 |
| local | 7091 | 0 | 0 | 0 | 0 | 3249 | 3842 | 0 | 0 | nan | nan | nan | nan | nan | nan | nan | nan | nan | 0 | nan | nan | nan | nan | nan | nan | 3249 | 0 | 485 | 0 |
| mixed | 757 | 414 | 331 | 8 | 3 | 1 | 0 | 3 | 753 | 0.5498 | 0.5141 | 0.585 | 0.9894 | 0.9792 | 0.9946 | 0.9934 | 0.9846 | 0.9972 | 753 | 0.6388 | 0.6038 | 0.6723 | 0.9907 | 0.9809 | 0.9955 | 1 | 0 | 69 | 0 |
| not_identifiable | 718 | 0 | 0 | 0 | 0 | 98 | 620 | 0 | 0 | nan | nan | nan | nan | nan | nan | nan | nan | nan | 0 | nan | nan | nan | nan | nan | nan | 0 | 98 | 57 | 0 |
| offline_ror | 6261 | 4984 | 904 | 221 | 152 | 0 | 0 | 177 | 6109 | 0.8158 | 0.8059 | 0.8254 | 0.9638 | 0.9588 | 0.9682 | 0.9928 | 0.9903 | 0.9946 | 6109 | 0.8957 | 0.8878 | 0.9031 | 0.9931 | 0.9907 | 0.9949 | 0 | 0 | 560 | 0 |

### By period

| group | strings | same | overlap | different | ours_only | theirs_only | neither | different_related | both | exact | exact_ci_low | exact_ci_high | any_shared | any_shared_ci_low | any_shared_ci_high | same_or_related | same_or_related_ci_low | same_or_related_ci_high | both_top | top_exact | top_exact_ci_low | top_exact_ci_high | top_any_shared | top_any_shared_ci_low | top_any_shared_ci_high | theirs_only_ours_local | theirs_only_ours_none | with_oa_variants | inconsistent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1988-2015 | 2849 | 1947 | 447 | 67 | 25 | 188 | 175 | 43 | 2461 | 0.7911 | 0.7746 | 0.8067 | 0.9728 | 0.9656 | 0.9785 | 0.9902 | 0.9855 | 0.9934 | 2461 | 0.8659 | 0.8519 | 0.8788 | 0.9902 | 0.9855 | 0.9934 | 178 | 10 | 432 | 0 |
| 2016-2019 | 7887 | 5496 | 1257 | 145 | 50 | 388 | 551 | 74 | 6898 | 0.7968 | 0.7871 | 0.8061 | 0.979 | 0.9753 | 0.9821 | 0.9897 | 0.987 | 0.9918 | 6898 | 0.8616 | 0.8532 | 0.8695 | 0.9901 | 0.9875 | 0.9922 | 380 | 8 | 739 | 0 |
| 2020-2021 | 10550 | 7209 | 1701 | 164 | 63 | 582 | 831 | 77 | 9074 | 0.7945 | 0.786 | 0.8027 | 0.9819 | 0.979 | 0.9845 | 0.9904 | 0.9882 | 0.9922 | 9074 | 0.8552 | 0.8478 | 0.8623 | 0.9907 | 0.9886 | 0.9925 | 560 | 22 | 903 | 0 |
| 2022-2023 | 14817 | 9992 | 2441 | 260 | 106 | 913 | 1105 | 108 | 12693 | 0.7872 | 0.78 | 0.7942 | 0.9795 | 0.9769 | 0.9818 | 0.988 | 0.986 | 0.9898 | 12693 | 0.8518 | 0.8455 | 0.8579 | 0.9889 | 0.9869 | 0.9906 | 887 | 26 | 1228 | 0 |
| 2024-2024 | 9081 | 6027 | 1600 | 194 | 64 | 500 | 696 | 73 | 7821 | 0.7706 | 0.7612 | 0.7798 | 0.9752 | 0.9715 | 0.9784 | 0.9845 | 0.9815 | 0.987 | 7821 | 0.8343 | 0.8259 | 0.8424 | 0.9854 | 0.9825 | 0.9879 | 486 | 14 | 969 | 0 |
| 2025-2025 | 13006 | 8523 | 2243 | 263 | 96 | 777 | 1104 | 75 | 11029 | 0.7728 | 0.7649 | 0.7805 | 0.9762 | 0.9731 | 0.9788 | 0.983 | 0.9804 | 0.9852 | 11029 | 0.8275 | 0.8204 | 0.8345 | 0.9834 | 0.9808 | 0.9856 | 759 | 18 | 1414 | 0 |

## Per publication (ROR institution sets)

both_with_ror, the agreement figure: compared publications where both sides name a ROR institution. all_compared adds those where one side names none (Jaccard 0). A work OpenAlex lists without any institution is coverage (status oa_no_institutions), not compared. *_top: both sides rolled up to their top-level ROR parent (a local ID of ours with a ROR top-level parent rolls up to it).

| group | set | publications | with_ror_either_side | shared | ours_only | theirs_only | micro_jaccard | mean_jaccard | median_jaccard | identical_sets | identical_share | shared_top | ours_only_top | theirs_only_top | micro_jaccard_top | mean_jaccard_top | median_jaccard_top | mean_ours_ror | mean_theirs_ror | ours_local | ours_local_rolled_up | theirs_without_ror |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| all | both_with_ror | 16081 | 16081 | 41511 | 1377 | 17487 | 0.6876 | 0.7653 | 0.8 | 7417 | 0.4612 | 40948 | 903 | 13151 | 0.7445 | 0.8115 | 1.0 | 2.667 | 3.669 | 6992 | 0 | 0 |
| all | all_compared | 16526 | 16526 | 41511 | 1377 | 18321 | 0.6782 | 0.7447 | 0.8 | 7417 | 0.4488 | 40948 | 903 | 13936 | 0.734 | 0.7897 | 1.0 | 2.595 | 3.62 | 7547 | 0 | 0 |

| group | set | publications | with_ror_either_side | shared | ours_only | theirs_only | micro_jaccard | mean_jaccard | median_jaccard | identical_sets | identical_share | shared_top | ours_only_top | theirs_only_top | micro_jaccard_top | mean_jaccard_top | median_jaccard_top | mean_ours_ror | mean_theirs_ror | ours_local | ours_local_rolled_up | theirs_without_ror |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1988-2015 | both_with_ror | 2120 | 2120 | 2611 | 106 | 3022 | 0.455 | 0.6258 | 0.5 | 831 | 0.392 | 2624 | 60 | 2476 | 0.5085 | 0.6691 | 0.5 | 1.282 | 2.657 | 169 | 0 | 0 |
| 1988-2015 | all_compared | 2315 | 2315 | 2611 | 106 | 3519 | 0.4187 | 0.573 | 0.5 | 831 | 0.359 | 2624 | 60 | 2937 | 0.4668 | 0.6127 | 0.5 | 1.174 | 2.648 | 350 | 0 | 0 |
| 2016-2019 | both_with_ror | 2283 | 2283 | 5716 | 205 | 2053 | 0.7168 | 0.7875 | 0.8824 | 1133 | 0.4963 | 5649 | 120 | 1459 | 0.7815 | 0.8419 | 1.0 | 2.594 | 3.403 | 883 | 0 | 0 |
| 2016-2019 | all_compared | 2318 | 2318 | 5716 | 205 | 2101 | 0.7125 | 0.7756 | 0.8571 | 1133 | 0.4888 | 5649 | 120 | 1504 | 0.7767 | 0.8292 | 1.0 | 2.554 | 3.372 | 934 | 0 | 0 |
| 2020-2021 | both_with_ror | 2613 | 2613 | 7527 | 218 | 2651 | 0.724 | 0.7985 | 0.875 | 1278 | 0.4891 | 7398 | 137 | 1915 | 0.7829 | 0.8466 | 1.0 | 2.964 | 3.895 | 1298 | 0 | 0 |
| 2020-2021 | all_compared | 2653 | 2653 | 7527 | 218 | 2707 | 0.7201 | 0.7865 | 0.8571 | 1278 | 0.4817 | 7398 | 137 | 1969 | 0.7784 | 0.8338 | 1.0 | 2.919 | 3.858 | 1361 | 0 | 0 |
| 2022-2023 | both_with_ror | 3532 | 3532 | 10174 | 317 | 3731 | 0.7154 | 0.7846 | 0.8 | 1616 | 0.4575 | 10019 | 208 | 2735 | 0.773 | 0.8328 | 1.0 | 2.97 | 3.937 | 1885 | 0 | 0 |
| 2022-2023 | all_compared | 3593 | 3593 | 10174 | 317 | 3814 | 0.7112 | 0.7713 | 0.8 | 1616 | 0.4498 | 10019 | 208 | 2813 | 0.7683 | 0.8187 | 1.0 | 2.92 | 3.893 | 1973 | 0 | 0 |
| 2024-2024 | both_with_ror | 2189 | 2189 | 6190 | 220 | 2858 | 0.6679 | 0.7777 | 0.8 | 993 | 0.4536 | 6096 | 153 | 2162 | 0.7248 | 0.8246 | 1.0 | 2.928 | 4.133 | 1070 | 0 | 0 |
| 2024-2024 | all_compared | 2224 | 2224 | 6190 | 220 | 2903 | 0.6647 | 0.7654 | 0.8 | 993 | 0.4465 | 6096 | 153 | 2206 | 0.721 | 0.8116 | 1.0 | 2.882 | 4.089 | 1119 | 0 | 0 |
| 2025-2025 | both_with_ror | 3344 | 3344 | 9293 | 311 | 3172 | 0.7274 | 0.7839 | 0.8182 | 1566 | 0.4683 | 9162 | 225 | 2404 | 0.777 | 0.8227 | 1.0 | 2.872 | 3.728 | 1687 | 0 | 0 |
| 2025-2025 | all_compared | 3423 | 3423 | 9293 | 311 | 3277 | 0.7215 | 0.7658 | 0.8 | 1566 | 0.4575 | 9162 | 225 | 2507 | 0.7703 | 0.8037 | 1.0 | 2.806 | 3.672 | 1810 | 0 | 0 |

## Institution-publication pairs by route

| group | pairs | shared | ours_only | theirs_only | micro_jaccard | ours_confirmed | ours_confirmed_ci_low | ours_confirmed_ci_high | theirs_confirmed | theirs_confirmed_ci_low | theirs_confirmed_ci_high | ours_local |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| (OpenAlex only) | 18321 | 0 | 0 | 18321 | 0.0 | nan | nan | nan | 0.0 | 0.0 | 0.0002 | 0 |
| direct_id | 184 | 178 | 6 | 0 | 0.9674 | 0.9674 | 0.9307 | 0.985 | 1.0 | 0.9789 | 1.0 | 0 |
| first_round | 36334 | 35323 | 1011 | 0 | 0.9722 | 0.9722 | 0.9704 | 0.9738 | 1.0 | 0.9999 | 1.0 | 0 |
| local | 7547 | 0 | 0 | 0 | nan | nan | nan | nan | nan | nan | nan | 7547 |
| mixed | 623 | 623 | 0 | 0 | 1.0 | 1.0 | 0.9939 | 1.0 | 1.0 | 0.9939 | 1.0 | 0 |
| offline_ror | 5747 | 5387 | 360 | 0 | 0.9374 | 0.9374 | 0.9308 | 0.9433 | 1.0 | 0.9993 | 1.0 | 0 |

## By country (20 largest)

| group | pairs | shared | ours_only | theirs_only | micro_jaccard | ours_confirmed | ours_confirmed_ci_low | ours_confirmed_ci_high | theirs_confirmed | theirs_confirmed_ci_low | theirs_confirmed_ci_high | ours_local |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| US | 16039 | 9810 | 420 | 4365 | 0.6721 | 0.9589 | 0.9549 | 0.9626 | 0.6921 | 0.6844 | 0.6996 | 1444 |
| CN | 11027 | 6346 | 218 | 3084 | 0.6578 | 0.9668 | 0.9622 | 0.9709 | 0.673 | 0.6634 | 0.6824 | 1379 |
| GB | 4248 | 2639 | 76 | 1295 | 0.6581 | 0.972 | 0.9651 | 0.9776 | 0.6708 | 0.656 | 0.6853 | 238 |
| ES | 2851 | 1495 | 53 | 912 | 0.6077 | 0.9658 | 0.9555 | 0.9737 | 0.6211 | 0.6015 | 0.6403 | 391 |
| IN | 2702 | 1453 | 101 | 522 | 0.6999 | 0.935 | 0.9216 | 0.9462 | 0.7357 | 0.7158 | 0.7547 | 626 |
| FR | 2360 | 767 | 67 | 1284 | 0.3621 | 0.9197 | 0.8992 | 0.9362 | 0.374 | 0.3533 | 0.3951 | 242 |
| IT | 2314 | 1218 | 56 | 626 | 0.6411 | 0.956 | 0.9433 | 0.966 | 0.6605 | 0.6386 | 0.6818 | 414 |
| AU | 2247 | 1486 | 58 | 574 | 0.7016 | 0.9624 | 0.9517 | 0.9708 | 0.7214 | 0.7016 | 0.7403 | 129 |
| DE | 2155 | 1235 | 39 | 584 | 0.6647 | 0.9694 | 0.9584 | 0.9775 | 0.6789 | 0.6571 | 0.7 | 297 |
| CA | 1854 | 1199 | 30 | 547 | 0.6751 | 0.9756 | 0.9654 | 0.9828 | 0.6867 | 0.6646 | 0.708 | 78 |
| KR | 1485 | 1011 | 9 | 384 | 0.7201 | 0.9912 | 0.9833 | 0.9954 | 0.7247 | 0.7007 | 0.7475 | 81 |
| SG | 1228 | 764 | 2 | 395 | 0.6581 | 0.9974 | 0.9905 | 0.9993 | 0.6592 | 0.6314 | 0.6859 | 67 |
| TW | 1199 | 803 | 23 | 273 | 0.7307 | 0.9722 | 0.9586 | 0.9814 | 0.7463 | 0.7194 | 0.7714 | 100 |
| JP | 1150 | 784 | 34 | 228 | 0.7495 | 0.9584 | 0.9425 | 0.9701 | 0.7747 | 0.748 | 0.7994 | 104 |
| NL | 1035 | 620 | 6 | 318 | 0.6568 | 0.9904 | 0.9792 | 0.9956 | 0.661 | 0.6301 | 0.6906 | 91 |
| DK | 973 | 655 | 24 | 246 | 0.7081 | 0.9647 | 0.9479 | 0.9761 | 0.727 | 0.697 | 0.7551 | 48 |
| IR | 873 | 602 | 16 | 216 | 0.7218 | 0.9741 | 0.9584 | 0.984 | 0.7359 | 0.7047 | 0.765 | 39 |
| SA | 746 | 602 | 5 | 69 | 0.8905 | 0.9918 | 0.9809 | 0.9965 | 0.8972 | 0.8719 | 0.9179 | 70 |
| BR | 729 | 520 | 11 | 104 | 0.8189 | 0.9793 | 0.9633 | 0.9884 | 0.8333 | 0.8021 | 0.8605 | 94 |
| SE | 664 | 467 | 5 | 134 | 0.7706 | 0.9894 | 0.9754 | 0.9955 | 0.777 | 0.7421 | 0.8085 | 58 |

Units with a local ID where OpenAlex names a ROR institution (exact basis): 2982; units without an institution where it does: 91 (local_vs_ror.csv, unmatched_vs_ror.csv).
