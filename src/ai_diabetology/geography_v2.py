"""Plan step L8: the country named in an affiliation, from explicit tables, with no fuzzy matching.

The submitted parser (`geography.py`, kept unchanged) missed "UK", Taiwan, "The Netherlands",
strings ending in an e-mail address and US addresses that give only a state, and its fuzzy
matching put Portland in Poland and Columbia in Colombia (FINDINGS.md). This parser reads only
what its tables name:

- countries keyed by ISO 3166-1 alpha-2 (English short and official names, common variants, the
  main native-language forms seen in PubMed affiliations, the alpha-3 code), the four nations of
  the United Kingdom, and codes such as "UK", "USA", "PRC", "ROC", "UAE";
- US states, Canadian provinces and territories, Australian states and territories, by name,
  and by postal code only in an address position (a segment of its own: ", MD", ", CA 94305");
  the main states, provinces and regions of other countries by name;
- postal codes whose form names one country (a US ZIP after a state code, a Canadian postal
  code, an Australian state code with a four-digit postcode, a UK postcode);
- cities, as a weaker basis: a city alone does not name a country (its level is "city");
- names with more than one reading (Georgia, Victoria, Jersey, Lebanon, Granada, Cordoba, ...),
  settled by context (a US state code, a ZIP, "USA", a city of the country) or else ambiguous.

Matching is whole-word on word tokens, longest name first, and case-aware: a name must carry a
capital letter (unless the whole text has none) and an all-capitals name inside a mixed-case
segment is read as an acronym ("NICE" is not Nice); a code must be written as listed. A name
inside a longer listed name never counts on its own: New Mexico is not Mexico, New South Wales is
not Wales, Papua New Guinea is not Guinea, Indianapolis is not India. E-mail addresses and web
links are masked before matching, so a string with and without its e-mail suffix gives the same
answer.

The site is the rightmost place mention (the affiliation convention: the address ends with the
country). A territory written just before its sovereign ("Hong Kong, China", "Hong Kong, SAR,
China", "San Juan, Puerto Rico, USA", "Mayaguez, PR 00681, USA") takes the territory's own code,
as ROR records it. A unit that still names two sites in different countries is flagged
(multi_site); its rightmost site is kept.

The ROR second pass's country check is site_names_country (text_names_country's default): the
record's country must be the site's, not merely named somewhere in the text, so "China Medical
University, Taichung, Taiwan" does not accept a record in China.

Offsets (`start`) refer to the text after Unicode NFC normalization, which leaves almost every
PubMed string unchanged.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field

# --------------------------------------------------------------------------------------
# Tables
# --------------------------------------------------------------------------------------

# alpha-2 | alpha-3 | English short name | further names (variants, official, native forms).
# Kosovo (XK) is a user-assigned code, used by ROR and GeoNames; the rest are ISO 3166-1.
_COUNTRY_ROWS = """
AD|AND|Andorra|Principality of Andorra
AE|ARE|United Arab Emirates|The United Arab Emirates
AF|AFG|Afghanistan|Islamic Republic of Afghanistan
AG|ATG|Antigua and Barbuda|Antigua & Barbuda|Antigua
AI|AIA|Anguilla
AL|ALB|Albania|Republic of Albania|Shqipëria
AM|ARM|Armenia|Republic of Armenia
AO|AGO|Angola|Republic of Angola
AQ|ATA|Antarctica
AR|ARG|Argentina|Argentine Republic|República Argentina
    Argentine
AS|ASM|American Samoa
AT|AUT|Austria|Österreich|Republic of Austria
    Autriche
AU|AUS|Australia|Commonwealth of Australia
    Australie
AW|ABW|Aruba
AX|ALA|Åland Islands|Åland
AZ|AZE|Azerbaijan|Republic of Azerbaijan
BA|BIH|Bosnia and Herzegovina|Bosnia & Herzegovina|Bosnia-Herzegovina|Bosnia
BB|BRB|Barbados
BD|BGD|Bangladesh|People's Republic of Bangladesh
BE|BEL|Belgium|België|Belgique|Belgien|Kingdom of Belgium
    Bélgica|Belgio
BF|BFA|Burkina Faso
BG|BGR|Bulgaria|Republic of Bulgaria
BH|BHR|Bahrain|Kingdom of Bahrain
BI|BDI|Burundi
BJ|BEN|Benin|Republic of Benin
BL|BLM|Saint Barthélemy|St Barthélemy
BM|BMU|Bermuda
BN|BRN|Brunei Darussalam|Brunei
BO|BOL|Bolivia|Plurinational State of Bolivia|Bolivia (Plurinational State of)
BQ|BES|Bonaire, Sint Eustatius and Saba|Bonaire|Caribbean Netherlands
BR|BRA|Brazil|Brasil|Federative Republic of Brazil
    Brésil|Brasile
BS|BHS|Bahamas|The Bahamas|Commonwealth of The Bahamas
BT|BTN|Bhutan|Kingdom of Bhutan
BV|BVT|Bouvet Island
BW|BWA|Botswana|Republic of Botswana
BY|BLR|Belarus|Republic of Belarus
BZ|BLZ|Belize
CA|CAN|Canada
    Canadá
CC|CCK|Cocos (Keeling) Islands|Cocos Islands
CD|COD|Democratic Republic of the Congo|Democratic Republic of Congo|DR Congo|D.R. Congo
    Congo-Kinshasa|Congo (Democratic Republic of the)|Congo, Democratic Republic of the|Zaire
CF|CAF|Central African Republic
CG|COG|Republic of the Congo|Congo|Republic of Congo|Congo-Brazzaville
CH|CHE|Switzerland|Schweiz|Suisse|Svizzera|Swiss Confederation
    Suiza|Suíça
CI|CIV|Côte d'Ivoire|Ivory Coast|Republic of Côte d'Ivoire|Cote dIvoire
CK|COK|Cook Islands
CL|CHL|Chile|Republic of Chile
CM|CMR|Cameroon|Cameroun|Republic of Cameroon
CN|CHN|China|People's Republic of China|PR China|P.R. China|P. R. China|P.R.China|Mainland China
    China Mainland|China (Mainland)|PRChina
    People Republic of China|Popular Republic of China
    Chine|Cina
CO|COL|Colombia|Republic of Colombia
    Colombie
CR|CRI|Costa Rica
CU|CUB|Cuba
CV|CPV|Cabo Verde|Cape Verde
CW|CUW|Curaçao
CX|CXR|Christmas Island
CY|CYP|Cyprus|Republic of Cyprus
CZ|CZE|Czechia|Czech Republic|Česká republika
    Tschechien|República Checa
DE|DEU|Germany|Deutschland|Federal Republic of Germany
    Alemania|Alemanha|Allemagne|Germania|Bundesrepublik Deutschland
DJ|DJI|Djibouti
DK|DNK|Denmark|Danmark|Kingdom of Denmark
    Dinamarca|Danemark|Dänemark|Danimarca
DM|DMA|Dominica|Commonwealth of Dominica
DO|DOM|Dominican Republic|República Dominicana
DZ|DZA|Algeria|People's Democratic Republic of Algeria|Algérie
EC|ECU|Ecuador|Republic of Ecuador
EE|EST|Estonia|Eesti|Republic of Estonia
EG|EGY|Egypt|Arab Republic of Egypt
    Egipto|Égypte|Egypte
EH|ESH|Western Sahara
ER|ERI|Eritrea
ES|ESP|Spain|España|Kingdom of Spain
    Espagne|Spanien|Spagna|Espanha
ET|ETH|Ethiopia|Federal Democratic Republic of Ethiopia
FI|FIN|Finland|Suomi|Republic of Finland
    Finlandia|Finlande|Finnland
FJ|FJI|Fiji|Republic of Fiji
FK|FLK|Falkland Islands|Falkland Islands (Malvinas)
FM|FSM|Micronesia|Federated States of Micronesia|Micronesia (Federated States of)
FO|FRO|Faroe Islands|Faroes|Faeroe Islands
FR|FRA|France|French Republic
    Francia|Frankreich
GA|GAB|Gabon|Gabonese Republic
GB|GBR|United Kingdom|United Kingdom of Great Britain and Northern Ireland|Great Britain|Britain
    England|Scotland|Wales|Northern Ireland
    Reino Unido|Royaume-Uni|Regno Unito|Vereinigtes Königreich|Großbritannien|Grossbritannien
    Inglaterra|Angleterre|Escocia|Écosse
GD|GRD|Grenada
GE|GEO|Georgia|Republic of Georgia
GF|GUF|French Guiana|Guyane
GG|GGY|Guernsey|Bailiwick of Guernsey
GH|GHA|Ghana|Republic of Ghana
GI|GIB|Gibraltar
GL|GRL|Greenland
GM|GMB|Gambia|The Gambia|Republic of The Gambia
GN|GIN|Guinea|Republic of Guinea
GP|GLP|Guadeloupe
GQ|GNQ|Equatorial Guinea|Republic of Equatorial Guinea
GR|GRC|Greece|Hellenic Republic|Hellas
    Grecia|Grèce|Griechenland|Grécia
GS|SGS|South Georgia and the South Sandwich Islands
GT|GTM|Guatemala|Republic of Guatemala
GU|GUM|Guam
GW|GNB|Guinea-Bissau|Republic of Guinea-Bissau
GY|GUY|Guyana|Co-operative Republic of Guyana
HK|HKG|Hong Kong|Hong Kong SAR|Hong Kong S.A.R.|Hong Kong Special Administrative Region|Hongkong
    Hong Kong (SAR)
HM|HMD|Heard Island and McDonald Islands
HN|HND|Honduras|Republic of Honduras
HR|HRV|Croatia|Hrvatska|Republic of Croatia
HT|HTI|Haiti|Republic of Haiti|Haïti
HU|HUN|Hungary|Magyarország
    Hungría|Hongrie|Ungarn
ID|IDN|Indonesia|Republic of Indonesia
IE|IRL|Ireland|Republic of Ireland|Éire
    Irlanda|Irlande
IL|ISR|Israel|State of Israel
IM|IMN|Isle of Man
IN|IND|India|Republic of India
    Inde
IO|IOT|British Indian Ocean Territory
IQ|IRQ|Iraq|Republic of Iraq
IR|IRN|Iran|Islamic Republic of Iran|Iran (Islamic Republic of)|Iran, Islamic Republic of|IR Iran
    I.R. Iran|I. R. Iran|I.R.Iran
    Irán
IS|ISL|Iceland
IT|ITA|Italy|Italia|Italian Republic
    Italie|Italien|Itália
JE|JEY|Jersey|Bailiwick of Jersey
JM|JAM|Jamaica
JO|JOR|Jordan|Hashemite Kingdom of Jordan
JP|JPN|Japan
    Japón|Japon|Giappone|Japão
