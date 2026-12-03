"""The rules of concept section 13.3 and the arrival rule of 13.4, without Home Assistant.

``GarageLogic`` is fed what Home Assistant reports (the contact, the relay, the arrival entity,
the conditions, the phones), the commands of a person, and the passing of time, and answers with
the actions to carry out: an impulse, the relay's off, a notification, its dismissal, and when
to store what has to outlast a restart. It never acts on its own between two calls; the runtime
calls ``tick`` at ``next_wakeup``. Times are seconds since the epoch, by the server's clock.

Which rule each part keeps is said where it is kept. In short:

* G1: an impulse, sent or only tried, blocks every further impulse for one travel time. A refused
  command raises ``Refusal`` and is forgotten. Nothing is repeated.
* G2: opening only for a closed door, closing only for one that is not closed; after the impulse
  the contact has to leave closed within ``open_check``, or be closed after the travel time. If
  not, or if it cannot be read then, the problem stands until a person clears it, and nothing is
  carried out meanwhile.
* G3, G4: the only impulse not commanded by a person is the arrival rule's, and it only opens.
* G5: no impulse while the contact or the relay is unknown or unavailable.
* G6: a start, and every time the Shelly becomes reachable again, block impulses for one travel
  time. Nothing asked before is kept.
* G7: a relay that switches on without this system's command, that is still on when this
  system sends its own off (``OFF_AFTER`` after the relay's own report of on, when the Shelly's
  auto-off of one second should have come), or that stays on longer than ``relay_on_max``,
  raises the problem. Besides the off after each impulse, the system sends one corrective off
  for such a relay, and no second one before a person has cleared the problem: an off is no
  impulse for the opener, but a Shelly that switches itself on again after an off ("automatic
  on") turns every off into one.
* G8: the notifications, each with a key the runtime turns into a notification id.
* G9: closing only with a light barrier; opening by command only while a named phone is at home;
  the arrival entity, the phones and their kinds are judged by the runtime (``usable``,
  ``home``), which feeds the verdict in.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Final, Literal

from .schema import OFF_AFTER, GarageConfig

type Kind = Literal["open", "close"]
type By = Literal["person", "arrival"]


class Contact(StrEnum):
    """What the reed contact says: closed only while the door is completely closed."""

    CLOSED = "closed"
    NOT_CLOSED = "not_closed"
    UNKNOWN = "unknown"


class Relay(StrEnum):
    """The Shelly's relay."""

    ON = "on"
    OFF = "off"
    UNKNOWN = "unknown"


class Presence(StrEnum):
    """The arrival entity or a phone: at home, away, or not known."""

    HOME = "home"
    AWAY = "away"
    UNKNOWN = "unknown"


# --- Actions ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Impulse:
    """Switch the relay on: one impulse on the opener's input."""

    kind: Kind
    by: By


@dataclass(frozen=True, slots=True)
class RelayOff:
    """Switch the relay off (rule G7: after each impulse, besides the Shelly's own auto-off)."""


@dataclass(frozen=True, slots=True)
class Notify:
    """A notification through ``script.cave_notify``; ``copy`` false shows it in the UI only."""

    key: str
    message: str
    copy: bool = True


@dataclass(frozen=True, slots=True)
class Dismiss:
    """Remove the notification with this key from the UI."""

    key: str


@dataclass(frozen=True, slots=True)
class Save:
    """Store what has to outlast a restart (``GarageLogic.stored``)."""


type Action = Impulse | RelayOff | Notify | Dismiss | Save

# Notification keys; the runtime makes them notification ids ``cave_garage_<key>``.
NOTIFY_PROBLEM: Final = "problem"
NOTIFY_OPEN: Final = "open"
NOTIFY_UNREACHABLE: Final = "unreachable"
NOTIFY_ARRIVAL: Final = "arrival"


