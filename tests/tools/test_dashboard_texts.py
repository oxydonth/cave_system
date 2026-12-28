"""The table of the dashboards' texts (work package 79, step 1) and its guard: a text put past the
table, a state printed without a word and a key nobody uses each fail it. That every template
made in the guard's language renders in a real Home Assistant is
``templates/test_marked_templates.py``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.dashboard_inputs import Home, inputs, owner_strings, render_home
from tests.tools.text_guard import LANGUAGE, Guard, mark_table
from tools import dashboard_texts, render_dashboard
from tools.render_dashboard import extras_failed, main

INPUTS = inputs()


def guarded(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, homes: dict[str, Home]
) -> tuple[list[str], str]:
    """The guard's problems for ``homes``, and every file made of them."""
    mark_table(monkeypatch)
    problems: list[str] = []
    made = ""
    for name, home in homes.items():
        files = render_home(home, tmp_path / name, LANGUAGE)
        guard = Guard(owner_strings(home))
        for text in files:
            guard.file(text)
            made += text
        problems += [f"{name}: {problem}" for problem in guard.problems]
    return problems, made


def test_every_text_is_from_the_table(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    problems, _made = guarded(monkeypatch, tmp_path, INPUTS)

    assert problems == []


def test_every_key_is_used(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    numbers = mark_table(monkeypatch)
    made = "".join(
        "".join(render_home(home, tmp_path / name, LANGUAGE)) for name, home in INPUTS.items()
    )

    made += extras_failed(LANGUAGE)
    # The notice where a file's cards could not be made (test_contained.py).
    with render_dashboard.speaking(LANGUAGE):
        made += str(render_dashboard._notice("garage", KeyError()))

    # The number of a mark stands in the file as it is, whatever is escaped around it.
    assert [key for key, number in numbers.items() if number not in made] == []


def test_a_key_that_nobody_uses_is_found(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setitem(dashboard_texts.TEXTS, "forgotten", {"en": "Nobody says this"})
    numbers = mark_table(monkeypatch)
    made = "".join(render_home(INPUTS["everything"], tmp_path, LANGUAGE))

    assert numbers["forgotten"] not in made


def test_a_keys_languages_have_the_same_placeholders() -> None:
    for key, entry in dashboard_texts.TEXTS.items():
        found = {
            language: sorted(re.findall(r"\{[a-z_]+\}", text)) for language, text in entry.items()
        }
        assert len({str(names) for names in found.values()}) == 1, key


def test_a_call_with_other_placeholders_than_the_texts_is_refused() -> None:
    with pytest.raises(KeyError, match="season_since"):
        dashboard_texts.fill("season_since", "en", until="now")


# --- What the guard finds ----------------------------------------------------------------------


def _bill(attribute: str) -> str:
    """An attribute of the costs' comparison with the bill, as a template reads it."""
    return f"state_attr('sensor.cave_costs_bill_check', '{attribute}')"


def _printed(sentence: str) -> str:
    return "{{ cave_sentence(" + sentence + ") }}"


def _added_to(name: str, old: str, new: str) -> Callable[[pytest.MonkeyPatch], None]:
    """A template of the generator with ``new`` in place of ``old``."""

    def change(monkeypatch: pytest.MonkeyPatch) -> None:
        template = getattr(render_dashboard, name)
        assert template.count(old) >= 1, (name, old)
        monkeypatch.setattr(render_dashboard, name, template.replace(old, new, 1))

    return change


def _title(monkeypatch: pytest.MonkeyPatch) -> None:
    original = render_dashboard._parcels_view

    def changed(details: bool) -> dict[str, Any]:
        return original(details) | {"title": "Parcels of today"}

    monkeypatch.setattr(render_dashboard, "_parcels_view", changed)


def _wall_word(key: str, word: str) -> Callable[[pytest.MonkeyPatch], None]:
    """The wall card's ``words`` with one pair more."""

    def change(monkeypatch: pytest.MonkeyPatch) -> None:
        original = render_dashboard._wall_words
        monkeypatch.setattr(
            render_dashboard,
            "_wall_words",
            lambda chips: [*original(chips), [key, word]],
        )

    return change


OUTSIDE = "a text from outside in cave_name"

# A branch that no state of any test reaches: the season is never "frozen".
BRANCH = "{% if season == 'frozen' %}It is frozen.{% endif %}\n{{ ns.lines"


@pytest.mark.parametrize(
    ("change", "said"),
    [
        pytest.param(_title, "Parcels of today", id="a title"),
        pytest.param(
            _added_to("SEASON_TEMPLATE", "{{ ns.lines", BRANCH),
            "It is frozen",
            id="raw text of a branch",
        ),
        pytest.param(
            _added_to("SEASON_TEMPLATE", "@=season_away@", "'The home is away'"),
            "The home is away",
            id="a string of an expression",
        ),
        pytest.param(
            _added_to("SEASON_TEMPLATE", "@=season_away@", "'away'"),
            "printed without a helper",
            id="one word of an expression",
        ),
        pytest.param(
            _added_to("SEASON_TEMPLATE", "{{ ns.lines", "{{ states(s) }}\n{{ ns.lines"),
            "printed without a helper",
            id="a raw state",
        ),
        pytest.param(
            _added_to("SEASON_TEMPLATE", "@=season_away@", "mode"),
            "printed without a helper",
            id="a raw state in a list",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE", "{{ ns.lines", "{{ cave_name(s or 'nothing') }}\n{{ ns.lines"
            ),
            "'nothing'",
            id="a fallback after or",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                "{{ cave_name(s | default('keine')) }}\n{{ ns.lines",
            ),
            "'keine'",
            id="a fallback of default",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                "{{ cave_number(s if s else 'keine') }}\n{{ ns.lines",
            ),
            "'keine'",
            id="a fallback of a condition",
        ),
        pytest.param(
            _added_to("SEASON_TEMPLATE", "{{ ns.lines", "{{ cave_name(states(s)) }}\n{{ ns.lines"),
            "a state in cave_name",
            id="a state as a name",
        ),
        pytest.param(
            _added_to("SEASON_TEMPLATE", "{{ ns.lines", "{{ cave_escaped(s) }}\n{{ ns.lines"),
            "cave_escaped of what nobody has escaped",
            id="raw text as escaped",
        ),
        pytest.param(
            _added_to("SEASON_TEMPLATE", "{{ ns.lines", "{{ cave_escaped(s | e) }}\n{{ ns.lines"),
            "cave_escaped of what nobody has escaped",
            id="text escaped for HTML alone",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                "{{ cave_escaped(s | regex_replace('(a)', 'b')) }}\n{{ ns.lines",
            ),
            "cave_escaped of what nobody has escaped",
            id="another replacement as escaping",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                "{{ cave_sentence(states['sensor.cave_season'].state) }}\n{{ ns.lines",
            ),
            "a state in cave_sentence",
            id="a state as a sentence",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                "{{ cave_sentence(state_attr(s, 'why')) }}\n{{ ns.lines",
            ),
            "a sentence of no table",
            id="an attribute that no test knows as a sentence",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                "{% for b in state_attr(s, 'bills') %}{{ cave_sentence(b.source) }}{% endfor %}"
                "\n{{ ns.lines",
            ),
            'from ["another entity\'s bills.source"]',
            id="a known key at another place",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                "{% for b in "
                + _bill("bills")
                + " %}{{ cave_sentence(b.source) }}{% endfor %}"
                + "\n{{ ns.lines",
            ),
            "from ['bills.source']",
            id="a key at another place of the costs",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                "{{ cave_sentence(value=" + _bill("why") + ") }}" + "\n{{ ns.lines",
            ),
            "by position",
            id="a sentence given by keyword",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                _printed(_bill("note") + " | default(" + _bill("why") + ", true)")
                + "\n{{ ns.lines",
            ),
            "a sentence of no table",
            id="another attribute as the default",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                _printed(_bill("note") + " | replace('a', " + _bill("why") + ")") + "\n{{ ns.lines",
            ),
            "a sentence of no table",
            id="another attribute put in by replace",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                _printed(_bill("missing") + " | join(" + _bill("why") + ")") + "\n{{ ns.lines",
            ),
            "a sentence of no table",
            id="another attribute between joined ones",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                _printed(_bill("missing") + " | join('; ', attribute='why')") + "\n{{ ns.lines",
            ),
            "a sentence of no table",
            id="another key joined out",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                _printed(_bill("missing") + " | map(attribute='why') | join") + "\n{{ ns.lines",
            ),
            "a sentence of no table",
            id="another key mapped out",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                _printed(_bill("missing") + "['why']") + "\n{{ ns.lines",
            ),
            "a sentence of no table",
            id="another key by subscript",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                _printed(_bill("note") + " | replace(s, state_attr(s, 'why') or s)")
                + "\n{{ ns.lines",
            ),
            "a sentence of no table",
            id="a state for a name in a message",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                _printed("state_attr('sensor.cave_heating_problem', 'missing')") + "\n{{ ns.lines",
            ),
            "another entity's missing",
            id="a costs key on another entity",
        ),
        pytest.param(
            _added_to("SEASON_TEMPLATE", "{{ ns.lines", "{{ cave_sentence(s) }}\n{{ ns.lines"),
            "a sentence of no table",
            id="a variable as a sentence",
        ),
        *(
            pytest.param(_added_to(template, old, old.replace("stranger", helper)), said, id=name)
            for template, old, helper, said, name in (
                ("BATTERY_TEMPLATE", "cave_stranger(row[1])", "name", OUTSIDE, "a sensor's name"),
                ("BATTERY_TEMPLATE", "cave_stranger(row[3])", "name", OUTSIDE, "a sensor's unit"),
                ("UNAVAILABLE_TEMPLATE", "cave_stranger(name)", "name", OUTSIDE, "a device"),
                ("_OUTLOOK_TEMPLATE", "cave_stranger(n)", "name", OUTSIDE, "a battery to buy"),
                ("_OUTLOOK_TEMPLATE", "cave_stranger(i.name)", "name", OUTSIDE, "a battery"),
            )
        ),
        *(
            pytest.param(
                _added_to(
                    "SEASON_TEMPLATE", "{{ ns.lines", "{{ cave_name(" + given + ") }}\n{{ ns.lines"
                ),
                OUTSIDE,
                id=name,
            )
            for given, name in (
                ("device_name('x')", "the function for a device's name"),
                ("area_name('x')", "the function for an area's name"),
                ("states.sensor.x.name", "a state object's name"),
                ("states.sensor.x.attributes.friendly_name", "a state object's friendly name"),
                ("states.sensor | map(attribute='name') | join", "names mapped out"),
                ("device_name('x') | trim", "a device's name, trimmed"),
                ("states.sensor.x.name | truncate(9)", "a state object's name, shortened"),
                ("state_attr(s, mode)", "an attribute whose key is a variable"),
            )
        ),
        pytest.param(
            _added_to(
                "BATTERY_TEMPLATE",
                "cave_stranger(cave_word(row[2], @STATES@))",
                "cave_word(row[2], @STATES@)",
            ),
            "a state from outside in cave_word alone",
            id="a battery's state",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                _printed("state_attr(s, 'messages') | join('; ')") + "\n{{ ns.lines",
            ),
            "a sentence of no table",
            id="a message that can hold an error as a sentence",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                "{{ cave_stranger(state_attr(s, 'why')) }}\n{{ ns.lines",
            ),
            "no text from outside",
            id="an attribute that no test knows as one from outside",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE", "{{ ns.lines", "{{ cave_stranger(value=s) }}\n{{ ns.lines"
            ),
            "by position",
            id="a text from outside given by keyword",
        ),
        pytest.param(
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                "{{ cave_stranger(states('sensor.cave_season')) }}\n{{ ns.lines",
            ),
            "a state in cave_stranger",
            id="a state as a text from outside",
        ),
        pytest.param(
            _added_to("SEASON_TEMPLATE", "{{ ns.lines", "frost.risk\n{{ ns.lines"),
            "frost.risk",
            id="words that only look like an entity",
        ),
        pytest.param(
            _added_to("SEASON_TEMPLATE", "{{ ns.lines", "{{ states(s) | trim }}\n{{ ns.lines"),
            "printed without a helper",
            id="a raw state, trimmed",
        ),
        pytest.param(
            _wall_word("en.storm", "Storm"),
            "not in the file's language",
            id="a word of another language on the wall card",
        ),
        pytest.param(
            _wall_word("xx.storm", "Storm"),
            "words: not from the table",
            id="a word of the wall card past the table",
        ),
        pytest.param(
            _added_to("BATTERY_TEMPLATE", "@STATES@", "{'unknown': 'gone'}"),
            "a word that is not from the table",
            id="a word of the helper",
        ),
    ],
)
def test_a_text_past_the_table_fails_the_guard(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    change: Callable[[pytest.MonkeyPatch], None],
    said: str,
) -> None:
    change(monkeypatch)
    # BATTERY_TEMPLATE is filled by battery_template(), SEASON_TEMPLATE by season_template().
    problems, _made = guarded(monkeypatch, tmp_path, {"everything": INPUTS["everything"]})

    assert any(said in problem for problem in problems), problems


