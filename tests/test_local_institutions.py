"""L3 local resolution (src/ai_diabetology/local_institutions.py, scripts/revision/l3c_local.py).

No test calls a model or the network: every CLI call is a fake runner that answers from the
message, an autouse fixture makes the real CLI runner raise and points CLAUDE_BIN at a missing
file, and the ROR records are a small set written here in the v2 format. Each rule has a test
built from the fault that motivated it: the scratch test of 27 Nov 2026 (workflow wf_c00cdc44-07b;
one reader's answers shifted by one unit after item 55: the alignment check; the six wrong dump
links were multi-campus names: the family rule on University of Illinois, All India Institute of
Medical Sciences, University of Colorado; a withdrawn record, Harvard Medical School, follows its
successor; "university hospital" in two cities is two institutions), and the two reviews of the
build (27 Nov 2026): invisible and fullwidth characters in real units, miscounted copies, a
family made of a press, a foundation and a settlement association, the city of a later
organization, chained merges, re-rolled answers, and guards no test covered.
"""

import copy
import hashlib
import importlib.util
import inspect
import json
import os
import re
import signal
import socket
import stat
import subprocess
import sys
import threading
import time
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest
import yaml

from ai_diabetology import geography_v2 as geo
from ai_diabetology import labeling_v2, ror
from ai_diabetology import local_institutions as li
from ai_diabetology import ror_pass2 as rp
from ai_diabetology import websearch_l3 as wl

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config/institutions_l3b_v2_1.yaml"
PROTOCOL = ROOT / "config/protocol_v2_1.yaml"
UNITS_FILE = ROOT / "data/labels_v2/units.parquet"
# The period table the script's report reads (config/institutions_v2_1.yaml, report.periods_file):
# a git-ignored output, not in a code-only clone.
PERIODS_FILE = ROOT / "outputs_v2/analysis_v2_1/interim/a1_a2_counts/periods.csv"
needs_periods = pytest.mark.skipif(
    not PERIODS_FILE.exists(), reason="needs the A1-A2 period table (git-ignored output)"
)
TERMS = [
    "university",
    "hospital",
    "clinic",
    "institute",
    "center",
    "centre",
    "college",
    "ministry",
    "school of medicine",
    "medical school",
    "inc",
    "ltd",
    "foundation",
]
READ_FIELDS = [
    "unit_id",
    "text_start",
    "identifiable",
    "institution_name",
    "known_official_name",
    "campus_or_city",
    "country_code",
    "note",
]


@pytest.fixture(autouse=True)
def no_real_cli(monkeypatch, tmp_path):
    """No test may start the real `claude`: the readings' runner (li.cli_runner) and the
    labeling's raise, and CLAUDE_BIN points at a file that does not exist (sign-in check and
    version look-up find nothing). Tests of the process handling call li.process_runner with
    `sh` and `sleep`."""

    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to start the real CLI")

    monkeypatch.setattr(labeling_v2, "subprocess_runner", refuse)
    monkeypatch.setattr(li, "cli_runner", refuse)
    monkeypatch.setenv("CLAUDE_BIN", str(tmp_path / "no-claude-here"))
    monkeypatch.delenv("KEEP_ANTHROPIC_API_KEY", raising=False)


def text_start(text):
    """What a reader copies: the first 40 characters, whitespace collapsed, case kept."""
    return li.collapse(text)[:40].strip()


REAL_CLI_RUNNER = li.cli_runner  # taken before no_real_cli replaces it


@pytest.fixture
def real_pins(monkeypatch):
    """The pins as production computes them: the real runner in place (never called here)."""
    monkeypatch.setattr(li, "cli_runner", REAL_CLI_RUNNER)


def load_script():
    spec = importlib.util.spec_from_file_location(
        "l3c_local", ROOT / "scripts/revision/l3c_local.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def cfg():
    return yaml.safe_load(CONFIG.read_text())


@pytest.fixture(scope="module")
def lr(cfg):
    return cfg["local_resolution"]


@pytest.fixture(scope="module")
def settings(lr):
    return li.check_settings(lr)


@pytest.fixture(scope="module")
def protocol():
    return yaml.safe_load(PROTOCOL.read_text())


# --- ROR records ------------------------------------------------------------------------


def org(
    rid,
    name,
    cc,
    city,
    status="active",
    rels=(),
    types=("education",),
    aliases=(),
    labels=(),
    acronyms=(),
    subdivision="",
):
    names = [{"value": name, "types": ["ror_display", "label"], "lang": "en"}]
    names += [{"value": a, "types": ["alias"], "lang": None} for a in aliases]
    names += [{"value": x, "types": ["label"], "lang": None} for x in labels]
    names += [{"value": a, "types": ["acronym"], "lang": None} for a in acronyms]
    geo = {"country_code": cc, "name": city, "country_subdivision_name": subdivision}
    return {
        "id": f"https://ror.org/{rid}",
        "status": status,
        "types": list(types),
        "names": names,
        "locations": [{"geonames_details": geo}],
        "relationships": [{"type": t, "id": f"https://ror.org/{i}", "label": ""} for t, i in rels],
        "links": [],
        "admin": {"last_modified": {"date": "2026-11-01"}},
    }


RECORDS = [
    # University of Illinois: Urbana-Champaign holds the alias "University of Illinois"
    org(
        "047426m28",
        "University of Illinois Urbana-Champaign",
        "US",
        "Urbana",
        aliases=["University of Illinois"],
        acronyms=["UIUC"],
        rels=[("parent", "05e94g991")],
    ),
    org(
        "02mpq6x41",
        "University of Illinois Chicago",
        "US",
        "Chicago",
        aliases=["University of Illinois at Chicago"],
        acronyms=["UIC"],
        rels=[("parent", "05e94g991")],
    ),
    org(
        "05e94g991",
        "University of Illinois System",
        "US",
        "Urbana",
        rels=[("child", "047426m28"), ("child", "02mpq6x41")],
    ),
    org(
        "03jhe7195",
        "University of Illinois Hospital & Health Sciences System",
        "US",
        "Chicago",
        types=["healthcare"],
    ),
    # All India Institute of Medical Sciences: New Delhi and other institutes; ROR files the
    # Bibinagar institute under Hyderabad
    org(
        "02dwcqs71",
        "All India Institute of Medical Sciences",
        "IN",
        "New Delhi",
        aliases=["AIIMS Delhi"],
        acronyms=["AIIMS"],
    ),
    org(
        "029mnbn96",
        "All India Institute of Medical Sciences Bhubaneswar",
        "IN",
        "Bhubaneswar",
        aliases=["AIIMS Bhubaneswar"],
    ),
    org("02ys8pq62", "All India Institute of Medical Sciences Raipur", "IN", "Raipur"),
    org("05e15a779", "All India Institute of Medical Sciences Jodhpur", "IN", "Jodhpur"),
    org(
        "0bibina01",
        "All India Institute of Medical Sciences Bibinagar",
        "IN",
        "Hyderabad",
        subdivision="Telangana",
    ),
    # University of Colorado: the system holds the alias "University of Colorado"
    org(
        "00jc20583",
        "University of Colorado System",
        "US",
        "Boulder",
        aliases=["University of Colorado"],
        acronyms=["CU"],
    ),
    org(
        "03wmf1y16",
        "University of Colorado Anschutz",
        "US",
        "Aurora",
        aliases=["University of Colorado Anschutz Medical Campus"],
    ),
    org("006jjmw19", "University of Colorado Hospital", "US", "Aurora", types=["healthcare"]),
    org("02ttsq026", "University of Colorado Boulder", "US", "Boulder"),
    # withdrawn records: one successor, two successors
    org(
        "03wevmz92",
        "Harvard Medical School",
        "US",
        "Boston",
        status="withdrawn",
        rels=[("successor", "03vek6s52")],
    ),
    org("03vek6s52", "Harvard University", "US", "Cambridge"),
    org("0harvpr01", "Harvard University Press", "US", "Cambridge", types=["company"]),
    org(
        "0ddddd044",
        "Old Split Institute",
        "GB",
        "Leeds",
        status="inactive",
        rels=[("successor", "0eeeee055"), ("successor", "0fffff066")],
    ),
    org("0eeeee055", "North Split Institute", "GB", "Leeds"),
    org("0fffff066", "South Split Institute", "GB", "Leeds"),
    # two active records of one name in one country
    org("0aaaaaa11", "Saint Mary Hospital", "GB", "Leeds", types=["healthcare"]),
    org("0bbbbbb22", "St. Mary Hospital", "GB", "London", types=["healthcare"]),
    org("0ccccc033", "Alpha University", "GB", "London"),
    org("0alphax44", "Alpha Universityx", "GB", "Leeds"),
    # families whose prefix records are not campuses (the review's real cases, shortened)
    org("000e0be47", "Northwestern University", "US", "Evanston"),
    org(
        "022mm5v69",
        "Northwestern University Settlement Association",
        "US",
        "Chicago",
        types=["nonprofit"],
    ),
    org("056d84691", "Karolinska Institutet", "SE", "Stockholm"),
    org("0kiinno01", "Karolinska Institutet Innovations", "SE", "Solna", types=["company"]),
    org("0207yh398", "Shandong University", "CN", "Jinan"),
    org("04hyzq608", "Shandong University of Science and Technology", "CN", "Qingdao"),
    org("04gyf1771", "University of California Irvine", "US", "Irvine"),
    org(
        "0uciora01",
        "University of California Irvine Medical Center",
        "US",
        "Orange",
        types=["healthcare"],
    ),
    org("0goyang01", "National Cancer Center", "KR", "Goyang-si", types=["healthcare"]),
    # a generic name held by one record in another city
    org("0womens01", "Women's Hospital", "US", "Ann Arbor", types=["healthcare"]),
    # a record whose own name is written in capitals
    org("01sjwvz98", "RIKEN", "JP", "Wako", types=["facility"]),
    # a campus named by a place that is not its geonames city (the L8 parser reads it)
    org("0betain01", "Beta Institute", "GB", "Manchester"),
    org("0betali01", "Beta Institute Liverpool", "GB", "Bootle"),
    # numbered centers
    org("0cic14360", "Centre d'Investigation Clinique 1436", "FR", "Toulouse"),
    org("0cic14020", "Centre d'Investigation Clinique 1402", "FR", "Poitiers"),
]


@pytest.fixture(scope="module")
def dump():
    out = {ror.short_id(r["id"]): r for r in RECORDS}
    assert "" not in out and len(out) == len(RECORDS)  # every made-up ID is a valid ROR ID
    return out


@pytest.fixture(scope="module")
def index(dump):
    return li.build_index(dump)


@pytest.fixture(scope="module")
def terms():
    return li.term_words(TERMS)


# --- Settings, prompts, command ----------------------------------------------------------


def test_the_decided_settings_are_the_ones_implemented(lr, settings):
    assert lr["status"] == "decided"
    assert settings["model"] == "claude-opus-5-5" and settings["effort"] == "high"
    assert settings["batch_size"] == 100 and settings["concurrency"] == 4
    assert settings["seeds"] == {"r1": 20261240, "r2": 20261241, "settle": 20261242}
    assert li.MERGE_SEEDS == {"merge1": 20261243, "merge2": 20261244}  # checked by resolve
    assert li.human_split(50, li.VALIDATION_STRATA) == {
        "first_round": 17,
        "offline_ror": 17,
        "local": 16,
    }
    assert dict(lr["validation"]["strata"]) == {
        "first_round": 100,
        "offline_ror": 100,
        "local": 100,
    }


def test_settings_that_differ_are_refused(lr):
    bad = json.loads(json.dumps(lr))
    bad["reading"]["tools"] = "WebSearch"
    with pytest.raises(li.GuardError, match="tools"):
        li.check_settings(bad)
    bad = json.loads(json.dumps(lr))
    bad["reading"]["readings"]["r2"]["seed"] = 20261240
    with pytest.raises(li.GuardError, match="distinct"):
        li.check_settings(bad)


def test_the_command_has_no_tools_and_the_right_model_and_effort(protocol, settings):
    cli = protocol["labeling"]["cli"]
    spec = li.reading_spec("r1", Path("/nonexistent/r1"), cli, settings)
    cmd = spec.command
    assert cmd[cmd.index("--model") + 1] == "claude-opus-5-5"
    assert cmd[cmd.index("--effort") + 1] == "high"
    assert cmd[cmd.index("--tools") + 1] == ""
    assert not any(c.startswith(("--allowedTools", "--allowed-tools")) for c in cmd)
    assert cmd[cmd.index("--permission-mode") + 1] == "dontAsk"
    assert "--fallback-model" not in cmd and "--json-schema" in cmd
    schema = json.loads(cmd[cmd.index("--json-schema") + 1])
    item = schema["properties"]["answers"]["items"]
    assert item["required"] == ["id", *READ_FIELDS[1:]]
    assert item["additionalProperties"] is False
    merge = li.reading_spec("merge1", Path("/nonexistent/m1"), cli, settings).command
    mitem = json.loads(merge[merge.index("--json-schema") + 1])["properties"]["answers"]["items"]
    assert mitem["required"] == ["id", "a_start", "b_start", "same", "reason"]


@pytest.mark.parametrize(
    "flags",
    [
        ["--tools", "WebSearch,WebFetch", "--permission-mode", "dontAsk"],
        ["--tools", "", "--allowedTools", "WebSearch", "--permission-mode", "dontAsk"],
        ["--tools", "", "--permission-mode", "default"],
        ["--tools", "", "--permission-mode", "dontAsk", "--dangerously-skip-permissions"],
    ],
)
def test_a_command_with_tools_or_other_permissions_is_refused(flags):
    cli = {"binary": "claude", "extra_flags": flags}
    with pytest.raises(li.GuardError):
        li.reading_command(cli, "claude-opus-5-5", "high", "prompt", {"type": "object"})


@pytest.mark.parametrize("role", ["read", "settle", "merge"])
def test_prompts_name_every_field_and_hold_no_email(role):
    text = li.system_prompt(role)
    assert not ror.has_email(text)
    fields = li.MERGE_FIELDS if role == "merge" else li.answer_fields(READ_FIELDS, role)
    for f in fields:
        assert f"`{f}`" in text, f
    assert "JSON" in text and "40 characters" in text and "never fewer than 30" in text


@pytest.mark.parametrize("role", ["read", "settle"])
@pytest.mark.parametrize(
    "phrase",
    [
        "a university, a hospital, a company, a government agency or an independent research",
        "also when it is a university hospital",
        "a center or institute inside a university or hospital",
        "Keep the school or faculty only when the text names no host",
        "University of Illinois Chicago",
        "All India Institute of Medical Sciences Bhubaneswar",
        "Expand an abbreviation only when the text itself makes it unambiguous",
        "only when you are confident",
    ],
)
def test_reading_prompts_state_the_level_rules(role, phrase):
    assert phrase in " ".join(li.system_prompt(role).split())


def test_run_reading_has_no_default_runner():
    """A test that forgot its fake runner once ran the `claude` on the PATH."""
    param = inspect.signature(li.run_reading).parameters["runner"]
    assert param.default is inspect.Parameter.empty
    assert not hasattr(li, "subprocess_runner")


# --- Masking and the visible text -----------------------------------------------------------


def test_email_text_is_masked_before_anything_is_written_or_sent():
    pat = li.rp.term_pattern(TERMS)
    t, what = li.mask_text(
        "Department of Medicine, Alpha University, London, UK. Electronic address: "
        "someone.name@alpha.ac.uk.test",
        pat,
    )
    assert not ror.has_email(t) and "email" in what and "@" not in t
    assert t.startswith("Department of Medicine, Alpha University")
    t, what = li.mask_text("Alpha University (H.A.), London", pat)
    assert "[initials]" in t and "H.A." not in t
    t, _ = li.mask_text("Smith Jones, PhD, Alpha University, London", pat)
    assert t.startswith("[name], PhD") and "Smith" not in t
    t, what = li.mask_text("UnIC@RISE, Alpha University", pat)  # no dotted domain: a unit name
    assert t.startswith("UnIC@RISE") and not what
    t, what = li.mask_text("Alpha University, London \uff20 alpha.ac.uk", pat)  # fullwidth @
    assert "\uff20" not in t and not ror.has_email(t)
    with pytest.raises(li.GuardError):
        li.render_read_message([{"id": "1", "text": "Alpha University a.b@alpha.ac.uk.test"}])


def test_a_name_before_is_a_role_and_a_phone_number_are_masked():
    """Ten real texts named a person in the form '<name> is a <role> in/at <organization>'; one
    kept a phone number. The names here are made up."""
    pat = li.rp.term_pattern(TERMS)
    t, what = li.mask_text(
        "Alex Q. Sample is a doctoral student in the Department of Topic, Alpha University", pat
    )
    assert t.startswith("[name] is a doctoral student") and "Sample" not in t and "name" in what
    t, _ = li.mask_text(
        "[initials] Sample is an internal medicine house officer, Alpha Clinic", pat
    )
    assert "Sample" not in t
    t, what = li.mask_text("Alpha University, London, UK. Tel: +44 20 7946 0000", pat)
    assert "7946" not in t and "[phone]" in t and "phone" in what
    t, _ = li.mask_text("Alpha University Hospital is a teaching hospital, London", pat)
    assert t.startswith("Alpha University Hospital is")  # an organization term: not a name
    t, _ = li.mask_text("Alpha Hospital, Shenzhen, China. Alex Sample is working on it", pat)
    assert t == "Alpha Hospital, Shenzhen, China. [name] is working on it"  # the country stays


@pytest.mark.parametrize(
    "raw, visible",
    [
        (
            "\u200fCollege of Medicine, Example University",
            "College of Medicine, Example University",
        ),
        ("Directed Genomics, \u115f, USA", "Directed Genomics, , USA"),
        (
            "\uff08 610041\uff09 Department of Topic\uff0c A \uff06 B",
            "( 610041) Department of Topic, A & B",
        ),
        ("Example Center, Ho\u0337rsholm, Denmark", "Example Center, Hørsholm, Denmark"),
        ("Alpha\u00a0University,\u200b  London", "Alpha University, London"),
    ],
)
def test_visible_text_removes_invisible_and_fullwidth_forms(raw, visible):
    assert li.visible_text(raw) == visible


# --- Alignment check (the scratch test's reviewer A pattern; the reviews' probes) -------------

FIELDS = li.answer_fields(READ_FIELDS, "read")


def batch(n=80):
    return [
        {
            "id": str(i + 1),
            "unit_id": f"u{i + 1:03d}",
            "text": f"Department of Topic {i + 1},   Institution Number {i + 1} University, "
            f"City {i + 1}, Country",
        }
        for i in range(n)
    ]


def answer(item, **kw):
    a = {
        "id": item["id"],
        "text_start": text_start(item["text"]),
        "identifiable": True,
        "institution_name": f"Institution Number {item['id']} University",
        "known_official_name": "",
        "campus_or_city": "",
        "country_code": "GB",
        "note": "",
    }
    a.update(kw)
    return a


def test_a_correct_batch_passes_the_alignment_check():
    items = batch()
    records, errors = li.validate_read_answers(
        {"answers": [answer(i) for i in items]}, items, FIELDS
    )
    assert errors == [] and [r["id"] for r in records] == [i["id"] for i in items]


def test_the_one_unit_shift_of_reviewer_a_fails_the_check():
    """Reviewer A of the scratch test gave 199 answers for 200 units: from the 56th answer on,
    each answer carried the ID of the next unit and the content of the one before it."""
    items = batch()
    shifted = []
    for k, it in enumerate(items[:-1]):
        owner = items[k] if k < 55 else items[k + 1]  # the ID written
        shifted.append(answer(it, id=owner["id"]))  # the content read
    records, errors = li.validate_read_answers({"answers": shifted}, items, FIELDS)
    assert records == []
    assert "1 ids missing (first: ['56'])" in errors
    misaligned = [e for e in errors if "text_start" in e]
    assert len(misaligned) == len(items) - 56
    assert misaligned[0].startswith("id 57:")
    # the same shift with every ID present (the last unit's ID given to the skipped content)
    full = shifted + [answer(items[-1], id="56")]
    full[-1]["text_start"] = text_start(items[-1]["text"])
    _, errors = li.validate_read_answers({"answers": full}, items, FIELDS)
    assert not any("missing" in e for e in errors)
    assert len([e for e in errors if "text_start" in e]) == len(items) - 55


def test_a_missing_or_extra_unit_fails_the_check():
    items = batch(10)
    ans = [answer(i) for i in items]
    _, errors = li.validate_read_answers({"answers": ans[:-1]}, items, FIELDS)
    assert errors == ["1 ids missing (first: ['10'])"]
    extra = [*ans, answer({"id": "11", "text": "Another unit"})]
    _, errors = li.validate_read_answers({"answers": extra}, items, FIELDS)
    assert errors == ["unexpected id '11'"]
    _, errors = li.validate_read_answers({"answers": [*ans, ans[0]]}, items, FIELDS)
    assert errors == ["duplicate id 1"]


def test_text_start_collapses_whitespace_and_keeps_case():
    items = batch(3)
    ans = [answer(i) for i in items]
    ans[0]["text_start"] = "  " + ans[0]["text_start"].replace(" ", "\n  ") + " "
    assert li.validate_read_answers({"answers": ans}, items, FIELDS)[1] == []
    ans[1]["text_start"] = ans[1]["text_start"].lower()
    assert li.validate_read_answers({"answers": ans}, items, FIELDS)[1] == [
        "id 2: text_start is not its item's (an answer for another item?)"
    ]


@pytest.mark.parametrize("n", [30, 39, 41, 45, 70])
def test_a_miscounted_copy_of_its_own_text_passes(n):
    """Exact 40-character equality failed a whole batch for one miscounted copy."""
    items = batch(2)
    ans = [answer(i) for i in items]
    ans[0]["text_start"] = li.collapse(items[0]["text"])[:n]
    assert li.validate_read_answers({"answers": ans}, items, FIELDS)[1] == []


def test_an_ellipsis_passes_and_a_short_or_foreign_copy_fails():
    items = batch(2)
    ans = [answer(i) for i in items]
    ans[0]["text_start"] = text_start(items[0]["text"]) + "..."
    ans[1]["text_start"] = text_start(items[1]["text"]) + "\u2026"
    assert li.validate_read_answers({"answers": ans}, items, FIELDS)[1] == []
    ans[0]["text_start"] = li.collapse(items[0]["text"])[:29]
    _, errors = li.validate_read_answers({"answers": ans}, items, FIELDS)
    assert errors == ["id 1: text_start is not its item's (an answer for another item?)"]
    short = [{"id": "1", "unit_id": "u1", "text": "Department of Medicine"}]
    ok = [answer(short[0], text_start="Department of Medicine")]
    assert li.validate_read_answers({"answers": ok}, short, FIELDS)[1] == []
    ok[0]["text_start"] = "Department of Medici"
    assert li.validate_read_answers({"answers": ok}, short, FIELDS)[1] != []


@pytest.mark.parametrize(
    "text, copy",
    [
        (
            "\u200fCollege of Medicine, Example University, Riyadh",
            "College of Medicine, Example University",
        ),
        (
            "Directed Genomics, \u115f, USA, and Example Company Ltd",
            "Directed Genomics, , USA, and Ex",
        ),
        (
            "\uff08 610041\uff09 Department of Topic, Example Hospital",
            "( 610041) Department of Topic, E",
        ),
        (
            "Example Center, Ho\u0337rsholm, Denmark and more text",
            "Example Center, Hørsholm, Denmark",
        ),
        (
            "Example Center, Ho\u0337rsholm, Denmark and more text",
            "Example Center, Horsholm, Denmark",
        ),
        (
            "Hôpital Necker\u2013Enfants Malades, Paris, France",
            "Hopital Necker-Enfants Malades, Pa",
        ),
        (
            "King\u2019s College Hospital, London, United Kingdom",
            "King's College Hospital, London, U",
        ),
    ],
)
def test_harmless_unicode_does_not_fail_the_check(text, copy):
    """18 real units in 17 of 162 r1 batches held a right-to-left mark, Hangul fillers, fullwidth
    punctuation or a combining overlay in their first 40 characters; the visible copy failed."""
    pat = li.rp.term_pattern(TERMS)
    stored = li.mask_text(text, pat)[0]
    items = [{"id": "1", "unit_id": "u1", "text": stored}]
    for c in (copy, text_start(stored), li.collapse(text)[:40]):
        assert (
            li.validate_read_answers({"answers": [answer(items[0], text_start=c)]}, items, FIELDS)[
                1
            ]
            == []
        ), c


@pytest.mark.skipif(not UNITS_FILE.exists(), reason="the unit table is not on this machine")
def test_real_units_with_unusual_characters_pass_when_copied_as_seen(cfg):
    units = pd.read_parquet(UNITS_FILE, columns=["unit_id", "unit_text"])

    def unusual(t):
        return any(
            unicodedata.category(c) in ("Cf", "Mn")
            or c in "\u115f\u1160\u3164\uffa0"
            or 0xFF00 <= ord(c) <= 0xFFEF
            for c in t[:60]
        )

    odd = units.loc[units["unit_text"].map(unusual)]
    assert len(odd) >= 18
    pat = li.rp.term_pattern(cfg["second_pass"]["organization_terms"])
    for raw in odd["unit_text"]:
        stored = li.mask_text(raw, pat)[0]
        assert not any(unicodedata.category(c) == "Cf" for c in stored)
        assert not any(c in "\u115f\u1160\u3164\uffa0" for c in stored)
        if li.visible_text(raw) != stored:
            continue  # masking changed the start
        seen = li.collapse(stored)[:40]
        dropped = "".join(
            c for c in li.collapse(raw) if unicodedata.category(c) not in ("Cf", "Mn")
        )
        for c in (seen, li.collapse(raw)[:40], dropped[:40]):
            assert li.start_matches(c, stored), (raw[:50], c)


def test_merge_answers_copy_both_names():
    """A key that is name A in many pairs of one batch (up to 29 in the real candidates) let a
    shifted answer pass when only name A was copied."""
    items = [
        {
            "id": "1",
            "pair_id": "p00001",
            "country_code": "GB",
            "a": {"name": "Riverside Clinic", "examples": []},
            "b": {"name": "Riverside Clinic Leeds", "examples": []},
        },
        {
            "id": "2",
            "pair_id": "p00002",
            "country_code": "GB",
            "a": {"name": "Riverside Clinic", "examples": []},
            "b": {"name": "Riverside Clinic North", "examples": []},
        },
    ]
    good = [
        {
            "id": "1",
            "a_start": "Riverside Clinic",
            "b_start": "Riverside Clinic Leeds",
            "same": True,
            "reason": "one clinic",
        },
        {
            "id": "2",
            "a_start": "Riverside Clinic",
            "b_start": "Riverside Clinic North",
            "same": False,
            "reason": "two",
        },
    ]
    records, errors = li.validate_merge_answers({"answers": good}, items)
    assert errors == [] and records[0]["b_start"] == "Riverside Clinic Leeds"
    swapped = [dict(good[0], id="2"), dict(good[1], id="1")]
    _, errors = li.validate_merge_answers({"answers": swapped}, items)
    assert [e for e in errors if "a_start" in e] == []  # name A is the same in both pairs
    assert len([e for e in errors if "b_start" in e]) == 2


# --- Batches: no two items of a batch share their start --------------------------------------


def test_batches_keep_texts_with_one_start_apart_and_hold_every_unit_once():
    """48 of 162 real r1 batches held two texts with the same first 40 characters ('Department
    of Endocrinology and Metaboli' three times in one), which no copy tells apart."""

    def units_with(groups, n=300):
        out, i = {}, 0
        for start, k in groups:
            for _ in range(k):
                out[f"u{i:03d}"] = {"text": f"{start}, Hospital {i}, City", "candidate": ""}
                i += 1
        while i < n:
            out[f"u{i:03d}"] = {"text": f"Unit {i:03d}, Hospital {i}, City", "candidate": ""}
            i += 1
        return out

    units = units_with(
        [("Department of Endocrinology and Metabolism", 6), ("Department of Computer Science", 5)]
    )
    b1 = li.reading_batches(list(units), units, "r1", 20261240, 40)
    b2 = li.reading_batches(list(units), units, "r2", 20261241, 40)
    ids1 = [it["unit_id"] for b in b1 for it in b["items"]]
    ids2 = [it["unit_id"] for b in b2 for it in b["items"]]
    assert sorted(ids1) == sorted(ids2) == sorted(units) and ids1 != ids2
    for b in b1 + b2:
        starts = [li.start_key(it["text"]) for it in b["items"]]
        assert len(starts) == len(set(starts)) and len(b["items"]) <= 40
    assert len(b1) == len(b2) == 8  # ceil(300 / 40): no extra batch
    assert sorted(len(b["items"]) for b in b1) == [37] * 4 + [38] * 4
    # a start held by more units than there are batches opens as many batches as it needs
    big = units_with([("Department of Internal Medicine", 10)])
    bb = li.reading_batches(list(big), big, "r1", 20261240, 40)
    assert len(bb) == 10 and sum(len(b["items"]) for b in bb) == 300


def test_reading_batches_differ_by_seed_and_hold_every_unit_once():
    units = {
        f"u{i:03d}": {"text": f"Unit {i}", "candidate": "", "site_country": ""} for i in range(250)
    }
    b1 = li.reading_batches(list(units), units, "r1", 20261240, 100)
    b2 = li.reading_batches(list(units), units, "r2", 20261241, 100)
    ids1 = [it["unit_id"] for b in b1 for it in b["items"]]
    ids2 = [it["unit_id"] for b in b2 for it in b["items"]]
    assert sorted(ids1) == sorted(ids2) == sorted(units) and ids1 != ids2
    assert [len(b["items"]) for b in b1] == [84, 83, 83]
    # the labeling's seeded order, dealt in turn when no start repeats
    order = labeling_v2.make_batches(list(units), 20261240, 250)[0]["unit_ids"]
    assert [[it["unit_id"] for it in b["items"]] for b in b1] == [order[i::3] for i in range(3)]


# --- Normalization and keys -----------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, norm",
    [
        ("Universität Zürich", "universitat zurich"),
        ("Medical University of Łódź", "medical university of lodz"),
        ("Hôpital Necker\u2013Enfants Malades", "hopital necker enfants malades"),
        ("Univ. Hosp. of Leeds", "university hospital of leeds"),
        ("St. Mary's Hosp.", "saint mary s hospital"),
        ("Centre for Diabetes", "center for diabetes"),
        ("Natl Inst. of Health", "national institute of health"),
        ("The University of Tokyo", "university of tokyo"),
        ("University of the West Indies", "university of the west indies"),
        ("Klinikum rechts der Isar, D-81675 München", "klinikum rechts der isar munchen"),
        ("Leeds General Infirmary, LS1 3EX", "leeds general infirmary"),
        (
            "Peking Union Medical College Hospital, Beijing 100730",
            "peking union medical college hospital beijing",
        ),
        ("Novo Nordisk (Denmark)", "novo nordisk"),
        ("Seoul National University Hospital [SNUH]", "seoul national university hospital"),
        ("Johnson & Johnson", "johnson and johnson"),
        ("  Alpha   University,  ", "alpha university"),
        ("Centre d'Investigation Clinique 1436", "center d investigation clinique 1436"),
        ("CIC 1402", "cic 1402"),
        ("INSERM U1016", "inserm u1016"),
        ("UMR 5203, Montpellier", "umr 5203 montpellier"),
    ],
)
def test_normalization(raw, norm):
    assert li.normalize(raw) == norm


def test_numbered_centers_stay_apart(index):
    """Dropping every four-digit token made CIC 1436 and CIC 1402 one name, and 'CIC 1402' an
    empty one; the bare name was a unique hit on CIC 1436."""
    assert li.normalize("Centre d'Investigation Clinique 1436") != li.normalize(
        "Centre d'Investigation Clinique 1402"
    )
    assert li.lookup_name(index, "Centre d'Investigation Clinique 1402", "FR", []).ror_id == (
        "0cic14020"
    )
    assert li.lookup_name(index, "Centre d'Investigation Clinique", "FR", []).status == "none"


def test_cities_compare_across_suffixes_spellings_and_spaces():
    assert li.city_match("Goyang-si") == li.city_match("Goyang")
    assert li.city_match("München") == li.city_match("Munich")
    assert li.city_match("Lisboa") == li.city_match("Lisbon")
    assert li.city_match("Ha Noi") == li.city_match("Hanoi")
    assert li.city_match("Mexico City") == li.city_match("Ciudad de México")
    assert li.city_match("Seoul") != li.city_match("Busan")


def test_the_abbreviation_table_is_explicit_and_exported():
    t = li.abbreviation_table()
    assert list(t.columns) == ["token", "expansion"]
    assert dict(zip(t["token"], t["expansion"], strict=True)) == li.ABBREVIATIONS
    assert li.ABBREVIATIONS["univ"] == "university" and li.ABBREVIATIONS["st"] == "saint"


def generic_answer(**kw):
    a = {
        "unit_id": "u1",
        "identifiable": True,
        "institution_name": "University Hospital",
        "known_official_name": "",
        "campus_or_city": "",
        "country_code": "DE",
    }
    a.update(kw)
    return a


def test_a_generic_key_carries_the_city(terms):
    assert li.is_generic(li.normalize("University Hospital"), terms)
    assert li.is_generic(li.normalize("Ministry of Health"), terms)
    assert not li.is_generic(li.normalize("University Hospital Essen"), terms)
    unit = {"site_country": "DE", "text_cities": "essen", "text_city": "essen"}
    idx = li.build_index({})
    essen = li.resolve_unit(generic_answer(), unit, idx, terms)
    basel = li.resolve_unit(
        generic_answer(unit_id="u2", country_code="CH"),
        {"site_country": "CH", "text_cities": "", "text_city": "basel"},
        idx,
        terms,
    )
    essen2 = li.resolve_unit(
        generic_answer(campus_or_city="Essen"), {"site_country": "DE"}, idx, terms
    )
    assert essen["key"] == "university hospital|DE|essen" == essen2["key"]
    assert basel["key"] == "university hospital|CH|basel"
    assert essen["key_local_id"] != basel["key_local_id"]
    assert "generic_key" in essen["flags"]
    named = li.resolve_unit(
        generic_answer(institution_name="University Hospital Essen"), unit, idx, terms
    )
    assert named["key"] == "university hospital essen|DE" and not named["generic"]


def test_the_readers_city_comes_before_the_text_city(terms):
    """The reader's city is tried first, then with the text's cities (B6: the reader's value
    alone lost links when it was a campus or a district)."""
    unit = {"site_country": "DE", "text_cities": "bonn", "text_city": "bonn"}
    row = li.resolve_unit(generic_answer(campus_or_city="Essen"), unit, li.build_index({}), terms)
    assert row["key"] == "university hospital|DE|essen" and row["cities"] == "essen|bonn"
    row = li.resolve_unit(generic_answer(), unit, li.build_index({}), terms)
    assert row["key"] == "university hospital|DE|bonn" and row["cities"] == "bonn"


