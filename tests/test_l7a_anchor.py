"""Plan step L7a: the historical anchor (crosswalk v2 to v1, May and v2.1 labels against the 73
expert labels of the 100-string validation file)."""

import copy
import hashlib
import importlib.util
import json
import random
import re
import stat
import sys
from pathlib import Path

import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology.labeling_v2 import bootstrap_kappa_ci  # noqa: E402
from ai_diabetology.units_v2 import clean_string, unit_id  # noqa: E402


def load(name: str):
    path = ROOT / "scripts/revision" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


an = load("l7a_anchor")
TECH, GCM, OPH = "Technical_AI_Informatics", "General_Clinical_Medicine", "Ophthalmology_Vision"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _cfg() -> dict:
    return yaml.safe_load((ROOT / "config/crosswalk_v2_to_v1.yaml").read_text())


def _decided(cfg: dict) -> dict:
    cfg = copy.deepcopy(cfg)
    cfg["crosswalk"]["status"] = "decided"
    cfg["crosswalk"]["text_branches"]["status"] = "decided"
    cfg["anchor"]["status"] = "decided"
    return cfg


def _proposed(cfg: dict) -> dict:
    """The settings as they stood before Uday confirmed them (27 Nov 2026)."""
    cfg = copy.deepcopy(cfg)
    cfg["crosswalk"]["text_branches"]["status"] = "proposed"
    cfg["anchor"]["status"] = "proposed"
    return cfg


def _cw(applied: bool = False) -> "an.Crosswalk":
    cfg = _cfg()
    cfg["crosswalk"]["text_branches"]["V23_registry_healthcare"]["applied"] = applied
    return an.Crosswalk.from_settings(cfg)


def _v1() -> list[str]:
    return an.v1_labels_of_protocol(yaml.safe_load((ROOT / "config/protocol.yaml").read_text()))


# --------------------------------------------------------------------------------------
# The crosswalk is the codebook's Section 5


def _section5() -> list[tuple[list[str], str, str | None]]:
    """The rows of codebook v2 Section 5: codes, the v1 label's first word, the group letter."""
    text = (ROOT / "docs/revision/codebook_v2_draft.md").read_text()
    block = text.split("## 5. Crosswalk to v1 and analysis groups", 1)[1].split("\n## ", 1)[0]
    rows = []
    for line in block.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 3 or not cells[0].startswith("V"):
            continue
        codes = re.findall(r"V\d\d", cells[0])
        label = cells[1].split()[0]
        group = None if cells[2] == "(none)" else cells[2][0]
        rows.append((codes, label, group))
    return rows


def test_crosswalk_equals_codebook_section_5_row_by_row():
    cw = _cfg()["crosswalk"]
    rows = _section5()
    assert sorted(c for codes, _, _ in rows for c in codes) == list(an.CODES)
    for codes, label, group in rows:
        for c in codes:
            if c == "V23":  # conditional: the text and registry branches decide
                assert cw["codes"][c] is None and label == "General_Clinical_Medicine"
            else:
                assert cw["codes"][c] == label, c
            # the analysis-group column: "B" rows read only "B"
            assert cw["analysis_groups"][c] == group, c


def test_settings_check_passes_on_the_v1_labels_of_the_submitted_protocol():
    labels = _v1()
    assert len(labels) == 13 and labels[-1] == "Other"
    an.check_settings(_cfg(), labels)


def test_settings_check_refuses_a_target_outside_v1():
    cfg = _cfg()
    cfg["crosswalk"]["codes"]["V17"] = "Pharmacy"
    with pytest.raises(SystemExit):
        an.check_settings(cfg, _v1())


def test_the_text_branches_are_not_under_the_co_authors_sign_off():
    """The patterns are the component's proposal, not Section 5's wording: their own status,
    set to decided by Uday on 27 Nov 2026."""
    cfg = _cfg()
    assert cfg["crosswalk"]["status"] == "decided"
    assert cfg["crosswalk"]["text_branches"]["status"] == "decided"
    assert cfg["anchor"]["status"] == "decided"
    assert set(an.statuses(cfg)) == {"crosswalk", "crosswalk.text_branches", "anchor"}


def test_settings_hash_ignores_the_three_statuses_only():
    cfg = _cfg()
    flipped = _decided(cfg)
    assert an.settings_sha(cfg) == an.settings_sha(flipped)
    flipped["anchor"]["bootstrap"]["seed"] = 1
    assert an.settings_sha(cfg) != an.settings_sha(flipped)
    # a status-like key elsewhere is a setting, hashed
    other = copy.deepcopy(cfg)
    other["anchor"]["may_labels"]["status"] = "x"
    assert an.settings_sha(cfg) != an.settings_sha(other)


def test_production_needs_every_status_decided():
    cfg = _cfg()
    an.require_decided(cfg)                 # decided by Uday, 27 Nov 2026
    with pytest.raises(SystemExit):
        an.require_decided(_proposed(cfg))
    for keys in an.STATUS_PATHS:
        partly = _decided(cfg)
        an._block(partly, keys)["status"] = "proposed"
        with pytest.raises(SystemExit):
            an.require_decided(partly)
    an.require_decided(_decided(cfg))


def test_a_status_must_be_proposed_or_decided():
    cfg = _cfg()
    cfg["crosswalk"]["text_branches"]["status"] = "maybe"
    with pytest.raises(SystemExit, match="status"):
        an.check_settings(cfg, _v1())


# Settings that are recorded must be the ones applied (review finding: rules and branch codes
# were hashed and copied into results.json but never read).


@pytest.mark.parametrize(
    "key, value",
    [("expert_blank", "other"), ("may_failed", "match"), ("multi_unit_shared_label", "mixed"),
     ("v23_pending", "any_pending_unit")],
)
def test_a_rule_changed_in_the_settings_alone_stops(key, value):
    cfg = _cfg()
    cfg["anchor"]["rules"][key] = value
    with pytest.raises(SystemExit, match="recorded but not applied"):
        an.check_settings(cfg, _v1())


def test_rules_text_must_describe_every_rule():
    cfg = _cfg()
    del cfg["anchor"]["rules_text"]["primary"]
    with pytest.raises(SystemExit, match="rules_text"):
        an.check_settings(cfg, _v1())


@pytest.mark.parametrize("key", ["V10_dentistry", "V23_medical_school", "V23_registry_healthcare"])
def test_a_branch_moved_to_another_code_stops(key):
    cfg = _cfg()
    cfg["crosswalk"]["text_branches"][key]["code"] = "V12"
    with pytest.raises(SystemExit, match="Section 5"):
        an.check_settings(cfg, _v1())


def test_bootstrap_settings_are_the_l7_conventions():
    """2,000 resamples, seed 20261126, from 10 strings: as l7_validate.py and l7_final_score.py
    (the seed is l7_rater_agreement.BOOT_SEED)."""
    boot = _cfg()["anchor"]["bootstrap"]
    assert boot == {"resamples": 2000, "seed": 20261126, "min_n": 10}
    agreement_src = (ROOT / "scripts/revision/l7_rater_agreement.py").read_text()
    assert re.search(rf"^BOOT_SEED = {boot['seed']}$", agreement_src, re.M)
    validate_src = (ROOT / "scripts/revision/l7_validate.py").read_text()
    assert f"n_boot={boot['resamples']}" in validate_src and f"n >= {boot['min_n']}" in validate_src