KE|KEN|Kenya|Republic of Kenya
KG|KGZ|Kyrgyzstan|Kyrgyz Republic
KH|KHM|Cambodia|Kingdom of Cambodia
KI|KIR|Kiribati
KM|COM|Comoros|Union of the Comoros
KN|KNA|Saint Kitts and Nevis|St Kitts and Nevis|St. Kitts and Nevis
KP|PRK|North Korea|Democratic People's Republic of Korea|DPR Korea|D.P.R. Korea
    Korea (Democratic People's Republic of)|Korea, Democratic People's Republic of
KR|KOR|South Korea|Republic of Korea|Korea|Korea (Republic of)|Korea, Republic of|Korea Republic
    Rep. of Korea|Rep of Korea|Korea (South)|S. Korea|Korea (the Republic of)
    Corea|Corée|Corea del Sur|Coreia do Sul
KW|KWT|Kuwait|State of Kuwait
KY|CYM|Cayman Islands
KZ|KAZ|Kazakhstan|Republic of Kazakhstan|Kazakstan
LA|LAO|Laos|Lao PDR|Lao P.D.R.|Lao People's Democratic Republic
LB|LBN|Lebanon|Lebanese Republic
    Líbano|Liban
LC|LCA|Saint Lucia|St Lucia|St. Lucia
LI|LIE|Liechtenstein|Principality of Liechtenstein
LK|LKA|Sri Lanka|Democratic Socialist Republic of Sri Lanka
LR|LBR|Liberia|Republic of Liberia
LS|LSO|Lesotho|Kingdom of Lesotho
LT|LTU|Lithuania|Lietuva|Republic of Lithuania
LU|LUX|Luxembourg|Luxemburg|Grand Duchy of Luxembourg
LV|LVA|Latvia|Latvija|Republic of Latvia
LY|LBY|Libya|State of Libya
MA|MAR|Morocco|Kingdom of Morocco|Maroc
    Marruecos
MC|MCO|Monaco|Principality of Monaco
MD|MDA|Moldova|Republic of Moldova|Moldova, Republic of
ME|MNE|Montenegro
MF|MAF|Saint Martin (French part)
MG|MDG|Madagascar|Republic of Madagascar
MH|MHL|Marshall Islands|Republic of the Marshall Islands
MK|MKD|North Macedonia|Republic of North Macedonia|Republic of Macedonia
    The Former Yugoslav Republic of Macedonia|Former Yugoslav Republic of Macedonia
ML|MLI|Mali|Republic of Mali
MM|MMR|Myanmar|Burma|Republic of the Union of Myanmar
MN|MNG|Mongolia
MO|MAC|Macao|Macau|Macao SAR|Macau SAR|Macao Special Administrative Region
    Macau Special Administrative Region
MP|MNP|Northern Mariana Islands
MQ|MTQ|Martinique
MR|MRT|Mauritania|Islamic Republic of Mauritania
MS|MSR|Montserrat
MT|MLT|Malta|Republic of Malta
MU|MUS|Mauritius|Republic of Mauritius
MV|MDV|Maldives|Republic of Maldives
MW|MWI|Malawi|Republic of Malawi
MX|MEX|Mexico|México|United Mexican States|Estados Unidos Mexicanos
    Mexique|Messico
MY|MYS|Malaysia
MZ|MOZ|Mozambique|Republic of Mozambique
    Moçambique
NA|NAM|Namibia|Republic of Namibia
NC|NCL|New Caledonia|Nouvelle-Calédonie
NE|NER|Niger|Republic of the Niger|Republic of Niger
NF|NFK|Norfolk Island
NG|NGA|Nigeria|Federal Republic of Nigeria
NI|NIC|Nicaragua|Republic of Nicaragua
NL|NLD|Netherlands|The Netherlands|Nederland|Kingdom of the Netherlands|Holland
    Netherlands (Kingdom of the)
    Países Bajos|Paises Bajos|Pays-Bas|Paesi Bassi|Niederlande|Holanda|Países Baixos
NO|NOR|Norway|Norge|Kingdom of Norway
    Noruega|Norvège|Norwegen|Norvegia
NP|NPL|Nepal|Federal Democratic Republic of Nepal
NR|NRU|Nauru
NU|NIU|Niue
NZ|NZL|New Zealand|Aotearoa New Zealand|Aotearoa
    Nueva Zelanda|Nouvelle-Zélande
OM|OMN|Oman|Sultanate of Oman
PA|PAN|Panama|Panamá|Republic of Panama
PE|PER|Peru|Perú|Republic of Peru
    Pérou
PF|PYF|French Polynesia|Polynésie française
PG|PNG|Papua New Guinea
PH|PHL|Philippines|Republic of the Philippines|The Philippines
PK|PAK|Pakistan|Islamic Republic of Pakistan
PL|POL|Poland|Polska|Republic of Poland
    Polonia|Pologne|Polen
PM|SPM|Saint Pierre and Miquelon
PN|PCN|Pitcairn|Pitcairn Islands
PR|PRI|Puerto Rico
PS|PSE|Palestine|State of Palestine|Palestine, State of|Palestinian Territories
    Palestinian Territory|Occupied Palestinian Territory|West Bank|Gaza Strip|Gaza
PT|PRT|Portugal|Portuguese Republic
PW|PLW|Palau|Republic of Palau
PY|PRY|Paraguay|Republic of Paraguay
QA|QAT|Qatar|State of Qatar
RE|REU|Réunion|La Réunion|Reunion Island
RO|ROU|Romania|România
    Rumania|Roumanie|Rumänien
RS|SRB|Serbia|Republic of Serbia|Srbija
RU|RUS|Russia|Russian Federation
    Rusia|Russie|Russland
RW|RWA|Rwanda|Republic of Rwanda
SA|SAU|Saudi Arabia|Kingdom of Saudi Arabia
    Arabia Saudita|Arabie saoudite
SB|SLB|Solomon Islands
SC|SYC|Seychelles|Republic of Seychelles
SD|SDN|Sudan|Republic of the Sudan|Republic of Sudan|The Sudan
SE|SWE|Sweden|Sverige|Kingdom of Sweden
    Suecia|Schweden|Svezia|Suécia
SG|SGP|Singapore|Republic of Singapore
    Singapur
SH|SHN|Saint Helena|Saint Helena, Ascension and Tristan da Cunha
SI|SVN|Slovenia|Slovenija|Republic of Slovenia
SJ|SJM|Svalbard and Jan Mayen|Svalbard
SK|SVK|Slovakia|Slovak Republic|Slovensko
SL|SLE|Sierra Leone|Republic of Sierra Leone
SM|SMR|San Marino|Republic of San Marino
SN|SEN|Senegal|Sénégal|Republic of Senegal
SO|SOM|Somalia|Federal Republic of Somalia
SR|SUR|Suriname|Surinam|Republic of Suriname
SS|SSD|South Sudan|Republic of South Sudan
ST|STP|Sao Tome and Principe|São Tomé and Príncipe
SV|SLV|El Salvador|Republic of El Salvador
SX|SXM|Sint Maarten|Sint Maarten (Dutch part)
SY|SYR|Syria|Syrian Arab Republic
SZ|SWZ|Eswatini|Swaziland|Kingdom of Eswatini
TC|TCA|Turks and Caicos Islands
TD|TCD|Chad|Republic of Chad|Tchad
TF|ATF|French Southern Territories
TG|TGO|Togo|Togolese Republic
TH|THA|Thailand|Kingdom of Thailand
    Tailandia|Thaïlande
TJ|TJK|Tajikistan|Republic of Tajikistan
TK|TKL|Tokelau
TL|TLS|Timor-Leste|East Timor|Democratic Republic of Timor-Leste
TM|TKM|Turkmenistan
TN|TUN|Tunisia|Republic of Tunisia|Tunisie
TO|TON|Tonga|Kingdom of Tonga
TR|TUR|Türkiye|Turkey|Republic of Turkey|Republic of Türkiye
    Turquía|Turquie|Türkei
TT|TTO|Trinidad and Tobago|Trinidad & Tobago|Republic of Trinidad and Tobago
TV|TUV|Tuvalu
TW|TWN|Taiwan|Republic of China|Taiwan Province of China|Chinese Taipei|Taiwan (ROC)
    Taiwan, Province of China
    Taiwán
TZ|TZA|Tanzania|United Republic of Tanzania|Tanzania, United Republic of
UA|UKR|Ukraine
UG|UGA|Uganda|Republic of Uganda
UM|UMI|United States Minor Outlying Islands
US|USA|United States|United States of America|The United States|United States (US)
    Estados Unidos|Estados Unidos de América|États-Unis|Etats-Unis|Vereinigte Staaten|Stati Uniti
UY|URY|Uruguay|Oriental Republic of Uruguay
UZ|UZB|Uzbekistan|Republic of Uzbekistan
VA|VAT|Holy See|Vatican City|Vatican City State|Vatican
VC|VCT|Saint Vincent and the Grenadines|St Vincent and the Grenadines
    St. Vincent and the Grenadines
VE|VEN|Venezuela|Bolivarian Republic of Venezuela|Venezuela (Bolivarian Republic of)
VG|VGB|British Virgin Islands|Virgin Islands (British)
VI|VIR|U.S. Virgin Islands|US Virgin Islands|United States Virgin Islands|Virgin Islands (U.S.)
VN|VNM|Viet Nam|Vietnam|Socialist Republic of Vietnam|Socialist Republic of Viet Nam
VU|VUT|Vanuatu|Republic of Vanuatu
WF|WLF|Wallis and Futuna
WS|WSM|Samoa|Independent State of Samoa
XK|XKX|Kosovo|Republic of Kosovo
YE|YEM|Yemen|Republic of Yemen
YT|MYT|Mayotte
ZA|ZAF|South Africa|Republic of South Africa
    Sudáfrica|Afrique du Sud|África do Sul
ZM|ZMB|Zambia|Republic of Zambia
ZW|ZWE|Zimbabwe|Republic of Zimbabwe
"""

# Codes written in capitals that name a country wherever they stand as a word (in an
# all-capitals segment only as its last word). Dotted forms are read without their dots.
FREE_CODES: dict[str, str] = {
    "UK": "GB",
    "USA": "US",
    "US": "US",
    "PRC": "CN",
    "ROC": "TW",
    "UAE": "AE",
    "KSA": "SA",
    "HKSAR": "HK",
    "DPRK": "KP",
}
# Codes that name a country only as a segment of their own (", GBR", ", ROK"); every alpha-3
# code is read this way too. Other alpha-2 codes are not read: they collide with US state and
# Canadian province codes ("IN", "CO", "DE", "PA", "MA", "CA").
SEGMENT_COUNTRY_CODES: dict[str, str] = {"GB": "GB", "ROK": "KR", "RSA": "ZA", "DRC": "CD"}

# Subdivisions of the US, Canada and Australia: names (";"-separated) | postal codes and older
# abbreviations (space-separated; each counts only as a segment of its own).
_US_STATE_ROWS = """
Alabama|AL Ala
Alaska|AK
Arizona|AZ Ariz
Arkansas|AR Ark
California|CA Calif Cal
Colorado|CO Colo
Connecticut|CT Conn
Delaware|DE
District of Columbia|DC D.C.
Florida|FL Fla
Georgia|GA Ga
Hawaii;Hawai'i|HI
Idaho|ID
Illinois|IL Ill
Indiana|IN
Iowa|IA
Kansas|KS Kan Kans
Kentucky|KY
Louisiana|LA
Maine|ME
Maryland|MD Md
Massachusetts|MA Mass
Michigan|MI Mich
Minnesota|MN Minn
Mississippi|MS Miss
Missouri|MO
Montana|MT Mont
Nebraska|NE Neb Nebr
Nevada|NV Nev
New Hampshire|NH N.H.
New Jersey|NJ N.J.
New Mexico|NM N.M.
New York;New York State|NY N.Y.
North Carolina|NC N.C.
North Dakota|ND N.D.
Ohio|OH
Oklahoma|OK Okla
Oregon|OR Ore
Pennsylvania|PA Pa Penn
Rhode Island|RI R.I.
South Carolina|SC S.C.
South Dakota|SD S.D.
Tennessee|TN Tenn
Texas|TX Tex
Utah|UT
Vermont|VT Vt
Virginia|VA Va
Washington;Washington State;Washington DC;Washington D.C.|WA Wash
West Virginia|WV W.Va. W.V.
Wisconsin|WI Wis Wisc
Wyoming|WY Wyo
"""
# Postal codes of US territories (a segment of their own) name the territory's own ISO code.
US_TERRITORY_CODES: dict[str, str] = {"PR": "PR", "GU": "GU", "VI": "VI", "AS": "AS", "MP": "MP"}

_CA_PROVINCE_ROWS = """
Alberta|AB Alta
British Columbia|BC B.C.
Manitoba|MB Man
Newfoundland and Labrador;Newfoundland|NL Nfld
Northwest Territories|NT NWT N.W.T.
Nova Scotia|NS N.S.
Nunavut|NU
Ontario|ON Ont
Prince Edward Island|PE PEI P.E.I.
Quebec;Québec|QC PQ Que
Saskatchewan|SK Sask
Yukon;Yukon Territory|YT
New Brunswick|NB N.B.
"""

_AU_STATE_ROWS = """
Australian Capital Territory|ACT
New South Wales|NSW N.S.W.
Northern Territory|NT
Queensland|QLD Qld
South Australia|SA
Tasmania|TAS Tas
Victoria|VIC Vic
Western Australia|WA
"""

# Subdivision codes shared by two of the three countries: candidates, the first the default.
SHARED_SUBDIVISION_CODES: dict[str, tuple[str, ...]] = {
    "WA": ("US", "AU"),
    "NT": ("AU", "CA"),
}

# A US, Canadian or Australian code gives way to another country only on evidence that its
# letters stand for that country there: a postal code or a state or province of that country
# written as a segment of its own, or a city of that country when the letters are the country's
# own ISO code ("Berlin, DE", "Toronto, CA", "Haifa, IL") or one of the letter codes listed here
# that its addresses use for its states, provinces or itself ("Florianopolis, SC", "Chennai, TN",
# "Milano, MI", "Monterrey, NL", "Bogotá, DC", "Cape Town, SA"). Otherwise a foreign city before
# the code is a town of the code's country ("Paris, TX", "Warsaw, IN", "Derby, CT").
LETTERS_OF: dict[str, frozenset[str]] = {
    country: frozenset(codes.split())
    for country, codes in {
        # Brazilian states
        "BR": "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO",
        # Indian states and union territories, current and older codes
        "IN": "AN AP AR AS BR CG CH CT DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL "
        "OD OR PB PY RJ SK TG TN TR TS UK UP UT WB",
        # Italian provinces
        "IT": "AG AL AN AO AP AQ AR AT AV BA BG BI BL BN BO BR BS BT BZ CA CB CE CH CL CN CO CR "
        "CS CT CZ EN FC FE FG FI FM FR GE GO GR IM IS KR LC LE LI LO LT LU MB MC ME MI MN MO MS "
        "MT NA NO NU OR PA PC PD PE PG PI PN PO PR PT PU PV PZ RA RC RE RG RI RM RN RO SA SI SO "
        "SP SR SS SU SV TA TE TN TO TP TR TS TV UD VA VB VC VE VI VR VT VV",
        # Mexican states (the two-letter forms written in affiliations)
        "MX": "BC BS CH CL CO DF MI MO NA NL PU QR SL SI SO TB TM YU ZA",
        # Swiss cantons
        "CH": "AG AI AR BE BL BS FR GE GL GR JU LU NE NW OW SG SH SO SZ TG TI UR VD VS ZG ZH",
        "CO": "DC",          # Bogotá, D.C.
        "HK": "NT",          # the New Territories ("Shatin, NT")
        "ZA": "SA",          # "SA" written for South Africa
    }.items()
}

# States, provinces and regions of other countries, read for their country.
_EXTRA_SUBDIVISION_ROWS = """
CN|Inner Mongolia;Nei Mongol;Hebei;Shanxi;Liaoning;Jilin;Heilongjiang;Jiangsu;Zhejiang;Anhui;Fujian
    Jiangxi;Shandong;Henan;Hubei;Hunan;Guangdong;Hainan;Sichuan;Guizhou;Yunnan;Shaanxi;Gansu
    Qinghai;Guangxi;Xinjiang;Ningxia;Tibet;Xizang;Guangxi Zhuang Autonomous Region
    Ningxia Hui Autonomous Region;Xinjiang Uygur Autonomous Region
    Xinjiang Uyghur Autonomous Region;Inner Mongolia Autonomous Region;Tibet Autonomous Region
MX|Baja California;Baja California Sur;Nuevo León;Nuevo Leon;Jalisco;Yucatán;Yucatan;Sonora
    Coahuila;Chiapas;Guanajuato;Michoacán;Michoacan;Tamaulipas;Sinaloa;Zacatecas;Campeche
    Quintana Roo;Estado de México;Estado de Mexico
NL|Noord-Holland;Zuid-Holland;North Holland;South Holland;Noord-Brabant;North Brabant;Gelderland
    Overijssel;Friesland;Fryslân;Drenthe;Flevoland
BR|Rio Grande do Sul;Minas Gerais;Santa Catarina;Pernambuco;Ceará;Ceara;Goiás;Goias;Espírito Santo
    Espirito Santo;Mato Grosso;Mato Grosso do Sul;Paraíba;Paraiba;Rio Grande do Norte;Piauí;Piaui
    Alagoas;Sergipe;Maranhão;Maranhao;Tocantins;Bahia
ES|Catalonia;Catalunya;Cataluña;Andalusia;Andalucía;Andalucia;Basque Country;País Vasco;Pais Vasco
    Euskadi;Asturias;Cantabria;Navarra;Navarre;Aragón;Aragon;Castilla y León;Castilla y Leon
    Castilla-La Mancha;Castile and León;Extremadura;Comunidad de Madrid;Community of Madrid
    Valencian Community;Comunitat Valenciana;Comunidad Valenciana;Canary Islands;Islas Canarias
    Balearic Islands;Illes Balears;Islas Baleares;Galicia
IT|Lombardy;Lombardia;Lazio;Tuscany;Toscana;Veneto;Piemonte;Emilia-Romagna;Campania;Sicily
    Sicilia;Sardinia;Sardegna;Puglia;Apulia;Liguria;Abruzzo;Calabria;Umbria;Friuli Venezia Giulia
    Friuli-Venezia Giulia;Trentino;Trentino-Alto Adige;Basilicata;Molise
DE|Bavaria;Bayern;Baden-Württemberg;Baden-Wurttemberg;Baden-Wuerttemberg;North Rhine-Westphalia
    Nordrhein-Westfalen;Hessen;Saxony;Sachsen;Lower Saxony;Niedersachsen;Thuringia;Thüringen
    Thuringen;Brandenburg;Schleswig-Holstein;Rhineland-Palatinate;Rheinland-Pfalz;Saarland
    Mecklenburg-Vorpommern;Mecklenburg-Western Pomerania;Saxony-Anhalt;Sachsen-Anhalt
FR|Île-de-France;Ile-de-France;Normandy;Normandie;Bretagne;Occitanie
    Provence-Alpes-Côte d'Azur;Auvergne-Rhône-Alpes;Auvergne-Rhone-Alpes;Hauts-de-France;Grand Est
    Nouvelle-Aquitaine;Pays de la Loire;Bourgogne-Franche-Comté;Centre-Val de Loire;Corsica;Corse
BE|Flanders;Vlaanderen;Wallonia;Wallonie
AT|Styria;Steiermark;Upper Austria;Lower Austria;Oberösterreich;Niederösterreich;Carinthia;Kärnten
    Vorarlberg
IN|Tamil Nadu;Tamilnadu;Kerala;Karnataka;Maharashtra;Gujarat;Rajasthan;Uttar Pradesh;Madhya Pradesh
    Andhra Pradesh;Telangana;West Bengal;Odisha;Orissa;Bihar;Jharkhand;Assam;Uttarakhand
    Himachal Pradesh;Haryana;Chhattisgarh;Jammu and Kashmir;Meghalaya;Manipur;Tripura;Mizoram
    Nagaland;Arunachal Pradesh;Sikkim;Goa;Puducherry;Pondicherry
PK|Sindh;Khyber Pakhtunkhwa;Balochistan;Baluchistan;Azad Kashmir;Azad Jammu and Kashmir
    Gilgit-Baltistan
ZA|Gauteng;Western Cape;KwaZulu-Natal;Kwazulu Natal;Eastern Cape;Limpopo;Mpumalanga;Northern Cape
    North West Province
NG|Ogun State;Oyo State;Lagos State;Kano State;Rivers State;Enugu State;Ebonyi State;Delta State
    Edo State;Anambra State;Imo State;Abia State;Ekiti State;Osun State;Ondo State;Kwara State
    Kaduna State;Plateau State;Borno State;Sokoto State;Benue State;Cross River State
    Akwa Ibom State;Bayelsa State;Kogi State;Nasarawa State;Adamawa State;Gombe State;Bauchi State
    Katsina State;Kebbi State;Zamfara State;Jigawa State;Yobe State;Taraba State;Niger State
    Niger Delta;Federal Capital Territory
KR|Gyeonggi-do;Gyeonggi;Gangwon-do;Gangwon;Chungcheongbuk-do;Chungcheongnam-do;Chungbuk;Chungnam
    Jeollabuk-do;Jeollanam-do;Jeonbuk;Jeonnam;Gyeongsangbuk-do;Gyeongsangnam-do;Gyeongbuk;Gyeongnam
    Jeju-do
MY|Selangor;Johor;Kelantan;Sarawak;Sabah;Perak;Pahang;Terengganu;Kedah;Perlis;Negeri Sembilan
    Penang;Pulau Pinang;Melaka;Malacca
ID|Banten;West Java;East Java;Central Java;North Sumatra;West Sumatra;South Sulawesi;DKI Jakarta
    Bali;Lampung;Aceh;Daerah Istimewa Yogyakarta
PH|Metro Manila;Cavite;Bulacan;Pampanga;Batangas
IR|Mazandaran;Golestan;Khuzestan;Guilan;Gilan;Lorestan
GR|Central Macedonia;Western Macedonia;West Macedonia;Eastern Macedonia and Thrace;Attica;Attiki
    Thessaly;Epirus;Crete;Peloponnese;Western Greece;West Greece;Central Greece;North Aegean
    South Aegean;Ionian Islands
"""

# Phrases that are not a place: a place name inside them never counts on its own.
BLOCKERS: tuple[str, ...] = (
    "Prince of Wales",
    "Beth Israel",
    "New England",
    "South Georgia",
    "Guinea pig",
    "Guinea pigs",
    "Jordan Valley",
    "Mount Lebanon",
    "Free State of Bavaria",
    "Free State of Saxony",
    "Free State of Thuringia",
)

# Cities, read for their country (level city: a city alone does not name a country). Only
# names with one reading in affiliations; common words, surnames and names shared with known
# cities elsewhere are left out or listed in AMBIGUOUS_NAMES.
_CITY_ROWS = """
US|Atlanta;Albuquerque;Ann Arbor;Baltimore;Baton Rouge;Bethesda;Boston;Brooklyn;Bronx;Buffalo
    Burlingame;Chapel Hill;Charlottesville;Chicago;Cincinnati;Cleveland;Columbus;Dallas;Denver
    Detroit;East Lansing;Evanston;Gainesville;Honolulu;Houston;Indianapolis;Iowa City;Jacksonville
    Kansas City;La Jolla;Las Vegas;Los Angeles;Louisville;Memphis;Miami;Milwaukee;Minneapolis
    Nashville;New Haven;New Orleans;New York City;Newark;Oakland;Oklahoma City;Omaha;Orlando
    Palo Alto;Pasadena;Philadelphia;Phoenix;Pittsburgh;Raleigh;Rochester;Sacramento;Salt Lake City
    San Antonio;San Diego;San Francisco;South San Francisco;Santa Monica;Seattle;St. Louis;St Louis
    Saint Louis;Stanford;Tampa;Tucson;Winston-Salem;Silver Spring;Rockville;College Park
    Research Triangle Park;Jamaica Plain;Jersey City;Mountain View;Menlo Park;Redwood City
    Sunnyvale;Cupertino;Emeryville;Foster City;Thousand Oaks;Hershey;Galveston;Charleston;Lexington
    Little Rock;Morgantown;Portland;Fort Worth;Kennesaw;Savannah;Decatur;Bloomington;West Lafayette
    Urbana;Champaign;Maywood;Tulsa;Stillwater;Boise;Spokane;Tacoma;Anchorage;Fargo;Sioux Falls
    Knoxville;Chattanooga;Tuscaloosa;Tallahassee;Fort Lauderdale;Boca Raton;Coral Gables
    Miami Beach;Scottsdale;Tempe;Reno;Provo;Corvallis;Richland;Syracuse;Stony Brook;Valhalla
    Manhasset;New Hyde Park;Mineola;Hackensack;Piscataway;Princeton;Morristown;Rahway;Raritan
    Titusville;Plainsboro;Ridgefield;Tarrytown;Armonk;Yorktown Heights;Ithaca;Manhattan
    Staten Island;Long Island;Wilmington;Greenville;Clemson;Danville;Hartford;Farmington;Storrs
    Augusta;Amherst;Waltham;Framingham;Woburn;Springfield;Dayton;Akron;Lansing;Grand Rapids
    Kalamazoo;Royal Oak;Southfield;Madison;Marshfield;Des Moines;Wichita;Eden Prairie;Duluth
    Sioux City;Oak Ridge;Murfreesboro;Shreveport;Plano;Arlington;El Paso;Lubbock;College Station
    Las Cruces;Los Alamos;Flagstaff;Boulder;Fort Collins;Colorado Springs;Laramie;Bozeman;Missoula
    Bellevue;Beaverton;Fresno;Long Beach;Loma Linda;Rancho Mirage;Carlsbad;Chula Vista;Cherry Hill
    Bala Cynwyd;King of Prussia;State College;Berkeley;Abbott Park;North Chicago;Lake Forest
    Deerfield;Bothell;Murray Hill;Bar Harbor;Statesboro;Vidalia;Johns Creek;Macon;Valdosta
    Marietta
CA|Toronto;Montreal;Montréal;Vancouver;Ottawa;Calgary;Edmonton;Winnipeg;Quebec City;Québec City
    Saskatoon;Sherbrooke;Kelowna;Burnaby;Mississauga;Markham;Gatineau;Fredericton;Moncton
    Thunder Bay;Sudbury;Kitchener;Guelph;Oshawa;Trois-Rivières;Trois-Rivieres;Yellowknife
    Whitehorse;Iqaluit;Sainte-Anne-de-Bellevue
MX|Mexico City;Ciudad de México;Ciudad de Mexico;Monterrey;Puebla;Tijuana;Cuernavaca
    San Luis Potosí;San Luis Potosi;Querétaro;Queretaro;Morelia;Toluca;Chihuahua;Hermosillo
    Culiacán;Culiacan;Saltillo;Aguascalientes;Veracruz;Xalapa;Mexicali;Ensenada;Oaxaca;Apodaca
BR|São Paulo;Sao Paulo;Rio de Janeiro;Belo Horizonte;Porto Alegre;Curitiba;Florianópolis
    Florianopolis;Recife;Fortaleza;Brasília;Brasilia;Goiânia;Goiania;Campinas;Ribeirão Preto
    Ribeirao Preto;São Carlos;Sao Carlos;Manaus;Belém;Belem;João Pessoa;Joao Pessoa;Maceió;Maceio
    Teresina;Uberlândia;Uberlandia;Londrina;Pelotas;Passo Fundo;Niterói;Niteroi;Juiz de Fora
    Botucatu;São José do Rio Preto;Sao Jose do Rio Preto;Araraquara;Joinville;Blumenau;Ilhéus
    Ilheus;Itabuna;Viçosa;Vicosa;Campo Grande;Cuiabá;Cuiaba;Aracaju;São Luís;Sao Luis;Petrolina
    Novo Hamburgo;Santa Rita do Sapucaí;Santa Rita do Sapucai;Taua
AR|Buenos Aires;Rosario;La Plata;Mar del Plata;Tucumán;Tucuman;Bahía Blanca;Bahia Blanca
CL|Santiago de Chile;Valparaíso;Valparaiso;Temuco;Viña del Mar;Vina del Mar;Talca
CO|Bogotá;Bogota;Medellín;Medellin;Cali;Barranquilla;Bucaramanga;Cartagena de Indias;Manizales
PE|Arequipa;Cusco
EC|Quito;Guayaquil
VE|Caracas;Maracaibo
UY|Montevideo
PY|Asunción;Asuncion
BO|Cochabamba;Santa Cruz de la Sierra
CU|Havana;La Habana
GT|Guatemala City;Ciudad de Guatemala
DO|Santo Domingo;Santiago de los Caballeros
GP|Pointe-à-Pitre;Pointe-a-Pitre
GB|Edinburgh;Glasgow;Dundee;St Andrews;Cardiff;Swansea;Belfast;Leeds;Sheffield;Nottingham;Leicester
    Southampton;Exeter;Norwich;Coventry;Keele;Stoke-on-Trent;Newcastle upon Tyne;Sunderland
    Middlesbrough;Huddersfield;Salford;Stockport;Wolverhampton;Guildford;Chelmsford;Colchester
    Luton;Watford;Hertfordshire;Bath;Bournemouth;Chichester;Cambridgeshire;Oxfordshire;Sussex
    Yorkshire;Lancashire;Derby;Loughborough;Milton Keynes;Uxbridge;Harrow;Wembley;Ninewells
    Inverness;Stirling;Paisley;Wrexham;Aberystwyth;Chertsey;Torquay;Cheltenham;Hereford;Shrewsbury
    Telford;Crewe;Warrington;Wigan;Blackpool;Darlington;Harrogate;Doncaster;Rotherham;Barnsley
    Grimsby;Scunthorpe;Stevenage;Welwyn Garden City;Basingstoke;Swindon;Slough;Maidstone
    Tunbridge Wells;Dartford;Hinxton;Buckinghamshire;Edgbaston
IE|Cork;Galway;Limerick;Maynooth;Waterford;Sligo
FR|Paris;Lyon;Marseille;Toulouse;Bordeaux;Lille;Nantes;Strasbourg;Montpellier;Rennes;Grenoble;Nice
    Rouen;Caen;Angers;Tours;Dijon;Reims;Amiens;Limoges;Clermont-Ferrand;Poitiers;Besançon;Besancon
    Villejuif;Créteil;Creteil;Saint-Étienne;Saint-Etienne;Le Kremlin-Bicêtre;Le Kremlin-Bicetre
    Bobigny;Boulogne-Billancourt;Gif-sur-Yvette;Palaiseau;Sophia Antipolis;Orsay;Évry;Evry
    Versailles;Nîmes;Nimes;Pessac;Vandoeuvre-lès-Nancy;Vandoeuvre-les-Nancy;Montrouge
    Neuilly-sur-Seine;Suresnes;Clichy;Garches
DE|Berlin;Munich;München;Muenchen;Hamburg;Cologne;Köln;Koeln;Frankfurt;Frankfurt am Main;Düsseldorf
    Dusseldorf;Duesseldorf;Stuttgart;Leipzig;Dresden;Hannover;Bonn;Mainz;Tübingen;Tubingen
    Tuebingen;Freiburg;Würzburg;Wurzburg;Wuerzburg;Göttingen;Gottingen;Goettingen;Münster;Muenster
    Essen;Aachen;Erlangen;Kiel;Lübeck;Lubeck;Luebeck;Ulm;Jena;Halle;Magdeburg;Rostock;Greifswald
    Regensburg;Mannheim;Karlsruhe;Bochum;Dortmund;Bremen;Marburg;Giessen;Gießen;Homburg;Saarbrücken
    Saarbrucken;Potsdam;Augsburg;Oldenburg;Bielefeld;Neuherberg;Darmstadt;Kaiserslautern;Ingolstadt
    Nuremberg;Nürnberg;Nurnberg;Wiesbaden;Krefeld;Wuppertal;Duisburg;Ludwigshafen;Mönchengladbach
    Siegen;Paderborn;Osnabrück;Osnabruck;Braunschweig;Kassel;Fulda;Bayreuth;Bamberg;Passau;Konstanz
    Bad Nauheim;Bad Oeynhausen;Planegg;Martinsried;Garching;Erfurt;Chemnitz;Cottbus;Witten;Hanau
    Herne;Neu-Ulm
NL|Amsterdam;Rotterdam;Utrecht;Leiden;Groningen;Nijmegen;Maastricht;Eindhoven;The Hague;Den Haag
    Delft;Enschede;Tilburg;Zwolle;Arnhem;Breda;Leeuwarden;Amersfoort;Hilversum;Zoetermeer;Haarlem
    Almere;Apeldoorn;Deventer;Veldhoven;Nieuwegein;Wageningen;Heerlen;Sittard;Dordrecht;Alkmaar
    Bilthoven
BE|Brussels;Bruxelles;Brussel;Leuven;Louvain;Ghent;Gent;Antwerp;Antwerpen;Liège;Liege;Namur;Bruges
    Brugge;Hasselt;Mons;Charleroi;Kortrijk;Edegem;Louvain-la-Neuve;Woluwe
LU|Esch-sur-Alzette;Strassen
CH|Zurich;Zürich;Geneva;Genève;Geneve;Basel;Bern;Berne;Lausanne;Lugano;St. Gallen;St Gallen
    Fribourg;Lucerne;Luzern;Winterthur;Neuchâtel;Neuchatel;Bellinzona;Chur;Aarau;Allschwil;Rotkreuz
    Schlieren;Dübendorf;Dubendorf;Wädenswil;Wadenswil;Schwerzenbach
AT|Wien;Graz;Innsbruck;Salzburg;Linz;Klagenfurt;Krems;Hagenberg
IT|Roma;Milan;Milano;Napoli;Turin;Torino;Firenze;Bologna;Genoa;Genova;Padua;Padova;Pisa;Siena;Bari
    Palermo;Catania;Messina;Cagliari;Sassari;Perugia;Ancona;Modena;Parma;Pavia;Brescia;Bergamo
    Trieste;Udine;Trento;Bolzano;Ferrara;Reggio Emilia;Novara;Varese;Monza;Salerno;Foggia;Lecce
    Catanzaro;Chieti;Pescara;L'Aquila;Rozzano;Pozzilli;Fisciano;Baronissi;Benevento;Caserta
    Campobasso;Potenza;Cosenza;Avellino;Rimini;Ravenna;Forlì;Forli;Cesena;Piacenza;Cremona;Mantova
    Lodi;Lecco;Como;Vicenza;Treviso;Venezia;Rovigo;Pordenone;Arezzo;Livorno;Lucca;Pistoia;Prato
    Viterbo;Frosinone;Terni;Macerata;Camerino;Urbino;Sesto San Giovanni;San Donato Milanese;Negrar
    Castellanza;Casamassima;Capua;Spoltore;Veruno
ES|Madrid;Barcelona;Seville;Sevilla;Zaragoza;Málaga;Malaga;Bilbao;Murcia;Alicante;Valladolid;Vigo
    Gijón;Gijon;Oviedo;Pamplona;San Sebastián;San Sebastian;Donostia;Las Palmas
    Santa Cruz de Tenerife;Tenerife;Palma de Mallorca;Palma;Badajoz;Cáceres;Caceres;Jaén;Jaen
    Almería;Almeria;Huelva;Cádiz;Cadiz;Albacete;Ciudad Real;Logroño;Logrono;Lleida;Girona;Tarragona
    Reus;Castellón;Castellon;Elche;Lugo;Ourense;A Coruña;A Coruna;La Coruña;Santiago de Compostela
    Burgos;Huesca;Teruel;Segovia;Palencia;Getafe;Leganés;Leganes;Alcalá de Henares
    Alcala de Henares;Móstoles;Mostoles;Majadahonda;Alcorcón;Alcorcon;Fuenlabrada;Sabadell;Terrassa
    Badalona;L'Hospitalet de Llobregat;Hospitalet de Llobregat;Bellvitge;Granollers;Mataró;Mataro
    Manresa;Bellaterra;Cerdanyola del Vallès
PT|Lisbon;Lisboa;Porto;Oporto;Coimbra;Braga;Aveiro;Faro;Covilhã;Covilha;Évora;Evora;Guimarães
    Guimaraes;Setúbal;Setubal;Funchal;Ponta Delgada;Vila Real;Viseu;Leiria;Matosinhos;Almada
    Amadora;Oeiras;Caparica
GR|Thessaloniki;Patras;Heraklion;Ioannina;Larissa;Alexandroupolis;Volos;Chania;Piraeus
CY|Nicosia;Limassol;Larnaca
MT|Msida;Valletta
DK|Copenhagen;København;Aarhus;Århus;Odense;Aalborg;Esbjerg;Hvidovre;Herlev;Gentofte;Glostrup
    Hillerød;Hillerod;Roskilde;Køge;Koge;Vejle;Kolding;Søborg;Soborg;Bagsværd;Bagsvaerd;Måløv
    Maaloev;Lyngby;Kongens Lyngby;Frederiksberg
SE|Stockholm;Gothenburg;Göteborg;Goteborg;Malmö;Malmo;Lund;Uppsala;Linköping;Linkoping;Umeå;Umea
    Örebro;Orebro;Solna;Huddinge;Mölndal;Molndal;Västerås;Vasteras;Jönköping;Jonkoping;Karlstad
    Sundsvall;Luleå;Lulea;Halmstad;Kalmar;Växjö;Vaxjo;Gävle;Gavle;Borås;Boras;Skövde;Skovde
    Södertälje;Sodertalje
NO|Oslo;Bergen;Trondheim;Tromsø;Tromso;Stavanger;Kristiansand;Bodø;Bodo;Ålesund;Alesund;Drammen
    Lørenskog;Lorenskog;Fredrikstad;Hamar;Gjøvik;Gjovik
FI|Helsinki;Espoo;Tampere;Turku;Oulu;Kuopio;Jyväskylä;Jyvaskyla;Lahti;Vantaa;Joensuu;Seinäjoki
    Seinajoki
IS|Reykjavik;Reykjavík
EE|Tallinn;Tartu
LV|Riga
LT|Vilnius;Kaunas;Klaipėda;Klaipeda
PL|Warsaw;Warszawa;Kraków;Krakow;Cracow;Wrocław;Wroclaw;Poznań;Poznan;Gdańsk;Gdansk;Łódź;Lodz
    Lublin;Katowice;Szczecin;Bydgoszcz;Białystok;Bialystok;Rzeszów;Rzeszow;Olsztyn;Opole;Zabrze
    Gliwice;Sosnowiec;Kielce;Toruń;Torun
CZ|Prague;Praha;Brno;Ostrava;Olomouc;Plzeň;Plzen;Pilsen;Hradec Králové;Hradec Kralove
    České Budějovice;Ceske Budejovice;Pardubice;Liberec;Zlín;Zlin
SK|Bratislava;Košice;Kosice;Nitra;Žilina;Zilina;Banská Bystrica;Banska Bystrica
HU|Budapest;Debrecen;Szeged;Pécs;Pecs;Győr;Gyor;Miskolc;Veszprém;Veszprem
SI|Ljubljana;Maribor;Koper
HR|Zagreb;Rijeka;Osijek
RS|Belgrade;Beograd;Novi Sad;Kragujevac
BA|Sarajevo;Banja Luka;Tuzla;Mostar
ME|Podgorica
MK|Skopje;Bitola
AL|Tirana
XK|Pristina;Prishtina
BG|Plovdiv;Varna;Pleven
RO|Bucharest;București;Bucuresti;Cluj-Napoca;Cluj Napoca;Iași;Iasi;Timișoara;Timisoara;Târgu Mureș
    Targu Mures;Craiova;Constanța;Constanta;Sibiu;Oradea;Brașov;Brasov;Galați;Galati
MD|Chișinău;Chisinau
UA|Kyiv;Kiev;Kharkiv;Lviv;Odesa;Odessa;Dnipro;Zaporizhzhia;Vinnytsia;Ivano-Frankivsk;Ternopil
    Poltava;Chernivtsi;Uzhhorod
BY|Minsk;Vitebsk;Grodno;Gomel
RU|Novosibirsk;Kazan;Tomsk;Yekaterinburg;Ekaterinburg;Samara;Nizhny Novgorod;Krasnoyarsk
    Rostov-on-Don;Ufa;Voronezh;Volgograd;Omsk;Chelyabinsk;Irkutsk;Tyumen;Saratov;Krasnodar
    Vladivostok;Skolkovo;Innopolis;Kemerovo;Barnaul;Yaroslavl;Izhevsk;Ryazan;Smolensk;Arkhangelsk
    Khabarovsk;Kaliningrad
TR|Istanbul;İstanbul;Ankara;Izmir;İzmir;Bursa;Antalya;Konya;Adana;Kayseri;Eskişehir;Eskisehir
    Samsun;Trabzon;Erzurum;Diyarbakır;Diyarbakir;Gaziantep;Malatya;Denizli;Sakarya;Kocaeli;Edirne
    Manisa;Mersin;Elazığ;Elazig;Sivas;Isparta;Afyonkarahisar;Tokat;Bolu;Düzce;Duzce;Zonguldak
    Kırıkkale;Kirikkale;Çanakkale;Canakkale;Muğla;Mugla;Hatay;Kütahya;Kutahya;Rize;Giresun;Karabük
    Karabuk;Uşak;Usak;Aksaray;Niğde;Nigde;Kahramanmaraş;Kahramanmaras;Şanlıurfa;Sanliurfa;Mardin
    Adıyaman;Adiyaman;Erzincan;Kırşehir;Kirsehir;Yozgat;Çorum;Corum;Amasya;Kastamonu;Tekirdağ
    Tekirdag;Balıkesir;Balikesir;Bilecik;Osmaniye
GE|Tbilisi;Batumi;Kutaisi
AM|Yerevan
AZ|Baku
KZ|Almaty;Astana;Nur-Sultan;Karaganda;Shymkent;Aktobe;Semey
UZ|Tashkent;Samarkand;Bukhara;Andijan
KG|Bishkek
TJ|Dushanbe
TM|Ashgabat
MN|Ulaanbaatar;Ulan Bator
IL|Tel Aviv;Jerusalem;Haifa;Beer Sheva;Beersheba;Be'er Sheva;Ramat Gan;Petah Tikva;Petach Tikva
    Holon;Rehovot;Herzliya;Ra'anana;Raanana;Kfar Saba;Netanya;Ashkelon;Ashdod;Safed;Afula;Hadera
    Rishon LeZion;Tel Hashomer;Zerifin
PS|Ramallah;Nablus;Gaza City;Jenin;Birzeit;Abu Dis
JO|Amman;Irbid;Zarqa
LB|Beirut;Byblos;Sidon;Saida;Zahle;Baabda
SY|Damascus;Aleppo;Latakia;Homs
IQ|Baghdad;Basrah;Basra;Mosul;Erbil;Sulaymaniyah;Sulaimani;Kirkuk;Najaf;Karbala;Duhok;Kufa
    Nasiriyah;Diwaniyah;Ramadi;Tikrit
IR|Tehran;Teheran;Mashhad;Isfahan;Esfahan;Shiraz;Tabriz;Ahvaz;Ahwaz;Kerman;Kermanshah;Yazd;Qazvin
    Rasht;Urmia;Hamadan;Zahedan;Babol;Gorgan;Arak;Zanjan;Semnan;Ardabil;Bandar Abbas;Bushehr;Kashan
    Qom;Birjand;Sanandaj;Yasuj;Shahrekord;Khorramabad;Bojnurd;Sabzevar;Neyshabur;Rafsanjan;Jahrom
    Dezful;Abadan;Shahroud;Shahrood;Karaj
SA|Riyadh;Jeddah;Jiddah;Mecca;Makkah;Madinah;Al-Madinah;Dammam;Khobar;Al Khobar;Al-Khobar;Dhahran
    Taif;Abha;Tabuk;Buraidah;Qassim;Al-Qassim;Ha'il;Jazan;Jizan;Najran;Al-Ahsa;Al Ahsa;Hofuf
    Al-Kharj;Al Kharj;Thuwal;Arar;Sakaka;Al-Jouf;Al Jouf;Qatif;Yanbu;Jubail;Unaizah;Al-Baha;Al Baha
    Bisha;Majmaah;Al-Majmaah;Shaqra;Dawadmi;Rabigh
AE|Abu Dhabi;Dubai;Sharjah;Al Ain;Ajman;Ras Al Khaimah;Fujairah
QA|Doha;Al Rayyan
KW|Kuwait City;Safat;Jabriya;Shuwaikh
BH|Manama;Sakhir;Muharraq
OM|Muscat;Seeb;Sohar;Nizwa;Salalah
YE|Sana'a;Sanaa;Aden;Taiz;Hodeidah
EG|Cairo;Giza;Mansoura;Al Mansoura;El Mansoura;Assiut;Asyut;Zagazig;Tanta;Ismailia;Suez;Port Said
    Sohag;Minia;El Minia;Beni Suef;Beni-Suef;Benha;Banha;Fayoum;Faiyum;Qena;Aswan;Luxor
    Kafr El Sheikh;Kafrelsheikh;Damanhour;Shebin El Kom;Shibin El Kom;Menoufia;Damietta;Sadat City
    New Cairo;Helwan;Nasr City;Heliopolis;Borg El Arab
LY|Benghazi;Misrata;Sabha;Zawiya
TN|Tunis;Sfax;Sousse;Monastir;Mahdia;Gabès;Gabes;Bizerte;Kairouan;Manouba;Ben Arous
DZ|Algiers;Alger;Oran;Annaba;Sétif;Setif;Blida;Batna;Tlemcen;Béjaïa;Bejaia;Tizi Ouzou
    Sidi Bel Abbès;Sidi Bel Abbes;Biskra;Mostaganem;Chlef;Boumerdès;Boumerdes;Ouargla
MA|Rabat;Casablanca;Marrakech;Marrakesh;Fez;Fès;Fes;Meknes;Meknès;Tangier;Tanger;Agadir;Oujda
    Kenitra;Kénitra;Tetouan;Tétouan;El Jadida;Settat;Beni Mellal;Errachidia;Ben Guerir;Mohammedia
    Khouribga;Nador;Al Hoceima;Ifrane
SD|Khartoum;Omdurman;Khartoum North;Wad Medani;Port Sudan;Kassala;El Obeid;Gezira
SS|Juba
ET|Addis Ababa;Gondar;Bahir Dar;Mekelle;Jimma;Hawassa;Harar;Dire Dawa;Dessie;Debre Markos
    Debre Tabor;Arba Minch;Wolaita Sodo;Adama;Debre Berhan;Debre Birhan;Haramaya;Bule Hora;Aksum
    Woldia;Jigjiga;Gambella;Assosa;Wolkite;Wachemo;Mettu;Nekemte;Shashemene;Asella;Bishoftu
    Injibara;Dilla
ER|Asmara
SO|Mogadishu;Hargeisa;Garowe;Bosaso
KE|Nairobi;Mombasa;Kisumu;Eldoret;Nakuru;Kericho;Kakamega;Nyeri;Thika;Machakos;Kilifi;Kisii;Embu
    Kitui;Garissa;Malindi
UG|Kampala;Mbarara;Gulu;Entebbe;Jinja;Mbale;Fort Portal;Masaka;Kabale;Soroti;Arua;Hoima;Mukono
    Wakiso;Busitema;Kyambogo
TZ|Dar es Salaam;Dodoma;Arusha;Mwanza;Moshi;Mbeya;Morogoro;Zanzibar;Tanga;Bugando;Kilimanjaro
    Ifakara;Iringa
RW|Kigali;Butare;Huye;Musanze;Rwamagana
BI|Bujumbura;Gitega
CD|Kinshasa;Lubumbashi;Bukavu;Goma;Kisangani;Mbuji-Mayi;Kananga
CG|Brazzaville;Pointe-Noire
GA|Libreville;Franceville
CM|Yaoundé;Yaounde;Douala;Buea;Bamenda;Dschang;Ngaoundéré;Ngaoundere;Bafoussam;Garoua;Maroua
NG|Lagos;Abuja;Ibadan;Kano;Enugu;Benin City;Port Harcourt;Ile-Ife;Ile Ife;Zaria;Jos;Ilorin;Calabar
    Nnewi;Sokoto;Maiduguri;Owerri;Abeokuta;Ogbomoso;Osogbo;Akure;Ado-Ekiti;Ado Ekiti;Uyo;Awka
    Nsukka;Kaduna;Makurdi;Abakaliki;Umuahia;Yola;Gombe;Bauchi;Katsina;Lokoja;Asaba;Warri;Ekpoma
    Sagamu;Ijebu-Ode;Ikeja;Idi-Araba;Ikorodu;Oyo
GH|Accra;Kumasi;Tamale;Cape Coast;Legon;Sunyani;Koforidua;Takoradi;Tema;Winneba;Navrongo;Kintampo
    Korle Bu
CI|Abidjan;Yamoussoukro;Bouaké;Bouake
SN|Dakar;Thiès;Thies
BF|Ouagadougou;Bobo-Dioulasso
ML|Bamako
NE|Niamey
BJ|Cotonou;Porto-Novo;Abomey-Calavi
TG|Lomé;Lome
GN|Conakry
SL|Freetown
LR|Monrovia
GM|Banjul;Serrekunda
MR|Nouakchott
TD|N'Djamena;Ndjamena
CF|Bangui
AO|Luanda;Huambo;Benguela
ZM|Lusaka;Ndola;Kitwe
ZW|Harare;Bulawayo;Gweru;Mutare
MW|Lilongwe;Blantyre;Zomba;Mzuzu
MZ|Maputo;Nampula
NA|Windhoek
BW|Gaborone;Francistown
ZA|Johannesburg;Cape Town;Pretoria;Durban;Port Elizabeth;Gqeberha;Bloemfontein;Stellenbosch;Soweto
    Pietermaritzburg;Polokwane;Mthatha;Makhanda;Grahamstown;Potchefstroom;Tygerberg;Parktown
    Braamfontein;Rondebosch;Mafikeng;Mahikeng;Thohoyandou;Mbombela;Nelspruit;Vanderbijlpark
    Ga-Rankuwa;Medunsa
LS|Maseru
SZ|Mbabane;Manzini
MG|Antananarivo
MU|Port Louis;Reduit;Réduit
PK|Karachi;Lahore;Islamabad;Rawalpindi;Peshawar;Faisalabad;Multan;Quetta;Sialkot;Gujranwala
    Bahawalpur;Sargodha;Abbottabad;Jamshoro;Nawabshah;Larkana;Sukkur;Mardan;Gujrat;Dera Ismail Khan
    Kohat;Bannu;Muzaffarabad;Taxila;Wah Cantt;Sahiwal;Okara;Rahim Yar Khan;Dera Ghazi Khan;Jhelum
    Haripur;Mansehra;Gilgit;Skardu;Khairpur;Tando Jam;Swabi;Charsadda;Nowshera;Chitral;Malakand
    Khuzdar;Turbat;Gwadar
AF|Kabul;Herat;Kandahar;Mazar-i-Sharif;Jalalabad
IN|New Delhi;Delhi;Mumbai;Bombay;Bangalore;Bengaluru;Chennai;Madras;Kolkata;Calcutta;Pune;Ahmedabad
    Jaipur;Lucknow;Chandigarh;Cochin;Thiruvananthapuram;Trivandrum;Coimbatore;Madurai;Vellore
    Manipal;Mangalore;Mangaluru;Mysore;Mysuru;Bhopal;Indore;Nagpur;Bhubaneswar;Cuttack;Patna;Ranchi
    Guwahati;Dehradun;Varanasi;Allahabad;Prayagraj;Kanpur;Noida;Greater Noida;Gurgaon;Gurugram
    Faridabad;Ghaziabad;Meerut;Agra;Aligarh;Amritsar;Ludhiana;Jalandhar;Patiala;Jammu;Srinagar
    Shimla;Rishikesh;Raipur;Bilaspur;Visakhapatnam;Vijayawada;Guntur;Tirupati;Warangal;Secunderabad
    Kakinada;Rajahmundry;Nellore;Kurnool;Anantapur;Tiruchirappalli;Trichy;Tirunelveli;Thanjavur
    Kozhikode;Calicut;Thrissur;Kottayam;Kollam;Kannur;Hubli;Dharwad;Belgaum;Belagavi;Davangere
    Gulbarga;Kalaburagi;Udupi;Surat;Vadodara;Baroda;Rajkot;Gandhinagar;Bhavnagar;Jamnagar;Jodhpur
    Udaipur;Ajmer;Bikaner;Pilani;Gwalior;Jabalpur;Ujjain;Aurangabad;Nashik;Kolhapur;Solapur;Sangli
    Wardha;Nanded;Amravati;Akola;Jalgaon;Navi Mumbai;Thane;Lonavala;Panaji;Durgapur;Kharagpur
    Asansol;Siliguri;Howrah;Shillong;Imphal;Agartala;Aizawl;Kohima;Itanagar;Gangtok;Silchar
    Dibrugarh;Tezpur;Jorhat;Rourkela;Sambalpur;Berhampur;Jamshedpur;Dhanbad;Bokaro;Muzaffarpur
    Bhagalpur;Gorakhpur;Bareilly;Moradabad;Saharanpur;Roorkee;Haridwar;Jhansi;Mathura;Sonipat
    Rohtak;Hisar;Karnal;Ambala;Panipat;Kurukshetra;Mohali;Bathinda;Phagwara;Tekkali;Rajampet
    Amaravati;Bhimavaram
LK|Colombo;Kandy;Peradeniya;Galle;Jaffna;Kelaniya;Ragama;Nugegoda;Moratuwa;Anuradhapura;Kurunegala
    Batticaloa;Matara;Ratnapura;Sri Jayewardenepura
NP|Kathmandu;Lalitpur;Pokhara;Dharan;Biratnagar;Dhulikhel;Chitwan;Butwal;Nepalgunj;Bhaktapur
    Kirtipur
BT|Thimphu
BD|Dhaka;Chittagong;Chattogram;Rajshahi;Khulna;Sylhet;Barisal;Mymensingh;Rangpur;Comilla;Cumilla
    Gazipur;Savar;Noakhali;Bogura;Bogra;Jessore;Jashore;Dinajpur;Tangail;Kushtia;Pabna;Faridpur
    Sirajganj;Narayanganj;Gopalganj
MM|Yangon;Rangoon;Mandalay;Naypyidaw;Nay Pyi Taw
TH|Bangkok;Chiang Mai;Khon Kaen;Songkhla;Hat Yai;Phitsanulok;Nakhon Pathom;Nakhon Ratchasima
    Ubon Ratchathani;Chiang Rai;Pathum Thani;Nonthaburi;Salaya;Samut Prakan;Chonburi;Chon Buri
    Maha Sarakham;Mahasarakham;Phayao;Nakhon Si Thammarat;Surat Thani;Udon Thani;Rangsit;Lampang
    Pattani;Phuket;Rayong;Saraburi;Ayutthaya;Nakhon Nayok
KH|Phnom Penh;Siem Reap
LA|Vientiane
VN|Hanoi;Ha Noi;Ho Chi Minh City;Ho Chi Minh;Saigon;Da Nang;Danang;Hai Phong;Haiphong;Can Tho
    Thai Nguyen;Nha Trang
MY|Kuala Lumpur;Petaling Jaya;Shah Alam;Subang Jaya;Serdang;Bangi;Cyberjaya;Putrajaya;Johor Bahru
    Ipoh;Kota Kinabalu;Kuching;Kota Bharu;Kuantan;Kuala Terengganu;Seremban;Nilai;Alor Setar;Sintok
    Kubang Kerian;Sungai Buloh;Kajang;Skudai;Batu Pahat;Gombak;Seri Iskandar;Tronoh
    Bandar Baru Bangi;Semenyih;Sepang;Arau;Kampar;Sibu;Miri
SG|Kent Ridge
ID|Jakarta;Bandung;Surabaya;Yogyakarta;Semarang;Medan;Makassar;Denpasar;Malang;Padang;Palembang
    Depok;Bogor;Surakarta;Pekanbaru;Banda Aceh;Manado;Pontianak;Banjarmasin;Samarinda;Balikpapan
    Mataram;Kupang;Jayapura;Ambon;Purwokerto;Jember;Tangerang;Bekasi;Serang;Cirebon;Tasikmalaya
    Sumedang;Jatinangor;Salatiga;Magelang;Kediri;Madiun;Banyuwangi;Bandar Lampung;Jambi;Bengkulu
    Palu;Kendari;Gorontalo;Ternate;Sorong
PH|Manila;Quezon City;Makati;Cebu;Cebu City;Davao;Davao City;Iloilo;Iloilo City;Baguio;Pasig;Taguig
    Mandaluyong;Pasay;Los Baños;Los Banos;Cagayan de Oro;Bacolod;Zamboanga;Tacloban;Dumaguete
    Legazpi;Muntinlupa;Parañaque;Paranaque;Marikina;Caloocan;Antipolo;Dasmariñas;Dasmarinas
    Angeles City;Diliman
BN|Bandar Seri Begawan;Gadong
TL|Dili
JP|Tokyo;Osaka;Kyoto;Yokohama;Nagoya;Sapporo;Kobe;Fukuoka;Sendai;Hiroshima;Chiba;Saitama;Kawasaki
    Niigata;Okayama;Kumamoto;Kagoshima;Kanazawa;Nagasaki;Tsukuba;Hamamatsu;Shizuoka;Gifu;Mie
    Wakayama;Nara;Otsu;Kurashiki;Tokushima;Oita;Naha;Okinawa;Aomori;Hirosaki;Akita;Morioka
    Fukushima;Koriyama;Utsunomiya;Maebashi;Mito;Kofu;Toyama;Fukui;Tottori;Yonago;Matsue;Izumo
    Kitakyushu;Kurume;Sagamihara;Hachioji;Mitaka;Bunkyo;Bunkyo-ku;Shinjuku;Shinjuku-ku;Minato-ku
    Chuo-ku;Shibuya;Shibuya-ku;Itabashi;Setagaya;Meguro;Suita;Toyonaka;Hirakata;Takatsuki;Moriguchi
    Kashiwa;Funabashi;Matsudo;Tokorozawa;Kawagoe;Koshigaya;Isehara;Atsugi;Yokosuka;Kamakura
    Hiratsuka;Odawara;Numazu;Toyoake;Nagakute;Obu;Asahikawa;Hakodate;Obihiro;Kushiro;Kitami;Hyogo
    Nishinomiya;Amagasaki;Himeji;Kanagawa;Aichi;Hokkaido;Tochigi;Ibaraki;Gunma;Shiga;Ehime;Kagawa
    Yamanashi;Iwate;Miyagi;Kyushu;Shikoku;Honshu;Shimotsuke;Iizuka;Kasugai;Iruma;Shimane
KR|Seoul;Busan;Pusan;Incheon;Daegu;Taegu;Daejeon;Taejon;Gwangju;Kwangju;Ulsan;Suwon;Seongnam;Goyang
    Yongin;Bucheon;Ansan;Cheongju;Chuncheon;Wonju;Jeonju;Cheonan;Jeju;Pohang;Gangneung;Iksan;Gimhae
    Changwon;Jinju;Yangsan;Uijeongbu;Hwaseong;Pyeongtaek;Gumi;Andong;Gyeongsan;Gunsan;Mokpo
    Suncheon;Yeosu;Sejong;Hwasun;Bundang;Ilsan;Gangnam;Gangnam-gu;Songpa-gu;Jongno-gu;Seodaemun-gu
    Seongbuk-gu;Mapo-gu;Gwanak-gu;Dongdaemun-gu;Seocho-gu;Yangcheon-gu;Ochang;Osong;Gwacheon;Hanam
    Guri;Namyangju;Paju;Gimpo;Siheung;Gwangmyeong;Osan;Icheon;Asan;Seosan;Gongju;Chungju;Gyeongju
    Chilgok;Miryang;Tongyeong;Geoje;Naju;Gwangyang
KP|Pyongyang
CN|Beijing;Peking;Shanghai;Guangzhou;Shenzhen;Tianjin;Chongqing;Wuhan;Chengdu;Hangzhou;Nanjing
    Xi'an;Xian;Shenyang;Harbin;Changsha;Jinan;Qingdao;Zhengzhou;Dalian;Suzhou;Xiamen;Fuzhou;Kunming
    Hefei;Nanchang;Nanning;Guiyang;Lanzhou;Taiyuan;Shijiazhuang;Changchun;Urumqi;Ürümqi;Hohhot
    Yinchuan;Xining;Haikou;Lhasa;Ningbo;Wenzhou;Wuxi;Changzhou;Nantong;Xuzhou;Yangzhou;Zhenjiang
    Yancheng;Huai'an;Lianyungang;Taizhou;Shaoxing;Jiaxing;Huzhou;Jinhua;Quzhou;Lishui;Zhoushan
    Foshan;Dongguan;Zhuhai;Shantou;Zhanjiang;Jiangmen;Huizhou;Zhaoqing;Maoming;Meizhou;Shaoguan
    Qingyuan;Jieyang;Chaozhou;Yantai;Weifang;Zibo;Jining;Linyi;Weihai;Liaocheng;Dezhou;Binzhou;Heze
    Tai'an;Taian;Rizhao;Zaozhuang;Dongying;Luoyang;Kaifeng;Xinxiang;Pingdingshan;Jiaozuo;Zhumadian
    Xinyang;Shangqiu;Zhoukou;Luohe;Xuchang;Sanmenxia;Puyang;Yichang;Xiangyang;Jingzhou;Shiyan
    Huangshi;Xiaogan;Jingmen;Ezhou;Huanggang;Xianning;Suizhou;Enshi;Zhuzhou;Xiangtan;Hengyang
    Yueyang;Changde;Shaoyang;Yiyang;Chenzhou;Yongzhou;Huaihua;Loudi;Zhangjiajie;Mianyang;Deyang
    Nanchong;Luzhou;Yibin;Zigong;Leshan;Dazhou;Suining;Neijiang;Guangyuan;Ya'an;Bazhong;Panzhihua
    Zunyi;Anshun;Liuzhou;Guilin;Wuzhou;Beihai;Baise;Qinzhou;Qujing;Yuxi;Zhaotong;Baoding;Tangshan
    Handan;Cangzhou;Xingtai;Langfang;Hengshui;Zhangjiakou;Chengde;Qinhuangdao;Changzhi;Jinzhong
    Linfen;Yuncheng;Jincheng;Anshan;Fushun;Benxi;Dandong;Jinzhou;Yingkou;Fuxin;Liaoyang;Tieling
    Huludao;Jilin City;Siping;Tonghua;Yanji;Yanbian;Baicheng;Songyuan;Daqing;Qiqihar;Mudanjiang
    Jiamusi;Jixi;Hegang;Heihe;Baotou;Chifeng;Tongliao;Ordos;Hulunbuir;Wuhu;Bengbu;Huainan;Ma'anshan
    Huaibei;Tongling;Anqing;Huangshan;Fuyang;Lu'an;Bozhou;Chizhou;Xuancheng;Ganzhou;Jiujiang
    Shangrao;Yichun;Ji'an;Pingxiang;Xinyu;Jingdezhen;Quanzhou;Zhangzhou;Putian;Sanming;Nanping
    Longyan;Ningde;Baoji;Xianyang;Weinan;Yan'an;Hanzhong;Ankang;Shangluo;Tongchuan;Tianshui;Jiuquan
    Zhangye;Wuwei;Dingxi;Pingliang;Longnan;Karamay;Kashgar;Shihezi;Korla;Hotan;Sanya;Danzhou
    Qionghai;Changping;Haidian;Dongcheng;Xicheng;Fengtai;Xuhui;Pudong;Minhang;Huangpu;Yangpu
    Jing'an;Songjiang;Jiading;Fengxian;Qingpu;Yuhang;Xiaoshan;Binjiang;Xihu;Gulou;Xuanwu;Qinhuai
    Jianye;Jiangning;Tianhe;Yuexiu;Haizhu;Panyu;Baiyun;Futian;Luohu;Longgang;Bao'an;Wuchang;Hankou
    Jianghan;Qiaokou;Hongshan;Jiangxia;Wuhou;Shuangliu;Pidu;Wenjiang;Yuzhong;Shapingba;Jiulongpo
    Beibei
HK|Kowloon;Shatin;Sha Tin;Pokfulam;Pok Fu Lam;Tsuen Wan;Kwun Tong;Tuen Mun;Tai Po;Wan Chai;Mong Kok
    Hung Hom;Tseung Kwan O;Clear Water Bay;Chai Wan;Lai Chi Kok;Sham Shui Po;Yau Ma Tei
    Kowloon Tong;Kowloon City;Causeway Bay;Tsim Sha Tsui;Ma On Shan;Fanling;Sheung Shui;Yuen Long
    Tin Shui Wai;Kwai Chung;Tsing Yi;Lantau;New Territories
MO|Taipa;Coloane
TW|Taipei;New Taipei;New Taipei City;Taichung;Kaohsiung;Kaoshiung;Tainan;Taoyuan;Hsinchu;Hsin-Chu
    Keelung;Chiayi;Changhua;Hualien;Taitung;Yilan;Miaoli;Nantou;Pingtung;Yunlin;Penghu;Kinmen
    Douliu;Puli;Zhubei;Chungli;Zhongli;Banqiao;Tamsui;Danshui;Xinzhuang;Sanchong;Tucheng;Xindian
    Linkou;Guishan;Kweishan;Gueishan;Tao-Yuan;Taipei City;Taichung City;Kaohsiung City;Tainan City
    Taoyuan City;Hsinchu City;Chiayi City;Keelung City;Beitou;Shilin;Neihu;Wanhua;Zhongzheng
    Tai-Chung;Shalu;Niaosong;Fengyuan;Dalin;Lukang;Yuanlin;Puzi;Erlin
AU|Brisbane;Adelaide;Canberra;Hobart;Darwin;Gold Coast;Wollongong;Geelong;Townsville;Cairns
    Toowoomba;Ballarat;Bendigo;Launceston;Parkville;Randwick;Camperdown;Westmead;Macquarie Park
    St Leonards;North Sydney;Darlinghurst;Kogarah;Campbelltown;Herston;Woolloongabba;Bundoora
    Burwood;Prahran;Box Hill;Frankston;Footscray;Nedlands;Joondalup;Elizabeth Vale;Mawson Lakes
    Wagga Wagga;Armidale;Lismore;Albury;Dubbo;Rockhampton;Bundaberg;Sunshine Coast;Sippy Downs
    Maroochydore;Alice Springs
NZ|Auckland;Wellington;Christchurch;Dunedin;Palmerston North;Tauranga;Invercargill;Rotorua
    Whangarei;New Plymouth
FJ|Suva
PG|Port Moresby;Goroka;Lae
"""

# Names with more than one reading: (candidates, the reading used when context settles nothing
# (None: the mention stays ambiguous), level). Context is any other place the text names.
AMBIGUOUS_NAMES: dict[str, tuple[tuple[str, ...], str | None, str]] = {
    "Georgia": (("US", "GE"), None, "country"),          # the US state or the country
    "Macedonia": (("MK", "GR"), None, "country"),        # North Macedonia, or the Greek region
    "St Lucia": (("LC", "AU"), "LC", "country"),         # the country, or St Lucia, Brisbane
    "Benin": (("BJ", "NG"), "BJ", "country"),            # the country, or Benin City, Nigeria
    "Victoria": (("AU", "CA", "SC", "MT"), None, "subdivision"),  # AU state; BC; Seychelles
    "Jersey": (("JE", "US"), None, "country"),           # the Channel Island; Jersey Shore NJ
    "Lebanon": (("LB", "US"), "LB", "country"),          # Lebanon NH, PA are written with state
    "Congo": (("CG", "CD"), None, "country"),
    "New Brunswick": (("CA", "US"), None, "subdivision"),  # the province, or New Brunswick NJ
    "Punjab": (("IN", "PK"), None, "subdivision"),
    "Kashmir": (("IN", "PK"), None, "subdivision"),
    "Trinidad": (("TT", "CU", "BO"), None, "country"),
    "Granada": (("ES", "NI"), None, "city"),
    "Cordoba": (("ES", "AR", "MX"), None, "city"),
    "Córdoba": (("ES", "AR", "MX"), None, "city"),
    "Valencia": (("ES", "VE"), None, "city"),
    "London": (("GB", "CA"), "GB", "city"),              # London, Ontario names its province
    "Manchester": (("GB", "US"), "GB", "city"),
    "Oxford": (("GB", "US"), "GB", "city"),
    "Bristol": (("GB", "US"), "GB", "city"),
    "Liverpool": (("GB", "AU"), "GB", "city"),
    "Aberdeen": (("GB", "US", "HK"), "GB", "city"),
    "Cambridge": (("GB", "US"), None, "city"),
    "Birmingham": (("GB", "US"), None, "city"),
    "Durham": (("GB", "US"), None, "city"),
    "Newcastle": (("GB", "AU"), None, "city"),
    "Worcester": (("US", "GB"), None, "city"),
    "Halifax": (("CA", "GB"), "CA", "city"),
    "Hamilton": (("CA", "NZ", "GB", "BM"), None, "city"),
    "Kingston": (("JM", "CA", "GB"), None, "city"),
    "Richmond": (("US", "GB", "AU", "CA"), None, "city"),
    "Burlington": (("US", "CA"), "US", "city"),
    "Aurora": (("US", "CA"), "US", "city"),
    "Lincoln": (("US", "GB", "NZ"), None, "city"),
    "Hanover": (("DE", "US"), None, "city"),
    "Heidelberg": (("DE", "AU"), "DE", "city"),          # Heidelberg, Victoria (Austin Health)
    "Vienna": (("AT", "US"), "AT", "city"),
    "Rome": (("IT", "US"), "IT", "city"),
    "Naples": (("IT", "US"), "IT", "city"),
    "Florence": (("IT", "US"), "IT", "city"),
    "Verona": (("IT", "US"), "IT", "city"),
    "Venice": (("IT", "US"), "IT", "city"),
    "Athens": (("GR", "US"), None, "city"),
    "Alexandria": (("EG", "US"), "EG", "city"),
    "Moscow": (("RU", "US"), "RU", "city"),
    "Saint Petersburg": (("RU", "US"), "RU", "city"),
    "St. Petersburg": (("RU", "US"), "RU", "city"),
    "St Petersburg": (("RU", "US"), "RU", "city"),
    "Dublin": (("IE", "US"), "IE", "city"),
    "Sydney": (("AU", "CA"), "AU", "city"),
    "Melbourne": (("AU", "US"), "AU", "city"),
    "Perth": (("AU", "GB"), "AU", "city"),
    "Santiago": (("CL", "ES", "DO"), "CL", "city"),
    "Concepción": (("CL", "PY", "AR"), None, "city"),
    "Concepcion": (("CL", "PY", "AR"), None, "city"),
    "Lima": (("PE", "US"), "PE", "city"),
    "Salamanca": (("ES", "MX"), "ES", "city"),
    "Guadalajara": (("MX", "ES"), None, "city"),
    "Cartagena": (("CO", "ES"), None, "city"),
    "San José": (("CR", "US"), None, "city"),
    "San Jose": (("CR", "US"), None, "city"),
    "León": (("ES", "MX", "NI"), None, "city"),
    "Leon": (("ES", "MX", "NI"), None, "city"),
    "Mérida": (("MX", "ES", "VE"), None, "city"),
    "Merida": (("MX", "ES", "VE"), None, "city"),
    "Toledo": (("ES", "US"), None, "city"),
    "Panama City": (("PA", "US"), None, "city"),
    "Salvador": (("BR", "SV"), None, "city"),
    "Tripoli": (("LY", "LB"), None, "city"),
    "Hyderabad": (("IN", "PK"), None, "city"),
    "Kochi": (("IN", "JP"), None, "city"),
    "Anyang": (("KR", "CN"), None, "city"),
}

# A territory written just before its sovereign takes the territory's code.
TERRITORY_OF: dict[str, str] = {
    "HK": "CN", "MO": "CN", "TW": "CN",
    "PR": "US", "GU": "US", "VI": "US", "AS": "US", "MP": "US", "UM": "US",
    "RE": "FR", "GP": "FR", "MQ": "FR", "GF": "FR", "YT": "FR", "NC": "FR", "PF": "FR",
    "PM": "FR", "BL": "FR", "MF": "FR", "WF": "FR", "TF": "FR",
    "GL": "DK", "FO": "DK",
    "GI": "GB", "BM": "GB", "IM": "GB", "JE": "GB", "GG": "GB", "KY": "GB", "VG": "GB",
    "AI": "GB", "MS": "GB", "TC": "GB", "FK": "GB", "SH": "GB", "IO": "GB",
    "CW": "NL", "AW": "NL", "SX": "NL", "BQ": "NL",
    "SJ": "NO", "BV": "NO",
    "CX": "AU", "CC": "AU", "NF": "AU", "HM": "AU",
    "CK": "NZ", "NU": "NZ", "TK": "NZ",
    "AX": "FI",
}

# Degrees: a subdivision code next to one is a degree, not a state ("PhD, MS").
DEGREES = frozenset(
    "PhD DPhil MPH MSc BSc MBBS MBChB RN BSN MSN DNP PharmD DrPH FRCP FRCPC FACP FACE CDE CDCES "
    "MBA MHS MHA MMed DSc ScD FRACP LPN APRN FNP ANP CNS DDS DMD MEng BEng MPhil FAAN FAHA FACC "
    "MSW LCSW MSCI MSCR MHSc MPP JD CCRN CRNP MSPH MPA MCh FRCS FRCSEd FRCOphth FRANZCO BPharm "
    "MPharm BPT MPT DPT OTR PsyD EdD MSEd MEd BScN MScN MRCP MRCPCH FRCPath FRCPCH FESC FACS "
    "FAAP FACEP FASN FCCP FIDSA FAANS FAAOS FARVO FEBO".split()
)

# --------------------------------------------------------------------------------------
# The lookup
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    """What a listed name or code stands for."""

    candidates: tuple[str, ...]   # ISO codes: one, or the readings of an ambiguous name
    default: str | None           # the reading used when context settles nothing
    kind: str                     # country, subdivision, city, name (ambiguous), code, blocker
    level: str                    # what it names: country, subdivision, city
    segment_only: bool = False    # a code that counts only as a segment of its own
    gives_way: bool = False       # a subdivision code that yields to another place segment


_TOKEN = re.compile(r"[^\W_]+")


def fold(text: str) -> str:
    """Lowercase, accents removed ("Österreich" -> "osterreich", "İzmir" -> "izmir")."""
    t = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in t if not unicodedata.combining(ch))


def _key(text: str) -> str:
    """A name's lookup key: its folded word tokens joined by spaces."""
    return " ".join(_TOKEN.findall(fold(text)))


def _code_key(raw: str) -> str:
    """A code as written, without dots, spaces and hyphens ("U.S.A." -> "USA")."""
    return re.sub(r"[.\s\-]", "", raw)


def _keys(name: str) -> set[str]:
    """The keys of a name and of its spellings without apostrophes ("Peoples Republic") or
    dots ("PR China")."""
    forms = {name, re.sub(r"['’]", "", name), name.replace(".", "")}
    return {k for k in map(_key, forms) if k}


NAMES: dict[str, Entry] = {}
CODES: dict[str, Entry] = {}
ALPHA3: dict[str, str] = {}
COUNTRY_NAME: dict[str, str] = {}


def _rows(block: str, joiner: str = "|") -> list[list[str]]:
    """The rows of a table block. A line indented by four spaces continues the row above it,
    joined by `joiner` (";" between names, "|" between a country's names)."""
    rows: list[str] = []
    for line in block.strip("\n").splitlines():
        if line.startswith("    ") and rows:
            rows[-1] += joiner + line.strip()
        elif line.strip():
            rows.append(line.strip())
    return [r.split("|", 1) if joiner == ";" else r.split("|") for r in rows]


def _add_name(name: str, entry: Entry) -> None:
    for k in _keys(name):
        NAMES.setdefault(k, entry)


def _build() -> None:
    for row in _rows(_COUNTRY_ROWS):
        a2, a3, names = row[0], row[1], row[2:]
        COUNTRY_NAME[a2] = names[0]
        ALPHA3[a3] = a2
        for n in names:
            _add_name(n, Entry((a2,), a2, "country", "country"))
        CODES[a3] = Entry((a2,), a2, "code", "country", segment_only=True)
    for code, a2 in SEGMENT_COUNTRY_CODES.items():
        CODES[code] = Entry((a2,), a2, "code", "country", segment_only=True)
    for code, a2 in FREE_CODES.items():
        CODES[code] = Entry((a2,), a2, "code", "country")
    for code, a2 in US_TERRITORY_CODES.items():
        CODES[code] = Entry((a2,), a2, "code", "country", segment_only=True, gives_way=True)
    for country, block in (("US", _US_STATE_ROWS), ("CA", _CA_PROVINCE_ROWS),
                           ("AU", _AU_STATE_ROWS)):
        for names, codes in _rows(block):
            for n in names.split(";"):
                _add_name(n, Entry((country,), country, "subdivision", "subdivision"))
            for c in codes.split():
                k = _code_key(c)
                cands = SHARED_SUBDIVISION_CODES.get(k, (country,))
                CODES.setdefault(k, Entry(cands, cands[0], "code", "subdivision",
                                          segment_only=True, gives_way=True))
    for country, names in _rows(_EXTRA_SUBDIVISION_ROWS, ";"):
        for n in names.split(";"):
            _add_name(n, Entry((country,), country, "subdivision", "subdivision"))
    for country, names in _rows(_CITY_ROWS, ";"):
        for n in names.split(";"):
            _add_name(n, Entry((country,), country, "city", "city"))
    # listed ambiguities and blockers replace any plain reading of the same key
    for name, (cands, default, level) in AMBIGUOUS_NAMES.items():
        for k in _keys(name):
            NAMES[k] = Entry(cands, default, "city" if level == "city" else "name", level)
    for b in BLOCKERS:
        for k in _keys(b):
            NAMES[k] = Entry((), None, "blocker", "none")


_build()


def table_conflicts() -> dict[str, list[str]]:
    """Keys that two rows of the tables give to different countries, and that no listed
    ambiguity or blocker settles (a silent first-row-wins would hide them; the tests require
    none)."""
    seen: dict[str, set[str]] = {}

    def note(name: str, country: str) -> None:
        for k in _keys(name):
            seen.setdefault(k, set()).add(country)

    for row in _rows(_COUNTRY_ROWS):
        for n in row[2:]:
            note(n, row[0])
    for country, block in (("US", _US_STATE_ROWS), ("CA", _CA_PROVINCE_ROWS),
                           ("AU", _AU_STATE_ROWS)):
        for names, _ in _rows(block):
            for n in names.split(";"):
                note(n, country)
    for block in (_EXTRA_SUBDIVISION_ROWS, _CITY_ROWS):
        for country, names in _rows(block, ";"):
            for n in names.split(";"):
                note(n, country)
    settled = {k for name in [*AMBIGUOUS_NAMES, *BLOCKERS] for k in _keys(name)}
    return {k: sorted(v) for k, v in seen.items() if len(v) > 1 and k not in settled}


# Dotted forms read as codes (a code of several tokens); author initials ("A.K.") are not.
DOTTED = frozenset(
    _code_key(c)
    for block in (_US_STATE_ROWS, _CA_PROVINCE_ROWS, _AU_STATE_ROWS)
    for _, codes in _rows(block)
    for c in codes.split()
    if "." in c
) | {"USA", "US", "UK", "PRC", "ROC", "UAE", "KSA"}
MAX_NAME_TOKENS = max(len(k.split()) for k in NAMES)
MAX_CODE_TOKENS = 4
US_STATE_CODES = frozenset(
    k for k, e in CODES.items() if e.candidates[0] == "US" and re.fullmatch(r"[A-Z]{2}", k)
)

# --------------------------------------------------------------------------------------
# Masks and postal codes
# --------------------------------------------------------------------------------------

_EMAIL = re.compile(
    r"(?i)(?:\b(?:electronic\s+address(?:es)?|e-?mails?(?:\s+address(?:es)?)?)\s*[:：]?\s*)?"
    r"(?<![\w.'])[\w.%+\-']+\s?@[\w\-]+(?:\.[\w\-]+)*"
    r"(?:\.[A-Za-z]{2,}\b|\.\s(?:com|org|net|edu|gov|cn)\b)"
)
_EMAIL_INTRO = re.compile(r"(?i)\b(?:electronic\s+address(?:es)?|e-?mails?)\s*[:：]")
_URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
_DUTCH_POSTCODE = re.compile(r"\b\d{4}\s?[A-Z]{2}\b")
_STATES = "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV "
_STATES += "NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY"


_SEP = r"(?:\s+|\s*,\s*)"   # between a state code and its postal code: a space or a comma


def _zip(codes: str) -> re.Pattern[str]:
    """A US ZIP after a state code and a space or comma ("COST Action CA18131" is not one); not
    followed by '-ddd', so a Brazilian CEP is not a ZIP."""
    states = "|".join(codes.split())
    return re.compile(rf"\b(?:{states}){_SEP}\d{{5}}(?:-\d{{4}})?(?![\d\-])")


POSTAL: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("US", _zip(_STATES)),
    # ZIPs of the US territories name the territory's own code, as their codes alone do
    ("PR", _zip("PR")),
    ("GU", _zip("GU")),
    ("VI", _zip("VI")),
    ("AU", re.compile(rf"\b(?:NSW|VIC|Vic|QLD|Qld|SA|WA|TAS|Tas|NT|ACT){_SEP}\d{{4}}(?![\d\-])")),
    ("CA", re.compile(r"\b[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTV-Z][ \-]?\d[ABCEGHJ-NPRSTV-Z]\d\b")),
    ("GB", re.compile(r"\b(?:[A-Z]{1,2}\d[A-Z\d]?|GIR)\s+\d[ABD-HJLNP-UW-Z]{2}\b")),
)
_SEGMENT_SPLIT = re.compile(r"[,;()\[\]/|]")
# A state or province code written after the city without a comma, at the end ("La Jolla CA").
_TRAILING_CODE = re.compile(r"(?<=[a-z]) ([A-Z]{2,3})\s*\.?\s*$")
# Subfields PubMed glued together, at the end: "...KaohsiungTaiwan", "...OH44106USA",
# "...New YorkNYUSA". The name must still be listed whole; only the missing space is forgiven.
_GLUED_NAME = re.compile(r"(?<=[a-z0-9])([A-Z][a-z]+(?: [A-Z][a-z]+){0,3})\W*$")
_GLUED_CODE = re.compile(r"(?<=[a-z0-9])(USA|UK)\W*$|(?<=[A-Z]{2})(USA)\W*$")
# What may stand between a territory and its sovereign: separators, digits, dots, the words
# SAR / S.A.R. / Special Administrative Region, and "of (the)": "Hong Kong, SAR, China",
# "Hong Kong S.A.R., China", "Hong Kong, Special Administrative Region, China", "Hong Kong. China".
_GAP_CHARS = r"[\s,;:()\[\]\-–/.\d]*"
_TERRITORY_GAP = re.compile(
    rf"^{_GAP_CHARS}(?:(?:SAR\b|S\.\s?A\.\s?R\b\.?|Special\s+Administrative\s+Region\b){_GAP_CHARS})?"
    r"(?:of\s+(?:the\s+)?)?$",
    re.IGNORECASE,
)
# What may stand between a place and a bracketed free code that names its country ("Taipei,
# Taiwan (R.O.C.)", "Boston, MA (USA)").
_BRACKET_GAP = re.compile(r"^[\s,;:()\[\]\-–/.\d]*$")