# --- Owner's names and the command line ---------------------------------------------------------


NAME = "{name} {{ 7 * 7 }} {% x %} \"q\" 'a' 50 % \\ Büro {#"


@pytest.mark.parametrize("language", ["en", LANGUAGE])
def test_a_name_appears_as_the_file_has_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, language: str
) -> None:
    """In every plain value, the views' titles and the question of "Leaving now". The names that a
    template shows are rendered in ``templates/test_names_render.py``."""
    mark_table(monkeypatch)
    home: Home = {
        "heating": {
            "version": 1,
            "rooms": [
                {"id": "attic", "name": NAME, "trvs": ["climate.a"], "follows_away": False},
                {"id": "hall", "name": "Hall", "trvs": ["climate.b"]},
            ],
        }
    }

    heating, wall, _plan, neon, _month, _extras = render_home(home, tmp_path, language)

    dashboard = yaml.safe_load(heating)
    assert NAME in [view["title"] for view in dashboard["views"]]
    for file in (wall, neon):
        assert yaml.safe_load(file)["views"][0]["cards"][0]["rooms"][0]["name"] == NAME
    leaving = dashboard["views"][0]["sections"][0]["cards"][3]["tap_action"]["confirmation"]
    assert NAME in leaving["text"]


def test_the_command_line_takes_the_language(tmp_path: Path) -> None:
    """Without ``--language`` and with English the bytes are the same ones; German is written
    with its line in the header of all three files and its language for the cards."""
    source = Path(__file__).parent / "golden" / "demo_home" / "heating.yaml"
    for name, arguments in {
        "none": [],
        "en": ["--language", "en"],
        "de": ["--language", "de"],
    }.items():
        assert main([str(source), str(tmp_path / name / "heating.yaml"), *arguments]) == 0

    for file in ("heating.yaml", "wall.yaml", "neon.yaml", "floor_plan.yaml", "month.yaml"):
        assert (tmp_path / "en" / file).read_bytes() == (tmp_path / "none" / file).read_bytes()
        german = (tmp_path / "de" / file).read_text(encoding="utf-8").splitlines()
        assert german[2] == "# Language: de", file
        english = (tmp_path / "none" / file).read_text(encoding="utf-8").splitlines()
        assert not any(line.startswith("# Language") for line in english), file
    wall = yaml.safe_load((tmp_path / "de" / "wall.yaml").read_text(encoding="utf-8"))
    assert wall["views"][0]["cards"][0]["language"] == "de"
    golden = (source.parent / "dashboard.yaml").read_bytes()
    assert (tmp_path / "none" / "heating.yaml").read_bytes() == golden


