"""Who is told what is in a parcel, and where the text may be (concept section 19.3, P11): the
action through Home Assistant's real websocket and REST interfaces, a marked word followed
through everything, and what becomes of the texts. Every name and item is invented."""

# ruff: noqa: RUF001 (the typographic quotes are the messages's own)

from __future__ import annotations

import json
import logging
import stat
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.auth.models import User
from homeassistant.components.person import async_create_person
from homeassistant.components.recorder import get_instance
from homeassistant.const import MATCH_ALL
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers import storage
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import CLIENT_ID, async_fire_time_changed, flush_store

from tools.render_dashboard import NEON, render_file, render_plan_file, render_wall_file

from . import messages as m
from .rig import CONFIG, PARCELS, Home, Server, raw, server, write_applied

NOON = dt_util.as_utc(m.SENT)
NAMED = f"{CONFIG}details_for: [person.alex, person.robin]\n"
ITEM = "Dispatched: ‘Blue Lamp’ and 1 more item"
REPO = Path(__file__).parents[2]


def amazon(subject: str = ITEM) -> m.Mail:
    return replace(m.AMAZON_DISPATCHED, subject=subject)


@pytest.fixture
def mailbox() -> Iterator[Server]:
    with server() as found:
        yield found


@pytest.fixture
def clock(freezer: FrozenDateTimeFactory) -> FrozenDateTimeFactory:
    freezer.move_to(NOON)
    return freezer


@pytest.fixture
async def home(
    hass: HomeAssistant, mailbox: Server, clock: FrozenDateTimeFactory
) -> AsyncIterator[Home]:
    return Home(hass, mailbox)


@dataclass
class Household:
    """Two named people, an administrator and a third person who are not named, and the wall."""

    users: dict[str, User]
    tokens: dict[str, str]


async def household(hass: HomeAssistant) -> Household:
    for component in ("api", "websocket_api", "person"):
        assert await async_setup_component(hass, component, {})
    users, tokens = {}, {}
    groups = {
        "alex": GROUP_ID_ADMIN,  # named, an administrator
        "robin": GROUP_ID_USER,  # named, no administrator
        "kim": GROUP_ID_USER,  # a person who is not named
        "admin": GROUP_ID_ADMIN,  # an administrator who is not named
        "wall": GROUP_ID_USER,
    }
    for name, group in groups.items():
        user = await hass.auth.async_create_user(name, group_ids=[group])
        refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
        users[name], tokens[name] = user, hass.auth.async_create_access_token(refresh)
        if name != "wall":
            await async_create_person(hass, name.title(), user_id=user.id)
    return Household(users, tokens)


async def by_websocket(hass: HomeAssistant, ws_client: Any, token: str) -> dict[str, Any]:
    client = await ws_client(hass, token)
    await client.send_json_auto_id(
        {
            "type": "call_service",
            "domain": "cave_parcels",
            "service": "details",
            "service_data": {},
            "return_response": True,
        }
    )
    result = await client.receive_json()
    assert result["success"], result
    return result["result"]["response"]


async def by_rest(client_factory: Any, token: str) -> dict[str, Any]:
    client = await client_factory(token)
    response = await client.post("/api/services/cave_parcels/details?return_response", json={})
    assert response.status == 200
    return (await response.json())["service_response"]


async def ask(hass: HomeAssistant, user_id: str | None) -> dict[str, Any]:
    response = await hass.services.async_call(
        "cave_parcels",
        "details",
        {},
        blocking=True,
        return_response=True,
        context=Context(user_id=user_id),
    )
    return dict(response or {})


def texts(answer: dict[str, Any]) -> list[tuple[str | None, str | None]]:
    return [(line["item"], line["sender"]) for line in answer["parcels"]]


async def stored(hass: HomeAssistant, hass_storage: dict[str, Any]) -> str:
    """What the store's file holds, after its delayed write."""
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done(wait_background_tasks=True)
    return json.dumps(hass_storage["cave_parcels"]["data"], ensure_ascii=False)


# --- Who gets it (X1) -----------------------------------------------------------------------


