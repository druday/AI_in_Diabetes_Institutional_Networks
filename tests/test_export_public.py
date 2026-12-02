"""The public export (scripts/release/export_public.py) and its check (verify_release.py).

Faults the rules answer (repository plan, 28 Nov 2026): a denylist export would publish any new
file nobody thought to exclude, so the export is an allowlist; the internal plans, the reviewers'
letters, CLAUDE.md, .env and the manuscript's Word drafts must stay out even if an entry names
them; the assembler's first e-mail rule missed two address shapes; the gold-standard page export
carried the settling account's claude.ai ID; the page sources named the first author by his
given name; the OpenAlex responses carry a notice addressed to automated clients.

No real name, account ID or address appears here: the stand-in names are known to the code only
by their SHA-256, as in test_assemble_supplements.py, and the addresses are on reserved domains or
invented.
"""

import hashlib
import importlib.util
import io
import json
import sys
import zipfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name: str, folder: str):
    path = ROOT / folder / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


EX = load("export_public", "scripts/release")
VR = load("verify_release", "scripts/release")
ASM = sys.modules.get("assemble_supplements") or load("assemble_supplements", "scripts/revision")

STAND_INS = {
    hashlib.sha256(b"quentin").hexdigest(): "[rater A]",
    hashlib.sha256(b"zelda").hexdigest(): "[rater B]",
}
SCRUB = """# invented names for the tests
Quentin Arbuckle Fenwick -> the first author
Zelda Quist -> rater B
Quist -> rater B
"""
ACCOUNT_ID = "u_" + "TestAccount0000000000x"  # built, so no ID is written here


@pytest.fixture(autouse=True)
def stand_ins(tmp_path, monkeypatch):
    scrub = tmp_path / "scrub_names.txt"
    scrub.write_text(SCRUB)
    monkeypatch.setenv(EX.de.SCRUB_ENV, str(scrub))
    # the export imports assemble_supplements by name: make that this test's copy
    monkeypatch.setitem(sys.modules, "assemble_supplements", ASM)
    monkeypatch.setattr(ASM, "RATER_NAME_SHA256", dict(STAND_INS))
    ASM._rater.cache_clear()
    ASM._scrub.cache_clear()
    EX._given_names.cache_clear()
    yield
    ASM._rater.cache_clear()
    ASM._scrub.cache_clear()
    EX._given_names.cache_clear()


def tree(root: Path, files: dict[str, str | bytes]) -> Path:
    for rel, body in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body if isinstance(body, bytes) else body.encode())
    return root


# ----------------------------------------------------------------------------- the allowlist


def test_an_unlisted_file_is_never_exported(tmp_path):
    root = tree(tmp_path / "p", {
        "src/a.py": "x = 1\n",
        "src/b.py": "y = 2\n",
        "notes/new_file.md": "nobody listed me\n",
        "outputs_v2/run/out.csv": "a,b\n1,2\n",
    })
    got = EX.resolve([EX.Entry("src/a.py"), EX.Entry("outputs_v2/run")], root)
    repos = [r for _src, r, _rule in got]
    assert repos == ["outputs_v2/run/out.csv", "src/a.py"]
    assert "src/b.py" not in repos and "notes/new_file.md" not in repos


@pytest.mark.parametrize("rel", [
    "Reviews/AI_Diabetes_Revision_Plan_v3.docx",
    "Reviews/verification_2026-11-23/01_check.py",
    "docs/revision/TASKS.md",
    "docs/revision/REVISION_PLAN.md",
    "docs/revision/reviews/reviewer_1.md",
    "CLAUDE.md",
    ".env",
    "config/local/scrub_names.txt",
    "manuscript_v7/AI_Diabetes_Main_Manuscript_v7.docx",
    "manuscript_v7/AI_Diabetes_Response_to_Reviewers_v7.docx",
    "outputs_v2/l2_units/~$handcheck_splits_100.xlsx",
    "data/processed/publications.parquet",
    "outputs/tables/global_network_metrics.csv",
])
def test_a_private_file_is_refused_even_when_listed(tmp_path, rel):
    root = tree(tmp_path / "p", {rel: "private\n"})
    assert EX.refused(rel)
    with pytest.raises(SystemExit, match="refused"):
        EX.resolve([EX.Entry(rel)], root)


def test_a_private_file_inside_a_listed_folder_is_refused(tmp_path):
    root = tree(tmp_path / "p", {"docs/revision/codebook.md": "ok\n",
                                 "docs/revision/TASKS.md": "log\n"})
    with pytest.raises(SystemExit, match="refused: docs/revision/TASKS.md"):
        EX.resolve([EX.Entry("docs/revision")], root)


def test_only_the_supplementary_information_word_file_may_be_exported():
    assert EX.refused(EX.SI_SOURCE) == ""
    assert EX.refused(EX.SI_REPO) == ""
    assert EX.refused("supplements/other.docx")
    assert EX.refused(".env.example") == ""


def test_the_real_allowlist_lists_no_refused_path():
    for en in EX.allowlist():
        assert not EX.refused(en.src), en.src
        assert not EX.refused(en.repo), en.repo


def test_empty_page_export_markers_are_dropped(tmp_path):
    root = tree(tmp_path / "p", {"gold/answers/A-001.json": "{}",
                                 "gold/answers/.A-001.json,by-others": ""})
    got = EX.resolve([EX.Entry("gold", rule="account")], root)
    assert [r for _s, r, _ in got] == ["gold/answers/A-001.json"]


# ----------------------------------------------------------------------------- the copies


def test_both_address_shapes_the_first_rule_missed_are_masked():
    text = "Dept X. a.b @example.org; c.d@mail.example. com; o'neil@example.net"
    masked, n = EX.mask_text(text)
    assert n == 3
    assert "@" not in masked and masked.count(EX.de.EMAIL_TOKEN) == 3


