"""L3, second ROR pass: segments, queries, the country check, left-to-right acceptance and the
write-once script (ror_pass2.py and scripts/revision/l3b_ror_pass2.py).

No test touches the network: every response comes from httpx.MockTransport, in the v2 affiliation
and record formats (ror.readme.io/docs/api-affiliation, /docs/fields). Each rule's test is built
from the fault that motivated it: the first-round pilot left department-first texts unresolved
("Department of Medicine, Stanford University School of Medicine, Palo Alto, California 94303"),
and "China Medical University, Taichung, Taiwan" must not take a record in China. The review of
the first build added: comma-less department-first text ("Department of Medicine University of
Toronto, Toronto, ON, Canada" sent nothing), company names cut from their legal suffix ("Ltd.,
Republic of Korea"), a later site's places joined to an earlier institution ("Kaohsiung Medical
University, Kaohsiung, Orlando, FL, USA"), towns read as organizations ("College Station, TX,
USA"), refused requests written as no_candidates, queries the first round had already answered,
and the pilot gate the code did not enforce. The refinements decided on 27 Nov 2026 (settings
second_pass.refinements) added: department words in other languages queried alone ("Clinic of
Endocrinology, ...", "Klinik fur Augenheilkunde, ..."), hospital groups never queried ("Ireland
East Hospital Group, Dublin, Ireland"), the country check's reading of the site (refinement c),
and the full set's two-reader check with its threshold per stratum (refinement d).
"""

import hashlib
import importlib.util
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pandas as pd
import pytest
import yaml

from ai_diabetology import geography_v2 as geo
from ai_diabetology import ror
from ai_diabetology import ror_pass2 as rp

ROOT = Path(__file__).resolve().parents[1]
DECIDED = ROOT / "config/institutions_l3b_v2_1.yaml"
ROR_CONFIG = ROOT / "config/institutions_v2_1.yaml"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts/revision" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def l3b():
    return load("l3b_ror_pass2")


@pytest.fixture(scope="module")
def sp():
    return yaml.safe_load(DECIDED.read_text())["second_pass"]


@pytest.fixture(scope="module")
def pat(sp):
    return rp.term_pattern(sp["organization_terms"])


# ------------------------------------------------------------------------- fake registry


def org(rid, name, country=("US", "United States"), types=("education",), rels=(), status="active"):
    return {
        "id": f"https://ror.org/{rid}",
        "names": [{"value": name, "types": ["ror_display", "label"], "lang": "en"}],
        "types": list(types),
        "status": status,
        "locations": [
            {
                "geonames_id": 1,
                "geonames_details": {
                    "country_code": country[0],
                    "country_name": country[1],
                    "country_subdivision_code": "",
                    "country_subdivision_name": "",
                    "name": "Somewhere",
                },
            }
        ],
        "relationships": [
            {"id": f"https://ror.org/{i}", "label": lab, "type": t} for t, i, lab in rels
        ],
        "admin": {"last_modified": {"date": "2026-10-01", "schema_version": "2.1"}},
    }


STANFORD = org("00f54p054", "Stanford University")
STANFORD_MED = org(
    "03mtd9a03",
    "Stanford Medicine",
    types=("healthcare",),
    rels=[("parent", "00f54p054", "Stanford University")],
)
CMU_CN = org("00v408z34", "China Medical University", ("CN", "China"))
CMU_TW = org("032d4f246", "China Medical University", ("TW", "Taiwan"))
CMUH_TW = org("0368s4g32", "China Medical University Hospital", ("TW", "Taiwan"), ("healthcare",))
XIANGYA2 = org("053v2gh09", "Second Xiangya Hospital of Central South University", ("CN", "China"))
CSU = org("00f1zfq44", "Central South University", ("CN", "China"))
MAYO = org("02qp3tb03", "Mayo Clinic", types=("healthcare",))
RECORDS = {o["id"].rsplit("/", 1)[1]: o for o in (STANFORD, STANFORD_MED, CMU_CN, CMU_TW, MAYO)}


def item(o, score, chosen):
    return {"chosen": chosen, "matching_type": "SINGLE SEARCH", "organization": o,
            "score": score, "substring": "x"}


def body(*items):
    return {"number_of_results": len(items), "items": list(items)}


def query_of(request) -> str:
    q = parse_qs(urlsplit(str(request.url)).query, keep_blank_values=True)
    return q["affiliation"][0]


class Fake:
    """A registry answering by query text; unknown text gets an unchosen candidate."""

    def __init__(self, answers=None, fail=None):
        self.answers = dict(answers or {})
        self.fail = dict(fail or {})  # query text -> status code (retried 5xx or final 4xx)
        self.sent: list[str] = []
        self.raw: list[str] = []

    def __call__(self, request):
        self.raw.append(str(request.url))
        url = str(request.url)
        if "/organizations/" in url:
            rid = url.rsplit("/", 1)[1]
            self.sent.append(f"record {rid}")
            return httpx.Response(200, json=RECORDS[rid])
        text = query_of(request)
        self.sent.append(text)
        if text in self.fail:
            return httpx.Response(self.fail[text], json={"errors": ["x"]})
        if text in self.answers:
            return httpx.Response(200, json=self.answers[text])
        return httpx.Response(200, json=body(item(CMU_CN, 0.5, False)))

    def queries(self):
        return [x for x in self.sent if not x.startswith("record ")]


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def client_for(tmp_path, handler, attempts=2):
    clock = Clock()
    return ror.RorClient(
        http=httpx.Client(transport=httpx.MockTransport(handler)),
        base_url="https://api.ror.org/v2",
        archive=ror.Archive(tmp_path / "archive_pass2.jsonl"),
        limiter=ror.RateLimiter(1000, 300, clock=clock, sleep=clock.sleep),
        retry=ror.RetryPolicy(max_attempts=attempts, backoff_base_seconds=0),
        sleep=clock.sleep,
    )


def run(tmp_path, handler, units, pat, attempts=2, stop=5):
    """Plans, requests, then the table: (rows by unit, details by unit, stats, pending)."""
    plans = [rp.plan_unit(u, t, pat) for u, t in units]
    client = client_for(tmp_path, handler, attempts)
    lines, _ = ror.read_archive(client.archive.path)
    stats, pending = rp.run_pass2(client, plans, lines, stop)
    lines, _ = ror.read_archive(client.archive.path)
    rows, det = rp.build_rows(plans, lines, {u: f"key {u}" for u, _ in units})
    return (
        {r["unit_id"]: r for r in rows},
        {d["unit_id"]: d for d in det},
        stats,
        pending,
    )


# ------------------------------------------------------------------------- segments and queries


DEPT_FIRST = "Department of Medicine, Stanford University School of Medicine, Stanford, CA, USA"


def test_department_first_text_queries_the_organization_segment_with_its_location(tmp_path, pat):
    p = rp.plan_unit("u1", DEPT_FIRST, pat)
    assert [s.kind for s in p.segments] == [
        "subunit", "organization", "location", "location", "location"
    ]
    assert [q.text for q in p.queries] == [
        "Stanford University School of Medicine, Stanford, CA, USA"
    ]
    fake = Fake({p.queries[0].text: body(item(STANFORD, 0.95, True), item(MAYO, 0.4, False))})
    rows, det, stats, _ = run(tmp_path, fake, [("u1", DEPT_FIRST)], pat)
    assert fake.queries() == ["Stanford University School of Medicine, Stanford, CA, USA"]
    r = rows["u1"]
    assert r["status"] == "matched" and r["source"] == "second_pass" and not r["unmatched"]
    assert r["ror_id"] == "00f54p054" and r["country_code"] == "US"
    assert r["segment_query"] == p.queries[0].text and r["country_check"] == "pass"
    assert r["normalized_name"] == "key u1" and list(r) == rp.MATCH_COLUMNS
    assert det["u1"]["accepted_rank"] == 1 and det["u1"]["chosen_id"] == "00f54p054"
    # the pilot's own unresolved unit of this form
    t = (
        "Department of Medicine, Stanford University School of Medicine, Palo Alto, "
        "California 94303"
    )
    assert [q.text for q in rp.plan_unit("u2", t, pat).queries] == [
        "Stanford University School of Medicine, Palo Alto, California 94303"
    ]


def test_location_segments_skip_streets_and_later_organizations(pat):
    t = (
        "Department of Health Services Administration, China Medical University, "
        "91 Hsueh-Shih Road, Taichung 40402, Taiwan, ROC"
    )
    p = rp.plan_unit("u", t, pat)
    assert [s.kind for s in p.segments] == [
        "subunit", "organization", "other", "location", "location", "location"
    ]
    assert p.queries[0].text == "China Medical University, Taichung 40402, Taiwan, ROC"
    t2 = "Department of X, The Second Xiangya Hospital, Central South University, Changsha, China"
    assert [q.text for q in rp.plan_unit("v", t2, pat).queries] == [
        "The Second Xiangya Hospital, Changsha, China",
        "Central South University, Changsha, China",
    ]
    # the street and the unlisted suburb are not location segments; the parser's places are
    t3 = "Valley Hospital, 12 Main Street, Acton ACT 2601, Canberra, Australia"
    assert rp.plan_unit("w", t3, pat).queries[0].text == (
        "Valley Hospital, Acton ACT 2601, Canberra, Australia"
    )


def test_organization_terms_are_whole_words(pat):
    assert rp.org_terms_in("Universität Zürich", pat) == ["Universität"]
    assert rp.org_terms_in("Lilly Suzhou Pharmaceutical Co Ltd", pat) == ["Ltd"]
    assert rp.org_terms_in("Harvard Medical School", pat) == ["Medical School"]
    assert rp.org_terms_in("Universitätsklinikum Hamburg", pat) == []    # not a whole word
    assert rp.org_terms_in("Lincoln Research", pat) == []                # "inc" inside a word
    assert rp.org_terms_in("Bayer AG", pat) == ["AG"]
    assert rp.org_terms_in("Stanford University School  of Medicine", pat) == [
        "University", "School  of Medicine"
    ]


def test_sub_unit_phrase_is_never_queried_alone(tmp_path, pat):
    for seg in (
        "Department of Hospital Medicine",
        "Division of Clinic Operations",
        "Section of Endocrinology, Institute",
        "Unit of Clinic Research",
        "Laboratory of Institute Studies",
        "Lab of Hospital Data",
        "Program in Hospital Epidemiology",
        "Diabetes Research Group (DRG)",
        "Group of Clinical Studies",
        "The Department of Hospital Medicine",
    ):
        assert rp.is_subunit_phrase(seg, pat), seg
    for seg in ("Group Health Research Institute", "Stanford University", "Mayo Clinic"):
        assert not rp.is_subunit_phrase(seg, pat), seg
    t = "Department of Hospital Medicine, Mayo Clinic, Rochester, MN, USA"
    p = rp.plan_unit("u", t, pat)
    assert p.segments[0].kind == "subunit" and p.segments[0].terms == ("Hospital",)
    fake = Fake({"Mayo Clinic, Rochester, MN, USA": body(item(MAYO, 0.9, True))})
    rows, _, _, _ = run(tmp_path, fake, [("u", t)], pat)
    assert fake.queries() == ["Mayo Clinic, Rochester, MN, USA"]
    assert rows["u"]["status"] == "matched"


def test_the_code_applies_the_sub_unit_phrases_the_settings_list(sp):
    assert rp.settings_subunit_phrases(sp["segments"]) == rp.SUBUNIT_PHRASES


# ------------------------------------------------------------------------- the country check


def test_a_chosen_record_in_another_country_is_rejected(tmp_path, pat):
    t = "Department of Health Services Administration, China Medical University, Taichung, Taiwan"
    q = "China Medical University, Taichung, Taiwan"
    fake = Fake({q: body(item(CMU_CN, 0.92, True), item(CMU_TW, 0.9, False))})
    rows, det, _, _ = run(tmp_path, fake, [("u", t)], pat)
    r, d = rows["u"], det["u"]
    assert r["status"] == "unresolved" and r["unmatched"] and r["ror_id"] == ""
    assert r["country_check"] == "fail" and r["segment_query"] == ""
    assert r["top_candidate_id"] == "00v408z34" and r["runner_up_id"] == "032d4f246"
    assert d["why_code"] == "country_mismatch" and "record in CN, text site TW" in d[
        "why_not_accepted"
    ]
    a = json.loads(d["attempts"])
    assert a[0]["chosen_id"] == "00v408z34" and a[0]["country_check"] == "fail"


def test_a_mismatch_moves_on_to_the_next_segment(tmp_path, pat):
    t = "China Medical University Hospital, China Medical University, Taichung, Taiwan"
    q1 = "China Medical University Hospital, Taichung, Taiwan"
    q2 = "China Medical University, Taichung, Taiwan"
    fake = Fake({q1: body(item(CMU_CN, 0.9, True)), q2: body(item(CMU_TW, 0.95, True))})
    rows, det, _, _ = run(tmp_path, fake, [("u", t)], pat)
    assert fake.queries() == [q1, q2]
    assert rows["u"]["ror_id"] == "032d4f246" and rows["u"]["segment_query"] == q2
    assert det["u"]["accepted_rank"] == 2


def test_no_country_in_the_text_sends_nothing_and_is_not_accepted(tmp_path, pat):
    units = [
        ("a", "Diabetes Centre, Admiralty Medical Centre"),
        ("b", "Harvard Medical School, Boston"),  # a city alone names no country
    ]
    fake = Fake()
    rows, det, stats, _ = run(tmp_path, fake, units, pat)
    assert fake.sent == [] and stats.sent == 0
    for u in ("a", "b"):
        assert rows[u]["status"] == "not_queried" and rows[u]["country_check"] == "no_country"
        assert det[u]["why_code"] == "no_country" and det[u]["segments_tried"] == 0


