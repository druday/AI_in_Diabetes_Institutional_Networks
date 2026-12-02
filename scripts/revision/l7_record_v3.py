"""Version 3 of the record (28 Nov 2026): everything the revision has done, quantified.

Loaded by l7_gold_record.py for --version 3. Version 3 keeps every section of version 2 and adds,
from saved outputs only:

- a front summary: what the revision re-did and why, by plan step (the reviewer points each step
  answers, from the plan); every quantified result with its n, value, 95% interval and source
  file; the decisions, dated, with the first author's words where the project log quotes them;
  and every deviation from the plan with its reason;
- the cohort (L1), the labeling units (L2), the whole-frame domain labels with their human audit
  and the historical anchor (L5, L6, L7a), the institutions in full (L3), the countries (L8), the
  funders (L9), the checks step as designed, and the analysis protocol with the stages run.

Version 4 (--version 4) adds the scored checks, read from outputs_v2/checks_v2_1/score/results.json
only (its import and collect manifests checked against the hashes it records): the institution
check with its target, routes and agreement, the country and funder checks, the decisions and
the deviation that go with them. Version 3 built from the same files still shows the score as
"not shown in this version". The merge and duplicate estimates the score file holds are never
shown: they are not reported, by the first author's decision.

Every figure is read from a file under outputs_v2/ or config/ (or a data/ table checked against
its manifest), and every such file is listed with its SHA-256. Decisions are quoted from
docs/revision/TASKS.md, CLAUDE.md or the configuration, and each quote is checked against its
source. People appear by role only: the first author (rater A), rater B, the senior author.
Rendering helpers (escaping, tables, number formats) come from l7_gold_record.py as `h`.
"""

# ruff: noqa: E501  (the HTML templates hold long lines)

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from ai_diabetology import deidentify as de  # noqa: E402

CENTRAL = ZoneInfo("America/Chicago")
PLAN = ROOT / "docs/revision/REVISION_PLAN.md"
TASKS = ROOT / "docs/revision/TASKS.md"
CLAUDE_MD = ROOT / "CLAUDE.md"
OUT2 = ROOT / "outputs_v2"
L1 = OUT2 / "l1_cohort"
L2 = OUT2 / "l2_units"
ROR = OUT2 / "l3_ror"
LOCAL = OUT2 / "l3_local"
OPENALEX = OUT2 / "l3_openalex"
L8 = OUT2 / "l8_countries"
L9 = OUT2 / "l9_funders"
AUDIT = OUT2 / "l6_audit"
FULL = OUT2 / "v2_1/l5_full"
L7A = OUT2 / "l7a_anchor/results.json"
CHECKS_OUT = OUT2 / "checks_v2_1"
ANALYSIS = OUT2 / "analysis_v2_1"
CFG_L3 = ROOT / "config/institutions_v2_1.yaml"
CFG_L3B = ROOT / "config/institutions_l3b_v2_1.yaml"
CFG_CHECKS = ROOT / "config/checks_v2_1.yaml"
CFG_ANALYSIS = ROOT / "config/analysis_v2_1.yaml"
VALIDATION_KEY = ROOT / "data/labels_v2/ror/local_v2_1/validation/key.csv"
# The gold set as record version 2 wrote it (one row per unit: both raters' codes, the gold
# code, how it was decided); the source of the settlement split in the summary.
GOLD_SET_V2 = OUT2 / "l7_gold/record_v2/data/gold_set.csv"
CHECK_SETS = ("institution", "country", "funder")
# The project-log entry that holds the hand-check decision a deviation cites, and the words of
# that item; the build stops if the entry no longer holds them.
HAND_CHECKS_ENTRY = "project log, 27 Nov 2026, 11:25 CST"
HAND_CHECKS_LOG = ("- 2026-11-27 (11:25 CST)", "(5) Hand checks: Opus reads")

# Version 4: the scored checks. The score file names the first author by his first name in its
# keys; the record reads those keys and shows them by role.
SCORE_FROM_VERSION = 4
ROUTES = {"first_round": "first round", "offline_ror": "offline ROR", "local": "local"}
GATE_BASIS = {
    "with_uday": "with the first author's verdicts in place on his 50",
    "opus": "Opus alone",
}
SCORE_WHO = {"with_uday": "first_author", "opus": "opus"}
WHO_LABEL = {
    "first_author": "with the first author's verdicts in place on his 50",
    "opus": "Opus alone",
    "first_author_blind": "with the first author's blind verdicts on his 50",
}
# The log entry that holds the decision not to report the merge and duplicate checks.
MERGE_SPLIT_ENTRY = "project log, 28 Nov 2026, 10:52 CST"
MERGE_SPLIT_LOG = (
    "- 2026-11-28 (10:52 CST)",
    "the merge and duplicate checks are left out of the report",
)

# People by role. Applied to every text taken from the project's files; NAMES_V3 then refuses
# any name left in a version 3 section (the record's own check covers the raters' names in
# every file). The names and their roles are read from the git-ignored scrub file
# (config/local/scrub_names.txt, src/ai_diabetology/deidentify.py), so the code names nobody.
SCRUB_NAMES = de.load_scrub_names(warn=False)  # l7_gold_record.write() stops without
NAMES_V3 = de.names_regex(SCRUB_NAMES)
MARK = {"x": "done", "~": "in progress", " ": "open", "!": "waiting on a decision"}

# The record section that documents each plan step.
STEP_SECTION = {
    "L1": "cohort",
    "L2": "units",
    "L3": "institutions",
    "L4": "revision",
    "L5": "domain",
    "L6": "domain",
    "L7": "overview",
    "L8": "countries",
    "L9": "funders",
    "L10": "",
}

# Decisions, oldest first. Each is found in its source (one entry holding the anchor; for the
# project log an entry of that date) and every quote, and the time where one is given, must be
# in that entry. The decision text is this record's summary; the quote is the decider's words.
DECISIONS = [
    {
        "date": "2026-11-23",
        "who": "First author",
        "source": "claude",
        "anchor": "Standing decision",
        "quotes": ["no patchwork"],
        "decision": "Re-label everything under one frozen protocol, re-run the whole analysis on the new labels, then rewrite the manuscript; old and new labels are never mixed in one result.",
    },
    {
        "date": "2026-11-23",
        "who": "First author",
        "source": "tasks",
        "anchor": "T0 done. Codebook v2 drafted",
        "decision": "New domains are added to the codebook and the gold standard is re-labeled on a smaller sample; the labeling runs in Claude Code sessions instead of the OpenAI API.",
    },
    {
        "date": "2026-11-23",
        "who": "Senior author",
        "source": "tasks",
        "anchor": "Prof. Jiang replied (e-mail; 20 tracked edits",
        "decision": "Plan Draft 2 reviewed: corpus, registry, model, time design and comparator agreed (D1, D2, D4, D6, D7); a targeted human audit of the adjudicated labels added to D4.",
    },
    {
        "date": "2026-11-24",
        "who": "First author",
        "source": "tasks",
        "anchor": "chose his Claude subscription",
        "decision": "The labeling calls are billed to the first author's Claude subscription, not to an API key.",
    },
    {
        "date": "2026-11-24",
        "who": "First author",
        "source": "tasks",
        "anchor": "rater A is Uday, rater B a student",
        "decision": "The gold-standard raters are the first author (rater A) and a trained student (rater B).",
    },
    {
        "date": "2026-11-25",
        "who": "All co-authors",
        "source": "tasks",
        "anchor": "all co-authors, Prof. Jiang included, agreed to codebook version 2",
        "decision": "Codebook version 2 agreed (D3 closed).",
    },
    {
        "date": "2026-11-25",
        "time": "16:18",
        "who": "First author",
        "source": "tasks",
        "anchor": "Go (16:18)",
        "decision": "Work starts: the missing PMIDs are fetched and the unit table is rebuilt.",
    },
    {
        "date": "2026-11-25",
        "who": "First author",
        "source": "tasks",
        "anchor": "Uday chose to go on without waiting for the hand checks",
        "decision": "The gold draw goes ahead before the cleaning hand checks; they measure the frozen unit table instead of gating the draw.",
    },
    {
        "date": "2026-11-25",
        "who": "First author",
        "source": "tasks",
        "anchor": "Uday decided (as first author) to start the full run",
        "decision": "The whole-frame labeling under protocol version 2.0 starts before the senior author's agreement to scale up (gate G1) and before the gold set is rated and locked.",
    },
    {
        "date": "2026-11-25",
        "who": "First author",
        "source": "tasks",
        "anchor": "titles or degrees kept at the start of a unit are minor",
        "decision": "Titles or degrees kept at the start of a unit are reported as a limitation; the frozen unit table stays and nothing is re-labeled.",
    },
    {
        "date": "2026-11-25",
        "who": "First author",
        "source": "tasks",
        "anchor": "his agreement with the AI's final labels is computed only after",
        "decision": "No rater-versus-AI figure is computed before the gold set is settled and locked.",
    },
    {
        "date": "2026-11-26",
        "who": "First author",
        "source": "tasks",
        "anchor": "settle the 64 units together",
        "decision": "The two raters settle the gold units that need a joint decision together; the senior author is to review the decisions afterwards.",
    },
    {
        "date": "2026-11-26",
        "who": "Senior author",
        "source": "tasks",
        "anchor": "Prof. Jiang replied (e-mail): lock the adjudicated labels",
        "decision": "Lock the gold set without his review of the settled units; keep both raters' original labels; report agreement before and after the raters' talk separately; the validation gate agreed as proposed.",
    },
    {
        "date": "2026-11-26",
        "time": "evening",
        "who": "First author",
        "source": "tasks",
        "anchor": "decided after the first test: use the whole gold set",
        "decision": "After the first test missed the gate: revise the codebook on the whole gold set (version 2.1), label a fresh random sample under the frozen version 2.1, and test it on new units labeled by hand.",
    },
    {
        "date": "2026-11-26",
        "who": "First author",
        "source": "tasks",
        "anchor": "Uday decided to label the fresh 100 himself",
        "decision": "The first author labels the fresh test units alone (rater A; no second rater).",
    },
    {
        "date": "2026-11-26",
        "time": "23:53 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "Uday decided a re-test",
        "decision": "A re-test on a second fresh random sample, with the same gate.",
    },
    {
        "date": "2026-11-27",
        "who": "First author",
        "source": "tasks",
        "anchor": "Before it was scored he decided",
        "decision": "Before the re-test was scored: both fresh tests become interim, and the final validation is a new set drawn like the gold set from units never used.",
    },
    {
        "date": "2026-11-27",
        "time": "01:50 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "Uday's go for the whole-frame re-label",
        "decision": "Go for the whole-frame re-label under the frozen version 2.1; the write-up does not describe the earlier version 2.0 labeling of the whole frame.",
    },
    {
        "date": "2026-11-27",
        "time": "09:30 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "Uday is the reviewer (rater A) and asked for the page",
        "decision": "The first author is the reviewer of the human audit of adjudicated labels (D4).",
    },
    {
        "date": "2026-11-27",
        "who": "First author",
        "source": "cfg_l3",
        "anchor": "Please proceed with one change in Rule 5",
        "quotes": [
            "Please proceed with one change in Rule 5 - no hand cleaning, because it is not scalable."
        ],
        "decision": "The ROR matching rules as proposed, except rule 5: no hand curation of unmatched names; the follow-up is decided after the first round.",
    },
    {
        "date": "2026-11-27",
        "time": "11:25 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "answers to the session's open list",
        "quotes": ["ok, do it for me"],
        "decision": "The analysis protocol's proposed items accepted; D8 the unit-level permutation; unmatched units to an automatic second ROR pass, then an Opus web search; the OpenAlex cross-check; Opus reads the institution, country and funder checks and the first author checks a random 50 of each; no extension; gate G1 not needed.",
    },
    {
        "date": "2026-11-27",
        "time": "13:19 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "Uday's answers. (1) D8",
        "quotes": ["Paper-level shuffle (Recommended)", "Accept all"],
        "decision": "D8: the paper-level shuffle is the main reference (deviation D8-1), the unit-level one reported beside it; the detail rules of L7a, L8 and L9 accepted.",
    },
    {
        "date": "2026-11-27",
        "time": "14:03 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "Uday accepted four refinements before any request",
        "quotes": ["Accept all"],
        "decision": "Four refinements of the second ROR pass accepted before any request was sent.",
    },
    {
        "date": "2026-11-27",
        "time": "15:30 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "L3 route changed (Uday, 15:30 CST)",
        "quotes": [
            "I accept your recommendation. Please switch L3 to this route, reject the second pass and drop the web search and build it now."
        ],
        "decision": "The second ROR pass is rejected at its pilot gate and the web search dropped before any ran; the units the first round left go through the no-web local route.",
    },
    {
        "date": "2026-11-27",
        "time": "18:09 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "Four L3 rules decided by Uday (18:09 CST)",
        "quotes": ["City picks, all 3", "Add the retry", "Add the city", "Both"],
        "decision": "Four rules of the local route's offline lookup and merges (block revised_2), each asked with a worked example before any production reading.",
    },
    {
        "date": "2026-11-27",
        "time": "23:20 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "Uday then answered four questions from the resolve-side review",
        "decision": "Four answers from the resolve-side review (block revised_3), the recommended option each time.",
    },
    {
        "date": "2026-11-28",
        "time": "05:57 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "Uday then answered the fixer's four details",
        "decision": "Four details of the revised_3 build (block revised_4), the recommended option each time.",
    },
    {
        "date": "2026-11-28",
        "time": "09:05 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "Lean path decided by Uday",
        "quotes": ["Yes, please take a lean path"],
        "decision": "Lean path: the institution-level analysis protocol accepted before any result; human checks kept for the institution items only; this record (version 3).",
    },
]

# Decisions shown from version 4 on (the checks step's), checked like the others.
DECISIONS_V4 = [
    {
        "date": "2026-11-28",
        "time": "10:15 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "Checks page simplified",
        "quotes": ["First question only"],
        "decision": "On his 50 institution items the first author answers only whether the assignment is right; the merge and duplicate checks are left out of the report.",
    },
    {
        "date": "2026-11-28",
        "time": "11:10 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "L3 institution check done; closed",
        "quotes": ["this is acceptable ... finish this now"],
        "decision": "The institution check is closed with his verdicts as reviewed after the blind reading; the rule decided before results applies to the missed target.",
    },
]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(p: Path) -> str:
    return str(Path(p).resolve().relative_to(ROOT))


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def scrub(s) -> str:
    """Text from the project's files with people named by role."""
    s = de.scrub_names(s, SCRUB_NAMES)[0]
    return " ".join(s.split())


def check_names(html_parts: dict[str, str]) -> None:
    for k, v in html_parts.items():
        m = NAMES_V3.search(v)
        if m:
            sys.exit(f"Section {k} holds a personal name ({m.group(0)!r}). Stopping.")


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def n_(x) -> str:
    return f"{int(x):,}"


def share(k, n) -> str:
    """A percentage to one decimal, or two where one would show 0.0% or 100.0% for a share that
    is neither."""
    if not n:
        return ""
    x = 100 * k / n
    if k and x < 0.05:
        return f"{x:.3f}%"
    return f"{x:.2f}%" if k != n and x >= 99.95 else f"{x:.1f}%"


def ci(lo, hi) -> str:
    d = 3 if 100 * hi < 0.05 else 2 if 100 * lo >= 99.95 and lo < 1 else 1
    return f"{100 * lo:.{d}f}–{100 * hi:.{d}f}"


def wil(ag, k, n) -> str:
    return ci(*ag.wilson(int(k), int(n))) if n else ""


def jread(p: Path) -> dict:
    if not p.exists():
        sys.exit(f"{rel(p)} is missing. Stopping.")
    return json.loads(p.read_text())


def cread(p: Path) -> pd.DataFrame:
    if not p.exists():
        sys.exit(f"{rel(p)} is missing. Stopping.")
    return pd.read_csv(p, dtype=str, keep_default_na=False)


class Ledger:
    """Every quantified result shown, with its source file; and every file read."""

    def __init__(self) -> None:
        self.rows: list[dict] = []
        self.files: set[str] = set()

    def read(self, *paths: Path) -> None:
        for p in paths:
            if not p.exists():
                sys.exit(f"{rel(p)} is missing. Stopping.")
            self.files.add(rel(p))

    def add(self, step, measure, n, value, interval, source: Path, anchor: str) -> None:
        self.read(source)
        self.rows.append(
            {
                "step": step,
                "measure": measure,
                "n": n,
                "value": value,
                "ci95": interval,
                "source": rel(source),
                "section": anchor,
            }
        )

    def prop(self, ag, step, measure, k, n, source, anchor, lohi=None, extra="") -> None:
        """A proportion: 'k of n (p%)', with the Wilson interval unless one is given."""
        interval = ci(*lohi) if lohi else wil(ag, k, n)
        value = f"{n_(k)} ({share(k, n)})" + (f"; {extra}" if extra else "")
        self.add(step, measure, n_(n), value, interval, source, anchor)


# ---------------------------------------------------------------- sources


def plan_steps(text: str) -> tuple[dict, list[dict]]:
    """The reviewer points (Table 1) and each labeling and analysis step with the points its
    'Addresses' line names."""
    points = {k: v.strip() for k, v in re.findall(r"^\| (P\d+) \| ([^|]+?) \|", text, re.M)}
    steps = []
    for m in re.finditer(r"^### ([LA]\d+)\. (.+?)\n(.*?)(?=^### |^## |\Z)", text, re.M | re.S):
        key, title, body = m.group(1), m.group(2).strip(), m.group(3)
        add = re.search(r"^> \*\*Addresses\.\*\* (.+)$", body, re.M)
        line = add.group(1).strip() if add else ""
        steps.append(
            {
                "step": key,
                "title": title,
                "addresses": line,
                "points": list(dict.fromkeys(re.findall(r"\bP\d+\b", line))),
            }
        )
    need = {f"L{i}" for i in range(1, 11)} | {f"A{i}" for i in range(1, 14)}
    if {s["step"] for s in steps} != need:
        sys.exit("The plan does not hold steps L1 to L10 and A1 to A13. Stopping.")
    if len(points) < 18 or any(p not in points for s in steps for p in s["points"]):
        sys.exit("A plan step names a reviewer point not in Table 1. Stopping.")
    return points, steps


