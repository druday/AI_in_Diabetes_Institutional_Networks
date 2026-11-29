"""L3: the ROR client, parser and pilot tooling (ror.py and scripts/revision/l3_ror.py).

No test touches the network: every response comes from httpx.MockTransport. The responses follow
the v2 affiliation and record formats in ROR's documentation (ror.readme.io/docs/api-affiliation,
/docs/fields).
"""

import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote

import httpx
import pandas as pd
import pytest
import yaml

from ai_diabetology import ror

ROOT = Path(__file__).resolve().parents[1]


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts/revision" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def org(
    rid,
    name,
    *,
    country=("US", "United States"),
    sub=("US-CA", "California"),
    types=("education",),
    status="active",
    rels=(),
    modified="2026-10-01",
):
    return {
        "id": f"https://ror.org/{rid}",
        "names": [
            {"value": name, "types": ["ror_display", "label"], "lang": "en"},
            {"value": name.split()[0][:4].upper(), "types": ["acronym"], "lang": None},
        ],
        "types": list(types),
        "status": status,
        "locations": [
            {
                "geonames_id": 1,
                "geonames_details": {
                    "country_code": country[0],
                    "country_name": country[1],
                    "country_subdivision_code": sub[0],
                    "country_subdivision_name": sub[1],
                    "name": "Somewhere",
                    "continent_code": "NA",
                    "lat": 0.0,
                    "lng": 0.0,
                },
            }
        ],
        "relationships": [
            {"id": f"https://ror.org/{i}", "label": lab, "type": t} for t, i, lab in rels
        ],
        "admin": {
            "created": {"date": "2018-11-14", "schema_version": "1.0"},
            "last_modified": {"date": modified, "schema_version": "2.1"},
        },
        "domains": [],
        "established": 1891,
        "external_ids": [],
        "links": [],
    }


STANFORD = org("00f54p054", "Stanford University")
STANFORD_MED = org(
    "03mtd9a03",
    "Stanford Medicine",
    types=("healthcare",),
    rels=[("parent", "00f54p054", "Stanford University")],
)
UCSD = org("0168r3w48", "University of California, San Diego")


def item(o, score, chosen, mtype="SINGLE SEARCH", substring="x"):
    return {
        "chosen": chosen,
        "matching_type": mtype,
        "organization": o,
        "score": score,
        "substring": substring,
    }


def body(*items):
    return {"number_of_results": len(items), "items": list(items)}


# ---------------------------------------------------------------------------------- parser


def test_parser_accepts_only_the_chosen_item():
    b = body(item(STANFORD, 1.0, True), item(UCSD, 0.71, False))
    r = ror.parse_affiliation("u1", b)
    assert r["status"] == "matched" and r["ror_id"] == "00f54p054"
    assert r["ror_name"] == "Stanford University"
    assert (r["country_code"], r["subdivision_code"]) == ("US", "US-CA")
    assert r["types"] == "education" and r["record_status"] == "active"
    assert r["chosen_score"] == 1.0 and r["matching_type"] == "SINGLE SEARCH"
    assert r["runner_up_id"] == "0168r3w48" and r["n_items"] == 2


def test_parser_never_accepts_a_high_score_that_is_not_chosen():
    b = body(item(UCSD, 0.98, False), item(STANFORD, 0.95, False))
    r = ror.parse_affiliation("u2", b)
    assert r["status"] == "unresolved" and r["ror_id"] == "" and r["unmatched"]
    assert r["top_candidate_id"] == "0168r3w48" and r["top_candidate_score"] == 0.98


def test_parser_empty_and_error_responses():
    assert ror.parse_affiliation("u3", body())["status"] == "no_candidates"
    assert ror.parse_affiliation("u4", {"errors": ["bad"]})["status"] == "error"
    two = body(item(STANFORD, 1.0, True), item(UCSD, 1.0, True))
    r = ror.parse_affiliation("u5", two)
    assert r["status"] == "error" and "2 items marked chosen" in r["error"]


def test_trap_unit_naming_two_organizations_keeps_the_chosen_and_shows_the_other():
    # "Department of Medicine, Stanford University and University of California, San Diego":
    # ROR chooses at most one; the other organization is kept as the runner-up for the audit.
    b = body(item(UCSD, 0.9, False), item(STANFORD, 0.93, True))
    r = ror.parse_affiliation("u6", b)
    assert r["ror_id"] == "00f54p054"
    assert r["runner_up_id"] == "0168r3w48" and r["runner_up_name"].startswith("University")


def test_short_id_forms():
    assert ror.short_id("https://ror.org/05vspf741") == "05vspf741"
    assert ror.short_id("ror.org/05VSPF741") == "05vspf741"
    assert ror.short_id("05vspf741") == "05vspf741"
    assert ror.short_id("grid.1.2") == "" and ror.short_id(None) == ""


# ---------------------------------------------------------------------------------- network


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def test_rate_limiter_never_exceeds_the_limit_in_any_window():
    clock = FakeClock()
    lim = ror.RateLimiter(5, 10.0, clock=clock, sleep=clock.sleep)
    stamps = []
    for _ in range(23):
        lim.wait()
        stamps.append(clock.t)
        clock.t += 0.3  # each request takes 0.3 s
    for t in stamps:
        assert sum(t <= s < t + 10.0 for s in stamps) <= 5
    assert clock.sleeps  # it had to wait


def make_client(tmp_path, handler, client_id=None, attempts=3):
    clock = FakeClock()
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return ror.RorClient(
        http=http,
        base_url="https://api.ror.org/v2",
        archive=ror.Archive(tmp_path / "archive.jsonl", secrets=[client_id]),
        limiter=ror.RateLimiter(100, 300, clock=clock, sleep=clock.sleep),
        retry=ror.RetryPolicy(max_attempts=attempts),
        client_id=client_id,
        sleep=clock.sleep,
    ), clock


def test_retry_on_429_then_success_honoring_retry_after(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "7"}, json={"errors": ["slow"]})
        return httpx.Response(200, json=body(item(STANFORD, 1.0, True)))

    client, clock = make_client(tmp_path, handler)
    line = client.fetch("affiliation", "u1", client.affiliation_url("Stanford University"))
    assert line["status_code"] == 200 and len(calls) == 2
    assert clock.sleeps == [7.0]
    lines, bad = ror.read_archive(tmp_path / "archive.jsonl")
    assert [x["status_code"] for x in lines] == [429, 200] and bad == 0


