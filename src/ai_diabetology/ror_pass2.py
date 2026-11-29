"""Plan step L3, after the first ROR round: the automatic second pass on organization segments.

Settings: config/institutions_l3b_v2_1.yaml, block second_pass (decided by Uday, 27 Nov 2026).
A unit the first round left without an accepted match (status other than matched) is split into
segments, and the segments that name an organization are sent to ROR's affiliation endpoint one
at a time, left to right, each with the location segments that follow it. The first segment whose
answer has a chosen item whose record country is the country the unit text names is the match.

- Segments: the NFC-normalized unit text split at commas and semicolons, each stripped; empty
  segments are dropped. A segment that is only a company's legal suffix ("Inc.", "Ltd.", "Co.",
  "LLC", "GmbH", "AG", "Corporation", "Company", "Limited", "plc", "Pvt. Ltd.") is joined to the
  segment before it, since PubMed writes "Glytec, Inc." and "MEZOO Co., Ltd." with commas: the
  bare suffix names no institution. Every segment gets one kind:
  - subunit: a sub-unit phrase alone. The segment opens with a sub-unit lead and no organization
    follows the sub-unit's own name inside the segment (below); or it is a group without an
    organization term. Sub-unit leads (leading non-letters aside, case-insensitive):
    - "Department of", "Division of", "Section of", "Unit of", "Laboratory of", "Lab of" or
      "Program in" (an optional "The" aside; the abbreviations "Dept. of", "Div. of", "Lab. of"
      and the plurals "Departments of", "Divisions of" are the same phrases);
    - refinement (a), settings second_pass.refinements.subunit_phrases_other_languages
      (SUBUNIT_PHRASES_OTHER_LANGUAGES, the same list): "Clinic of", "Clinic for", "Klinik
      für", "Klinika", "Servicio de", "Serviço de", "Service de", "Service d'", "Unidad de",
      "Unidade de", "Unité de", "Departamento de", "Département de", "Departement",
      "Dipartimento di", "Abteilung für", "Divisione di", "Reparto di", each a whole word at its
      end (an apostrophe ends "Service d'", so "Service d'Endocrinologie" opens with it; ' and ’
      are the same mark). An optional article before the phrase is set aside (the, la, el, le,
      lo, il, der, die, das, and the elided l'). Accent variants are the same phrase: phrase and
      segment are compared with their diacritics removed ("Unite de", "Servico de",
      "Département" for "Departement"), and the German ü may also be written ue ("Klinik fur",
      "Klinik fuer", "Abteilung fur"). The institution may follow the sub-unit's own name inside
      the segment, as for "Department of" (the tail rule below, with the same lead_vocabulary).
    A group (refinement (b), second_pass.refinements.group_rule): the segment's last word is
    "Group" (a bracketed tail aside: "Diabetes Research Group (DRG)") or it opens with "Group
    of/for/on/in" (an optional "The" aside). A group is a sub-unit phrase unless it also holds an
    organization term other than the word group itself (group_terms: whole-word terms, so a
    term inside another word, "Hospitality" or "Collegeville", does not count, and a term made
    only of the word group would not either): "Aier Eye Hospital Group", "Ireland East Hospital
    Group" and "University of Michigan Medical Group" name organizations and are queried as any
    organization segment (unless a sub-unit lead opens them); "Diabetes Research Group (DRG)" is
    a sub-unit phrase. A sub-unit phrase alone is never queried, also when it holds an
    organization term ("Department of Hospital Medicine", "Klinik für Innere Medizin").
  - organization: holds a whole-word organization term (organization_terms; case-insensitive,
    multi-word terms across any run of spaces), is not a sub-unit phrase alone, and is not a
    place name (below). A segment that opens with a sub-unit phrase but goes on to name the
    institution without a comma ("Department of Medicine University of Toronto") is an
    organization segment whose query uses the institution part (its tail, "University of
    Toronto"). The sub-unit's own name is cut at the longest sub-unit phrase that stands as a
    whole segment of its own in at least two units of the unit table (lead_vocabulary:
    "Department of Medicine", "Department of Internal Medicine"), then leading "and", "at",
    "of", "the", dashes and bracketed acronyms; the tail must hold an organization term and a
    word that is neither a term nor a function word (a name), and must not be a group without
    an organization term (rule (b); a tail that names an organization holds one, so in practice
    "Department of Medicine NU Hospital Group" queries "NU Hospital Group"). A segment whose
    sub-unit name is in no unit's own segment stays a sub-unit phrase. The vocabulary holds
    the names after every sub-unit lead above, the other languages' too ("Servicio de
    Endocrinologia", "Klinik fur Augenheilkunde"). After a name in another language
    (drop_joining_other), the joining words of those languages are dropped from the tail as
    "and", "of" and "the" are after an English one: conjunctions ("y", "e", "et", "und") and
    prepositions ("de", "del", "des", "du", "do", "da", "di", "della", "für", "d'", ...)
    wherever they open it, an article ("la", "los", "le", "el", "il", "l'", ...) only right
    after a preposition ("de la", "de l'"); a capitalized preposition or article followed by a
    capitalized word that is neither a joining word nor an organization term begins a name and
    stays ("La Paz University Hospital", "Los Angeles Hospital", "De Montfort University").
    "Servico de Endocrinologia do Hospital de Clinicas de Porto Alegre" queries "Hospital de
    Clinicas de Porto Alegre". "Clinic of" and "Clinic for", the English phrases of the list,
    keep the English rule.
  - location: not a sub-unit phrase and the L8 country parser (geography_v2.mentions, read over
    the whole unit text so that address context counts) reads it as a place. A segment without
    an organization term is a place when a mention is its own segment's whole place text
    ("Stanford", "CA", "California 94303", "ACT 2601", "Sweden (H.A."), or mentions cover every
    word of it ("400056 Maharashtra India"). A segment with a term is a place only when
    mentions cover every word ("College Station") or it is one of the towns named after a
    college or university that the parser does not list (PLACE_NAMES_WITH_TERMS: "University
    Park"): "Texas A&M University, College Station, TX, USA" queries Texas A&M University with
    College Station, and never "College Station, TX, USA" as an organization.
  - other: anything else (street addresses, unlisted suburbs, author initials, sub-units
    without a term such as "School of Public Health", a bare legal suffix with no segment
    before it).
- Query of an organization segment: the segment (or its tail), then the first run of location
  segments after it: later organization and sub-unit segments are skipped until the first
  location, and the run ends at the next organization or sub-unit segment ("other" segments are
  skipped and never sent). So a later site's places never join an earlier institution's query.
  Identical queries share one request (the archive key is the query text: the same text gets the
  same answer).
- Acceptance (chosen_only and country_agrees): the item ROR marks chosen (ror.parse_affiliation),
  and its record country (locations[0].geonames_details.country_code) must be the country of the
  site the unit text reports, by the L8 parser's explicit names and aliases. Refinement (c)
  (second_pass.refinements.country_check_reading) reads "named in the unit text" as the site's
  country: COUNTRY_CHECK, geography_v2.site_names_country with subdivisions and without cities
  (a country name or code, a postal code, or a state or province names the site's country; a
  city alone does not; other countries the text names do not count: "China Medical University,
  Taichung, Taiwan" is TW and not CN). The script's load check refuses settings whose reading
  does not name it.
- Nothing is sent for a unit (blocked) whose text holds an e-mail address (also in a segment no
  query uses), that has no organization segment, whose text names no country at those levels
  (nothing could pass the check), that names two sites in different countries (the L8 parser's
  multi_site flag: two affiliations PubMed ran together, so the site check cannot tell which site
  a segment belongs to; refinement (c): such a unit is not sent, its status is not_queried with
  why_code multi_site, and it goes to the web search with every other unit left without a
  match), or whose only query is the very text the first round sent and got no chosen item for
  (same_as_first_round: ROR answers the same text the same way).
- Order: left to right; a segment's answer must be known before the next one is tried. A
  request that failed for good (no final answer), or an answer ROR's format rules out (more than
  one chosen item, no items list), stops the unit there: its status is error. A final 4xx (400,
  414) is an answer without a chosen item, and the next segment is tried; a unit whose answers
  hold no item and at least one final 4xx has status error, as a final 4xx in the first round.

Per unit the plan and the decision record the segments, the queries, every segment tried with
its answer, the chosen ID, the country check and why the unit was not accepted. `build_rows`
turns the archive into the match table, with the first round's columns (ror.MATCH_COLUMNS) plus
segment_query and country_check, and a details table (with the risk flags of an accepted match:
the strata of the full set's check, refinement (d)). The flag non_english_lead marks a query
segment that opens with a department word in another language whose phrase
SUBUNIT_PHRASES_OTHER_LANGUAGES does not hold (NON_ENGLISH_LEAD_WORDS: "Klinik und Poliklinik
für", "Medizinische Klinik", "Servizio di", "Departament de", ...): the listed phrases are sub-unit
leads now, so the flag keeps the leads in other languages the list leaves out.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ai_diabetology import geography_v2 as geo
from ai_diabetology import ror

SOURCE = "second_pass"
EXTRA_COLUMNS = ["segment_query", "country_check"]
MATCH_COLUMNS = [*ror.MATCH_COLUMNS, *EXTRA_COLUMNS]
# Refinement (c): the function the country check applies (the script's load check refuses
# settings whose country_check_reading does not name it).
COUNTRY_CHECK = "geography_v2.site_names_country"

# The sub-unit phrases of the settings (second_pass.segments: "is not a sub-unit phrase alone
# (Department of, Division of, Section of, Unit of, Laboratory of, Lab of, Program in, Group)");
# settings_subunit_phrases checks that the decided text lists exactly these.
SUBUNIT_PHRASES = (
    "Department of",
    "Division of",
    "Section of",
    "Unit of",
    "Laboratory of",
    "Lab of",
    "Program in",
    "Group",
)
# Refinement (a), decided 27 Nov 2026 (second_pass.refinements.subunit_phrases_other_languages):
# department words in other languages, sub-unit leads as "Department of" is. The script's load
# check refuses settings whose list differs from this one.
SUBUNIT_PHRASES_OTHER_LANGUAGES = (
    "Clinic of",
    "Clinic for",
    "Klinik für",
    "Klinika",
    "Servicio de",
    "Serviço de",
    "Service de",
    "Service d'",
    "Unidad de",
    "Unidade de",
    "Unité de",
    "Departamento de",
    "Département de",
    "Departement",
    "Dipartimento di",
    "Abteilung für",
    "Divisione di",
    "Reparto di",
)
# The optional article set aside before a phrase in another language (specified: "an optional
# article aside"), and the elided l' ("l'Unité de").
ARTICLES = ("the", "la", "el", "le", "lo", "il", "der", "die", "das")
_APOSTROPHES = "'’`´"
# The phrases that open a sub-unit's own name (all but Group), with their abbreviations and
# plurals; the institution may follow that name inside the segment.
_LEAD_PREFIX = re.compile(
    r"^(?:the\s+)?(?:(?:departments?|depts?\.?|divisions?|div\.|section|unit|laboratory|lab\.?)"
    r"\s+of|program\s+in)(?!\w)",
    re.IGNORECASE,
)
_GROUP_PREFIX = re.compile(r"^(?:the\s+)?group\s+(?:of|for|on|in)(?!\w)", re.IGNORECASE)
_GROUP_END = re.compile(r"(?<!\w)group\W*$", re.IGNORECASE)
_BRACKET_TAIL = re.compile(r"\s*[(\[][^)\]]*[)\]]?\W*$")
_LEADING = re.compile(r"^[\W\d_]+")
_SPLIT = re.compile(r"[,;]")
_WORD = re.compile(r"[^\W_]+")
_TOKEN = re.compile(r"\S+")
_TAIL_JUNK = re.compile(
    r"^(?:(?:and|&|at|of|the|in)\s+|[-–—:./]+\s*|\([^()]*\)\s*)+", re.IGNORECASE
)
# After a sub-unit name in another language (refinement (a)), the joining words of those
# languages are dropped as "and", "of", "the" are after an English one (specified, 27 Nov 2026,
# from the every-unit projection: "Servicio de Endocrinologia y Nutricion del Hospital
# Universitario ..." queried "del Hospital Universitario ..."; "Service d'ophtalmologie du Nouvel
# Hopital civil" queried "du Nouvel Hopital civil"). Compared folded (fold). An article goes only
# right after a preposition, and a capitalized preposition or article that begins a name stays
# (from the review: "Servicio de Endocrinologia La Paz University Hospital" queried "Paz
# University Hospital", "Clinic of Cardiology De Montfort University" "Montfort University").
_JOIN_FREE = frozenset({"and", "&", "y", "e", "et", "und", "the"})  # conjunctions, and "the"
_JOIN_PREP = frozenset({"at", "of", "in", "de", "del", "des", "du", "do", "da", "dos", "das",
                        "di", "della", "dello", "delle", "degli", "dei", "fur", "fuer"})
_JOIN_ART = frozenset({"la", "las", "le", "les", "el", "los", "il", "lo"})
_JOIN_WORDS = _JOIN_FREE | _JOIN_PREP | _JOIN_ART
_MARKS = re.compile(r"(?:[-–—:./]+\s*|\([^()]*\)\s*)")
_ELIDED_PREP = re.compile(r"(?:d|dell)[" + re.escape(_APOSTROPHES) + r"]\s*", re.IGNORECASE)
_ELIDED_ART = re.compile(r"l[" + re.escape(_APOSTROPHES) + r"]\s*", re.IGNORECASE)
_FIRST_WORD = re.compile(r"(\S+)\s+")
# The phrases of refinement (a)'s list that are English: after them the English rule applies.
ENGLISH_LISTED_PHRASES = ("Clinic of", "Clinic for")
# A company's legal suffix standing as a segment of its own ("Glytec, Inc.", "MEZOO Co., Ltd.").
_CORPORATE_SUFFIX = re.compile(
    r"^(?:(?:co|corp|company|pty|pvt|private)\.?\s+)?"
    r"(?:inc|ltd|llc|llp|co|corp|corporation|company|limited|plc|gmbh|ag)\.?$",
    re.IGNORECASE,
)
# Towns named after a college or university that the L8 parser does not list (it lists
# College Station and College Park): segments that hold a term and are places, not organizations.
PLACE_NAMES_WITH_TERMS = frozenset({"university park"})
FUNCTION_WORDS = frozenset(
    {"of", "the", "and", "for", "at", "in", "on", "de", "di", "der", "des", "du", "la", "le",
     "y", "e", "et", "do", "da", "del", "della", "degli", "dei", "van", "von", "und", "a"}
)
LEAD_MIN_UNITS = 2  # a sub-unit name counts when it stands as its own segment in two units

# Unit-level outcomes (the details table's why_code) and the match table's country_check.
WHY_CODES = (
    "",                     # accepted
    "email_not_sent",       # an e-mail address in the text: nothing sent
    "no_org_segment",       # no segment names an organization
    "no_country",           # the text names no country: nothing could pass the check
    "multi_site",           # two sites in different countries: nothing sent
    "same_as_first_round",  # the only query is the first round's text, already answered
    "country_mismatch",     # a chosen record lay in another country, and no later segment passed
    "no_chosen_item",       # answers with items, none chosen
    "no_items",             # every answer without items
    "http_4xx",             # no answer with items, and some final 4xx (status error)
    "request_failed",       # a needed request has no final answer
    "response_error",       # an answer ROR's format rules out (two chosen items, no items list)
)
BLOCKED_WHY = {
    "email_not_sent": "not sent: e-mail address in the text",
    "no_org_segment": "no segment names an organization",
    "no_country": "the text names no country the check accepts",
    "multi_site": "not sent: the text names two sites in different countries, so the country "
    "check cannot tell which site a segment belongs to",
    "same_as_first_round": "not sent: the only query is the text the first round sent, which got "
    "no chosen item",
}
# Risk flags of an accepted match (details table; the strata of the full set's check, refinement
# (d): settings second_pass.refinements.full_set_check.strata names these and "none").
RISK_FLAGS = (
    "subunit_tail",      # the query used the institution part of a sub-unit-led segment
    "generic_segment",   # the segment holds only organization terms and function words
    "corporate",         # the segment holds a company's legal suffix
    "non_english_lead",  # the segment opens with a department word in another language whose
                         # phrase SUBUNIT_PHRASES_OTHER_LANGUAGES does not hold
    "center_first",      # a Center/Institute of/for segment with a later organization segment
    "key_laboratory",    # a (State) Key Laboratory segment
    "later_segment",     # an earlier organization segment was answered and not accepted
)
_CORPORATE_TERMS = frozenset({"inc", "ltd", "llc", "gmbh", "ag", "corporation", "company"})
# Department words in other languages that open a sub-unit's name without a listed phrase
# (specified with refinement (a), for the non_english_lead flag only; no rule reads them): the
# words of the flag as first built, without the connector the list now holds, and the German,
# Italian, Catalan and Portuguese leads the unit table holds ("Klinik und Poliklinik für",
# "Medizinische Klinik", "Servizio di", "Departament de", "Unità Operativa"). Compared after
# removing diacritics (fold), as the phrases are.
NON_ENGLISH_LEAD_WORDS = (
    "Klinik",
    "Klinika",
    "Medizinische Klinik",
    "Clínica",
    "Servicio",
    "Serviço",
    "Servizio",
    "Servei",
    "Unidad",
    "Unidade",
    "Unité",
    "Unità",
    "Departamento",
    "Département",
    "Departament",
    "Dipartimento",
    "Abteilung",
    "Afdeling",
    "Divisione",
    "División",
    "Divisão",
    "Reparto",
    "Lehrstuhl",
)
_CENTER_LEAD = re.compile(
    r"^(?:the\s+)?(?:center|centre|centro|institute|institut|instituto|istituto)\s+"
    r"(?:for|of|de|di|für|on)(?!\w)",
    re.IGNORECASE,
)
_KEY_LAB = re.compile(r"^(?:the\s+)?(?:state\s+)?key\s+lab", re.IGNORECASE)


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text or "")


def fold(text: str) -> str:
    """The text with its diacritics removed, casefolded: "Unité" and "Unite" fold alike, "für"
    folds to "fur". Phrases in other languages are compared in this form."""
    t = unicodedata.normalize("NFD", text or "")
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


_UMLAUTS = {"ä": "a", "ö": "o", "ü": "u"}


def _phrase_regex(phrase: str) -> str:
    """One phrase as a pattern over folded text: words across any run of spaces, an umlaut also
    written with e ("fuer"), any apostrophe for ', and a whole word at the end unless the phrase
    ends with an apostrophe ("Service d'Endocrinologie")."""
    out = []
    for ch in nfc(phrase).strip():
        low = ch.casefold()
        if ch.isspace():
            out.append(r"\s+")
        elif ch in _APOSTROPHES:
            out.append("[" + re.escape(_APOSTROPHES) + r"]\s*")
        elif low in _UMLAUTS:
            out.append(f"(?:{_UMLAUTS[low]}e|{_UMLAUTS[low]})")
        else:
            out.append(re.escape(fold(ch)))
    end = "" if phrase.strip()[-1:] in _APOSTROPHES else r"(?!\w)"
    return "".join(out) + end


def _lead_pattern(phrases: Iterable[str]) -> re.Pattern[str]:
    """Phrases in other languages at the start of a folded segment, after an optional article;
    longest first."""
    alts = "|".join(_phrase_regex(p) for p in sorted(set(phrases), key=len, reverse=True))
    arts = "|".join(map(re.escape, ARTICLES))
    apo = "[" + re.escape(_APOSTROPHES) + "]"
    return re.compile(rf"^(?:(?:{arts})\s+|l{apo}\s*)?(?:{alts})", re.IGNORECASE)


_OTHER_LEAD = _lead_pattern(SUBUNIT_PHRASES_OTHER_LANGUAGES)
_OTHER_LEAD_NOT_ENGLISH = _lead_pattern(
    [p for p in SUBUNIT_PHRASES_OTHER_LANGUAGES if p not in ENGLISH_LISTED_PHRASES]
)
_NON_ENGLISH_LEAD = _lead_pattern(NON_ENGLISH_LEAD_WORDS)


# --------------------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------------------


def settings_subunit_phrases(segments_text: str) -> tuple[str, ...]:
    """The sub-unit phrases the decided segments text lists in brackets after "sub-unit phrase
    alone"."""
    m = re.search(r"sub-unit\s+phrase\s+alone\s*\(([^)]*)\)", " ".join(str(segments_text).split()))
    if not m:
        raise ValueError("The segments text lists no sub-unit phrases.")
    return tuple(p.strip() for p in m.group(1).split(",") if p.strip())


