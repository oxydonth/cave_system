"""cave_laundry in Home Assistant, with stand-in entities for the plugs: the entities, a run to its
notification and its button, a home without the file, restarts, reloads, units, and that nothing
is switched (concept section 17)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.components import persistent_notification as pn
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Context, Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockUser, async_fire_time_changed, async_mock_service

from custom_components.cave_laundry.const import DOMAIN

POWER = "sensor.waschmaschine_power"
ENERGY = "sensor.waschmaschine_energy"
SWITCH = "switch.waschmaschine"
DRYER_POWER = "sensor.trockner_power"
SENSOR = "sensor.cave_laundry_washing_machine"
BUTTON = "button.cave_laundry_washing_machine_emptied"
PROBLEM = "binary_sensor.cave_laundry_washing_machine_problem"
DRYER = "sensor.cave_laundry_dryer"
# An invented moment to start from.
START = "2026-03-02 09:00:00+00:00"

FILE: dict[str, Any] = {
    "version": 1,
    "machines": [
        {
            "id": "washing_machine",
            "name": "Waschmaschine",
            "power": POWER,
            "energy": ENERGY,
            "switch": SWITCH,
            "max_power": 2300,
        },
        {"id": "dryer", "name": "Trockner", "power": DRYER_POWER, "max_power": 3680},
    ],
}


def write_applied(hass: HomeAssistant, content: dict[str, Any] | str | None) -> None:
    path = Path(hass.config.path("cave", ".applied", "laundry.yaml"))
    if content is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    text = content if isinstance(content, str) else yaml.safe_dump(content)
    path.write_text(text, encoding="utf-8")


class Home:
    """Home Assistant with stand-ins for the plugs' entities, and time."""

    def __init__(self, hass: HomeAssistant, freezer: Any) -> None:
        self.hass = hass
        self.freezer = freezer
        self.calls: list[ServiceCall] = []

    async def start(self, content: dict[str, Any] | str | None = FILE) -> None:
        hass = self.hass
        self.freezer.move_to(START)
        write_applied(hass, content)
        registry = er.async_get(hass)
        registry.async_get_or_create(
            "switch", "fritzbox", "washer-switch", suggested_object_id="waschmaschine"
        )
        self.set_power(0.5)
        hass.states.async_set(ENERGY, "12.0", {"unit_of_measurement": "kWh"})
        hass.states.async_set(SWITCH, "on")
        hass.states.async_set(DRYER_POWER, "0.5", {"unit_of_measurement": "W"})
        assert await async_setup_component(hass, "persistent_notification", {})
        assert await async_setup_component(hass, DOMAIN, {DOMAIN: {}})
        await hass.async_block_till_done()

    def set_power(self, watts: float | str, unit: str = "W", entity: str = POWER) -> None:
        self.hass.states.async_set(entity, str(watts), {"unit_of_measurement": unit})

    async def tick(self, seconds: float) -> None:
        self.freezer.tick(timedelta(seconds=seconds))
        async_fire_time_changed(self.hass)
        await self.hass.async_block_till_done()

    async def power(self, watts: float | str, then: float = 0.0, **kwargs: Any) -> None:
        self.set_power(watts, **kwargs)
        await self.hass.async_block_till_done()
        if then:
            await self.tick(then)

    def state(self, entity: str) -> str | None:
        found = self.hass.states.get(entity)
        return None if found is None else found.state

    def attribute(self, entity: str, name: str) -> Any:
        found = self.hass.states.get(entity)
        return None if found is None else found.attributes.get(name)

    def notifications(self) -> dict[str, Any]:
        return dict(pn._async_get_or_create_notifications(self.hass))

    def entry(self) -> Any:
        (entry,) = self.hass.config_entries.async_entries(DOMAIN)
        return entry

    async def run_to_done(self) -> None:
        """Ten minutes at 200 W and more, then standby: done 10 minutes later."""
        await self.power(200.0, then=60)
        assert self.state(SENSOR) == "running"
        await self.tick(30 * 60)
        self.hass.states.async_set(ENERGY, "12.9", {"unit_of_measurement": "kWh"})
        await self.power(0.5, then=10 * 60)


