"""Helpers for the interactive explorer of the harmonized institution and unit networks.

The institution networks come from network_v2_1 (build_window, network_row, edge_table,
institution_table); this module holds what the explorer adds around them:

- display_unit_text: the unit text shown in the explorer, with personal names and author tags
  removed (the cleaned affiliations still carry JAMA-style "(Dr Name)" tags and a few
  "Dr NAME Firstname," lead-ins); a text with an e-mail address is withheld (and the unit view
  drops such a unit: drop_unit);
- unit_pairs and unit_view: the unit co-occurrence network, counted as A13 counts unit pairs
  (network_v2_1.unit_pair_table): every pair of distinct units on a publication, weight
  1/(n_units - 1);
- std_unit_node_map, std_unit_label, written_forms, compare_unit_view, digest (v11): the unit
  views draw the standardized units (config/units_std_v2.yaml) as network_v2_1 builds their
  network with the node set swapped, shown by their display name, with their written forms;
- louvain (communities), structured_layout and grouped_layout (a layout that keeps communities
  apart and packs small components around as separate cliques; see the section comment),
  forceatlas2 (Barnes-Hut, numba, a fixed seed), quantize and rotate_onto;
- b64: compact little-endian arrays for the page's data blobs.
"""

from __future__ import annotations

import base64
import hashlib
import re
import unicodedata
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import NamedTuple

import numba as nb
import numpy as np
import pandas as pd

from ai_diabetology import geography_v2 as gv
from ai_diabetology.geography_v2 import COUNTRY_NAME
from ai_diabetology.ror import has_email
from ai_diabetology.unit_std import draw_key

# --------------------------------------------------------------------------------------
# Unit texts
# --------------------------------------------------------------------------------------

_TITLE = (
    r"(?:Assoc(?:iate)?\.?\s+Prof(?:essor)?|Asst\.?\s+Prof(?:essor)?|Professors?|Profs?|Drs?|"
    r"Mr|Mrs|Ms|Mss|Mses|Messrs|Miss|Sir|Dame)"
)
# A parenthetical that holds a personal title followed by a space: "(Dr Smith)", "(Ms Roe and
# Mr Doe)", "(Drs Roe and Doe)".
_PAREN_TITLE = re.compile(rf"\s*\((?=[^()]*\b{_TITLE}\.?\s)[^()]*\)")
# Initials only: "(S.S.)", "(A.B., C.D.)".
_PAREN_INITIALS = re.compile(r"\s*\((?:[A-Z]\.\s?){1,4}(?:\s*(?:,|and|&)\s*(?:[A-Z]\.\s?){1,4})*\)")
_PAREN = re.compile(r"\s*\(([^()]*)\)")
_LIST_SPLIT = re.compile(r"\s*(?:,|;|\band\b|&)\s*")
_SURNAME_ITEM = re.compile(
    r"^(?:[A-Z][\w'’-]+)(?:\s+(?:van|der|de|del|da|di|von|[A-Z][\w'’-]+)){0,2}$"
)
# Words that make a segment or parenthetical an organization, a unit, a field or a place, so it
# is kept even when it opens with a title ("Dr. Mohan's Diabetes Specialities Centre", "Dr. Homi
# Bhabha Road").
_KEEP_WORDS = re.compile(
    r"(?i)hospital|college|cent(?:re|er)|universit|institut|foundation|school|clinic|laborator|"
    r"department|dept|faculty|research|trust|medical|health|academy|society|association|"
    r"program|division|section|service|unit\b|group|olog|ics\b|science|care|nursing|pharma|"
    r"vidyapeeth|vidyapith|mahavidyalaya|sansthan|nagar|marg\b|road|street|avenue|\bave\b|"
    r"building|hall\b|house|campus|block|chair|professorship|award|fellow|memorial|polyclinic|"
    r"fondazione|fundaci|fundac|fondation|stiftung|stichting|ospedal|hopital|klinik|istituto|"
    r"\bvia\b|viale|piazza|calle|\brue\b|avenida|\bav\.|\brua\b|strasse|straße|plaza|largo|passeig|"
    r"\d"
)
_SEGMENT_PERSON = re.compile(rf"^\(?\s*{_TITLE}\.?\s+[A-Z][\w'’.-]*(?:\s+[\w'’.-]+){{0,4}}\)?$")
# A correspondence or authorship note runs to the end of the text and names a person: "...
# China. Corresponding author: <name>", "Correspondence to: Professor <name>, <address>".
_CORRESPONDENCE = re.compile(
    r"(?i)[\s.,;]*\b(?:corresponding\s+authors?|correspondence(?:\s+to)?\s*:|address(?:\s+for)?\s+"
    r"correspondence|reprint\s+requests?|author\s+to\s+whom)(?:\b|(?<=:)).*$"
)
# A clause that says who someone is: "<Name> is an assistant professor in ...", "<Name>, <Name>
# and <Name> are with the Department of ...", "<Name>, MPH, BDS, is Research Associate". The
# clause before the verb is split into items; the trailing items that are names or degrees are
# removed (_strip_name_subjects, a scan rather than one pattern, so no text can make it slow).
_VERB = re.compile(
    r",?\s+(?:is|are|was|were|has|have|practices|works|serves|holds)\b\s*(?:an?\s+|the\s+)?"
)
_ITEM_SPLIT = re.compile(r"\s*,\s*(?:and\s+|&\s*)?|\s+and\s+|\s*&\s*")
_NAME_WORD = re.compile(
    r"^(?:[A-Z][A-Za-z'’-]*[a-z][A-Za-z'’-]*|(?:[A-Z]\.-?){1,3}|[A-Z]|van|de|der|von|da|di|del|Le)$"
)
# a sentence or clause end: "; ", or ". " not after an initial ("Cassondra L. Walker")
_CLAUSE_END = re.compile(r"(?<!\b[A-Z])\.\s+|;\s+")
_NOT_NAME = {"the", "this", "it", "they", "we", "our", "all", "also", "he", "she", "these", "those"}
# A sentence about authorship ("These authors contributed equally", "... are joint senior
# co-authors") can carry names; it is dropped whole.
_AUTHORSHIP = re.compile(
    r"(?i)(?:^|(?<=[.;]\s))[^.;]*\b(?:contributed\s+equally|co-?authors?(?!\s*:)|first\s+author(?!\s*:))"
    r"\b[^.;]*[.;]?\s*"
)
# A segment of two or three capitalized words followed by a degree segment is a person's name
# ("Jiang He, MD, PhD"); the degrees are a closed list, so "Bethesda, MD" is not read as one.
_DEGREE = re.compile(
    r"^(?:MD|M\.D\.|PhD|Ph\.D\.|MPH|MSc|MS|BS|BSc|BSN|MSN|RN|DNP|MBBS|DO|PharmD|DrPH|MBA|MA|RD|"
    r"CDE|CDCES|NP|APRN|FACP|FRCP|FACE|DPhil|MBChB|BDS|RDH)\.?$"
)
_PLAIN_NAME = re.compile(r"^(?:and\s+)?[A-Z][a-z'’-]+(?:\s+(?:[A-Z]\.\s?)*[A-Z][a-z'’-]+){1,2}$")
# A segment that is a person's name with initials: "K. Li", "T. D. Sambare", "Nick L. S. Fung".
_SEGMENT_INITIALS_NAME = re.compile(
    r"^(?:(?:[A-Z]\.\s?-?){1,2}\s?[A-Z][a-z'’]+(?:-[A-Z][a-z'’]+)?"
    r"|[A-Z][a-z'’]+(?:\s+[A-Z]\.){1,2}\s+[A-Z][a-z'’]+(?:-[A-Z][a-z'’]+)?)$"
)
# A name with initials run on after an all-capitals word, the separator lost: "..., USA N. P.
# Douglass".
_RUNON_NAME = re.compile(r"(?<=[A-Z]{2})(?:\s+(?:[A-Z]\.\s?){1,2}[A-Z][a-z'’]+)+$")
# Items of a parenthetical author tag: initials with periods ("S.-A.C.", "M.v.E.", "D.O.H"),
# an initial and a surname ("Y. Yang"), or a surname and an initial ("Liu L").
_TAG_ITEM = re.compile(
    r"^(?:[A-Z]\.\s?-?(?:[A-Za-z]\.\s?-?){0,6}[A-Z]?|(?:[A-Z]\.\s?-?)+\s?[A-Z][a-z'’-]+\.?)$"
)
_TAG_ITEM_END = re.compile(r"^[A-Z][a-z'’]+\s[A-Z]$")  # "Liu L", only at the very end
_PLACE_WORDS = {n.lower() for n in COUNTRY_NAME.values()} | {
    "hong kong",
    "macau",
    "macao",
    "taiwan",
    "korea",
    "usa",
    "uk",
    "england",
    "scotland",
    "wales",
    "mainland",
    "espana",
    "brasil",
    "deutschland",
    "italia",
    "france",
    "mexico",
    "polska",
}
_INITIALS_ITEM = re.compile(r"^[A-Z]{1,3}(?:-[A-Z]{1,3})?$")
_SEP = re.compile(r"(,\s*)")
_PREFIX = re.compile(
    r"(?i)^(?:Author(?:'s|s'|s)?\s+Affiliations?\s*:\s*|(?:co-?)?first\s+author\s*:\s*|"
    r"(?-i:From\s+(?:the\s+)?(?=[A-Z])))"
)


