> **Historical record: codebook version 2.0 (24 Nov 2026), superseded.** The paper uses version 2.1 (`config/prompts/codebook_v2_1_prompt.md`, Supplementary Data 2), refined from this draft by the changes in `codebook_v2_1_changes.md`; for example, obstetrics and gynecology moved from V07 to V10. Statements below about sign-off, gates and the contents of the Supplementary Materials describe the plan of that day; the crosswalk to the 13 earlier labels is `config/crosswalk_v2_to_v1.yaml`. Files named below outside this repository are the authors' internal records. A given name in decision notes is the first author's.

# Domain codebook, version 2 (draft for sign-off)

*Status: decisions settled by Uday on 24 November 2026 and sent to the co-authors as final unless they suggest changes (Section 7). Prof. Jiang's gate before the full run still applies (plan Section 5). Evidence: `docs/revision/other_domain_review.md`. Numbers: `outputs_v2/t0_codebook_audit/`, produced by `scripts/revision/t0_codebook_audit.py`.*

Version 2 was revised during the revision of the manuscript. Version 1 (the 13 labels used for the submitted analysis, May 2026) stays in the Supplementary Materials unchanged, beside version 2, a table of the changes with their reasons, and a crosswalk from v2 to v1.

## 1. Why the codebook changes

The v1 codebook named some unit types and was silent on others. The silence cost us twice: in consistency and in failed requests.

| Evidence (all 67,973 strings of the submitted analysis) | Number |
| --- | --- |
| May 2026 failure rate, unit types v1 names (35,702 strings) | 10.7% |
| May 2026 failure rate, unit types v1 does not name (17,652 strings) | 52.9% |
| May 2026 failure rate, strings naming an organization but no unit (14,619 strings) | 41.7% |
| Share of v1 "General Clinical Medicine" strings that name general, internal or primary care medicine | 23.7% |
| Share of v1 "General Clinical Medicine" strings that name no unit at all (hospital, medical school) | 47.0% |
| Share that are surgery, anesthesia or critical care / imaging or laboratory / other specialties | 12.8% / 5.8% / 4.0% |
| Gold-standard strings the expert left blank that fall in a domain v1 lacked (V09–V12, V17, V20, V23) | 19 of 27 |

Five problems follow from this:

1. **Common unit types had no home.** Basic and life sciences (14.1% of 2016–2025 publications), pharmacy and pharmacology (6.5%), imaging and laboratory medicine (6.3%), surgery and critical care (10.3%) and other medical specialties (9.3%) were never named. The model scattered them: pharmacy went 36% to Other, 31% to General Clinical Medicine and 21% to Industry; basic sciences 39% Other, 20% Technical, 12% Clinical.
2. **General Clinical Medicine was a catch-all.** Fewer than one in four of its strings named general medicine. Nearly half named only a hospital or medical school. The submitted paper's "clinical medicine is the principal hub" rests on that label.
3. **Discipline and organization type were mixed.** "Broad clinical/hospital medicine" made a hospital name a discipline. A string that names no unit tells us the organization, not the field; it needs its own class, and the organization type comes from the registry (plan step L3).
4. **Statistics was split** between Technical (67%) and Public Health (32%) with no rule.
5. **"Other" was defined only negatively**, and failed requests were filed under it.

## 2. Design principles

- **P1. The named unit decides.** The domain is the discipline or function of the most specific unit the string names (laboratory or unit, then division, department, school or institute, then organization). The paper's topic never decides.
- **P2. Commercial organizations come first.** Any company is Industry, whatever its department.
- **P3. No unit, no discipline.** A string that names an organization but no unit is "Unit not specified", except that specialty hospitals and institutes take their specialty (an eye hospital is Ophthalmology), and primary health care centers are Primary Care.
- **P4. Nested in v1.** Every v2 domain maps to one v1 label (Section 5), so results can be reproduced at v1 resolution and the original 73 expert labels can still be scored.
- **P5. A new domain must earn its place.** It covers at least 1% of 2016–2025 publications, and either v1 labeled it inconsistently (top label under 80%) or the paper's questions need the distinction. Smaller types get a rule inside an existing domain.
- **P6. "Other" is defined positively; "Unclassified" is procedural.** Other Fields means fields outside health, life and technical sciences. Unclassified means no completed label and is expected to be empty.

## 3. The domains

