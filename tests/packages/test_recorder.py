"""What the notifications package leaves in Home Assistant's database, logbook and traces.

The sensors are checked once a minute by a run of the automation "Cave: notify about what needs
attention" (issue #31). Every run changes that automation's `last_triggered` and `current`, and
fires `automation_triggered` and `cave_attention_check`: four rows a minute, 5,760 a day kept for
90 days, on a server that may run from an SD card, and 1,440 logbook lines a day. The recorder
section of homeassistant/configuration.yaml leaves them out. These tests apply that section to what
the package really fires, with the recorder's own event listener, so a wrong entry fails here. The
automation keeps the traces of two hours of runs, so the run that pushed can be found.
"""

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import recorder
from homeassistant.components.recorder.core import Recorder
from homeassistant.components.trace.util import async_list_traces
from homeassistant.const import ATTR_ENTITY_ID, EVENT_STATE_CHANGED, MATCH_ALL
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.entityfilter import convert_include_exclude_filter
from pytest_homeassistant.common import async_mock_service

from tests.packages.helpers import advance, load_package, set_helper

CONFIGURATION = Path(__file__).resolve().parents[2] / "homeassistant" / "configuration.yaml"
BATTERY = {"device_class": "battery", "unit_of_measurement": "%", "friendly_name": "Hall contact"}
PUSHING = "automation.cave_notify_about_what_needs_attention"


def configured() -> tuple[Callable[[str], bool] | None, set[str]]:
    """The recorder's entity filter and excluded event types as configuration.yaml sets them,
    derived as the recorder's own set-up does (``recorder.async_setup``)."""

    class Loader(yaml.SafeLoader):
        """Home Assistant's ``!include`` tags are read as nothing: only ``recorder`` matters."""

    Loader.add_multi_constructor("!", lambda _loader, _suffix, _node: None)
    configuration = yaml.load(CONFIGURATION.read_text(encoding="utf-8"), Loader=Loader)  # noqa: S506
    conf = recorder.CONFIG_SCHEMA({"recorder": configuration["recorder"]})["recorder"]
    entity_filter = convert_include_exclude_filter(conf)
    excluded = set(conf[recorder.CONF_EXCLUDE].get(recorder.CONF_EVENT_TYPES, []))
    excluded.discard(EVENT_STATE_CHANGED)
    return None if entity_filter.empty_filter else entity_filter.get_filter(), excluded


def _describe(event: Event) -> str:
    entity_id = event.data.get(ATTR_ENTITY_ID)
    return f"{event.event_type} {entity_id}" if entity_id else event.event_type


class Bus:
    """Every event fired from now on, and those of them the recorder would write.

    What it would write is what the recorder's own event listener (``Recorder.async_initialize``)
    puts into its queue, configured as configuration.yaml configures it. The listener runs on a
    stand-in for the recorder that has no database and keeps what is queued, so Home Assistant's
    code decides, not a copy of it; should a new Home Assistant need more of the recorder there,
    this fails by the name of what is missing.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self.fired: list[str] = []
        self.written: list[str] = []
        hass.bus.async_listen(MATCH_ALL, self._listen)
        entity_filter, excluded = configured()
        stand_in = SimpleNamespace(
            hass=hass,
            entity_filter=entity_filter,
            exclude_event_types=excluded,
            _queue=SimpleNamespace(put_nowait=self._queued),
            _queued_states={},
            _async_check_queue=lambda _now: None,
        )
        Recorder.async_initialize(cast(Recorder, stand_in))

    @callback
    def _listen(self, event: Event[Any]) -> None:
        self.fired.append(_describe(event))

    def _queued(self, event: Event[Any]) -> None:
        self.written.append(_describe(event))


async def test_a_quiet_hour_writes_nothing(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Sixty checks in which nothing changes leave no row behind.

    Unchanged sensors are only "reported", which the recorder does not write; the runs of the
    pushing automation and the event that starts the check are left out by configuration.yaml.
    """
    await load_package(hass, freezer)
    hass.states.async_set("sensor.hall_contact_battery", "80", BATTERY)
    await advance(hass, freezer, 1)
    bus = Bus(hass)

    await advance(hass, freezer, 60)

    assert bus.written == []
    assert bus.fired.count("cave_attention_check") == 60, "the checks did happen"
    assert bus.fired.count(f"automation_triggered {PUSHING}") == 60


