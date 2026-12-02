"""Record version 3 (scripts/revision/l7_record_v3.py): the summary of the whole revision.

Each test is built from a fault the record must not have: a number typed instead of read, a
quote that is not in its source, a person named, a rater page read, a version 1 or 2 page
changed, a section missing.
"""

import hashlib
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# The record reads the internal planning files (docs/revision/REVISION_PLAN.md, TASKS.md), which
# the public code release leaves out; tests that read them skip when they are absent.
PLAN_DOCS = ("REVISION_PLAN.md", "TASKS.md")
HAVE_PLAN_DOCS = all((ROOT / "docs/revision" / f).exists() for f in PLAN_DOCS)
needs_plan_docs = pytest.mark.skipif(not HAVE_PLAN_DOCS, reason="needs the internal planning files")


def load(name: str):
    path = ROOT / "scripts/revision" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@needs_plan_docs
def test_plan_steps_name_every_step_and_the_points_each_answers():
    v3 = load("l7_record_v3")
    points, steps = v3.plan_steps(v3.PLAN.read_text())
    keys = [s["step"] for s in steps]
    assert keys[:10] == [f"L{i}" for i in range(1, 11)]
    assert keys[10:] == [f"A{i}" for i in range(1, 14)]
    assert "P1" in points and "P18" in points
    l1 = next(s for s in steps if s["step"] == "L1")
    assert l1["points"] == ["P18", "P8"]
    with pytest.raises(SystemExit):  # a plan without its analysis steps
        v3.plan_steps(v3.PLAN.read_text().split("## 3. Analysis plan")[0])


def test_task_marks_keep_lettered_tasks_apart():
    v3 = load("l7_record_v3")
    text = (
        "- [x] **L1 Freeze.** x\n- [~] **L7a Anchor.** y\n- [x] **L7b Draw.** z\n"
        "- [ ] **L10 Freeze.**\n- [ ] **A1** w\n"
    )
    marks = v3.task_marks(text)
    assert v3.step_status("L1", marks) == "done"  # L10 is not L1
    assert v3.step_status("L7", marks) == "L7a in progress; L7b done"
    assert v3.step_status("A1", marks) == "open"
    assert v3.step_status("A2", marks) == "not listed"


def test_decision_quotes_are_checked_against_their_source(invented_names):
    v3 = load("l7_record_v3")
    entry = '- 2026-11-27 (15:33 CST): route changed: "I accept" said the first author.'
    src = {"tasks": [entry], "claude": [], "cfg_l3": []}
    good = {
        "date": "2026-11-27",
        "time": "15:33 CST",
        "who": "First author",
        "source": "tasks",
        "anchor": "route changed",
        "quotes": ["I accept"],
        "decision": "x",
    }
    assert v3.decision_rows([good], src)[0]["words"] == "“I accept”"
    with pytest.raises(SystemExit):  # a quote that is not in the entry
        v3.decision_rows([good | {"quotes": ["I agree"]}], src)
    with pytest.raises(SystemExit):  # an entry of another date
        v3.decision_rows([good | {"date": "2026-11-28"}], src)
    with pytest.raises(SystemExit):  # a time the entry does not hold
        v3.decision_rows([good | {"time": "16:00 CST"}], src)
    named = {"tasks": ['- 2026-11-27: route changed: "Zorbin agrees".'], "claude": [], "cfg_l3": []}
    with pytest.raises(SystemExit):  # a quote holding a name
        v3.decision_rows([good | {"time": "", "quotes": ["Zorbin agrees"]}], named)
    twice = {"tasks": src["tasks"] * 2, "claude": [], "cfg_l3": []}
    with pytest.raises(SystemExit):  # an anchor that matches two entries
        v3.decision_rows([good], twice)


@needs_plan_docs
def test_every_recorded_decision_is_found_in_the_project_files():
    v3 = load("l7_record_v3")
    rows = v3.decision_rows(v3.DECISIONS, v3.decision_sources())
    assert len(rows) == len(v3.DECISIONS)
    assert any("lean path" in r["words"] for r in rows)
    assert not any(v3.NAMES_V3.search(r["decision"] + r["words"]) for r in rows)