@pytest.mark.parametrize(
    "text",
    [
        "Diabetes Centre, Admiralty Medical Centre",
        "Harvard Medical School, Boston",
        "Harvard Medical School, Boston, MA",
        "Ilia State University, Georgia",
        "The University of Hong Kong, Hong Kong, China",
        "China Medical University, Taichung, Taiwan",
        "Dartmouth-Hitchcock Medical Center, Lebanon, NH",
        "Mayo Clinic",
    ],
)
def test_skipping_a_unit_without_a_country_loses_nothing(text):
    """A unit is skipped only when no country could pass the check: the check is tried for every
    country code there is."""
    codes = sorted(set(geo.COUNTRY_NAME) | {c for e in geo.NAMES.values() for c in e.candidates})
    assert len(codes) > 240
    site = rp.country_site(text)
    assert site.possible == any(geo.text_names_country(text, c) for c in codes)


# ------------------------------------------------------------------------- order and answers


def test_left_to_right_the_first_passing_segment_wins(tmp_path, pat):
    t = "Department of X, The Second Xiangya Hospital, Central South University, Changsha, China"
    q1 = "The Second Xiangya Hospital, Changsha, China"
    q2 = "Central South University, Changsha, China"
    # the leftmost answers with a chosen item: the later segment is never sent
    fake = Fake({q1: body(item(XIANGYA2, 0.9, True)), q2: body(item(CSU, 1.0, True))})
    rows, det, _, _ = run(tmp_path / "a", fake, [("u", t)], pat)
    assert fake.queries() == [q1] and rows["u"]["ror_id"] == "053v2gh09"
    # the leftmost has no chosen item: the next segment is tried, in order
    fake = Fake({q1: body(item(XIANGYA2, 0.7, False)), q2: body(item(CSU, 1.0, True))})
    rows, det, _, _ = run(tmp_path / "b", fake, [("u", t)], pat)
    assert fake.queries() == [q1, q2] and rows["u"]["ror_id"] == "00f1zfq44"
    assert det["u"]["accepted_rank"] == 2 and det["u"]["segments_tried"] == 2


def test_a_final_4xx_moves_right_and_a_format_error_stops_the_unit(tmp_path, pat):
    t = "Department of X, The Second Xiangya Hospital, Central South University, Changsha, China"
    q1 = "The Second Xiangya Hospital, Changsha, China"
    q2 = "Central South University, Changsha, China"
    fake = Fake({q2: body(item(CSU, 1.0, True))}, fail={q1: 400})
    rows, _, _, _ = run(tmp_path / "a", fake, [("u", t)], pat)
    assert fake.queries() == [q1, q2] and rows["u"]["status"] == "matched"
    two = body(item(XIANGYA2, 0.9, True), item(CSU, 0.9, True))
    fake = Fake({q1: two, q2: body(item(CSU, 1.0, True))})
    rows, det, _, _ = run(tmp_path / "b", fake, [("u", t)], pat)
    assert fake.queries() == [q1]
    assert rows["u"]["status"] == "error" and "2 items marked chosen" in rows["u"]["error"]
    assert det["u"]["why_code"] == "response_error"


def test_identical_queries_share_one_request(tmp_path, pat):
    units = [
        ("a", "Department of Medicine, Mayo Clinic, Rochester, MN, USA"),
        ("b", "Division of Endocrinology, Mayo Clinic, Rochester, MN, USA"),
    ]
    fake = Fake({"Mayo Clinic, Rochester, MN, USA": body(item(MAYO, 0.9, True))})
    rows, _, stats, _ = run(tmp_path, fake, units, pat)
    assert fake.queries() == ["Mayo Clinic, Rochester, MN, USA"] and stats.sent == 1
    assert rows["a"]["status"] == rows["b"]["status"] == "matched"


def test_an_email_address_is_never_sent(tmp_path, pat):
    t = "Mayo Clinic, Rochester, MN, USA. Electronic address: someone@example.org"
    p = rp.plan_unit("u", t, pat)
    assert p.blocked == "email_not_sent"
    fake = Fake()
    rows, det, stats, _ = run(tmp_path, fake, [("u", t)], pat)
    assert fake.raw == [] and stats.sent == 0
    assert rows["u"]["status"] == "error" and "e-mail" in rows["u"]["error"]
    assert det["u"]["why_code"] == "email_not_sent"
    # the sender's own guard, should a plan ever hold such a query
    forged = rp.UnitPlan(
        "f", "x", (), (rp.Query(1, 0, "Mayo Clinic", "Mayo Clinic someone@example.org", ()),),
        rp.Site("US", "resolved", "country", ("US",), True, ""), False,
    )
    with pytest.raises(RuntimeError, match="e-mail"):
        rp.run_pass2(client_for(tmp_path / "g", fake), [forged], [])
    assert fake.raw == []


def test_a_stopped_run_resumes_without_sending_an_answered_query_again(tmp_path, pat):
    t = "Department of X, The Second Xiangya Hospital, Central South University, Changsha, China"
    q1 = "The Second Xiangya Hospital, Changsha, China"
    q2 = "Central South University, Changsha, China"
    t2 = "Department of Medicine, Mayo Clinic, Rochester, MN, USA"
    units = [("u", t), ("v", t2)]
    good = {q1: body(item(XIANGYA2, 0.7, False)), q2: body(item(CSU, 1.0, True)),
            "Mayo Clinic, Rochester, MN, USA": body(item(MAYO, 0.9, True))}
    fake = Fake(good, fail={q2: 503})
    rows, det, stats, pending = run(tmp_path, fake, units, pat, attempts=2)
    assert pending == ["u"] and stats.failed == 1
    assert rows["u"]["status"] == "error" and "segment 2" in rows["u"]["error"]
    assert det["u"]["why_code"] == "request_failed" and rows["v"]["status"] == "matched"
    first_round = list(fake.queries())
    assert first_round.count(q2) == 2  # two attempts, then left for a resume
    fake.fail = {}
    rows, _, stats, pending = run(tmp_path, fake, units, pat)
    resumed = fake.queries()[len(first_round):]
    assert resumed == [q2] and pending == [] and stats.skipped == 0
    assert rows["u"]["status"] == "matched" and rows["u"]["ror_id"] == "00f1zfq44"
    rows, _, stats, _ = run(tmp_path, fake, units, pat)  # a third run sends nothing
    assert stats.sent == 0 and fake.queries()[len(first_round) + 1:] == []


def test_the_run_stops_after_consecutive_failures_of_new_queries(tmp_path, pat):
    units = [(f"u{i}", f"Hospital {i} Clinic, Rochester, MN, USA") for i in range(6)]
    fake = Fake(fail={f"Hospital {i} Clinic, Rochester, MN, USA": 503 for i in range(6)})
    _, _, stats, _ = run(tmp_path, fake, units, pat, attempts=1, stop=3)
    assert stats.stopped and stats.sent == 3


def test_accepted_units_follow_the_parent_walk_with_fetched_records(tmp_path, pat):
    t = "Department of Medicine, Stanford Hospital, Stanford, CA, USA"
    q = "Stanford Hospital, Stanford, CA, USA"
    fake = Fake({q: body(item(STANFORD_MED, 0.9, True))})
    plans = [rp.plan_unit("u", t, pat)]
    client = client_for(tmp_path, fake)
    rp.run_pass2(client, plans, [])
    lines, _ = ror.read_archive(client.archive.path)
    start = rp.accepted_ids(plans, lines)
    need = ror.needed_records(start, ror.record_cache(lines))
    assert need == {"00f54p054"}
    ror.run_requests(client, ror.record_jobs(client, need), set(), proper=(200, 404))
    lines, _ = ror.read_archive(client.archive.path)
    rows, _ = rp.build_rows(plans, lines, {})
    r = rows[0]
    assert r["status"] == "matched" and r["top_parent_id"] == "00f54p054"
    assert r["top_parent_rule"] == "followed" and r["problem"] == ""


# ------------------------------------------------------------------------- the script