def test_masking_a_parquet_table_masks_only_the_addresses(tmp_path):
    df = pd.DataFrame({"raw_string": ["Univ Y. a.b@uni.example.com", "Dept Z"], "n": [1, 2]})
    buf = io.BytesIO()
    df.to_parquet(buf)
    data, n = EX.mask_parquet(buf.getvalue())
    out = pd.read_parquet(io.BytesIO(data))
    assert n == 1
    assert out["raw_string"].tolist() == ["Univ Y. [e-mail address]", "Dept Z"]
    assert out["n"].tolist() == [1, 2]


def test_office_copies_lose_their_author_properties_and_addresses():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("docProps/core.xml", "<cp:coreProperties><dc:creator>Somebody</dc:creator>"
                   "<cp:lastModifiedBy>Somebody</cp:lastModifiedBy></cp:coreProperties>")
        z.writestr("xl/sharedStrings.xml", "<sst><si><t>Univ, x@uni.example.com</t></si></sst>")
        # the folder the workbook was saved from, a home-folder path (found in the n100 workbook)
        z.writestr("xl/workbook.xml", '<workbook><x15ac:absPath url="/Users/' + 'jdoe/Downloads/"'
                   ' xmlns:x15ac="http://schemas.microsoft.com/office/spreadsheetml/2010/11/ac"/>'
                   "</workbook>")
    data, n_mail, n_props = EX.office_copy(buf.getvalue(), mask=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        core = z.read("docProps/core.xml").decode()
        strings = z.read("xl/sharedStrings.xml").decode()
        workbook = z.read("xl/workbook.xml").decode()
    assert (n_mail, n_props) == (1, 3)
    assert "absPath" not in workbook and EX.scan_text(workbook, "x.xml") == {}
    assert "Somebody" not in core and "<dc:creator></dc:creator>" in core
    assert "@" not in strings


def test_the_settling_account_becomes_rater_a(tmp_path):
    root = tree(tmp_path / "p", {
        "data/labels_v2/gold/settlement_page.csv": f"item,by\n1,{ACCOUNT_ID}\n",
        "data/labels_v2/gold/page_export/S-001.json": json.dumps({"by": ACCOUNT_ID}),
    })
    roles = EX.account_roles(root)
    data, why = EX.transform(root / "data/labels_v2/gold/settlement_page.csv", "account", roles,
                             root)
    assert data.decode() == "item,by\n1,rater A\n" and "account ID" in why


def test_two_account_ids_in_the_gold_export_stop_the_run(tmp_path):
    other = "u_" + "OtherAccount000000000y"
    root = tree(tmp_path / "p", {"data/labels_v2/gold/a.csv": f"{ACCOUNT_ID},{other}\n"})
    with pytest.raises(SystemExit, match="2 distinct account IDs"):
        EX.account_roles(root)


def test_the_first_authors_given_name_becomes_rater_a_in_the_page_sources():
    src = ('const CONTACT = "Quentin";\nask Quentin to share the page.\n'
           'return [["Rater A · Quentin", it.a]]; Quentin records the decisions.')
    out, n = EX.replace_first_author_given_name(src)
    assert n == 4
    assert "Quentin" not in out
    assert 'const CONTACT = "Rater A";' in out or 'const CONTACT = "rater A";' in out
    assert '["Rater A", it.a]' in out and "ask rater A to share" in out


def test_a_given_name_inside_an_identifier_stops_the_copy():
    with pytest.raises(SystemExit, match="inside"):
        EX.replace_first_author_given_name("const quentinStore = 1;")


def test_project_paths_become_the_project_root_token(tmp_path):
    root = tmp_path / "My Project"
    text = f'const CODEBOOK = "{root}/config/prompts/codebook.md"'
    out, n = EX.replace_project_paths(text, root)
    assert n == 1 and out == 'const CODEBOOK = "<project-root>/config/prompts/codebook.md"'


# ----------------------------------------------------------------------------- the scan


@pytest.mark.parametrize("text,key", [
    ("contact: someone@" + "university.edu", "e-mail addresses"),
    (f"settled by {ACCOUNT_ID}", "account ids"),
    ("checked by Zelda", "rater B's given name"),
    ("checked by Zelda Quist", "rater B's name (scrub list)"),
    ("/Users/" + "jdoe/project/file.csv", "home-folder paths"),
    ("key = sk-proj-" + "abcdef0123456789abcdef", "secret-like tokens"),
    ("POST https://api.openalex.org" + "/api-keys", "OpenAlex agent notice"),
])
def test_the_scan_finds_what_must_not_be_published(text, key):
    assert key in EX.scan_text(text, "outputs_v2/x.txt")


def test_the_scan_passes_reserved_addresses_and_place_names():
    text = ("x@example.org; y @example.com; Zeldaville Road; Maharana Quist Engineering College; "
            "risk-adjusted sydv-stra-sk-nes-diabetes")
    assert EX.scan_text(text, "tests/test_x.py") == {}


def test_the_first_authors_given_name_is_refused_only_in_page_sources():
    assert EX.scan_text("score key quentin_agrees", "outputs_v2/score.json") == {}
    assert EX.scan_text('CONTACT = "Quentin"', "scripts/revision/pages/x/check.js")


def test_an_env_example_with_a_value_is_refused():
    assert "values in an .env file" in EX.scan_text("NCBI_EMAIL=real@" + "university.edu\n",
                                                    ".env.example")
    assert EX.scan_text("NCBI_EMAIL=\nOPENAI_API_KEY=\n", ".env.example") == {}


# ----------------------------------------------------------------------------- verify


def test_verify_finds_a_changed_file_and_passes_an_intact_one(tmp_path, capsys):
    root = tree(tmp_path / "repo", {
        "a.txt": "alpha\n",
        "outputs_v2/analysis_v2_1/institutions_validated/x.csv": "1\n",
    })
    run = root / "outputs_v2/analysis_v2_1/institutions_validated"
    (run / "MANIFEST.json").write_text(json.dumps(
        {"outputs_sha256": {"x.csv": EX.sha256_file(run / "x.csv")}}))
    (root / "RELEASE_MANIFEST.json").write_text(json.dumps({"inputs": [
        {"path": "a.txt", "sha256": EX.sha256_file(root / "a.txt"), "status": "unchanged"},
        {"path": "gone.parquet", "sha256": "0" * 64, "status": "absent", "check_at": "withheld"},
    ], "zenodo_data_parts": []}))
    EX.write_sums(root)
    assert VR.main(["--root", str(root)]) == 0
    assert "gone.parquet" in capsys.readouterr().out
    (root / "a.txt").write_text("changed\n")
    assert VR.main(["--root", str(root)]) == 1


# ----------------------------------------------------------------------------- ruff excludes


def test_ruff_skips_only_the_submitted_files_and_the_page_sources():
    """Fault: 'ruff check .' failed CI on the files of the submitted analysis, which must stay
    byte-identical to release v1.0.0. Only those files and the page sources are excluded."""
    import tomllib

    excluded = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["ruff"][
        "extend-exclude"]
    v1 = ROOT / "_github_publish/AI_in_Diabetes_Trends_1988_2025"
    for rel in excluded:
        assert (ROOT / rel).exists(), rel
        if rel == "scripts/revision/pages":
            continue
        assert rel.startswith(("scripts/", "src/", "tests/")) and rel.endswith(".py"), rel
        if v1.is_dir():
            assert (v1 / rel).read_bytes() == (ROOT / rel).read_bytes(), f"{rel} differs from v1"


def test_the_supplement_map_takes_a_globbed_folders_own_files_and_names_zenodo_parts(tmp_path):
    """Faults of the first map: 'sfig*.*' took the source-data CSVs of the subfolder too, and
    a folder whose files are all in the data record named an unrelated part."""
    files = {
        "supplements/01_Supplementary_Information.docx": {"sha256": "a" * 64},
        "manuscript_v7/figures/sfig1.pdf": {"sha256": "b" * 64},
        "manuscript_v7/figures/source_data/sfig1.csv": {"sha256": "c" * 64},
    }
    zenodo = {"data/labels_v2/runs_v2_1/full/pass1/x.json": "model_runs_v2_1_full.tar.gz",
              "data/labels_v2/runs_v2_1/gold/pass1/y.json": "model_runs_v2_1_gold.tar.gz"}
    text = ASM.repo_index(tmp_path, 7, files, zenodo)
    rows = {line.split(" | ")[3]: line for line in text.splitlines() if line.startswith("| ")}
    si = next(line for line in rows.values() if "Supplementary Information |" in line)
    assert "`supplements/01_Supplementary_Information.docx` | 1 file" in si
    figs = next(line for line in rows.values() if "(`sfig*.*`)" in line)
    assert "| 1 file |" in figs
    runs = next(line for line in text.splitlines() if "model_runs_v2_1_full" in line)
    assert "model_runs_v2_1_gold.tar.gz" in runs


def test_the_release_code_is_not_ignored_by_git():
    """Fault: the project's '.gitignore' line 'release/' (meant for the staging folders at the
    root) also matched scripts/release/, so the export code was never tracked."""
    import shutil
    import subprocess

    if not shutil.which("git") or not (ROOT / ".git").exists():
        pytest.skip("not a git working copy")
    for rel in ("scripts/release/export_public.py", "scripts/release/verify_release.py",
                "scripts/release/templates/Reports/README.md"):
        r = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", rel])
        assert r.returncode == 1, f"{rel} is ignored by git"


# ----------------------------------------------------------------------------- round 2 (29 Nov)
# Faults found in the export of 28 Nov 2026 (project commit 2b51f2b); each test is built from one.
# Obfuscated addresses are built at run time ("{" + "at" + "}"), so that this file holds none on
# a real domain; the personal ones use .edu, which is not reserved for examples.

OBF = "{" + "at" + "}"
PERSONAL = f"jdoe{OBF}university.edu"


def _parquet(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_parquet(buf)
    return buf.getvalue()


def test_every_copy_passes_through_the_mask_not_only_the_masked_entries(tmp_path):
    """R1: the l3_openalex parquet tables and the OpenAlex archive were copied with their
    '{at}' addresses, the parquet part with no change at all (changed_members [])."""
    root = tree(tmp_path / "p", {
        "a.csv": f"text\nDept X. E-mail: {PERSONAL}\nkept jdoe@example.org\n",
        "b.json": json.dumps({"t": f"Univ Y. {PERSONAL}"}),
        "c.md": "nothing to mask\n",
    })
    data, why = EX.transform(root / "a.csv", "copy", {}, root)
    assert data.decode() == ("text\nDept X. E-mail: [e-mail address]\nkept jdoe@example.org\n")
    assert why == "1 e-mail addresses masked"
    data, _ = EX.transform(root / "b.json", "copy", {}, root)
    assert OBF not in data.decode() and "[e-mail address]" in data.decode()
    assert EX.transform(root / "c.md", "copy", {}, root) == (b"nothing to mask\n", "")
    # parquet: plain string columns and list columns, under the copy rule too
    df = pd.DataFrame({"affiliation_text": [f"Dept Z. {PERSONAL}", "Dept W"],
                       "join_key": [f"dept z {PERSONAL}", "dept w"],
                       "variants": [[f"x {PERSONAL}"], ["y"]], "n": [1, 2]})
    (root / "t.parquet").write_bytes(_parquet(df))
    data, why = EX.transform(root / "t.parquet", "copy", {}, root)
    out = pd.read_parquet(io.BytesIO(data))
    assert why == "3 e-mail addresses masked"
    assert out["affiliation_text"].tolist() == ["Dept Z. [e-mail address]", "Dept W"]
    assert out["join_key"].tolist() == ["dept z [e-mail address]", "dept w"]
    assert [list(v) for v in out["variants"]] == [["x [e-mail address]"], ["y"]]
    # a table with nothing to mask keeps its bytes
    clean = _parquet(pd.DataFrame({"a": ["x"]}))
    (root / "u.parquet").write_bytes(clean)
    assert EX.transform(root / "u.parquet", "copy", {}, root) == (clean, "")
    # and the scan finds what was left
    assert EX.scan_text(f"note {PERSONAL}", "x.csv") == {"e-mail addresses": 1}
    assert EX.scan_text(f"note jdoe{OBF}example.org", "x.csv") == {}


def test_an_office_copy_masks_personal_obfuscated_addresses_but_keeps_reserved_ones():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml",
                   f"<sst><si><t>Univ, {PERSONAL}</t></si><si><t>x@uni.example.com</t></si></sst>")
    data, n_mail, _ = EX.office_copy(buf.getvalue(), mask=False)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        strings = z.read("xl/sharedStrings.xml").decode()
    assert n_mail == 1 and OBF not in strings and "x@uni.example.com" in strings


def test_the_zenodo_parts_mask_every_member_and_count_the_released_bytes(tmp_path, monkeypatch):
    """R1 and R13: the parquet part was not masked, and 'bytes (uncompressed)' summed the
    sources, not the shorter masked members."""
    import tarfile

    BZ = load("build_zenodo_parts", "scripts/release")
    root = tmp_path / "p"
    src = f'{{"body": {{"text": "E-mail: {PERSONAL}"}}}}\n'
    tree(root, {"d/archive.jsonl": src, "d/net.graphml": f"<n>{PERSONAL}</n>\n"})
    df = pd.DataFrame({"affiliation_text": [f"Dept. {PERSONAL}"]})
    (root / "d/aff.parquet").write_bytes(_parquet(df))
    out = tmp_path / "z"
    out.mkdir()
    rec = BZ.build_part(BZ.Part("x.tar.gz", "test", ["d"]), out, root)
    with tarfile.open(out / "x.tar.gz") as t:
        members = {m.name: t.extractfile(m).read() for m in t if m.isfile()}
    assert set(members) == {"d/archive.jsonl", "d/net.graphml", "d/aff.parquet"}
    assert all(OBF.encode() not in body for body in members.values())
    assert OBF not in json.dumps(pd.read_parquet(io.BytesIO(members["d/aff.parquet"]))
                                 .to_dict("records"))
    assert len(rec["changed_members"]) == 3
    assert rec["bytes_uncompressed"] == sum(len(b) for b in members.values())
    assert rec["bytes_uncompressed"] < sum(f.stat().st_size for f in (root / "d").iterdir())


def test_rater_a_notes_lose_the_first_authors_given_name(tmp_path):
    """R3: a free-text note in rater A's pseudonymous answers opened with his given name."""
    root = tree(tmp_path / "p", {
        "answers.csv": "item,note\nI21,Quentin: it should be X. Reviewed\nI22,\n",
        "A-I21.json": json.dumps({"item": "I21", "note": "Quentin: it should be X."}),
    })
    data, why = EX.transform(root / "answers.csv", "rater_a", {}, root)
    assert data.decode() == "item,note\nI21,rater A: it should be X. Reviewed\nI22,\n"
    assert "rater A" in why
    data, _ = EX.transform(root / "A-I21.json", "rater_a", {}, root)
    assert json.loads(data)["note"] == "rater A: it should be X."
    # the real entries name the two files, and are applied after their folder's entry
    rules = {repo: rule for _s, repo, rule in
             [(e.src, e.repo, e.rule) for e in EX.allowlist()]}
    assert all(rules[p] == "rater_a" for p in EX.RATER_A_NOTES)


def test_a_folder_sha256sums_follows_the_changed_files_of_its_folder(tmp_path):
    out = tree(tmp_path / "s", {"f/answers/A.json": "new\n", "f/answers/B.json": "same\n"})
    old_a = hashlib.sha256(b"old\n").hexdigest()
    b = EX.sha256_file(out / "f/answers/B.json")
    (out / "f/SHA256SUMS").write_text(f"{old_a}  answers/A.json\n{b}  answers/B.json\n")
    files = {
        "f/answers/A.json": {"sha256": EX.sha256_file(out / "f/answers/A.json"),
                             "source_sha256": old_a, "changed": True, "why": "x"},
        "f/answers/B.json": {"sha256": b, "source_sha256": b, "changed": False, "why": ""},
        "f/SHA256SUMS": {"sha256": EX.sha256_file(out / "f/SHA256SUMS"),
                         "source_sha256": EX.sha256_file(out / "f/SHA256SUMS"),
                         "changed": False, "why": "", "bytes": 0},
    }
    assert EX.update_folder_sums(out, files) == ["f/SHA256SUMS"]
    import subprocess

    r = subprocess.run(["shasum", "-a", "256", "-c", "SHA256SUMS"], cwd=out / "f",
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert files["f/SHA256SUMS"]["changed"] and "1 line(s)" in files["f/SHA256SUMS"]["why"]


def test_an_html_record_that_names_an_original_sha256_is_listed(tmp_path):
    """R12: the revision record (HTML) names the original SHA-256 of 8 shipped-changed files,
    but only .json, .txt, .md, .csv and .jsonl were scanned."""
    orig = "e" * 64
    out = tree(tmp_path / "s", {"rec/record.html": f"<td>{orig}</td>", "a.csv": "x"})
    files = {"a.csv": {"source_sha256": orig, "changed": True, "rule": "mask"},
             "rec/record.html": {"source_sha256": "f" * 64, "changed": False, "rule": "copy"}}
    assert EX.manifests_naming(files, out) == {"a.csv": ["rec/record.html"]}


def test_the_release_date_is_a_parameter_of_the_export():
    """R17: the dates of CITATION.cff, .zenodo.json and the CHANGELOG were typed in the
    templates."""
    data, why = EX.fill_template(b"date-released: {{RELEASE_DATE}}\n## v2.0.0 "
                                 b"({{RELEASE_DATE_LONG}})", "2026-12-07", [])
    assert data == b"date-released: 2026-12-07\n## v2.0.0 (7 December 2026)"
    assert why == ["the release date (2026-12-07) filled in"]
    assert EX.RELEASE_DATE == "2026-11-29"
    with pytest.raises(ValueError):
        EX.export(release_date="29 Nov 2026")


def test_the_supplementary_information_comes_only_from_the_pinned_copy():
    """The live Word file is being edited by the first author: the export takes the pinned
    copy (checked by its SHA-256) and refuses the live one."""
    assert EX.refused(EX.SI_LIVE) and not EX.refused(EX.SI_SOURCE)
    assert EX.SI_SOURCE.startswith("release/pinned_si/")
    (si,) = [e for e in EX.allowlist() if e.repo == EX.SI_REPO]
    assert si.src == EX.SI_SOURCE
    assert ASM.PINNED_SI_SHA256 == EX.SI_PINNED_SHA256


def test_the_assembler_uses_the_union_rule_and_its_fast_scan_finds_obfuscated_addresses():
    """R2: assemble_supplements kept its own plain pattern after commit dac56de."""
    assert ASM.EMAIL is EX.de.EMAIL
    text = f"Dept X. a.b @example.org; c{OBF}lab.example.net; {PERSONAL}"
    assert ASM.email_count(text) == 3
    assert ASM.email_count("x" * 10000 + " " + PERSONAL) == 1
    masked, counts = ASM.redact(text)
    assert counts["e-mail addresses"] == 3 and OBF not in masked and "@" not in masked
    assert ASM.scan(f"note {PERSONAL}") == {"e-mail addresses": 1}


def test_the_supplement_map_lists_every_supplementary_data_file_the_si_names(tmp_path):
    """R11: the map left out SD9's manifest, SD12's compare_final/ and SD14's audited/ and
    runs.log, listed the ROR match part twice, and gave no grep for a row limited to a
    pattern."""
    import subprocess

    out = tree(tmp_path / "s", {
        "outputs_v2/plan_deviations_v7/plan_deviations.csv": "a\n",
        "outputs_v2/plan_deviations_v7/manifest.json": "{}",
        "outputs_v2/l3_openalex/parse/report.md": "p\n",
        "outputs_v2/l3_openalex/compare_final/report.md": "r\n",
        "outputs_v2/analysis_v2_1/institutions_validated/x.csv": "1\n",
        "outputs_v2/analysis_v2_1/audited/y.csv": "2\n",
        "outputs_v2/analysis_v2_1/runs.log": "log\n",
        "manuscript_v7/figures/sfig1.pdf": "pdf",
        "manuscript_v7/figures/sfig1.png": "png",
        "manuscript_v7/figures/fig1.pdf": "pdf1",
        "manuscript_v7/figures/source_data/sfig1.csv": "c\n",
    })
    EX.write_sums(out)
    files = {line.split("  ", 1)[1]: {"sha256": line.split("  ", 1)[0]}
             for line in (out / "SHA256SUMS").read_text().splitlines()}
    zenodo = {"data/labels_v2/ror/matches_all.parquet": "ror_matches_and_local_route.tar.gz",
              "data/labels_v2/ror/local_v2_1/a.json": "ror_matches_and_local_route.tar.gz"}
    text = ASM.repo_index(out, 7, files, zenodo)
    rows = [line for line in text.splitlines() if line.startswith("| ")]
    for path in ("`outputs_v2/plan_deviations_v7/manifest.json`",
                 "`outputs_v2/l3_openalex/compare_final/`", "`outputs_v2/analysis_v2_1/audited/`",
                 "`outputs_v2/analysis_v2_1/runs.log`"):
        assert any(path in r for r in rows), path
    sd12 = [r for r in rows if "| Supplementary Data 12 |" in r]
    assert sum("part `ror_matches_and_local_route.tar.gz` |" in r for r in sd12) == 1
    order = [r.split(" | ")[3] for r in sd12]
    assert order.index("`outputs_v2/l3_openalex/compare_final/`") == order.index(
        "`outputs_v2/l3_openalex/parse/`") + 1
    sd14 = [r.split(" | ")[3] for r in rows if "| Supplementary Data 14 |" in r]
    assert sd14[1:] == ["`outputs_v2/analysis_v2_1/audited/`",
                        "`outputs_v2/analysis_v2_1/runs.log`"]
    # a row limited to a pattern gives the grep that reproduces its folder SHA-256
    figs = next(r for r in rows if "(`sfig*.*`)" in r)
    digest = figs.split("`")[-4]
    cmd = figs.split("(folder: `")[1].split("`)")[0].replace("\\|", "|")
    assert cmd.startswith("grep -E '  manuscript_v7/figures/sfig")
    got = subprocess.run(cmd.split(" | ")[0], shell=True, cwd=out, capture_output=True).stdout
    assert hashlib.sha256(got).hexdigest() == digest and got.count(b"\n") == 2
    # a plain folder row: the recipe of the introduction
    sd9 = next(r for r in rows if "`outputs_v2/l3_openalex/compare_final/`" in r)
    got = subprocess.run("grep -F '  outputs_v2/l3_openalex/compare_final/' SHA256SUMS",
                         shell=True, cwd=out, capture_output=True).stdout
    assert f"`{hashlib.sha256(got).hexdigest()}` (folder)" in sd9
    assert "hashes only the lines of the folder's own files that match" in text
    # the labeling page: built from the same template and script as the rater pages
    page = next(r for r in rows if "Labeling page (unnumbered)" in r)
    assert "built from the same template and script as the gold-standard rater pages" in page
    assert "a message that the units cannot be loaded" in page
    assert "the template the gold-standard rater pages were built from" not in page


def test_the_supplement_map_without_the_exports_records_uses_the_pinned_si(tmp_path):
    text = ASM.repo_index(tmp_path, 7, {}, {})
    si = next(r for r in text.splitlines() if r.startswith("| 01 | Supplementary Information |"))
    assert f"`{ASM.PINNED_SI_SHA256}`" in si


def test_verify_fails_on_a_tracked_file_missing_from_sha256sums(tmp_path, capsys):
    """R7: a file not listed in SHA256SUMS passed silently."""
    import shutil
    import subprocess

    if not shutil.which("git"):
        pytest.skip("git is not installed")
    root = tree(tmp_path / "repo", {
        "a.txt": "alpha\n",
        "outputs_v2/analysis_v2_1/institutions_validated/x.csv": "1\n",
    })
    run = root / "outputs_v2/analysis_v2_1/institutions_validated"
    (run / "MANIFEST.json").write_text(json.dumps(
        {"outputs_sha256": {"x.csv": EX.sha256_file(run / "x.csv")}}))
    (root / "RELEASE_MANIFEST.json").write_text(json.dumps({"inputs": [],
                                                            "zenodo_data_parts": []}))
    EX.write_sums(root)
    assert VR.main(["--root", str(root)]) == 0  # not a git work tree: nothing more is checked
    assert "not a git work tree" in capsys.readouterr().out
    git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.org"]
    subprocess.run([*git, "init", "-q"], check=True)
    (root / "extra.txt").write_text("not listed\n")
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "t"], check=True)
    assert VR.main(["--root", str(root)]) == 1
    assert "tracked but not in SHA256SUMS: extra.txt" in capsys.readouterr().out
    EX.write_sums(root)
    subprocess.run([*git, "add", "-A"], check=True)
    assert VR.main(["--root", str(root)]) == 0