def _blank(text: str, spans) -> str:
    chars = list(text)
    for a, b in spans:
        chars[a:b] = " " * (b - a)
    return "".join(chars)


def masked(text: str) -> str:
    """The text with e-mail addresses, the words that introduce them and web links blanked out
    (same length, so offsets keep their meaning)."""
    out = _blank(text, [m.span() for p in (_EMAIL, _URL) for m in p.finditer(text)])
    return _blank(out, [m.span() for m in _EMAIL_INTRO.finditer(out)])


# --------------------------------------------------------------------------------------
# Mentions
# --------------------------------------------------------------------------------------


@dataclass
class Mention:
    """A place the text names: its readings (candidates) and, once settled, its code."""

    text: str
    start: int
    end: int
    kind: str                      # country, subdivision, city, name, code, postal
    level: str                     # country, subdivision, city
    candidates: tuple[str, ...]
    default: str | None
    standalone: bool = False       # the mention is its segment's whole place text
    gives_way: bool = False
    in_brackets: bool = False      # inside round or square brackets
    site_like: bool = False        # ends an address: standalone, or followed by "and" / "&"
    after_gap_ok: bool = False     # only separators (or "of") stand between it and the last
    code: str | None = None        # the settled code; None while ambiguous
    rule: str = "name"             # name, context, default, gives_way, territory, ambiguous