class Refusal(Exception):
    """A command that is not carried out; ``key`` names the reason for the translations."""

    def __init__(self, key: str, message: str, **placeholders: str) -> None:
        """Keep the reason."""
        super().__init__(message)
        self.key = key
        self.message = message
        self.placeholders = placeholders
        # What settling the due work before the refusal answered (a check's problem); the
        # runtime carries these out although the command is refused.
        self.actions: list[Action] = []


# --- What is stored ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Stored:
    """What outlasts a restart: a standing problem, the open door's time, the repeat lock."""

    problem: tuple[str, ...] = ()
    problem_since: float | None = None
    left_closed_at: float | None = None
    open_alert_sent: bool = False
    last_arrival_open: float | None = None
    # G2's check of an impulse whose check was not yet done: ``(kind, sent_at, due)``.
    check: tuple[str, float, float] | None = None

    def to_dict(self) -> dict[str, Any]:
        """For the storage file."""
        return {
            "problem": list(self.problem),
            "problem_since": self.problem_since,
            "left_closed_at": self.left_closed_at,
            "open_alert_sent": self.open_alert_sent,
            "last_arrival_open": self.last_arrival_open,
            "check": list(self.check) if self.check is not None else None,
        }

    @classmethod
    def from_dict(cls, data: object) -> Stored:
        """Read what was stored; anything that cannot be read is left at its default.

        A problem that is stored but unreadable still counts as a problem: the door stays
        blocked until a person clears it.
        """
        if not isinstance(data, dict):
            return cls()

        def number(key: str) -> float | None:
            value = data.get(key)
            if isinstance(value, bool) or not isinstance(value, int | float):
                return None
            return float(value)

        raw_check = data.get("check")
        check: tuple[str, float, float] | None = None
        unreadable_check = False
        if raw_check is not None:
            if (
                isinstance(raw_check, list)
                and len(raw_check) == 3
                and raw_check[0] in ("open", "close")
                and all(
                    isinstance(item, int | float) and not isinstance(item, bool)
                    for item in raw_check[1:]
                )
            ):
                check = (str(raw_check[0]), float(raw_check[1]), float(raw_check[2]))
            else:
                # An impulse's check that cannot be read: what the door did is not known.
                unreadable_check = True
        raw = data.get("problem")
        problem: tuple[str, ...] = ()
        if isinstance(raw, list) and raw:
            problem = tuple(str(item) for item in raw) or ("a stored problem",)
        elif raw not in (None, [], ()):
            problem = ("a problem was stored that could not be read",)
        if unreadable_check:
            problem = (*problem, _UNREADABLE_CHECK)
        return cls(
            problem=problem,
            problem_since=number("problem_since"),
            left_closed_at=number("left_closed_at"),
            open_alert_sent=data.get("open_alert_sent") is True,
            last_arrival_open=number("last_arrival_open"),
            check=check,
        )


_UNREADABLE_CHECK: Final = (
    "The check of an impulse was stored but could not be read, so it is not known what the door "
    "did after it (rule G2)."
)


@dataclass(slots=True)
class _Check:
    """Rule G2: what the contact has to do after an impulse, and by when."""

    kind: Kind
    sent_at: float
    due: float
    # Found in the stored state at a start: interrupted by a stop, so the contact found after it
    # does not say what the door did right after the impulse.
    restored: bool = False


@dataclass(slots=True)
class _Pending:
    """An arrival waiting for the end of its settle time (concept section 13.4)."""

    arrived_at: float
    decide_at: float
    away_since: float


@dataclass(slots=True)
class _Condition:
    on: bool | None = None
    reported_at: float | None = None


def _clock(seconds: float) -> str:
    """A time for a message, in UTC; the runtime's notifications use local time instead."""
    return datetime.fromtimestamp(seconds, tz=UTC).strftime("%H:%M:%S")


def _span(seconds: float) -> str:
    seconds = max(0.0, seconds)
    if seconds < 120:
        return f"{seconds:.0f} s"
    return f"{seconds / 60:.0f} min"