def test_a_web_address_with_a_home_segment_is_not_a_home_folder_path():
    """The ROR dump, published unchanged, holds 86 institution URLs such as
    'https://www.example.ch/home/research/'; the scan read them as home-folder paths."""
    for url in ("https://www.example.ch/home/research/", "http://en.example.org/Users/x/",
                '"url": "https://www.example.edu/home/admissions/x.html"'):
        assert "home-folder paths" not in EX.scan_text(url, "x.json"), url
    user = "/Users/" + "jdoe/"  # built, so this file holds no path
    for text in (f'"path": "{user}project/x.csv"', f"file://{user}x", f"cd {user}x",
                 f"'{user}x'"):
        assert EX.scan_text(text, "x.json").get("home-folder paths") == 1, text


# ----------------------------------------------------------------------------- round 3 (29 Nov)


@pytest.mark.parametrize("escape", ["\\r", "\\n", "\\u00e9", "\\t"])
def test_a_json_escape_right_before_an_address_still_parses_after_masking(tmp_path, escape):
    """R3-11: the address rule started on the letter of a JSON escape ("\\r" before an address),
    so the masked line held a lone backslash before the token: 2 of the 183 lines of the OpenAlex
    archive no longer parsed, and s12 stopped on the data record's copy."""
    BZ = sys.modules.get("build_zenodo_parts") or load("build_zenodo_parts", "scripts/release")
    lines = [
        f'{{"body": {{"raw": "Dept. of X{escape}jdoe@example.org"}}, "id": 1}}',
        f'{{"body":{{"raw":"E-mail:{escape}{PERSONAL}","n":[1,2]}}}}',
        '{"body": {"raw": "no address here"}}',
    ]
    src = tmp_path / "archive.jsonl"
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = io.BytesIO()
    counts = BZ.transform_lines(src, out, openalex=False)
    got = out.getvalue().decode("utf-8").splitlines()
    assert counts["e-mail addresses masked"] == 2
    for line in got:
        obj = json.loads(line)  # every line still parses
        assert not EX.de.find_emails(json.dumps(obj))
    # masked as the decoded value is everywhere (the string tables are masked value by value)
    assert json.loads(got[0])["body"]["raw"] == EX.de.mask(json.loads(lines[0])["body"]["raw"])
    assert got[2] == lines[2]  # a line without an address keeps its bytes
    # the repository copies are masked value by value too, a .json document as well
    value = "x" + json.loads(f'"{escape}"') + PERSONAL  # the escape in the file, not the value
    (tmp_path / "doc.json").write_text(json.dumps({"a": value}, indent=1) + "\n")
    for name in ("archive.jsonl", "doc.json"):
        data, why = EX.transform(tmp_path / name, "mask", {}, tmp_path)
        text = data.decode("utf-8")
        for chunk in ([text] if name.endswith(".json") else text.splitlines()):
            json.loads(chunk)
        assert "\\[e-mail" not in text and "e-mail addresses masked" in why