def _is_name_list(inner: str) -> bool:
    """A parenthetical of author initials without periods ("YKZ, WJZ", "C-YH, L-TL") or of
    surnames: three or more, or two joined by "and" ("Biron, Sinha, and Aluthge"). Two places
    ("Valencia, Espana") are not a name list."""
    items = [s for s in _LIST_SPLIT.split(inner.strip()) if s]
    if len(items) >= 2 and all(_INITIALS_ITEM.match(s) for s in items):
        return True
    if _KEEP_WORDS.search(inner):
        return False
    joined = len(items) == 2 and re.search(r"\band\b|&", inner) is not None
    if len(items) < 3 and not joined:
        return False
    return all(_SURNAME_ITEM.match(s) and not s.isupper() for s in items)


def _is_author_tag(
    inner: str,
    at_end: bool,
    person_names: PersonNames | None = None,
    places: Collection[str] = frozenset(),
    own: Collection[str] = frozenset(),
) -> bool:
    """A parenthetical of author initials or surnames: every item an initials tag ("S.-A.C.",
    "Y. Yang", "Liu L"); or, at the very end of the text, one or two single surnames
    ("(Santos)", "(Xue, Zou)") that are not a place or an organization.

    With places (folded place keys: the gazetteer) or own (folded names and acronyms of the
    unit's institution), a word that is one of them is not a surname; with person_names (the
    cohort's authors), a single word is a surname only when it is an author's surname. Fault
    (v11 review, 30 Nov 2026): "(Shenzhen)", "(Shanghai)", "(Alberta)", "(Inserm)", "(Hons)"
    were removed as surnames, so two units of one institution showed one name; and "(Microbiologia
    I)" as "Liu L". Without these arguments the rule is as rules v2 (unit_std_build) applied
    it."""
    items = [x for x in _LIST_SPLIT.split(inner.strip()) if x]
    if not items:
        return False

    def end_item(x: str) -> bool:  # "Liu L"; with person_names, an author's surname only
        return bool(at_end and _TAG_ITEM_END.match(x)) and (
            person_names is None or fold_name(x.split()[0]) in person_names.surnames
        )

    if all(_TAG_ITEM.match(x) or end_item(x) for x in items):
        return True
    if not at_end or len(items) > 2 or _KEEP_WORDS.search(inner):
        return False
    single = re.compile(r"^(?:(?:van|de|von|da|di|del)\s)?[A-Z][a-z'’-]+$")
    if not all(single.match(x) and x.lower() not in _PLACE_WORDS for x in items):
        return False
    if any(_place_key(x) in places or fold_name(x) in own for x in items):
        return False
    if person_names is not None:
        return all(fold_name(x) in person_names.surnames for x in items)
    return True


def _is_degree(item: str) -> bool:
    return bool(_DEGREE.match(item)) or bool(
        re.fullmatch(r"[A-Z][A-Za-z-]{1,7}", item) and sum(c.isupper() for c in item) >= 2
    )


def _is_person(item: str) -> bool:
    """One to four words, each a capitalized word, initials or a name particle, one of them a word
    with lower-case letters, none an organization word, the whole not a place."""
    words = item.split()
    if not 1 <= len(words) <= 4 or words[0].lower() in _NOT_NAME or _KEEP_WORDS.search(item):
        return False
    if item.lower() in _PLACE_WORDS:
        return False
    return all(_NAME_WORD.match(w) for w in words) and any(re.search(r"[a-z]{2}", w) for w in words)


def _strip_name_subjects(t: str) -> str:
    """t with each clause's named subject and its verb removed; organization items before the
    names stay ("Southern Medical University, <name>, BS, is Nurse" -> "Southern Medical
    University, Nurse"). A clause runs from the last sentence end or "; " to the verb. \x00
    marks where a predicate now starts a sentence, for capitalizing."""
    out = []
    pos = 0
    for m in _VERB.finditer(t):
        if m.start() < pos:
            continue
        cs = pos
        for b in _CLAUSE_END.finditer(t, pos, m.start()):
            cs = b.end()
        clause = t[cs : m.start()]
        starts = [0] + [x.end() for x in _ITEM_SPLIT.finditer(clause)]
        ends = [x.start() for x in _ITEM_SPLIT.finditer(clause)] + [len(clause)]
        k = len(starts) - 1
        named = False
        while k >= 0:
            item = re.sub(r"^and\s+", "", clause[starts[k] : ends[k]].strip())
            if item and _is_degree(item):
                k -= 1
            elif item and _is_person(item):
                named = True
                k -= 1
            else:
                break
        if not named:
            continue
        keep = clause[: ends[k]].rstrip(" ,;&") if k >= 0 else ""
        keep = re.sub(r"\s+and$", "", keep)
        out.append(t[pos:cs] + (keep + ", " if keep else "\x00"))
        pos = m.end()
    out.append(t[pos:])
    return "".join(out)


class ShownText(NamedTuple):
    """A unit text as the explorer shows it: the text, what was done ("kept", "edited",
    "withheld") and whether a cohort author's name was among what was removed."""

    text: str
    status: str
    person: bool


def display_unit_text(
    text: str,
    person_names: PersonNames | None = None,
    places: Collection[str] = frozenset(),
    own: Collection[str] = frozenset(),
) -> tuple[str, str]:
    """The unit text the explorer shows, and what was done: "kept", "edited" (author tags,
    correspondence notes, a personal-name segment or a sentence's named subject removed) or
    "withheld" (an e-mail address, or nothing left).

    person_names (the cohort's authors, person_names_from_authors), places and own (see
    _is_author_tag) are optional; without them the text is shown as rules v2 (unit_std_build)
    read it. With person_names (v11 review, 30 Nov 2026: rule S2 took an author's name as the
    unit name in 14 standardized units, and the page showed it) a segment that is only an
    author's forename, initials and surname is removed, a leading "<forename> <surname>"
    before a unit word ("Department", "Division", ...) is cut, and so is a trailing quoted
    author's name; a place is never read as a name."""
    return shown_unit_text(text, person_names, places, own)[:2]


def shown_unit_text(
    text: str,
    person_names: PersonNames | None = None,
    places: Collection[str] = frozenset(),
    own: Collection[str] = frozenset(),
) -> ShownText:
    """display_unit_text, and whether a cohort author's name was removed (ShownText.person)."""
    raw = str(text or "")
    if has_email(raw):
        return ShownText("", "withheld", False)
    person = False
    t = _PREFIX.sub("", raw.strip())
    t = _CORRESPONDENCE.sub("", t)
    t = _AUTHORSHIP.sub("", t)
    t = _strip_name_subjects(t)
    t = re.sub(r"\x00(\w)", lambda m: m.group(1).upper(), t).replace("\x00", "")
    t = _PAREN_TITLE.sub("", t)
    t = _PAREN_INITIALS.sub("", t)

    def paren(m: re.Match) -> str:
        nonlocal person
        inner = m.group(1)
        if _is_name_list(inner):
            return ""
        at_end = m.end() >= len(m.string.rstrip(" .;,"))
        if _is_author_tag(inner, at_end, person_names, places, own):
            # with person_names, every item but an initials tag was matched to an author
            person = person or person_names is not None and not all(
                _TAG_ITEM.match(x) for x in _LIST_SPLIT.split(inner.strip()) if x
            )
            return ""
        return m.group(0)

    t = _PAREN.sub(paren, t)
    if person_names is not None:
        q = _QUOTED_END.search(t)
        if q and _is_listed_person(q.group(1), person_names, places):
            t, person = t[: q.start()], True
    parts = _SEP.split(t)  # segment, separator, segment, ...
    segs = parts[0::2]
    kept = []
    for i, (seg, sep) in enumerate(zip(segs, [*parts[1::2], ""], strict=True)):
        st = seg.strip()
        nxt = segs[i + 1].strip() if i + 1 < len(segs) else ""
        if (
            _PLAIN_NAME.match(st)
            and _DEGREE.match(nxt)
            and not _KEEP_WORDS.search(st)
            and st.split()[-1].lower() not in _PLACE_WORDS
        ):
            continue
        st = re.sub(r"^and\s+", "", st)
        if (
            _SEGMENT_PERSON.match(st) or _SEGMENT_INITIALS_NAME.match(st)
        ) and not _KEEP_WORDS.search(seg):
            last = re.split(r"[\s.]+", st.rstrip("."))[-1].lower() if st else ""
            if last not in _PLACE_WORDS and not re.search(r"(?i)china|\bbox\b", st):
                continue
        if person_names is not None:
            if _is_listed_person(st, person_names, places):
                person = True
                continue
            lead = _LEADING_NAME.match(seg)
            if lead and _is_listed_person(lead.group(1), person_names, places):
                seg, person = seg[: lead.start(1)] + seg[lead.end(0) :], True
        kept.append(_RUNON_NAME.sub("", seg) + sep)
    t = "".join(kept)
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+([,;.)])", r"\1", t)
    t = re.sub(r"\(\s*\)", "", t).strip(" ,;")
    # a degree with "(Hons)", which the person-name rules no longer read as a surname
    degrees = re.sub(r"\s*\(Hons\.?\)", "", t) if person_names is not None else t
    if not t or all(_DEGREE.match(x.strip()) for x in degrees.split(",")):  # nothing, or degrees
        return ShownText("", "withheld", person)
    return ShownText(t, ("kept" if t == raw.strip() else "edited"), person)