@pytest.mark.parametrize(
    "name, cities",
    [
        ("National Institute of Pharmaceutical Education and Research", ("Mohali", "Guwahati")),
        ("Government Medical College", ("Surat", "Pune")),
        ("Veterans Administration Medical Center", ("Houston", "Iowa City")),
        ("Hospital of Traditional Chinese Medicine", ("Hangzhou", "Wuhan")),
    ],
)
def test_descriptive_names_shared_by_many_institutions_are_keyed_with_their_city(name, cities, cfg):
    """These keys pooled institutions in different cities (10 NIPER units in four cities, 18
    Government Medical College units)."""
    terms = li.term_words(cfg["second_pass"]["organization_terms"])
    rows = [
        li.resolve_unit(
            generic_answer(institution_name=name, campus_or_city=c, country_code="IN"),
            {"site_country": "IN"},
            li.build_index({}),
            terms,
        )
        for c in cities
    ]
    assert rows[0]["generic"] and rows[0]["key"] != rows[1]["key"]


def test_local_id_is_loc_and_ten_hex_of_the_key():
    lid = li.local_id("riverside clinic|GB")
    assert li.LOCAL_ID.match(lid) and lid == li.local_id("riverside clinic|GB")


# --- The candidate's cities ---------------------------------------------------------------------


@pytest.fixture(scope="module")
def vocab(cfg):
    return li.vocabulary(cfg["second_pass"]["organization_terms"], ["Department of Medicine"])


def test_the_city_of_a_later_organization_is_not_the_units(vocab):
    """'..., AIIMS, Bibinagar, ...; ..., Dr S N Medical College, Jodhpur' linked to AIIMS
    Jodhpur: every city mention from the chosen segment to the end counted."""
    text = (
        "Department of Pharmacology, All India Institute of Medical Sciences, Bibinagar, "
        "Telangana, India; Department of Physiology, Dr S N Medical College, Jodhpur, "
        "Rajasthan, India"
    )
    c = li.rule_candidate(text, vocab)
    assert c.name == "All India Institute of Medical Sciences"
    assert "jodhpur" not in c.cities and c.city != "jodhpur"


def test_the_chosen_organizations_city_counts_and_an_earlier_one_does_not(vocab):
    c = li.rule_candidate("Peking University, Beijing, China", vocab)
    assert c.cities == ("beijing",) and c.city == "beijing"
    c = li.rule_candidate(
        "Department of Medicine, Shanghai, Peking University, Beijing, China", vocab
    )
    assert (c.name, c.cities, c.city) == ("Peking University", ("beijing",), "beijing")
    c = li.rule_candidate(
        "Peking University Third Hospital, Beijing, China; Fudan University, Shanghai, China", vocab
    )
    assert c.cities == ("beijing",)  # the later organization's Shanghai is not the unit's


def test_the_readers_city_alone_decides_the_family_member(index, terms):
    """The text's cities may name another campus; the reader's campus_or_city decides."""
    unit = {"site_country": "IN", "text_cities": "new delhi", "text_city": "new delhi"}
    ans = generic_answer(
        institution_name="All India Institute of Medical Sciences",
        campus_or_city="Bhubaneswar",
        country_code="IN",
    )
    assert li.resolve_unit(ans, unit, index, terms)["ror_id"] == "029mnbn96"
    ans["campus_or_city"] = ""
    assert li.resolve_unit(ans, unit, index, terms)["ror_id"] == "02dwcqs71"


def test_bibinagar_unit_does_not_link_to_another_campus(index, terms, vocab):
    text = (
        "Department of Pharmacology, All India Institute of Medical Sciences, Bibinagar, "
        "Telangana, India; Department of Physiology, Dr S N Medical College, Jodhpur, "
        "Rajasthan, India"
    )
    c = li.rule_candidate(text, vocab)
    unit = {"site_country": "IN", "text_cities": "|".join(c.cities), "text_city": c.city}
    ans = generic_answer(
        institution_name="All India Institute of Medical Sciences",
        campus_or_city="Bibinagar",
        country_code="IN",
    )
    row = li.resolve_unit(ans, unit, index, terms)
    assert row["ror_id"] != "05e15a779"
    ans["campus_or_city"] = ""
    row = li.resolve_unit(ans, unit, index, terms)
    assert row["ror_id"] != "05e15a779"


# --- The offline lookup and the family rule -------------------------------------------------


def look(index, name, cc, *cities):
    return li.lookup_name(index, name, cc, cities)


def test_family_rule_university_of_illinois(index):
    r = look(index, "University of Illinois", "US", "urbana")
    assert (r.ror_id, r.family_rule) == ("047426m28", "city_equal")
    # Chicago: the campus is the one campus member there; the hospital system is no campus
    r = look(index, "University of Illinois", "US", "chicago")
    assert (r.ror_id, r.family_rule) == ("02mpq6x41", "member_in_city")
    assert "03jhe7195" in r.prefix_only and "03jhe7195" not in r.family
    r = look(index, "University of Illinois Chicago", "US", "chicago")
    assert r.ror_id == "02mpq6x41"
    r = look(index, "University of Illinois System", "US", "urbana")
    assert (r.ror_id, r.family_rule) == ("05e94g991", "")


def test_family_rule_all_india_institute_of_medical_sciences(index):
    r = look(index, "All India Institute of Medical Sciences", "IN", "bhubaneswar")
    assert (r.ror_id, r.family_rule) == ("029mnbn96", "member_in_city")
    r = look(index, "All India Institute of Medical Sciences", "IN", "new delhi")
    assert (r.ror_id, r.family_rule) == ("02dwcqs71", "city_equal")
    r = look(index, "All India Institute of Medical Sciences", "IN")
    assert r.ror_id == "" and r.family_rule == "no_member_in_city"
    assert (
        look(index, "All India Institute of Medical Sciences Raipur", "IN", "raipur").ror_id
        == "02ys8pq62"
    )


def test_family_rule_university_of_colorado(index):
    # the system (Boulder) never takes an Aurora unit; in Aurora the campus is the one campus
    # member (the hospital is no campus)
    r = look(index, "University of Colorado", "US", "aurora")
    assert (r.ror_id, r.family_rule) == ("03wmf1y16", "member_in_city")
    r = look(index, "University of Colorado Anschutz Medical Campus", "US", "aurora")
    assert r.ror_id == "03wmf1y16"
    # the decided family rule keeps a matched record in the unit's city, a System record too
    # (F3: B9's give-way to CU Boulder changed the decided rule without a decision; it is put to
    # the first author with Drexel and Copenhagen University Hospital, which the give-way sent to
    # a child)
    r = look(index, "University of Colorado", "US", "boulder")
    assert (r.ror_id, r.family_rule) == ("00jc20583", "city_equal")
    r = look(index, "University of Colorado", "US", "denver")
    assert r.ror_id == "" and r.family_rule == "no_member_in_city"
    # the reading's known name is tried when the written name gives no link
    link, tries = li.lookup_answer(
        index,
        {
            "institution_name": "University of Colorado",
            "known_official_name": "University of Colorado Anschutz Medical Campus",
        },
        "US",
        ["denver"],
    )
    assert link.ror_id == "03wmf1y16" and [f for f, _ in tries] == [
        "institution_name",
        "known_official_name",
    ]


@pytest.mark.parametrize(
    "name, cc, city, want",
    [
        ("Northwestern University", "US", "chicago", "000e0be47"),
        ("Karolinska Institutet", "SE", "solna", "056d84691"),
        ("Shandong University", "CN", "qingdao", "0207yh398"),
        ("University of California Irvine", "US", "orange", "04gyf1771"),
        ("Harvard University", "US", "boston", "03vek6s52"),
    ],
)
def test_records_that_only_share_the_leading_words_are_no_campus_family(
    index, name, cc, city, want
):
    """On the real units the family rule linked 109 of 129 unmatched Northwestern units to the
    Northwestern University Settlement Association, Karolinska with Solna to a company, Shandong
    University with Qingdao to another university, UC Irvine with Orange to its medical
    center, and gave Harvard University no link in 79 of 83 units (its family: a press)."""
    r = look(index, name, cc, city)
    assert (r.ror_id, r.family_rule) == (want, "") and r.prefix_only


def test_a_campus_named_by_a_place_the_parser_knows_counts(index):
    r = look(index, "Beta Institute", "GB", "bootle")
    assert (r.ror_id, r.family_rule) == ("0betali01", "member_in_city")
    assert look(index, "Beta Institute", "GB", "manchester").family_rule == "city_equal"


def test_family_cities_compare_with_the_admin_suffix_dropped(index):
    r = look(index, "National Cancer Center", "KR", "Goyang")
    assert r.ror_id == "0goyang01"


def test_a_family_name_must_continue_after_a_space(index):
    assert "0alphax44" not in index.family("alpha university", "GB")
    r = look(index, "Alpha University", "GB", "leeds")
    assert (r.ror_id, r.family_rule) == ("0ccccc033", "")


def test_a_withdrawn_record_follows_its_one_successor(index):
    r = look(index, "Harvard Medical School", "US", "boston")
    assert (r.status, r.successor_rule, r.ror_id) == ("inactive", "followed", "03vek6s52")


def test_an_inactive_record_with_two_successors_is_kept_and_flagged(index, terms):
    """B14 (F16): decided r4 keeps a split record and flags it; the code gave no link."""
    r = look(index, "Old Split Institute", "GB", "leeds")
    assert (r.status, r.successor_rule, r.ror_id) == ("inactive", "several successors", "0ddddd044")
    row = li.resolve_unit(
        generic_answer(institution_name="Old Split Institute", country_code="GB"),
        {"site_country": "GB"},
        index,
        terms,
    )
    assert row["ror_id"] == "0ddddd044" and "inactive_several_successors" in row["flags"]


def test_ambiguous_names_take_the_record_in_the_units_city(index):
    """A1 (3), RM7: of several active records of the name, the one in the unit's city when
    exactly one is (flag link_by_city); without a city, no link."""
    r = look(index, "St Mary Hospital", "GB", "leeds")  # "St." and "Saint" normalize alike
    assert r.status == "ambiguous" and r.matched == "0aaaaaa11|0bbbbbb22"
    assert (r.ror_id, r.found_by) == ("0aaaaaa11", "by_city")
    r = look(index, "St Mary Hospital", "GB")
    assert r.status == "ambiguous" and r.ror_id == ""
    assert look(index, "St Mary Hospital", "GB", "york").ror_id == ""
    assert look(index, "Alpha University", "US", "london").status == "none"  # other country
    assert look(index, "Alpha University", "", "london").status == "no_country"


def test_a_name_with_one_record_in_the_country_links_whatever_the_city(index):
    """The decided accept rule: one active record of the name in the country. A city test for
    generic names was tried and dropped: on the real units it blocked national institutions
    (National Cancer Institute, Rockville; National Research Council, Bologna)."""
    assert look(index, "Women's Hospital", "US", "ann arbor").ror_id == "0womens01"
    assert look(index, "National Cancer Center", "KR", "seoul").ror_id == "0goyang01"


def test_acronyms_never_link(index):
    assert look(index, "UIUC", "US", "urbana").status == "acronym_name"
    assert look(index, "AIIMS", "IN", "new delhi").ror_id == ""
    r = look(index, "Uiuc", "US", "urbana")  # not written as an acronym, equal only to one
    assert (r.status, r.ror_id) == ("acronym_only", "")
    link, tries = li.lookup_answer(
        index,
        {"institution_name": "UIC", "known_official_name": "University of Illinois Chicago"},
        "US",
        ["chicago"],
    )
    assert tries[0][1].status == "acronym_name" and link.ror_id == "02mpq6x41"


def test_a_record_whose_own_name_is_in_capitals_links(index):
    """RIKEN's ror_display is 'RIKEN': 12 unmatched units named it and none could link."""
    assert look(index, "RIKEN", "JP", "wako").ror_id == "01sjwvz98"
    assert look(index, "RIKEN", "DE").status == "acronym_name"


# --- Agreement, settle, final answers ---------------------------------------------------------


def rec(identifiable=True, name="Alpha University", cc="GB", **kw):
    r = {
        "identifiable": identifiable,
        "institution_name": name if identifiable else "",
        "known_official_name": "",
        "campus_or_city": "",
        "country_code": cc if identifiable else "",
        "note": "",
    }
    r.update(kw)
    return r


def test_agreement_logic():
    assert li.readings_agree(rec(False), rec(False))
    assert li.readings_agree(rec(name="The Alpha University"), rec(name="alpha university,"))
    assert li.readings_agree(rec(cc="UK"), rec(cc="GB"))
    assert not li.readings_agree(rec(), rec(cc="US"))
    assert not li.readings_agree(rec(), rec(False))
    assert not li.readings_agree(rec(), rec(name="Alpha University Hospital"))
    a = li.agreement(
        {"u1": rec(), "u2": rec(False), "u3": rec()},
        {"u1": rec(), "u2": rec(False), "u3": rec(cc="US")},
    )
    assert (a["units"], a["agree"], a["disagree"], a["both_not_identifiable"]) == (3, 2, 1, 1)
    assert a["both_identifiable_same_name_country_differs"] == 1


def test_final_answers_take_the_agreed_answer_or_the_settle_reading():
    r1 = {
        "u1": rec(known_official_name="Alpha University", campus_or_city=""),
        "u2": rec(),
        "u3": rec(known_official_name="A"),
        "u4": rec(False),
        "u5": rec(campus_or_city="Essen"),
    }
    r2 = {
        "u1": rec(campus_or_city="London"),
        "u2": rec(name="Beta Clinic"),
        "u3": rec(known_official_name="B"),
        "u4": rec(False),
        "u5": rec(campus_or_city="Bonn"),
    }
    with pytest.raises(li.GuardError, match="disagreements"):
        li.final_answers(r1, r1, r2, {})
    with pytest.raises(li.GuardError, match="disagreements"):
        li.final_answers(list(r1), r1, r2, {"u2": rec(name="Beta Clinic")})  # u5: two cities
    settle = {"u2": rec(name="Beta Clinic"), "u5": rec(campus_or_city="Bonn")}
    final = li.final_answers(list(r1), r1, r2, settle, {"u2": "r2"}).set_index("unit_id")
    assert final.loc["u1", "known_official_name"] == "Alpha University"
    assert final.loc["u1", "campus_or_city"] == "London" and final.loc["u1", "source"] == "agree"
    assert final.loc["u2", "source"] == "settle" and final.loc["u2", "settle_matches"] == "r2"
    # OD-1: both known names are kept for the lookup
    assert final.loc["u3", "known_official_name"] == "A"
    assert final.loc["u3", "known_official_name_r2"] == "B"
    assert "known_name_disagree" in final.loc["u3", "flags"]
    assert not final.loc["u4", "identifiable"]
    # A4 (1): agreed name and country but two cities: settled; r2's city matched
    assert final.loc["u5", "source"] == "settle" and final.loc["u5", "campus_or_city"] == "Bonn"
    assert final.loc["u5", "settle_matches"] == "r2" and "settled_city" in final.loc["u5", "flags"]


def test_settle_batches_show_both_readings_in_a_seeded_order():
    units = {
        f"u{i}": {"text": f"Unit text {i}", "candidate": "", "site_country": "GB"}
        for i in range(30)
    }
    r1 = {u: rec() for u in units}
    r2 = {u: rec(name="Other") for u in units}
    b1 = li.settle_batches(list(units), units, r1, r2, 20261242, 100)
    b2 = li.settle_batches(list(units), units, r1, r2, 20261242, 100)
    assert b1 == b2
    order = [it["a_is"] for b in b1 for it in b["items"]]
    assert set(order) == {"r1", "r2"}
    it = b1[0]["items"][0]
    shown_a = it["readings"][0]["institution_name"]
    assert shown_a == ("Alpha University" if it["a_is"] == "r1" else "Other")
    msg = li.render_settle_message(b1[0]["items"])
    assert msg.count("\nA: ") == msg.count("\nB: ") == 30


# --- Merge candidates and groups ---------------------------------------------------------------


def entries(rows):
    cols = ["key", "name", "name_norm", "country_code", "city", "generic", "n_units"]
    df = pd.DataFrame(rows, columns=cols)
    df["local_id"] = df["key"].map(li.local_id)
    df["units"] = [[] for _ in range(len(df))]
    df["examples"] = [[] for _ in range(len(df))]
    df["flags"] = ""
    return df


def test_merge_candidates_by_the_three_tests():
    e = entries(
        [
            (
                "zhejiang university hospital|CN",
                "x",
                "zhejiang university hospital",
                "CN",
                "",
                0,
                1,
            ),
            ("zhejiang university|CN", "x", "zhejiang university", "CN", "", 0, 3),
            ("kings college clinic|GB", "x", "kings college clinic", "GB", "", 0, 1),
            ("king s college clinic|GB", "x", "king s college clinic", "GB", "", 0, 1),
            ("riverside clinic north|GB", "x", "riverside clinic north", "GB", "", 0, 1),
            ("riverside clinic north east|GB", "x", "riverside clinic north east", "GB", "", 0, 1),
            ("clinic|GB", "x", "clinic", "GB", "", 0, 1),
            ("university hospital|DE|essen", "x", "university hospital", "DE", "essen", 1, 2),
            ("university hospital|DE|bonn", "x", "university hospital", "DE", "bonn", 1, 2),
            ("university hospital|DE|", "x", "university hospital", "DE", "", 1, 1),
            ("zhejiang university|US", "x", "zhejiang university", "US", "", 0, 1),
        ]
    )
    pairs = {(p["key_a"], p["key_b"]): p["tests"] for p in li.merge_candidates(e)}
    assert pairs[("zhejiang university hospital|CN", "zhejiang university|CN")] == "subset"
    assert pairs[("king s college clinic|GB", "kings college clinic|GB")] == "equal_without_spaces"
    assert pairs[("riverside clinic north east|GB", "riverside clinic north|GB")] == "subset"
    assert "clinic|GB" not in {k for pair in pairs for k in pair}  # one token: never a subset
    # one generic name: never paired (the city-less key was a hub joining Essen and Bonn)
    assert not any(k[0].startswith("university hospital|DE") for k in pairs)
    assert not any(k[0].endswith("|US") or k[1].endswith("|US") for k in pairs)
    ids = [p["pair_id"] for p in li.merge_candidates(e)]
    assert ids == sorted(ids) and len(ids) == len(set(ids))


def test_a_subset_pair_is_found_whichever_key_comes_first():
    """The scratch prototype only looked from the lower index, so a superset listed first
    could miss its subset."""
    e = entries(
        [
            (
                "aaa first affiliated hospital of zeta university|CN",
                "x",
                "first affiliated hospital of zeta university",
                "CN",
                "",
                0,
                1,
            ),
            ("zz zeta university|CN", "x", "zeta university", "CN", "", 0, 1),
        ]
    )
    assert len(li.merge_candidates(e)) == 1


def pair(pid, a, b):
    return {"pair_id": pid, "country_code": "GB", "key_a": a, "key_b": b, "tests": "subset"}


YES = {"same": True, "reason": "one institution"}
NO = {"same": False, "reason": "two institutions"}


def test_merge_groups_need_both_readings_and_take_the_largest_key():
    keys = [
        "a clinic|GB",
        "a clinic leeds|GB",
        "b hospital|GB",
        "b hospital leeds|GB",
        "c centre|GB",
        "c centre leeds|GB",
        "c centre leeds north|GB",
    ]
    n_units = {
        "a clinic|GB": 2,
        "a clinic leeds|GB": 5,
        "b hospital|GB": 3,
        "b hospital leeds|GB": 1,
        "c centre|GB": 2,
        "c centre leeds|GB": 2,
        "c centre leeds north|GB": 1,
    }
    pairs = [
        pair("p1", "a clinic leeds|GB", "a clinic|GB"),
        pair("p2", "b hospital leeds|GB", "b hospital|GB"),
        pair("p3", "c centre leeds|GB", "c centre|GB"),
        pair("p4", "c centre leeds north|GB", "c centre leeds|GB"),
        pair("p5", "c centre leeds north|GB", "c centre|GB"),
    ]
    m1 = {p["pair_id"]: YES for p in pairs}
    m2 = {**m1, "p2": NO}
    key_map, merges, decisions, conflicts = li.merge_groups(keys, n_units, pairs, m1, m2)
    assert (
        key_map["a clinic|GB"] == key_map["a clinic leeds|GB"] == li.local_id("a clinic leeds|GB")
    )  # the most units
    assert key_map["b hospital|GB"] != key_map["b hospital leeds|GB"]  # only one said same
    assert key_map["c centre leeds north|GB"] == li.local_id("c centre leeds|GB")  # tie: smaller
    assert set(merges["member_key"]) == {"a clinic|GB", "c centre|GB", "c centre leeds north|GB"}
    row = merges.set_index("member_key").loc["a clinic|GB"]
    assert row["merge1_reasons"] == "one institution" == row["merge2_reasons"]
    assert decisions["merged"].tolist() == [True, False, True, True, True]
    assert conflicts.empty
    with pytest.raises(li.GuardError, match="lack a merge answer"):
        li.merge_groups(keys, n_units, pairs, m1, {"p1": YES})


def test_merges_do_not_chain_through_a_third_key():
    """Union-find joined a and c through b although both readings called a and c different;
    'university of illinois' was both-same with the Chicago and the Urbana keys, which were
    never paired."""
    keys = ["a|GB", "b|GB", "c|GB"]
    n = {k: 1 for k in keys}
    pairs = [pair("p1", "a|GB", "b|GB"), pair("p2", "b|GB", "c|GB"), pair("p3", "a|GB", "c|GB")]
    m = {"p1": YES, "p2": YES, "p3": NO}
    key_map, merges, decisions, conflicts = li.merge_groups(keys, n, pairs, m, m)
    assert len(set(key_map.values())) == 3 and merges.empty
    assert len(conflicts) == 1 and json.loads(conflicts.loc[0, "keys"]) == ["a|GB", "b|GB", "c|GB"]
    assert conflicts.loc[0, "pairs_not_both_same"] == "p3"
    assert not decisions["merged"].any() and decisions["group_conflict"].all()
    hub = ["university of illinois|US", "uic|US", "uiuc|US"]
    hp = [
        pair("h1", "uic|US", "university of illinois|US"),
        pair("h2", "uiuc|US", "university of illinois|US"),
    ]
    hm = {"h1": YES, "h2": YES}
    key_map, merges, _, conflicts = li.merge_groups(hub, {k: 1 for k in hub}, hp, hm, hm)
    assert len(set(key_map.values())) == 3 and conflicts.loc[0, "pairs_not_read"] == 1


# --- Assemble ----------------------------------------------------------------------------------


def first_row(uid, status="unresolved", source="", rid="", name="", cc="", city="", top=""):
    r = {c: "" for c in ror.MATCH_COLUMNS}
    r.update(
        unit_id=uid,
        status=status,
        source=source,
        ror_id=rid,
        ror_name=name,
        country_code=cc,
        city=city,
        top_parent_id=top or rid,
        successor_rule="active" if rid else "",
        top_parent_rule="self" if rid else "",
    )
    return r


def resolved_row(uid, identifiable=True, rid="", key="", name="", cc="GB", city=""):
    row = {c: "" for c in li.RESOLVED_COLUMNS}
    row.update(
        unit_id=uid,
        identifiable=identifiable,
        ror_id=rid,
        key=key,
        key_local_id=li.local_id(key) if key else "",
        institution_name=name,
        country_code=cc,
        cities=city,
        generic=False,
        flags="",
    )
    return row


def test_assemble_precedence_and_every_unit_once(dump):
    first = pd.DataFrame(
        [
            first_row(
                "u1", "matched", "affiliation", "0ccccc033", "Alpha University", "GB", "London"
            ),
            first_row(
                "u2",
                "matched",
                "direct_ror_id",
                "02mpq6x41",
                "University of Illinois Chicago",
                "US",
                "Chicago",
                top="05e94g991",
            ),
            first_row("u3"),
            first_row("u4"),
            first_row("u5"),
            first_row("u6"),
            first_row("u7"),
        ]
    )
    resolved = pd.DataFrame(
        [
            resolved_row("u3", rid="029mnbn96"),
            resolved_row("u4", key="riverside clinic|GB", name="Riverside Clinic", city="leeds"),
            resolved_row(
                "u5", key="riverside clinic leeds|GB", name="Riverside Clinic Leeds", city="leeds"
            ),
            resolved_row("u6", identifiable=False),
            resolved_row("u7", rid="047426m28"),  # a campus whose top parent is its system
        ]
    )
    # one unit each: the tie goes to the smaller key (" " sorts before "|")
    key_map = {
        "riverside clinic|GB": li.local_id("riverside clinic leeds|GB"),
        "riverside clinic leeds|GB": li.local_id("riverside clinic leeds|GB"),
    }
    pubs = {"u4": {"p1", "p2"}, "u5": {"p2"}}
    table, registry = li.assemble(
        first,
        resolved,
        key_map,
        {"u6": "department of medicine"},
        dump,
        lambda us: len(set().union(*(pubs[u] for u in us))),
        {"riverside clinic|GB": "key_spans_cities"},
    )
    t = table.set_index("unit_id")
    assert t["route"].to_dict() == {
        "u1": "first_round",
        "u2": "direct_id",
        "u3": "offline_ror",
        "u4": "local",
        "u5": "local",
        "u6": "not_identifiable",
        "u7": "offline_ror",
    }
    assert t.loc["u2", "top_parent_id"] == "05e94g991"
    assert t.loc["u3", "institution_id"] == "029mnbn96" and t.loc["u3", "country_code"] == "IN"
    assert t.loc["u7", "top_parent_id"] == "05e94g991"  # ror.top_parent over the dump
    assert t.loc["u3", "top_parent_id"] == "029mnbn96"
    assert t.loc["u4", "institution_id"] == t.loc["u5", "institution_id"]
    assert "local_id_merged" in t.loc["u4", "flags"] and "key_spans_cities" in t.loc["u4", "flags"]
    assert not t.loc["u5", "flags"]
    assert t.loc["u6", "institution_name"] == "department of medicine"
    assert pd.isna(t.loc["u6", "institution_id"]) and t.loc["u6", "id_kind"] == "none"
    assert len(registry) == 1 and registry.loc[0, "n_units"] == 2 and registry.loc[0, "n_pubs"] == 2
    assert registry.loc[0, "merged_from"] == li.local_id("riverside clinic|GB")
    assert registry.loc[0, "local_key"] == "riverside clinic leeds|GB"
    assert registry.loc[0, "flags"] == "key_spans_cities"
    assert list(table.columns) == li.UNIT_INSTITUTION_COLUMNS
    assert list(registry.columns) == li.REGISTRY_COLUMNS
    with pytest.raises(li.GuardError, match="no resolved row"):
        li.assemble(first, resolved.iloc[:3], key_map, {}, dump, len)
    with pytest.raises(li.GuardError, match="matched in the first round"):
        li.assemble(
            first,
            pd.concat([resolved, pd.DataFrame([resolved_row("u1", False)])]),
            key_map,
            {},
            dump,
            len,
        )


def test_an_offline_link_to_a_first_round_id_takes_the_first_rounds_fields(dump):
    first = pd.DataFrame(
        [
            first_row(
                "u1",
                "matched",
                "affiliation",
                "0ccccc033",
                "Alpha University (GB)",
                "GB",
                "Greater London",
            ),
            first_row("u2"),
        ]
    )
    resolved = pd.DataFrame([resolved_row("u2", rid="0ccccc033")])
    table, _ = li.assemble(first, resolved, {}, {}, dump, len)
    t = table.set_index("unit_id")
    assert t.loc["u2", "institution_name"] == "Alpha University (GB)"
    assert t.loc["u2", "city"] == "Greater London"


@pytest.mark.skipif(
    not (ROOT / "data/labels_v2/ror/matches_all.parquet").exists(),
    reason="the first-round table is not on this machine",
)
def test_every_one_of_the_61610_units_appears_once():
    first = pd.read_parquet(ROOT / "data/labels_v2/ror/matches_all.parquet")
    assert len(first) == 61610
    left = first.loc[first["status"].ne("matched"), "unit_id"]
    resolved = pd.DataFrame([resolved_row(u, identifiable=False) for u in left])
    table, registry = li.assemble(first, resolved, {}, {}, {}, len)
    assert len(table) == 61610 and table["unit_id"].is_unique
    assert set(table["unit_id"]) == set(first["unit_id"])
    assert (table["route"] == "not_identifiable").sum() == len(left) == 16156
    assert registry.empty


# --- Validation draw ---------------------------------------------------------------------------


def draw_table():
    rows = [
        {
            "unit_id": f"u{r[0]}{i:04d}",
            "route": r,
            "institution_id": "x",
            "id_kind": "ror",
            "institution_name": "n",
            "country_code": "GB",
            "city": "",
        }
        for r in ("first_round", "offline_ror", "local", "direct_id")
        for i in range(400)
    ]
    return pd.DataFrame(rows)


STRATA = {"first_round": 100, "offline_ror": 100, "local": 100}
TEST_IDS = [f"uo{i:04d}" for i in range(200)] + [f"ul{i:04d}" for i in range(150)]


def test_validation_draw_is_reproducible_stratified_and_leaves_out_the_test_units():
    table = draw_table()
    d1, h1 = li.validation_draw(table, TEST_IDS, STRATA, 20261227, 50, 20261228)
    d2, h2 = li.validation_draw(table, TEST_IDS, STRATA, 20261227, 50, 20261228)
    pd.testing.assert_frame_equal(d1, d2)
    pd.testing.assert_frame_equal(h1, h2)
    assert d1["route"].value_counts().to_dict() == STRATA
    assert not set(d1["unit_id"]) & set(TEST_IDS)
    assert h1["route"].value_counts().to_dict() == {
        "first_round": 17,
        "offline_ror": 17,
        "local": 16,
    }
    assert set(h1["unit_id"]) <= set(d1["unit_id"])
    assert d1["route"].tolist() != sorted(d1["route"])  # shuffled, not grouped by route
    d3, _ = li.validation_draw(table, TEST_IDS, STRATA, 1, 50, 20261228)
    assert set(d3["unit_id"]) != set(d1["unit_id"])
    blind = li.blind_items(d1.head(3), {u: "text" for u in d1["unit_id"]}, {})
    assert list(blind.columns) == li.BLIND_COLUMNS
    assert not {"route", "unit_id", "institution_id", "id_kind"} & set(blind.columns)


def test_validation_draw_does_not_depend_on_the_tables_row_order():
    table = draw_table()
    d1, h1 = li.validation_draw(table, TEST_IDS, STRATA, 20261227, 50, 20261228)
    shuffled = table.sample(frac=1, random_state=7).reset_index(drop=True)
    d2, h2 = li.validation_draw(shuffled, TEST_IDS, STRATA, 20261227, 50, 20261228)
    assert d1["unit_id"].tolist() == d2["unit_id"].tolist()
    assert h1["unit_id"].tolist() == h2["unit_id"].tolist()


def test_blind_local_items_show_the_same_fields_as_ror_items(dump):
    drawn = pd.DataFrame(
        [
            {
                "item": "v001",
                "unit_id": "u1",
                "institution_id": "02mpq6x41",
                "id_kind": "ror",
                "institution_name": "University of Illinois Chicago",
                "country_code": "US",
                "city": "Chicago",
            },
            {
                "item": "v002",
                "unit_id": "u2",
                "institution_id": "LOC-0123456789",
                "id_kind": "local",
                "institution_name": "Riverside Clinic",
                "country_code": "GB",
                "city": "Leeds",
            },
        ]
    )
    b = li.blind_items(drawn, {"u1": "t1", "u2": "t2"}, dump).set_index("item")
    assert b.loc["v001", "types"] == "education" and b.loc["v001", "parent_names"]
    assert b.loc["v002", "types"] == "healthcare"
    assert li.name_type("Alpha University") == "education" and li.name_type("Beta Ltd") == "company"


# --- Running a reading with a fake CLI ------------------------------------------------------------


def cli_json(answers, **extra):
    out = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": "",
        "structured_output": {"answers": answers},
        "modelUsage": {"claude-opus-5-5": {"outputTokens": 900, "costUSD": 0.6}},
        "total_cost_usd": 0.6,
        "duration_ms": 60000,
        "session_id": "fake",
        "num_turns": 3,
        "usage": {
            "input_tokens": 10,
            "output_tokens": 900,
            "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0},
        },
        "permission_denials": [],
    }
    out.update(extra)
    return json.dumps(out)


BLOCK = re.compile(r"^\[(\d+)\] (.*)$", re.M)
USAGE_JSON = json.dumps(
    {
        "type": "result",
        "subtype": "error",
        "is_error": True,
        "result": "You've hit your usage limit",
    }
)
OVERLOADED_JSON = json.dumps(
    {
        "type": "result",
        "subtype": "error",
        "is_error": True,
        "result": "API Error: overloaded",
        "api_error_status": 529,
    }
)


def read_answers(stdin):
    return [
        {
            "id": i,
            "text_start": text_start(t),
            "identifiable": True,
            "institution_name": "Alpha University",
            "known_official_name": "",
            "campus_or_city": "London",
            "country_code": "GB",
            "note": "",
        }
        for i, t in BLOCK.findall(stdin)
    ]


def fake_cli(behavior=("ok",)):
    """A runner answering every item of a reading message. `behavior` is a list of kinds per
    call (the last repeats) or a function of the message: ok | shift (the reviewer A pattern)
    | usage | overloaded | other_model | denial | web | is_error | no_models | no_web_count."""
    calls = []

    def runner(cmd, stdin, cwd, timeout):
        calls.append(stdin)
        if callable(behavior):
            kind = behavior(stdin)
        else:
            kind = behavior[min(len(calls), len(behavior)) - 1]
        if kind == "usage":
            return 1, USAGE_JSON, ""
        if kind == "overloaded":
            return 1, OVERLOADED_JSON, ""
        ans = read_answers(stdin)
        blocks = BLOCK.findall(stdin)
        if kind == "shift":
            for k in range(len(ans)):
                ans[k]["text_start"] = f"Not the text of item {k} at all, but of another one"
            for k in range(1, len(ans)):
                ans[k]["text_start"] = text_start(blocks[k - 1][1])
        extra = {}
        if kind == "other_model":
            extra["modelUsage"] = {"claude-other-model": {"outputTokens": 9}}
        if kind == "denial":
            extra["permission_denials"] = [{"tool_name": "WebSearch"}]
        if kind == "web":
            extra["usage"] = {
                "server_tool_use": {"web_search_requests": 2, "web_fetch_requests": 0}
            }
        if kind == "is_error":
            extra.update(is_error=True, subtype="error_during_execution")
        if kind == "no_models":
            extra["modelUsage"] = {}
        if kind == "no_web_count":
            extra["usage"] = {"input_tokens": 10, "output_tokens": 900}
        return 0, cli_json(ans, **extra), ""

    return runner, calls


