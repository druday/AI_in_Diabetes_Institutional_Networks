"""L9 funder rule (ai_diabetology.funding_v2) and its write-once script (l9_funders.py).

Each rule is tested from the fault that motivated it (CLAUDE.md): the submitted rule matched
agency abbreviations as fragments of longer words ("nci" in Council, "va" in Innovación, "nsf"
in NSFC, "nih" in NIHR), and the raw GR field splits long grant lines into separate items.
"""

import importlib.util
import json
import os
from pathlib import Path

import pandas as pd
import pytest
import yaml
from conftest import names_the_first_author

from ai_diabetology import funding as submitted
from ai_diabetology import funding_v2 as fv

ROOT = Path(__file__).resolve().parents[1]


def load_script():
    path = ROOT / "scripts/revision/l9_funders.py"
    spec = importlib.util.spec_from_file_location("l9_funders", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def entry(text: str) -> fv.EntryResult:
    return fv.classify_entry(text)


def category(*lines: str) -> str:
    return fv.classify_publication(fv.grant_entries(list(lines))).category


# --- the faults of the submitted rule --------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "G0901017/MRC_/Medical Research Council/United Kingdom",
        "MR/P027881/1/MRC_/Medical Research Council/United Kingdom",
        "Medical Research Council/",
        "5/3/8/2020-ITR/Indian Council of Medical Research/",
        "243046/ERC_/European Research Council/International",
    ],
)
def test_council_is_not_nci(line):
    e = entry(line)
    assert not e.us_federal
    assert "NCI" not in e.federal_matches
    assert category(line) == fv.CATEGORY_OTHER


def test_the_submitted_rule_still_reads_council_as_nci():
    # The record of the fault: the submitted module is kept unchanged.
    old = submitted.extract_grant_entries({"GR": ["Medical Research Council/"]})
    assert submitted.classify_funding(old)[0] == submitted.FUNDING_US_FEDERAL


@pytest.mark.parametrize(
    "line",
    [
        "81400550/National Natural Science Foundation of China/",
        "NSFC 81703220/National Natural Science Foundation of China/",
        "NSFC-81473051/the National Natural Science Foundation/",
        "Foundation of China-Yunnan Joint Fund (NSFC-Yunnan Joint Fund)/",
        "82171992/National Science Foundation of China/",
        "82071342/National Natural Science Foundation of China (National Science Foundation of "
        "China)/",
        "163390/SNSF_/Swiss National Science Foundation/Switzerland",
        "12345/Swiss National Science Foundation/",
        "2015077/United States-Israel Binational Science Foundation/",
        "999/National Science Foundation (NSFC)/",
        "111/Natural Science Foundation of Guangdong Province (NSF)/",
    ],
)
def test_nsfc_and_other_science_foundations_are_not_nsf(line):
    e = entry(line)
    assert not e.us_federal, (line, e.federal_matches, e.rejected_matches)


@pytest.mark.parametrize(
    "line",
    [
        "2037383/National Science Foundation (NSF)/",
        "CNS-1645681/National Science Foundation/International",
        "IIS 1602198/NSF/",
        "CHE-2246379/NSF (NSF)/",
        "1720625/NSF | Directorate for Engineering (ENG/OAD)/",
        "DMR2005199/U.S. National Science Foundation/",
    ],
)
def test_us_nsf_is_us_federal_also_with_international_as_country(line):
    e = entry(line)
    assert e.us_federal and e.federal_primary == "NSF", (line, e.rejected_matches)


@pytest.mark.parametrize(
    "line",
    [
        "2019-5007/NIHR School for Primary Care Research/",
        "NIHR129921/DH_/Department of Health/United Kingdom",
        "NIHR-BRC-1215-20008/DH_/Department of Health/United Kingdom",
        "National Institute for Health and Care Research/",
        "NIHR203316/National Institute for Health Research/",
    ],
)
def test_nihr_is_not_nih(line):
    e = entry(line)
    assert not e.us_federal and "NIH" not in e.federal_matches


@pytest.mark.parametrize(
    "line",
    [
        "APP1173952/National Health and Medical Research Council/",
        "GNT1234/NHMRC/",
        "FDN 148446/CIHR/Canada",
        "134531/Canadian Institutes of Health Research/Canada",
        "Canadian Institutes of Health Research/International",
        "U1111/INSERM/",
        "1/National Institute of Health and Medical Research/",
    ],
)
def test_nhmrc_cihr_and_inserm_are_not_nih(line):
    assert not entry(line).us_federal


def test_innovacion_is_not_va():
    for line in ["Innovacion/", "Ministerio de Ciencia, Innovacion y Universidades/",
                 "PID2019/Agencia Estatal de Investigación, Innovación/"]:
        assert not entry(line).us_federal


@pytest.mark.parametrize(
    "line,agency",
    [
        ("R01 DE000001/DE/NIDCR NIH HHS/United States", "NIDCR"),
        ("U24 OD023163/OD/NIH HHS/United States", "OD"),
        ("2017-ABC/NH/NIH HHS/United States", "NIH"),
        ("R00 HS022408/HS/AHRQ HHS/United States", "AHRQ"),
        ("I01 BX001234/BX/BLRD VA/United States", "VA"),
        ("U01 DK048413/DK/NIDDK NIH HHS/United States", "NIDDK"),
        ("290-97-0018/PHS HHS/United States", "PHS"),
    ],
)
def test_nih_hhs_with_country_united_states_is_us_federal(line, agency):
    e = entry(line)
    assert e.us_federal and e.country_class == fv.COUNTRY_US and e.federal_primary == agency
    assert category(line) == fv.CATEGORY_US_FEDERAL