@pytest.mark.parametrize("value", [1.5, True, 0, "2000"])
def test_bootstrap_settings_must_be_positive_whole_numbers(value):
    cfg = _cfg()
    cfg["anchor"]["bootstrap"]["resamples"] = value
    with pytest.raises(SystemExit, match="bootstrap"):
        an.check_settings(cfg, _v1())


def test_cli_dry_run_needs_out_and_production_takes_no_out(tmp_path):
    with pytest.raises(SystemExit):
        an.main(["--dry-run"])
    with pytest.raises(SystemExit):
        an.main(["--out", str(tmp_path)])


VALIDATION = ROOT / "Reports/validation/AI_Diabetes_LLM_Classification_Validation_n100_labeled.xlsx"


@pytest.mark.skipif(not VALIDATION.exists(), reason="validation file not present")
def test_display_names_are_the_validation_files_domain_definitions():
    defs = pd.read_excel(VALIDATION, sheet_name="Domain definitions")
    names = _cfg()["crosswalk"]["display_names"]
    assert sorted(defs["Domain"].str.strip()) == sorted(names.values())


# --------------------------------------------------------------------------------------
# Text branches: built from the strings that motivated them


@pytest.mark.parametrize(
    "text",
    [
        "Department of Stomatology, Yulin First Hospital, Yulin, China",
        "Faculty of Dentistry, University of Hong Kong, Hong Kong",
        "Department of Oral and Maxillofacial Surgery, Ninewells Hospital, Dundee, UK",
        "Department of Orthodontics, School of Dental Medicine, Boston, MA, USA",
        # V10 units of the full run the first patterns missed (review)
        "Department of Oral and Maxillo-Facial Surgery, Mater Dei Hospital, Bari, Italy",
        "Department of Maxillo-Facial Surgery, University Hospital, Bari, Italy",
        "Maxillo Facial Unit, Ospedale San Paolo, Milan, Italy",
        "Section for Oral Healthcare, Heidelberg University Hospital, Heidelberg, Germany",
        "Jiangsu Key Laboratory of Oral Diseases, Nanjing Medical University, Nanjing, China",
        "University Institute for Regenerative Medicine and Oral Implantology, Vitoria, Spain",
        "Department of Oral Diagnostics, Digital Health and Health Services Research, Berlin",
        "Department Oral Hygiene, Inholland University of Applied Sciences, Amsterdam",
        "Department of Odontostomatological Sciences, Polytechnic University of Marche, Ancona",
        "Faculdade de Medicina Dentária, Universidade de Lisboa, Lisboa, Portugal",
        "Center for Oral and Systemic Health, Marshfield Clinic Research Institute, Marshfield",
    ],
)
def test_dentistry_in_v10_is_other(text):
    assert _cw().collapse("V10", text) == ("Other", "V10_dentistry")


def test_dentistry_branch_is_for_v10_only_and_other_v10_is_clinical():
    cw = _cw()
    gi = "Department of Gastroenterology, The Second Hospital of Shandong University, Jinan, China"
    assert cw.collapse("V10", gi) == ("General_Clinical_Medicine", "table")
    assert cw.collapse("V10", "Oral Roberts University, Tulsa, OK") == (GCM, "table")
    medicine_in_dentistry = "Department of Medicine, College of Dentistry, Seoul, Korea"
    assert cw.collapse("V08", medicine_in_dentistry) == ("General_Clinical_Medicine", "table")


@pytest.mark.parametrize(
    "text",
    [
        "Sinopharm Dongfeng General Hospital, Hubei University of Medicine, Shiyan, China",
        "Harvard Medical School, Boston, MA, USA",
        "Medical University of South Carolina, Charleston, SC, USA",
        "Tehran University of Medical Sciences, Tehran, Iran",
        "Faculty of Medicine, University of Sydney, Sydney, Australia",
        "Facultad de Medicina, Universidad de Chile, Santiago, Chile",
        "Medizinische Fakultät, Universität Leipzig, Leipzig, Germany",
        # C8 "medicine only" in any word order, with qualifiers (review)
        "Faculty of Medicine and Health, University of Leeds, Leeds, UK",
        "Faculty of Health and Medicine, Lancaster University, Lancaster, UK",
        "College of Health and Medicine, Australian National University, Acton, Australia",
        "Faculty of Medical and Health Sciences, University of Auckland, Auckland, New Zealand",
        "Faculty of Health and Medical Sciences, University of Adelaide, Adelaide, Australia",
        "Faculty of Health & Medical Sciences, University of Surrey, Guildford, UK",
        "Faculty of Health, Medicine and Life Sciences, Maastricht University, Maastricht",
        # C20: medicine with another field than public health or a behavioral science
        "Schulich School of Medicine & Dentistry, Western University, London, ON, Canada",
        "Carol Davila University of Medicine and Pharmacy, Bucharest, Romania",
        "College of Medical, Veterinary and Life Sciences, University of Glasgow, Glasgow, UK",
        # Spanish, Portuguese, Italian and French medical-sciences forms (review)
        "Facultad de Ciencias Médicas, Universidad Nacional de Asunción, Paraguay",
        "Faculdade de Ciências Médicas, Universidade Estadual de Campinas, Brazil",
        "Escuela Superior de Medicina, Instituto Politécnico Nacional, Mexico City",
        "Escola Paulista de Medicina, Universidade Federal de São Paulo, Brazil",
        "Facoltà di Medicina e Chirurgia, Università di Pavia, Pavia, Italy",
        "Faculté de Médecine et de Pharmacie, Université Mohammed V, Rabat, Morocco",
        "Pomeranian Medical University, Szczecin, Poland",
    ],
)
def test_v23_naming_a_medical_school_is_clinical_medicine(text):
    assert _cw().collapse("V23", text) == ("General_Clinical_Medicine", "V23_medical_school")


