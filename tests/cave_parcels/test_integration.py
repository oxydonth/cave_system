"""The integration in Home Assistant, on the pinned IMAP actions (concept section 19)."""

import asyncio
import logging
import threading
import time
from collections.abc import Coroutine
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.imap import coordinator
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.cave_parcels import reader
from custom_components.cave_parcels.parser import CARRIERS, MAX_SOURCE, STATUSES

from . import messages as m
from .rig import CONFIG, PARCELS, SENSOR, Home, raw, server, write_applied

DOMAIN = "cave_parcels"
pytestmark = pytest.mark.usefixtures("socket_enabled")


@pytest.fixture
async def home(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Any:
    freezer.move_to(m.SENT + timedelta(hours=1))
    with server() as mailbox:
        yield Home(hass, mailbox)


async def test_parcels_from_the_folder_at_the_start(home: Home) -> None:
    home.server.folder = [raw(m.HERMES_TODAY), raw(m.DPD_ANNOUNCED)]
    await home.start()
    assert home.state == "2"
    assert home.attributes["mailbox"] == "ok"
    assert home.attributes["listed"] == 2
    assert home.attributes["parcels"][0] == {
        "carrier": "hermes",
        "status": "out_for_delivery",
        "day": "2026-04-13",
        "day_latest": None,
        "from": "14:00",
        "until": "16:00",
        "overdue": False,
        "unread": None,
    }


@pytest.mark.parametrize("arrive", [2, 5])
async def test_messages_of_one_event_are_all_read(home: Home, arrive: int) -> None:
    await home.start()
    numbers = [m.DHL_TODAY.changed(m.DHL_NUMBER, f"JJD{n:018d}") for n in range(arrive)]
    await home.arrive(*[raw(mail) for mail in numbers])
    assert home.state == str(arrive)


async def test_an_event_of_another_mailbox_reads_nothing(home: Home) -> None:
    await home.start()
    home.server.folder = [raw(m.DHL_TODAY)]
    home.set_count()
    home.hass.bus.async_fire("imap_content", {"entry_id": "another", "uid": "1"})
    await home.settle()
    assert home.state == "0"


async def test_a_stub_of_a_text_part_is_read_from_the_html(home: Home) -> None:
    stub = m.Mail(m.DHL, "Ihre Sendung kommt heute", "Ihr Programm zeigt kein HTML.")
    html = f"<html><body><p>Ihre Sendungsnummer</p><p>{m.DHL_NUMBER}</p></body></html>"
    home.server.folder = [raw(stub, html=html)]
    await home.start()
    assert home.listed() == [("dhl", "out_for_delivery")]


async def test_a_message_of_unknown_words_is_said_at_its_parcel(home: Home) -> None:
    """By its text or by its HTML part, at that parcel only, until a later message is understood."""
    await home.start()
    other = m.DHL_ANNOUNCED.changed(m.DHL_NUMBER, "JJD000000000000000002")
    await home.arrive(raw(m.DHL_ANNOUNCED), raw(other))

    def said() -> list[str | None]:
        return sorted((line["unread"] for line in home.attributes["parcels"]), key=str)

    assert said() == [None, None]
    later = replace(m.DHL_LETTERBOX, sent=m.SENT + timedelta(minutes=10))
    await home.arrive(raw(later.changed("im Briefkasten", "auf dem Mars")))
    assert said() == [None, "dhl"]
    assert home.listed() == [("dhl", "announced"), ("dhl", "announced")]
    html = "<html><body><p>Nummer</p><p>JJD000000000000000002</p></body></html>"
    stub = m.Mail(m.DHL_DONE, "Neues", "Ihr Programm zeigt kein HTML.", later.sent)
    await home.arrive(raw(stub, html=html))
    assert said() == ["dhl", "dhl"]
    await home.arrive(raw(replace(m.DHL_TODAY, sent=m.SENT + timedelta(minutes=20))))
    assert said() == [None, "dhl"]


@pytest.mark.parametrize("words", ["Nur ein Bild", "Fragen? 02280000000001"])
async def test_the_text_names_the_parcel_and_the_html_does_not(home: Home, words: str) -> None:
    await home.start()
    await home.arrive(raw(m.DHL_ANNOUNCED))
    text = m.Mail(m.DHL, "Neues", f"Zu {m.DHL_NUMBER}", m.SENT + timedelta(minutes=10))
    await home.arrive(raw(text, html=f"<html><body><p>{words}</p></body></html>"))
    assert home.attributes["parcels"][0]["unread"] == "dhl"


async def test_the_html_is_understood_though_the_text_names_the_parcel(home: Home) -> None:
    await home.start()
    text = m.Mail(m.DHL, "Neues", f"Zu {m.DHL_NUMBER}")
    html = (
        "<html><body><p>Ihre Sendung wird Ihnen heute zugestellt.</p>"
        f"<p>Ihre Sendungsnummer</p><p>{m.DHL_NUMBER}</p></body></html>"
    )
    await home.arrive(raw(text, html=html))
    assert home.listed() == [("dhl", "out_for_delivery")]


async def test_one_not_understood_and_dated_ahead_has_the_time_of_its_reading(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    await home.start()
    await home.arrive(raw(m.DHL_ANNOUNCED))
    ahead = m.Mail(m.DHL, "Neues", f"Zu {m.DHL_NUMBER}", m.SENT + timedelta(days=1))
    await home.arrive(raw(ahead))
    assert home.attributes["parcels"][0]["unread"] == "dhl"
    freezer.tick(timedelta(hours=2))
    await home.arrive(raw(replace(m.DHL_TODAY, sent=m.SENT + timedelta(hours=2))))
    assert home.attributes["parcels"][0]["unread"] is None


async def test_what_a_message_says_is_worked_out_away_from_the_event_loop(
    home: Home, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its text and its HTML part, also one of the most that is read; the list is as ever."""
    threads: list[tuple[str, int]] = []

    def watched(name: str) -> None:
        real = getattr(reader, name)

        def called(*args: Any, **kwargs: Any) -> Any:
            threads.append((name, threading.get_ident()))
            return real(*args, **kwargs)

        monkeypatch.setattr(reader, name, called)

    for name in ("digest", "parse", "decode_part"):
        watched(name)
    stub = m.Mail(m.DHL, "Ihre Sendung kommt heute", "Ihr Programm zeigt kein HTML.")
    html = f"<p>Ihre Sendungsnummer</p><p>{m.DHL_NUMBER}</p>" + "<i> </i>\n" * (MAX_SOURCE // 9)
    home.server.folder = [raw(m.HERMES_TODAY), raw(stub, html=html)]
    await home.start()
    assert home.state == "2"
    assert [name for name, _ in threads] == [
        *("digest", "parse", "decode_part", "parse"),
        *("digest", "parse"),
    ]
    assert threading.get_ident() not in {thread for _, thread in threads}


MALFORMED = {
    "unknown charset": raw(m.DHL_TODAY).replace(b'charset="utf-8"', b'charset="x-SECRET"'),
    "broken base64 in the subject": raw(m.DHL_TODAY).replace(
        b"Subject: ", b"Subject: =?utf-8?b?SECRET=a?= "
    ),
    "bad utf-8 in the subject": raw(m.DHL_TODAY).replace(
        b"Subject: ", b"Subject: =?utf-8?b?/v7+U0VDUkVU?= "
    ),
}


@pytest.mark.parametrize("name", MALFORMED)
async def test_a_malformed_message_makes_the_real_fetch_raise(home: Home, name: str) -> None:
    """The cases below are only worth something while Home Assistant's parser cannot take them."""
    await home.start()
    home.server.folder = [MALFORMED[name]]
    with pytest.raises(Exception) as caught:  # noqa: PT011
        await home.hass.services.async_call(
            "imap",
            "fetch",
            {"entry": home.entry.entry_id, "uid": "1"},
            blocking=True,
            return_response=True,
        )
    assert type(caught.value).__name__ != "ServiceValidationError"


@pytest.mark.parametrize("name", MALFORMED)
async def test_a_malformed_message_is_left_out_alone(
    home: Home, name: str, caplog: pytest.LogCaptureFixture
) -> None:
    await home.start()
    caplog.set_level(logging.DEBUG, logger="custom_components.cave_parcels")
    other = [m.DHL_TODAY.changed(m.DHL_NUMBER, f"JJD{n:018d}") for n in range(4)]
    await home.arrive(raw(other[0]), raw(other[1]), MALFORMED[name], raw(other[2]), raw(other[3]))
    assert (home.state, home.attributes["mailbox"]) == ("4", "ok")
    ours = [r.getMessage() for r in caplog.records if "cave_parcels" in r.name]
    assert ours
    assert not any("SECRET" in line or m.DHL_NUMBER in line for line in ours)


@pytest.mark.parametrize(
    "mail",
    [
        m.Mail("shop@example.org", "Buy SECRET", "SECRET " + m.DHL_NUMBER),
        m.DHL_TODAY.changed("Amazon", "<script>SECRET</script>"),
        m.HERMES_ANNOUNCED.changed("Beispielshop", "<b>SECRET</b>"),
        m.Mail(m.DHL, "SECRET", "SECRET " * 150_000),
    ],
    ids=["a stranger", "markup in the subject", "markup in the shop's name", "1 MB"],
)
async def test_no_foreign_text_reaches_the_entity_or_the_log(
    home: Home, mail: m.Mail, caplog: pytest.LogCaptureFixture
) -> None:
    await home.start()
    caplog.set_level(logging.INFO)
    await home.arrive(raw(mail))
    assert "SECRET" not in str(home.attributes)
    assert not [r for r in caplog.records if "SECRET" in r.getMessage()]
    values = {line[key] for line in home.attributes["parcels"] for key in ("carrier", "status")}
    assert values <= {*CARRIERS, *STATUSES}
    assert m.DHL_NUMBER not in str(home.attributes)


async def test_the_list_holds_its_vocabulary_only(home: Home) -> None:
    home.server.folder = [raw(m.DHL_TODAY), raw(m.AMAZON_OUT), raw(m.UPS_TOMORROW)]
    await home.start()
    for line in home.attributes["parcels"]:
        assert set(line) == {
            *("carrier", "status", "day", "day_latest", "from", "until", "overdue", "unread"),
        }
        assert line["carrier"] in CARRIERS
        assert line["status"] in STATUSES


async def test_only_the_two_fetch_actions_are_called(home: Home) -> None:
    """P1: nothing is marked, moved or deleted, and nothing else is called."""
    stub = m.Mail(m.DHL, "Ihre Sendung kommt heute", "Kein HTML.")
    html = f"<html><body><p>Ihre Sendungsnummer {m.DHL_NUMBER}</p></body></html>"
    called: list[str] = []
    original = home.hass.services.async_call

    async def call(domain: str, service: str, *args: Any, **kwargs: Any) -> Any:
        if domain != DOMAIN:
            called.append(f"{domain}.{service}")
        return await original(domain, service, *args, **kwargs)

    with patch.object(type(home.hass.services), "async_call", lambda _self, *a, **k: call(*a, **k)):
        await home.start()
        await home.arrive(raw(stub, html=html), raw(m.DPD_TODAY))
        await home.reload()
    assert set(called) == {"imap.fetch", "imap.fetch_part"}
    assert {parts for _, parts in home.server.commands} == {"BODY.PEEK[]"}


async def test_the_mailbox_that_does_not_answer_keeps_the_list(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    home.server.folder = [raw(m.DHL_TODAY)]
    await home.start()
    home.server.down = True
    await home.arrive(raw(m.DPD_TODAY))
    assert (home.state, home.attributes["mailbox"]) == ("1", "unreachable")
    since = home.attributes["mailbox_since"]
    assert since is not None
    home.server.down = False
    # It is made again, without an event.
    freezer.tick(timedelta(minutes=6))
    async_fire_time_changed(home.hass)
    await home.settle()
    assert (home.state, home.attributes["mailbox"]) == ("2", "ok")
    assert home.attributes["mailbox_since"] is None


async def test_the_mailbox_after_three_refused_logins(home: Home) -> None:
    """The IMAP integration then refuses its actions without asking the server (2026.12.4)."""
    home.server.folder = numbered(1)
    await home.start()
    home.entry.runtime_data.auth_errors = 3
    asked = len(home.server.commands)
    await home.arrive(*numbered(2)[1:])
    assert (home.state, home.attributes["mailbox"]) == ("1", "unreachable")
    assert len(home.server.commands) == asked
    # Signed in again: the entry is loaded anew, and nothing was lost.
    home.entry.runtime_data.auth_errors = 0
    await home.reload()
    assert (home.state, home.attributes["mailbox"]) == ("2", "ok")


async def test_the_mailbox_unreachable_at_the_start(home: Home) -> None:
    home.server.down = True
    home.server.folder = [raw(m.DHL_TODAY)]
    await home.start()
    assert (home.state, home.attributes["mailbox"]) == ("0", "unreachable")


async def test_a_first_start_that_failed_is_still_a_first_start(
    home: Home, freezer: FrozenDateTimeFactory, caplog: pytest.LogCaptureFixture
) -> None:
    home.server.folder = [raw(m.DHL_TODAY.changed(m.DHL_NUMBER, f"JJD{n:018d}")) for n in range(40)]
    home.server.down = True
    await home.start()
    home.server.down = False
    freezer.tick(timedelta(minutes=5, seconds=1))
    async_fire_time_changed(home.hass)
    await home.settle()
    assert home.state == "30"
    assert "older ones are not" in caplog.text


async def test_the_sensor_unavailable_and_back(home: Home) -> None:
    await home.start()
    home.set_count("unavailable")
    await home.settle()
    assert home.attributes["mailbox"] == "unreachable"
    home.server.folder = [raw(m.DHL_TODAY)]
    home.set_count()
    await home.settle()
    assert (home.state, home.attributes["mailbox"]) == ("1", "ok")


async def test_it_reads_once_an_hour(home: Home, freezer: FrozenDateTimeFactory) -> None:
    await home.start()
    home.server.folder = [raw(m.DHL_TODAY)]
    home.set_count()  # no event
    await home.settle()
    assert home.state == "0"
    freezer.tick(timedelta(hours=1, seconds=1))
    async_fire_time_changed(home.hass)
    await home.settle()
    assert home.state == "1"


async def test_a_delivered_parcel_leaves_at_midnight(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    home.server.folder = [raw(m.DHL_DELIVERED)]
    await home.start()
    assert home.listed() == [("dhl", "delivered")]
    assert home.state == "0"
    freezer.move_to(m.SENT + timedelta(days=1) - timedelta(hours=9, minutes=29))  # 00:01
    async_fire_time_changed(home.hass)
    await home.settle()
    assert home.listed() == []


async def test_midnight_after_the_clock_was_put_back(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    """The timer at midnight waits after the correction for the night the wrong clock expected
    (issue #255); the hourly reading of the mailbox shows the list anew without it."""
    freezer.move_to(m.SENT + timedelta(days=10))
    await home.start()
    freezer.move_to(m.SENT + timedelta(hours=1))
    await home.arrive(raw(m.DHL_DELIVERED))
    assert home.listed() == [("dhl", "delivered")]
    freezer.move_to(m.SENT + timedelta(days=1) - timedelta(hours=9, minutes=29))  # 00:01
    async_fire_time_changed(home.hass, fire_all=True)
    await home.settle()
    assert home.listed() == []


async def test_a_restart_keeps_the_list_and_reads_nothing_twice(home: Home) -> None:
    home.server.folder = [raw(m.DHL_TODAY), raw(m.DPD_TODAY), raw(m.HERMES_TODAY)]
    await home.start()
    (entry,) = home.hass.config_entries.async_entries(DOMAIN)
    home.server.commands.clear()
    assert await home.hass.config_entries.async_reload(entry.entry_id)
    await home.settle()
    assert home.state == "3"
    assert [uid for uid, _ in home.server.commands] == ["3", "2", "1"]


async def test_the_store_holds_numbers_and_the_hashes(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    home.server.folder = [raw(m.DHL_TODAY)]
    await home.start()
    (entry,) = home.hass.config_entries.async_entries(DOMAIN)
    assert await home.hass.config_entries.async_unload(entry.entry_id)
    data = hass_storage[DOMAIN]["data"]
    assert data["records"][0]["number"] == m.DHL_NUMBER
    assert len(data["hashes"]) == 1
    assert m.DHL_TODAY.subject not in str(data)


@pytest.mark.parametrize(
    ("data", "issue"),
    [
        ({"search": "UnSeen UnDeleted", "enable_push": False}, "imap_settings"),
        ({"search": "ALL", "enable_push": True}, "imap_settings"),
        ({"search": "ALL"}, "imap_settings"),
    ],
)
async def test_other_imap_settings_raise_a_repair_issue(
    home: Home, data: dict[str, Any], issue: str
) -> None:
    home.entry = type(home.entry)(domain="imap", data=data, state=home.entry.state)
    home.server.folder = [raw(m.DHL_TODAY)]
    await home.start()
    registry = ir.async_get(home.hass)
    assert registry.async_get_issue(DOMAIN, issue) is not None
    # Without the search ALL the sensor's number is not the newest message's: nothing is read.
    assert home.state == ("1" if data["search"] == "ALL" else "0")


async def test_the_right_settings_raise_none(home: Home) -> None:
    await home.start()
    assert not [i for i in ir.async_get(home.hass).issues if i[0] == DOMAIN]


async def test_a_mailbox_that_is_no_imap_sensor_raises_a_repair_issue(home: Home) -> None:
    await home.start(config="version: 1\nmailbox: sensor.something_else\n")
    registry = ir.async_get(home.hass)
    assert registry.async_get_issue(DOMAIN, "mailbox_not_imap") is not None
    assert home.attributes["mailbox"] == "unreachable"
    assert home.server.commands == []


async def test_without_the_file_there_is_nothing(home: Home) -> None:
    home.server.folder = [raw(m.DHL_TODAY)]
    await home.start(config=None)
    assert home.hass.states.get(PARCELS) is None
    assert home.server.commands == []
    assert not [i for i in ir.async_get(home.hass).issues if i[0] == DOMAIN]


async def test_taking_the_file_away_removes_the_entity(home: Home) -> None:
    await home.start()
    write_applied(home.hass, None)
    await home.reload()
    assert home.hass.states.get(PARCELS) is None


async def test_an_invalid_file_is_a_repair_issue_and_a_failed_reload(home: Home) -> None:
    await home.start()
    write_applied(home.hass, "version: 9\n")
    with pytest.raises(Exception, match="not valid"):
        await home.reload()
    assert home.hass.states.get(PARCELS) is not None  # the running configuration stays
    (entry,) = home.hass.config_entries.async_entries(DOMAIN)
    assert await home.hass.config_entries.async_reload(entry.entry_id)
    assert ir.async_get(home.hass).async_get_issue(DOMAIN, "applied_file_invalid") is not None
    write_applied(home.hass, CONFIG + "forget_after: 5\n")
    assert await home.hass.config_entries.async_reload(entry.entry_id)
    assert ir.async_get(home.hass).async_get_issue(DOMAIN, "applied_file_invalid") is None


async def test_reload_needs_an_administrator(home: Home, hass_read_only_user: Any) -> None:
    from homeassistant.core import Context

    await home.start()
    with pytest.raises(Unauthorized):
        await home.hass.services.async_call(
            DOMAIN, "reload", blocking=True, context=Context(user_id=hass_read_only_user.id)
        )


async def test_the_entitys_list_is_not_recorded(home: Home) -> None:
    await home.start()
    entity = home.hass.data["entity_components"]["sensor"].get_entity(PARCELS)
    assert "parcels" in entity._Entity__combined_unrecorded_attributes


async def test_the_mailbox_name_is_in_no_issue(home: Home) -> None:
    await home.start(config="version: 1\nmailbox: sensor.parcel_mailbox_nowhere\n")
    issues = [i for key, i in ir.async_get(home.hass).issues.items() if key[0] == DOMAIN]
    assert issues
    assert not any("nowhere" in str(i.translation_placeholders) for i in issues)
    assert SENSOR not in str([i.translation_placeholders for i in issues])


def numbered(count: int) -> list[bytes]:
    return [raw(m.DHL_TODAY.changed(m.DHL_NUMBER, f"JJD{n:018d}")) for n in range(count)]


async def time_passing(
    home: Home, freezer: FrozenDateTimeFactory, work: Coroutine[Any, Any, None]
) -> None:
    """Do ``work``; the frozen clock, the event loop's included, moves only while the mailbox owes
    an answer. Moving it while a thread works would bring the next retry on a slow machine."""
    task = asyncio.ensure_future(work)
    for _ in range(100_000):
        if task.done():
            break
        if home.server.at_once:
            freezer.tick(timedelta(seconds=1))
        else:
            time.sleep(0.0005)  # noqa: ASYNC251 - a thread's turn; the loop's clock stands still
        await asyncio.sleep(0)
    assert task.done()
    await task


async def test_an_action_that_does_not_answer_is_the_mailbox_unreachable(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    home.server.folder = numbered(1)
    home.server.silent = {1}
    await time_passing(home, freezer, home.start())
    assert (home.state, home.attributes["mailbox"]) == ("0", "unreachable")


async def test_a_message_that_never_answers_is_left_out_after_three_steps(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    home.server.folder = numbered(3)
    home.server.silent = {2}
    await time_passing(home, freezer, home.start())

    async def retry() -> None:
        freezer.tick(timedelta(minutes=5, seconds=1))
        async_fire_time_changed(home.hass)
        await home.settle()

    for _ in range(3):
        assert home.state == "0"
        await time_passing(home, freezer, retry())
    assert (home.state, home.attributes["mailbox"]) == ("2", "ok")


async def test_the_next_try_comes_after_five_minutes_and_not_before(
    home: Home, freezer: FrozenDateTimeFactory
) -> None:
    home.server.folder = numbered(1)
    home.server.silent = {1}
    await time_passing(home, freezer, home.start())
    home.server.silent.clear()
    tried = len(home.server.commands)
    freezer.tick(timedelta(minutes=4))
    async_fire_time_changed(home.hass)
    await home.settle()
    assert (len(home.server.commands), home.attributes["mailbox"]) == (tried, "unreachable")
    freezer.tick(timedelta(minutes=1, seconds=1))
    async_fire_time_changed(home.hass)
    await home.settle()
    assert (home.state, home.attributes["mailbox"]) == ("1", "ok")


async def test_steps_never_overlap_and_a_request_during_one_is_not_lost(home: Home) -> None:
    await home.start()
    home.server.folder = numbered(1)
    home.set_count()
    home.server.gate = asyncio.Event()

    def announce() -> None:
        home.hass.bus.async_fire("imap_content", {"entry_id": home.entry.entry_id, "uid": "1"})

    announce()
    async with asyncio.timeout(5):
        await home.server.fetching.wait()
    # A second message and its event while the first is still being fetched.
    home.server.folder = numbered(2)
    home.set_count()
    announce()
    for _ in range(20):
        await asyncio.sleep(0)
    home.server.gate.set()
    await home.settle()
    assert home.state == "2"
    assert home.server.most_at_once == 1


async def test_one_unreadable_record_reads_the_folder_again(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    home.server.folder = numbered(2)
    await home.start()
    (entry,) = home.hass.config_entries.async_entries(DOMAIN)
    assert await home.hass.config_entries.async_unload(entry.entry_id)
    hass_storage[DOMAIN]["data"]["records"][0] = {"carrier": "nobody"}
    assert await home.hass.config_entries.async_setup(entry.entry_id)
    await home.settle()
    assert home.state == "2"


async def test_a_full_list_is_said_once_without_content(
    home: Home, caplog: pytest.LogCaptureFixture
) -> None:
    with patch("custom_components.cave_parcels.ledger.MAX_LISTED", 3):
        home.server.folder = numbered(6)
        await home.start()
    assert home.state == "3"
    said = [r.getMessage() for r in caplog.records if "is full" in r.getMessage()]
    assert len(said) == 1
    assert "JJD" not in said[0]


async def test_the_list_is_worked_out_once_per_state(home: Home) -> None:
    await home.start()
    runtime = home.hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    with patch.object(runtime, "lines", wraps=runtime.lines) as lines:
        await home.arrive(raw(m.DHL_TODAY))
    assert lines.call_count == 1


def _the_line_and_the_logger_block() -> tuple[str, str]:
    source = Path(coordinator.__file__).read_text(encoding="utf-8")
    text = Path("homeassistant/configuration.yaml").read_text(encoding="utf-8")
    return source, text[text.index("\nlogger:") + 1 :].split("\n\n")[0]


async def test_a_mail_too_large_for_an_event_is_not_logged(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """The line is Home Assistant's own, with sender and subject; configuration.yaml drops it."""
    source, block = _the_line_and_the_logger_block()
    assert '"Custom imap_content event skipped, size (%s) exceeds "' in source
    logger = logging.getLogger("homeassistant.components.imap.coordinator")
    before = list(logger.filters)
    try:
        assert await async_setup_component(hass, "logger", yaml.safe_load(block))
        logger.warning(
            "Custom imap_content event skipped, size (%s) exceeds the maximal event size "
            "(%s), sender: %s, subject: %s",
            40000,
            32168,
            "someone@example.org",
            "SECRET",
        )
        logger.warning("Authentication failed, retrying")
    finally:
        logger.filters[:] = before
    assert "SECRET" not in caplog.text
    assert "Authentication failed" in caplog.text
