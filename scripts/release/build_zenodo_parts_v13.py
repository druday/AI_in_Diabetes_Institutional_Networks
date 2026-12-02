"""The parts of the Zenodo data record for manuscript version 13: layered on build_zenodo_parts.py.

build_zenodo_parts.py (29 Nov 2026) builds the parts as they stood for manuscript version 7. This
script imports it, never edits it, and changes only what version 13 changes (Uday's decisions of
1 Dec 2026):

- the GraphML part is taken from manuscript_v13/network_explorer/graphml/ (the 24 institution
  views and the 6 standardized-unit views of the v13 explorer);
- four parts are left out: the version 2.0 whole-frame labeling run (model_runs_v2_0_full; the
  paper does not report it; the smoke test and pilot under version 2.0, which the Methods name,
  stay), the superseded revision records (superseded_records) and analysis stages
  (superseded_interim_and_preview), and the ROR data dump, which ROR publishes itself
  (doi:10.5281/zenodo.24378467, cited by the paper);
- the README names the record's DOI, reserved on 1 Dec 2026 (10.5281/zenodo.24736183), and says
  where to get the ROR dump; the authors are read from scripts/release/templates_v13/.

write_index of build_zenodo_parts.py names the dump as a part and the DOI as pending in its
body; retarget() recompiles it with those sentences replaced, and stops if a text it replaces is
not found exactly once.

Writes release/v13/zenodo_data/ (the 29 Nov folder is kept for comparison). Usage:
    python scripts/release/build_zenodo_parts_v13.py [--out DIR] [--only PART ...]
"""

from __future__ import annotations

import argparse
import inspect
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_zenodo_parts as bz  # noqa: E402
import export_public as ex  # noqa: E402

OUT = ROOT / "release/v13/zenodo_data"
MS = "manuscript_v13"
DATA_DOI = "10.5281/zenodo.24736183"
ROR_DUMP_DOI = "10.5281/zenodo.24378467"
CUT = {
    "model_runs_v2_0_full.tar.gz": "the version 2.0 whole-frame labeling run, not reported",
    "superseded_records.tar.gz": "superseded revision records",
    "superseded_interim_and_preview.tar.gz": "superseded analysis stages",
    "v2.16-2026-11-19-ror-data.zip": f"published by ROR (doi:{ROR_DUMP_DOI})",
}
_PARTS_V7 = bz.parts


def parts(root: Path = ROOT) -> list[bz.Part]:
    """build_zenodo_parts.parts() without the four cut parts, with the v13 GraphML files."""
    out = []
    names = set()
    for p in _PARTS_V7(root):
        names.add(p.name)
        if p.name in CUT:
            continue
        if p.name == "graphml.tar.gz":
            p = bz.Part(
                p.name,
                "GraphML files of the networks of each period: 24 institution views (five "
                "periods and 2016–2025, all publications and by funding category) and 6 "
                "standardized-unit views, with MANIFEST.json",
                [f"{MS}/network_explorer/graphml"],
            )
        out.append(p)
    missing = set(CUT) - names
    if missing:
        raise SystemExit(f"cut parts that build_zenodo_parts no longer defines: {sorted(missing)}")
    return out


def retarget(name: str, pairs: list[tuple[str, str]]) -> None:
    src = textwrap.dedent(inspect.getsource(getattr(bz, name)))
    for old, new in pairs:
        n = src.count(old)
        if n != 1:
            raise SystemExit(f"build_zenodo_parts.{name}: {old!r} found {n} times, not once")
        src = src.replace(old, new)
    exec(compile(src, f"<build_zenodo_parts.{name}, v13>", "exec"), bz.__dict__)  # noqa: S102


def configure() -> None:
    """Point build_zenodo_parts at version 13 (parts, output folder, README, templates)."""
    bz.parts = parts
    bz.OUT = OUT
    ex.TEMPLATES = ROOT / "scripts/release/templates_v13"
    bz.CC0_SCOPE = (
        "ROR's and OpenAlex's responses are CC0 1.0, as their publishers released "
        "them; the authors' requests archived with them are also released under CC0 "
        "1.0"
    )
    retarget(
        "write_index",
        [
            (
                'It holds the large archives of the revised analysis, and the superseded and "\n'
                '        "intermediate files kept out of git, that go with the code repository ',
                'It holds the large archives of the revised analysis that go with the code "\n'
                '        "repository ',
            ),
            (
                "The ROR data dump is published as ROR released it; place it at ",
                "The ROR data dump v2.16 is not included; download it from ROR "
                f"(doi:{ROR_DUMP_DOI}) "
                "and place it at ",
            ),
            (
                '"(DOI pending). The code is cited as release "',
                f'"doi:{DATA_DOI}. The code is cited as release "',
            ),
        ],
    )


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--only", nargs="*", default=None)
    args = ap.parse_args(argv)
    configure()
    bz.main(["--out", str(args.out), *(["--only", *args.only] if args.only else [])])


if __name__ == "__main__":
    main()