# --------------------------------------------------------------------------------------
# The cohort's authors (v11 review, 30 Nov 2026)
# --------------------------------------------------------------------------------------

# a token that is an initial: "N", "N.", "J.-P."
_INITIAL = re.compile(r"^[A-Z]\.?(?:-?[A-Z]\.?)?$")
_NAME_TOKEN = re.compile(r"^[A-Z][\w'’.-]*$")
# a leading "<forename> [initials] <surname> " before a unit word
_UNIT_WORDS = r"(?:Department|Division|Center|Centre|Institute|Laboratory|School|Unit)\b"
_LEADING_NAME = re.compile(rf"^\s*((?:[A-Z][\w'’.-]*\s+){{2,5}}?)(?={_UNIT_WORDS})")
# whole words that make a text an organization's (a surname may hold "care": "Carey")
_ORG_WORD = re.compile(
    r"(?i)\b(?:department|dept|division|cent(?:er|re)|institute|laborator\w*|school|unit|"
    r"hospital|universit\w*|college|clinic|faculty|foundation|program|section|service)\b"
)
# a trailing quoted name, the closing quote optional: ' Department "<name>' or '... «<name>»'
_QUOTED_END = re.compile(r"\s*[\"“„«‘]\s*([^\"“”„«»‘’]+?)\s*[\"”»’]?\s*[.;,]?$")


def fold_name(text: str) -> str:
    """A name's letters only: accents removed, lower case ("Caballero-Alvarado" ->
    "caballeroalvarado"); check_network_explorer.mjs folds the same way."""
    t = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(ch for ch in t if not unicodedata.combining(ch) and ch.isalpha()).lower()


def _place_key(text: str) -> str:
    return gv._key(text)


@dataclass(frozen=True)
class PersonNames:
    """The cohort's authors: (forename, surname) pairs, each folded (fold_name); the forename
    without initials, whole and its first word; and every surname (from full and short author
    names)."""

    pairs: frozenset[tuple[str, str]]
    surnames: frozenset[str]

    def full_names(self) -> list[str]:
        """Each pair's folded full name, forename then surname: what check.json digests."""
        return sorted({f + s for f, s in self.pairs})

    @staticmethod
    def union(parts: Iterable[PersonNames]) -> PersonNames:
        pairs: set[tuple[str, str]] = set()
        surnames: set[str] = set()
        for x in parts:
            pairs |= x.pairs
            surnames |= x.surnames
        return PersonNames(frozenset(pairs), frozenset(surnames))


def name_key(span: str) -> str:
    """A span's folded words without initials, joined: compared with PersonNames.full_names
    (check_network_explorer.mjs: nameKey). Empty unless the span holds two to six words, two of
    them not initials."""
    words = span.split()
    core = [w for w in words if not _INITIAL.match(w)]
    if not 2 <= len(words) <= 6 or len(core) < 2:
        return ""
    return fold_name("".join(core))


def name_spans(text: str) -> list[str]:
    """The spans of a shown unit text that could be a person's name alone, in the shapes the
    person-name rules remove: the whole text, each segment between commas or semicolons, a
    segment's words before a unit word, and a trailing quoted span. check_network_explorer.mjs
    (nameSpans) takes the same spans and fails on one whose name_key is a cohort author's full
    name, unless check.json lists it as kept with a reason."""
    t = str(text or "").strip()
    if not t:
        return []
    out = [t]
    for seg in re.split(r"[,;]", t):
        seg = seg.strip()
        if seg and seg != t:
            out.append(seg)
        lead = _LEADING_NAME.match(seg)
        if lead:
            out.append(lead.group(1).strip())
    q = _QUOTED_END.search(t)
    if q:
        out.append(q.group(1).strip())
    return out


def _forename_forms(forename: str) -> set[str]:
    words = [w for w in re.split(r"\s+", forename.strip()) if w and not _INITIAL.match(w)]
    if not words:
        return set()
    return {x for x in (fold_name("".join(words)), fold_name(words[0])) if x}


def person_names_from_authors(
    full_names: Iterable[str], short_names: Iterable[str] = ()
) -> PersonNames:
    """PersonNames from PubMed author names: full names "Surname, Forename [Initials]" (FAU)
    and short names "Surname AB" (AU, surnames only). A full name without a comma (a
    collective author) is not a person's name."""
    pairs: set[tuple[str, str]] = set()
    surnames: set[str] = set()
    for n in full_names:
        sur, comma, fore = str(n or "").partition(",")
        s = fold_name(sur)
        if not comma or not s:
            continue
        surnames.add(s)
        pairs.update((f, s) for f in _forename_forms(fore))
    for n in short_names:
        words = str(n or "").split()
        if len(words) >= 2 and re.fullmatch(r"[A-Z]{1,4}", words[-1]):
            s = fold_name(" ".join(words[:-1]))
            if s:
                surnames.add(s)
    return PersonNames(frozenset(pairs), frozenset(surnames))


def _is_place(text: str, places: Collection[str]) -> bool:
    k = _place_key(text)
    return k in _PLACE_WORDS or k in places or (k in gv.NAMES and gv.NAMES[k].kind != "blocker")


def _is_listed_person(text: str, person_names: PersonNames, places: Collection[str]) -> bool:
    """text is only a cohort author's forename, initials and surname, in that order, and not
    a place or an organization ("Hong Kong" is never a forename and a surname). The
    organization words are whole words here, not _KEEP_WORDS' stems ("Carey" holds "care")."""
    t = text.strip().rstrip(".")
    words = t.split()
    if not 2 <= len(words) <= 6 or _ORG_WORD.search(t) or _is_place(t, places):
        return False
    if not all(_NAME_TOKEN.match(w) for w in words):
        return False
    core = [w for w in words if not _INITIAL.match(w)]
    if len(core) < 2 or _INITIAL.match(words[0]):
        return False
    for i in range(1, len(core)):
        f, s = fold_name("".join(core[:i])), fold_name("".join(core[i:]))
        if (f, s) in person_names.pairs:
            return True
    return False


def drop_unit(text: str) -> bool:
    """True when the unit view leaves the unit out: its text holds an e-mail address, which can
    name a person (ror.has_email). The institution view keeps the unit in its counts, as the
    analysis run does, and shows its text as withheld."""
    return has_email(str(text or ""))


# --------------------------------------------------------------------------------------
# The unit network
# --------------------------------------------------------------------------------------

PAIR_KINDS = ("within", "between", "unknown")


@dataclass(frozen=True)
class PairTable:
    """Every pair of distinct units on each publication: its publication index, the two global
    unit indices (a < b) and the weight 1/(n_units - 1); n_units per publication."""

    pub: np.ndarray
    a: np.ndarray
    b: np.ndarray
    w: np.ndarray
    n_units: np.ndarray


def dominant(counts: np.ndarray) -> np.ndarray:
    """Per row of counts (one row per institution, one column per group or domain code), the
    column with the highest count, ties to the first column; the number of columns when the row
    has no count at all (argmax alone would give such a row the first column). The page's
    computeMix applies the same rule to groups and to domain codes."""
    counts = np.asarray(counts)
    if counts.ndim != 2:
        raise ValueError("counts must be a 2-D array")
    return np.where(counts.sum(axis=1) > 0, counts.argmax(axis=1), counts.shape[1])


def dominant_letters(dom: np.ndarray, alphabet: str) -> str:
    """One character per institution: alphabet[d], or "-" when d is past the alphabet (none)."""
    return "".join(alphabet[d] if d < len(alphabet) else "-" for d in np.asarray(dom))


def unit_pairs(ptr: np.ndarray, units: np.ndarray) -> PairTable:
    """The unit pairs of every publication p, whose units are units[ptr[p]:ptr[p + 1]] (distinct
    global indices, ascending), weighted 1/(n_units - 1) as A13 weighs them
    (network_v2_1.unit_pair_table), so each publication adds n_units / 2 in all."""
    ptr = np.asarray(ptr, np.int64)
    units = np.asarray(units, np.int64)
    n = np.diff(ptr)
    if (n < 0).any():
        raise ValueError("ptr is not ascending.")
    tot = n * (n - 1) // 2
    pub = np.repeat(np.arange(len(n)), tot)
    a = np.empty(int(tot.sum()), np.int64)
    b = np.empty(int(tot.sum()), np.int64)
    off = 0
    tri: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    for p in np.flatnonzero(n >= 2):
        k = int(n[p])
        if k not in tri:
            tri[k] = np.triu_indices(k, 1)
        i, j = tri[k]
        us = units[ptr[p] : ptr[p + 1]]
        a[off : off + len(i)] = us[i]
        b[off : off + len(i)] = us[j]
        off += len(i)
    if (a >= b).any():
        raise ValueError("A publication's units are not distinct and ascending.")
    w = 1.0 / (n[pub] - 1) if len(pub) else np.zeros(0)
    return PairTable(pub, a, b, w, n)


