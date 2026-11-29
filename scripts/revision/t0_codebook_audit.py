"""T0: does the 13-domain codebook need new domains?

Read-only audit of all 67,973 affiliation strings of the submitted analysis. Each string is
cleaned into a labeling unit (e-mail, Ringgold and footnote markers removed), its first
affiliation is split into segments, and the most specific segment that names a discipline
(lab/unit < division < department < school/institute/centre < organization) decides the
unit type, tagged with a fine-grained keyword family. Strings that name no discipline get an
organization type (company, hospital, medical school, university, research institute,
government, insufficient information).

The families are a descriptive device for sizing candidate domains. They are not labels.

Inputs (frozen, read only): data/llm/inputs/affiliation_occurrences.parquet,
data/llm/results/affiliation_classifications.parquet.
Outputs: outputs_v2/t0_codebook_audit/.

Usage: python scripts/revision/t0_codebook_audit.py [project_root]
"""

from __future__ import annotations

import html
import re
import sys
import unicodedata
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------------------------------
# Keyword families. Each entry: family -> (v1 status, regex). Overlapping matches are
# resolved by keeping the longer span, so specific patterns ("cardiac surgery",
# "biomedical informatics", "clinical chemistry") override the generic ones they contain.
# v1 status: "named" = the v1 label descriptions name this type; "unnamed" = they do not.
# ---------------------------------------------------------------------------------------
FAMILIES: dict[str, tuple[str, str]] = {
    # Technical and quantitative
    "computing_ai": (
        "named",
        r"computer|computing|computation(?!al biol)|artificial intelligence"
        r"|machine learning|deep learning|data science|data scien|software|intelligent"
        r"|robotic|information (?:science|technolog|system|engineering)|cyber|automat"
        r"|informatica\b|informatique|informatik|\bai\b|big data|data mining"
        r"|pattern recognition|signal and information|\bcse\b|\bece\b|\beee\b"
        r"|computacion|computacional|information and communication technolog"
        r"|\bict\b|information management|data management|analytics"
        r"|computer vision|machine vision",
    ),
    "electrical_electronic": (
        "named",
        r"electric|electronic|elektro|telecommunicat|signal processing"
        r"|communication engineering|control engineering|instrumentation",
    ),
    "biomedical_engineering": (
        "named",
        r"biomedical engineering|bioengineering|bio-engineering"
        r"|medical engineering|clinical engineering|biomedical technolog",
    ),
    "engineering_other": (
        "named",
        r"engineer|engenharia|ingenier|ingegneria|ingenieur|mechanical"
        r"|materials science|chemical engineering|industrial engineering",
    ),
    "informatics": (
        "named",
        r"(?:bio)?medical informatics|health informatics|clinical informatics"
        r"|nursing informatics|biomedical informatics|informatics\b|health information"
        r"|medical information|digital health|digital medicine|telemedicine|telehealth"
        r"|e-?health|m-?health|medical record|health record"
        r"|health information management",
    ),
    "statistics_biostatistics": ("unnamed", r"statistic|biometr|estadistic|statistik"),
    "mathematics_physics": ("unnamed", r"mathemat|\bphysics|applied math|operations research"),
    "bioinformatics_compbio": (
        "unnamed",
        r"bioinformatic|computational biology|systems biology"
        r"|computational genomics|computational medicine",
    ),
    # Diabetes-related specialties named by v1
    "endocrinology_diabetes": (
        "named",
        r"endocrin|endokrin|diabet|metabol|obesity|thyroid|lipid"
        r"|lipoprotein|nutrition and metabolism",
    ),
    "cardiometabolic": ("named", r"cardiometabol|cardio-metabol|cardiovascular and metabol"),
    "ophthalmology_vision": (
        "named",
        r"ophthalm|ophtalm|oftalm|\beye\b|retina|optometr|\bvision"
        r"|ocular|visual science",
    ),
    "cardiology_cardiovascular": ("named", r"cardio|cardiac|(?<!sacred )heart|coronary|cardiol"),
    "nephrology_renal": ("named", r"nephro|renal|kidney|dialysis|nefrolog"),
    "neurology_neuroscience": (
        "named",
        r"neurolog|neurosc|neuro(?!surg)|\bbrain\b(?! korea)|stroke",
    ),
    "vascular_angiology": ("named", r"vascular|angiolog"),
    "pediatrics": ("named", r"pediatr|paediatr|pediatric|\bchild|infant|neonat|adolescen"),
    "obstetrics_gynecology": (
        "named",
        r"obstet|gynaec|gynec|ginecolog|maternal|reproduct|fertility"
        r"|perinatal|women.?s health|women and children",
    ),
    "internal_medicine": (
        "named",
        r"internal medicine|medicina interna|innere medizin|general medicine"
        r"|general internal|hospital medicine|medizinische klinik"
        r"|\b(?:department|dept\.?|division|section|service|unit|clinic|departamento"
        r"|dipartimento) (?:of |de |di )?(?:internal |general )?medicine\b",
    ),
    "family_primary_care": (
        "named",
        r"family medicine|family practice|primary care|primary health"
        r"|general practi|medicina familiar|medecine generale|allgemeinmedizin",
    ),
    # Clinical specialties v1 does not name
    "geriatrics_ageing": ("unnamed", r"geriatr|gerontol|\bageing|\baging"),
    "emergency_critical_anesthesia": (
        "unnamed",
        r"emergency|critical care|intensive care|anesth"
        r"|anaesth|perioperative|resuscitation|\bicu\b",
    ),
    "surgery_general": (
        "unnamed",
        r"surg|chirurg|cirug|cirurg|thoracic surg|bariatric|transplant"
        r"|(?:gastrointestinal|colorectal|hepatobiliary|hepato-biliary|pancreatic"
        r"|breast|plastic|endocrine|general) surg",
    ),
    "cardiac_vascular_neuro_surgery": (
        "unnamed",
        r"(?:cardiac|cardiothoracic|cardiovascular|vascular"
        r"|heart)[ -]?(?:and thoracic )?surg|neurosurg",
    ),
    "orthopedics_trauma": ("unnamed", r"orthop|traumatolog|spine"),
    "urology_andrology": ("unnamed", r"urolog|androl"),
    "oncology_hematology": (
        "unnamed",
        r"oncolog|cancer|tumou?r|radiotherap|radiation oncology"
        r"|hematol|haematol|leukemia|leukaemia",
    ),
    "gastro_hepatology": ("unnamed", r"gastro|hepatol|hepatob|\bliver\b|digestive|endoscop"),
    "pulmonary_respiratory": ("unnamed", r"pulmon|respirat|\blung|\bthoracic|\bchest\b|pneumolog"),
    "infectious_disease": ("unnamed", r"infectio|infectious|\bhiv\b|tubercul|tropical medicine"),
    "immunology_allergy_rheumatology": ("unnamed", r"immunol|allerg|rheumat"),
    "dermatology": ("unnamed", r"dermatol|\bskin\b"),
    "otolaryngology": ("unnamed", r"otolaryng|otorhino|\bent\b|head and neck|\baudiolog"),
    "podiatry_foot_wound": ("unnamed", r"podiatr|\bfoot\b|wound|chiropod"),
    "radiology_imaging": (
        "unnamed",
        r"radiolog|imaging|nuclear medicine|ultrason|ultrasound"
        r"|radiograph|medical physics|diagnostic radiol|radiodiagn",
    ),
    "pathology_laboratory": (
        "unnamed",
        r"patholog(?!ical)|laboratory medicine|clinical laborator"
        r"|clinical chemistry|clinical biochemistry|transfusion|clinical pathol"
        r"|medical laborator|laboratory science",
    ),
    "dentistry_oral": (
        "unnamed",
        r"\bdent|\boral\b|stomatolog|periodont|maxillofacial|orthodont"
        r"|odontolog|endodont",
    ),
    "pharmacy_pharmaceutical": (
        "unnamed",
        r"pharmacy|pharmaceut|pharmacist|farmac|pharmazie"
        r"|medicinal chemistry|drug discovery|drug development",
    ),
    "pharmacology_toxicology": ("unnamed", r"pharmacolog|toxicolog|pharmacogen|pharmacokin"),
    "traditional_integrative": (
        "unnamed",
        r"traditional chinese|chinese medicine|\btcm\b"
        r"|integrative medicine|integrated traditional|ayurved|herbal"
        r"|korean medicine|kampo|acupunct|complementary|\bunani|homeopath"
        r"|materia medica|traditional medicine|ethnomedic",
    ),
    "medical_education": (
        "unnamed",
        r"medical education|health professions education"
        r"|education and research in medicine",
    ),
    # Allied health named by v1
    "nursing_midwifery": ("named", r"nursing|\bnurse|midwif|enfermer|enfermagem|krankenpflege"),
    "diabetes_education": ("named", r"diabetes education|patient education"),
    "nutrition_dietetics": ("named", r"nutri|dietet|\bdiet\b|food"),
    "exercise_sport": (
        "named",
        r"kinesiol|exercise|\bsport|physical activity|physical education"
        r"|human movement|movement science",
    ),
    "rehabilitation_physio": (
        "named",
        r"rehabilit|physiotherap|physical therap|occupational therap"
        r"|physical medicine|speech therap",
    ),
    "psychology_psychiatry": (
        "named",
        r"psychiat|psycholog|mental health|behavio(?:u)?r|psychosom"
        r"|addiction|psychotherap",
    ),
    # Population health
    "public_health_epidemiology": (
        "named",
        r"public health|epidemiol|preventive|prevention"
        r"|population health|community health|global health"
        r"|environmental health|occupational health|social medicine"
        r"|community medicine|salud publica|saude publica|hygiene"
        r"|health promotion|social determinants|health equity"
        r"|health disparit|population science",
    ),
    "health_services_policy_econ": (
        "unnamed",
        r"health services research|health service research"
        r"|health services,? (?:and|management|policy|administration)"
        r"|(?:department|school|division) of health services"
        r"|healthcare policy|quality management|clinical management research"
        r"|evaluative science"
        r"|health policy|health economics|health management"
        r"|health ?care management|health administration"
        r"|health systems|outcomes research|health technology assessment"
        r"|implementation science|quality improvement|patient safety"
        r"|health care (?:policy|delivery)|health research and policy"
        r"|value-based|health care research",
    ),
    # Basic and life sciences
    "biochemistry_molecular_cell": (
        "unnamed",
        r"biochem|molecular|cell biology|cellular|biophys"
        r"|structural biology|proteom|metabolom",
    ),
    "genetics_genomics": ("unnamed", r"genetic|genomic|genome|\bomics"),
    "physiology_anatomy": ("unnamed", r"physiolog|anatom|histolog"),
    "microbiology_virology": ("unnamed", r"microbiol|virolog|bacteriol|parasitol|microbiome"),
    "biology_life_sciences": (
        "unnamed",
        r"biology|biological|life science|bioscience|zoolog|botan"
        r"|ecology|biotechnol|biomedical science|basic medical science"
        r"|experimental medicine|translational medicine|regenerative medicine",
    ),
    "chemistry": ("unnamed", r"chemi|chemistry"),
    # Social sciences and other fields
    "business_management_economics": (
        "unnamed",
        r"business|management|economic|finance|accounting"
        r"|marketing|commerce|entrepreneur",
    ),
    "social_sciences_humanities_law": (
        "unnamed",
        r"sociolog|anthropolog|social science|social work"
        r"|philosoph|ethic|\bhistory|\blaw\b|legal|linguist"
        r"|communication (?:studies|science)|school of communication"
        r"|\bmedia\b|journalism|geograph|politic|humanities"
        r"|(?:faculty|school|college|department|institute) of education"
        r"|educational (?:science|research)|pedagog|teacher",
    ),
    "veterinary_agriculture": ("unnamed", r"veterinar|agricultur|animal science|fisheries"),
    "clinical_research_trials": (
        "unnamed",
        r"clinical trial|clinical research|clinical investigation"
        r"|translational research|research methods|evidence.based|cochrane",
    ),
    "library_information_services": ("unnamed", r"\blibrar"),
    "diabetes_patient_professional_org": (
        "unnamed",
        r"jdrf|breakthrough t1d|diabetes uk|diabetes association"
        r"|diabetes federation|diabetes society|diabetesmine|t1d exchange"
        r"|beyond type 1|diatribe|\beasd\b|diabetes canada",
    ),
}