def term_pattern(terms: Iterable[str]) -> re.Pattern[str]:
    """One whole-word, case-insensitive pattern for the organization terms, longest first; a
    multi-word term matches across any run of spaces."""
    words = sorted({nfc(str(t)).strip().lower() for t in terms if str(t).strip()}, key=len)
    if not words:
        raise ValueError("No organization terms.")
    alts = [r"\s+".join(map(re.escape, w.split())) for w in reversed(words)]
    return re.compile(r"(?<!\w)(?:" + "|".join(alts) + r")(?!\w)", re.IGNORECASE)


def org_terms_in(segment: str, pattern: re.Pattern[str]) -> list[str]:
    return [m.group(0) for m in pattern.finditer(nfc(segment))]


def names_an_organization(text: str, pattern: re.Pattern[str]) -> bool:
    """The text holds an organization term and a word that is neither a term word nor a function
    word (a name): "University of Toronto", not "School of Medicine"."""
    terms = org_terms_in(text, pattern)
    if not terms:
        return False
    term_words = {w.casefold() for t in terms for w in _WORD.findall(t)}
    words = {w.casefold() for w in _WORD.findall(nfc(text)) if any(map(str.isalpha, w))}
    return bool(words - term_words - FUNCTION_WORDS)


def _body(segment: str) -> str:
    return _LEADING.sub("", nfc(segment).strip())


