"""Standardized units (config/units_std_v2.yaml, rules S1-S7; Uday, 30 Nov 2026).

A unit is one organizational unit named in an affiliation (TERMINOLOGY_V10). The unit network
counts collaboration between standardized units: the units of one institution that name the
same department, division, center, institute or laboratory, written differently, are one node.

- S1 units are compared only within one institution (a ROR record or a local identifier);
- S2 the unit's name is the first comma-separated segment of its text that is neither the
  institution's own name nor an address part, continued over segments that finish a name
  holding commas, and moved to a later department, division or laboratory when the first is a
  school, faculty, college or hospital (unit_name); the unit's site is the hospital, clinic or
  campus segment next to it (Extracted.site);
- S3 names are compared by a key: the institution's own name removed from the start or end,
  accents, case and punctuation ignored, abbreviations expanded, British spellings made
  American, stop words dropped, word order ignored, a parenthesized acronym optional
  (unit_key, name_key);
- S4 units with the same key at one institution are one standardized unit, unless the key
  occurs at two or more named sites of the institution (then one per site, and one for the
  units naming no site); a name that is an acronym alone joins the one standardized unit that
  carries it in parentheses (standardize);
- S5 the standardized unit's domain is its members' most common domain (majority_domain);
- S6 V23 units ("unit not specified") are not nodes;
- S7 its display name is the most frequent original spelling (display_name).

Every map and word list is read from the frozen config (load_rules checks its lock). Version 1
(config/units_std_v1.yaml, its lock, commit e10141c) is kept as the record of the first build;
version 2 replaces it after the review of 30 Nov 2026 (the config's `supersedes`).
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import yaml

from ai_diabetology import geography_v2 as gv

ROOT = Path(__file__).resolve().parents[2]
VERSION = "units_std_v2"
CONFIG = ROOT / "config/units_std_v2.yaml"
LOCK = ROOT / "config/units_std_v2.lock.json"
CONFIG_V1 = ROOT / "config/units_std_v1.yaml"
LOCK_V1 = ROOT / "config/units_std_v1.lock.json"
UNIT_NOT_SPECIFIED = "V23"
UNRESOLVED = "UNRESOLVED"
PLACE_LEVELS = ("country", "subdivision", "city")
SITE_SEP = "|"


class FrozenError(RuntimeError):
    """The rules file is not the frozen one, or an input breaks a rule's assumption."""


# --------------------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Rules:
    abbreviations: Mapping[str, str]
    med_after_medicine: frozenset[str]
    med_before_medical: frozenset[str]
    british: tuple[tuple[str, str], ...]
    stop_words: frozenset[str]
    unit_words: frozenset[str]
    street_words: frozenset[str]
    street_endings: frozenset[str]
    street_ending_abbreviations: frozenset[str]
    street_suffixes: tuple[str, ...]
    street_starts: frozenset[str]
    place_words: frozenset[str]
    legal_forms: frozenset[str]
    note_prefixes: tuple[str, ...] = ()
    continuation_words: frozenset[str] = frozenset({"and", "&"})
    broad_words: frozenset[str] = frozenset()
    specific_words: frozenset[str] = frozenset()
    site_words: frozenset[str] = frozenset()
    site_suffixes: tuple[str, ...] = ()
    site_phrases: tuple[tuple[str, ...], ...] = ()
    site_connectors: frozenset[str] = frozenset()
    strip_connectors: frozenset[str] = frozenset()
    check: Mapping = field(default_factory=dict)

    @property
    def note_prefix(self) -> re.Pattern | None:
        if not self.note_prefixes:
            return None
        alts = "|".join(self.note_prefixes)
        return re.compile(rf"^(?:{alts})\s*[:\-]?\s*", re.IGNORECASE)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def rules_from_dict(cfg: dict) -> Rules:
    r = cfg["rules"]
    s2, s3 = r["S2"]["details"], r["S3"]
    med = s3["med"]
    site = s2.get("site") or {}
    spec = s2.get("most_specific") or {}
    cont = s2.get("name_continuation") or {}
    strip = (s3.get("details") or {}).get("institution_name_in_unit_name") or {}
    return Rules(
        abbreviations={str(k): str(v) for k, v in s3["abbreviations"].items()},
        med_after_medicine=frozenset(map(str, med["after_medicine"])),
        med_before_medical=frozenset(map(str, med["before_medical"])),
        british=tuple((str(k), str(v)) for k, v in s3["british_to_american"].items()),
        stop_words=frozenset(map(str, s3["stop_words"])),
        unit_words=frozenset(map(str, s2["unit_words"])),
        street_words=frozenset(map(str, s2["street_words"])),
        street_endings=frozenset(map(str, s2["street_endings"])),
        street_ending_abbreviations=frozenset(
            map(str, s2.get("street_ending_abbreviations") or ())
        ),
        street_suffixes=tuple(map(str, s2["street_suffixes"])),
        street_starts=frozenset(map(str, s2["street_starts"])),
        place_words=frozenset(map(str, s2["place_words"])),
        legal_forms=frozenset(map(str, s2["legal_forms"])),
        note_prefixes=tuple(map(str, s2.get("note_prefixes") or ())),
        continuation_words=frozenset(map(str, cont.get("words") or ("and", "&"))),
        broad_words=frozenset(map(str, spec.get("broad_words") or ())),
        specific_words=frozenset(map(str, spec.get("specific_words") or ())),
        site_words=frozenset(map(str, site.get("words") or ())),
        site_suffixes=tuple(map(str, site.get("suffixes") or ())),
        site_phrases=tuple(tuple(str(p).split()) for p in site.get("phrases") or ()),
        site_connectors=frozenset(map(str, site.get("connectors") or ())),
        strip_connectors=frozenset(map(str, strip.get("connectors") or ())),
        check=cfg.get("check", {}),
    )


