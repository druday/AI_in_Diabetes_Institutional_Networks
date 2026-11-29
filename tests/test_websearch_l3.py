"""L3 web search: the Opus searchers and adjudicator, the ROR-ID check, the local registry and the
assembly (src/ai_diabetology/websearch_l3.py, scripts/revision/l3c_websearch.py).

No test calls a model or the network: every CLI call is a fake runner that answers from the
message, and the ROR dump is a small zip written here in the v2 record format. Each rule has a
test built from the fault that motivated it (review of 27 Nov 2026): two hospitals on one
government portal are not one institution; one local ID carries one set of fields; scratch mode
never touches the production archive; the A/B order is seeded; "UK" is the United Kingdom.
"""

import hashlib
import importlib.util
import json
import os
import random
import re
import zipfile
from pathlib import Path

import pandas as pd
import pytest
import yaml

from ai_diabetology import ror
from ai_diabetology import websearch_l3 as wl
from ai_diabetology.labeling_v2 import batch_items, stage_status

ROOT = Path(__file__).resolve().parents[1]
DECIDED = ROOT / "config/institutions_l3b_v2_1.yaml"
# L3B_CONFIG may name another copy of the decided file (used while the decided file does not
# parse: its openalex.scope value holds an unquoted ": "). test_decided_settings_file_parses
# always reads the decided file itself.
CONFIG = Path(os.environ.get("L3B_CONFIG") or DECIDED)


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts/revision" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def cfg():
    return yaml.safe_load(CONFIG.read_text())


@pytest.fixture(scope="module")
def ws(cfg):
    return cfg["web_search"]


# --- ROR records and the fake CLI ------------------------------------------------------


def org(
    rid, name, cc="GB", city="London", status="active", rels=(), website="", types=("education",)
):
    return {
        "id": f"https://ror.org/{rid}",
        "status": status,
        "types": list(types),
        "names": [{"value": name, "types": ["ror_display", "label"]}],
        "locations": [{"geonames_details": {"country_code": cc, "name": city}}],
        "relationships": [{"type": t, "id": f"https://ror.org/{i}"} for t, i in rels],
        "links": [{"type": "website", "value": website}] if website else [],
        "admin": {"last_modified": {"date": "2026-10-01"}},
    }


DUMP_RECORDS = [
    org(
        "0aaaaaa11",
        "Alpha University",
        website="https://www.alpha.ac.uk",
        rels=[("child", "0cccccc33")],
    ),
    org("0bbbbbb22", "Beta Hospital", status="inactive", rels=[("successor", "0cccccc33")]),
    org(
        "0cccccc33",
        "Gamma Hospital",
        types=("healthcare",),
        rels=[("parent", "0aaaaaa11")],
        website="https://gamma.nhs.uk",
    ),
    org(
        "0dddddd44",
        "Delta Institute",
        status="inactive",
        rels=[("successor", "0eeeeee55"), ("successor", "0ffffff66")],
    ),
    org("0eeeeee55", "Epsilon Institute"),
    org("0ffffff66", "Phi Institute"),
    org("0gggggg77", "Ohio Clinic", cc="US", city="Columbus", website="https://ohioclinic.org"),
    org("0hhhhhh88", "Leeds Health System", city="Leeds", types=("healthcare",)),
]


def write_dump(path: Path) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("v2.16-2026-11-19-ror-data.json", json.dumps(DUMP_RECORDS))
        z.writestr("v2.16-2026-11-19-ror-data.csv", "id\n")
    return path


@pytest.fixture(scope="module")
def dump(tmp_path_factory):
    return wl.load_dump(write_dump(tmp_path_factory.mktemp("dump") / "dump.zip"))


def answer(text: str, adjudicate: bool = False, marker: str = "") -> dict:
    """The fake searcher: Alpha University is in ROR; 'Department of Medicine' alone names no
    institution; anything else is a local institution named by its first segment."""
    a = {
        "identifiable": True,
        "in_ror": False,
        "ror_id": "",
        "institution_name": "",
        "country_code": "",
        "city": "",
        "institution_type": "",
        "parent_name": "",
        "parent_ror_id": "",
        "website": "",
        "evidence_urls": [],
        "confidence": 0.9,
        "note": marker,
    }
    first = text.split(",")[0].strip()
    if "Alpha University" in text:
        a.update(
            in_ror=True,
            ror_id="https://ror.org/0aaaaaa11",
            institution_name="Alpha University",
            country_code="gb",
            city="London",
            institution_type="education",
            evidence_urls=["https://ror.org/0aaaaaa11"],
        )
    elif first == "Department of Medicine" and "," not in text:
        a.update(identifiable=False)
    else:
        slug = re.sub(r"\W+", "", first.lower())
        a.update(
            institution_name=first,
            country_code="UK",
            city="Leeds",
            institution_type="healthcare",
            website=f"https://www.{slug}.org.uk/",
            evidence_urls=[f"https://www.{slug}.org.uk/about"],
        )
    if adjudicate:
        a.update(basis="agree", reason="Both searchers name it; confirmed.")
    return a


def cli_json(answers, **extra) -> str:
    out = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": "",
        "structured_output": {"answers": answers},
        "modelUsage": {
            "claude-opus-5-5": {"outputTokens": 900, "costUSD": 0.6, "webSearchRequests": 3},
            "claude-haiku-5-5": {"outputTokens": 20, "costUSD": 0.01},
        },
        "total_cost_usd": 0.61,
        "duration_ms": 120000,
        "duration_api_ms": 90000,
        "num_turns": 9,
        "session_id": "fake-session",
        "usage": {
            "input_tokens": 12,
            "output_tokens": 920,
            "cache_read_input_tokens": 3000,
            "cache_creation_input_tokens": 500,
            "server_tool_use": {"web_search_requests": 3, "web_fetch_requests": 2},
        },
        "permission_denials": [],
    }
    out.update(extra)
    return json.dumps(out)


def fake_cli(behaviour=("ok",), marker_by_role=None, edit=None):
    """A runner that answers every item of the message. behaviour: per call, ok | drop (one
    answer missing) | usage (usage limit) | denied (WebFetch denied) | noweb (zero web
    requests recorded)."""
    calls = []

    def runner(cmd, stdin, cwd, timeout):
        prompt = cmd[cmd.index("--system-prompt") + 1]
        adj = prompt.startswith("You adjudicate")
        calls.append({"cmd": cmd, "stdin": stdin, "adjudicate": adj})
        kind = behaviour[min(len(calls), len(behaviour)) - 1]
        if kind == "usage":
            return (
                1,
                json.dumps(
                    {
                        "type": "result",
                        "subtype": "error_during_execution",
                        "is_error": True,
                        "result": "You've hit your usage limit",
                    }
                ),
                "",
            )
        pat = r"^\[(\d+)\] (.*)$" if adj else r"^(\d+)\t(.*)$"
        marker = (marker_by_role or {}).get("adjudicate" if adj else "search", "")
        answers = [{"id": i, **answer(t, adj, marker)} for i, t in re.findall(pat, stdin, re.M)]
        if edit:
            answers = [edit(a) for a in answers]
        if kind == "drop":
            answers = answers[1:]
        extra = {}
        if kind == "denied":
            extra["permission_denials"] = [{"tool_name": "WebFetch", "tool_use_id": "x"}]
        if kind == "noweb":
            extra["modelUsage"] = {"claude-opus-5-5": {"outputTokens": 900, "costUSD": 0.6}}
            extra["usage"] = {
                "output_tokens": 900,
                "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0},
            }
        return 0, cli_json(answers, **extra), ""

    return runner, calls


TEXTS = {
    "u01": "Department of Endocrinology, Alpha University, London, UK",
    "u02": "Department of Medicine",
    "u03": "Leeds Diabetes Centre, Leeds, UK",
    "u04": "Saint Mary Hospital, Leeds, UK",
    "u05": "St Mary Hospital, Leeds, UK",
    "u06": "Northern Clinic, Leeds, UK",
    "u07": "Alpha University Hospital Trust, London, UK",
    "u08": "Department of Medicine, Alpha University, London",
    "u09": "Kasturba Clinic, Leeds, UK",
    "u10": "Riverside Clinic, Leeds, UK",
    "u11": "Hillside Clinic, Leeds, UK",
    "u12": "Valley Clinic, Leeds, UK",
}


def stage(tmp_path: Path, ws, role: str, unit_ids=None) -> wl.RoleSpec:
    ids = sorted(unit_ids or TEXTS)
    base = tmp_path / "ws"
    batches = wl.pass_batches(ids, ws)[role]
    for b in batches:
        items = batch_items(b["unit_ids"], TEXTS)
        wl.write_json(
            base / role / "batches" / f"{b['batch_id']}.json",
            {"batch_id": b["batch_id"], "items": items},
        )
    return wl.role_spec(ws, role, base / role)


def quiet(**kw):
    return {"workers": 1, "sleep": lambda s: None, "log": lambda m: None, **kw}


# --- Settings, prompts and command -----------------------------------------------------


def test_decided_settings_file_parses():
    """The decided file itself, with no L3B_CONFIG override: every subcommand reads it."""
    cfg = yaml.safe_load(DECIDED.read_text())
    assert cfg["status"] == "decided" and "cli" in cfg["web_search"]


def test_settings_are_the_decided_ones(cfg, ws):
    assert cfg["status"] == "decided"
    assert ws["tools"] == ["WebSearch", "WebFetch"]
    for role in ("searcher", "adjudicator"):
        assert ws[role]["model"] == "claude-opus-5-5" and ws[role]["effort"] == "high"
    assert ws["adjudicator"]["adjudicates"] == "all"
    assert ws["human_check"] == {**ws["human_check"], "n": 50, "seed": 20261226}
    assert ws["searcher"]["passes"]["s1"]["seed"] != ws["searcher"]["passes"]["s2"]["seed"]
    assert ws["billing"] == "subscription"
    assert "not a Google search" in ws["cli"]["search_tool"]


