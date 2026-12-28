"""The record of pull request 1 of work package 119: every kind of message of the six
integrations as it is today. A line of ``record/*.txt`` changes only for a mistake that the work
package names.

A kind is a message a sender builds with other options or words: its text, and whether it has
buttons, a tag, a recipient, the TV or the daily summary. Each is handed to the method that the
integration sends through.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.cave_batteries.forecast import LOW, MONTHS, WEEKS
from custom_components.cave_batteries.runtime import Battery
from custom_components.cave_batteries.schema import BatteryType
from custom_components.cave_bins import due
from custom_components.cave_cooling import logic as cooling_logic
from custom_components.cave_cooling.texts import say as cooling_say
from custom_components.cave_dwd.events import Message as Warning
from custom_components.cave_dwd.pollen_runtime import MESSAGE_ID
from custom_components.cave_heating.builtin_features import HOLIDAY_BUTTONS
from custom_components.cave_heating.summer import Notification
from custom_components.cave_heating.texts import say as heating_say
from custom_components.cave_laundry import logic as laundry_logic
from tests.cave_bins.calendars import CONFIG as BINS_CONFIG
from tests.cave_cooling.fakes import COOLING, Cooling
from tests.cave_dwd import rig as dwd_rig
from tests.cave_heating.fakes import FakeHome, config, room
from tests.cave_laundry.rig import T0, Rig, machine
from tests.cave_laundry.test_integration import FILE as LAUNDRY_FILE
from tests.cave_laundry.test_integration import Home as LaundryHome
from tests.telling.recording import Kind, add_package, record

ZONE = ZoneInfo("Europe/Berlin")
# A Monday noon, half a minute from the boundary the package's time pattern fires on.
NOW = datetime(2030, 7, 1, 12, 0, 30, tzinfo=ZONE)
MIN = 60.0


async def begin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(NOW)
    assert await async_setup_component(hass, "persistent_notification", {})


def runtime_of(hass: HomeAssistant, domain: str) -> Any:
    (entry,) = hass.config_entries.async_entries(domain)
    return entry.runtime_data


def write(hass: HomeAssistant, name: str, text: str) -> None:
    dwd_rig.Path(hass.config.path("cave", ".applied")).mkdir(parents=True, exist_ok=True)
    dwd_rig.Path(hass.config.path("cave", ".applied", name)).write_text(text, encoding="utf-8")


async def test_batteries(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await begin(hass, freezer)
    write(hass, "batteries.yaml", "version: 1\n")
    assert await async_setup_component(hass, "cave_batteries", {"cave_batteries": {}})
    await add_package(hass)
    runtime = runtime_of(hass, "cave_batteries")
    cell = BatteryType("CR2032", 2)
    typed = [
        Battery("sensor.a", "Hall motion", LOW, 8.0, of=cell, due=True),
        Battery("sensor.b", "Shed door", WEEKS, 30.0, weeks=1, of=cell, due=True),
        Battery("sensor.c", "Window", WEEKS, 30.0, weeks=3, due=True),
        Battery("sensor.d", "Remote", MONTHS, 30.0, due=True),
    ]

    def sends(batteries: list[Battery]) -> Kind:
        async def send(_recipients: tuple[str, ...]) -> None:
            await runtime._notify(batteries)

        name = "batteries soon with cells" if batteries[0].of else "batteries soon"
        return Kind(name, send)

    await record(hass, "batteries", [sends(typed), sends(typed[2:])])


async def test_bins(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await begin(hass, freezer)
    write(hass, "bins.yaml", BINS_CONFIG)
    assert await async_setup_component(hass, "cave_bins", {"cave_bins": {}})
    await add_package(hass)
    runtime = runtime_of(hass, "cave_bins")
    near, far = date(2030, 7, 2), date(2030, 7, 20)

    def sends(name: str, message: due.Message) -> Kind:
        async def send(_recipients: tuple[str, ...]) -> None:
            await runtime._notify(message)

        return Kind(name, send)

    def message(kind: str, **more: Any) -> due.Message:
        return due.Message(kind, due.Sent(), **more)

    await record(
        hass,
        "bins",
        [
            sends("collection", message(due.COLLECTION, names=("paper", "organic"))),
            sends("unknown entry tomorrow", message(due.UNKNOWN, days=(near,))),
            sends("unknown entries later", message(due.UNKNOWN, days=(far, far))),
            sends(
                "unknown entries, many",
                message(due.UNKNOWN, days=tuple(far + timedelta(days=n) for n in range(12))),
            ),
            sends("dates running out", message(due.RUNNING_OUT, last=far)),
            sends("last date", message(due.LAST_DAY, last=near)),
        ],
    )


async def test_laundry(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    home = LaundryHome(hass, freezer)
    cared = {
        **LAUNDRY_FILE,
        "machines": [
            {
                **LAUNDRY_FILE["machines"][0],
                "care": [{"id": "lint", "task": "Clean the lint screen.", "every_runs": 30}],
            },
            LAUNDRY_FILE["machines"][1],
        ],
    }
    await home.start(cared)
    await begin(hass, freezer)
    await add_package(hass)
    runtime = runtime_of(hass, "cave_laundry")
    base = runtime.config

    done = Rig(machine(remind_after=20 * MIN))
    done.power(T0, 200.0)
    done.power(T0 + 30 * MIN, 0.5)
    done.at(T0 + 5 * 3600)
    notes = [note for _, note in done.notifications()]
    stopped = Rig()
    stopped.power(T0, 200.0)
    stopped.power(T0 + 20 * MIN, None)
    stopped.power(T0 + 22 * MIN + 1, 200.0)
    stopped.power(T0 + 40 * MIN, 0.5)
    stopped.at(T0 + 50 * MIN)
    ((_, stop),) = stopped.notifications()
    hot = Rig(replace(machine(), max_power=2300.0))
    hot.power(T0, 2450.0)
    hot.at(T0 + 10 * MIN)
    ((_, overload),) = hot.notifications("washing_machine_overload")

    def set_recipients(recipients: tuple[str, ...]) -> None:
        runtime.config = replace(base, recipients=recipients)

    def sends(name: str, note: laundry_logic.Notify) -> Kind:
        async def send(recipients: tuple[str, ...]) -> None:
            set_recipients(recipients)
            runtime._carry_out([note])

        return Kind(name, send, True)

    async def removed(recipients: tuple[str, ...]) -> None:
        set_recipients(recipients)
        runtime._carry_out([notes[0]])
        await hass.async_block_till_done()
        runtime._carry_out([laundry_logic.Dismiss(notes[0].key)])

    async def care(recipients: tuple[str, ...]) -> None:
        set_recipients(recipients)
        key = "washing_machine", "lint"
        state = runtime._care.states[key]
        state.told = 30
        await runtime._care_tell(key, state.since, 30)

    async def care_done(recipients: tuple[str, ...]) -> None:
        await care(recipients)
        await hass.async_block_till_done()
        runtime.care_done("washing_machine", "lint")

    await record(
        hass,
        "laundry",
        [
            sends("done", notes[0]),
            sends("reminder", notes[1]),
            sends("stopped", stop),
            sends("overload", overload),
            Kind("done and taken back", removed, True),
            Kind("care", care, True),
            Kind("care and done", care_done, True),
        ],
    )


async def test_cooling(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(NOW)
    cooling = Cooling(hass, freezer)
    await cooling.async_setup()
    cared = {**COOLING["rooms"][0]}
    cared["care"] = [{"id": "filter", "task": "Clean the filter.", "every_hours": 10}]
    await cooling.async_start({**COOLING, "rooms": [cared]})
    await begin(hass, freezer)
    await add_package(hass)
    runtime = runtime_of(hass, "cave_cooling")
    values = {
        "name": "Schlafzimmer",
        "unit": "climate.unit",
        "since": "11:00",
        "until": "13:00",
        "why": cooling_say("why_unknown"),
        "sensor": "sensor.room",
        "state": cooling_say("sensor_unavailable"),
        "names": "climate.radiator",
        "commands": 3,
        "minutes": 5,
    }

    def sends(name: str, key: str, text: str) -> Kind:
        async def send(_recipients: tuple[str, ...]) -> None:
            note = cooling_logic.Notify(key, cooling_say(text, **values))
            runtime._carry_out("bedroom", [note])

        return Kind(name, send)

    async def removed(_recipients: tuple[str, ...]) -> None:
        note = cooling_logic.Notify("sensor", cooling_say("sensor", **values))
        runtime._carry_out("bedroom", [note])
        await hass.async_block_till_done()
        runtime._carry_out("bedroom", [cooling_logic.Dismiss("sensor")])

    async def care(_recipients: tuple[str, ...]) -> None:
        key = "bedroom", "filter"
        state = runtime._care.states[key]
        state.told = 10
        await runtime._care_tell(key, state.since, 10)

    async def care_done(_recipients: tuple[str, ...]) -> None:
        await care(())
        await hass.async_block_till_done()
        runtime.care_done("bedroom", "filter")

    keys = [
        ("unreachable", "unreachable"),
        ("unreachable", "reachable"),
        ("stopped", "stopped"),
        ("hand_cooling", "hand_cooling"),
        ("unresponsive", "unresponsive"),
        ("thermostats", "thermostats"),
        ("heating", "heating"),
        ("sensor", "sensor"),
    ]
    await record(
        hass,
        "cooling",
        [
            *(sends(text, key, text) for key, text in keys),
            Kind("sensor and taken back", removed),
            Kind("care", care),
            Kind("care and done", care_done),
        ],
    )


async def test_weather_warnings(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    with dwd_rig.service() as service:
        home = dwd_rig.Home(hass, freezer, service)
        pollen = "version: 1\npollen:\n  region: 11\n  kinds: [hazel]\n  message: true\n"
        await home.start(NOW, pollen, stub=False)
        await begin(hass, freezer)
        await add_package(hass)
        await hass.async_block_till_done(wait_background_tasks=True)
        runtime = home.entry.runtime_data
        base = runtime.config
        rooms = [{"name": "Bad", "source": "contact"}, {"name": "Flur", "source": "guess"}]
        hass.states.async_set("sensor.cave_open_windows", "2", {"rooms": rooms})
        start, end = dt_util.utcnow() + timedelta(hours=1), dt_util.utcnow() + timedelta(hours=6)

        def set_recipients(recipients: tuple[str, ...]) -> None:
            runtime.config = replace(base, recipients=recipients)

        def sends(name: str, message: Warning) -> Kind:
            async def send(recipients: tuple[str, ...]) -> None:
                set_recipients(recipients)
                await runtime.async_tell(message, message.tag, "title")

            return Kind(name, send, True)

        async def removed(recipients: tuple[str, ...]) -> None:
            set_recipients(recipients)
            message = Warning("storm", 2, start, end)
            await runtime.async_tell(message, message.tag, "title")
            await hass.async_block_till_done()
            await runtime.async_clear(message.tag)

        async def pollen_message(recipients: tuple[str, ...]) -> None:
            set_recipients(recipients)
            await runtime.pollen.async_tell(3.0, MESSAGE_ID, "pollen_title")

        async def pollen_removed(recipients: tuple[str, ...]) -> None:
            await pollen_message(recipients)
            await hass.async_block_till_done()
            await runtime.async_clear(MESSAGE_ID)

        def test_action(kind: str, level: int) -> Kind:
            async def send(recipients: tuple[str, ...]) -> None:
                set_recipients(recipients)
                data = {"kind": kind, "level": level}
                await hass.services.async_call("cave_dwd", "test", data, blocking=True)

            return Kind(f"test action {kind} level {level}", send, True)

        await record(
            hass,
            "weather_warnings",
            [
                sends("warning of level 2", Warning("storm", 2, start, end)),
                sends("warning of level 3", Warning("thunderstorm", 3, start, end)),
                sends("advance information", Warning("frost", None, start, end)),
                sends(
                    "level from later",
                    Warning("rain", 4, start, end, from_level=start + timedelta(hours=1)),
                ),
                Kind("warning and taken back", removed, True),
                Kind("pollen in the morning", pollen_message, True),
                Kind("pollen and taken back", pollen_removed, True),
                test_action("storm", 3),
                test_action("pollen", 2),
            ],
        )


async def test_heating(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await begin(hass, freezer)
    home = FakeHome(hass)
    await home.async_setup()
    await home.start(config(room("bedroom", "climate.bedroom")))
    await add_package(hass)
    runtime = home.runtime()
    title, text = heating_say("window_title"), heating_say("clock_step")
    stranger = "A new phone (Guest-Phone) is on the Wi-Fi."
    escaped = "A new phone (Guest\\-Phone) is on the Wi\\-Fi."
    buttons = [{"action": "CAVE_TEST", "title": "A button"}]
    with_uri = [*buttons, {"action": "URI", "title": "Open", "uri": "/cave-heating/maintenance"}]

    def sends(name: str, key: str, takes_recipients: bool = False, **more: Any) -> Kind:
        async def send(recipients: tuple[str, ...]) -> None:
            note = Notification(key, title, more.get("text", text))
            options = {k: v for k, v in more.items() if k != "text"}
            for service in recipients or (None,):
                named = {} if service is None else {"notify_service": service}
                runtime.notify(note, **options, **named)

        return Kind(name, send, takes_recipients)

    def removes(name: str, key: str, how: str, takes_recipients: bool = False) -> Kind:
        async def send(recipients: tuple[str, ...]) -> None:
            runtime.notify(Notification(key, title, text), tag=True)
            await hass.async_block_till_done()
            if how == "dismiss":
                runtime.dismiss(key)
            else:
                runtime.clear_hint(key, recipients)

        return Kind(name, send, takes_recipients)

    await record(
        hass,
        "heating",
        [
            sends("plain", "clock"),
            sends("buttons", "holiday", actions=HOLIDAY_BUTTONS),
            sends("for the summary", "weekly_summary", later=True),
            sends(
                "window shown again, UI only", "window_bath", copy=False, actions=buttons, tag=True
            ),
            sends("window reminder for the TV", "window_bath", actions=buttons, tag=True, tv=True),
            sends("TV asked for a UI only message", "window_hall", copy=False, tv=True),
            sends("mould with a link", "mould_bath", actions=with_uri),
            sends("to each recipient", "radiator", True, actions=with_uri, tag=True, later=True),
            sends(
                "stored message with a stranger's text",
                "guest",
                True,
                actions=with_uri,
                tag=True,
                later=True,
                text=stranger,
                ui_message=escaped,
            ),
            removes("taken back from the UI", "summer_hint", "dismiss"),
            removes("taken back from UI and phones", "summer_hint", "clear", True),
        ],
    )
