"""Revision scripts: rater workbooks (L7b) and hand-check files (L2)."""

import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]


def load(name: str):
    path = ROOT / "scripts/revision" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_rater_workbook_carries_the_models_rules(tmp_path):
    l7 = load("l7_draw_gold")
    items = pd.DataFrame({"item": [1, 2], "unit_text": ["Department of Medicine", "Novartis"]})
    path = tmp_path / "rater_X.xlsx"
    l7.write_sheet(path, items, l7.codebook_table(), "X")
    wb = load_workbook(path)
    assert wb.sheetnames == ["Instructions", "Labels", "Codebook", "Rules", "Lists"]
    assert wb.active.title == "Labels"
    rules = [r[0] for r in wb["Rules"].iter_rows(values_only=True) if r[0]]
    prompt = (ROOT / "config/prompts/codebook_v2_prompt.md").read_text().replace("**", "")
    assert rules[0] == "DECISION RULES"
    assert any(r.startswith("1. Company first.") for r in rules)
    assert any("Bariatric and metabolic surgery are V09." in r for r in rules)
    for r in rules:
        if not r.isupper():
            assert r.strip() in prompt
    assert len([r for r in wb["Codebook"].iter_rows(min_row=2, values_only=True)]) == 23
    texts = [r[1] for r in wb["Labels"].iter_rows(min_row=2, values_only=True)]
    assert texts == ["Department of Medicine", "Novartis"]


def test_filled_handcheck_is_never_overwritten(tmp_path):
    l2 = load("l2_build_units")
    path = tmp_path / "handcheck_mappings_200.csv"
    pd.DataFrame({"string_id": ["s1"], "ok_yes_no": [""]}).to_csv(path, index=False)
    assert l2.safe_handcheck_path(path) == path
    pd.DataFrame({"string_id": ["s1"], "ok_yes_no": ["yes"]}).to_csv(path, index=False)
    assert l2.safe_handcheck_path(path).name == "handcheck_mappings_200_rebuilt.csv"


def test_additions_path_recorded_relative_whatever_its_form(monkeypatch, tmp_path):
    # The go-day rebuild stopped on `--additions data/raw_v2/...` (relative path).
    l2 = load("l2_build_units")
    monkeypatch.chdir(ROOT)
    rel = Path("data/raw_v2/pubmed_records_block2_missing_69.jsonl")
    assert l2.root_relative(rel) == str(rel)
    assert l2.root_relative(ROOT / rel) == str(rel)
    outside = tmp_path / "extra.jsonl"
    assert l2.root_relative(outside) == str(outside.resolve())


def test_handcheck_sheet_round_trip_keeps_answers_and_text(tmp_path):
    # Excel on a Mac garbles UTF-8 CSVs, so the checker fills an .xlsx; answers come back by key.
    hs = load("l2_handcheck_sheets")
    csv = pd.DataFrame(
        {
            "string_id": ["s1", "s1", "s2"],
            "raw_string": ["Université de Montréal; CHU", "same", "Zürich"],
            "part_index": ["0", "1", "0"],
            "unit_text": ["Université de Montréal", "CHU", "Zürich"],
            "ok_yes_no": ["", "", ""],
            "note": ["", "", ""],
        }
    )
    path = tmp_path / "h.xlsx"
    hs.write_sheet(csv, path, "splits")
    from openpyxl import load_workbook as lw

    wb = lw(path)
    ws = wb["Check"]
    assert ws["D2"].value == "Université de Montréal"
    ws["E2"], ws["E3"], ws["F3"] = "Yes", "no", "cut from its university"
    wb.save(path)
    answers = hs.read_answers(path)
    merged = hs.merge_answers(csv, answers, partial=True)
    assert merged["ok_yes_no"].tolist() == ["yes", "no", ""]
    assert merged["note"].tolist()[1] == "cut from its university"
    assert merged["raw_string"].tolist() == csv["raw_string"].tolist()
    import pytest

    with pytest.raises(SystemExit):
        hs.merge_answers(csv, answers, partial=False)


def test_rebuild_keeps_the_hand_check_sample_and_spares_a_sheet_in_use(tmp_path):
    # Go day 25 Nov 2026: a rule fix during the hand checks must not redraw the sample.
    l2 = load("l2_build_units")
    path = tmp_path / "handcheck_splits_100.csv"
    pd.DataFrame({"string_id": ["s2", "s2", "s9"], "ok_yes_no": ["", "", ""]}).to_csv(
        path, index=False
    )
    pool = pd.Series([f"s{i}" for i in range(50)])
    assert l2.hand_check_strings(path, pool, 2).tolist() == ["s2", "s9"]
    assert l2.hand_check_strings(tmp_path / "none.csv", pool, 2).tolist() == (
        pool.sample(n=2, random_state=l2.SEED).tolist()
    )
    assert l2.safe_handcheck_path(path) == path
    path.with_suffix(".xlsx").write_bytes(b"")
    assert l2.safe_handcheck_path(path).name == "handcheck_splits_100_rebuilt.csv"


def test_changed_strings_lists_only_strings_whose_units_differ():
    l2 = load("l2_build_units")
    old = pd.DataFrame(
        {
            "string_id": ["a", "b"],
            "raw_string": ["A; B", "C"],
            "part_index": [0, 0],
            "unit_text": ["A; B", "C"],
        }
    )
    new = pd.DataFrame(
        {
            "string_id": ["a", "a", "b"],
            "raw_string": ["A; B", "A; B", "C"],
            "part_index": [0, 1, 0],
            "unit_text": ["A", "B", "C"],
        }
    )
    diff = l2.changed_strings(old, new)
    assert diff["string_id"].tolist() == ["a"]
    assert diff.loc[0, "units_before"] == "A; B" and diff.loc[0, "units_after"] == "A || B"


def _page_doc(folder, doc_id, sheet, sid, part, ok, note=""):
    import json

    body = {"sheet": sheet, "string_id": sid, "part_index": part, "ok": ok, "note": note}
    (folder / f"{doc_id}.json").write_text(json.dumps({**body, "at": "2026-11-25T23:02:25Z"}))


def test_page_answers_line_up_with_the_csv_rows(tmp_path):
    # Go day 25 Nov 2026: the phone page keeps one document per row, id <m|s|r>-<string>-<part>.
    import pytest

    hs = load("l2_handcheck_sheets")
    _page_doc(tmp_path, "s-s1-1", "splits", "s1", 1, "no", "title kept")
    _page_doc(tmp_path, "s-s1-0", "splits", "s1", 0, "Yes")
    _page_doc(tmp_path, "m-s7-0", "mappings", "s7", 0, "yes")
    docs = hs.read_page_answers(tmp_path)
    assert [d["id"] for d in docs] == ["m-s7-0", "s-s1-0", "s-s1-1"]
    csv = pd.DataFrame(
        {
            "string_id": ["s1", "s1", "s2"],
            "raw_string": ["A; B", "A; B", "C"],
            "part_index": ["0", "1", "0"],
            "unit_text": ["A", "B", "C"],
            "ok_yes_no": ["", "", ""],
            "note": ["", "", ""],
        }
    )
    got = hs.page_answers(csv, docs, "splits")
    assert got["ok_yes_no"].tolist() == ["yes", "no", ""]  # s2 not answered: blank, not dropped
    merged = hs.merge_answers(csv, got, partial=True)
    assert merged["note"].tolist() == ["", "title kept", ""]
    assert merged["unit_text"].tolist() == ["A", "B", "C"]
    with pytest.raises(SystemExit):
        hs.merge_answers(csv, got, partial=False)
    with pytest.raises(SystemExit):  # an answer for a row the CSV does not hold
        hs.page_answers(csv.iloc[:1], docs, "splits")
    _page_doc(tmp_path, "r-s1-0", "splits", "s1", 0, "yes")  # id and fields disagree
    with pytest.raises(SystemExit):
        hs.read_page_answers(tmp_path)


