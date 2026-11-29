"""Plan step L2: clean PubMed affiliation strings into labeling units, losing nothing.

Rules act token by token. They remove only
- e-mail addresses and the words that introduce them ("Electronic address:", "E-mail:"),
  and a web address given in their place ("Electronic address: https://twitter.com/..."),
- identifier tags (Ringgold, GRID, ISNI, ROR; ROR IDs are kept for institution matching, L3),
- footnote markers (a leading "1", "1.", "1,", "a", "*", "†", or an inline "dagger" glued to a
  word),
- the connective "and" that starts a split part or is left at the end of a string,
then unescape HTML entities and normalize Unicode, spacing and stray punctuation.

A string that holds several complete affiliations, joined by semicolons, is split into one
unit per affiliation when every part names an organization, or every part gives a name, a
city and a country or US state ("SFTG, Paris, France"). Otherwise it stays whole. Semicolons
inside brackets never split.

`check_no_loss` proves, for each string, that every word removed was matched by a rule.
"""

from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from ai_diabetology.geography import WHO_REGION_MAP, _normalize_token

# --------------------------------------------------------------------------------------
# Removal rules
# --------------------------------------------------------------------------------------

# An e-mail address needs a dotted domain, so "UnIC@RISE" (a unit name) is not one. A space
# before the "@" is allowed ("jane.q.doe @example.org"), and after the last dot
# only before common endings ("name-162@example. com"). The introducing words must be followed
# by a colon or a space, so "emailjdoe@example.com" is removed as one address. The local part
# may hold an apostrophe ("jane.o'neill@hospital.health.test"; go day 25 Nov 2026).
EMAIL = (
    r"(?<![\w.'])[\w.%+\-']+\s?@[\w\-]+(?:\.[\w\-]+)*"
    r"(?:\.[A-Za-z]{2,}\b|\.\s(?:com|org|net|edu|gov|cn)\b)"
)
EMAIL_INTRO = (
    r"(?i)\b(?:electronic\s+address(?:es)?|e-?mails?(?:\s+address(?:es)?)?)(?:\s*[:：]\s*|\s+)"
    r"(?=" + EMAIL.replace("(?<![\\w.])", "") + r")"
)
EMAIL_INTRO_TRAILING = r"(?i)\b(?:electronic\s+address|e-?mail)\s*[:：]\s*[.;,]?\s*$"
# A web address where PubMed records the e-mail ("Electronic address: https://twitter.com/x").
EMAIL_INTRO_URL = r"(?i)\b(?:electronic\s+address(?:es)?|e-?mails?)\s*[:：]\s*https?://[^\s;]+"

# A ROR ID is exactly nine characters, so it may be glued to the next word
# ("https://ror.org/03dbr7087Sunnybrook Research Institute"; go day 25 Nov 2026).
ROR_TAG = (
    r"(?i)\bROR(?:\s*ID)?\s*[:：]?\s*(?:https?://)?(?:www\.)?ror\.org/(0[a-z0-9]{6}[0-9]{2})(?![0-9])"
    r"|(?i:https?://(?:www\.)?ror\.org/(0[a-z0-9]{6}[0-9]{2}))(?![0-9])"
)
GRID_TAG = r"(?i)\bGRID\s*[:：]?\s*grid\.\d+\.[0-9a-f]+\b|\bgrid\.\d{3,}\.[0-9a-f]+\b"
ISNI_TAG = r"(?i)\bISNI\s*[:：]?\s*(?:\d{4}\s?){3}\d{3}[\dX]\b"
RINGGOLD_TAG = r"(?i)\bRINGGOLD(?:\s*ID)?\s*[:：]?\s*\d+\b"

# A leading marker: one or two digits before a capitalized word ("10 Academic", "1Roche") or
# an acronym ("4 IBM", "13 UCSF"), or followed by "." or "," and a space ("1. School", "1,
# Department"); but not "3M" or "4D", or "5,Yak and Yeti Society" (an address); a lone
# lowercase letter before a capital ("a Institute"); symbols. Acronym and list forms added
# on the go day, 25 Nov 2026, from the frame-wide residue scan.
# Not a German ordinal ("1. Medizinische Abteilung") or a digit glued to an acronym ("1DATA").
LEAD_DIGIT = (
    r"^\s*\d{1,2}(?:(?=\s*[A-Z][a-z])|(?=\s+[A-Z]{2})"
    r"|[.,](?=\s+[A-Z])(?!\s+[A-Z]\w*ische[nrs]?\b))"
)
LEAD_LETTER = r"^\s*[a-z](?=\s+[A-Z])"
LEAD_SYMBOL = r"^\s*[*†‡§¶]+"
INLINE_DAGGER = r"\b(?:double[ -]?dagger|dagger|section sign)(?=[A-Z])"
TRAILING_AND = r"[;,]?\s*\band\s*[.;,]?\s*$"
PART_CONNECTOR = r"^\s*and\s+(?=[A-Z])"