def load_config(path: Path = CONFIG, lock: Path | None = LOCK) -> dict:
    """The rules file, refused unless its SHA-256 equals the lock's (lock None: no check, for
    tests that build their own rules)."""
    if lock is not None:
        if not lock.exists():
            raise FrozenError(f"{lock.name} is missing: the rules are not frozen.")
        want = json.loads(lock.read_text())["sha256"]
        got = sha256_file(path)
        if got != want:
            raise FrozenError(f"{path.name} has SHA-256 {got[:12]}, the lock {want[:12]}.")
    return yaml.safe_load(path.read_text())


def load_rules(path: Path = CONFIG, lock: Path | None = LOCK) -> Rules:
    return rules_from_dict(load_config(path, lock))


# --------------------------------------------------------------------------------------
# S3: normalization
# --------------------------------------------------------------------------------------

_ACRONYM_PAREN = re.compile(r"\s*\(\s*([^\s()]{2,15})\s*\)")
_ANY_PAREN = re.compile(r"\s*\([^()]*\)")
_NON_WORD = re.compile(r"[^0-9a-z]+")
_APOSTROPHE = re.compile(r"['’`´]")


def fold(text: str) -> str:
    """Accents removed, case folded (as the country parser folds)."""
    t = unicodedata.normalize("NFKD", str(text).casefold())
    return "".join(ch for ch in t if not unicodedata.combining(ch))


def is_acronym(word: str) -> bool:
    """One word of 2-15 characters with at least two capitals and no fewer capitals than
    lowercase letters ("CIBERDEM", "SPOCRI", "CX"; not "Rehabilitation")."""
    if not 2 <= len(word) <= 15 or " " in word:
        return False
    up = sum(c.isupper() for c in word)
    low = sum(c.islower() for c in word)
    return up >= 2 and up >= low


def split_acronyms(name: str) -> tuple[str, list[str]]:
    """The name without its parenthesized acronyms, and the acronyms (folded)."""
    found: list[str] = []

    def repl(m: re.Match) -> str:
        if is_acronym(m.group(1)):
            found.append(fold(m.group(1)))
            return " "
        return m.group(0)

    return re.sub(r"\s+", " ", _ACRONYM_PAREN.sub(repl, str(name))).strip(), found


def raw_words(text: str) -> list[str]:
    """S3 steps 2-3: folded, apostrophes deleted, other non-alphanumerics as spaces."""
    return _NON_WORD.sub(" ", _APOSTROPHE.sub("", fold(text))).split()


def expand(words: list[str], rules: Rules) -> list[str]:
    """S3 step 4: abbreviations, then "med" where unambiguous."""
    out = [rules.abbreviations.get(w, w) for w in words]
    for i, w in enumerate(words):
        if w != "med":
            continue
        nxt = words[i + 1] if i + 1 < len(words) else None
        prev = words[i - 1] if i > 0 else None
        if nxt is not None and nxt in rules.med_before_medical:
            out[i] = "medical"
        elif nxt is None or prev in rules.med_after_medicine:
            out[i] = "medicine"
    return out


