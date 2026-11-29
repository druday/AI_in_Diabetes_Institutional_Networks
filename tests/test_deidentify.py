"""De-identification shared by every public copy (src/ai_diabetology/deidentify.py).

Each test is built from a fault found on 28 Nov 2026: the supplement assembler's regex missed
the space-before-@ and "163. com" shapes that the L2 rule catches; real addresses sat in code
comments and test fixtures; a rater's given name was hard-coded in the record scripts and a
test. All addresses and names here are invented.
"""

import importlib.util
import re
from pathlib import Path

import pytest

from ai_diabetology import deidentify as de
from ai_diabetology.units_v2 import EMAIL as UNITS_EMAIL

ROOT = Path(__file__).resolve().parents[1]

# One invented address of every shape the rules were built from.
SHAPES = [
    "jdoe@example.org",
    "jane.q.doe @example.org",  # a space before the @
    "name-162@example. com",  # a space after the last dot
    "jane.o'neill@hospital.health.test",  # an apostrophe in the local part, a long ending
    "Info@Ox.Ac.UK.Test",  # capitals
    "Paris.Lab@Gmail.Example.Com",
    "a.b+tag@sub.example.net",
    "zhang.li@bjmu.edu.cn.test",
]


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_union_regex_catches_every_shape():
    for a in SHAPES:
        text = f"Department of Medicine, Example University, Boston, MA, USA. {a}."
        assert de.find_emails(text) == [a], a
        masked = de.mask(text)
        assert "@" not in masked and masked.endswith("USA. [e-mail address]."), a
    # the assembler's regex alone misses three of them (it would leave "jane.o'" behind); the
    # union does not
    standard = re.compile(de.STANDARD_EMAIL)
    missed = [a for a in SHAPES if not standard.fullmatch(a)]
    assert missed == [
        "jane.q.doe @example.org",
        "name-162@example. com",
        "jane.o'neill@hospital.health.test",
    ]


def test_on_one_line_the_union_finds_what_the_l2_rule_finds():
    l2 = re.compile(UNITS_EMAIL)
    for a in SHAPES:
        text = f"Dept of X, Univ Y, City. Electronic address: {a}."
        assert [m.group(0) for m in l2.finditer(text)] == de.find_emails(text) == [a]


def test_a_line_break_before_an_at_sign_is_not_an_address():
    # fault: the L2 rule's "\s?@" read stacked decorators in a test file as one address
    nl = "\n"
    code = nl.join(["@needs_data", "@pytest.mark.parametrize(x)", "def test(x):", ""])
    assert de.find_emails(code) == [] and de.mask(code) == code
    assert de.find_emails("a.b\n@example.org") == []  # an at-sign at the start of a line
    assert de.find_emails("name-162@example.\ncom") == []


def test_an_at_sign_without_a_dotted_domain_is_not_an_address():
    for t in ("Cardiovascular R&D Centre-UnIC@RISE, Porto", "Nexus@One-North, Singapore"):
        assert de.find_emails(t) == [] and de.mask(t) == t


def test_masking_is_deterministic_and_the_same_in_every_copy():
    # l7a_anchor pairs the gold workbook and the unit table by exact string: both copies must
    # mask the same address the same way, every time
    a = "Dept A, Univ X, Electronic address: jane.q.doe @example.org"
    b = "Dept A, Univ X, Electronic address: jane.q.doe @example.org"
    assert de.mask(a) == de.mask(b) == de.mask(de.mask(a))
    assert de.mask(a) == "Dept A, Univ X, Electronic address: [e-mail address]"
    assert de.mask_emails("x jdoe@example.org y a@example.com") == (
        "x [e-mail address] y [e-mail address]",
        2,
    )
    assert de.mask(None) == ""


def test_reserved_domains_are_recognized():
    assert all(de.is_reserved(a) for a in SHAPES)
    at = "@"  # built here, so that this file holds no address on a real domain
    assert not de.is_reserved(f"jdoe{at}example.edu")  # not reserved for examples
    assert not de.is_reserved(f"jdoe{at}university.org")


