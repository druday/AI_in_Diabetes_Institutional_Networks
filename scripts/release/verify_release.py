"""make verify: check a clone of the public repository against its own checksums.

Checks, from the repository root:
  (a) every file listed in SHA256SUMS, and that every other file is listed: in a git work tree
      every tracked file and every untracked file git does not ignore; without git (the Zenodo
      archive of a release, GitHub's Download ZIP) every file on disk, except the paths the
      shipped .gitignore keeps out (the data-record parts restored at their paths, caches). A
      file added without a checksum fails (faults of 29 Nov 2026: such a file passed silently,
      and later still passed when left untracked or in a copy without .git);
  (b) the 166 output files of the final run against outputs_sha256 of
      outputs_v2/analysis_v2_1/institutions_validated/MANIFEST.json;
  (c) the inputs of the final run, the L10 label tables and the explorer build that ship
      unchanged, against the SHA-256 their manifests record (RELEASE_MANIFEST.json, inputs).
Then prints, from RELEASE_MANIFEST.json, the inputs that ship changed (de-identified copies, with
the original and the released SHA-256) and the inputs that are absent (with the original SHA-256
and where they can be checked: release v1.0.0, the ROR dump's DOI, the Zenodo data record, or
withheld). The input check of the run driver (a_run_v2_1.py) and the L10 hash check pass in full
only on the private originals; this script says which inputs make the difference.
A data-record archive saved as zenodo_data/<part> is checked against its SHA-256 too.

Usage:
    python scripts/release/verify_release.py [--root DIR] [--inputs-only]
Exits 1 if any check fails.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN = "outputs_v2/analysis_v2_1/institutions_validated"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tracked_files(root: Path) -> list[str] | None:
    """The files git tracks under root, or None when root is not a git work tree (or git is
    not installed)."""
    try:
        r = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True)
    except OSError:
        return None
    if r.returncode != 0:
        return None
    top = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True)
    if top.returncode != 0 or Path(top.stdout.strip()).resolve() != root.resolve():
        return None  # root lies inside some other work tree: its index is not this copy's
    return [p for p in r.stdout.decode("utf-8", "surrogateescape").split("\0") if p]


def untracked_files(root: Path) -> list[str]:
    """The untracked files git does not ignore (only called in root's own work tree)."""
    r = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--others", "--exclude-standard"],
                       capture_output=True)
    return [p for p in r.stdout.decode("utf-8", "surrogateescape").split("\0") if p]


def ignore_rules(root: Path) -> list[tuple[bool, bool, bool, str]]:
    """The patterns of root/.gitignore as (negated, anchored, directory only, pattern)."""
    p = root / ".gitignore"
    rules = []
    if not p.is_file():
        return rules
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.rstrip()
        if not line or line.startswith("#"):
            continue
        neg = line.startswith("!")
        line = line[1:] if neg else line
        dir_only = line.endswith("/")
        line = line.rstrip("/")
        anchored = line.startswith("/") or "/" in line
        rules.append((neg, anchored, dir_only, line.lstrip("/")))
    return rules


def _matches(rule: tuple[bool, bool, bool, str], rel: str, is_dir: bool) -> bool:
    _neg, anchored, dir_only, pat = rule
    if dir_only and not is_dir:
        return False
    target = rel if anchored else rel.rsplit("/", 1)[-1]
    pats = {pat, pat.replace("**/", ""), pat.replace("/**", "")}
    return any(fnmatch.fnmatchcase(target, x) for x in pats)


def ignored(rel: str, rules: list[tuple[bool, bool, bool, str]]) -> bool:
    """Whether .gitignore keeps the file out, as git reads it (enough for the shipped file): a
    path is out when its last matching pattern is not negated, and a file is out when one of its
    folders is."""
    parts = rel.split("/")
    for i in range(1, len(parts) + 1):
        sub, is_dir = "/".join(parts[:i]), i < len(parts)
        state = False
        for rule in rules:
            if _matches(rule, sub, is_dir):
                state = not rule[0]
        if state:
            return True
    return False


def disk_files(root: Path) -> list[str]:
    """Every file under root except .git/ and the paths root/.gitignore keeps out."""
    rules = ignore_rules(root)
    out = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or ".git" in p.relative_to(root).parts[:1]:
            continue
        rel = p.relative_to(root).as_posix()
        if not ignored(rel, rules):
            out.append(rel)
    return out


