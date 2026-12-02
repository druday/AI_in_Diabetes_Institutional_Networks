"""The checks of L3, L8 and L9 (src/ai_diabetology/checks_v2_1.py, scripts/revision/checks_v2_1.py,
scripts/revision/checks_page.py).

No test calls a model or the network: every CLI call is a fake runner that answers from the
message, an autouse fixture makes the real runners raise and points CLAUDE_BIN at a missing
file. Each rule has a test built from a real unit, item or fault: the shifted answers of the L3
scratch test (one reader's answers moved by one unit after item 55), Opus copying "Bascom Palmer"
for "Bascom Palmar" (batch r2b0152), the Hamilton and Congo units L8 left ambiguous, a unit with
initials in brackets, "1000 Route 202 South" in a real address, the first funder item
("290-97-0018/PHS HHS/United States"), the "Wurzburg University Clinic" unit under the
University of Würzburg's ID, and the funder human 50 that l9_funders.py keeps as a set.
"""

import copy
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
import yaml

from ai_diabetology import checks_v2_1 as ck
from ai_diabetology import geography_v2 as geo
from ai_diabetology import labeling_v2, ror
from ai_diabetology import local_institutions as li
from ai_diabetology import ror_pass2 as rp

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config/checks_v2_1.yaml"
L3B = ROOT / "config/institutions_l3b_v2_1.yaml"
PROTOCOL = ROOT / "config/protocol_v2_1.yaml"
REAL = {
    "units": ROOT / "data/labels_v2/units.parquet",
    "countries": ROOT / "data/labels_v2/countries_v2_1/unit_country_final.parquet",
    "funders": ROOT / "outputs_v2/l9_funders/check_items.jsonl",
    "validation": ROOT / "data/labels_v2/ror/local_v2_1/validation/items_300.json",
    "unit_institution": ROOT / "data/labels_v2/ror/unit_institution_all.parquet",
}
needs_data = pytest.mark.skipif(
    not all(p.exists() for p in REAL.values()), reason="the production inputs are not here"
)


@pytest.fixture(autouse=True)
def no_real_cli(monkeypatch, tmp_path):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to start the real CLI")

    monkeypatch.setattr(labeling_v2, "subprocess_runner", refuse)
    monkeypatch.setattr(li, "cli_runner", refuse)
    monkeypatch.setenv("CLAUDE_BIN", str(tmp_path / "no-claude-here"))
    monkeypatch.delenv("KEEP_ANTHROPIC_API_KEY", raising=False)


@pytest.fixture
def cfg():
    return yaml.safe_load(CONFIG.read_text())


@pytest.fixture
def l3b():
    return yaml.safe_load(L3B.read_text())


@pytest.fixture
def protocol():
    return yaml.safe_load(PROTOCOL.read_text())


@pytest.fixture
def pattern(l3b):
    return rp.term_pattern(l3b["second_pass"]["organization_terms"])


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def script():
    mod = load_script("checks_v2_1")
    yield mod
    mod.RUNNER = None


# --- Settings tied to the code ----------------------------------------------------------------

SPECIFIED = "specified 28 nov 2026, before any check reading"
LITERAL_PHRASES = {
    "decision.status": ("decided",),
    "decision.words": (
        "opus reads the 300 institution assignments, 200 country labels and 200 funder labels; "
        "uday checks a random 50 of each",
        "please plan, random 50 human checks of ai outputs, only opus, best performance by ai",
    ),
    "decision.record": ("docs/revision/tasks.md", "11:25 cst", "block checks"),
    "draws.status": ("decided",),
    "draws.country": ("n 200, seed 20261229, human_n 50, human_seed 20261230",),
    "draws.funder": ("n 200, seed 20261231, human_n 50, human_seed 20261232",),
    "country_draw.status": (SPECIFIED,),
    "country_draw.population": ("simple random over all 61,610 units", "every status included"),
    "country_draw.method": (
        "default_rng(20261229).choice of 200",
        "default_rng(20261230) .choice of 50",
        "items c001 to c200",
        "human items h01 to h50",
    ),
    "reader.status": (SPECIFIED,),
    "reader.call": (
        "--model claude-opus-5-5",
        "--effort high",
        '--tools ""',
        "--json-schema",
        "--max-budget-usd",
        "sign-in and billing checks",
    ),
    "reader.batches": ("ceil(n / 25)", "first 30 characters"),
    "reader.alignment": (
        "first 40 characters",
        "at least 30 characters",
        "the first grant for funders",
    ),
    "reader.retries": (
        "run again once",
        "more than 1% of a set's batches fail twice",
        "usage limit",
        "60, 120, 300, 600 and 900 seconds",
    ),
    "reader.model_check": ("claude-opus-5-5 is among the models", "no web search or web fetch"),
    "reader.masking": (
        "local_institutions.mask_text",
        "re-masking changes 1 of the 300",
        "corresponding author:",
        "an international phone number",
        "is never sent",
    ),
    "institution.status": ("decided where local_resolution.validation decides", SPECIFIED),
    "institution.verdicts": ("local_resolution.validation.verdicts",),
    "institution.false_merges": (
        "up to 5 other units under the same institution id",
        "seed 20261245",
        "all_same, some_differ, none_listed, unsure",
        "local-route items with some_differ",
    ),
    "institution.false_splits": (
        "up to 5 similar names",
        "hold at least one unit",
        "token-set jaccard",
        "every name of the assigned record",
        "no_duplicate, duplicate, none_listed, unsure",
        "by name and city only",
        "by the kind of its pair (local with ror, local with local, ror with ror)",
    ),
    "institution.blind": (
        "shown for every item alike",
        "partly reveal the kind of id",
        "limits_of_the_l3_check",
    ),
    "country.status": (SPECIFIED,),
    "country.items": ("never the source, the rule, the evidence",),
    "country.verdict_meaning": (
        "no country and ambiguous count as one label",
        "should_be_none_or_ambiguous counts as correct",
    ),
    "country.rules": ("a territory named before its sovereign", "every decided usual reading"),
    "funder.status": (SPECIFIED,),
    "funder.items": ("never the matched agencies",),
    "funder.verdict_meaning": ("us non-federal funders included",),
    "human.status": (SPECIFIED,),
    "human.page": ("page items i01 to i50", "human_seed 20261232", "not shown"),
    "human.shows": ("the numbers or letters of the units or names",),
    "human.store": ("checks/rater_a", "answers/a-<item>"),
    "human.import": (
        "saved after the page was built",
        "every item has a verdict",
        "the units or names it picks",
    ),
    "human.use": (
        "uday's verdict stands for that item",
        "opus alone, and opus with uday's verdicts on his 50",
    ),
    "scoring.status": (SPECIFIED,),
    "scoring.correct_share": ("unsure counts as not correct", "wilson 95% interval"),
    "scoring.institution": (
        "weighted by each route's share of units",
        "korn and graubard",
        "capped at the 300 items",
    ),
    "scoring.false_merges": (
        "over all 100 local-route items",
        "unsure merges counted as merges",
    ),
    "scoring.false_splits": (
        "unsure counted as duplicate",
        "by the kind of its pair",
        "holds no unit is reported apart",
    ),
    "scoring.human": (
        "2,000 resamples, seed 20261126",
        "cohen's kappa",
        "gwet's ac1",
        "90% or more",
        "on the items whose list is shown",
    ),
    "scoring.limits": ("types: (none)", "by route"),
    "scoring.gates": (
        "at least 95% correct",
        "point estimate",
        "with uday's verdicts in place on his 50",
        "named plainly",
    ),
}
# The level rules, word for word in the settings and the institution prompt (review F1).
LITERAL_RULE_PHRASES = (
    "a school, faculty, college, campus, center, institute or system member that has its own "
    "registry record with a parent is its own institution",
    "for a school, faculty or college, its university is also correct (rule 4)",
    "for a center or institute inside a university or hospital, its host is also correct (rule 3)",
    "for a campus, a branch or a system member, its system or main record is not (rule 5): that "
    "is wrong_level",
    "a system, network or main record where the text names a campus, branch or member of it",
)


def test_phrases_are_the_literal_table():
    assert ck.PHRASES == LITERAL_PHRASES
    assert ck.RULE_PHRASES == LITERAL_RULE_PHRASES


@pytest.mark.parametrize("phrase", LITERAL_RULE_PHRASES)
def test_the_level_rules_are_held_to_the_settings_and_the_prompt(cfg, l3b, tmp_path, phrase):
    """Review F1: rule 7 of the prompt said a campus's university is correct, its wrong_level
    line that a parent is wrong_level, and the settings said neither. Each level-rule phrase is
    now in both; dropping it from either is refused."""
    c = copy.deepcopy(cfg)
    text = " ".join(c["institution"]["verdict_meaning"].split())
    assert phrase in text.casefold()
    c["institution"]["verdict_meaning"] = re.sub(re.escape(phrase), "EDITED", text, flags=re.I)
    with pytest.raises(ck.GuardError, match="verdict_meaning does not say"):
        ck.check_settings(c, l3b)
    prompt = ck.system_prompt("institution")
    flat = " ".join(prompt.split())
    assert phrase in flat.casefold()
    (tmp_path / "config/prompts").mkdir(parents=True)
    (tmp_path / ck.PROMPT_FILES["institution"]).write_text(
        re.sub(re.escape(phrase), "EDITED", flat, flags=re.I)
    )
    with pytest.raises(ck.GuardError, match="institution prompt does not say"):
        ck.system_prompt("institution", tmp_path)


def test_the_institution_rules_agree_on_a_campus_given_its_system():
    """RB9 (a "University of Colorado, Aurora" unit given the CU System record): a campus or
    system member given its system record is wrong_level; the prompt no longer says its
    university is correct for every member. The example is no check item."""
    prompt = " ".join(ck.system_prompt("institution").split())
    assert "Its university is also correct for such a unit" not in prompt
    assert "a parent where the text names a member with its own record" not in prompt
    rule7 = re.search(r"7\. (.*?) The verdict", prompt).group(1)
    assert "University of California, Davis" in rule7 and "wrong_level" in rule7


def test_the_institution_prompt_does_not_tie_types_to_a_registry():
    """Review F7: "Types and parents come from a registry when it has the institution" told the
    reader that an item with empty types is a local ID."""
    prompt = ck.system_prompt("institution")
    assert "come from a registry" not in prompt and "Types and parents may be empty." in prompt


def test_the_settings_header_says_no_verdict_existed():
    """Review F8: the dry run read real items, so the header no longer says no item was read."""
    head = CONFIG.read_text().split("status: decided", 1)[0]
    flat = " ".join(head.replace("#", " ").split())
    assert "before any verdict existed" in flat
    assert "before any check item was read by a model or a person" not in flat


def test_the_validation_strata_sizes_are_checked(cfg, l3b):
    """Review F9: a strata block of 120, 80 and 100 passed when only its names were compared."""
    lb = copy.deepcopy(l3b)
    lb["local_resolution"]["validation"]["strata"] = {
        "first_round": 120,
        "offline_ror": 80,
        "local": 100,
    }
    with pytest.raises(ck.GuardError, match="strata or n"):
        ck.check_settings(cfg, lb)
    lb = copy.deepcopy(l3b)
    lb["local_resolution"]["validation"]["human_split"] = {
        "first_round": 20,
        "offline_ror": 14,
        "local": 16,
    }
    with pytest.raises(ck.GuardError, match="human_split"):
        ck.check_settings(cfg, lb)


def test_a_seed_used_twice_is_refused(cfg, l3b, monkeypatch):
    """The context seed set to the country draw's seed (20261229) is refused."""
    monkeypatch.setattr(ck, "CONTEXT_SEED", 20261229)
    with pytest.raises(ck.GuardError, match="not distinct"):
        ck.check_settings(cfg, l3b)


