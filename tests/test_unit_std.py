"""Standardized units (config/units_std_v2.yaml, rules S1-S7): each rule is tested on the fault
that motivated it, with unit texts and names as they occur in the frozen unit table. Version 2's
changes (config changes_from_v1) are tested on the faults the review of the version 1 build
found (30 Nov 2026)."""

import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from ai_diabetology import unit_std as us

ROOT = Path(__file__).resolve().parents[1]


def load(name: str):
    path = ROOT / "scripts/revision" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def rules() -> us.Rules:
    return us.load_rules()  # the frozen file, checked against its lock


def key(name, rules):
    return us.name_key(name, rules)


def places(*own, gazetteer=()):
    return us.Places(
        frozenset(us.place_key(x) for x in own), frozenset(us.place_key(x) for x in gazetteer)
    )


# --------------------------------------------------------------------------------------
# The frozen file
# --------------------------------------------------------------------------------------


def test_rules_file_equals_its_lock():
    lock = json.loads(us.LOCK.read_text())
    assert lock["sha256"] == hashlib.sha256(us.CONFIG.read_bytes()).hexdigest()


def test_version_1_is_kept_frozen_as_its_record():
    lock = json.loads(us.LOCK_V1.read_text())
    assert lock["sha256"] == hashlib.sha256(us.CONFIG_V1.read_bytes()).hexdigest()
    cfg = yaml.safe_load(us.CONFIG.read_text())
    assert cfg["version"] == "units_std_v2"
    assert cfg["supersedes"]["lock_sha256"] == lock["sha256"]
    v1 = yaml.safe_load(us.CONFIG_V1.read_text())
    assert {k: v["text"] for k, v in cfg["rules"].items()} == {
        k: v["text"] for k, v in v1["rules"].items()
    }  # the agreed rule texts are unchanged; only details changed


def test_changed_rules_file_is_refused(tmp_path):
    cfg = tmp_path / "rules.yaml"
    cfg.write_text(us.CONFIG.read_text() + "\n# edited\n")
    with pytest.raises(us.FrozenError):
        us.load_config(cfg, us.LOCK)


def test_rule_texts_are_the_agreed_ones():
    cfg = yaml.safe_load(us.CONFIG.read_text())
    assert set(cfg["rules"]) == {f"S{i}" for i in range(1, 8)}
    assert "first comma-separated" in cfg["rules"]["S2"]["text"]
    assert "NOT merged automatically" in cfg["rules"]["S4"]["text"]
    assert cfg["rules"]["S3"]["stop_words"] == ["the", "of", "and", "for", "in", "at", "&"]


# --------------------------------------------------------------------------------------
# S3: normalization (each pair below is one unit written two ways in the unit table)
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "a, b",
    [
        ("Dept. of Biomedical Informatics", "Department of Biomedical Informatics"),
        ("Dep. of Gastroenterology", "Department of Gastroenterology"),
        ("Div. of Endocrinology and Metabolism", "Division of Endocrinology and Metabolism"),
        ("Centre for Bio-Inspired Technology", "Center for Bio-Inspired Technology"),
        ("Key Lab of Ocular Fundus Diseases", "Key Laboratory of Ocular Fundus Diseases"),
        ("Department of Paediatrics", "Department of Pediatrics"),
        ("Department of Orthopaedic Surgery", "Department of Orthopedic Surgery"),
        ("Department of Anaesthesiology", "Department of Anesthesiology"),
        (
            "Healthy Longevity Translational Research Programme",
            "Healthy Longevity Translational Research Program",
        ),
        ("Endocrinology Department", "Department of Endocrinology"),
        ("Department of Toxicology and Pharmacology", "Department of Pharmacology and Toxicology"),
        (
            "Department of Epidemiology & Biostatistics",
            "Department of Epidemiology and Biostatistics",
        ),
        ("Bioinformatics Institute (BII)", "Bioinformatics Institute"),
        ("The William Harvey Research Institute", "William Harvey Research Institute"),
        ("Children's Hospital", "Childrens Hospital"),
        ("Département d'Endocrinologie", "Departement d'Endocrinologie"),
    ],
)
def test_same_unit_written_two_ways_has_one_key(a, b, rules):
    assert key(a, rules) == key(b, rules)


@pytest.mark.parametrize(
    "a, b",
    [
        # a division and its department (S4: units at different levels are not merged)
        ("Division of Endocrinology", "Department of Medicine"),
        ("Division of Endocrinology", "Department of Endocrinology"),
        # a laboratory and its department
        ("Laboratory of Medical Informatics", "Department of Medical Informatics"),
        # two differently named departments
        ("Department of Urology", "Department of General Surgery"),
        # plural and singular are different words (not in the abbreviation map)
        (
            "Department of Internal Medicine",
            "Department of Internal Medicine and Liver Research Institute",
        ),
    ],
)
def test_different_units_keep_different_keys(a, b, rules):
    assert key(a, rules) != key(b, rules)


