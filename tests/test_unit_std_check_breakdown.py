"""Breakdown of the scored hand check of the standardized units
(scripts/revision/unit_std_check_breakdown.py). Each test is built from a pair or fault seen in
the 175 items, or from what the breakdown must never do (rescore differently, overwrite)."""

import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest

from ai_diabetology import unit_std as us

ROOT = Path(__file__).resolve().parents[1]


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts/revision" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bd = load("unit_std_check_breakdown")
chk = load("unit_std_check")


@pytest.fixture(scope="module")
def rules() -> us.Rules:
    return us.load_rules()


def k(name, rules):
    return us.name_key(name, rules)


# --- 1. classes -----------------------------------------------------------------------


def classify(a, b, rules):
    return bd.classify(k(a, rules), k(b, rules), a, b, rules)


def test_identical_keys_are_the_site_class(rules):
    # item 34: one name at Beijing Tongren and Beijing Chao-Yang hospitals
    assert classify("Department of Endocrinology", "Department of Endocrinology", rules)[0] == "a"
    # item 165: the same key written with and without "(CVK)"
    assert classify("Department of Cardiology (CVK)", "Department of Cardiology", rules)[0] == "a"


def test_plural_hyphen_typo_and_acronym_are_spelling(rules):
    # items 14, 43, 47, 101, 56, 71, 83
    assert (
        classify(
            "Departments of Translational Research", "Department of Translational Research", rules
        )[0]
        == "b"
    )
    assert classify(
        "Norwegian Centre for eHealth Research", "Norwegian Centre for E-health Research", rules
    ) == ("b", "hyphenation")
    assert (
        classify(
            "Department of Neuroscience, Ophtalmology",
            "Department of Neuroscience, Ophthalmology",
            rules,
        )[0]
        == "b"
    )
    assert (
        classify("Institute of Information Science", "Institution of Information Science", rules)[0]
        == "b"
    )
    assert classify(
        "Bonn-Aachen International Center for IT",
        "Bonn-Aachen International Center for Information Technology (B-IT)",
        rules,
    ) == ("b", "acronym: it")
    assert classify(
        "NIHR Leicester Biomedical Research Centre",
        "National Institute for Health Research (NIHR) Leicester Biomedical Research Centre",
        rules,
    ) == (
        "b",
        "acronym: nihr",
    )
    assert (
        classify(
            "Interdisciplinary Consortium for Advanced Motion Performance",
            "Interdisciplinary Consortium on Advanced Motion Performance",
            rules,
        )[0]
        == "b"
    )


def test_an_acronym_must_cover_the_other_sides_extra_words(rules):
    # "IT" is not the acronym when the other side's extra words are not the run it abbreviates
    assert not bd.acronym_of("it", "Center for Information Technology", {"science"}, rules)
    assert bd.acronym_of("it", "Center for Information Technology", {"information"}, rules)


def test_containment_and_other_wording(rules):
    # item 26: a bare field name and "Department of" it; item 122: family medicine vs medicine
    assert classify("Endocrinology", "Department of Endocrinology", rules) == (
        "c",
        "extra words: department",
    )
    assert classify("Department of Family Medicine", "Department of Medicine", rules)[0] == "c"
    # item 57, 46, 159: different words are not spelling variants
    assert (
        classify("Department of Family Medicine", "Family and Community Medicine", rules)[0] == "d"
    )
    assert (
        classify(
            "Department of Anesthesiology, Perioperative and Pain Medicine",
            "Department of Anesthesia, Pain and Perioperative Medicine",
            rules,
        )[0]
        == "d"
    )
    assert (
        classify(
            "Second Department of Internal Medicine", "First Department of Internal Medicine", rules
        )[0]
        == "d"
    )


def test_spelling_variant_bounds():
    assert bd.spelling_variant("electronical", "electronic")
    assert bd.spelling_variant("optometry", "optometric")
    assert not bd.spelling_variant("physical", "computer")
    assert not bd.spelling_variant("electrical", "control")
    assert not bd.spelling_variant("uk", "us")  # short words: edit distance not used
    assert bd.singular("class") == "class" and bd.singular("sciences") == "science"
    assert bd.singular("bus") == "bus"