def test_a_masked_json_line_keeps_its_formatting_when_the_text_mask_is_safe():
    line = '{"a": "write to jdoe@example.org", "b": "x"}'
    new, n = EX.mask_json_doc(line)
    assert n == 1 and new == '{"a": "write to [e-mail address]", "b": "x"}'
    compact = '{"a":"\\u00e9jdoe@example.org","b":"\\u00e9"}'
    new, n = EX.mask_json_doc(compact)
    # "é" is a word character of the L2 rule, so it is part of the address, as in the tables
    assert n == 1 and json.loads(new) == {"a": EX.de.mask("éjdoe@example.org"), "b": "é"}
    assert new == '{"a":"[e-mail address]","b":"\\u00e9"}'  # the line's own style
    tab = '{"a":"x\\tjdoe@example.org"}'
    new, n = EX.mask_json_doc(tab)
    assert json.loads(new) == {"a": "x\t[e-mail address]"} and new == '{"a":"x\\t[e-mail address]"}'


def _git(root: Path, *args: str) -> None:
    import subprocess

    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.org",
                    *args], check=True, capture_output=True)


def test_the_export_refuses_sources_that_differ_from_the_commit(tmp_path, monkeypatch):
    """R3-5, 7, 12, 32: the staging was exported from an uncommitted working tree, and
    RELEASE_MANIFEST.json named a commit that did not hold 25 of the exported files."""
    import shutil

    if not shutil.which("git"):
        pytest.skip("git is not installed")
    root = tree(tmp_path / "p", {"scripts/a.py": "x = 1\n", "scripts/b.py": "y = 2\n",
                                 "outputs_v2/r.csv": "1\n", ".gitignore": "outputs_v2/\n"})
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "t")
    srcs = ["scripts/a.py", "scripts/b.py", "outputs_v2/r.csv"]
    assert EX.dirty_sources(srcs, root) == []  # the ignored output is not a dirty source
    (root / "scripts/a.py").write_text("x = 2\n")  # a modified tracked file
    (root / "scripts/new.py").write_text("z = 3\n")  # an untracked one
    (root / "scripts/other.py").write_text("not exported\n")
    assert EX.dirty_sources(srcs + ["scripts/new.py"], root) == ["scripts/a.py", "scripts/new.py"]
    (root / ".gitignore").write_text("outputs_v2/\nscripts/hidden.py\n")
    (root / "scripts/hidden.py").write_text("h = 1\n")
    assert "scripts/hidden.py" in EX.dirty_sources(["scripts/hidden.py"], root)
    # export() stops before it writes anything
    monkeypatch.setattr(EX, "allowlist", lambda: [EX.Entry("scripts"), EX.Entry("outputs_v2")])
    with pytest.raises(SystemExit, match="differ from the commit HEAD records"):
        EX.export(out=tmp_path / "out", zdir=tmp_path / "z", root=root)
    assert not (tmp_path / "out").exists()


