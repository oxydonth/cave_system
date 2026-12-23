"""The month card in a browser (work package 84), at a phone's and a tablet's size.

It needs a browser as ``test_cards_browser.py`` does. ``CAVE_MONTH_PICTURES`` is a folder to keep
a picture of each size and language in.
"""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser

from tests.e2e import month_browser as month
from tests.e2e.test_cards_browser import MARKUP, browser, quiet

__all__ = ["browser"]

SIZES = [(360, 780), (820, 1180)]
# Every element whose text is wider than itself, or that reaches out of the card.
CUT = """() => { const out = []; const host = card.shadowRoot.querySelector('.p').getBoundingClientRect();
  for (const e of card.shadowRoot.querySelectorAll('h1,h2,h3,button,span,b,div,p,small')) {
    const r = e.getBoundingClientRect(); if (!r.width) continue;
    if (r.right > host.right + 1 || r.left < host.left - 1) out.push('outside ' + e.className + ' ' + e.textContent.slice(0, 40));
    else if (e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).display !== 'inline') out.push('cut ' + e.tagName + ' ' + e.textContent.slice(0, 40));
  } return out; }"""  # noqa: E501


def opened(browser: Browser, replies: Any = None, lang: str = "en", **options: Any) -> Any:
    size = options.pop("size", (360, 780))
    config = options.pop("config", month.config())
    return month.open_month(
        browser, replies or month.answers(lang), config, size=size, language=lang, **options
    )


def body(card: Any) -> str:
    return card.text(".p")


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("language", ["en", "de"])
def test_nothing_is_cut_and_nothing_scrolls_sideways(
    browser: Browser, size: tuple[int, int], language: str
) -> None:
    card = opened(browser, lang=language, size=size)

    assert card.js(CUT) == []
    assert card.js("document.documentElement.scrollWidth <= window.innerWidth")
    small = card.js(
        "all('button').map(b => b.getBoundingClientRect()).filter(r => r.height < 43.5).length"
    )
    assert small == 0
    for heading in ("Heating", "Rooms") if language == "en" else ("Heizen", "Räume"):
        assert heading in card.texts("h2")
    quiet(card)
    if folder := os.environ.get("CAVE_MONTH_PICTURES"):
        height = card.js("card.shadowRoot.querySelector('.p').scrollHeight")
        card.page.set_viewport_size({"width": size[0], "height": height + 60})
        card.page.screenshot(path=Path(folder) / f"month-{language}-{size[0]}.png")


def test_it_asks_the_three_services_once_and_does_not_poll(browser: Browser) -> None:
    card = opened(browser, clock=True)

    assert sorted(card.calls()) == [
        ("cave_costs", "month", {}),
        ("cave_heating", "month", {}),
        ("cave_laundry", "month", {}),
    ]
    card.page.clock.run_for(3_600_000)
    for _ in range(5):
        card.js("push()")
    assert card.calls() == []
    card.js("card.remove(); document.getElementById('host').append(card)")
    assert len(card.calls()) == 3  # a visit asks anew
    quiet(card)


def test_without_costs_and_laundry_only_the_heating_is_asked(browser: Browser) -> None:
    card = opened(browser, config=month.config(costs=False, laundry=False))

    assert [call[0] for call in card.calls()] == ["cave_heating"]
    assert "Measured devices" not in body(card)
    assert "Laundry" not in body(card)
    assert "Costs \u203a" not in body(card)


def test_an_arrow_asks_for_the_month_before_and_not_before_the_first(browser: Browser) -> None:
    card = opened(browser)
    card.calls()

    card.page.locator("cave-month-card [data-month='-1']").click()
    card.wait(100)

    assert sorted(card.calls()) == [
        (domain, "month", {"month": "2026-01"})
        for domain in ("cave_costs", "cave_heating", "cave_laundry")
    ]
    first = month.answers()
    for reply in first.values():
        reply["ok"]["first"] = "2026-02"
    fresh = opened(browser, first)
    assert fresh.js("sr(\"[data-month='-1']\").disabled")


def test_the_year_before_is_offered_only_where_there_is_one(browser: Browser) -> None:
    card = opened(browser)
    card.page.locator("cave-month-card [data-compare='year']").click()
    assert "Feb 2025" in body(card)

    without = month.answers()
    for reply in without.values():
        reply["ok"]["ranges"]["year"] = {"first": None, "last": None, "days": 0}
    assert opened(browser, without).js("sr('[data-compare]') === null")


@pytest.mark.parametrize(
    ("language", "words"),
    [("en", "No data for this month."), ("de", "Keine Daten für diesen Monat.")],
)
def test_a_month_without_data(browser: Browser, language: str, words: str) -> None:
    replies = {d: {"error": "month_before"} for d in ("cave_heating", "cave_costs", "cave_laundry")}

    card = opened(browser, replies, lang=language)

    assert words in body(card)
    assert "Loading" not in body(card)
    assert "Wird geladen" not in body(card)