REMOVAL_RULES: list[tuple[str, str]] = [
    ("email_intro", EMAIL_INTRO_URL),
    ("email_intro", EMAIL_INTRO),
    ("email", EMAIL),
    ("email_intro", EMAIL_INTRO_TRAILING),
    ("part_connector", TRAILING_AND),
    ("ror_tag", ROR_TAG),
    ("grid_tag", GRID_TAG),
    ("isni_tag", ISNI_TAG),
    ("ringgold_tag", RINGGOLD_TAG),
    ("footnote_marker", INLINE_DAGGER),
]
PART_RULES: list[tuple[str, str]] = [
    ("footnote_marker", LEAD_SYMBOL),
    ("footnote_marker", LEAD_DIGIT),
    ("footnote_marker", LEAD_LETTER),
    ("part_connector", PART_CONNECTOR),
]

_REMOVAL = [(name, re.compile(p)) for name, p in REMOVAL_RULES]
_PART = [(name, re.compile(p)) for name, p in PART_RULES]
_ROR = re.compile(ROR_TAG)
_ENTITY = re.compile(r"&(?:[A-Za-z]+|#\d+|#x[0-9A-Fa-f]+);")

# Words that make a part a complete affiliation: it names an organization.
ORGANIZATION_WORDS = re.compile(
    r"(?i)univers|hospital|hopital|hôpital|ospedale|hospit|klinik|clinic|institut|college"
    r"|school|facult|academ|\bcent(?:er|re|ro)\b|centrum|laborator|\blabs?\b|foundation"
    r"|fundaci|ministry|minist[eè]r|agency|council|\binc\b|\bltd\b|\bllc\b|gmbh|\bcorp"
    r"|company|\bplc\b|\bnhs\b|\btrust\b|health ?care|health system|consult|pharma|society"
    r"|association|\birccs\b|\binserm\b|\bcnrs\b|\bnih\b|\bva\b|government|office|bureau"
    r"|research unit|polytechn|politecn|escola|escuela|ecole|école|hochschule|unidad|unità"
)

# A part with no organization word is still complete when it ends in a place: at least three
# comma-separated pieces, the last a country or US state, matched exactly (go day, 25 Nov 2026:
# "Department of Molecular and Functional Genomics, Geisinger, Danville, PA, United States;
# Biocomplexity Institute, ..." had stayed whole).
_US_STATES = (
    "alabama al alaska ak arizona az arkansas ar california ca colorado co connecticut ct "
    "delaware de florida fl georgia ga hawaii hi idaho id illinois il indiana in iowa ia kansas "
    "ks kentucky ky louisiana la maine me maryland md massachusetts ma michigan mi minnesota mn "
    "mississippi ms missouri mo montana mt nebraska ne nevada nv ohio oh oklahoma ok oregon or "
    "pennsylvania pa tennessee tn texas tx utah ut vermont vt virginia va washington wa "
    "wisconsin wi wyoming wy dc nh nj nm ny nc nd ri sc sd wv"
).split()
_US_STATES += [
    "new hampshire",
    "new jersey",
    "new mexico",
    "new york",
    "north carolina",
    "north dakota",
    "rhode island",
    "south carolina",
    "south dakota",
    "west virginia",
    "district of columbia",
]
_PLACES = (
    set(WHO_REGION_MAP)
    | set(_US_STATES)
    | {
        "uk",
        "u k",
        "united kingdom",
        "england",
        "scotland",
        "wales",
        "northern ireland",
        "hong kong",
        "hong kong sar",
        "hong kong sar china",
        "hong kong china",
        "taiwan",
        "macau",
        "macao",
        "p r china",
        "pr china",
        "people s republic of china",
        "korea",
        "republic of korea",
        "espana",
        "the netherlands",
        "u s a",
        "us",
        "united states of america",
    }
)
_TRAILING_PAREN = re.compile(r"\s*\([^()]*\)\s*$")


# The first piece of an affiliation is a name, not a street address ("Raya Kalingrungkut Road",
# "Oyaguchi-Kamicho 30-1").
_ADDRESS = re.compile(
    r"\d|(?i:\b(?:road|street|avenue|boulevard|lane|drive|jalan|calle|rua|strasse|straße"
    r"|avenida)\b)"
)


def ends_in_place(part: str) -> bool:
    """A name, then at least a city, then a country or US state ("SFTG, Paris, France")."""
    pieces = [s.strip() for s in _TRAILING_PAREN.sub("", part).strip(" .").split(",")]
    pieces = [s for s in pieces if s]
    if len(pieces) < 3 or _ADDRESS.search(pieces[0]):
        return False
    return _normalize_token(re.sub(r"[\d-]+", " ", pieces[-1])) in _PLACES


