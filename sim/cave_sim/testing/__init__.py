"""Simulated homes inside Home Assistant's test harness.

This is the interface the simulator tests, the demo test (WP6) and the device tests (WP7) use. It
wires a :class:`~cave_sim.runtime.SimulatedHome` into a Home Assistant instance from
``pytest-homeassistant``, Home Assistant's own test library:

* The Zigbee2MQTT stand-in talks to an in-process MQTT broker
  (:class:`~cave_sim.mqtt.InMemoryBroker`). Home Assistant's real MQTT integration is connected to
  the same broker through the test library's mocked paho client, so discovery, state and commands
  flow both ways as with Mosquitto, including retained messages.
* The fake FRITZ!Box serves HTTP on ``127.0.0.1`` (the only address the test library lets sockets
  reach) and Home Assistant's real ``fritzbox`` integration is set up against it with its config
  flow.
* With a garage door, the simulated Shelly 1 Gen4 serves ``/shelly`` and its RPC WebSocket on
  ``127.0.0.1`` too, and Home Assistant's real ``shelly`` integration is set up against it with
  its config flow, so ``aioshelly`` talks to it as to a device. The integration needs Bluetooth and
  zeroconf, which the test library's ``mock_bluetooth`` and ``mock_async_zeroconf`` fixtures stand
  in for.
* With plugs, each simulated Shelly Plug M Gen3 serves ``/shelly`` and its RPC WebSocket on a port
  of its own on ``127.0.0.1``, and gets its own entry of the ``shelly`` integration through the
  same config flow (:attr:`SimulatedHomeHandle.plug_entries`, by the plug's slug). With
  ``setup_plugs=False`` the plugs listen and have no entry until
  :meth:`SimulatedHomeHandle.async_setup_plugs`, as after a restart in which the Shelly entries
  load after everything else.
* With a PortaSplit, the simulated unit serves its TCP port on ``127.0.0.1``, and Home Assistant's
  real ``midea`` integration is set up against it with its manual config flow
  (:meth:`SimulatedHomeHandle.async_setup_midea`, not by default). That flow discovers the unit
  first, on UDP port 6445, which ``midea-local`` fixes; the simulator answers there only during
  the flow, and one test at a time across the pipeline's parallel test processes
  (:func:`midea_discovery`). ``midea-local``'s search of the whole network, which the
  integration runs when it cannot reach the unit at setup, is pointed at ``127.0.0.1``
  (:data:`MIDEA_BROADCAST`), so that no test sends anything into the network it runs in.
* The simulators run on :class:`HassClock`, Home Assistant's clock. Move time with
  :func:`async_advance`, or with ``freezer.tick`` and ``async_fire_time_changed`` yourself.

Usage, with the fixture from :mod:`cave_sim.testing.fixtures` imported into a ``conftest.py``::

    async def test_window(hass, simulated_home, freezer):
        sim = await simulated_home(DEMO_HOME)
        sim.home.set_window("wohnzimmer_fenster", True)
        await hass.async_block_till_done()
        assert hass.states.get("binary_sensor.wohnzimmer_fenster_contact").state == "on"

Without the fixture, call :func:`async_start_simulated_home` with the ``mqtt_client_mock`` and
``mqtt_mock_entry`` fixtures and with sockets enabled (the ``socket_enabled`` fixture), and await
:meth:`SimulatedHomeHandle.async_stop` at the end.

This module imports Home Assistant and its test library. Nothing in the simulator's runtime path
(``python -m cave_sim``) imports it.
"""

import asyncio
import contextlib
import fcntl
import itertools
import tempfile
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any, Final, Protocol
from unittest.mock import Mock, patch

from aiohttp import web
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockMqttReasonCode,
    async_fire_mqtt_message,
    async_fire_time_changed,
)

from cave_sim.clock import TimerHandle
from cave_sim.fritz import server as fritz_server
from cave_sim.home import HomeSpec, load_home
from cave_sim.midea.protocol import DISCOVERY_PORT
from cave_sim.midea.server import MideaServer
from cave_sim.mqtt import InMemoryBroker
from cave_sim.runtime import SimulatedHome
from cave_sim.shelly import server as shelly_server