@pytest.fixture
async def home(hass: HomeAssistant, freezer: Any) -> Home:
    rig = Home(hass, freezer)

    @callback
    def record(event: Event[Any]) -> None:
        rig.calls.append(
            ServiceCall(
                hass, event.data["domain"], event.data["service"], event.data["service_data"]
            )
        )

    hass.bus.async_listen(EVENT_CALL_SERVICE, record)
    return rig


async def test_a_home_without_the_file_has_nothing_of_the_laundry(
    hass: HomeAssistant, home: Home
) -> None:
    await home.start(None)
    assert home.entry().state is ConfigEntryState.LOADED
    assert hass.states.async_entity_ids(("sensor", "button", "binary_sensor")) == [
        POWER,
        ENERGY,
        DRYER_POWER,
    ]
    assert er.async_entries_for_config_entry(er.async_get(hass), home.entry().entry_id) == []
    assert dr.async_entries_for_config_entry(dr.async_get(hass), home.entry().entry_id) == []
    await home.power(2000.0, then=3600)
    await home.power(0.5, then=3600)
    assert home.notifications() == {}
    assert ir.async_get(hass).async_get_issue(DOMAIN, "applied_file_invalid") is None
    assert er.async_get(hass).async_get(SWITCH).hidden_by is None
    assert [call.domain for call in home.calls] == []


async def test_the_entities_of_each_machine(hass: HomeAssistant, home: Home) -> None:
    await home.start()
    assert home.state(SENSOR) == "idle"
    assert home.state(DRYER) == "idle"
    assert home.state(BUTTON) == "unknown"
    assert home.state(PROBLEM) == "off"
    assert home.attribute(SENSOR, "options") == ["idle", "running", "done", "stopped"]
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), home.entry().entry_id)
    assert sorted(device.name for device in devices) == ["Trockner", "Waschmaschine"]
    # The plug's switch leaves Home Assistant's own dashboards (L1, work package 46).
    assert er.async_get(hass).async_get(SWITCH).hidden_by is er.RegistryEntryHider.INTEGRATION


async def test_a_run_is_told_once_with_its_button_and_emptied_on_the_dashboard(
    hass: HomeAssistant, home: Home
) -> None:
    sent = async_mock_service(hass, "script", "cave_notify")
    await home.start()
    await home.run_to_done()
    assert home.state(SENSOR) == "done"
    assert home.attribute(SENSOR, "duration") == 31
    assert home.attribute(SENSOR, "energy") == 0.9
    (call,) = sent
    ended = int(dt_util.utcnow().timestamp())
    assert call.data == {
        "title": "Laundry",
        "message": "Waschmaschine is done: 31 min, 0.9 kWh.",
        "notification_id": "cave_laundry_washing_machine",
        "actions": [
            {"action": f"CAVE_LAUNDRY_EMPTIED:washing_machine|{ended}", "title": "Emptied"}
        ],
        "tv": True,
    }
    pn.async_create(hass, call.data["message"], notification_id=call.data["notification_id"])
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await hass.async_block_till_done()
    assert home.state(SENSOR) == "idle"
    assert home.notifications() == {}
    await home.tick(13 * 3600)
    assert len(sent) == 1


async def test_without_the_script_the_notification_shows_in_the_ui_and_the_phone_empties_it(
    hass: HomeAssistant, home: Home
) -> None:
    await home.start()
    await home.run_to_done()
    notes = home.notifications()
    assert list(notes) == ["cave_laundry_washing_machine"]
    assert notes["cave_laundry_washing_machine"]["message"] == (
        "Waschmaschine is done: 31 min, 0.9 kWh."
    )
    ended = int(dt_util.utcnow().timestamp())
    hass.bus.async_fire(
        "mobile_app_notification_action", {"action": f"CAVE_LAUNDRY_EMPTIED:dryer|{ended}"}
    )
    await hass.async_block_till_done()
    assert home.state(SENSOR) == "done"
    hass.bus.async_fire(
        "mobile_app_notification_action",
        {"action": f"CAVE_LAUNDRY_EMPTIED:washing_machine|{ended}"},
    )
    await hass.async_block_till_done()
    assert home.state(SENSOR) == "idle"
    assert home.notifications() == {}