# Draft codebook v2 (docs/revision/codebook_v2_draft.md): where each keyword family would go.
# Used only to size the proposed domains from this tally; the labels themselves come later.
FAMILY_TO_V2: dict[str, str] = {
    "computing_ai": "V01 Computing, AI & Engineering",
    "electrical_electronic": "V01 Computing, AI & Engineering",
    "biomedical_engineering": "V01 Computing, AI & Engineering",
    "engineering_other": "V01 Computing, AI & Engineering",
    "mathematics_physics": "V01 Computing, AI & Engineering",
    "informatics": "V02 Biomedical & Health Informatics",
    "bioinformatics_compbio": "V02 Biomedical & Health Informatics",
    "statistics_biostatistics": "V03 Statistics & Biostatistics",
    "endocrinology_diabetes": "V04 Endocrinology, Diabetes & Metabolism",
    "diabetes_patient_professional_org": "V04 Endocrinology, Diabetes & Metabolism",
    "ophthalmology_vision": "V05 Ophthalmology & Vision",
    "cardiology_cardiovascular": "V06 Diabetes Complications Specialties",
    "nephrology_renal": "V06 Diabetes Complications Specialties",
    "neurology_neuroscience": "V06 Diabetes Complications Specialties",
    "vascular_angiology": "V06 Diabetes Complications Specialties",
    "cardiometabolic": "V06 Diabetes Complications Specialties",
    "cardiac_vascular_neuro_surgery": "V06 Diabetes Complications Specialties",
    "podiatry_foot_wound": "V06 Diabetes Complications Specialties",
    "pediatrics": "V07 Pediatrics & Maternal Health",
    "obstetrics_gynecology": "V07 Pediatrics & Maternal Health",
    "internal_medicine": "V08 General & Internal Medicine, Primary Care",
    "family_primary_care": "V08 General & Internal Medicine, Primary Care",
    "geriatrics_ageing": "V08 General & Internal Medicine, Primary Care",
    "medical_education": "V08 General & Internal Medicine, Primary Care",
    "surgery_general": "V09 Surgery, Anesthesia & Critical Care",
    "orthopedics_trauma": "V09 Surgery, Anesthesia & Critical Care",
    "urology_andrology": "V09 Surgery, Anesthesia & Critical Care",
    "emergency_critical_anesthesia": "V09 Surgery, Anesthesia & Critical Care",
    "otolaryngology": "V09 Surgery, Anesthesia & Critical Care",
    "oncology_hematology": "V10 Other Medical Specialties",
    "gastro_hepatology": "V10 Other Medical Specialties",
    "pulmonary_respiratory": "V10 Other Medical Specialties",
    "infectious_disease": "V10 Other Medical Specialties",
    "immunology_allergy_rheumatology": "V10 Other Medical Specialties",
    "dermatology": "V10 Other Medical Specialties",
    "dentistry_oral": "V10 Other Medical Specialties",
    "radiology_imaging": "V11 Diagnostic Imaging & Laboratory Medicine",
    "pathology_laboratory": "V11 Diagnostic Imaging & Laboratory Medicine",
    "traditional_integrative": "V12 Traditional & Integrative Medicine",
    "nursing_midwifery": "V13 Nursing & Diabetes Education",
    "diabetes_education": "V13 Nursing & Diabetes Education",
    "nutrition_dietetics": "V14 Nutrition & Dietetics",
    "exercise_sport": "V15 Exercise, Rehabilitation & Lifestyle",
    "rehabilitation_physio": "V15 Exercise, Rehabilitation & Lifestyle",
    "psychology_psychiatry": "V16 Behavioral & Mental Health",
    "pharmacy_pharmaceutical": "V17 Pharmacy & Pharmacology",
    "pharmacology_toxicology": "V17 Pharmacy & Pharmacology",
    "public_health_epidemiology": "V18 Public Health, Epidemiology & Health Services",
    "health_services_policy_econ": "V18 Public Health, Epidemiology & Health Services",
    "org:government_agency": "V18 Public Health, Epidemiology & Health Services",
    "clinical_research_trials": "V19 Clinical & Translational Research",
    "biochemistry_molecular_cell": "V20 Basic & Life Sciences",
    "genetics_genomics": "V20 Basic & Life Sciences",
    "physiology_anatomy": "V20 Basic & Life Sciences",
    "microbiology_virology": "V20 Basic & Life Sciences",
    "biology_life_sciences": "V20 Basic & Life Sciences",
    "chemistry": "V20 Basic & Life Sciences",
    "org:company": "V21 Industry",
    "business_management_economics": "V22 Other Fields",
    "social_sciences_humanities_law": "V22 Other Fields",
    "veterinary_agriculture": "V22 Other Fields",
    "library_information_services": "V22 Other Fields",
    "org:hospital_health_system": "V23 Unit Not Specified",
    "org:medical_school": "V23 Unit Not Specified",
    "org:university": "V23 Unit Not Specified",
    "org:research_institute": "V23 Unit Not Specified",
    "org:unrecognized": "V23 Unit Not Specified",
}