def test_network_error_and_5xx_are_retried_then_given_up(tmp_path):
    def handler(request):
        raise httpx.ConnectTimeout("timeout", request=request)

    client, clock = make_client(tmp_path, handler, attempts=3)
    line = client.fetch("affiliation", "u1", client.affiliation_url("X"))
    assert line["status_code"] is None and line["error"] == "ConnectTimeout"
    assert clock.sleeps == [2.0, 4.0]
    assert ror.RetryPolicy().backoff(10) == 120.0


def test_client_id_is_sent_as_header_but_never_archived(tmp_path):
    secret = "CLIENTID-ABC123"
    seen = []

    def handler(request):
        seen.append(request.headers.get("Client-Id"))
        return httpx.Response(200, json=body(item(STANFORD, 1.0, True)))

    client, _ = make_client(tmp_path, handler, client_id=secret)
    client.fetch("affiliation", "u1", client.affiliation_url("Stanford"))
    assert seen == [secret]
    text = (tmp_path / "archive.jsonl").read_text()
    assert secret not in text and "Client-Id" not in text
    assert "Stanford University" in text


def test_archive_refuses_a_line_with_the_secret_and_never_edits_bodies(tmp_path):
    # Fault: the archive replaced the secret inside the serialized line, so a short client ID
    # ("Univ") turned "University of X" into "[removed]ersity of X" in the archived bodies.
    a = ror.Archive(tmp_path / "a.jsonl", secrets=["CLIENTID-ABC123"])
    a.append({"kind": "affiliation", "key": "u1", "body": {"name": "University of X"}})
    with pytest.raises(ror.SecretInLine):
        a.append({"kind": "affiliation", "key": "u2", "body": {"echo": "CLIENTID-ABC123"}})
    lines, _ = ror.read_archive(a.path)
    assert [x["key"] for x in lines] == ["u1"] and lines[0]["body"]["name"] == "University of X"
    for bad in ("Univ", 'abc"defgh', "abc\\defgh", "a b c d e f g h"):
        with pytest.raises(ValueError) as e:
            ror.check_client_id(bad)
        assert bad not in str(e.value)
    assert ror.check_client_id("CLIENTID-ABC123") == "CLIENTID-ABC123"
    assert ror.check_client_id("") is None and ror.check_client_id(None) is None


def test_no_client_id_header_without_the_variable(tmp_path):
    seen = []

    def handler(request):
        seen.append("client-id" in request.headers)
        return httpx.Response(200, json=body())

    client, _ = make_client(tmp_path, handler)
    client.fetch("affiliation", "u1", client.affiliation_url("Stanford"))
    assert seen == [False]


def test_affiliation_url_encodes_the_text_and_pins_single_search(tmp_path):
    urls = []

    def handler(request):
        urls.append(str(request.url))
        return httpx.Response(200, json=body())

    client, _ = make_client(tmp_path, handler)
    text = "Dept. of Medicine & Surgery, Hôpital #2; Paris, France"
    client.fetch("affiliation", "u1", client.affiliation_url(text))
    assert urls[0].endswith("&single_search")
    q = urls[0].split("affiliation=", 1)[1].rsplit("&single_search", 1)[0]
    assert unquote(q) == text


def test_resume_skips_answered_units_and_never_sends_one_twice(tmp_path):
    sent = []

    def handler(request):
        sent.append(unquote(str(request.url)))
        return httpx.Response(200, json=body(item(STANFORD, 1.0, True)))

    client, _ = make_client(tmp_path, handler)
    units = [("u1", "A"), ("u2", "B"), ("u2", "B"), ("u3", "C")]
    client.archive.append({"kind": "affiliation", "key": "u1", "status_code": 200, "body": body()})
    client.archive.append({"kind": "affiliation", "key": "u3", "status_code": 503, "body": "down"})
    lines, _ = ror.read_archive(client.archive.path)
    done = ror.answered_keys(lines, "affiliation")
    assert done == {"u1"}
    stats = ror.run_requests(client, ror.affiliation_jobs(client, units), done)
    assert stats.sent == 2 and stats.skipped == 2
    assert len(sent) == 2 and "=B&" in sent[0] and "=C&" in sent[1]


def test_unit_text_with_an_email_address_is_never_sent(tmp_path):
    sent = []

    def handler(request):
        sent.append(request)
        return httpx.Response(200, json=body())

    client, _ = make_client(tmp_path, handler)
    jobs = ror.affiliation_jobs(client, [("u1", "Stanford University, jdoe@stanford.example.org")])
    stats = ror.run_requests(client, jobs, set())
    assert not sent and stats.failed == 1
    lines, _ = ror.read_archive(client.archive.path)
    assert lines[0]["url"] is None and "jdoe" not in json.dumps(lines)


def test_run_stops_after_consecutive_failures(tmp_path):
    def handler(request):
        return httpx.Response(429, json={})

    client, _ = make_client(tmp_path, handler, attempts=1)
    units = [(f"u{i}", f"T{i}") for i in range(10)]
    stats = ror.run_requests(client, ror.affiliation_jobs(client, units), set(), 3)
    assert stats.stopped and stats.sent == 3


def text_of(request):
    url = unquote(str(request.url))
    return url.split("affiliation=", 1)[1].rsplit("&single_search", 1)[0]


@pytest.mark.parametrize("code", [400, 414, 503])
def test_permanent_failures_never_block_a_resume(tmp_path, code):
    # Fault (probe of 27 Nov 2026): 12 units, 6 failing every time, interleaved with good ones.
    # Resumes sent only the 6 failed units, one after another; 5 failures in a row stopped every
    # resume, so unit u11 was never retried and the record rounds were never reached.
    sent = []

    def handler(request):
        t = text_of(request)
        sent.append(t)
        if int(t[1:]) % 2:
            return httpx.Response(code, json={"errors": ["bad"]})
        return httpx.Response(200, json=body(item(STANFORD, 1.0, True)))

    client, _ = make_client(tmp_path, handler, attempts=2)
    units = [(f"u{i}", f"T{i}") for i in range(12)]
    stats = []
    for _ in range(3):  # the first run and two resumes
        sent.clear()
        lines, _ = ror.read_archive(client.archive.path)
        done = ror.answered_keys(lines, "affiliation", client.retry.retry_status)
        tried = ror.tried_keys(lines, "affiliation")
        st = ror.run_requests(client, ror.affiliation_jobs(client, units), done, 5, tried=tried)
        stats.append((st, list(sent)))
    assert not any(st.stopped for st, _ in stats)
    first, _ = stats[0]
    assert first.ok == 6 and first.final_errors + first.failed == 6
    if code == 503:  # retryable: each resume retries all 6 and reaches the last unit
        for st, s in stats[1:]:
            assert st.sent == 6 and st.failed_again == 6 and "T11" in s
    else:  # a 4xx is a final answer: never sent again
        assert first.final_errors == 6
        for st, s in stats[1:]:
            assert st.sent == 0 and s == []