def test_people_are_named_by_role_and_a_name_stops_the_build(invented_names):
    # The names come from the scrub file (config/local/scrub_names.txt); here invented ones.
    v3 = load("l7_record_v3")
    s = (
        "Zorbin (first author), 27 Nov 2026: ok. Prof. Tandril agreed; Mirelle rated; "
        "Zorbin's go; Prof. Ostrak wrote."
    )
    out = v3.scrub(s)
    assert "the first author, 27 Nov" in out and "the first author's go" in out
    assert "the senior author agreed" in out and "rater B rated" in out
    assert "a co-author wrote" in out
    assert not v3.NAMES_V3.search(out)
    assert v3.scrub("Shahid Beheshti University") == "Shahid Beheshti University"
    assert v3.scrub("Ostrakov Institute, Zorbinsk") == "Ostrakov Institute, Zorbinsk"
    v3.check_names({"a": "<p>the first author</p>"})
    with pytest.raises(SystemExit):
        v3.check_names({"a": "<p>Vexa</p>"})
    with pytest.raises(SystemExit):  # inside an identifier too
        v3.check_names({"a": '{"only_zorbin_no": 1}'})
    assert v3.scrub_tree({"k": ["Zorbin"], "n": 3}) == {"k": ["the first author"], "n": 3}


def test_ledger_refuses_a_source_that_does_not_exist(tmp_path):
    v3 = load("l7_record_v3")
    led = v3.Ledger()
    with pytest.raises(SystemExit):
        led.add("L1", "x", "1", "1", "", v3.ROOT / "outputs_v2/no_such_file.json", "cohort")


def test_values_are_formatted_once_from_the_file():
    v3 = load("l7_record_v3")
    assert v3.cell_value(0.9449) == "94.5%"  # a share, never truncated to 0
    assert v3.cell_value(15265) == "15,265"
    assert v3.cell_value(2.5) == "2.50"
    assert v3.share(94, 100) == "94.0%"
    assert v3.share(14453, 14456) == "99.98%" and v3.share(3, 61610) == "0.005%"  # never 100.0%
    assert v3.share(196, 196) == "100.0%" and v3.share(0, 9) == "0.0%"
    h = load("l7_gold_record").helpers({"domains": {}})
    html = v3.frame(h, "t", [{"year": "2016", "n": "1234"}], [("year", "Year"), ("n", "N")])
    assert ">2016<" in html and ">1,234<" in html  # years keep no separator


def test_checks_state_reads_only_collect_manifests(tmp_path, monkeypatch):
    v3 = load("l7_record_v3")
    ag = load("l7_rater_agreement")
    monkeypatch.setattr(v3, "CHECKS_OUT", tmp_path)
    monkeypatch.setattr(v3, "ROOT", tmp_path)
    led = v3.Ledger()
    st = v3.checks_state(ag, led)
    assert st["collected"] == {} and st["score"] is None and not led.rows
    (tmp_path / "collect_country_manifest.json").write_text(
        json.dumps(
            {
                "counts": {"items": 200},
                "verdict_counts": {"correct": 190, "wrong_country": 10},
                "outputs": {},
            }
        )
    )
    (tmp_path / "answers").mkdir()  # a rater page's store is never read
    (tmp_path / "answers/A-1.json").write_text("{not json")
    (tmp_path / "import_manifest.json").write_text("{}")
    st = v3.checks_state(ag, led)
    assert st["collected"]["country"]["n"] == 200 and not st["verdicts_withheld"]
    row = led.rows[-1]
    assert row["step"] == "L8" and row["value"].startswith("190 (95.0%)") and row["ci95"]


