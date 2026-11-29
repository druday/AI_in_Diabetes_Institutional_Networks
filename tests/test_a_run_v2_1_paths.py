"""a_run_v2_1 records paths relative to the project root.

Fault (28 Nov 2026, repository review): the first validated institution run recorded the L3
score's path absolute in its MANIFEST.json, naming the machine's folders. Later runs record it
relative to the project root.
"""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load():
    spec = importlib.util.spec_from_file_location(
        "a_run_v2_1", ROOT / "scripts/revision/a_run_v2_1.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_gate_records_the_score_path_relative_to_the_root(tmp_path):
    drv = load()
    score = tmp_path / "outputs_v2/checks_v2_1/score/results.json"
    score.parent.mkdir(parents=True)
    gate = {"met": True, "share": 0.96, "plainly": "met"}
    score.write_text(json.dumps({"institution": {"gate_target": "opus", "gate": {"opus": gate}}}))
    got = drv.check_gate(score, tmp_path)
    assert got["score"] == "outputs_v2/checks_v2_1/score/results.json"
    assert not got["score"].startswith("/") and str(tmp_path) not in json.dumps(got)
    assert got["met"] and got["score_sha256"] == drv.sha(score)
    # the project's own root by default
    assert drv.project_path(ROOT / "outputs_v2/x.json") == "outputs_v2/x.json"


def test_the_l10_check_records_the_record_path_relative_to_the_root(tmp_path):
    drv = load()
    rec = tmp_path / "outputs_v2/l10_release/manifest.json"
    rec.parent.mkdir(parents=True)
    rec.write_text(json.dumps({"files_sha256": {"a.csv": "1"}}))
    got = drv.check_l10(rec, {"a.csv": "1"}, tmp_path)
    assert got["record"] == "outputs_v2/l10_release/manifest.json"


def test_a_path_outside_the_root_is_kept_as_given(tmp_path):
    drv = load()
    assert drv.project_path(tmp_path / "x.json", tmp_path / "elsewhere") == str(
        tmp_path / "x.json"
    )
