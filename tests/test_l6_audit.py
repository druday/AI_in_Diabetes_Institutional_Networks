"""Plan step L6: the human audit of adjudicated labels (draw, scoring, overrides, rater sets)."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
# The git-ignored data that the freeze check (l5_label.check_frozen) hashes; a code-only clone
# of the repository does not have it.
FROZEN_DATA = (
    ROOT / "data/labels_v2/units.parquet",
    ROOT / "data/labels_v2/gold/gold_unit_ids.txt",
)
needs_frozen_data = pytest.mark.skipif(
    not all(p.exists() for p in FROZEN_DATA),
    reason="needs the frozen unit table and gold unit IDs (git-ignored data)",
)


def load(name: str):
    path = ROOT / "scripts/revision" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _cfg() -> dict:
    return yaml.safe_load((ROOT / "config/evaluation_v2.yaml").read_text())


def _labels(n_adj: int = 40) -> pd.DataFrame:
    """A finished run: agreed, adjudicated (half disagreements) and unresolved units."""
    rows = []
    for i in range(n_adj):
        c1 = "V08"
        c2 = "V10" if i % 2 else "V08"
        final = ["V08", "V10", "V12", "V23"][i % 4]
        rows.append((f"a{i:03d}", c1, c2, "adjudicated", final))
    for i in range(10):
        rows.append((f"g{i:03d}", "V01", "V01", "agreed", "V01"))
    for i in range(3):
        rows.append((f"u{i:03d}", "V05", "V06", "unresolved", "UNRESOLVED"))
    return pd.DataFrame(rows, columns=["unit_id", "code_1", "code_2", "status", "final_code"])


# --------------------------------------------------------------------------------------
# Settings


def _decided(block):
    """The block with every "status" in it set to decided, as it will be once the first author
    confirms it."""
    if isinstance(block, dict):
        return {k: ("decided" if k == "status" else _decided(v)) for k, v in block.items()}
    if isinstance(block, list):
        return [_decided(v) for v in block]
    return block


def test_audit_settings_use_unused_seeds_and_the_final_validations_files():
    ev = _cfg()
    cfg = ev["human_audit_v2_1"]
    assert (cfg["run"], cfg["protocol"]) == ("full", "config/protocol_v2_1.yaml")
    assert (cfg["n"], cfg["raters"], cfg["pool_status"]) == (200, ["A"], "adjudicated")
    assert set(cfg["exclude"]) == {
        "gold",
        "pilot",
        "smoke",
        "fresh_1000",
        "final_validation",
        "shown_with_labels",
    }
    fv = ev["validation_gate"]["final_validation"]
    assert cfg["shown_with_labels_files"] == fv["shown_with_labels_files"]
    used = {20261126, 20261127, 20261128, 20261130, 20261201, 20261202, 20261203, 20261204}
    used |= {fv["seed"], fv["seed_order"], 20261210, 20261211}
    assert len({cfg["seed"], cfg["seed_order"]} | used) == len(used) + 2
    ag = load("l7_rater_agreement")
    assert cfg["bootstrap"] == {"resamples": 2000, "seed": ag.BOOT_SEED}
    assert cfg["reviewer"]["status"] == "decided" and cfg["reviewer"]["rater"] == "A"
    assert "dry run" in cfg["dry_run_before_commit"]


def test_audit_draw_refuses_settings_with_any_part_not_decided():
    # review of 27 Nov 2026: the block was "decided" with a proposed flag rule inside it; the
    # draw hashes the whole block, so settling the rule after the draw would lock scoring out
    da = load("l6_draw_audit")
    cfg = _cfg()["human_audit_v2_1"]
    assert da.settings({"human_audit_v2_1": cfg}) == cfg  # settled 27 Nov 2026, before the draw
    ok = _decided(cfg)
    assert da.settings({"human_audit_v2_1": ok}) == ok
    with pytest.raises(SystemExit, match="not decided"):
        da.settings({"human_audit_v2_1": {**ok, "status": "proposed"}})
    for part in ("unresolved_flag_rule", "override_rule", "size_design_exclusions"):
        inner = {**ok, part: {**ok[part], "status": "proposed"}}
        with pytest.raises(SystemExit, match=f"human_audit_v2_1.{part}: proposed"):
            da.settings({"human_audit_v2_1": inner})
    deep = {**ok, "extra": [{"rule": {"status": "to confirm"}}]}
    with pytest.raises(SystemExit, match=r"extra\[0\]\.rule: to confirm"):
        da.settings({"human_audit_v2_1": deep})
    with pytest.raises(SystemExit, match="who decided"):
        da.settings({"human_audit_v2_1": {**ok, "decided_by": " "}})
    with pytest.raises(SystemExit, match="simple random"):
        da.settings({"human_audit_v2_1": {**ok, "pool_status": "agreed"}})


# --------------------------------------------------------------------------------------
# Draw


def test_audit_pool_is_the_adjudicated_units_outside_every_exclusion_with_their_route():
    da = load("l6_draw_audit")
    lab = _labels()
    excluded = {"gold": {"a000", "g001"}, "final_validation": {"a001", "zz"}}
    pool, counts = da.audit_pool(lab, excluded)
    assert set(pool["unit_id"]) == {f"a{i:03d}" for i in range(2, 40)}
    assert pool["unit_id"].is_monotonic_increasing and list(pool.columns) == ["unit_id", "route"]
    route = pool.set_index("unit_id")["route"]
    assert route["a002"] == "low_confidence_agreement" and route["a003"] == "disagreement"
    assert counts["adjudicated"] == 40 and counts["unresolved_not_in_pool"] == 3
    assert counts["adjudicated_excluded"] == {"gold": 1, "final_validation": 1, "union": 2}
    assert counts["pool"] == 38
    assert counts["pool_by_route"] == {"disagreement": 19, "low_confidence_agreement": 19}


def test_audit_draw_depends_only_on_the_pool_and_the_seed_and_is_checked():
    da, dr = load("l6_draw_audit"), load("l7_draw_retest")
    pool, _ = da.audit_pool(_labels(400), {})
    draw = da.draw_audit(pool, 50, 20261220, dr)
    again = da.draw_audit(pool.sample(frac=1, random_state=4), 50, 20261220, dr)
    assert draw.equals(again) and len(draw) == 50 and draw["unit_id"].is_unique
    assert not draw.equals(da.draw_audit(pool, 50, 20261221, dr))
    da.check_draw(draw.sample(frac=1, random_state=2), draw, {"gold": {"x"}})  # order free
    swapped = draw.copy()
    swapped.loc[0, "unit_id"] = next(u for u in pool["unit_id"] if u not in set(draw["unit_id"]))
    with pytest.raises(SystemExit, match="not the seeded draw"):
        da.check_draw(swapped, draw, {})
    rerouted = draw.assign(route="disagreement")
    with pytest.raises(SystemExit, match="not the seeded draw"):
        da.check_draw(rerouted, draw, {})
    with pytest.raises(SystemExit, match="already used"):
        da.check_draw(draw, draw, {"gold": {draw.loc[3, "unit_id"]}})
    with pytest.raises(SystemExit, match="Cannot draw"):
        da.draw_audit(pool.head(10), 50, 1, dr)
    da.check_disjoint(draw["unit_id"], {"gold": {"x"}})
    with pytest.raises(SystemExit, match="already used"):
        da.check_disjoint(draw["unit_id"], {"gold": {"x"}, "fresh_1000": {draw.loc[0, "unit_id"]}})


def test_audit_draw_refuses_an_unfinished_run():
    da = load("l6_draw_audit")
    done = {"b1": "done", "b2": "done"}
    assert da.check_batches({"pass1": done, "pass2": done, "adjudication": done}) == {
        "pass1": 2,
        "pass2": 2,
        "adjudication": 2,
    }
    with pytest.raises(SystemExit, match="not done"):
        da.check_batches({"pass1": done, "pass2": {**done, "b3": "pending"}, "adjudication": done})
    with pytest.raises(SystemExit, match="not done"):
        da.check_batches({"pass1": done, "pass2": done, "adjudication": {"b1": "failed"}})
    with pytest.raises(SystemExit, match="no adjudication batches"):
        da.check_batches({"pass1": done, "pass2": done})
    lab = _labels()
    da.check_labels(lab, lab.sample(frac=1, random_state=1))
    waiting = lab.copy()
    waiting.loc[0, ["status", "final_code"]] = ["awaiting_adjudication", "UNCLASSIFIED"]
    with pytest.raises(SystemExit, match="not finished"):
        da.check_labels(waiting, waiting)
    stale = lab.copy()
    stale.loc[0, "final_code"] = "V13"
    with pytest.raises(SystemExit, match="batch files give"):
        da.check_labels(stale, lab)


def test_audit_draw_refuses_a_run_not_labeled_with_the_lock():
    da = load("l6_draw_audit")
    hashes = {"protocol_v2_1.yaml": "p", "labeler_system_prompt": "l"}
    hashes["adjudicator_system_prompt"] = "a"
    lock = {"hashes": {**hashes, "units_table": "u"}}
    manifest = {"hashes": dict(hashes), "units_table_sha256": "u", "units": 5}
    da.check_lock(manifest, lock, "protocol_v2_1.yaml", "p", "u", 5)
    with pytest.raises(SystemExit, match="not the locked one"):
        da.check_lock(
            {**manifest, "hashes": {**hashes, "labeler_system_prompt": "x"}},
            lock,
            "protocol_v2_1.yaml",
            "p",
            "u",
            5,
        )
    with pytest.raises(SystemExit, match="file on disk differs"):
        da.check_lock(manifest, lock, "protocol_v2_1.yaml", "changed", "u", 5)
    with pytest.raises(SystemExit, match="table has 4"):
        da.check_lock(manifest, lock, "protocol_v2_1.yaml", "p", "u", 4)


def _exclusion_fixture(root: Path, df, monkeypatch) -> dict:
    """The final validation's exclusion inputs in a temporary root."""
    units = pd.DataFrame(
        {
            "unit_id": [f"x{i}" for i in range(12)],
            "unit_text": [f"Department {i}" for i in range(12)],
        }
    )
    d = root / "data/labels_v2"
    (d / "gold").mkdir(parents=True)
    (d / "fresh").mkdir()
    (d / "final").mkdir()
    for r in ("pilot", "smoke"):
        (d / "runs" / r).mkdir(parents=True)
    units.to_parquet(d / "units.parquet", index=False)
    (d / "gold/gold_unit_ids.txt").write_text("x0\n")
    pd.DataFrame({"unit_id": ["x1"]}).to_parquet(d / "runs/pilot/units.parquet")
    pd.DataFrame({"unit_id": ["x2"]}).to_parquet(d / "runs/smoke/units.parquet")
    fresh = d / "fresh/fresh_1000_ids.txt"
    fresh.write_text("x3\n")
    final = d / "final/final_ids.txt"
    final.write_text("x4\nx5\n")
    o = root / "outputs_v2"
    for sub in ("l7_gold", "l7_fresh", "l7_final", "shown"):
        (o / sub).mkdir(parents=True)
    (o / "l7_gold/draw_manifest.json").write_text(
        json.dumps({"units_table_sha256": sha(d / "units.parquet")})
    )
    (o / "l7_fresh/draw_manifest.json").write_text(
        json.dumps({"files_sha256": {"data/labels_v2/fresh/fresh_1000_ids.txt": sha(fresh)}})
    )
    (o / "l7_final/draw_manifest.json").write_text(
        json.dumps({"files_sha256": {"data/labels_v2/final/final_ids.txt": sha(final)}})
    )
    pd.DataFrame({"unit": ["Department 6"]}).to_csv(o / "shown/a.csv", index=False)
    (root / "scripts/revision").mkdir(parents=True)  # the tagger's hash is recorded
    tagger = "scripts/revision/t0_codebook_audit.py"
    (root / tagger).symlink_to(ROOT / tagger)
    for name, value in {
        "ROOT": root,
        "UNITS": d / "units.parquet",
        "GOLD_IDS": d / "gold/gold_unit_ids.txt",
        "RUNS": d / "runs",
        "GOLD_DRAW_MANIFEST": o / "l7_gold/draw_manifest.json",
        "FRESH": d / "fresh",
        "FRESH_MANIFEST": o / "l7_fresh/draw_manifest.json",
    }.items():
        monkeypatch.setattr(df, name, value)
    monkeypatch.setattr(df, "load", load)  # the scripts themselves stay in the repository
    return {"final": final, "final_manifest": o / "l7_final/draw_manifest.json"}