def americanize(word: str, rules: Rules) -> str:
    for a, b in rules.british:
        word = word.replace(a, b)
    return word


def words(text: str, rules: Rules, stop: bool = True) -> list[str]:
    """S3 steps 2-6 on a text (acronyms not removed)."""
    w = [americanize(x, rules) for x in expand(raw_words(text), rules)]
    return [x for x in w if x not in rules.stop_words] if stop else w


def name_key(name: str, rules: Rules) -> str:
    """S3: the sorted set of the normalized words of the name without parenthesized acronyms.
    "&" is not a word after step 3, so the stop word "&" needs no step of its own."""
    base, _ = split_acronyms(name)
    return " ".join(sorted(set(words(base, rules))))


# --------------------------------------------------------------------------------------
# S3 step 0: the institution's own name inside a unit's name
# --------------------------------------------------------------------------------------

Seq = tuple[str, ...]


@dataclass(frozen=True)
class InstitutionNames:
    """An institution's names as S2 and S3 use them: the S3 keys of its own and its parent
    organizations' names (whole segments), and the same names as word sequences (S3 steps 2-6,
    in order) for finding them inside a unit's name. `acronyms`: the one-word names written as
    acronyms, which match only a word written in capitals."""

    keys: frozenset[str] = frozenset()
    seqs: tuple[Seq, ...] = ()
    acronyms: frozenset[str] = frozenset()


def name_variants(name: str) -> set[str]:
    """A name, and the name without any parenthesized part."""
    out = {str(name).strip()}
    out.add(re.sub(r"\s+", " ", re.sub(r"\([^()]*\)", " ", str(name))).strip())
    return {x for x in out if x}


def strip_legal_form(words_: list[str], rules: Rules) -> list[str]:
    return words_[:-1] if len(words_) > 1 and words_[-1] in rules.legal_forms else words_


def institution_keys(names: Iterable[str], rules: Rules) -> frozenset[str]:
    """The S3 keys of an institution's names, each also without parenthesized parts and without
    a final legal-form word."""
    keys = set()
    for n in names:
        if not isinstance(n, str) or not n.strip():
            continue
        for v in name_variants(n):
            keys.add(name_key(v, rules))
            base, _ = split_acronyms(v)
            w = words(base, rules)
            keys.add(" ".join(sorted(set(strip_legal_form(w, rules)))))
    keys.discard("")
    return frozenset(keys)


def institution_names(names: Iterable[str], rules: Rules) -> InstitutionNames:
    names = [n for n in names if isinstance(n, str) and n.strip()]
    seqs: set[Seq] = set()
    acr: set[str] = set()
    for n in names:
        for v in name_variants(n):
            base, _ = split_acronyms(v)
            w = words(base, rules)
            for s in (w, strip_legal_form(w, rules)):
                if len(s) >= 2:
                    seqs.add(tuple(s))
            if len(w) == 1 and is_acronym(v.strip()):
                acr.add(w[0])
    return InstitutionNames(
        institution_keys(names, rules),
        tuple(sorted(seqs, key=lambda s: (-len(s), s))),
        frozenset(acr),
    )


def _upper_words(text: str) -> set[str]:
    return {fold(t) for t in re.findall(r"[A-Za-z0-9]+", str(text)) if is_acronym(t)}


def _match_prefix(w: list[str], inst: InstitutionNames, upper: set[str]) -> int:
    for s in inst.seqs:
        if len(w) > len(s) and tuple(w[: len(s)]) == s:
            return len(s)
    if len(w) > 1 and w[0] in inst.acronyms and w[0] in upper:
        return 1
    return 0


def _match_suffix(w: list[str], inst: InstitutionNames, upper: set[str]) -> int:
    for s in inst.seqs:
        if len(w) > len(s) and tuple(w[-len(s) :]) == s:
            return len(s)
    if len(w) > 1 and w[-1] in inst.acronyms and w[-1] in upper:
        return 1
    return 0


