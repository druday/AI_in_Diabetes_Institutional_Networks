"""Tests for the network explorer helpers (src/ai_diabetology/network_explorer.py): the unit view's
drop rule and pair counting (as A13 counts unit pairs), and the layout that keeps communities
apart and packs small components around the largest one."""

from __future__ import annotations

import numpy as np
import pytest

from ai_diabetology import network_explorer as ne

# --------------------------------------------------------------------------------------
# Unit texts
# --------------------------------------------------------------------------------------


def test_a_unit_whose_text_holds_an_email_is_dropped():
    text = "Department of Medicine, Example University, Boston, MA, USA. jane.roe@example.org"
    assert ne.drop_unit(text)
    assert ne.display_unit_text(text) == ("", "withheld")


def test_a_unit_without_an_email_is_kept():
    assert not ne.drop_unit("Department of Medicine, Example University, Boston, MA, USA")
    assert not ne.drop_unit("")


# The faults behind the name rules, with invented names: texts in the run that still showed a
# person's name after the first display rules.


def test_a_correspondence_note_is_cut_with_the_name_it_carries():
    t = (
        "Department of Nephrology, Example Hospital, Qingdao 266003, China. "
        "Corresponding author: Wu Lan"
    )
    assert ne.display_unit_text(t) == (
        "Department of Nephrology, Example Hospital, Qingdao 266003, China",
        "edited",
    )
    t = (
        "Department of Endocrinology, Example Institute, Lucknow, India. "
        "Correspondence to: Professor Asha Rao, C-Block"
    )
    assert (
        ne.display_unit_text(t)[0]
        == "Department of Endocrinology, Example Institute, Lucknow, India"
    )


def test_a_sentence_that_names_its_subject_loses_the_name():
    t = "Jane Roe is an assistant professor in the Department of Psychiatry, Example University"
    assert ne.display_unit_text(t)[0] == (
        "Assistant professor in the Department of Psychiatry, Example University"
    )
    t = (
        "Ann Lee, RN-BC, is a Clinical Analyst, Example Health. "
        "Bo L. Chan, MPH, is Director, Example Health"
    )
    assert (
        ne.display_unit_text(t)[0] == "Clinical Analyst, Example Health. Director, Example Health"
    )
    t = (
        "Example Medical University, Mei Li, BS, and Jun Wu, BS, are Nurse Practitioners, "
        "Department of Surgery"
    )
    assert ne.display_unit_text(t)[0] == (
        "Example Medical University, Nurse Practitioners, Department of Surgery"
    )


def test_an_organization_that_is_or_has_something_is_kept():
    t = "Mayo Clinic has a Department of Example Medicine, Rochester, MN, USA"
    assert ne.display_unit_text(t) == (t, "kept")


def test_parenthetical_author_tags_with_hyphenated_initials_or_surnames_are_removed():
    assert ne.display_unit_text(
        "Cardiovascular Center, Example General Hospital, Taiwan (S.-A.C.)"
    )[0] == ("Cardiovascular Center, Example General Hospital, Taiwan")
    assert (
        ne.display_unit_text(
            "Department of Radiology (Y.L., J.O., Y. Yang, M.E.M.) and Neurology, "
            "Example University"
        )[0]
        == "Department of Radiology and Neurology, Example University"
    )
    assert ne.display_unit_text("Example Medical School, Sao Paulo, Brazil (Moreira)")[0] == (
        "Example Medical School, Sao Paulo, Brazil"
    )
    # a country, or an organization's acronym, in parentheses stays
    assert (
        ne.display_unit_text("Example Polytechnic University, Kowloon, China (Hong Kong)")[1]
        == "kept"
    )
    assert (
        ne.display_unit_text("German Centre for Example Research (DZHK E.V.), Munich, Germany")[1]
        == "kept"
    )