def test_recheck_takes_only_sampled_strings_a_fix_changed():
    hs = load("l2_handcheck_sheets")
    smap = pd.DataFrame(
        {
            "string_id": ["a", "a", "b", "c"],
            "raw_string": ["X; Y", "X; Y", "Z", "W"],
            "part_index": [1, 0, 0, 0],
            "unit_text": ["Y", "X", "Z", "W"],
        }
    )
    rows = hs.recheck_rows({"a", "b"}, {"a", "c"}, smap)
    assert rows["unit_text"].tolist() == ["X", "Y"]
    assert rows["part_index"].tolist() == ["0", "1"]
    assert rows.columns.tolist() == hs.CSV_COLUMNS


def test_compare_counts_each_readers_no():
    hs = load("l2_handcheck_sheets")
    human = pd.DataFrame(
        {
            "sheet": ["mappings", "splits", "splits"],
            "string_id": ["a", "b", "b"],
            "part_index": ["0", "0", "1"],
            "unit_text": ["A", "B1", "B2"],
            "ok_yes_no": ["yes", "no", "yes"],
            "note": ["", "title kept", ""],
        }
    )
    second = pd.DataFrame(
        {
            "source_file": ["handcheck_mappings_200.csv"] + ["handcheck_splits_100.csv"] * 2,
            "string_id": ["a", "b", "b"],
            "part_index": ["0", "0", "1"],
            "reader_1_problem": ["", "", "cut from its university"],
            "reader_2_problem": ["", "", ""],
            "judge_reasons": ["", "", ""],
            "final": ["yes", "yes", "no"],
        }
    )
    result, flagged = hs.compare(human, second)
    assert result["all"] == {
        "rows": 3,
        "agree": 1,
        "both_yes": 1,
        "both_no": 0,
        "only_uday_no": 1,
        "only_second_reading_no": 1,
    }
    assert result["splits"]["rows"] == 2
    assert flagged["second_reading_reason"].tolist() == ["", "cut from its university"]


def test_rater_page_items_and_answers_round_trip(tmp_path):
    # Go day 25 Nov 2026: rater A labels on a phone page; the workbook stays blank.
    import json

    import pytest

    l7, rp = load("l7_draw_gold"), load("l7_rater_page")
    items = pd.DataFrame({"item": [1, 2, 3], "unit_text": ["Novartis", "Eye Hospital", "Zürich"]})
    path = tmp_path / "rater_A.xlsx"
    l7.write_sheet(path, items, l7.codebook_table(), "A")
    doc = rp.read_items(path, "A")
    assert doc["n"] == 3 and doc["rater"] == "A"
    assert [it["text"] for it in doc["items"]] == ["Novartis", "Eye Hospital", "Zürich"]
    assert len(doc["items_sha256"]) == 64
    with pytest.raises(SystemExit):  # the wrong rater's workbook
        rp.read_items(path, "B")

    answers = tmp_path / "answers"
    answers.mkdir()

    def put(doc_id, **body):
        (answers / f"{doc_id}.json").write_text(json.dumps(body))

    put("A-001", rater="A", item=1, code="V21", unresolved=False, note="", at="t1")
    put("A-003", rater="A", item=3, code="V23", unresolved=True, note=" city\n only ", at="t3")
    got = rp.read_answers(answers, "A", 3)
    assert got["code"].tolist() == ["V21", "", "V23"]  # item 2 not answered: blank row kept
    assert got["unresolved"].tolist() == ["", "", "yes"]
    assert got["note"].tolist()[2] == "city only"
    put("A-002", rater="A", item=2, code="V24", unresolved=False, note="", at="t2")
    with pytest.raises(SystemExit):  # not a code of codebook v2
        rp.read_answers(answers, "A", 3)
    (answers / "A-002.json").unlink()
    put("A-004", rater="A", item=4, code="V01", unresolved=False, note="", at="t4")
    with pytest.raises(SystemExit):  # beyond the rater's items
        rp.read_answers(answers, "A", 3)


def test_rater_page_refuses_a_workbook_already_in_use(tmp_path):
    import pytest
    from openpyxl import load_workbook as lw

    l7, rp = load("l7_draw_gold"), load("l7_rater_page")
    items = pd.DataFrame({"item": [1], "unit_text": ["Novartis"]})
    path = tmp_path / "rater_A.xlsx"
    l7.write_sheet(path, items, l7.codebook_table(), "A")
    wb = lw(path)
    wb["Labels"]["C2"] = "V21 Industry"
    wb.save(path)
    with pytest.raises(SystemExit):
        rp.read_items(path, "A")


def test_rater_page_import_refuses_an_empty_folder(tmp_path):
    # ArtifactData saves documents under <out_dir>/answers/; pointing at out_dir must stop.
    import pytest

    rp = load("l7_rater_page")
    with pytest.raises(SystemExit):
        rp.read_answers(tmp_path, "A", 3)


def test_rater_dropdowns_refuse_typed_values(tmp_path):
    # Go-day review: openpyxl's default let Excel keep 'V04' or 'y' typed into rater B's sheet.
    from openpyxl import load_workbook as lw

    l7, rp = load("l7_draw_gold"), load("l7_rater_page")
    items = pd.DataFrame({"item": [1, 2], "unit_text": ["Novartis", "Zürich"]})
    path = tmp_path / "rater_B.xlsx"
    l7.write_sheet(path, items, l7.codebook_table(), "B")
    dvs = lw(path)["Labels"].data_validations.dataValidation
    assert len(dvs) == 2 and all(dv.showErrorMessage and dv.errorStyle == "stop" for dv in dvs)
    wb = lw(path)  # a workbook written before the fix
    for dv in wb["Labels"].data_validations.dataValidation:
        dv.showErrorMessage, dv.errorStyle = False, None
    wb.save(path)
    assert rp.strict_dropdowns(path) == 2
    wb = lw(path)
    assert all(dv.showErrorMessage for dv in wb["Labels"].data_validations.dataValidation)
    assert [c.value for c in wb["Labels"]["B"]][1:] == ["Novartis", "Zürich"]
    assert wb["Lists"].sheet_state == "hidden"


def test_rater_page_import_checks_the_items_the_page_served(tmp_path):
    # Go-day review: an Editor can republish the page, so answers count only against the
    # workbook's own items.
    import json

    import pytest

    l7, rp = load("l7_draw_gold"), load("l7_rater_page")
    items = pd.DataFrame({"item": [1, 2], "unit_text": ["Novartis", "Zürich"]})
    path = tmp_path / "rater_B.xlsx"
    l7.write_sheet(path, items, l7.codebook_table(), "B")
    doc = rp.read_items(path, "B")
    store = tmp_path / "rater_B.json"
    store.write_text(json.dumps({**doc, "at": "served"}))
    rp.check_store(store, doc)
    changed = {**doc, "items": [{"item": 1, "text": "Novartis"}, {"item": 2, "text": "Basel"}]}
    store.write_text(json.dumps(changed))
    with pytest.raises(SystemExit):
        rp.check_store(store, doc)


def test_rater_agreement_pairs_by_unit_not_item_number():
    # The two raters saw the units in different orders: item 1 is a different unit for each.
    ag = load("l7_rater_agreement")
    keys = pd.DataFrame(
        {
            "rater": ["A", "A", "A", "B", "B", "B"],
            "item": [1, 2, 3, 1, 2, 3],
            "unit_id": ["u1", "u2", "u3", "u3", "u1", "u2"],
        }
    )
    a = pd.DataFrame(
        {"item": ["1", "2", "3"], "code": ["V04", "V06", "V23"], "unresolved": ["", "yes", ""]}
    )
    # B labels u3, u1, u2 the same way A did, and has not reached its item 3 (u2) yet.
    b = pd.DataFrame({"item": [1, 2, 3], "code": ["V23", "V04", ""], "unresolved": ["", "", ""]})
    pairs = ag.pair_labels(a, b, keys)
    assert sorted(pairs["unit_id"]) == ["u1", "u3"]
    s = ag.summarize(pairs, n_units=3, b_coded=2)
    assert (s["both_coded"], s["agree"], s["agreement"], s["kappa"]) == (2, 2, 1.0, 1.0)
    assert "kappa_bootstrap_ci95" not in s  # too few pairs for an interval