def test_the_settings_as_written_pass(cfg, l3b):
    s = ck.check_settings(cfg, l3b)
    assert s["batch_size"] == 25 and s["seeds"] == ck.READ_SEEDS
    assert s["validation"]["human_split"] == {"first_round": 17, "offline_ror": 17, "local": 16}


@pytest.mark.parametrize("path", sorted(LITERAL_PHRASES))
def test_editing_any_decided_or_specified_phrase_is_refused(cfg, l3b, path):
    """Every phrase of every block: its block rewritten without it is refused."""
    c = copy.deepcopy(cfg)
    block, key = path.split(".")
    text = " ".join(str(c[block][key]).split())
    for phrase in LITERAL_PHRASES[path]:
        assert phrase in text.casefold()
        c[block][key] = re.sub(re.escape(phrase), "EDITED", text, flags=re.I)
        with pytest.raises(ck.GuardError, match=re.escape(f"{path} does not say {phrase!r}")):
            ck.check_settings(c, l3b)


@pytest.mark.parametrize(
    "edit, match",
    [
        (lambda c, b: c["reader"].update(batch_size=30), "batch_size"),
        (lambda c, b: c["reader"].update(model="claude-sonnet-5-5"), "reader model"),
        (lambda c, b: c["reader"].update(tools="web"), "tools"),
        (lambda c, b: c["reader"].update(billing="api_key"), "billing"),
        (lambda c, b: c["reader"]["seeds"].update(country=20261299), "seeds"),
        (lambda c, b: c["country"].update(verdicts=["correct", "wrong", "unsure"]), "country"),
        (lambda c, b: c["funder"].update(categories=["US federal", "other"]), "categories"),
        (lambda c, b: b["checks"]["countries"].update(seed=1), "checks.countries"),
        (
            lambda c, b: b["local_resolution"]["validation"].update(verdicts=["correct", "x"]),
            "verdicts",
        ),
        (lambda c, b: c.update(status="draft"), "status"),
    ],
)
def test_settings_numbers_and_lists_are_tied_to_the_code(cfg, l3b, edit, match):
    c, lb = copy.deepcopy(cfg), copy.deepcopy(l3b)
    edit(c, lb)
    with pytest.raises(ck.GuardError, match=match):
        ck.check_settings(c, lb)


def test_the_institution_verdicts_are_the_decided_ones(l3b):
    assert tuple(l3b["local_resolution"]["validation"]["verdicts"]) == ck.VERDICTS["institution"]


def test_new_seeds_are_not_used_by_another_step():
    used = set()
    for f in (ROOT / "config").glob("*.yaml"):
        if f.name != "checks_v2_1.yaml":
            used |= set(re.findall(r"2026\d{4}", f.read_text()))
    for s in (*ck.READ_SEEDS.values(), ck.CONTEXT_SEED):
        assert str(s) not in used


# --- The country draw (L8) --------------------------------------------------------------------


def synthetic_countries(n=1000):
    rows = []
    for i in range(n):
        status = "none" if i % 97 == 0 else "ambiguous" if i % 211 == 0 else "resolved"
        rows.append(
            {
                "unit_id": f"u{i:05d}",
                "country_code": None if status != "resolved" else "GB",
                "status": status,
                "text_readings": "CA|NZ|GB|BM" if status == "ambiguous" else None,
            }
        )
    return pd.DataFrame(rows).sample(frac=1, random_state=3)  # input order does not matter


def test_country_draw_is_reproducible_from_its_seeds():
    t = synthetic_countries()
    d1, h1 = ck.country_draw(t, 200, 20261229, 50, 20261230)
    d2, h2 = ck.country_draw(t.sample(frac=1, random_state=9), 200, 20261229, 50, 20261230)
    assert d1.equals(d2) and h1.equals(h2)
    assert list(d1["item"]) == [f"c{i:03d}" for i in range(1, 201)]
    assert list(h1["human_item"]) == [f"h{i:02d}" for i in range(1, 51)]
    assert set(h1["unit_id"]) <= set(d1["unit_id"]) and d1["unit_id"].is_unique
    d3, _ = ck.country_draw(t, 200, 20261231, 50, 20261230)
    assert set(d3["unit_id"]) != set(d1["unit_id"])
    _, h4 = ck.country_draw(t, 200, 20261229, 50, 20261299)
    assert set(h4["unit_id"]) != set(h1["unit_id"])


def test_country_draw_includes_every_status():
    """Simple random over every unit: no status is left out (none and ambiguous units of the
    synthetic frame are drawn when the draw takes them all)."""
    t = synthetic_countries(300)
    d, _ = ck.country_draw(t, 300, 1, 50, 2)
    assert set(d["status"]) == {"resolved", "none", "ambiguous"}


def test_country_items_are_shuffled_after_the_draw():
    """The drawn units are put in a seeded item order, not left in unit ID order."""
    d, h = ck.country_draw(synthetic_countries(), 200, 20261229, 50, 20261230)
    assert list(d["unit_id"]) != sorted(d["unit_id"])
    assert list(h["unit_id"]) != sorted(h["unit_id"])


# The real draw (28 Nov 2026, before draw-countries ran): sha256 of the 200 unit IDs in item
# order (c001 first: u260e2fc17d6f, uc9955b798df1, ue01be89581f4) and of the human 50 in
# human order (h01 u7c025a2f18f6, h02 uce6b27829d55).
REAL_DRAW_SHA = "bccfeccac08f2a231faa8765a3f3965ead0efe00187f05dbb53b38e67451caf2"
REAL_HUMAN_SHA = "b61af07bc199ff84a9a723148f70803cdbedd14004a0f4465de545755edac911"


@needs_data
def test_country_draw_on_the_real_table_is_fixed(script):
    t = script.checked_country_table()
    d1, h1 = ck.country_draw(t, 200, 20261229, 50, 20261230)
    d2, h2 = ck.country_draw(t, 200, 20261229, 50, 20261230)
    assert d1.equals(d2) and h1.equals(h2) and len(t) == ck.COUNTRY_UNITS
    sha = lambda ids: hashlib.sha256("\n".join(ids).encode()).hexdigest()  # noqa: E731
    assert list(d1["unit_id"][:3]) == ["u260e2fc17d6f", "uc9955b798df1", "ue01be89581f4"]
    assert sha(d1["unit_id"]) == REAL_DRAW_SHA and sha(h1["unit_id"]) == REAL_HUMAN_SHA


@needs_data
def test_the_drawn_country_texts_are_masked(script, tmp_path, pattern):
    """Every drawn country text is the unit text as checks_v2_1.mask gives it."""
    out = tmp_path / "out"
    script.main(["draw-countries", "--out", str(out)])
    items = json.loads((out / "data/countries/items_200.json").read_text())["items"]
    key = pd.read_csv(out / "data/countries/key.csv", dtype=str).set_index("item")
    raw = pd.read_parquet(REAL["units"], columns=["unit_id", "unit_text"]).set_index("unit_id")
    texts = [raw.at[key.at[it["item"], "unit_id"], "unit_text"] for it in items]
    assert [it["text"] for it in items] == [ck.mask(t, pattern) for t in texts]
    changed = sum(ck.mask(t, pattern) != li.visible_text(t) for t in texts)
    m = json.loads((out / "records/country_draw_manifest.json").read_text())
    # 3 by the L3 masking, and u60999045d284's phone number by this step's
    assert m["counts"]["texts_changed_by_masking"] == changed == 4


def test_the_country_prompt_lists_every_decided_usual_reading(tmp_path):
    """Review F6: the prompt listed 13 of the 31 decided usual readings ("Medexter Healthcare
    GmbH, Vienna" is Austria by its usual reading)."""
    prompt = " ".join(ck.system_prompt("country").split())
    usual = {k: v[1] for k, v in geo.AMBIGUOUS_NAMES.items() if v[1]}
    assert len(usual) == 31
    sentence = re.search(r"A few such names have a usual reading.*?\. The others", prompt).group(0)
    for name, code in usual.items():
        assert re.search(rf"(?<![\w.]){re.escape(name)}(?![\w])", sentence), name
        assert f"({code})" in sentence
    assert "Vienna: Austria (AT)" in sentence and "Lebanon: Lebanon (LB)" in sentence
    assert ck.prompt_problems("country", prompt) == []
    short = prompt.replace("Vienna: Austria (AT); ", "")
    with pytest.raises(ck.GuardError, match="every decided usual reading"):
        ck.system_prompt("country", _root_with("country", short, tmp_path))


def test_the_country_prompt_gives_a_territory_its_own_code(tmp_path):
    """Review RD5: drawn items c147 ("..., Hong Kong, China (Hong Kong), ...") and c152 are
    labeled Hong Kong (HK); rule 1 alone (the last place named) would give China."""
    prompt = ck.system_prompt("country")
    assert '"Hong Kong, China", "Taiwan, Republic of China", "San Juan, Puerto Rico, USA"' in prompt
    assert geo.unit_country("Dept X, University of Hong Kong, Hong Kong, China")[0] == "HK"
    assert (
        geo.unit_country("Dept X, University of Puerto Rico, San Juan, Puerto Rico, USA")[0] == "PR"
    )
    bare = prompt.replace("A territory named before its sovereign", "A place")
    with pytest.raises(ck.GuardError, match="territory sentence"):
        ck.system_prompt("country", _root_with("country", bare, tmp_path))


def _root_with(check_set, text, base):
    """A prompt root under `base` holding `text` as the set's prompt."""
    root = Path(base) / f"root_{check_set}"
    (root / "config/prompts").mkdir(parents=True)
    (root / ck.PROMPT_FILES[check_set]).write_text(text)
    return root


def test_country_labels_from_the_real_ambiguous_and_none_units():
    # u2607c39f28af "... Hamilton Glaucoma Center" (CA|NZ|GB|BM); ud9c7be27e3b9 "..., Congo"
    assert ck.country_label("ambiguous", None, "CA|NZ|GB|BM") == (
        "ambiguous",
        "ambiguous (the text leaves open: Canada (CA), New Zealand (NZ), United Kingdom (GB), "
        "Bermuda (BM))",
    )
    congo = ck.country_label("ambiguous", None, "CG|CD")
    assert congo[0] == "ambiguous" and "(CG)" in congo[1] and "(CD)" in congo[1]
    assert ck.country_label("none", None, None) == ("none", "no country")
    assert ck.country_label("resolved", "GB", None) == ("GB", "United Kingdom (GB)")
    with pytest.raises(ck.GuardError):
        ck.country_label("resolved", "", None)


def test_country_items_show_the_label_only():
    d = pd.DataFrame(
        [
            {
                "item": "c001",
                "unit_id": "u1",
                "status": "resolved",
                "country_code": "US",
                "source": "registry",
                "evidence": "Boston",
                "conflict": True,
                "multi_site": True,
                "text_readings": None,
            },
        ]
    )
    (it,) = ck.country_items(d, {"u1": "Dept X, Mass General, Boston"})
    assert set(it) == {"item", "text", "label", "label_shown"}
    assert "registry" not in json.dumps(it) and "Boston" in it["text"]


# --- Masking -----------------------------------------------------------------------------------


def test_masking_as_the_l3_readings(pattern):
    # real unit uac771f6882d1: "Hamilton Community Health Network (L.J.), Flint"
    assert ck.mask("Hamilton Community Health Network (L.J.), Flint", pattern) == (
        "Hamilton Community Health Network [initials], Flint"
    )
    # CLAUDE.md: a string with and without an e-mail suffix is one unit; the suffix never goes out
    t = (
        "Department of Medicine, University of Porto, Porto, Portugal. "
        "Electronic address: ab@up.pt.test"
    )
    m = ck.mask(t, pattern)
    assert "@" not in m and m.startswith("Department of Medicine, University of Porto")