def test_every_text_has_both_languages() -> None:
    for key, entry in dashboard_texts.TEXTS.items():
        assert set(entry) == {"en", "de"}, key
        assert entry["de"].strip(), key


#: The texts that are the same in German: names, units, months and lines that are only values.
SAME_IN_BOTH = {
    "battery_piece",
    "calculator_change",
    "laundry_line",
    "month_4",
    "month_8",
    "month_9",
    "month_11",
    "extras_fritz_name",
    "extras_room_reason",
    "extras_rooms_in",
    "more_sentence",
    "title_extras",
    "pollen_heading",
    "problem",
    "remote_line",
    "remote_line_press",
    "room_line",
    "title_month",
    "title_neon",
    "title_wall",
    "unit_kelvin",
    "units_kwh",
    "wall_amazon",
    "wall_dhl",
    "wall_dpd",
    "wall_frost",
    "wall_hermes",
    "wall_tvPause",
    "wall_ups",
}


def test_no_text_is_left_in_english() -> None:
    same = {key for key, entry in dashboard_texts.TEXTS.items() if entry["en"] == entry["de"]}

    assert same == SAME_IN_BOTH


#: English texts that German writes too, or that a file holds as something else: an owner's name
#: in the inputs, a technical word.
ALSO_GERMAN = {"Boost", "Status", "Plan", "Laundry", "not priced", "h a day", "Extras", "FRITZ!Box"}