async def test_the_named_people_are_told_and_nobody_else_by_websocket_and_rest(
    hass: HomeAssistant,
    home: Home,
    hass_ws_client: Any,
    hass_client: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    people = await household(hass)
    await home.start(config=NAMED)
    await home.arrive(raw(amazon()), raw(m.DPD_ANNOUNCED))
    caplog.clear()

    for name in ("alex", "robin"):
        for answer in (
            await by_websocket(hass, hass_ws_client, people.tokens[name]),
            await by_rest(hass_client, people.tokens[name]),
        ):
            assert answer["allowed"] is True
            assert sorted(texts(answer), key=str) == [
                ("Blue Lamp", None),
                (None, "Beispiel GmbH"),
            ]
            (lamp,) = (line for line in answer["parcels"] if line["item"])
            assert (lamp["more"], lamp["pieces"], lamp["maybe"]) == (1, None, False)
            # Every parcel as in the entity's list, with the texts beside it.
            assert [
                {k: v for k, v in line.items() if k in home.attributes["parcels"][0]}
                for line in answer["parcels"]
            ] == home.attributes["parcels"]
    for name in ("kim", "admin", "wall"):
        assert await by_websocket(hass, hass_ws_client, people.tokens[name]) == {"allowed": False}
        assert await by_rest(hass_client, people.tokens[name]) == {"allowed": False}

    # A refusal is an answer, not an error (aiohttp's access log stumbles over a frozen clock).
    assert not [
        r for r in caplog.records if r.levelno >= logging.WARNING and r.name != "aiohttp.access"
    ]


async def test_without_a_user_and_from_an_automation_a_named_person_set_off_nobody_is_told(
    hass: HomeAssistant, home: Home
) -> None:
    people = await household(hass)
    await home.start(config=NAMED)
    await home.arrive(raw(amazon()))
    assert await ask(hass, None) == {"allowed": False}
    assert await ask(hass, "0" * 32) == {"allowed": False}

    seen: list[Event] = []
    hass.bus.async_listen("told", callback(lambda event: seen.append(event)))
    call = {"service": "cave_parcels.details", "response_variable": "answer"}
    then = {"event": "told", "event_data": {"allowed": "{{ answer.allowed }}"}}
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "triggers": {"trigger": "event", "event_type": "go"},
                "actions": [call, then],
            }
        },
    )
    assert await async_setup_component(
        hass, "script", {"script": {"ask": {"sequence": [call, then]}}}
    )
    alex = Context(user_id=people.users["alex"].id)
    hass.bus.async_fire("go", context=alex)
    await home.settle()
    assert [event.data["allowed"] for event in seen] == [False]

    # A script a named person starts runs as that person: it is told (P11, X8).
    await hass.services.async_call("script", "ask", blocking=True, context=alex)
    await hass.services.async_call(
        "script", "ask", blocking=True, context=Context(user_id=people.users["kim"].id)
    )
    await home.settle()
    assert [event.data["allowed"] for event in seen] == [False, True, False]


async def test_a_named_person_without_a_login_opens_nothing_to_a_call_without_a_user(
    hass: HomeAssistant, home: Home
) -> None:
    await household(hass)
    await async_create_person(hass, "Sam")  # no login
    await home.start(config=f"{CONFIG}details_for: [person.alex, person.sam]\n")
    await home.arrive(raw(amazon()))
    assert hass.states.get("person.sam") is not None
    assert await ask(hass, None) == {"allowed": False}


async def test_a_login_that_is_removed_or_changed_counts_no_longer(
    hass: HomeAssistant, home: Home, hass_ws_client: Any
) -> None:
    people = await household(hass)
    await home.start(config=NAMED)
    await home.arrive(raw(amazon()))
    alex, robin, kim = (people.users[name].id for name in ("alex", "robin", "kim"))
    persons = await hass_ws_client(hass, people.tokens["admin"])

    async def change(person: str, user_id: str | None) -> None:
        await persons.send_json_auto_id(
            {"type": "person/update", "person_id": person, "user_id": user_id}
        )
        assert (await persons.receive_json())["success"]
        await home.settle()

    assert (await ask(hass, robin))["allowed"]
    await change("robin", None)
    assert await ask(hass, robin) == {"allowed": False}
    # The person gets another login: that one is told, the old one is not.
    await change("kim", None)
    await change("robin", kim)
    assert (await ask(hass, kim))["allowed"]
    assert await ask(hass, robin) == {"allowed": False}
    # The user itself is removed.
    assert (await ask(hass, alex))["allowed"]
    await hass.auth.async_remove_user(people.users["alex"])
    await home.settle()
    assert await ask(hass, alex) == {"allowed": False}
    # And the person goes: nobody is told in its name.
    hass.states.async_remove("person.robin")
    assert await ask(hass, kim) == {"allowed": False}