def test_med_is_expanded_only_where_unambiguous(rules):
    assert key("Dept. of Med.", rules) == key("Department of Medicine", rules)
    assert key("Internal Med", rules) == key("Internal Medicine", rules)
    assert key("Med. Ctr.", rules) == key("Medical Center", rules)
    assert key("Med Sch", rules) == key("Medical School", rules)
    assert "med" in key("Med-X Institute", rules).split()  # no reading settles it


def test_parenthesized_text_that_is_no_acronym_stays(rules):
    assert key("Department of Medicine (Rehabilitation)", rules) != key(
        "Department of Medicine", rules
    )
    assert us.is_acronym("CIBERDEM") and us.is_acronym("D3M") and not us.is_acronym("Rehab")


# --------------------------------------------------------------------------------------
# S2: the unit's name
# --------------------------------------------------------------------------------------


def test_most_specific_first_unit_is_kept(rules):
    text = "Division of Endocrinology, Department of Medicine, X University, Boston, MA, USA"
    inst = us.institution_keys(["X University"], rules)
    e = us.unit_name(text, inst, places("Boston"), rules)
    assert (e.name, e.position) == ("Division of Endocrinology", 0)


def test_institution_name_first_is_skipped(rules):
    inst = us.institution_keys(["University of Washington", "UW"], rules)
    e = us.unit_name(
        "University of Washington, School of Public Health, Seattle, WA, USA",
        inst,
        places("Seattle"),
        rules,
    )
    assert e.name == "School of Public Health"


def test_institution_name_with_accents_legal_form_or_country_tag_is_skipped(rules):
    assert us.is_institution_name(
        "Universite Libre de Bruxelles",
        us.institution_keys(["Université Libre de Bruxelles"], rules),
        rules,
    )
    assert us.is_institution_name(
        "Klinikum Chemnitz gGmbH", us.institution_keys(["Klinikum Chemnitz"], rules), rules
    )
    assert us.is_institution_name(
        "Antaros Medical AB", us.institution_keys(["Antaros Medical (Sweden)"], rules), rules
    )


def test_legal_form_segment_is_part_of_the_name(rules):
    inst = us.institution_keys(["Taurean Holdings, LLC"], rules)
    e = us.unit_name("Taurean Holdings, LLC, Orem, Utah, USA", inst, places("Orem"), rules)
    assert e.name == ""
    inst = us.institution_keys(["iKang Guobin Healthcare Group Co, Ltd"], rules)
    e = us.unit_name("iKang Guobin Healthcare Group Co, Ltd, Beijing, China", inst, places(), rules)
    assert e.name == ""


def test_name_holding_a_comma_is_matched_across_segments(rules):
    inst = us.institution_keys(
        ["Genome Institute of Singapore", "Agency for Science, Technology and Research"], rules
    )
    e = us.unit_name(
        "Genome Institute of Singapore (GIS), Agency for Science, Technology and Research "
        "(ASTAR), Singapore, Singapore",
        inst,
        places("Singapore"),
        rules,
    )
    assert e.name == ""


def test_parent_organization_is_not_a_unit(rules):
    # the institute is the institution; ROR names Helmholtz Munich as its parent
    own = ["Institute of Diabetes Research"]
    parent = ["Helmholtz Zentrum München", "Helmholtz Munich"]
    text = "Institute of Diabetes Research, Helmholtz Zentrum Munchen, Neuherberg, Germany"
    assert us.unit_name(text, us.institution_keys(own, rules), places(), rules).name == (
        "Helmholtz Zentrum Munchen"
    )
    assert us.unit_name(text, us.institution_keys(own + parent, rules), places(), rules).name == ""


@pytest.mark.parametrize(
    "segment, own, gazetteer",
    [
        ("Northridge", (), ("Northridge",)),  # Medtronic, Northridge, CA, USA
        ("Henan Province", (), ("Henan",)),  # a region with a place word
        ("Chisinau mun.", (), ("Chisinau",)),
        ("Leander", ("Leander",), ()),  # a local identifier's city
        ("Boston, MA 02115".split(", ")[1], (), ()),  # a state code and ZIP
        ("38642 Goslar", (), ()),
        ("Oxford OX4 4GE", (), ()),
        ("USA", (), ()),
        ("United Kingdom", (), ()),
        ("Ingolstadter Landstrasse 1", (), ()),
        ("Fruebjergvej 3", (), ()),
        ("873 Centre Road", (), ()),  # "Centre" is a unit word, Road ends it
        ("Passeig de la Vall d'Hebron", (), ()),
        ("Goliev trg 3", (), ()),
        ("Room A5-132", (), ()),
    ],
)
def test_address_parts(segment, own, gazetteer, rules):
    assert us.is_address(segment, places(*own, gazetteer=gazetteer), rules)


