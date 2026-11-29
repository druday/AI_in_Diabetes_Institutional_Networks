"""L3, the OpenAlex cross-check: openalex.py and scripts/revision/l3d_openalex.py.

No test touches the network: every response comes from httpx.MockTransport, shaped as the works
endpoint's documented answers (help.openalex.org, read 27 Nov 2026: ids.pmid, authorships with
institutions, raw_affiliation_strings and affiliations[], institutions_distinct_count; list
views cut at 100 authorships).
"""

import hashlib
import importlib.util
import json
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pandas as pd
import pytest
import yaml

from ai_diabetology import openalex as oa
from ai_diabetology import ror, units_v2

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://api.openalex.org"
PERSON = "Placeholder Author Name"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts/revision" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------------------
# Fake OpenAlex
# --------------------------------------------------------------------------------------


def inst(n, ror_id="", country="US", lineage=()):
    return {
        "id": f"https://openalex.org/I{n}",
        "display_name": f"Institution {n}",
        "ror": f"https://ror.org/{ror_id}" if ror_id else None,
        "country_code": country,
        "type": "education",
        "lineage": [f"https://openalex.org/I{x}" for x in (n, *lineage)],
    }


def authorship(raws, insts, affiliations=True):
    raws = [raws] if isinstance(raws, str) else list(raws)
    a = {
        "author_position": "first",
        "author": {
            "id": "https://openalex.org/A5000000001",
            "display_name": PERSON,
            "orcid": "https://orcid.org/0000-0000-0000-0001",
        },
        "raw_author_name": PERSON,
        "is_corresponding": True,
        "institutions": insts,
        "countries": sorted({i["country_code"] for i in insts}),
        "raw_affiliation_strings": raws,
    }
    if affiliations:
        a["affiliations"] = [
            {"raw_affiliation_string": r, "institution_ids": [i["id"] for i in insts]} for r in raws
        ]
    return a


def work(wid, pmid, auths, idc=None):
    ids = {i["id"] for a in auths for i in a["institutions"]}
    return {
        "id": f"https://openalex.org/W{wid}",
        "ids": {
            "openalex": f"https://openalex.org/W{wid}",
            "pmid": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}",
            "doi": "https://doi.org/10.1/x",
        },
        "authorships": auths,
        "institutions_distinct_count": len(ids) if idc is None else idc,
    }


class FakeOA:
    """The works endpoint: an OR filter on one accepted key, per_page, and single works."""

    def __init__(self, works, key="ids.pmid"):
        self.works = works  # pmid -> [work, ...]
        self.key = key
        self.single = {}  # short work ID -> the single-view work
        self.single_code = {}  # short work ID -> the status its single view always answers
        self.queue = []  # responses returned first, in order
        self.ignore_filter = set()  # keys answered with works not asked (a filter ignored)
        self.sent = []
        self.headers = []

    def __call__(self, request):
        url = str(request.url)
        self.sent.append(url)
        self.headers.append(dict(request.headers))
        if self.queue:
            r = self.queue.pop(0)
            return r(request) if callable(r) else r
        parts = urlsplit(url)
        q = parse_qs(parts.query)
        if parts.path.startswith("/works/"):
            wid = parts.path.rsplit("/", 1)[1]
            if wid in self.single_code:
                return httpx.Response(self.single_code[wid], json={"error": "fake"})
            if wid in self.single:
                return httpx.Response(200, json=self.single[wid])
            return httpx.Response(404, json={"error": "not found"})
        key, values = q["filter"][0].split(":", 1)
        per = int(q["per_page"][0])
        if key in self.ignore_filter:
            stray = [work(9, 99999999, [])]
            return httpx.Response(200, json={"meta": {"count": 1}, "results": stray})
        if key != self.key:
            return httpx.Response(400, json={"error": "Invalid query parameters error."})
        res = [w for v in values.split("|") for w in self.works.get(v, [])]
        return httpx.Response(200, json={"meta": {"count": len(res)}, "results": res[:per]})

    def pmids_sent(self):
        out = []
        for u in self.sent:
            q = parse_qs(urlsplit(u).query)
            if "filter" in q:
                out.append(q["filter"][0].split(":", 1)[1].split("|"))
        return out


def make(tmp_path, fake, name="a.jsonl", **kw):
    sleeps = []
    c = oa.OpenAlexClient(
        http=httpx.Client(transport=httpx.MockTransport(fake)),
        base_url=BASE,
        archive=ror.Archive(tmp_path / name),
        limiter=ror.RateLimiter(10_000, 1.0),
        sleep=sleeps.append,
        **kw,
    )
    return c, sleeps


def lines_of(tmp_path, name="a.jsonl"):
    return ror.read_archive(tmp_path / name)[0]


def simple_works(pmids):
    return {
        str(p): [work(1000 + i, p, [authorship(f"Dept {p}, Univ {p}, Boston, USA", [inst(i)])])]
        for i, p in enumerate(pmids)
    }


def ror_record(rid, parents=(), status="active", successors=()):
    """A ROR v2 dump record with the fields the hierarchy reads (and one it drops)."""
    links = [{"type": "parent", "label": "x", "id": f"https://ror.org/{p}"} for p in parents]
    links += [{"type": "successor", "label": "x", "id": f"https://ror.org/{s}"} for s in successors]
    links.append({"type": "related", "label": "x", "id": "https://ror.org/0zzzzzz99"})
    return {"id": f"https://ror.org/{rid}", "status": status, "relationships": links}


def write_dump(path, records):
    """A dump zip shaped as ROR's (one JSON and one CSV file); returns its md5."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("v0-ror-data.json", json.dumps(records))
        z.writestr("v0-ror-data.csv", "id\n")
    return hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()


IOWA = "Department of Medicine, University of Iowa, Iowa City, IA, USA"
MAYO = "Mayo Clinic, Rochester, MN, USA"
UNIV, SCHOOL, HOSPITAL = "05vspf741", "03mtd9a03", "00f54p054"  # a university, its school, ...
HIERARCHY = [
    ror_record(UNIV),
    ror_record(SCHOOL, parents=[UNIV]),
    ror_record(HOSPITAL, parents=[SCHOOL]),
    ror_record("0aaaaaa11", status="inactive", successors=[SCHOOL]),  # merged into the school
]


def run_compare(l3d, ours, table, works=None, lines=None, tree=None):
    """Parse an archive and compare it, as the script does. ours: pmid -> our raw strings;
    table: raw string of ours -> (institution_id, route) or (institution_id, route, top parent);
    works: pmid -> OpenAlex works (one verified list answer), or the archive's lines."""
    occ_rows, keys, units = [], {}, []
    for p, ss in ours.items():
        for s in ss:
            sid = units_v2.string_id(s)
            keys[sid] = oa.join_key(s)
            occ_rows += [(p, sid, u) for u in oa.unit_ids_of(s)]
    for s, v in table.items():
        [u] = oa.unit_ids_of(s)
        units.append(
            {"unit_id": u, "institution_id": v[0], "route": v[1]}
            | ({"top_parent_id": v[2]} if len(v) > 2 else {})
        )
    pm = sorted(set(ours) | set(works or {}), key=int)
    if lines is None:
        body = {"results": [w for p in pm for w in (works or {}).get(p, [])]}
        lines = [
            {
                "kind": "works",
                "status_code": 200,
                "verified": True,
                "key_ok": True,
                "filter_key": "pmid",
                "pmids": pm,
                "body": body,
            }
        ]
    rows = oa.parse_archive(lines, pm)
    t = l3d.parse_frames(rows)
    for n in ("works", "affiliations", "work_institutions"):
        t[n] = t[n].assign(pmid=t[n]["pmid"].astype(str))
    registry = {r["openalex_id"]: r for r in rows["institutions"]}
    comp = oa.compare(
        pd.DataFrame(occ_rows, columns=["pmid", "string_id", "unit_id"]),
        keys,
        {p: {"year": 2020, "period": "2020-2021"} for p in pm},
        t["works"],
        t["affiliations"],
        t["work_institutions"],
        registry,
        oa.our_institutions(pd.DataFrame(units).fillna("")),
        tree=tree,
    )
    strings = pd.DataFrame(comp.strings, columns=l3d.STRING_COLUMNS)
    for c in ("compared", "related", "inconsistent", "variants_disagree"):
        strings[c] = strings[c].eq(True)
    pubs = pd.DataFrame(comp.publications, columns=l3d.PUBLICATION_COLUMNS)
    pubs["both_with_ror"] = pubs["both_with_ror"].eq(True)
    return comp, strings, pubs


# --------------------------------------------------------------------------------------
# Identifiers, redaction, URLs
# --------------------------------------------------------------------------------------


def test_pmid_and_id_forms():
    assert oa.pmid_of("https://pubmed.ncbi.nlm.nih.gov/12345678") == "12345678"
    assert oa.pmid_of("https://pubmed.ncbi.nlm.nih.gov/12345678/") == "12345678"
    assert oa.pmid_of(12345678) == oa.pmid_of("12345678") == "12345678"
    assert oa.pmid_of(None) == oa.pmid_of("") == oa.pmid_of("PMC123x") == oa.pmid_of(True) == ""
    assert oa.oa_id("https://openalex.org/W2741809807") == "W2741809807"
    assert oa.oa_id("https://api.openalex.org/works/W27") == "W27"
    assert oa.oa_id("I136199984") == "I136199984" and oa.oa_id("A123") == ""
    assert oa.institution_id("https://ror.org/05vspf741") == "05vspf741"
    assert oa.institution_id("LOC-0123456789") == "LOC-0123456789"
    assert oa.institution_id("") == oa.institution_id(None) == oa.institution_id(float("nan")) == ""
    for bad in ("LOC-xyz", "NIH", "LOC-0123456789abc", "05vspf74"):
        with pytest.raises(ValueError):
            oa.institution_id(bad)


def test_archive_holds_no_author_names_or_orcids(tmp_path):
    """Fault: authorships carry author names and ORCIDs, which have no place in the archive."""
    w = work(1, 11, [authorship("Univ A, Paris, France", [inst(1)])])
    fake = FakeOA({"11": [w]})
    c, _ = make(tmp_path, fake)
    c.fetch_batch(["11"], "ids.pmid")
    text = (tmp_path / "a.jsonl").read_text()
    assert PERSON not in text and "orcid" not in text and "raw_author_name" not in text
    kept = lines_of(tmp_path)[0]["body"]["results"][0]["authorships"][0]
    assert set(kept) <= set(oa.AUTHORSHIP_KEPT)
    assert kept["raw_affiliation_strings"] == ["Univ A, Paris, France"]
    assert kept["affiliations"][0]["institution_ids"] == ["https://openalex.org/I1"]


def test_works_url_caps_the_or_filter_and_refuses_other_keys():
    url = oa.works_url(BASE, ["1", "2"], "pmid")
    assert url == (
        f"{BASE}/works?filter=pmid:1|2&per_page=100"
        "&select=id,ids,authorships,institutions_distinct_count"
    )
    assert "mailto" not in url and "api_key" not in url
    with pytest.raises(ValueError, match="1 to 100"):
        oa.works_url(BASE, [str(i) for i in range(1, 102)], "pmid")
    with pytest.raises(ValueError, match="digits"):
        oa.works_url(BASE, ["12a"], "pmid")
    with pytest.raises(ValueError, match="candidate"):
        oa.works_url(BASE, ["1"], "doi")
    assert oa.work_url(BASE, "W5").startswith(f"{BASE}/works/W5?select=id,ids,")
    with pytest.raises(ValueError):
        oa.work_url(BASE, "I5")


def test_fetch_order_is_fixed_and_spread():
    pmids = list(range(1, 2001))
    order = oa.fetch_order(pmids)
    assert order == oa.fetch_order(list(reversed(pmids))) == oa.fetch_order(map(str, pmids))
    first = [int(p) for p in order[:200]]
    assert min(first) < 300 and max(first) > 1700  # not the first 200 by number


# --------------------------------------------------------------------------------------
# The filter key
# --------------------------------------------------------------------------------------