DEMO_HOME: Final = Path(__file__).resolve().parents[2] / "demo" / "home.yaml"
HOME_ASSISTANT_CLIENT: Final = "homeassistant"
SIMULATOR_CLIENT: Final = "cave-sim"
# Obviously fake credentials for the fake FRITZ!Box.
FRITZ_USERNAME: Final = "cave-test"
FRITZ_PASSWORD: Final = "not-a-real-password"  # noqa: S105
# The title the Midea integration gives an air conditioner set up by hand, which its entity IDs
# start with: climate.air_conditioner and so on (sim/README.md).
MIDEA_TITLE: Final = "Air Conditioner"
# Where midea-local's search of the whole network goes in these tests: nowhere but here.
MIDEA_BROADCAST: Final = ("127.0.0.1",)
# Held while a test's simulator answers Midea discovery on UDP port 6445, which every test
# process shares.
MIDEA_DISCOVERY_LOCK: Final = Path(tempfile.gettempdir()) / "cave-sim-midea-discovery.lock"


_VERSION_NOTE = (
    "cave_sim.testing was written for Home Assistant 2026.11.3 and relies on {}; "
    "update cave_sim.testing for this Home Assistant version"
)


def _internal(obj: Any, name: str) -> Any:
    """An internal attribute of Home Assistant that this module relies on, or a clear error."""
    try:
        return getattr(obj, name)
    except AttributeError:
        raise RuntimeError(_VERSION_NOTE.format(name)) from None


class HassClock:
    """Home Assistant's clock: ``dt_util.utcnow()`` and the event loop's timers.

    Timers scheduled here fire when the tests move time the way Home Assistant's own tests do, with
    ``freezer.tick`` and ``async_fire_time_changed``.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._handles: list[asyncio.TimerHandle] = []

    def now(self) -> float:
        """Home Assistant's current time."""
        return dt_util.utcnow().timestamp()

    def call_later(self, delay: float, callback: Callable[[], None]) -> TimerHandle:
        """Run ``callback`` on the event loop ``delay`` seconds from now."""
        self._handles = [handle for handle in self._handles if not handle.cancelled()]
        handle = self._hass.loop.call_later(max(delay, 0.0), callback)
        self._handles.append(handle)
        return handle

    def cancel_all(self) -> None:
        """Cancel every timer still pending, so that none lingers after the test."""
        for handle in self._handles:
            handle.cancel()
        self._handles.clear()


def hass_dispatcher(hass: HomeAssistant) -> Callable[[Callable[[], None]], None]:
    """Deliver broker messages as tracked tasks, so ``async_block_till_done`` waits for them."""

    async def run(callback: Callable[[], None]) -> None:
        callback()

    def dispatch(callback: Callable[[], None]) -> None:
        hass.async_create_task(run(callback), eager_start=False)

    return dispatch


@dataclass
class _PublishInfo:
    mid: int
    rc: int = 0


def connect_hass_to_broker(
    hass: HomeAssistant, broker: InMemoryBroker, mqtt_client_mock: Any
) -> None:
    """Route Home Assistant's mocked paho client through ``broker``.

    ``mqtt_client_mock`` is the test library's fixture of that name. Home Assistant's subscriptions
    become broker subscriptions (and receive retained messages, as from a real broker), its
    publications go to the broker, and the broker's deliveries are fed into Home Assistant's MQTT
    client. Call before setting up the MQTT config entry.
    """

    def deliver(topic: str, payload: bytes, qos: int, retain: bool) -> None:
        async_fire_mqtt_message(hass, topic, payload, qos, retain)

    broker.connect(HOME_ASSISTANT_CLIENT, deliver)
    original_subscribe = mqtt_client_mock.subscribe.side_effect
    original_unsubscribe = mqtt_client_mock.unsubscribe.side_effect
    mids = itertools.count(1_000_000)

    def topics(topic_or_list: Any) -> list[str]:
        if isinstance(topic_or_list, str):
            return [topic_or_list]
        return [item[0] if isinstance(item, tuple) else item for item in topic_or_list]

    def subscribe(topic_or_list: Any, qos: int = 0, **kwargs: Any) -> Any:
        result = original_subscribe(topic_or_list, qos, **kwargs)
        for topic in topics(topic_or_list):
            broker.subscribe(HOME_ASSISTANT_CLIENT, topic)
        return result

    def unsubscribe(topic_or_list: Any, **kwargs: Any) -> Any:
        result = original_unsubscribe(topic_or_list, **kwargs)
        for topic in topics(topic_or_list):
            broker.unsubscribe(HOME_ASSISTANT_CLIENT, topic)
        return result

    def publish(
        topic: str, payload: Any = None, qos: int = 0, retain: bool = False, properties: Any = None
    ) -> _PublishInfo:
        broker.publish(HOME_ASSISTANT_CLIENT, topic, payload or b"", qos=qos, retain=retain)
        mid = next(mids)
        hass.loop.call_soon(mqtt_client_mock.on_publish, Mock(), 0, mid, MockMqttReasonCode(), None)
        return _PublishInfo(mid)

    mqtt_client_mock.subscribe.side_effect = subscribe
    mqtt_client_mock.unsubscribe.side_effect = unsubscribe
    mqtt_client_mock.publish.side_effect = publish