# A segment that names a clinical research centre *for* a specialty ("Clinical Research Center
# for Precision Radiology") is typed by the specialty, so this family yields to any other in its
# segment.
YIELDING_FAMILIES = {"clinical_research_trials"}

# Organization types for strings that name no discipline.
ORG_TYPES: list[tuple[str, str]] = [
    (
        "company",
        r"\b(?:inc|incorporated|ltd|llc|gmbh|corp|(?<!medical )corporation|company|limited|plc|pty"
        r"|s\.?a\.?s|s\.?r\.?l|s\.?p\.?a|b\.?v|a/s|k\.k)\b\.?|co\., ?ltd|\bag\b$"
        r"|medtronic|dexcom|abbott|roche|novo nordisk|sanofi|eli lilly|\blilly\b|pfizer"
        r"|merck|astrazeneca|boehringer|bayer|novartis|janssen|johnson & johnson|google"
        r"|deepmind|verily|microsoft|\bibm\b|amazon|apple inc|philips|siemens|ge healthcare"
        r"|samsung|tencent|baidu|alibaba|huawei|insulet|tandem diabetes|senseonics|glooko"
        r"|livongo|omada|welldoc|iqvia|optum|airdoc|eyenuk|digital diagnostics|lunit|vuno"
        r"|(?<!of )\btechnologies\b|\bpvt\b|private limited|\bsarl\b|\blabs\b"
        r"|biotechnology co|startup|start-up",
    ),
    (
        "hospital_health_system",
        r"hospital|hospitais|krankenhaus|klinikum|ospedale|hopital|medical cent"
        r"|health ?care system|health system|health service|healthcare|health care"
        r"|\bnhs\b|\btrust\b|\bclinic\b|clinica\b|klinik|infirmary|health cent"
        r"|polyclinic|medical group|kaiser permanente|health board|spital\b"
        r"|centro de salud|centro de saude|centre de sante|ziekenhuis|sjukhus"
        r"|sykehus|azienda ospedaliera|\basl\b|\bausl\b",
    ),
    (
        "medical_school",
        r"school of medicine|faculty of medicine|college of medicine|medical school"
        r"|medical college|medical universit|faculty of health|school of health"
        r"|health science|medical science|faculty of medical|college of medical"
        r"|medical faculty|facultad de medicina|faculdade de medicina"
        r"|medizinische fakultat|clinical medicine|school of clinical|medical center"
        r"|\bmedicine\b",
    ),
    ("university", r"universi|college|polytechn|institute of technology|\becole|hochschule"),
    (
        "research_institute",
        r"institute|instituto|istituto|institut|research cent|research centre"
        r"|centro de investigacion|academy|laborator|foundation|fondazione"
        r"|council|consortium|\bcenter\b|\bcentre\b|research|inserm|\bcnrs\b"
        r"|\bcsic\b|chinese academy of|max planck|fraunhofer|riken|a\*star"
        r"|helmholtz|irccs|fundacion|fundacao|zentrum",
    ),
    (
        "government_agency",
        r"ministry|government|national institute|department of health|agency"
        r"|administration|centers for disease control|food and drug|bureau"
        r"|municipal|province|provincial|committee|commission",
    ),
]

