> **Historical record (26–27 Nov 2026).** "The validation" below meant the planned fresh sample. That test missed its criterion (67 of 100) and, with a second fresh sample (93 of 100), became the two practice rounds of the paper (`outputs_v2/l7_fresh/`, `outputs_v2/l7_fresh2/`; plan deviations, rows 22–24). The validation reported in the paper is the final validation set drawn on 27 Nov 2026 (94 of 100 random listed units, κ 0.94; `outputs_v2/l7_final/validation/`). The 23 codes are 22 domains and "unit not specified". The final text of version 2.1, after the round-2 clarifications, is `config/prompts/codebook_v2_1_prompt.md`. A given name in decision notes is the first author's; workflow identifiers and "I" refer to the AI agents (Claude Opus 5.5) that drafted the edits.

# Codebook version 2.1: changes from version 2.0

Decided by Uday (first author, the decision maker), 26 Nov 2026, after the first test missed the gate (random 100: 72/100, κ 0.70; `outputs_v2/l7_validation/first_test/`): refine the codebook on the whole gold set (all 254 units, random and enriched) so that it matches the gold labels, freeze it as version 2.1, and evaluate it on a fresh random sample (`config/evaluation_v2.yaml`, `validation_gate.fresh_sample` and `final_gate`).

Because version 2.1 was fitted to the 254 gold units, its agreement with them is a diagnostic, not a validation result. The validation is the fresh 100, labeled by hand without seeing any model label.

## How the changes were made

1. Every mismatch of the first test (28 random, 32 enriched) was read against the gold label and the raters' original labels, and grouped into nine themes (T1 to T9).
2. For each theme, one agent proposed codebook edits and a second, independent agent tried to break them: it applied each edit literally to all 254 gold units and listed every unit whose code would change.
3. The verified edits were merged into one text. Three critics then read it: for internal consistency, for usability by a human rater working at about 30 seconds an item, and for fidelity to the gold (all 254 units applied literally). The confirmed fixes were applied.
4. The gold set was **not** changed. It is locked (`outputs_v2/l7_gold/gold_lock.json`). Where the editor recommended re-settling a gold unit, that unit stays as locked and is listed below as a known conflict.

Version 2.0: `config/prompts/codebook_v2_prompt.md`, 9914 characters, sha256 `33d802b0abc8577888ca49b60d0c4eb96a0c98a27e5c782428501745e72ecfc3`.  
Version 2.1 as first written: `config/prompts/codebook_v2_1_prompt.md`, 14721 characters, sha256 `d962b82811ee1cef7cba8d493b88f40e56740526fd2f0322e79361c42f8e0d04` (as written on 26 Nov 2026, before any version 2.1 label existed).

The code list and the 23 domain names are unchanged; only the covers, the decision rules and the reading notes changed.

## Changes

### C1. Rule 1, lead

**Change.** Rewritten. Judge the first affiliation. A company is recognized by a company legal form (not an association form such as e.V.), even for a nonprofit; by the organization's own name being only a proper or coined name plus a business word, with no academic, research, care, foundation, society or government word; or, for a widely known company, by general knowledge, which can add company status but never remove it. The v2.0 'medical corporation / foundation' sentence moves into the never-V21 bullet. The example becomes 'Department of Biostatistics, [company] AG'.

**Reason.** The gold decides commercial status from the printed name, whatever the department. All 16 gold V21 units give V21: 12 by legal form or knowledge, Bharat Technology by the own-name test ('Department' does not count against the company name), and 3 through the 'Also' bullet. HelpMeSee, Inc., a nonprofit, needs 'even for a nonprofit'. Google and IBM Watson Health need knowledge. Two 'Institute of Technology' units stay V01 because 'institute' is an academic word.

Gold units: `u9a9d26ae1fe8`, `u02089308a518`, `u8272c49afdb3`, `u861d817a5f6d`, `u158dc1301d40`, `u5930e011b9b4`, `u9aca83a237ca`, `ua1e7d9a65e68`, `uaff3427a3ca3`, `ud9870895bc61`, `udfdb2e686752`, `ue34646d8a10c`, `uebe8bce14ef1`, `u3836e96fc1ee`, `ub93d09b6d5ec`.

### C2. Rule 1, new first bullet

**Change.** A company recognized only by general knowledge (no legal form or business word printed) is V21 only when no unit with a field is printed before it. Otherwise rules 2 to 7 code the text.

**Reason.** The AstraZeneca clinical pharmacology unit is gold V17 (agreed by both raters). Every company that prints a legal form or a business word is V21 whatever its department (Bharat Technology, settled; WIT Co., Ltd.). Google and IBM Watson Health print no unit before the company and stay V21. With this bullet, all 16 gold V21 units and u2a035a5264f7 match. It also confines rater-model disagreement from unequal company knowledge to texts with no field-named unit first. Cost: whether a company department counts as Industry now depends on whether a legal form is printed. If the first author re-settles u2a035a5264f7 to V21 instead, delete this bullet.

Gold units: `u2a035a5264f7`, `u02089308a518`, `uaff3427a3ca3`, `u8272c49afdb3`, `u861d817a5f6d`.

### C3. Rule 1, 'Also V21' bullet

**Change.** Adds precedence ('even where the next bullet would exclude it') and defines each class by its printed name: a coined, brand-style 'technologies' group or center naming no field, even in a university; a body named as an alliance of health or medical services; a synchrotron or other radiation source, with its beamlines.

**Reason.** The gold codes all three classes V21 (3 of 3, all settled). Without a stated precedence, the never-V21 list (universities, research centers, health systems) excluded them. The NIHR collaboration is not named as an alliance, so it still reaches rule 3 (V19).

Gold units: `uc246e45d1008`, `uaed7406fd8eb`, `uc89b33086752`, `u0974542580b5`.

### C4. Rule 1, 'never V21' bullet

**Change.** Opens with 'Otherwise'. Lists care providers, hospital groups, health systems, research networks and collaborations, societies, associations and foundations named as such, universities, public agencies, and research institutes and laboratories not owned by a company, whatever their legal form, owner or operator. Drops 'diabetes nonprofits (V04)', which sent them both to V04 and to rules 2 to 7.