def test_command_has_exactly_the_web_tools_one_model_and_a_budget(ws):
    for role in wl.ROLES:
        cmd = wl.build_role_command(ws, role, wl.system_prompt(ws, role))
        v = lambda f, cmd=cmd: cmd[cmd.index(f) + 1]  # noqa: E731
        assert v("--tools") == "WebSearch,WebFetch" and v("--allowedTools") == "WebSearch,WebFetch"
        assert v("--permission-mode") == "dontAsk"
        assert v("--model") == "claude-opus-5-5" and v("--effort") == "high"
        assert float(v("--max-budget-usd")) > 0
        schema = json.loads(v("--json-schema"))
        item = schema["properties"]["answers"]["items"]
        assert list(item["properties"]) == wl.answer_fields(ws, role)
        assert "--fallback-model" not in cmd and "-p" in cmd


def test_answer_schema_allows_no_extra_fields(ws):
    for role in wl.ROLES:
        schema = wl.answer_schema(ws, role)
        item = schema["properties"]["answers"]["items"]
        assert schema["additionalProperties"] is False and item["additionalProperties"] is False
        assert item["required"] == wl.answer_fields(ws, role)
        assert item["properties"]["basis" if role == "adjudicate" else "id"]


@pytest.mark.parametrize(
    "flags",
    [
        ["--tools", "", "--allowedTools", "WebSearch,WebFetch", "--permission-mode", "dontAsk"],
        [
            "--tools",
            "WebSearch,WebFetch,Bash",
            "--allowedTools",
            "WebSearch,WebFetch",
            "--permission-mode",
            "dontAsk",
        ],
        ["--tools", "WebSearch,WebFetch", "--permission-mode", "dontAsk"],  # not pre-approved
        [
            "--tools",
            "WebSearch,WebFetch",
            "--allowedTools",
            "WebSearch,WebFetch",
            "--permission-mode",
            "bypassPermissions",
        ],
    ],
)
def test_command_refuses_other_tools_or_permissions(ws, flags):
    bad = {**ws, "cli": {**ws["cli"], "extra_flags": flags}}
    with pytest.raises(wl.GuardError):
        wl.build_role_command(bad, "s1", "prompt")


def test_answer_fields_follow_the_config(ws):
    fields = wl.answer_fields(ws, "s1")
    assert fields[0] == "id" and fields[1:] == ws["answer_fields"][1:]
    assert wl.answer_fields(ws, "adjudicate") == [*fields, "basis", "reason"]


@pytest.mark.parametrize("role", ["s1", "adjudicate"])
def test_prompts_name_every_field_and_hold_no_email(ws, role):
    text = wl.system_prompt(ws, role)
    for f in wl.answer_fields(ws, role):
        assert f"`{f}`" in text, f
    assert not ror.has_email(text)
    assert "api.ror.org/v2/organizations" in text and "Never invent" in text
    assert "JSON only" in text


# Each level rule (r1-r4 of config/institutions_v2_1.yaml and the review's open case), word for
# word in both prompts: deleting one fails here.
LEVEL_RULES = [
    "A department, division, section, unit, laboratory, program or group is not the institution.",
    "A hospital with its own identity is its own institution, also when it is a university "
    "hospital or affiliated with a university or medical school. Give the hospital, not the "
    "university.",
    "Each hospital of a hospital group or health system is its own institution. A branch in "
    "another city is a different hospital.",
    "A campus, school, faculty, college or institute with its own ROR record is its own "
    "institution, also when it has a parent. Give it, not its parent.",
    "A campus, school, faculty, college or institute without its own ROR record is not the "
    "institution when it is part of a larger organization. Give the organization it belongs to "
    "(its ROR record if it has one).",
    'Organizations that are only affiliated, partnered or "related" are never merged.',
    "A university that a hospital is only affiliated with, or teaches for, is not its parent.",
    "not its parent, a child or a related one",
    "inactive or withdrawn record",
    "GB for the United Kingdom, never UK",
    "at least one for an identifiable unit",
]


@pytest.mark.parametrize("role", ["s1", "adjudicate"])
@pytest.mark.parametrize("rule", LEVEL_RULES)
def test_prompts_state_every_level_rule(ws, role, rule):
    assert rule in re.sub(r"\s+", " ", wl.system_prompt(ws, role)), rule


# --- Batches, independence, adjudicator input -------------------------------------------


def test_pass_batches_hold_every_unit_once_and_differ(ws):
    ids = [f"u{i:03d}" for i in range(95)]
    b = wl.pass_batches(ids, ws)
    for p in wl.PASSES:
        flat = [u for x in b[p] for u in x["unit_ids"]]
        assert sorted(flat) == ids and len(b[p]) == 10
        assert all(x["batch_id"].startswith(f"{p}b") for x in b[p])
    assert [x["unit_ids"] for x in b["s1"]] != [x["unit_ids"] for x in b["s2"]]
    assert wl.pass_batches(reversed(ids), ws) == b  # input order does not matter
    same_seed = {
        **ws,
        "searcher": {**ws["searcher"], "passes": {"s1": {"seed": 1}, "s2": {"seed": 1}}},
    }
    with pytest.raises(ValueError):
        wl.pass_batches(ids, same_seed)


def test_pass_batches_are_the_seeds_batches(ws):
    """Golden: the compositions for the config's seeds (s1 20261224, s2 20261225), so a swapped
    or shifted seed fails."""
    b = wl.pass_batches([f"u{i:03d}" for i in range(25)], ws)
    assert [x["unit_ids"] for x in b["s1"]] == [
        ["u009", "u023", "u002", "u022", "u006", "u017", "u007", "u013", "u004", "u011"],
        ["u001", "u024", "u014", "u021", "u018", "u005", "u020", "u010", "u000", "u008"],
        ["u016", "u019", "u015", "u012", "u003"],
    ]
    assert [x["unit_ids"] for x in b["s2"]] == [
        ["u013", "u018", "u014", "u016", "u017", "u019", "u004", "u015", "u003", "u001"],
        ["u024", "u007", "u006", "u000", "u010", "u021", "u011", "u022", "u020", "u009"],
        ["u005", "u008", "u002", "u023", "u012"],
    ]


def test_no_s2_batch_sees_s1_output(tmp_path, ws):
    s1 = stage(tmp_path, ws, "s1")
    s2 = stage(tmp_path, ws, "s2")
    r1, _ = fake_cli(marker_by_role={"search": "MARKER-S1"})
    wl.run_role(ws, s1, runner=r1, **quiet())
    r2, calls2 = fake_cli()
    wl.run_role(ws, s2, runner=r2, **quiet())
    assert calls2 and all("MARKER-S1" not in c["stdin"] for c in calls2)
    for f in (s2.stage_dir / "batches").glob("*.json"):
        assert "MARKER-S1" not in f.read_text()
        assert all(
            set(it) == {"id", "unit_id", "text"} for it in json.loads(f.read_text())["items"]
        )
    assert all("--no-session-persistence" in c["cmd"] for c in calls2)


def test_adjudicator_sees_the_text_and_both_answers_with_evidence(ws):
    fields = wl.answer_fields(ws, "s1")
    a = {"u01": {"id": "3", **answer(TEXTS["u01"]), "unit_id": "u01"}}
    b = {"u01": {"id": "7", **answer(TEXTS["u03"]), "unit_id": "u01"}}
    items = wl.adjudication_items(["u01"], TEXTS, a, b, fields, random.Random(1))
    msg = wl.render_adjudication_message(items)
    assert TEXTS["u01"] in msg
    assert "A: " in msg and "B: " in msg
    assert "https://ror.org/0aaaaaa11" in msg and "leedsdiabetescentre.org.uk/about" in msg
    assert '"id"' not in msg  # the searchers' own item ids are not shown


def test_adjudication_order_of_a_and_b_is_seeded_per_unit(ws):
    """Golden: the A/B order for the swap seed (s2's seed + 1, the labeling's rule); A is the
    answer of the pass a_is names."""
    ids = [f"u{i:03d}" for i in range(25)]
    s1 = {u: {"id": "1", "identifiable": True, "institution_name": f"one {u}"} for u in ids}
    s2 = {u: {"id": "1", "identifiable": True, "institution_name": f"two {u}"} for u in ids}
    assert wl.adjudication_swap_seed(ws) == ws["searcher"]["passes"]["s2"]["seed"] + 1
    batches = wl.build_adjudication(ids, {u: u for u in ids}, s1, s2, ws)
    items = [it for b in batches for it in b["items"]]
    order = "".join("1" if it["a_is"] == "s1" else "2" for it in items)
    assert order == "1111211222111111112212112"
    for it in items:
        a, b = it["candidates"]
        want_a = (s1 if it["a_is"] == "s1" else s2)[it["unit_id"]]["institution_name"]
        assert a["institution_name"] == want_a and b["institution_name"] != want_a
    assert wl.build_adjudication(ids, {u: u for u in ids}, s1, s2, ws) == batches


def test_basis_a_and_b_map_back_to_the_passes():
    assert wl.final_basis("A", "s2") == "s2" and wl.final_basis("B", "s2") == "s1"
    assert wl.final_basis("A", "s1") == "s1" and wl.final_basis("B", "s1") == "s2"
    assert wl.final_basis("agree", "s2") == "agree" and wl.final_basis("own", "s1") == "own"


def test_adjudication_batches_cover_every_unit_in_id_order(ws):
    ids = [f"u{i:03d}" for i in range(23)]
    b = wl.adjudication_batches(reversed(ids), ws)
    assert [u for x in b for u in x["unit_ids"]] == ids and len(b) == 3


# --- Running: resume, re-run once, pauses, usage -----------------------------------------


def test_run_is_resumable_and_archives_every_call(tmp_path, ws):
    spec = stage(tmp_path, ws, "s1")
    runner, calls = fake_cli()
    s = wl.run_role(ws, spec, runner=runner, **quiet(limit=1))
    assert s["done"] == 1 and len(calls) == 1
    st = stage_status(spec.stage_dir)
    assert sorted(st.values()) == ["done", "pending"]
    runner2, calls2 = fake_cli()
    wl.run_role(ws, spec, runner=runner2, **quiet())
    assert len(calls2) == 1 and set(stage_status(spec.stage_dir).values()) == {"done"}
    for bid in st:
        stem = spec.stage_dir / "attempts" / f"{bid}.a1"
        for ext in (".stdin.txt", ".stdout.json", ".stderr.txt"):
            assert Path(f"{stem}{ext}").exists()
    answers = wl.load_role_answers(spec.stage_dir)
    assert set(answers) == set(TEXTS)
    assert answers["u01"]["ror_id"] == "0aaaaaa11" and answers["u01"]["country_code"] == "GB"