def test_rater_agreement_counts_disagreements_and_flags():
    ag = load("l7_rater_agreement")
    pairs = pd.DataFrame(
        {
            "unit_id": [f"u{i}" for i in range(10)],
            "code_a": ["V04"] * 5 + ["V06"] * 5,
            "code_b": ["V04"] * 4 + ["V06"] * 6,
            "unresolved_a": ["yes"] + [""] * 9,
            "unresolved_b": [""] * 4 + ["yes"] + [""] * 5,
        }
    )
    s = ag.summarize(pairs, n_units=254, b_coded=10)
    assert (s["agree"], s["both_coded"]) == (9, 10)
    assert s["kappa"] == 0.8  # po 0.9, pe 0.5
    assert s["flagged_unresolved_by_either"] == 2
    assert (s["neither_flagged"], s["neither_flagged_agree"]) == (8, 8)
    assert len(s["kappa_bootstrap_ci95"]) == 2
    assert not any(k.startswith("code") for k in s)  # counts only, nothing by code


def test_rater_agreement_stops_if_rater_a_changed_after_the_freeze(tmp_path):
    import hashlib
    import json

    import pytest

    ag = load("l7_rater_agreement")
    csv = tmp_path / "rater_A_page.csv"
    csv.write_text("item,code,unresolved,note,at\n1,V04,,,t\n")
    record = tmp_path / "rater_A_import.json"
    record.write_text(json.dumps({"csv_sha256": hashlib.sha256(csv.read_bytes()).hexdigest()}))
    assert ag.frozen_labels(csv, record)["code"].tolist() == ["V04"]
    csv.write_text("item,code,unresolved,note,at\n1,V06,,,t\n")
    with pytest.raises(SystemExit):
        ag.frozen_labels(csv, record)


def test_rater_page_import_record_hashes_the_csv(tmp_path):
    import hashlib

    rp = load("l7_rater_page")
    answers = pd.DataFrame(
        {
            "item": [1, 2],
            "code": ["V04", ""],
            "unresolved": ["yes", ""],
            "note": ["", ""],
            "at": ["2026-11-26T01:00:00Z", ""],
        }
    )
    csv = tmp_path / "rater_X_page.csv"
    answers.to_csv(csv, index=False)
    rec = rp.import_record(answers, {"rater": "X", "n": 2, "items_sha256": "h"}, csv)
    assert (rec["coded"], rec["unresolved"], rec["with_note"]) == (1, 1, 0)
    assert rec["last_save"] == "2026-11-26T01:00:00Z"
    assert rec["csv_sha256"] == hashlib.sha256(csv.read_bytes()).hexdigest()


def _history_pairs():
    # Rater B's items 1-4 were coded at the snapshot (last save "t2"); 5-6 came after it.
    return pd.DataFrame(
        {
            "unit_id": [f"u{i}" for i in range(1, 7)],
            "item_b": [1, 2, 3, 4, 5, 6],
            "code_a": ["V04", "V06", "V08", "V23", "V04", "V18"],
            "code_b": ["V04", "V06", "V08", "V23", "V04", "V20"],
            "unresolved_a": [""] * 6,
            "unresolved_b": [""] * 6,
            # items 3 and 4 were saved again after the snapshot; 1 and 2 were not
            "at_b": ["t1", "t2", "t3", "t4", "t5", "t6"],
        }
    )


def test_history_split_separates_revised_and_unchanged_items():
    # The fault: rater B revised some early items after the raters talked, so agreement on
    # items 1-117 now is not the agreement before the talk; the snapshot holds that figure.
    ag = load("l7_rater_agreement")
    interim = {
        "both_coded": 4,
        "agree": 2,  # before the talk only items 1 and 2 agreed
        "agreement": 0.5,
        "agreement_ci95": [0.15, 0.85],
        "kappa": 0.33,
        "b_last_save": "t2",
    }
    h = ag.history_split(_history_pairs(), 4, interim)
    first = h["b_items_1_to_split"]
    assert first["before_talk"]["agree"] == 2
    assert (first["now"]["n"], first["now"]["agree"]) == (4, 4)
    assert first["resaved_after_snapshot"] == 2
    assert (first["resaved_agree_before_talk"], first["resaved_agree_now"]) == (0, 2)
    assert (first["unchanged_since_snapshot"]["n"], first["unchanged_since_snapshot"]["agree"]) == (
        2,
        2,
    )
    assert first["resaved_earliest_last_save"] == "t3"
    assert (h["b_items_after_split"]["n"], h["b_items_after_split"]["agree"]) == (2, 1)


def test_history_split_refuses_a_snapshot_of_other_items():
    import pytest

    ag = load("l7_rater_agreement")
    interim = {
        "both_coded": 5,
        "agree": 2,
        "agreement": 0.4,
        "agreement_ci95": [0, 1],
        "kappa": 0.2,
        "b_last_save": "t2",
    }
    with pytest.raises(SystemExit):
        ag.history_split(_history_pairs(), 4, interim)


def test_agreement_by_code_counts_each_raters_use():
    ag = load("l7_rater_agreement")
    t = ag.by_code(_history_pairs(), ["V04", "V18", "V20", "V01"]).set_index("code")
    assert (t.loc["V04", "n_a"], t.loc["V04", "n_b"], t.loc["V04", "both"]) == (2, 2, 2)
    assert t.loc["V04", "specific_agreement"] == 1.0
    assert (t.loc["V18", "both"], t.loc["V18", "specific_agreement"]) == (0, 0.0)
    assert t.loc["V01", "specific_agreement"] is None or pd.isna(t.loc["V01", "specific_agreement"])


def test_history_split_refuses_inconsistent_snapshots():
    # Review faults: the snapshot's documents must be B's items 1..split, no later item may be
    # older than the snapshot, and the snapshot's count must fit the unchanged items.
    import pytest

    ag = load("l7_rater_agreement")
    interim = {
        "both_coded": 4,
        "agree": 2,
        "agreement": 0.5,
        "agreement_ci95": [0.15, 0.85],
        "kappa": 0.33,
        "b_last_save": "t2",
    }
    pairs = _history_pairs()
    assert ag.history_split(pairs, 4, interim, ["B-001", "B-002", "B-003", "B-004"])
    with pytest.raises(SystemExit):  # B skipped item 4 and coded item 5 before the snapshot
        ag.history_split(pairs, 4, interim, ["B-001", "B-002", "B-003", "B-005"])
    older = pairs.assign(at_b=["t1", "t2", "t3", "t4", "t0", "t6"])
    with pytest.raises(SystemExit):  # item 5 last saved before the snapshot
        ag.history_split(older, 4, interim)
    with pytest.raises(SystemExit):  # A changed: 3 agreed then, but the 2 unchanged agree now
        ag.history_split(pairs, 4, {**interim, "agree": 5})


def _settle_pairs():
    # u1 disagree; u2 agree, A flagged unresolved; u3 agree after B re-saved (item 2 <= split,
    # saved after the snapshot "t5"); u4 disagree and re-saved; u5 plain agreement; u6 agree,
    # B's item 9 after the split (saved late, but never had a pre-talk label).
    return pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3", "u4", "u5", "u6"],
            "item_b": [1, 3, 2, 4, 5, 9],
            "code_a": ["V04", "V23", "V08", "V06", "V18", "V20"],
            "code_b": ["V08", "V23", "V08", "V04", "V18", "V20"],
            "unresolved_a": ["", "yes", "", "", "", ""],
            "unresolved_b": [""] * 6,
            "note_a": [""] * 6,
            "note_b": ["", "", "", "a note", "", ""],
            "at_b": ["t1", "t2", "t6", "t7", "t3", "t9"],
        }
    )


