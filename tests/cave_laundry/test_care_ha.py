"""Care by use of the laundry in Home Assistant (concept section 17.3, L9 to L14): what a run is,
the message and "Done", what is stored, the entities, and a home without ``care``."""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from homeassistant.components import persistent_notification as pn
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, Event, HomeAssistant, ServiceCall, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed, async_mock_service

from custom_components.cave_laundry.const import DOMAIN
from tests.cave_laundry.test_integration import (
    BUTTON,
    ENERGY,
    FILE,
    SENSOR,
    SWITCH,
    Home,
    write_applied,
)
from tests.cave_laundry.test_integration import home as home

CARE = "binary_sensor.cave_laundry_washing_machine_care_lint"
DONE = "button.cave_laundry_washing_machine_care_lint_done"
ID = "cave_laundry_washing_machine_care_lint"
STORE = "cave_laundry.care"
RUNS = "cave_laundry.runs"
# The moment the tests start at (``Home.start``), and the count's beginning in the seeded stores.
NOW = 1_772_442_000.0
SINCE = NOW - 100_000


def cared(every: int = 30, **entry: Any) -> dict[str, Any]:
    content = copy.deepcopy(FILE)
    content["machines"][0]["care"] = [
        {"id": "lint", "task": "Clean the lint screen.", "every_runs": every, **entry}
    ]
    return content


def lines(count: int, machine: str = "washing_machine", first: float = SINCE + 100) -> list[str]:
    return [f"{machine},{int(first) + n},40,," for n in range(count)]


def seed(
    hass_storage: dict[str, Any],
    runs: list[str],
    since: float | None = SINCE,
    told: int | None = None,
) -> None:
    hass_storage[RUNS] = {
        "version": 1,
        "key": RUNS,
        "data": {"since": "2026-01-01", "runs": runs},
    }
    if since is not None:
        entry = {"since": since, "told": told, "seconds": 0.0}
        hass_storage[STORE] = {
            "version": 1,
            "key": STORE,
            "data": {"care": {"washing_machine": {"lint": entry}}},
        }


def stored(hass_storage: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = hass_storage[STORE]["data"]["care"]["washing_machine"]["lint"]
    return found


async def zone(hass: HomeAssistant) -> None:
    await hass.config.async_set_time_zone("UTC")


def sent(calls: list[ServiceCall]) -> list[ServiceCall]:
    return [call for call in calls if call.data.get("notification_id") == ID]


@pytest.fixture
async def notify(hass: HomeAssistant) -> list[ServiceCall]:
    await zone(hass)
    return async_mock_service(hass, "script", "cave_notify")


async def press(hass: HomeAssistant, button: str = DONE) -> None:
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    await hass.async_block_till_done()


async def phone(hass: HomeAssistant, action: str) -> None:
    hass.bus.async_fire("mobile_app_notification_action", {"action": action})
    await hass.async_block_till_done()


async def at(home: Home, when: str) -> None:
    home.freezer.move_to(when)
    async_fire_time_changed(home.hass)
    await home.hass.async_block_till_done()


async def reload(home: Home, content: dict[str, Any]) -> None:
    write_applied(home.hass, content)
    await home.hass.services.async_call(DOMAIN, "reload", blocking=True)
    await home.hass.async_block_till_done()


# --- L9: what a run is --------------------------------------------------------------------------


@pytest.mark.parametrize(("count", "due"), [(29, False), (30, True), (31, True)])
async def test_the_count_is_the_machines_runs_since_the_count_began(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall], count: int, due: bool
) -> None:
    seed(
        hass_storage,
        [
            *lines(count),
            *lines(5, "dryer"),
            *lines(3, first=SINCE - 50),  # before the count began
            f"washing_machine,{int(NOW) + 86400},40,,",  # dated a day ahead
        ],
    )
    await home.start(cared())
    assert home.attribute(CARE, "count") == count
    assert home.attribute(CARE, "every") == 30
    assert home.attribute(CARE, "unit") == "runs"
    assert home.attribute(CARE, "since") == dt_util.utc_from_timestamp(SINCE).isoformat()
    assert home.state(CARE) == ("on" if due else "off")
    assert len(sent(notify)) == int(due)
    await press(home.hass)
    assert home.attribute(CARE, "count") == 0
    assert home.state(CARE) == "off"


async def test_a_stopped_run_counts_and_a_run_shorter_than_min_run_does_not(
    home: Home, notify: list[ServiceCall]
) -> None:
    await home.start(cared())
    await home.power(200.0, then=60)
    await home.power(0.5, then=10 * 60)  # shorter than min_run
    assert home.attribute(CARE, "count") == 0
    await home.power(200.0, then=60)
    assert home.state(SENSOR) == "running"
    await home.tick(30 * 60)
    home.hass.states.async_set(SWITCH, "off")
    await home.power(0.5, then=10 * 60)
    assert home.state(SENSOR) == "stopped"
    assert home.attribute(CARE, "count") == 1