@pytest.mark.parametrize(
    "segment",
    [
        "Research Unit 1153",
        "Inserm U1018",
        "Department of Medicine",
        "Diabetes Center",
        "Key Laboratory of Hepatitis C",
    ],
)
def test_units_with_numbers_or_place_like_words_are_not_addresses(segment, rules):
    assert not us.is_address(segment, places(gazetteer=("Medicine Hat", "Diabetes")), rules)


def test_gazetteer_place_is_not_read_inside_a_unit_name(rules):
    # a city of some ROR record that is also a unit's whole name with a unit word
    assert not us.is_address(
        "Victoria Research Laboratories", places(gazetteer=("Victoria",)), rules
    )


def test_list_markers_and_invisible_characters_are_removed(rules):
    seg = us.clean_segment("a 1 Division of Chemical Pathology", rules)
    assert seg == "1 Division of Chemical Pathology"  # the number stays for the address test
    assert us.name_text(seg, rules) == "Division of Chemical Pathology"
    assert us.clean_segment("a a School of Basic Sciences", rules) == "School of Basic Sciences"
    assert us.clean_segment("1] Vascular Biology Laboratory", rules) == (
        "Vascular Biology Laboratory"
    )
    assert us.clean_segment("‏College of Medicine", rules) == "College of Medicine"
    assert us.clean_segment("1st Department of Cardiology", rules) == (
        "1st Department of Cardiology"
    )
    assert us.draw_key("‏College of Medicine") == us.draw_key("College of Medicine")


def test_text_naming_no_unit_gives_an_empty_name(rules):
    inst = us.institution_keys(["Medical University of Vienna"], rules)
    e = us.unit_name(
        "Medical University of Vienna, Vienna, Austria", inst, places("Vienna", "Austria"), rules
    )
    assert (e.name, e.position) == ("", -1)


# --------------------------------------------------------------------------------------
# S1, S4, S6: standardized units
# --------------------------------------------------------------------------------------


def test_merging_is_within_one_institution(rules):
    units = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3", "u4"],
            "institution_id": ["I1", "I1", "I2", "I1"],
            "unit_name": [
                "Dept. of Ophthalmology",
                "Department of Ophthalmology",
                "Department of Ophthalmology",  # same name at another institution
                "Division of Ophthalmology",
            ],
        }
    )
    st = us.standardize(units, rules).set_index("unit_id")["std_unit_id"]
    assert st["u1"] == st["u2"]
    assert st["u3"] != st["u1"]
    assert st["u4"] != st["u1"]


def test_acronym_alone_joins_the_one_unit_that_carries_it(rules):
    units = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3", "u4", "u5"],
            "institution_id": ["I1", "I1", "I2", "I3", "I3"],
            "unit_name": [
                "CIBER de Diabetes y Enfermedades Metabolicas Asociadas (CIBERDEM)",
                "CIBERDEM",
                "CIBERDEM",  # another institution: no carrier there
                "Center for X (CX)",
                "CX",
            ],
        }
    )
    st = us.standardize(units, rules).set_index("unit_id")
    assert st.at["u1", "std_unit_id"] == st.at["u2", "std_unit_id"]
    assert bool(st.at["u2", "via_acronym"])
    assert st.at["u3", "std_unit_id"] != st.at["u2", "std_unit_id"]
    assert st.at["u4", "std_unit_id"] == st.at["u5", "std_unit_id"]


def test_acronym_carried_by_two_units_is_not_joined(rules):
    units = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3"],
            "institution_id": ["I1", "I1", "I1"],
            "unit_name": ["Center for Alpha (CA)", "Center for Analytics (CA)", "CA"],
        }
    )
    st = us.standardize(units, rules).set_index("unit_id")["std_unit_id"]
    assert len({st["u1"], st["u2"], st["u3"]}) == 3


def test_no_institution_and_unit_not_specified_are_not_nodes():
    assert us.exclusion("none", "V04") == "no_institution"
    assert us.exclusion("none", "V23") == "no_institution"
    assert us.exclusion("ror", "V23") == "unit_not_specified"
    assert us.exclusion("local", "V23") == "unit_not_specified"
    assert us.exclusion("ror", "V04") == ""
    assert us.exclusion("local", "UNRESOLVED") == ""