@pytest.mark.parametrize(
    "line",
    [
        "HHMI/Howard Hughes Medical Institute/United States",
        "2-SRA-2018-479-S-B/JDRF/Juvenile Diabetes Research Foundation/United States",
        "16FTF30130005/AHA/American Heart Association-American Stroke Association/United States",
        "CDRN-1306-04869/PCORI/Patient-Centered Outcomes Research Institute/United States",
        "2016101/DDCF/Doris Duke Charitable Foundation/United States",
    ],
)
def test_us_country_with_a_foundation_is_not_federal(line):
    e = entry(line)
    assert e.country_class == fv.COUNTRY_US and not e.us_federal
    pf = fv.classify_publication(fv.grant_entries([line]))
    assert pf.category == fv.CATEGORY_OTHER and pf.has_us_nonfederal


def test_pcori_fnih_and_cdc_foundation_are_not_federal():
    for line in [
        "AD-2017C3-9185/Patient-Centered Outcomes Research Institute (US)/International",
        "UL1TR002366/Foundation for the National Institutes of Health/",
        "NU58DP006620/Centers for Disease Control and Prevention Foundation/",
    ]:
        e = entry(line)
        assert not e.us_federal and e.us_nonfederal, line
    assert any(r["key"] == "PCORI" and not r["federal"] for r in fv.agency_table())


# --- identity checks -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "2024-NI-013-01/Korea National Institute of Health/",
        "2022-ER1102-02/This research was funded by the National Institute of Health of South "
        "Korea/",
        "K20-1602-011/China CDC/",
        "99/National Cancer Institute of Canada/",
        "1/National Institutes of Health, Islamabad, Pakistan/",
        "5/Thai Food and Drug Administration/",
        "6/Food and Drug Administration (TFDA)/",
        "7/Veterans Affairs Canada/",
        "8/Anhui Provincial Department of Education/",
        "9/National Information Society Agency (NIA)/",
        "10/Department of Agriculture, Food and the Marine/",
        # review of 27 Nov 2026: constructed homonyms the first version accepted
        "11/National Science Foundation (NSF) of Sri Lanka/",
        "12/Africa CDC/",
        "13/National Institute of Health, Islamabad/",
        "14/National Cancer Institute, Milan/",
        "15/Cairo University National Cancer Institute/",
        "16/Victorian Department of Health and Human Services/",
        "17/Department of Health and Human Services, Tasmania/",
        "18/DHHS Victoria/",
        # "Provincial" is the only foreign marker here (Gansu is not in the region list)
        "19/Gansu Provincial Food and Drug Administration/",
    ],
)
def test_foreign_homonyms_of_us_agencies_are_rejected(line):
    e = entry(line)
    assert not e.us_federal, (line, e.federal_matches)
    assert e.rejected_matches, line


@pytest.mark.parametrize(
    "line,reason",
    [
        ("1/North Carolina Department of Health and Human Services/", "HHS"),
        ("1/Michigan Department of Health and Human Services/", "HHS"),
        # "Veterans Affairs" inside the rejected department name is rejected with it
        ("1/California Department of Veterans Affairs/", "VA"),
        ("1/Washington State Department of Agriculture/United States", "USDA"),
        # a weak name with a US state anywhere before it in its phrase (not right before it)
        ("1/Washington State University Department of Agriculture/United States", "USDA"),
    ],
)
def test_us_state_and_local_departments_are_not_federal(line, reason):
    e = entry(line)
    assert not e.us_federal, (line, e.federal_matches)
    assert f"{reason}:us_state_or_local_qualifier" in e.rejected_matches


@pytest.mark.parametrize(
    "line,agency",
    [
        ("1/United States Department of Health and Human Services/", "HHS"),
        ("1/Iowa City Veterans Affairs Medical Center/", "VA"),
        # US place names holding a foreign word are not foreign markers
        ("P20GM103451/NIH New Mexico INBRE/", "NIH"),
        ("1/Department of Veterans Affairs, Jamaica Plain/", "VA"),
        ("1/Geisel School of Medicine NIH grant Lebanon NH/", "NIH"),
        ("1/VA New England Healthcare System/", "VA"),
        ("N00014-1/Naval Surface Warfare Center Panama City, U.S. Navy/", "Navy"),
        # "VA" after an organizational word and a comma is Veterans Affairs, not an address
        ("I01 BX004121/Biomedical Laboratory Research and Development, VA/", "VA"),
        ("1/Office of Research and Development, VA/", "VA"),
        # a place and a comma, but "VA" is followed by more of a name: the Richmond VA
        ("1/Richmond, VA Medical Center/", "VA"),
    ],
)
def test_us_agencies_next_to_us_places_stay_federal(line, agency):
    e = entry(line)
    assert e.us_federal and agency in e.federal_matches, (line, e.rejected_matches)


@pytest.mark.parametrize(
    "line",
    [
        "1/Virginia Commonwealth University, Richmond, VA/",
        "1/Salem, VA, USA/",
        "1/McGuire Hospital, Richmond, VA 23249/",
        # no comma before "VA": the ZIP code alone makes it an address
        "1/Medical College of Virginia, Box 980050 Richmond VA 23298/",
    ],
)
def test_postal_virginia_is_not_veterans_affairs(line):
    e = entry(line)
    assert not e.us_federal and "VA:postal_address" in e.rejected_matches


@pytest.mark.parametrize(
    "line",
    [
        # data: PMID 31025411 and 35608290; they move from non-US to US federal
        "R01 AI074345-07/National Institute of Health/International",
        "National Institute of Health/",
        "R01GM139891/National Institute of Health/",
    ],
)
def test_singular_national_institute_of_health_is_nih(line):
    e = entry(line)
    assert e.us_federal and e.federal_primary == "NIH", (line, e.rejected_matches)
    assert category(line) == fv.CATEGORY_US_FEDERAL


def test_acronyms_match_only_in_capitals():
    # "Doe" with the grant country United States would corroborate the weak DOE acronym
    e = entry("1/Doe Family Foundation/United States")
    assert not e.us_federal and not e.federal_matches and not e.rejected_matches
    for line in ["1/the nih fund of the college/", "1/Nsf grant office/", "1/Cdc unit/"]:
        e = entry(line)
        assert not e.federal_matches and not e.rejected_matches, line


