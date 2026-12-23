"""The reader of the city's form against an invented form on this machine (rule T10)."""

from __future__ import annotations

import asyncio
import contextlib
import gzip
import logging
import ssl
import time
import zlib
from collections.abc import Callable
from datetime import date
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_bins import form as f
from custom_components.cave_bins.ics import CalendarError, read
from custom_components.cave_bins.schema import Form, load_text

from . import city
from .calendars import ADDRESS_PARTS, CONFIG, event, usual

TODAY = date(2030, 3, 1)
CALENDAR = usual(TODAY)
MEGABYTE = 1024 * 1024
Serve = Callable[[city.City], city.City]


def form_of(found: city.City, **values: str) -> Form:
    return Form(found.url, **{"street": city.STREET, "house_number": city.HOUSE, **values})


@pytest.fixture
def town(serve: Serve) -> city.City:
    return serve(city.City(CALENDAR))


async def ask(town: city.City, authority: city.Authority, **values: str) -> bytes:
    return await f.fetch(form_of(town, **values), authority.trusted())


async def failure(town: city.City, authority: city.Authority, **values: str) -> f.FormError:
    with pytest.raises(f.FormError) as found:
        await ask(town, authority, **values)
    return found.value


async def test_the_calendar_is_taken_in_five_steps(
    town: city.City, authority: city.Authority
) -> None:
    assert await ask(town, authority) == CALENDAR
    assert town.steps() == ["first", "streets", "address", "calendar"]
    first, streets, address, calendar = town.requests
    assert first.query == "SubmitAction=wasteDisposalServices"
    assert {request.path for request in town.requests} == {city.PATH}
    assert streets.query == address.query == calendar.query == ""
    assert streets.form()["Ort"] == "Z"
    assert address.form() == address.form() | {
        "Strasse": city.STREET,
        "Hausnummer": city.HOUSE,
        "Hausnummerzusatz": "",
        "SessionId": "session-two",
        "ContainerGewaehlt_1": "on",
        "Zeitraum": "Jahr 1",
    }
    assert calendar.form()["ApplicationName"] == "com.example.invented.AbfuhrTerminModel"
    assert calendar.form()["SessionId"] == "session-three"
    # Only fields of the known names go back.
    assert not any("SomethingElse" in request.form() for request in town.requests[1:])
    # The session's cookie is sent with every later step, and only a new session each time.
    assert [request.headers.get("Cookie") for request in town.requests] == [
        None,
        "JSESSIONID=abc",
        "JSESSIONID=abc",
        "JSESSIONID=abc",
    ]
    town.requests.clear()
    await ask(town, authority)
    assert town.requests[0].headers.get("Cookie") is None


async def test_it_says_who_it_is_the_same_everywhere(
    town: city.City, authority: city.Authority
) -> None:
    await ask(town, authority)
    agents = {request.headers["User-Agent"] for request in town.requests}
    assert agents == {f.USER_AGENT}
    for word in ("mozilla", "cave", "home", "aiohttp", "python", city.STREET.lower()):
        assert word not in f.USER_AGENT.lower()


@pytest.mark.parametrize("encoding", ["iso-8859-1", "utf-8"])
@pytest.mark.parametrize("typed", ["Zäunkönigstraße", "ZÄUNKÖNIGSTRASSE"])
async def test_a_street_is_sent_in_the_lists_spelling_and_the_pages_encoding(
    serve: Serve, authority: city.Authority, encoding: str, typed: str
) -> None:
    town = city.City(CALENDAR, encoding=encoding)
    town.streets = ["Zäunkönigstraße"]
    serve(town)
    await ask(town, authority, street=typed)
    address = town.requests[2]
    assert address.form(encoding)["Strasse"] == "Zäunkönigstraße"
    wanted = "Z%E4unk%F6nigstra%DFe" if encoding == "iso-8859-1" else "Z%C3%A4unk%C3%B6nig"
    assert wanted.encode() in address.body


def answers(step: str, content: bytes, status: int = 200, **headers: str):
    named = {name.replace("_", "-"): value for name, value in headers.items()}
    return step, lambda handler, request: handler.reply(status, content, named)