def test_audit_exclusions_are_the_final_validations_plus_its_own_units(tmp_path, monkeypatch):
    da, df = load("l6_draw_audit"), load("l7_draw_final")
    f = _exclusion_fixture(tmp_path, df, monkeypatch)
    monkeypatch.setattr(da, "ROOT", tmp_path)
    monkeypatch.setattr(da, "FINAL_IDS", f["final"])
    monkeypatch.setattr(da, "FINAL_MANIFEST", f["final_manifest"])
    cfg = {
        "exclude": [
            "gold",
            "pilot",
            "smoke",
            "fresh_1000",
            "final_validation",
            "shown_with_labels",
        ],
        "shown_with_labels_files": ["outputs_v2/shown/a.csv"],
    }
    excluded, record = da.excluded_sets(cfg, df)
    assert excluded == {
        "gold": {"x0"},
        "pilot": {"x1"},
        "smoke": {"x2"},
        "fresh_1000": {"x3"},
        "shown_with_labels": {"x6"},
        "final_validation": {"x4", "x5"},
    }
    assert "data/labels_v2/final/final_ids.txt" in record["exclusion_inputs_sha256"]
    with pytest.raises(SystemExit, match="not the decided ones"):
        da.excluded_sets({**cfg, "exclude": cfg["exclude"][:-2] + ["shown_with_labels"]}, df)
    f["final"].write_text("x4\n")  # the final validation's IDs changed after its draw
    with pytest.raises(SystemExit, match="final_ids.txt differs"):
        da.excluded_sets(cfg, df)