def test_zenodo_members_that_name_an_original_sha256_are_listed(tmp_path):
    """R3-14: 10 members of superseded_records named the original SHA-256 of 8 files the
    repository ships changed, and no record said so."""
    orig = "d" * 64
    root = tree(tmp_path / "p", {"old/record.json": json.dumps({"x.csv": orig}),
                                 "old/big.parquet": orig})
    files = {"x.csv": {"source_sha256": orig, "changed": True, "rule": "mask"},
             "y.csv": {"source_sha256": "e" * 64, "changed": False, "rule": "copy"}}
    members = {"old/record.json": "superseded.tar.gz", "old/big.parquet": "superseded.tar.gz"}
    assert EX.zenodo_members_naming(files, root, members) == {
        "x.csv": ["superseded.tar.gz: old/record.json"]}


def test_manifests_that_record_an_earlier_version_of_shipped_code_are_listed(tmp_path):
    """R3-16: stage manifests recorded earlier versions of 11 shipped code, config or prompt
    files, and the README explained only a_run_v2_1.py."""
    import shutil

    if not shutil.which("git"):
        pytest.skip("git is not installed")
    root = tree(tmp_path / "p", {"src/m.py": "v = 1\n", "config/c.yaml": "a: 1\n"})
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "one")
    old = EX.sha256_file(root / "src/m.py")
    (root / "src/m.py").write_text("v = 2\n")
    _git(root, "commit", "-q", "-am", "two")
    out = tree(tmp_path / "s", {
        "src/m.py": "v = 2\n", "config/c.yaml": "a: 1\n",
        "outputs_v2/s/manifest.json": json.dumps({
            "modules_sha256": {"src/m.py": old},
            "inputs": [{"path": f"{root}/config/c.yaml",
                        "sha256": EX.sha256_file(root / "config/c.yaml")}]}),
    })
    files = {rel: {"sha256": EX.sha256_file(out / rel), "source_sha256": EX.sha256_file(out / rel),
                   "changed": False}
             for rel in ("src/m.py", "config/c.yaml", "outputs_v2/s/manifest.json")}
    rows = EX.earlier_versions(files, out, root)
    assert len(rows) == 1  # the config is recorded at its shipped version
    r = rows[0]
    assert (r["manifest"], r["file"], r["recorded_sha256"]) == ("outputs_v2/s/manifest.json",
                                                                "src/m.py", old)
    assert r["shipped_sha256"] == files["src/m.py"]["sha256"]
    assert r["recorded_version_in"] and len(r["changed_in"]) == 1