def reading_stage(tmp_path, settings, protocol, n=5, size=100, text=None):
    units = {
        f"u{i:03d}": {
            "text": text(i) if text else f"Department {i}, Alpha University, London, UK",
            "candidate": "Alpha University",
            "site_country": "GB",
        }
        for i in range(n)
    }
    stage = tmp_path / "r1"
    for b in li.reading_batches(list(units), units, "r1", 20261240, size):
        li.wl.write_json(stage / "batches" / f"{b['batch_id']}.json", b)
    spec = li.reading_spec("r1", stage, protocol["labeling"]["cli"], settings)
    return spec, li.run_settings(protocol, 1)


def quiet(sleeps=None):
    return {
        "sleep": (sleeps.append if sleeps is not None else (lambda s: None)),
        "log": lambda m: None,
    }


def log_of(spec):
    return [json.loads(x) for x in (spec.stage_dir / "log.jsonl").read_text().splitlines()]


def test_a_shifted_batch_is_rerun_once_then_failed_and_pauses(tmp_path, settings, protocol):
    spec, rs = reading_stage(tmp_path, settings, protocol)
    runner, calls = fake_cli(["shift", "shift"])
    out = li.run_reading(spec, rs, runner=runner, **quiet())
    assert len(calls) == 2 and out["failed"] == 1 and out["paused"]
    log = log_of(spec)
    assert [e.get("status") for e in log if "batch_id" in e] == ["invalid_output"] * 2
    assert any("text_start" in e for e in log[0]["errors"])
    runner, calls = fake_cli(["ok"])
    out = li.run_reading(spec, rs, runner=runner, retry_failed=True, **quiet())
    assert out["done"] == 1 and li.reading_complete(spec.stage_dir)
    answers = li.load_answers(spec.stage_dir)
    assert set(answers) == {f"u{i:03d}" for i in range(5)}
    assert (spec.stage_dir / "attempts" / "r1b0001.a3.stdin.txt").exists()
    entry = [e for e in log_of(spec) if e.get("status") == "ok"][-1]
    assert entry["models_used"] == ["claude-opus-5-5"] and entry["duration_ms"] == 60000
    assert li.verify_reading(spec)["labels_verified"] == 1


def test_a_usage_limit_pauses_without_counting_a_failure(tmp_path, settings, protocol):
    spec, rs = reading_stage(tmp_path, settings, protocol)
    runner, calls = fake_cli(["usage"])
    out = li.run_reading(spec, rs, runner=runner, **quiet())
    assert out["paused"]
    assert len(calls) == 1 and out.get("failed", 0) == 0
    assert not (spec.stage_dir / "failed").exists()


@pytest.mark.parametrize(
    "kind", ["other_model", "denial", "web", "is_error", "no_models", "no_web_count"]
)
def test_a_call_with_another_model_a_tool_or_an_error_fails_the_output_check(
    tmp_path, settings, protocol, kind
):
    """no_models, no_web_count: the model check passed a call whose JSON recorded no model, and
    the web check a call that recorded no count (the settings: accepted only when the model is
    among those its usage records, and it made no web request)."""
    spec, rs = reading_stage(tmp_path, settings, protocol)
    runner, calls = fake_cli([kind])
    out = li.run_reading(spec, rs, runner=runner, **quiet())
    assert out.get("failed") == 1 and len(calls) == 2
    errors = [e["errors"][0] for e in log_of(spec) if e.get("status") == "invalid_output"]
    want = {
        "other_model": "model mismatch",
        "denial": "tool use attempted",
        "web": "web requests",
        "is_error": "CLI reported an error",
        "no_models": "model mismatch",
        "no_web_count": "no web-request count",
    }[kind]
    assert all(want in e for e in errors), errors


def test_one_batch_in_162_failing_twice_does_not_pause_and_two_do(tmp_path, settings, protocol):
    """The labeling's rule: pause when more than 1% of batches fail twice."""
    text = lambda i: f"Unit {i:03d} {'FAIL' if i in (7, 9) else 'fine'}, Alpha University"  # noqa: E731
    spec, rs = reading_stage(tmp_path / "one", settings, protocol, n=162, size=1, text=text)
    only7 = lambda m: "shift" if "Unit 007 FAIL" in m else "ok"  # noqa: E731
    out = li.run_reading(spec, rs, runner=fake_cli(only7)[0], **quiet())
    assert out.get("failed") == 1 and not out["paused"] and out["done"] == 161
    spec, rs = reading_stage(tmp_path / "two", settings, protocol, n=162, size=1, text=text)
    both = lambda m: "shift" if "FAIL" in m else "ok"  # noqa: E731
    out = li.run_reading(spec, rs, runner=fake_cli(both)[0], **quiet())
    assert out.get("failed") == 2 and out["paused"] and out.get("done", 0) < 160


def test_retry_failed_starts_the_count_anew(tmp_path, settings, protocol):
    text = lambda i: f"Unit {i:03d} {'FAIL' if i == 3 else 'fine'}, Alpha University"  # noqa: E731
    spec, rs = reading_stage(tmp_path, settings, protocol, n=100, size=1, text=text)
    fail3 = lambda m: "shift" if "FAIL" in m else "ok"  # noqa: E731
    out = li.run_reading(spec, rs, runner=fake_cli(fail3)[0], **quiet())
    assert out["failed"] == 1 and not out["paused"]  # 1 of 100 is not more than 1%
    runner, calls = fake_cli(fail3)
    out = li.run_reading(spec, rs, runner=runner, retry_failed=True, **quiet())
    assert len(calls) == 2 and out["failed"] == 1 and not out["paused"]


def test_infra_errors_wait_then_pause(tmp_path, settings, protocol):
    spec, rs = reading_stage(tmp_path, settings, protocol)
    sleeps = []
    runner, calls = fake_cli(["overloaded"])
    out = li.run_reading(spec, rs, runner=runner, **quiet(sleeps))
    assert out["paused"] and sleeps == rs.waits and len(calls) == len(rs.waits) + 1
    assert not (spec.stage_dir / "failed").exists()


@pytest.mark.parametrize(
    "raw, code, err, want",
    [
        (
            {"is_error": True, "subtype": "error", "result": "5-hour limit reached ∙ resets 2pm"},
            1,
            "",
            "usage_limit",
        ),
        (
            {
                "is_error": True,
                "subtype": "error",
                "result": "Weekly limit reached ∙ resets Mon 9am",
            },
            1,
            "",
            "usage_limit",
        ),
        (
            {"is_error": True, "subtype": "error", "result": "You've hit your limit · resets 3pm"},
            1,
            "",
            "usage_limit",
        ),
        (
            {
                "is_error": False,
                "subtype": "success",
                "result": "Claude AI usage limit reached|1700000000",
            },
            0,
            "",
            "usage_limit",
        ),
        (
            {
                "is_error": True,
                "subtype": "error_max_budget_usd",
                "result": "",
                "usage": {"output_tokens": 503},
            },
            1,
            "",
            "",
        ),
        (
            {"is_error": True, "subtype": "error", "result": "x", "api_error_status": 529},
            1,
            "",
            "infra",
        ),
        ({"is_error": True, "subtype": "error", "result": ""}, 1, "socket hang up", "infra"),
    ],
)
def test_limit_and_infra_messages_are_told_apart(raw, code, err, want):
    """Limit messages became output failures or 33 minutes of waits; a JSON number 503 was read
    as an HTTP 503."""
    res = labeling_v2.parse_cli_output(json.dumps({"type": "result", **raw}))
    assert li.call_failure(res, code, err) == want


def test_a_stopped_run_keeps_its_count_of_output_failures(tmp_path, settings, protocol):
    """A crash after one failed attempt gave a batch a third attempt on resume."""
    spec, rs = reading_stage(tmp_path, settings, protocol)
    li.check_call_spec(spec)
    li.append_jsonl(
        spec.stage_dir / "log.jsonl", {"batch_id": "r1b0001", "status": "invalid_output"}
    )
    runner, calls = fake_cli(["shift"])
    out = li.run_reading(spec, rs, runner=runner, **quiet())
    assert len(calls) == 1 and out["failed"] == 1


def test_a_cut_log_line_does_not_swallow_the_next_entry(tmp_path):
    path = tmp_path / "log.jsonl"
    path.write_text('{"batch_id": "b1", "status": "ok", "n_ite')
    li.append_jsonl(path, {"batch_id": "b2", "status": "ok", "n_items": 3})
    entries = li.read_log(tmp_path)
    assert [e["batch_id"] for e in entries] == ["b2"]


def test_one_run_per_reading_at_a_time_and_a_stale_lock_is_removed(tmp_path, settings, protocol):
    """A killed run left run.lock behind, and every later run refused until it was removed by
    hand; a run that is going must still be refused."""
    spec, rs = reading_stage(tmp_path, settings, protocol)
    lock = spec.stage_dir / "run.lock"
    lock.write_text(json.dumps({"pid": os.getpid(), "host": socket.gethostname()}))
    with pytest.raises(li.GuardError, match="another run of r1 is going"):
        li.run_reading(spec, rs, runner=fake_cli()[0], **quiet())
    lock.write_text(json.dumps({"pid": os.getpid(), "host": "another-host.example"}))
    with pytest.raises(li.GuardError, match="another host"):
        li.run_reading(spec, rs, runner=fake_cli()[0], **quiet())
    gone = subprocess.Popen(["true"])
    gone.wait()
    lock.write_text(f"{gone.pid} 2026-11-27T10:00:00+00:00\n")  # the older form of the lock
    messages = []
    out = li.run_reading(spec, rs, runner=fake_cli()[0], sleep=lambda s: None, log=messages.append)
    assert out["done"] == 1 and not lock.exists()
    assert any(f"stale run.lock: process {gone.pid}" in m for m in messages)
    removed = [e for e in log_of(spec) if e.get("event") == "stale_lock_removed"]
    assert [e["pid"] for e in removed] == [gone.pid]
    lock.write_text("no process named here")
    with pytest.raises(li.GuardError, match="names no process"):
        li.run_reading(spec, rs, runner=fake_cli()[0], **quiet())


def test_production_runs_make_calls_and_labels_read_only(tmp_path, settings, protocol):
    spec, rs = reading_stage(tmp_path, settings, protocol)
    li.run_reading(spec, rs, runner=fake_cli()[0], read_only=True, **quiet())
    for f in [*(spec.stage_dir / "labels").glob("*"), *(spec.stage_dir / "attempts").glob("*")]:
        assert not f.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH), f


def test_a_changed_command_stops_a_resume(tmp_path, settings, protocol):
    spec, rs = reading_stage(tmp_path, settings, protocol)
    runner, _ = fake_cli(["usage"])
    li.run_reading(spec, rs, runner=runner, **quiet())
    spec.command = [*spec.command, "--verbose"]
    with pytest.raises(li.GuardError, match="changed"):
        li.run_reading(spec, rs, runner=runner, **quiet())


def test_a_settle_batch_with_a_shift_fails(tmp_path, settings, protocol):
    units = {
        f"u{i}": {
            "text": f"Unit text {i:02d} of the settle batch",
            "candidate": "",
            "site_country": "GB",
        }
        for i in range(6)
    }
    r1 = {u: rec() for u in units}
    r2 = {u: rec(name="Other") for u in units}
    stage = tmp_path / "settle"
    for b in li.settle_batches(list(units), units, r1, r2, 20261242, 100):
        li.wl.write_json(stage / "batches" / f"{b['batch_id']}.json", b)
    spec = li.reading_spec("settle", stage, protocol["labeling"]["cli"], settings)
    out = li.run_reading(
        spec, li.run_settings(protocol, 1), runner=fake_cli(["shift"])[0], **quiet()
    )
    assert out["failed"] == 1


def test_an_item_answered_in_two_label_files_stops(tmp_path):
    for b in ("b1", "b2"):
        li.wl.write_json(tmp_path / "labels" / f"{b}.json", {"records": [{"unit_id": "u1"}]})
    with pytest.raises(li.GuardError, match="answered twice"):
        li.load_answers(tmp_path)


def test_a_label_edited_or_answered_again_is_refused(tmp_path, settings, protocol):
    spec, rs = reading_stage(tmp_path, settings, protocol)
    li.run_reading(spec, rs, runner=fake_cli()[0], **quiet())
    assert li.verify_reading(spec)["labels_verified"] == 1
    label = spec.stage_dir / "labels" / "r1b0001.json"
    data = json.loads(label.read_text())
    data["records"][0]["institution_name"] = "Beta Clinic"
    label.write_text(json.dumps(data))
    with pytest.raises(li.GuardError, match="not the archived output"):
        li.verify_reading(spec)
    label.unlink()
    li.run_reading(spec, rs, runner=fake_cli()[0], **quiet())  # answered again
    with pytest.raises(li.GuardError, match="2 ok log entries"):
        li.verify_reading(spec)


def test_an_archived_input_that_is_not_the_batchs_message_is_refused(tmp_path, settings, protocol):
    spec, rs = reading_stage(tmp_path, settings, protocol)
    li.run_reading(spec, rs, runner=fake_cli()[0], **quiet())
    stdin = next((spec.stage_dir / "attempts").glob("*.stdin.txt"))
    stdin.write_text(stdin.read_text().replace("Department 1,", "Department 9,"))
    with pytest.raises(li.GuardError, match="archived input is not the batch's message"):
        li.verify_reading(spec)


def edited(fn):
    """fn with other source: what an edit of fn looks like to the stage pins."""

    def changed(*args, **kwargs):
        return fn(*args, **kwargs)  # an edited body

    return changed


def pinned_names(stage):
    return {k.split(":", 1)[1] for k in li.stage_code_items(stage)}


def pinned_keys(stage):
    return set(li.stage_code_items(stage))


LI_FILE = "src/ai_diabetology/local_institutions.py"
READ_PATH = {
    LI_FILE: [
        "render_read_message",
        "collapse",
        "_guard",
        "validate_read_answers",
        "_cover",
        "_scrub",
        "alignment_errors",
        "start_matches",
        "start_key",
        "align_form",
        "visible_text",
        "mask_text",
        "_initials_or_place",
        "PLACE_ABBREVIATIONS",
        "_INITIALS",
        "_HONORIFIC",
        "_NAME_SENTENCE",
        "_PHONE",
        "_URL",
        "_EMAIL",
        "TITLES",
        "_DEGREES",
        "rule_candidate",
        "vocabulary",
        "text_city",
        "text_cities",
        "org_window",
        "prep_normalize",
        "prep_clean_written",
        "prep_city_norm",
        "prep_is_generic",
        "prep_term_words",
        "PREP_GENERIC_WORDS",
        "PREP_ABBREVIATIONS",
        "PREP_SPECIAL_LETTERS",
        "PREP_CITY_VARIANTS",
        "PREP_LEGAL_WORDS",
        "site_countries",
        "read_items",
        "distinct_batches",
        "reading_batches",
        "read_answer_fields",
        "answer_schema",
        "system_prompt",
        "reading_command",
        "reading_spec",
        "ReadingSpec",
        "check_call_spec",
        "call_failure",
        "is_answers_text",
        "LIMIT_EXTRA",
        "INFRA_STATUS",
        "INFRA_PATTERNS",
        "USAGE_LIMIT",
        "run_reading",
        "_run_reading",
        "run_settings",
        "RunSettings",
        "prior_output_failures",
        "saved_records",
        "append_jsonl",
        "read_log",
        "process_runner",
        "cli_runner",
        "_Control",
        "_install_signals",
        "_take_lock",
        "_release_lock",
        "_same_file",
        "_lock_holder",
        "_parse_holder",
        "_pid_alive",
        "_text",
        "COUNTRY",
        "INSTITUTION_FIELDS",
        "MIN_START_CHARS",
        "KILL_AFTER_S",
        "check_settings",
        "ROLE_OF[read]",
        "PROMPT_FILES[read]",
        "ANSWER_FIELDS[read]",
        "ANSWER_BOOLEANS[read]",
        "RENDER[read]",
        "VALIDATE[read]",
    ],
    "src/ai_diabetology/labeling_v2.py": [
        "build_command",
        "parse_cli_output",
        "_parse_json_text",
        "model_matches",
        "call_env",
        "NON_SUBSCRIPTION_ENV",
        "stage_status",
        "make_batches",
        "batch_items",
        "sha256_text",
        "now",
        "CallResult",
    ],
    "src/ai_diabetology/ror.py": ["has_email", "_EMAIL"],
    "src/ai_diabetology/ror_pass2.py": ["nfc", "unit_segments", "classify", "term_pattern"],
    "src/ai_diabetology/websearch_l3.py": ["call_usage", "web_requests", "write_json", "read_log"],
    "src/ai_diabetology/geography_v2.py": ["mentions"],
}
LATER_ONLY = [
    "text_start",
    "TEXT_START_CHARS",
    "normalize",
    "clean_written",
    "city_norm",
    "city_match",
    "is_generic",
    "term_words",
    "GENERIC_WORDS",
    "ABBREVIATIONS",
    "SPECIAL_LETTERS",
    "CITY_VARIANTS",
    "LEGAL_WORDS",
    "unit_key",
    "lookup_name",
    "build_index",
    "resolve_unit",
    "merge_candidates",
    "merge_groups",
    "assemble",
    "render_settle_message",
    "settle_batches",
    "reading_key",
    "readings_agree",
    "final_answer_row",
    "final_answers",
    "verify_reading",
    "render_merge_message",
    "_side",
    "validate_merge_answers",
    "merge_answer_fields",
    "MERGE_FIELDS",
    "merge_batches",
    "MERGE_BATCH_SIZE",
    "MERGE_SEEDS",
    "pair_tests",
    "local_entries",
    "subprocess_runner",
    # the whole role tables: the read pin holds only their read entries
    "ROLE_OF",
    "PROMPT_FILES",
    "ANSWER_FIELDS",
    "ANSWER_BOOLEANS",
    "RENDER",
    "VALIDATE",
]


def test_the_read_pin_covers_the_read_path_and_nothing_later(real_pins):
    """The reading code hash left out _run_reading, COUNTRY, ror.has_email, rp.nfc, the web and
    usage counts, the environment and the runner; it held text_start, which nothing on the
    path uses, and the merge prompt's code (render_merge_message, MERGE_FIELDS), so a merge fix
    would have stopped settle-prepare and finalize."""
    keys = pinned_keys("read")
    missing = [f"{f}:{n}" for f, names in READ_PATH.items() for n in names]
    assert [k for k in missing if k not in keys] == []
    names = pinned_names("read")
    assert [n for n in LATER_ONLY if n in names] == []
    assert not hasattr(li, "text_start") and not hasattr(li, "TEXT_START_CHARS")


def test_the_settle_and_merge_pins_cover_their_own_code(real_pins):
    settle, merge = pinned_names("settle"), pinned_names("merge")
    for n in (
        "render_settle_message",
        "settle_batches",
        "readings_agree",
        "final_answer_row",
        "final_answers",
        "verify_reading",
    ):
        assert n in settle, n
    for n in ("render_merge_message", "validate_merge_answers", "MERGE_FIELDS"):
        assert n in merge, n
    # resolve writes the merge batches, so they are pinned with resolve, not at the first merge
    # run (a change between resolve and merge1 passed, and the merge pin recorded code that did
    # not make the batches)
    resolve = pinned_names("resolve")
    for n in (
        "merge_batches",
        "MERGE_BATCH_SIZE",
        "MERGE_SEEDS",
        "merge_candidates",
        "pair_tests",
        "local_entries",
        "normalize",
        "lookup_name",
    ):
        assert n in resolve, n
    assert "merge_batches" not in merge and "render_merge_message" not in resolve
    read = pinned_keys("read")
    for later in ("settle", "resolve", "merge"):
        assert not (pinned_keys(later) & read), later
    assert "render_read_message" not in settle | merge and "merge_groups" not in merge | resolve


def test_every_covered_item_is_part_of_its_stage_pin():
    for stage in ("read", "settle", "resolve", "merge"):
        items = li.stage_code(stage)
        base = li.pin_of(items)
        assert base == li.stage_code_sha256(stage) and len(items) > 5
        for k in items:
            assert li.pin_of({**items, k: items[k] + " "}) != base, k


def other_code(*args, **kwargs):
    return None


@pytest.mark.parametrize(
    "module, name, value",
    [
        (li, "COUNTRY", re.compile(r"^[A-Z]{2,3}$")),
        (li, "call_failure", other_code),
        (li, "_run_reading", other_code),
        (li, "prior_output_failures", other_code),
        (li, "check_call_spec", other_code),
        (li, "run_settings", other_code),
        (li, "stage_status", other_code),
        (li, "call_env", other_code),
        (li, "distinct_batches", other_code),
        (li, "_take_lock", other_code),
        (li, "PLACE_ABBREVIATIONS", frozenset()),
        (li, "MIN_START_CHARS", 20),
        (li, "PREP_GENERIC_WORDS", frozenset({"other"})),
        (li, "prep_normalize", other_code),
        (rp, "nfc", other_code),
        (ror, "has_email", other_code),
        (ror, "_EMAIL", re.compile("other")),
        (wl, "web_requests", other_code),
        (wl, "call_usage", other_code),
        (geo, "mentions", other_code),
        (labeling_v2, "_parse_json_text", other_code),
    ],
)
def test_a_change_on_the_read_path_changes_the_read_pin(
    real_pins, monkeypatch, module, name, value
):
    before = li.stage_code_sha256("read")
    monkeypatch.setattr(module, name, value)
    assert li.stage_code_sha256("read") != before


@pytest.mark.parametrize(
    "name, value, stage",
    [
        ("normalize", other_code, "resolve"),
        ("GENERIC_WORDS", frozenset(), "resolve"),
        ("ABBREVIATIONS", {}, "resolve"),
        ("CITY_VARIANTS", {}, "resolve"),
        ("SPECIAL_LETTERS", {}, "resolve"),
        ("LEGAL_WORDS", frozenset(), None),
        ("lookup_name", other_code, "resolve"),
        ("unit_key", other_code, "resolve"),
        ("resolve_unit", other_code, "resolve"),
        ("MERGE_SEEDS", {"merge1": 1, "merge2": 2}, "resolve"),
        ("merge_groups", other_code, None),
        ("render_settle_message", other_code, "settle"),
        ("readings_agree", other_code, "settle"),
        ("final_answer_row", other_code, "settle"),
        ("render_merge_message", other_code, "merge"),
        ("validate_merge_answers", other_code, "merge"),
        ("MERGE_FIELDS", ["other"], "merge"),
        ("merge_batches", other_code, "resolve"),
        ("MERGE_BATCH_SIZE", 40, "resolve"),
        ("ROLE_OF", {**li.ROLE_OF, "merge3": "merge"}, "merge"),  # a third merge reading
        ("ANSWER_BOOLEANS", {**li.ANSWER_BOOLEANS, "merge": ("same", "unsure")}, "merge"),
        ("RENDER", {**li.RENDER, "review": other_code}, None),  # a new role
        ("PROMPT_FILES", {**li.PROMPT_FILES, "review": "config/prompts/x.md"}, None),
        ("VALIDATE", {**li.VALIDATE, "settle": other_code}, "settle"),
    ],
)
def test_a_change_after_the_readings_leaves_the_read_pin(
    real_pins, monkeypatch, name, value, stage
):
    before = {s: li.stage_code_sha256(s) for s in li.CODE_ROOTS}
    monkeypatch.setattr(li, name, value)
    after = {s: li.stage_code_sha256(s) for s in li.CODE_ROOTS}
    assert after["read"] == before["read"]
    assert {s for s in after if after[s] != before[s]} == ({stage} if stage else set())


def test_stage_pins_are_the_same_in_every_process(real_pins):
    """The first scratch dry run after prepare said the reading code had changed: a frozenset's
    repr follows the process's string hash seed."""
    code = (
        "from ai_diabetology import local_institutions as li; "
        "print(' '.join(li.stage_code_sha256(s) for s in ('read', 'settle', 'resolve', 'merge')))"
    )
    out = {
        subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": str(ROOT / "src")},
        ).stdout.strip()
        for seed in ("0", "1", "2", "3")
    }
    assert out == {
        " ".join(li.stage_code_sha256(s) for s in ("read", "settle", "resolve", "merge"))
    }


def test_running_the_code_does_not_change_the_pins(real_pins, tmp_path, settings, protocol):
    """A cache filled while the code runs would change a pin between prepare and run."""
    li.clear_pin_cache()
    before = {s: li.stage_code_sha256(s) for s in li.CODE_ROOTS}
    vocab = li.vocabulary(TERMS, ["Department of Medicine, Alpha University, London, UK"])
    for t in ("Department of Medicine, Alpha University, London, UK", "Beta Clinic (J.S.), Leeds"):
        li.mask_text(t, vocab.pattern)
        li.rule_candidate(t, vocab)
    spec, rs = reading_stage(tmp_path, settings, protocol)
    li.run_reading(spec, rs, runner=fake_cli()[0], **quiet())
    li.normalize("Universität Zürich")
    li.clear_pin_cache()  # computed again from the objects as they are now
    assert {s: li.stage_code_sha256(s) for s in li.CODE_ROOTS} == before


# The prepare-time side as frozen when the round that starts the readings was committed (27 Nov
# 2026): the PREP_ tables (li._stable of each) and prep_normalize, prep_clean_written and
# prep_city_norm on five texts and on 3,000 real unit texts. Never edit a PREP_ table or prep_
# function; resolve's copies (ABBREVIATIONS, GENERIC_WORDS, CITY_VARIANTS, LEGAL_WORDS,
# SPECIAL_LETTERS, normalize, city_norm, ...) may be amended after prepare and diverge from them.
PREP_TABLES = (
    "PREP_ABBREVIATIONS",
    "PREP_SPECIAL_LETTERS",
    "PREP_POSTAL_CODES",
    "PREP_NUMBERED_WORDS",
    "PREP_GENERIC_WORDS",
    "PREP_CITY_SUFFIXES",
    "PREP_CITY_VARIANTS",
    "PREP_LEGAL_WORDS",
    "_PREP_BRACKETS",
    "_PREP_NON_ALNUM",
    "_PREP_LEAD_WORD",
    "_PREP_TRAILING_WORD",
    "_PREP_FUNCTION_WORDS",
)
PREP_TABLES_SHA = "c6892ec29dd440948b3adb0edce6cc3de3728c080ab83cff8d3d52fae8ebf0d6"
PREP_TEXTS = [
    "The Centre d'Investigation Clinique 1436, Univ. Hosp., Łódź (PL) 90-419",
    "Ludwig-Maximilians-Universität München, München",
    "INSERM U1016 & CNRS UMR 8104, Paris",
    "Goyang-si",
    "Saint Mary's Hosp. Ltd.",
]
PREP_TEXTS_SHA = "77635112524a8191388c42e4aca07a72a2146918dab7ed5aa7b4768086c0efee"
PREP_REAL_SHA = "a950b89ff54aad2ac8ac1cae2b614ad205958c18c5fc7fc7853ba009997d09da"


def sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def prep_tables_sha():
    return sha_text("\n".join(f"{n}={li._stable(getattr(li, n))}" for n in PREP_TABLES))


def prep_rows(texts):
    return "\n".join(
        f"{li.prep_normalize(t)}\t{li.prep_clean_written(t)}\t{li.prep_city_norm(t)}" for t in texts
    )


def test_the_prepare_time_copies_are_as_frozen():
    """Two tests asserted that the PREP_ tables and prep_ functions equal resolve's: the first
    amendment of ABBREVIATIONS, GENERIC_WORDS or CITY_VARIANTS failed them, and the natural repair,
    making the PREP_ copy equal again, changed the read pin and stopped r1 and r2."""
    assert prep_tables_sha() == PREP_TABLES_SHA, "a PREP_ table changed: never edit one"
    assert sha_text(prep_rows(PREP_TEXTS)) == PREP_TEXTS_SHA
    assert li.prep_normalize(PREP_TEXTS[0]) == (
        "center d investigation clinique 1436 university hospital lodz 90 419"
    )
    assert li.prep_is_generic("university hospital", li.prep_term_words(TERMS))


def test_resolves_copies_may_be_amended_after_prepare(real_pins, monkeypatch):
    """The verifier's amendment (GENERIC_WORDS plus veterans, ABBREVIATIONS plus an abbreviation,
    CITY_VARIANTS plus duesseldorf) leaves the read pin and the frozen side as they are."""
    before = li.stage_code_sha256("read")
    monkeypatch.setattr(li, "GENERIC_WORDS", li.GENERIC_WORDS | {"veterans"})
    monkeypatch.setattr(li, "ABBREVIATIONS", {**li.ABBREVIATIONS, "hospl": "hospital"})
    monkeypatch.setattr(li, "CITY_VARIANTS", {**li.CITY_VARIANTS, "duesseldorf": "dusseldorf"})
    assert li.stage_code_sha256("read") == before
    assert li.normalize("Veterans Hospl") == "veterans hospital"
    assert li.prep_normalize("Veterans Hospl") == "veterans hospl"
    assert li.city_norm("Duesseldorf") != li.prep_city_norm("Duesseldorf")
    assert prep_tables_sha() == PREP_TABLES_SHA


@pytest.mark.skipif(not UNITS_FILE.exists(), reason="the unit table is not on this machine")
def test_the_prepare_time_copies_on_the_real_units_are_as_frozen():
    texts = pd.read_parquet(UNITS_FILE, columns=["unit_text"])["unit_text"].sample(
        3000, random_state=20261127
    )
    assert sha_text(prep_rows(list(texts))) == PREP_REAL_SHA


def test_settings_with_added_reading_specifications_are_accepted(lr):
    """The lead adds specifications under reading before prepare: a "specified:" sentence on
    the alignment check (keeping "40 characters"), batches, model_check, and sentences on shows
    and level_rules. None of them may make check_settings refuse."""
    new = json.loads(json.dumps(lr))
    r = new["reading"]
    r["alignment_check"] += (
        " specified: a copy of at least 30 characters passes (the whole text when shorter)."
    )
    r["batches"] = "specified: no two units of a batch share their first 30 characters (rule 6)."
    r["model_check"] = "specified: claude-opus-5-5 among the models a call's usage records."
    r["level_rules"] += " Rule 6: take the first organization, reading from the left."
    r["shows"] = [*r["shows"], "every site country of a multi-site unit, in order"]
    r["shows_more"] = {"nested": ["a", "b"]}
    assert li.check_settings(new) == li.check_settings(lr)
    r["alignment_check"] = "each answer copies the start of its unit's text"
    with pytest.raises(li.GuardError, match="40 characters"):
        li.check_settings(new)


def test_a_later_stages_settings_are_checked_by_that_stage_only(lr):
    new = json.loads(json.dumps(lr))
    new["local_ids"]["merge_check"] = "two Opus readings decide"  # the seeds dropped
    new["validation"]["n"] = 299
    li.check_settings(new)  # the readings do not need these
    for stage in ("resolve", "merge"):
        with pytest.raises(li.GuardError, match="merge seed"):
            li.check_stage_settings(new, stage)
    with pytest.raises(li.GuardError, match="strata"):
        li.check_stage_settings(new, "validate")
    li.check_stage_settings(new, "read")
    li.check_stage_settings(new, "settle")


# --- Ctrl-C, timeouts, the retry rule, error calls ----------------------------------------------


def test_ctrl_c_stops_dispatching_kills_the_calls_and_counts_no_attempt(
    tmp_path, settings, protocol
):
    """Ctrl-C did not stop a run: the killed calls were logged as invalid_output and used up an
    attempt, every queued batch still ran, and run.lock stayed behind."""
    text = lambda i: f"Unit {i:03d} of the interrupted run, Alpha University"  # noqa: E731
    spec, rs = reading_stage(tmp_path, settings, protocol, n=6, size=1, text=text)
    rs.workers = 2
    both = threading.Barrier(2)
    calls, pids = [], tmp_path / "pids"
    pids.mkdir()

    def runner(cmd, stdin, cwd, timeout):
        calls.append(stdin)
        k = len(calls)
        both.wait(timeout=10)
        interrupt = f"kill -INT {os.getpid()}; " if k == 1 else ""
        sh = f"echo $$ > {pids}/{k}; {interrupt}exec sleep 30"
        return li.process_runner(["sh", "-c", sh], "", cwd, 60)

    messages = []
    handler = signal.getsignal(signal.SIGINT)
    t0 = time.monotonic()
    out = li.run_reading(spec, rs, runner=runner, sleep=lambda s: None, log=messages.append)
    assert time.monotonic() - t0 < 15  # not the 30 s of the calls, nor the queued batches
    assert out["interrupted"] and out["stopped"] == 2 and out["not_started"] == 4
    assert len(calls) == 2 and not (spec.stage_dir / "run.lock").exists()
    statuses = [e["status"] for e in log_of(spec) if "batch_id" in e]
    assert statuses == ["interrupted", "interrupted"]
    assert li.prior_output_failures(log_of(spec)) == {}
    assert set(labeling_v2.stage_status(spec.stage_dir).values()) == {"pending"}
    assert log_of(spec)[-1]["event"] == "run_end" and log_of(spec)[-1]["interrupted"]
    assert any("Run the same command again to resume" in m for m in messages)
    for f in pids.iterdir():
        pid = int(f.read_text())
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
    assert signal.getsignal(signal.SIGINT) is handler  # the run's handlers are removed
    # the next run takes the two stopped batches as first attempts
    out = li.run_reading(spec, rs, runner=fake_cli()[0], **quiet())
    assert out["done"] == 6 and li.reading_complete(spec.stage_dir)


def test_a_second_ctrl_c_exits_at_once(tmp_path):
    """The first Ctrl-C waits for the running calls to end; a second one must not."""
    code = f"""
import json, os, signal, sys, time
from pathlib import Path
import yaml
from ai_diabetology import local_institutions as li
cfg = yaml.safe_load(Path({str(CONFIG)!r}).read_text())
protocol = yaml.safe_load(Path({str(PROTOCOL)!r}).read_text())
settings = li.check_settings(cfg["local_resolution"])
units = {{"u1": {{"text": "Alpha University, London, UK", "candidate": "", "site_country": "GB"}}}}
stage = Path({str(tmp_path / "r1")!r})
for b in li.reading_batches(list(units), units, "r1", 20261240, 100):
    li.wl.write_json(stage / "batches" / (b["batch_id"] + ".json"), b)
spec = li.reading_spec("r1", stage, protocol["labeling"]["cli"], settings)

def runner(cmd, stdin, cwd, timeout):
    os.kill(os.getpid(), signal.SIGINT)
    time.sleep(1.5)
    os.kill(os.getpid(), signal.SIGINT)
    time.sleep(30)
    return 0, "", ""

li.run_reading(spec, li.run_settings(protocol, 1), runner=runner, log=lambda m: None)
print("not reached")
"""
    t0 = time.monotonic()
    r = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )
    assert r.returncode == 130 and time.monotonic() - t0 < 20, r.stderr
    assert "not reached" not in r.stdout and "exiting now" in r.stderr
    assert not (tmp_path / "r1" / "run.lock").exists()