def task_marks(text: str) -> dict[str, str]:
    """Each task's status mark in TASKS.md (L7a, L7b, ... kept apart)."""
    out: dict[str, str] = {}
    for m in re.finditer(r"^- \[(.)\] \*\*([A-Z]\d+[a-z]?)\b", text, re.M):
        out.setdefault(m.group(2), MARK.get(m.group(1), m.group(1)))
    return out


def step_status(step: str, marks: dict[str, str]) -> str:
    keys = [k for k in marks if re.fullmatch(rf"{step}[a-z]?", k)]
    if not keys:
        return "not listed"
    if keys == [step]:
        return marks[step]
    return "; ".join(f"{k} {marks[k]}" for k in sorted(keys))


def decision_sources() -> dict[str, list[str]]:
    l3 = yaml.safe_load(CFG_L3.read_text())
    return {
        "tasks": [ln for ln in TASKS.read_text().splitlines() if ln.startswith("- 2026-")],
        "claude": CLAUDE_MD.read_text().splitlines(),
        "cfg_l3": [" ".join(str(l3.get("decided_by", "")).split())],
    }


SOURCE_FILE = {"tasks": TASKS, "claude": CLAUDE_MD, "cfg_l3": CFG_L3}


def decision_rows(decisions: list[dict], sources: dict[str, list[str]]) -> list[dict]:
    """The decisions, each checked against its source entry; quotes must hold no name."""
    out = []
    for d in decisions:
        entries = [e for e in sources[d["source"]] if d["anchor"] in " ".join(e.split())]
        if d["source"] == "tasks":
            entries = [e for e in entries if e.startswith(f"- {d['date']}")]
        if len(entries) != 1:
            sys.exit(
                f"Decision {d['anchor']!r}: {len(entries)} entries in its source, not 1. Stopping."
            )
        entry = " ".join(entries[0].split())
        for q in d.get("quotes", []):
            if q not in entry:
                sys.exit(
                    f"Decision {d['anchor']!r}: the quote {q!r} is not in its source. Stopping."
                )
            if NAMES_V3.search(q):
                sys.exit(f"Decision {d['anchor']!r}: the quote holds a name. Stopping.")
        if d.get("time") and d["time"].split()[0] not in entry:
            sys.exit(
                f"Decision {d['anchor']!r}: the time {d['time']} is not in its entry. Stopping."
            )
        out.append(
            {
                "date": d["date"],
                "time": d.get("time", ""),
                "who": d["who"],
                "decision": d["decision"],
                "words": "; ".join(f"“{q}”" for q in d.get("quotes", [])),
                "source": rel(SOURCE_FILE[d["source"]]),
            }
        )
    dates = [x["date"] for x in out]
    if dates != sorted(dates):
        sys.exit("The decisions are not in date order. Stopping.")
    return out


def settlement_split(g: pd.DataFrame) -> dict[str, int]:
    """From a written gold set: the units settled jointly, and the settled disagreements whose
    gold code is rater A's or rater B's (as l7_gold_record.settlement_outcomes counts them)."""
    s = g.loc[g["decided"] == "settled"]
    dis = s.loc[s["settlement_group"] == "disagree"]
    return {
        "settled": len(s),
        "to_rater_a_code": int((dis["gold_code"] == dis["code_a"]).sum()),
        "to_rater_b_code": int((dis["gold_code"] == dis["code_b"]).sum()),
    }


def checks_state(ag, led: Ledger, score_shown: bool = False) -> dict:
    """What the checks step has written: Opus's collected verdicts per set (counts only) and
    whether a score exists. Nothing from a rater page or store is read.

    Opus's verdicts stay withheld until the first author's answers are imported
    (outputs_v2/checks_v2_1/import_manifest.json): the checks step keeps every verdict off
    screen while he may still be rating, so the record shows only how many items were read.
    When the score is shown (version 4 on), its figures replace the collected counts in the
    quantified results."""
    imported = (CHECKS_OUT / "import_manifest.json").exists()
    out: dict = {
        "collected": {},
        "score": None,
        "folder": CHECKS_OUT.exists(),
        "verdicts_withheld": not imported,
    }
    for s in CHECK_SETS:
        p = CHECKS_OUT / f"collect_{s}_manifest.json"
        if not p.exists():
            continue
        m = jread(p)
        led.read(p)
        items = int((m.get("counts") or {}).get("items") or 0)
        if not imported:
            out["collected"][s] = {
                "counts": {},
                "n": items,
                "manifest": rel(p),
                "by_route": None,
                "withheld": True,
            }
            continue
        counts = {k: int(v) for k, v in (m.get("verdict_counts") or {}).items()}
        n = sum(counts.values())
        rec = {"counts": counts, "n": n, "manifest": rel(p), "by_route": None, "withheld": False}
        if s == "institution":
            for path, h in (m.get("outputs") or {}).items():
                vp = ROOT / path
                if vp.suffix == ".parquet" and vp.exists() and VALIDATION_KEY.exists():
                    if sha(vp) != h:
                        sys.exit(f"{path} differs from its collect manifest. Stopping.")
                    v = pd.read_parquet(vp, columns=["item", "verdict"])
                    key = pd.read_csv(VALIDATION_KEY, dtype=str)[["item", "route"]]
                    v["item"] = v["item"].astype(str)
                    j = v.merge(key, on="item", how="left")
                    if j["route"].notna().all():
                        led.read(vp, VALIDATION_KEY)
                        rec["by_route"] = {
                            r: g["verdict"].value_counts().to_dict() for r, g in j.groupby("route")
                        }
        out["collected"][s] = rec
        if n and not score_shown:
            led.prop(
                ag,
                {"institution": "L3", "country": "L8", "funder": "L9"}[s],
                f"Checks: Opus alone, {s} items called correct",
                counts.get("correct", 0),
                n,
                p,
                "checks",
            )
    sp = CHECKS_OUT / "score/results.json"
    if sp.exists():
        out["score"] = rel(sp)
        led.read(sp)
    return out


def central(ts: str) -> str:
    """An ISO time as Central time, e.g. '28 Nov 2026, 12:10 CST' (as l7_gold_record.central)."""
    t = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(CENTRAL)
    return t.strftime("%-d %b %Y, %H:%M ") + t.tzname()


def pct1(x: float) -> str:
    """A share given as a fraction (a weighted estimate), to one decimal."""
    return f"{100 * x:.1f}%"


def checks_score(ag, led: Ledger, version: int) -> dict | None:
    """Version 4 on: the scored checks, read from outputs_v2/checks_v2_1/score/results.json only.

    The import manifest and the three collect manifests must equal the hashes the score
    records. The merge and duplicate estimates the file holds are not read: they are not
    reported, by the first author's decision (MERGE_SPLIT_LOG). The file's keys name the
    first author by his first name; the view names him by role."""
    sp = CHECKS_OUT / "score/results.json"
    if version < SCORE_FROM_VERSION or not sp.exists():
        return None
    s = jread(sp)
    im = CHECKS_OUT / "import_manifest.json"
    led.read(sp, im)
    if sha(im) != s["inputs"]["import_manifest_sha256"]:
        sys.exit(f"{rel(im)} differs from the hash {rel(sp)} records. Stopping.")
    for name, digest in s["inputs"]["collect_manifests_sha256"].items():
        p = CHECKS_OUT / f"collect_{name}_manifest.json"
        if not p.exists() or sha(p) != digest:
            sys.exit(f"{rel(p)} differs from the hash {rel(sp)} records. Stopping.")
    if not log_entry_holds(TASKS.read_text(), *MERGE_SPLIT_LOG):
        sys.exit(f"The {MERGE_SPLIT_ENTRY} entry no longer holds the merge decision. Stopping.")
    i = s["institution"]
    target = i["gate_target"]
    if target not in GATE_BASIS:
        sys.exit(f"The score's gate target {target!r} is not known to the record. Stopping.")
    gate = i["gate"][target]
    if gate["share"] != i[target]["overall_weighted"]["share"]:
        sys.exit("The gate's share differs from the weighted estimate it names. Stopping.")
    if set(i["route_units"]) != set(ROUTES):
        sys.exit(f"The score's routes {sorted(i['route_units'])} are not the record's. Stopping.")

    def prop(x: dict, counts: dict | None = None) -> dict:
        out = {"k": int(x["k"]), "n": int(x["n"]), "ci95": [float(c) for c in x["ci95"]]}
        return out | ({"counts": {k: int(c) for k, c in counts.items()}} if counts else {})

    def weighted(x: dict) -> dict:
        return {
            "share": float(x["share"]),
            "ci95": [float(c) for c in x["ci95"]],
            "n": int(x["n"]),
            "n_effective": float(x["n_effective"]),
        }

    def agreement(x: dict) -> dict:
        keep = ("n", "agree", "agreement_ci95", "ac1", "ac1_ci95", "kappa", "kappa_ci95")
        return {k: x[k] for k in keep} | {
            "kappa_uninformative": bool(x["kappa_uninformative"]),
            "dominant": {"verdict": x["dominant"]["verdict"], "share": x["dominant"]["share"]},
        }

    weights = i["opus"]["overall_weighted"]["weights"]
    routes = {
        r: {
            "units": int(i["route_units"][r]),
            "weight": float(weights[r]),
            **{
                SCORE_WHO[w]: prop(
                    i[w]["by_stratum"][r]["correct"], i[w]["by_stratum"][r]["counts"]
                )
                for w in SCORE_WHO
            },
        }
        for r in ROUTES
    }
    sets = {}
    for key, step, label in (
        ("country", "L8", "Country labels"),
        ("funder", "L9", "Funder categories"),
    ):
        x = s[key]
        sets[key] = {
            "step": step,
            "label": label,
            "opus": prop(x["opus"]["correct"]),
            "by_label": {lab: prop(y["correct"]) for lab, y in x["opus_by_label"].items()},
            "human_n": int(x["agreement"]["n"]),
            "human_agree": int(x["agreement"]["agree"]),
            "gate": str(x["gate"]),
        }
    view = {
        "source": rel(sp),
        "scored_at": s["scored_at"],
        "l3": {
            "basis": SCORE_WHO[target],
            "basis_text": GATE_BASIS[target],
            "target": float(gate["target"]),
            "target_status": str(gate["status"]),
            "met": bool(gate["met"]),
            "plainly": str(gate["plainly"]),
            "weighted": {
                "first_author": weighted(i["with_uday"]["overall_weighted"]),
                "opus": weighted(i["opus"]["overall_weighted"]),
                "first_author_blind": weighted(i["with_uday_blind"]),
            },
            "routes": routes,
            "outside": {k: int(c) for k, c in i["routes_outside_the_draw"].items()},
            "blind": agreement(i["agreement_blind"]),
            "reviewed": agreement(i["agreement"]["verdict"]),
            "revised": [str(x) for x in i["revised_after_review"]],
        },
        "sets": sets,
    }
    # the quantified results
    l3 = view["l3"]
    tgt = pct0(l3["target"])
    for who in ("first_author", "opus", "first_author_blind"):
        x = l3["weighted"][who]
        basis = who == l3["basis"]
        led.add(
            "L3",
            f"Institution check: assignments correct, weighted by route, {WHO_LABEL[who]}"
            + (" (the target's basis)" if basis else ""),
            n_(x["n"]),
            pct1(x["share"])
            + (f"; target {tgt} {'met' if l3['met'] else 'missed'}" if basis else ""),
            ci(*x["ci95"]),
            sp,
            "checks",
        )
    for r, x in routes.items():
        for who in ("first_author", "opus"):
            y = x[who]
            led.prop(
                ag,
                "L3",
                f"Institution check, {ROUTES[r]} route: assignments correct, {WHO_LABEL[who]}",
                y["k"],
                y["n"],
                sp,
                "checks",
                lohi=y["ci95"],
            )
    for key, what in (
        ("blind", "blind (the primary agreement)"),
        ("reviewed", "after his review of the disagreements with Opus's verdicts shown"),
    ):
        a = l3[key]
        led.prop(
            ag,
            "L3",
            f"Institution check: Opus and the first author agree on his 50, {what}",
            a["agree"],
            a["n"],
            sp,
            "checks",
            lohi=a["agreement_ci95"],
            extra=f"Gwet's AC1 {ac1_text(a)}; {kappa_text(a)}",
        )
    led.add(
        "L3",
        "Institution check: items the first author revised after seeing Opus's verdicts",
        n_(l3["blind"]["n"]),
        f"{len(l3['revised'])} ({', '.join(l3['revised'])})" if l3["revised"] else "0",
        "",
        sp,
        "checks",
    )
    for x in sets.values():
        led.prop(
            ag,
            x["step"],
            f"{x['label']} check: called correct by Opus alone ({human_text(x)}; {x['gate']})",
            x["opus"]["k"],
            x["opus"]["n"],
            sp,
            "checks",
            lohi=x["opus"]["ci95"],
        )
    return view


def pct0(x: float) -> str:
    """A target given as a fraction, as a whole percentage where it is one."""
    p = 100 * x
    return f"{p:.0f}%" if abs(p - round(p)) < 1e-9 else f"{p:.1f}%"


def coef_ci(lo: float, hi: float) -> str:
    """A coefficient's interval to two decimals ('a to b' where a bound is negative)."""
    return f"{lo:.2f}{' to ' if min(lo, hi) < 0 else '–'}{hi:.2f}"


def ac1_text(a: dict) -> str:
    return f"{a['ac1']:.2f} ({coef_ci(*a['ac1_ci95'])})"


def kappa_text(a: dict) -> str:
    """Cohen's kappa, named uninformative where the score file says so."""
    k = f"κ {a['kappa']:.2f} ({coef_ci(*a['kappa_ci95'])})"
    if a["kappa_uninformative"]:
        d = a["dominant"]
        k += f", uninformative ({d['verdict']} makes up {pct1(d['share'])} of the verdicts)"
    return k


def human_text(x: dict) -> str:
    if x["human_n"]:
        return f"human check: {n_(x['human_agree'])} of {n_(x['human_n'])} agree"
    return "no human check, on the lean path"


# ---------------------------------------------------------------- results