def split_top_level(text: str) -> list[str]:
    """Split at semicolons outside brackets: "(DZHK; Berlin partner site)" is not a boundary."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(depth - 1, 0)
        elif ch == ";" and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


_TOKEN = re.compile(r"\w+")


@dataclass
class CleanResult:
    """One raw string: its units and every span the rules removed."""

    raw: str
    units: list[str]
    split_applied: bool
    removed: list[tuple[str, str]] = field(default_factory=list)
    ror_ids: list[str] = field(default_factory=list)
    entities_unescaped: int = 0


def normalize_unicode(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    return re.sub(r"[  -​  　]", " ", text)


def tidy(text: str) -> str:
    """Spacing and stray punctuation only; never a word."""
    s = re.sub(r"\s+", " ", text)
    s = re.sub(r"\(\s*[,;.:]?\s*\)|\[\s*[,;.:]?\s*\]", " ", s)
    s = re.sub(r"\s*,\s*\)", ")", s)
    s = re.sub(r"\(\s*,\s*", "(", s)
    s = re.sub(r"\s+([,;.:)])", r"\1", s)
    s = re.sub(r"([,;])(?=[A-Za-z])", r"\1 ", s)
    s = re.sub(r"([.,;:])(?:\s*\1)+", r"\1", s)
    s = re.sub(r"[,;]\s*\.", ".", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip(" .;,:")


def _apply(rules, text: str, removed: list[tuple[str, str]]) -> str:
    for name, pat in rules:

        def _keep(m: re.Match[str], name: str = name) -> str:
            removed.append((name, m.group(0)))
            return " "

        text = pat.sub(_keep, text)
    return text


def names_organization(part: str) -> bool:
    folded = unicodedata.normalize("NFKD", part).encode("ascii", "ignore").decode("ascii")
    return bool(ORGANIZATION_WORDS.search(part) or ORGANIZATION_WORDS.search(folded))


def clean_string(raw: str) -> CleanResult:
    """Clean one raw affiliation string into one or more labeling units."""
    text = normalize_unicode(raw)
    entities = len(_ENTITY.findall(text))
    text = html.unescape(text) if entities else text
    text = normalize_unicode(text)
    ror_ids = [a or b for a, b in _ROR.findall(text)]
    removed: list[tuple[str, str]] = []
    text = _apply(_REMOVAL, text, removed)

    parts = split_top_level(text)
    cleaned_parts = []
    part_removed: list[list[tuple[str, str]]] = []
    for p in parts:
        r: list[tuple[str, str]] = []
        cleaned_parts.append(tidy(_apply(_PART, p, r)))
        part_removed.append(r)
    nonempty = [i for i, p in enumerate(cleaned_parts) if p]

    # Every part names an organization, or every part gives its own place. A mix (an
    # institution, then its address or its parent) is one affiliation in levels.
    org = [names_organization(cleaned_parts[i]) for i in nonempty]
    placed = [ends_in_place(cleaned_parts[i]) for i in nonempty]
    if len(nonempty) > 1 and (all(org) or all(placed)):
        units = [cleaned_parts[i] for i in nonempty]
        for i in nonempty:
            removed.extend(part_removed[i])
        # Parts left empty held only removed text (an e-mail), already logged.
        for i, p in enumerate(cleaned_parts):
            if not p:
                removed.extend(part_removed[i])
        split = True
    else:
        # Whole: only a marker at the very start of the string is removed.
        r = []
        whole = tidy(_apply(_PART[:3], text, r))
        removed.extend(r)
        units = [whole] if whole else []
        split = False
    return CleanResult(
        raw=raw,
        units=units,
        split_applied=split,
        removed=removed,
        ror_ids=list(dict.fromkeys(ror_ids)),
        entities_unescaped=entities,
    )


_GLUE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def tokens(text: str) -> Counter[str]:
    """Words, split also where a marker is glued to a word ("1Roche", "daggerDepartment")."""
    text = _GLUE.sub(" ", normalize_unicode(text))
    return Counter(t.casefold() for t in _TOKEN.findall(text))


def check_no_loss(result: CleanResult) -> Counter[str]:
    """Words that differ between the raw string and (units + rule-matched spans).

    Empty when the only words removed were matched by a rule and no word was added.
    """
    raw = normalize_unicode(result.raw)
    raw = html.unescape(raw) if result.entities_unescaped else raw
    before = tokens(raw)
    after = Counter()
    for u in result.units:
        after.update(tokens(u))
    for _, span in result.removed:
        after.update(tokens(span))
    return (before - after) + (after - before)


def unit_key(unit: str) -> str:
    """Identity of a unit: case and spacing differences do not make a new unit."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", unit)).strip().casefold()


def unit_id(unit: str) -> str:
    return "u" + hashlib.sha1(unit_key(unit).encode("utf-8")).hexdigest()[:12]


def string_id(raw: str) -> str:
    return "s" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