def test_settlement_takes_disagreements_flags_and_post_talk_agreements():
    st = load("l7_settlement")
    chosen = st.select_units(_settle_pairs(), split_b_item=5, b_last_save="t5")
    got = dict(zip(chosen["unit_id"], chosen["section"], strict=True))
    assert got == {"u1": "disagree", "u2": "flagged", "u3": "resaved", "u4": "disagree"}
    tags = dict(zip(chosen["unit_id"], chosen["tags"], strict=True))
    assert tags["u4"] == ["resaved"] and tags["u1"] == [] and tags["u3"] == []


def test_settlement_document_is_deterministic_and_hides_unit_ids():
    st = load("l7_settlement")
    chosen = st.select_units(_settle_pairs(), split_b_item=5, b_last_save="t5")
    text = {u: f"Department {i}" for i, u in enumerate(["u1", "u2", "u3", "u4"])}
    doc, key = st.build_doc(chosen, text, {"a_csv_sha256": "a", "b_csv_sha256": "b"})
    doc2, key2 = st.build_doc(chosen, text, {"a_csv_sha256": "a", "b_csv_sha256": "b"})
    assert doc == doc2 and key.equals(key2)
    assert [it["section"] for it in doc["items"]] == ["disagree", "disagree", "flagged", "resaved"]
    assert doc["counts"] == {"disagree": 2, "flagged": 1, "resaved": 1}
    assert doc["items_sha256"] == st.canonical_sha(doc["items"])
    assert "unit_id" not in json.dumps(doc["items"]) and "u1" not in json.dumps(doc["items"])
    assert {it["reviewer_order"] for it in doc["items"]} <= {"ab", "ba"}
    by_item = dict(zip(key["item"], key["unit_id"], strict=True))
    for it in doc["items"]:
        assert it["text"] == text[by_item[it["item"]]]


def test_settlement_import_marks_reviews_of_an_older_decision_stale():
    import pytest

    st = load("l7_settlement")
    chosen = st.select_units(_settle_pairs(), split_b_item=5, b_last_save="t5")
    text = {u: u for u in ["u1", "u2", "u3", "u4"]}
    doc, key = st.build_doc(chosen, text, {})
    settled = {
        1: {"item": 1, "code": "V04", "unresolved": False, "rule": "R3", "at": "s1", "history": []},
        2: {
            "item": 2,
            "code": "V06",
            "unresolved": True,
            "rule": "GAP",
            "at": "s2b",
            "history": [{"code": "V04"}],
        },
    }
    reviewed = {
        1: {"item": 1, "verdict": "agree", "settlement_at": "s1", "at": "r1"},
        2: {"item": 2, "verdict": "disagree", "code": "V04", "settlement_at": "s2a", "at": "r2"},
    }
    rows = st.import_rows(doc, key, settled, reviewed)
    c = st.import_counts(rows)
    assert (c["settled"], c["settled_unresolved"], c["reviewed_current"]) == (2, 1, 1)
    assert (c["review_agree"], c["review_disagree"], c["review_stale"]) == (1, 0, 1)
    assert rows.loc[rows["item"] == 2, "revisions"].item() == 1
    with pytest.raises(SystemExit):
        st.check_settlement({"item": 3, "code": "V04", "unresolved": False, "rule": "R9"}, {"V04"})
    with pytest.raises(SystemExit):
        st.check_review({"item": 3, "verdict": "disagree", "code": ""}, {"V04"})


def test_settlement_hash_ignores_key_order():
    # The fault: the store returned the document's keys in another order, so a hash of the
    # JSON as written did not match the copy read back.
    st = load("l7_settlement")
    a = [{"item": 1, "section": "disagree", "a": {"code": "V04", "note": ""}}]
    b = [{"a": {"note": "", "code": "V04"}, "item": 1, "section": "disagree"}]
    assert st.canonical_sha(a) == st.canonical_sha(b)


def test_settlement_import_guards(tmp_path):
    # Review faults: a rule list other than the one shown, a review by the recording account,
    # and a wrong --docs folder that would pass as "nothing settled".
    import pytest

    st = load("l7_settlement")
    chosen = st.select_units(_settle_pairs(), split_b_item=5, b_last_save="t5")
    doc, _ = st.build_doc(chosen, {u: u for u in ["u1", "u2", "u3", "u4"]}, {})
    st.check_stored(json.loads(json.dumps(doc)), doc)
    with pytest.raises(SystemExit):
        st.check_stored({**doc, "rule_choices": doc["rule_choices"][:-1]}, doc)
    settled = {1: {"item": 1, "by": "owner"}}
    st.check_reviewers(settled, {1: {"item": 1, "by": "jiang"}, 2: {"item": 2, "by": None}})
    with pytest.raises(SystemExit):
        st.check_reviewers(settled, {1: {"item": 1, "by": "owner"}})
    assert st.read_docs(tmp_path, "review", 4) == {}
    with pytest.raises(SystemExit):
        st.read_docs(tmp_path, "settlement", 4, required=True)


def test_settlement_rule_is_optional():
    # The first author's request: recording a decision must not require choosing a rule.
    import pytest

    st = load("l7_settlement")
    st.check_settlement({"item": 1, "code": "V04", "unresolved": False, "rule": ""}, {"V04"})
    with pytest.raises(SystemExit):
        st.check_settlement({"item": 1, "code": "V04", "unresolved": False, "rule": "R9"}, {"V04"})


def _record_inputs():
    pairs = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3", "u4"],
            "item_a": [1, 2, 3, 4],
            "item_b": [4, 3, 2, 1],
            "code_a": ["V04", "V06", "V08", "V23"],
            "code_b": ["V08", "V06", "V08", "V23"],
            "unresolved_a": ["", "yes", "", ""],
            "unresolved_b": [""] * 4,
            "note_a": [""] * 4,
            "note_b": [""] * 4,
            "at_b": ["t"] * 4,
        }
    )
    settled = pd.DataFrame(
        {
            "item": ["1", "2", "3"],
            "unit_id": ["u1", "u2", "u3"],
            "section": ["disagree", "flagged", "resaved"],
            "settled_code": ["V04", "V06", "V18"],
            "settled_unresolved": ["", "", ""],
            "rule": ["", "", ""],
            "reason": ["", "", ""],
            "revisions": ["0", "1", "0"],
        }
    )
    draw = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3", "u4"],
            "draw": ["random", "enriched", "random", "random"],
            "pi_total": [0.1, 0.5, 0.1, 0.1],
        }
    )
    text = {u: f"<b>{u}</b>" for u in ["u1", "u2", "u3", "u4"]}
    return pairs, settled, draw, text


def test_gold_record_takes_settled_codes_and_agreed_codes():
    rec = load("l7_gold_record")
    pairs, settled, draw, text = _record_inputs()
    g = rec.gold_table(pairs, settled, draw, text, resaved_units={"u3"})
    gold = dict(zip(g["unit_id"], g["gold_code"], strict=True))
    assert gold == {"u1": "V04", "u2": "V06", "u3": "V18", "u4": "V23"}
    assert dict(zip(g["unit_id"], g["decided"], strict=True))["u4"] == "agreed"
    o = rec.settlement_outcomes(g)
    assert (
        o["disagreements"],
        o["to_rater_a_code"],
        o["to_rater_b_code"],
        o["to_another_code"],
    ) == (1, 1, 0, 0)
    assert (o["confirmations"], o["confirmed_as_agreed"], o["changed_from_agreed"]) == (2, 1, 1)
    assert o["decisions_changed_after_first_record"] == 1


def test_gold_record_refuses_an_unsettled_disagreement():
    import pytest

    rec = load("l7_gold_record")
    pairs, settled, draw, text = _record_inputs()
    with pytest.raises(SystemExit):  # u1 disagrees but has no decision
        rec.gold_table(pairs, settled.iloc[1:], draw, text, resaved_units=set())
    with pytest.raises(SystemExit):  # u4 was re-saved after the talk but not settled
        rec.gold_table(pairs, settled, draw, text, resaved_units={"u4"})