def results(r: dict, allow_pending: bool) -> dict:
    """Everything version 3 adds, from saved outputs."""
    ag = load("l7_rater_agreement")
    led = Ledger()
    v: dict = {}
    led.read(PLAN, TASKS, CLAUDE_MD)
    points, steps = plan_steps(PLAN.read_text())
    marks = task_marks(TASKS.read_text())
    for s in steps:
        s["status"] = step_status(s["step"], marks)
        s["section"] = STEP_SECTION.get(s["step"], "analysis")
    v["points"], v["steps"] = points, steps
    version = int(r.get("version", 3))
    decisions = DECISIONS + (DECISIONS_V4 if version >= SCORE_FROM_VERSION else [])
    v["decisions"] = decision_rows(decisions, decision_sources())
    led.read(CFG_L3)

    # ---- L1 cohort
    m1 = jread(L1 / "manifest.json")
    if not m1.get("complete") or m1.get("mode") != "build":
        sys.exit("The L1 cohort build is not complete. Stopping.")
    c1 = m1["counts"]
    recon = cread(L1 / "reconciliation.csv")
    pre = cread(L1 / "preprint_duplicates.csv")
    doi = cread(L1 / "doi_duplicates.csv")
    l2s = jread(L2 / "summary.json")
    led.read(L1 / "reconciliation.csv", L1 / "preprint_duplicates.csv", L1 / "doi_duplicates.csv")
    led.read(L1 / "preprint_candidates_manifest.json")
    v["l1"] = {
        "counts": c1,
        "rules": m1["rules"],
        "screen": m1["preprint_duplicate_screen"],
        "recon": recon.to_dict("records"),
        "preprints": {
            "pairs": len(pre),
            "yes": int(pre["duplicate_yes_no"].eq("yes").sum()),
            "published_in_cohort": int(pre["published_in_cohort"].eq("True").sum()),
        },
        "doi": doi[["duplicate_pmid", "kept_pmid", "shared_dois"]].to_dict("records"),
        "built_at": m1["built_at"],
        "commit": m1["commit"][:7],
        "fetched": l2s["additions_records"],
        "fetched_new": l2s["additions_new_publications"],
        "retrieval": {
            x["group"]: int(x["n_pmids"])
            for x in recon.to_dict("records")
            if x["step"] == "retrieval"
        },
    }
    src = L1 / "manifest.json"
    led.add(
        "L1",
        "Unique PMIDs retrieved (both May 2026 blocks and the November fetch)",
        "",
        n_(c1["raw_unique_pmids"]),
        "",
        src,
        "cohort",
    )
    led.add(
        "L1",
        "PMIDs fetched in November 2026 that were new to the corpus",
        n_(l2s["additions_records"]),
        n_(l2s["additions_new_publications"]),
        "",
        L2 / "summary.json",
        "cohort",
    )
    led.add("L1", "Records in the cohort table", "", n_(c1["cohort"]), "", src, "cohort")
    led.add(
        "L1",
        "Publication series (annual counts, geography counts)",
        "",
        n_(c1["publication_series"]),
        "",
        src,
        "cohort",
    )
    led.add(
        "L1",
        "Network series (every other analysis)",
        "",
        n_(c1["network_series"]),
        "",
        src,
        "cohort",
    )
    for k, x in c1["not_in_cohort"].items():
        led.add(
            "L1",
            f"Left out before the cohort table: {k.replace('_', ' ')}",
            "",
            n_(x),
            "",
            src,
            "cohort",
        )
    led.add(
        "L1",
        "Preprint pairs confirmed as duplicates by hand",
        n_(len(pre)),
        n_(v["l1"]["preprints"]["yes"]),
        "",
        L1 / "preprint_duplicates.csv",
        "cohort",
    )

    # ---- L2 units
    rename = {"only_uday_no": "only_rater_a_no"}  # a rater's name in the file's keys
    hc = {
        k: {rename.get(a, a): b for a, b in x.items()}
        for k, x in jread(L2 / "handcheck_agreement.json").items()
    }
    maps = cread(L2 / "handcheck_mappings_200.csv")
    spl = cread(L2 / "handcheck_splits_100.csv")
    rchk = cread(L2 / "handcheck_recheck.csv")
    rf1 = cread(L2 / "rule_fix_2026-11-25/review_round1_396_strings.csv")
    rff = cread(L2 / "rule_fix_2026-11-25/changed_strings_final_rules_349.csv")
    led.read(
        L2 / "handcheck_mappings_200.csv",
        L2 / "handcheck_splits_100.csv",
        L2 / "handcheck_recheck.csv",
        L2 / "rule_fix_2026-11-25/review_round1_396_strings.csv",
        L2 / "rule_fix_2026-11-25/changed_strings_final_rules_349.csv",
    )
    v["l2"] = {
        "s": l2s,
        "hc": hc,
        "rater_a": {
            "mappings": maps["ok_yes_no"].value_counts().to_dict(),
            "splits": spl["ok_yes_no"].value_counts().to_dict(),
        },
        "recheck_rows": len(rchk),
        "recheck_unjudged": int(rchk["ok_yes_no"].eq("").sum())
        if "ok_yes_no" in rchk
        else len(rchk),
        "round1": {
            "strings": len(rf1),
            "final": rf1["final"].value_counts().to_dict(),
            "change": rf1["change"].value_counts().to_dict(),
        },
        "final_changes": rff["change"].value_counts().to_dict(),
        "final_strings": len(rff),
    }
    src = L2 / "summary.json"
    led.add(
        "L2",
        "Affiliation strings cleaned into labeling units",
        n_(l2s["raw_strings"]),
        f"{n_(l2s['units'])} units",
        "",
        src,
        "units",
    )
    led.add(
        "L2",
        "Strings split into several units",
        n_(l2s["raw_strings"]),
        n_(l2s["strings_split"]),
        "",
        src,
        "units",
    )
    led.add(
        "L2",
        "Strings that left no unit (an e-mail address or punctuation only)",
        n_(l2s["raw_strings"]),
        n_(l2s["strings_without_unit"]),
        "",
        src,
        "units",
    )
    led.add(
        "L2",
        "No-loss check: strings with text removed that no rule matched",
        n_(l2s["raw_strings"]),
        n_(l2s["no_loss_failures"]),
        "",
        src,
        "units",
    )
    led.prop(
        ag,
        "L2",
        "Hand check: rows on which rater A and the blind AI second reading agreed",
        hc["all"]["agree"],
        hc["all"]["rows"],
        L2 / "handcheck_agreement.json",
        "units",
    )
    worse = int(rf1["final"].eq("worse").sum())
    led.add(
        "L2",
        "Rule-fix review, first round: strings judged worse by the new rules (then fixed)",
        n_(len(rf1)),
        n_(worse),
        "",
        L2 / "rule_fix_2026-11-25/review_round1_396_strings.csv",
        "units",
    )
    led.add(
        "L2",
        "Strings changed by the final rules, every one reviewed",
        "",
        n_(len(rff)),
        "",
        L2 / "rule_fix_2026-11-25/changed_strings_final_rules_349.csv",
        "units",
    )

    # ---- L7: the gold standard and the validation (the figures of versions 1 and 2)
    gold_and_validation(r, led)

    # ---- L5, L6, L7a: whole-frame domain labels, the audit, the anchor
    fm = jread(FULL / "metrics.json")
    rep = (FULL / "report.md").read_text()
    gen = re.search(r"^Generated (\S+) ", rep, re.M)
    abc = cread(FULL / "agreement_by_code.csv")
    au = jread(AUDIT / "score/results.json")
    ad = jread(AUDIT / "draw_manifest.json")
    a7 = jread(L7A)
    led.read(FULL / "report.md", FULL / "agreement_by_code.csv", AUDIT / "draw_manifest.json")
    v["domain"] = {
        "metrics": fm,
        "generated": gen.group(1) if gen else "",
        "by_code": abc.to_dict("records"),
        "audit": au,
        "audit_drawn_at": ad["drawn_at"],
        "audit_seed": ad["seed"],
        "anchor": {
            "scored_at": a7["scored_at"],
            "items": a7["items"],
            "scored": a7["scored"],
            "not_scored_blank": a7["not_scored_blank"],
            "primary": a7["scores"]["primary"]["determinate"],
            "secondary": a7["scores"]["secondary"]["determinate"],
            "not_held_out": a7["notes"]["not_held_out"],
            "reproduction": a7["submitted_reproduction"],
        },
    }
    rp = fm["reproducibility"]
    led.prop(
        ag,
        "L5",
        "Whole frame, version 2.1: the two Sonnet passes agreed",
        rp["agree"],
        rp["units_both_passes"],
        FULL / "metrics.json",
        "domain",
        lohi=rp["agreement_ci"],
        extra=f"κ {rp['kappa']:.3f} ({rp['kappa_ci'][0]:.3f}–{rp['kappa_ci'][1]:.3f})",
    )
    st = fm["final_status"]
    led.prop(
        ag,
        "L5",
        "Whole frame: units decided by Opus adjudication",
        st["adjudicated"],
        fm["units"],
        FULL / "metrics.json",
        "domain",
    )
    led.add(
        "L5",
        "Whole frame: units left unresolved by the adjudicator",
        n_(fm["units"]),
        n_(st["unresolved"]),
        "",
        FULL / "metrics.json",
        "domain",
    )
    a = au["adjudicated"]
    led.prop(
        ag,
        "L6",
        "Human audit: rater A agreed with the adjudicated label",
        a["agree"],
        a["n"],
        AUDIT / "score/results.json",
        "domain",
        lohi=a["agreement_ci95"],
        extra=f"κ {a['kappa']:.2f} ({a['kappa_ci95'][0]:.2f}–{a['kappa_ci95'][1]:.2f})",
    )
    for route, x in au["by_route"].items():
        led.prop(
            ag,
            "L6",
            f"Human audit, {route.replace('_', ' ')}s: rater A agreed",
            x["agree"],
            x["n"],
            AUDIT / "score/results.json",
            "domain",
            lohi=x["agreement_ci95"],
        )
    led.add(
        "L6",
        "Human audit: adjudicated labels replaced by rater A's code (overrides)",
        n_(a["n"]),
        n_(au["overrides"]),
        "",
        AUDIT / "score/results.json",
        "domain",
    )
    for setname, d in (
        ("single-unit strings", v["domain"]["anchor"]["primary"]),
        ("all determinate strings", v["domain"]["anchor"]["secondary"]),
    ):
        for lab, key in (
            ("version 2.1, collapsed to version 1", "v2_1"),
            ("May 2026 labels", "may"),
        ):
            x = d[key]
            led.prop(
                ag,
                "L7a",
                f"Historical anchor, {setname}: {lab} vs the expert labels",
                x["agree"],
                x["n"],
                L7A,
                "domain",
                lohi=x["agreement_ci95"],
                extra=f"κ {x['kappa']:.2f}",
            )
        p = d["paired"]
        led.add(
            "L7a",
            f"Historical anchor, {setname}: paired difference, version 2.1 minus May (points)",
            n_(d["v2_1"]["n"]),
            f"{100 * p['v2_1_minus_may']:+.1f}; exact McNemar p = {p['mcnemar_exact_p']:.2f}",
            f"{100 * p['v2_1_minus_may_ci95'][0]:+.1f} to {100 * p['v2_1_minus_may_ci95'][1]:+.1f}",
            L7A,
            "domain",
        )

    # ---- L3 institutions
    l3 = yaml.safe_load(CFG_L3.read_text())
    l3b = yaml.safe_load(CFG_L3B.read_text())
    led.read(CFG_L3B)
    pilot = cread(ROR / "pilot_overall.csv")
    allo = cread(ROR / "all_overall.csv")
    allcr = cread(ROR / "all_common_vs_rare.csv")
    allper = cread(ROR / "all_by_period.csv")
    allrep = jread(ROR / "all_report.json")
    mall = jread(ROR / "match_all_manifest.json")
    pver = cread(ROR / "pilot_ai_check/verdicts.csv")
    p2 = cread(ROR / "pass2_pilot_overall.csv")
    gate = jread(ROR / "pass2_pilot_gate.json")
    lrep = jread(LOCAL / "report.json")
    by_route = cread(LOCAL / "report_by_route.csv")
    cov = cread(LOCAL / "report_coverage.csv")
    lper = cread(LOCAL / "report_by_period.csv")
    lcr = cread(LOCAL / "report_common_vs_rare.csv")
    fin = jread(LOCAL / "finalize_manifest.json")
    res = jread(LOCAL / "resolve_manifest.json")
    mrg = jread(LOCAL / "merge_apply_manifest.json")
    asm = jread(LOCAL / "assemble_manifest.json")
    val = jread(LOCAL / "validation_manifest.json")
    oa = jread(OPENALEX / "fetch/manifest.json")
    for p in (
        ROR / "pilot_overall.csv",
        ROR / "all_overall.csv",
        ROR / "all_common_vs_rare.csv",
        ROR / "all_by_period.csv",
        ROR / "match_all_manifest.json",
        ROR / "pilot_ai_check/verdicts.csv",
        ROR / "pass2_pilot_overall.csv",
        LOCAL / "report_by_route.csv",
        LOCAL / "report_coverage.csv",
        LOCAL / "report_by_period.csv",
        LOCAL / "report_common_vs_rare.csv",
        LOCAL / "finalize_manifest.json",
        LOCAL / "resolve_manifest.json",
        LOCAL / "merge_apply_manifest.json",
        LOCAL / "assemble_manifest.json",
        LOCAL / "report.md",
        OPENALEX / "fetch/manifest.json",
    ):
        led.read(p)
    tally = (
        pver.groupby(["sample", "ror_status", "verdict"]).size().unstack(fill_value=0).reset_index()
    )
    oa_compare = sorted(rel(p) for p in OPENALEX.glob("compare*")) if OPENALEX.exists() else []
    v["l3"] = {
        "rules": {k: scrub(x) for k, x in l3["rules"].items()},
        "release": mall["release"],
        "rate_limit": mall["rate_limit"],
        "pilot": pilot.to_dict("records"),
        "pilot_check": tally.to_dict("records"),
        "pilot_check_src": {
            "agreed": int(pver["src"].eq("agreed").sum()),
            "judge": int(pver["src"].eq("judge").sum()),
            "n": len(pver),
        },
        "all": allo.to_dict("records")[0],
        "all_cr": allcr.to_dict("records"),
        "all_period": allper.to_dict("records"),
        "direct": allrep["direct"],
        "requests": allrep["requests"],
        "first_round_time": (mall["run_started_at"], mall["finished_at"]),
        "pass2": p2.to_dict("records"),
        "gate": gate,
        "revised": {
            k: {kk: scrub(vv) for kk, vv in (l3b.get(k) or {}).items()}
            for k in ("revised", "revised_2", "revised_3", "revised_4")
        },
        "limitations": [scrub(x) for x in l3b["local_resolution"]["validation"]["limitations"]],
        "validation_cfg": {
            k: l3b["local_resolution"]["validation"][k]
            for k in (
                "n",
                "strata",
                "seed",
                "human_n",
                "human_split",
                "human_seed",
                "verdicts",
                "overall",
            )
        },
        "gate_text": scrub(l3b["checks"]["institutions_gate"]),
        "local": lrep,
        "by_route": by_route.to_dict("records"),
        "coverage": cov.to_dict("records"),
        "period": lper.to_dict("records"),
        "common_rare": lcr.to_dict("records"),
        "finalize": fin["counts"],
        "resolve": res["counts"],
        "merge": mrg["counts"],
        "assemble": asm["counts"],
        "validation": {
            "draw": val["draw"],
            "counts": val["counts"],
            "written_at": val["written_at"],
        },
        "steps_written": [
            (m["step"], m["written_at"], m["commit"][:7]) for m in (fin, res, mrg, asm, val)
        ],
        "openalex": {
            "status": oa["status"],
            "requests": oa["requests"]["attempts"],
            "started": oa["run_started_at"],
            "finished": oa["finished_at"],
            "compare": oa_compare,
        },
    }
    for x in pilot.to_dict("records"):
        led.prop(
            ag,
            "L3",
            f"ROR pilot, {x['sample']} units: matched by ROR's affiliation matcher",
            int(x["matched"]),
            int(x["units"]),
            ROR / "pilot_overall.csv",
            "institutions",
            lohi=(float(x["ci_low"]), float(x["ci_high"])),
        )
    for x in tally.to_dict("records"):
        if x["ror_status"] == "matched":
            k, n = (
                int(x.get("correct", 0)),
                sum(
                    int(x.get(c, 0))
                    for c in ("correct", "wrong_level", "wrong_institution", "unsure")
                ),
            )
            led.prop(
                ag,
                "L3",
                f"ROR pilot AI check ({x['sample']} units): matches judged correct",
                k,
                n,
                ROR / "pilot_ai_check/verdicts.csv",
                "institutions",
            )
        elif x["sample"] == "random":
            k, n = (
                int(x.get("correct", 0)),
                sum(
                    int(x.get(c, 0))
                    for c in ("correct", "wrong_level", "wrong_institution", "unsure")
                ),
            )
            led.prop(
                ag,
                "L3",
                "ROR pilot AI check (random units ROR left unmatched): ROR's unchosen top candidate right",
                k,
                n,
                ROR / "pilot_ai_check/verdicts.csv",
                "institutions",
            )
    a3 = v["l3"]["all"]
    led.prop(
        ag,
        "L3",
        "First ROR round, all units: matched",
        int(a3["matched"]),
        int(a3["units"]),
        ROR / "all_overall.csv",
        "institutions",
        lohi=(float(a3["ci_low"]), float(a3["ci_high"])),
    )
    for x in allcr.to_dict("records"):
        led.prop(
            ag,
            "L3",
            f"First ROR round, {x['group']} units (common: five or more publications): matched",
            int(x["matched"]),
            int(x["units"]),
            ROR / "all_common_vs_rare.csv",
            "institutions",
            lohi=(float(x["ci_low"]), float(x["ci_high"])),
        )
    dr = allrep["direct"]
    led.add(
        "L3",
        "Known-answer check: units carrying a ROR ID that ROR's matcher matched / matched to the same ID",
        n_(dr["units_with_ror_id"]),
        f"{n_(dr['affiliation_matched'])} / {n_(dr['affiliation_same_id'])}",
        "",
        ROR / "all_report.json",
        "institutions",
    )
    acc = sum(int(x["accepted"]) for x in v["l3"]["pass2"])
    lo = sum(int(x["units"]) for x in v["l3"]["pass2"])
    led.add(
        "L3",
        "Second ROR pass pilot: pilot leftovers accepted",
        n_(lo),
        n_(acc),
        "",
        ROR / "pass2_pilot_overall.csv",
        "institutions",
    )
    gp = gate["precision"]["correct_of_all_items"]
    led.prop(
        ag,
        "L3",
        "Second ROR pass pilot: accepted matches judged correct (gate rejected)",
        gp["k"],
        gp["n"],
        ROR / "pass2_pilot_gate.json",
        "institutions",
        lohi=(gp["ci_low"], gp["ci_high"]),
    )
    agr = lrep["agreement_r1_r2_percent"]
    led.prop(
        ag,
        "L3",
        "Local route: the two Opus readings agreed (percent agreement)",
        agr["agree"],
        agr["units"],
        LOCAL / "report.json",
        "institutions",
    )
    led.prop(
        ag,
        "L3",
        "Local route: units naming an identifiable institution",
        fin["counts"]["identifiable"],
        fin["counts"]["units"],
        LOCAL / "finalize_manifest.json",
        "institutions",
    )
    led.add(
        "L3",
        "Local route: units linked offline to a ROR record of the archived dump",
        n_(res["counts"]["units"]),
        n_(res["counts"]["offline_ror_links"]),
        "",
        LOCAL / "resolve_manifest.json",
        "institutions",
    )
    mc = mrg["counts"]
    led.add(
        "L3",
        "Local route: near-duplicate key pairs read twice / merged",
        n_(mc["pairs"]),
        n_(mc["pairs_merged"]),
        "",
        LOCAL / "merge_apply_manifest.json",
        "institutions",
    )
    led.add(
        "L3",
        "Local route: local keys / local IDs after merging",
        n_(mc["local_keys"]),
        n_(mc["local_ids"]),
        "",
        LOCAL / "merge_apply_manifest.json",
        "institutions",
    )
    ac = asm["counts"]
    for kind, x in ac["by_id_kind"].items():
        led.prop(
            ag,
            "L3",
            f"All units: institution ID of kind {kind}",
            x,
            ac["units"],
            LOCAL / "assemble_manifest.json",
            "institutions",
        )
    led.add(
        "L3",
        "Institutions: ROR records / local IDs holding units",
        "",
        f"{n_(ac['ror_institutions'])} / {n_(ac['local_institutions'])}",
        "",
        LOCAL / "assemble_manifest.json",
        "institutions",
    )
    for x in cov.to_dict("records"):
        pubs = int(x["publications"])
        for col, lab in (
            ("at_least_one_unit_identified", "at least one unit identified"),
            ("all_units_identified", "every unit identified"),
        ):
            k = round(float(x[col]) * pubs)
            led.add(
                "L3",
                f"Publications with {lab} ({x['basis']})",
                n_(pubs),
                f"{100 * float(x[col]):.1f}%",
                wil(ag, k, pubs),
                LOCAL / "report_coverage.csv",
                "institutions",
            )
    use = lrep["usage"]
    led.add(
        "L3",
        "Local route model calls (readings, settle, merges): calls / failing the output check / web requests",
        "",
        f"{n_(sum(u['calls'] for u in use.values()))} / {n_(sum(u['calls_invalid_output'] for u in use.values()))} / {n_(sum(u['web_search_requests'] + u['web_fetch_requests'] for u in use.values()))}",
        "",
        LOCAL / "report.json",
        "institutions",
    )
    led.add(
        "L3",
        "Validation draw: items ("
        + ", ".join(f"{k.replace('_', ' ')} {n_(x)}" for k, x in val["counts"]["by_route"].items())
        + ") / for the first author's check",
        "",
        f"{n_(val['counts']['items'])} / {n_(val['counts']['human'])}",
        "",
        LOCAL / "validation_manifest.json",
        "institutions",
    )

    # ---- L8 countries
    m8 = jread(L8 / "final/manifest.json")
    m8t = jread(L8 / "text_only/manifest.json")
    cyr = cread(L8 / "final/coverage_by_year.csv")
    cmp8 = cread(L8 / "final/compare_submitted.csv")
    cmp8t = cread(L8 / "text_only/compare_submitted.csv")
    pairs8 = cread(L8 / "final/compare_pairs.csv")
    st8 = cread(L8 / "final/status_counts.csv")
    for p in (
        L8 / "final/coverage_by_year.csv",
        L8 / "final/compare_submitted.csv",
        L8 / "text_only/compare_submitted.csv",
        L8 / "final/compare_pairs.csv",
        L8 / "final/status_counts.csv",
        L8 / "final/report.md",
    ):
        led.read(p)
    v["l8"] = {
        "final": m8["counts"],
        "text": m8t["counts"],
        "target": m8["target"],
        "target_text": m8t["target"],
        "written": (m8["written_at"], m8["commit"][:7], m8t["written_at"], m8t["commit"][:7]),
        "settings": {
            k: scrub(x)
            for k, x in m8["settings"].items()
            if k in ("parser", "site_rule", "site_check")
        },
        "final_rule": m8["settings"].get("final_rule"),
        "coverage": cyr.to_dict("records"),
        "compare": cmp8.to_dict("records"),
        "compare_text": cmp8t.to_dict("records"),
        "pairs": pairs8.head(15).to_dict("records"),
        "status": st8.to_dict("records"),
    }
    c8 = m8["counts"]
    for status in ("resolved", "ambiguous", "none"):
        led.prop(
            ag,
            "L8",
            f"Final country labels: units {status}",
            c8["by_status"].get(status, 0),
            c8["units"],
            L8 / "final/manifest.json",
            "countries",
        )
    led.prop(
        ag,
        "L8",
        "Text alone (before the registry country): units resolved",
        m8t["counts"]["by_status"]["resolved"],
        m8t["counts"]["units"],
        L8 / "text_only/manifest.json",
        "countries",
    )
    for row in cyr.to_dict("records"):
        if row["series"] == "network" and row["year"] in ("all", "2016-2025"):
            led.prop(
                ag,
                "L8",
                f"Network-series publications with a country, {row['year']}",
                int(row["with_a_country"]),
                int(row["publications"]),
                L8 / "final/coverage_by_year.csv",
                "countries",
            )
            led.prop(
                ag,
                "L8",
                f"Submitted parser on the same units: publications with a country, {row['year']}",
                int(row["submitted_with_a_country"]),
                int(row["publications"]),
                L8 / "final/coverage_by_year.csv",
                "countries",
            )
    led.add(
        "L8",
        "Units whose text country conflicts with the registry country (text kept, flagged)",
        n_(c8["units"]),
        n_(c8["conflicts"]),
        "",
        L8 / "final/manifest.json",
        "countries",
    )
    led.add(
        "L8",
        "Units naming sites in two countries (rightmost kept, flagged)",
        n_(c8["units"]),
        n_(c8["multi_site"]),
        "",
        L8 / "final/manifest.json",
        "countries",
    )
    for x in cmp8.to_dict("records"):
        led.prop(
            ag,
            "L8",
            f"Against the submitted parser on the same units: {x['move'].replace('_', ' ')}",
            int(x["units"]),
            c8["units"],
            L8 / "final/compare_submitted.csv",
            "countries",
        )

    # ---- L9 funders
    m9 = jread(L9 / "manifest.json")
    cv9 = jread(L9 / "coverage.json")
    cat9 = cread(L9 / "category_counts.csv")
    cmp9 = cread(L9 / "comparison_submitted.csv")
    why9 = cread(L9 / "comparison_reasons.csv")
    idr = cread(L9 / "identity_rejections.csv")
    gc9 = cread(L9 / "grant_country.csv")
    by9 = cread(L9 / "by_year.csv")
    gcy = cread(L9 / "grant_country_by_year.csv")
    led.read(L9 / "grant_country_by_year.csv")
    for p in (
        L9 / "coverage.json",
        L9 / "category_counts.csv",
        L9 / "comparison_submitted.csv",
        L9 / "comparison_reasons.csv",
        L9 / "identity_rejections.csv",
        L9 / "grant_country.csv",
        L9 / "by_year.csv",
        L9 / "report.md",
    ):
        led.read(p)
    v["l9"] = {
        "manifest": {k: m9[k] for k in ("rule_version", "built_at", "counts")}
        | {"commit": m9["commit"][:7]},
        "coverage": cv9,
        "categories": cat9.to_dict("records"),
        "compare": cmp9.to_dict("records"),
        "reasons": why9.to_dict("records"),
        "identity": idr.to_dict("records"),
        "grant_country": gc9.to_dict("records"),
        "by_year": by9.to_dict("records"),
        "class_by_year": class_by_year(gcy),
    }
    for x in cat9.to_dict("records"):
        if x["level"] == "category":
            led.prop(
                ag,
                "L9",
                f"{x['series'].capitalize()} series: {x['value']}",
                int(x["n"]),
                int(x["n_series"]),
                L9 / "category_counts.csv",
                "funders",
            )
    cmpc = cv9["comparison"]
    led.prop(
        ag,
        "L9",
        "May cohort: publications whose funder category changes against the submitted rule",
        cmpc["changed"],
        cmpc["compared"],
        L9 / "coverage.json",
        "funders",
    )
    led.prop(
        ag,
        "L9",
        "Publications the submitted rule called US federal that are not US federal",
        cmpc["submitted_us_federal_now_other"],
        cmpc["submitted_us_federal"],
        L9 / "coverage.json",
        "funders",
    )
    led.prop(
        ag,
        "L9",
        "The same, publications of 2025",
        cmpc["submitted_us_federal_2025_now_other"],
        cmpc["submitted_us_federal_2025"],
        L9 / "coverage.json",
        "funders",
    )
    led.add(
        "L9",
        "Grant entries counted / US federal",
        n_(cv9["entries_counted"]),
        n_(cv9["entries_us_federal"]),
        "",
        L9 / "coverage.json",
        "funders",
    )
    led.add(
        "L9",
        "Federal agency-name matches the identity check rejected (an entry naming two agencies counts under each)",
        "",
        n_(sum(int(x) for x in idr["n_entries"])),
        "",
        L9 / "identity_rejections.csv",
        "funders",
    )

    # ---- checks step (configuration read as data; its code is not imported)
    chk = yaml.safe_load(CFG_CHECKS.read_text())
    led.read(CFG_CHECKS)
    score_view = checks_score(ag, led, version)
    v["checks"] = {
        "cfg": checks_view(chk),
        "state": checks_state(ag, led, score_shown=score_view is not None),
        "l3b_checks": l3b["checks"],
    }
    if score_view is not None:
        v["checks"]["score_view"] = score_view

    # ---- analysis protocol and runs
    an = yaml.safe_load(CFG_ANALYSIS.read_text())
    led.read(CFG_ANALYSIS)
    runs = [json.loads(x) for x in (ANALYSIS / "runs.log").read_text().splitlines() if x.strip()]
    led.read(ANALYSIS / "runs.log")
    stages = []
    for x in runs:
        mp = ROOT / x["folder"] / "MANIFEST.json"
        mm = jread(mp)
        led.read(mp)
        if sha(mp) != x["manifest_sha256"]:
            sys.exit(f"{rel(mp)} differs from runs.log. Stopping.")
        stages.append(
            {
                "stage": x["stage"],
                "at": x["at"],
                "commit": x["commit"][:7],
                "folder": stage_folder(x["folder"]),
                "label": mm.get("label", ""),
                "protocol_sha256": x["analysis_protocol_sha256"],
                "steps": sorted(p.name for p in (ROOT / x["folder"]).iterdir() if p.is_dir()),
                "sensitivities": sorted(
                    p.name for p in (ROOT / x["folder"] / "a11_sensitivity").iterdir() if p.is_dir()
                )
                if (ROOT / x["folder"] / "a11_sensitivity").exists()
                else [],
                "overrides": mm.get("guards", {}).get("overrides_applied"),
                "deferred": mm.get("deferred", {}),
            }
        )
    per = cread(ANALYSIS / "audited/a1_a2_counts/periods.csv")
    led.read(ANALYSIS / "audited/a1_a2_counts/periods.csv")
    v["analysis"] = {
        "cfg": analysis_view(an),
        "stages": stages,
        "periods": per.to_dict("records"),
        "preview_d8": (ANALYSIS / "preview_d8").exists(),
    }

    # ---- deviations from the plan (the text is this record's; figures from the files above)
    dev_v2 = len(r["deviations"])
    v["deviations"] = deviations(v, dev_v2)
    v["quantified"] = led.rows
    v["files"] = sorted(led.files)
    v["pending"] = {
        "checks_scored": v["checks"]["state"]["score"] is not None,
        "allow_pending": allow_pending,
    }
    return scrub_tree(v)