def check_sums(root: Path) -> list[str]:
    bad = []
    lines = (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    listed = set()
    for line in lines:
        sha, _, path = line.partition("  ")
        listed.add(path)
        p = root / path
        if not p.is_file():
            bad.append(f"missing: {path}")
        elif sha256(p) != sha:
            bad.append(f"differs: {path}")
    print(f"(a) SHA256SUMS: {len(lines) - len(bad)} of {len(lines)} files match")
    tracked = tracked_files(root)
    if tracked is None:
        unlisted = sorted(set(disk_files(root)) - listed - {"SHA256SUMS"})
        bad += [f"not in SHA256SUMS: {p}" for p in unlisted]
        print(f"    not a git work tree: files on disk not in SHA256SUMS (outside the paths "
              f".gitignore keeps out): {len(unlisted)}")
    else:
        unlisted = sorted(set(tracked) - listed - {"SHA256SUMS"})
        bad += [f"tracked but not in SHA256SUMS: {p}" for p in unlisted]
        print(f"    tracked files not in SHA256SUMS: {len(unlisted)}")
        others = sorted(set(untracked_files(root)) - listed - {"SHA256SUMS"})
        bad += [f"untracked and not in SHA256SUMS: {p}" for p in others]
        print(f"    untracked files (not ignored) not in SHA256SUMS: {len(others)}")
    return bad


def check_run_outputs(root: Path) -> list[str]:
    m = json.loads((root / RUN / "MANIFEST.json").read_text(encoding="utf-8"))
    outs = m["outputs_sha256"]
    bad = []
    for rel, sha in sorted(outs.items()):
        p = root / RUN / rel
        if not p.is_file():
            bad.append(f"missing run output: {RUN}/{rel}")
        elif sha256(p) != sha:
            bad.append(f"run output differs: {RUN}/{rel}")
    print(f"(b) final run outputs: {len(outs) - len(bad)} of {len(outs)} match its MANIFEST.json")
    return bad


def check_inputs(root: Path, rm: dict) -> list[str]:
    rows = rm["inputs"]
    unchanged = [r for r in rows if r["status"] == "unchanged"]
    bad = []
    for r in unchanged:
        p = root / r["path"]
        if not p.is_file():
            bad.append(f"missing input: {r['path']}")
        elif sha256(p) != r["sha256"]:
            bad.append(f"input differs: {r['path']}")
    print(f"(c) inputs shipped unchanged: {len(unchanged) - len(bad)} of {len(unchanged)} match")
    changed = [r for r in rows if r["status"] == "changed"]
    absent = [r for r in rows if r["status"] == "absent"]
    print(f"\nExpected changed ({len(changed)}): de-identified copies; the manifests hash the "
          "originals")
    for r in changed:
        print(f"  {r['path']}\n    original {r['sha256']}\n    released "
              f"{r['released_sha256']}  ({r['why']})")
    naming = rm.get("manifests_naming_changed_files", {})
    if naming:
        print("\nManifests that hash the originals of changed files (they match only the private "
              "originals):")
        for changed, ms in sorted(naming.items()):
            print(f"  {changed}: {', '.join(ms)}")
    print(f"\nExpected absent ({len(absent)}):")
    restored = 0
    for r in absent:
        p = root / r["path"]
        if p.is_file():
            ok = sha256(p) == r["sha256"]
            restored += ok
            if not ok:
                bad.append(f"restored input differs: {r['path']}")
            state = "present, matches" if ok else "present, DIFFERS"
        else:
            state = "absent"
        print(f"  {r['path']}  [{state}]\n    original {r['sha256']}\n    {r['check_at']}")
    if restored:
        print(f"  ({restored} restored and matching)")
    return bad


def check_zenodo_parts(root: Path, rm: dict) -> list[str]:
    parts = rm.get("zenodo_data_parts", [])
    if not parts:
        return []
    bad = []
    print(f"\nZenodo data record ({len(parts)} parts):")
    for part in parts:
        p = root / "zenodo_data" / part["part"]
        if p.is_file():
            ok = sha256(p) == part["sha256"]
            if not ok:
                bad.append(f"Zenodo part differs: {part['part']}")
            print(f"  {part['part']}  {'matches' if ok else 'DIFFERS'}")
        else:
            print(f"  {part['part']}  not downloaded  {part['sha256']}")
    return bad


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--inputs-only", action="store_true")
    args = ap.parse_args(argv)
    root = args.root
    rm = json.loads((root / "RELEASE_MANIFEST.json").read_text(encoding="utf-8"))
    bad: list[str] = []
    if not args.inputs_only:
        bad += check_sums(root)
        bad += check_run_outputs(root)
    bad += check_inputs(root, rm)
    if not args.inputs_only:
        bad += check_zenodo_parts(root, rm)
    if bad:
        print("\nFAILED:\n  " + "\n  ".join(bad[:50]) + (f"\n  ... {len(bad) - 50} more"
                                                         if len(bad) > 50 else ""))
        return 1
    print("\nOK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
