"""Record version 5 (scripts/revision/l7_record_v5.py): the standardized units.

Each test is built from a fault the record must not have: a rules file that is not the frozen
one, answers that are not the imported ones, verdict counts that are not the score's, a
sensitivity reading shown as the official result, a personal name in a unit name or in the rules
file's examples, a home-folder path on a page, a version 4 section changed beyond what version 5
must change, a section missing.
"""

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name: str):
    path = ROOT / "scripts/revision" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_window_labels():
    v5 = load("l7_record_v5")
    assert v5.window("2024-2024") == "2024"
    assert v5.window("2016-2019") == "2016–2019"


def test_verdict_counts_must_equal_the_score():
    v5 = load("l7_record_v5")
    key = {1: {"kind": "merged"}, 2: {"kind": "merged"}, 3: {"kind": "kept_apart"}}
    verdicts = {1: "same", 2: "cant_tell", 3: "different"}
    score = {
        "merge_precision": {"same": 1, "different": 0, "cant_tell": 1},
        "missed_merge_rate": {"same": 0, "different": 1, "cant_tell": 0},
    }
    v5.check_counts(key, verdicts, score)  # equal: passes
    with pytest.raises(SystemExit):  # one verdict that is not the scored one
        v5.check_counts(key, verdicts | {2: "same"}, score)


def test_author_tags_in_the_rules_examples_are_withheld():
    # fault: the rules file quotes an author tag that rule S2 of version 1 took into a unit name
    v5 = load("l7_record_v5")
    surnames = {"zorbin", "quell"}
    t = 'Fault: "Department of Medicine (Zorbin" (from "Department of Medicine (Zorbin, Quell)")'
    out = v5.withhold_author_tags(t, surnames)
    assert "Zorbin" not in out and "Quell" not in out
    assert out.count("[author names withheld]") == 2
    # an acronym, a place or a word that is no surname stays
    for keep in ("Center for X (CX)", "(Guangzhou)", "Department of Cardiology (Campus)"):
        assert v5.withhold_author_tags(keep, surnames) == keep


def test_pair_texts_pass_the_explorer_name_filter():
    v5 = load("l7_record_v5")
    ne = v5.ne
    pn = ne.person_names_from_authors(["Quell, Zorbin"], ["Quell Z"])
    other = frozenset({"vexatandril", "zorbinquell"})
    # an author of the pair's publications taken as the unit name: withheld
    t, st, _ = v5.shown_pair_text("Zorbin Quell", pn, frozenset(), frozenset(), other)
    assert st in ("withheld", "edited") and "Quell" not in t
    # a leading author's name before a unit word is cut
    t, st, _ = v5.shown_pair_text(
        "Zorbin Quell Department of Surgery", pn, frozenset(), frozenset(), other
    )
    assert "Quell" not in t and "Department of Surgery" in t
    # another cohort author's name (an eponym) is kept and reported
    t, st, kept = v5.shown_pair_text(
        "Vexa Tandril School of Medicine", pn, frozenset(), frozenset(), other
    )
    assert st == "kept" and t == "Vexa Tandril School of Medicine" and kept == ["Vexa Tandril"]
    # an e-mail address never reaches the record
    t, st, _ = v5.shown_pair_text(
        "Department of Surgery, someone@example.org", pn, frozenset(), frozenset(), other
    )
    assert "@" not in t
    assert v5.shown_pair_text("", pn, frozenset(), frozenset(), other)[1] == "empty"


def test_a_home_folder_path_stops_the_record(tmp_path):
    rec = load("l7_gold_record")
    (tmp_path / "a.html").write_text("see /Users/someone/x and https://www.example.ch/home/x/")
    rec.check_outputs(tmp_path)  # a test stand-in and a web address are not home folders
    # built from parts, so that this file holds no home-folder path itself
    (tmp_path / "b.html").write_text("written to " + "/".join(["", "Users", "jdoe", "out"]))
    with pytest.raises(SystemExit):
        rec.check_outputs(tmp_path)
    v5 = load("l7_record_v5")
    with pytest.raises(SystemExit):
        v5.scan_home_paths({"x": "<p>" + "/".join(["", "home", "jdoe", "run"]) + "</p>"})


