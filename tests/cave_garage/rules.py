"""A rig for the pure rules of ``custom_components/cave_garage/logic.py``, with simulated time.

``Rig`` wraps ``GarageLogic`` with a clock and a small model of the Shelly and the door: an
impulse switches the relay on (reported back at once, like a device's push), the Shelly's own
auto-off switches it off after one second, and the door moves as the opener's sequence says,
so that the contact follows. Every action the rules answer with is kept, so a test can count
the impulses exactly (``impulses``) and read the notifications (``notified``). The Shelly
switches its relay off by itself one second after it went on (``auto_off``), as rule G7 asks;
with ``auto_on`` it switches it on again one second after every off, as a Shelly with
"automatic on" does. ``relay_ons`` counts every time the relay closed: the impulses the opener
got, whoever caused them.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from custom_components.cave_garage.logic import (
    Action,
    Contact,
    Dismiss,
    GarageLogic,
    Impulse,
    Kind,
    Notify,
    Presence,
    Relay,
    RelayOff,
    Stored,
)
from custom_components.cave_garage.schema import ArrivalConfig, GarageConfig

T0 = 1_800_000_000.0
TRAVEL = 20.0
PHONE = "device_tracker.phone"
CAR = "binary_sensor.phone_in_car"


def garage_config(**overrides: Any) -> GarageConfig:
    """A door without a light barrier, one phone, and the arrival rule with its defaults."""
    values: dict[str, Any] = {
        "relay": "switch.garage",
        "contact": "binary_sensor.garage_input_0",
        "travel_time": timedelta(seconds=TRAVEL),
        "phones": (PHONE,),
        "arrival": ArrivalConfig(entity=PHONE, conditions=(CAR,)),
    }
    values.update(overrides)
    return GarageConfig(**values)


class Rig:
    """The rules, a clock, and a door that does what the opener does."""

    def __init__(
        self,
        config: GarageConfig | None = None,
        *,
        stored: Stored | None = None,
        arrival_opening: bool = False,
        start: float = T0,
        door: str = "closed",
    ) -> None:
        self.config = config or garage_config()
        self.now = start
        self.logic = GarageLogic(self.config, self.now, stored, arrival_opening=arrival_opening)
        self.actions: list[Action] = []
        # The door: "closed", "open" (or stopped on the way, which the contact cannot tell).
        self.door = door
        self.door_moves = True  # False: locked
        self.relay_follows = True  # the Shelly reports the relay's on and off
        self.auto_off = True  # the Shelly switches the relay off after one second
        self.auto_on = False  # the Shelly switches the relay on again after every off
        self._auto_off_at: float | None = None
        self._auto_on_at: float | None = None
        self._relay_on = False
        self.relay_ons = 0
        self._door_done: float | None = None
        self._take(self.logic.start())

    # --- bookkeeping ---------------------------------------------------------------------------

    def _take(self, actions: list[Action]) -> list[Action]:
        self.actions += actions
        for action in actions:
            if isinstance(action, Impulse) and self.relay_follows:
                self._device_on()
            elif isinstance(action, RelayOff) and self.relay_follows:
                self._device_off()
        return actions

    def _device_on(self) -> None:
        """The relay closes (the device pushes its on at once): one impulse for the opener."""
        if self._relay_on:
            return
        self._relay_on = True
        self.relay_ons += 1
        if self.auto_off:
            self._auto_off_at = self.now + 1
        self._take(self.logic.relay_update(self.now, Relay.ON, available=True))
        self._door_impulse()

    def _device_off(self) -> None:
        if not self._relay_on:
            return
        self._relay_on = False
        self._auto_off_at = None
        if self.auto_on:
            self._auto_on_at = self.now + 1
        self._take(self.logic.relay_update(self.now, Relay.OFF, available=True))

    def _door_impulse(self) -> None:
        if not self.door_moves:
            return
        if self.door == "closed":
            self.door = "open"
            self.actions += self.logic.contact_update(self.now, Contact.NOT_CLOSED, available=True)
        else:
            self.door = "closing"
            self._door_done = self.now + TRAVEL - 2

    @property
    def impulses(self) -> list[Impulse]:
        return [action for action in self.actions if isinstance(action, Impulse)]

    def notified(self, key: str | None = None) -> list[Notify]:
        return [
            action
            for action in self.actions
            if isinstance(action, Notify) and (key is None or action.key == key)
        ]

    def dismissed(self, key: str) -> int:
        return sum(1 for a in self.actions if isinstance(a, Dismiss) and a.key == key)

    def relay_offs(self) -> int:
        return sum(1 for action in self.actions if isinstance(action, RelayOff))

    # --- time ---------------------------------------------------------------------------------

    def advance(self, seconds: float) -> None:
        """Let ``seconds`` pass, calling ``tick`` at every wakeup on the way."""
        target = self.now + seconds
        while True:
            times = [
                self.logic.next_wakeup(self.now),
                self._door_done,
                self._auto_off_at,
                self._auto_on_at,
            ]
            due = [time for time in times if time is not None and time <= target]
            if not due:
                break
            self.now = max(min(due), self.now)
            self._tick()
        self.now = target
        self._tick()

    def _tick(self) -> None:
        if self._auto_off_at is not None and self.now >= self._auto_off_at:
            self._auto_off_at = None
            self._device_off()
        if self._auto_on_at is not None and self.now >= self._auto_on_at:
            self._auto_on_at = None
            self._device_on()
        if self._door_done is not None and self.now >= self._door_done:
            # The real door closes a little before the configured travel time ends.
            self._door_done = None
            self.door = "closed"
            self.actions += self.logic.contact_update(self.now, Contact.CLOSED, available=True)
        self._take(self.logic.tick(self.now))

    # --- what Home Assistant reports ----------------------------------------------------------

    def shelly(self, *, contact: Contact | None = None, relay: Relay = Relay.OFF) -> None:
        """The Shelly reports (``contact`` None: what the door says)."""
        if contact is None:
            contact = Contact.CLOSED if self.door == "closed" else Contact.NOT_CLOSED
        self.actions += self.logic.relay_update(self.now, relay, available=True)
        self.actions += self.logic.contact_update(self.now, contact, available=True)

    def shelly_gone(self) -> None:
        self.actions += self.logic.relay_update(self.now, Relay.UNKNOWN, available=False)
        self.actions += self.logic.contact_update(self.now, Contact.UNKNOWN, available=False)

    def contact(self, contact: Contact, *, available: bool = True) -> None:
        self.actions += self.logic.contact_update(self.now, contact, available=available)

    def relay(self, relay: Relay, *, available: bool = True) -> None:
        """Home Assistant reports the relay (it switched by itself, or a report came late)."""
        if available:
            self._relay_on = relay is Relay.ON
        self._take(self.logic.relay_update(self.now, relay, available=available))

    def started(self) -> None:
        self.actions += self.logic.home_assistant_started(self.now)

    def phone(self, home: bool, entity: str = PHONE) -> None:
        self.actions += self.logic.phone_update(entity, home)

    def arrival(self, presence: Presence, *, usable: bool = True, live: bool = True) -> None:
        self.actions += self.logic.arrival_update(self.now, presence, usable=usable, live=live)

    def condition(self, on: bool | None, entity: str = CAR) -> None:
        self.actions += self.logic.condition_update(entity, on, self.now)

    def switch(self, on: bool) -> None:
        self.actions += self.logic.set_arrival_opening(on)

    def ready(self) -> None:
        """Home Assistant started, the Shelly reported, a phone is home, the wait is over."""
        self.shelly()
        self.started()
        self.phone(True)
        self.arrival(Presence.HOME, live=False)
        self.advance(TRAVEL)

    # --- what a person does -------------------------------------------------------------------

    def command(self, kind: Kind) -> list[Action]:
        return self._take(self.logic.command(self.now, kind))

    def clear(self) -> None:
        self.actions += self.logic.clear_problem(self.now)

    # --- the arrival --------------------------------------------------------------------------

    def leave(self, *, car: bool = True) -> None:
        """The phone leaves with the car connected, and the server sees it go away."""
        if car:
            self.condition(True)
        self.advance(1)
        self.arrival(Presence.AWAY)

    def come_home(self, *, away: float = 15 * 60, report_car: bool = True) -> None:
        """After ``away`` seconds the phone comes back; the app reports the car connection on the
        way (the round trip seen through a fresh report) unless ``report_car`` is false."""
        self.advance(away - 5)
        if report_car:
            self.condition(True)
        self.advance(5)
        self.arrival(Presence.HOME)
