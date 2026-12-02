# Hand check of the standardized units (rules v2): breakdown, revision 2

Written 2026-11-30T20:32:34+00:00 by scripts/revision/unit_std_check_breakdown.py. Descriptive only: score.json is the official result, scored once from rater A's answers, and is unchanged. Rater A's answers are kept exactly as given.

Revision 2 (30 Nov 2026) states the class tests as the code applies them (no pair changes class), gives the share of standardized units in close pairs over the close-pair frame (the 100 drawn as merged pairs left out), adds a caveat on class (b) in the population, a note on class (a) and one S2 fault found by reading. The first breakdown (outputs_v2/unit_std/v2/check/breakdown.json and breakdown.md) is kept unchanged as its record; every number here equals it except that share and its denominator.

## Official result (re-derived, equal to score.json)

- Merge precision: 96 of 98 judged merged pairs Same (97.96%, Wilson 95% CI 92.86-99.44); 2 Different, 2 Can't tell.
- Missed-merge rate among close pairs: 39 of 64 judged Same (60.94%, 48.69-71.94); 25 Different, 11 Can't tell; 52.00% if Can't tell counts as not same.

## 1. Close pairs by what separates them

Classes come from the two standardized units' keys and display names, not from the verdicts. Tests:

- (a) site: identical unit keys, kept apart only by the site rule. Test: the two unit keys (S3, without the site) hold the same words.
- (b) spelling: plural, hyphenation, a spelling variant or typo, or an acronym of words. Test: the two keys' word sets are equal after dropping a final 's' (words of 4+ letters, not '-ss'), or equal once the function words S3 keeps are also dropped (on, to, with, from, by, into, y, e, en, de, del, la, le, las, los, und, et, di, da, do, des, du); function words are dropped for this equality test only. Otherwise, on the plural-normalized sets with function words kept: the two sides differ in one word each and the two words have edit distance <= 2 (both 5+ letters) or share a stem of 6+ letters with endings of at most 3 letters (spelling); or one side's single extra word is the other side's two extra words written together (hyphenation); or one side's single extra word, of 2+ letters, is the initials of a run of exactly that many consecutive words of the other side's display name (S3 words, its stop words dropped) and that run holds all of the other side's extra words, of which there is at least one (acronym).
- (c) contains: one name holds all the words of the other (extra words, a list, a parent). Test: on the same plural-normalized sets (function words kept), one key holds all the words of the other.
- (d) other wording. Test: any other difference.

