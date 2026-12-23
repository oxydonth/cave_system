"""The city's form: the calendar is asked for as a browser takes it (concept section 21.2, T10).

One function, :func:`fetch`, for the one kind there is (``athos``, the servlet
``WasteManagementServlet``). Everything that comes back is read as hostile: the sizes, the time
and the counts are bounded, pages are only read as text and never run, no redirect is followed,
and every request goes to the ``url`` of ``bins.yaml`` and never to an address in a page. What
fails is told as one word and the step (:class:`FormError`); nothing of a page, of the request or
of the HTTP library's exception is kept, shown or logged (T12). No import of Home Assistant.

The names of the form's fields are those the servlet uses; only fields of these names are sent
back.
"""

from __future__ import annotations

import asyncio
import codecs
import html
import logging
import re
import socket
import ssl
import zlib
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from http.cookies import Morsel, SimpleCookie
from typing import Final
from urllib.parse import urlencode

import aiohttp
from aiohttp.abc import AbstractResolver, ResolveResult
from yarl import URL

from .schema import Form

_LOGGER = logging.getLogger(__package__)

# The words of rule T11 that asking the form can end with.
UNREACHABLE: Final = "unreachable"
REFUSED: Final = "refused"
FORM_CHANGED: Final = "form_changed"
STREET_UNKNOWN: Final = "street_unknown"
NOT_A_CALENDAR: Final = "not_a_calendar"

STEP_SECONDS: Final = 30.0
TOTAL_SECONDS: Final = 120.0
# Of all answers of one try, as sent and after decompression (T10).
MAX_BYTES: Final = 2 * 1024 * 1024
MAX_COOKIES: Final = 20
MAX_COOKIE_BYTES: Final = 8192
MAX_FIELD: Final = 2000
MAX_OPTIONS: Final = 5000
# The same in every home; it is no browser and names neither this system nor the home.
USER_AGENT: Final = "calendar-download/1"
FIRST_QUERY: Final = {"SubmitAction": "wasteDisposalServices"}

# The hidden fields that are sent back; any other field of a page is dropped.
_HIDDEN: Final = frozenset(
    {
        "AboutToClose",
        "ApplicationName",
        "Build",
        "Focus",
        "InFrameMode",
        "IsLastPage",
        "IsSubmitPage",
        "Method",
        "ModulName",
        "NewTab",
        "PageName",
        "PageXMLVers",
        "SessionId",
        "VerifyHash",
    }
)
_BOX: Final = re.compile(r"ContainerGewaehlt_[0-9]{1,2}")
# A cookie whose name or value is anything else is not kept.
_COOKIE_NAME: Final = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]{1,128}")
_COOKIE_VALUE: Final = re.compile(r"""("?)[A-Za-z0-9!#$%&'()*+./:<=>?@\[\]^_`{|}~-]*+\1""")
# Words of a cookie's attributes, which the standard library takes as no name.
_RESERVED: Final = frozenset(Morsel()._reserved)  # type: ignore[attr-defined]
_ENCODINGS: Final = frozenset({"utf-8", "iso8859-1", "iso8859-15", "cp1252", "ascii"})


class FormError(Exception):
    """A try that failed: the word of T11 and the step. It never quotes anything."""

    def __init__(self, word: str, step: str = "") -> None:
        super().__init__(word)
        self.word = word
        self.step = step


# --- reading pages ------------------------------------------------------------------------------
#
# Written by hand instead of an HTML parser so that the time grows only linearly with a page's
# size: every character is passed once, and no pattern backtracks.

_NAME: Final = re.compile(r"/?[A-Za-z][A-Za-z0-9]{0,15}(?![A-Za-z0-9])")
_SPECIAL: Final = re.compile(r"[>\"']")
_ATTRIBUTE: Final = re.compile(
    r"""([^\s=/>"'<]++)(?:\s*+=\s*+(?:"([^"]*+)"|'([^']*+)'|([^\s>]++)))?"""
)
_SCRIPT_END: Final = re.compile("</script", re.IGNORECASE)
_SCRIPT_TEXT: Final = re.compile(r"var\s++text\s*+=\s*+'((?:[^'\\]++|\\.)*+)'", re.DOTALL)
_JS_ESCAPE: Final = re.compile(r"\\(u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)", re.DOTALL)
_CHARSET: Final = re.compile(
    r"""<meta\s[^>]{0,200}?charset\s*+=\s*+["']?([A-Za-z0-9._-]{1,20})""", re.IGNORECASE
)


