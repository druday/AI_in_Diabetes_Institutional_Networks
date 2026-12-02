"""Version 5 of the record (30 Nov 2026): the standardized units.

Loaded by l7_gold_record.py for --version 5. Version 5 keeps every section of version 4 and adds
a "Standardized units" section on its own page (units_std.html), read from saved outputs only:

- the rules S1-S7 (config/units_std_v2.yaml, frozen by config/units_std_v2.lock.json; build
  commit and counts from outputs_v2/unit_std/v2/manifest.json and summary.json), each with a
  plain gloss, and the changes from rules v1 with the fault behind each;
- the hand check of the standardization: its design (the rules file's check block and
  draw_manifest.json), the page's instructions to the rater as written in the page's data, the
  official score (score.json, never recomputed into another value), the descriptive breakdown
  (breakdown_r2/breakdown.json, with its labeled sensitivity reading and the rule faults), and
  every one of the 175 pairs with its kind, names, contexts and rater A's verdict;
- the close-pairs-merged sensitivity (outputs_v2/analysis_v2_1/units_std_v2_close_merged/) and
  the four-level table (outputs_v2/analysis_v2_1/units_std_v2/levels/levels_by_period.csv);
- a pointer to the network explorer's unit views (manuscript_v11/network_explorer/);
- the unit-standardization events in the record's timeline, one decision and one deviation.

Every input is checked against the SHA-256 its producer recorded (the rules against the lock,
the tables against the build manifest, the items and key against the draw manifest, the answers
against the import record and the score, the run tables against their run manifests); the build
stops on any difference. Rater A's verdicts are counted by pair kind only to check that they
equal score.json; every share shown is read from the score or breakdown file.

Names: every pair's names and contexts pass the network explorer's own filter
(network_explorer.shown_unit_text with the authors of the two standardized units' publications
from data/raw, read-only, the ROR dump's places and the institution's own names). A text that
still holds the full name of an author of those publications is withheld; one that holds
another cohort author's full name (an eponym such as "<name> School of Medicine") is kept and
counted. An author tag written as the initials of an author of those publications ("(ABCD)") is
withheld. Author tags in the rules file's fault examples are withheld, and the standardized units
whose unit name rule S2 took from an author's name are listed by ID and institution only.
"""

# ruff: noqa: E501  (the HTML templates hold long lines)

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import unicodedata
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from ai_diabetology import deidentify as de  # noqa: E402
from ai_diabetology import network_explorer as ne  # noqa: E402

RULES = ROOT / "config/units_std_v2.yaml"
LOCK = ROOT / "config/units_std_v2.lock.json"
LOCK_V1 = ROOT / "config/units_std_v1.lock.json"
STD_OUT = ROOT / "outputs_v2/unit_std/v2"
STD_DATA = ROOT / "data/labels_v2/units_std/v2"
SUMMARY_V1 = ROOT / "outputs_v2/unit_std/summary.json"
CHECK = STD_OUT / "check"
BREAKDOWN = CHECK / "breakdown_r2/breakdown.json"
BREAKDOWN_V1 = CHECK / "breakdown.json"
ANSWERS = STD_DATA / "check_answers_A.csv"
OCCURRENCES = ROOT / "data/labels_v2/unit_occurrences.parquet"
INSTITUTIONS = ROOT / "data/labels_v2/ror/unit_institution_all.parquet"
ROR_DUMP = ROOT / "data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip"
UNITS_RUN = ROOT / "outputs_v2/analysis_v2_1/units_std_v2"
CLOSE_RUN = ROOT / "outputs_v2/analysis_v2_1/units_std_v2_close_merged"
COMMON_RUN = ROOT / "outputs_v2/analysis_v2_1/units_std_v2_common_publications"
NULL_2019 = ROOT / "outputs_v2/analysis_v2_1/units_std_v2_null_check_2019"
EXPLORER = ROOT / "manuscript_v11/network_explorer"
EXPLORER_BUILDER = ROOT / "scripts/revision/build_network_explorer.py"
TASKS = ROOT / "docs/revision/TASKS.md"

SID = "std-units"
PAGE = "units_std.html"
PAGE_TITLE = "Revision Record: Standardized Units"
NAV_LABEL = "Standardized units"
NAV_AFTER = "analysis"  # the new section follows the analysis protocol
STEP = "Standardized units"

# The project-log entry that states the deviation (the unit level is not called prespecified),
# and its words; the build stops if the entry no longer holds them.
LEVELS_ENTRY = "project log, 30 Nov 2026, 10:20 CST"
LEVELS_LOG = (
    "- 2026-11-30 (10:20 CST)",
    "it is not called prespecified; the deviation record lists it",
)
OFFICIAL_LOG = (
    "- 2026-11-30 (14:05 CST)",
    "answers stay the official score, and a reading under the page's rule is reported as a labeled sensitivity",
)
# The decision to report two co-primary levels is first recorded in the entry headed 08:50 CST
# (committed 08:46 CST, with rules S1-S7 agreed before the version 1 freeze at 08:44 CST).
# Fault (record v5 review): the decision was dated by the 10:20 CST entry, which repeats it, so
# the record showed rules versions 1 and 2 frozen before the decision that called for them.
LEVELS_WORDS = "two co-primary levels"
DECISION_ENTRY = "project log, 30 Nov 2026, 08:50 CST"
DECISIONS_V5 = [
    {
        "date": "2026-11-30",
        "time": "08:50 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "collaboration reported at two co-primary levels",
        "decision": "Collaboration is reported at two co-primary levels, institutions and standardized units, with rules S1–S7 agreed the same day. The 10:20 CST entry adds institution × domain as a sensitivity analysis and that the paper does not call the unit level prespecified; this deviation is recorded.",
    },
]

# The hand-check page's publication: the commit that added the project-log entry recording it.
# The log's headings run ahead of their commits (the entry headed 10:20 CST was committed at
# 10:04 CST). Fault (record v5 review): the record dated the page by the heading, 10:20 CST.
PAGE_LOG_HEADING = "- 2026-11-30 (10:20 CST)"
PAGE_COMMIT = ("094f25a", "2026-11-30T16:04:18+00:00")

# Statements of version 4 that version 5 makes untrue; each is replaced once, and the build
# stops if the text it replaces is no longer there.
ANALYSIS_OLD = "the institution-level stage's results are not shown in this version"
ANALYSIS_NEW = (
    "the institution-level stage's results are not shown here, except the institution rows of "
    "the four-level table under Standardized units"
)

KIND = {"merged": "Merged by the rules", "kept_apart": "Kept apart (close pair)"}
VERDICT = {"same": "Same", "different": "Different", "cant_tell": "Can't tell"}
LEVEL_ORDER = ["affiliation_text", "standardized_units", "institution_domain", "institutions"]
WITHHELD = "[withheld: a personal name]"

# An absolute path in a home folder (as scripts/release/export_public.py HOME_PATH): a home
# folder's name is the user's, a personal name on the record.
HOME_PATH = re.compile(
    r"(?<![\w.-])/(?:Users|home)/(?!(?:someone|user|runner|example)/)[A-Za-z0-9._-]+/"
)
# A parenthesized list of capitalized words ("(Wiebe, Liu)", or "(Wiebe" left open): an author
# tag when every word is a cohort author's surname. Fault (rules v2 changes_from_v1, finding 11):
# rule S2 of version 1 took "Department of Medicine (Wiebe" from "Department of Medicine (Wiebe,
# Liu)", and the rules file quotes both.
AUTHOR_TAG = re.compile(r"\(([A-Z][\w'’-]*(?:,\s*[A-Z][\w'’-]*)*)(\)?)")
# A parenthesized all-capitals token: an author tag when it is the initials of an author of the
# pair's publications. Fault (record v5 review, hand-check item 76): a context ending in four
# capitals in parentheses, the initials of an author of that publication, was shown; the
# explorer's filter removes author tags written with surnames, not with initials.
INITIALS_TAG = re.compile(r"\(([A-Z]{2,})\)")
INITIALS_WITHHELD = "([author initials withheld])"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(p: Path) -> str:
    return str(Path(p).resolve().relative_to(ROOT))


def jread(p: Path) -> dict:
    if not p.exists():
        sys.exit(f"{rel(p)} is missing. Stopping.")
    return json.loads(p.read_text())


def cread(p: Path) -> pd.DataFrame:
    if not p.exists():
        sys.exit(f"{rel(p)} is missing. Stopping.")
    return pd.read_csv(p, dtype=str, keep_default_na=False)


def n_(x) -> str:
    return f"{int(x):,}"


def p1(x) -> str:
    return f"{100 * float(x):.1f}%"


def p2(x) -> str:
    return f"{100 * float(x):.2f}%"


def ci2(lohi) -> str:
    return f"{100 * float(lohi[0]):.2f}–{100 * float(lohi[1]):.2f}"


def window(w: str) -> str:
    """A period's label: "2024-2024" is 2024; ranges with an en dash."""
    a, _, b = str(w).partition("-")
    return a if a == b else str(w).replace("-", "–")


def require_equal(what: str, got, want) -> None:
    if got != want:
        sys.exit(f"{what}: {got!r} is not the recorded {want!r}. Stopping.")


# ---------------------------------------------------------------- names


def withhold_author_tags(text: str, surnames) -> str:
    """Author tags (a parenthesized list of cohort authors' surnames, closed or left open)
    replaced by "([author names withheld])"; acronyms and other parentheses stay."""

    def sub(m: re.Match) -> str:
        words = [w.strip() for w in m.group(1).split(",")]
        if words and all(
            not w.isupper() and ne.fold_name(w) in surnames and ne.fold_name(w) for w in words
        ):
            return "([author names withheld]" + m.group(2)
        return m.group(0)

    return AUTHOR_TAG.sub(sub, str(text or ""))


def _initial(word: str) -> str:
    folded = unicodedata.normalize("NFKD", word)
    letters = [c for c in folded if c.isalpha() and not unicodedata.combining(c)]
    return letters[0].upper() if letters else ""


def author_initials(full_names) -> frozenset[str]:
    """The initials of PubMed full names ("Surname, Forename [Initials]", FAU), forename then
    surname, with words split at spaces and, as a second form, at spaces and hyphens: "Roe, Jan
    Piet G" gives JPGR. Two letters or more; a name without a comma (a collective author) has
    none."""
    out = set()
    for n in full_names:
        sur, comma, fore = str(n or "").partition(",")
        if not comma or not sur.strip():
            continue
        for sep in (r"[\s.]+", r"[\s.-]+"):
            words = [w for w in re.split(sep, f"{fore} {sur}") if w]
            ini = "".join(_initial(w) for w in words)
            if len(ini) >= 2:
                out.add(ini)
    return frozenset(out)