def lead_key(text: str) -> str:
    """A sub-unit name as the vocabulary keeps it: leading non-letters dropped, casefolded,
    single spaces."""
    return " ".join(_body(text).casefold().split())


def is_group(segment: str) -> bool:
    """A group: its last word is Group (a bracketed tail aside) or it opens with Group
    of/for/on/in."""
    s = _body(segment)
    if _GROUP_PREFIX.match(s):
        return True
    core = _BRACKET_TAIL.sub("", s) if _BRACKET_TAIL.search(s) else s
    return bool(_GROUP_END.search(core))


def group_terms(segment: str, pattern: re.Pattern[str]) -> list[str]:
    """The organization terms a segment holds other than the word group itself (refinement
    (b)): whole-word matches of the term pattern, less any match whose words, function words
    aside, are only "group" (so a term list holding "group" could not make a group an
    organization)."""
    out = []
    for t in org_terms_in(segment, pattern):
        words = {w.casefold() for w in _WORD.findall(t)} - FUNCTION_WORDS
        if words and words != {"group"}:
            out.append(t)
    return out


def is_group_subunit(segment: str, pattern: re.Pattern[str]) -> bool:
    """A group that is a sub-unit phrase (refinement (b)): a group holding no organization term
    other than the word group itself ("Diabetes Research Group (DRG)", not "Aier Eye Hospital
    Group")."""
    return is_group(segment) and not group_terms(segment, pattern)