def test_final_answers_are_the_same_in_the_archive_and_the_run(tmp_path):
    # Fault: run_requests counted an affiliation 404 as ok (and reset the stop counter) while
    # answered_keys did not treat it as answered.
    def line(code, b=None):
        return {"kind": "affiliation", "key": f"k{code}", "status_code": code, "body": b}

    lines = [line(200, body()), line(400), line(404), line(414), line(408), line(429), line(503)]
    lines.append({"kind": "affiliation", "key": "kbad", "status_code": 200, "body": "<html>"})
    assert ror.answered_keys(lines, "affiliation") == {"k200", "k400", "k404", "k414"}

    client, _ = make_client(tmp_path, lambda r: httpx.Response(404, json={}), attempts=1)
    st = ror.run_requests(client, [("affiliation", "a", client.affiliation_url("A"))], set())
    assert st.ok == 0 and st.final_errors == 1
    st = ror.run_requests(
        client, [("record", "r", client.record_url("0aaaaaa11"))], set(), proper=(200, 404)
    )
    assert st.ok == 1  # for a record, a 404 is the answer "this ID does not exist"


def test_a_200_without_a_json_object_is_retried(tmp_path):
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(200, text="<html>proxy</html>")
        return httpx.Response(200, json=body())

    client, _ = make_client(tmp_path, handler)
    line = client.fetch("affiliation", "u1", client.affiliation_url("X"))
    assert ror.is_ok(line) and len(calls) == 2


def test_not_sent_line_is_archived_once(tmp_path):
    client, _ = make_client(tmp_path, lambda r: httpx.Response(200, json=body()))
    units = [("u1", "Lab, jdoe@stanford.example.org")]
    for _ in range(3):
        lines, _ = ror.read_archive(client.archive.path)
        tried = ror.tried_keys(lines, "affiliation")
        ror.run_requests(client, ror.affiliation_jobs(client, units), set(), tried=tried)
    lines, _ = ror.read_archive(client.archive.path)
    assert len(lines) == 1 and lines[0]["url"] is None


def test_rate_limiter_counts_the_archive_last_window_on_a_resume():
    # Fault: the limiter started empty in each process, so a stop and a quick resume could send
    # twice the limit in one window.
    now = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)
    lines = [
        {"attempt": 1, "sent_at": (now - timedelta(seconds=s)).isoformat()} for s in (1, 2, 3, 400)
    ]
    lines.append({"attempt": 0, "sent_at": now.isoformat()})  # not sent: not counted
    ages = ror.recent_send_ages(lines, 300, now=now)
    assert sorted(ages) == [1.0, 2.0, 3.0]
    clock = FakeClock()
    clock.t = 1000.0
    lim = ror.RateLimiter(3, 300, clock=clock, sleep=clock.sleep)
    lim.preload(ages)
    lim.wait()
    assert clock.sleeps and abs(clock.sleeps[0] - 297.0) < 1e-6


def test_archive_survives_a_cut_last_line(tmp_path):
    p = tmp_path / "a.jsonl"
    p.write_text('{"kind": "affiliation", "key": "u1"}\n{"kind": "affil')
    a = ror.Archive(p)
    a.append({"kind": "record", "key": "x"})
    lines, bad = ror.read_archive(p)
    assert bad == 1 and [x["key"] for x in lines] == ["u1", "x"]


# ---------------------------------------------------------------------------------- relationships


def test_top_parent_walks_to_the_top_with_a_cycle_guard():
    a = org("0aaaaaa11", "Campus A", rels=[("parent", "0bbbbbb22", "System B")])
    b = org("0bbbbbb22", "System B", rels=[("parent", "0cccccc33", "Top C")])
    c = org("0cccccc33", "Top C", rels=[("child", "0bbbbbb22", "System B")])
    cache = {"0aaaaaa11": a, "0bbbbbb22": b, "0cccccc33": c}
    assert ror.top_parent("0aaaaaa11", cache) == ("0cccccc33", "followed")
    assert ror.top_parent("0cccccc33", cache) == ("0cccccc33", "self")
    x = org("0xxxxxx11", "X", rels=[("parent", "0yyyyyy22", "Y")])
    y = org("0yyyyyy22", "Y", rels=[("parent", "0xxxxxx11", "X")])
    assert ror.top_parent("0xxxxxx11", {"0xxxxxx11": x, "0yyyyyy22": y}) == ("0xxxxxx11", "cycle")
    two = org("0ddddddd4", "D", rels=[("parent", "0bbbbbb22", "B"), ("parent", "0cccccc33", "C")])
    assert ror.top_parent("0ddddddd4", {**cache, "0ddddddd4": two}) == (
        "0ddddddd4",
        "several parents",
    )
    assert ror.top_parent("0aaaaaa11", {"0aaaaaa11": a}) == ("0aaaaaa11", "missing record")


def test_related_links_are_never_followed():
    # Rule r2: a hospital "related" to a university stays its own institution.
    hosp = org(
        "0hhhhhh11",
        "University Hospital",
        types=("healthcare",),
        rels=[("related", "00f54p054", "Stanford University")],
    )
    cache = {"0hhhhhh11": hosp, "00f54p054": STANFORD}
    assert ror.top_parent("0hhhhhh11", cache) == ("0hhhhhh11", "self")
    assert ror.needed_records(["0hhhhhh11"], {"0hhhhhh11": hosp}) == set()


def test_trap_inactive_record_with_a_successor():
    old = org(
        "0oooooo11",
        "Old Institute",
        status="inactive",
        rels=[("successor", "0nnnnnn22", "New Institute")],
    )
    new = org("0nnnnnn22", "New Institute", rels=[("predecessor", "0oooooo11", "Old")])
    assert ror.needed_records(["0oooooo11"], {"0oooooo11": old}) == {"0nnnnnn22"}
    cache = {"0oooooo11": old, "0nnnnnn22": new}
    assert ror.follow_successor("0oooooo11", cache) == ("0nnnnnn22", "followed")
    split = org(
        "0sssssss1",
        "Split",
        status="inactive",
        rels=[("successor", "0nnnnnn22", "N"), ("successor", "00f54p054", "S")],
    )
    assert ror.follow_successor("0sssssss1", {"0sssssss1": split})[1] == "several successors"
    gone = org("0wwwwww11", "Withdrawn", status="withdrawn")
    assert ror.follow_successor("0wwwwww11", {"0wwwwww11": gone}) == ("0wwwwww11", "no successor")


