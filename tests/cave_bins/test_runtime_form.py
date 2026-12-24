"""The city's form in Home Assistant: the dates in the store, the tries, the messages and the
search for the address (work package 81, step 2)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import issue_registry as ir

from custom_components.cave_bins import renewal, runtime
from custom_components.cave_bins.dates import dumps

from . import city
from .calendars import ADDRESS_PARTS, calendar, event, plain
from .test_integration import CONFIG, EVE, STORE, Home, at

Serve = Callable[[city.City], city.City]
Dates = dict[str, tuple[date, ...]]
# The town's name is also in the name of the server: a leaked url would hold it.
PARTS = (*ADDRESS_PARTS, "quellbrunn", "WasteManagement")


def day(offset: int) -> date:
    return EVE + timedelta(days=offset)


def cal(paper: tuple[int, ...] = (30, 200), *extra: list[str], **bins: tuple[int, ...]) -> bytes:
    days = {"organic": (20, 190), "residual": (25, 195)} | bins
    events = [event(day(o), "Paper") for o in paper]
    events += [event(day(o), "Organic bin") for o in days["organic"]]
    events += [event(day(o), "Residual waste") for o in days["residual"]]
    return calendar(*events, *extra)


def held(**dates: tuple[int, ...]) -> Dates:
    return {name: tuple(day(o) for o in offsets) for name, offsets in dates.items()}


def dates_file(mark: str, dates: Dates | None = None) -> str:
    return json.dumps(json.loads(dumps(dates or {})) | {"mark": mark})


class Town(Home):
    """A home with the city's form on this machine."""

    def __init__(
        self,
        hass: HomeAssistant,
        freezer: FrozenDateTimeFactory,
        town: city.City,
        hass_storage: dict[str, Any],
    ) -> None:
        super().__init__(hass, freezer)
        self.town = town
        self.storage = hass_storage

    def config(self, street: str = city.STREET, extra: str = "", url: str | None = None) -> str:
        return (
            CONFIG
            + extra
            + f"form:\n  kind: athos\n  url: {url or self.town.url}\n"
            + f"  street: {street}\n  house_number: {city.HOUSE}\n"
        )

    async def begin(
        self,
        now=None,
        mark: str | None = "mark-1",
        dates: Dates | None = None,
        config: str | None = None,
    ) -> None:
        await self.hass.config.async_set_time_zone("Europe/Berlin")
        await self.start(
            now or at(EVE, 10),
            dates=dates if mark is None else None,
            config=config or self.config(),
        )
        if mark is not None:
            self.write("bins-dates.json", dates_file(mark, dates))
            await self.reload()
        await self.done()

    async def done(self) -> None:
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def change(self, mark: str, config: str | None = None, dates: Dates | None = None):
        """What ``./cave apply`` does."""
        if config is not None:
            self.write("bins.yaml", config)
        self.write("bins-dates.json", dates_file(mark, dates))
        await self.reload()
        await self.done()

    async def to(self, moment) -> None:
        await super().to(moment)
        await self.done()

    async def restart(self) -> None:
        await super().restart()
        await self.done()

    @property
    def store(self) -> dict[str, Any]:
        return self.storage[STORE]["data"]

    @property
    def stored(self) -> renewal.State:
        return renewal.from_data(self.store["form"])

    @property
    def tries(self) -> int:
        return self.town.steps().count("first")