# Review F2: four real texts the L3 masking leaves a phone number, a name or an initial in
# (the persons' names replaced here by Jane Roe and John Doe).
LEFT_BY_L3 = {
    # u60999045d284 (a country item)
    "Department of Media and Communication, City University of Hong Kong, M5010, 5/F Run Run "
    "Shaw Creative Media Centre, 18 Tat Hong Avenue, Hong Kong, China (Hong Kong), +(852) 3442 "
    "8868": ("+(852)", "[phone]"),
    # uc10e25457a26 (one of the 300 L3 items)
    "Department of Emergency, Hebei Traditional Chinese Medicine Hospital, Hebei University of "
    "Chinese Medicine, Shijiazhuang 050011, Hebei, China. Corresponding author: Jane Roe": (
        "Jane Roe",
        "Corresponding author: [name]",
    ),
    # u86cf933a6cb1 (an other unit, never read by L3)
    "Department of Critical Care Medicine, the First Affiliated Hospital of Nanjing Medical "
    "University, Nanjing 210029, Jiangsu, China. John Doe is working on the Department of "
    "Critical Care Medicine, Yangzhou Friendliness Hospital, Yangzhou 225002, Jiangsu, China. "
    "Corresponding author: John Doe": ("John Doe", "Corresponding author: [name]"),
    # u2236f121a94a
    "K.Lastname is an internal medicine house officer, Yale School of Medicine, New Haven, "
    "Connecticut": ("K.", "[name] is an internal medicine house officer"),
}


@pytest.mark.parametrize("text", sorted(LEFT_BY_L3))
def test_what_the_l3_masking_leaves_is_masked(pattern, text):
    gone, kept = LEFT_BY_L3[text]
    assert gone in li.mask_text(text, pattern)[0]
    m = ck.mask(text, pattern)
    assert gone not in m and kept in m and not ck.personal_leftovers(m)


def test_a_phone_or_name_left_in_a_message_is_never_sent(pattern):
    for text in LEFT_BY_L3:
        it = {"id": "1", "text": li.mask_text(text, pattern)[0], "label_shown": "China (CN)"}
        with pytest.raises(ck.GuardError, match="Nothing was sent"):
            ck.render_message("country", [it])
    # no phone: "(i + 12)" in a real name (u453db80f3055); "Lead contact" (u4820887a1e60)
    ok = "Hospital 12 de Octubre Research Institute (i + 12), 28041 Madrid, Spain"
    assert ck.mask(ok, pattern) == ok and not ck.personal_leftovers(ok)
    assert ck.mask("Lead contact", pattern) == "Lead contact"


@needs_data
def test_no_masked_unit_text_holds_a_phone_or_a_contact_name(pattern):
    """Over all 61,610 units: the masking leaves nothing the send guard refuses, and it changes
    the 21 texts the review found (5 phone numbers, 15 names, 1 initial)."""
    raw = pd.read_parquet(REAL["units"], columns=["unit_id", "unit_text"])
    changed = 0
    for t in raw["unit_text"]:
        m = ck.mask(t, pattern)
        assert not ck.personal_leftovers(m), m
        changed += m != li.mask_text(t, pattern)[0]
    assert changed == 21


def test_a_message_with_an_email_is_never_sent():
    it = {"id": "1", "text": "Dept, Univ X, contact a.b@example.org", "label_shown": "Spain (ES)"}
    with pytest.raises(ck.GuardError, match="e-mail"):
        ck.render_message("country", [it])


def test_an_unmasked_item_text_is_masked_in_the_reader_input(pattern):
    """items_300.json was masked at the draw; a text that were not would be masked here."""
    blind = [
        {
            "item": "v001",
            "unit_text": "Dept of Medicine (J.S.), Alpha University, London, UK",
            "institution_name": "Alpha University",
            "country_code": "GB",
            "city": "London",
            "types": "education",
            "parent_names": "",
        }
    ]
    key = pd.DataFrame([{"item": "v001", "unit_id": "u1", "institution_id": "0abcdef12"}])
    table = pd.DataFrame([{"unit_id": "u1", "institution_id": "0abcdef12"}])
    index = ck.NameIndex(
        {}, pd.DataFrame(columns=["local_id", "institution_name", "country_code", "city"])
    )
    items, _, changed = ck.institution_items(
        blind, key, table, {"u1": ""}, index, pattern, frozenset()
    )
    assert changed == 1 and "[initials]" in items[0]["text"] and "J.S." not in items[0]["text"]


def test_the_other_units_are_masked(pattern):
    """An other unit (u86cf933a6cb1, first round, never read by L3) loses its corresponding
    author's name."""
    other = [t for t in LEFT_BY_L3 if "John Doe" in t][0]
    blind = [
        {
            "item": "v001",
            "unit_text": "Department of Critical Care Medicine, Nanjing Medical University",
            "institution_name": "Nanjing Medical University",
            "country_code": "CN",
            "city": "Nanjing",
            "types": "education",
            "parent_names": "",
        }
    ]
    key = pd.DataFrame([{"item": "v001", "unit_id": "u1", "institution_id": "059gcgy73"}])
    table = pd.DataFrame({"unit_id": ["u1", "u86cf933a6cb1"], "institution_id": ["059gcgy73"] * 2})
    index = ck.NameIndex(
        {}, pd.DataFrame(columns=["local_id", "institution_name", "country_code", "city"])
    )
    items, _, _ = ck.institution_items(
        blind, key, table, {"u1": "", "u86cf933a6cb1": other}, index, pattern, frozenset()
    )
    (o,) = items[0]["others"]
    assert "John Doe" not in o and o.endswith("Corresponding author: [name]")


# --- The funder items (L9) ---------------------------------------------------------------------


def test_funder_human_order_is_l9_funders_draw():
    l9 = load_script("l9_funders")
    ids = list(range(10_000_000, 10_000_200))
    assert ck.funder_human_order(ids, 50, 20261232) == l9.draw(ids, 50, 20261232)


@needs_data
def test_funder_human_order_rederives_the_marked_50(pattern):
    raw = [json.loads(x) for x in REAL["funders"].read_text().splitlines() if x]
    order = ck.funder_human_order([r["pmid"] for r in raw], 50, 20261232)
    assert set(order) == {r["pmid"] for r in raw if r["in_human_check"]} and len(order) == 50
    items = ck.funder_items(raw, pattern)
    assert items[0]["text"] == "290-97-0018/PHS HHS/United States"  # the real first item
    assert items[0]["category"] == "US federal"


def test_funder_items_never_show_the_rules_working(pattern):
    raw = [
        {
            "item": 1,
            "pmid": 11737882,
            "category": "US federal",
            "category_detail": "US federal only",
            "us_federal_agencies": ["PHS"],
            "grant_countries": ["United States"],
            "in_human_check": True,
            "entries": [
                {
                    "text": "290-97-0018/PHS HHS/United States",
                    "federal_matches": ["HHS", "PHS"],
                    "rejected_matches": [],
                    "decision": "US federal: agency named",
                    "counted": True,
                    "award": 0,
                }
            ],
        }
    ]
    (it,) = ck.funder_items(raw, pattern)
    assert set(it) == {"item", "text", "grants", "category"}
    msg = ck.render_message("funder", [{"id": "1", **{k: it[k] for k in ck.SHOWN["funder"]}}])
    assert "agency named" not in msg and "federal_matches" not in msg and "detail" not in msg
    assert msg.splitlines()[2] == "[1] 290-97-0018/PHS HHS/United States"


# --- The institution context (false merges and splits) --------------------------------------


def dump_record(rid, name, cc="DE", city="Würzburg", status="active", aliases=()):
    return {
        "id": f"https://ror.org/{rid}",
        "status": status,
        "types": ["education"],
        "names": [
            {"value": name, "types": ["ror_display", "label"]},
            *({"value": a, "types": ["alias"]} for a in aliases),
        ],
        "locations": [{"geonames_details": {"country_code": cc, "name": city}}],
        "relationships": [],
    }


def test_similar_names_rank_by_jaccard_and_leave_out_the_own_id():
    dump = {
        "00fbnyb24": dump_record("00fbnyb24", "University of Würzburg"),
        "03pvr2g57": dump_record("03pvr2g57", "Universitätsklinikum Würzburg"),
        "02yzaka98": dump_record("02yzaka98", "University of Music Würzburg"),
        "01abcde12": dump_record("01abcde12", "University of Bonn", city="Bonn"),
        "09zzzzz99": dump_record("09zzzzz99", "Würzburg Old", status="withdrawn"),
    }
    reg = pd.DataFrame(
        [
            {
                "local_id": "LOC-0000000001",
                "institution_name": "Wurzburg University Clinic",
                "country_code": "DE",
                "city": "Würzburg",
            }
        ]
    )
    idx = ck.NameIndex(dump, reg)
    generic = ck.generic_words(["university", "clinic", "hospital"])
    got = idx.similar("University of Würzburg", "DE", "00fbnyb24", generic, 5)
    names = [e.name for e, _ in got]
    assert "University of Würzburg" not in names and "University of Bonn" not in names
    assert "Würzburg Old" not in names  # only active records
    assert names[0] == "University of Music Würzburg"  # 3 of 4 words shared
    assert "Wurzburg University Clinic" in names  # the local ID (the umlaut folded)
    assert idx.similar("University", "DE", "", generic, 5) == []  # only generic words


def test_similar_names_use_every_name_of_the_assigned_record():
    """Review RD3: "Universities of Montpellier" (a local ID, 1 unit) is 0.2 from the record's
    display name "Université de Montpellier", 0.5 from its English alias."""
    dump = {
        "051escj72": dump_record(
            "051escj72",
            "Université de Montpellier",
            cc="FR",
            city="Montpellier",
            aliases=("University of Montpellier",),
        )
    }
    reg = pd.DataFrame(
        [
            {
                "local_id": "LOC-00000000aa",
                "institution_name": "Universities of Montpellier",
                "country_code": "FR",
                "city": "Montpellier",
            }
        ]
    )
    idx = ck.NameIndex(dump, reg)
    generic = ck.generic_words(["university", "universite", "universities"])
    alone = idx.similar("Université de Montpellier", "FR", "051escj72", generic, 5)
    every = idx.similar(idx.names_by_id["051escj72"], "FR", "051escj72", generic, 5)
    assert [round(x, 2) for _, x in alone] == [0.2]
    assert [(e.name, round(x, 2)) for e, x in every] == [("Universities of Montpellier", 0.5)]


