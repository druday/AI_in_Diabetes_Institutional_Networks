# Labeling and checking pages (sources)

The pages the raters used in the revision, copied on 28 Nov 2026 from the session scratchpad, where
they were built, so that they are kept with the code. Answers are not here: the answer stores were
copied, privately, to `data/labels_v2/page_stores_from_scratchpad_2026-11-28/` (git-ignored), and
the imported labels are in `data/labels_v2/`.

| Folder | Page |
|---|---|
| `gold_page/` | gold-standard rating page for rater A (template, script, codebook, built page, local test harness) |
| `gold_page_B/` | the same page as built for rater B |
| `settle_page/` | settlement of the gold-standard disagreements |
| `handcheck_page/` | hand check of units (L2) |
| `preprint_page/` | preprint pair check (builder and page) |
| `fresh_page/`, `fresh2_page/`, `final_page/` | rating pages of the practice and final labeling rounds |
| `audit_page/` | the first author's audit of the adjudicated labels (L6) |

Before any public copy: three files name the first author by given name (gold_page_B, settle_page,
fresh_page/build.py); replace it with "rater A", as `scripts/revision/assemble_supplements.py` does.