def unit_view(
    pt: PairTable,
    ptr: np.ndarray,
    units: np.ndarray,
    selected: np.ndarray,
    keep: np.ndarray,
    inst: np.ndarray,
) -> dict:
    """The unit network of the selected publications (a boolean per publication).

    Nodes: the kept units (keep, a boolean per unit) on them, with their publications. Ties: the
    pairs of kept units, weights summed over the publications they share, and the number of such
    publications. Pair occurrences by kind, over all pairs (as A13 counts them) and over the
    kept ones (what the page draws): within (both units at one identified institution), between
    (two identified institutions), unknown (a unit whose institution is not identified; inst
    -1). n_pubs counts the selected publications with a unit, n_eligible those with two or
    more (A13's eligible publications)."""
    ptr = np.asarray(ptr, np.int64)
    units = np.asarray(units, np.int64)
    sel = np.asarray(selected, bool)
    keep = np.asarray(keep, bool)
    inst = np.asarray(inst, np.int64)
    occ_pub = np.repeat(np.arange(len(sel)), np.diff(ptr))
    occ = units[sel[occ_pub]]
    occ = occ[keep[occ]]
    nodes, pubs = np.unique(occ, return_counts=True)
    m_all = sel[pt.pub]
    m_keep = m_all & keep[pt.a] & keep[pt.b]

    def kinds(m: np.ndarray) -> dict[str, int]:
        ia, ib = inst[pt.a[m]], inst[pt.b[m]]
        known = (ia >= 0) & (ib >= 0)
        within = int((known & (ia == ib)).sum())
        between = int((known & (ia != ib)).sum())
        return {"within": within, "between": between, "unknown": int(m.sum()) - within - between}

    loc = np.full(len(keep), -1, np.int64)
    loc[nodes] = np.arange(len(nodes))
    nn = max(len(nodes), 1)
    key = loc[pt.a[m_keep]] * nn + loc[pt.b[m_keep]]
    uk, inv = np.unique(key, return_inverse=True)
    weight = np.bincount(inv, weights=pt.w[m_keep], minlength=len(uk))
    n_shared = np.bincount(inv, minlength=len(uk))
    n_sel = np.diff(ptr)[sel]
    return {
        "nodes": nodes,
        "pubs": pubs,
        "src": uk // nn,
        "dst": uk % nn,
        "weight": weight,
        "n_shared": n_shared,
        "n_pubs": int((n_sel > 0).sum()),
        "n_eligible": int((n_sel >= 2).sum()),
        "pairs_all": kinds(m_all),
        "pairs_kept": kinds(m_keep),
    }


# --------------------------------------------------------------------------------------
# Standardized units (config/units_std_v2.yaml): the nodes of the unit views
# --------------------------------------------------------------------------------------


def std_unit_node_map(std_units: pd.DataFrame) -> pd.DataFrame:
    """unit_id -> node_id (the standardized unit, or NA for a unit that is not a node), one row
    per unit, in the form network_v2_1.publication_nodes reads, so the unit views are built by
    the same functions as the institution views with the node set swapped.

    Refused (fault, 30 Nov 2026: the v10 explorer drew the cleaned units, so one department
    written three ways was three nodes; the unit views must draw the standardized units, and
    only the nodes rules S1 and S6 keep): a duplicated unit; a node without a standardized
    unit or a non-node with one (a V23 unit or one without an institution is never a node); a
    standardized unit spanning two institutions."""
    need = ["unit_id", "std_unit_id", "is_node", "institution_id"]
    missing = [c for c in need if c not in std_units.columns]
    if missing:
        raise ValueError(f"The standardized unit table lacks {missing}.")
    t = std_units[need].copy()
    t["unit_id"] = t["unit_id"].astype(str)
    if t["unit_id"].duplicated().any():
        raise ValueError("The standardized unit table lists a unit more than once.")
    node = t["is_node"].astype(bool)
    sid = t["std_unit_id"].astype("string")
    has = sid.notna() & sid.str.strip().ne("")
    if (node & ~has).any():
        raise ValueError("A node unit has no standardized unit.")
    if (~node & has).any():
        raise ValueError("A unit that is not a node (V23, no institution) has a standardized unit.")
    span = t.loc[node].groupby("std_unit_id")["institution_id"].nunique()
    if span.gt(1).any():
        first = span[span.gt(1)].index[0]
        raise ValueError(f"A standardized unit spans two institutions: {first}.")
    return pd.DataFrame(
        {"unit_id": t["unit_id"].to_numpy(), "node_id": sid.where(node, pd.NA).to_numpy()}
    ).astype({"node_id": "string"})


def std_unit_label(display_name: str, site_name: str = "", site_split: bool = False) -> str:
    """The name a standardized unit is shown by: its display name (S7), and, when its key is
    split by named sites (S4), the site after a comma ("Department of Urology, Union
    Hospital"), so that two units of one name at two sites read apart."""
    name = str(display_name or "").strip()
    site = str(site_name or "").strip() if site_split else ""
    return f"{name}, {site}" if site and site.casefold() not in name.casefold() else name


def form_key(name: str) -> str:
    """Two written forms are one when they differ only in case, spacing or surrounding
    punctuation: unit_std.draw_key, by which the table counts a unit's n_names."""
    return draw_key(name)


def written_forms(names: Sequence[str], pubs: Sequence[int]) -> list[str]:
    """The distinct written forms of a standardized unit's members' names (form_key), each by
    its spelling with the most publications (ties: more members, then alphabetical order), most
    publications first; empty names are not forms."""
    by: dict[str, dict[str, list[int]]] = {}
    for n, p in zip(names, pubs, strict=True):
        n = str(n or "").strip()
        if not n:
            continue
        s = by.setdefault(form_key(n), {}).setdefault(n, [0, 0])
        s[0] += int(p)
        s[1] += 1
    out = []
    for spellings in by.values():
        best = sorted(spellings, key=lambda n: (-spellings[n][0], -spellings[n][1], n))[0]
        out.append((sum(v[0] for v in spellings.values()), best))
    return [n for _p, n in sorted(out, key=lambda x: (-x[0], x[1]))]


def digest(*columns: Sequence) -> str:
    """SHA-256 of the rows of the columns, each row its values as text joined by tabs, rows
    joined by newlines: the form check_network_explorer.mjs recomputes from the page, so every
    node's values are checked, not a sample."""
    cols = [list(c) for c in columns]
    if len({len(c) for c in cols}) > 1:
        raise ValueError("The columns differ in length.")
    rows = ["\t".join(str(_plain(v)) for v in row) for row in zip(*cols, strict=True)]
    return hashlib.sha256("\n".join(rows).encode("utf-8")).hexdigest()


def _plain(v):
    return v.item() if isinstance(v, np.generic) else v


def compare_unit_view(
    ids: np.ndarray, uv: dict, row: dict, edges: pd.DataFrame, nodes: pd.DataFrame
) -> list[str]:
    """What differs between a unit view (unit_view on the standardized units; ids: the
    standardized unit ID of each global index) and the same window's standardized-unit network
    built by network_v2_1 (network_row, edge_table, institution_table on the swapped node map).
    Empty when nodes, publications per node, ties, tie weights and publication counts, strength,
    components, the largest component, isolates and the publication counts all agree."""
    bad: list[str] = []
    ids = np.asarray(ids, dtype=object)
    vid = ids[uv["nodes"]].astype(str)
    order = np.argsort(vid, kind="stable")
    nt = nodes.assign(node_id=nodes["node_id"].astype(str)).set_index("node_id")
    if len(vid) != int(row["n_institutions"]) or set(vid) != set(nt.index):
        return [f"nodes {len(vid)} vs {int(row['n_institutions'])} in the network"]
    if not np.array_equal(
        np.asarray(uv["pubs"])[order], nt.loc[vid[order], "n_publications"].to_numpy()
    ):
        bad.append("publications per node")
    a, b = vid[uv["src"]], vid[uv["dst"]]
    swap = a > b
    lo, hi = np.where(swap, b, a), np.where(swap, a, b)
    mine = pd.DataFrame({"node_a": lo, "node_b": hi, "w": uv["weight"], "n": uv["n_shared"]})
    mine = mine.sort_values(["node_a", "node_b"]).reset_index(drop=True)
    ref = edges.assign(node_a=edges["node_a"].astype(str), node_b=edges["node_b"].astype(str))
    ref = ref.sort_values(["node_a", "node_b"]).reset_index(drop=True)
    if len(mine) != len(ref) or len(mine) != int(row["n_edges"]):
        bad.append(f"ties {len(mine)} vs {len(ref)} ({int(row['n_edges'])} in the row)")
    elif not (
        np.array_equal(mine["node_a"], ref["node_a"])
        and np.array_equal(mine["node_b"], ref["node_b"])
    ):
        bad.append("tie pairs")
    else:
        if not np.allclose(mine["w"], ref["weight"], rtol=1e-9, atol=1e-12):
            bad.append("tie weights")
        if not np.array_equal(mine["n"].to_numpy(), ref["n_publications"].to_numpy()):
            bad.append("tie publication counts")
    n = len(vid)
    stg = np.bincount(
        np.concatenate([uv["src"], uv["dst"]]),
        weights=np.concatenate([uv["weight"], uv["weight"]]),
        minlength=n,
    )
    if not np.allclose(stg[order], nt.loc[vid[order], "strength"].to_numpy(), atol=1e-9):
        bad.append("strength")
    comp = components_of(n, uv["src"], uv["dst"])
    csize = np.bincount(comp) if n else np.zeros(0, int)
    got = {
        "n_rows": uv["n_pubs"],
        "n_rows_k2plus": uv["n_eligible"],
        "n_components": len(csize),
        "lcc_size": int(csize.max()) if n else 0,
        "n_isolates": int((csize == 1).sum()),
    }
    for k, x in got.items():
        if int(row[k]) != int(x):
            bad.append(f"{k} {x} vs {row[k]}")
    if not np.isclose(float(uv["weight"].sum()), float(row["total_weight"]), rtol=1e-9):
        bad.append(f"total weight {uv['weight'].sum()} vs {row['total_weight']}")
    return bad