def test_korea_nih_numbers_filed_under_nih_hhs_are_not_us():
    # PubMed filed Korea National Institute of Health grants under "NIH HHS/United States".
    e = entry("2020-ER7201-01/NH/NIH HHS/United States")
    assert not e.us_federal
    assert any("foreign_grant_number" in r for r in e.rejected_matches)


def test_postal_va_is_not_veterans_affairs_but_va_merit_review_is():
    assert not entry("1/Virginia Commonwealth University, Richmond, VA/").us_federal
    assert entry("IBX004121A/VA Merit Review/").us_federal


def test_weak_names_need_us_corroboration():
    assert not entry("1/Department of Energy/").us_federal
    assert entry("2/U.S. Department of Energy/").us_federal
    assert not entry("FIC-R 'Capital Humano'/Gobierno Regional del Bio-Bio/").us_federal
    assert entry("D43 TW009883/TW/FIC NIH HHS/United States").us_federal
    assert entry("R21HL106054/NIA/NIH, and NIH/International").us_federal


def test_acronym_in_parentheses_follows_its_name():
    e = entry("R01DK1/National Institutes of Health (NIH/NIDDK)/")
    assert e.us_federal and {"NIH", "NIDDK"} <= set(e.federal_matches)
    assert entry("UL1TR002345/National Center for Advancing Translational Sciences (NCATS)/"
                 ).us_federal


def test_html_entities_and_crossref_hierarchies():
    e = entry("R01DK1/U.S. Department of Health &amp; Human Services | NIH | National Institute "
              "of Diabetes and Digestive and Kidney Diseases (NIDDK)/")
    assert e.us_federal and e.federal_primary == "NIDDK"
    assert "&amp;" not in e.text


def test_foreign_grant_country_is_never_federal():
    e = entry("123/National Institutes of Health/United Kingdom")
    assert not e.us_federal and "NIH:foreign_grant_country" in e.rejected_matches


def test_dod_branches_and_named_institutes():
    for line, key in [
        ("N/A/United States Department of Defense/", "DoD"),
        ("FA9550-20-1-0206/United States Air Force Office of Scientific Research/", "Air Force"),
        ("N00014-19-1-2571/Office of Naval Research/International", "Navy"),
        ("HR0011/Defense Advanced Research Projects Agency/", "DARPA"),
        ("K01-AG084971/National Institutes on Aging/", "NIA"),
        ("R01HL1/National Heart, Lung and Blood Institute/", "NHLBI"),
    ]:
        e = entry(line)
        assert e.us_federal and e.federal_primary == key, (line, e.federal_matches)


# --- reading the GR field --------------------------------------------------------------------


def test_wrapped_lines_are_joined_back():
    lines = [
        "BB/H003916/1/BB_/Biotechnology and Biological Sciences Research Council/United",
        "Kingdom",
        "WT0805090MA/WT_/Wellcome Trust/United Kingdom",
    ]
    joined = fv.rejoin_lines(lines)
    assert [j.text for j in joined] == [
        "BB/H003916/1/BB_/Biotechnology and Biological Sciences Research Council/United Kingdom",
        "WT0805090MA/WT_/Wellcome Trust/United Kingdom",
    ]
    e = fv.classify_entry(joined[0].text)
    assert e.country == "United Kingdom" and e.country_class == fv.COUNTRY_FOREIGN
    us = fv.rejoin_lines(
        ["R01DK128208, R01DK133539, U01DK12998, and U54DK137307/DK/NIDDK NIH HHS/United",
         "States"]
    )
    assert len(us) == 1 and fv.classify_entry(us[0].text).country == "United States"


def test_short_complete_lines_are_not_joined():
    lines = ["Hebei Medical University/", "Region Stockholm/", "CIHR/Canada"]
    assert [j.text for j in fv.rejoin_lines(lines)] == lines
    # an incomplete short line is not wrapped either: it stays its own entry
    assert len(fv.rejoin_lines(["R01 DK27085/DK/NIDDK NIH HHS/United States", "etc."])) == 2


def test_a_long_complete_line_is_not_joined_to_the_next_entry():
    # data: a 78-character complete line; with the next line's first word it passes the wrap
    # width, but it ends with a grant country, so the next line is a new entry
    lines = [
        "grants R01MD017579-01A1, K99MD012811, and R00MD012811/NH/NIH HHS/United States",
        "R00 MD012811/MD/NIMHD NIH HHS/United States",
    ]
    assert len(lines[0]) + 1 + len("R00") > 76
    assert [j.text for j in fv.rejoin_lines(lines)] == lines
    lines = [
        "BB/H003916/1/BB_/Biotechnology and Biological Sciences Research Council of the UK/",
        "WT0805090MA/WT_/Wellcome Trust/United Kingdom",
    ]
    assert [j.text for j in fv.rejoin_lines(lines)] == lines


def test_wrap_threshold_is_76_characters():
    # an incomplete line joins the next only when the two would pass 81 - 5 = 76 characters
    prev = "9/" + "A" * 68  # 70 characters, incomplete (no grant country after the last "/")
    assert len(prev) == 70 and not fv._complete(prev)
    at = fv.rejoin_lines([prev, "B" * 4 + "/"])  # first word 5 characters: 70 + 1 + 5 = 76
    assert [j.n_lines for j in at] == [1, 1]
    over = fv.rejoin_lines([prev, "B" * 5 + "/"])  # 77: wrapped, joined
    assert [j.n_lines for j in over] == [2] and over[0].text == prev + " " + "B" * 5 + "/"
    assert (fv.WRAP_WIDTH, fv.WRAP_SLACK) == (81, 5)


