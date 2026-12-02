> The release keeps this report (decided at the freeze of the label tables). The 50 items marked below for a human check were not read by a person: the funding check was made by the checking model alone (plan deviations, row 5).

# L9 funder labels (rule l9-v2.1)

Written 2026-11-27T21:11:43+00:00 by scripts/revision/l9_funders.py, commit 1e0ccac412; production run; tree clean under scripts/revision, config, src. Rule fingerprint bf6e0923dbc0.

## Categories

| series | value | n | share | n_series |
|---|---|---|---|---|
| publication | US federal only | 2073 | 0.122 | 16952 |
| publication | US federal and other grants | 182 | 0.011 | 16952 |
| publication | non-US or international | 1925 | 0.114 | 16952 |
| publication | no grant recorded in PubMed | 12772 | 0.753 | 16952 |
| network | US federal only | 2024 | 0.120 | 16847 |
| network | US federal and other grants | 175 | 0.010 | 16847 |
| network | non-US or international | 1924 | 0.114 | 16847 |
| network | no grant recorded in PubMed | 12724 | 0.755 | 16847 |

Publication series: 4180 of 16952 publications have a grant recorded in PubMed; 182 US federal publications also carry another award (188 counted by entries, before the publisher's copies of an NIH award are merged with NLM's; 748 entries were merged); 16 in the non-US or international category carry an identified US non-federal grant (the category holds every grant-bearing publication without a US federal grant, US non-federal funders included); 2 have an NIH-format grant number but name no federal agency.

## Against the submitted rule (May cohort)

The submitted rule, re-run from the frozen grant entries, reproduces 16953 of 16953 submitted labels. 682 of 16953 publications change category. Of the 2939 the submitted rule labeled US federal, 675 are not US federal under the new rule (195 of 485 in 2025).

- US federal -> non-US or international: 675
- non-US or international -> US federal: 6
- non-US or international -> no grant recorded in PubMed: 1

Top reasons (each publication counted once, under its first reason):

| transition | reason | n_pubs_primary | n_pubs |
|---|---|---|---|
| US federal -> non-US or international | 'nci' only inside a longer word | 440 | 440 |
| US federal -> non-US or international | 'va' only inside a longer word | 190 | 260 |
| US federal -> non-US or international | 'nsf' only inside a longer word | 27 | 36 |
| US federal -> non-US or international | 'nih' only inside a longer word | 12 | 14 |
| US federal -> non-US or international | 'nida' only inside a longer word | 2 | 4 |
| US federal -> non-US or international | 'national science foundation' only inside a longer word | 2 | 2 |
| non-US or international -> US federal | agency named, missed by the submitted list: NIH | 2 | 2 |
| non-US or international -> US federal | agency named, missed by the submitted list: NLM | 2 | 2 |
| US federal -> non-US or international | 'national science foundation' as a word: identity check: foreign_qualifier | 1 | 3 |
| US federal -> non-US or international | 'national institutes of health' as a word: identity check: inside_us_nonfederal_name | 1 | 1 |
| non-US or international -> US federal | agency named, missed by the submitted list: HRSA | 1 | 1 |
| non-US or international -> US federal | agency named, missed by the submitted list: NIA | 1 | 1 |

## Grant field

13861 GR lines; 12132 distinct entries after 920 wrapped entries were joined back; 2 placeholders and 1 no-funding statements are not counted as grants. Entries by PubMed grant country class: us 7344, not recorded 3819, foreign 869, international 97.

Caution: grant_country.csv counts grant entries by PubMed's grant-country field, which NLM fills mainly for the funders it curates (most of them US agencies); a publisher-supplied grant has no country. It is not grant reporting by the publication's country (plan L9 and A10); that table needs the L8 country labels (a join on pmid with publication_funding.parquet).

Grant text in grant_entries.parquet and check_items.jsonl is kept as PubMed records it and can hold investigators' names; whether the public release keeps it is decided at L10.

## Check sample

200 of 4180 grant-bearing publications of the publication series (seed 20261231); 50 of them marked for the human check (seed 20261232). By category: US federal 104, non-US or international 96.