def _alpha(tok: str) -> bool:
    return any(ch.isalpha() for ch in tok)


def _segments(text: str) -> list[tuple[int, int, bool]]:
    """(start, end, in_brackets) of each segment between separators; in_brackets when the
    segment stands inside a pair of round or square brackets ("(R.A., A.K.)"). A bracket PubMed
    left open is not a pair: "Research (MCDTR, University of Michigan, Ann Arbor, MI, USA"."""
    pairs, stack = [], []
    for i, ch in enumerate(text):
        if ch in "([":
            stack.append(i)
        elif ch in ")]" and stack:
            pairs.append((stack.pop(), i))
    bounds, start = [], 0
    for m in [*_SEGMENT_SPLIT.finditer(text), None]:
        end = m.start() if m else len(text)
        bounds.append((start, end, any(a < start and end <= b for a, b in pairs)))
        if m:
            start = m.end()
    return bounds


def _is_degree(seg_text: str) -> bool:
    k = re.sub(r"[.\s]", "", seg_text)
    return bool(k) and k in DEGREES


def _name_ok(raw: str, has_upper: bool, seg_has_lower: bool, standalone: bool) -> bool:
    """A name must carry a capital letter (unless the text has none); written all in capitals
    inside a mixed-case segment it is an acronym ("NICE guideline"), unless it is the whole
    segment ("Seoul, KOREA")."""
    if not has_upper:
        return True
    if not any(ch.isupper() for ch in raw):
        return False
    letters = [ch for ch in raw if ch.isalpha()]
    all_caps = len(letters) >= 2 and all(ch.isupper() for ch in letters)
    return not (all_caps and seg_has_lower and not standalone)