def test_entries_are_read_from_the_right():
    p = fv.parse_entry("FS/ICRF/24/26101/BHF_/British Heart Foundation/United Kingdom")
    assert (p.grant_id, p.acronym, p.agency, p.country) == (
        "FS/ICRF/24/26101", "BHF_", "British Heart Foundation", "United Kingdom")
    p = fv.parse_entry("N/A/United States Department of Defense/")
    assert (p.grant_id, p.agency, p.country) == ("N/A", "United States Department of Defense", "")
    p = fv.parse_entry("WT_/Wellcome Trust/United Kingdom")
    assert (p.grant_id, p.acronym) == ("", "WT_")


def test_placeholders_and_no_funding_statements_are_not_grants():
    pf = fv.classify_publication(
        fv.grant_entries(["The authors received no specific funding for this work./"])
    )
    assert pf.category == fv.CATEGORY_NONE and pf.n_grants == 0
    e = entry("etc.")
    assert e.is_placeholder and not e.counted
    assert category("R01 DK1/DK/NIDDK NIH HHS/United States", "etc.") == fv.CATEGORY_US_FEDERAL


def test_duplicates_count_once():
    line = "81873649/National Natural Science Foundation of China/"
    es = fv.grant_entries([line, line])
    assert len(es) == 1 and es[0].n_copies == 2
    assert fv.classify_publication(es).n_grants == 1


# --- publication categories ------------------------------------------------------------------


def test_publication_categories_and_mixed_rule():
    fed = "R01 DK1/DK/NIDDK NIH HHS/United States"
    other = "81400550/National Natural Science Foundation of China/"
    only = fv.classify_publication(fv.grant_entries([fed]))
    assert (only.category, only.category_detail, only.mixed) == (
        fv.CATEGORY_US_FEDERAL, fv.DETAIL_US_ONLY, False)
    both = fv.classify_publication(fv.grant_entries([fed, other]))
    assert (both.category, both.category_detail, both.mixed) == (
        fv.CATEGORY_US_FEDERAL, fv.DETAIL_US_AND_OTHER, True)
    assert both.us_federal_agencies == ("NIDDK",)
    assert both.grant_countries == ("United States",)
    assert fv.classify_publication(fv.grant_entries([other])).category == fv.CATEGORY_OTHER
    assert fv.classify_publication([]).category == fv.CATEGORY_NONE


def test_category_labels_are_the_plans():
    assert fv.CATEGORIES == (
        "US federal", "non-US or international", "no grant recorded in PubMed")


def test_nih_number_without_agency_is_flagged_not_counted():
    pf = fv.classify_publication(fv.grant_entries(["P30AI050409/Emory Center for AIDS Research/"]))
    assert pf.category == fv.CATEGORY_OTHER and pf.nih_number_only
    # a federal publication is never nih_number_only
    pf = fv.classify_publication(fv.grant_entries(
        ["R01 DK1/DK/NIDDK NIH HHS/United States", "P30AI050409/Emory Center for AIDS Research/"]))
    assert pf.category == fv.CATEGORY_US_FEDERAL and not pf.nih_number_only


@pytest.mark.parametrize(
    "fed,copy",
    [
        # data: PMIDs 40643595, 39572647, 35579783 were "US federal and other grants" only
        # because the publisher's copy of the NIH award named a division, center or FNIH
        ("R01 DK132346/DK/NIDDK NIH HHS/United States",
         "5R01DK132346/Division of Diabetes, Endocrinology, and Metabolic Diseases/"),
        ("P30 AI050409/AI/NIAID NIH HHS/United States",
         "P30AI050409/Emory Center for AIDS Research/"),
        ("R01 HL151508/HL/NHLBI NIH HHS/United States",
         "HL151508/Foundation for the National Institutes of Health/"),
    ],
)
def test_a_publishers_copy_of_an_nih_award_is_not_another_grant(fed, copy):
    pf = fv.classify_publication(fv.grant_entries([fed, copy]))
    assert pf.category == fv.CATEGORY_US_FEDERAL
    assert (pf.category_detail, pf.mixed, pf.mixed_entries) == (fv.DETAIL_US_ONLY, False, True)
    assert (pf.n_grants, pf.n_grant_entries) == (1, 2)
    assert pf.award_of == (0, 0)
    assert not pf.has_us_nonfederal  # the FNIH-named copy is the NHLBI award


def test_award_keys_and_what_is_not_merged():
    assert fv.award_keys("R01 DK48413-05/DK/NIDDK NIH HHS/United States") == ("DK048413",)
    assert fv.award_keys("DK048413/x/") == ("DK048413",)
    assert fv.award_keys("UL1TR002366 and K01-AG084971/x/") == ("AG084971", "TR002366")
    assert fv.award_keys("CNS-1645681/National Science Foundation/International") == ()
    # another serial number is another award
    pf = fv.classify_publication(fv.grant_entries(
        ["R01 DK132346/DK/NIDDK NIH HHS/United States", "5R01DK132347/Division of Diabetes/"]))
    assert pf.mixed and pf.n_grants == 2
    # non-NIH numbers are not compared
    pf = fv.classify_publication(fv.grant_entries(
        ["CNS-1645681/National Science Foundation/", "CNS-1645681/Some University/"]))
    assert pf.mixed and pf.n_grants == 2
    # entries that are not counted get no award
    pf = fv.classify_publication(fv.grant_entries(["R01 DK1/DK/NIDDK NIH HHS/United States",
                                                   "etc."]))
    assert pf.award_of == (0, -1) and pf.n_grants == 1


def test_us_nonfederal_flag():
    # an unlisted US funder with the grant country United States is flagged
    pf = fv.classify_publication(fv.grant_entries(["1/Some Family Foundation/United States"]))
    assert pf.category == fv.CATEGORY_OTHER and pf.has_us_nonfederal
    # with no grant country it is not identified (documented limit)
    pf = fv.classify_publication(fv.grant_entries(["1/Some Family Foundation/"]))
    assert pf.category == fv.CATEGORY_OTHER and not pf.has_us_nonfederal
    # a foreign grant country is not US non-federal
    pf = fv.classify_publication(fv.grant_entries(["WT1/WT_/Wellcome Trust/United Kingdom"]))
    assert not pf.has_us_nonfederal


