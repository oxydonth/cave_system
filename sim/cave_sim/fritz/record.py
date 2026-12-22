"""Record what Home Assistant's FRITZ!SmartHome integration reports for one thermostat.

``python -m cave_sim.fritz.record``: the FRITZ!Box counterpart of ``cave_sim.zigbee.record``. It
reads, over Home Assistant's REST API with a long-lived access token, the states of one FRITZ!
thermostat's entities (the climate entity and the sensors the integration creates for it) every few
seconds, and writes the changes with their timing into ``recordings/<model>-<scenario>.json``. It
only reads: it never sends a command to Home Assistant or to the box, so it can run against the
real home. What the owner does to the thermostat meanwhile (a new setpoint through Home Assistant,
a turn of the dial, an open window) he does by hand, and tells the recording with a word typed
into the terminal (``command``, ``dial``, ``window-opened``, ``window-closed``), which is stored
as a mark with its time::

    HA_TOKEN=... python -m cave_sim.fritz.record --url http://homeassistant.local:8123 \\
        --token-env HA_TOKEN --device-slug bad_heizung --model FRITZ-302 --scenario setpoint \\
        --seconds 1800

Nothing that identifies the home enters the file. The recording is built from an allowlist, not
cleaned by a blacklist: only the roles in :data:`ROLES` are read, only the attributes in
:data:`ATTRIBUTES` are kept, and every value passes a function that turns it into protocol shape:

* entity IDs, friendly names, the device slug, the actor identification number, addresses, the
  URL and the token are never copied; entities are keyed by role (``climate``, ``temperature``,
  ``window_open`` and so on);
* temperatures (readings, setpoints, comfort and eco temperatures, the next change's) are stored
  as the difference in kelvin to the first reading of the recording, never as a temperature; the
  range, step and modes of the thermostat (8 to 28 °C, 0.5 K, ``heat`` and ``off``) are properties
  of the integration and stay;
* time is seconds since the start of the recording, never a date or a clock time; the time of the
  box's next scheduled change is stored only as "set" or not;
* the battery is stored as ``low`` or ``ok``, a state that is none of the expected words as
  ``@OTHER@``;
* before it writes, the recorder searches its own output for what it read (every entity ID, name
  and slug, the host, the token) and for the shape of an AIN, a MAC address, an IP address and a
  date, and refuses to write the file if one is there (:class:`PrivacyError`).

What it cannot tell: Home Assistant polls the box every 30 seconds, so a change shows up at most
30 seconds after it happened at the box, and the valve's position is not reported at all. Read the
file before committing it all the same.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, Final, Protocol
from urllib.parse import urlsplit

_LOGGER = logging.getLogger(__name__)

RECORDING_DIR: Final = Path(__file__).parent / "recordings"
FORMAT: Final = 1
MODELS: Final = ("FRITZ-302",)
SCENARIOS: Final = ("setpoint", "dial", "window-detection", "timetable", "idle")
# What the owner may type while recording; free text could carry anything, so there is none.
MARKS: Final = frozenset({"command", "dial", "window-opened", "window-closed"})

OTHER: Final = "@OTHER@"
UNAVAILABLE_STATES: Final = ("unknown", "unavailable")

# Role -> (domain, entity ID suffix after the device slug, how its state is made neutral).
# The suffixes are those of Home Assistant 2026.12.2's English entity names for the integration
# (``fritzbox/strings.json``); a home in another language, or a renamed entity, names the entity
# with ``--entity ROLE=ENTITY_ID``.
ROLES: Final[dict[str, tuple[str, str, str]]] = {
    "climate": ("climate", "", "climate"),
    "temperature": ("sensor", "temperature", "temperature"),
    "battery": ("sensor", "battery", "battery"),
    "comfort_temperature": ("sensor", "comfort_temperature", "temperature"),
    "eco_temperature": ("sensor", "eco_temperature", "temperature"),
    "nextchange_temperature": ("sensor", "next_scheduled_temperature", "temperature"),
    "nextchange_time": ("sensor", "next_scheduled_change_time", "timestamp"),
    "nextchange_preset": ("sensor", "next_scheduled_preset", "preset"),
    "scheduled_preset": ("sensor", "current_scheduled_preset", "preset"),
    "window_open": ("binary_sensor", "open_window_detected", "binary"),
    "lock": ("binary_sensor", "button_lock_via_ui", "binary"),
    "device_lock": ("binary_sensor", "button_lock_on_device", "binary"),
    "battery_low": ("binary_sensor", "battery", "binary"),
    "holiday_active": ("binary_sensor", "holiday_mode", "binary"),
    "summer_active": ("binary_sensor", "summer_mode", "binary"),
}

CLIMATE_STATES: Final = ("heat", "off")
PRESETS: Final = ("eco", "comfort", "boost", "holiday", "summer")
BINARY_STATES: Final = ("on", "off")
HVAC_MODES: Final = ("heat", "off", "auto", "cool", "heat_cool", "dry", "fan_only")
LOW_BATTERY_PERCENT: Final = 15

# Attribute -> how its value is made neutral. Everything not listed is dropped.
ATTRIBUTES: Final[dict[str, str]] = {
    "hvac_modes": "modes",
    "preset_modes": "presets",
    "preset_mode": "preset",
    "min_temp": "constant",
    "max_temp": "constant",
    "target_temp_step": "constant",
    "supported_features": "constant",
    "temperature": "temperature",
    "current_temperature": "temperature",
    "unit_of_measurement": "unit",
    "device_class": "word",
    "state_class": "word",
}

# Shapes that must not be in a recording, whatever they are called.
_FORBIDDEN_SHAPES: Final = (
    ("an AIN", re.compile(r"\b\d{5} ?\d{7}\b")),
    ("a MAC address", re.compile(r"(?i)\b[0-9a-f]{2}([:-])[0-9a-f]{2}(\1[0-9a-f]{2}){4}\b")),
    ("an IP address", re.compile(r"\b\d{1,3}(\.\d{1,3}){3}\b")),
    ("a date", re.compile(r"\b\d{4}-\d{2}-\d{2}\b")),
    ("a clock time", re.compile(r"\b\d{1,2}:\d{2}(:\d{2})?\b")),
)


class PrivacyError(RuntimeError):
    """The recording would hold something of the home; nothing is written."""


class StateSource(Protocol):
    """Where the states come from: Home Assistant's REST API, or a test's fixture."""

    def states(self) -> list[dict[str, Any]]:
        """Every entity's state object, as ``GET /api/states`` returns them."""

    def version(self) -> str:
        """Home Assistant's version, for the recording's ``source``."""