def test_probe_falls_back_to_the_second_key_and_records_it(tmp_path):
    """Fault: the PMID filter key is not documented with certainty (pmid or ids.pmid)."""
    pmids = [str(p) for p in range(10, 260)]
    fake = FakeOA(simple_works(pmids), key="ids.pmid")
    c, _ = make(tmp_path, fake)
    stats = oa.run_fetch(c, [], pmids)
    assert stats.filter_key == "ids.pmid" and not stats.key_unconfirmed
    assert [p["filter_key"] for p in stats.probes] == ["pmid", "ids.pmid"]
    assert stats.probes[0]["status_code"] == 400
    lines = lines_of(tmp_path)
    assert oa.confirmed_key(lines) == "ids.pmid"
    assert [x["filter_key"] for x in lines] == ["pmid", "ids.pmid", "ids.pmid", "ids.pmid"]
    assert oa.fetch_status(lines, pmids)["complete"]
    assert len(fake.sent) == 4  # one refused probe and three batches of at most 100


def test_a_key_answering_works_not_asked_is_refused(tmp_path):
    """Fault: a filter the service ignored returns other works; ids.pmid must equal the asked."""
    pmids = ["10", "11"]
    fake = FakeOA(simple_works(pmids), key="ids.pmid")
    fake.ignore_filter = {"pmid"}
    c, _ = make(tmp_path, fake)
    stats = oa.run_fetch(c, [], pmids)
    assert stats.filter_key == "ids.pmid"
    first = lines_of(tmp_path)[0]
    assert first["status_code"] == 200 and not first["key_ok"] and not first["consistent"]
    assert "not asked" in first["check"]
    assert oa.confirmed_key(lines_of(tmp_path)) == "ids.pmid"


def test_a_transient_failure_leaves_the_key_open_and_stops(tmp_path):
    fake = FakeOA({}, key="ids.pmid")
    fake.queue = [httpx.Response(503)] * 5
    c, sleeps = make(tmp_path, fake)
    stats = oa.run_fetch(c, [], ["10"])
    assert stats.stopped and stats.filter_key is None and not stats.key_unconfirmed
    assert len(fake.sent) == 5 and len(stats.probes) == 1  # ids.pmid was never tried
    assert sleeps == [2.0, 4.0, 8.0, 16.0]


def test_no_key_confirmed_when_both_are_refused(tmp_path):
    fake = FakeOA({}, key="something_else")
    c, _ = make(tmp_path, fake)
    stats = oa.run_fetch(c, [], ["10"])
    assert stats.key_unconfirmed and stats.filter_key is None
    assert oa.confirmed_key(lines_of(tmp_path)) is None


def test_an_empty_answer_never_confirms_a_key(tmp_path):
    fake = FakeOA({}, key="pmid")  # the right key, but nothing found: no proof the key works
    c, _ = make(tmp_path, fake)
    stats = oa.run_fetch(c, [], ["10"])
    assert stats.key_unconfirmed
    assert all(not x.get("key_ok") for x in lines_of(tmp_path))


def test_an_archive_confirming_two_keys_is_refused():
    lines = [
        {"kind": "works", "status_code": 200, "body": {}, "key_ok": True, "filter_key": k}
        for k in ("pmid", "ids.pmid")
    ]
    with pytest.raises(ValueError, match="more than one"):
        oa.confirmed_key(lines)


# --------------------------------------------------------------------------------------
# Retries, resume, splits, single fetches
# --------------------------------------------------------------------------------------


def test_429_with_retry_after_then_success(tmp_path):
    pmids = ["10"]
    fake = FakeOA(simple_works(pmids), key="pmid")
    fake.queue = [httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(500)]
    c, sleeps = make(tmp_path, fake)
    stats = oa.run_fetch(c, [], pmids)
    assert stats.filter_key == "pmid" and stats.batches_ok == 1
    assert sleeps == [7.0, 4.0]
    assert [x["attempt"] for x in lines_of(tmp_path)] == [1, 2, 3]


def test_a_200_without_a_json_object_is_retried(tmp_path):
    fake = FakeOA(simple_works(["10"]), key="pmid")
    fake.queue = [httpx.Response(200, text="<html>proxy</html>")]
    c, _ = make(tmp_path, fake)
    stats = oa.run_fetch(c, [], ["10"])
    assert stats.batches_ok == 1
    assert lines_of(tmp_path)[0]["error"] == "HTTP 200 without a JSON object"


def test_resume_never_sends_an_answered_pmid_again(tmp_path):
    pmids = [str(p) for p in range(10, 260)]
    fake = FakeOA(simple_works(pmids[:-3]), key="pmid")  # three PMIDs not in OpenAlex
    c, _ = make(tmp_path, fake)
    s1 = oa.run_fetch(c, lines_of(tmp_path), pmids, limit=120)
    assert s1.pmids_target == 120 and s1.pmids_answered_now == 120
    pilot = set(oa.fetch_order(pmids)[:120])
    assert {p for b in fake.pmids_sent() for p in b} == pilot
    n = len(fake.sent)
    s2 = oa.run_fetch(c, lines_of(tmp_path), pmids, limit=120)
    assert len(fake.sent) == n and s2.pmids_answered_before == 120 and not s2.probes
    s3 = oa.run_fetch(c, lines_of(tmp_path), pmids)
    later = {p for b in fake.pmids_sent()[n:] for p in b}
    assert later == set(pmids) - pilot and not s3.probes
    st = oa.fetch_status(lines_of(tmp_path), pmids)
    assert st["complete"] and st["answered"] == 250
    rows = oa.parse_archive(lines_of(tmp_path), pmids)["works"]
    assert sum(1 for r in rows if not r["found"]) == 3


def test_a_batch_past_one_page_is_split(tmp_path):
    """Fault: two works for one PMID can push 100 PMIDs past a page of 100 results."""
    pmids = [str(p) for p in range(10, 110)]
    works = simple_works(pmids)
    works["50"].append(work(5050, 50, [authorship("Other", [inst(77)])]))
    fake = FakeOA(works, key="pmid")
    c, _ = make(tmp_path, fake)
    stats = oa.run_fetch(c, [], pmids)
    assert stats.batches_split == 1 and stats.batches_ok == 2
    lines = lines_of(tmp_path)
    assert not lines[0]["complete"] and lines[0]["consistent"]
    assert oa.fetch_status(lines, pmids)["complete"]
    w = [r for r in oa.parse_archive(lines, pmids)["works"] if r["pmid"] == "50"]
    assert len(w) == 2 and sum(r["chosen"] for r in w) == 1


def test_works_with_100_authorships_are_fetched_singly(tmp_path):
    """Fault: the list view shows only the first 100 authorships."""
    many = [authorship(f"Univ {i}, Rome, Italy", [inst(i)]) for i in range(120)]
    cut = work(1, 10, many[:100], idc=120)
    fake = FakeOA({"10": [cut], "11": [work(2, 11, many[:3], idc=5)]}, key="pmid")
    fake.single = {"W1": work(1, 10, many, idc=120)}  # W2 not found singly: 404
    c, _ = make(tmp_path, fake)
    stats = oa.run_fetch(c, [], ["10", "11"])
    assert stats.single_requests == 2 and stats.singles_ok == 1
    assert stats.singles_final_errors == 1
    lines = lines_of(tmp_path)
    st = oa.fetch_status(lines, ["10", "11"])
    assert st["complete"] and st["singles_final_error"] == ["W2"]
    rows = {r["pmid"]: r for r in oa.parse_archive(lines, ["10", "11"])["works"]}
    assert rows["10"]["source"] == "single" and rows["10"]["n_authorships"] == 120
    assert not rows["10"]["truncated"] and rows["10"]["single_status"] == "ok"
    assert rows["11"]["source"] == "list" and rows["11"]["count_mismatch"]
    assert rows["11"]["single_status"] == "final 404" and not rows["11"]["truncated"]
    n = len(fake.sent)
    oa.run_fetch(c, lines, ["10", "11"])
    assert len(fake.sent) == n  # single answers are final too


def test_run_stops_after_consecutive_failures(tmp_path):
    pmids = [str(p) for p in range(10, 700)]
    fake = FakeOA(simple_works(pmids), key="pmid")
    c, _ = make(tmp_path, fake)
    oa.run_fetch(c, [], pmids, limit=100)  # the key is confirmed
    fake.queue = [httpx.Response(503)] * 100
    stats = oa.run_fetch(c, lines_of(tmp_path), pmids, stop_after_consecutive_failures=2)
    assert stats.stopped and stats.batches_failed == 2 and len(fake.sent) == 1 + 10


# --------------------------------------------------------------------------------------
# Normalization and the join
# --------------------------------------------------------------------------------------


def test_join_key_ignores_case_spacing_trailing_period_and_email():
    """Rule (CLAUDE.md): a string with and without an e-mail suffix is one unit."""
    a = "Department of Medicine, University of Iowa, Iowa City, IA, USA."
    variants = [
        a,
        a.rstrip("."),
        a.upper(),
        "Department  of Medicine,  University of Iowa, Iowa City, IA, USA",
        a + " Electronic address: first.last@example.org.",
        a[:-1] + "; first.last@example.org",
        "Department of Medicine, University of Iowa, Iowa City, IA, USA. E-mail: x.y@example.net",
        "Department of Medicine, University of Iowa, Iowa City, IA, USA&#46;",
    ]
    assert len({oa.join_key(v) for v in variants}) == 1
    assert "@" not in oa.join_key(variants[4])
    assert oa.join_key(a) != oa.join_key(a.replace("Iowa City", "Ames"))
    assert oa.strip_emails(variants[4]) == a  # nothing but the address and its words removed


def test_match_strings_tiers_and_publication_scope():
    raw = "Department of Medicine, University of Iowa, Iowa City, IA, USA"
    sid = units_v2.string_id(raw)
    [uid] = oa.unit_ids_of(raw)
    ours = [{"pmid": "1", "string_id": sid, "join_key": oa.join_key(raw), "unit_id": uid}]
    theirs = [
        {"pmid": "1", "oa_string_id": "a", "join_key": oa.join_key(raw.upper())},
        # a footnote marker L2 removes: joins through the units, not the normalized string
        {
            "pmid": "1",
            "oa_string_id": "b",
            "join_key": oa.join_key("1 " + raw),
            "unit_ids": "|".join(oa.unit_ids_of("1 " + raw)),
        },
        {"pmid": "1", "oa_string_id": "c", "join_key": "something else", "unit_ids": "uX"},
        # the same string on another publication never joins ours
        {"pmid": "2", "oa_string_id": "d", "join_key": oa.join_key(raw), "unit_ids": uid},
    ]
    got = {r["oa_string_id"]: r for r in oa.match_strings(ours, theirs)}
    assert got["a"]["tier"] == "normalized" and got["a"]["unit_ids"] == uid
    assert got["b"]["tier"] == "units" and got["b"]["unit_ids"] == uid
    assert got["c"]["tier"] == got["d"]["tier"] == "none"


# --------------------------------------------------------------------------------------
# Outcomes, lineage, our institutions
# --------------------------------------------------------------------------------------


def test_outcomes():
    assert oa.outcome({"a"}, {"a"}) == "same"
    assert oa.outcome({"a", "b"}, {"a"}) == "overlap"
    assert oa.outcome({"a"}, {"b"}) == "different"
    assert oa.outcome({"a"}, set()) == "ours_only"
    assert oa.outcome(set(), {"a"}) == "theirs_only"
    assert oa.outcome(set(), set()) == "neither"


def test_related_follows_openalex_lineage_and_our_top_parent():
    reg = {
        "I1": {"ror_id": "05vspf741", "lineage": "I1"},  # a university
        "I2": {"ror_id": "03mtd9a03", "lineage": "I1|I2"},  # its medical school
        "I3": {"ror_id": "00f54p054", "lineage": "I3"},  # an unrelated institution
        "I4": {"ror_id": "", "lineage": "I4"},
    }
    lin = oa.Lineage(reg, top_parent={"04aaaaa11": "05vspf741"})
    assert lin.related({"05vspf741"}, ["I2"])  # theirs is a child of ours
    assert lin.related({"03mtd9a03"}, ["I1"])  # theirs is our parent
    assert lin.related({"04aaaaa11"}, ["I1"])  # theirs is our top-level parent
    assert not lin.related({"05vspf741"}, ["I3"])
    assert not lin.related({"05vspf741"}, ["I4"])  # no ROR ID: nothing to relate


