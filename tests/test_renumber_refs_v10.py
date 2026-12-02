"""Tests for scripts/revision/renumber_refs_v10.py: Nature-style references and renumbering of
citations in order of first appearance, without touching counts."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "renumber_refs_v10", ROOT / "scripts" / "revision" / "renumber_refs_v10.py"
)
r = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = r  # dataclasses look the module up by name
SPEC.loader.exec_module(r)

LIB = "http://zotero.org/users/14907646/items/"


def art(title, authors, journal, volume="1", page="1-10", yr=2020, doi=None, pmid=None):
    item = {
        "type": "article-journal",
        "title": title,
        "author": [{"family": f, "given": g} for f, g in authors],
        "container-title": journal,
        "volume": volume,
        "page": page,
        "issued": {"date-parts": [[yr]]},
    }
    if doi:
        item["DOI"] = doi
    if pmid:
        item["PMID"] = pmid
    return item


# --- Nature style ---------------------------------------------------------------------------


def test_authors_up_to_five_then_et_al():
    five = [{"family": f"A{i}", "given": "Bo"} for i in range(5)]
    assert r.nature_authors(five) == "A0, B., A1, B., A2, B., A3, B. & A4, B."
    six = five + [{"family": "A5", "given": "Bo"}]
    assert r.nature_authors(six) == "A0, B. *et al.*"
    assert r.nature_authors(six, md=False) == "A0, B. et al."
    assert r.nature_authors([{"literal": "GBD 2021 Diabetes Collaborators"}]) == (
        "GBD 2021 Diabetes Collaborators"
    )


def test_initials():
    assert r.initials("Edwin B.") == "E. B."
    assert r.initials("Roger C.M.") == "R. C. M."
    assert r.initials("Marie-Laure") == "M.-L."
    assert r.initials("M. E. J.") == "M. E. J."


def test_pages_in_full_with_en_dash():
    assert r.full_pages("1036-9") == "1036–1039"
    assert r.full_pages("203-234") == "203–234"
    assert r.full_pages("1259-62") == "1259–1262"
    assert r.full_pages("e18228") == "e18228"


def test_journal_article_nature_form():
    item = art(
        "Global, regional, and national burden of diabetes from 1990 to 2021",
        [],
        "Lancet",
        "402",
        "203-234",
        2023,
    )
    item["author"] = [{"literal": "GBD 2021 Diabetes Collaborators"}]
    assert r.nature_text(item) == (
        "GBD 2021 Diabetes Collaborators. Global, regional, and national burden of diabetes "
        "from 1990 to 2021. *Lancet* **402**, 203–234 (2023)."
    )
    two = art(
        "Team assembly", [("Kim", "Jinseok"), ("van Eck", "Nees Jan")], "Research Policy", "34"
    )
    assert r.nature_text(two, md=False) == (
        "Kim, J. & van Eck, N. J. Team assembly. Res. Policy 34, 1–10 (2020)."
    )


def test_unknown_journal_stops():
    with pytest.raises(SystemExit):
        r.nature_text(art("T", [("A", "B")], "Journal of Nothing"))


def test_other_types():
    pre = {
        "type": "article",
        "title": "OpenAlex",
        "author": [{"family": "Priem", "given": "J"}],
        "DOI": "10.48550/arXiv.2205.01833",
        "issued": {"date-parts": [[2022]]},
    }
    assert r.nature_text(pre, md=False) == (
        "Priem, J. OpenAlex. Preprint at https://doi.org/10.48550/arXiv.2205.01833 (2022)."
    )
    data = {
        "type": "dataset",
        "title": "ROR Data, version 2.16",
        "author": [{"literal": "Research Organization Registry"}],
        "publisher": "Zenodo",
        "DOI": "10.5281/zenodo.24378467",
        "issued": {"date-parts": [[2026, 11, 19]]},
    }
    assert r.nature_text(data) == (
        "Research Organization Registry. ROR Data, version 2.16. Zenodo "
        "https://doi.org/10.5281/zenodo.24378467 (2026)."
    )
    web = {
        "type": "webpage",
        "title": "Changes coming to author affiliations",
        "author": [{"literal": "U.S. National Library of Medicine"}],
        "container-title": "NLM Technical Bulletin",
        "URL": "https://www.nlm.nih.gov/x.html",
        "issued": {"date-parts": [[2013, 9, 11]]},
    }
    assert r.nature_text(web) == (
        "U.S. National Library of Medicine. Changes coming to author affiliations. "
        "*NLM Technical Bulletin* https://www.nlm.nih.gov/x.html (2013)."
    )
    conf = {
        "type": "paper-conference",
        "title": "Exploring network structure using NetworkX",
        "author": [{"family": "Hagberg", "given": "Aric A."}],
        "container-title": "Proceedings of the 7th Python in Science Conference",
        "page": "11-15",
        "issued": {"date-parts": [[2008]]},
    }
    assert r.nature_text(conf) == (
        "Hagberg, A. A. Exploring network structure using NetworkX. in *Proceedings of the "
        "7th Python in Science Conference* 11–15 (2008)."
    )
    # Fault (30 Nov 2026): Nature style gives the editors of the proceedings, and nature.csl
    # prints the DOI of an item without a volume, so a Zotero Refresh rewrote the entry
    edited = {
        **conf,
        "editor": [
            {"family": "Varoquaux", "given": "Gaël"},
            {"family": "Vaught", "given": "Travis"},
            {"family": "Millman", "given": "Jarrod"},
        ],
        "DOI": "10.25080/TCWV9851",
    }
    assert r.nature_text(edited) == (
        "Hagberg, A. A. Exploring network structure using NetworkX. in *Proceedings of the "
        "7th Python in Science Conference* (eds Varoquaux, G., Vaught, T. & Millman, J.) "
        "11–15 (2008). doi:10.25080/TCWV9851."
    )
    one_editor = {**conf, "editor": [{"family": "van der Walt", "given": "Stéfan"}]}
    assert "(ed. van der Walt, S.) 11–15 (2008)." in r.nature_text(one_editor, md=False)


def test_compress():
    assert r.compress([4, 5, 6, 18, 19]) == "4–6,18,19"
    assert r.compress([2, 3]) == "2,3"
    assert r.compress([9, 7, 8]) == "7–9"


# --- renumbering ----------------------------------------------------------------------------


def refs_fixture() -> tuple[dict, dict]:
    old = {
        1: art("One", [("A", "B")], "Science", doi="10.1/one"),
        2: art("Two", [("C", "D")], "Science", doi="10.1/two"),
        3: art("Three", [("E", "F")], "Science", doi="10.1/three"),
        4: art("Four", [("G", "H")], "Science", doi="10.1/four"),
        5: art("Old five", [("I", "J")], "Science", doi="10.1/five"),
    }
    refs = {
        "style": "x",
        "references": {
            str(n): {"uri": LIB + f"OLD{n}", "itemData": d, "text": ""} for n, d in old.items()
        },
    }
    added = {
        "items": [
            {"uri": LIB + "NEWA", "itemData": art("New A", [("K", "L")], "Nature", doi="10.2/a")},
            {
                "uri": LIB + "NEWB",
                "itemData": art("New B", [("M", "N")], "Nature", pmid="123", doi="10.2/b"),
            },
            {
                "uri": LIB + "NEW5",
                "itemData": art("New five", [("I", "J")], "Science", doi="10.1/five"),
                "replaces": LIB + "OLD5",
            },
        ]
    }
    return refs, added


MAIN = """<!-- header (R:10.9/ignored) (3) -->
# Title

