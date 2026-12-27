"""Care by use of the cooling (concept section 14.3, C13 and L10 to L14): what an hour is, the
message and "Done", what is stored, and that the unit is commanded the same with and without."""

from __future__ import annotations

import asyncio
import copy
from typing import Any

import pytest
from homeassistant.components import persistent_notification as pn
from homeassistant.components.climate import HVACMode
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from custom_components.cave_cooling.const import DOMAIN
from custom_components.cave_cooling.hours import MOST_SECONDS, Looks
from custom_components.cave_cooling.schema import ConfigError, parse
from tests.cave_cooling.fakes import COOLING, HEATING, Cooling

CARE = "binary_sensor.cave_cooling_bedroom_care_filter"
DONE = "button.cave_cooling_bedroom_care_filter_done"
ID = "cave_cooling_bedroom_care_filter"
STORE = "cave_cooling.care"
HOUR = 3600.0
NOON = "2026-03-02 12:00:00+00:00"


# --- L10, without Home Assistant ----------------------------------------------------------------


@pytest.mark.parametrize(("minutes", "added"), [(29, 29 * 60), (31, MOST_SECONDS), (-5, 0)])
def test_one_interval_counts_at_most_30_minutes_and_never_less_than_nothing(
    minutes: int, added: float
) -> None:
    looks = Looks()
    assert looks.look(1000.0, True) == 0.0
    assert looks.look(1000.0 + minutes * 60, True) == added


def test_a_clock_put_forward_a_day_adds_at_most_30_minutes() -> None:
    looks = Looks()
    looks.look(0.0, True)
    assert looks.look(86400.0, True) == MOST_SECONDS


def test_the_time_counts_when_the_unit_was_on_at_the_first_look() -> None:
    looks = Looks()
    looks.look(0.0, False)
    assert looks.look(60.0, True) == 0.0
    assert looks.look(120.0, False) == 60.0
    assert looks.look(180.0, False) == 0.0


# --- The file ------------------------------------------------------------------------------------


def cared(every: int = 10, **entry: Any) -> dict[str, Any]:
    content = copy.deepcopy(COOLING)
    content["rooms"][0]["care"] = [
        {"id": "filter", "task": "Clean the filter.", "every_hours": every, **entry}
    ]
    return content


@pytest.mark.parametrize(
    ("care", "field"),
    [
        ([], 'field "care":'),
        ([{"id": "filter", "task": "x", "every_hours": 9}], 'field "care[0].every_hours":'),
        ([{"id": "filter", "task": "x", "every_hours": 10001}], 'field "care[0].every_hours":'),
        ([{"id": "filter", "task": "x", "every_runs": 30}], 'field "care[0].every_runs":'),
        (
            [
                {"id": "a", "task": "x", "every_hours": 10},
                {"id": "a", "task": "x", "every_hours": 10},
            ],
            'field "care[1].id":',
        ),
    ],
)
def test_a_refusal_names_the_room_and_the_field(care: list[Any], field: str) -> None:
    content = copy.deepcopy(COOLING)
    content["rooms"][0]["care"] = care
    with pytest.raises(ConfigError) as error:
        parse(content, ())
    assert any(e.startswith('Room "bedroom"') and field in e for e in error.value.errors), (
        error.value.errors
    )


def test_the_entries_are_read_and_a_file_without_care_is_as_before() -> None:
    from custom_components.cave_cooling.schema import heating_rooms

    rooms = heating_rooms(HEATING)
    (room,) = parse(cared(), rooms).rooms
    assert [(c.id, c.task, c.every) for c in room.care] == [("filter", "Clean the filter", 10)]
    assert parse(COOLING, rooms).rooms[0].care == ()


# --- In Home Assistant ---------------------------------------------------------------------------


@pytest.fixture
async def cooling(hass: HomeAssistant, freezer: Any) -> Cooling:
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(NOON)
    rig = Cooling(hass, freezer)
    await rig.async_setup()
    return rig


def seed(hass_storage: dict[str, Any], seconds: float, told: int | None = None) -> None:
    entry = {"since": 1000.0, "told": told, "seconds": seconds}
    hass_storage[STORE] = {
        "version": 1,
        "key": STORE,
        "data": {"care": {"bedroom": {"filter": entry}}},
    }


def stored(hass_storage: dict[str, Any], entry: str = "filter") -> dict[str, Any]:
    found: dict[str, Any] = hass_storage[STORE]["data"]["care"]["bedroom"][entry]
    return found


def state(hass: HomeAssistant, entity_id: str) -> str | None:
    found = hass.states.get(entity_id)
    return None if found is None else found.state


