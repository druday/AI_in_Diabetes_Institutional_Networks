"""D8: the permutation references for domain mixing (plan A5): the paper-level curveball (primary,
deviation D8-1), the unit-level shuffle (secondary) and the within/between-institutions reference
on institution blocks. Each test is built from the fault it guards against. Synthetic tables only;
nothing here reads the labeling run."""

import copy
import hashlib
import importlib.util
import itertools
import json
import math
import os
import shutil
import stat
from dataclasses import replace
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from scipy import stats

from ai_diabetology import analysis_v2_1 as a
from ai_diabetology import mixing_v2_1 as mx

ROOT = Path(__file__).resolve().parents[1]
CFG = yaml.safe_load((ROOT / "config/analysis_v2_1.yaml").read_text())
D = a.DOMAINS


def spec(n: int = 200, seed: int = 20261211) -> mx.PermutationSpec:
    """The unit-level (secondary) reference's settings with n permutations."""
    s = a.settings_from_protocol(CFG)
    return replace(mx.unit_spec_from_settings(s, n), seed=seed)


def cspec(n: int = 200, seed: int = 20261212) -> mx.CurveballSpec:
    """The paper-level (primary) reference's settings (the protocol's burn-in and thinning) with
    n samples."""
    s = a.settings_from_protocol(CFG)
    return replace(mx.paper_spec_from_settings(s, n), seed=seed)


