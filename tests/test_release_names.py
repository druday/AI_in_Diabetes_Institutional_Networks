"""The first author's given name in the public code, tests and documents (decision 13).

Decision 13 lets the given name stay only in code identifiers, score keys and dated decision
notes. Faults (29 Nov 2026): the checks report named him 15 times as plain text, and 85 comments,
docstrings and messages of the code, tests and documents named him outside those forms. The name
is recognized by its SHA-256 (scripts/revision/assemble_supplements.py), so no file here names
him.
"""

import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name: str, folder: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, ROOT / folder / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


EX = load("export_public", "scripts/release")
ASM = sys.modules.get("assemble_supplements") or load("assemble_supplements", "scripts/revision")
RATER_A = next(h for h, label in ASM.RATER_NAME_SHA256.items() if label == "[rater A]")

DATE = re.compile(r"\b\d{1,2}(?:–\d{1,2})? (?:Nov|November|Dec|December|Oct|October) 2026\b")
SUFFIXES = (".py", ".md", ".js", ".mjs", ".html", ".sh", ".yml")

# Files a shipped manifest or record hashes (the stage manifests, the final run's MANIFEST.json,
# the pushed record v4): a reworded comment would break those checks, so their mentions stay
# until the lead decides (the round-3 report lists them). The count is exact, so a new mention
# fails and a removed one asks for the count to be lowered.
HASH_PINNED = {
    "scripts/revision/checks_v2_1.py": 26,
    "scripts/revision/checks_page.py": 1,
    "scripts/revision/l3_ror.py": 2,
    "scripts/revision/l3b_ror_pass2.py": 2,
    "scripts/revision/l3c_local.py": 2,
    "scripts/revision/l3d_openalex.py": 1,
    "scripts/revision/l5_label.py": 1,
    "scripts/revision/l7_draw_fresh.py": 1,
    "scripts/revision/l7_draw_retest.py": 1,
    "scripts/revision/l7_fresh_score.py": 1,
    "scripts/revision/l7a_anchor.py": 1,
    "src/ai_diabetology/analysis_v2_1.py": 1,
    "src/ai_diabetology/checks_v2_1.py": 16,
    "src/ai_diabetology/local_institutions.py": 4,
}
# Search keys: the record builder finds its entries in the project's log by these exact quotes
# ("anchor"), so they are the log's words, not prose of the code.
SEARCH_KEYS = {"scripts/revision/l7_record_v3.py"}


def _is_name(word: str) -> bool:
    return hashlib.sha256(word.lower().encode()).hexdigest() == RATER_A


def _locked_quotes() -> str:
    """The text of the locked checks protocol, which the code quotes (decision 13)."""
    p = ROOT / "config/checks_v2_1.yaml"
    return " ".join(p.read_text(encoding="utf-8").lower().split()) if p.is_file() else ""


def prose_mentions(text: str, locked: str = "") -> list[int]:
    """The line numbers of the given name outside an identifier, a score key, a dated decision
    note and a quote of the locked checks protocol."""
    lines = text.splitlines()
    out = []
    for m in re.finditer(r"[A-Za-z]+", text):
        w = m.group(0)
        if not _is_name(w):
            continue
        s, e = m.start(), m.end()
        prev = text[s - 1] if s else " "
        nxt = text[e] if e < len(text) else " "
        if prev == "_" or nxt == "_" or prev.isalnum() or nxt.isalnum():
            continue  # inside an identifier ("with_<name>", "<name>_note")
        if w.islower() and not re.match(r"'s\b|\s+[a-z]", text[e:e + 4]):
            continue  # a variable or a score key ("<name>[v]", '"<name>": 5')
        after = re.sub(r"[\s#*/]+", " ", text[e:e + 90])
        if DATE.search(after[:70]):
            continue  # a dated decision note ("(<Name>, 28 Nov 2026)")
        line_no = text.count("\n", 0, s) + 1
        col = s - (text.rfind("\n", 0, s) + 1)
        quotes = [q for q in re.finditer(r'"([^"\n]{20,})"', lines[line_no - 1])
                  if q.start(1) <= col < q.end(1)]
        if locked and quotes and " ".join(quotes[0].group(1).lower().split()) in locked:
            continue  # a quote of the locked config/checks_v2_1.yaml
        out.append(line_no)
    return out