def test_checks_verdicts_are_withheld_while_the_first_author_may_be_rating(tmp_path, monkeypatch):
    """Fault: a record built after Opus's readings were collected, but before the first author's
    50 were imported, showed Opus's verdict counts (by route for the institutions) on a page he
    reads while rating; the checks step itself keeps every verdict off screen until then."""
    v3 = load("l7_record_v3")
    ag = load("l7_rater_agreement")
    monkeypatch.setattr(v3, "CHECKS_OUT", tmp_path / "records")
    monkeypatch.setattr(v3, "ROOT", tmp_path)
    (tmp_path / "records").mkdir()
    verdicts = tmp_path / "data/verdicts/institution.parquet"
    verdicts.parent.mkdir(parents=True)
    verdicts.write_bytes(b"not a parquet file")  # never opened before the import
    (tmp_path / "records/collect_institution_manifest.json").write_text(
        json.dumps(
            {
                "counts": {"items": 300},
                "verdict_counts": {"correct": 285, "wrong_level": 15},
                "outputs": {"data/verdicts/institution.parquet": "0" * 64},
            }
        )
    )
    led = v3.Ledger()
    st = v3.checks_state(ag, led)
    rec = st["collected"]["institution"]
    assert st["verdicts_withheld"] and rec["withheld"]
    assert rec["n"] == 300 and rec["counts"] == {} and rec["by_route"] is None
    assert not led.rows  # no Opus figure in the quantified results
    v = {"checks": {"state": st}}
    assert "withheld" in v3.status_line(v) and "285" not in v3.status_line(v)


def fake_score(folder: Path) -> dict:
    """A small score file in the shape checks_v2_1.py writes, with its import and collect
    manifests; its figures differ from the real ones, and its merge and duplicate estimates hold
    a value (777) that must never be shown."""
    import hashlib

    folder.mkdir(parents=True)
    (folder / "score").mkdir()
    digests = {}
    for s in ("institution", "country", "funder"):
        p = folder / f"collect_{s}_manifest.json"
        p.write_text(json.dumps({"counts": {"items": 10}, "verdict_counts": {"correct": 10}}))
        digests[s] = hashlib.sha256(p.read_bytes()).hexdigest()
    (folder / "import_manifest.json").write_text(json.dumps({"step": "import"}))
    imp = hashlib.sha256((folder / "import_manifest.json").read_bytes()).hexdigest()

    def kn(k, n, lo, hi):
        return {"k": k, "n": n, "share": k / n, "ci95": [lo, hi]}

    def stratum(k, counts):
        return {"correct": kn(k, 100, 0.5, 0.9), "counts": counts}

    weights = {"first_round": 0.7, "offline_ror": 0.2, "local": 0.1}

    def side(fr, fr_counts, w_share, lo, hi):
        return {
            "by_stratum": {
                "first_round": stratum(fr, fr_counts),
                "offline_ror": stratum(98, {"correct": 98, "unsure": 2}),
                "local": stratum(93, {"correct": 93, "wrong_level": 7}),
            },
            "overall_weighted": {
                "share": w_share,
                "ci95": [lo, hi],
                "n_effective": 151.25,
                "n": 300,
                "weights": weights,
            },
            "false_merges": {"local_keys": kn(777, 1000, 0.7, 0.8)},
            "false_splits": {"by_route": {"local": kn(777, 1000, 0.7, 0.8)}},
        }

    def agreement(agree, kappa, unin):
        return {
            "n": 50,
            "agree": agree,
            "agreement": agree / 50,
            "agreement_ci95": [0.61, 0.88],
            "kappa": kappa,
            "ac1": 0.7712,
            "dominant": {"verdict": "correct", "share": 0.92},
            "kappa_uninformative": unin,
            "kappa_ci95": [-0.2, 0.31],
            "ac1_ci95": [0.6431, 0.8822],
            "not_reference": {"reference": "correct", "either": 9, "opus": 4, "uday": 5},
        }

    plainly = "81.2% correct (weighted): below the 95% target; the target is missed."
    opus = side(71, {"correct": 71, "wrong_level": 20, "wrong_institution": 9}, 0.7987, 0.73, 0.85)
    first = side(
        73, {"correct": 73, "wrong_level": 18, "wrong_institution": 9}, 0.8123, 0.7444, 0.8661
    )

    def labelled(k):
        return {
            "opus": {"correct": kn(k, 200, 0.9, 0.97)},
            "with_uday": {"correct": kn(k, 200, 0.9, 0.97)},
        }

    res = {
        "scored_at": "2026-11-28T18:10:29+00:00",
        "institution": {
            "route_units": {"first_round": 7000, "offline_ror": 2000, "local": 1000},
            "routes_outside_the_draw": {"not_identifiable": 31, "direct_id": 12},
            "opus": opus,
            "with_uday": first,
            "agreement": {"verdict": agreement(47, 0.5511, False)},
            "gate": {
                "opus": {
                    "target": 0.95,
                    "status": "proposed (plan L3)",
                    "share": 0.7987,
                    "met": False,
                    "plainly": "79.9% correct (weighted): below the 95% target; "
                    "the target is missed.",
                },
                "with_uday": {
                    "target": 0.95,
                    "status": "proposed (plan L3)",
                    "share": 0.8123,
                    "met": False,
                    "plainly": plainly,
                },
            },
            "gate_target": "with_uday",
            "agreement_blind": agreement(41, -0.0712, True),
            "with_uday_blind": {
                "share": 0.8288,
                "ci95": [0.7601, 0.8812],
                "n_effective": 150.0,
                "n": 300,
                "weights": weights,
            },
            "revised_after_review": ["I07", "I22"],
        },
        "rules": {"gates": "decided by the first author"},
        "inputs": {"collect_manifests_sha256": digests, "import_manifest_sha256": imp},
    }
    for key, k, labels in (
        ("country", 190, {"a country": 190}),
        ("funder", 196, {"US federal": 100, "non-US or international": 96}),
    ):
        res[key] = labelled(k) | {
            "opus_by_label": {lab: {"correct": kn(x, x, 0.9, 1.0)} for lab, x in labels.items()},
            "agreement": {"n": 0, "agree": 0},
            "gate": "no accuracy target is decided; reported as it is",
        }
        res[key]["opus"]["correct"]["ci95"] = [0.9101, 0.9733]
    (folder / "score/results.json").write_text(json.dumps(res))
    return res