def make(papers: list[dict]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """occ (pmid, unit_id, code), elig (pmid, year) and an institution map (pmid, unit_id,
    institution_id) from papers given as pmid, year, units [(unit_id, code[, institution])]."""
    occ, inst, elig = [], [], []
    for p in papers:
        elig.append({"pmid": p["pmid"], "year": p["year"]})
        for u in p["units"]:
            occ.append({"pmid": p["pmid"], "unit_id": u[0], "code": u[1]})
            inst.append(
                {"pmid": p["pmid"], "unit_id": u[0], "institution_id": u[2] if len(u) > 2 else None}
            )
    return pd.DataFrame(occ), pd.DataFrame(elig), pd.DataFrame(inst)


def windows(*spans: tuple[int, int]) -> pd.DataFrame:
    return pd.DataFrame(
        [{"period": f"{lo}-{hi}", "start_year": lo, "end_year": hi} for lo, hi in spans]
    )


def random_papers(
    seed: int,
    n: int,
    years: tuple[int, int] = (2016, 2025),
    probs: np.ndarray | None = None,
    n_inst: int = 0,
    sizes: tuple[int, int] = (2, 7),
) -> list[dict]:
    """Papers with iid labels (V01-V22, with some V23 and UNRESOLVED units that are not slots) and,
    when n_inst, an institution per unit (some without)."""
    rng = np.random.default_rng(seed)
    codes = [*D, "V23", "UNRESOLVED"]
    if probs is None:
        probs = np.r_[np.full(22, 0.9 / 22), 0.08, 0.02]
    papers = []
    for i in range(n):
        k = int(rng.integers(*sizes))
        units = []
        for j in range(k):
            code = str(rng.choice(codes, p=probs))
            if n_inst:
                inst = None if rng.random() < 0.15 else f"I{int(rng.integers(0, n_inst))}"
                units.append((f"u{i}_{j}", code, inst))
            else:
                units.append((f"u{i}_{j}", code))
        papers.append(
            {"pmid": 1000 + i, "year": int(rng.integers(years[0], years[1] + 1)), "units": units}
        )
    return papers


def brute(stratum: mx.Stratum, labels: np.ndarray, k: int) -> dict[str, np.ndarray]:
    """Pair counts by definition, paper by paper: all, within one institution, between two."""
    out = {kind: np.zeros((k, k), dtype=np.int64) for kind in ("all", "within", "between")}
    for p in range(len(stratum.pmids)):
        idx = np.flatnonzero(stratum.paper == p)
        lab, ins = labels[idx], stratum.institution[idx]
        seen: dict[str, set] = {"all": set(), "within": set(), "between": set()}
        for x, y in combinations(range(len(idx)), 2):
            if lab[x] == lab[y]:
                continue
            pair = (min(lab[x], lab[y]), max(lab[x], lab[y]))
            seen["all"].add(pair)
            if ins[x] >= 0 and ins[y] >= 0:
                seen["within" if ins[x] == ins[y] else "between"].add(pair)
        for kind, pairs in seen.items():
            for i, j in pairs:
                out[kind][i, j] += 1
                out[kind][j, i] += 1
    return out


PAPER_KEYS = ("partner_papers", "papers_with_domain", "span_sum", "span_2plus", "same_pairs")


def paper_level(stratum: mx.Stratum, labels: np.ndarray, k: int = 22) -> dict[str, object]:
    """The paper-level counts by definition, paper by paper: papers on which each label has a
    partner, papers carrying each label, the summed span, papers spanning 2+ labels, and the
    within-paper slot pairs whose two slots carry one label."""
    partner = np.zeros(k, dtype=np.int64)
    papers = np.zeros(k, dtype=np.int64)
    span_sum = span_2plus = same = 0
    for p in range(len(stratum.pmids)):
        lab = labels[stratum.paper == p]
        present, counts = np.unique(lab, return_counts=True)
        papers[present] += 1
        span_sum += len(present)
        if len(present) >= 2:
            partner[present] += 1
            span_2plus += 1
        same += int((counts * (counts - 1) // 2).sum())
    return {
        "partner_papers": partner.tolist(),
        "papers_with_domain": papers.tolist(),
        "span_sum": span_sum,
        "span_2plus": span_2plus,
        "same_pairs": same,
    }


def pooled_ref(papers, n=50, institutions=True, seed=7):
    occ, elig, inst = make(papers)
    slots = mx.slot_table(occ, elig, institutions=inst if institutions else None)
    st = mx.build_strata(slots, elig, windows((2016, 2025)), with_institutions=institutions)[0]
    return st, mx.reference(st, D, spec(n, seed), batch=7)


# --------------------------------------------------------------------------------------
# Slots: what is shuffled
# --------------------------------------------------------------------------------------


def test_a_slot_is_a_deduplicated_v01_v22_occurrence():
    # A unit printed twice on one paper is one slot (the analysis de-duplicates on pmid and
    # unit_id); V23 and procedural units are not slots and never become a domain.
    occ, elig, _ = make(
        [
            {
                "pmid": 1,
                "year": 2020,
                "units": [("u1", "V01"), ("u1", "V01"), ("u2", "V23"), ("u3", "UNRESOLVED")],
            },
            {"pmid": 2, "year": 2020, "units": [("u4", "V04"), ("u5", "UNCLASSIFIED")]},
        ]
    )
    slots = mx.slot_table(occ, elig)
    assert slots[["pmid", "unit_id", "label"]].values.tolist() == [
        [1, "u1", "V01"],
        [2, "u4", "V04"],
    ]


def test_occurrences_outside_the_eligible_papers_are_not_slots():
    occ, elig, _ = make(
        [
            {"pmid": 1, "year": 2020, "units": [("u1", "V01"), ("u2", "V04")]},
            {"pmid": 2, "year": 2020, "units": [("u3", "V01"), ("u4", "V05")]},
        ]
    )
    slots = mx.slot_table(occ, elig.iloc[:1])
    assert set(slots["pmid"]) == {1}


def test_a_unit_occurrence_with_two_codes_and_a_repeated_eligible_pmid_are_refused():
    occ, elig, _ = make([{"pmid": 1, "year": 2020, "units": [("u1", "V01"), ("u1", "V02")]}])
    with pytest.raises(a.GuardError, match="two different codes"):
        mx.slot_table(occ, elig)
    occ, elig, _ = make([{"pmid": 1, "year": 2020, "units": [("u1", "V01")]}])
    with pytest.raises(a.GuardError, match="more than once"):
        mx.slot_table(occ, pd.concat([elig, elig]))


def test_two_units_of_one_domain_make_no_pair():
    # The descriptive count has no self-pairs: two Computing units on one paper are not a pair,
    # and a paper holding a pair counts once however many slots carry it.
    papers = [
        {"pmid": 1, "year": 2020, "units": [("a", "V01"), ("b", "V01")]},
        {
            "pmid": 2,
            "year": 2020,
            "units": [("c", "V01"), ("d", "V01"), ("e", "V04"), ("f", "V04")],
        },
    ]
    st, ref = pooled_ref(papers, institutions=False)
    obs = ref.observed["all"]
    assert obs[0, 3] == obs[3, 0] == 1
    assert obs.sum() == 2 and np.all(np.diag(obs) == 0)
    assert np.all(np.diagonal(ref.perms["all"], axis1=1, axis2=2) == 0)
    rows = mx.pair_rows(ref)
    assert len(rows) == 231 and not (rows["domain_a"] == rows["domain_b"]).any()


def test_observed_counts_equal_the_descriptive_pair_counts():
    # O/E must use the numbers of pair_counts_by_window.csv (analysis_v2_1.domain_pairs).
    papers = random_papers(3, 400)
    occ, elig, _ = make(papers)
    per = windows((2016, 2019), (2020, 2025), (2016, 2025))
    desc = a.domain_pairs(occ, elig, per)["pair_counts_by_window.csv"]
    out = mx.unit_level_reference(occ, elig, per, spec(5))[mx.PAIR_FILE]
    m = out.merge(desc, on=["window", "domain_a", "domain_b"], validate="one_to_one")
    assert len(m) == 3 * 231
    assert (m["observed"] == m["n_papers_pair"]).all()
    assert (m["n_eligible_x"] == m["n_eligible_y"]).all()
    assert m["n_papers_pair"].sum() > 0


# --------------------------------------------------------------------------------------
# The shuffle
# --------------------------------------------------------------------------------------


def test_a_permutation_keeps_each_papers_slots_and_each_domains_frequency():
    papers = random_papers(4, 300)
    occ, elig, _ = make(papers)
    slots = mx.slot_table(occ, elig)
    strata = mx.build_strata(slots, elig, windows((2016, 2019), (2020, 2025), (2016, 2025)))
    for st in strata:
        inside = slots.loc[slots["year"].between(st.start_year, st.end_year)]
        assert len(st.label) == len(inside)
        freq = np.bincount(st.label, minlength=22)
        size = np.bincount(st.paper)
        for lab in mx.draws(st, 20, 1):
            assert np.array_equal(np.bincount(lab, minlength=22), freq)
            assert len(lab) == len(st.paper) and np.array_equal(np.bincount(st.paper), size)
        assert not all(np.array_equal(x, st.label) for x in mx.draws(st, 3, 1))


def test_labels_never_move_between_windows():
    # A period's shuffle keeps its own labels; only the pooled window mixes the periods.
    early = [
        {"pmid": i, "year": 2017, "units": [(f"e{i}a", "V01"), (f"e{i}b", "V02")]}
        for i in range(30)
    ]
    late = [
        {"pmid": 100 + i, "year": 2023, "units": [(f"l{i}a", "V03"), (f"l{i}b", "V04")]}
        for i in range(30)
    ]
    occ, elig, _ = make(early + late)
    out = mx.unit_level_reference(
        occ, elig, windows((2016, 2019), (2020, 2025), (2016, 2025)), spec(100)
    )[mx.PAIR_FILE]
    e = out.loc[out["window"].eq("2016-2019")].set_index(["domain_a", "domain_b"])
    assert e.loc[("V01", "V02"), "expected"] > 0
    assert e.loc[("V01", "V03"), "perm_p975"] == 0 and e.loc[("V02", "V04"), "perm_p975"] == 0
    pooled = out.loc[out["window"].eq("2016-2025")].set_index(["domain_a", "domain_b"])
    assert pooled.loc[("V01", "V03"), "expected"] > 0


def test_the_reference_is_deterministic_with_the_seed():
    papers = random_papers(5, 300)
    occ, elig, _ = make(papers)
    per = windows((2016, 2019), (2020, 2025), (2016, 2025))
    timings: dict[str, float] = {}
    one = mx.unit_level_reference(occ, elig, per, spec(60), batch=1, timings=timings)
    two = mx.unit_level_reference(occ, elig, per, spec(60), batch=17)
    # every table, the strata's too, is the same however the work is batched or timed (timings
    # are kept out of the tables so a re-run gives the same file hashes)
    for name in (mx.PAIR_FILE, mx.HUB_FILE, mx.STRATA_FILE):
        pd.testing.assert_frame_equal(one[name], two[name])
    assert set(timings) == set(per["period"])
    # a window's draws do not depend on the other windows run
    alone = mx.unit_level_reference(occ, elig, windows((2016, 2025)), spec(60))[mx.PAIR_FILE]
    pooled = one[mx.PAIR_FILE].loc[lambda d: d["window"].eq("2016-2025")].reset_index(drop=True)
    pd.testing.assert_frame_equal(alone, pooled)
    other = mx.unit_level_reference(occ, elig, per, spec(60, seed=1))[mx.PAIR_FILE]
    assert not np.allclose(other["expected"], one[mx.PAIR_FILE]["expected"])


def test_the_vectorized_counts_equal_the_definition():
    # The batched matrix product and the reduceat counts must be the per-paper definition, for
    # the observed labels and every permutation, in all three kinds.
    # One-slot papers are included (sizes from 1): their slot is shuffled and enters the papers
    # per domain and the span, never a pair.
    papers = random_papers(6, 150, n_inst=6, sizes=(1, 9))
    st, ref = pooled_ref(papers, n=25)
    assert (np.bincount(st.paper) == 1).any()
    want = brute(st, st.label, 22)
    for kind in ("all", "within", "between"):
        assert np.array_equal(ref.observed[kind], want[kind]), kind
    assert paper_level(st, st.label) == {key: ref.observed[key].tolist() for key in PAPER_KEYS}
    for i, lab in enumerate(mx.draws(st, 25, 7)):
        want = brute(st, lab, 22)
        for kind in ("all", "within", "between"):
            assert np.array_equal(ref.perms[kind][i], want[kind]), (kind, i)
        assert paper_level(st, lab) == {key: ref.perms[key][i].tolist() for key in PAPER_KEYS}
    assert ref.n_slot_pairs == sum(n * (n - 1) // 2 for n in np.bincount(st.paper))


# --------------------------------------------------------------------------------------
# What the reference detects
# --------------------------------------------------------------------------------------


def test_oe_is_about_one_when_labels_are_independent():
    probs = np.r_[np.linspace(1, 4, 22) / np.linspace(1, 4, 22).sum() * 0.95, 0.04, 0.01]
    occ, elig, _ = make(random_papers(8, 3000, probs=probs))
    out = mx.unit_level_reference(occ, elig, windows((2016, 2025)), spec(200))[mx.PAIR_FILE]
    big = out.loc[out["expected"] >= 30]
    assert len(big) > 150
    assert abs(big["oe"].mean() - 1) < 0.02
    assert (out["p_two_sided"] < 0.05).mean() < 0.12
    inside = (out["observed"] >= out["perm_p025"]) & (out["observed"] <= out["perm_p975"])
    assert inside.mean() > 0.88


def test_a_planted_attraction_is_detected():
    rng = np.random.default_rng(9)
    papers = random_papers(9, 2000)
    for p in papers[:500]:  # a quarter of the papers pair Computing with Endocrinology
        p["units"] += [(f"x{p['pmid']}a", "V01"), (f"x{p['pmid']}b", "V04")]
        rng.shuffle(p["units"])
    occ, elig, _ = make(papers)
    out = mx.unit_level_reference(occ, elig, windows((2016, 2025)), spec(200))[mx.PAIR_FILE]
    row = out.set_index(["domain_a", "domain_b"]).loc[("V01", "V04")]
    assert row["oe"] > 1.3 and row["observed"] > row["perm_p975"]
    # observed beyond every permutation: the two-sided p is at its floor, 2 / (n + 1)
    assert row["p_two_sided"] == pytest.approx(2 / 201)
    assert "q_bh" not in out.columns  # no multiplicity adjustment is specified
    assert out.sort_values("oe").iloc[-1][["domain_a", "domain_b"]].tolist() == ["V01", "V04"]


def test_a_prevalent_domain_ranks_first_by_strength_without_being_a_hub():
    # The submitted "principal hub" rested on raw partner counts; a domain that is only common
    # ranks first by strength in most permutations too, with O/E about 1.
    probs = np.r_[np.full(22, 0.7 / 21), 0.0, 0.0]
    probs[7] = 0.3
    probs[:22] = probs[:22] / probs[:22].sum()
    occ, elig, _ = make(random_papers(10, 2000, probs=probs))
    hub = mx.unit_level_reference(occ, elig, windows((2016, 2025)), spec(200))[mx.HUB_FILE]
    row = hub.set_index(["domain", "statistic"]).loc[("V08", "strength")]
    assert row["rank_observed"] == 1
    assert row["share_permutations_ranked_first"] > 0.95
    assert abs(row["oe"] - 1) < 0.05


def test_a_planted_hub_has_strength_above_its_reference():
    # V08 placed on the large, diverse papers: more partners than its frequency explains.
    rng = np.random.default_rng(11)
    papers = []
    for i in range(1500):
        if i % 5 < 3:  # small single-domain papers
            c = str(rng.choice([d for d in D if d != "V08"]))
            units = [(f"u{i}a", c), (f"u{i}b", c)]
        else:
            others = rng.choice([d for d in D if d != "V08"], size=7, replace=False)
            units = [(f"u{i}h", "V08")] + [(f"u{i}_{j}", str(c)) for j, c in enumerate(others)]
        papers.append({"pmid": i + 1, "year": 2020, "units": units})
    occ, elig, _ = make(papers)
    hub = mx.unit_level_reference(occ, elig, windows((2016, 2025)), spec(200))[mx.HUB_FILE]
    row = hub.set_index(["domain", "statistic"]).loc[("V08", "strength")]
    assert row["oe"] > 1.1 and row["observed"] > row["perm_p975"] and row["rank_oe"] == 1


# --------------------------------------------------------------------------------------
# Within and between institutions
# --------------------------------------------------------------------------------------


HAND = [
    {
        "pmid": 1,
        "year": 2020,
        "units": [
            ("u1", "V01", "X"),
            ("u2", "V04", "X"),
            ("u3", "V05", "Y"),
            ("u4", "V01", None),
            ("u5", "V23", "X"),
        ],
    },
    {
        "pmid": 2,
        "year": 2020,
        "units": [("u6", "V01", "X"), ("u7", "V04", "X"), ("u8", "V01", "Y"), ("u9", "V04", "Y")],
    },
    {"pmid": 3, "year": 2020, "units": [("u10", "V02", "X"), ("u11", "V02", "Y")]},
    {"pmid": 4, "year": 2020, "units": [("u12", "V02", "Z"), ("u13", "V03", None)]},
]


def _pairs(m: np.ndarray) -> dict[tuple[str, str], int]:
    i, j = np.nonzero(np.triu(m))
    return {(D[x], D[y]): int(m[x, y]) for x, y in zip(i, j, strict=True)}


@pytest.mark.parametrize("keys", [["pmid", "unit_id"], ["unit_id"]])
def test_within_and_between_pairs_by_hand(keys):
    # Two units of one paper at one institution are a within pair, at two institutions a between
    # pair; a paper counts once per pair and kind; units without an institution enter neither.
    occ, elig, inst = make(HAND)
    if keys == ["unit_id"]:
        inst = inst.drop(columns="pmid")
    slots = mx.slot_table(occ, elig, institutions=inst)
    st = mx.build_strata(slots, elig, windows((2016, 2025)), with_institutions=True)[0]
    ref = mx.reference(st, D, spec(10))
    assert _pairs(ref.observed["all"]) == {
        ("V01", "V04"): 2,
        ("V01", "V05"): 1,
        ("V02", "V03"): 1,
        ("V04", "V05"): 1,
    }
    assert _pairs(ref.observed["within"]) == {("V01", "V04"): 2}
    assert _pairs(ref.observed["between"]) == {
        ("V01", "V04"): 1,
        ("V01", "V05"): 1,
        ("V04", "V05"): 1,
    }
    row = mx.strata_row(ref, 1)
    assert row["n_slots"] == 12 and row["n_slots_without_institution"] == 2
    assert row["n_papers_with_a_slot_without_institution"] == 2
    rows = mx.pair_rows(ref)
    assert set(rows["kind"]) == {"all", "within", "between"} and len(rows) == 3 * 231


def test_institutions_stay_with_their_slots_under_the_permutation():
    # Only labels move: the papers' within and between slot pairs keep their pattern, so a paper
    # whose units are all at one institution never holds a between pair in any permutation.
    papers = [
        {
            "pmid": i,
            "year": 2020,
            "units": [(f"u{i}_{j}", D[(i + j) % 22], "SAME") for j in range(4)],
        }
        for i in range(60)
    ]
    st, ref = pooled_ref(papers, n=40)
    assert ref.perms["between"].sum() == 0 and ref.perms["within"].sum() > 0
    assert np.array_equal(ref.perms["within"], ref.perms["all"])


def test_an_institution_map_with_two_institutions_for_one_occurrence_is_refused():
    occ, elig, inst = make(HAND)
    two = pd.concat([inst, inst.iloc[[0]].assign(institution_id="Q")])
    with pytest.raises(a.GuardError, match="more than one institution"):
        mx.slot_table(occ, elig, institutions=two)
    with pytest.raises(a.GuardError, match="institution_id"):
        mx.slot_table(occ, elig, institutions=inst.drop(columns="institution_id"))


@pytest.mark.parametrize(
    "edit,message",
    [
        (lambda m: m.assign(institution_id=["5", 5.0, *m["institution_id"][2:]]), "must be text"),
        (lambda m: m.assign(institution_id=7), "must be text"),
        (lambda m: m.assign(pmid=[np.nan, *m["pmid"][1:]]), "no pmid or unit_id"),
        (lambda m: m.assign(unit_id=[None, *m["unit_id"][1:]]), "no pmid or unit_id"),
        (lambda m: m.assign(pmid=["x", *m["pmid"][1:]]), "not an integer"),
    ],
)
def test_an_institution_map_with_numeric_ids_or_missing_keys_is_refused(edit, message):
    # review: '5' and 5.0 became two institutions (a within pair read as between), and an NA pmid
    # raised a pandas error instead of a GuardError
    occ, elig, inst = make(HAND)
    with pytest.raises(a.GuardError, match=message):
        mx.slot_table(occ, elig, institutions=edit(inst))
    # text ids, and a map with no institution at all, are accepted
    mx.slot_table(occ, elig, institutions=inst.astype({"institution_id": "string"}))
    none = mx.slot_table(occ, elig, institutions=inst.assign(institution_id=None))
    assert none["institution_id"].isna().all()


# --------------------------------------------------------------------------------------
# Summaries
# --------------------------------------------------------------------------------------


def test_two_sided_p_value():
    perms = np.arange(1, 100, dtype=float)[:, None]  # 99 permutations, 1..99
    assert mx.two_sided_p(np.array([100.0]), perms)[0] == pytest.approx(2 / 100)
    assert mx.two_sided_p(np.array([0.0]), perms)[0] == pytest.approx(2 / 100)
    assert mx.two_sided_p(np.array([50.0]), perms)[0] == 1.0
    assert mx.two_sided_p(np.array([95.0]), perms)[0] == pytest.approx(2 * 6 / 100)
    assert np.isnan(mx.two_sided_p(np.array([np.nan]), perms)[0])
    with_nan = np.r_[perms[:, 0], np.full(10, np.nan)][:, None]
    assert mx.two_sided_p(np.array([100.0]), with_nan)[0] == pytest.approx(2 / 100)


def _hand_ref(observed: np.ndarray, perms: np.ndarray, papers_obs=None, papers_perm=None):
    """A Reference over three labels A, B, C with given pair counts (K x K observed, (n, K, K)
    permuted); partner_papers equal to the strengths, papers per label as given (default 10)."""
    n = perms.shape[0]
    st = mx.Stratum(
        window="2016-2025",
        start_year=2016,
        end_year=2025,
        n_eligible=1,
        pmids=np.array([1]),
        paper=np.zeros(3, dtype=np.int64),
        label=np.arange(3),
        institution=np.full(3, -1),
        with_institutions=False,
    )
    papers_obs = np.full(3, 10) if papers_obs is None else np.asarray(papers_obs)
    papers_perm = np.full((n, 3), 10) if papers_perm is None else np.asarray(papers_perm)
    return mx.Reference(
        stratum=st,
        vocab=("A", "B", "C"),
        kinds=("all",),
        observed={
            "all": observed,
            "partner_papers": observed.sum(axis=1),
            "papers_with_domain": papers_obs,
        },
        perms={
            "all": perms,
            "partner_papers": perms.sum(axis=2),
            "papers_with_domain": papers_perm,
        },
        n_permutations=n,
        seconds=0.0,
    )


# 99 permutations of the A-B count, 1, 4, ..., 9801: mean 328350 / 99 = 3316.67, median 2500;
# numpy's linear interpolation puts the 2.5th percentile at 9 + 0.45 x 7 and the 97.5th at
# 9216 + 0.55 x 193 (a 5th-95th band would be 34.9 and 8854.9)
SQUARES = np.arange(1, 100, dtype=np.int64) ** 2
MEAN, P025, P975 = 328350 / 99, 12.15, 9322.15


def _ab(values) -> np.ndarray:
    values = np.atleast_1d(values)
    co = np.zeros((len(values), 3, 3), dtype=np.int64)
    co[:, 0, 1] = co[:, 1, 0] = values
    return co


def test_expected_is_the_mean_and_the_band_the_2_5th_and_97_5th_percentiles():
    # review: a median for the expectation or a 5th-95th band passed every test; the protocol
    # says the mean over the permutations and the 2.5th and 97.5th percentiles
    ref = _hand_ref(_ab(5000)[0], _ab(SQUARES))
    row = mx.pair_rows(ref).set_index(["domain_a", "domain_b"]).loc[("A", "B")]
    assert row["expected"] == pytest.approx(MEAN)
    assert (row["perm_p025"], row["perm_p975"]) == pytest.approx((P025, P975))
    assert row["oe"] == pytest.approx(5000 / MEAN)
    assert (row["oe_band_low"], row["oe_band_high"]) == pytest.approx((P025 / MEAN, P975 / MEAN))
    mean, lo, hi = mx._band(SQUARES[:, None])
    assert (mean[0], lo[0], hi[0]) == pytest.approx((MEAN, P025, P975))
    assert row["p_two_sided"] == pytest.approx(2 * 30 / 100)  # 29 permutations >= 5000, + 1


def test_hub_expected_and_band_are_the_mean_and_percentiles():
    papers = np.full((99, 3), 10)
    papers[:, 0] = np.r_[np.full(49, 4), np.full(50, 6)]  # A's papers: mean 5.0101..., median 6
    ref = _hand_ref(_ab(5000)[0], _ab(SQUARES), papers_obs=[10, 10, 10], papers_perm=papers)
    hub = mx.hub_rows(ref).set_index(["domain", "statistic"])
    for name in ("strength", "partner_papers"):
        row = hub.loc[("A", name)]
        assert row["expected"] == pytest.approx(MEAN)
        assert (row["perm_p025"], row["perm_p975"]) == pytest.approx((P025, P975))
        assert row["oe"] == pytest.approx(5000 / MEAN)
        papers_oe = 10 / papers[:, 0].mean()
        assert row["oe_relative_to_papers"] == pytest.approx(5000 / MEAN / papers_oe)
    assert hub.loc[("A", "papers_with_domain"), "role"] == "diagnostic"
    assert hub.loc[("A", "papers_with_domain"), "expected"] == pytest.approx(papers[:, 0].mean())
    assert np.isnan(hub.loc[("A", "effective_partners"), "oe_relative_to_papers"])


def test_the_most_balanced_profile_ranks_first_by_max_partner_share():
    # review: max_partner_share was ranked largest first, so rank 1 marked the least balanced
    # domain, the opposite of the submitted claim ("the most balanced profile")
    co = np.zeros((3, 3), dtype=np.int64)
    co[0, 1] = co[1, 0] = co[0, 2] = co[2, 0] = 10
    co[1, 2] = co[2, 1] = 1
    perms = np.stack([co, co, co[[1, 0, 2]][:, [1, 0, 2]]])  # A balanced twice, B once
    hub = mx.hub_rows(_hand_ref(co, perms)).set_index(["domain", "statistic"])
    share = hub.xs("max_partner_share", level="statistic")
    assert share["observed"].tolist() == pytest.approx([0.5, 10 / 11, 10 / 11])
    assert set(share["rank_direction"]) == {"smallest first"}
    assert share["rank_observed"].tolist() == [1, 2, 2]
    assert share["share_permutations_ranked_first"].tolist() == pytest.approx([2 / 3, 1 / 3, 0])
    strength = hub.xs("strength", level="statistic")
    assert set(strength["rank_direction"]) == {"largest first"}
    assert strength["rank_observed"].tolist() == [1, 2, 2]


def test_a_statistic_equal_in_every_permutation_is_flagged_constant():
    # review: n_partners was 21 observed and expected for every domain (p = 1, every domain
    # "first" in every permutation), with nothing saying it carries no information
    occ, elig, _ = make(random_papers(16, 1500, sizes=(6, 12)))
    hub = mx.unit_level_reference(occ, elig, windows((2016, 2025)), spec(30))[mx.HUB_FILE]
    n_partners = hub.loc[hub["statistic"].eq("n_partners")]
    assert (n_partners["observed"] == 21).all() and n_partners["constant"].all()
    assert (n_partners["p_two_sided"] == 1).all()
    assert not hub.loc[hub["statistic"].eq("strength"), "constant"].any()
    assert not mx._constant(np.array([np.nan]), np.full((3, 1), np.nan))[0]


def test_the_diagnostics_show_units_of_one_domain_clustering_on_papers():
    # review: shuffling single occurrences spreads units of one domain, clustered on papers,
    # across papers, so a domain's pair O/E reflects that clustering; the diagnostics show it
    papers = [
        {
            "pmid": i,
            "year": 2020,
            "units": [(f"u{i}_{j}", D[i % 11]) for j in range(3)] + [(f"u{i}_x", D[11 + i % 11])],
        }
        for i in range(400)
    ]
    occ, elig, _ = make(papers)
    out = mx.unit_level_reference(occ, elig, windows((2016, 2025)), spec(50))
    row = out[mx.STRATA_FILE].iloc[0]
    assert row["mean_span_observed"] == 2 and row["mean_span_expected"] > 3
    assert row["same_label_slot_pair_share_observed"] == pytest.approx(0.5)
    assert row["same_label_slot_pair_share_expected"] < 0.2
    assert row["n_papers_span_2plus_observed"] == 400 and row["n_slot_pairs"] == 400 * 6
    hub = out[mx.HUB_FILE].set_index(["domain", "statistic"])
    # V01 sits three times on each of its papers: under the shuffle it reaches far more papers
    assert hub.loc[("V01", "papers_with_domain"), "oe"] < 0.5
    assert hub.loc[("V12", "papers_with_domain"), "oe"] > 0.9


def test_the_rng_key_is_the_seed_with_the_window_years():
    # review: dropping the years from the key (one stream for every window) or a seed off by one
    # passed every test, and strata_by_window.csv wrote its key apart from the one used
    occ, elig, _ = make(random_papers(14, 120))
    slots = mx.slot_table(occ, elig)
    one, other = mx.build_strata(slots, elig, windows((2016, 2025), (2015, 2025)))
    assert np.array_equal(one.label, other.label)  # the same slots, another window
    assert mx.rng_key(99, one) == [99, 2016, 2025]
    first = next(mx.draws(one, 1, 99))
    assert np.array_equal(first, np.random.default_rng([99, 2016, 2025]).permutation(one.label))
    assert not np.array_equal(first, next(mx.draws(other, 1, 99)))
    ref = mx.reference(one, D, spec(3, 99))
    assert np.array_equal(ref.perms["all"][0], mx._Counter(one, 22).all_pairs(first)[0])
    assert mx.strata_row(ref, 99)["rng_key"] == "[99, 2016, 2025]"


def test_hub_statistics_by_hand():
    co = np.zeros((3, 3))
    co[0, 1] = co[1, 0] = 6
    co[0, 2] = co[2, 0] = 2
    h = mx.hub_statistics(co, np.array([7, 6, 2]))
    assert h["strength"].tolist() == [8, 6, 2]
    assert h["n_partners"].tolist() == [2, 1, 1]
    assert h["effective_partners"][0] == pytest.approx(64 / 40)
    assert h["max_partner_share"][0] == pytest.approx(6 / 8)
    assert h["partner_papers"].tolist() == [7, 6, 2]
    empty = mx.hub_statistics(np.zeros((2, 2)), None)
    assert np.isnan(empty["effective_partners"]).all() and "partner_papers" not in empty


def test_hub_rows_cover_every_domain_and_statistic():
    occ, elig, _ = make(random_papers(12, 200))
    hub = mx.unit_level_reference(occ, elig, windows((2016, 2025)), spec(30))[mx.HUB_FILE]
    assert len(hub) == 22 * (len(mx.HUB_STATISTICS) + len(mx.HUB_DIAGNOSTICS))
    assert set(hub.loc[hub["role"].eq("diagnostic"), "statistic"]) == set(mx.HUB_DIAGNOSTICS)
    pp = hub.loc[hub["statistic"].eq("partner_papers")].set_index("domain")["observed"]
    papers = mx.slot_table(occ, elig).groupby("pmid")["label"].agg(set)
    want = {d: sum(1 for s in papers if d in s and len(s) >= 2) for d in D}
    assert pp.to_dict() == pytest.approx(want)
    pw = hub.loc[hub["statistic"].eq("papers_with_domain")].set_index("domain")["observed"]
    assert pw.to_dict() == pytest.approx({d: sum(1 for s in papers if d in s) for d in D})
    # O/E relative to the papers O/E only for the count statistics
    rel = hub.dropna(subset=["oe_relative_to_papers"])["statistic"]
    assert set(rel) == set(mx.RELATIVE_TO_PAPERS)


def test_a_code_map_counts_pairs_on_groups():
    # s09-style labels: V01 and V02 are both group A, so a paper with only those holds no pair.
    groups = {g: tuple(c) for g, c in CFG["groups"].items()}
    cmap = a.group_code_map(groups)
    occ, elig, _ = make(
        [
            {"pmid": 1, "year": 2020, "units": [("a", "V01"), ("b", "V02")]},
            {"pmid": 2, "year": 2020, "units": [("c", "V01"), ("d", "V04")]},
        ]
    )
    vocab = sorted(groups)
    out = mx.unit_level_reference(
        occ, elig, windows((2016, 2025)), spec(10), vocab=vocab, code_map=cmap
    )[mx.PAIR_FILE]
    assert len(out) == len(vocab) * (len(vocab) - 1) // 2
    assert out.loc[out["observed"] > 0, ["domain_a", "domain_b"]].values.tolist() == [["A", "B"]]
    with pytest.raises(a.GuardError, match="no label"):
        mx.slot_table(occ, elig, vocab, {"V01": "A"})
    with pytest.raises(a.GuardError, match="outside the vocabulary"):
        mx.slot_table(occ, elig, ["A"], cmap)


# --------------------------------------------------------------------------------------
# The paper-level reference (primary, deviation D8-1): the curveball
# --------------------------------------------------------------------------------------


def independent_papers(
    seed: int,
    n: int,
    probs: np.ndarray,
    units: tuple[int, int] = (1, 2),
    years: tuple[int, int] = (2016, 2025),
) -> list[dict]:
    """Papers whose domain sets are drawn independently (domain d present with probability
    probs[d], at least one), each present domain carried by a number of units drawn from
    [units[0], units[1]) (more than one: units of one domain clustering on a paper); a V23 unit
    is added to a paper with a single unit."""
    rng = np.random.default_rng(seed)
    papers = []
    for i in range(n):
        present = np.flatnonzero(rng.random(22) < probs)
        while not len(present):
            present = np.flatnonzero(rng.random(22) < probs)
        u = [(f"u{i}_{d}_{j}", D[d]) for d in present for j in range(int(rng.integers(*units)))]
        if len(u) < 2:
            u.append((f"u{i}_x", "V23"))
        rng.shuffle(u)
        papers.append(
            {"pmid": 1000 + i, "year": int(rng.integers(years[0], years[1] + 1)), "units": u}
        )
    return papers


PROBS = np.linspace(0.06, 0.3, 22)


def paper_rows(papers: list[dict], window: tuple[int, int] = (2016, 2025)) -> mx.PaperStratum:
    occ, elig, _ = make(papers)
    slots = mx.slot_table(occ, elig)
    return mx.paper_stratum(mx.build_strata(slots, elig, windows(window))[0], 22)


def margins(masks, k: int = 22) -> tuple[list[int], list[int]]:
    """Row sums and column sums of a matrix given as row bitmasks."""
    bits = (np.asarray(list(masks), dtype=np.int64)[:, None] >> np.arange(k)) & 1
    return bits.sum(axis=1).tolist(), bits.sum(axis=0).tolist()


def test_a_trade_pools_the_unshared_domains_and_keeps_each_rows_count():
    # V01+V02 and V01+V03: V01 shared stays; the pool {V02, V03} is split one each
    assert mx.trade(0b011, 0b101, 0) == (0b011, 0b101)
    assert mx.trade(0b011, 0b101, 1) == (0b101, 0b011)
    assert mx.trade(0b011, 0b101, 3) == (0b101, 0b011)  # the index modulo the two subsets
    # a pool of four, two each: the six subsets in combinations order, each row keeping two
    got = [mx.trade(0b0011, 0b1100, r) for r in range(6)]
    assert [x for x, _ in got] == [0b0011, 0b0101, 0b1001, 0b0110, 0b1010, 0b1100]
    assert all(x | y == 0b1111 and not x & y and x.bit_count() == 2 for x, y in got)


def test_a_trade_between_rows_that_share_all_domains_changes_nothing():
    for r in range(12):
        assert mx.trade(0b0110, 0b0110, r) == (0b0110, 0b0110)
        assert mx.trade(0b0111, 0b0011, r) == (0b0111, 0b0011)  # one row inside the other
        assert mx.trade(0b0011, 0b0111, r) == (0b0011, 0b0111)
    rows = [0b101] * 6 + [0b1]
    chain = mx.Curveball(rows, np.random.default_rng(1))
    chain.run(500)
    assert chain.rows == rows and chain.trades == 500 and chain.swaps == 0


def test_row_and_column_sums_are_kept_after_every_trade_and_in_every_sample():
    st = paper_rows(independent_papers(2, 40, PROBS))
    want = margins(st.rows)
    chain = mx.Curveball(st.rows, np.random.default_rng(3))
    for _ in range(400):
        chain.run(1)
        assert margins(chain.rows) == want
    assert chain.swaps > 100 and chain.rows != st.rows.tolist()
    seen = set()
    for sample in mx.Curveball(st.rows, np.random.default_rng(4)).samples(30, 20, 5):
        assert margins(sample) == want
        seen.add(tuple(sample.tolist()))
    assert len(seen) == 30


def test_the_chains_loop_is_the_trade_definition():
    # run() inlines trade() with a cache of subset tables; trade by trade they must agree,
    # including pools too large to tabulate (two complementary rows of eleven domains)
    st = paper_rows(independent_papers(5, 30, PROBS))
    rows = [*st.rows.tolist(), (1 << 11) - 1, ((1 << 22) - 1) ^ ((1 << 11) - 1)]
    chain = mx.Curveball(rows, np.random.default_rng(8))
    chain.run(5000)
    first, second, index = mx.Curveball(rows, np.random.default_rng(8)).draw(5000)
    want = list(rows)
    for i, j, r in zip(first, second, index, strict=True):
        assert i != j
        want[i], want[j] = mx.trade(want[i], want[j], r)
    assert chain.rows == want


def test_unranking_follows_the_combinations_order(monkeypatch):
    for m in range(9):
        for k in range(m + 1):
            ranks = [mx.unrank_combination(m, k, r) for r in range(math.comb(m, k))]
            assert ranks == list(combinations(range(m), k))
    with pytest.raises(IndexError):
        mx.unrank_combination(4, 2, 6)
    pool = 0b1011_0110_1101
    lazy = mx.subset_masks(pool, 4)  # comb(8, 4) = 70 subsets: built when drawn
    assert isinstance(lazy, mx._Unranked) and len(lazy) == 70
    monkeypatch.setattr(mx, "SUBSET_TABLE_MAX", 10**6)
    table = mx.subset_masks(pool, 4)
    assert isinstance(table, tuple) and list(lazy) == list(table)
    # the table size never changes a chain
    st = paper_rows(independent_papers(6, 40, PROBS))
    big = mx.Curveball(st.rows, np.random.default_rng(9))
    big.run(3000)
    monkeypatch.setattr(mx, "SUBSET_TABLE_MAX", 1)
    small = mx.Curveball(st.rows, np.random.default_rng(9))
    small.run(3000)
    assert big.rows == small.rows


def test_burn_in_and_thinning_are_counted_in_trades():
    # the protocol: 20 x n_rows trades before the first sample, 5 x n_rows between samples
    rows = paper_rows(independent_papers(7, 7, PROBS)).rows
    assert len(rows) == 7
    chain = mx.Curveball(rows, np.random.default_rng(2))
    at = [chain.trades for _ in chain.samples(4, 20, 5)]
    assert at == [140, 175, 210, 245]
    sp = cspec(4)
    assert (sp.burn_in_trades_per_row, sp.thin_trades_per_row) == (20, 5)
    assert mx.chain_trades(7, sp) == 245
    assert mx.chain_trades(10, cspec(1000)) == 10 * (20 + 5 * 999)
    st = paper_rows(independent_papers(7, 7, PROBS))
    ref = mx.paper_reference(st, D, sp)
    assert ref.chain["burn_in_trades"] == 140 and ref.chain["thin_trades"] == 35
    assert ref.chain["n_trades"] == 245 and 0 < ref.chain["n_trades_with_a_swap"] <= 245
    # one row cannot trade: no trade is made and every sample is the observed matrix
    # the matrix holds at most 22 labels, so the subset index's modulo bias stays below 2**-42
    assert mx.MAX_LABELS == 22 and math.comb(22, 11) < 2**20 and mx.SUBSET_INDEX_BOUND == 2**62
    wide = mx.Stratum(
        "w",
        2016,
        2025,
        1,
        np.array([1]),
        np.zeros(1, np.int64),
        np.array([22]),
        np.array([-1]),
        False,
    )
    with pytest.raises(a.GuardError, match="at most 22 labels"):
        mx.paper_stratum(wide, 23)
    alone = mx.Curveball([0b11], np.random.default_rng(1))
    assert all(s.tolist() == [0b11] for s in alone.samples(3, 20, 5)) and alone.trades == 0
    assert mx.chain_trades(1, sp) == 0


def _all_matrices(row_sums, col_sums) -> list[tuple[int, ...]]:
    """Every 0/1 matrix with these margins, as tuples of row bitmasks."""
    k = len(col_sums)
    options = [[m for m in range(1 << k) if m.bit_count() == r] for r in row_sums]
    return [
        rows
        for rows in itertools.product(*options)
        if [sum(m >> j & 1 for m in rows) for j in range(k)] == list(col_sums)
    ]


@pytest.mark.parametrize(
    "row_sums,col_sums", [((2, 2, 1, 1), (2, 1, 2, 1)), ((1, 2, 2, 3), (2, 2, 2, 2))]
)
def test_the_chain_samples_matrices_with_fixed_margins_uniformly(row_sums, col_sums, monkeypatch):
    # Strona et al. 2014: the curveball samples the matrices with given margins uniformly. With
    # the protocol's burn-in and thinning, every 4 x 4 matrix with these margins is sampled about
    # equally often (chi-square, fixed seed).
    mats = _all_matrices(row_sums, col_sums)
    assert len(mats) > 30
    index = {m: i for i, m in enumerate(mats)}

    def frequencies() -> np.ndarray:
        counts = np.zeros(len(mats))
        chain = mx.Curveball(mats[0], np.random.default_rng([20261212, 1, 1]))
        for sample in chain.samples(60 * len(mats), 20, 5):
            counts[index[tuple(sample.tolist())]] += 1
        return counts

    counts = frequencies()
    assert counts.min() > 0 and stats.chisquare(counts).pvalue > 0.01
    # the test has power: a trade that always hands the first row the first subset is biased
    monkeypatch.setattr(mx, "SUBSET_INDEX_BOUND", 1)
    assert stats.chisquare(frequencies()).pvalue < 1e-6


def test_the_paper_level_reference_is_deterministic_and_each_window_has_its_stream():
    occ, elig, _ = make(random_papers(5, 300))
    per = windows((2016, 2019), (2020, 2025), (2016, 2025))
    timings: dict[str, float] = {}
    one = mx.paper_level_reference(occ, elig, per, cspec(30), batch=1, timings=timings)
    two = mx.paper_level_reference(occ, elig, per, cspec(30), batch=7)
    for name in (mx.PAIR_FILE, mx.HUB_FILE, mx.STRATA_FILE, mx.MIXING_FILE):
        pd.testing.assert_frame_equal(one[name], two[name])
    assert set(timings) == set(per["period"])
    assert one[mx.STRATA_FILE]["rng_key"].tolist() == [
        "[20261212, 2016, 2019]",
        "[20261212, 2020, 2025]",
        "[20261212, 2016, 2025]",
    ]
    # a window's samples do not depend on the other windows run
    alone = mx.paper_level_reference(occ, elig, windows((2016, 2025)), cspec(30))[mx.PAIR_FILE]
    pooled = one[mx.PAIR_FILE].loc[lambda d: d["window"].eq("2016-2025")].reset_index(drop=True)
    pd.testing.assert_frame_equal(alone, pooled)
    other = mx.paper_level_reference(occ, elig, per, cspec(30, seed=1))[mx.PAIR_FILE]
    assert not np.allclose(other["expected"], one[mx.PAIR_FILE]["expected"])
    # the same rows in another window (no 2015 papers) are another stream
    same, shifted = mx.paper_level_reference(
        occ, elig, windows((2016, 2025), (2015, 2025)), cspec(30)
    )[mx.PAIR_FILE].groupby("window", sort=False)["expected"]
    assert not np.allclose(same[1].to_numpy(), shifted[1].to_numpy())
    # the first sample is the chain from default_rng([seed, 2016, 2025]) after the burn-in
    st = paper_rows(random_papers(5, 300))
    chain = mx.Curveball(st.rows, np.random.default_rng([20261212, 2016, 2025]))
    first = next(chain.samples(1, 20, 5))
    ref = mx.paper_reference(st, D, cspec(3))
    assert np.array_equal(ref.perms["all"][0], mx.mask_counts(first[None, :], 22)["all"][0])


def test_paper_level_observed_counts_equal_the_descriptive_pair_counts():
    # O/E must use the numbers of pair_counts_by_window.csv and partner_profiles_by_window.csv
    papers = random_papers(3, 400, sizes=(1, 9))
    occ, elig, _ = make(papers)
    per = windows((2016, 2019), (2020, 2025), (2016, 2025))
    desc = a.domain_pairs(occ, elig, per)
    out = mx.paper_level_reference(occ, elig, per, cspec(5))
    keys = ["window", "domain_a", "domain_b"]
    m = out[mx.PAIR_FILE].merge(desc["pair_counts_by_window.csv"], on=keys, validate="one_to_one")
    assert len(m) == 3 * 231 and m["n_papers_pair"].sum() > 0
    assert (m["observed"] == m["n_papers_pair"]).all()
    assert (m["n_eligible_x"] == m["n_eligible_y"]).all()
    assert set(out[mx.PAIR_FILE]["reference"]) == {"paper_level"}
    hub = out[mx.HUB_FILE].set_index(["window", "domain", "statistic"])["observed"]
    for r in m.itertuples():
        assert hub[(r.window, r.domain_a, "papers_with_domain")] == r.n_papers_a
    prof = desc["partner_profiles_by_window.csv"].drop_duplicates(["window", "domain"])
    for r in prof.itertuples():
        assert hub[(r.window, r.domain, "partner_papers")] == r.n_multidomain_papers_with_domain
    # the unit-level reference has the same observed counts
    unit = mx.unit_level_reference(occ, elig, per, spec(3))[mx.PAIR_FILE]
    assert unit["observed"].tolist() == out[mx.PAIR_FILE]["observed"].tolist()
    # the rows: eligible papers with a V01-V22 slot, spans kept (one-domain papers included)
    st = paper_rows(papers)
    spans = [len({u[1] for u in p["units"]} & set(D)) for p in papers]
    assert len(st.rows) == sum(s > 0 for s in spans)
    assert sorted(margins(st.rows)[0]) == sorted(s for s in spans if s > 0)


def test_paper_level_oe_is_about_one_when_domains_are_independent():
    occ, elig, _ = make(independent_papers(8, 1500, PROBS))
    out = mx.paper_level_reference(occ, elig, windows((2016, 2025)), cspec(100))[mx.PAIR_FILE]
    big = out.loc[out["expected"] >= 30]
    assert len(big) > 120
    assert abs(big["oe"].mean() - 1) < 0.02
    assert (out["p_two_sided"] < 0.05).mean() < 0.1
    inside = (out["observed"] >= out["perm_p025"]) & (out["observed"] <= out["perm_p975"])
    assert inside.mean() > 0.9


def test_a_planted_attraction_is_detected_at_paper_level():
    papers = independent_papers(9, 1500, PROBS * 0.8)
    for p in papers[:375]:  # a quarter of the papers pair Computing with Endocrinology
        have = {u[1] for u in p["units"]}
        p["units"] += [(f"x{p['pmid']}{c}", c) for c in ("V01", "V04") if c not in have]
    occ, elig, _ = make(papers)
    out = mx.paper_level_reference(occ, elig, windows((2016, 2025)), cspec(100))[mx.PAIR_FILE]
    row = out.set_index(["domain_a", "domain_b"]).loc[("V01", "V04")]
    assert row["oe"] > 1.3 and row["observed"] > row["perm_p975"]
    assert row["p_two_sided"] == pytest.approx(2 / 101)  # beyond every sample: the floor
    assert out.sort_values("oe").iloc[-1][["domain_a", "domain_b"]].tolist() == ["V01", "V04"]


def test_units_of_one_domain_clustering_on_papers_are_not_read_as_repulsion_at_paper_level():
    # The fault that motivated D8-1: on the audited labels, units of one domain cluster on papers
    # (27.5% of within-paper unit pairs share a domain, 7.0% after the unit-level shuffle), so
    # 212 of 231 pooled pairs fell below the unit-level band. Here the papers' domain sets are
    # independent and each domain sits on one to five units of its paper: the unit-level
    # reference puts most pairs below its band, the paper-level reference does not.
    occ, elig, _ = make(independent_papers(9, 1200, PROBS * 0.8, units=(1, 6)))
    w = windows((2016, 2025))
    paper = mx.paper_level_reference(occ, elig, w, cspec(100))
    unit = mx.unit_level_reference(occ, elig, w, spec(100))

    def below(tables):
        p = tables[mx.PAIR_FILE]
        p = p.loc[p["expected"] >= 5]
        return (p["observed"] < p["perm_p025"]).mean(), p["oe"].mean()

    unit_below, unit_oe = below(unit)
    paper_below, paper_oe = below(paper)
    assert unit_below > 0.8 and unit_oe < 0.5
    assert paper_below < 0.05 and abs(paper_oe - 1) < 0.03
    us, ps = unit[mx.STRATA_FILE].iloc[0], paper[mx.STRATA_FILE].iloc[0]
    # the unit-level shuffle spreads the clustered units; the paper-level reference keeps spans
    assert us["same_label_slot_pair_share_observed"] > 3 * us["same_label_slot_pair_share_expected"]
    assert us["mean_span_expected"] > us["mean_span_observed"] + 1
    assert ps["mean_span_expected"] == pytest.approx(ps["mean_span_observed"])
    assert ps["n_papers_span_2plus_expected"] == ps["n_papers_span_2plus_observed"]
    # unchanged by construction: a convention, so the expected column is empty (review)
    assert np.isnan(ps["same_label_slot_pair_share_expected"])
    assert ps["same_label_slot_pair_share_observed"] == us["same_label_slot_pair_share_observed"]
    assert ps["same_label_share_under_reference"] == mx.SAME_LABEL_UNDER_PAPER_LEVEL


def test_each_domains_papers_are_fixed_by_the_margins_and_flagged_constant():
    probs = PROBS.copy()
    probs[21] = 0  # V22 on no paper
    occ, elig, _ = make(independent_papers(11, 600, probs))
    out = mx.paper_level_reference(occ, elig, windows((2016, 2025)), cspec(40))
    hub = out[mx.HUB_FILE]
    papers = hub.loc[hub["statistic"].eq("papers_with_domain")]
    assert papers["constant"].all() and (papers["observed"] == papers["expected"]).all()
    assert (papers["p_two_sided"] == 1).all() and (papers["oe"].dropna() == 1).all()
    assert not hub.loc[hub["statistic"].eq("strength"), "constant"].all()
    for name in mx.RELATIVE_TO_PAPERS:
        rows = hub.loc[hub["statistic"].eq(name)].dropna(subset=["oe"])
        assert np.allclose(rows["oe_relative_to_papers"], rows["oe"])
    pairs = out[mx.PAIR_FILE].set_index(["domain_a", "domain_b"])
    assert pairs.loc[("V01", "V22"), "constant"] and pairs.loc[("V01", "V22"), "expected"] == 0
    assert not pairs.loc[("V20", "V21"), "constant"]


def _hand_paper_ref(perms: np.ndarray, observed: np.ndarray) -> mx.Reference:
    """A paper-level Reference over three labels with given pair counts."""
    st = mx.PaperStratum(
        window="2016-2025",
        start_year=2016,
        end_year=2025,
        n_eligible=1,
        pmids=np.array([1]),
        rows=np.array([0b111]),
        n_slots=np.ones(3, dtype=np.int64),
        n_slot_pairs=3,
        same_pairs=0,
    )
    n = perms.shape[0]
    return mx.Reference(
        stratum=st,
        vocab=("A", "B", "C"),
        kinds=("all",),
        observed={
            "all": observed,
            "partner_papers": observed.sum(axis=1),
            "papers_with_domain": np.full(3, 10),
            "span_sum": np.int64(3),
            "span_2plus": np.int64(1),
            "same_pairs": np.int64(0),
        },
        perms={
            "all": perms,
            "partner_papers": perms.sum(axis=2),
            "papers_with_domain": np.full((n, 3), 10),
            "span_sum": np.full(n, 3),
            "span_2plus": np.full(n, 1),
            "same_pairs": np.zeros(n, dtype=np.int64),
        },
        n_permutations=n,
        seconds=0.0,
        reference=mx.PAPER_LEVEL,
    )


def test_paper_level_expected_columns_are_computed_from_the_samples_or_left_empty():
    # review: the paper-level same-label 'expected' share was the observed one filled in by
    # convention, beside expected columns computed from the samples, and could not be told apart.
    # Filled expected columns follow the samples; the conventional one is NaN whatever the samples.
    perms = np.zeros((4, 3, 3), dtype=np.int64)
    ref = _hand_paper_ref(perms, np.zeros((3, 3), dtype=np.int64))
    ref.perms["span_sum"] = np.array([2, 4, 6, 8])
    ref.perms["span_2plus"] = np.array([0, 1, 1, 0])
    ref.perms["same_pairs"] = np.full(4, 3)  # ignored: the share is not a sampled quantity
    row = mx.paper_strata_row(ref, 7)
    assert row["mean_span_observed"] == 3 and row["mean_span_expected"] == 5
    assert row["n_papers_span_2plus_expected"] == 0.5
    assert row["same_label_slot_pair_share_observed"] == 0
    assert np.isnan(row["same_label_slot_pair_share_expected"])
    assert "expected column is left empty" in row["same_label_share_under_reference"]
    # and the reference draws no samples of it
    papers = independent_papers(5, 80, PROBS, units=(1, 4))
    one = mx.paper_reference(paper_rows(papers), D, cspec(3))
    assert "same_pairs" not in one.perms and one.observed["same_pairs"] == one.stratum.same_pairs
    occ, elig, _ = make(papers)
    st = mx.paper_level_reference(occ, elig, windows((2016, 2025)), cspec(5))[mx.STRATA_FILE]
    assert st["same_label_slot_pair_share_observed"].gt(0).all()
    assert st["same_label_slot_pair_share_expected"].isna().all()
    for col in ("mean_span_expected", "n_papers_span_2plus_expected"):
        assert st[col].notna().all()


def test_paper_level_expected_band_and_p_by_hand():
    # the same statistics as the unit-level reference, against the curveball's samples
    ref = _hand_paper_ref(_ab(SQUARES), _ab(5000)[0])
    row = mx.pair_rows(ref).set_index(["domain_a", "domain_b"]).loc[("A", "B")]
    assert row["reference"] == "paper_level"
    assert row["expected"] == pytest.approx(MEAN)
    assert (row["perm_p025"], row["perm_p975"]) == pytest.approx((P025, P975))
    assert row["oe"] == pytest.approx(5000 / MEAN)
    assert (row["oe_band_low"], row["oe_band_high"]) == pytest.approx((P025 / MEAN, P975 / MEAN))
    assert row["p_two_sided"] == pytest.approx(2 * 30 / 100) and not row["constant"]
    hub = mx.hub_rows(ref).set_index(["domain", "statistic"])
    assert hub.loc[("A", "strength"), "expected"] == pytest.approx(MEAN)
    assert hub.loc[("A", "papers_with_domain"), "constant"]
    assert hub.loc[("A", "strength"), "oe_relative_to_papers"] == pytest.approx(5000 / MEAN)


def test_the_mixing_check_by_hand():
    # pairs expected on at least 10 publications: the first floor(n / 2) samples against the rest
    co = np.zeros((5, 3, 3), dtype=np.int64)
    co[:, 0, 1] = co[:, 1, 0] = [10, 12, 14, 16, 18]  # halves 11 and 16, all 14
    co[:, 0, 2] = co[:, 2, 0] = [1, 2, 3, 4, 5]  # expected 3: not checked
    co[:, 1, 2] = co[:, 2, 1] = 20  # no difference
    ref = _hand_paper_ref(co, co[0])
    check = mx.mixing_check_rows(ref).set_index(["domain_a", "domain_b"])
    assert set(check.index) == {("A", "B"), ("B", "C")}
    ab = check.loc[("A", "B")]
    assert (ab["expected"], ab["expected_first_half"], ab["expected_second_half"]) == (14, 11, 16)
    assert ab["relative_difference"] == pytest.approx(5 / 14)
    assert (ab["n_first_half"], ab["n_second_half"]) == (2, 3)
    assert check.loc[("B", "C"), "relative_difference"] == 0
    row = mx.paper_strata_row(ref, 1)
    assert row["mixing_check_n_pairs"] == 2 and row["mixing_check_max_pair"] == "A-B"
    assert row["mixing_check_max_relative_difference"] == pytest.approx(5 / 14)
    # at the threshold itself the pair is checked
    edge = co.copy()
    edge[:, 0, 2] = edge[:, 2, 0] = 10
    assert ("A", "C") in set(
        mx.mixing_check_rows(_hand_paper_ref(edge, edge[0]))
        .set_index(["domain_a", "domain_b"])
        .index
    )
    # on real chains the halves agree closely
    occ, elig, _ = make(independent_papers(12, 800, PROBS))
    out = mx.paper_level_reference(occ, elig, windows((2016, 2025)), cspec(100))
    mix = out[mx.MIXING_FILE]
    assert len(mix) > 50 and (mix["expected"] >= 10).all()
    assert out[mx.STRATA_FILE].iloc[0]["mixing_check_max_relative_difference"] == pytest.approx(
        mix["relative_difference"].max()
    )
    # 50 samples a half: the halves differ by sampling noise only (a few percent, at most about
    # a fifth for the pairs expected on about 10 publications)
    assert mix["relative_difference"].median() < 0.05 and mix["relative_difference"].max() < 0.25


# --------------------------------------------------------------------------------------
# The within/between-institutions reference (institution blocks; run after L3)
# --------------------------------------------------------------------------------------


def test_institution_blocks_by_hand():
    # A block is the distinct domains of one institution's units on one publication; a pair inside
    # a block is a within pair, a pair across two blocks of a publication a between pair; units
    # without an institution are in no block. The observed counts are the unit-level ones.
    occ, elig, inst = make(HAND)
    slots = mx.slot_table(occ, elig, institutions=inst)
    st = mx.build_block_strata(slots, elig, windows((2016, 2025)))[0]
    bit = {d: 1 << i for i, d in enumerate(D)}
    assert st.pmids.tolist() == [1, 2, 3, 4]
    assert st.block_paper.tolist() == [0, 0, 1, 1, 2, 2, 3]
    assert st.rows.tolist() == [
        bit["V01"] | bit["V04"],  # paper 1, X
        bit["V05"],  # paper 1, Y (its V01 unit has no institution)
        bit["V01"] | bit["V04"],  # paper 2, X
        bit["V01"] | bit["V04"],  # paper 2, Y
        bit["V02"],
        bit["V02"],
        bit["V02"],  # paper 4, Z (its V03 unit has no institution)
    ]
    assert st.n_slots_without_institution == 2 and st.n_papers_with_a_slot_without_institution == 2
    ref = mx.block_reference(st, D, cspec(20))
    assert _pairs(ref.observed["within"]) == {("V01", "V04"): 2}
    assert _pairs(ref.observed["between"]) == {
        ("V01", "V04"): 1,
        ("V01", "V05"): 1,
        ("V04", "V05"): 1,
    }
    unit_st = mx.build_strata(slots, elig, windows((2016, 2025)), with_institutions=True)[0]
    unit = mx.reference(unit_st, D, spec(3))
    for kind in ("within", "between"):
        assert np.array_equal(ref.observed[kind], unit.observed[kind])
    rows = mx.pair_rows(ref)
    assert set(rows["kind"]) == {"within", "between"} and len(rows) == 2 * 231
    assert set(rows["reference"]) == {"institution_blocks"}
    row = mx.block_strata_row(ref, 20261212)
    assert (row["n_blocks"], row["n_publications_with_blocks"]) == (7, 4)
    # paper 4's second unit has no institution, so it has one block
    assert row["n_publications_2plus_blocks"] == 3 and row["rng_key"] == "[20261212, 2016, 2025]"
    assert row["mean_block_span_expected"] == pytest.approx(row["mean_block_span_observed"])


def test_institution_blocks_keep_their_spans_and_publications_under_the_curveball():
    papers = random_papers(21, 300, n_inst=5, sizes=(2, 9))
    occ, elig, inst = make(papers)
    slots = mx.slot_table(occ, elig, institutions=inst)
    st = mx.build_block_strata(slots, elig, windows((2016, 2025)))[0]
    want = margins(st.rows)
    for sample in mx.Curveball(st.rows, np.random.default_rng(1)).samples(10, 20, 5):
        assert margins(sample) == want
    # the vectorized counts are the per-publication definition, observed and sampled
    unit_st = mx.build_strata(slots, elig, windows((2016, 2025)), with_institutions=True)[0]
    unit = mx.reference(unit_st, D, spec(2))
    ref = mx.block_reference(st, D, cspec(5))
    for kind in ("within", "between"):
        assert np.array_equal(ref.observed[kind], unit.observed[kind])
        assert ref.observed[kind].sum() > 0
    # a publication whose units all sit at one institution is one block: never a between pair
    one = [
        {
            "pmid": i,
            "year": 2020,
            "units": [(f"u{i}_{j}", D[(i + j) % 22], "SAME") for j in range(4)],
        }
        for i in range(60)
    ]
    occ, elig, inst = make(one)
    tables = mx.institution_block_reference(occ, elig, windows((2016, 2025)), cspec(20), inst)
    p = tables[mx.PAIR_FILE]
    assert p.loc[p["kind"].eq("between"), "perm_p975"].max() == 0
    assert p.loc[p["kind"].eq("within"), "expected"].sum() > 0
    assert tables[mx.STRATA_FILE].iloc[0]["n_blocks"] == 60
    with pytest.raises(a.GuardError, match="institution map"):
        mx.institution_block_reference(occ, elig, windows((2016, 2025)), cspec(3), None)


# --------------------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------------------


def test_the_specs_are_the_protocols_and_refuse_an_open_d8():
    s = a.settings_from_protocol(CFG)
    perm = CFG["domain_mixing"]["permutation"]
    unit = mx.unit_spec_from_settings(s)
    ul = perm["unit_level"]
    assert (unit.n_permutations, unit.seed, unit.stratify_by, unit.pooled_window, unit.unit) == (
        ul["n_permutations"],
        ul["seed"],
        ul["stratify_by"],
        ul["pooled_window"],
        ul["unit"],
    )
    paper = mx.paper_spec_from_settings(s)
    pl = perm["paper_level"]
    assert (
        paper.n_permutations,
        paper.seed,
        paper.burn_in_trades_per_row,
        paper.thin_trades_per_row,
        paper.stratify_by,
        paper.pooled_window,
    ) == (1000, 20261212, 20, 5, "window", "one_stratum")
    assert paper.seed == pl["seed"] != unit.seed  # each reference its own seed
    for build in (mx.unit_spec_from_settings, mx.paper_spec_from_settings):
        assert build(s, 50).n_permutations == 50
        with pytest.raises(a.GuardError, match="only when D8 is decided"):
            build(replace(s, permutation_status="open"))
        # D8-1: the unit-level reference measured clustering; it never runs as the main test
        with pytest.raises(a.GuardError, match="deviation D8-1"):
            build(replace(s, permutation_primary="unit_level"))
        for bad in (0, -5, True, 2.0):
            with pytest.raises(a.GuardError):
                build(s, bad)
    with pytest.raises(a.GuardError, match="stratification"):
        mx.unit_spec_from_settings(replace(s, unit_level_stratify_by="year"))
    with pytest.raises(a.GuardError, match="pooled window"):
        mx.unit_spec_from_settings(replace(s, unit_level_pooled_window="by_period"))
    with pytest.raises(a.GuardError, match="role"):
        mx.unit_spec_from_settings(replace(s, unit_level_role="primary"))
    with pytest.raises(a.GuardError, match="stratification"):
        mx.paper_spec_from_settings(replace(s, paper_level_stratify_by="year"))
    with pytest.raises(a.GuardError, match="pooled window"):
        mx.paper_spec_from_settings(replace(s, paper_level_pooled_window="by_period"))
    for field in ("paper_level_burn_in_trades_per_row", "paper_level_thin_trades_per_row"):
        with pytest.raises(a.GuardError, match="trades_per_row"):
            mx.paper_spec_from_settings(replace(s, **{field: 0}))
    occ, elig, _ = make(random_papers(17, 30))
    for bad in (replace(unit, pooled_window="by_period"), replace(unit, stratify_by="year")):
        with pytest.raises(a.GuardError):
            mx.unit_level_reference(occ, elig, windows((2016, 2025)), bad)
    for bad in (
        replace(paper, pooled_window="by_period"),
        replace(paper, stratify_by="year"),
        replace(paper, burn_in_trades_per_row=0),
        replace(paper, thin_trades_per_row=0),
        replace(paper, n_permutations=0),
    ):
        with pytest.raises(a.GuardError):
            mx.paper_level_reference(occ, elig, windows((2016, 2025)), bad)


def test_an_open_protocol_gives_no_permutation_to_run():
    cfg = copy.deepcopy(CFG)
    cfg["domain_mixing"]["permutation"] = {"status": "open", "seed": 20261211}
    s = a.settings_from_protocol(cfg)
    for build in (mx.unit_spec_from_settings, mx.paper_spec_from_settings):
        with pytest.raises(a.GuardError, match="only when D8 is decided"):
            build(s)


# --------------------------------------------------------------------------------------
# The preview script
# --------------------------------------------------------------------------------------


def _script():
    spec_ = importlib.util.spec_from_file_location(
        "a5_permutation_preview", ROOT / "scripts/revision/a5_permutation_preview.py"
    )
    mod = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(mod)
    return mod


def _analysis_tests():
    spec_ = importlib.util.spec_from_file_location(
        "analysis_v2_1_test_helpers", ROOT / "tests/test_analysis_v2_1.py"
    )
    mod = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(mod)
    return mod


def test_preview_targets_refuse_mixed_modes(tmp_path):
    pv = _script()
    cfg = {"outputs": {"dir": "outputs_v2/analysis_v2_1"}}
    assert pv.target(tmp_path, cfg, False, None) == tmp_path / "outputs_v2/analysis_v2_1/preview_d8"
    with pytest.raises(a.GuardError, match="--dry-run only"):
        pv.target(tmp_path, cfg, False, tmp_path / "x")
    with pytest.raises(a.GuardError, match="needs --out"):
        pv.target(tmp_path, cfg, True, None)
    with pytest.raises(a.GuardError, match="never writes under outputs_v2"):
        pv.target(tmp_path, cfg, True, tmp_path / "outputs_v2/scratch")
    # review: --out accepted the frozen paths and the project root
    for inside in ("outputs", "data/raw", "data/llm", "Reports", "data/processed", "."):
        with pytest.raises(a.GuardError, match="outside the project"):
            pv.target(tmp_path, cfg, True, tmp_path / inside)
    outside = tmp_path.parent / f"{tmp_path.name}_scratch"
    assert pv.target(tmp_path, cfg, True, outside) == outside.resolve() / "preview_d8"
    with pytest.raises(a.GuardError, match="--dry-run only"):
        pv.run(tmp_path, tmp_path / "none.yaml", dry_run=False, n_permutations=5)


def test_preview_writes_once_read_only_with_hashes(tmp_path):
    pv = _script()
    final = tmp_path / "preview_d8"
    tables = {"t.csv": pd.DataFrame({"x": [1, 2]})}
    hashes = pv.write_once(tables, {"label": "PREVIEW"}, final, dry_run=False)
    man = json.loads((final / "MANIFEST.json").read_text())
    assert man["outputs_sha256"] == hashes == {"t.csv": pv.sha(final / "t.csv")}
    assert not (final / "t.csv").stat().st_mode & stat.S_IWUSR
    assert not final.stat().st_mode & stat.S_IWUSR
    with pytest.raises(a.GuardError, match="written once"):
        pv.write_once(tables, {}, final, dry_run=False)
    (tmp_path / "other.partial").mkdir()
    with pytest.raises(a.GuardError, match="written once"):
        pv.write_once(tables, {}, tmp_path / "other", dry_run=False)
    final.chmod(0o755)


def test_preview_refuses_observed_counts_that_are_not_the_descriptive_ones():
    pv = _script()
    occ, elig, _ = make(random_papers(13, 200))
    per = windows((2016, 2025))
    desc = a.domain_pairs(occ, elig, per)["pair_counts_by_window.csv"]
    out = mx.unit_level_reference(occ, elig, per, spec(5))[mx.PAIR_FILE]
    assert pv.check_observed(out, desc) == 231
    off = desc.copy()
    off.loc[0, "n_papers_pair"] += 1
    with pytest.raises(a.GuardError, match="1 different"):
        pv.check_observed(out, off)
    with pytest.raises(a.GuardError, match="unmatched"):
        pv.check_observed(out, desc.iloc[1:])


def _writable(folder: Path) -> None:
    for d, _, files in os.walk(folder):
        os.chmod(d, 0o755)
        for f in files:
            os.chmod(Path(d) / f, 0o644)


def _build_audited_project(base: Path) -> tuple[Path, dict[str, str]]:
    """A fake project with the interim and audited runs written by a_run_v2_1. The audit's
    overrides change pair counts (review: the earlier fake overrides changed none, so a preview
    built on the interim codes passed every test): each overrides one unit of a 2016-2025 paper
    that holds two or more domains with a domain the paper does not hold."""
    t = _analysis_tests()
    pubs = t.random_pubs(seed=8, per_year=30)
    cohort, occ, lab = t.tables(pubs)
    chosen: dict[str, str] = {}
    for p in pubs:
        if p["year"] < 2016 or len(set(p["codes"]) & set(D)) < 2 or len(chosen) >= 15:
            continue
        chosen[f"u{p['pmid']}_0"] = next(c for c in D if c not in p["codes"])
    lab.loc[lab["unit_id"].isin(chosen), "status"] = "adjudicated"
    root = t._fake_root(base, lab, cohort, occ)
    cfg = root / "config/analysis_v2_1.yaml"
    drv = t._load_driver()
    drv.run(root, cfg, "interim", check_clean=False, settings_override=t.FAST)
    audit = root / "data/labels_v2/audit_v2_1"
    audit.mkdir(parents=True)
    pd.DataFrame({"unit_id": list(chosen), "code": list(chosen.values())}).to_parquet(
        audit / "overrides.parquet"
    )
    drv.run(root, cfg, "audited", check_clean=False, settings_override=t.FAST)
    return root, chosen


@pytest.fixture(scope="module")
def built_project(tmp_path_factory):
    base = tmp_path_factory.mktemp("d8_project")
    root, chosen = _build_audited_project(base)
    yield root, chosen
    _writable(base)


@pytest.fixture
def project(built_project, tmp_path):
    """A private copy of the built project (its runs read-only, as written), its protocol, the
    number of overrides and a scratch folder outside it; made writable again afterwards."""
    src, chosen = built_project
    root = tmp_path / "repo"
    shutil.copytree(src, root)
    yield root, root / "config/analysis_v2_1.yaml", len(chosen), tmp_path / "scratch"
    _writable(tmp_path)


def test_the_preview_says_paper_level_only_of_the_primary_reference():
    # review: the label and docstring said the run was "at paper level only", meaning no
    # within/between-institutions split, which reads as if the unit-level shuffle were a
    # paper-level reference
    pv = _script()
    for text in (pv.LABEL, pv.__doc__, pv.INSTITUTION_SPLIT):
        assert "paper level only" not in text and "at paper level" not in text
    assert "without the within/between-institutions split" in pv.LABEL
    assert "paper_level/" in pv.LABEL and "unit_level/" in pv.LABEL
    assert pv.INSTITUTION_SPLIT.startswith("none")


def _dry(pv, root, cfg, out, n=5):
    return pv.run(root, cfg, dry_run=True, out=out, n_permutations=n)


@pytest.mark.needs_git_head
def test_preview_runs_on_the_audited_inputs_only(project):
    # End to end on a fake project: the interim and audited runs, then the preview, written once,
    # with the paper-level reference as primary and the unit-level one beside it, both with
    # observed counts equal to the audited pair counts, not the interim ones.
    root, cfg_path, n_overrides, scratch = project
    stage_dir = root / "outputs_v2/analysis_v2_1"
    audited, interim = stage_dir / "audited", stage_dir / "interim"
    interim_pairs = pd.read_csv(interim / "a5_mixing/pair_counts_by_window.csv")
    audited_pairs = pd.read_csv(audited / "a5_mixing/pair_counts_by_window.csv")
    # the fixture's overrides change pair counts, so the interim codes are told apart
    assert interim_pairs["n_papers_pair"].ne(audited_pairs["n_papers_pair"]).any()
    pv = _script()
    dry = _dry(pv, root, cfg_path, scratch, n=20)
    man = json.loads((dry / "MANIFEST.json").read_text())
    refs = man["permutation"]["references"]
    assert man["dry_run"] is True and man["permutation"]["primary"] == "paper_level"
    assert refs["paper_level"]["role"] == "primary" and refs["unit_level"]["role"] == "secondary"
    # review: "level" named both the references and the missing institution split
    assert "level" not in man["permutation"]
    assert man["permutation"]["institution_split"] == pv.INSTITUTION_SPLIT
    pooled_paper = man["summary"]["paper_level"]["pooled_diagnostics"]
    assert pooled_paper["same_label_slot_pair_share_expected"] is None  # NaN in the CSV
    assert pooled_paper["same_label_slot_pair_share_observed"] > 0
    unit_diag = man["summary"]["unit_level"]["pooled_diagnostics"]
    assert unit_diag["same_label_slot_pair_share_expected"] is not None
    assert refs["paper_level"]["n_permutations"] == refs["unit_level"]["n_permutations"] == 20
    assert refs["paper_level"]["pooled_window"] == refs["unit_level"]["pooled_window"]
    assert refs["paper_level"]["choices"] == list(mx.PAPER_LEVEL_CHOICES)
    # no personal name in the outputs: the deviation record (it names a person) is hashed
    text = (dry / "MANIFEST.json").read_text()
    for key in a.PERMUTATION_TEXT_KEYS:
        free = CFG["domain_mixing"]["permutation"][key]
        assert json.dumps(free)[1:40] not in text
        kept = man["permutation"]["domain_mixing_block"]["permutation"][key]
        assert kept["sha256"] == hashlib.sha256(free.encode()).hexdigest()
    assert man["permutation"]["settings_sha256"] == pv.block_sha(CFG["domain_mixing"])
    assert (
        man["permutation"]["domain_mixing_block"]["permutation"]["paper_level"]
        == (CFG["domain_mixing"]["permutation"]["paper_level"])
    )
    assert man["guards"]["overrides_applied"] == n_overrides
    assert os.access(dry, os.W_OK)  # a dry run stays writable
    final = pv.run(root, cfg_path, check_clean=False)
    assert final == stage_dir / "preview_d8"
    man = json.loads((final / "MANIFEST.json").read_text())
    assert man["label"].startswith("PREVIEW") and man["dry_run"] is False
    perm = CFG["domain_mixing"]["permutation"]
    refs = man["permutation"]["references"]
    for name in ("paper_level", "unit_level"):
        assert refs[name]["n_permutations"] == perm[name]["n_permutations"]
        assert refs[name]["seed"] == perm[name]["seed"]
    assert (
        refs["paper_level"]["burn_in_trades_per_row"]
        == perm["paper_level"]["burn_in_trades_per_row"]
    )
    assert refs["paper_level"]["thin_trades_per_row"] == perm["paper_level"]["thin_trades_per_row"]
    audited_man = json.loads((audited / "MANIFEST.json").read_text())
    assert man["inputs_sha256"] == audited_man["inputs_sha256"]
    assert man["audited_run"]["manifest_sha256"] == pv.sha(audited / "MANIFEST.json")
    assert man["guards"]["overrides_applied"] == n_overrides
    assert set(man["outputs_sha256"]) == {
        *(f"paper_level/{f}" for f in (mx.PAIR_FILE, mx.HUB_FILE, mx.STRATA_FILE, mx.MIXING_FILE)),
        *(f"unit_level/{f}" for f in (mx.PAIR_FILE, mx.HUB_FILE, mx.STRATA_FILE)),
    }
    for name, digest in man["outputs_sha256"].items():
        assert pv.sha(final / name) == digest
        assert not (final / name).stat().st_mode & stat.S_IWUSR
    assert not (final / "paper_level").stat().st_mode & stat.S_IWUSR
    paper_diag = man["summary"]["paper_level"]["pooled_diagnostics"]
    assert paper_diag["mean_span_expected"] == pytest.approx(paper_diag["mean_span_observed"])
    assert man["summary"]["unit_level"]["pooled_diagnostics"]["mean_span_expected"] > 0
    assert "mixing_check_by_window" in man["summary"]["paper_level"]
    profiles = pd.read_csv(audited / "a5_mixing/partner_profiles_by_window.csv")
    for name in ("paper_level", "unit_level"):
        pairs = pd.read_csv(final / name / mx.PAIR_FILE)
        assert set(pairs["reference"]) == {name}
        assert pv.check_observed(pairs, audited_pairs) == len(audited_pairs)
        with pytest.raises(a.GuardError, match="different"):
            pv.check_observed(pairs, interim_pairs)
        hub = pd.read_csv(final / name / mx.HUB_FILE)
        n_windows = pairs["window"].nunique()
        assert pv.check_hub_observed(hub, audited_pairs, profiles) == 2 * 22 * n_windows
    strata = pd.read_csv(final / "paper_level" / mx.STRATA_FILE)
    for row in strata.itertuples():
        # the protocol's chain: 20 x n_rows trades, then 5 x n_rows between the 1,000 samples
        assert row.n_trades == row.n_rows * (20 + 5 * 999) and row.burn_in_trades == 20 * row.n_rows
    with pytest.raises(a.GuardError, match="written once"):
        pv.run(root, cfg_path, check_clean=False)
    cohort = root / "data/labels_v2/cohort.parquet"
    pd.read_parquet(cohort).to_parquet(cohort, compression="gzip")
    with pytest.raises(a.GuardError, match="differ from the audited"):
        _dry(pv, root, cfg_path, scratch.with_name("scratch2"))


def _interim_codes_driver(pv, record_stage: str):
    """load_driver with guarded_codes returning the interim codes and the guard record of
    record_stage: a preview that reads the interim labels while its record says audited."""
    real = pv.load_driver

    def load():
        drv = real()
        guarded = drv.guarded_codes

        def codes(paths, stage):
            interim_codes, _ = guarded(paths, "interim")
            return interim_codes, guarded(paths, record_stage)[1]

        drv.guarded_codes = codes
        return drv

    return load


def test_preview_refuses_interim_codes_by_their_pair_counts(project, monkeypatch):
    # review: run() never tested its check_observed call; on the real data the interim codes
    # differ from the audited pair counts in 155 of 1,386 rows
    root, cfg_path, _, scratch = project
    pv = _script()
    monkeypatch.setattr(pv, "load_driver", _interim_codes_driver(pv, "audited"))
    with pytest.raises(a.GuardError, match="observed pair counts are not the audited"):
        _dry(pv, root, cfg_path, scratch)
    assert not scratch.exists()


def test_preview_refuses_codes_without_the_audits_overrides(project, monkeypatch):
    root, cfg_path, n_overrides, scratch = project
    pv = _script()
    monkeypatch.setattr(pv, "load_driver", _interim_codes_driver(pv, "interim"))
    message = f"carry 0 audit overrides, the audited run {n_overrides}"
    with pytest.raises(a.GuardError, match=message):
        _dry(pv, root, cfg_path, scratch)
    assert not scratch.exists()


@pytest.mark.parametrize("statistic", ["papers_with_domain", "partner_papers"])
@pytest.mark.parametrize("function", ["paper_level_reference", "unit_level_reference"])
def test_preview_refuses_hub_counts_that_are_not_the_descriptive_ones(
    project, monkeypatch, statistic, function
):
    # each reference's observed hub counts are checked against the audited tables
    root, cfg_path, _, scratch = project
    pv = _script()
    real = getattr(mx, function)

    def shifted(*args, **kwargs):
        out = real(*args, **kwargs)
        hub = out[mx.HUB_FILE]
        row = hub.index[hub["statistic"].eq(statistic)][0]
        hub.loc[row, "observed"] += 1
        return out

    monkeypatch.setattr(pv.mx, function, shifted)
    with pytest.raises(a.GuardError, match=f"observed {statistic} are not the audited"):
        _dry(pv, root, cfg_path, scratch)
    assert not scratch.exists()


@pytest.mark.parametrize("function", ["paper_level_reference", "unit_level_reference"])
def test_preview_refuses_pair_counts_that_are_not_the_descriptive_ones(
    project, monkeypatch, function
):
    root, cfg_path, _, scratch = project
    pv = _script()
    real = getattr(mx, function)

    def shifted(*args, **kwargs):
        out = real(*args, **kwargs)
        out[mx.PAIR_FILE].loc[0, "observed"] += 1
        return out

    monkeypatch.setattr(pv.mx, function, shifted)
    with pytest.raises(a.GuardError, match="observed pair counts are not the audited"):
        _dry(pv, root, cfg_path, scratch)
    assert not scratch.exists()


def test_preview_refuses_periods_other_than_the_audited_ones(project, monkeypatch):
    root, cfg_path, _, scratch = project
    pv = _script()
    real = pv.an.periods_table
    monkeypatch.setattr(
        pv.an,
        "periods_table",
        lambda *args, **kw: real(*args, **kw).assign(end_year=lambda d: d["end_year"] + 1),
    )
    with pytest.raises(a.GuardError, match="count-balanced periods differ"):
        _dry(pv, root, cfg_path, scratch)


def _edit_csv(path: Path, column: str) -> None:
    path.chmod(0o644)
    df = pd.read_csv(path)
    df.loc[0, column] = df.loc[0, column] + 1
    df.to_csv(path, index=False)


@pytest.mark.parametrize(
    "rel,column",
    [
        ("a5_mixing/pair_counts_by_window.csv", "n_papers_pair"),
        ("a5_mixing/partner_profiles_by_window.csv", "n_multidomain_papers_with_domain"),
        ("a1_a2_counts/periods.csv", "end_year"),
    ],
)
def test_preview_refuses_audited_outputs_that_differ_from_their_manifest(project, rel, column):
    # review: only the file's existence was tested; an edited audited table must stop the preview
    # at the hash check, before the edit reaches the comparison of counts or periods
    root, cfg_path, _, scratch = project
    _edit_csv(root / "outputs_v2/analysis_v2_1/audited" / rel, column)
    pv = _script()
    with pytest.raises(a.GuardError, match=f"audited run's {rel} differs from its manifest"):
        _dry(pv, root, cfg_path, scratch)


@pytest.mark.parametrize("edit", ["other_sha", "removed"])
def test_preview_refuses_an_audited_manifest_the_run_log_does_not_record(project, edit):
    root, cfg_path, _, scratch = project
    log = root / "outputs_v2/analysis_v2_1/runs.log"
    if edit == "removed":
        log.unlink()
    else:
        entries = [json.loads(x) for x in log.read_text().splitlines()]
        for e in entries:
            if e["stage"] == "audited":
                e["manifest_sha256"] = "0" * 64
        log.write_text("".join(json.dumps(e) + "\n" for e in entries))
    pv = _script()
    with pytest.raises(a.GuardError, match="does not record this audited manifest"):
        _dry(pv, root, cfg_path, scratch)


def test_check_periods_and_check_observed_by_hand():
    pv = _script()
    per = pd.DataFrame({"period": ["2016-2019"], "start_year": [2016], "end_year": [2019]})
    pv.check_periods(per, per.copy())
    with pytest.raises(a.GuardError, match="periods differ"):
        pv.check_periods(per, per.assign(end_year=2020))
    with pytest.raises(a.GuardError, match="periods differ"):
        pv.check_periods(per, pd.concat([per, per]))
    occ, elig, _ = make(random_papers(15, 120))
    w = windows((2016, 2025))
    desc = a.domain_pairs(occ, elig, w)["pair_counts_by_window.csv"]
    out = mx.unit_level_reference(occ, elig, w, spec(3))[mx.PAIR_FILE]
    # review: a different eligible count alone must be refused
    one_off = desc.assign(n_eligible=lambda d: d["n_eligible"].where(d.index > 0, 0))
    with pytest.raises(a.GuardError, match="0 pairs unmatched, 1 different"):
        pv.check_observed(out, one_off)


def test_the_preview_stops_on_uncommitted_code(tmp_path, monkeypatch):
    # The production preview must be reproducible from a commit; a dry run may skip the check.
    pv = _script()
    monkeypatch.setattr(pv, "git", lambda *args: " M src/ai_diabetology/mixing_v2_1.py")
    root = tmp_path / "repo"
    with pytest.raises(a.GuardError, match="Commit everything"):
        pv.run(root, root / "analysis.yaml")
    with pytest.raises(FileNotFoundError):  # past the clean check, on to the protocol
        pv.run(root, root / "analysis.yaml", dry_run=True, out=tmp_path / "s")


# --------------------------------------------------------------------------------------
# Institution level (build spec section 7, 28 Nov 2026): A5 within and between, the hub test
# --------------------------------------------------------------------------------------

ISET = a.institution_level_settings(CFG)


def test_the_two_department_paper_gives_one_within_pair_and_no_between_pair():
    # Spec 5.3 test 7: "Department of Ophthalmology, Stanford" (V05) and "Department of Medicine,
    # Stanford" (V08) at one ROR ID are one institution block: a within pair V05-V08, never a
    # between pair; each domain has a within partner on the paper and no between partner.
    stanford = "00f54p054"
    paper = [{"pmid": 1, "year": 2020, "units": [("u1", "V05", stanford), ("u2", "V08", stanford)]}]
    occ, elig, inst = make(paper)
    st = mx.build_block_strata(
        mx.slot_table(occ, elig, institutions=inst), elig, windows((2016, 2025))
    )[0]
    assert st.rows.tolist() == [(1 << D.index("V05")) | (1 << D.index("V08"))]
    ref = mx.block_reference(
        st, D, mx.block_spec_from_settings(a.settings_from_protocol(CFG), ISET, 5)
    )
    assert _pairs(ref.observed["within"]) == {("V05", "V08"): 1}
    assert _pairs(ref.observed["between"]) == {}
    pw = ref.observed["partner_papers_within"]
    pb = ref.observed["partner_papers_between"]
    assert (pw[D.index("V05")], pw[D.index("V08")]) == (1, 1) and pw.sum() == 2
    assert pb.sum() == 0
    # one block: the chain has nothing to trade, so every sample is the observed matrix
    assert (ref.perms["within"] == ref.observed["within"]).all()


def test_block_partner_papers_by_hand():
    # HAND: paper 1 blocks X {V01, V04} and Y {V05}; paper 2 X {V01, V04} and Y {V01, V04};
    # paper 3 {V02} and {V02}; paper 4 {V02}. Within partners: V01 and V04 on papers 1 and 2.
    # Between partners: V01 and V04 on papers 1 (V05 in Y) and 2 (V04 in Y beside V01 in X), V05
    # on paper 1; V02 never (its other block holds V02 itself, which is not a partner).
    occ, elig, inst = make(HAND)
    st = mx.build_block_strata(
        mx.slot_table(occ, elig, institutions=inst), elig, windows((2016, 2025))
    )[0]
    ref = mx.block_reference(st, D, cspec(5, seed=20261305))
    pw = dict(zip(D, ref.observed["partner_papers_within"].tolist(), strict=True))
    pb = dict(zip(D, ref.observed["partner_papers_between"].tolist(), strict=True))
    assert {d: n for d, n in pw.items() if n} == {"V01": 2, "V04": 2}
    assert {d: n for d, n in pb.items() if n} == {"V01": 2, "V04": 2, "V05": 1}
    hub = mx.hub_rows(ref)
    assert set(hub["kind"]) == {"within", "between"}
    got = hub.set_index(["kind", "domain", "statistic"])["observed"]
    assert got[("within", "V01", "partner_papers")] == 2
    assert got[("between", "V05", "partner_papers")] == 1
    # no papers_with_domain diagnostic under the block reference
    assert "papers_with_domain" not in set(hub["statistic"])


def test_block_margins_are_preserved_and_partner_papers_follow_the_samples():
    papers = random_papers(31, 250, n_inst=6, sizes=(2, 8))
    occ, elig, inst = make(papers)
    st = mx.build_block_strata(
        mx.slot_table(occ, elig, institutions=inst), elig, windows((2016, 2025))
    )[0]
    want = margins(st.rows)
    chain = mx.Curveball(st.rows, np.random.default_rng(7))
    for sample in chain.samples(8, 20, 5):
        assert margins(sample) == want  # each block's span and each label's blocks
        counts = mx.block_counts(sample[None, :], st.block_paper, 22)
        # by definition, publication by publication
        for col in range(22):
            n_w = n_b = 0
            for p in range(len(st.pmids)):
                blocks = sample[st.block_paper == p]
                has = [(b >> col) & 1 for b in blocks]
                n_w += any(
                    h and bin(int(b)).count("1") >= 2 for h, b in zip(has, blocks, strict=True)
                )
                n_b += any(
                    h and any((int(o) & ~(1 << col)) for j, o in enumerate(blocks) if j != i)
                    for i, h in enumerate(has)
                )
            assert counts["partner_papers_within"][0, col] == n_w
            assert counts["partner_papers_between"][0, col] == n_b


def test_the_block_seed_is_its_own_and_never_the_paper_level_seed():
    s = a.settings_from_protocol(CFG)
    block = mx.block_spec_from_settings(s, ISET)
    paper = mx.paper_spec_from_settings(s)
    assert block.seed == 20261305 != paper.seed
    assert (block.burn_in_trades_per_row, block.thin_trades_per_row, block.n_permutations) == (
        paper.burn_in_trades_per_row,
        paper.thin_trades_per_row,
        paper.n_permutations,
    )
    with pytest.raises(a.GuardError, match="equals the paper-level seed"):
        mx.block_spec_from_settings(s, replace(ISET, block_seed=paper.seed))
    # a window's block chain and paper-level chain draw different streams
    st = type("W", (), {"start_year": 2016, "end_year": 2019})()
    assert mx.rng_key(block.seed, st) != mx.rng_key(paper.seed, st)


def test_a_group_runs_as_one_label_through_a_code_map():
    cmap, vocab = mx.merged_vocab(("V08", "V09", "V10", "V11", "V12"), "C")
    assert len(vocab) == 18 and vocab[7] == "C" and vocab[:7] == D[:7] and vocab[8:] == D[12:]
    assert all(cmap[c] == "C" for c in ("V08", "V12")) and cmap["V13"] == "V13"
    # a paper with surgery (V09) and computing (V01) is a group-C pairing, not a V08 one
    paper = [{"pmid": 1, "year": 2020, "units": [("u1", "V09", "A"), ("u2", "V01", "B")]}]
    occ, elig, _ = make(paper)
    st = mx.paper_level_strata(occ, elig, windows((2016, 2025)), vocab, cmap)[0]
    ref = mx.paper_reference(st, vocab, cspec(3))
    i, j = vocab.index("V01"), vocab.index("C")
    assert ref.observed["all"][i, j] == 1
    xw = yaml.safe_load((ROOT / "config/crosswalk_v2_to_v1.yaml").read_text())["crosswalk"]["codes"]
    assert mx.v1_group_codes(xw, "General_Clinical_Medicine") == (
        "V08",
        "V09",
        "V10",
        "V11",
        "V12",
        "V19",
    )
    with pytest.raises(a.GuardError, match="also a code"):
        mx.merged_vocab(("V08", "V09"), "V10")


def _hub_frame(above: dict[str, bool], first: dict[str, bool]) -> pd.DataFrame:
    rows = []
    for w, up in above.items():
        for name in ("strength", "partner_papers"):
            rows.append(
                {
                    "reference": "paper_level",
                    "window": w,
                    "kind": "all",
                    "domain": "C",
                    "statistic": name,
                    "observed": 12.0 if up else 9.0,
                    "perm_p975": 10.0,
                    "rank_observed": 1.0 if first.get(w, True) else 2.0,
                }
            )
    return pd.DataFrame(rows)


def test_the_hub_rule_needs_the_pooled_window_and_four_of_five_periods():
    periods = ["p1", "p2", "p3", "p4", "p5"]
    four = dict(zip([*periods, "pool"], [True, True, True, True, False, True], strict=True))
    t = mx.hub_test_rows(_hub_frame(four, {}), "C", periods, "pool", "group_C", "test")
    assert t.iloc[0][["hub_beyond_prevalence", "principal_hub"]].tolist() == [True, True]
    three = four | {"p4": False}
    t = mx.hub_test_rows(_hub_frame(three, {}), "C", periods, "pool", "group_C", "test")
    assert not t.iloc[0]["hub_beyond_prevalence"] and t.iloc[0]["n_periods_above_band_both"] == 3
    no_pool = four | {"pool": False}
    assert not mx.hub_test_rows(_hub_frame(no_pool, {}), "C", periods, "pool", "g", "t").iloc[0][
        "hub_beyond_prevalence"
    ]
    # the principal hub also needs the first rank by observed strength in every period
    t = mx.hub_test_rows(_hub_frame(four, {"p3": False}), "C", periods, "pool", "g", "t")
    assert t.iloc[0]["hub_beyond_prevalence"] and not t.iloc[0]["principal_hub"]
    # strength above but partner papers not: not a hub in that window
    f = _hub_frame(four, {})
    f.loc[f["window"].eq("p1") & f["statistic"].eq("partner_papers"), "observed"] = 9.0
    f.loc[f["window"].eq("p2") & f["statistic"].eq("partner_papers"), "observed"] = 9.0
    assert not mx.hub_test_rows(f, "C", periods, "pool", "g", "t").iloc[0]["hub_beyond_prevalence"]


def test_the_pool_gives_the_same_tables_with_one_and_three_workers():
    # Spec section 8: two windows with 1 and with 3 workers, the outputs compared byte for byte.
    papers = random_papers(41, 400, n_inst=5, sizes=(2, 6))
    occ, elig, inst = make(papers)
    w = windows((2016, 2019), (2020, 2025))
    paper = cspec(15)
    block = cspec(15, seed=20261305)
    strata = mx.paper_level_strata(occ, elig, w)
    blocks = mx.block_level_strata(occ, elig, w, inst)
    tasks = [(mx.paper_reference, (st, D, paper, 8)) for st in strata]
    tasks += [(mx.block_reference, (st, D, block, 8)) for st in blocks]
    texts = []
    for workers in (1, 3):
        refs = mx.run_pool(tasks, workers, cost=[1, 2, 3, 4])
        t1 = mx.paper_level_tables(refs[:2], paper.seed)
        t2 = mx.block_level_tables(refs[2:], block.seed)
        texts.append(
            {
                k: v.to_csv(index=False)
                for k, v in (t1 | {f"b{k}": v for k, v in t2.items()}).items()
            }
        )
    assert texts[0] == texts[1]