def sha_text(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def fake_git(dirty=""):
    def git(*args):
        if args[0] == "status":
            return dirty
        if args[0] == "rev-parse":
            return "a" * 40
        return ""

    return git


UNIT_TEXTS = {
    "u01": DEPT_FIRST,
    "u02": "Department of Health Services Administration, China Medical University, Taichung, "
    "Taiwan",
    "u03": "Diabetes Centre, Admiralty Medical Centre",
    "u04": "Department of Medicine, Mayo Clinic, Rochester, MN, USA",
    "u05": "Glytec, Greenville, SC, USA",
    "u06": "Department of Medicine, Stanford Hospital, Stanford, CA, USA",
    "u07": "Mayo Clinic, Rochester, MN, USA",
    "u08": "Department of X, The Second Xiangya Hospital, Central South University, Changsha, "
    "China",
    "u09": "Glytec, Inc., Greenville, SC, USA",  # its only query is the first round's text
}
FIRST_STATUS = {"u01": "unresolved", "u02": "unresolved", "u03": "unresolved",
                "u04": "no_candidates", "u05": "unresolved", "u06": "error",
                "u07": "matched", "u08": "unresolved", "u09": "unresolved"}
SAMPLE = {"u01": "random", "u02": "random", "u03": "common", "u04": "random", "u05": "random",
          "u06": "random", "u07": "random", "u08": "common", "u09": "random"}
ANSWERS = {
    "Stanford University School of Medicine, Stanford, CA, USA": body(item(STANFORD, 0.95, True)),
    "China Medical University, Taichung, Taiwan": body(item(CMU_CN, 0.9, True)),
    "Mayo Clinic, Rochester, MN, USA": body(item(MAYO, 0.9, True)),
    "Stanford Hospital, Stanford, CA, USA": body(item(STANFORD_MED, 0.9, True)),
    "The Second Xiangya Hospital, Changsha, China": body(item(XIANGYA2, 0.7, False)),
    "Central South University, Changsha, China": body(item(CSU, 1.0, True)),
}


class Toy:
    """A project folder in tmp_path: the decided settings, the unit table, the first round's
    pilot table with its manifest, the pilot draw, the AI check's verdicts and the periods."""

    def __init__(self, l3b, tmp_path, monkeypatch, scratch):
        self.l3b, self.root, self.mp, self.scratch = l3b, tmp_path, monkeypatch, scratch
        (tmp_path / "config").mkdir()
        self.l3b_cfg = tmp_path / "config/institutions_l3b_v2_1.yaml"
        self.l3b_cfg.write_text(DECIDED.read_text())
        rcfg = yaml.safe_load(ROR_CONFIG.read_text())
        rcfg["retries"].update(max_attempts=2, backoff_base_seconds=0)
        self.ror_cfg = tmp_path / "config/institutions_v2_1.yaml"
        self.ror_cfg.write_text(yaml.safe_dump(rcfg))
        lab = tmp_path / "data/labels_v2"
        self.ror_dir, self.records = lab / "ror", tmp_path / "outputs_v2/l3_ror"
        self.ror_dir.mkdir(parents=True)
        (self.records / "pilot_ai_check").mkdir(parents=True)
        ids = sorted(UNIT_TEXTS)
        self.units = lab / "units.parquet"
        pd.DataFrame(
            {
                "unit_id": ids,
                "unit_text": [UNIT_TEXTS[u] for u in ids],
                "unit_key": [f"key {u}" for u in ids],
                "n_pubs": [6 if SAMPLE[u] == "common" else 1 for u in ids],
                "first_year": [2017 + i for i in range(len(ids))],
                "ror_ids_in_text": ["" for _ in ids],
            }
        ).to_parquet(self.units, index=False)
        first = pd.DataFrame([ror.blank_row(u) for u in ids])
        first["status"] = [FIRST_STATUS[u] for u in ids]
        first["top_candidate_id"] = ["00v408z34" if u == "u02" else "" for u in ids]
        self.first = self.ror_dir / "matches_pilot.parquet"
        first[ror.MATCH_COLUMNS].to_parquet(self.first, index=False)
        self.write_first_manifest()
        draw = self.ror_dir / "pilot_draw.parquet"
        pd.DataFrame({"unit_id": ids, "sample": [SAMPLE[u] for u in ids],
                      "pi_conditional": 0.1}).to_parquet(draw, index=False)
        (self.records / "pilot_draw_manifest.json").write_text(
            json.dumps({"files_sha256": {"data/labels_v2/ror/pilot_draw.parquet":
                                         l3b.sha(draw)}})
        )
        pd.DataFrame(
            {"unit_id": ["u01", "u02"], "ror_status": "unresolved",
             "verdict": ["wrong_institution", "wrong_institution"]}
        ).to_csv(self.records / "pilot_ai_check/verdicts.csv", index=False)
        periods = tmp_path / rcfg["report"]["periods_file"]
        periods.parent.mkdir(parents=True)
        pd.DataFrame({"period": ["2016-2019", "2020-2025"], "start_year": [2016, 2020],
                      "end_year": [2019, 2025]}).to_csv(periods, index=False)
        for name, value in {
            "ROOT": tmp_path,
            "L3B_CONFIG": self.l3b_cfg,
            "ROR_CONFIG": self.ror_cfg,
            "UNITS": self.units,
            "ROR_DIR": self.ror_dir,
            "RECORDS": self.records,
            "PILOT_DRAW": draw,
            "PILOT_MANIFEST": self.records / "pilot_draw_manifest.json",
            "VERDICTS": self.records / "pilot_ai_check/verdicts.csv",
        }.items():
            monkeypatch.setattr(l3b, name, value)
        monkeypatch.setattr(l3b, "git", fake_git())
        monkeypatch.delenv("ROR_CLIENT_ID", raising=False)
        self.fake = Fake(ANSWERS)
        real = l3b.L3.make_client

        def mocked(cfg, archive, http=None, run_id=None):
            return real(cfg, archive, http=httpx.Client(transport=httpx.MockTransport(self.fake)),
                        run_id=run_id)

        monkeypatch.setattr(l3b, "make_client", mocked)

    def write_first_manifest(self):
        (self.records / "match_pilot_manifest.json").write_text(
            json.dumps({"set": "pilot", "matches_sha256": self.l3b.sha(self.first),
                        "units_table_sha256": self.l3b.sha(self.units)})
        )

    def written(self):
        return sorted(
            str(f.relative_to(self.root))
            for d in (self.ror_dir, self.records)
            for f in d.rglob("*")
        )


@pytest.fixture
def toy(l3b, tmp_path, tmp_path_factory, monkeypatch):
    return Toy(l3b, tmp_path, monkeypatch, tmp_path_factory.mktemp("scratch"))


def mode(path):
    return path.stat().st_mode & 0o777


def test_the_decided_settings_load(l3b):
    sp_, rcfg = l3b.load_settings()
    assert sp_["acceptance"] == "chosen_only and country_agrees"
    assert "university" in sp_["organization_terms"] and rcfg["registry"]["strategy"]


def test_settings_the_code_does_not_honor_are_refused(toy):
    text = DECIDED.read_text()
    bad = toy.root / "bad.yaml"
    bad.write_text(text.replace("acceptance: chosen_only and country_agrees",
                                "acceptance: chosen_only"))
    with pytest.raises(SystemExit, match="acceptance"):
        toy.l3b.load_settings(bad)
    bad.write_text(text.replace("Program in, Group)", "Program in)"))
    with pytest.raises(SystemExit, match="sub-unit phrases"):
        toy.l3b.load_settings(bad)
    bad.write_text("status: decided\nsecond_pass:\n  api: x (see: y)\n")
    with pytest.raises(SystemExit, match="does not parse as YAML at line 3"):
        toy.l3b.load_settings(bad)
    bad.write_text(text.replace("status: decided", "status: draft", 1))
    with pytest.raises(SystemExit, match="status: draft"):
        toy.l3b.load_settings(bad)


def test_only_units_the_first_round_did_not_match_go_in(toy):
    first, _ = toy.l3b.load_first("pilot")
    got = toy.l3b.input_units(first)["unit_id"].tolist()
    assert got == [u for u in sorted(UNIT_TEXTS) if FIRST_STATUS[u] != "matched"]
    assert "u07" not in got and {"u04", "u06"} <= set(got)  # no_candidates and error go in


def test_match_report_and_judge_items_end_to_end_write_once(toy):
    l3b, ror_dir, records = toy.l3b, toy.ror_dir, toy.records
    l3b.main(["match", "--set", "pilot"])
    m = json.loads((records / "match_pilot_manifest.json").read_text())
    assert m  # the first round's manifest is untouched
    m2 = json.loads((records / "match_pass2_pilot_manifest.json").read_text())
    assert m2["units"] == 8 and m2["accepted"] == 4 and m2["still_unmatched"] == 4
    assert m2["by_blocked"]["same_as_first_round"] == 1
    t = pd.read_parquet(ror_dir / "matches_pass2_pilot.parquet")
    assert list(t.columns) == [*ror.MATCH_COLUMNS, "segment_query", "country_check"]
    got = dict(zip(t["unit_id"], t["status"], strict=True))
    assert got == {"u01": "matched", "u02": "unresolved", "u03": "not_queried",
                   "u04": "matched", "u05": "not_queried", "u06": "matched", "u08": "matched",
                   "u09": "not_queried"}
    assert set(t.loc[t["status"].eq("matched"), "source"]) == {"second_pass"}
    assert (ror_dir / "unmatched_after_pass2_pilot.txt").read_text().split() == [
        "u02", "u03", "u05", "u09"
    ]
    # the first round already sent u09's only query and got no chosen item: not sent again
    assert "Glytec, Inc., Greenville, SC, USA" not in toy.fake.queries()
    det = pd.read_parquet(ror_dir / "pass2_details_pilot.parquet").set_index("unit_id")
    assert det.loc["u09", "why_code"] == "same_as_first_round"
    # the Mayo query is sent once; Stanford Medicine walks to its parent (held from u01's answer)
    assert toy.fake.queries().count("Mayo Clinic, Rochester, MN, USA") == 1
    u06 = t.set_index("unit_id").loc["u06"]
    assert u06["ror_id"] == "03mtd9a03" and u06["top_parent_id"] == "00f54p054"
    assert m2["matches_sha256"] == l3b.sha(ror_dir / "matches_pass2_pilot.parquet")
    lines, _ = ror.read_archive(ror_dir / "archive_pass2_pilot.jsonl")
    assert {x["run_id"] for x in lines} == {m2["run_id"]}
    with pytest.raises(SystemExit, match="written once"):
        l3b.main(["match", "--set", "pilot"])
    l3b.main(["report", "--set", "pilot"])
    md = (records / "pass2_pilot_report.md").read_text()
    assert "Why not accepted" in md and "First round and second pass together" in md
    comb = pd.read_csv(records / "pass2_pilot_combined.csv")
    allrow = comb.loc[comb["sample"].eq("frame") & comb["group"].eq("all")].iloc[0]
    assert allrow["matched_first_round"] == 1 and allrow["matched_second_pass"] == 3
    with pytest.raises(SystemExit, match="written once"):
        l3b.main(["report", "--set", "pilot"])
    l3b.main(["judge-items", "--set", "pilot"])
    items = json.loads((records / "pass2_pilot_judge_items.json").read_text())
    assert items["n_items"] == 4 and items["verdict_options"][0] == "correct"
    # blind to the method (second_pass.pilot), as the full set's items: the review found the
    # pilot items showing the query segment and the ROR ID, so the gate's precision was read
    # under other conditions than the full set's check
    first = items["items"][0]
    assert set(first) == {"item", "unit_id", "unit_text", "matched_record"}
    assert set(first["matched_record"]) == {"name", "country_code", "country_name", "city",
                                            "types", "parent_names"}
    assert first["unit_id"] == "u01" and first["matched_record"]["country_code"] == "US"
    assert items["question"].endswith("at the level the text names it?")
    blob = json.dumps(items).lower()  # blind to the method: no route, score, segment or query
    assert not [w for w in ("second_pass", "second pass", "score", "chosen", "query", "segment",
                            "ror_id") if w in blob]
    jm = json.loads((records / "pass2_pilot_judge_items_manifest.json").read_text())
    assert jm["items_sha256"] == l3b.sha(records / "pass2_pilot_judge_items.json")
    assert jm["judge_model"] == "claude-opus-5-5"
    with pytest.raises(SystemExit, match="written once"):
        l3b.main(["judge-items", "--set", "pilot"])
    once = [
        ror_dir / "matches_pass2_pilot.parquet",
        ror_dir / "pass2_details_pilot.parquet",
        ror_dir / "unmatched_after_pass2_pilot.txt",
        ror_dir / "archive_pass2_pilot.jsonl",
        records / "match_pass2_pilot_manifest.json",
        records / "match_pass2_pilot_run_start.json",
        records / "match_pass2_pilot_invocations.jsonl",
        records / "pass2_pilot_judge_items.json",
        records / "pass2_pilot_judge_items_manifest.json",
        *l3b.report_outputs(records, "pilot"),
    ]
    assert {f.name: oct(mode(f)) for f in once} == {f.name: "0o444" for f in once}
    assert not [f for f in toy.written() if f.endswith(".partial")]


def test_every_write_once_subcommand_refuses_on_a_dirty_tree(toy):
    toy.mp.setattr(toy.l3b, "git", fake_git(" M src/ai_diabetology/ror_pass2.py"))
    before = toy.written()
    for argv in (["match", "--set", "pilot"], ["report", "--set", "pilot"],
                 ["judge-items", "--set", "pilot"], ["judge-items", "--set", "all"],
                 ["gate", "--set", "pilot", "--verdicts", "v.csv", "--decision", "accept"],
                 ["check", "--set", "all", "--reader-a", "a.csv", "--reader-b", "b.csv",
                  "--settling", "s.csv"]):
        with pytest.raises(SystemExit, match="Commit everything"):
            toy.l3b.main(argv)
    assert toy.written() == before and toy.fake.sent == []


def test_match_refuses_a_first_round_table_its_manifest_does_not_record(toy):
    toy.first.chmod(0o644)
    t = pd.read_parquet(toy.first)
    t.loc[0, "status"] = "matched"
    t.to_parquet(toy.first, index=False)
    with pytest.raises(SystemExit, match="not the table its manifest records"):
        toy.l3b.main(["match", "--set", "pilot"])
    (toy.records / "match_pilot_manifest.json").unlink()
    with pytest.raises(SystemExit, match="not written yet"):
        toy.l3b.main(["match", "--set", "pilot"])
    assert toy.fake.sent == []


def test_a_resume_refuses_when_the_settings_changed(toy):
    toy.fake.fail = {"Mayo Clinic, Rochester, MN, USA": 503}
    with pytest.raises(SystemExit, match="status error or a problem"):
        toy.l3b.main(["match", "--set", "pilot"])
    text = toy.l3b_cfg.read_text().replace("society]", "society, bureau]")
    assert text != toy.l3b_cfg.read_text()
    toy.l3b_cfg.write_text(text)
    with pytest.raises(SystemExit, match="settings_sha256 changed"):
        toy.l3b.main(["match", "--set", "pilot"])


def test_a_failed_request_needs_a_resume_or_accept_errors(toy):
    toy.fake.fail = {"Mayo Clinic, Rochester, MN, USA": 503}
    with pytest.raises(SystemExit, match="status error or a problem"):
        toy.l3b.main(["match", "--set", "pilot"])
    assert not (toy.records / "match_pass2_pilot_manifest.json").exists()
    sent = len(toy.fake.queries())
    toy.fake.fail = {}
    toy.l3b.main(["match", "--set", "pilot"])
    assert toy.fake.queries()[sent:] == ["Mayo Clinic, Rochester, MN, USA"]
    m2 = json.loads((toy.records / "match_pass2_pilot_manifest.json").read_text())
    assert m2["accepted"] == 4 and m2["problems"]["units_with_status_error"] == 0


def test_the_dry_run_sends_nothing_and_writes_only_to_scratch(toy, capsys):
    toy.mp.setattr(toy.l3b, "git", fake_git(" M src/ai_diabetology/ror_pass2.py"))
    toy.mp.setattr(toy.l3b, "make_client", lambda *a, **k: pytest.fail("a client was made"))
    before = toy.written()
    toy.l3b.main(["match", "--set", "pilot", "--dry-run", "--show", "3",
                  "--out", str(toy.scratch)])
    out = capsys.readouterr().out
    assert "Q1: Stanford University School of Medicine, Stanford, CA, USA" in out
    assert toy.written() == before and toy.fake.sent == []
    counts = json.loads((toy.scratch / "pass2_plan_pilot_counts.json").read_text())
    assert counts["input_units"] == 8 and counts["units_with_an_organization_segment"] == 7
    assert counts["units_blocked"]["same_as_first_round"] == 1
    with pytest.raises(SystemExit, match="outside the project"):
        toy.l3b.main(["match", "--set", "pilot", "--dry-run", "--out", str(toy.root / "x")])
    with pytest.raises(SystemExit, match="with --dry-run only"):
        toy.l3b.main(["match", "--set", "pilot", "--out", str(toy.scratch)])


def test_report_refuses_an_edited_pass2_table(toy):
    toy.l3b.main(["match", "--set", "pilot"])
    f = toy.ror_dir / "matches_pass2_pilot.parquet"
    f.chmod(0o644)
    t = pd.read_parquet(f)
    t.loc[0, "status"] = "unresolved"
    t.to_parquet(f, index=False)
    with pytest.raises(SystemExit, match="matches_sha256 differ"):
        toy.l3b.main(["report", "--set", "pilot"])
    with pytest.raises(SystemExit, match="matches_sha256 differ"):
        toy.l3b.main(["judge-items", "--set", "pilot"])


def test_half_written_outputs_are_named_with_their_fix(toy):
    (toy.ror_dir / "matches_pass2_pilot.parquet.partial").write_text("x")
    with pytest.raises(SystemExit, match="stopped part way"):
        toy.l3b.main(["match", "--set", "pilot"])
    assert toy.fake.sent == []


def write_all_first(toy):
    all_first = toy.ror_dir / "matches_all.parquet"
    all_first.write_bytes(toy.first.read_bytes())
    (toy.records / "match_all_manifest.json").write_text(
        json.dumps({"set": "all", "matches_sha256": toy.l3b.sha(all_first),
                    "units_table_sha256": toy.l3b.sha(toy.units)})
    )


def judge_pilot(toy, verdicts=None):
    """The pilot pass, its judge items, and a blind judge's verdicts CSV (the main session's)."""
    toy.l3b.main(["match", "--set", "pilot"])
    toy.l3b.main(["judge-items", "--set", "pilot"])
    items = json.loads((toy.records / "pass2_pilot_judge_items.json").read_text())["items"]
    v = pd.DataFrame(
        {"item": [i["item"] for i in items], "unit_id": [i["unit_id"] for i in items],
         "verdict": verdicts or ["correct"] * len(items)}
    )
    f = toy.root / "outputs_v2/l3_ror/pass2_pilot_judge_verdicts.csv"
    v.to_csv(f, index=False)
    return f


def test_the_full_set_runs_from_its_own_first_round_table(toy):
    """Set all reads matches_all.parquet (its own manifest), has its own archive, and reports
    every unit as the frame; it runs only after the pilot gate reads accept."""
    write_all_first(toy)
    f = judge_pilot(toy)
    toy.l3b.main(["gate", "--set", "pilot", "--verdicts", str(f), "--decision", "accept"])
    toy.l3b.main(["match", "--set", "all"])
    assert (toy.ror_dir / "archive_pass2_all.jsonl").exists()
    m = json.loads((toy.records / "match_pass2_all_manifest.json").read_text())
    assert m["pilot_gate"]["decision"] == "accept"
    toy.l3b.main(["report", "--set", "all"])
    overall = pd.read_csv(toy.records / "pass2_all_overall.csv")
    assert overall["sample"].tolist() == ["all"] and overall["units"].tolist() == [8]
    assert overall["accepted"].tolist() == [4]


# ------------------------------------------------------------------------- review faults: segments


TORONTO = org("03dbr7087", "University of Toronto", ("CA", "Canada"))
PUMCH = org("04jztag35", "Peking Union Medical College Hospital", ("CN", "China"), ("healthcare",))
LEAD_TEXTS = [  # "Department of Medicine" and "Department of Endocrinology" stand alone in 2 units
    "Department of Medicine, Mayo Clinic, Rochester, MN, USA",
    "Department of Medicine; Stanford University, Stanford, CA, USA",
    "Department of Endocrinology, Mayo Clinic, Rochester, MN, USA",
    "1 Department of Endocrinology, Peking University, Beijing, China",
    "Department of Hospital Medicine, Mayo Clinic, Rochester, MN, USA",
    "Department of Hospital Medicine, Stanford Hospital, Stanford, CA, USA",
    "Department of Surgery, Mayo Clinic, Rochester, MN, USA",  # one unit only: not known
    "Department of Surgery and Hospital Clinic, X University, Boston, MA, USA",  # holds a term
]


@pytest.fixture(scope="module")
def leads(pat):
    return rp.lead_vocabulary(LEAD_TEXTS, pat)


def test_the_lead_vocabulary_holds_sub_unit_names_standing_alone_in_two_units(pat, leads):
    assert leads == {"department of medicine", "department of endocrinology",
                     "department of hospital medicine"}
    # one unit holding the name twice counts once
    twice = ["Department of Surgery, Department of Surgery, A Clinic, Boston, MA, USA"]
    assert rp.lead_vocabulary(twice, pat) == frozenset()


def test_comma_less_department_first_text_queries_its_institution_part(tmp_path, pat, leads):
    t = "Department of Medicine University of Toronto, Toronto, ON, Canada"
    p = rp.plan_unit("u", t, pat, leads)
    assert [s.kind for s in p.segments] == ["organization", "location", "location", "location"]
    assert p.segments[0].lead == "Department of Medicine"
    assert [q.text for q in p.queries] == ["University of Toronto, Toronto, ON, Canada"]
    # without the known name the segment stays a sub-unit phrase (the first build's behavior)
    assert rp.plan_unit("u", t, pat).queries == ()
    t2 = "Department of Endocrinology Peking Union Medical College Hospital Beijing China"
    assert [q.text for q in rp.plan_unit("v", t2, pat, leads).queries] == [
        "Peking Union Medical College Hospital Beijing China"
    ]
    fake = Fake({"University of Toronto, Toronto, ON, Canada": body(item(TORONTO, 0.95, True))})
    plans = [rp.plan_unit("u", t, pat, leads)]
    client = client_for(tmp_path, fake)
    rp.run_pass2(client, plans, [])
    lines, _ = ror.read_archive(client.archive.path)
    rows, det = rp.build_rows(plans, lines, {}, pattern=pat)
    assert fake.queries() == ["University of Toronto, Toronto, ON, Canada"]
    assert rows[0]["status"] == "matched" and rows[0]["ror_id"] == "03dbr7087"
    assert det[0]["accepted_segment"] == "University of Toronto"
    assert "subunit_tail" in det[0]["risk_flags"].split("|")
    assert json.loads(det[0]["segment_leads"])[0] == "Department of Medicine"


def test_a_sub_unit_name_holding_a_term_still_skips_its_segment(pat, leads):
    t = "Department of Hospital Medicine, Mayo Clinic, Rochester, MN, USA"
    p = rp.plan_unit("u", t, pat, leads)
    assert p.segments[0].kind == "subunit"
    assert [q.text for q in p.queries] == ["Mayo Clinic, Rochester, MN, USA"]
    assert rp.is_subunit_phrase("Department of Hospital Medicine", pat, leads)
    # comma-less, the institution after the known name is queried
    t2 = "Department of Hospital Medicine Mayo Clinic, Rochester, MN, USA"
    assert [q.text for q in rp.plan_unit("v", t2, pat, leads).queries] == [
        "Mayo Clinic, Rochester, MN, USA"
    ]
    # a tail made only of terms names no institution: "School of Medicine"
    t3 = "Department of Medicine School of Medicine, Boston, MA, USA"
    assert rp.plan_unit("w", t3, pat, leads).queries == ()
    # "and", "at", "of", "the" between the name and the institution are dropped
    t4 = "Department of Medicine at the Mayo Clinic, Rochester, MN, USA"
    assert rp.plan_unit("x", t4, pat, leads).queries[0].segment == "Mayo Clinic"
    # an abbreviated lead is the same phrase
    t5 = "Dept. of Hospital Medicine, Mayo Clinic, Rochester, MN, USA"
    assert rp.plan_unit("y", t5, pat, leads).segments[0].kind == "subunit"


def test_a_company_keeps_its_legal_suffix(pat):
    cases = {
        "Glytec, Inc., Greenville, SC, USA": ["Glytec, Inc., Greenville, SC, USA"],
        "MEZOO Co., Ltd., Wonju-si 26354, Republic of Korea": [
            "MEZOO Co., Ltd., Republic of Korea"
        ],
        "Tasly Holding Group Co., Ltd., Tianjin, China": [
            "Tasly Holding Group Co., Ltd., Tianjin, China"
        ],
        "Acme Pvt. Ltd., Pune, India": ["Acme Pvt. Ltd., Pune, India"],
    }
    for t, want in cases.items():
        p = rp.plan_unit("u", t, pat)
        assert [q.text for q in p.queries] == want, t
        assert not [q for q in p.queries if rp.is_corporate_suffix(q.segment)]
    # a suffix with nothing before it is never queried alone
    p = rp.plan_unit("v", "Inc., Mayo Clinic, Rochester, MN, USA", pat)
    assert p.segments[0].kind == "other"
    assert [q.text for q in p.queries] == ["Mayo Clinic, Rochester, MN, USA"]


def test_a_later_sites_places_never_join_an_earlier_query(tmp_path, pat):
    t = "A University, Boston, MA, B Hospital, Paris, France"
    assert [q.text for q in rp.plan_unit("u", t, pat).queries] == [
        "A University, Boston, MA", "B Hospital, Paris, France"
    ]
    # places before the organization are not its locations
    t2 = "Boston, Mayo Clinic, Rochester, MN, USA"
    assert [q.text for q in rp.plan_unit("v", t2, pat).queries] == [
        "Mayo Clinic, Rochester, MN, USA"
    ]
    # two sites in different countries: nothing is sent
    t3 = (
        "Department of X, Kaohsiung Medical University, Kaohsiung, Taiwan and University of "
        "Central Florida, Orlando, FL, USA"
    )
    p = rp.plan_unit("w", t3, pat)
    assert p.site.multi_site and p.blocked == "multi_site"
    assert p.queries[0].text == "Kaohsiung Medical University, Kaohsiung"
    fake = Fake()
    rows, det, stats, _ = run(tmp_path, fake, [("w", t3)], pat)
    assert fake.sent == [] and stats.sent == 0
    assert rows["w"]["status"] == "not_queried" and det["w"]["why_code"] == "multi_site"
    assert rows["w"]["country_check"] == "not_checked"


def test_towns_named_after_a_college_are_places(pat):
    for t, want in {
        "Texas A&M University, College Station, TX, USA": [
            "Texas A&M University, College Station, TX, USA"
        ],
        "Pennsylvania State University, University Park, PA, USA": [
            "Pennsylvania State University, University Park, PA, USA"
        ],
        "University of Maryland School of Public Health, College Park, MD, United States": [
            "University of Maryland School of Public Health, College Park, MD, United States"
        ],
    }.items():
        p = rp.plan_unit("u", t, pat)
        assert [q.text for q in p.queries] == want, t
        assert p.segments[1].kind == "location"


# ------------------------------------------------------------------------- review faults: answers


ALPHA = org("01alpha01", "Alpha Hospital")
BETA = org("02beta002", "Beta University")
TWO_ORGS = "Alpha Hospital, Beta University, Boston, MA, USA"
QA, QB = "Alpha Hospital, Boston, MA, USA", "Beta University, Boston, MA, USA"


def test_a_final_4xx_on_every_segment_is_an_error(tmp_path, pat):
    fake = Fake(fail={QA: 400, QB: 414})
    rows, det, _, _ = run(tmp_path, fake, [("u", TWO_ORGS)], pat)
    assert fake.queries() == [QA, QB]
    r = rows["u"]
    assert r["status"] == "error" and r["error"] == "segment 1: HTTP 400; segment 2: HTTP 414"
    assert det["u"]["why_code"] == "http_4xx" and r["country_check"] == "not_checked"
    # a 4xx beside an answer with items: unresolved, as before
    fake = Fake({QB: body(item(BETA, 0.6, False))}, fail={QA: 400})
    rows, det, _, _ = run(tmp_path / "b", fake, [("u", TWO_ORGS)], pat)
    assert rows["u"]["status"] == "unresolved" and det["u"]["why_code"] == "no_chosen_item"


def test_the_leftmost_answer_gives_the_unresolved_rows_top_candidate(tmp_path, pat):
    fake = Fake({QA: body(item(ALPHA, 0.7, False)), QB: body(item(BETA, 0.8, False))})
    rows, _, _, _ = run(tmp_path / "a", fake, [("u", TWO_ORGS)], pat)
    assert rows["u"]["status"] == "unresolved" and rows["u"]["top_candidate_id"] == "01alpha01"
    # a chosen record the country check rejected leads, also when it is not the leftmost answer
    fake = Fake({QA: body(item(CMU_CN, 0.9, True)), QB: body(item(BETA, 0.8, False))})
    rows, det, _, _ = run(tmp_path / "b", fake, [("u", TWO_ORGS)], pat)
    assert rows["u"]["top_candidate_id"] == "00v408z34" and rows["u"]["country_check"] == "fail"
    fake = Fake({QA: body(), QB: body(item(BETA, 0.8, False))})
    rows, _, _, _ = run(tmp_path / "c", fake, [("u", TWO_ORGS)], pat)
    assert rows["u"]["top_candidate_id"] == "02beta002"  # the leftmost answer with items


def test_a_200_is_never_overridden_by_a_later_final_4xx():
    ok = {"kind": "affiliation", "key": "q", "status_code": 200, "body": body()}
    bad = {"kind": "affiliation", "key": "q", "status_code": 400, "body": None}
    later_ok = {**ok, "body": body(item(MAYO, 0.9, True))}
    assert rp.final_answers([ok, bad])["q"] is ok
    assert rp.final_answers([bad, ok])["q"] is ok
    assert rp.final_answers([ok, later_ok])["q"] is later_ok
    retried = {**bad, "status_code": 503}
    assert "q" not in rp.final_answers([retried])


def test_an_email_address_anywhere_in_the_text_blocks_the_unit(tmp_path, pat):
    t = "someone@example.org, Mayo Clinic, Rochester, MN, USA"
    p = rp.plan_unit("u", t, pat)
    assert p.queries and not [q for q in p.queries if ror.has_email(q.text)]
    assert p.blocked == "email_not_sent"
    fake = Fake()
    rows, _, stats, _ = run(tmp_path, fake, [("u", t)], pat)
    assert fake.raw == [] and stats.sent == 0 and rows["u"]["status"] == "error"


def test_a_query_the_first_round_already_answered_is_not_sent_again(tmp_path, pat):
    t = "Mayo Clinic, Rochester, MN, USA"
    p = rp.plan_unit("u", t, pat, first_round_query=t)
    assert p.blocked == "same_as_first_round"
    fake = Fake({t: body(item(MAYO, 0.9, True))})
    plans = [p]
    client = client_for(tmp_path, fake)
    stats, _ = rp.run_pass2(client, plans, [])
    assert stats.sent == 0 and fake.sent == []
    rows, det = rp.build_rows(plans, [], {})
    assert rows[0]["status"] == "not_queried" and det[0]["why_code"] == "same_as_first_round"
    # a different first-round text (or none, after a first-round error) is no reason to skip
    assert rp.plan_unit("u", t, pat, first_round_query="Mayo Clinic").blocked == ""
    assert rp.plan_unit("u", t, pat).blocked == ""


def test_make_plans_skips_only_after_a_first_round_answer_without_a_chosen_item(toy, sp):
    units = pd.DataFrame({"unit_id": ["a", "b", "c"],
                          "unit_text": ["Mayo Clinic, Rochester, MN, USA"] * 3})
    first = pd.DataFrame({"unit_id": ["a", "b", "c"],
                          "status": ["unresolved", "no_candidates", "error"]})
    plans, _, rec = toy.l3b.make_plans(units, sp, first)
    assert [x.blocked for x in plans] == ["same_as_first_round", "same_as_first_round", ""]
    assert rec["n"] == 1  # the toy's units hold "Department of Medicine" alone three times


def test_risk_flags_of_accepted_matches(pat, leads):
    def flags(text, rank=1):
        p = rp.plan_unit("u", text, pat, leads)
        return rp.risk_flags(p, p.queries[rank - 1], pat)

    assert flags("Department of Medicine University of Toronto, Toronto, ON, Canada") == [
        "subunit_tail"
    ]
    assert flags("Faculty of Medicine, Brazil") == ["generic_segment"]
    assert flags("Glytec, Inc., Greenville, SC, USA") == ["corporate"]
    # a listed phrase in another language is a sub-unit lead now (refinement (a)): the flag is
    # left for the department words the list does not hold
    assert flags("Klinik für Innere Medizin, Klinikum Rechts, Munich, Germany") == []
    assert flags("Klinik und Poliklinik fur Augenheilkunde, Universitatsklinikum "
                 "Hamburg-Eppendorf, Hamburg, Deutschland") == ["non_english_lead"]
    assert flags("Center for Diabetes Research, Mayo Clinic, Rochester, MN, USA") == [
        "center_first"
    ]
    assert flags("Center for Diabetes Research, Rochester, MN, USA") == []
    assert flags(
        "Key Laboratory of Diabetes Immunology of Ministry of Education, Central South "
        "University, Changsha, China"
    ) == ["key_laboratory"]
    assert flags(TWO_ORGS, rank=2) == ["later_segment"]


# ------------------------------------------------------------------------- review faults: script


def test_match_refuses_a_unit_table_other_than_the_first_rounds(toy):
    toy.units.chmod(0o644)
    u = pd.read_parquet(toy.units)
    u.loc[0, "unit_text"] = u.loc[0, "unit_text"] + " "
    u.to_parquet(toy.units, index=False)
    with pytest.raises(SystemExit, match="unit table differs"):
        toy.l3b.main(["match", "--set", "pilot"])
    assert toy.fake.sent == []


def test_the_manifest_is_published_last(toy):
    order = []
    real = toy.l3b.os.replace

    def spy(a, b):
        order.append(Path(b).name)
        return real(a, b)

    toy.mp.setattr(toy.l3b.os, "replace", spy)
    toy.l3b.main(["match", "--set", "pilot"])
    tables = ["matches_pass2_pilot.parquet", "pass2_details_pilot.parquet",
              "unmatched_after_pass2_pilot.txt"]
    assert order[-4:] == [*tables, "match_pass2_pilot_manifest.json"]
    order.clear()
    toy.l3b.main(["report", "--set", "pilot"])
    assert order[-1] == "pass2_pilot_report.md" and order[-2] == "pass2_pilot_report.json"


def test_the_report_frame_is_the_random_sample(toy):
    toy.l3b.main(["match", "--set", "pilot"])
    toy.l3b.main(["report", "--set", "pilot"])
    rec = toy.records
    random_in = [u for u in UNIT_TEXTS if FIRST_STATUS[u] != "matched" and SAMPLE[u] == "random"]
    by_period = pd.read_csv(rec / "pass2_pilot_by_period.csv")
    assert by_period["units"].sum() == len(random_in) == 6
    assert by_period["accepted"].sum() == 3  # u01, u04, u06; u08 is in the common sample
    by_country = pd.read_csv(rec / "pass2_pilot_by_country.csv")
    assert by_country["units"].sum() == 6 and by_country["accepted"].sum() == 3
    comb = pd.read_csv(rec / "pass2_pilot_combined.csv")
    frame = comb.loc[comb["sample"].eq("frame") & comb["group"].eq("all")].iloc[0]
    assert frame["units"] == 7  # every random unit of the first round, u07 included
    overall = pd.read_csv(rec / "pass2_pilot_overall.csv").set_index("sample")
    assert overall.loc["random", "units"] == 6 and overall.loc["common", "units"] == 2
    assert overall.loc["random", "units_sent"] == 4  # u03, u05, u09 send nothing
    risk = pd.read_csv(rec / "pass2_pilot_by_risk.csv").set_index("flag")
    assert list(risk.index) == [*rp.RISK_FLAGS, "none"] and risk["units"].sum() >= 3


def test_an_archive_line_of_another_run_stops_the_write(toy):
    toy.fake.fail = {"Mayo Clinic, Rochester, MN, USA": 503}
    with pytest.raises(SystemExit, match="status error or a problem"):
        toy.l3b.main(["match", "--set", "pilot"])
    archive = toy.ror_dir / "archive_pass2_pilot.jsonl"
    with archive.open("a") as f:
        f.write(json.dumps({"kind": "affiliation", "key": "x", "status_code": 200,
                            "body": body(), "run_id": "another-run"}) + "\n")
    toy.fake.fail = {}
    with pytest.raises(SystemExit, match="do not carry this run's id"):
        toy.l3b.main(["match", "--set", "pilot"])
    assert not (toy.records / "match_pass2_pilot_manifest.json").exists()


# ------------------------------------------------------------------------- the pilot gate


def test_the_full_set_refuses_without_an_accepting_gate(toy):
    write_all_first(toy)
    with pytest.raises(SystemExit, match="gate.json is missing"):
        toy.l3b.main(["match", "--set", "all"])
    f = judge_pilot(toy)
    toy.l3b.main(["gate", "--set", "pilot", "--verdicts", str(f), "--decision", "reject"])
    with pytest.raises(SystemExit, match="'reject', not accept"):
        toy.l3b.main(["match", "--set", "all"])
    assert not (toy.ror_dir / "archive_pass2_all.jsonl").exists()
    with pytest.raises(SystemExit, match="written once"):
        toy.l3b.main(["gate", "--set", "pilot", "--verdicts", str(f), "--decision", "accept"])


def test_the_gate_speaks_only_for_the_items_and_rules_judged(toy, monkeypatch):
    write_all_first(toy)
    f = judge_pilot(toy, ["correct", "correct", "correct", "unsure"])
    toy.l3b.main(["gate", "--set", "pilot", "--verdicts", str(f), "--decision", "accept"])
    g = json.loads((toy.records / "pass2_pilot_gate.json").read_text())
    assert g["verdict_counts"] == {"correct": 3, "wrong_level": 0, "wrong_institution": 0,
                                   "unsure": 1}
    assert g["precision"]["correct_of_all_items"]["rate"] == 0.75
    assert g["precision"]["correct_of_items_not_unsure"]["rate"] == 1.0
    assert oct(mode(toy.records / "pass2_pilot_gate.json")) == "0o444"
    real = geo.table_sha256
    monkeypatch.setattr(geo, "table_sha256", lambda: "changed")
    with pytest.raises(SystemExit, match="country_tables_sha256 differ from the pilot"):
        toy.l3b.main(["match", "--set", "all"])
    monkeypatch.setattr(geo, "table_sha256", real)
    items = toy.records / "pass2_pilot_judge_items.json"
    items.chmod(0o644)
    items.write_text(items.read_text().replace('"n_items"', '"n_items" ', 1))
    with pytest.raises(SystemExit, match="judge items as written"):
        toy.l3b.main(["match", "--set", "all"])


def test_the_gate_needs_one_valid_verdict_per_item(toy):
    f = judge_pilot(toy)
    v = pd.read_csv(f)
    v.iloc[:-1].to_csv(f, index=False)
    with pytest.raises(SystemExit, match="one for one"):
        toy.l3b.main(["gate", "--set", "pilot", "--verdicts", str(f), "--decision", "accept"])
    v.assign(verdict="fine").to_csv(f, index=False)
    with pytest.raises(SystemExit, match="are not among"):
        toy.l3b.main(["gate", "--set", "pilot", "--verdicts", str(f), "--decision", "accept"])
    assert not (toy.records / "pass2_pilot_gate.json").exists()


def run_all(toy):
    """The pilot, its gate (accept) and the full set's second pass."""
    write_all_first(toy)
    f = judge_pilot(toy)
    toy.l3b.main(["gate", "--set", "pilot", "--verdicts", str(f), "--decision", "accept"])
    toy.l3b.main(["match", "--set", "all"])


def test_judge_items_for_the_full_set_are_a_seeded_blind_stratified_sample(toy, tmp_path_factory):
    """Refinement (d): per_stratum, seed and strata come from the settings; the items show the
    unit text and the matched record only."""
    run_all(toy)
    with pytest.raises(SystemExit, match="differ from the decided full_set_check"):
        toy.l3b.main(["judge-items", "--set", "all", "--per-stratum", "1"])
    with pytest.raises(SystemExit, match="differ from the decided full_set_check"):
        toy.l3b.main(["judge-items", "--set", "all", "--seed", "11"])
    with pytest.raises(SystemExit, match="with --set all only"):
        toy.l3b.main(["judge-items", "--set", "pilot", "--seed", "1"])
    outs = [tmp_path_factory.mktemp(f"j{i}") for i in range(2)]
    toy.l3b.main(["judge-items", "--set", "all", "--out", str(outs[0])])
    toy.l3b.main(["judge-items", "--set", "all", "--per-stratum", "40", "--seed", "20261233",
                  "--out", str(outs[1])])
    a, b = (json.loads((o / "pass2_all_judge_items.json").read_text()) for o in outs)
    assert a == b  # seeded, and the settings' values whether given or not
    # the decided seed itself (the review: a draw with seed + 1 passed every test)
    t = pd.read_parquet(toy.ror_dir / "matches_pass2_all.parquet")
    det = pd.read_parquet(toy.ror_dir / "pass2_details_all.parquet")
    acc = (t.loc[t["status"].eq("matched"), ["unit_id"]]
           .merge(det[["unit_id", "risk_flags"]], on="unit_id").sort_values("unit_id"))
    picked, _ = toy.l3b.stratified_sample(acc, 40, 20261233, [*rp.RISK_FLAGS, "none"])
    assert [i["unit_id"] for i in a["items"]] == [u for u, _ in picked]
    assert [i["item"] for i in a["items"]] == [1, 2, 3, 4]
    man = json.loads((outs[0] / "pass2_all_judge_items_manifest.json").read_text())
    s = man["sampling"]
    assert s["seed"] == 20261233 and s["per_stratum"] == 40
    assert s["strata_order"] == [*rp.RISK_FLAGS, "none"]
    assert s["inclusion_counts"]["later_segment"] == {
        "accepted": 1, "pool_after_earlier_strata": 1, "drawn_for_stratum": 1,
        "drawn_holding_stratum": 1}
    assert s["inclusion_counts"]["none"]["drawn_for_stratum"] == 3
    assert a["n_items"] == 4 and sorted(man["item_strata"].values()) == [
        "later_segment", "none", "none", "none"]
    assert man["judge_model"] == "claude-opus-5-5" and man["full_set_check"]["threshold"] == 0.9
    first = a["items"][0]
    assert set(first) == {"item", "unit_id", "unit_text", "matched_record"}
    assert set(first["matched_record"]) == {"name", "country_code", "country_name", "city",
                                            "types", "parent_names"}
    by_unit = {i["unit_id"]: i["matched_record"] for i in a["items"]}
    assert by_unit["u06"]["name"] == "Stanford Medicine"
    assert by_unit["u06"]["parent_names"] == ["Stanford University"]
    assert by_unit["u04"]["parent_names"] == []
    blob = json.dumps(a).lower()  # blind: no stratum, flag, route, score, segment or query
    assert not [w for w in (*rp.RISK_FLAGS, "stratum", "second_pass", "second pass", "score",
                            "query", "segment", "chosen", "method") if w in blob]


def test_the_stratified_draw_takes_a_unit_once_in_the_settings_order(l3b):
    acc = pd.DataFrame({
        "unit_id": [f"u{i:02d}" for i in range(10)],
        "risk_flags": ["center_first|later_segment", "center_first", "later_segment",
                       "later_segment", "", "", "", "corporate|later_segment", "corporate", ""],
    })
    strata = [*rp.RISK_FLAGS, "none"]
    picked, counts = l3b.stratified_sample(acc, 2, 7, strata)
    again, _ = l3b.stratified_sample(acc, 2, 7, strata)
    assert picked == again
    units = [u for u, _ in picked]
    assert len(units) == len(set(units))  # a unit is drawn once
    assert counts["corporate"] == {"accepted": 2, "pool_after_earlier_strata": 2,
                                   "drawn_for_stratum": 2, "drawn_holding_stratum": 2}
    # corporate and center_first (earlier in the order) took u07 and u00, so later_segment
    # draws from the other two; all four of its units are drawn
    assert counts["later_segment"] == {"accepted": 4, "pool_after_earlier_strata": 2,
                                       "drawn_for_stratum": 2, "drawn_holding_stratum": 4}
    assert dict(picked)["u00"] == "center_first" and dict(picked)["u07"] == "corporate"
    assert counts["none"]["accepted"] == 4 and counts["none"]["drawn_for_stratum"] == 2
    assert counts["subunit_tail"] == {"accepted": 0, "pool_after_earlier_strata": 0,
                                      "drawn_for_stratum": 0, "drawn_holding_stratum": 0}
    # pinned with the decided seed (the review: the seed was not pinned by any test)
    decided, _ = l3b.stratified_sample(acc, 2, 20261233, strata)
    assert decided == [("u05", "none"), ("u06", "none"), ("u01", "center_first"),
                       ("u07", "corporate"), ("u02", "later_segment"), ("u00", "center_first"),
                       ("u08", "corporate"), ("u03", "later_segment")]
    assert l3b.stratified_sample(acc, 2, 20261234, strata)[0] != decided


# ------------------------------------------------------------------------- refinement (a)
# Decided 27 Nov 2026 (second_pass.refinements.subunit_phrases_other_languages), after the review
# found department words in other languages queried alone: "Clinic of Endocrinology, ..." sent
# "Clinic of Endocrinology, Stockholm, Sweden"; "Klinik fur Augenheilkunde, Universitatsklinikum
# Freiburg, ..." sent "Klinik fur Augenheilkunde, Freiburg, Deutschland". All strings are unit
# texts of the unit table.


def test_the_code_applies_the_other_language_phrases_the_settings_list(sp):
    listed = sp["refinements"]["subunit_phrases_other_languages"]
    assert rp.settings_other_language_phrases(listed) == rp.SUBUNIT_PHRASES_OTHER_LANGUAGES


@pytest.mark.parametrize(
    "seg",
    [
        "Clinic of Diabetology",
        "Clinic for Diagnostic and Interventional Radiology",
        "Klinik für Innere Medizin",
        "Klinik fur Augenheilkunde",       # the unit table's ASCII form
        "Klinik fuer Augenheilkunde",      # the German transliteration of ü
        "Klinika Chirurgii Ogolnej",
        "Servicio de Oftalmologia",
        "Servico de Neurologia",           # Serviço without its cedilla
        "Serviço de Neurologia",
        "Service de psychiatrie adultes",
        "Service d'Ophtalmologie",
        "Service d’Ophtalmologie",         # the typographic apostrophe
        "Unidad de Innovacion Clinica",
        "Unidade de Investigacao",
        "Unite de Chronobiologie Theorique",
        "Unité de Chronobiologie",
        "Departamento de Farmacologia",
        "Departement de medecine generale",
        "Département d'Endocrinologie",    # Departement with its accent
        "Departement Biomedizin",
        "Dipartimento di Informatica",
        "Abteilung fur Epidemiologie",
        "Divisione di Endocrinologia",
        "Reparto di Diabetologia",
        "1 Servicio de Endocrinologia",    # leading non-letters aside
        "La Unidad de Diabetes",           # an article aside
        "El Servicio de Endocrinologia",
        "Il Dipartimento di Medicina",
        "l'Unité de Recherche",
        "The Clinic of Endocrinology",
    ],
)
def test_department_words_in_other_languages_are_sub_unit_leads(seg, pat):
    assert rp.opens_with_other_language_phrase(seg), seg
    assert rp.is_subunit_phrase(seg, pat), seg


@pytest.mark.parametrize(
    "seg",
    [
        "Klinikum Rechts der Isar",                     # Klinik inside a word
        "Klinik und Poliklinik fur Augenheilkunde",     # not "Klinik für"
        "Clinical Center of Serbia",                    # Clinic inside a word
        "Departementale Recherche",
        "Abteilung Klinische Endokrinologie",           # "Abteilung" without "für"
        "Servicio Andaluz de Salud",
        "Mayo Clinic",
    ],
)
def test_other_words_are_not_the_listed_leads(seg):
    assert not rp.opens_with_other_language_phrase(seg), seg


def test_a_department_word_in_another_language_is_never_queried_alone(pat):
    t = ("Clinic of Endocrinology, Metabolism and Diabetes, Department of Medicine, Karolinska "
         "Hospital Huddinge, Stockholm, Sweden")
    p = rp.plan_unit("u", t, pat)
    assert p.segments[0].kind == "subunit"
    assert [q.text for q in p.queries] == ["Karolinska Hospital Huddinge, Stockholm, Sweden"]
    t2 = "Klinik fur Augenheilkunde, Universitatsklinikum Freiburg, Freiburg, Deutschland"
    p2 = rp.plan_unit("v", t2, pat)
    assert p2.segments[0].kind == "subunit" and p2.blocked == "no_org_segment"
    t3 = ("Clinic for Diagnostic and Interventional Radiology, Heidelberg University Hospital, "
          "Heidelberg, Germany")
    assert [q.text for q in rp.plan_unit("w", t3, pat).queries] == [
        "Heidelberg University Hospital, Heidelberg, Germany"
    ]
    t4 = "Klinik fur Augenheilkunde, Klinikum Chemnitz gGmbH, Flemmingstrasse 2, 09116, Chemnitz, "\
         "Deutschland"
    p4 = rp.plan_unit("x", t4, pat)
    assert p4.segments[0].kind == "subunit" and p4.queries[0].segment == "Klinikum Chemnitz gGmbH"


def test_the_institution_after_a_department_name_in_another_language_is_queried(pat):
    texts = [
        "Servicio de Endocrinologia, Hospital Universitario La Paz, Madrid, Spain",
        "Servicio de Endocrinologia, Hospital del Mar, Barcelona, Spain",
        "Klinik fur Augenheilkunde, Universitatsklinikum Bonn, Bonn, Deutschland",
        "Klinik fur Augenheilkunde, Klinikum Chemnitz gGmbH, Chemnitz, Deutschland",
    ]
    leads = rp.lead_vocabulary(texts, pat)
    assert {"servicio de endocrinologia", "klinik fur augenheilkunde"} <= leads
    t = "Servicio de Endocrinologia Hospital General de Cuenca, Cuenca, Spain"
    p = rp.plan_unit("u", t, pat, leads)
    assert p.segments[0].lead == "Servicio de Endocrinologia"
    assert [q.text for q in p.queries] == ["Hospital General de Cuenca, Spain"]  # Cuenca: not
    # a place the parser lists, so not a location segment
    assert rp.risk_flags(p, p.queries[0], pat) == ["subunit_tail"]  # not non_english_lead
    # without the known name the segment stays a sub-unit phrase
    assert rp.plan_unit("u", t, pat).queries == ()


def test_non_english_lead_marks_only_leads_the_list_does_not_hold(pat):
    def flags(text):
        p = rp.plan_unit("u", text, pat)
        return rp.risk_flags(p, p.queries[0], pat)

    assert "non_english_lead" in rp.RISK_FLAGS
    assert flags("Medizinische Klinik I (Schwerpunkt Kardiologie), Havelland Kliniken GmbH, "
                 "Ketziner Strasse 21, 14641, Nauen, Deutschland") == ["non_english_lead"]
    assert flags("Klinik und Poliklinik fur Augenheilkunde, Universitatsklinikum Leipzig, "
                 "Leipzig, Deutschland") == ["non_english_lead"]
    # a listed phrase is a sub-unit lead, never an organization segment, and the flag does not
    # mark it even if a query's segment opened with it
    for phrase in rp.SUBUNIT_PHRASES_OTHER_LANGUAGES:
        seg = f"{phrase} Medicina Hospital"
        p = rp.plan_unit("v", f"{seg}, Rochester, MN, USA", pat)
        assert p.segments[0].kind == "subunit" and p.queries == (), seg
        assert "non_english_lead" not in rp.risk_flags(p, rp.Query(1, 0, seg, seg, ()), pat)


# ------------------------------------------------------------------------- refinement (b)
# Decided 27 Nov 2026 (second_pass.refinements.group_rule), after the review found hospital
# groups never queried: "Ireland East Hospital Group, Dublin, Ireland" had no organization
# segment because its last word is Group.


def test_a_group_holding_an_organization_term_is_queried(pat):
    cases = {
        "Ireland East Hospital Group, Dublin, Ireland": [
            "Ireland East Hospital Group, Dublin, Ireland"
        ],
        "Aier Institute of Optometry and Vision Science, Aier Eye Hospital Group, Changsha, "
        "China": [
            "Aier Institute of Optometry and Vision Science, Changsha, China",
            "Aier Eye Hospital Group, Changsha, China",
        ],
        "University of Michigan Medical Group, Ann Arbor, MI, USA": [
            "University of Michigan Medical Group, Ann Arbor, MI, USA"
        ],
        "Department of Medicine, NU-Hospital Group, Uddevalla, Sweden": [
            "NU-Hospital Group, Sweden"  # Uddevalla: not a place the parser lists
        ],
    }
    for t, want in cases.items():
        assert [q.text for q in rp.plan_unit("u", t, pat).queries] == want, t
    # a research group is a sub-unit phrase: the institution after it is queried
    t = "Diabetes Research Group, Swansea University, Swansea SA2 8PP, UK"
    p = rp.plan_unit("v", t, pat)
    assert p.segments[0].kind == "subunit"
    assert [q.text for q in p.queries] == ["Swansea University, Swansea SA2 8PP, UK"]
    for seg in ("Diabetes Research Group (DRG)",
                "Cardiovascular and Nutrition Research Group (REGICOR Study Group)",
                "Group of Applied AI and Data Science",
                "Health Inequalities Research Group (GREDS-EMCONET)"):
        assert rp.is_group_subunit(seg, pat) and rp.is_subunit_phrase(seg, pat), seg
    assert not rp.is_group("Group Health Research Institute")


def test_the_group_rule_is_not_fooled_by_the_word_group_or_a_term_inside_a_word(sp, pat):
    # a term inside another word is no term
    for seg in ("Hospitality Research Group", "Collegeville Research Group",
                "Lincoln Diabetes Research Group", "Councilman Research Group"):
        assert rp.group_terms(seg, pat) == [] and rp.is_group_subunit(seg, pat), seg
    # a term list holding "group" (or "the group") would not make a group an organization
    with_group = rp.term_pattern([*sp["organization_terms"], "group", "the group"])
    assert rp.org_terms_in("Diabetes Research Group", with_group) == ["Group"]
    assert rp.group_terms("Diabetes Research Group", with_group) == []
    assert rp.is_group_subunit("The Group of Diabetes Studies", with_group)
    assert rp.group_terms("Aier Eye Hospital Group", with_group) == ["Hospital"]


def test_a_group_holding_a_term_may_be_the_institution_after_a_department_name(pat, leads):
    t = "Department of Medicine NU Hospital Group, Uddevalla, Sweden"
    p = rp.plan_unit("u", t, pat, leads)
    assert p.segments[0].lead == "Department of Medicine"
    assert [q.text for q in p.queries] == ["NU Hospital Group, Sweden"]
    t2 = "Department of Medicine Diabetes Research Group, Uddevalla, Sweden"
    assert rp.plan_unit("v", t2, pat, leads).queries == ()


# ------------------------------------------------------------------------- refinement (c)
# Decided 27 Nov 2026 (second_pass.refinements.country_check_reading): the site's country.


def test_the_country_check_is_the_site_names_country_reading(tmp_path, pat, monkeypatch):
    assert rp.COUNTRY_CHECK == "geography_v2.site_names_country"
    calls = []
    real = geo.site_names_country

    def spy(text, code, **kw):
        calls.append(kw)
        return real(text, code, **kw)

    monkeypatch.setattr(geo, "site_names_country", spy)
    t = "Department of Health Services Administration, China Medical University, Taichung, Taiwan"
    fake = Fake({"China Medical University, Taichung, Taiwan": body(item(CMU_TW, 0.9, True))})
    rows, _, _, _ = run(tmp_path, fake, [("u", t)], pat)
    assert rows["u"]["status"] == "matched"
    assert calls and all(c == {"include_subdivisions": True, "include_cities": False}
                         for c in calls)


@pytest.mark.parametrize(
    "text, passes, fails",
    [
        # the site's country by name; another country the text names does not count
        ("China Medical University, Taichung, Taiwan", ["TW"], ["CN"]),
        ("New York University Abu Dhabi, Abu Dhabi, UAE", ["AE"], ["US"]),
        ("China-Japan Friendship Hospital, Beijing, China", ["CN"], ["JP"]),
        # a state or province names the site's country, with or without a postal code
        ("Harvard Medical School, Boston, MA", ["US"], []),
        ("Department of Medicine, Stanford University School of Medicine, Palo Alto, "
         "California 94303", ["US"], []),
        ("Department of Medicine University of Toronto, Toronto, ON, Canada", ["CA"], ["US"]),
        # a city alone does not
        ("Harvard Medical School, Boston", [], ["US"]),
        ("Diabetes Centre, Admiralty Medical Centre", [], ["HK", "GB"]),
    ],
)
def test_the_site_country_check_on_real_strings(text, passes, fails):
    for c in passes:
        assert rp.site_country_check(text, c), (text, c)
    for c in fails:
        assert not rp.site_country_check(text, c), (text, c)
    assert rp.country_site(text).possible == bool(passes)


def test_a_unit_naming_two_sites_in_different_countries_goes_to_the_web_search(tmp_path, pat):
    units = [
        ("a", "Department of Computer Science, Aalto University, Espoo, Finland; Fujitsu "
              "Limited, Japan"),
        ("b", "Department of Endocrinology, Agha Khan University, Karachi, Pakistan, India"),
    ]
    for _, t in units:
        p = rp.plan_unit("x", t, pat)
        assert p.queries and p.site.multi_site and p.blocked == "multi_site", t
    fake = Fake()
    rows, det, stats, _ = run(tmp_path, fake, units, pat)
    assert fake.sent == [] and stats.sent == 0  # not sent
    for u in ("a", "b"):
        assert rows[u]["status"] == "not_queried" and rows[u]["unmatched"]
        assert det[u]["why_code"] == "multi_site"


# ------------------------------------------------------------------------- settings
# The load checks of the refinements block: a list or rule the code does not apply is refused.


@pytest.mark.parametrize(
    "old, new, match",
    [
        ("Divisione di, Reparto di]", "Divisione di]", "sub-unit phrases in other languages"),
        ("Klinik für, Klinika", "Klinik fur, Klinika", "sub-unit phrases in other languages"),
        ("unless it also holds an organization term", "unless it holds a term",
         "group_rule does not read"),
        ("(geography_v2.site_names_country:", "(geography_v2.text_names_country:",
         "country_check_reading does not read"),
        ("sent and goes to the web search", "sent", "country_check_reading does not read"),
        ("verdicts: [correct, wrong_level, wrong_institution, unsure]",
         "verdicts: [correct, wrong, unsure]", "verdicts"),
        ("key_laboratory, later_segment) and none", "later_segment, key_laboratory) and none",
         "strata"),
        ("per_stratum: 40 ", "per_stratum: forty ", "whole numbers"),
        ("threshold: 0.90 ", "threshold: 1.5 ", "threshold"),
        ("kept only if every one of its strata meets", "kept if one of its strata meets",
         "below_threshold does not read"),
    ],
)
def test_refinements_the_code_does_not_apply_are_refused(toy, old, new, match):
    text = DECIDED.read_text()
    assert old in text, old
    bad = toy.root / "bad.yaml"
    bad.write_text(text.replace(old, new, 1))
    with pytest.raises(SystemExit, match=match):
        toy.l3b.load_settings(bad)


def test_the_full_set_check_settings_are_the_decided_ones(l3b):
    sp_, _ = l3b.load_settings()
    fs = l3b.full_set_settings(sp_)
    assert fs["per_stratum"] == 40 and fs["seed"] == 20261233 and fs["threshold"] == 0.9
    assert fs["strata"] == [*rp.RISK_FLAGS, "none"] and fs["verdicts"] == l3b.VERDICT_OPTIONS
    assert fs["reader_model"] == "claude-opus-5-5"


# ------------------------------------------------------------------------- refinement (d): check


def write_csv(path, rows):
    pd.DataFrame(rows, columns=["item", "unit_id", "verdict"]).to_csv(path, index=False)
    return path


def readers_for(toy, items, b_differs=None, settle=None, name="v"):
    """Reader A says correct throughout; reader B differs on the units of `b_differs` (unit ->
    verdict); the settling file answers those items (unit -> verdict)."""
    b_differs, settle = b_differs or {}, settle or {}
    d = toy.root / name
    d.mkdir()
    a = write_csv(d / "a.csv", [(i["item"], i["unit_id"], "correct") for i in items])
    b = write_csv(d / "b.csv", [(i["item"], i["unit_id"], b_differs.get(i["unit_id"], "correct"))
                                for i in items])
    s = write_csv(d / "s.csv", [(i["item"], i["unit_id"], settle[i["unit_id"]]) for i in items
                                if i["unit_id"] in settle])
    return a, b, s


def all_items(toy):
    return json.loads((toy.records / "pass2_all_judge_items.json").read_text())["items"]


def test_the_check_rejects_the_strata_below_the_threshold_and_writes_once(toy):
    run_all(toy)
    toy.l3b.main(["judge-items", "--set", "all"])
    items = all_items(toy)
    # the readers disagree on u08 (later_segment); the settling reading says wrong_institution
    a, b, s = readers_for(toy, items, {"u08": "wrong_level"}, {"u08": "wrong_institution"})
    toy.l3b.main(["check", "--set", "all", "--reader-a", str(a), "--reader-b", str(b),
                  "--settling", str(s)])
    t = pd.read_parquet(toy.ror_dir / "matches_pass2_all_checked.parquet")
    before = pd.read_parquet(toy.ror_dir / "matches_pass2_all.parquet")
    assert list(t.columns) == [*before.columns, "check_stratum_result"]
    assert list(before.columns) == rp.MATCH_COLUMNS
    got = dict(zip(t["unit_id"], t["status"], strict=True))
    assert got["u08"] == "rejected_by_check"
    assert {got[u] for u in ("u01", "u04", "u06")} == {"matched"}
    row = t.set_index("unit_id").loc["u08"]
    assert row["unmatched"] and row["ror_id"] == "00f1zfq44"  # the record kept, for the record
    assert row["check_stratum_result"] == "later_segment:fail"
    assert t.set_index("unit_id").loc["u01", "check_stratum_result"] == "none:pass"
    assert t.set_index("unit_id").loc["u02", "check_stratum_result"] == ""
    # every column but status, unmatched and the new one is unchanged
    same = [c for c in before.columns if c not in ("status", "unmatched")]
    pd.testing.assert_frame_equal(t[same], before[same])
    ws = (toy.ror_dir / "websearch_input_all.txt").read_text().split()
    left = (toy.ror_dir / "unmatched_after_pass2_all.txt").read_text().split()
    assert ws == sorted({*left, "u08"})
    strata = pd.read_csv(toy.records / "pass2_all_check_report.csv").set_index("stratum")
    assert strata.loc["later_segment", "result"] == "fail"
    assert strata.loc["later_segment", "judged"] == 1
    assert strata.loc["none", "result"] == "pass" and strata.loc["none", "judged"] == 3
    assert strata.loc["subunit_tail", "result"] == "empty"
    m = json.loads((toy.records / "pass2_all_check_manifest.json").read_text())
    assert m["set"] == "all" and m["counts"]["rejected_by_check"] == 1
    assert m["checked_sha256"] == toy.l3b.sha(toy.ror_dir / "matches_pass2_all_checked.parquet")
    assert m["inputs"]["reader_a"]["sha256"] == toy.l3b.sha(a)
    assert m["settings_sha256"] and m["commit"] == "a" * 40
    rep = json.loads((toy.records / "pass2_all_check_report.json").read_text())
    assert rep["verdicts"]["agreement"]["settled"] == 1
    md = (toy.records / "pass2_all_check_report.md").read_text()
    assert "matches_pass2_all_checked.parquet" in md
    outs = toy.l3b.check_outputs(None)
    assert {f.name: oct(mode(f)) for f in outs.values()} == {
        f.name: "0o444" for f in outs.values()}
    with pytest.raises(SystemExit, match="written once"):
        toy.l3b.main(["check", "--set", "all", "--reader-a", str(a), "--reader-b", str(b),
                      "--settling", str(s)])


def test_a_unit_is_kept_only_if_every_one_of_its_strata_meets_the_threshold(toy):
    run_all(toy)
    toy.l3b.main(["judge-items", "--set", "all"])
    items = all_items(toy)
    # one of the three "none" units judged wrong: 2/3 is below 0.90, all three are rejected;
    # u08's stratum (later_segment) passes and it is kept
    a, b, s = readers_for(toy, items, {"u04": "unsure"}, {"u04": "unsure"})
    toy.l3b.main(["check", "--set", "all", "--reader-a", str(a), "--reader-b", str(b),
                  "--settling", str(s)])
    t = pd.read_parquet(toy.ror_dir / "matches_pass2_all_checked.parquet").set_index("unit_id")
    assert t.loc[["u01", "u04", "u06"], "status"].eq("rejected_by_check").all()
    assert t.loc["u08", "status"] == "matched"
    strata = pd.read_csv(toy.records / "pass2_all_check_report.csv").set_index("stratum")
    assert strata.loc["none", "unsure"] == 1 and strata.loc["none", "share_correct"] == 0.6667


def test_a_unit_in_two_strata_needs_both(l3b):
    fs = {"strata": [*rp.RISK_FLAGS, "none"], "threshold": 0.9}
    acc_flags = {"x": ["center_first", "later_segment"], "y": ["later_segment"],
                 "z": ["center_first"]}
    final = pd.DataFrame({"item": [1, 2, 3], "verdict": ["correct", "correct", "wrong_level"]})
    item_flags = {1: acc_flags["x"], 2: acc_flags["y"], 3: acc_flags["z"]}
    rows = l3b.stratum_results(final, item_flags, acc_flags, fs,
                               {1: "center_first", 2: "later_segment", 3: "center_first"})
    res = {r["stratum"]: r["result"] for r in rows}
    assert res["center_first"] == "fail" and res["later_segment"] == "pass"
    # x is in both strata: an item counts in every stratum its unit holds
    assert {r["stratum"]: r["judged"] for r in rows}["later_segment"] == 2
    # for comparison only: the share over the items drawn for the stratum alone
    by = {r["stratum"]: r for r in rows}
    assert (by["later_segment"]["items_drawn_for_stratum"],
            by["later_segment"]["correct_drawn_for_stratum"]) == (1, 1)
    assert by["center_first"]["share_correct_drawn_for_stratum"] == 0.5
    assert by["center_first"]["share_correct"] == 0.5 and by["none"]["result"] == "empty"
    table = pd.DataFrame({"unit_id": ["x", "y", "z", "w"],
                          "status": ["matched", "matched", "matched", "unresolved"],
                          "unmatched": [False, False, False, True]})
    t = l3b.apply_check(table, acc_flags, res).set_index("unit_id")
    assert t["status"].to_dict() == {"x": "rejected_by_check", "y": "matched",
                                     "z": "rejected_by_check", "w": "unresolved"}
    assert t.loc["x", "check_stratum_result"] == "center_first:fail|later_segment:pass"


def test_the_threshold_is_met_at_exactly_ninety_percent(l3b):
    fs = {"strata": ["none"], "threshold": 0.9}
    for k, n, want in ((9, 10, "pass"), (36, 40, "pass"), (27, 30, "pass"), (8, 9, "fail"),
                       (35, 40, "fail")):
        final = pd.DataFrame({"item": range(1, n + 1),
                              "verdict": ["correct"] * k + ["unsure"] * (n - k)})
        flags = {i: ["none"] for i in range(1, n + 1)}
        rows = l3b.stratum_results(final, flags, {f"u{i}": ["none"] for i in range(n)}, fs,
                                   {i: "none" for i in range(1, n + 1)})
        assert rows[0]["result"] == want, (k, n)


def test_the_check_needs_exactly_the_drawn_items_and_the_disagreements(toy):
    run_all(toy)
    toy.l3b.main(["judge-items", "--set", "all"])
    items = all_items(toy)

    def check(a, b, s):
        toy.l3b.main(["check", "--set", "all", "--reader-a", str(a), "--reader-b", str(b),
                      "--settling", str(s)])

    a, b, s = readers_for(toy, items, {"u08": "wrong_level"}, {"u08": "correct"}, "v1")
    write_csv(a, [(i["item"], i["unit_id"], "correct") for i in items[:-1]])
    with pytest.raises(SystemExit, match="Reader A's file: the verdicts do not answer"):
        check(a, b, s)
    a, b, s = readers_for(toy, items, {"u08": "wrong_level"}, {}, "v2")
    with pytest.raises(SystemExit, match="exactly the items the two readers disagree on"):
        check(a, b, s)  # the disagreement is not settled
    a, b, s = readers_for(toy, items, {}, {"u08": "correct"}, "v3")
    with pytest.raises(SystemExit, match="exactly the items the two readers disagree on"):
        check(a, b, s)  # a settling verdict without a disagreement
    a, b, s = readers_for(toy, items, {"u08": "fine"}, {"u08": "correct"}, "v4")
    with pytest.raises(SystemExit, match="are not among"):
        check(a, b, s)
    a, b, s = readers_for(toy, items, {}, {}, "v5")
    with pytest.raises(SystemExit, match="same file"):
        check(a, a, s)
    assert not (toy.records / "pass2_all_check_manifest.json").exists()
    assert not (toy.ror_dir / "matches_pass2_all_checked.parquet").exists()
    check(a, b, s)  # agreement throughout: the settling file holds the header only
    m = json.loads((toy.records / "pass2_all_check_manifest.json").read_text())
    assert m["counts"]["rejected_by_check"] == 0 and m["counts"]["kept"] == 4


def test_assemble_takes_the_checked_table_with_the_check_manifest(toy, monkeypatch):
    """l3c_websearch.py assemble's check_second (read, not changed): the manifest must lie under
    outputs_v2/, be the set's, and hold the table's sha256."""
    run_all(toy)
    toy.l3b.main(["judge-items", "--set", "all"])
    a, b, s = readers_for(toy, all_items(toy), {"u08": "wrong_level"},
                          {"u08": "wrong_institution"})
    toy.l3b.main(["check", "--set", "all", "--reader-a", str(a), "--reader-b", str(b),
                  "--settling", str(s)])
    l3c = load("l3c_websearch")
    monkeypatch.setattr(l3c, "SECOND_RECORDS", toy.root / "outputs_v2")

    class Ctx:
        scratch = False

    from types import SimpleNamespace

    checked = toy.ror_dir / "matches_pass2_all_checked.parquet"
    manifest = toy.records / "pass2_all_check_manifest.json"
    got = l3c.check_second(SimpleNamespace(set="all", second=checked, second_manifest=manifest),
                           Ctx())
    assert got["manifest_sha256"] == toy.l3b.sha(manifest)
    with pytest.raises(SystemExit, match="manifest of the all set"):
        l3c.check_second(SimpleNamespace(set="pilot", second=checked, second_manifest=manifest),
                         Ctx())


def test_the_check_refuses_items_drawn_from_another_table(toy):
    run_all(toy)
    toy.l3b.main(["judge-items", "--set", "all"])
    a, b, s = readers_for(toy, all_items(toy))
    jm = toy.records / "pass2_all_judge_items_manifest.json"
    jm.chmod(0o644)
    d = json.loads(jm.read_text())
    d["inputs_checked"]["matches_sha256"] = "0" * 64
    jm.write_text(json.dumps(d))
    with pytest.raises(SystemExit, match="not drawn from the current full-set table"):
        toy.l3b.main(["check", "--set", "all", "--reader-a", str(a), "--reader-b", str(b),
                      "--settling", str(s)])
    items = toy.records / "pass2_all_judge_items.json"
    items.chmod(0o644)
    items.write_text(items.read_text() + " ")
    with pytest.raises(SystemExit, match="differs from the file its manifest records"):
        toy.l3b.main(["check", "--set", "all", "--reader-a", str(a), "--reader-b", str(b),
                      "--settling", str(s)])


# ------------------------------------------------------------------------- the gate, two readers


def test_the_pilot_gate_takes_two_readers_and_the_settling_reading(toy):
    judge_pilot(toy)
    items = json.loads((toy.records / "pass2_pilot_judge_items.json").read_text())["items"]
    a, b, s = readers_for(toy, items, {"u04": "wrong_level"}, {"u04": "wrong_institution"})
    with pytest.raises(SystemExit, match="not both"):
        toy.l3b.main(["gate", "--set", "pilot", "--verdicts", str(a), "--reader-a", str(a),
                      "--reader-b", str(b), "--settling", str(s), "--decision", "accept"])
    with pytest.raises(SystemExit, match="Give --verdicts FILE"):
        toy.l3b.main(["gate", "--set", "pilot", "--reader-a", str(a), "--decision", "accept"])
    toy.l3b.main(["gate", "--set", "pilot", "--reader-a", str(a), "--reader-b", str(b),
                  "--settling", str(s), "--decision", "reject"])
    g = json.loads((toy.records / "pass2_pilot_gate.json").read_text())
    assert g["verdict_counts"] == {"correct": 3, "wrong_level": 0, "wrong_institution": 1,
                                   "unsure": 0}
    assert g["precision"]["correct_of_all_items"]["rate"] == 0.75
    v = g["verdicts"]
    assert v["form"] == "two_readers" and v["agreement"]["settled"] == 1
    assert v["settling"]["sha256"] == toy.l3b.sha(s) and g["decision"] == "reject"


def test_the_joining_words_after_a_name_in_another_language_are_dropped(pat):
    """From the every-unit projection: the English tail rule left "del Hospital ...", "du
    Nouvel Hopital civil" and "do Hospital de Clinicas ..." as queries."""
    texts = [
        "Servicio de Endocrinologia y Nutricion, Hospital del Mar, Barcelona, Spain",
        "Servicio de Endocrinologia y Nutricion, Hospital La Paz, Madrid, Spain",
        "Service d'ophtalmologie, CHRU Brest, Brest, France",
        "Service d'ophtalmologie, Hopital Lariboisiere, Paris, France",
        "Servico de Endocrinologia, Hospital Sao Lucas, Porto Alegre, Brazil",
        "Servico de Endocrinologia, Hospital Moinhos, Porto Alegre, Brazil",
    ]
    leads = rp.lead_vocabulary(texts, pat)
    for t, want in {
        "Servicio de Endocrinologia y Nutricion del Hospital Universitario y Politecnico La Fe, "
        "Bulevar Sur S/N, Valencia 46026, Spain": "Hospital Universitario y Politecnico La Fe",
        "Service d'ophtalmologie du Nouvel Hopital civil, Hopitaux universitaires de Strasbourg, "
        "Strasbourg, France": "Nouvel Hopital civil",
        "Servico de Endocrinologia do Hospital de Clinicas de Porto Alegre, Rua Ramiro Barcelos, "
        "2350, Porto Alegre, RS, Brazil": "Hospital de Clinicas de Porto Alegre",
    }.items():
        p = rp.plan_unit("u", t, pat, leads)
        assert p.queries[0].segment == want, t
    # an English lead keeps the English rule: a name beginning "De" is not cut
    eng = rp.lead_vocabulary(["Department of Medicine, A Clinic, Boston, MA, USA",
                              "Department of Medicine, B Clinic, Boston, MA, USA"], pat)
    p = rp.plan_unit("v", "Department of Medicine De Montfort University, Leicester, UK", pat,
                     eng)
    assert p.queries[0].segment == "De Montfort University"


# ------------------------------------------------------------- review of the refinements
# The adversarial review of the refinements (27 Nov 2026) found these faults; each test below is
# built from one of them.


def test_a_name_beginning_with_an_article_or_preposition_keeps_it(pat):
    """The review: after a phrase in another language, articles that begin a name were dropped
    ("Servicio de Endocrinologia La Paz University Hospital" queried "Paz University Hospital"),
    and after "Clinic of", an English phrase of the list, so was "De" ("De Montfort
    University" became "Montfort University")."""
    leads = frozenset({"servicio de endocrinologia", "clinic of cardiology",
                       "service d'endocrinologie", "klinik fur innere medizin",
                       "departamento de medicina"})
    for seg, tail in {
        "Servicio de Endocrinologia La Paz University Hospital": "La Paz University Hospital",
        "Servicio de Endocrinologia de La Paz University Hospital": "La Paz University Hospital",
        "Servicio de Endocrinologia Los Angeles Hospital": "Los Angeles Hospital",
        "Servicio de Endocrinologia la Paz Hospital": "la Paz Hospital",  # no preposition before
        "SERVICIO DE ENDOCRINOLOGIA DE LA PAZ UNIVERSITY HOSPITAL": "LA PAZ UNIVERSITY HOSPITAL",
        "Clinic of Cardiology De Montfort University": "De Montfort University",
        "Clinic of Cardiology El Camino Hospital": "El Camino Hospital",
        "Clinic of Cardiology de Duve Institute": "de Duve Institute",  # the English rule
        # the joining words still go: an article right after a preposition, a capitalized
        # preposition before an organization term
        "Servicio de Endocrinologia de la Universidad de Sevilla": "Universidad de Sevilla",
        "SERVICIO DE ENDOCRINOLOGIA DEL HOSPITAL CLINICO": "HOSPITAL CLINICO",
        "Servicio de Endocrinologia Del Hospital Clinico": "Hospital Clinico",
        "Service d'Endocrinologie de l'Hopital Lariboisiere": "Hopital Lariboisiere",
        "Service d'Endocrinologie l'Hopital Lariboisiere": "l'Hopital Lariboisiere",  # no prep.
        "Klinik fur Innere Medizin des Klinikum Stuttgart": "Klinikum Stuttgart",
        "Departamento de Medicina da Universidade de Lisboa": "Universidade de Lisboa",
        "Clinic of Cardiology and the Mayo Clinic": "Mayo Clinic",  # the English rule
    }.items():
        assert rp.subunit_tail(seg, pat, leads)[1] == tail, seg
    assert rp.ENGLISH_LISTED_PHRASES == ("Clinic of", "Clinic for")
    assert set(rp.ENGLISH_LISTED_PHRASES) <= set(rp.SUBUNIT_PHRASES_OTHER_LANGUAGES)


def rewrite_items(toy, set_name, edit_doc=None, edit_manifest=None):
    """Edit the judge items or their manifest as a step 'fixing' them to match what the readers
    returned would: the manifest's items_sha256 and n_items are updated to match."""
    items = toy.records / f"pass2_{set_name}_judge_items.json"
    jm = toy.records / f"pass2_{set_name}_judge_items_manifest.json"
    for f in (items, jm):
        f.chmod(0o644)
    doc, man = json.loads(items.read_text()), json.loads(jm.read_text())
    if edit_doc:
        edit_doc(doc)
        doc["n_items"] = len(doc["items"])
    items.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    man["items_sha256"], man["n_items"] = toy.l3b.sha(items), len(doc["items"])
    if edit_manifest:
        edit_manifest(man)
    jm.write_text(json.dumps(man, indent=2) + "\n")
    return doc["items"]


def check_all(toy, a, b, s):
    toy.l3b.main(["check", "--set", "all", "--reader-a", str(a), "--reader-b", str(b),
                  "--settling", str(s)])


def test_the_check_refuses_items_that_are_not_the_seeded_draw(toy):
    """The review: dropping the items judged not correct from a failing stratum, with the
    manifest's items_sha256 and item_strata updated to match and the reader files trimmed, made
    every stratum pass. The check re-derives the draw from the tables and the settings."""
    run_all(toy)
    toy.l3b.main(["judge-items", "--set", "all"])
    u04 = next(i["item"] for i in all_items(toy) if i["unit_id"] == "u04")

    def drop_u04(doc):
        doc["items"] = [i for i in doc["items"] if i["unit_id"] != "u04"]

    def drop_its_stratum(man):
        man["item_strata"].pop(str(u04))

    kept = rewrite_items(toy, "all", drop_u04, drop_its_stratum)
    a, b, s = readers_for(toy, kept, name="tampered")
    with pytest.raises(SystemExit, match=r"not the seeded stratified draw .*the items, n_items, "
                                         r"item_strata differ"):
        check_all(toy, a, b, s)
    assert not (toy.records / "pass2_all_check_manifest.json").exists()
    assert not (toy.ror_dir / "matches_pass2_all_checked.parquet").exists()


@pytest.mark.parametrize("tamper, what", [
    ("reorder", "the items"),          # the same items in another order, renumbered
    ("unit_text", "the items"),        # a reader shown another text
    ("record", "the items"),           # a reader shown another record
    ("inclusion_counts", "sampling"),  # the manifest's record of the draw
    ("item_strata", "item_strata"),    # an item's draw stratum
])
def test_the_check_refuses_an_edited_draw(toy, tamper, what):
    run_all(toy)
    toy.l3b.main(["judge-items", "--set", "all"])

    def edit_doc(doc):
        its = doc["items"]
        if tamper == "reorder":
            its.reverse()
            for n, i in enumerate(its, start=1):
                i["item"] = n
        elif tamper == "unit_text":
            its[0]["unit_text"] += " (edited)"
        elif tamper == "record":
            its[0]["matched_record"]["name"] = "Another University"

    def edit_manifest(man):
        if tamper == "inclusion_counts":
            man["sampling"]["inclusion_counts"]["none"]["accepted"] += 1
        elif tamper == "item_strata":
            man["item_strata"]["1"] = "corporate"

    items = rewrite_items(toy, "all", edit_doc, edit_manifest)
    a, b, s = readers_for(toy, items)
    with pytest.raises(SystemExit, match=f"not the seeded stratified draw .*{what} differ"):
        check_all(toy, a, b, s)


def test_the_check_refuses_a_manifest_with_other_full_set_settings(toy):
    """The review: the guard on the manifest's full_set_check was untested."""
    run_all(toy)
    toy.l3b.main(["judge-items", "--set", "all"])
    items = rewrite_items(toy, "all", edit_manifest=lambda m: m["full_set_check"].update(
        threshold=0.5))
    a, b, s = readers_for(toy, items)
    with pytest.raises(SystemExit, match="full_set_check settings differ"):
        check_all(toy, a, b, s)


def test_a_stratum_holding_accepted_units_needs_a_judged_item(l3b):
    """The review: the coverage guard was untested."""
    fs = {"strata": ["corporate", "none"], "threshold": 0.9}
    final = pd.DataFrame({"item": [1], "verdict": ["correct"]})
    with pytest.raises(SystemExit, match="Stratum corporate holds 1 accepted units and no "
                                         "judged item"):
        l3b.stratum_results(final, {1: ["none"]}, {"x": ["none"], "y": ["corporate"]}, fs,
                            {1: "none"})


def test_the_pilot_gate_refuses_items_that_are_not_every_accepted_match(toy):
    """The same fault as the full set's: a pilot item dropped, the manifest's hash updated."""
    judge_pilot(toy)
    items = rewrite_items(toy, "pilot", lambda d: d["items"].pop())
    a, b, s = readers_for(toy, items)
    for argv in (["--verdicts", str(a)],
                 ["--reader-a", str(a), "--reader-b", str(b), "--settling", str(s)]):
        with pytest.raises(SystemExit, match="not every accepted match .*the items, n_items "
                                             "differ"):
            toy.l3b.main(["gate", "--set", "pilot", *argv, "--decision", "accept"])
    assert not (toy.records / "pass2_pilot_gate.json").exists()


def test_the_gate_refuses_rules_changed_since_the_pilot_ran(toy, monkeypatch):
    """The review: cmd_gate's own check of the rules was untested (a gate recorded under other
    rules would carry the pilot's precision to rules it never judged)."""
    f = judge_pilot(toy)
    monkeypatch.setattr(geo, "table_sha256", lambda: "changed")
    with pytest.raises(SystemExit, match="changed since the pilot ran"):
        toy.l3b.main(["gate", "--set", "pilot", "--verdicts", str(f), "--decision", "accept"])
    assert not (toy.records / "pass2_pilot_gate.json").exists()


def test_every_decided_word_of_the_refinements_is_checked(l3b):
    """The review: a country reading without "a city alone does not count" or "multi_site"
    loaded, and the reading did not need its subdivision and postal-code words at all."""
    import copy

    sp_, _ = l3b.load_settings()
    assert l3b.GROUP_RULE_WORDS == (
        "last word is Group", "opens with Group of, for, on or in", "is a sub-unit phrase",
        "unless it also holds an organization term", "other than the word group itself")
    assert l3b.COUNTRY_READING_WORDS == (
        "the country of the site the address ends with", "geography_v2.site_names_country",
        "a country name or code, a postal code, or a state or province",
        "a city alone does not count", "other countries the text names do not count",
        "two sites in different countries", "multi_site",
        "is not sent and goes to the web search")
    assert l3b.BELOW_THRESHOLD_WORDS == (
        "every accepted second-pass match in that stratum is not accepted",
        "go to the web search", "kept only if every one of its strata meets the threshold")
    cases = [
        *(("group_rule", w) for w in l3b.GROUP_RULE_WORDS),
        *(("country_check_reading", w) for w in l3b.COUNTRY_READING_WORDS),
        *(("below_threshold", w) for w in l3b.BELOW_THRESHOLD_WORDS),
    ]
    for key, word in cases:
        bad = copy.deepcopy(sp_)
        block = bad["refinements"]
        block = block["full_set_check"] if key == "below_threshold" else block
        text = " ".join(str(block[key]).split())
        assert word in text, (key, word)
        block[key] = text.replace(word, "")
        with pytest.raises(SystemExit, match=f"{key} does not read as the rule"):
            l3b.check_refinements(bad)
    l3b.check_refinements(copy.deepcopy(sp_))  # the decided block loads


def test_the_wilson_interval_is_the_scripts_own(l3b):
    """The review: the intervals came from analysis_v2_1 (another session's module, which the
    manifests do not hash). Values as analysis_v2_1.wilson_clipped gave them on 27 Nov 2026."""
    src = Path(l3b.__file__).read_text(encoding="utf-8")
    assert not [x for x in src.splitlines()
                if x.startswith(("from ", "import ")) and "analysis_v2_1" in x]
    assert not hasattr(l3b, "wilson_clipped")
    for (k, n), (lo, hi) in {
        (36, 40): (0.7694822477247771, 0.9604204713173936),
        (30, 41): (0.5806646689292336, 0.8430503595218832),
        (3, 4): (0.30064184258240184, 0.9544127391902995),
    }.items():
        assert l3b.wilson95(k, n) == pytest.approx((lo, hi), abs=1e-12), (k, n)
    assert l3b.wilson95(0, 5) == (0.0, pytest.approx(0.43448246478317476))
    assert l3b.wilson95(5, 5) == (pytest.approx(0.5655175352168251), 1.0)
    # exact at the ends, where the formula gives 5.6e-17 and 1 - 1.1e-16
    assert l3b.wilson95(0, 3)[0] == 0.0 and l3b.wilson95(10, 10)[1] == 1.0
    assert all(map(lambda x: x != x, l3b.wilson95(0, 0)))  # nan


def test_rejected_rows_keep_the_affiliation_answer(toy):
    """The review: rejected rows keep affiliation_status matched; it records the affiliation
    answer (as in the first round), the check's outcome is in status."""
    run_all(toy)
    toy.l3b.main(["judge-items", "--set", "all"])
    a, b, s = readers_for(toy, all_items(toy), {"u08": "wrong_level"},
                          {"u08": "wrong_institution"})
    check_all(toy, a, b, s)
    t = pd.read_parquet(toy.ror_dir / "matches_pass2_all_checked.parquet").set_index("unit_id")
    assert t.loc["u08", ["status", "affiliation_status"]].tolist() == ["rejected_by_check",
                                                                      "matched"]
    m = json.loads((toy.records / "pass2_all_check_manifest.json").read_text())
    assert "affiliation answer" in m["rule"]["affiliation_status"]
    strata = pd.read_csv(toy.records / "pass2_all_check_report.csv").set_index("stratum")
    assert strata.loc["none", "share_correct_drawn_for_stratum"] == 1.0


@pytest.mark.xfail(strict=True, reason=(
    "l3c_websearch.check_second accepts any table whose sha256 is among a manifest's values, so "
    "the unchecked matches_pass2_all.parquet passes for set all (with its own manifest, and with "
    "the check manifest, which records it as an input). The guard belongs in "
    "scripts/revision/l3c_websearch.py, outside this step's files; once it is there this test "
    "passes, and strict xfail fails until the marker is removed."))
def test_assemble_refuses_the_unchecked_full_set_table(toy, monkeypatch):
    from types import SimpleNamespace

    run_all(toy)
    toy.l3b.main(["judge-items", "--set", "all"])
    a, b, s = readers_for(toy, all_items(toy))
    check_all(toy, a, b, s)
    l3c = load("l3c_websearch")
    monkeypatch.setattr(l3c, "SECOND_RECORDS", toy.root / "outputs_v2")
    unchecked = toy.ror_dir / "matches_pass2_all.parquet"
    for manifest in (toy.records / "match_pass2_all_manifest.json",
                     toy.records / "pass2_all_check_manifest.json"):
        with pytest.raises(SystemExit):
            l3c.check_second(SimpleNamespace(set="all", second=unchecked,
                                             second_manifest=manifest),
                             SimpleNamespace(scratch=False))