def test_level_sentences_follow_the_table():
    v5 = load("l7_record_v5")
    labels = ["Affiliation text", "Standardized units", "Institution x domain", "Institutions"]

    def rows(lcc, pos_t):
        return [
            {
                "window": "2016–2019",
                "level": lab,
                "lcc_share": x,
                "lcc_null_mean": 0.5,
                "lcc_position": "below",
                "transitivity_position": pos_t,
            }
            for lab, x in zip(labels, lcc, strict=True)
        ]

    assert v5.level_order_sentence(rows([0.01, 0.3, 0.6, 0.8], "above")).startswith(
        "In every window"
    )
    assert "does not rise" in v5.level_order_sentence(rows([0.01, 0.7, 0.6, 0.8], "above"))
    s = v5.unit_null_sentence(rows([0.01, 0.3, 0.6, 0.8], "above"))
    assert "below the null band in every period" in s and "above in 2016–2019" in s


def test_the_unit_level_deviation_cites_a_log_entry_that_holds_it():
    v5 = load("l7_record_v5")
    start, words = v5.LEVELS_LOG
    assert not v5.log_entry_holds(f"{start}: other words", start, words)
    if v5.TASKS.exists():
        assert v5.log_entry_holds(v5.TASKS.read_text(), start, words)
        assert v5.deviation_v5()["step"] == "A (network levels)"


def test_the_decision_is_dated_by_the_first_entry_that_records_it():
    # fault: the decision was dated by the 10:20 CST entry, which repeats it, so the record
    # showed rules versions 1 (08:44) and 2 (09:34) frozen before the decision that called them
    v5 = load("l7_record_v5")
    log = "\n".join(
        [
            "- 2026-11-29 (17:00 CST): two co-primary levels proposed? no.",
            "- 2026-11-30 (08:50 CST): built (collaboration reported at two co-primary levels).",
            "- 2026-11-30 (10:20 CST): report collaboration at two co-primary levels again.",
        ]
    )
    assert v5.first_entry_time(log, "2026-11-30", v5.LEVELS_WORDS) == "08:50 CST"
    v5.check_decision_time(log)  # the record's 08:50 CST: passes
    with pytest.raises(
        SystemExit, match="dated 08:50 CST, but the project log first records it at 07:15 CST"
    ):
        v5.check_decision_time(log.replace("08:50", "07:15"))
    if v5.TASKS.exists():
        v3 = load("l7_record_v3")
        v5.check_decision_time(v5.TASKS.read_text())
        (row,) = v3.decision_rows(v5.DECISIONS_V5, v3.decision_sources())
        assert row["time"] == "08:50 CST"
        assert "08:50 CST" in v5.deviation_v5()["reason"]


def test_the_page_is_dated_by_the_commit_of_its_log_entry():
    # fault: the hand-check page was dated by its log entry's heading (10:20 CST); the entry was
    # committed at 10:04 CST, and the log's headings run ahead of their commits
    v5 = load("l7_record_v5")
    if not v5.git_out("rev-parse", "--verify", "094f25a"):
        pytest.skip("needs the project's git history")
    v5.check_page_commit()
    assert v5.PAGE_COMMIT[1] == "2026-11-30T16:04:18+00:00"
    heading = ("094f25a", "2026-11-30T16:20:00+00:00")
    import unittest.mock as um

    with um.patch.object(v5, "PAGE_COMMIT", heading), pytest.raises(SystemExit):
        v5.check_page_commit()


def test_author_initials_in_a_context_are_withheld():
    # fault (hand-check item 76): "..., USA (JPGR)", the initials of an author of the pair's
    # publication, passed the explorer's filter, which removes tags written with surnames
    v5 = load("l7_record_v5")
    ne = v5.ne
    fau = ["Roe, Jan Piet G", "Moll-Sand, Ada", "Study Group"]
    ini = v5.author_initials(fau)
    assert "JPGR" in ini and "AMS" in ini and "AM" in ini  # hyphen split and not
    assert v5.author_initials(["Écija, Ángel"]) == frozenset({"AE"})  # accents folded
    pn = ne.person_names_from_authors(fau, [])
    t, st, _ = v5.shown_pair_text(
        "Harvard TH Chan School of Public Health, USA (JPGR)",
        pn,
        frozenset(),
        frozenset(),
        frozenset(),
        ini,
    )
    assert "JPGR" not in t and t.endswith("USA ([author initials withheld])") and st == "edited"
    # acronyms that are no author's initials stay, and the text is kept as shown
    for keep in (
        "Universidad Nacional Autonoma de Mexico (UNAM)",
        "Department of Cardiology (CVK)",
        "Health New Zealand (NZ)-Southern",
    ):
        t, st, _ = v5.shown_pair_text(keep, pn, frozenset(), frozenset(), frozenset(), ini | {"AB"})
        assert (t, st) == (keep, "kept")