# ---------------------------------------------------------------------------------- table


def aff_line(key, b, code=200):
    return {"kind": "affiliation", "key": key, "status_code": code, "body": b}


def test_build_matches_with_direct_ror_id_from_string_removals():
    # A string tagged "ROR: https://ror.org/03mtd9a03" (L2 removes the tag and keeps the ID).
    old = org(
        "0oooooo11",
        "Old Institute",
        status="inactive",
        rels=[("successor", "00f54p054", "Stanford University")],
    )
    lines = [
        aff_line("u1", body(item(STANFORD, 1.0, True))),
        {"kind": "record", "key": "03mtd9a03", "status_code": 200, "body": STANFORD_MED},
        {"kind": "record", "key": "00f54p054", "status_code": 200, "body": STANFORD},
        aff_line("u2", body(item(UCSD, 0.7, False))),
        {"kind": "record", "key": "0oooooo11", "status_code": 200, "body": old},
        aff_line("u3", body()),
        {"kind": "record", "key": "0zzzzzz99", "status_code": 404, "body": {"errors": []}},
        aff_line("u4", "Service unavailable", code=503),
    ]
    units = [
        {"unit_id": "u1", "unit_key": "dept, stanford", "ror_ids_in_text": "03mtd9a03"},
        {"unit_id": "u2", "unit_key": "old institute", "ror_ids_in_text": "0oooooo11"},
        {"unit_id": "u3", "unit_key": "nowhere", "ror_ids_in_text": "0zzzzzz99"},
        {"unit_id": "u4", "unit_key": "x", "ror_ids_in_text": ""},
    ]
    rows = {r["unit_id"]: r for r in ror.build_matches(units, lines)}
    r1 = rows["u1"]
    assert r1["source"] == "direct_ror_id" and r1["ror_id"] == "03mtd9a03"
    assert r1["matching_type"] == ror.DIRECT_TYPE and r1["affiliation_ror_id"] == "00f54p054"
    assert (r1["top_parent_id"], r1["top_parent_rule"]) == ("00f54p054", "followed")
    assert r1["top_parent_name"] == "Stanford University"
    r2 = rows["u2"]  # direct ID retired, followed to its successor (rule r4)
    assert r2["matched_ror_id"] == "0oooooo11" and r2["ror_id"] == "00f54p054"
    assert r2["successor_rule"] == "followed" and r2["matched_record_status"] == "inactive"
    assert r2["affiliation_status"] == "unresolved"
    r3 = rows["u3"]
    assert r3["status"] == "no_candidates" and r3["direct_rule"].startswith("id not found")
    assert r3["normalized_name"] == "nowhere" and r3["unmatched"]
    assert rows["u4"]["status"] == "error" and rows["u4"]["error"] == "HTTP 503"
    assert set(rows["u1"]) == set(ror.MATCH_COLUMNS)


def test_build_matches_flags_failed_fetches():
    # Faults (503 probes of 27 Nov 2026): a direct ID whose record request failed kept the
    # affiliation result with no error; a parent fetch that failed read only "missing record";
    # a failed affiliation request beside a direct match showed error "". All had n_error 0.
    with_parent = org("0qqqqqq11", "Q Campus", rels=[("parent", "0pppppp11", "P")])
    lines = [
        aff_line("u1", body(item(UCSD, 1.0, True))),
        {"kind": "record", "key": "0aaaaaa11", "status_code": 503, "error": "HTTP 503"},
        aff_line("u2", body(item(STANFORD_MED, 1.0, True))),
        {"kind": "record", "key": "00f54p054", "status_code": 503, "error": "HTTP 503"},
        {**aff_line("u3", "down", code=503), "error": "HTTP 503"},
        aff_line("u4", body(item(with_parent, 1.0, True))),
        {"kind": "record", "key": "0pppppp11", "status_code": 404, "body": {"errors": []}},
    ]
    units = [
        {"unit_id": "u1", "unit_key": "a", "ror_ids_in_text": "0aaaaaa11"},
        {"unit_id": "u2", "unit_key": "b", "ror_ids_in_text": ""},
        {"unit_id": "u3", "unit_key": "c", "ror_ids_in_text": "0168r3w48"},
        {"unit_id": "u4", "unit_key": "d", "ror_ids_in_text": None},
    ]
    rows = {r["unit_id"]: r for r in ror.build_matches(units, lines)}
    assert rows["u1"]["direct_rule"].startswith("record not fetched")
    assert "direct record 0aaaaaa11 not fetched (HTTP 503)" in rows["u1"]["problem"]
    assert rows["u2"]["top_parent_rule"] == "missing record: not fetched"
    assert "parent record 00f54p054 not fetched" in rows["u2"]["problem"]
    assert (
        rows["u3"]["source"] == "direct_ror_id" and rows["u3"]["error"] == "affiliation: HTTP 503"
    )
    assert "affiliation request failed" in rows["u3"]["problem"]
    assert rows["u4"]["top_parent_rule"] == "missing record: not found"
    assert rows["u4"]["problem"] == ""  # a 404 is an answer, not a failed fetch


def test_direct_id_refuses_several_ids_or_a_bad_value():
    assert ror.direct_id("05vspf741") == "05vspf741"
    assert ror.direct_id("") == ror.direct_id(None) == ror.direct_id(float("nan")) == ""
    with pytest.raises(ValueError, match="2 ROR IDs"):
        ror.direct_id("05vspf741|00f54p054")
    with pytest.raises(ValueError, match="Not a ROR ID"):
        ror.direct_id("grid.1.2")


def test_needed_records_stop_at_several_parents():
    two = org("0ddddddd4", "D", rels=[("parent", "0bbbbbb22", "B"), ("parent", "0cccccc33", "C")])
    assert ror.needed_records(["0ddddddd4"], {"0ddddddd4": two}) == set()
    one = org("0eeeeee11", "E", rels=[("parent", "0bbbbbb22", "B")])
    assert ror.needed_records(["0eeeeee11"], {"0eeeeee11": one}) == {"0bbbbbb22"}
    assert ror.needed_records(["0eeeeee11"], {"0eeeeee11": one}, unavailable=["0bbbbbb22"]) == set()