def test_a_timed_out_call_returns_text_and_does_not_crash_the_run(tmp_path, settings, protocol):
    """A call that timed out after printing anything crashed the run: TimeoutExpired keeps what
    it printed as bytes, and write_text of bytes raises."""
    code, out, err = li.process_runner(["sh", "-c", "echo partial; sleep 5"], "", tmp_path, 1)
    assert (code, out, err) == (-9, "partial\n", "timed out after 1 s")
    spec, rs = reading_stage(tmp_path / "s", settings, protocol)

    def runner(cmd, stdin, cwd, timeout):
        return -9, b"partial \xe2\x80\x93 output", b"timed out after 1800 s"

    result = li.run_reading(spec, rs, runner=runner, **quiet())
    assert result["paused"]  # a timeout is waited on as infra, then the run pauses
    stdout = spec.stage_dir / "attempts" / "r1b0001.a1.stdout.json"
    assert stdout.read_text() == "partial – output"


def test_retry_failed_resets_only_failed_batches(tmp_path, settings, protocol):
    """--retry-failed gave pending batches two fresh attempts: a batch that already had one
    output failure when the run stopped got three in all."""
    spec, rs = reading_stage(tmp_path, settings, protocol, n=101, size=1)
    li.check_call_spec(spec)
    log = spec.stage_dir / "log.jsonl"
    li.wl.write_json(spec.stage_dir / "failed" / "r1b0001.json", {"batch_id": "r1b0001"})
    for e in (
        {"batch_id": "r1b0001", "status": "invalid_output"},
        {"batch_id": "r1b0001", "status": "invalid_output"},
        {"event": "batch_failed", "batch": "r1b0001"},
        {"batch_id": "r1b0001", "status": "invalid_output"},  # a stopped --retry-failed run
        {"batch_id": "r1b0002", "status": "invalid_output"},  # pending, one failure so far
    ):
        li.append_jsonl(log, e)
    runner, calls = fake_cli(["shift", "shift", "shift", "ok"])
    out = li.run_reading(spec, rs, runner=runner, retry_failed=True, **quiet())
    new = [e["batch_id"] for e in log_of(spec)[5:] if e.get("status") == "invalid_output"]
    assert new == ["r1b0001", "r1b0001", "r1b0002"] and len(calls) == 3
    assert out["failed"] == 2 and out["paused"]  # 2 of 101 batches failed twice: more than 1%


def test_an_error_call_whose_result_holds_the_answers_is_an_output_failure():
    """An error call whose result text was the answers JSON was read as infra because an
    answer's note said "national research network" (and a number 503): the batch was waited on
    and paused on every resume instead of being failed."""
    answers = {
        "answers": [
            {"id": "1", "note": "national research network", "institution_name": "Unit 503"}
        ]
    }
    raw = {
        "type": "result",
        "subtype": "error_during_execution",
        "is_error": True,
        "result": json.dumps(answers),
    }
    res = labeling_v2.parse_cli_output(json.dumps(raw))
    assert li.call_failure(res, 1, "") == "" and li.call_failure(res, 0, "") == ""
    fenced = {**raw, "result": "Here they are:\n```json\n" + json.dumps(answers) + "\n```"}
    assert li.call_failure(labeling_v2.parse_cli_output(json.dumps(fenced)), 1, "") == ""
    plain = {**raw, "result": "API Error: 503 network error"}
    assert li.call_failure(labeling_v2.parse_cli_output(json.dumps(plain)), 1, "") == "infra"
    assert li.call_failure(res, 1, "socket hang up") == "infra"  # the error stream still counts
    limit = {**raw, "result": "Claude AI usage limit reached|1700000000"}
    assert li.call_failure(labeling_v2.parse_cli_output(json.dumps(limit)), 1, "") == "usage_limit"


# --- The script, end to end (scratch mode, fake CLI, small inputs) -----------------------------

TEXTS = {
    "u01": "Department of Medicine, University of Illinois, Chicago, IL, USA",
    "u02": "Department of Biochemistry, All India Institute of Medical Sciences, Bhubaneswar, "
    "Odisha, India",
    "u03": "Harvard Medical School, Boston, MA, USA",
    "u04": "Department of Medicine",
    "u05": "Riverside Clinic, Leeds, UK",
    "u06": "Riverside Clinic Leeds, Leeds, UK",
    "u07": "Alpha University, London, UK",
    "u08": "Beta Hospital, London, UK",
}
MERGE_BLOCK = re.compile(
    r"^\[(\d+)\] country: \w+\nA: name: (.*?) \|.*?\nB: name: (.*?) \|", re.M | re.S
)


def script_fake():
    """The fake CLI for every reading: r1 and r2 name the candidate (r2 names Harvard
    University for u03), the settle reading takes A, the merge readings say same."""
    calls = []

    def runner(cmd, stdin, cwd, timeout):
        prompt = cmd[cmd.index("--system-prompt") + 1]
        reading = Path(cwd).parent.name
        calls.append(reading)
        if prompt.startswith("You check pairs"):
            ans = [
                {
                    "id": i,
                    "a_start": a[:40],
                    "b_start": b[:40],
                    "same": True,
                    "reason": "one clinic",
                }
                for i, a, b in MERGE_BLOCK.findall(stdin)
            ]
            return 0, cli_json(ans), ""
        ans = []
        settle = prompt.startswith("You settle")
        for block in stdin.split("\n\n")[1:]:
            m = re.match(r"\[(\d+)\] (.*)\ncandidate: (.*?) \| site country: (.*)", block)
            i, text, cand, site = m.groups()
            if settle:
                a = json.loads(re.search(r"^A: (.*)$", block, re.M).group(1))
                ans.append({"id": i, "text_start": text_start(text), **a})
                continue
            ident = cand != "(none)"
            name = cand if ident else ""
            if reading == "r2" and text.startswith("Harvard Medical School"):
                name = "Harvard University"
            ans.append(
                {
                    "id": i,
                    "text_start": text_start(text),
                    "identifiable": ident,
                    "institution_name": name,
                    "known_official_name": "",
                    "campus_or_city": "",
                    "country_code": site if ident and site != "(none)" else "",
                    "note": "",
                }
            )
        return 0, cli_json(ans), ""

    return runner, calls


@pytest.fixture
def script(tmp_path, monkeypatch):
    mod = load_script()
    units = pd.DataFrame({"unit_id": list(TEXTS), "unit_text": list(TEXTS.values())})
    units["unit_key"] = units["unit_text"].str.lower()
    units["n_strings"] = 1
    units["n_pubs"] = [1, 1, 2, 1, 1, 1, 1, 1]
    units["first_year"] = 2020
    units["last_year"] = 2020
    units["n_pubs_2016_2025"] = units["n_pubs"]
    units["ror_ids_in_text"] = ""
    upath = tmp_path / "units.parquet"
    units.to_parquet(upath, index=False)
    occ = pd.DataFrame(
        {
            "pmid": ["1", "1", "2", "3", "4", "5", "6", "7", "8"],
            "unit_id": ["u01", "u07", "u02", "u03", "u03", "u04", "u05", "u06", "u08"],
        }
    )
    occ["publication_year"] = 2020
    occ["string_id"] = "s"
    occ["source"] = "x"
    opath = tmp_path / "occ.parquet"
    occ.to_parquet(opath, index=False)
    first = pd.DataFrame(
        [first_row(u) for u in TEXTS if u not in ("u07", "u08")]
        + [
            first_row(
                "u07", "matched", "affiliation", "0ccccc033", "Alpha University", "GB", "London"
            ),
            first_row(
                "u08", "matched", "direct_ror_id", "0aaaaaa11", "Saint Mary Hospital", "GB", "Leeds"
            ),
        ]
    )
    mpath = tmp_path / "matches_all.parquet"
    first.to_parquet(mpath, index=False)
    cc = {
        "u01": "US",
        "u02": "IN",
        "u03": "US",
        "u04": None,
        "u05": "GB",
        "u06": "GB",
        "u07": "GB",
        "u08": "GB",
    }
    l8 = pd.DataFrame(
        {
            "unit_id": list(cc),
            "country_code": list(cc.values()),
            "status": ["resolved" if v else "none" for v in cc.values()],
            "multi_site": False,
        }
    )
    lpath = tmp_path / "l8.parquet"
    l8.to_parquet(lpath, index=False)
    tpath = tmp_path / "test_units.txt"
    tpath.write_text("u06\n")
    zpath = tmp_path / "dump.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        z.writestr("v2.16-ror-data.json", json.dumps(RECORDS))
    monkeypatch.setattr(mod, "UNITS", upath)
    monkeypatch.setattr(mod, "OCCURRENCES", opath)
    monkeypatch.setattr(mod, "MATCHES", mpath)
    monkeypatch.setattr(mod, "MATCH_MANIFEST", tmp_path / "no_manifest.json")
    monkeypatch.setattr(mod, "L8_TABLE", lpath)
    monkeypatch.setattr(mod, "TEST_UNITS", tpath)
    monkeypatch.setattr(mod, "N_TEST_UNITS", 1)
    monkeypatch.setattr(mod, "RECORDS", tmp_path / "records_prod")
    monkeypatch.setattr(mod, "ROR_DIR", tmp_path / "ror_prod")
    monkeypatch.setattr(mod, "dump_path", lambda: (zpath, mod.md5(zpath)))
    return mod


def runner_of(script, out):
    def run(*a):
        script.main([*a, "--out", str(out)])

    return run


@needs_periods
def test_script_end_to_end_in_scratch_mode(tmp_path, script, capsys, monkeypatch):
    out = tmp_path / "out"
    run = runner_of(script, out)
    run("prepare")
    pm = json.loads((out / "records/prepare_manifest.json").read_text())
    assert pm["counts"]["units"] == 6 and pm["counts"]["batches"] == {"r1": 1, "r2": 1}
    assert pm["specified"] == list(li.SPECIFIED) and pm["pins"]["read"]["settings_sha256"]
    assert pm["pins"]["read"]["code_sha256"] == li.stage_code_sha256("read")
    assert pm["stage"] == "read" and pm["config_text"] == script.CONFIG.read_text()
    assert f"{LI_FILE}:render_read_message" in pm["code_items"]["read"]
    assert (out / "data/local_v2_1/abbreviations.csv").exists()
    order = [
        [it["unit_id"] for it in json.loads(f.read_text())["items"]]
        for f in sorted((out / "data/local_v2_1").glob("r?/batches/*.json"))
    ]
    assert sorted(order[0]) == sorted(order[1]) and order[0] != order[1]  # r2: its own seed
    run("run", "--reading", "r1", "--dry-run")
    assert "--tools ''" in capsys.readouterr().out
    runner, calls = script_fake()
    script.RUNNER = runner
    for r in ("r1", "r2"):
        run("run", "--reading", r, "--skip-auth-check")
    run("settle-prepare")
    sm = json.loads((out / "records/settle_prepare_manifest.json").read_text())
    assert sm["counts"]["disagreements"] == 1
    assert sm["readings"]["r1"]["labels_verified"] == 1 and sm["readings"]["r2"]["attempts_sha256"]
    run("run", "--reading", "settle", "--skip-auth-check")
    run("finalize")
    fm = json.loads((out / "records/finalize_manifest.json").read_text())
    assert (
        set(fm["readings"]) == {"r1", "r2", "settle"} and fm["readings"]["r1"]["call_spec_sha256"]
    )
    assert fm["readings"]["r1"]["cli_versions"] == ["fake runner"]  # the binary never started
    final = pd.read_parquet(out / "data/local_v2_1/final_answers.parquet").set_index("unit_id")
    assert final.loc["u03", "source"] == "settle"
    run("resolve")
    res = pd.read_parquet(out / "data/local_v2_1/resolved.parquet").set_index("unit_id")
    assert res.loc["u01", "ror_id"] == "02mpq6x41"  # the one campus member in Chicago
    assert res.loc["u02", "ror_id"] == "029mnbn96"
    assert res.loc["u03", "ror_id"] == "03vek6s52"  # either reading's name: Harvard University
    assert not res.loc["u04", "identifiable"]
    # F9 (mutant M54): resolve recomputes the places from the unit's text (text_places), so the
    # city is as written; the prepare-time columns give 'chicago'
    assert res.loc["u01", "city"] == "Chicago"
    for r in ("merge1", "merge2"):
        run("run", "--reading", r, "--skip-auth-check")
    run("merge-apply")
    run("assemble")
    t = pd.read_parquet(out / "data/unit_institution_all.parquet").set_index("unit_id")
    assert len(t) == 8 and t["route"].to_dict() == {
        "u01": "offline_ror",
        "u02": "offline_ror",
        "u03": "offline_ror",
        "u04": "not_identifiable",
        "u05": "local",
        "u06": "local",
        "u07": "first_round",
        "u08": "direct_id",
    }
    assert t.loc["u05", "institution_id"] == t.loc["u06", "institution_id"]
    reg = pd.read_parquet(out / "data/local_registry_v2_1.parquet")
    assert len(reg) == 1 and reg.loc[0, "n_units"] == 2
    run("report")
    rep = json.loads((out / "records/report.json").read_text())
    assert rep["units"] == 8 and rep["merge_pairs_merged"] == 1
    assert (out / "records/report.md").read_text().startswith("# L3 local resolution")
    # revised_3 round: every link flag is listed, the System and city-suffix flags too
    rm = json.loads((out / "records/resolve_manifest.json").read_text())
    assert list(rm["counts"]["link_flags"]) == list(li.LINK_FLAGS)
    assert list(rep["link_flags"]) == list(li.LINK_FLAGS) and "found_by" in rep
    assert {"link_system_stepped_aside", "link_city_suffix"} <= set(li.LINK_FLAGS)
    # revised_3 review (R3A-1, mutants G2 and G3): the counts' values, not only their names
    # (this fixture's links carry none of these flags; test_the_link_flags_are_counted holds
    # nonzero counts)
    ident = res.loc[res["identifiable"].astype(bool)]
    seen = Counter(f for x in ident["flags"] for f in str(x).split("|") if f)
    want = {f: int(seen.get(f, 0)) for f in li.LINK_FLAGS}
    assert rm["counts"]["link_flags"] == want and rep["link_flags"] == want, want
    assert "how the offline ROR links were found" in (out / "records/report.md").read_text()
    with pytest.raises(SystemExit, match="Cannot draw"):
        run("validate-draw")  # 100 per route cannot be drawn from eight units
    draw = li.validation_draw
    small = {"first_round": 1, "offline_ror": 1, "local": 1}
    monkeypatch.setattr(
        script.li,
        "validation_draw",
        lambda t, ex, st, s, hn, hs, split=None: draw(t, ex, small, s, 3, hs),
    )
    run("validate-draw")
    vdir = out / "data/local_v2_1/validation"
    items = json.loads((vdir / "items_300.json").read_text())["items"]
    assert len(items) == 3 and set(items[0]) == set(li.BLIND_COLUMNS)
    assert all(it["types"] for it in items)  # local items show a type too
    key = pd.read_csv(vdir / "key.csv")
    assert sorted(key["route"]) == ["first_round", "local", "offline_ror"]
    assert "u06" not in set(key["unit_id"])  # the test unit is never drawn
    assert key.loc[key["route"].eq("local"), "unit_id"].tolist() == ["u05"]
    assert len(json.loads((vdir / "items_human_50.json").read_text())["items"]) == 3


def prepared_with_readings(tmp_path, script):
    out = tmp_path / "out"
    run = runner_of(script, out)
    run("prepare")
    script.RUNNER = script_fake()[0]
    for r in ("r1", "r2"):
        run("run", "--reading", r, "--skip-auth-check")
    return out, run


def test_answers_edited_by_hand_stop_the_settle_reading(tmp_path, script):
    """The build's own test edited r2's labels before settle-prepare, and nothing objected."""
    out, run = prepared_with_readings(tmp_path, script)
    lab = next((out / "data/local_v2_1/r2/labels").glob("*.json"))
    data = json.loads(lab.read_text())
    data["records"][0]["institution_name"] = "Something Else"
    lab.write_text(json.dumps(data))
    with pytest.raises(SystemExit, match="do not match the archive"):
        run("settle-prepare")


def test_answers_rerolled_stop_the_settle_reading(tmp_path, script):
    out, run = prepared_with_readings(tmp_path, script)
    next((out / "data/local_v2_1/r2/labels").glob("*.json")).unlink()
    run("run", "--reading", "r2", "--skip-auth-check")
    with pytest.raises(SystemExit, match="2 ok log entries"):
        run("settle-prepare")


def test_answers_changed_after_settle_prepare_stop_finalize(tmp_path, script):
    out, run = prepared_with_readings(tmp_path, script)
    run("settle-prepare")
    run("run", "--reading", "settle", "--skip-auth-check")
    lab = next((out / "data/local_v2_1/r1/labels").glob("*.json"))
    lab.write_text(lab.read_text().replace("Riverside Clinic", "Riverside Klinik"))
    with pytest.raises(SystemExit, match="changed since settle-prepare|do not match"):
        run("finalize")


def test_a_changed_batch_or_reading_code_stops_run_and_other_code_does_not(
    tmp_path, script, monkeypatch
):
    """Any change to the script or a module blocked resuming a reading, even code the calls
    never use; a change to the reading code or a batch must still stop it."""
    out = tmp_path / "out"
    run = runner_of(script, out)
    run("prepare")
    script.RUNNER = script_fake()[0]
    monkeypatch.setattr(script, "modules", lambda: [Path(script.__file__)])  # other code
    run("run", "--reading", "r1", "--skip-auth-check")
    assert li.reading_complete(out / "data/local_v2_1/r1")
    with monkeypatch.context() as m:
        m.setattr(script.li, "call_failure", edited(li.call_failure))
        with pytest.raises(SystemExit, match="read code changed since prepare"):
            run("run", "--reading", "r2", "--skip-auth-check")
    batch = next((out / "data/local_v2_1/r2/batches").glob("*.json"))
    batch.write_text(batch.read_text().replace("Riverside", "Riverbank"))
    with pytest.raises(SystemExit, match="batches differ"):
        run("run", "--reading", "r2", "--skip-auth-check")


def test_scratch_mode_calls_no_model_without_a_fake(tmp_path, script):
    out = tmp_path / "out"
    run = runner_of(script, out)
    run("prepare")
    script.RUNNER = None
    with pytest.raises(SystemExit, match="calls no model"):
        run("run", "--reading", "r1")
    with pytest.raises(SystemExit, match="Sign-in check"):  # the CLI is not there
        run("run", "--reading", "r1", "--allow-model-calls")
    with pytest.raises(SystemExit, match="only for the scratch mode with a fake"):
        run("run", "--reading", "r1", "--allow-model-calls", "--skip-auth-check")


def test_scratch_mode_never_writes_inside_the_project(script):
    with pytest.raises(SystemExit, match="outside the project"):
        script.main(["prepare", "--out", str(ROOT / "outputs_v2" / "l3_local_scratch")])


def test_production_needs_a_committed_tree(script, monkeypatch):
    monkeypatch.setattr(script, "git", lambda *a: " M src/x.py" if a[0] == "status" else "x")
    with pytest.raises(SystemExit, match="Commit everything"):
        script.main(["prepare"])


@pytest.fixture
def production(script, monkeypatch):
    """Production mode with a fake git and sign-in. Their answers come from script.test_state,
    so a test changes what they say without replacing the functions (the sign-in check is part
    of the read stage's pin: replacing it after prepare stops the readings)."""
    state = {"git_status": "", "auth": (True, "signed in with claude.ai")}

    def fake_git(*a):
        if a[0] == "status":
            return state["git_status"]
        return {"rev-parse": "0" * 40}.get(a[0], "tracked")

    def fake_check_auth(binary):
        ok, reason = state["auth"]
        return labeling_v2.AuthCheck(ok, reason, {})

    monkeypatch.setattr(script, "git", fake_git)
    monkeypatch.setattr(script.labeling_v2, "check_auth", fake_check_auth)
    script.test_state = state
    return script


def test_production_writes_once_and_read_only(tmp_path, production):
    production.main(["prepare"])
    base = tmp_path / "ror_prod/local_v2_1"
    for f in [base / "units.parquet", tmp_path / "records_prod/prepare_manifest.json"]:
        assert not f.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH), f
    with pytest.raises(SystemExit, match="written once"):
        production.main(["prepare"])
    production.RUNNER = script_fake()[0]
    production.main(["run", "--reading", "r1"])
    for f in (base / "r1/labels").glob("*.json"):
        assert not f.stat().st_mode & stat.S_IWUSR


def test_production_refuses_the_api_key_and_a_skipped_sign_in_check(
    tmp_path, production, monkeypatch
):
    production.main(["prepare"])
    production.RUNNER = script_fake()[0]
    with pytest.raises(SystemExit, match="only for the scratch mode"):
        production.main(["run", "--reading", "r1", "--skip-auth-check"])
    monkeypatch.setenv("KEEP_ANTHROPIC_API_KEY", "1")
    with pytest.raises(SystemExit, match="would bill the API key"):
        production.main(["run", "--reading", "r1"])
    monkeypatch.delenv("KEEP_ANTHROPIC_API_KEY")
    production.test_state["auth"] = (False, "signed in with 'console'")
    with pytest.raises(SystemExit, match="Sign-in check"):
        production.main(["run", "--reading", "r1"])
    assert not list((tmp_path / "ror_prod/local_v2_1/r1").glob("attempts/*"))


# --- Round 2 of the build (verification of 27 Nov 2026, evening): R6-R8 -------------------------


def test_a_bracketed_place_abbreviation_is_kept_and_initials_are_masked():
    """'(N.Y.)' in 'Glens Falls (N.Y.) Hospital' became '[initials]': the one place among the
    205 masked spans of the real units."""
    pat = li.rp.term_pattern(TERMS)
    for place in ("(N.Y.)", "(D.C.)", "(U.K.)", "(U.S.A.)", "[N.J.]", "( N.Y. )"):
        t, what = li.mask_text(f"Glens Falls {place} Hospital, Glens Falls, NY, USA", pat)
        assert t.startswith(f"Glens Falls {place} Hospital") and "initials" not in what, t
    t, what = li.mask_text("Glens Falls (N.Y.) Hospital (J.S., K.L.), Glens Falls", pat)
    assert "(N.Y.)" in t and "[initials]" in t and "J.S." not in t and "initials" in what
    t, _ = li.mask_text("Alpha University (H.A.), London", pat)
    assert "[initials]" in t and "H.A." not in t
    # the real unit ue50280428db5: an author's initials after the country, not a place
    t, what = li.mask_text(
        "Population Health Sciences Institute, University of Newcastle, Newcastle, "
        "United Kingdom (D.C.)",
        pat,
    )
    assert t.endswith("United Kingdom [initials]") and "initials" in what


# The first characters of ten real texts of the smoke batch (r1b0001) whose 30th character is a
# space, and of eight other texts of that batch that open with "Department".
SMOKE_TEXTS = [
    "Department of Otolaryngology, Head and Neck Surgery, Eye and Ear, University Hospital, Bei",
    "Department of Electronics and Communication Engineering, St. Martin's Engineering College,",
    "Department of Mathematics and Statistics, York University, Toronto, Canada",
    "R&D Division, Eriks-Precision Components India Pvt Ltd, Mohali, Punjab, India",
    "DigiSight Technologies, Inc., San Francisco, California",
    "Hypertension Research Center, Department of Advanced Biomedical Science, Federico II Unive",
    "Department of Cardiology, The Affiliated Hospital of Xuzhou Medical University, Xuzhou, Ji",
    "CGD Health Pty Ltd., Throsby, ACT 2914, Australia",
    "Aixial, Boulogne-Billancourt, 92100, France",
    "Departments of Obstetrics and Gynecology and Preventive Medicine, Northwestern University",
    "Department of Medicine, People's Hospital of Gaotang County, Shandong, China",
    "Department of Neurosurgery, Neuro-Intensive Care Unit, Clinical Medical College, Yangzhou,",
    "Department of Cardiovascular Disease, The First Affiliated Hospital of Bengbu Medical Univ",
    "Department of Neurology, Shanghai Blue Cross Brain Hospital, Shanghai, China",
    "Department of Medicine, Yale School of Medicine, 333 Cedar St., New Haven, CT 06520, USA",
    "Department of General Internal Medicine, Ohio State University, College of Medicine, NC",
    "Department of Surgery, University of California Davis Health, Sacramento, CA, USA",
    "Department of Ophthalmology, LEBEN CARE Technologies Pvt. Ltd, Singapore",
]


def test_a_copy_of_exactly_30_characters_ending_in_a_space_passes_its_own_item_only():
    """An exact copy of 30 characters whose last is a space failed its own item (align_form
    strips the space): 3,534 times in the 32,312 r1 and r2 items, 10 of 100 in the smoke batch."""
    items = [{"id": str(i + 1), "text": t} for i, t in enumerate(SMOKE_TEXTS)]
    copies = [li.collapse(t)[:30] for t in SMOKE_TEXTS]
    assert sum(c.endswith(" ") for c in copies) == 10
    for it, c in zip(items, copies, strict=True):
        assert li.start_matches(c, it["text"]), c
        assert not [o["id"] for o in items if o is not it and li.start_matches(c, o["text"])], c
    assert not li.start_matches("Department of Otolaryngology,", SMOKE_TEXTS[0])  # 29 characters
    answers = [answer(it, text_start=c) for it, c in zip(items, copies, strict=True)]
    _, errors = li.validate_read_answers({"answers": answers}, items, FIELDS)
    assert errors == []
    shifted = [answer(it, text_start=copies[k - 1]) for k, it in enumerate(items)]
    _, errors = li.validate_read_answers({"answers": shifted}, items, FIELDS)
    assert len(errors) == len(items)


def test_a_multi_site_unit_shows_every_site_country_in_order():
    """The site country of the 10 multi-site units was the last site's: 'HL7 Europe Foundation,
    ..., Brussels, Belgium; ..., Switzerland' showed CH, while rule 6 takes the first."""
    assert li.site_countries("CH", "resolved", True, "BE|CH") == ("CH", "BE; CH")
    assert li.site_countries("GB", "resolved", False, "GB") == ("GB", "GB")
    assert li.site_countries(None, "none", False, None) == ("", "")
    assert li.site_countries("FR", "ambiguous", True, "FR|GB") == ("", "FR; GB")
    # u5342da06f1b5: L8's site is US (a state code at the end), its list of sites names others
    assert li.site_countries("US", "resolved", True, "DE|GB|AU") == ("US", "DE; GB; AU; US")
    units = {
        "u1": {
            "text": "HL7 Europe Foundation, Brussels, Belgium; Example Institute, Bern, CH",
            "candidate": "HL7 Europe Foundation",
            "site_country": "CH",
            "site_countries": "BE; CH",
        }
    }
    b = li.reading_batches(["u1"], units, "r1", 20261240, 100)[0]
    assert b["items"][0]["site_country"] == "BE; CH"
    assert "| site country: BE; CH" in li.render_read_message(b["items"])


def test_prepare_keeps_the_l8_site_and_shows_every_site(tmp_path, script):
    l8 = pd.read_parquet(script.L8_TABLE)
    l8["sites"] = l8["country_code"]
    l8.loc[l8["unit_id"].eq("u05"), ["multi_site", "sites"]] = [True, "FR|GB"]
    l8.to_parquet(script.L8_TABLE, index=False)
    out = tmp_path / "out"
    runner_of(script, out)("prepare")
    units = pd.read_parquet(out / "data/local_v2_1/units.parquet").set_index("unit_id")
    assert units.loc["u05", "site_country"] == "GB"  # what resolve compares with
    assert (
        units.loc["u05", "site_countries"] == "FR; GB"
        and units.loc["u01", "site_countries"] == "US"
    )
    items = [
        it
        for f in (out / "data/local_v2_1").glob("r?/batches/*.json")
        for it in json.loads(f.read_text())["items"]
    ]
    assert {it["site_country"] for it in items if it["unit_id"] == "u05"} == {"FR; GB"}
    pm = json.loads((out / "records/prepare_manifest.json").read_text())
    assert pm["counts"]["site_countries_several"] == 1


# --- Stage pins in the script (findings R1, F1, RM1) ------------------------------------------


def editable(script, tmp_path, monkeypatch):
    """A copy of the settings file and of the prompts that a test may edit."""
    cfg_path = tmp_path / "settings_copy.yaml"
    cfg_path.write_text(CONFIG.read_text())
    proot = tmp_path / "prompt_root"
    for f in li.PROMPT_FILES.values():
        (proot / f).parent.mkdir(parents=True, exist_ok=True)
        (proot / f).write_text((ROOT / f).read_text())
    monkeypatch.setattr(script, "CONFIG", cfg_path)
    monkeypatch.setattr(script, "PROMPT_ROOT", proot)

    def edit_settings(fn):
        cfg = yaml.safe_load(cfg_path.read_text())
        fn(cfg)
        cfg_path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))

    def edit_prompt(role, extra):
        p = proot / li.PROMPT_FILES[role]
        before = p.read_text()
        p.write_text(before + extra)
        return lambda: p.write_text(before)

    return edit_settings, edit_prompt


def editable_rules(script, tmp_path, monkeypatch):
    """A copy of config/institutions_v2_1.yaml whose level rules a test may edit (its content as
    the original, so the rules pins are the same as with the original)."""
    path = tmp_path / "rules_copy.yaml"
    if not path.exists():
        path.write_text(script.RULES_CONFIG.read_text())
        monkeypatch.setattr(script, "RULES_CONFIG", path)

    def edit(rule, extra=" Amended after prepare."):
        d = yaml.safe_load(path.read_text())
        d["rules"][rule] = f"{d['rules'][rule]}{extra}"
        path.write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False))

    return edit


def amend(*path):
    def fn(cfg):
        d = cfg["local_resolution"]
        for k in path[:-1]:
            d = d[k]
        d[path[-1]] = f"{d[path[-1]]} Amended after prepare."

    return fn


def started_r1(tmp_path, script, monkeypatch):
    """prepare with three units a batch (two batches per reading), then one r1 batch."""
    edit_settings, edit_prompt = editable(script, tmp_path, monkeypatch)
    edit_settings(lambda c: c["local_resolution"]["reading"].update(batch_size=3))
    out = tmp_path / "out"
    run = runner_of(script, out)
    run("prepare")
    script.RUNNER = script_fake()[0]
    run("run", "--reading", "r1", "--skip-auth-check", "--limit", "1")
    status = labeling_v2.stage_status(out / "data/local_v2_1/r1")
    assert sorted(status.values()) == ["done", "pending"]
    return out, run, edit_settings, edit_prompt


LATER_EDITS = [
    "family_rule",
    "key",
    "normalization",
    "merge_check",
    "agreement",
    "validation",
    "output",
    "sensitivity",
    "settle_prompt",
    "merge_prompt",
    "settle_code",
    "merge_code",
    "resolve_code",
    # round 3 (R2-2, R2-4, R2-11): a settle text under reading, the merge batches' text under
    # local_ids, rule r4 and the revised block, a third merge reading, a merge answer field
    "agreement_specified",
    "settle_batches",
    "local_ids_batches",
    "rule_r4",
    "revised",
    "merge3_reading",
    "merge_boolean",
]


@needs_periods
@pytest.mark.parametrize("change", LATER_EDITS)
def test_a_later_stages_change_during_r1_stops_nothing(tmp_path, script, monkeypatch, change):
    """Every step was pinned to the whole local_resolution block and all three prompts: writing
    a resolve or merge decision, or fixing the settle or merge prompt or code, after prepare would
    have stopped the r1 resume, r2, settle-prepare and every later step."""
    out, run, edit_settings, edit_prompt = started_r1(tmp_path, script, monkeypatch)
    edits = {
        "family_rule": lambda: edit_settings(amend("ror_lookup", "family_rule")),
        "key": lambda: edit_settings(amend("key")),
        "normalization": lambda: edit_settings(amend("normalization")),
        "merge_check": lambda: edit_settings(amend("local_ids", "merge_check")),
        "agreement": lambda: edit_settings(amend("reading", "agreement")),
        "validation": lambda: edit_settings(amend("validation", "exclude")),
        "output": lambda: edit_settings(amend("output")),
        "sensitivity": lambda: edit_settings(amend("sensitivity")),
        "settle_prompt": lambda: edit_prompt("settle", "\nAmended after prepare.\n"),
        "merge_prompt": lambda: edit_prompt("merge", "\nAmended after prepare.\n"),
        "settle_code": lambda: [
            monkeypatch.setattr(li, n, edited(getattr(li, n)))
            for n in ("render_settle_message", "readings_agree", "final_answer_row")
        ],
        "merge_code": lambda: [
            monkeypatch.setattr(li, n, edited(getattr(li, n)))
            for n in ("render_merge_message", "validate_merge_answers", "merge_batches")
        ],
        "resolve_code": lambda: [
            monkeypatch.setattr(li, n, edited(getattr(li, n)))
            for n in ("normalize", "lookup_name", "merge_groups")
        ],
        "agreement_specified": lambda: edit_settings(
            lambda c: c["local_resolution"]["reading"].update(
                agreement_specified="r1 and r2 agreeing on name and country but not on the city "
                "go to the settle reading as well"
            )
        ),
        "settle_batches": lambda: edit_settings(
            lambda c: c["local_resolution"]["reading"].update(
                settle_batches="the settle reading is batched as r1 and r2"
            )
        ),
        "local_ids_batches": lambda: edit_settings(
            lambda c: c["local_resolution"]["local_ids"].update(
                batches="the merge readings take 40 pairs a batch"
            )
        ),
        "rule_r4": lambda: editable_rules(script, tmp_path, monkeypatch)("r4_inactive_records"),
        "revised": lambda: edit_settings(lambda c: c["revised"].update(note="amended later")),
        "merge3_reading": lambda: monkeypatch.setattr(
            li, "ROLE_OF", {**li.ROLE_OF, "merge3": "merge"}
        ),
        "merge_boolean": lambda: monkeypatch.setattr(
            li, "ANSWER_BOOLEANS", {**li.ANSWER_BOOLEANS, "merge": ("same", "unsure")}
        ),
    }
    edits[change]()
    run("run", "--reading", "r1", "--skip-auth-check")  # the resume
    run("run", "--reading", "r2", "--skip-auth-check")
    for step in ("settle-prepare", "settle", "finalize", "resolve", "merge1", "merge2"):
        if step in li.READINGS:
            run("run", "--reading", step, "--skip-auth-check")
        else:
            run(step)
    run("merge-apply")
    run("assemble")
    run("report")
    t = pd.read_parquet(out / "data/unit_institution_all.parquet")
    assert len(t) == 8