@pytest.mark.parametrize(
    ("answer", "word", "step"),
    [
        (answers("first", b"<html>gone</html>"), f.FORM_CHANGED, "first page"),
        (
            answers("first", city.page(city.hidden(SessionId="x"))),
            f.FORM_CHANGED,
            "first page",
        ),
        (
            answers("first", city.page(city.hidden(ApplicationName="a")).replace(b"var ", b"let ")),
            f.FORM_CHANGED,
            "first page",
        ),
        (answers("streets", city.page("<p>nothing</p>")), f.FORM_CHANGED, "street list"),
        (answers("streets", b"", 500), f.UNREACHABLE, "street list"),
        (answers("streets", b"", 404), f.FORM_CHANGED, "street list"),
        (answers("first", b"", 403), f.REFUSED, "first page"),
        (answers("calendar", b"", 429), f.REFUSED, "calendar"),
        (answers("first", b"x", Content_Encoding="br"), f.FORM_CHANGED, "first page"),
        (answers("first", b"x", Content_Encoding="gzip"), f.FORM_CHANGED, "first page"),
        (
            answers("first", gzip.compress(b"x" * 100)[:-9], Content_Encoding="gzip"),
            f.FORM_CHANGED,
            "first page",
        ),
    ],
)
async def test_each_thing_that_fails_has_its_word(
    town: city.City, authority: city.Authority, answer, word: str, step: str
) -> None:
    town.override[answer[0]] = answer[1]
    found = await failure(town, authority)
    assert (found.word, found.step) == (word, step)


@pytest.mark.parametrize(
    ("values", "word"),
    [
        ({"street": "Zitronenweg"}, f.STREET_UNKNOWN),
        ({"street": "Ulmenweg"}, f.STREET_UNKNOWN),  # no street of this letter
    ],
)
async def test_an_unknown_street(
    town: city.City, authority: city.Authority, values: dict[str, str], word: str
) -> None:
    assert (await failure(town, authority, **values)).word == word
    assert "address" not in town.steps()


@pytest.mark.parametrize("target", ["other host", "other port", "http", "same place"])
@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
async def test_no_redirect_is_followed(
    serve: Serve, town: city.City, authority: city.Authority, target: str, status: int
) -> None:
    other = serve(city.City(CALENDAR))
    location = {
        "other host": f"https://127.0.0.1:{town.port}{city.PATH}",
        "other port": other.url,
        "http": town.url.replace("https:", "http:"),
        "same place": town.url,
    }[target]
    step, answer = answers("streets", b"", status, Location=location)
    town.override[step] = answer
    assert (await failure(town, authority)).word == f.FORM_CHANGED
    assert town.steps() == ["first", "streets"]
    assert other.requests == []


async def test_an_address_in_the_page_never_gets_the_post(
    serve: Serve, authority: city.Authority
) -> None:
    town, other = serve(city.City(CALENDAR)), serve(city.City(CALENDAR))
    elsewhere = f"<form action='{other.url}'><base href='{other.url}'></form>"
    town.override["first"] = lambda handler, request: handler.reply(
        200, city.page(town.first() + elsewhere)
    )
    await ask(town, authority)
    assert len(town.requests) == 4
    assert other.requests == []


async def test_plain_http_is_never_asked(town: city.City, authority: city.Authority) -> None:
    plain = Form(town.url.replace("https:", "http:"), city.STREET, city.HOUSE)
    with pytest.raises(f.FormError, match=f.FORM_CHANGED):
        await f.fetch(plain, authority.trusted())
    assert town.requests == []


@pytest.mark.parametrize("trust", ["system", "another authority"])
async def test_a_wrong_certificate_is_unreachable(
    town: city.City, tmp_path: Path, trust: str
) -> None:
    context = (
        ssl.create_default_context() if trust == "system" else city.authority(tmp_path).trusted()
    )
    with pytest.raises(f.FormError) as found:
        await f.fetch(form_of(town), context)
    assert found.value.word == f.UNREACHABLE
    assert town.requests == []


