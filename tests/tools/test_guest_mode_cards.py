"""Guest mode in what the generators make (work package 103, concept section 5.19): the start
view's tile and hidden "Leaving now", the holiday's card, the dusk lamp's condition and the TV's
guest switches. A home without the block is as before, byte for byte, also with a guest switch as
a room's schedule. Invented homes.
"""

from __future__ import annotations

from typing import Any

from tests.tools.parts import home_cards, start_cards
from tools import lamps, tv
from tools.render_dashboard import build_dashboard, parse_home, render

GUEST = "input_boolean.guest_mode"
PHONE = "device_tracker.phone"
ROOM = {
    "id": "guest_room",
    "name": "Guest room",
    "schedule": GUEST,
    "follows_away": False,
    "trvs": [{"entity": "climate.guest_trv"}],
}
WITHOUT: dict[str, Any] = {"version": 1, "presence": [PHONE], "holiday": {}, "rooms": [ROOM]}
WITH = {**WITHOUT, "guest_mode": {"entity": GUEST}}
LAMPS = {
    "version": 1,
    "lamps": [{"id": "hall", "name": "Hall", "entity": "switch.hall", "dusk": {"off_at": "23:00"}}],
}


def leaving(data: dict[str, Any]) -> dict[str, Any]:
    cards = start_cards(build_dashboard(parse_home(data)))
    (found,) = [card for card in cards if card.get("name") == "Leaving now"]
    return found


def test_the_start_view_has_the_tile_and_hides_leaving_now_while_it_is_on() -> None:
    cards = start_cards(build_dashboard(parse_home(WITH)))
    (tile,) = [card for card in cards if card.get("name") == "Guest mode"]
    assert tile["entity"] == GUEST
    assert tile["tap_action"] == {"action": "toggle"}
    (sentence,) = [
        card for card in cards if "heating, lamps and cooling" in card.get("content", "")
    ]
    assert sentence["visibility"] == [{"condition": "state", "entity": GUEST, "state": "on"}]
    hidden = {"condition": "state", "entity": GUEST, "state_not": "on"}
    assert hidden in leaving(WITH)["visibility"]
    names = [card.get("name") for card in cards]
    assert names.index("Guest mode") < names.index("Home mode") + 4


def test_the_holidays_card_reads_the_helper() -> None:
    cards = home_cards(build_dashboard(parse_home(WITH)))
    (text,) = [card for card in cards if "entity_id" in card]
    assert GUEST in text["entity_id"]
    assert "The holiday begins when guest mode is switched off." in text["content"]


def test_a_home_without_the_block_has_none_of_it() -> None:
    text = render(build_dashboard(parse_home(WITHOUT)))
    assert "Guest mode" not in text
    assert "state_not" not in str(leaving(WITHOUT))
    cards = home_cards(build_dashboard(parse_home(WITHOUT)))
    (card,) = [card for card in cards if "entity_id" in card]
    assert card["entity_id"] == ["sensor.cave_holiday"]
    assert GUEST not in card["content"]


def dusk(data: dict[str, Any]) -> str:
    found = lamps.parse(LAMPS, lamps.heating_of(data))
    return lamps.render_automations(lamps.automations(found))


def test_only_the_dusk_lamps_arrival_asks_the_helper() -> None:
    """Without the block the generated automations are the same text as for a home that has no
    guest switch at all."""
    plain = {**WITHOUT, "rooms": [{**ROOM, "schedule": "schedule.guest"}]}
    assert dusk(WITHOUT) == dusk(plain)
    assert GUEST not in dusk(WITHOUT)
    assert "Not the arrival of guest mode" in dusk(WITH)
    assert "Not the arrival of guest mode" not in dusk({**WITH, "presence": []})


def test_the_tvs_guest_switches_name_the_helper_once() -> None:
    assert tv.household_of(WITHOUT).guest_switches == (GUEST,)
    assert tv.household_of(WITH).guest_switches == (GUEST,)
    other = {**WITH, "guest_mode": {"entity": "input_boolean.other"}}
    assert tv.household_of(other).guest_switches == (GUEST, "input_boolean.other")
    assert tv.household_of({**WITH, "rooms": []}).guest_switches == (GUEST,)