@pytest.mark.parametrize(
    "text",
    [
        "Henry Ford Health System, Detroit, Michigan, USA",
        "University Medical Center Freiburg, Freiburg, Germany",
        "Paris-Descartes University",
        "University of Texas Health Science Center at San Antonio, San Antonio, TX, USA",
        "Chinese Academy of Medical Sciences, Beijing, China",
        "University of Texas Medical Branch, Galveston, TX, USA",
        # C20: public health and a behavioral science outrank medicine in a school name
        "School of Medicine and Public Health, University of Wisconsin, Madison, WI, USA",
        "Faculty of Health, Medicine and Behavioural Sciences, University of Queensland",
        "Facultad de Medicina y Salud Pública, Universidad X, Santiago",
        "Faculty of Medicine and Psychology, Sapienza University, Rome, Italy",
        # not medicine: another field, a qualifier only, or "medical" before another noun
        "College of Veterinary Medicine, Cornell University, Ithaca, NY, USA",
        "London School of Hygiene and Tropical Medicine, London, UK",
        "Faculty of Applied Medical Sciences, Jordan University of Science and Technology",
        "Faculty of Paramedical Sciences, Assam Down Town University, Guwahati, India",
        "University of Health Sciences, Lahore, Pakistan",
        "Facultad de Ciencias de la Salud, Universidad de Granada, Granada, Spain",
        "University of Medical Technology, Yangon, Myanmar",
        "The New York Academy of Medicine, New York, NY, USA",
    ],
)
def test_v23_without_a_medical_school_waits_on_the_registry(text):
    """A hospital, medical center or health system is the registry branch's (L3), not applied."""
    assert _cw().collapse("V23", text) == (an.PENDING, "V23_pending_registry")


def test_registry_branch_once_applied_needs_the_registry_types():
    cw = _cw(applied=True)
    text = "Henry Ford Health System, Detroit, Michigan, USA"
    assert cw.collapse("V23", text, frozenset({"healthcare"}))[0] == "General_Clinical_Medicine"
    assert cw.collapse("V23", text, frozenset({"education"}))[0] == "Other"
    assert cw.collapse("V23", text, frozenset()) == ("Other", "V23_otherwise")
    # not given is not "no type": every such unit would fall to Other unseen (review)
    with pytest.raises(an.GuardError, match="registry types were not given"):
        cw.collapse("V23", text, None)
    # the medical-school branch still decides first
    assert cw.collapse("V23", "Harvard Medical School", None)[0] == GCM


def test_the_script_refuses_the_registry_branch_applied_until_it_reads_l3():
    cfg = _cfg()
    cfg["crosswalk"]["text_branches"]["V23_registry_healthcare"]["applied"] = True
    with pytest.raises(SystemExit, match="does not yet read L3"):
        an.check_settings(cfg, _v1())


@pytest.mark.parametrize("value", ["false", "true", 0, None])
def test_registry_applied_must_be_a_boolean(value):
    cfg = _cfg()
    cfg["crosswalk"]["text_branches"]["V23_registry_healthcare"]["applied"] = value
    with pytest.raises(SystemExit, match="true or false"):
        an.check_settings(cfg, _v1())
    with pytest.raises(an.GuardError):
        an.Crosswalk.from_settings(cfg)


def test_unresolved_stays_unresolved_and_unknown_codes_stop():
    cw = _cw()
    assert cw.collapse("UNRESOLVED", "anything") == (an.UNRESOLVED, "unresolved")
    with pytest.raises(an.GuardError):
        cw.collapse("UNCLASSIFIED", "anything")


def test_string_label_keeps_a_shared_label_and_mixes_different_ones():
    assert an.string_label([TECH]) == TECH
    assert an.string_label([TECH, TECH]) == TECH  # a shared label is kept, right or wrong
    assert an.string_label([TECH, GCM]) == an.MIXED
    assert an.string_label([GCM, an.PENDING]) == an.PENDING
    with pytest.raises(an.GuardError):
        an.string_label([])


def test_pending_means_the_match_depends_on_the_registry():
    """Review: item 12 (expert Ophthalmology, V23 organization only) misses whatever the registry
    says, so it is scored as a miss now; only a string whose match depends on it is pending."""
    cw = _cw()
    P = an.PENDING
    # item-12-like: GCM or Other, never Ophthalmology: a settled miss, label still open
    assert an.resolutions([P], cw) == [GCM, "Other"]
    assert not an.registry_dependent([P], OPH, cw)
    assert an.settled_label([P], cw) == P and an.best_case([P], OPH, cw) == P
    # item-63-like: the expert's label is one outcome: pending
    assert an.registry_dependent([P], GCM, cw) and an.registry_dependent([P], "Other", cw)
    assert an.best_case([P], GCM, cw) == GCM
    # a Technical unit with a pending one is MIXED under every outcome: settled
    assert an.resolutions([TECH, P], cw) == [an.MIXED]
    assert an.settled_label([TECH, P], cw) == an.MIXED
    assert not an.registry_dependent([TECH, P], TECH, cw)
    assert an.best_case([TECH, P], GCM, cw) == an.MIXED
    # a clinical unit with a pending one matches Clinical medicine only if the registry says so
    assert an.resolutions([GCM, P], cw) == [GCM, an.MIXED]
    assert an.registry_dependent([GCM, P], GCM, cw)
    assert not an.registry_dependent([GCM, P], "Other", cw)
    # no pending unit: the one label
    assert an.resolutions([TECH, TECH], cw) == [TECH]


# --------------------------------------------------------------------------------------
# Strings to units: a string with and without an e-mail suffix is one unit (L2)


BIOSTAT = (
    "Division of Biostatistics, New York University Grossman School of Medicine, New York, USA"
)


def _map(raws: list[str]) -> pd.DataFrame:
    rows = []
    for raw in raws:
        for i, u in enumerate(clean_string(raw).units):
            rows.append({"raw_string": raw, "part_index": i, "unit_id": unit_id(u)})
    return pd.DataFrame(rows)


def test_a_string_with_and_without_an_email_suffix_is_one_unit():
    in_map = BIOSTAT + "."
    in_file = BIOSTAT + ". Electronic address: a.b@example.org."
    smap = _map([in_map])
    val = pd.DataFrame({"item": [1, 2], "string": [in_map, in_file]})
    out, counts = an.string_units_for(val, smap, set(smap["unit_id"]))
    assert out["key_route"].tolist() == ["exact", "l2_rules"]
    assert out["unit_ids"].iloc[0] == out["unit_ids"].iloc[1]
    assert counts == {"exact": 1, "l2_rules": 1, "exact_equal_to_l2_rules": 1}


def test_an_exact_string_whose_map_disagrees_with_the_l2_rules_stops():
    smap = _map([BIOSTAT])
    smap["unit_id"] = "u000000000000"
    val = pd.DataFrame({"item": [1], "string": [BIOSTAT]})
    with pytest.raises(SystemExit):
        an.string_units_for(val, smap, {"u000000000000"})


def test_a_unit_missing_from_the_unit_table_stops():
    smap = _map([BIOSTAT])
    val = pd.DataFrame({"item": [1], "string": [BIOSTAT]})
    with pytest.raises(SystemExit):
        an.string_units_for(val, smap, set())


def test_cached_response_paths_are_rerooted():
    p = "/Users/someone/old project/data/llm/cache/responses/gpt-5-mini/v1/v1/abc.json"
    got = an.cache_file(p, Path("/x/root"), "data/llm/cache")
    assert got == Path("/x/root/data/llm/cache/responses/gpt-5-mini/v1/v1/abc.json")
    with pytest.raises(an.GuardError) as e:
        an.cache_file("/elsewhere/abc.json", Path("/x/root"), "data/llm/cache")
    assert "elsewhere" not in str(e.value)


# --------------------------------------------------------------------------------------
# Agreement conventions


