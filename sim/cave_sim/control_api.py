"""The control API over HTTP: a thin JSON layer over :class:`cave_sim.runtime.SimulatedHome`.

Every endpoint is listed in ``sim/README.md``. Requests and responses are JSON. A request for a room
or device that does not exist is answered with 404, an invalid request with 400 and an
``{"error": ...}`` body; a successful change answers with the new state of what was changed.
"""

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any, Final

from aiohttp import web

from cave_sim.home import HomeError, parse_shelly_settings
from cave_sim.runtime import ControlError, SimulatedHome, UnknownTarget
from cave_sim.shelly.plug import PLUG_INITIAL_STATES, PlugSettings

HOME_KEY: Final = web.AppKey("home", SimulatedHome)
HEX: Final = frozenset("0123456789abcdefABCDEF")

type Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


class BadRequest(ControlError):
    """The request body is not what the endpoint expects."""


async def _body(request: web.Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except ValueError, UnicodeDecodeError:
        raise BadRequest("the body must be a JSON object") from None
    if not isinstance(data, dict):
        raise BadRequest("the body must be a JSON object")
    return data


def _field(
    data: dict[str, Any], key: str, kind: type | tuple[type, ...], *, required: bool = True
) -> Any:
    if key not in data:
        if required:
            raise BadRequest(f"missing field {key!r}")
        return None
    value = data[key]
    kinds = kind if isinstance(kind, tuple) else (kind,)
    if isinstance(value, bool) and bool not in kinds:
        raise BadRequest(f"field {key!r} has the wrong type")
    if not isinstance(value, kinds):
        raise BadRequest(f"field {key!r} has the wrong type")
    return value


def _number(data: dict[str, Any], key: str) -> float:
    return float(_field(data, key, (int, float)))


def _optional_number(data: dict[str, Any], key: str) -> float | None:
    value = _field(data, key, (int, float), required=False)
    return None if value is None else float(value)


def _flag(data: dict[str, Any], key: str) -> bool:
    return bool(_field(data, key, bool))


def _optional_flag(data: dict[str, Any], key: str) -> bool | None:
    value = _field(data, key, bool, required=False)
    return None if value is None else bool(value)


def _json(data: Any, status: int = 200) -> web.Response:
    return web.json_response(data, status=status, dumps=lambda obj: json.dumps(obj, sort_keys=True))


@web.middleware
async def _errors(request: web.Request, handler: Handler) -> web.StreamResponse:
    try:
        return await handler(request)
    except UnknownTarget as error:
        return _json({"error": str(error)}, 404)
    except ControlError as error:
        return _json({"error": str(error)}, 400)


def create_app(home: SimulatedHome) -> web.Application:
    """The aiohttp application of the control API."""
    routes = web.RouteTableDef()

    def device_response(device_id: str) -> web.Response:
        return _json(home.device_state(device_id))

    def room_response(room_id: str) -> web.Response:
        return _json(home.state()["rooms"][room_id])

    @routes.get("/api/health")
    async def health(_request: web.Request) -> web.Response:
        healthy, reason = home.healthy()
        if healthy:
            return _json({"status": "ok"})
        return _json({"status": "unavailable", "reason": reason}, 503)

    @routes.get("/api/state")
    async def state(_request: web.Request) -> web.Response:
        return _json(home.state())

    @routes.get("/api/devices/{device_id}")
    async def device(request: web.Request) -> web.Response:
        return device_response(request.match_info["device_id"])

    @routes.post("/api/devices/{device_id}/window")
    async def window(request: web.Request) -> web.Response:
        device_id = request.match_info["device_id"]
        home.set_window(device_id, _flag(await _body(request), "open"))
        return device_response(device_id)

    @routes.post("/api/devices/{device_id}/availability")
    async def availability(request: web.Request) -> web.Response:
        device_id = request.match_info["device_id"]
        home.set_online(device_id, _flag(await _body(request), "online"))
        return device_response(device_id)

    @routes.post("/api/devices/{device_id}/silent")
    async def silent(request: web.Request) -> web.Response:
        device_id = request.match_info["device_id"]
        home.set_silent(device_id, _flag(await _body(request), "silent"))
        return device_response(device_id)

    @routes.post("/api/devices/{device_id}/mode")
    async def mode(request: web.Request) -> web.Response:
        device_id = request.match_info["device_id"]
        home.set_device_mode(device_id, _field(await _body(request), "mode", str))
        return device_response(device_id)

    @routes.post("/api/devices/{device_id}/window-detection")
    async def window_detection(request: web.Request) -> web.Response:
        device_id = request.match_info["device_id"]
        home.detect_open_window(device_id, _number(await _body(request), "minutes"))
        return device_response(device_id)

    @routes.post("/api/zigbee2mqtt")
    async def zigbee2mqtt(request: web.Request) -> web.Response:
        data = await _body(request)
        unknown = set(data) - {"passive_timeout_minutes"}
        if unknown:
            raise BadRequest(f"unknown fields {sorted(unknown)}")
        home.configure_zigbee2mqtt(
            passive_timeout_minutes=_optional_number(data, "passive_timeout_minutes")
        )
        return _json(home.state()["zigbee2mqtt"])

    @routes.post("/api/devices/{device_id}/dial")
    async def dial(request: web.Request) -> web.Response:
        device_id = request.match_info["device_id"]
        target = _field(await _body(request), "target", (int, float, str))
        if isinstance(target, str) and target not in ("on", "off"):
            raise BadRequest("target must be a number, 'on' or 'off'")
        home.turn_dial(device_id, target)
        return device_response(device_id)

    @routes.post("/api/devices/{device_id}/battery")
    async def battery(request: web.Request) -> web.Response:
        device_id = request.match_info["device_id"]
        data = await _body(request)
        level = _field(data, "level", int)
        if not 0 <= level <= 100:
            raise BadRequest("level must be between 0 and 100")
        home.set_battery(device_id, level, _optional_flag(data, "low"))
        return device_response(device_id)

    @routes.post("/api/devices/{device_id}/fritz-lock")
    async def fritz_lock(request: web.Request) -> web.Response:
        device_id = request.match_info["device_id"]
        data = await _body(request)
        home.set_fritz_lock(
            device_id,
            lock=_optional_flag(data, "lock"),
            device_lock=_optional_flag(data, "device_lock"),
        )
        return device_response(device_id)

    @routes.post("/api/devices/{device_id}/sonoff")
    async def sonoff(request: web.Request) -> web.Response:
        device_id = request.match_info["device_id"]
        home.set_returns_on_feed(device_id, _flag(await _body(request), "returns_on_feed"))
        return device_response(device_id)

    @routes.post("/api/rooms/{room_id}/temperature")
    async def room_temperature(request: web.Request) -> web.Response:
        room_id = request.match_info["room_id"]
        value = _number(await _body(request), "temperature")
        home.set_room_temperature(room_id, value)
        return room_response(room_id)

    @routes.post("/api/rooms/{room_id}/humidity")
    async def room_humidity(request: web.Request) -> web.Response:
        room_id = request.match_info["room_id"]
        value = _number(await _body(request), "humidity")
        if not 0 <= value <= 100:
            raise BadRequest("humidity must be between 0 and 100")
        home.set_room_humidity(room_id, value)
        return room_response(room_id)

    @routes.post("/api/outdoor")
    async def outdoor(request: web.Request) -> web.Response:
        value = _number(await _body(request), "temperature")
        home.set_outdoor_temperature(value)
        return _json({"outdoor_temperature": home.outdoor_temperature})

    @routes.post("/api/outdoor/availability")
    async def outdoor_availability(request: web.Request) -> web.Response:
        online = _flag(await _body(request), "online")
        home.set_outdoor_sensor_online(online)
        return _json(home.outdoor_sensor_state())

    @routes.post("/api/fritzbox")
    async def fritzbox(request: web.Request) -> web.Response:
        data = await _body(request)
        unknown = set(data) - {
            "report_delay",
            "summer",
            "holiday",
            "txbusy_while_pending",
            "window_target",
            "locked_command",
            "down",
            "down_reply",
            "power_refresh",
        }
        if unknown:
            raise BadRequest(f"unknown fields {sorted(unknown)}")
        home.configure_fritzbox(
            report_delay=_optional_number(data, "report_delay"),
            summer=_optional_flag(data, "summer"),
            holiday=_optional_flag(data, "holiday"),
            txbusy_while_pending=_optional_flag(data, "txbusy_while_pending"),
            window_target=_field(data, "window_target", str, required=False),
            locked_command=_field(data, "locked_command", str, required=False),
            down=_optional_flag(data, "down"),
            down_reply=_field(data, "down_reply", str, required=False),
            power_refresh=_optional_number(data, "power_refresh"),
        )
        return _json(home.state()["fritzbox"])

    def garage_response() -> web.Response:
        return _json(home.garage_state())

    @routes.get("/api/garage")
    async def garage(_request: web.Request) -> web.Response:
        return garage_response()

    @routes.post("/api/garage/remote")
    async def garage_remote(request: web.Request) -> web.Response:
        data = await _body(request) if request.can_read_body else {}
        if data:
            raise BadRequest("the remote takes no fields")
        home.garage_remote()
        return garage_response()

    @routes.post("/api/garage/door")
    async def garage_door(request: web.Request) -> web.Response:
        data = await _body(request)
        unknown = set(data) - {"locked", "contact", "travel_time", "opens_after_power_cut"}
        if unknown:
            raise BadRequest(f"unknown fields {sorted(unknown)}")
        home.configure_garage_door(
            locked=_optional_flag(data, "locked"),
            contact=_field(data, "contact", str, required=False),
            travel_time=_optional_number(data, "travel_time"),
            opens_after_power_cut=_optional_flag(data, "opens_after_power_cut"),
        )
        return garage_response()

    @routes.post("/api/garage/power")
    async def garage_power(request: web.Request) -> web.Response:
        home.set_opener_power(_flag(await _body(request), "on"))
        return garage_response()

    @routes.post("/api/garage/shelly")
    async def garage_shelly(request: web.Request) -> web.Response:
        try:
            settings = parse_shelly_settings(await _body(request), "settings")
        except HomeError as error:
            raise BadRequest(str(error)) from None
        home.configure_shelly(settings)
        return garage_response()

    @routes.post("/api/garage/shelly/wifi")
    async def garage_shelly_wifi(request: web.Request) -> web.Response:
        home.set_shelly_wifi(_flag(await _body(request), "connected"))
        return garage_response()

    @routes.post("/api/garage/shelly/power")
    async def garage_shelly_power(request: web.Request) -> web.Response:
        home.set_shelly_power(_flag(await _body(request), "on"))
        return garage_response()

    @routes.post("/api/garage/shelly/drop-next-command")
    async def garage_shelly_drop(request: web.Request) -> web.Response:
        data = await _body(request)
        if "mode" not in data:
            raise BadRequest("missing field 'mode'")
        mode = data["mode"]
        if mode is not None and not isinstance(mode, str):
            raise BadRequest("field 'mode' has the wrong type")
        home.drop_next_shelly_command(mode)
        return garage_response()

    @routes.post("/api/garage/shelly/password")
    async def garage_shelly_password(request: web.Request) -> web.Response:
        data = await _body(request)
        if "password" not in data:
            raise BadRequest("missing field 'password'")
        password = data["password"]
        if password is not None and not isinstance(password, str):
            raise BadRequest("field 'password' has the wrong type")
        home.set_shelly_password(password)
        return garage_response()

    # --- the laundry's FRITZ! plugs (work package 55) ----------------------------------------

    def fritz_plug_response(device_id: str) -> web.Response:
        home.fritz_plug(device_id)
        return _json(home.fritz_plugs_state()[device_id])

    @routes.get("/api/fritz-plugs")
    async def fritz_plugs(_request: web.Request) -> web.Response:
        return _json(home.fritz_plugs_state())

    @routes.post("/api/fritz-plugs/{device_id}/cycle")
    async def fritz_plug_cycle(request: web.Request) -> web.Response:
        device_id = request.match_info["device_id"]
        home.fritz_plug(device_id)
        data = await _body(request)
        unknown = set(data) - {"cycle", "steps"}
        if unknown:
            raise BadRequest(f"unknown fields {sorted(unknown)}")
        home.start_cycle(
            device_id,
            name=_field(data, "cycle", str, required=False),
            steps=_field(data, "steps", list, required=False),
        )
        return fritz_plug_response(device_id)

    @routes.post("/api/fritz-plugs/{device_id}/switch")
    async def fritz_plug_switch(request: web.Request) -> web.Response:
        device_id = request.match_info["device_id"]
        home.fritz_plug(device_id)
        home.switch_fritz_plug(device_id, _flag(await _body(request), "on"))
        return fritz_plug_response(device_id)

    @routes.post("/api/fritz-plugs/{device_id}/availability")
    async def fritz_plug_availability(request: web.Request) -> web.Response:
        device_id = request.match_info["device_id"]
        home.fritz_plug(device_id)
        home.set_online(device_id, _flag(await _body(request), "available"))
        return fritz_plug_response(device_id)

    @routes.post("/api/fritz-plugs/{device_id}/settings")
    async def fritz_plug_settings(request: web.Request) -> web.Response:
        device_id = request.match_info["device_id"]
        home.fritz_plug(device_id)
        data = await _body(request)
        unknown = set(data) - {"lock", "device_lock", "reset_energy"}
        if unknown:
            raise BadRequest(f"unknown fields {sorted(unknown)}")
        home.configure_fritz_plug(
            device_id,
            lock=_optional_flag(data, "lock"),
            device_lock=_optional_flag(data, "device_lock"),
            reset_energy=bool(_optional_flag(data, "reset_energy")),
        )
        return fritz_plug_response(device_id)

    # --- the lamps' plugs (work package 64) -------------------------------------------------

    def plug_response(slug: str) -> web.Response:
        return _json(home.plug(slug).snapshot())

    @routes.get("/api/plugs")
    async def plugs(_request: web.Request) -> web.Response:
        return _json(home.plugs_state())

    @routes.post("/api/plugs/{slug}/button")
    async def plug_button(request: web.Request) -> web.Response:
        slug = request.match_info["slug"]
        home.plug(slug)
        data = await _body(request) if request.can_read_body else {}
        if data:
            raise BadRequest("the button takes no fields")
        home.press_plug_button(slug)
        return plug_response(slug)

    @routes.post("/api/plugs/{slug}/wifi")
    async def plug_wifi(request: web.Request) -> web.Response:
        slug = request.match_info["slug"]
        home.plug(slug)
        home.set_plug_wifi(slug, _flag(await _body(request), "connected"))
        return plug_response(slug)

    @routes.post("/api/plugs/{slug}/power")
    async def plug_power(request: web.Request) -> web.Response:
        slug = request.match_info["slug"]
        home.plug(slug)
        home.set_plug_power(slug, _flag(await _body(request), "on"))
        return plug_response(slug)

    @routes.post("/api/plugs/{slug}/settings")
    async def plug_settings(request: web.Request) -> web.Response:
        slug = request.match_info["slug"]
        home.plug(slug)
        data = await _body(request)
        unknown = set(data) - {"initial_state"}
        if unknown:
            raise BadRequest(f"unknown fields {sorted(unknown)}")
        initial = _field(data, "initial_state", str, required=False)
        if initial is not None and initial not in PLUG_INITIAL_STATES:
            raise BadRequest(f"initial_state must be one of {', '.join(PLUG_INITIAL_STATES)}")
        home.configure_plug(slug, PlugSettings(initial_state=initial))
        return plug_response(slug)

    def portasplit_response() -> web.Response:
        return _json(home.portasplit_state())

    @routes.get("/api/portasplit")
    async def portasplit(_request: web.Request) -> web.Response:
        return portasplit_response()

    @routes.post("/api/portasplit/remote")
    async def portasplit_remote(request: web.Request) -> web.Response:
        data = await _body(request)
        unknown = set(data) - {"power", "mode", "target", "fan", "swing", "preset", "out_silent"}
        if unknown:
            raise BadRequest(f"unknown fields {sorted(unknown)}")
        if not data:
            raise BadRequest("the remote needs at least one field")
        home.portasplit_remote(
            power=_optional_flag(data, "power"),
            mode=_field(data, "mode", str, required=False),
            target=_optional_number(data, "target"),
            fan=_field(data, "fan", str, required=False),
            swing=_field(data, "swing", str, required=False),
            preset=_field(data, "preset", str, required=False),
            out_silent=_optional_flag(data, "out_silent"),
        )
        return portasplit_response()

    @routes.post("/api/portasplit/settings")
    async def portasplit_settings(request: web.Request) -> web.Response:
        home.configure_portasplit(await _body(request))
        return portasplit_response()

    @routes.post("/api/portasplit/tank")
    async def portasplit_tank(request: web.Request) -> web.Response:
        home.set_portasplit_tank(_flag(await _body(request), "full"))
        return portasplit_response()

    @routes.post("/api/portasplit/power")
    async def portasplit_power(request: web.Request) -> web.Response:
        home.set_portasplit_power(_flag(await _body(request), "on"))
        return portasplit_response()

    @routes.post("/api/portasplit/network")
    async def portasplit_network(request: web.Request) -> web.Response:
        data = await _body(request)
        if "refuse_for" in data:
            home.portasplit_refuse_for(_number(data, "refuse_for"))
        else:
            home.set_portasplit_network(_field(data, "network", str))
        return portasplit_response()

    @routes.post("/api/portasplit/counter")
    async def portasplit_counter(request: web.Request) -> web.Response:
        data = await _body(request)
        unknown = set(data) - {"action", "kwh", "seconds"}
        if unknown:
            raise BadRequest(f"unknown fields {sorted(unknown)}")
        home.portasplit_counter(
            _field(data, "action", str),
            kwh=_optional_number(data, "kwh"),
            seconds=_optional_number(data, "seconds"),
        )
        return portasplit_response()

    # --- the allocators (work package 30) ---------------------------------------------------

    @routes.get("/api/wmbus/rtlwmbus")
    async def rtlwmbus(request: web.Request) -> web.StreamResponse:
        """The telegrams as rtl_wmbus prints them, one per line, for as long as the client
        reads: wmbusmeters' ``rtlwmbus:CMD(curl ...)`` in the simulated home. Between telegrams
        it looks once a second whether the client has gone, so that the handler ends with it."""
        queue: asyncio.Queue[str] = asyncio.Queue()
        stop = home.listen_telegrams(queue.put_nowait)
        response = web.StreamResponse(headers={"Content-Type": "text/plain; charset=utf-8"})
        try:
            await response.prepare(request)
            while True:
                try:
                    line = await asyncio.wait_for(queue.get(), 1)
                except TimeoutError:
                    if request.transport is None or request.transport.is_closing():
                        break
                    continue
                await response.write(f"{line}\n".encode())
        except ConnectionResetError, asyncio.CancelledError:
            pass
        finally:
            stop()
        return response

    @routes.get("/api/allocators")
    async def allocators(_request: web.Request) -> web.Response:
        return _json(home.allocators_state())

    @routes.post("/api/allocators/send")
    async def allocators_send(request: web.Request) -> web.Response:
        data = await _body(request) if request.can_read_body else {}
        unknown = set(data) - {"serial"}
        if unknown:
            raise BadRequest(f"unknown fields {sorted(unknown)}")
        home.send_telegrams(_field(data, "serial", str, required=False))
        return _json(home.allocators_state())

    @routes.post("/api/allocators/{serial}")
    async def allocator(request: web.Request) -> web.Response:
        serial = request.match_info["serial"]
        data = await _body(request)
        unknown = set(data) - {"add_units", "key"}
        if unknown or not data:
            raise BadRequest("give add_units, key or both")
        if "add_units" in data:
            home.add_allocator_units(serial, _field(data, "add_units", int))
        if "key" in data:
            raw = data["key"]
            if raw is not None and not (
                isinstance(raw, str) and len(raw) == 32 and all(c in HEX for c in raw)
            ):
                raise BadRequest("key must be 32 hexadecimal digits, or null")
            home.set_allocator_key(serial, None if raw is None else bytes.fromhex(raw))
        return _json(home.allocators_state())

    app = web.Application(middlewares=[_errors])
    app[HOME_KEY] = home
    app.add_routes(routes)
    return app