def test_release_check_counts_records_newer_than_the_release():
    cache = {
        "a": org("0aaaaaa11", "A", modified="2026-11-01"),
        "b": org("0bbbbbb22", "B", modified="2026-12-02"),
    }
    r = ror.release_check(cache, "2026-11-19")
    assert r["latest_last_modified"] == "2026-12-02"
    assert r["records_modified_after_release_date"] == 1


# ---------------------------------------------------------------------------------- script


@pytest.fixture(scope="module")
def l3():
    return load("l3_ror")


def toy_units(n=300):
    return pd.DataFrame(
        {
            "unit_id": [f"u{i:04d}" for i in range(n)],
            "n_pubs": [6 if i % 10 == 0 else 1 for i in range(n)],
            "ror_ids_in_text": ["05vspf741" if i % 50 == 1 else "" for i in range(n)],
        }
    )


def test_pilot_draw_is_deterministic_and_order_free(l3):
    cfg = {
        "n_random": 40,
        "n_common": 10,
        "common_min_pubs": 5,
        "seed": 20261222,
        "include_direct": True,
    }
    u = toy_units()
    a = l3.draw_pilot(u, cfg)
    b = l3.draw_pilot(u.sample(frac=1, random_state=3), cfg)
    assert a.equals(b)
    assert a["sample"].value_counts().to_dict()["random"] == 40
    common = a.loc[a["sample"].eq("common"), "unit_id"]
    assert len(common) == 10 and set(common) <= set(u.loc[u["n_pubs"] >= 5, "unit_id"])
    assert a["unit_id"].is_unique
    assert set(u.loc[u["ror_ids_in_text"].ne(""), "unit_id"]) <= set(a["unit_id"])
    assert "pi" not in a and (a.loc[a["sample"].eq("random"), "pi_conditional"] == 40 / 300).all()
    c = l3.draw_pilot(u, {**cfg, "seed": 1})
    assert not set(c["unit_id"]) == set(a["unit_id"])


def test_pilot_seed_is_not_used_elsewhere():
    cfg = yaml.safe_load((ROOT / "config/institutions_v2_1.yaml").read_text())
    files = [
        *(ROOT / "config").glob("*.yaml"),
        *(ROOT / "scripts/revision").glob("*.py"),
        *(ROOT / "tests").glob("*.py"),
    ]
    for seed in (cfg["pilot"]["seed"], cfg["pilot"]["audit"]["seed"]):
        for f in files:
            if f.name not in ("institutions_v2_1.yaml", "test_ror.py"):  # this file: a fixture
                assert str(seed) not in f.read_text(), f


def test_config_rules_match_the_status(l3, tmp_path):
    # Every rule reads "proposed:" while the config is a draft and "decided:" once it is decided,
    # so the test passes on the commit that sets status: decided.
    cfg = yaml.safe_load((ROOT / "config/institutions_v2_1.yaml").read_text())
    prefix = "decided:" if cfg["status"] == "decided" else "proposed:"
    assert all(v.startswith(prefix) for v in cfg["rules"].values())
    assert cfg["acceptance"]["accept"] == "chosen_only"
    for lim in cfg["rate_limit"].values():
        assert lim["requests"] / lim["window_seconds"] <= 2000 / 300
    if cfg["status"] != "decided":
        with pytest.raises(SystemExit, match="status"):
            l3.load_config()
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump({**cfg, "status": "decided"}))
    assert l3.load_config(p)["status"] == "decided"


def fake_git(dirty=""):
    def git(*args):
        if args[0] == "status":
            return dirty
        if args[0] == "rev-parse":
            return "a" * 40
        return ""

    return git


def test_refuses_on_a_dirty_tree(l3, monkeypatch):
    monkeypatch.setattr(l3, "git", fake_git(" M config/institutions_v2_1.yaml"))
    with pytest.raises(SystemExit, match="Commit everything"):
        l3.require_clean("matching")
    monkeypatch.setattr(l3, "git", fake_git())
    l3.require_clean("matching")


def test_a_failing_git_is_never_a_clean_tree(l3, monkeypatch, tmp_path):
    # Fault: git ran with check=False and its stdout was used, so outside a work tree (or on a
    # git error) `status --porcelain` gave "" and the guard passed, recording commit "".
    monkeypatch.setattr(l3, "ROOT", tmp_path)  # not a git work tree
    with pytest.raises(SystemExit, match="git status failed"):
        l3.require_clean("matching")
    monkeypatch.setattr(l3, "git", lambda *a: "")
    with pytest.raises(SystemExit, match="no commit"):
        l3.require_clean("matching")


def test_client_id_from_environment_only_selects_the_limit(l3, monkeypatch, tmp_path):
    cfg = yaml.safe_load((ROOT / "config/institutions_v2_1.yaml").read_text())
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    monkeypatch.delenv("ROR_CLIENT_ID", raising=False)
    client, limit = l3.make_client(cfg, tmp_path / "a.jsonl", http=http)
    assert client.client_id is None and limit == cfg["rate_limit"]["without_client_id"]
    monkeypatch.setenv("ROR_CLIENT_ID", "abcdef123456")
    client, limit = l3.make_client(cfg, tmp_path / "b.jsonl", http=http)
    assert client.client_id == "abcdef123456" and limit == cfg["rate_limit"]["with_client_id"]
    monkeypatch.setenv("ROR_CLIENT_ID", "Univ")
    with pytest.raises(SystemExit) as e:
        l3.make_client(cfg, tmp_path / "c.jsonl", http=http)
    assert "Univ" not in str(e.value)


def test_make_client_counts_the_archive_last_window(l3, monkeypatch, tmp_path):
    cfg = yaml.safe_load((ROOT / "config/institutions_v2_1.yaml").read_text())
    monkeypatch.delenv("ROR_CLIENT_ID", raising=False)
    a = tmp_path / "a.jsonl"
    now = datetime.now(UTC)
    recent = [now - timedelta(seconds=x) for x in (5, 10, 15)] + [now - timedelta(hours=1)]
    a.write_text(
        "".join(json.dumps({"attempt": 1, "sent_at": t.isoformat()}) + "\n" for t in recent)
    )
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    client, _ = l3.make_client(cfg, a, http=http, run_id="r1")
    assert len(client.limiter.sent) == 3
    client.archive.append({"kind": "x"})
    assert json.loads(a.read_text().splitlines()[-1])["run_id"] == "r1"