async def test_a_restart_during_a_run_keeps_its_start_and_its_energy(
    hass: HomeAssistant, home: Home
) -> None:
    await home.start()
    await home.power(2000.0, then=60)
    started = home.attribute(SENSOR, "started")
    await home.tick(20 * 60)
    entry = home.entry()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    await home.tick(5 * 60)  # Home Assistant is down
    hass.states.async_set(ENERGY, "12.6", {"unit_of_measurement": "kWh"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert home.state(SENSOR) == "running"
    assert home.attribute(SENSOR, "started") == started
    await home.power(0.5, then=10 * 60)
    assert home.state(SENSOR) == "done"
    assert home.attribute(SENSOR, "duration") == 26
    assert home.attribute(SENSOR, "energy") == 0.6


async def test_a_plug_switched_off_or_lost_during_a_run_ends_it_as_stopped(
    hass: HomeAssistant, home: Home
) -> None:
    await home.start()
    await home.power(200.0, then=20 * 60)
    hass.states.async_set(SWITCH, "off")
    await home.power(0.0, then=10 * 60)
    assert home.state(SENSOR) == "stopped"
    assert home.attribute(SENSOR, "reason") == "switched_off"
    assert (
        "its plug was switched off"
        in home.notifications()["cave_laundry_washing_machine"]["message"]
    )
    hass.states.async_set(SWITCH, "on")
    await home.power(200.0, then=15 * 60)
    assert home.state(SENSOR) == "running"
    assert home.notifications() == {}
    await home.power("unavailable", then=180)
    assert home.state(SENSOR) == "running"
    await home.power(0.4, then=10 * 60)
    assert home.state(SENSOR) == "stopped"
    assert home.attribute(SENSOR, "reason") == "unreachable"


async def test_units_are_read_in_watts_and_kilowatt_hours(hass: HomeAssistant, home: Home) -> None:
    await home.start()
    hass.states.async_set(ENERGY, "12000", {"unit_of_measurement": "Wh"})
    await home.power(0.2, unit="kW", then=60)
    assert home.attribute(SENSOR, "power") == 200.0
    assert home.state(SENSOR) == "running"
    await home.tick(20 * 60)
    hass.states.async_set(ENERGY, "12450", {"unit_of_measurement": "Wh"})
    await home.power(0.0004, unit="kW", then=10 * 60)
    assert home.state(SENSOR) == "done"
    assert home.attribute(SENSOR, "energy") == 0.45


async def test_an_overloaded_plug_raises_the_problem_once(hass: HomeAssistant, home: Home) -> None:
    await home.start()
    await home.power(2500.0, then=4 * 60)
    assert home.state(PROBLEM) == "on"
    (message,) = home.attribute(PROBLEM, "messages")
    assert "carries more than its limit of 2300 W (2500 W)" in message
    assert "cave_laundry_washing_machine_overload" in home.notifications()
    await home.power(1800.0, then=4 * 60)
    assert home.state(PROBLEM) == "off"


async def test_an_invalid_file_raises_its_repair_notice_and_has_no_entity(
    hass: HomeAssistant, home: Home
) -> None:
    await home.start({"version": 1, "machines": [{"id": "dryer"}]})
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "applied_file_invalid")
    assert issue is not None
    assert 'Field "machines[0].name"' in issue.translation_placeholders["errors"]
    assert home.state(DRYER) is None
    assert home.entry().state is ConfigEntryState.LOADED


async def test_removing_the_file_removes_every_entity_and_shows_the_switch_again(
    hass: HomeAssistant, home: Home
) -> None:
    await home.start()
    write_applied(hass, None)
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await hass.async_block_till_done()
    assert home.state(SENSOR) is None
    assert er.async_entries_for_config_entry(er.async_get(hass), home.entry().entry_id) == []
    assert dr.async_entries_for_config_entry(dr.async_get(hass), home.entry().entry_id) == []
    assert er.async_get(hass).async_get(SWITCH).hidden_by is None


async def test_reload_keeps_a_run_and_refuses_an_invalid_file(
    hass: HomeAssistant, home: Home
) -> None:
    await home.start()
    await home.power(200.0, then=60)
    started = home.attribute(SENSOR, "started")
    await hass.services.async_call(DOMAIN, "reload", blocking=True)  # the same file
    changed = {**FILE, "machines": [{**FILE["machines"][0], "remind_after": "01:00:00"}]}
    write_applied(hass, changed)
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await hass.async_block_till_done()
    assert home.state(SENSOR) == "running"
    assert home.attribute(SENSOR, "started") == started
    assert home.state(DRYER) is None
    write_applied(hass, "version: 1\nmachines: nothing\n")
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "reload", blocking=True)
    assert home.state(SENSOR) == "running"


