"""L5-L6 runner: batching, output checks, CLI parsing, retries and agreement."""

import json
import re

import pytest

from ai_diabetology.labeling_v2 import (
    StageSpec,
    batch_items,
    build_command,
    call_env,
    cohen_kappa,
    interpret_auth_status,
    label_schema,
    load_protocol_v2,
    lock_problems,
    make_batches,
    model_matches,
    needs_adjudication,
    parse_cli_output,
    render_label_message,
    render_system_prompt,
    requires_frozen,
    run_stage,
    stage_status,
    validate_records,
    wilson,
)

CODES = [f"V{i:02d}" for i in range(1, 24)]


@pytest.fixture(scope="module")
def protocol():
    return load_protocol_v2()


def test_batches_hold_every_unit_once_and_passes_differ():
    ids = [f"u{i}" for i in range(450)]
    b1 = make_batches(ids, seed=101, batch_size=200)
    b2 = make_batches(ids, seed=202, batch_size=200)
    flat1 = [u for b in b1 for u in b["unit_ids"]]
    assert sorted(flat1) == sorted(ids) and len(flat1) == len(set(flat1))
    assert [len(b["unit_ids"]) for b in b1] == [200, 200, 50]
    assert b1[0]["unit_ids"] != b2[0]["unit_ids"]
    assert make_batches(ids, 101, 200) == b1  # deterministic


def test_prompts_render_and_name_all_codes(protocol):
    for role in ("labeler", "adjudicator"):
        text = render_system_prompt(protocol, role)
        assert "{codebook}" not in text
        assert all(f"| {c} |" in text for c in CODES)
    assert protocol["codebook"]["codes"] == CODES


def test_command_is_one_model_no_tools(protocol):
    cmd = build_command(protocol, "labeler", "SYSTEM", label_schema(CODES))
    assert cmd[1] == "-p"
    assert cmd[cmd.index("--model") + 1] == "claude-sonnet-5-5"
    assert cmd[cmd.index("--tools") + 1] == ""
    assert "--fallback-model" not in cmd
    assert json.loads(cmd[cmd.index("--json-schema") + 1])["required"] == ["labels"]
    adj = build_command(protocol, "adjudicator", "SYSTEM", None)
    assert adj[adj.index("--model") + 1] == "claude-opus-5-5"


def test_validation_requires_every_id_once_and_valid_codes():
    ok = {
        "labels": [
            {"id": "1", "code": "V04", "confidence": 0.9, "note": ""},
            {"id": "2", "code": "v23", "confidence": 1, "note": ""},
        ]
    }
    recs, errs = validate_records(ok, ["1", "2"], CODES)
    assert not errs and [r["code"] for r in recs] == ["V04", "V23"]
    bad = {
        "labels": [
            {"id": "1", "code": "V24", "confidence": 0.9, "note": ""},
            {"id": "1", "code": "V01", "confidence": 0.9, "note": ""},
            {"id": "9", "code": "V01", "confidence": 1.4, "note": ""},
        ]
    }
    recs, errs = validate_records(bad, ["1", "2"], CODES)
    assert recs == []
    joined = " ".join(errs)
    assert "invalid code" in joined and "duplicate id 1" in joined
    assert "unexpected id '9'" in joined and "1 ids missing" in joined
    assert validate_records(None, ["1"], CODES)[1] == ["no 'labels' list in the output"]


def test_parse_cli_output_structured_and_fenced():
    raw = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": "",
        "structured_output": {"labels": []},
        "modelUsage": {"claude-sonnet-5-5": {}},
        "total_cost_usd": 0.12,
        "duration_ms": 900,
        "session_id": "s",
    }
    r = parse_cli_output(json.dumps(raw))
    assert r.payload == {"labels": []} and r.models == ["claude-sonnet-5-5"] and not r.is_error
    raw.pop("structured_output")
    raw["result"] = 'Here:\n```json\n{"labels": [{"id": "1"}]}\n```'
    assert parse_cli_output(json.dumps(raw)).payload == {"labels": [{"id": "1"}]}
    err = parse_cli_output(
        json.dumps(
            {"type": "result", "subtype": "error_max_turns", "is_error": True, "result": "x"}
        )
    )
    assert err.is_error
    assert not parse_cli_output("not json").ok_json