def test_our_institutions_from_a_match_table():
    t = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3"],
            "status": ["matched", "matched", "unresolved"],
            "ror_id": ["05vspf741", "https://ror.org/00f54p054", ""],
            "source": ["affiliation", "direct_ror_id", ""],
            "country_code": ["us", "US", ""],
            "top_parent_id": ["", "05vspf741", ""],
        }
    )
    got = oa.our_institutions(t)
    assert got["institution_id"].tolist() == ["05vspf741", "00f54p054", ""]
    assert got["route"].tolist() == ["first_round", "direct_id", "unmatched"]
    assert got["country_code"].tolist() == ["US", "US", ""]
    bad = t.assign(source=["affiliation", "second_pass_something", ""])
    with pytest.raises(ValueError, match="Unknown match source"):
        oa.our_institutions(bad)


def test_our_institutions_from_the_final_table_with_local_ids():
    t = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3"],
            "institution_id": ["05vspf741", "LOC-0123456789", None],
            "route": ["second_pass", "web_search", "not_identifiable"],
        }
    )
    got = oa.our_institutions(t)
    assert got["institution_id"].tolist() == ["05vspf741", "LOC-0123456789", ""]
    assert got["route"].tolist() == ["second_pass", "web_search", "not_identifiable"]
    with pytest.raises(ValueError, match="more than once"):
        oa.our_institutions(pd.concat([t, t.head(1)]))
    with pytest.raises(ValueError, match="unusable"):
        oa.our_institutions(t.assign(institution_id=["NIH", "", ""]))
    with pytest.raises(ValueError, match="no route"):
        oa.our_institutions(t.assign(route=["", "x", "y"]))
    with pytest.raises(ValueError, match="needs unit_id"):
        oa.our_institutions(t[["unit_id"]])


# --------------------------------------------------------------------------------------
# Parse and compare
# --------------------------------------------------------------------------------------


def test_parse_affiliations_dedupes_strings_and_keeps_no_email(tmp_path):
    raw = "Univ A, Paris, France. Electronic address: someone@example.org"
    w = work(
        7,
        10,
        [
            authorship(raw, [inst(1, "05vspf741", "FR")]),
            authorship(raw, [inst(1, "05vspf741", "FR"), inst(2, "", "FR")]),  # disagrees
            authorship(
                ["Lab B, Lyon, France", "Univ C, Lyon"], [inst(3, "00f54p054", "FR")], False
            ),
            authorship("Hosp D, Nice, France", [inst(4)], False),
        ],
    )
    w["authorships"][0]["raw_affiliation_strings"].append("Unlisted string, Paris")
    fake = FakeOA({"10": [w]}, key="pmid")
    c, _ = make(tmp_path, fake)
    oa.run_fetch(c, [], ["10"])
    rows = oa.parse_archive(lines_of(tmp_path), ["10"])
    aff = {r["affiliation_text"]: r for r in rows["affiliations"]}
    a = aff["Univ A, Paris, France."]
    assert a["had_email"] and a["n_authorships"] == 2 and a["inconsistent"]
    assert a["institution_ids"] == "I1|I2" and a["ror_ids"] == "05vspf741"
    assert a["n_institutions_without_ror"] == 1 and a["mapping"] == "affiliations"
    assert a["join_key"] == "univ a, paris, france"
    assert aff["Lab B, Lyon, France"]["mapping"] == "authorship_ambiguous"
    assert aff["Hosp D, Nice, France"]["mapping"] == "authorship"
    assert aff["Unlisted string, Paris"]["mapping"] == "unmapped"
    assert not any("@" in r["affiliation_text"] for r in rows["affiliations"])
    wi = {r["institution_openalex_id"]: r for r in rows["work_institutions"]}
    assert set(wi) == {"I1", "I2", "I3", "I4"} and wi["I1"]["n_authorships"] == 2


def toy_compare():
    """Three publications: one compared, one with a unit our table lacks, one not found."""
    s1 = "Department of Medicine, University of Iowa, Iowa City, IA, USA"
    s2 = "Mayo Clinic, Rochester, MN, USA"
    s3 = "Clinica Nueva, Lima, Peru"
    s4 = "Unlisted Institute, Oslo, Norway"
    u = {s: oa.unit_ids_of(s)[0] for s in (s1, s2, s3, s4)}
    sid = {s: units_v2.string_id(s) for s in (s1, s2, s3, s4)}
    occ = pd.DataFrame(
        [("1", sid[s], u[s]) for s in (s1, s2, s3)]
        + [("2", sid[s1], u[s1]), ("2", sid[s4], u[s4]), ("3", sid[s2], u[s2])],
        columns=["pmid", "string_id", "unit_id"],
    )
    keys = {sid[s]: oa.join_key(s) for s in sid}
    pubs = {"1": {"year": 2020, "period": "2020-2021"}, "2": {"year": 2024, "period": "2024"}}
    pubs["3"] = {"year": 2025, "period": "2025"}
    pubs["4"] = {"year": 2025, "period": "2025"}  # found in OpenAlex, no string of ours
    insts = oa.our_institutions(
        pd.DataFrame(
            {
                "unit_id": [u[s1], u[s2], u[s3]],
                "institution_id": ["05vspf741", "02qp3tb03", "LOC-00000000aa"],
                "route": ["first_round", "second_pass", "web_search"],
                "country_code": ["US", "US", "PE"],
            }
        )
    )
    w1 = work(
        1,
        1,
        [
            authorship(s1 + ".", [inst(1, "05vspf741", "US")]),  # same
            authorship(s2, [inst(2, "03zzzzz11", "US")]),  # different institution
            authorship(s3, [inst(3, "01peru0011"[:9], "PE")]),  # ours is local, theirs ROR
            authorship("Extra Center, Boston, USA", [inst(4, "00f54p054", "US")]),
        ],
    )
    w2 = work(
        2,
        2,
        [authorship(s1, [inst(1, "05vspf741", "US")]), authorship(s4, [inst(5, "", "NO")])],
    )
    rows = {"works": [], "affiliations": [], "work_institutions": [], "institutions": []}
    lines = [
        {
            "kind": "works",
            "status_code": 200,
            "verified": True,
            "key_ok": True,
            "filter_key": "pmid",
            "pmids": ["1", "2", "3", "4"],
            "body": {"results": [w1, w2, work(4, 4, [authorship("X", [inst(9, "05vspf741")])])]},
        }
    ]
    rows = oa.parse_archive(lines, ["1", "2", "3", "4"])
    t = {k: pd.DataFrame(v) for k, v in rows.items()}
    registry = {r["openalex_id"]: r for r in rows["institutions"]}
    comp = oa.compare(
        occ,
        keys,
        pubs,
        t["works"],
        t["affiliations"],
        t["work_institutions"],
        registry,
        insts,
    )
    return comp, u


def test_compare_per_string_and_per_publication():
    comp, u = toy_compare()
    s = {(r["pmid"], r["unit_ids"]): r for r in comp.strings}
    iowa = (next(iter(u.values())),)
    assert s[("1", iowa[0])]["outcome"] == "same" and s[("1", iowa[0])]["tier"] == "normalized"
    mayo = list(u.values())[1]
    assert s[("1", mayo)]["outcome"] == "different" and s[("1", mayo)]["route"] == "second_pass"
    peru = s[("1", list(u.values())[2])]
    assert peru["outcome"] == "theirs_only" and peru["our_local_ids"] == "LOC-00000000aa"
    extra = [r for r in comp.strings if r["tier"] == "none" and r["pmid"] == "1"]
    assert len(extra) == 1 and not extra[0]["compared"]
    # publication 2 holds a unit the table lacks: that string and the publication are left out,
    # while its string whose unit is listed is still compared
    p2 = {r["unit_ids"]: r for r in comp.strings if r["pmid"] == "2"}
    assert p2[list(u.values())[3]]["n_units_not_listed"] == 1
    assert not p2[list(u.values())[3]]["compared"] and p2[iowa[0]]["compared"]
    pubs = {r["pmid"]: r for r in comp.publications}
    assert pubs["2"]["status"] == "units_not_listed" and pubs["3"]["status"] == "not_found"
    assert pubs["4"]["status"] == "no_units" and pubs["4"]["theirs_only"] is None
    p1 = pubs["1"]
    assert p1["status"] == "compared" and p1["n_ours_local"] == 1
    # ours {05vspf741, 02qp3tb03}; theirs {05vspf741, 03zzzzz11, 01peru001, 00f54p054}
    assert (p1["shared"], p1["ours_only"], p1["theirs_only"]) == (1, 1, 3)
    assert p1["jaccard"] == pytest.approx(1 / 5)
    pi = [r for r in comp.pub_institutions if r["pmid"] == "1"]
    local = [r for r in pi if r["kind"] == "local"]
    assert len(local) == 1 and local[0]["in_ours"] and not local[0]["in_theirs"]
    assert {r["route"] for r in pi if r["in_ours"]} == {"first_round", "second_pass", "web_search"}
    assert {r["country_code"] for r in pi} == {"US", "PE"}


# --------------------------------------------------------------------------------------
# The script
# --------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def l3d():
    return load("l3d_openalex")


def fake_git(dirty=""):
    def run(*args):
        if args[0] == "status":
            return dirty
        if args[0] == "rev-parse":
            return "a" * 40
        return ""

    return run


SETTINGS = {
    "base_url": "https://api.openalex.org",
    "api_key": "none",
    "user_agent": "ai-diabetology-revision-l3/1.0",
    "works_by_pmid": "as decided",
    "rate_limit": {"requests_per_second": 5},
    "scope": "every publication of the network series",
    "archive": "data/labels_v2/openalex/archive.jsonl",
    "compare": "as decided",
}


def test_settings_checks(l3d, tmp_path):
    f = tmp_path / "c.yaml"
    f.write_text(yaml.safe_dump({"status": "decided", "openalex": SETTINGS}))
    assert l3d.load_settings(f)["rate_limit"]["requests_per_second"] == 5
    for change, msg in (
        ({"status": "proposed"}, "status: proposed"),
        ({"openalex": {**SETTINGS, "api_key": "abc"}}, "API key"),
        ({"openalex": {**SETTINGS, "rate_limit": {"requests_per_second": 20}}}, "requests_per"),
        ({"openalex": {**SETTINGS, "user_agent": "x (mailto:a@example.org)"}}, "e-mail"),
        ({"openalex": {**SETTINGS, "base_url": "http://api.openalex.org"}}, "https"),
    ):
        f.write_text(yaml.safe_dump({"status": "decided", "openalex": SETTINGS, **change}))
        with pytest.raises(SystemExit, match=msg):
            l3d.load_settings(f)
    # Fault: an unquoted "(specified: ...)" inside a plain value is not valid YAML
    f.write_text("status: decided\nopenalex:\n  scope: every publication (specified: x)\n")
    with pytest.raises(SystemExit, match="does not parse as YAML at line 3"):
        l3d.load_settings(f)


def test_the_decided_settings_are_ones_the_script_honors(l3d):
    """Fault: line 164 of config/institutions_l3b_v2_1.yaml (an unquoted "(specified: ...)")
    made the decided file invalid YAML, so every subcommand stopped, while a skip here kept the
    suite green. A decided file the script cannot read fails the suite."""
    try:
        s = l3d.load_settings()
    except SystemExit as e:
        pytest.fail(f"The decided settings do not load: {e}")
    assert s["archive"] == "data/labels_v2/openalex/archive.jsonl"
    assert str(s["api_key"]).lower() == "none" and "@" not in s["user_agent"]
    assert s["rate_limit"]["requests_per_second"] == 5


def test_the_decided_settings_load_once_the_scope_value_is_quoted(l3d, tmp_path):
    """The checks the script makes of the decided block, on the file with line 164's value
    quoted (the fix, which leaves the parsed value as written)."""
    value = "every publication of the network series (specified: the cost is about 170 list calls)"
    text = l3d.CONFIG.read_text().replace(f"  scope: {value}\n", f'  scope: "{value}"\n')
    f = tmp_path / "c.yaml"
    f.write_text(text)
    s = l3d.load_settings(f)
    assert s["scope"].startswith("every publication of the network series")
    assert s["base_url"] == "https://api.openalex.org"
    assert s["rate_limit"]["requests_per_second"] == 5
    assert s["archive"] == "data/labels_v2/openalex/archive.jsonl" and "@" not in s["user_agent"]