def test_invalid_output_is_rerun_once_then_failed_and_pauses(tmp_path, ws):
    spec = stage(tmp_path, ws, "s1", ["u01", "u03"])
    runner, calls = fake_cli(["drop", "drop"])
    s = wl.run_role(ws, spec, runner=runner, **quiet())
    assert s["failed"] == 1 and s["paused"] and len(calls) == 2
    runner, calls = fake_cli(["drop", "ok"])
    wl.run_role(ws, spec, runner=runner, **quiet(retry_failed=True))
    assert set(stage_status(spec.stage_dir).values()) == {"done"} and len(calls) == 2
    log = [e for e in wl.read_log(spec.stage_dir) if "batch_id" in e]
    assert [e["status"] for e in log] == ["invalid_output"] * 3 + ["ok"]


def test_usage_limit_pauses_at_once_without_waiting_or_counting_a_failure(tmp_path, ws):
    spec = stage(tmp_path, ws, "s1", ["u01", "u03"])
    runner, calls = fake_cli(["usage"])
    slept = []
    s = wl.run_role(ws, spec, runner=runner, **{**quiet(), "sleep": slept.append})
    assert s["paused"] is True and s.get("failed", 0) == 0
    assert len(calls) == 1 and slept == []  # a usage limit is not waited out as an infra error
    assert set(stage_status(spec.stage_dir).values()) == {"pending"}


def test_a_denied_web_tool_fails_the_output_check(tmp_path, ws):
    spec = stage(tmp_path, ws, "s1", ["u01", "u03"])
    runner, _ = fake_cli(["denied", "denied"])
    s = wl.run_role(ws, spec, runner=runner, **quiet())
    assert s["failed"] == 1
    assert any("tools denied" in " ".join(e.get("errors", [])) for e in wl.read_log(spec.stage_dir))


def test_each_call_records_models_time_usage_and_cost(tmp_path, ws):
    spec = stage(tmp_path, ws, "s1")
    runner, _ = fake_cli()
    wl.run_role(ws, spec, runner=runner, **quiet())
    entry = wl.read_log(spec.stage_dir)[0]
    assert entry["models_used"] == ["claude-haiku-5-5", "claude-opus-5-5"]
    assert entry["duration_ms"] == 120000 and entry["cost_usd"] == 0.61
    assert entry["usage"]["web_search_requests"] == 3 and entry["usage"]["num_turns"] == 9
    assert entry["usage"]["web_search_requests_by_model"] == 3
    assert entry["usage"]["model_usage"]["claude-opus-5-5"]["costUSD"] == 0.6
    summary = wl.usage_summary(spec.stage_dir)
    assert summary["units_answered"] == len(TEXTS) and summary["calls_ok"] == 2
    assert summary["web_search_requests_per_unit"] == round(6 / len(TEXTS), 4)
    assert summary["cost_usd_notional"] == 1.22


def test_each_run_records_its_wall_time_beside_the_call_time(tmp_path, ws):
    """Calls run side by side: the per-unit time for a projection is the wall time, not the
    sum of the calls' durations."""
    spec = stage(tmp_path, ws, "s1")
    ticks = iter([0.0, 0.0, 100.0, 100.0, 200.0, 250.0])
    runner, _ = fake_cli()
    wl.run_role(ws, spec, runner=runner, clock=lambda: next(ticks), **quiet())
    ends = [e for e in wl.read_log(spec.stage_dir) if e.get("event") == "run_end"]
    assert len(ends) == 1 and ends[0]["wall_s"] == 250.0 and ends[0]["ran"] == 2
    s = wl.usage_summary(spec.stage_dir)
    assert s["call_s"] == 200.0 and s["wall_s"] == 250.0 and s["runs"] == 1
    assert s["wall_s_per_unit"] == round(250 / len(TEXTS), 4)
    assert s["call_s_per_unit"] == round(200 / len(TEXTS), 4)


def test_answers_from_calls_without_web_requests_are_found(tmp_path, ws):
    spec = stage(tmp_path, ws, "s1")
    runner, _ = fake_cli(["noweb", "ok"])
    wl.run_role(ws, spec, runner=runner, **quiet())
    no_web = wl.units_without_web_requests(spec.stage_dir)
    first = json.loads(sorted((spec.stage_dir / "labels").glob("*.json"))[0].read_text())
    assert no_web == {r["unit_id"] for r in first["records"]}
    assert wl.usage_summary(spec.stage_dir)["ok_calls_without_web_requests"] == 1
    assert wl.web_requests({}) is None and wl.web_requests({"web_fetch_requests": 0}) == 0


def test_a_changed_command_stops_a_resume(tmp_path, ws):
    spec = stage(tmp_path, ws, "s1")
    runner, _ = fake_cli()
    wl.run_role(ws, spec, runner=runner, **quiet(limit=1))
    spec.command = [*spec.command, "--verbose"]
    with pytest.raises(wl.GuardError):
        wl.run_role(ws, spec, runner=runner, **quiet())


def test_the_model_must_be_the_one_requested(tmp_path, ws):
    spec = stage(tmp_path, ws, "s1", ["u01", "u03"])

    def runner(cmd, stdin, cwd, timeout):
        ids = re.findall(r"^(\d+)\t(.*)$", stdin, re.M)
        out = json.loads(cli_json([{"id": i, **answer(t)} for i, t in ids]))
        out["modelUsage"] = {"claude-sonnet-5-5": {}}
        return 0, json.dumps(out), ""

    s = wl.run_role(ws, spec, runner=runner, **quiet())
    assert s["failed"] == 1
    assert "model mismatch" in " ".join(wl.read_log(spec.stage_dir)[0]["errors"])


# --- Output check -----------------------------------------------------------------------


def good(i="1", **kw):
    return {"id": i, **answer(TEXTS["u01"]), **kw}


@pytest.mark.parametrize(
    "rec, error",
    [
        (good(in_ror=True, ror_id=""), "in_ror is true without a ROR ID"),
        (good(in_ror=False), "a ROR ID with in_ror false"),
        (good(ror_id="ror.org/12345"), "is not a ROR ID"),
        (good(country_code="USA"), "not ISO alpha-2"),
        (good(institution_type="university"), "not a ROR type"),
        (good(evidence_urls=["ror.org/0aaaaaa11"]), "not http(s)"),
        (good(website="www.alpha.ac.uk"), "not an http(s) URL"),
        (good(confidence=1.5), "invalid confidence"),
        (good(identifiable=False), "not identifiable but in ROR"),
        (good(in_ror=False, ror_id="", institution_name=""), "without an institution_name"),
        (good(identifiable="yes"), "not true or false"),
    ],
)
def test_validation_rejects_bad_answers(ws, rec, error):
    records, errors = wl.validate_answers({"answers": [rec]}, ["1"], wl.answer_fields(ws, "s1"))
    assert not records and any(error in e for e in errors), errors


def test_validation_requires_every_id_once_and_normalizes(ws):
    fields = wl.answer_fields(ws, "s1")
    recs, errors = wl.validate_answers({"answers": [good("1"), good("1")]}, ["1", "2"], fields)
    assert (
        not recs and any("duplicate" in e for e in errors) and any("missing" in e for e in errors)
    )
    recs, errors = wl.validate_answers({"answers": [good("3")]}, ["1"], fields)
    assert any("unexpected id" in e for e in errors)
    recs, errors = wl.validate_answers({"answers": [{"id": "1"}]}, ["1"], fields)
    assert any("missing [" in e for e in errors)
    recs, errors = wl.validate_answers({"labels": []}, ["1"], fields)
    assert errors == ["no 'answers' list in the output"]
    recs, errors = wl.validate_answers({"answers": [good("1")]}, ["1"], fields)
    assert not errors and recs[0]["ror_id"] == "0aaaaaa11" and recs[0]["country_code"] == "GB"


def test_validation_of_the_adjudicator_needs_basis_and_reason(ws):
    fields = wl.answer_fields(ws, "adjudicate")
    _, errors = wl.validate_answers({"answers": [good("1")]}, ["1"], fields)
    assert any("missing" in e for e in errors)
    recs, errors = wl.validate_answers(
        {"answers": [good("1", basis="maybe", reason="x")]}, ["1"], fields
    )
    assert any("basis" in e for e in errors)
    recs, errors = wl.validate_answers(
        {"answers": [good("1", basis="own", reason="Own search.")]}, ["1"], fields
    )
    assert not errors and recs[0]["basis"] == "own"


# --- No e-mail address is ever sent ----------------------------------------------------


def test_a_message_with_an_email_address_is_never_rendered():
    items = [{"id": "1", "unit_id": "u1", "text": "Alpha University, London. someone@example.org"}]
    with pytest.raises(wl.GuardError):
        wl.render_search_message(items)
    adj = [{**items[0], "candidates": [{}, {}]}]
    with pytest.raises(wl.GuardError):
        wl.render_adjudication_message(adj)


def test_email_addresses_in_answers_are_dropped_before_the_adjudicator_sees_them(ws):
    rec = good(
        "1",
        evidence_urls=[
            "https://alpha.ac.uk/staff?mail=someone@example.org",
            "https://ror.org/0aaaaaa11",
        ],
        note="Write to someone@example.org",
    )
    recs, errors = wl.validate_answers({"answers": [rec]}, ["1"], wl.answer_fields(ws, "s1"))
    assert not errors and recs[0]["evidence_urls"] == ["https://ror.org/0aaaaaa11"]
    assert recs[0]["note"] == "" and recs[0]["email_scrubbed"] == 2


# --- ROR-ID check against the dump ------------------------------------------------------


def checked(dump, **kw):
    a = {**answer("x"), **kw}
    return wl.check_answer(a, dump, wl.dump_country_codes(dump), wl.ror_hosts(dump))