def test_a_zenodo_only_row_of_the_supplement_map_gives_its_parts_sha256(tmp_path):
    """R3-13: five rows held only by the data record said 'in the data record's SHA256SUMS'
    although the parts are built before the export and their hashes are known."""
    zenodo = {"data/labels_v2/runs_v2_1/full/pass1/x.json": "model_runs_v2_1_full.tar.gz"}
    text = ASM.repo_index(tmp_path, 7, {}, zenodo, part_sha={"model_runs_v2_1_full.tar.gz":
                                                               "f" * 64})
    row = next(line for line in text.splitlines() if "model_runs_v2_1_full" in line)
    assert f"`{'f' * 64}`" in row and "SHA256SUMS" not in row


def test_the_checks_report_names_the_human_checker_as_rater_a(tmp_path):
    """R3-1: outputs_v2/checks_v2_1/score/report.md named the first author by his given name 15
    times as plain text ('<name> checked 50 of each set', 'Opus \\ <name>')."""
    report = ("Opus 5.5 read every item; Quentin checked 50 of each set. Where they differ, "
              "Quentin's verdict stands.\n### Opus against Quentin on his 50\n"
              "Quentin reviewed the items.\n  | Opus \\ Quentin | correct |\n")
    root = tree(tmp_path / "p", {"report.md": report})
    data, why = EX.transform(root / "report.md", "rater_a", {}, root)
    text = data.decode()
    assert "Quentin" not in text and "checks report" in why
    assert "Rater A reviewed the items." in text and "| Opus \\ rater A |" in text
    assert "rater A's verdict stands" in text
    rules = {e.repo: e.rule for e in EX.allowlist()}
    resolved = {repo: rule for repo, rule in rules.items()}
    assert resolved["outputs_v2/checks_v2_1/score/report.md"] == "rater_a"
    # the rater_a entries come after every folder or file entry that also takes them
    order = [e.repo for e in EX.allowlist()]
    for rel in (*EX.RATER_A_NOTES, *EX.RATER_A_REPORTS):
        last = max(i for i, e in enumerate(EX.allowlist())
                   if e.repo == rel or rel.startswith(e.repo.rstrip("/") + "/"))
        assert EX.allowlist()[last].rule == "rater_a" and order[last] == rel