**Reason.** In the gold, care bodies that print a company form are never V21: Hebi Coal (group) Ltd. General Hospital V04, Niels-Stensen-Kliniken GmbH V23, MVZ GmbH eye practice V05. Nor are research networks (CIBERDEM V04, NIHR collaboration V19), health systems (SingHealth V23) or research foundations (FBK V02, MDRF V20): 8 of 8. 'Not owned by a company' keeps a company's own research laboratory V21, and 'operator' covers contractor-run national laboratories.

Gold units: `ua2d3560459af`, `u7b8ea65ffe51`, `u88e507afd293`, `u2b9163400cff`, `u0974542580b5`, `u8b8a35cc85ab`, `ucded4bea4da7`, `u2d4e4a6d7207`.

### C5. Cover of V21

**Change.** Now reads 'Commercial organizations and the other bodies rule 1 makes V21: pharmaceutical, device, biotechnology, digital health, technology and consulting companies'.

**Reason.** Keeps the table consistent with rule 1's non-company V21 classes and its knowledge-only exception without restating them (4 gold units depend on these).

Gold units: `uaed7406fd8eb`, `uc89b33086752`, `uc246e45d1008`, `u2a035a5264f7`.

### C6. Rule 2

**Change.** Defines where an affiliation ends: at its own address (a city, postal code or country standing alone between commas).

**Reason.** Two gold units print a second affiliation after the first one's address, and both are coded by the first (V06, V06). Four long single affiliations, with semicolons or several organizations, stay whole (V16, V06, V19, V06).

Gold units: `u37aa363f678b`, `uf3ade0a22adf`, `ue8e5c11f9a86`, `u2fb8704faef3`, `u0974542580b5`, `u24b239d7d38f`.

### C7. Rule 3, rank list and lead

**Change.** Program, branch and core rank with laboratory, group and unit. Section ranks with division, service with department, and academy with school, institute or center. A hospital, medical center, hospital group, health system or university is the organization, not a unit. The old 'then organization' rank is dropped.

**Reason.** In the gold, programs decide 2 units (V14, V06), a branch 1 (V18), sections 2 (V08) and a service 1 (V17). An Academic Medical Center and a hospital printed before a unit are organizations, so the unit decides (V19, V05).

Gold units: `u935e9d245f34`, `ua3363557202d`, `ua070a9627d9d`, `u502357e12455`, `u28788fa0880a`, `u13f61305b5c0`, `ud9f1e8982c34`, `uddb0d63d8ed9`.

### C8. Rule 3, first bullet (set aside)

**Change.** New. First set aside a unit that names no field: a proper name, a code, a unit word alone or with 'research', or only the words health, health sciences, allied health, applied sciences or science, which count only as qualifiers. The kinds of research V19 lists are fields. Also set aside a school, college, faculty, academy or institute that is medicine only: medicine, medical or clinical sciences or clinical medicine; for a school, college or faculty, also medicine with any field but public health or a behavioral science. If no unit is left, rule 5 decides.

**Reason.** Replaces three different definitions of 'field' and of 'medicine only'. Proper-name research units yield to their department (V15) or go to rule 5 (Robarts V19, Karolinska V23). Medical, clinical, translational and applied research units are V19 in the gold (18 of 18 V19 units), so they must not be set aside. All 8 medicine-named organization-only units reach V08 through rule 5. The two schools that join medicine with public health or behavioral sciences are decided in rule 4 (V18, V16).

Gold units: `ubc4070c06212`, `ud9bda34b2539`, `ubb91c01efb17`, `u523dd630406c`, `u2b2f678ffa1f`, `uf6f39cc68e9a`, `ucef2f685fe68`, `u0974542580b5`, `u44143e8857b3`, `ub8a2c167f613`, `udd63902a5ce0`, `u5ea05f3e6d3b`, `u16e253a0427d`, `ubc2bdc564551`, `uc7e0f84d55c2`.

### C9. Rule 3, own-name bullet

**Change.** The unit's own name decides, not the field of the department, school, hospital or institute it sits in (a Department of Medicine in a heart institute is V08), unless a bullet below or a cover says otherwise.

**Reason.** Every gold unit with a specialty parent follows this. Examples: heart institute V08; health behavior in a school of public health V16; genetics in a veterinary faculty V20; IT in a hospital V01; a clinical research centre in a women's and children's hospital V19; drug discovery in a cancer center V17. The open exception clause covers the V05 image-analysis cover and the rule 3 surgery and internal-medicine sentences, which v2.0's 'except in the last two bullets' did not.

Gold units: `uf92e0adc84d0`, `ubcc3b7468db6`, `u68142488141b`, `u90238340b039`, `ufc4ee45e5f2d`, `u080f9434f80e`, `uecbf243bc77c`, `u2d4e4a6d7207`, `uf926b371390e`.

### C10. Rule 3, same-rank bullet

**Change.** Two units of the same rank, or of which neither is part of the other, are decided by the first named. Examples: a research collaboration and a center; a department and a state, provincial or ministry key laboratory. An institute or center printed before a department and named for a narrower field is part of it, and decides.

**Reason.** The gold decides all same-rank pairs, about 25, by the first named. The radiology department printed before a state key laboratory is V11. The biomedical engineering institute printed before its department is V02. The textual key-laboratory test replaces 'hospital-wide', which needed outside knowledge, and leaves the 8 other key-laboratory units unchanged.

Gold units: `u0533408cdd20`, `u0974542580b5`, `ua8ad9abc140c`, `u0fcc92812d6b`, `u5625d7b91a5f`, `uf6f39cc68e9a`, `u850ddaee2df0`, `u37aa363f678b`, `u876f395f1e32`, `ucae13b1fbcf9`.

### C11. Rule 3, comma-list and bare-field bullet

**Change.** Fields joined by commas and a final 'and' form one unit name, with the unit word before or after them. A field with no unit word is a unit when printed first or right after an organization; otherwise it is part of the unit printed before it.

**Reason.** The physical-therapy department whose unit word comes last is V15 (settled). 'Section of Internal Medicine, Endocrinology, Andrology and Metabolic Diseases' is one name, V08 (2 units). The public-health program printed after a nursing school is V13. Bare first fields decide 10 gold units.

Gold units: `uc47a5215f0b9`, `u28788fa0880a`, `u502357e12455`, `u20639157c9ac`, `ue36984a7e4cd`, `u1a6ca0996d36`, `u9d3fbdb50cd6`, `u272953cd9584`, `u7fd311481395`, `ubc832de0c6fa`, `uf757175164d5`, `u69f979075fd0`, `ufb8a6e3c938e`, `u2a035a5264f7`.