class MqttEntrySetup(Protocol):
    """The ``mqtt_mock_entry`` fixture: sets up Home Assistant's MQTT integration."""

    def __call__(self) -> Awaitable[Any]:
        """Set up the MQTT config entry."""


@dataclass
class SimulatedHomeHandle:
    """A running simulated home inside a Home Assistant test."""

    hass: HomeAssistant
    home: SimulatedHome
    broker: InMemoryBroker
    clock: HassClock
    mqtt_client_mock: Any
    fritz_url: str
    fritz_username: str = FRITZ_USERNAME
    fritz_password: str = FRITZ_PASSWORD
    fritz_entry: ConfigEntry | None = None
    shelly_port: int | None = None
    shelly_entry: ConfigEntry | None = None
    plug_ports: dict[str, int] = field(default_factory=dict)
    """Each plug's port on 127.0.0.1, by its slug."""
    plug_entries: dict[str, ConfigEntry] = field(default_factory=dict)
    """Each plug's entry of the ``shelly`` integration, by its slug, once set up."""
    midea_server: MideaServer | None = None
    midea_entry: ConfigEntry | None = None
    _runner: web.AppRunner | None = field(default=None, repr=False)
    _shelly_runner: web.AppRunner | None = field(default=None, repr=False)
    _plug_runners: list[web.AppRunner] = field(default_factory=list, repr=False)
    _broadcast: Any = field(default=None, repr=False)

    def midea_input(self) -> dict[str, Any]:
        """What a person types into the Midea integration's manual step for this unit."""
        spec = self.home.spec.portasplit
        if spec is None or self.midea_server is None:
            raise RuntimeError("this home has no PortaSplit, so there is no Midea unit to set up")
        return {
            "device_id": spec.appliance_id,
            "type": 0xAC,
            "ip_address": "127.0.0.1",
            "port": self.midea_server.port,
            "protocol": 3,
            "model": spec.model,
            "subtype": spec.subtype,
            "token": spec.token_hex,
            "key": spec.key_hex,
        }

    async def async_setup_midea(self, **changes: Any) -> ConfigEntry:
        """Set up Home Assistant's ``midea`` integration with its manual config flow, once.

        The flow is the one a person goes through in the UI: the menu's "manually", then the
        unit's appliance ID, address, port, protocol, model, subtype, token and key
        (:meth:`midea_input`, with ``changes`` applied). The flow discovers the unit on the
        address before it connects; the simulator answers for the flow's duration only.
        """
        if self.midea_entry is not None:
            return self.midea_entry
        result = await self.async_midea_flow(**changes)
        if result.get("type") != "create_entry":
            raise RuntimeError(f"midea config flow did not create an entry: {result}")
        await self.hass.async_block_till_done()
        entry: ConfigEntry = result["result"]
        self.midea_entry = entry
        return entry

    async def async_midea_flow(self, **changes: Any) -> dict[str, Any]:
        """Go through the Midea integration's manual step and return its result, whatever it is."""
        server = self.midea_server
        if server is None:
            raise RuntimeError("this home has no PortaSplit, so there is no Midea unit to set up")
        result: Any = await self.hass.config_entries.flow.async_init(
            "midea", context={"source": "user"}
        )
        if result.get("type") != "menu" or "manually" not in result.get("menu_options", ()):
            raise RuntimeError(f"midea config flow did not offer the manual step: {result}")
        result = await self.hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": "manually"}
        )
        async with midea_discovery(server, self.hass.async_add_executor_job):
            result = await self.hass.config_entries.flow.async_configure(
                result["flow_id"], {**self.midea_input(), **changes}
            )
        return dict(result)

    async def async_setup_shelly(self, password: str | None = None) -> ConfigEntry:
        """Set up Home Assistant's ``shelly`` integration with its config flow, once.

        The flow is the one a person goes through in the UI: no device discovered, so the manual
        step with the address and port, then the password if the device asks for one. The
        password is the device's own unless ``password`` is given.
        """
        if self.shelly_entry is not None:
            return self.shelly_entry
        shelly = self.home.shelly
        if shelly is None or self.shelly_port is None:
            raise RuntimeError("this home has no garage door, so there is no Shelly to set up")
        self.shelly_entry = await self._async_shelly_flow(
            self.shelly_port, password if password is not None else shelly.password
        )
        return self.shelly_entry

    async def async_setup_plug(self, slug: str, password: str | None = None) -> ConfigEntry:
        """Set up the plug of that slug with the ``shelly`` integration's config flow, once.

        The same flow as :meth:`async_setup_shelly`: the plug's address and port, then its
        password if it asks for one (its own unless ``password`` is given).
        """
        if slug in self.plug_entries:
            return self.plug_entries[slug]
        if slug not in self.plug_ports:
            raise RuntimeError(f"this home has no plug {slug!r}")
        plug = self.home.plug(slug)
        self.plug_entries[slug] = await self._async_shelly_flow(
            self.plug_ports[slug], password if password is not None else plug.password
        )
        return self.plug_entries[slug]

    async def async_setup_plugs(self) -> dict[str, ConfigEntry]:
        """Set up every plug that has no entry yet, in the order of the home description."""
        for slug in self.plug_ports:
            await self.async_setup_plug(slug)
        return dict(self.plug_entries)

    async def _async_shelly_flow(self, port: int, password: str | None) -> ConfigEntry:
        """The ``shelly`` integration's config flow as a person goes through it in the UI: no
        device discovered, so the manual step with the address and port, then the password if
        the device asks for one."""
        result = await self.hass.config_entries.flow.async_init(
            "shelly", context={"source": "user"}
        )
        if result.get("step_id") != "user_manual":
            raise RuntimeError(f"shelly config flow did not ask for the address: {result}")
        result = await self.hass.config_entries.flow.async_configure(
            result["flow_id"], {"host": "127.0.0.1", "port": port}
        )
        if result.get("step_id") == "credentials":
            result = await self.hass.config_entries.flow.async_configure(
                result["flow_id"], {"password": password}
            )
        if result.get("type") != "create_entry":
            raise RuntimeError(f"shelly config flow did not create an entry: {result}")
        await self.hass.async_block_till_done()
        entry: ConfigEntry = result["result"]
        return entry

    async def async_setup_fritzbox(self) -> ConfigEntry:
        """Set up Home Assistant's ``fritzbox`` integration with its config flow, once."""
        if self.fritz_entry is not None:
            return self.fritz_entry
        result = await self.hass.config_entries.flow.async_init(
            "fritzbox",
            context={"source": "user"},
            data={
                "url": self.fritz_url,
                "username": self.fritz_username,
                "password": self.fritz_password,
                "verify_ssl": False,
            },
        )
        if result.get("type") != "create_entry":
            raise RuntimeError(f"fritzbox config flow did not create an entry: {result}")
        await self.hass.async_block_till_done()
        self.fritz_entry = result["result"]
        return self.fritz_entry

    async def async_refresh_fritzbox(self) -> None:
        """Make Home Assistant poll the FRITZ!Box now instead of waiting for its 30 s interval."""
        if self.fritz_entry is None:
            raise RuntimeError("the fritzbox integration is not set up")
        await self.fritz_entry.runtime_data.async_refresh()
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def async_flush_subscriptions(self) -> None:
        """Let Home Assistant send the MQTT subscriptions it has queued, and wait for the replies.

        Home Assistant's MQTT client subscribes after a cooldown of 0.5 s of real time; only then
        does the broker deliver retained messages (discovery, availability) to it, as a real broker
        would. Rather than wait, this runs the client's subscribe job at once (its debouncer,
        ``homeassistant/components/mqtt/util.py`` ``EnsureJobAfterCooldown`` in 2026.11.3), repeated
        until discovery has stopped creating entities that subscribe to further topics. Call it
        after anything that makes Home Assistant subscribe, such as reloading the MQTT entry.
        """
        mqtt_client = self.hass.data["mqtt"].client
        client = getattr(mqtt_client, "_mock_wraps", None) or mqtt_client
        for _ in range(10):
            before = self.broker.subscriptions(HOME_ASSISTANT_CLIENT)
            await _internal(client, "_subscribe_debouncer").async_execute()
            await self.hass.async_block_till_done()
            if self.broker.subscriptions(HOME_ASSISTANT_CLIENT) == before:
                return
        raise RuntimeError("Home Assistant kept subscribing to new MQTT topics")

    async def async_stop(self) -> None:
        """Stop the simulators, their timers and the fake FRITZ!Box's HTTP server.

        Also closes the mocked MQTT connection's socket, which stops the MQTT client's periodic
        timer; the test library's mock opens that socket but never closes it.
        """
        self.home.stop()
        self.clock.cancel_all()
        if self.hass.data.get("mqtt") is not None:
            on_socket_close = self.mqtt_client_mock.on_socket_close
            if isinstance(on_socket_close, Mock):
                # Home Assistant did not install its handler, so this is not the client we know.
                raise RuntimeError(_VERSION_NOTE.format("the MQTT client's on_socket_close"))
            on_socket_close(self.mqtt_client_mock, None, Mock(fileno=Mock(return_value=-1)))
        for entry in (self.shelly_entry, *self.plug_entries.values(), self.midea_entry):
            if entry is not None and entry.state.recoverable:
                await self.hass.config_entries.async_unload(entry.entry_id)
                await self.hass.async_block_till_done()
        if self.midea_server is not None:
            await self.midea_server.stop()
        if self._broadcast is not None:
            self._broadcast.stop()
            self._broadcast = None
        for runner in (self._runner, self._shelly_runner, *self._plug_runners):
            if runner is not None:
                await runner.cleanup()
        self._runner = self._shelly_runner = None
        self._plug_runners = []