def test_audit_draw_refuses_a_dirty_tree_or_a_second_draw(tmp_path, monkeypatch):
    da = load("l6_draw_audit")
    df = load("l7_draw_final")
    monkeypatch.setattr(df, "git", lambda *a: " M scripts/revision/l6_draw_audit.py")
    real = da.load
    monkeypatch.setattr(da, "load", lambda n: df if n == "l7_draw_final" else real(n))
    monkeypatch.setattr(da, "OUT", tmp_path / "audit_v2_1")
    monkeypatch.setattr(da, "RECORDS", tmp_path / "l6_audit")
    with pytest.raises(SystemExit, match="Commit everything"):
        da.main()
    assert not (tmp_path / "audit_v2_1").exists() and not (tmp_path / "l6_audit").exists()
    (tmp_path / "l6_audit").mkdir()
    with pytest.raises(SystemExit, match="drawn once"):
        da.main()


# --------------------------------------------------------------------------------------
# Scoring


def _rated(n: int = 20):
    """rater A's labels for n adjudicated units: 15 agree, 5 differ (3 of them flagged)."""
    fs = load("l7_fresh_score")
    ids = [f"a{i:03d}" for i in range(n)]
    lab = pd.DataFrame(
        {
            "unit_id": ids,
            "code_1": ["V08"] * n,
            "code_2": ["V10" if i < 8 else "V08" for i in range(n)],
            "status": "adjudicated",
            "final_code": ["V10" if i < 4 else "V08" for i in range(n)],
        }
    )
    design = pd.DataFrame(
        {
            "unit_id": ids,
            "route": ["disagreement" if i < 8 else "low_confidence_agreement" for i in range(n)],
        }
    )
    order = list(reversed(ids))  # rater A's items in another order than the unit IDs
    keys = pd.DataFrame({"item": range(1, n + 1), "unit_id": order, "rater": "A"})
    truth = lab.set_index("unit_id")["final_code"]
    differ = {"a000": "V08", "a001": "V12", "a010": "V23", "a011": "V10", "a019": "V12"}
    flagged = {"a000", "a010", "a019", "a005"}
    page = pd.DataFrame(
        {
            "item": range(1, n + 1),
            "code": [differ.get(u, truth[u]) for u in order],
            "unresolved": ["yes" if u in flagged else "" for u in order],
            "note": "",
            "at": "2026-11-28T10:00:00+00:00",
        }
    )
    a = fs.rater_labels(keys, page, "A")
    return lab, design, keys, page, a, differ, flagged