def test_record_json_copies_hold_the_shown_pair_texts():
    # fault (item 76): the pages withheld an author's initials, but record.json kept them in
    # its copies of score.json and breakdown.json
    v5 = load("l7_record_v5")
    raw = "School of Public Health, USA (JPGR)"
    shown = "School of Public Health, USA ([author initials withheld])"
    rows = [{"item": 76, "name_a": "Dept A", "context_a": shown, "name_b": "B", "context_b": ""}]
    tree = {
        "kept_apart_judged_same": [{"item": 76, "name_a": "Dept A", "context_a": raw, "note": ""}],
        "close_pairs": {"pairs": [{"item": 76, "context_a": raw, "key_a": "dept a"}]},
        "s2_faults": {"detected": [{"item": 76, "side": "b", "name": "B (JPGR)"}]},
        "other": [{"item": 3, "context_a": "kept as is"}],
    }
    out = v5.use_shown_texts(tree, rows)
    assert "JPGR" not in json.dumps(out)
    assert out["kept_apart_judged_same"][0]["context_a"] == shown
    assert out["close_pairs"]["pairs"][0]["key_a"] == "dept a"
    assert out["s2_faults"]["detected"][0]["name"] == "B"
    assert out["other"][0]["context_a"] == "kept as is"
    assert tree["close_pairs"]["pairs"][0]["context_a"] == raw  # the input is not changed


def test_the_explorer_note_says_what_the_other_removed_units_are():
    # fault: "17 are shown with an author's name removed" a few lines after "all 15
    # author-name units", without saying what the other 2 were
    v5 = load("l7_record_v5")
    bd = {
        "explorer_author_name_cases": {
            "units": [
                {"std_unit_id": "su1", "what": "unit name is an author's name"},
                {"std_unit_id": "su2", "what": "unit name is an author's name"},
                {"std_unit_id": "su3", "what": "a related case"},
            ]
        }
    }
    runs = {"explorer": {"author_name_removed_ids": ["su1", "su2", "su8", "su9"]}}
    note = v5.explorer_removed_note(bd, runs)
    assert note == "(the 2 listed above and 2 more found by the explorer's own filter, su8 and su9)"
    runs = {"explorer": {"author_name_removed_ids": ["su1", "su2"]}}
    assert v5.explorer_removed_note(bd, runs) == "(the 2 listed above)"


def test_the_findings_sentence_follows_the_rules_file():
    # fault: "The review found 12 faults" while the file's changes cite findings 1-11 only
    v5 = load("l7_record_v5")
    cfg = {
        "supersedes": {"why": "The review: findings 1-12 in changes_from_v1."},
        "changes_from_v1": [
            "S4 site (finding 1): x",
            "check (findings 2, 9): y",
            "import (findings 3, 8, 10): z",
        ]
        + [f"S2 (finding {n}): w" for n in (4, 5, 6, 7, 11)],
    }
    s = v5.findings_sentence(cfg)
    assert "cite findings 1–11 (finding 12 has no separate entry)" in s
    cfg["changes_from_v1"].append("text (finding 12): v")
    assert v5.findings_sentence(cfg).endswith("cite all of them.")
    cfg["changes_from_v1"].append("more (finding 13): u")
    with pytest.raises(SystemExit):
        v5.findings_sentence(cfg)
    import yaml

    real = v5.findings_sentence(yaml.safe_load(v5.RULES.read_text()))
    assert real.startswith("The review made 12 findings")


def test_the_level_label_uses_the_multiplication_sign():
    # fault: the four-level table said "Institution x domain" with an ASCII x
    v5 = load("l7_record_v5")
    assert v5.level_label("Institution x domain") == "Institution × domain"
    assert v5.level_label("Affiliation text") == "Affiliation text"