async def test_a_call_that_asks_for_no_answer_is_refused_by_home_assistant(
    hass: HomeAssistant, home: Home
) -> None:
    """The phone app's webhook calls actions like this (with the phone's user): nothing is told."""
    people = await household(hass)
    await home.start(config=NAMED)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "cave_parcels",
            "details",
            {},
            blocking=True,
            context=Context(user_id=people.users["alex"].id),
        )


async def test_the_action_takes_no_field(hass: HomeAssistant, home: Home) -> None:
    await household(hass)
    await home.start(config=NAMED)
    with pytest.raises(Exception, match="not a valid option"):
        await hass.services.async_call(
            "cave_parcels", "details", {"user_id": "x"}, blocking=True, return_response=True
        )


# --- The marked word (X10) ------------------------------------------------------------------

WORD = "Zauberwort"


def marked() -> list[bytes]:
    """Messages of every carrier and form with the word in every free place."""
    link = f"<https://shop.invalid/{WORD}>"
    html = f"<html><body><p>{WORD}</p><a href='https://x.invalid/{WORD}'>x</a></body></html>"
    extra = f"\nHallo {WORD}, {WORD}strasse 1\n{link}\n"
    mails = [
        replace(m.AMAZON_DISPATCHED, subject=f"Dispatched: ‘{WORD}-Item’ and 1 more item"),
        m.DPD_ANNOUNCED.changed("Beispiel GmbH", f"{WORD}-Dpd"),
        m.HERMES_ANNOUNCED.changed("Beispielshop", f"{WORD}-Hermes"),
        m.DHL_LATER.changed("Beispielshop", f"{WORD}-Dhl"),
        m.UPS_TOMORROW.changed("EXAMPLE SPA", f"{WORD}-Ups"),
        # No pattern fits this one, and this sender is not read at all.
        replace(m.DPD_ANNOUNCED, subject=f"{WORD} offer"),
        m.Mail(f"{WORD.lower()}@shop.invalid", f"{WORD} parcel", WORD),
    ]
    return [raw(replace(mail, text=mail.text + extra), html=html) for mail in mails]