@needs_plan_docs
def test_version_4_shows_the_checks_score_read_from_results_json_only(tmp_path, monkeypatch):
    """Fault: the record said the checks step had a score "not shown in this version". From
    version 4 the scored checks are shown, every figure read from results.json; version 3 still
    leaves them unshown; no merge or duplicate result appears (not reported, by the first
    author's decision); the file's keys never put the first author's name on the page."""
    v3 = load("l7_record_v3")
    ag = load("l7_rater_agreement")
    h = load("l7_gold_record").helpers({"domains": {}})
    monkeypatch.setattr(v3, "CHECKS_OUT", tmp_path / "checks")
    monkeypatch.setattr(v3, "ROOT", tmp_path)
    fake_score(tmp_path / "checks")
    led = v3.Ledger()
    assert v3.checks_score(ag, led, 3) is None and not led.rows  # version 3 is unchanged
    sc = v3.checks_score(ag, led, 4)
    page = v3.score_html(h, sc)
    v = {"checks": {"state": {"score": "x", "collected": {}}, "score_view": sc}}
    status = v3.status_line(v)
    dev = v3.score_deviation(
        sc,
        "run now; if the 95% gate is missed, keep every route in the main network, move the "
        "ROR-only check (s06) into the main text, and name the miss (question 2, the "
        "recommended option)",
    )
    every = page + status + json.dumps(sc) + json.dumps(dev) + json.dumps(led.rows)
    # L3: the target's result as the file names it, with its basis and interval
    plainly = "81.2% correct (weighted): below the 95% target; the target is missed"
    assert plainly in page and plainly in status and plainly in dev["done"]
    assert "with the first author's verdicts in place on his 50; 95% CI 74.4–86.6" in status
    assert "not shown in this version" not in status
    # by route, Opus alone and with the first author's verdicts, and the units outside the draw
    assert "73 of 100 (73.0%; 50.0–90.0)" in page and "71 of 100 (71.0%" in page
    assert "98 of 100" in page and "93 of 100" in page and "79.9% (73.0–85.0)" in page
    assert "direct id 12" in page and "not identifiable 31" in page
    assert "82.9% (95% CI 76.0–88.1)" in page  # with his blind verdicts
    # blind agreement first, kappa named uninformative as the file says, the revised items
    assert "41 of 50" in page and "82.0% (61.0–88.0)" in page and "0.77 (0.64–0.88)" in page
    assert "-0.07 (-0.20 to 0.31), uninformative (correct makes up 92.0% of the verdicts)" in page
    assert "0.55 (-0.20 to 0.31)<" in page  # after review: kappa informative, not so named
    assert "47 of 50" in page and "revised 2 (I07, I22)" in page
    assert (
        "after seeing the AI verdicts" in page and "The blind agreement is the primary one" in page
    )
    # L8 and L9: Opus alone, no human check, no target
    assert "190 of 200 (95.0%; 91.0–97.3)" in page and "196 of 200 (98.0%" in page
    assert "no human check was made (lean path)" in page
    assert "no accuracy target is decided; reported as it is" in page
    # the deviation: the target missed, the rule applied, the route pattern named
    assert dev["plan"] == "At least 95% of the institution assignments correct (plan L3, proposed)."
    assert (
        "The lowest route is the first round: 73 of 100 correct "
        "(18 wrong level, 9 wrong institution)" in dev["done"]
    )
    assert "holds 70.0% of the units; offline ROR 98 of 100, local 93 of 100" in dev["done"]
    assert dev["reason"].endswith(
        "institution_level.acceptance.l3_gate): keep every route in the main network, move the "
        "ROR-only check (s06) into the main text, and name the miss."
    )
    # every quantified row reads results.json; no merge or duplicate figure; no name
    assert led.rows and {r["source"] for r in led.rows} == {"checks/score/results.json"}
    assert {r["step"] for r in led.rows} == {"L3", "L8", "L9"}
    assert "777" not in every and "77.7" not in every
    assert not v3.NAMES_V3.search(every)
    # the score must match the manifests it records, and name a gate target the record knows
    (tmp_path / "checks/import_manifest.json").write_text("{}")
    with pytest.raises(SystemExit):
        v3.checks_score(ag, v3.Ledger(), 4)
    res = fake_score(tmp_path / "checks2")
    res["institution"]["gate_target"] = "someone"
    (tmp_path / "checks2/score/results.json").write_text(json.dumps(res))
    monkeypatch.setattr(v3, "CHECKS_OUT", tmp_path / "checks2")
    with pytest.raises(SystemExit):
        v3.checks_score(ag, v3.Ledger(), 4)