async def test_done_during_a_run_leaves_that_run_to_the_new_count(
    home: Home, notify: list[ServiceCall]
) -> None:
    await home.start(cared())
    await home.power(200.0, then=60)
    await home.tick(30 * 60)
    await press(home.hass)
    await home.tick(60)
    home.hass.states.async_set(ENERGY, "12.9", {"unit_of_measurement": "kWh"})
    await home.power(0.5, then=10 * 60)
    assert home.state(SENSOR) == "done"
    assert home.attribute(CARE, "count") == 1


async def test_done_between_a_runs_end_and_its_message_leaves_it_to_the_old_count(
    home: Home, notify: list[ServiceCall]
) -> None:
    await home.start(cared())
    await home.power(200.0, then=60)
    await home.tick(30 * 60)
    await home.power(0.5, then=60)  # it ended, and is told only after stop_after
    await press(home.hass)
    await home.tick(10 * 60)
    assert home.state(SENSOR) == "done"
    assert home.attribute(CARE, "count") == 0


async def test_the_list_of_runs_is_not_read_at_a_power_reading(
    home: Home, notify: list[ServiceCall], monkeypatch: pytest.MonkeyPatch
) -> None:
    await home.start(cared())
    runs = home.entry().runtime_data.runs
    read: list[None] = []
    monkeypatch.setattr(runs, "runs", lambda: read.append(None) or [])
    await home.power(200.0, then=60)
    await home.power(210.0, then=60)
    assert read == []
    await press(home.hass)
    assert read


async def test_emptied_does_not_touch_the_count_and_done_does_not_empty(
    home: Home, notify: list[ServiceCall]
) -> None:
    await home.start(cared())
    await home.run_to_done()
    await press(home.hass, BUTTON)
    assert home.state(SENSOR) == "idle"
    assert home.attribute(CARE, "count") == 1
    await home.run_to_done()
    await press(home.hass)
    assert home.state(SENSOR) == "done"
    assert home.attribute(CARE, "count") == 0


# --- L11: told by use ---------------------------------------------------------------------------


async def test_the_message_once_with_its_words_and_its_button(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(30))
    await home.start(cared())
    (message,) = sent(notify)
    assert message.data["title"] == "Laundry"
    assert message.data["message"] == (
        "Waschmaschine has run 30 times since this count began. Clean the lint screen."
    )
    action = f"CAVE_LAUNDRY_CARE:washing_machine|lint|{int(SINCE)}"
    assert message.data["actions"] == [{"action": action, "title": "Done"}]
    assert "tv" not in message.data
    assert message.data["later"] is True, "it can wait for the daily summary"
    assert stored(hass_storage)["told"] == 30
    await reload(home, cared(task="Another task"))
    assert home.state(CARE) == "on"
    assert len(sent(notify)) == 1


async def test_a_message_due_at_night_waits_for_8_with_the_count_of_then(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(29))
    await home.start(cared())
    await at(home, "2026-03-02 21:30:00+00:00")
    await home.power(200.0, then=60)
    await home.tick(30 * 60)
    home.hass.states.async_set(ENERGY, "12.9", {"unit_of_measurement": "kWh"})
    await home.power(0.5, then=10 * 60)
    assert home.state(CARE) == "on"
    assert sent(notify) == []
    await at(home, "2026-03-03 07:59:59+00:00")
    assert sent(notify) == []
    await at(home, "2026-03-03 08:00:00+00:00")
    (message,) = sent(notify)
    assert "run 30 times" in message.data["message"]


async def test_due_at_night_and_done_before_the_morning_says_nothing(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(30))
    await zone(home.hass)
    home.freezer.move_to("2026-03-02 22:00:00+00:00")
    write_applied(home.hass, cared())
    await start_at_current_time(home)
    assert home.state(CARE) == "on"
    assert sent(notify) == []
    await at(home, "2026-03-02 23:00:00+00:00")
    await press(home.hass)
    await at(home, "2026-03-03 08:00:00+00:00")
    assert sent(notify) == []


async def start_at_current_time(home: Home) -> None:
    """``Home.start`` without its move to the start."""
    move = home.freezer.move_to
    home.freezer.move_to = lambda _when: None
    try:
        await home.start(cared())
    finally:
        home.freezer.move_to = move


async def test_nothing_is_told_before_home_assistant_has_started(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(30))
    home.hass.set_state(CoreState.not_running)
    await home.start(cared())
    assert home.state(CARE) == "on"
    assert sent(notify) == []
    assert stored(hass_storage)["told"] is None
    home.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)  # the event alone is no start
    await home.hass.async_block_till_done()
    assert sent(notify) == []
    home.hass.set_state(CoreState.running)
    home.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await home.hass.async_block_till_done()
    assert len(sent(notify)) == 1