def test_account_ids_are_scrubbed():
    uid = "u_" + "Q7xZ" * 6  # invented
    assert de.scrub_account_ids(f"settled_by {uid}") == ("settled_by [account id]", 1)
    assert de.scrub_account_ids(f"by {uid}", {uid: "rater A"}) == ("by rater A", 1)
    assert de.scrub_account_ids("u_short") == ("u_short", 0)


def test_names_are_replaced_by_role(invented_names):
    entries = de.load_scrub_names()
    out, n = de.scrub_names(
        "Zorbin Quell (first author, 27 Nov): yes; Prof. Tandril agreed; Mirelle rated.", entries
    )
    assert out == "the first author: yes; the senior author agreed; rater B rated."
    assert n == 3
    assert de.scrub_names("Zorbinsk Institute; Ostrakov Lab", entries)[0] == (
        "Zorbinsk Institute; Ostrakov Lab"
    )
    raters = de.names_regex(entries, de.RATER_ROLES)
    assert raters.search('{"only_zorbin_no": 1}') and raters.search("MIRELLE")
    assert not raters.search("Prof. Tandril")  # not a rater
    assert de.names_regex(entries).search("Prof. Tandril")
    text, counts = de.deidentify(
        "Mirelle (u_" + "Q7xZ" * 6 + "), jdoe@example.org", entries
    )
    assert text == "rater B ([account id]), [e-mail address]"
    assert counts == {"e-mail addresses": 1, "account ids": 1, "names": 1}
    assert de.scan(text, entries) == {}


def test_the_scrub_file_format():
    entries = de.parse_scrub_names("# c\nA B -> role x\n\nA\n  C  \nA B -> role x\n")
    assert entries == [
        de.ScrubName("A B", "role x"),
        de.ScrubName("A", "[name]"),
        de.ScrubName("C", "[name]"),
    ]


def test_a_missing_scrub_file_warns_and_scrubs_nothing(no_scrub_file):
    with pytest.warns(UserWarning, match="No names to scrub"):
        entries = de.load_scrub_names()
    assert entries == []
    assert de.scrub_names("Zorbin agreed", entries) == ("Zorbin agreed", 0)
    assert not de.names_regex(entries).search("Zorbin agreed")
    # the record scripts still load in a clone without the file
    with pytest.warns(UserWarning):
        v3 = load("l7_record_v3")
    assert v3.scrub("Zorbin agreed") == "Zorbin agreed"


def test_the_release_export_and_the_record_refuse_to_run_without_the_scrub_file(
    no_scrub_file, tmp_path
):
    with pytest.raises(SystemExit, match="No names to scrub"):
        de.require_scrub_names()
    with pytest.warns(UserWarning):
        rec = load("l7_gold_record")
    with pytest.raises(SystemExit, match="No names to scrub"):
        rec.write({}, {}, tmp_path / "r", tmp_path / "r.zip", tmp_path / "a.html")
    assert not (tmp_path / "r").exists()


def test_no_code_or_test_file_holds_a_real_address():
    """Every address in the code, configuration and tests is on a reserved domain."""
    # test_assemble_supplements.py is being rewritten in another run (28 Nov 2026); its one
    # fixture address is replaced there
    pending = {"tests/test_assemble_supplements.py"}
    found = {}
    for top in ("src", "scripts", "tests", "config"):
        for p in sorted((ROOT / top).rglob("*")):
            rel = p.relative_to(ROOT).as_posix()
            if not p.is_file() or rel in pending or "local" in p.relative_to(ROOT).parts:
                continue
            if p.suffix not in (".py", ".yaml", ".yml", ".json", ".md", ".txt", ".html", ".js"):
                continue
            bad = [a for a in de.find_emails(p.read_text(encoding="utf-8", errors="ignore"))
                   if not de.is_reserved(a)]
            if bad:
                found[rel] = len(set(bad))
    assert found == {}, found


def test_no_code_names_a_rater():
    """The record scripts and their tests read the names from the scrub file."""
    for rel in (
        "scripts/revision/l7_gold_record.py",
        "scripts/revision/l7_record_v3.py",
        "tests/test_record_v3.py",
        "tests/test_revision_scripts.py",
    ):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert not re.search(r"\bNAMES\w* = re\.compile", text), rel