def opens_with_lead(segment: str) -> bool:
    """The segment opens with a sub-unit lead: Department of, ..., Program in, or a phrase in
    another language (SUBUNIT_PHRASES_OTHER_LANGUAGES, after an optional article, accents
    aside)."""
    body = _body(segment)
    return bool(_LEAD_PREFIX.match(body) or _OTHER_LEAD.match(fold(body)))


def opens_with_other_language_phrase(segment: str) -> bool:
    """The segment opens with one of SUBUNIT_PHRASES_OTHER_LANGUAGES (refinement (a))."""
    return bool(_OTHER_LEAD.match(fold(_body(segment))))


def _starts_name(word: str, rest: str, pattern: re.Pattern[str]) -> bool:
    """A capitalized joining word followed by a capitalized word that is neither a joining word
    nor an organization term begins a name ("La Paz", "Los Angeles", "De Montfort")."""
    nxt = _TOKEN.match(rest)
    return bool(
        word[:1].isupper()
        and nxt
        and nxt.group()[:1].isupper()
        and fold(nxt.group()) not in _JOIN_WORDS
        and not pattern.match(rest)
    )


def drop_joining_other(tail: str, pattern: re.Pattern[str]) -> str:
    """The tail after a sub-unit name in another language without its leading joining words:
    conjunctions, "the", prepositions (also elided: d', dell'), dashes and bracketed acronyms
    wherever they open it; an article (also l') only right after a preposition ("de la", "de
    l'"); a capitalized preposition or article that begins a name stays (_starts_name)."""
    s, after_prep = tail, False
    while s:
        m = _MARKS.match(s)
        if m:
            s, after_prep = s[m.end():], False
            continue
        m = _ELIDED_PREP.match(s)
        if m:
            s, after_prep = s[m.end():], True
            continue
        m = _ELIDED_ART.match(s)
        if m and after_prep:
            s, after_prep = s[m.end():], False
            continue
        m = _FIRST_WORD.match(s)
        if not m:
            break
        word, rest = m.group(1), s[m.end():]
        w = fold(word)
        if w in _JOIN_FREE:
            s, after_prep = rest, False
        elif w in _JOIN_PREP and not _starts_name(word, rest, pattern):
            s, after_prep = rest, True
        elif w in _JOIN_ART and after_prep and not _starts_name(word, rest, pattern):
            s, after_prep = rest, False
        else:
            break
    return s