def test_name_segments_with_initials_or_degrees_are_removed_and_places_stay():
    t = "K. Lo, T. D. Amare, Example University School of Medicine, Stanford, CA, USA N. P. Doe"
    assert ne.display_unit_text(t)[0] == "Example University School of Medicine, Stanford, CA, USA"
    assert ne.display_unit_text("Wei Zhang, MD, PhD, Example Hospital, Beijing, China")[0] == (
        "MD, PhD, Example Hospital, Beijing, China"
    )
    assert ne.display_unit_text("Ann Roe, MD, MPH, Bo Lee, MD")[1] == "withheld"
    for kept in (
        "Department of Radiology, Example Hospital, Luzhou, 646000, P.R. China",
        "Fondazione G. B. Example, IRCCS, Roma, Italy",
        "Department of Medicine, University of Example, Via S. Allende, 84081 Baronissi, Italy",
        "National Institute of Example Diseases, Bethesda, MD, USA",
    ):
        assert ne.display_unit_text(kept) == (kept, "kept")


def test_authorship_notes_are_dropped_and_prefixes_cut():
    assert ne.display_unit_text("These authors contributed equally")[1] == "withheld"
    assert ne.display_unit_text(
        "First author: Nursing Department, Example Hospital, Wenzhou, China"
    )[0] == ("Nursing Department, Example Hospital, Wenzhou, China")


# --------------------------------------------------------------------------------------
# Unit pairs
# --------------------------------------------------------------------------------------

# three publications: units {0, 1, 2}, {1, 2}, {2, 3}, and one with unit 4 alone
PTR = np.array([0, 3, 5, 7, 8])
UNITS = np.array([0, 1, 2, 1, 2, 2, 3, 4])
INST = np.array([10, 10, 11, -1, 12])  # unit 3 has no identified institution; 4 is alone


def test_unit_pairs_weigh_each_pair_one_over_n_minus_one():
    pt = ne.unit_pairs(PTR, UNITS)
    assert len(pt.a) == 3 + 1 + 1
    assert (pt.a < pt.b).all()
    # each publication adds n_units / 2 in all
    per_pub = np.bincount(pt.pub, weights=pt.w, minlength=4)
    assert per_pub == pytest.approx([1.5, 1.0, 1.0, 0.0])


def test_unit_pairs_need_distinct_ascending_units():
    with pytest.raises(ValueError):
        ne.unit_pairs(np.array([0, 2]), np.array([3, 3]))


def test_unit_view_counts_pairs_by_kind_as_a13():
    pt = ne.unit_pairs(PTR, UNITS)
    keep = np.ones(5, bool)
    uv = ne.unit_view(pt, PTR, UNITS, np.ones(4, bool), keep, INST)
    # {0,1} within institution 10; {0,2}, {1,2} and {1,2} again between; {2,3} unknown
    assert uv["pairs_all"] == {"within": 1, "between": 3, "unknown": 1}
    assert uv["pairs_kept"] == uv["pairs_all"]
    assert uv["n_pubs"] == 4 and uv["n_eligible"] == 3
    assert list(uv["nodes"]) == [0, 1, 2, 3, 4]
    assert list(uv["pubs"]) == [1, 2, 3, 1, 1]
    ties = {
        (int(a), int(b)): (w, n)
        for a, b, w, n in zip(uv["src"], uv["dst"], uv["weight"], uv["n_shared"], strict=True)
    }
    assert ties[(1, 2)] == (
        pytest.approx(1.5),
        2,
    )  # 1/2 from the first publication, 1 from the second
    assert int(uv["n_shared"].sum()) == sum(uv["pairs_kept"].values())


def test_a_dropped_unit_leaves_the_view_but_still_counts_in_its_publications_weight():
    """The motivating fault: dropping a unit must not turn its publication's other pairs into
    heavier ties. Unit 2 dropped: the tie {0, 1} keeps weight 1/(3 - 1), not 1/(2 - 1)."""
    pt = ne.unit_pairs(PTR, UNITS)
    keep = np.array([True, True, False, True, True])
    uv = ne.unit_view(pt, PTR, UNITS, np.array([True, False, False, False]), keep, INST)
    assert list(uv["nodes"]) == [0, 1]
    assert uv["weight"] == pytest.approx([0.5])
    assert uv["pairs_all"] == {"within": 1, "between": 2, "unknown": 0}
    assert uv["pairs_kept"] == {"within": 1, "between": 0, "unknown": 0}


# --------------------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------------------