def test_the_page_sources_name_the_senior_author_and_co_authors_by_role(tmp_path, monkeypatch):
    """R3-3: the settlement page named the senior author four times ('Prof. <surname>'),
    although scripts/revision/pages/ is otherwise pseudonymized."""
    scrub = tmp_path / "scrub.txt"
    scrub.write_text(SCRUB + "Tandril -> the senior author\nOstrak -> a co-author\n")
    monkeypatch.setenv(EX.de.SCRUB_ENV, str(scrub))
    ASM._scrub.cache_clear()
    page = ("Quentin records the decisions and Prof. Tandril reviews them. Prof. Tandril asked. "
            "If you are not Prof. Ostrak, close this page. Tandril Road, Ostrak Hall.")
    root = tree(tmp_path / "p", {"scripts/revision/pages/settle_page/script.js": page})
    data, why = EX.transform(root / "scripts/revision/pages/settle_page/script.js", "pages", {},
                             root)
    text = data.decode()
    assert "Prof." not in text and "by name replaced by the role" in why
    assert "the senior author reviews them. The senior author asked." in text
    assert "If you are not a co-author" in text
    assert "Tandril Road, Ostrak Hall." in text  # place names keep their words
    found = EX.scan_text(page, "scripts/revision/pages/settle_page/script.js")
    assert found["a co-author's name in a page source"] == 3
    assert "a co-author's name in a page source" not in EX.scan_text(page, "docs/x.md")
    ASM._scrub.cache_clear()