### C12. Rule 3, Department of Surgery sentence

**Change.** New: a Department of Surgery printed before one of its divisions decides (V09).

**Reason.** u460a913431a6 (department printed first, settled V09) and uf980cc3fb58e (division printed first, agreed V05) differ only in print order. A general department-first rule would break 4 Medicine and Pediatrics units (V06, V04). Cost: a cardiac, vascular or eye division printed after its Department of Surgery becomes V09. If the first author re-settles u460a913431a6 to V05, delete this sentence.

Gold units: `u460a913431a6`, `uf980cc3fb58e`, `u118ae419ac4b`, `u375f45265661`, `u8a413ca617ad`, `ud5f8f2e6e501`.

### C13. Rule 3, internal-medicine sentence

**Change.** In a Department of Medicine or Internal Medicine, a division, section or unit first named for a V10 specialty is V08. This replaces the merged draft's list of nine specialties.

**Reason.** The one gold unit of this class, a respiratory division in a Department of Internal Medicine (settled), is V08. Cardiology and nephrology divisions in a Department of Medicine stay V06 (2 units). Respiratory medicine and gastroenterology outside such a department stay V10 (2 units). This changes what V10 measures.

Gold units: `uf86b83dd51ce`, `u118ae419ac4b`, `u20639157c9ac`, `u9d3fbdb50cd6`, `uc434ddea59ca`.

### C14. Rule 3, V22 statistics sentence

**Change.** A statistics or mathematics unit below a department, school or faculty of a V22 field is V22.

**Reason.** The only such gold unit, a statistics unit inside a Department of Economics, is V22 (settled). Neither rater gave V03.

Gold units: `u2afd0f0005de`.

### C15. Rule 4, lead and v2.0 internal-medicine bullet

**Change.** Deletes the v2.0 bullet that made internal medicine yield to a named specialty in either order. The lead adds the example 'Department of Internal Medicine and Endocrinology' is V08.

**Reason.** Two sections that name internal medicine before endocrinology are V08; both raters gave V08 on the random unit.

Gold units: `u502357e12455`, `u28788fa0880a`.

### C16. Rule 4, population bullet

**Change.** A unit named only for women, mothers, pregnancy or reproduction is V10. Children together with women or mothers, in either order, is V07. Older people is V08, but ageing, aging and gerontology are V18. Reproductive endocrinology stays V10 rather than counting as qualified endocrinology.

**Reason.** All 4 obstetrics, gynecology and women's-health units are V10, and all 4 pediatrics units V07. Pediatric subspecialties take the specialty: 3 pediatric endocrinology units V04, pediatric ophthalmology V05. The aging and reproductive-endocrinology clauses remove two cover-versus-rule conflicts that no gold unit tests. The chronic-diseases-and-ageing department stays V08 because chronic diseases is named first.

Gold units: `u035d3535fe7e`, `u15769833929e`, `u6f4366b72ea2`, `ue8d09528addc`, `u0bd89b6b3278`, `u3dd621879c4f`, `u757582eed6d2`, `ufd6df12709c9`, `u375f45265661`, `u8a413ca617ad`, `ud5f8f2e6e501`, `u72c656af9243`, `uf0c297168bf8`.

### C17. Rule 4, traditional-medicine bullet

**Change.** New. A traditional-medicine qualifier yields to the specialty it qualifies. Acupuncture named with neurology or rehabilitation is V15; this sentence now comes before the first-named sentence so it can apply. Other fields joined by 'and' follow the first-named rule. A unit named only for traditional or integrative medicine, or for its theory, is V12. 'Western medicine' is not a specialty.

**Reason.** Surgery of TCM is V09 (agreed). The acupuncture-and-neurology laboratory is V15 (settled). Integrated TCM and Western medicine, an integrative-medicine pattern laboratory and a basic-theory institute stay V12 (3 units).

Gold units: `uc9ebbce92262`, `u7c47337a5458`, `u68ac6c18359e`, `ud37b3a348d89`, `ud8fec5cc743c`.

### C18. Rule 4, statistics bullet

**Change.** Replaced. Statistics named with another field, in either order, takes the first of these that fits: bioinformatics V02; epidemiology V03; public or population health V18; informatics, data science or computational biology V03; mathematics or probability, the first named.

**Reason.** Statistics with epidemiology is V03 in 3 of 3 units, all agreed, against v2.0's V18. Statistics with bioinformatics is V02 (1 settled unit). Statistics with informatics or computational biology is V03 (3 of 3). 'Statistics and Applied Probability' is V03 and 'Mathematics and Statistics' V01.

Gold units: `u158783d31a3e`, `udd375614944e`, `u90bc894116a4`, `ufb8a6e3c938e`, `u1f810b8ae8fe`, `u25281c97e68f`, `ueb8bedeb1960`, `u757dd1dc2e8e`.

### C19. Rule 4, computing-qualifier bullet

**Change.** New. Except for statistics, a biomedical, medical, clinical or health qualifier anywhere in the name of a unit first named for computing, engineering or technology makes it V02.

**Reason.** 'Artificial Intelligence and Digital Health Data Science' is V02 (agreed) although AI is named first. A unit first named for management (V22) and one for IT management (V01) are not affected.

Gold units: `u1a6ca0996d36`, `u9a47421638e2`, `u90238340b039`.

### C20. Rule 4, public-health and behavioral-science bullet

**Change.** New. In either order, public health outranks medicine or a clinical field of V04 to V12 in any unit name, and a behavioral science outranks medicine in a school, college or faculty name. Behavioral science outranks social sciences. This narrows the merged draft's 'medicine yields to any other field' in school names.

**Reason.** School of Medicine and Public Health V18; Faculty of Health, Medicine and Behavioural Sciences V16; Department of Infectious Disease and Public Health V18; Department of Social and Behavioral Sciences V16 (4 of 4). Nursing named before public health stays V13. The narrowing keeps faculties of medicine with surgery, dentistry, nursing or pharmacy medicine-only (V08); no gold unit contradicts this.

Gold units: `ubc2bdc564551`, `u16e253a0427d`, `u5251e4f6563f`, `ubd1b87d5a18b`, `ue36984a7e4cd`, `udd63902a5ce0`.