def test_rule_fingerprint_follows_the_lists(monkeypatch):
    base = fv.rule_fingerprint()
    for name in ("US_FEDERAL_AGENCIES", "US_NONFEDERAL_FUNDERS", "FOREIGN_CITIES",
                 "FOREIGN_REGIONS", "US_PLACE_EXCEPTIONS", "POSTAL_ORGANIZATIONAL_WORDS"):
        with monkeypatch.context() as m:
            m.setattr(fv, name, getattr(fv, name)[:-1])
            assert fv.rule_fingerprint() != base, name
    assert fv.rule_fingerprint() == base


def test_rule_fingerprint_is_stable_and_agency_keys_unique():
    assert fv.rule_fingerprint() == fv.rule_fingerprint()
    keys = [a.key for a in fv.US_FEDERAL_AGENCIES]
    assert len(keys) == len(set(keys))
    needed = {"NIH", "NIDDK", "NHLBI", "NCI", "NIA", "NIBIB", "NLM", "NIMH", "NINDS", "NIAID",
              "NICHD", "NIGMS", "NCATS", "NIMHD", "NINR", "NIEHS", "NIDA", "NIAAA", "NEI",
              "NIDCR", "NIAMS", "NHGRI", "NIDCD", "FIC", "NCCIH", "OD", "NSF", "AHRQ", "CDC",
              "FDA", "VA", "DoD", "Army", "Navy", "Air Force", "DARPA", "CMS", "HRSA", "DOE",
              "NASA", "USDA"}
    assert needed <= set(keys)


# --- the script ------------------------------------------------------------------------------


def test_draw_is_reproducible_and_independent_of_order():
    l9 = load_script()
    pool = list(range(1000, 1300))
    a = l9.draw(pool, 20, 20261231)
    assert a == l9.draw(list(reversed(pool)), 20, 20261231)
    assert len(set(a)) == 20
    with pytest.raises(SystemExit, match="Cannot draw 3"):
        l9.draw([1, 2], 3, 1)


def test_draw_golden_values():
    # pandas Series(sorted pool).sample(n, random_state=seed): these exact PMIDs, in this order
    l9 = load_script()
    pool = list(range(1000, 1300))
    assert l9.draw(pool, 8, 20261231) == [1074, 1116, 1121, 1191, 1095, 1052, 1050, 1062]
    assert l9.draw(pool, 8, 20261232) == [1135, 1161, 1279, 1244, 1010, 1053, 1054, 1064]
    ids = l9.draw(pool, 20, 20261231)
    assert l9.draw(ids, 5, 20261232) == [1176, 1052, 1254, 1253, 1191]


def _synthetic_pool():
    """80 publications: 60 grant-bearing in the publication series, 10 grant-bearing outside
    it, 10 with no grant."""
    rows, ents, records = [], [], {}
    for pmid in range(5001, 5081):
        in_ps = pmid <= 5070
        gr = [] if pmid > 5060 and in_ps else ["R01 DK1/DK/NIDDK NIH HHS/United States"]
        es = fv.grant_entries(gr)
        pf = fv.classify_publication(es)
        rows.append({"pmid": pmid, "year": 2024, "in_publication_series": in_ps,
                     "in_network_series": in_ps, "category": pf.category,
                     "category_detail": pf.category_detail, "n_grants": pf.n_grants,
                     "us_federal_agencies": list(pf.us_federal_agencies),
                     "grant_countries": list(pf.grant_countries)})
        for i, (e, a) in enumerate(zip(es, pf.award_of, strict=True), start=1):
            ents.append({"pmid": pmid, "entry": i, "award": a, **e.as_row()})
        records[str(pmid)] = {"PMID": str(pmid), "TI": "T", "TA": "J", "GR": gr}
    # in_publication_series False for 5071-5080, which carry a grant
    pub = pd.DataFrame(rows)
    pub.loc[pub["pmid"] > 5070, "in_publication_series"] = False
    pub.loc[(pub["pmid"] > 5060) & (pub["pmid"] <= 5070), ["n_grants", "category"]] = [
        0, fv.CATEGORY_NONE]
    return pub, pd.DataFrame(ents), records


def test_check_sample_frame_draw_and_human_subset_are_pinned():
    l9 = load_script()
    pub, ent, records = _synthetic_pool()
    block = {"n": 20, "seed": 20261231, "human_n": 5, "human_seed": 20261232}
    items, record = l9.check_items(pub, ent, records, block)
    frame = sorted(range(5001, 5061))  # grant-bearing, publication series only
    want_ids = [int(x) for x in pd.Series(frame).sample(n=20, random_state=20261231)]
    want_human = {int(x) for x in pd.Series(sorted(want_ids)).sample(n=5, random_state=20261232)}
    assert [it["pmid"] for it in items] == want_ids
    assert [it["item"] for it in items] == list(range(1, 21))
    assert {it["pmid"] for it in items if it["in_human_check"]} == want_human
    assert want_human <= set(want_ids)
    assert record["frame_size"] == 60
    assert all(5001 <= it["pmid"] <= 5060 for it in items)