def strip_institution(
    text: str, inst: InstitutionNames, rules: Rules, keep: frozenset[str], site: bool = False
) -> list[str]:
    """S3 step 0: the words (S3 steps 2-6, in order) of `text` with one of the institution's
    names removed from its start and one from its end, with the connecting words before the
    latter ("at", "affiliated to"), each only when what is left holds a word of `keep`: a unit
    word, for a unit's name ("Novo Nordisk A/S" stays whole); a site word and at least one more
    word, for a site ("Seoul National University Hospital" stays whole)."""
    w = words(text, rules)
    if not inst.seqs and not inst.acronyms:
        return w
    upper = _upper_words(text)

    def holds(x: list[str]) -> bool:
        has = any(t in keep for t in x)
        return has and (len(x) >= 2 or not site)

    n = _match_prefix(w, inst, upper)
    if n and holds(w[n:]):
        w = w[n:]
    n = _match_suffix(w, inst, upper)
    if n:
        rest = w[:-n]
        while rest and rest[-1] in rules.strip_connectors:
            rest = rest[:-1]
        if rest and holds(rest):
            w = rest
    return w


def unit_key(name: str, inst: InstitutionNames | None, rules: Rules) -> str:
    """S3 with step 0: the key of the unit's name once the institution's own name is removed
    from its start or end ("MGH Laboratory of Computer Science" = "Laboratory of Computer
    Science" at Massachusetts General Hospital)."""
    if inst is None:
        return name_key(name, rules)
    base, _ = split_acronyms(name)
    return " ".join(sorted(set(strip_institution(base, inst, rules, rules.unit_words))))


# --------------------------------------------------------------------------------------
# S2: segments
# --------------------------------------------------------------------------------------

_LETTER_MARKER = re.compile(r"^(?:[a-z][\]\)]?\s+(?=[A-Za-z0-9]))+")
_BRACKET_MARKER = re.compile(r"^(?:\d{1,2}[\]\)]\s*)+")
_LEADING_NUMBER = re.compile(r"^\d+\s+(?=\S)")
_HOUSE_NUMBER = re.compile(r"^\d{1,5}\s+(\S+)")
_TRIM = re.compile(r"^[\s.,;:*\-–—'\"]+|[\s.,;:*\-–—'\"]+$")
_POSTCODE_TOKEN = re.compile(r"^(?=.*\d)[0-9A-Za-z\-]+$")
_COMMA_PAREN = re.compile(r"\s*\([^()]*,[^()]*\)")


def strip_invisible(text: str) -> str:
    """Invisible formatting characters (Unicode category Cf: right-to-left marks, zero-width
    spaces) removed."""
    return "".join(ch for ch in str(text) if unicodedata.category(ch) != "Cf")


def split_top(text: str) -> list[str]:
    """Comma-separated parts, splitting only at commas outside matched parentheses
    ("Department of Medicine (Wiebe, Liu), University of Alberta" gives two parts)."""
    s = str(text)
    stack, protected = [], [False] * len(s)
    for i, ch in enumerate(s):
        if ch == "(":
            stack.append(i)
        elif ch == ")" and stack:
            o = stack.pop()
            for k in range(o, i + 1):
                protected[k] = True
    out, start = [], 0
    for i, ch in enumerate(s):
        if ch == "," and not protected[i]:
            out.append(s[start:i])
            start = i + 1
    out.append(s[start:])
    return out


def drop_unclosed(seg: str) -> str:
    """A parenthesis left open, and everything after it, removed."""
    depth_open = []
    for i, ch in enumerate(seg):
        if ch == "(":
            depth_open.append(i)
        elif ch == ")" and depth_open:
            depth_open.pop()
    return seg[: depth_open[0]] if depth_open else seg


def clean_segment(seg: str, rules: Rules | None = None) -> str:
    """S2 text cleaning of one segment: invisible formatting characters; a note prefix
    ("Currently at", "Present address:"); list markers (a letter, alone or before a number of
    one or two digits: "a 1 Division" -> "Division"; a number before "]" or ")": "1] Vascular" ->
    "Vascular"); a parenthesized part holding a comma (author initials, lists); a parenthesis
    left open and what follows it; surrounding punctuation. A bare leading number is kept here
    (it may be a house number: "2 Verdun St"); `name_text` removes it before a unit word."""
    s = _TRIM.sub("", strip_invisible(seg).strip())
    pref = rules.note_prefix if rules is not None else None
    for _ in range(2):
        if pref is not None:
            s = pref.sub("", s)
        s = _LETTER_MARKER.sub("", s)
        s = _BRACKET_MARKER.sub("", s)
        s = _TRIM.sub("", s)
    prev = None
    while prev != s:
        prev, s = s, _COMMA_PAREN.sub("", s)
    s = drop_unclosed(s)
    return re.sub(r"\s+", " ", _TRIM.sub("", s)).strip()