def two_communities(k: int = 200, seed: int = 3):
    """Two dense random communities of k nodes, one tie between them, two small components
    (a triangle and a pair) and three isolates."""
    rng = np.random.default_rng(seed)
    src, dst = [], []
    for base in (0, k):
        for i in range(k):
            for j in rng.choice(k, 6, replace=False):
                if i != j:
                    src.append(base + min(i, j))
                    dst.append(base + max(i, j))
    src.append(0)
    dst.append(k)
    n = 2 * k
    src += [n, n, n + 1, n + 3]
    dst += [n + 1, n + 2, n + 2, n + 4]
    n += 5 + 3
    key = np.unique(np.array(src) * n + np.array(dst))
    return n, key // n, key % n, np.ones(len(key))


def test_structured_layout_keeps_communities_apart():
    n, src, dst, w = two_communities()
    comm = ne.louvain(n, src, dst, w, seed=1)
    pos = ne.structured_layout(n, src, dst, w, comm, seed=1)
    a, b = pos[:200], pos[200:400]
    spread = max(
        np.sqrt(((a - a.mean(0)) ** 2).sum(1)).mean(), np.sqrt(((b - b.mean(0)) ** 2).sum(1)).mean()
    )
    gap = np.sqrt(((a.mean(0) - b.mean(0)) ** 2).sum())
    assert gap > 2 * spread


def test_structured_layout_puts_no_two_nodes_on_top_of_each_other():
    n, src, dst, w = two_communities()
    pos = ne.structured_layout(n, src, dst, w, ne.louvain(n, src, dst, w, seed=1), seed=1)
    d = np.sqrt(((pos[:, None, :] - pos[None, :, :]) ** 2).sum(-1))
    np.fill_diagonal(d, np.inf)
    assert d.min() > 0.9


def test_small_components_and_isolates_sit_around_the_largest_component():
    n, src, dst, w = two_communities()
    pos = ne.structured_layout(n, src, dst, w, ne.louvain(n, src, dst, w, seed=1), seed=1)
    main = pos[:400]
    center = 0.5 * (main.min(0) + main.max(0))
    reach = np.sqrt(((main - center) ** 2).sum(1)).max()
    rest = np.sqrt(((pos[400:] - center) ** 2).sum(1))
    assert (rest > reach).all()


def test_ring_centers_do_not_overlap():
    radii = np.array([3.0, 2.0, 2.0, 1.0, 1.0, 1.0, 0.5, 0.5, 0.5, 0.5] * 6)
    c = ne.ring_centers(10.0, radii, 1.0)
    d = np.sqrt(((c[:, None] - c[None]) ** 2).sum(-1))
    need = radii[:, None] + radii[None] + 1.0 - 1e-6
    np.fill_diagonal(d, np.inf)
    assert (d >= need).all()
    assert (np.sqrt((c**2).sum(1)) >= 10.0 + radii + 1.0 - 1e-6).all()


def test_grouped_layout_draws_each_group_together():
    n, src, dst, w = two_communities(k=60)
    group = np.arange(n) % 2  # two groups that cut across the communities
    pos = ne.grouped_layout(n, src, dst, w, group, seed=2)
    g0, g1 = pos[group == 0], pos[group == 1]
    c0, c1 = g0.mean(0), g1.mean(0)
    assert np.sqrt(((g0 - c0) ** 2).sum(1)).max() < np.sqrt(((g0 - c1) ** 2).sum(1)).min()


def test_louvain_is_seeded_and_ranked_by_size():
    n, src, dst, w = two_communities()
    a = ne.louvain(n, src, dst, w, seed=7)
    b = ne.louvain(n, src, dst, w, seed=7)
    assert (a == b).all()
    sizes = np.bincount(a)
    assert (np.diff(sizes) <= 0).all()


def test_quantize_and_unit_length_agree():
    pos = np.array([[0.0, 0.0], [10.0, 0.0], [5.0, 4.0]])
    q = ne.quantize(pos)
    assert np.abs(q).max() == 32000
    ul = ne.unit_length(pos)
    center = 0.5 * (pos.min(0) + pos.max(0))
    assert q / ul == pytest.approx(pos - center, abs=1 / ul)