def test_institution_items_query_with_every_name_and_list_only_held_ids(pattern):
    """Review RD3 and RD2 in institution_items, with one name listed: for the item assigned
    "Université de Montpellier", the local ID "Universities of Montpellier" (0.5 through the
    record's English alias) outranks "Centre Hospitalier Universitaire de Montpellier" (0.33),
    which outranks it on the display name alone (0.2); a record that holds no unit ("Université
    de Montpellier Paul-Valéry" here, 0.6) is never listed."""
    dump = {
        "051escj72": dump_record(
            "051escj72",
            "Université de Montpellier",
            cc="FR",
            city="Montpellier",
            aliases=("University of Montpellier",),
        ),
        "00mthsf17": dump_record(
            "00mthsf17",
            "Centre Hospitalier Universitaire de Montpellier",
            cc="FR",
            city="Montpellier",
        ),
        "00qhdy563": dump_record(
            "00qhdy563", "Université de Montpellier Paul-Valéry", cc="FR", city="Montpellier"
        ),
    }
    reg = pd.DataFrame(
        [
            {
                "local_id": "LOC-00000000aa",
                "institution_name": "Universities of Montpellier",
                "country_code": "FR",
                "city": "Montpellier",
            }
        ]
    )
    blind = [
        {
            "item": "v001",
            "unit_text": "Department of Physiology, University of Montpellier, Montpellier, France",
            "institution_name": "Université de Montpellier",
            "country_code": "FR",
            "city": "Montpellier",
            "types": "education",
            "parent_names": "",
        }
    ]
    key = pd.DataFrame([{"item": "v001", "unit_id": "u1", "institution_id": "051escj72"}])
    table = pd.DataFrame(
        {
            "unit_id": ["u1", "u2", "u3"],
            "institution_id": ["051escj72", "LOC-00000000aa", "00mthsf17"],
        }
    )
    generic = ck.generic_words(["university", "universite", "universities"])
    index = ck.NameIndex(dump, reg)
    alone = index.similar(
        "Université de Montpellier",
        "FR",
        "051escj72",
        generic,
        1,
        keep={"00mthsf17", "LOC-00000000aa"},
    )
    assert [e.name for e, _ in alone] == ["Centre Hospitalier Universitaire de Montpellier"]
    items, context, _ = ck.institution_items(
        blind, key, table, {"u1": "", "u2": "", "u3": ""}, index, pattern, generic, n_similar=1
    )
    assert items[0]["similar"] == [{"name": "Universities of Montpellier", "city": "Montpellier"}]
    row = context.iloc[0]
    assert json.loads(row["similar_kinds"]) == ["local"] and json.loads(row["similar_units"]) == [1]
    assert row["id_kind"] == "ror"
    items, _, _ = ck.institution_items(
        blind, key, table, {"u1": "", "u2": "", "u3": ""}, index, pattern, generic
    )
    assert "Université de Montpellier Paul-Valéry" not in {x["name"] for x in items[0]["similar"]}


def test_similar_names_list_only_ids_that_hold_units():
    """Review RD2: 'Alejandro Otero Research Foundation (FIBAO)' listed the ROR record of the
    same foundation, which holds no unit: a duplicate there is no split in the data."""
    dump = {
        "05wrpbp17": dump_record(
            "05wrpbp17",
            "Fundación para la Investigación Biosanitaria de Andalucía Oriental - Alejandro Otero",
            cc="ES",
            city="Granada",
        ),
        "02f01mz90": dump_record(
            "02f01mz90", "Alejandro Otero Hospital Foundation", cc="ES", city="Granada"
        ),
    }
    reg = pd.DataFrame(
        [
            {
                "local_id": "LOC-00000000bb",
                "institution_name": "Alejandro Otero Research Foundation (FIBAO)",
                "country_code": "ES",
                "city": "Granada",
            }
        ]
    )
    idx = ck.NameIndex(dump, reg)
    generic = ck.generic_words(["foundation", "research", "hospital"])
    name = "Alejandro Otero Research Foundation (FIBAO)"
    every = idx.similar(name, "ES", "LOC-00000000bb", generic, 5)
    assert len(every) == 2
    table = pd.DataFrame(
        {"unit_id": ["u1", "u2"], "institution_id": ["LOC-00000000bb", "02f01mz90"]}
    )
    held = ck.units_by_id(table)
    kept = idx.similar(name, "ES", "LOC-00000000bb", generic, 5, keep=held)
    assert [e.id for e, _ in kept] == ["02f01mz90"]


def test_other_units_are_seeded_and_leave_out_the_unit():
    table = pd.DataFrame(
        {"unit_id": [f"u{i}" for i in range(12)], "institution_id": ["A"] * 10 + ["B", None]}
    )
    a = ck.other_units([("v1", "u3", "A"), ("v2", "u10", "B")], table, 5, 20261245)
    b = ck.other_units([("v1", "u3", "A"), ("v2", "u10", "B")], table, 5, 20261245)
    assert a == b and len(a["v1"]) == 5 and "u3" not in a["v1"] and a["v2"] == []
    assert a["v1"] == sorted(a["v1"])


# --- Reader batches, messages and the output check ------------------------------------------

BLOCK = re.compile(r"^\[(\d+)\] (.*)$", re.M)


def text_start(text):
    return li.collapse(text)[:40].strip()


def parse_blocks(message):
    """(id, text, the block's lines after the first) per block of a message."""
    out = []
    for block in message.split("\n\n")[1:]:
        first, *rest = block.splitlines()
        m = re.match(r"^\[(\d+)\] (.*)$", first)
        out.append((m.group(1), m.group(2), rest))
    return out


def set_of(message):
    head = message.split("\n", 1)[0]
    for s, h in ck.HEADERS.items():
        if re.sub(r"^Check these \d+ ", "", head) == h.split("{n} ", 1)[1].split("\n")[0]:
            return s
    raise AssertionError("not a check message")


def answers_for(message, choose=None):
    """Answers to every item of a message; `choose(set, id, text)` may give a verdict."""
    s = set_of(message)
    out = []
    for i, t, rest in parse_blocks(message):
        v = choose(s, i, t) if choose else "correct"
        a = {"id": i, "text_start": text_start(t), "verdict": v, "reason": "fake reason"}
        if s == "institution":
            others = sum(bool(re.match(r"^  \(\d+\) ", x)) for x in rest)
            similar = sum(bool(re.match(r"^  \([a-e]\) ", x)) for x in rest)
            a |= {
                "right_institution": "",
                "merge_verdict": "all_same" if others else "none_listed",
                "merge_items": "",
                "split_verdict": "no_duplicate" if similar else "none_listed",
                "split_items": "",
            }
            if others and int(i) % 7 == 0:
                a |= {"merge_verdict": "some_differ", "merge_items": "1"}
            if similar and int(i) % 5 == 0:
                a |= {"split_verdict": "duplicate", "split_items": "a"}
        elif s == "country":
            label = re.search(r"\(([A-Z]{2})\)$", rest[0])
            a["reader_label"] = ""
            if v == "wrong_country":
                a["reader_label"] = "FR" if not label or label.group(1) != "FR" else "DE"
        else:
            cat = rest[-1].split(": ", 1)[1]
            a["reader_category"] = ""
            if v == "wrong_category":
                a["reader_category"] = [c for c in ck.FUNDER_CATEGORIES if c != cat][0]
        out.append(a)
    return out


def cli_json(answers, **extra):
    out = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": "",
        "structured_output": {"answers": answers},
        "modelUsage": {"claude-opus-5-5": {"outputTokens": 900, "costUSD": 0.6}},
        "total_cost_usd": 0.6,
        "duration_ms": 60000,
        "session_id": "fake",
        "num_turns": 1,
        "usage": {
            "input_tokens": 10,
            "output_tokens": 900,
            "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0},
        },
        "permission_denials": [],
    }
    out.update(extra)
    return json.dumps(out)


USAGE_JSON = json.dumps(
    {
        "type": "result",
        "subtype": "error",
        "is_error": True,
        "result": "You've hit your usage limit",
    }
)
OVERLOADED_JSON = json.dumps(
    {
        "type": "result",
        "subtype": "error",
        "is_error": True,
        "result": "API Error: overloaded",
        "api_error_status": 529,
    }
)


def fake_cli(behavior=("ok",), choose=None):
    """A runner answering every item of a check message. `behavior`: kinds per call (the last
    repeats): ok | shift (the L3 scratch test's pattern) | wrong_id | missing | usage |
    overloaded | web | other_model."""
    calls = []

    def runner(cmd, stdin, cwd, timeout):
        calls.append(stdin)
        kind = behavior[min(len(calls), len(behavior)) - 1]
        if kind == "usage":
            return 1, USAGE_JSON, ""
        if kind == "overloaded":
            return 1, OVERLOADED_JSON, ""
        ans = answers_for(stdin, choose)
        if kind == "shift":
            starts = [a["text_start"] for a in ans]
            for k in range(len(ans)):
                ans[k]["text_start"] = (
                    starts[k - 1] if k else "Not the text of any item at all here"
                )
        if kind == "wrong_id":
            ans[0]["id"] = "99"
        if kind == "missing":
            ans = ans[:-1]
        extra = {}
        if kind == "web":
            extra["usage"] = {
                "server_tool_use": {"web_search_requests": 1, "web_fetch_requests": 0}
            }
        if kind == "other_model":
            extra["modelUsage"] = {"claude-other": {"outputTokens": 9}}
        return 0, cli_json(ans, **extra), ""

    return runner, calls


def country_stage(tmp_path, protocol, n=6, text=None):
    items = [
        {
            "item": f"c{i:03d}",
            "text": text(i) if text else f"Department {i}, Alpha University, Pamplona {i}, Spain",
            "label": "ES",
            "label_shown": "Spain (ES)",
        }
        for i in range(1, n + 1)
    ]
    stage = tmp_path / "country"
    for b in ck.reader_batches("country", items, 20261247, 25):
        li.wl.write_json(stage / "batches" / f"{b['batch_id']}.json", b)
    spec = ck.check_spec("country", stage, protocol["labeling"]["cli"])
    return spec, li.run_settings(protocol, 1)


def quiet(sleeps=None):
    return {
        "sleep": (sleeps.append if sleeps is not None else (lambda s: None)),
        "log": lambda m: None,
    }


def log_of(spec):
    return [json.loads(x) for x in (spec.stage_dir / "log.jsonl").read_text().splitlines()]


def test_the_answer_schema_allows_no_other_field_or_verdict():
    for s in ck.SETS:
        schema = ck.answer_schema(s)
        item = schema["properties"]["answers"]["items"]
        assert schema["additionalProperties"] is False and item["additionalProperties"] is False
        assert item["required"] == ck.ANSWER_FIELDS[s]
        assert item["properties"]["verdict"]["enum"] == list(ck.VERDICTS[s])
    props = ck.answer_schema("institution")["properties"]["answers"]["items"]["properties"]
    assert props["merge_verdict"]["enum"] == list(ck.MERGE_VERDICTS)
    assert props["split_verdict"]["enum"] == list(ck.SPLIT_VERDICTS)
    cat = ck.answer_schema("funder")["properties"]["answers"]["items"]["properties"]
    assert cat["reader_category"]["enum"] == ["", *ck.FUNDER_CATEGORIES]


def test_the_call_is_the_l3_readings_call(protocol):
    spec = ck.check_spec("institution", Path("/tmp/x"), protocol["labeling"]["cli"])
    cmd = spec.command
    assert cmd[cmd.index("--model") + 1] == "claude-opus-5-5"
    assert cmd[cmd.index("--effort") + 1] == "high"
    assert cmd[cmd.index("--tools") + 1] == "" and "--json-schema" in cmd
    assert cmd[cmd.index("--max-budget-usd") + 1] == "5.0"
    assert cmd[cmd.index("--permission-mode") + 1] == "dontAsk"
    schema = json.loads(cmd[cmd.index("--json-schema") + 1])
    props = schema["properties"]["answers"]["items"]["properties"]
    assert props["verdict"]["enum"] == list(ck.VERDICTS["institution"])
    assert list(props) == ck.ANSWER_FIELDS["institution"]


def test_a_good_batch_is_saved_and_verified(tmp_path, protocol):
    spec, rs = country_stage(tmp_path, protocol)
    runner, calls = fake_cli(["ok"])
    out = li.run_reading(spec, rs, runner=runner, **quiet())
    assert out["done"] == 1 and len(calls) == 1 and li.reading_complete(spec.stage_dir)
    answers = li.load_answers(spec.stage_dir)
    assert set(answers) == {f"c{i:03d}" for i in range(1, 7)}  # the saved records carry the item
    assert li.verify_reading(spec)["labels_verified"] == 1
    assert (spec.stage_dir / "attempts" / "cb0001.a1.stdin.txt").exists()
    assert (spec.stage_dir / "attempts" / "cb0001.a1.stderr.txt").exists()
    t = ck.verdict_table("country", answers)
    assert list(t.columns) == ["item", "verdict", "reader_label", "reason", "batch_id"]