# --------------------------------------------------------------------------------------
# Layout: ForceAtlas2 with Barnes-Hut repulsion
# --------------------------------------------------------------------------------------

_MAXDEPTH = 40
_STACK = 4 * _MAXDEPTH + 16


@nb.njit(cache=True)
def _tree(x, y, m):  # pragma: no cover - compiled
    """A quadtree over the points: children (-1 empty, >= 0 a cell, <= -2 the point -(c+2)),
    each cell's half size, mass and mass-weighted coordinate sums."""
    n = x.shape[0]
    cap = 8 * n + 64
    child = np.full(cap * 4, -1, np.int64)
    cx = np.zeros(cap)
    cy = np.zeros(cap)
    hs = np.zeros(cap)
    cm = np.zeros(cap)
    cmx = np.zeros(cap)
    cmy = np.zeros(cap)
    xmin, xmax, ymin, ymax = x.min(), x.max(), y.min(), y.max()
    cx[0] = 0.5 * (xmin + xmax)
    cy[0] = 0.5 * (ymin + ymax)
    hs[0] = 0.5 * max(xmax - xmin, ymax - ymin) + 1e-6
    ncell = 1
    for p in range(n):
        cell = 0
        depth = 0
        while True:
            cm[cell] += m[p]
            cmx[cell] += m[p] * x[p]
            cmy[cell] += m[p] * y[p]
            q = (1 if x[p] >= cx[cell] else 0) + (2 if y[p] >= cy[cell] else 0)
            idx = cell * 4 + q
            c = child[idx]
            if c == -1:
                child[idx] = -(p + 2)
                break
            if c >= 0:
                cell = c
                depth += 1
                continue
            if depth >= _MAXDEPTH or ncell >= cap:
                break  # coincident points: p stays in this cell's aggregate
            other = -c - 2
            nc = ncell
            ncell += 1
            h = 0.5 * hs[cell]
            cx[nc] = cx[cell] + (h if (q & 1) else -h)
            cy[nc] = cy[cell] + (h if (q & 2) else -h)
            hs[nc] = h
            cm[nc] = m[other]
            cmx[nc] = m[other] * x[other]
            cmy[nc] = m[other] * y[other]
            q2 = (1 if x[other] >= cx[nc] else 0) + (2 if y[other] >= cy[nc] else 0)
            child[nc * 4 + q2] = -(other + 2)
            child[idx] = nc
            cell = nc
            depth += 1
    return child, hs, cm, cmx, cmy


@nb.njit(parallel=True, cache=True)
def _repulsion(x, y, m, child, hs, cm, cmx, cmy, theta2, kr, fx, fy):  # pragma: no cover
    n = x.shape[0]
    for i in nb.prange(n):
        stack = np.empty(_STACK, np.int64)
        stack[0] = 0
        sp = 1
        xi, yi, mi = x[i], y[i], m[i]
        fxi = 0.0
        fyi = 0.0
        while sp > 0:
            sp -= 1
            cell = stack[sp]
            for q in range(4):
                c = child[cell * 4 + q]
                if c == -1:
                    continue
                if c <= -2:
                    j = -c - 2
                    if j == i:
                        continue
                    dx = xi - x[j]
                    dy = yi - y[j]
                    d2 = dx * dx + dy * dy
                    if d2 < 1e-9:
                        continue
                    f = kr * mi * m[j] / d2
                    fxi += dx * f
                    fyi += dy * f
                else:
                    mass = cm[c]
                    dx = xi - cmx[c] / mass
                    dy = yi - cmy[c] / mass
                    d2 = dx * dx + dy * dy
                    w = 2.0 * hs[c]
                    if w * w < theta2 * d2:
                        f = kr * mi * mass / d2
                        fxi += dx * f
                        fyi += dy * f
                    elif sp < _STACK:
                        stack[sp] = c
                        sp += 1
        fx[i] = fxi
        fy[i] = fyi


@nb.njit(cache=True)
def _attraction_gravity(x, y, m, src, dst, w, linlog, kg, fx, fy):  # pragma: no cover
    for e in range(src.shape[0]):
        a = src[e]
        b = dst[e]
        dx = x[a] - x[b]
        dy = y[a] - y[b]
        if linlog:
            d = np.sqrt(dx * dx + dy * dy)
            if d <= 0:
                continue
            f = -w[e] * np.log(1.0 + d) / d
        else:
            f = -w[e]
        fx[a] += dx * f
        fy[a] += dy * f
        fx[b] -= dx * f
        fy[b] -= dy * f
    for i in range(x.shape[0]):
        r = np.sqrt(x[i] * x[i] + y[i] * y[i])
        if r > 0:
            fx[i] -= kg * m[i] * x[i] / r
            fy[i] -= kg * m[i] * y[i] / r


@nb.njit(cache=True)
def _step(x, y, m, fx, fy, ofx, ofy, slow):  # pragma: no cover
    for i in range(x.shape[0]):
        sx = ofx[i] - fx[i]
        sy = ofy[i] - fy[i]
        swinging = m[i] * np.sqrt(sx * sx + sy * sy)
        tx = ofx[i] + fx[i]
        ty = ofy[i] + fy[i]
        traction = 0.5 * np.sqrt(tx * tx + ty * ty)
        speed = 0.1 * np.log(1.0 + traction) / (1.0 + np.sqrt(swinging))
        x[i] += fx[i] * speed / slow
        y[i] += fy[i] * speed / slow
        ofx[i] = fx[i]
        ofy[i] = fy[i]


def forceatlas2(
    n: int,
    src: np.ndarray,
    dst: np.ndarray,
    weight: np.ndarray,
    init: np.ndarray | None = None,
    iterations: int = 600,
    seed: int = 20261128,
    scaling: float = 4.0,
    gravity: float = 1.0,
    theta: float = 1.2,
    weight_power: float = 0.5,
    linlog: bool = False,
    slow_down: float = 1.0,
    mass_by: str = "strength",
) -> np.ndarray:
    """(n, 2) positions of a ForceAtlas2 layout of the undirected weighted graph (src, dst,
    weight): mass = 1 + the node's summed tie weight (mass_by="strength"; with fractional weights
    its number of multi-institution publications, so a member of one large consortium paper is
    not made as repulsive as a hub) or 1 + its partners (mass_by="degree", ForceAtlas2's own),
    repulsion scaling x mass_i x mass_j / d (Barnes-Hut, theta),
    attraction weight**weight_power x d (or log(1 + d) with linlog), gravity x mass toward the
    origin, graphology's per-node speed; the last fifth of the iterations cools. init: starting
    positions (n, 2), else a seeded random disc. Memory is O(n + edges)."""
    src = np.asarray(src, np.int64)
    dst = np.asarray(dst, np.int64)
    raw = np.asarray(weight, np.float64)
    w = raw ** float(weight_power)
    ends = np.concatenate([src, dst])
    if mass_by == "strength":
        m = np.bincount(ends, weights=np.concatenate([raw, raw]), minlength=n) + 1.0
    elif mass_by == "degree":
        m = np.bincount(ends, minlength=n).astype(np.float64) + 1.0
    else:
        raise ValueError(f"mass_by is strength or degree, not {mass_by!r}.")
    rng = np.random.default_rng(seed)
    if init is None:
        r = np.sqrt(rng.random(n)) * 10.0 * np.sqrt(max(n, 1))
        a = rng.random(n) * 2 * np.pi
        pos = np.column_stack([r * np.cos(a), r * np.sin(a)])
    else:
        pos = np.array(init, dtype=np.float64, copy=True)
        if pos.shape != (n, 2):
            raise ValueError(f"init has shape {pos.shape}, not ({n}, 2).")
    # a tiny seeded jitter separates coincident starting points
    pos += rng.normal(0.0, 1e-3, size=pos.shape)
    x = np.ascontiguousarray(pos[:, 0])
    y = np.ascontiguousarray(pos[:, 1])
    if n < 2:
        return np.column_stack([x * 0, y * 0])
    fx = np.zeros(n)
    fy = np.zeros(n)
    ofx = np.zeros(n)
    ofy = np.zeros(n)
    theta2 = float(theta) ** 2
    cool_from = int(iterations * 0.8)
    for it in range(iterations):
        child, hs, cm, cmx, cmy = _tree(x, y, m)
        _repulsion(x, y, m, child, hs, cm, cmx, cmy, theta2, float(scaling), fx, fy)
        _attraction_gravity(x, y, m, src, dst, w, bool(linlog), float(gravity), fx, fy)
        slow = slow_down
        if it >= cool_from:
            slow = slow_down * (1.0 + 9.0 * (it - cool_from) / max(1, iterations - cool_from))
        _step(x, y, m, fx, fy, ofx, ofy, slow)
    return np.column_stack([x, y])


