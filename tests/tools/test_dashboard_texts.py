"""The table of the dashboards' texts (work package 79, step 1) and its guard: a text put past the
table, a state printed without a word and a key nobody uses each fail it. That every template
made in the guard's language renders in a real Home Assistant is
``templates/test_marked_templates.py``.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.dashboard_inputs import Home, inputs, owner_strings, render_home
from tests.tools.text_guard import LANGUAGE, Guard, mark_table
from tools import dashboard_texts, render_dashboard
from tools.render_dashboard import main

INPUTS = inputs()


def _record_exceptions(monkeypatch: pytest.MonkeyPatch) -> set[str]:
    """The templates of the cards that hold both languages already, as the generator makes them."""
    made: set[str] = set()

    def recording(name: str, content: Callable[[Any], str]) -> None:
        original = getattr(render_dashboard, name)

        def wrapped(*args: Any) -> Any:
            found = original(*args)
            made.add(content(found))
            return found

        monkeypatch.setattr(render_dashboard, name, wrapped)

    recording("camera_card", lambda card: card["content"])
    recording("good_night_cards", lambda cards: cards[-1]["content"] if cards else "")
    recording("_lived_in_cards", lambda cards: cards[0]["content"] if cards else "")
    recording("bins_summary_template", lambda text: text)
    recording("bins_list_template", lambda text: text)
    recording("warnings_summary_template", lambda text: text)
    recording("warnings_list_template", lambda text: text)
    return made


def guarded(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, homes: dict[str, Home]
) -> tuple[list[str], str]:
    """The guard's problems for ``homes``, and every file made of them."""
    mark_table(monkeypatch)
    excepted = _record_exceptions(monkeypatch)
    problems: list[str] = []
    made = ""
    for name, home in homes.items():
        files = render_home(home, tmp_path / name, LANGUAGE)
        guard = Guard(owner_strings(home), excepted)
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

    # The number of a mark stands in the file as it is, whatever is escaped around it. A card
    # that holds both languages takes the German and English words themselves, not the mark.
    bilingual = {
        key for key, entry in dashboard_texts.TEXTS.items() if dashboard_texts.GERMAN in entry
    }
    assert [
        key for key, number in numbers.items() if key not in bilingual and number not in made
    ] == []
    assert [
        (key, language)
        for key in sorted(bilingual)
        for language in dashboard_texts.LANGUAGES
        if dashboard_texts.TEXTS[key][language] not in made
    ] == []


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


def _added_to(name: str, old: str, new: str) -> Callable[[pytest.MonkeyPatch], None]:
    """A template of the generator with ``new`` in place of ``old``."""

    def change(monkeypatch: pytest.MonkeyPatch) -> None:
        template = getattr(render_dashboard, name)
        assert template.count(old) >= 1, (name, old)
        monkeypatch.setattr(render_dashboard, name, template.replace(old, new, 1))

    return change


def _title(monkeypatch: pytest.MonkeyPatch) -> None:
    original = render_dashboard._parcels_section

    def changed() -> dict[str, Any]:
        section = original()
        section["cards"][0]["heading"] = "Parcels of today"
        return section

    monkeypatch.setattr(render_dashboard, "_parcels_section", changed)


def _bilingual_word(monkeypatch: pytest.MonkeyPatch) -> None:
    """A word of a bilingual card on a card that is shown in every language."""
    original = render_dashboard._parcels_section

    def changed() -> dict[str, Any]:
        section = original()
        section["cards"][0]["heading"] = "Holiday lamps paused"
        return section

    monkeypatch.setattr(render_dashboard, "_parcels_section", changed)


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
            _added_to(
                "SEASON_TEMPLATE",
                "{{ ns.lines",
                "{{ cave_sentence(states['sensor.cave_season'].state) }}\n{{ ns.lines",
            ),
            "a state in cave_sentence",
            id="a state as a sentence",
        ),
        pytest.param(
            _added_to("SEASON_TEMPLATE", "{{ ns.lines", "frost.risk\n{{ ns.lines"),
            "frost.risk",
            id="words that only look like an entity",
        ),
        pytest.param(_bilingual_word, "Holiday lamps paused", id="a bilingual word elsewhere"),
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