def read_initials(files) -> dict[int, frozenset[str]]:
    """Per PMID, the initials of its authors (author_initials), from the PubMed records in
    data/raw (read-only)."""
    by_pmid: dict[int, set[str]] = {}
    for f in files:
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                by_pmid.setdefault(int(r["PMID"]), set()).update(
                    author_initials(r.get("FAU") or [])
                )
    return {k: frozenset(v) for k, v in by_pmid.items()}


def withhold_author_initials(text: str, initials) -> str:
    """A parenthesized all-capitals token that is the initials of an author of the pair's
    publications, replaced by "([author initials withheld])"; acronyms stay."""
    return INITIALS_TAG.sub(
        lambda m: INITIALS_WITHHELD if m.group(1) in initials else m.group(0), str(text or "")
    )


def shown_pair_text(
    text, pn, places, own, all_full: frozenset, initials=frozenset()
) -> tuple[str, str, list[str]]:
    """A pair's name or context as the record shows it: e-mail addresses masked, then the
    network explorer's filter (author tags, correspondence notes and an author's name removed;
    network_explorer.shown_unit_text), then author tags written as an author's initials
    (`initials`, those of the pair's publications) withheld. Returns the text, its status
    ("kept", "edited", "empty" or "withheld") and the spans kept that are another cohort
    author's full name (eponyms). A text still holding the full name of an author of the pair's
    publications is withheld."""
    raw = de.mask(str(text or "")).strip()
    if not raw:
        return "", "empty", []
    sh = ne.shown_unit_text(raw, pn, places, own)
    if sh.status == "withheld":
        return WITHHELD, "withheld", []
    mine = set(pn.full_names())
    kept = []
    for span in ne.name_spans(sh.text):
        key = ne.name_key(span)
        if key and key in mine:
            return WITHHELD, "withheld", []
        if key and key in all_full:
            kept.append(span)
    shown = withhold_author_initials(sh.text, initials)
    return shown, ("kept" if shown == raw else "edited"), kept


def free_text_names(text: str, all_full: frozenset) -> list[str]:
    """The spans of a text that are a cohort author's full name (none may be in the record's
    own prose or in texts copied from the rules and breakdown files)."""
    return [s for s in ne.name_spans(text) if ne.name_key(s) and ne.name_key(s) in all_full]


def scan_home_paths(parts: dict[str, str]) -> None:
    for k, v in parts.items():
        m = HOME_PATH.search(v)
        if m:
            sys.exit(f"Section {k} holds a home-folder path ({m.group(0)!r}). Stopping.")


# ---------------------------------------------------------------- inputs


class Inputs:
    """Every file read, for the record's input list (its SHA-256 is taken when listed)."""

    def __init__(self) -> None:
        self.files: list[str] = []

    def add(self, *paths: Path) -> None:
        for p in paths:
            if not p.exists():
                sys.exit(f"{p.name} is missing. Stopping.")
            if not Path(p).resolve().is_relative_to(ROOT):
                sys.exit(
                    f"{p.name} is outside the project; the record reads project files only. Stopping."
                )
            r = rel(p)
            if r not in self.files:
                self.files.append(r)


def rules_view(inp: Inputs) -> dict:
    """The frozen rules: the file against its lock, the build against both."""
    inp.add(RULES, LOCK, LOCK_V1, STD_OUT / "manifest.json", STD_OUT / "summary.json", SUMMARY_V1)
    lock, lock1 = jread(LOCK), jread(LOCK_V1)
    man = jread(STD_OUT / "manifest.json")
    require_equal("config/units_std_v2.yaml SHA-256", sha(RULES), lock["sha256"])
    require_equal("build manifest rules SHA-256", man["rules_sha256"], lock["sha256"])
    require_equal("build manifest lock", man["lock"]["sha256"], lock["sha256"])
    if man.get("dirty"):
        sys.exit("The standardized-unit build ran with uncommitted code. Stopping.")
    require_equal(
        "summary.json SHA-256",
        sha(STD_OUT / "summary.json"),
        man["outputs_sha256"]["outputs_v2/unit_std/v2/summary.json"],
    )
    for p in ("std_units.parquet", "std_unit_table.parquet"):
        inp.add(STD_DATA / p)
        require_equal(
            f"{p} SHA-256",
            sha(STD_DATA / p),
            man["outputs_sha256"][f"data/labels_v2/units_std/v2/{p}"],
        )
    cfg = yaml.safe_load(RULES.read_text())
    require_equal("rules v1 lock", cfg["supersedes"]["lock_sha256"], lock1["sha256"])
    return {
        "cfg": cfg,
        "lock": lock,
        "lock_file_sha256": sha(LOCK),
        "lock_v1": lock1,
        "manifest": {k: man[k] for k in ("built_at", "commit", "rules_sha256", "counts")},
        "summary": jread(STD_OUT / "summary.json"),
        "summary_v1": jread(SUMMARY_V1),
    }


def check_view(inp: Inputs) -> dict:
    """The hand check: draw, page, import, score and breakdown, each checked against the hashes
    its producer recorded. The verdicts are counted by pair kind only to be compared with
    score.json; no share is computed here."""
    files = {
        k: CHECK / k
        for k in ("draw_manifest.json", "items.json", "key.json", "import_A.json", "score.json")
    }
    page, page_rec = CHECK / "page/rater_A.html", CHECK / "page/page_record.json"
    inp.add(*files.values(), page, page_rec, ANSWERS, BREAKDOWN, BREAKDOWN_V1)
    draw, imp, score = (
        jread(files[k]) for k in ("draw_manifest.json", "import_A.json", "score.json")
    )
    pr = jread(page_rec)
    for k in ("items.json", "key.json"):
        require_equal(f"{k} SHA-256", sha(files[k]), draw["files_sha256"][k])
        require_equal(f"{k} SHA-256 (score)", sha(files[k]), score["inputs_sha256"][k])
    require_equal("rater page SHA-256", sha(page), pr["files_sha256"]["rater_A.html"])
    require_equal("answers SHA-256", sha(ANSWERS), imp["csv_sha256"])
    require_equal("answers SHA-256 (score)", sha(ANSWERS), score["inputs_sha256"]["answers"])
    require_equal("draw rules", draw["rules_sha256"], jread(LOCK)["sha256"])
    bd = jread(BREAKDOWN)
    require_equal(
        "score.json SHA-256 (breakdown)",
        sha(files["score.json"]),
        bd["inputs_sha256"]["score.json"],
    )
    if not (
        bd["official_score_rederived"]["equal_to_score_json"]
        and bd["revision"]["checked_equal_to_first"]
    ):
        sys.exit("The breakdown does not re-derive the official score. Stopping.")
    items = {d["item"]: d for d in jread(files["items.json"])["items"]}
    key = {d["item"]: d for d in jread(files["key.json"])["pairs"]}
    ans = cread(ANSWERS)
    verdicts = {int(i): v for i, v in zip(ans["item"], ans["verdict"], strict=True)}
    if not (set(items) == set(key) == set(verdicts)) or len(items) != draw["n"]:
        sys.exit("The items, key and answers do not hold the same pairs. Stopping.")
    check_counts(key, verdicts, score)
    m = re.search(
        r'<script type="application/json" id="check-data">(.*?)</script>', page.read_text(), re.S
    )
    if not m:
        sys.exit("The rater page holds no check data. Stopping.")
    data = json.loads(m.group(1))
    return {
        "draw": draw,
        "import": imp,
        "score": score,
        "page_record": pr,
        "page_rules": data["rules"],
        "page_howto": data["howto"],
        "page_choices": [c["label"] for c in data["choices"]],
        "breakdown": bd,
        "items": items,
        "key": key,
        "verdicts": verdicts,
    }


def check_counts(key: dict, verdicts: dict, score: dict) -> None:
    """Rater A's verdicts by pair kind must equal score.json's counts (a consistency check of
    the files; the official values are only ever read from score.json)."""
    for kind, est in (("merged", "merge_precision"), ("kept_apart", "missed_merge_rate")):
        got = {"same": 0, "different": 0, "cant_tell": 0}
        for i, k in key.items():
            if k["kind"] == kind:
                got[verdicts[i]] += 1
        want = {c: score[est][c] for c in got}
        require_equal(f"{est} verdict counts", got, want)


def pairs_view(chk: dict, inp: Inputs) -> dict:
    """The 175 pairs with names and contexts through the explorer's filter."""
    bne = load("build_network_explorer")
    authors_of, all_authors, raw_rec = bne.read_authors()
    inp.add(*(ROOT / p for p in raw_rec["files_sha256"]), ROR_DUMP, INSTITUTIONS, OCCURRENCES)
    inp.add(EXPLORER_BUILDER, ROOT / "src/ai_diabetology/network_explorer.py")
    dump = bne.read_dump_csv(ROR_DUMP)
    inst = pd.read_parquet(INSTITUTIONS, columns=["city"])
    places = {ne._place_key(x) for v in dump["places"] for x in str(v).split(";") if x.strip()}
    places |= {ne._place_key(x) for x in inst["city"].dropna().astype(str).unique()}
    places = frozenset(places - {""})
    su = pd.read_parquet(STD_DATA / "std_units.parquet", columns=["unit_id", "std_unit_id"])
    occ = pd.read_parquet(OCCURRENCES, columns=["pmid", "unit_id"]).merge(su, on="unit_id")
    pmids = occ.groupby("std_unit_id")["pmid"].apply(lambda s: sorted({int(x) for x in s}))
    initials_of = read_initials(ROOT / p for p in raw_rec["files_sha256"])
    all_full = frozenset(all_authors.full_names())
    empty = ne.PersonNames(frozenset(), frozenset())
    bd = chk["breakdown"]
    cls = {p["item"]: p["class"] for p in bd["close_pairs"]["pairs"]}
    recount = {x["item"] for x in bd["sensitivity_page_rule"]["items_recounted"]}
    rows, kept_spans, status_n = [], [], {"kept": 0, "edited": 0, "empty": 0, "withheld": 0}
    for i in sorted(chk["items"]):
        it, k = chk["items"][i], chk["key"][i]
        pn = ne.PersonNames.union(
            authors_of.get(p, empty)
            for s in {k["std_unit_a"], k["std_unit_b"]}
            for p in pmids.get(s, [])
        )
        own = {ne.fold_name(it["institution"])}
        if k["institution_id"] in dump.index:
            own |= {
                ne.fold_name(x)
                for x in str(dump.loc[k["institution_id"], "names_all"]).split(";")
                if x.strip()
            }
        own = frozenset(own - {""})
        ini = frozenset().union(
            *(
                initials_of.get(p, frozenset())
                for s in {k["std_unit_a"], k["std_unit_b"]}
                for p in pmids.get(s, [])
            )
        )
        row = {
            "item": i,
            "kind": k["kind"],
            "class": cls.get(i, ""),
            "institution": it["institution"],
            "institution_id": k["institution_id"],
            "std_unit_a": k["std_unit_a"],
            "std_unit_b": k["std_unit_b"],
        }
        for f in ("name_a", "context_a", "name_b", "context_b"):
            t, st, kept = shown_pair_text(it[f], pn, places, own, all_full, ini)
            row[f] = t
            status_n[st] += 1
            kept_spans += [(i, f, s) for s in kept]
            if st in ("edited", "withheld"):
                row.setdefault("text_note", []).append(f"{f.replace('_', ' ')} {st}")
        row["text_note"] = "; ".join(row.get("text_note", []))
        row["verdict"] = chk["verdicts"][i]
        row["jaccard"] = k["jaccard"]
        row["n_publications"] = k["n_publications"]
        row["recounted_under_page_rule"] = i in recount
        rows.append(row)
    if kind_counts(rows) != {
        "merged": chk["draw"]["merged_pairs"],
        "kept_apart": chk["draw"]["close_pairs"],
    }:
        sys.exit("The pairs by kind are not the draw's. Stopping.")
    return {
        "rows": rows,
        "status": status_n,
        "eponyms_kept": len(kept_spans),
        "author_records": raw_rec["records"],
        "all_full": all_full,
        "surnames": all_authors.surnames,
    }