async def test_a_restart_after_the_message_says_nothing_again(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(30), told=30)
    await home.start(cared())
    assert home.state(CARE) == "on"
    assert sent(notify) == []


class Held:
    """The care store's writes wait until ``release``."""

    def __init__(self, runtime: Any) -> None:
        self.gate = asyncio.Event()
        self.waiting = 0
        self.real: Callable[[Any], Awaitable[None]] = runtime._care_store.async_save

        async def save(data: Any) -> None:
            self.waiting += 1
            await self.gate.wait()
            await self.real(data)

        runtime._care_store.async_save = save

    async def settle(self) -> None:
        for _ in range(10):
            await asyncio.sleep(0)


async def due_but_not_yet(home: Home, hass_storage: dict[str, Any]) -> tuple[Any, Held]:
    """30 runs, at night, so that the message is still to be sent; then the writes are held."""
    seed(hass_storage, lines(30))
    write_applied(home.hass, cared())
    home.freezer.move_to("2026-03-02 22:00:00+00:00")
    await start_at_current_time(home)
    runtime = home.entry().runtime_data
    held = Held(runtime)
    home.freezer.move_to("2026-03-03 09:00:00+00:00")
    runtime._care_check()
    await held.settle()
    return runtime, held


async def test_a_second_trigger_during_the_save_tells_once(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    runtime, held = await due_but_not_yet(home, hass_storage)
    runtime._care_check()
    runtime._care_check()
    assert sent(notify) == []
    held.gate.set()
    await home.hass.async_block_till_done()
    assert len(sent(notify)) == 1


async def test_told_is_stored_before_the_message_is_sent(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    _runtime, held = await due_but_not_yet(home, hass_storage)
    assert sent(notify) == []
    assert stored(hass_storage)["told"] is None
    held.gate.set()
    await home.hass.async_block_till_done()
    assert stored(hass_storage)["told"] == 30
    assert len(sent(notify)) == 1


async def test_done_during_the_save_leaves_no_message(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    runtime, held = await due_but_not_yet(home, hass_storage)
    runtime.care_done("washing_machine", "lint")
    held.gate.set()
    await home.hass.async_block_till_done()
    assert sent(notify) == []


async def test_a_stop_between_the_store_and_the_message_loses_it_and_the_sensor_stays_on(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    runtime, held = await due_but_not_yet(home, hass_storage)
    stopping = home.hass.async_create_task(runtime.async_stop())
    await held.settle()
    held.gate.set()
    await stopping
    await home.hass.async_block_till_done()
    assert sent(notify) == []
    assert stored(hass_storage)["told"] == 30


# --- L12, L13: the message and "Done" -----------------------------------------------------------


async def test_a_persistent_notification_goes_at_done(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    await zone(home.hass)
    seed(hass_storage, lines(30))
    await home.start(cared())
    assert ID in pn._async_get_or_create_notifications(home.hass)
    await press(home.hass)
    assert ID not in pn._async_get_or_create_notifications(home.hass)


async def test_the_phones_button_does_nothing_before_the_message(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(29))
    await home.start(cared())
    assert sent(notify) == []
    await phone(home.hass, f"CAVE_LAUNDRY_CARE:washing_machine|lint|{int(SINCE)}")
    assert home.attribute(CARE, "count") == 29


async def test_the_phones_button_acts_only_on_its_own_count(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(30))
    await home.start(cared())
    action = sent(notify)[0].data["actions"][0]["action"]
    await phone(home.hass, "SOMETHING_ELSE")
    await phone(home.hass, f"CAVE_LAUNDRY_CARE:washing_machine|lint|{int(SINCE) - 1}")
    assert home.attribute(CARE, "count") == 30
    await home.tick(60)
    await phone(home.hass, action)
    assert home.attribute(CARE, "count") == 0
    assert home.state(CARE) == "off"
    since = home.attribute(CARE, "since")
    await home.tick(60)
    await phone(home.hass, action)  # the second phone, and an old message
    assert home.attribute(CARE, "since") == since


async def test_done_before_it_is_due_begins_the_count(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(12))
    await home.start(cared())
    await home.tick(60)
    await press(home.hass)
    assert home.attribute(CARE, "count") == 0
    assert stored(hass_storage)["since"] == NOW + 60
    assert stored(hass_storage)["told"] is None


async def test_each_recipient_gets_the_message_and_loses_it_at_done(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    await zone(home.hass)
    sends: list[ServiceCall] = []
    clears = async_mock_service(home.hass, "script", "cave_notify_clear")

    async def notify_script(call: ServiceCall) -> None:
        sends.append(call)
        if call.data["notify_service"] == "notify.one":
            raise ValueError("this phone fails")

    home.hass.services.async_register("script", "cave_notify", notify_script)
    seed(hass_storage, lines(30))
    content = cared()
    content["recipients"] = ["notify.one", "notify.two"]
    await home.start(content)
    assert [call.data["notify_service"] for call in sent(sends)] == ["notify.one", "notify.two"]
    assert {call.data["tag"] for call in sent(sends)} == {ID}
    await press(home.hass)
    assert [(call.data["tag"], call.data["notify_service"]) for call in clears] == [
        (ID, "notify.one"),
        (ID, "notify.two"),
    ]


# --- L14: what is kept --------------------------------------------------------------------------


async def test_a_first_start_counts_from_now(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(100), since=None)
    await home.start(cared())
    assert home.attribute(CARE, "count") == 0
    assert sent(notify) == []
    assert stored(hass_storage)["since"] == NOW
    await reload(home, cared(task="Another task"))
    assert stored(hass_storage)["since"] == NOW


async def test_another_id_is_a_new_entry_and_one_taken_out_goes_on(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(12))
    await home.start(cared())
    await reload(home, cared(id="belt"))
    assert home.attribute("binary_sensor.cave_laundry_washing_machine_care_belt", "count") == 0
    # A save happens (the new entry's), and the old one is written back unchanged.
    assert stored(hass_storage) == {"since": SINCE, "told": None, "seconds": 0.0}
    await reload(home, cared())
    assert home.attribute(CARE, "count") == 12


async def test_an_entry_out_of_the_file_over_a_save_and_in_again(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(12))
    content = cared()
    content["machines"][1]["care"] = [{"id": "heat", "task": "Heat", "every_runs": 5}]
    await home.start(content)
    del content["machines"][0]["care"]
    await reload(home, content)
    await press(home.hass, "button.cave_laundry_dryer_care_heat_done")
    assert stored(hass_storage)["since"] == SINCE
    await reload(home, cared())
    assert home.attribute(CARE, "count") == 12


async def test_an_unreadable_list_of_runs_forgets_a_told_above_the_count(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(30), told=30)
    hass_storage[RUNS]["data"] = {"since": "2026-01-01", "runs": "junk"}
    await home.start(cared())
    assert home.attribute(CARE, "count") == 0
    assert stored(hass_storage)["told"] is None


async def test_an_unreadable_store_begins_anew_and_the_rules_go_on(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(12))
    hass_storage[STORE]["data"] = {"care": {"washing_machine": {"lint": "junk"}}}
    await home.start(cared())
    assert home.attribute(CARE, "count") == 0
    assert ir.async_get(home.hass).async_get_issue(DOMAIN, "stored_state_unreadable")
    await home.run_to_done()
    assert home.state(SENSOR) == "done"
    assert home.attribute(CARE, "count") == 1


async def test_a_since_ahead_of_the_clock_counts_from_now(
    home: Home, hass_storage: dict[str, Any], notify: list[ServiceCall]
) -> None:
    seed(hass_storage, lines(12), since=NOW + 86400)
    await home.start(cared())
    assert stored(hass_storage)["since"] == NOW
    assert home.attribute(CARE, "count") == 0


# --- The entities, and a home without care ------------------------------------------------------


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


async def test_the_entities_leave_with_their_entry_and_only_then(
    home: Home, notify: list[ServiceCall]
) -> None:
    content = cared()
    content["machines"][0]["care"].append({"id": "lint_done", "task": "B", "every_runs": 5})
    await home.start(content)
    before = ours(home.hass)
    assert {CARE, DONE} < before
    assert home.hass.states.get(DONE).name == "Waschmaschine Done: Clean the lint screen"
    assert home.hass.states.get(CARE).name == "Waschmaschine Clean the lint screen"
    removed = registry_removals(home.hass)
    assert await home.hass.config_entries.async_reload(home.entry().entry_id)  # a restart
    await home.hass.async_block_till_done()
    assert ours(home.hass) == before
    assert removed == []  # not removed and made anew, which would lose what a person set
    content["machines"][0]["care"] = content["machines"][0]["care"][1:]
    await reload(home, content)
    assert ours(home.hass) == before - {CARE, DONE}
    await reload(home, FILE)
    assert not any("care" in entity for entity in ours(home.hass))
    assert SENSOR in ours(home.hass)
    assert BUTTON in ours(home.hass)


async def test_a_home_without_care_has_no_entity_no_store_and_no_listening(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    await home.start()
    await home.run_to_done()
    assert not any("care" in entity for entity in ours(home.hass))
    await home.hass.config_entries.async_unload(home.entry().entry_id)
    assert STORE not in hass_storage
