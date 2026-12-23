"""The one request for the DWD's pollen index (concept section 22.7, rules U13 and U16).

Everything that comes back is read as hostile: the time and the size are bounded, no redirect is
followed, no cookie is kept, and a compressed answer is refused unread. The request is the same
from every home: the DWD learns the home's IP address, and neither the region nor the kinds. What
fails is told as one word (:class:`PollenError`); nothing of the answer or of the HTTP library's
exception is kept, shown or logged. No import of Home Assistant.
"""

from __future__ import annotations

import asyncio
import logging
import ssl
from collections.abc import Sequence
from typing import Final

import aiohttp
from yarl import URL as Address

_LOGGER = logging.getLogger(__package__)

# One file for all of Germany (DWD open data, CC BY 4.0).
URL: Final = "https://opendata.dwd.de/climate_environment/health/alerts/s31fg.json"
# The same in every home; it is no browser and names neither this system nor the home.
USER_AGENT: Final = "file-download/1"
SECONDS: Final = 30.0
MAX_BYTES: Final = 256 * 1024

# The words of rule U16.
UNREACHABLE: Final = "unreachable"
CHANGED: Final = "changed"


class PollenError(Exception):
    """A request that failed: one of the words of U16. It never quotes anything."""

    def __init__(self, word: str) -> None:
        super().__init__(word)
        self.word = word


class _NoCookies(aiohttp.DummyCookieJar):
    """Keeps none, and reads none: aiohttp's own reading of an answer's cookie headers logs what
    it cannot read of them."""

    def update_cookies_from_headers(self, headers: Sequence[str], response_url: Address) -> None:
        """Nothing of the answer's cookies is looked at."""


async def fetch(url: str, context: ssl.SSLContext) -> bytes:
    """The file's bytes. ``context`` checks the server's certificate. Raises
    :class:`PollenError`; a cancellation closes the connection and goes on."""
    try:
        async with (
            asyncio.timeout(SECONDS),
            aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(ssl=context),
                cookie_jar=_NoCookies(),
                # Asked for as it is: aiohttp would ask for gzip by itself.
                headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
                auto_decompress=False,
                trust_env=False,
            ) as session,
            session.get(url, allow_redirects=False) as response,
        ):
            if response.status != 200:  # a redirect included
                raise PollenError(UNREACHABLE)
            if "Content-Encoding" in response.headers:
                raise PollenError(CHANGED)
            parts: list[bytes] = []
            size = 0
            async for chunk in response.content.iter_chunked(65536):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise PollenError(CHANGED)
                parts.append(chunk)
            return b"".join(parts)
    except PollenError:
        raise
    except TimeoutError, OSError, aiohttp.ClientError:
        raise PollenError(UNREACHABLE) from None
    except Exception as err:  # its words could quote the answer
        _LOGGER.debug("Asking for the pollen forecast failed (%s)", type(err).__name__)
        raise PollenError(CHANGED) from None
