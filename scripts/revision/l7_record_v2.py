"""Version 2 of the gold-standard record (27 Nov 2026): the validation of the domain labels.

Loaded by l7_gold_record.py for --version 2 or later. Version 1 documented the gold set (cleaning,
two raters, settlement) and held no model label. Version 2 keeps all of it and adds, from saved
outputs only:

- the first test of protocol v2.0 against the locked gold set, the nine disagreement
  patterns found in its 60 mismatches, and the codebook changes C1 to C45 that made version 2.1, grouped by pattern;
- rater A's two practice rounds on new units under version 2.1;
- the final validation of version 2.1 on a new set drawn like the gold set (100 random, 154
  enriched), with agreement by code;
- the AI labeling: models, passes, adjudication rule, the frozen protocol, and the agreement of the
  two independent passes on the final validation set and on the whole frame.

Every figure is read from a file under outputs_v2/ or config/ whose sha256 is listed in the record.
Rendering helpers (escaping, tables, number formats) come from l7_gold_record.py as `h`.
"""

# ruff: noqa: E501  (the HTML templates hold long lines)

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
FIRST = ROOT / "outputs_v2/l7_validation/first_test/validation.json"
FIRST_CONF = [
    ROOT / "outputs_v2/l7_validation/first_test/confusion_random.csv",
    ROOT / "outputs_v2/l7_validation/first_test/confusion_enriched.csv",
]
THEMES = ROOT / "outputs_v2/l7_validation/first_test_review/diagnosis_themes.json"
CHANGES = ROOT / "docs/revision/codebook_v2_1_changes.md"
ROUNDS = [
    (ROOT / "outputs_v2/l7_fresh/final_test/result.json", ROOT / "outputs_v2/l7_fresh"),
    (ROOT / "outputs_v2/l7_fresh2/final_test/result.json", ROOT / "outputs_v2/l7_fresh2"),
]
FRESH_DRAW = ROOT / "outputs_v2/l7_fresh/draw_manifest.json"
FINAL_DIR = ROOT / "outputs_v2/l7_final"
FINAL = FINAL_DIR / "validation/result.json"
FINAL_BY_CODE = FINAL_DIR / "validation/by_code.csv"
FINAL_CONF = [
    FINAL_DIR / "validation/confusion_random.csv",
    FINAL_DIR / "validation/confusion_enriched.csv",
]
FINAL_DRAW = FINAL_DIR / "draw_manifest.json"
PROTOCOL = ROOT / "config/protocol_v2_1.yaml"
LOCK = ROOT / "config/protocol_v2_1.lock.json"
GOLD_LOCK = ROOT / "outputs_v2/l7_gold/gold_lock.json"
PROMPT_V21 = ROOT / "config/prompts/codebook_v2_1_prompt.md"
RUN_REPORTS = ROOT / "outputs_v2/v2_1"
REFINE = [RUN_REPORTS / "refine_gold/scores.json", RUN_REPORTS / "refine_gold2/scores.json"]
REFINE2_MISMATCHES = RUN_REPORTS / "refine_gold2/mismatches.csv"
UNITS = ROOT / "data/labels_v2/units.parquet"
EVALUATION = ROOT / "config/evaluation_v2.yaml"
# The three locked gold labels that the written v2.1 rules contradict (change log, "Proposals not
# applied"); checked against the second refinement run's mismatches.
KNOWN_CONFLICTS = ["u198c339f6e81", "u23024ab056d1", "ua330264a3107"]
# Commits that recorded the decisions after round 1 (re-test) and before round 2 was scored
# (final validation; both rounds interim).
RETEST_COMMIT, FINAL_DECISION_COMMIT = "ae8f3b4", "8d1da13"