@pytest.mark.parametrize("change", ["level_rules", "new_reading_key", "read_prompt", "read_code"])
def test_a_read_stage_change_after_prepare_stops_the_readings(
    tmp_path, script, monkeypatch, capsys, change
):
    out, run, edit_settings, edit_prompt = started_r1(tmp_path, script, monkeypatch)
    edits = {
        "level_rules": lambda: edit_settings(amend("reading", "level_rules")),
        "new_reading_key": lambda: edit_settings(
            lambda c: c["local_resolution"]["reading"].update(model_check="added after prepare")
        ),
        "read_prompt": lambda: edit_prompt("read", "\nAmended after prepare.\n"),
        "read_code": lambda: monkeypatch.setattr(li, "call_failure", edited(li.call_failure)),
    }
    edits[change]()
    part = {"read_prompt": "prompt", "read_code": "code"}.get(change, "settings")
    for r in ("r1", "r2"):
        with pytest.raises(SystemExit, match=f"read {part} changed since prepare"):
            run("run", "--reading", r, "--skip-auth-check")
    run("run", "--reading", "r2", "--dry-run")  # a dry run only says so
    assert f"Note: read {part} changed since prepare" in capsys.readouterr().out


def test_a_change_inside_a_stage_stops_that_stage_and_the_later_ones(tmp_path, script, monkeypatch):
    out, run, edit_settings, edit_prompt = started_r1(tmp_path, script, monkeypatch)
    run("run", "--reading", "r1", "--skip-auth-check")
    run("run", "--reading", "r2", "--skip-auth-check")
    with monkeypatch.context() as m:
        m.setattr(li, "call_failure", edited(li.call_failure))
        with pytest.raises(SystemExit, match="settle-prepare: read code changed since prepare"):
            run("settle-prepare")
    run("settle-prepare")
    undo = edit_prompt("settle", "\nAmended after settle-prepare.\n")
    with pytest.raises(SystemExit, match="settle prompt changed since settle-prepare"):
        run("run", "--reading", "settle", "--skip-auth-check")
    with pytest.raises(SystemExit, match="settle prompt changed since settle-prepare"):
        run("finalize")
    undo()
    run("run", "--reading", "settle", "--skip-auth-check")
    run("finalize")
    run("resolve")
    edit_prompt("merge", "\nAmended after resolve, before the first merge run.\n")  # allowed
    run("run", "--reading", "merge1", "--skip-auth-check")
    mp = json.loads((out / "records/merge_pin_manifest.json").read_text())
    assert mp["stage"] == "merge" and set(mp["pins"]) == {"read", "settle", "resolve", "merge"}
    undo = edit_prompt("merge", "\nAmended after merge1.\n")
    with pytest.raises(SystemExit, match="merge prompt changed since merge-pin"):
        run("run", "--reading", "merge2", "--skip-auth-check")
    with pytest.raises(SystemExit, match="merge prompt changed since merge-pin"):
        run("merge-apply")
    undo()
    run("run", "--reading", "merge2", "--skip-auth-check")
    run("merge-apply")
    edit_settings(amend("validation", "exclude"))  # validate-draw has not run: allowed
    run("assemble")
    edit_settings(amend("ror_lookup", "family_rule"))  # after resolve: stops what follows
    with pytest.raises(SystemExit, match="report: resolve settings changed since resolve"):
        run("report")


def test_a_settings_key_in_no_stage_stops_prepare_and_the_later_steps(
    tmp_path, script, monkeypatch
):
    edit_settings, _ = editable(script, tmp_path, monkeypatch)
    out = tmp_path / "out"
    run = runner_of(script, out)
    edit_settings(lambda c: c["local_resolution"].update(open_points="decided later"))
    with pytest.raises(SystemExit, match="local_resolution.open_points is in no stage"):
        run("prepare")
    edit_settings(lambda c: c["local_resolution"].pop("open_points"))
    run("prepare")
    script.RUNNER = script_fake()[0]
    edit_settings(lambda c: c["local_resolution"].update(open_points="decided later"))
    for r in ("r1", "r2"):
        run("run", "--reading", r, "--skip-auth-check")  # the readings do not use it
    with pytest.raises(SystemExit, match="open_points is in no stage"):
        run("settle-prepare")


def test_an_interrupted_run_exits_130_and_says_how_to_resume(tmp_path, script, capsys):
    out = tmp_path / "out"
    run = runner_of(script, out)
    run("prepare")

    def runner(cmd, stdin, cwd, timeout):
        os.kill(os.getpid(), signal.SIGINT)
        assert li._CURRENT.control.stop.wait(10)
        return -15, "", "terminated"

    script.RUNNER = runner
    with pytest.raises(SystemExit) as e:
        run("run", "--reading", "r1", "--skip-auth-check")
    assert e.value.code == 130
    err = capsys.readouterr().err
    assert "To resume" in err and f"run --reading r1 --out {out}" in err
    assert not (out / "data/local_v2_1/r1/run.lock").exists()
    script.RUNNER = script_fake()[0]
    run("run", "--reading", "r1", "--skip-auth-check")
    assert li.reading_complete(out / "data/local_v2_1/r1")


# --- Round 3 of the build (verification of the round-2 build, 27 Nov 2026): R2-1 to R2-14 ------

# The read stage's code and prompt as the round that starts r1 and r2 was committed. A later
# round that changes resolve, merge or assemble rules while r1 and r2 run must leave these as they
# are; every module the read pin reaches is listed above li.CODE_ROOTS. If a change before the
# production prepare is intended, recompute and update the three values in the same commit.
READ_CODE_PIN = "1343cae0ff5ec753e276ef01bde1e07d8e6353ab323d02c0212a2203e3f32fc7"
READ_SCRIPT_PIN = "47e9e3da8dfdae525a060a86a3dc236413f1255620a27c3eabdee6faa53e5f34"
READ_PROMPT_SHA = "4b41a860538b521db7e0e76f5c5b4a39934f3ff31aa2899741f8cf9497c85121"
PROD_PREPARE_MANIFEST = ROOT / "outputs_v2/l3_local/prepare_manifest.json"


def test_the_read_pin_is_the_one_the_readings_start_with(real_pins):
    """R2-4: an edit of read-pinned code anywhere (geography_v2.mentions, a ror_pass2 word list,
    a docstring of GuardError, labeling_v2's parser) stopped r1 and r2 only at the next resume;
    this makes `make test` fail at once instead."""
    assert li.stage_code_sha256("read") == READ_CODE_PIN, (
        "read-pinned code changed: while r1 and r2 run, change resolve-side copies instead "
        "(see the comment above li.CODE_ROOTS)"
    )
    assert li.pin_of(load_script().script_code_items("read")) == READ_SCRIPT_PIN
    assert sha_text((ROOT / li.PROMPT_FILES["read"]).read_text()) == READ_PROMPT_SHA


# the pins hash the ROR match table, which the public release keeps in its Zenodo data record
HAVE_MATCHES = (ROOT / "data/labels_v2/ror/matches_all.parquet").exists()


@pytest.mark.skipif(not (PROD_PREPARE_MANIFEST.exists() and HAVE_MATCHES),
                    reason="no production prepare, or no ROR match table (Zenodo data record)")
def test_the_read_pin_equals_the_production_prepares(real_pins):
    """Once the production prepare exists: its read pin (settings, prompt, code, run wrapper,
    level rules r1-r3, input tables) is what the code and files give now."""
    mod = load_script()
    cfg, protocol, _ = mod.load_config("read", "status")
    recorded = json.loads(PROD_PREPARE_MANIFEST.read_text())["pins"]["read"]
    assert mod.stage_pin(cfg, protocol, "read") == recorded


PROD_SETTLE_MANIFEST = ROOT / "outputs_v2/l3_local/settle_prepare_manifest.json"


@pytest.mark.skipif(not (PROD_SETTLE_MANIFEST.exists() and HAVE_MATCHES),
                    reason="no production settle-prepare, or no ROR match table (Zenodo)")
def test_the_settle_pin_equals_the_production_settle_prepares(real_pins):
    """Once the production settle-prepare exists (27 Nov 2026, 23:00 CST; the settle reading and
    finalize followed): the read and settle pins it recorded are what the code and files give
    now, so a later resolve-side edit that reaches settle-pinned code or settings fails `make
    test` at once instead of stopping resolve."""
    mod = load_script()
    cfg, protocol, _ = mod.load_config("settle", "status")
    recorded = json.loads(PROD_SETTLE_MANIFEST.read_text())["pins"]
    for stage in ("read", "settle"):
        assert mod.stage_pin(cfg, protocol, stage) == recorded[stage], stage


def test_the_run_wrappers_call_path_is_read_pinned_and_its_dispatch_recorded(real_pins):
    """R2-5: cmd_run's runner choice and read-only flag, the sign-in check and check_batches
    were in no pin, so the claim that the read pin holds everything a call depends on was
    overstated."""
    mod = load_script()
    items = mod.script_code_items("read")
    for n in ("call_reading", "sign_in_check", "cli_version", "check_batches"):
        assert f"scripts/revision/l3c_local.py:{n}" in items, n
    assert "src/ai_diabetology/labeling_v2.py:check_auth" in items
    for n in ("cmd_run", "check_pins", "stage_settings", "SETTINGS_KEYS", "pin_merge_stage"):
        assert f"scripts/revision/l3c_local.py:{n}" not in items, n
    assert not set(items) & set(li.stage_code("read"))  # each item in one pin
    assert any("recorded, not pinned" in x and "call_reading" in x for x in li.SPECIFIED)


def test_settle_and_merge_text_under_reading_is_pinned_by_its_own_stage(script, cfg, protocol):
    """R2-2: every key under reading but agreement was read-pinned, so a settle text such as
    reading.agreement_specified, or the merge batch size written under reading, stopped r1 and
    r2. A key's stage now follows the start of its name; local_ids is resolve's."""
    base = {
        s: script.stage_settings(cfg, protocol, s) for s in ("read", "settle", "resolve", "merge")
    }

    def changed(edit):
        c = copy.deepcopy(cfg)
        edit(c["local_resolution"])
        return {s for s in base if script.stage_settings(c, protocol, s) != base[s]}

    assert changed(lambda lr: lr["reading"].update(agreement_specified="x")) == {"settle"}
    assert changed(lambda lr: lr["reading"].update(settle_batches="x")) == {"settle"}
    assert changed(lambda lr: lr["reading"]["readings"]["settle"].update(seed=1)) == {"settle"}
    assert changed(lambda lr: lr["reading"].update(merge_answers="x")) == {"merge"}
    assert changed(lambda lr: lr["local_ids"].update(batches="40 pairs a batch")) == {"resolve"}
    assert changed(lambda lr: lr["local_ids"].update(merge_check="x")) == {"resolve"}
    assert changed(lambda lr: lr["reading"].update(batches_more="x")) == {"read"}
    assert changed(lambda lr: lr["reading"].update(model_check="x")) == {"read"}
    assert changed(lambda lr: lr["reading"].update(alignment_check="x 40 characters")) == {"read"}
    assert script.reading_key_stage("alignment_specified") == "read"  # not "agreement"


def test_the_level_rules_and_revised_are_pinned_by_the_stages_that_use_them(
    tmp_path, script, cfg, protocol, monkeypatch
):
    """R2-11: the read pin held the whole rules block (r4 and r5 are resolve and assemble rules)
    and the whole revised block: amending r4 for the several-successors case stopped r1 and r2."""
    edit = editable_rules(script, tmp_path, monkeypatch)
    before = {s: script.stage_pin(cfg, protocol, s) for s in ("read", "resolve", "assemble")}

    def changed():
        now = {s: script.stage_pin(cfg, protocol, s) for s in before}
        return {s for s in before if now[s].get("rules_sha256") != before[s].get("rules_sha256")}

    edit("r4_inactive_records")
    assert changed() == {"resolve"}
    edit("r5_unmatched")
    assert changed() == {"resolve", "assemble"}
    edit("r2_hospitals")
    assert changed() == {"read", "resolve", "assemble"}
    c = copy.deepcopy(cfg)
    c["revised"]["note"] = "written later"
    assert script.stage_settings(c, protocol, "read") == script.stage_settings(
        cfg, protocol, "read"
    )
    assert script.stage_settings(c, protocol, "assemble") != script.stage_settings(
        cfg, protocol, "assemble"
    )


@pytest.mark.parametrize("change", ["rule_r1", "run_wrapper", "batches_text"])
def test_a_read_stage_rule_wrapper_or_text_changed_after_prepare_stops_the_readings(
    tmp_path, script, monkeypatch, change
):
    out, run, edit_settings, _ = started_r1(tmp_path, script, monkeypatch)
    rules = editable_rules(script, tmp_path, monkeypatch)
    edits = {
        "rule_r1": lambda: rules("r1_node"),
        "run_wrapper": lambda: monkeypatch.setattr(
            script, "sign_in_check", edited(script.sign_in_check)
        ),
        "batches_text": lambda: edit_settings(
            lambda c: c["local_resolution"]["reading"].update(batches="dealt anew")
        ),
    }
    edits[change]()
    part = {
        "rule_r1": "level rules (config/institutions_v2_1.yaml rules)",
        "run_wrapper": "run wrapper code",
        "batches_text": "settings",
    }[change]
    for r in ("r1", "r2"):
        with pytest.raises(SystemExit, match=re.escape(f"read {part} changed since prepare")):
            run("run", "--reading", r, "--skip-auth-check")


def test_the_dispatch_around_the_call_path_may_change_and_is_recorded(
    tmp_path, script, monkeypatch
):
    out, run, _, _ = started_r1(tmp_path, script, monkeypatch)
    monkeypatch.setattr(script, "cmd_run", edited(script.cmd_run))
    run("run", "--reading", "r1", "--skip-auth-check")
    starts = [e for e in li.read_log(out / "data/local_v2_1/r1") if e.get("event") == "run_start"]
    assert len(starts) == 2 and starts[-1]["script_sha256"] == script.sha(Path(script.__file__))
    assert set(starts[-1]["modules_sha256"]) >= {"local_institutions.py", "labeling_v2.py"}


def test_a_run_needs_a_commit_but_not_a_clean_tree(tmp_path, production):
    """R2-1: in production, require_clean stopped every r1 or r2 resume and every r2 start while
    the later round had any uncommitted change under config, src or scripts/revision, even a new
    untracked file. The pins hold what the calls depend on; the run records the tree. The
    write-once steps and the first merge run (it writes the merge pin) still need a clean tree."""
    state = production.test_state
    production.main(["prepare"])
    production.RUNNER = script_fake()[0]
    dirty = [" M config/institutions_l3b_v2_1.yaml", "?? src/ai_diabetology/scratch_notes.py"]
    state["git_status"] = "\n".join(dirty)
    with pytest.raises(SystemExit, match="Commit everything"):
        production.main(["settle-prepare"])
    production.main(["run", "--reading", "r1"])
    production.main(["run", "--reading", "r2"])
    base = tmp_path / "ror_prod/local_v2_1"
    start = [e for e in li.read_log(base / "r1") if e.get("event") == "run_start"][-1]
    assert start["uncommitted"] == dirty and start["commit"] == "0" * 40
    assert start["script_sha256"] == production.sha(Path(production.__file__))
    state["git_status"] = ""
    for step in ("settle-prepare", "settle", "finalize", "resolve"):
        production.main(["run", "--reading", step] if step in li.READINGS else [step])
    state["git_status"] = dirty[0]
    with pytest.raises(SystemExit, match="Commit everything .* before the first merge run"):
        production.main(["run", "--reading", "merge1"])
    assert not (tmp_path / "records_prod/merge_pin_manifest.json").exists()
    state["git_status"] = ""
    production.main(["run", "--reading", "merge1"])
    state["git_status"] = dirty[0]
    production.main(["run", "--reading", "merge2"])  # the merge pin exists
    assert li.reading_complete(base / "merge2")


def through_resolve(tmp_path, script, monkeypatch):
    edit_settings, edit_prompt = editable(script, tmp_path, monkeypatch)
    out = tmp_path / "out"
    run = runner_of(script, out)
    run("prepare")
    script.RUNNER = script_fake()[0]
    for step in ("r1", "r2", "settle-prepare", "settle", "finalize", "resolve"):
        if step in li.READINGS:
            run("run", "--reading", step, "--skip-auth-check")
        else:
            run(step)
    return out, run, edit_settings, edit_prompt


def test_a_merge_batch_rule_changed_after_resolve_stops_the_merge_readings(
    tmp_path, script, monkeypatch
):
    """R2-10: resolve writes the merge batches, but merge_batches and MERGE_BATCH_SIZE were
    pinned only at the first merge run, so a change between resolve and merge1 passed and the
    merge pin recorded code that did not make the batches."""
    out, run, _, _ = through_resolve(tmp_path, script, monkeypatch)
    rm = json.loads((out / "records/resolve_manifest.json").read_text())
    assert f"{LI_FILE}:merge_batches" in rm["code_items"]["resolve"]
    assert (out / "data/local_v2_1/abbreviations_resolve.csv").exists()
    with monkeypatch.context() as m:
        m.setattr(li, "merge_batches", edited(li.merge_batches))
        with pytest.raises(SystemExit, match="resolve code changed since resolve"):
            run("run", "--reading", "merge1", "--skip-auth-check")
    run("run", "--reading", "merge1", "--skip-auth-check")
    mp = json.loads((out / "records/merge_pin_manifest.json").read_text())
    assert f"{LI_FILE}:merge_batches" not in mp["code_items"]["merge"]


def test_a_merge_pin_written_by_another_run_at_the_same_moment_is_checked(
    tmp_path, script, monkeypatch
):
    """R2-9: the recheck after pin_merge_stage had no test (removing it passed every test)."""
    out, run, _, edit_prompt = through_resolve(tmp_path, script, monkeypatch)
    first = script.pin_merge_stage

    def other_run_pins_first(ctx, cfg, protocol):
        undo = edit_prompt("merge", "\nThe other run's merge prompt.\n")
        try:
            first(ctx, cfg, protocol)
        finally:
            undo()

    monkeypatch.setattr(script, "pin_merge_stage", other_run_pins_first)
    with pytest.raises(SystemExit, match="merge prompt changed since merge-pin"):
        run("run", "--reading", "merge1", "--skip-auth-check")


def test_two_first_merge_runs_write_their_own_temporary_pin(tmp_path, script, monkeypatch):
    """R2-14: one shared .partial name: two first merge runs could unlink each other's file and
    os.link then raised FileNotFoundError."""
    out, _, _, _ = through_resolve(tmp_path, script, monkeypatch)
    ctx = script.Ctx(out)
    cfg, protocol, _ = script.load_config("merge", "test")
    path = ctx.paths()["merge_pin_manifest"]
    shared = path.with_name(path.name + ".partial")
    shared.write_text("another run's pin in flight")
    real_link = os.link
    linked = []

    def link_second(src, dst):
        linked.append(Path(src).name)
        Path(dst).write_text(json.dumps({"step": "merge-pin (first merge run)", "pins": {"x": 1}}))
        return real_link(src, dst)

    monkeypatch.setattr(script.os, "link", link_second)
    script.pin_merge_stage(ctx, cfg, protocol)
    assert linked == [f"{path.name}.{os.getpid()}.partial"]
    assert json.loads(path.read_text())["pins"] == {"x": 1}  # the first run's pin is kept
    assert shared.read_text() == "another run's pin in flight"
    assert not path.with_name(linked[0]).exists()


def test_a_test_unit_list_changed_after_prepare_stops_validate_draw(tmp_path, script, monkeypatch):
    """R2-9: the test-unit recheck of validate-draw had no test."""
    out, run, _, _ = through_resolve(tmp_path, script, monkeypatch)
    for step in ("merge1", "merge2"):
        run("run", "--reading", step, "--skip-auth-check")
    run("merge-apply")
    run("assemble")
    script.TEST_UNITS.write_text("u05\n")
    with pytest.raises(SystemExit, match="differs from the list prepare checked"):
        run("validate-draw")


def test_a_step_whose_earlier_stage_has_not_run_stops(tmp_path, script):
    """R2-9: a missing upstream manifest no longer refused passed every test."""
    run = runner_of(script, tmp_path / "out")
    with pytest.raises(SystemExit, match="settle-prepare: the read stage has not run"):
        run("settle-prepare")


def test_a_changed_default_value_changes_the_pin(real_pins):
    """R2-9: function defaults not hashed passed every test."""
    fn, old = li.alignment_errors, li.alignment_errors.__defaults__
    li.clear_pin_cache()
    before = li.stage_code_sha256("read")
    try:
        fn.__defaults__ = ("text_start", "other")
        li.clear_pin_cache()
        assert li.stage_code_sha256("read") != before
    finally:
        fn.__defaults__ = old
        li.clear_pin_cache()
    assert li.stage_code_sha256("read") == before


_PIN_PROBE_LIMIT = 3


class _PinProbe:
    """A class whose only reference to _PIN_PROBE_LIMIT is in a method."""

    def limit(self):
        return _PIN_PROBE_LIMIT


def test_a_constant_reached_only_from_a_class_method_is_pinned(monkeypatch):
    """R2-9: class methods not followed passed every test."""
    ns = globals()
    items = li.code_items(["_PinProbe"], namespace=ns)
    assert "tests/test_local_institutions.py:_PIN_PROBE_LIMIT" in items
    before = li.pin_of(items)
    monkeypatch.setitem(ns, "_PIN_PROBE_LIMIT", 4)
    assert li.pin_of(li.code_items(["_PinProbe"], namespace=ns)) != before


def test_a_batch_marked_failed_starts_its_count_of_failures_anew():
    """R2-9: the batch_failed reset of prior_output_failures removed passed every test."""
    entries = [
        {"batch_id": "b1", "status": "invalid_output"},
        {"batch_id": "b1", "status": "invalid_output"},
        {"event": "batch_failed", "batch": "b1"},
        {"batch_id": "b1", "status": "invalid_output"},
        {"batch_id": "b2", "status": "invalid_output"},
        {"batch_id": "b2", "status": "interrupted"},
    ]
    assert li.prior_output_failures(entries) == {"b1": 1, "b2": 1}


def test_an_answers_json_with_words_around_it_is_never_read_for_infra_messages():
    """R2-9: the 'words around it' path of is_answers_text removed passed every test."""
    j = json.dumps({"answers": [{"id": "1", "note": "national research network"}]})
    assert li.is_answers_text(f"Here are the answers: {j} Done.")
    assert li.is_answers_text(f"```json\n{j}\n```") and li.is_answers_text(j)
    assert not li.is_answers_text("API Error: 503 {not json}")
    assert not li.is_answers_text('{"result": "x"}')
    raw = {
        "type": "result",
        "subtype": "error_during_execution",
        "is_error": True,
        "result": f"Answers below: {j} (the network was fine)",
    }
    assert li.call_failure(labeling_v2.parse_cli_output(json.dumps(raw)), 1, "") == ""


def test_ctrl_c_kills_a_call_that_ignores_sigterm_with_its_children(
    tmp_path, settings, protocol, monkeypatch
):
    """R2-9: the Ctrl-C test's calls died at SIGTERM, so os.kill in place of os.killpg and a
    removed SIGKILL timer both passed it. Here the call and its child ignore SIGTERM: only the
    group's SIGKILL after KILL_AFTER_S ends them."""
    monkeypatch.setattr(li, "KILL_AFTER_S", 1.0)
    spec, rs = reading_stage(tmp_path, settings, protocol, n=1)
    pids = tmp_path / "pids"
    pids.mkdir()

    def runner(cmd, stdin, cwd, timeout):
        sh = (
            f"trap '' TERM; echo $$ > {pids}/sh; sleep 60 & echo $! > {pids}/child; "
            f"kill -INT {os.getpid()}; wait"
        )
        return li.process_runner(["sh", "-c", sh], "", cwd, 30)

    t0 = time.monotonic()
    out = li.run_reading(spec, rs, runner=runner, sleep=lambda s: None, log=lambda m: None)
    assert time.monotonic() - t0 < 20  # neither the 60 s of the child nor the 30 s timeout
    assert out["interrupted"] and out["stopped"] == 1
    for name in ("sh", "child"):
        pid = int((pids / name).read_text())
        deadline = time.monotonic() + 5
        while True:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            assert time.monotonic() < deadline, f"{name} ({pid}) is still running"
            time.sleep(0.05)
    assert [e["status"] for e in log_of(spec) if "batch_id" in e] == ["interrupted"]


def test_a_call_that_exits_0_without_answers_after_ctrl_c_counts_no_attempt(
    tmp_path, settings, protocol
):
    """R2-8: a call was taken as interrupted only when it exited non-zero; a CLI that catches
    SIGTERM and exits 0 with an error JSON used up one of the batch's two attempts."""
    spec, rs = reading_stage(tmp_path, settings, protocol)

    def runner(cmd, stdin, cwd, timeout):
        os.kill(os.getpid(), signal.SIGINT)
        assert li._CURRENT.control.stop.wait(10)
        err = {
            "type": "result",
            "subtype": "error_during_execution",
            "is_error": True,
            "result": "Request was aborted.",
            "modelUsage": {"claude-opus-5-5": {"outputTokens": 1}},
        }
        return 0, json.dumps(err), ""

    out = li.run_reading(spec, rs, runner=runner, **quiet())
    assert out["interrupted"] and out["stopped"] == 1
    assert [e["status"] for e in log_of(spec) if "batch_id" in e] == ["interrupted"]
    assert li.prior_output_failures(log_of(spec)) == {}


NOHUP_RUN = """
import json, os, re, signal, sys, time
from pathlib import Path
import yaml
from ai_diabetology import local_institutions as li
cfg = yaml.safe_load(Path({config!r}).read_text())
protocol = yaml.safe_load(Path({protocol!r}).read_text())
settings = li.check_settings(cfg["local_resolution"])
units = {{"u1": {{"text": "Alpha University, London, UK", "candidate": "", "site_country": "GB"}}}}
stage = Path({stage!r})
for b in li.reading_batches(list(units), units, "r1", 20261240, 100):
    li.wl.write_json(stage / "batches" / (b["batch_id"] + ".json"), b)
spec = li.reading_spec("r1", stage, protocol["labeling"]["cli"], settings)

def runner(cmd, stdin, cwd, timeout):
    os.kill(os.getpid(), signal.SIGHUP)  # the terminal closes during the call
    time.sleep(0.5)
    ans = [
        dict(id=i, text_start=li.collapse(t)[:40], identifiable=True,
             institution_name="Alpha University", known_official_name="", campus_or_city="London",
             country_code="GB", note="")
        for i, t in re.findall(r"^\\[(\\d+)\\] (.*)$", stdin, re.M)
    ]
    out = dict(type="result", subtype="success", is_error=False, result="",
               structured_output=dict(answers=ans), modelUsage={{"claude-opus-5-5": {{}}}},
               usage=dict(server_tool_use=dict(web_search_requests=0, web_fetch_requests=0)))
    return 0, json.dumps(out), ""

print(json.dumps(li.run_reading(spec, li.run_settings(protocol, 1), runner=runner, log=print)))
"""


@pytest.mark.parametrize("nohup", [True, False])
def test_a_run_under_nohup_survives_a_closed_terminal(tmp_path, nohup):
    """R2-6: the SIGHUP handler overrode nohup: a run started with nohup died with exit 129 when
    the terminal closed, and its calls were killed (labeling_v2's runs survived)."""
    code = NOHUP_RUN.format(config=str(CONFIG), protocol=str(PROTOCOL), stage=str(tmp_path / "r1"))
    if nohup:  # what nohup leaves the process with: hang-ups ignored before the run starts
        code = "import signal; signal.signal(signal.SIGHUP, signal.SIG_IGN)\n" + code
    r = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )
    if nohup:
        assert r.returncode == 0, r.stderr
        assert json.loads(r.stdout.splitlines()[-1])["done"] == 1
    else:
        assert r.returncode == 129, r.stderr
    assert not (tmp_path / "r1" / "run.lock").exists()


def test_a_live_lock_is_never_taken_or_removed_by_a_second_run(tmp_path, monkeypatch):
    """R2-7: stale-lock removal read the lock, then unlinked it: run B read a stale lock, run A
    removed it and took its own, then B unlinked A's live lock and took the lock as well. The
    lock is now held with flock: B cannot take it while A holds it, even if B believes A's
    process is gone, and A's file stays."""
    lock = tmp_path / "run.lock"
    gone = subprocess.Popen(["true"])
    gone.wait()
    lock.write_text(json.dumps({"pid": gone.pid, "host": socket.gethostname()}))
    messages = []
    fd_a = li._take_lock(lock, "r1", messages.append)  # A takes over the stale lock
    assert any(f"stale run.lock: process {gone.pid}" in m for m in messages)
    assert json.loads(lock.read_text())["pid"] == os.getpid()
    monkeypatch.setattr(li, "_pid_alive", lambda pid: False)  # B thinks A is gone
    with pytest.raises(li.GuardError, match="another run of r1 is going"):
        li._take_lock(lock, "r1", messages.append)
    assert lock.exists() and json.loads(lock.read_text())["pid"] == os.getpid()
    li._release_lock(fd_a, lock)
    assert not lock.exists()
    li._release_lock(li._take_lock(lock, "r1", messages.append), lock)  # free again


def test_a_lock_held_by_a_killed_run_is_free_at_once(tmp_path):
    """The kernel releases the flock when the holder dies (kill -9): the next run takes over."""
    lock = tmp_path / "run.lock"
    code = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from ai_diabetology import local_institutions as li\n"
        f"li._take_lock(Path({str(lock)!r}), 'r1', print)\n"
        "print('held', flush=True)\n"
        "time.sleep(60)\n"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", code],
        stdout=subprocess.PIPE,
        text=True,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )
    try:
        assert holder.stdout.readline().strip() == "held"
        with pytest.raises(li.GuardError, match="another run of r1 is going"):
            li._take_lock(lock, "r1", lambda m: None)
    finally:
        holder.kill()
        holder.wait()
    messages = []
    li._release_lock(li._take_lock(lock, "r1", messages.append), lock)
    assert any(f"process {holder.pid} is not running" in m for m in messages)


def test_the_answer_schema_names_each_roles_own_booleans(protocol, settings):
    """R2-4: answer_schema named merge's 'same' in the read stage's code, so a new boolean merge
    field stopped r1 and r2; the schema of each role is as before."""
    assert "same" not in inspect.getsource(li.answer_schema)
    cli = protocol["labeling"]["cli"]
    for reading, flags in (
        ("r1", {"identifiable"}),
        ("settle", {"identifiable"}),
        ("merge1", {"same"}),
    ):
        cmd = li.reading_spec(reading, Path("/nonexistent") / reading, cli, settings).command
        props = json.loads(cmd[cmd.index("--json-schema") + 1])["properties"]["answers"]["items"]
        booleans = {k for k, v in props["properties"].items() if v["type"] == "boolean"}
        assert booleans == flags, reading


def test_the_prompts_say_the_site_countries_are_mostly_in_text_order():
    """R2-12: u5342da06f1b5 shows 'DE; ES; SE; BE; AT; GB; PL; AU; US' with US, its first
    organization's country, last (L8's list of sites lacks it), while the prompts said the codes
    were in text order."""
    for role in ("read", "settle"):
        text = " ".join(li.system_prompt(role).split())
        assert "several codes in text order" not in text
        assert "mostly in text order; the parser's own site country may come last" in text
    assert li.site_countries("US", "resolved", True, "DE|ES|AU") == ("US", "DE; ES; AU; US")


# --- Resolve-side round (27 Nov 2026, evening, before resolve): revised_2 and B1-B18 ----------
# Each test is built from the real unit or ROR record the verification of the build named
# (workflow wf_1777a12e-eb3; scratchpad/verify/digest/all.json). The ROR records are shortened
# copies of the real ones (IDs real where the evidence gives them).


def mini_index(*records):
    out = {ror.short_id(r["id"]): r for r in records}
    assert "" not in out and len(out) == len(records)  # every made-up ID is a valid ROR ID
    return li.build_index(out)


def resolved(idx, terms, name, cc, city="", unit=None, **kw):
    ans = generic_answer(institution_name=name, country_code=cc, campus_or_city=city, **kw)
    return li.resolve_unit(ans, unit or {"site_country": cc}, idx, terms)


def test_folded_retry_links_legal_forms_and_function_words(terms):
    """A2 (revised_2.folded_retry): 13 of 292 real identifiable answers missed a ROR record by a
    legal-form or a function word ("Medtronic, Inc.", "Novo Nordisk Inc.", "Bayer AG", "Antaros
    Medical AB", "Medical University of Plovdiv" against ROR's "Medical University Plovdiv")."""
    idx = mini_index(
        org("00grd1h17", "Medtronic (United States)", "US", "Minneapolis", types=["company"]),
        org("011y67d23", "Novo Nordisk (United States)", "US", "Plainsboro", types=["company"]),
        org("04hmn8g73", "Bayer (Germany)", "DE", "Leverkusen", types=["company"]),
        org("029v5hv47", "Antaros Medical (Sweden)", "SE", "Mölndal", types=["company"]),
        org("02kzxd152", "Medical University Plovdiv", "BG", "Plovdiv"),
        org("01nh3sx96", "Geriatric Research Education and Clinical Center", "US", "Little Rock"),
        org("0foldaa01", "Gamma Analytics of Leeds", "GB", "Leeds", types=["company"]),
        org("0foldbb02", "Gamma Analytics Leeds", "GB", "York", types=["company"]),
    )
    for name, cc, rid in [
        ("Medtronic, Inc.", "US", "00grd1h17"),
        ("Novo Nordisk Inc.", "US", "011y67d23"),
        ("Bayer AG", "DE", "04hmn8g73"),
        ("Antaros Medical AB", "SE", "029v5hv47"),
        ("Medical University of Plovdiv", "BG", "02kzxd152"),
    ]:
        r = li.lookup_name(idx, name, cc, [], terms)
        assert (r.status, r.ror_id, r.found_by) == ("none", rid, "folded"), name
    assert li.fold_name(li.normalize("Novo Nordisk A/S")) == "novo nordisk"
    assert li.fold_name(li.normalize("Merck & Co., Inc.")) == "merck"
    assert li.lookup_name(idx, "Medtronic, Inc.", "GB", [], terms).ror_id == ""  # the country
    # a generic name is never folded: the VA's GRECCs are many, ROR holds one
    assert (
        li.lookup_name(idx, "Geriatric Research Education Clinical Center", "US", [], terms).ror_id
        == ""
    )
    # the one-record rule: two records fold to one name
    assert li.lookup_name(idx, "Gamma Analytics Leeds Ltd", "GB", ["leeds"], terms).ror_id == ""
    row = resolved(idx, terms, "Medtronic, Inc.", "US")
    assert row["ror_id"] == "00grd1h17" and "link_folded" in row["flags"]


