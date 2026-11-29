"""Corpus examples for the codebook version 2 decisions sent to the clinical co-authors.

Prof. Jiang asked (comment on plan L4, 23 November 2026) that the four open codebook decisions
go to the clinical co-authors with concrete examples, and that the boundaries between
informatics, statistics and engineering, and between the clinical specialties and general
medicine, be tested with examples. This script draws those examples from the T0 unit table
(keyword tally of all 61,488 cleaned units) and counts each kind of unit.

Counts come from the keyword tally (89% correct on a fresh hand-checked sample), so they show
scale only. Units are counted if they appear on at least one 2016-2025 publication.

Usage:
    python scripts/revision/codebook_decision_examples.py
Inputs:
    outputs_v2/t0_codebook_audit/unit_types.parquet  (from t0_codebook_audit.py)
Outputs:
    outputs_v2/codebook_decision_examples/case_counts.csv
    outputs_v2/codebook_decision_examples/case_examples.csv
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

SRC = Path("outputs_v2/t0_codebook_audit/unit_types.parquet")
OUT = Path("outputs_v2/codebook_decision_examples")
N_EXAMPLES = 15

V09_FAMILIES = [
    "surgery_general",
    "orthopedics_trauma",
    "urology_andrology",
    "emergency_critical_anesthesia",
    "otolaryngology",
]
V10_FAMILIES = [
    "oncology_hematology",
    "gastro_hepatology",
    "pulmonary_respiratory",
    "infectious_disease",
    "immunology_allergy_rheumatology",
    "dermatology",
    "dentistry_oral",
]
ORG_FAMILIES = [
    "org:hospital_health_system",
    "org:medical_school",
    "org:university",
    "org:research_institute",
    "org:unrecognized",
]


@dataclass(frozen=True)
class Case:
    case_id: str
    question: str
    proposed: str
    pattern: str | None = None
    families: tuple[str, ...] = ()
    column: str = "decisive_segment"


CASES = [
    # Q1. Keep V09 and V10 apart, or merge.
    Case("Q1_v09", "Surgery, anesthesia, critical care units", "V09", families=tuple(V09_FAMILIES)),
    Case("Q1_v10", "Other medical specialty units", "V10", families=tuple(V10_FAMILIES)),
    Case(
        "Q1_bariatric",
        "Bariatric and metabolic surgery units",
        "V09",
        pattern=r"bariatric|metabolic surg|obesity surg",
    ),
    # Q2. Organization-only units (V23) by organization type.
    *[
        Case(
            f"Q2_{fam.split(':')[1]}",
            f"Organization only: {fam.split(':')[1]}",
            "V23",
            families=(fam,),
        )
        for fam in ORG_FAMILIES
    ],
    # Q3. Geriatrics and ageing research.
    Case("Q3_geriatric_medicine", "Geriatric medicine units", "V08", pattern=r"\bgeriatr"),
    Case(
        "Q3_ageing_research",
        "Gerontology and ageing research units",
        "V08 (option V18)",
        pattern=r"\bgerontol|\bageing\b|\baging\b|anti-aging",
    ),
    # Q4. Rules 4-6: pediatric subspecialties, pharmacy, immunology and genetics.
    Case(
        "Q4_ped_endo",
        "Pediatric endocrinology or diabetes units",
        "V04",
        pattern=r"(pediatric|paediatric|children'?s?) (endocrin|diabet)",
    ),
    Case(
        "Q4_ped_other",
        "Other pediatric subspecialty units",
        "the specialty",
        pattern=r"(pediatric|paediatric) (surg|ophthal|cardio|nephro|neuro|gastro|radiol)",
    ),
    Case(
        "Q4_pediatrics_only",
        "Department of Pediatrics, no subspecialty",
        "V07",
        pattern=r"^(the )?(department|dept\.?|division) of (pediatrics|paediatrics)$",
    ),
    Case(
        "Q4_pharmacy_clinical",
        "Hospital and clinical pharmacy units",
        "V17",
        pattern=r"clinical pharmacy|hospital pharmacy|pharmacy department|department of pharmacy"
        r"|pharmacy practice|pharmaceutical care",
    ),
    Case(
        "Q4_immunology_academic",
        "Immunology as an academic department",
        "V20",
        pattern=r"^(the )?(department|institute|division) of "
        r"(immunology|microbiology and immunology)",
    ),
    Case(
        "Q4_immunology_clinical",
        "Immunology as a clinical service",
        "V10",
        pattern=r"allergy|clinical immunology|rheumatology and (clinical )?immunology",
    ),
    Case(
        "Q4_genetics_research",
        "Human genetics as research",
        "V20",
        pattern=r"human genetics|genetics and genomics|genomic medicine",
    ),
    Case(
        "Q4_genetics_clinical",
        "Medical or clinical genetics, genetic counseling",
        "V10 (to confirm)",
        pattern=r"medical genetics|clinical genetics|genetic counsel",
    ),
    # B1. V01 / V02 / V03.
    Case("B1_biomed_eng", "Biomedical engineering", "V01", pattern=r"biomedical engineering"),
    Case(
        "B1_data_science",
        "Data science (no statistics named)",
        "V01",
        pattern=r"^(?!.*statist)(?=.*data science)",
    ),
    Case(
        "B1_informatics",
        "Biomedical, medical, clinical or health informatics",
        "V02",
        pattern=r"^(?!.*statist)(?=.*(biomedical|medical|clinical|health) informatics)",
    ),
    Case(
        "B1_bioinformatics",
        "Bioinformatics, computational biology",
        "V02",
        pattern=r"^(?!.*statist)(?=.*(bioinformatics|computational biology))",
    ),
    Case(
        "B1_stat_plus",
        "Statistics named with informatics, bioinformatics or data science",
        "V03",
        pattern=r"(biostatistics|statistics) and (medical |health |bio)?(informatics|data science)",
    ),
    Case(
        "B1_epi_stat",
        "Statistics named with epidemiology or public health",
        "V18",
        pattern=r"epidemiolog\w* and (bio)?statist|(bio)?statistics,? (and )?epidemiolog"
        r"|public health and (bio)?statist",
    ),
    # B2. V02 / V18.
    Case(
        "B2_info_in_public_health",
        "Informatics or health information units named with public health or epidemiology",
        "V02 when informatics is the unit; V18 when epidemiology is named first",
        pattern=r"informatics and (clinical )?epidemiolog|epidemiolog\w*,? and (medical |health )?"
        r"informatics|health information management",
        column="unit",
    ),
    # B3. Specialties / V08.
    Case(
        "B3_division_in_medicine",
        "Specialty division inside a Department of Medicine",
        "the specialty",
        pattern=r"division of (endocrin|nephro|cardio|gastro|rheumat|pulmon)",
        column="unit",
    ),
    Case(
        "B3_im_then_specialty",
        "Internal medicine named first, then a specialty",
        "V08 by first-named rule (to confirm)",
        pattern=r"internal medicine (and|&|-) ?(endocrin|cardio|gastro|nephro|rheumat|metab)",
    ),
    Case(
        "B3_im_parenthetical",
        "Internal medicine with the specialty in parentheses",
        "the specialty (to confirm)",
        pattern=r"internal medicine \((endocrin|cardio|gastro|nephro|metab)",
    ),
    Case(
        "B3_specialty_then_im",
        "Specialty named first, then internal medicine",
        "the specialty",
        pattern=r"(endocrin|nephro|gastro|cardio)\w* and internal medicine",
    ),
    Case(
        "B3_numbered_clinic",
        "Numbered departments of medicine (Medicine I, II, III)",
        "V08 unless a specialty is named",
        pattern=r"(department of |clinic of )?(internal )?medicine (i|ii|iii|iv|v|1|2|3|4)\b"
        r"|medizinische klinik",
    ),
    Case(
        "B3_general",
        "General and internal medicine, family medicine, primary care",
        "V08",
        families=("internal_medicine", "family_primary_care"),
    ),
]


def select(u: pd.DataFrame, case: Case) -> pd.DataFrame:
    d = u
    if case.families:
        d = d[d["family"].isin(case.families)]
    if case.pattern:
        d = d[d[case.column].str.contains(case.pattern, case=False, regex=True, na=False)]
    return d


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    u = pd.read_parquet(SRC)
    u = u[u["n_pubs_2016_2025"] > 0].copy()
    counts, examples = [], []
    for case in CASES:
        d = select(u, case)
        counts.append(
            {
                "case_id": case.case_id,
                "question": case.question,
                "proposed_code": case.proposed,
                "units": len(d),
                "unit_publication_pairs_2016_2025": int(d["n_pubs_2016_2025"].sum()),
                "units_all_may_requests_failed": int(d["may_failed_all"].sum()),
            }
        )
        top = d.sort_values(["n_pubs_2016_2025", "unit"], ascending=[False, True])
        # Organization-only units have no decisive segment; deduplicate those on the unit.
        key = (
            top["decisive_segment"]
            .fillna("")
            .where(top["decisive_segment"].fillna("") != "", top["unit"])
        )
        top = top[~key.duplicated()].head(N_EXAMPLES)
        for _, r in top.iterrows():
            examples.append(
                {
                    "case_id": case.case_id,
                    "proposed_code": case.proposed,
                    "unit": r["unit"],
                    "decisive_segment": r["decisive_segment"],
                    "tally_family": r["family"],
                    "may_labels": r["may_labels"],
                    "n_pubs_2016_2025": int(r["n_pubs_2016_2025"]),
                }
            )
    pd.DataFrame(counts).to_csv(OUT / "case_counts.csv", index=False)
    pd.DataFrame(examples).to_csv(OUT / "case_examples.csv", index=False)
    print(pd.DataFrame(counts).to_string(index=False))
    print(f"wrote {OUT}/case_counts.csv and case_examples.csv")


if __name__ == "__main__":
    main()