# The codebook changes, grouped by the disagreement pattern each answers (from the change log's
# own reasons); changes to how a text is read in general are listed apart. Every change C1 to C45
# appears exactly once (checked in changes_by_pattern).
PATTERN_CHANGES = {
    "T1": [23, 27, 34, 38],
    "T2": [13, 15, 32, 43],
    "T3": [14, 18, 45],
    "T4": [16, 31],
    "T5": [8, 22, 36, 42],
    "T6": [1, 2, 3, 4, 5, 40, 41],
    "T7": [19, 28],
    "T8": [20, 35, 37],
    "T9": [9, 12, 17, 21, 24, 29, 30, 33, 39, 44],
}
GENERAL_CHANGES = [6, 7, 10, 11, 25, 26]
# Second-round changes that amend a first-round one.
AMENDED_BY = {1: 40, 2: 41, 9: 42, 10: 43, 12: 44, 18: 45}
# What the gold set showed, one sentence per pattern, summarized from the diagnosis's conventions
# (outputs_v2/l7_validation/first_test_review/diagnosis_themes.json holds their first sentences).
PATTERN_SUMMARY = {
    "T1": "With no unit named, the gold coded the organization by the field its name states (a medical school, faculty or medical center, or a hospital named with its school of medicine, V08; a technology name V01; a research institute named only for a person or its parent V19; a named specialty takes it), never by its type or by what the rater knew of it.",
    "T2": "Internal medicine kept V08 unless a V04 or V06 specialty sat in its own, more specific division: named first in one unit's name, first of two units of the same rank, a Department of Medicine in a specialty institute, a V10 subspecialty inside a Department of Internal Medicine, or a department for chronic diseases in general all stayed V08.",
    "T3": "Statistics with epidemiology was V03 in either order (version 2.0 said V18); statistics named first with informatics, data science, computational biology or probability was V03; mathematics named first was V01; biostatistics with bioinformatics was V02; and a statistics unit was V03 wherever it sat.",
    "T4": "Units named for obstetrics, gynecology, or women's and reproductive health were V10, and units named only for children V07; version 2.0 had put women's and maternal health in V07.",
    "T5": "A research unit took the field its own name gives; with no specialty named (clinical, translational, health services or general research) it was V19, not V18 or V23, the host hospital's specialty did not pass to it, and cancer research units were V19.",
    "T6": "Commercial status came from the name as printed: a company legal form or a widely known company made the body V21 whatever its department, as did a business-style name with no academic word, a brand-style technology group, an alliance of health services and a synchrotron beamline; care providers were never V21.",
    "T7": "Plain engineering, IT, computing and mathematics were V01, and a biomedical or medical qualifier in the unit's own name made it V02; food engineering was V14; physics with chemistry V01; biological physics and biochemistry V20; the gold's two chemistry units disagree with each other.",
    "T8": "Public health won over medicine or a clinical specialty, and behavioral science over social science and the general words health and medicine, in either order; food safety counted as public health (V18).",
    "T9": "A unit was coded by the field it is named for, not by its parent: a specialty qualified by traditional medicine took the specialty (units named only for traditional medicine V12), a life-science department in a veterinary faculty kept its field, acupuncture with neurology was V15, and an institute of materia medica V23.",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_changes(text: str) -> dict[int, dict]:
    """C1 to C45 from the change log: where the change is, and what it now says."""
    out = {}
    for m in re.finditer(r"^### C(\d+)\. (.+?)\n(.*?)(?=^### |^## |\Z)", text, re.M | re.S):
        n, where, body = int(m.group(1)), m.group(2).strip(), m.group(3)
        change = re.search(r"\*\*Change\.\*\* (.+?)(?=\n\*\*|\nGold units|\Z)", body, re.S)
        now = re.search(r"\*\*Now\.\*\* (.+?)(?=\n\*\*|\nGold units|\Z)", body, re.S)
        was = re.search(r"\*\*Was\.\*\* (.+?)(?=\n\*\*|\nGold units|\Z)", body, re.S)
        if change:
            text_ = " ".join(change.group(1).split())
        elif now and was:
            text_ = (
                f"Was: \u201c{' '.join(was.group(1).split())}\u201d Now: "
                f"\u201c{' '.join(now.group(1).split())}\u201d"
            )
        else:
            text_ = ""
        out[n] = {
            "n": n,
            "where": where.replace(" (round 2)", ""),
            "round": 2 if "(round 2)" in where else 1,
            "change": text_,
            "amended_by": AMENDED_BY.get(n),
        }
    if sorted(out) != list(range(1, 46)):
        sys.exit(f"The change log holds changes {sorted(out)[:3]}..., not C1 to C45. Stopping.")
    return out


def changes_by_pattern() -> dict[str, list[int]]:
    seen = sorted(n for v in PATTERN_CHANGES.values() for n in v) + GENERAL_CHANGES
    if sorted(seen) != list(range(1, 46)):
        sys.exit("Every codebook change must belong to exactly one group. Stopping.")
    return PATTERN_CHANGES | {"general": GENERAL_CHANGES}


def top_pairs(paths: list[Path], n: int = 10) -> list[dict]:
    c = pd.concat([pd.read_csv(p) for p in paths])
    w = c.loc[~c["match"]].groupby(["gold_code", "model_code"], as_index=False)["n"].sum()
    w = w.sort_values(["n", "gold_code", "model_code"], ascending=[False, True, True])
    return w.head(n).to_dict("records")


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def commit_time(commit: str) -> str:
    out = subprocess.run(
        ["git", "show", "-s", "--format=%cI", commit], cwd=ROOT, capture_output=True, text=True
    ).stdout.strip()
    if not out:
        sys.exit(f"Commit {commit} not found. Stopping.")
    return out


def round_flags(records: Path, folder: Path) -> dict:
    """Units rater A flagged unresolved in a round (scored with their code), and how many missed."""
    page = pd.read_csv(folder / "rater_A_page.csv", dtype=str, keep_default_na=False)
    cases = pd.read_csv(records / "final_test/cases.csv", dtype=str)
    flagged = set(page.loc[page["unresolved"].eq("yes"), "item"].astype(int))
    miss = cases.loc[cases["match"].str.lower() != "true", "item_a"].astype(int)
    return {"flagged": len(flagged), "flagged_missed": len(flagged & set(miss))}


def run_metrics(run: str) -> dict | None:
    p = RUN_REPORTS / f"l5_{run}" / "metrics.json"
    if not p.exists():
        return None
    m = json.loads(p.read_text())
    report = (RUN_REPORTS / f"l5_{run}" / "report.md").read_text()
    gen = re.search(r"^Generated (\S+) ", report, re.M)
    return m | {"generated": gen.group(1) if gen else "", "metrics_sha256": sha(p)}


def results(allow_pending_full: bool) -> dict:
    """Everything version 2 adds, from saved outputs."""
    first = json.loads(FIRST.read_text())
    themes = json.loads(THEMES.read_text())
    changes = parse_changes(CHANGES.read_text())
    rounds = []
    for res_path, records in ROUNDS:
        res = json.loads(res_path.read_text())
        imp = json.loads((records / "rater_A_import.json").read_text())
        rounds.append(
            {
                "agreement": res["fresh_100"],
                "pass1": res["pass1"],
                "pass2": res["pass2"],
                "scored_at": res["scored_at"],
                "rated": (imp["earliest_last_save"], imp["last_save"]),
                "set": res.get("set", "fresh"),
            }
        )
    folders = [ROOT / "data/labels_v2/fresh", ROOT / "data/labels_v2/fresh2"]
    id_files = [folders[0] / "fresh_100_ids.txt", folders[1] / "fresh2_100_ids.txt"]
    shown_files = [
        ROOT / f
        for f in yaml.safe_load(EVALUATION.read_text())["validation_gate"]["final_validation"][
            "shown_with_labels_files"
        ]
    ]
    shown = load("l7_draw_final").shown_units(
        pd.read_parquet(UNITS, columns=["unit_id", "unit_text"]), shown_files
    )
    for i, ((_, records), folder, ids) in enumerate(zip(ROUNDS, folders, id_files, strict=True)):
        rounds[i] |= round_flags(records, folder)
        rounds[i]["shown_with_may_label"] = len(set(ids.read_text().split()) & shown)
    refine = [json.loads(p.read_text())["all"] for p in REFINE]
    left = set(pd.read_csv(REFINE2_MISMATCHES, dtype=str)["unit_id"])
    if not set(KNOWN_CONFLICTS) <= left:
        sys.exit(
            "The known gold conflicts are not among the second check run's mismatches. Stopping."
        )
    final = json.loads(FINAL.read_text())
    final_imp = json.loads((FINAL_DIR / "rater_A_import.json").read_text())
    drawn = json.loads(FINAL_DRAW.read_text())
    protocol = yaml.safe_load(PROTOCOL.read_text())
    lock = json.loads(LOCK.read_text())
    full = run_metrics("full")
    if full is None and not allow_pending_full:
        sys.exit("The whole-frame run under version 2.1 has no report yet. Stopping.")
    inputs = [FIRST, *FIRST_CONF, THEMES, CHANGES, FRESH_DRAW, FINAL, FINAL_BY_CODE, *FINAL_CONF]
    inputs += [FINAL_DRAW, PROTOCOL, LOCK, GOLD_LOCK, PROMPT_V21]
    inputs += [p for p, _ in ROUNDS] + [r / "rater_A_import.json" for _, r in ROUNDS]
    inputs += [FINAL_DIR / "rater_A_import.json", RUN_REPORTS / "l5_final/metrics.json"]
    inputs += [*REFINE, REFINE2_MISMATCHES, RUN_REPORTS / "l5_fresh/metrics.json", EVALUATION]
    inputs += [*shown_files, *id_files, *(f / "rater_A_page.csv" for f in folders)]
    inputs += [r / "final_test/cases.csv" for _, r in ROUNDS]
    if full is not None:
        inputs.append(RUN_REPORTS / "l5_full/metrics.json")
    return {
        "first": {k: first[k] for k in ("scored_at", "random", "enriched", "all")}
        | {
            "pass1_random": first["pass1_random"],
            "pass2_random": first["pass2_random"],
            "rater_a_vs_model_random": first["rater_a_vs_model_random"],
            "rater_b_vs_model_random": first["rater_b_vs_model_random"],
        },
        "first_pairs": top_pairs(FIRST_CONF),
        "themes": themes,
        "changes": changes,
        "groups": changes_by_pattern(),
        "fresh_pool": json.loads(FRESH_DRAW.read_text())["pool"],
        "fresh_drawn_at": json.loads(FRESH_DRAW.read_text())["drawn_at"],
        "refine": refine,
        "known_conflicts": KNOWN_CONFLICTS,
        "retest_decided_at": commit_time(RETEST_COMMIT),
        "final_decided_at": commit_time(FINAL_DECISION_COMMIT),
        "rounds": rounds,
        "final": final,
        "final_rated": (final_imp["earliest_last_save"], final_imp["last_save"]),
        "final_by_code": pd.read_csv(FINAL_BY_CODE).to_dict("records"),
        "final_pairs": {
            "random": top_pairs([FINAL_CONF[0]], 20),
            "enriched": top_pairs([FINAL_CONF[1]], 20),
        },
        "final_draw": {
            k: drawn[k]
            for k in (
                "drawn_at",
                "frame",
                "random",
                "enriched",
                "total",
                "excluded",
                "units_in_table",
            )
        },
        "labeling": {
            "labeler": protocol["labeling"]["labeler"],
            "adjudicator": protocol["labeling"]["adjudicator"],
            "passes": protocol["labeling"]["passes"],
            "adjudicate_if": protocol["labeling"]["adjudicate_if"],
            "retry": protocol["labeling"]["retry"],
            "concurrency": protocol["labeling"]["concurrency"],
            "frozen_at": lock["frozen_at"],
            "cli": lock.get("cli", ""),
            "hashes": lock["hashes"],
        },
        "run_final": run_metrics("final"),
        "run_fresh": run_metrics("fresh"),
        "run_full": full,
        "gold_lock": json.loads(GOLD_LOCK.read_text()),
        "inputs": {str(p.relative_to(ROOT)): sha(p) for p in inputs},
    }


# ------------------------------------------------------------------ rendering


def pair_line(h, x: dict) -> str:
    return f"{h.code_html(x['gold_code'], h.domains)} → {h.code_html(x['model_code'], h.domains)}"


def agree_cells(h, label: str, d: dict, why: str = "") -> list:
    return [
        h.txt(label) + (f'<span class="dom">{h.E(why)}</span>' if why else ""),
        str(d["n"]),
        str(d["agree"]),
        h.pct(d["agree"], d["n"]),
        f"{100 * d['agreement_ci95'][0]:.1f}–{100 * d['agreement_ci95'][1]:.1f}",
        h.k2(d["kappa"]),
        h.kci(d.get("kappa_ci95")),
    ]


AGREE_HEAD = ["Comparison", "n", "Agree", "%", "95% CI", "Kappa", "Kappa 95% CI"]


def human_ai_rows(h, v: dict) -> list:
    f, rr, fin = v["first"], v["rounds"], v["final"]
    rows = [
        agree_cells(
            h,
            "First test: AI (version 2.0) vs gold, random units",
            f["random"],
            "the gold set settled by raters A and B",
        ),
        agree_cells(h, "First test: AI (version 2.0) vs gold, enriched units", f["enriched"]),
        agree_cells(
            h, "Practice round 1: AI (version 2.1) vs rater A", rr[0]["agreement"], "100 new units"
        ),
        agree_cells(
            h, "Practice round 2: AI (version 2.1) vs rater A", rr[1]["agreement"], "100 new units"
        ),
        agree_cells(
            h,
            "Final validation: AI (version 2.1) vs rater A, random units",
            fin["random"],
            "the gate: at least 90 of 100",
        ),
        agree_cells(h, "Final validation: AI vs rater A, enriched units", fin["enriched"]),
        agree_cells(h, "Final validation: AI vs rater A, all units", fin["all"]),
    ]
    return rows


def ai_ai_rows(h, v: dict) -> list:
    rows = []
    for label, m in (
        ("Practice sample (1,000 units)", v["run_fresh"]),
        ("Final validation set (254 units)", v["run_final"]),
        ("Whole frame (all units)", v["run_full"]),
    ):
        if m is None:
            rows.append([h.txt(label), "", "", "", "", "in progress", ""])
            continue
        r = m["reproducibility"]
        d = {
            "n": r["units_both_passes"],
            "agree": r["agree"],
            "agreement_ci95": r["agreement_ci"],
            "kappa": r["kappa"],
            "kappa_ci95": r["kappa_ci"],
        }
        rows.append(agree_cells(h, label, d, "two independent Sonnet passes, before adjudication"))
    return rows


def front_extra(h, v: dict) -> str:
    fin = v["final"]["random"]
    return f"""
  <h3>Human and AI agreement</h3>
  <p>The AI's labels were compared with human labels at three stages: protocol version 2.0 against
  the settled gold set (the first test); version 2.1 against rater A in two practice rounds on new
  units; and version 2.1 against rater A on the final validation set, drawn like the gold set from
  units used nowhere before. The final validation is the result: {fin["agree"]} of {fin["n"]}
  random units ({h.pct(fin["agree"], fin["n"])}), κ {h.k2(fin["kappa"])}.</p>
  {h.table("t-human-ai", AGREE_HEAD, human_ai_rows(h, v), num={1, 2, 3, 4, 5, 6})}
  <h3>Agreement between the AI's two passes</h3>
  <p>Each unit is labeled twice by Claude Sonnet 5.5 in separate sessions, in different batches and
  orders; Claude Opus 5.5 decides the units where the passes disagree or either is unsure.</p>
  {h.table("t-ai-ai", AGREE_HEAD, ai_ai_rows(h, v), num={1, 2, 3, 4, 5, 6})}"""


def revision_section(h, v: dict) -> str:
    f = v["first"]
    pairs = [[pair_line(h, x), str(int(x["n"]))] for x in v["first_pairs"]]
    themes = {t["key"]: t for t in v["themes"]["themes"]}
    ch = v["changes"]

    def listed(ns: list[int]) -> str:
        return "; ".join(f"C{n} ({ch[n]['where']})" for n in ns)

    rows = []
    for key in sorted(PATTERN_CHANGES):
        t = themes[key]
        rows.append(
            [
                f"<b>{h.E(t['title'])}</b>",
                str(t["random"] + t["enriched"]),
                f"{t['random']} / {t['enriched']}",
                h.txt(PATTERN_SUMMARY[key]),
                h.E(listed(v["groups"][key])),
            ]
        )
    rows.append(
        [
            "<b>Cross-cutting: how any text is read</b> (not a disagreement pattern)",
            "",
            "",
            h.txt(
                "Where an affiliation ends, the ranks of units, units of the same rank, lists of "
                "fields, the order of the rules, and what a reader ignores."
            ),
            h.E(listed(GENERAL_CHANGES)),
        ]
    )
    all_changes = []
    for n in sorted(ch):
        c = ch[n]
        note = ""
        if c["round"] == 2:
            note = ' <span class="dom">second round</span>'
        elif c["amended_by"]:
            note = f' <span class="dom">amended in the second round by C{c["amended_by"]}</span>'
        all_changes.append(
            [f'<span class="code">C{n}</span>', h.E(c["where"]), h.txt(c["change"]) + note]
        )
    th, rf = v["themes"], v["refine"]
    n_mis = th["mismatches"]["random"] + th["mismatches"]["enriched"]
    return f"""
<section class="part" id="revision">
  <h2>Codebook revision: version 2.0 to version 2.1</h2>
  <p>The AI labeled the 254 gold units under protocol version 2.0 (two Claude Sonnet 5.5 passes,
  Claude Opus 5.5 adjudication), and its labels were compared with the locked gold set. Agreement
  was {f["random"]["agree"]} of {f["random"]["n"]} random units
  ({h.pct(f["random"]["agree"], f["random"]["n"])}, κ {h.k2(f["random"]["kappa"])}) and
  {f["enriched"]["agree"]} of {f["enriched"]["n"]} enriched units (κ {h.k2(f["enriched"]["kappa"])}),
  below the gate agreed with the senior author for this test: at least 90 of 100 random units and
  κ at least 0.85. For comparison, rater A's own labels agreed with the AI on
  {f["rater_a_vs_model_random"]["agree"]} of 100 random units and rater B's on
  {f["rater_b_vs_model_random"]["agree"]}.</p>
  <p>The revision was carried out with Claude agents and decided by the first author. The agents
  read each of the {n_mis} mismatches ({th["mismatches"]["random"]} random,
  {th["mismatches"]["enriched"]} enriched) against the gold label and the raters' own labels and
  grouped them into nine patterns; every mismatch fell into at least one, and a unit can fall into
  more than one. For each pattern one agent proposed edits to the codebook and a second, independent
  agent tested them by applying them literally to all 254 gold units and listing every unit whose
  code would change. The edits that survived were merged and read by three critic agents
  (consistency, use by a human rater at about 30 seconds an item, and fidelity to the gold set),
  and their confirmed fixes were applied. The AI was then run on the 254 gold units under the
  draft, as a check: it matched {rf[0]["agree"]} of {rf[0]["n"]}. Six short second-round
  clarifications answered the misses where it had misapplied an existing rule, and a second check
  run matched {rf[1]["agree"]} of {rf[1]["n"]}. Applied literally, version 2.1 still contradicts
  {len(v["known_conflicts"])} locked gold labels; the gold set was not changed. The 23 codes and
  their names were kept; the covers, the decision rules and the reading notes changed. Because the
  revision used all 254 gold units, its agreement with them validates nothing, and version 2.1 was
  validated on new units.</p>
  <h3>The most frequent disagreements in the first test</h3>
  {h.table("t-first-pairs", ["Gold → AI", "Units"], pairs, num={1})}
  <h3>Disagreement patterns and the changes that answer them</h3>
  <p>Each change is listed once, under the pattern it mainly answers.</p>
  {h.table("t-patterns", ["Pattern", "Mismatches", "Random / enriched", "What the gold set showed", "Codebook changes"], rows, num={1})}
  <h3>Every change, C1 to C45</h3>
  <p>As described in the change log (<code>docs/revision/codebook_v2_1_changes.md</code>); the
  wording now in force is in the Codebook version 2.1 section.</p>
  {h.table("t-changes", ["Change", "Where", "What changed"], all_changes, filt=True)}
</section>"""


def practice_section(h, v: dict) -> str:
    rr = v["rounds"]
    rows = []
    for i, r in enumerate(rr, 1):
        rows.append(agree_cells(h, f"Round {i}: AI vs rater A", r["agreement"]))
        rows.append(agree_cells(h, f"Round {i}: first Sonnet pass alone vs rater A", r["pass1"]))
        rows.append(agree_cells(h, f"Round {i}: second Sonnet pass alone vs rater A", r["pass2"]))
    spans = "; ".join(
        f"round {i}, {h.central(r['rated'][0])} to {h.central(r['rated'][1])}"
        for i, r in enumerate(rr, 1)
    )
    flags = "; ".join(
        (
            f"round {i}: {r['flagged']} units flagged unresolved by rater A and scored with the "
            f"code given ({r['flagged_missed']} of them disagreed)"
        )
        if r["flagged"]
        else f"round {i}: none"
        for i, r in enumerate(rr, 1)
    )
    shown = " and ".join(f"{r['shown_with_may_label']} in round {i}" for i, r in enumerate(rr, 1))
    d1 = rr[0]["agreement"]
    return f"""
<section class="part" id="practice">
  <h2>Practice rounds (rater A, version 2.1)</h2>
  <p>Rater A applied the frozen version 2.1 rules in two rounds of 100 units each, drawn at random
  without replacement from a separate random sample of 1,000 units (drawn {h.E(h.central(v["fresh_drawn_at"]))}
  from the {v["fresh_pool"]:,} units outside the gold, pilot and smoke-test units). The AI labeled
  the 1,000 units under version 2.1. Round 1 was planned as the final test of version 2.1, with the
  gate at least 90 of 100; it gave {d1["agree"]} of {d1["n"]}. Rater A then decided on a second round
  with the same gate ({h.E(h.central(v["retest_decided_at"]))}). After labeling it, and before it was
  scored, rater A made both rounds practice and added the final validation set
  ({h.E(h.central(v["final_decided_at"]))}).</p>
  <p>Rater A saw no AI label of a round's units before labeling them. Between the rounds, rater A
  saw round 1's {d1["n"] - d1["agree"]} disagreements with the AI's codes, the written rules behind
  them, and a blind AI reading of them against the codebook (no unit of round 2). Units shown earlier
  beside a May 2026 AI label, excluded later from the final validation set, were not excluded here:
  {h.E(shown)}. Flags: {h.E(flags)}. Last saves of the labels: {h.E(spans)}.</p>
  {h.table("t-practice", AGREE_HEAD, rows, num={1, 2, 3, 4, 5, 6})}
</section>"""


def validation_section(h, v: dict) -> str:
    fin, d = v["final"], v["final_draw"]
    ex = d["excluded"]
    other = ex["gold"] + ex["pilot"] + ex["smoke"] + ex["fresh_1000"]
    net_shown = ex["union"] - other
    rows = [
        agree_cells(h, "Random units (the gate)", fin["random"], "at least 90 of 100"),
        agree_cells(h, "Enriched units", fin["enriched"]),
        agree_cells(h, "All units", fin["all"]),
        agree_cells(h, "Random units: first Sonnet pass alone", fin["pass1_random"]),
        agree_cells(h, "Random units: second Sonnet pass alone", fin["pass2_random"]),
    ]
    status = "; ".join(f"{x['status']}: {x['correct']} of {x['n']}" for x in fin["by_status"])
    conf = "; ".join(f"{x['band']}: {x['correct']} of {x['n']}" for x in fin["by_confidence"])

    def f2(x) -> str:
        return f"{x:.2f}" if pd.notna(x) else ""

    bc, weighted_low = [], []
    floor = fin["domain_recall_floor"]
    for x in v["final_by_code"]:
        if pd.notna(x["recall_weighted"]) and x["recall_weighted"] < floor:
            weighted_low.append(
                f"{x['code']} ({x['recall_weighted']:.2f}; {int(x['gold_random'])} random units)"
            )
        bc.append(
            [
                h.code_html(x["code"], h.domains),
                str(int(x["gold_random"])),
                str(int(x["gold_enriched"])),
                str(int(x["correct"])),
                str(int(x["gold_all"])),
                f2(x["recall"]),
                f"{x['recall_lo']:.2f}–{x['recall_hi']:.2f}" if pd.notna(x["recall_lo"]) else "",
                f2(x["precision"]),
                f2(x["recall_weighted"]),
                f2(x["precision_weighted"]),
            ]
        )
    low_text = (
        f" Design-weighted (by inclusion probability), {', '.join(weighted_low)} fall below it; "
        "these weighted figures rest on very few random units."
        if weighted_low
        else " Design-weighted recall is above it for every code too."
    )
    pairs = {
        k: ", ".join(
            f"{x['gold_code']} → {x['model_code']} ({int(x['n'])})" for x in v["final_pairs"][k]
        )
        or "none"
        for k in ("random", "enriched")
    }
    g = fin["gate"]
    return f"""
<section class="part" id="validation">
  <h2>Final validation (version 2.1)</h2>
  <p>The final validation set was drawn like the gold set ({h.central(d["drawn_at"])}) from the
  {d["frame"]:,} units used nowhere before: the {d["units_in_table"]:,} units of the unit table less
  {ex["union"]:,}, namely the {ex["gold"]} gold, {ex["pilot"]} pilot and {ex["smoke"]} smoke-test
  units, the {ex["fresh_1000"]:,} units of the practice sample, and {net_shown:,} more units shown
  earlier beside an AI label ({ex["shown_with_labels"]:,} such units in all). It holds {d["random"]}
  units drawn at random and {d["enriched"]} more drawn to bring each keyword-tally domain to about 10
  expected units; the strata came from the keyword tally, never from an AI label, and inclusion
  probabilities are kept for design-weighted estimates. The AI labeled the set under the frozen
  version 2.1. Rater A labeled all {d["total"]} units in one random order, with no stratum and no AI
  label shown (last saves {h.E(h.central(v["final_rated"][0]))} to
  {h.E(h.central(v["final_rated"][1]))}). The gate, fixed before the draw: at least {g["min_exact"]}
  exact matches among the {g["n_expected"]} random units, with κ reported against 0.85. Result:
  <b>{"met" if g["passed"] else "missed"}</b>.</p>
  {h.table("t-final", AGREE_HEAD, rows, num={1, 2, 3, 4, 5, 6})}
  <p>By how the AI's label was reached (all units, correct of n): {h.E(status)}. By the AI's final
  confidence: {h.E(conf)}. Disagreements, random units: {h.E(pairs["random"])}; enriched units:
  {h.E(pairs["enriched"])} (rater A → AI).</p>
  <h3>Agreement by code (all {d["total"]} units)</h3>
  <p>Recall is the share of rater A's units in a code that the AI gave the same code (Wilson 95%
  interval); precision is the share of the AI's units in a code that rater A gave that code. The
  unweighted figures pool the random and enriched units; the design-weighted ones weight each unit by
  the inverse of its inclusion probability, as estimates for the whole frame. No code fell below the
  descriptive recall floor of {floor:.2f} in unweighted recall.{h.E(low_text)}</p>
  {h.table("t-final-code", ["Code", "Rater A, random", "Rater A, enriched", "AI agreed", "Rater A, all", "Recall", "Recall 95% CI", "Precision", "Recall, weighted", "Precision, weighted"], bc, num={1, 2, 3, 4, 5, 6, 7, 8, 9})}
</section>"""


def labeling_section(h, v: dict) -> str:
    lb = v["labeling"]
    waits = "five waits of up to 15 minutes"

    def run_line(m: dict | None, what: str) -> str:
        if m is None:
            return f"<li><b>{h.E(what)}</b>: in progress when this version was made.</li>"
        st = ", ".join(f"{k} {n:,}" for k, n in m["final_status"].items())
        r = m["reproducibility"]
        failed = m["pass1"]["failed"] + m["pass2"]["failed"] + m["adjudication"]["failed"]
        return (
            f"<li><b>{h.E(what)}</b>: {m['units']:,} units; both passes labeled "
            f"{r['units_both_passes']:,}; they agreed on {r['agree']:,} "
            f"({100 * r['agreement']:.1f}%, κ {h.k2(r['kappa'])}); final labels: {h.E(st)}. "
            f"Batches failed twice: {failed}.</li>"
        )

    return f"""
<section class="part" id="labeling">
  <h2>AI labeling (version 2.1)</h2>
  <ul class="plain">
    <li><b>Labelers</b>: two independent passes by {h.E(lb["labeler"]["model"])} (effort
    {h.E(lb["labeler"]["effort"])}), {lb["labeler"]["batch_size"]} units a batch, each pass in its
    own batches and order (seeds {lb["passes"]["pass1"]["seed"]} and
    {lb["passes"]["pass2"]["seed"]}); one fresh headless Claude Code session per batch, with no
    tools, no memory between calls and a fixed output schema.</li>
    <li><b>Adjudicator</b>: {h.E(lb["adjudicator"]["model"])} (effort
    {h.E(lb["adjudicator"]["effort"])}), {lb["adjudicator"]["batch_size"]} units a batch, for every
    unit where the passes disagree or either pass's confidence is below
    {lb["adjudicate_if"]["confidence_below"]:.2f}. It sees the text and both passes' codes,
    confidences and notes, and gives the final code, which may be either pass's or another.</li>
    <li><b>Models</b>: a batch is accepted only if the requested model answered. Each call's usage
    record also lists a small internal call that Claude Code makes to claude-haiku-5-5; the labels
    and decisions come from the requested model.</li>
    <li><b>Checks</b>: a batch whose output fails the schema is re-run once; the run pauses if more
    than {100 * lb["retry"]["pause_if_share_failing_twice_exceeds"]:.0f}% of batches fail twice.
    Rate limits and network errors are retried after {waits} and are not counted as failures;
    after that, or at a usage limit, the run pauses.</li>
    <li><b>Frozen protocol</b>: version 2.1 frozen {h.E(h.central(lb["frozen_at"]))}. Every run
    checks against the lock, before labeling, the protocol file, the labeler and adjudicator system
    prompts as sent (each template with the version 2.1 codebook inserted), the unit table and the
    gold unit IDs (SHA-256: protocol <code>{h.E(lb["hashes"]["protocol_v2_1.yaml"][:16])}…</code>,
    labeler prompt <code>{h.E(lb["hashes"]["labeler_system_prompt"][:16])}…</code>, adjudicator
    prompt <code>{h.E(lb["hashes"]["adjudicator_system_prompt"][:16])}…</code>).</li>
    {run_line(v["run_fresh"], "Practice sample")}
    {run_line(v["run_final"], "Final validation set")}
    {run_line(v["run_full"], "Whole frame")}
  </ul>
</section>"""


def codebook21_section(h, codes: pd.DataFrame, rules: list[str]) -> str:
    cb = h.table(
        "t-codebook21",
        ["Code", "Domain", "Covers"],
        [
            [f'<span class="code">{h.E(c)}</span>', h.E(d), h.txt(x)]
            for c, d, x in zip(codes["code"], codes["domain"], codes["covers"], strict=True)
        ],
    )
    out = []
    sub: list[str] = []

    def flush():
        if sub:
            out.append("<ul>" + "".join(f"<li>{h.E(x)}</li>" for x in sub) + "</ul>")
            sub.clear()

    for line in rules:
        if line.startswith("    ") or line.lstrip().startswith("- "):
            sub.append(re.sub(r"^\s*-\s*", "", line))
            continue
        flush()
        out.append(
            f"<h3>{h.E(line.capitalize())}</h3>" if line.isupper() else f"<p>{h.E(line)}</p>"
        )
    flush()
    return f"""
<section class="part" id="codebook21">
  <h2>Codebook version 2.1 (final)</h2>
  <p>The 23 codes and the decision rules of the frozen version 2.1, as given to rater A and to the
  AI for the practice rounds, the final validation and the whole frame.</p>
  {cb}
  <div class="rules">{"".join(out)}</div>
</section>"""