class HomeAssistantApi:
    """The two read-only calls of Home Assistant's REST API the recorder makes."""

    def __init__(self, url: str, token: str, *, timeout: float = 10.0) -> None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("--url must be http:// or https:// with a host")
        self._base = url.rstrip("/")
        self._token = token
        self._timeout = timeout

    def _get(self, path: str) -> Any:
        request = urllib.request.Request(  # noqa: S310  (scheme checked in __init__)
            f"{self._base}{path}",
            headers={"Authorization": f"Bearer {self._token}"},
            method="GET",
        )
        with urllib.request.urlopen(request, timeout=self._timeout) as response:  # noqa: S310
            return json.load(response)

    def states(self) -> list[dict[str, Any]]:
        """``GET /api/states``."""
        result = self._get("/api/states")
        if not isinstance(result, list):
            raise ValueError("unexpected answer to /api/states")
        return [item for item in result if isinstance(item, dict)]

    def version(self) -> str:
        """``GET /api/config``'s ``version``."""
        config = self._get("/api/config")
        version = config.get("version") if isinstance(config, dict) else None
        return version if isinstance(version, str) and re.fullmatch(r"[\w.]+", version) else "?"


def entity_ids(slug: str, overrides: Mapping[str, str] | None = None) -> dict[str, str]:
    """The entity ID of each role for a device slug, with ``overrides`` (role -> ID) applied."""
    result = {}
    for role, (domain, suffix, _kind) in ROLES.items():
        result[role] = f"{domain}.{slug}_{suffix}" if suffix else f"{domain}.{slug}"
    result.update(overrides or {})
    return result


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _word(value: Any, allowed: Iterable[str]) -> str:
    return value if isinstance(value, str) and value in tuple(allowed) else OTHER


