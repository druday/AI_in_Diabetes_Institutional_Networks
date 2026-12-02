"""Manuscript v13: compact Supplementary Tables (scripts/revision/build_si_tables_v13.py).

Uday's request of 1 Dec 2026 (docs/revision/V13_PLAN.md, section B): the SI tables crisp, no
column with one value, no pointer to where a file is kept, no table deleted. Each test comes from
a requirement or from the fault it guards against:

- Reshaping must not lose or invent a value: every value cell of the v12 table is in the v13
  table as often, apart from what is dropped by design (check_values_kept).
- A note may not state a number that v12's note or cells did not hold: the v13 notes are
  rewritten by hand, and a typed number would bypass the saved outputs (check_note_numbers).
- The notes and cells may not point to where a file is kept ("output files", "Supplementary
  Data 8", "revision record"): the fault the first author named in v12.
- A value expected by chance or in equal-size samples stands as a sub-row directly under its
  own measure; one under another measure would be read as that measure's.
- The ROR-only sensitivity analysis is named with its local identifiers left out (his note on
  v12 Table 4, "+local ID?").
- The real v13 build is current (--check) when the saved outputs are present.
"""

import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/revision/build_si_tables_v13.py"
RUN = ROOT / "outputs_v2/analysis_v2_1/institutions_validated/MANIFEST.json"
# the moved paragraphs read the ROR dump (the anchor's 71st affiliation), which a public clone
# does not hold (found by the clean-copy run of the release, 2 Dec 2026)
needs_dump = pytest.mark.skipif(
    not (ROOT / "data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip").is_file(),
    reason="needs the ROR dump v2.16",
)

pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="needs build_si_tables_v13.py")