def segments(text: str, rules: Rules | None = None) -> list[str]:
    return [c for c in (clean_segment(s, rules) for s in split_top(text)) if c]


def unit_words_of(seg: str, rules: Rules) -> set[str]:
    return set(expand(raw_words(seg), rules)) & rules.unit_words


def name_text(seg: str, rules: Rules) -> str:
    """A segment that is not an address, as a unit's name: a leading "and" or "&" removed ("and
    Hubei Key Laboratory of ..."), and a leading number standing alone ("14434 Department of
    ..." -> "Department of ..."; "1 Division of ..." -> "Division of ..."; "1 Lilly Corporate
    Center" -> "Lilly Corporate Center")."""
    seg = re.sub(r"^(?:and|&)\s+(?=\S)", "", seg, flags=re.IGNORECASE)
    return _LEADING_NUMBER.sub("", seg)


def is_institution_name(seg: str, keys: frozenset[str], rules: Rules) -> bool:
    """The segment's key is one of the institution's name keys (with or without a final
    legal-form word), or the segment is legal-form words only ("LLC", "Ltd")."""
    w0 = raw_words(seg)
    if w0 and all(x in rules.legal_forms for x in w0):
        return True
    if not keys:
        return False
    seg = name_text(seg, rules)
    if name_key(seg, rules) in keys:
        return True
    base, _ = split_acronyms(seg)
    w = words(base, rules)
    return " ".join(sorted(set(strip_legal_form(w, rules)))) in keys


def place_key(text: str) -> str:
    return gv._key(text)


@dataclass(frozen=True)
class Places:
    """The places a unit's text may name: the institution's own (keys) and, for segments
    without unit words, every city and region of the archived ROR dump (gazetteer keys)."""

    own: frozenset[str] = frozenset()
    gazetteer: frozenset[str] = frozenset()


def _parser_place(text: str) -> bool:
    k = place_key(text)
    e = gv.NAMES.get(k) if k else None
    if e is not None and e.level in PLACE_LEVELS and e.kind != "blocker":
        return True
    e = gv.CODES.get(gv._code_key(text.strip()))
    return e is not None and e.level in PLACE_LEVELS


def is_known_place(text: str, places: Places, rules: Rules, gazetteer: bool) -> bool:
    """A country, region or city: the country parser's, the institution's own or (gazetteer
    True) one of the dump's; a place word around it is ignored ("Henan Province")."""
    k = place_key(text)
    if not k:
        return False
    forms = {k}
    toks = k.split()
    stripped = [t for t in toks if t not in rules.place_words]
    if stripped and len(stripped) < len(toks):
        forms.add(" ".join(stripped))
    for f in forms:
        if f in places.own or (gazetteer and f in places.gazetteer):
            return True
    return _parser_place(text) or (len(forms) > 1 and _parser_place(" ".join(stripped)))


def _is_code_token(tok: str) -> bool:
    t = tok.strip(".")
    e = gv.CODES.get(gv._code_key(t))
    return bool(t) and t.upper() == t and e is not None and e.level in PLACE_LEVELS


def is_address(seg: str, places: Places, rules: Rules) -> bool:
    """S2 address parts, (a)-(f) as config/units_std_v2.yaml S2 details.address states them."""
    w = expand(raw_words(seg), rules)
    unit_like = bool(set(w) & rules.unit_words)
    has_digit = any(ch.isdigit() for ch in seg)
    # (a) a place
    if is_known_place(seg, places, rules, gazetteer=not unit_like):
        return True
    # (b) a place, or nothing, with postal, state or country codes around it
    toks = seg.split()
    postal = [t for t in toks if _POSTCODE_TOKEN.match(t.strip(".,;()#"))]
    coded = [t for t in toks if t not in postal and _is_code_token(t)]
    rest = [t for t in toks if t not in postal and t not in coded]
    if (postal or coded) and (
        not rest or is_known_place(" ".join(rest), places, rules, gazetteer=not unit_like)
    ):
        return True
    # (d) a numbered street, unit words or not
    if has_digit and w and w[-1] in rules.street_endings:
        return True
    if unit_like:
        return False
    # (f) a house number and a street name ("2 Verdun St", "10 Beilun Industrial Park")
    m = _HOUSE_NUMBER.match(seg.strip())
    if m:
        first = expand(raw_words(m.group(1)), rules)
        if first and not first[0].isdigit():
            return True
    # (c) a postal code
    if any(re.fullmatch(r"\d{3,}", x) for x in w):
        return True
    if gv._DUTCH_POSTCODE.search(seg) or any(p.search(seg) for _, p in gv.POSTAL):
        return True
    # (e) a street
    if has_digit and (
        set(w) & rules.street_words
        or any(x.endswith(rules.street_suffixes) and not x.isdigit() for x in w)
    ):
        return True
    if w and (
        w[0] in rules.street_starts
        or w[-1] in rules.street_endings
        or w[-1] in rules.street_ending_abbreviations
    ):
        return True
    return False


