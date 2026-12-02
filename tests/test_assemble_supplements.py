"""The supplements folder (plan M10): archive on a new version, the index, de-identification.

No real name appears here: the raters' given names are stand-ins ("quentin" for rater A, "zelda"
for rater B) whose SHA-256 replaces the script's, and the scrub list is an invented one.
"""

import datetime as dt
import hashlib
import importlib.util
import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name: str):
    path = ROOT / "scripts/revision" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


A = load("assemble_supplements")

# stand-ins for the raters' given names, known to the script only by their SHA-256
STAND_INS = {
    hashlib.sha256(b"quentin").hexdigest(): "[rater A]",
    hashlib.sha256(b"zelda").hexdigest(): "[rater B]",
}
# an invented scrub list (config/local/scrub_names.txt has the real one, never committed)
SCRUB = """# invented names for the tests
Quentin Arbuckle Fenwick -> the first author
Fenwick -> the first author
Ostrander -> the senior author
Vellacott -> a co-author
Zelda Quist -> rater B
"""
# the real list, found as deidentify finds it (AI_DIABETOLOGY_SCRUB_NAMES, else
# config/local/scrub_names.txt), read at import, before the fixture below points the variable at
# the invented list. Fault (29 Nov 2026): the test read the fixed path and ignored the variable.
REAL_SCRUB = A.de.scrub_path()


@pytest.fixture(autouse=True)
def stand_ins(tmp_path, monkeypatch):
    scrub = tmp_path / "scrub_names.txt"
    scrub.write_text(SCRUB)
    monkeypatch.setenv(A.de.SCRUB_ENV, str(scrub))
    monkeypatch.setattr(A, "RATER_NAME_SHA256", dict(STAND_INS))
    A._rater.cache_clear()
    A._scrub.cache_clear()
    yield
    A._rater.cache_clear()
    A._scrub.cache_clear()


def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    for v in (7, 8):
        ms = root / f"manuscript_v{v}"
        ms.mkdir(parents=True)
        with zipfile.ZipFile(ms / f"AI_Diabetes_Supplementary_Information_v{v}.docx", "w") as z:
            z.writestr("word/document.xml", f"<w:document>SI v{v}</w:document>")
        (ms / "explorer.html").write_text(f"<html>explorer v{v}</html>")
    labels = root / "labels"
    labels.mkdir()
    account = "u_" + "TestAccount0000000000x"  # built at run time, so no ID is written here
    (labels / "settlement.csv").write_text(
        f"item,settled_by,note\n1,{account},Quentin: it is IIT\n"
    )
    (labels / "page.json").write_text(json.dumps({"code": "V01", "by": account}))
    raw = ["Dept of X, Univ Y. a.b@uni.example.com", "Dept of Z"]
    pd.DataFrame({"raw": raw, "n": [1, 2]}).to_parquet(labels / "strings.parquet")
    return root


def items() -> list:
    return [
        A.Item(
            1,
            "Supplementary Information",
            "SI",
            "manuscript_v{v}/AI_Diabetes_Supplementary_Information_v{v}.docx",
            "01_Supplementary_Information_v{v}.docx",
        ),
        A.Item(
            3,
            "Supplementary Data 13",
            "Explorer",
            "manuscript_v{v}/explorer.html",
            "03_Supplementary_Data_13_Network_Explorer_v{v}.html",
        ),
        A.Item(
            13,
            "Supplementary Data 11",
            "Human labels",
            "labels",
            "13_Supplementary_Data_11_Human_Labels",
            names=True,
        ),
    ]