def test_run_match_end_to_end_on_a_mock_registry(l3, tmp_path, monkeypatch):
    cfg = yaml.safe_load((ROOT / "config/institutions_v2_1.yaml").read_text())
    records = {"00f54p054": STANFORD, "03mtd9a03": STANFORD_MED}
    sent = []

    def handler(request):
        url = unquote(str(request.url))
        sent.append(url)
        if "/organizations/" in url:
            rid = url.rsplit("/", 1)[1]
            if rid in records:
                return httpx.Response(200, json=records[rid])
            return httpx.Response(404, json={"errors": ["not found"]})
        if "Medicine" in url:
            return httpx.Response(200, json=body(item(STANFORD_MED, 1.0, True)))
        return httpx.Response(200, json=body(item(UCSD, 0.6, False)))

    monkeypatch.delenv("ROR_CLIENT_ID", raising=False)
    http = httpx.Client(transport=httpx.MockTransport(handler))
    archive = tmp_path / "archive.jsonl"
    client, _ = l3.make_client(cfg, archive, http=http)
    units = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3"],
            "unit_text": ["Dept of Ophthalmology, Stanford Medicine", "Somewhere", "Old place"],
            "unit_key": ["a", "b", "c"],
            "ror_ids_in_text": ["", "", "0zzzzzz99"],
        }
    )
    l3.run_match(client, units, cfg, archive)
    # 3 affiliation requests, 1 direct record (404), 1 parent record (Stanford)
    assert len(sent) == 5
    lines, _ = ror.read_archive(archive)
    rows = {r["unit_id"]: r for r in ror.build_matches(units.to_dict("records"), lines)}
    assert rows["u1"]["top_parent_id"] == "00f54p054"
    assert rows["u2"]["status"] == "unresolved"
    assert rows["u3"]["direct_rule"].startswith("id not found")
    sent.clear()
    l3.run_match(client, units, cfg, archive)  # resume: nothing left to send
    assert sent == []


def test_audit_sample_fills_short_cells_and_shows_text_and_institution(l3):
    df = pd.DataFrame(
        {
            "unit_id": [f"u{i:03d}" for i in range(60)],
            "status": ["matched" if i % 3 else "unresolved" for i in range(60)],
            "freq": ["common" if i < 6 else "rare" for i in range(60)],
            "n_pubs": [5 if i < 6 else 1 for i in range(60)],
            "unit_text": [f"text {i}" for i in range(60)],
        }
    )
    for c in [
        "source",
        "ror_id",
        "ror_name",
        "country_name",
        "subdivision_name",
        "types",
        "matching_type",
        "top_candidate_name",
        "runner_up_name",
        "top_parent_name",
    ]:
        df[c] = "x"
    a = l3.audit_sample(df, 20, 7)
    assert len(a) == 20 and a["unit_id"].is_unique
    assert a["cell"].value_counts()["not matched / common"] == 2  # all there are
    assert {"unit_text", "proposed_institution", "correct_yes_no", "error_kind"} <= set(a)
    assert a.equals(l3.audit_sample(df, 20, 7))


def test_period_of_uses_count_balanced_periods(l3):
    periods = pd.DataFrame(
        {"period": ["2016-2019", "2020-2021"], "start_year": [2016, 2020], "end_year": [2019, 2021]}
    )
    out = l3.period_of(pd.Series([2001, 2017, 2021]), periods, "1988-2015")
    assert out.tolist() == ["1988-2015", "2016-2019", "2020-2021"]
    with pytest.raises(ValueError):  # no silent fallback to another period definition
        l3.period_of(pd.Series([2017]), None, "")


class Toy:
    """A toy project folder for l3_ror.py: config, unit table, periods file and a mock registry.
    `fail_text` and `fail_record` map a unit text or a record ID to an HTTP status."""

    def __init__(self, l3, tmp_path, monkeypatch):
        self.l3, self.root, self.monkeypatch = l3, tmp_path, monkeypatch
        cfg = yaml.safe_load((ROOT / "config/institutions_v2_1.yaml").read_text())
        cfg["status"] = "decided"
        cfg["pilot"].update(n_random=20, n_common=5, audit={"n": 8, "seed": 5})
        cfg["retries"].update(max_attempts=2, backoff_base_seconds=0)
        self.cfg = cfg
        (tmp_path / "config").mkdir()
        self.conf = tmp_path / "config/institutions_v2_1.yaml"
        self.write_cfg()
        n = 120
        self.units = pd.DataFrame(
            {
                "unit_id": [f"u{i:04d}" for i in range(n)],
                "unit_text": [("Stanford Medicine" if i % 2 else f"Lab {i}") for i in range(n)],
                "unit_key": [f"key {i}" for i in range(n)],
                "n_pubs": [7 if i % 8 == 0 else 1 for i in range(n)],
                "first_year": [2010 + i % 16 for i in range(n)],
                "ror_ids_in_text": ["03mtd9a03" if i == 3 else "" for i in range(n)],
            }
        )
        (tmp_path / "data/labels_v2").mkdir(parents=True)
        self.units_path = tmp_path / "data/labels_v2/units.parquet"
        self.units.to_parquet(self.units_path, index=False)
        periods = tmp_path / cfg["report"]["periods_file"]
        periods.parent.mkdir(parents=True)
        pd.DataFrame(
            {
                "period": ["2016-2019", "2020-2025"],
                "start_year": [2016, 2020],
                "end_year": [2019, 2025],
            }
        ).to_csv(periods, index=False)
        self.periods = periods
        self.ror_dir, self.records = tmp_path / "data/labels_v2/ror", tmp_path / "outputs_v2/l3_ror"
        for name, value in {
            "ROOT": tmp_path,
            "CONFIG": self.conf,
            "UNITS": self.units_path,
            "ROR_DIR": self.ror_dir,
            "RECORDS": self.records,
            "PILOT_IDS": self.ror_dir / "pilot_units.txt",
            "PILOT_DRAW": self.ror_dir / "pilot_draw.parquet",
            "PILOT_MANIFEST": self.records / "pilot_draw_manifest.json",
        }.items():
            monkeypatch.setattr(l3, name, value)
        self.git(dirty="")
        monkeypatch.delenv("ROR_CLIENT_ID", raising=False)
        self.fail_text, self.fail_record, self.sent = {}, {}, []
        real = l3.make_client

        def mocked(c, a, **k):  # a new client per run: a run closes its client
            return real(c, a, http=httpx.Client(transport=httpx.MockTransport(self.handler)), **k)

        monkeypatch.setattr(l3, "make_client", mocked)

    def git(self, dirty):
        self.monkeypatch.setattr(self.l3, "git", fake_git(dirty))

    def write_cfg(self):
        self.conf.write_text(yaml.safe_dump(self.cfg))

    def handler(self, request):
        url = unquote(str(request.url))
        self.sent.append(url)
        records = {"00f54p054": STANFORD, "03mtd9a03": STANFORD_MED}
        if "/organizations/" in url:
            rid = url.rsplit("/", 1)[1]
            if rid in self.fail_record:
                return httpx.Response(self.fail_record[rid], json={"errors": ["x"]})
            return httpx.Response(200, json=records[rid])
        text = text_of(request)
        if text in self.fail_text:
            return httpx.Response(self.fail_text[text], json={"errors": ["x"]})
        if "Stanford" in text:
            return httpx.Response(200, json=body(item(STANFORD_MED, 1.0, True)))
        return httpx.Response(200, json=body(item(UCSD, 0.5, False)))

    def pilot_texts(self):
        ids = (self.ror_dir / "pilot_units.txt").read_text().split()
        return self.units.set_index("unit_id").loc[ids, "unit_text"]

    def written(self):
        return sorted(
            str(f.relative_to(self.root))
            for d in (self.ror_dir, self.records)
            if d.exists()
            for f in d.rglob("*")
        )

    def unlock(self, path):
        path.chmod(0o644)
        return path