# --- 2. different named sites --------------------------------------------------------


def test_different_named_sites(rules):
    a = bd.context_sites("Beijing Tongren Hospital, Capital Medical University", rules)
    b = bd.context_sites("Beijing Chao-Yang Hospital, Capital Medical University", rules)
    assert len(a) == 1 and bd.different_sites(a, b)  # item 34
    # item 19: Moorfield / Moorfields Eye Hospital is one site written two ways
    assert not bd.different_sites(["eye hospital moorfield"], ["eye hospital moorfields"])
    # item 72: one hospital named inside a longer site
    assert not bd.different_sites(
        ["chest heart hospital liverpool university"],
        ["chest heart hospital john liverpool moores university"],
    )
    # item 143: one side names no site
    assert not bd.different_sites(["hospital severance"], [])


# --- 3. merge flags -----------------------------------------------------------------


def members(site="", site_key=""):
    return pd.DataFrame({"site": [site, ""], "site_key": [site_key, ""]})


def test_merge_flags(rules):
    # item 11: word order
    assert bd.merge_flags(
        "Department of Electrical and Computer Engineering",
        "Electrical and Computer Engineering Department",
        "computer department electrical engineering",
        members(),
        rules,
    ) == ["word_order"]
    # item 112: a repeated word dropped by the set, and a name holding commas
    f = bd.merge_flags(
        "Division of Endocrinology, Diabetes and Bone Disease and the Diabetes",
        "Division of Endocrinology, Diabetes, and Bone Disease",
        "bone diabetes disease division endocrinology",
        members(),
        rules,
    )
    assert "repeat_dropped" in f and "name_with_comma" in f
    # item 132: a member names a site the one-site rule did not split
    assert "site_not_split" in bd.merge_flags(
        "Department of Medicine",
        "Department of Medicine",
        "department medicine",
        members("Devision of Cardiology at JFK Medical Center", ""),
        rules,
    )


# --- 5. S2 fault detectors ------------------------------------------------------------


def test_s2_detectors(rules):
    assert bd.is_job_title("Clinical Psychologist of Arsenal.IT Veneto's Research Centre")
    assert bd.is_job_title("Project Manager of Arsenal.IT Veneto's Research Centre")
    assert not bd.is_job_title("Department of Psychology")
    assert not bd.is_job_title("Chair of Statistics")
    assert bd.is_semicolon_list("Beijing Tongren Hospital; Capital Medical University")
    assert bd.is_dangling("Department of Diabetology, Endocrinology, Metabolism and")
    assert not bd.is_dangling("Center for Science and Technology")
    assert (
        bd.institution_overlap(
            "chinese guangzhou medicine traditional university",
            "Guangzhou University of Chinese Medicine",
            rules,
        )
        >= 0.5
    )  # item 121
    assert bd.institution_overlap("college nursing", "University of Utah", rules) == 0.0


# --- 0. the official score is re-derived, never replaced -----------------------------


def tiny():
    items = {
        "items": [
            {
                "item": i,
                "institution": "X",
                "name_a": "A",
                "context_a": "",
                "name_b": "B",
                "context_b": "",
            }
            for i in (1, 2, 3)
        ]
    }
    key = {
        "pairs": [
            {"item": 1, "kind": "merged"},
            {"item": 2, "kind": "kept_apart"},
            {"item": 3, "kind": "kept_apart"},
        ]
    }
    answers = pd.DataFrame(
        {"item": [1, 2, 3], "verdict": ["same", "same", "cant_tell"], "note": "", "at": ""}
    )
    draw = {"eligible": {"merged": None}}
    score = {**chk.score(answers, key, items, None), "complete": True}
    imp = {"verdicts": {"same": 2, "different": 0, "cant_tell": 1}}
    return answers, key, items, draw, score, imp


def test_verify_official_accepts_the_score():
    answers, key, items, draw, score, imp = tiny()
    out = bd.verify_official(chk, answers, key, items, draw, score, imp)
    assert out["missed_merge_rate"]["same"] == 1