def test_several_records_of_a_name_take_the_one_in_the_units_city(terms):
    """A1 (3) (revised_2.ror_by_city, RM7): 'Queen Elizabeth Hospital', London (ROR also has
    Gateshead and King's Lynn) went local. Two records of the name in the unit's city: no pick
    (F9, mutant M07 took the first)."""
    idx = mini_index(
        org("00p6q5476", "Queen Elizabeth Hospital", "GB", "London", types=["healthcare"]),
        org("0qehgat01", "Queen Elizabeth Hospital", "GB", "Gateshead", types=["healthcare"]),
        org("0qehkin02", "Queen Elizabeth Hospital", "GB", "King's Lynn", types=["healthcare"]),
        org("0stpaul01", "St Paul's Hospital", "CA", "Vancouver", types=["healthcare"]),
        org("0stpaul02", "St Paul's Hospital", "CA", "Vancouver", types=["healthcare"]),
        org("0stpaul03", "St Paul's Hospital", "CA", "Saskatoon", types=["healthcare"]),
    )
    r = li.lookup_name(idx, "Queen Elizabeth Hospital", "GB", ["london"], terms)
    assert (r.status, r.ror_id, r.found_by) == ("ambiguous", "00p6q5476", "by_city")
    assert li.lookup_name(idx, "Queen Elizabeth Hospital", "GB", [], terms).ror_id == ""
    assert li.lookup_name(idx, "Queen Elizabeth Hospital", "GB", ["leeds"], terms).ror_id == ""
    row = resolved(idx, terms, "Queen Elizabeth Hospital", "GB", "London")
    assert "link_by_city" in row["flags"]
    r = li.lookup_name(idx, "St Paul's Hospital", "CA", ["vancouver"], terms)
    assert (r.status, r.ror_id) == ("ambiguous", "")
    assert li.lookup_name(idx, "St Paul's Hospital", "CA", ["saskatoon"], terms).ror_id == (
        "0stpaul03"
    )


def test_the_city_pick_takes_generic_names_too_as_decided(terms):
    """F1, F2, RB3: the city pick skipped generic names, which decision ror_by_city (3) does not
    say. On the proxy it blocked 15 right links (NIPER Mohali, Kolkata and Guwahati, Government
    Medical College and Hospital Chandigarh, Federal Medical Centre Abeokuta and Umuahia,
    Federal University of Technology Akure) to keep 1 wrong one out (CTSI Boston), and the
    city-suffix retry undid it whenever the reader wrote the city into the name. As decided,
    and kept by revised_3.city_pick_generic_names (Uday, 27 Nov 2026), Tufts' CTSI, Boston,
    takes Boston University's CTSI (04hs54263), the only Boston record: a documented known wrong
    pick (16 proxy links, 15 right), flagged link_by_city."""
    niper = "National Institute of Pharmaceutical Education and Research"
    idx = mini_index(
        org("03e4nh963", "Federal Medical Centre", "NG", "Abeokuta", types=["healthcare"]),
        org("026dr4n55", "Federal Medical Centre", "NG", "Umuahia", types=["healthcare"]),
        org("0fmcowo01", "Federal Medical Centre", "NG", "Owo", types=["healthcare"]),
        org("04p9b6182", niper, "IN", "Guwahati"),
        org("0418yqg16", niper, "IN", "Mohali"),
        org("04t67vr60", niper, "IN", "Kolkata"),
        org("04hs54263", "Clinical and Translational Science Institute", "US", "Boston"),
        org("0ctsipt01", "Clinical and Translational Science Institute", "US", "Pittsburgh"),
    )
    for name, cc, city, rid in [
        ("Federal Medical Centre", "NG", "abeokuta", "03e4nh963"),
        ("Federal Medical Centre", "NG", "umuahia", "026dr4n55"),
        (niper, "IN", "guwahati", "04p9b6182"),
        (niper, "IN", "mohali", "0418yqg16"),
        ("Clinical and Translational Science Institute", "US", "boston", "04hs54263"),
    ]:
        assert li.is_generic(li.normalize(name), terms), name
        r = li.lookup_name(idx, name, cc, [city], terms)
        assert (r.status, r.ror_id, r.found_by) == ("ambiguous", rid, "by_city"), (name, city)
    assert li.lookup_name(idx, "Federal Medical Centre", "NG", [], terms).ror_id == ""
    # the name as written finds no record ('Federal Medical Centre Umuahia', 'NIPER Guwahati':
    # rule 5 keeps the campus); the city-suffix retry of the answer, decided in revised_3 and
    # run last, takes the record in the city (the next tests)
    for name, cc, city, rid in [
        ("Federal Medical Centre Umuahia", "NG", "umuahia", "026dr4n55"),
        (f"{niper} Guwahati", "IN", "guwahati", "04p9b6182"),
    ]:
        r = li.lookup_name(idx, name, cc, [city], terms)
        assert (r.status, r.ror_id) == ("none", ""), name
        link, _ = li.lookup_answer(idx, {"institution_name": name}, cc, [city], terms)
        assert (link.ror_id, link.found_by) == (rid, "city_suffix"), name
    row = resolved(idx, terms, "Federal Medical Centre", "NG", "Umuahia")
    assert row["ror_id"] == "026dr4n55" and "link_by_city" in row["flags"]


def test_a_name_without_a_record_takes_its_one_campus_in_the_units_city(terms):
    """A1 (2) (revised_2.ror_by_city, decision e1): 'University of North Carolina', Chapel Hill,
    and 'Imperial College', London, have no record of their own; they went local (19 and 11
    proxy units) although their campus is in ROR."""
    idx = mini_index(
        org("0130frc33", "University of North Carolina at Chapel Hill", "US", "Chapel Hill"),
        org("04fnxsj42", "University of North Carolina at Greensboro", "US", "Greensboro"),
        org("04dawnj30", "University of North Carolina at Charlotte", "US", "Charlotte"),
        org("041kmwe10", "Imperial College London", "GB", "London"),
    )
    r = li.lookup_name(idx, "University of North Carolina", "US", ["chapel hill"], terms)
    assert (r.status, r.family_rule, r.ror_id, r.found_by) == (
        "none",
        "member_in_city",
        "0130frc33",
        "campus_in_city",
    )
    r = li.lookup_name(idx, "University of North Carolina", "US", [], terms)
    assert (r.ror_id, r.family_rule) == ("", "no_member_in_city")
    assert li.lookup_name(idx, "Imperial College", "GB", ["london"], terms).ror_id == "041kmwe10"
    row = resolved(idx, terms, "Imperial College", "GB", "London")
    assert "link_campus_in_city" in row["flags"]


def test_a_shared_name_carries_its_city_in_the_key(terms):
    """A3 (revised_2.city_in_shared_keys, RM5): 'university of texas|US' pooled UT institutions
    in Galveston, Houston and San Antonio under one local ID. The name leads two or more campus
    records, so its key carries the city; Galveston takes its campus (e1); a unit without a
    city keeps name|CC with a flag."""
    idx = mini_index(
        org("00hj54h04", "The University of Texas at Austin", "US", "Austin"),
        org("01kd65564", "The University of Texas at San Antonio", "US", "San Antonio"),
        org("016tfm930", "The University of Texas Medical Branch at Galveston", "US", "Galveston"),
        org(
            "03gds6c39", "The University of Texas Health Science Center at Houston", "US", "Houston"
        ),
    )
    assert idx.name_shared("university of texas", "US")
    houston = resolved(idx, terms, "University of Texas", "US", "Houston")
    tyler = resolved(idx, terms, "University of Texas", "US", "Tyler")
    none = resolved(idx, terms, "University of Texas", "US")
    assert houston["key"] == "university of texas|US|houston" and houston["key_kind"] == "shared"
    assert tyler["key"] == "university of texas|US|tyler"
    assert none["key"] == "university of texas|US"
    assert "shared_name_key_without_city" in none["flags"]
    assert resolved(idx, terms, "University of Texas", "US", "Galveston")["ror_id"] == "016tfm930"
    plain = resolved(idx, terms, "Riverside Clinic", "GB", "Leeds")
    assert plain["key"] == "riverside clinic|GB" and plain["key_kind"] == "plain"


def test_agreed_names_with_two_cities_go_to_the_settle_reading():
    """A4 (1) (revised_2.settle_and_merge, decision d): 'University of Illinois' with r1 Chicago
    and r2 Urbana agreed and took r1's city, which decides the campus."""
    il = {"name": "University of Illinois", "cc": "US"}
    assert not li.readings_agree(
        rec(**il, campus_or_city="Chicago"), rec(**il, campus_or_city="Urbana")
    )
    assert not li.readings_agree(
        rec(**il, campus_or_city="Anschutz Medical Campus"), rec(**il, campus_or_city="Aurora")
    )
    for a, b in [("München", "Munich"), ("Goyang-si", "Goyang"), ("Shabestar Branch", "Shabestar")]:
        assert li.readings_agree(rec(campus_or_city=a), rec(campus_or_city=b)), (a, b)
    assert li.readings_agree(rec(campus_or_city=""), rec(campus_or_city="Urbana"))
    assert li.readings_agree(rec(False), rec(False))
    a = li.agreement(
        {"u1": rec(**il, campus_or_city="Chicago"), "u2": rec()},
        {"u1": rec(**il, campus_or_city="Urbana"), "u2": rec()},
    )
    assert a["both_identifiable_same_name_and_country_cities_differ"] == 1 and a["agree"] == 1


def test_every_pair_inside_a_joined_group_is_read_and_a_group_merges_only_as_a_clique(
    monkeypatch,
):
    """A4 (2) (revised_2.settle_and_merge, decision b, F6): 'university of napoli federico ii'
    and 'federico ii university of naples' were never paired (Jaccard 0.67), so the six
    Federico II keys could never merge; a hub ('university of texas|US') joined to two UT
    institutions merges with neither once their own pair is read as different."""
    e = entries(
        [
            ("federico ii university|IT", "x", "federico ii university", "IT", "", 0, 8),
            (
                "federico ii university of naples|IT",
                "x",
                "federico ii university of naples",
                "IT",
                "",
                0,
                3,
            ),
            (
                "university of napoli federico ii|IT",
                "x",
                "university of napoli federico ii",
                "IT",
                "",
                0,
                1,
            ),
        ]
    )
    pairs = li.merge_candidates(e)
    tests = {(p["key_a"], p["key_b"]): p["tests"] for p in pairs}
    assert tests[
        ("federico ii university of naples|IT", "university of napoli federico ii|IT")
    ] == ("component")
    assert {p["component_size"] for p in pairs} == {3} and len(pairs) == 3
    m = {p["pair_id"]: YES for p in pairs}
    key_map, merges, _, conflicts = li.merge_groups(
        e["key"], dict(zip(e["key"], e["n_units"], strict=True)), pairs, m, m
    )
    assert len(set(key_map.values())) == 1 and conflicts.empty
    hub = entries(
        [
            ("university of texas|US", "x", "university of texas", "US", "", 0, 6),
            (
                "university of texas medical branch|US",
                "x",
                "university of texas medical branch",
                "US",
                "",
                0,
                2,
            ),
            (
                "university of texas health science center|US",
                "x",
                "university of texas health science center",
                "US",
                "",
                0,
                2,
            ),
        ]
    )
    hp = li.merge_candidates(hub)
    leaf = next(p for p in hp if p["tests"] == "component")
    ans = {p["pair_id"]: (NO if p is leaf else YES) for p in hp}
    key_map, _, _, conflicts = li.merge_groups(
        hub["key"], dict(zip(hub["key"], hub["n_units"], strict=True)), hp, ans, ans
    )
    assert len(set(key_map.values())) == 3
    assert len(conflicts) == 1 and conflicts.loc[0, "pairs_not_read"] == 0
    comp = li.merge_components(hp)
    assert comp.loc[0, "every_pair_read"] and comp.loc[0, "size"] == 3
    # F5: the decided rule reads every pair of a group, so a group above the safety bound stops
    # the step instead of being read on its candidate pairs only (the cap of 20 read 33 of the
    # 276 pairs of the proxy's 24-key UC group); a group of exactly the bound is read in full
    monkeypatch.setattr(li, "MERGE_COMPONENT_CAP", 3)
    assert len(li.merge_candidates(e)) == 3
    monkeypatch.setattr(li, "MERGE_COMPONENT_CAP", 2)
    with pytest.raises(li.GuardError, match="more than 2 keys .* every pair inside a group"):
        li.merge_candidates(e)


def test_two_different_known_names_are_both_looked_up(terms):
    """B1 (OD-1): two readings agreed on 'University of Medicine and Pharmacy "Grigore T. Popa"'
    and gave two known names; finalize dropped both and the unit lost its ROR link (6 of 188
    agreed scratch-test units, among them Rouen Normandy, Xiangya and West China Hospital)."""
    idx = mini_index(
        org("03hd30t45", "Grigore T. Popa University of Medicine and Pharmacy", "RO", "Iasi"),
        org(
            "03nhjew95",
            "Université de Rouen Normandie",
            "FR",
            "Rouen",
            labels=["University of Rouen Normandy"],
        ),
        org("0knowa001", "Alpha Medical Institute", "GB", "Leeds"),
        org("0knowb002", "Beta Medical Institute", "GB", "Leeds"),
    )
    a = rec(
        name="University of Medicine and Pharmacy Iasi",
        known_official_name="Grigore T. Popa University of Medicine and Pharmacy",
    )
    b = rec(
        name="University of Medicine and Pharmacy Iasi",
        known_official_name="Grigore T. Popa University of Medicine and Pharmacy Iasi",
    )
    row = li.final_answer_row("u1", a, b, None)
    assert row["known_official_name"] and row["known_official_name_r2"]
    popa = {
        "institution_name": 'University of Medicine and Pharmacy "Grigore T. Popa"',
        "known_official_name": "Grigore T. Popa University of Medicine and Pharmacy",
        "known_official_name_r2": "Grigore T. Popa University of Medicine and Pharmacy Iasi",
    }
    link, tries = li.lookup_answer(idx, popa, "RO", [], terms)
    assert link.ror_id == "03hd30t45" and [f for f, _ in tries][1:] == list(li.KNOWN_FIELDS)
    rouen = {
        "institution_name": "UNIROUEN",
        "known_official_name": "University of Rouen Normandy",
        "known_official_name_r2": "Universite de Rouen Normandie",
    }
    assert li.lookup_answer(idx, rouen, "FR", [], terms)[0].ror_id == "03nhjew95"
    clash = {
        "institution_name": "AMI",
        "known_official_name": "Alpha Medical Institute",
        "known_official_name_r2": "Beta Medical Institute",
    }
    assert li.lookup_answer(idx, clash, "GB", [], terms)[0] is None
    row = li.resolve_unit(
        {**generic_answer(country_code="GB"), **clash}, {"site_country": "GB"}, idx, terms
    )
    assert row["ror_id"] == "" and "known_name_disagree_no_link" in row["flags"]


def test_conflict_keys_are_json_lists_and_flag_their_keys(dump):
    """B2 (RM9): keys hold '|', so the '|'-joined merge_conflicts.keys split on '|' flagged 0 of
    1,545 keys in 133 conflict components (the manifest counted 1,627 fragments)."""
    keys = ["x clinic|GB", "x clinic leeds|GB", "x clinic|GB|leeds"]
    pairs = [
        pair("p1", "x clinic leeds|GB", "x clinic|GB"),
        pair("p2", "x clinic leeds|GB", "x clinic|GB|leeds"),
        pair("p3", "x clinic|GB", "x clinic|GB|leeds"),
    ]
    ans = {"p1": YES, "p2": YES, "p3": NO}
    _, _, _, conflicts = li.merge_groups(keys, {k: 1 for k in keys}, pairs, ans, ans)
    assert load_script().conflict_key_set(conflicts) == set(keys)
    first = pd.DataFrame([first_row("u1"), first_row("u2")])
    res = pd.DataFrame(
        [
            resolved_row("u1", key="riverside clinic|GB", name="Riverside Clinic"),
            resolved_row("u2", key="riverside clinic|GB|leeds", name="Riverside Clinic"),
        ]
    )
    gid = li.local_id("riverside clinic|GB")
    _, registry = li.assemble(
        first, res, {"riverside clinic|GB": gid, "riverside clinic|GB|leeds": gid}, {}, dump, len
    )
    assert json.loads(registry.loc[0, "merged_keys"]) == ["riverside clinic|GB|leeds"]


def test_shared_descriptive_names_are_generic_and_keyed_by_their_city(terms):
    """B3 (RM6): 'federal medical center|NG' pooled Abeokuta and Umuahia, and 'health management
    center', 'college of life sciences', 'rural health resource center', 'cardiovascular research
    institute' pooled their cities, because one word was missing from the generic words; the
    prepare-time list is unchanged (read pin)."""
    for w in ("federal", "management", "information", "examination", "physical", "life"):
        assert w in li.GENERIC_WORDS and w not in li.PREP_GENERIC_WORDS
    idx = li.build_index({})
    a = resolved(idx, terms, "Federal Medical Centre", "NG", "Abeokuta")
    u = resolved(idx, terms, "Federal Medical Centre", "NG", "Umuahia")
    assert a["generic"] and a["key"] == "federal medical center|NG|abeokuta" != u["key"]
    for name in (
        "Health Management Center",
        "College of Life Sciences",
        "Rural Health Resource Center",
        "Cardiovascular Research Institute",
        "Higher Institute of Engineering and Technology",
        "Geriatric Research Education Clinical Center",
    ):
        assert li.is_generic(li.normalize(name), terms), name


def test_city_variants_and_transliterations_compare_equal(terms):
    """B4 (RM10, OD-5): NIT Calicut (ROR city Kozhikode), NIT Trichy (ROR Tiruchchirappalli),
    Heinrich Heine University 'duesseldorf'/'dusseldorf' and 17 unit cities written Duesseldorf,
    Luebeck, Tuebingen, Goettingen, Muenster or Wuerzburg failed the city test."""
    for a, b in [
        ("Duesseldorf", "Düsseldorf"),
        ("Tuebingen", "Tübingen"),
        ("Goettingen", "Göttingen"),
        ("Gießen", "Giessen"),
        ("Calicut", "Kozhikode"),
        ("Trichy", "Tiruchchirappalli"),
        ("Bombay", "Mumbai"),
        ("Bangalore", "Bengaluru"),
        ("Peking", "Beijing"),
        ("Poona", "Pune"),
        ("Dae-gu", "Daegu"),
        ("Beersheba", "Be'er Sheva"),
    ]:
        assert li.city_match(a) == li.city_match(b), (a, b)
    assert li.city_match("Seoul") != li.city_match("Busan")
    assert li.PREP_CITY_VARIANTS.get("calicut") is None  # the prepare-time table is unchanged
    idx = mini_index(
        org("03yyd7552", "National Institute of Technology Calicut", "IN", "Kozhikode"),
        org(
            "047x65e68",
            "National Institute of Technology Tiruchirappalli",
            "IN",
            "Tiruchchirappalli",
        ),
        org(
            "0manit001",
            "Maulana Azad National Institute of Technology",
            "IN",
            "Bhopal",
            aliases=["National Institute of Technology"],
        ),
    )
    nit = "National Institute of Technology"
    assert li.lookup_name(idx, nit, "IN", ["calicut"], terms).ror_id == "03yyd7552"
    assert li.lookup_name(idx, nit, "IN", ["trichy"], terms).ror_id == "047x65e68"


@pytest.mark.parametrize(
    "text, location, other",
    [
        # 'veterans affairs medical center|US|ca' pooled every California VA hospital
        ("Veterans Affairs Medical Center, Mather, CA, USA", "", "Mather"),
        ("University of Texas, Austin, TX, USA", "", "Austin"),  # 'tx' was the key's city
        ("Washington State University, Pullman, Washington, USA", "", "Pullman"),
        # F11, RB6: a street is no other-segment place
        (
            "Department of Medicine, Mount Sinai Hospital, 1 Gustave L. Levy Place, New York, "
            "NY 10029, USA",
            "New York",
            "",
        ),
        ("Center for Health, Washington, DC 20001, USA", "Washington", ""),
    ],
)
def test_a_state_or_province_is_never_a_city_fallback(vocab, text, location, other):
    """B5 (RM11, the fidelity lens's missed item): the fallback city took the first location
    segment, often a state ('tx', 'ca', 'nh', 'tamil nadu'), so one key pooled a state's
    institutions and split one institution between its city and its state."""
    p = li.text_places(text, vocab)
    assert (p["location"], p["other"]) == (location, other)


def test_a_generic_fallback_never_takes_a_state(vocab, terms):
    text = "Veterans Affairs Medical Center, Mather, CA, USA"
    unit = {"site_country": "US", "places": json.dumps(li.text_places(text, vocab))}
    row = resolved(li.build_index({}), terms, "Veterans Affairs Medical Center", "US", unit=unit)
    assert row["key"] == "veterans affairs medical center|US|mather"


def test_the_readers_city_drops_campus_words_and_joins_the_text_cities(index, terms):
    """B6 (the resolve lens's missed item): 'Islamic Azad University' with campus_or_city
    'Shabestar Branch' gave no link, and 'University of Colorado' with 'Anschutz Medical
    Campus' gave none although the text named Aurora: the reader's value alone was used."""
    idx = mini_index(
        org("01kzn7k21", "Islamic Azad University", "IR", "Tehran"),
        org("03b49d241", "Islamic Azad University Shabestar", "IR", "Shabestar"),
        org("0iausar01", "Islamic Azad University Sarab", "IR", "Sarab"),
    )
    assert li.strip_campus("Shabestar Branch") == "Shabestar"
    assert li.strip_campus("Campus Benjamin Franklin") == "Benjamin Franklin"
    row = resolved(idx, terms, "Islamic Azad University", "IR", "Shabestar Branch")
    assert row["ror_id"] == "03b49d241"
    unit = {"site_country": "US", "text_cities": "aurora", "text_city": "aurora"}
    row = resolved(index, terms, "University of Colorado", "US", "Anschutz Medical Campus", unit)
    assert row["ror_id"] == "03wmf1y16"


def test_a_generic_name_without_city_or_country_is_keyed_by_its_own_unit(terms):
    """B7 (the resolve lens's missed item): 'school of medicine||' pooled unrelated units
    ('Department of Epidemiology and Public Health, School of Medicine', ...)."""
    idx = li.build_index({})
    keys = []
    for uk in (
        "department of epidemiology and public health, school of medicine",
        "family and community medicine, school of medicine",
    ):
        row = resolved(
            idx, terms, "School of Medicine", "", unit={"site_country": "", "unit_key": uk}
        )
        assert row["key"] == uk and row["key_kind"] == "unit_key"
        assert "generic_key_without_city" in row["flags"]
        keys.append(row["key"])
    assert keys[0] != keys[1]
    assert resolved(idx, terms, "School of Medicine", "US")["key"] == "school of medicine|US|"


def test_campus_or_branch_makes_a_campus_only_when_it_closes_the_added_words(terms):
    """B8 (RM2, OD-3): 'University of Colorado Anschutz Medical Campus Cancer Center' counted as
    a campus of the University of Colorado (5 Aurora units without a link); 'Campus Management
    Research Center, The University of Tokyo' made UTokyo a multi-campus name (no link without
    a city); 'Chinese Academy of Sciences Chengdu Branch Staff University' took CAS units in
    Chengdu."""
    idx = mini_index(
        org(
            "00jc20583",
            "University of Colorado System",
            "US",
            "Boulder",
            aliases=["University of Colorado"],
        ),
        org(
            "03wmf1y16",
            "University of Colorado Anschutz",
            "US",
            "Aurora",
            aliases=["University of Colorado Anschutz Medical Campus"],
        ),
        org(
            "04cqn7d42",
            "University of Colorado Cancer Center",
            "US",
            "Aurora",
            aliases=["University of Colorado Anschutz Medical Campus Cancer Center"],
        ),
        org("057zh3y96", "The University of Tokyo", "JP", "Tokyo"),
        org(
            "0455r9x22",
            "Campus Management Research Center, Graduate School of Engineering, "
            "The University of Tokyo",
            "JP",
            "Tokyo",
            aliases=["University of Tokyo Campus Management Research Center"],
        ),
        org("034t30j35", "Chinese Academy of Sciences", "CN", "Beijing"),
        org(
            "0casstf01",
            "Chinese Academy of Sciences Chengdu Branch Staff University",
            "CN",
            "Chengdu",
        ),
        org("0cascdb01", "Chinese Academy of Sciences Chengdu Branch", "CN", "Chengdu"),
        org("01kzn7k21", "Islamic Azad University", "IR", "Tehran"),
        org("0iausrb01", "Islamic Azad University Science and Research Branch", "IR", "Tehran"),
    )
    assert not idx.is_campus("04cqn7d42", "university of colorado")
    assert idx.is_campus("03wmf1y16", "university of colorado")
    assert not idx.is_campus("0455r9x22", "university of tokyo")
    assert not idx.is_campus("0casstf01", "chinese academy of sciences")
    assert idx.is_campus("0cascdb01", "chinese academy of sciences")
    assert idx.is_campus("0iausrb01", "islamic azad university")
    r = li.lookup_name(idx, "University of Colorado", "US", ["aurora"], terms)
    assert (r.ror_id, r.family_rule) == ("03wmf1y16", "member_in_city")
    assert li.lookup_name(idx, "University of Tokyo", "JP", [], terms).ror_id == "057zh3y96"


def test_a_city_inside_the_institutions_name_is_not_the_units(vocab, terms):
    """B10 (RM3, OD-6): 'Manipal University, Jaipur' had the cities manipal and jaipur and linked
    to Manipal Academy of Higher Education (Manipal), not Manipal University Jaipur."""
    idx = mini_index(
        org(
            "02xzytt36",
            "Manipal Academy of Higher Education",
            "IN",
            "Manipal",
            aliases=["Manipal University"],
        ),
        org("040h76494", "Manipal University Jaipur", "IN", "Jaipur"),
    )
    text = (
        "Department of Computer Science and Engineering, Manipal University, Jaipur, Rajasthan, "
        "303007, India"
    )
    unit = {"site_country": "IN", "places": json.dumps(li.text_places(text, vocab))}
    assert resolved(idx, terms, "Manipal University", "IN", unit=unit)["ror_id"] == "040h76494"
    # a city the text also names outside the organization stays
    kept = li.outside_name(["Guayaquil", "Salvador"], "universidad de guayaquil", [])
    assert kept == ["Guayaquil", "Salvador"]
    assert li.outside_name(["Manipal", "Jaipur"], "manipal university", ["Manipal"]) == ["Jaipur"]


def test_a_known_names_exact_link_comes_before_a_retry_link(terms):
    """RB4: unit ubd65c6699809, 'Department of Endocrinology, Jiangsu Provincial People's
    Hospital, Nanjing 210029, Jiangsu Province, China', linked through the campus pick (e1) to
    Jiangsu Shengze Hospital (alias 'Jiangsu Provincial People's Hospital Shengze Branch', ROR
    city Nanjing), and the reader's right known name 'Jiangsu Province Hospital' was never looked
    up: a retry link of institution_name returned before any known name was tried."""
    idx = mini_index(
        org(
            "056bjcd96",
            "Jiangsu Shengze Hospital",
            "CN",
            "Nanjing",
            types=["healthcare"],
            aliases=["Jiangsu Provincial People's Hospital Shengze Branch"],
        ),
        org(
            "04py1g812",
            "Jiangsu Province Hospital",
            "CN",
            "Nanjing",
            types=["healthcare"],
            aliases=["First Affiliated Hospital of Nanjing Medical University"],
        ),
        org("00grd1h17", "Medtronic (United States)", "US", "Minneapolis", types=["company"]),
        org("0nanjgc01", "Nanjing Gamma Clinic", "CN", "Nanjing", types=["company"]),
    )
    written = "Jiangsu Provincial People's Hospital"
    r = li.lookup_name(idx, written, "CN", ["nanjing"], terms)
    assert (r.ror_id, r.found_by) == ("056bjcd96", "campus_in_city")  # the retry alone
    ans = {"institution_name": written, "known_official_name": "Jiangsu Province Hospital"}
    link, tries = li.lookup_answer(idx, ans, "CN", ["nanjing"], terms)
    assert (link.ror_id, link.found_by) == ("04py1g812", "exact")
    assert [f for f, _ in tries] == ["institution_name", "known_official_name"]
    unit = {"site_country": "CN", "text_cities": "Nanjing"}
    row = li.resolve_unit({**generic_answer(country_code="CN"), **ans}, unit, idx, terms)
    assert row["ror_id"] == "04py1g812" and "link_via_known_name" in row["flags"]
    # without a known name that links exactly, the retry link stands
    link, _ = li.lookup_answer(idx, {"institution_name": written}, "CN", ["nanjing"], terms)
    assert link.ror_id == "056bjcd96"
    ans = {"institution_name": written, "known_official_name": "Jiangsu Hospital Group"}
    assert li.lookup_answer(idx, ans, "CN", ["nanjing"], terms)[0].ror_id == "056bjcd96"
    # two retry links: institution_name's comes first (a known name's retry link is no exact one)
    ans = {"institution_name": written, "known_official_name": "Nanjing Gamma Clinic Ltd"}
    assert li.lookup_name(idx, "Nanjing Gamma Clinic Ltd", "CN", [], terms).found_by == "folded"
    assert li.lookup_answer(idx, ans, "CN", ["nanjing"], terms)[0].ror_id == "056bjcd96"
    # an exact link of institution_name never looks a known name up
    ans = {"institution_name": "Jiangsu Province Hospital", "known_official_name": "Medtronic"}
    link, tries = li.lookup_answer(idx, ans, "CN", ["nanjing"], terms)
    assert link.ror_id == "04py1g812" and len(tries) == 1


def test_a_known_name_that_links_needs_the_other_to_find_nothing(terms):
    """F9 (mutant M05: 'if a.linked and finds_nothing(b)' read as 'if a.linked'): two known
    names, one links and the other is ambiguous or a family no-link: no link (OD-1). A known
    name equal to the written name reuses its result (mutant M48 skipped it)."""
    idx = mini_index(
        org("0knowa001", "Alpha Medical Institute", "GB", "Leeds"),
        org("0aaaaaa11", "Saint Mary Hospital", "GB", "Leeds", types=["healthcare"]),
        org("0bbbbbb22", "Saint Mary Hospital", "GB", "York", types=["healthcare"]),
        org("0gamuni01", "Gamma University Leeds", "GB", "Leeds"),
        org("0gamuni02", "Gamma University York", "GB", "York"),
    )
    ambiguous = {
        "institution_name": "AMI",
        "known_official_name": "Alpha Medical Institute",
        "known_official_name_r2": "Saint Mary Hospital",
    }
    assert li.lookup_answer(idx, ambiguous, "GB", [], terms)[0] is None
    family = {**ambiguous, "known_official_name_r2": "Gamma University"}
    link, tries = li.lookup_answer(idx, family, "GB", [], terms)
    assert link is None and tries[-1][1].family_rule == "no_member_in_city"
    nothing = {**ambiguous, "known_official_name_r2": "Omega Institute of Nowhere"}
    assert li.lookup_answer(idx, nothing, "GB", [], terms)[0].ror_id == "0knowa001"
    same = {
        "institution_name": "Saint Mary Hospital",
        "known_official_name": "Saint Mary Hospital",
        "known_official_name_r2": "Alpha Medical Institute",
    }
    link, tries = li.lookup_answer(idx, same, "GB", [], terms)
    assert link is None and [f for f, _ in tries] == ["institution_name", "known_official_name_r2"]


def test_the_campus_pick_comes_before_the_folded_retry(terms):
    """F9 (mutant M11: the folded retry before the campus pick passed): the retries are tried in
    the settings' order (ror_lookup.retries)."""
    idx = mini_index(
        org("0deltal01", "Delta College Leeds", "GB", "Leeds"),
        org("0deltai01", "Delta College Inc", "GB", "York", types=["company"]),
    )
    r = li.lookup_name(idx, "Delta College", "GB", ["leeds"], terms)
    assert (r.ror_id, r.found_by) == ("0deltal01", "campus_in_city")
    r = li.lookup_name(idx, "Delta College", "GB", ["york"], terms)
    assert (r.ror_id, r.found_by) == ("0deltai01", "folded")


def test_a_name_is_shared_only_with_two_records_or_two_campuses(terms):
    """F9 (mutants M17, M18: one record or one campus made a name shared): 'university of
    texas' leads several campus records (shared); a name with one active record, or the leading
    part of one campus record, is not shared and keeps name|CC."""
    idx = mini_index(
        org("00hj54h04", "The University of Texas at Austin", "US", "Austin"),
        org("01kd65564", "The University of Texas at San Antonio", "US", "San Antonio"),
        org("0epsuni01", "Epsilon University", "US", "Austin"),
        org("0zetacm01", "Zeta University at Dallas", "US", "Dallas"),
        org("0etahos01", "Eta Hospital", "US", "Dallas", types=["healthcare"]),
        org("0etahos02", "Eta Hospital", "US", "Tyler", types=["healthcare"]),
    )
    assert idx.name_shared("university of texas", "US")
    assert not idx.name_shared("epsilon university", "US")
    assert not idx.name_shared("zeta university", "US")
    assert idx.name_shared("eta hospital", "US")
    row = resolved(idx, terms, "Zeta University", "US", "Houston")
    assert row["key"] == "zeta university|US" and row["key_kind"] == "plain"


def test_a_local_institutions_city_takes_the_most_written_group():
    """F9 (mutant M37: city_mode as a raw mode): 'Düsseldorf' and 'Duesseldorf' are one city
    written two ways, so they outweigh one 'Bonn'."""
    assert li.city_mode(["Düsseldorf", "Duesseldorf", "Bonn"]) == "Duesseldorf"
    assert li.city_mode(["", None]) == ""


def test_the_last_campus_word_closes_the_added_words(terms):
    """F9 (mutant M45: the first campus or branch word instead of the last): the decided wording
    is 'campus or branch closing the added words'."""
    idx = mini_index(
        org("0thetau01", "Theta University", "GB", "Leeds"),
        org("0thetab01", "Theta University Branch Medical Campus", "GB", "York"),
    )
    assert idx.is_campus("0thetab01", "theta university")


def test_two_keys_of_one_name_with_their_cities_are_not_paired():
    """F9 (mutant M49): 'university of texas|US|houston' and '|tyler' name two institutions by
    the key rule, so they are never a merge pair."""
    e = entries(
        [
            ("university of texas|US|houston", "x", "university of texas", "US", "houston", 0, 3),
            ("university of texas|US|tyler", "x", "university of texas", "US", "tyler", 0, 2),
        ]
    )
    e["key_city"] = ["houston", "tyler"]
    assert li.merge_candidates(e) == []