Author (1)

## Abstract

Text.

## Introduction

Background (3,R:10.2/a). More background (1,2) and a count of 2,583 (2,583).
Pairs: China and the United States (64), and Canada (4), and Europe (5).
It covers 15 publications (4). After **Retraction notices** (2) none.

## Methods

## Data availability

Data (R:PMID:123).

## References

1. Old list entry.

## Acknowledgments

Thanks.

### Legends

**Table 1 | X.** Legend citing (5).
"""

METHODS = "# Methods\n\nA method (2) and a new one (R:10.2/b) and the old five (5).\n"


def test_renumber_orders_by_first_citation_and_keeps_counts():
    refs, added = refs_fixture()
    res = r.renumber(MAIN, METHODS, refs, added)
    pool = r.load_pool(refs, added)
    keys = [k for k in res.order]
    # first citations: 3, NEWA, 1, 2, then Methods NEWB, NEW5 (replacing 5); 4 never cited
    assert keys == ["OLD3", "NEWA", "OLD1", "OLD2", "NEWB", "NEW5"]
    head = res.texts["main_head"]
    assert "Background (1,2). More background (3,4)" in head
    assert "(2,583)" in head  # a count
    assert "(64), and Canada (4), and Europe (5)" in head  # counts after a count
    assert "15 publications (4)" in head  # a count after a count noun
    assert "**Retraction notices** (2)" in head  # a count after a bold label
    assert "(R:10.9/ignored) (3)" in head  # comments and the title page are not read
    assert "Author (1)" in head
    assert res.texts["methods"] == (
        "# Methods\n\nA method (4) and a new one (5) and the old five (6).\n"
    )
    tail = r.replace_reference_list(res.texts["main_tail"], r.reference_list(res.order, pool))
    assert "Data (5)." in tail
    assert "Legend citing (6)." in tail
    assert "Old list entry" not in tail
    assert "1. E, F. Three. *Science* **1**, 1–10 (2020)." in tail
    assert "6. I, J. New five." in tail
    new_refs = r.references_json(res.order, pool, refs)
    assert new_refs["style"] == r.NATURE_STYLE
    assert new_refs["references"]["2"]["uri"] == LIB + "NEWA"
    assert new_refs["references"]["2"]["text"] == "K, L. New A. Nature 1, 1–10 (2020)."
    new_main = head + tail
    assert r.check(new_main, res.texts["methods"], new_refs) == []
    # running again changes nothing
    again = r.renumber(new_main, res.texts["methods"], new_refs, added)
    pool2 = r.load_pool(new_refs, added)
    tail2 = r.replace_reference_list(again.texts["main_tail"], r.reference_list(again.order, pool2))
    assert again.texts["main_head"] + tail2 == new_main


def test_check_reports_placeholders_order_and_uncited():
    refs, added = refs_fixture()
    res = r.renumber(MAIN, METHODS, refs, added)
    pool = r.load_pool(refs, added)
    tail = r.replace_reference_list(res.texts["main_tail"], r.reference_list(res.order, pool))
    new_refs = r.references_json(res.order, pool, refs)
    main = res.texts["main_head"] + tail
    swapped = main.replace(
        "Background (1,2). More background (3,4)", "Background (3,4). More (1,2)"
    )
    assert any("not in order" in p for p in r.check(swapped, res.texts["methods"], new_refs))
    placeholder = main.replace("Data (5).", "Data (5,R:10.3/x).")
    assert any("placeholder" in p for p in r.check(placeholder, res.texts["methods"], new_refs))
    uncited = res.texts["methods"].replace("the old five (6)", "the old five")
    uncited_main = main.replace("Legend citing (6).", "Legend.")
    assert any("never cited" in p for p in r.check(uncited_main, uncited, new_refs))


def test_embedded_items_carry_nature_abbreviations():
    # fault (30 Nov 2026): the itemData embedded in the Zotero fields carried MEDLINE forms
    # ("Proc Natl Acad Sci U S A", "Nat Med") or full titles ("Journal of Informetrics"), which
    # nature.csl prints (container-title form="short") after a Zotero Refresh
    medline = art("Shifting power", [("Wu", "Ruixue")], "Proceedings of the National Academy "
                  "of Sciences of the United States of America")  # fmt: skip
    medline["journalAbbreviation"] = "Proc Natl Acad Sci U S A"
    fixed = r.with_nature_abbreviation(medline)
    assert fixed["container-title-short"] == "Proc. Natl Acad. Sci. USA"
    assert fixed["journalAbbreviation"] == "Proc. Natl Acad. Sci. USA"
    assert medline["journalAbbreviation"] == "Proc Natl Acad Sci U S A"  # input not changed
    full = art("Core group", [("Leydesdorff", "Loet")], "Journal of Informetrics")
    full["container-title-short"] = "Journal of Informetrics"
    assert r.abbreviation_problems("13", full)
    assert r.abbreviation_problems("13", r.with_nature_abbreviation(full)) == []
    preprint = {"type": "article", "title": "OpenAlex"}
    assert r.with_nature_abbreviation(preprint) == preprint

    refs, added = refs_fixture()
    res = r.renumber(MAIN, METHODS, refs, added)
    pool = r.load_pool(refs, added)
    new_refs = r.references_json(res.order, pool, refs)
    assert new_refs["references"]["2"]["itemData"]["container-title-short"] == "Nature"
    tail = r.replace_reference_list(res.texts["main_tail"], r.reference_list(res.order, pool))
    main = res.texts["main_head"] + tail
    new_refs["references"]["2"]["itemData"]["journalAbbreviation"] = "Nat"
    assert any("not Nature's 'Nature'" in p for p in r.check(main, res.texts["methods"], new_refs))


def test_one_apostrophe_form_in_the_list():
    # fault (30 Nov 2026): "scientists’ research" was curly, "D'Angelo" and "China's" straight
    straight = ["Abramo, G., D'Angelo, C. A.", "Wu, R. China's rising leadership."]
    assert r.apostrophe_problems(straight) == []
    assert r.apostrophe_problems(straight + ["Leahey, E. Scientists’ research."])
    assert r.apostrophe_problems(["Leahey, E. Scientists’ research."]) == []


def test_unknown_number_stops():
    refs, added = refs_fixture()
    with pytest.raises(SystemExit):
        r.renumber(MAIN.replace("More background (1,2)", "More (1,9)"), METHODS, refs, added)


@pytest.mark.skipif(
    not (r.REFS.exists() and r.MAIN.exists() and r.METHODS.exists()),
    reason="manuscript_v10 is not in the repository (git-ignored)",
)
def test_v10_manuscript_references_are_final():
    refs = json.loads(r.REFS.read_text())
    assert r.check(r.MAIN.read_text(), r.METHODS.read_text(), refs) == []
    assert len(refs["references"]) <= r.MAX_REFERENCES


# --- v11: another manuscript folder, DOIs with parentheses, new journals ---------------------


def test_doi_with_parentheses_is_one_placeholder():
    # fault (30 Nov 2026): "(R:10.1016/S0048-7333(96)00917-1)" was not read as a citation,
    # because the DOI pattern stopped at the first parenthesis
    refs, added = refs_fixture()
    added["items"].append(
        {
            "uri": LIB + "KATZ",
            "itemData": art(
                "What is research collaboration?",
                [("Katz", "J. Sylvan"), ("Martin", "Ben R.")],
                "Research Policy",
                doi="10.1016/S0048-7333(96)00917-1",
            ),
        }
    )
    main = MAIN.replace(
        "Background (3,R:10.2/a).",
        "Background (3,R:10.2/a). Levels (R:10.1016/S0048-7333(96)00917-1).",
    )
    res = r.renumber(main, METHODS, refs, added)
    assert res.order[:3] == ["OLD3", "NEWA", "KATZ"]
    assert "Levels (3)." in res.texts["main_head"]
    assert "R:10.1016" not in res.texts["main_head"].split("-->", 1)[1]
    # a count in parentheses after a DOI-like text is still not a citation
    s = r.scan("x", "## Abstract\n\nSee (R:10.1/a(b)c,2).\n", {2})
    assert [c.tokens for c in s.cites] == [[("doi", "10.1/a(b)c"), ("n", 2)]]


def test_v11_journal_abbreviations():
    for journal, abbreviation in {
        "Social Studies of Science": "Soc. Stud. Sci.",
        "Scientometrics": "Scientometrics",
        "Journal of Biomedical Discovery and Collaboration": "J. Biomed. Discov. Collab.",
        "Research Policy": "Res. Policy",
        "Journal of the Association for Information Science and Technology": (
            "J. Assoc. Inf. Sci. Technol."
        ),
    }.items():
        assert r.journal_abbreviation({"container-title": journal}) == abbreviation
    petersen = art(
        "Quantifying the impact of weak, strong, and super ties in scientific careers",
        [("Petersen", "Alexander Michael")],
        "Proceedings of the National Academy of Sciences of the United States of America",
        "112",
        "E4671-E4680",
        2015,
    )
    assert r.nature_text(petersen, md=False).endswith(
        "Proc. Natl Acad. Sci. USA 112, E4671–E4680 (2015)."
    )


def test_folder_option_keeps_v10_and_reads_v11():
    assert r.paths(Path("manuscript_v10")) == (r.MAIN, r.METHODS, r.REFS, r.ADDED)
    m, me, refs, added = r.paths(Path("manuscript_v11"))
    assert m == r.ROOT / "manuscript_v11" / "main_text.md"
    assert added.name == "references_added.json" and me.name == "methods_main.md"
    assert r.version_label(Path("manuscript_v11")) == "v11"
    refs_, added_ = refs_fixture()
    res = r.renumber(MAIN, METHODS, refs_, added_)
    pool = r.load_pool(refs_, added_)
    # v10's comment is unchanged by the new arguments
    assert r.reference_list(res.order, pool).startswith("<!-- v10 references (29 Nov 2026)")
    assert "manuscript_v10/references.json" in r.reference_list(res.order, pool)
    v11 = r.reference_list(res.order, pool, "v11", "30 Nov 2026", "manuscript_v11")
    assert v11.startswith("<!-- v11 references (30 Nov 2026)")
    assert "manuscript_v11/references.json" in v11


V11 = r.ROOT / "manuscript_v11"


@pytest.mark.skipif(
    not (V11 / "references.json").exists() or not (V11 / "main_text.md").exists(),
    reason="manuscript_v11 is not in the repository (git-ignored)",
)
def test_v11_manuscript_references_are_final():
    m, me, refs_path, _ = r.paths(V11)
    refs = json.loads(refs_path.read_text())
    assert r.check(m.read_text(), me.read_text(), refs) == []
    assert len(refs["references"]) <= r.MAX_REFERENCES