def test_gold_record_compares_raters_with_gold_and_escapes_text():
    rec, ag = load("l7_gold_record"), load("l7_rater_agreement")
    pairs, settled, draw, text = _record_inputs()
    g = rec.gold_table(pairs, settled, draw, text, resaved_units={"u3"})
    a = rec.compare(ag, g, "a", "gold")
    b = rec.compare(ag, g, "b", "gold")
    assert (a["n"], a["agree"]) == (4, 3)  # u3: V08 vs V18
    assert (b["n"], b["agree"]) == (4, 2)  # u1 and u3 differ
    html = rec.table("t", ["Affiliation"], [[rec.txt(text["u1"])]])
    assert "<b>u1</b>" not in html and "&lt;b&gt;u1&lt;/b&gt;" in html


def test_gold_record_masks_e_mail_and_refuses_names(tmp_path, invented_names):
    # Audit faults: 191 author e-mail addresses in raw strings, and a rater's name in JSON keys.
    import pytest

    rec = load("l7_gold_record")
    s = "Dept of Medicine, Utah. Electronic address: o'brien.j-k@med.example.org."
    assert rec.mask(s) == "Dept of Medicine, Utah. Electronic address: [e-mail address]."
    (tmp_path / "a.csv").write_text("x\nclean text\n")
    rec.check_outputs(tmp_path)
    (tmp_path / "b.json").write_text('{"only_zorbin_no": 1}')  # an invented rater name
    with pytest.raises(SystemExit):
        rec.check_outputs(tmp_path)
    (tmp_path / "b.json").write_text('{"x": "write to a.b@example.org"}')
    with pytest.raises(SystemExit):
        rec.check_outputs(tmp_path)


def test_gold_record_formats_once_from_unrounded_values():
    # Audit fault: values rounded to 4 decimals and then again for display were off by one in
    # the last digit (V01 one-vs-rest kappa 0.904976 shown as 0.91).
    import pytest

    rec = load("l7_gold_record")
    assert rec.k2(rec.one_vs_rest(254, 11, 11, 10)) == "0.90"
    assert rec.pct(230, 254) == "90.6%"
    assert rec.k2(0.5875, logged=True) == "0.59"
    with pytest.raises(SystemExit):  # 0.8250 could be 0.82 or 0.83 before rounding
        rec.k2(0.825, logged=True)


def _gold_rows():
    draw = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3"],
            "draw": ["random", "random", "enriched"],
            "stratum": ["V01", "V04", "V19"],
        }
    )
    g = pd.DataFrame(
        {
            "unit_id": ["u3", "u1", "u2"],
            "sample": ["enriched", "random", "random"],
            "pi_total": ["0.0048", "0.0016", "0.0016"],
            "item_a": ["3", "1", "2"],
            "code_a": ["V19", "V01", "V04"],
            "unresolved_a": ["", "", "yes"],
            "item_b": ["1", "3", "2"],
            "code_b": ["V20", "V01", "V04"],
            "unresolved_b": ["", "", ""],
            "b_resaved_after_talk": ["yes", "", ""],
            "gold_code": ["V20", "V01", "V04"],
            "gold_unresolved": ["", "", ""],
            "decided": ["settled", "agreed", "settled"],
            "settlement_group": ["disagree", "", "flagged"],
            "settlement_item": ["1", "", "2"],
        }
    )
    return g, draw, [f"V{i:02d}" for i in range(1, 24)]


def test_gold_lock_keeps_both_raters_and_types_the_flags():
    lk = load("l7_lock_gold")
    g, draw, codes = _gold_rows()
    t = lk.lock_table(g, draw, codes)
    assert t["unit_id"].tolist() == ["u1", "u2", "u3"]
    assert t.loc[2, ["code_a", "code_b", "gold_code", "stratum"]].tolist() == [
        "V19",
        "V20",
        "V20",
        "V19",
    ]
    assert t["unresolved_a"].tolist() == [False, True, False]
    assert t["b_resaved_after_talk"].tolist() == [False, False, True]
    assert t["settlement_item"].isna().tolist() == [True, False, False]
    assert "affiliation" not in t and "note_a" not in t


def test_gold_lock_refuses_a_code_outside_the_codebook_or_a_sample_mismatch():
    import pytest

    lk = load("l7_lock_gold")
    g, draw, codes = _gold_rows()
    with pytest.raises(SystemExit):
        lk.lock_table(g.assign(gold_code=["UNRESOLVED", "V01", "V04"]), draw, codes)
    with pytest.raises(SystemExit):
        lk.lock_table(g.assign(sample=["random", "random", "random"]), draw, codes)


def test_locked_gold_stops_if_the_lock_changed(tmp_path, monkeypatch):
    import pytest

    lk = load("l7_lock_gold")
    g, draw, codes = _gold_rows()
    t = lk.lock_table(g, draw, codes)
    lock, rec = tmp_path / "gold_locked.parquet", tmp_path / "gold_lock.json"
    t.to_parquet(lock, index=False)
    rec.write_text(
        json.dumps(
            {"lock_sha256": lk.sha(lock), "table_sha256": lk.table_sha(pd.read_parquet(lock))}
        )
    )
    monkeypatch.setattr(lk, "LOCK", lock)
    monkeypatch.setattr(lk, "LOCK_RECORD", rec)
    assert lk.locked_gold()["gold_code"].tolist() == ["V01", "V04", "V20"]
    t.assign(gold_code=["V01", "V04", "V19"]).to_parquet(lock, index=False)
    with pytest.raises(SystemExit):
        lk.locked_gold()


def test_gold_lock_refuses_once_scoring_has_started(tmp_path, monkeypatch):
    # The gold set is locked before any model label is compared with it (Uday, 25 Nov 2026).
    import pytest

    lk = load("l7_lock_gold")
    monkeypatch.setattr(lk, "LOCK", tmp_path / "gold_locked.parquet")
    monkeypatch.setattr(lk, "LOCK_RECORD", tmp_path / "gold_lock.json")
    monkeypatch.setattr(lk, "VALIDATION", tmp_path / "l7_validation")
    (tmp_path / "l7_validation").mkdir()
    with pytest.raises(SystemExit, match="precede"):
        lk.lock_main()


def _scoring_inputs():
    gold = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3"],
            "item_a": [3, 1, 2],
            "sample": ["random", "random", "enriched"],
            "stratum": ["V01", "V22", "V19"],
            "pi_total": [0.5, 0.5, 0.25],
            "code_a": ["V01", "V22", "V19"],
            "code_b": ["V01", "V22", "V20"],
            "gold_code": ["V01", "V22", "V20"],
            "gold_unresolved": [False, False, False],
        }
    )
    final = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3", "u9"],
            "unit_text": ["a", "b", "c", "d"],
            "code_1": ["V01", "", "V20", "V01"],
            "code_2": ["V01", None, "V20", "V01"],
            "confidence_1": [0.95, 0.5, 0.9, 0.9],
            "confidence_2": [0.9, 0.5, 0.95, 0.9],
            "code_adj": [None, None, None, None],
            "confidence_adj": [float("nan"), 0.4, float("nan"), float("nan")],
            "status": ["agreed", "unresolved", "agreed", "agreed"],
            "final_code": ["V01", "", "V20", "V01"],
        }
    )
    return gold, final


def test_validation_never_counts_a_blank_model_label_as_a_match():
    # Fault in the submitted validation: 27 blank labels were scored as "Other", so 19 failed
    # requests counted as agreement. A blank is UNRESOLVED and never matches, even "Other Fields".
    v = load("l7_validate")
    gold, final = _scoring_inputs()
    s = v.scored(gold, final)
    assert s["unit_id"].tolist() == ["u2", "u3", "u1"]  # rater A's item order
    assert s.set_index("unit_id").loc["u2", ["model_code", "match"]].tolist() == [
        "UNRESOLVED",
        False,
    ]
    assert s["match"].sum() == 2
    assert s.set_index("unit_id").loc["u1", "confidence"] == 0.9


def test_validation_stops_if_a_gold_unit_has_no_model_label():
    import pytest

    v = load("l7_validate")
    gold, final = _scoring_inputs()
    with pytest.raises(SystemExit):
        v.scored(gold, final.loc[final["unit_id"] != "u3"])
    with pytest.raises(SystemExit):
        v.scored(gold.assign(gold_unresolved=[False, True, False]), final)