def test_a_failing_service_leaves_the_other_parts_and_offers_another_try(
    browser: Browser,
) -> None:
    replies = month.answers()
    replies["cave_costs"] = {"error": "unknown"}
    card = opened(browser, replies)

    assert "These figures could not be read." in body(card)
    assert "Washer" in body(card)
    card.calls()
    card.page.locator("cave-month-card [data-retry]").first.click()
    assert [call[0] for call in card.calls()] == ["cave_heating", "cave_costs", "cave_laundry"]


def test_a_service_that_never_answers_ends_in_a_sentence_and_not_in_loading(
    browser: Browser,
) -> None:
    replies = month.answers()
    replies["cave_heating"] = "never"
    card = opened(browser, replies, clock=True)
    assert "Loading" in body(card)

    card.page.clock.run_for(31_000)

    assert "Loading" not in body(card)
    assert "These figures could not be read." in body(card)


def test_an_answer_for_a_month_no_longer_shown_is_dropped(browser: Browser) -> None:
    card = opened(browser)
    late = copy.deepcopy(month.answers())
    card.js("window.delay = 400")
    card.js("card._asked = '2026-01'; card._load()")
    late["cave_laundry"]["ok"]["machines"][0]["name"] = "Second answer"
    card.js("window.delay = 10")
    card.js("r => { window.replies = r; card._asked = '2026-02'; card._load(); }", late)
    card.wait(700)

    assert "Second answer" in body(card)


def test_names_and_sentences_with_markup_are_shown_as_text(browser: Browser) -> None:
    replies = month.answers()
    replies["cave_heating"]["ok"]["climate"][0]["name"] = MARKUP
    replies["cave_heating"]["ok"]["heat"]["rooms"][0]["name"] = MARKUP
    replies["cave_heating"]["ok"]["windows"][0]["names"] = [MARKUP]
    replies["cave_costs"]["ok"]["devices"][0]["name"] = MARKUP
    replies["cave_costs"]["ok"]["notes"] = [MARKUP]
    replies["cave_laundry"]["ok"]["machines"][0]["name"] = MARKUP

    card = opened(browser, replies)

    assert not card.js("!!sr('img')")
    assert not card.js("!!window.pwned")
    assert MARKUP in body(card)
    quiet(card)


@pytest.mark.parametrize("broken", [{"ranges": 1}, {"ranges": {}}, {"climate": 3}])
def test_an_answer_of_another_shape_leaves_a_sentence_and_no_half_page(
    browser: Browser, broken: dict[str, Any]
) -> None:
    replies = month.answers()
    replies["cave_heating"]["ok"].update(broken)

    card = opened(browser, replies)

    assert "These figures could not be read." in body(card)


def test_a_room_and_the_costs_link_go_to_the_heating_dashboard_only(browser: Browser) -> None:
    card = opened(browser)
    card.page.locator("cave-month-card h3 button").first.click()
    card.page.locator("cave-month-card .link[data-go]").click()
    assert card.js("locations") == ["/cave-heating/living-room", "/cave-heating/costs"]

    away = month.config(costs_page="/config/dashboard")
    away["rooms"][0]["page"] = "https://example.invalid/"
    foreign = opened(browser, config=away)
    foreign.page.locator("cave-month-card h3 button").first.click()
    foreign.page.locator("cave-month-card .link[data-go]").click()
    assert foreign.js("locations") == []


def test_the_configurations_language_wins_over_the_profiles(browser: Browser) -> None:
    card = opened(browser, config=month.config("de"))

    assert "Heizen" in card.texts("h2")


def test_every_word_is_in_both_languages(browser: Browser) -> None:
    card = opened(browser)

    assert card.js("Object.keys(TEXT.en).sort()") == card.js("Object.keys(TEXT.de).sort()")


def test_every_reason_for_no_comparison_has_words(browser: Browser) -> None:
    card = opened(browser)
    reasons = {"unknown", "few_days", "gaps", "zero", "basis", "base_share", "held", "changed",
               "source", "incomplete"}  # fmt: skip

    assert {f"why_{r}" for r in reasons} <= set(card.js("Object.keys(TEXT.en)"))


def test_a_tap_on_a_day_says_its_values_and_a_day_not_known(browser: Browser) -> None:
    card = opened(browser)

    card.page.locator("cave-month-card .hit[data-day='3']").click()
    assert "3 Feb" in card.text(".read")
    assert "h" in card.text(".read")
    card.page.locator("cave-month-card .hit[data-day='17']").click()
    assert "not known" in card.text(".read")
    assert " 0.0 h" not in card.text(".read")


def test_missing_days_are_named_and_a_value_not_known_is_never_off(browser: Browser) -> None:
    card = opened(browser)

    assert "26 of 28 days" in body(card)
    assert " off" not in body(card).lower().replace("of ", "")