async def async_start_simulated_home(
    hass: HomeAssistant,
    home: HomeSpec | Path | str,
    *,
    mqtt_client_mock: Any,
    mqtt_mock_entry: MqttEntrySetup,
    setup_fritzbox: bool = True,
    setup_shelly: bool = True,
    setup_plugs: bool = True,
    setup_midea: bool = False,
) -> SimulatedHomeHandle:
    """Start a simulated home and connect Home Assistant's MQTT and FRITZ! integrations to it.

    ``home`` is a :class:`~cave_sim.home.HomeSpec` or the path of a ``home.yaml``. The MQTT
    integration is set up through ``mqtt_mock_entry``; the ``fritzbox`` integration is set up when
    the home has a FRITZ! thermostat and ``setup_fritzbox`` is true, and the ``shelly``
    integration when the home has a garage door and ``setup_shelly`` is true (which needs the test
    library's ``mock_bluetooth`` and ``mock_async_zeroconf``); each plug gets its own ``shelly``
    entry when ``setup_plugs`` is true, and otherwise listens until
    :meth:`SimulatedHomeHandle.async_setup_plugs`. The ``midea`` integration is set up
    when the home has a PortaSplit and ``setup_midea`` is true; without it the unit listens, and a
    test sets it up with :meth:`SimulatedHomeHandle.async_setup_midea`. When this returns, every
    entity exists and shows the devices' current state: the states are published once more after
    Home Assistant has processed discovery, as Zigbee2MQTT does 30 s after Home Assistant's birth
    message (and the outdoor sensor, if the home has one).
    """
    spec = home if isinstance(home, HomeSpec) else load_home(Path(home))
    broker = InMemoryBroker(hass_dispatcher(hass))
    connect_hass_to_broker(hass, broker, mqtt_client_mock)
    clock = HassClock(hass)
    simulated = SimulatedHome(
        spec,
        clock,
        broker.client(SIMULATOR_CLIENT),
        fritz_username=FRITZ_USERNAME,
        fritz_password=FRITZ_PASSWORD,
    )
    runner = web.AppRunner(fritz_server.create_app(simulated.fritzbox), access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = runner.addresses[0][1]
    handle = SimulatedHomeHandle(
        hass,
        simulated,
        broker,
        clock,
        mqtt_client_mock,
        fritz_url=f"http://127.0.0.1:{port}",
        _runner=runner,
    )
    if simulated.shelly is not None:
        shelly_runner = web.AppRunner(shelly_server.create_app(simulated.shelly), access_log=None)
        await shelly_runner.setup()
        shelly_site = web.TCPSite(shelly_runner, "127.0.0.1", 0)
        await shelly_site.start()
        handle._shelly_runner = shelly_runner
        handle.shelly_port = shelly_runner.addresses[0][1]
    for slug, plug in simulated.plugs.items():
        plug_runner = web.AppRunner(shelly_server.create_app(plug), access_log=None)
        await plug_runner.setup()
        await web.TCPSite(plug_runner, "127.0.0.1", 0).start()
        handle._plug_runners.append(plug_runner)
        handle.plug_ports[slug] = plug_runner.addresses[0][1]
    if simulated.portasplit is not None and simulated.portasplit_identity is not None:
        handle.midea_server = MideaServer(simulated.portasplit, simulated.portasplit_identity)
        await handle.midea_server.start()
        handle._broadcast = patch(
            "midealocal.discover.enum_all_broadcast", return_value=list(MIDEA_BROADCAST)
        )
        handle._broadcast.start()
    try:
        simulated.start()
        await mqtt_mock_entry()
        await hass.async_block_till_done()
        await handle.async_flush_subscriptions()
        simulated.republish_states()
        await hass.async_block_till_done()
        if setup_fritzbox and simulated.fritzbox.has_devices():
            await handle.async_setup_fritzbox()
        if setup_shelly and simulated.shelly is not None:
            await handle.async_setup_shelly()
        if setup_plugs:
            await handle.async_setup_plugs()
        if setup_midea and simulated.portasplit is not None:
            await handle.async_setup_midea()
    except BaseException:
        await handle.async_stop()
        raise
    return handle


@contextlib.asynccontextmanager
async def midea_discovery(
    server: MideaServer,
    run_blocking: Callable[..., Awaitable[Any]] = asyncio.to_thread,
) -> AsyncIterator[None]:
    """Let ``server`` answer Midea discovery on ``127.0.0.1``, UDP port 6445, while the body runs.

    ``midea-local`` always sends discovery to that port, so the test processes that run in
    parallel take turns, through a lock on :data:`MIDEA_DISCOVERY_LOCK`. ``run_blocking`` waits
    for the lock off the event loop: ``hass.async_add_executor_job`` in a test with Home
    Assistant, whose clean-up check counts threads.
    """
    with MIDEA_DISCOVERY_LOCK.open("a") as lock:
        await run_blocking(fcntl.flock, lock.fileno(), fcntl.LOCK_EX)
        try:
            await server.start_discovery(DISCOVERY_PORT)
            yield
        finally:
            await server.stop_discovery()
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


async def async_advance(
    hass: HomeAssistant, freezer: Any, seconds: float, step: float = 60.0
) -> None:
    """Move Home Assistant's and the simulators' time forward by ``seconds``, in ``step`` steps.

    ``freezer`` is the ``freezer`` fixture. Each step fires every timer that has fallen due, so
    periodic work (the room model, reporting, the FRITZ! integration's polling) runs once per step.
    """
    remaining = seconds
    while remaining > 0:
        delta = min(step, remaining)
        freezer.tick(timedelta(seconds=delta))
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)
        remaining -= delta