@dataclass(slots=True)
class Command:
    """The last command carried out."""

    kind: Kind
    by: By
    at: float


@dataclass(slots=True)
class LastRefusal:
    """The last command refused, and why."""

    key: str
    message: str
    at: float


class GarageLogic:
    """The garage door's rules. Not thread-safe; called from Home Assistant's event loop only."""

    def __init__(
        self,
        config: GarageConfig,
        now: float,
        stored: Stored | None = None,
        *,
        arrival_opening: bool = False,
        format_time: Any = _clock,
    ) -> None:
        """Start, as at every start of Home Assistant: no state known, impulses blocked (G5, G6)."""
        self.config = config
        self.travel = config.travel_time.total_seconds()
        self._format_time = format_time
        stored = stored or Stored()
        # The door and the Shelly: nothing is known before the first report (G5).
        self.contact = Contact.UNKNOWN
        self.contact_available = False
        self.relay = Relay.UNKNOWN
        self.relay_available = False
        self.running = False
        # G1 and G6: no impulse before this time. A start blocks for one travel time.
        self.blocked_until = now + self.travel
        self.blocked_by: str = "start"
        # G2: a check that a reload or a restart interrupted goes on. It is not decided before
        # one travel time after the start, by which the contact has reported again; a contact
        # that is still not known then fails it, as a contact that cannot be read when the check
        # is due does.
        self.check: _Check | None = None
        if stored.check is not None:
            kind, sent_at, due = stored.check
            self.check = _Check(
                "open" if kind == "open" else "close",
                sent_at,
                max(due, now + self.travel),
                restored=True,
            )
        # G7: the window in which a relay "on" is this system's own, and the running "on".
        self._relay_expected_until: float | None = None
        self._relay_on_since: float | None = None
        self._relay_on_reported = False
        self._off_due: float | None = None
        # Whether a problem stood when the relay last came on, and whether the one corrective
        # off allowed between two clearings by a person has been sent (G7).
        self._problem_before_on = False
        self._corrective_off_sent = False
        # G2 and G7: the standing problem; it outlasts a restart.
        self.problem: list[str] = list(stored.problem)
        self.problem_since = stored.problem_since if stored.problem else None
        # G8: when the contact left closed, and whether that was notified; across a restart.
        self.left_closed_at = stored.left_closed_at
        self.open_alert_sent = stored.open_alert_sent and stored.left_closed_at is not None
        self._unreachable_since: float | None = now
        self._unreachable_sent = False
        # The arrival rule (13.4).
        self.arrival_opening = arrival_opening
        self.last_arrival_open = stored.last_arrival_open
        self.arrival = Presence.UNKNOWN
        self.arrival_usable = False
        self.away_since: float | None = None
        self.pending: _Pending | None = None
        arrival = config.arrival
        self.conditions: dict[str, _Condition] = {
            entity: _Condition() for entity in (arrival.conditions if arrival else ())
        }
        # G9: the phones that count as at home for a command.
        self.phones: dict[str, bool] = dict.fromkeys(config.phones, False)
        self.last_command: Command | None = None
        self.last_refusal: LastRefusal | None = None
        self._out: list[Action] = []

    # --- what the entities show ---------------------------------------------------------------

    @property
    def reachable(self) -> bool:
        """The Shelly answers: its relay and its input are both available."""
        return self.contact_available and self.relay_available

    @property
    def is_closed(self) -> bool | None:
        """Closed, not closed, or not known (``None``)."""
        if self.contact is Contact.UNKNOWN:
            return None
        return self.contact is Contact.CLOSED

    def moving(self, now: float) -> Kind | None:
        """``open`` or ``close`` while this system's own impulse is within its travel time and
        the contact says not closed; otherwise ``None``. The system cannot know more (13.2)."""
        command = self.last_command
        if command is None or now >= command.at + self.travel:
            return None
        if self.contact is not Contact.NOT_CLOSED:
            return None
        return command.kind

    def stored(self) -> Stored:
        """What has to outlast a restart."""
        return Stored(
            problem=tuple(self.problem),
            problem_since=self.problem_since,
            left_closed_at=self.left_closed_at,
            open_alert_sent=self.open_alert_sent,
            last_arrival_open=self.last_arrival_open,
            check=(
                (self.check.kind, self.check.sent_at, self.check.due)
                if self.check is not None
                else None
            ),
        )

    @property
    def off_due(self) -> bool:
        """This system's own off of the relay is still to be sent."""
        return self._off_due is not None

    def any_phone_home(self) -> bool:
        """Rule G9: at least one named phone is at home."""
        return any(self.phones.values())

    def next_wakeup(self, now: float) -> float | None:
        """The earliest time at which ``tick`` has something to do, or ``None``."""
        times: list[float] = []
        if self._off_due is not None:
            times.append(self._off_due)
        if (
            self.relay is Relay.ON
            and self._relay_on_since is not None
            and not self._relay_on_reported
        ):
            times.append(self._relay_on_since + self.config.relay_on_max.total_seconds())
        if self.check is not None:
            times.append(self.check.due)
        if (
            self.contact is not Contact.CLOSED
            and self.left_closed_at is not None
            and not self.open_alert_sent
        ):
            times.append(self.left_closed_at + self.config.open_alert_after.total_seconds())
        if self._unreachable_since is not None and not self._unreachable_sent:
            times.append(
                self._unreachable_since + self.config.unreachable_alert_after.total_seconds()
            )
        if self.pending is not None:
            times.append(self.pending.decide_at)
        if self.blocked_until > now:
            times.append(self.blocked_until)
        command = self.last_command
        if command is not None and command.at + self.travel > now:
            times.append(command.at + self.travel)
        return min(times) if times else None

    # --- the start ----------------------------------------------------------------------------

    def start(self) -> list[Action]:
        """Show again what a restart emptied from the UI, without sending the phone a copy."""
        if self.problem:
            self._out.append(Notify(NOTIFY_PROBLEM, self._problem_text(), copy=False))
        if self.open_alert_sent and self.left_closed_at is not None:
            self._out.append(Notify(NOTIFY_OPEN, self._open_text(), copy=False))
        return self._drain()

    def home_assistant_started(self, now: float) -> list[Action]:
        """Home Assistant has finished starting: commands may be carried out from one travel
        time on (G6)."""
        self.running = True
        self._block(now, "start")
        return self._drain()

    # --- what Home Assistant reports ----------------------------------------------------------

    def contact_update(self, now: float, contact: Contact, *, available: bool) -> list[Action]:
        """The contact's entity changed (``available`` false: the Shelly cannot be reached)."""
        was_reachable = self.reachable
        previous = self.contact
        self.contact_available = available
        self.contact = contact if available else Contact.UNKNOWN
        self._reachability(now, was_reachable)
        if self.contact is Contact.CLOSED:
            if self.open_alert_sent:
                self._out.append(Dismiss(NOTIFY_OPEN))
            if self.left_closed_at is not None or self.open_alert_sent:
                self.left_closed_at = None
                self.open_alert_sent = False
                self._out.append(Save())
        elif self.contact is Contact.NOT_CLOSED and (
            previous is Contact.CLOSED or self.left_closed_at is None
        ):
            # G8 counts from when the contact left closed; a door already open at a start
            # with nothing stored counts from now.
            self.left_closed_at = now
            self.open_alert_sent = False
            self._out.append(Save())
        check = self.check
        if check is not None and (
            (check.kind == "open" and self.contact is Contact.NOT_CLOSED)
            or (check.kind == "close" and self.contact is Contact.CLOSED)
        ):
            self.check = None
            self._out.append(Save())
        return self._drain()

    def relay_update(self, now: float, relay: Relay, *, available: bool) -> list[Action]:
        """The relay's entity changed."""
        was_reachable = self.reachable
        previous = self.relay
        self.relay_available = available
        self.relay = relay if available else Relay.UNKNOWN
        self._reachability(now, was_reachable)
        if self.relay is Relay.ON and previous is not Relay.ON:
            self._relay_on_since = now
            self._relay_on_reported = False
            self._problem_before_on = bool(self.problem)
            expected = self._relay_expected_until
            if expected is not None and now <= expected:
                self._relay_expected_until = None
                if self._off_due is not None:
                    # The 1.5 s grace for the Shelly's own off counts from its report of on,
                    # which may come late, not from the command.
                    self._off_due = max(self._off_due, now + OFF_AFTER.total_seconds())
            else:
                self._raise(
                    now,
                    "The Shelly's relay switched on without a command from this system, so it "
                    "may have given the opener an impulse of its own. Check the Shelly's "
                    "settings (rule G7): the input detached, the relay off when power returns, "
                    "no automatic on, no schedule, script or action.",
                )
                if not self._problem_before_on:
                    self._corrective_off()
        elif self.relay is not Relay.ON:
            self._relay_on_since = None
        return self._drain()

    def arrival_update(
        self, now: float, presence: Presence, *, usable: bool, live: bool = True
    ) -> list[Action]:
        """The arrival entity changed. ``usable``: its kind is one rule G9 allows and, for a
        location, its fix is accurate enough. ``live`` false: the state found at a start.

        The away time counts only from a change from home to away that the running system saw
        (13.4): a state found at a start, a change from unknown or unavailable, and anything
        unknown or unavailable in between do not count, and neither does a shorter absence.
        """
        previous = self.arrival
        self.arrival = presence
        self.arrival_usable = usable
        arrival = self.config.arrival
        if presence is Presence.AWAY:
            if previous is Presence.HOME and live:
                self.away_since = now
            elif previous is not Presence.AWAY:
                self.away_since = None
            self.pending = None
        elif presence is Presence.UNKNOWN:
            self.away_since = None
            self.pending = None
        elif previous is not Presence.HOME:
            if (
                arrival is not None
                and previous is Presence.AWAY
                and live
                and self.away_since is not None
                and now - self.away_since >= arrival.away_for.total_seconds()
            ):
                self.pending = _Pending(
                    arrived_at=now,
                    decide_at=now + arrival.settle_time.total_seconds(),
                    away_since=self.away_since,
                )
            self.away_since = None
        return self._drain()

    def condition_update(self, entity: str, on: bool | None, reported_at: float) -> list[Action]:
        """A condition entity was reported, changed or not (Home Assistant's ``last_reported``).

        A condition counts as current only when it was reported after the running system saw
        the arrival entity leave: a car connection that was on when the phone left, and whose
        end the phone could not report, proves nothing (13.4).
        """
        condition = self.conditions.get(entity)
        if condition is not None:
            condition.on = on
            condition.reported_at = reported_at
        return self._drain()

    def phone_update(self, entity: str, home: bool) -> list[Action]:
        """A named phone is at home or not; unknown, unavailable or of a kind G9 does not allow
        counts as not at home."""
        if entity in self.phones:
            self.phones[entity] = home
        return self._drain()

    def set_arrival_opening(self, on: bool) -> list[Action]:
        """The switch for arrival opening changed (its storage is the runtime's)."""
        self.arrival_opening = on
        return self._drain()

    # --- what a person does -------------------------------------------------------------------

    def refusal(self, now: float, kind: Kind) -> Refusal | None:
        """Why a person's command would not be carried out now, or ``None``."""
        config = self.config
        if self.problem:
            return Refusal(
                "problem",
                "The garage door has a problem that a person has to look at and clear first: "
                + " ".join(self.problem),
                messages=" ".join(self.problem),
            )
        if kind == "close" and not config.light_barrier:
            return Refusal(
                "no_close",
                "Closing is not offered: the configuration names no light barrier (rule G9).",
            )
        if not self.running:
            return Refusal("starting", "Home Assistant is still starting (rule G6).")
        if not self.reachable or self.contact is Contact.UNKNOWN or self.relay is Relay.UNKNOWN:
            return Refusal(
                "contact_unknown",
                "The Shelly cannot be reached or the door's contact has not reported, so the "
                "state of the door is not known (rule G5).",
            )
        if now < self.blocked_until:
            until = self._format_time(self.blocked_until)
            if self.blocked_by == "travel":
                return Refusal(
                    "travel_time",
                    f"An impulse was sent less than one travel time ago; the next one is "
                    f"possible from {until} (rule G1).",
                    until=until,
                )
            return Refusal(
                "waiting",
                f"After a start, or after the Shelly was unreachable, no impulse is sent for one "
                f"travel time, until {until} (rule G6).",
                until=until,
            )
        if kind == "open" and self.contact is not Contact.CLOSED:
            return Refusal(
                "not_closed",
                "The contact says the door is not closed, so opening is not carried out (rule G2).",
            )
        if kind == "close" and self.contact is Contact.CLOSED:
            return Refusal(
                "closed",
                "The contact says the door is closed, so closing is not carried out (rule G2).",
            )
        if self.phones and not self.any_phone_home():
            return Refusal(
                "no_phone_home",
                "No phone named in the configuration is at home, so the door is not opened or "
                "closed by command (rule G9). A phone whose state is unknown or unavailable "
                "counts as not at home.",
            )
        return None

    def command(self, now: float, kind: Kind) -> list[Action]:
        """A person's command. Raises ``Refusal`` when it is not carried out; it is then
        forgotten, never kept for later (G1, G6). What has fallen due is settled first: a check
        due at this very instant is decided before the command is judged."""
        self._due(now)
        refusal = self.refusal(now, kind)
        if refusal is not None:
            self.last_refusal = LastRefusal(refusal.key, refusal.message, now)
            refusal.actions = self._drain()
            raise refusal
        self._impulse(now, kind, "person")
        return self._drain()

    def impulse_failed(self, now: float) -> list[Action]:
        """The impulse's call failed or was not answered. It counts as sent (G1): the block and
        the check stay, and the check finds out what the door did (G2)."""
        return self._drain()

    def clear_problem(self, now: float) -> list[Action]:
        """A person looked at the door and clears the problem (G2)."""
        if self.problem:
            self.problem = []
            self.problem_since = None
            self._corrective_off_sent = False
            self._out += [Dismiss(NOTIFY_PROBLEM), Save()]
        return self._drain()

    def impulse_still_allowed(self) -> bool:
        """Asked right before an impulse that waited for its save goes out: no problem has been
        raised meanwhile (G2)."""
        return not self.problem

    def impulse_dropped(self, now: float) -> list[Action]:
        """An impulse that was decided but not sent, because a problem arose before it went out.
        It counts as sent for G1 (the block stays); its check is dropped, since the door got
        nothing to do."""
        self.check = None
        self._off_due = None
        self._relay_expected_until = None
        self._out.append(Save())
        return self._drain()

    def storage_failed(self, now: float) -> list[Action]:
        """What has to outlast a restart cannot be stored: a standing problem, so that a person
        looks before the door moves on what a restart would have forgotten (G2)."""
        self._raise(
            now,
            "The garage door's state cannot be stored, so a standing problem or the check of an "
            "impulse would not outlast a restart. Look at the disk of the server.",
        )
        return self._drain()

    # --- time ---------------------------------------------------------------------------------

    def tick(self, now: float) -> list[Action]:
        """Do what has fallen due."""
        self._due(now)
        return self._drain()

    def _due(self, now: float) -> None:
        config = self.config
        if self._off_due is not None and now >= self._off_due:
            self._off_due = None
            if self.relay is Relay.ON:
                # The Shelly's own off after one second should have come by now (G7).
                self._raise(
                    now,
                    f"The Shelly's relay was still on {OFF_AFTER.total_seconds():g} s after it "
                    "reported on, so it does not switch itself off after one second. Check its "
                    "auto-off (rule G7): without it, the relay stays on whenever this system "
                    "cannot send its own off.",
                )
            # The off after each impulse (G7), once per impulse.
            self._out.append(RelayOff())
        if (
            self.relay is Relay.ON
            and self._relay_on_since is not None
            and not self._relay_on_reported
            and now >= self._relay_on_since + config.relay_on_max.total_seconds()
        ):
            self._relay_on_reported = True
            self._raise(
                now,
                f"The Shelly's relay stayed on for longer than "
                f"{config.relay_on_max.total_seconds():g} s, so it may hold the opener's input. "
                "Check that the Shelly switches off by itself after one second (rule G7).",
            )
            if not self._problem_before_on:
                self._corrective_off()
        check = self.check
        if check is not None and now >= check.due:
            self.check = None
            self._raise(now, self._check_failed_text(check))
            self._out.append(Save())
        if (
            self.contact is not Contact.CLOSED
            and self.left_closed_at is not None
            and not self.open_alert_sent
            and now >= self.left_closed_at + config.open_alert_after.total_seconds()
        ):
            self.open_alert_sent = True
            self._out += [Save(), Notify(NOTIFY_OPEN, self._open_text())]
        if (
            self._unreachable_since is not None
            and not self._unreachable_sent
            and now >= self._unreachable_since + config.unreachable_alert_after.total_seconds()
        ):
            self._unreachable_sent = True
            self._out.append(
                Notify(
                    NOTIFY_UNREACHABLE,
                    "The garage door's Shelly has not been reachable since "
                    f"{self._format_time(self._unreachable_since)}. While it is not, the door "
                    "is not opened, neither by command nor on arrival.",
                )
            )
        if self.pending is not None and now >= self.pending.decide_at:
            self._decide(now, self.pending)

    # --- inside -------------------------------------------------------------------------------

    def _drain(self) -> list[Action]:
        out, self._out = self._out, []
        return out

    def _block(self, now: float, why: str) -> None:
        until = now + self.travel
        if until >= self.blocked_until or now >= self.blocked_until:
            self.blocked_until = until
            self.blocked_by = why

    def _reachability(self, now: float, was_reachable: bool) -> None:
        if self.reachable and not was_reachable:
            # G6: it cannot be known what happened while the Shelly was away.
            self._block(now, "reconnected")
            if self._unreachable_sent:
                self._out.append(Dismiss(NOTIFY_UNREACHABLE))
            self._unreachable_since = None
            self._unreachable_sent = False
        elif was_reachable and not self.reachable:
            self._unreachable_since = now
            self._unreachable_sent = False

    def _impulse(self, now: float, kind: Kind, by: By) -> None:
        config = self.config
        self.blocked_until = now + self.travel
        self.blocked_by = "travel"
        self._relay_expected_until = now + config.relay_on_max.total_seconds()
        self._off_due = now + OFF_AFTER.total_seconds()
        due = now + (config.open_check.total_seconds() if kind == "open" else self.travel)
        self.check = _Check(kind, now, due)
        self.last_command = Command(kind, by, now)
        # Stored before the impulse goes out, so that a restart in between keeps the check.
        self._out += [Save(), Impulse(kind, by)]

    def _corrective_off(self) -> None:
        """One off for a relay that is on when it should not be, and no second one before a
        person has cleared the problem: a Shelly that switches itself on again after an off
        would otherwise give the opener an impulse after every off (G7)."""
        if self._corrective_off_sent:
            return
        self._corrective_off_sent = True
        self._out.append(RelayOff())

    def _raise(self, now: float, message: str) -> None:
        if message in self.problem:
            return
        if not self.problem:
            self.problem_since = now
        self.problem.append(message)
        self._out += [Save(), Notify(NOTIFY_PROBLEM, self._problem_text())]

    def _problem_text(self) -> str:
        return (
            " ".join(self.problem)
            + " Until a person has looked at the door and cleared the problem (the button "
            "“Clear problem” on the dashboard), no command is carried out and the door does not "
            "open on arrival."
        )

    def _open_text(self) -> str:
        minutes = self.config.open_alert_after.total_seconds() / 60
        since = self._format_time(self.left_closed_at) if self.left_closed_at else "?"
        return (
            f"The garage door has not been closed for more than {minutes:g} min (since {since}). "
            "This system never closes it by itself."
        )

    def _check_failed_text(self, check: _Check) -> str:
        sent = self._format_time(check.sent_at)
        if check.restored:
            found = {
                Contact.CLOSED: "said closed",
                Contact.NOT_CLOSED: "said not closed",
                Contact.UNKNOWN: "could not be read",
            }[self.contact]
            return (
                f"The check of the command to {check.kind} the garage door at {sent} was "
                "interrupted by a stop of Home Assistant or of this integration, and after the "
                f"start the contact {found}: it is not known what the door did after the "
                "impulse (rule G2)."
            )
        if self.contact is Contact.UNKNOWN:
            what = "could not be read when the check was due, so it is not known what the door did"
        elif check.kind == "open":
            what = (
                f"still said closed {self.config.open_check.total_seconds():g} s after the "
                "impulse to open: the door may be locked, or the contact may be wrong (stuck at "
                "closed) and the impulse may have moved an open door"
            )
        else:
            what = (
                "did not say closed one travel time after the impulse to close: the door may "
                "have been moving and stopped, something may be in its way, or the contact may "
                "be wrong (wire broken, magnet shifted)"
            )
        return (
            f"The command to {check.kind} the garage door at {sent} did not do what it should: "
            f"the contact {what} (rule G2)."
        )

    def _decide(self, now: float, pending: _Pending) -> None:
        """The arrival rule's one decision, at the end of the settle time (13.4)."""
        self.pending = None
        arrival = self.config.arrival
        if arrival is None or not self.arrival_opening:
            return
        if self.arrival is not Presence.HOME or not self.arrival_usable:
            return
        for condition in self.conditions.values():
            if condition.on is not True:
                return
            if condition.reported_at is None or condition.reported_at <= pending.away_since:
                return
        reason = self._arrival_obstacle(now, arrival.repeat_lock.total_seconds())
        if reason is not None:
            self._out.append(
                Notify(NOTIFY_ARRIVAL, f"An arrival did not open the garage door: {reason}.")
            )
            return
        self._impulse(now, "open", "arrival")
        self.last_arrival_open = now
        self._out += [
            Save(),
            Notify(
                NOTIFY_ARRIVAL,
                "The garage door was opened because a phone arrived home "
                f"({self._format_time(now)}). This system does not close it by itself.",
            ),
        ]

    def _arrival_obstacle(self, now: float, repeat_lock: float) -> str | None:
        if self.problem:
            return "the door has a problem that has not been cleared"
        if not self.running:
            return "Home Assistant was still starting"
        if not self.reachable or self.contact is Contact.UNKNOWN or self.relay is Relay.UNKNOWN:
            return "the door's contact or the Shelly's relay cannot be read"
        if now < self.blocked_until:
            if self.blocked_by == "travel":
                return "a travel time was running after an impulse"
            return "the system was waiting one travel time after a start or a reconnection"
        if self.contact is not Contact.CLOSED:
            return "the contact says the door is not closed"
        if self.last_arrival_open is not None and now - self.last_arrival_open < repeat_lock:
            return (
                "the arrival rule opened the door less than "
                f"{_span(repeat_lock)} before (the repeat lock)"
            )
        return None