PAIR_TEXTS = ("name_a", "context_a", "name_b", "context_b")


def use_shown_texts(tree, rows: list[dict]):
    """A copy of the score's or breakdown's tree with every pair's names and contexts replaced
    by the texts the record shows (pairs_view), so that record.json holds no text the pages
    withhold. Fault (record v5 review, item 76): the pages withheld an author's initials, but
    record.json kept them in its copies of score.json and breakdown.json."""
    shown = {x["item"]: x for x in rows}

    def walk(o):
        if isinstance(o, list):
            return [walk(v) for v in o]
        if not isinstance(o, dict):
            return o
        out = {k: walk(v) for k, v in o.items()}
        row = shown.get(o.get("item")) if isinstance(o.get("item"), int) else None
        if row is not None:
            for f in PAIR_TEXTS:
                if f in out:
                    out[f] = row[f]
            if "name" in out and out.get("side") in ("a", "b"):
                out["name"] = row[f"name_{out['side']}"]
        return out

    return walk(tree)


def kind_counts(rows: list[dict]) -> dict:
    out = {"merged": 0, "kept_apart": 0}
    for r in rows:
        out[r["kind"]] += 1
    return out


def run_tables(inp: Inputs) -> dict:
    """The four-level table, the close-pairs-merged comparison and the explorer, each checked
    against its manifest."""
    man = jread(UNITS_RUN / "MANIFEST.json")
    cman = jread(CLOSE_RUN / "MANIFEST.json")
    inp.add(UNITS_RUN / "MANIFEST.json", CLOSE_RUN / "MANIFEST.json")
    for run, m, files in (
        (UNITS_RUN, man, ["levels/levels_by_period.csv"]),
        (CLOSE_RUN, cman, ["compare_with_main.csv", "close_merge/summary.json"]),
    ):
        require_equal(f"{rel(run)} rules", m["rules"]["lock_sha256"], jread(LOCK)["sha256"])
        if m.get("uncommitted_code_or_config"):
            sys.exit(f"{rel(run)} ran with uncommitted code. Stopping.")
        for f in files:
            inp.add(run / f)
            require_equal(f"{rel(run / f)} SHA-256", sha(run / f), m["outputs_sha256"][f])
    lv = cread(UNITS_RUN / "levels/levels_by_period.csv")
    lv = lv.loc[lv["family"].isin(["period", "pooled"])]
    cmp_ = cread(CLOSE_RUN / "compare_with_main.csv")
    cm = jread(CLOSE_RUN / "close_merge/summary.json")
    bm, cr = jread(EXPLORER / "build_manifest.json"), jread(EXPLORER / "check_report.json")
    inp.add(
        EXPLORER / "build_manifest.json",
        EXPLORER / "check_report.json",
        EXPLORER / "network_explorer.html",
    )
    require_equal("explorer rules", bm["standardized_units"]["rules_sha256"], jread(LOCK)["sha256"])
    require_equal("explorer unit run", bm["units_run"]["commit"], man["commit"])
    for p in (COMMON_RUN / "MANIFEST.json", NULL_2019 / "MANIFEST.json"):
        inp.add(p)
    return {
        "levels": lv.to_dict("records"),
        "units_run": {
            **{k: man[k] for k in ("created_at", "commit", "script")},
            "null_samples": man["samples"]["null"],
            "m_period": man["settings"]["m_by_family"]["period"],
        },
        "close_run": {k: cman[k] for k in ("created_at", "commit", "meaning")},
        "compare": cmp_.to_dict("records"),
        "close_merge": cm,
        "explorer": {
            "built_at": bm["built_at"],
            "builder_commit": bm["builder_commit"],
            "page": rel(EXPLORER / "network_explorer.html"),
            "unit_views": len(bm["unit_views"]),
            "unit_windows": sorted({v["window"] for v in bm["unit_views"]}),
            "strata": sorted({v["stratum"] for v in bm["unit_views"]}),
            "shown": bm["standardized_units_shown"],
            "author_name_removed": len(bm["unit_texts"]["author_name_removed"]),
            "author_name_removed_ids": sorted(bm["unit_texts"]["author_name_removed"]),
            "check_ok": bool(cr["ok"]),
            "check_problems": cr["n_problems"],
            "pooled": next(
                v
                for v in bm["unit_views"]
                if v["window"].startswith("2016-2025") and v["stratum"] == "All publications"
            ),
        },
    }


# ---------------------------------------------------------------- record assembly


def timeline_events(rv: dict, chk: dict, runs: dict) -> list[tuple[str, str, str | None]]:
    """The unit-standardization events, (ISO time, label, shown time or None), from the files."""
    imp, sc = chk["import"], chk["score"]
    ev = [
        (
            rv["lock_v1"]["frozen_at"],
            "Standardized units: rules S1–S7 version 1 written and frozen (build commit e10141c)",
            None,
        ),
        (
            rv["lock"]["frozen_at"],
            "Standardized units: rules version 1 build reviewed (12 findings, before any rating)",
            "30 Nov 2026, between the version 1 freeze (08:44 CST) and the version 2 freeze (09:34 CST)",
        ),
        (rv["lock"]["frozen_at"], "Standardized units: rules version 2 frozen", None),
        (
            rv["manifest"]["built_at"],
            f"Standardized units: rules version 2 built (commit {rv['manifest']['commit'][:7]})",
            None,
        ),
        (
            chk["draw"]["written_at"],
            "Hand check of the standardized units drawn (175 pairs, seed 20261130)",
            None,
        ),
        (
            PAGE_COMMIT[1],
            "Hand-check page published to rater A",
            f"30 Nov 2026, by 10:04 CST (commit {PAGE_COMMIT[0]}, which added the project-log entry headed 10:20 CST)",
        ),
        (
            runs["units_run"]["created_at"],
            f"Standardized-unit network run (commit {runs['units_run']['commit'][:7]})",
            None,
        ),
        (imp["earliest_last_save"], "Hand check: earliest last-saved answer of rater A", None),
        (imp["last_save"], "Hand check: rating finished (rater A's last save)", None),
        (sc["scored_at"], "Hand check imported and scored, once", None),
        (runs["close_run"]["created_at"], "Close-pairs-merged sensitivity run", None),
        (chk["breakdown"]["written_at"], "Hand-check breakdown, revision 2, written", None),
    ]
    ev.sort(key=lambda e: datetime.fromisoformat(e[0].replace("Z", "+00:00")))
    return ev


def git_out(*a: str) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(ROOT), *a], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ""


def check_page_commit() -> None:
    """The commit that added the page's log entry, and its time, are the ones the record shows."""
    added = git_out("log", "--format=%h %cI", "-S", PAGE_LOG_HEADING, "--", rel(TASKS)).splitlines()
    if not added:
        sys.exit("No commit adds the project-log entry of the page's publication. Stopping.")
    h, t = added[-1].split()
    when = datetime.fromisoformat(t).astimezone(UTC).isoformat()
    if not PAGE_COMMIT[0].startswith(h[:7]) or when != PAGE_COMMIT[1]:
        sys.exit(f"The page's log entry was added by {h} at {when}, not {PAGE_COMMIT}. Stopping.")


def deviation_v5() -> dict:
    if not log_entry_holds(TASKS.read_text(), *LEVELS_LOG):
        sys.exit(f"The {LEVELS_ENTRY} entry no longer holds the unit-level deviation. Stopping.")
    return {
        "step": "A (network levels)",
        "plan": "Collaboration analyzed at the institution level, under the protocol accepted on the lean path before any institution-level result (28 Nov).",
        "done": "A second, co-primary level was added on 30 Nov 2026, after the institution-level stage had run: standardized units, under rules S1–S7 frozen before any unit-level network; institution × domain is reported as a sensitivity analysis.",
        "reason": f"The first author's decision ({DECISION_ENTRY}; the not-prespecified wording is in the 10:20 CST entry); the unit level is not called prespecified.",
        "when": "2026-11-30",
    }


def log_entry_holds(text: str, start: str, words: str) -> bool:
    entries = [ln for ln in text.splitlines() if ln.startswith(start)]
    return len(entries) == 1 and words in " ".join(entries[0].split())


def first_entry_time(text: str, date: str, words: str) -> str:
    """The heading time ("08:50 CST") of the first project-log entry of `date` holding `words`."""
    for ln in text.splitlines():
        m = re.match(rf"- {date} \((\d\d:\d\d CST)\)", ln)
        if m and words in " ".join(ln.split()):
            return m.group(1)
    return ""


def check_decision_time(text: str) -> None:
    """The decision is dated by the first entry that records it, not by a later one."""
    for d in DECISIONS_V5:
        first = first_entry_time(text, d["date"], LEVELS_WORDS)
        if d["time"] != first:
            sys.exit(
                f"The decision is dated {d['time']}, but the project log first records it at {first or 'no entry'}. Stopping."
            )