@pytest.fixture
def toy(l3, tmp_path, monkeypatch):
    return Toy(l3, tmp_path, monkeypatch)


def mode(path):
    return path.stat().st_mode & 0o777


def test_pilot_draw_match_report_end_to_end_write_once(toy):
    l3, ror_dir, records = toy.l3, toy.ror_dir, toy.records
    l3.main(["pilot-draw"])
    with pytest.raises(SystemExit, match="drawn already"):
        l3.main(["pilot-draw"])
    l3.main(["match", "--set", "pilot"])
    m = json.loads((records / "match_pilot_manifest.json").read_text())
    assert m["units"] == len((ror_dir / "pilot_units.txt").read_text().split())
    assert m["client_id_used"] is False and m["by_source"]["direct_ror_id"] == 1
    assert m["release"]["expected"] == "v2.16" and m["problems"]["units_with_a_problem"] == 0
    lines, _ = ror.read_archive(ror_dir / "archive_pilot.jsonl")
    assert {x["run_id"] for x in lines} == {m["run_id"]}
    with pytest.raises(SystemExit, match="written already"):
        l3.main(["match", "--set", "pilot"])
    l3.main(["report", "--set", "pilot"])
    audit = pd.read_csv(records / "pilot_audit_100.csv")
    assert len(audit) == 8 and audit["unit_text"].notna().all()
    assert "Match rate" in (records / "pilot_report.md").read_text()
    rj = json.loads((records / "pilot_report.json").read_text())
    assert rj["periods_file"]["sha256"] == l3.sha(toy.periods)
    assert rj["audit"] == {"n": 8, "seed": 5}
    assert rj["inputs_checked"]["archive_sha256"] == m["archive"]["sha256"]
    with pytest.raises(SystemExit, match="written once"):
        l3.main(["report", "--set", "pilot"])
    # every write-once file is read-only, and no .partial file is left
    once = [
        ror_dir / "pilot_draw.parquet",
        ror_dir / "pilot_units.txt",
        records / "pilot_draw_manifest.json",
        records / "match_pilot_run_start.json",
        records / "match_pilot_invocations.jsonl",
        ror_dir / "matches_pilot.parquet",
        records / "match_pilot_manifest.json",
        ror_dir / "archive_pilot.jsonl",
        *l3.report_outputs("pilot"),
    ]
    assert {str(f.name): oct(mode(f)) for f in once} == {str(f.name): "0o444" for f in once}
    assert not [f for f in toy.written() if f.endswith(".partial")]


def test_every_subcommand_refuses_on_a_dirty_tree_and_writes_nothing(toy):
    l3 = toy.l3
    toy.git(" M src/ai_diabetology/ror.py")
    with pytest.raises(SystemExit, match="Commit everything"):
        l3.main(["pilot-draw"])
    assert toy.written() == []
    toy.git("")
    l3.main(["pilot-draw"])
    before = toy.written()
    toy.git(" M config/institutions_v2_1.yaml")
    with pytest.raises(SystemExit, match="Commit everything"):
        l3.main(["match", "--set", "pilot"])
    assert toy.written() == before and toy.sent == []
    toy.git("")
    l3.main(["match", "--set", "pilot"])
    before = toy.written()
    toy.git("?? scripts/revision/new.py")
    with pytest.raises(SystemExit, match="Commit everything"):
        l3.main(["report", "--set", "pilot"])
    assert toy.written() == before


@pytest.mark.parametrize("change", [{"n_random": 21}, {"seed": 7}, {"audit": {"n": 8, "seed": 6}}])
def test_match_refuses_when_the_pilot_settings_changed_after_the_draw(toy, change):
    toy.l3.main(["pilot-draw"])
    toy.cfg["pilot"].update(change)
    toy.write_cfg()
    with pytest.raises(SystemExit, match="pilot settings changed"):
        toy.l3.main(["match", "--set", "pilot"])
    assert toy.sent == []


def test_match_refuses_when_the_unit_table_was_rewritten_after_the_draw(toy):
    toy.l3.main(["pilot-draw"])
    u = toy.units.copy()
    u.loc[0, "unit_text"] = "Changed"
    u.to_parquet(toy.units_path, index=False)
    with pytest.raises(SystemExit, match="unit table differs"):
        toy.l3.main(["match", "--set", "pilot"])
    assert toy.sent == []


def test_match_refuses_a_unit_with_several_ror_ids_before_any_request(toy):
    u = toy.units.copy()
    u.loc[3, "ror_ids_in_text"] = "03mtd9a03|00f54p054"
    u.to_parquet(toy.units_path, index=False)
    toy.l3.main(["pilot-draw"])
    with pytest.raises(SystemExit, match="unusable ROR ID"):
        toy.l3.main(["match", "--set", "pilot"])
    assert toy.sent == [] and not (toy.ror_dir / "archive_pilot.jsonl").exists()