def _code_ok(entry: Entry, raw: str, n: int, standalone: bool, last: bool, seg_has_lower: bool,
             near_degree: bool, in_brackets: bool, first: bool) -> bool:
    if n > 1 and _code_key(raw) not in DOTTED:
        return False                       # only listed dotted forms: "N.Y." yes, "A.K." no
    if entry.segment_only:
        # in brackets a short code is an acronym ("Georgetown University (GU)"), not a place;
        # an address never opens with its state or country code ("MD/PhD Program, ...")
        return (standalone and not in_brackets and not first
                and not (entry.gives_way and near_degree))
    return seg_has_lower or last           # in an all-capitals segment only as its last word


def _glued(work: str) -> list[Mention]:
    """A country name or code glued to the word before it at the end of the text."""
    m = _GLUED_NAME.search(work)
    if m:
        entry = NAMES.get(_key(m.group(1)))
        if entry is not None and entry.kind == "country":
            return [Mention(m.group(1), m.start(1), m.end(1), "glued", "country",
                            entry.candidates, entry.default, standalone=True, site_like=True)]
    m = _GLUED_CODE.search(work)
    if m:
        g = 1 if m.group(1) else 2
        if g == 1 or work[m.start(g) - 2 : m.start(g)] in US_STATE_CODES:
            code = FREE_CODES[m.group(g)]
            return [Mention(m.group(g), m.start(g), m.end(g), "glued", "country", (code,), code,
                            standalone=True, site_like=True)]
    return []