def test_audit_agreement_counts_kappa_and_routes_on_a_small_case():
    sc, v, ag = load("l6_audit_score"), load("l7_validate"), load("l7_rater_agreement")
    from ai_diabetology.labeling_v2 import cohen_kappa, wilson

    lab, design, _, _, a, differ, flagged = _rated()
    s = sc.scored(a, design, lab)
    assert s["item"].tolist() == list(range(1, 21))
    assert set(s.loc[~s["match"], "unit_id"]) == set(differ)
    res = sc.results(s, v, ag, ("disagreement", "low_confidence_agreement"))
    o = res["adjudicated"]
    assert (o["n"], o["agree"], o["percent"]) == (20, 15, 75.0)
    assert o["agreement_ci95"] == list(wilson(15, 20))
    assert o["kappa"] == pytest.approx(
        cohen_kappa(s["rater_code"].tolist(), s["adjudicated_code"].tolist())
    )
    lo, hi = o["kappa_ci95"]
    assert lo <= o["kappa"] <= hi
    dis, low = res["by_route"]["disagreement"], res["by_route"]["low_confidence_agreement"]
    assert (dis["n"], dis["agree"], low["n"], low["agree"]) == (8, 6, 12, 9)
    assert res["unresolved_flags"] == 4 and res["unresolved_flags_differing"] == 3
    assert res["overrides"] == 5 and res["overrides_by_route"] == {
        "disagreement": 2,
        "low_confidence_agreement": 3,
    }
    p1 = int((s["rater_code"] == "V08").sum())
    assert res["rater_vs_pass1"]["agree"] == p1
    assert res["rater_vs_pass2"]["agree"] == int((s["rater_code"] == s["code_2"]).sum())
    bc = sc.by_code(s).set_index("adjudicated_code")
    assert bc.loc["V10"].tolist() == [4, 2] and bc.loc["V08"].tolist() == [16, 13]
    conf = sc.confusion(s)
    assert conf["n"].sum() == 20 and conf.loc[conf["match"], "n"].sum() == 15
    cases = sc.cases(s)
    assert "unit_text" not in cases.columns and len(cases) == 20


def test_overrides_are_rater_codes_where_they_differ_and_the_analysis_accepts_them(tmp_path):
    sc = load("l6_audit_score")
    from ai_diabetology.analysis_v2_1 import label_codes

    lab, design, _, _, a, differ, _ = _rated()
    s = sc.scored(a, design, lab)
    ov = sc.overrides_table(s)
    assert dict(zip(ov["unit_id"], ov["code"], strict=True)) == differ
    assert ov.loc[ov["unit_id"].eq("a010"), "rater_unresolved"].item()  # a flagged unit stands
    full = pd.concat([lab, _labels().iloc[40:]], ignore_index=True)  # agreed, unresolved too
    sc.check_overrides(full, ov)
    path = tmp_path / "overrides.parquet"
    ov.to_parquet(path, index=False)
    read = pd.read_parquet(path, columns=["unit_id", "code"])  # as a_run_v2_1.py reads it
    codes = label_codes(full[["unit_id", "final_code", "status"]], read)
    assert codes[list(differ)].tolist() == list(differ.values())
    assert codes.drop(list(differ)).equals(
        full.set_index("unit_id")["final_code"].drop(list(differ))
    )
    agreed = ov.assign(unit_id=["g000", *ov["unit_id"][1:]])
    with pytest.raises(SystemExit, match="would refuse"):
        sc.check_overrides(full, agreed)
    assert sc.overrides_table(s.assign(match=True)).empty
    # an override naming a unit's own adjudicated code changes nothing: refused (defensive check)
    same = ov.copy()
    same.loc[0, "code"] = same.loc[0, "adjudicated_code"]
    with pytest.raises(SystemExit, match="do not change exactly"):
        sc.check_overrides(full, same)


def test_audit_scoring_refuses_answers_saved_before_the_workbooks_or_without_a_code():
    sc, rp = load("l6_audit_score"), load("l7_rater_page")
    lab, design, keys, page, a, _, _ = _rated()
    written = "2026-11-28T09:00:00+00:00"
    sc.check_saved_after(page, written, rp)
    old = page.copy()
    old.loc[7, "at"] = "2026-11-27T05:30:19.688Z"  # an answer to another set's item 8
    with pytest.raises(SystemExit, match="Item 8: saved"):
        sc.check_saved_after(old, written, rp)
    with pytest.raises(SystemExit, match="at no time"):
        sc.check_saved_after(page.assign(at=""), written, rp)
    sc.require_codes(a)
    fs = load("l7_fresh_score")
    blank = page.copy()
    blank.loc[2, "code"], blank.loc[2, "unresolved"] = "", "yes"
    with pytest.raises(SystemExit, match="1 items without a code"):
        sc.require_codes(fs.rater_labels(keys, blank, "A"))
    with pytest.raises(SystemExit, match="drawn units"):
        sc.scored(a.iloc[1:], design, lab)
    with pytest.raises(SystemExit, match="not adjudicated"):
        sc.scored(a, design, lab.assign(status="agreed"))


def test_audit_scoring_refuses_workbooks_not_the_audits_or_written_before_the_draw():
    sc, rp = load("l6_audit_score"), load("l7_rater_page")
    cfg = _cfg()["human_audit_v2_1"]
    books = {
        "set": "audit",
        "units": 200,
        "raters": ["A"],
        "seed": cfg["seed_order"],
        "codebook_prompt_sha256": "cb",
        "rater_keys_sha256": "k",
        "written_at": "2026-11-28T09:00:00+00:00",
    }
    drawn_at = "2026-11-28T08:00:00+00:00"
    sc.check_books(books, cfg, drawn_at, "cb", rp)
    for change, msg in (
        ({"set": "final"}, "audit's 200"),
        ({"units": 254}, "audit's 200"),
        ({"raters": ["A", "B"]}, "decided raters"),
        ({"seed": 20261206}, "decided seed"),
        ({"codebook_prompt_sha256": "old"}, "frozen codebook"),
        ({"written_at": "2026-11-28T07:00:00+00:00"}, "after the draw"),
    ):
        with pytest.raises(SystemExit, match=msg):
            sc.check_books({**books, **change}, cfg, drawn_at, "cb", rp)