async def test_a_word_of_a_message_is_in_the_store_and_the_named_answer_alone(
    recorder_mock: Any,
    hass: HomeAssistant,
    home: Home,
    hass_ws_client: Any,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    caplog.set_level(logging.DEBUG)
    events: list[Event] = []
    hass.bus.async_listen(MATCH_ALL, callback(lambda event: events.append(event)))
    people = await household(hass)
    await home.start(config=NAMED)
    await home.arrive(*marked())
    named = await by_websocket(hass, hass_ws_client, people.tokens["robin"])
    wall = await by_websocket(hass, hass_ws_client, people.tokens["wall"])
    await home.reload()
    assert await hass.config_entries.async_reload(
        hass.config_entries.async_entries("cave_parcels")[0].entry_id
    )
    await home.settle()
    await get_instance(hass).async_block_till_done()

    def found(value: object) -> bool:
        return WORD.lower() in str(value).lower()

    # The search works: five texts in the store and in a named person's answer.
    kept = await stored(hass, hass_storage)
    assert kept.lower().count(WORD.lower()) == 5
    assert sum(found(line) for line in named["parcels"]) == 5
    assert not found(wall)

    assert not found([state.as_dict() for state in hass.states.async_all()])
    assert not found([(event.event_type, event.data) for event in events])
    assert not found(list(ir.async_get(hass).issues.values()))
    lines = [
        record.getMessage() + str(record.exc_text or "")
        for record in caplog.records
        # Home Assistant's debug logs of the websocket and of IMAP hold every word: P9, P11.
        if record.name.startswith("custom_components.cave_parcels")
        or record.levelno > logging.DEBUG
    ]
    assert any("left alone" in line for line in lines)
    assert not found(lines)

    def database() -> str:
        from sqlalchemy import text

        with get_instance(hass).get_session() as session:
            tables = ("events", "event_data", "states", "state_attributes")
            return str([session.execute(text(f"SELECT * FROM {t}")).fetchall() for t in tables])  # noqa: S608

    rows = await get_instance(hass).async_add_executor_job(database)
    assert "call_service" in str([event.event_type for event in events])
    assert PARCELS in rows or "parcels" in rows  # the database has what the entity holds
    assert not found(rows)

    golden = REPO / "tests" / "tools" / "golden_parcels"
    parcels = tmp_path / "parcels.yaml"
    parcels.write_text(NAMED, encoding="utf-8")
    heating = golden / "heating.yaml"
    assert not found(render_file(heating, parcels=parcels))
    assert not found(render_wall_file(heating, parcels=parcels))
    assert not found(render_wall_file(heating, parcels=parcels, look=NEON))
    assert not found(render_plan_file(heating))


# --- Without the key, and what becomes of the texts (X7, X9) --------------------------------


async def test_a_home_without_details_for_keeps_no_text_and_tells_nobody(
    hass: HomeAssistant,
    home: Home,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    taken: list[object] = []
    monkeypatch.setattr(
        "custom_components.cave_parcels.parser.extract", lambda *args: taken.append(args)
    )
    people = await household(hass)
    await home.start()
    await home.arrive(raw(amazon()), raw(m.DPD_ANNOUNCED))
    assert home.listed()
    assert taken == []  # no text is so much as taken out of a message
    kept = await stored(hass, hass_storage)
    assert "contents" not in kept
    assert "Blue Lamp" not in kept
    for name, user in people.users.items():
        assert await ask(hass, user.id) == {"allowed": False}, name


async def test_a_home_without_the_file_tells_nobody(hass: HomeAssistant, home: Home) -> None:
    people = await household(hass)
    await home.start(config=None)
    assert await ask(hass, people.users["alex"].id) == {"allowed": False}


async def with_a_text(hass: HomeAssistant, home: Home, store: dict[str, Any]) -> None:
    await household(hass)
    await home.start(config=NAMED)
    await home.arrive(raw(amazon()))
    assert "Blue Lamp" in await stored(hass, store)


@pytest.mark.parametrize("config", [CONFIG, None, "version: 9\n"], ids=["key", "file", "broken"])
async def test_the_next_apply_removes_every_text_with_the_key_or_the_file(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any], config: str | None
) -> None:
    await with_a_text(hass, home, hass_storage)
    write_applied(hass, config)
    if config == "version: 9\n":  # ``apply`` refuses it; a restart meets it
        entry = hass.config_entries.async_entries("cave_parcels")[0]
        await hass.config_entries.async_reload(entry.entry_id)
        await home.settle()
    else:
        await home.reload()
    kept = await stored(hass, hass_storage)
    assert "Blue Lamp" not in kept
    assert "contents" not in kept
    assert m.ORDER in kept  # the rest of the store stays


async def test_a_delivered_parcels_text_goes_with_its_line_while_the_mailbox_is_away(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any], clock: FrozenDateTimeFactory
) -> None:
    await household(hass)
    await home.start(config=NAMED)
    delivered = replace(m.AMAZON_DELIVERED, subject="Delivered: ‘Blue Lamp’")
    await home.arrive(raw(delivered))
    assert "Blue Lamp" in await stored(hass, hass_storage)  # shown until midnight
    home.server.down = True
    home.set_count("unavailable")
    await home.settle()
    clock.move_to(dt_util.as_utc(m.SENT + timedelta(days=1)))
    async_fire_time_changed(hass, dt_util.utcnow())
    await home.settle()
    assert home.listed() == []
    assert "Blue Lamp" not in await stored(hass, hass_storage)


def runtime(hass: HomeAssistant) -> Any:
    return hass.config_entries.async_entries("cave_parcels")[0].runtime_data


# Past the parcel's day and ``forget_after``.
FORGOTTEN = dt_util.as_utc(datetime(2026, 4, 18, 14, 0, tzinfo=m.ZONE))


# The hour's and the midnight's timer drop the texts alike: each is called by itself. The
# mailbox is away, so that no step drops them instead.
@pytest.mark.parametrize("timer", ["_on_time", "_on_midnight"])
async def test_each_timer_drops_the_text_of_a_forgotten_parcel(
    hass: HomeAssistant,
    home: Home,
    hass_storage: dict[str, Any],
    clock: FrozenDateTimeFactory,
    timer: str,
) -> None:
    await with_a_text(hass, home, hass_storage)
    home.server.down = True
    home.set_count("unavailable")
    await home.settle()
    assert "Blue Lamp" in await stored(hass, hass_storage)
    # Nothing is awaited between the clock's move and the look: a timer that is due by then,
    # the other one included, runs only at the next await.
    clock.move_to(FORGOTTEN)
    getattr(runtime(hass), timer)(dt_util.utcnow())
    assert [record.contents for record in runtime(hass).records.values()] == [None]
    await flush_store(runtime(hass)._store)
    assert "Blue Lamp" not in json.dumps(hass_storage["cave_parcels"]["data"])