def test_verify_flags_an_untracked_file_and_an_unlisted_file_without_git(tmp_path, capsys):
    """R3-9: an unlisted file passed when git did not track it, and in a copy without .git
    (the Zenodo archive of the release, GitHub's Download ZIP) no extra file was looked for."""
    import shutil

    root = tree(tmp_path / "repo", {
        "a.txt": "alpha\n",
        "outputs_v2/analysis_v2_1/institutions_validated/x.csv": "1\n",
        ".gitignore": "__pycache__/\n/zenodo_data/\ndata/labels_v2/ror/dump/\n"
                      "data/labels_v2/runs_v2_1/*\n!data/labels_v2/runs_v2_1/full/\n"
                      "data/labels_v2/runs_v2_1/full/*\n"
                      "!data/labels_v2/runs_v2_1/full/manifest.json\n",
        "data/labels_v2/runs_v2_1/full/manifest.json": "{}\n",
    })
    run = root / "outputs_v2/analysis_v2_1/institutions_validated"
    (run / "MANIFEST.json").write_text(json.dumps(
        {"outputs_sha256": {"x.csv": EX.sha256_file(run / "x.csv")}}))
    (root / "RELEASE_MANIFEST.json").write_text(json.dumps({"inputs": [],
                                                            "zenodo_data_parts": []}))
    EX.write_sums(root)
    # restored parts and caches are not looked for
    tree(root, {"zenodo_data/p.tar.gz": b"x", "data/labels_v2/ror/dump/d.zip": b"x",
                "data/labels_v2/runs_v2_1/full/pass1/out.json": "{}",
                "data/labels_v2/runs_v2_1/gold/x.json": "{}", "src/__pycache__/m.pyc": b"x"})
    assert VR.main(["--root", str(root)]) == 0
    assert "not a git work tree" in capsys.readouterr().out
    (root / "outputs_v2/EXTRA_unlisted.txt").write_text("x\n")
    assert VR.main(["--root", str(root)]) == 1
    assert "not in SHA256SUMS: outputs_v2/EXTRA_unlisted.txt" in capsys.readouterr().out
    if not shutil.which("git"):
        return
    _git(root, "init", "-q")
    (root / "outputs_v2/EXTRA_unlisted.txt").unlink()
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "t")
    assert VR.main(["--root", str(root)]) == 0
    capsys.readouterr()
    (root / "outputs_v2/EXTRA_unlisted.txt").write_text("x\n")  # left untracked
    assert VR.main(["--root", str(root)]) == 1
    assert "untracked and not in SHA256SUMS: outputs_v2/EXTRA_unlisted.txt" in \
        capsys.readouterr().out