def test_period_of_labels_years_before_the_first_period(l3d):
    periods = pd.DataFrame(
        {"period": ["2016-2019", "2020-2025"], "start_year": [2016, 2020], "end_year": [2019, 2025]}
    )
    years = pd.Series([1988, 2015, 2016, 2021, 2025])
    got = l3d.period_of(years, periods).tolist()
    assert got == ["1988-2015", "1988-2015", "2016-2019", "2020-2025", "2020-2025"]
    with pytest.raises(ValueError, match="after the last"):
        l3d.period_of(pd.Series([2026]), periods)


class Toy:
    """A project folder in tmp_path: cohort, strings, units, periods, a match table with its
    manifest, the settings, and a fake OpenAlex."""

    def __init__(self, l3d, tmp_path, monkeypatch):
        self.l3d, self.root, self.mp = l3d, tmp_path, monkeypatch
        cfg = tmp_path / "config/institutions_l3b_v2_1.yaml"
        cfg.parent.mkdir(parents=True)
        self.cfg = {"status": "decided", "openalex": dict(SETTINGS)}
        cfg.write_text(yaml.safe_dump(self.cfg))
        lab = tmp_path / "data/labels_v2"
        (lab / "ror").mkdir(parents=True)
        self.strings = {
            "101": ["Department of Medicine, University of Iowa, Iowa City, IA, USA"],
            "102": ["Mayo Clinic, Rochester, MN, USA", "Clinica Nueva, Lima, Peru"],
            "103": ["Department of Surgery, University of Iowa, Iowa City, IA, USA"],
            "104": ["Karolinska Institutet, Stockholm, Sweden"],
        }
        rows, occ = [], []
        for p, ss in self.strings.items():
            for s in ss:
                [u] = oa.unit_ids_of(s)
                sid = units_v2.string_id(s)
                rows.append({"string_id": sid, "raw_string": s, "unit_id": u})
                occ.append({"pmid": p, "publication_year": 2020, "string_id": sid, "unit_id": u})
        pd.DataFrame(rows).to_parquet(lab / "string_units.parquet", index=False)
        pd.DataFrame(occ).to_parquet(lab / "unit_occurrences.parquet", index=False)
        pd.DataFrame(
            {
                "pmid": [101, 102, 103, 104, 105],
                "year": [2017, 2020, 2025, 2010, 2023],
                "in_network_series": [True, True, True, True, False],
            }
        ).to_parquet(lab / "cohort.parquet", index=False)
        periods = tmp_path / "outputs_v2/analysis_v2_1/interim/a1_a2_counts/periods.csv"
        periods.parent.mkdir(parents=True)
        pd.DataFrame(
            {
                "period": ["2016-2019", "2020-2025"],
                "start_year": [2016, 2020],
                "end_year": [2019, 2025],
            }
        ).to_csv(periods, index=False)
        units = [r["unit_id"] for r in rows]
        self.matches = lab / "ror/matches_all.parquet"
        pd.DataFrame(
            {
                "unit_id": units,
                "status": ["matched", "matched", "unresolved", "matched", "matched"],
                "ror_id": ["05vspf741", "02qp3tb03", "", "05vspf741", "056d84691"],
                "source": ["affiliation", "affiliation", "", "direct_ror_id", "affiliation"],
                "country_code": ["US", "US", "", "US", "SE"],
                "top_parent_id": ["", "", "", "", ""],
            }
        ).to_parquet(self.matches, index=False)
        rec = tmp_path / "outputs_v2/l3_ror"
        rec.mkdir(parents=True)
        (rec / "match_all_manifest.json").write_text(
            json.dumps({"matches_sha256": l3d.sha(self.matches)})
        )
        self.units = units
        dump = lab / "ror/dump/toy-ror-data.zip"
        md5 = write_dump(dump, [ror_record(r) for r in ("02qp3tb03", "056d84691")] + HIERARCHY)
        ror_cfg = tmp_path / "config/institutions_v2_1.yaml"
        ror_cfg.write_text(
            yaml.safe_dump(
                {
                    "status": "decided",
                    "release": {
                        "expected": "v0",
                        "dump_file": dump.name,
                        "dump_md5": md5,
                        "dump_path": "data/labels_v2/ror/dump/",
                    },
                }
            )
        )
        records = tmp_path / "outputs_v2/l3_openalex"
        for name, value in {
            "ROOT": tmp_path,
            "CONFIG": cfg,
            "ROR_CONFIG": ror_cfg,
            "WEB_RECORDS": tmp_path / "outputs_v2/l3_websearch",
            "LOCAL_RECORDS": tmp_path / "outputs_v2/l3_local",
            "COHORT": lab / "cohort.parquet",
            "STRING_UNITS": lab / "string_units.parquet",
            "OCCURRENCES": lab / "unit_occurrences.parquet",
            "PERIODS": periods,
            "ROR_DIR": lab / "ror",
            "ROR_RECORDS": rec,
            "RECORDS": records,
            "FETCH_DIR": records / "fetch",
            "PARSE_DIR": records / "parse",
        }.items():
            monkeypatch.setattr(l3d, name, value)
        self.records = records
        self.archive = tmp_path / SETTINGS["archive"]
        self.git("")
        ror_of = {"101": "05vspf741", "103": "05vspf741", "104": "056d84691"}
        self.works = {
            p: [work(int(p), p, [authorship(s, [inst(int(p), ror_of.get(p, ""), "US")])])]
            for p, ss in self.strings.items()
            for s in ss[:1]
        }
        self.works["102"] = [
            work(
                102,
                102,
                [
                    authorship(self.strings["102"][0], [inst(20, "02qp3tb03", "US")]),
                    authorship(self.strings["102"][1], [inst(21, "01abcde11", "PE")]),
                ],
            )
        ]
        self.fake = FakeOA(self.works, key="ids.pmid")
        real = l3d.make_client

        def mocked(s, a, **k):
            c = real(s, a, http=httpx.Client(transport=httpx.MockTransport(self.fake)), **k)
            c.sleep = lambda x: None
            return c

        monkeypatch.setattr(l3d, "make_client", mocked)

    def git(self, dirty):
        self.mp.setattr(self.l3d, "git", fake_git(dirty))

    def written(self):
        return sorted(
            str(f.relative_to(self.root))
            for d in (self.records, self.archive.parent)
            if d.exists()
            for f in d.rglob("*")
            if f.is_file()
        )

    def compare_args(self, name="first_round"):
        return [
            "compare",
            "--institutions",
            "data/labels_v2/ror/matches_all.parquet",
            "--name",
            name,
        ]


@pytest.fixture
def toy(l3d, tmp_path, monkeypatch):
    return Toy(l3d, tmp_path, monkeypatch)


@pytest.fixture
def scratch(tmp_path_factory):
    """A dry run's --out: outside the toy project tree, as the session scratchpad is."""
    return tmp_path_factory.mktemp("scratch")


def mode(path):
    return oct(path.stat().st_mode & 0o777)


def test_fetch_parse_compare_end_to_end_write_once(toy, capsys):
    l3d = toy.l3d
    l3d.main(["fetch", "--limit", "2"])
    fetch = toy.records / "fetch"
    assert not (fetch / "manifest.json").exists()
    assert mode(fetch / "run_start.json") == "0o444"
    l3d.main(["fetch"])
    m = json.loads((fetch / "manifest.json").read_text())
    assert m["status"]["complete"] and m["status"]["filter_key"] == "ids.pmid"
    assert m["api"]["key"] is None and m["api"]["mailto"] is None
    assert m["archive"]["sha256"] == l3d.sha(toy.archive)
    assert {mode(p) for p in (fetch / "manifest.json", fetch / "invocations.jsonl")} == {"0o444"}
    assert mode(toy.archive) == "0o444"
    lines = ror.read_archive(toy.archive)[0]
    assert {x["run_id"] for x in lines} == {m["run_id"]}
    assert len(fake_pmids := {p for b in toy.fake.pmids_sent() for p in b}) == 4
    assert "105" not in fake_pmids  # not in the network series
    ua = {h.get("user-agent") for h in toy.fake.headers}
    assert ua == {SETTINGS["user_agent"]}
    assert not any(
        "authorization" in h or "mailto" in u
        for h, u in zip(toy.fake.headers, toy.fake.sent, strict=True)
    )
    with pytest.raises(SystemExit, match="written once"):
        l3d.main(["fetch"])
    l3d.main(["parse"])
    parse = toy.records / "parse"
    pm = json.loads((parse / "manifest.json").read_text())
    assert pm["counts"]["found"] == 4 and pm["counts"]["affiliation_strings"] == 5
    with pytest.raises(SystemExit, match="written already"):
        l3d.main(["parse"])
    l3d.main(toy.compare_args())
    out = toy.records / "compare_first_round"
    cm = json.loads((out / "manifest.json").read_text())
    assert cm["institutions_table"]["manifest"]["path"].endswith("match_all_manifest.json")
    assert cm["institutions_table"]["kind"] == "first_round_matches"
    assert cm["headline"]["publications_compared"] == 4
    assert cm["headline"]["publications_both_with_ror"] == 4
    assert cm["ror_dump"]["records"] == 6 and cm["ror_dump"]["release"] == "v0"
    overall = pd.read_csv(out / "strings_overall.csv").iloc[0]
    assert (overall["same"], overall["ours_only"], overall["theirs_only"]) == (4, 0, 1)
    route = pd.read_csv(out / "institutions_by_route.csv").set_index("group")
    assert route.loc["direct_id", "shared"] == 1 and route.loc["first_round", "shared"] == 3
    assert "Per raw affiliation string" in (out / "report.md").read_text()
    with pytest.raises(SystemExit, match="written already"):
        l3d.main(toy.compare_args())
    for d in (parse, out):
        assert {mode(f) for f in d.iterdir()} == {"0o444"}
    assert not [f for f in toy.written() if f.endswith(".partial")]
    text = "".join(
        Path(toy.root, f).read_text(errors="ignore")
        for f in toy.written()
        if not f.endswith(".parquet")
    )
    assert PERSON not in text


def test_every_production_step_refuses_on_a_dirty_tree_and_writes_nothing(toy):
    toy.git(" M src/ai_diabetology/openalex.py")
    for args in (["fetch"], ["parse"], toy.compare_args()):
        with pytest.raises(SystemExit, match="Commit everything"):
            toy.l3d.main(args)
    assert toy.written() == [] and toy.fake.sent == []


def test_a_resume_refuses_changed_settings(toy):
    toy.l3d.main(["fetch", "--limit", "1"])
    toy.cfg["openalex"]["rate_limit"] = {"requests_per_second": 4}
    toy.l3d.CONFIG.write_text(yaml.safe_dump(toy.cfg))
    with pytest.raises(SystemExit, match="settings_sha256 changed"):
        toy.l3d.main(["fetch"])


def test_an_archive_without_its_run_start_is_refused(toy):
    toy.archive.parent.mkdir(parents=True)
    toy.archive.write_text("")
    with pytest.raises(SystemExit, match="without its run-start record"):
        toy.l3d.main(["fetch"])
    assert toy.fake.sent == []


def test_parse_refuses_before_the_fetch_is_complete_or_after_the_archive_changed(toy):
    with pytest.raises(SystemExit, match="Run fetch to completion"):
        toy.l3d.main(["parse"])
    toy.l3d.main(["fetch"])
    toy.archive.chmod(0o644)
    with toy.archive.open("a") as f:
        f.write("{}\n")
    with pytest.raises(SystemExit, match="differs from the one the fetch manifest"):
        toy.l3d.main(["parse"])


def test_compare_refuses_an_edited_parse_table_or_match_table(toy):
    toy.l3d.main(["fetch"])
    toy.l3d.main(["parse"])
    f = toy.records / "parse/works.parquet"
    f.chmod(0o644)
    pd.read_parquet(f).head(1).to_parquet(f, index=False)
    with pytest.raises(SystemExit, match="works.parquet differs from the parse manifest"):
        toy.l3d.main(toy.compare_args())