@pytest.mark.parametrize(
    "reader, cities, want",
    [
        # the reader's state is never the key's city (mutant M52)
        ("Goa", [], ""),
        ("Tamil Nadu", ["Dindigul"], "dindigul"),
        # a reader's city the parser reads as a city comes before the text's (mutant M51)
        ("Mohali", ["Chandigarh"], "mohali"),
    ],
)
def test_the_key_city_follows_the_settings_chain(terms, reader, cities, want):
    unit = {"site_country": "IN", "text_cities": "|".join(cities)}
    row = resolved(li.build_index({}), terms, "Government Medical College", "IN", reader, unit)
    assert row["key_city"] == want


def test_a_generic_name_without_a_city_is_keyed_by_its_state(vocab, terms):
    """RB5: NIT Goa (ROR 01vmfpj79, Ponda) and NIT Meghalaya (020vd6n84, Shillong) with a
    reader's 'Goa' or 'Meghalaya' were one key 'national institute of technology|IN|', and the
    registry showed the state 'goa' as the city (the city_match fallback)."""
    idx = li.build_index({})
    nit = "National Institute of Technology"
    goa = resolved(idx, terms, nit, "IN", "Goa")
    meg = resolved(idx, terms, nit, "IN", "Meghalaya")
    assert goa["key"] == "national institute of technology|IN|region:goa" != meg["key"]
    assert "generic_key_by_region" in goa["flags"] and goa["key_city"] == "" == goa["city"]
    text = "Department of Physics, National Institute of Technology, Goa, India"
    unit = {"site_country": "IN", "places": json.dumps(li.text_places(text, vocab))}
    assert resolved(idx, terms, nit, "IN", unit=unit)["key"] == goa["key"]
    assert resolved(idx, terms, nit, "IN")["key"] == "national institute of technology|IN|"
    res = pd.DataFrame([goa, resolved(idx, terms, nit, "IN", "Goa")])
    res["unit_id"] = ["u1", "u2"]
    ent = li.local_entries(res, {}, {})
    assert ent.loc[0, "city"] == "" and ent.loc[0, "n_units"] == 2


@pytest.mark.parametrize(
    "value, want",
    [
        ("Mayagüez", True),
        ("Río Piedras", True),
        ("Shabestar", True),
        ("San Mateo", True),
        ("Quezon City", True),
        ("Mills-Peninsula Health Services", False),
        ("Onze Lieve Vrouwziekenhuis", False),
        ("Buraydah Private Colleges", False),
        ("UCL", False),
        ("IDIBAPS", False),
        ("H.P", False),
        ("Beijing100142", False),
        ("Architecture and Fine Arts", False),
        ("York Avenue", False),
        ("Executive Division", False),
        ("Gustave L. Levy Place", False),
        ("", False),
        # R3-F3: an acronym run into a word (unit ua95f9758f698, "..., Hospital Clinic,
        # IDIBAPS, CIBERehd", took the key city "ciberehd"); a capital inside a place stays
        ("CIBERehd", False),
        ("UCLouvain", False),
        ("IRBLleida", False),
        ("McAllen", True),
        ("DeKalb", True),
    ],
)
def test_an_other_segment_is_a_city_only_when_it_reads_as_a_place(terms, value, want):
    """RB6: 17 of 76 generic keys whose city came from an 'other' segment were no city
    (Mills-Peninsula Health Services, Onze Lieve Vrouwziekenhuis, ULBRA, UCL, IDIBAPS,
    'Beijing100142', 'H.P'), which split Diabetes Research Institute San Mateo into three keys."""
    assert li.place_like(value, terms) is want


def test_an_other_segments_numbers_are_dropped_before_the_place_test(vocab):
    """RB6: 'Central Medical Laboratories, A-6800 Feldkirch, Austria' and 'Air Force Medical
    Center, Beijing100142, China' kept their postal codes in the key's city."""
    assert li.without_numbers("A-6800 Feldkirch") == "Feldkirch"
    assert li.without_numbers("Beijing100142") == "Beijing"
    for text, other in [
        ("Central Medical Laboratories, A-6800 Feldkirch, Austria", "Feldkirch"),
        ("Research Institute for Health and Society, UCL, Belgium", ""),
    ]:
        assert li.text_places(text, vocab)["other"] == other, text


def test_an_acronym_run_into_a_word_is_no_key_city(vocab, terms):
    """R3-F3 (the final check of the resolve-side round: 2 of 770 keyed proxy units took a
    non-place key city): unit ua95f9758f698 gave the generic 'Hospital Clinic' the key
    'hospital clinic||ciberehd'. 'Nutrition' (a subject of a department's name) is a known
    limit (validation.limitations R3-F3)."""
    text = "Biochemistry and Molecular Genetics Department-CDB, Hospital Clinic, IDIBAPS, CIBERehd"
    places = li.text_places(text, vocab)
    assert places["other"] == "" and places["cities"] == []
    ans = generic_answer(institution_name="Hospital Clinic", country_code="")
    unit = {"site_country": "", "places": json.dumps(places), "unit_key": "hospital clinic"}
    row = li.resolve_unit(ans, unit, mini_index(), terms)
    assert (row["key"], row["key_kind"], row["key_city"]) == ("hospital clinic", "unit_key", "")
    text = "University of New Hampshire, Department of Agriculture, Nutrition, and Food Systems"
    assert li.text_places(text, vocab)["other"] == "Nutrition"  # the known limit, as it is
    # revised_3 review (R3A-1, mutant K1): two capitals in a row are enough ('UHasselt', Hasselt
    # University's own name); one capital inside a place's name is no such run
    assert not li.place_like("UHasselt", terms)
    for place in ("McAllen", "DeKalb", "LaGrange", "KwaZulu-Natal"):
        assert li.place_like(place, terms), place


def test_a_shared_name_takes_a_place_from_an_other_segment(vocab, terms):
    """RB6: 45 of 108 shared-name units had no key city, because shared names never used the
    'other' segment: 'university of puerto rico|PR' pooled Mayagüez with Río Piedras."""
    idx = mini_index(
        org("00wek6x04", "University of Puerto Rico at Mayagüez", "PR", "Mayagüez"),
        org("0uprrp001", "University of Puerto Rico Río Piedras Campus", "PR", "San Juan"),
        org("0uprsys01", "University of Puerto Rico System", "PR", "San Juan"),
    )
    keys = []
    for text in (
        "Department of Biology, University of Puerto Rico, Mayagüez Campus, Puerto Rico",
        "Department of Biology, University of Puerto Rico, Río Piedras, Puerto Rico",
    ):
        places = li.text_places(text, vocab)
        unit = {"site_country": "PR", "places": json.dumps(places)}
        row = resolved(idx, terms, "University of Puerto Rico", "PR", unit=unit)
        keys.append((places["other"], row["key"]))
    assert keys[0][0] == "Mayagüez" and keys[0][1] != keys[1][1]


@pytest.mark.parametrize(
    "a, b",
    [("Saga", "Sagae"), ("Saka", "Sakae Ku"), ("Uda Shi", "Ueda"), ("Reggio Emilia", "Reggimilia")],
)
def test_the_digraph_fold_makes_no_two_cities_one(a, b):
    """RB8: folding every ae, oe and ue, across words and at their ends, made three pairs of
    Japanese ROR cities one; the per-word fold inside a word before a consonant makes no two
    cities of one country in the v2.16 dump one, and still reads Duesseldorf as Düsseldorf."""
    assert li.city_match(a) != li.city_match(b)
    assert li.city_match("Duesseldorf") == li.city_match("Düsseldorf")
    assert li.city_match("Koeln") == li.city_match("Köln")


def test_the_agreement_compares_cities_as_the_family_rule_does():
    """F6: the agreement compared the prepare-time city forms, so 'New Delhi' and 'Delhi',
    'Calicut' and 'Kozhikode', 'Duesseldorf' and 'Düsseldorf' went to the settle reading
    although the family rule reads each pair as one city. The settle stage keeps its own copy
    (settle_city_match), equal to city_match on these."""
    for a, b in [
        ("New Delhi", "Delhi"),
        ("Calicut", "Kozhikode"),
        ("Duesseldorf", "Düsseldorf"),
        ("Trichy", "Tiruchchirappalli"),
        ("Shabestar Branch", "Shabestar"),
        ("Campus Benjamin Franklin", "Benjamin Franklin"),
    ]:
        assert li.readings_agree(rec(campus_or_city=a), rec(campus_or_city=b)), (a, b)
        assert li.settle_city_match(a) == li.city_match(li.strip_campus(a))
    assert not li.readings_agree(rec(campus_or_city="Saga"), rec(campus_or_city="Sagae"))
    # resolve may add variants later; the settle copy keeps every entry it had, unchanged
    assert li.SETTLE_CITY_VARIANTS.items() <= li.CITY_VARIANTS.items()


def test_the_settle_city_variants_are_a_literal_copy_not_resolves_table():
    """Final check of the resolve-side round: SETTLE_CITY_VARIANTS was built from
    RESOLVE_CITY_VARIANTS at import, and one entry added to resolve's table (in a scratch copy)
    changed the settle pin, which after settle-prepare stops every later step. The settle table
    now reads only the frozen prepare-time table and its own literal copy."""
    import ast

    tree = ast.parse(Path(li.__file__).read_text(encoding="utf-8"))
    values = {}
    for node in tree.body:
        if isinstance(node, ast.AnnAssign | ast.Assign):
            targets = [node.target] if isinstance(node, ast.AnnAssign) else node.targets
            for t in targets:
                if isinstance(t, ast.Name):
                    values[t.id] = node.value
    names = lambda node: {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}  # noqa: E731
    assert names(values["SETTLE_CITY_VARIANTS"]) == {"PREP_CITY_VARIANTS", "_SETTLE_ROUND_VARIANTS"}
    literal = values["_SETTLE_ROUND_VARIANTS"]
    assert isinstance(literal, ast.Dict) and names(literal) == set()
    assert all(isinstance(k, ast.Constant) for k in literal.keys)
    assert all(isinstance(v, ast.Constant) for v in literal.values)
    # as this round leaves them, the two tables hold the same entries
    assert li._SETTLE_ROUND_VARIANTS == li.RESOLVE_CITY_VARIANTS
    assert li.SETTLE_CITY_VARIANTS == {**li.PREP_CITY_VARIANTS, **li._SETTLE_ROUND_VARIANTS}


def test_the_report_counts_od8_and_the_cross_route_records(dump):
    """F7: limitation OD-8 said its units are counted in the report, and no code counted them.
    RB9: the first round gave 30 'University of Colorado, Aurora' units the University of
    Colorado System; the local route gives such a unit CU Anschutz (member_in_city)."""
    rows = [
        resolved_row("u1", key="a|US", name="A", cc="US"),
        resolved_row("u2", key="b|US", name="B", cc="US"),
        resolved_row("u3", key="c|US", name="C", cc="US"),
    ]
    rows[0].update(flags="family_no_link", reader_city="", cities="")
    rows[1].update(flags="family_no_link", reader_city="", cities="columbus")
    rows[2].update(
        ror_id="03wmf1y16",
        found_by="exact",
        link_via="institution_name",
        try1_field="institution_name",
        try1_family_rule="member_in_city",
        try1_matched="00jc20583",
    )
    res = pd.DataFrame(rows)
    assert li.family_no_link_without_city(res) == 1
    table = pd.DataFrame(
        {
            "unit_id": ["f1", "f2", "u3"],
            "institution_id": ["00jc20583", "00jc20583", "03wmf1y16"],
            "route": ["first_round", "first_round", "offline_ror"],
        }
    )
    x = li.cross_route_family(res, table)
    assert x.to_dict("records") == [
        {
            "record": "00jc20583",
            "members": "03wmf1y16",
            "local_units": 1,
            "first_round_units": 2,
        }
    ]


def test_a_system_record_in_the_units_city_is_kept_as_decided(terms):
    """F3, RB2: the decided family rule keeps the matched record in the unit's city, so Indiana
    University, Bloomington, stays Indiana University (not IU Bloomington, as B9's give-way made
    it; the give-way also sent Drexel University, Philadelphia, to its Elkins Park Campus).
    revised_3 changes only the campus pick of a name with no record of its own (next test); an
    exact match is unchanged."""
    idx = mini_index(
        org(
            "01kg8sb98",
            "Indiana University",
            "US",
            "Bloomington",
            rels=[("child", "02k40bc56")],
        ),
        org("02k40bc56", "Indiana University Bloomington", "US", "Bloomington"),
        org("04bdffz58", "Drexel University", "US", "Philadelphia"),
        org("00p82hn55", "Drexel University Elkins Park Campus", "US", "Philadelphia"),
    )
    r = li.lookup_name(idx, "Indiana University", "US", ["bloomington"], terms)
    assert (r.ror_id, r.family_rule, r.system_aside) == ("01kg8sb98", "city_equal", "")
    r = li.lookup_name(idx, "Drexel University", "US", ["philadelphia"], terms)
    assert (r.ror_id, r.family_rule) == ("04bdffz58", "city_equal")


def test_a_system_record_steps_aside_in_the_campus_pick(terms):
    """revised_3.system_steps_aside (Uday, 27 Nov 2026): 'University of Wisconsin', Madison,
    has no record of its own, and its campus family has two members in Madison, UW-Madison and
    the University of Wisconsin System office, so it gave no link (several_members_in_city; 6
    proxy units). The System record now steps aside for the other campus record in the city;
    the real index gives the same for UT Austin, UMass Boston, Purdue West Lafayette and UPR
    San Juan (the Medical Sciences Campus: the Rio Piedras campus is no family member, R3-Q2).
    An exact match of the System's name is unchanged; a System record alone in the city still
    links; with two other members there, no link. ROR's parent and child links are not read."""
    idx = mini_index(
        org("01y2jtd41", "University of Wisconsin–Madison", "US", "Madison"),
        org("03ydkyb10", "University of Wisconsin System", "US", "Madison"),
        org("031q21x57", "University of Wisconsin–Milwaukee", "US", "Milwaukee"),
        org("00hj54h04", "The University of Texas at Austin", "US", "Austin"),
        org("01gek1696", "The University of Texas System", "US", "Austin"),
        org("019kgqr73", "The University of Texas at Arlington", "US", "Arlington"),
        org("04ydmy275", "University of Massachusetts Boston", "US", "Boston"),
        org("0260j1g46", "University of Massachusetts System", "US", "Boston"),
        org("03hamhx47", "University of Massachusetts Lowell", "US", "Lowell"),
        org("02dqehb95", "Purdue University West Lafayette", "US", "West Lafayette"),
        org("05p8z3f47", "Purdue University System", "US", "West Lafayette"),
        org("04c4hz115", "Purdue University Fort Wayne", "US", "Fort Wayne"),
        org("00h25w961", "University of Puerto Rico, Medical Sciences Campus", "PR", "San Juan"),
        org("02yg0nm07", "University of Puerto Rico System", "PR", "San Juan"),
        org("0453v4r20", "University of Puerto Rico at Río Piedras", "PR", "San Juan"),
        org("04vs2n780", "University of Puerto Rico at Ponce", "PR", "Ponce"),
        # made up: a System alone in its city, and a System with two campuses in one city
        org("0gamsys01", "Gamma University System", "GB", "Leeds"),
        org("0gamyrk01", "Gamma University York", "GB", "York"),
        org("0deltas01", "Delta University System", "GB", "Leeds"),
        org("0deltan01", "Delta University Leeds North Campus", "GB", "Leeds"),
        org("0deltas02", "Delta University Leeds South Campus", "GB", "Leeds"),
    )
    for name, cc, city, rid, system in [
        ("University of Wisconsin", "US", "madison", "01y2jtd41", "03ydkyb10"),
        ("University of Texas", "US", "austin", "00hj54h04", "01gek1696"),
        ("University of Massachusetts", "US", "boston", "04ydmy275", "0260j1g46"),
        ("Purdue University", "US", "west lafayette", "02dqehb95", "05p8z3f47"),
        ("University of Puerto Rico", "PR", "san juan", "00h25w961", "02yg0nm07"),
    ]:
        r = li.lookup_name(idx, name, cc, [city], terms)
        assert (r.status, r.family_rule, r.found_by) == ("none", "member_in_city", "campus_in_city")
        assert (r.ror_id, r.system_aside) == (rid, system), name
    assert not idx.is_campus("0453v4r20", "university of puerto rico")  # Rio Piedras: R3-Q2
    row = resolved(idx, terms, "University of Wisconsin", "US", "Madison")
    assert row["ror_id"] == "01y2jtd41"
    assert {"link_campus_in_city", "link_system_stepped_aside"} <= set(row["flags"].split("|"))
    # a campus without a System in its city: no flag
    r = li.lookup_name(idx, "University of Wisconsin", "US", ["milwaukee"], terms)
    assert (r.ror_id, r.system_aside) == ("031q21x57", "")
    assert (
        "link_system_stepped_aside"
        not in resolved(idx, terms, "University of Wisconsin", "US", "Milwaukee")["flags"]
    )
    # an exact match is unchanged: the unit that names the System takes the System record
    r = li.lookup_name(idx, "University of Wisconsin System", "US", ["madison"], terms)
    assert (r.ror_id, r.found_by) == ("03ydkyb10", "exact")
    # the System alone in the city still links; a System and two campuses there: no link
    r = li.lookup_name(idx, "Gamma University", "GB", ["leeds"], terms)
    assert (r.ror_id, r.system_aside) == ("0gamsys01", "")
    r = li.lookup_name(idx, "Delta University", "GB", ["leeds"], terms)
    assert (r.ror_id, r.family_rule, r.system_aside) == ("", "several_members_in_city", "")
    assert idx.is_system("01gek1696") and not idx.is_system("00hj54h04")


def test_the_city_suffix_retry_comes_last_for_every_name(terms):
    """revised_3.city_suffix_retry (Uday, 27 Nov 2026): a name written with its city or campus
    word found nothing ('National Institute of Pharmaceutical Education and Research Guwahati':
    ROR names all its records without the city; 'University of Torino', Torino; 'Federal
    Medical Centre Umuahia'; 'Amity University Dubai Campus'; 'Jos University Teaching Hospital
    Jos'): 23 proxy links and the scratch-test unit u7944a9012d44, whose reader's known name is
    '"Grigore T. Popa" University of Medicine and Pharmacy Iasi'. The retry runs last, for every
    name, generic remainders too; the removed city is the rest's only city and the record must
    lie in it."""
    niper = "National Institute of Pharmaceutical Education and Research"
    idx = mini_index(
        org("04p9b6182", niper, "IN", "Guwahati"),
        org("0418yqg16", niper, "IN", "Mohali"),
        org("04t67vr60", niper, "IN", "Kolkata"),
        org("01dphnv87", f"{niper} - Ahmedabad", "IN", "Ahmedabad"),
        org("048tbm396", "University of Turin", "IT", "Turin"),
        org("00wjc7c48", "University of Milan", "IT", "Milan"),
        org("0107c5v14", "University of Genoa", "IT", "Genoa"),
        org("03e4nh963", "Federal Medical Centre", "NG", "Abeokuta", types=["healthcare"]),
        org("026dr4n55", "Federal Medical Centre", "NG", "Umuahia", types=["healthcare"]),
        org("042vvex07", "Jos University Teaching Hospital", "NG", "Jos", types=["healthcare"]),
        org("02exxtn84", "Amity University", "AE", "Dubai"),
        org("00yncr324", "Monash University Malaysia", "MY", "Subang Jaya"),
        org(
            "03hd30t45",
            "Grigore T. Popa University of Medicine and Pharmacy",
            "RO",
            "Iasi",
            aliases=['Universitatea de Medicină și Farmacie "Grigore T. Popa"'],
        ),
        # made up: a record of the rest in another city, an alias written as an acronym, and a
        # folded link that the retry must not overtake
        org("0kanohs01", "Kano Gamma Hospital", "NG", "Kano", types=["healthcare"]),
        org("0nipera01", "Omega Pharma Institute", "IN", "Guwahati", aliases=["OPI"]),
        org("0deltai01", "Delta Institute of Leeds", "GB", "Leeds"),
        org("0deltai02", "Delta Institute", "GB", "Leeds"),
    )

    def link(name, cc, city, **known):
        return li.lookup_answer(idx, {"institution_name": name, **known}, cc, [], terms, [city])

    for name, cc, city, rid, rule in [
        (f"{niper} Guwahati", "IN", "Guwahati", "04p9b6182", "city_equal"),
        ("University of Torino", "IT", "Torino", "048tbm396", "member_in_city"),
        ("University of Genova", "IT", "Genova", "0107c5v14", "member_in_city"),
        ("Federal Medical Centre Umuahia", "NG", "Umuahia", "026dr4n55", ""),
        ("Jos University Teaching Hospital Jos", "NG", "Jos", "042vvex07", ""),
        ("Amity University Dubai Campus", "AE", "Dubai", "02exxtn84", ""),
        ("Monash University Malaysia Campus", "MY", "", "00yncr324", ""),
    ]:
        assert li.lookup_name(idx, name, cc, [], terms, [city] if city else []).ror_id == ""
        found, tries = link(name, cc, city)
        assert (found.ror_id, found.found_by) == (rid, "city_suffix"), name
        assert found.family_rule == rule and found.tried == li.normalize(name), name
        assert tries[-1][1] is found
    # generic remainders too: "university" in Torino, "federal medical centre" in Umuahia
    assert li.is_generic("university", terms) and li.is_generic("federal medical centre", terms)
    row = resolved(idx, terms, "Federal Medical Centre Umuahia", "NG", "Umuahia")
    assert row["ror_id"] == "026dr4n55" and "link_city_suffix" in row["flags"]
    assert row["found_by"] == "city_suffix" and row["link_via"] == "institution_name"
    # the removed word must be one of the unit's cities, and the record must lie in it
    assert link("University of Torino", "IT", "Milano")[0] is None
    # the removed city is the rest's only city: a reader's Milano does not take Milan's record
    ans = {"institution_name": "University of Torino"}
    found, _ = li.lookup_answer(idx, ans, "IT", ["Torino"], terms, ["Milano"])
    assert (found.ror_id, found.found_by) == ("048tbm396", "city_suffix")
    assert link("Kano Gamma Hospital Jos", "NG", "Jos")[0] is None
    # a one-word rest written as an acronym is not looked up (acronyms never link)
    assert link("OPI Guwahati", "IN", "Guwahati")[0] is None
    assert link("Opi Guwahati", "IN", "Guwahati")[0].ror_id == "0nipera01"
    # last: the folded retry of the name as written comes first ("delta institute leeds")
    found, _ = link("Delta Institute Leeds", "GB", "Leeds")
    assert (found.ror_id, found.found_by) == ("0deltai01", "folded")
    # and a known name's folded link before institution_name's city-suffix link
    known = {"known_official_name": "Omega Pharma Institute Ltd"}
    found, _ = link(f"{niper} Guwahati", "IN", "Guwahati", **known)
    assert (found.ror_id, found.found_by) == ("0nipera01", "folded")
    # the known names have the retry too (u7944a9012d44, scratch-test reviewer B)
    ans = {
        **generic_answer(country_code="RO", campus_or_city="Iasi"),
        "institution_name": 'University of Medicine and Pharmacy "Grigore T. Popa"',
        "known_official_name": '"Grigore T. Popa" University of Medicine and Pharmacy Iasi',
    }
    row = li.resolve_unit(ans, {"site_country": "RO"}, idx, terms)
    assert (row["ror_id"], row["found_by"], row["link_via"]) == (
        "03hd30t45",
        "city_suffix",
        "known_official_name",
    )
    assert {"link_city_suffix", "link_via_known_name"} <= set(row["flags"].split("|"))


def test_the_folded_retry_reads_umlaut_transliterations(terms):
    """revised_3.umlaut_fold (Uday, 27 Nov 2026): 'University of Tuebingen' found no record,
    since ROR writes 'University of Tübingen' (03a1kwz48) and the folded retry did not read ue
    as u; nor did 'Max-Delbrueck-Center for Molecular Medicine in the Helmholtz Association'
    (04p5ggc03), 'Heinrich-Heine University Duesseldorf' (024z2rq82) or 'University of
    Wuerzburg' (00fbnyb24): 8 proxy units, all 8 now linked by the folded retry. The fold is the
    city comparison's (inside a word, after a letter, before a consonant), on both sides. Of the
    59 same-country ROR name pairs it makes one in the v2.16 dump, 3 are two records (Roehm and
    Rohm, Germany): the one-record rule refuses the folded name, and the exact names still
    link (R3-Q4)."""
    idx = mini_index(
        org(
            "03a1kwz48",
            "University of Tübingen",
            "DE",
            "Tübingen",
            labels=["Eberhard Karls Universität Tübingen"],
        ),
        org(
            "04p5ggc03",
            "Max Delbrück Center",
            "DE",
            "Berlin",
            types=["facility"],
            aliases=["Max Delbrück Center for Molecular Medicine in the Helmholtz Association"],
        ),
        org("024z2rq82", "Heinrich Heine University Düsseldorf", "DE", "Düsseldorf"),
        org("00fbnyb24", "University of Würzburg", "DE", "Würzburg"),
        org("01tshah34", "Roehm (Germany)", "DE", "Sontheim an der Brenz", types=["company"]),
        org("03fd82c91", "Rohm (Germany)", "DE", "Willich", types=["company"]),
        org("0queenm01", "Queen Mary Hospital", "HK", "Hong Kong", types=["healthcare"]),
    )
    for name, city, rid in [
        ("University of Tuebingen", "tuebingen", "03a1kwz48"),
        ("Eberhard-Karls-Universitaet Tuebingen", "tuebingen", "03a1kwz48"),
        (
            "Max-Delbrueck-Center for Molecular Medicine in the Helmholtz Association",
            "berlin",
            "04p5ggc03",
        ),
        ("Heinrich-Heine University Duesseldorf", "duesseldorf", "024z2rq82"),
        ("University of Wuerzburg", "wuerzburg", "00fbnyb24"),
    ]:
        r = li.lookup_name(idx, name, "DE", [city], terms)
        assert (r.status, r.ror_id, r.found_by) == ("none", rid, "folded"), name
    assert li.fold_name("university of tuebingen") == "university tubingen"
    assert li.fold_name(li.normalize("University of Tübingen")) == "university tubingen"
    assert li.fold_name("queen mary hospital sagae") == "queen mary hospital sagae"
    assert li.lookup_name(idx, "Queen Mary Hospital Ltd", "HK", [], terms).ror_id == "0queenm01"
    # the one-record rule: Roehm and Rohm fold to one name; the exact names still link
    assert li.lookup_name(idx, "Roehm GmbH", "DE", [], terms).ror_id == ""
    assert li.lookup_name(idx, "Rohm GmbH", "DE", [], terms).ror_id == ""
    assert li.lookup_name(idx, "Roehm", "DE", [], terms).ror_id == "01tshah34"
    assert li.lookup_name(idx, "Rohm", "DE", [], terms).ror_id == "03fd82c91"
    row = resolved(idx, terms, "University of Tuebingen", "DE", "Tuebingen")
    assert row["ror_id"] == "03a1kwz48" and "link_folded" in row["flags"]


def test_a_successor_walk_is_no_cross_route_family_record():
    """F2 (mutant N11 of the final check, 27 Nov 2026: cross_route_family without its
    member_in_city filter passed every test): RB9's list holds only records the family rule
    passed over for a campus. An exact link that differs from its matched record by r4's
    successor walk ('National Yang Ming University', inactive 009h5ks85, to National Yang Ming
    Chiao Tung University, 00se2k293) is no such record, even when first-round units hold the
    old ID."""
    rows = [
        resolved_row("u1", key="a|TW", name="A", cc="TW"),
        resolved_row("u2", key="b|US", name="B", cc="US"),
    ]
    rows[0].update(
        ror_id="00se2k293",
        found_by="exact",
        link_via="institution_name",
        try1_field="institution_name",
        try1_status="inactive",
        try1_family_rule="",
        try1_successor_rule="followed",
        try1_matched="009h5ks85",
    )
    rows[1].update(
        ror_id="03wmf1y16",
        found_by="exact",
        link_via="institution_name",
        try1_field="institution_name",
        try1_family_rule="member_in_city",
        try1_matched="00jc20583",
    )
    table = pd.DataFrame(
        {
            "unit_id": ["f1", "f2", "u1", "u2"],
            "institution_id": ["009h5ks85", "00jc20583", "00se2k293", "03wmf1y16"],
            "route": ["direct_id", "first_round", "offline_ror", "offline_ror"],
        }
    )
    x = li.cross_route_family(pd.DataFrame(rows), table)
    assert x["record"].tolist() == ["00jc20583"]


# --- revised_3 review (27 Nov 2026, night, before resolve): R3A-1 to R3A-4, RD1 to RD3 ----------
# Each test is built from the real unit or ROR record the review named (its mutants T1 to T15,
# S1 to S6, O1 to O6, F2, G2, G3 and K1 passed every test); the ROR records are shortened copies
# of the v2.16 ones, the made-up ones marked so.


def test_the_city_suffix_retry_drops_connectors_and_reads_cities_of_several_words(terms):
    """R3A-1 (mutants T1 to T4): three proxy links rest on parts of the retry no test held.
    'Pan-European University in Bratislava' (u3cca65ea395e) and '"Magna Graecia" University
    of Catanzaro' (u0dc05b6ea7bd) link only once the connector before the city goes ('in',
    'of'); 'Aga-Khan University Dar es Salaam' (u32c6d66e1444) only when the three-word city is
    read in its city_match form, 'daressalaam'. The longest city is tried first."""
    idx = mini_index(
        org("016zyd315", "Pan-European University", "SK", "Bratislava", acronyms=["PEU"]),
        org(
            "0530bdk91",
            "Magna Graecia University",
            "IT",
            "Catanzaro",
            labels=["Università degli studi Magna Græcia di Catanzaro"],
        ),
        org("02wwrqj12", "Aga Khan University", "TZ", "Dar es Salaam", acronyms=["AKU"]),
        # made up: a city whose last word is a city of the unit too
        org("0gamnyk01", "Gamma Institute", "US", "New York"),
    )
    for unit, name, cc, city, rid in [
        ("u3cca65ea395e", "Pan-European University in Bratislava", "SK", "Bratislava", "016zyd315"),
        (
            "u0dc05b6ea7bd",
            '"Magna Graecia" University of Catanzaro',
            "IT",
            "Catanzaro",
            "0530bdk91",
        ),
        ("u32c6d66e1444", "Aga-Khan University Dar es Salaam", "TZ", "Dar es Salaam", "02wwrqj12"),
    ]:
        assert li.lookup_name(idx, name, cc, [city], terms).ror_id == "", unit
        link, _ = li.lookup_answer(idx, {"institution_name": name}, cc, [city], terms)
        assert (link.ror_id, link.found_by, link.rest_found_by) == (rid, "city_suffix", "exact")
    assert li.city_match("Dar es Salaam") == "daressalaam" != li.city_norm("dar es salaam")
    # the longest trailing city first: 'new york', not 'york' (whose rest would be 'gamma
    # institute new')
    ans = {"institution_name": "Gamma Institute New York"}
    link, _ = li.lookup_answer(idx, ans, "US", ["York"], terms, ["New York"])
    assert (link.ror_id, link.found_by) == ("0gamnyk01", "city_suffix")


def test_the_city_suffix_city_check_reads_the_record_before_the_successor_walk(terms):
    """R3A-1 (mutant T6): 'National Yang-Ming University Taipei' (u75fb18af9998) rests on the
    inactive National Yang Ming University (009h5ks85), in Taipei, whose one successor is
    National Yang Ming Chiao Tung University (00se2k293), in Hsinchu. The record must lie in the
    removed city before r4's walk, so the unit takes the successor (as ror_lookup.retries
    says)."""
    idx = mini_index(
        org(
            "009h5ks85",
            "National Yang Ming University",
            "TW",
            "Taipei",
            status="inactive",
            rels=[("successor", "00se2k293")],
            acronyms=["NYMU"],
        ),
        org("00se2k293", "National Yang Ming Chiao Tung University", "TW", "Hsinchu"),
    )
    name = "National Yang-Ming University Taipei"
    link, _ = li.lookup_answer(idx, {"institution_name": name}, "TW", ["Taipei"], terms)
    assert (link.ror_id, link.record, link.successor_rule, link.found_by) == (
        "00se2k293",
        "009h5ks85",
        "followed",
        "city_suffix",
    )
    row = resolved(idx, terms, name, "TW", "Taipei")
    assert {"link_city_suffix", "successor_followed"} <= set(row["flags"].split("|"))


def test_the_campus_pick_tries_the_readers_city_first(terms):
    """R3A-1 (mutant S4): _campus_pick copied _one_in_city's tier loop, and no test held its
    order. 'Kasturba Medical College' (ud63f824f12e0: '... Kasturba Medical College, Manipal
    University, Mangalore-575001') has a campus in Manipal and one in Mangaluru, and the text
    names both: the reader's city decides first; with no reader's city, no link."""
    idx = mini_index(
        org(
            "05hg48t65",
            "Kasturba Medical College, Manipal",
            "IN",
            "Manipal",
            aliases=["KMC Manipal"],
            subdivision="Karnataka",
        ),
        org(
            "048vk1h54",
            "Kasturba Medical College, Mangalore",
            "IN",
            "Mangaluru",
            aliases=["KMC Mangalore"],
            subdivision="Karnataka",
        ),
    )
    text = ["Manipal", "Mangalore"]
    for reader, rid in (("Mangalore", "048vk1h54"), ("Manipal", "05hg48t65")):
        r = li.lookup_name(idx, "Kasturba Medical College", "IN", text, terms, [reader])
        assert (r.ror_id, r.found_by, r.family_rule) == (rid, "campus_in_city", "member_in_city")
    r = li.lookup_name(idx, "Kasturba Medical College", "IN", text, terms)
    assert (r.ror_id, r.family_rule) == ("", "several_members_in_city")