def test_standardize_refuses_a_unit_without_institution(rules):
    units = pd.DataFrame({"unit_id": ["u1"], "institution_id": [None], "unit_name": ["Dept"]})
    with pytest.raises(us.FrozenError):
        us.standardize(units, rules)


# --------------------------------------------------------------------------------------
# S5, S7
# --------------------------------------------------------------------------------------


def test_majority_domain_counts_units_then_publications_then_code():
    assert us.majority_domain(["V04", "V04", "V08"], {"V04": 1, "V08": 50}) == "V04"
    assert us.majority_domain(["V04", "V08"], {"V04": 3, "V08": 5}) == "V08"
    assert us.majority_domain(["V08", "V04"], {"V04": 2, "V08": 2}) == "V04"
    assert us.majority_domain(["UNRESOLVED", "V10"], {}) == "V10"
    assert us.majority_domain(["UNRESOLVED"], {}) == "UNRESOLVED"


def test_display_name_is_the_most_frequent_spelling():
    names = ["Dept. of Medicine", "Department of Medicine", "Department of Medicine"]
    assert us.display_name(names, [5, 1, 1]) == "Dept. of Medicine"
    assert us.display_name(names, [1, 1, 1]) == "Department of Medicine"


# --------------------------------------------------------------------------------------
# The check: draw, page, import, score
# --------------------------------------------------------------------------------------


def test_weighted_order_is_seeded_and_never_draws_weight_zero():
    ck = load("unit_std_check")
    w = np.array([0, 5, 1, 0, 3])
    a = ck.weighted_order(w, np.random.default_rng(1))
    b = ck.weighted_order(w, np.random.default_rng(1))
    assert list(a) == list(b)
    assert sorted(a) == [1, 2, 4]


def test_wilson_interval():
    ck = load("unit_std_check")
    lo, hi = ck.wilson(54, 73)
    assert lo == pytest.approx(0.6289, abs=1e-4) and hi == pytest.approx(0.8266, abs=1e-4)
    assert ck.wilson(0, 0) == [None, None]
    assert ck.wilson(10, 10)[1] == 1.0


def _items():
    items = [
        {
            "item": 1,
            "institution": "Inst One",
            "name_a": "Dept. of X",
            "context_a": "Inst One",
            "name_b": "Department of X",
            "context_b": "",
        },
        {
            "item": 2,
            "institution": "Inst Two",
            "name_a": "Division of Y",
            "context_a": "Department of Medicine, Inst Two",
            "name_b": "Department of Y",
            "context_b": "Inst Two",
        },
    ]
    ck = load("unit_std_check")
    return ck, {"rater": "A", "n": 2, "items_sha256": ck.canonical_sha(items), "items": items}


def test_import_refuses_changed_items_and_early_answers(tmp_path):
    ck, doc = _items()
    changed = json.loads(json.dumps(doc))
    changed["items"][0]["name_b"] = "Department of Z"
    with pytest.raises(us.FrozenError):
        ck.check_store(changed, doc)
    ck.check_store(json.loads(json.dumps(doc)), doc)
    d = tmp_path / "answers"
    d.mkdir()
    (d / "A-001.json").write_text(
        json.dumps({"rater": "A", "item": 1, "verdict": "same", "at": "2026-11-30T15:00:00+00:00"})
    )
    got = ck.read_answers(d, 2, "2026-11-30T14:00:00+00:00")
    assert got["verdict"].tolist() == ["same", ""]
    with pytest.raises(us.FrozenError):
        ck.read_answers(d, 2, "2026-11-30T16:00:00+00:00")
    (d / "A-002.json").write_text(
        json.dumps(
            {"rater": "A", "item": 2, "verdict": "merged", "at": "2026-11-30T15:00:00+00:00"}
        )
    )
    with pytest.raises(us.FrozenError):
        ck.read_answers(d, 2, "2026-11-30T14:00:00+00:00")


def test_score_separates_cant_tell():
    ck, doc = _items()
    key = {"pairs": [{"item": 1, "kind": "merged"}, {"item": 2, "kind": "kept_apart"}]}
    ans = pd.DataFrame({"item": [1, 2], "verdict": ["cant_tell", "same"], "note": ["", ""]})
    s = ck.score(ans, key, doc)
    assert s["merge_precision"]["judged"] == 0 and s["merge_precision"]["cant_tell"] == 1
    assert s["missed_merge_rate"]["share_same"] == 1.0
    assert s["kept_apart_judged_same"][0]["name_a"] == "Division of Y"