def stage_folder(folder: str) -> str:
    """A stage folder from runs.log, named from the project root: the log may give it as an
    absolute path, which holds the user's home folder (a personal name on the record)."""
    return rel(ROOT / folder)


def scrub_tree(x):
    """Every text in the version 3 results with people named by role (record.json holds them)."""
    if isinstance(x, dict):
        return {k: scrub_tree(y) for k, y in x.items()}
    if isinstance(x, list | tuple):
        return [scrub_tree(y) for y in x]
    return scrub(x) if isinstance(x, str) else x


def checks_view(c: dict) -> dict:
    """What the record shows of config/checks_v2_1.yaml (read as data; its code is not imported)."""

    def g(*ks) -> str:
        d = c
        for k in ks:
            d = d.get(k, {}) if isinstance(d, dict) else {}
        return d if isinstance(d, str) else ""

    lean: dict = {}

    def find_lean(d, path=""):
        if isinstance(d, dict):
            for k, x in d.items():
                if "lean" in str(k).lower():
                    lean[f"{path}{k}"] = x if isinstance(x, str) else json.dumps(x)
                find_lean(x, f"{path}{k}.")

    find_lean(c)
    rd = c.get("reader", {}) or {}
    return {
        "status": str(c.get("status", "")),
        "reader": {
            k: str(rd.get(k, "")) for k in ("model", "effort", "tools", "batch_size", "concurrency")
        },
        "verdicts": {
            s: list((c.get(s) or {}).get("verdicts") or []) for s in ("country", "funder")
        },
        "texts": {
            "Alignment": g("reader", "alignment"),
            "Masking": g("reader", "masking"),
            "Institution verdicts": g("institution", "verdict_meaning"),
            "False merges and splits": (
                g("scoring", "false_merges") + " " + g("scoring", "false_splits")
            ).strip(),
            "Scoring": (g("scoring", "correct_share") + " " + g("scoring", "institution")).strip(),
            "Gates": g("scoring", "gates"),
            "Use of the human check": g("human", "use"),
        },
        "lean": lean,
    }


def statuses(d, out: list[str] | None = None) -> list[str]:
    """Every 'status' text in a block of the configuration, nested items included."""
    out = [] if out is None else out
    if isinstance(d, dict):
        if isinstance(d.get("status"), str):
            out.append(d["status"])
        for y in d.values():
            statuses(y, out)
    return out


def analysis_view(c: dict) -> dict:
    """What the record shows of config/analysis_v2_1.yaml: statuses, the acceptance, D8-1."""
    il = c["institution_level"]
    blocks = []
    for k, x in il.items():
        if not isinstance(x, dict) or k == "acceptance":
            continue
        stt = statuses(x)
        dec = sum(1 for s in stt if s.startswith("decided"))
        blocks.append({"block": k, "items": len(stt), "decided": dec, "proposed": len(stt) - dec})
    domain_blocks = [
        k
        for k in (
            "labels",
            "cohort",
            "windows",
            "units",
            "interdisciplinarity",
            "size_adjustment",
            "uncertainty",
            "domain_mixing",
            "groups",
            "sensitivity",
            "outputs",
        )
        if k in c
    ]
    return {
        "status": str(c.get("status", "")),
        "decided_on": str(c.get("decided_on", "")),
        "domain_blocks": domain_blocks,
        "deferred": list((c.get("sensitivity") or {}).get("deferred", [])),
        "deviation_d8_1": str(c["domain_mixing"]["permutation"].get("deviation_d8_1", "")),
        "il_written_on": str(il.get("written_on", "")),
        "il_accepted_by": str(il.get("accepted_by", "")),
        "il_status": str(il.get("status", "")),
        "acceptance": {k: str(x) for k, x in il["acceptance"].items()},
        "il_blocks": blocks,
    }


def class_by_year(g: pd.DataFrame) -> list[dict]:
    """Grant entries by PubMed grant-country class, 2016-2025, one row a year."""
    g = g.loc[g["year"].str.isdigit() & (g["year"].str[:4] >= "2016")].copy()
    g["n_entries"] = g["n_entries"].astype(int)
    t = g.pivot_table(
        index="year", columns="country_class", values="n_entries", aggfunc="sum", fill_value=0
    )
    t.columns = [str(c) for c in t.columns]
    return t.reset_index().to_dict("records")


def gold_and_validation(r: dict, led: Ledger) -> None:
    """The ledger rows of the gold standard and the domain validation, as versions 1 and 2 show
    them (formatted there once from counts or unrounded values)."""
    ra = OUT2 / "l7_gold/rater_agreement.json"
    for d in r["agreement_display"][:3]:
        led.add(
            "L7",
            d["label"],
            str(d["n"]),
            f"{d['agree']} ({d['pct']}); κ {d['kappa']} ({d['kappa_ci']})",
            d["ci"],
            ra,
            "overview",
        )
    o = r["settlement"]
    split = settlement_split(cread(GOLD_SET_V2))
    if split != {k: o[k] for k in split}:
        sys.exit(f"{rel(GOLD_SET_V2)} differs from this build's settlement. Stopping.")
    led.add(
        "L7",
        "Gold units settled jointly / disagreements settled to rater A's code / to rater B's",
        n_(len(r["gold_rows"])),
        f"{o['settled']} / {o['to_rater_a_code']} / {o['to_rater_b_code']}",
        "",
        GOLD_SET_V2,
        "settlement",
    )
    v2 = r["v2"]

    def kap(x, kci="kappa_ci95"):
        k = x.get(kci)
        return f"κ {x['kappa']:.2f}" + (f" ({k[0]:.2f}–{k[1]:.2f})" if k else "")

    rows = [
        (
            "First test: AI (version 2.0) vs the locked gold, random units",
            v2["first"]["random"],
            OUT2 / "l7_validation/first_test/validation.json",
            "revision",
        ),
        (
            "First test: AI (version 2.0) vs the locked gold, enriched units",
            v2["first"]["enriched"],
            OUT2 / "l7_validation/first_test/validation.json",
            "revision",
        ),
        (
            "Refinement check run of version 2.1 on the gold units (diagnostic: the codebook was fitted to them)",
            v2["refine"][1],
            OUT2 / "v2_1/refine_gold2/scores.json",
            "revision",
        ),
        (
            "Practice round 1: AI (version 2.1) vs rater A, new units",
            v2["rounds"][0]["agreement"],
            OUT2 / "l7_fresh/final_test/result.json",
            "practice",
        ),
        (
            "Practice round 2: AI (version 2.1) vs rater A, new units",
            v2["rounds"][1]["agreement"],
            OUT2 / "l7_fresh2/final_test/result.json",
            "practice",
        ),
        (
            "Final validation: AI (version 2.1) vs rater A, random units (the gate)",
            v2["final"]["random"],
            OUT2 / "l7_final/validation/result.json",
            "validation",
        ),
        (
            "Final validation: AI vs rater A, enriched units",
            v2["final"]["enriched"],
            OUT2 / "l7_final/validation/result.json",
            "validation",
        ),
        (
            "Final validation: AI vs rater A, all units",
            v2["final"]["all"],
            OUT2 / "l7_final/validation/result.json",
            "validation",
        ),
    ]
    for label, x, src, sec in rows:
        led.add(
            "L7",
            label,
            n_(x["n"]),
            f"{n_(x['agree'])} ({share(x['agree'], x['n'])}); {kap(x)}",
            ci(*x["agreement_ci95"]),
            src,
            sec,
        )
    for label, m, src in (
        (
            "Practice sample (version 2.1): the two Sonnet passes agreed",
            v2["run_fresh"],
            OUT2 / "v2_1/l5_fresh/metrics.json",
        ),
        (
            "Final validation set (version 2.1): the two Sonnet passes agreed",
            v2["run_final"],
            OUT2 / "v2_1/l5_final/metrics.json",
        ),
    ):
        if m:
            rp = m["reproducibility"]
            led.add(
                "L6",
                label,
                n_(rp["units_both_passes"]),
                f"{n_(rp['agree'])} ({share(rp['agree'], rp['units_both_passes'])}); κ {rp['kappa']:.3f}",
                ci(*rp["agreement_ci"]),
                src,
                "labeling",
            )


def log_entry_holds(text: str, start: str, words: str) -> bool:
    """Whether exactly one project-log entry starts with `start` and holds `words`."""
    entries = [ln for ln in text.splitlines() if ln.startswith(start)]
    return len(entries) == 1 and words in " ".join(entries[0].split())