async def test_nothing_ever_switches_a_plug(hass: HomeAssistant, home: Home) -> None:
    """Rule L1, through every kind of run: the integration calls only the notification's
    services, never one of a switch, a plug's integration or Home Assistant's turn_on/off."""
    await home.start()
    await home.run_to_done()
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await home.power(2500.0, then=5 * 60)
    hass.states.async_set(SWITCH, "off")
    await home.power(0.0, then=15 * 60)
    await home.power("unknown", then=600)
    hass.states.async_set(SWITCH, "unavailable")
    await home.power(200.0, then=3600)
    await home.tick(13 * 3600)
    services = {(call.domain, call.service) for call in home.calls}
    assert services <= {
        ("persistent_notification", "create"),
        ("persistent_notification", "dismiss"),
        ("button", "press"),
    }, services
    assert ("persistent_notification", "create") in services


async def test_the_cards_text_says_state_since_when_minutes_and_energy(
    hass: HomeAssistant, home: Home
) -> None:
    """The laundry card's text (tools/render_dashboard.py) rendered by Home Assistant itself."""
    from homeassistant.helpers.template import Template

    from tools.render_dashboard import Laundry, LaundryMachine, laundry_template

    await home.start()
    await home.run_to_done()
    text = laundry_template(
        Laundry(
            (
                LaundryMachine("washing_machine", "Waschmaschine", "washing_machine"),
                LaundryMachine("dryer", "Trockner", "dryer"),
                LaundryMachine("gone", "Keller", "dryer"),
            )
        )
    )
    since = dt_util.as_local(dt_util.utcnow()).strftime("%H:%M")
    rendered = Template(text, hass).async_render(parse_result=False)
    assert rendered.splitlines() == [
        f"- **Waschmaschine**: done since {since} (31 min, 0.9 kWh)",
        "- **Trockner**: idle",  # idle from the start: since when is not known
        "- **Keller**: not loaded",
    ]


async def test_units_are_read_from_milliwatts_and_megawatt_hours(
    hass: HomeAssistant, home: Home
) -> None:
    """Concept 17.4 names W, kW and mW for the power, kWh, Wh and MWh for the counter."""
    await home.start()
    hass.states.async_set(ENERGY, "0.0120", {"unit_of_measurement": "MWh"})
    await home.power(200000, unit="mW", then=60)
    assert home.attribute(SENSOR, "power") == 200.0
    assert home.state(SENSOR) == "running"
    await home.tick(20 * 60)
    hass.states.async_set(ENERGY, "0.01245", {"unit_of_measurement": "MWh"})
    await home.power(400, unit="mW", then=10 * 60)
    assert home.attribute(SENSOR, "power") == 0.4
    assert home.state(SENSOR) == "done"
    assert home.attribute(SENSOR, "energy") == 0.45


# --- who may call the reload service (concept section 10) --------------------------------------


@pytest.fixture
async def partner(hass: HomeAssistant, local_auth: Any) -> MockUser:
    """A user who is not an administrator, as the owner's partner."""
    group = await hass.auth.async_get_group(GROUP_ID_USER)
    return MockUser(groups=[group]).add_to_hass(hass)


async def test_reload_is_refused_to_a_non_admin(
    hass: HomeAssistant,
    home: Home,
    hass_read_only_user: MockUser,
    partner: MockUser,
) -> None:
    """``reload`` changes the applied configuration, so it needs an administrator. This fails if
    the admin gate is removed: a non-admin then reloads instead of being refused."""
    await home.start()
    for user in (hass_read_only_user, partner):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN, "reload", blocking=True, context=Context(user_id=user.id)
            )


async def test_reload_is_allowed_to_an_admin(
    hass: HomeAssistant, home: Home, hass_admin_user: MockUser
) -> None:
    await home.start()
    await hass.services.async_call(
        DOMAIN, "reload", blocking=True, context=Context(user_id=hass_admin_user.id)
    )


async def test_a_context_less_reload_still_works(hass: HomeAssistant, home: Home) -> None:
    """A call with no user (``cave apply`` with the script token, or an internal call) is
    allowed, as Home Assistant allows for its own admin services."""
    await home.start()
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
