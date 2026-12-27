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
from tests.packages.history import CONFIGURATION, recorder_section

BATTERY = {"device_class": "battery", "unit_of_measurement": "%", "friendly_name": "Hall contact"}
PUSHING = "automation.cave_notify_about_what_needs_attention"


def configured(
    section: dict[str, Any] | None = None,
) -> tuple[Callable[[str], bool] | None, set[str]]:
    """The recorder's entity filter and excluded event types as configuration.yaml (or
    ``section``) sets them, derived as the recorder's own set-up does
    (``recorder.async_setup``)."""
    conf = recorder.CONFIG_SCHEMA({"recorder": section or recorder_section()})["recorder"]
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

    def __init__(
        self, hass: HomeAssistant, section: dict[str, Any] | None = None, *, keep: bool = True
    ) -> None:
        """Of ``section`` instead of configuration.yaml's; without ``keep`` only the number of
        rows is counted, in ``count``."""
        self.fired: list[str] = []
        self.written: list[str] = []
        self.count = 0
        self._keep = keep
        if keep:
            hass.bus.async_listen(MATCH_ALL, self._listen)
        entity_filter, excluded = configured(section)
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
        self.count += 1
        if self._keep:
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


# Work package 78, V4: what stays recorded, with the IDs an English and a German home gives it.
KEPT = (
    "person.max",
    "binary_sensor.cave_home_occupied",
    "climate.cave_living_room",
    "sensor.cave_living_room_temperature",
    "sensor.cave_living_room_reason",
    "sensor.cave_living_room_link_losses",
    "sensor.cave_living_room_mould_risk",
    "sensor.cave_living_room_heat_call_time",
    "sensor.cave_living_room_window_open_time",
    "sensor.cave_outdoor_temperature",
    "climate.wohnzimmer_heizung",
    "sensor.living_room_temperature",
    "sensor.living_room_humidity",
    "sensor.wohnzimmer_temperatur",
    "sensor.wohnzimmer_luftfeuchtigkeit",
    "sensor.outdoor_temperature",
    "sensor.aussentemperatur",
    "binary_sensor.living_room_window",
    "binary_sensor.wohnzimmer_fenster",
    "sensor.washer_energy",
    "sensor.waschmaschine_energie",
    "sensor.washer_power",
    "sensor.waschmaschine_leistung",
    "sensor.hall_contact_battery",
    "sensor.cave_laundry_washer",
    "switch.wohnzimmer_lamp",
    "light.wohnzimmer_lamp",
    "cover.cave_garage",
    # Not radio quality, whatever it sounds like.
    "sensor.cave_attention_unavailable",
)
# V3: what is not.
LEFT_OUT = (
    "media_player.living_room_tv",
    "remote.living_room_tv",
    "notify.living_room_tv",
    "notify.mobile_app_phone",
    "input_text.cave_tv_parcels",
    "automation.cave_tv_shows_today_s_parcels",
    "automation.cave_tv_music_when_coming_home",
    "automation.cave_tv_film_lamp",
    "input_button.cave_tv_on",
    "automation.cave_tv_on",
    "device_tracker.max_phone",
    "device_tracker.wohnzimmer_lampe",
    "sensor.thermometer_last_seen",
    "sensor.thermometer_signal_strength",
    "sensor.thermometer_signalstarke",
    "sensor.thermometer_rssi",
    "sensor.thermometer_linkquality",
    "sensor.thermometer_bluetooth_signal",
    "sensor.plug_wi_fi_signal",
    "sensor.plug_wlan_signal",
    "sensor.fritz_box_download_throughput",
    "sensor.fritz_box_upload_throughput",
    "sensor.fritz_box_link_download_throughput",
    "sensor.fritz_box_max_connection_upload_throughput",
    "sensor.fritz_box_download_durchsatz",
    "sensor.fritz_box_link_upload_durchsatz",
    "sensor.fritz_box_maximaler_download_durchsatz_der_verbindung",
)
GOLDEN = sorted(Path(__file__).parents[1].glob("tools/golden*/**/*.yaml"))


