"""A parcel marked as done (concept section 19.3, P12): who may, what leaves, what is stored,
and that no number gets out. Every value is invented."""

# ruff: noqa: RUF001 (the typographic quotes are the messages's own)

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest
from homeassistant.const import MATCH_ALL
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.setup import async_setup_component

from . import messages as m
from .rig import CONFIG, Home, raw
from .test_details import (
    NAMED,
    REPO,
    amazon,
    ask,
    clock,
    home,
    household,
    mailbox,
    stored,
)

__all__ = ["clock", "home", "mailbox"]


async def done(hass: HomeAssistant, user_id: str | None, parcel: str) -> None:
    await hass.services.async_call(
        "cave_parcels", "done", {"parcel": parcel}, blocking=True, context=Context(user_id=user_id)
    )


async def ids(hass: HomeAssistant, user_id: str) -> dict[str, str]:
    return {line["carrier"]: line["id"] for line in (await ask(hass, user_id))["parcels"]}


async def refused(hass: HomeAssistant, user_id: str | None, parcel: str) -> str:
    with pytest.raises(ServiceValidationError) as error:
        await done(hass, user_id, parcel)
    assert error.value.translation_key is not None
    return error.value.translation_key


def records(store: dict[str, Any]) -> dict[str, tuple[str, str | None]]:
    found = store["cave_parcels"]["data"]["records"]
    return {r["carrier"]: (r["status"], r["left"]) for r in found}