The classes are mechanical and come from the keys: class (a) is identical keys, not every pair at two sites. Pairs whose keys also differ by a word sit in another class even when what really separates them is the site: item 25 (class c; the site test finds two different sites); item 150 (class c; by reading: two Kaiser Permanente medical centers, Harbor City and San Jose, where the site is the unit's own name).

| Class | Pairs | Same | Different | Can't tell | Same of judged | Wilson 95% |
|---|---:|---:|---:|---:|---:|---|
| (a) site | 12 | 7 | 4 | 1 | 63.64% | 35.38-84.83 |
| (b) spelling | 14 | 14 | 0 | 0 | 100.00% | 78.47-100.00 |
| (c) contains | 29 | 11 | 11 | 7 | 50.00% | 30.72-69.28 |
| (d) other wording | 20 | 7 | 10 | 3 | 41.18% | 21.61-63.99 |
| All | 75 | 39 | 25 | 11 | 60.94% | 48.69-71.94 |

Every close pair:

| Item | Class | Verdict | Institution | Name A (context) | Name B (context) | Detail |
|---:|---|---|---|---|---|---|
| 6 | a | Different | Fujian Medical University | Department of Trauma Center/Emergency Surgery (The First Affiliated Hospital, Fujian Medical University) | Department of Trauma Center/Emergency Surgery (National Regional Medical Center, Binhai Campus of the First Affiliated Hospital, Fujian Medical University) | identical unit keys |
| 15 | a | Different | Southern Medical University | Department of Endocrinology and Metabolism (Southern Medical University Third Hospital) | Department of Endocrinology and Metabolism (Fengxian Central Hospital Affiliated to the Southern Medical University) | identical unit keys |
| 19 | a | Same | Moorfields Eye Hospital NHS Foundation Trust | NIHR Biomedical Research Centre for Ophthalmology (Moorfield Eye Hospital, NHS Foundation Trust, and UCL Institute of Ophthalmology) | NIHR Biomedical Research Centre for Ophthalmology (Moorfields Eye Hospital, NHS Foundation Trust and UCL Institute of Ophthalmology) | identical unit keys |
| 34 | a | Same | Capital Medical University | Department of Endocrinology (Beijing Tongren Hospital, Capital Medical University) | Department of Endocrinology (Beijing Chao-Yang Hospital, Capital Medical University) | identical unit keys |
| 40 | a | Can't tell | University of Toronto | Department of Family and Community Medicine (University of Toronto, Toronto) | Department of Family and Community Medicine (Women's College Hospital and University of Toronto) | identical unit keys |
| 67 | a | Same | Catholic University of Korea | Department of Ophthalmology (Yeouido St. Mary's Hospital, College of Medicine, The Catholic University of Korea) | Department of Ophthalmology (St. Vincent Hospital, College of Medicine, The Catholic University of Korea) | identical unit keys |
| 116 | a | Different | Charles University | Department of Internal Medicine (Second Faculty of Medicine, Charles University, Prague) | Department of Internal Medicine (Faculty Hospital Kralovske Vinohrady, Center for Research in Diabetes, Metabolism and Nutrition, Charles University Third Faculty of Medicine) | identical unit keys |
| 125 | a | Same | Chinese PLA General Hospital | Department of Endocrinology (Chinese PLA General Hospital) | Department of Endocrinology (the Fourth Medical Centre, Chinese PLA General Hospital) | identical unit keys |
| 141 | a | Same | Tongji University | Department of Endocrinology and Metabolism (Shanghai Tenth People's Hospital, Tongji University School of Medicine) | Department of Endocrinology and Metabolism (Tongji Hospital, School of Medicine, Tongji University) | identical unit keys |
| 143 | a | Same | Yonsei University | Department of Ophthalmology (Institute of Vision Research, Severance Hospital, Yonsei University College of Medicine) | Department of Ophthalmology (College of Medicine, Yonsei University) | identical unit keys |
| 162 | a | Same | Huazhong University of Science and Technology | Department of Ophthalmology (The Central Hospital of Wuhan, Tongji Medical College, Huazhong University of Science and Technology) | Department of Ophthalmology (Tongji Hospital, Huazhong University of Science and Technology) | identical unit keys |
| 165 | a | Different | Charité – Universitätsmedizin Berlin | Department of Cardiology (Campus Benjamin Franklin, Charite - Universitatsmedizin Berlin and Berlin Institute of Health) | Department of Cardiology (CVK) (Berlin Institute of Health Center for Regenerative Therapies (BCRT), German Centre for Cardiovascular Research (DZHK) partner site Berlin, Charite Universitatsmedizin Berlin) | identical unit keys |
| 14 | b | Same | Western University of Health Sciences | Departments of Translational Research (College of Osteopathic Medicine of the Pacific, Western University of Health Sciences) | Department of Translational Research (College of Osteopathic Medicine of the Pacific, Western University of Health Sciences) | plural |
| 35 | b | Same | University of Jyväskylä | Faculty of Sports and Health Sciences (University of Jyvaskyla, Jyvaskyla) | Faculty of Sport and Health Sciences (University of Jyvaskyla, Jyvaskyla) | plural |
| 43 | b | Same | University Hospital of North Norway | Norwegian Centre for eHealth Research (University Hospital of North Norway) | Norwegian Centre for E-health Research (University Hospital of North Norway) | hyphenation |
| 47 | b | Same | University of Genoa | Department of Neuroscience, Rehabilitation, Ophtalmology, Genetics, Maternal and Child Health (University of Genova) | Department of Neuroscience, Rehabilitation, Ophthalmology, Genetics, Maternal and Child Health (University Of Genoa, Genoa) | spelling: ophtalmology / ophthalmology |
| 56 | b | Same | University of Bonn | Bonn-Aachen International Center for IT (Rheinische Friedrich-Wilhelms-Universitat Bonn) | Bonn-Aachen International Center for Information Technology (B-IT) (Universitat Bonn) | acronym: it |
| 65 | b | Same | Harvard T.H. Chan School of Public Health | Department of Global Health and Population and Department of Epidemiology (Harvard TH Chan School of Public Health) | Departments of Global Health and Population and Epidemiology (Harvard TH Chan School of Public Health) | plural |
| 71 | b | Same | University of Leicester | NIHR Leicester Biomedical Research Centre (University Hospitals of Leicester NHS Trust and the University of Leicester) | National Institute for Health Research (NIHR) Leicester Biomedical Research Centre (University Hospitals of Leicester NHS Trust and the University of Leicester) | acronym: nihr |
| 76 | b | Same | Harvard University | Departments of Global Health and Population (Harvard TH Chan School of Public Health, USA (JPGR)) | Department of Global Health and Population (Harvard University) | plural |
| 83 | b | Same | Baylor College of Medicine | Interdisciplinary Consortium for Advanced Motion Performance (iCAMP) (Division of Vascular Surgery and Endovascular Therapy, Michael E. DeBakey Department of Surgery, Baylor College of Medicine) | Interdisciplinary Consortium on Advanced Motion Performance (iCAMP) (Michael E. DeBakey Department of Surgery, Baylor College of Medicine) | function word: on |
| 101 | b | Same | Academia Sinica | Institute of Information Science (Academia Sinica) | Institution of Information Science (Academia Sinica) | spelling: institute / institution |
| 106 | b | Same | Medical University of Vienna | Department of Ophthalmology and Optometry (Medical University of Vienna, Vienna) | Department of Ophthalmology and Optometrics (Medical University of Vienna) | spelling: optometry / optometric |
| 158 | b | Same | University of Pennsylvania | Department of Biostatistcs, Epidemiology and Informatics (Perelman School of Medicine, University of Pennsylvania) | Department of Biostatistics, Epidemiology and Informatics (Perelman School of Medicine, University of Pennsylvania) | spelling: biostatistc / biostatistic |
| 160 | b | Same | Imperial College London | Department of Electrical and Electronical Engineering (Imperial College London) | Department of Electrical and Electronic Engineering (Imperial College London, London) | spelling: electronical / electronic |
| 172 | b | Same | Xuzhou Medical University | School of Medical Informatics and Engineering (Xuzhou Medical University, Xuzhou) | School of Medical Information and Engineering (Xuzhou Medical University, Xuzhou) | spelling: informatic / information |
| 3 | c | Different | First Affiliated Hospital of GuangXi Medical University | Department of Endocrinology (The First Affiliated Hospital of Guangxi Medical University) | Department of Geriatric Endocrinology and Metabolism (The First Affiliated Hospital of Guangxi Medical University) | extra words: geriatric metabolism |
| 18 | c | Different | University of Helsinki | Translational Immunology (Research Programs Unit, University of Helsinki) | Translational Immunology Research Program (Research Programs Unit, University of Helsinki, Helsinki) | extra words: program research |
| 22 | c | Different | University of Macau | State Key Laboratory of Mechanism and Quality Research in Chinese Medicine (Institute of Chinese Medical Sciences, University of Macau) | State Key Laboratory of Quality Research in Chinese Medicine (Institute of Chinese Medical Sciences, University of Macau) | extra words: mechanism |
| 25 | c | Different | Shanghai Jiao Tong University | Department of Endocrinology and Metabolism (Shanghai Sixth People's Hospital Affiliated to Shanghai Jiao Tong University School of Medicine, Shanghai Diabetes Institute, Shanghai Clinical Centre for Diabetes, Shanghai International Joint Laboratory of Intelligent Prevention and Treatment for Metabolic Diseases) | Department of Endocrinology (Shanghai General Hospital, School of Medicine, Shanghai Jiao Tong University) | extra words: metabolism |
| 26 | c | Same | Bharti Hospital | Endocrinology (Bharti Hospital) | Department of Endocrinology (Bharti Hospital) | extra words: department |
| 27 | c | Different | King's College London | King's Health Partners and British Heart Foundation Centre of Excellence (School of Cardiovascular & Metabolic Medicine and Sciences, King's College London, London) | British Heart Foundation Centre of Excellence (School of Cardiovascular Medicine and Sciences, King's College London, London) | extra words: health kings partners |
| 30 | c | Different | Sechenov University | Department of Obstetrics and Gynecology (I.M.Sechenov First Moscow State Medical University (Sechenov University)) | Department of Obstetrics, Gynecology, Perinatology and Reproductology (Institute of Professional Education, Federal State Autonomous Educational Institution of Higher Education, I.M. Sechenov First Moscow State Medical University of the Ministry of Health of the Russian Federation) | extra words: perinatology reproductology |
| 44 | c | Different | Mayo Clinic | Department of Cardiovascular Medicine (Mayo Clinic) | Department of Cardiovascular Diseases and Internal Medicine (Mayo Clinic, Rochester, Minnesota) | extra words: diseases internal |
| 52 | c | Can't tell | Johns Hopkins University | Division of Endocrinology, Diabetes & Metabolism (The Johns Hopkins University) | Division of Endocrinology (Diabetes & Metabolism Johns Hopkins University School of Medicine) | extra words: diabetes metabolism |
| 55 | c | Can't tell | Louis Stokes Cleveland VA Medical Center | Louis Stokes Veterans Affairs Medical Center () | Louis Stokes Cleveland Veterans Affair Medical Center () | extra words: cleveland |
| 61 | c | Can't tell | University of Virginia | Division of Pediatric Endocrinology and Center for Diabetes Technology (University of Virginia, School of Medicine) | Division of Pediatric Endocrinology (Department of Pediatrics School of Medicine, University of Virginia) | extra words: center diabetes technology |
| 66 | c | Same | Instituto de Investigación Biomédica de Málaga | Instituto de Investigacion Biomedica de Malaga (IBIMA)- Plataforma BIONAND () | Instituto de Investigacion Biomedica de Malaga y Plataforma en Nanomedicina-IBIMA Plataforma BIONAND () | extra words: en ibima nanomedicina y |
| 68 | c | Same | New York University | College of Nursing (New York University, New York) | Rory Meyers College of Nursing (New York University, New York) | extra words: meyers rory |
| 72 | c | Same | Liverpool Heart and Chest Hospital | Liverpool Centre for Cardiovascular Science (University of Liverpool and Liverpool Heart & Chest Hospital) | Liverpool Centre for Cardiovascular Sciences at University of Liverpool (Liverpool John Moores University and Liverpool Heart and Chest Hospital) | extra words: university |
| 73 | c | Same | Manipal Academy of Higher Education | Department of General Medicine (Kasturba Medical College, Manipal Academy of Higher Education, Manipal) | Department of Medicine (Kasturba Medical College, Manipal University) | extra words: general |
| 77 | c | Different | Massachusetts General Hospital | Department of Orthopaedic Surgery (Massachusetts General Hospital) | Department of Surgery (Massachusetts General Hospital and Harvard Medical School, 340 Thier Research Building) | extra words: orthopedic |
| 90 | c | Same | University College London | Institute of Health Informatics (University College London, London) | Health Data Research UK and Institute of Health Informatics (University College London, London) | extra words: data research uk |
| 102 | c | Can't tell | Centre Hospitalier Universitaire de Lille | Department of Diabetology (University Hospital) | Department of Diabetology, Endocrinology, Metabolism and (Nutrition, Lille University Hospital, CHU Lille) | extra words: endocrinology metabolism |
| 107 | c | Can't tell | University Hospital Coventry | Warwickshire Institute for the Study of Diabetes (Endocrinology and Metabolism Centre, University Hospitals Coventry and Warwickshire) | Warwickshire Institute for the Study of Diabetes, Endocrinology and Metabolism (University Hospitals Coventry and Warwickshire) | extra words: endocrinology metabolism |
| 110 | c | Can't tell | Weill Cornell Medicine-Qatar | Genetic Medicine (Weill Cornell Medicine-Qatar, Qatar Foundation) | Department of Genetic Medicine (Weill Cornell Medicine) | extra words: department |
| 122 | c | Different | University of Illinois Chicago | Department of Family Medicine (University of Illinois Chicago, Chicago) | Department of Medicine (University of Illinois at Chicago, Chicago) | extra words: family |
| 133 | c | Same | Beijing Tongren Hospital | Beijing Tongren Hospital; Capital Medical University; Beijing Institute of Ophthalmology; Beijing () | Beijing Institute of Ophthalmology (Beijing Tongren Eye Center, Beijing Tongren Hospital, Capital Medical University) | extra words: capital medical university |
| 134 | c | Same | University of Southern California | Suzanne Dworak-Peck School of Social Work (University of Southern California) | School of Social Work (University of Southern California) | extra words: dworak peck suzanne |
| 137 | c | Can't tell | The University of Sydney | Westmead Applied Research Centre (Faculty of Medicine and Health, University of Sydney, Sydney) | Westmead Applied Research Centre and Faculty of Medicine and Health (The University of Sydney, Sydney) | extra words: faculty health medicine |
| 150 | c | Different | Kaiser Permanente | Kaiser Permanente Medical Center (Harbor City) | San Jose Medical Center (Kaiser Permanente) | extra words: jose san |
| 152 | c | Same | Chongqing University | Key Laboratory of Biorheological Science and Technology (Ministry of Education, Bioengineering College, Chongqing University, Chongqing) | Key Laboratory of Biorheological Science and Technology of Ministry of Education (Chongqing University, Chongqing) | extra words: education ministry |
| 164 | c | Same | Moorfields Eye Hospital | NIHR Moorfields Biomedical Research Centre (Moorfields Eye Hospital) | Moorfields Biomedical Research Centre (Moorfields Eye Hospital) | extra words: nihr |
| 169 | c | Same | National Yang Ming Chiao Tung University | Institute of Clinical Medicine (National Yang Ming Chiao Tung University) | Institute of Clinical Medicine and Faculty of Medicine (National Yang Ming Chiao Tung University) | extra words: faculty |
| 174 | c | Different | Southwest Medical University | Department of Clinical Pharmacy (School of Pharmacy, Southwest Medical University) | Department of Pharmacy (The Affiliated Hospital, Southwest Medical University) | extra words: clinical |
| 8 | d | Same | Duke University | Division of Endocrinology, Metabolism, and Nutrition (Duke University School of Medicine) | Division of Endocrinology, Diabetes and Metabolism (Department of Medicine, Duke University School of Medicine) | words only in A: nutrition; only in B: diabetes |
| 21 | d | Different | Leibniz Institute on Aging - Fritz Lipmann Institute (FLI) | Molecular Biology Lab (Leibniz Institute on Aging-Fritz-Lipmann-Institute) | Biology of Ageing Lab (Leibniz Institute on Aging-Fritz-Lipmann-Institute) | words only in A: molecular; only in B: ageing |
| 29 | d | Different | Umm al-Qura University | Department of Computer Engineering (Umm Al-Qura University) | Department of Electrical Engineering (Umm Al-Qura University) | words only in A: computer; only in B: electrical |
| 39 | d | Different | Steno Diabetes Centers | Steno Diabetes Center Odense () | Steno Diabetes Center North Denmark () | words only in A: odense; only in B: denmark north |
| 46 | d | Same | Stanford University | Department of Anesthesiology, Perioperative and Pain Medicine (Stanford University) | Department of Anesthesia, Pain and Perioperative Medicine (Stanford University School of Medicine) | words only in A: anesthesiology; only in B: anesthesia |
| 49 | d | Same | Arsenal.IT Veneto's Research Centre for eHealth Innovation | Clinical Psychologist of Arsenal.IT Veneto's Research Centre for eHealth Innovation () | Project Manager of Arsenal.IT Veneto's Research Centre for eHealth Innovation () | words only in A: clinical psychologist; only in B: manager project |
| 54 | d | Different | Xinjiang University | School of Physical Science and Technology (Xinjiang University) | School of Computer Science and Technology (Xinjiang University) | words only in A: physical; only in B: computer |
| 57 | d | Different | University of California San Diego | Department of Family Medicine (University of California San Diego) | Family and Community Medicine (University of California San Diego Health) | words only in A: department; only in B: community |
| 59 | d | Can't tell | Vall d'Hebron Institut de Recerca | Diabetes and Metabolism Research Unit (Vall d'Hebron Research Institute) | Diabetes and Metabolism Research Group (VHIR, Endocrinology Department, Vall d'Hebron University Hospital, Autonomous University Barcelona) | words only in A: unit; only in B: group |
| 88 | d | Same | University of the Witwatersrand | Division of Epidemiology and Biostatistics (School of Public Health, Faculty of Health Sciences, University of the Witwatersrand) | Department of Epidemiology and Biostatistics (School of Public Health, University of the Witwatersrand) | words only in A: division; only in B: department |
| 117 | d | Same | Shandong Medical and Pharmaceutical University | College of Traditional Chinese Medicine (Binzhou Medical University) | School of Traditional Chinese Medicine (Binzhou Medical University) | words only in A: college; only in B: school |
| 121 | d | Same | Guangzhou University of Chinese Medicine | Guangzhou University of Traditional Chinese Medicine () | School of Traditional Chinese Medicine (Guangzhou University of Chinese Medicine, Guangzhou) | words only in A: guangzhou university; only in B: school |
| 126 | d | Different | Universitas Gadjah Mada | Department of Health Policy and Management (Faculty of Medicine, Public Health and Nursing, Universitas Gadjah Mada) | Center for Health Policy and Management (Universitas Gadjah Mada) | words only in A: department; only in B: center |
| 127 | d | Can't tell | Tel Aviv University | Gray Faculty of Medicine (Tel Aviv University, Tel Aviv) | Sackler Faculty of Medicine (Tel Aviv University, Tel Aviv) | words only in A: gray; only in B: sackler |
| 144 | d | Same | Hong Kong Polytechnic University | Research Centre for SHARP Vision (RCSV) (The Hong Kong Polytechnic University) | Study Centre for SHARP Vision (The Hong Kong Polytechnic University, Hong Kong) | words only in A: research; only in B: study |
| 147 | d | Can't tell | Heinrich Heine University Düsseldorf | Division of Endocrinology and Diabetology (Faculty of Medicine, Heinrich Heine University) | Department of Endocrinology and Diabetology (Medical Faculty and University Hospital, Heinrich Heine University Dusseldorf) | words only in A: division; only in B: department |
| 148 | d | Different | Seoul National University Hospital | Department of Internal Medicine (Seoul National University Hospital, Seoul) | Department of Transdisciplinary Medicine (Institute of Convergence Medicine with Innovative Technology, Seoul National University Hospital, Seoul) | words only in A: internal; only in B: transdisciplinary |
| 159 | d | Different | Victor Babeș University of Medicine and Pharmacy Timișoara | Second Department of Internal Medicine (Victor Babes" University of Medicine and Pharmacy) | First Department of Internal Medicine (Victor Babes" University of Medicine and Pharmacy) | words only in A: second; only in B: first |
| 163 | d | Different | Islamic Azad University | Department of Electrical engineering (Faculty of mechanics, Electricity and Computer, Science and Research Branch, Islamic Azad University, Tehran) | Department of Control Engineering (South Tehran Branch, Islamic Azad University, Tehran) | words only in A: electrical; only in B: control |
| 166 | d | Different | Universidad Nacional Autónoma de México | Programa de Maestria y Doctorado en Ciencias Bioquimicas (Universidad Nacional Autonoma de Mexico (UNAM)) | Programa de Doctorado en Ciencias Biomedicas (Universidad Nacional Autonoma de Mexico (UNAM)) | words only in A: bioquimicas maestria y; only in B: biomedicas |

## 2. Sensitivity reading under the page's stated rule (not the official score)

The page's DIFFERENT rule ends: "different named sites or branches." (scripts/revision/unit_std_page.py RULES). Rule applied: a close pair judged Same is counted as Different when both sides name a site (the standardized unit's site key, or a context segment holding a site word) and no site of one side is a site of the other (equal after plural normalization, one spelling variant apart, or one holding all words of the other).

Pairs judged Same that name two different sites (4):

- Item 34 (Capital Medical University): Department of Endocrinology (Beijing Tongren Hospital, Capital Medical University) / Department of Endocrinology (Beijing Chao-Yang Hospital, Capital Medical University)
- Item 67 (Catholic University of Korea): Department of Ophthalmology (Yeouido St. Mary's Hospital, College of Medicine, The Catholic University of Korea) / Department of Ophthalmology (St. Vincent Hospital, College of Medicine, The Catholic University of Korea)
- Item 141 (Tongji University): Department of Endocrinology and Metabolism (Shanghai Tenth People's Hospital, Tongji University School of Medicine) / Department of Endocrinology and Metabolism (Tongji Hospital, School of Medicine, Tongji University)
- Item 162 (Huazhong University of Science and Technology): Department of Ophthalmology (The Central Hospital of Wuhan, Tongji Medical College, Huazhong University of Science and Technology) / Department of Ophthalmology (Tongji Hospital, Huazhong University of Science and Technology)

- Item 19 (class a, judged Same) not recounted: the two site keys name one site (they differ only in spelling).
- Item 125 (class a, judged Same) not recounted: one standardized unit has no site key, and its context names no site other than one the other side names (or the institution itself).
- Item 143 (class a, judged Same) not recounted: one standardized unit has no site key, and its context names no site other than one the other side names (or the institution itself).

With these counted as Different: 35 of 64 judged Same (54.69%, Wilson 95% CI 42.57-66.27); 46.67% if Can't tell counts as not same. The official missed-merge rate stays 60.94%.

## 3. Merged pairs judged Different or Can't tell

- Item 11, Different (Abu Dhabi University; standardized unit of 4 member units, 2 written names): 'Department of Electrical and Computer Engineering' (Abu Dhabi University, Abu Dhabi) / 'Electrical and Computer Engineering Department' (Abu Dhabi University).
  - Flags from the data: word_order.
  - What it shows: The same words in another order ('Department of Electrical and Computer Engineering' and 'Electrical and Computer Engineering Department') at one university, with the same rest of the affiliation; nothing in the text separates them.
  - Rule: S3 (word order ignored). The merge follows the rules; no fault of a rule is visible.
- Item 20, Different (New York University; standardized unit of 9 member units, 2 written names): 'Department of Ophthalmology' (New York University, New York) / 'New York University Department of Ophthalmology' (NYU Langone Health).
  - Flags from the data: institution_name_removed.
  - What it shows: 'Department of Ophthalmology' (New York University) and 'New York University Department of Ophthalmology' (context 'NYU Langone Health'). NYU Langone Health is the university's academic medical center; the other members of the standardized unit are written with NYU (Grossman) School of Medicine.
  - Rule: S3 step 0 (the institution's name removed from the start of the name). The context names NYU Langone Health, which holds no site word, so S4's site rule does not apply; whether it is a different named site is the rater's reading.
- Item 112, Can't tell (Icahn School of Medicine at Mount Sinai; standardized unit of 3 member units, 2 written names): 'Division of Endocrinology, Diabetes and Bone Disease and the Diabetes' (Obesity, Metabolism Institute, Icahn School of Medicine at Sinai) / 'Division of Endocrinology, Diabetes, and Bone Disease' (Icahn School of Medicine at Mount Sinai).
  - Flags from the data: repeat_dropped, name_with_comma.
  - What it shows: 'Division of Endocrinology, Diabetes and Bone Disease and the Diabetes' (context 'Obesity, Metabolism Institute, ...') and 'Division of Endocrinology, Diabetes, and Bone Disease'. The source names two units ('... and the Diabetes, Obesity, Metabolism Institute'); the shown name runs into the second.
  - Rule: S2 name continuation (it continued to the first segment holding 'and', which was inside the next unit's name) and S3 (a set of words, so the repeated 'diabetes' drops out). The division is very likely one unit; the shown name made it hard to tell.
- Item 132, Can't tell (University of Miami; standardized unit of 6 member units, 1 written name): 'Department of Medicine' (University of Miami Miller School of Medicine, Graduate Medical Education, Devision of Cardiology at JFK Medical Center) / 'Department of Medicine' (Leonard M. Miller School of Medicine, University of Miami, Miami).
  - Flags from the data: site_not_split.
  - What it shows: Both 'Department of Medicine' at the University of Miami; one context names 'Graduate Medical Education, Devision [sic] of Cardiology at JFK Medical Center' (a hospital in Atlantis, Florida), the other the Miller School of Medicine.
  - Rule: S4 details.site: the member names the site 'Devision of Cardiology at JFK Medical Center', but the key occurs with that one site only, so the rule joins it to the members that name no site.

## 4. Approximate population estimate

- Close pairs: 4,921 at 1,245 institutions, involving 6,346 standardized units (17.35% of the 36,584 named standardized units with network-series publications, the 100 drawn as merged pairs left out as in the draw (36,684 before that exclusion)).
- Close pairs that are one unit: about 2,999 (4,921 x 60.94%; Wilson interval carried 2,396-3,540); 2,559 if Can't tell counts as not same; 2,691 (2,095-3,261) under the sensitivity reading.
- Close pairs by class: (a) 968, (b) 290, (c) 2,370, (d) 1,293. Weighted by class: about 2,623 (range 1,578-3,580; close pairs of each class times that class's rate in the sample; the range adds the per-class Wilson bounds and is wider than a confidence interval).

Caveats:

- The 75 pairs were drawn with probability proportional to the two units' publications, one pair per institution first, so the rate is publication-weighted and spread over institutions; multiplying it by the count of pairs is approximate.
- Pairs are not units: one standardized unit can be in several close pairs, and pairs judged Same do not translate one to one into excess nodes.
- The frame covers close pairs only: one institution, one domain, unit keys with a token Jaccard of at least 0.5. Acronyms used alone or inside a longer name, translations and keys with a Jaccard below 0.5 are outside it; missed merges outside the frame are not estimated.
- The 100 standardized units drawn as merged pairs are left out of the frame, as in the draw.
- Class (b) in the population includes a few different units whose names are one or two letters apart, which the spelling test cannot tell from a typo: 'Department of Pediatric Hematology' and 'Department of Pediatric Rheumatology'; 'Serivicio de Neurologia' and 'Serivicio de Nefrologia'. All 14 sampled class (b) pairs were judged Same, so the sample is unaffected, but the 100% rate applied to class (b) in the class-weighted estimate is an upper bound.

## 5. Faults of rule S2 seen in the 175 items (for a possible rules v3; v2 stays frozen)

Found by detectors:

- Item 39 (kept_apart, side a): the institution's own name as the unit name (overlap 0.75): 'Steno Diabetes Center Odense'. Not a fault on reading: the Steno Diabetes Centers are a network of distinct centers (Odense, North Denmark); the overlap is the network's name, and the units are distinct.
- Item 39 (kept_apart, side b): the institution's own name as the unit name (overlap 0.60): 'Steno Diabetes Center North Denmark'. Not a fault on reading: the Steno Diabetes Centers are a network of distinct centers (Odense, North Denmark); the overlap is the network's name, and the units are distinct.
- Item 49 (kept_apart, side a): job title taken as the unit name: 'Clinical Psychologist of Arsenal.IT Veneto's Research Centre for eHealth Innovation'.
- Item 49 (kept_apart, side a): the institution's own name as the unit name (overlap 0.78): 'Clinical Psychologist of Arsenal.IT Veneto's Research Centre for eHealth Innovation'.
- Item 49 (kept_apart, side b): job title taken as the unit name: 'Project Manager of Arsenal.IT Veneto's Research Centre for eHealth Innovation'.
- Item 49 (kept_apart, side b): the institution's own name as the unit name (overlap 0.78): 'Project Manager of Arsenal.IT Veneto's Research Centre for eHealth Innovation'.
- Item 55 (kept_apart, side a): the institution's own name as the unit name (overlap 0.50): 'Louis Stokes Veterans Affairs Medical Center'.
- Item 55 (kept_apart, side b): the institution's own name as the unit name (overlap 0.62): 'Louis Stokes Cleveland Veterans Affair Medical Center'.
- Item 66 (kept_apart, side a): the institution's own name as the unit name (overlap 0.71): 'Instituto de Investigacion Biomedica de Malaga (IBIMA)- Plataforma BIONAND'.
- Item 102 (kept_apart, side b): name ends with a connecting word: 'Department of Diabetology, Endocrinology, Metabolism and'.
- Item 121 (kept_apart, side a): the institution's own name as the unit name (overlap 0.80): 'Guangzhou University of Traditional Chinese Medicine'.
- Item 133 (kept_apart, side a): semicolon list taken as one name: 'Beijing Tongren Hospital; Capital Medical University; Beijing Institute of Ophthalmology; Beijing'.

Found by reading the items:

- Items 27, 61, 65, 90, 137, 169, 63, 64: two units joined by 'and' taken as one name (the most frequent S2 pattern among the 75 close pairs). Close pairs 27 'King's Health Partners and British Heart Foundation Centre of Excellence', 61 'Division of Pediatric Endocrinology and Center for Diabetes Technology', 65 'Department of Global Health and Population and Department of Epidemiology', 90 'Health Data Research UK and Institute of Health Informatics', 137 'Westmead Applied Research Centre and Faculty of Medicine and Health', 169 'Institute of Clinical Medicine and Faculty of Medicine'; merged pairs 63 'Department of Radiology and BRIC', 64 'School of Optometry and Ophthalmology and the Eye Hospital'. Items 41 and 111 (below) are the case where one of the two is the institution's own name.
- Item 146: another organization named before the institution taken as the unit name. 'Cincinnati Children's Hospital Medical Center' as a unit of the University of Cincinnati.
- Item 131: another organization named before the institution taken as the unit name. 'CHU Lille' as a unit of the research unit METRICS (ULR 2694); the university before it is skipped as the parent organization.
- Items 41, 111: the institution's own name joined to a partner's name by 'and' taken as the unit name. 'Madras Diabetes Research Foundation and Dr. Mohan's Diabetes Specialities Centre' (one name per institution of the pair; the joined name matches neither).
- Items 52, 107: a name holding commas cut at a comma: the continuation stops because the next segment holds a unit word. 52: 'Division of Endocrinology, Diabetes & Metabolism Johns Hopkins University School of Medicine' (no comma before the university) gives 'Division of Endocrinology'; 107: 'Warwickshire Institute for the Study of Diabetes, Endocrinology and Metabolism Centre' gives 'Warwickshire Institute for the Study of Diabetes'.
- Item 112: the name continuation runs into the next unit's name. 'Division of Endocrinology, Diabetes and Bone Disease and the Diabetes' (the source continues ', Obesity, Metabolism Institute').
- Item 102: a stray comma in the source ends the name after 'and'. The source's 'Metabolism and, Nutrition' gives 'Department of Diabetology, Endocrinology, Metabolism and'.
- Item 140: a department written without a unit word is not taken as the most specific unit. 'Yale School of Medicine, Pediatrics' gives 'Yale School of Medicine'.
- Item 150: a medical center named by its city: the city is read as an address part. 'Kaiser Permanente Medical Center, Harbor City' gives 'Kaiser Permanente Medical Center' (key 'center medical' after S3 step 0), a name that fits any of the institution's medical centers.
- Item 165: S2 details.site: a research center read as a site through the phrase 'health center'. 'Berlin Institute of Health Center for Regenerative Therapies (BCRT)' is the site of 'Department of Cardiology (CVK)'.
- Item 33: S2 text cleaning: a number glued to a name is not removed. '37581Singapore General Hospital' (the institution itself) is read as a site.

Author names recorded by the explorer review (docs/revision/TASKS.md, entry 2026-11-30 (11:40 CST), before the 11:45 entry). The entry says 14 standardized units and lists 15 ids (11, then 2 with the name before a department, then 2 more found in that review); all 15 are listed. Names are withheld here because they are personal names.

| Standardized unit | Case | Institution | Publications | In the hand check |
|---|---|---|---:|---|
| sua713c181a76e | an author's name taken as the unit name | Affiliated Hospital of Hangzhou Normal University | 1 | no |
| sucd9ff9101584 | an author's name taken as the unit name | Affiliated Hospital of Hangzhou Normal University | 1 | no |
| su2f4be952b5ba | an author's name taken as the unit name | Suzhou Hospital of Integrated Traditional Chinese and Western Medicine | 1 | no |
| sua0be76190c7f | an author's name taken as the unit name | Suzhou Hospital of Integrated Traditional Chinese and Western Medicine | 1 | no |
| sue29c2b4365a2 | an author's name taken as the unit name | University of Colorado System | 1 | no |
| su780fc37f8e64 | an author's name taken as the unit name | Tatyasaheb Kore Dental College and Research Centre | 1 | no |
| su517b7abd5757 | an author's name taken as the unit name | Antenor Orrego Private University | 1 | no |
| su923b82ecd063 | an author's name taken as the unit name | Antenor Orrego Private University | 1 | no |
| sub1a5f7490735 | an author's name taken as the unit name | Antenor Orrego Private University | 1 | no |
| su5451dfa11667 | an author's name taken as the unit name | Iran University of Medical Sciences | 1 | no |
| su113ac6fa7f99 | an author's name taken as the unit name | Twin Health | 1 | no |
| su5b9c71fc239d | an author's name before a department taken into the unit name | Nanjing Medical University | 1 | no |
| sue7b6f99dd001 | an author's name before a department taken into the unit name | Nanjing Medical University | 1 | no |
| suc082074fae20 | an author's name before a department taken into the unit name | Nanjing Medical University | 1 | no |
| sua67dea37eb40 | an author's name before a department taken into the unit name | Nanjing Medical University | 1 | no |
| sucf6814094047 | an eponym in quotes (no author) kept; S2 cut its closing quote | School of Pharmacy | 1 | no |
| su2baea51a8566 | two units differing only in the case of an acronym (NIVEL / Nivel) | Netherlands Institute for Health Services Research | 1 | no |
| su4877b5d79c20 | two units differing only in the case of an acronym (NIVEL / Nivel) | Netherlands Institute for Health Services Research | 1 | no |
