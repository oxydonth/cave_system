"""The fake FRITZ!Box's HTTP side: ``/login_sid.lua`` and ``/webservices/homeautoswitch.lua``.

Both accept their parameters in the query string (as ``pyfritzhome`` sends them) and in a form body
(as the FRITZ! documentation shows for the login).

While the box is down (``FakeFritzBox.set_down``) every request fails. With ``down_reply`` ``error``
it is answered with HTTP 503, which ``pyfritzhome``'s ``_request`` (``raise_for_status``) raises as
``requests.exceptions.HTTPError``. With ``none``, the default, it is answered with nothing: the
connection is closed before a response, which ``requests`` (and so ``pyfritzhome``) raises as
``requests.exceptions.ConnectionError`` (``requests/adapters.py``, ``HTTPAdapter.send``, which
turns urllib3's ``ProtocolError`` into it). A box that is restarting refuses the connection or does
not answer at all; ``requests`` raises the same exception for both (``ConnectionError``, and
``ConnectTimeout``, a subclass of it), so Home Assistant's ``fritzbox`` integration takes the same
path for each (``coordinator.py``: ``_async_update_data`` reloads the entry, ``async_setup`` makes
it ``ConfigEntryNotReady``, which Home Assistant retries). An ``HTTPError`` during the set-up is
caught by neither, so the entry ends in ``setup_error`` without a retry (``config_entries.py``,
``async_setup``).
"""

from collections.abc import Callable

from aiohttp import web

from cave_sim.fritz.box import BoxDown, FakeFritzBox, Response


async def _params(request: web.Request) -> dict[str, str]:
    params = dict(request.query)
    if request.method == "POST":
        params.update({key: str(value) for key, value in (await request.post()).items()})
    return params


def _to_http(response: Response) -> web.Response:
    return web.Response(
        status=response.status,
        text=response.body,
        content_type=response.content_type,
        charset="utf-8",
    )


async def _answer(
    request: web.Request, box: FakeFritzBox, handle: Callable[[dict[str, str]], Response]
) -> web.Response:
    try:
        return _to_http(handle(await _params(request)))
    except BoxDown:
        if box.down_reply == "error":
            return web.Response(status=503, text="503 Service Unavailable")
        # No answer: the connection is closed under the client. What aiohttp then tries to
        # write goes nowhere.
        if request.transport is not None:
            request.transport.abort()
        return web.Response(status=503)


def create_app(box: FakeFritzBox) -> web.Application:
    """The aiohttp application serving ``box``."""

    async def login(request: web.Request) -> web.Response:
        return await _answer(request, box, box.login)

    async def homeautoswitch(request: web.Request) -> web.Response:
        return await _answer(request, box, box.homeautoswitch)

    app = web.Application()
    app.router.add_route("*", "/login_sid.lua", login)
    app.router.add_route("*", "/webservices/homeautoswitch.lua", homeautoswitch)
    return app
