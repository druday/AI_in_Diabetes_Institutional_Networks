"""De-identification shared by every public copy: e-mail addresses, account IDs and names.

One implementation for the records (scripts/revision/l7_gold_record.py, l7_record_v3.py), the
supplement assembler and the release export, so that a text masked in one copy is masked the
same way in every other (l7a_anchor pairs the gold workbook and the unit table by exact
string, so the two must mask identically).

- E-mail addresses: one regex, the union of the L2 cleaning rule (units_v2.EMAIL: a space
  before the "@", "163. com", an apostrophe in the local part) and the supplement assembler's
  standard address regex. Each address becomes the same fixed token, "[e-mail address]": the
  mask is deterministic, needs no salt, and no hash of an address is ever published.
- Account IDs (claude.ai user IDs, "u_" and 20 or more characters) become "[account id]", or
  the role the scrub file gives that ID.
- Names: read from config/local/scrub_names.txt, which is git-ignored and never published, so
  no code names a person. One name per line, optionally followed by " -> " and the words that
  replace it (default "[name]"); "#" starts a comment. Longer names are applied first; an
  optional "Prof." before a name, and a role in brackets after it ("X (first author, ...)"),
  go with it. Without the file nothing is scrubbed and a warning is given; the release export
  calls require_scrub_names(), which stops instead.

The path can be changed with the environment variable AI_DIABETOLOGY_SCRUB_NAMES (the tests use
it with invented names).
"""

from __future__ import annotations

import os
import re
import warnings
from dataclasses import dataclass
from pathlib import Path

from ai_diabetology.units_v2 import EMAIL as UNITS_EMAIL

ROOT = Path(__file__).resolve().parents[2]
SCRUB_FILE = ROOT / "config/local/scrub_names.txt"
SCRUB_ENV = "AI_DIABETOLOGY_SCRUB_NAMES"

# The supplement assembler's address regex (scripts/revision/assemble_supplements.py, as
# written on 28 Nov 2026). Alone it misses the space-before-@ and "163. com" shapes.
STANDARD_EMAIL = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b"
# The L2 rule allows one space before the "@" and after the last dot. Its \s also matches a line
# break, harmless in one-line affiliation strings but not in a file: "@needs_data" above
# "@pytest.mark.parametrize" read as an address. Here the space stays on its line; on one line
# the rule is the L2 rule unchanged.
ONE_LINE_UNITS_EMAIL = UNITS_EMAIL.replace(r"\s?@", r"[ \t]?@").replace(r"\.\s(", r"\.[ \t](")
if ONE_LINE_UNITS_EMAIL.count("[ \\t]") != 2:  # pragma: no cover
    raise ImportError("units_v2.EMAIL changed: review src/ai_diabetology/deidentify.py")
EMAIL = re.compile(f"(?:{ONE_LINE_UNITS_EMAIL})|(?:{STANDARD_EMAIL})")
EMAIL_TOKEN = "[e-mail address]"

ACCOUNT = re.compile(r"\bu_[A-Za-z0-9_-]{20,}")
ACCOUNT_TOKEN = "[account id]"

NAME_TOKEN = "[name]"
# The roles under which the gold-standard raters appear (rater A is the first author).
RATER_ROLES = frozenset({"rater A", "rater B", "the first author"})

# Domains reserved for examples (RFC 2606, RFC 6761): an address on one of them is invented.
RESERVED_DOMAIN = re.compile(
    r"(?i)@\s?(?:[\w-]+\.)*(?:example\.\s?(?:org|com|net)|[\w-]+\.(?:test|invalid))\b"
)


# ----------------------------------------------------------------------------- e-mail


def find_emails(text: str) -> list[str]:
    """Every e-mail address in the text, in order."""
    return [m.group(0) for m in EMAIL.finditer(text or "")]


def mask_emails(text: str, token: str = EMAIL_TOKEN) -> tuple[str, int]:
    """The text with every e-mail address replaced by the token, and how many were."""
    return EMAIL.subn(token, "" if text is None else str(text))


def mask(text) -> str:
    """The text with every e-mail address masked."""
    return mask_emails(text)[0]


def is_reserved(address: str) -> bool:
    """True for an address on a domain reserved for examples."""
    return bool(RESERVED_DOMAIN.search(address))


# ----------------------------------------------------------------------------- account IDs


def scrub_account_ids(
    text: str, roles: dict[str, str] | None = None, token: str = ACCOUNT_TOKEN
) -> tuple[str, int]:
    """Account IDs replaced by the role given for each (roles) or by the token."""
    roles = roles or {}
    return ACCOUNT.subn(lambda m: roles.get(m.group(0), token), "" if text is None else text)


