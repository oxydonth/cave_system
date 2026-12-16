"""``python -m cave_sim``: run the simulated home against a real MQTT broker.

Configured through the environment (see ``sim/README.md``):

=========================  ===========================================  ==========================
Variable                   Meaning                                      Default
=========================  ===========================================  ==========================
``CAVE_SIM_HOME``          The home description                         ``sim/demo/home.yaml``
``CAVE_SIM_MQTT_HOST``     MQTT broker host                             ``mosquitto``
``CAVE_SIM_MQTT_PORT``     MQTT broker port                             ``1883``
``CAVE_MQTT_USER``         Broker login (concept section 4.2)           none
``CAVE_MQTT_PASSWORD``     Broker password                              none
``CAVE_FRITZ_USER``        Login the fake FRITZ!Box accepts             ``cave``
``CAVE_FRITZ_PASSWORD``    Its password (required)                      —
``CAVE_SIM_BIND``          Address the HTTP servers listen on           ``0.0.0.0``
``CAVE_SIM_FRITZ_PORT``    Fake FRITZ!Box port                          ``8480``
``CAVE_SIM_CONTROL_PORT``  Control API port                             ``8481``
``CAVE_SIM_SHELLY_PORT``   Simulated Shelly's port (with a garage door) ``8482``
``CAVE_SIM_PLUG_PORT``     The first plug's port; plug n has it + n     ``8483``
``CAVE_SIM_MIDEA_PORT``    Simulated PortaSplit's TCP port              ``6444``
``CAVE_SIM_LOG_LEVEL``     Python log level                             ``INFO``
=========================  ===========================================  ==========================

The plugs of the home description are served in its order, the first on ``CAVE_SIM_PLUG_PORT``,
the second on the port after it, and so on. With a PortaSplit in the home, the simulator also
answers Midea discovery on UDP port 6445 of ``CAVE_SIM_BIND``: the client always sends it there.

Nothing here imports Home Assistant or pytest; ``cave_sim.testing`` is not used at run time.
"""

import asyncio
import logging
import os
import signal
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from aiohttp import web

from cave_sim import control_api
from cave_sim.clock import AsyncioClock
from cave_sim.fritz import server as fritz_server
from cave_sim.home import load_home
from cave_sim.midea.protocol import DISCOVERY_PORT
from cave_sim.midea.server import MideaServer
from cave_sim.mqtt import PahoTransport
from cave_sim.runtime import SimulatedHome
from cave_sim.shelly import server as shelly_server
from cave_sim.zigbee.discovery import Settings

_LOGGER = logging.getLogger("cave_sim")

DEFAULT_HOME = Path(__file__).resolve().parent.parent / "demo" / "home.yaml"


class ConfigError(Exception):
    """The environment does not configure the simulator correctly."""


@dataclass(frozen=True)
class Config:
    """The simulator's configuration."""

    home: Path
    mqtt_host: str
    mqtt_port: int
    mqtt_user: str | None
    mqtt_password: str | None
    fritz_user: str
    fritz_password: str
    bind: str
    fritz_port: int
    control_port: int
    shelly_port: int
    plug_port: int
    midea_port: int
    log_level: str

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Config:
        """Read the configuration; raise :class:`ConfigError` naming the variable at fault."""

        def port(name: str, default: int) -> int:
            raw = env.get(name, str(default))
            if not raw.isdigit() or not 0 < int(raw) < 65536:
                raise ConfigError(f"{name} must be a port number, got {raw!r}")
            return int(raw)

        fritz_password = env.get("CAVE_FRITZ_PASSWORD", "")
        if not fritz_password:
            raise ConfigError("CAVE_FRITZ_PASSWORD must be set: the fake FRITZ!Box needs a login")
        return cls(
            home=Path(env.get("CAVE_SIM_HOME", str(DEFAULT_HOME))),
            mqtt_host=env.get("CAVE_SIM_MQTT_HOST", "mosquitto"),
            mqtt_port=port("CAVE_SIM_MQTT_PORT", 1883),
            mqtt_user=env.get("CAVE_MQTT_USER") or None,
            mqtt_password=env.get("CAVE_MQTT_PASSWORD") or None,
            fritz_user=env.get("CAVE_FRITZ_USER") or "cave",
            fritz_password=fritz_password,
            # All interfaces of its container; compose.sim.yaml publishes the ports on 127.0.0.1.
            bind=env.get("CAVE_SIM_BIND", "0.0.0.0"),  # noqa: S104
            fritz_port=port("CAVE_SIM_FRITZ_PORT", 8480),
            control_port=port("CAVE_SIM_CONTROL_PORT", 8481),
            shelly_port=port("CAVE_SIM_SHELLY_PORT", 8482),
            plug_port=port("CAVE_SIM_PLUG_PORT", 8483),
            midea_port=port("CAVE_SIM_MIDEA_PORT", 6444),
            log_level=env.get("CAVE_SIM_LOG_LEVEL", "INFO").upper(),
        )