def test_settings_must_be_decided_valid_yaml_with_integer_block(tmp_path):
    l9 = load_script()
    good = {"status": "decided", "checks": {"reader_model": "m", "funders": {
        "n": 4, "seed": 1, "human_n": 2, "human_seed": 2}}}
    p = tmp_path / "s.yaml"
    p.write_text(yaml.safe_dump(good))
    assert l9.load_settings(p)["funders"]["n"] == 4
    p.write_text(yaml.safe_dump({**good, "status": "proposed"}))
    with pytest.raises(SystemExit, match="not decided"):
        l9.load_settings(p)
    p.write_text("status: decided\nscope: a (specified: b)\n")  # invalid YAML
    with pytest.raises(SystemExit, match="not valid YAML"):
        l9.load_settings(p)
    for human_n in (0, 5):
        bad = {"status": "decided", "checks": {"funders": {
            "n": 4, "seed": 1, "human_n": human_n, "human_seed": 2}}}
        p.write_text(yaml.safe_dump(bad))
        with pytest.raises(SystemExit, match="human_n must be between 1 and n"):
            l9.load_settings(p)
    p.write_text(yaml.safe_dump({"status": "decided", "checks": {"funders": {"n": 4}}}))
    with pytest.raises(SystemExit, match="needs integer"):
        l9.load_settings(p)


def test_settings_hash_follows_the_values():
    l9 = load_script()
    a = {"n": 4, "seed": 3, "human_n": 2, "human_seed": 4}
    h = l9.settings_sha(a)
    assert len(h) == 64 and h == l9.settings_sha(dict(reversed(list(a.items()))))
    assert l9.settings_sha({**a, "seed": 5}) != h


def test_write_once_refuses_existing_outputs_and_partials(tmp_path):
    l9 = load_script()
    dests, manifest = l9.destinations(tmp_path)
    l9.refuse_existing([*dests.values(), manifest])
    target = dests["report"]
    target.parent.mkdir(parents=True)
    l9.partial(target).write_text("x")
    with pytest.raises(SystemExit, match="Already written"):
        l9.refuse_existing([target])
    l9.partial(target).unlink()
    target.write_text("x")
    with pytest.raises(SystemExit, match="Already written"):
        l9.refuse_existing([target])


def test_publish_never_overwrites_a_target_that_appeared(tmp_path):
    l9 = load_script()
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    for f in (a, b):
        l9.partial(f).write_text("new")
    b.write_text("written by another run")
    with pytest.raises(SystemExit, match="appeared while this run was writing"):
        l9.publish([a, b])
    assert a.read_text() == "new" and not l9.partial(a).exists()
    assert b.read_text() == "written by another run"


def test_read_records_keeps_the_first_copy(tmp_path):
    l9 = load_script()
    f1, f2 = tmp_path / "1.jsonl", tmp_path / "2.jsonl"
    f1.write_text(json.dumps({"PMID": "7", "GR": ["first/"]}) + "\n")
    f2.write_text(json.dumps({"PMID": "7", "GR": ["later/"]}) + "\n"
                  + json.dumps({"PMID": "8", "GR": []}) + "\n")
    records, counts = l9.read_records([f1, f2])
    assert records["7"]["GR"] == ["first/"]
    assert counts["later_copies"] == 1 and counts["later_copies_gr_differs"] == 1
    assert counts["unique_pmids"] == 2


def test_label_stops_on_cohort_pmids_without_a_record():
    l9 = load_script()
    cohort = pd.DataFrame({"pmid": [1, 2], "year": [2020, 2021],
                           "in_publication_series": [True, True],
                           "in_network_series": [True, True]})
    with pytest.raises(SystemExit, match="1 cohort PMIDs have no raw record"):
        l9.label({"1": {"PMID": "1", "GR": []}}, cohort)


def test_dry_run_guards(tmp_path, monkeypatch):
    # the settings and inputs are valid here, so each exit is the guard's own
    l9 = load_script()
    proj = tmp_path / "proj"
    (proj / "in").mkdir(parents=True)
    _fake_inputs(proj / "in", monkeypatch, l9)
    monkeypatch.setattr(l9, "ROOT", proj)
    with pytest.raises(SystemExit, match="--out must be outside the project folder"):
        l9.run(True, proj / "outputs_v2" / "scratch")
    assert not (proj / "outputs_v2").exists()
    with pytest.raises(SystemExit, match="--dry-run needs --out"):
        l9.run(True, None)
    with pytest.raises(SystemExit, match="for --dry-run only"):
        l9.run(False, tmp_path / "elsewhere")
    with pytest.raises(SystemExit, match="for --dry-run only"):
        l9.run(False, None, l9.SETTINGS)
    assert not (proj / "data").exists() and not (proj / "outputs_v2").exists()


def test_comparison_names_the_substring_fault():
    l9 = load_script()
    pub = pd.DataFrame({"pmid": [1, 2], "year": [2025, 2025], "category": [
        fv.CATEGORY_OTHER, fv.CATEGORY_US_FEDERAL], "in_publication_series": [True, True],
        "in_network_series": [True, True]})
    rows = []
    for pmid, line in [(1, "G0901017/MRC_/Medical Research Council/United Kingdom"),
                       (2, "R01 DK1/DK/NIDDK NIH HHS/United States")]:
        for i, e in enumerate(fv.grant_entries([line]), start=1):
            rows.append({"pmid": pmid, "entry": i, **e.as_row()})
    ent = pd.DataFrame(rows)
    may_entries = [
        submitted.extract_grant_entries({"GR": ["G0901017/MRC_/Medical Research Council/United "
                                                "Kingdom"]}),
        submitted.extract_grant_entries({"GR": ["R01 DK1/DK/NIDDK NIH HHS/United States"]}),
    ]
    may = pd.DataFrame({"pmid": ["1", "2"],
                        "funding_category": [submitted.FUNDING_US_FEDERAL] * 2,
                        "grant_entries": [json.dumps(x) for x in may_entries]})
    protocol = yaml.safe_load((ROOT / "config/protocol.yaml").read_text())
    cross, reasons, summary = l9.compare_submitted(pub, ent, may, protocol)
    assert summary["submitted_rule_reproduced"] == 2
    assert summary["changed"] == 1 and summary["submitted_us_federal_now_other"] == 1
    assert "'nci' only inside a longer word" in set(reasons["reason"])


FAKE_SETTINGS = {"n": 4, "seed": 3, "human_n": 2, "human_seed": 4}


