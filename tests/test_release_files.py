"""Pins and make targets of the release (repository plan, 28 Nov 2026).

Faults: pydantic was pinned to 2.10.3 while the project's Python ran 2.11.7, and the packages
the revision imports (scipy, scikit-learn, numba, python-docx, openpyxl, lxml) were not pinned
at all; 'make run' asked for the dynamic period mode while the submitted run recorded fixed;
the Makefile still held the api and web targets of a dropped front end.
"""

import json
import re
import tomllib
from importlib import metadata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
V1_RUN = ROOT / "outputs/runs/20260522T231418Z/run_manifest.json"


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirements() -> dict[str, str]:
    pins = {}
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            name, sep, version = line.partition("==")
            assert sep, f"not pinned: {line}"
            pins[norm(name)] = version
    return pins


def pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]


def test_requirements_and_pyproject_pin_the_same_versions():
    deps = {}
    for d in pyproject()["dependencies"]:
        name, sep, version = d.partition("==")
        assert sep, f"not pinned: {d}"
        deps[norm(name)] = version
    assert deps == requirements()


def test_every_package_the_code_needs_is_pinned_and_dropped_ones_are_not():
    pins = requirements()
    needed = {
        "pydantic": "2.11.7",
        "tqdm": "4.66.5",
        "scipy": "1.16.1",
        "scikit-learn": "1.7.1",
        "numba": "0.62.1",
        "python-docx": "1.2.0",
        "openpyxl": "3.1.5",
        "lxml": "5.4.0",
        "pyyaml": "6.0.2",
        "httpx": "0.28.1",
        "biopython": "1.85",
        "python-dateutil": "2.9.0.post0",
        "numpy": "2.3.5",
        "pandas": "2.2.3",
        "networkx": "3.5",
        "pyarrow": "21.0.0",
        "matplotlib": "3.10.5",
    }
    assert {k: pins.get(k) for k in needed} == needed
    assert not {"fastapi", "uvicorn", "country-converter", "pyvis"} & set(pins)
    extras = pyproject()["optional-dependencies"]
    assert extras["submitted"] == ["pyvis==0.3.2"]
    assert "ruff==0.15.5" in extras["dev"]
    assert "ruff==0.15.5" in (ROOT / "requirements-dev.txt").read_text().split()


def test_the_installed_versions_are_the_pinned_ones():
    wrong = {}
    for name, version in requirements().items():
        try:
            have = metadata.version(name)
        except metadata.PackageNotFoundError:
            continue
        if have != version:
            wrong[name] = (version, have)
    assert wrong == {}, "pinned vs installed: " + json.dumps(wrong)


def makefile_targets() -> dict[str, str]:
    text = (ROOT / "Makefile").read_text().replace("\\\n", " ")
    targets, current = {}, None
    for line in text.splitlines():
        m = re.match(r"^([A-Za-z][\w-]*):(?!=)", line)
        if m:
            current = m.group(1)
            targets[current] = ""
        elif current and line.startswith("\t"):
            targets[current] += line.strip() + "\n"
    return targets


def test_the_makefile_has_the_release_targets_and_not_the_dropped_ones():
    targets = makefile_targets()
    for t in ("figures", "si-tables", "explorer", "fetch-data", "verify", "verify-inputs",
              "test", "supplements", "run"):
        assert t in targets, t
    assert "api" not in targets and "web" not in targets
    assert "-m pytest" in targets["test"]
    assert "--no-artifact-page" in targets["explorer"]
    text = (ROOT / "Makefile").read_text()
    assert re.search(r"# ONLINE[^\n]*\n(?:#[^\n]*\n)*fetch-data:", text)


def test_make_run_uses_the_period_mode_the_submitted_run_recorded():
    run = makefile_targets()["run"]
    mode = re.search(r"--period-mode (\w+)", run).group(1)
    assert mode == "fixed"
    if not V1_RUN.exists():
        pytest.skip("the submitted run manifest is not on this machine")
    assert json.loads(V1_RUN.read_text())["period_mode_override"] == mode