def align(pos: np.ndarray, ref: np.ndarray, mask: np.ndarray | None = None) -> np.ndarray:
    """pos rotated, uniformly scaled and translated onto ref (orthogonal Procrustes over the
    rows in mask; a reflection is used when it fits better)."""
    pos = np.asarray(pos, np.float64)
    ref = np.asarray(ref, np.float64)
    sel = np.ones(len(pos), bool) if mask is None else np.asarray(mask, bool)
    if sel.sum() < 3:
        return pos.copy()
    a = pos[sel]
    b = ref[sel]
    ma, mb = a.mean(axis=0), b.mean(axis=0)
    a0, b0 = a - ma, b - mb
    u, s, vt = np.linalg.svd(a0.T @ b0)
    rot = u @ vt
    scale = s.sum() / max((a0**2).sum(), 1e-12)
    return (pos - ma) @ rot * scale + mb


# --------------------------------------------------------------------------------------
# Structured layout: communities apart, small components packed around as separate cliques
# --------------------------------------------------------------------------------------
#
# A view is laid out in three steps (structured_layout):
#   1. every connected component with ties becomes one block, laid out on its own: a block of at
#      most LEAF_MAX nodes by ForceAtlas2; a larger one in two levels, its communities (the
#      view's Louvain communities at the top level, Louvain on the community's own ties below)
#      each laid out as a block inside its own disc, the discs placed by a LinLog ForceAtlas2
#      with hub dissuasion on the graph of communities and then pushed apart until none overlap;
#   2. every node is a disc (radius 0.5 by default, so neighbouring nodes sit about one unit
#      apart), and inside a block discs are pushed apart until none overlap;
#   3. the blocks and the isolates are packed, largest first and isolates last in their given
#      order: on concentric rings around the largest component (pack="rings", the institution
#      views), or in a grid read left to right and top to bottom (pack="grid", the unit views,
#      where most components are small cliques, one per publication, that rings would pack
#      too tightly to read).

LEAF_MAX = 160  # a block with more nodes is laid out in two levels
MAX_DEPTH = 3  # levels of communities inside communities
EXACT_MAX = 900  # a leaf with more nodes uses the Barnes-Hut ForceAtlas2
PAD = 0.35  # gap between two node discs
BLOCK_GAP = 1.6  # gap between two community discs inside a block
PACK_GAP = 1.2  # gap between two packed components
GRID_GAP = 1.8  # gap between two components in the grid packing
GRID_ASPECT = 1.5  # width over height that the grid packing aims at


@nb.njit(cache=True)
def _fa2_exact(x, y, m, src, dst, w, iterations, kr, kg, linlog, dissuade):  # pragma: no cover
    """ForceAtlas2 with exact (all-pairs) repulsion, for small graphs, in place."""
    n = x.shape[0]
    fx = np.zeros(n)
    fy = np.zeros(n)
    ofx = np.zeros(n)
    ofy = np.zeros(n)
    comp = 1.0
    if dissuade:
        comp = m.mean()
    cool_from = int(iterations * 0.75)
    for it in range(iterations):
        for i in range(n):
            fx[i] = 0.0
            fy[i] = 0.0
        for i in range(n):
            for j in range(i + 1, n):
                dx = x[i] - x[j]
                dy = y[i] - y[j]
                d2 = dx * dx + dy * dy
                if d2 < 1e-6:
                    dx = 1e-3 * (1 + (i % 7))
                    dy = 1e-3 * (1 + (j % 5))
                    d2 = dx * dx + dy * dy
                f = kr * m[i] * m[j] / d2
                fx[i] += dx * f
                fy[i] += dy * f
                fx[j] -= dx * f
                fy[j] -= dy * f
        for e in range(src.shape[0]):
            a = src[e]
            b = dst[e]
            dx = x[a] - x[b]
            dy = y[a] - y[b]
            if linlog:
                d = np.sqrt(dx * dx + dy * dy)
                if d <= 0:
                    continue
                f = -w[e] * np.log(1.0 + d) / d
            else:
                f = -w[e]
            fa = f
            fb = f
            if dissuade:
                fa = f * comp / m[a]
                fb = f * comp / m[b]
            fx[a] += dx * fa
            fy[a] += dy * fa
            fx[b] -= dx * fb
            fy[b] -= dy * fb
        for i in range(n):
            r = np.sqrt(x[i] * x[i] + y[i] * y[i])
            if r > 0:
                fx[i] -= kg * m[i] * x[i] / r
                fy[i] -= kg * m[i] * y[i] / r
        slow = 1.0
        if it >= cool_from:
            slow = 1.0 + 9.0 * (it - cool_from) / max(1, iterations - cool_from)
        for i in range(n):
            sx = ofx[i] - fx[i]
            sy = ofy[i] - fy[i]
            swinging = m[i] * np.sqrt(sx * sx + sy * sy)
            tx = ofx[i] + fx[i]
            ty = ofy[i] + fy[i]
            traction = 0.5 * np.sqrt(tx * tx + ty * ty)
            speed = 0.1 * np.log(1.0 + traction) / (1.0 + np.sqrt(swinging))
            x[i] += fx[i] * speed / slow
            y[i] += fy[i] * speed / slow
            ofx[i] = fx[i]
            ofy[i] = fy[i]


@nb.njit(cache=True)
def _separate(x, y, r, pad, iterations):  # pragma: no cover
    """Pushes overlapping discs apart (a larger disc moves less), in place; returns the number
    of passes that moved a disc."""
    n = x.shape[0]
    passes = 0
    for _it in range(iterations):
        moved = False
        for i in range(n):
            for j in range(i + 1, n):
                dx = x[j] - x[i]
                dy = y[j] - y[i]
                need = r[i] + r[j] + pad
                d2 = dx * dx + dy * dy
                if d2 >= need * need:
                    continue
                d = np.sqrt(d2)
                if d < 1e-9:
                    a = 2.399963 * (i + 3 * j)
                    dx = np.cos(a)
                    dy = np.sin(a)
                    d = 1.0
                push = need - np.sqrt(d2)
                ai = r[i] * r[i]
                aj = r[j] * r[j]
                wi = aj / (ai + aj)
                ux = dx / d
                uy = dy / d
                x[i] -= ux * push * wi
                y[i] -= uy * push * wi
                x[j] += ux * push * (1.0 - wi)
                y[j] += uy * push * (1.0 - wi)
                moved = True
        if not moved:
            break
        passes += 1
    return passes


@nb.njit(cache=True)
def _place(b, a, c, x, y, r):  # pragma: no cover
    """d3-hierarchy's place(b, a, c): circle c tangent to circles a and b."""
    dx = x[b] - x[a]
    dy = y[b] - y[a]
    d2 = dx * dx + dy * dy
    if d2 > 0:
        a2 = (r[a] + r[c]) ** 2
        b2 = (r[b] + r[c]) ** 2
        if a2 > b2:
            t = (d2 + b2 - a2) / (2 * d2)
            u = np.sqrt(max(0.0, b2 / d2 - t * t))
            x[c] = x[b] - t * dx - u * dy
            y[c] = y[b] - t * dy + u * dx
        else:
            t = (d2 + a2 - b2) / (2 * d2)
            u = np.sqrt(max(0.0, a2 / d2 - t * t))
            x[c] = x[a] + t * dx - u * dy
            y[c] = y[a] + t * dy + u * dx
    else:
        x[c] = x[a] + r[c]
        y[c] = y[a]


@nb.njit(cache=True)
def _intersects(a, b, x, y, r):  # pragma: no cover
    dr = r[a] + r[b] - 1e-6
    dx = x[b] - x[a]
    dy = y[b] - y[a]
    return dr > 0 and dr * dr > dx * dx + dy * dy


@nb.njit(cache=True)
def _score(a, nxt, x, y, r):  # pragma: no cover
    b = nxt[a]
    ab = r[a] + r[b]
    dx = (x[a] * r[b] + x[b] * r[a]) / ab
    dy = (y[a] * r[b] + y[b] * r[a]) / ab
    return dx * dx + dy * dy


@nb.njit(cache=True)
def _pack(r):  # pragma: no cover
    """Front-chain circle packing (d3-hierarchy packSiblings, Wang et al. 2006), in the given
    order: centers of non-overlapping circles of radii r packed around the first."""
    n = r.shape[0]
    x = np.zeros(n)
    y = np.zeros(n)
    if n < 2:
        return x, y
    x[0] = -r[1]
    x[1] = r[0]
    if n == 2:
        return x, y
    _place(1, 0, 2, x, y, r)
    nxt = np.full(n, -1, np.int64)
    prv = np.full(n, -1, np.int64)
    a, b, c = 0, 1, 2
    nxt[a] = b
    prv[c] = b
    nxt[b] = c
    prv[a] = c
    nxt[c] = a
    prv[b] = a
    i = 3
    while i < n:
        _place(a, b, i, x, y, r)
        c = i
        j = nxt[b]
        k = prv[a]
        sj = r[b]
        sk = r[a]
        retry = False
        while True:
            if sj <= sk:
                if _intersects(j, c, x, y, r):
                    b = j
                    nxt[a] = b
                    prv[b] = a
                    retry = True
                    break
                sj += r[j]
                j = nxt[j]
            else:
                if _intersects(k, c, x, y, r):
                    a = k
                    nxt[a] = b
                    prv[b] = a
                    retry = True
                    break
                sk += r[k]
                k = prv[k]
            if j == nxt[k]:
                break
        if retry:
            continue
        prv[c] = a
        nxt[c] = b
        nxt[a] = c
        prv[b] = c
        b = c
        aa = _score(a, nxt, x, y, r)
        cc = nxt[c]
        while cc != b:
            ca = _score(cc, nxt, x, y, r)
            if ca < aa:
                a = cc
                aa = ca
            cc = nxt[cc]
        b = nxt[a]
        i += 1
    return x, y