def deviations(v: dict, dev_v2: int) -> list[dict]:
    if not log_entry_holds(TASKS.read_text(), *HAND_CHECKS_LOG):
        sys.exit(f"The {HAND_CHECKS_ENTRY} entry no longer holds the hand-check item. Stopping.")
    g = v["l3"]["gate"]["precision"]["correct_of_all_items"]
    acc = v["analysis"]["cfg"]["acceptance"]
    l1 = v["l1"]
    rows = [
        {
            "step": "L1",
            "plan": "Add the missing records of the second retrieval block by PMID.",
            "done": f"All {n_(l1['fetched'])} listed PMIDs were fetched; {n_(l1['fetched_new'])} were new to the corpus and {n_(l1['counts']['origin_l1_addition'])} of them, with an affiliation, entered the cohort; the rest were already in the May retrieval.",
            "reason": "A finding of the fetch, not a choice; the response letter reports the corrected count.",
            "when": "2026-11-25",
        },
        {
            "step": "L2, L5, L7",
            "plan": "The gold standard and the validation of the domain labels as planned (hand checks before the draw, two blind raters until both finish, gold held out from prompt tuning, the senior author's third review).",
            "done": f"{dev_v2} deviations, each with its reason, listed under Gold standard overview, Deviations and limits (unchanged from version 2).",
            "reason": "See that list.",
            "when": "2026-11-25 to 2026-11-27",
        },
        {
            "step": "Section 5, gate G1",
            "plan": "A one-page pilot report to the senior author, who agrees to scale up before the full run.",
            "done": "No report was sent; the whole-frame runs went ahead on the first author's decision, and the senior author is told in the e-mail with the revised draft.",
            "reason": "The first author's decision; the gate was closed as not needed.",
            "when": "2026-11-25; 2026-11-27",
        },
        {
            "step": "L3",
            "plan": "Curate by hand every unmatched name with five or more mentions.",
            "done": "No hand curation. An automatic second ROR pass and an Opus web search were decided first and then replaced by the local route below.",
            "reason": "Hand curation does not scale (the first author's words are quoted under Decisions).",
            "when": "2026-11-27",
        },
        {
            "step": "L3",
            "plan": "A second pass on the sub-segments of unmatched units.",
            "done": f"Piloted and rejected at its gate: {n_(g['k'])} of {n_(g['n'])} accepted matches judged correct ({share(g['k'], g['n'])}); the web search was dropped before any ran. The units the first round left were read twice by Opus without web access, looked up offline in the archived ROR dump, and given local IDs where ROR holds no record.",
            "reason": cap(scrub(v["l3"]["revised"]["revised"].get("second_pass", ""))) + ".",
            "when": "2026-11-27",
        },
        {
            "step": "L3, L8, L9",
            "plan": "Hand checks of the institution assignments, country labels and funder labels.",
            "done": "Opus reads every check item; the first author checks a random 50 of the institution items.",
            "reason": f"The first author's decision ({HAND_CHECKS_ENTRY}, item 5; no reason beyond the decision is recorded); on the lean path (28 Nov) the first author's 50 country and 50 funder items and the separate reading of the flagged country units were cut, and Opus alone reads those sets.",
            "when": "2026-11-27; 2026-11-28",
        },
        {
            "step": "L3",
            "plan": "The 100 most frequent institutions checked one by one.",
            "done": "Not part of the checks step as designed.",
            "reason": "No decision recorded.",
            "when": "",
        },
        {
            "step": "L3 gate (phase 2)",
            "plan": "Work does not move past the institution audit until it shows at least 95% correct.",
            "done": cap(scrub(acc.get("l3_gate", ""))) + ".",
            "reason": "Lean path: the analysis begins before the institution check is scored.",
            "when": "2026-11-28",
        },
        {
            "step": "A5 (D8)",
            "plan": "A prespecified unit-level permutation (decided 27 Nov, 11:25 CST).",
            "done": "The paper-level shuffle is the main reference (deviation D8-1); the unit-level one is reported beside it.",
            "reason": scrub(v["analysis"]["cfg"]["deviation_d8_1"]),
            "when": "2026-11-27",
        },
        {
            "step": "A4, A11",
            "plan": "The null model for every network window; the corresponding-author check (s12).",
            "done": f"A4: {scrub(acc.get('a4_null_windows', ''))}. s12: {scrub(acc.get('s12_corresponding_author', ''))}.",
            "reason": "Lean path.",
            "when": "2026-11-28",
        },
    ]
    sc = v["checks"].get("score_view")
    if sc and not sc["l3"]["met"]:
        at = next(k for k, x in enumerate(rows) if x["step"] == "L3 gate (phase 2)")
        rows.insert(at + 1, score_deviation(sc, acc.get("l3_gate", "")))
    return rows


def score_route_pattern(l3: dict) -> str:
    """Where the institution check's shortfall lies, from the per-route counts of the target's
    basis: the lowest route with its errors and weight, then the others."""
    b, routes = l3["basis"], l3["routes"]
    low = min(routes, key=lambda r: routes[r][b]["k"] / routes[r][b]["n"])
    x = routes[low]
    errs = ", ".join(
        f"{n_(c)} {k.replace('_', ' ')}"
        for k, c in sorted(x[b].get("counts", {}).items(), key=lambda kc: -kc[1])
        if k != "correct" and c
    )
    others = ", ".join(
        f"{ROUTES[r]} {n_(routes[r][b]['k'])} of {n_(routes[r][b]['n'])}"
        for r in routes
        if r != low
    )
    return (
        f"The lowest route is the {ROUTES[low]}: {n_(x[b]['k'])} of {n_(x[b]['n'])} correct"
        + (f" ({errs})" if errs else "")
        + f", and it holds {pct1(x['weight'])} of the units; {others}."
    )


def score_target_status(l3: dict) -> str:
    """The target's status as the score file states it ('proposed (plan L3)' reads
    'plan L3, proposed')."""
    m = re.fullmatch(r"(\w+) \(plan (\w+)\)", l3["target_status"])
    return f"plan {m.group(2)}, {m.group(1)}" if m else l3["target_status"]


def score_target_text(l3: dict) -> str:
    """E.g. 'at least 95% correct (plan L3, proposed)'."""
    return f"at least {pct0(l3['target'])} correct ({score_target_status(l3)})"


def score_result_text(l3: dict) -> str:
    """The score file's own sentence on the target, with its basis and interval."""
    w = l3["weighted"][l3["basis"]]
    return f"{l3['plainly'].rstrip('.')} ({l3['basis_text']}; 95% CI {ci(*w['ci95'])})."


def score_institution_text(l3: dict) -> str:
    """The institution check in a few sentences: the target's result, by route, the others."""
    b, w = l3["basis"], l3["weighted"]
    routes = ", ".join(
        f"{ROUTES[r]} {n_(x[b]['k'])} of {n_(x[b]['n'])}" for r, x in l3["routes"].items()
    )
    others = "; ".join(
        f"{WHO_LABEL[k]}: {pct1(w[k]['share'])} (95% CI {ci(*w[k]['ci95'])})"
        for k in ("opus", "first_author", "first_author_blind")
        if k != b
    )
    return f"{score_result_text(l3)} By route, {WHO_LABEL[b]}: {routes} correct. {cap(others)}."


def score_deviation(sc: dict, l3_gate: str) -> dict:
    """The deviation row for a missed institution target: the rule decided before results."""
    l3 = sc["l3"]
    m = re.search(
        r"if the [^,;]*?gate is missed, (.*?)(?:\s*\((?:question|the recommended)[^)]*\))?$",
        l3_gate,
    )
    rule = scrub(m.group(1) if m else l3_gate)
    op = l3["weighted"]["opus"]
    when = datetime.fromisoformat(sc["scored_at"].replace("Z", "+00:00"))
    when = when.astimezone(CENTRAL).strftime("%Y-%m-%d")
    return {
        "step": "L3 (institution check)",
        "plan": f"At least {pct0(l3['target'])} of the institution assignments correct ({score_target_status(l3)}).",
        "done": f"{score_result_text(l3)} Opus alone {pct1(op['share'])} (95% CI {ci(*op['ci95'])}). {score_route_pattern(l3)}",
        "reason": "The rule decided before any result was applied (config/analysis_v2_1.yaml, "
        f"institution_level.acceptance.l3_gate): {rule}.",
        "when": when,
    }


# ------------------------------------------------------------------ rendering


def frame(
    h, tid: str, rows: list[dict], cols: list[tuple[str, str]], pct_cols=(), filt=False
) -> str:
    """A table from records: (column, heading); counts get thousands separators, shares in
    pct_cols are shown as percentages."""
    body, num = [], set()
    for i, (c, _) in enumerate(cols):
        vals = [str(r.get(c, "")) for r in rows]
        if all(re.fullmatch(r"-?\d+(\.\d+)?(e-?\d+)?", x) or x == "" for x in vals) and any(vals):
            num.add(i)
    for r in rows:
        cells = []
        for i, (c, _) in enumerate(cols):
            x = r.get(c, "")
            s = "" if x is None else str(x)
            if c in pct_cols and s not in ("", "nan"):
                s = f"{100 * float(s):.1f}%"
            elif i in num and re.fullmatch(r"-?\d+", s) and "year" not in c:
                s = f"{int(s):,}"
            cells.append(h.E(s) if i in num else h.txt(scrub(s)))
        body.append(cells)
    return h.table(tid, [t for _, t in cols], body, num=num, filt=filt)


def cell_value(x) -> str:
    """A count with thousands separators; a share (a float of at most 1) as a percentage."""
    if isinstance(x, bool) or not isinstance(x, int | float):
        return str(x)
    if isinstance(x, float) and not x.is_integer():
        return f"{100 * x:.1f}%" if 0 <= x <= 1 else f"{x:,.2f}"
    return n_(x)


def kv(h, tid: str, d: dict, head=("Item", "Units"), label=lambda k: k.replace("_", " ")) -> str:
    rows = [[h.E(label(k)), h.E(cell_value(x))] for k, x in d.items()]
    return h.table(tid, list(head), rows, num={1})


def anchor_link(sid: str, text: str, E) -> str:
    return f'<a href="#{sid}">{E(text)}</a>' if sid else E(text)


def summary_section(h, r: dict, v: dict) -> str:
    E = h.E
    l1, l2, l3 = v["l1"], v["l2"], v["l3"]
    fin = r["v2"]["final"]["random"]
    au = v["domain"]["audit"]["adjudicated"]
    ac = l3["assemble"]
    covall = next(x for x in l3["coverage"] if x["basis"] == "ROR and local IDs")
    c8 = next(
        x for x in v["l8"]["coverage"] if x["series"] == "network" and x["year"] == "2016-2025"
    )
    cmp9 = v["l9"]["coverage"]["comparison"]
    cards = [
        (
            "Cohort",
            n_(l1["counts"]["cohort"]),
            f"records reconciled by PMID; {n_(l1['counts']['network_series'])} in the network series",
        ),
        (
            "Labeling units",
            n_(l2["s"]["units"]),
            f"from {n_(l2['s']['raw_strings'])} affiliation strings; no-loss failures {n_(l2['s']['no_loss_failures'])}",
        ),
        (
            "Domain validation",
            f"{fin['agree']} of {fin['n']}",
            f"AI (version 2.1) vs rater A on new random units; κ {h.k2(fin['kappa'])}",
        ),
        (
            "Human audit",
            f"{au['agree']} of {au['n']}",
            f"adjudicated labels confirmed by rater A; κ {h.k2(au['kappa'])}",
        ),
        (
            "Institutions",
            n_(ac["ror_institutions"] + ac["local_institutions"]),
            f"{n_(ac['ror_institutions'])} ROR records and {n_(ac['local_institutions'])} local IDs; {100 * float(covall['all_units_identified']):.1f}% of publications fully identified",
        ),
        (
            "Countries",
            f"{n_(c8['with_a_country'])} of {n_(c8['publications'])}",
            "network-series publications of 2016–2025 with a country",
        ),
        (
            "Funders",
            n_(cmp9["changed"]),
            f"of {n_(cmp9['compared'])} May publications change funding category",
        ),
    ]
    card_html = "".join(
        f'<div class="card"><span class="kicker">{E(k)}</span><span class="big">{E(x)}</span><span class="small">{E(s)}</span></div>'
        for k, x, s in cards
    )
    pts = v["points"]
    step_rows = []
    for s in v["steps"]:
        named = "; ".join(f"{p} {pts[p]}" for p in s["points"])
        extra = re.sub(r"^.*?\)\.\s*", "", s["addresses"]) if "our own" in s["addresses"] else ""
        step_rows.append(
            [
                f'<span class="code">{E(s["step"])}</span>',
                h.txt(s["title"]),
                h.txt(named + (f". {extra}" if extra else "")),
                E(s["status"]),
                anchor_link(s["section"], "go to section", E) if s["section"] else "",
            ]
        )
    q = v["quantified"]
    q_rows = [
        [
            E(x["step"]),
            h.txt(x["measure"]),
            E(x["n"]),
            E(x["value"]),
            E(x["ci95"]),
            f'<a href="#{x["section"]}">{E(x["section"])}</a><span class="dom"><code>{E(x["source"])}</code></span>',
        ]
        for x in q
    ]
    d_rows = [
        [
            E(x["date"]),
            E(x["time"]),
            E(x["who"]),
            h.txt(x["decision"]),
            h.txt(x["words"]),
            f"<code>{E(x['source'])}</code>",
        ]
        for x in v["decisions"]
    ]
    dv_rows = [
        [E(x["step"]), h.txt(x["plan"]), h.txt(x["done"]), h.txt(x["reason"]), E(x["when"])]
        for x in v["deviations"]
    ]
    toc = "".join(
        f'<li><a href="#{sid}">{E(label)}</a></li>'
        for sid, label, _ in r["pages_nav"][1]
        if sid != "summary"
    )
    n_dom = sum(1 for c in r["domains"] if c != "V23")
    return f"""
<section class="part" id="summary">
  <h2>Revision summary</h2>
  <p>After three reviews of the submitted analysis, every label it rested on was regenerated under
  one frozen protocol rather than corrected one at a time, and the analysis is re-run on the new
  labels only. The corpus was reconciled by PMID (L1); the affiliation strings were cleaned into
  labeling units with nothing but rule-matched text removed (L2); each unit was given a domain from
  a revised codebook of {n_dom} domains plus "Unit not specified", labeled twice by Claude Sonnet
  5.5 with Claude Opus 5.5 adjudication and validated against human labels (L4 to L7); each unit
  was resolved to an institution (L3) and a country (L8), and each publication to a funding
  category (L9). The analysis protocol was committed before any result it governs. This record
  documents every step from its saved outputs; each figure names its source file, whose SHA-256 is
  listed under Files.</p>
  <p class="note">{E(status_line(v))}</p>
  <div class="cards">{card_html}</div>
  <h3 id="contents">Contents</h3>
  <ol class="toc">{toc}</ol>
  <h3>What the revision re-did, and why</h3>
  <p>Each step of the revision plan (<code>docs/revision/REVISION_PLAN.md</code>) with the reviewer
  points it answers (the plan's Table 1, P1 to P{len(pts)}) and its status in the project's task
  list (<code>docs/revision/TASKS.md</code>) when this version was made.</p>
  {h.table("t-steps", ["Step", "What", "Reviewer points answered", "Status", "Section"], step_rows)}
  <h3 id="quantified">Every quantified result</h3>
  <p>Proportions carry Wilson 95% intervals unless the source gives another; κ is Cohen's kappa with
  the source's bootstrap interval. Every value is read from the file named beside it.</p>
  {h.table("t-quantified", ["Step", "Measure", "n", "Value", "95% CI", "Section and source"], q_rows, filt=True)}
  <h3 id="decisions">Decisions</h3>
  <p>Each decision as recorded in the project log, the standing instructions or the configuration,
  oldest first. Quoted words are the decider's own and are checked against the source when the
  record is built. Times are Central: the time of the decision where the log gives one, otherwise
  the time of the log entry that records it.</p>
  {h.table("t-decisions", ["Date", "Time", "Who", "Decision", "In the decider's words", "Source"], d_rows, filt=True)}
  <h3 id="plan-deviations">Deviations from the plan</h3>
  {h.table("t-plan-dev", ["Step", "The plan", "What was done", "Reason", "When"], dv_rows)}
</section>"""


def il_stages(v: dict) -> list[str]:
    """The institution-level analysis stages runs.log records (none before that stage ran)."""
    return [
        s["stage"]
        for s in (v.get("analysis") or {}).get("stages", [])
        if s["stage"] == "institutions"
    ]


def il_sentence(v: dict) -> str:
    if il_stages(v):
        return "An institution-level analysis stage is written (outputs_v2/analysis_v2_1/runs.log); its results are not shown in this version."
    return "No institution-level analysis result exists yet."


def score_status(sc: dict) -> str:
    """The summary's sentence on the scored checks."""
    sets = " ".join(f"{set_result_text(x)}" for x in sc["sets"].values())
    return (
        f"The checks were scored {central(sc['scored_at'])}. Institution assignments (L3): "
        f"{score_result_text(sc['l3'])} {sets}"
    )


def set_result_text(x: dict) -> str:
    """A country or funder check in one sentence, from the score file."""
    o = x["opus"]
    return (
        f"{x['label']} ({x['step']}): Opus alone {n_(o['k'])} of {n_(o['n'])} correct "
        f"({share(o['k'], o['n'])}, 95% CI {ci(*o['ci95'])}); {human_text(x)}; {x['gate']}."
    )


def status_line(v: dict) -> str:
    st = v["checks"]["state"]
    sc = v["checks"].get("score_view")
    if sc:
        return (
            "Version 4 adds the scored checks of the institution, country and funder labels "
            "(under Checks, with the decisions and the deviation that go with them) to version 3, "
            "which added this summary and the sections on the cohort, the labeling units, the "
            "whole-frame domain labels and their audit, institutions, countries, funders, the "
            "checks step and the analysis protocol; the gold-standard and validation sections are "
            f"those of version 2. {score_status(sc)} {il_sentence(v)}"
        )
    if st["score"]:
        chk = "The checks step has a score (outputs_v2/checks_v2_1/score/), not shown in this version."
    elif st["collected"]:
        chk = (
            "Opus's check readings are collected for "
            + ", ".join(sorted(st["collected"]))
            + (
                "; their verdicts are withheld until the first author's 50 institution items are imported, and nothing is scored."
                if st["verdicts_withheld"]
                else "; the first author's 50 institution items are imported and the scoring is pending."
            )
        )
    else:
        chk = "The check readings and their scoring are not in this version: no reading of the checks step had been collected when it was made."
    return (
        "Version 3 adds this summary and the sections on the cohort, the labeling units, the "
        "whole-frame domain labels and their audit, institutions, countries, funders, the checks "
        "step and the analysis protocol; the gold-standard and validation sections are those of "
        f"version 2. {chk} {il_sentence(v)}"
    )


