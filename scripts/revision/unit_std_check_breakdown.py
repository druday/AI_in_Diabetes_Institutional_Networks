"""Standardized units: a descriptive breakdown of the scored hand check (rules v2).

The hand check (scripts/revision/unit_std_check.py) is scored once, from rater A's answers, and
score.json is the official result. This script reads the scored check and describes it; it never
rescores, re-imports or replaces anything:

    0. re-derives the official counts from the imported answers and key.json with the scoring
       code itself (unit_std_check.score) and stops unless they equal score.json, and unless the
       files are the ones the draw and the score recorded (SHA-256);
    1. close pairs the rules kept apart (75): each pair classed by what separates it, from the
       data alone (the two standardized units' keys and display names), never from the verdict:
         (a) site     identical unit keys, kept apart only by the site rule (S4 details.site);
         (b) spelling the keys are equal after plural normalization, or equal once the
                      function words S3 keeps (FUNCTION_WORDS: on, to, with, into, de, y, ...)
                      are also dropped (the only test that drops them); or, on the plural-
                      normalized word sets with function words kept, the two sides differ in
                      one word each and the two words are a spelling variant (edit distance
                      <= 2 for words of five or more letters, or one stem of six or more letters
                      with endings of at most three letters), or join at a hyphen, or one
                      side's single extra word is the acronym of a run of exactly as many
                      consecutive words of the other side's display name (S3 words, stop words
                      dropped) that holds all of the other side's extra words, of which there
                      must be at least one;
         (c) contains on the same plural-normalized sets (function words kept), one key holds
                      all the words of the other;
         (d) other    any other wording;
       class (a) means identical keys, not every pair at two sites: a pair whose keys also
       differ by a word sits in (b)-(d) even when its two sides name different sites;
       with Same, Different and Can't tell counts per class and Wilson 95% intervals;
    2. a labeled sensitivity reading under the page's stated rule ("Different: ... different
       named sites or branches"): pairs judged Same whose two sides name two different sites
       (both site keys of the standardized units, or site segments of both contexts, and no
       site of one side matches a site of the other) counted as Different;
    3. the merged pairs judged Different or Can't tell, with what the data show about how the
       rules joined them (flags computed from the names and the build) and a reading;
    4. an approximate population estimate: close pairs times the missed-merge rate (Wilson
       interval carried), the standardized units in close pairs, and the close pairs by class;
    5. faults of rule S2 seen in the 175 items (detectors plus a reading of the items) and the
       author-name cases recorded by the explorer review (docs/revision/TASKS.md, 30 Nov 2026
       11:40), for a possible rules v3. Rules v2 stay frozen.

Revision 2 (30 Nov 2026, after an independent check of the first breakdown): the class tests
are stated as the code applies them (classes unchanged); the share of standardized units in close
pairs is taken over the frame of the close pairs (the 100 standardized units drawn as merged
pairs left out, as in the draw); a caveat on class (b) in the population; one more S2 fault found
by reading (two units joined by "and" taken as one name); a note that class (a) is identical keys.
The first breakdown (check/breakdown.json and breakdown.md) is kept unchanged as its record; every
number of revision 2 is checked equal to it except the share and its denominator.

Writes outputs_v2/unit_std/v2/check/breakdown_r2/breakdown.json and breakdown.md (once; refuses
to overwrite) and then makes score.json, import_A.json, the two new files and
data/labels_v2/units_std/v2/check_answers_A.csv read-only.

Usage:
    python scripts/revision/unit_std_check_breakdown.py [--out DIR]
(--out DIR: write the breakdown to DIR instead and change no file modes; for a dry run.)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import stat
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import unit_std as us  # noqa: E402

CHECK = ROOT / "outputs_v2/unit_std/v2/check"
DATA = ROOT / "data/labels_v2/units_std/v2"
ITEMS = CHECK / "items.json"
KEY = CHECK / "key.json"
DRAW = CHECK / "draw_manifest.json"
SCORE = CHECK / "score.json"
IMPORT = CHECK / "import_A.json"
ANSWERS = DATA / "check_answers_A.csv"
UNITS = DATA / "std_units.parquet"
TABLE = DATA / "std_unit_table.parquet"
OUT_DIR = CHECK / "breakdown_r2"
OUT_JSON = "breakdown.json"
OUT_MD = "breakdown.md"
FIRST_BREAKDOWN = CHECK / OUT_JSON  # revision 1, kept unchanged as its record

CLASSES = {
    "a": "site: identical unit keys, kept apart only by the site rule",
    "b": "spelling: plural, hyphenation, a spelling variant or typo, or an acronym of words",
    "c": "contains: one name holds all the words of the other (extra words, a list, a parent)",
    "d": "other wording",
}
VERDICT_LABEL = {"same": "Same", "different": "Different", "cant_tell": "Can't tell"}
PAGE_DIFFERENT_RULE = (
    'The page\'s DIFFERENT rule ends: "different named sites or branches." (scripts/revision/'
    "unit_std_page.py RULES)"
)
SCORED_KEYS = (
    "merge_precision",
    "merge_precision_all_multi_member",
    "missed_merge_rate",
    "merged_judged_different",
    "merged_cant_tell",
    "kept_apart_judged_same",
    "kept_apart_cant_tell",
)


class BreakdownError(RuntimeError):
    pass


def load_check_module():
    spec = importlib.util.spec_from_file_location(
        "unit_std_check", ROOT / "scripts/revision/unit_std_check.py"
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------------------
# 0. The official score, re-derived
# --------------------------------------------------------------------------------------


def close_pair_frame(table: pd.DataFrame, drawn: frozenset[str]) -> pd.DataFrame:
    """The standardized units the close pairs are drawn from: named, with network-series
    publications, and not among those drawn as merged pairs (as unit_std_check.close_candidates
    with the draw's exclusion)."""
    t = table.loc[~table["institution_itself"] & table["n_publications"].gt(0)]
    return t.loc[~t["std_unit_id"].isin(drawn)]


# Different units in class (b) of the population (a reading; checked to be class (b) pairs).
SPELLING_CLASS_EXAMPLES = [
    ("Department of Pediatric Hematology", "Department of Pediatric Rheumatology"),
    ("Serivicio de Neurologia", "Serivicio de Nefrologia"),
]


def spelling_examples_in_class_b(cand: pd.DataFrame, names: dict) -> list[tuple[str, str]]:
    """The examples of SPELLING_CLASS_EXAMPLES, each checked to be a class (b) close pair."""
    b = cand.loc[cand["cls"].eq("b")]
    have = {
        frozenset((names[x], names[y]))
        for x, y in zip(b["std_unit_a"], b["std_unit_b"], strict=True)
    }
    for a, c in SPELLING_CLASS_EXAMPLES:
        if frozenset((a, c)) not in have:
            raise BreakdownError(f"'{a}' / '{c}' is not a class (b) close pair.")
    return SPELLING_CLASS_EXAMPLES


def verify_official(
    chk, answers: pd.DataFrame, key: dict, items: dict, draw: dict, score: dict, imp: dict
) -> dict:
    """Stops unless the scoring code, run on the imported answers and the key, gives score.json's
    numbers and listings exactly."""
    counts = {v: int(answers["verdict"].eq(v).sum()) for v in VERDICT_LABEL}
    if counts != imp["verdicts"]:
        raise BreakdownError("The answers file's verdicts are not the imported counts.")
    again = chk.score(answers, key, items, draw["eligible"]["merged"])
    for k in SCORED_KEYS:
        if again.get(k) != score.get(k):
            raise BreakdownError(f"Re-derived {k} differs from score.json.")
    if not score.get("complete"):
        raise BreakdownError("score.json is not a complete score.")
    return {k: again[k] for k in ("merge_precision", "missed_merge_rate")}


def verify_files(sha_of, draw: dict, score: dict, imp: dict) -> dict:
    got = {
        "answers": sha_of(ANSWERS),
        "items.json": sha_of(ITEMS),
        "key.json": sha_of(KEY),
        "std_units.parquet": sha_of(UNITS),
        "std_unit_table.parquet": sha_of(TABLE),
    }
    want = {
        "answers": score["inputs_sha256"]["answers"],
        "items.json": draw["files_sha256"]["items.json"],
        "key.json": draw["files_sha256"]["key.json"],
        "std_units.parquet": draw["files_sha256"]["std_units.parquet"],
        "std_unit_table.parquet": draw["files_sha256"]["std_unit_table.parquet"],
    }
    if imp.get("answered") != imp.get("n") or imp["csv_sha256"] != want["answers"]:
        raise BreakdownError("import_A.json and score.json name different answer files.")
    for name in ("items.json", "key.json"):
        if score["inputs_sha256"][name] != want[name]:
            raise BreakdownError(f"score.json and draw_manifest.json name different {name}.")
    bad = [n for n in got if got[n] != want[n]]
    if bad:
        raise BreakdownError(f"Not the recorded files: {', '.join(bad)}.")
    return got


# --------------------------------------------------------------------------------------
# 1. What separates a close pair
# --------------------------------------------------------------------------------------


def singular(tok: str) -> str:
    """A final "s" dropped from words of four or more letters not ending in "ss" ("departments",
    "sports", "affairs"); applied to both sides alike."""
    return tok[:-1] if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss") else tok


# Function words that S3 keeps (its stop words are the, of, and, for, in, at, &): an extra one
# of these is wording, not a different name ("Consortium for ..." and "Consortium on ...").
FUNCTION_WORDS = frozenset(
    "on to with from by into y e en de del la le las los und et di da do des du".split()
)


FUNCTION_WORDS_TEXT = ", ".join(
    "on to with from by into y e en de del la le las los und et di da do des du".split()
)
assert set(FUNCTION_WORDS_TEXT.split(", ")) == FUNCTION_WORDS


def norm_set(key: str, drop_function_words: bool = False) -> set[str]:
    out = {singular(t) for t in key.split()}
    return out - FUNCTION_WORDS if drop_function_words else out


def original_words(key: str, normalized: set[str]) -> list[str]:
    """The key's own words behind a set of normalized words (for showing them)."""
    return sorted(t for t in key.split() if singular(t) in normalized)


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        cur = [i]
        for j, cb in enumerate(b, start=1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def spelling_variant(x: str, y: str) -> bool:
    """Two words that are one word spelled differently: edit distance <= 2 when both have five
    or more letters ("ophtalmology", "biostatistcs", "electronical"), or a shared stem of six or
    more letters with endings of at most three ("institute"/"institution",
    "optometry"/"optometrics")."""
    if x == y:
        return True
    if min(len(x), len(y)) >= 5 and edit_distance(x, y) <= 2:
        return True
    n = 0
    while n < min(len(x), len(y)) and x[n] == y[n]:
        n += 1
    return n >= 6 and len(x) - n <= 3 and len(y) - n <= 3


def hyphen_join(da: set[str], db: set[str]) -> bool:
    """One side's single extra word is the other side's two extra words written together
    ("ehealth" and "e health")."""
    for one, two in ((da, db), (db, da)):
        if len(one) == 1 and len(two) == 2:
            (x,) = one
            y, z = sorted(two)
            if x in (y + z, z + y):
                return True
    return False


def acronym_of(acr: str, other_name: str, other_extra: set[str], rules) -> bool:
    """`acr` is the initials of a run of consecutive words of the other name (S3 words, stop
    words left out) and that run holds all of the other side's extra words ("NIHR" and
    "National Institute for Health Research"; "IT" and "Information Technology")."""
    if len(acr) < 2 or not other_extra:
        return False
    w = [singular(x) for x in us.words(other_name, rules)]
    n = len(acr)
    for i in range(len(w) - n + 1):
        run = w[i : i + n]
        if "".join(x[0] for x in run) == acr and other_extra <= set(run):
            return True
    return False


def classify(key_a: str, key_b: str, name_a: str, name_b: str, rules) -> tuple[str, str]:
    """The class (a)-(d) of a kept-apart pair and the detail behind it, from the two unit keys
    (S3, without the site) and the two display names."""
    if set(key_a.split()) == set(key_b.split()):
        return "a", "identical unit keys"
    na, nb = norm_set(key_a), norm_set(key_b)
    if na == nb:
        return "b", "plural"
    if norm_set(key_a, True) == norm_set(key_b, True):
        return "b", "function word: " + " ".join(sorted((na ^ nb) & FUNCTION_WORDS))
    da, db = na - nb, nb - na
    if len(da) == 1 and len(db) == 1:
        (x,), (y,) = da, db
        if spelling_variant(x, y):
            return "b", f"spelling: {x} / {y}"
    if hyphen_join(da, db):
        return "b", "hyphenation"
    if len(da) == 1 and acronym_of(next(iter(da)), name_b, db, rules):
        return "b", f"acronym: {next(iter(da))}"
    if len(db) == 1 and acronym_of(next(iter(db)), name_a, da, rules):
        return "b", f"acronym: {next(iter(db))}"
    if not da or not db:
        extra = original_words(key_b, db) if db else original_words(key_a, da)
        return "c", "extra words: " + " ".join(extra)
    return "d", (
        f"words only in A: {' '.join(original_words(key_a, da))}; "
        f"only in B: {' '.join(original_words(key_b, db))}"
    )


# The tests as classify() applies them, in its order (revision 2: stated exactly).
CLASS_TESTS = {
    "a": "the two unit keys (S3, without the site) hold the same words",
    "b": "the two keys' word sets are equal after dropping a final 's' (words of 4+ letters, not "
    "'-ss'), or equal once the function words S3 keeps are also dropped ("
    + FUNCTION_WORDS_TEXT
    + "); function words are dropped for this equality test only. Otherwise, on the "
    "plural-normalized sets with function words kept: the two sides differ in one word each and "
    "the two words have edit distance <= 2 (both 5+ letters) or share a stem of 6+ letters with "
    "endings of at most 3 letters (spelling); or one side's single extra word is the other "
    "side's two extra words written together (hyphenation); or one side's single extra word, "
    "of 2+ letters, is the initials of a run of exactly that many consecutive words of the other "
    "side's display name (S3 words, its stop words dropped) and that run holds all of the other "
    "side's extra words, of which there is at least one (acronym)",
    "c": "on the same plural-normalized sets (function words kept), one key holds all the words "
    "of the other",
    "d": "any other difference",
}

# Pairs read as separated by site although their keys differ (a reading, not a test).
SITE_BY_READING = {
    150: "two Kaiser Permanente medical centers, Harbor City and San Jose, where the site is "
    "the unit's own name",
}


def class_a_note(pairs: list[dict]) -> str:
    """Class (a) is identical keys, not every pair at two sites: the pairs of other classes
    whose two sides name different sites (the sensitivity test), and those read so."""
    flagged = sorted(q["item"] for q in pairs if q["class"] != "a" and q["different_named_sites"])
    cls = {q["item"]: q["class"] for q in pairs}
    parts = [f"item {n} (class {cls[n]}; the site test finds two different sites)" for n in flagged]
    parts += [
        f"item {n} (class {cls[n]}; by reading: {why})"
        for n, why in SITE_BY_READING.items()
        if n in cls and n not in flagged
    ]
    return (
        "The classes are mechanical and come from the keys: class (a) is identical keys, not "
        "every pair at two sites. Pairs whose keys also differ by a word sit in another class "
        "even when what really separates them is the site: " + "; ".join(parts) + "."
    )


def rate(verdicts: list[str], wilson) -> dict:
    same = verdicts.count("same")
    diff = verdicts.count("different")
    cant = verdicts.count("cant_tell")
    n = same + diff
    return {
        "pairs": len(verdicts),
        "same": same,
        "different": diff,
        "cant_tell": cant,
        "judged": n,
        "share_same": round(same / n, 4) if n else None,
        "wilson95": wilson(same, n),
    }


# --------------------------------------------------------------------------------------
# 2. Different named sites
# --------------------------------------------------------------------------------------


def same_place(ka: str, kb: str) -> bool:
    """Two site keys name one site: equal after plural normalization, one spelling variant
    apart, or one holding all the words of the other ("Liverpool Heart and Chest Hospital" in
    "Liverpool John Moores University and Liverpool Heart and Chest Hospital")."""
    a, b = norm_set(ka), norm_set(kb)
    if not a or not b:
        return False
    if a <= b or b <= a:
        return True
    da, db = a - b, b - a
    if len(da) == 1 and len(db) == 1:
        return spelling_variant(next(iter(da)), next(iter(db)))
    return False


def context_sites(context: str, rules) -> list[str]:
    """The keys of the context's segments that hold a site word (S2 details.site words, phrases
    and suffixes), with the words of the site rule's own test."""
    return [
        us.name_key(s, rules) for s in us.segments(context, rules) if us.has_site_word(s, rules)
    ]


def different_sites(sites_a: list[str], sites_b: list[str]) -> bool:
    """Both sides name a site and no site of one is a site of the other."""
    sa, sb = [s for s in sites_a if s], [s for s in sites_b if s]
    if not sa or not sb:
        return False
    return not any(same_place(x, y) for x in sa for y in sb)


# --------------------------------------------------------------------------------------
# 3. Merged pairs judged Different or Can't tell
# --------------------------------------------------------------------------------------


def merge_flags(name_a: str, name_b: str, std_key: str, members: pd.DataFrame, rules) -> list[str]:
    """What the build shows about how the rules joined two members (from the data):
    word_order       the two names hold the same words in another order (S3 step 7);
    repeat_dropped   the names' word lists differ only by a repeated word (S3 step 7, a set);
    institution_name_removed  a name's own key differs from the standardized unit's key (S3 step
                     0 removed the institution's name);
    name_with_comma  a name holds a comma (S2 name continuation);
    site_not_split   a member names a site and the key occurs with one site only, so it joins
                     the members naming none (S4 details.site)."""
    flags = []
    wa, wb = us.words(name_a, rules), us.words(name_b, rules)
    if wa != wb and sorted(wa) == sorted(wb):
        flags.append("word_order")
    if sorted(wa) != sorted(wb) and set(wa) == set(wb):
        flags.append("repeat_dropped")
    if any(us.name_key(n, rules) != std_key for n in (name_a, name_b)):
        flags.append("institution_name_removed")
    if "," in name_a or "," in name_b:
        flags.append("name_with_comma")
    if (members["site"].fillna("").ne("") & members["site_key"].fillna("").eq("")).any():
        flags.append("site_not_split")
    return flags


# What the names and contexts show, read by the analyst (30 Nov 2026), for the four merged
# pairs judged Different or Can't tell. The flags above are computed; these are readings.
MERGED_READING = {
    11: {
        "shows": "The same words in another order ('Department of Electrical and Computer "
        "Engineering' and 'Electrical and Computer Engineering Department') at one university, "
        "with the same rest of the affiliation; nothing in the text separates them.",
        "rule": "S3 (word order ignored). The merge follows the rules; no fault of a rule is "
        "visible.",
    },
    20: {
        "shows": "'Department of Ophthalmology' (New York University) and 'New York University "
        "Department of Ophthalmology' (context 'NYU Langone Health'). NYU Langone Health is the "
        "university's academic medical center; the other members of the standardized unit are "
        "written with NYU (Grossman) School of Medicine.",
        "rule": "S3 step 0 (the institution's name removed from the start of the name). The "
        "context names NYU Langone Health, which holds no site word, so S4's site rule does not "
        "apply; whether it is a different named site is the rater's reading.",
    },
    112: {
        "shows": "'Division of Endocrinology, Diabetes and Bone Disease and the Diabetes' "
        "(context 'Obesity, Metabolism Institute, ...') and 'Division of Endocrinology, "
        "Diabetes, and Bone Disease'. The source names two units ('... and the Diabetes, "
        "Obesity, Metabolism Institute'); the shown name runs into the second.",
        "rule": "S2 name continuation (it continued to the first segment holding 'and', which "
        "was inside the next unit's name) and S3 (a set of words, so the repeated 'diabetes' "
        "drops out). The division is very likely one unit; the shown name made it hard to tell.",
    },
    132: {
        "shows": "Both 'Department of Medicine' at the University of Miami; one context names "
        "'Graduate Medical Education, Devision [sic] of Cardiology at JFK Medical Center' (a "
        "hospital in Atlantis, Florida), the other the Miller School of Medicine.",
        "rule": "S4 details.site: the member names the site 'Devision of Cardiology at JFK "
        "Medical Center', but the key occurs with that one site only, so the rule joins it to "
        "the members that name no site.",
    },
}


# --------------------------------------------------------------------------------------
# 5. Faults of rule S2 in the 175 items
# --------------------------------------------------------------------------------------

_JOB_TITLE = re.compile(
    r"^(?:\w+\s+){0,2}(?:psychologist|manager|professor|director|fellow|student|resident|"
    r"researcher|scientist|nurse|physician|coordinator|consultant|officer|lecturer)s?\s+"
    r"(?:of|at|in)\b",
    re.IGNORECASE,
)
_DANGLING = re.compile(r"(?:^|\s)(?:and|&|of|the|for|at|in)\s*$", re.IGNORECASE)


def is_job_title(name: str) -> bool:
    """A person's job title taken as the unit's name ("Clinical Psychologist of ...")."""
    return bool(_JOB_TITLE.match(us.fold(name).strip()))


def is_semicolon_list(name: str) -> bool:
    """A list separated by semicolons taken as one name."""
    return ";" in name


def is_dangling(name: str) -> bool:
    """A name cut after a connecting word ("..., Metabolism and")."""
    return bool(_DANGLING.search(name.strip()))


def institution_overlap(unit_key: str, institution: str, rules) -> float:
    """Token Jaccard of the standardized unit's key (after S3 step 0) and the key of the item's
    institution name; 0.5 or more: the unit's name is mostly the institution's own name."""
    a, b = norm_set(unit_key), norm_set(us.name_key(institution, rules))
    return len(a & b) / len(a | b) if a | b else 0.0


# Faults found by reading the 175 items (30 Nov 2026), beside the detectors above.
S2_READING = [
    {
        "items": [27, 61, 65, 90, 137, 169, 63, 64],
        "fault": "two units joined by 'and' taken as one name (the most frequent S2 pattern "
        "among the 75 close pairs)",
        "detail": "Close pairs 27 'King's Health Partners and British Heart Foundation Centre of "
        "Excellence', 61 'Division of Pediatric Endocrinology and Center for Diabetes "
        "Technology', 65 'Department of Global Health and Population and Department of "
        "Epidemiology', 90 'Health Data Research UK and Institute of Health Informatics', 137 "
        "'Westmead Applied Research Centre and Faculty of Medicine and Health', 169 'Institute of "
        "Clinical Medicine and Faculty of Medicine'; merged pairs 63 'Department of Radiology and "
        "BRIC', 64 'School of Optometry and Ophthalmology and the Eye Hospital'. Items 41 and "
        "111 (below) are the case where one of the two is the institution's own name",
    },
    {
        "items": [146],
        "fault": "another organization named before the institution taken as the unit name",
        "detail": "'Cincinnati Children's Hospital Medical Center' as a unit of the University "
        "of Cincinnati",
    },
    {
        "items": [131],
        "fault": "another organization named before the institution taken as the unit name",
        "detail": "'CHU Lille' as a unit of the research unit METRICS (ULR 2694); the university "
        "before it is skipped as the parent organization",
    },
    {
        "items": [41, 111],
        "fault": "the institution's own name joined to a partner's name by 'and' taken as the "
        "unit name",
        "detail": "'Madras Diabetes Research Foundation and Dr. Mohan's Diabetes Specialities "
        "Centre' (one name per institution of the pair; the joined name matches neither)",
    },
    {
        "items": [52, 107],
        "fault": "a name holding commas cut at a comma: the continuation stops because the next "
        "segment holds a unit word",
        "detail": "52: 'Division of Endocrinology, Diabetes & Metabolism Johns Hopkins University "
        "School of Medicine' (no comma before the university) gives 'Division of "
        "Endocrinology'; 107: 'Warwickshire Institute for the Study of Diabetes, Endocrinology "
        "and Metabolism Centre' gives 'Warwickshire Institute for the Study of Diabetes'",
    },
    {
        "items": [112],
        "fault": "the name continuation runs into the next unit's name",
        "detail": "'Division of Endocrinology, Diabetes and Bone Disease and the Diabetes' (the "
        "source continues ', Obesity, Metabolism Institute')",
    },
    {
        "items": [102],
        "fault": "a stray comma in the source ends the name after 'and'",
        "detail": "The source's 'Metabolism and, Nutrition' gives 'Department of Diabetology, "
        "Endocrinology, Metabolism and'",
    },
    {
        "items": [140],
        "fault": "a department written without a unit word is not taken as the most specific unit",
        "detail": "'Yale School of Medicine, Pediatrics' gives 'Yale School of Medicine'",
    },
    {
        "items": [150],
        "fault": "a medical center named by its city: the city is read as an address part",
        "detail": "'Kaiser Permanente Medical Center, Harbor City' gives 'Kaiser Permanente "
        "Medical Center' (key 'center medical' after S3 step 0), a name that fits any of the "
        "institution's medical centers",
    },
    {
        "items": [165],
        "fault": "S2 details.site: a research center read as a site through the phrase 'health "
        "center'",
        "detail": "'Berlin Institute of Health Center for Regenerative Therapies (BCRT)' is the "
        "site of 'Department of Cardiology (CVK)'",
    },
    {
        "items": [33],
        "fault": "S2 text cleaning: a number glued to a name is not removed",
        "detail": "'37581Singapore General Hospital' (the institution itself) is read as a site",
    },
]

# Detector hits that the reading of the items found not to be faults.
DETECTOR_NOT_FAULT = {
    39: "the Steno Diabetes Centers are a network of distinct centers (Odense, North Denmark); "
    "the overlap is the network's name, and the units are distinct",
}

# Author names taken as unit names, recorded by the explorer review (docs/revision/TASKS.md,
# 2026-11-30 11:40 CST). Standardized unit ids only: the names are personal names.
TASKS_ENTRY = "docs/revision/TASKS.md, entry 2026-11-30 (11:40 CST), before the 11:45 entry"
AUTHOR_NAME_UNITS = [
    "a713c181a76e",
    "cd9ff9101584",
    "2f4be952b5ba",
    "a0be76190c7f",
    "e29c2b4365a2",
    "780fc37f8e64",
    "517b7abd5757",
    "923b82ecd063",
    "b1a5f7490735",
    "5451dfa11667",
    "113ac6fa7f99",
]
AUTHOR_NAME_BEFORE_DEPARTMENT = ["5b9c71fc239d", "e7b6f99dd001", "c082074fae20", "a67dea37eb40"]
EPONYM_QUOTE_CUT = "cf6814094047"
ACRONYM_CASE = ["2baea51a8566", "4877b5d79c20"]


def s2_faults(items: dict, key: dict, table: pd.DataFrame, rules) -> dict:
    tab = table.set_index("std_unit_id")
    kinds = {p["item"]: p for p in key["pairs"]}
    found = []
    for it in items["items"]:
        n = it["item"]
        p = kinds[n]
        for side, sid in (("a", p["std_unit_a"]), ("b", p["std_unit_b"])):
            name = it[f"name_{side}"]
            hits = []
            if is_job_title(name):
                hits.append("job title taken as the unit name")
            if is_semicolon_list(name):
                hits.append("semicolon list taken as one name")
            if is_dangling(name):
                hits.append("name ends with a connecting word")
            ov = institution_overlap(str(tab.at[sid, "unit_key"]), it["institution"], rules)
            if ov >= 0.5:
                hits.append(f"the institution's own name as the unit name (overlap {ov:.2f})")
            for h in hits:
                found.append(
                    {
                        "item": n,
                        "kind": p["kind"],
                        "side": side,
                        "name": name,
                        "fault": h,
                        "reading": DETECTOR_NOT_FAULT.get(n, "a fault"),
                    }
                )
    return {
        "detectors": {
            "job_title": "the name starts with up to two words and a job title (psychologist, "
            "manager, professor, director, ...) followed by of, at or in",
            "semicolon_list": "the name holds a semicolon",
            "dangling": "the name ends with and, &, of, the, for, at or in",
            "institution_name": "token Jaccard of the standardized unit's key (after S3 step 0) "
            "and the institution name's key >= 0.5 (plural normalized)",
        },
        "detected": found,
        "by_reading": S2_READING,
    }


def author_name_cases(table: pd.DataFrame, key: dict) -> dict:
    tab = table.set_index("std_unit_id")
    in_items = {p["std_unit_a"] for p in key["pairs"]} | {p["std_unit_b"] for p in key["pairs"]}

    def row(short: str, what: str) -> dict:
        sid = "su" + short
        here = sid in tab.index
        return {
            "std_unit_id": sid,
            "what": what,
            "in_table": here,
            "institution": str(tab.at[sid, "institution_name"]) if here else None,
            "n_publications": int(tab.at[sid, "n_publications"]) if here else None,
            "in_hand_check": sid in in_items,
        }

    rows = [row(s, "an author's name taken as the unit name") for s in AUTHOR_NAME_UNITS]
    rows += [
        row(s, "an author's name before a department taken into the unit name")
        for s in AUTHOR_NAME_BEFORE_DEPARTMENT
    ]
    rows.append(
        row(EPONYM_QUOTE_CUT, "an eponym in quotes (no author) kept; S2 cut its closing quote")
    )
    rows += [
        row(s, "two units differing only in the case of an acronym (NIVEL / Nivel)")
        for s in ACRONYM_CASE
    ]
    return {
        "source": TASKS_ENTRY,
        "note": "The entry says 14 standardized units and lists 15 ids (11, then 2 with the name "
        "before a department, then 2 more found in that review); all 15 are listed. Names are "
        "withheld here because they are personal names.",
        "units": rows,
    }


# --------------------------------------------------------------------------------------
# Assembly
# --------------------------------------------------------------------------------------


def side_sites(std_site_key: str, context: str, rules) -> list[str]:
    return [s for s in [std_site_key, *context_sites(context, rules)] if s]


def breakdown(chk, answers, key, items, draw, score, imp, units, table, rules) -> dict:
    wilson = chk.wilson
    official = verify_official(chk, answers, key, items, draw, score, imp)
    verdict = dict(zip(answers["item"].astype(int), answers["verdict"], strict=True))
    it = {x["item"]: x for x in items["items"]}
    tab = table.set_index("std_unit_id")

    # 1. close pairs
    pairs = []
    for p in key["pairs"]:
        if p["kind"] != "kept_apart":
            continue
        n = p["item"]
        a, b = tab.loc[p["std_unit_a"]], tab.loc[p["std_unit_b"]]
        x = it[n]
        cls, detail = classify(a["unit_key"], b["unit_key"], x["name_a"], x["name_b"], rules)
        sa = side_sites(str(a["site_key"] or ""), x["context_a"], rules)
        sb = side_sites(str(b["site_key"] or ""), x["context_b"], rules)
        pairs.append(
            {
                "item": n,
                "class": cls,
                "class_detail": detail,
                "verdict": verdict[n],
                "institution": x["institution"],
                "name_a": x["name_a"],
                "context_a": x["context_a"],
                "name_b": x["name_b"],
                "context_b": x["context_b"],
                "key_a": a["unit_key"],
                "key_b": b["unit_key"],
                "site_key_a": a["site_key"] or "",
                "site_key_b": b["site_key"] or "",
                "different_named_sites": different_sites(sa, sb),
                "jaccard": p["jaccard"],
                "weight_publications": p["n_publications"],
            }
        )
    by_class = {
        c: {
            "definition": CLASSES[c],
            **rate([q["verdict"] for q in pairs if q["class"] == c], wilson),
        }
        for c in CLASSES
    }
    total = rate([q["verdict"] for q in pairs], wilson)
    if (total["same"], total["different"], total["cant_tell"]) != (
        official["missed_merge_rate"]["same"],
        official["missed_merge_rate"]["different"],
        official["missed_merge_rate"]["cant_tell"],
    ):
        raise BreakdownError("The classed close pairs do not add up to the official counts.")

    # 2. sensitivity under the page's stated rule
    moved = [q for q in pairs if q["verdict"] == "same" and q["different_named_sites"]]
    m = len(moved)
    sens_same = total["same"] - m
    sens_diff = total["different"] + m
    sens_n = sens_same + sens_diff
    sensitivity = {
        "label": "SENSITIVITY READING, not the official score. Rater A's answers stay as given.",
        "page_rule": PAGE_DIFFERENT_RULE,
        "rule_applied": "a close pair judged Same is counted as Different when both sides name a "
        "site (the standardized unit's site key, or a context segment holding a site word) and "
        "no site of one side is a site of the other (equal after plural normalization, one "
        "spelling variant apart, or one holding all words of the other)",
        "items_recounted": [
            {
                "item": q["item"],
                "class": q["class"],
                "institution": q["institution"],
                "name_a": q["name_a"],
                "context_a": q["context_a"],
                "name_b": q["name_b"],
                "context_b": q["context_b"],
            }
            for q in moved
        ],
        "same": sens_same,
        "different": sens_diff,
        "cant_tell": total["cant_tell"],
        "judged": sens_n,
        "share_same": round(sens_same / sens_n, 4) if sens_n else None,
        "wilson95": wilson(sens_same, sens_n),
        "share_same_counting_cant_tell_as_not_same": round(
            sens_same / (sens_n + total["cant_tell"]), 4
        ),
        "same_pairs_in_class_a_not_recounted": [
            {
                "item": q["item"],
                "why": "one standardized unit has no site key, and its context names no site "
                "other than one the other side names (or the institution itself)"
                if not (q["site_key_a"] and q["site_key_b"])
                else "the two site keys name one site (they differ only in spelling)",
            }
            for q in pairs
            if q["class"] == "a" and q["verdict"] == "same" and not q["different_named_sites"]
        ],
    }

    # 3. merged pairs judged Different or Can't tell
    merged = []
    for p in key["pairs"]:
        if p["kind"] != "merged" or verdict[p["item"]] not in ("different", "cant_tell"):
            continue
        n = p["item"]
        x = it[n]
        sid = p["std_unit_a"]
        mem = units.loc[units["std_unit_id"].eq(sid)]
        merged.append(
            {
                "item": n,
                "verdict": verdict[n],
                "institution": x["institution"],
                "name_a": x["name_a"],
                "context_a": x["context_a"],
                "name_b": x["name_b"],
                "context_b": x["context_b"],
                "std_unit_id": sid,
                "std_key": tab.at[sid, "unit_key"],
                "member_units": int(tab.at[sid, "n_units"]),
                "written_names": int(tab.at[sid, "n_names"]),
                "flags": merge_flags(x["name_a"], x["name_b"], tab.at[sid, "unit_key"], mem, rules),
                **MERGED_READING.get(n, {"shows": "", "rule": ""}),
            }
        )
    if (
        len(merged)
        != official["merge_precision"]["different"] + official["merge_precision"]["cant_tell"]
    ):
        raise BreakdownError("The merged pairs listed do not match the official counts.")

    # 4. population
    drawn = frozenset(p["std_unit_a"] for p in key["pairs"] if p["kind"] == "merged")
    cand = chk.close_candidates(table, float(us.load_config()["check"]["close_jaccard_min"]), drawn)
    elig = draw["eligible"]
    if (
        len(cand) != elig["close_pairs"]
        or cand["institution_id"].nunique() != elig["close_pair_institutions"]
    ):
        raise BreakdownError("The close-pair frame does not reproduce the draw's counts.")
    names = tab["display_name"].to_dict()
    keys = tab["unit_key"].to_dict()
    cand = cand.assign(
        cls=[
            classify(keys[a], keys[b], names[a], names[b], rules)[0]
            for a, b in zip(cand["std_unit_a"], cand["std_unit_b"], strict=True)
        ]
    )
    involved = set(cand["std_unit_a"]) | set(cand["std_unit_b"])
    named = table.loc[~table["institution_itself"] & table["n_publications"].gt(0)]
    frame = close_pair_frame(table, drawn)
    examples = spelling_examples_in_class_b(cand, names)
    N = len(cand)
    mr = official["missed_merge_rate"]
    lo, hi = mr["wilson95"]
    by_cls_pop = {c: int((cand["cls"] == c).sum()) for c in CLASSES}
    strat = {"point": 0.0, "low": 0.0, "high": 0.0}
    for c in CLASSES:
        bc = by_class[c]
        if bc["judged"]:
            strat["point"] += by_cls_pop[c] * bc["share_same"]
            strat["low"] += by_cls_pop[c] * bc["wilson95"][0]
            strat["high"] += by_cls_pop[c] * bc["wilson95"][1]
        else:
            strat["point"] += by_cls_pop[c] * mr["share_same"]
            strat["low"] += by_cls_pop[c] * lo
            strat["high"] += by_cls_pop[c] * hi
    population = {
        "close_pairs": N,
        "close_pair_institutions": int(cand["institution_id"].nunique()),
        "standardized_units_in_close_pairs": len(involved),
        "standardized_units_in_frame": int(len(frame)),
        "frame_note": "named standardized units with network-series publications, the "
        f"{len(drawn)} drawn as merged pairs left out as in the draw "
        f"({len(named):,} before that exclusion)",
        "standardized_units_named_before_exclusion": int(len(named)),
        "share_of_frame_in_close_pairs": round(len(involved) / len(frame), 4),
        "missed_merge_rate": mr["share_same"],
        "missed_merge_rate_wilson95": mr["wilson95"],
        "estimated_close_pairs_one_unit": round(N * mr["share_same"]),
        "estimated_close_pairs_one_unit_wilson95_carried": [round(N * lo), round(N * hi)],
        "estimated_if_cant_tell_counts_as_not_same": round(
            N * mr["share_same_counting_cant_tell_as_not_same"]
        ),
        "estimated_under_sensitivity_reading": round(N * sensitivity["share_same"]),
        "estimated_under_sensitivity_reading_wilson95_carried": [
            round(N * sensitivity["wilson95"][0]),
            round(N * sensitivity["wilson95"][1]),
        ],
        "close_pairs_by_class": by_cls_pop,
        "class_weighted_estimate": {
            "point": round(strat["point"]),
            "range_sum_of_class_wilson_bounds": [round(strat["low"]), round(strat["high"])],
            "note": "close pairs of each class times that class's rate in the sample; the range "
            "adds the per-class Wilson bounds and is wider than a confidence interval",
        },
        "caveats": [
            "The 75 pairs were drawn with probability proportional to the two units' "
            "publications, one pair per institution first, so the rate is publication-weighted "
            "and spread over institutions; multiplying it by the count of pairs is approximate.",
            "Pairs are not units: one standardized unit can be in several close pairs, and "
            "pairs judged Same do not translate one to one into excess nodes.",
            "The frame covers close pairs only: one institution, one domain, unit keys with a "
            "token Jaccard of at least 0.5. Acronyms used alone or inside a longer name, "
            "translations and keys with a Jaccard below 0.5 are outside it; missed merges "
            "outside the frame are not estimated.",
            "The 100 standardized units drawn as merged pairs are left out of the frame, as in "
            "the draw.",
            "Class (b) in the population includes a few different units whose names are one or "
            "two letters apart, which the spelling test cannot tell from a typo: "
            + "; ".join(f"'{a}' and '{b}'" for a, b in examples)
            + ". All 14 sampled class (b) pairs were judged Same, so the sample is unaffected, "
            "but the 100% rate applied to class (b) in the class-weighted estimate is an upper "
            "bound.",
        ],
    }

    # 5. S2 faults
    faults = s2_faults(items, key, table, rules)
    authors = author_name_cases(table, key)

    return {
        "what": "Descriptive breakdown of the scored hand check of the standardized units (rules "
        "v2). score.json is the official result and is unchanged; nothing here replaces it.",
        "official_score_rederived": {"equal_to_score_json": True, **official},
        "close_pairs": {
            "classes": CLASSES,
            "class_tests": CLASS_TESTS,
            "class_a_note": class_a_note(pairs),
            "by_class": by_class,
            "total": total,
            "pairs": sorted(pairs, key=lambda q: (q["class"], q["item"])),
        },
        "sensitivity_page_rule": sensitivity,
        "merged_judged_different_or_cant_tell": merged,
        "population_estimate": population,
        "s2_faults": faults,
        "explorer_author_name_cases": authors,
    }


# --------------------------------------------------------------------------------------
# Markdown
# --------------------------------------------------------------------------------------


def pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.2f}%"


def ci(w: list) -> str:
    return "n/a" if w[0] is None else f"{100 * w[0]:.2f}-{100 * w[1]:.2f}"


def cell(s: str) -> str:
    return str(s).replace("|", "/").replace("\n", " ")


def to_markdown(b: dict, written_at: str) -> str:
    o = b["official_score_rederived"]
    mp, mr = o["merge_precision"], o["missed_merge_rate"]
    cp = b["close_pairs"]
    s = b["sensitivity_page_rule"]
    pop = b["population_estimate"]
    L = [
        "# Hand check of the standardized units (rules v2): breakdown, revision 2",
        "",
        f"Written {written_at} by scripts/revision/unit_std_check_breakdown.py. Descriptive "
        "only: score.json is the official result, scored once from rater A's answers, and is "
        "unchanged. Rater A's answers are kept exactly as given.",
        "",
        f"{b['revision']['what']} {b['revision']['first_breakdown']}",
        "",
        "## Official result (re-derived, equal to score.json)",
        "",
        f"- Merge precision: {mp['same']} of {mp['judged']} judged merged pairs Same "
        f"({pct(mp['share_same'])}, Wilson 95% CI {ci(mp['wilson95'])}); {mp['different']} "
        f"Different, {mp['cant_tell']} Can't tell.",
        f"- Missed-merge rate among close pairs: {mr['same']} of {mr['judged']} judged Same "
        f"({pct(mr['share_same'])}, {ci(mr['wilson95'])}); {mr['different']} Different, "
        f"{mr['cant_tell']} Can't tell; {pct(mr['share_same_counting_cant_tell_as_not_same'])} "
        "if Can't tell counts as not same.",
        "",
        "## 1. Close pairs by what separates them",
        "",
        "Classes come from the two standardized units' keys and display names, not from the "
        "verdicts. Tests:",
        "",
    ]
    for c in CLASSES:
        L.append(f"- ({c}) {CLASSES[c]}. Test: {cp['class_tests'][c]}.")
    L += [
        "",
        cp["class_a_note"],
        "",
        "| Class | Pairs | Same | Different | Can't tell | Same of judged | Wilson 95% |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for c, r in cp["by_class"].items():
        L.append(
            f"| ({c}) {CLASSES[c].split(':')[0]} | {r['pairs']} | {r['same']} | {r['different']} "
            f"| {r['cant_tell']} | {pct(r['share_same'])} | {ci(r['wilson95'])} |"
        )
    t = cp["total"]
    L += [
        f"| All | {t['pairs']} | {t['same']} | {t['different']} | {t['cant_tell']} | "
        f"{pct(t['share_same'])} | {ci(t['wilson95'])} |",
        "",
        "Every close pair:",
        "",
        "| Item | Class | Verdict | Institution | Name A (context) | Name B (context) | Detail |",
        "|---:|---|---|---|---|---|---|",
    ]
    for q in cp["pairs"]:
        L.append(
            f"| {q['item']} | {q['class']} | {VERDICT_LABEL[q['verdict']]} | "
            f"{cell(q['institution'])} | {cell(q['name_a'])} ({cell(q['context_a'])}) | "
            f"{cell(q['name_b'])} ({cell(q['context_b'])}) | {cell(q['class_detail'])} |"
        )
    L += [
        "",
        "## 2. Sensitivity reading under the page's stated rule (not the official score)",
        "",
        f"{s['page_rule']}. Rule applied: {s['rule_applied']}.",
        "",
        f"Pairs judged Same that name two different sites ({len(s['items_recounted'])}):",
        "",
    ]
    for q in s["items_recounted"]:
        L.append(
            f"- Item {q['item']} ({q['institution']}): {q['name_a']} ({q['context_a']}) / "
            f"{q['name_b']} ({q['context_b']})"
        )
    L += [""]
    for q in s["same_pairs_in_class_a_not_recounted"]:
        L.append(f"- Item {q['item']} (class a, judged Same) not recounted: {q['why']}.")
    L += [
        "",
        f"With these counted as Different: {s['same']} of {s['judged']} judged Same "
        f"({pct(s['share_same'])}, Wilson 95% CI {ci(s['wilson95'])}); "
        f"{pct(s['share_same_counting_cant_tell_as_not_same'])} if Can't tell counts as not "
        "same. The official missed-merge rate stays "
        f"{pct(mr['share_same'])}.",
        "",
        "## 3. Merged pairs judged Different or Can't tell",
        "",
    ]
    for q in b["merged_judged_different_or_cant_tell"]:
        L += [
            f"- Item {q['item']}, {VERDICT_LABEL[q['verdict']]} ({q['institution']}; "
            f"standardized unit of {q['member_units']} member units, {q['written_names']} "
            f"written name{'s' if q['written_names'] != 1 else ''}): '{q['name_a']}' "
            f"({q['context_a']}) / '{q['name_b']}' "
            f"({q['context_b']}).",
            f"  - Flags from the data: {', '.join(q['flags']) or 'none'}.",
            f"  - What it shows: {q['shows']}",
            f"  - Rule: {q['rule']}",
        ]
    lo, hi = pop["estimated_close_pairs_one_unit_wilson95_carried"]
    slo, shi = pop["estimated_under_sensitivity_reading_wilson95_carried"]
    cw = pop["class_weighted_estimate"]
    cwl, cwh = cw["range_sum_of_class_wilson_bounds"]
    L += [
        "",
        "## 4. Approximate population estimate",
        "",
        f"- Close pairs: {pop['close_pairs']:,} at {pop['close_pair_institutions']:,} "
        f"institutions, involving {pop['standardized_units_in_close_pairs']:,} standardized "
        f"units ({pct(pop['share_of_frame_in_close_pairs'])} of the "
        f"{pop['standardized_units_in_frame']:,} {pop['frame_note']}).",
        f"- Close pairs that are one unit: about {pop['estimated_close_pairs_one_unit']:,} "
        f"({pop['close_pairs']:,} x {pct(pop['missed_merge_rate'])}; Wilson interval carried "
        f"{lo:,}-{hi:,}); {pop['estimated_if_cant_tell_counts_as_not_same']:,} if Can't tell "
        f"counts as not same; {pop['estimated_under_sensitivity_reading']:,} ({slo:,}-{shi:,}) "
        "under the sensitivity reading.",
        "- Close pairs by class: "
        + ", ".join(f"({c}) {n:,}" for c, n in pop["close_pairs_by_class"].items())
        + f". Weighted by class: about {cw['point']:,} (range {cwl:,}-{cwh:,}; "
        f"{cw['note']}).",
        "",
        "Caveats:",
        "",
    ]
    L += [f"- {c}" for c in pop["caveats"]]
    f = b["s2_faults"]
    L += [
        "",
        "## 5. Faults of rule S2 seen in the 175 items (for a possible rules v3; v2 stays frozen)",
        "",
        "Found by detectors:",
        "",
    ]
    for d in f["detected"]:
        tail = "" if d["reading"] == "a fault" else f" Not a fault on reading: {d['reading']}."
        where = f"Item {d['item']} ({d['kind']}, side {d['side']})"
        L.append(f"- {where}: {d['fault']}: '{d['name']}'.{tail}")
    L += ["", "Found by reading the items:", ""]
    for r in f["by_reading"]:
        word = "Items" if len(r["items"]) > 1 else "Item"
        L.append(f"- {word} {', '.join(map(str, r['items']))}: {r['fault']}. {r['detail']}.")
    a = b["explorer_author_name_cases"]
    L += [
        "",
        f"Author names recorded by the explorer review ({a['source']}). {a['note']}",
        "",
        "| Standardized unit | Case | Institution | Publications | In the hand check |",
        "|---|---|---|---:|---|",
    ]
    for r in a["units"]:
        L.append(
            f"| {r['std_unit_id']} | {r['what']} | {cell(r['institution'] or 'not in table')} | "
            f"{r['n_publications'] if r['n_publications'] is not None else ''} | "
            f"{'yes' if r['in_hand_check'] else 'no'} |"
        )
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------------------


# Numbers of the first breakdown that revision 2 must reproduce (all but the share's frame).
UNCHANGED_POPULATION_KEYS = (
    "close_pairs",
    "close_pair_institutions",
    "standardized_units_in_close_pairs",
    "missed_merge_rate",
    "estimated_close_pairs_one_unit",
    "estimated_close_pairs_one_unit_wilson95_carried",
    "estimated_if_cant_tell_counts_as_not_same",
    "estimated_under_sensitivity_reading",
    "estimated_under_sensitivity_reading_wilson95_carried",
    "close_pairs_by_class",
)


def check_against_first(b: dict, first: dict) -> None:
    """Stops unless revision 2 gives the first breakdown's numbers: the official score, every
    pair's class and verdict, the per-class counts, the sensitivity reading, the merged pairs and
    the population figures (the share's denominator aside, which revision 2 corrects)."""
    if json.dumps(b["official_score_rederived"], sort_keys=True) != json.dumps(
        first["official_score_rederived"], sort_keys=True
    ):
        raise BreakdownError("The official score differs from the first breakdown's.")
    cls = [(q["item"], q["class"], q["verdict"]) for q in b["close_pairs"]["pairs"]]
    if cls != [(q["item"], q["class"], q["verdict"]) for q in first["close_pairs"]["pairs"]]:
        raise BreakdownError("A close pair's class differs from the first breakdown's.")
    if json.dumps(b["close_pairs"]["by_class"], sort_keys=True) != json.dumps(
        first["close_pairs"]["by_class"], sort_keys=True
    ):
        raise BreakdownError("The per-class counts differ from the first breakdown's.")
    for k in ("same", "different", "cant_tell", "judged", "share_same", "wilson95"):
        if b["sensitivity_page_rule"][k] != first["sensitivity_page_rule"][k]:
            raise BreakdownError(f"The sensitivity reading's {k} differs from the first's.")
    if [q["item"] for q in b["merged_judged_different_or_cant_tell"]] != [
        q["item"] for q in first["merged_judged_different_or_cant_tell"]
    ]:
        raise BreakdownError("The merged pairs differ from the first breakdown's.")
    p, f = b["population_estimate"], first["population_estimate"]
    for k in UNCHANGED_POPULATION_KEYS:
        if p[k] != f[k]:
            raise BreakdownError(f"Population {k} differs from the first breakdown's.")
    if p["class_weighted_estimate"]["point"] != f["class_weighted_estimate"]["point"]:
        raise BreakdownError("The class-weighted estimate differs from the first breakdown's.")


def make_read_only(paths: list[Path]) -> None:
    for p in paths:
        p.chmod(p.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, help="write here instead; change no file modes")
    args = ap.parse_args(argv)
    out = args.out or OUT_DIR
    targets = [out / OUT_JSON, out / OUT_MD]
    if any(t.exists() for t in targets):
        sys.exit(f"{out / OUT_JSON} or {OUT_MD} exists: the breakdown is written once. Stopping.")
    chk = load_check_module()
    draw = json.loads(DRAW.read_text())
    score = json.loads(SCORE.read_text())
    imp = json.loads(IMPORT.read_text())
    try:
        shas = verify_files(us.sha256_file, draw, score, imp)
        answers = pd.read_csv(
            ANSWERS, dtype={"verdict": str, "note": str, "at": str}, keep_default_na=False
        )
        key = json.loads(KEY.read_text())
        items = json.loads(ITEMS.read_text())
        units = pd.read_parquet(UNITS)
        table = pd.read_parquet(TABLE)
        rules = us.load_rules()
        b = breakdown(chk, answers, key, items, draw, score, imp, units, table, rules)
    except (BreakdownError, us.FrozenError) as e:
        sys.exit(f"{e} Stopping.")
    first = json.loads(FIRST_BREAKDOWN.read_text()) if FIRST_BREAKDOWN.exists() else None
    if first is not None:
        try:
            check_against_first(b, first)
        except BreakdownError as e:
            sys.exit(f"{e} Stopping.")
    written_at = datetime.now(UTC).isoformat(timespec="seconds")
    b = {
        "written_at": written_at,
        "revision": {
            "number": 2,
            "what": "Revision 2 (30 Nov 2026) states the class tests as the code applies them "
            "(no pair changes class), gives the share of standardized units in close pairs over "
            "the close-pair frame (the 100 drawn as merged pairs left out), adds a caveat on "
            "class (b) in the population, a note on class (a) and one S2 fault found by reading.",
            "first_breakdown": "The first breakdown (outputs_v2/unit_std/v2/check/breakdown.json "
            "and breakdown.md) is kept unchanged as its record; every number here equals it "
            "except that share and its denominator."
            if first is not None
            else "The first breakdown was not found, so it was not compared.",
            "checked_equal_to_first": first is not None,
        },
        "inputs_sha256": {**shas, "score.json": us.sha256_file(SCORE)},
        "code_sha256": {
            "scripts/revision/unit_std_check_breakdown.py": us.sha256_file(Path(__file__)),
            "scripts/revision/unit_std_check.py": us.sha256_file(
                ROOT / "scripts/revision/unit_std_check.py"
            ),
        },
        **b,
    }
    out.mkdir(parents=True, exist_ok=True)
    targets[0].write_text(json.dumps(b, ensure_ascii=False, indent=2) + "\n")
    targets[1].write_text(to_markdown(b, written_at))
    if args.out is None:
        make_read_only([SCORE, IMPORT, ANSWERS, *targets])
    s = b["sensitivity_page_rule"]
    print(
        json.dumps(
            {
                "by_class": {
                    c: {k: r[k] for k in ("pairs", "same", "different", "cant_tell", "wilson95")}
                    for c, r in b["close_pairs"]["by_class"].items()
                },
                "sensitivity": {k: s[k] for k in ("same", "judged", "share_same", "wilson95")},
                "recounted": [q["item"] for q in s["items_recounted"]],
                "population": {
                    k: b["population_estimate"][k]
                    for k in (
                        "close_pairs",
                        "standardized_units_in_close_pairs",
                        "estimated_close_pairs_one_unit",
                        "estimated_close_pairs_one_unit_wilson95_carried",
                        "close_pairs_by_class",
                    )
                },
            },
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