def quantified(rv: dict, chk: dict, runs: dict) -> list[dict]:
    """The section's results for the summary's list, each with its source file."""
    s, sc, bd = rv["summary"], chk["score"], chk["breakdown"]
    sumf, scf, bdf = rel(STD_OUT / "summary.json"), rel(CHECK / "score.json"), rel(BREAKDOWN)
    lvf, cmpf = (
        rel(UNITS_RUN / "levels/levels_by_period.csv"),
        rel(CLOSE_RUN / "compare_with_main.csv"),
    )
    occ = s["network_series_occurrences"]
    mp, mm, sens = sc["merge_precision"], sc["missed_merge_rate"], bd["sensitivity_page_rule"]
    rows = [
        (
            "Node units standardized (S1–S7)",
            n_(s["units"]["nodes_standardized"]),
            f"{n_(s['standardized_units']['total'])} standardized units at {n_(s['standardized_units']['institutions'])} institutions",
            "",
            sumf,
        ),
        (
            "Network-series unit occurrences that are nodes",
            n_(occ["total"]),
            f"{n_(occ['nodes'])} ({p1(occ['nodes_share'])})",
            "",
            sumf,
        ),
        (
            "Unit occurrences without an identified institution (S1)",
            n_(occ["total"]),
            f"{n_(occ['no_institution_S1'])} ({p1(occ['no_institution_share'])})",
            "",
            sumf,
        ),
        (
            "Unit occurrences naming no unit, V23 (S6)",
            n_(occ["total"]),
            f"{n_(occ['unit_not_specified_V23_S6'])} ({p1(occ['unit_not_specified_share'])})",
            "",
            sumf,
        ),
        (
            "Merge precision: merged pairs judged Same, of those judged",
            n_(mp["judged"]),
            f"{mp['same']} ({p2(mp['share_same'])}); {p1(mp['share_same_counting_cant_tell_as_not_same'])} if Can't tell counts as not same",
            ci2(mp["wilson95"]),
            scf,
        ),
        (
            "Merge precision over all standardized units with two or more members (publication-weighted)",
            n_(chk["draw"]["eligible"]["merged"]["multi_member_standardized_units"]),
            p2(sc["merge_precision_all_multi_member"]["estimate"]),
            ci2(sc["merge_precision_all_multi_member"]["wilson95_carried"]),
            scf,
        ),
        (
            "Missed-merge rate: close kept-apart pairs judged Same, of those judged",
            n_(mm["judged"]),
            f"{mm['same']} ({p2(mm['share_same'])}); {p1(mm['share_same_counting_cant_tell_as_not_same'])} if Can't tell counts as not same",
            ci2(mm["wilson95"]),
            scf,
        ),
        (
            "Missed-merge rate, sensitivity reading under the page's rule (not the official score)",
            n_(sens["judged"]),
            f"{sens['same']} ({p2(sens['share_same'])})",
            ci2(sens["wilson95"]),
            bdf,
        ),
    ]
    for r in runs["levels"]:
        if r["level"] == "standardized_units" and r["family"] == "period":
            rows.append(
                (
                    f"Standardized units, largest-component share, {window(r['window'])}",
                    n_(r["n_nodes"]) + " nodes",
                    f"{p1(r['lcc_share'])}; null mean {p1(r['lcc_share_null_mean'])}, {r['lcc_share_position']} the null band",
                    f"null band {p1(r['lcc_share_band_lo'])}–{p1(r['lcc_share_band_hi'])}",
                    lvf,
                )
            )
    c = compare_index(runs["compare"])
    ch = ("equal_size_change", "period", "2016-2019 to 2025-2025", "", "lcc_share")
    for col, label in (("main", "main"), ("close_merged", "close pairs merged")):
        rows.append(
            (
                f"Standardized units, change in equal-size largest-component share, 2016–2019 to 2025 ({label})",
                "1,000 draws",
                f"{float(c[ch + ('mean_difference',)][col]):+.3f}",
                f"{float(c[ch + ('p2_5',)][col]):+.3f} to {float(c[ch + ('p97_5',)][col]):+.3f}",
                cmpf,
            )
        )
    pooled = ("network", "pooled", "2016-2025", "", "lcc_share", "observed")
    rows.append(
        (
            "Standardized units, pooled 2016–2025 largest-component share, main and close pairs merged",
            n_(c[("network", "pooled", "2016-2025", "", "n_nodes", "observed")]["main"]) + " nodes",
            f"{p1(c[pooled]['main'])} and {p1(c[pooled]['close_merged'])}",
            "",
            cmpf,
        )
    )
    return [
        {"step": STEP, "measure": m, "n": n, "value": v, "ci95": ci, "source": src, "section": SID}
        for m, n, v, ci, src in rows
    ]


def compare_index(rows: list[dict]) -> dict:
    return {
        (r["section"], r["family"], r["window"], r["stratum"], r["metric"], r["statistic"]): r
        for r in rows
    }


def status_line_v5(v3, v: dict) -> str:
    sc = v["checks"].get("score_view")
    return (
        "Version 5 adds the standardized units (the rules S1–S7, the hand check of the "
        "standardization with every pair, the close-pairs-merged sensitivity and the four-level "
        "table, under Standardized units, with the timeline events, the decision and the "
        "deviation that go with them) to version 4, which added the scored checks of the "
        "institution, country and funder labels to version 3. "
        + (v3.score_status(sc) + " " if sc else "")
        + "The institution-level and standardized-unit analyses have run; of their results this "
        "version shows only the four-level table and the close-pairs-merged sensitivity. As "
        "everywhere in this record, these are results, not conclusions, until the re-run is "
        "complete."
    )


def extend(r: dict, csvs: dict, preview: bool, rec) -> None:
    """Version 5: the standardized units. `rec` carries git_state, central and CENTRAL from
    l7_gold_record.py. Runs after version 3's extend (r["v3"] and its pages exist)."""
    v3 = load("l7_record_v3")
    v = r["v3"]
    inp = Inputs()
    rv = rules_view(inp)
    chk = check_view(inp)
    pv = pairs_view(chk, inp)
    runs = run_tables(inp)
    check_page_commit()
    ev = timeline_events(rv, chk, runs)
    # names: no text from the rules or breakdown files may hold a cohort author's full name
    cfg = rv["cfg"]
    changes = [
        withhold_author_tags(" ".join(x.split()), pv["surnames"]) for x in cfg["changes_from_v1"]
    ]
    texts = changes + [cfg["rules"][k]["text"] for k in cfg["rules"]] + free_texts(chk["breakdown"])
    for t in texts:
        hit = free_text_names(t, pv["all_full"])
        if hit:
            sys.exit(
                f"A text of the rules or breakdown holds a cohort author's name ({len(hit)} spans). Stopping."
            )
    r["v5"] = {
        "rules": {k: rv[k] for k in ("lock", "lock_file_sha256", "lock_v1", "manifest", "summary")},
        "rules_text": {k: " ".join(cfg["rules"][k]["text"].split()) for k in cfg["rules"]},
        "changes_from_v1": changes,
        "findings_sentence": findings_sentence(cfg),
        "supersedes": cfg["supersedes"],
        "check_cfg": {
            k: " ".join(str(cfg["check"][k]).split())
            if isinstance(cfg["check"][k], str)
            else cfg["check"][k]
            for k in cfg["check"]
        },
        "summary_v1": {
            "standardized_units": rv["summary_v1"]["standardized_units"]["total"],
            "with_two_or_more_units": rv["summary_v1"]["standardized_units"][
                "with_two_or_more_units"
            ],
            "publications_with_two_or_more": rv["summary_v1"]["network_series_publications"][
                "with_two_or_more_standardized_units"
            ],
        },
        "draw": chk["draw"],
        "import": chk["import"],
        "score": use_shown_texts(chk["score"], pv["rows"]),
        "page_rules": chk["page_rules"],
        "page_howto": chk["page_howto"],
        "page_choices": chk["page_choices"],
        "breakdown": {
            k: use_shown_texts(chk["breakdown"][k], pv["rows"])
            for k in (
                "written_at",
                "revision",
                "close_pairs",
                "sensitivity_page_rule",
                "merged_judged_different_or_cant_tell",
                "population_estimate",
                "s2_faults",
                "explorer_author_name_cases",
            )
        },
        "pairs": pv["rows"],
        "author_cases_in_explorer": author_cases_in_explorer(chk["breakdown"], runs),
        "explorer_removed_note": explorer_removed_note(chk["breakdown"], runs),
        "pair_text_status": pv["status"],
        "eponyms_kept": pv["eponyms_kept"],
        "author_records": pv["author_records"],
        "runs": runs,
        "timeline": [(rec.central(ts), label, shown) for ts, label, shown in ev],
    }
    # the rules file and the lock name the first author by his first name; record.json names
    # people by role (as version 3's results)
    r["v5"] = v3.scrub_tree(r["v5"])
    # the record's timeline, in date order after the events of earlier versions
    r["timeline"] = r["timeline"] + [(label, shown or rec.central(ts)) for ts, label, shown in ev]
    # summary lists: the section's results, the decision and the deviation
    v["quantified"] = v["quantified"] + quantified(rv, chk, runs)
    check_decision_time(TASKS.read_text())
    v["decisions"] = v["decisions"] + v3.decision_rows(DECISIONS_V5, v3.decision_sources())
    if [x["date"] for x in v["decisions"]] != sorted(x["date"] for x in v["decisions"]):
        sys.exit("The decisions are not in date order. Stopping.")
    if not log_entry_holds(TASKS.read_text(), *OFFICIAL_LOG):
        sys.exit("The 14:05 CST entry no longer states the official score. Stopping.")
    v["deviations"] = v["deviations"] + [deviation_v5()]
    # pages and navigation: the section on its own page, after the analysis protocol
    pages, nav = r["pages_nav"]
    pages = dict(pages)
    combined = list(pages["gold_standard_record.html"][1])
    combined.insert(combined.index(NAV_AFTER) + 1, SID)
    pages["gold_standard_record.html"] = (pages["gold_standard_record.html"][0], combined)
    pages[PAGE] = (PAGE_TITLE, [SID])
    nav = list(nav)
    nav.insert([s for s, _, _ in nav].index(NAV_AFTER) + 1, (SID, NAV_LABEL, PAGE))
    r["pages_nav"] = (pages, nav)
    r["cross_page_links"] = True  # standalone pages link a section on another page by its page
    when = datetime.now(UTC).astimezone(rec.CENTRAL).strftime("%-d %B %Y")
    r["version_line"] = (
        f"Version {r['version']} · {when} · labels built; checks scored; standardized units "
        "built and hand-checked; four-level table shown" + (" · preview" if preview else "")
    )
    r["status_note"] = status_line_v5(v3, v)
    for p in [*inp.files, "scripts/revision/l7_record_v5.py"]:
        r["inputs"].setdefault(p, {"sha256": sha(ROOT / p), "git": rec.git_state(p)})
    csvs["data/quantified_results.csv"] = (
        pd.DataFrame(v["quantified"]),
        csvs["data/quantified_results.csv"][1],
    )
    csvs["data/decisions.csv"] = (pd.DataFrame(v["decisions"]), csvs["data/decisions.csv"][1])
    csvs["data/plan_deviations.csv"] = (
        pd.DataFrame(v["deviations"]),
        csvs["data/plan_deviations.csv"][1],
    )
    csvs["data/std_units_hand_check.csv"] = (
        pd.DataFrame(pv["rows"]),
        "The 175 pairs of the standardized-unit hand check: kind, class, names and contexts as shown, rater A's verdict",
    )
    csvs["data/std_units_levels.csv"] = (
        pd.DataFrame(level_rows(runs)),
        "The four-level table by period: nodes, largest-component share, transitivity, null positions",
    )
    csvs["data/std_units_close_merged.csv"] = (
        pd.DataFrame(close_rows(runs)),
        "Close pairs merged: the standardized-unit network by period, main and variant",
    )