def test_an_id_not_in_the_dump_is_not_accepted(dump):
    c = checked(
        dump, in_ror=True, ror_id="0zzzzzz99", institution_name="Zeta College", country_code="GB"
    )
    assert c["id_kind"] == "local" and "ror_id_not_in_dump" in c["flags"]
    assert c["institution_id"] == wl.local_id(wl.merge_key("Zeta College", "GB"))
    assert c["answer_ror_id"] == "0zzzzzz99"


def test_an_inactive_record_with_one_successor_follows_it(dump):
    c = checked(
        dump, in_ror=True, ror_id="0bbbbbb22", institution_name="Beta Hospital", country_code="GB"
    )
    assert c["id_kind"] == "ror" and c["institution_id"] == "0cccccc33"
    assert c["institution_name"] == "Gamma Hospital" and "successor_followed" in c["flags"]
    assert c["top_parent_id"] == "0aaaaaa11"  # r3: rolled up only in sensitivity s03


def test_an_inactive_record_with_several_successors_is_kept_and_flagged(dump):
    c = checked(
        dump, in_ror=True, ror_id="0dddddd44", institution_name="Delta Institute", country_code="GB"
    )
    assert c["institution_id"] == "0dddddd44" and "inactive_several_successors" in c["flags"]


def test_ror_answer_takes_the_record_fields_and_flags_a_country_disagreement(dump):
    c = checked(
        dump,
        in_ror=True,
        ror_id="0gggggg77",
        institution_name="Ohio Clinic",
        country_code="GB",
        city="Leeds",
        website="https://example.org",
    )
    assert c["country_code"] == "US" and c["city"] == "Columbus"
    assert c["website"] == "https://ohioclinic.org" and c["answer_website"] == "https://example.org"
    assert c["answer_country_code"] == "GB" and c["answer_city"] == "Leeds"
    assert "country_differs_from_ror" in c["flags"]
    g = checked(dump, in_ror=True, ror_id="0cccccc33", institution_name="Gamma", country_code="GB")
    assert g["parent_ror_id"] == "0aaaaaa11" and g["parent_name"] == "Alpha University"


def test_uk_is_the_united_kingdom(dump):
    c = checked(dump, institution_name="Leeds Diabetes Centre", country_code="UK")
    assert c["country_code"] == "GB" and "country_code_alias" in c["flags"]
    assert c["local_key"].endswith("|GB") and c["answer_country_code"] == "UK"


def test_a_parent_id_not_in_the_dump_is_dropped(dump):
    c = checked(
        dump, institution_name="Leeds Diabetes Centre", country_code="GB", parent_ror_id="0zzzzzz99"
    )
    assert c["parent_ror_id"] == "" and "parent_ror_id_not_in_dump" in c["flags"]
    c = checked(
        dump, institution_name="Alpha Teaching Unit", country_code="GB", parent_ror_id="0bbbbbb22"
    )
    assert c["parent_ror_id"] == "0cccccc33"


def test_a_local_website_on_a_ror_host_is_flagged(dump):
    c = checked(
        dump,
        institution_name="Alpha Diabetes Unit",
        country_code="GB",
        website="https://alpha.ac.uk/diabetes",
    )
    assert "website_host_in_ror" in c["flags"] and c["ror_same_host"] == "0aaaaaa11"


def test_not_identifiable_has_no_institution(dump):
    c = checked(dump, identifiable=False, in_ror=False, ror_id="")
    assert c["id_kind"] == "none" and c["institution_id"] is None
    assert c["flags"] == ["not_identifiable"]


def test_load_dump_reads_the_json_member(tmp_path):
    d = wl.load_dump(write_dump(tmp_path / "d.zip"))
    assert set(d) == {ror.short_id(r["id"]) for r in DUMP_RECORDS}
    assert wl.dump_country_codes(d) == {"GB", "US"}


def test_a_local_top_parent_rolls_up_a_school_but_not_a_hospital_into_a_university(dump):
    lid = "LOC-0000000001"
    assert wl.local_top_parent(lid, "education", "0cccccc33", dump)[0] == "0aaaaaa11"
    top, rule, flags = wl.local_top_parent(lid, "healthcare", "0aaaaaa11", dump)
    assert top == lid and flags == ["parent_not_rolled_up"] and "not rolled up" in rule
    assert wl.local_top_parent(lid, "healthcare", "0hhhhhh88", dump)[0] == "0hhhhhh88"
    assert wl.local_top_parent(lid, "healthcare", "", dump) == (lid, "own id", [])


# --- Searcher agreement -----------------------------------------------------------------


def test_searcher_agreement_maps_uk_and_follows_successors(dump):
    base = {"identifiable": True, "in_ror": False, "ror_id": ""}
    s1 = {
        "u1": {**base, "institution_name": "Leeds Diabetes Centre", "country_code": "UK"},
        "u2": {**base, "in_ror": True, "ror_id": "0bbbbbb22", "institution_name": "Beta"},
    }
    s2 = {
        "u1": {**base, "institution_name": "Leeds Diabetes Centre", "country_code": "GB"},
        "u2": {**base, "in_ror": True, "ror_id": "0cccccc33", "institution_name": "Gamma"},
    }
    without_dump = wl.searcher_agreement(s1, s2)
    assert without_dump["same_answer"] == 1 and without_dump["same_answer_raw"] == 0
    with_dump = wl.searcher_agreement(s1, s2, dump)
    assert with_dump["same_answer"] == 2 and with_dump["same_answer_raw"] == 0
    assert with_dump["both_ror_same_id"] == 1


# --- Local IDs and merges ---------------------------------------------------------------


def test_local_id_is_stable_and_ignores_case_accents_and_punctuation():
    assert wl.local_id(wl.merge_key("The Royal Hospital, Ltd.", "gb")) == "LOC-1016dd2b45"
    assert wl.local_id(wl.merge_key("royal hospital ltd", "GB")) == "LOC-1016dd2b45"
    assert wl.merge_key("Hôpital Saint-Éloi", "FR") == wl.merge_key("hopital saint eloi", "fr")
    assert wl.local_id(wl.merge_key("Royal Hospital", "GB")) != wl.local_id(
        wl.merge_key("Royal Hospital", "IE")
    )
    expected = "LOC-" + hashlib.sha256(b"royal hospital ltd|GB").hexdigest()[:10]
    assert wl.LOCAL_ID.match(expected) and expected == "LOC-1016dd2b45"


def cand_rows(specs):
    """Rows of local answers: (unit, name, country, website[, city[, type[, parent]]])."""
    rows = []
    for spec in specs:
        uid, name, cc, site, *rest = spec
        city = rest[0] if len(rest) > 0 else "Leeds"
        types = rest[1] if len(rest) > 1 else "healthcare"
        parent = rest[2] if len(rest) > 2 else ""
        key = wl.merge_key(name, cc)
        rows.append(
            {
                "unit_id": uid,
                "institution_id": wl.local_id(key),
                "local_key": key,
                "institution_name": name,
                "country_code": cc,
                "city": city,
                "types": types,
                "parent_name": "",
                "parent_ror_id": parent,
                "website": site,
                "website_host": wl.website_host(site),
                "evidence_urls": [site] if site else [],
            }
        )
    return pd.DataFrame(rows)


def test_entries_on_their_own_homepage_in_one_city_merge_and_are_listed():
    c = cand_rows(
        [
            ("u1", "Leeds Diabetes Centre", "GB", "https://www.ldc.org.uk/"),
            ("u2", "Leeds Centre for Diabetes", "GB", "http://ldc.org.uk"),
            ("u3", "Leeds Centre for Diabetes", "GB", ""),
            ("u4", "Lyon Diabetes Centre", "FR", "https://ldc.org.uk/"),  # other country
            ("u5", "Clinic One", "GB", "https://www.facebook.com/x"),  # generic host
            ("u6", "Clinic Two", "GB", "https://facebook.com/y"),
        ]
    )
    pubs = {"u1": {"p1"}, "u2": {"p2", "p3"}, "u3": {"p3"}, "u4": {"p4"}}
    b = wl.build_registry(c, pubs)
    reg, umap, merges = b.registry, b.unit_map, b.merges
    assert umap["u1"] == umap["u2"] == umap["u3"]
    assert umap["u4"] != umap["u1"] and umap["u5"] != umap["u6"]
    head = reg.set_index("local_id").loc[umap["u1"]]
    assert head["institution_name"] == "Leeds Centre for Diabetes"  # most publications
    assert head["n_units"] == 3 and head["n_pubs"] == 3
    # the ID is that of the member with the smallest merge key, whatever the publications
    keys = sorted(
        wl.merge_key(n, "GB") for n in ("Leeds Diabetes Centre", "Leeds Centre for Diabetes")
    )
    assert umap["u1"] == wl.local_id(keys[0])
    assert head["merged_from"] == wl.local_id(keys[1])
    assert len(merges) == 1 and "same website host ldc.org.uk in GB" in merges[0]["reason"]
    assert not b.pairs  # facebook pages differ: no pair
    assert list(reg.columns) == wl.REGISTRY_COLUMNS
    b2 = wl.build_registry(c.iloc[::-1].reset_index(drop=True), pubs)
    assert b2.unit_map == umap and b2.registry.equals(reg)  # stable, whatever the order


def test_a_merged_id_does_not_depend_on_publication_counts():
    c = cand_rows(
        [
            ("u1", "Leeds Diabetes Centre", "GB", "https://www.ldc.org.uk/"),
            ("u2", "Leeds Centre for Diabetes", "GB", "https://ldc.org.uk/"),
        ]
    )
    a = wl.build_registry(c, {"u1": {"p1", "p2"}, "u2": {"p3"}}).unit_map
    b = wl.build_registry(c, {"u1": {"p1"}, "u2": {"p2", "p3", "p4"}}).unit_map
    assert a == b