def _scan(text: str) -> list[Mention]:
    work = masked(text)
    has_upper = any(ch.isupper() for ch in work)
    found: list[Mention] = []
    for country, pat in POSTAL:
        for m in pat.finditer(work):
            found.append(Mention(m.group(0), m.start(), m.end(), "postal", "country",
                                 (country,), country, standalone=True, site_like=True))
    work = _blank(work, [(m.start, m.end) for m in found])
    work = _blank(work, [m.span() for m in _DUTCH_POSTCODE.finditer(work)])
    found += _glued(work)
    tail = _TRAILING_CODE.search(work)
    if tail and (CODES.get(tail.group(1)) or Entry((), None, "", "")).gives_way:
        work = work[: tail.start()] + "," + work[tail.start() + 1 :]
    segs = _segments(work)
    seg_texts = [work[a:b].strip() for a, b, _ in segs]
    first_si = next((si for si, t in enumerate(seg_texts) if any(map(str.isalpha, t))), -1)
    for si, (a, b, in_brackets) in enumerate(segs):
        toks = [(m.group(0), a + m.start(), a + m.end()) for m in _TOKEN.finditer(work[a:b])]
        alpha = [i for i, t in enumerate(toks) if _alpha(t[0])]
        if not alpha:
            continue
        seg_has_lower = any(ch.islower() for ch in work[a:b])
        near_degree = (si > 0 and _is_degree(seg_texts[si - 1])) or (
            si + 1 < len(segs) and _is_degree(seg_texts[si + 1])
        )
        i = 0
        while i < len(toks):
            hit = None
            for n in range(min(MAX_NAME_TOKENS, len(toks) - i), 0, -1):
                j = i + n - 1
                s, e = toks[i][1], toks[j][2]
                raw = text[s:e]
                standalone = i == alpha[0] and j == alpha[-1]
                entry = NAMES.get(" ".join(fold(t[0]) for t in toks[i:j + 1]))
                if entry is not None and _name_ok(raw, has_upper, seg_has_lower, standalone):
                    hit = (n, entry, raw, s, e, standalone)
                    break
                centry = CODES.get(_code_key(raw)) if n <= MAX_CODE_TOKENS else None
                if centry is not None and all(_alpha(t[0]) for t in toks[i:j + 1]) and _code_ok(
                    centry, raw, n, standalone, j == alpha[-1], seg_has_lower, near_degree,
                    in_brackets, si == first_si,
                ):
                    hit = (n, centry, raw, s, e, standalone)
                    break
            if hit is None:
                i += 1
                continue
            n, entry, raw, s, e, standalone = hit
            if entry.kind != "blocker":
                # "...Kaohsiung, Taiwan and University of Central Florida, ...": the address
                # ends at the country although the segment goes on
                rest = work[e:b]
                site_like = standalone or (i == alpha[0] and bool(_AND_NEXT.match(rest)))
                found.append(Mention(raw, s, e, entry.kind, entry.level, entry.candidates,
                                     entry.default, standalone=standalone,
                                     gives_way=entry.gives_way, in_brackets=in_brackets,
                                     site_like=site_like))
            i += n
    found.sort(key=lambda m: m.start)
    found = _drop_acronyms(text, found)
    for prev, cur in zip(found, found[1:], strict=False):
        cur.after_gap_ok = bool(_TERRITORY_GAP.match(text[prev.end:cur.start]))
    return found


