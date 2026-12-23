"""``sensor.cave_costs_changes``: what the report and the entity show of the answers of
``effect.evaluate`` (work package 89, rules K17, K26 to K28). The calculation itself has its own
tests; here its answers are invented (``changes_results``)."""

from __future__ import annotations

import json
from datetime import date
from fractions import Fraction
from typing import Any

import pytest
from homeassistant.core import HomeAssistant

from custom_components.cave_costs import effect, report
from custom_components.cave_costs.effect import NoWitness, Outcome, Reason, Result
from custom_components.cave_costs.entity import attributes, plan
from custom_components.cave_costs.ledger import Ledger
from custom_components.cave_costs.sensor import CostSensor
from tests.cave_costs import changes_results
from tests.cave_costs.rig import start_costs
from tests.cave_costs.synthetic import TZ, at, config_data, load, record

CHANGE = {"date": "2025-02-03", "what": changes_results.WHAT, "rooms": ["living_room"]}
ENTITY = "sensor.cave_costs_changes"


def shown(*results: Result, language: str = "en") -> dict[str, Any]:
    config = load(config_data(changes=[CHANGE]))
    found = report.changes_shown(config, results)
    return attributes(found.attributes, language)


def entry(one: Result, language: str = "en") -> dict[str, Any]:
    found: dict[str, Any] = shown(one, language=language)["changes"][0]
    return found


def said(one: Result, language: str = "en") -> str:
    found = entry(one, language)
    return "\n".join([*found["lines"], *found["details"]])


def test_a_saving_is_a_range_with_its_figures_and_no_middle_value() -> None:
    found = entry(changes_results.result())
    assert found["result"] == "less"
    assert found["range"] == [-56, -34]
    assert found["flat"] == [12, 20]
    assert found["rooms"] == ["Wohnzimmer"]
    assert found["what"] == [changes_results.WHAT]
    assert found["before"]["units"] == 512.4
    assert found["before"]["degree_days"] == 950
    assert found["radiators"][0]["percent"] == -45
    assert found["witness_percent"] == -3
    text = said(changes_results.result())
    assert "34 to 56 % fewer units at equal weather." in text
    assert "Wohnzimmer Fenster: 512 units before, 140 after, 45 % fewer." in text
    assert "about 12 to 20 of 100 units of the flat less" in text
    assert "In the middle they counted 3 % fewer units." in text
    assert "45 % less" not in text  # no middle value of the result


def test_more_is_said_as_more() -> None:
    more = changes_results.result(outcome=Outcome.MORE, low=8, high=21)
    text = said(more)
    assert "8 to 21 % more units at equal weather." in text
    assert "units of the flat more" in text
    assert "fewer units at equal weather" not in text


@pytest.mark.parametrize(
    ("outcome", "reason"),
    [
        *((Outcome.WAITING, reason) for reason in (Reason.NOT_YET, Reason.UNITS_UNKNOWN)),
        *(
            (Outcome.CANNOT_TELL, reason)
            for reason in Reason
            if reason not in (Reason.NOT_YET, Reason.UNITS_UNKNOWN)
        ),
    ],
)
def test_without_an_answer_nothing_holds_a_percentage_of_the_result(
    outcome: Outcome, reason: Reason
) -> None:
    """Rule K26, also when the module's answer carries numbers."""
    one = changes_results.unanswered(outcome, reason, radiator="Bad", smallest_percent=20)
    found = entry(one)
    assert found.get("range") is None
    assert found.get("flat") is None
    assert found.get("witness_percent") is None
    assert [figure["percent"] for figure in found["radiators"]] == [None]
    assert [witness["percent"] for witness in found["witnesses"]] == [None, None, None]
    for language in ("en", "de"):
        lines = said(one, language).splitlines()
        percent = [line for line in lines if "%" in line]
        # Only the size from which a change would show at all, never the result.
        assert len(percent) == (1 if reason is Reason.TOO_SMALL else 0)
        assert all("20 %" in line for line in percent)
    assert found["reason"], reason
    assert found["reason"] in said(one)


def test_too_small_points_to_the_calculator() -> None:
    one = changes_results.unanswered(
        Outcome.CANNOT_TELL, Reason.TOO_SMALL, smallest_percent=20, final=True, next_look=None
    )
    text = said(one)
    assert "Cannot tell.\n" in text
    assert "less than about 20 % does not show" in text
    assert "calculator" in text


def test_before_the_last_look_it_says_yet_and_the_next_date() -> None:
    one = changes_results.unanswered(Outcome.CANNOT_TELL, Reason.OTHER_ROOMS_TOO)
    text = said(one)
    assert "Cannot tell yet." in text
    assert "with a reading from 2025-04-01" in text
    assert "so the building or the season may be the cause" in text
    assert "with a reading from" not in said(changes_results.result(next_look=None, final=True))


def test_waiting_names_the_day_or_the_radiator() -> None:
    day = said(changes_results.unanswered(Outcome.WAITING, Reason.NOT_YET))
    assert "Waiting.\nA reading on or after 2025-04-01 helps." in day
    assert day.count("2025-04-01") == 1
    missing = said(
        changes_results.unanswered(Outcome.WAITING, Reason.REFERENCE_VALUE_MISSING, radiator="Bad")
    )
    assert "reference-date value of Bad is missing" in missing


def test_what_else_was_different_stands_below() -> None:
    text = said(changes_results.result(no_witness=NoWitness.WHOLE_FLAT, apart_days=120))
    assert "Wohnzimmer: mean target 21.0 °C before, 19.0 °C after." in text
    assert "heating wanted on 16.0 hours a day before, 12.5 after." in text
    assert "the comfort temperature was different after the change" in text
    assert "eco temperature was different" not in text
    assert "turned down on more days after the change" in text
    assert "The two sides lie 120 days apart." in text
    assert "no other room can be a witness" in text
    assert "apart" not in said(changes_results.result(apart_days=30))