def test_a_shifted_batch_is_run_again_once_then_failed_and_pauses(tmp_path, protocol):
    """The L3 scratch test: one reader's answers shifted by one unit after item 55."""
    spec, rs = country_stage(tmp_path, protocol)
    runner, calls = fake_cli(["shift", "shift"])
    out = li.run_reading(spec, rs, runner=runner, **quiet())
    assert len(calls) == 2 and out["failed"] == 1 and out["paused"]
    errs = [e for e in log_of(spec) if e.get("status") == "invalid_output"]
    assert len(errs) == 2 and any("text_start" in x for x in errs[0]["errors"])
    runner, calls = fake_cli(["ok"])
    out = li.run_reading(spec, rs, runner=runner, retry_failed=True, **quiet())
    assert out["done"] == 1 and li.verify_reading(spec)["labels_verified"] == 1


@pytest.mark.parametrize(
    "kind, error",
    [
        ("wrong_id", "unexpected id"),
        ("missing", "missing"),
        ("web", "web requests"),
        ("other_model", "model"),
    ],
)
def test_wrong_id_missing_item_web_and_model_fail_the_output_check(tmp_path, protocol, kind, error):
    spec, rs = country_stage(tmp_path, protocol)
    runner, calls = fake_cli([kind, "ok"])
    out = li.run_reading(spec, rs, runner=runner, **quiet())
    assert out["done"] == 1 and len(calls) == 2  # failed once, passed on the second attempt
    first = [e for e in log_of(spec) if e.get("attempt") == 1][0]
    assert first["status"] == "invalid_output" and any(error in x for x in first["errors"])


def test_an_infra_error_is_waited_out(tmp_path, protocol):
    spec, rs = country_stage(tmp_path, protocol)
    runner, calls = fake_cli(["overloaded", "overloaded", "ok"])
    sleeps = []
    out = li.run_reading(spec, rs, runner=runner, **quiet(sleeps))
    assert out["done"] == 1 and sleeps == [60.0, 120.0] and len(calls) == 3


def test_a_usage_limit_pauses_and_a_resume_finishes(tmp_path, protocol):
    spec, rs = country_stage(tmp_path, protocol, n=60)  # 3 batches
    runner, calls = fake_cli(["ok", "usage"])
    out = li.run_reading(spec, rs, runner=runner, **quiet())
    assert out["paused"] and out.get("failed", 0) == 0 and not (spec.stage_dir / "failed").exists()
    st = labeling_v2.stage_status(spec.stage_dir)
    assert list(st.values()).count("done") == 1
    runner, calls = fake_cli(["ok"])
    out = li.run_reading(spec, rs, runner=runner, **quiet())
    assert out["done"] == 2 and len(calls) == 2 and li.reading_complete(spec.stage_dir)
    assert li.verify_reading(spec)["labels_verified"] == 3


def test_resume_keeps_done_batches(tmp_path, protocol):
    spec, rs = country_stage(tmp_path, protocol, n=60)
    runner, calls = fake_cli(["ok"])
    li.run_reading(spec, rs, runner=runner, limit=1, **quiet())
    assert len(calls) == 1
    li.run_reading(spec, rs, runner=runner, **quiet())
    assert len(calls) == 3 and li.reading_complete(spec.stage_dir)


def test_a_copy_a_few_characters_off_passes_but_not_a_misspelled_one(tmp_path, protocol):
    """r2b0152: the text reads "Bascom Palmar Eye Institute" and Opus copied "Bascom Palmer";
    the copy check refuses a copy that is not the text's start."""
    text = "Bascom Palmar Eye Institute, University of Miami, Miami, FL, USA"
    item = {
        "id": "1",
        "unit_id": "c001",
        "text": text,
        "label": "US",
        "label_shown": "United States (US)",
    }
    good = {
        "id": "1",
        "text_start": text[:43],
        "verdict": "correct",
        "reader_label": "",
        "reason": "r",
    }
    recs, errs = ck.validate_answers("country", {"answers": [good]}, [item])
    assert not errs and recs[0]["verdict"] == "correct"
    bad = {**good, "text_start": "Bascom Palmer Eye Institute, University o"}
    _, errs = ck.validate_answers("country", {"answers": [bad]}, [item])
    assert any("text_start" in e for e in errs)


def inst_item(others=2, similar=1):
    return {
        "id": "1",
        "unit_id": "v001",
        "text": "Department of Biochemistry, University of Wurzburg, Wurzburg, Germany",
        "institution_name": "University of Würzburg",
        "country_code": "DE",
        "city": "Würzburg",
        "types": "education",
        "parent_names": "",
        "others": [
            "Wurzburg University Clinic, Wurzburg, Germany",
            "Institute of Clinical Epidemiology, University of Wurzburg",
        ][:others],
        "similar": [{"name": "Universitätsklinikum Würzburg", "city": "Würzburg"}][:similar],
    }


def inst_answer(it, **kw):
    return {
        "id": "1",
        "text_start": text_start(it["text"]),
        "verdict": "correct",
        "right_institution": "",
        "merge_verdict": "some_differ",
        "merge_items": "1",
        "split_verdict": "duplicate",
        "split_items": "a",
        "reason": "r",
        **kw,
    }


@pytest.mark.parametrize(
    "kw, others, similar, error",
    [
        ({}, 2, 1, None),  # unit (1) "Wurzburg University Clinic" names the hospital
        ({"merge_verdict": "none_listed"}, 2, 1, "none_listed, but 2"),
        ({"merge_verdict": "all_same", "merge_items": ""}, 0, 1, "must be none_listed"),
        ({"merge_items": "3"}, 2, 1, "does not list entries 1..2"),
        ({"merge_items": "1, 3"}, 2, 1, "does not list entries 1..2"),  # 2 listed, not 3
        ({"merge_items": ""}, 2, 1, "does not list"),
        ({"split_items": "b"}, 2, 1, "does not list entries"),
        ({"split_verdict": "maybe"}, 2, 1, "is not one of"),
        ({"verdict": "wrong"}, 2, 1, "verdict 'wrong'"),
        ({"reason": ""}, 2, 1, "no reason"),
    ],
)
def test_institution_output_check(kw, others, similar, error):
    it = inst_item(others, similar)
    ans = inst_answer(it, **kw)
    if others == 0 and "merge_verdict" not in kw:
        ans["merge_verdict"] = "none_listed"
    recs, errs = ck.validate_answers("institution", {"answers": [ans]}, [it])
    if error is None:
        assert not errs and recs[0]["merge_verdict"] == "some_differ"
    else:
        assert any(error in e for e in errs), errs


@pytest.mark.parametrize(
    "s, kw, error",
    [
        ("country", {"verdict": "wrong_country", "reader_label": "ES"}, "assigned country"),
        ("country", {"verdict": "wrong_country", "reader_label": "Spain"}, "ISO alpha-2"),
        ("country", {"verdict": "should_be_none_or_ambiguous", "reader_label": "FR"}, "none or"),
        ("funder", {"verdict": "wrong_category", "reader_category": "US federal"}, "assigned"),
        ("funder", {"verdict": "wrong_category", "reader_category": "federal"}, "not a category"),
    ],
)
def test_country_and_funder_output_checks(s, kw, error):
    if s == "country":
        it = {
            "id": "1",
            "unit_id": "c001",
            "text": "Universidad Publica de Navarra, Pamplona, Spain",
            "label": "ES",
            "label_shown": "Spain (ES)",
        }
        base = {"id": "1", "text_start": text_start(it["text"]), "reader_label": "", "reason": "r"}
    else:
        it = {
            "id": "1",
            "unit_id": "f001",
            "text": "290-97-0018/PHS HHS/United States",
            "grants": ["290-97-0018/PHS HHS/United States"],
            "category": "US federal",
        }
        base = {"id": "1", "text_start": it["text"], "reader_category": "", "reason": "r"}
    _, errs = ck.validate_answers(s, {"answers": [{**base, **kw}]}, [it])
    assert any(error in e for e in errs), errs


def test_reader_batches_never_hold_two_items_with_one_start():
    """Three real funder items begin "WT_/Wellcome Trust/United Kingdom": they go to three
    batches, so a copy fits one item of its batch only."""
    items = [
        {
            "item": f"f{i:03d}",
            "text": "WT_/Wellcome Trust/United Kingdom"
            if i < 4
            else f"R01 DK{100000 + i}/DK/NIDDK NIH HHS/United States",
            "grants": ["x"],
            "category": "US federal",
        }
        for i in range(1, 76)
    ]
    for it in items:
        it["grants"] = [it["text"]]
    batches = ck.reader_batches("funder", items, 20261248, 25)
    assert len(batches) == 3
    for b in batches:
        starts = [li.start_key(it["text"]) for it in b["items"]]
        assert len(starts) == len(set(starts))
    assert sorted(it["unit_id"] for b in batches for it in b["items"]) == [
        it["item"] for it in items
    ]


# --- Blinding ----------------------------------------------------------------------------------


def test_blinding_finds_route_labels_ids_and_words():
    assert ck.blinding_problems("x first_round y")
    assert ck.blinding_problems("see LOC-0123456789")
    assert ck.blinding_problems("id 00fbnyb24 here", ids={"00fbnyb24"})
    assert ck.blinding_problems("x", "the route was", ())
    assert ck.blinding_problems("x", "Opus said", ())
    # a real address: "Janssen Research and Development, Johnson & Johnson, 1000 Route 202 South"
    text = "Janssen Research and Development, Johnson & Johnson, 1000 Route 202 South, Raritan"
    it = {"id": "1", "text": text, "label_shown": "United States (US)"}
    msg = ck.render_message("country", [it])
    assert not ck.blinding_problems(msg, ck.message_structure("country", [it]))


def test_every_reader_message_structure_is_blind():
    items = {
        "institution": [inst_item()],
        "country": [
            {"id": "1", "unit_id": "c001", "text": "t", "label": "ES", "label_shown": "Spain (ES)"}
        ],
        "funder": [
            {"id": "1", "unit_id": "f001", "text": "g", "grants": ["g"], "category": "US federal"}
        ],
    }
    for s, its in items.items():
        st = ck.message_structure(s, its)
        assert not ck.blinding_problems(st, st), s
        prompt = ck.system_prompt(s)
        assert not ck.blinding_problems(prompt, prompt), s


# --- Import of the first author's answers -----------------------------------------------------


def page_doc():
    items = []
    for s, p in ck.PAGE_PREFIX.items():
        for k in range(1, 51):
            it = {"item": f"{p}{k:02d}", "set": s}
            if s == "institution":
                it |= {
                    "text": "t",
                    "others": ["o"] if k % 2 else [],
                    "similar": [{"name": "n", "city": ""}],
                }
            items.append(it)
    return ck.store_document(items)


def write_answers(folder, doc, at, skip=(), **override):
    folder.mkdir(parents=True, exist_ok=True)
    for it in doc["items"]:
        if it["item"] in skip:
            continue
        body = {
            "rater": "A",
            "item": it["item"],
            "set": it["set"],
            "verdict": "correct",
            "merge": "all_same" if it.get("others") else "",
            "split": "no_duplicate" if it.get("similar") else "",
            "note": "",
            "at": at,
        }
        body.update(override.get(it["item"], {}))
        (folder / f"A-{it['item']}.json").write_text(json.dumps(body))


BUILT = "2026-11-28T18:00:00+00:00"
LATER = "2026-11-28T19:00:00.000Z"


def test_import_reads_every_answer(tmp_path):
    doc = page_doc()
    write_answers(tmp_path / "answers", doc, LATER, **{"I02": {"merge": ""}})
    a = ck.read_page_answers(tmp_path / "answers", doc["items"], BUILT)
    assert len(a) == 150 and set(a["verdict"]) == {"correct"}
    assert a.set_index("item").at["I02", "merge_verdict"] == "none_listed"  # nothing listed