def findings_sentence(cfg: dict) -> str:
    """How many findings the review of rules version 1 made (supersedes.why, "findings 1-N")
    and which of them the changes cite. Fault (record v5 review): the record said "12 faults"
    while the file's changes cite findings 1-11 only."""
    m = re.search(r"findings 1-(\d+)", " ".join(str(cfg["supersedes"]["why"]).split()))
    if not m:
        sys.exit("The rules file no longer states the review's findings. Stopping.")
    total = int(m.group(1))
    cited: set[int] = set()
    for t in cfg["changes_from_v1"]:
        for grp in re.findall(r"\(findings? ([\d, ]+)\)", t):
            cited |= {int(n) for n in re.findall(r"\d+", grp)}
    missing = [n for n in range(1, total + 1) if n not in cited]
    if cited - set(range(1, total + 1)):
        sys.exit("The rules file's changes cite a finding the review did not make. Stopping.")
    if not missing:
        return f"The review made {total} findings; the file's changes cite all of them."
    span = f"1–{total - 1}" if missing == [total] else ", ".join(str(n) for n in sorted(cited))
    miss = " and ".join(str(n) for n in missing)
    one = len(missing) == 1
    return (
        f"The review made {total} findings; the file's changes cite findings {span} "
        f"(finding{'' if one else 's'} {miss} {'has' if one else 'have'} no separate entry)."
    )


def author_case_ids(bd: dict) -> set[str]:
    """The standardized units whose name rule S2 took from an author's name (the breakdown)."""
    return {
        e["std_unit_id"]
        for e in bd["explorer_author_name_cases"]["units"]
        if "author's name" in e["what"]
    }


def explorer_removed_note(bd: dict, runs: dict) -> str:
    """What the explorer's units shown with an author's name removed are, beyond the
    author-name units listed in the record. Fault (record v5 review): the record said 17 such
    units a few lines after 15, without saying what the other 2 were."""
    ids = author_case_ids(bd)
    removed = set(runs["explorer"]["author_name_removed_ids"])
    more = sorted(removed - ids)
    listed = len(ids & removed)
    if not more:
        return f"(the {listed} listed above)"
    return (
        f"(the {listed} listed above and {len(more)} more found by the explorer's own filter, "
        + (" and ".join(more) if len(more) <= 2 else ", ".join(more[:-1]) + " and " + more[-1])
        + ")"
    )


def author_cases_in_explorer(bd: dict, runs: dict) -> str:
    """Whether the explorer shows every author-name unit with the name removed (its build
    manifest lists the units it removed an author's name from)."""
    ids = author_case_ids(bd)
    removed = set(runs["explorer"]["author_name_removed_ids"])
    missing = sorted(ids - removed)
    if missing:
        return f"The explorer's build manifest does not list {len(missing)} of the {len(ids)} author-name units as edited: {', '.join(missing)}."
    return f"The explorer shows all {len(ids)} author-name units with the name removed (its build manifest lists them)."


def free_texts(bd: dict) -> list[str]:
    out = [bd["sensitivity_page_rule"]["rule_applied"], bd["close_pairs"]["class_a_note"]]
    out += [x[k] for x in bd["merged_judged_different_or_cant_tell"] for k in ("shows", "rule")]
    out += [x["detail"] for x in bd["s2_faults"]["by_reading"]]
    out += [x.get("reading", "") for x in bd["s2_faults"]["detected"]]
    out += bd["population_estimate"]["caveats"]
    return [t for t in out if t]


def level_label(label: str) -> str:
    """The run's level label as the record's prose and the manuscript's terms write it. Fault
    (record v5 review): the four-level table said "Institution x domain" with an ASCII x."""
    return re.sub(r"(?<=\w) x (?=\w)", " × ", str(label))


def level_rows(runs: dict) -> list[dict]:
    order = {k: i for i, k in enumerate(LEVEL_ORDER)}
    rows = sorted(
        runs["levels"],
        key=lambda r: (r["family"] != "period", r["start_year"], order[r["level"]]),
    )
    out = []
    for r in rows:
        null = r["null_computed"] == "True"
        out.append(
            {
                "window": window(r["window"]),
                "level": level_label(r["level_label"]),
                "source": r["source"],
                "publications": int(r["n_rows"]),
                "nodes": int(r["n_nodes"]),
                "lcc_share": float(r["lcc_share"]),
                "lcc_null_mean": float(r["lcc_share_null_mean"]) if null else None,
                "lcc_null_band": f"{p1(r['lcc_share_band_lo'])}–{p1(r['lcc_share_band_hi'])}"
                if null
                else "",
                "lcc_position": r["lcc_share_position"],
                "transitivity": float(r["transitivity"]),
                "transitivity_position": r["transitivity_position"],
            }
        )
    return out


def close_rows(runs: dict) -> list[dict]:
    c = compare_index(runs["compare"])
    out = []
    for w in ("2016-2019", "2020-2021", "2022-2023", "2024-2024", "2025-2025", "2016-2025"):
        fam = "pooled" if w == "2016-2025" else "period"

        def g(sec, metric, stat, col, w=w, fam=fam):
            x = c.get((sec, fam, w, "", metric, stat))
            return None if x is None else x[col]

        row = {"window": window(w)}
        for col in ("main", "close_merged"):
            row[f"nodes_{col}"] = int(float(g("network", "n_nodes", "observed", col)))
            row[f"lcc_share_{col}"] = float(g("network", "lcc_share", "observed", col))
            row[f"transitivity_{col}"] = float(g("network", "transitivity", "observed", col))
            row[f"lcc_null_position_{col}"] = g("null", "lcc_share", "position", col) or ""
            es = g("equal_size", "lcc_share", "mean", col)
            row[f"equal_size_lcc_{col}"] = float(es) if es not in (None, "") else None
        out.append(row)
    return out


# ---------------------------------------------------------------- the section


