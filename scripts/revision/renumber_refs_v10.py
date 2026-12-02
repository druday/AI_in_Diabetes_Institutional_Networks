"""Renumber the v10 main-text references in order of first citation and write them in Nature style.

npj Digital Medicine uses Nature reference style (first author's decision of 29 Nov 2026):
citations numbered in order of first appearance through the text, the Methods, the availability
statements and the table and figure legends; up to five authors, otherwise the first author
followed by "et al."; journal abbreviated and italic, volume bold, pages, year in parentheses;
datasets and preprints in Nature's form. The Markdown keeps citations as "(n)" before the
punctuation (the manuscript builder sets them as superscripts).

The assembled order is the order of the built manuscript: manuscript_v10/main_text.md up to
"## Methods", then manuscript_v10/methods_main.md, then the rest of main_text.md (availability
statements, end matter, display-item legends). The reference list itself, HTML comments and
the title page are not read for citations.

A citation is a parenthetical of reference numbers, ranges and placeholders, after a space or at
the start of a line: "(4–6,18)", "(R:10.1126/science.1106340)", "(R:DOI:10...)",
"(R:PMID:15860629)", or a mix "(4–6,R:10.3390/ijerph17061982)". A purely numeric parenthetical
is read as the manuscript builder (scripts/revision/build_manuscript_docx.py, class Citer) reads
it: a count when it has thousands separators, when a number has no reference, when a count
stands earlier in the same sentence, when it follows a bold label, or when one number follows a
plural noun of the things the paper counts ("preprints (76)").

Items: manuscript_v10/references.json (number -> uri, CSL itemData, text) and
manuscript_v10/references_added.json (Zotero items added for v10, each with its CSL itemData;
"replaces" names the item a reference cited before, which the new item supersedes). A
placeholder is resolved by DOI or PMID among these items.

Usage (project Python):
  renumber_refs_v10.py            report what would change (dry run)
  renumber_refs_v10.py --dir manuscript_v11 [--write | --check]
                                  the same for another manuscript folder (default
                                  manuscript_v10); the folder holds main_text.md,
                                  methods_main.md, references.json and references_added.json
  renumber_refs_v10.py --write    rewrite main_text.md, methods_main.md and references.json
  renumber_refs_v10.py --check    fail unless every citation has a reference, every reference
                                  is cited, the numbers follow first citation, the list and
                                  references.json agree, no placeholder is left, every journal
                                  item carries Nature's abbreviation (container-title-short and
                                  journalAbbreviation, which the Zotero fields embed) and the
                                  list uses one apostrophe form
Afterwards re-run scripts/revision/build_si_tables_v10.py --splice so references_si.json
carries the new main-text numbers.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
V10 = ROOT / "manuscript_v10"
MAIN = V10 / "main_text.md"
METHODS = V10 / "methods_main.md"
REFS = V10 / "references.json"
ADDED = V10 / "references_added.json"


def paths(folder: Path) -> tuple[Path, Path, Path, Path]:
    """main_text.md, methods_main.md, references.json and references_added.json of a folder."""
    folder = folder if folder.is_absolute() else ROOT / folder
    names = ("main_text.md", "methods_main.md", "references.json", "references_added.json")
    return tuple(folder / n for n in names)  # type: ignore[return-value]


def version_label(folder: Path) -> str:
    """'manuscript_v11' -> 'v11' (the label in the reference-list comment)."""
    m = re.search(r"_(v\d+)$", folder.name)
    return m.group(1) if m else folder.name


NATURE_STYLE = "http://www.zotero.org/styles/nature"
USER_LIBRARY = "http://zotero.org/users/14907646"
MAX_REFERENCES = 60  # npj Digital Medicine: about 60 references
MAX_AUTHORS = 5  # Nature: up to five authors, otherwise the first author et al.

# Nature's journal abbreviations (ISO 4, with full stops; "Proc. Natl Acad. Sci. USA" as Nature
# writes it), keyed by the container title of the Zotero items
JOURNAL_ABBREVIATIONS = {
    "Lancet": "Lancet",
    "JAMA": "JAMA",
    "Nature": "Nature",
    "Science": "Science",
    "Bioinformatics": "Bioinformatics",
    "Nature Medicine": "Nat. Med.",
    "Nature Communications": "Nat. Commun.",
    "Scientific Reports": "Sci. Rep.",
    "Frontiers in Endocrinology": "Front. Endocrinol.",
    "Frontiers in Artificial Intelligence": "Front. Artif. Intell.",
    "Frontiers in Digital Health": "Front. Digit. Health",
    "Proceedings of the National Academy of Sciences": "Proc. Natl Acad. Sci. USA",
    "Proceedings of the National Academy of Sciences of the United States of America": (
        "Proc. Natl Acad. Sci. USA"
    ),
    "Journal of Informetrics": "J. Informetr.",
    "Administrative Science Quarterly": "Adm. Sci. Q.",
    "The journal of research administration": "J. Res. Adm.",
    "International Journal of Medical Informatics": "Int. J. Med. Inform.",
    "Quantitative Science Studies": "Quant. Sci. Stud.",
    "JMIR diabetes": "JMIR Diabetes",
    "The Lancet. Diabetes & Endocrinology": "Lancet Diabetes Endocrinol.",
    "Clinical & Experimental Ophthalmology": "Clin. Exp. Ophthalmol.",
    "Survey Methodology": "Surv. Methodol.",
    "Journal of the American Statistical Association": "J. Am. Stat. Assoc.",
    "Educational and Psychological Measurement": "Educ. Psychol. Meas.",
    "British Journal of Mathematical and Statistical Psychology": "Br. J. Math. Stat. Psychol.",
    "Computing in Science & Engineering": "Comput. Sci. Eng.",
    "Research Policy": "Res. Policy",
    "Journal of the Association for Information Science and Technology": (
        "J. Assoc. Inf. Sci. Technol."
    ),
    "Journal of the American Society for Information Science and Technology": (
        "J. Am. Soc. Inf. Sci. Technol."
    ),
    "Journal of Medical Internet Research": "J. Med. Internet Res.",
    "International Journal of Environmental Research and Public Health": (
        "Int. J. Environ. Res. Public Health"
    ),
    "Journal of Diabetes Science and Technology": "J. Diabetes Sci. Technol.",
    "Computer Methods and Programs in Biomedicine": "Comput. Methods Programs Biomed.",
    "PLOS Digital Health": "PLOS Digit. Health",
    "BMJ Open Diabetes Research & Care": "BMJ Open Diabetes Res. Care",
    "Journal of the Medical Library Association": "J. Med. Libr. Assoc.",
    "Nature Methods": "Nat. Methods",
    "Journal of Machine Learning Research": "J. Mach. Learn. Res.",
    # v11 additions (30 Nov 2026), ISO 4 with full stops as Nature writes them
    "Social Studies of Science": "Soc. Stud. Sci.",
    "Scientometrics": "Scientometrics",
    "Journal of Biomedical Discovery and Collaboration": "J. Biomed. Discov. Collab.",
    "AMIA Annual Symposium Proceedings": "AMIA Annu. Symp. Proc.",
}

# --------------------------------------------------------------------------------------------
# Nature style, as http://www.zotero.org/styles/nature (~/Zotero/styles/nature.csl) renders a
# CSL item: author. title. container volume, page issuance access.


def initials(given: str) -> str:
    """'Edwin B.' -> 'E. B.'; 'Roger C.M.' -> 'R. C. M.'; 'Marie-Laure' -> 'M.-L.'."""
    out = []
    for word in given.replace(".", " ").split():
        out.append("-".join(f"{part[0]}." for part in word.split("-") if part))
    return " ".join(out)


def nature_authors(authors: list[dict], md: bool = True) -> str:
    names = []
    for a in authors:
        if "literal" in a:
            names.append(a["literal"])
        else:
            names.append(f"{a['family']}, {initials(a.get('given', ''))}".rstrip(", "))
    if len(names) > MAX_AUTHORS:
        return f"{names[0]} {'*et al.*' if md else 'et al.'}"
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " & " + names[-1]


def nature_editors(editors: list[dict]) -> str:
    """'Varoquaux, G., Vaught, T. & Millman, J.': every editor, family name first (nature.csl's
    editor macro: name-as-sort-order all, and as a symbol)."""
    names = [
        e["literal"] if "literal" in e else f"{e['family']}, {initials(e.get('given', ''))}"
        for e in editors
    ]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " & " + names[-1]


def full_pages(page: str) -> str:
    """'1036-9' -> '1036–1039'; '203-234' -> '203–234'; 'e18228' unchanged."""
    m = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", str(page).strip())
    if not m:
        return str(page).replace("-", "–")
    lo, hi = m.groups()
    if len(hi) < len(lo):
        hi = lo[: len(lo) - len(hi)] + hi
    return f"{lo}–{hi}"


def year(item: dict) -> str:
    return str(item["issued"]["date-parts"][0][0])


def journal_abbreviation(item: dict) -> str:
    title = item.get("container-title", "")
    if title in JOURNAL_ABBREVIATIONS:
        return JOURNAL_ABBREVIATIONS[title]
    raise SystemExit(f"no Nature abbreviation for the journal {title!r} ({item.get('title')!r})")


def nature_text(item: dict, md: bool = True) -> str:
    """One reference in Nature style from its CSL item: Markdown italics and bold when md is
    true, plain text otherwise."""
    i = (lambda s: f"*{s}*") if md else (lambda s: s)
    b = (lambda s: f"**{s}**") if md else (lambda s: s)
    authors = nature_authors(item["author"], md)
    if not authors.rstrip("*").endswith("."):
        authors += "."
    title = item["title"].strip().rstrip(".")
    title += "" if title.endswith(("?", "!")) else "."
    kind = item["type"]
    parts = [authors, title]
    if kind == "article-journal":
        parts.append(i(journal_abbreviation(item)))
        if item.get("volume"):
            parts.append(b(str(item["volume"])) + ",")
        if item.get("page"):
            parts.append(full_pages(item["page"]))
        if not item.get("volume") and not item.get("page"):
            parts.append(f"https://doi.org/{item['DOI']}" if item.get("DOI") else item["URL"])
        parts.append(f"({year(item)})")
        if not item.get("volume") and item.get("DOI"):
            parts.append(f"doi:{item['DOI']}")
    elif kind == "paper-conference":
        # nature.csl: "in" container (eds ...) pages (year). doi:DOI. Fault (30 Nov 2026): the
        # list left out the volume editors and the DOI that a Zotero Refresh prints (the access
        # macro prints "doi:" for an item without a volume that is not an article or dataset)
        parts += ["in", i(item["container-title"])]
        if item.get("editor"):
            label = "eds" if len(item["editor"]) > 1 else "ed."
            parts.append(f"({label} {nature_editors(item['editor'])})")
        if item.get("page"):
            parts.append(full_pages(item["page"]))
        if item.get("DOI") and not item.get("volume"):
            parts += [f"({year(item)}).", f"doi:{item['DOI']}"]
        else:
            parts.append(f"({year(item)})")
    elif kind == "article":  # a preprint
        parts += ["Preprint at", f"https://doi.org/{item['DOI']}", f"({year(item)})"]
    elif kind == "dataset":
        parts += [item["publisher"], f"https://doi.org/{item['DOI']}", f"({year(item)})"]
    elif kind == "webpage":
        if item.get("container-title"):
            parts.append(i(item["container-title"]))
        parts += [item["URL"], f"({year(item)})"]
    else:
        raise SystemExit(f"no Nature form for item type {kind!r}")
    return " ".join(parts) + "."


# --------------------------------------------------------------------------------------------
# Citations

# A DOI may hold balanced parentheses ("10.1016/S0048-7333(96)00917-1"). Fault (30 Nov 2026):
# the first v11 placeholder of that DOI was not read as a citation at all.
DOI_BODY = r"10\.(?:[^\s,()]|\([^\s,()]*\))+"
TOKEN = rf"(?:\d{{1,3}}(?:\s?[–-]\s?\d{{1,3}})?|R:(?:PMID:\d+|(?:DOI:)?{DOI_BODY}))"
CITATION = re.compile(rf"(?:^|(?<=\s))\(({TOKEN}(?:\s?,\s?{TOKEN})*)\)", re.M)
THOUSANDS = re.compile(r"^\d{1,3}(?:,\d{3})+$")
BARE_NUMBER = re.compile(r"\((\d[\d,]*)\)")
COMMENT = re.compile(r"<!--.*?-->", re.S)
COUNT_NOUNS = {
    "publications",
    "pmids",
    "preprints",
    "errata",
    "notices",
    "units",
    "strings",
    "pairs",
    "components",
    "draws",
    "occurrences",
}  # fmt: skip  (as the builder's COUNT_NOUNS)


def numbers_of(part: str) -> list[int] | None:
    m = re.fullmatch(r"(\d+)\s?[–-]\s?(\d+)", part)
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
        return list(range(lo, hi + 1)) if hi > lo else None
    return [int(part)] if part.isdigit() else None


def is_count(number: str, n_refs: int) -> bool:
    if THOUSANDS.match(number):
        return True
    if not number.isdigit():
        return False
    v = int(number)
    return v > n_refs and not (len(number) == 4 and 1900 <= v <= 2100)


@dataclass
class Cite:
    doc: str
    start: int
    end: int
    tokens: list  # ("n", int) or ("doi", str) or ("pmid", str), in written order
    line: str = ""


@dataclass
class Scan:
    cites: list[Cite] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def excluded_spans(text: str) -> list[tuple[int, int]]:
    """HTML comments, the title page (before "## Abstract") and the reference list."""
    spans = [(m.start(), m.end()) for m in COMMENT.finditer(text)]
    m = re.search(r"^## Abstract\s*$", text, re.M)
    if m:
        spans.append((0, m.start()))
    m = re.search(r"^## References\s*$", text, re.M)
    if m:
        nxt = re.search(r"^## ", text[m.end() :], re.M)
        spans.append((m.start(), m.end() + nxt.start() if nxt else len(text)))
    return spans


def scan(doc: str, text: str, refs: set[int]) -> Scan:
    """Every citation of one document; refs are the reference numbers it may cite."""
    out = Scan()
    spans = excluded_spans(text)
    for m in CITATION.finditer(text):
        if any(a <= m.start() < b for a, b in spans):
            continue
        group = m.group(1)
        line_start = text.rfind("\n", 0, m.start()) + 1
        lead = COMMENT.sub("", text[line_start : m.start()])
        where = COMMENT.sub("", text[line_start : text.find("\n", m.end())])[:70]
        parts = re.split(r"\s?,\s?", group)
        placeholder = any(p.startswith("R:") for p in parts)
        if not placeholder:
            reason = classify_numeric(group, lead, refs)
            if reason:
                out.skipped.append({"doc": doc, "text": m.group(0), "reason": reason,
                                    "paragraph": where})  # fmt: skip
                continue
        tokens = []
        for p in parts:
            if p.startswith("R:PMID:"):
                tokens.append(("pmid", p[7:]))
            elif p.startswith("R:"):
                tokens.append(("doi", p[2:].removeprefix("DOI:").lower()))
            else:
                nums = numbers_of(p)
                if nums is None:
                    out.errors.append(f"{doc}: {m.group(0)}: {p!r} is not a reference number")
                    break
                bad = [n for n in nums if n not in refs]
                if bad:
                    out.errors.append(f"{doc}: {m.group(0)} names {bad}, which have no reference")
                tokens += [("n", n) for n in nums]
        else:
            out.cites.append(Cite(doc, m.start(), m.end(), tokens, where))
    return out


def classify_numeric(group: str, lead: str, refs: set[int]) -> str:
    """'' for a citation, else why the parenthetical is a count (the builder's rules)."""
    if THOUSANDS.match(group):
        return "a count (thousands separator)"
    nums: list[int] = []
    for p in re.split(r"\s?,\s?", group):
        n = numbers_of(p)
        if n is None:
            return "not a citation (a range runs backwards)"
        nums += n
    if len(set(nums)) != len(nums):
        return "not a citation (a number repeats)"
    if not any(n in refs for n in nums):
        return "no reference with this number (a count or a value)"
    sentence = re.split(r"(?<=[.;])\s", lead)[-1]
    if any(is_count(c, len(refs)) for c in BARE_NUMBER.findall(sentence)):
        return "a count (after counts in the same sentence)"
    if re.search(r"\*\*\s*$", lead) and lead.count("**") % 2 == 0:
        return "a count (after a bold label)"
    words = re.findall(r"[A-Za-z][\w-]*", sentence)
    if len(nums) == 1 and words and words[-1].lower() in COUNT_NOUNS:
        return f"a count (after {words[-1]!r})"
    return ""


def compress(numbers: list[int]) -> str:
    """[4, 5, 6, 18, 19] -> '4–6,18,19' (Nature: ranges for three or more in a row)."""
    nums = sorted(set(numbers))
    out, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        if j - i >= 2:
            out.append(f"{nums[i]}–{nums[j]}")
        else:
            out += [str(n) for n in nums[i : j + 1]]
        i = j + 1
    return ",".join(out)


# --------------------------------------------------------------------------------------------
# Documents and items


def split_main(text: str) -> tuple[str, str]:
    m = re.search(r"^## Methods\s*$", text, re.M)
    if not m:
        raise SystemExit("main_text.md has no '## Methods' heading")
    return text[: m.start()], text[m.start() :]


def assembled(main: str, methods: str) -> list[tuple[str, str]]:
    head, tail = split_main(main)
    return [("main_head", head), ("methods", methods), ("main_tail", tail)]


def item_key(uri: str) -> str:
    return uri.rstrip("/").rsplit("/", 1)[-1]


@dataclass
class Pool:
    items: dict[str, dict]  # key -> {"uri", "itemData"}
    by_number: dict[int, str]  # number in references.json -> key
    replaces: dict[str, str]  # old key -> new key

    def resolve(self, token: tuple) -> str:
        kind, value = token
        if kind == "n":
            key = self.by_number[value]
        else:
            field_name = "DOI" if kind == "doi" else "PMID"
            hits = {
                k for k, v in self.items.items()
                if str(v["itemData"].get(field_name, "")).lower() == value.lower()
                and k not in self.replaces
            }  # fmt: skip
            if len(hits) != 1:
                raise SystemExit(f"{field_name} {value}: {len(hits)} items, not one")
            key = hits.pop()
        seen = set()
        while key in self.replaces and key not in seen:
            seen.add(key)
            key = self.replaces[key]
        return key


def load_pool(refs: dict, added: dict | None) -> Pool:
    items, by_number, replaces = {}, {}, {}
    for n, v in refs["references"].items():
        k = item_key(v["uri"])
        items[k] = {"uri": v["uri"], "itemData": v["itemData"]}
        by_number[int(n)] = k
    for e in (added or {}).get("items", []):
        k = item_key(e["uri"])
        items[k] = {"uri": e["uri"], "itemData": e["itemData"]}
        if e.get("replaces"):
            replaces[item_key(e["replaces"])] = k
    return Pool(items, by_number, replaces)


@dataclass
class Result:
    texts: dict[str, str]  # doc part -> new text
    order: list[str]  # item keys in order of first citation
    old_numbers: dict[str, list[int]]  # key -> numbers it had in references.json
    skipped: list[dict]
    citations: int


def renumber(main: str, methods: str, refs: dict, added: dict | None) -> Result:
    pool = load_pool(refs, added)
    known = set(pool.by_number)
    order: list[str] = []
    scans = []
    for doc, text in assembled(main, methods):
        s = scan(doc, text, known)
        if s.errors:
            raise SystemExit("citations:\n" + "\n".join(s.errors))
        for c in s.cites:
            for t in c.tokens:
                k = pool.resolve(t)
                if k not in order:
                    order.append(k)
        scans.append((doc, text, s))
    number = {k: i for i, k in enumerate(order, start=1)}
    texts, skipped, n_cites = {}, [], 0
    for doc, text, s in scans:
        out, pos = [], 0
        for c in s.cites:
            nums = [number[pool.resolve(t)] for t in c.tokens]
            out += [text[pos : c.start], f"({compress(nums)})"]
            pos = c.end
        out.append(text[pos:])
        texts[doc] = "".join(out)
        skipped += s.skipped
        n_cites += len(s.cites)
    old: dict[str, list[int]] = {}
    for n in pool.by_number:
        old.setdefault(pool.resolve(("n", n)), []).append(n)
    return Result(texts, order, old, skipped, n_cites)


# --------------------------------------------------------------------------------------------
# References list, references.json and the check

REFS_COMMENT = (
    "<!-- {version} references ({date}): Nature style, as npj Digital Medicine requires; numbered "
    "in order of first citation through the text, the Methods, the availability statements and "
    "the legends; written by scripts/revision/renumber_refs_v10.py from the Zotero items in "
    "{folder}/references.json (Zotero style http://www.zotero.org/styles/nature). The "
    "list is the result of the Zotero bibliography field; Zotero rewrites it from the items on "
    "Refresh. {n} references (limit about 60). -->"
)


def with_nature_abbreviation(data: dict) -> dict:
    """The CSL item with its journal abbreviation in Nature's form. nature.csl prints the short
    container title, and the builder embeds this item in every Zotero citation field. Fault (30
    Nov 2026): the embedded items carried MEDLINE forms ('Proc Natl Acad Sci U S A', 'Nat Med')
    or full titles ('Journal of Informetrics'), which a Zotero Refresh would have printed."""
    if data.get("type") != "article-journal":
        return data
    abbreviation = journal_abbreviation(data)
    return {**data, "container-title-short": abbreviation, "journalAbbreviation": abbreviation}


def abbreviation_problems(n: str, data: dict) -> list[str]:
    if data.get("type") != "article-journal":
        return []
    want = journal_abbreviation(data)
    return [
        f"reference {n}: itemData {name} is {data.get(name)!r}, not Nature's {want!r}"
        for name in ("container-title-short", "journalAbbreviation")
        if data.get(name) != want
    ]


def apostrophe_problems(texts: list[str]) -> list[str]:
    """One apostrophe form through the list. Fault (30 Nov 2026): one title had a curly
    apostrophe, while the other entries had straight ones."""
    curly = [t[:40] for t in texts if "’" in t]
    straight = [t[:40] for t in texts if re.search(r"\w'\w", t)]
    if curly and straight:
        return [f"apostrophes differ: curly in {curly}, straight in {straight}"]
    return []


def references_json(order: list[str], pool: Pool, old: dict) -> dict:
    refs = {}
    for i, k in enumerate(order, start=1):
        item = pool.items[k]
        data = with_nature_abbreviation(dict(item["itemData"]))
        refs[str(i)] = {"uri": item["uri"], "itemData": data, "text": nature_text(data, md=False)}
    return {
        "style": NATURE_STYLE,
        "user_library": USER_LIBRARY,
        "zotero_pref_source": old.get("zotero_pref_source"),
        "source": "scripts/revision/renumber_refs_v10.py: Zotero items numbered in order of "
        "first citation; text in Nature style (plain; the Markdown list carries the italics "
        "and bold)",
        "references": refs,
    }


def reference_list(
    order: list[str],
    pool: Pool,
    version: str = "v10",
    date: str = "29 Nov 2026",
    folder: str = "manuscript_v10",
) -> str:
    comment = REFS_COMMENT.format(n=len(order), version=version, date=date, folder=folder)
    lines = [comment, ""]
    for i, k in enumerate(order, start=1):
        lines.append(f"{i}. {nature_text(pool.items[k]['itemData'])}")
    return "\n".join(lines) + "\n"


def replace_reference_list(tail: str, block: str) -> str:
    m = re.search(r"^## References[ \t]*\n", tail, re.M)
    if not m:
        raise SystemExit("main_text.md has no '## References' heading after the Methods")
    nxt = re.search(r"^## ", tail[m.end() :], re.M)
    end = m.end() + nxt.start() if nxt else len(tail)
    return tail[: m.end()] + "\n" + block + "\n" + tail[end:]


def check(main: str, methods: str, refs: dict) -> list[str]:
    """Problems with the current state; empty when the numbering is final."""
    problems = []
    numbers = {int(n) for n in refs["references"]}
    if refs.get("style") != NATURE_STYLE:
        problems.append(f"references.json style is {refs.get('style')!r}, not {NATURE_STYLE}")
    if numbers != set(range(1, len(numbers) + 1)):
        problems.append("references.json numbers are not 1..n")
    if len(numbers) > MAX_REFERENCES:
        problems.append(f"{len(numbers)} references, more than {MAX_REFERENCES}")
    firsts: list[int] = []
    for doc, text in assembled(main, methods):
        s = scan(doc, text, numbers)
        problems += s.errors
        for c in s.cites:
            for kind, v in c.tokens:
                if kind != "n":
                    problems.append(f"{doc}: placeholder left: {kind} {v}")
                elif v not in firsts:
                    firsts.append(v)
    if firsts != sorted(firsts) or firsts != list(range(1, len(firsts) + 1)):
        problems.append(f"first citations are not in order 1, 2, 3, ...: {firsts}")
    never = sorted(numbers - set(firsts))
    if never:
        problems.append(f"references never cited: {never}")
    _, tail = split_main(main)
    m = re.search(r"^## References\s*$(.*?)^## ", tail, re.M | re.S)
    listed = re.findall(r"^(\d+)\. (.+)$", COMMENT.sub("", m.group(1)) if m else "", re.M)
    if [int(n) for n, _ in listed] != sorted(numbers):
        problems.append("the reference list numbers do not match references.json")
    problems += apostrophe_problems([text for _, text in listed])
    for n, text in listed:
        want = refs["references"][n]
        problems += abbreviation_problems(n, want["itemData"])
        if text != nature_text(want["itemData"]):
            problems.append(f"reference {n}: list entry differs from its Nature-style text")
        if want["text"] != nature_text(want["itemData"], md=False):
            problems.append(f"reference {n}: references.json text is not its Nature-style text")
    return problems


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true", help="rewrite the files")
    ap.add_argument("--check", action="store_true", help="fail unless the numbering is final")
    ap.add_argument("--report", type=Path, help="write the report as JSON to this path")
    ap.add_argument(
        "--dir", type=Path, default=V10, help="manuscript folder (default manuscript_v10)"
    )
    ap.add_argument(
        "--date", default=None, help="date in the reference-list comment (default: v10's date)"
    )
    args = ap.parse_args()
    main_path, methods_path, refs_path, added_path = paths(args.dir)
    version = version_label(main_path.parent)
    date = args.date or ("29 Nov 2026" if version == "v10" else None)
    if date is None and args.write:
        sys.exit("--date is required with --write for a folder other than manuscript_v10")
    main_text, methods = main_path.read_text(), methods_path.read_text()
    refs = json.loads(refs_path.read_text())
    if args.check:
        problems = check(main_text, methods, refs)
        if problems:
            sys.exit("not final:\n" + "\n".join(problems))
        print(f"references final: {len(refs['references'])} references, Nature style")
        return
    added = json.loads(added_path.read_text()) if added_path.exists() else None
    res = renumber(main_text, methods, refs, added)
    pool = load_pool(refs, added)
    if len(res.order) > MAX_REFERENCES:
        sys.exit(f"{len(res.order)} references, more than {MAX_REFERENCES}")
    head, methods_new, tail = res.texts["main_head"], res.texts["methods"], res.texts["main_tail"]
    block = reference_list(res.order, pool, version, date or "", main_path.parent.name)
    tail = replace_reference_list(tail, block)
    new_main = head + tail
    new_refs = references_json(res.order, pool, refs)
    cited = set(res.order)
    report = {
        "references": len(res.order),
        "citations": res.citations,
        "list": [
            {
                "number": i,
                "key": k,
                "was": res.old_numbers.get(k, []),
                "text": new_refs["references"][str(i)]["text"],
            }
            for i, k in enumerate(res.order, start=1)
        ],  # fmt: skip
        "dropped": sorted(n for k, ns in res.old_numbers.items() if k not in cited for n in ns),
        "replaced_items": {o: n for o, n in pool.replaces.items()},
        "left_as_text": res.skipped,
    }
    text = json.dumps(report, ensure_ascii=False, indent=1)
    if args.report:
        args.report.write_text(text + "\n")
    print(text)
    if args.write:
        main_path.write_text(new_main)
        methods_path.write_text(methods_new)
        refs_path.write_text(json.dumps(new_refs, ensure_ascii=False, indent=1) + "\n")
        problems = check(new_main, methods_new, new_refs)
        if problems:
            sys.exit("written, but not final:\n" + "\n".join(problems))
        print(f"written: {len(res.order)} references")


if __name__ == "__main__":
    main()