def test_the_institution_stage_sentence_follows_runs_log():
    """Fault: 'No institution-level analysis result exists yet' was typed; it now follows the
    stages runs.log records."""
    v3 = load("l7_record_v3")
    before = {"analysis": {"stages": [{"stage": "interim"}, {"stage": "audited"}]}}
    after = {"analysis": {"stages": [{"stage": "audited"}, {"stage": "institutions"}]}}
    assert v3.il_sentence(before) == "No institution-level analysis result exists yet."
    assert "not shown in this version" in v3.il_sentence(after)


def test_a_stage_folder_is_named_from_the_project_root(tmp_path, monkeypatch):
    """Fault: runs.log gave the institution stage's folder as an absolute path, so the record
    held the home folder's name and the build stopped on it."""
    v3 = load("l7_record_v3")
    root = tmp_path.resolve() / "home/someone/project"
    monkeypatch.setattr(v3, "ROOT", root)
    rel = "outputs_v2/analysis_v2_1/institutions_validated"
    assert v3.stage_folder(str(root / rel)) == rel
    assert v3.stage_folder(rel) == rel


def test_settlement_split_is_counted_from_the_written_gold_set():
    """Fault: the split of the settled disagreements (to rater A's code, to rater B's) was
    credited to settlement_import.json, which does not hold it; it is counted from the gold set
    record version 2 wrote, and must equal this build's."""
    import pandas as pd

    v3 = load("l7_record_v3")
    g = pd.DataFrame(
        {
            "decided": ["settled", "settled", "settled", "agreed"],
            "settlement_group": ["disagree", "disagree", "flagged", ""],
            "code_a": ["V01", "V02", "V03", "V04"],
            "code_b": ["V05", "V06", "V03", "V04"],
            "gold_code": ["V01", "V06", "V03", "V04"],
        }
    )
    assert v3.settlement_split(g) == {"settled": 3, "to_rater_a_code": 1, "to_rater_b_code": 1}