def section(h, r: dict) -> str:
    E = h.E
    x = r["v5"]
    s = x["rules"]["summary"]
    u, sd, occ, nsp, d2 = (
        s["units"],
        s["standardized_units"],
        s["network_series_occurrences"],
        s["network_series_publications"],
        s["v2_details"],
    )
    sc, bd, draw = x["score"], x["breakdown"], x["draw"]
    mp, mm = sc["merge_precision"], sc["missed_merge_rate"]
    sens = bd["sensitivity_page_rule"]
    lock, man = x["rules"]["lock"], x["rules"]["manifest"]
    cards = [
        (
            "Standardized units",
            n_(sd["total"]),
            f"from {n_(u['nodes_standardized'])} node units at {n_(sd['institutions'])} institutions",
        ),
        (
            "Merge precision",
            p2(mp["share_same"]),
            f"{mp['same']} of {mp['judged']} judged merged pairs Same; 95% CI {ci2(mp['wilson95'])}",
        ),
        (
            "Missed-merge rate",
            p2(mm["share_same"]),
            f"{mm['same']} of {mm['judged']} judged close kept-apart pairs Same; 95% CI {ci2(mm['wilson95'])}",
        ),
        (
            "Unit occurrences as nodes",
            p1(occ["nodes_share"]),
            f"{n_(occ['nodes'])} of {n_(occ['total'])} on network-series publications",
        ),
    ]
    card_html = "".join(
        f'<div class="card"><span class="kicker">{E(k)}</span><span class="big">{E(v)}</span><span class="small">{E(t)}</span></div>'
        for k, v, t in cards
    )
    gloss = {
        "S1": f"Only units of one institution (one ROR record or one local identifier) are compared. {n_(u['no_institution_S1'])} units have no identified institution and are not nodes ({p1(occ['no_institution_share'])} of network-series unit occurrences).",
        "S2": f"The unit's name is the first named unit in its affiliation, skipping the institution's own name and the address; the most specific unit is kept. Fixed details: a name holding commas runs on to its 'and' segment ({n_(d2['name_continued_over_commas'])} units); a school, faculty, college or hospital gives way to a department, division, laboratory, unit or section named after it ({n_(d2['moved_to_most_specific'])}); a hospital, clinic or campus in the same affiliation is the unit's site ({n_(d2['with_a_site'])} units name one).",
        "S3": f"Two names are compared after ignoring case, punctuation, accents, the words the, of, and, for, in, at and &, word order, a parenthesized acronym and British spellings, with common abbreviations written out. The institution's own name at the start or end of a unit name is removed first ({n_(d2['institution_name_removed_from_unit_name_S3_step0'])} units); an acronym used alone joins the one name that carries it ({n_(u['joined_by_acronym_alone'])} units).",
        "S4": f"Units of one institution with the same normalized name are one standardized unit, except at different named sites: a name found at two or more sites is one standardized unit per site, plus one for its units that name no site ({n_(d2['site_split']['unit_keys_split_by_site'])} names at {n_(d2['site_split']['institutions'])} institutions split into {n_(d2['site_split']['standardized_units_from_them'])} standardized units).",
        "S5": f"A standardized unit's domain is its members' most common domain. {n_(sd['members_with_more_than_one_domain_S5'])} standardized units have members in more than one domain.",
        "S6": f"Units that name no department (domain V23, unit not specified) are not nodes: {n_(u['unit_not_specified_V23_S6'])} units with an institution ({n_(u['no_institution_and_V23'])} more, without one, are counted under S1), {p1(occ['unit_not_specified_share'])} of network-series unit occurrences.",
        "S7": "A standardized unit is shown by its members' most frequent spelling, weighted by publications; one that names only its institution is shown by the institution's name.",
    }
    rule_rows = [
        [f'<span class="code">{E(k)}</span>', h.txt(gloss[k]), h.txt(t)]
        for k, t in x["rules_text"].items()
    ]
    sup = x["supersedes"]
    ch_items = "".join(f"<li>{E(t)}</li>" for t in x["changes_from_v1"])
    v1 = x["summary_v1"]
    v1_rows = [
        [E("Standardized units"), E(n_(v1["standardized_units"])), E(n_(sd["total"]))],
        [
            E("Standardized units with two or more member units"),
            E(n_(v1["with_two_or_more_units"])),
            E(n_(sd["with_two_or_more_units"])),
        ],
        [
            E("Network-series publications with two or more standardized units"),
            E(n_(v1["publications_with_two_or_more"])),
            E(n_(nsp["with_two_or_more_standardized_units"])),
        ],
    ]
    count_rows = [
        ("Units (cleaned labeling units)", u["total"]),
        ("Without an identified institution (S1)", u["no_institution_S1"]),
        ("Naming no unit, V23 (S6)", u["unit_not_specified_V23_S6"]),
        ("Node units", u["nodes_standardized"]),
        ("Standardized units", sd["total"]),
        ("  with two or more member units", sd["with_two_or_more_units"]),
        ("  with two or more written names", sd["with_two_or_more_distinct_names"]),
        ("  naming only the institution", sd["institution_itself"]),
        ("  with a named unit", sd["named"]),
        ("  domain unresolved", sd["domain_unresolved"]),
        (
            "  with a ROR record / a local identifier",
            f"{n_(sd['by_id_kind']['ror'])} / {n_(sd['by_id_kind']['local'])}",
        ),
        ("Institutions", sd["institutions"]),
        (
            "Standardized units per institution: median, 90th percentile, maximum",
            f"{sd['per_institution']['median']:g}, {sd['per_institution']['p90']:g}, {sd['per_institution']['max']:g}",
        ),
        ("Network-series publications with a unit", nsp["with_a_unit"]),
        ("  with a node unit", nsp["with_a_node_unit"]),
        ("  with two or more standardized units", nsp["with_two_or_more_standardized_units"]),
        ("Network-series unit occurrences (distinct publication and unit)", occ["total"]),
        ("  that are nodes", f"{n_(occ['nodes'])} ({p1(occ['nodes_share'])})"),
    ]
    count_html = h.table(
        "t-su-counts",
        ["Item", "Count"],
        [[E(k), E(n_(v) if isinstance(v, int) else str(v))] for k, v in count_rows],
        num={1},
    )
    el = draw["eligible"]
    cc = x["check_cfg"]
    design_rows = [
        [
            E(
                "Standardized units with two or more members (nodes, named, with network-series publications)"
            ),
            E(n_(el["merged"]["multi_member_standardized_units"])),
        ],
        [
            E("  whose members all look alike on the page (counted as right, not drawn)"),
            E(
                f"{n_(el['merged']['members_all_alike'])} ({n_(el['merged']['members_all_alike_publications'])} publications)"
            ),
        ],
        [
            E("  whose members differ (the frame of the merged pairs)"),
            E(
                f"{n_(el['merged']['members_differ'])} ({n_(el['merged']['members_differ_publications'])} publications)"
            ),
        ],
        [E("Merged pairs drawn"), E(n_(draw["merged_pairs"]))],
        [
            E(
                "Close pairs kept apart (one institution and domain, token Jaccard of unit keys ≥ 0.5)"
            ),
            E(f"{n_(el['close_pairs'])} at {n_(el['close_pair_institutions'])} institutions"),
        ],
        [
            E("Close pairs drawn"),
            E(
                f"{n_(draw['close_pairs'])} ({n_(el['close_pairs_from_distinct_institutions'])} from distinct institutions; {n_(el['close_pairs_at_a_site_split_key'])} at a key split by site)"
            ),
        ],
        [E("Seed"), E(str(draw["seed"]))],
    ]
    page_rules = "".join(
        f"<li>{'<b>' + E(rr['term']) + '</b> = ' if rr['term'] else ''}{E(rr['text'])}</li>"
        for rr in x["page_rules"]
    )
    howto = "".join(f"<li>{E(t)}</li>" for t in x["page_howto"])
    imp = x["import"]
    off_rows = []
    for est, name in (
        ("merge_precision", "Merge precision (merged pairs)"),
        ("missed_merge_rate", "Missed-merge rate (close pairs kept apart)"),
    ):
        e = sc[est]
        off_rows.append(
            [
                h.txt(name),
                E(n_(e["pairs"])),
                E(n_(e["same"])),
                E(n_(e["different"])),
                E(n_(e["cant_tell"])),
                E(f"{e['same']} of {e['judged']}"),
                E(p2(e["share_same"])),
                E(ci2(e["wilson95"])),
                E(p1(e["share_same_counting_cant_tell_as_not_same"])),
            ]
        )
    defs = "".join(
        f"<li><b>{E(k.replace('_', ' '))}</b>: {E(sc[k]['definition'])}</li>"
        for k in ("merge_precision", "merge_precision_all_multi_member", "missed_merge_rate")
    )
    allm = sc["merge_precision_all_multi_member"]
    cp = bd["close_pairs"]
    cls_rows = [
        [
            E(f"({k}) {cp['classes'][k]}"),
            E(n_(b["pairs"])),
            E(n_(b["same"])),
            E(n_(b["different"])),
            E(n_(b["cant_tell"])),
            E(p2(b["share_same"])),
            E(ci2(b["wilson95"])),
        ]
        for k, b in cp["by_class"].items()
    ]
    t = cp["total"]
    cls_rows.append(
        [
            E("All close pairs"),
            E(n_(t["pairs"])),
            E(n_(t["same"])),
            E(n_(t["different"])),
            E(n_(t["cant_tell"])),
            E(p2(t["share_same"])),
            E(ci2(t["wilson95"])),
        ]
    )
    tests = "".join(f"<li><b>({E(k)})</b> {E(v)}</li>" for k, v in cp["class_tests"].items())
    pairs = {p["item"]: p for p in x["pairs"]}

    def pair_cell(p: dict, side: str) -> str:
        return (
            "<!--t-->"
            + E(p[f"name_{side}"] or "–")
            + f'<span class="dom">{E(p[f"context_{side}"] or "–")}</span>'
        )

    rec_rows = [
        [
            E(str(i["item"])),
            E(cp_class(pairs, i["item"])),
            pair_cell(pairs[i["item"]], "a"),
            pair_cell(pairs[i["item"]], "b"),
        ]
        for i in sens["items_recounted"]
    ]
    not_rec = "".join(
        f"<li>Item {E(str(i['item']))}: {E(i['why'])}.</li>"
        for i in sens["same_pairs_in_class_a_not_recounted"]
    )
    mg_rows = [
        [
            E(str(m["item"])),
            E(VERDICT[m["verdict"]]),
            pair_cell(pairs[m["item"]], "a"),
            pair_cell(pairs[m["item"]], "b"),
            E(
                f"{m['member_units']} members, {m['written_names']} written name{'s' if m['written_names'] != 1 else ''}"
            ),
            E(", ".join(m["flags"])),
            h.txt(m["shows"]),
            h.txt(m["rule"]),
        ]
        for m in bd["merged_judged_different_or_cant_tell"]
    ]
    s2 = bd["s2_faults"]
    det = "".join(
        f"<li>Item {E(str(d['item']))} ({E(d['kind'].replace('_', ' '))}, side {E(d['side'])}): {E(d['fault'])}: ‘{E(pairs_name(pairs, d))}’. {E(reading_text(d))}</li>"
        for d in s2["detected"]
    )
    read = "".join(
        f"<li>Item{'s' if len(d['items']) > 1 else ''} {E(', '.join(str(i) for i in d['items']))}: {E(d['fault'])}. {E(d['detail'])}.</li>"
        for d in s2["by_reading"]
    )
    ex = bd["explorer_author_name_cases"]
    ex_rows = [
        [
            f"<code>{E(e['std_unit_id'])}</code>",
            h.txt(e["what"]),
            h.txt(e["institution"]),
            E(n_(e["n_publications"])),
            E("yes" if e["in_hand_check"] else "no"),
        ]
        for e in ex["units"]
    ]
    pe = bd["population_estimate"]
    cav = "".join(f"<li>{E(c)}</li>" for c in pe["caveats"])
    all_rows, cls_of = [], []
    for p in x["pairs"]:
        disagrees = (p["kind"] == "merged") != (p["verdict"] == "same")
        cls_of.append("diff" if disagrees else "")
        tags = []
        if p["recounted_under_page_rule"]:
            tags.append('<span class="tag">page-rule reading: Different</span>')
        if p["text_note"]:
            tags.append(f'<span class="tag">{E(p["text_note"])}</span>')
        all_rows.append(
            [
                E(str(p["item"])),
                E(KIND[p["kind"]]),
                E(p["class"]),
                h.txt(p["institution"]),
                pair_cell(p, "a"),
                pair_cell(p, "b"),
                E(VERDICT[p["verdict"]]) + "".join(tags),
                E(f"{float(p['jaccard']):.2f}"),
            ]
        )
    st = x["pair_text_status"]
    runs = x["runs"]
    cm = runs["close_merge"]
    chn = cm["chaining"]
    lv = level_rows(runs)
    lv_rows = [
        [
            E(row["window"]),
            E(row["level"]),
            E(n_(row["publications"])),
            E(n_(row["nodes"])),
            E(p1(row["lcc_share"])),
            E(
                f"{p1(row['lcc_null_mean'])} ({row['lcc_null_band']})"
                if row["lcc_null_mean"] is not None
                else "not computed"
            ),
            E(row["lcc_position"]),
            E(f"{row['transitivity']:.3f}"),
            E(row["transitivity_position"]),
        ]
        for row in lv
    ]
    order_sentence = level_order_sentence(lv)
    null_sentence = unit_null_sentence(lv)
    cr = close_rows(runs)
    cr_rows = [
        [
            E(row["window"]),
            E(f"{n_(row['nodes_main'])} → {n_(row['nodes_close_merged'])}"),
            E(f"{p1(row['lcc_share_main'])} → {p1(row['lcc_share_close_merged'])}"),
            E(
                f"{row['lcc_null_position_main']} / {row['lcc_null_position_close_merged']}"
                if row["lcc_null_position_main"]
                else "not computed"
            ),
            E(f"{row['transitivity_main']:.3f} → {row['transitivity_close_merged']:.3f}"),
            E(
                f"{p1(row['equal_size_lcc_main'])} → {p1(row['equal_size_lcc_close_merged'])}"
                if row["equal_size_lcc_main"] is not None
                else ""
            ),
        ]
        for row in cr
    ]
    c = compare_index(runs["compare"])
    chg = ("equal_size_change", "period", "2016-2019 to 2025-2025", "", "lcc_share")

    def chg_text(col: str) -> str:
        return f"{float(c[chg + ('mean_difference',)][col]):+.3f} (95% interval {float(c[chg + ('p2_5',)][col]):+.3f} to {float(c[chg + ('p97_5',)][col]):+.3f})"

    fund = "; ".join(
        f"{k}: {p1(c[('funding_size_matched', 'pooled', '2016-2025', k, 'lcc_share', 'mean')]['main'])} → {p1(c[('funding_size_matched', 'pooled', '2016-2025', k, 'lcc_share', 'mean')]['close_merged'])}"
        for k in ("US federal", "non-US or international", "no grant recorded in PubMed")
    )
    within = c[("within_institution", "pooled", "2016-2025", "", "share_ties_within", "observed")]
    sizes = ", ".join(f"{k}: {n_(v)}" for k, v in cm["group_size_counts"].items())
    exp = runs["explorer"]
    pooled = exp["pooled"]
    tl = "".join(
        f"<li><b>{E(label)}</b>: {E(shown or when)}</li>" for when, label, shown in x["timeline"]
    )
    ur = runs["units_run"]
    # fmt: off
    return f"""
<section class="part" id="{SID}">
  <h2>Standardized units</h2>
  <p>On 30 November 2026 the first author decided to report collaboration at two co-primary
  levels: institutions (a ROR record or a local identifier, as before) and standardized units,
  the departments, divisions, centers, institutes and laboratories named in affiliations,
  standardized within each institution by rules S1–S7. Institution × domain is a sensitivity
  analysis. The paper does not call the unit level prespecified: it was added after the
  institution-level stage had run (see Deviations from the plan). The rules were frozen before any
  unit-level network was computed. As everywhere in this record, these are results, not
  conclusions, until the re-run is complete.</p>
  <p>A worked example. In “Division of Endocrinology, Department of Medicine, X University, Boston,
  MA, USA” the unit is “Division of Endocrinology” of X University (rule S2 keeps the most specific
  named unit); “Div. of Endocrinology, X University” is the same standardized unit once
  abbreviations, case and punctuation are set aside (S3, S4). “Department of Ophthalmology” at
  Xinhua Hospital and at Shanghai General Hospital, both of Shanghai Jiao Tong University, stay two
  standardized units, because they are at different named sites (S4).</p>
  <div class="cards">{card_html}</div>
  <h3 id="{SID}-rules">Rules S1–S7 (version 2, frozen)</h3>
  <p>File <code>config/units_std_v2.yaml</code>, frozen {E(h.central(lock["frozen_at"]))} by
  <code>config/units_std_v2.lock.json</code>: the rules file's SHA-256 recorded in the lock is
  <code>{E(lock["sha256"])}</code> (the lock file itself <code>{E(x["rules"]["lock_file_sha256"])}</code>).
  Built {E(h.central(man["built_at"]))} at commit <code>{E(man["commit"])}</code> with no
  uncommitted code (<code>outputs_v2/unit_std/v2/manifest.json</code>; tables
  <code>data/labels_v2/units_std/v2/std_units.parquet</code> and <code>std_unit_table.parquet</code>,
  their SHA-256 checked against that manifest). The agreed text of each rule is quoted as written;
  the gloss says what it does in plain words, with the counts of the build
  (<code>outputs_v2/unit_std/v2/summary.json</code>). Where a rule leaves a detail open, the file
  fixes it; four details read more into the agreed rules than their words (the site in S4, the
  move to the most specific unit, the parent organizations' names and the ROR dump's places as
  address parts) and one line was added to the page's rules. They were marked for the first
  author's confirmation before the page was published; the project-log entry recording the page as
  published (headed 10:20 CST) was committed at 10:04 CST ({PAGE_COMMIT[0]}), and the log does not record
  that confirmation as a separate entry.</p>
  {h.table("t-su-rules", ["Rule", "What it does", "Agreed text"], rule_rows)}
  <h3 id="{SID}-v1">Changes from rules version 1, and why</h3>
  <p>Version 1 (<code>{E(sup["file"])}</code>, lock SHA-256 <code>{E(sup["lock_sha256"])}</code>,
  frozen {E(h.central(x["rules"]["lock_v1"]["frozen_at"]))}, build commit
  <code>{E(sup["build_commit"])}</code>) was reviewed before its check page was published or
  rated. {E(x["findings_sentence"])} Version 2 changes these points, each with a test built from
  its fault (<code>tests/test_unit_std.py</code>). The S1–S7 texts are unchanged. Version 1's
  outputs are kept as its record and are not used. Author names in the file's examples are
  withheld here.</p>
  <ul class="plain">{ch_items}</ul>
  {h.table("t-su-v1", ["Count", "Version 1", "Version 2"], v1_rows, num={1, 2})}
  <h3 id="{SID}-counts">Counts (rules version 2)</h3>
  {count_html}
  <h3 id="{SID}-check">The hand check of the standardization</h3>
  <p><b>Design.</b> One rater (rater A, the first author) judged 175 pairs of unit names, blind to
  whether the rules had merged them. {E(cc["merged_draw"])} {E(cc["close_draw"])} {E(cc["order"])}
  (<code>config/units_std_v2.yaml</code>, check; counts from
  <code>outputs_v2/unit_std/v2/check/draw_manifest.json</code>, written
  {E(h.central(draw["written_at"]))}.)</p>
  {h.table("t-su-design", ["Frame", "Count"], design_rows, num={1})}
  <p><b>The page's instructions to the rater</b>, as written in the page's data
  (<code>outputs_v2/unit_std/v2/check/page/rater_A.html</code>, SHA-256 equal to its page record).
  Choices: {E(", ".join(x["page_choices"]))}. The rules shown:</p>
  <ul class="plain">{page_rules}</ul>
  <p>How to:</p>
  <ul class="plain">{howto}</ul>
  <p>The second line of the rules is the one added to the agreed hand-check rules
  (<code>config/units_std_v2.yaml</code>, check, page_line).</p>
  <p><b>Rating and score.</b> {n_(imp["answered"])} of {n_(imp["n"])} pairs answered, {n_(imp["with_note"])}
  with a note; answers last saved from {E(h.central(imp["earliest_last_save"]))} to
  {E(h.central(imp["last_save"]))}; imported and scored once, {E(h.central(sc["scored_at"]))}
  (<code>scripts/revision/unit_std_check.py</code>; <code>outputs_v2/unit_std/v2/check/import_A.json</code>
  and <code>score.json</code>; answers <code>data/labels_v2/units_std/v2/check_answers_A.csv</code>,
  SHA-256 equal to the import record). Rater A's answers are kept exactly as given; this is the
  official score. The shares are read from the score file; Wilson 95% intervals.</p>
  {h.table("t-su-score", ["Estimand", "Pairs", "Same", "Different", "Can't tell", "Same of judged", "Share", "Wilson 95% CI", "Can't tell as not same"], off_rows, num={1, 2, 3, 4})}
  <p>Publication-weighted over all {n_(el["merged"]["multi_member_standardized_units"])} standardized
  units with two or more members (those whose members all look alike counted as right; they hold
  {p1(allm["share_alike_publications"])} of the publications): {p2(allm["estimate"])} (95% CI
  {ci2(allm["wilson95_carried"])}, the drawn interval carried).</p>
  <ul class="plain">{defs}</ul>
  <p><b>Breakdown</b> (descriptive; <code>outputs_v2/unit_std/v2/check/breakdown_r2/breakdown.json</code>,
  revision 2, written {E(h.central(bd["written_at"]))}. {E(bd["revision"]["first_breakdown"])}
  It re-derives the official score and does not replace it.) The close pairs by what separates
  them; classes come from the unit keys and display names, never from the verdicts:</p>
  <ul class="plain">{tests}</ul>
  {h.table("t-su-classes", ["Class", "Pairs", "Same", "Different", "Can't tell", "Same of judged", "Wilson 95% CI"], cls_rows, num={1, 2, 3, 4})}
  <p>{E(cp["class_a_note"])}</p>
  <p class="note"><b>Sensitivity reading, not the official score.</b> {E(sens["page_rule"])} Rule
  applied: {E(sens["rule_applied"])}. Under it, {len(sens["items_recounted"])} pairs judged Same are
  counted as Different, giving {sens["same"]} of {sens["judged"]} judged Same ({p2(sens["share_same"])};
  Wilson 95% CI {ci2(sens["wilson95"])}; {p1(sens["share_same_counting_cant_tell_as_not_same"])} if
  Can't tell counts as not same). The official missed-merge rate stays {p2(mm["share_same"])}.</p>
  {h.table("t-su-sens", ["Item", "Class", "Unit A (context)", "Unit B (context)"], rec_rows)}
  <p>Pairs of class (a) judged Same and not recounted:</p>
  <ul class="plain">{not_rec}</ul>
  <p><b>Merged pairs judged Different or Can't tell.</b> The flags are computed from the build; the
  notes on what each shows and on the rule behind it are the analyst's reading, not reviewed by a
  second person.</p>
  {h.table("t-su-merged", ["Item", "Verdict", "Unit A (context)", "Unit B (context)", "Standardized unit", "Flags", "What it shows", "Rule"], mg_rows)}
  <p><b>Approximate population estimate.</b> {n_(pe["close_pairs"])} close pairs at
  {n_(pe["close_pair_institutions"])} institutions involve {n_(pe["standardized_units_in_close_pairs"])}
  standardized units ({p2(pe["share_of_frame_in_close_pairs"])} of {n_(pe["standardized_units_in_frame"])};
  {E(pe["frame_note"])}). About {n_(pe["estimated_close_pairs_one_unit"])} of them are one unit
  (the official rate; Wilson interval carried {n_(pe["estimated_close_pairs_one_unit_wilson95_carried"][0])}–{n_(pe["estimated_close_pairs_one_unit_wilson95_carried"][1])});
  {n_(pe["estimated_if_cant_tell_counts_as_not_same"])} if Can't tell counts as not same;
  {n_(pe["estimated_under_sensitivity_reading"])} under the sensitivity reading. A class-weighted
  estimate gives about {n_(pe["class_weighted_estimate"]["point"])} (range
  {n_(pe["class_weighted_estimate"]["range_sum_of_class_wilson_bounds"][0])}–{n_(pe["class_weighted_estimate"]["range_sum_of_class_wilson_bounds"][1])};
  {E(pe["class_weighted_estimate"]["note"])}). Caveats:</p>
  <ul class="plain">{cav}</ul>
  <p><b>Faults of rule S2 seen in the 175 items</b>, for a possible rules version 3 (version 2
  stays frozen and every result above stands on it). Found by detectors
  ({E("; ".join(f"{k.replace('_', ' ')}: {v}" for k, v in s2["detectors"].items()))}):</p>
  <ul class="plain">{det}</ul>
  <p>Found by reading the items (the analyst's reading, not reviewed by a second person):</p>
  <ul class="plain">{read}</ul>
  <p><b>Units whose name rule S2 took from an author's name, and two related cases</b>, found in
  the network explorer's review ({E(ex["source"])}). {E(ex["note"])} They are listed by ID and
  institution only. {E(x["author_cases_in_explorer"])} None was in the hand check.</p>
  {h.table("t-su-authors", ["Standardized unit", "Case", "Institution", "Publications", "In the hand check"], ex_rows, num={3})}
  <h3 id="{SID}-pairs">Every pair of the hand check</h3>
  <p>All 175 pairs in item order, as shown to the rater: the institution, each unit name with the
  rest of its affiliation below it, rater A's verdict, and, from the key read after scoring, the
  pair's kind, its class (close pairs) and the token Jaccard of the two unit keys. Rows where the
  verdict differs from what the rules did (a merged pair not judged Same, or a kept-apart pair
  judged Same) are shaded. For this record every name and context passed the network explorer's
  name filter, with the authors of the two standardized units' publications
  ({n_(x["author_records"])} PubMed records in <code>data/raw</code>, read-only): {n_(st["kept"])}
  texts kept as shown to the rater, {n_(st["edited"])} edited, {n_(st["withheld"])} withheld,
  {n_(st["empty"])} empty (a dash: the affiliation names nothing else); {n_(x["eponyms_kept"])}
  spans that are a cohort author's full name but no author of the pair's publications were kept.
  E-mail addresses are masked.</p>
  {h.table("t-su-pairs", ["Item", "Kind", "Class", "Institution", "Unit A (context)", "Unit B (context)", "Rater A", "Jaccard"], all_rows, filt=True, num={0, 7}, row_class=lambda k: (
            cls_of[k]
        ))}
  <h3 id="{SID}-levels">The four-level table</h3>
  <p>The standardized-unit network, built with the institution level's definitions, windows, seeds
  and methods with only the node set changed (run <code>{E(rel(UNITS_RUN))}</code>,
  {E(h.central(ur["created_at"]))}, commit <code>{E(ur["commit"][:7])}</code>; table
  <code>levels/levels_by_period.csv</code>, SHA-256 checked against the run's manifest). The
  affiliation-text and institution rows of the periods are those of the institution-level run, and
  the pooled affiliation-text row is recomputed in this run (each row's source is in
  <code>data/std_units_levels.csv</code>); affiliation text and institutions keep the units naming
  no unit (V23), while institution × domain and standardized units are built on the same node
  units. The null model is a fixed-margin randomization (curveball) that keeps each publication's
  number of nodes and each node's number of publications, {n_(ur["null_samples"])} samples per
  period; it is not computed for affiliation text or for the pooled window. Equal-size samples
  draw {n_(ur["m_period"])} publications per period. {E(order_sentence)}
  {E(null_sentence)} Rows per level and a common-publication sensitivity are in
  <code>{E(rel(COMMON_RUN))}</code>; a longer null chain for 2019 in <code>{E(rel(NULL_2019))}</code>.</p>
  {h.table("t-su-levels", ["Window", "Level", "Publications", "Nodes", "Largest-component share", "Null mean (95% band)", "Position", "Transitivity", "Position"], lv_rows, num={2, 3, 4, 7})}
  <h3 id="{SID}-close">Sensitivity: close pairs merged</h3>
  <p>The run's own description: {E(runs["close_run"]["meaning"])} (run <code>{E(rel(CLOSE_RUN))}</code>,
  {E(h.central(runs["close_run"]["created_at"]))}, commit <code>{E(runs["close_run"]["commit"][:7])}</code>.)
  Every close pair (one institution and domain, token Jaccard of the unit keys at least
  {cm["jaccard_min"]}) is merged, transitively: {n_(cm["close_pairs"])} pairs at
  {n_(cm["close_pair_institutions"])} institutions (the check's frame of {n_(el["close_pairs"])} at
  {n_(el["close_pair_institutions"])} left out the 100 standardized units drawn as merged pairs) form
  {n_(cm["groups"])} groups; {n_(cm["standardized_units_merged_away"])} standardized units are merged
  away ({n_(cm["node_standardized_units_before"])} → {n_(cm["node_standardized_units_after"])}).
  Group sizes: {E(sizes)}.</p>
  <p>It is an upper bound on merging, not a corrected network. Merging chains:
  {n_(chn["member_pairs_below_jmin"])} of {n_(chn["member_pairs_in_all_groups"])} member pairs
  ({p1(chn["share_member_pairs_below_jmin"])}) have a Jaccard below {cm["jaccard_min"]}, all in the
  {n_(chn["groups_of_three_or_more"])} groups of three or more; {n_(chn["groups_with_a_member_pair_below_jmin"])}
  groups hold such a pair. {n_(chn["close_pairs_jaccard_1_at_two_site_keys"])} close pairs are one
  unit key at two named sites, the case the page told the rater to judge Different, and
  {n_(chn["groups_with_two_or_more_site_keys"])} groups span two or more site keys.</p>
  {h.table("t-su-close", ["Window", "Nodes", "Largest-component share", "Null position (main / merged)", "Transitivity", "Equal-size largest-component share"], cr_rows)}
  <p>Change in the equal-size largest-component share from 2016–2019 to 2025: main {E(chg_text("main"))};
  close pairs merged {E(chg_text("close_merged"))}. Within-institution share of ties, pooled:
  {p1(within["main"])} → {p1(within["close_merged"])}. Pooled funding strata, size-matched
  largest-component share: {E(fund)}. (<code>compare_with_main.csv</code> and
  <code>close_merge/summary.json</code>, SHA-256 checked against the run's manifest.)</p>
  <h3 id="{SID}-explorer">In the network explorer</h3>
  <p>The network explorer (<code>{E(exp["page"])}</code>, built {E(h.central(exp["built_at"]))} at
  commit <code>{E(exp["builder_commit"][:7])}</code>; its checker found {n_(exp["check_problems"])}
  problems) shows the standardized-unit network in its unit view: {n_(exp["unit_views"])} views
  ({len(exp["unit_windows"])} windows, each whole and by funding stratum). The pooled 2016–2025 view
  holds {n_(pooled["n_units"])} standardized units and {n_(pooled["n_ties"])} ties (largest component
  {p1(pooled["lcc_share"])}), the counts of the unit-level run. {n_(exp["shown"]["merged_from_two_or_more_units"])}
  shown units are merged from two or more units and {n_(exp["shown"]["with_two_or_more_written_forms"])}
  list two or more written forms; {n_(exp["author_name_removed"])} are shown with an author's name
  removed {E(x["explorer_removed_note"])}.</p>
  <h3 id="{SID}-timeline">Timeline</h3>
  <ul class="plain">{tl}</ul>
</section>"""
    # fmt: on