def test_two_hospitals_on_one_government_portal_are_not_merged():
    """The fault: two federal university hospitals on gov.br (Teresina, Porto Alegre) and two
    Saudi hospitals on moh.gov.sa took one local ID from the host alone."""
    c = cand_rows(
        [
            (
                "u1",
                "Hospital Universitario da UFPI",
                "BR",
                "https://www.gov.br/ebserh/pt-br/hospitais-universitarios/regiao-nordeste/hu-ufpi",
                "Teresina",
            ),
            (
                "u2",
                "Hospital de Clinicas de Porto Alegre",
                "BR",
                "https://www.gov.br/ebserh/pt-br/hospitais-universitarios/regiao-sul/hc-ufrgs",
                "Porto Alegre",
            ),
            (
                "u3",
                "Al-Rawdah General Hospital",
                "SA",
                "https://www.moh.gov.sa/en/Hospitals/Dammam/Pages/rawdah.aspx",
                "Dammam",
            ),
            (
                "u4",
                "King Fahd Hospital Hofuf",
                "SA",
                "https://www.moh.gov.sa/en/Hospitals/Hofuf/Pages/kfh.aspx",
                "Hofuf",
            ),
            ("u5", "King Fahd Hospital", "SA", "https://www.moh.gov.sa/", "Hofuf"),
        ]
    )
    b = wl.build_registry(c, {})
    assert len(set(b.unit_map.values())) == 5 and not b.merges
    pairs = {(p["a"]["institution_name"], p["b"]["institution_name"]) for p in b.pairs}
    # only the two in one city on the shared host go to the Opus check
    assert {frozenset(x) for x in pairs} == {
        frozenset({"King Fahd Hospital Hofuf", "King Fahd Hospital"})
    }


def test_two_clinics_on_a_ror_records_host_are_paired_not_merged():
    c = cand_rows(
        [
            ("u1", "Alpha Eye Clinic", "GB", "https://www.alpha.ac.uk/", "London"),
            ("u2", "Alpha Dental Hospital", "GB", "https://alpha.ac.uk/", "London"),
        ]
    )
    b = wl.build_registry(c, {}, ror_host_set={"alpha.ac.uk"})
    assert b.unit_map["u1"] != b.unit_map["u2"] and not b.merges
    assert len(b.pairs) == 1 and b.pairs[0]["why"] == [
        "same website host alpha.ac.uk (shared host)"
    ]
    merged = wl.build_registry(c, {})  # the same host without a ROR record is the entries' own
    assert merged.unit_map["u1"] == merged.unit_map["u2"]


def test_branches_of_a_hospital_group_in_two_cities_are_paired_not_merged():
    c = cand_rows(
        [
            ("u1", "Apollo Hospitals Chennai", "IN", "https://www.apollohospitals.com/", "Chennai"),
            ("u2", "Apollo Hospital Hyderabad", "IN", "https://apollohospitals.com", "Hyderabad"),
            ("u3", "Apollo Hospitals Chennai", "IN", "", "Chennai"),
        ]
    )
    b = wl.build_registry(c, {})
    assert b.unit_map["u1"] == b.unit_map["u3"] != b.unit_map["u2"] and not b.merges
    assert len(b.pairs) == 1 and "own host" in b.pairs[0]["why"][0]
    # branch pages in two known cities: two hospitals, no pair; a city missing: a pair
    c = cand_rows(
        [
            ("u1", "Apollo Chennai", "IN", "https://apollohospitals.com/chennai", "Chennai"),
            ("u2", "Apollo Kolkata", "IN", "https://apollohospitals.com/kolkata", "Kolkata"),
            ("u3", "Apollo Main", "IN", "https://apollohospitals.com/about", ""),
        ]
    )
    b = wl.build_registry(c, {})
    assert len(set(b.unit_map.values())) == 3 and not b.merges
    got = {frozenset((p["a"]["institution_name"], p["b"]["institution_name"])) for p in b.pairs}
    assert got == {
        frozenset({"Apollo Chennai", "Apollo Main"}),
        frozenset({"Apollo Kolkata", "Apollo Main"}),
    }


def test_hosts_are_classed_generic_shared_or_own():
    assert wl.host_kind("en.wikipedia.org") == "generic"
    assert wl.host_kind("pubmed.ncbi.nlm.nih.gov") == "generic"
    assert wl.host_kind("nhs.uk") == "generic" and wl.host_kind("leedsth.nhs.uk") == "own"
    assert wl.host_kind("gov.br") == "shared" and wl.host_kind("moh.gov.sa") == "shared"
    assert wl.host_kind("hse.ie") == "shared"
    assert wl.host_kind("eye.alpha.ac.uk", {"alpha.ac.uk"}) == "shared"
    assert wl.host_kind("apollohospitals.com") == "own"
    assert wl.is_homepage("https://www.x.org/") and wl.is_homepage("https://x.org/en/")
    assert not wl.is_homepage("https://x.org/about") and not wl.is_homepage("https://x.org/?id=3")


def test_registry_fields_are_the_configs(cfg):
    c = cand_rows([("u1", "Leeds Diabetes Centre", "GB", "")])
    assert list(wl.build_registry(c, {}).registry.columns) == cfg["local_registry"]["fields"]


def test_name_merges_from_the_opus_check_are_applied_with_their_reason():
    c = cand_rows(
        [
            ("u1", "Saint Mary Hospital", "GB", "https://smh.org.uk"),
            ("u2", "St Mary Hospital", "GB", "https://stmary.nhs.uk"),
        ]
    )
    a, b = c["institution_id"]
    built = wl.build_registry(c, {}, [(a, b, "same hospital, two spellings")])
    assert built.unit_map["u1"] == built.unit_map["u2"]
    assert built.merges[0]["reason"] == "Opus merge check: same hospital, two spellings"
    assert len(built.pairs) == 1 and built.pairs[0]["why"] == ["similar names"]
    with pytest.raises(wl.GuardError):
        wl.build_registry(c, {}, [(a, "LOC-0000000000", "x")])


def test_a_collision_of_local_ids_stops_the_step():
    c = cand_rows([("u1", "Alpha", "GB", ""), ("u2", "Beta", "FR", "")])
    c["institution_id"] = "LOC-0000000000"
    with pytest.raises(wl.GuardError, match="merge keys"):
        wl.build_registry(c, {})


def test_near_duplicate_names_are_paired_within_a_country_only():
    def e(lid, name, cc, city=""):
        return {
            "local_id": lid,
            "institution_name": name,
            "country_code": cc,
            "city": city,
            "parent_name": "",
            "website": "",
            "units": ["u"],
        }

    entries = [
        e("LOC-a", "Saint Mary Hospital", "GB", "Leeds"),
        e("LOC-b", "St Mary Hospital", "GB", "Leeds"),
        e("LOC-c", "St Mary Hospital", "IE", "Cork"),
        e("LOC-d", "Second Xiangya Hospital", "CN"),
        e("LOC-e", "Third Xiangya Hospital", "CN"),
        e("LOC-f", "University of Lagos Teaching Hospital", "NG"),
        e("LOC-g", "Lagos University Teaching Hospital", "NG"),
    ]
    pairs = wl.near_duplicate_pairs(entries)
    got = {(p["a"]["local_id"], p["b"]["local_id"]) for p in pairs}
    assert got == {("LOC-a", "LOC-b"), ("LOC-f", "LOC-g")}
    assert [p["pair_id"] for p in pairs] == ["p0001", "p0002"]


def test_website_host_drops_www_and_port():
    assert wl.website_host("https://WWW.Alpha.ac.uk:443/x") == "alpha.ac.uk"
    assert wl.website_host("alpha.ac.uk") == "alpha.ac.uk"
    assert wl.website_host("") == ""
    assert wl.page_key("https://www.x.org/a/") == wl.page_key("http://x.org/a")


# --- Finalize ---------------------------------------------------------------------------


def adj(name, cc="GB", **kw):
    a = {
        "identifiable": True,
        "in_ror": False,
        "ror_id": "",
        "institution_name": name,
        "country_code": cc,
        "city": "Leeds",
        "institution_type": "healthcare",
        "parent_name": "",
        "parent_ror_id": "",
        "website": "",
        "evidence_urls": ["https://example.org/a"],
        "confidence": 0.8,
        "note": "",
        "basis": "agree",
        "reason": "r",
    }
    return {**a, **kw}


def finalize(dump, answers, a_is=None, **kw):
    units = pd.DataFrame(
        {"unit_id": list(answers), "unit_text": [f"text {u}" for u in answers], "sent": True}
    )
    a_is = a_is or {u: "s1" for u in answers}
    return wl.finalize_answers(units, answers, answers, answers, dump, {}, a_is, **kw)


def test_every_unit_of_a_local_id_carries_the_same_fields(dump):
    """The fault: two units of 'Leeds Diabetes Centre' kept their own city, type and parent, so
    one LOC ID had two top parents and two types."""
    answers = {
        "u1": adj("Leeds Diabetes Centre", parent_ror_id="0hhhhhh88", parent_name="LHS"),
        "u2": adj("Leeds Diabetes Centre", city="Bradford", institution_type="nonprofit"),
        "u3": adj("Leeds Diabetes Centre", parent_ror_id="0hhhhhh88", parent_name="LHS"),
    }
    df = finalize(dump, answers).answers.set_index("unit_id")
    assert df["institution_id"].nunique() == 1
    for col in wl.INSTITUTION_LEVEL:
        assert df[col].astype(str).nunique() == 1, col
    assert df.loc["u2", "city"] == "Leeds" and df.loc["u2", "answer_city"] == "Bradford"
    assert df.loc["u2", "types"] == "healthcare" and df.loc["u2", "answer_type"] == "nonprofit"
    assert set(df["top_parent_id"]) == {"0hhhhhh88"}


def test_merged_local_units_carry_the_registry_fields(dump):
    answers = {
        "u1": adj("Leeds Diabetes Centre", website="https://ldc.org.uk/", city="Leeds"),
        "u2": adj("Leeds Centre for Diabetes", website="https://www.ldc.org.uk", city="Leeds"),
    }
    df = finalize(dump, answers).answers.set_index("unit_id")
    assert df["institution_id"].nunique() == 1
    assert df["institution_name"].nunique() == 1 and "local_id_merged" in "|".join(df["flags"])
    assert set(df["answer_name"]) == {"Leeds Diabetes Centre", "Leeds Centre for Diabetes"}