def _fake_inputs(tmp_path, monkeypatch, l9):
    """Nine publications: 1, 3, 5 US federal (NIDDK); 2, 4, 6 Medical Research Council; 7, 8
    no grant; 9 US federal but outside both series. Years 2020 (1-4) and 2025 (5-9); 8 is
    outside the network series."""
    raw = tmp_path / "raw.jsonl"
    recs = []
    for i in range(1, 10):
        gr = (["R01 DK1/DK/NIDDK NIH HHS/United States"] if i % 2 else
              ["G0901017/MRC_/Medical Research Council/United Kingdom"])
        recs.append({"PMID": str(i), "TI": f"Title {i}", "TA": "J",
                     "GR": gr if i < 7 or i == 9 else []})
    raw.write_text("".join(json.dumps(r) + "\n" for r in recs))
    cohort = pd.DataFrame({"pmid": range(1, 10), "year": [2020] * 4 + [2025] * 5,
                           "in_publication_series": [True] * 8 + [False],
                           "in_network_series": [True] * 7 + [False, False]})
    cohort_p = tmp_path / "cohort.parquet"
    cohort.to_parquet(cohort_p)
    may = pd.DataFrame({
        "pmid": [str(i) for i in range(1, 10)],
        "funding_category": [submitted.classify_funding(
            submitted.extract_grant_entries(r))[0] for r in recs],
        "grant_entries": [json.dumps(submitted.extract_grant_entries(r)) for r in recs],
    })
    may_p = tmp_path / "may.parquet"
    may.to_parquet(may_p)
    settings = tmp_path / "settings.yaml"
    settings.write_text(yaml.safe_dump({"status": "decided", "checks": {
        "reader_model": "m", "funders": dict(FAKE_SETTINGS)}}))
    monkeypatch.setattr(l9, "RETRIEVALS", [raw])
    monkeypatch.setattr(l9, "COHORT", cohort_p)
    monkeypatch.setattr(l9, "MAY", may_p)
    monkeypatch.setattr(l9, "SETTINGS", settings)
    return raw


def _read_only(path: Path) -> bool:
    return not path.stat().st_mode & 0o222


@pytest.mark.needs_git_head
def test_dry_run_end_to_end_on_fake_inputs(tmp_path, monkeypatch):
    l9 = load_script()
    (tmp_path / "in").mkdir()
    _fake_inputs(tmp_path / "in", monkeypatch, l9)
    out = tmp_path / "out"
    m = l9.run(True, out)
    assert m["complete"] and m["dry_run"]
    pub = pd.read_parquet(out / l9.OUTPUT_NAMES["publication_funding"])
    assert len(pub) == 9
    assert pub.set_index("pmid").loc[2, "category"] == fv.CATEGORY_OTHER  # Council, not NCI
    assert pub.set_index("pmid").loc[1, "category"] == fv.CATEGORY_US_FEDERAL
    assert pub.set_index("pmid").loc[8, "category"] == fv.CATEGORY_NONE
    items = [json.loads(x) for x in (out / l9.OUTPUT_NAMES["check_items"]).read_text().split("\n")
             if x]
    # the frame is 1-6 (grant-bearing, publication series); 9 has a grant but is outside it
    frame = [1, 2, 3, 4, 5, 6]
    want = [int(x) for x in pd.Series(frame).sample(n=4, random_state=3)]
    want_h = {int(x) for x in pd.Series(sorted(want)).sample(n=2, random_state=4)}
    assert [it["pmid"] for it in items] == want
    assert {it["pmid"] for it in items if it["in_human_check"]} == want_h
    assert all(it["category"] != fv.CATEGORY_NONE for it in items)
    assert all(it["grant_lines"] for it in items)
    cov = json.loads((out / l9.OUTPUT_NAMES["coverage"]).read_text())
    assert cov["check_draw"]["frame_size"] == 6
    man = json.loads((out / l9.MANIFEST).read_text())
    for key, path in l9.OUTPUT_NAMES.items():
        f = out / path
        assert f.exists() and not Path(str(f) + ".partial").exists()
        assert man["outputs_sha256"][str(path)] == l9.sha(f), key
        assert _read_only(f), key
    assert _read_only(out / l9.MANIFEST)
    assert man["settings"]["values"] == FAKE_SETTINGS
    assert man["settings"]["sha256"] == l9.settings_sha(FAKE_SETTINGS)
    assert man["rule_fingerprint"] == fv.rule_fingerprint()
    # the summary tables
    counts = pd.read_csv(out / l9.OUTPUT_NAMES["category_counts"])
    c = counts.loc[counts["level"].eq("category")].set_index(["series", "value"])
    assert c.loc[("publication", fv.CATEGORY_US_FEDERAL), "n"] == 3
    assert c.loc[("publication", fv.CATEGORY_OTHER), "n"] == 3
    assert c.loc[("publication", fv.CATEGORY_NONE), "n"] == 2
    assert c.loc[("publication", fv.CATEGORY_NONE), "n_series"] == 8
    assert c.loc[("network", fv.CATEGORY_NONE), "n"] == 1
    assert c.loc[("network", fv.CATEGORY_NONE), "n_series"] == 7
    assert c.loc[("publication", fv.CATEGORY_US_FEDERAL), "share"] == pytest.approx(3 / 8)
    by = pd.read_csv(out / l9.OUTPUT_NAMES["by_year"]).set_index(["series", "year"])
    y20, y25 = by.loc[("publication", 2020)], by.loc[("publication", 2025)]
    assert (y20["n_pubs"], y20["n_with_grant"], y20["n_us_federal"]) == (4, 4, 2)
    assert y20["share_with_grant"] == pytest.approx(1.0)
    assert y20["share_us_federal"] == pytest.approx(0.5)
    assert (y25["n_pubs"], y25["n_with_grant"], y25["n_us_federal"]) == (4, 2, 1)
    assert y25["share_with_grant"] == pytest.approx(0.5)
    assert y25["share_us_federal"] == pytest.approx(0.25)
    assert y25["share_us_federal_of_grant_bearing"] == pytest.approx(0.5)
    assert y25["n_no_grant_recorded"] == 2
    assert by.loc[("network", 2025), "n_pubs"] == 3
    report = (out / l9.OUTPUT_NAMES["report"]).read_text()
    assert not names_the_first_author(report) and "marked for the human check" in report
    assert "dry run" in report
    # a dry run can be repeated into the same folder
    assert l9.run(True, out)["complete"]