def settings_other_language_phrases(phrases: Iterable[Any]) -> tuple[str, ...]:
    """The decided list of refinement (a) as the code compares it (NFC, stripped)."""
    if isinstance(phrases, str) or not isinstance(phrases, Iterable):
        raise ValueError("subunit_phrases_other_languages is not a list.")
    return tuple(nfc(str(p)).strip() for p in phrases)


def lead_vocabulary(
    texts: Iterable[str], pattern: re.Pattern[str], min_units: int = LEAD_MIN_UNITS
) -> frozenset[str]:
    """The sub-unit names the unit texts hold as whole segments of their own, in lead_key form,
    each found in at least `min_units` units: first the segments that open with a sub-unit lead
    (Department of, Division of, ..., Program in, or a phrase in another language: opens_with_lead)
    and hold no organization term ("Department of Internal Medicine", "Servicio de
    Endocrinologia"); then those that hold a term but, cut at the names found first, name no
    institution after them ("Department of Hospital Medicine", "Klinik fur Augenheilkunde", but
    not "Department of Medicine University of Toronto"). Built from the whole unit table, so a
    unit's plan is the same in the pilot and the full set."""
    plain: Counter[str] = Counter()
    with_term: Counter[str] = Counter()
    for t in texts:
        a, b = set(), set()
        for seg, _, _, _ in unit_segments(t):
            if opens_with_lead(seg):
                (b if pattern.search(nfc(seg)) else a).add(lead_key(seg))
        plain.update(a)
        with_term.update(b)
    first = frozenset(k for k, n in plain.items() if n >= min_units)
    second = {
        k for k, n in with_term.items()
        if n >= min_units and subunit_tail(k, pattern, first) is None
    }
    return first | second


def subunit_tail(
    segment: str, pattern: re.Pattern[str], leads: frozenset[str] | set[str]
) -> tuple[str, str] | None:
    """For a segment that opens with a sub-unit lead and goes on to name its institution
    without a comma: (the sub-unit's name, the institution part). The cut is after the longest
    known sub-unit name (leads) that leaves a tail naming an organization, a tail that is not a
    group without an organization term (is_group_subunit); leading "and", "at", "of", "the",
    dashes and bracketed acronyms are dropped from the tail, and after a phrase in another
    language (not "Clinic of", "Clinic for") its joining words (drop_joining_other). None when
    the segment does not open with a sub-unit lead, or no known name leaves such a tail
    ("Department of Hospital Medicine")."""
    body = _body(segment)
    if not leads or not opens_with_lead(body):
        return None
    other = bool(_OTHER_LEAD_NOT_ENGLISH.match(fold(body)))
    toks = list(_TOKEN.finditer(body))
    words = [t.group().casefold() for t in toks]
    for n in range(len(toks) - 1, 1, -1):
        if " ".join(words[:n]) not in leads:
            continue
        rest = body[toks[n].start():]
        tail = (drop_joining_other(rest, pattern) if other else _TAIL_JUNK.sub("", rest)).strip()
        if tail and names_an_organization(tail, pattern) and not is_group_subunit(tail, pattern):
            return body[: toks[n].start()].rstrip(), tail
    return None


def is_subunit_phrase(
    segment: str,
    pattern: re.Pattern[str],
    leads: frozenset[str] | set[str] = frozenset(),
) -> bool:
    """A sub-unit phrase alone: a group without an organization term (is_group_subunit), or a
    segment that opens with a sub-unit lead (opens_with_lead: Department of, ..., Program in, a
    phrase in another language) and names no institution after the sub-unit's own name
    (subunit_tail, with the known names `leads`)."""
    if is_group_subunit(segment, pattern):
        return True
    if not opens_with_lead(segment):
        return False
    return subunit_tail(segment, pattern, leads) is None


# --------------------------------------------------------------------------------------
# Plan: segments, kinds, queries, the site's country
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Segment:
    index: int
    text: str
    start: int
    end: int
    kind: str  # organization, subunit, location, other
    terms: tuple[str, ...] = ()
    lead: str = ""  # the sub-unit name cut from an organization segment ("" for none)
    query_text: str = ""  # what a query uses: the segment, or its institution part

    @property
    def org_text(self) -> str:
        return self.query_text or self.text


@dataclass(frozen=True)
class Query:
    rank: int  # 1-based among the unit's organization segments
    seg_index: int
    segment: str  # the segment's text the query uses (its institution part after a lead)
    text: str
    location_indexes: tuple[int, ...]


@dataclass(frozen=True)
class Site:
    code: str | None
    status: str
    level: str | None
    readings: tuple[str, ...]
    possible: bool  # some country could pass the check
    evidence: str
    multi_site: bool = False  # two sites in different countries (geography_v2.resolve)


@dataclass(frozen=True)
class UnitPlan:
    unit_id: str
    text: str  # NFC
    segments: tuple[Segment, ...]
    queries: tuple[Query, ...]
    site: Site
    email: bool
    same_as_first_round: bool = False

    @property
    def blocked(self) -> str:
        """Why nothing is sent for this unit ("" when its queries may be sent)."""
        if self.email:
            return "email_not_sent"
        if not self.queries:
            return "no_org_segment"
        if not self.site.possible:
            return "no_country"
        if self.site.multi_site:
            return "multi_site"
        if self.same_as_first_round:
            return "same_as_first_round"
        return ""


def split_segments(text: str) -> list[tuple[str, int, int]]:
    """(segment, start, end) of each non-empty segment between commas and semicolons, stripped;
    offsets refer to the NFC text."""
    t = nfc(text)
    out, start = [], 0
    for m in [*_SPLIT.finditer(t), None]:
        end = m.start() if m else len(t)
        raw = t[start:end]
        seg = raw.strip()
        if seg:
            a = start + (len(raw) - len(raw.lstrip()))
            out.append((seg, a, a + len(seg)))
        if m:
            start = m.end()
    return out


def is_corporate_suffix(segment: str) -> bool:
    return bool(_CORPORATE_SUFFIX.match(nfc(segment).strip()))


def unit_segments(text: str) -> list[tuple[str, int, int, bool]]:
    """split_segments, with each segment that is only a company's legal suffix joined to the one
    before it, the original text between them kept ("MEZOO Co., Ltd."). (segment, start, end,
    bare): bare marks a suffix with no segment before it."""
    t = nfc(text)
    out: list[tuple[str, int, int, bool]] = []
    for seg, a, b in split_segments(t):
        if is_corporate_suffix(seg):
            if out:
                _, a0, _, bare0 = out[-1]
                out[-1] = (t[a0:b], a0, b, bare0)
            else:
                out.append((seg, a, b, True))
            continue
        out.append((seg, a, b, False))
    return out