def test_agreement_wilson_and_bootstrap_from_ten():
    boot = {"resamples": 200, "seed": 20261126, "min_n": 10}
    x = ["a"] * 6 + ["b"] * 4
    small = an.agreement(x[:9], x[:9], boot)
    assert small["agree"] == 9 and small["agreement_ci95"][1] == 1.0
    assert "kappa_ci95" not in small
    y = ["a"] * 5 + ["b"] * 5
    full = an.agreement(x, y, boot)
    assert full["agree"] == 9 and 0 < full["kappa"] < 1 and "kappa_ci95" in full
    assert an.agreement([], [], boot) == {"n": 0, "agree": 0, "agreement": None}


def test_agreement_bootstrap_uses_the_settings_seed_and_resamples():
    """The kappa CI is labeling_v2.bootstrap_kappa_ci with exactly the settings' seed and number
    of resamples (review: a seed off by one went unnoticed)."""
    x = ["a", "b", "c", "a", "b", "c", "a", "a", "b", "c", "c", "a"] * 2
    y = ["a", "b", "c", "b", "b", "a", "a", "c", "b", "c", "a", "a"] * 2
    boot = {"resamples": 500, "seed": 20261126, "min_n": 10}
    got = an.agreement(x, y, boot)["kappa_ci95"]
    assert got == list(bootstrap_kappa_ci(x, y, n_boot=500, seed=20261126))
    assert got != list(bootstrap_kappa_ci(x, y, n_boot=500, seed=20261127))
    assert got != list(bootstrap_kappa_ci(x, y, n_boot=499, seed=20261126))


def test_exact_mcnemar():
    assert an.mcnemar_exact(0, 0) == 1.0
    assert an.mcnemar_exact(2, 4) == pytest.approx(0.6875)  # 2 * 22 / 64
    assert an.mcnemar_exact(6, 4) == pytest.approx(0.75390625)  # 2 * 386 / 1024
    assert an.mcnemar_exact(0, 7) == pytest.approx(2 / 128)
    assert an.mcnemar_exact(5, 5) == 1.0


def test_paired_difference_counts_and_interval():
    boot = {"resamples": 300, "seed": 20261126, "min_n": 10}
    expert = ["a"] * 12
    v = ["a"] * 10 + ["b", "b"]
    m = ["a"] * 8 + ["b"] * 2 + ["a", "b"]
    p = an.paired(expert, v, m, boot)
    assert (p["both_correct"], p["only_v2_1"], p["only_may"], p["neither"]) == (8, 2, 1, 1)
    assert p["v2_1_minus_may"] == pytest.approx(1 / 12)
    assert p["mcnemar_exact_p"] == pytest.approx(1.0)
    lo, hi = p["v2_1_minus_may_ci95"]
    assert lo <= p["v2_1_minus_may"] <= hi and lo < 0 < hi
    assert "v2_1_minus_may_ci95" not in an.paired(expert[:9], v[:9], m[:9], boot)


def test_paired_bootstrap_follows_the_kappa_bootstrap_convention():
    """Strings resampled as labeling_v2.bootstrap_kappa_ci does (random.Random(seed), n draws of
    randrange(n) per resample, percentiles by sorted index), with the settings' seed and number
    of resamples."""
    expert = ["a"] * 30
    v = ["a"] * 22 + ["b"] * 8
    m = ["a"] * 14 + ["b"] * 2 + ["a"] * 6 + ["b"] * 2 + ["a"] * 4 + ["b"] * 2
    boot = {"resamples": 400, "seed": 20261126, "min_n": 10}

    def expected(seed: int, resamples: int) -> list[float]:
        d = [int(e == x) - int(e == y) for e, x, y in zip(expert, v, m, strict=True)]
        rng, n = random.Random(seed), len(d)
        vals = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(resamples))
        return [vals[int(0.025 * resamples)], vals[min(resamples - 1, int(0.975 * resamples))]]

    got = an.paired(expert, v, m, boot)["v2_1_minus_may_ci95"]
    assert got == expected(20261126, 400)
    # the data are such that another seed or number of resamples gives another interval
    assert got != expected(20261127, 400) and got != expected(20261126, 200)
    assert an.paired(expert, v, m, {**boot, "resamples": 200})["v2_1_minus_may_ci95"] == expected(
        20261126, 200
    )


def test_reproduction_needs_the_kappa_too():
    cases = pd.DataFrame(
        {
            "expert_v1": ["A", "A", "B", "B", "", "C"],
            "may_recorded": ["A", "A", "B", "A", "Other", "C"],
            "may_status": ["ok"] * 6,
            "scored": [True, True, True, True, False, True],
        }
    )
    got = an.submitted_check(cases, {}, "failed")["explicit_labels_73"]
    k = round(got["kappa"], 2)
    right = {"explicit_labels_73": {"n": 5, "agree": 4, "kappa": k}}
    wrong = {"explicit_labels_73": {"n": 5, "agree": 4, "kappa": round(k + 0.05, 2)}}
    assert an.submitted_check(cases, right, "failed")["explicit_labels_73"]["reproduced"]
    assert not an.submitted_check(cases, wrong, "failed")["explicit_labels_73"]["reproduced"]


# --------------------------------------------------------------------------------------
# End to end on a fake project folder


V1 = _cfg()["crosswalk"]["display_names"]
TWO_TECH = (
    "Department of Computer Science, Stanford University, Stanford, CA, USA;"
    " Department of Electrical Engineering, Stanford University, Stanford, CA, USA"
)
ITEMS = [
    # item, string, expert v1 (or ""), May status, May label, v2.1 codes of its units
    (1, "Department of Ophthalmology, Saarland University Medical Center, 66421 Homburg, Germany",
     "Ophthalmology_Vision", "ok", "Ophthalmology_Vision", ["V05"]),
    (2, BIOSTAT + ". Electronic address: a.b@example.org.",
     "Public_Health_Epidemiology", "failed", "Other", ["V03"]),
    (3, "Henry Ford Health System, Detroit, Michigan, USA",
     "General_Clinical_Medicine", "ok", "General_Clinical_Medicine", ["V23"]),
    (4, "Department of Stomatology, Nanjing First Hospital, Nanjing, China",
     "", "failed", "Other", ["V10"]),
    (5, "Department of Biomedical Informatics, Vanderbilt University Medical Center, United States;"
        " Department of Medicine, Vanderbilt University Medical Center, United States",
     "Technical_AI_Informatics", "ok", "Technical_AI_Informatics", ["V02", "V08"]),
    (6, "Shanghai Jiao Tong University School of Medicine, Shanghai, China",
     "General_Clinical_Medicine", "ok", "General_Clinical_Medicine", ["V23"]),
    # item-12-like: V23 organization only, expert Ophthalmology: a miss under every outcome
    (7, "Paris-Descartes University, Paris, France",
     "Ophthalmology_Vision", "ok", "General_Clinical_Medicine", ["V23"]),
    # two units sharing one wrong label: the label is kept, not MIXED
    (8, TWO_TECH, "Public_Health_Epidemiology", "ok", "Public_Health_Epidemiology",
     ["V01", "V02"]),
]


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj))