def test_no_german_dashboard_holds_an_english_text(tmp_path: Path) -> None:
    """Also not in a branch of the generator that only German takes, where the made-up language of
    the guard does not look."""
    english = {
        entry["en"]
        for key, entry in dashboard_texts.TEXTS.items()
        if key not in SAME_IN_BOTH
        and "{" not in entry["en"]
        and len(entry["en"]) > 3
        # A single word in lower case is also a state or a key of a template.
        and (" " in entry["en"] or entry["en"][0].isupper())
    } - ALSO_GERMAN
    found = set()
    for name, home in inputs().items():
        owners = " ".join(sorted(owner_strings(home)))
        for text in render_home(home, tmp_path / name, "de"):
            text = text.replace("Home Assistant", "")  # the product's name
            found |= {
                (name, one)
                for one in english
                if re.search(rf"(?<![\w.]){re.escape(one)}(?![\w.])", text) and one not in owners
            }

    assert found == set()


def test_the_command_line_refuses_another_language(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        main(["heating.yaml", str(tmp_path / "out.yaml"), "--language", LANGUAGE])

    assert "invalid choice" in capsys.readouterr().err


@pytest.mark.parametrize(("value", "found"), [("de", False), ("en", False), ("Deutsch", True)])
def test_only_a_languages_code_passes_under_the_key_language(value: str, found: bool) -> None:
    guard = Guard(set())

    guard.file(yaml.safe_dump({"views": [{"cards": [{"type": "x", "language": value}]}]}))

    assert bool(guard.problems) is found