@needs_plan_docs
def test_a_deviation_cites_a_log_entry_that_holds_its_decision():
    """Fault: the hand-check deviation gave a reason (time to the due date) that no record
    states; it now cites the log entry, which the build checks."""
    v3 = load("l7_record_v3")
    start, words = v3.HAND_CHECKS_LOG
    assert v3.log_entry_holds(f"{start}: x. (5) Hand checks: Opus reads 300.", start, words)
    assert not v3.log_entry_holds(f"{start}: x. (5) Something else.", start, words)
    assert not v3.log_entry_holds(f"{start}: {words}\n{start}: {words}", start, words)
    assert v3.log_entry_holds(v3.TASKS.read_text(), start, words)


def test_pages_of_versions_1_and_2_are_unchanged_and_version_3_holds_them_all():
    rec = load("l7_gold_record")
    assert rec.pages_nav({}) == (rec.PAGES, rec.NAV)
    assert rec.pages_nav({"v2": {"final": 1}}) == (rec.PAGES_V2, rec.NAV_V2)
    v3 = load("l7_record_v3")
    pages, nav = v3.pages_nav(rec.PAGES_V2)
    combined = pages["gold_standard_record.html"][1]
    assert set(rec.PAGES_V2["gold_standard_record.html"][1]) <= set(combined)
    for name, (_, ids) in rec.PAGES_V2.items():
        if name != "gold_standard_record.html":
            assert pages[name][1] == ids
    assert [sid for sid, _, _ in nav] == combined


HAVE_OUTPUTS = (ROOT / "outputs_v2/l3_local/report.json").exists() and (
    ROOT / "outputs_v2/l7_gold/gold_lock.json"
).exists()


def _settlement_is_original() -> bool:
    """False in the public release, whose settlement page is a de-identified copy (the settling
    account's ID replaced by "rater A"), so it no longer matches its import record and the
    record builder stops, as it should."""
    page = ROOT / "data/labels_v2/gold/settlement_page.csv"
    rec = ROOT / "outputs_v2/l7_gold/settlement_import.json"
    if not (page.exists() and rec.exists()):
        return False
    want = json.loads(rec.read_text()).get("csv_sha256")
    return hashlib.sha256(page.read_bytes()).hexdigest() == want


HAVE_OUTPUTS = HAVE_OUTPUTS and _settlement_is_original()