def pack_circles(radii: np.ndarray, gap: float = 0.0) -> np.ndarray:
    """(n, 2) centers of non-overlapping circles of the given radii (at least gap apart), packed
    in the given order around the first, which ends near the origin."""
    r = np.asarray(radii, np.float64) + 0.5 * gap
    if len(r) == 0:
        return np.zeros((0, 2))
    x, y = _pack(np.ascontiguousarray(r))
    return np.column_stack([x - x[0], y - y[0]])


def separate(pos: np.ndarray, radii: np.ndarray, pad: float, iterations: int = 400) -> np.ndarray:
    """pos with overlapping discs pushed apart (all pairs; for at most a few thousand discs)."""
    p = np.array(pos, np.float64, copy=True)
    x = np.ascontiguousarray(p[:, 0])
    y = np.ascontiguousarray(p[:, 1])
    _separate(x, y, np.ascontiguousarray(np.asarray(radii, np.float64)), float(pad), iterations)
    return np.column_stack([x, y])


def louvain(n: int, src: np.ndarray, dst: np.ndarray, weight: np.ndarray, seed: int) -> np.ndarray:
    """Louvain communities (networkx louvain_communities, weighted, resolution 1, the given
    seed) as labels 0..C-1 ranked by size (larger first, then by smallest member)."""
    import networkx as nx

    g = nx.Graph()
    g.add_nodes_from(range(n))
    g.add_weighted_edges_from(
        zip(
            np.asarray(src).tolist(),
            np.asarray(dst).tolist(),
            np.asarray(weight).tolist(),
            strict=True,
        )
    )
    comms = nx.community.louvain_communities(g, weight="weight", resolution=1.0, seed=int(seed))
    comms = sorted((sorted(c) for c in comms), key=lambda c: (-len(c), c[0]))
    lab = np.empty(n, np.int64)
    for k, c in enumerate(comms):
        lab[c] = k
    return lab