# --------------------------------------------------------------------------------------
# S2: the unit's name and site
# --------------------------------------------------------------------------------------


def _has_word(seg: str, vocab: frozenset[str], rules: Rules) -> bool:
    return bool(set(words(seg, rules, stop=False)) & vocab)


def is_continuation(seg: str, rules: Rules) -> bool:
    """A segment that ends a name holding commas: it holds "and" or "&" as a word ("Epidemiology
    and Informatics")."""
    toks = re.findall(r"&|[^\s&]+", fold(seg))
    return any(t in rules.continuation_words for t in toks)


def has_site_word(seg: str, rules: Rules) -> bool:
    """A hospital, clinic, campus or health-system word (S2 details.site), and a word besides
    the site words that names it ("Campus" or "Hospital" alone names no site)."""
    w = words(seg, rules)
    if not [x for x in w if x not in rules.site_words]:
        return False
    if set(w) & rules.site_words:
        return True
    if any(x.endswith(rules.site_suffixes) for x in w if rules.site_suffixes):
        return True
    for p in rules.site_phrases:
        for i in range(len(w) - len(p) + 1):
            if tuple(w[i : i + len(p)]) == p:
                return True
    return False


@dataclass(frozen=True)
class Extracted:
    name: str  # the unit's name as written ("" when the text names no unit)
    position: int  # its (first) segment's index (-1 when none)
    span: int = 1  # segments the name covers (more than one: S2 name continuation)
    site: str = ""  # the unit's site as written ("" when it names none)
    moved: bool = False  # S2 most specific: moved from a school, faculty, college or hospital
    context: str = ""  # the other segments, address parts left out (for the hand check)


def unit_name(
    text: str,
    inst_keys: frozenset[str] | InstitutionNames,
    places: Places,
    rules: Rules,
) -> Extracted:
    """S2: the first segment that is neither the institution's name (or a parent
    organization's: `inst_keys` holds both) nor an address part. A name holding commas is
    tried against three, then two, consecutive segments joined again. Then (details):
    name_continuation, most_specific and site."""
    inst = inst_keys if isinstance(inst_keys, InstitutionNames) else InstitutionNames(inst_keys)
    keys = inst.keys
    segs = segments(text, rules)
    kind: list[str] = []  # "inst", "addr" or "" for each segment
    i = 0
    while i < len(segs):
        span = next(
            (
                j
                for j in (3, 2)
                if i + j <= len(segs)
                and is_institution_name(", ".join(segs[i : i + j]), keys, rules)
            ),
            0,
        )
        if span:
            kind += ["inst"] * span
            i += span
            continue
        if is_institution_name(segs[i], keys, rules):
            kind.append("inst")
        elif is_address(segs[i], places, rules):
            kind.append("addr")
        else:
            kind.append("")
        i += 1
    first = next((k for k, x in enumerate(kind) if x == ""), -1)
    if first < 0:
        return Extracted("", -1, 0, "", False, _context(segs, kind, -1, 0))

    def run_end(k: int) -> int:
        while k < len(segs) and kind[k] == "":
            k += 1
        return k

    def continued(k: int) -> int:
        """How many segments the name starting at k covers (name_continuation)."""
        end = run_end(k)
        for j in range(k + 1, end):
            if unit_words_of(segs[j], rules):
                return 1
            if is_continuation(segs[j], rules):
                return j - k + 1
        return 1

    pos, span = first, continued(first)
    moved = False
    head = name_text(segs[pos], rules)
    if _has_word(head, rules.broad_words, rules) and not _has_word(
        head, rules.specific_words, rules
    ):
        for k in range(pos + span, run_end(pos)):
            if _has_word(segs[k], rules.specific_words, rules):
                pos, span, moved = k, continued(k), True
                break
    name = ", ".join([name_text(segs[pos], rules), *segs[pos + 1 : pos + span]])
    # site: the first site segment after the name in its run, else the nearest before it
    run_start = pos
    while run_start > 0 and kind[run_start - 1] == "":
        run_start -= 1
    after = range(pos + span, run_end(pos))
    before = range(pos - 1, run_start - 1, -1)
    site = ""
    for k in [*after, *before]:
        s = segs[k]
        if has_site_word(s, rules) and not _has_word(s, rules.specific_words, rules):
            site = s
            break
    return Extracted(name, pos, span, site, moved, _context(segs, kind, pos, span))