def test_model_match_is_exact():
    assert model_matches("claude-sonnet-5-5", ["claude-sonnet-5-5"])
    assert model_matches("claude-sonnet-5-5", ["claude-haiku-5-5", "claude-sonnet-5-5[1m]"])
    assert not model_matches("claude-sonnet-5-5", ["claude-sonnet-5"])


def test_adjudication_rule():
    assert needs_adjudication("V04", 0.95, "V08", 0.95, 0.70)
    assert needs_adjudication("V04", 0.95, "V04", 0.60, 0.70)
    assert not needs_adjudication("V04", 0.95, "V04", 0.70, 0.70)


def test_kappa_and_wilson():
    assert cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == 1.0
    assert cohen_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == 0.0
    lo, hi = wilson(90, 100)
    assert round(lo, 3) == 0.826 and round(hi, 3) == 0.945


def _stage(tmp_path, n=5):
    texts = {f"u{i}": f"Department {i}, University Hospital" for i in range(n)}
    items = batch_items(list(texts), texts)
    sd = tmp_path / "pass1"
    (sd / "batches").mkdir(parents=True)
    (sd / "batches" / "1b0001.json").write_text(json.dumps({"batch_id": "1b0001", "items": items}))
    return StageSpec("pass1", "labeler", sd, "labels", render_label_message, label_schema(CODES))


def _fake_cli(behaviour):
    calls = []

    def runner(cmd, stdin, cwd, timeout):
        calls.append(stdin)
        ids = re.findall(r"^(\d+)\t", stdin, re.M)
        kind = behaviour[min(len(calls), len(behaviour)) - 1]
        if kind == "rate":
            return (
                1,
                json.dumps(
                    {
                        "type": "result",
                        "subtype": "error_during_execution",
                        "is_error": True,
                        "result": "API Error: 429 rate_limit",
                    }
                ),
                "",
            )
        labels = [{"id": i, "code": "V23", "confidence": 0.8, "note": ""} for i in ids]
        if kind == "drop":
            labels = labels[1:]
        return (
            0,
            json.dumps(
                {
                    "type": "result",
                    "subtype": "success",
                    "is_error": False,
                    "result": "",
                    "structured_output": {"labels": labels},
                    "modelUsage": {"claude-sonnet-5-5": {}},
                    "total_cost_usd": 0.1,
                    "duration_ms": 10,
                }
            ),
            "",
        )

    return runner, calls


def test_run_stage_retries_invalid_output_then_succeeds(tmp_path, protocol):
    spec = _stage(tmp_path)
    runner, calls = _fake_cli(["drop", "ok"])
    s = run_stage(
        protocol, spec, workers=1, runner=runner, sleep=lambda s: None, log=lambda m: None
    )
    assert s["done"] == 1 and len(calls) == 2
    assert stage_status(spec.stage_dir) == {"1b0001": "done"}
    saved = json.loads((spec.stage_dir / "labels" / "1b0001.json").read_text())
    assert {r["unit_id"] for r in saved["records"]} == {f"u{i}" for i in range(5)}
    log = [json.loads(x) for x in (spec.stage_dir / "log.jsonl").read_text().splitlines()]
    assert [e["status"] for e in log] == ["invalid_output", "ok"]
    assert (spec.stage_dir / "attempts" / "1b0001.a1.stdout.json").exists()


def test_run_stage_marks_batch_failed_twice_and_pauses(tmp_path, protocol):
    spec = _stage(tmp_path)
    runner, calls = _fake_cli(["drop", "drop"])
    s = run_stage(
        protocol, spec, workers=1, runner=runner, sleep=lambda s: None, log=lambda m: None
    )
    assert s["failed"] == 1 and s["paused"] and len(calls) == 2
    assert stage_status(spec.stage_dir) == {"1b0001": "failed"}
    runner, _ = _fake_cli(["ok"])
    s = run_stage(
        protocol,
        spec,
        workers=1,
        retry_failed=True,
        runner=runner,
        sleep=lambda s: None,
        log=lambda m: None,
    )
    assert stage_status(spec.stage_dir) == {"1b0001": "done"}
    assert (spec.stage_dir / "attempts" / "1b0001.a3.stdout.json").exists()


def test_rate_limit_is_waited_out_not_counted(tmp_path, protocol):
    spec = _stage(tmp_path)
    runner, calls = _fake_cli(["rate", "ok"])
    waited = []
    s = run_stage(protocol, spec, workers=1, runner=runner, sleep=waited.append, log=lambda m: None)
    assert s["done"] == 1 and waited == [60]