def test_items_carry_no_rule_decision():
    ck = load("unit_std_check")
    pairs = [
        {
            "kind": "merged",
            "institution_id": "I1",
            "institution": "Inst",
            "std_unit_a": "su1",
            "std_unit_b": "su1",
            "unit_a": "u1",
            "unit_b": "u2",
            "names": ["Dept. of X", "Department of X"],
            "contexts": ["Inst", ""],
            "jaccard": 1.0,
            "n_publications": 3,
        },
        {
            "kind": "kept_apart",
            "institution_id": "I2",
            "institution": "Inst 2",
            "std_unit_a": "su2",
            "std_unit_b": "su3",
            "unit_a": "u3",
            "unit_b": "u4",
            "names": ["Division of Y", "Department of Y"],
            "contexts": ["Inst 2", "Inst 2"],
            "jaccard": 0.5,
            "n_publications": 4,
        },
    ]
    doc, key = ck.build_items(pairs, np.random.default_rng(0))
    assert all(tuple(it) == ck.ITEM_FIELDS for it in doc["items"])
    text = json.dumps(doc)
    for word in ("merged", "kept_apart", "su1", "jaccard", "I1"):
        assert word not in text
    assert {p["kind"] for p in key["pairs"]} == {"merged", "kept_apart"}


def test_page_is_blind_and_shows_the_rules_verbatim():
    pg = load("unit_std_page")
    src = ROOT / "scripts/revision/unit_std_page"
    page = pg.build(
        (src / "template.html").read_text(), (src / "script.js").read_text(), pg.page_data(175)
    )
    key = {"pairs": [{"institution_id": "05m7pjf47"}]}
    items = {"items": [{"item": 1, "institution": "University College Dublin"}]}
    pg.check_page(page, key, items, 175)
    for phrase in (
        "Answer: Same, Different or Can't tell. Optionally add a note.",
        "You will not see whether the rules merged the pair.",
        "a center and a department in similar fields",
        "unitcheck/rater_A",
        "Below each name is the rest of its affiliation as written, without the address.",
        'id="ctx-a"',
    ):
        assert phrase in page
    assert pg.blinding_problems(page + " su0123456789ab", key, items)
    assert pg.blinding_problems(page + " kept_apart", key, items)
    assert pg.blinding_problems(page + " University College Dublin", key, items)


# --------------------------------------------------------------------------------------
# Version 2 (changes_from_v1): each from the fault the review of the version 1 build found
# --------------------------------------------------------------------------------------

SJTU = ["Shanghai Jiao Tong University", "SJTU"]


def sjtu(rules):
    return us.institution_names(SJTU, rules)


def test_site_is_the_hospital_next_to_the_unit(rules):
    inst = sjtu(rules)
    pl = places("Shanghai", "China")
    a = us.unit_name(
        "Department of Ophthalmology, Xinhua Hospital, School of Medicine, Shanghai Jiao Tong "
        "University, Shanghai, China",
        inst,
        pl,
        rules,
    )
    b = us.unit_name(
        "Department of Ophthalmology, Shanghai General Hospital Affiliated to Shanghai Jiao Tong "
        "University School of Medicine, Shanghai, China",
        inst,
        pl,
        rules,
    )
    assert a.name == b.name == "Department of Ophthalmology"
    assert a.site == "Xinhua Hospital"
    assert us.site_key(a.site, inst, rules, pl) == "hospital xinhua"
    # cut at "Affiliated to" + the institution's name; the city first is dropped
    assert us.site_key(b.site, inst, rules, pl) == "general hospital"
    assert us.site_key("Shanghai General Hospital", inst, rules, pl) == "general hospital"
    # the institution's name before "Affiliated": the part after it is the site
    assert us.site_key(
        "Shanghai Jiao Tong University School of Medicine Affiliated Ninth People's Hospital",
        inst,
        rules,
        pl,
    ) == us.site_key("Ninth People's Hospital", inst, rules, pl)
    # a site word alone names no site; two words are kept whole ("Beijing Hospital")
    assert not us.has_site_word("Campus", rules)
    assert us.site_key("Beijing Hospital", inst, rules, places("Beijing")) == "beijing hospital"