def test_compare_refuses_a_match_table_unlike_its_manifest(toy):
    toy.l3d.main(["fetch"])
    toy.l3d.main(["parse"])
    pd.read_parquet(toy.matches).head(2).to_parquet(toy.matches, index=False)
    with pytest.raises(SystemExit, match="differs from its manifest"):
        toy.l3d.main(toy.compare_args())


def test_dry_runs_send_nothing_and_write_only_under_out(toy, scratch, monkeypatch):
    def no_client(*a, **k):
        raise AssertionError("a dry run must never build a client")

    monkeypatch.setattr(toy.l3d, "make_client", no_client)
    toy.git(" M config/institutions_l3b_v2_1.yaml")  # a dry run skips the clean-tree check
    out = scratch
    toy.l3d.main(["fetch", "--dry-run", "--limit", "2", "--out", str(out / "plan")])
    toy.l3d.main(["fetch", "--dry-run", "--limit", "2", "--out", str(out / "plan")])  # again
    plan = json.loads((out / "plan/fetch_plan.json").read_text())
    assert plan["target"] == 2 and plan["list_requests"] == 1 and plan["to_send"] == 2
    assert plan["dry_run"] and plan["stage"] == "fetch_plan"
    assert set(plan["first_batch_urls"]) == set(oa.FILTER_KEYS)
    assert toy.written() == [] and toy.fake.sent == []
    with pytest.raises(SystemExit, match="never writes into"):
        toy.l3d.main(["parse", "--dry-run", "--out", str(toy.records / "x")])
    with pytest.raises(SystemExit, match="dry run only"):
        toy.l3d.main(["parse", "--out", str(out / "p")])


def test_dry_run_parse_and_compare_on_a_scratch_archive(toy, scratch):
    toy.l3d.main(["fetch", "--limit", "3"])  # a pilot: no fetch manifest
    out = scratch
    toy.git(" M scripts/revision/l3d_openalex.py")
    toy.l3d.main(["parse", "--dry-run", "--out", str(out / "parse")])
    toy.l3d.main(["parse", "--dry-run", "--out", str(out / "parse")])  # re-runnable
    pm = json.loads((out / "parse/manifest.json").read_text())
    assert pm["dry_run"] and pm["counts"]["answered"] == 3
    args = toy.compare_args("dry") + ["--dry-run", "--out", str(out / "cmp")]
    toy.l3d.main([*args, "--parse-dir", str(out / "parse")])
    cm = json.loads((out / "cmp/manifest.json").read_text())
    assert cm["dry_run"] and cm["headline"]["publications_compared"] == 3
    assert not (toy.records / "parse").exists() and not (toy.records / "compare_dry").exists()
    with pytest.raises(SystemExit, match="dry run"):  # production refuses dry-run parse tables
        toy.git("")
        toy.l3d.check_parse(out / "parse", required=True)


def test_a_refused_probe_never_feeds_the_institution_registry(tmp_path):
    """Fault: works returned under a refused key (a filter ignored) are not answers."""
    fake = FakeOA(simple_works(["10"]), key="ids.pmid")
    fake.ignore_filter = {"pmid"}  # the stray work's institution list is empty; add one
    stray = work(9, 99999999, [authorship("Stray, Nowhere", [inst(999, "0abcdef12")])])
    fake.queue = [httpx.Response(200, json={"meta": {"count": 1}, "results": [stray]})]
    c, _ = make(tmp_path, fake)
    oa.run_fetch(c, [], ["10"])
    lines = lines_of(tmp_path)
    reg = oa.institution_registry(lines)
    assert "I999" not in reg and "I0" in reg
    assert {r["openalex_id"] for r in oa.parse_archive(lines, ["10"])["institutions"]} == {"I0"}


def test_malformed_results_fail_the_check_without_an_exception():
    v = oa.check_batch({"results": ["x", {"ids": ["not", "a", "dict"]}, None]}, ["1"])
    assert not v["consistent"] and not v["verified"] and "not asked" in v["check"]
    assert not oa.check_batch({"meta": {}}, ["1"])["verified"]
    assert not oa.check_single({"id": "W1"}, "W1", "1")["verified"]  # no authorship list


def test_a_route_without_an_institution_is_kept_on_its_strings():
    s1 = "Grupo Uno, Calle 5, Bogota, Colombia"
    [u1] = oa.unit_ids_of(s1)
    sid = units_v2.string_id(s1)
    occ = pd.DataFrame([("1", sid, u1)], columns=["pmid", "string_id", "unit_id"])
    insts = oa.our_institutions(
        pd.DataFrame({"unit_id": [u1], "institution_id": [""], "route": ["not_identifiable"]})
    )
    lines = [
        {
            "kind": "works",
            "status_code": 200,
            "verified": True,
            "key_ok": True,
            "filter_key": "pmid",
            "pmids": ["1"],
            "body": {"results": [work(1, 1, [authorship(s1, [inst(1, "059yx9a68", "CO")])])]},
        }
    ]
    rows = oa.parse_archive(lines, ["1"])
    t = {k: pd.DataFrame(v) for k, v in rows.items()}
    reg = {r["openalex_id"]: r for r in rows["institutions"]}
    comp = oa.compare(
        occ,
        {sid: oa.join_key(s1)},
        {"1": {"year": 2020, "period": "2020"}},
        t["works"],
        t["affiliations"],
        t["work_institutions"],
        reg,
        insts,
    )
    [s] = comp.strings
    assert s["route"] == "not_identifiable" and s["outcome"] == "theirs_only"
    assert s["country_code"] == "CO"  # OpenAlex's country where we give none


def test_the_script_stops_cleanly_on_an_archive_with_two_keys(toy):
    toy.l3d.main(["fetch", "--limit", "1"])
    toy.archive.chmod(0o644)
    extra = {"kind": "works", "status_code": 200, "body": {}, "key_ok": True, "filter_key": "pmid"}
    with toy.archive.open("a") as f:
        f.write(json.dumps(extra) + "\n")
    with pytest.raises(SystemExit, match="The archive: .*more than one filter key"):
        toy.l3d.main(["fetch", "--dry-run"])


def test_a_dry_run_never_writes_into_data_or_frozen_folders(toy):
    for d in (
        "data/labels_v2/x",
        "outputs/x",
        "Reports/x",
        "outputs_v2/l3_openalex",
        "outputs_v2/l1_cohort",
        "src",
        "config",
        "",
    ):
        with pytest.raises(SystemExit, match="never writes into the project tree"):
            toy.l3d.main(["parse", "--dry-run", "--out", str(toy.root / d)])
    assert not (toy.root / "outputs_v2/l1_cohort").exists() and not (toy.root / "src").exists()


def test_route_label_names_one_route_or_mixed():
    assert oa.route_label({"first_round"}) == "first_round"
    assert oa.route_label({"first_round", "web_search"}) == "mixed"
    assert oa.route_label({""}) == oa.route_label(set()) == ""


def test_join_key_is_the_same_with_and_without_an_email_whatever_the_spacing():
    """Fault: tidying the spacing only where an address was removed made the two keys differ."""
    plain = "Dept of Medicine , Univ of Iowa , Iowa City , USA"
    assert oa.join_key(plain) == oa.join_key(plain + ". Electronic address: a.b@example.org")
    assert oa.join_key(plain) == "dept of medicine, univ of iowa, iowa city, usa"


def test_parse_and_compare_refuse_a_changed_network_series(toy):
    toy.l3d.main(["fetch"])
    c = pd.read_parquet(toy.l3d.COHORT)
    c.loc[c["pmid"].eq(105), "in_network_series"] = True
    c.to_parquet(toy.l3d.COHORT, index=False)
    with pytest.raises(SystemExit, match="differ from the ones fetched"):
        toy.l3d.main(["parse"])


def test_compare_refuses_a_fetch_manifest_unlike_the_parse_one(toy):
    toy.l3d.main(["fetch"])
    toy.l3d.main(["parse"])
    f = toy.records / "fetch/manifest.json"
    f.chmod(0o644)
    f.write_text(f.read_text().replace('"run_id"', '"run_id_"', 1))
    with pytest.raises(SystemExit, match="fetch manifest differs"):
        toy.l3d.main(toy.compare_args())


def test_dry_runs_on_an_archive_that_answers_nothing(toy, scratch):
    out = scratch
    toy.l3d.main(
        ["parse", "--dry-run", "--archive", str(out / "none.jsonl"), "--out", str(out / "p")]
    )
    args = toy.compare_args("empty") + ["--dry-run", "--out", str(out / "c")]
    toy.l3d.main([*args, "--parse-dir", str(out / "p")])
    cov = pd.read_csv(out / "c/coverage.csv").set_index("measure")["value"]
    assert cov["publications_not_answered"] == 4 and cov["oa_strings"] == 0


# --------------------------------------------------------------------------------------
# Review faults (27 Nov 2026): each test is built from the fault a probe or mutation showed
# --------------------------------------------------------------------------------------


def test_a_dry_run_out_inside_the_project_is_refused_and_nothing_is_removed(toy):
    """Fault: a dry run with --out in another step's records (outputs_v2/l1_cohort) force-deleted
    that step's read-only, write-once manifest."""
    other = toy.root / "outputs_v2/l1_cohort"
    other.mkdir(parents=True)
    man, report = other / "manifest.json", other / "report.md"
    man.write_text('{"write_once": true}\n')
    report.write_text("a record\n")
    read = [man, report]
    for f in read:
        f.chmod(0o444)
    for args in (
        ["fetch", "--dry-run", "--out", str(other)],
        ["parse", "--dry-run", "--out", str(other)],
        [*toy.compare_args("x"), "--dry-run", "--out", str(other)],
    ):
        with pytest.raises(SystemExit, match="never writes into the project tree"):
            toy.l3d.main(args)
    assert {mode(f) for f in read} == {"0o444"}
    assert json.loads(man.read_text()) == {"write_once": True}
    assert sorted(f.name for f in other.iterdir()) == ["manifest.json", "report.md"]


def test_a_dry_run_never_replaces_files_no_dry_run_of_this_script_wrote(toy, scratch):
    out = scratch / "foreign"
    out.mkdir()
    (out / "manifest.json").write_text('{"stage": "parse", "dry_run": false}\n')
    (out / "works.parquet").write_text("not ours\n")
    with pytest.raises(SystemExit, match="Nothing was removed"):
        toy.l3d.main(["parse", "--dry-run", "--out", str(out)])
    assert (out / "works.parquet").read_text() == "not ours\n"
    # a dry run's own earlier files are replaced, but never a read-only one
    mine = scratch / "mine"
    toy.l3d.main(["parse", "--dry-run", "--out", str(mine)])
    toy.l3d.main(["parse", "--dry-run", "--out", str(mine)])
    (mine / "works.parquet").chmod(0o444)
    before = sorted(f.name for f in mine.iterdir())
    with pytest.raises(SystemExit, match="read-only works.parquet. Nothing was removed"):
        toy.l3d.main(["parse", "--dry-run", "--out", str(mine)])
    assert sorted(f.name for f in mine.iterdir()) == before