def plug_ports(config: Config, count: int) -> list[int]:
    """The ports of ``count`` plugs, in the order of the home description: the first on
    ``CAVE_SIM_PLUG_PORT``, each next one on the port after."""
    ports = [config.plug_port + index for index in range(count)]
    if ports and ports[-1] > 65535:
        raise ConfigError(
            f"CAVE_SIM_PLUG_PORT is {config.plug_port}: no port is left for each of {count} plugs"
        )
    return ports


async def run(config: Config) -> None:
    """Run until SIGTERM or SIGINT."""
    loop = asyncio.get_running_loop()
    spec = load_home(config.home)
    ports = plug_ports(config, len(spec.plugs))
    settings = Settings()
    started = asyncio.Event()

    def to_loop(callback: Callable[[], None]) -> None:
        """Move a callback from paho's network thread onto the event loop."""
        loop.call_soon_threadsafe(callback)

    def on_connected() -> None:
        if not started.is_set():
            started.set()
        else:
            _LOGGER.info("Reconnected; republishing bridge state and device states")
            home.republish_states()

    transport = PahoTransport(
        config.mqtt_host,
        config.mqtt_port,
        dispatch=to_loop,
        username=config.mqtt_user,
        password=config.mqtt_password,
        will=(f"{settings.base_topic}/bridge/state", '{"state":"offline"}'),
        on_connected=on_connected,
    )
    home = SimulatedHome(
        spec,
        AsyncioClock(loop),
        transport,
        fritz_username=config.fritz_user,
        fritz_password=config.fritz_password,
        settings=settings,
        connected=transport.connected.is_set,
    )

    servers = [
        (fritz_server.create_app(home.fritzbox), config.fritz_port),
        (control_api.create_app(home), config.control_port),
    ]
    if home.shelly is not None:
        servers.append((shelly_server.create_app(home.shelly), config.shelly_port))
    for plug, plug_port in zip(home.plugs.values(), ports, strict=True):
        servers.append((shelly_server.create_app(plug), plug_port))
    runners = []
    for app, port in servers:
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, config.bind, port).start()
        runners.append(runner)
    _LOGGER.info(
        "Fake FRITZ!Box on %s:%s, control API on %s:%s",
        config.bind,
        config.fritz_port,
        config.bind,
        config.control_port,
    )
    if home.shelly is not None:
        _LOGGER.info(
            "Simulated Shelly 1 Gen4 %r on %s:%s",
            home.shelly.device_id,
            config.bind,
            config.shelly_port,
        )
    for plug, plug_port in zip(home.plugs.values(), ports, strict=True):
        _LOGGER.info(
            "Simulated Shelly Plug M Gen3 %r on %s:%s", plug.device_id, config.bind, plug_port
        )

    midea: MideaServer | None = None
    if home.portasplit is not None and home.portasplit_identity is not None:
        midea = MideaServer(
            home.portasplit,
            home.portasplit_identity,
            host=config.bind,
            port=config.midea_port,
            discovery_port=DISCOVERY_PORT,
        )
        await midea.start()
        _LOGGER.info(
            "Simulated PortaSplit %d on %s:%s, discovery on UDP port %s",
            home.portasplit_identity.device_id,
            config.bind,
            config.midea_port,
            DISCOVERY_PORT,
        )

    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    transport.start()
    _LOGGER.info("Connecting to MQTT broker %s:%s", config.mqtt_host, config.mqtt_port)
    started_or_stopped = asyncio.ensure_future(started.wait())
    stopping = asyncio.ensure_future(stop.wait())
    await asyncio.wait({started_or_stopped, stopping}, return_when=asyncio.FIRST_COMPLETED)
    if started.is_set():
        home.start()
        _LOGGER.info(
            "Simulating %d devices in %d rooms from %s",
            len(home.devices),
            len(home.rooms),
            config.home,
        )
        await stopping
    started_or_stopped.cancel()

    home.stop()
    if midea is not None:
        await midea.stop()
    await asyncio.to_thread(
        transport.stop, (f"{settings.base_topic}/bridge/state", '{"state":"offline"}')
    )
    for runner in runners:
        await runner.cleanup()


def main() -> int:
    """Entry point."""
    try:
        config = Config.from_env(os.environ)
    except ConfigError as error:
        logging.basicConfig(level=logging.ERROR)
        _LOGGER.error("%s", error)
        return 2
    logging.basicConfig(
        level=config.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    try:
        asyncio.run(run(config))
    except ConfigError as error:
        _LOGGER.error("%s", error)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