def test_same_department_at_two_hospitals_is_two_standardized_units(rules):
    # the fault: Shanghai Jiao Tong University's "Department of Ophthalmology" was one node of
    # 34 units from Xinhua, Shanghai General, Sixth People's and Tong Ren hospitals (S4: different
    # named sites are not merged)
    units = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3", "u4", "u5"],
            "institution_id": ["I1"] * 4 + ["I2"],
            "unit_name": ["Department of Ophthalmology"] * 3
            + ["Dept. of Ophthalmology", "Department of Ophthalmology"],
            "site_key": ["hospital xinhua", "general hospital", "", "hospital xinhua", "x"],
        }
    )
    st = us.standardize(units, rules).set_index("unit_id")
    assert st.at["u1", "std_unit_id"] == st.at["u4", "std_unit_id"]
    assert len(set(st.loc[["u1", "u2", "u3"], "std_unit_id"])) == 3  # two sites and no site
    assert st.at["u1", "std_key"] == "hospital xinhua|department ophthalmology"
    # one site only: the site is not part of the key (u5 alone at I2; and no-site units join)
    one = units.assign(site_key=["hospital xinhua", "", "", "hospital xinhua", "x"])
    st1 = us.standardize(one, rules).set_index("unit_id")
    assert len(set(st1.loc[["u1", "u2", "u3", "u4"], "std_unit_id"])) == 1
    assert not st1.loc[["u1", "u2"], "site_split"].any()


def test_name_holding_commas_continues_to_its_and(rules):
    inst = us.institution_names(
        ["University of Pennsylvania", "Perelman School of Medicine"], rules
    )
    e = us.unit_name(
        "Department of Biostatistics, Epidemiology and Informatics, Perelman School of Medicine, "
        "University of Pennsylvania, Philadelphia, PA, USA",
        inst,
        places("Philadelphia"),
        rules,
    )
    assert e.name == "Department of Biostatistics, Epidemiology and Informatics"
    assert e.span == 2
    e = us.unit_name(
        "Division of Endocrinology, Diabetes & Metabolism, X University", inst, places(), rules
    )
    assert e.name == "Division of Endocrinology, Diabetes & Metabolism"
    # the next segment names another unit: no continuation
    e = us.unit_name(
        "Department of Medicine, Endocrinology and Diabetes Unit, X University",
        inst,
        places(),
        rules,
    )
    assert e.name == "Department of Medicine"


@pytest.mark.parametrize(
    "text, gone",
    [
        ("Lions Eye Institute, 2 Verdun St, Perth, Australia", "Verdun St"),
        ("Baker Heart and Diabetes Institute, 75 Commercial Rd, Melbourne", "Commercial Rd"),
        ("Singapore National Eye Center, 11 Third Hospital Avenue, Singapore", "Third Hospital"),
        ("Joslin Diabetes Center, One Joslin Place, Boston, MA 02215, USA", "Joslin Place"),
        ("Joslin Diabetes Center, One Joslin Pl, Boston, MA, USA", "Joslin Pl"),
        ("BioMap, 10 Beilun Industrial Park, Beijing", "Beilun"),
    ],
)
def test_house_number_streets_are_addresses(text, gone, rules):
    # the fault: "2 Verdun St" lost its "2" as a list marker, so no street rule fired
    inst = us.institution_names([text.split(",")[0]], rules)
    e = us.unit_name(text, inst, places("Perth", "Melbourne", "Singapore", "Boston"), rules)
    assert gone not in e.name


def test_numbers_before_unit_words_are_not_addresses(rules):
    pl = places()
    assert not us.is_address("152 Davey Laboratory", pl, rules)
    assert not us.is_address("1 Lilly Corporate Center", pl, rules)
    inst = us.institution_names(["Eli Lilly and Company"], rules)
    a = us.unit_name(
        "Eli Lilly and Company, 1 Lilly Corporate Center, Indianapolis", inst, pl, rules
    )
    b = us.unit_name("Eli Lilly and Company, Lilly Corporate Center, Indianapolis", inst, pl, rules)
    assert a.name == b.name == "Lilly Corporate Center"


def test_most_specific_unit_replaces_a_faculty(rules):
    inst = us.institution_names(["University of Ljubljana"], rules)
    e = us.unit_name(
        "University of Ljubljana, Faculty of Medicine, Department of Family Medicine, Poljanski "
        "nasip 58, 1000 Ljubljana, Slovenia",
        inst,
        places("Ljubljana", "Slovenia"),
        rules,
    )
    assert (e.name, e.moved) == ("Department of Family Medicine", True)
    inst = us.institution_names(["University of Utah"], rules)
    e = us.unit_name(
        "School of Medicine, Department of Biomedical Informatics, University of Utah",
        inst,
        places(),
        rules,
    )
    assert e.name == "Department of Biomedical Informatics"
    # the department comes after the institution's name: the faculty stays
    e = us.unit_name(
        "Faculty of Medicine, University of Utah, Department of Surgery", inst, places(), rules
    )
    assert (e.name, e.moved) == ("Faculty of Medicine", False)
    # a hospital passed over becomes the site
    e = us.unit_name(
        "Xinhua Hospital, Department of Ophthalmology, Shanghai Jiao Tong University",
        sjtu(rules),
        places(),
        rules,
    )
    assert (e.name, e.site) == ("Department of Ophthalmology", "Xinhua Hospital")


