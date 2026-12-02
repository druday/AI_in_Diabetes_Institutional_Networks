# The log of deviations from the revision plan

`plan_deviations.csv` lists every step in which the revision departed from the authors' revision
plan of 23–28 November 2026: what the plan said, what was done, why and when. The plan itself is
the authors' internal record and is not published; each row states the planned step (row 14 gives
its plan as that of row 13).

The log was written for manuscript version 11 (`manifest.json`: "Supplementary Data 12 of
manuscript v11"), so its cross-references use that draft's numbering. In the paper (version 13):

- "Supplementary Note 1" (row 7): that note was removed; the analysis with institutions with a
  ROR record only is reported in Table 4 and Supplementary Table 7.
- "Supplementary Note 4" (rows 27 and 29): that note was removed; the false merges and false splits
  are given in the note of Supplementary Table 10, and the method in the Methods.
- "Supplementary Table 9" (row 29): the match rates and correctness by route are in Supplementary
  Table 10.
- "s06" (row 7) is the sensitivity analysis with institutions with a ROR record only (Table 4).
- Step codes (L1–L10, A1–A13, s01–s12) are decoded in `outputs_v2/README.md`.
- Rows 2 and 25 record that the senior author had not reviewed the decisions when the log was
  written; the senior author receives the revised manuscript with this log.

Rows to note: 5 (only the institution check had a human reader), 10 (the corresponding author by
OpenAlex's flag), 22–24 (the practice rounds, the final validation and its single rater) and 26
(the institution check below its 95% target).