def _context(segs: list[str], kind: list[str], pos: int, span: int) -> str:
    return ", ".join(
        s
        for k, (s, x) in enumerate(zip(segs, kind, strict=True))
        if x != "addr" and not (pos >= 0 and pos <= k < pos + span)
    )


def site_key(
    site: str, inst: InstitutionNames | None, rules: Rules, places: Places | None = None
) -> str:
    """S2 details.site: the key of a site. Its parenthesized parts are removed; (1) when a
    connecting word has one of the institution's names before it and a site word after it, the
    part after it is the site ("Shanghai Jiao Tong University School of Medicine Affiliated
    Ninth People's Hospital" is "Ninth People's Hospital"); (2) otherwise, when a connecting
    word after the first site word has one of the institution's names after it, the part before
    it is ("Shanghai General Hospital Affiliated to Shanghai Jiao Tong University School of
    Medicine" is "Shanghai General Hospital"); (3) the institution's name at its start or end
    is removed as S3 step 0 removes it ("Seoul National University Boramae Medical Center" is
    "Boramae Medical Center"); (4) a first word that is one of the institution's own places is
    removed when two or more words are left ("Shanghai Sixth People's Hospital" is "Sixth
    People's Hospital"; "Beijing Hospital" stays whole)."""
    if not site:
        return ""
    text = re.sub(r"\s+", " ", _ANY_PAREN.sub(" ", site)).strip()
    inst = inst or InstitutionNames()
    keep = rules.site_words | {p[-1] for p in rules.site_phrases}

    def is_site(x: str) -> bool:
        return x in keep or bool(rules.site_suffixes and x.endswith(rules.site_suffixes))

    w = words(text, rules)
    cut = False
    for q, x in enumerate(w):
        if x in rules.site_connectors and _contains_seq(w[:q], inst):
            if any(is_site(y) for y in w[q + 1 :]):
                w, cut = w[q + 1 :], True
                break
    if not cut:
        first = next((i for i, x in enumerate(w) if is_site(x)), None)
        if first is not None:
            for q in range(first + 1, len(w)):
                if w[q] in rules.site_connectors and _contains_seq(w[q + 1 :], inst):
                    w = w[:q]
                    break
    w = strip_institution(" ".join(w), inst, rules, keep, site=True)
    if places is not None and len(w) >= 3 and place_key(w[0]) in places.own:
        w = w[1:]
    return " ".join(sorted(set(w)))


def _contains_seq(w: list[str], inst: InstitutionNames) -> bool:
    for s in inst.seqs:
        n = len(s)
        for i in range(len(w) - n + 1):
            if tuple(w[i : i + n]) == s:
                return True
    return any(x in inst.acronyms for x in w)


# --------------------------------------------------------------------------------------
# S4-S7: standardized units
# --------------------------------------------------------------------------------------


def exclusion(id_kind: str, code: str) -> str:
    """Why a unit is not a node of the unit network: "no_institution" (S1: no ROR record and no
    local identifier), "unit_not_specified" (S6: code V23), or "" for a node."""
    if id_kind not in ("ror", "local"):
        return "no_institution"
    if code == UNIT_NOT_SPECIFIED:
        return "unit_not_specified"
    return ""


def std_unit_id(institution_id: str, key: str) -> str:
    return "su" + hashlib.sha256(f"{institution_id}|{key}".encode()).hexdigest()[:12]


def name_acronym(name: str) -> str | None:
    """The folded acronym when the name is one word that could be an acronym alone."""
    s = str(name).strip()
    return fold(s) if is_acronym(s) else None