def test_a_local_hospital_is_not_rolled_up_into_its_university(dump):
    answers = {"u1": adj("Alpha Eye Hospital", parent_ror_id="0aaaaaa11")}
    row = finalize(dump, answers).answers.iloc[0]
    assert row["top_parent_id"] == row["institution_id"]
    assert "parent_not_rolled_up" in row["flags"]
    school = {
        "u1": adj("Alpha Nursing School", institution_type="education", parent_ror_id="0aaaaaa11")
    }
    assert finalize(dump, school).answers.iloc[0]["top_parent_id"] == "0aaaaaa11"


def test_finalize_maps_the_adjudicators_a_and_b_back_to_the_passes(dump):
    answers = {"u1": adj("X Clinic", basis="A"), "u2": adj("Y Clinic", basis="B")}
    df = finalize(dump, answers, a_is={"u1": "s2", "u2": "s2"}).answers.set_index("unit_id")
    assert df.loc["u1", "basis"] == "s2" and df.loc["u2", "basis"] == "s1"
    assert set(df["adjudicator_a"]) == {"s2"}
    with pytest.raises(wl.GuardError, match="A/B order"):
        finalize(dump, answers, a_is={"u1": "s1"})


def test_finalize_stops_when_a_sent_unit_has_no_answer(dump):
    units = pd.DataFrame({"unit_id": ["u1", "u2"], "unit_text": ["a", "b"], "sent": True})
    with pytest.raises(wl.GuardError, match="no adjudicated answer"):
        wl.finalize_answers(units, {"u1": adj("X")}, {}, {}, dump, {}, {"u1": "s1", "u2": "s1"})


def test_finalize_flags_answers_without_evidence_or_web_requests(dump):
    answers = {"u1": adj("X Clinic", evidence_urls=[]), "u2": adj("Y Clinic")}
    df = finalize(dump, answers, no_web={"s2": {"u2"}}).answers.set_index("unit_id")
    assert "no_evidence_url" in df.loc["u1", "flags"]
    assert "no_web_requests_s2" in df.loc["u2", "flags"]
    assert "no_evidence_url" not in df.loc["u2", "flags"]


def test_finalize_stops_when_one_id_would_carry_two_sets_of_fields(dump, monkeypatch):
    """The backstop behind the harmonization: any institution-level column that differs within
    one ID stops finalize (here two units of one ROR record are given two names)."""
    real, calls = wl.record_view, []

    def varying(rid, d):
        calls.append(rid)
        return {**real(rid, d), "institution_name": f"name {len(calls)}"}

    monkeypatch.setattr(wl, "record_view", varying)
    answers = {u: adj("Phi", in_ror=True, ror_id="0ffffff66") for u in ("u1", "u2")}
    with pytest.raises(wl.GuardError, match="carry different fields"):
        finalize(dump, answers)


def test_finalize_columns_and_ror_rows_take_the_dump(dump):
    answers = {"u1": adj("Gamma", in_ror=True, ror_id="0bbbbbb22", country_code="UK")}
    df = finalize(dump, answers).answers
    assert list(df.columns) == wl.ANSWER_COLUMNS
    r = df.iloc[0]
    assert r["institution_id"] == "0cccccc33" and r["website"] == "https://gamma.nhs.uk"
    assert r["country_code"] == "GB" and r["answer_ror_id"] == "0bbbbbb22"


# --- Assemble ---------------------------------------------------------------------------


def match_row(uid, status="unresolved", source="", rid="", name="", top=""):
    r = ror.blank_row(uid)
    r.update(
        status=status,
        source=source,
        ror_id=rid,
        ror_name=name,
        country_code="GB",
        city="London",
        types="education",
        top_parent_id=top or rid,
        successor_rule="active" if rid else "",
        top_parent_rule="self" if rid else "",
    )
    return r


def web_row(uid, iid, kind, name="", flags="", top=None):
    return {
        "unit_id": uid,
        "institution_id": iid,
        "id_kind": kind,
        "institution_name": name,
        "country_code": "GB" if iid else "",
        "city": "",
        "types": "",
        "top_parent_id": top if top is not None else iid,
        "flags": flags,
    }


def test_assemble_precedence_direct_first_second_web():
    first = pd.DataFrame(
        [
            match_row("a", "matched", "direct_ror_id", "0aaaaaa11", "Alpha University"),
            match_row("b", "matched", "affiliation", "0cccccc33", "Gamma Hospital", "0aaaaaa11"),
            match_row("c"),
            match_row("d"),
            match_row("e"),
            match_row("f"),
            match_row("g"),
        ]
    )
    second = pd.DataFrame(
        [
            match_row("a", "matched", "segment", "0gggggg77", "Ohio Clinic"),
            match_row("c", "matched", "segment", "0eeeeee55", "Epsilon Institute"),
            match_row("d", "unresolved"),
            match_row("g", "matched", "segment", "0ffffff66", "Phi Institute"),
        ]
    )
    lid = wl.local_id(wl.merge_key("Leeds Diabetes Centre", "GB"))
    web = pd.DataFrame(
        [
            web_row("a", "0ffffff66", "ror", "Phi"),
            web_row("b", lid, "local", "Leeds Diabetes Centre"),
            web_row("d", lid, "local", "Leeds Diabetes Centre", "country_code_alias"),
            web_row("e", None, "none", flags="not_identifiable", top=None),
            web_row("f", None, "none", flags="not_identifiable", top=None),
            web_row("g", "0eeeeee55", "ror", "Epsilon Institute"),
        ]
    )
    keys = {u: f"key {u}" for u in "abcdefg"}
    t = wl.assemble(first, second, web, keys).set_index("unit_id")
    assert list(t.reset_index().columns) == wl.UNIT_INSTITUTION_COLUMNS
    assert t.loc["a", "route"] == "direct_id" and t.loc["a", "institution_id"] == "0aaaaaa11"
    assert (
        "second_pass_ignored" in t.loc["a", "flags"] and "web_answer_ignored" in t.loc["a", "flags"]
    )
    assert t.loc["b", "route"] == "first_round" and t.loc["b", "top_parent_id"] == "0aaaaaa11"
    assert t.loc["c", "route"] == "second_pass" and t.loc["c", "institution_id"] == "0eeeeee55"
    # the second pass wins over a web answer
    assert t.loc["g", "route"] == "second_pass" and t.loc["g", "institution_id"] == "0ffffff66"
    assert t.loc["g", "flags"] == "web_answer_ignored"
    assert t.loc["d", "route"] == "web_search" and t.loc["d", "id_kind"] == "local"
    assert t.loc["d", "institution_id"] == lid and t.loc["d", "flags"] == "country_code_alias"
    assert t.loc["e", "route"] == "unmatched" and t.loc["e", "institution_id"] is None
    assert t.loc["e", "institution_name"] == "key e" and t.loc["e", "flags"] == "not_identifiable"
    assert t.loc["f", "id_kind"] == "none"


def test_assemble_refuses_a_leftover_without_a_web_answer_unless_listed():
    """The fault: a unit left out of the web-search input became unmatched unnoticed."""
    first = pd.DataFrame([match_row("a"), match_row("b")])
    web = pd.DataFrame([web_row("a", None, "none", flags="not_identifiable", top=None)])
    with pytest.raises(wl.GuardError, match="no web answer"):
        wl.assemble(first, wl.empty_matches(), web, {"b": "key b"})
    t = wl.assemble(first, wl.empty_matches(), web, {"b": "key b"}, not_searched=["b"])
    t = t.set_index("unit_id")
    assert t.loc["b", "route"] == "unmatched" and t.loc["b", "flags"] == "not_searched"
    assert t.loc["b", "institution_name"] == "key b"
    with pytest.raises(wl.GuardError, match="have web answers"):
        wl.assemble(first, wl.empty_matches(), web, {}, not_searched=["a", "b"])


def test_assemble_refuses_units_outside_the_first_round_and_bad_ids():
    first = pd.DataFrame([match_row("a")])
    web = pd.DataFrame([web_row("z", None, "none", top=None)])
    with pytest.raises(wl.GuardError, match="not in the first round"):
        wl.assemble(first, wl.empty_matches(), web, {})
    web = pd.DataFrame([web_row("a", "LOC-xyz", "local")])
    with pytest.raises(wl.GuardError, match="does not fit"):
        wl.assemble(first, wl.empty_matches(), web, {})


def test_assemble_refuses_a_unit_twice_and_a_local_id_with_two_names():
    first = pd.DataFrame([match_row("a"), match_row("a")])
    with pytest.raises(wl.GuardError, match="twice"):
        wl.assemble(first, wl.empty_matches(), pd.DataFrame([web_row("a", None, "none")]), {})
    lid = "LOC-0123456789"
    first = pd.DataFrame([match_row("a"), match_row("b")])
    web = pd.DataFrame([web_row("a", lid, "local", "One"), web_row("b", lid, "local", "Two")])
    with pytest.raises(wl.GuardError, match="different fields"):
        wl.assemble(first, wl.empty_matches(), web, {})


# --- The human check --------------------------------------------------------------------


def frame(n=80, unsent_every=4):
    answers = pd.DataFrame(
        {
            "unit_id": [f"u{i:03d}" for i in range(n)],
            "sent": [i % unsent_every != 0 for i in range(n)],
        }
    )
    for c in wl.ANSWER_COLUMNS:
        if c not in answers:
            answers[c] = ""
    return answers


def test_human_check_draw_is_the_seeds_draw_of_sent_units_only():
    """Golden: the 50 drawn for seed 20261226 from a fixed frame of 60 sent and 20 unsent."""
    answers = frame()
    a = wl.draw_human_check(answers, 50, 20261226)
    assert a["unit_id"].tolist()[:10] == [
        "u017",
        "u002",
        "u029",
        "u013",
        "u053",
        "u059",
        "u066",
        "u069",
        "u034",
        "u043",
    ]
    digest = hashlib.sha256("\n".join(a["unit_id"]).encode()).hexdigest()
    assert digest == "0d1b73800a310a8928055b41d7b71e3e493855d53e276539224f5b0415a14846"
    unsent = set(answers.loc[~answers["sent"], "unit_id"])
    assert not set(a["unit_id"]) & unsent and a["unit_id"].is_unique and len(a) == 50
    b = wl.draw_human_check(answers.sample(frac=1, random_state=3), 50, 20261226)
    assert a.equals(b)
    assert list(a.columns[-4:]) == [
        "correct_yes_no",
        "error_kind",
        "right_institution",
        "reviewer_note",
    ]
    with pytest.raises(wl.GuardError):
        wl.draw_human_check(frame(n=64), 50, 1)  # 48 sent