def cohort_section(h, v: dict) -> str:
    E, l1 = h.E, v["l1"]
    c = l1["counts"]
    recon = [
        {
            "step": x["step"].replace("_", " "),
            "group": x["group"] if x["step"] == "retrieval" else x["group"].replace("_", " "),
            "n_pmids": x["n_pmids"],
            "note": x["note"],
        }
        for x in l1["recon"]
    ]
    rec = frame(
        h,
        "t-l1-recon",
        recon,
        [("step", "Step"), ("group", "Group"), ("n_pmids", "PMIDs"), ("note", "Note")],
    )

    def said(x) -> str:
        if isinstance(x, dict):
            return "; ".join(f"{k.replace('_', ' ')}: {said(y)}" for k, y in x.items())
        if isinstance(x, list):
            return ", ".join(str(y) for y in x)
        return str(x).replace("_", " ")

    rules = "".join(
        f"<li><b>{E(k.replace('_', ' '))}</b>: {E(said(x))}</li>"
        for k, x in l1["rules"].items()
        if k not in ("table", "series")
    )
    scr = l1["screen"]
    methods = kv(
        h,
        "t-l1-methods",
        scr["pairs_by_method"],
        ("Link between preprint and published version", "Pairs"),
    )
    p = l1["preprints"]
    second = l1["retrieval"].get("may2026_dp_2022-01-02_2025-12-31", 0)
    doi = "; ".join(
        f"PMID {x['duplicate_pmid']} kept as {x['kept_pmid']} (DOI {x['shared_dois']})"
        for x in l1["doi"]
    )
    return f"""
<section class="part" id="cohort">
  <h2>Cohort (L1)</h2>
  <p>The corpus is the May 2026 PubMed retrieval, kept as it was, plus the records fetched by PMID
  in November 2026 because the second retrieval block stopped at {n_(second)} records. Every PMID
  is reconciled from retrieval to analysis in one cohort table, with fixed rules for errata,
  retraction notices, preprints, meeting abstracts, DOI duplicates, retracted publications and
  records without an affiliation, and two series: the publication series for annual and geography
  counts, and the network series for every other analysis. Of the {n_(l1["fetched"])} fetched PMIDs,
  {n_(l1["fetched_new"])} were new to the corpus; the cohort table holds {n_(c["cohort"])} records,
  {n_(c["publication_series"])} in the publication series and {n_(c["network_series"])} in the
  network series. Built {E(h.central(l1["built_at"]))} at commit <code>{E(l1["commit"])}</code>.</p>
  {rec}
  <h3>Rules</h3>
  <ul class="plain">{rules}</ul>
  <h3>Preprint duplicate screen</h3>
  <p>Each preprint was matched to published records by the links PubMed records between them and by
  normalized title and first-author surname; {n_(scr["candidate_pairs"])} candidate pairs were found
  and all were checked by hand by rater A on a private page: {n_(p["yes"])} of {n_(p["pairs"])}
  answered duplicate, {n_(p["published_in_cohort"])} of them with the published version in the
  cohort (those preprints are removed everywhere; the others stay in the publication series only).
  DOI duplicates: {E(doi or "none")}. Names and titles are in the cohort files, not here.</p>
  {methods}
</section>"""


def units_section(h, v: dict) -> str:
    E, l2 = h.E, v["l2"]
    s, hc = l2["s"], l2["hc"]
    ra = l2["rater_a"]
    rows = [
        [
            f"Removal rules ({n_(s['handcheck_mappings_strings'])} strings)",
            n_(hc["mappings"]["rows"]),
            n_(ra["mappings"].get("yes", 0)),
            n_(ra["mappings"].get("no", 0)),
            n_(hc["mappings"]["agree"]),
        ],
        [
            f"Splits ({n_(s['handcheck_split_strings'])} strings)",
            n_(hc["splits"]["rows"]),
            n_(ra["splits"].get("yes", 0)),
            n_(ra["splits"].get("no", 0)),
            n_(hc["splits"]["agree"]),
        ],
        [
            "All",
            n_(hc["all"]["rows"]),
            n_(ra["mappings"].get("yes", 0) + ra["splits"].get("yes", 0)),
            n_(ra["mappings"].get("no", 0) + ra["splits"].get("no", 0)),
            n_(hc["all"]["agree"]),
        ],
    ]
    rf = l2["round1"]
    return f"""
<section class="part" id="units">
  <h2>Labeling units (L2)</h2>
  <p>Each PubMed affiliation string was cleaned into one or more labeling units by fixed rules
  that act token by token, and a string naming several complete affiliations was split; an
  automated check confirmed for every string that only rule-matched text was removed. The
  {n_(s["raw_strings"])} strings of {n_(s["publications_with_units"])} publications gave
  {n_(s["units"])} units ({n_(s["units_in_2016_2025"])} in 2016–2025); {n_(s["strings_split"])} strings
  were split, {n_(s["strings_without_unit"])} left no unit, and the no-loss check found
  {n_(s["no_loss_failures"])} failures. The rules, the hand check row by row and its flagged rows are
  in <a href="#cleaning">String cleaning and the hand check</a>.</p>
  <div class="cards">
    <div class="card"><span class="kicker">Units</span><span class="big">{n_(s["units"])}</span><span class="small">{n_(s["occurrence_rows"])} unit occurrences on publications; {n_(s["units_with_ror_id_in_text"])} carry a ROR ID in their text</span></div>
    <div class="card"><span class="kicker">Rule fix</span><span class="big">{n_(l2["final_strings"])}</span><span class="small">strings changed by the final rules, every one reviewed</span></div>
    <div class="card"><span class="kicker">Hand check</span><span class="big">{n_(hc["all"]["agree"])} of {n_(hc["all"]["rows"])}</span><span class="small">unit rows on which rater A and the blind AI second reading agreed</span></div>
  </div>
  <h3>Rule fix before the gold draw</h3>
  <p>A blind AI second reading of the hand-check sample and a scan of the whole frame found faults
  that led to a rule fix before the gold draw. Two AI readers then judged every string the first
  version of the fix changed ({n_(rf["strings"])}; final judgments:
  {E(", ".join(f"{k} {n_(x)}" for k, x in rf["final"].items()))}); the rules were tightened where a
  string got worse, and the final rules change {n_(l2["final_strings"])} strings
  ({E(", ".join(f"{k} {n_(x)}" for k, x in l2["final_changes"].items()))}), each reviewed and none judged
  worse.</p>
  <h3>Hand checks by rater A</h3>
  <p>Rater A (the first author) answered every hand-check row yes or no on a private page; the
  blind AI second reading had been saved before those answers were read. {n_(l2["recheck_unjudged"])}
  of the {n_(l2["recheck_rows"])} re-check rows (the sampled strings the rule fix changed) were not
  judged.</p>
  {h.table("t-l2-hc", ["Sample", "Unit rows", "Rater A yes", "Rater A no", "Both readers agree"], [[E(c) for c in x] for x in rows], num={1, 2, 3, 4})}
</section>"""


def domain_section(h, v: dict) -> str:
    E, d = h.E, v["domain"]
    m, au, an = d["metrics"], d["audit"], d["anchor"]
    rp = m["reproducibility"]
    runs = [
        [
            E(k.capitalize()),
            n_(m[k]["batches"]),
            n_(m[k]["done"]),
            n_(m[k]["calls"]),
            n_(m[k]["invalid"]),
            n_(m[k]["infra"]),
            n_(m[k]["failed"]),
            E(", ".join(m[k]["models"])),
            f"{m[k]['median_s']:.0f}",
        ]
        for k in ("pass1", "pass2", "adjudication")
    ]
    bc = frame(
        h,
        "t-full-code",
        d["by_code"],
        [
            ("code", "Code"),
            ("pass1", "Pass 1"),
            ("pass2", "Pass 2"),
            ("both", "Both"),
            ("either", "Either"),
            ("agreement_within_either", "Agreement within either"),
        ],
        pct_cols=("agreement_within_either",),
    )

    def arow(label, x):
        return [
            h.txt(label),
            n_(x["n"]),
            n_(x["agree"]),
            share(x["agree"], x["n"]),
            ci(*x["agreement_ci95"]),
            h.k2(x["kappa"]),
            h.kci(x.get("kappa_ci95")),
        ]

    a_rows = [arow("Rater A vs the adjudicated label", au["adjudicated"])]
    a_rows += [arow(f"Units sent for {k.replace('_', ' ')}", x) for k, x in au["by_route"].items()]
    a_rows += [
        arow("Rater A vs Sonnet pass 1 alone", au["rater_vs_pass1"]),
        arow("Rater A vs Sonnet pass 2 alone", au["rater_vs_pass2"]),
    ]
    pool = au["pool"]
    an_rows = []
    for lab, s in (
        ("Single-unit strings (headline)", an["primary"]),
        ("All determinate strings", an["secondary"]),
    ):
        for who, k in (("version 2.1 collapsed to version 1", "v2_1"), ("May 2026 labels", "may")):
            x = s[k]
            an_rows.append(
                [
                    h.txt(f"{lab}: {who}"),
                    n_(x["n"]),
                    n_(x["agree"]),
                    share(x["agree"], x["n"]),
                    ci(*x["agreement_ci95"]),
                    h.k2(x["kappa"]),
                    h.kci(x.get("kappa_ci95")),
                ]
            )
    pp = an["primary"]["paired"]
    return f"""
<section class="part" id="domain">
  <h2>Whole-frame domain labels and their audit (L5, L6, L7a)</h2>
  <p>Every unit was labeled under the frozen protocol version 2.1: two independent Claude Sonnet 5.5
  passes, each in its own batches and order, and Claude Opus 5.5 adjudication of every unit where
  the passes disagreed or either was unsure. The passes agreed on {n_(rp["agree"])} of
  {n_(rp["units_both_passes"])} units ({share(rp["agree"], rp["units_both_passes"])}, κ
  {rp["kappa"]:.3f}); {n_(m["final_status"]["adjudicated"])} units were adjudicated and
  {n_(m["final_status"]["unresolved"])} left unresolved (finished {E(h.central(d["generated"]))}). A
  human audit of {n_(au["n"])} adjudicated units, drawn at random outside every set used before,
  found rater A in agreement with the adjudicated label on {n_(au["adjudicated"]["agree"])}
  ({share(au["adjudicated"]["agree"], au["adjudicated"]["n"])}); rater A's code replaced the
  adjudicated one on the {n_(au["overrides"])} others in the audited analysis.</p>
  <h3>Labeling run, whole frame</h3>
  <p>Batches are re-run once when the output fails the schema; none failed twice. Units below the
  confidence threshold in either pass: {n_(rp["low_confidence_units"])}. Final labels:
  {E(", ".join(f"{k} {n_(x)}" for k, x in m["final_status"].items()))}.</p>
  {h.table("t-full-run", ["Stage", "Batches", "Done", "Calls", "Schema retries", "Infrastructure errors", "Failed twice", "Models recorded", "Median s a batch"], runs, num={1, 2, 3, 4, 5, 6, 8})}
  <h3>Agreement of the two passes by code</h3>
  <p>Units each pass gave the code, units both gave it, and units either gave it; agreement within
  either is both over either.</p>
  {bc}
  <h3 id="audit">Human audit of adjudicated labels (D4)</h3>
  <p>Drawn {E(h.central(d["audit_drawn_at"]))} (seed {E(str(d["audit_seed"]))}): {n_(au["n"])} simple random
  units from a pool of {n_(pool["pool"])} of the {n_(pool["adjudicated"])} adjudicated units (gold,
  pilot, smoke-test, practice, final-validation units and units shown beside a model label left out).
  Rater A labeled them blind to every model label and to why the unit was adjudicated; rater A's
  code stands where it differs. The {n_(au["unresolved_in_run_not_audited"])} units the adjudicator
  left unresolved were not audited and are reported separately. Bootstrap κ intervals:
  {n_(au["bootstrap"]["resamples"])} resamples, seed {E(str(au["bootstrap"]["seed"]))}.</p>
  {h.table("t-audit", ["Comparison", "n", "Agree", "%", "95% CI", "Kappa", "Kappa 95% CI"], a_rows, num={1, 2, 3, 4, 5, 6})}
  <h3>Historical anchor (L7a)</h3>
  <p>The May 2026 labels and the version 2.1 labels, collapsed to the version 1 domains through the
  signed-off crosswalk, were scored against the {n_(an["items"])}-string expert labels of the
  submission ({n_(an["scored"])} labeled, {n_(an["not_scored_blank"])} blank and not scored; a failed
  May request counts as a miss). Paired difference on single-unit strings, version 2.1 minus May:
  {100 * pp["v2_1_minus_may"]:+.1f} points (95% CI {100 * pp["v2_1_minus_may_ci95"][0]:+.1f} to
  {100 * pp["v2_1_minus_may_ci95"][1]:+.1f}), exact McNemar p = {pp["mcnemar_exact_p"]:.2f}: no
  detectable difference. {E(scrub(an["not_held_out"]))}</p>
  {h.table("t-anchor", ["Set and labels", "n", "Agree", "%", "95% CI", "Kappa", "Kappa 95% CI"], an_rows, num={1, 2, 3, 4, 5, 6})}
</section>"""