_AND_NEXT = re.compile(r"\s*(?:and|&)\s", re.IGNORECASE)


def _drop_acronyms(text: str, found: list[Mention]) -> list[Mention]:
    """Codes that are acronyms here, not places.

    - A free code (UK, USA, PRC, ROC, ...) inside brackets counts only when the bracket follows
      a place written as a segment of its own ("Taipei, Taiwan (R.O.C.)", "Boston, MA (USA)");
      otherwise it is an acronym: "University of Kentucky (UK)", "Rehabilitation Outcomes
      Center (ROC)", "Psychiatric Research Center (PRC)".
    - A country code read only as a segment (alpha-3, GB, ROK, ...) counts only when no country
      is named after it: it ends the address ("Belgaum, IND"); before a country it is an
      acronym ("Polish Academy of Sciences, PAN, ..., Warsaw, Poland"; "AUT (AUTomatic
      Control) Team, ..., Rennes, France")."""
    keep: list[Mention] = []
    for k, m in enumerate(found):
        entry = CODES.get(_code_key(m.text)) if m.kind == "code" else None
        if entry is not None and entry.segment_only and m.level == "country" and not (
            entry.gives_way
        ) and any(x.level == "country" for x in found[k + 1:]):
            continue
        if m.kind == "code" and m.in_brackets and _code_key(m.text) in FREE_CODES:
            prev = keep[-1] if keep else None
            if prev is None or not prev.standalone or not _BRACKET_GAP.match(
                text[prev.end:m.start]
            ):
                continue
        keep.append(m)
    return keep