def test_a_dry_run_checks_its_inputs_before_it_touches_out(toy, scratch):
    """Fault: compare --dry-run removed the files in --out before it checked that --institutions
    exists. A refused run leaves --out as it was; and a compare dry run never replaces another
    stage's files (a parse dry run's manifest.json)."""
    toy.l3d.main(["fetch", "--limit", "3"])
    toy.git(" M scripts/revision/l3d_openalex.py")
    parse, cmp = scratch / "p", scratch / "c"
    toy.l3d.main(["parse", "--dry-run", "--out", str(parse)])
    dry = ["--dry-run", "--out", str(cmp), "--parse-dir", str(parse)]
    toy.l3d.main([*toy.compare_args("dry"), *dry])
    before = {f.name: f.read_bytes() for f in cmp.iterdir()}
    for bad, msg in (
        (["--institutions", "data/labels_v2/ror/none.parquet"], "does not exist"),
        (["--institutions", "data/labels_v2/ror/matches_all.parquet", "--name", "BAD"], "--name"),
    ):
        args = ["compare", "--name", "dry", *bad, *dry]
        with pytest.raises(SystemExit, match=msg):
            toy.l3d.main(args)
        assert {f.name: f.read_bytes() for f in cmp.iterdir()} == before
    into_parse = ["--dry-run", "--out", str(parse), "--parse-dir", str(parse)]
    with pytest.raises(SystemExit, match="no compare dry run of this script recorded"):
        toy.l3d.main([*toy.compare_args("dry"), *into_parse])
    assert json.loads((parse / "manifest.json").read_text())["stage"] == "parse"
    toy.l3d.PERIODS.unlink()  # an input read late (after the dump) is still read first
    with pytest.raises(SystemExit, match="periods file"):
        toy.l3d.main([*toy.compare_args("dry"), *dry])
    assert {f.name: f.read_bytes() for f in cmp.iterdir()} == before


def test_a_refusal_on_single_fetches_stops_the_run_and_never_completes(tmp_path):
    """Fault: a 403 (or 401, 402) on every single fetch was taken as a final answer; the fetch
    completed and its cut works stayed truncated, left out of the comparison."""
    many = [authorship(f"Univ {i}, Rome, Italy", [inst(i)]) for i in range(100)]
    pmids = [str(p) for p in range(10, 20)]
    fake = FakeOA({p: [work(int(p), p, many)] for p in pmids}, key="pmid")
    fake.single_code = {f"W{p}": 403 for p in pmids}
    c, sleeps = make(tmp_path, fake)
    stats = oa.run_fetch(c, [], pmids)
    assert stats.stopped and stats.refused_status == 403
    assert stats.single_requests == 1 and stats.singles_final_errors == 0 and sleeps == []
    st = oa.fetch_status(lines_of(tmp_path), pmids)
    assert not st["complete"] and st["singles_pending"] == 10 and st["singles_final_error"] == []
    for code in (401, 402, 403):
        line = {"kind": "work", "status_code": code}
        assert oa.is_refused(line) and not oa.is_final_error(line)
    for code in (400, 404, 410):
        assert oa.is_final_error({"kind": "work", "status_code": code})
    assert oa.is_final_error({"kind": "works", "status_code": 414})
    assert not oa.is_final_error({"kind": "work", "status_code": 414})
    assert not oa.is_final_error({"kind": "work", "status_code": 405})  # a failure, not an answer


def test_a_refusal_on_a_list_call_stops_at_once_and_leaves_the_key_open(tmp_path):
    fake = FakeOA(simple_works(["10"]), key="ids.pmid")
    fake.queue = [httpx.Response(403, json={"error": "budget"})]
    c, sleeps = make(tmp_path, fake)
    stats = oa.run_fetch(c, [], ["10"])
    assert stats.stopped and stats.refused_status == 403 and not stats.key_unconfirmed
    assert len(fake.sent) == 1 and sleeps == []  # not retried; ids.pmid was never tried
    assert oa.confirmed_key(lines_of(tmp_path)) is None
    pmids = [str(p) for p in range(10, 260)]
    fake2 = FakeOA(simple_works(pmids), key="pmid")
    c2, _ = make(tmp_path, fake2, name="b.jsonl")
    oa.run_fetch(c2, [], pmids, limit=100)
    fake2.queue = [httpx.Response(402)]
    s = oa.run_fetch(c2, lines_of(tmp_path, "b.jsonl"), pmids)
    assert s.stopped and s.refused_status == 402 and s.batches_failed == 1
    assert len(fake2.sent) == 2
    assert not oa.fetch_status(lines_of(tmp_path, "b.jsonl"), pmids)["complete"]


def test_fetch_stops_on_a_refusal_with_its_reason_and_writes_no_manifest(toy):
    toy.fake.queue = [httpx.Response(401, json={"error": "fake"})]
    with pytest.raises(SystemExit, match="refused the requests \\(HTTP 401\\)"):
        toy.l3d.main(["fetch"])
    assert not (toy.records / "fetch/manifest.json").exists()


def test_100_authorships_listed_trigger_a_single_fetch_even_when_the_counts_agree(tmp_path):
    """Fault: the list view cuts at 100 authorships, and a cut list can still show every
    institution counted; 100 listed alone triggers the single fetch, and the fetch is not
    complete while it is pending (here it ends on a 503)."""
    many = [authorship(f"Univ {i}, Rome, Italy", [inst(i)]) for i in range(100)]
    w = work(1, 10, many)  # institutions_distinct_count 100, the 100 listed
    assert oa.single_reason(w).startswith("100 authorships")
    assert oa.single_reason(work(2, 11, many[:99])) == ""
    fake = FakeOA({"10": [w]}, key="pmid")
    fake.single_code = {"W1": 503}
    c, _ = make(tmp_path, fake)
    stats = oa.run_fetch(c, [], ["10"])
    assert stats.single_requests == 1 and stats.singles_failed == 1 and not stats.stopped
    st = oa.fetch_status(lines_of(tmp_path), ["10"])
    assert st["singles_needed"] == 1 and st["singles_pending"] == 1 and not st["complete"]


def test_fetch_writes_no_manifest_while_a_single_fetch_is_pending(toy):
    many = [authorship(f"Univ {i}, Rome, Italy", [inst(i)]) for i in range(100)]
    toy.fake.works["101"] = [work(101, 101, many)]
    toy.fake.single_code = {"W101": 503}
    toy.l3d.main(["fetch"])
    assert not (toy.records / "fetch/manifest.json").exists()
    st = oa.fetch_status(ror.read_archive(toy.archive)[0], ["101", "102", "103", "104"])
    assert st["missing"] == 0 and st["singles_pending"] == 1


def test_a_cut_work_whose_single_fetch_fails_stays_truncated_and_out_of_the_publication_rows(
    l3d, tmp_path
):
    """Fault: a work listed with 100 authorships whose single fetch ends final (404) is still
    cut: truncated, and its publication is not compared (its strings are)."""
    many = [authorship(IOWA, [inst(1, "036jqmy94", "US")])]
    many += [authorship(f"Univ {i}, Rome, Italy", [inst(i)]) for i in range(2, 101)]
    fake = FakeOA({"10": [work(1, 10, many)]}, key="pmid")  # W1 not found singly: 404
    c, _ = make(tmp_path, fake)
    oa.run_fetch(c, [], ["10"])
    lines = lines_of(tmp_path)
    assert oa.fetch_status(lines, ["10"])["complete"]
    [w] = oa.parse_archive(lines, ["10"])["works"]
    assert w["n_authorships"] == 100 and w["single_status"] == "final 404"
    assert w["source"] == "list" and w["truncated"]
    comp, strings, pubs = run_compare(
        l3d, {"10": [IOWA]}, {IOWA: ("036jqmy94", "first_round")}, lines=lines
    )
    [p] = comp.publications
    assert p["status"] == "truncated" and p["shared"] is None and not p["both_with_ror"]
    iowa = strings.loc[strings["tier"].eq("normalized")].iloc[0]
    assert iowa["compared"] and iowa["outcome"] == "same"
    assert l3d.publication_rows(pubs, None)["publications"].tolist() == [0, 0]


def test_a_units_join_needs_every_unit_of_the_string_in_the_publication():
    """Fault: the second tier must not join a string of two institutions to a publication that
    holds only one of them."""
    a, b = "Dept A, Univ X, Boston, USA", "Dept B, Univ Y, Paris, France"
    theirs_raw = f"1 {a}; {b}"
    [ua], [ub] = oa.unit_ids_of(a), oa.unit_ids_of(b)
    assert oa.unit_ids_of(theirs_raw) == [ua, ub]
    theirs = [
        {
            "pmid": "1",
            "oa_string_id": "t",
            "join_key": oa.join_key(theirs_raw),
            "unit_ids": "|".join(oa.unit_ids_of(theirs_raw)),
        }
    ]
    only_a = [{"pmid": "1", "string_id": "sa", "join_key": oa.join_key(a), "unit_id": ua}]
    assert oa.match_strings(only_a, theirs)[0]["tier"] == "none"
    both = [*only_a, {"pmid": "1", "string_id": "sb", "join_key": oa.join_key(b), "unit_id": ub}]
    got = oa.match_strings(both, theirs)[0]
    assert got["tier"] == "units" and got["unit_ids"] == "|".join(sorted([ua, ub]))


def test_with_several_works_for_one_pmid_the_most_authorships_is_compared():
    """Fault: with two works for one PMID, the one with more authorships is the one used."""
    small = work(3, 1, [authorship(IOWA, [inst(1, "036jqmy94")])])
    big = work(12, 1, [authorship(IOWA, [inst(2, UNIV)]), authorship(MAYO, [inst(3, "02qp3tb03")])])
    lines = [
        {
            "kind": "works",
            "status_code": 200,
            "verified": True,
            "key_ok": True,
            "filter_key": "pmid",
            "pmids": ["1"],
            "body": {"results": [small, big]},
        }
    ]
    rows = oa.parse_archive(lines, ["1"])
    assert [r["openalex_id"] for r in rows["works"] if r["chosen"]] == ["W12"]
    assert {r["institution_openalex_id"] for r in rows["work_institutions"]} == {"I2", "I3"}
    assert {r["openalex_id"] for r in rows["affiliations"]} == {"W12"}
    # a tie goes to the lowest W number as a number: W3 before W12
    lines[0]["body"]["results"] = [work(12, 1, [authorship(IOWA, [inst(2)])]), small]
    rows = oa.parse_archive(lines, ["1"])
    assert [r["openalex_id"] for r in rows["works"] if r["chosen"]] == ["W3"]


def test_only_answers_under_the_confirmed_key_answer_a_pmid():
    """Fault: an empty answer is verified (consistent and complete) but proves no key; under a
    key the archive does not confirm, it answers nothing."""
    empty_body = {"meta": {"count": 0}, "results": []}
    empty = {
        "kind": "works",
        "status_code": 200,
        "body": empty_body,
        "filter_key": "pmid",
        "pmids": ["1", "2"],
        **oa.check_batch(empty_body, ["1", "2"]),
    }
    assert empty["verified"] and not empty["key_ok"]
    body = {"meta": {"count": 1}, "results": [work(3, 3, [])]}
    good = {
        "kind": "works",
        "status_code": 200,
        "body": body,
        "filter_key": "ids.pmid",
        "pmids": ["3"],
        **oa.check_batch(body, ["3"]),
    }
    lines = [good, empty]
    assert oa.confirmed_key(lines) == "ids.pmid"
    assert oa.answering_lines(lines, "ids.pmid") == {"3": 0}
    st = oa.fetch_status(lines, ["1", "2", "3"])
    assert st["missing"] == 2 and not st["complete"]


def test_the_client_keeps_the_decided_rate_and_counts_the_archive_last_second(l3d, tmp_path):
    """Faults no test caught: a limiter at a rate other than the decided requests_per_second,
    and one that forgets the sends of the last second before a resume."""
    archive = tmp_path / "a.jsonl"
    now = datetime.now(UTC)
    sends = [
        {"kind": "works", "attempt": 1, "sent_at": (now - timedelta(seconds=s)).isoformat()}
        for s in (0.05, 0.1, 0.15, 30.0)
    ]
    archive.write_text("".join(json.dumps(x) + "\n" for x in sends))
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    c = l3d.make_client(SETTINGS, archive, http=http, run_id="r1")
    assert c.limiter.max_requests == SETTINGS["rate_limit"]["requests_per_second"] == 5
    assert c.limiter.window == 1.0
    assert len(c.limiter.sent) == 3  # the three sends of the last second, not the one 30 s ago
    assert c.http.headers["User-Agent"] == SETTINGS["user_agent"]


def test_an_archive_line_of_another_run_stops_the_fetch_before_the_manifest(toy):
    toy.l3d.main(["fetch", "--limit", "1"])
    with toy.archive.open("a") as f:
        f.write(json.dumps({"kind": "works", "run_id": "another-run", "attempt": 0}) + "\n")
    with pytest.raises(SystemExit, match="do not carry this run's id"):
        toy.l3d.main(["fetch"])
    assert not (toy.records / "fetch/manifest.json").exists()