def test_validation_gate_needs_both_thresholds_on_the_point_estimates():
    v = load("l7_validate")
    gate = {"min_agreement": 0.90, "min_kappa": 0.85}
    assert v.gate_result({"n": 100, "agree": 90, "kappa": 0.85}, gate)["passed"]
    miss_agree = v.gate_result({"n": 100, "agree": 89, "kappa": 0.95}, gate)
    assert not miss_agree["agreement_met"] and miss_agree["kappa_met"]
    assert not miss_agree["passed"]
    miss_kappa = v.gate_result({"n": 100, "agree": 95, "kappa": 0.8499}, gate)
    assert miss_kappa["agreement_met"] and not miss_kappa["passed"]


def test_validation_by_code_weights_by_inverse_inclusion_probability():
    v = load("l7_validate")
    ag = load("l7_rater_agreement")
    gold, final = _scoring_inputs()
    s = v.scored(gold, final).assign(model_code=["V22", "V01", "V01"])
    codes = pd.DataFrame({"code": ["V01", "V22"], "domain": ["d1", "d22"]})
    bc = v.by_code(ag, s, codes, 0.70).set_index("code")
    # V01: gold u1 only (hit); model says V01 for u3 (wrong, weight 4) and u1 (right, weight 2).
    assert bc.loc["V01", ["gold_all", "model_all", "correct"]].tolist() == [1, 2, 1]
    assert abs(bc.loc["V01", "precision_weighted"] - 2 / 6) < 1e-12
    assert bc.loc["V22", "recall_below_floor"] == False  # noqa: E712


def test_fresh_draw_excludes_refinement_pilot_and_smoke_units_and_never_repeats():
    import pytest

    fr = load("l7_draw_fresh")
    units = [f"u{i:04d}" for i in range(3000)]
    excluded = {f"u{i:04d}" for i in range(0, 3000, 3)}
    big, sub = fr.draw(units, excluded, 1000, 100, 20261130, 20261201)
    assert len(big) == len(set(big)) == 1000 and not set(big) & excluded
    assert len(sub) == len(set(sub)) == 100 and set(sub) <= set(big)
    assert (big, sub) == fr.draw(units, excluded, 1000, 100, 20261130, 20261201)
    with pytest.raises(SystemExit):
        fr.draw(units[:1200], excluded, 1000, 100, 1, 2)


def test_fresh_sample_settings_are_decided_and_distinct_from_the_gold_seed():
    import yaml

    ev = yaml.safe_load((ROOT / "config/evaluation_v2.yaml").read_text())["validation_gate"]
    fs = ev["fresh_sample"]
    assert fs["status"] == "decided" and (fs["n_ai"], fs["n_gold"]) == (1000, 100)
    assert len({fs["seed_ai"], fs["seed_gold"], 20261126, 20261127}) == 4
    assert ev["final_gate"]["min_exact"] == 90


def test_fresh_raters_get_their_own_orders_of_the_same_units():
    fr = load("l7_fresh_rater")
    ids = [f"u{i:03d}" for i in range(100)]
    k = fr.rater_orders(ids, ["A", "B"])
    a, b = k[k.rater == "A"], k[k.rater == "B"]
    assert sorted(a.unit_id) == sorted(b.unit_id) == sorted(ids)
    assert a.item.tolist() == b.item.tolist() == list(range(1, 101))
    assert a.unit_id.tolist() != b.unit_id.tolist() != ids


def test_fresh_workbooks_refuse_a_protocol_that_is_not_frozen(tmp_path, monkeypatch):
    import pytest

    fr = load("l7_fresh_rater")
    draft = tmp_path / "protocol_v2_1.yaml"
    text = (ROOT / "config/protocol_v2_1.yaml").read_text()
    assert text.count("status: frozen") == 1  # v2.1 was frozen on 26 Nov; test a draft copy
    draft.write_text(text.replace("status: frozen", "status: draft"))
    monkeypatch.setattr(fr, "PROTOCOL", draft)
    with pytest.raises(SystemExit, match="not frozen"):
        fr.frozen_codebook()


def test_rater_workbook_carries_the_version_and_rules_given(tmp_path):
    dg = load("l7_draw_gold")
    rp = load("l7_rater_page")
    codes = dg.codebook_table()
    items = pd.DataFrame({"item": [1, 2], "unit_text": ["Dept of X", "Dept of Y"]})
    path = tmp_path / "rater_A.xlsx"
    dg.write_sheet(path, items, codes, "A", rules=["RULE ONE"], version="2.1", purpose="Fresh")
    wb = load_workbook(path, read_only=True)
    assert next(wb["Instructions"].iter_rows(values_only=True))[0] == (
        "Fresh, codebook version 2.1: rater A"
    )
    assert [r[0] for r in wb["Rules"].iter_rows(values_only=True)] == ["RULE ONE"]
    assert rp.read_items(path, "A")["n"] == 2


def _page(items, codes, unresolved=None):
    unresolved = unresolved or [""] * len(items)
    return pd.DataFrame({"item": items, "code": codes, "unresolved": unresolved})


def test_fresh_score_stops_on_an_unfinished_rating():
    fs = load("l7_fresh_score")
    keys = pd.DataFrame({"item": [1, 2], "unit_id": ["u1", "u2"], "rater": ["A", "A"]})
    try:
        fs.rater_labels(keys, _page([1, 2], ["V08", ""]), "A")
    except SystemExit as e:
        assert "not finished" in str(e)
    else:
        raise AssertionError("an item with neither a code nor the unresolved mark was scored")


def test_fresh_score_counts_a_unit_without_a_human_label_as_a_miss():
    # The gate counts matches among the 100 drawn units: a unit the rater could not settle
    # cannot be dropped to raise the rate.
    fs = load("l7_fresh_score")
    keys = pd.DataFrame({"item": [1, 2], "unit_id": ["u1", "u2"], "rater": ["A", "A"]})
    a = fs.rater_labels(keys, _page([1, 2], ["V08", ""], ["", "yes"]), "A")
    g = fs.human_gold(a)
    assert g.set_index("unit_id")["gold_code"].to_dict() == {"u1": "V08", "u2": fs.NO_HUMAN}
    assert fs.NO_HUMAN != load("l7_validate").NO_CODE  # never equal to a model's UNRESOLVED
    assert fs.final_gate(agree=89, n=100, min_exact=90)["passed"] is False
    assert fs.final_gate(agree=90, n=100, min_exact=90)["passed"] is True
    assert fs.final_gate(agree=90, n=99, min_exact=90)["passed"] is False


def test_fresh_score_needs_an_adjudicated_code_where_two_raters_differ():
    fs = load("l7_fresh_score")
    keys = pd.DataFrame(
        {"item": [1, 2, 2, 1], "unit_id": ["u1", "u2", "u1", "u2"], "rater": list("AABB")}
    )
    a = fs.rater_labels(keys, _page([1, 2], ["V08", "V23"]), "A")
    b = fs.rater_labels(keys, _page([1, 2], ["V08", "V08"]), "B")  # B: u2 V08, u1 V08
    try:
        fs.human_gold(a, b)
    except SystemExit as e:
        assert "no adjudicated code" in str(e)
    else:
        raise AssertionError("a disagreement was scored without an adjudicated code")
    adj = pd.DataFrame({"unit_id": ["u2"], "gold_code": ["V23"]})
    g = fs.human_gold(a, b, adj).set_index("unit_id")
    assert g.loc["u1", "decided"] == "A and B agreed" and g.loc["u1", "gold_code"] == "V08"
    assert g.loc["u2", "decided"] == "adjudicated" and g.loc["u2", "gold_code"] == "V23"