def _letters_name(letters: str, country: str) -> bool:
    """Whether a code's letters can stand for `country`: its ISO code, or a code its addresses
    use (LETTERS_OF)."""
    return letters == country or letters in LETTERS_OF.get(country, frozenset())


def _settle(ms: list[Mention]) -> list[Mention]:
    """Settle each mention's code: plain names first; then subdivision codes, which give way to
    the one other country the text gives evidence for (a state, province or postal segment of
    it, or a city of it when the code's letters stand for it there); then ambiguous names, which
    take the reading their context names (or that two of them share), else their usual reading,
    else stay ambiguous; then a country name written as a town before a state code becomes a
    town of that state's country; last, a territory written just before its sovereign gives the
    sovereign mention its own code."""
    for m in ms:
        if len(m.candidates) == 1 and not m.gives_way:
            m.code, m.rule = m.candidates[0], "name"
    # a code gives way to a state, a province or a postal code of another country written as a
    # segment of its own, or to a city of a country whose addresses use the code's letters
    # (LETTERS_OF), never to a country name: "Jamaica, NY" is a town in New York
    strong = {
        m.code
        for m in ms
        if m.code is not None
        and (m.kind == "postal" or (m.standalone and m.level == "subdivision"))
    }
    cities = {m.code for m in ms if m.code is not None and m.standalone and m.level == "city"}
    places = strong | cities
    # the usual reading of an ambiguous place segment ("Perth" is Perth, Western Australia)
    # settles a code shared by two countries; it makes a code give way only to the country
    # whose ISO code the letters are ("Lima, PE"), never otherwise ("London, ON")
    usual = {m.default for m in ms if m.code is None and m.standalone and not m.gives_way}
    for k, m in enumerate(ms):
        if not m.gives_way:
            continue
        d = m.default
        letters = _code_key(m.text)
        shared = [c for c in m.candidates[1:] if c in places | usual]
        reads = {c for c in cities if c != d and _letters_name(letters, c)}
        reads |= {c for c in usual if c not in (d, None) and letters == c}
        others = sorted((strong - {d}) | reads)
        # countries the text names as countries, other than a country name written as a town
        # just before the code ("Jamaica, NY"): when they are one other country and never the
        # code's own, the letters are not an address's state ("MD, Pars Hospital, Tehran,
        # Iran"; "Nord University, NU, Bodo, Norway"; "UpHill Health, SA, Lisbon, Portugal")
        town = ms[k - 1] if k > 0 and m.after_gap_ok else None
        named = {x.code for x in ms if x.level == "country" and x.code and x is not town}
        support = places | usual | named
        if len(shared) == 1 and d not in places:
            m.code, m.rule = shared[0], "context"
        elif d in support or TERRITORY_OF.get(d or "") in support:
            m.code, m.rule = d, "name"
        elif len(others) == 1:
            m.code, m.rule = others[0], "gives_way"
        elif others:
            m.candidates, m.rule = (d, *others), "ambiguous"
        elif len(named) == 1:
            m.code, m.rule = next(iter(named)), "gives_way"
        else:
            m.code, m.rule = d, "name"
    # ambiguous names: the reading the context names; when none does, the usual readings are
    # taken one round at a time, so "Melbourne, Victoria" settles Victoria by Melbourne
    pending = [m for m in ms if m.code is None and not m.gives_way]
    while pending:
        known = {m.code for m in ms if m.code is not None}
        settled = False
        for m in pending:
            inter = [c for c in m.candidates if c in known]
            if len(inter) == 1:
                m.code, m.rule, settled = inter[0], "context", True
        if not settled:
            # two ambiguous names whose readings share one country settle each other
            # ("Athens, Georgia" is in the US)
            for m in pending:
                joint = {
                    next(iter(both))
                    for o in pending
                    if o is not m and len(both := set(m.candidates) & set(o.candidates)) == 1
                }
                if len(joint) == 1:
                    m.code, m.rule, settled = joint.pop(), "context", True
        if not settled:
            for m in pending:
                inter = [c for c in m.candidates if c in known]
                if m.default is not None and (not inter or m.default in inter):
                    m.code, m.rule, settled = m.default, "default", True
        pending = [m for m in pending if m.code is None]
        if not settled:
            for m in pending:
                m.rule = "ambiguous"
            break
    # a country name written as a town just before a state code ("Lebanon, NH", "Jamaica, NY",
    # "Peru, IN", "Angola, IN 46703") is a town of that state's country; so is a foreign city
    # before a code that kept its own country ("Paris, TX", "Warsaw, IN", "Derby, CT",
    # "Darlington, NSW")
    for prev, cur in zip(ms, ms[1:], strict=False):
        state = (cur.kind == "code" and cur.level == "subdivision") or cur.kind == "postal"
        if not (prev.standalone and state and cur.after_gap_ok and cur.code is not None
                and prev.code != cur.code):
            continue
        if (prev.level == "country" and prev.kind in ("country", "name")) or (
            prev.level == "city" and cur.rule in ("name", "context")
        ):
            prev.code, prev.level, prev.rule = cur.code, "city", "town"
    # "Hong Kong, China", "Puerto Rico, USA": the sovereign country written just after its
    # territory takes the territory's code (read on the settled codes, so it never chains)
    codes = [m.code for m in ms]
    for i in range(1, len(ms)):
        cur = ms[i]
        if cur.level == "country" and cur.after_gap_ok and codes[i] is not None and (
            TERRITORY_OF.get(codes[i - 1] or "") == codes[i]
        ):
            cur.code, cur.rule = codes[i - 1], "territory"
    return ms


def mentions(text: str) -> list[Mention]:
    """Every place the text names, settled, in text order."""
    return _settle(_scan(unicodedata.normalize("NFC", text or "")))


def countries_in_text(text: str) -> list[tuple[str, str, int]]:
    """(code, matched text, start) for every settled place mention, in text order; states,
    provinces and cities are given as their country."""
    return [(m.code, m.text, m.start) for m in mentions(text) if m.code is not None]


# --------------------------------------------------------------------------------------
# The site's country
# --------------------------------------------------------------------------------------


@dataclass
class Resolution:
    code: str | None
    status: str                    # resolved, ambiguous, none
    level: str | None              # country, subdivision, city: what the deciding mention names
    evidence: str
    candidates: tuple[str, ...] = ()
    named: tuple[str, ...] = ()    # every country the text names (cities excluded)
    mentions: list[Mention] = field(default_factory=list)
    rule: str | None = None        # how the site was settled (name, context, default, ...)
    readings: tuple[str, ...] = ()  # the site's readings the text leaves open (see resolve)
    multi_site: bool = False       # the unit names two sites in different countries
    sites: tuple[str, ...] = ()    # the countries of its address-ending mentions, in order


def _describe(m: Mention) -> str:
    code = m.code or "?" + "|".join(m.candidates)
    how = "" if m.rule == "name" else f" by {m.rule}"
    return f'{m.kind} "{m.text}"@{m.start} -> {code}{how}'


def _sites(ms: list[Mention]) -> tuple[tuple[str, ...], bool]:
    """The countries of the mentions that end an address (a country name, code or postal code
    standing as its own segment, or followed by "and"), in text order; and whether two of them
    are different countries that are not a territory and its sovereign. Units that still hold two
    affiliations (an L2 limit) are flagged this way: "..., Kaohsiung, Taiwan and University of
    Central Florida, Orlando, FL, USA"; "ETH Zurich, Switzerland; KU Leuven, Belgium"."""
    sites: list[str] = []
    for m in ms:
        if m.level == "country" and m.site_like and m.code and m.code not in sites:
            sites.append(m.code)
    multi = any(
        TERRITORY_OF.get(a) != b and TERRITORY_OF.get(b) != a
        for i, a in enumerate(sites)
        for b in sites[i + 1:]
    )
    return tuple(sites), multi


def resolve(text: str) -> Resolution:
    """The country of the site the affiliation reports: its rightmost place mention.

    `readings` are the site's countries the text leaves open: every reading of an ambiguous
    site, every reading of a site settled only by its usual reading (rule "default": "London" is
    GB unless the text says otherwise), and otherwise the site's code alone."""
    ms = mentions(text)
    named = tuple(sorted({m.code for m in ms if m.code and m.level != "city"}))
    if not ms:
        return Resolution(None, "none", None, "no place named", (), named, ms)
    site = ms[-1]
    sites, multi = _sites(ms)
    others = sorted({m.code for m in ms[:-1] if m.code and m.code != site.code})
    ev = _describe(site) + (f"; also {','.join(others)}" if others else "")
    if multi:
        ev += f"; multi-site {','.join(sites)}"
    if site.code is None:
        return Resolution(None, "ambiguous", site.level, ev, tuple(site.candidates), named, ms,
                          site.rule, tuple(site.candidates), multi, sites)
    level = site.level
    if level == "city":
        # a city site whose country the text also names ("University of Washington, Seattle")
        by = next((m for m in ms if m.code == site.code and m.level != "city"), None)
        if by is not None:
            level = by.level
            ev += f'; named by {by.kind} "{by.text}"@{by.start}'
    readings = tuple(site.candidates) if site.rule == "default" else (site.code,)
    return Resolution(site.code, "resolved", level, ev, (site.code,), named, ms, site.rule,
                      readings, multi, sites)


def unit_country(text: str) -> tuple[str | None, str, str]:
    """(code or None, status in {resolved, ambiguous, none}, evidence) for one unit's text."""
    r = resolve(text)
    return r.code, r.status, r.evidence


def _levels(include_subdivisions: bool, include_cities: bool) -> set[str]:
    levels = {"country"}
    if include_subdivisions:
        levels.add("subdivision")
    if include_cities:
        levels.add("city")
    return levels


def site_names_country(
    text: str, code: str, *, include_subdivisions: bool = True, include_cities: bool = False
) -> bool:
    """Whether the site the text reports is in the country `code`: the ROR second pass's country
    check (config/institutions_l3b_v2_1.yaml, second_pass.country_check: a text naming no
    country, or naming a different one, is not accepted).

    True when `code` is one of the site's readings (resolve: the site's code; every reading of
    an ambiguous site or of one settled only by its usual reading) and the site is named at an
    accepted level: a country name or code or a postal code; by default a state or province;
    a city only with include_cities. Other countries the text names do not count: "China Medical
    University, Taichung, Taiwan" is TW and not CN, "New York University Abu Dhabi, Abu Dhabi,
    UAE" is AE and not US. A unit naming two sites is checked against its rightmost one."""
    r = resolve(text)
    if r.status == "none" or r.level not in _levels(include_subdivisions, include_cities):
        return False
    return code in r.readings


def text_names_country(
    text: str,
    code: str,
    *,
    site_only: bool = True,
    include_subdivisions: bool = True,
    include_cities: bool = False,
) -> bool:
    """Whether the text names the country `code`. By default (site_only) this is
    site_names_country, the check the ROR second pass uses.

    With site_only=False, any mention counts: a country name or code, a postal code of its
    form, by default one of its states or provinces, and with include_cities one of its cities,
    wherever they stand ("China-Japan Friendship Hospital, Beijing, China" names JP). An
    ambiguous mention names each reading its context leaves open; one its context settles names
    only that reading ("Lebanon, NH" names the US, not Lebanon)."""
    if site_only:
        return site_names_country(text, code, include_subdivisions=include_subdivisions,
                                  include_cities=include_cities)
    levels = _levels(include_subdivisions, include_cities)
    return any(
        m.level in levels and (m.code == code or (m.code is None and code in m.candidates))
        for m in mentions(text)
    )


def table_sha256() -> str:
    """The hash of every table and pattern the parser reads (recorded in the L8 manifests)."""
    payload = {
        "names": sorted([k, list(v.candidates), v.default, v.kind, v.level]
                        for k, v in NAMES.items()),
        "codes": sorted([k, list(v.candidates), v.default, v.kind, v.level, v.segment_only,
                         v.gives_way] for k, v in CODES.items()),
        "territory_of": sorted(TERRITORY_OF.items()),
        "letters_of": sorted([k, sorted(v)] for k, v in LETTERS_OF.items()),
        "gaps": [_TERRITORY_GAP.pattern, _BRACKET_GAP.pattern, _AND_NEXT.pattern],
        "degrees": sorted(DEGREES),
        "postal": [[c, p.pattern] for c, p in POSTAL],
        "masks": [_EMAIL.pattern, _EMAIL_INTRO.pattern, _URL.pattern, _DUTCH_POSTCODE.pattern],
    }
    blob = json.dumps(payload, ensure_ascii=False, default=str).encode()
    return hashlib.sha256(blob).hexdigest()