def test_verify_official_stops_on_any_difference():
    answers, key, items, draw, score, imp = tiny()
    bad = json.loads(json.dumps(score))
    bad["missed_merge_rate"]["same"] = 2
    with pytest.raises(bd.BreakdownError):
        bd.verify_official(chk, answers, key, items, draw, bad, imp)
    with pytest.raises(bd.BreakdownError):  # an answer changed after the import
        bd.verify_official(
            chk,
            answers.assign(verdict=["same", "different", "cant_tell"]),
            key,
            items,
            draw,
            score,
            imp,
        )
    with pytest.raises(bd.BreakdownError):  # a partial score
        bd.verify_official(chk, answers, key, items, draw, {**score, "complete": False}, imp)


def test_the_breakdown_is_written_once(tmp_path):
    (tmp_path / bd.OUT_JSON).write_text("{}")
    with pytest.raises(SystemExit):
        bd.main(["--out", str(tmp_path)])


@pytest.mark.skipif(not bd.SCORE.exists(), reason="the scored check is local data")
def test_on_the_scored_check(rules):
    """The breakdown of the real check adds up to the official score."""
    draw = json.loads(bd.DRAW.read_text())
    score = json.loads(bd.SCORE.read_text())
    imp = json.loads(bd.IMPORT.read_text())
    answers = pd.read_csv(
        bd.ANSWERS, dtype={"verdict": str, "note": str, "at": str}, keep_default_na=False
    )
    b = bd.breakdown(
        chk,
        answers,
        json.loads(bd.KEY.read_text()),
        json.loads(bd.ITEMS.read_text()),
        draw,
        score,
        imp,
        pd.read_parquet(bd.UNITS),
        pd.read_parquet(bd.TABLE),
        rules,
    )
    by = b["close_pairs"]["by_class"]
    mr = score["missed_merge_rate"]
    for v in ("same", "different", "cant_tell"):
        assert sum(r[v] for r in by.values()) == mr[v]
    assert sum(b["population_estimate"]["close_pairs_by_class"].values()) == 4921
    s = b["sensitivity_page_rule"]
    assert s["same"] + len(s["items_recounted"]) == mr["same"]
    assert len(b["merged_judged_different_or_cant_tell"]) == 4


# --- revision 2: the stated tests, the frame of the share, the class (b) caveat --------------


def test_the_stated_function_words_are_the_codes():
    # the first breakdown's stated list left out "into", which the code drops
    stated = bd.CLASS_TESTS["b"]
    assert "into" in bd.FUNCTION_WORDS
    for w in bd.FUNCTION_WORDS:
        assert f" {w}," in stated or f" {w})" in stated or f"({w}," in stated


def test_the_stated_tests_say_where_function_words_are_dropped_and_what_an_acronym_needs(rules):
    b = bd.CLASS_TESTS["b"]
    assert "for this equality test only" in b
    assert "function words kept" in b and "function words kept" in bd.CLASS_TESTS["c"]
    assert "exactly that many" in b and "at least one" in b
    # the pairs a looser reading of the first statement classed otherwise
    cls, _ = classify(
        "CAPHRI Care and Public Health Research Institute",
        "Care and Public Health Research Institute",
        rules,
    )
    assert cls == "c"  # the acronym needs an extra word on the other side
    assert classify("Study of Health in Pomerania", "SHIP", rules)[0] == "d"  # 3 words, not 4
    assert classify("Internal Medicine C", "Internal Medicine E", rules)[0] == "d"


def test_the_share_of_units_in_close_pairs_leaves_out_the_drawn_units():
    # the first breakdown divided by a frame that still held the 100 merged-drawn units
    t = pd.DataFrame(
        {
            "std_unit_id": ["s1", "s2", "s3", "s4", "s5"],
            "institution_itself": [False, False, False, True, False],
            "n_publications": [2, 1, 3, 4, 0],
        }
    )
    f = bd.close_pair_frame(t, frozenset({"s2"}))
    assert f["std_unit_id"].tolist() == ["s1", "s3"]


