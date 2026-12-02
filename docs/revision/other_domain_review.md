> **Historical record (23 Nov 2026):** the audit that led to codebook version 2. Counts are those of that day (the final frame has 61,610 listed units). `TASKS.md` and the plan steps named below are the authors' internal records and are not published. A given name in decision notes is the first author's.

# T0. Does the domain codebook need new domains?

*23 November 2026. Answers task T0 in `TASKS.md`. Script: `scripts/revision/t0_codebook_audit.py`. Outputs: `outputs_v2/t0_codebook_audit/`. The proposal it leads to is `codebook_v2_draft.md`.*

**Answer: yes.** The 13-domain codebook leaves about a quarter of all affiliation strings without a home, and that silence caused most of the May 2026 failures as well as the inconsistent labels. Ten new domains are proposed, one existing domain is narrowed, and "Other" is redefined. Uday asked for this on 23 November 2026, accepting that the gold standard is labeled again on a smaller sample. That reverses the plan's L4 choice to keep the 13 labels.

## Method

Every one of the 67,973 strings, including the 19,250 that failed in May, was cleaned into a labeling unit (61,488 units after removing e-mail addresses, Ringgold tags, footnote markers and HTML entities). The script then takes the first affiliation in the string, splits it at commas, and finds the most specific segment that names a field: laboratory or unit, then division, department, school or institute, then organization. It tags that segment with one of 63 keyword families, or, when no field is named, with an organization type. Each family was then compared with how the May run labeled it.

The tagger is a sizing device, not a labeler. A first hand check of 200 random units found 176 correct (88%). Fixes for the error patterns found there (HTML entities, non-English hospital names, "Brain Korea 21" read as neuroscience, clinical research centers named for a specialty) were then checked on a fresh random sample of 100 units, which the fixes had not seen: 89 correct. The remaining errors are mostly companies and foreign-language names the keywords miss (`tagger_check_sample.csv`, `tagger_check_fresh100.csv`).

## Findings

**1. Silence in the codebook predicts failure.** The May requests failed for 10.7% of strings whose type v1 names, 52.9% of strings whose type it does not name, and 41.7% of strings that name an organization but no unit (`may_failure_by_codebook_coverage.csv`). That matches the cause already found: the model reasoned longer when the codebook gave no answer, and the 160-token limit cut it off. Re-running v1 would therefore leave the hardest strings to the least guidance.

**2. General Clinical Medicine was mostly not general medicine.** Of the 11,114 strings the May run put there, 23.7% name internal, general or primary care medicine. 47.0% name only a hospital, health system or medical school; 12.8% surgery, anesthesia or critical care; 5.8% imaging or laboratory medicine; 4.0% another specialty (`may_label_to_v2_draft.csv`). The submitted claim that clinical medicine is the principal hub rests on this label.

**3. The unnamed types are large, and were labeled inconsistently.** Shares are of the 14,560 publications of 2016–2025 with at least one unit of the type (`family_summary.csv`, `v2_draft_domain_sizes.csv`).

| Unit type v1 does not name | Units | % pubs 2016–25 | How the May run labeled it | Failed in May |
| --- | --- | --- | --- | --- |
| Hospital, medical school, university or institute with no unit | 13,405 | 47.8% | Clinical 62%, Technical 12%, PH 8% | 41.9% |
| Basic and life sciences | 3,238 | 14.1% | Other 39%, Technical 20%, Clinical 12% | 69.4% |
| Surgery, anesthesia, emergency and critical care | 2,392 | 10.3% | Clinical 89% | 40.8% |
| Other medical specialties (oncology, gastroenterology, pulmonary, infectious diseases, rheumatology, dermatology, dentistry) | 2,223 | 9.3% | Clinical 57%, Other 23%, PH 11% | 67.9% |
| Pharmacy and pharmacology | 1,469 | 6.5% | Other 36%, Clinical 31%, Industry 21% | 76.4% |
| Diagnostic imaging and laboratory medicine | 1,356 | 6.3% | Clinical 83%, Technical 10% | 49.3% |
| Statistics and biostatistics | 810 | 5.2% | Technical 67%, PH 32% | 23.4% |
| Health services, policy, management and economics | 781 | 4.8% | PH 92% | 30.2% |
| Traditional and integrative medicine | 513 | 2.4% | Clinical 55%, Other 35% | 59.6% |
| Clinical and translational research units | 364 | 2.4% | Clinical 60%, PH 17% | 48.2% |