def test_audit_scoring_refuses_settings_or_a_run_changed_since_the_draw():
    sc, dr = load("l6_audit_score"), load("l7_draw_retest")
    cfg = _cfg()["human_audit_v2_1"]
    drawn = {"settings_sha256": dr.block_sha(cfg)}
    sc.check_settings(cfg, drawn, dr)
    with pytest.raises(SystemExit, match="changed after its draw"):
        sc.check_settings({**cfg, "seed": 1}, drawn, dr)
    with pytest.raises(SystemExit, match="changed after its draw"):
        sc.check_settings({**cfg, "unresolved_flag_rule": {"status": "decided"}}, drawn, dr)
    then = {"final_labels_sha256": "f", "pool": 11083, "excluded_sets": {"gold": 254}}
    sc.check_derived(json.loads(json.dumps(then)), then)
    with pytest.raises(SystemExit, match="final_labels_sha256"):
        sc.check_derived({**then, "final_labels_sha256": "g"}, then)
    with pytest.raises(SystemExit, match="excluded_sets"):
        sc.check_derived({**then, "excluded_sets": {"gold": 253}}, then)


def test_audit_scoring_refuses_a_second_scoring(tmp_path, monkeypatch):
    sc = load("l6_audit_score")
    monkeypatch.setattr(sc, "OUT", tmp_path / "score")
    monkeypatch.setattr(sc, "overrides_path", lambda: tmp_path / "overrides.parquet")
    (tmp_path / "overrides.parquet").write_text("")
    with pytest.raises(SystemExit, match="scored once"):
        sc.main()


# --------------------------------------------------------------------------------------
# Rater sets


def test_audit_set_leaves_every_other_set_unchanged(tmp_path, monkeypatch):
    fr, rp = load("l7_fresh_rater"), load("l7_rater_page")
    assert set(fr.SETS) == {"fresh", "fresh2", "final", "audit"}
    assert fr.SETS["fresh"] == {
        "dir": ROOT / "data/labels_v2/fresh",
        "records": ROOT / "outputs_v2/l7_fresh",
        "ids": "fresh_100_ids.txt",
        "purpose": "Fresh sample",
        "time": "about an hour in all",
    }
    assert fr.SETS["fresh2"]["config"] == "retest" and fr.SETS["fresh2"]["sample"] == "fresh2_100"
    assert fr.SETS["final"]["config"] == "final_validation" and fr.SETS["final"]["ids"] == (
        "final_ids.txt"
    )
    assert not any(fr.SETS[k].get("top_level") for k in ("fresh", "fresh2", "final"))
    ev = _cfg()
    assert fr.set_config("final") == ev["validation_gate"]["final_validation"]
    assert fr.set_config("fresh2") == ev["validation_gate"]["retest"]
    assert (fr.set_seed("fresh"), fr.set_seed("fresh2"), fr.set_seed("final")) == (
        20261202,
        20261204,
        20261206,
    )
    proposed = tmp_path / "evaluation_proposed.yaml"
    proposed.write_text(
        yaml.safe_dump({**ev, "human_audit_v2_1": {**ev["human_audit_v2_1"], "status": "proposed"}})
    )
    monkeypatch.setattr(fr, "EVALUATION", proposed)
    with pytest.raises(SystemExit, match="set audit are not decided"):
        fr.set_config("audit")  # an unsettled block: no workbook can be written
    decided = tmp_path / "evaluation_v2.yaml"
    decided.write_text(yaml.safe_dump({**ev, "human_audit_v2_1": _decided(ev["human_audit_v2_1"])}))
    monkeypatch.setattr(fr, "EVALUATION", decided)
    assert fr.set_config("audit") == _decided(ev["human_audit_v2_1"])
    assert fr.set_seed("audit") == 20261221 and fr.set_raters("audit", None) == ["A"]
    with pytest.raises(SystemExit, match="as decided"):
        fr.set_raters("audit", "A,B")
    a = fr.SETS["audit"]
    assert (a["dir"], a["records"], a["ids"]) == (
        ROOT / "data/labels_v2/audit_v2_1",
        ROOT / "outputs_v2/l6_audit",
        "audit_ids.txt",
    )
    # 30 seconds an item (the page's own estimate) times 200 is 100 minutes
    assert (a["purpose"], a["time"]) == ("Label audit", "about an hour and forty minutes in all")
    assert rp.SETS == {
        "gold": (ROOT / "data/labels_v2/gold", ROOT / "outputs_v2/l7_gold"),
        "fresh": (ROOT / "data/labels_v2/fresh", ROOT / "outputs_v2/l7_fresh"),
        "fresh2": (ROOT / "data/labels_v2/fresh2", ROOT / "outputs_v2/l7_fresh2"),
        "final": (ROOT / "data/labels_v2/final", ROOT / "outputs_v2/l7_final"),
        "audit": (ROOT / "data/labels_v2/audit_v2_1", ROOT / "outputs_v2/l6_audit"),
    }
    sc, da, pg = load("l6_audit_score"), load("l6_draw_audit"), load("l6_audit_page")
    assert (sc.AUDIT, sc.RECORDS) == rp.SETS["audit"] == (da.OUT, da.RECORDS)
    assert pg.RECORDS == sc.RECORDS and pg.TIME == a["time"]
    assert sc.overrides_path() == ROOT / "data/labels_v2/audit_v2_1/overrides.parquet"