def reading_text(d: dict) -> str:
    """A detector hit's reading, as the breakdown gives it ("a fault", or why it is not one)."""
    r = d.get("reading", "")
    if not r:
        return ""
    return "A fault on reading." if r == "a fault" else f"Not a fault on reading: {r}."


def cp_class(pairs: dict, item: int) -> str:
    return pairs[item]["class"]


def pairs_name(pairs: dict, d: dict) -> str:
    """A detected fault's unit name, as the record shows it for that pair."""
    return pairs[d["item"]][f"name_{d['side']}"]


def level_order_sentence(lv: list[dict]) -> str:
    """Whether the largest-component share rises from level to level in every window."""
    by_w: dict[str, dict[str, float]] = {}
    for row in lv:
        by_w.setdefault(row["window"], {})[row["level"]] = row["lcc_share"]
    labels = list(dict.fromkeys(row["level"] for row in lv))
    ordered = all([w[k] for k in labels] == sorted(w[k] for k in labels) for w in by_w.values())
    if ordered:
        return (
            "In every window the largest-component share rises from affiliation text to "
            "standardized units to institution × domain to institutions."
        )
    return "The largest-component share does not rise from level to level in every window."


def unit_null_sentence(lv: list[dict]) -> str:
    """Where the standardized-unit network sits against its null, by period."""
    rows = [x for x in lv if x["level"] == "Standardized units" and x["lcc_null_mean"] is not None]
    lcc = {x["lcc_position"] for x in rows}
    tr: dict[str, list[str]] = {}
    for x in rows:
        tr.setdefault(x["transitivity_position"], []).append(x["window"])
    lcc_t = (
        f"the largest-component share is {lcc.pop()} the null band in every period"
        if len(lcc) == 1
        else "the largest-component share's position against the null differs by period"
    )
    tr_t = "; ".join(f"{k} in {', '.join(v)}" for k, v in tr.items())
    return f"For standardized units, {lcc_t}; transitivity is {tr_t}."


def sections(h, r: dict, parts: dict) -> dict:
    """Version 5's parts: version 4's, with the summary and analysis sentences that version 5
    makes untrue replaced, and the new section. Every part is scanned for personal names and
    home-folder paths."""
    v3 = load("l7_record_v3")
    v = r["v3"]
    parts = dict(parts)
    old, new = h.E(v3.status_line(v)), h.E(r["status_note"])
    if parts["summary"].count(old) != 1:
        sys.exit("The summary no longer holds version 4's status line. Stopping.")
    parts["summary"] = parts["summary"].replace(old, new)
    if parts["analysis"].count(ANALYSIS_OLD) != 1:
        sys.exit("The analysis section no longer holds the sentence version 5 replaces. Stopping.")
    parts["analysis"] = parts["analysis"].replace(ANALYSIS_OLD, ANALYSIS_NEW)
    parts[SID] = section(h, r)
    v3.check_names(parts)
    scan_home_paths(parts)
    return parts