def institutions_section(h, v: dict) -> str:
    E, x = h.E, v["l3"]
    rules = "".join(f"<li><b>{E(k)}</b>: {E(t)}</li>" for k, t in x["rules"].items())
    pilot = frame(
        h,
        "t-ror-pilot",
        x["pilot"],
        [
            ("sample", "Pilot sample"),
            ("units", "Units"),
            ("matched", "Matched"),
            ("match_rate", "Share"),
            ("ci_low", "95% CI low"),
            ("ci_high", "95% CI high"),
            ("unresolved", "Unresolved"),
        ],
        pct_cols=("match_rate", "ci_low", "ci_high"),
    )
    vc = ("correct", "wrong_level", "wrong_institution", "unsure")
    pc_rows = []
    for r in x["pilot_check"]:
        n = sum(int(r.get(c, 0)) for c in vc)
        what = "ROR's match" if r["ror_status"] == "matched" else "ROR's unchosen top candidate"
        pc_rows.append(
            [E(f"{r['sample']}, {r['ror_status']}"), E(what), *[n_(r.get(c, 0)) for c in vc], n_(n)]
        )
    pc = h.table(
        "t-ror-check",
        ["Pilot units", "Judged", "Correct", "Wrong level", "Wrong institution", "Unsure", "n"],
        pc_rows,
        num={2, 3, 4, 5, 6},
    )
    a = x["all"]
    allt = frame(
        h,
        "t-ror-all",
        [a | {"group": "all units"}, *x["all_cr"]],
        [
            ("group", "Group"),
            ("units", "Units"),
            ("matched", "Matched"),
            ("match_rate", "Share"),
            ("ci_low", "95% CI low"),
            ("ci_high", "95% CI high"),
            ("unresolved", "Unresolved"),
            ("no_candidates", "No candidates"),
            ("pubs", "Unit-publication pairs"),
            ("pubs_matched", "Pairs matched"),
        ],
        pct_cols=("match_rate", "ci_low", "ci_high"),
    )
    pert = frame(
        h,
        "t-ror-period",
        x["all_period"],
        [
            ("group", "Period"),
            ("units", "Units"),
            ("matched", "Matched"),
            ("match_rate", "Share"),
            ("ci_low", "95% CI low"),
            ("ci_high", "95% CI high"),
        ],
        pct_cols=("match_rate", "ci_low", "ci_high"),
    )
    p2 = frame(
        h,
        "t-pass2",
        x["pass2"],
        [
            ("sample", "Pilot leftovers"),
            ("units", "Units"),
            ("units_sent", "Sent"),
            ("accepted", "Accepted"),
            ("accept_rate", "Share accepted"),
            ("still_unmatched", "Still unmatched"),
        ],
        pct_cols=("accept_rate",),
    )
    gate = x["gate"]
    gv = ", ".join(f"{k.replace('_', ' ')} {n_(n)}" for k, n in gate["verdict_counts"].items())
    gp = gate["precision"]["correct_of_all_items"]
    loc = x["local"]
    use_rows = [
        [
            E(k),
            n_(u["calls"]),
            n_(u["calls_ok"]),
            n_(u["calls_invalid_output"]),
            n_(u["calls_infra_error"]),
            n_(u["units_answered"]),
            f"{u['wall_s'] / 3600:.2f}",
            n_(u["web_search_requests"] + u["web_fetch_requests"]),
            f"{u['cost_usd_notional']:.2f}",
            E(", ".join(sorted(u["models_used"]))),
        ]
        for k, u in loc["usage"].items()
    ]
    use = h.table(
        "t-local-use",
        [
            "Reading",
            "Calls",
            "Valid",
            "Failed the output check",
            "Infrastructure errors",
            "Items answered",
            "Wall hours",
            "Web requests",
            "Notional US$",
            "Models recorded",
        ],
        use_rows,
        num={1, 2, 3, 4, 5, 6, 7, 8},
    )
    agr = kv(h, "t-local-agree", loc["agreement_r1_r2_percent"], ("Readings r1 and r2", "Units"))
    fin = x["finalize"]
    settle = kv(
        h, "t-local-settle", fin["settle_matches"], ("The settle reading's answer matched", "Units")
    )
    found = kv(h, "t-local-found", loc["found_by"], ("Offline ROR link found by", "Units"))
    via = kv(h, "t-local-via", loc["link_via"], ("Name that found the link", "Units"))
    fam = kv(
        h, "t-local-family", loc["family_rule_decisions"], ("Multi-campus family rule", "Units")
    )
    mc = x["merge"]
    merges = kv(
        h,
        "t-local-merge",
        {
            k: mc[k]
            for k in (
                "local_keys",
                "pairs",
                "pairs_both_same",
                "pairs_one_reading_same",
                "pairs_merged",
                "member_keys_merged",
                "local_ids",
                "conflict_components",
                "conflict_keys",
            )
        },
        ("Merge step", "Count"),
    )
    sizes = kv(
        h,
        "t-local-sizes",
        loc["merge_component_sizes"],
        ("Keys in a candidate group", "Groups"),
        label=str,
    )
    route = frame(
        h,
        "t-l3-route",
        x["by_route"],
        [("route", "Route"), ("units", "Units"), ("pubs", "Unit-publication pairs")],
    )
    cov = frame(
        h,
        "t-l3-cov",
        x["coverage"],
        [
            ("basis", "Institutions counted"),
            ("publications", "Publications"),
            ("at_least_one_unit_identified", "At least one unit identified"),
            ("all_units_identified", "Every unit identified"),
        ],
        pct_cols=("at_least_one_unit_identified", "all_units_identified"),
    )
    cols = [c for c in x["period"][0] if c != "period"]
    per = frame(
        h,
        "t-l3-period",
        x["period"],
        [("period", "Period"), *[(c, c.replace("_", " ")) for c in cols]],
    )
    cr = frame(
        h,
        "t-l3-cr",
        x["common_rare"],
        [("freq", "Units"), *[(c, c.replace("_", " ")) for c in cols]],
    )
    rev_rows = []
    when = {
        "revised": "2026-11-27, 15:30 CST",
        "revised_2": "2026-11-27, 18:09 CST",
        "revised_3": "2026-11-27, 23:20 CST",
        "revised_4": "2026-11-28, by 05:57 CST",
    }
    for blk, items in x["revised"].items():
        for k, t in items.items():
            if k == "status":
                continue
            rev_rows.append(
                [
                    f'<span class="code">{E(blk)}</span>',
                    E(when[blk]),
                    E(k.replace("_", " ")),
                    h.txt(t),
                ]
            )
    revt = h.table("t-l3-rules", ["Block", "Decided", "Rule", "As recorded"], rev_rows, filt=True)
    lim = "".join(f"<li>{E(t)}</li>" for t in x["limitations"])
    vd = x["validation"]
    st = v["checks"]["state"]["collected"].get("institution")
    sc = v["checks"].get("score_view")
    target = x["gate_text"]
    if sc:
        target = (
            f"{score_target_text(sc['l3'])}; the merge and duplicate checks are not reported, "
            f"by the first author's decision ({MERGE_SPLIT_ENTRY})"
        )
        vstate = f"Scored {central(sc['scored_at'])}: {score_institution_text(sc['l3'])} Details under Checks."
    elif st and st["withheld"]:
        vstate = f"Opus's reading of {n_(st['n'])} items is collected; its verdicts are withheld until the first author's 50 are imported (the checks step keeps them off screen while he rates), and nothing has been scored."
    elif st:
        scored = (
            "the score is written (outputs_v2/checks_v2_1/score/), not shown in this version"
            if v["checks"]["state"]["score"]
            else "the scoring is pending"
        )
        vstate = f"Opus's reading is collected ({E(', '.join(f'{k.replace(chr(95), chr(32))} {n_(n)}' for k, n in st['counts'].items()))}); the first author's 50 are imported; {scored}."
    else:
        vstate = "The validation reading and its scoring are not in this version: when it was made, no reading of the 300 items had been collected and nothing had been scored."
    oa = x["openalex"]
    oa_state = (
        f"compare outputs present ({E(', '.join(oa['compare']))}), not shown in this version"
        if oa["compare"]
        else "the comparison with the final institution table had not been written when this version was made"
    )
    steps = "; ".join(f"{s} {h.central(t)} (commit {c})" for s, t, c in x["steps_written"])
    return f"""
<section class="part" id="institutions">
  <h2>Institutions (L3)</h2>
  <p>Every unit was resolved to an institution, keeping the unit beneath it as a second level.
  ROR's affiliation matcher, queried against one dated release ({E(x["release"]["expected"])}), matched
  {n_(a["matched"])} of {n_(a["units"])} units ({share(int(a["matched"]), int(a["units"]))}) in a first
  round. An automatic second pass was piloted and rejected at its gate; the units the first round
  left were instead read twice by Claude Opus 5.5 without web access, settled where the readings
  differed, normalized, looked up offline in the archived ROR dump, and given local IDs where ROR
  holds no record, with a two-reading check of near-duplicate local names. Of the
  {n_(x["assemble"]["units"])} units, {n_(x["assemble"]["by_id_kind"]["ror"])} have a ROR ID,
  {n_(x["assemble"]["by_id_kind"]["local"])} a local ID and {n_(x["assemble"]["by_id_kind"]["none"])}
  no identifiable institution.</p>
  <h3>Rules written before matching</h3>
  <p>Decided before the pilot (<code>config/institutions_v2_1.yaml</code>):</p>
  <ul class="plain">{rules}</ul>
  <h3>First ROR round: pilot</h3>
  <p>A pilot of random units, common units (five or more publications) and units carrying a ROR
  ID in their text came first. Acceptance is ROR's chosen match only; rate limit
  {n_(x["rate_limit"]["requests"])} requests per {n_(x["rate_limit"]["window_seconds"])} seconds.</p>
  {pilot}
  <h3>AI check of the pilot</h3>
  <p>Diagnostic only, not the plan's audit: two blind Opus readers judged each of the
  {n_(x["pilot_check_src"]["n"])} non-direct pilot units and agreed on {n_(x["pilot_check_src"]["agreed"])};
  a judge settled {n_(x["pilot_check_src"]["judge"])}. For a unit ROR left unmatched, the verdict is on
  ROR's unchosen top candidate, which was rarely right, so top candidates were not accepted.</p>
  {pc}
  <h3>First ROR round: all units</h3>
  <p>{n_(x["requests"]["requests_sent"])} requests, {n_(x["requests"]["requests_200"])} answered,
  median {x["requests"]["median_elapsed_s"]:.2f} s; run {E(h.central(x["first_round_time"][0]))} to
  {E(h.central(x["first_round_time"][1]))}; records modified after the release date:
  {n_(x["release"]["records_modified_after_release_date"])}. Known-answer check: of the
  {n_(x["direct"]["units_with_ror_id"])} units carrying a ROR ID (matched directly by it), the
  affiliation matcher chose a record for {n_(x["direct"]["affiliation_matched"])}, the same ID for
  {n_(x["direct"]["affiliation_same_id"])}.</p>
  {allt}
  {pert}
  <h3>Second ROR pass: pilot and gate</h3>
  <p>The pass queried organization-named segments of the pilot's leftovers with a site-country
  check. Two blind Opus readers judged the accepted matches ({gate["verdicts"]["agreement"]["agreed"]}
  of {gate["verdicts"]["agreement"]["items"]} agreed, a third reading settled the rest): {E(gv)};
  {n_(gp["k"])} of {n_(gp["n"])} correct ({share(gp["k"], gp["n"])}, 95% CI {ci(gp["ci_low"], gp["ci_high"])}).
  Decision recorded {E(h.central(gate["recorded_at"]))}: <b>{E(gate["decision"])}</b>; the full second
  pass was not run.</p>
  {p2}
  <h3>Local route: the readings</h3>
  <p>Two independent Opus readings (r1, r2) of the {n_(fin["units"])} units, with no tools and no web
  access; each answer copies the start of its unit's text, so a shifted answer fails its batch. A
  settle reading decided the {n_(sum(fin["settle_matches"].values()))} units where they differed.
  Every call recorded the requested model; the small internal call Claude Code makes is also
  listed. Costs are notional (the subscription's usage). Steps written: {E(steps)}.</p>
  {use}
  {agr}
  {settle}
  <h3>Local route: offline lookup, local IDs and merges</h3>
  <p>{n_(fin["identifiable"])} of {n_(fin["units"])} units name an identifiable institution;
  {n_(x["resolve"]["offline_ror_links"])} were linked offline to a ROR record of the archived dump,
  and {n_(x["resolve"]["local_units"])} took local keys ({n_(mc["local_keys"])} keys). Near-duplicate
  keys were read in pairs by two merge readings, and a group merged only when every pair was read
  same by both, leaving {n_(mc["local_ids"])} local IDs.</p>
  {found}
  {via}
  {fam}
  {merges}
  {sizes}
  <h3>Assembled institution table</h3>
  <p>Every unit's institution by route; {n_(x["assemble"]["ror_institutions"])} ROR institutions and
  {n_(x["assemble"]["local_institutions"])} local institutions hold units.</p>
  {route}
  {cov}
  {per}
  {cr}
  <h3>Rules decided by the first author</h3>
  <p>The blocks of <code>config/institutions_l3b_v2_1.yaml</code> that changed the route and the
  local route's rules, each decided before the production step it governs; the recorded wording
  (people by role), with the sample evidence it cites.</p>
  {revt}
  <h3>Known limits</h3>
  <ul class="plain">{lim}</ul>
  <h3>Validation draw and its status</h3>
  <p>Drawn {E(h.central(vd["written_at"]))}: {n_(vd["counts"]["items"])} assignments, by route
  {E(", ".join(f"{k.replace('_', ' ')} {n_(n)}" for k, n in vd["counts"]["by_route"].items()))} (seed
  {E(str(vd["draw"]["seed"]))}; the {n_(vd["draw"]["excluded_test_units"])} units of the scratch test left
  out); {n_(vd["counts"]["human"])} of them for the first author
  ({E(", ".join(f"{k.replace('_', ' ')} {n_(n)}" for k, n in vd["counts"]["human_by_route"].items()))}).
  Verdicts: {E(", ".join(x["validation_cfg"]["verdicts"]))}. Target: {E(target)}. {E(vstate)}</p>
  <h3>OpenAlex cross-check</h3>
  <p>Fetched {E(h.central(oa["started"]))} to {E(h.central(oa["finished"]))}: {n_(oa["status"]["answered"])}
  of {n_(oa["status"]["pmids"])} network-series PMIDs answered in {n_(oa["requests"])} requests, no key
  and no contact address. Status: {E(oa_state)}.</p>
</section>"""


def countries_section(h, v: dict) -> str:
    E, x = h.E, v["l8"]
    f, t = x["final"], x["text"]
    cov = [
        r
        for r in x["coverage"]
        if r["series"] == "network"
        and (r["year"] in ("all", "2016-2025") or r["year"].isdigit() and int(r["year"]) >= 2016)
    ]
    covt = frame(
        h,
        "t-l8-cov",
        cov,
        [
            ("year", "Year"),
            ("publications", "Publications"),
            ("share_with_a_country", "With a country"),
            ("share_all_units_resolved", "Every unit resolved"),
            ("submitted_share_with_a_country", "Submitted parser, with a country"),
        ],
        pct_cols=(
            "share_with_a_country",
            "share_all_units_resolved",
            "submitted_share_with_a_country",
        ),
    )
    cmp = frame(
        h,
        "t-l8-cmp",
        x["compare"],
        [
            ("move", "Against the submitted parser"),
            ("units", "Units"),
            ("unit_publication_pairs", "Unit-publication pairs"),
            ("share_of_units", "Share of units"),
        ],
        pct_cols=("share_of_units",),
    )
    cmpt = frame(
        h,
        "t-l8-cmpt",
        x["compare_text"],
        [
            ("move", "Text alone vs submitted"),
            ("units", "Units"),
            ("share_of_units", "Share of units"),
        ],
        pct_cols=("share_of_units",),
    )
    pairs = frame(
        h,
        "t-l8-pairs",
        x["pairs"],
        [
            ("submitted", "Submitted"),
            ("new_parser", "New"),
            ("units", "Units"),
            ("unit_publication_pairs", "Unit-publication pairs"),
        ],
    )
    st = frame(
        h,
        "t-l8-status",
        x["status"],
        [
            ("status", "Status"),
            ("source", "Source"),
            ("text_level", "Level named"),
            ("conflict", "Registry conflict"),
            ("multi_site", "Two sites"),
            ("units", "Units"),
        ],
    )
    tg = x["target"]
    if not (tg["all"]["meets_target"] and tg["2016-2025"]["meets_target"]):
        sys.exit("The L8 target is missed; the text says it is met. Stopping.")
    below = ", ".join(tg["years_below_target"]) or "none"
    ca = next(r for r in x["coverage"] if r["series"] == "network" and r["year"] == "all")
    cp = next(r for r in x["coverage"] if r["series"] == "network" and r["year"] == "2016-2025")
    sett = "".join(
        f"<li><b>{E(k.replace('_', ' '))}</b>: {E(s)}</li>" for k, s in x["settings"].items()
    )
    return f"""
<section class="part" id="countries">
  <h2>Countries (L8)</h2>
  <p>Each unit's country was re-derived with a rewritten parser that uses explicit names and aliases
  and no fuzzy matching, taking the reported site (the last place the text names); where the text
  names no place, the country of the unit's registry record is used where it is consistent with
  the text, and conflicts keep the text and are flagged. Of {n_(f["units"])} units,
  {n_(f["by_status"]["resolved"])} are resolved ({share(f["by_status"]["resolved"], f["units"])}),
  {n_(f["by_status"].get("ambiguous", 0))} ambiguous and {n_(f["by_status"].get("none", 0))} without a
  country; by text alone {n_(t["by_status"]["resolved"])} were resolved. Network-series publications
  with a country: {n_(ca["with_a_country"])} of {n_(ca["publications"])} in all years and
  {n_(cp["with_a_country"])} of {n_(cp["publications"])} in 2016–2025, against a target of
  {100 * tg["target"]:.0f}% ({E(tg["status"])}, met in both); years below it: {E(below)}.</p>
  <ul class="plain">{sett}</ul>
  {st}
  <h3>Coverage, network-series publications</h3>
  {covt}
  <h3>Against the submitted parser</h3>
  <p>Both read the same cleaned units, so the submitted parser's e-mail fault is not in this
  comparison. Final stage written {E(h.central(x["written"][0]))} (commit {E(x["written"][1])}); text
  stage {E(h.central(x["written"][2]))} (commit {E(x["written"][3])}). Conflicts with the registry
  country: {n_(f["conflicts"])}; units naming sites in two countries: {n_(f["multi_site"])}; sites settled
  only by a name's usual reading: {n_(f["site_by_usual_reading"])}.</p>
  {cmp}
  {cmpt}
  <h3>Largest moves (submitted to new)</h3>
  {pairs}
</section>"""


def funders_section(h, v: dict) -> str:
    E, x = h.E, v["l9"]
    cv = x["coverage"]
    ps = cv["publication_series"]
    cmpc = cv["comparison"]
    cats = frame(
        h,
        "t-l9-cat",
        x["categories"],
        [
            ("series", "Series"),
            ("level", "Level"),
            ("value", "Category"),
            ("n", "Publications"),
            ("share", "Share"),
            ("n_series", "Series size"),
        ],
        pct_cols=("share",),
    )
    cmp = frame(
        h,
        "t-l9-cmp",
        x["compare"],
        [
            ("submitted", "Submitted rule"),
            ("new", "New rule"),
            ("n", "Publications"),
            ("changed", "Changed"),
        ],
    )
    why = frame(
        h,
        "t-l9-why",
        x["reasons"],
        [
            ("transition", "Change"),
            ("reason", "Reason"),
            ("n_pubs", "Publications"),
            ("n_pubs_primary", "Counted once"),
        ],
    )
    idt = frame(
        h,
        "t-l9-id",
        x["identity"],
        [
            ("agency", "Agency"),
            ("reason", "Identity check"),
            ("n_entries", "Entries"),
            ("n_pubs", "Publications"),
            ("n_entries_still_us_federal", "Entries still US federal"),
        ],
    )
    gc = frame(
        h,
        "t-l9-gc",
        x["grant_country"],
        [
            ("grant_country", "PubMed grant country"),
            ("n_entries", "Entries"),
            ("n_pubs", "Publications"),
            ("n_us_federal_entries", "US federal entries"),
            ("share_of_entries", "Share of entries"),
        ],
        pct_cols=("share_of_entries",),
    )
    yrs = [
        r
        for r in x["by_year"]
        if r["series"] == "publication" and r["year"].isdigit() and int(r["year"]) >= 2016
    ]
    by = frame(
        h,
        "t-l9-year",
        yrs,
        [
            ("year", "Year"),
            ("n_pubs", "Publications"),
            ("n_with_grant", "With a grant"),
            ("share_with_grant", "Share with a grant"),
            ("n_us_federal", "US federal"),
            ("share_us_federal_of_grant_bearing", "US federal, of grant-bearing"),
            ("n_with_grant_country_recorded", "Grant country recorded"),
        ],
        pct_cols=("share_with_grant", "share_us_federal_of_grant_bearing"),
    )
    cls = [c for c in (x["class_by_year"][0] if x["class_by_year"] else {}) if c != "year"]
    cby = frame(
        h,
        "t-l9-class-year",
        x["class_by_year"],
        [("year", "Year"), *[(c, f"Entries: {c}") for c in cls]],
    )
    m = x["manifest"]
    return f"""
<section class="part" id="funders">
  <h2>Funders (L9)</h2>
  <p>Each publication's funding category was re-derived from PubMed's grant field with whole-word
  matching of US federal agency names and acronyms, PubMed's grant-country field, and a check of
  each federal agency's identity; publications with no grant are labeled "no grant recorded in
  PubMed". In the publication series, {n_(ps["with_grant"])} of {n_(ps["n"])} publications record a
  grant. Against the submitted rule, re-run from the same entries (it reproduces
  {n_(cmpc["submitted_rule_reproduced"])} of {n_(cmpc["may_publications"])} submitted labels),
  {n_(cmpc["changed"])} publications change category; of the {n_(cmpc["submitted_us_federal"])} the
  submitted rule called US federal, {n_(cmpc["submitted_us_federal_now_other"])} are not
  ({n_(cmpc["submitted_us_federal_2025_now_other"])} of {n_(cmpc["submitted_us_federal_2025"])} in 2025),
  mostly acronyms matched inside longer words. Rule {E(m["rule_version"])}, written
  {E(h.central(m["built_at"]))} (commit {E(m["commit"])}).</p>
  {cats}
  <h3>Against the submitted rule</h3>
  {cmp}
  {why}
  <h3>Identity check of federal agency names</h3>
  <p>One row per agency and reason, counting the grant entries in which that agency's name was
  rejected; an entry naming two agencies (an NIH and an HHS match, say) is counted in each row,
  so the rows do not add up to a count of entries.</p>
  {idt}
  <h3>Grant reporting by year (publication series, 2016–2025)</h3>
  {by}
  <h3>PubMed's grant-country field</h3>
  <p>Counted by grant entry. NLM fills this field mainly for the funders it curates, most of them US
  agencies, so it describes the grant records, not the publications' countries; grant reporting by
  the publications' own countries needs the L8 labels and is an analysis step (A10). Grant lines
  {n_(cv["grant_lines"])}; distinct entries {n_(cv["entries_distinct"])}; counted {n_(cv["entries_counted"])}.</p>
  {gc}
  {cby}
</section>"""