def shipped_code_and_docs() -> list[tuple[Path, str]]:
    """The code, tests and documents the export ships (their sources), without the page sources
    (the export replaces the name there) and the repository's own templates."""
    entries = [e for e in EX.allowlist()
               if e.src.startswith(("scripts/", "src/", "tests", "docs/"))
               and e.rule not in ("pages", "template")]
    return [(src, repo) for src, repo, _rule in EX.resolve(entries, ROOT)
            if src.suffix in SUFFIXES]


def test_the_code_tests_and_documents_name_the_first_author_only_as_decision_13_allows():
    locked = _locked_quotes()
    counts = {}
    for src, repo in shipped_code_and_docs():
        if repo in SEARCH_KEYS:
            continue
        n = len(prose_mentions(src.read_text(encoding="utf-8", errors="ignore"), locked))
        if n:
            counts[repo] = n
    pinned = {k: v for k, v in counts.items() if k in HASH_PINNED}
    assert pinned == HASH_PINNED, "hash-pinned files: lower HASH_PINNED when a mention goes"
    rest = {k: v for k, v in counts.items() if k not in HASH_PINNED}
    assert rest == {}, f"write 'the first author' instead: {rest}"


def test_the_scan_reads_the_forms_decision_13_allows():
    name = next(w for w in _candidate_words() if _is_name(w))
    cap = name.capitalize()
    assert prose_mentions(f"# {cap}'s answers against the reading\n") == [1]
    assert prose_mentions(f"No git writes unless {cap} asks.\n") == [1]
    assert prose_mentions(f'"with_{name}": 1, "only_{name}_no": 2, {name}[v] = 3\n') == []
    assert prose_mentions(f'"not_reference": {{"opus": 4, "{name}": 5}}\n') == []
    assert prose_mentions(f"# revised_3.umlaut_fold ({cap}, 27 Nov 2026): x\n") == []
    assert prose_mentions(f"accepted by {cap} on\n# 28 Nov 2026\n") == []
    quote = f'    "{name} checks a random 50 of each",\n'
    assert prose_mentions(quote, f"so {name} checks a random 50 of each set") == []
    assert prose_mentions(quote, "") == [1]


def _candidate_words() -> list[str]:
    """Words of the scrub list or, in a public copy, of the shipped checks report's sources:
    where the name can be found without writing it here."""
    words = set()
    scrub = ROOT / "config/local/scrub_names.txt"
    if scrub.is_file():
        words |= set(re.findall(r"[A-Za-z]+", scrub.read_text(encoding="utf-8")))
    for rel in ("scripts/revision/checks_v2_1.py", "src/ai_diabetology/checks_v2_1.py"):
        p = ROOT / rel
        if p.is_file():
            words |= set(re.findall(r"[A-Za-z]+", p.read_text(encoding="utf-8")))
    words = {w.lower() for w in words}
    if not any(_is_name(w) for w in words):
        pytest.skip("the given name is not in this copy (nothing to check the scan with)")
    return sorted(words)


def test_the_shipped_checks_report_does_not_name_the_first_author(tmp_path):
    """R3-1: the report writer (scripts/revision/checks_v2_1.py, hash-pinned by the checks'
    manifests) names the human checker; the export's rater_a rule makes the public copy say
    'rater A'."""
    rel = "outputs_v2/checks_v2_1/score/report.md"
    src = ROOT / rel
    if not src.is_file():
        pytest.skip("the checks report is not in this copy")
    ASM._rater.cache_clear()
    rules = {e.repo: e.rule for e in EX.allowlist()}
    assert rules[rel] == "rater_a"
    data, _why = EX.transform(src, "rater_a", {}, ROOT)
    text = data.decode("utf-8")
    assert [h for h in ASM._name_hits(text) if ASM._rater(h) == "[rater A]"] == []
    assert "rater A" in text
    # no shipped file hashes the report, so changing the public copy breaks no check
    sha = EX.sha256_file(src)
    for p in (ROOT / "outputs_v2").rglob("*.json"):
        if p.stat().st_size < 50 * 1024 * 1024:
            assert sha not in p.read_text(encoding="utf-8", errors="ignore"), p
    json.dumps(rules)  # the allowlist stays serializable