def test_institution_name_inside_a_unit_name_is_removed(rules):
    mgh = us.institution_names(["Massachusetts General Hospital", "MGH"], rules)
    assert us.unit_key("MGH Laboratory of Computer Science", mgh, rules) == us.unit_key(
        "Laboratory of Computer Science", mgh, rules
    )
    assert us.unit_key(
        "Massachusetts General Hospital Department of Emergency Medicine", mgh, rules
    ) == us.unit_key("Department of Emergency Medicine", mgh, rules)
    zju = us.institution_names(["Zhejiang University"], rules)
    assert us.unit_key("Zhejiang University School of Medicine", zju, rules) == us.unit_key(
        "School of Medicine", zju, rules
    )
    # only what holds a unit word is stripped: the rest would not name a unit
    novo = us.institution_names(["Novo Nordisk"], rules)
    assert us.unit_key("Novo Nordisk A/S", novo, rules) == us.name_key("Novo Nordisk A/S", rules)
    jph = us.institution_names(["Jiangsu Province Hospital"], rules)
    assert us.unit_key("Jiangsu Province Hospital of Chinese Medicine", jph, rules) == (
        us.name_key("Jiangsu Province Hospital of Chinese Medicine", rules)
    )
    # a one-word name counts only as an acronym written in capitals
    assert us.unit_key("Mgh Laboratory of X", mgh, rules) != us.unit_key(
        "Laboratory of X", mgh, rules
    )


@pytest.mark.parametrize(
    "text, name",
    [
        # check item 47: commas inside parentheses split the name
        (
            "Department of Medicine (Wiebe, Liu), University of Alberta, Edmonton",
            "Department of Medicine",
        ),
        # check item 144: a note prefix
        (
            "Currently at Department of Epidemiology, Harvard T.H. Chan School of Public Health",
            "Department of Epidemiology",
        ),
        ("Present Address: Gene Expression Laboratory, X University", "Gene Expression Laboratory"),
        # check item 157: a leading number of three or more digits
        (
            "14434 Department of Electrical and Computer Engineering, University of Utah",
            "Department of Electrical and Computer Engineering",
        ),
        # a parenthesis left open
        ("Cancer Institute (Key Laboratory of Cancer Prevention", "Cancer Institute"),
    ],
)
def test_text_artifacts_are_removed_from_names(text, name, rules):
    inst = us.institution_names(
        [
            "University of Alberta",
            "Harvard T.H. Chan School of Public Health",
            "X University",
            "University of Utah",
        ],
        rules,
    )
    assert us.unit_name(text, inst, places("Edmonton"), rules).name == name


def test_split_top_keeps_commas_inside_parentheses():
    assert us.split_top("A (b, c), D") == ["A (b, c)", " D"]
    assert us.split_top("A (b, c, D") == ["A (b", " c", " D"]  # unmatched: no protection


# --------------------------------------------------------------------------------------
# Version 2: the check
# --------------------------------------------------------------------------------------


def test_import_accepts_a_store_that_returns_sorted_keys():
    # the fault: the page store returns each document's keys sorted; the import hashed them as
    # returned and refused a correct store
    ck, doc = _items()
    sorted_store = json.loads(json.dumps(doc, sort_keys=True))
    assert list(sorted_store["items"][0]) != list(doc["items"][0])
    ck.check_store(sorted_store, doc)
    extra = json.loads(json.dumps(doc))
    extra["items"][0]["kind"] = "merged"
    with pytest.raises(us.FrozenError):
        ck.check_store(extra, doc)


def test_partial_score_does_not_block_the_import(tmp_path):
    ck, doc = _items()
    p = ck.Paths(tmp_path)
    p.check.mkdir(parents=True)
    p.score_partial.write_text("{}")
    p.score.write_text(json.dumps({"complete": False}))
    with pytest.raises(FileNotFoundError):  # gets past the score check to read items.json
        ck.cmd_import(p, tmp_path / "answers", tmp_path / "store.json")
    p.score.write_text(json.dumps({"complete": True}))
    with pytest.raises(SystemExit):
        ck.cmd_import(p, tmp_path / "answers", tmp_path / "store.json")