def _write_cfg(paths: "an.Paths", cfg: dict) -> None:
    paths.settings.write_text(yaml.safe_dump(cfg, sort_keys=False))


def _write_validation(path: Path, a: dict, file_may: dict[int, str] | None = None) -> None:
    file_may = file_may or {}
    col = a["columns"]
    sheet = pd.DataFrame(
        {
            col["item"]: [i[0] for i in ITEMS],
            col["string"]: [i[1] for i in ITEMS],
            col["expert"]: [V1[i[2]] if i[2] else None for i in ITEMS],
            col["may_label"]: [file_may.get(i[0], V1[i[4]]) for i in ITEMS],
            # item 1's May confidence in the file differs from the results table
            col["may_confidence"]: [0.5 if i[0] == 1 else (0.0 if i[3] == "failed" else 0.9)
                                    for i in ITEMS],
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path) as w:
        sheet.to_excel(w, sheet_name=a["sheet"], index=False)
        pd.DataFrame({"Domain": list(V1.values())}).to_excel(
            w, sheet_name=a["definitions_sheet"], index=False
        )


def _cache_path(root: Path, a: dict, item: int) -> Path:
    s = next(i[1] for i in ITEMS if i[0] == item)
    key = hashlib.sha256(s.encode()).hexdigest()
    return root / a["may_labels"]["cache_dir"] / f"responses/gpt-5-mini/v1/v1/{key}.json"


def _fake_root(root: Path) -> tuple[dict, "an.Paths"]:
    cfg = _cfg()
    cfg["anchor"]["n_items"] = len(ITEMS)
    cfg["anchor"]["expected_expert_labels"] = sum(1 for i in ITEMS if i[2])
    settings = root / "config/crosswalk_v2_to_v1.yaml"
    settings.parent.mkdir(parents=True)
    settings.write_text(yaml.safe_dump(cfg, sort_keys=False))
    labels = cfg["crosswalk"]["v1_labels"]
    (root / "config/protocol.yaml").write_text(
        yaml.safe_dump(
            {
                "classification": {
                    "fallback_label": "Other",
                    "categories": [{"label": x} for x in labels if x != "Other"],
                }
            }
        )
    )
    a = cfg["anchor"]
    _write_validation(root / a["validation_file"], a)
    # the May results and their cached responses (absolute paths from another machine)
    rows = []
    for _item, s, _, status, label, _ in ITEMS:
        key = hashlib.sha256(s.encode()).hexdigest()
        conf = 0.0 if status == "failed" else 0.9
        rel_path = f"responses/gpt-5-mini/v1/v1/{key}.json"
        _write_json(
            root / a["may_labels"]["cache_dir"] / rel_path,
            {"affiliation_text": s, "cache_key": key, "status": status,
             "parsed": {"label": label, "confidence": conf}},
        )
        rows.append({"affiliation_text": s, "label": label, "confidence": conf, "status": status,
                     "cache_key": key,
                     "response_path": f"/Users/someone/project/data/llm/cache/{rel_path}"})
    results = root / a["may_labels"]["results"]
    results.parent.mkdir(parents=True)
    pd.DataFrame(rows).to_parquet(results)
    # units: the map holds item 2 without its e-mail suffix (found through the L2 rules)
    raws = [BIOSTAT + "." if i[0] == 2 else i[1] for i in ITEMS]
    smap = _map(raws)
    unit_rows, label_rows = [], []
    for (item, _s, _, _, _, codes), raw in zip(ITEMS, raws, strict=True):
        for u, code in zip(clean_string(raw).units, codes, strict=True):
            uid = unit_id(u)
            unit_rows.append({"unit_id": uid, "unit_text": u})
            # item 1's unit: adjudicated V06, overridden to V05 by the human audit
            if item == 1:
                label_rows.append({"unit_id": uid, "final_code": "V06", "status": "adjudicated"})
            else:
                label_rows.append({"unit_id": uid, "final_code": code, "status": "agreed"})
    lab_dir = root / "data/labels_v2"
    (lab_dir / "runs_v2_1/full").mkdir(parents=True)
    (lab_dir / "audit_v2_1").mkdir(parents=True)
    pd.DataFrame(unit_rows).to_parquet(lab_dir / "units.parquet")
    smap.to_parquet(lab_dir / "string_units.parquet")
    run = root / a["v2_1_labels"]["run"]
    pd.DataFrame(label_rows).to_parquet(run)
    over = root / a["v2_1_labels"]["overrides"]
    pd.DataFrame(
        {"unit_id": [label_rows[0]["unit_id"]], "code": ["V05"], "adjudicated_code": ["V06"]}
    ).to_parquet(over)
    protocol = root / a["v2_1_labels"]["protocol"]
    protocol.write_text(
        yaml.safe_dump(
            {"units": {"table": "data/labels_v2/units.parquet",
                       "string_map": "data/labels_v2/string_units.parquet"}}
        )
    )
    prompts = {"labeler_system_prompt": "l" * 64, "adjudicator_system_prompt": "a" * 64}
    units_sha = sha(lab_dir / "units.parquet")
    _write_json(
        protocol.with_name("protocol_v2_1.lock.json"),
        {"hashes": {protocol.name: sha(protocol), **prompts, "units_table": units_sha}},
    )
    _write_json(
        run.parent / "manifest.json",
        {"run": "full", "hashes": {protocol.name: sha(protocol), **prompts},
         "units_table_sha256": units_sha, "units": len(label_rows)},
    )
    _write_json(root / a["v2_1_labels"]["audit_draw_manifest"],
                {"derived": {"final_labels_sha256": sha(run)}})
    _write_json(root / a["v2_1_labels"]["audit_score"],
                {"files": {a["v2_1_labels"]["overrides"]: sha(over)}})
    return cfg, an.Paths.from_settings(root, settings, cfg)


def test_end_to_end_dry_run_on_a_fake_project(tmp_path):
    cfg, paths = _fake_root(tmp_path / "proj")
    out = tmp_path / "out"
    res = an.run(paths, cfg, out, dry_run=True)
    cases = pd.read_csv(out / "cases.csv", keep_default_na=False)
    by = cases.set_index("item")

    # blanks are not scored (the blank-as-Other rule is retired)
    assert res["scored"] == 7 and not by.loc[4, "scored"]
    # the e-mail-suffixed string found its unit through the L2 rules
    assert by.loc[2, "key_route"] == "l2_rules"
    # the override stands where the rater differed
    assert by.loc[1, "v2_1_codes"] == "V05" and int(by.loc[1, "overrides_applied"]) == 1
    # a failed May request is FAILED, never "Other"
    assert by.loc[2, "may_v1"] == an.FAILED and by.loc[4, "may_v1"] == an.FAILED
    # text branches and the multi-unit rule
    assert by.loc[4, "v2_1_v1"] == "Other"
    assert by.loc[3, "v2_1_v1"] == an.PENDING and by.loc[3, "pending_registry"]
    assert by.loc[6, "v2_1_v1"] == "General_Clinical_Medicine"
    assert by.loc[5, "v2_1_v1"] == an.MIXED
    assert by.loc[8, "v2_1_v1"] == TECH and not by.loc[8, "v2_1_match"]
    # item-12-like: a miss under every registry outcome, scored now with its label open
    assert by.loc[7, "v2_1_v1"] == an.PENDING and not by.loc[7, "pending_registry"]
    assert by.loc[7, "v2_1_possible"] == f"{GCM};Other"
    assert by.loc[7, "v2_1_best_case"] == an.PENDING

    s = res["scores"]
    sec, pri = s["secondary"], s["primary"]
    assert sec["determinate"]["items"] == [1, 2, 5, 6, 7, 8]
    assert (sec["determinate"]["v2_1"]["agree"], sec["determinate"]["may"]["agree"]) == (2, 4)
    assert sec["determinate"]["v2_1_pending"] == 1  # item 7's label
    assert sec["determinate"]["v2_1_pending_registry_dependent"] == 0
    assert sec["all_pending_miss"]["items"] == [1, 2, 3, 5, 6, 7, 8]
    assert sec["all_pending_miss"]["v2_1"]["agree"] == 2
    assert sec["all_pending_best_case"]["v2_1"]["agree"] == 3
    assert sec["all_pending_miss"]["may"]["agree"] == 5
    assert sec["may_completed"]["items"] == [1, 5, 6, 7, 8]
    assert pri["determinate"]["items"] == [1, 2, 6, 7]
    assert sec["determinate"]["v2_1_mixed"] == 1 and sec["determinate"]["may_failed"] == 1
    p = sec["determinate"]["paired"]
    assert (p["both_correct"], p["only_v2_1"], p["only_may"], p["neither"]) == (2, 0, 2, 2)
    assert p["v2_1_minus_may"] == pytest.approx(-2 / 6)
    assert p["mcnemar_exact_p"] == pytest.approx(0.5)
    assert res["multi_unit_scored_items"] == [5, 8] and res["multi_unit_shared_wrong_label"] == 1
    v23 = res["v23"]
    assert v23["scored_pending_registry"] == 1
    assert v23["scored_by_medical_school_branch"] == 1
    assert v23["scored_miss_under_every_registry_outcome"] == 1
    assert v23["scored_with_a_unit_waiting_on_registry"] == 2

    # the May label is checked against the file: item 1's confidence differs
    diffs = res["checks"]["may_vs_validation_file"]["rows"]
    assert [(d["item"], d["field"]) for d in diffs] == [(1, "confidence")]
    assert res["checks"]["may_vs_cache"]["differences"] == 0
    # the submitted figures' rules, recomputed: blank as Other over all items
    sub = res["submitted_reproduction"]["blank_as_other_all_100"]
    assert (sub["n"], sub["agree"]) == (8, 6) and sub["reproduced"] is False

    # the rules and notes as implemented are recorded
    assert res["rules"]["values"] == an.IMPLEMENTED_RULES
    assert set(res["rules"]["text"]) == set(an.IMPLEMENTED_RULES)
    assert "not a held-out test" in res["notes"]["not_held_out"]

    man = json.loads((out / "manifest.json").read_text())
    assert man["dry_run"] is True and man["commit"] is None
    assert man["settings"]["settings_used_equal_the_file"] is True
    assert set(man["outputs_sha256"]) == {"cases.csv", "confusion.csv", "results.json"}
    for name, digest in man["outputs_sha256"].items():
        assert sha(out / name) == digest
    assert man["settings"]["settings_sha256"] == an.settings_sha(cfg)
    assert man["may_cached_responses"]["n"] == len(ITEMS)
    assert "data/labels_v2/audit_v2_1/overrides.parquet" in man["inputs_sha256"]
    assert man["rules"] == res["rules"]
    assert not list(out.glob("*.partial"))
    # a dry run leaves its files writable
    assert all((out / n).stat().st_mode & stat.S_IWUSR for n in an.OUTPUTS)
    # no affiliation text in the outputs
    for f in an.OUTPUTS:
        body = (out / f).read_text()
        assert "Saarland" not in body and "example.org" not in body and "@" not in body
    conf = pd.read_csv(out / "confusion.csv", keep_default_na=False)
    assert set(conf["rule"]) == {"primary", "secondary"} and set(conf["source"]) == {"v2_1", "may"}


# The May labels against the cache and the file (review: these checks could be switched off
# without a test noticing).


def test_a_cached_label_that_differs_is_reported(tmp_path):
    cfg, paths = _fake_root(tmp_path / "proj")
    f = _cache_path(paths.root, cfg["anchor"], 6)
    c = json.loads(f.read_text())
    c["parsed"]["label"] = "Other"
    f.write_text(json.dumps(c))
    res = an.run(paths, cfg, tmp_path / "out", dry_run=True)
    rows = res["checks"]["may_vs_cache"]["rows"]
    assert [(r["item"], r["field"], r["results"], r["cache"]) for r in rows] == [
        (6, "label", GCM, "Other")
    ]


def test_a_cached_text_that_differs_is_reported_by_hash_only(tmp_path):
    """Review: a cache text mismatch wrote the whole affiliation string, e-mail included, into
    results.json."""
    cfg, paths = _fake_root(tmp_path / "proj")
    f = _cache_path(paths.root, cfg["anchor"], 2)
    c = json.loads(f.read_text())
    c["affiliation_text"] = c["affiliation_text"] + " "
    f.write_text(json.dumps(c))
    out = tmp_path / "out"
    res = an.run(paths, cfg, out, dry_run=True)
    rows = res["checks"]["may_vs_cache"]["rows"]
    assert [(r["item"], r["field"]) for r in rows] == [(2, "affiliation_text")]
    assert rows[0]["results"].startswith("sha256:") and rows[0]["cache"].startswith("sha256:")
    assert rows[0]["results"] != rows[0]["cache"]
    body = (out / "results.json").read_text()
    assert "@" not in body and "Biostatistics" not in body and "example.org" not in body


def test_a_file_label_that_differs_is_reported(tmp_path):
    cfg, paths = _fake_root(tmp_path / "proj")
    _write_validation(paths.validation, cfg["anchor"], file_may={6: V1["Other"]})
    res = an.run(paths, cfg, tmp_path / "out", dry_run=True)
    rows = res["checks"]["may_vs_validation_file"]["rows"]
    assert (6, "label", "Other", "Clinical medicine") in [
        (r["item"], r["field"], r["file"], r["results"]) for r in rows
    ]


# The v2.1 labels must be the locked, audited ones.


def test_overrides_not_written_by_the_audit_stop(tmp_path):
    cfg, paths = _fake_root(tmp_path / "proj")
    pd.DataFrame({"unit_id": [], "code": []}).to_parquet(paths.overrides)
    with pytest.raises(SystemExit, match="overrides differ"):
        an.v2_1_codes(paths)


def test_labels_not_the_audited_run_stop(tmp_path):
    cfg, paths = _fake_root(tmp_path / "proj")
    labels = pd.read_parquet(paths.run)
    labels.loc[1, "final_code"] = "V01"
    labels.to_parquet(paths.run)
    with pytest.raises(SystemExit, match="drew from"):
        an.v2_1_codes(paths)


def test_a_run_manifest_that_differs_from_the_lock_stops(tmp_path):
    cfg, paths = _fake_root(tmp_path / "proj")
    m = json.loads(paths.run_manifest.read_text())
    m["hashes"]["labeler_system_prompt"] = "x" * 64
    paths.run_manifest.write_text(json.dumps(m))
    with pytest.raises(SystemExit, match="the run's hash differs from the lock"):
        an.v2_1_codes(paths)


def test_a_unit_table_that_differs_from_the_lock_stops(tmp_path):
    cfg, paths = _fake_root(tmp_path / "proj")
    lock = json.loads(paths.lock.read_text())
    lock["hashes"]["units_table"] = "0" * 64
    paths.lock.write_text(json.dumps(lock))
    with pytest.raises(SystemExit, match="units table"):
        an.v2_1_codes(paths)


def test_a_run_with_another_number_of_units_stops(tmp_path):
    cfg, paths = _fake_root(tmp_path / "proj")
    m = json.loads(paths.run_manifest.read_text())
    m["units"] += 1
    paths.run_manifest.write_text(json.dumps(m))
    with pytest.raises(SystemExit, match="prepared"):
        an.v2_1_codes(paths)


def test_a_protocol_on_disk_that_differs_from_the_lock_stops(tmp_path):
    cfg, paths = _fake_root(tmp_path / "proj")
    paths.protocol.write_text(paths.protocol.read_text() + "# edited\n")
    with pytest.raises(SystemExit, match="file on disk differs from the lock"):
        an.v2_1_codes(paths)


def test_validation_file_with_another_number_of_expert_labels_stops(tmp_path):
    cfg, paths = _fake_root(tmp_path / "proj")
    cfg["anchor"]["expected_expert_labels"] = 73
    with pytest.raises(SystemExit, match="expert labels"):
        an.read_validation(paths.validation, cfg)


def test_a_run_with_the_registry_branch_applied_stops(tmp_path):
    """Review: applied: true with no registry table sent every V23 unit outside the medical-school
    branch to Other (item 63 became a miss)."""
    cfg, paths = _fake_root(tmp_path / "proj")
    cfg["crosswalk"]["text_branches"]["V23_registry_healthcare"]["applied"] = True
    with pytest.raises(SystemExit, match="L3"):
        an.run(paths, cfg, tmp_path / "out", dry_run=True)
    assert not (tmp_path / "out").exists()
    cw = an.Crosswalk.from_settings(cfg)
    with pytest.raises(SystemExit, match="registry"):
        an.build_cases(pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.Series(dtype=str),
                       pd.Series(dtype=str), set(), cw)


# --------------------------------------------------------------------------------------
# Write-once: production and dry run


def test_production_output_is_written_once(tmp_path):
    out = tmp_path / an.OUT_REL
    out.mkdir(parents=True)
    an.check_out(out, dry_run=False, root=tmp_path)
    (out / "results.json.partial").write_text("{}")
    with pytest.raises(SystemExit, match="scored once"):
        an.check_out(out, dry_run=False, root=tmp_path)
    with pytest.raises(SystemExit, match="writes outputs_v2/l7a_anchor only"):
        an.check_out(tmp_path / "elsewhere", dry_run=False, root=tmp_path)
    with pytest.raises(SystemExit):
        an.check_out(an.OUT, dry_run=True)


@pytest.mark.parametrize(
    "where",
    ["outputs_v2/l6_audit/score", "outputs_v2/l7a_anchor", "outputs", "data/labels_v2", "."],
)
def test_a_dry_run_never_writes_inside_the_project(where):
    """Review: a dry run replaced read-only files in any --out folder but its own, such as the
    L6 audit's results.json."""
    with pytest.raises(SystemExit, match="outside the project"):
        an.check_out(ROOT / where, dry_run=True)


def test_a_dry_run_never_overwrites(tmp_path):
    cfg, paths = _fake_root(tmp_path / "proj")
    out = tmp_path / "scratch"
    out.mkdir()
    for name in ("results.json", "manifest.json"):
        (out / name).write_text("keep")
        (out / name).chmod(0o444)
    with pytest.raises(SystemExit, match="never overwrites"):
        an.run(paths, cfg, out, dry_run=True)
    assert (out / "results.json").read_text() == "keep"
    assert (out / "manifest.json").read_text() == "keep"
    assert not list(out.glob("*.partial"))
    # inside the fake project folder, too
    with pytest.raises(SystemExit, match="outside the project"):
        an.run(paths, cfg, paths.root / "scratch", dry_run=True)


def test_publish_never_replaces_a_file(tmp_path):
    target = tmp_path / "results.json"
    an.partial(target).write_text("new")
    target.write_text("old")
    with pytest.raises(SystemExit, match="appeared"):
        an.publish([target], read_only=False)
    assert target.read_text() == "old"


class FakeGit:
    """Answers `git status --porcelain` and `git rev-parse HEAD` from a script of states."""

    def __init__(self, dirty: list[bool], heads: list[str] | None = None):
        self.dirty, self.heads, self.calls = list(dirty), list(heads or []), []

    def __call__(self, *args: str, root: Path = ROOT) -> str:
        self.calls.append((args[0], Path(root)))
        if args[0] == "status":
            return " M config/x.yaml" if (self.dirty.pop(0) if self.dirty else False) else ""
        if args[0] == "rev-parse":
            return self.heads.pop(0) if self.heads else "a" * 40
        raise AssertionError(args)


def test_run_itself_refuses_production_while_settings_are_proposed(tmp_path, monkeypatch):
    """Review: run() is the reusable entry point and wrote read-only outputs with the anchor
    proposed and a dirty tree, recording tree_clean True."""
    cfg, paths = _fake_root(tmp_path / "proj")
    cfg = _proposed(cfg)
    _write_cfg(paths, cfg)
    monkeypatch.setattr(an, "git", FakeGit([False, False]))
    with pytest.raises(SystemExit, match="decided"):
        an.run(paths, cfg, paths.root / an.OUT_REL, dry_run=False)
    assert not (paths.root / an.OUT_REL).exists()


def test_run_itself_refuses_production_on_a_dirty_tree(tmp_path, monkeypatch):
    cfg, paths = _fake_root(tmp_path / "proj")
    cfg = _decided(cfg)
    _write_cfg(paths, cfg)
    fake = FakeGit([True])
    monkeypatch.setattr(an, "git", fake)
    with pytest.raises(SystemExit, match="Commit everything"):
        an.run(paths, cfg, paths.root / an.OUT_REL, dry_run=False)
    assert fake.calls[0] == ("status", paths.root)
    assert not (paths.root / an.OUT_REL).exists()


def test_production_refuses_settings_that_differ_from_the_file(tmp_path, monkeypatch):
    cfg, paths = _fake_root(tmp_path / "proj")
    _write_cfg(paths, _decided(cfg))
    changed = _decided(cfg)
    changed["anchor"]["bootstrap"]["seed"] = 1
    monkeypatch.setattr(an, "git", FakeGit([False, False]))
    with pytest.raises(SystemExit, match="differ from the settings file"):
        an.run(paths, changed, paths.root / an.OUT_REL, dry_run=False)


def test_production_run_writes_read_only_files_once(tmp_path, monkeypatch):
    cfg, paths = _fake_root(tmp_path / "proj")
    cfg = _decided(cfg)
    _write_cfg(paths, cfg)
    monkeypatch.setattr(an, "git", FakeGit([False, False]))
    out = paths.root / an.OUT_REL
    an.run(paths, cfg, out, dry_run=False)
    for n in an.OUTPUTS:
        assert stat.S_IMODE((out / n).stat().st_mode) == 0o444, n
    man = json.loads((out / "manifest.json").read_text())
    assert man["dry_run"] is False and man["tree_clean"] is True and man["commit"] == "a" * 40
    assert all(v == "decided" for v in man["settings"]["status"].values())
    monkeypatch.setattr(an, "git", FakeGit([False, False]))
    with pytest.raises(SystemExit, match="scored once"):
        an.run(paths, cfg, out, dry_run=False)


def test_production_checks_the_tree_again_before_the_manifest(tmp_path, monkeypatch):
    """Seven sessions share the tree: a change during the run stops it before anything is
    published."""
    cfg, paths = _fake_root(tmp_path / "proj")
    cfg = _decided(cfg)
    _write_cfg(paths, cfg)
    out = paths.root / an.OUT_REL
    monkeypatch.setattr(an, "git", FakeGit([False, True]))
    with pytest.raises(SystemExit, match="Commit everything"):
        an.run(paths, cfg, out, dry_run=False)
    assert not any((out / n).exists() for n in an.OUTPUTS)


def test_production_stops_when_head_moves_during_the_run(tmp_path, monkeypatch):
    cfg, paths = _fake_root(tmp_path / "proj")
    cfg = _decided(cfg)
    _write_cfg(paths, cfg)
    out = paths.root / an.OUT_REL
    monkeypatch.setattr(an, "git", FakeGit([False, False], ["a" * 40, "b" * 40]))
    with pytest.raises(SystemExit, match="HEAD moved"):
        an.run(paths, cfg, out, dry_run=False)
    assert not any((out / n).exists() for n in an.OUTPUTS)


def _no_run(*args, **kwargs):
    raise AssertionError("run() was reached")


def test_main_refuses_production_while_settings_are_proposed(monkeypatch):
    monkeypatch.setattr(an, "run", _no_run)
    monkeypatch.setattr(an, "load_settings", lambda path=None: _proposed(_cfg()))
    monkeypatch.setattr(an, "git", FakeGit([False, False]))
    with pytest.raises(SystemExit, match="decided"):
        an.main([])


def test_main_refuses_production_on_a_dirty_tree(monkeypatch):
    monkeypatch.setattr(an, "run", _no_run)
    monkeypatch.setattr(an, "load_settings", lambda path=None: _decided(_cfg()))
    monkeypatch.setattr(an, "git", FakeGit([True]))
    with pytest.raises(SystemExit, match="Commit everything"):
        an.main([])


# --------------------------------------------------------------------------------------
# The real files (local; skipped where absent)


REAL = [
    VALIDATION,
    ROOT / "data/llm/results/affiliation_classifications.parquet",
    ROOT / "data/labels_v2/runs_v2_1/full/final_labels.parquet",
    ROOT / "data/labels_v2/audit_v2_1/overrides.parquet",
    ROOT / "outputs_v2/l6_audit/score/results.json",
]


@pytest.mark.skipif(not all(p.exists() for p in REAL), reason="real inputs not present")
def test_real_files_reproduce_the_submitted_figures_and_pin_the_scores(tmp_path):
    cfg = _cfg()
    paths = an.Paths.from_settings(ROOT, an.SETTINGS, cfg)
    out = tmp_path / "out"
    res = an.run(paths, cfg, out, dry_run=True)
    assert all(v["reproduced"] for v in res["submitted_reproduction"].values())
    assert res["checks"]["may_vs_validation_file"]["differences"] == 0
    assert res["checks"]["may_vs_cache"]["differences"] == 0
    assert res["scored"] == 73 and res["checks"]["strings_to_units"]["exact"] == 100
    assert res["checks"]["overrides_on_anchor_units"] == 0
    assert res["multi_unit_scored_items"] == [55, 83] and res["multi_unit_shared_wrong_label"] == 0

    def got(rule: str, name: str, source: str) -> tuple[int, int]:
        d = res["scores"][rule][name][source]
        return d["agree"], d["n"]

    # (v2.1, May) per rule and set: a drift in the rules, the seed or the inputs fails here
    pinned = {
        ("secondary", "determinate"): ((63, 72), (61, 72)),
        ("secondary", "all_pending_miss"): ((63, 73), (62, 73)),
        ("secondary", "all_pending_best_case"): ((64, 73), (62, 73)),
        ("secondary", "may_completed"): ((59, 63), (61, 63)),
        ("primary", "determinate"): ((62, 70), (60, 70)),
        ("primary", "may_completed"): ((58, 62), (60, 62)),
    }
    for (rule, name), (v, m) in pinned.items():
        assert (got(rule, name, "v2_1"), got(rule, name, "may")) == (v, m), (rule, name)
    head = res["scores"]["secondary"]["determinate"]
    assert head["v2_1"]["kappa"] == pytest.approx(0.8557, abs=1e-4)
    assert head["v2_1"]["kappa_ci95"] == pytest.approx([0.7583, 0.9352], abs=1e-4)
    assert head["may"]["kappa"] == pytest.approx(0.8281, abs=1e-4)
    assert head["may"]["kappa_ci95"] == pytest.approx([0.7318, 0.9194], abs=1e-4)
    assert head["v2_1"]["agreement_ci95"] == pytest.approx([0.7792, 0.9328], abs=1e-4)
    p = head["paired"]
    assert (p["both_correct"], p["only_v2_1"], p["only_may"], p["neither"]) == (57, 6, 4, 5)
    assert p["mcnemar_exact_p"] == pytest.approx(0.7539, abs=1e-4)
    assert p["v2_1_minus_may_ci95"] == pytest.approx([-0.0556, 0.1111], abs=1e-4)
    # item 12 misses under every registry outcome and is in the headline set; item 63 waits
    assert 12 in head["items"] and 63 not in head["items"]
    v23 = {r["item"]: r for r in res["v23"]["strings"]}
    assert v23[12]["pending_registry"] is False and v23[63]["pending_registry"] is True
    assert v23[94]["branches"] == "V23_medical_school"
    for f in an.OUTPUTS:
        assert "@" not in (out / f).read_text()