@pytest.fixture(scope="module")
def m():
    spec = importlib.util.spec_from_file_location("build_si_tables_v13_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class Old:
    """A v12 table as build_si_tables_v12 returns it: a frame and its note."""

    def __init__(self, slug, df, caption):
        self.slug, self.df, self.caption, self.sources, self.title = slug, df, caption, [], "T"


def test_measure_labels_split_into_the_measure_and_the_kind_of_value(m):
    assert m.split_measure("Ties, full period") == ("Ties", "observed")
    assert m.split_measure("Clustering, expected by chance, mean (2.5th–97.5th percentiles)") == (
        "Clustering",
        "chance",
    )
    assert m.split_measure("Institutions, equal-size samples, mean (2.5th–97.5th percentiles)") == (
        "Institutions",
        "sample",
    )
    assert m.split_measure("Publications") == ("Publications", "observed")


def test_values_by_chance_and_in_samples_are_sub_rows_of_their_own_measure(m):
    df = pd.DataFrame(
        {
            "Level": ["Institutions"] * 3,
            "Measure": [
                "In the largest component, % of institutions, full period",
                "In the largest component, % of institutions, expected by chance, mean "
                "(2.5th–97.5th percentiles)",
                "In the largest component, % of institutions, equal-size samples, mean "
                "(2.5th–97.5th percentiles)",
            ],
            "2025": ["86.8", "89.7 (88.7–90.7)", "81.6 (79.5–83.6)"],
        }
    )
    rows = m.level_blocks(df, [("Institutions", "Institutions")], "t")
    assert rows == [
        ["Measure", "2025"],
        ["§ Institutions", ""],
        ["Largest component, %", "86.8"],
        ["› expected by chance", "89.7 (88.7–90.7)"],
        ["› equal-size samples", "81.6 (79.5–83.6)"],
    ]


def test_a_value_by_chance_under_another_measure_stops_the_build(m):
    df = pd.DataFrame(
        {
            "Level": ["Institutions"] * 2,
            "Measure": [
                "Ties, full period",
                "Clustering, expected by chance, mean (2.5th–97.5th percentiles)",
            ],
            "2025": ["1", "0.29 (0.28–0.30)"],
        }
    )
    with pytest.raises(SystemExit, match="does not follow its measure"):
        m.level_blocks(df, [("Institutions", "Institutions")], "t")


def test_a_lost_or_invented_value_stops_the_build(m):
    old = Old("grants", pd.DataFrame({"Country": ["A", "B"], "n": ["10", "20"]}), [])
    good = m.Table("grants", "T", [["Country", "n"], ["A", "10"], ["B", "20"]], [], [])
    m.check_values_kept(old, good)
    lost = m.Table("grants", "T", [["Country", "n"], ["A", "10"], ["B", "21"]], [], [])
    with pytest.raises(SystemExit, match="values lost"):
        m.check_values_kept(old, lost)


def test_a_number_the_v12_note_did_not_hold_stops_the_build(m):
    old = Old("grants", pd.DataFrame({"Country": ["A"], "n": ["4,407"]}), ["Odds ratio 1.013."])
    ok = m.Table("grants", "T", [], ["Odds ratio 1.013 for 4,407 publications."], [])
    m.check_note_numbers(old, ok)
    typed = m.Table("grants", "T", [], ["Odds ratio 1.031."], [])
    with pytest.raises(SystemExit, match="numbers v12 did not"):
        m.check_note_numbers(old, typed)
    # pointers to items are not numbers of the note
    cites = m.Table("grants", "T", [], ["As in Supplementary Fig. 5a and main-text Table 4."], [])
    m.check_note_numbers(old, cites)


@pytest.mark.parametrize(
    "note",
    [
        "Grant reporting by year is in the output files.",
        "The pairs are in Supplementary Data 8.",
        "Every pair is in the revision record.",
    ],
)
def test_a_pointer_to_where_a_file_is_kept_stops_the_build(m, note):
    t = m.Table("grants", "T", [["Country", "n"], ["A", "10"]], [note], [])
    with pytest.raises(SystemExit, match="holds"):
        m.check_cells(t)


def test_a_block_row_with_values_or_a_body_row_with_an_empty_cell_stops_the_build(m):
    with pytest.raises(SystemExit, match="block row"):
        m.check_cells(m.Table("grants", "T", [["C", "n"], ["§ A", "1"], ["x", "2"]], [], []))
    with pytest.raises(SystemExit, match="empty cell"):
        m.check_cells(m.Table("grants", "T", [["C", "n"], ["A", ""]], [], []))


def test_the_ror_only_analysis_names_its_local_identifiers(m):
    assert m.ROR_NEW.startswith(m.ROR_OLD) and "local identifiers" in m.ROR_NEW


@pytest.mark.skipif(not RUN.exists(), reason="needs the saved outputs of the analysis")
def test_the_real_v13_tables_are_current(m):
    if not (m.V13 / m.SI_NAME).exists():
        pytest.skip("needs manuscript_v13/")
    m.main(["--check"])


# The final audit of 1 Dec 2026 found these faults in the paragraphs moved from the removed notes.


@needs_dump
def test_the_codebook_changes_are_not_counted_twice(m):
    """ "45 changes and six clarifications" read as 51 edits; the six are among the 45."""
    text, _ = m.moved()["domains"]
    assert "45 changes, the last six of them clarifications" in text
    assert "45 changes and six" not in text


@needs_dump
@pytest.mark.skipif(not RUN.exists(), reason="needs the saved outputs of the analysis")
def test_the_duplicate_kinds_and_the_anchor_count_are_read_from_their_outputs(m):
    """The limitation points to Supplementary Table 10 for which identifiers the duplicates
    paired, and the anchor's "70 labeled affiliations" hid a 71st that was left out."""
    assert m.duplicate_kinds().endswith("and no ROR record duplicated another (0 of 170)")
    assert "local identifier with a ROR record (22 of 164" in m.duplicate_kinds()
    # the confirmation pass: the 71st, left out, is a miss by its institution's ROR type
    assert m.anchor_left_out() == (
        "the 71st, left out because its broader label depends on its institution's type in "
        "ROR, is by that type a miss for the domains and a match for the earlier labels"
    )
    assert m.MOVED_RECORD.relative_to(ROOT).as_posix() in m.moved_inputs()
    labels, _ = m.moved()["labels"]
    assert "35 of 92 and 13 of 93 items" in labels  # false merges of the two ROR routes
