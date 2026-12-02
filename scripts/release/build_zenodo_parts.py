"""The parts of the Zenodo data record of the revision (repository plan, "Zenodo only").

Each part is one deterministic tar.gz (members sorted, at their project paths, so that extracting
a part at the repository root restores them; fixed times and owners; gzip time 0), except the ROR
data dump, which is published as ROR released it. Into release/zenodo_data/ (git-ignored):

    <part>.tar.gz, v2.16-2026-11-19-ror-data.zip
    parts.json   per part: what it holds, its license, its members with the source and released
                 SHA-256 of each member that differs and why
    README.md    one section per part (contents, license, SHA-256)
    SHA256SUMS

Every member is de-identified as the repository copies are (scripts/release/export_public.py):
e-mail addresses masked with the union rule of src/ai_diabetology/deidentify.py (obfuscated
shapes such as "{at}" included) in every text, JSON, CSV, GraphML and shell member (line by
line), every Parquet member (string, list and struct columns), every Excel member and the text
members of every zip; absolute project paths replaced by "<project-root>"; and in the OpenAlex
archive the API's usage notice (body.meta.notice, text addressed to automated clients) removed
from each response. Then every member is scanned like a repository file; any hit stops the run.
"bytes_uncompressed" in parts.json and README.md is the sum of the members as released.

Usage:
    python scripts/release/build_zenodo_parts.py [--out DIR] [--only PART ...]
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import shutil
import sys
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_public as ex  # noqa: E402

OUT = ROOT / "release/zenodo_data"
MTIME = 1795824000  # 2026-11-28 00:00 UTC
CC0 = "CC0 1.0 (third-party data released under CC0)"
CCBY = "CC BY 4.0"
DUMP = "data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip"
LARGE = 64 * 1024 * 1024  # members larger than this are transformed through a temporary file
# text members beyond export_public.TEXT_SUFFIXES, masked line by line like them
TEXT_MEMBERS = {".sh", ".graphml", ".xml"}


@dataclass
class Part:
    name: str
    title: str
    paths: list[str]  # files or folders, project-relative
    license: str = CCBY
    glob: str = "*"
    as_is: bool = False  # published unchanged, not as a tar.gz (the ROR dump)


def parts(root: Path = ROOT) -> list[Part]:
    p = [
        Part("v2.16-2026-11-19-ror-data.zip",
             "ROR data dump v2.16 (19 Nov 2026), as published by ROR "
             "(doi:10.5281/zenodo.24378467); restores data/labels_v2/ror/dump/", [DUMP], CC0,
             as_is=True),
        Part("ror_archive.tar.gz",
             "Every ROR affiliation-matching request and response (pilot, pass-2 pilot and the "
             "full run)",
             ["data/labels_v2/ror/archive_all.jsonl", "data/labels_v2/ror/archive_pilot.jsonl",
              "data/labels_v2/ror/archive_pass2_pilot.jsonl"], CC0),
        Part("ror_matches_and_local_route.tar.gz",
             "ROR match tables (full run and pilots) and the local route's readings, settlements "
             "and merges (local_v2_1/)",
             ["data/labels_v2/ror/matches_all.parquet", "data/labels_v2/ror/matches_pilot.parquet",
              "data/labels_v2/ror/matches_pass2_pilot.parquet",
              "data/labels_v2/ror/pass2_details_pilot.parquet",
              "data/labels_v2/ror/pilot_draw.parquet", "data/labels_v2/ror/pilot_units.txt",
              "data/labels_v2/ror/unmatched_after_pass2_pilot.txt",
              "data/labels_v2/ror/local_v2_1"]),
        Part("openalex_archive.tar.gz",
             "The OpenAlex works responses read by the cross-check and by s12 (e-mail addresses "
             "masked; the API's usage notice removed from each response)",
             ["data/labels_v2/openalex/archive.jsonl"], CC0),
    ]
    for base, tag in (("data/labels_v2/runs_v2_1", "v2_1"), ("data/labels_v2/runs", "v2_0")):
        for d in sorted(x.name for x in (root / base).iterdir() if x.is_dir()):
            p.append(Part(f"model_runs_{tag}_{d}.tar.gz",
                          f"Model run '{d}' under labeling protocol {tag.replace('_', '.')}: "
                          "both labeling passes, the adjudication, inputs, outputs and manifest",
                          [f"{base}/{d}"]))
    p += [
        Part("graphml.tar.gz",
             "GraphML files of the 24 institution views and 6 unit views of the network explorer, "
             "with MANIFEST.json", ["manuscript_v7/network_explorer/graphml"]),
        Part("l3_openalex_parquet.tar.gz",
             "Parquet tables of the OpenAlex cross-check (fetch, parse, compare_final)",
             ["outputs_v2/l3_openalex"], glob="*.parquet"),
        Part("countries_text_only.tar.gz",
             "Country labels read from the affiliation text alone (before the registry fallback)",
             ["data/labels_v2/countries_v2_1/unit_country_text_only.parquet"]),
        Part("superseded_records.tar.gz",
             "Superseded revision records: versions 1-3, the zip packages of versions 1-4 and "
             "their claude.ai artifact copies",
             ["outputs_v2/l7_gold/record_v1", "outputs_v2/l7_gold/record_v2",
              "outputs_v2/l7_gold/record_v3"]
             + [f"outputs_v2/l7_gold/record_v{i}.zip" for i in (1, 2, 3, 4)]
             + [f"outputs_v2/l7_gold/record_v{i}_artifact.html" for i in (1, 2, 3, 4)]),
        Part("superseded_interim_and_preview.tar.gz",
             "Superseded analysis stages: the interim run and the D8 preview (previews are not "
             "findings)",
             ["outputs_v2/analysis_v2_1/interim", "outputs_v2/analysis_v2_1/preview_d8"]),
    ]
    return p


def members(part: Part, root: Path = ROOT) -> list[Path]:
    import fnmatch

    out = []
    for rel in part.paths:
        why = ex.refused(rel)
        if why:
            raise SystemExit(f"refused: {rel} ({why})")
        p = root / rel
        if not p.exists():
            raise SystemExit(f"missing: {rel}")
        if p.is_file():
            out.append(p)
            continue
        for f in sorted(p.rglob("*")):
            if not f.is_file() or f.name == ".DS_Store" or f.name.startswith("~$"):
                continue
            if f.name.endswith("by-others") and f.stat().st_size == 0:
                continue
            if fnmatch.fnmatchcase(f.name, part.glob):
                out.append(f)
    return sorted(set(out))


# ----------------------------------------------------------------------------- transforms


def _json_style(line: str):
    """The json.dumps settings that reproduce a line exactly, if any."""
    return ex.json_style(line)


def _strip_notice(line: str, style: dict) -> tuple[str, int]:
    if '"notice"' not in line:
        return line, 0
    obj = json.loads(line)
    meta = (obj.get("body") or {}).get("meta") if isinstance(obj.get("body"), dict) else None
    if isinstance(meta, dict) and "notice" in meta:
        del meta["notice"]
        return json.dumps(obj, **style), 1
    return line, 0


def transform_lines(src: Path, dst, openalex: bool) -> dict[str, int]:
    """A text file transformed line by line into the open binary file dst. The lines of a
    .jsonl file are masked value by value (export_public.mask_json_doc), so that each still
    parses (fault of 29 Nov 2026: masking the raw text left a lone backslash before the mask
    token on 2 lines of the OpenAlex archive); the build stops if a masked line does not."""
    counts = {"e-mail addresses masked": 0, "notices removed": 0, "paths replaced": 0}
    style = None
    base = str(ROOT).rstrip("/")
    jsonl = src.suffix.lower() == ".jsonl"
    rel = src.name
    with src.open("r", encoding="utf-8", errors="surrogateescape", newline="") as f:
        for i, line in enumerate(f):
            end = "\n" if line.endswith("\n") else ""
            body = line[: -1] if end else line
            if openalex and body.strip():
                style = style or _json_style(body)
                body, k = _strip_notice(body, style)
                counts["notices removed"] += k
            if ex.de.may_hold_email(body):
                if jsonl:
                    body, k = ex.mask_json_doc(body, False, f"{rel}, line {i + 1}")
                else:
                    body, k = ex.de.mask_emails(body)
                counts["e-mail addresses masked"] += k
            if base in body:
                counts["paths replaced"] += body.count(base)
                body = body.replace(base, ex.PROJECT_ROOT_TOKEN)
            dst.write((body + end).encode("utf-8", errors="surrogateescape"))
    return {k: v for k, v in counts.items() if v}


def transform_json(src: Path, staged: Path, rel: str) -> dict[str, int]:
    """A .json member masked as one document, value by value (export_public.mask_json_text),
    with the project paths replaced; the build stops if the masked copy does not parse."""
    text = src.read_text(encoding="utf-8", errors="surrogateescape")
    counts = {}
    new, k = ex.mask_json_text(text, False, jsonl=False, where=rel)
    if k:
        counts["e-mail addresses masked"] = k
    base = str(ROOT).rstrip("/")
    if base in new:
        counts["paths replaced"] = new.count(base)
        new = new.replace(base, ex.PROJECT_ROOT_TOKEN)
    staged.write_bytes(new.encode("utf-8", errors="surrogateescape"))
    return counts


def transform_zip(data: bytes) -> tuple[bytes, dict[str, int]]:
    """A zip with its text members masked and its project paths replaced."""
    n_mail = n_path = 0
    out = io.BytesIO()
    base = str(ROOT).rstrip("/")
    with zipfile_open(data) as zin, zipfile_new(out) as zout:
        for info in zin.infolist():
            body = zin.read(info.filename)
            suffix = Path(info.filename).suffix.lower()
            if suffix in ex.TEXT_SUFFIXES:
                text = body.decode("utf-8", errors="surrogateescape")
                text, k = ex.mask_copy(text, suffix, False, info.filename)
                n_mail += k
                n_path += text.count(base)
                text = text.replace(base, ex.PROJECT_ROOT_TOKEN)
                body = text.encode("utf-8", errors="surrogateescape")
            zout.writestr(info, body, compress_type=info.compress_type)
    counts = {"e-mail addresses masked": n_mail, "paths replaced": n_path}
    counts = {k: v for k, v in counts.items() if v}
    return (out.getvalue() if counts else data), counts


def zipfile_open(data: bytes):
    import zipfile

    return zipfile.ZipFile(io.BytesIO(data))


def zipfile_new(buf):
    import zipfile

    return zipfile.ZipFile(buf, "w")


def scan_member(path: Path, rel: str) -> dict[str, int]:
    """The repository scan on one member; a large text file is scanned in chunks of lines."""
    if path.stat().st_size <= LARGE or path.suffix.lower() not in (".jsonl", ".json", ".txt",
                                                                    ".csv"):
        found = ex.scan_file(path, rel)
        found.pop("over 50 MB", None)  # the size limit is the repository's, not Zenodo's
        return found
    found: dict[str, int] = {}
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        while True:
            chunk = f.readlines(16 * 1024 * 1024)
            if not chunk:
                break
            for k, v in ex.scan_text("".join(chunk), rel).items():
                found[k] = found.get(k, 0) + v
    return found


def build_part(part: Part, out: Path, root: Path = ROOT) -> dict:
    files = members(part, root)
    # bytes_uncompressed: the sum of the members as released (a masked member is shorter than
    # its source; fault of 29 Nov 2026: the sources were summed)
    record = {"title": part.title, "license": part.license, "paths": part.paths,
              "members": len(files), "bytes_uncompressed": 0, "changed_members": []}
    if part.as_is:
        (src,) = files
        problems = ex.scan_file(src, src.relative_to(root).as_posix())
        if problems:
            raise SystemExit(f"{src}: {problems}")
        (out / part.name).unlink(missing_ok=True)
        shutil.copyfile(src, out / part.name)
        (out / part.name).chmod(0o644)
        record["bytes_uncompressed"] = (out / part.name).stat().st_size
        return record
    tmpdir = Path(tempfile.mkdtemp(prefix="zenodo_", dir=out))
    target = out / part.name
    try:
        with target.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw,
                                                     compresslevel=6, mtime=0) as gz, \
                tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for f in files:
                rel = f.relative_to(root).as_posix()
                suffix = f.suffix.lower()
                why: dict[str, int] = {}
                staged = tmpdir / f"member{suffix}"
                if suffix in (".parquet", ".xlsx", ".docx"):
                    data, reason = ex.transform(f, "mask", {}, root)
                    staged.write_bytes(data)
                    if reason:
                        why = {reason: 0}
                elif suffix == ".zip":
                    data, why = transform_zip(f.read_bytes())
                    staged.write_bytes(data)
                elif suffix == ".json" and f.stat().st_size <= LARGE:
                    why = transform_json(f, staged, rel)
                elif suffix in ex.TEXT_SUFFIXES or suffix in TEXT_MEMBERS:
                    with staged.open("wb") as dst:
                        why = transform_lines(f, dst, openalex=rel.startswith(
                            "data/labels_v2/openalex/"))
                else:
                    shutil.copyfile(f, staged)
                problems = scan_member(staged, rel)
                if problems:
                    raise SystemExit(f"{rel}: {problems}")
                info = tarfile.TarInfo(rel)
                info.size = staged.stat().st_size
                record["bytes_uncompressed"] += info.size
                info.mtime = MTIME
                info.mode = 0o644
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                with staged.open("rb") as fh:
                    tar.addfile(info, fh)
                if why:
                    record["changed_members"].append({
                        "path": rel, "source_sha256": ex.sha256_file(f),
                        "released_sha256": ex.sha256_file(staged),
                        "why": "; ".join(f"{v} {k}" if v else k for k, v in why.items()),
                    })
                staged.unlink()
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return record


PAPER_TITLE = ("Temporal Institutional Network Analysis of the Global Evolution of Artificial "
               "Intelligence Research in Diabetes")
STATUS = "in revision at npj Digital Medicine"
CC0_SCOPE = ("ROR's data (the dump and the API's responses) and OpenAlex's responses are CC0 1.0, "
             "as their publishers released them; the authors' requests archived with them are "
             "also released under CC0 1.0")


def authors() -> tuple[str, str]:
    """The paper's authors as a byline and in citation form, read from the release's
    CITATION.cff template (so that the names are written in one place)."""
    import yaml

    src = ex.TEMPLATES / "CITATION.cff"
    src = src if src.is_file() else ROOT / "CITATION.cff"  # a public copy has no templates/
    text = src.read_text(encoding="utf-8").replace("{{RELEASE_DATE}}", "2026-01-01")
    cff = yaml.safe_load(text)
    people = [(a["given-names"], a["family-names"]) for a in cff["authors"]]
    byline = ", ".join(f"{g} {f}" for g, f in people)
    cite = ", ".join(f"{f} {''.join(w[0] for w in g.replace('.', ' ').split())}"
                     for g, f in people)
    return byline, cite


def write_index(out: Path, meta: dict[str, dict]) -> None:
    """README.md, SHA256SUMS. Faults (29 Nov 2026): the README called the record 'the archives
    too large for the code repository', although several parts are small and were kept out of git
    by choice, and it gave no title, authors, citation or license texts, although the data record
    is cited on its own."""
    names = sorted(meta)
    sums = {n: ex.sha256_file(out / n) for n in names}
    byline, cite = authors()
    lines = [
        "# Zenodo data record: AI in Diabetes Institutional Networks (release v2.0.0)",
        "",
        f"The data record of the paper *{PAPER_TITLE}*, by {byline} ({STATUS}; article DOI "
        "pending).",
        "",
        "It holds the large archives of the revised analysis, and the superseded and "
        "intermediate files kept out of git, that go with the code repository "
        f"({ex.REPOSITORY_URL}, release {ex.RELEASE_TAG}). Each `.tar.gz` holds its files at "
        "their paths in the repository: extract it at the repository root (`tar -xzf <part>`) "
        "to restore them. The ROR data dump is published as ROR released it; place it at "
        f"`{DUMP}`. Every part is listed in the table below.",
        "",
        "How to cite: cite the paper and this data record. Until the article is published: "
        f"{cite}. {PAPER_TITLE}: data record, release {ex.RELEASE_TAG}. 2026. Zenodo "
        "(DOI pending). The code is cited as release "
        f"{ex.RELEASE_TAG} of {ex.REPOSITORY_URL}.",
        "",
        "De-identification, as in the repository: e-mail addresses are replaced by "
        "\"[e-mail address]\" (the union rule of `src/ai_diabetology/deidentify.py`), absolute "
        "project paths by \"<project-root>\", and the OpenAlex responses lose the API's usage "
        "notice. `parts.json` lists every member that differs from its source, with both "
        "SHA-256 values.",
        "",
        "Licenses: CC BY 4.0 (the repository's `LICENSE-DATA`, "
        f"{ex.REPOSITORY_URL}/blob/main/LICENSE-DATA; legal code "
        "https://creativecommons.org/licenses/by/4.0/legalcode), except the ROR and OpenAlex "
        f"archives: {CC0_SCOPE} (legal code "
        "https://creativecommons.org/publicdomain/zero/1.0/legalcode). The tables derived from "
        "them, the ROR match tables and the OpenAlex parquet tables, are CC BY 4.0.",
        "",
        "| Part | Contents | License | Files | Bytes (uncompressed) | SHA-256 |",
        "| --- | --- | --- | ---: | ---: | --- |",
    ]
    for n in names:
        m = meta[n]
        lines.append(f"| `{n}` | {m['title']} | {m['license']} | {m['members']:,} | "
                     f"{m['bytes_uncompressed']:,} | `{sums[n]}` |")
    lines += ["", "Check after download: `shasum -a 256 -c SHA256SUMS`.", ""]
    (out / "README.md").write_text("\n".join(lines), encoding="utf-8")
    sums["parts.json"] = ex.sha256_file(out / "parts.json")
    (out / "SHA256SUMS").write_text("".join(f"{sums[n]}  {n}\n" for n in sorted(sums)))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--only", nargs="*", default=None, help="build only these parts")
    args = ap.parse_args(argv)
    ex.de.require_scrub_names()
    args.out.mkdir(parents=True, exist_ok=True)
    meta_path = args.out / "parts.json"
    meta = json.loads(meta_path.read_text()) if meta_path.is_file() else {}
    all_parts = parts()
    known = {p.name for p in all_parts}
    meta = {k: v for k, v in meta.items() if k in known}
    for part in all_parts:
        if args.only is not None and part.name not in args.only:
            continue
        print(f"building {part.name}", flush=True)
        meta[part.name] = build_part(part, args.out)
    meta_path.write_text(json.dumps(meta, indent=1) + "\n")
    write_index(args.out, {k: v for k, v in meta.items() if (args.out / k).is_file()})
    total = sum((args.out / k).stat().st_size for k in meta if (args.out / k).is_file())
    print(json.dumps({"out": str(args.out), "parts": len(meta), "bytes": total}, indent=1))


if __name__ == "__main__":
    main()