# --------------------------------------------------------------------------------------
# The whole chain on a synthetic run: draw main, workbooks, page items, page build, import, score


N_CHAIN = 40


def _write_settings(path: Path, cfg: dict) -> None:
    path.write_text(yaml.safe_dump({"human_audit_v2_1": cfg}))


def _chain(tmp_path, monkeypatch, until: str = "import") -> dict:
    """Runs l6_draw_audit.main on a synthetic run (derive replaced; no real unit is read or
    drawn), then, unless until="draw", the workbooks, the page items, the page build and the
    import, with rater A's answers. Scoring is patched to the same root, ready to run."""
    import sys
    from datetime import UTC, datetime, timedelta

    fr, rp, sc = load("l7_fresh_rater"), load("l7_rater_page"), load("l6_audit_score")
    da, df, dr, pg = (
        load("l6_draw_audit"),
        load("l7_draw_final"),
        load("l7_draw_retest"),
        load("l6_audit_page"),
    )
    cfg = {**_decided(_cfg()["human_audit_v2_1"]), "n": N_CHAIN}
    ev_path = tmp_path / "evaluation_v2.yaml"
    _write_settings(ev_path, cfg)
    root = tmp_path / "repo"
    root.mkdir()
    (root / "scripts").symlink_to(ROOT / "scripts")
    (root / "config").symlink_to(ROOT / "config")
    audit, records = root / "data/labels_v2/audit_v2_1", root / "outputs_v2/l6_audit"

    # a finished run: 3n adjudicated units (half disagreements), agreed and unresolved ones
    lab = _labels(3 * N_CHAIN)
    ids_all = lab["unit_id"].tolist()
    pd.DataFrame(
        {"unit_id": ids_all, "unit_text": [f"Department of Unit {i}" for i in range(len(ids_all))]}
    ).to_parquet(tmp_path / "units.parquet", index=False)
    (root / "data/labels_v2").mkdir(parents=True)
    (root / "data/labels_v2/units.parquet").symlink_to(tmp_path / "units.parquet")
    excluded = {"gold": {"a001", "a002", "g000"}, "final_validation": {"a003"}}
    pool, counts = da.audit_pool(lab, excluded)
    expected = da.draw_audit(pool, N_CHAIN, int(cfg["seed"]), dr)
    record = {**counts, "final_labels_sha256": "f", "run_manifest_sha256": "m"}
    derived = {"labels": lab, "excluded": excluded, "expected": expected, "record": record}
    monkeypatch.setattr(da, "derive", lambda c: derived)
    monkeypatch.setattr(df, "git", lambda *a: "")  # a clean tree
    real_da = da.load
    monkeypatch.setattr(da, "load", lambda n: df if n == "l7_draw_final" else real_da(n))
    for name, value in (
        ("ROOT", root),
        ("OUT", audit),
        ("RECORDS", records),
        ("EVALUATION", ev_path),
    ):
        monkeypatch.setattr(da, name, value)
    monkeypatch.setattr(sys, "argv", ["l6_draw_audit.py"])
    da.main()
    ctx = {
        "fr": fr, "rp": rp, "sc": sc, "da": da, "df": df, "dr": dr, "pg": pg, "cfg": cfg,
        "ev_path": ev_path, "root": root, "audit": audit, "records": records, "labels": lab,
        "derived": derived, "expected": expected,
    }  # fmt: skip

    monkeypatch.setattr(fr, "ROOT", root)
    monkeypatch.setattr(fr, "EVALUATION", ev_path)
    monkeypatch.setattr(
        fr, "SETS", {"audit": {**fr.SETS["audit"], "dir": audit, "records": records}}
    )
    real_fr = fr.load
    monkeypatch.setattr(fr, "load", lambda n: df if n == "l7_draw_final" else real_fr(n))
    monkeypatch.setattr(rp, "SETS", {"audit": (audit, records)})
    monkeypatch.setattr(pg, "RECORDS", records)
    monkeypatch.setattr(pg, "PAGE", records / "page")
    real_sc = sc.load
    mods = {"l6_draw_audit": da, "l7_draw_final": df}
    monkeypatch.setattr(sc, "load", lambda name: mods.get(name) or real_sc(name))
    for name, value in (
        ("ROOT", root),
        ("AUDIT", audit),
        ("RECORDS", records),
        ("OUT", records / "score"),
        ("EVALUATION", ev_path),
    ):
        monkeypatch.setattr(sc, name, value)
    if until == "draw":
        return ctx

    monkeypatch.setattr(sys, "argv", ["l7_fresh_rater.py", "workbooks", "--set", "audit"])
    fr.main()
    store = tmp_path / "store.json"
    monkeypatch.setattr(
        sys, "argv", ["x", "items", "--set", "audit", "--rater", "A", "--out", str(store)]
    )
    rp.main()
    pg.main()
    keys = pd.read_parquet(audit / "rater_keys.parquet")
    unit_of = dict(zip(keys["item"], keys["unit_id"], strict=True))
    truth = lab.set_index("unit_id")["final_code"]
    drawn = sorted(expected["unit_id"])
    differ = {u: ("V13" if truth[u] == "V12" else "V12") for u in drawn[0:20:4]}
    flagged = {drawn[0], drawn[4], drawn[1]}
    answers = tmp_path / "answers"
    answers.mkdir()
    at = (datetime.now(UTC) + timedelta(seconds=2)).isoformat(timespec="milliseconds")
    for item, unit in unit_of.items():
        body = {
            "rater": "A",
            "item": int(item),
            "code": differ.get(unit, truth[unit]),
            "unresolved": unit in flagged,
            "note": "",
            "at": at,
        }
        (answers / f"A-{int(item):03d}.json").write_text(json.dumps(body))
    argv = ["x", "import", "--set", "audit", "--rater", "A", "--answers", str(answers)]
    argv = [*argv, "--store", str(store)]
    monkeypatch.setattr(sys, "argv", argv)
    rp.main()
    return ctx | {"differ": differ, "flagged": flagged, "import_argv": argv}