# --- Billing on the subscription (decision of 24 Nov 2026) -----------------------------


def test_call_env_removes_api_key_and_nesting_marker():
    env = call_env(
        {
            "PATH": "/usr/bin",
            "ANTHROPIC_API_KEY": "sk-test",
            "ANTHROPIC_AUTH_TOKEN": "t",
            "CLAUDE_CODE_USE_BEDROCK": "1",
            "CLAUDECODE": "1",
        }
    )
    assert env == {"PATH": "/usr/bin"}


def test_call_env_keeps_api_key_only_when_asked():
    env = call_env(
        {"ANTHROPIC_API_KEY": "sk-test", "KEEP_ANTHROPIC_API_KEY": "1", "CLAUDECODE": "1"}
    )
    assert env["ANTHROPIC_API_KEY"] == "sk-test" and "CLAUDECODE" not in env


def test_protocol_says_subscription(protocol):
    assert protocol["labeling"]["billing"] == "subscription"


def test_auth_subscription_accepted_and_no_email_recorded():
    out = json.dumps(
        {
            "loggedIn": True,
            "authMethod": "claude.ai",
            "apiProvider": "firstParty",
            "email": "someone@example.org",
            "orgName": "Someone's Organization",
            "subscriptionType": "max",
        }
    )
    a = interpret_auth_status(0, out)
    assert a.ok is True
    assert a.recorded == {
        "loggedIn": True,
        "authMethod": "claude.ai",
        "apiProvider": "firstParty",
        "subscriptionType": "max",
    }


@pytest.mark.parametrize(
    "rc,payload",
    [
        (1, {"loggedIn": False}),
        (0, {"loggedIn": True, "authMethod": "api_key", "apiProvider": "firstParty"}),
        (0, {"loggedIn": True, "authMethod": "console", "apiProvider": "firstParty"}),
        (0, {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "bedrock"}),
    ],
)
def test_auth_refused_when_not_subscription(rc, payload):
    assert interpret_auth_status(rc, json.dumps(payload)).ok is False


def test_auth_not_signed_in_plain_text():
    assert interpret_auth_status(1, "Not logged in. Run claude auth login.").ok is False


def test_auth_unknown_shape_does_not_block():
    assert interpret_auth_status(0, "status: fine").ok is None


# --- Freeze before the pilot (decision of 24 Nov 2026) ---------------------------------


@pytest.mark.parametrize(
    "run,needed",
    [
        ("pilot", True),
        ("pilot2", True),
        ("full", True),
        ("fresh", True),
        ("final", True),  # the final validation run (27 Nov 2026)
        ("smoke", False),
        ("gold", False),
    ],
)
def test_pilot_and_full_need_the_frozen_protocol(run, needed):
    assert requires_frozen(run) is needed


LOCKED = {
    "protocol_v2.yaml": "a",
    "labeler_system_prompt": "b",
    "adjudicator_system_prompt": "c",
    "units_table": "d",
    "gold_unit_ids": "e",
}


def test_lock_unchanged():
    assert lock_problems(LOCKED, dict(LOCKED)) == []


def test_lock_catches_prompt_edit_and_unit_rebuild():
    now = {**LOCKED, "labeler_system_prompt": "b2", "units_table": "d2"}
    assert lock_problems(LOCKED, now) == ["labeler_system_prompt", "units_table"]


def test_lock_missing():
    assert lock_problems(None, LOCKED) != []


def test_proposed_evaluation_settings_are_outside_the_frozen_protocol(protocol):
    import yaml

    from ai_diabetology.labeling_v2 import ROOT

    assert "validation_gate" not in protocol and "audit" not in protocol
    ev = yaml.safe_load((ROOT / "config/evaluation_v2.yaml").read_text())
    gate = ev["validation_gate"]
    # The thresholds committed before the full run (8540a3a), agreed unchanged on 26 Nov 2026.
    assert (gate["min_agreement"], gate["min_kappa"], gate["domain_recall_floor"]) == (
        0.90,
        0.85,
        0.70,
    )
    assert gate["status"] == "agreed" and str(gate["agreed_on"]) == "2026-11-26"
    assert gate["sample"] == "random"
    assert ev["audit"]["status"] == "proposed"