@pytest.mark.parametrize(
    "kw, error",
    [
        ({"at": "2026-11-28T17:59:00+00:00"}, "before the page was built"),
        ({"at": "2026-11-28T19:00:00"}, "before the page was built"),  # no zone
        ({"skip": ("C07",)}, "C07: no verdict"),
        ({"override": {"I01": {"merge": ""}}}, "I01: no merge or split verdict"),
        ({"override": {"I03": {"merge": "none_listed"}}}, "not allowed here"),
        ({"override": {"F01": {"verdict": "wrong_country"}}}, "is not one of funder"),
        ({"override": {"C01": {"set": "funder"}}}, "set 'funder'"),
        ({"override": {"I02": {"merge": "some_differ"}}}, "where nothing is listed"),
        # the units or names picked (review RD2: the page's note was free text import never read)
        ({"override": {"I01": {"merge": "some_differ"}}}, "I01: Some differ or Duplicate without"),
        ({"override": {"I01": {"merge": "some_differ", "merge_items": "2"}}}, "are not listed"),
        ({"override": {"I01": {"merge_items": "1"}}}, "picked without some_differ"),
        ({"override": {"I04": {"split": "duplicate", "split_items": "b"}}}, "are not listed"),
        ({"override": {"I02": {"merge_items": "1"}}}, "where nothing is listed"),
    ],
)
def test_import_refusals(tmp_path, kw, error):
    doc = page_doc()
    write_answers(
        tmp_path / "answers", doc, kw.get("at", LATER), kw.get("skip", ()), **kw.get("override", {})
    )
    with pytest.raises(ck.GuardError, match=re.escape(error)):
        ck.read_page_answers(tmp_path / "answers", doc["items"], BUILT)


def test_import_reads_the_units_and_names_picked(tmp_path):
    doc = page_doc()
    over = {
        "I01": {"merge": "some_differ", "merge_items": "1"},
        "I04": {"split": "duplicate", "split_items": "a"},
    }
    write_answers(tmp_path / "answers", doc, LATER, **over)
    a = ck.read_page_answers(tmp_path / "answers", doc["items"], BUILT).set_index("item")
    assert (a.at["I01", "merge_verdict"], a.at["I01", "merge_items"]) == ("some_differ", "1")
    assert (a.at["I04", "split_verdict"], a.at["I04", "split_items"]) == ("duplicate", "a")
    assert a.at["I03", "merge_items"] == "" and a.at["I03", "split_items"] == ""


def test_import_refuses_an_answer_to_another_item(tmp_path):
    doc = page_doc()
    write_answers(tmp_path / "answers", doc, LATER)
    (tmp_path / "answers" / "A-X99.json").write_text(json.dumps({"rater": "A", "item": "X99"}))
    with pytest.raises(ck.GuardError, match="not an answer"):
        ck.read_page_answers(tmp_path / "answers", doc["items"], BUILT)


def test_the_store_must_hash_to_the_items_file():
    doc = page_doc()
    ck.check_store(copy.deepcopy(doc), doc)
    bad = copy.deepcopy(doc)
    bad["items"][0]["text"] = "changed"
    with pytest.raises(ck.GuardError, match="not the page's items"):
        ck.check_store(bad, doc)
    bad = copy.deepcopy(doc)
    bad["rater"] = "B"
    with pytest.raises(ck.GuardError):
        ck.check_store(bad, doc)
    bad = copy.deepcopy(doc)
    bad["n"] = 149  # the items unchanged, the count not
    with pytest.raises(ck.GuardError, match="not the page's items"):
        ck.check_store(bad, doc)


# --- Scoring by hand ---------------------------------------------------------------------------


def test_wilson_by_hand():
    lo, hi = ck.wilson_p(0.9, 100)
    assert (round(lo, 4), round(hi, 4)) == (0.8256, 0.9448)
    assert ck.wilson_p(0.9, 100) == pytest.approx(labeling_v2.wilson(90, 100))
    assert ck.share(47, 50)["ci95"] == pytest.approx([0.8378, 0.9794], abs=1e-4)


def test_weighted_overall_by_hand():
    """95/100, 90/100, 80/100 weighted by the real route units 45,254, 7,142 and 8,175."""
    r = ck.weighted_overall(
        {"first_round": (95, 100), "offline_ror": (90, 100), "local": (80, 100)},
        {"first_round": 45254, "offline_ror": 7142, "local": 8175},
    )
    w = [45254 / 60571, 7142 / 60571, 8175 / 60571]
    p = w[0] * 0.95 + w[1] * 0.90 + w[2] * 0.80
    var = (w[0] ** 2 * 0.95 * 0.05 + w[1] ** 2 * 0.9 * 0.1 + w[2] ** 2 * 0.8 * 0.2) / 100
    assert r["share"] == pytest.approx(p) and round(p, 4) == 0.9239
    assert r["n_effective"] == pytest.approx(min(300, p * (1 - p) / var))
    assert r["ci95"] == pytest.approx(list(ck.wilson_p(p, r["n_effective"])))
    perfect = ck.weighted_overall({"a": (100, 100), "b": (100, 100)}, {"a": 1, "b": 3})
    assert perfect["share"] == 1 and perfect["n_effective"] == 200  # zero variance: the items read


def test_the_effective_n_is_capped_at_the_items_read():
    """Strata far apart (100/100, 99/100, 50/100 at the real route units): p(1 - p) over the
    stratified variance is about 1,360, above the 300 items read; the interval uses 300."""
    r = ck.weighted_overall(
        {"first_round": (100, 100), "offline_ror": (99, 100), "local": (50, 100)},
        {"first_round": 45254, "offline_ror": 7142, "local": 8175},
    )
    w = [45254 / 60571, 7142 / 60571, 8175 / 60571]
    var = (w[1] ** 2 * 0.99 * 0.01 + w[2] ** 2 * 0.25) / 100
    assert r["share"] * (1 - r["share"]) / var > 1300
    assert r["n_effective"] == 300 and r["ci95"] == pytest.approx(
        list(ck.wilson_p(r["share"], 300))
    )


def test_kappa_by_hand():
    a = ["correct"] * 6 + ["wrong_level"] * 4
    b = ["correct"] * 5 + ["wrong_level"] * 5
    r = ck.agreement(a, b, ck.VERDICTS["institution"])
    # po = 0.9; pe = 0.6*0.5 + 0.4*0.5 = 0.5; kappa = 0.8
    assert r["agree"] == 9 and r["kappa"] == pytest.approx(0.8)
    assert "kappa_ci95" in r and r["confusion"]["correct"]["wrong_level"] == 1
    assert r["agreement_ci95"] == pytest.approx(list(labeling_v2.wilson(9, 10)))
    assert r["not_reference"] == {"reference": "correct", "either": 5, "opus": 4, "uday": 5}


def test_ac1_beside_kappa_when_one_verdict_dominates():
    """Review RD4: all 200 drawn country units are ordinary; 49 of 50 agreeing with all but one
    verdict correct gives kappa 0. AC1: po 0.98, pe = (0.99 * 0.01 * 2) / 3 = 0.0066,
    (0.98 - 0.0066) / 0.9934 = 0.9799."""
    a = ["correct"] * 50
    b = ["correct"] * 49 + ["wrong_country"]
    r = ck.agreement(a, b, ck.VERDICTS["country"])
    assert r["kappa"] == pytest.approx(0.0) and r["kappa_uninformative"]
    assert r["ac1"] == pytest.approx((0.98 - 0.0066) / (1 - 0.0066))
    assert r["dominant"] == {"verdict": "correct", "share": 0.99}
    assert r["not_reference"]["either"] == 1 and "ac1_ci95" in r
    lo, hi = r["ac1_ci95"]
    assert lo <= r["ac1"] <= hi
    even = ck.agreement(
        ["correct", "unsure"] * 10, ["correct", "unsure"] * 10, ["correct", "unsure"]
    )
    assert not even["kappa_uninformative"] and even["ac1"] == pytest.approx(1.0)


def test_merge_and_split_agreement_leave_out_items_with_nothing_listed():
    """Review F3: 11 of the first author's 50 list no other units, both sides none_listed by
    rule. 33 of the 39 listed items agreeing is reported as 33 of 39, not 44 of 50."""
    items = [f"v{i:03d}" for i in range(50)]
    listed = {v: i >= 11 for i, v in enumerate(items)}
    uday = {v: ("none_listed" if not listed[v] else "all_same") for v in items}
    opus = dict(uday)
    for v in items[11:17]:
        opus[v] = "some_differ"
    for v in items[40:45]:
        uday[v] = opus[v] = "some_differ"
    r = ck.list_agreement(opus, uday, listed, ck.MERGE_VERDICTS)
    assert r["n"] == 39 and r["agree"] == 33 and r["items_with_nothing_listed"] == 11
    assert "none_listed" not in r["confusion"]
    a = [opus[v] for v in items[11:]]
    b = [uday[v] for v in items[11:]]
    assert r["kappa"] == pytest.approx(labeling_v2.cohen_kappa(a, b))
    inflated = ck.agreement([opus[v] for v in items], [uday[v] for v in items], ck.MERGE_VERDICTS)
    assert inflated["agree"] == 44 and inflated["kappa"] > r["kappa"]


def test_unsure_counts_as_not_correct_and_uday_stands():
    s = ck.correct_shares(["correct", "correct", "unsure", "wrong_level"])
    assert s["correct"]["k"] == 2 and s["correct"]["n"] == 4
    assert s["correct_excluding_unsure"]["n"] == 3
    assert ck.with_human({"v1": "correct", "v2": "unsure"}, {"v2": "wrong_level"}) == {
        "v1": "correct",
        "v2": "wrong_level",
    }
    with pytest.raises(ck.GuardError):
        ck.with_human({"v1": "correct"}, {"v9": "correct"})
    assert ck.country_verdict("should_be_none_or_ambiguous", "none") == "correct"
    # the Hamilton unit (ambiguous): no country and ambiguous are one label
    assert ck.country_verdict("should_be_none_or_ambiguous", "ambiguous") == "correct"
    assert ck.country_verdict("should_be_none_or_ambiguous", "GB") == "should_be_none_or_ambiguous"


def test_the_gate_is_named_plainly():
    assert not ck.gate_l3({"share": 0.94})["met"]
    assert "the target is missed" in ck.gate_l3({"share": 0.94})["plainly"]
    assert ck.gate_l3({"share": 0.95})["met"]


def test_institution_estimates_report_merges_and_splits_apart():
    route = {f"v{i}": ck.STRATA[i % 3] for i in range(9)}
    v = {k: "correct" for k in route}
    m = {k: ("some_differ" if k == "v2" else "all_same") for k in route}  # v2 is local
    s = {k: ("duplicate" if k == "v0" else "none_listed") for k in route}
    r = ck.institution_estimates(v, m, s, route, {"first_round": 1, "offline_ror": 1, "local": 1})
    assert r["false_merges"]["local_keys"]["k"] == 1 and r["false_merges"]["local_keys"]["n"] == 3
    fs = r["false_splits"]["by_route"]["first_round"]
    assert {k: fs[k] for k in ("k", "n", "unsure")} == {"k": 1, "n": 1, "unsure": 0}
    assert r["overall_weighted"]["share"] == 1