def _read_only(paths) -> bool:
    return all(not (p.stat().st_mode & 0o222) for p in paths)


@needs_frozen_data
def test_audit_chain_from_the_draw_through_the_page_and_import_to_the_overrides(
    tmp_path, monkeypatch, capsys
):
    # review of 27 Nov 2026: the draw is write-once, so its own output (not a hand-built manifest)
    # must pass the rater tools and the scoring
    import sys

    from ai_diabetology.analysis_v2_1 import label_codes

    c = _chain(tmp_path, monkeypatch)
    audit, records, cfg, n = c["audit"], c["records"], c["cfg"], N_CHAIN
    printed = capsys.readouterr().out
    assert '"pool"' in printed and "disagreement" not in printed and "low_confidence" not in printed
    drawn_files = [
        records / "audit_draw.parquet",
        audit / "audit_ids.txt",
        records / "draw_summary.csv",
        records / "draw_manifest.json",
    ]
    assert _read_only(drawn_files) and not (audit / "audit_draw.parquet").exists()
    manifest = json.loads((records / "draw_manifest.json").read_text())
    assert set(manifest["files_sha256"]) == {
        "outputs_v2/l6_audit/audit_draw.parquet",
        "data/labels_v2/audit_v2_1/audit_ids.txt",
    }
    assert manifest["settings_sha256"] == c["dr"].block_sha(cfg) != c["dr"].block_sha({})
    assert manifest["decided_by"] == cfg["decided_by"] and manifest["script"] == (
        "scripts/revision/l6_draw_audit.py"
    )
    assert sum(manifest["drawn_by_route"].values()) == n
    c["sc"].check_settings(cfg, manifest, c["dr"])
    s = c["fr"].SETS["audit"]
    assert c["fr"].drawn_ids(s) == sorted(c["expected"]["unit_id"])
    books = json.loads((records / "workbooks.json").read_text())
    assert (books["set"], books["units"], books["raters"], books["seed"]) == (
        "audit",
        n,
        ["A"],
        cfg["seed_order"],
    )
    page = records / "page"
    rec = json.loads((page / "page_record.json").read_text())
    assert rec["store_document"] == "audit/rater_A" and rec["units"] == n
    assert _read_only(page.iterdir())
    html = (page / "rater_A.html").read_text()
    assert "Loading your 40 units" in html and "about an hour and forty minutes" in html
    assert not any(u in html for u in c["expected"]["unit_id"])  # items come from the store

    c["sc"].main()
    res = json.loads((records / "score/results.json").read_text())
    differ = c["differ"]
    assert res["adjudicated"]["n"] == n and res["adjudicated"]["agree"] == n - len(differ)
    assert res["overrides"] == len(differ) and res["unresolved_flags"] == 3
    assert res["unresolved_flags_differing"] == 2
    assert res["rules"]["unresolved_flag"]["status"] == "decided"
    assert res["inputs"]["page_files_sha256"] == rec["files_sha256"]
    f_over = audit / "overrides.parquet"
    ov = pd.read_parquet(f_over, columns=["unit_id", "code"])
    assert dict(zip(ov["unit_id"], ov["code"], strict=True)) == differ
    labels = c["labels"]
    codes = label_codes(labels[["unit_id", "final_code", "status"]], ov)
    assert codes[list(differ)].tolist() == list(differ.values())
    cases = pd.read_csv(records / "score/cases.csv")
    assert len(cases) == n and "unit_text" not in cases.columns
    imported = [audit / "rater_A_page.csv", records / "rater_A_import.json"]
    assert _read_only([f_over, *(records / "score").iterdir(), *imported])
    with pytest.raises(SystemExit, match="scored once"):
        c["sc"].main()
    # review of 27 Nov 2026: a re-import after scoring would overwrite the scored answers
    monkeypatch.setattr(sys, "argv", c["import_argv"])
    with pytest.raises(SystemExit, match="not imported again"):
        c["rp"].main()
    with pytest.raises(SystemExit, match="built once"):
        c["pg"].main()


def _writable(path: Path) -> Path:
    path.chmod(0o644)
    return path


def _tamper_dirty(c, monkeypatch):
    monkeypatch.setattr(c["df"], "git", lambda *a: " M scripts/revision/l6_audit_score.py")


def _tamper_draw(c, monkeypatch):
    f = _writable(c["records"] / "audit_draw.parquet")
    d = pd.read_parquet(f)
    d.loc[0, "route"] = (
        "disagreement" if d.loc[0, "route"] != "disagreement" else ("low_confidence_agreement")
    )
    d.to_parquet(f, index=False)


def _tamper_csv(c, monkeypatch):
    f = c["audit"] / "rater_A_page.csv"
    page = pd.read_csv(f, dtype=str, keep_default_na=False)
    page.loc[0, "code"] = "V22" if page.loc[0, "code"] != "V22" else "V21"
    page.to_csv(f, index=False)