def count(hass: HomeAssistant, entity: str = CARE) -> Any:
    return hass.states.get(entity).attributes["count"]  # type: ignore[union-attr]


async def switch(cooling: Cooling, mode: HVACMode) -> None:
    cooling.unit.person(hvac_mode=mode)
    await cooling.hass.async_block_till_done()


async def press(hass: HomeAssistant, button: str = DONE) -> None:
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    await hass.async_block_till_done()


async def reload(cooling: Cooling, content: dict[str, Any]) -> None:
    cooling.write(content)
    await cooling.hass.services.async_call(DOMAIN, "reload", blocking=True)
    await cooling.hass.async_block_till_done()


def messages(cooling: Cooling) -> list[str]:
    return cooling.messages("care_filter")


async def idle_house(cooling: Cooling) -> None:
    """The schedule off: the rules keep the unit off, and a change at the remote is left alone
    for six hours (C9), so that only a person drives it."""
    cooling.hass.states.async_set("schedule.bedroom_cooling", "off")
    await cooling.hass.async_block_till_done()
    await cooling.advance(6 * 60, step=60)  # past the waiting time after the start (C8)


@pytest.mark.parametrize(
    ("mode", "counts"),
    [(HVACMode.COOL, 2), (HVACMode.FAN_ONLY, 2), (HVACMode.DRY, 2), (HVACMode.OFF, 0)],
)
async def test_every_mode_but_off_counts(cooling: Cooling, mode: HVACMode, counts: int) -> None:
    await cooling.async_start(cared())
    await idle_house(cooling)
    await switch(cooling, mode)
    await cooling.advance(2 * HOUR + 900, step=300)  # the unit reports nothing
    assert count(cooling.hass) == counts


async def test_the_15_minute_look_never_reaches_the_rules(
    cooling: Cooling, monkeypatch: pytest.MonkeyPatch
) -> None:
    await cooling.async_start(cared())
    await idle_house(cooling)
    await switch(cooling, HVACMode.FAN_ONLY)
    await cooling.advance(600, step=60)
    runtime = cooling.hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    reached: list[str] = []
    logic = runtime.rooms["bedroom"]
    monkeypatch.setattr(runtime, "_evaluate", lambda room: reached.append("evaluate"))
    monkeypatch.setattr(logic, "unit_report", lambda *args: reached.append("report") or [])
    await cooling.advance(3 * HOUR, step=300)
    assert count(cooling.hass) == 3
    assert reached == []


@pytest.mark.parametrize("with_care", [False, True])
async def test_the_unit_is_commanded_the_same_with_and_without_care(
    cooling: Cooling, hass_storage: dict[str, Any], with_care: bool
) -> None:
    seed(hass_storage, 10 * HOUR)  # due from the start
    await cooling.async_start(cared() if with_care else COOLING)
    await cooling.advance(6 * 60)
    for _ in range(3 * 12):
        await cooling.advance(300, step=300)
    cooling.hass.states.async_set("schedule.bedroom_cooling", "off")
    await cooling.advance(HOUR, step=300)
    assert cooling.unit.calls == [
        ("set_temperature", {"temperature": 24.0, "hvac_mode": "cool"}),
        ("set_hvac_mode", {"hvac_mode": "off"}),
    ]
    assert cooling.switch.calls == []
    assert bool(messages(cooling)) is with_care