def _word_spans(seg: str, a: int) -> list[tuple[int, int]]:
    return [
        (a + w.start(), a + w.end())
        for w in _WORD.finditer(seg)
        if any(map(str.isalpha, w.group()))
    ]


def _covered(seg: str, a: int, b: int, ms: Sequence[geo.Mention]) -> bool:
    """Mentions cover every word of the segment."""
    inside = [m for m in ms if m.start < b and m.end > a]
    words = _word_spans(seg, a)
    return bool(inside and words) and all(
        any(m.start <= s and e <= m.end for m in inside) for s, e in words
    )


def _is_place(seg: str, a: int, b: int, ms: Sequence[geo.Mention]) -> bool:
    if any(m.standalone for m in ms if m.start < b and m.end > a):
        return True
    return _covered(seg, a, b, ms)


def is_place_name_with_term(seg: str, a: int, b: int, ms: Sequence[geo.Mention]) -> bool:
    """A segment that holds an organization term and is a place: mentions cover every word
    ("College Station", "College Park"), or a town the parser does not list ("University
    Park")."""
    return lead_key(seg) in PLACE_NAMES_WITH_TERMS or _covered(seg, a, b, ms)


def site_country_check(text: str, code: str) -> bool:
    """The country check of refinement (c) (COUNTRY_CHECK): the site the text reports is in
    `code`, named by a country name or code, a postal code, or a state or province; a city alone
    does not name it, and other countries the text names do not count."""
    return geo.site_names_country(text, code, include_subdivisions=True, include_cities=False)


def country_site(text: str) -> Site:
    """The site's country as the country check reads it, and whether any country could pass:
    the check is tried for every code the text mentions (a code the text never mentions cannot
    be the site's)."""
    r = geo.resolve(text)
    codes = set(r.readings) | set(r.candidates) | set(r.named)
    for m in r.mentions:
        codes |= {m.code} if m.code else set(m.candidates)
    possible = any(site_country_check(text, c) for c in sorted(codes - {None}))
    return Site(
        r.code, r.status, r.level, tuple(r.readings), possible, r.evidence, bool(r.multi_site)
    )


def location_run(segs: Sequence[Segment], s: Segment) -> tuple[int, ...]:
    """The location segments an organization segment's query takes: the first run after it.
    Later organization and sub-unit segments are skipped until the first location; the run ends
    at the next organization or sub-unit segment; "other" segments are skipped."""
    out: list[int] = []
    for x in segs[s.index + 1:]:
        if x.kind == "location":
            out.append(x.index)
        elif x.kind in ("organization", "subunit") and out:
            break
    return tuple(out)


def classify(
    seg: str,
    a: int,
    b: int,
    bare: bool,
    ms: Sequence[geo.Mention],
    pattern: re.Pattern[str],
    leads: frozenset[str] | set[str],
) -> Segment:
    """One segment's kind (index 0; plan_unit sets it), its terms, and a cut sub-unit name."""
    terms = tuple(org_terms_in(seg, pattern))
    if bare:
        return Segment(0, seg, a, b, "other", terms)
    if is_group_subunit(seg, pattern):
        return Segment(0, seg, a, b, "subunit", terms)
    if opens_with_lead(seg):
        cut = subunit_tail(seg, pattern, leads)
        if cut is None:
            return Segment(0, seg, a, b, "subunit", terms)
        lead, tail = cut
        return Segment(0, seg, a, b, "organization", tuple(org_terms_in(tail, pattern)), lead, tail)
    if terms:
        if is_place_name_with_term(seg, a, b, ms):
            return Segment(0, seg, a, b, "location", terms)
        return Segment(0, seg, a, b, "organization", terms, "", seg)
    if _is_place(seg, a, b, ms):
        return Segment(0, seg, a, b, "location", terms)
    return Segment(0, seg, a, b, "other", terms)


def plan_unit(
    unit_id: str,
    text: str,
    pattern: re.Pattern[str],
    leads: frozenset[str] | set[str] = frozenset(),
    first_round_query: str | None = None,
) -> UnitPlan:
    """Segments, kinds, queries and the site of one unit. `leads` are the known sub-unit names
    (lead_vocabulary); `first_round_query` is the text the first round sent for the unit when
    its final answer had no chosen item (status unresolved or no_candidates), else None. A query
    equal to that text can only be the unit's only one (the whole text is then one organization
    segment and its locations)."""
    t = nfc(text)
    ms = geo.mentions(t)
    segs: list[Segment] = []
    for i, (seg, a, b, bare) in enumerate(unit_segments(t)):
        x = classify(seg, a, b, bare, ms, pattern, leads)
        segs.append(Segment(i, x.text, x.start, x.end, x.kind, x.terms, x.lead, x.query_text))
    queries: list[Query] = []
    for s in segs:
        if s.kind != "organization":
            continue
        locs = location_run(segs, s)
        q = ", ".join([s.org_text, *(segs[i].text for i in locs)])
        queries.append(Query(len(queries) + 1, s.index, s.org_text, q, locs))
    email = ror.has_email(t) or any(ror.has_email(q.text) for q in queries)
    same = first_round_query is not None and any(q.text == first_round_query for q in queries)
    return UnitPlan(str(unit_id), t, tuple(segs), tuple(queries), country_site(t), email, same)


def risk_flags(plan: UnitPlan, q: Query, pattern: re.Pattern[str]) -> list[str]:
    """The risk flags of a match accepted on query `q` (RISK_FLAGS order)."""
    seg = plan.segments[q.seg_index]
    text = _body(q.segment)
    later_org = any(x.rank > q.rank for x in plan.queries)
    flags = {
        "subunit_tail": bool(seg.lead),
        "generic_segment": not names_an_organization(q.segment, pattern),
        "corporate": any(t.casefold().rstrip(".") in _CORPORATE_TERMS for t in seg.terms),
        "non_english_lead": bool(_NON_ENGLISH_LEAD.match(fold(text)))
        and not opens_with_other_language_phrase(text),
        "center_first": bool(_CENTER_LEAD.match(text)) and later_org,
        "key_laboratory": bool(_KEY_LAB.match(text)),
        "later_segment": q.rank > 1,
    }
    return [f for f in RISK_FLAGS if flags[f]]