def test_standalone_pages_link_a_section_on_another_page_by_its_page():
    # fault: summary.html linked "#std-units", a section that lives on units_std.html
    rec = load("l7_gold_record")
    nav = [("summary", "Summary", "summary.html"), ("std-units", "Units", "units_std.html")]
    body = '<a href="#std-units">x</a><a href="#summary">y</a><a href="#std-units-rules">z</a>'
    out = rec.cross_page_links(body, ["summary"], nav)
    assert 'href="units_std.html#std-units"' in out and 'href="#summary"' in out
    assert 'href="#std-units-rules"' in out  # an anchor that is no section is left alone


HAVE = (
    (ROOT / "outputs_v2/unit_std/v2/check/score.json").exists()
    and (ROOT / "outputs_v2/analysis_v2_1/units_std_v2_close_merged/compare_with_main.csv").exists()
    and (ROOT / "manuscript_v11/network_explorer/build_manifest.json").exists()
    and (ROOT / "data/raw").exists()
)
if HAVE:  # as test_record_v3: the record builder needs the original settlement page
    from test_record_v3 import HAVE_SCORE

    HAVE = HAVE and HAVE_SCORE
needs_outputs = pytest.mark.skipif(not HAVE, reason="needs the saved outputs of the revision")


class AnyInputs:
    """An input list that takes files outside the project (the tests' altered copies), so that
    the hash checks, not the project-files rule, are what a test exercises."""

    def add(self, *paths):
        pass


@needs_outputs
def test_a_rules_file_that_is_not_the_frozen_one_stops_the_build(tmp_path, monkeypatch):
    v5 = load("l7_record_v5")
    changed = tmp_path / "units_std_v2.yaml"
    changed.write_text(v5.RULES.read_text() + "\n# edited after the freeze\n")
    monkeypatch.setattr(v5, "RULES", changed)
    with pytest.raises(SystemExit, match="units_std_v2.yaml SHA-256"):
        v5.rules_view(AnyInputs())


@needs_outputs
def test_answers_that_are_not_the_imported_ones_stop_the_build(tmp_path, monkeypatch):
    v5 = load("l7_record_v5")
    copy = tmp_path / "check_answers_A.csv"
    copy.write_text(v5.ANSWERS.read_text().replace(",same,", ",different,", 1))
    monkeypatch.setattr(v5, "ANSWERS", copy)
    with pytest.raises(SystemExit, match="answers SHA-256"):
        v5.check_view(AnyInputs())