# Unit level of a segment: smaller = more specific.
LEVELS: list[tuple[int, str]] = [
    (
        0,
        r"\blab\b|laborator|\bgroup\b|\bteam\b|\bunit\b|\bsection\b|\bprogram|\bcore\b"
        r"|\bclinic for",
    ),
    (1, r"\bdivision|divisione|\bdivisao"),
    (
        2,
        r"department|\bdept|departamento|dipartimento|departement|abteilung|klinik fur|\bservice"
        r"|servicio|servizio|\bclinic of",
    ),
    (
        3,
        r"school|faculty|college|institute|instituto|istituto|institut|\bcent(?:er|re)\b|centro"
        r"|academy|facultad|faculdade",
    ),
]

V1_LABEL_SHORT = {
    "General_Clinical_Medicine": "Clin",
    "Technical_AI_Informatics": "Tech",
    "Public_Health_Epidemiology": "PH",
    "Endocrinology_Diabetes": "Endo",
    "Complications_Cardiometabolic_Nephrology_Neurology": "Compl",
    "Ophthalmology_Vision": "Oph",
    "Pediatrics_Maternal_Health": "Ped",
    "Industry_Digital_Health_Device": "Ind",
    "Other": "Other",
    "Nursing_Diabetes_Education": "Nurs",
    "Behavioral_Psychological": "Beh",
    "Exercise_Lifestyle": "Exer",
    "Nutrition": "Nutr",
}