def test_the_spelling_class_examples_must_be_class_b_pairs():
    names = {"a": "Department of Pediatric Hematology", "b": "Department of Pediatric Rheumatology"}
    cand = pd.DataFrame({"std_unit_a": ["a"], "std_unit_b": ["b"], "cls": ["b"]})
    with pytest.raises(bd.BreakdownError):  # the second example is missing
        bd.spelling_examples_in_class_b(cand, names)
    names |= {"c": "Serivicio de Neurologia", "d": "Serivicio de Nefrologia"}
    cand = pd.DataFrame({"std_unit_a": ["a", "d"], "std_unit_b": ["b", "c"], "cls": ["b", "b"]})
    assert bd.spelling_examples_in_class_b(cand, names) == bd.SPELLING_CLASS_EXAMPLES
    with pytest.raises(bd.BreakdownError):  # an example outside class (b)
        bd.spelling_examples_in_class_b(cand.assign(cls=["b", "d"]), names)


def test_class_a_note_names_site_pairs_outside_class_a():
    pairs = [
        {"item": 25, "class": "c", "different_named_sites": True},
        {"item": 34, "class": "a", "different_named_sites": True},
        {"item": 150, "class": "c", "different_named_sites": False},
        {"item": 3, "class": "c", "different_named_sites": False},
    ]
    note = bd.class_a_note(pairs)
    assert "identical keys, not every pair at two sites" in note
    assert "item 25" in note and "item 150" in note
    assert "item 34" not in note and "item 3 " not in note


def test_revision_2_must_reproduce_the_first_breakdowns_numbers():
    pair = {"item": 3, "class": "c", "verdict": "different"}
    sens = dict(same=1, different=1, cant_tell=0, judged=2, share_same=0.5, wilson95=[0.1, 0.9])
    pop = {k: 1 for k in bd.UNCHANGED_POPULATION_KEYS} | {
        "class_weighted_estimate": {"point": 5},
        "standardized_units_in_frame": 10,
    }
    b = {
        "official_score_rederived": {"x": 1},
        "close_pairs": {"pairs": [pair], "by_class": {"c": {"pairs": 1}}},
        "sensitivity_page_rule": sens,
        "merged_judged_different_or_cant_tell": [{"item": 11}],
        "population_estimate": pop,
    }
    first = json.loads(json.dumps(b))
    first["population_estimate"]["standardized_units_in_frame"] = 11  # the corrected denominator
    bd.check_against_first(b, first)
    moved = json.loads(json.dumps(first))
    moved["close_pairs"]["pairs"][0]["class"] = "d"
    with pytest.raises(bd.BreakdownError):
        bd.check_against_first(b, moved)
    est = json.loads(json.dumps(first))
    est["population_estimate"]["class_weighted_estimate"]["point"] = 6
    with pytest.raises(bd.BreakdownError):
        bd.check_against_first(b, est)


def test_revision_2_never_writes_into_the_first_breakdowns_place():
    assert bd.OUT_DIR != bd.CHECK and bd.OUT_DIR.parent == bd.CHECK
    assert bd.FIRST_BREAKDOWN == bd.CHECK / bd.OUT_JSON


@pytest.mark.skipif(not bd.SCORE.exists(), reason="the scored check is local data")
def test_revision_2_on_the_scored_check(rules):
    b = bd.breakdown(
        chk,
        pd.read_csv(
            bd.ANSWERS, dtype={"verdict": str, "note": str, "at": str}, keep_default_na=False
        ),
        json.loads(bd.KEY.read_text()),
        json.loads(bd.ITEMS.read_text()),
        json.loads(bd.DRAW.read_text()),
        json.loads(bd.SCORE.read_text()),
        json.loads(bd.IMPORT.read_text()),
        pd.read_parquet(bd.UNITS),
        pd.read_parquet(bd.TABLE),
        rules,
    )
    pop = b["population_estimate"]
    assert (
        pop["standardized_units_in_frame"] == pop["standardized_units_named_before_exclusion"] - 100
    )
    note = b["close_pairs"]["class_a_note"]
    assert "item 25" in note and "item 150" in note
    if bd.FIRST_BREAKDOWN.exists():
        bd.check_against_first(b, json.loads(bd.FIRST_BREAKDOWN.read_text()))
    reading = [r for r in b["s2_faults"]["by_reading"] if "joined by 'and'" in r["fault"]]
    assert reading and set(reading[0]["items"]) == {27, 61, 65, 90, 137, 169, 63, 64}