@pytest.fixture
def town(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    serve: Serve,
    authority: city.Authority,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> Town:
    monkeypatch.setattr(runtime, "client_context", authority.trusted)
    monkeypatch.setattr(renewal, "minute_of_day", lambda: 11 * 60)
    monkeypatch.setattr(renewal, "month_wait", lambda: 30)
    return Town(hass, freezer, serve(city.City(cal())), hass_storage)


async def test_a_new_mark_asks_at_once_and_the_dates_are_kept_in_the_store(town: Town) -> None:
    await town.begin()
    assert town.tries == 1
    assert town.state == day(20).isoformat()
    assert town.attributes | {"bins": None} == town.attributes | {
        "bins": None,
        "fetched": EVE.isoformat(),
        "problem": None,
        "unknown_entries": 0,
        "last_date": day(200).isoformat(),
    }
    assert town.stored.mark == "mark-1"
    assert town.stored.dates["paper"] == (day(30), day(200))
    # Neither a restart nor a reload asks again, and the file holds no dates of its own.
    await town.restart()
    await town.reload()
    await town.done()
    assert town.tries == 1
    assert town.state == day(20).isoformat()


async def test_a_changed_time_asks_nothing_and_a_changed_street_once(town: Town) -> None:
    await town.begin()
    await town.change("mark-1", town.config(extra='time: "18:00"\n'))
    assert town.tries == 1
    await town.change("mark-2", town.config(street="Zeisigweg", extra='time: "18:00"\n'))
    assert town.tries == 2
    await town.restart()
    assert town.tries == 2
    # Taken out and put back while Home Assistant was down: the file has a new mark.
    town.write("bins.yaml", None)
    await town.restart()
    town.write("bins.yaml", town.config())
    town.write("bins-dates.json", dates_file("mark-3"))
    await town.restart()
    assert town.tries == 3


async def test_at_most_three_tries_a_day_for_new_marks(town: Town) -> None:
    await town.begin()
    for number in range(2, 7):
        await town.change(f"mark-{number}", town.config(extra=f"  - x{number}\n"))
    assert town.tries == 3


async def test_two_addresses_with_one_calendar_give_the_same_store_but_for_the_mark(
    town: Town,
) -> None:
    await town.begin()
    first = town.store["form"]
    town.storage.pop(STORE)
    entry = town.hass.config_entries.async_entries("cave_bins")[0]
    assert await town.hass.config_entries.async_unload(entry.entry_id)
    town.write("bins.yaml", town.config(street="Zeisigweg"))
    town.write("bins-dates.json", dates_file("mark-2"))
    assert await town.hass.config_entries.async_setup(entry.entry_id)
    await town.done()
    assert town.tries == 2
    assert town.store["form"] | {"mark": "mark-1"} == first


async def test_the_next_try_is_a_month_later_and_within_the_hours(town: Town) -> None:
    await town.begin()
    await town.to(at(day(29), 12))
    assert town.tries == 1
    await town.to(at(day(30), 10, 59))
    assert town.tries == 1
    await town.to(at(day(30), 11))
    assert town.tries == 2


async def test_a_calendar_that_ends_8_days_earlier_is_not_taken_and_7_is(town: Town) -> None:
    await town.begin()
    town.town.calendar = cal(paper=(30, 192))
    await town.to(at(day(30), 11))
    assert town.attributes["problem"] == "ends_earlier"
    assert town.stored.dates["paper"] == (day(30), day(200))
    assert town.attributes["fetched"] == EVE.isoformat()
    town.town.calendar = cal(paper=(31, 193))
    await town.to(at(day(60), 11))
    assert town.attributes["problem"] is None
    assert town.stored.dates["paper"] == (day(31), day(193))


async def test_after_a_move_a_much_earlier_end_is_taken_and_the_next_compared(
    town: Town,
) -> None:
    await town.begin()
    town.town.calendar = cal(paper=(40,), organic=(41,), residual=(42,))
    await town.change("mark-2", town.config(street="Zeisigweg"))
    assert town.attributes["problem"] is None
    assert town.attributes["last_date"] == day(42).isoformat()
    town.town.calendar = cal(paper=(32,), organic=(41,), residual=(42,))
    await town.to(at(day(30), 11))
    assert town.attributes["problem"] == "ends_earlier"


@pytest.mark.parametrize("restart", [False, True])
async def test_an_old_hand_file_never_replaces_the_forms_newer_dates(
    town: Town, restart: bool
) -> None:
    hand = held(paper=(30, 100), organic=(20, 90), residual=(25, 95))
    town.town.calendar = cal(paper=(30, 200))
    await town.begin(dates=hand)
    newer = town.stored.dates
    assert newer["paper"][-1] == day(200)
    # `ignore` changed, the form is down, and apply took the old calendar again.
    town.town.override["first"] = lambda handler, request: handler.reply(500)
    if restart:
        await town.restart()
    await town.change("mark-2", town.config(extra="  - x\n"), hand | held(organic=(20, 91)))
    assert town.attributes["problem"] == "unreachable"
    assert town.stored.dates == newer
    await town.restart()
    assert town.stored.dates == newer


async def test_without_form_the_file_is_the_truth_and_the_limits_stay(town: Town) -> None:
    await town.begin()
    hand = held(paper=(3,), organic=(4,), residual=(5,))
    town.write("bins.yaml", CONFIG)
    town.write("bins-dates.json", dumps(hand))
    await town.reload()
    await town.done()
    assert town.state == day(3).isoformat()
    assert "problem" not in town.attributes
    assert town.stored.dates == {}
    assert town.stored.tried == (EVE,)
    # Put back: the file's dates are judged anew, and the form is asked.
    await town.change("mark-2", town.config(), hand)
    assert town.tries == 2


async def test_a_refusal_holds_for_a_week_also_after_apply(town: Town) -> None:
    town.town.override["first"] = lambda handler, request: handler.reply(403)
    await town.begin()
    assert town.attributes["problem"] == "refused"
    for offset in range(7):
        await town.change(f"mark-{offset + 2}", town.config(extra=f"  - x{offset}\n"))
        await town.to(at(day(offset), 16))
    assert town.tries == 1
    await town.to(at(day(7), 11))
    assert town.tries == 2


async def test_a_stop_in_the_middle_of_a_try_asks_no_second_time(town: Town) -> None:
    arrived = asyncio.Event()
    loop = asyncio.get_running_loop()

    def stall(handler, request) -> None:
        loop.call_soon_threadsafe(arrived.set)
        handler.server.wait(30)

    town.town.override["streets"] = stall
    await town.hass.config.async_set_time_zone("Europe/Berlin")
    town.write("bins-dates.json", dates_file("mark-1"))
    town.freezer.move_to(at(EVE, 10))
    town.write("bins.yaml", town.config())
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(town.hass, "cave_bins", {"cave_bins": {}})
    await arrived.wait()
    assert town.stored.tried == (EVE,)
    town.town.override.clear()
    entry = town.hass.config_entries.async_entries("cave_bins")[0]
    assert await town.hass.config_entries.async_reload(entry.entry_id)
    await town.done()
    await town.to(at(EVE, 16))
    assert town.tries == 1
    assert town.stored.failures == 1


@pytest.mark.parametrize("expected_lingering_timers", [True])
async def test_a_stalled_form_stops_neither_home_assistant_nor_the_message(town: Town) -> None:
    town.town.override["first"] = lambda handler, request: handler.server.wait(30)
    town.write("bins-dates.json", dates_file("mark-1", held(paper=(1,))))
    await town.start(at(EVE), config=town.config(), dates=held(paper=(1,)))
    await town.hass.async_block_till_done()
    assert town.messages[0] == "Tomorrow: paper."


@pytest.mark.parametrize(("left", "sent"), [(11, 0), (10, 1)])
async def test_with_form_the_first_message_about_the_end_comes_at_10_days(
    town: Town, left: int, sent: int
) -> None:
    town.town.override["first"] = lambda handler, request: handler.reply(500)
    await town.begin(at(EVE, 18), dates=held(paper=(left,), organic=(left,), residual=(left,)))
    assert len(town.sent) == sent


async def test_a_renamed_seasonal_bin_gives_one_message(town: Town) -> None:
    town.town.calendar = cal((30, 200), event(day(50), "Green cuttings"))
    await town.begin(at(EVE, 10))
    assert town.attributes["unknown_entries"] == 1
    assert town.sent == []
    await town.to(at(EVE, 17))
    assert [call.data for call in town.sent] == [
        {
            "title": "Bins",
            "message": (
                f"The city's calendar has entries that fit no bin, on {day(50)}. Add them to "
                "match or ignore in cave/bins.yaml and run ./cave apply."
            ),
            "notification_id": "cave_bins_unknown",
            "tag": "cave_bins_unknown",
            "later": True,
        }
    ]
    await town.to(at(day(30), 16))
    assert town.tries == 2
    await town.to(at(day(31), 17))
    assert [call.data["tag"] for call in town.sent].count("cave_bins_unknown") == 1
    assert town.attributes["unknown_entries"] == 1


async def test_many_unknown_dates_are_counted_and_not_during_a_holiday(
    hass: HomeAssistant, town: Town
) -> None:
    hass.states.async_set("sensor.cave_holiday", "holiday")
    hass.states.async_set("input_select.cave_message_language", "Deutsch")
    town.town.calendar = cal((30, 200), *[event(day(o), "Grünes") for o in range(40, 52)])
    await town.begin(at(EVE, 17))
    assert town.sent == []
    hass.states.async_set("sensor.cave_holiday", "none")
    await town.done()
    (message,) = town.messages
    assert message.startswith("Der Kalender der Stadt hat Einträge, die zu keiner Tonne passen")
    assert f"{day(49):%d.%m.%Y} und 2 weiteren Tagen." in message
    assert f"{day(50):%d.%m.%Y}" not in message


# --- the address (rules T7 and T12) ---------------------------------------------------------------


def places(town: Town, caplog: pytest.LogCaptureFixture, *said: str) -> dict[str, str]:
    hass = town.hass
    return {
        "states": "\n".join(
            f"{s.entity_id} {s.state} {s.attributes}" for s in hass.states.async_all()
        ),
        "store": str(town.storage.get(STORE)),
        "messages": "\n".join(str(call.data) for call in town.sent),
        "issues": "\n".join(str(issue) for issue in ir.async_get(hass).issues.values()),
        "log": caplog.text,
        "errors": "\n".join(said),
    }


def holding(found: dict[str, str]) -> list[str]:
    return [
        name for name, text in found.items() if any(part.lower() in text.lower() for part in PARTS)
    ]


def reply(status: int, content: bytes = b"", **headers: str):
    return lambda handler, request: handler.reply(status, content, headers)


def echo(handler, request) -> None:
    """A server that answers with what it was sent, as a page, a field and a header."""
    said = f"{request.body!r} {city.STREET} {city.HOUSE} {city.HOST}"
    handler.reply(200, city.page(said + city.hidden(SessionId=said)), {"X-Said": city.STREET})


def web_page(handler, request) -> None:
    handler.reply(200, f"<p>{city.STREET} {city.HOUSE}</p>".encode())


def headers_back(handler, request) -> None:
    """A server that answers with headers it should not send, holding what it was sent."""
    content = city.page("<p>nothing</p>")
    handler.send_response(200)
    for name in (f"{city.STREET} {city.HOUSE}", f"{{{city.STREET}}}", city.HOUSE + ",x", "path"):
        handler.send_header("Set-Cookie", f"{name}=1; Path=/")
    handler.send_header("Content-Length", str(len(content)))
    handler.end_headers()
    handler.wfile.write(content)


FAILURES: dict[str, tuple[str, Callable[..., None] | bytes, str]] = {
    "headers": ("streets", headers_back, "form_changed"),
    "unreachable": ("first", reply(500, city.STREET.encode()), "unreachable"),
    "no http": ("streets", lambda h, r: h.wfile.write(b"HTTP/1.1 " + r.body), "unreachable"),
    "refused": ("address", reply(429), "refused"),
    "redirect": ("streets", reply(302, Location=f"/{city.STREET}"), "form_changed"),
    "echoed": ("calendar", echo, "not_a_calendar"),
    "a page": ("calendar", web_page, "not_a_calendar"),
    "cut off": ("calendar", cal()[:-100], "not_a_calendar"),
    "too large": ("calendar", b"x" * (3 * 1024 * 1024), "form_changed"),
    "lacks a bin": ("calendar", plain({"Paper": [day(30)]}), "bin_missing"),
    "ends earlier": ("calendar", cal(paper=(30,)), "ends_earlier"),
    "unknown entries": ("calendar", cal((30, 200), event(day(9), city.STREET)), "None"),
}


@pytest.mark.parametrize("name", FAILURES)
async def test_no_failure_lets_the_address_out(
    town: Town, caplog: pytest.LogCaptureFixture, name: str
) -> None:
    caplog.set_level("DEBUG")
    step, answer, word = FAILURES[name]
    if isinstance(answer, bytes):
        town.town.override[step] = reply(200, answer)
    else:
        town.town.override[step] = answer
    stored = held(paper=(30, 200), organic=(20,), residual=(25,))
    await town.begin(at(EVE, 12), mark=None, dates=stored)
    await town.to(at(EVE, 17))
    assert town.tries == 1
    assert str(town.attributes["problem"]) == word
    found = places(town, caplog)
    assert holding(found) == []
    # The library that asks says nothing of an answer at all.
    assert [r.getMessage() for r in caplog.records if r.name.startswith("aiohttp")] == []
    # The search finds an address planted in each place, and the server was sent it.
    for place in found:
        assert holding(found | {place: f"x {city.STREET} x"}) == [place]
    if step in ("address", "calendar"):
        assert city.STREET.encode() in town.town.requests[1].body + town.town.requests[-1].body


@pytest.mark.parametrize(
    ("street", "url"),
    [
        ("Zitronenweg Quellbrunn", None),
        (city.STREET, "https://kalender.quellbrunn.example:1/WasteManagement"),
    ],
)
async def test_an_unknown_street_and_a_closed_port_let_nothing_out(
    town: Town, caplog: pytest.LogCaptureFixture, street: str, url: str | None
) -> None:
    caplog.set_level("DEBUG")
    await town.begin(config=town.config(street=street, url=url))
    assert town.attributes["problem"] in ("street_unknown", "unreachable")
    assert holding(places(town, caplog)) == []


async def test_a_wrong_certificate_lets_nothing_out(
    town: Town, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    import ssl

    caplog.set_level("DEBUG")
    monkeypatch.setattr(runtime, "client_context", ssl.create_default_context)
    await town.begin()
    assert town.attributes["problem"] == "unreachable"
    assert town.town.requests == []
    assert holding(places(town, caplog)) == []


@pytest.mark.parametrize(
    "broken",
    [
        f"form:\n  {city.STREET.lower()}: 1\n",
        f"form:\n  kind: athos\n  url: http://{city.HOST}/x\n  street: [{city.STREET}]\n",
        f"form:\n  kind: athos\n  url: https://u:{city.STREET}@{city.HOST}/x\n",
        f"form: {city.STREET}\n",
        f"form: [{city.STREET}\n",
        f"form:\n  street: !!python/name:{city.STREET}\n",
    ],
)
async def test_a_broken_form_is_told_without_its_values(
    town: Town, caplog: pytest.LogCaptureFixture, broken: str
) -> None:
    caplog.set_level("DEBUG")
    await town.begin()
    town.write("bins.yaml", CONFIG + broken)
    with pytest.raises(Exception, match="not valid") as raised:
        await town.reload()
    await town.restart()
    assert ir.async_get(town.hass).async_get_issue("cave_bins", "applied_file_invalid")
    found = places(town, caplog, str(raised.value))
    # The notice names the applied file's path, which is on this machine.
    assert holding(found) == []


async def test_the_form_is_not_in_the_text_of_the_configuration(town: Town) -> None:
    from custom_components.cave_bins.schema import load_text

    config = load_text(town.config())
    assert holding({"repr": repr(config)}) == []
    assert config.form is not None
    assert config.form.street == city.STREET


async def test_a_script_that_fails_lets_nothing_out(
    hass: HomeAssistant, town: Town, caplog: pytest.LogCaptureFixture
) -> None:
    async def fail(call: ServiceCall) -> None:
        raise RuntimeError("no phone")

    caplog.set_level("DEBUG")
    hass.services.async_register("script", "cave_notify", fail)
    town.town.calendar = cal((30, 200), event(day(9), city.STREET))
    await town.hass.config.async_set_time_zone("Europe/Berlin")
    town.write("bins-dates.json", dates_file("mark-1"))
    await town.start(at(EVE), config=town.config(), dates=None, script=False)
    await town.done()
    await town.change("mark-1")
    await town.to(at(EVE, 17, 1))
    assert holding(places(town, caplog)) == []


async def test_a_block_stored_by_a_wrong_clock_lasts_a_week(town: Town) -> None:
    town.town.override["first"] = lambda handler, request: handler.reply(403)
    await town.begin()
    town.town.override.clear()
    # As a clock a year ahead would have left it.
    town.storage[STORE]["data"]["form"]["blocked"] = day(372).isoformat()
    await town.restart()
    for offset in range(1, 7):
        await town.to(at(day(offset), 12))
    assert town.tries == 1
    await town.to(at(day(8), 12))
    assert town.tries == 2


async def test_a_flood_of_bad_headers_is_bounded_and_says_nothing(
    town: Town, caplog: pytest.LogCaptureFixture
) -> None:
    def flood(handler, request) -> None:
        handler.send_response(200)
        for number in range(90):
            handler.send_header("Set-Cookie", f"{city.STREET} {number} {'x' * 4000}=1")
        handler.send_header("Content-Length", "0")
        handler.end_headers()

    caplog.set_level("DEBUG")
    town.town.override["first"] = flood
    await town.begin()
    assert town.attributes["problem"] == "form_changed"
    assert holding(places(town, caplog)) == []
    assert [r.name for r in caplog.records if r.name.startswith("aiohttp")] == []
    assert max(len(record.getMessage()) for record in caplog.records) < 5000