_COMPILED = {k: re.compile(v[1]) for k, v in FAMILIES.items()}
_ORG = [(k, re.compile(p)) for k, p in ORG_TYPES]
_LEVELS = [(lvl, re.compile(p)) for lvl, p in LEVELS]


def fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def clean_unit(raw: str) -> str:
    """Labeling unit: the string without e-mail, Ringgold tag or leading footnote marker."""
    s = html.unescape(raw)
    s = re.sub(r"(electronic address|e-mail|email)\s*:.*$", "", s, flags=re.I)
    s = re.sub(r"\S+@\S+", "", s)
    s = re.sub(r"ringgold\s*:\s*\d+", "", s, flags=re.I)
    s = re.sub(r"^\s*(\d{1,2}|[a-z])\s+(?=[A-Z])", "", s)
    return re.sub(r"\s+", " ", s).strip(" .;,")


def segment_level(seg: str, position: int) -> int:
    """0 lab/unit, 1 division, 2 department, 3 school/institute/centre, 4 organization.

    A bare first segment with no unit word and no organization word ("Health Management and
    Policy, ...", "Internal Medicine, ...") is treated as department level. Later bare segments
    are usually the rest of a name split at a comma, or a city, so they rank as organization.
    """
    for lvl, pat in _LEVELS:
        if pat.search(seg):
            return lvl
    if position == 0 and not any(pat.search(seg) for _, pat in _ORG):
        return 2
    return 4


