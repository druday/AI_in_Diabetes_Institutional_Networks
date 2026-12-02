"""build_network_explorer.py --no-artifact-page: the release build has no claude.ai variant.

Fault (critic gap 11, 28 Nov 2026): every build wrote network_explorer.artifact.html and listed
it in build_manifest.json and its hashes, so the public release would carry a page made only
for publishing on claude.ai.
"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load():
    spec = importlib.util.spec_from_file_location(
        "build_network_explorer", ROOT / "scripts/revision/build_network_explorer.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _data(out: Path) -> None:
    (out / "data").mkdir(parents=True, exist_ok=True)
    (out / "data/views.csv").write_text("v\n1\n")
    (out / "check.json").write_text("{}")


def test_without_the_artifact_page_none_is_written_listed_or_hashed(tmp_path):
    bx = load()
    out = tmp_path / "explorer"
    (out).mkdir()
    (out / "network_explorer.artifact.html").write_text("stale")  # from an earlier build
    page, art = bx.write_pages(out, "<title>X</title>", "<p>x</p>", artifact=False)
    assert art is None and not (out / "network_explorer.artifact.html").exists()
    assert page.read_text().startswith("<!doctype html>")
    fields = bx.page_fields(page, art)
    assert "artifact_page" not in fields and fields["page"].endswith("network_explorer.html")
    _data(out)
    hashed = bx.hashed_outputs(out, page, art)
    assert [p.name for p in hashed] == ["network_explorer.html", "check.json", "views.csv"]


def test_by_default_the_artifact_page_is_written_listed_and_hashed(tmp_path):
    bx = load()
    out = tmp_path / "explorer"
    page, art = bx.write_pages(out, "<title>X</title>", "<p>x</p>")
    assert art is not None and art.read_text() == "<title>X</title><p>x</p>"
    assert "<!doctype" not in art.read_text()
    assert bx.page_fields(page, art)["artifact_page"].endswith("network_explorer.artifact.html")
    _data(out)
    assert art in bx.hashed_outputs(out, page, art)


def test_the_flag_reaches_the_build(tmp_path, monkeypatch):
    bx = load()
    seen = {}

    def fake_build(run, out, vendor, artifact_page=True, units_run=None):
        seen["artifact_page"] = artifact_page
        return {"page": "p", "page_bytes": 1, "data_gzip_bytes": 1, "views": [], "unit_views": []}

    monkeypatch.setattr(bx, "build", fake_build)
    assert bx.main(["--out", str(tmp_path / "o"), "--no-artifact-page"]) == 0
    assert seen == {"artifact_page": False}
    bx.main(["--out", str(tmp_path / "o")])
    assert seen == {"artifact_page": True}


def test_without_the_ror_dump_the_build_says_where_to_get_it(tmp_path):
    """R6a (29 Nov 2026): in a public clone, which has no ROR dump, the build ended in a raw
    FileNotFoundError. Release audit (1 Dec 2026): the dump was cut from the data record, but the
    message still sent the reader to a data-record part and to a make target the release lacks;
    it now points to ROR's own record."""
    import pytest

    bx = load()
    with pytest.raises(bx.BuildError) as e:
        bx.require_dump(tmp_path / "data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip")
    msg = str(e.value)
    assert "doi:10.5281/zenodo.24378467" in msg and "published by ROR" in msg
    assert "Zenodo data record" not in msg and "fetch-data" not in msg
    assert "v2.16-2026-11-19-ror-data.zip" in msg
    assert "data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip" in msg
    present = tmp_path / "dump.zip"
    present.write_bytes(b"PK")
    bx.require_dump(present)  # no error


def test_the_build_checks_the_dump_before_reading_any_input(tmp_path, monkeypatch):
    import pytest

    bx = load()
    monkeypatch.setattr(bx, "input_paths", lambda cfg: {"ror_dump": tmp_path / "missing.zip"})

    def never(*_a, **_k):
        raise AssertionError("inputs read before the dump was checked")

    monkeypatch.setattr(bx, "check_inputs", never)
    with pytest.raises(bx.BuildError, match="ROR dump is missing"):
        bx.build(tmp_path / "run", tmp_path / "out", None)


def test_outputs_outside_the_repository_are_recorded_relative_to_out(tmp_path):
    """R6b: with --out outside the repository, build_manifest.json held absolute paths (with
    the home folder)."""
    bx = load()
    out = tmp_path / "explorer"
    page, art = bx.write_pages(out, "<title>X</title>", "<p>x</p>", artifact=False)
    _data(out)
    fields = bx.page_fields(page, art, out)
    assert fields["page"] == "network_explorer.html"
    hashed = [bx.out_rel(p, out) for p in bx.hashed_outputs(out, page, art)]
    assert hashed == ["network_explorer.html", "check.json", "data/views.csv"]
    assert not any(h.startswith("/") for h in hashed)
    # inside the repository, as the shipped manifest records: relative to the root
    inside = ROOT / "manuscript_v7/network_explorer/network_explorer.html"
    assert bx.out_rel(inside, ROOT / "manuscript_v7/network_explorer") == (
        "manuscript_v7/network_explorer/network_explorer.html"
    )


def test_group_c_is_named_clinical_medicine_and_the_default_build_leaves_v7_alone():
    """Fault (29 Nov 2026): the v7 explorer named analysis group C "Other clinical medicine"
    (the codebook draft's name), against the standard term "clinical medicine"; and its default
    output folder was the frozen manuscript_v7/."""
    bx = load()
    _names, groups, _of = bx.code_and_group_names(bx.yaml.safe_load(bx.ANALYSIS_YAML.read_text()))
    assert groups["C"] == "Clinical medicine"
    assert "manuscript_v7" not in str(bx.OUT_DEFAULT)