### C21. Rule 4, surgery bullet

**Change.** Replaced. Surgery named for an organ, disease or population is V09 (gastrointestinal, endocrine, bariatric or metabolic) unless a cover names it (ophthalmic V05, cardiac V06, oral V10). The v2.0 sentences on cardiac, oral and ophthalmic surgery move into the V06, V10 and V05 covers.

**Reason.** Gastrointestinal surgery is V09 (agreed); a literal first-named reading would make it V10. General and emergency surgery and Surgery of TCM stay V09.

Gold units: `udcd77eb8bef9`, `uc4d4fa35022c`, `uc9ebbce92262`.

### C22. Rule 4, research bullet

**Change.** A research center, institute, laboratory or program named for a specialty or field takes it, even when a kind of research that V19 lists is named first. Cancer and oncology research are V19.

**Reason.** Field-named research units take the field in the gold. Examples: CIBERDEM V04 despite 'biomedical research' printed first; metabolic and cardiovascular research centers and key laboratories V04 and V06; nursing V13; behavioral V16; sport V15; global health V18. Both cancer research units are V19, and no rater gave V10.

Gold units: `u2b9163400cff`, `u5c43f453a652`, `u24b239d7d38f`, `u37aa363f678b`, `u66f903783a9c`, `u828b2ab76488`, `u0847f69affae`, `u274bcb133bee`, `uebd5298bef2d`, `ue3b14984734b`, `u4a457cd1e0f2`, `u586d1ca8a21c`, `ud29269efae48`, `ue91fb84be057`.

### C23. Rule 5

**Change.** Rewritten. Code the most specific remaining name, counting units rule 3 set aside: unit, institute, center or practice; then hospital, medical center or hospital group; then school, college or faculty; then university; otherwise the first named. Choose among a name's fields as rule 4 does. Then, in order: an organization named for a specialty or field takes it (medicine-only schools and universities V08, women's and children's hospital V07, women's or maternity hospital V10, cancer center V10, technical and technology universities V01; '[Name] and Women's Hospital' is a general hospital). A ministry of health, or an agency named for public health, disease control or prevention, is V18. V08 also for a medical center and for a hospital named with a medicine-only school, and no other hospital. V19 for a set-aside unit, institute or center named for research and only a person, place or parent organization; a hospital with a research name or designation stays a hospital. V23 for every other organization.

**Reason.** The organization-only gold follows the name, not knowledge about the organization. Medicine-named organizations are V08 (8 of 8). Research-named institutes with no field are V19 (2 of 2). Technology universities are V01 (2 of 2). Specialty-named hospitals, practices, a hospital group and an Ayurveda provider take the specialty (10 of 10). Fieldless hospitals, a health system, a university and an institute are V23 (5 of 5).

Gold units: `u44143e8857b3`, `u677283c1380a`, `u8f454f648a02`, `ub8a2c167f613`, `ue9cee3aa07c6`, `udd63902a5ce0`, `u5ba32cda9e2f`, `u5ea05f3e6d3b`, `ubb91c01efb17`, `u1a1000b50c69`, `ufe3d07bc4769`, `ub93d09b6d5ec`, `u1e0cdd9bf274`, `u232271c95a39`, `udc96d1c57056`, `u653884b1e8b1`, `u21841fbbff72`, `uc1458951400d`, `uaaa665f8cf11`, `u88e507afd293`, `ud0ed2497b4a2`, `ue8e5c11f9a86`, `u523dd630406c`, `u56a86b3cfb2f`, `u7b8ea65ffe51`, `u8b5a1b2ac2b5`, `u8b8a35cc85ab`.

### C24. Rule 6

**Change.** Reduced to one sentence: a unit named for materia medica with no traditional system in its own name is V23, whatever it belongs to; traditional materia medica is V12. The other v2.0 bullets are deleted or moved into covers: hospital pharmacy V17, cardiac rehabilitation V06, medical libraries V22, diabetes education V13, digital health V02, engineering and data science. The test that coded immunology, microbiology and genetics by academic or clinical setting is dropped.

**Reason.** The only materia medica unit is V23 (settled; raters V12 and V23). The setting test contradicted 'the unit's own name decides'. All 6 gold genetics, biochemistry, microbiome and immunology units are coded by their names.

Gold units: `u0c3928c6e0f3`, `u66f903783a9c`, `u13f61305b5c0`, `u7a818c6f9d02`, `u81379c8295fa`, `u2d4e4a6d7207`, `ucae13b1fbcf9`.

### C25. Decision rules, lead sentence

**Change.** Apply rules 1 to 5 and 7 in order, after removing what 'Reading the text' says to ignore. Rule 6 serves any rule that looks up a field.

**Reason.** Titles and degree segments must be removed before rule 3 (2 gold units). Materia medica must be settled at rule 3's lookup, before rule 5 could pull the unit to V08.

Gold units: `u2b2f678ffa1f`, `uf3ade0a22adf`, `u0c3928c6e0f3`.

### C26. Reading the text, first bullet

**Change.** A person's title and degrees are ignored. A segment headed by a degree is ignored even when it names a field; a segment headed by 'program' is a unit.

**Reason.** The health technology assessment (HTA) master's degree printed before a cardiology institute leaves the institute to decide (V06). A clinical psychologist's title does not become the unit (V19). A postgraduate program is a unit (V06).

Gold units: `uf3ade0a22adf`, `u2b2f678ffa1f`, `ua3363557202d`.

### C27. Reading the text, second and third bullets

**Change.** General knowledge may be used to translate, expand abbreviations, tell what type of body a name is (company, hospital group, practice, university, agency) and recognize a widely known company. It never gives an organization a field its name does not state. The v2.0 allowance for an institution's 'single, well-established specialty' is removed. The V23 bullet now reads 'whenever the rules assign it'.

**Reason.** The organization-only gold follows the name (Karolinska V23, Robarts V19). Three gold codes need knowledge of the type of body only: GHU as a hospital group (V16), Augenarztpraxis and MVZ as care providers (V05), and IRCCS as a research hospital (V23).

Gold units: `u523dd630406c`, `ubb91c01efb17`, `ue8e5c11f9a86`, `u88e507afd293`, `u8b5a1b2ac2b5`, `u8272c49afdb3`, `u861d817a5f6d`.

### C28. Covers of V01, V02, V11, V14, V17, V20