def test_false_merges_per_local_key_per_item_and_with_unsure():
    """Review RD8: the 48 of 100 local items under a one-unit key cannot be false merges; the
    share is given over the keys with more than one unit, over all local items, and with unsure
    counted as merges. Here 10 local items: 4 list nothing, 1 some_differ, 1 unsure, 4 all_same."""
    route = {f"v{i:02d}": "local" for i in range(10)} | {"v10": "first_round", "v11": "offline_ror"}
    merges = dict.fromkeys(route, "all_same")
    for k in ("v00", "v01", "v02", "v03"):
        merges[k] = "none_listed"
    merges["v04"], merges["v05"] = "some_differ", "unsure"
    v = dict.fromkeys(route, "correct")
    w = dict.fromkeys(ck.STRATA, 1)
    r = ck.institution_estimates(v, merges, dict.fromkeys(route, "none_listed"), route, w)
    fm = r["false_merges"]["local_keys"]
    assert (fm["k"], fm["n"], fm["unsure"]) == (1, 6, 1)  # unsure is no false merge here
    assert (fm["per_item"]["k"], fm["per_item"]["n"]) == (1, 10)
    assert (fm["unsure_as_merge"]["k"], fm["unsure_as_merge"]["n"]) == (2, 6)


def test_false_splits_by_the_kind_of_pair():
    """Review RD2: the item 'Hospital Universitari i Politècnic La Fe' (a ROR record) listing
    the local ID 'Hospital Universitario La Fe' (1 unit) is a split the local route made: a
    local with ROR pair, whatever the item's route. A duplicate whose other ID holds no unit is
    no split in the data and is reported apart."""
    splits = {"v082": "duplicate", "v200": "duplicate", "v201": "no_duplicate"}
    items = {"v082": "a", "v200": "b", "v201": ""}
    context = {
        "v082": {"id_kind": "ror", "similar_kinds": ["local", "ror"], "similar_units": [1, 4]},
        "v200": {"id_kind": "local", "similar_kinds": ["local", "ror"], "similar_units": [2, 0]},
        "v201": {"id_kind": "ror", "similar_kinds": ["ror"], "similar_units": [3]},
    }
    r = ck.split_pairs(splits, items, context)
    assert (r["local with ROR"]["k"], r["local with ROR"]["n"]) == (1, 2)
    assert r["local with ROR"]["other_id_holds_no_unit"] == 1  # v200 (b): its ROR ID holds none
    assert (r["ROR with ROR"]["k"], r["ROR with ROR"]["n"]) == (0, 2)
    assert (r["local with local"]["k"], r["local with local"]["n"]) == (0, 1)
    assert ck.pair_kind("ror", "local") == "local with ROR" == ck.pair_kind("local", "ror")


# --- The CLI: write once, pins, scratch mode ------------------------------------------------


def test_a_reader_item_with_another_field_is_refused(script):
    """A prepared item may hold only the fields its set shows: a route beside them stops."""
    it = {"item": "c001", "text": "Universidad Publica de Navarra, Pamplona, Spain"}
    it |= {"label": "ES", "label_shown": "Spain (ES)"}
    batches = ck.reader_batches("country", [it], 20261247, 25)
    script.check_blind("country", [it], batches, set())
    with pytest.raises(SystemExit, match="holds the fields"):
        script.check_blind("country", [{**it, "route": "x"}], batches, set())


def test_the_page_build_refuses_an_id_in_the_items_file():
    page = load_script("checks_page")
    data = page.page_data({s: ck.system_prompt(s) for s in ck.SETS})
    html = page.build(
        (ROOT / "scripts/revision/checks_page/template.html").read_text(),
        (ROOT / "scripts/revision/checks_page/script.js").read_text(),
        data,
    )
    doc = page_doc()
    page.check_page(html, doc, {"00fbnyb24"})
    bad = copy.deepcopy(doc)
    bad["items"][0]["similar"] = [{"name": "University of Würzburg 00fbnyb24", "city": ""}]
    with pytest.raises(SystemExit, match="not blind"):
        page.check_page(html, bad, {"00fbnyb24"})
    bad = copy.deepcopy(doc)
    bad["items"][3]["text"] = "Dept, see LOC-0123456789"
    with pytest.raises(SystemExit, match="not blind"):
        page.check_page(html, bad, set())


def test_country_scoring_counts_an_ambiguous_item_called_none_correct(script):
    """The Hamilton unit, labeled ambiguous: should_be_none_or_ambiguous from Opus or the first
    author is a correct label (no country and ambiguous are one label)."""
    items = [
        {"item": "c001", "label": "ambiguous"},
        {"item": "c002", "label": "GB"},
    ]
    opus = pd.DataFrame(
        {"item": ["c001", "c002"], "verdict": ["should_be_none_or_ambiguous", "correct"]}
    )
    human = pd.DataFrame(
        {"item": ["C01"], "set": ["country"], "verdict": ["should_be_none_or_ambiguous"]}
    )
    key = pd.DataFrame({"page_item": ["C01"], "set": ["country"], "item": ["c001"]})
    res, cases = script.score_simple("country", opus, human, key, items)
    assert res["opus"]["correct"]["k"] == 2 and res["with_uday"]["correct"]["k"] == 2
    assert res["agreement"]["agree"] == 1 and list(cases["opus_verdict"]) == ["correct"] * 2


def test_the_limits_count_what_partly_reveals_the_kind_of_id(script):
    """Review F7 and RD7: on the 300, "types: (none)" shows on 19 local items and on no ROR
    item; here one item per route."""
    items = [
        {
            "item": "v1",
            "text": "Dept, Alpha University, Graz, Austria",
            "city": "Graz",
            "types": "",
            "parent_names": "",
            "others": [],
            "similar": [],
        },
        {
            "item": "v2",
            "text": "Dept, Beta Hospital, Linz",
            "city": "Wels",
            "types": "healthcare",
            "parent_names": "Beta Group",
            "others": ["o"],
            "similar": [{}],
        },
        {
            "item": "v3",
            "text": "Gamma Institute, Vienna",
            "city": "Vienna",
            "types": "facility|funder",
            "parent_names": "",
            "others": ["o"],
            "similar": [],
        },
    ]
    route = {"v1": "local", "v2": "first_round", "v3": "offline_ror"}
    r = script.l3_limits(items, route)
    assert r["types_none"] == {"first_round": 0, "offline_ror": 0, "local": 1}
    assert r["no_parent"] == {"first_round": 0, "offline_ror": 1, "local": 1}
    assert r["no_other_units"]["local"] == 1 and r["no_similar_names"]["offline_ror"] == 1
    assert r["city_in_text"] == {"first_round": 0, "offline_ror": 1, "local": 1}


def test_scratch_mode_refuses_a_folder_inside_the_project(script):
    with pytest.raises(SystemExit, match="outside the project"):
        script.Ctx(ROOT / "outputs_v2" / "x")


def test_the_sign_in_escape_hatches_need_a_fake_runner(script, cfg, monkeypatch):
    class A:
        skip_auth_check = True

    with pytest.raises(SystemExit, match="only for the scratch mode"):
        script.sign_in_check(A(), cfg, {"binary": "claude"}, fake_runner=False)
    monkeypatch.setenv("KEEP_ANTHROPIC_API_KEY", "1")
    with pytest.raises(SystemExit, match="bill the API key"):
        script.sign_in_check(A(), cfg, {"binary": "claude"}, fake_runner=False)


@needs_data
def test_production_mode_writes_once_and_read_only(script, tmp_path, monkeypatch):
    monkeypatch.setattr(script, "DATA", tmp_path / "data")
    monkeypatch.setattr(script, "RECORDS", tmp_path / "records")
    monkeypatch.setattr(script, "git", lambda *a: "" if a[0] == "status" else "tracked")
    script.main(["draw-countries"])
    items = tmp_path / "data/countries/items_200.json"
    assert oct(items.stat().st_mode)[-3:] == "444"
    with pytest.raises(SystemExit, match="written once"):
        script.main(["draw-countries"])
    monkeypatch.setattr(script, "git", lambda *a: " M src/x.py" if a[0] == "status" else "t")
    with pytest.raises(SystemExit, match="Commit everything"):
        script.main(["prepare", "--set", "country"])


def test_a_run_without_a_fake_runner_checks_the_sign_in(
    script, cfg, protocol, tmp_path, monkeypatch
):
    """Review F4: cmd_run must pass fake_runner=False to the sign-in check when no fake runner is
    set, so --skip-auth-check is refused even in the scratch mode."""
    seen = {}

    def spy(args, cfg_, cli, fake_runner):
        seen["fake_runner"] = fake_runner
        raise SystemExit("stopped by the test")

    monkeypatch.setattr(script, "sign_in_check", spy)
    monkeypatch.setattr(script, "tree_record", lambda ctx: {"commit": "x", "uncommitted": []})
    args = script.argparse.Namespace(
        allow_model_calls=True, skip_auth_check=True, workers=None, retry_failed=False, limit=None
    )
    ctx = script.Ctx(tmp_path / "out")
    spec, _ = country_stage(tmp_path, protocol)
    settings = ck.check_settings(cfg, yaml.safe_load(L3B.read_text()))
    with pytest.raises(SystemExit, match="stopped by the test"):
        script.call_reading(args, ctx, cfg, protocol, settings, spec, None)
    assert seen == {"fake_runner": False}
    with pytest.raises(SystemExit, match="stopped by the test"):
        script.call_reading(args, ctx, cfg, protocol, settings, spec, fake_cli()[0])
    assert seen == {"fake_runner": True}


@needs_data
def test_a_run_path_edited_after_prepare_stops_the_run(script, tmp_path, monkeypatch):
    """Review F4: after prepare, the CLI's sign-in check, or the web-request counter the run
    code calls, was changed and the run went on. Both now stop it (the read pin)."""
    out = tmp_path / "out"
    script.main(["draw-countries", "--out", str(out)])
    script.main(["prepare", "--set", "country", "--out", str(out)])
    script.RUNNER = fake_cli()[0]
    run = ["run", "--set", "country", "--out", str(out), "--skip-auth-check", "--limit", "1"]

    def lax_sign_in(args, cfg, cli, fake_runner):
        return {"checked": False, "reason": "edited"}

    with monkeypatch.context() as m:
        m.setattr(script, "sign_in_check", lax_sign_in)
        with pytest.raises(SystemExit, match="changed since it was written"):
            script.main(run)
    with monkeypatch.context() as m:
        m.setattr(li.wl, "web_requests", lambda usage: 0)
        with pytest.raises(SystemExit, match="changed since it was written"):
            script.main(run)
    script.main(run)  # as prepared: the run goes on
    assert list(labeling_v2.stage_status(out / "data/reader/country").values()).count("done") == 1


@needs_data
def test_a_prompt_edited_after_prepare_stops_the_run(script, tmp_path):
    root = tmp_path / "root"
    (root / "config/prompts").mkdir(parents=True)
    for f in ck.PROMPT_FILES.values():
        (root / f).write_text((ROOT / f).read_text())
    script.PROMPT_ROOT = root
    out = tmp_path / "out"
    script.main(["draw-countries", "--out", str(out)])
    script.main(["prepare", "--set", "country", "--out", str(out)])
    p = root / ck.PROMPT_FILES["country"]
    p.write_text(p.read_text() + "\nOne more rule.\n")
    script.RUNNER = fake_cli()[0]
    with pytest.raises(SystemExit, match="changed since it was written"):
        script.main(["run", "--set", "country", "--out", str(out), "--skip-auth-check"])


# --- End to end, scratch mode, real inputs, fake runner and fake answers --------------------


def choose(s, i, t):
    """Some wrong and unsure verdicts, by item number, for the scoring paths."""
    n = int(i)
    if n % 11 == 0:
        return "unsure"
    if n % 9 == 0:
        return {
            "institution": "wrong_level",
            "country": "wrong_country",
            "funder": "wrong_category",
        }[s]
    return "correct"