def digests(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def test_version_8_moves_the_v7_folder_into_archive_intact(tmp_path):
    root = project(tmp_path)
    dest = root / "Supplementary_Materials"
    v7 = A.assemble(7, root=root, dest=dest, items=items())
    before = digests(v7)
    v8 = A.assemble(
        8, root=root, dest=dest, items=items(), now=dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
    )
    assert not v7.exists()
    archived = dest / "Archive" / v7.name
    assert digests(archived) == before  # moved unchanged, nothing deleted
    assert v8.name == "AI_Diabetes_Supplementary_Materials_v8"
    assert "explorer v8" in (v8 / "03_Supplementary_Data_13_Network_Explorer_v8.html").read_text()
    readme = (v8 / "README.md").read_text()
    assert "moved to `Archive/AI_Diabetes_Supplementary_Materials_v7`" in readme


def test_same_version_needs_rebuild_and_a_later_version_is_never_archived(tmp_path):
    root = project(tmp_path)
    dest = root / "Supplementary_Materials"
    A.assemble(8, root=root, dest=dest, items=items())
    with pytest.raises(SystemExit, match="--rebuild"):
        A.assemble(8, root=root, dest=dest, items=items())
    with pytest.raises(SystemExit, match="later version"):
        A.assemble(7, root=root, dest=dest, items=items())


def test_a_rebuild_replaces_its_own_version_in_place_and_archives_nothing(tmp_path):
    """The third run moved the earlier v7 build into Archive/ as "..._v7_superseded_<time>": a
    faulty duplicate of v7 that still held a rater's name. An earlier build of the same version
    is not an earlier version."""
    root = project(tmp_path)
    dest = root / "Supplementary_Materials"
    v8 = A.assemble(8, root=root, dest=dest, items=items())
    (root / "manuscript_v8/explorer.html").write_text("<html>explorer v8, rebuilt</html>")
    now = dt.datetime(2026, 12, 2, 9, 30, tzinfo=dt.UTC)
    again = A.assemble(8, root=root, dest=dest, items=items(), rebuild=True, now=now)
    assert again == v8 and v8.is_dir()
    assert "rebuilt" in (v8 / "03_Supplementary_Data_13_Network_Explorer_v8.html").read_text()
    assert not (dest / "Archive").exists()
    assert sorted(p.name for p in dest.iterdir()) == ["AI_Diabetes_Supplementary_Materials_v8"]
    assert "Archived by this run" not in (v8 / "README.md").read_text()


def test_a_new_version_still_archives_the_previous_one_after_a_rebuild(tmp_path):
    root = project(tmp_path)
    dest = root / "Supplementary_Materials"
    A.assemble(7, root=root, dest=dest, items=items())
    v7 = A.assemble(7, root=root, dest=dest, items=items(), rebuild=True)
    before = digests(v7)
    A.assemble(8, root=root, dest=dest, items=items())
    archived = sorted(p.name for p in (dest / "Archive").iterdir())
    assert archived == ["AI_Diabetes_Supplementary_Materials_v7"]
    assert digests(dest / "Archive" / archived[0]) == before


def test_the_index_lists_every_copied_file_with_its_sha256(tmp_path):
    root = project(tmp_path)
    out = A.assemble(7, root=root, dest=root / "Supplementary_Materials", items=items())
    files = digests(out)
    files.pop("README.md")
    readme = (out / "README.md").read_text()
    sums = dict(
        reversed(line.split("  ", 1)) for line in (out / "SHA256SUMS.txt").read_text().splitlines()
    )
    assert sums == {k: v for k, v in files.items() if k != "SHA256SUMS.txt"}
    for rel, digest in sums.items():
        assert re.search(rf"\| `{re.escape(rel)}` \|.*\| `{digest}` \|", readme), rel
    assert readme.index("01_Supplementary_Information_v7.docx") < readme.index(
        "03_Supplementary_Data_13"
    )


def test_personal_data_is_not_copied_as_it_is(tmp_path):
    root = project(tmp_path)
    out = A.assemble(7, root=root, dest=root / "Supplementary_Materials", items=items())
    labels = out / "13_Supplementary_Data_11_Human_Labels"
    csv = (labels / "settlement.csv").read_text()
    assert "u_QngHtN76" not in csv and "Quentin" not in csv
    assert "[account id]" in csv and "[rater A]" in csv
    assert json.loads((labels / "page.json").read_text())["by"] == "[account id]"
    raw = pd.read_parquet(labels / "strings.parquet")["raw"].tolist()
    assert raw == ["Dept of X, Univ Y. [e-mail address]", "Dept of Z"]
    readme = (out / "README.md").read_text()
    assert "de-identified copy: 1 e-mail addresses replaced" in readme
    # a file that cannot be de-identified here stops the run instead of being copied
    (root / "manuscript_v7/explorer.html").write_text("<p>write to someone@example.org</p>")
    with pytest.raises(SystemExit, match="cannot be de-identified"):
        A.assemble(7, root=root, dest=root / "Supplementary_Materials", items=items(), rebuild=True)
    assert (root / "Supplementary_Materials" / out.name).is_dir()  # the earlier folder untouched


def test_rater_names_are_replaced_in_every_copy_and_the_script_names_nobody(tmp_path, monkeypatch):
    """The second assembly copied rater A's given name 125 times in 11 files (decision notes in
    the protocol and codebook files, the SI's document properties), because names were replaced
    only in the human-label item and Word files were scanned only for e-mails."""
    root = project(tmp_path)
    (root / "config").mkdir()
    (root / "config/checks.yaml").write_text("# Quentin checks a random 50 of each set\nn: 50\n")
    (root / "config/notes.md").write_text("Rated by Zelda Quist, rater B.\n")
    si = root / "manuscript_v7/AI_Diabetes_Supplementary_Information_v7.docx"
    with zipfile.ZipFile(si, "w") as z:
        z.writestr("word/document.xml", "<w:document>Rater A is the first author.</w:document>")
        z.writestr(
            "docProps/core.xml",
            "<cp:coreProperties><dc:creator>Quentin Arbuckle Fenwick</dc:creator>"
            "<cp:lastModifiedBy>Fenwick, Quentin A</cp:lastModifiedBy></cp:coreProperties>",
        )
    extra = [
        A.Item(9, "Supplementary Data 7", "Protocols", "config/checks.yaml", "09/checks.yaml"),
        A.Item(5, "Supplementary Data 3", "Codebook", "config/notes.md", "05/notes.md"),
    ]
    out = A.assemble(7, root=root, dest=root / "Supplementary_Materials", items=items() + extra)
    assert (out / "09/checks.yaml").read_text().startswith("# [rater A] checks a random 50")
    assert (out / "05/notes.md").read_text() == "Rated by rater B, rater B.\n"
    with zipfile.ZipFile(out / "01_Supplementary_Information_v7.docx") as z:
        core = z.read("docProps/core.xml").decode()
        assert "Quentin" not in core and "Fenwick" not in core
        assert "<dc:creator></dc:creator>" in core
        assert "first author" in z.read("word/document.xml").decode()  # the body as it was
    for p in out.rglob("*"):
        if p.is_file() and p.suffix in (".csv", ".json", ".md", ".yaml"):
            assert not A.rater_names(p.read_text()), p
    # the script holds the raters' names only as digests (checked with the real ones)
    monkeypatch.setattr(A, "RATER_NAME_SHA256", REAL_RATERS)
    A._rater.cache_clear()
    src = (ROOT / "scripts/revision/assemble_supplements.py").read_text()
    assert not A.rater_names(src.replace("[rater A]", "").replace("[rater B]", ""))


REAL_RATERS = dict(A.RATER_NAME_SHA256)
CODE = [
    "scripts/revision/assemble_supplements.py",
    "tests/test_assemble_supplements.py",
    "scripts/revision/build_manuscript_docx.py",
    "tests/test_build_manuscript_docx.py",
    "scripts/revision/make_figures_v7.py",
    "manuscript_v7/tables/build_si_tables.py",
]


def test_the_code_names_no_one_on_the_real_scrub_list(monkeypatch):
    """The fourth run's script gave the first author's middle name and surname as a docstring
    example, and its tests used his given and full name: the self-test looked only for the two
    raters' given names (by hash). Every word of every name on the scrub list is looked for."""
    if not REAL_SCRUB.is_file():
        pytest.skip("needs the scrub list (AI_DIABETOLOGY_SCRUB_NAMES or the git-ignored "
                    "config/local/scrub_names.txt)")
    words = {
        w.lower()
        for e in A.de.parse_scrub_names(REAL_SCRUB.read_text(encoding="utf-8"))
        for w in re.findall(r"[A-Za-z]{3,}", e.name)
        if w.lower() not in ("prof", "the")
    }
    for i, rel in enumerate(CODE):
        found = set(re.findall(r"[A-Za-z]+", (ROOT / rel).read_text(encoding="utf-8").lower()))
        # a bare boolean, so that a failure names the file, never the name
        named = bool(found & words)
        assert not named, f"{rel} holds a name of the scrub list (file {i})"
    monkeypatch.setattr(A, "RATER_NAME_SHA256", REAL_RATERS)
    A._rater.cache_clear()
    for rel in CODE:
        text = (ROOT / rel).read_text().replace("[rater A]", "").replace("[rater B]", "")
        named = bool(A.rater_names(text))
        assert not named, rel


def test_author_names_are_replaced_by_their_roles_from_the_scrub_list(tmp_path, monkeypatch):
    """The fourth folder named the senior author ("Prof. <surname>") 7 times in the protocol and
    codebook copies, and a co-author 4 times in a protocol copy and two s12 manifest.json files:
    the script knew only the raters' given names and never read the scrub list."""
    root = project(tmp_path)
    (root / "config").mkdir()
    (root / "config/evaluation_v2.yaml").write_text(
        "decision: agreed with Prof. Ostrander (26 Nov 2026)\n"
        "by: Ostrander (the senior author, 27 Nov)\nsite: Ostrander Road Hospital\n"
    )
    (root / "s12").mkdir()
    (root / "s12/manifest.json").write_text(
        json.dumps(
            {
                "note": "run as Prof. Vellacott asked",
                "who": "professor vellacott",
                # a PubMed affiliation names another person so: not the co-author
                "raw": "University of Michigan, Ann Arbor (Dr Vellacott)",
            }
        )
    )
    # a full name of the list is found in any case, a one-word name only after a title or
    # before its role: as a word of a place or an institution it is not a person (the first
    # try replaced syllables of Chinese place names and a word of "Maharana <name> Engineering
    # College" in the explorer's data)
    (root / "config/notes.md").write_text("Checked by zelda quist; QUENTIN ARBUCKLE FENWICK.\n")
    extra = [
        A.Item(9, "Supplementary Data 7", "Protocols", "config/evaluation_v2.yaml", "09/e.yaml"),
        A.Item(10, "Supplementary Data 8", "s12", "s12", "10/s12"),
        A.Item(5, "Supplementary Data 3", "Codebook", "config/notes.md", "05/notes.md"),
    ]
    out = A.assemble(7, root=root, dest=root / "Supplementary_Materials", items=items() + extra)
    assert (out / "09/e.yaml").read_text() == (
        "decision: agreed with the senior author (26 Nov 2026)\n"
        "by: the senior author\nsite: Ostrander Road Hospital\n"
    )
    assert json.loads((out / "10/s12/manifest.json").read_text()) == {
        "note": "run as a co-author asked",
        "who": "a co-author",
        "raw": "University of Michigan, Ann Arbor (Dr Vellacott)",
    }
    assert (out / "05/notes.md").read_text() == "Checked by rater B; the first author.\n"
    readme = (out / "README.md").read_text()
    notes = re.findall(r"de-identified copy: ([^|]*?) \|", readme)
    assert notes.count("2 author names replaced") == 3, notes
    for p in out.rglob("*"):
        if p.is_file() and p.suffix in (".csv", ".json", ".md", ".yaml"):
            assert not A.scan(p.read_text()), p
    # without the scrub list the run stops before anything is copied
    monkeypatch.setenv(A.de.SCRUB_ENV, str(tmp_path / "missing.txt"))
    A._scrub.cache_clear()
    with pytest.raises(SystemExit, match="No names to scrub"):
        A.assemble(8, root=root, dest=root / "Supplementary_Materials", items=items())
    assert not (root / "Supplementary_Materials/AI_Diabetes_Supplementary_Materials_v8").exists()


def test_encoded_html_data_and_files_of_unknown_type_are_scanned(tmp_path):
    """The explorer page's data (gzip + base64 script blocks, 16 MB of JSON) was never decoded
    for the scan, and files with no extension (two SHA256SUMS files) were copied unscanned."""
    import base64
    import gzip

    root = project(tmp_path)
    data = json.dumps({"nodes": [{"label": "Harvard University"}]}).encode()
    block = base64.b64encode(gzip.compress(data, mtime=0)).decode()
    page = f"<html><script type='application/octet-stream' id='d'>{block}</script></html>"
    (root / "manuscript_v7/explorer.html").write_text(page)
    sums = root / "labels/answers"
    sums.mkdir()
    (sums / "SHA256SUMS").write_text("ab" * 32 + "  answers.csv\n")
    out = A.assemble(7, root=root, dest=root / "Supplementary_Materials", items=items())
    assert (out / "13_Supplementary_Data_11_Human_Labels/answers/SHA256SUMS").is_file()
    assert "Harvard University" in A.html_text(page)
    # e-mail addresses are counted around each "@" only, with the same result as EMAIL
    sample = "to a.b@uni.example.com, x_y@dept.example.org; not @home; " * 3 + "z" * 5000
    assert A.email_count(sample) == len(A.EMAIL.findall(sample)) == 6
    dest = root / "Supplementary_Materials"
    # a name inside the encoded data stops the run
    bad = json.dumps({"nodes": [{"label": "Prof. Ostrander's lab"}]}).encode()
    block = base64.b64encode(gzip.compress(bad, mtime=0)).decode()
    (root / "manuscript_v7/explorer.html").write_text(
        f"<html><script type='application/octet-stream' id='d'>{block}</script></html>"
    )
    with pytest.raises(SystemExit, match="author names"):
        A.assemble(7, root=root, dest=dest, items=items(), rebuild=True)
    (root / "manuscript_v7/explorer.html").write_text("<html>explorer v7</html>")
    # an extension-less text file with a name stops it, as does a binary file of unknown type
    (sums / "SHA256SUMS").write_text("ab" * 32 + "  answers_quentin.csv\n")
    with pytest.raises(SystemExit, match="rater names"):
        A.assemble(7, root=root, dest=dest, items=items(), rebuild=True)
    (sums / "SHA256SUMS").write_text("ab" * 32 + "  answers.csv\n")
    (sums / "blob.bin").write_bytes(b"\x00\x01\x02 binary")
    with pytest.raises(SystemExit, match="does not know"):
        A.assemble(7, root=root, dest=dest, items=items(), rebuild=True)


def test_a_de_identified_workbook_is_the_same_on_every_run(tmp_path):
    """The rebuilt submission_n100_expert_labels.xlsx differed from the earlier build only in
    dcterms:modified, which openpyxl sets to the time of saving."""
    from openpyxl import Workbook

    root = project(tmp_path)
    wb = Workbook()
    wb.active["A1"] = "rated by Quentin"
    wb.save(root / "labels/expert.xlsx")
    with zipfile.ZipFile(root / "labels/expert.xlsx") as z:
        src_core = z.read("docProps/core.xml").decode()
    modified = re.search(r"<dcterms:modified[^>]*>([^<]*)<", src_core).group(1)
    dest = root / "Supplementary_Materials"
    first = A.assemble(7, root=root, dest=dest, items=items())
    rel = "13_Supplementary_Data_11_Human_Labels/expert.xlsx"
    one = (first / rel).read_bytes()
    time.sleep(2.1)  # openpyxl's save time and zip member times move on
    again = A.assemble(
        7, root=root, dest=dest, items=items(), rebuild=True, now=dt.datetime(2027, 1, 1)
    )
    assert (again / rel).read_bytes() == one
    with zipfile.ZipFile(io.BytesIO(one)) as z:
        core = z.read("docProps/core.xml").decode()
    assert f">{modified}<" in core  # the source's time, not the time of saving
    from openpyxl import load_workbook

    assert load_workbook(again / rel).active["A1"].value == "rated by [rater A]"


def test_the_commit_line_names_only_the_assembler_code_as_uncommitted(tmp_path):
    """The README said "(with uncommitted changes)" whenever any tracked file of the project
    was edited, though only the assembler's own code decides what the folder holds."""
    import subprocess

    repo = tmp_path / "repo"
    (repo / "scripts/revision").mkdir(parents=True)
    (repo / "other.py").write_text("x = 1\n")
    (repo / A.OWN_CODE[0]).write_text("y = 1\n")
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.org"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "init"], check=True)
    (repo / "other.py").write_text("x = 2\n")
    assert "uncommitted" not in A.git_commit(repo)
    (repo / A.OWN_CODE[0]).write_text("y = 2\n")
    assert A.git_commit(repo).endswith(f"(with uncommitted changes to {A.OWN_CODE[0]})")


def test_readme_points_to_the_archive_from_anywhere_and_lists_the_promised_items(tmp_path):
    """An archived README said earlier versions were in `../Archive/`, wrong once it sits in
    Archive/ itself; and the default items left out the network variants of Supplementary Data
    8, the analysis outputs and the main figures' source data."""
    root = project(tmp_path)
    dest = root / "Supplementary_Materials"
    A.assemble(7, root=root, dest=dest, items=items())
    A.assemble(8, root=root, dest=dest, items=items())
    archived = (dest / "Archive/AI_Diabetes_Supplementary_Materials_v7/README.md").read_text()
    assert "`../Archive/`" not in archived and "`Supplementary_Materials/Archive/`" in archived
    defaults = A.default_items(7)
    srcs = {it.src + ("" if it.glob == "*" else f"/{it.glob}") for it in defaults}
    base = "outputs_v2/analysis_v2_1/institutions_validated"
    for want in (
        f"{base}/a2_structure/windows.csv",
        f"{base}/a4_null/null_by_window.csv",
        f"{base}/a7_participation/*.csv",
        f"{base}/a10_funding/network_by_stratum*.csv",
        f"{base}/a13_within_between/institution_domain_network.csv",
        base,
        "manuscript_v7/figures/source_data/fig*.csv",
    ):
        assert want in srcs, want
    page = next(it for it in defaults if it.label.startswith("Labeling page"))
    assert "audit" in page.title and "audit" in page.dest and "blank" not in page.title


def test_names_are_found_in_any_case_and_inside_tokens(tmp_path, monkeypatch):
    """The name check matched only capitalized whole words, so the copy of the run's
    MANIFEST.json kept '"target": "with_<rater A>"' (a lower-case name joined to "with_")."""
    fake = {hashlib.sha256(b"zelda").hexdigest(): "[rater B]"}
    monkeypatch.setattr(A, "RATER_NAME_SHA256", fake)
    A._rater.cache_clear()
    monkeypatch.setenv(A.de.SCRUB_ENV, str(tmp_path / "scrub_none.txt"))
    (tmp_path / "scrub_none.txt").write_text("Ostrander -> the senior author\n")
    A._scrub.cache_clear()
    for text in ("with_zelda", "ZELDA", "zelda2", "ZeldaQuist", "drZelda", "Zelda"):
        assert A.rater_names(text) == {"[rater B]": 1}, text
    for text in ("zeldas", "Gonzelda"):  # a longer word is not the name
        assert A.rater_names(text) == {}, text
    # nor is a chance match inside encoded data (a base64 image of the explorer page)
    blob = "J70UqoAt4MqzRVtZ" * 12 + "xZeldaMRAN1hf" + "kqsVH7FSDEuMLp" * 12
    assert A.rater_names(f"<img src='data:image/png;base64,{blob}'>") == {}
    assert A._replace_names(f"zelda {blob}") == (f"[rater B] {blob}", 1)
    out, n = A._replace_names('"target": "with_zelda", by ZELDA; ZeldaQuist')
    assert n == 3 and out == '"target": "with_[rater B]", by [rater B]; [rater B]Quist'
    root = project(tmp_path)
    run = root / "run"
    run.mkdir()
    (run / "MANIFEST.json").write_text(json.dumps({"l3_gate": {"target": "with_zelda"}}))
    extra = [A.Item(15, "Analysis outputs", "Run", "run", "15_Analysis_Outputs_Final_Run")]
    dest = root / "Supplementary_Materials"
    out_dir = A.assemble(7, root=root, dest=dest, items=items() + extra)
    copy = json.loads((out_dir / "15_Analysis_Outputs_Final_Run/MANIFEST.json").read_text())
    assert copy == {"l3_gate": {"target": "with_[rater B]"}}
    assert "1 rater names replaced" in (out_dir / "README.md").read_text()


def test_absolute_home_paths_are_scrubbed_from_copied_text(tmp_path):
    """The copy of MANIFEST.json kept '"score": "/Users/<user>/AI in Diabetology/outputs_v2/
    checks_v2_1/score/results.json"' and the script never looked for such paths."""
    root = project(tmp_path)
    run = root / "run"
    run.mkdir()
    inside = f"{root}/outputs_v2/checks_v2_1/score/results.json"
    (run / "MANIFEST.json").write_text(
        json.dumps({"score": inside, "other": "/Users/someone/elsewhere/x.json"})
    )
    extra = [A.Item(15, "Analysis outputs", "Run", "run", "15_Analysis_Outputs_Final_Run")]
    out = A.assemble(7, root=root, dest=root / "Supplementary_Materials", items=items() + extra)
    copy = json.loads((out / "15_Analysis_Outputs_Final_Run/MANIFEST.json").read_text())
    assert copy == {
        "score": "outputs_v2/checks_v2_1/score/results.json",
        "other": "/Users/[user]/elsewhere/x.json",
    }
    assert "2 absolute paths replaced" in (out / "README.md").read_text()
    assert not A.scan(json.dumps(copy))
    # a byte-for-byte file holding such a path stops the run instead of being copied
    (root / "manuscript_v7/explorer.html").write_text("<p>/Users/someone/AI/x</p>")
    with pytest.raises(SystemExit, match="absolute paths"):
        A.assemble(7, root=root, dest=root / "Supplementary_Materials", items=items(), rebuild=True)


def test_export_markers_are_skipped_and_si_figures_take_their_label(tmp_path):
    """255 empty '.B-NNN.json,by-others' markers were copied and indexed, and the SI figure
    files inside the folder kept their source names (sfig1.pdf)."""
    root = project(tmp_path)
    (root / "labels/.B-001.json,by-others").write_text("")
    (root / "labels/.rater_B.json,by-others").write_text("")
    figs = root / "manuscript_v7/figures"
    figs.mkdir()
    (figs / "sfig4.pdf").write_bytes(b"%PDF-1.4")
    (figs / "sfig4.png").write_bytes(b"png")
    extra = [
        next(it for it in A.default_items(7) if it.label == "Supplementary Figs. 1-5"),
    ]
    out = A.assemble(7, root=root, dest=root / "Supplementary_Materials", items=items() + extra)
    names = {p.name for p in out.rglob("*") if p.is_file()}
    assert not any(n.endswith("by-others") for n in names)
    assert "by-others" not in (out / "SHA256SUMS.txt").read_text()
    figdir = out / "01_Supplementary_Information_v7_files/figures"
    assert sorted(p.name for p in figdir.iterdir()) == [
        "Supplementary_Fig_4.pdf",
        "Supplementary_Fig_4.png",
    ]