def _table(rows):
    cols = [
        "std_unit_id",
        "institution_id",
        "institution_name",
        "std_domain",
        "unit_key",
        "n_publications",
        "institution_itself",
        "n_units",
        "display_name",
    ]
    return pd.DataFrame(rows, columns=cols)


def test_close_pairs_one_institution_one_domain_jaccard_and_one_per_institution():
    ck = load("unit_std_check")
    t = _table(
        [
            ["s1", "I1", "One", "V01", "department ophthalmology", 5, False, 1, "Dept Ophth"],
            ["s2", "I1", "One", "V01", "department ophthalmology visual", 4, False, 1, "DOVS"],
            ["s3", "I1", "One", "V01", "ophthalmology visual", 3, False, 1, "OVS"],
            ["s4", "I1", "One", "V02", "department ophthalmology", 9, False, 1, "Other dom"],
            ["s5", "I2", "Two", "V01", "department ophthalmology", 2, False, 1, "Dept"],
            ["s6", "I2", "Two", "V01", "department ophthalmology visual", 2, False, 1, "DO"],
            ["s7", "I3", "Three", "V01", "division endocrinology", 2, False, 1, "Div"],
            ["s8", "I3", "Three", "V01", "department surgery", 2, False, 1, "Surg"],
        ]
    )
    c = ck.close_candidates(t, 0.5)
    assert set(map(tuple, c[["std_unit_a", "std_unit_b"]].to_numpy())) == {
        ("s1", "s2"),
        ("s2", "s3"),
        ("s5", "s6"),
    }  # never across institutions or domains; s1-s3 have a Jaccard of 1/3
    units = pd.DataFrame(
        {
            "unit_id": [f"u{i}" for i in range(1, 9)],
            "std_unit_id": [f"s{i}" for i in range(1, 9)],
            "is_node": True,
            "unit_name": t["display_name"],
            "display_name": t["display_name"],
            "n_publications": t["n_publications"],
            "context": "ctx",
        }
    )
    out, n, ni = ck.close_pairs(units, t, 2, 0.5, np.random.default_rng(3))
    assert (n, ni) == (3, 2) and len({p["institution_id"] for p in out}) == 2
    assert all(p["contexts"] == ["ctx", "ctx"] for p in out)
    # a standardized unit drawn as merged is not drawn as a close pair
    c = ck.close_candidates(t, 0.5, frozenset({"s1", "s5"}))
    assert set(map(tuple, c[["std_unit_a", "std_unit_b"]].to_numpy())) == {("s2", "s3")}


def test_merged_draw_takes_members_that_look_different():
    ck = load("unit_std_check")
    t = _table(
        [
            ["s1", "I1", "One", "V01", "department ophthalmology", 9, False, 3, "Dept"],
            ["s2", "I2", "Two", "V01", "department surgery", 9, False, 2, "Surg"],
        ]
    )
    units = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3", "u4", "u5"],
            "std_unit_id": ["s1", "s1", "s1", "s2", "s2"],
            "is_node": True,
            "unit_name": ["Department of Ophthalmology"] * 3 + ["Department of Surgery"] * 2,
            "context": [
                "Xinhua Hospital, SJTU",
                "xinhua hospital, SJTU",
                "Renji Hospital, SJTU",
                "Two",
                "Two.",
            ],
            "n_publications": 1,
        }
    )
    cand, info, _ = ck.merged_candidates(units, t)
    assert list(cand["std_unit_id"]) == ["s1"]  # s2's members look alike: counted as right
    assert info["members_all_alike"] == 1 and info["members_differ_publications"] == 9
    for seed in range(5):
        (p,), _ = ck.merged_pairs(units, t, 1, np.random.default_rng(seed))
        assert ck.look(p["names"][0], p["contexts"][0]) != ck.look(p["names"][1], p["contexts"][1])
        assert "Renji Hospital, SJTU" in p["contexts"]


def test_precision_over_all_multi_member_units():
    ck = load("unit_std_check")
    prec = {"share_same": 0.8, "wilson95": [0.7, 0.9]}
    info = {"members_all_alike_publications": 300, "members_differ_publications": 100}
    out = ck.all_multi_member(prec, info)
    assert out["estimate"] == 0.95 and out["wilson95_carried"] == [0.925, 0.975]
    assert ck.all_multi_member({"share_same": None, "wilson95": [None, None]}, info) is None


def test_enter_on_a_button_or_the_rules_heading_does_not_also_move():
    js = (ROOT / "scripts/revision/unit_std_page/script.js").read_text()
    guard = js.index('e.target.closest("button, summary, a")')
    assert guard < js.index('if (e.key === "Enter") { nextOpen(); return; }')