def checks_section(h, v: dict) -> str:
    E = h.E
    c = v["checks"]["cfg"]
    l3c = v["checks"]["l3b_checks"]
    rd = c["reader"]
    inst_verdicts = v["l3"]["validation_cfg"]["verdicts"]
    sets = [
        [
            "Institution assignments",
            n_(l3c["institutions"]["n"]),
            "by route: "
            + ", ".join(
                f"{k.replace('_', ' ')} {n_(x)}"
                for k, x in v["l3"]["validation_cfg"]["strata"].items()
            ),
            n_(l3c["institutions"]["human_n"]),
            ", ".join(inst_verdicts),
        ],
        [
            "Country labels",
            n_(l3c["countries"]["n"]),
            "simple random over all units",
            "none (cut on the lean path)",
            ", ".join(c["verdicts"]["country"]),
        ],
        [
            "Funder categories",
            n_(l3c["funders"]["n"]),
            "simple random over grant-bearing publications",
            "none (cut on the lean path)",
            ", ".join(c["verdicts"]["funder"]),
        ],
    ]
    sc = v["checks"].get("score_view")
    # once scored, the merge and duplicate design says it is not reported
    unreported = (
        {
            "False merges and splits": f" (as designed; not reported, by the first author's decision, {MERGE_SPLIT_ENTRY})"
        }
        if sc
        else {}
    )
    texts = "".join(
        f"<li><b>{E(k)}</b>{E(unreported.get(k, ''))}: {E(t)}</li>"
        for k, t in c["texts"].items()
        if t
    )
    lean_html = "".join(f"<li><b>{E(k)}</b>: {E(t)}</li>" for k, t in c["lean"].items())
    st = v["checks"]["state"]
    if sc:
        state = score_html(h, sc)
    elif st["collected"] and st["verdicts_withheld"]:
        rows = [[E(s), n_(rec["n"])] for s, rec in st["collected"].items()]
        state = (
            "<p>Opus's readings are collected for the sets below. Their verdicts are withheld "
            "until the first author's 50 institution items are imported, as the checks step "
            "keeps every verdict off screen while he rates; nothing has been scored.</p>"
            + h.table("t-checks-got", ["Set", "Items read"], rows, num={1})
        )
    elif st["collected"]:
        rows = [
            [
                E(s),
                n_(rec["counts"].get("correct", 0)),
                E(", ".join(f"{k} {n_(n)}" for k, n in rec["counts"].items())),
                n_(rec["n"]),
            ]
            for s, rec in st["collected"].items()
        ]
        state = (
            "<p>Opus's readings (Opus alone; the first author's 50 institution items are imported and are not shown here):</p>"
            + h.table("t-checks-got", ["Set", "Correct", "All verdicts", "n"], rows, num={1, 3})
        )
        for s, rec in st["collected"].items():
            if rec.get("by_route"):
                state += h.table(
                    f"t-checks-{s}-route",
                    ["Route", "Verdicts"],
                    [
                        [E(k), E(", ".join(f"{a} {n_(b)}" for a, b in d.items()))]
                        for k, d in rec["by_route"].items()
                    ],
                )
    else:
        state = "<p><b>Not in this version.</b> When it was made, the checks step had collected no reading and scored nothing: no Opus verdict and no human verdict exists in its records.</p>"
    return f"""
<section class="part" id="checks">
  <h2>{"The checks step and its results" if sc else "The checks step (as designed)"}</h2>
  <p>Plan steps L3, L8 and L9 end with checks of the labels. Opus ({E(rd["model"])}) reads every
  check item without tools, blind to how the label was reached, and gives a verdict with a short
  reason; the first author checks a random 50 of the institution items on a private page, and his
  verdict stands where the two differ. On the lean path the first author's 50 country and 50 funder
  items and the separate reading of the flagged country units were cut, so Opus alone reads those
  sets (a deviation from the plan's hand checks and from the decision of 27 November). Settings:
  <code>config/checks_v2_1.yaml</code> (status {E(c["status"])}).</p>
  {h.table("t-checks-sets", ["Set", "Items Opus reads", "Draw", "First author checks", "Verdicts"], [[E(x) for x in row] for row in sets], num={1})}
  <ul class="plain">
    <li><b>Reader</b>: {E(rd["model"])}, effort {E(rd["effort"])}, tools {E(rd["tools"])}, {E(rd["batch_size"])} items a batch, {E(rd["concurrency"])} at a time; billed to the subscription.</li>
    {texts}
  </ul>
  {f'<h3>Lean-path entries in the settings</h3><ul class="plain">{lean_html}</ul>' if lean_html else ""}
  {"" if sc else "<h3>Status</h3>"}
  {state}
</section>"""


def score_html(h, sc: dict) -> str:
    """The scored checks (version 4 on), every figure from the score file."""
    E, l3 = h.E, sc["l3"]
    b, w = l3["basis"], l3["weighted"]

    def kn(y: dict) -> str:
        return f"{n_(y['k'])} of {n_(y['n'])} ({share(y['k'], y['n'])}; {ci(*y['ci95'])})"

    rows = [
        [
            E(ROUTES[r]),
            f"{n_(x['units'])} ({pct1(x['weight'])})",
            E(kn(x["opus"])),
            E(kn(x["first_author"])),
        ]
        for r, x in l3["routes"].items()
    ]
    rows.append(
        [
            "<b>Weighted by route</b>",
            n_(sum(x["units"] for x in l3["routes"].values())),
            E(f"{pct1(w['opus']['share'])} ({ci(*w['opus']['ci95'])})"),
            E(f"{pct1(w['first_author']['share'])} ({ci(*w['first_author']['ci95'])})"),
        ]
    )
    routes = h.table(
        "t-checks-l3",
        [
            "Route",
            "Units (weight)",
            "Opus alone: correct (share; 95% CI)",
            "With the first author's verdicts on his 50 (share; 95% CI)",
        ],
        rows,
        num={1, 2, 3},
    )
    agree_rows = [
        [
            E(lab),
            E(f"{n_(a['agree'])} of {n_(a['n'])}"),
            E(f"{share(a['agree'], a['n'])} ({ci(*a['agreement_ci95'])})"),
            E(ac1_text(a)),
            E(kappa_text(a).removeprefix("κ ")),
        ]
        for lab, a in (
            ("Blind (the primary agreement)", l3["blind"]),
            ("After his review of the disagreements", l3["reviewed"]),
        )
    ]
    agree = h.table(
        "t-checks-agree",
        [
            "Opus against the first author",
            "Agree",
            "Share (95% CI)",
            "Gwet's AC1 (95% CI)",
            "Cohen's κ (95% CI)",
        ],
        agree_rows,
        num={1, 2},
    )
    set_rows = [
        [
            E(f"{x['label']} ({x['step']})"),
            E(kn(x["opus"])),
            E("; ".join(f"{lab} {n_(y['k'])} of {n_(y['n'])}" for lab, y in x["by_label"].items())),
            E(human_text(x)),
            E(x["gate"]),
        ]
        for x in sc["sets"].values()
    ]
    sets = h.table(
        "t-checks-sets-score",
        ["Set", "Opus alone: correct (share; 95% CI)", "By label", "Human check", "Target"],
        set_rows,
        num={1},
    )
    revised = ", ".join(l3["revised"])
    blind = w["first_author_blind"]
    outside = ", ".join(f"{k.replace('_', ' ')} {n_(c)}" for k, c in l3["outside"].items())
    human = any(x["human_n"] for x in sc["sets"].values())
    no_target = all("no accuracy target" in x["gate"] for x in sc["sets"].values())
    sets_note = (
        "Opus read every item of these sets"
        + (
            "; the human checks are in the table"
            if human
            else " alone: no human check was made (lean path)"
        )
        + (
            "; no accuracy target was decided, and the results are reported as they are."
            if no_target
            else "; the targets are in the table."
        )
    )
    return f"""
  <h3>Results</h3>
  <p>Scored {E(central(sc["scored_at"]))}; every figure below is read from
  <code>{E(sc["source"])}</code>, whose import manifest and collect manifests equal the hashes it
  records. The merge and duplicate checks are not reported, by the first author's decision
  ({E(MERGE_SPLIT_ENTRY)}).</p>
  <h3>Institution assignments (L3)</h3>
  <p class="note"><b>{E(l3["plainly"])}</b> Target: {E(score_target_text(l3))}, on the weighted
  share {E(l3["basis_text"])}: {E(pct1(w[b]["share"]))} (95% CI {E(ci(*w[b]["ci95"]))}).</p>
  <p>Each route's share is weighted by its share of units; the weighted share's 95% interval is the
  Wilson interval at the effective sample size ({E(f"{w[b]['n_effective']:.1f}")} of
  {n_(w[b]["n"])} items, {E(WHO_LABEL[b])}). With the first author's blind verdicts, before his
  review, the weighted share is {E(pct1(blind["share"]))} (95% CI {E(ci(*blind["ci95"]))}).</p>
  {routes}
  {f"<p>Units outside the draw, not in the weights: {E(outside)}.</p>" if outside else ""}
  <p>The first author read {n_(l3["blind"]["n"])} of the items blind. He then reviewed the items where he and Opus
  differed after seeing the AI verdicts, and revised {n_(len(l3["revised"]))}{f" ({E(revised)})" if revised else ""}.
  The blind agreement is the primary one; the shares with his verdicts use the reviewed ones.</p>
  {agree}
  <h3>Country labels (L8) and funder categories (L9)</h3>
  <p>{E(sets_note)}</p>
  {sets}"""


def analysis_section(h, v: dict) -> str:
    E = h.E
    a = v["analysis"]
    c = a["cfg"]
    blocks = [
        [E(k.replace("_", " ")), E("decided"), E(c["decided_on"])] for k in c["domain_blocks"]
    ]
    blk_rows = [
        [E(b["block"].replace("_", " ")), n_(b["items"]), n_(b["decided"]), n_(b["proposed"])]
        for b in c["il_blocks"]
    ]
    acc = "".join(
        f"<li><b>{E(k.replace('_', ' '))}</b>: {E(t)}</li>" for k, t in c["acceptance"].items()
    )
    run_rows = [
        [
            E(s["stage"]),
            E(h.central(s["at"])),
            f"<code>{E(s['commit'])}</code>",
            h.txt(s["label"]),
            E(", ".join(s["steps"])),
            E(", ".join(s["sensitivities"])),
            E("" if s["overrides"] is None else n_(s["overrides"])),
        ]
        for s in a["stages"]
    ]
    per = frame(
        h,
        "t-periods",
        a["periods"],
        [
            ("period", "Period"),
            ("start_year", "From"),
            ("end_year", "To"),
            ("network_series", "Network series"),
            ("publication_series", "Publication series"),
        ],
    )
    words = re.search(r"\u201c[^\u201d]+\u201d|\"[^\"]+\"", c["il_accepted_by"])
    return f"""
<section class="part" id="analysis">
  <h2>Analysis protocol and the stages run</h2>
  <p>The analysis reads only the frozen label tables, under a protocol committed before any result
  it governs (<code>config/analysis_v2_1.yaml</code>, status {E(c["status"])}). The cohort rules, the
  windows, interdisciplinarity and its size adjustment, uncertainty, domain mixing and the
  sensitivity analyses were decided on {E(c["decided_on"])} by the first author. The
  institution-level block (network, null model, within- and between-institution measures,
  participation, geography, funding) was written on {E(c["il_written_on"])}, reviewed, and accepted
  on the lean path before any institution-level result (in the first author's words,
  {E(words.group(0) if words else "")}). The domain-level stages have run on the version 2.1
  labels; their results are not restated here, and {"the institution-level stage's results are not shown in this version" if il_stages(v) else "no institution-level result exists yet"}.</p>
  <h3>Domain-level protocol</h3>
  {h.table("t-an-blocks", ["Block", "Status", "Decided on"], blocks)}
  <h3>Institution-level block (status {E(c["il_status"])})</h3>
  <p>Items marked proposed in the file were accepted as written on the lean path; the acceptance
  list below stands where an item says otherwise.</p>
  {h.table("t-an-il", ["Block", "Items", "Marked decided", "Marked proposed (accepted)"], blk_rows, num={1, 2, 3})}
  <ul class="plain">{acc}</ul>
  <h3>Stages run (<code>outputs_v2/analysis_v2_1/runs.log</code>)</h3>
  <p>Each stage is written once with a manifest of its inputs, seeds and library versions; the
  audited stage applies the human audit's overrides and is otherwise identical to the interim one.
  Deferred until the institution labels: {E(", ".join(c["deferred"]))}. The D8 preview folder
  {"exists (a preview, not a result)" if a["preview_d8"] else "does not exist"}.</p>
  {h.table("t-an-runs", ["Stage", "Written", "Commit", "Label", "Steps", "Sensitivities", "Overrides applied"], run_rows)}
  <h3>Count-balanced periods (A2), network series</h3>
  {per}
</section>"""


# ---------------------------------------------------------------- record hooks

PAGES_V3_EXTRA = {
    "summary.html": ("Revision Record: Summary", ["summary"]),
    "inputs.html": ("Revision Record: Cohort and Units", ["cohort", "units"]),
    "domain_labels.html": ("Revision Record: Domain Labels", ["domain"]),
    "institutions.html": ("Revision Record: Institutions", ["institutions"]),
    "countries_funders.html": ("Revision Record: Countries and Funders", ["countries", "funders"]),
    "checks_analysis.html": ("Revision Record: Checks and Protocol", ["checks", "analysis"]),
}
ORDER = [
    ("summary", "Summary", "summary.html"),
    ("cohort", "Cohort", "inputs.html"),
    ("units", "Units", "inputs.html"),
    ("cleaning", "Cleaning", "cleaning.html"),
    ("overview", "Gold standard", "gold_standard_record.html"),
    ("rater-a", "Rater A", "rater_A.html"),
    ("rater-b", "Rater B", "rater_B.html"),
    ("settlement", "Settlement", "settlement.html"),
    ("revision", "Codebook revision", "revision.html"),
    ("practice", "Practice rounds", "validation.html"),
    ("validation", "Final validation", "validation.html"),
    ("labeling", "AI labeling", "validation.html"),
    ("domain", "Whole-frame labels", "domain_labels.html"),
    ("institutions", "Institutions", "institutions.html"),
    ("countries", "Countries", "countries_funders.html"),
    ("funders", "Funders", "countries_funders.html"),
    ("checks", "Checks", "checks_analysis.html"),
    ("analysis", "Analysis protocol", "checks_analysis.html"),
    ("codebook", "Codebook 2.0", "settlement.html"),
    ("codebook21", "Codebook 2.1", "revision.html"),
    ("files", "Files", "gold_standard_record.html"),
]
EXTRA_CSS = """
ol.toc { margin: 0; padding-left: 22px; columns: 2 220px; column-gap: 28px; }
ol.toc li { margin: 0 0 4px; break-inside: avoid; }
@media (max-width: 720px) {
  nav.sections .wrap { flex-wrap: nowrap; overflow-x: auto; -webkit-overflow-scrolling: touch; scrollbar-width: thin; }
  nav.sections a { flex: none; }
}
"""


def pages_nav(v2_pages: dict) -> tuple[dict, list]:
    pages = {"gold_standard_record.html": ("Revision Record", [sid for sid, _, _ in ORDER])}
    pages |= {k: x for k, x in v2_pages.items() if k != "gold_standard_record.html"}
    pages |= PAGES_V3_EXTRA
    for sid, _, fname in ORDER:
        if fname != "gold_standard_record.html" and sid not in pages[fname][1]:
            sys.exit(f"Section {sid} is not on its page {fname}. Stopping.")
    return pages, ORDER


def extend(r: dict, csvs: dict, preview: bool, rec) -> None:
    """Version 3: the summary and the sections of everything the revision did after the domain
    validation, the pages and the files that go with them. `rec` carries git_state, PAGES_V2
    and CENTRAL from l7_gold_record.py."""
    # Version 2 keeps the lock record as written, with the senior author's name in it; this
    # version's record.json names people by role (no section shows the field).
    r["v2"]["gold_lock"] = scrub_tree(r["v2"]["gold_lock"])
    r["pages_nav"] = pages_nav(rec.PAGES_V2)
    r["extra_css"] = EXTRA_CSS
    v = results(r, allow_pending=preview)
    r["v3"] = v
    when = datetime.now(UTC).astimezone(rec.CENTRAL).strftime("%-d %B %Y")
    r["kicker"] = (
        "Supplementary record · labeling, validation and analysis protocol of the revision"
    )
    r["version_line"] = (
        f"Version {r['version']} · {when} · labels built; "
        + ("checks scored" if v["pending"]["checks_scored"] else "checks not yet scored")
        + (
            "; institution-level analysis run, not shown"
            if il_stages(v)
            else "; institution-level analysis not yet run"
        )
        + (" · preview" if preview else "")
    )
    r["status_note"] = status_line(v)
    r["footer"] = (
        "Revision of the temporal institutional network analysis of AI research in diabetes: "
        "supplementary record of the labeling, its validation and the analysis protocol."
    )
    for p in [*v["files"], "scripts/revision/l7_record_v3.py"]:
        r["inputs"].setdefault(p, {"sha256": sha(ROOT / p), "git": rec.git_state(p)})
    csvs["data/quantified_results.csv"] = (
        pd.DataFrame(v["quantified"]),
        "Every quantified result of the revision summary, with its source file",
    )
    csvs["data/decisions.csv"] = (
        pd.DataFrame(v["decisions"]),
        "The decisions, dated, with the decider's words",
    )
    csvs["data/plan_deviations.csv"] = (
        pd.DataFrame(v["deviations"]),
        "Deviations from the revision plan, with reasons",
    )
    csvs["data/plan_steps.csv"] = (
        pd.DataFrame(
            [{k: s[k] for k in ("step", "title", "addresses", "status")} for s in v["steps"]]
        ),
        "Plan steps, the reviewer points each answers, and their status",
    )


def sections(h, r: dict) -> dict[str, str]:
    v = r["v3"]
    parts = {
        "summary": summary_section(h, r, v),
        "cohort": cohort_section(h, v),
        "units": units_section(h, v),
        "domain": domain_section(h, v),
        "institutions": institutions_section(h, v),
        "countries": countries_section(h, v),
        "funders": funders_section(h, v),
        "checks": checks_section(h, v),
        "analysis": analysis_section(h, v),
    }
    check_names(parts)
    return parts
