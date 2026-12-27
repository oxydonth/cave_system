"""The card of what is in the parcels (work package 92) in a browser, at a phone's size.

It needs a browser as ``test_cards_browser.py`` does. The stub's service answers what a test puts
in ``window.reply``: ``{"ok": answer}``, ``{"error": true}`` or ``"later"``, which
``window.answer()`` then sends.
"""

# ruff: noqa: RUF001 (the typographic quotes are the items' own)

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from playwright.sync_api import Browser

from tests.e2e import cards_browser as cards
from tests.e2e.test_cards_browser import LATE, MARKUP, browser, quiet

__all__ = ["browser"]

SERVICE = """
window.held = [];
(() => { const base = window.hass; window.hass = () => ({...base(),
  callService: (d, s, x, target, notify, answered) => { calls.push([d, s, x, notify, answered]);
    return new Promise((ok, no) => {
      const send = r => r.error ? no(r) : ok({response: r.ok});
      if (reply === "later") held.push(send); else setTimeout(() => send(reply), 10);
    }); }}); })();
window.changed = []; window.addEventListener("card-visibility-changed", () => changed.push(card.hidden));
"""  # noqa: E501


TODAY = LATE.date()  # the page's clock stands at LATE (opened)


def line(carrier: str = "dhl", **more: Any) -> dict[str, Any]:
    return {
        "carrier": carrier,
        "status": "announced",
        "day": TODAY.isoformat(),
        "day_latest": None,
        "from": None,
        "until": None,
        "overdue": False,
        "item": None,
        "pieces": None,
        "more": None,
        "sender": None,
        "maybe": False,
        "id": None,
    } | more


def opened(browser: Browser, reply: Any, *, language: str = "en") -> cards.Card:
    card = cards.open_card(browser, "parcels", None, size=(360, 780), touch=True, now=LATE)
    card.js("r => { window.reply = r; }", reply)
    card.page.add_script_tag(content=SERVICE)
    card.js("S('sensor.cave_parcels', '1')")
    card.js("c => mount('cave-parcels-card', c)", {"type": "custom:x", "language": language})
    card.wait(100)
    return card


def allowed(*lines: dict[str, Any]) -> dict[str, Any]:
    return {"ok": {"allowed": True, "parcels": list(lines)}}


def hidden(card: cards.Card) -> bool:
    return bool(card.js("card.hidden && card.getBoundingClientRect().height === 0"))


def rows(card: cards.Card) -> list[str]:
    return card.texts("li")


def test_the_named_person_sees_each_parcel(browser: Browser) -> None:
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    card = opened(
        browser,
        allowed(
            line(item="Blue Lamp…", more=1, sender="Amazon"),
            line("dpd", sender="Beispiel GmbH", day=tomorrow),
            line("hermes"),  # no text: the carrier is the heading
            line("amazon", item="Red Pot", pieces=2, maybe=True, day=None),
            line("ups", sender="EXAMPLE LTD", status="ready_for_pickup"),
        ),
    )

    assert not hidden(card)
    assert rows(card) == [
        "Blue Lamp… and 1 moreDHL · today",
        "Beispiel GmbHDPD · tomorrow",
        "Hermestoday",
        "maybe: 2 × Red PotAmazon",
        "EXAMPLE LTDUPS · ready for pickup",
    ]
    assert card.calls() == [("cave_parcels", "details", {}, False, True)]
    assert card.js("changed") == [False]
    assert card.js("card.connectedWhileHidden") is True
    quiet(card)


def test_it_speaks_german(browser: Browser) -> None:
    lines = (line(item="Lampe", more=2, maybe=True), line(item="Topf", more=1))
    card = opened(browser, allowed(*lines), language="de")
    assert rows(card) == [
        "vielleicht: Lampe und 2 weitereDHL · heute",
        "Topf und 1 weitererDHL · heute",
    ]
    assert card.text("h2") == "Details"