def test_freeze_refuses_a_test_run_made_with_an_earlier_codebook(tmp_path, monkeypatch):
    # 26 Nov 2026: the refinement run that tests the command must have used the exact prompts
    # being frozen; a run made before a later codebook edit does not count.
    l5 = load("l5_label")
    run = tmp_path / "gold"
    run.mkdir()
    used = {
        "protocol_v2_1.yaml": "p",
        "labeler_system_prompt": "a",
        "adjudicator_system_prompt": "b",
    }
    (run / "manifest.json").write_text(json.dumps({"hashes": used}))
    monkeypatch.setattr(l5, "protocol_hashes", lambda protocol: dict(used))
    assert l5.smoke_problems(run, {}) == []
    monkeypatch.setattr(
        l5, "protocol_hashes", lambda protocol: {**used, "labeler_system_prompt": "a2"}
    )
    assert l5.smoke_problems(run, {}) == ["labeler_system_prompt"]
    assert l5.smoke_problems(tmp_path / "none", {}) == ["the test run has no manifest"]


def test_retest_draws_only_fresh_units_outside_the_fresh_100_and_never_repeats():
    # The re-test (26 Nov 2026) must not reuse a unit of the final test, whose model codes the
    # rater has since seen, and must come from the 1,000 that frozen v2.1 labeled.
    import pytest

    dr = load("l7_draw_retest")
    ids_1000 = [f"u{i:04d}" for i in range(1000)]
    ids_100 = ids_1000[::10]
    pool = dr.retest_pool(list(reversed(ids_1000)), ids_100)
    assert pool == sorted(set(ids_1000) - set(ids_100)) and len(pool) == 900
    picked = dr.draw(pool, 100, 20261203)
    assert len(picked) == len(set(picked)) == 100 and set(picked) <= set(pool)
    assert not set(picked) & set(ids_100)
    assert picked == dr.draw(pool, 100, 20261203)
    with pytest.raises(SystemExit):
        dr.retest_pool(ids_1000[:50], ids_100)  # the 100 are not inside the 1,000
    with pytest.raises(SystemExit):
        dr.draw(pool[:99], 100, 1)


def test_retest_settings_are_decided_with_their_own_seeds_and_the_same_gate():
    import yaml

    ev = yaml.safe_load((ROOT / "config/evaluation_v2.yaml").read_text())["validation_gate"]
    rt, fg = ev["retest"], ev["final_gate"]
    assert rt["status"] == "decided" and rt["sample"] == "fresh2_100" and rt["n_gold"] == 100
    earlier = {20261126, 20261127, 20261128, 20261130, 20261201, 20261202}
    assert len({rt["seed_gold"], rt["seed_order"]} | earlier) == len(earlier) + 2
    assert (rt["min_exact"], rt["report_kappa_against"]) == (
        fg["min_exact"],
        fg["report_kappa_against"],
    )
    assert load("l7_fresh_rater").set_seed("fresh2") == rt["seed_order"]


def test_fresh_score_refuses_a_retest_sample_that_reuses_the_fresh_100():
    import pytest

    fs = load("l7_fresh_score")
    big = [f"u{i}" for i in range(20)]
    fs.sample_ids(big, big[10:], big[:10])  # disjoint and inside: accepted
    with pytest.raises(SystemExit, match="shares units"):
        fs.sample_ids(big, big[5:15], big[:10])
    with pytest.raises(SystemExit, match="inside the fresh"):
        fs.sample_ids(big[:10], ["u0", "x9"])


def test_fresh_score_gate_of_each_set_must_be_decided():
    import pytest

    fs = load("l7_fresh_score")
    decided = {"status": "decided"}
    cfg = {"fresh_sample": decided, "final_gate": {"sample": "fresh_100", "min_exact": 90}}
    assert fs.gate_settings(cfg, "fresh")["min_exact"] == 90
    with pytest.raises(SystemExit, match="not decided"):
        fs.gate_settings(cfg, "fresh2")
    cfg["retest"] = {"status": "proposed", "sample": "fresh2_100", "min_exact": 90}
    with pytest.raises(SystemExit, match="not decided"):
        fs.gate_settings(cfg, "fresh2")
    cfg["retest"]["status"] = "decided"
    assert fs.gate_settings(cfg, "fresh2")["sample"] == "fresh2_100"


def test_import_refuses_answers_saved_before_the_sets_workbooks(tmp_path):
    # Review before the re-test's draw (26 Nov 2026): a page store reused for the second fresh
    # sample would still hold the final test's answers A-001..A-100, valid in shape, for other
    # units. They were all saved before the re-test's workbooks were written.
    import pytest

    rp = load("l7_rater_page")
    written = "2026-11-27T06:00:00+00:00"

    def answer(item, at):
        d = {"rater": "A", "item": item, "code": "V08", "unresolved": False, "note": "", "at": at}
        (tmp_path / f"A-{item:03d}.json").write_text(json.dumps(d))

    answer(1, "2026-11-27T06:10:00.000Z")
    assert rp.read_answers(tmp_path, "A", 1, written)["code"].tolist() == ["V08"]
    answer(1, "2026-11-27T05:30:19.688Z")  # the final test's last save
    with pytest.raises(SystemExit, match="before this set's workbooks"):
        rp.read_answers(tmp_path, "A", 1, written)
    answer(1, "")
    with pytest.raises(SystemExit, match="at no time"):
        rp.read_answers(tmp_path, "A", 1, written)
    assert rp.read_answers(tmp_path, "A", 1)["code"].tolist() == ["V08"]  # gold set: no record


def test_fresh_score_retest_must_be_the_draw_fixed_before_it():
    import pytest

    fs, dr = load("l7_fresh_score"), load("l7_draw_retest")
    ids_1000 = [f"u{i:04d}" for i in range(1000)]
    first = ids_1000[:100]
    cfg = {"n_gold": 100, "seed_gold": 20261203, "min_exact": 90, "report_kappa_against": 0.85}
    fg = {"min_exact": 90, "report_kappa_against": 0.85}
    drawn = {"retest_sha256": dr.block_sha(cfg)}
    ids = dr.draw(dr.retest_pool(ids_1000, first), 100, 20261203)
    fs.check_retest(cfg, fg, drawn, ids_1000, first, ids, dr)
    with pytest.raises(SystemExit, match="changed after its draw"):
        fs.check_retest({**cfg, "min_exact": 80}, fg, drawn, ids_1000, first, ids, dr)
    with pytest.raises(SystemExit, match="not the final test's"):
        changed = {**cfg, "min_exact": 80}
        fs.check_retest(
            changed, fg, {"retest_sha256": dr.block_sha(changed)}, ids_1000, first, ids, dr
        )
    with pytest.raises(SystemExit, match="not the seeded draw"):
        fs.check_retest(cfg, fg, drawn, ids_1000, first, list(reversed(ids)), dr)


def test_fresh_score_joins_answers_to_units_only_through_the_keys_written():
    import pytest

    fs = load("l7_fresh_score")
    books = {"rater_keys_sha256": "k1", "workbooks_sha256": {"A": "w1"}}
    fs.check_mapping(books, "k1", "A", "w1", "i1", {"items_sha256": "i1"})
    with pytest.raises(SystemExit, match="rater_keys"):
        fs.check_mapping(books, "k2", "A", "w1", "i1", {"items_sha256": "i1"})
    with pytest.raises(SystemExit, match="workbook written"):
        fs.check_mapping(books, "k1", "A", "w2", "i1", {"items_sha256": "i1"})
    with pytest.raises(SystemExit, match="page items"):
        fs.check_mapping(books, "k1", "A", "w1", "i1", {"items_sha256": "i2"})


def test_retest_workbooks_are_only_for_the_decided_raters():
    import pytest

    fr = load("l7_fresh_rater")
    assert fr.set_raters("fresh2", None) == ["A"] == fr.set_raters("fresh2", "A")
    with pytest.raises(SystemExit, match="as decided"):
        fr.set_raters("fresh2", "A,B")
    assert fr.set_raters("fresh", None) == ["A", "B"]