**Change.** Biomedical and clinical engineering, bioengineering, medical technology and health information technology go to V02. Chemistry, materials science and 'engineering and technology' go to V01. Biophysics, biological physics and the microbiome join V20; chemistry and 'as academic or research units' leave it. V11 names medical imaging, clinical biochemistry and microbiology, and medical laboratory technology. V14 adds food engineering. V17 adds pharmaceutical technology, and materia medica leaves it.

**Reason.** Engineering or technology with a medical or biomedical qualifier is V02 (2 of 2). School of Chemistry and Physics is V01. Biological and Medical Physics is V20. The microbiome centre is V20 (settled; rater b gave V10). Units for health information technology, food engineering and medical imaging stay on gold (6 units).

Gold units: `u0fcc92812d6b`, `u6fb10f279d31`, `uc186574fe193`, `u6dba66f4ff76`, `ucae13b1fbcf9`, `u336cc8add49e`, `u20bcb2aa2010`, `u3a5907f775da`, `uf0ed502ced50`, `u26df915db8aa`, `u80d6cc866e69`.

### C29. Cover of V05

**Change.** Adds ophthalmic surgery and the imaging units of eye hospitals, institutes and departments.

**Reason.** The image analysis laboratory of an eye institute is V05 (settled; raters V05 and V11). Without this cover entry, the own-name rule sends it to V01 or V11.

Gold units: `uf926b371390e`.

### C30. Covers of V06 and V15

**Change.** Cardiac rehabilitation moves into V06. V15 reads 'non-cardiac rehabilitation' and adds traumatology practices that name no surgery or orthopedics.

**Reason.** The Cardiac Rehabilitation Research Center is V06 (agreed). A traumatology practice is V15 (both raters).

Gold units: `u66f903783a9c`, `ud0ed2497b4a2`.

### C31. Covers of V07 and V10

**Change.** Obstetrics, gynecology, maternal-fetal, perinatal and reproductive medicine and endocrinology, and women's and maternal health and hospitals with no children named, move from V07 to V10. V07 keeps children, and units or hospitals that name children together with women or mothers. V10 also reads 'infectious diseases other than tuberculosis' and adds oral surgery and 'any other clinical specialty'.

**Reason.** 4 of 4 obstetrics, gynecology and women's-health units are V10, and 4 of 4 pediatrics units V07. The tuberculosis department is V08 (both raters).

Gold units: `u035d3535fe7e`, `u15769833929e`, `u6f4366b72ea2`, `ue8d09528addc`, `u0bd89b6b3278`, `u3dd621879c4f`, `u757582eed6d2`, `ufd6df12709c9`, `u9cec354f6e64`.

### C32. Cover of V08

**Change.** Adds tuberculosis, and chronic diseases in general (their epidemiology, prevention or control is V18).

**Reason.** The tuberculosis department (both raters V08) and the chronic-diseases department (settled V08). The parenthesis keeps chronic disease prevention and control centers in V18.

Gold units: `u9cec354f6e64`, `uf0c297168bf8`.

### C33. Cover of V09

**Change.** Names orthopedics, trauma surgery and hospital traumatology. The 'not in V06' clause and the list of specialties are replaced by rule 4's surgery bullet.

**Reason.** Orthopaedics and Traumatology is V09 (agreed). Gastrointestinal surgery is V09 through rule 4.

Gold units: `u28d4f71c3d47`, `udcd77eb8bef9`.

### C34. Covers of V12 and V13

**Change.** V12 adds universities of traditional medicine and the note '"Chinese Medical", not "China Medical"'. V13 adds diabetes education centers.

**Reason.** Universities of Chinese medicine are V12 (2 of 2). The two notes settle readings that no gold unit tests (a diabetes education center as V04 or V13; China Medical University as V08 or V12).

Gold units: `u21841fbbff72`, `uc1458951400d`.

### C35. Covers of V16 and V18

**Change.** V16 adds health behavior; 'social and behavioral sciences' is left to rule 4. V18 adds 'epidemiology of any disease or exposure', 'environmental and occupational health and medicine', food safety, and 'gerontology and ageing'. Health services research moves to V19.

**Reason.** Department of Health Behavior is V16 (settled). Radiation Epidemiology Branch is V18. Bioenvironmental Medicine is V18. School of Food Safety is V18. Both health-services-research units are V19 (2 of 2).

Gold units: `ubcc3b7468db6`, `ua070a9627d9d`, `u75bc160f08a6`, `u84b7aea038c0`, `ubc8e61ac5f1c`, `u8327267ddda7`.

### C36. Cover of V19

**Change.** Rewritten. V19 covers research naming no specialty: clinical, translational, biomedical, applied, health services and clinical management research, clinical trials, evidence-based medicine and research methods. It also covers health or medical research in general, alone or joined by 'and' to a theme no cover names ('Health and Environment'; global health research is V18), and cancer and oncology research, but not cancer hospitals or centers.

**Reason.** All 18 gold V19 units match. The global health research center is V18 (settled; raters V18 and V19), and the health-and-environment research center is V19 (settled).

Gold units: `u0974542580b5`, `u1a1000b50c69`, `u2b2f678ffa1f`, `u34ac3e5bf916`, `u586d1ca8a21c`, `u7258c97004fc`, `u81b6e590ba0b`, `u8327267ddda7`, `u850ddaee2df0`, `uae212a49b3fc`, `ubb91c01efb17`, `ubc8e61ac5f1c`, `ucef2f685fe68`, `ucf620708b9f4`, `ud29269efae48`, `ud9f1e8982c34`, `uf6f39cc68e9a`, `ufc4ee45e5f2d`, `u4a457cd1e0f2`.

### C37. Cover of V22

**Change.** Adds social work and medical libraries. Veterinary, animal and agricultural sciences are V22 only when the unit itself is named for them.

**Reason.** The Faculty of Social Work is V22 (settled; rater a gave V18). A genetics department in a veterinary faculty is V20 (agreed).

Gold units: `uc9e7bd89c088`, `u68142488141b`.

### C38. Cover of V23

**Change.** Rewritten. V23 is given by rules 5 to 7: to an organization whose name states no field, to a unit rule 6 makes V23, and to text naming no organization or field. Medical schools and research institutes are removed from it.