def test_only_a_ror_name_ending_in_system_is_a_system_record(terms):
    """R3A-1 (mutants S1, S2): 'ends in System' had no negative case. The University System of
    Maryland (01r0c1p88) has 'System' inside its name, and Lone Star College (059j9s184) only
    in an alias ('Lone Star College System'): neither is a System record. So in Adelphi the
    University System of Maryland does not step aside for the University of Maryland Global
    Campus (01w1pbe36) when a one-word name such as 'University' has both as campuses there."""
    idx = mini_index(
        org("01r0c1p88", "University System of Maryland", "US", "Adelphi", subdivision="Maryland"),
        org(
            "01w1pbe36",
            "University of Maryland Global Campus",
            "US",
            "Adelphi",
            subdivision="Maryland",
        ),
        org("047s2c258", "University of Maryland, College Park", "US", "College Park"),
        org(
            "059j9s184", "Lone Star College", "US", "Houston", aliases=["Lone Star College System"]
        ),
        org("03ydkyb10", "University of Wisconsin System", "US", "Madison"),
        # made up (mutant S5): two System records and no other campus in one city
        org("0epssys01", "Epsilon University System", "GB", "Leeds"),
        org("0epssys02", "Epsilon University of Leeds System", "GB", "Leeds"),
    )
    assert not idx.is_system("01r0c1p88") and not idx.is_system("059j9s184")
    assert idx.is_system("03ydkyb10")
    r = li.lookup_name(idx, "University", "US", ["adelphi"], terms)
    assert (r.ror_id, r.family_rule, r.system_aside) == ("", "several_members_in_city", "")
    r = li.lookup_name(idx, "University of Maryland", "US", ["adelphi"], terms)
    assert (r.ror_id, r.found_by) == ("01w1pbe36", "campus_in_city")
    # two Systems alone in the city: neither steps aside for the other, so no link
    r = li.lookup_name(idx, "Epsilon University", "GB", ["leeds"], terms)
    assert (r.ror_id, r.family_rule, r.system_aside) == ("", "several_members_in_city", "")


def test_a_city_suffix_link_carries_the_rests_own_flags(terms):
    """R3A-4 (2), R3A-1 (mutant S6), RD3: a city pick or campus pick made inside the city-suffix
    retry carried only link_city_suffix, though revised_3.city_pick_generic_names says
    city-pick links carry link_by_city (a probe: 'Clinical and Translational Science Institute
    Boston' took 04hs54263 with no link_by_city). 'University of Puerto Rico San Juan' rests on
    the campus pick in San Juan, where the University of Puerto Rico System steps aside for the
    Medical Sciences Campus (00h25w961): all three flags. The same pick when the reader names
    Rio Piedras and the text names San Juan (R3-Q2: the Rio Piedras campus, 0453v4r20, lies in
    San Juan in ROR and is no family member, so no member lies in Rio Piedras)."""
    ctsi = "Clinical and Translational Science Institute"
    idx = mini_index(
        org("04hs54263", ctsi, "US", "Boston", aliases=["BU Clinical and Translational Science"]),
        org("05tzwje72", ctsi, "US", "New York"),
        org("00h25w961", "University of Puerto Rico, Medical Sciences Campus", "PR", "San Juan"),
        org("02yg0nm07", "University of Puerto Rico System", "PR", "San Juan"),
        org("0453v4r20", "University of Puerto Rico at Río Piedras", "PR", "San Juan"),
        org("04vs2n780", "University of Puerto Rico at Ponce", "PR", "Ponce"),
    )
    row = resolved(idx, terms, f"{ctsi} Boston", "US", "Boston")
    assert (row["ror_id"], row["found_by"]) == ("04hs54263", "city_suffix")
    assert {"link_city_suffix", "link_by_city"} <= set(row["flags"].split("|"))
    row = resolved(idx, terms, "University of Puerto Rico San Juan", "PR", "San Juan")
    assert (row["ror_id"], row["found_by"]) == ("00h25w961", "city_suffix")
    assert {"link_city_suffix", "link_campus_in_city", "link_system_stepped_aside"} <= set(
        row["flags"].split("|")
    )
    # R3-Q2, the reader's Rio Piedras: the text's San Juan decides (a documented pick)
    places = {"cities": ["San Juan"], "named": [], "location": "", "other": ""}
    unit = {"site_country": "PR", "places": json.dumps(places)}
    row = resolved(idx, terms, "University of Puerto Rico", "PR", "Rio Piedras", unit=unit)
    assert (row["ror_id"], row["found_by"]) == ("00h25w961", "campus_in_city")
    assert "link_system_stepped_aside" in row["flags"].split("|")
    # an exact link of the rest carries no second flag
    link, _ = li.lookup_answer(
        idx,
        {"institution_name": "University of Puerto Rico at Ponce Ponce"},
        "PR",
        ["Ponce"],
        terms,
    )
    assert (link.ror_id, link.rest_found_by) == ("04vs2n780", "exact")


def test_the_city_suffix_retry_tries_only_names_that_found_no_record(terms):
    """R3A-1 (mutants O3 to O6), R3A-3: which names the retry tries had no test. A name whose
    exact lookup found no record is retried, a campus family with no one campus in the city
    included: 'Institute of Engineering Pulchowk' has the Pulchowk Campus (034bmrt60, in Patan)
    as its family's only member, none in Pulchowk, and rests on the Institute of Engineering
    (03ny67e60), in Pulchowk (specified 27 Nov 2026, night, before resolve; put to the first
    author). A name that found several records or an inactive one is not retried; an
    acronym-only name (its normalized name a record's acronym) is."""
    idx = mini_index(
        org("03ny67e60", "Institute of Engineering", "NP", "Pulchowk", acronyms=["IOE"]),
        org(
            "034bmrt60",
            "Pulchowk Campus",
            "NP",
            "Patan",
            aliases=["Institute of Engineering Pulchowk Campus"],
        ),
        # made up: a name shared by two records, none in Leeds; an inactive record with no
        # successor; an acronym written with the city
        org("0gamcla01", "Gamma Clinic Leeds", "GB", "York", types=["healthcare"]),
        org("0gamcla02", "Gamma Clinic Leeds", "GB", "Hull", types=["healthcare"]),
        org("0gamclb01", "Gamma Clinic", "GB", "Leeds", types=["healthcare"]),
        org("0gamlab01", "Gamma Lab Leeds", "GB", "Leeds", status="inactive"),
        org("0gamlab02", "Gamma Lab", "GB", "Leeds"),
        org("0omegan01", "Omega Network", "GB", "York", acronyms=["Omega Leeds"]),
        org("0omegaa01", "Omega", "GB", "Leeds"),
    )
    name = "Institute of Engineering Pulchowk"
    link, tries = li.lookup_answer(idx, {"institution_name": name}, "NP", [], terms, ["Pulchowk"])
    assert (link.ror_id, link.found_by) == ("03ny67e60", "city_suffix")
    assert (tries[0][1].status, tries[0][1].family_rule) == ("none", "no_member_in_city")
    assert not li.finds_nothing(tries[0][1])  # the known-names term would not retry it
    for name, status in (("Gamma Clinic Leeds", "ambiguous"), ("Gamma Lab Leeds", "inactive")):
        link, tries = li.lookup_answer(idx, {"institution_name": name}, "GB", ["Leeds"], terms)
        assert link is None and [r.status for _, r in tries] == [status], name
    link, tries = li.lookup_answer(idx, {"institution_name": "Omega Leeds"}, "GB", ["Leeds"], terms)
    assert tries[0][1].status == "acronym_only"
    assert (link.ror_id, link.found_by) == ("0omegaa01", "city_suffix")


def test_the_city_suffix_retry_keeps_the_acronym_rule_and_the_order_of_the_names(terms):
    """R3A-1 (mutants T7, T8, T13, T15, O1), R3A-4 (1): a one-word rest written as an acronym is
    not looked up unless it is a record's own name in the country, as for any tried name
    ('SINTEF Trondheim' takes SINTEF, 01f677e56); a city written in capitals does not make the
    rest an acronym; the rest is not folded ('Bayer AG Leverkusen' would take Bayer, 04hmn8g73,
    only by the folded retry; specified, put to the first author); the link keeps the tried
    name's status;
    institution_name's retry comes before the known names'."""
    niper = "National Institute of Pharmaceutical Education and Research"
    idx = mini_index(
        org("01f677e56", "SINTEF", "NO", "Trondheim", types=["facility"]),
        org("04hmn8g73", "Bayer (Germany)", "DE", "Leverkusen", types=["company"]),
        org("04p9b6182", niper, "IN", "Guwahati"),
        org("0418yqg16", niper, "IN", "Mohali"),
        org("048tbm396", "University of Turin", "IT", "Turin"),
        # made up: a one-word record, and a record the known name's retry would reach
        org("0nipera01", "Omega Pharma Institute", "IN", "Guwahati", aliases=["OPI"]),
        org("0deltat01", "Delta Institute", "IT", "Turin"),
    )

    def link(name, cc, city, **known):
        return li.lookup_answer(idx, {"institution_name": name, **known}, cc, [], terms, [city])[0]

    found = link("SINTEF Trondheim", "NO", "Trondheim")
    assert (found.ror_id, found.found_by) == ("01f677e56", "city_suffix")
    assert link("OPI Guwahati", "IN", "Guwahati") is None
    assert link("Opi GUWAHATI", "IN", "Guwahati").ror_id == "0nipera01"
    assert link("Bayer AG Leverkusen", "DE", "Leverkusen") is None
    rest = li._folded(idx, "bayer ag", "DE", [frozenset({"leverkusen"})], terms, "none")
    assert rest.ror_id == "04hmn8g73"  # the folded rest would link
    found = link(f"{niper} Guwahati", "IN", "Guwahati")
    assert (found.status, found.rest_found_by, found.ror_id) == ("none", "by_city", "04p9b6182")
    found = link(
        "University of Torino", "IT", "Torino", known_official_name="Delta Institute Torino"
    )
    assert (found.ror_id, found.tried) == ("048tbm396", "university of torino")


def test_every_try_and_the_one_that_linked_are_recorded(terms, monkeypatch):
    """R3A-4 (3): resolve_unit recorded only the first three tries, so with institution_name and
    two known names (finalize kept 298 units with two different known names) the city-suffix
    try that linked, the fourth, was missing. Every try is recorded now (try1 to try5), and
    link_try names the one that linked."""
    idx = mini_index(
        org("03hd30t45", "Grigore T. Popa University of Medicine and Pharmacy", "RO", "Iasi"),
    )
    ans = {
        **generic_answer(country_code="RO", campus_or_city="Iasi"),
        "institution_name": 'University of Medicine and Pharmacy "Grigore T. Popa"',
        "known_official_name": '"Grigore T. Popa" University of Medicine and Pharmacy Iasi',
        "known_official_name_r2": "Grigore T. Popa University Iasi",
    }
    row = li.resolve_unit(ans, {"site_country": "RO"}, idx, terms)
    assert (row["ror_id"], row["found_by"], row["link_via"], row["link_try"]) == (
        "03hd30t45",
        "city_suffix",
        "known_official_name",
        4,
    )
    assert [row[f"try{i}_field"] for i in range(1, 6)] == [
        "institution_name",
        "known_official_name",
        "known_official_name_r2",
        "known_official_name",
        "",
    ]
    assert row["try4_matched"] == "03hd30t45" and row["try4_status"] == "none"
    assert li.resolve_unit({**ans, "identifiable": False}, {}, idx, terms)["link_try"] == 0
    out = li.resolve(pd.DataFrame([ans]), pd.DataFrame([{"unit_id": ans["unit_id"]}]), idx, terms)
    assert out["link_try"].tolist() == [4] and out["link_try"].dtype.kind == "i"
    # more tries than the columns hold stop resolve rather than drop one (mutant R6)
    six = [("institution_name", li._lookup("x", "none"))] * (li.TRY_SLOTS + 1)
    monkeypatch.setattr(li, "lookup_answer", lambda *a, **k: (None, six))
    with pytest.raises(li.GuardError, match="tries for unit"):
        li.resolve_unit(ans, {"site_country": "RO"}, idx, terms)


def test_the_link_flags_are_counted(terms, script):
    """R3A-1 (mutants G2, G3): the resolve counts and the report listed the link flags' names,
    and a counter that split at the wrong character or gave zeros passed every test. Built from
    three proxy links: Federal Medical Centre Umuahia (the city pick inside the city-suffix
    retry), University of Torino (the campus pick inside it) and UW-Madison (the System record
    stepping aside)."""
    idx = mini_index(
        org("03e4nh963", "Federal Medical Centre", "NG", "Abeokuta", types=["healthcare"]),
        org("026dr4n55", "Federal Medical Centre", "NG", "Umuahia", types=["healthcare"]),
        org("048tbm396", "University of Turin", "IT", "Turin"),
        org("01y2jtd41", "University of Wisconsin–Madison", "US", "Madison"),
        org("03ydkyb10", "University of Wisconsin System", "US", "Madison"),
    )
    answers = [
        ("u1", "Federal Medical Centre Umuahia", "NG", "Umuahia"),
        ("u2", "University of Torino", "IT", "Torino"),
        ("u3", "University of Wisconsin", "US", "Madison"),
        ("u4", "Riverside Clinic", "GB", "Leeds"),
    ]
    rows = []
    for uid, name, cc, city in answers:
        ans = generic_answer(institution_name=name, country_code=cc, campus_or_city=city)
        rows.append(li.resolve_unit({**ans, "unit_id": uid}, {"site_country": cc}, idx, terms))
    res = pd.DataFrame(rows, columns=li.RESOLVED_COLUMNS)
    want = {
        "link_by_city": 1,
        "link_campus_in_city": 2,
        "link_system_stepped_aside": 1,
        "link_folded": 0,
        "link_city_suffix": 2,
        "link_via_known_name": 0,
    }
    assert li.link_flag_counts(res["flags"]) == want
    assert script.resolve_counts(res)["link_flags"] == want
    assert 'li.link_flag_counts(ident["flags"])' in inspect.getsource(script.cmd_report)


def test_the_umlaut_fold_keeps_a_word_initial_digraph():
    """R3A-1 (mutant F2): the fold's 'after a letter' had no word-initial case. ROR's 'Ueda
    Women's Junior College' and 'Oerlikon Balzers' keep their first letters, as city_match keeps
    them ('Ueda' is no 'Uda')."""
    assert li.fold_name("ueda womens junior college") == "ueda womens junior college"
    assert li.fold_name("oerlikon balzers") == "oerlikon balzers"
    assert li.fold_name("university wuerzburg") == "university wurzburg"


def test_a_generic_campus_word_rest_needs_its_record_in_the_units_city(terms):
    """RD1, then revised_4.campus_word_rest_city (Uday, 28 Nov 2026): a rest left by removing only
    a closing 'campus' or 'branch' word has no removed city to lie in, and a generic rest with
    one record in the country linked to it wherever it was: 'Medical Branch', Galveston
    (u1b75788a4a81, '... Medical Branch, University of Texas, Galveston'), took College Station
    Medical Center (04663jx74), one of whose names is 'Medical'. Such a rest now links only when
    its record lies in one of the unit's cities. The reader's likely name takes UTMB, and a
    non-generic rest such as 'Monash University - Malaysia Campus' (ub48bc85a2124) keeps its
    link."""
    idx = mini_index(
        org(
            "04663jx74",
            "College Station Medical Center",
            "US",
            "College Station",
            types=["healthcare"],
            aliases=["Medical"],
        ),
        org("016tfm930", "The University of Texas Medical Branch at Galveston", "US", "Galveston"),
        org("00yncr324", "Monash University Malaysia", "MY", "Subang Jaya"),
    )
    assert li.is_generic("medical", terms)
    for city in ("Galveston", ""):
        row = resolved(idx, terms, "Medical Branch", "US", city)
        assert row["ror_id"] == "", city  # the wrong pick of RD1 is gone
    assert resolved(idx, terms, "University of Texas Medical Branch", "US", "Galveston")[
        "ror_id"
    ] == ("016tfm930")
    row = resolved(idx, terms, "Monash University - Malaysia Campus", "MY")
    assert (row["ror_id"], row["found_by"]) == ("00yncr324", "city_suffix")
    # the same generic rest whose one record lies in the unit's city still links
    here = mini_index(
        org("0galmed01", "Galveston Medical Center", "US", "Galveston", aliases=["Medical"])
    )
    row = resolved(here, terms, "Medical Branch", "US", "Galveston")
    assert (row["ror_id"], row["found_by"]) == ("0galmed01", "city_suffix")
    assert "link_city_suffix" in row["flags"]
    assert resolved(here, terms, "Medical Branch", "US", "Houston")["ror_id"] == ""


def test_a_one_word_generic_rest_takes_the_one_campus_record_in_the_city(terms):
    """RD2 (R3-Q3b, a known limit put to the first author): 'university', the rest of
    'University of <city>',
    goes through the campus pick of its family, which holds every 'University of <place> ...'
    record: 'University of Torino' takes the University of Turin (7 proxy units, right), but
    'University of Prague' would take the University of New York in Prague (042hb4t21). No unit
    text writes that form."""
    idx = mini_index(
        org("048tbm396", "University of Turin", "IT", "Turin"),
        org("042hb4t21", "University of New York in Prague", "CZ", "Prague", acronyms=["UNYP"]),
    )
    for name, cc, city, rid in [
        ("University of Torino", "IT", "Torino", "048tbm396"),
        ("University of Prague", "CZ", "Prague", "042hb4t21"),
    ]:
        row = resolved(idx, terms, name, cc, city)
        assert (row["ror_id"], row["found_by"]) == (rid, "city_suffix"), name
        assert "link_campus_in_city" in row["flags"].split("|")


def test_nfkc_comes_before_brackets_and_postal_codes():
    """B12 (F14): full-width brackets survived the cleaning ('Ｔｏｋｙｏ Univ （ＪＰ）' gave
    'tokyo university jp')."""
    assert li.normalize("Ｔｏｋｙｏ Univ （ＪＰ）") == "tokyo university"
    assert li.normalize("Peking Union Medical College Hospital, Beijing １００７３０") == (
        "peking union medical college hospital beijing"
    )


def test_the_fallback_city_follows_the_final_names_genericness(terms):
    """B13 (F15): prepare chose the fallback by the rule candidate's genericness; a generic final
    name over a non-generic candidate got no city."""
    places = {"cities": [], "named": [], "location": "", "other": "Vaasa"}
    unit = {"site_country": "FI", "text_city": "", "places": json.dumps(places)}
    idx = li.build_index({})
    assert (
        resolved(idx, terms, "Central Hospital", "FI", unit=unit)["key"]
        == "central hospital|FI|vaasa"
    )
    row = resolved(idx, terms, "Vaasa Diabetes Clinic Oy", "FI", unit=unit)
    assert row["key"] == "vaasa diabetes clinic oy|FI" and row["city"] == ""


def test_validation_strata_names_and_the_human_split_are_checked(lr):
    """B15 (F11): a renamed stratum that still summed to 300 gave a 200-item draw; the 17/17/16
    split lived in a YAML comment."""
    li.check_stage_settings(lr, "validate")
    assert lr["validation"]["human_split"] == {"first_round": 17, "offline_ror": 17, "local": 16}
    bad = copy.deepcopy(dict(lr))
    bad["validation"]["strata"] = {"direct": 100, "offline_ror": 100, "local": 100}
    with pytest.raises(li.GuardError, match="validation strata"):
        li.check_stage_settings(bad, "validate")
    bad = copy.deepcopy(dict(lr))
    bad["validation"]["human_split"] = {"first_round": 25, "offline_ror": 25, "local": 25}
    with pytest.raises(li.GuardError, match="human_split"):
        li.check_stage_settings(bad, "validate")
    bad = copy.deepcopy(dict(lr))
    del bad["validation"]["human_split"]
    with pytest.raises(li.GuardError, match="human_split is missing"):
        li.check_stage_settings(bad, "validate")
    table = draw_table()
    split = {"first_round": 20, "offline_ror": 20, "local": 10}
    _, human = li.validation_draw(table, TEST_IDS, STRATA, 20261227, 50, 20261228, split)
    assert human["route"].value_counts().to_dict() == split
    with pytest.raises(li.GuardError, match="validation strata"):
        li.validation_draw(table, TEST_IDS, {"direct_id": 100, "offline_ror": 100}, 1, 50, 2)


def test_a_local_institutions_city_is_written_in_one_form(dump):
    """B16 (F13): ROR rows carried the city as ROR writes it ('Taipei') and local rows the
    normalized city ('nanjing')."""
    assert li.city_mode(["Düsseldorf", "Duesseldorf", "Düsseldorf", "Bonn"]) == "Düsseldorf"
    first = pd.DataFrame([first_row("u1"), first_row("u2"), first_row("u3")])
    rows = []
    for uid, city in (("u1", "Nanjing"), ("u2", "Nanjing"), ("u3", "nanjing")):
        r = resolved_row(
            uid, key="riverside clinic|CN", name="Riverside Clinic", cc="CN", city="nanjing"
        )
        r["city"] = city
        rows.append(r)
    gid = li.local_id("riverside clinic|CN")
    table, registry = li.assemble(
        first, pd.DataFrame(rows), {"riverside clinic|CN": gid}, {}, dump, len
    )
    assert registry.loc[0, "city"] == "Nanjing" and set(table["city"]) == {"Nanjing"}


def test_a_generic_key_pairs_only_with_keys_of_its_city():
    """B17 (RM12): 'medical center|US|birmingham' was in 98 candidate pairs and 'school of
    medicine|US|washington' in 69; 2,137 of 3,232 pairs had a generic side."""
    e = entries(
        [
            ("medical center|US|birmingham", "x", "medical center", "US", "birmingham", 1, 3),
            (
                "birmingham va medical center|US",
                "x",
                "birmingham va medical center",
                "US",
                "Birmingham",
                0,
                2,
            ),
            (
                "baptist medical center|US",
                "x",
                "baptist medical center",
                "US",
                "Jacksonville",
                0,
                2,
            ),
            ("medical center|US|", "x", "medical center", "US", "", 1, 2),
            (
                "veterans affairs medical center|US|birmingham",
                "x",
                "veterans affairs medical center",
                "US",
                "birmingham",
                1,
                1,
            ),
        ]
    )
    got = {(p["key_a"], p["key_b"]) for p in li.merge_candidates(e) if p["tests"] != "component"}
    assert ("birmingham va medical center|US", "medical center|US|birmingham") in got
    assert ("medical center|US|birmingham", "veterans affairs medical center|US|birmingham") in got
    assert not any(
        "baptist medical center|US" in k and "medical center|US|birmingham" in k for k in got
    )
    assert not any("medical center|US|" in k for k in got)


EXPECTED_STAGE_PHRASES = {
    "settle": {
        "reading.agreement": (
            "do not give two different cities",
            "compared as the family rule compares cities",
            "changes no settle batch",
            "a city given by one reading only is no difference",
            "known_official_name_r2",
        ),
    },
    "resolve": {
        "normalization": ("unicode nfkc", "digit runs of four or more removed"),
        "key": (
            "ror shows the name is shared",
            "two or more active records with that exact name in the country",
            "the leading part of two or more campus records",
            "city_match form",
            "never a state, a province or a country",
            "reads as a place",
            "no organization-term, generic, street, sub-unit or function word",
            "generic_key_without_city",
            "generic_key_by_region",
            "l2 unit_key",
            "shared_name_key_without_city",
            "the reader's campus_or_city when the l8 parser reads it as a city or it is one of "
            "the unit's text cities",
            "else the reader's city unless the parser reads it as only a state or a country",
            "nor a word with two capitals in a row before a small letter",
        ),
        "ror_lookup.accept": (
            "the one in the unit's city when exactly one is (flag link_by_city), "
            "a generic name too",
            "kept and flagged when ror gives several",
            "for non-generic names only (flag link_folded)",
            "exactly one active record whose normalized name equals the tried name",
            "as decided and kept by revised_3",
            "ue, oe and ae inside a word, after a letter and before a consonant, read as u, o "
            "and a on both sides",
            "the city-suffix retry (flag link_city_suffix)",
            "with the same one-record, country, family and successor rules",
            "and last the city-suffix retry",
        ),
        "ror_lookup.family_rule": (
            "counts only campus records",
            "closing the added words",
            "it is accepted only if its city equals the unit's city",
            "link_campus_in_city",
            'whose ror name (ror_display) ends in "system" does not count when another campus '
            "record of the family is in the unit's city",
            "link_system_stepped_aside",
            "a system record that is the only member in the city still links",
            "an exact match is unchanged",
            "parent and child links are not used",
            "in this campus pick a campus record",
        ),
        "ror_lookup.cities": (
            "campus or branch words dropped",
            "inside the institution's own name",
            "ae, oe and ue read as a, o and u inside a word before a consonant",
        ),
        "ror_lookup.retries": (
            "the exact lookups of institution_name and then of the known names come first",
            "the campus pick of family_rule (flag link_campus_in_city), then the folded retry",
            "last, only when no name links by any of these, the city-suffix retry of each name",
            "with the removed city as the rest's only city",
            "generic remainders too",
            "a rest of one word written as an acronym is not looked up",
            "the link stands only when its record lies in that city",
            "link_city_suffix",
            "the exact rules of accept (the city pick included)",
            "the campus pick of family_rule (its system rule included)",
            "for every name, generic remainders too",
            "(institution_name, then the known names",
            'less a closing "campus" or "branch" word',
            "less a trailing city of the unit's cities (one to three words",
            "(the record found, before r4's successor walk)",
            "whose own exact lookup found no record",
            "a campus family with no one campus in the unit's city included",
            "not a name with several records or an inactive record, or one written as an acronym",
            "not by the folded retry",
            "unless it is a record's own name in the country",
            "also link_by_city or link_campus_in_city when the rest's record was taken by the "
            "city pick or the campus pick",
            # revised_4 (campus_word_rest_city)
            'a generic rest left by removing only the closing "campus" or "branch" word links '
            "only when its record (found the same way) lies in one of the unit's cities",
        ),
        "ror_lookup.known_names": (
            "both are looked up",
            "both reach the same record",
            "finds nothing",
        ),
        "local_ids.merge_check": (
            "jaccard at least 0.8",
            "a subset of the other's with at least two tokens",
            "equal without spaces",
            "two keys of one name that carry their cities are not paired",
            "pairs only with keys of its city",
            "every pair of keys inside a group",
            "a clique",
            "never read in part",
            "a pair is merged only when both say same institution",
            "the id of its member key with the most units",
        ),
    },
    "assemble": {"output": ("the city as written", "json lists of keys", "empty when none")},
    "report": {
        "validation.limitations": (
            "rm8",
            "od-7",
            "od-8",
            "rb9",
            "family_no_link_without_city",
            "cross_route_family",
            "r3-f3",
            "r3-q2",
            "r3-q4",
            "r3-q3a",
            "r3-q3b",
        ),
    },
}


def test_each_amended_rule_text_is_tied_to_the_code(lr, script):
    """B18 (F2): 27 of 28 altered settings blocks were accepted by unchanged code. Every stage's
    amended texts must hold their phrases; dropping one stops that stage's steps. F8: the
    phrases name each rule's condition (a changed threshold or 'generic too' is refused), and
    the table is compared with a literal (mutant M55, the agreement's entry removed from
    STAGE_PHRASES, passed every test)."""
    assert li.STAGE_PHRASES == EXPECTED_STAGE_PHRASES
    for stage, path, before, after in [
        ("settle", "reading.agreement", "only is no difference", "only is a difference"),
        ("resolve", "local_ids.merge_check", "jaccard at least 0.8", "jaccard at least 0.7"),
        ("resolve", "ror_lookup.known_names", "both reach the same record", "either reaches"),
        ("resolve", "ror_lookup.accept", "a generic name too", "not for a generic name"),
        ("resolve", "key", "two or more campus records", "one or more campus records"),
        ("resolve", "ror_lookup.cities", "inside a word before a consonant", "everywhere"),
        # revised_3 round: F1's unchecked decided conditions, and the three new rules
        ("resolve", "ror_lookup.accept", "exactly one active record", "at least one active record"),
        ("resolve", "local_ids.merge_check", "with the most units", "with the fewest units"),
        ("resolve", "local_ids.merge_check", "only when both say same", "when either says same"),
        ("resolve", "key", "or it is one of the unit's text cities", "or any word of the text"),
        ("resolve", "ror_lookup.family_rule", "does not count when another", "counts when"),
        ("resolve", "ror_lookup.family_rule", "an exact match is unchanged", "an exact match too"),
        ("resolve", "ror_lookup.retries", "last, only when no name links", "first, before"),
        ("resolve", "ror_lookup.retries", "generic remainders too", "not generic remainders"),
        ("resolve", "ror_lookup.accept", "and a on both sides", "and a on the tried side"),
        # revised_3 review (R3A-2): the condition edits that loaded before, each refused now
        ("resolve", "ror_lookup.retries", "(the city pick included)", "(the city pick excluded)"),
        ("resolve", "ror_lookup.retries", "for every name,", "for non-generic names,"),
        (
            "resolve",
            "ror_lookup.retries",
            "(institution_name, then the known names by the known_names rule)",
            "(institution_name only)",
        ),
        ("resolve", "ror_lookup.retries", 'a closing "campus" or "branch" word', "any campus word"),
        ("resolve", "ror_lookup.retries", "a trailing city of the unit's cities", "any city"),
        ("resolve", "ror_lookup.retries", "(one to three words", "(one word"),
        (
            "resolve",
            "ror_lookup.retries",
            "(its system rule included)",
            "(its system rule excluded)",
        ),
        (
            "resolve",
            "ror_lookup.retries",
            "before r4's successor walk)",
            "after r4's successor walk)",
        ),
        (
            "resolve",
            "ror_lookup.family_rule",
            "in this campus pick",
            "in the family rule and this campus pick",
        ),
        (
            "resolve",
            "ror_lookup.accept",
            "with the same one-record, country, family and successor rules",
            "with the same country rules",
        ),
        ("resolve", "ror_lookup.accept", "and last the city-suffix retry", "and first the city"),
        # R3A-3, R3A-4: the names retried, the folded rest, the acronym exception, the flags
        ("resolve", "ror_lookup.retries", "found no record (a campus", "found no link (a campus"),
        ("resolve", "ror_lookup.retries", "in the unit's city included;", "in the city excluded;"),
        ("resolve", "ror_lookup.retries", "not a name with several records", "a name with several"),
        ("resolve", "ror_lookup.retries", "not by the folded retry", "and by the folded retry"),
        (
            "resolve",
            "ror_lookup.retries",
            "unless it is a record's own",
            "even when it is a record's",
        ),
        ("resolve", "ror_lookup.retries", "and also link_by_city", "and not link_by_city"),
        (
            "resolve",
            "ror_lookup.retries",
            "lies in one of the unit's cities (revised_4)",
            "lies anywhere in the country (revised_4)",
        ),
        ("report", "validation.limitations", "r3-q3a", "r3-q3"),
    ]:
        bad = copy.deepcopy(dict(lr))
        parent = bad
        *head, last = path.split(".")
        for k in head:
            parent = parent[k]
        text = " ".join(str(parent[last]).split()).lower()
        assert before in text, (path, before)
        parent[last] = text.replace(before, after)
        with pytest.raises(li.GuardError, match="does not say"):
            li.check_stage_settings(bad, stage)
    for stage in li.STAGE_PHRASES:
        li.check_stage_settings(lr, stage)
    for stage, paths in li.STAGE_PHRASES.items():
        for path, phrases in paths.items():
            for phrase in phrases:
                bad = copy.deepcopy(dict(lr))
                parent = bad
                *head, last = path.split(".")
                for k in head:
                    parent = parent[k]
                value = parent[last]
                if isinstance(value, list):
                    parent[last] = [str(x).lower().replace(phrase, "") for x in value]
                else:
                    parent[last] = " ".join(str(value).split()).lower().replace(phrase, "")
                with pytest.raises(li.GuardError, match="does not say"):
                    li.check_stage_settings(bad, stage)
    bad = copy.deepcopy(dict(lr))
    bad["local_ids"]["merge_check"] = str(bad["local_ids"]["merge_check"]).replace(
        f"more than {li.MERGE_COMPONENT_CAP} keys", "more than 99 keys"
    )
    with pytest.raises(li.GuardError, match="more than"):
        li.check_stage_settings(bad, "resolve")
    li.check_stage_settings({}, "read")  # the read stage checks nothing here (check_settings)
    # F12: the limitations live under validation (an allowed key), pinned by the report too
    assert "limitations" not in lr and lr["validation"]["limitations"]
    assert "validation.limitations" in script.SETTINGS_KEYS["report"]
    assert script.settings_value(lr, "validation.limitations") == lr["validation"]["limitations"]
    known = {k for ks in script.SETTINGS_KEYS.values() for k in ks}
    assert set(lr) <= known


RESOLVE_SIDE = [
    "fold_name",
    "FOLD_LEGAL_WORDS",
    "FOLD_LEGAL_SEQUENCES",
    "text_places",
    "outside_name",
    "strip_campus",
    "city_tiers",
    "city_mode",
    "merge_components",
    "MERGE_COMPONENT_CAP",
    "CITIES_NAMED_AS_REGIONS",
    "STAGE_PHRASES",
    "check_stage_settings",
    "agreement_city",
    "cities_differ",
    "finds_nothing",
    "settle_city_match",
    "SETTLE_CITY_VARIANTS",
    "RESOLVE_CITY_VARIANTS",
    "place_like",
    "without_numbers",
    "NOT_PLACE_WORDS",
    "EXACT_FOUND_BY",
    "_known_link",
    "family_no_link_without_city",
    "cross_route_family",
    "_campus_pick",
    "_city_suffix",
    "_written_acronym",
    "SYSTEM_ASIDE_FLAG",
    "LINK_FLAGS",
    "_CAPITALS_THEN_SMALL",
    # revised_3 review
    "TRY_SLOTS",
    "link_flag_counts",
]


def test_the_resolve_side_rules_are_in_their_own_stage_pins_and_not_the_read_pin(real_pins):
    """The round changed resolve, settle and merge code while r1 and r2 run: none of it may be
    in the read pin, and each is in the pin of the stage that uses it."""
    read = pinned_names("read")
    assert [n for n in RESOLVE_SIDE if n in read] == []
    settle, resolve = pinned_names("settle"), pinned_names("resolve")
    assert {
        "agreement_city",
        "cities_differ",
        "settle_city_match",
        "SETTLE_CITY_VARIANTS",
    } <= settle
    # F6: the settle stage compares cities with its own copy, so resolve's city rules may change
    # after settle-prepare
    assert not {"city_match", "city_norm", "CITY_VARIANTS", "normalize"} & settle
    for n in (
        "fold_name",
        "text_places",
        "place_like",
        "without_numbers",
        "merge_components",
        "MERGE_COMPONENT_CAP",
        "lookup_answer",
        "_known_link",
        "CITY_VARIANTS",
        # revised_3 round
        "_campus_pick",
        "_city_suffix",
        "_written_acronym",
        "SYSTEM_ASIDE_FLAG",
        "_CAPITALS_THEN_SMALL",
        "_fold_digraphs",
        # revised_3 review
        "TRY_SLOTS",
    ):
        assert n in resolve, n
    # the settle stage keeps its own city fold; the folded retry's use of resolve's fold
    # changes no settle pin
    assert not {"_fold_digraphs", "_DIGRAPH_FOLD", "fold_name", "_city_suffix"} & settle
    assert li.stage_code_sha256("read") == READ_CODE_PIN