def test_two_changes_judged_as_one_name_both() -> None:
    one = changes_results.result(
        days=(date(2025, 2, 3), date(2025, 2, 20)), what=("first", "second")
    )
    found = entry(one)
    assert found["what"] == ["first", "second"]
    assert "judged as one: 2025-02-03, 2025-02-20." in "\n".join(found["lines"])


def test_every_sentence_is_written_in_german_too() -> None:
    every = [
        changes_results.result(),
        changes_results.result(outcome=Outcome.MORE, low=8, high=21, whole_flat=True),
        *(
            changes_results.unanswered(
                Outcome.CANNOT_TELL,
                reason,
                radiator="Bad",
                smallest_percent=20,
                days=(date(2025, 1, 1), date(2025, 1, 9)),
                what=("a", "b"),
                no_witness=NoWitness.FEW_ROOMS,
            )
            for reason in Reason
        ),
    ]
    english = [said(one, "en") for one in every]
    german = [said(one, "de") for one in every]
    for one, other in zip(english, german, strict=True):
        assert len(one.splitlines()) == len(other.splitlines())
        for first, second in zip(one.splitlines(), other.splitlines(), strict=True):
            assert first != second, first
    assert "34 bis 56 % weniger Einheiten" in german[0]
    assert "Vorher: 09.12.2024 bis 03.02.2025" in german[0]


def test_only_a_file_with_changes_has_the_entity() -> None:
    without = load(config_data())
    assert "changes" not in [item.key for item in plan(without)]
    assert report.build(without, Ledger(), at(2025, 3, 1), TZ).changes is None
    assert "changes" in [item.key for item in plan(load(config_data(changes=[CHANGE])))]


def _counted(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    asked: list[Any] = []

    def evaluate(
        config: Any, changes: Any, chains: Any, hours: Any, today: date, tz: Any, **more: Any
    ) -> tuple[Result, ...]:
        asked.append((changes, sorted(chains), today))
        return (changes_results.result(),)

    monkeypatch.setattr(effect, "evaluate", evaluate)
    return asked


def test_the_report_asks_about_the_changes_as_of_the_local_day(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = _counted(monkeypatch)
    config = load(config_data(changes=[CHANGE]))
    built = report.build(config, Ledger(), at(2025, 3, 1, 23), TZ)
    assert built.changes is not None
    assert built.changes.state == "less"
    assert asked[0] == (
        config.changes,
        ["bathroom_towel", "bedroom_wall", "living_window"],
        date(2025, 3, 1),
    )


def test_a_refresh_asks_again_only_when_an_input_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = _counted(monkeypatch)
    config = load(config_data(changes=[CHANGE]))
    ledger = Ledger()
    record(ledger, config, "living_window", at(2025, 2, 3), 100)
    effects = report.Effects()

    def refresh(day: int, hour: int, *, file: Any = None) -> int:
        report.build(
            file or config,
            ledger,
            at(2025, 3, day, hour),
            TZ,
            effects=effects,
            settled=at(2025, 3, day, hour),
        )
        return len(asked)

    assert refresh(1, 9) == 1
    assert refresh(1, 9) == 1
    assert refresh(1, 10) == 1  # an hour finished
    record(ledger, config, "living_window", at(2025, 2, 10), 130)
    assert refresh(1, 11) == 2  # a reading
    ledger.correct(config, "living_window", now=at(2025, 3, 1, 11), tz=TZ, value=Fraction(131))
    assert refresh(1, 11) == 3  # a corrected one
    assert refresh(2, 1) == 4  # a new day
    # The same file read again is no change; another one is.
    assert refresh(2, 1, file=load(config_data(changes=[CHANGE]))) == 4
    assert refresh(2, 1, file=load(config_data(changes=[dict(CHANGE, what="other")]))) == 5
    # Also with a reading of today a finished hour asks nothing anew.
    record(ledger, config, "living_window", at(2025, 3, 2, 2), 140)
    assert refresh(2, 2) == 6
    assert refresh(2, 3) == 6


async def test_after_the_counters_caught_up_the_changes_are_asked_anew(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Counters that start may add hours of past days, which no kept summary holds."""
    asked = _counted(monkeypatch)
    await start_costs(hass, config_data(changes=[CHANGE]))
    runtime = hass.config_entries.async_entries("cave_costs")[0].runtime_data
    before = len(asked)
    runtime.refresh()
    assert len(asked) == before  # nothing changed
    runtime._start_counters()
    await hass.async_block_till_done()
    assert len(asked) == before + 1


async def test_the_entity_shows_the_newest_result_and_is_not_recorded(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    newest = changes_results.unanswered(Outcome.WAITING, Reason.NOT_YET)
    monkeypatch.setattr(
        effect, "evaluate", lambda *args, **kwargs: (newest, changes_results.result())
    )
    await start_costs(hass, config_data(changes=[CHANGE]))
    state = hass.states.get(ENTITY)
    assert state is not None
    assert state.state == "waiting"
    assert [one["result"] for one in state.attributes["changes"]] == ["waiting", "less"]
    assert state.attributes["options"] == ["waiting", "less", "more", "cannot_tell"]
    json.dumps(dict(state.attributes))  # plain values only
    assert "changes" in CostSensor._unrecorded_attributes
    hass.states.async_set("input_select.cave_message_language", "Deutsch")
    await hass.async_block_till_done()
    state = hass.states.get(ENTITY)
    assert state is not None
    assert "Noch offen." in state.attributes["changes"][0]["lines"]