@needs_data
def test_end_to_end_in_scratch_mode(script, tmp_path, capsys):
    out = tmp_path / "out"
    run = lambda *a: script.main([*a, "--out", str(out)])  # noqa: E731
    run("draw-countries")
    for s in ck.SETS:
        run("prepare", "--set", s)
    pm = json.loads((out / "records/prepare_institution_manifest.json").read_text())
    assert pm["counts"]["items"] == 300 and pm["counts"]["batches"] == 12
    # items_300.json was masked at the draw; this step's masking adds one corresponding author
    assert pm["counts"]["items_text_changed_by_masking"] == 1
    assert pm["counts"]["similar_names_holding_no_unit"] == 0  # only IDs that hold units
    run("run", "--set", "country", "--dry-run")
    assert "--tools ''" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="calls no model"):
        run("run", "--set", "country")
    sentinel = "SENTINEL-OPUS-REASON"
    runner, calls = fake_cli(["ok"], choose)

    def with_sentinel(cmd, stdin, cwd, timeout):
        code, o, e = runner(cmd, stdin, cwd, timeout)
        return code, o.replace("fake reason", sentinel), e

    script.RUNNER = with_sentinel
    for s in ck.SETS:
        run("run", "--set", s, "--skip-auth-check")
        run("collect", "--set", s)
    assert len(calls) == 12 + 8 + 8
    for b in calls:  # every model input: masked and blind
        assert not ror.has_email(b) and not ck.personal_leftovers(b)
        assert not ck.blinding_problems(b)
        assert not re.search(r"Corresponding author: (?!\[name\])", b)
        assert not re.search(r"\+\s?\(?\d{2,}\)?[\s\d-]{6,}", b)
    page = load_script("checks_page")
    page.main(["--out", str(out)], cv=script)
    html = (out / "records/page/checks_A.html").read_text()
    store = json.loads((out / "data/human/rater_A_store.json").read_text())
    for text in (html, json.dumps(store)):
        assert sentinel not in text and "first_round" not in text and "LOC-" not in text
        assert "offline_ror" not in text
    # decision.lean_path: the first author checks the 50 institution items only
    assert [it["item"] for it in store["items"]][:2] == ["I01", "I02"] and store["n"] == 50
    assert {it["set"] for it in store["items"]} == {"institution"}
    assert all(c in html for c in ck.VERDICTS["institution"])
    rec = json.loads((out / "records/page/page_record.json").read_text())
    built = datetime.fromisoformat(rec["built_at"])
    # revision 2 (Uday, 28 Nov 2026): Correct & next as the main button, the lists optional; the
    # items file and key stay; answers saved on the first version still count
    with pytest.raises(SystemExit, match="needs --reason"):
        page.main(["--out", str(out), "--revision", "2"], cv=script)
    page.main(["--out", str(out), "--revision", "2", "--reason", "test"], cv=script)
    r2 = json.loads((out / "records/page/r2/page_record.json").read_text())
    assert r2["revision"] == 2 and r2["first_built_at"] == rec["built_at"]
    assert r2["items_sha256"] == rec["items_sha256"] and r2["revises_sha256"]
    html2 = (out / "records/page/r2/checks_A.html").read_text()
    assert "Correct &amp; next" in html2 and '"lists_optional": true' in html2
    assert script.Ctx(out).paths()["page_record"] == out / "records/page/r2/page_record.json"
    with pytest.raises(SystemExit, match="needs revision 3"):
        page.main(["--out", str(out), "--revision", "4", "--reason", "skip"], cv=script)
    at = (built + timedelta(minutes=5)).astimezone(UTC).isoformat()
    store_dir = tmp_path / "export"
    (store_dir / "checks").mkdir(parents=True)
    (store_dir / "checks/rater_A.json").write_text(json.dumps(store))
    over = {"I03": {"verdict": "wrong_institution"}}
    first_listed = next(it["item"] for it in store["items"] if it.get("similar"))
    over[first_listed] = {"split": "duplicate", "split_items": "a"}
    write_answers(store_dir / "answers", store, at, **over)
    run(
        "import",
        "--answers",
        str(store_dir / "answers"),
        "--store",
        str(store_dir / "checks/rater_A.json"),
    )
    # the blind answers (before the first author saw any AI verdict): here every item correct;
    # the imported ones changed I03 after review
    write_answers(store_dir / "blind", store, at)
    run("score", "--blind-answers", str(store_dir / "blind"))
    res = json.loads((out / "records/score/results.json").read_text())
    assert res["institution"]["revised_after_review"] == ["I03"]
    assert res["institution"]["agreement_blind"]["n"] == 50
    assert res["inputs"]["blind_answers_sha256"]
    inst = res["institution"]
    assert set(inst["opus"]["by_stratum"]) == set(ck.STRATA)
    assert inst["opus"]["by_stratum"]["local"]["correct"]["n"] == 100
    assert inst["agreement"]["verdict"]["n"] == 50
    # first question only (Uday, 28 Nov 2026): no merge or split agreement, none in the report
    assert not ck.MERGE_SPLIT_REPORTED
    assert "merge_verdict" not in inst["agreement"] and "split_verdict" not in inst["agreement"]
    assert set(inst["opus"]["false_splits"]["by_pair_kind"]) == set(ck.PAIR_KINDS)
    lim = inst["limits_of_the_l3_check"]
    assert lim["types_none"]["first_round"] == lim["types_none"]["offline_ror"] == 0
    assert lim["types_none"]["local"] == 19 and lim["items"]["local"] == 100
    # no human check of countries and funders (decision.lean_path)
    assert res["country"]["agreement"]["n"] == 0 and res["funder"]["agreement"]["n"] == 0
    assert "plainly" in inst["gate"]["opus"]
    # the target reads the with-Uday figure (Uday, 28 Nov 2026: "With your 50")
    assert inst["gate_target"] == "with_uday"
    target = inst["gate"]["with_uday"]
    assert res["failed_gates"] == ([] if target["met"] else [target["plainly"]])
    report = (out / "records/score/report.md").read_text()
    assert "L3 institutions" in report and sentinel not in report
    assert "Gwet's AC1" in report and "Limits of the L3 check" in report
    assert "Assignment verdicts, blind" in report and "after review" in report
    assert "False merges" not in report and "False splits" not in report
    assert "Merge verdicts" not in report and "Split verdicts" not in report
    with pytest.raises(SystemExit, match="have been scored"):
        run(
            "import",
            "--answers",
            str(store_dir / "answers"),
            "--store",
            str(store_dir / "checks/rater_A.json"),
        )


def test_the_store_returns_keys_in_another_order(tmp_path):
    """28 Nov 2026: the store returned each item's fields in alphabetical order, and the raw
    text hash refused the unchanged items. The content is compared, so the same items in any
    key order pass and a changed value is still refused."""
    doc = page_doc()
    stored = copy.deepcopy(doc)
    stored["items"] = [dict(sorted(it.items())) for it in stored["items"]]
    assert ck.canonical_sha(stored["items"]) != doc["items_sha256"]
    ck.check_store(stored, doc)
    stored["items"][3]["item"] = "I99"
    with pytest.raises(ck.GuardError):
        ck.check_store(stored, doc)


def test_store_tampered_after_the_page_is_refused_at_import(tmp_path):
    doc = page_doc()
    stored = copy.deepcopy(doc)
    stored["items"][5]["set"] = "country"
    with pytest.raises(ck.GuardError):
        ck.check_store(stored, doc)


@needs_data
def test_a_new_prepare_in_scratch_clears_an_earlier_runs_labels(script, tmp_path):
    """Fault found in the build's review: re-preparing a set in the scratch mode kept the earlier
    run's labels/ beside the new batches, so batches of the same IDs read as done."""
    out = tmp_path / "out"
    script.main(["draw-countries", "--out", str(out)])
    script.main(["prepare", "--set", "country", "--out", str(out)])
    script.RUNNER = fake_cli()[0]
    script.main(["run", "--set", "country", "--out", str(out), "--skip-auth-check"])
    stage = out / "data/reader/country"
    assert set(labeling_v2.stage_status(stage).values()) == {"done"}
    script.main(["prepare", "--set", "country", "--out", str(out)])
    assert set(labeling_v2.stage_status(stage).values()) == {"pending"}
    assert not (stage / "labels").exists() and not (stage / "attempts").exists()


def test_the_page_shows_the_readers_rules_and_choices():
    """The page's Rules tab is each prompt's "How to judge" section, line for line, and its
    choices are the reader's verdict codes (none_listed is set by the page, never chosen)."""
    page = load_script("checks_page")
    data = page.page_data({s: ck.system_prompt(s) for s in ck.SETS})
    assert [x["set"] for x in data["sections"]] == list(ck.HUMAN_SETS) == ["institution"]
    for s in ck.HUMAN_SETS:
        section = ck.system_prompt(s).split("# How to judge\n", 1)[1].split("\n# ", 1)[0]
        lines = [x.strip().replace("`", "") for x in section.splitlines() if x.strip()]
        shown = [("- " if r["kind"] == "li" else "") + r["text"] for r in data["rules"][s]]
        assert shown == lines
        assert [c["code"] for c in data["choices"][s]] == list(ck.VERDICTS[s])
    assert [c["code"] for c in data["merge_choices"]] == ["all_same", "some_differ", "unsure"]
    assert [c["code"] for c in data["split_choices"]] == ["no_duplicate", "duplicate", "unsure"]
    html = page.build(
        (ROOT / "scripts/revision/checks_page/template.html").read_text(),
        (ROOT / "scripts/revision/checks_page/script.js").read_text(),
        data,
    )
    assert not ck.blinding_problems(html, html)
    assert "about 30 minutes in all" in html and "<title>Rater A Label Checks</title>" in html


def test_the_run_path_pin_is_the_same_in_two_processes():
    """Final check of the build (28 Nov 2026): SCRIPT_CODE_ROOTS held read_pin, check_pin and
    prepared, which reach local_institutions._PIN_CACHE, whose text differs per process; run as
    separate commands, the chain stopped after prepare. The pin now holds the call path only, and
    two fresh processes compute the same value."""
    script_path = ROOT / "scripts/revision/checks_v2_1.py"
    code = (
        "import importlib.util, sys;"
        f"spec = importlib.util.spec_from_file_location('cv', {str(script_path)!r});"
        "m = importlib.util.module_from_spec(spec); sys.modules['cv'] = m;"
        "spec.loader.exec_module(m); print(m.script_code_sha())"
    )
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    outs = {
        subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True
        ).stdout.strip()
        for _ in range(2)
    }
    assert len(outs) == 1 and len(next(iter(outs))) == 64
    roots = load_script("checks_v2_1").SCRIPT_CODE_ROOTS
    assert set(roots) == {"call_reading", "sign_in_check", "cli_version", "tree_record"}


def test_the_assignment_verdict_alone_imports(script, tmp_path):
    """Uday, 28 Nov 2026 ("First question only"): he answers only whether the assignment is
    right. An answer without merge and split verdicts imports, one with a stray merge pick is
    read without it, and an answer without the assignment verdict is still refused."""
    doc = page_doc()
    inst = [it for it in doc["items"] if it["set"] == "institution"]
    doc = {**doc, "items": inst, "n": len(inst)}
    over = {it["item"]: {"merge": "", "split": ""} for it in inst}
    over[inst[0]["item"]] = {"merge": "some_differ", "merge_items": "9", "split": ""}
    write_answers(tmp_path / "a", doc, LATER, **over)
    a = script.read_answers(tmp_path / "a", doc["items"], BUILT)
    assert len(a) == len(inst) and set(a["verdict"]) == {"correct"}
    assert set(a["merge_verdict"]) == {"none_listed"} and set(a["split_verdict"]) == {"none_listed"}
    with pytest.raises(ck.GuardError):
        ck.read_page_answers(tmp_path / "a", doc["items"], BUILT)  # the page's own rule, unchanged
    write_answers(tmp_path / "b", doc, LATER, skip=(inst[1]["item"],), **over)
    with pytest.raises(ck.GuardError, match="no verdict"):
        script.read_answers(tmp_path / "b", doc["items"], BUILT)