def _tamper_keys(c, monkeypatch):
    f = c["audit"] / "rater_keys.parquet"
    keys = pd.read_parquet(f)
    keys.loc[0, "unit_id"] = "a999"
    keys.to_parquet(f, index=False)


def _tamper_bootstrap(c, monkeypatch):
    _write_settings(c["ev_path"], {**c["cfg"], "bootstrap": {"resamples": 1000, "seed": 1}})


def _tamper_settings(c, monkeypatch):
    _write_settings(c["ev_path"], {**c["cfg"], "seed_order": 1})


def _tamper_flag_rule(c, monkeypatch):
    cfg = c["cfg"]
    rule = {**cfg["unresolved_flag_rule"], "status": "proposed"}
    _write_settings(c["ev_path"], {**cfg, "unresolved_flag_rule": rule})


def _tamper_derive(c, monkeypatch):
    # the stored draw is not the seeded re-derivation: one unit swapped
    d = c["derived"]
    exp = d["expected"].copy()
    pool, _ = c["da"].audit_pool(d["labels"], d["excluded"])
    exp.loc[0, ["unit_id", "route"]] = pool.loc[~pool["unit_id"].isin(exp["unit_id"])].iloc[0]
    monkeypatch.setattr(c["da"], "derive", lambda cfg: {**d, "expected": exp})


def _tamper_page(c, monkeypatch):
    f = _writable(c["records"] / "page/rater_A.html")
    f.write_text(f.read_text() + "<!-- republished -->")


@needs_frozen_data
@pytest.mark.parametrize(
    "tamper, message",
    [
        (_tamper_dirty, "Commit everything"),
        (_tamper_draw, "audit_draw.parquet differs from the drawn file"),
        (_tamper_csv, "rater_A_page.csv differs from its import record"),
        (_tamper_keys, "rater keys are not the drawn units"),
        (_tamper_bootstrap, "bootstrap settings"),
        (_tamper_settings, "changed after its draw"),
        (_tamper_flag_rule, "unresolved_flag_rule: proposed"),
        (_tamper_derive, "not the seeded draw"),
        (_tamper_page, "rater_A.html differs from its build record"),
    ],
)
def test_audit_scoring_main_refuses_each_tampered_input(tmp_path, monkeypatch, tamper, message):
    # review of 27 Nov 2026: each guard of l6_audit_score.main, exercised through main itself
    c = _chain(tmp_path, monkeypatch)
    tamper(c, monkeypatch)
    with pytest.raises(SystemExit, match=message):
        c["sc"].main()
    assert not (c["records"] / "score").exists()
    assert not (c["audit"] / "overrides.parquet").exists()


@needs_frozen_data
def test_audit_workbooks_refuse_settings_changed_since_the_draw_or_a_dirty_tree(
    tmp_path, monkeypatch
):
    # review of 27 Nov 2026: a change between the draw and the workbooks surfaced only at scoring,
    # after the rating
    import sys

    c = _chain(tmp_path, monkeypatch, until="draw")
    fr, audit = c["fr"], c["audit"]
    monkeypatch.setattr(sys, "argv", ["l7_fresh_rater.py", "workbooks", "--set", "audit"])
    _write_settings(c["ev_path"], {**c["cfg"], "seed_order": 1})
    with pytest.raises(SystemExit, match="changed after its draw"):
        fr.main()
    _write_settings(c["ev_path"], c["cfg"])
    monkeypatch.setattr(c["df"], "git", lambda *a: " M config/evaluation_v2.yaml")
    with pytest.raises(SystemExit, match="Commit everything"):
        fr.main()
    assert not (audit / "rater_keys.parquet").exists() and not (audit / "rater_A.xlsx").exists()
    assert not (c["records"] / "workbooks.json").exists()


@needs_frozen_data
def test_audit_page_shows_no_model_label_and_is_built_for_the_workbooks(tmp_path, monkeypatch):
    pg = load("l6_audit_page")
    template = (pg.SOURCES / "template.html").read_text()
    script = (pg.SOURCES / "script_v2.js").read_text()
    cb = {"codes": [{"code": "V01", "name": "x"}], "rules": ["one rule"]}
    page = pg.build(template, script, cb, 200)
    assert 'ITEMS_DOC = "audit/rater_A"' in page and "about an hour and forty minutes" in page
    for bad in ("code_1", "route", "adjudicated", "Gold labels"):
        with pytest.raises(SystemExit, match="The page holds"):
            pg.check_page(page.replace("</title>", f"</title><!-- {bad} -->"), 200)
    with pytest.raises(SystemExit, match="lacks"):
        pg.check_page(page, 199)
    monkeypatch.setattr(pg, "RECORDS", tmp_path)
    monkeypatch.setattr(pg, "PAGE", tmp_path / "page")
    with pytest.raises(SystemExit, match="not written yet"):
        pg.main()
    (tmp_path / "workbooks.json").write_text(json.dumps({"set": "final", "raters": ["A"]}))
    with pytest.raises(SystemExit, match="not the audit's"):
        pg.main()
    (tmp_path / "workbooks.json").write_text(
        json.dumps({"set": "audit", "raters": ["A"], "units": 200, "codebook_prompt_sha256": "x"})
    )
    with pytest.raises(SystemExit, match="not the one the workbooks"):
        pg.main()
    assert not (tmp_path / "page").exists()
    sc = load("l6_audit_score")
    rec = {"files_sha256": {}, "codebook_prompt_sha256": "cb", "workbooks_record_sha256": "w"}
    with pytest.raises(SystemExit, match="does not list"):
        sc.check_page(rec, tmp_path, {"codebook_prompt_sha256": "cb"}, "w")