def test_grid_centers_keep_every_disc_a_gap_apart():
    # the fault: rings packed the unit views' small cliques edge to edge, unreadable at fit zoom
    radii = np.array([12.0, 3.0, 2.5, 2.0] + [1.2] * 40 + [0.9, 1.1] + [0.5] * 300)
    c = ne.grid_centers(radii, 1.8)
    d = np.sqrt(((c[:, None] - c[None]) ** 2).sum(-1))
    need = radii[:, None] + radii[None] + 1.8 - 1e-6
    np.fill_diagonal(d, np.inf)
    assert (d >= need).all()


def test_grid_centers_read_left_to_right_top_to_bottom_largest_first():
    radii = np.array([6.0] + [1.0] * 30 + [0.5] * 200)
    c = ne.grid_centers(radii, 1.0)
    big = c[0]
    assert (c[1:, 0] > big[0]).sum() > 0  # small cliques fill the band beside the largest
    assert big[1] >= c[:, 1].max() - 6.0 - 1e-6  # the largest sits in the top shelf
    assert c[-1, 1] < big[1]  # the isolates end below it
    w, h = np.ptp(c[:, 0]), np.ptp(c[:, 1])
    assert 0.8 < w / h < 3.0


def test_unit_views_pack_components_in_a_grid():
    n, src, dst, w = two_communities()
    pos = ne.structured_layout(
        n, src, dst, w, ne.louvain(n, src, dst, w, seed=1), seed=1, pack="grid"
    )
    d = np.sqrt(((pos[:, None, :] - pos[None, :, :]) ** 2).sum(-1))
    np.fill_diagonal(d, np.inf)
    assert d.min() > 0.9
    with pytest.raises(ValueError):
        ne.structured_layout(n, src, dst, w, pack="spiral")


# --------------------------------------------------------------------------------------
# Dominant group and domain code
# --------------------------------------------------------------------------------------


def test_dominant_gives_no_column_to_a_row_without_counts():
    # the fault: argmax alone colors an institution whose units are all "not specified" as V01
    counts = np.array([[0, 0, 0], [0, 2, 1], [3, 3, 0], [0, 0, 1]])
    assert ne.dominant(counts).tolist() == [3, 1, 0, 2]


def test_dominant_code_ignores_unit_not_specified_and_unresolved():
    # columns V01..V22 only: an institution with 5 V23 units and 1 V08 unit is V08, not none
    v23_heavy = np.zeros((1, 24), int)
    v23_heavy[0, 22] = 5  # V23
    v23_heavy[0, 7] = 1  # V08
    assert ne.dominant(v23_heavy[:, :22]).tolist() == [7]
    only_v23 = np.zeros((1, 24), int)
    only_v23[0, 22], only_v23[0, 23] = 4, 1  # V23 and UNRESOLVED
    assert ne.dominant(only_v23[:, :22]).tolist() == [22]


def test_dominant_letters_mark_none_with_a_dash():
    assert ne.dominant_letters(np.array([0, 8, 7]), "ABCDEFGH") == "A-H"
    with pytest.raises(ValueError):
        ne.dominant(np.array([1, 2, 3]))


def test_page_defines_22_distinct_code_colors_in_each_theme():
    # the fault: code colors were generated as light/dark shades of the group color, so codes of
    # one group could not be told apart; the page now carries 22 validated tokens per theme
    import re
    from pathlib import Path

    page = (
        Path(__file__).resolve().parents[1] / "scripts/revision/network_explorer_template.html"
    ).read_text()
    blocks = re.findall(r"((?:\s*--v\d\d: #[0-9a-f]{6};)+)", page)
    themes = [dict(re.findall(r"--v(\d\d): (#[0-9a-f]{6});", b)) for b in blocks]
    themes = [t for t in themes if len(t) == 22]
    assert len(themes) == 3  # light, dark by system setting, dark by explicit choice
    for t in themes:
        assert sorted(t) == [f"{i:02d}" for i in range(1, 23)]
        assert len(set(t.values())) == 22
    assert themes[1] == themes[2]  # both dark blocks agree