def test_final_draw_follows_the_gold_design_and_depends_only_on_the_frame_and_seed():
    import math

    df = load("l7_draw_final")
    sizes = {"V01": 2000, "V03": 40, "V12": 5, "V23": 955}
    ids = [f"u{i:05d}" for i in range(sum(sizes.values()))]
    codes = [c for c, n in sizes.items() for _ in range(n)]
    strata = pd.Series(codes, index=ids)
    draw, summary = df.draw_final(strata, 100, 10, 20261205)
    again, _ = df.draw_final(strata.sample(frac=1, random_state=1), 100, 10, 20261205)
    assert draw.equals(again)  # input order does not matter
    assert draw["unit_id"].is_unique and draw["sample"].eq("random").sum() == 100
    n = len(ids)
    for code, size in sizes.items():
        row = summary.set_index("stratum").loc[code]
        random_in = int(((draw["stratum"] == code) & (draw["sample"] == "random")).sum())
        want = min(max(0, math.ceil(10 - 100 * size / n)), size - random_in)
        assert row["enriched_drawn"] == want
        enr = draw[(draw["stratum"] == code) & (draw["sample"] == "enriched")]
        assert len(enr) == want
    assert summary.set_index("stratum").loc["V01", "enriched_drawn"] == 0  # 200 expected
    assert summary.set_index("stratum").loc["V12", "enriched_drawn"] <= 5  # capped by its size
    pi = draw.iloc[0]
    assert (
        abs(
            pi["pi_total"]
            - (pi["pi_random"] + (1 - pi["pi_random"]) * pi["pi_enriched_given_not_random"])
        )
        < 1e-12
    )


@pytest.mark.skipif(
    not (ROOT / "outputs_v2").is_dir(),
    reason="needs the saved outputs of the revision (git-ignored)",
)
def test_final_validation_excludes_files_that_exist():
    import yaml

    ev = yaml.safe_load((ROOT / "config/evaluation_v2.yaml").read_text())["validation_gate"]
    files = ev["final_validation"]["shown_with_labels_files"]
    assert files and all((ROOT / f).exists() for f in files)


def test_final_validation_settings_are_decided_with_their_own_seeds():
    import yaml

    ev = yaml.safe_load((ROOT / "config/evaluation_v2.yaml").read_text())["validation_gate"]
    fv = ev["final_validation"]
    assert fv["status"] == "decided" and fv["final_test_and_retest"] == "interim"
    assert set(fv["exclude"]) == {"gold", "pilot", "smoke", "fresh_1000", "shown_with_labels"}
    assert (fv["random_n"], fv["enriched_expected_per_domain"]) == (100, 10)
    assert fv["gate"] == {"sample": "random", "min_exact": 90, "report_kappa_against": 0.85}
    earlier = {20261126, 20261127, 20261128, 20261130, 20261201, 20261202, 20261203, 20261204}
    assert len({fv["seed"], fv["seed_order"]} | earlier) == len(earlier) + 2
    assert fv["protocol"] == "config/protocol_v2_1.yaml" and fv["strata"] == "t0_keyword_tally"
    fr = load("l7_fresh_rater")
    assert fr.set_seed("final") == fv["seed_order"] and fr.set_raters("final", None) == ["A"]


def test_final_gate_counts_only_the_random_units_and_needs_all_of_them():
    sc, fs = load("l7_final_score"), load("l7_fresh_score")
    gate = {"min_exact": 90}
    rnd = pd.DataFrame({"sample": "random", "match": [True] * 90 + [False] * 10})
    enr = pd.DataFrame({"sample": "enriched", "match": [False] * 150})
    assert sc.gate_on_random(pd.concat([rnd, enr]), gate, 100, fs)["passed"] is True
    rnd89 = rnd.assign(match=[True] * 89 + [False] * 11)
    enr_all = enr.assign(match=True)
    assert sc.gate_on_random(pd.concat([rnd89, enr_all]), gate, 100, fs)["passed"] is False
    short = sc.gate_on_random(pd.concat([rnd.drop(index=99), enr]), gate, 100, fs)
    assert (short["n"], short["agree"], short["passed"]) == (99, 90, False)  # one random unit lost


def test_final_scoring_refuses_a_draw_that_is_not_the_seeded_one_or_reuses_units():
    # Review before the final draw (27 Nov 2026): the drawn files are gitignored, so scoring
    # re-derives the draw from the frame and the committed seed instead of trusting them.
    import pytest

    df = load("l7_draw_final")
    ids = [f"u{i:04d}" for i in range(2000)]
    strata = pd.Series(["V01"] * 1500 + ["V12"] * 500, index=ids)
    draw, _ = df.draw_final(strata, 100, 10, 7)
    df.check_draw(draw, draw.sample(frac=1, random_state=3), {"gold": {"x1"}})  # order free
    swapped = draw.copy()
    swapped.loc[0, "unit_id"] = next(u for u in ids if u not in set(draw["unit_id"]))
    with pytest.raises(SystemExit, match="not the seeded draw"):
        df.check_draw(swapped, draw, {"gold": set()})
    with pytest.raises(SystemExit, match="already used"):
        df.check_draw(draw, draw, {"gold": {draw.loc[5, "unit_id"]}})


def test_final_scoring_refuses_an_unfinished_ai_run():
    import pytest

    sc = load("l7_final_score")
    ids = ["u1", "u2", "u3"]
    done = pd.DataFrame(
        {
            "unit_id": ids,
            "status": ["agreed", "adjudicated", "unresolved"],
            "final_code": ["V08", "V23", "UNRESOLVED"],
        }
    )
    sc.run_finished(done, ids)  # a model UNRESOLVED is finished (and counts as a miss)
    waiting = done.assign(status=["agreed", "awaiting_adjudication", "unresolved"])
    with pytest.raises(SystemExit, match="not finished"):
        sc.run_finished(waiting, ids)
    with pytest.raises(SystemExit, match="not finished"):
        sc.run_finished(done.assign(final_code=["V08", "UNCLASSIFIED", "UNRESOLVED"]), ids)
    with pytest.raises(SystemExit, match="once each"):
        sc.run_finished(pd.concat([done, done.iloc[:1]]), ids)


def test_units_shown_beside_a_model_label_are_excluded_by_exact_text(tmp_path):
    df = load("l7_draw_final")
    units = pd.DataFrame({"unit_id": ["a", "b", "c"], "unit_text": ["Dept X", "Dept Y", "Dept Z"]})
    f = tmp_path / "shown.csv"
    pd.DataFrame({"unit": ["Dept Y", "dept z", None], "may_labels": ["L1", "L2", "L3"]}).to_csv(
        f, index=False
    )
    assert df.shown_units(units, [f]) == {"b"}


def test_first_test_themes_keep_only_mismatched_units_and_need_all_nine():
    import pytest

    th = load("l7_first_test_themes")
    mism = {"u1": "random", "u2": "enriched"}
    rows = [
        {
            "type": "result",
            "value": {
                "theme": f"T{i}_x",
                "convention": "A. B. C.",
                "fixed": ["u1", "u9"] if i == 1 else [],
                "gold_inconsistent": ["u2"] if i == 2 else [],
            },
        }
        for i in range(1, 10)
    ]
    out = {t["key"]: t for t in th.themes_from_journal(rows, mism)}
    assert out["T1"]["units"] == ["u1"] and (out["T1"]["random"], out["T1"]["enriched"]) == (1, 0)
    assert out["T2"]["units"] == ["u2"] and out["T1"]["convention"] == "A. B."
    with pytest.raises(SystemExit, match="not T1 to T9"):
        th.themes_from_journal(rows[:8], mism)


def test_first_test_themes_read_unit_lists_given_as_objects():
    # The journal lists some patterns' units as {"unit_id": ..., "why": ...} (27 Nov 2026).
    th = load("l7_first_test_themes")
    rows = [
        {
            "type": "result",
            "value": {
                "theme": f"T{i}_x",
                "convention": "A.",
                "left_unfixed": [{"unit_id": "u2", "why": "x"}] if i == 3 else [],
            },
        }
        for i in range(1, 10)
    ]
    out = {t["key"]: t for t in th.themes_from_journal(rows, {"u2": "enriched"})}
    assert out["T3"]["units"] == ["u2"] and out["T3"]["enriched"] == 1