def test_an_unmapped_string_is_not_compared(l3d):
    """Fault: a string in raw_affiliation_strings but missing from affiliations[] has no
    institution from OpenAlex, and scored ours_only while its publication's sets agreed."""
    a = authorship("Some other string, Iowa City", [inst(1, "036jqmy94", "US")])
    a["raw_affiliation_strings"].append(IOWA)
    comp, strings, pubs = run_compare(
        l3d, {"1": [IOWA]}, {IOWA: ("036jqmy94", "first_round")}, works={"1": [work(1, 1, [a])]}
    )
    iowa = strings.loc[strings["tier"].eq("normalized")].iloc[0]
    assert iowa["basis"] == "unmapped" and not iowa["compared"] and iowa["outcome"] == ""
    assert pubs.loc[0, "status"] == "compared" and pubs.loc[0, "jaccard"] == 1.0
    assert l3d.string_rows(strings, None).loc[0, "strings"] == 0


def test_ambiguous_mappings_are_kept_out_of_the_headline_string_rates(l3d):
    """Fault: an authorship without affiliations[] gives each of its strings all its
    institutions; two strings each matching ours exactly scored overlap, and the headline exact
    rate read 0 for 2 of 2 right."""
    amb = authorship(
        [IOWA, MAYO], [inst(1, "036jqmy94", "US"), inst(2, "02qp3tb03", "US")], affiliations=False
    )
    exact = authorship(IOWA, [inst(1, "036jqmy94", "US")])
    table = {IOWA: ("036jqmy94", "first_round"), MAYO: ("02qp3tb03", "first_round")}
    works = {"2": [work(2, 2, [amb])], "3": [work(3, 3, [exact])]}
    _, strings, _ = run_compare(l3d, {"2": [IOWA, MAYO], "3": [IOWA]}, table, works=works)
    two, three = strings.loc[strings["pmid"].eq("2")], strings.loc[strings["pmid"].eq("3")]
    assert two["basis"].tolist() == ["authorship_ambiguous"] * 2
    assert two["outcome"].tolist() == ["overlap", "overlap"] and two["compared"].all()
    assert three["basis"].tolist() == [oa.EXACT] and three["outcome"].tolist() == ["same"]
    head = l3d.string_rows(strings.loc[strings["basis"].eq(oa.EXACT)], None).iloc[0]
    assert (head["strings"], head["same"], head["exact"]) == (1, 1, 1.0)
    per = l3d.string_rows(strings, "basis").set_index("group")
    assert per.loc["authorship_ambiguous", "strings"] == 2 and per.loc[oa.EXACT, "strings"] == 1
    assert oa.string_basis("affiliations", False) == oa.EXACT
    assert oa.string_basis("affiliations", True) == "inconsistent"
    assert oa.string_basis("authorship", False) == "authorship"
    assert oa.string_basis("affiliations|unmapped", False) == "mixed"
    assert oa.string_basis("unmapped", False) == "unmapped"


def test_an_unmapped_occurrence_does_not_make_a_mapped_string_inconsistent():
    a1 = authorship(IOWA, [inst(1, "036jqmy94")])
    a2 = authorship("Other Place, Ames, USA", [inst(2)])
    a2["raw_affiliation_strings"].append(IOWA)  # listed, not mapped, in the second authorship
    lines = [
        {
            "kind": "works",
            "status_code": 200,
            "verified": True,
            "key_ok": True,
            "filter_key": "pmid",
            "pmids": ["1"],
            "body": {"results": [work(1, 1, [a1, a2])]},
        }
    ]
    aff = {r["affiliation_text"]: r for r in oa.parse_archive(lines, ["1"])["affiliations"]}
    row = aff[IOWA]
    assert row["mapping"] == "affiliations|unmapped" and not row["inconsistent"]
    assert row["institution_ids"] == "I1" and row["n_authorships"] == 2


def test_variants_of_one_string_count_once(l3d):
    """Fault: OpenAlex's string with and without an e-mail, in two authorships, were two rows
    that both joined our one string, so it was counted twice."""
    plain = authorship(IOWA, [inst(1, "036jqmy94", "US")])
    mailed = authorship(IOWA + ". Electronic address: a@example.org", [inst(1, "036jqmy94", "US")])
    table = {IOWA: ("036jqmy94", "first_round")}
    works = {"3": [work(3, 3, [plain, mailed])]}
    _, strings, _ = run_compare(l3d, {"3": [IOWA]}, table, works=works)
    [s] = strings.to_dict("records")
    assert s["compared"] and s["n_oa_variants"] == 2 and s["outcome"] == "same"
    assert s["basis"] == oa.EXACT and not s["variants_disagree"]
    assert l3d.string_rows(strings, None).loc[0, "with_oa_variants"] == 1
    # variants that name different institutions: one row, flagged, out of the exact basis
    other = authorship(IOWA + ". Electronic address: a@example.org", [inst(2, "02qp3tb03", "US")])
    works = {"3": [work(3, 3, [plain, other])]}
    _, strings, _ = run_compare(l3d, {"3": [IOWA]}, table, works=works)
    [s] = strings.to_dict("records")
    assert s["variants_disagree"] and s["basis"] == "inconsistent" and s["outcome"] == "overlap"


def test_a_work_without_institutions_is_coverage_not_disagreement(l3d):
    """Fault: a work OpenAlex lists without any institution counted as compared with Jaccard 0,
    pulling the headline down for OpenAlex's coverage, not for our assignments."""
    table = {IOWA: ("036jqmy94", "first_round"), MAYO: ("02qp3tb03", "first_round")}
    works = {
        "1": [work(1, 1, [authorship(IOWA, []), authorship(MAYO, [])])],
        "2": [work(2, 2, [authorship(IOWA, [inst(5, "", "US")])])],  # an institution, no ROR
        "3": [work(3, 3, [authorship(IOWA, [inst(1, "036jqmy94", "US")])])],
    }
    comp, strings, pubs = run_compare(
        l3d, {"1": [IOWA, MAYO], "2": [IOWA], "3": [IOWA]}, table, works=works
    )
    st = pubs.set_index("pmid")
    assert st.loc["1", "status"] == "oa_no_institutions" and pd.isna(st.loc["1", "jaccard"])
    assert st.loc["2", "status"] == "compared" and not st.loc["2", "both_with_ror"]
    assert st.loc["3", "both_with_ror"] and st.loc["3", "jaccard"] == 1.0
    rows = l3d.publication_rows(pubs, None).set_index("set")
    assert rows.loc["both_with_ror", "publications"] == 1
    assert rows.loc["both_with_ror", "micro_jaccard"] == 1.0
    assert rows.loc["all_compared", "publications"] == 2
    assert rows.loc["all_compared", "micro_jaccard"] == 0.5


def test_related_and_the_top_level_follow_ror_parent_links_in_the_dump(l3d):
    """Fault: 'related' looked only at institutions seen in an authorship, so our university
    beside OpenAlex's medical school of it (the university never in an authorship) read as
    'different'. The dump's parent links relate them, and both sides roll up to the
    top-level ROR parent (plan A11, the main-text institution level)."""
    tree = oa.RorTree(oa.ror_tree_records(HIERARCHY))
    assert tree.top(HOSPITAL) == UNIV and tree.top("0aaaaaa11") == UNIV
    assert tree.current("0aaaaaa11") == SCHOOL and tree.top("0zzzzzz11") == "0zzzzzz11"
    assert tree.related(UNIV, HOSPITAL) and tree.related(HOSPITAL, UNIV)
    assert tree.related(SCHOOL, "0aaaaaa11") and not tree.related(HOSPITAL, "02qp3tb03")
    reg = {"I2": {"ror_id": SCHOOL, "lineage": "I1|I2"}}  # I1 (the university) only in lineage
    assert not oa.Lineage(reg, {}).related({UNIV}, ["I2"])
    assert oa.Lineage(reg, {}, tree).related({UNIV}, ["I2"])
    loop = oa.RorTree(
        oa.ror_tree_records(
            [ror_record("01aaaaa11", ["02bbbbb22"]), ror_record("02bbbbb22", ["01aaaaa11"])]
        )
    )
    assert loop.ancestors("01aaaaa11") == {"02bbbbb22"}  # a cycle ends
    # ours: the hospital; theirs: the university. Exact: different (related); top: the same
    w = work(1, 1, [authorship(IOWA, [inst(7, UNIV, "US")])])
    table = {IOWA: (HOSPITAL, "first_round")}
    _, strings, pubs = run_compare(l3d, {"1": [IOWA]}, table, works={"1": [w]}, tree=tree)
    [s] = strings.to_dict("records")
    assert s["outcome"] == "different" and s["related"] and s["outcome_top"] == "same"
    assert pubs.loc[0, "jaccard"] == 0.0 and pubs.loc[0, "jaccard_top"] == 1.0
    head = l3d.string_rows(strings, None).iloc[0]
    assert (head["exact"], head["same_or_related"], head["top_exact"]) == (0.0, 1.0, 1.0)
    # a local ID of ours whose top-level parent is a ROR institution rolls up to it
    table = {IOWA: ("LOC-00000000aa", "web_search", SCHOOL)}
    _, strings, pubs = run_compare(l3d, {"1": [IOWA]}, table, works={"1": [w]}, tree=tree)
    assert strings.loc[0, "outcome"] == "theirs_only" and strings.loc[0, "outcome_top"] == "same"
    assert pubs.loc[0, "n_ours_local_rolled_up"] == 1 and pubs.loc[0, "jaccard_top"] == 1.0


def test_compare_takes_the_assembled_table_only_with_its_manifest(toy, scratch):
    """Fault: the assembled unit_institution table was taken on its hash alone, any other table
    too, and a later pass's match table would read as first_round."""
    toy.l3d.main(["fetch"])
    toy.l3d.main(["parse"])
    lab = toy.root / "data/labels_v2/ror"
    final = lab / "unit_institution_all.parquet"
    pd.DataFrame(
        {
            "unit_id": toy.units,
            "institution_id": ["05vspf741", "02qp3tb03", None, "05vspf741", "LOC-0123456789"],
            "id_kind": ["ror", "ror", "none", "ror", "local"],
            "institution_name": ["a", "b", "c", "d", "e"],
            "country_code": ["US", "US", "", "US", "SE"],
            "city": [""] * 5,
            "types": [""] * 5,
            "route": ["first_round", "second_pass", "unmatched", "direct_id", "web_search"],
            "top_parent_id": [None, None, None, None, "056d84691"],
            "flags": [""] * 5,
        }
    ).to_parquet(final, index=False)
    args = ["compare", "--institutions", "data/labels_v2/ror/unit_institution_all.parquet"]
    with pytest.raises(SystemExit, match="has no manifest"):
        toy.l3d.main([*args, "--name", "final"])
    web = toy.root / "outputs_v2/l3_websearch"
    web.mkdir(parents=True)
    (web / "assemble_all_manifest.json").write_text(json.dumps({"output_sha256": "0" * 64}))
    with pytest.raises(SystemExit, match="differs from its manifest"):
        toy.l3d.main([*args, "--name", "final"])
    (web / "assemble_all_manifest.json").write_text(
        json.dumps({"output_sha256": toy.l3d.sha(final), "scratch": False})
    )
    toy.l3d.main([*args, "--name", "final"])
    cm = json.loads((toy.records / "compare_final/manifest.json").read_text())
    assert cm["institutions_table"]["kind"] == "assembled"
    assert cm["institutions_by_route"]["web_search"] == 1
    pubs = pd.read_parquet(toy.records / "compare_final/publications.parquet").set_index("pmid")
    assert pubs.loc["104", "n_ours_local_rolled_up"] == 1 and pubs.loc["104", "jaccard_top"] == 1
    # any other table: refused in production, taken (unrecorded) by a dry run
    other = toy.root / "data/labels_v2/elsewhere.parquet"
    other.write_bytes(final.read_bytes())
    with pytest.raises(SystemExit, match="neither a first-round match table"):
        toy.l3d.main(["compare", "--institutions", str(other), "--name", "other"])
    toy.git(" M src/ai_diabetology/openalex.py")
    dry = ["--dry-run", "--out", str(scratch / "c"), "--parse-dir", str(toy.records / "parse")]
    toy.l3d.main(["compare", "--institutions", str(other), "--name", "other", *dry])
    dm = json.loads((scratch / "c/manifest.json").read_text())
    assert dm["institutions_table"]["kind"] is None
    # a later pass's match table is refused, dry run or not
    (lab / "matches_second.parquet").write_bytes(toy.matches.read_bytes())
    later = ["compare", "--institutions", "data/labels_v2/ror/matches_second.parquet"]
    with pytest.raises(SystemExit, match="not a first-round match table"):
        toy.l3d.main([*later, "--name", "second", *dry])