def test_a_permanent_failure_needs_accept_errors(toy):
    l3 = toy.l3
    l3.main(["pilot-draw"])
    lab = next(t for t in toy.pilot_texts() if t.startswith("Lab"))
    toy.fail_text[lab] = 400
    with pytest.raises(SystemExit, match="1 units have status error"):
        l3.main(["match", "--set", "pilot"])
    assert not (toy.ror_dir / "matches_pilot.parquet").exists()
    assert not (toy.records / "match_pilot_manifest.json").exists()
    toy.sent.clear()
    with pytest.raises(SystemExit, match="1 units have status error"):
        l3.main(["match", "--set", "pilot"])
    assert toy.sent == []  # a 400 is final: not sent again
    l3.main(["match", "--set", "pilot", "--accept-errors"])
    m = json.loads((toy.records / "match_pilot_manifest.json").read_text())
    assert m["accept_errors"] and m["problems"]["units_with_status_error"] == 1
    assert m["problems"]["status_error_by_reason"] == {"HTTP 400": 1}
    assert len(m["problems"]["units"]) == 1


def test_a_failed_parent_fetch_blocks_the_write_until_retried(toy):
    # Fault: a parent record that failed (503) gave top_parent_rule "missing record" and status
    # matched with no error, so the write-once table was written on the first run.
    l3 = toy.l3
    l3.main(["pilot-draw"])
    toy.fail_record["00f54p054"] = 503
    with pytest.raises(SystemExit, match="units have status error or a problem"):
        l3.main(["match", "--set", "pilot"])
    assert not (toy.ror_dir / "matches_pilot.parquet").exists()
    del toy.fail_record["00f54p054"]
    toy.sent.clear()
    l3.main(["match", "--set", "pilot"])  # the resume retries the record and writes
    assert [u for u in toy.sent if "/organizations/" in u] == [
        "https://api.ror.org/v2/organizations/00f54p054"
    ]
    t = pd.read_parquet(toy.ror_dir / "matches_pilot.parquet")
    assert t["problem"].eq("").all()
    assert set(t.loc[t["status"].eq("matched"), "top_parent_rule"]) == {"followed"}


def test_record_rounds_running_out_blocks_the_write(toy):
    toy.l3.main(["pilot-draw"])
    toy.monkeypatch.setattr(toy.l3, "MAX_RECORD_ROUNDS", 0)
    with pytest.raises(SystemExit, match="record rounds ran out"):
        toy.l3.main(["match", "--set", "pilot"])


def test_a_resume_refuses_when_the_settings_changed(toy):
    # Fault: only the pilot block was hashed, so strategy or retries could change between two
    # resumes and one archive could mix single_search and multisearch answers.
    l3 = toy.l3
    l3.main(["pilot-draw"])
    lab = next(t for t in toy.pilot_texts() if t.startswith("Lab"))
    toy.fail_text[lab] = 503
    with pytest.raises(SystemExit, match="status error"):
        l3.main(["match", "--set", "pilot"])
    toy.cfg["registry"]["strategy"] = "multisearch"
    toy.write_cfg()
    toy.sent.clear()
    with pytest.raises(SystemExit, match="settings_sha256 changed since this match run started"):
        l3.main(["match", "--set", "pilot"])
    assert toy.sent == []


def test_match_refuses_archive_lines_from_another_run(toy):
    l3 = toy.l3
    l3.main(["pilot-draw"])
    lab = next(t for t in toy.pilot_texts() if t.startswith("Lab"))
    toy.fail_text[lab] = 503
    with pytest.raises(SystemExit, match="status error"):
        l3.main(["match", "--set", "pilot"])
    with (toy.ror_dir / "archive_pilot.jsonl").open("a") as f:
        f.write('{"kind": "record", "key": "0aaaaaa11", "status_code": 200, "body": {}}\n')
    del toy.fail_text[lab]
    with pytest.raises(SystemExit, match="1 archive lines do not carry this run's id"):
        l3.main(["match", "--set", "pilot"])


def test_an_archive_without_a_run_start_record_is_refused(toy):
    toy.l3.main(["pilot-draw"])
    toy.ror_dir.joinpath("archive_pilot.jsonl").write_text('{"kind": "affiliation"}\n')
    with pytest.raises(SystemExit, match="without its run-start record"):
        toy.l3.main(["match", "--set", "pilot"])


def matched(toy):
    toy.l3.main(["pilot-draw"])
    toy.l3.main(["match", "--set", "pilot"])


def test_report_refuses_an_edited_match_table(toy):
    matched(toy)
    f = toy.unlock(toy.ror_dir / "matches_pilot.parquet")
    t = pd.read_parquet(f)
    t.loc[0, "ror_name"] = "Edited after the match"
    t.to_parquet(f, index=False)
    with pytest.raises(SystemExit, match="matches_sha256 differ"):
        toy.l3.main(["report", "--set", "pilot"])
    assert not toy.l3.report_outputs("pilot")[-1].exists()


def test_report_refuses_a_changed_audit_seed(toy):
    # Fault: the audit seed and size were read fresh at the report, so the audit sample could be
    # redrawn after the match results were seen.
    matched(toy)
    toy.cfg["pilot"]["audit"]["seed"] = 6
    toy.write_cfg()
    with pytest.raises(SystemExit, match="settings_sha256"):
        toy.l3.main(["report", "--set", "pilot"])
    assert not (toy.records / "pilot_audit_100.csv").exists()


def test_report_refuses_an_archive_appended_to(toy):
    matched(toy)
    f = toy.unlock(toy.ror_dir / "archive_pilot.jsonl")
    with f.open("a") as fh:
        fh.write('{"kind": "record", "key": "0aaaaaa11", "status_code": 200, "body": {}}\n')
    with pytest.raises(SystemExit, match="archive_sha256 differ"):
        toy.l3.main(["report", "--set", "pilot"])


def test_report_refuses_without_the_periods_file(toy):
    matched(toy)
    toy.periods.unlink()
    with pytest.raises(SystemExit, match="periods file"):
        toy.l3.main(["report", "--set", "pilot"])


def test_half_written_states_are_named_with_their_fix(toy):
    # Fault: a stop between writing the matches and the manifest left a set that match refused
    # ("written already") and report refused ("Run match first"), with no way out named.
    l3 = toy.l3
    l3.main(["pilot-draw"])
    (toy.ror_dir / "matches_pilot.parquet").write_bytes(b"x")
    with pytest.raises(SystemExit, match="stopped part way.*Remove them"):
        l3.main(["match", "--set", "pilot"])
    (toy.ror_dir / "matches_pilot.parquet").unlink()
    l3.main(["match", "--set", "pilot"])
    toy.records.joinpath("pilot_overall.csv").write_text("x")
    with pytest.raises(SystemExit, match="report stopped part way"):
        l3.main(["report", "--set", "pilot"])
