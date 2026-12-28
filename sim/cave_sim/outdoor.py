"""A simulated outdoor temperature sensor for Home Assistant's MQTT discovery (concept section 5.7).

Met.no's address is fixed in Home Assistant's Met.no integration, so the demo and the end-to-end
tests cannot point it at a fake one. They use this sensor instead, which ``outdoor_temperature``
in ``heating.yaml`` may name. It is not a Zigbee2MQTT device but a small publisher of its own: one
``sensor`` entity on one device, for Home Assistant's real MQTT integration. Its value is the
home's outdoor temperature, the one the room model loses heat to.

With ``humidity`` set, a second ``sensor`` of the same device, ``sensor.<object ID>_humidity``
(concept section 5.14): the same availability, its own discovery and state topics, and the same
moments of publishing. Its value is fixed: nothing in the room model reads it.

What it publishes, for a sensor named ``Balkon`` (object ID ``balkon``):

* ``<discovery prefix>/sensor/cave_sim/balkon_temperature/config``, retained: device class
  ``temperature``, unit ``°C``, state class ``measurement``, ``default_entity_id``
  ``sensor.balkon_temperature``, a unique ID, the device ``Balkon``, the topics below and
  ``force_update``. Home Assistant's MQTT sensor writes its state only when it changed; with
  ``force_update`` it writes every message, so that ``last_reported`` moves while the value is
  steady, as a weather entity renews it at every poll. ``last_changed`` moves with it.
* ``cave_sim/outdoor/balkon/availability``: ``online`` or ``offline``, retained.
* ``cave_sim/outdoor/balkon/temperature``: the temperature in °C rounded to 0.1, not retained, so
  that Home Assistant never takes an old value for a fresh one after its restart. It is published
  at start, after every step of the room model, at once when the temperature is set, when the
  sensor comes online again, and 30 s after Home Assistant announces itself on
  ``<discovery prefix>/status`` with ``online`` (as the Zigbee2MQTT stand-in does); never while
  the sensor is offline.
"""

import json
from collections.abc import Callable
from typing import Any, Final

from cave_sim.clock import Clock, Timer
from cave_sim.home import object_id_from_name
from cave_sim.mqtt import MqttTransport
from cave_sim.zigbee.bridge import HOME_ASSISTANT_REPUBLISH_DELAY

BASE_TOPIC: Final = "cave_sim/outdoor"
NODE_ID: Final = "cave_sim"


def format_temperature(value: float) -> str:
    """The state payload: °C with one decimal, never ``-0.0``."""
    return f"{round(value, 1) + 0.0:.1f}"


class OutdoorSensor:
    """One simulated outdoor temperature sensor on the broker."""

    def __init__(
        self,
        transport: MqttTransport,
        clock: Clock,
        name: str,
        temperature: Callable[[], float],
        *,
        discovery_prefix: str = "homeassistant",
        humidity: float | None = None,
    ) -> None:
        self.transport = transport
        self.name = name
        self.object_id = object_id_from_name(name)
        self._temperature = temperature
        self.humidity = humidity
        self.discovery_prefix = discovery_prefix
        self.online = True
        self.started = False
        self._republish = Timer(clock, self.publish_state)

    # --- names and topics -------------------------------------------------------------------

    @property
    def entity_id(self) -> str:
        """The entity ID Home Assistant gives the sensor."""
        return f"sensor.{self.object_id}_temperature"

    @property
    def unique_id(self) -> str:
        """The entity's unique ID in Home Assistant's registry."""
        return f"cave_sim_outdoor_{self.object_id}_temperature"

    @property
    def discovery_topic(self) -> str:
        """Where the discovery message is published, retained."""
        return f"{self.discovery_prefix}/sensor/{NODE_ID}/{self.object_id}_temperature/config"

    @property
    def state_topic(self) -> str:
        """Where the temperature is published, not retained."""
        return f"{BASE_TOPIC}/{self.object_id}/temperature"

    @property
    def availability_topic(self) -> str:
        """Where ``online`` or ``offline`` is published, retained."""
        return f"{BASE_TOPIC}/{self.object_id}/availability"

    def discovery_payload(self) -> dict[str, Any]:
        """The discovery message: one temperature sensor on a device of its own."""
        return {
            "availability_topic": self.availability_topic,
            "default_entity_id": self.entity_id,
            "device": {
                "identifiers": [f"cave_sim_outdoor_{self.object_id}"],
                "manufacturer": "cave_system",
                "model": "Simulated outdoor temperature sensor",
                "name": self.name,
            },
            "device_class": "temperature",
            "force_update": True,
            "origin": {"name": "cave_sim"},
            "state_class": "measurement",
            "state_topic": self.state_topic,
            "unique_id": self.unique_id,
            "unit_of_measurement": "°C",
        }

    @property
    def humidity_discovery_topic(self) -> str:
        """Where the humidity sensor's discovery message is published, retained."""
        return f"{self.discovery_prefix}/sensor/{NODE_ID}/{self.object_id}_humidity/config"

    @property
    def humidity_topic(self) -> str:
        """Where the humidity is published, not retained."""
        return f"{BASE_TOPIC}/{self.object_id}/humidity"

    def humidity_discovery_payload(self) -> dict[str, Any]:
        """The discovery message of the humidity sensor, on the temperature sensor's device."""
        return self.discovery_payload() | {
            "default_entity_id": f"sensor.{self.object_id}_humidity",
            "device_class": "humidity",
            "state_topic": self.humidity_topic,
            "unique_id": f"cave_sim_outdoor_{self.object_id}_humidity",
            "unit_of_measurement": "%",
        }

    # --- running ----------------------------------------------------------------------------

    def start(self) -> None:
        """Come online: listen for Home Assistant, publish discovery, availability and state."""
        self.started = True
        self.transport.subscribe(f"{self.discovery_prefix}/status", self._on_ha_status)
        self.transport.publish(
            self.discovery_topic,
            json.dumps(self.discovery_payload(), sort_keys=True, ensure_ascii=False),
            qos=1,
            retain=True,
        )
        if self.humidity is not None:
            self.transport.publish(
                self.humidity_discovery_topic,
                json.dumps(self.humidity_discovery_payload(), sort_keys=True, ensure_ascii=False),
                qos=1,
                retain=True,
            )
        self._publish_availability()
        self.publish_state()

    def publish_state(self) -> None:
        """Publish the current temperature, unless the sensor is offline or not started."""
        if self.started and self.online:
            self.transport.publish(self.state_topic, format_temperature(self._temperature()))
            if self.humidity is not None:
                self.transport.publish(self.humidity_topic, format_temperature(self.humidity))

    def set_online(self, online: bool) -> None:
        """Take the sensor offline (unavailable, silent) or bring it back with its value."""
        self.online = online
        if not self.started:
            return
        self._publish_availability()
        self.publish_state()

    def _publish_availability(self) -> None:
        self.transport.publish(
            self.availability_topic, "online" if self.online else "offline", qos=1, retain=True
        )

    def _on_ha_status(self, _topic: str, payload: bytes) -> None:
        if payload.decode(errors="replace").lower() == "online":
            self._republish.start(HOME_ASSISTANT_REPUBLISH_DELAY)

    def snapshot(self) -> dict[str, Any]:
        """What the control API shows of the sensor."""
        return {"name": self.name, "entity_id": self.entity_id, "online": self.online}