**Reason.** In the gold, medical schools are V08 and research-named institutes V19. Karolinska Institutet, two general hospitals, an IRCCS, a health system and a university are V23, as is the materia medica institute (6 of 6).

Gold units: `u523dd630406c`, `u56a86b3cfb2f`, `u7b8ea65ffe51`, `u8b5a1b2ac2b5`, `u8b8a35cc85ab`, `u0c3928c6e0f3`.

### C39. Cover of V04

**Change.** 'Pediatric and geriatric endocrinology' is removed, because rule 4's population bullet gives it. Diabetes nonprofits and professional societies stay.

**Reason.** Pediatric endocrinology divisions are V04 through rule 4 (3 of 3).

Gold units: `u375f45265661`, `u8a413ca617ad`, `ud5f8f2e6e501`.

## Round 2 (after the first refinement run)

The first refinement run (run `gold`, 26 Nov 2026; `outputs_v2/v2_1/refine_gold/`) matched 244 of the 254 gold labels. Of the 10 misses, 3 are the known conflicts listed at the end; in the other 7 the model misapplied a rule the codebook already had. Workflow wf_6d352e34-b27 proposed the smallest clarification for each (an example or a clause, no new rule), and an independent verifier applied each literally to all 254 gold units and listed fresh-sample risks. All six edits survived; they add 588 characters.

### C40. Rule 1 (round 2)

**Was.** with no academic, research, care, foundation, society or government word;

**Now.** with no academic, research, care, foundation, society or government word in that name ("Department of Pharmacy, [name] Technology" is V21);

**Reason.** Accepted as proposed. It makes clear that the own-name test reads only the organization's name, so a department printed before the company does not count against it. The change log (C1) already gives this reading for Bharat Technology. No other gold organization has a business-word name without a legal form. Every other Technology-named body in the gold carries a University, Institute or College word, a legal form, or the coined-group bullet, so all of them keep their codes.

Gold units: `u02089308a518`.

### C41. Rule 1 (round 2)

**Was.** is V21 only when no unit with a field is printed before it; otherwise rules 2 to 7 decide.

**Now.** is V21 only when no unit with a field, with or without a unit word, is printed before it; otherwise rules 2 to 7 decide ("Clinical Pharmacology, [known company]" is V17).

**Reason.** Accepted as proposed. A field printed first with no unit word already counts as a unit under rule 3, and the example shows the result (C2 reason: the AstraZeneca clinical pharmacology unit is V17). Google and IBM Watson Health have nothing printed before them. Every other gold V21 unit prints a legal form (WeChat, Tencent Inc.; Asken Medical Division, WIT Co., Ltd.) or falls under the synchrotron bullet. All of them stay V21.

Gold units: `u2a035a5264f7`.

### C42. Rule 3, own-name bullet (round 2)

**Was.** (a Department of Medicine in a heart institute is V08)

**Now.** (a Department of Medicine in a heart institute is V08, a "Clinical Research Center" in a women's and children's hospital V19)

**Reason.** Uses the verifier's revised edit, which quotes the exact name. The change log's C9 reason already lists this case. The quoted form leaves field-named clinical research centers with their field (u24b239d7d38f V06, u5c43f453a652 V04, both unchanged). It agrees with the other generic clinical-research units in the gold, all of which stay V19: uf6f39cc68e9a, ucf620708b9f4, ud9f1e8982c34, and u850ddaee2df0 (in a children's hospital).

Gold units: `ufc4ee45e5f2d`.

### C43. Rule 3, same-rank bullet (round 2)

**Was.** ministry key laboratory), are decided by the first named.

**Now.** ministry key laboratory), are decided by the first named, even when a later one names a narrower field ("Internal Medicine Unit, Diabetes Unit" is V08; "Department of Medicine, Diabetes Unit" is V04, the unit being more specific).

**Reason.** Uses the verifier's revised edit, with the contrast pair. It fixes the same-rank misses: the internal medicine unit followed by the obesity unit, and the NIHR collaboration followed by Leicester Diabetes Centre (a collaboration and a center, first named, V19). The contrast keeps nested department-then-division units with the subunit: u118ae419ac4b V06; ud5f8f2e6e501, u8a413ca617ad and u375f45265661 V04. The sentence still names department and key laboratory as non-nested, so ua8ad9abc140c stays V11. I checked about 25 other same-rank pairs in the gold (for example u66f903783a9c, u5625d7b91a5f, ucae13b1fbcf9, u37aa363f678b, u0fcc92812d6b) and none changes.

Gold units: `u0533408cdd20`, `u0974542580b5`.

### C44. Rule 3, Department of Surgery sentence (round 2)

**Was.** A Department of Surgery printed before one of its divisions decides (V09).

**Now.** A Department of Surgery printed before one of its divisions decides (V09), even when a cover names the division's field ("Department of Surgery, Division of Ophthalmology" is V09; in the reverse order, V05).

**Reason.** Accepted as proposed. The rule already exists (C12), and the clause says it overrides a division's cover. The reverse-order example keeps the division-first unit uf980cc3fb58e at V05. The other surgery units in the gold (udbaf4e4efa2d, u4bf9a09d6795, udcd77eb8bef9, uc4d4fa35022c, udc96d1c57056, uc9ebbce92262) have no division and do not change.

Gold units: `u460a913431a6`.

### C45. Rule 4, statistics bullet (round 2)

**Was.** mathematics or probability, the first named.

**Now.** mathematics or probability, whichever of it and statistics is named first ("Mathematics and Statistics" V01).

**Reason.** Accepted as proposed. It states what "the first named" compares and adds the change log's own example (C17). ueb8bedeb1960 (Statistics and Applied Probability) stays V03. u2afd0f0005de stays V22 under the rule 3 V22 bullet. The other statistics combinations are decided by earlier items in the list and do not change: u158783d31a3e, udd375614944e, u90bc894116a4, u25281c97e68f, u1f810b8ae8fe, ufb8a6e3c938e.

Gold units: `u757dd1dc2e8e`.

## Critics' fixes applied