def families_in(seg: str) -> list[str]:
    """Families named in a segment, in order of first mention, longest span winning overlaps."""
    hits: list[tuple[int, int, str]] = []
    for fam, pat in _COMPILED.items():
        for m in pat.finditer(seg):
            hits.append((m.start(), m.end(), fam))
    hits.sort(key=lambda h: (h[0], -(h[1] - h[0])))
    kept: list[tuple[int, int, str]] = []
    for start, end, fam in sorted(hits, key=lambda h: -(h[1] - h[0])):
        if any(start >= ks and end <= ke for ks, ke, _ in kept):
            continue
        kept.append((start, end, fam))
    ordered = [fam for _, _, fam in sorted(kept)]
    if any(f not in YIELDING_FAMILIES for f in ordered):
        ordered = [f for f in ordered if f not in YIELDING_FAMILIES]
    out: list[str] = []
    for fam in ordered:
        if fam not in out:
            out.append(fam)
    return out


def org_type(text: str) -> str:
    for name, pat in _ORG:
        if pat.search(text):
            return name
    return "unrecognized"


def tag_unit(unit: str) -> dict[str, object]:
    low = fold(unit).lower()
    affiliations = [a for a in re.split(r";", low) if a.strip()]
    first = affiliations[0] if affiliations else low
    segments = [s.strip() for s in re.split(r",", first) if s.strip()]
    best: tuple[int, int, list[str], str] | None = None
    for idx, seg in enumerate(segments):
        fams = families_in(seg)
        if not fams:
            continue
        lvl = segment_level(seg, idx)
        if best is None or lvl < best[0]:
            best = (lvl, idx, fams, seg)
    company = bool(_ORG[0][1].search(first))
    if best is None:
        return {
            "family": "org:" + org_type(first),
            "families": "",
            "decisive_segment": "",
            "decisive_level": 4,
            "multi_family": False,
            "is_company": company,
            "n_affiliations_in_string": len(affiliations),
        }
    lvl, _, fams, seg = best
    return {
        "family": fams[0],
        "families": "|".join(fams),
        "decisive_segment": seg,
        "decisive_level": lvl,
        "multi_family": len(fams) > 1,
        "is_company": company,
        "n_affiliations_in_string": len(affiliations),
    }