# --------------------------------------------------------------------------------------
# Answers and the left-to-right decision
# --------------------------------------------------------------------------------------


@dataclass
class Attempt:
    rank: int
    seg_index: int
    segment: str
    query: str
    answer: str  # chosen, no_chosen, no_items, response_error, http_<code>
    chosen_id: str = ""
    chosen_name: str = ""
    chosen_country: str = ""
    country_check: str = ""  # pass, fail ("" when nothing was chosen)
    accepted: bool = False
    why: str = ""
    parsed: dict[str, Any] = field(default_factory=dict, repr=False)

    def record(self) -> dict[str, Any]:
        return {k: v for k, v in vars(self).items() if k != "parsed"}


@dataclass
class Decision:
    state: str  # accepted, rejected, needs, blocked, error
    attempts: list[Attempt]
    next_query: Query | None = None
    accepted: Attempt | None = None
    body: dict[str, Any] | None = None
    why_code: str = ""
    why: str = ""


def judge_answer(plan: UnitPlan, q: Query, line: Mapping[str, Any]) -> Attempt:
    """One segment's final answer: accepted only for a chosen item whose record country passes
    the country check on the unit text."""
    a = Attempt(q.rank, q.seg_index, q.segment, q.text, "")
    if not ror.is_ok(line):
        a.answer = f"http_{line.get('status_code')}"
        a.why = str(line.get("error") or f"HTTP {line.get('status_code')}")
        return a
    row = ror.parse_affiliation(plan.unit_id, line["body"])
    a.parsed = row
    if row["status"] == "error":
        a.answer, a.why = "response_error", str(row["error"])
    elif row["status"] == "no_candidates":
        a.answer, a.why = "no_items", "no items"
    elif row["status"] == "unresolved":
        a.answer = "no_chosen"
        a.why = f"no chosen item (top candidate {row['top_candidate_id']})"
    else:
        cc = str(row["country_code"] or "")
        a.answer, a.chosen_id, a.chosen_name, a.chosen_country = (
            "chosen",
            row["ror_id"],
            row["ror_name"],
            cc,
        )
        ok = bool(cc) and site_country_check(plan.text, cc)
        a.country_check = "pass" if ok else "fail"
        a.accepted = ok
        if not ok:
            site = "|".join(plan.site.readings) or "none"
            a.why = f"country check: record in {cc or 'no country'}, text site {site}"
    return a


def decide(plan: UnitPlan, answers: Mapping[str, Mapping[str, Any]]) -> Decision:
    """Left to right over the organization segments, with the final answers known so far
    (key: query text). `needs` names the next query to send."""
    if plan.blocked:
        return Decision("blocked", [], why_code=plan.blocked, why=BLOCKED_WHY[plan.blocked])
    attempts: list[Attempt] = []
    for q in plan.queries:
        line = answers.get(q.text)
        if line is None:
            return Decision("needs", attempts, next_query=q)
        a = judge_answer(plan, q, line)
        attempts.append(a)
        if a.accepted:
            return Decision("accepted", attempts, accepted=a, body=dict(line["body"]))
        if a.answer == "response_error":
            return Decision(
                "error", attempts, why_code="response_error", why=f"segment {q.rank}: {a.why}"
            )
    answers_seen = {a.answer for a in attempts}
    if "chosen" in answers_seen:
        code = "country_mismatch"
    elif "no_chosen" in answers_seen:
        code = "no_chosen_item"
    elif any(x.startswith("http_") for x in answers_seen):
        code = "http_4xx"  # no answer with items, and a final 4xx: status error at the write
    else:
        code = "no_items"
    why = "; ".join(f"segment {a.rank}: {a.why}" for a in attempts)
    return Decision("rejected", attempts, why_code=code, why=why)


def final_answers(
    lines: Iterable[Mapping[str, Any]], retry_status: Iterable[int] = ror.DEFAULT_RETRY_STATUS
) -> dict[str, Mapping[str, Any]]:
    """Per query, its final affiliation answer (a 200 with a JSON object wins over a final 4xx;
    within a kind of answer the latest wins)."""
    retry = set(retry_status)
    out: dict[str, Mapping[str, Any]] = {}
    for line in lines:
        if line.get("kind") != "affiliation" or not ror.is_final(line, retry):
            continue
        k = str(line.get("key"))
        if ror.is_ok(line) or not (k in out and ror.is_ok(out[k])):
            out[k] = line
    return out


def last_lines(lines: Iterable[Mapping[str, Any]], kind: str) -> dict[str, Mapping[str, Any]]:
    """Per key, its latest line of `kind` (for the error of a request that never got a final
    answer)."""
    out: dict[str, Mapping[str, Any]] = {}
    for line in lines:
        if line.get("kind") == kind:
            out[str(line.get("key"))] = line
    return out


# --------------------------------------------------------------------------------------
# Requests
# --------------------------------------------------------------------------------------


def run_pass2(
    client: ror.RorClient,
    plans: Iterable[UnitPlan],
    lines: Iterable[Mapping[str, Any]],
    stop_after_consecutive_failures: int = 5,
) -> tuple[ror.RunStats, list[str]]:
    """Send, unit by unit and left to right, each query a decision needs and the archive holds no
    final answer for; a query is sent at most once per run. Mirrors ror.run_requests: only
    queries never tried before count toward the stop after repeated failures. Returns the
    request counts and the units left pending (a request that failed in this run)."""
    lines = list(lines)
    retry = client.retry.retry_status
    answers = final_answers(lines, retry)
    tried = ror.tried_keys(lines, "affiliation")
    stats, seen, pending, in_a_row = ror.RunStats(), set(), [], 0
    for plan in plans:
        while True:
            d = decide(plan, answers)
            if d.state != "needs":
                break
            assert d.next_query is not None
            q = d.next_query.text
            if q in seen:  # failed earlier in this run: the unit waits for a resume
                pending.append(plan.unit_id)
                break
            seen.add(q)
            if ror.has_email(q):  # plan_unit blocks such units; this guard never sends one
                raise RuntimeError("A query holding an e-mail address reached the sender.")
            line = client.fetch("affiliation", q, client.affiliation_url(q))
            stats.sent += 1
            if ror.is_ok(line):
                stats.ok += 1
                answers[q] = line
                in_a_row = 0
                continue
            if ror.is_final(line, retry):
                stats.final_errors += 1
                answers[q] = line
            else:
                stats.failed += 1
                if q in tried:
                    stats.failed_again += 1
            if q not in tried:
                in_a_row += 1
                if in_a_row >= stop_after_consecutive_failures:
                    stats.stopped = True
                    return stats, pending
    return stats, pending


