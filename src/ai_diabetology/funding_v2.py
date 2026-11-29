"""Plan step L9: the revised funder rule (US federal, non-US or international, no grant).

The submitted rule (`ai_diabetology.funding`, kept unchanged as the record) matched agency
abbreviations as fragments of longer words: "nci" inside "Council", "va" inside "Innovación",
"nsf" inside "NSFC", "nih" inside "NIHR" (docs/revision/FINDINGS.md: about 675 of the 2,939
publications it labeled US federally funded carry no US federal grant). This rule replaces it.

Reading PubMed's grant field (MEDLINE tag GR)
---------------------------------------------
MEDLINE writes each grant as "grant number/acronym/agency/country". The acronym appears only for
grants NLM curates (for example "R01 DK000001/DK/NIDDK NIH HHS/United States"); a publisher-
supplied grant reads "grant number/agency/" with the country left empty. The grant number can
itself hold slashes ("FS/ICRF/24/26101/BHF_/British Heart Foundation/United Kingdom", "N/A/...")
and so can a publisher's agency text ("Grant/Award Number"), so an entry is read from the right:
the last segment is the country, the one before it the agency, then (curated grants only) the
acronym, and the rest is the grant number.

MEDLINE wraps a long GR line at 81 characters, and Biopython's MEDLINE reader returns each
continuation line as its own list item (it joins continuation lines only for AD and MH). So
"BB/H003916/1/BB_/Biotechnology and Biological Sciences Research Council/United" is followed by
the item "Kingdom". `rejoin_lines` puts such lines back together: a line continues the entry
before it when that entry is incomplete (it neither ends with "/" nor with a known grant country
after its last "/") and the line was wrapped (the previous line plus the first word of this one
is longer than WRAP_WIDTH - WRAP_SLACK characters; the slack covers characters PubMed
transliterated after wrapping, such as `\\"O` for an umlaut).

The rule
--------
1. Whole words only. An acronym matches only as a whole token and in capitals (NIH, not NIHR or
   "nih" inside a word; NSF, not NSFC; NCI, not "Council"). A name matches only as a whole phrase,
   case-insensitive ("National Institutes of Health").
2. PubMed's grant country is used where present. "United States" corroborates a US agency; any
   other named country ("United Kingdom", "Canada", "Republic of Korea", ...) means the grant is
   not US federal, whatever words it holds. "International" and an empty country are treated as
   not recorded: PubMed used "International" for grants of many agencies, US NSF and ONR among
   them ("CNS-1645681/National Science Foundation/International").
3. The identity of each matched agency is checked, not only the words (NIH and not NIHR, NSF and
   not NSFC, and also):
   - a non-US country, nationality, province, state, region, continent or city in the same
     phrase rejects the match ("Swiss National Science Foundation", "National Science Foundation
     of China", "Korea National Institute of Health", "China CDC", "Africa CDC", "National Cancer
     Institute of Canada", "National Institute of Health, Islamabad", "Department of Health and
     Human Services, Tasmania"), also after the agency's own acronym in parentheses ("National
     Science Foundation (NSF) of Sri Lanka"). US place names that hold a foreign word are not
     foreign markers (New Mexico, New England, Jamaica Plain, Panama City, Lebanon NH);
   - a department name directly after a US state or a "State", "County" or "City" is a state or
     local agency ("North Carolina Department of Health and Human Services", "California
     Department of Veterans Affairs"), and a match inside a longer rejected match of the same
     agency is rejected with it ("Veterans Affairs" inside the latter);
   - a name followed by a parenthesized acronym that is not the agency's ("National Science
     Foundation (NSFC)", "Food and Drug Administration (TFDA)") is rejected, and an acronym in
     parentheses follows the name it abbreviates ("National Information Society Agency (NIA)" is
     not the National Institute on Aging);
   - a match inside the name of a US non-federal funder is rejected ("Foundation for the
     National Institutes of Health", "CDC Foundation");
   - ambiguous acronyms and generic department names count only with US corroboration in the
     same entry: the grant country "United States", a US marker ("U.S.", "USA", "United
     States"), or another accepted federal agency (WEAK patterns below). "VA" is not weak; it is
     rejected only as a postal "City, VA" (a place name, not an organizational word such as
     "Development", before the comma, and the end of the phrase, a ZIP code or "USA" after it) or
     before a ZIP code;
   - a grant number in a known non-US format rejects the US match (FOREIGN_GRANT_NUMBERS: the
     Korea National Institute of Health numbers yyyy-ERnnnn-nn, which PubMed mapped to "NIH HHS/
     United States" in at least one record).
4. Awards, not entries, are counted. PubMed often lists one NIH award twice: NLM's curated entry
   ("R01 DK132346/DK/NIDDK NIH HHS/United States") and the publisher's copy, whose agency text
   may be a division, a center or even another funder ("5R01DK132346/Division of Diabetes,
   Endocrinology, and Metabolic Diseases/", "HL151508/Foundation for the National Institutes of
   Health/"). Entries whose NIH-format grant numbers share an award identity (institute code
   and serial number, `award_keys`) are one award; an award is US federal if any of its entries
   is. Other grant numbers are not compared (exact duplicate entries count once in any case).
5. A publication is "US federal" if any of its awards is US federal (the submitted hierarchy);
   "non-US or international" if it has grants and none is US federal; and "no grant recorded in
   PubMed" if PubMed records no grant. The middle level holds every grant-bearing publication
   with no US federal grant: non-US funders, international funders, and US non-federal funders
   (foundations, societies, universities, companies, PCORI) alike. has_us_nonfederal flags the
   US non-federal ones the rule identifies (a listed US non-federal funder, or the grant country
   "United States" with no federal agency named); unlisted US funders with no grant country are
   not identified. `category_detail` splits "US federal" into "US federal only" and "US federal
   and other grants" (at least one other award with no US federal agency; `mixed_entries` gives
   the same flag counted by entries, before copies are merged). An entry that names a US federal
   and another funder in one free-text statement counts as US federal; it cannot be split
   reliably.
6. Not grants: the placeholder "etc." of old records, and an entry that only states that no
   funding was received ("The authors received no specific funding for this work.").

PCORI (the Patient-Centered Outcomes Research Institute) is a nonprofit corporation authorized by
Congress, not a federal agency, and is listed among the US non-federal funders, as are the
Foundation for the NIH and the CDC Foundation.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

RULE_VERSION = "l9-v2.1"

CATEGORY_US_FEDERAL = "US federal"
CATEGORY_OTHER = "non-US or international"
CATEGORY_NONE = "no grant recorded in PubMed"
CATEGORIES = (CATEGORY_US_FEDERAL, CATEGORY_OTHER, CATEGORY_NONE)

DETAIL_US_ONLY = "US federal only"
DETAIL_US_AND_OTHER = "US federal and other grants"
CATEGORY_DETAILS = (DETAIL_US_ONLY, DETAIL_US_AND_OTHER, CATEGORY_OTHER, CATEGORY_NONE)

WRAP_WIDTH = 81
WRAP_SLACK = 5

COUNTRY_US = "us"
COUNTRY_FOREIGN = "foreign"
COUNTRY_INTERNATIONAL = "international"
COUNTRY_NOT_RECORDED = "not recorded"

# --- place vocabularies ----------------------------------------------------------------------

US_COUNTRY_VALUES = ("United States", "United States of America", "USA", "U.S.", "U.S.A.", "US")

# Non-US countries, by the names funders and PubMed use. Names that are also common words,
# surnames or US states are left out (Georgia, Jordan, Chad, Niger, Guinea, Dominica, Mali).
FOREIGN_COUNTRIES = (
    "Afghanistan", "Albania", "Algeria", "Andorra", "Angola", "Argentina", "Armenia", "Australia",
    "Austria", "Azerbaijan", "Bahamas", "Bahrain", "Bangladesh", "Barbados", "Belarus", "Belgium",
    "Belize", "Benin", "Bhutan", "Bolivia", "Bosnia and Herzegovina", "Botswana", "Brazil",
    "Brunei", "Bulgaria", "Burkina Faso", "Burundi", "Cambodia", "Cameroon", "Canada",
    "Cape Verde", "Central African Republic", "Chile", "China", "Colombia", "Comoros", "Congo",
    "Costa Rica", "Croatia", "Cuba", "Cyprus", "Czech Republic", "Czechia", "Denmark",
    "Djibouti", "Dominican Republic", "Ecuador", "Egypt", "El Salvador", "England",
    "Equatorial Guinea", "Eritrea", "Estonia", "Eswatini", "Ethiopia", "Fiji", "Finland",
    "France", "Gabon", "Gambia", "Germany", "Ghana", "Greece", "Grenada", "Guatemala",
    "Guinea-Bissau", "Guyana", "Haiti", "Honduras", "Hong Kong", "Hungary", "Iceland", "India",
    "Indonesia", "Iran", "Iraq", "Ireland", "Israel", "Italy", "Ivory Coast", "Jamaica", "Japan",
    "Kazakhstan", "Kenya", "Korea", "Kosovo", "Kuwait", "Kyrgyzstan", "Laos", "Latvia", "Lebanon",
    "Lesotho", "Liberia", "Libya", "Liechtenstein", "Lithuania", "Luxembourg", "Macao", "Macau",
    "Madagascar", "Malawi", "Malaysia", "Maldives", "Malta", "Mauritania", "Mauritius", "Mexico",
    "Moldova", "Monaco", "Mongolia", "Montenegro", "Morocco", "Mozambique", "Myanmar", "Namibia",
    "Nepal", "Netherlands", "New Zealand", "Nicaragua", "Nigeria", "North Macedonia",
    "Northern Ireland", "Norway", "Oman", "Pakistan", "Palestine", "Panama", "Papua New Guinea",
    "Paraguay", "Peru", "Philippines", "Poland", "Portugal", "Qatar", "Republic of Korea",
    "Romania", "Russia", "Russian Federation", "Rwanda", "San Marino", "Saudi Arabia", "Scotland",
    "Senegal", "Serbia", "Seychelles", "Sierra Leone", "Singapore", "Slovakia", "Slovenia",
    "Somalia", "South Africa", "South Korea", "South Sudan", "Spain", "Sri Lanka", "Sudan",
    "Suriname", "Sweden", "Switzerland", "Syria", "Taiwan", "Tajikistan", "Tanzania", "Thailand",
    "Timor-Leste", "Trinidad and Tobago", "Tunisia", "Turkey", "Turkiye", "Türkiye",
    "Turkmenistan", "Uganda", "Ukraine", "United Arab Emirates", "United Kingdom", "Uruguay",
    "Uzbekistan", "Venezuela", "Viet Nam", "Vietnam", "Wales", "Yemen", "Zambia", "Zimbabwe",
)
FOREIGN_DEMONYMS = (
    "Algerian", "Argentine", "Argentinian", "Australian", "Austrian", "Bangladeshi", "Basque",
    "Belgian", "Bolivian", "Brazilian", "British", "Bulgarian", "Canadian", "Catalan", "Chilean",
    "Chinese", "Colombian", "Croatian", "Cuban", "Cypriot", "Czech", "Danish", "Dutch",
    "Ecuadorian", "Egyptian", "Emirati", "Estonian", "Ethiopian", "European", "Filipino",
    "Finnish", "Flemish", "French", "German", "Ghanaian", "Greek", "Hellenic", "Hungarian",
    "Icelandic", "Indonesian", "Iranian", "Irish", "Israeli", "Italian", "Japanese", "Jordanian",
    "Kazakh", "Kenyan", "Korean", "Kuwaiti", "Latvian", "Lebanese", "Lithuanian", "Malaysian",
    "Maltese", "Mexican", "Moroccan", "Nepalese", "Nigerian", "Nordic", "Norwegian", "Omani",
    "Pakistani", "Paraguayan", "Peruvian", "Philippine", "Polish", "Portuguese", "Qatari",
    "Romanian", "Russian", "Saudi", "Scottish", "Serbian", "Singaporean", "Slovak", "Slovenian",
    "South African", "Spanish", "Sri Lankan", "Swedish", "Swiss", "Taiwanese", "Thai",
    "Tunisian", "Turkish", "Ukrainian", "Uruguayan", "Venezuelan", "Vietnamese", "Welsh",
    "Victorian", "Tasmanian", "Queenslander",
)
# Non-US subnational places, continents and words that common funder names in this corpus
# carry. Continental demonyms are left out ("African American", "Asian American").
FOREIGN_REGIONS = (
    "Alberta", "Anhui", "Bavaria", "Beijing", "British Columbia", "Catalonia", "Chongqing",
    "Flanders", "Fujian", "Guangdong", "Guangxi", "Guangzhou", "Hebei", "Heilongjiang", "Henan",
    "Hubei", "Hunan", "Jiangsu", "Jiangxi", "Jilin", "Liaoning", "Ontario", "Quebec", "Québec",
    "Shaanxi", "Shandong", "Shanghai", "Shanxi", "Shenzhen", "Sichuan", "Tianjin", "Xinjiang",
    "Yunnan", "Zhejiang", "Province", "Provincial", "Municipal", "Municipality", "Prefecture",
    "Prefectural", "Autonomous Region",
    "Victoria", "Tasmania", "Queensland", "New South Wales", "Northern Territory",
    "Africa", "Asia", "Europe", "Latin America", "Middle East", "Scandinavia",
)
# Non-US cities where institutes with US-agency homonyms sit, and other large cities. Cities
# that share their name with a US place where federal research is done are left out (Athens,
# Moscow, Geneva, Vienna, Vancouver, Cambridge, Oxford, Alexandria, Dublin, Durham, Rome, ...).
FOREIGN_CITIES = (
    "Islamabad", "Karachi", "Lahore", "Rawalpindi", "Milan", "Milano", "Cairo", "Bangkok",
    "Seoul", "Cheongju", "Osong", "Tokyo", "Osaka", "Taipei", "Hanoi", "Ho Chi Minh City",
    "Dhaka", "Kathmandu", "Colombo", "Tehran", "Riyadh", "Jeddah", "Doha", "Dubai", "Abu Dhabi",
    "Nairobi", "Kampala", "Lagos", "Accra", "Addis Ababa", "Johannesburg", "Cape Town",
    "Pretoria", "Durban", "Bogotá", "Bogota", "Lima", "Santiago de Chile", "Buenos Aires",
    "São Paulo", "Sao Paulo", "Rio de Janeiro", "Havana", "Caracas", "Quito", "Lisbon", "Lisboa",
    "Madrid", "Barcelona", "Amsterdam", "Copenhagen", "Stockholm", "Oslo", "Helsinki", "Zurich",
    "Zürich", "Munich", "München", "Warsaw", "Prague", "Budapest", "Ankara", "Istanbul",
    "Toronto", "Montreal", "Montréal", "Ottawa", "Sydney", "Brisbane", "Adelaide", "Auckland",
    "Kuala Lumpur", "Jakarta", "Manila", "New Delhi", "Delhi", "Mumbai", "Chennai", "Kolkata",
    "Bangalore", "Bengaluru", "Hyderabad",
)
# US place names that hold a foreign country or region name; they are not foreign markers.
US_PLACE_EXCEPTIONS = (
    r"New Mexico", r"New England", r"Jamaica Plain", r"Panama City", r"West Lebanon",
    r"Lebanon(?=,?\s+(?:NH|N\.H\.|New Hampshire|PA|Pennsylvania|OH|Ohio|TN|Tennessee|OR|Oregon"
    r"|MO|Missouri|IN|Indiana|KY|Kentucky|IL|Illinois|KS|Kansas|VA|Virginia|CT|Connecticut)"
    r"(?![A-Za-z]))",
    r"Victoria(?=,?\s+(?:TX|Texas)(?![A-Za-z]))",
)
FOREIGN_ABBREVIATIONS = ("UK", "U.K.", "EU", "PRC", "P.R.C.", "ROC", "R.O.C.")
US_STATES = (
    "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut",
    "Delaware", "Florida", "Georgia", "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa", "Kansas",
    "Kentucky", "Louisiana", "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota",
    "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada", "New Hampshire", "New Jersey",
    "New Mexico", "New York", "North Carolina", "North Dakota", "Ohio", "Oklahoma", "Oregon",
    "Pennsylvania", "Rhode Island", "South Carolina", "South Dakota", "Tennessee", "Texas", "Utah",
    "Vermont", "Virginia", "Washington", "West Virginia", "Wisconsin", "Wyoming", "State",
    "County", "City",
)

# Values after the last "/" that end a complete GR entry (PubMed's grant country field).
GRANT_COUNTRY_VALUES = frozenset({"International", *US_COUNTRY_VALUES, *FOREIGN_COUNTRIES})


def _alternation(words: Iterable[str]) -> str:
    return "|".join(re.escape(w) for w in sorted(set(words), key=len, reverse=True))


_EDGE_L = r"(?<![A-Za-z0-9])"
_EDGE_R = r"(?![A-Za-z0-9])"
_FOREIGN_WORDS = FOREIGN_COUNTRIES + FOREIGN_DEMONYMS + FOREIGN_REGIONS + FOREIGN_CITIES
_FOREIGN_RX = re.compile(
    rf"{_EDGE_L}(?:(?i:{_alternation(_FOREIGN_WORDS)})"
    rf"|{_alternation(FOREIGN_ABBREVIATIONS)}){_EDGE_R}"
)
_US_PLACE_RX = re.compile(rf"{_EDGE_L}(?:{'|'.join(US_PLACE_EXCEPTIONS)}){_EDGE_R}")
_US_MARKER_RX = re.compile(
    rf"{_EDGE_L}(?:U\.S\.A\.|U\.S\.|USA|US|(?i:united states(?: of america)?)){_EDGE_R}"
)
_US_STATE_RX = re.compile(rf"{_EDGE_L}(?:{_alternation(US_STATES)}){_EDGE_R}")
# a US state (or "State", "County", "City") that ends the phrase before a department's name
_US_STATE_END_RX = re.compile(rf"{_EDGE_L}(?:{_alternation(US_STATES)})(?:'s)?\s*$")
_DEPARTMENT_RX = re.compile(r"(?i)dep(?:artmen)?t\b")
_US_MARKER_TOKENS = frozenset({"US", "U.S.", "USA", "U.S.A."})


def _mask_us_places(text: str) -> str:
    """The text with US place names that hold a foreign word blanked out (same length)."""
    return _US_PLACE_RX.sub(lambda m: " " * len(m.group(0)), text)

# --- the agency list -------------------------------------------------------------------------


@dataclass(frozen=True)
class Agency:
    """One US federal agency or unit: names are case-insensitive regex phrases (spaces match
    ", " or any whitespace, "and" also matches "&"); acronyms are case-sensitive whole tokens.
    weak_* patterns count only with US corroboration in the same entry."""

    key: str
    name: str
    department: str
    level: int  # 1 department, 2 agency or operating division, 3 institute, center or branch
    names: tuple[str, ...] = ()
    acronyms: tuple[str, ...] = ()
    weak_names: tuple[str, ...] = ()
    weak_acronyms: tuple[str, ...] = ()
    not_followed_by: str = ""


_NIH_NAME_TAIL = (
    r"(?!,?\s+(?-i:(?:and\s+(?:Medical|Welfare|Family|Nutrition|Social|Care|Clinical)"
    r"|Sciences?|Research|Data|Policy|Promotion|Protection|Statistics|Technology|Innovation"
    r"|Services?|Care|Doutor)\b))"
)


def _nih(key: str, name: str, names: Sequence[str], acronyms: Sequence[str] = (), **kw) -> Agency:
    return Agency(key, name, "HHS", 3, tuple(names), tuple(acronyms), **kw)


def _hhs(key: str, name: str, names: Sequence[str], acronyms: Sequence[str] = (), **kw) -> Agency:
    return Agency(key, name, "HHS", 2, tuple(names), tuple(acronyms), **kw)


US_FEDERAL_AGENCIES: tuple[Agency, ...] = (
    # Department of Health and Human Services
    Agency(
        "HHS", "Department of Health and Human Services", "HHS", 1,
        names=(r"Department of Health and Human Services", r"Dept\.? of Health and Human Services"),
        acronyms=("HHS", "DHHS"),
    ),
    _hhs(
        "NIH", "National Institutes of Health",
        names=(r"National Institutes? of Health",),
        acronyms=("NIH",),
        not_followed_by=_NIH_NAME_TAIL,
    ),
    _nih("OD", "NIH Office of the Director",
         names=(r"NIH Office of the Director", r"Office of the Director,? (?:NIH|National "
                r"Institutes of Health)"),
         weak_acronyms=("OD",)),
    _nih("NIDDK", "National Institute of Diabetes and Digestive and Kidney Diseases",
         names=(r"National Institute of Diabetes and Digestive and Kidney (?:Diseases?|Disorders)",
                r"National Institute of Arthritis,? Diabetes,? and Digestive and Kidney Diseases"),
         acronyms=("NIDDK", "NIADDK")),
    _nih("NHLBI", "National Heart, Lung, and Blood Institute",
         names=(r"National Heart Lung and Blood Institute",), acronyms=("NHLBI",)),
    _nih("NCI", "National Cancer Institute", names=(r"National Cancer Institute",),
         acronyms=("NCI",)),
    _nih("NIA", "National Institute on Aging", names=(r"National Institutes? (?:on|of) Aging",),
         weak_acronyms=("NIA",)),
    _nih("NIBIB", "National Institute of Biomedical Imaging and Bioengineering",
         names=(r"National Institute of Biomedical Imaging and Bioengineering",),
         acronyms=("NIBIB",)),
    _nih("NLM", "National Library of Medicine",
         names=(r"National Library of Medicine", r"National Center for Biotechnology Information"),
         acronyms=("NLM", "NCBI")),
    _nih("NIMH", "National Institute of Mental Health",
         names=(r"National Institute of Mental Health",), acronyms=("NIMH",)),
    _nih("NINDS", "National Institute of Neurological Disorders and Stroke",
         names=(r"National Institute of Neurological Disorders and Stroke",),
         acronyms=("NINDS",)),
    _nih("NIAID", "National Institute of Allergy and Infectious Diseases",
         names=(r"National Institute of Allergy and Infectious Diseases",), acronyms=("NIAID",)),
    _nih("NICHD", "Eunice Kennedy Shriver National Institute of Child Health and Human Development",
         names=(r"National Institute of Child Health and Human Development",),
         acronyms=("NICHD", "NICHHD")),
    _nih("NIGMS", "National Institute of General Medical Sciences",
         names=(r"National Institute of General Medical Sciences",), acronyms=("NIGMS",)),
    _nih("NCATS", "National Center for Advancing Translational Sciences",
         names=(r"National Center for Advancing Translational Sciences?",), acronyms=("NCATS",)),
    _nih("NIMHD", "National Institute on Minority Health and Health Disparities",
         names=(r"National Institute on Minority Health and Health Disparities",
                r"National Center on Minority Health and Health Disparities"),
         acronyms=("NIMHD", "NCMHD")),
    _nih("NINR", "National Institute of Nursing Research",
         names=(r"National Institute of Nursing Research",), acronyms=("NINR",)),
    _nih("NIEHS", "National Institute of Environmental Health Sciences",
         names=(r"National Institute of Environmental Health Sciences",), acronyms=("NIEHS",)),
    _nih("NIDA", "National Institute on Drug Abuse", names=(r"National Institute on Drug Abuse",),
         acronyms=("NIDA",)),
    _nih("NIAAA", "National Institute on Alcohol Abuse and Alcoholism",
         names=(r"National Institute on Alcohol Abuse and Alcoholism",), acronyms=("NIAAA",)),
    _nih("NEI", "National Eye Institute", names=(r"National Eye Institute",), acronyms=("NEI",)),
    _nih("NIDCR", "National Institute of Dental and Craniofacial Research",
         names=(r"National Institute of Dental and Craniofacial Research",
                r"National Institute of Dental Research"),
         acronyms=("NIDCR",)),
    _nih("NIAMS", "National Institute of Arthritis and Musculoskeletal and Skin Diseases",
         names=(r"National Institute of Arthritis and Musculoskeletal and Skin Diseases",),
         acronyms=("NIAMS",)),
    _nih("NHGRI", "National Human Genome Research Institute",
         names=(r"National Human Genome Research Institute",), acronyms=("NHGRI",)),
    _nih("NIDCD", "National Institute on Deafness and Other Communication Disorders",
         names=(r"National Institute on Deafness and Other Communication Disorders",),
         acronyms=("NIDCD",)),
    _nih("FIC", "Fogarty International Center", names=(r"Fogarty International Center",),
         weak_acronyms=("FIC",)),
    _nih("NCCIH", "National Center for Complementary and Integrative Health",
         names=(r"National Center for Complementary and Integrative Health",
                r"National Center for Complementary and Alternative Medicine"),
         acronyms=("NCCIH", "NCCAM")),
    _nih("NCRR", "National Center for Research Resources (abolished 2011)",
         names=(r"National Center for Research Resources",), acronyms=("NCRR",)),
    _hhs("CDC", "Centers for Disease Control and Prevention",
         names=(r"Centers for Disease Control(?: and Prevention)?",), acronyms=("CDC",)),
    Agency("NIOSH", "National Institute for Occupational Safety and Health", "HHS", 3,
           names=(r"National Institute for Occupational Safety and Health",),
           acronyms=("NIOSH",)),
    Agency("NCHS", "National Center for Health Statistics", "HHS", 3,
           names=(r"National Center for Health Statistics",), acronyms=("NCHS",)),
    _hhs("FDA", "Food and Drug Administration", names=(r"Food and Drug Administration",),
         acronyms=("FDA",)),
    _hhs("AHRQ", "Agency for Healthcare Research and Quality",
         names=(r"Agency for Healthcare Research and Quality",
                r"Agency for Health Care Policy and Research"),
         acronyms=("AHRQ", "AHCPR")),
    _hhs("HRSA", "Health Resources and Services Administration",
         names=(r"Health Resources and Services Administration",), acronyms=("HRSA",)),
    _hhs("CMS", "Centers for Medicare and Medicaid Services",
         names=(r"Centers for Medicare and Medicaid Services",
                r"Center for Medicare and Medicaid Innovation"),
         weak_acronyms=("CMS",)),
    _hhs("SAMHSA", "Substance Abuse and Mental Health Services Administration",
         names=(r"Substance Abuse and Mental Health Services Administration",),
         acronyms=("SAMHSA",)),
    _hhs("ACL", "Administration for Community Living",
         names=(r"Administration for Community Living",
                r"National Institute on Disability,? Independent Living,? and Rehabilitation "
                r"Research"),
         acronyms=("NIDILRR",), weak_acronyms=("ACL",)),
    _hhs("IHS", "Indian Health Service", names=(r"Indian Health Service",),
         weak_acronyms=("IHS",)),
    _hhs("ARPA-H", "Advanced Research Projects Agency for Health",
         names=(r"Advanced Research Projects Agency for Health",), acronyms=("ARPA-H",)),
    _hhs("BARDA", "Biomedical Advanced Research and Development Authority",
         names=(r"Biomedical Advanced Research and Development Authority",),
         acronyms=("BARDA",)),
    _hhs("PHS", "US Public Health Service", weak_names=(r"Public Health Service",),
         weak_acronyms=("PHS",), names=()),
    _hhs("OASH", "Office of the Assistant Secretary for Health",
         names=(r"Office of the Assistant Secretary for Health",
                r"Office of the Assistant Secretary for Planning and Evaluation"),
         acronyms=("OASH", "ASPE")),
    _hhs("ONC", "Office of the National Coordinator for Health Information Technology",
         names=(r"Office of the National Coordinator for Health Information Technology",),
         weak_acronyms=("ONC",)),
    # Department of Veterans Affairs. "VA" is checked for a postal "City, VA" instead.
    Agency("VA", "Department of Veterans Affairs", "VA", 2,
           names=(r"Department of Veterans Affairs", r"Veterans Affairs",
                  r"Veterans Health Administration"),
           acronyms=("VA", "VHA", "BLRD", "CSRD", "HSRD", "HSR&D", "RR&D")),
    # National Science Foundation (independent agency)
    Agency("NSF", "National Science Foundation", "NSF", 2,
           names=(r"National Science Foundation",), acronyms=("NSF",)),
    # Department of Defense and its branches
    Agency("DoD", "Department of Defense", "DoD", 1,
           names=(r"Department of Defense", r"Congressionally Directed Medical Research Programs?",
                  r"Defense Health Agency", r"Defense Health Program",
                  r"Defense Threat Reduction Agency", r"Uniformed Services University"),
           acronyms=("DoD", "DOD", "CDMRP", "DTRA", "USUHS")),
    Agency("Army", "US Army", "DoD", 2,
           names=(r"U\.?S\.? Army", r"United States Army", r"Army Research Office",
                  r"Army Research Laboratory",
                  r"Army Medical Research and (?:Materiel|Development) Command",
                  r"Telemedicine and Advanced Technology Research Center"),
           acronyms=("USAMRMC", "USAMRDC", "TATRC")),
    Agency("Navy", "US Navy", "DoD", 2,
           names=(r"Office of Naval Research", r"Naval Research Laboratory", r"U\.?S\.? Navy",
                  r"United States Navy", r"Naval Medical Research (?:Center|Command|Unit)"),
           acronyms=("ONR",)),
    Agency("Air Force", "US Air Force", "DoD", 2,
           names=(r"Air Force Office of Scientific Research", r"Air Force Research Laboratory",
                  r"U\.?S\.? Air Force", r"United States Air Force"),
           acronyms=("AFOSR", "AFRL")),
    Agency("DARPA", "Defense Advanced Research Projects Agency", "DoD", 2,
           names=(r"Defense Advanced Research Projects Agency",), acronyms=("DARPA",)),
    # Department of Energy
    Agency("DOE", "Department of Energy", "DOE", 1, weak_names=(r"Department of Energy",),
           weak_acronyms=("DOE",)),
    Agency("ARPA-E", "Advanced Research Projects Agency-Energy", "DOE", 2,
           names=(r"Advanced Research Projects Agency(?:\s*-\s*|\s+)Energy",),
           acronyms=("ARPA-E",)),
    # NASA (independent agency)
    Agency("NASA", "National Aeronautics and Space Administration", "NASA", 2,
           names=(r"National Aeronautics and Space Administration",), acronyms=("NASA",)),
    # Department of Agriculture
    Agency("USDA", "Department of Agriculture", "USDA", 1,
           weak_names=(r"Department of Agriculture",), acronyms=("USDA",)),
    Agency("NIFA", "National Institute of Food and Agriculture", "USDA", 2,
           names=(r"National Institute of Food and Agriculture",), acronyms=("NIFA",),
           weak_names=(r"Agricultural Research Service",)),
    # Further federal funders of health and computing research (not in the plan's list; added
    # so that their grants are not counted as non-US)
    Agency("EPA", "Environmental Protection Agency", "EPA", 2,
           weak_names=(r"Environmental Protection Agency",), weak_acronyms=("EPA",)),
    Agency("NIST", "National Institute of Standards and Technology", "DOC", 2,
           names=(r"National Institute of Standards and Technology",), acronyms=("NIST",)),
    Agency("NOAA", "National Oceanic and Atmospheric Administration", "DOC", 2,
           names=(r"National Oceanic and Atmospheric Administration",), acronyms=("NOAA",)),
    Agency("DHS", "Department of Homeland Security", "DHS", 1,
           names=(r"Department of Homeland Security",), weak_acronyms=("DHS",)),
    Agency("ED", "Department of Education", "ED", 1,
           weak_names=(r"Department of Education", r"Institute of Education Sciences"),
           weak_acronyms=("IES",)),
    Agency("USAID", "US Agency for International Development", "USAID", 2,
           names=(r"(?:United States|U\.?S\.?) Agency for International Development",),
           acronyms=("USAID",)),
    Agency("IARPA", "Intelligence Advanced Research Projects Activity", "ODNI", 2,
           names=(r"Intelligence Advanced Research Projects Activity",), acronyms=("IARPA",)),
)

# US funders that are not federal agencies. Never US federal; a federal match inside one of
# these names is rejected (FNIH holds "National Institutes of Health", the CDC Foundation "CDC").
US_NONFEDERAL_FUNDERS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("PCORI", "Patient-Centered Outcomes Research Institute (nonprofit, authorized by Congress)",
     (r"Patient(?:-|\s+)Centered Outcomes Research Institute",), ("PCORI",)),
    ("FNIH", "Foundation for the National Institutes of Health (nonprofit)",
     (r"Foundation for the National Institutes of Health", r"Foundation for (?:the )?NIH"),
     ("FNIH",)),
    ("CDC Foundation", "CDC Foundation (nonprofit)",
     (r"CDC Foundation", r"Centers for Disease Control and Prevention Foundation"), ()),
    ("HHMI", "Howard Hughes Medical Institute", (r"Howard Hughes Medical Institute",), ("HHMI",)),
    ("ADA", "American Diabetes Association", (r"American Diabetes Association",), ()),
    ("AHA", "American Heart Association", (r"American Heart Association",), ()),
    ("JDRF", "JDRF (Breakthrough T1D)",
     (r"Juvenile Diabetes Research Foundation", r"Breakthrough T1D"), ("JDRF",)),
    ("Helmsley", "Leona M. and Harry B. Helmsley Charitable Trust",
     (r"Helmsley Charitable Trust",), ()),
    ("RWJF", "Robert Wood Johnson Foundation", (r"Robert Wood Johnson Foundation",), ()),
    ("Gates", "Bill & Melinda Gates Foundation", (r"Gates Foundation",), ()),
    ("CZI", "Chan Zuckerberg Initiative", (r"Chan Zuckerberg Initiative",), ()),
    ("Simons", "Simons Foundation", (r"Simons Foundation",), ()),
    ("Doris Duke", "Doris Duke Charitable Foundation", (r"Doris Duke Charitable Foundation",),
     ()),
    ("Alzheimer's Association", "Alzheimer's Association", (r"Alzheimer'?s Association",), ()),
)

# Grant-number formats of non-US funders that PubMed has filed under a US agency.
FOREIGN_GRANT_NUMBERS: tuple[tuple[str, str], ...] = (
    ("korea_nih_number", r"(?<![0-9])(?:19|20)\d{2}-ER\d{4}-\d{2}(?![0-9])"),
)

_PLACEHOLDERS = frozenset({"etc.", "etc"})
_NO_FUNDING_RX = re.compile(
    r"(?i)\b(?:received|receive|had|have|has|declare[sd]?)\s+no\s+(?:specific\s+|external\s+|"
    r"financial\s+|particular\s+)*(?:funding|grants?|financial support)\b"
    r"|\bno\s+(?:specific\s+|external\s+)?funding\s+was\s+received\b"
    r"|\bdid\s+not\s+receive\s+any\s+(?:specific\s+)?(?:funding|grants?)\b"
)


def _phrase(fragment: str) -> str:
    """A name fragment as a regex: a space matches ", " or any whitespace, "and" also "&"."""
    out = re.sub(r"(?<![\\?])\band\b", "(?:and|&)", fragment)
    return out.replace(" ", r",?\s+")


@dataclass(frozen=True)
class _Pattern:
    key: str
    kind: str  # "name" or "acronym"
    weak: bool
    rx: re.Pattern[str]


def _compile_agency(a: Agency) -> list[_Pattern]:
    out: list[_Pattern] = []
    for weak, frags in ((False, a.names), (True, a.weak_names)):
        for f in frags:
            rx = re.compile(rf"(?i){_EDGE_L}(?:{_phrase(f)}){a.not_followed_by}{_EDGE_R}")
            out.append(_Pattern(a.key, "name", weak, rx))
    for weak, acrs in ((False, a.acronyms), (True, a.weak_acronyms)):
        for s in acrs:
            out.append(_Pattern(a.key, "acronym", weak, re.compile(rf"{_EDGE_L}{re.escape(s)}"
                                                                     rf"{_EDGE_R}")))
    return out


_AGENCIES = {a.key: a for a in US_FEDERAL_AGENCIES}
if len(_AGENCIES) != len(US_FEDERAL_AGENCIES):
    raise RuntimeError("Two agencies share a key.")
_PATTERNS = [p for a in US_FEDERAL_AGENCIES for p in _compile_agency(a)]
_FEDERAL_ACRONYMS = frozenset(
    s for a in US_FEDERAL_AGENCIES for s in (*a.acronyms, *a.weak_acronyms)
)
_NONFEDERAL = [
    (key, re.compile(rf"(?i){_EDGE_L}(?:{_phrase(f)}){_EDGE_R}"))
    for key, _, names, _ in US_NONFEDERAL_FUNDERS
    for f in names
] + [
    (key, re.compile(rf"{_EDGE_L}{re.escape(s)}{_EDGE_R}"))
    for key, _, _, acrs in US_NONFEDERAL_FUNDERS
    for s in acrs
]
_FOREIGN_NUMBERS = [(k, re.compile(rx)) for k, rx in FOREIGN_GRANT_NUMBERS]

# NIH grant numbers: an activity code (R01, K23, U01, P30, T32, UL1, KL2, DP2, OT2, ...) and an
# NIH institute code (DK, HL, ...) and serial number, or the institute code and a six-digit
# serial (not after a hyphen: "RS-2023-NR077178" is a Korean number). Not used by the rule (an
# agency must be named); flagged so that entries whose number looks like an NIH award but whose
# text names no federal agency can be reviewed or counted in a sensitivity analysis
# ("UL1TR002366/Foundation for the National Institutes of Health").
NIH_IC_CODES = (
    "AA", "AG", "AI", "AR", "AT", "CA", "DA", "DC", "DE", "DK", "EB", "ES", "EY", "GM", "HD", "HG",
    "HL", "LM", "MD", "MH", "NR", "NS", "OD", "RR", "TR", "TW",
)
NIH_NUMBER_FORMAT = (
    r"(?<![A-Za-z0-9])(?:(?:[1-9]\s?)?(?:[A-Z]\d{2}|DP[1-5]|UL1|KL2|OT[1-3]|U2C|UC[2-7]|UG[13]"
    rf"|UH[23]|UM[12]|RF1|RL[1-9])\s?-?\s?(?:{'|'.join(NIH_IC_CODES)})\s?-?\s?\d{{5,6}}"
    rf"|(?<![A-Za-z0-9-])(?:{'|'.join(NIH_IC_CODES)})\d{{6}})(?![0-9])"
)
_NIH_NUMBER_RX = re.compile(NIH_NUMBER_FORMAT)
# The award identity inside an NIH-format number: institute code and serial number
# ("5R01DK132346", "R01 DK132346-04" and "DK132346" are all DK132346).
AWARD_KEY_FORMAT = rf"({'|'.join(NIH_IC_CODES)})\s?-?\s?(\d{{5,6}})(?![0-9])"
_AWARD_KEY_RX = re.compile(AWARD_KEY_FORMAT)


def award_keys(text: str) -> tuple[str, ...]:
    """The NIH award identities (institute code and six-digit serial) of an entry's NIH-format
    grant numbers, sorted."""
    keys = set()
    for m in _NIH_NUMBER_RX.finditer(normalize_text(text)):
        k = _AWARD_KEY_RX.search(m.group(0))
        if k:
            keys.add(f"{k.group(1)}{int(k.group(2)):06d}")
    return tuple(sorted(keys))

# --- reading the grant field -----------------------------------------------------------------


def normalize_text(text: Any) -> str:
    """HTML entities decoded (PubMed's text has "&amp;"), whitespace collapsed."""
    return re.sub(r"\s+", " ", html.unescape(str(text or ""))).strip()


def _complete(entry: str) -> bool:
    if entry.endswith("/"):
        return True
    return "/" in entry and entry.rsplit("/", 1)[1].strip() in GRANT_COUNTRY_VALUES


@dataclass(frozen=True)
class JoinedEntry:
    text: str
    n_lines: int


def rejoin_lines(lines: Sequence[Any]) -> list[JoinedEntry]:
    """The GR list as PubMed's records hold it, with wrapped continuation lines joined back
    (module docstring). Empty lines are dropped."""
    out: list[JoinedEntry] = []
    cur: str | None = None
    n = 0
    prev = ""
    for raw in lines:
        line = re.sub(r"\s+", " ", str(raw or "")).strip()
        if not line:
            continue
        first = line.split(" ", 1)[0]
        wrapped = len(prev) + 1 + len(first) > WRAP_WIDTH - WRAP_SLACK
        if cur is not None and not _complete(cur) and wrapped:
            cur, n = f"{cur} {line}", n + 1
        else:
            if cur is not None:
                out.append(JoinedEntry(cur, n))
            cur, n = line, 1
        prev = line
    if cur is not None:
        out.append(JoinedEntry(cur, n))
    return out


def gr_lines(record: dict[str, Any]) -> list[str]:
    value = record.get("GR")
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [str(v) for v in value if str(v).strip()]
    return []


@dataclass(frozen=True)
class ParsedEntry:
    grant_id: str
    acronym: str
    agency: str
    country: str
    complete: bool
    body: str  # the entry without its country segment, normalized: the text that is matched


def country_class(country: str) -> str:
    c = country.strip()
    if not c:
        return COUNTRY_NOT_RECORDED
    if c in US_COUNTRY_VALUES:
        return COUNTRY_US
    if c == "International":
        return COUNTRY_INTERNATIONAL
    return COUNTRY_FOREIGN


def parse_entry(text: str) -> ParsedEntry:
    """Read one joined GR entry from the right (module docstring)."""
    t = normalize_text(text)
    segs = t.split("/")
    complete = _complete(t)
    if complete:
        country, body = segs[-1].strip(), segs[:-1]
    else:
        country, body = "", segs
    agency = body[-1].strip() if body else ""
    rest = [s.strip() for s in body[:-1]]
    acronym = ""
    if country and rest and re.fullmatch(r"[A-Z][A-Za-z]{1,5}_?", rest[-1]):
        acronym = rest.pop()
    return ParsedEntry(
        grant_id="/".join(rest).strip(),
        acronym=acronym,
        agency=agency,
        country=country,
        complete=complete,
        body="/".join(body).strip(),
    )


# --- the identity checks ---------------------------------------------------------------------

_LEFT_BOUNDARY = re.compile(r"[;|/()\[\],]|\band\b")
_RIGHT_BOUNDARY = re.compile(r"[;|/()\[\],]|\band\b")
_RIGHT_TIGHT = re.compile(
    r"^\s*(?:\([^()]*\)\s*)?(?:,\s*(?:[A-Z][\w.'’-]*\s+){0,2}?(?:[A-Z][\w.'’-]*,\s*)?|\s*[-–]\s*"
    r"|\s*\(\s*)"
)
_PAREN_AFTER = re.compile(r"^\s*\(\s*([^()]{1,30}?)\s*\)")
_PAREN_GROUP = re.compile(r"\s*\([^()]{0,40}\)")
_ACRONYM_TOKEN = re.compile(r"[A-Z][A-Za-z&.\-]{1,9}")
# A postal "City, VA": a place name before the comma (not an organizational word, so that
# "Research and Development, VA" stays Veterans Affairs), and after "VA" the end of the phrase,
# a ZIP code or "USA".
POSTAL_ORGANIZATIONAL_WORDS = (
    "Administration", "Affairs", "Award", "Awards", "Branch", "Care", "Center", "Centre",
    "Department", "Development", "Division", "Fellowship", "Foundation", "Funding", "Grant",
    "Grants", "Health", "Healthcare", "Hospital", "Initiative", "Innovation", "Institute",
    "Laboratory", "Medicine", "Merit", "Network", "Office", "Program", "Programme",
    "Rehabilitation", "Research", "Review", "Science", "Sciences", "Service", "Services",
    "Support", "System", "Training", "Veterans",
)
_POSTAL_BEFORE = re.compile(r"(?<![A-Za-z])([A-Z][a-z][A-Za-z.'’-]*),\s*$")
_POSTAL_AFTER = re.compile(
    r"\s*(?:\d{5}(?:-\d{4})?(?![0-9])|,?\s*(?:USA|U\.S\.A\.|United States)(?![A-Za-z])"
    r"|[/;)|]|$)"
)
_ZIP_AFTER = re.compile(r"\s*\d{5}(?![0-9])")


def _left_phrase(text: str, start: int) -> str:
    left = text[max(0, start - 80) : start]
    cut = 0
    for m in _LEFT_BOUNDARY.finditer(left):
        cut = m.end()
    return left[cut:]


def _right_phrase(text: str, end: int) -> str:
    right = text[end : end + 80]
    m = _RIGHT_BOUNDARY.search(right)
    return right[: m.start()] if m else right


def _foreign_after(text: str, end: int) -> str | None:
    """A foreign marker attached to the end of a match: in the rest of its phrase, or right
    after a connector (", City, ", "-", "(")."""
    rest = _right_phrase(text, end)
    m = _FOREIGN_RX.search(rest)
    if m:
        return m.group(0)
    right = text[end : end + 80]
    # the agency's own acronym in parentheses, then the rest of the phrase ("National Science
    # Foundation (NSF) of Sri Lanka")
    p = _PAREN_GROUP.match(right)
    if p:
        m = _FOREIGN_RX.search(_right_phrase(text, end + p.end()))
        if m:
            return m.group(0)
    c = _RIGHT_TIGHT.match(right)
    if c and c.end() > 0:
        m = _FOREIGN_RX.match(right, c.end())
        if m:
            return m.group(0)
    return None


def _paren_open(text: str, start: int) -> int | None:
    """Index of the "(" that encloses position start, if any (within 60 characters)."""
    seg = text[max(0, start - 60) : start]
    i = seg.rfind("(")
    if i < 0 or ")" in seg[i:]:
        return None
    return max(0, start - 60) + i


@dataclass
class _Hit:
    key: str
    kind: str
    weak: bool
    start: int
    end: int
    text: str
    status: str = ""  # "" until checked, then "accepted" or the reason for rejection


def _nonfederal_spans(text: str) -> list[tuple[str, int, int]]:
    return [(k, m.start(), m.end()) for k, rx in _NONFEDERAL for m in rx.finditer(text)]


def _postal_va(text: str, start: int, end: int) -> bool:
    """ "Richmond, VA/", "Salem, VA, USA", "VA 23298": Virginia in an address, not the VA."""
    if _ZIP_AFTER.match(text, end):
        return True
    b = _POSTAL_BEFORE.search(text[max(0, start - 60) : start])
    return bool(
        b
        and b.group(1) not in POSTAL_ORGANIZATIONAL_WORDS
        and _POSTAL_AFTER.match(text, end)
    )


def _check_hit(h: _Hit, text: str, masked: str, nonfed: list[tuple[str, int, int]]) -> str:
    """The identity check of one match (module docstring, rule 3). `masked` is the text with US
    place names that hold a foreign word blanked out, for the foreign-marker checks."""
    for k, s, e in nonfed:
        if s <= h.start and h.end <= e:
            return f"inside_us_nonfederal_name:{k}"
    if h.key == "VA" and h.text == "VA" and _postal_va(text, h.start, h.end):
        return "postal_address"
    left = _left_phrase(text, h.start)
    m = _FOREIGN_RX.search(_left_phrase(masked, h.start))
    if m:
        return f"foreign_qualifier:{m.group(0)}"
    marker = _foreign_after(masked, h.end)
    if marker:
        return f"foreign_qualifier:{marker}"
    if h.kind == "name" and h.weak and _US_STATE_RX.search(left):
        return "us_state_or_local_qualifier"
    if h.kind == "name" and _DEPARTMENT_RX.match(h.text) and _US_STATE_END_RX.search(left):
        return "us_state_or_local_qualifier"
    if h.kind == "name":
        p = _PAREN_AFTER.match(text[h.end :])
        if p:
            toks = [t for t in re.split(r"[/\s,]+", p.group(1)) if t]
            if toks and all(_ACRONYM_TOKEN.fullmatch(t) and t[1:2].isupper() for t in toks):
                known = _FEDERAL_ACRONYMS | _US_MARKER_TOKENS
                if not any(t in known for t in toks):
                    return f"defined_as_other_acronym:{p.group(1)}"
    return "accepted"


def _follow_expansion(h: _Hit, text: str, hits: list[_Hit]) -> str | None:
    """For an acronym in parentheses: the status of the federal name before them (any agency,
    so "National Institutes of Health (NIDDK)" stands), or a rejection if the parentheses follow
    a non-federal name; None when no name comes before them."""
    i = _paren_open(text, h.start)
    if i is None:
        return None
    # the federal match that ends right before the "(" ("National Science Foundation (NSF)",
    # "NSF (NSF)"); its status is already known (names first, then acronyms left to right)
    before = [
        g for g in hits if g.status and g is not h and g.end <= i and not text[g.end : i].strip()
    ]
    if before:
        ok = [g for g in before if g.status == "accepted"]
        return "accepted" if ok else f"expansion_rejected:{before[-1].status}"
    lead = text[max(0, i - 120) : i]
    cut = max(lead.rfind(";"), lead.rfind("|"), lead.rfind("/"))
    lead_start = max(0, i - 120) + cut + 1
    words = re.findall(r"[A-Za-z][\w'’-]*", text[lead_start:i])[-6:]
    if sum(w[0].isupper() for w in words) >= 2:
        return "acronym_defines_another_name"
    return None


@dataclass(frozen=True)
class EntryResult:
    """One distinct grant entry of a publication, with the rule's decision."""

    text: str
    n_lines: int
    n_copies: int
    grant_id: str
    acronym: str
    agency: str
    country: str
    country_class: str
    complete: bool
    is_placeholder: bool
    is_no_funding_statement: bool
    counted: bool  # counts as a grant recorded in PubMed
    us_federal: bool
    federal_primary: str
    federal_matches: tuple[str, ...]
    rejected_matches: tuple[str, ...]  # "KEY:reason"
    us_nonfederal: tuple[str, ...]
    us_marker: bool
    nih_number_format: bool
    award_keys: tuple[str, ...]  # NIH award identities of its NIH-format numbers (rule 4)
    decision: str

    def as_row(self) -> dict[str, Any]:
        d = asdict(self)
        d["federal_matches"] = list(self.federal_matches)
        d["rejected_matches"] = list(self.rejected_matches)
        d["us_nonfederal"] = list(self.us_nonfederal)
        d["award_keys"] = list(self.award_keys)
        return d


def match_agencies(body: str, country_cls: str) -> tuple[list[_Hit], list[str]]:
    """Every federal-agency match in an entry's text, each accepted or rejected with a reason,
    and the US non-federal funders named. The grant country gates the result afterwards."""
    text = normalize_text(body)
    masked = _mask_us_places(text)
    nonfed = _nonfederal_spans(text)
    hits: list[_Hit] = []
    for p in _PATTERNS:
        for m in p.rx.finditer(text):
            hits.append(_Hit(p.key, p.kind, p.weak, m.start(), m.end(), m.group(0)))
    hits.sort(key=lambda h: (h.kind != "name", h.weak, h.start))
    names = [h for h in hits if h.kind == "name"]
    for h in names:
        h.status = _check_hit(h, text, masked, nonfed)
    # a name inside a longer rejected name of the same agency is rejected with it ("Veterans
    # Affairs" inside "California Department of Veterans Affairs")
    for h in names:
        if h.status != "accepted":
            continue
        for g in names:
            if (
                g is not h
                and g.key == h.key
                and g.status != "accepted"
                and g.start <= h.start
                and h.end <= g.end
                and g.end - g.start > h.end - h.start
            ):
                h.status = g.status
                break
    for h in hits:
        if h.kind != "acronym":
            continue
        h.status = _check_hit(h, text, masked, nonfed)
        if h.status == "accepted":
            followed = _follow_expansion(h, text, hits)
            if followed is not None:
                h.status = followed
    corroborated = (
        country_cls == COUNTRY_US
        or bool(_US_MARKER_RX.search(text))
        or any(h.status == "accepted" and not h.weak for h in hits)
    )
    for h in hits:
        if h.weak and h.status == "accepted" and not corroborated:
            h.status = "weak_uncorroborated"
    if any(h.status == "accepted" for h in hits):
        for key, rx in _FOREIGN_NUMBERS:
            if rx.search(text):
                for h in hits:
                    if h.status == "accepted":
                        h.status = f"foreign_grant_number:{key}"
    if country_cls == COUNTRY_FOREIGN:
        for h in hits:
            if h.status == "accepted":
                h.status = "foreign_grant_country"
    return hits, sorted({k for k, _, _ in nonfed})


def _primary(keys: Iterable[str]) -> str:
    ks = sorted(set(keys), key=lambda k: (-_AGENCIES[k].level, k))
    return ks[0] if ks else ""


def classify_entry(text: str, n_lines: int = 1, n_copies: int = 1) -> EntryResult:
    p = parse_entry(text)
    cls = country_class(p.country)
    stripped = p.body.strip().strip("/").strip()
    placeholder = stripped.lower() in _PLACEHOLDERS and not p.country
    hits, nonfed = ([], []) if placeholder else match_agencies(p.body, cls)
    accepted = sorted({h.key for h in hits if h.status == "accepted"})
    # a statement of no funding, with no grant number, no country and no federal agency named
    no_funding = (
        not placeholder
        and bool(_NO_FUNDING_RX.search(p.body))
        and not p.grant_id
        and not p.country
        and not accepted
    )
    rejected = sorted({f"{h.key}:{h.status}" for h in hits if h.status != "accepted"})
    counted = not (placeholder or no_funding)
    us_federal = counted and bool(accepted)
    if placeholder:
        decision = "not a grant: placeholder"
    elif no_funding:
        decision = "not a grant: no-funding statement"
    elif us_federal and cls == COUNTRY_US:
        decision = "US federal: agency named, grant country United States"
    elif us_federal:
        decision = "US federal: agency named, grant country not recorded"
    elif cls == COUNTRY_FOREIGN:
        decision = f"other: grant country {p.country}"
    elif rejected:
        decision = "other: federal name rejected by the identity check"
    elif cls == COUNTRY_US:
        decision = "other: grant country United States, no federal agency named"
    else:
        decision = "other: no US federal agency named"
    return EntryResult(
        text=normalize_text(text),
        n_lines=n_lines,
        n_copies=n_copies,
        grant_id=p.grant_id,
        acronym=p.acronym,
        agency=p.agency,
        country=p.country,
        country_class=cls,
        complete=p.complete,
        is_placeholder=placeholder,
        is_no_funding_statement=no_funding,
        counted=counted,
        us_federal=us_federal,
        federal_primary=_primary(accepted),
        federal_matches=tuple(accepted),
        rejected_matches=tuple(rejected),
        us_nonfederal=tuple(nonfed) if counted else (),
        us_marker=bool(_US_MARKER_RX.search(p.body)),
        nih_number_format=bool(_NIH_NUMBER_RX.search(p.body)),
        award_keys=award_keys(p.body) if counted else (),
        decision=decision,
    )


def grant_entries(lines: Sequence[Any]) -> list[EntryResult]:
    """A publication's distinct grant entries (rejoined; exact duplicates counted in
    n_copies, first occurrence kept), each classified."""
    order: list[str] = []
    seen: dict[str, list[int]] = {}
    for j in rejoin_lines(lines):
        key = normalize_text(j.text)
        if key not in seen:
            order.append(key)
            seen[key] = [j.n_lines, 0]
        seen[key][1] += 1
    return [classify_entry(t, seen[t][0], seen[t][1]) for t in order]


@dataclass(frozen=True)
class PublicationFunding:
    category: str
    category_detail: str
    mixed: bool  # US federal and at least one other award (copies merged, rule 4)
    mixed_entries: bool  # the same, counted by entries before copies are merged
    n_grants: int  # awards: counted entries, copies of one NIH award merged
    n_grant_entries: int  # counted entries
    agencies: tuple[str, ...]
    us_federal_agencies: tuple[str, ...]
    grant_countries: tuple[str, ...]
    has_us_nonfederal: bool
    nih_number_only: bool  # no federal grant, but a grant number in the NIH format
    entries: tuple[EntryResult, ...] = field(default=(), repr=False)
    award_of: tuple[int, ...] = field(default=(), repr=False)  # per entry; -1 if not counted


def awards(entries: Sequence[EntryResult]) -> list[int]:
    """The award index (0, 1, ...) of each entry, in order of first appearance; -1 for an entry
    that is not counted. Counted entries that share an NIH award key are one award."""
    parent = list(range(len(entries)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first: dict[str, int] = {}
    for i, e in enumerate(entries):
        if not e.counted:
            continue
        for k in e.award_keys:
            if k in first:
                a, b = find(first[k]), find(i)
                parent[max(a, b)] = min(a, b)
            else:
                first[k] = i
    index: dict[int, int] = {}
    out = []
    for i, e in enumerate(entries):
        if not e.counted:
            out.append(-1)
            continue
        out.append(index.setdefault(find(i), len(index)))
    return out


def classify_publication(entries: Sequence[EntryResult]) -> PublicationFunding:
    award_of = awards(entries)
    grants = [e for e in entries if e.counted]
    fed = [e for e in grants if e.us_federal]
    other = [e for e in grants if not e.us_federal]
    groups: dict[int, list[EntryResult]] = {}
    for a, e in zip(award_of, entries, strict=True):
        if a >= 0:
            groups.setdefault(a, []).append(e)
    fed_awards = {a for a, es in groups.items() if any(e.us_federal for e in es)}
    other_awards = set(groups) - fed_awards
    if fed:
        category = CATEGORY_US_FEDERAL
        detail = DETAIL_US_AND_OTHER if other_awards else DETAIL_US_ONLY
    elif grants:
        category = detail = CATEGORY_OTHER
    else:
        category = detail = CATEGORY_NONE
    agencies = tuple(dict.fromkeys(e.agency for e in grants if e.agency))
    return PublicationFunding(
        category=category,
        category_detail=detail,
        mixed=bool(fed_awards and other_awards),
        mixed_entries=bool(fed and other),
        n_grants=len(groups),
        n_grant_entries=len(grants),
        agencies=agencies,
        us_federal_agencies=tuple(sorted({e.federal_primary for e in fed})),
        grant_countries=tuple(sorted({e.country for e in grants if e.country})),
        # US non-federal grants that are not copies of a US federal award
        has_us_nonfederal=any(
            e.us_nonfederal
            or (e.country_class == COUNTRY_US and not e.us_federal and not e.rejected_matches)
            for a in other_awards
            for e in groups[a]
        ),
        nih_number_only=not fed and any(e.nih_number_format for e in grants),
        entries=tuple(entries),
        award_of=tuple(award_of),
    )


def classify_record(record: dict[str, Any]) -> PublicationFunding:
    return classify_publication(grant_entries(gr_lines(record)))


# --- the rule as a table (Supplementary Method S4) and its fingerprint -----------------------


def agency_table() -> list[dict[str, Any]]:
    rows = [
        {
            "key": a.key,
            "name": a.name,
            "department": a.department,
            "level": a.level,
            "federal": True,
            "names": " | ".join(a.names),
            "acronyms": " | ".join(a.acronyms),
            "weak_names": " | ".join(a.weak_names),
            "weak_acronyms": " | ".join(a.weak_acronyms),
        }
        for a in US_FEDERAL_AGENCIES
    ]
    rows += [
        {
            "key": key,
            "name": display,
            "department": "",
            "level": 0,
            "federal": False,
            "names": " | ".join(names),
            "acronyms": " | ".join(acrs),
            "weak_names": "",
            "weak_acronyms": "",
        }
        for key, display, names, acrs in US_NONFEDERAL_FUNDERS
    ]
    return rows


def rule_fingerprint() -> str:
    """The sha256 of every list and constant the rule depends on."""
    payload = {
        "version": RULE_VERSION,
        "categories": CATEGORIES,
        "details": CATEGORY_DETAILS,
        "wrap": [WRAP_WIDTH, WRAP_SLACK],
        "agencies": agency_table(),
        "nih_name_tail": _NIH_NAME_TAIL,
        "foreign": [FOREIGN_COUNTRIES, FOREIGN_DEMONYMS, FOREIGN_REGIONS, FOREIGN_CITIES,
                    FOREIGN_ABBREVIATIONS],
        "us": [US_COUNTRY_VALUES, US_STATES, US_PLACE_EXCEPTIONS],
        "postal": [POSTAL_ORGANIZATIONAL_WORDS, _POSTAL_BEFORE.pattern, _POSTAL_AFTER.pattern],
        "foreign_numbers": FOREIGN_GRANT_NUMBERS,
        "nih_number_format": NIH_NUMBER_FORMAT,
        "award_key_format": AWARD_KEY_FORMAT,
        "placeholders": sorted(_PLACEHOLDERS),
        "no_funding": _NO_FUNDING_RX.pattern,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