@needs_outputs
def test_version_5_adds_the_standardized_units_and_keeps_version_4(tmp_path):
    rec = load("l7_gold_record")
    v3 = load("l7_record_v3")
    v5 = load("l7_record_v5")
    r4, _ = rec.build(4, preview=True)
    r5, csvs = rec.build(5, preview=True)
    p4, p5 = v3.sections(rec.helpers(r4), r4), v3.sections(rec.helpers(r5), r5)
    # version 4's sections are unchanged, but for the summary (its lists and status line)
    for k in p4:
        if k != "summary":
            assert p4[k] == p5[k], k
    # the summary lists gain the section's results, one decision and one deviation
    v4, v5r = r4["v3"], r5["v3"]
    assert len(v5r["decisions"]) == len(v4["decisions"]) + 1
    assert len(v5r["deviations"]) == len(v4["deviations"]) + 1
    q = [x for x in v5r["quantified"] if x["section"] == v5.SID]
    assert q and len(v5r["quantified"]) == len(v4["quantified"]) + len(q)
    for x in q:
        assert x["source"] in r5["inputs"], x
    # the timeline keeps version 4's events first, then the unit events in time order
    assert r5["timeline"][: len(r4["timeline"])] == r4["timeline"]
    added = [label for label, _ in r5["timeline"][len(r4["timeline"]) :]]
    assert any("rules version 2 frozen" in a for a in added)
    assert any("rating finished" in a for a in added)
    # the section is on its own page, after the analysis protocol
    pages, nav = r5["pages_nav"]
    sids = [s for s, _, _ in nav]
    assert sids[sids.index("analysis") + 1] == v5.SID
    assert pages[v5.PAGE][1] == [v5.SID]
    out = tmp_path / "record_v5"
    rec.write(r5, csvs, out, tmp_path / "record_v5.zip", tmp_path / "record_v5_artifact.html")
    page = (out / "gold_standard_record.html").read_text(encoding="utf-8")
    secs = re.findall(r'<section class="part" id="([^"]+)"', page)
    assert secs[secs.index("analysis") + 1] == v5.SID and secs[-1] == "files"
    ids = set(re.findall(r'\sid="([^"]+)"', page))
    assert set(re.findall(r'href="#([^"]+)"', page)) <= ids
    unit = (out / v5.PAGE).read_text(encoding="utf-8")
    # the official score is shown as scored; the sensitivity reading is labeled, never official
    sc = json.loads((ROOT / "outputs_v2/unit_std/v2/check/score.json").read_text())
    assert f"{100 * sc['merge_precision']['share_same']:.2f}%" in unit
    assert f"{100 * sc['missed_merge_rate']['share_same']:.2f}%" in unit
    assert "Sensitivity reading, not the official score." in unit
    assert (
        f"The official missed-merge rate stays {100 * sc['missed_merge_rate']['share_same']:.2f}%"
        in unit
    )
    # every pair is listed
    body = unit.split('id="t-su-pairs"')[1].split("</tbody>")[0]
    assert body.count("<tr") == 175 + 1  # the header row and 175 pairs
    # no personal name, e-mail address or home-folder path in any file of the record
    for p in out.rglob("*"):
        if p.suffix in (".html", ".csv", ".json", ".txt"):
            t = p.read_text(encoding="utf-8")
            assert not v3.NAMES_V3.search(t), p.name
            assert not rec.EMAIL.search(t) and not rec.HOME_PATH.search(t), p.name
    assert "author names withheld" in unit
    # the S1 and S6 glosses: shares of network-series unit occurrences; S6 counts the units
    # with an institution and says where the others are counted
    summ = json.loads((ROOT / "outputs_v2/unit_std/v2/summary.json").read_text())["units"]
    assert unit.count("of network-series unit occurrences") >= 2
    assert f"{summ['no_institution_and_V23']:,} more, without one, are counted under S1" in unit
    assert "Institution x domain" not in unit and "Institution × domain" in unit
    lv = (out / "data/std_units_levels.csv").read_text(encoding="utf-8")
    assert "Institution x domain" not in lv and "Institution × domain" in lv
    assert "by 10:04 CST (commit 094f25a" in unit and "by 10:20 CST" not in unit
    assert "2 more found by the explorer" in unit
    # every in-page link of a standalone page points to an id on that page; the combined page
    # and the artifact keep the section links in-page
    for p in out.glob("*.html"):
        t = p.read_text(encoding="utf-8")
        ids_p = set(re.findall(r'\sid="([^"]+)"', t))
        assert set(re.findall(r'href="#([^"]+)"', t)) <= ids_p, p.name
    # record.json's copies of the score and breakdown hold the pair texts the pages show
    import pandas as pd

    hc = pd.read_csv(out / "data/std_units_hand_check.csv", keep_default_na=False)
    shown = {int(x["item"]): x for _, x in hc.iterrows()}
    rj = json.loads((out / "record.json").read_text(encoding="utf-8"))["v5"]
    seen = 0

    def walk(o):
        nonlocal seen
        if isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, dict):
            if isinstance(o.get("item"), int) and o["item"] in shown:
                for f in ("name_a", "context_a", "name_b", "context_b"):
                    if f in o:
                        assert (o[f] or "") == shown[o["item"]][f], (o["item"], f)
                        seen += 1
            for v in o.values():
                walk(v)

    walk({k: rj[k] for k in ("score", "breakdown")})
    assert seen > 4 * 75
    summ_page = (out / "summary.html").read_text(encoding="utf-8")
    assert 'href="units_std.html#std-units"' in summ_page
    assert 'href="#std-units"' in page
    art = (tmp_path / "record_v5_artifact.html").read_text(encoding="utf-8")
    assert art.startswith("<title>Revision Record</title>") and v5.SID in art
    assert 'href="#std-units"' in art and "units_std.html#" not in art
    assert not re.search(r'(?:src|href)="https?:', page)  # self-contained
    assert (out / "data/std_units_hand_check.csv").exists()


def test_the_record_lists_project_files_only(tmp_path):
    # fault: an input outside the project would be listed by its absolute path, which holds
    # the user's home folder (a personal name on the record)
    v5 = load("l7_record_v5")
    f = tmp_path / "x.json"
    f.write_text("{}")
    with pytest.raises(SystemExit, match="outside the project"):
        v5.Inputs().add(f)
    inp = v5.Inputs()
    inp.add(v5.RULES, v5.RULES)
    assert inp.files == ["config/units_std_v2.yaml"]