def main(root: Path) -> None:
    out_dir = root / "outputs_v2" / "t0_codebook_audit"
    out_dir.mkdir(parents=True, exist_ok=True)

    occ = pd.read_parquet(root / "data/llm/inputs/affiliation_occurrences.parquet")
    cls = pd.read_parquet(
        root / "data/llm/results/affiliation_classifications.parquet",
        columns=["affiliation_text", "label", "status"],
    )

    strings = cls.copy()
    strings["unit"] = strings["affiliation_text"].map(clean_unit)
    strings["may_label"] = strings["label"].where(strings["status"] == "ok", "FAILED")
    strings["may_short"] = strings["may_label"].map(V1_LABEL_SHORT).fillna("FAILED")

    tags = pd.DataFrame([tag_unit(u) for u in strings["unit"].drop_duplicates()])
    tags.insert(0, "unit", strings["unit"].drop_duplicates().to_numpy())
    strings = strings.merge(tags, on="unit", how="left")
    strings["v1_status"] = strings["family"].map(
        lambda f: (
            FAMILIES[f][0] if f in FAMILIES else ("named" if f == "org:company" else "unnamed")
        )
    )

    pairs = occ[["pmid", "publication_year", "affiliation_text"]].drop_duplicates(
        ["pmid", "affiliation_text"]
    )
    pairs = pairs.merge(strings[["affiliation_text", "unit", "family"]], on="affiliation_text")
    recent = pairs[pairs["publication_year"] >= 2016]
    n_pubs_recent = recent["pmid"].nunique()

    units = (
        strings.groupby("unit")
        .agg(
            family=("family", "first"),
            families=("families", "first"),
            decisive_segment=("decisive_segment", "first"),
            is_company=("is_company", "first"),
            v1_status=("v1_status", "first"),
            n_raw_strings=("affiliation_text", "size"),
            may_labels=("may_short", lambda s: "|".join(sorted(set(s)))),
            may_failed_all=("may_short", lambda s: bool((s == "FAILED").all())),
        )
        .reset_index()
    )
    pub_per_unit = pairs.groupby("unit")["pmid"].nunique().rename("n_pubs")
    pub_recent_unit = recent.groupby("unit")["pmid"].nunique().rename("n_pubs_2016_2025")
    units = units.join(pub_per_unit, on="unit").join(pub_recent_unit, on="unit")
    units[["n_pubs", "n_pubs_2016_2025"]] = (
        units[["n_pubs", "n_pubs_2016_2025"]].fillna(0).astype(int)
    )
    units.to_parquet(out_dir / "unit_types.parquet", index=False)

    # Family summary: size, reach, and how the May run labeled it.
    rows = []
    for fam, g in strings.groupby("family"):
        ok = g[g["may_short"] != "FAILED"]
        vc = ok["may_short"].value_counts(normalize=True)
        fam_units = g["unit"].nunique()
        fam_pubs_recent = recent.loc[recent["family"] == fam, "pmid"].nunique()
        rows.append(
            {
                "family": fam,
                "v1_status": g["v1_status"].iloc[0],
                "raw_strings": len(g),
                "units": fam_units,
                "units_share": fam_units / strings["unit"].nunique(),
                "pubs_2016_2025": fam_pubs_recent,
                "pubs_2016_2025_share": fam_pubs_recent / n_pubs_recent,
                "may_completed": len(ok),
                "may_failed_share": 1 - len(ok) / len(g),
                "may_top1": vc.index[0] if len(vc) else "",
                "may_top1_share": round(float(vc.iloc[0]), 3) if len(vc) else None,
                "may_top3": "; ".join(f"{k} {v:.0%}" for k, v in vc.head(3).items()),
                "multi_family_share": g["multi_family"].mean(),
                "company_share": g["is_company"].mean(),
            }
        )
    summary = pd.DataFrame(rows).sort_values("units", ascending=False)
    summary.to_csv(out_dir / "family_summary.csv", index=False, float_format="%.4f")

    # Composition of the v1 catch-alls: General Clinical Medicine, Other, and failed requests.
    comp = strings.groupby(["may_short", "family"]).size().rename("raw_strings").reset_index()
    comp["share_within_label"] = comp["raw_strings"] / comp.groupby("may_short")[
        "raw_strings"
    ].transform("sum")
    comp.sort_values(["may_short", "raw_strings"], ascending=[True, False]).to_csv(
        out_dir / "may_label_composition.csv", index=False, float_format="%.4f"
    )

    # Multi-family decisive segments: which combinations need a rule.
    combos = strings[strings["multi_family"]].groupby("families").size().rename("raw_strings")
    combos.sort_values(ascending=False).head(80).to_csv(out_dir / "multi_family_combinations.csv")

    # Size of each proposed v2 domain, with how the May run labeled its members.
    strings["v2_draft"] = strings["family"].map(FAMILY_TO_V2)
    recent = recent.merge(strings[["unit", "v2_draft"]].drop_duplicates("unit"), on="unit")
    n_units = strings["unit"].nunique()
    v2_rows = []
    for dom, g in strings.groupby("v2_draft"):
        ok = g[g["may_short"] != "FAILED"]
        vc = ok["may_short"].value_counts(normalize=True)
        pubs = recent.loc[recent["v2_draft"] == dom, "pmid"].nunique()
        v2_rows.append(
            {
                "v2_domain": dom,
                "units": g["unit"].nunique(),
                "units_share": g["unit"].nunique() / n_units,
                "pubs_2016_2025": pubs,
                "pubs_2016_2025_share": pubs / n_pubs_recent,
                "may_failed_share": 1 - len(ok) / len(g),
                "may_top1": vc.index[0] if len(vc) else "",
                "may_top1_share": round(float(vc.iloc[0]), 3) if len(vc) else None,
                "may_top3": "; ".join(f"{k} {v:.0%}" for k, v in vc.head(3).items()),
                "families": ", ".join(sorted(g["family"].unique())),
            }
        )
    pd.DataFrame(v2_rows).sort_values("v2_domain").to_csv(
        out_dir / "v2_draft_domain_sizes.csv", index=False, float_format="%.4f"
    )

    # Publications 2016-2025 by number of distinct draft v2 domains among units that name a
    # discipline (V23 Unit Not Specified does not count as a domain).
    specified = recent[recent["v2_draft"] != "V23 Unit Not Specified"]
    per_pub = specified.groupby("pmid")["v2_draft"].nunique()
    per_pub = per_pub.reindex(recent["pmid"].unique(), fill_value=0)
    v1_per_pub = (
        recent.merge(strings[["unit", "may_short"]].drop_duplicates("unit"), on="unit")
        .query("may_short not in ['FAILED', 'Other']")
        .groupby("pmid")["may_short"]
        .nunique()
        .reindex(recent["pmid"].unique(), fill_value=0)
    )
    bins = ["0", "1", "2", "3+"]
    coverage_tbl = pd.DataFrame(
        {
            "v2_draft_domains": pd.cut(per_pub, [-1, 0, 1, 2, 99], labels=bins).value_counts(),
            "may_v1_domains": pd.cut(v1_per_pub, [-1, 0, 1, 2, 99], labels=bins).value_counts(),
        }
    ).reindex(bins)
    coverage_tbl.index.name = "domains_on_publication"
    (coverage_tbl / n_pubs_recent).add_suffix("_share").join(coverage_tbl).to_csv(
        out_dir / "publication_domain_coverage_2016_2025.csv", float_format="%.4f"
    )

    # Where each May label (and the failed requests) would land under the draft v2 domains.
    cross = strings.groupby(["may_short", "v2_draft"]).size().rename("raw_strings").reset_index()
    cross["share_of_may_label"] = cross["raw_strings"] / cross.groupby("may_short")[
        "raw_strings"
    ].transform("sum")
    cross.sort_values(["may_short", "raw_strings"], ascending=[True, False]).to_csv(
        out_dir / "may_label_to_v2_draft.csv", index=False, float_format="%.4f"
    )

    # The 100-string gold standard: which draft v2 domain each string, and each blank, falls in.
    gold_path = (
        root / "Reports/validation/AI_Diabetes_LLM_Classification_Validation_n100_labeled.xlsx"
    )
    if gold_path.exists():
        gold = pd.read_excel(gold_path, sheet_name="Validation").rename(
            columns={
                "Affiliation (review this)": "affiliation",
                "Your domain (pick from dropdown)": "expert_v1",
            }
        )[["#", "affiliation", "expert_v1"]]
        gold["family"] = [tag_unit(clean_unit(str(a)))["family"] for a in gold["affiliation"]]
        gold["v2_draft"] = gold["family"].map(FAMILY_TO_V2)
        gold["expert_blank"] = gold["expert_v1"].isna()
        gold.to_csv(out_dir / "gold100_v2_draft_mapping.csv", index=False)

    # Failure rate of the May run by whether v1 names the unit type.
    def coverage(family: str) -> str:
        if family.startswith("org:") and family != "org:company":
            return "organization only, no unit named"
        if family == "org:company" or FAMILIES[family][0] == "named":
            return "type named by v1"
        return "type not named by v1"

    fail = (
        strings.assign(
            group=strings["family"].map(coverage), failed=strings["may_short"] == "FAILED"
        )
        .groupby("group")
        .agg(raw_strings=("failed", "size"), failed=("failed", "sum"))
    )
    fail["failed_share"] = fail["failed"] / fail["raw_strings"]
    fail.to_csv(out_dir / "may_failure_by_codebook_coverage.csv", float_format="%.4f")

    # Review samples: 12 random units per family (seed fixed) for hand-checking the tagger.
    samples = units.groupby("family", group_keys=False).apply(
        lambda g: g.sample(min(12, len(g)), random_state=20261123)
    )[["family", "unit", "decisive_segment", "may_labels", "n_pubs"]]
    samples.to_csv(out_dir / "review_samples.csv", index=False)

    print(
        f"raw strings {len(strings):,} | units {strings['unit'].nunique():,} | "
        f"publications 2016-2025 {n_pubs_recent:,}"
    )
    print(f"wrote {out_dir}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve())