async def test_a_named_person_takes_a_parcel_off_and_it_is_stored_at_once(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    people = await household(hass)
    await home.start(config=NAMED)
    await home.arrive(raw(m.HERMES_ANNOUNCED), raw(m.DPD_ANNOUNCED))
    for name in ("robin", "alex"):
        found = await ids(hass, people.users[name].id)
        parcel = found["hermes" if name == "robin" else "dpd"]
        await done(hass, people.users[name].id, parcel)
        # No time passes: it is written before the action returns.
        carrier = "hermes" if name == "robin" else "dpd"
        assert records(hass_storage)[carrier] == ("delivered", "2026-04-13")
    assert home.listed() == []
    assert home.state == "0"
    assert home.attributes["listed"] == 0


async def test_nobody_else_may_and_the_refusal_says_nothing_about_parcels(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    people = await household(hass)
    await home.start(config=NAMED)
    await home.arrive(raw(m.DPD_ANNOUNCED))
    real = (await ids(hass, people.users["alex"].id))["dpd"]
    before = await stored(hass, hass_storage)
    users = [people.users[name].id for name in ("kim", "admin", "wall")]
    for user in (*users, None, "0" * 32):
        for parcel in (real, "0" * 16):  # a real id and a made-up one are answered alike
            assert await refused(hass, user, parcel) == "not_allowed"
    assert home.listed() == [("dpd", "announced")]
    assert await stored(hass, hass_storage) == before


@pytest.mark.parametrize("language", ["en", "de"])
def test_both_errors_are_said_in_each_language_and_the_refusal_names_no_parcel(
    language: str,
) -> None:
    path = REPO / "custom_components" / "cave_parcels" / "translations" / f"{language}.json"
    exceptions = json.loads(path.read_text())["exceptions"]
    said = exceptions["not_allowed"]["message"].lower()
    assert not any(word in said for word in ("parcel", "paket"))
    assert exceptions["unknown_id"]["message"]


async def test_an_automation_a_named_person_set_off_may_not(
    hass: HomeAssistant, home: Home
) -> None:
    people = await household(hass)
    await home.start(config=NAMED)
    await home.arrive(raw(m.DPD_ANNOUNCED))
    parcel = (await ids(hass, people.users["alex"].id))["dpd"]
    action = {"action": "cave_parcels.done", "data": {"parcel": parcel}}
    assert await async_setup_component(
        hass,
        "automation",
        {"automation": {"triggers": {"trigger": "event", "event_type": "go"}, "actions": action}},
    )
    hass.bus.async_fire("go", context=Context(user_id=people.users["alex"].id))
    await home.settle()
    assert home.listed() == [("dpd", "announced")]


@pytest.mark.parametrize("config", [CONFIG, None], ids=["no details_for", "no file"])
async def test_a_home_without_details_for_has_nobody_who_may(
    hass: HomeAssistant, home: Home, config: str | None
) -> None:
    people = await household(hass)
    await home.start(config=config)
    if config is not None:
        await home.arrive(raw(m.DPD_ANNOUNCED))
    for user in people.users.values():
        assert await refused(hass, user.id, "0" * 16) == "not_allowed"
    if config is not None:
        assert home.listed() == [("dpd", "announced")]


async def test_an_unknown_outdated_or_used_id_changes_nothing(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    people = await household(hass)
    alex = people.users["alex"].id
    await home.start(config=NAMED)
    await home.arrive(raw(m.DPD_ANNOUNCED), raw(m.HERMES_ANNOUNCED))
    old = await ids(hass, alex)
    assert await refused(hass, alex, "0" * 16) == "unknown_id"

    entry = hass.config_entries.async_entries("cave_parcels")[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await home.settle()
    new = await ids(hass, alex)
    assert set(new.values()).isdisjoint(old.values())  # a key of its own at each start
    before = await stored(hass, hass_storage)
    assert await refused(hass, alex, old["dpd"]) == "unknown_id"
    assert await stored(hass, hass_storage) == before

    await done(hass, alex, new["dpd"])
    after = await stored(hass, hass_storage)
    assert await refused(hass, alex, new["dpd"]) == "unknown_id"
    assert await stored(hass, hass_storage) == after
    assert home.listed() == [("hermes", "announced")]


@pytest.mark.parametrize("wrong", ["", "0" * 15, "0" * 17, "G" * 16, "0" * 15 + "\n", 7])
async def test_the_field_has_one_form(hass: HomeAssistant, home: Home, wrong: object) -> None:
    people = await household(hass)
    await home.start(config=NAMED)
    for data in ({"parcel": wrong}, {}, {"parcel": "0" * 16, "number": "1"}):
        with pytest.raises(Exception, match=r"parcel|not a valid option") as error:
            await hass.services.async_call(
                "cave_parcels",
                "done",
                data,
                blocking=True,
                context=Context(user_id=people.users["alex"].id),
            )
        assert getattr(error.value, "translation_key", None) != "unknown_id"


async def test_a_pair_leaves_as_a_whole_and_no_later_message_brings_it_back(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    people = await household(hass)
    alex = people.users["alex"].id
    await home.start(config=NAMED)
    dhl = replace(m.DHL_ANNOUNCED, sent=m.SENT + timedelta(hours=1))
    await home.arrive(raw(amazon()), raw(dhl), raw(m.HERMES_ANNOUNCED))
    assert home.listed() == [("dhl", "announced"), ("hermes", "announced")]
    assert "Blue Lamp" in await stored(hass, hass_storage)
    found = await ids(hass, alex)

    await done(hass, alex, found["dhl"])
    await done(hass, alex, found["hermes"])
    kept = await stored(hass, hass_storage)
    assert "Blue Lamp" not in kept  # what P11 kept goes with the line
    assert "Beispielshop" not in kept

    later = m.SENT + timedelta(hours=5)
    await home.arrive(
        raw(replace(m.HERMES_READY, sent=later)),  # "still waiting in the shop"
        raw(replace(m.DHL_TODAY, sent=later)),
        raw(replace(amazon("Out for delivery: ‘Blue Lamp’"), sent=later)),
        raw(m.HERMES_ANNOUNCED),  # repeated
    )
    assert home.listed() == []


async def test_it_stays_away_after_a_restart(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    people = await household(hass)
    alex = people.users["alex"].id
    await home.start(config=NAMED)
    await home.arrive(raw(m.HERMES_ANNOUNCED))
    await done(hass, alex, (await ids(hass, alex))["hermes"])
    entry = hass.config_entries.async_entries("cave_parcels")[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await home.settle()
    await home.arrive(raw(replace(m.HERMES_READY, sent=m.SENT + timedelta(hours=2))))
    assert home.listed() == []


async def test_a_parcel_marked_while_the_mailbox_is_read_stays_away(
    hass: HomeAssistant, home: Home
) -> None:
    people = await household(hass)
    alex = people.users["alex"].id
    await home.start(config=NAMED)
    await home.arrive(raw(m.HERMES_ANNOUNCED))
    parcel = (await ids(hass, alex))["hermes"]

    home.server.gate = asyncio.Event()
    home.server.fetching.clear()
    home.server.folder.append(raw(replace(m.HERMES_READY, sent=m.SENT + timedelta(hours=2))))
    home.set_count()
    hass.bus.async_fire("imap_content", {"entry_id": home.entry.entry_id, "uid": "2"})
    async with asyncio.timeout(5):
        await home.server.fetching.wait()
    await done(hass, alex, parcel)
    home.server.gate.set()
    await home.settle()
    assert home.listed() == []


async def test_no_number_gets_into_a_log_an_event_a_state_an_answer_or_an_error(
    hass: HomeAssistant, home: Home, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    events: list[Event] = []
    hass.bus.async_listen(MATCH_ALL, callback(lambda event: events.append(event)))
    people = await household(hass)
    alex = people.users["alex"].id
    await home.start(config=NAMED)
    await home.arrive(raw(m.HERMES_ANNOUNCED), raw(m.DPD_ANNOUNCED), raw(amazon()))
    answer = await ask(hass, alex)
    said: list[str] = []
    for line in answer["parcels"]:
        await done(hass, alex, line["id"])
        for user in (alex, None):
            with pytest.raises(ServiceValidationError) as error:
                await done(hass, user, line["id"])
            said.append(str(error.value))
    await home.settle()

    lines = [
        record.getMessage()
        for record in caplog.records
        # Home Assistant's own debug logs hold what IMAP returned (P9).
        if record.name.startswith("custom_components.cave_parcels")
        or record.levelno > logging.DEBUG
    ]
    seen = str(
        (
            answer,
            said,
            lines,
            [state.as_dict() for state in hass.states.async_all()],
            [(event.event_type, event.data) for event in events],
        )
    )
    assert "cave_parcels" in seen  # the search has something to search
    for number in (m.HERMES_NUMBER, m.DPD_NUMBER, m.ORDER):
        assert number not in seen