class Neutralizer:
    """Turns raw states into what a recording keeps. Holds the one thing it must not write: the
    first temperature, against which every temperature is stored as a difference."""

    def __init__(self) -> None:
        self._baseline: float | None = None

    def pick_baseline(self, raw: Mapping[str, Mapping[str, Any]]) -> None:
        """Fix the baseline on the first current temperature, once."""
        if self._baseline is not None:
            return
        climate = raw.get("climate", {}).get("attributes", {})
        candidates = (
            climate.get("current_temperature") if isinstance(climate, dict) else None,
            raw.get("temperature", {}).get("state"),
            climate.get("temperature") if isinstance(climate, dict) else None,
        )
        for candidate in candidates:
            number = _number(candidate)
            if number is not None:
                self._baseline = number
                return

    def delta(self, value: Any) -> float | None:
        """A temperature as the kelvin difference to the baseline; ``None`` if there is none."""
        number = _number(value)
        if number is None or self._baseline is None:
            return None
        return round(number - self._baseline, 1) + 0.0

    def state(self, kind: str, value: Any) -> Any:
        """A state, by the kind of its role."""
        if value in UNAVAILABLE_STATES:
            return value
        if kind == "climate":
            return _word(value, CLIMATE_STATES)
        if kind == "temperature":
            delta = self.delta(value)
            return delta if delta is not None else OTHER
        if kind == "battery":
            level = _number(value)
            if level is None:
                return OTHER
            return "low" if level <= LOW_BATTERY_PERCENT else "ok"
        if kind == "timestamp":
            return "set" if isinstance(value, str) and value else OTHER
        if kind == "preset":
            return _word(value, PRESETS)
        return _word(value, BINARY_STATES)

    def attribute(self, kind: str, value: Any) -> Any:
        """One allowlisted attribute's value."""
        if kind == "constant":
            number = _number(value)
            return number if number is not None and not isinstance(value, str) else OTHER
        if kind == "temperature":
            return self.delta(value)
        if kind == "modes":
            if not isinstance(value, list):
                return OTHER
            return [_word(item, HVAC_MODES) for item in value]
        if kind == "presets":
            if not isinstance(value, list):
                return OTHER
            return [_word(item, PRESETS) for item in value]
        if kind == "preset":
            return None if value is None else _word(value, PRESETS)
        # unit and word: a short plain token or nothing
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_%°./]{1,16}", value):
            return value
        return None if value is None else OTHER

    def entity(self, role: str, raw: Mapping[str, Any]) -> dict[str, Any]:
        """The neutral form of one entity's state object."""
        kind = ROLES[role][2]
        attributes = raw.get("attributes")
        kept: dict[str, Any] = {}
        if isinstance(attributes, dict):
            for name, how in ATTRIBUTES.items():
                if name in attributes:
                    kept[name] = self.attribute(how, attributes[name])
        result: dict[str, Any] = {"state": self.state(kind, raw.get("state"))}
        if kept:
            result["attributes"] = kept
        return result