def test_dry_run_report_states_tree_status_separately(tmp_path, monkeypatch):
    l9 = load_script()
    (tmp_path / "in").mkdir()
    _fake_inputs(tmp_path / "in", monkeypatch, l9)
    monkeypatch.setattr(l9, "git", _fake_git({"status": ""}))
    out = tmp_path / "out"
    m = l9.run(True, out)
    assert m["dry_run"] and m["tree_clean"]
    report = (out / l9.OUTPUT_NAMES["report"]).read_text()
    assert "dry run; tree clean" in report


@pytest.mark.needs_git_head
def test_dry_run_stops_when_an_input_changes_during_the_build(tmp_path, monkeypatch):
    l9 = load_script()
    (tmp_path / "in").mkdir()
    raw = _fake_inputs(tmp_path / "in", monkeypatch, l9)
    real_build = l9.build

    def build_then_touch(settings):
        result = real_build(settings)
        with raw.open("a") as fh:
            fh.write("\n")
        return result

    monkeypatch.setattr(l9, "build", build_then_touch)
    out = tmp_path / "out"
    with pytest.raises(SystemExit, match="An input changed"):
        l9.run(True, out)
    assert not out.exists() or not any(p.is_file() for p in out.rglob("*"))


# --- the production path (git faked, ROOT a scratch folder) -----------------------------------


def _fake_git(state):
    def git(*args):
        if args[0] == "status":
            return state["status"]
        if args[0] == "rev-parse":
            return "0" * 40
        raise AssertionError(args)

    return git


@pytest.fixture
def production(tmp_path, monkeypatch):
    l9 = load_script()
    proj = tmp_path / "proj"
    (proj / "in").mkdir(parents=True)
    _fake_inputs(proj / "in", monkeypatch, l9)
    monkeypatch.setattr(l9, "ROOT", proj)
    state = {"status": ""}
    monkeypatch.setattr(l9, "git", _fake_git(state))
    linked = []
    real_link = os.link

    def link(src, dst):
        linked.append(Path(dst))
        return real_link(src, dst)

    monkeypatch.setattr(l9.os, "link", link)
    return l9, proj, state, linked


def _written(proj: Path) -> list[Path]:
    return [p for d in ("data", "outputs_v2") for p in (proj / d).rglob("*") if p.is_file()]


def test_production_refuses_a_dirty_tree_and_writes_nothing(production):
    l9, proj, state, _ = production
    state["status"] = "?? config/new.yaml"
    with pytest.raises(SystemExit, match="Commit everything under scripts/revision, config, src"):
        l9.run(False, None)
    assert _written(proj) == []


def test_production_writes_read_only_outputs_manifest_last_then_refuses(production):
    l9, proj, state, linked = production
    m = l9.run(False, None)
    assert not m["dry_run"] and m["tree_clean"] and m["commit"] == "0" * 40
    dests, manifest = l9.destinations(proj)
    files = _written(proj)
    assert sorted(files) == sorted([*dests.values(), manifest])
    assert all(_read_only(f) for f in files)
    assert not any(f.name.endswith(".partial") for f in files)
    assert linked[-1] == manifest and len(linked) == len(files)
    report = (proj / l9.OUTPUT_NAMES["report"]).read_text()
    assert "production run; tree clean" in report
    # write-once: a second run refuses and changes nothing
    before = {f: l9.sha(f) for f in files}
    with pytest.raises(SystemExit, match="Already written"):
        l9.run(False, None)
    assert {f: l9.sha(f) for f in _written(proj)} == before


def test_production_refuses_a_leftover_partial(production, monkeypatch):
    l9, proj, state, _ = production

    def no_build(settings):
        raise AssertionError("the write-once check must come before the build")

    monkeypatch.setattr(l9, "build", no_build)
    dests, _ = l9.destinations(proj)
    target = dests["by_year"]
    target.parent.mkdir(parents=True)
    l9.partial(target).write_text("stopped write")
    with pytest.raises(SystemExit, match="Already written"):
        l9.run(False, None)
    assert _written(proj) == [l9.partial(target)]


def test_production_checks_again_before_writing(production, monkeypatch):
    # an output that appears during the build (another run) stops this one before it writes
    l9, proj, state, _ = production
    dests, _ = l9.destinations(proj)
    real_build = l9.build

    def build_then_other_run(settings):
        result = real_build(settings)
        dests["report"].parent.mkdir(parents=True, exist_ok=True)
        dests["report"].write_text("other run")
        return result

    monkeypatch.setattr(l9, "build", build_then_other_run)
    with pytest.raises(SystemExit, match="Already written"):
        l9.run(False, None)
    assert _written(proj) == [dests["report"]]
    assert dests["report"].read_text() == "other run"


def test_acronym_in_parentheses_follows_only_checked_matches():
    # NIA is a weak acronym, checked after the strong ones: "(NIH)" must not follow it unchecked
    e = entry("9/National Information Society Agency NIA (NIH)/")
    assert "NIA" not in e.federal_matches
    assert entry("R01AG1/NIA (NIH)/").us_federal


def test_nih_number_flag_ignores_hyphenated_foreign_numbers():
    assert not entry("RS-2023-NR077178/National Research Foundation of Korea/").nih_number_format
    assert entry("DK081913/Some Center/").nih_number_format
    assert entry("UL1TR002366/Foundation for the National Institutes of Health/").nih_number_format