async def test_a_start_drops_the_text_of_a_parcel_forgotten_while_it_was_off(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any], clock: FrozenDateTimeFactory
) -> None:
    await with_a_text(hass, home, hass_storage)
    entry = hass.config_entries.async_entries("cave_parcels")[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "Blue Lamp" in await stored(hass, hass_storage)
    clock.move_to(FORGOTTEN)
    home.server.down = True  # no step comes to its end
    home.set_count("unavailable")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.settle()
    assert "Blue Lamp" not in await stored(hass, hass_storage)


async def test_a_stop_drops_the_text_of_a_forgotten_parcel(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any], clock: FrozenDateTimeFactory
) -> None:
    await with_a_text(hass, home, hass_storage)
    clock.move_to(FORGOTTEN)  # no timer fires by itself
    entry = hass.config_entries.async_entries("cave_parcels")[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "Blue Lamp" not in await stored(hass, hass_storage)


async def test_a_step_keeps_no_text_of_a_parcel_that_has_left_already(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    await household(hass)
    await home.start(config=NAMED)
    yesterday = replace(
        m.AMAZON_DELIVERED, subject="Delivered: ‘Blue Lamp’", sent=m.SENT - timedelta(days=1)
    )
    await home.arrive(raw(yesterday))
    assert home.listed() == []
    kept = await stored(hass, hass_storage)
    assert m.ORDER in kept
    assert "Blue Lamp" not in kept


async def test_the_answer_is_of_now_whatever_the_timers_have_done(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any], clock: FrozenDateTimeFactory
) -> None:
    await with_a_text(hass, home, hass_storage)
    clock.move_to(FORGOTTEN)  # no timer fires by itself
    for user in await hass.auth.async_get_users():
        if user.name == "alex":
            assert await ask(hass, user.id) == {"allowed": True, "parcels": []}
            break
    else:
        pytest.fail("no user")


async def test_an_html_part_without_a_tag_the_reader_knows_gives_no_sender_from_its_lines(
    hass: HomeAssistant, home: Home
) -> None:
    people = await household(hass)
    await home.start(config=NAMED)
    mail = replace(m.UPS_TOMORROW, text="See the HTML.")
    await home.arrive(raw(mail, html=f"<b>x</b>\n{m.UPS_TOMORROW.text}"))
    assert home.listed() == [("ups", "announced")]
    assert texts(await ask(hass, people.users["alex"].id)) == [(None, None)]


# --- The file of the store ------------------------------------------------------------------


@pytest.fixture
def real_store(hass: HomeAssistant) -> Iterator[Path]:
    """Real files instead of the test's storage in memory, to see their mode."""
    # A patch of its own: it has to end before the test's storage does.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(storage, "_FileStoreIO", storage._FileStoreIO.__bases__[0])
        yield Path(hass.config.path(".storage", "cave_parcels"))


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


async def written(hass: HomeAssistant, path: Path) -> str:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done(wait_background_tasks=True)
    return await hass.async_add_executor_job(path.read_text)


@pytest.mark.parametrize("by", ["a_step", "a_removed_file"])
async def test_the_stores_file_is_private_and_one_left_readable_becomes_so(
    real_store: Path, hass: HomeAssistant, home: Home, by: str
) -> None:
    await household(hass)
    await home.start(config=NAMED)
    await home.arrive(raw(amazon()))
    assert "Blue Lamp" in await written(hass, real_store)
    assert mode(real_store) == 0o600
    await hass.async_add_executor_job(real_store.chmod, 0o644)  # as a release before left it
    if by == "a_step":
        await home.arrive(raw(m.DPD_ANNOUNCED))
        assert "Beispiel GmbH" in await written(hass, real_store)
    else:
        entry = hass.config_entries.async_entries("cave_parcels")[0]
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_add_executor_job(real_store.chmod, 0o644)
        write_applied(hass, None)
        assert await hass.config_entries.async_setup(entry.entry_id)
        assert "Blue Lamp" not in await written(hass, real_store)
    assert mode(real_store) == 0o600


async def test_removing_the_integration_drops_the_texts(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    await with_a_text(hass, home, hass_storage)
    entry = hass.config_entries.async_entries("cave_parcels")[0]
    await hass.config_entries.async_remove(entry.entry_id)
    await home.settle()
    kept = await stored(hass, hass_storage)
    assert "Blue Lamp" not in kept
    assert m.ORDER in kept


async def test_a_parcel_that_gives_way_in_a_full_list_takes_its_text(
    hass: HomeAssistant,
    home: Home,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await with_a_text(hass, home, hass_storage)  # announced for tomorrow
    monkeypatch.setattr("custom_components.cave_parcels.ledger.MAX_LISTED", 1)
    await home.arrive(raw(m.DPD_TODAY))  # expected today: it keeps the one place
    assert home.listed() == [("dpd", "out_for_delivery")]
    kept = await stored(hass, hass_storage)
    assert "Blue Lamp" not in kept
    assert "Beispiel GmbH" in kept
    await home.arrive(raw(amazon("Dispatched: ‘Red Pot’").changed(m.ORDER, "000-0000000-0000009")))
    assert "Red Pot" not in await stored(hass, hass_storage)  # refused: the list is full


async def test_the_texts_outlast_a_reload_and_messages_read_are_not_read_again(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    people = await household(hass)
    await home.start()  # without the key
    await home.arrive(raw(amazon()))
    write_applied(hass, NAMED)
    await home.reload()
    alex = people.users["alex"].id
    assert texts(await ask(hass, alex)) == [(None, None)]  # read before: no text (X9)
    await home.arrive(raw(replace(amazon("Out for delivery: ‘Blue Lamp’"), sent=m.SENT)))
    assert texts(await ask(hass, alex)) == [("Blue Lamp", None)]
    entry = hass.config_entries.async_entries("cave_parcels")[0]
    await hass.config_entries.async_reload(entry.entry_id)
    await home.settle()
    assert texts(await ask(hass, alex)) == [("Blue Lamp", None)]


async def test_a_broken_stored_text_costs_its_text_alone(
    hass: HomeAssistant,
    home: Home,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    await with_a_text(hass, home, hass_storage)
    entry = hass.config_entries.async_entries("cave_parcels")[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    (record,) = hass_storage["cave_parcels"]["data"]["records"]
    record["contents"] = {"item": ["Secret Thing"], "sender": {"x": "Secret Thing"}}
    caplog.clear()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.settle()
    assert home.listed() == [("amazon", "announced")]
    assert "Secret Thing" not in caplog.text
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


async def test_an_html_only_message_gives_a_sender_from_its_subject_alone(
    hass: HomeAssistant, home: Home
) -> None:
    people = await household(hass)
    await home.start(config=NAMED)
    for mail in (m.DPD_ANNOUNCED, m.HERMES_ANNOUNCED):
        stub = replace(mail, text="See the HTML.")
        await home.arrive(raw(stub, html=f"<html><body><p>{mail.text}</p></body></html>"))
    assert home.listed() == [("dpd", "announced"), ("hermes", "announced")]
    found = texts(await ask(hass, people.users["alex"].id))
    assert sorted(found, key=str) == [(None, "Beispielshop"), (None, None)]  # DPD's: unknown


# --- The notice (X1) ------------------------------------------------------------------------


async def test_a_named_person_who_is_missing_or_has_no_login_raises_a_notice_naming_nobody(
    hass: HomeAssistant, home: Home
) -> None:
    def notice() -> ir.IssueEntry | None:
        return ir.async_get(hass).async_get_issue("cave_parcels", "details_person")

    people = await household(hass)
    await home.start(config=NAMED)
    assert notice() is None
    persons = hass.states.get("person.robin")
    assert persons is not None
    hass.states.async_set("person.robin", "unknown", {})
    await home.settle()
    found = notice()
    assert found is not None
    assert "robin" not in str(found)
    assert people.users["robin"].id not in str(found)
    hass.states.async_set("person.robin", "unknown", dict(persons.attributes))
    await home.settle()
    assert notice() is None
    write_applied(hass, f"{CONFIG}details_for: [person.nobody]\n")
    await home.reload()
    assert notice() is not None
    write_applied(hass, CONFIG)
    await home.reload()
    assert notice() is None