def _tag_end(text: str, start: int) -> int:
    """Where the tag that goes on at ``start`` ends, or -1. A quote opens a value only after a
    ``=``."""
    at = start
    while (found := _SPECIAL.search(text, at)) is not None:
        index = found.start()
        if text[index] == ">":
            return index
        before = index - 1
        while before >= start and text[before] in " \t\r\n":
            before -= 1
        if before >= start and text[before] == "=":
            if (close := text.find(text[index], index + 1)) < 0:
                return -1
            at = close + 1
        else:
            at = index + 1
    return -1


def _tags(text: str) -> Iterator[tuple[str, str, int]]:
    """Each tag: its name in lower case (with ``/`` for an end), its attributes, and where the
    text after it begins. The content of a script is passed over."""
    at = 0
    while (start := text.find("<", at)) >= 0:
        if text.startswith("<!--", start):
            if (close := text.find("-->", start + 4)) < 0:
                return
            at = close + 3
            continue
        if (found := _NAME.match(text, start + 1)) is None:
            at = start + 1
            continue
        if (end := _tag_end(text, found.end())) < 0:
            return
        name = found[0].lower()
        yield name, text[found.end() : end], end + 1
        at = end + 1
        if name == "script":
            if (closing := _SCRIPT_END.search(text, at)) is None:
                return
            at = closing.start()