# --- The script, end to end (scratch mode, fake runner, small dump) ----------------------


@pytest.fixture
def script(tmp_path, monkeypatch):
    mod = load("l3c_websearch")
    units = pd.DataFrame(
        {
            "unit_id": [*TEXTS, "u13"],
            "unit_text": [*TEXTS.values(), "Alpha University, London. someone@example.org"],
        }
    )
    units["unit_key"] = units["unit_text"].str.lower()
    units["n_pubs"] = 1
    units["n_strings"] = 1
    upath = tmp_path / "units.parquet"
    units.to_parquet(upath, index=False)
    occ = pd.DataFrame({"unit_id": units["unit_id"], "pmid": [f"p{i}" for i in range(len(units))]})
    opath = tmp_path / "occ.parquet"
    occ.to_parquet(opath, index=False)
    ror_dir = tmp_path / "ror"
    ror_dir.mkdir()
    (ror_dir / "pilot_units.txt").write_text("\n".join(units["unit_id"]) + "\n")
    zpath = write_dump(tmp_path / "dump.zip")
    # The first round's table and its manifest, as l3_ror.py writes them.
    first = pd.DataFrame([match_row(u) for u in [*TEXTS, "u13"]])
    first.loc[first["unit_id"] == "u07", ["status", "source", "ror_id", "ror_name"]] = [
        "matched",
        "affiliation",
        "0cccccc33",
        "Gamma Hospital",
    ]
    first.to_parquet(ror_dir / "matches_pilot.parquet", index=False)
    l3 = tmp_path / "l3_ror"
    l3.mkdir()
    (l3 / "match_pilot_manifest.json").write_text(
        json.dumps({"set": "pilot", "matches_sha256": mod.sha(ror_dir / "matches_pilot.parquet")})
    )
    # The second pass's table and a manifest recording its sha256.
    second = tmp_path / "second.parquet"
    wl.empty_matches().to_parquet(second, index=False)
    (tmp_path / "second_manifest.json").write_text(
        json.dumps({"set": "pilot", "outputs": {"matches": mod.sha(second)}})
    )
    monkeypatch.setattr(mod, "DECIDED_CONFIG", CONFIG)
    monkeypatch.setattr(mod, "UNITS", upath)
    monkeypatch.setattr(mod, "OCCURRENCES", opath)
    monkeypatch.setattr(mod, "ROR_DIR", ror_dir)
    monkeypatch.setattr(mod, "PILOT_IDS", ror_dir / "pilot_units.txt")
    monkeypatch.setattr(mod, "L3_RECORDS", l3)
    monkeypatch.setattr(mod, "RECORDS", tmp_path / "records_prod")
    monkeypatch.setattr(mod, "dump_path", lambda: (zpath, mod.md5(zpath)))
    monkeypatch.setenv("CLAUDE_BIN", str(tmp_path / "no-claude-here"))
    (tmp_path / "ids.txt").write_text("\n".join(units["unit_id"]) + "\n")
    return mod


def runs(script, out):
    return lambda *a: script.main([*a, "--set", "pilot", "--out", str(out)])


def run_all_roles(script, tmp_path, out):
    run = runs(script, out)
    run("prepare", "--input", str(tmp_path / "ids.txt"))
    runner, calls = fake_cli()
    script.RUNNER = runner
    for role in wl.ROLES:
        run("run", "--role", role, "--skip-auth-check")
    return run, calls


def assemble_args(tmp_path):
    return [
        "--second",
        str(tmp_path / "second.parquet"),
        "--second-manifest",
        str(tmp_path / "second_manifest.json"),
    ]


def test_script_end_to_end_in_scratch_mode(tmp_path, script, capsys):
    out = tmp_path / "out"
    run = runs(script, out)
    run("prepare", "--input", str(tmp_path / "ids.txt"))
    base = out / "websearch_pilot"
    m = json.loads((out / "records" / "prepare_pilot_manifest.json").read_text())
    assert m["units_not_sent_email"] == ["u13"] and m["units_sent"] == 12
    assert m["batches"] == {"s1": 2, "s2": 2}
    assert set(m["prepared_files_sha256"]) >= {"units.parquet", "s1/batches/s1b0001.json"}
    for f in base.rglob("batches/*.json"):
        assert "u13" not in f.read_text() and not ror.has_email(f.read_text())
    runner, calls = fake_cli()
    script.RUNNER = runner
    run("run", "--role", "s1", "--dry-run")
    assert (base / "dry_run" / "s1_command.sh").read_text().startswith("cd ")
    assert not calls
    with pytest.raises(SystemExit):
        run("run", "--role", "adjudicate", "--skip-auth-check")  # s1 and s2 not done
    run("run", "--role", "s1", "--skip-auth-check")
    run("run", "--role", "s2", "--skip-auth-check")
    run("run", "--role", "adjudicate", "--skip-auth-check")
    assert sum(c["adjudicate"] for c in calls) == 2
    assert all(not ror.has_email(c["stdin"]) for c in calls)
    adj_msgs = [c["stdin"] for c in calls if c["adjudicate"]]
    assert all("A: {" in m and "B: {" in m for m in adj_msgs)
    inputs = json.loads((base / "adjudicate" / "inputs.json").read_text())
    assert inputs["swap_seed"] == 20261226 and sum(inputs["a_is"].values()) == 12
    capsys.readouterr()
    run("status")
    status = json.loads(capsys.readouterr().out)
    assert status["prepared_files_unchanged"] is True
    assert status["s1"]["batches"] == {"done": 2, "failed": 0, "pending": 0}
    assert status["adjudicate"]["usage"]["units_answered"] == 12
    assert status["s1"]["usage"]["runs"] == 1 and "wall_s" in status["s1"]["usage"]
    assert status["searcher_agreement"]["same_answer_share"] == 1.0
    # finalize: near-duplicate names (Saint Mary / St Mary) go to the merge check first
    run("finalize")
    items_path = out / "local_merge_items_pilot.json"
    items = json.loads(items_path.read_text())
    names = {
        frozenset((p["a"]["institution_name"], p["b"]["institution_name"])) for p in items["pairs"]
    }
    assert frozenset({"Saint Mary Hospital", "St Mary Hospital"}) in names
    assert not (out / "websearch_answers_pilot.parquet").exists()
    im = json.loads((out / "records" / "merge_items_pilot_manifest.json").read_text())
    assert "versions" in im and "websearch_l3.py" in im["modules_sha256"]
    decisions = {
        "items_sha256": script.sha(items_path),
        "decisions": [
            {
                "pair_id": p["pair_id"],
                "same": "Mary" in p["a"]["institution_name"],
                "reason": "two spellings of one hospital"
                if "Mary" in p["a"]["institution_name"]
                else "different clinics",
            }
            for p in items["pairs"]
        ],
    }
    dpath = tmp_path / "decisions.json"
    dpath.write_text(json.dumps(decisions))
    run("finalize", "--name-merges", str(dpath))
    ans = pd.read_parquet(out / "websearch_answers_pilot.parquet").set_index("unit_id")
    assert list(ans.reset_index().columns) == wl.ANSWER_COLUMNS
    assert ans.loc["u01", "id_kind"] == "ror" and ans.loc["u01", "institution_id"] == "0aaaaaa11"
    assert ans.loc["u02", "id_kind"] == "none" and "not_identifiable" in ans.loc["u02", "flags"]
    assert ans.loc["u13", "flags"] == "not_sent_email" and not ans.loc["u13", "sent"]
    assert ans.loc["u04", "institution_id"] == ans.loc["u05", "institution_id"]
    assert ans.loc["u04", "institution_name"] == ans.loc["u05", "institution_name"]
    assert ans.loc["u03", "country_code"] == "GB"
    assert ans.loc["u03", "top_parent_id"] == ans.loc["u03", "institution_id"]
    assert set(ans.loc[ans["sent"], "adjudicator_a"]) <= {"s1", "s2"}
    reg = pd.read_parquet(out / "local_registry_pilot.parquet")
    assert reg["local_id"].str.match(wl.LOCAL_ID.pattern).all()
    fm = json.loads((out / "records" / "finalize_pilot_manifest.json").read_text())
    assert fm["name_check"]["mode"] == "opus_decisions" and fm["counts"]["merges"] >= 1
    assert fm["usage"]["s1"]["units_answered"] == 12
    assert fm["searcher_agreement"]["normalized"] == "country alias, rule r4"
    # assemble: precedence over the first-round table, every input checked
    tampered = tmp_path / "tampered.parquet"
    pd.read_parquet(out / "websearch_answers_pilot.parquet").head(3).to_parquet(tampered)
    with pytest.raises(SystemExit, match="is not the answers table"):
        run("assemble", *assemble_args(tmp_path), "--web", str(tampered))
    run("assemble", *assemble_args(tmp_path))
    ui = pd.read_parquet(out / "unit_institution_pilot.parquet").set_index("unit_id")
    assert ui.loc["u07", "route"] == "first_round" and ui.loc["u01", "route"] == "web_search"
    assert ui.loc["u02", "route"] == "unmatched" and ui.loc["u13", "route"] == "unmatched"
    assert ui.loc["u03", "id_kind"] == "local"
    am = json.loads((out / "records" / "assemble_pilot_manifest.json").read_text())
    assert am["input_checks"]["first"]["manifest"].endswith("match_pilot_manifest.json")
    assert am["input_checks"]["second"]["manifest"].endswith("second_manifest.json")
    # the human check: reproducible, sent units only, no personal name
    run("human-check-draw")
    hc = json.loads((out / "records" / "human_check_pilot_items.json").read_text())
    assert hc["n"] == 12 and hc["seed"] == 20261226 and hc["reviewer"] == "rater A"
    assert {i["unit_id"] for i in hc["items"]} == set(TEXTS)
    assert all(isinstance(i["evidence_urls"], list) for i in hc["items"])
    hm = json.loads((out / "records" / "human_check_pilot_manifest.json").read_text())
    assert "versions" in hm and "websearch_l3.py" in hm["modules_sha256"]