@pytest.mark.parametrize("language", ["en", "de"])
def test_two_parcels_of_one_carrier_are_told_apart(browser: Browser, language: str) -> None:
    past = TODAY - timedelta(days=2)
    out = {"status": "out_for_delivery"}
    lines = [
        line(id="1" * 16, **out, **{"from": "10:00", "until": "12:00"}),
        line(id="2" * 16, **out, **{"from": "14:00", "until": "16:00"}),
        line(id="3" * 16, until="18:00"),
        line(id="4" * 16),
        line(id="5" * 16, **out, day=None),
        line(id="6" * 16, day=past.isoformat(), overdue=True),
        line(id="7" * 16, day_latest=TODAY.isoformat(), until="<b>", **{"from": "x"}),
    ]
    card = opened(browser, allowed(*lines), language=language)
    day = f"{past:%d.%m}."
    weekday = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")[past.weekday()]
    said = {
        "en": [
            "today 10:00–12:00 · out for delivery",
            "today 14:00–16:00 · out for delivery",
            "today by 18:00",
            "today",
            "out for delivery",
            f"overdue, expected {past:%a} {day}",
            "by today",
        ],
        "de": [
            "heute 10:00–12:00 Uhr · in Zustellung",
            "heute 14:00–16:00 Uhr · in Zustellung",
            "heute bis 18:00 Uhr",
            "heute",
            "in Zustellung",
            f"überfällig, erwartet {weekday} {day}",
            "bis heute",
        ],
    }[language]
    got = {"en": "Got it", "de": "Hab ich"}[language]
    assert card.texts(".how") == said
    # A button is named by the same words, for a screen reader.
    assert labels(card) == [f"{got}: DHL, {when}" for when in said]
    quiet(card)


def test_for_everybody_else_and_after_an_error_it_takes_no_room_and_says_nothing(
    browser: Browser,
) -> None:
    for reply in (
        {"ok": {"allowed": False}},
        {"ok": {"allowed": False, "parcels": [line(item="Blue Lamp")]}},
        {"ok": None},
        {"ok": {"allowed": True, "parcels": "x"}},
        {"ok": {"allowed": True, "parcels": []}},
        {"error": True},
    ):
        card = opened(browser, reply)
        assert hidden(card), reply
        assert card.js("card.shadowRoot.querySelector('div').textContent") == ""
        assert card.js("changed") == []
        assert card.errors == []
        card.page.context.close()


def test_it_asks_again_only_when_the_entity_changes_and_takes_a_refusal(browser: Browser) -> None:
    card = opened(browser, allowed(line(item="Blue Lamp")))
    card.calls()
    for _ in range(3):
        card.js("push()")
    card.js("S('sensor.other', '1'); push()")
    assert card.calls() == []

    card.js("reply = {ok: {allowed: false}}")
    card.js("S('sensor.cave_parcels', '2'); push()")
    card.wait(100)
    assert len(card.calls()) == 1
    assert hidden(card)
    assert "Blue Lamp" not in card.js("card.shadowRoot.innerHTML")
    assert card.js("changed") == [False, True]


def test_the_answer_is_dropped_when_the_page_is_left(browser: Browser) -> None:
    card = opened(browser, allowed(line(item="Blue Lamp")))
    card.js("card.remove()")
    assert "Blue Lamp" not in card.js("card.shadowRoot.innerHTML")
    card.calls()
    card.js("S('sensor.cave_parcels', '2'); push()")
    card.wait(50)
    assert card.calls() == []  # nothing is asked while the page is away

    # An answer that comes after the page was left shows nothing.
    card.js("reply = 'later'; document.getElementById('host').append(card)")
    card.wait(50)
    assert len(card.calls()) == 1
    card.js("card.remove(); held.pop()({ok: {allowed: true, parcels: []}})")
    card.js("reply = 'later'; document.getElementById('host').append(card)")
    card.wait(50)
    card.js("card.remove()")
    card.js("p => held.pop()(p)", allowed(line(item="Late Thing")))
    card.wait(50)
    assert "Late Thing" not in card.js("card.shadowRoot.innerHTML")