async def test_a_certificate_of_another_name_is_unreachable(
    town: city.City, authority: city.Authority, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(city, "HOST", "other.quellbrunn.example")
    assert (await failure(town, authority)).word == f.UNREACHABLE
    assert town.requests == []


@pytest.mark.parametrize("step", ["first", "calendar"])
async def test_a_page_of_10_mb_ends_the_try(
    town: city.City, authority: city.Authority, step: str
) -> None:
    town.override[step] = answers(step, b"x" * (10 * MEGABYTE))[1]
    assert (await failure(town, authority)).word == f.FORM_CHANGED


@pytest.mark.parametrize("coding", ["gzip", "deflate"])
async def test_a_small_answer_that_unpacks_to_10_mb_ends_the_try(
    town: city.City, authority: city.Authority, coding: str
) -> None:
    content = b" " * (10 * MEGABYTE)
    packed = gzip.compress(content) if coding == "gzip" else zlib.compress(content)
    assert len(packed) < 100_000
    town.override["first"] = answers("first", packed, Content_Encoding=coding)[1]
    assert (await failure(town, authority)).word == f.FORM_CHANGED


async def test_an_answer_packed_as_it_should_be_is_read(
    town: city.City, authority: city.Authority
) -> None:
    town.override["calendar"] = answers(
        "calendar", gzip.compress(CALENDAR), Content_Encoding="gzip"
    )[1]
    assert await ask(town, authority) == CALENDAR
    assert "gzip" in town.requests[0].headers["Accept-Encoding"]


async def test_the_answers_of_a_try_are_bounded_together(
    town: city.City, authority: city.Authority
) -> None:
    padded = b"<!--" + b"x" * (900 * 1024) + b"-->"
    for step, markup in (("first", town.first()), ("streets", town.street_list())):
        town.override[step] = answers(step, padded + city.page(markup))[1]
    town.override["address"] = answers("address", padded + city.page(town.dates_page()))[1]
    found = await failure(town, authority)
    assert (found.word, found.step) == (f.FORM_CHANGED, "address")


# The connection that is given up on waits for TLS's goodbye, which a timer bounds.
GIVEN_UP = pytest.mark.parametrize("expected_lingering_timers", [True])


def endless(chunk: bytes, pause: float, *, coding: str | None = None):
    def answer(handler, request) -> None:
        handler.send_response(200)
        handler.send_header("Transfer-Encoding", "chunked")
        if coding:
            handler.send_header("Content-Encoding", coding)
        handler.end_headers()
        while True:
            handler.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
            handler.server.wait(pause)

    return answer


async def test_an_endless_answer_ends_at_the_size(
    town: city.City, authority: city.Authority
) -> None:
    town.override["first"] = endless(b"x" * 65536, 0)
    assert (await failure(town, authority)).word == f.FORM_CHANGED


async def test_an_endless_packed_answer_that_unpacks_to_nothing_ends_at_the_size(
    town: city.City, authority: city.Authority
) -> None:
    start = zlib.compressobj(wbits=31)
    header = start.compress(b"") + start.flush(zlib.Z_SYNC_FLUSH)
    empty = b"\x00\x00\x00\xff\xff" * 13000

    def answer(handler, request) -> None:
        handler.send_response(200)
        handler.send_header("Transfer-Encoding", "chunked")
        handler.send_header("Content-Encoding", "gzip")
        handler.end_headers()
        chunk = header
        while True:
            handler.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
            chunk = empty

    town.override["first"] = answer
    assert (await failure(town, authority)).word == f.FORM_CHANGED


@GIVEN_UP
@pytest.mark.parametrize("pause", [0.05, 30.0])
async def test_a_slow_step_ends_after_its_time(
    town: city.City, authority: city.Authority, monkeypatch: pytest.MonkeyPatch, pause: float
) -> None:
    monkeypatch.setattr(f, "STEP_SECONDS", 0.5)
    town.override["streets"] = endless(b"x", pause)
    begun = time.monotonic()
    found = await failure(town, authority)
    assert (found.word, found.step) == (f.UNREACHABLE, "street list")
    assert time.monotonic() - begun < 5


@GIVEN_UP
async def test_all_steps_together_have_their_time(
    town: city.City, authority: city.Authority, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(f, "TOTAL_SECONDS", 0.7)
    for step, markup in (("first", town.first()), ("streets", town.street_list())):
        content = city.page(markup)

        def slow(handler, request, content=content) -> None:
            handler.server.wait(0.5)
            handler.reply(200, content)

        town.override[step] = slow
    assert (await failure(town, authority)).word == f.UNREACHABLE


def test_the_times_and_the_size_are_those_of_the_rule() -> None:
    assert (f.STEP_SECONDS, f.TOTAL_SECONDS, f.MAX_BYTES) == (30, 120, 2 * MEGABYTE)


@pytest.mark.parametrize(
    "headers",
    [
        [("Set-Cookie", f"c{index}=1; Path=/") for index in range(30)],
        [("Set-Cookie", f"c{index}={'x' * 4000}; Path=/") for index in range(3)],
    ],
)
async def test_too_many_or_too_large_cookies_end_the_try(
    town: city.City, authority: city.Authority, headers: list[tuple[str, str]]
) -> None:
    def answer(handler, request) -> None:
        content = city.page(town.first())
        handler.send_response(200)
        for name, value in headers:
            handler.send_header(name, value)
        handler.send_header("Content-Length", str(len(content)))
        handler.end_headers()
        handler.wfile.write(content)

    town.override["first"] = answer
    assert (await failure(town, authority)).word == f.FORM_CHANGED
    assert town.steps() == ["first"]


@pytest.mark.parametrize(
    "markup",
    [
        "".join(f'<input type="hidden" name="SessionId" value="{"x" * 3000}">' for _ in [0]),
        '<select name="Strasse">' + "<option>a</option>" * 6000 + "</select>",
    ],
)
async def test_too_long_a_field_and_too_many_options_end_the_try(
    town: city.City, authority: city.Authority, markup: str
) -> None:
    town.override["first"] = answers("first", city.page(markup))[1]
    assert (await failure(town, authority)).word == f.FORM_CHANGED


@pytest.mark.parametrize("name", ["utf-7", "rot13", "nothing", "a" * 50])
async def test_an_encoding_it_does_not_know_ends_the_try(
    town: city.City, authority: city.Authority, name: str
) -> None:
    town.override["first"] = answers(
        "first", city.page(town.first()), Content_Type=f"text/html; charset={name}"
    )[1]
    assert (await failure(town, authority)).word == f.FORM_CHANGED


@pytest.mark.parametrize(
    "line", [b"HTTP/1.1 " + city.STREET.encode() + b" no\r\n\r\n", b"", b"\x00" * 10]
)
async def test_an_answer_that_is_no_http_is_unreachable(
    town: city.City, authority: city.Authority, line: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    def answer(handler, request) -> None:
        handler.wfile.write(line)
        handler.close_connection = True

    town.override["streets"] = answer
    found = await failure(town, authority)
    assert found.word == f.UNREACHABLE
    assert [part for part in (*ADDRESS_PARTS, "quellbrunn") if part in caplog.text] == []


HOSTILE_PAGES = {
    "unclosed tags": b"<a " * 700_000,
    "brackets": b"<" * 2_000_000,
    "quotes": b'<a b="' * 340_000,
    "attributes": b"<input " + b"a= " * 660_000 + b">",
    "spaces": b"<input a" + b" " * 2_000_000 + b">",
    "scripts": b"var text = '" * 170_000,
    "escapes": b"var text = '" + b"\\'" * 1_000_000,
    "options": b"<select name=Zeitraum>" + b"<option" * 280_000,
    "comments": b"<!--" * 500_000,
    "many tags": b"<a>" * 690_000,
    "vars": b"var " * 500_000,
}


async def beside_the_loop(work, *args: object) -> None:
    """Run ``work`` in a thread, as the reader does: within 10 s, the event loop never stopped
    for a second."""
    beats = [time.monotonic()]

    async def beat() -> None:
        while True:
            await asyncio.sleep(0.01)
            beats.append(time.monotonic())

    beating = asyncio.create_task(beat())
    await asyncio.sleep(0)
    begun = time.monotonic()
    try:
        await asyncio.get_running_loop().run_in_executor(None, work, *args)
    finally:
        done = time.monotonic()
        beating.cancel()
        assert done - begun < 10
        beats.append(done)
        assert max(later - earlier for earlier, later in pairwise(beats)) < 1


@pytest.mark.parametrize("name", HOSTILE_PAGES)
async def test_a_hostile_page_of_2_mb_is_read_in_time_while_the_loop_goes_on(name: str) -> None:
    content = HOSTILE_PAGES[name][: f.MAX_BYTES].decode("ascii")
    # A page over a bound is refused, which is an answer in time too.
    with contextlib.suppress(f.FormError):
        await beside_the_loop(f.read_page, content)


HOSTILE_CALENDARS = {
    "one line": b"BEGIN:VCALENDAR\r\n" + b"X:" + b"y" * 2_000_000,
    "folds": b"BEGIN:VCALENDAR\r\nX:\r\n" + b" y\r\n" * 500_000 + b"END:VCALENDAR",
    "quotes": b"BEGIN:VCALENDAR\r\n" + (b'X;"' + b";" * 9000 + b"\r\n") * 220,
    "nested": b"BEGIN:VCALENDAR\r\n" + b"BEGIN:X\r\n" * 200_000 + b"END:VCALENDAR",
    "events": b"BEGIN:VCALENDAR\r\n"
    + "\r\n".join(line for _ in range(1999) for line in event(TODAY, "Paper" * 100)).encode()
    + b"\r\nEND:VCALENDAR",
}


@pytest.mark.parametrize("name", HOSTILE_CALENDARS)
async def test_a_hostile_calendar_of_2_mb_is_read_in_time_while_the_loop_goes_on(
    name: str,
) -> None:
    content = HOSTILE_CALENDARS[name][: 2 * MEGABYTE]
    with pytest.raises(CalendarError):
        await beside_the_loop(read, content, load_text(CONFIG), TODAY, ZoneInfo("Europe/Berlin"))


async def test_a_charset_written_in_capitals_is_read(
    serve: Serve, authority: city.Authority
) -> None:
    town = city.City(CALENDAR, encoding="iso-8859-1")
    town.streets = ["Zäunkönigstraße"]
    for step, markup in (("first", town.first()), ("streets", town.street_list())):
        content = city.page(markup, "iso-8859-1").replace(
            b'<meta charset="iso-8859-1">',
            b'<META HTTP-EQUIV="Content-Type" CONTENT="text/html; CHARSET=ISO-8859-1">',
        )
        town.override[step] = answers(step, content)[1]
    serve(town)
    await ask(town, authority, street="Zäunkönigstraße")
    assert town.requests[2].form("iso-8859-1")["Strasse"] == "Zäunkönigstraße"


def test_only_ascii_digits_number_a_box() -> None:
    found = f.read_page(
        '<input type="checkbox" name="ContainerGewaehlt_1">'
        '<input type="checkbox" name="ContainerGewaehlt_\u0661">'
    )
    assert found.boxes == ["ContainerGewaehlt_1"]


async def test_the_cookies_kept_are_name_and_value_for_the_one_host(
    town: city.City, authority: city.Authority
) -> None:
    def answer(handler, request) -> None:
        content = city.page(town.first())
        handler.send_response(200)
        for header in (
            "JSESSIONID=ab-1!c.d:2; Path=/elsewhere; Domain=other.invalid; Max-Age=60",
            'quoted="x-y"; Secure',
            "Path=/",
            "bad name=1",
            "semi=a b",
            "noequals",
        ):
            handler.send_header("Set-Cookie", header)
        handler.send_header("Content-Length", str(len(content)))
        handler.end_headers()
        handler.wfile.write(content)

    town.override["first"] = answer
    await ask(town, authority)
    for request in town.requests[1:]:
        assert sorted(request.headers["Cookie"].split("; ")) == [
            "JSESSIONID=ab-1!c.d:2",
            'quoted="x-y"',
        ]


def test_a_script_is_read_as_text() -> None:
    found = f.read_page(
        "<script>var text = '<input type=\\'hidden\\' name=\"SessionId\" value=\"a\\u0041\\x42\">';"
        "alert('<input type=hidden name=Build value=run>')</script>"
        '<input type="hidden" name="Method" value="a&amp;b">'
    )
    assert found.fields == {"SessionId": "aAB", "Method": "a&b"}