class Recorder:
    """Samples one device's entities and keeps the changes, neutralised, with their timing."""

    def __init__(
        self,
        source: StateSource,
        slug: str,
        *,
        model: str,
        scenario: str,
        overrides: Mapping[str, str] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._source = source
        self._ids = entity_ids(slug, overrides)
        self._private = {slug, *self._ids.values()}
        self._model = model
        self._scenario = scenario
        self._clock = clock
        self._sleep = sleep
        self._neutral = Neutralizer()
        self._start: float | None = None
        self._last: dict[str, dict[str, Any]] = {}
        self._marks_lock = threading.Lock()
        self.timeline: list[dict[str, Any]] = []
        self.marks: list[dict[str, Any]] = []
        self.missing: set[str] = set(self._ids)
        self.version = "?"

    def _elapsed(self) -> int:
        if self._start is None:
            self._start = self._clock()
        return round(self._clock() - self._start)

    def mark(self, label: str) -> bool:
        """Note that the owner did something now; only the words of :data:`MARKS` are kept."""
        if label not in MARKS:
            return False
        with self._marks_lock:
            self.marks.append({"t": self._elapsed(), "mark": label})
        return True

    def sample(self) -> int:
        """Read the states once and keep what changed; returns how many entities were found."""
        by_id = {}
        for item in self._source.states():
            entity_id = item.get("entity_id")
            if isinstance(entity_id, str):
                by_id[entity_id] = item
        raw = {role: by_id[eid] for role, eid in self._ids.items() if eid in by_id}
        for item in raw.values():
            attributes = item.get("attributes")
            name = attributes.get("friendly_name") if isinstance(attributes, dict) else None
            if isinstance(name, str) and name:
                self._private.add(name)
        self._neutral.pick_baseline(raw)
        t = self._elapsed()
        self.missing = set(self._ids) - set(raw)
        for role, item in raw.items():
            neutral = self._neutral.entity(role, item)
            if self._last.get(role) != neutral:
                self._last[role] = neutral
                self.timeline.append({"t": t, "entity": role, **neutral})
        return len(raw)

    def run(self, seconds: float, interval: float) -> int:
        """Sample every ``interval`` seconds for ``seconds``; returns the number of good samples."""
        good = 0
        self._elapsed()
        while True:
            try:
                if self.sample():
                    good += 1
            except (OSError, ValueError, urllib.error.URLError) as error:
                # Only the kind of error: its text may carry the address of the home.
                _LOGGER.warning("A sample failed (%s)", type(error).__name__)
            if self._elapsed() + interval > seconds:
                return good
            self._sleep(interval)

    def recording(self) -> dict[str, Any]:
        """The recording, checked: raises :class:`PrivacyError` if anything private is in it."""
        with self._marks_lock:
            marks = list(self.marks)
        result = {
            "format": FORMAT,
            "model": self._model,
            "scenario": self._scenario,
            "source": f"recorded: Home Assistant {self.version}, FRITZ!SmartHome integration",
            "timeline": self.timeline,
            "marks": marks,
        }
        check_clean(result, self._private)
        return result


def check_clean(recording: Mapping[str, Any], private: Iterable[str]) -> None:
    """Raise :class:`PrivacyError` if the recording holds a name read from the home or the shape
    of an address, an AIN, a date or a clock time."""
    text = json.dumps(recording, ensure_ascii=False)
    lowered = text.lower()
    for value in private:
        if value and value.lower() in lowered:
            raise PrivacyError("a name read from the home is in the recording")
    for what, pattern in _FORBIDDEN_SHAPES:
        if pattern.search(text):
            raise PrivacyError(f"{what} is in the recording")


def _read_marks(recorder: Recorder, lines: Iterable[str]) -> None:
    for line in lines:
        word = line.strip().lower()
        if not word:
            continue
        if recorder.mark(word):
            _LOGGER.info("Marked %s", word)
        else:
            _LOGGER.warning("Not a mark; use one of: %s", ", ".join(sorted(MARKS)))


def _parse_overrides(items: list[str]) -> dict[str, str]:
    result = {}
    for item in items:
        role, _, entity_id = item.partition("=")
        if role not in ROLES or not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", entity_id):
            raise SystemExit(f"--entity wants ROLE=ENTITY_ID with ROLE one of {sorted(ROLES)}")
        result[role] = entity_id
    return result


def main(argv: list[str], *, source: StateSource | None = None) -> int:
    """Command-line entry point. ``source`` stands in for Home Assistant in tests."""
    parser = argparse.ArgumentParser(prog="python -m cave_sim.fritz.record", description=__doc__)
    parser.add_argument("--url", help="Home Assistant's address, http://host:8123")
    parser.add_argument("--token-env", help="name of the variable holding a long-lived token")
    parser.add_argument("--device-slug", required=True, help="the thermostat's entity ID name")
    parser.add_argument("--model", default="FRITZ-302", choices=MODELS)
    parser.add_argument("--scenario", required=True, choices=SCENARIOS)
    parser.add_argument("--seconds", type=float, default=1800.0)
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--entity", action="append", default=[], metavar="ROLE=ENTITY_ID")
    parser.add_argument("--output-dir", type=Path, default=RECORDING_DIR)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)

    if source is None:
        token = os.environ.get(args.token_env or "")
        if not args.url or not token:
            _LOGGER.error("--url and --token-env (naming a set variable) are needed")
            return 2
        source = HomeAssistantApi(args.url, token)
    recorder = Recorder(
        source,
        args.device_slug,
        model=args.model,
        scenario=args.scenario,
        overrides=_parse_overrides(args.entity),
    )
    try:
        recorder.version = source.version()
    except (OSError, ValueError, urllib.error.URLError) as error:
        _LOGGER.warning("Home Assistant's version is not known (%s)", type(error).__name__)
    if sys.stdin is not None and sys.stdin.isatty():
        threading.Thread(target=_read_marks, args=(recorder, sys.stdin), daemon=True).start()
        _LOGGER.info("Type one of %s and Enter when you do it", ", ".join(sorted(MARKS)))

    good = recorder.run(args.seconds, args.interval)
    if not good:
        _LOGGER.error("The thermostat's entities were not found; check --device-slug and --entity")
        return 1
    if recorder.missing:
        _LOGGER.warning("Not found, so not recorded: %s", ", ".join(sorted(recorder.missing)))
    try:
        recording = recorder.recording()
    except PrivacyError as error:
        _LOGGER.error("Nothing written: %s", error)
        return 1
    args.output_dir.mkdir(parents=True, exist_ok=True)
    path = args.output_dir / f"{args.model}-{args.scenario}.json"
    path.write_text(json.dumps(recording, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _LOGGER.info(
        "Wrote %s (%d changes, %d marks)", path, len(recorder.timeline), len(recorder.marks)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