def test_an_older_answer_does_not_replace_a_newer_one(browser: Browser) -> None:
    card = opened(browser, "later")
    card.js("S('sensor.cave_parcels', '2'); push()")
    card.wait(50)
    card.js("p => held[1](p)", allowed(line(item="Newer")))
    card.js("p => held[0](p)", allowed(line(item="Older")))
    card.wait(50)
    assert rows(card) == ["NewerDHL · today"]


def test_a_strangers_text_is_plain_text_and_nothing_else(browser: Browser) -> None:
    long = "L" * 79 + "…"
    hostile = [
        MARKUP,
        "[link](javascript:window.pwned=1)",
        "{{ states('person.alex') }}",
        "&lt;b&gt;",
        "שלום abc",
        long,
    ]
    card = opened(browser, allowed(*[line(item=text) for text in hostile], line(sender=MARKUP)))

    assert [row.removesuffix("DHL · today") for row in rows(card)] == [*hostile, MARKUP]
    assert card.js("window.pwned") is None
    assert card.js("all('img, a, b, script').length") == 0
    # Writing from right to left stays inside its own element.
    assert card.js("all('li bdi').length") == len(hostile) + 1
    assert card.js("document.documentElement.scrollWidth <= window.innerWidth")
    assert card.js(
        "all('li, .what, bdi').every(e => e.getBoundingClientRect().right <= window.innerWidth + 1)"
    )
    quiet(card)


# --- "Got it" (P12) ----------------------------------------------------------------------------

IDS = ("a" * 16, "b" * 16)
#: Longer than what counts as a double tap.
APART = 450


def two() -> dict[str, Any]:
    return allowed(
        line("hermes", id=IDS[0]),
        line("dpd", sender="Beispiel GmbH", id=IDS[1]),
        line("ups", status="delivered", id="c" * 16),
    )


def buttons(card: cards.Card) -> list[str]:
    return card.texts("button")


def press(card: cards.Card, index: int = 0, *, busy: bool = False) -> None:
    # A button that waits for its answer says so (aria-disabled), and Playwright would wait.
    card.page.locator("button").nth(index).tap(force=busy)


def done(card: cards.Card) -> list[tuple[Any, ...]]:
    return [call for call in card.calls() if call[1] == "done"]


def labels(card: cards.Card) -> list[str]:
    return list(card.js("all('button').map(b => b.getAttribute('aria-label'))"))


@pytest.mark.parametrize(
    ("language", "got", "sure"),
    [("en", "Got it", "Really? Tap again"), ("de", "Hab ich", "Wirklich? Noch mal tippen")],
)
def test_two_taps_take_a_parcel_off_with_one_call(
    browser: Browser, language: str, got: str, sure: str
) -> None:
    card = opened(browser, two(), language=language)
    today = "today" if language == "en" else "heute"
    assert buttons(card) == [got, got]  # none on the delivered one
    assert labels(card) == [f"{got}: Hermes, {today}", f"{got}: Beispiel GmbH, DPD · {today}"]
    card.calls()

    press(card, 1)
    assert buttons(card) == [got, sure]
    assert labels(card)[1].startswith(f"{sure}: Beispiel GmbH")
    assert card.js("card.shadowRoot.activeElement.dataset.id") == IDS[1]  # focus kept
    assert done(card) == []
    card.wait(APART)
    press(card, 1)
    card.wait(50)
    assert done(card) == [("cave_parcels", "done", {"parcel": IDS[1]}, False, None)]
    press(card, 1, busy=True)
    press(card, 1, busy=True)
    card.wait(50)
    assert done(card) == []  # asked once, however often it is tapped
    quiet(card)


def test_the_first_tap_expires_after_five_seconds(browser: Browser) -> None:
    card = opened(browser, two())
    card.page.clock.install()
    card.calls()
    press(card)
    card.page.clock.run_for(4900)
    assert buttons(card)[0] == "Really? Tap again"
    card.page.clock.run_for(200)
    assert buttons(card)[0] == "Got it"
    press(card)  # a first tap again
    assert buttons(card)[0] == "Really? Tap again"
    assert done(card) == []
    quiet(card)


def test_a_tap_on_another_parcel_asks_for_that_one_and_takes_nothing(browser: Browser) -> None:
    card = opened(browser, two())
    card.calls()
    press(card, 0)
    press(card, 1)
    assert buttons(card) == ["Got it", "Really? Tap again"]
    assert done(card) == []