FINAL_TABLE = "data/labels_v2/ror/unit_institution_all.parquet"
FINAL_COMPARE = ["compare", "--institutions", FINAL_TABLE, "--name", "final"]


def final_local_table(toy):
    """The final L3 table with the columns l3c_local.py assemble writes, for the toy's five
    units (in order: Iowa medicine 101, Mayo 102, Clinica Nueva 102, Iowa surgery 103,
    Karolinska 104): a ROR ID of each ROR route, a local ID (its own top parent, as in the real
    table) and a unit not identifiable (no ID, no top parent)."""
    lab = toy.root / "data/labels_v2/ror"
    final = lab / "unit_institution_all.parquet"
    pd.DataFrame(
        {
            "unit_id": toy.units,
            "institution_id": ["05vspf741", "02qp3tb03", None, "LOC-0123456789", "056d84691"],
            "id_kind": ["ror", "ror", "none", "local", "ror"],
            "institution_name": ["a", "b", "c", "d", "e"],
            "country_code": ["US", "US", "", "US", "SE"],
            "city": ["Iowa City", "Rochester", "", "Iowa City", "Stockholm"],
            "route": ["first_round", "offline_ror", "not_identifiable", "local", "direct_id"],
            "top_parent_id": ["05vspf741", "02qp3tb03", None, "LOC-0123456789", "056d84691"],
            "flags": ["", "", "not_identifiable", "", ""],
        }
    ).to_parquet(final, index=False)
    return final


def write_local_assemble_manifest(toy, recorded, **fields):
    """outputs_v2/l3_local/assemble_manifest.json as l3c_local.py assemble writes it: the
    hashes of its outputs under `outputs`, keyed by their paths in the project."""
    d = toy.root / "outputs_v2/l3_local"
    d.mkdir(parents=True, exist_ok=True)
    outputs = {"data/labels_v2/ror/local_registry_v2_1.parquet": "1" * 64}
    if recorded is not None:
        outputs[FINAL_TABLE] = recorded
    m = {"step": "assemble", "stage": "assemble", "scratch": False, "outputs": outputs}
    m["counts"] = {"units": 5, "by_id_kind": {"ror": 3, "local": 1, "none": 1}}
    (d / "assemble_manifest.json").write_text(json.dumps(m | fields))
    return d / "assemble_manifest.json"


def test_compare_takes_the_final_table_on_its_l3_local_assemble_manifest(toy):
    """Fault: the web-search route was dropped and the final table is recorded by
    l3c_local.py assemble (outputs_v2/l3_local/assemble_manifest.json, the hash under
    `outputs`), which compare did not read. ROR IDs are compared for id_kind ror; a local ID
    and a unit without an ID take the outcomes an empty ROR set takes (theirs_only, neither)."""
    s = toy.strings
    toy.fake.works["102"] = [
        work(
            102,
            102,
            [
                authorship(s["102"][0], [inst(20, "02qp3tb03", "US")]),
                authorship(s["102"][1], [inst(21, "", "PE")]),  # OpenAlex: no ROR ID
            ],
        )
    ]
    toy.fake.works["104"] = [work(104, 104, [authorship(s["104"][0], [inst(104, "", "SE")])])]
    toy.l3d.main(["fetch"])
    toy.l3d.main(["parse"])
    final = final_local_table(toy)
    man = write_local_assemble_manifest(toy, toy.l3d.sha(final))
    toy.l3d.main(FINAL_COMPARE)
    out = toy.records / "compare_final"
    cm = json.loads((out / "manifest.json").read_text())
    it = cm["institutions_table"]
    assert it["kind"] == "assembled" and it["sha256"] == toy.l3d.sha(final)
    assert it["manifest"]["path"] == "outputs_v2/l3_local/assemble_manifest.json"
    assert it["manifest"]["sha256"] == toy.l3d.sha(man)
    assert it["manifest"]["counts"]["by_id_kind"] == {"ror": 3, "local": 1, "none": 1}
    assert cm["institutions_by_route"] == {
        "first_round": 1,
        "offline_ror": 1,
        "not_identifiable": 1,
        "local": 1,
        "direct_id": 1,
    }
    st = pd.read_parquet(out / "strings.parquet").set_index("route")
    assert st["compared"].all()
    assert st.loc["first_round", "outcome"] == "same"  # ROR against ROR
    assert st.loc["offline_ror", "outcome"] == "same"
    assert st.loc["direct_id", "outcome"] == "ours_only"  # OpenAlex names no ROR institution
    assert st.loc["local", "outcome"] == "theirs_only"  # a local ID is no ROR ID
    assert st.loc["local", "our_local_ids"] == "LOC-0123456789"
    assert st.loc["not_identifiable", "outcome"] == "neither"  # no ID, theirs without ROR
    assert st.loc["not_identifiable", "n_units_without_institution"] == 1
    overall = pd.read_csv(out / "strings_overall.csv").iloc[0]
    assert (overall["same"], overall["ours_only"], overall["theirs_only"]) == (2, 1, 1)
    assert (overall["neither"], overall["theirs_only_ours_local"], overall["both"]) == (1, 1, 2)
    pubs = pd.read_parquet(out / "publications.parquet").set_index("pmid")
    assert pubs.loc["103", "n_ours_local"] == 1 and pubs.loc["103", "n_ours_ror"] == 0
    assert pubs.loc["103", "n_ours_local_rolled_up"] == 0  # its own top parent: no ROR parent
    assert not pubs.loc["103", "both_with_ror"] and pubs.loc["103", "theirs_only"] == 1
    assert pubs.loc["102", "n_units_without_institution"] == 1
    assert pubs.loc["102", "shared"] == 1 and pubs.loc["102", "n_theirs_without_ror"] == 1
    assert pubs["status"].eq("compared").all()
    cov = pd.read_csv(out / "coverage.csv").set_index("measure")["value"]
    assert cov["table_units_with_local_id"] == 1 and cov["table_units_with_institution"] == 4
    assert cov["table_route_offline_ror"] == 1


def test_compare_refuses_the_final_table_unlike_its_l3_local_manifest(toy, scratch):
    """Fault: a final table taken without the record that wrote it, or against a record of
    another table; nothing is written when it is refused, dry run or not."""
    toy.l3d.main(["fetch"])
    toy.l3d.main(["parse"])
    final = final_local_table(toy)
    out = toy.records / "compare_final"
    with pytest.raises(SystemExit, match="has no manifest"):
        toy.l3d.main(FINAL_COMPARE)
    write_local_assemble_manifest(toy, None)  # records the registry, not this table
    with pytest.raises(SystemExit, match="has no manifest"):
        toy.l3d.main(FINAL_COMPARE)
    write_local_assemble_manifest(toy, "0" * 64)  # a hash mismatch
    with pytest.raises(SystemExit, match="differs from its manifest"):
        toy.l3d.main(FINAL_COMPARE)
    toy.git(" M src/ai_diabetology/openalex.py")
    dry = ["--dry-run", "--out", str(scratch / "c"), "--parse-dir", str(toy.records / "parse")]
    with pytest.raises(SystemExit, match="differs from its manifest"):  # a dry run too
        toy.l3d.main([*FINAL_COMPARE, *dry])
    toy.git("")
    good = toy.l3d.sha(final)
    write_local_assemble_manifest(toy, good, scratch=True)
    with pytest.raises(SystemExit, match="records a scratch run"):
        toy.l3d.main(FINAL_COMPARE)
    write_local_assemble_manifest(toy, good, stage="merge")
    with pytest.raises(SystemExit, match="not an assemble manifest"):
        toy.l3d.main(FINAL_COMPARE)
    write_local_assemble_manifest(toy, good)
    web = toy.root / "outputs_v2/l3_websearch"
    web.mkdir(parents=True)
    (web / "assemble_all_manifest.json").write_text(json.dumps({"output_sha256": good}))
    with pytest.raises(SystemExit, match="recorded by 2 manifests"):
        toy.l3d.main(FINAL_COMPARE)
    assert not out.exists() and not (scratch / "c").exists()
    (web / "assemble_all_manifest.json").unlink()
    final.write_bytes(final.read_bytes() + b"\0")  # the table edited after its record
    with pytest.raises(SystemExit, match="differs from its manifest"):
        toy.l3d.main(FINAL_COMPARE)
    assert not out.exists()


def test_the_real_final_table_equals_its_l3_local_record(l3d):
    """The production final table and its manifest, as compare reads them: the hash key is the
    table's path in the project, the kinds are the three the comparison knows, and every ID
    reads as a ROR or local ID. Skipped where the data are not present."""
    table = l3d.ROR_DIR / "unit_institution_all.parquet"
    if not table.exists() or not (l3d.LOCAL_RECORDS / l3d.LOCAL_ASSEMBLE_MANIFEST).exists():
        pytest.skip("the final L3 table is not on this machine")
    info = l3d.check_institutions_table(table, required=True)
    assert info["kind"] == "assembled"
    assert info["manifest"]["path"] == "outputs_v2/l3_local/assemble_manifest.json"
    t = pd.read_parquet(table)
    ours = oa.our_institutions(t)
    assert len(ours) == info["manifest"]["counts"]["units"]
    assert t["id_kind"].value_counts().to_dict() == info["manifest"]["counts"]["by_id_kind"]


def test_the_assembled_table_must_say_what_each_id_is():
    t = pd.DataFrame(
        {
            "unit_id": ["u1", "u2"],
            "institution_id": ["05vspf741", "LOC-0123456789"],
            "id_kind": ["ror", "ror"],
            "route": ["first_round", "web_search"],
        }
    )
    with pytest.raises(ValueError, match="id_kind does not fit"):
        oa.our_institutions(t)
    assert oa.our_institutions(t.assign(id_kind=["ror", "local"]))["institution_id"].tolist() == [
        "05vspf741",
        "LOC-0123456789",
    ]


def test_compare_refuses_a_ror_dump_unlike_the_recorded_one(toy):
    toy.l3d.main(["fetch"])
    toy.l3d.main(["parse"])
    dump = toy.root / "data/labels_v2/ror/dump/toy-ror-data.zip"
    write_dump(dump, HIERARCHY)  # another dump under the recorded name
    with pytest.raises(SystemExit, match="has md5 .* not the one recorded"):
        toy.l3d.main(toy.compare_args())
    assert not (toy.records / "compare_first_round").exists()


def test_the_script_takes_its_headline_string_tables_on_the_exact_basis_only(toy):
    """Fault: the headline string tables counted every joined string alike, whatever OpenAlex's
    mapping; the script builds them from the exact basis and reports the rest by basis."""
    s = toy.strings["102"]
    amb = authorship(s, [inst(20, "02qp3tb03", "US"), inst(21, "01abcde11", "PE")], False)
    toy.fake.works["102"] = [work(102, 102, [amb])]
    toy.l3d.main(["fetch"])
    toy.l3d.main(["parse"])
    toy.l3d.main(toy.compare_args())
    out = toy.records / "compare_first_round"
    overall = pd.read_csv(out / "strings_overall.csv").iloc[0]
    assert (overall["strings"], overall["same"]) == (3, 3)
    basis = pd.read_csv(out / "strings_by_basis.csv").set_index("group")
    assert basis.loc["authorship_ambiguous", "strings"] == 2 and basis.loc["exact", "strings"] == 3
    assert pd.read_csv(out / "strings_by_route.csv")["strings"].sum() == 3
    cm = json.loads((out / "manifest.json").read_text())["headline"]
    assert cm["strings_compared"] == 5 and cm["strings_compared_exact_basis"] == 3
