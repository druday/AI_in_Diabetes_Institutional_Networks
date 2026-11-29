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

    def fake_build(run, out, vendor, artifact_page=True):
        seen["artifact_page"] = artifact_page
        return {"page": "p", "page_bytes": 1, "data_gzip_bytes": 1, "views": [], "unit_views": []}

    monkeypatch.setattr(bx, "build", fake_build)
    assert bx.main(["--out", str(tmp_path / "o"), "--no-artifact-page"]) == 0
    assert seen == {"artifact_page": False}
    bx.main(["--out", str(tmp_path / "o")])
    assert seen == {"artifact_page": True}