def standardize(units: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    """S4 (with S3's acronym rule and S2's site). `units`: unit_id, institution_id, unit_name
    (nodes only: S1 and S6 applied by the caller), and optionally unit_key (S3 with step 0;
    name_key of the name when absent) and site_key (S2 site; none when absent). Returns
    unit_id, unit_key, site_key (the site in the key, "" when the key holds none), std_key,
    std_unit_id, via_acronym, site_split."""
    need = {"unit_id", "institution_id", "unit_name"}
    if need - set(units.columns):
        raise FrozenError(f"standardize needs {sorted(need)}.")
    if units["institution_id"].isna().any():
        raise FrozenError("S1: a unit without an institution cannot be standardized.")
    t = units[["unit_id", "institution_id", "unit_name"]].copy()
    t["ukey"] = (
        units["unit_key"].to_numpy()
        if "unit_key" in units
        else [name_key(n, rules) for n in t["unit_name"]]
    )
    t["skey"] = units["site_key"].fillna("").to_numpy() if "site_key" in units else ""
    t["paren_acronyms"] = [split_acronyms(n)[1] for n in t["unit_name"]]
    # acronym -> the keys that carry it in parentheses, per institution
    carriers: dict[tuple[str, str], set[str]] = defaultdict(set)
    for inst, key, acrs in zip(t["institution_id"], t["ukey"], t["paren_acronyms"], strict=True):
        for a in acrs:
            carriers[(inst, a)].add(key)
    via = []
    keys = []
    for inst, name, key in zip(t["institution_id"], t["unit_name"], t["ukey"], strict=True):
        a = name_acronym(name)
        target = carriers.get((inst, a)) if a else None
        if target and len(target) == 1:
            k = next(iter(target))
            keys.append(k)
            via.append(k != key)
        else:
            keys.append(key)
            via.append(False)
    t["unit_key"] = keys
    t["via_acronym"] = via
    # S4 with sites: a key named at two or more sites of the institution is one standardized
    # unit per site, and one for its units that name no site
    sites: dict[tuple[str, str], set[str]] = defaultdict(set)
    for inst, key, s in zip(t["institution_id"], t["unit_key"], t["skey"], strict=True):
        if key and s:
            sites[(inst, key)].add(s)
    split = [
        bool(k) and len(sites.get((i, k), ())) >= 2
        for i, k in zip(t["institution_id"], t["unit_key"], strict=True)
    ]
    t["site_split"] = split
    t["site_key"] = [s if sp else "" for s, sp in zip(t["skey"], split, strict=True)]
    t["std_key"] = [
        f"{s}{SITE_SEP}{k}" if sp else k
        for s, k, sp in zip(t["site_key"], t["unit_key"], split, strict=True)
    ]
    t["std_unit_id"] = [
        std_unit_id(i, k) for i, k in zip(t["institution_id"], t["std_key"], strict=True)
    ]
    return t[
        ["unit_id", "unit_key", "site_key", "std_key", "std_unit_id", "via_acronym", "site_split"]
    ]


def code_sort_key(code: str) -> tuple[int, str]:
    return (1 if code == UNRESOLVED else 0, code)


def majority_domain(codes: Iterable[str], pubs_by_code: Mapping[str, int]) -> str:
    """S5: the most common code among the members (UNRESOLVED members not counted unless all
    are); ties: more publications, then code order."""
    c = Counter(codes)
    counted = {k: v for k, v in c.items() if k != UNRESOLVED} or dict(c)
    if not counted:
        raise FrozenError("A standardized unit has no member codes.")
    return sorted(
        counted, key=lambda k: (-counted[k], -int(pubs_by_code.get(k, 0)), code_sort_key(k))
    )[0]


def display_name(names: Iterable[str], weights: Iterable[int]) -> str:
    """S7: the spelling with the most publications over member units; ties: more members, then
    alphabetical order."""
    pubs: Counter = Counter()
    members: Counter = Counter()
    for n, w in zip(names, weights, strict=True):
        pubs[n] += int(w)
        members[n] += 1
    if not members:
        return ""
    return sorted(members, key=lambda n: (-pubs[n], -members[n], n))[0]


def draw_key(name: str) -> str:
    """Original names that differ only in case, spacing or surrounding punctuation are one name
    for the check's draw."""
    return re.sub(r"\s+", " ", _TRIM.sub("", strip_invisible(name))).casefold()


def jaccard(a: str, b: str) -> float:
    sa, sb = set(a.split()), set(b.split())
    if not sa and not sb:
        return 1.0
    return len(sa & sb) / len(sa | sb)