async def test_what_is_read_later_is_recorded_and_nothing_of_what_is_left_out(
    hass: HomeAssistant,
) -> None:
    bus = Bus(hass)

    for entity_id in (*KEPT, *LEFT_OUT):
        hass.states.async_set(entity_id, "on")
    await hass.async_block_till_done()

    assert bus.written == [f"state_changed {entity_id}" for entity_id in KEPT]


def _graphed(node: object) -> set[str]:
    """The entities whose history a dashboard's cards read; not the costs' own statistics
    (``cave_costs:...``), which the recorder's filter does not reach."""
    found: set[str] = set()
    if isinstance(node, dict):
        if node.get("type") == "map" and node.get("hours_to_show"):
            # The card has one trail setting for all its entities: beside a person, whose trail
            # it is there for, a device_tracker just has none. A zone does not move.
            ids = {entity_id for entity_id in node["entities"] if not entity_id.startswith("zone.")}
            if any(entity_id.startswith("person.") for entity_id in ids):
                ids = {e for e in ids if not e.startswith("device_tracker.")}
            found |= ids
        elif node.get("type") in ("history-graph", "statistics-graph", "statistic"):
            listed = node.get("entities") or [node.get("entity")]
            ids = [item if isinstance(item, str) else item["entity"] for item in listed]
            found |= {entity_id for entity_id in ids if ":" not in entity_id}
        for value in node.values():
            found |= _graphed(value)
    elif isinstance(node, list):
        for value in node:
            found |= _graphed(value)
    return found


def test_every_graph_of_the_golden_dashboards_shows_something_recorded() -> None:
    entity_filter, _ = configured()
    assert entity_filter is not None
    graphed = set()
    for path in GOLDEN:
        graphed |= _graphed(yaml.safe_load(path.read_text(encoding="utf-8")))

    assert len(graphed) > 30, "the graphs were found"
    assert [entity_id for entity_id in sorted(graphed) if not entity_filter(entity_id)] == []


def test_the_package_removes_the_rows_of_exactly_what_the_recorder_leaves_out() -> None:
    """The automation's second call of packages/cave_history.yaml and configuration.yaml."""
    package = yaml.safe_load(
        (CONFIGURATION.parent / "packages" / "cave_history.yaml").read_text(encoding="utf-8")
    )
    (automation,) = package["automation cave_history"]
    removal = automation["actions"][1]["data"]
    exclude = recorder_section()["exclude"]

    assert removal["keep_days"] == 0
    assert removal["domains"] == exclude["domains"]
    assert removal["entity_globs"] == exclude["entity_globs"]
    # Of the entities left out by name, one is the notifications' own, which predates the
    # package and whose rows are long gone; the TV's helper is removed with the domains.
    tv = [
        "input_text.cave_tv_parcels",
        "automation.cave_tv_shows_today_s_parcels",
        "automation.cave_tv_music_when_coming_home",
        "automation.cave_tv_film_lamp",
        "input_button.cave_tv_on",
        "automation.cave_tv_on",
    ]
    assert exclude["entities"] == [PUSHING, *tv]
    assert removal["entity_id"] == tv


async def test_the_shopping_list_and_the_calendars_leave_no_state(hass: HomeAssistant) -> None:
    """Rules X5 and X12: a list's state is the number of its entries and a calendar's attributes
    name the appointment, so neither is written. The action that added an entry is."""
    bus = Bus(hass)
    for number in range(10):
        hass.states.async_set("todo.shopping_list", str(number), {"friendly_name": "Zz"})
        hass.states.async_set("calendar.home", "off", {"message": f"Zz appointment {number}"})
        hass.bus.async_fire("call_service", {"domain": "todo", "service": "add_item"})
    hass.states.async_set("sensor.hall_temperature", "20")
    # The older "Shopping list" integration's event, with the entry's text.
    hass.bus.async_fire("shopping_list_updated", {"action": "add", "item": {"name": "Zz"}})
    await hass.async_block_till_done()

    assert "shopping_list_updated" in str(bus.fired)
    assert "shopping_list_updated" not in str(bus.written)
    written = [event for event in bus.written if "todo." in event or "calendar." in event]

    assert written == []
    assert bus.written.count("call_service") == 10
    assert "state_changed sensor.hall_temperature" in bus.written
