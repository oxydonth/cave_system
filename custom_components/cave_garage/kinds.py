"""Rule G9 in the running system: which entities may say that a phone is at home.

Without a light barrier, a phone at home and the arrival are taken only from entities that
cannot be the phone's location (concept section 13.3, G9). A file cannot say what an entity is,
so the validator checks the domain and this module checks the rest, every time it is asked:

* A **device tracker** counts only if its ``source_type`` is ``router``: the FRITZ!Box's
  tracker of the phone (FRITZ!Box Tools) is one. A tracker of the phone app (``gps``) is refused.
* A **binary sensor** counts only if it is the helper for the phone app's Wi-Fi connection: a
  template binary sensor created as a helper in Home Assistant's UI (a config entry of the
  ``template`` integration whose ``template_type`` is ``binary_sensor``), whose state template
  names exactly one entity, in quotes, and reads nothing else, and that entity is a sensor of
  the phone app (``mobile_app``) for the Wi-Fi connection: Android's ``wifi_connection`` or
  ``wifi_bssid``, iOS's ``connectivity_ssid`` or ``connectivity_bssid``. The app registers its
  sensors with the unique ID ``<webhook id>_<sensor id>`` (Home Assistant 2026.12.2, as 2026.11.3,
  ``mobile_app/webhook.py``, ``_gen_unique_id``). For example
  ``{{ is_state('sensor.pixel_8_wifi_connection', 'Home') }}``.
* Everything else is refused, a person entity included, because it falls back to the location.

With a light barrier every kind the validator accepts is allowed, and a fix from the phone's
location must be at least as accurate as ``arrival.max_accuracy`` (13.4).
"""

from __future__ import annotations

import re
from typing import Final

from homeassistant.const import STATE_HOME, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import TemplateError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.template import Template

from .logic import Presence

ROUTER: Final = "router"
WIFI_SENSOR_IDS: Final = (
    "wifi_connection",
    "wifi_bssid",
    "connectivity_ssid",
    "connectivity_bssid",
)
# An entity ID written in quotes in a template.
_QUOTED_ENTITY: Final = re.compile(r"""["']([a-z0-9_]+\.[a-z0-9_]+)["']""")


def presence(state: State | None) -> Presence:
    """Home, away or unknown, from the state of a tracker, a person or an on/off entity."""
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE, ""):
        return Presence.UNKNOWN
    domain = state.domain
    if domain in ("device_tracker", "person"):
        return Presence.HOME if state.state == STATE_HOME else Presence.AWAY
    if state.state == STATE_ON:
        return Presence.HOME
    if state.state == "off":
        return Presence.AWAY
    return Presence.UNKNOWN


def refused_kind(hass: HomeAssistant, entity_id: str, light_barrier: bool) -> str | None:
    """Why rule G9 does not allow this entity as a phone at home or the arrival, or ``None``.

    An entity that does not exist (yet) or is unavailable is not judged here: it counts as not
    at home anyway, and its kind is judged once it reports.
    """
    if light_barrier:
        return None
    state = hass.states.get(entity_id)
    domain = entity_id.split(".", 1)[0]
    if domain == "device_tracker":
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        source = state.attributes.get("source_type")
        if source != ROUTER:
            return (
                f"{entity_id} is a device tracker whose source is {source or 'not given'}, not "
                "the router, so it can be the phone's location (rule G9)"
            )
        return None
    if domain == "binary_sensor":
        return _wifi_helper_problem(hass, entity_id)
    return f"{entity_id} is neither a router's device tracker nor the Wi-Fi helper (rule G9)"


def _wifi_helper_problem(hass: HomeAssistant, entity_id: str) -> str | None:
    registry = er.async_get(hass)
    entry = registry.async_get(entity_id)
    not_helper = (
        f"{entity_id} is not the helper for the phone app's Wi-Fi connection: a template binary "
        "sensor created as a helper, reading only the app's Wi-Fi sensor (rule G9)"
    )
    if entry is None or entry.platform != "template" or entry.config_entry_id is None:
        return not_helper
    config_entry = hass.config_entries.async_get_entry(entry.config_entry_id)
    if (
        config_entry is None
        or config_entry.domain != "template"
        or config_entry.options.get("template_type") != "binary_sensor"
    ):
        return not_helper
    text = config_entry.options.get("state")
    if not isinstance(text, str) or "states." in text.replace(" ", ""):
        return f"{not_helper}; its template reads states other than by entity ID"
    named = set(_QUOTED_ENTITY.findall(text))
    if len(named) != 1:
        return f"{not_helper}; its template names {len(named)} entities instead of one"
    (sensor,) = named
    sensor_entry = registry.async_get(sensor)
    if (
        sensor_entry is None
        or sensor_entry.domain != "sensor"
        or sensor_entry.platform != "mobile_app"
        or not any(sensor_entry.unique_id.endswith(f"_{key}") for key in WIFI_SENSOR_IDS)
    ):
        return f"{not_helper}; {sensor} is not the phone app's Wi-Fi sensor"
    try:
        info = Template(text, hass).async_render_to_info()
    except TemplateError as err:
        return f"{not_helper}; its template cannot be read: {err}"
    if info.all_states or info.all_states_lifecycle or info.domains or info.domains_lifecycle:
        return f"{not_helper}; its template reads whole domains"
    if not set(info.entities) <= {sensor}:
        return f"{not_helper}; its template reads {', '.join(sorted(info.entities))}"
    return None


def accurate(state: State | None, max_accuracy: float) -> bool:
    """A fix from the phone's location is at least as accurate as the bound (13.4); anything
    that is not a location counts as accurate."""
    if state is None:
        return False
    if state.domain not in ("device_tracker", "person"):
        return True
    accuracy = state.attributes.get("gps_accuracy")
    if accuracy is None:
        return state.attributes.get("source_type") != "gps"
    if isinstance(accuracy, bool) or not isinstance(accuracy, int | float):
        return False
    return float(accuracy) <= max_accuracy