The labeling prompt carries this table and the rules of Section 4 (rules 1, 2, 3 and 5 reworded for the labeler, same substance, plus a short section on reading the text): `config/prompts/codebook_v2_prompt.md` (inserted into `config/prompts/label_v2_system.md` and `adjudicate_v2_system.md`). The covers below include the 24 November decisions; the sizes were tallied before them.

Sizes come from a keyword tally of all strings (hand-checked at 89% correct on a fresh random sample of 100 units). They indicate scale only; the labels themselves come from the labeling run. "% pubs" is the share of the 14,560 publications of 2016–2025 with at least one such unit; a publication counts in several domains. "v1 label" is how the May 2026 run labeled the completed strings of that type.

| Code | Domain | Covers | Units | % pubs | v1 label (May 2026) | Change |
| --- | --- | --- | --- | --- | --- | --- |
| V01 | Computing, AI & Engineering | Computer science, AI, machine learning, data science, software, information technology and systems; electrical, electronic, biomedical and other engineering; mathematics and physics | 7,069 | 29.5% | Technical 97% | Narrowed: split from v1 Technical |
| V02 | Biomedical & Health Informatics | Biomedical, clinical, health, nursing and public health informatics; bioinformatics and computational biology; biomedical, medical, clinical or health data science; digital health, telemedicine and eHealth units; health information and medical records | 1,490 | 8.7% | Technical 94% | New: split from v1 Technical |
| V03 | Statistics & Biostatistics | Statistics, biostatistics, biometry | 810 | 5.2% | Technical 67%, Public Health 32% | New: split from v1 Technical |
| V04 | Endocrinology, Diabetes & Metabolism | Endocrinology, diabetology, metabolism, obesity, thyroid, lipids; diabetes centers and diabetes research units; pediatric and geriatric endocrinology; diabetes-focused nonprofits and professional societies | 4,401 | 19.8% | Endocrinology 95% | Kept; rules added |
| V05 | Ophthalmology & Vision | Ophthalmology, retina, optometry, vision science; eye hospitals and institutes; retinal image reading centers | 2,985 | 10.7% | Ophthalmology 99% | Kept |
| V06 | Diabetes Complications Specialties | Cardiology, nephrology, neurology and neuroscience, vascular medicine, stroke, cardiometabolic medicine; cardiac, vascular and neurological surgery; podiatry, diabetic foot and wound care | 4,372 | 15.7% | Complications 96% | Kept; specialty surgery and foot care added |
| V07 | Pediatrics & Maternal Health | Pediatrics, neonatology, adolescent medicine, children's hospitals; obstetrics, gynecology, maternal-fetal and reproductive medicine, women's and children's hospitals | 2,171 | 8.9% | Pediatrics 97% | Kept; rule added |
| V08 | General & Internal Medicine, Primary Care | Internal medicine ("Department of Medicine"), general and hospital medicine, family medicine, general practice, primary care and primary health care centers; geriatric medicine; medical education | 3,314 | 16.2% | Clinical 90% | Narrowed to what its name says |
| V09 | Surgery, Anesthesia & Critical Care | General surgery and surgical specialties not in V06 (including bariatric and metabolic, transplant, plastic, colorectal); orthopedics, urology, otolaryngology; anesthesiology, perioperative medicine, emergency medicine, intensive and critical care | 2,392 | 10.3% | Clinical 89% | New |
| V10 | Other Medical Specialties | Oncology and hematology; gastroenterology and hepatology; pulmonary medicine; infectious diseases; allergy, clinical immunology, rheumatology; medical and clinical genetics, genetic counseling; dermatology; dentistry and oral health | 2,223 | 9.3% | Clinical 57%, Other 23%, Public Health 11% | New |
| V11 | Diagnostic Imaging & Laboratory Medicine | Radiology, interventional radiology, nuclear medicine, ultrasound, medical physics; pathology, laboratory medicine, clinical chemistry, medical laboratory science, transfusion | 1,356 | 6.3% | Clinical 83%, Technical 10% | New |
| V12 | Traditional & Integrative Medicine | Traditional Chinese, Korean and Kampo medicine, Ayurveda, Unani; acupuncture; integrative and complementary medicine; hospitals and colleges of traditional medicine | 513 | 2.4% | Clinical 55%, Other 35% | New |
| V13 | Nursing & Diabetes Education | Nursing, midwifery, diabetes and patient education | 1,009 | 5.2% | Nursing 99% | Kept |
| V14 | Nutrition & Dietetics | Nutrition, dietetics, food science, clinical nutrition | 562 | 3.0% | Nutrition 97% | Kept |
| V15 | Exercise, Rehabilitation & Lifestyle | Kinesiology, exercise and sport science, sports medicine, physical activity, lifestyle medicine; rehabilitation, physiotherapy, occupational therapy, physical medicine | 597 | 2.9% | Exercise 98% | Kept |
| V16 | Behavioral & Mental Health | Psychology, psychiatry, behavioral science and medicine, mental health, addiction | 893 | 4.5% | Behavioral 91% | Kept; renamed |
| V17 | Pharmacy & Pharmacology | Pharmacy (including hospital and clinical pharmacy), pharmaceutical sciences, medicinal chemistry, drug discovery; pharmacology, toxicology, pharmacogenomics; materia medica | 1,469 | 6.5% | Other 36%, Clinical 31%, Industry 21% | New |
| V18 | Public Health, Epidemiology & Health Services | Public health; epidemiology, including clinical epidemiology; preventive, social and community medicine; global, environmental and occupational health; health promotion; gerontology and ageing research; health services research, health policy, management and economics, health technology assessment, implementation science, quality and safety; public health agencies and ministries of health | 4,359 | 20.4% | Public Health 93% | Kept; scope named in full |
| V19 | Clinical & Translational Research | Clinical research units and centers, clinical trials units, clinical and translational science institutes, evidence-based medicine centers, research design and methods cores, when no specialty is named | 364 | 2.4% | Clinical 60%, Public Health 17% | New |
| V20 | Basic & Life Sciences | Biochemistry, molecular and cell biology, human genetics, genetics and genomics, physiology, anatomy, microbiology and virology, immunology, biology and life sciences, biomedical sciences, chemistry, as academic or research units | 3,238 | 14.1% | Other 39%, Technical 20%, Clinical 12% | New |
| V21 | Industry | Any commercial organization, whatever the department: pharmaceutical, device, biotechnology, digital health, technology, consulting | 1,324* | 7.3%* | Industry 87% | Kept; now applied first |
| V22 | Other Fields | Business, management and economics outside health; social sciences, humanities, law, education, communication; libraries; veterinary and agricultural sciences; any field outside health, life and technical sciences | 1,172 | 6.7% | Other 56%, Technical 24% | Redefined positively |
| V23 | Unit Not Specified | An organization is named but no unit or specialty: general hospitals and health systems, medical schools and universities, research institutes and agencies with no field named; strings with no organization at all | 13,405 | 47.8% | Clinical 62%, Technical 12%, Public Health 8% | New |
| — | Unclassified | Procedural only: no completed label. Not a domain; reported separately and expected to be empty | — | — | 19,250 strings in May | Separated from Other |

