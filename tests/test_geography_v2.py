"""L8 country parser (src/ai_diabetology/geography_v2.py) and unit labels (l8_countries.py).

Each rule has a test built from the fault that motivated it (CLAUDE.md): the submitted parser's
faults in FINDINGS.md (Portland read as Poland, Columbia as Colombia, "UK", Taiwan, "The
Netherlands", e-mail suffixes, state-only US addresses unread) and those found in the dry run
on the real units (27 Nov 2026).
"""

import importlib.util
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from ai_diabetology import geography as submitted
from ai_diabetology import geography_v2 as g
from ai_diabetology.geography_v2 import (
    countries_in_text,
    site_names_country,
    text_names_country,
    unit_country,
)

ROOT = Path(__file__).resolve().parents[1]


def code(text: str) -> str | None:
    return unit_country(text)[0]


def named(text: str) -> tuple[str, ...]:
    return g.resolve(text).named


def status(text: str) -> str:
    return unit_country(text)[1]


def load_script():
    path = ROOT / "scripts/revision/l8_countries.py"
    spec = importlib.util.spec_from_file_location("l8_countries", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------------------
# The submitted parser's faults (FINDINGS.md)
# --------------------------------------------------------------------------------------


def test_the_submitted_parser_really_reads_portland_as_poland():
    # the fault the explicit table replaces; the submitted parser stays unchanged
    assert submitted.extract_country_from_affiliation("Legacy Health, Portland") == "poland"


def test_portland_is_not_poland():
    assert code("Oregon Health & Science University, Portland, OR, USA") == "US"
    assert code("Casey Eye Institute, Oregon Health & Science University, Portland, OR 97239") \
        == "US"
    assert code("HealthInfoNet, Portland, Maine") == "US"
    assert code("Legacy Health, Portland") == "US"
    assert not text_names_country("Legacy Health, Portland, OR", "PL")


def test_columbia_is_not_colombia():
    assert code("Biomedical Informatics, Columbia University, New York, NY, USA") == "US"
    assert code("University of British Columbia, Vancouver, Canada") == "CA"
    assert code("University of British Columbia, Vancouver, British Columbia") == "CA"
    assert code("University of Missouri, Columbia, MO") == "US"
    assert code("University of South Carolina, Columbia, South Carolina") == "US"
    assert code("Universidad Nacional de Colombia, Bogotá, Colombia") == "CO"
    # a misspelt country is not read (no fuzzy matching); the city still places it
    assert code("Universidad de los Andes, Bogota, Columbia") == "CO"
    assert status("Department of Biomedical Informatics, Columbia University") == "none"


def test_uk_is_the_united_kingdom():
    for text in ("Imperial College London, London, UK", "University of Oxford, Oxford, U.K.",
                 "University of Leeds, Leeds, U.K", "Ninewells Hospital, Dundee, GBR",
                 "University of Edinburgh, Scotland", "Cardiff University, Cardiff, Wales",
                 "Queen's University Belfast, Belfast, Northern Ireland",
                 "King's College London, England", "UK Biobank, Stockport"):
        assert code(text) == "GB", text


def test_taiwan_and_the_netherlands_are_read():
    assert code("Taipei Veterans General Hospital, Taipei, Taiwan") == "TW"
    assert code("Taipei Veterans General Hospital, Taipei, Taiwan, ROC") == "TW"
    assert code("Taipei Medical University, Taipei, 11031, Taiwan, R.O.C") == "TW"
    assert code("Amsterdam UMC, Amsterdam, The Netherlands") == "NL"
    assert code("Amsterdam UMC, Amsterdam, the Netherlands") == "NL"
    assert code("Erasmus MC, Rotterdam, Nederland") == "NL"


def test_a_us_address_that_gives_only_a_state():
    assert code("Mayo Clinic, Rochester, Minnesota") == "US"
    assert code("Department of Medicine, Johns Hopkins University, Baltimore, MD") == "US"
    assert code("Stanford University, Stanford, CA 94305") == "US"
    assert code("Kaiser Permanente, Oakland, CA, USA") == "US"
    assert code("University of California San Diego, La Jolla CA") == "US"
    # a code after an unlisted town without a comma, at the end of the text
    assert code("Community Hospital, Sayre PA") == "US"
    assert code("McMaster University, Hamilton ON") == "CA"
    assert unit_country("Harvard Medical School, Boston, MA")[2].startswith('code "MA"')


def test_a_string_with_an_email_suffix_gives_the_same_answer_as_without():
    base = "Department of Ophthalmology, Peking University Third Hospital, Beijing, China"
    for suffix in (". zhang.li@bjmu.edu.cn.test", ". Electronic address: li@pku.edu.cn.test",
                   " E-mail: usa.uk@163.example.com", " uk@ox.ac.uk.test",
                   ", jdoe@stanford.example.org",
                   # capitalized addresses: without the mask these read as Paris (FR), "UK"
                   # (GB) and "USA"
                   ". Electronic address: Paris.Lab@Gmail.Example.Com", ". Info@Ox.Ac.UK.Test",
                   " E-mail: Lab.USA@Mail.Example.Com"):
        assert unit_country(base + suffix)[:2] == unit_country(base)[:2] == ("CN", "resolved")
        assert named(base + suffix) == ("CN",), suffix
    # the e-mail's own words never count: "usa.uk@163.example.com" names no country
    assert code("Department of Medicine. E-mail: usa.uk@163.example.com") is None
    assert code("Department of Medicine. Electronic address: Paris.Lab@Gmail.Example.Com") is None
    # a web link is masked too
    assert code("Department of Medicine, Beijing, China. https://www.Paris-Lab.UK/") == "CN"


# --------------------------------------------------------------------------------------
# Whole names: a name inside a longer listed name never counts on its own
# --------------------------------------------------------------------------------------


def test_new_mexico_is_not_mexico():
    assert code("University of New Mexico, Albuquerque, NM") == "US"
    assert code("University of New Mexico") == "US"
    assert code("Universidad Nacional Autonoma de Mexico, Mexico City, Mexico") == "MX"
    assert code("Autonomous University of Baja California, Tijuana") == "MX"


def test_indiana_and_indianapolis_are_not_india():
    assert code("Indiana University School of Medicine, Indianapolis, Indiana") == "US"
    assert code("Indiana University School of Medicine, Indianapolis") == "US"
    assert code("Indian Health Service, Phoenix, AZ") == "US"
    assert code("All India Institute of Medical Sciences, New Delhi, India") == "IN"
    assert code("Universitas Indonesia, Jakarta, Indonesia") == "ID"


def test_the_guineas_are_distinct():
    assert code("Institute of Medical Research, Goroka, Papua New Guinea") == "PG"
    assert code("Hospital Regional, Malabo, Equatorial Guinea") == "GQ"
    assert code("Hospital Nacional Simão Mendes, Bissau, Guinea-Bissau") == "GW"
    assert code("Hôpital Donka, Conakry, Guinea") == "GN"
    assert code("Laboratory, Guinea pig colony, Edinburgh") == "GB"


def test_niger_is_not_nigeria():
    assert code("Université Abdou Moumouni, Niamey, Niger") == "NE"
    assert code("University of Lagos, Lagos, Nigeria") == "NG"
    assert code("Niger Delta University, Wilberforce Island") == "NG"   # "Island" is not Ísland
    assert code("University of Benin, Benin City") == "NG"
    assert code("Université d'Abomey-Calavi, Cotonou, Benin") == "BJ"


def test_dominica_is_not_the_dominican_republic():
    assert code("Princess Margaret Hospital, Roseau, Dominica") == "DM"
    assert code("Hospital Universitario, Santo Domingo, Dominican Republic") == "DO"


def test_sudan_and_south_sudan():
    assert code("University of Khartoum, Khartoum, Sudan") == "SD"
    assert code("University of Juba, Juba, South Sudan") == "SS"


def test_new_south_wales_is_australia_not_wales():
    assert code("University of New South Wales, Sydney, New South Wales") == "AU"
    assert code("University of New South Wales, Sydney, NSW 2052") == "AU"
    assert code("Prince of Wales Hospital, Randwick, NSW") == "AU"
    assert code("Prince of Wales Hospital, Shatin, Hong Kong") == "HK"
    assert status("Prince of Wales Hospital") == "none"   # never GB from "Wales"


def test_other_names_inside_longer_names():
    assert code("Inner Mongolia Medical University, Hohhot") == "CN"     # not Mongolia
    assert code("Beth Israel Deaconess Medical Center, Boston, MA") == "US"
    assert status("Beth Israel Deaconess Medical Center") == "none"     # not Israel
    assert code("New England College of Optometry, Boston, MA") == "US"
    assert code("University of New England, Armidale, NSW 2351, Australia") == "AU"
    assert code("Rutgers University, New Brunswick, NJ, USA") == "US"
    assert code("Department of Medicine, Belfast, Northern Ireland") == "GB"   # not Ireland
    assert code("Royal College of Surgeons in Ireland, Dublin, Ireland") == "IE"
    assert code("Seoul National University, Seoul, Republic of Korea") == "KR"
    assert code("Kim Il Sung University, Pyongyang, DPR Korea") == "KP"
    assert code("Fudan University, Shanghai, People's Republic of China") == "CN"
    assert code("National Taiwan University, Taipei, Republic of China") == "TW"
    # "Republic of China" (TW) inside the forms PubMed also holds for the People's Republic
    assert code("Sichuan University, Chengdu, People Republic of China") == "CN"
    assert code("Fudan University, Shanghai, Popular Republic of China") == "CN"
    assert named("Sichuan University, Chengdu, People Republic of China") == ("CN",)


def test_macedonia_by_context():
    # the Greek region before ", Greece" (6 real units) once read as North Macedonia
    assert named("Aristotelian University of Thessaloniki, Thessaloniki, Macedonia, Greece") \
        == ("GR",)
    assert code("Aristotle University of Thessaloniki, Thessaloniki, Macedonia") == "GR"
    assert code("Ss. Cyril and Methodius University, Skopje, Macedonia") == "MK"
    assert code("University St. Kliment Ohridski, 7000 Bitola, North Macedonia") == "MK"
    assert code("Medical Faculty, Skopje, Republic of Macedonia") == "MK"
    assert unit_country("Medical Faculty, Macedonia")[:2] == (None, "ambiguous")
    assert code("University of Western Macedonia, Kozani") == "GR"
    assert code("Information Technologies Institute, Thessaloniki, Central Macedonia") == "GR"


def test_st_lucia_and_benin_by_context():
    # St Lucia, Brisbane (The University of Queensland) once named Saint Lucia
    assert named("The University of Queensland, St Lucia, QLD 4072, Australia") == ("AU",)
    assert code("The University of Queensland, St Lucia") == "AU"
    assert code("Ministry of Health, Castries, St Lucia") == "LC"
    assert code("Ministry of Health, Saint Lucia") == "LC"
    # Benin City, Nigeria once named Benin
    assert named("Department of Optometry, University of Benin, Benin 300283, Nigeria") == ("NG",)
    assert code("Ministry of Health, Benin") == "BJ"
    assert code("Université d'Abomey-Calavi, Cotonou, Benin") == "BJ"


# --------------------------------------------------------------------------------------
# Names with more than one reading
# --------------------------------------------------------------------------------------


def test_georgia_by_context():
    assert unit_country("Ilia State University, Georgia")[:2] == (None, "ambiguous")
    assert status("Georgia Institute of Technology") == "ambiguous"
    assert code("Emory University, Atlanta, GA") == "US"
    assert code("Emory University, Atlanta, Georgia") == "US"
    assert code("Georgia State University, Atlanta, Georgia, USA") == "US"
    assert code("Medical College of Georgia, Augusta, Georgia, USA") == "US"
    assert code("Tbilisi State Medical University, Tbilisi, Georgia") == "GE"
    assert code("University of Georgia, Athens, Georgia") == "US"       # both readings meet
    assert code("Carl Vinson VA Medical Center, Dublin, Georgia") == "US"
    ev = unit_country("Ilia State University, Georgia")[2]
    assert ev == 'name "Georgia"@23 -> ?US|GE by ambiguous'


def test_lebanon_nh_is_in_the_us():
    assert code("Dartmouth-Hitchcock Medical Center, Lebanon, NH") == "US"
    assert code("Samaritan Hospital, Lebanon, Pennsylvania") == "US"
    assert code("American University of Beirut, Beirut, Lebanon") == "LB"
    assert code("University of Balamand, Lebanon") == "LB"
    assert not text_names_country("Dartmouth-Hitchcock Medical Center, Lebanon, NH", "LB")
    assert text_names_country("Dartmouth-Hitchcock Medical Center, Lebanon, NH", "US")
    # the same for any country name written as a US town
    assert code("St. John's University, Jamaica, NY") == "US"
    assert not text_names_country("St. John's University, Jamaica, NY", "JM")


def test_victoria_jersey_granada_cordoba():
    assert status("Monash University, Clayton, Victoria") == "ambiguous"
    assert code("Monash University, Melbourne, Victoria") == "AU"
    assert code("Monash University, Clayton, VIC 3800") == "AU"
    assert code("University of Victoria, Victoria, BC") == "CA"
    assert code("Royal Victoria Hospital, Belfast") == "GB"
    assert status("General Hospital, St Helier, Jersey") == "ambiguous"
    assert code("Rutgers New Jersey Medical School, Newark, New Jersey") == "US"
    assert code("University of Granada, Granada, Spain") == "ES"
    assert status("University of Granada, Granada") == "ambiguous"
    assert status("Hospital Reina Sofia, Cordoba") == "ambiguous"
    assert code("Hospital Reina Sofia, Córdoba, Spain") == "ES"
    assert code("Universidad Nacional de Córdoba, Córdoba, Argentina") == "AR"
    # Granada is not Grenada (no fuzzy matching)
    assert not text_names_country("University of Granada, Granada, Spain", "GD")


def test_a_city_with_a_usual_reading():
    assert code("London School of Hygiene and Tropical Medicine, London") == "GB"
    assert code("Western University, London, Ontario") == "CA"
    assert code("Western University, London, ON") == "CA"
    assert code("Fiona Stanley Hospital, Perth, WA") == "AU"
    assert code("University of Washington, Seattle, WA") == "US"
    assert status("University of Cambridge, Cambridge") == "ambiguous"
    assert code("University of Cambridge, Cambridge CB2 0QQ") == "GB"
    assert code("Broad Institute, Cambridge, MA") == "US"


# --------------------------------------------------------------------------------------
# Codes: only where an address puts them
# --------------------------------------------------------------------------------------


def test_state_codes_only_in_an_address_position():
    assert status("Machine learning in diabetes care") == "none"           # "in" is not IN
    assert status("Diabetes in Pregnancy Group, ME and OR Methods Unit") == "none"
    assert code("Indiana University, Indianapolis, IN 46202") == "US"
    assert code("Indiana University, Indianapolis, IN") == "US"
    assert code("Health Data Science, Georgetown University (GU), Washington, DC 20007") == "US"


def test_a_state_code_next_to_a_degree_is_a_degree():
    assert status("John Smith, PhD, MS") == "none"
    assert status("Jane Doe, MD, PhD") == "none"
    assert code("University of Mississippi Medical Center, Jackson, MS") == "US"


def test_author_initials_are_not_codes():
    # "(R.A., A.K.)" once read as Alaska, "(T.J.K.)" as Tajikistan, "(JH, PA)" as Pennsylvania
    assert code("All India Institute of Medical Sciences, New Delhi, India (R.A., A.K.)") == "IN"
    assert code("Cardiovascular Engineering, Inc, Norwood, MA (G.F.M., T.J.K., J.D.G.)") == "US"
    assert code("State Cancer Program, Pohnpei, Federated States of Micronesia (JH, PA)") == "FM"
    assert status("Visual Sciences (P.A.N-C., L.M.N., A.R.E., O.K., D.J.)") == "none"
    assert code("New York University, New York, N.Y.") == "US"
    assert code("Georgetown University, Washington, D.C.") == "US"
    # outside brackets too: only listed dotted forms are codes ("P.A." and "M.D." are not)
    assert status("Department of Surgery, Family Medicine Associates, P.A.") == "none"
    assert status("Department of Surgery, Faculty of Medicine, M.D.") == "none"


def test_free_codes_in_brackets_are_acronyms_unless_they_follow_a_place():
    assert named("College of Medicine, University of Kentucky (UK)") == ("US",)
    assert named("Harvard Medical School and Rehabilitation Outcomes Center (ROC), Spaulding "
                 "Rehabilitation Hospital, Boston, MA, USA") == ("US",)
    assert status("Psychiatric Research Center (PRC)") == "none"
    assert named("Institute of Biomedicine of Seville (CSIC/US/HUVR), University of Seville, "
                 "Seville, Spain") == ("ES",)
    assert code("Taipei Medical University, Taipei, Taiwan (R.O.C.)") == "TW"
    assert g.resolve("Joslin Diabetes Center, Boston, MA (USA)").level == "country"


def test_a_bracket_left_open_is_not_a_bracket():
    r = g.resolve("Michigan Center for Diabetes Translational Research (MCDTR, University of "
                  "Michigan, Ann Arbor, MI, USA")
    assert (r.code, r.level) == ("US", "country")


def test_a_segment_country_code_before_a_country_is_an_acronym():
    assert named("Institute of Biochemistry and Biophysics, PAN, Pawinskiego 5a, 02-109, Warsaw, "
                 "Poland") == ("PL",)
    assert named("AUT (AUTomatic Control) Team, UMR CNRS 6164, Rennes, France") == ("FR",)
    assert code("Kasbekar Hospital, Belgaum, IND") == "IN"


def test_a_state_code_gives_way_to_another_countrys_place():
    assert code("Charité, Berlin, DE") == "DE"
    assert code("University of Delaware, Newark, DE") == "US"
    assert code("Universidade Federal de Santa Catarina, Florianopolis, SC") == "BR"
    assert code("Madras Diabetes Research Foundation, Chennai, TN") == "IN"
    assert code("Vanderbilt University, Nashville, TN") == "US"
    assert code("Universidad Autonoma de Nuevo Leon, Monterrey, NL") == "MX"
    assert code("University of Toronto, Toronto, CA") == "CA"
    assert code("Ospedale San Raffaele, Milano, MI") == "IT"
    assert code("Universidad Nacional, Bogotá, DC") == "CO"
    assert code("Rambam Health Care Campus, Haifa, IL") == "IL"
    assert code("Universidad Peruana Cayetano Heredia, Lima, PE") == "PE"
    # Hong Kong's New Territories: "NT" is not the Northern Territory here
    assert named("Department of Nursing, Chinese University of Hong Kong, Hong Kong, Shatin, NT, "
                 "China") == ("HK",)


def test_a_state_code_does_not_give_way_to_a_foreign_city_alone():
    # US towns named after foreign cities: the review found "Paris, TX" read as France and
    # "Warsaw, IN" as Poland, and "Derby, CT, United States" naming the United Kingdom
    for text in ("Department of Medicine, Paris, TX", "Zimmer Biomet, Warsaw, IN",
                 "Texas Tech University, Odessa, TX", "Androscoggin Valley Hospital, Berlin, NH",
                 "Exeter Hospital, Exeter, NH",
                 "Wellington Regional Medical Center, Wellington, FL",
                 "Southern Illinois Clinic, Cairo, IL", "State University of New York, Delhi, NY",
                 "Prevention Research Center, Griffin Hospital, Yale University, Derby, CT, "
                 "United States", "CyberActa, Sudbury, MA, USA",
                 "Trine University, One University Avenue, Angola, IN 46703, USA"):
        assert code(text) == "US", text
        assert named(text) == ("US",), text
        # the town itself is read as a town of the state ("Exeter Hospital" keeps its name)
        assert {m.code for m in g.mentions(text) if m.standalone} == {"US"}, text
    assert named("The University of Sydney, Darlington, NSW, Australia") == ("AU",)
    assert code("Southwest Hospital, Paris, ON") == "CA"


def test_a_code_that_is_not_an_address_gives_way_to_the_named_country():
    # a university acronym, a company form or a reversed Dutch postcode: the one country the
    # text names decides, never the code ("Bentley, WA, Australia" once named the US)
    assert named("Faculty of Nursing, Nord University, NU, Bodo, Norway") == ("NO",)
    assert named("UpHill Health, SA, Lisbon, Portugal") == ("PT",)
    assert named("Maastricht University Medical Center, Maastricht, AZ 6202, the Netherlands") \
        == ("NL",)
    assert named("Faculty of Medicine, University of Vic, Central University of Catalonia, Vic, "
                 "Spain") == ("ES",)
    assert named("Department of Cardiac Surgery, MS, is PhD Candidate, Southern Medical "
                 "University, Guangzhou, China") == ("CN",)
    assert named("Curtin University, Bentley, WA, Australia") == ("AU",)
    # a country name written as a town before the code is not that country ("Jamaica, NY")
    assert named("St. John's University, Jamaica, NY") == ("US",)


def test_an_address_never_opens_with_a_state_code():
    # "MD/PhD Program" once read Maryland
    assert named("MD/PhD Program, Temerty Faculty of Medicine, University of Toronto, Toronto, ON, "
                 "Canada") == ("CA",)
    assert named("MD, Department of Cardiology, Pars Hospital, Tehran, Iran") == ("IR",)
    assert status("MD, PhD") == "none"
    assert status("MD/PhD Program, Temerty Faculty of Medicine") == "none"
    assert status("MS, Department of Cardiac Surgery, Southern Medical University") == "none"


def test_alpha3_codes_as_a_segment_only():
    assert code("Kasbekar Hospital, Belgaum, IND") == "IN"
    assert code("University Hospitals of Leicester NHS Trust, Leicester, GBR") == "GB"
    assert code("King Saud University, Riyadh, SAU") == "SA"
    assert status("DEPARTMENT OF MEDICINE AND SURGERY") == "none"           # not Andorra


def test_postal_codes_of_one_countrys_form():
    assert code("Hospital for Sick Children, Toronto, ON M5G 1X8") == "CA"
    assert code("University of Birmingham, Birmingham B15 2TT") == "GB"
    assert code("University of Adelaide, Adelaide, SA 5005") == "AU"
    # a Dutch postcode is not Arizona, a Brazilian CEP is not a US ZIP
    assert code("Amsterdam UMC, Meibergdreef 9, Amsterdam, 1105 AZ") == "NL"
    assert code("Amsterdam UMC, location AMC, Meibergdreef 9, 1105 AZ") == "NL"   # no city
    assert named("Amsterdam UMC, location AMC, Meibergdreef 9, 1105 AZ") == ()
    assert code("Universidade Federal, Florianópolis, SC 88040-900") == "BR"
    # a ZIP is written apart from its state code: "CA18131" is a COST Action, not California
    assert named("COST Action CA18131 - Machine Learning in Microbiome Studies, Brussels, "
                 "Belgium") == ("BE",)


def test_territory_zip_codes_name_the_territory():
    # 6 University of Puerto Rico units with a ZIP were US, 12 without one PR
    for text in ("Biomedical Engineering, University of Puerto Rico, Mayaguez, PR 00681-9000, USA",
                 "Department of Chemistry, University of Puerto Rico at Cayey, Cayey, "
                 "PR 00736-9997, United States",
                 "Impactivo LLC, San Juan, PR, 00901, USA",
                 "Department of Biochemistry, University of Puerto Rico Medical Sciences Campus, "
                 "San Juan, PR, USA",
                 "Medical Sciences Campus, San Juan, PR 00936"):
        assert code(text) == "PR", text
        assert named(text) == ("PR",), text
    assert code("University of Guam, Mangilao, GU 96923") == "GU"
    assert code("University of the Virgin Islands, St Thomas, VI 00802, USA") == "VI"
    assert code("Universidade Federal do Paraná, Curitiba, PR 80060-000") == "BR"


def test_acronyms_and_lowercase_are_not_names():
    assert status("NICE Guideline Centre, Royal College of Physicians") == "none"
    assert status("Department of Animal Science (turkey and chicken)") == "none"
    assert code("Seoul National University Hospital, Seoul, KOREA") == "KR"
    assert code("department of endocrinology, peking university, beijing, china") == "CN"


def test_glued_subfields():
    assert code("Kaohsiung Medical UniversityKaohsiungTaiwan") == "TW"
    assert code("Case Western Reserve UniversityClevelandOH44106USA") == "US"
    assert code("Icahn School of MedicineNew YorkNYUSA") == "US"
    assert code("Norwegian University of Science and Technology (NTNU)7491TrondheimNorway") == "NO"


# --------------------------------------------------------------------------------------
# Territories, native forms, tables
# --------------------------------------------------------------------------------------


def test_a_territory_before_its_sovereign_keeps_its_code():
    assert code("The Chinese University of Hong Kong, Hong Kong, China") == "HK"
    assert code("University of Hong Kong, Hong Kong Special Administrative Region of China") == "HK"
    assert code("Hospital Authority, Hong Kong, People's Republic of China") == "HK"
    assert code("University of Macau, Macao, China") == "MO"
    assert code("University of Puerto Rico, San Juan, Puerto Rico, USA") == "PR"
    assert code("University of Puerto Rico, Mayaguez, PR, United States") == "PR"
    assert code("CHU de La Reunion, Saint Denis, Réunion, France") == "RE"
    assert code("Shenzhen Hospital of the University of Hong Kong, Shenzhen, China") == "CN"
    # the rule never chains past the sovereign
    assert code("Georgetown University (GU), Washington, DC 20007, USA") == "US"
    # only when the territory is written just before its sovereign: here the Faroe Islands
    # are in the university's name and the address gives Denmark
    assert code("Faculty of Science and Technology, University of the Faroe Islands, Vestara "
                "Bryggja 15, FO-100, Torshavn, Denmark") == "DK"


def test_hong_kong_sar_before_china_keeps_hk():
    # 11 real units in 9 publications were labeled CN
    for text in ("School of Data Science, City University of Hong Kong, Hong Kong, SAR, China",
                 "The University of Hong Kong, 7 Sassoon Road, Pok Fu Lam, Hong Kong, SAR, China",
                 "The Chinese University of Hong Kong, Prince of Wales Hospital, Hong Kong, "
                 "Special Administrative Region, China",
                 "Li Ka Shing Institute of Health Sciences, Hong Kong S.A.R., China",
                 "Nethersole School of Nursing, Chinese University of Hong Kong, Special "
                 "Administrative Region, People's Republic of China",
                 "Department of Medicine, Hong Kong. China",
                 "Department of Medicine, Hong Kong, SAR of China"):
        assert code(text) == "HK", text
        assert named(text) == ("HK",), text
    assert code("University of Macau, Macao S.A.R., China") == "MO"
    assert code("University of Macau, Macao SAR, China") == "MO"


@pytest.mark.parametrize(
    ("text", "iso"),
    [("PR China", "CN"), ("P.R. China", "CN"), ("P. R. China", "CN"), ("Republic of Korea", "KR"),
     ("South Korea", "KR"), ("Korea", "KR"), ("Viet Nam", "VN"), ("Russian Federation", "RU"),
     ("Iran (Islamic Republic of)", "IR"), ("Islamic Republic of Iran", "IR"), ("Czechia", "CZ"),
     ("Czech Republic", "CZ"), ("Türkiye", "TR"), ("Turkiye", "TR"), ("Turkey", "TR"),
     ("Côte d'Ivoire", "CI"), ("Côte d’Ivoire", "CI"), ("Cote d'Ivoire", "CI"),
     ("Ivory Coast", "CI"), ("The Netherlands", "NL"), ("U.S.A.", "US"), ("United States", "US"),
     ("United States of America", "US"), ("Hong Kong", "HK"), ("Macau", "MO"), ("Macao", "MO"),
     ("Deutschland", "DE"), ("España", "ES"), ("Espana", "ES"), ("Brasil", "BR"),
     ("Italia", "IT"), ("Österreich", "AT"), ("Osterreich", "AT"), ("Schweiz", "CH"),
     ("Suisse", "CH"), ("México", "MX"), ("Perú", "PE"), ("Polska", "PL"), ("Sverige", "SE"),
     ("Norge", "NO"), ("Danmark", "DK"), ("Suomi", "FI"), ("België", "BE"), ("Belgique", "BE"),
     ("Nederland", "NL"), ("Kingdom of Saudi Arabia", "SA"), ("UAE", "AE"), ("Kosovo", "XK")],
)
def test_names_and_variants(text, iso):
    assert code(f"Department of Medicine, {text}") == iso


def test_every_country_name_reads_as_its_own_code():
    ambiguous = {g._key(n) for n in g.AMBIGUOUS_NAMES}
    for row in g._rows(g._COUNTRY_ROWS):
        for name in row[2:]:
            if "," in name or "(" in name or g._key(name) in ambiguous:
                continue
            assert code(f"Institute, {name}") == row[0], name


def test_the_tables():
    assert len(g.COUNTRY_NAME) == 250                      # ISO 3166-1 (249) and Kosovo (XK)
    assert all(re.fullmatch(r"[A-Z]{2}", c) for c in g.COUNTRY_NAME)
    assert len(g.ALPHA3) == 250 and set(g.ALPHA3.values()) == set(g.COUNTRY_NAME)
    assert g.table_conflicts() == {}                       # no name silently given two countries
    for cands, default, _ in g.AMBIGUOUS_NAMES.values():
        assert set(cands) <= set(g.COUNTRY_NAME) and (default is None or default in cands)
    assert set(g.TERRITORY_OF) | set(g.TERRITORY_OF.values()) <= set(g.COUNTRY_NAME)
    assert re.fullmatch(r"[0-9a-f]{64}", g.table_sha256())
    assert g.table_sha256() == g.table_sha256()


def test_every_submitted_parser_key_has_an_iso_code():
    l8 = load_script()
    codes = {k: l8.submitted_code(k) for k in submitted.WHO_REGION_MAP}
    assert all(v in g.COUNTRY_NAME for v in codes.values())
    assert codes["usa"] == codes["united states"] == "US"
    assert codes["england"] == codes["united kingdom"] == "GB"
    assert codes["georgia"] == "GE"
    assert l8.submitted_code(None) is None


# --------------------------------------------------------------------------------------
# The interface the ROR second pass relies on
# --------------------------------------------------------------------------------------


def test_text_names_country():
    t = "Department of Medicine, Harvard Medical School, Boston, MA"
    assert text_names_country(t, "US")                         # by its state
    assert not text_names_country(t, "US", include_subdivisions=False)
    assert not text_names_country("Harvard Medical School, Boston", "US")   # a city alone
    assert text_names_country("Harvard Medical School, Boston", "US", include_cities=True)
    assert not text_names_country("The University of Hong Kong, Hong Kong, China", "CN")
    assert text_names_country("Ilia State University, Georgia", "GE")    # open readings
    assert text_names_country("Ilia State University, Georgia", "US")
    assert not text_names_country("Tbilisi State University, Tbilisi, Georgia", "US")
    assert not text_names_country("", "US")
    # by default the check is the site's; any mention counts only when asked for
    t = "China-Japan Friendship Hospital, Beijing, China"
    assert not text_names_country(t, "JP")
    assert text_names_country(t, "JP", site_only=False)
    assert text_names_country(t, "CN") and text_names_country(t, "CN", site_only=False)


@pytest.mark.parametrize(
    ("text", "site", "other"),
    [
        # real units the review found naming a second country; a ROR record of the other
        # country (a branch campus or a same-name institution) must not pass the check
        ("Department of Public Health, College of Public Health, China Medical University, "
         "Taichung, Taiwan", "TW", "CN"),
        ("International Eye Research Institute of the Chinese University of Hong Kong (Shenzhen), "
         "Shenzhen, China", "CN", "HK"),
        ("Division of Engineering, New York University Abu Dhabi (NYUAD), Abu Dhabi, UAE",
         "AE", "US"),
        ("Texas A&M University at Qatar, Doha, Qatar", "QA", "US"),
        ("The George Institute for Global Health, University of New South Wales, Hyderabad, "
         "India", "IN", "AU"),
        ("Medical Program Royal College of Surgeons, Ireland, Manama, Bahrain", "BH", "IE"),
    ],
)
def test_the_second_pass_check_is_the_sites_country(text, site, other):
    assert site_names_country(text, site) and text_names_country(text, site)
    assert not site_names_country(text, other)
    assert not text_names_country(text, other)
    assert text_names_country(text, other, site_only=False)      # named, but not the site


def test_the_site_check_readings_and_levels():
    # an ambiguous site: each reading it leaves open
    assert site_names_country("Ilia State University, Georgia", "GE")
    assert site_names_country("Monash University, Clayton, Victoria", "AU")
    assert not site_names_country("Monash University, Clayton, Victoria", "NZ")
    # a site settled only by its usual reading leaves the others open
    assert site_names_country("University of Balamand, Lebanon", "LB")
    assert site_names_country("Lebanon Valley College, Lebanon", "US")
    assert not site_names_country("Dartmouth-Hitchcock Medical Center, Lebanon, NH", "LB")
    # a city counts only with include_cities, also for a city's usual reading
    t = "Western University, London"
    assert not site_names_country(t, "GB")
    assert site_names_country(t, "GB", include_cities=True)
    assert site_names_country(t, "CA", include_cities=True)
    assert not site_names_country(t, "US", include_cities=True)
    assert not site_names_country("Department of Medicine", "US", include_cities=True)
    assert not site_names_country("Harvard Medical School, Boston, MA", "US",
                                  include_subdivisions=False)
    assert site_names_country("Harvard Medical School, Boston, MA", "US")


def test_units_naming_two_sites_are_flagged():
    for text, sites in [
        ("Department of Healthcare Administration and Medical Informatics, Kaohsiung Medical "
         "University, Kaohsiung, Taiwan and University of Central Florida, Orlando, FL, USA",
         ("TW", "US")),
        ("ETH Zurich, Switzerland; KU Leuven, Belgium", ("CH", "BE")),
        ("Johns Hopkins School of Medicine, Baltimore, MD, USA, BJMC-Johns Hopkins University "
         "Clinical Research Site, Pune, India", ("US", "IN")),
        ("University Hospital Freiburg, Freiburg, Germany, and Cardiovascular Imaging Research "
         "Center, Massachusetts General Hospital, Boston, MA, USA", ("DE", "US")),
    ]:
        r = g.resolve(text)
        assert r.multi_site and r.sites == sites, text
        assert r.code == sites[-1] and r.status == "resolved"      # the rightmost site is kept
        assert f"multi-site {','.join(sites)}" in r.evidence
    for text in ("The Chinese University of Hong Kong, Hong Kong, China",
                 "Taipei Veterans General Hospital, Taipei, Taiwan, ROC",
                 "University of Edinburgh, Edinburgh, Scotland, UK",
                 "Department of Public Health, China Medical University, Taichung, Taiwan",
                 "University of Puerto Rico, San Juan, Puerto Rico, USA",
                 "Harvard Medical School, Boston, MA, USA",
                 "Department of Medicine"):
        assert not g.resolve(text).multi_site, text


def test_countries_in_text_in_order_with_offsets():
    t = "China-Japan Friendship Hospital, Beijing, China"
    assert countries_in_text(t) == [("CN", "China", 0), ("JP", "Japan", 6),
                                    ("CN", "Beijing", 33), ("CN", "China", 42)]
    assert countries_in_text("") == []
    assert unit_country("") == (None, "none", "no place named")
    assert unit_country(None) == (None, "none", "no place named")


def test_the_rightmost_place_is_the_site():
    r = g.resolve("Harvard Medical School, Boston, MA, USA; Peking University, Beijing, China")
    assert (r.code, r.status, r.level) == ("CN", "resolved", "country")
    assert r.named == ("CN", "US")
    assert "also US" in r.evidence
    # a city site whose country the text also names is named, not city-only
    r = g.resolve("Institute for Health Metrics and Evaluation, University of Washington, Seattle")
    assert (r.code, r.level) == ("US", "subdivision") and "named by" in r.evidence
    assert g.resolve("Department of Ophthalmology, Medical University of Vienna").level == "city"


# --------------------------------------------------------------------------------------
# l8_countries.py
# --------------------------------------------------------------------------------------


def _text(rows):
    l8 = load_script()
    units = pd.DataFrame(rows, columns=["unit_id", "unit_text"])
    return l8, l8.text_labels(units)


def test_final_rule_text_registry_conflict():
    l8, t = _text([
        ("u1", "Harvard Medical School, Boston, MA, USA"),      # text names US
        ("u2", "Harvard Medical School, Boston, MA, USA"),      # registry disagrees
        ("u3", "Department of Medicine, Harvard Medical School"),   # text names nothing
        ("u4", "Ilia State University, Georgia"),               # ambiguous text
        ("u5", "Department of Ophthalmology, Medical University of Vienna"),   # city only
        ("u6", "Department of Ophthalmology, Medical University of Vienna"),
        ("u7", "See Acknowledgements"),
        ("u8", "Monash University, Clayton, Victoria"),
        ("u9", "Western University, London"),                   # a usual reading (GB)
        ("u10", "University of Balamand, Lebanon"),             # a usual reading (LB)
        ("u11", "University of Balamand, Lebanon"),
    ])
    reg = pd.Series({"u1": "US", "u2": "GB", "u3": "US", "u4": "GE", "u5": "AT", "u6": "DE",
                     "u8": "NZ", "u9": "CA", "u10": "LB", "u11": "US"})
    f = l8.combine(t, reg).set_index("unit_id")
    cols = ["country_code", "status", "source", "conflict"]
    assert tuple(f.loc["u1", cols]) == ("US", "resolved", "text", False)
    assert tuple(f.loc["u2", cols]) == ("US", "resolved", "text", True)
    assert tuple(f.loc["u3", cols]) == ("US", "resolved", "registry", False)
    assert tuple(f.loc["u4", cols]) == ("GE", "resolved", "registry", False)   # a reading
    assert tuple(f.loc["u5", cols]) == ("AT", "resolved", "registry", False)   # consistent
    # a registry country that conflicts with a city-only text does not override it (the
    # review: Vienna with a German record became DE)
    assert tuple(f.loc["u6", cols]) == ("AT", "resolved", "text_city", True)
    assert f.loc["u7", "status"] == "none" and f.loc["u7", "country_code"] is None
    # nor with an ambiguous text whose readings it is not one of: the text stays ambiguous
    assert tuple(f.loc["u8", cols]) == (None, "ambiguous", "none", True)
    assert f.loc["u8", "registry_country"] == "NZ"
    assert tuple(f.loc["u9", cols]) == ("CA", "resolved", "registry", False)   # London, ON
    assert tuple(f.loc["u10", cols]) == ("LB", "resolved", "text", False)
    assert tuple(f.loc["u11", cols]) == ("US", "resolved", "registry", False)  # Lebanon, NH/PA
    assert f.loc["u2", "registry_country"] == "GB" and f.loc["u2", "text_country"] == "US"
    assert "conflict, registry GB" in f.loc["u2", "evidence"]
    # without a registry country, a city-only text keeps its city's country
    f = l8.combine(t, pd.Series(dtype=object)).set_index("unit_id")
    assert tuple(f.loc["u5", ["country_code", "source"]]) == ("AT", "text_city")
    assert tuple(f.loc["u4", ["status", "source"]]) == ("ambiguous", "none")
    assert not f["conflict"].any()


def test_text_only_stage_columns():
    l8, t = _text([("u1", "Seoul, Korea"), ("u2", "Harvard Medical School, Boston"),
                   ("u3", "Editor")])
    s = l8.stage_text_only(t).set_index("unit_id")
    assert list(s.columns[:6]) == ["country_code", "status", "source", "evidence",
                                   "registry_country", "conflict"]
    assert tuple(s.loc["u1", ["country_code", "source"]]) == ("KR", "text")
    assert tuple(s.loc["u2", ["country_code", "source"]]) == ("US", "text_city")
    assert s.loc["u3", "source"] == "none"
    assert s["conflict"].isna().all()


def test_registry_table_checks(tmp_path):
    l8 = load_script()
    units = pd.DataFrame({"unit_id": ["u1", "u2", "u3"], "unit_text": ["a", "b", "c"]})
    p = tmp_path / "inst.parquet"
    pd.DataFrame({"unit_id": ["u1", "u1"], "country_code": ["US", "GB"]}).to_parquet(p)
    with pytest.raises(SystemExit, match="more than one registry country"):
        l8.read_registry(p, "country_code", units)
    pd.DataFrame({"unit_id": ["u9"], "country_code": ["US"]}).to_parquet(p)
    with pytest.raises(SystemExit, match="not in the unit table"):
        l8.read_registry(p, "country_code", units)
    pd.DataFrame({"unit_id": ["u1"], "country_code": ["UK"]}).to_parquet(p)
    with pytest.raises(SystemExit, match="not ISO"):
        l8.read_registry(p, "country_code", units)
    pd.DataFrame({"unit_id": ["u1", "u2"], "country_code": ["US", None]}).to_parquet(p)
    reg = l8.read_registry(p, "country_code", units)
    assert reg["u1"] == "US" and reg["u2"] is None


def test_registry_empty_strings_are_no_country(tmp_path):
    # the ROR tables store "" for an unmatched row; "" and None for one unit once stopped the
    # run as two countries
    l8 = load_script()
    units = pd.DataFrame({"unit_id": ["u1", "u2", "u3"], "unit_text": ["a", "b", "c"]})
    p = tmp_path / "inst.parquet"
    pd.DataFrame({"unit_id": ["u1", "u1", "u2", "u3", "u3"],
                  "country_code": ["", None, " ", "US", ""]}).to_parquet(p)
    reg = l8.read_registry(p, "country_code", units)
    assert reg["u1"] is None and reg["u2"] is None and reg["u3"] == "US"
    assert l8.combine(l8.text_labels(units.assign(unit_text=["Seoul, Korea"] * 3)),
                      reg).set_index("unit_id").loc["u1", "source"] == "text"


def test_coverage_counts_publications_by_year():
    l8 = load_script()
    cohort = pd.DataFrame({"pmid": [1, 2, 3, 4], "year": [2020, 2020, 2021, 2021],
                           "in_network_series": [True, True, True, False],
                           "in_publication_series": [True, True, True, True]})
    pu = pd.DataFrame({"pmid": [1, 1, 2, 3], "unit_id": ["a", "b", "c", "d"]})
    resolved = pd.Series({"a": True, "b": False, "c": False, "d": True})
    old = pd.Series({"a": False, "b": False, "c": False, "d": True})
    cov = l8.coverage(cohort, pu, resolved, old).set_index(["series", "year"])
    r = cov.loc[("network", "2020")]
    assert (r["publications"], r["with_a_country"], r["all_units_resolved"]) == (2, 1, 0)
    assert r["submitted_with_a_country"] == 0
    assert cov.loc[("network", "all"), "with_a_country"] == 2
    p = cov.loc[("publication", "2021")]          # pmid 4 has no units: counted, not resolved
    assert (p["publications"], p["with_units"], p["with_a_country"]) == (2, 1, 1)


def test_compare_with_the_submitted_parser():
    l8 = load_script()
    labels = pd.DataFrame({"unit_id": ["a", "b", "c", "d", "e"],
                           "country_code": ["US", "US", "GB", None, None]})
    old = pd.Series({"a": "US", "b": "PL", "c": None, "d": "FR", "e": None})
    summary, pairs, _ = l8.compare(labels, old, pd.Series({"b": 2}))
    s = summary.set_index("move")["units"]
    assert (s["same"], s["changed"], s["gained"], s["lost"], s["none_in_both"]) == (1, 1, 1, 1, 1)
    top = pairs.set_index(["submitted", "new_parser"])
    assert top.loc[("PL", "US"), "units"] == 1
    assert top.loc[("PL", "US"), "unit_publication_pairs"] == 2


def test_coverage_window_and_the_target():
    l8 = load_script()
    cohort = pd.DataFrame({"pmid": [1, 2, 3, 4], "year": [2015, 2016, 2025, 2026],
                           "in_network_series": [True] * 4, "in_publication_series": [True] * 4})
    pu = pd.DataFrame({"pmid": [1, 2, 3, 4], "unit_id": ["a", "b", "c", "d"]})
    ok = pd.Series({"a": False, "b": True, "c": True, "d": False})
    cov = l8.coverage(cohort, pu, ok, ok).set_index(["series", "year"])
    w = cov.loc[("network", "2016-2025")]
    assert (w["publications"], w["with_a_country"]) == (2, 2)       # 2016 and 2025 both in
    assert l8.SETTINGS["target"]["share_of_publications_with_a_country"] == 0.97
    assert l8.SETTINGS["target"]["status"] == "proposed"

    def table(shares):
        rows = [{"series": "network", "year": y, "share_with_a_country": v}
                for y, v in shares.items()]
        return pd.DataFrame(rows)

    tgt = l8.target_check(table({"2016": 0.97, "2025": 0.9699, "2016-2025": 0.97, "all": 0.96}))
    assert tgt["2016-2025"]["meets_target"] is True                  # at the target: met
    assert tgt["all"]["meets_target"] is False
    assert tgt["years_below_target"] == ["2025"]                     # 0.97 is not below


def test_network_publications_per_unit():
    l8 = load_script()
    pu = pd.DataFrame({"pmid": [1, 2, 3, 3], "unit_id": ["a", "a", "a", "b"]})
    n = l8.network_pubs_per_unit(pu, {1, 3})
    assert n["a"] == 2 and n["b"] == 1


def _fake_inputs(tmp_path, monkeypatch, l8):
    units = pd.DataFrame({"unit_id": ["u1", "u2", "u3"],
                          "unit_text": ["Seoul, Korea", "Harvard Medical School, Boston, MA",
                                        "ETH Zurich, Switzerland; KU Leuven, Belgium"]})
    occ = pd.DataFrame({"pmid": ["1", "2", "3", "3"], "unit_id": ["u1", "u2", "u2", "u3"]})
    cohort = pd.DataFrame({"pmid": [1, 2, 3], "year": [2020, 2021, 2021],
                           "in_network_series": [True, True, False],
                           "in_publication_series": [True, True, True]})
    for name, df in (("units", units), ("occ", occ), ("cohort", cohort)):
        df.to_parquet(tmp_path / f"{name}.parquet")
    monkeypatch.setattr(l8, "UNITS", tmp_path / "units.parquet")
    monkeypatch.setattr(l8, "OCCURRENCES", tmp_path / "occ.parquet")
    monkeypatch.setattr(l8, "COHORT", tmp_path / "cohort.parquet")


@pytest.mark.needs_git_head
def test_dry_run_writes_under_out_and_may_repeat(tmp_path, monkeypatch):
    l8 = load_script()
    _fake_inputs(tmp_path, monkeypatch, l8)
    out = tmp_path / "dry"
    m = l8.run("text_only", out, None, "country_code", dry_run=True)
    paths = l8.targets("text_only", out)
    assert "conflicts" not in paths and "multi_site" in paths
    assert all(p.exists() and not (p.stat().st_mode & 0o222) for p in paths.values())
    assert not any(l8.partial(p).exists() for p in paths.values())
    written = json.loads(paths["manifest"].read_text())
    assert written["dry_run"] is True and written["settings"]["target"]["status"] == "proposed"
    assert written["settings"]["usual_readings"]["status"] == "decided"
    assert written["settings"]["final_rule"]["status"] == "decided"
    # output paths are recorded relative to --out, and no absolute path enters the manifest
    for path, digest in written["outputs_sha256"].items():
        assert not Path(path).is_absolute() and l8.sha(out / path) == digest
    assert str(tmp_path) not in paths["manifest"].read_text()
    assert m["counts"]["by_status"] == {"resolved": 3} and m["counts"]["multi_site"] == 1
    labels = pd.read_parquet(paths["labels"])
    assert list(labels["country_code"]) == ["KR", "US", "BE"]
    assert list(labels["multi_site"]) == [False, False, True] and labels["sites"][2] == "CH|BE"
    multi = pd.read_csv(paths["multi_site"])
    assert list(multi["unit_id"]) == ["u3"] and "unit_text" not in multi.columns
    # unit-publication pairs count network-series publications only (pmid 3 is not one)
    counts = pd.read_csv(paths["status"])
    assert counts["unit_publication_pairs"].sum() == 2
    l8.run("text_only", out, None, "country_code", dry_run=True)    # a dry run may repeat


@pytest.mark.needs_git_head
def test_final_stage_dry_run_records_the_registry(tmp_path, monkeypatch):
    l8 = load_script()
    _fake_inputs(tmp_path, monkeypatch, l8)
    inst = tmp_path / "inst.parquet"
    pd.DataFrame({"unit_id": ["u1", "u2"], "country_code": ["JP", "US"]}).to_parquet(inst)
    out = tmp_path / "dry"
    m = l8.run("final", out, inst, "country_code", dry_run=True)
    assert m["inputs_sha256"]["<outside the project>/inst.parquet"] == l8.sha(inst)
    assert m["registry_column"] == "country_code" and m["counts"]["conflicts"] == 1
    paths = l8.targets("final", out)
    conflicts = pd.read_csv(paths["conflicts"])
    assert list(conflicts["unit_id"]) == ["u1"] and conflicts["registry_country"][0] == "JP"
    assert conflicts["country_code"][0] == "KR"                     # the text's country kept
    with pytest.raises(SystemExit, match="needs --institutions"):
        l8.run("final", out, None, "country_code", dry_run=True)


def test_production_run_refuses_a_dirty_tree_and_a_second_write(tmp_path, monkeypatch):
    l8 = load_script()
    _fake_inputs(tmp_path, monkeypatch, l8)
    base = tmp_path / "project"
    monkeypatch.setattr(l8, "tree_dirty", lambda: True)
    with pytest.raises(SystemExit, match="Commit everything"):
        l8.run("text_only", base, None, "country_code", dry_run=False)
    assert not base.exists()                                        # nothing written
    monkeypatch.setattr(l8, "tree_dirty", lambda: False)
    monkeypatch.setattr(l8, "head_commit", lambda: "0" * 40)
    m = l8.run("text_only", base, None, "country_code", dry_run=False)
    assert m["dry_run"] is False and m["commit"] == "0" * 40
    paths = l8.targets("text_only", base)
    assert all(p.exists() for p in paths.values())
    with pytest.raises(SystemExit, match="written once"):
        l8.run("text_only", base, None, "country_code", dry_run=False)
    # a .partial left by a stopped run also counts as written
    other = l8.targets("final", base)
    other["report"].parent.mkdir(parents=True, exist_ok=True)
    l8.partial(other["report"]).write_text("x")
    inst = tmp_path / "inst.parquet"
    pd.DataFrame({"unit_id": ["u1"], "country_code": ["KR"]}).to_parquet(inst)
    with pytest.raises(SystemExit, match="written once"):
        l8.run("final", base, inst, "country_code", dry_run=False)
    # a production registry table must be a project file
    l8.partial(other["report"]).unlink()
    with pytest.raises(SystemExit, match="project file"):
        l8.run("final", base, inst, "country_code", dry_run=False)


def test_cli_guards(tmp_path):
    l8 = load_script()
    with pytest.raises(SystemExit, match="go together"):
        l8.main(["--stage", "text_only", "--dry-run"])
    # a dry run never writes inside the project: data, outputs, frozen folders or code
    for inside in ("outputs_v2/x", "data/x", "outputs/x", "Reports/x", "_github_publish/x",
                   "src/x", "scripts/x", "config/x", "."):
        with pytest.raises(SystemExit, match="outside the project"):
            l8.main(["--stage", "text_only", "--dry-run", "--out", str(ROOT / inside)])
    with pytest.raises(SystemExit, match="final stage"):
        l8.main(["--stage", "text_only", "--institutions", str(tmp_path / "x.parquet"),
                 "--dry-run", "--out", str(tmp_path)])