# --- The exceptions -----------------------------------------------------------------------------

# A home with every card that holds both languages of its own.
BILINGUAL: Home = {
    "heating": {
        "version": 1,
        "presence": ["person.guest"],
        "holiday": {},
        "rooms": [
            {"id": "hall", "name": "Hall", "trvs": ["climate.a"], "windows": ["binary_sensor.w"]}
        ],
    },
    "lamps": {
        "version": 1,
        "good_night": {"stays_on": ["hall_lamp"]},
        "lamps": [
            {
                "id": "hall_lamp",
                "name": "Hall lamp",
                "entity": "switch.hall_lamp",
                "lived_in": {"off_at": "23:00"},
            }
        ],
    },
    "cameras": {
        "version": 1,
        "cameras": [
            {
                "id": "hall_camera",
                "name": "Hall camera",
                "motion": "event.hall_motion",
                "detection": "switch.hall_detection",
                "live": "camera.hall_live",
            }
        ],
    },
    "bins": {"version": 1, "bins": [{"id": "paper", "name": "Paper"}]},
    "dwd": {"version": 1},
}
BILINGUAL_DIGEST = "28f3bbb1f6153616f1da2816ebc2929d55c54a2d2c6c703056da0fb7eb5a4f1f"


def test_the_bilingual_cards_are_as_they_were(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    excepted = _record_exceptions(monkeypatch)
    render_home(BILINGUAL, tmp_path, "en")
    templates = sorted(text for text in excepted if text)

    assert len(templates) == 7
    assert hashlib.sha256("\0".join(templates).encode()).hexdigest() == BILINGUAL_DIGEST, (
        "A card with both languages changed, and the guard does not read it. Check that every "
        "new word is there in English and in German (a text of one language belongs in "
        "tools/dashboard_texts.py), then put the new digest into BILINGUAL_DIGEST."
    )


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

    heating, wall, _plan, neon, _month = render_home(home, tmp_path, language)

    dashboard = yaml.safe_load(heating)
    assert NAME in [view["title"] for view in dashboard["views"]]
    for file in (wall, neon):
        assert yaml.safe_load(file)["views"][0]["cards"][0]["rooms"][0]["name"] == NAME
    leaving = dashboard["views"][0]["sections"][0]["cards"][3]["tap_action"]["confirmation"]
    assert NAME in leaving["text"]


def test_the_command_line_takes_the_language(tmp_path: Path) -> None:
    """Without ``--language``, and with German, which the table does not have yet, the bytes are
    the English ones."""
    source = Path(__file__).parent / "golden" / "demo_home" / "heating.yaml"
    for name, arguments in {"none": [], "de": ["--language", "de"]}.items():
        assert main([str(source), str(tmp_path / name / "heating.yaml"), *arguments]) == 0

    for file in ("heating.yaml", "wall.yaml", "neon.yaml", "floor_plan.yaml"):
        assert (tmp_path / "de" / file).read_bytes() == (tmp_path / "none" / file).read_bytes()
    golden = (source.parent / "dashboard.yaml").read_bytes()
    assert (tmp_path / "none" / "heating.yaml").read_bytes() == golden


def test_the_command_line_refuses_another_language(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        main(["heating.yaml", str(tmp_path / "out.yaml"), "--language", LANGUAGE])

    assert "invalid choice" in capsys.readouterr().err


@pytest.mark.parametrize(("value", "found"), [("de", False), ("en", False), ("Deutsch", True)])
def test_only_a_languages_code_passes_under_the_key_language(value: str, found: bool) -> None:
    guard = Guard(set(), set())

    guard.file(yaml.safe_dump({"views": [{"cards": [{"type": "x", "language": value}]}]}))

    assert bool(guard.problems) is found