\* Industry is undercounted by the keyword tally. Of the 1,729 units the keywords could not type, the May run labeled 47% Industry, so many are companies (they sit in V23 in this table).

**Does V23 empty the per-publication measures?** No. Among 2016–2025 publications, 4.8% would have no unit with a named domain, against 7.9% with no usable May label. The rest keep at least one domain.

## 4. Decision rules

Apply in order. The labeler sees only the affiliation string.

1. **Company first.** A commercial organization is V21, whatever its department. A hospital run by a "medical corporation" (Japan) or a nonprofit foundation is not a company.
2. **One affiliation.** Strings that hold several complete affiliations are split into one unit each before labeling (plan step L2). If a unit still names more than one affiliation, the first decides.
3. **Most specific unit.** Laboratory, group or unit, then division, then department, then school, faculty, institute or center, then organization. A division of Endocrinology inside a Department of Medicine is V04.
4. **First-named field.** When one unit names several fields, the first named decides ("Department of Endocrinology and Nutrition" is V04), with these exceptions:
    - A population qualifier yields to the specialty it qualifies: pediatric endocrinology is V04, pediatric surgery V09, geriatric cardiology V06. A unit named only for the population (Department of Pediatrics, Children's Hospital, Geriatric Medicine) takes the population's domain.
    - Statistics named with epidemiology, public health or population health is V18. Statistics alone, or with bioinformatics or data science, is V03.
    - Internal medicine named with a specialty yields to the specialty, in either order: "Department of Internal Medicine and Cardiology" is V06. Two specialties named together follow the first-named rule ("Division of Nephrology and Endocrinology" is V06).
    - Cardiac, vascular and neurological surgery are V06. Oral and maxillofacial surgery is V10. Ophthalmic surgery is V05.
    - A clinical research center, laboratory or program named for a specialty takes the specialty ("Clinical Research Center for Precision Radiology" is V11). V19 is only for research units with no specialty.
5. **Organization only.** With no unit named: a specialty hospital or institute takes its specialty (eye hospital V05, children's or women's and children's hospital V07, cancer hospital V10, heart institute V06, diabetes center V04, hospital of traditional medicine V12). A primary health care center or general practice is V08. A ministry of health or public health agency is V18. Everything else is V23.
6. **Named boundaries.**
    - Hospital and clinical pharmacy are V17, not V08.
    - Materia medica and the pharmacology of traditional medicines are V17; clinical departments of traditional medicine are V12; a named specialty department inside a traditional-medicine hospital takes that specialty.
    - Immunology, microbiology, virology, genetics and genomics are V20 as academic or research departments, and V10 as clinical services (Division of Allergy and Immunology, Infectious Diseases). Medical or clinical genetics and genetic counseling are V10; human genetics, genetics and genomics are V20.
    - Geriatrics and geriatric medicine are V08. Units named for gerontology, ageing or aging are V18. A population word still yields to a named specialty (geriatric cardiology is V06).
    - Bariatric and metabolic surgery are V09.
    - Digital health and telemedicine units in universities and health systems are V02; digital health companies are V21.
    - Health economics, policy, management and services research are V18; business and economics without a health focus are V22.
    - Food science is V14. Medical physics is V11. Biomedical engineering is V01. Bioinformatics is V02. Data science is V01, except biomedical, medical, clinical or health data science, which is V02.
    - Podiatry, diabetic foot and wound care are V06. Cardiac rehabilitation is V06 (first-named); other rehabilitation is V15.
    - Diabetes education is V13. Diabetes nonprofits and professional societies (JDRF, Breakthrough T1D, Diabetes UK, national diabetes associations) are V04.
    - Medical education is V08. Medical libraries are V22.
7. **No information.** "Independent researcher", "Lead contact", a person's title or a city alone is V23.

## 5. Crosswalk to v1 and analysis groups

| v2 domain | v1 label | Analysis group |
| --- | --- | --- |
| V01, V02, V03 | Technical_AI_Informatics | A. Technical and quantitative |
| V04 | Endocrinology_Diabetes | B. Diabetes and complications specialties |
| V05 | Ophthalmology_Vision | B |
| V06 | Complications_Cardiometabolic_Nephrology_Neurology | B |
| V07 | Pediatrics_Maternal_Health | B |
| V08, V09, V10, V11, V12 | General_Clinical_Medicine (dentistry in V10: Other) | C. Other clinical medicine |
| V13 | Nursing_Diabetes_Education | D. Allied health and pharmacy |
| V14 | Nutrition | D |
| V15 | Exercise_Lifestyle | D |
| V16 | Behavioral_Psychological | D |
| V17 | Other | D |
| V18 | Public_Health_Epidemiology | E. Population health and research methods |
| V19 | General_Clinical_Medicine | E |
| V20 | Other | F. Life sciences |
| V21 | Industry_Digital_Health_Device | G. Industry |
| V22 | Other | H. Other fields |
| V23 | General_Clinical_Medicine when the registry type is healthcare or the string names a medical school; otherwise Other | (none) |

The crosswalk follows the plurality of the May labels for each type, so it rebuilds v1-comparable labels for two uses: scoring the original 73 expert labels, and a sensitivity analysis at v1 resolution. Where v1 was itself inconsistent (pharmacy, basic sciences), the crosswalk is approximate, and we say so.

**Consequence for interdisciplinarity.** More domains raise the share of publications spanning three or more of them. Among 2016–2025 publications that share is 32.7% under the draft v2 domains against 22.1% with the May labels (which also lost 28% of strings to failures). So the level is not comparable across codebooks; trends under one codebook are. The main analysis uses v2 throughout; the crosswalk and the analysis groups (A–H) are pre-specified sensitivity analyses.

## 6. Gold standard under v2

The 100-string gold standard was labeled under v1, so it cannot score v2 labels directly. As set out in plan step L7 (Draft 3, with Prof. Jiang's changes):

- **Set.** About 100 units sampled at random from the final cleaned labeling frame (plan L2), which give overall accuracy, plus about 150 units from prespecified strata that enrich rare or ambiguous domains, which give the observed support and uncertainty by domain: about 250 units. The strata come from this keyword tally, so every unit's chance of inclusion is known and precision can be design-weighted.
- **Raters.** Two people label all 250 independently, blind to each other, to every model label and to the stratum the draw used, using the 23 codes with a separate flag for cases the text does not resolve. Their agreement before discussion is reported; they then settle disagreements together, and cases still unresolved stay unresolved.
- **Held out.** Never used to tune the prompt; rated and locked before the full run; scored once.
- **Anchor.** The 73 original expert labels are kept for the historical comparison: the May labels and the new labels collapsed through the crosswalk are scored against them.
- **Report** agreement and Cohen's κ with 95% CIs, overall accuracy from the random sample, domain results with denominators and intervals, the confusion matrix and inter-rater agreement.

Domain estimates are descriptive: with 10 reference cases, 9 correct gives a 95% Wilson interval of 0.60–0.98 (`outputs_v2/plan_draft3_checks/wilson_intervals.csv`).

## 7. Decisions on the open questions

Prof. Jiang (23 November 2026): send these four decisions to the clinical co-authors with concrete examples from the corpus before sign-off; test with examples the boundaries between informatics, statistics and engineering (V01–V03, and V02 against V18) and between the clinical specialties and general medicine (V05–V10 against V08); keep organization-only strings (V23) distinct from failed label requests (Unclassified).

The note for the co-authors is drafted (23 November 2026): `docs/revision/codebook_v2_decisions_note.md`, Word file `Reviews/AI_Diabetes_Codebook_v2_Decisions.docx`, examples from `scripts/revision/codebook_decision_examples.py`. It asks seven questions (Q1–Q5 cover the four decisions below; Q6–Q7 are the boundary tests) and proposes five rule changes, none adopted until the co-authors answer: medical schools are left out of the V23 healthcare sensitivity analysis; gerontology and ageing units go to V18; medical or clinical genetics and genetic counseling go to V10; biomedical, medical, clinical or health data science goes to V02; and internal medicine named with a specialty takes the specialty. It also asks whether bariatric and metabolic surgery stays in V09 or moves to V04.

**Settled by Uday on 24 November 2026** and sent to the co-authors (e-mail, with plan Draft 3 and the note) as final unless they suggest changes. The rules in Section 4 now carry them:

- **V09 and V10** stay separate; bariatric and metabolic surgery units are V09.
- **V23** stays distinct from Unclassified. One sensitivity analysis counts V23 units at hospitals and health systems (by ROR type) as clinical; medical schools are left out of it, because the unit behind the name could be in any field.
- **Geriatrics** stays in V08; gerontology and ageing research units go to V18.
- **Pediatric subspecialties:** the specialty decides (pediatric endocrinology V04); only general pediatrics and children's hospitals are V07.
- **Pharmacy, genetics, immunology:** hospital and clinical pharmacy V17; clinical genetics and genetic counseling V10; research genetics and immunology V20.
- **Technical fields:** the unit's own name decides wherever it sits; biomedical data science is V02; statistics is V03 unless named with epidemiology or public health (V18).
- **Specialties and general medicine:** internal medicine named with a specialty takes the specialty; two specialties follow the first-named rule.

The questions as first put to the co-authors:

Settled by Uday on 23 November 2026: V12 Traditional & Integrative Medicine and V19 Clinical & Translational Research are kept as domains (both cover 2.4% of 2016–2025 publications; V12 is concentrated in China, Korea and India).

1. **V09 and V10.** Keep surgery and the other medical specialties apart (recommended: each appears on about 10% of 2016–2025 publications, and procedural and acute care differs from medical specialty care), or merge them into one "Other clinical specialties" domain.
2. **V23 and the registry.** When the institution registry (L3) says a V23 unit is a healthcare organization, should a sensitivity analysis treat it as "clinical, unit not specified"? Recommended yes, as a sensitivity only.
3. **Geriatrics and ageing research.** Geriatric medicine is V08. Gerontology and ageing research centers could go to V18 instead.
4. **Clinical co-author review** of rules 4–6, especially pediatric subspecialties, pharmacy, and immunology and genetics.
