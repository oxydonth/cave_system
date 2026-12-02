"""The garage door behind the simulated Shelly: a Hörmann SupraMatic E of series 2 and its door.

What it does, and where it comes from (Hörmann, "Anleitung für Montage, Betrieb und Wartung,
Garagentor-Antrieb", TR10A039-F RE / 06.2010, the manual of the SupraMatic of series 2 with internal
receiver; the same sections are in TR10A019-D RE / 07.2010, the one with external receiver, which
hoermann.de serves):

* Section 1.3, "Impulsfolgesteuerung": "Bei jeder Tastenbetätigung wird das Tor entgegen der
  letzten Fahrtrichtung gestartet, oder eine Torfahrt wird gestoppt." Section 6.3 (Menü 0,
  Normal-Betrieb) spells the sequence out for an external push-button and the radio code alike:
  1st impulse towards an end position, 2nd stop, 3rd the other way, 4th stop, 5th as the 1st.
  So an impulse stops a moving door, and starts a door that is not moving against the direction
  it last moved in. A closed door last moved closing, so an impulse opens it.
* Section 3.7.2: the external push-button is a potential-free closing contact; several may be
  connected in parallel. The Shelly's relay is such a contact; the remote (radio code "Impuls",
  section 8.3.1) is another way to the same input, which the Shelly does not see.
* Section 13.1: a run-time limit of about 60 s ("integrierte Laufzeitbegrenzung von ca. 60 Sek.").
  The door's own travel time is not given (it depends on the door), so ``travel_time`` is
  configurable, up to that limit: a longer one is refused (``MAX_TRAVEL_TIME``), since the opener
  would stop the travel on the way. What the opener does when the limit cuts a travel off (an
  error, section 14.1) is not modelled.

What the manual does not settle, and the model therefore assumes (each listed as open in
``sim/README.md``):

* The door moves at a constant speed for ``travel_time`` seconds from one end to the other; a door
  stopped on the way needs the matching share of it. The thermal protection's slower opening
  (section 6.3.1) and the soft start and stop are not modelled.
* The contact is closed only at position 0, and leaves closed the moment the door starts to open.
* A door that is locked (its mechanical bolt, which the manual tells to disable or remove when the
  opener is fitted, section 3.1) does not move: the impulse is used up and nothing changes, not
  even the direction the opener remembers. What the opener really does (its force limit trips,
  section 7.6/7.8, "kurzes Reversieren") is open.
* The opener's power (``set_power``): without it the door stands where it is and impulses do
  nothing. After a power cut the opener reports "Kein Referenzpunkt" (section 14.1: cause
  "Netzausfall", remedy "Das Tor in die Endlage Tor-Auf fahren"). Whether its next impulse
  therefore opens, whatever the door did last, is not said; ``opens_after_power_cut`` chooses
  (default: it opens). Its emergency battery (HNA 18, section 3.7.12) is not modelled.
* The thermal protection that slows the opening after two fast openings within two minutes
  (section 6.3.1) is not modelled.

The contact can be wrong, as concept section 13.2 describes: ``wire_broken`` (it reads not closed
whatever the door does), ``stuck_closed`` (it reads closed whatever the door does) and
``magnet_shifted`` (it reads not closed although the door is closed, and not closed otherwise).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, Literal, get_args

from cave_sim.clock import Clock, Timer

type DoorState = Literal["closed", "opening", "stopped", "closing", "open"]
type Direction = Literal["opening", "closing"]
type ContactFault = Literal["none", "wire_broken", "stuck_closed", "magnet_shifted"]
type ImpulseSource = Literal["relay", "remote"]

CONTACT_FAULTS: Final = get_args(ContactFault.__value__)
DEFAULT_TRAVEL_TIME: Final = 15.0
MAX_TRAVEL_TIME: Final = 60.0  # the opener's run-time limit, TR10A039-F section 13.1


def check_travel_time(seconds: float) -> None:
    """Raise ``ValueError`` for a travel time the opener cannot have."""
    if seconds <= 0:
        raise ValueError("travel_time must be positive")
    if seconds > MAX_TRAVEL_TIME:
        raise ValueError(
            f"travel_time must not exceed the opener's run-time limit of {MAX_TRAVEL_TIME:g} s "
            "(Hörmann TR10A039-F, section 13.1)"
        )


class GarageDoor:
    """The opener's impulse sequence, the door's travel and the reed contact on it."""

    def __init__(
        self,
        clock: Clock,
        *,
        travel_time: float = DEFAULT_TRAVEL_TIME,
        locked: bool = False,
        contact_fault: ContactFault = "none",
        position: float = 0.0,
        opens_after_power_cut: bool = True,
    ) -> None:
        check_travel_time(travel_time)
        self._clock = clock
        self.travel_time = travel_time
        self.locked = locked
        self.contact_fault: ContactFault = contact_fault
        # 0 is closed, 1 is open; while moving, the position at _since.
        self._position = min(max(position, 0.0), 1.0)
        self._since = clock.now()
        self.moving: Direction | None = None
        # The direction of the last travel: a closed door last moved closing.
        self.last_direction: Direction = "opening" if self._position >= 1.0 else "closing"
        self.impulses: dict[ImpulseSource, int] = {"relay": 0, "remote": 0}
        self.powered = True
        self.opens_after_power_cut = opens_after_power_cut
        # Set by a power cut: the next impulse opens (if opens_after_power_cut).
        self.reference_lost = False
        self._arrival = Timer(clock, self._arrive)
        self._contact_listeners: list[Callable[[bool], None]] = []
        self._contact = self.contact_closed

    # --- state ------------------------------------------------------------------------------

    @property
    def position(self) -> float:
        """0 closed, 1 open, in between while moving or stopped on the way."""
        if self.moving is None:
            return self._position
        elapsed = (self._clock.now() - self._since) / self.travel_time
        step = elapsed if self.moving == "opening" else -elapsed
        return min(max(self._position + step, 0.0), 1.0)

    @property
    def state(self) -> DoorState:
        """``closed``, ``opening``, ``stopped`` (on the way), ``closing`` or ``open``."""
        if self.moving is not None:
            return self.moving
        if self._position <= 0.0:
            return "closed"
        if self._position >= 1.0:
            return "open"
        return "stopped"

    @property
    def contact_closed(self) -> bool:
        """What the reed contact's circuit is: closed while the door is completely closed."""
        if self.contact_fault == "wire_broken" or self.contact_fault == "magnet_shifted":
            return False
        if self.contact_fault == "stuck_closed":
            return True
        return self.moving is None and self._position <= 0.0

    def on_contact_change(self, listener: Callable[[bool], None]) -> None:
        """Call ``listener(closed)`` whenever the contact's circuit opens or closes."""
        self._contact_listeners.append(listener)

    def _contact_changed(self) -> None:
        closed = self.contact_closed
        if closed != self._contact:
            self._contact = closed
            for listener in self._contact_listeners:
                listener(closed)

    # --- what moves it ----------------------------------------------------------------------

    def impulse(self, source: ImpulseSource) -> None:
        """One impulse on the opener's push-button input: the next step of the sequence."""
        self.impulses[source] += 1
        if self.locked or not self.powered:
            return
        if self.moving is not None:
            self._position = self.position
            self.moving = None
            self._arrival.cancel()
        else:
            direction: Direction = "opening" if self.last_direction == "closing" else "closing"
            if self.reference_lost and self.opens_after_power_cut:
                direction = "opening"
            self.reference_lost = False
            remaining = 1.0 - self._position if direction == "opening" else self._position
            if remaining <= 0.0:
                # Assumed: at an end position the opener cannot go further that way; the
                # remembered direction then points into the end it is at, which cannot happen
                # through the sequence itself (only with a position set from outside).
                direction = "closing" if direction == "opening" else "opening"
                remaining = 1.0
            self.moving = direction
            self.last_direction = direction
            self._since = self._clock.now()
            self._arrival.start(remaining * self.travel_time)
        self._contact_changed()

    def _arrive(self) -> None:
        self._position = 1.0 if self.moving == "opening" else 0.0
        self.moving = None
        self._contact_changed()

    # --- what goes wrong --------------------------------------------------------------------

    def set_power(self, on: bool) -> None:
        """Cut the opener's power (a moving door stops where it is) or bring it back."""
        if on == self.powered:
            return
        if not on:
            if self.moving is not None:
                self._position = self.position
                self.moving = None
                self._arrival.cancel()
            self.powered = False
            self.reference_lost = True
            self._contact_changed()
            return
        self.powered = True

    def set_locked(self, locked: bool) -> None:
        """Lock the door with its bolt (it then does not move), or unlock it."""
        self.locked = locked

    def set_contact_fault(self, fault: ContactFault) -> None:
        """Break the contact's wire, let it stick at closed, shift its magnet, or repair it."""
        if fault not in CONTACT_FAULTS:
            raise ValueError(f"contact must be one of {', '.join(CONTACT_FAULTS)}")
        self.contact_fault = fault
        self._contact_changed()

    def set_travel_time(self, seconds: float) -> None:
        """Change the travel time; a travel under way goes on at the new speed."""
        check_travel_time(seconds)
        if self.moving is not None:
            self._position = self.position
            self._since = self._clock.now()
            remaining = 1.0 - self._position if self.moving == "opening" else self._position
            self._arrival.start(remaining * seconds)
        self.travel_time = seconds

    def snapshot(self) -> dict[str, object]:
        """The door's state as the control API shows it."""
        return {
            "state": self.state,
            "position": round(self.position, 3),
            "last_direction": self.last_direction,
            "travel_time": self.travel_time,
            "locked": self.locked,
            "contact": self.contact_fault,
            "contact_closed": self.contact_closed,
            "impulses": dict(self.impulses),
            "powered": self.powered,
            "reference_lost": self.reference_lost,
            "opens_after_power_cut": self.opens_after_power_cut,
        }