**4. "Other" held several distinct fields.** The 1,660 strings the model itself put in Other were 27.7% business, social sciences and other non-health fields, 26.1% basic and life sciences, 19.4% organizations with no unit, 10.6% medical specialties (mostly dentistry), 8.3% pharmacy and 4.9% traditional medicine.

**5. The expert's blanks are the same types.** Of the 27 gold-standard strings the expert left blank, 19 fall in domains v1 lacked: 6 name no unit, 4 are surgery, 4 other specialties, 2 basic sciences, and one each traditional medicine, imaging or laboratory medicine, and pharmacy (`gold100_v2_draft_mapping.csv`).

## Recommendation

Adopt codebook version 2 (`codebook_v2_draft.md`): 22 domains plus "Unit not specified", with "Unclassified" kept as a procedural status.

- **New domains:** Biomedical & Health Informatics and Statistics & Biostatistics (both split from Technical), Surgery, Anesthesia & Critical Care, Other Medical Specialties, Diagnostic Imaging & Laboratory Medicine, Pharmacy & Pharmacology, Basic & Life Sciences, Traditional & Integrative Medicine, Clinical & Translational Research (the last two kept by Uday on 23 November 2026), and Unit Not Specified.
- **Narrowed:** General & Internal Medicine, Primary Care.
- **Redefined:** Other Fields, now defined by what it holds.
- **Types handled by a rule instead of a domain**, because v1 already labeled them consistently, they are small (under 1% of publications), or they sit naturally inside an existing domain (geriatric medicine is general medicine of older adults; clinical immunology is a medical specialty):

| Type | Units | % pubs | May label | Rule in v2 |
| --- | --- | --- | --- | --- |
| Health services, policy, economics | 781 | 4.8% | PH 92% | Inside Public Health, Epidemiology & Health Services, named in its scope |
| Mathematics and physics | 493 | 3.1% | Technical 93% | Computing, AI & Engineering |
| Geriatrics and ageing | 357 | 2.1% | Clinical 68% | General & Internal Medicine, Primary Care |
| Bioinformatics, computational biology | 261 | 1.5% | Technical 99% | Biomedical & Health Informatics |
| Dentistry and oral health | 311 | 1.3% | Other 80% | Other Medical Specialties |
| Immunology, allergy, rheumatology | 241 | 1.0% | Clinical 58% | Clinical services: Other Medical Specialties; academic departments: Basic & Life Sciences |
| Veterinary and agricultural sciences | 102 | 0.6% | Other 60% | Other Fields |
| Libraries | 66 | 0.4% | Other 54% | Other Fields |
| Medical education | 51 | 0.4% | Clinical 96% | General & Internal Medicine, Primary Care |
| Podiatry, diabetic foot, wound care | 54 | 0.3% | Clinical 75% | Diabetes Complications Specialties |
| Diabetes nonprofits and societies | 39 | 0.3% | Endocrinology 94% | Endocrinology, Diabetes & Metabolism |

## What it costs

- **Gold standard.** The 100-string set was labeled under v1. It stays as the v1 anchor, scored through the crosswalk, and a new set of about 250 units (at least 10 per domain) is labeled under v2 by two raters. That replaces the plan's 500-unit extension (L7c).
- **Comparability with the submitted paper.** More domains raise the share of publications spanning three or more of them: 32.7% of 2016–2025 publications under the draft v2 domains against 22.1% with the May labels (`publication_domain_coverage_2016_2025.csv`). Levels are therefore not comparable across codebooks. The crosswalk to v1 is pre-specified as a sensitivity analysis.
- **Labeling.** 23 choices instead of 13. The rules in the draft keep most decisions mechanical, but the boundaries between the clinical domains (V08–V11), between V02 and V01, and between V20, V17 and V10 need the clinical co-authors' review.

## Decision recorded

Uday, 23 November 2026: the domain labels, and any other annotation the revision needs, will be produced in Claude Code sessions instead of through the OpenAI API. This changes plan steps L5 and L6, which assume a pinned OpenAI snapshot and API settings; they need rewriting before labeling starts (see `TASKS.md`).