async def test_a_push_is_still_recorded_where_the_owner_looks(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """The sensor's new state, the notification script and the copy to the phone are kept.

    The logbook shows "Cave: send a notification copy" triggered, once per push, and the
    sensor's history shows when the entry appeared.
    """
    async_mock_service(hass, "notify", "test_phone")
    await load_package(hass, freezer)
    await set_helper(hass, "cave_notify_service", "notify.test_phone")
    bus = Bus(hass)
    written = bus.written
    hass.states.async_set("sensor.hall_contact_battery", "12", BATTERY)

    await advance(hass, freezer, 1)

    assert "state_changed sensor.cave_attention_battery" in written
    assert "automation_triggered automation.cave_send_a_notification_copy" in written
    assert "state_changed script.cave_notify" in written
    assert not [event for event in written if PUSHING in event]
    assert "cave_attention_check" not in written


async def test_the_heating_and_the_attention_sensors_keep_their_history(
    hass: HomeAssistant,
) -> None:
    """Only the pushing automation and the check event are left out, nothing a person reads."""
    bus = Bus(hass)
    kept = (
        "sensor.cave_attention_battery",
        "automation.cave_send_a_notification_copy",
        "automation.cave_show_reported_notifications_again_after_a_restart",
        "script.cave_notify",
        "climate.cave_living_room",
    )

    for entity_id in (PUSHING, *kept):
        hass.states.async_set(entity_id, "on")
    hass.bus.async_fire("automation_triggered", {ATTR_ENTITY_ID: PUSHING})
    hass.bus.async_fire("cave_attention_check")
    hass.bus.async_fire(
        "automation_triggered", {ATTR_ENTITY_ID: "automation.cave_send_a_notification_copy"}
    )
    hass.bus.async_fire("cave_notify_copy")
    await hass.async_block_till_done()

    assert bus.written == [
        *(f"state_changed {entity_id}" for entity_id in kept),
        "automation_triggered automation.cave_send_a_notification_copy",
        "cave_notify_copy",
    ]
    assert "cave_attention_check" in bus.fired, "the check was fired, and left out"


async def test_the_event_of_a_new_mail_is_not_recorded(hass: HomeAssistant) -> None:
    """``imap_content`` holds sender and subject, and a subject names what somebody ordered
    (concept section 19)."""
    bus = Bus(hass)

    hass.bus.async_fire("imap_content", {"sender": "shop@example.org", "subject": "Example"})
    await hass.async_block_till_done()

    assert "imap_content" in bus.fired
    assert bus.written == []


async def test_the_run_that_pushed_is_still_traced_an_hour_later(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Sixty quiet checks later the trace of the push is there, in both automations.

    Home Assistant keeps the last 5 runs of an automation by default; with a run every minute
    the push would be gone within five minutes.
    """
    async_mock_service(hass, "notify", "test_phone")
    await load_package(hass, freezer)
    await set_helper(hass, "cave_notify_service", "notify.test_phone")
    hass.states.async_set("sensor.hall_contact_battery", "12", BATTERY)
    await advance(hass, freezer, 1)

    await advance(hass, freezer, 60)

    pushing = await async_list_traces(hass, "automation", "automation.cave_notifications")
    triggers = [trace["trigger"] for trace in pushing]
    assert any("sensor.cave_attention_battery" in trigger for trigger in triggers), triggers
    assert len(pushing) > 60, "more than the default of five runs are kept"
    copies = await async_list_traces(hass, "automation", "automation.cave_notify_copy")
    assert len(copies) == 1