- Consistency 1 / gold fidelity 6 (field defined three ways): rule 3 now says the kinds of research V19 lists are fields and are not set aside. Rule 4's research bullet reads 'even when a kind of research V19 lists comes first'. Rule 5's V19 bullet keeps only 'a person, a place or a parent organization'. Checked: u0974542580b5, u2b2f678ffa1f, uf6f39cc68e9a, ud9f1e8982c34 and ucef2f685fe68 give V19; ubc4070c06212 V15; ubb91c01efb17 V19.
- Consistency 2 (units set aside in rule 3 that come back in rule 5; medical center and hospital group): rule 3 names a hospital, medical center, hospital group, health system or university as the organization. Rule 5 counts the units rule 3 set aside.
- Consistency 3 / gold fidelity 14 / rater 3 (overlap of the 'Also' and 'never' V21 lists): the 'Also' bullet applies 'even where the next bullet would exclude it', and the 'never' bullet opens with 'Otherwise'. Alliances are 'named as an alliance of health or medical services'; synchrotrons are 'a synchrotron or other radiation source'. Research laboratories are never V21 when 'not owned by a company', and 'owner or operator' covers national laboratories.
- Consistency 4 (diabetes nonprofits; specialty hospital groups): '(V04)' is removed from rule 1. Rule 5 codes any organization named for a specialty or field, a hospital group included, choosing among its fields as rule 4 does. ue8e5c11f9a86 gives V16.
- Consistency 5 / gold fidelity 10 / rater on generic words: one 'medicine only' definition in rule 3, reused by rule 5. Medical or clinical sciences and clinical medicine count as medicine. Health, health sciences, allied health, applied sciences and science count only as qualifiers.
- Consistency 6 / rater 4 / gold fidelity 7 (V05 cover against rule 3): the own-name bullet now reads 'unless a bullet below or a cover says otherwise'. The V05 cover covers the imaging units of eye hospitals, institutes and departments.
- Consistency 7 / gold fidelity 13 / rater 19 (V19's 'broad theme'; 'health services' read alone): the V19 cover now reads 'joined by and to a theme no cover names', with 'Health and Environment' V19 and global health research V18. Health services, clinical management and applied health work are named as research.
- Consistency 8 / rater 13 (the women's-hospital guard needed outside knowledge): replaced by a test on the printed name, '[Name] and Women's Hospital' is a general hospital.
- Consistency 9 / rater 2 / rater 6 (reproductive endocrinology; ageing): reproductive endocrinology is V10. Older people are V08, but ageing, aging and gerontology are V18.
- Consistency 10 (rule 2, 'complete affiliation' undefined): an affiliation ends at its own address.
- Consistency 11 / gold fidelity 18 (rule 1's business-word test): the test now reads the organization's own name, which must contain no academic, research, care, foundation, society or government word. The word list was shortened to save length.
- Consistency 12 / rater 9 (bullet order; a center printed before a department): the set-aside bullet now comes first, and the clause reads 'An institute or center ... named for a narrower field'.
- Consistency 13 / rater 8 (bare field after a department; list with the unit word at the end): one sentence covers both cases.
- Consistency 14 / rater 7 (school-name bullet): adopted the rater critic's narrower version, in which medicine yields only to public health or a behavioral science. Medicine with other fields counts as medicine only. Rule 5 adds 'Choose among a name's fields as rule 4 does'.
- Consistency 15 / rater 1 (hospital for women and children): rule 5's examples read 'women's and children's hospital V07'. The V10 cover reads 'women's and maternal health and hospitals (no children named)'.
- Consistency 16 (organ or disease word qualifying surgery): new rule 4 surgery bullet. Cardiac, oral and ophthalmic surgery are named in the V06, V10 and V05 covers.
- Consistency 17 (public health agency against government agency): rule 5 makes V18 a ministry of health or an agency whose name says public health, disease control or prevention. The V23 cover reads 'other agencies, funders'.
- Consistency 18 / rater 10 ('hospital-wide laboratory' needed outside knowledge): replaced by 'a department and a state, provincial or ministry key laboratory'.
- Consistency 19 (a) to (e): 'Only these are V08' is replaced by 'V08 also ... no other hospital'. The V19 cover names cancer research explicitly. The V23 cover adds the units rule 6 makes V23. '(first-named)' is gone, because cardiac rehabilitation moved into the V06 cover. New lead sentence: rules 1 to 5 and 7 apply in order after the ignored parts are removed, and rule 6 serves every lookup.
- Consistency 20 / rater 25 (missing rank words), in part: program, branch, core, section, service and academy are added.
- Consistency 21 (diabetes education center; Chinese Medical; 'science' alone): the V13 note and the V12 note are added, and 'science' joins the words that are not fields.
- Consistency 22 / rater 22 (length and duplicates): removed the duplicate genetics, hospital-pharmacy, medical-library, 'social and behavioral sciences', pediatric-endocrinology and surgery statements, and the rule 6 restatements of covers.
- Rater 5 (general knowledge): the reading note now allows knowledge to translate, expand abbreviations and tell what type of body a name is, and still forbids giving a field the name does not state.
- Rater 11 ('Division of Research'): rule 5 counts units rule 3 set aside, and codes V19 a set-aside unit named only with 'research'.
- Rater 12 (list of V10 specialties in a Department of Medicine): replaced by 'first named for a V10 specialty'.
- Rater 14 (chronic disease prevention and control): the V08 cover parenthesis covers epidemiology, prevention and control (V18).
- Rater 15 (immunology and microbiology coded by setting): the setting test is removed. The covers separate basic sciences (V20) from clinical immunology and genetics (V10) and clinical biochemistry and microbiology (V11), and rule 3's own-name bullet keeps the setting out.
- Rater 16 (V23 cover): rewritten as 'Given by rules 5 to 7 ...'.
- Rater 18 (clinical specialties no cover names): V10 adds 'any other clinical specialty'.
- Rater 20 (scope of the computing qualifier): the bullet now applies to 'a unit first named for computing, engineering or technology'.
- Rater 23 (wording): the statistics bullet reads 'takes the first of these that fits', '(first-named)' is gone, the V19 cover opening is rewritten, and the V08 bullet is reworded.
- Rater 24 (syndrome pattern): replaced by 'or its theory'. The V12 cover separates 'Chinese Medical' from 'China Medical'.
- Rater 26 (association forms): rule 1 reads 'not e.V.'.
- Gold fidelity 1 (u2a035a5264f7, AstraZeneca): new first bullet of rule 1, and the example becomes 'Department of Biostatistics, [company] AG'. All 16 gold V21 units checked; they stay V21.
- Gold fidelity 2 (u460a913431a6, Department of Surgery printed first): new rule 3 sentence. uf980cc3fb58e stays V05, and the Medicine and Pediatrics divisions are unaffected.
- Gold fidelity 8 (acupuncture sentence came after the first-named sentence): the acupuncture sentence now comes first. u7c47337a5458 gives V15.
- Gold fidelity 9 (Ayurveda provider with no type word): rule 5's 'An organization named for a specialty or field takes it' gives uaaa665f8cf11 V12.
- Gold fidelity 11 ('Branch' not a rank; epidemiology of cancer or radiation): 'branch' is ranked, and V18 reads 'epidemiology of any disease or exposure'.
- Gold fidelity 12 (microbiome): added to V20.
- Gold fidelity 15 ('Only these are V08'): reworded.
- Gold fidelity 16 (Bioenvironmental Medicine): V18 reads 'environmental and occupational health and medicine'.
- Gold fidelity 17 (social work): added to V22.
- Gold fidelity 19 (V23 cover against rule 6's materia medica): the V23 cover includes 'a unit rule 6 makes V23'.
- Gold fidelity 20 (residual mismatches): the units are listed under expected_mismatches.
- Rater 21 (unequal company knowledge), in part: knowledge-based recognition is limited to widely known companies. The new AstraZeneca bullet confines it to texts with no field-named unit printed before the company.
- Rater 17 (organ or disease word narrowing a field), in part: applied to surgery (rule 4 surgery bullet) and to epidemiology (V18 cover) only.

## Proposals not applied, with the reason

- Gold fidelity 3 (u198c339f6e81, V11 cover 'centers of clinical investigation'): not applied. Clinical investigation means clinical research, so the wording contradicts the V19 cover, and 4 gold clinical research units are V19. In a fresh sample it would also send every French 'Centre d'Investigation Clinique' unit to V11. Re-settle the unit to V19. If the first author keeps V11, the drop-in is ', centers of clinical investigation' at the end of the V11 cover.
- Gold fidelity 4 (u23024ab056d1, 'a veterans or military general hospital printed before all of its units decides (V08)'): not applied. It would code V08 every unit of such hospitals printed after the hospital, an ophthalmology department included, against the most-specific-unit rule that 250 gold units follow. Re-settle to V06. The drop-in, if kept, is a rule 3 sentence: 'A veterans or military general hospital printed before all of its units decides (V08).'
- Gold fidelity 5 (ua330264a3107, 'a laboratory named only for chemistry is V11'): not applied. It would write into the fresh-sample rules the raters' reading of 'laboratory' as laboratory medicine, which settlement overrode in 3 other units. It also contradicts V01 chemistry (uc186574fe193) and the rule that a research laboratory takes its field. Re-settle to V01. The drop-in, if kept, is '(a laboratory named only for chemistry is V11)' after 'chemistry and materials science' in the V01 cover.
- Rater 17, the general organ-and-disease sentence ('X medicine, X sciences, X research and X clinic take X'): not adopted as a general rule. It would make a 'Center for Diabetes Technology', a frequent unit in this literature, V01 rather than V04, and it costs about 300 characters. Only the surgery and epidemiology cases are covered, which settle the gold units concerned (udcd77eb8bef9, ua070a9627d9d).
- Rater 21, telling raters to look up unknown companies: not added. At about 30 seconds an item, raters and the model would follow different procedures. Limiting knowledge to widely known companies, plus the AstraZeneca bullet, deals with the same problem.
- Rater 27 ('medical technology, as printed'): not added, to save length. The V02 cover names medical technology and the reading note forbids fields from knowledge, so a literal reading already gives V02 (u6fb10f279d31).
- Consistency 20 / rater 25, adding 'clinic', 'ward', 'team' and 'chair' to the rank list: not added. 'Clinic' collides with clinics as care providers ('Clinique du TER', 'Mayo Clinic'), and 'chair' with a person's title. 'Heart Failure Clinics' (uee6e84b33805) gives V06 by either reading.
- Rater 15, the explicit sentence 'a hospital setting does not make a unit clinical': not added as a separate sentence. Rule 3's own-name bullet and the covers carry it, and removing rule 6's immunology bullet saved about 300 characters.
- Consistency 14, its narrower version ('medicine yields to a field outside V04 to V12'): not used, in favor of the rater critic's version. Under it, a Faculty of Medicine, Nursing and Health Sciences would be V13 and a Faculty of Medicine and Pharmacy V17.
- Consistency 11, its full list of business and excluded words: shortened to three business words and six classes of excluded words, to save length.
- Length target: the final text is 14,720 characters, about 5% above 14,000 and about the length of the merged draft (14,830), despite the added fixes. Further cuts would remove gold-supported or must-fix content.
- The first author may prefer re-settling for gold fidelity 1 and 2: both were applied through narrow general rules. If u2a035a5264f7 is re-settled to V21, delete rule 1's first bullet. If u460a913431a6 is re-settled to V05, delete rule 3's Department of Surgery sentence.

## Known conflicts with the locked gold set

Applied literally by the editor, version 2.1 still disagrees with the locked gold label on these units. The editor recommended re-settling them; the gold set is locked, so they stay as they are and will show as mismatches in the refinement runs.

- u198c339f6e81: gold V11 -> v2.1 V19. 'Yale Center for Clinical Investigation' names clinical research and nothing about imaging or the laboratory; similar gold units are V19 (u34ac3e5bf916, u850ddaee2df0, ucf620708b9f4, uf6f39cc68e9a). Settled from raters V11 and V19. Recommend re-settling to V19.
- u23024ab056d1: gold V08 (agreed, random sample) -> v2.1 V06. The most specific unit is the Integrated Brain Research Unit (neuroscience, V06). The Department of Medical Research around it would be V19, as in u2b2f678ffa1f, and nothing in the text names internal medicine. Recommend re-settling to V06.
- ua330264a3107: gold V11 (both raters, random sample) -> v2.1 V01. An academic chemistry key laboratory in a School of Chemistry and Materials Science. The School of Chemistry and Physics (uc186574fe193) is gold V01, and no rule can code academic chemistry V11 in one unit and V01 in the other. Recommend re-settling to V01.
- Applied literally, the final text matches gold on 251 of 254 units. The other two units the merger left out, u2a035a5264f7 (V17) and u460a913431a6 (V09), now match through rule 1's first bullet and rule 3's Department of Surgery sentence.