def _attributes(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for match in _ATTRIBUTE.finditer(text):
        value = match[2] if match[2] is not None else match[3]
        if value is None:
            value = match[4] or ""
        found.setdefault(match[1].lower(), html.unescape(value))
    return found


@dataclass
class Page:
    """What is read of a page: the fields that may be sent back, and the choices offered."""

    fields: dict[str, str] = field(default_factory=dict)
    boxes: list[str] = field(default_factory=list)
    selects: dict[str, list[tuple[str, str, bool]]] = field(default_factory=dict)
    """Per name of a ``select``: each option's value, text and whether it is chosen."""


def _read_markup(text: str, page: Page, count: list[int]) -> None:
    select: str | None = None
    for name, rest, after in _tags(text):
        if name == "input":
            attributes = _attributes(rest)
            field_name = attributes.get("name", "")
            kind = attributes.get("type", "").lower()
            if kind == "hidden" and field_name in _HIDDEN:
                value = attributes.get("value", "")
                if len(value) > MAX_FIELD:
                    raise FormError(FORM_CHANGED)
                page.fields[field_name] = value
            elif kind == "checkbox" and _BOX.fullmatch(field_name):
                page.boxes.append(field_name)
        elif name == "select":
            select = _attributes(rest).get("name")
            if select is not None and select in ("Ort", "Strasse", "Zeitraum"):
                page.selects[select] = []
            else:
                select = None
        elif name == "/select":
            select = None
        elif name == "option" and select is not None:
            count[0] += 1
            if count[0] > MAX_OPTIONS:
                raise FormError(FORM_CHANGED)
            attributes = _attributes(rest)
            end = text.find("<", after)
            label = html.unescape(text[after : len(text) if end < 0 else end]).strip()
            value = attributes.get("value", label)
            if len(value) > MAX_FIELD or len(label) > MAX_FIELD:
                raise FormError(FORM_CHANGED)
            page.selects[select].append((value, label, "selected" in attributes))


def _unescaped(match: re.Match[str]) -> str:
    code = match[1]
    if len(code) > 1:
        return chr(int(code[1:], 16))
    return {"n": "\n", "t": "\t", "r": "\r"}.get(code, code)


def read_page(text: str) -> Page:
    """A page's fields and choices, from its markup and from the texts of its script
    (``var text = '...'``), which are read as text and never run. Blocking."""
    page = Page()
    count = [0]
    _read_markup(text, page, count)
    at = 0
    # Found by ``str.find`` first, so that the pattern is tried at these places only; after a
    # text that is not closed nothing more is looked for.
    while (start := text.find("var", at)) >= 0:
        found = _SCRIPT_TEXT.match(text, start)
        if found is None:
            if text.startswith("var text", start):
                break
            at = start + 3
            continue
        _read_markup(_JS_ESCAPE.sub(_unescaped, found[1]), page, count)
        at = found.end()
    return page


def declared_encoding(header: str | None, body: bytes) -> str:
    """The page's declared encoding (of the answer's header, else its ``meta``), else UTF-8."""
    name = header
    if name is None:
        found = _CHARSET.search(body[:4096].decode("ascii", "replace"))
        name = found[1] if found else "utf-8"
    try:
        known = codecs.lookup(name).name
    except LookupError, ValueError:
        raise FormError(FORM_CHANGED) from None
    if known not in _ENCODINGS:
        raise FormError(FORM_CHANGED)
    return known


def _decode(header: str | None, body: bytes) -> tuple[Page, str]:
    encoding = declared_encoding(header, body)
    return read_page(body.decode(encoding, "replace")), encoding


# --- asking -------------------------------------------------------------------------------------


class _Resolver(AbstractResolver):
    """Looks a name up in a thread and says nothing: the default one has the event loop log the
    name in its debug mode, and the name of the city's server names the city (T12)."""

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[ResolveResult]:
        found = await asyncio.get_running_loop().run_in_executor(
            None, socket.getaddrinfo, host, port, family, socket.SOCK_STREAM
        )
        return [
            ResolveResult(
                hostname=host,
                host=str(address[0]),
                port=int(address[1]),
                family=kind,
                proto=proto,
                flags=socket.AI_NUMERICHOST | socket.AI_NUMERICSERV,
            )
            for kind, _, proto, _, address in found
        ]

    async def close(self) -> None:
        """Nothing is held."""


class _Cookies(aiohttp.DummyCookieJar):
    """The session's cookies, kept here: name and value only, for the one host of ``url``.

    aiohttp's own jar logs what it cannot read of an answer's headers, and nothing of an answer
    may reach the log (T12). So its parser is never called: aiohttp hands a jar the headers as
    they came (``update_cookies_from_headers``) and asks it what to send (``filter_cookies``).
    """

    def __init__(self, url: URL) -> None:
        super().__init__()
        self._url = url
        self._kept: dict[str, Morsel[str]] = {}
        self._refused = 0

    def update_cookies_from_headers(self, headers: Sequence[str], response_url: URL) -> None:
        if response_url.host != self._url.host:
            return
        for header in headers:
            name, equals, value = header.partition(";")[0].partition("=")
            name, value = name.strip(), value.strip()
            if (
                not equals
                or name.lower() in _RESERVED
                or not _COOKIE_NAME.fullmatch(name)
                or not _COOKIE_VALUE.fullmatch(value)
                # One more than allowed is enough to end the try.
                or (name not in self._kept and len(self._kept) > MAX_COOKIES)
            ):
                self._refused += 1
                continue
            morsel: Morsel[str] = Morsel()
            morsel.set(name, value, value)
            self._kept[name] = morsel

    def filter_cookies(self, request_url: URL) -> SimpleCookie:
        found = SimpleCookie()
        if (request_url.scheme, request_url.host) == ("https", self._url.host):
            for name, morsel in self._kept.items():
                found[name] = morsel
        return found

    def __len__(self) -> int:
        """The cookies kept and the headers refused: both count against the bound."""
        return len(self._kept) + self._refused

    def __iter__(self) -> Iterator[Morsel[str]]:
        return iter(self._kept.values())


class _Try:
    """The requests of one try, with their shared bounds."""

    def __init__(self, session: aiohttp.ClientSession, url: URL) -> None:
        self.session = session
        self.url = url
        self.left = MAX_BYTES
        self.sent_left = MAX_BYTES
        self.step = ""

    async def request(
        self, step: str, *, data: bytes | None = None, query: Mapping[str, str] | None = None
    ) -> tuple[str | None, bytes]:
        """One step: the answer's declared charset and its content. A GET with ``query``, else a
        POST of ``data``; always to ``url``."""
        self.step = step
        url = self.url if query is None else self.url.with_query(query)
        headers = {} if data is None else {"Content-Type": "application/x-www-form-urlencoded"}
        async with (
            asyncio.timeout(STEP_SECONDS),
            self.session.request(
                "GET" if data is None else "POST",
                url,
                data=data,
                headers=headers,
                allow_redirects=False,
            ) as response,
        ):
            if response.status in (403, 429):
                raise FormError(REFUSED)
            if response.status >= 500:
                raise FormError(UNREACHABLE)
            if response.status != 200:  # a redirect included
                raise FormError(FORM_CHANGED)
            content = await self._content(response)
            jar = self.session.cookie_jar
            if len(jar) > MAX_COOKIES or (
                sum(len(cookie.key) + len(cookie.value) for cookie in jar) > MAX_COOKIE_BYTES
            ):
                raise FormError(FORM_CHANGED)
            return response.charset, content

    async def _content(self, response: aiohttp.ClientResponse) -> bytes:
        """Read and unpack the answer here, so that what counts is what comes out."""
        coding = response.headers.get("Content-Encoding", "").strip().lower()
        if coding in ("", "identity"):
            unpack = None
        elif coding in ("gzip", "deflate"):
            unpack = zlib.decompressobj(zlib.MAX_WBITS | (16 if coding == "gzip" else 0))
        else:
            raise FormError(FORM_CHANGED)
        parts: list[bytes] = []
        async for chunk in response.content.iter_chunked(65536):
            self.sent_left -= len(chunk)
            if unpack is not None:
                chunk = unpack.decompress(chunk, max(self.left, 0) + 1)
            self.left -= len(chunk)
            if self.left < 0 or self.sent_left < 0:
                raise FormError(FORM_CHANGED)
            parts.append(chunk)
        if unpack is not None and not unpack.eof:
            raise FormError(FORM_CHANGED)
        return b"".join(parts)


def _plain(value: str) -> str:
    return " ".join(value.split()).casefold()


def _chosen(page: Page, name: str) -> str | None:
    """The chosen option of a ``select``, else its first."""
    options = page.selects.get(name)
    if not options:
        return None
    return next((value for value, _, selected in options if selected), options[0][0])


def _body(values: Mapping[str, str], encoding: str) -> bytes:
    try:
        return urlencode(values, encoding=encoding, errors="strict").encode("ascii")
    except UnicodeError:
        raise FormError(FORM_CHANGED) from None


async def _athos(form: Form, attempt: _Try) -> bytes:
    loop = asyncio.get_running_loop()
    fields: dict[str, str] = {}
    boxes: dict[str, str] = {}
    encoding = "utf-8"

    async def page(
        step: str, *, data: bytes | None = None, query: Mapping[str, str] | None = None
    ) -> Page:
        nonlocal encoding
        charset, content = await attempt.request(step, data=data, query=query)
        found, encoding = await loop.run_in_executor(None, _decode, charset, content)
        fields.update(found.fields)
        boxes.update(dict.fromkeys(found.boxes, "on"))
        if (period := _chosen(found, "Zeitraum")) is not None:
            fields["Zeitraum"] = period
        return found

    def body(**values: str) -> bytes:
        return _body({**fields, **boxes, **values}, encoding)

    # 1 and 2: the first page sets the session; its hidden fields lie in a text of its script.
    first = await page("first page", query=FIRST_QUERY)
    if "ApplicationName" not in fields:
        raise FormError(FORM_CHANGED)
    letter = form.street[0].upper()
    if letters := first.selects.get("Ort"):
        match = [value for value, _, _ in letters if _plain(value) == letter.casefold()]
        if not match:
            single = all(len(value.strip()) <= 1 for value, _, _ in letters)
            raise FormError(STREET_UNKNOWN if single else FORM_CHANGED)
        letter = match[0]
    # 3: the streets of the letter.
    listed = await page(
        "street list",
        data=body(Ort=letter, Strasse="", Hausnummer="", SubmitAction="CITYCHANGED"),
    )
    if "Strasse" not in listed.selects:
        raise FormError(FORM_CHANGED)
    wanted = _plain(form.street)
    street = next(
        (
            value
            for value, label, _ in listed.selects["Strasse"]
            if value and wanted in (_plain(value), _plain(label))
        ),
        None,
    )
    if street is None:
        raise FormError(STREET_UNKNOWN)
    address = {
        "Ort": letter,
        "Strasse": street,
        "Hausnummer": form.house_number,
        "Hausnummerzusatz": form.addition,
    }
    # 4: the address.
    await page("address", data=body(**address, SubmitAction="forward"))
    # 5: the calendar.
    _, content = await attempt.request(
        "calendar", data=body(**address, SubmitAction="filedownload_ICAL")
    )
    return content


async def fetch(form: Form, context: ssl.SSLContext) -> bytes:
    """The calendar of ``form``'s address, as the city's form gives it out. ``context`` checks
    the server's certificate: the caller's, and nothing of ``bins.yaml`` changes it. Raises
    :class:`FormError`; every call has a session of its own."""
    attempt: _Try | None = None
    try:
        url = URL(form.url)
        if url.scheme != "https" or form.kind != "athos":
            raise FormError(FORM_CHANGED)
        async with (
            asyncio.timeout(TOTAL_SECONDS),
            aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(ssl=context, resolver=_Resolver()),
                cookie_jar=_Cookies(url),
                headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"},
                auto_decompress=False,
                trust_env=False,
            ) as session,
        ):
            attempt = _Try(session, url)
            return await _athos(form, attempt)
    except FormError as err:
        raise FormError(err.word, attempt.step if attempt else "") from None
    except TimeoutError, OSError, aiohttp.ClientError:
        raise FormError(UNREACHABLE, attempt.step if attempt else "") from None
    except Exception as err:  # its words could quote the address
        _LOGGER.debug("Reading the city's form failed (%s)", type(err).__name__)
        raise FormError(FORM_CHANGED, attempt.step if attempt else "") from None