async def test_an_outage_and_a_stop_add_nothing(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    await cooling.async_start(cared())
    await idle_house(cooling)
    await switch(cooling, HVACMode.FAN_ONLY)
    await cooling.advance(HOUR, step=300)
    cooling.unit.set_available(False)
    await cooling.hass.async_block_till_done()
    await cooling.advance(3 * HOUR, step=300)
    assert count(cooling.hass) == 1
    entry = cooling.hass.config_entries.async_entries(DOMAIN)[0]
    cooling.unit.set_available(True)
    await cooling.hass.async_block_till_done()
    await cooling.advance(600, step=60)
    assert await cooling.hass.config_entries.async_unload(entry.entry_id)
    assert stored(hass_storage)["seconds"] == HOUR + 600
    cooling.freezer.tick(5 * HOUR)
    assert await cooling.hass.config_entries.async_setup(entry.entry_id)
    await cooling.hass.async_block_till_done()
    assert stored(hass_storage)["seconds"] == HOUR + 600
    assert count(cooling.hass) == 1


async def test_a_stop_of_home_assistant_writes_the_time_since_the_last_look(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    await cooling.async_start(cared())
    await idle_house(cooling)
    await switch(cooling, HVACMode.FAN_ONLY)
    await cooling.advance(1200, step=60)
    assert stored(hass_storage)["seconds"] < 1200
    await cooling.hass.async_stop(force=True)
    assert stored(hass_storage)["seconds"] == 1200


async def test_a_stop_event_while_home_assistant_runs_writes_nothing(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    """The core's state says whether Home Assistant stops, not the event."""
    await cooling.async_start(cared())
    await idle_house(cooling)
    await switch(cooling, HVACMode.FAN_ONLY)
    await cooling.advance(1200, step=60)
    before = stored(hass_storage)["seconds"]
    cooling.hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await cooling.advance(2)
    assert stored(hass_storage)["seconds"] == before < 1200


async def test_the_seconds_are_written_while_on_and_when_the_unit_goes_off(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    await cooling.async_start(cared())
    await idle_house(cooling)
    await switch(cooling, HVACMode.FAN_ONLY)
    for quarter in range(1, 5):
        await cooling.advance(15 * 60, step=60)
        assert stored(hass_storage)["seconds"] >= quarter * 900 - 900
    await cooling.advance(420, step=60)
    await switch(cooling, HVACMode.OFF)
    assert stored(hass_storage)["seconds"] == 4 * 900 + 420


async def test_the_message_its_words_and_its_button(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    seed(hass_storage, 10 * HOUR + 1)
    await cooling.async_start(cared())
    (message,) = messages(cooling)
    assert message == (
        "Schlafzimmer: the air conditioner was on for 10 hours since this count began. "
        "Clean the filter."
    )
    (call,) = [c for c in cooling.notified if c.data.get("notification_id") == ID]
    assert call.data["title"] == "Cooling"
    assert call.data["actions"] == [
        {"action": "CAVE_COOLING_CARE:bedroom|filter|1000", "title": "Done"}
    ]
    assert "tv" not in call.data
    assert call.data["later"] is True, "it can wait for the daily summary"
    assert stored(hass_storage)["told"] == 10
    assert state(cooling.hass, CARE) == "on"


async def test_due_hours_are_told_at_8_and_not_before_home_assistant_started(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    seed(hass_storage, 10 * HOUR)
    cooling.freezer.move_to("2026-03-02 22:00:00+00:00")
    cooling.summer()
    cooling.hass.set_state(CoreState.not_running)
    await cooling.async_start(cared())
    cooling.hass.set_state(CoreState.running)
    cooling.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await cooling.hass.async_block_till_done()
    assert messages(cooling) == []
    cooling.freezer.move_to("2026-03-03 07:59:00+00:00")
    await cooling.advance(30)
    assert messages(cooling) == []
    await cooling.advance(60)
    assert len(messages(cooling)) == 1


async def test_nothing_is_told_before_home_assistant_has_started(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    seed(hass_storage, 10 * HOUR)
    cooling.hass.set_state(CoreState.not_running)
    await cooling.async_start(cared())
    assert messages(cooling) == []
    assert state(cooling.hass, CARE) == "on"
    await switch(cooling, HVACMode.FAN_ONLY)
    await cooling.advance(20 * 60, step=300)  # looks, which check what is due
    assert messages(cooling) == []
    cooling.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)  # the event alone is no start
    await cooling.hass.async_block_till_done()
    assert messages(cooling) == []
    cooling.hass.set_state(CoreState.running)
    cooling.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await cooling.hass.async_block_till_done()
    assert len(messages(cooling)) == 1


async def test_done_from_the_button_and_from_the_phone_once(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    seed(hass_storage, 10 * HOUR)
    cooling.hass.services.async_remove("script", "cave_notify")
    await cooling.async_start(cared())
    assert ID in pn._async_get_or_create_notifications(cooling.hass)
    await press(cooling.hass)
    assert ID not in pn._async_get_or_create_notifications(cooling.hass)
    assert count(cooling.hass) == 0
    assert state(cooling.hass, CARE) == "off"
    since = stored(hass_storage)["since"]
    cooling.freezer.tick(60)
    cooling.hass.bus.async_fire(
        "mobile_app_notification_action", {"action": "CAVE_COOLING_CARE:bedroom|filter|1000"}
    )
    await cooling.hass.async_block_till_done()
    assert stored(hass_storage)["since"] == since  # an old message does nothing
    cooling.freezer.tick(60)
    action = f"CAVE_COOLING_CARE:bedroom|filter|{int(since)}"
    cooling.hass.bus.async_fire("mobile_app_notification_action", {"action": action})
    await cooling.hass.async_block_till_done()
    assert stored(hass_storage)["since"] == since  # nothing was said about this count yet


async def test_done_on_the_message_begins_the_count_anew(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    seed(hass_storage, 10 * HOUR)
    await cooling.async_start(cared())
    action = "CAVE_COOLING_CARE:bedroom|filter|1000"
    for other in (None, [action], f"{action} ", action.replace("filter", "belt")):
        cooling.hass.bus.async_fire("mobile_app_notification_action", {"action": other})
        await cooling.hass.async_block_till_done()
        assert stored(hass_storage)["since"] == 1000
    cooling.hass.bus.async_fire("mobile_app_notification_action", {"action": action})
    await cooling.hass.async_block_till_done()
    assert stored(hass_storage)["since"] > 1000


async def test_done_counts_what_ran_until_now_in_the_old_count(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    content = cared()
    content["rooms"][0]["care"].append({"id": "belt", "task": "B", "every_hours": 100})
    await cooling.async_start(content)
    await idle_house(cooling)
    await switch(cooling, HVACMode.FAN_ONLY)
    await cooling.advance(25 * 60, step=60)
    await press(cooling.hass)
    await cooling.advance(40 * 60, step=60)
    await switch(cooling, HVACMode.OFF)
    assert stored(hass_storage)["seconds"] == 40 * 60
    assert stored(hass_storage, "belt")["seconds"] == 65 * 60


async def test_done_during_the_save_leaves_no_message(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    seed(hass_storage, 10 * HOUR)
    cooling.freezer.move_to("2026-03-02 22:00:00+00:00")
    await cooling.async_start(cared())
    runtime = cooling.hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    gate = asyncio.Event()
    real = runtime._care_store.async_save

    async def save(data: Any) -> None:
        await gate.wait()
        await real(data)

    runtime._care_store.async_save = save
    cooling.freezer.move_to("2026-03-03 09:00:00+00:00")
    runtime._care_check()
    runtime._care_check()
    for _ in range(10):
        await asyncio.sleep(0)
    assert messages(cooling) == []
    runtime.care_done("bedroom", "filter")
    gate.set()
    await cooling.hass.async_block_till_done()
    assert messages(cooling) == []


async def test_an_entry_out_of_the_file_over_a_save_and_in_again(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    seed(hass_storage, 7 * HOUR)
    await cooling.async_start(cared())
    await reload(cooling, cared(id="belt"))
    assert stored(hass_storage)["seconds"] == 7 * HOUR
    assert count(cooling.hass, "binary_sensor.cave_cooling_bedroom_care_belt") == 0
    await reload(cooling, cared(task="Another"))
    assert count(cooling.hass) == 7


async def test_an_unreadable_store_begins_anew(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    seed(hass_storage, 7 * HOUR)
    hass_storage[STORE]["data"] = "junk"
    await cooling.async_start(cared())
    assert count(cooling.hass) == 0


def ours(hass: HomeAssistant) -> set[str]:
    return {e.entity_id for e in er.async_get(hass).entities.values() if e.platform == DOMAIN}


def registry_removals(hass: HomeAssistant) -> list[str]:
    """The entity ids removed from the registry from now on."""
    removed: list[str] = []

    @callback
    def note(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        if event.data["action"] == "remove":
            removed.append(event.data["entity_id"])

    hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, note)
    return removed


async def test_the_entities_leave_with_their_entry_and_only_then(cooling: Cooling) -> None:
    content = cared()
    content["rooms"][0]["care"].append({"id": "belt", "task": "B", "every_hours": 100})
    await cooling.async_start(content)
    before = ours(cooling.hass)
    assert {CARE, DONE} < before
    assert cooling.hass.states.get(DONE).name == "Schlafzimmer Done: Clean the filter"  # type: ignore[union-attr]
    removed = registry_removals(cooling.hass)
    entry = cooling.hass.config_entries.async_entries(DOMAIN)[0]
    assert await cooling.hass.config_entries.async_reload(entry.entry_id)  # a restart
    await cooling.hass.async_block_till_done()
    assert ours(cooling.hass) == before
    assert removed == []  # not removed and made anew, which would lose what a person set
    content["rooms"][0]["care"] = content["rooms"][0]["care"][1:]
    await reload(cooling, content)
    assert ours(cooling.hass) == before - {CARE, DONE}
    await reload(cooling, COOLING)
    assert not any("care" in entity for entity in ours(cooling.hass))
    assert "button.cave_cooling_bedroom_resume" in ours(cooling.hass)


async def test_a_home_without_care_has_no_entity_and_no_store(
    cooling: Cooling, hass_storage: dict[str, Any]
) -> None:
    await cooling.async_start()
    await cooling.advance(10 * 60)
    assert not any("care" in entity for entity in ours(cooling.hass))
    entry = cooling.hass.config_entries.async_entries(DOMAIN)[0]
    assert await cooling.hass.config_entries.async_unload(entry.entry_id)
    assert STORE not in hass_storage