def test_the_keyboard_works_and_the_focus_stays_when_the_list_is_asked_again(
    browser: Browser,
) -> None:
    card = opened(browser, two())
    card.calls()
    card.page.locator("button").nth(1).focus()
    card.page.keyboard.press("Enter")
    card.js("S('sensor.cave_parcels', '2'); push()")
    card.wait(APART)
    assert card.js("card.shadowRoot.activeElement.dataset.id") == IDS[1]
    card.page.keyboard.press("Space")
    card.wait(50)
    assert [call[2] for call in done(card)] == [{"parcel": IDS[1]}]


@pytest.mark.parametrize(
    ("language", "sentence"),
    [("en", "That did not work. Try again."), ("de", "Das hat nicht geklappt. Bitte noch einmal.")],
)
def test_a_refusal_says_so_and_gives_the_button_back(
    browser: Browser, language: str, sentence: str
) -> None:
    card = opened(browser, two(), language=language)
    got = buttons(card)[0]
    card.js("reply = {error: true}")
    press(card)
    card.wait(APART)
    press(card)
    card.wait(100)
    assert card.texts("[role=alert]") == [sentence]
    assert buttons(card)[0] == got
    assert card.js("all('button')[0].getAttribute('aria-disabled')") is None
    card.calls()
    press(card)  # the sentence goes and the two taps start over
    assert card.texts("[role=alert]") == []
    card.wait(APART)
    press(card)
    card.wait(50)
    assert len(done(card)) == 1
    assert card.errors == []


def test_a_double_tap_and_a_held_key_are_one_tap(browser: Browser) -> None:
    card = opened(browser, two())
    card.calls()
    card.js("all('button')[0].click(); all('button')[0].click()")
    card.wait(50)
    assert buttons(card)[0] == "Really? Tap again"
    assert done(card) == []

    card.page.locator("button").nth(1).focus()
    card.page.keyboard.down("Enter")
    card.wait(APART)  # a keyboard repeats after a while, later than a double tap
    card.page.keyboard.down("Enter")
    card.page.keyboard.down("Enter")
    card.page.keyboard.up("Enter")
    card.wait(50)
    assert buttons(card) == ["Got it", "Really? Tap again"]
    assert done(card) == []
    card.page.keyboard.press("Enter")
    card.wait(50)
    assert [call[2] for call in done(card)] == [{"parcel": IDS[1]}]


def test_a_card_that_is_configured_again_still_needs_two_taps(browser: Browser) -> None:
    card = opened(browser, two())
    card.js("card.setConfig({type: 'custom:x', language: 'en'}); push()")
    card.wait(100)
    card.calls()
    press(card)
    card.wait(APART)
    assert buttons(card)[0] == "Really? Tap again"
    assert done(card) == []
    press(card)
    card.wait(50)
    assert len(done(card)) == 1


def test_leaving_the_page_forgets_the_first_tap(browser: Browser) -> None:
    card = opened(browser, two())
    press(card)
    card.js("card.remove(); document.getElementById('host').append(card)")
    card.wait(100)
    assert buttons(card) == ["Got it", "Got it"]


def test_the_buttons_are_large_enough_on_a_phone_and_an_id_is_plain_text(
    browser: Browser,
) -> None:
    hostile = '"><img src=x onerror="window.pwned=1">'
    card = opened(
        browser,
        allowed(line(item="L" * 79 + "…", id=IDS[0]), line("dpd", sender=MARKUP, id=hostile)),
        language="de",
    )
    press(card)
    boxes = card.js(
        "all('button').map(b => { const r = b.getBoundingClientRect(); "
        "return [r.width, r.height, r.right]; })"
    )
    assert len(boxes) == 2
    assert all(width >= 44 and height >= 44 and right <= 360 for width, height, right in boxes)
    assert card.js("document.documentElement.scrollWidth <= window.innerWidth")
    assert card.js("all('img, script').length") == 0
    assert card.js("window.pwned") is None
    quiet(card)