def accepted_ids(
    plans: Iterable[UnitPlan],
    lines: Iterable[Mapping[str, Any]],
    retry_status: Iterable[int] = ror.DEFAULT_RETRY_STATUS,
) -> set[str]:
    """The chosen ROR IDs of the accepted units (the starts of the successor and parent walks)."""
    answers = final_answers(lines, retry_status)
    out: set[str] = set()
    for p in plans:
        d = decide(p, answers)
        if d.state == "accepted" and d.accepted is not None:
            out.add(d.accepted.chosen_id)
    return out


# --------------------------------------------------------------------------------------
# Tables
# --------------------------------------------------------------------------------------


def _summary_check(d: Decision) -> str:
    if d.state == "accepted":
        return "pass"
    if d.why_code == "no_country":
        return "no_country"
    if any(a.country_check == "fail" for a in d.attempts):
        return "fail"
    if d.state == "rejected" and d.why_code != "http_4xx":
        return "no_chosen"
    return "not_checked"


def _unaccepted_row(plan: UnitPlan, d: Decision, latest: Mapping[str, Mapping[str, Any]]):
    row = ror.blank_row(plan.unit_id)
    lead = next((a for a in d.attempts if a.answer in ("chosen", "no_chosen")), None)
    if lead is not None:
        p = lead.parsed
        row.update(n_items=p["n_items"], matching_type=p["matching_type"], substring=p["substring"])
        if lead.answer == "chosen":  # a chosen item the country check rejected
            row.update(
                top_candidate_id=p["ror_id"],
                top_candidate_name=p["ror_name"],
                top_candidate_score=p["chosen_score"],
                runner_up_id=p["runner_up_id"],
                runner_up_name=p["runner_up_name"],
                runner_up_score=p["runner_up_score"],
            )
        else:
            row.update(
                top_candidate_id=p["top_candidate_id"],
                top_candidate_name=p["top_candidate_name"],
                top_candidate_score=p["top_candidate_score"],
            )
    if d.state == "needs":
        assert d.next_query is not None
        line = latest.get(d.next_query.text)
        err = "no request sent" if line is None else str(line.get("error") or "no final answer")
        row.update(status="error", error=f"segment {d.next_query.rank}: {err}")
    elif d.state == "error" or d.why_code in ("email_not_sent", "http_4xx"):
        row.update(status="error", error=d.why)
    elif d.state == "blocked":
        row["status"] = "not_queried"
    elif lead is not None:
        row["status"] = "unresolved"
    else:
        row["status"] = "no_candidates"
    row["affiliation_status"] = row["status"]
    return row


def details_record(
    plan: UnitPlan, d: Decision, pattern: re.Pattern[str] | None = None
) -> dict[str, Any]:
    acc = d.accepted
    why_code = d.why_code
    why = d.why
    if d.state == "needs":
        why_code, why = "request_failed", "a needed request has no final answer"
    flags: list[str] = []
    if acc is not None and pattern is not None:
        q = next(x for x in plan.queries if x.rank == acc.rank)
        flags = risk_flags(plan, q, pattern)
    return {
        "unit_id": plan.unit_id,
        "n_segments": len(plan.segments),
        "segments": json.dumps([s.text for s in plan.segments], ensure_ascii=False),
        "segment_kinds": json.dumps([s.kind for s in plan.segments]),
        "segment_leads": json.dumps([s.lead for s in plan.segments], ensure_ascii=False),
        "n_org_segments": len(plan.queries),
        "queries": json.dumps([q.text for q in plan.queries], ensure_ascii=False),
        "site_country": plan.site.code or "",
        "site_status": plan.site.status,
        "site_level": plan.site.level or "",
        "site_readings": "|".join(plan.site.readings),
        "site_multi_site": plan.site.multi_site,
        "country_possible": plan.site.possible,
        "same_as_first_round": plan.same_as_first_round,
        "segments_tried": len(d.attempts),
        "attempts": json.dumps([a.record() for a in d.attempts], ensure_ascii=False),
        "state": d.state,
        "accepted_rank": acc.rank if acc else 0,
        "accepted_segment": acc.segment if acc else "",
        "accepted_query": acc.query if acc else "",
        "chosen_id": acc.chosen_id if acc else "",
        "country_check": _summary_check(d),
        "why_code": "" if acc else why_code,
        "why_not_accepted": "" if acc else why,
        "risk_flags": "|".join(flags),
    }


def build_rows(
    plans: Sequence[UnitPlan],
    lines: list[Mapping[str, Any]],
    unit_keys: Mapping[str, str],
    retry_status: Iterable[int] = ror.DEFAULT_RETRY_STATUS,
    cache: Mapping[str, Mapping[str, Any]] | None = None,
    pattern: re.Pattern[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The match table (MATCH_COLUMNS: the first round's columns, then segment_query and
    country_check) and the details table, one row per plan. An accepted unit's row is built by
    ror.build_matches from its accepted answer, so it follows rules r4 (successor) and r3 (top
    parent) with the records this archive holds, and source is second_pass. With the term
    `pattern`, the details carry each accepted match's risk flags."""
    cache = ror.record_cache(lines) if cache is None else cache
    answers = final_answers(lines, retry_status)
    latest = last_lines(lines, "affiliation")
    records = [x for x in lines if x.get("kind") == "record"]
    decisions = [(p, decide(p, answers)) for p in plans]
    acc_units, acc_lines = [], []
    for p, d in decisions:
        if d.state == "accepted":
            acc_units.append({"unit_id": p.unit_id, "unit_key": unit_keys.get(p.unit_id, "")})
            acc_lines.append(
                {"kind": "affiliation", "key": p.unit_id, "status_code": 200, "body": d.body}
            )
    built = {
        r["unit_id"]: r for r in ror.build_matches(acc_units, [*acc_lines, *records], cache)
    }
    rows, details = [], []
    for p, d in decisions:
        if d.state == "accepted":
            assert d.accepted is not None
            row = built[p.unit_id]
            row.update(source=SOURCE, segment_query=d.accepted.query, country_check="pass")
        else:
            row = _unaccepted_row(p, d, latest)
            row.update(segment_query="", country_check=_summary_check(d))
        row["normalized_name"] = str(unit_keys.get(p.unit_id, "") or "")
        row["unmatched"] = row["status"] != "matched"
        rows.append({c: row[c] for c in MATCH_COLUMNS})
        details.append(details_record(p, d, pattern))
    return rows, details