def test_assemble_checks_the_first_and_second_tables(tmp_path, script):
    out = tmp_path / "out"
    run, _ = run_all_roles(script, tmp_path, out)
    run("finalize", "--no-name-check")
    copy = tmp_path / "first_copy.parquet"
    copy.write_bytes((script.ROR_DIR / "matches_pilot.parquet").read_bytes())
    with pytest.raises(SystemExit, match="--first must be"):
        run("assemble", *assemble_args(tmp_path), "--first", str(copy))
    other = tmp_path / "other_second.parquet"
    wl.empty_matches().assign(note=[]).to_parquet(other, index=False)
    with pytest.raises(SystemExit, match="not a table its manifest"):
        run(
            "assemble",
            "--second",
            str(other),
            "--second-manifest",
            str(tmp_path / "second_manifest.json"),
        )
    # the first-round table changed after its manifest was written
    t = pd.read_parquet(script.ROR_DIR / "matches_pilot.parquet")
    t.loc[0, "status"] = "matched"
    t.to_parquet(script.ROR_DIR / "matches_pilot.parquet", index=False)
    with pytest.raises(SystemExit, match="not the table its match manifest records"):
        run("assemble", *assemble_args(tmp_path))
    # a first-round table holding other units than the set's
    t = pd.read_parquet(script.ROR_DIR / "matches_pilot.parquet").iloc[1:]
    t.to_parquet(script.ROR_DIR / "matches_pilot.parquet", index=False)
    (script.L3_RECORDS / "match_pilot_manifest.json").write_text(
        json.dumps(
            {"set": "pilot", "matches_sha256": script.sha(script.ROR_DIR / "matches_pilot.parquet")}
        )
    )
    with pytest.raises(SystemExit, match="exactly the pilot units"):
        run("assemble", *assemble_args(tmp_path))


def test_script_refuses_changed_batches_and_answers(tmp_path, script):
    out = tmp_path / "out"
    run, _ = run_all_roles(script, tmp_path, out)
    base = out / "websearch_pilot"
    label = sorted((base / "s1" / "labels").glob("*.json"))[0]
    label.write_text(label.read_text().replace("0.9", "0.8"))
    with pytest.raises(SystemExit, match="answers changed"):
        run("run", "--role", "adjudicate", "--skip-auth-check")
    with pytest.raises(SystemExit, match="answers changed"):
        run("finalize")
    batch = sorted((base / "s2" / "batches").glob("*.json"))[0]
    batch.write_text(batch.read_text() + " ")
    with pytest.raises(SystemExit, match="differ from the prepare manifest"):
        run("run", "--role", "s2", "--skip-auth-check")


def test_finalize_checks_the_dump_md5(tmp_path, script, monkeypatch):
    out = tmp_path / "out"
    run, _ = run_all_roles(script, tmp_path, out)
    zpath, _ = script.dump_path()
    monkeypatch.setattr(script, "dump_path", lambda: (zpath, "0" * 32))
    with pytest.raises(SystemExit, match="md5"):
        run("finalize")


def test_human_check_needs_the_finalized_answers(tmp_path, script):
    out = tmp_path / "out"
    run, _ = run_all_roles(script, tmp_path, out)
    with pytest.raises(SystemExit, match="Finalize the pilot set first"):
        run("human-check-draw")


def test_script_run_refuses_changed_settings(tmp_path, script):
    out = tmp_path / "out"
    args = ["prepare", "--set", "pilot", "--input", str(tmp_path / "ids.txt")]
    script.main([*args, "--out", str(out)])
    m = out / "records" / "prepare_pilot_manifest.json"
    data = json.loads(m.read_text())
    data["fingerprint"]["settings_sha256"] = "0" * 64
    m.write_text(json.dumps(data))
    script.RUNNER, _ = fake_cli()
    with pytest.raises(SystemExit, match="settings_sha256 changed"):
        script.main(
            ["run", "--set", "pilot", "--role", "s1", "--skip-auth-check", "--out", str(out)]
        )


def test_script_prepare_refuses_units_outside_the_pilot(tmp_path, script):
    script.PILOT_IDS.write_text("u01\n")
    with pytest.raises(SystemExit, match="not pilot units"):
        runs(script, tmp_path / "out")("prepare", "--input", str(tmp_path / "ids.txt"))


def test_scratch_mode_never_writes_inside_the_project(tmp_path, script):
    """The fault: --out data/labels_v2/ror deleted the archive of paid calls on a re-run."""
    target = ROOT / "data/labels_v2/ror/__never_created_by_tests"
    with pytest.raises(SystemExit, match="outside the project"):
        script.main(["prepare", "--set", "pilot", "--input", "x", "--out", str(target)])
    assert not target.exists()
    full = tmp_path / "someone_elses_folder"
    full.mkdir()
    (full / "keep.txt").write_text("not scratch")
    with pytest.raises(SystemExit, match="not made by the scratch mode"):
        runs(script, full)("prepare", "--input", str(tmp_path / "ids.txt"))
    assert (full / "keep.txt").read_text() == "not scratch"


def test_config_is_for_the_scratch_mode_only(tmp_path, script):
    with pytest.raises(SystemExit, match="scratch mode only"):
        script.main(
            [
                "prepare",
                "--set",
                "pilot",
                "--input",
                str(tmp_path / "ids.txt"),
                "--config",
                str(CONFIG),
            ]
        )
    assert not (script.RECORDS / "prepare_pilot_manifest.json").exists()


def test_a_prompt_outside_config_prompts_is_refused(tmp_path, script):
    cfg = yaml.safe_load(CONFIG.read_text())
    stray = tmp_path / "prompt.md"
    stray.write_text("You identify")
    cfg["web_search"]["cli"]["prompts"]["searcher"] = str(stray)
    alt = tmp_path / "alt.yaml"
    alt.write_text(yaml.safe_dump(cfg))
    with pytest.raises(SystemExit, match="not a file under config/prompts"):
        runs(script, tmp_path / "out")(
            "prepare", "--input", str(tmp_path / "ids.txt"), "--config", str(alt)
        )


def test_production_needs_a_committed_tree_and_tracked_prompts(tmp_path, script, monkeypatch):
    args = ["prepare", "--set", "pilot", "--input", str(tmp_path / "ids.txt")]
    answers = {"status": " M src/x.py", "ls-files": "tracked", "rev-parse": "0" * 40}
    monkeypatch.setattr(script, "git", lambda *a: answers[a[0]])
    with pytest.raises(SystemExit, match="Commit everything"):
        script.main(args)
    answers["status"] = ""
    answers["ls-files"] = ""
    with pytest.raises(SystemExit, match="not a file git tracks"):
        script.main(args)
    assert not (script.ROR_DIR / "websearch_pilot").exists()


def test_script_writes_once_and_read_only_outside_the_scratch_mode(tmp_path, script, monkeypatch):
    monkeypatch.setattr(script, "require_clean", lambda *a, **k: None)
    monkeypatch.setattr(script, "head_commit", lambda: "0" * 40)
    args = ["prepare", "--set", "pilot", "--input", str(tmp_path / "ids.txt")]
    script.main(args)
    batch = next((script.ROR_DIR / "websearch_pilot" / "s1" / "batches").glob("*.json"))
    manifest = script.RECORDS / "prepare_pilot_manifest.json"
    assert not (batch.stat().st_mode & 0o222) and not (manifest.stat().st_mode & 0o222)
    with pytest.raises(SystemExit, match="written once"):
        script.main(args)


def test_merge_decisions_must_cover_every_pair_of_the_unchanged_items(tmp_path, script):
    pairs = [
        {"pair_id": "p0001", "a": {"local_id": "LOC-a"}, "b": {"local_id": "LOC-b"}},
        {"pair_id": "p0002", "a": {"local_id": "LOC-c"}, "b": {"local_id": "LOC-d"}},
    ]
    items = tmp_path / "items.json"
    items.write_text(json.dumps({"pairs": pairs}))
    dec = tmp_path / "dec.json"

    def write(decisions, items_sha=None):
        dec.write_text(
            json.dumps({"items_sha256": items_sha or script.sha(items), "decisions": decisions})
        )

    ok = [
        {"pair_id": "p0001", "same": True, "reason": "one hospital"},
        {"pair_id": "p0002", "same": False, "reason": "two clinics"},
    ]
    write(ok)
    assert script.read_decisions(dec, items, pairs) == [("LOC-a", "LOC-b", "one hospital")]
    for bad, match in [
        (ok[:1], "no decision"),
        ([*ok, ok[0]], "repeated"),
        ([ok[0], {"pair_id": "p0002", "same": "no", "reason": "x"}], "same"),
    ]:
        write(bad)
        with pytest.raises(SystemExit, match=match):
            script.read_decisions(dec, items, pairs)
    write(ok, items_sha="0" * 64)
    with pytest.raises(SystemExit, match="current items file"):
        script.read_decisions(dec, items, pairs)
    write(ok)
    with pytest.raises(SystemExit, match="differ from the items file"):
        script.read_decisions(dec, items, pairs[:1])


def test_prepare_refuses_an_input_table_with_matched_units(tmp_path, script):
    t = pd.DataFrame({"unit_id": ["u01", "u03"], "status": ["matched", "unresolved"]})
    t.to_parquet(tmp_path / "in.parquet", index=False)
    with pytest.raises(SystemExit, match="1 matched units"):
        runs(script, tmp_path / "out")("prepare", "--input", str(tmp_path / "in.parquet"))


def test_the_reviewer_is_written_as_a_role_only(script):
    assert script.reviewer_label("Someone Name (rater A)") == "rater A"
    assert script.reviewer_label(None) == "rater A"