def components_of(n: int, src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """Connected-component labels ranked by size (0 the largest; ties by smallest member)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    m = coo_matrix((np.ones(len(src)), (np.asarray(src), np.asarray(dst))), shape=(n, n))
    _, lab = connected_components(m, directed=False)
    sizes = np.bincount(lab)
    first = np.full(len(sizes), n, np.int64)
    np.minimum.at(first, lab, np.arange(n))
    order = np.lexsort((first, -sizes))
    rank = np.empty(len(sizes), np.int64)
    rank[order] = np.arange(len(sizes))
    return rank[lab]


def _induced(nodes: np.ndarray, src: np.ndarray, dst: np.ndarray, w: np.ndarray, n: int):
    loc = np.full(n, -1, np.int64)
    loc[nodes] = np.arange(len(nodes))
    keep = (loc[src] >= 0) & (loc[dst] >= 0)
    return loc[src[keep]], loc[dst[keep]], w[keep]


def _leaf(k, src, dst, w, radii, seed, linlog=False, dissuade=False):
    """A block's own ForceAtlas2 layout, scaled so that a typical tie is as long as its two
    discs and the gap, with no two discs overlapping; centered on the origin."""
    if k == 1:
        return np.zeros((1, 2))
    if k == 2:
        h = 0.5 * (radii[0] + radii[1] + PAD)
        return np.array([[-h, 0.0], [h, 0.0]])
    deg = np.bincount(np.concatenate([src, dst]), minlength=k).astype(np.float64)
    m = 1.0 + deg
    rng = np.random.default_rng(seed)
    if k <= EXACT_MAX:
        rad = np.sqrt(rng.random(k)) * np.sqrt(k)
        ang = rng.random(k) * 2 * np.pi
        x = np.ascontiguousarray(rad * np.cos(ang))
        y = np.ascontiguousarray(rad * np.sin(ang))
        its = 500 if k <= 200 else 300
        _fa2_exact(
            x, y, m, np.asarray(src, np.int64), np.asarray(dst, np.int64),
            np.asarray(w, np.float64), its, 2.0, 1.0, bool(linlog), bool(dissuade),
        )  # fmt: skip
        pos = np.column_stack([x, y])
    else:
        pos = forceatlas2(
            k, src, dst, w, iterations=700, seed=seed, scaling=2.0, gravity=1.0,
            weight_power=1.0, linlog=linlog, mass_by="degree",
        )  # fmt: skip
    pos = pos - pos.mean(axis=0)
    rr = np.asarray(radii, np.float64)
    if len(src):
        d = np.sqrt(((pos[src] - pos[dst]) ** 2).sum(axis=1))
        want = rr[src] + rr[dst] + PAD
        ok = d > 0
        s = float(np.median(d[ok] / want[ok])) if ok.any() else 1.0
    else:
        s = 1.0
    if s > 0:
        pos = pos / s
    if k <= 3000:
        pos = separate(pos, rr, PAD, iterations=300 if k <= EXACT_MAX else 60)
    return pos - pos.mean(axis=0)


def _radius(pos: np.ndarray, radii: np.ndarray) -> tuple[np.ndarray, float]:
    """The block recentered on the middle of its extent, and the radius of the circle around
    that middle that holds every disc."""
    c = 0.5 * (pos.min(axis=0) + pos.max(axis=0))
    p = pos - c
    return p, float((np.sqrt((p**2).sum(axis=1)) + radii).max())


def layout_block(
    k: int,
    src: np.ndarray,
    dst: np.ndarray,
    w: np.ndarray,
    radii: np.ndarray,
    seed: int,
    partition: np.ndarray | None = None,
    depth: int = 0,
) -> tuple[np.ndarray, float]:
    """(k, 2) positions of one block of discs (a component, or a community inside one) and the
    radius that holds it. A block of more than LEAF_MAX discs is laid out in two levels on its
    communities: partition when given, else Louvain on its ties (seed)."""
    radii = np.asarray(radii, np.float64)
    if k <= LEAF_MAX or depth >= MAX_DEPTH:
        return _radius(_leaf(k, src, dst, w, radii, seed), radii)
    lab = partition if partition is not None else louvain(k, src, dst, w, seed)
    lab = np.asarray(lab, np.int64)
    groups = np.unique(lab)
    if len(groups) < 2:
        return _radius(_leaf(k, src, dst, w, radii, seed), radii)
    remap = np.full(lab.max() + 1, -1, np.int64)
    remap[groups] = np.arange(len(groups))
    lab = remap[lab]
    ng = len(groups)
    local = np.zeros((k, 2))
    gr = np.zeros(ng)
    for g in range(ng):
        nodes = np.flatnonzero(lab == g)
        s2, d2, w2 = _induced(nodes, src, dst, w, k)
        p, r = layout_block(
            len(nodes), s2, d2, w2, radii[nodes], seed + 31 * (g + 1), None, depth + 1
        )
        local[nodes] = p
        gr[g] = r
    # the graph of communities: summed tie weights between them
    a, b = lab[src], lab[dst]
    cross = a != b
    lo, hi = np.minimum(a[cross], b[cross]), np.maximum(a[cross], b[cross])
    key = lo * ng + hi
    uk, inv = np.unique(key, return_inverse=True)
    sw = np.bincount(inv, weights=w[cross], minlength=len(uk))
    ga, gb = uk // ng, uk % ng
    # LinLog ForceAtlas2 with hub dissuasion on the communities, then pushed apart
    m = 1.0 + gr
    rng = np.random.default_rng(seed + 7)
    rad = np.sqrt(rng.random(ng)) * np.sqrt(ng) * gr.mean()
    ang = rng.random(ng) * 2 * np.pi
    x = np.ascontiguousarray(rad * np.cos(ang))
    y = np.ascontiguousarray(rad * np.sin(ang))
    _fa2_exact(x, y, m, ga.astype(np.int64), gb.astype(np.int64), sw / sw.mean() if len(sw) else sw,
               600, 1.0, 1.0, True, True)  # fmt: skip
    cpos = np.column_stack([x, y])
    cpos -= cpos.mean(axis=0)
    if len(ga):
        d = np.sqrt(((cpos[ga] - cpos[gb]) ** 2).sum(axis=1))
        want = gr[ga] + gr[gb] + BLOCK_GAP
        ok = d > 0
        s = float(np.median(d[ok] / want[ok])) if ok.any() else 1.0
        if s > 0:
            cpos /= s
    cpos = separate(cpos, gr, BLOCK_GAP, iterations=800)
    pos = cpos[lab] + local
    return _radius(pos, radii)


def structured_layout(
    n: int,
    src: np.ndarray,
    dst: np.ndarray,
    weight: np.ndarray,
    partition: np.ndarray | None = None,
    order: np.ndarray | None = None,
    radii: np.ndarray | None = None,
    seed: int = 20261128,
    pack: str = "rings",
) -> np.ndarray:
    """(n, 2) positions of a view (see the section comment): components with ties laid out as
    blocks (the largest split on partition, its communities), then packed with the isolates.
    order: a rank per node; isolates (and components of equal size) are packed in that order.
    pack: "rings" (around the largest component) or "grid" (left to right, top to bottom)."""
    if pack not in ("rings", "grid"):
        raise ValueError(f"pack must be 'rings' or 'grid', not {pack!r}")
    src = np.asarray(src, np.int64)
    dst = np.asarray(dst, np.int64)
    w = np.asarray(weight, np.float64)
    rr = np.full(n, 0.5) if radii is None else np.asarray(radii, np.float64)
    ordr = np.arange(n) if order is None else np.asarray(order)
    comp = components_of(n, src, dst)
    sizes = np.bincount(comp)
    pos = np.zeros((n, 2))
    blocks = []  # (size, first order, nodes, local positions, radius)
    members = np.argsort(comp, kind="stable")
    bounds = np.concatenate([[0], np.cumsum(sizes)])
    for c in range(len(sizes)):
        nodes = members[bounds[c] : bounds[c + 1]]
        if len(nodes) == 1:
            blocks.append((1, int(ordr[nodes[0]]), nodes, np.zeros((1, 2)), float(rr[nodes[0]])))
            continue
        s2, d2, w2 = _induced(nodes, src, dst, w, n)
        part = None
        if partition is not None and len(nodes) > LEAF_MAX:
            part = np.asarray(partition)[nodes]
        p, r = layout_block(len(nodes), s2, d2, w2, rr[nodes], seed + 101 * c, part)
        blocks.append((len(nodes), int(ordr[nodes].min()), nodes, p, r))
    blocks.sort(key=lambda b: (b[0] == 1, -b[0], b[1]))
    radius = np.array([b[4] for b in blocks])
    if pack == "grid":
        centers = grid_centers(radius, GRID_GAP)
    elif blocks and blocks[0][0] > 1:  # the largest component in the middle, the rest on rings
        centers = np.vstack([np.zeros((1, 2)), ring_centers(radius[0], radius[1:], PACK_GAP)])
    else:
        centers = ring_centers(0.0, radius, PACK_GAP)
    for (_s, _o, nodes, p, _r), c in zip(blocks, centers, strict=True):
        pos[nodes] = p + c
    return pos


def grid_centers(radii: np.ndarray, gap: float, aspect: float = GRID_ASPECT) -> np.ndarray:
    """(n, 2) centers of discs (radii, in reading order, the largest first) packed in shelves,
    left to right and top to bottom, about aspect times as wide as tall. Each disc takes a square
    cell of side 2r + gap, so two discs are at least gap apart. A shelf is as tall as its tallest
    column; a column is as wide as its first cell and stacks the cells that follow while they fit
    the shelf's height, so small cliques fill the band beside a large first component instead of
    leaving it empty. The centers are returned around the middle of their extent, y upward."""
    radii = np.asarray(radii, np.float64)
    n = len(radii)
    out = np.zeros((n, 2))
    if n == 0:
        return out
    side = 2.0 * radii + gap
    width = max(float(side.max()), float(np.sqrt((side**2).sum() * aspect)))
    top, i, eps = 0.0, 0, 1e-9
    while i < n:  # one shelf
        h, x = float(side[i]), 0.0
        while i < n and (x == 0.0 or x + side[i] <= width + eps):  # one column
            cw = float(side[i])
            h = max(h, cw)
            y = 0.0
            while i < n and (y == 0.0 or (y + side[i] <= h + eps and side[i] <= cw + eps)):
                out[i] = (x + 0.5 * cw, top + y + 0.5 * side[i])
                y += side[i]
                i += 1
            x += cw
        top += h
    out[:, 1] = -out[:, 1]
    return out - 0.5 * (out.min(0) + out.max(0))


def ring_centers(r0: float, radii: np.ndarray, gap: float) -> np.ndarray:
    """(n, 2) centers of discs (radii, in order) on concentric rings around a central disc of
    radius r0: each ring as tight as its largest disc allows (the discs centered on it), its discs
    spread evenly around it, every disc at least gap from its neighbors and from the next ring."""
    radii = np.asarray(radii, np.float64)
    n = len(radii)
    out = np.zeros((n, 2))
    if n == 1 and r0 <= 0:
        return out
    inner = r0 + gap if r0 > 0 else 0.0
    i = 0
    ring = 0

    def width(r: float, big: float) -> float:
        return 2.0 * np.arcsin(min(1.0, (r + 0.5 * gap) / max(big, 1e-9)))

    while i < n:
        rmax = radii[i]
        big = inner + rmax
        total = width(radii[i], big)
        j = i + 1
        while j < n:
            if radii[j] > rmax:  # a larger disc widens the ring: every width changes
                rm = radii[j]
                bg = inner + rm
                t = sum(width(radii[k], bg) for k in range(i, j + 1))
            else:
                rm, bg, t = rmax, big, total + width(radii[j], big)
            if t > 2 * np.pi:
                break
            rmax, big, total = rm, bg, t
            j += 1
        widths = np.array([width(radii[k], big) for k in range(i, j)])
        scale = 2 * np.pi / total if total > 0 else 1.0
        mids = (np.cumsum(widths) - 0.5 * widths) * scale + np.pi / 2 + 0.5 * ring
        out[i:j] = big * np.column_stack([np.cos(mids), np.sin(mids)])
        inner = big + rmax + gap
        i = j
        ring += 1
    return out


def grouped_layout(
    n: int,
    src: np.ndarray,
    dst: np.ndarray,
    weight: np.ndarray,
    group: np.ndarray,
    order: np.ndarray | None = None,
    seed: int = 20261128,
    pack: str = "rings",
) -> np.ndarray:
    """(n, 2) positions with each group's nodes (group: a label per node, e.g. the unit's
    institution) drawn together: every group laid out as a block on its own ties, then the
    blocks laid out by structured_layout on the ties between groups, as discs of their radii
    (pack as in structured_layout)."""
    src = np.asarray(src, np.int64)
    dst = np.asarray(dst, np.int64)
    w = np.asarray(weight, np.float64)
    _, lab = np.unique(np.asarray(group), return_inverse=True)
    ng = int(lab.max()) + 1 if n else 0
    local = np.zeros((n, 2))
    gr = np.zeros(ng)
    gorder = np.full(ng, np.iinfo(np.int64).max, np.int64)
    ordr = np.arange(n) if order is None else np.asarray(order, np.int64)
    np.minimum.at(gorder, lab, ordr)
    members = np.argsort(lab, kind="stable")
    bounds = np.concatenate([[0], np.cumsum(np.bincount(lab, minlength=ng))])
    for g in range(ng):
        nodes = members[bounds[g] : bounds[g + 1]]
        s2, d2, w2 = _induced(nodes, src, dst, w, n)
        p, r = layout_block(len(nodes), s2, d2, w2, np.full(len(nodes), 0.5), seed + 13 * g)
        local[nodes] = p
        gr[g] = r
    a, b = lab[src], lab[dst]
    cross = a != b
    lo, hi = np.minimum(a[cross], b[cross]), np.maximum(a[cross], b[cross])
    uk, inv = np.unique(lo * ng + hi, return_inverse=True)
    sw = np.bincount(inv, weights=w[cross], minlength=len(uk))
    gpos = structured_layout(ng, uk // ng, uk % ng, sw, None, gorder, gr, seed, pack)
    return gpos[lab] + local


def quantize(pos: np.ndarray) -> np.ndarray:
    """Positions centered on the middle of their extent and scaled to integers within +-32000
    (the page's int16 coordinates)."""
    pos = np.asarray(pos, np.float64)
    if not len(pos):
        return np.zeros((0, 2), np.int64)
    center = 0.5 * (pos.min(axis=0) + pos.max(axis=0))
    half = float(np.abs(pos - center).max()) or 1.0
    return np.rint((pos - center) / half * 32000).astype(np.int64)


def unit_length(pos: np.ndarray) -> float:
    """The length of one layout unit (about the distance between two neighboring nodes) in the
    page's coordinates after quantize; the page's live ForceAtlas2 works in layout units."""
    pos = np.asarray(pos, np.float64)
    if not len(pos):
        return 1.0
    center = 0.5 * (pos.min(axis=0) + pos.max(axis=0))
    half = float(np.abs(pos - center).max()) or 1.0
    return 32000.0 / half


def rotate_onto(pos: np.ndarray, ref: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """pos turned (rotation, or rotation and reflection) about its own center so that the rows in
    mask best match ref's orientation; distances within pos are unchanged."""
    pos = np.asarray(pos, np.float64)
    sel = np.asarray(mask, bool)
    if sel.sum() < 3:
        return pos.copy()
    c = 0.5 * (pos.min(axis=0) + pos.max(axis=0))
    a = pos[sel] - pos[sel].mean(axis=0)
    b = np.asarray(ref, np.float64)[sel]
    b = b - b.mean(axis=0)
    u, _s, vt = np.linalg.svd(a.T @ b)
    return (pos - c) @ (u @ vt) + c


# --------------------------------------------------------------------------------------
# Encoding
# --------------------------------------------------------------------------------------


def b64(values: np.ndarray | Sequence[float], dtype: str) -> str:
    """Base64 of the values as a little-endian array of dtype (u1, u2, u4, i2, f4)."""
    arr = np.asarray(values)
    dt = np.dtype(dtype).newbyteorder("<")
    out = arr.astype(dt)
    if np.issubdtype(dt, np.integer):
        info = np.iinfo(dt)
        if len(arr) and (np.asarray(arr).min() < info.min or np.asarray(arr).max() > info.max):
            raise ValueError(f"Values outside {dtype}: {arr.min()}..{arr.max()}.")
    return base64.b64encode(out.tobytes()).decode("ascii")


def unb64(text: str, dtype: str) -> np.ndarray:
    return np.frombuffer(base64.b64decode(text), dtype=np.dtype(dtype).newbyteorder("<"))
