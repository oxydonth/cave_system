"""The card of what is in the parcels (work package 92) in a browser, at a phone's size.

It needs a browser as ``test_cards_browser.py`` does. The stub's service answers what a test puts
in ``window.reply``: ``{"ok": answer}``, ``{"error": true}`` or ``"later"``, which
``window.answer()`` then sends.
"""

# ruff: noqa: RUF001 (the typographic quotes are the items' own)

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from playwright.sync_api import Browser

from tests.e2e import cards_browser as cards
from tests.e2e.test_cards_browser import MARKUP, browser, quiet

__all__ = ["browser"]

TODAY = date.today()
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
    } | more


def opened(browser: Browser, reply: Any, *, language: str = "en") -> cards.Card:
    card = cards.open_card(browser, "parcels", None, size=(360, 780), touch=True)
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


def test_the_named_person_sees_each_parcel_that_has_a_text(browser: Browser) -> None:
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    card = opened(
        browser,
        allowed(
            line(item="Blue Lamp…", more=1, sender="Amazon"),
            line("dpd", sender="Beispiel GmbH", day=tomorrow),
            line("hermes"),  # no text: not listed
            line("amazon", item="Red Pot", pieces=2, maybe=True, day=None),
            line("ups", sender="EXAMPLE LTD", status="ready_for_pickup"),
        ),
    )

    assert not hidden(card)
    assert rows(card) == [
        "Blue Lamp… and 1 moreDHL · today",
        "Beispiel GmbHDPD · tomorrow",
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
    assert card.text("h2") == "Was drin ist"


def test_for_everybody_else_and_after_an_error_it_takes_no_room_and_says_nothing(
    browser: Browser,
) -> None:
    for reply in (
        {"ok": {"allowed": False}},
        {"ok": {"allowed": False, "parcels": [line(item="Blue Lamp")]}},
        {"ok": None},
        {"ok": {"allowed": True, "parcels": "x"}},
        {"ok": {"allowed": True, "parcels": [line("hermes")]}},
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