@pytest.mark.skipif(not HAVE_OUTPUTS, reason="needs the saved outputs of the revision")
def test_version_3_builds_every_section_from_saved_files_and_keeps_version_2(tmp_path):
    rec = load("l7_gold_record")
    rv = load("l7_record_v2")
    r2, _ = rec.build(2, preview=True)
    r3, csvs = rec.build(3, preview=True)
    h2, h3 = rec.helpers(r2), rec.helpers(r3)
    # the sections of version 2 are unchanged
    assert rec.cleaning(r2) == rec.cleaning(r3)
    assert rec.rater_section(r2, "B") == rec.rater_section(r3, "B")
    assert rec.settlement_section(r2) == rec.settlement_section(r3)
    for f in ("revision_section", "practice_section", "validation_section", "labeling_section"):
        assert getattr(rv, f)(h2, r2["v2"]) == getattr(rv, f)(h3, r3["v2"])
    assert r2["deviations"] == r3["deviations"] and r2["timeline"] == r3["timeline"]
    # every quantified row names a source the record lists with its hash
    v = r3["v3"]
    assert len(v["quantified"]) > 50
    for row in v["quantified"]:
        assert row["source"] in r3["inputs"], row
        assert (ROOT / row["source"]).exists()
    assert "scripts/revision/l7_record_v3.py" in r3["inputs"]
    # the settlement split is credited to the file that holds it
    settle = next(x for x in v["quantified"] if x["measure"].startswith("Gold units settled"))
    assert settle["source"] == "outputs_v2/l7_gold/record_v2/data/gold_set.csv"
    # identity_rejections.csv counts rejected agency-name matches, not grant entries
    ident = [x for x in v["quantified"] if "identity check" in x["measure"]]
    assert len(ident) == 1 and ident[0]["measure"].startswith("Federal agency-name matches")
    out = tmp_path / "record_v3"
    rec.write(r3, csvs, out, tmp_path / "record_v3.zip", tmp_path / "record_v3_artifact.html")
    page = (out / "gold_standard_record.html").read_text(encoding="utf-8")
    secs = re.findall(r'<section class="part" id="([^"]+)"', page)
    assert secs[0] == "summary"
    new = (
        "cohort",
        "units",
        "domain",
        "institutions",
        "countries",
        "funders",
        "checks",
        "analysis",
    )
    assert set(new) <= set(secs) and secs[-1] == "files"
    assert set(rec.PAGES_V2["gold_standard_record.html"][1]) <= set(secs)
    ids = set(re.findall(r'\sid="([^"]+)"', page))
    assert set(re.findall(r'href="#([^"]+)"', page)) <= ids
    assert not rec.EMAIL.search(page)
    names = load("l7_record_v3").NAMES_V3
    assert not names.search(page) and not names.search((out / "record.json").read_text())
    assert not re.search(r'(?:src|href)="https?:', page)  # self-contained
    art = (tmp_path / "record_v3_artifact.html").read_text(encoding="utf-8")
    assert art.startswith("<title>Revision Record</title>") and "<!doctype" not in art
    assert (out / "data/quantified_results.csv").exists() and (out / "MANIFEST.txt").exists()


HAVE_SCORE = HAVE_OUTPUTS and (ROOT / "outputs_v2/checks_v2_1/score/results.json").exists()


@pytest.mark.skipif(not HAVE_SCORE, reason="needs the scored checks of the revision")
def test_version_4_adds_the_scored_checks_and_keeps_version_3(tmp_path):
    rec = load("l7_gold_record")
    v3 = load("l7_record_v3")
    r3, _ = rec.build(3, preview=True)
    r4, csvs = rec.build(4, preview=True)
    p3, p4 = v3.sections(rec.helpers(r3), r3), v3.sections(rec.helpers(r4), r4)
    # version 3 still leaves the score unshown; version 4 shows it
    assert "score_view" not in r3["v3"]["checks"] and "score_view" in r4["v3"]["checks"]
    assert "has a score (outputs_v2/checks_v2_1/score/), not shown in this version" in p3["summary"]
    assert "not shown in this version" not in p4["checks"]
    assert "the target is missed" in p4["checks"] and "the target is missed" in p4["institutions"]
    assert "(as designed; not reported, by the first author" in p4["checks"]
    assert "not reported, by the first author" not in p3["checks"]
    # only the summary, the institutions and the checks sections change
    for k in p3:
        if k not in ("summary", "institutions", "checks"):
            assert p3[k] == p4[k], k
    q3 = [x for x in r3["v3"]["quantified"] if x["section"] == "checks"]
    q4 = [x for x in r4["v3"]["quantified"] if x["section"] == "checks"]
    assert all(x["source"] != "outputs_v2/checks_v2_1/score/results.json" for x in q3)
    assert q4 and all(x["source"] == "outputs_v2/checks_v2_1/score/results.json" for x in q4)
    assert len(r4["v3"]["deviations"]) == len(r3["v3"]["deviations"]) + 1
    assert len(r4["v3"]["decisions"]) == len(r3["v3"]["decisions"]) + 2
    out = tmp_path / "record_v4"
    rec.write(r4, csvs, out, tmp_path / "record_v4.zip", tmp_path / "record_v4_artifact.html")
    page = (out / "gold_standard_record.html").read_text(encoding="utf-8")
    assert not rec.EMAIL.search(page) and not v3.NAMES_V3.search(page)
    assert not v3.NAMES_V3.search((out / "record.json").read_text())