# ----------------------------------------------------------------------------- names


@dataclass(frozen=True)
class ScrubName:
    name: str
    role: str = NAME_TOKEN


def scrub_path() -> Path:
    env = os.environ.get(SCRUB_ENV)
    return Path(env) if env else SCRUB_FILE


def parse_scrub_names(text: str) -> list[ScrubName]:
    """The entries of a scrub file, longest name first."""
    out = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        name, _, role = line.partition("->")
        name, role = " ".join(name.split()), " ".join(role.split()) or NAME_TOKEN
        if name:
            out.append(ScrubName(name, role))
    return sorted(set(out), key=lambda e: (-len(e.name), e.name))


def load_scrub_names(path: Path | None = None, required: bool = False) -> list[ScrubName]:
    """The scrub file's entries. A missing or empty file warns and scrubs nothing, or, when
    required, stops."""
    path = path or scrub_path()
    entries = parse_scrub_names(path.read_text(encoding="utf-8")) if path.is_file() else []
    if not entries:
        msg = (
            f"No names to scrub: {path} is missing or empty. Names are not scrubbed. "
            "Create it (one name per line, optionally ' -> ' and a role) before any public copy."
        )
        if required:
            raise SystemExit(msg)
        warnings.warn(msg, stacklevel=2)
    return entries


def require_scrub_names(path: Path | None = None) -> list[ScrubName]:
    """The scrub file's entries; stops when there are none (the release export calls this)."""
    return load_scrub_names(path, required=True)


def _name_re(name: str) -> str:
    return r"\s+".join(re.escape(w) for w in name.split())


def _role_core(role: str) -> str:
    return re.sub(r"^(?:the|an?)\s+", "", role)


def name_rules(entries: list[ScrubName]) -> list[tuple[re.Pattern, str]]:
    """One replacement rule per entry, longest name first: an optional "Prof." before the
    name and a bracketed role after it ("(first author, 27 Nov)") are replaced with it."""
    rules = []
    for e in sorted(entries, key=lambda e: (-len(e.name), e.name)):
        prof = "" if re.match(r"(?i)prof\b", e.name) else r"(?:Prof\.?\s*)?"
        after = rf"(?:\s*\((?:the\s+)?{re.escape(_role_core(e.role))}[^)]*\))?"
        pat = rf"(?<![A-Za-z]){prof}{_name_re(e.name)}(?![a-z]){after}"
        rules.append((re.compile(pat), e.role))
    return rules


def names_regex(entries: list[ScrubName], roles: frozenset[str] | None = None) -> re.Pattern:
    """A regex that finds any of the names (any case, also inside an identifier such as
    "only_x_no"), or only those with one of the roles; with no names it matches nothing."""
    names = [e.name for e in entries if roles is None or e.role in roles]
    if not names:
        return re.compile(r"(?!x)x")
    alts = "|".join(_name_re(n) for n in sorted(set(names), key=lambda n: (-len(n), n)))
    return re.compile(rf"(?<![a-z])(?:{alts})(?![a-z])", re.I)


def scrub_names(text: str, entries: list[ScrubName]) -> tuple[str, int]:
    """The text with each name replaced by its role, and how many replacements were made."""
    text = "" if text is None else str(text)
    n = 0
    for pat, role in name_rules(entries):
        text, k = pat.subn(lambda _m, r=role: r, text)
        n += k
    return text, n


# ----------------------------------------------------------------------------- all at once


def deidentify(
    text: str, entries: list[ScrubName], account_roles: dict[str, str] | None = None
) -> tuple[str, dict[str, int]]:
    """E-mail addresses, account IDs and names replaced, with the count of each."""
    counts = {}
    text, counts["e-mail addresses"] = mask_emails(text)
    text, counts["account ids"] = scrub_account_ids(text, account_roles)
    text, counts["names"] = scrub_names(text, entries)
    return text, {k: v for k, v in counts.items() if v}


def scan(text: str, entries: list[ScrubName]) -> dict[str, int]:
    """What is left to de-identify in the text: e-mail addresses not on a reserved domain,
    account IDs and names."""
    found = {
        "e-mail addresses": sum(not is_reserved(a) for a in find_emails(text)),
        "account ids": len(ACCOUNT.findall(text or "")),
        "names": len(names_regex(entries).findall(text or "")),
    }
    return {k: v for k, v in found.items() if v}
