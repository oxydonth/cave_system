"""The interface of the heating's features (work package 57).

A feature of ``cave_heating`` (the insights, the window reminder, the holiday mode, the mould
guard, ...) is one class that implements :class:`Feature`, and one line in the list the controller
keeps (``HeatingRuntime._features``). The controller calls each hook of each feature through one
guarded helper, ``HeatingRuntime.hook``: an error in one feature's hook is logged once until the
hook works again, shown under ``failing`` in the diagnostics, and replaced by that hook's
first-start value, so that it cannot stop the timer, the state file, the other features or the
start of the integration. What a feature needs of the controller is :class:`FeatureHost`.

The hooks and where the controller calls them:

* ``configure(config, now)``: on start and on every reload with a valid applied file. The
  feature creates itself, keeps itself or removes itself, as its block of the file says. The
  first time it exists, ``restore`` fills it from its part of the state file.
* ``next_moments(now)``: when the feature next needs the controller to evaluate.
* ``store()``: the feature's part of the state file, or None for nothing. ``store_home()``: its
  keys of the state file's ``home``, which ``home_keys`` names.
* ``started(now)``: Home Assistant has finished starting.
* ``hears()``: the entities whose states the feature is told (work package 113), and
  ``heard(entity_id, state, now)``: one of them has a new state, before the evaluation it causes.
  ``read(entity_id, state, now, at_start)``: its state as it is, after the feature was configured
  at a start or on a reload. Each entity is guarded on its own.
* ``read_home(now)``: an evaluation, first of all, before the home's away is worked out.
* ``before_rooms(now, away)`` and ``after_rooms(now, away)``: an evaluation, before and after
  the rooms' decisions. ``step_failed(now)`` runs when one of them raised, ``step_ok(now)`` when
  neither did, for a feature whose moments must not fire again at once after a failure.
* The hooks of one room, inside its evaluation. ``room_preheat(room, now, held_back, schedule)``:
  whether the room is to be heated to comfort before its schedule says so.
  ``room_decided(room, now, decision)``: what the room does, after its thermostats were sent.
  ``room_configured(room, previous, now)``: the room is made, at the start or on reload.
  ``room_target_offset(room, decision, sensor, now)``: what is added to the target sent to its
  thermostats. ``room_hand_settled(room, until, turned)``: a change at a thermostat became the
  room's override. ``room_moments(room, now)``: as ``next_moments``, for one room.
  ``room_store(room)``: the feature's keys of the room's entry of the state file, which
  ``room_keys`` names.
  Each is guarded for each room on its own (``HeatingRuntime.room_hook``).
* ``stopping(now)``: the controller stops, or Home Assistant does.
* ``sensors()`` and ``awaits_report()``: the sensors the feature reads in each evaluation (a change
  of one is a reason to evaluate, and each is judged by its device's reports as a room sensor is,
  concept section 5.4), and whether it waits for one to report again (added by work package 71).

A stored part that cannot be read is not the feature's business: ``restore`` is called through
``HeatingRuntime._restored``, which applies the rule of concept section 11 (``stored.py``).

What a feature declares (work package 118), so that no other file has to name it:

* ``entities``: the home's entities it brings, each a :class:`DeclaredEntity`. The controller asks
  the file, not the feature, which of them exist: ``DeclaredEntity.wanted``. A
  :class:`DeclaredSwitch` needs nothing else: ``is_on`` and ``attributes`` say what it shows and
  ``turn`` what a press does, which is not guarded, since a refusal has to reach the person.
* ``shows``: which keys of its part the diagnostics download has with their values. ``reports``
  gives the entries and ``download`` what is seen of each, for a feature that needs more.
* ``words``: how the repair notice names it.

The controller makes a feature whose class stands in its list, from the part of the state file
under ``key``. A message goes out by ``HeatingRuntime.send`` and is taken back by ``clear``.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Final, Protocol

from homeassistant.const import Platform
from homeassistant.exceptions import ServiceValidationError

from .clock_step import ClockStep
from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import State

    from .logic import Decision
    from .runtime import RoomRuntime
    from .schema import HeatingConfig


#: What stands in the diagnostics download in place of a value that is left out: ``REDACTED`` of
#: Home Assistant's diagnostics, on which only the platform ``diagnostics.py`` depends. A test
#: compares the two.
LEFT_OUT: Final = "**REDACTED**"


def named(entry: Any, keys: Collection[str]) -> Any:
    """``entry`` with the values of ``keys`` at its own level, every other one left out, so that
    a new key is not seen until somebody names it. What is no mapping has no keys to name and is
    left out as a whole; None, a part that is not there, stays."""
    if entry is None:
        return None
    if not isinstance(entry, Mapping):
        return LEFT_OUT
    return {key: value if key in keys else LEFT_OUT for key, value in entry.items()}


def named_each(entries: Any, show: Callable[[Any], Any]) -> Any:
    """A part that has an entry for each room, by its id: each as ``show`` gives it. What is no
    such part is left out as a whole; None stays."""
    if not isinstance(entries, Mapping):
        return named(entries, ())
    return {name: show(entry) for name, entry in entries.items()}


def without(data: Any, keys: Iterable[str]) -> Any:
    """``data`` with the value of every key of ``keys`` at its own level left out; a value that
    is not a mapping, ``None`` for a part not configured, stays as it is."""
    if not isinstance(data, Mapping):
        return data
    keys = frozenset(keys)
    return {key: LEFT_OUT if key in keys else value for key, value in data.items()}


def without_anywhere(data: Any, keys: Iterable[str]) -> Any:
    """``data`` with the value of every key of ``keys`` left out, at any depth, whatever it is.

    Home Assistant's own ``async_redact_data`` keeps ``None`` and an empty string as they are;
    this replaces None and empty values as well, so that a left-out value reads the same whatever
    it holds.
    """
    keys = frozenset(keys)
    if isinstance(data, Mapping):
        return {
            key: LEFT_OUT if key in keys else without_anywhere(value, keys)
            for key, value in data.items()
        }
    if isinstance(data, list):
        return [without_anywhere(item, keys) for item in data]
    return data


def refused(key: str, **placeholders: str) -> ServiceValidationError:
    """A refusal on the dashboard, in the words of ``key``."""
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders or None,
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class DeclaredEntity:
    """An entity of the home that a feature brings: ``<platform>.cave_<key>``, with the unique ID
    ``home_<key>``. Platform and key together name it."""

    platform: Platform
    key: str  # also its translation key
    #: Whether the applied file asks for it. None: while the feature's block is in the file, which
    #: only an ``OptionalFeature`` has; every other says it here.
    wanted: Callable[[HeatingConfig], bool] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DeclaredSwitch(DeclaredEntity):
    """A switch, which the feature's ``is_on``, ``attributes`` and ``turn`` show and turn."""

    platform: Platform = Platform.SWITCH
    unrecorded: frozenset[str] = frozenset()  # the attributes that the recorder leaves out
    #: Unavailable while the feature does not exist, though the file asks for it. False: off.
    gone_with_feature: bool = False


class FeatureHost(Protocol):
    """What the interface itself needs of the controller; ``HeatingRuntime`` implements it. A
    feature of the heating types its host as ``HeatingRuntime`` and uses what it needs of it."""

    @property
    def config(self) -> HeatingConfig:
        """The applied file in effect."""
        ...

    @property
    def started(self) -> bool:
        """Whether Home Assistant has finished starting."""
        ...

    def restored_part[T](self, part: str, new: Callable[[], T], fill: Callable[[T], object]) -> T:
        """``new()`` filled by ``fill`` from a stored part; a fresh ``new()`` if that fails
        (the rule of concept section 11)."""
        ...


class HasState(Protocol):
    """What a feature's own object gives the state file."""

    def to_dict(self) -> Any:
        """Its part of the state file."""
        ...


@dataclass(frozen=True, slots=True)
class DialTurn:
    """A turn at a thermostat's dial that has settled (concept section 5.5)."""

    dial: float  # what it was turned to
    meant: float  # the room's target it asks for, which may lie beyond the room's range
    before: float  # the room's target until then
    distance: float  # how much more than that target (or, beyond the range, ``meant``) it showed


class Feature[T]:
    """One feature of the heating. A subclass sets ``name`` and ``key`` and overrides the hooks
    it needs; the others do nothing."""

    #: How the log and the diagnostics name the feature ("the mould guard").
    name: str
    #: The features (by ``name``) that come before this one in the controller's list, because this
    #: one reads what they said in the same evaluation. The reason stands with each.
    after: tuple[str, ...] = ()
    #: The log line of a hook that failed, with the feature and the hook in place of ``%s``.
    failure: str = "%s failed; it is tried again, the rest goes on"
    #: The key of the feature's part of the state file, None when it stores nothing.
    key: str | None = None
    #: The feature's keys of the state file's ``home``, which ``store_home`` writes.
    home_keys: tuple[str, ...] = ()
    #: The feature's keys of a room's entry of the state file, which ``room_store`` writes.
    room_keys: tuple[str, ...] = ()
    #: The home's entities it brings.
    entities: tuple[DeclaredEntity, ...] = ()
    #: The keys at the top of its part that the diagnostics download has with their values; every
    #: other one is there without. None: nothing of the feature is in the download. No default: a
    #: class that says nothing fails a test, and the download has nothing of it.
    shows: frozenset[str] | None
    #: The key in ``texts.py`` of the words by which the repair notice names it.
    words: str | None = None

    def __init__(self, host: FeatureHost, stored: Mapping[str, Any] | None = None) -> None:
        """``stored`` is the feature's part as the state file held it at the start."""
        self.host = host
        #: The feature while the applied file asks for it, else None.
        self.instance: T | None = None
        #: The part as stored, kept until a valid file says whether the feature is wanted. Left
        #: in place while the feature cannot be created, so that the state file keeps it.
        self.kept: Mapping[str, Any] | None = stored if isinstance(stored, Mapping) else None

    def is_on(self, key: str, now: datetime) -> bool:
        """What the declared switch ``key`` shows. For most: the feature exists and is on."""
        raise NotImplementedError

    def attributes(self, key: str, now: datetime) -> Mapping[str, Any]:
        """What the switch ``key`` shows beside it, also while the feature does not exist."""
        return {}

    def turn(self, key: str, on: bool, now: datetime) -> None:
        """A person turned the switch ``key``. An error it raises is what the person sees. It
        refuses before it changes anything, since nothing is evaluated after an error.
        The controller evaluates after it, unless the feature does not exist; then it is asked
        all the same, to refuse or to do nothing."""
        raise NotImplementedError

    def reports(self, stored: Mapping[str, Any]) -> Mapping[str, Any]:
        """The feature's entries in the controller's state, with every value. ``stored`` is what
        the state file gets."""
        return {} if self.key is None else {self.key: stored.get(self.key)}

    def download(self, name: str, entry: Any, config: HeatingConfig) -> Any:
        """The entry ``name`` of ``reports`` as the diagnostics download has it. What is left out
        of every part of the download is out already."""
        return named(entry, self.shows or ())

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        """Make the feature as the applied file says (the hook of start and reload)."""

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        """When the feature next needs an evaluation; moments not after ``now`` are ignored."""
        return ()

    def store(self) -> Any:
        """The feature's part of the state file; None writes nothing under its key."""
        return None

    def store_home(self) -> Mapping[str, Any]:
        """The feature's keys of the state file's ``home``, those of ``home_keys``."""
        return {}

    def sensors(self) -> Iterable[str]:
        """The entities the feature reads in each evaluation. The controller evaluates when one
        changes and judges it by its device's reports (section 5.4); read it with
        ``HeatingRuntime.fresh_reading``. Asked at every subscription, so after every reload."""
        return ()

    def hears(self) -> Iterable[str]:
        """The entities whose states the feature is told through ``heard`` and ``read``. A change
        of one is a reason to evaluate. Asked at every subscription, so after every reload."""
        return ()

    def heard(self, entity_id: str, state: State | None, now: datetime) -> None:
        """An entity of ``hears`` has a new state; None: Home Assistant does not have it."""

    def read(self, entity_id: str, state: State | None, now: datetime, at_start: bool) -> None:
        """An entity of ``hears`` as it is when the controller begins to listen, when Home
        Assistant has finished starting, both ``at_start``, and after a reload."""
        self.heard(entity_id, state, now)

    def awaits_report(self) -> bool:
        """Whether the feature waits for a sensor of ``sensors`` that is stale to report again,
        so that its report, though its value repeats, is a reason to evaluate."""
        return False

    def started(self, now: datetime) -> None:
        """Home Assistant has finished starting."""

    def read_home(self, now: datetime) -> None:
        """An evaluation, first of all: what the home's mode and away are worked out from."""

    def before_rooms(self, now: datetime, away: bool) -> None:
        """An evaluation, before the rooms are decided."""

    def after_rooms(self, now: datetime, away: bool) -> None:
        """An evaluation, after the rooms are decided."""

    def room_configured(
        self, room: RoomRuntime, previous: RoomRuntime | None, now: datetime
    ) -> None:
        """A room is made, at the start or on reload; ``previous`` is what it was before."""

    def room_moments(self, room: RoomRuntime, now: datetime) -> Iterable[datetime | None]:
        """When the feature next needs an evaluation for this room, as ``next_moments``."""
        return ()

    def room_store(self, room: RoomRuntime) -> Mapping[str, Any]:
        """The feature's keys of the room's entry of the state file, those of ``room_keys``."""
        return {}

    def room_target_offset(
        self, room: RoomRuntime, decision: Decision, sensor: float | None, now: datetime
    ) -> float:
        """After a room's decision: what is added to the target sent to its thermostats."""
        return 0.0

    def room_hand_settled(self, room: RoomRuntime, until: datetime, turned: DialTurn) -> None:
        """A change at a thermostat of the room became its override, which ends at ``until``."""

    def room_preheat(
        self, room: RoomRuntime, now: datetime, held_back: bool, schedule: State | None
    ) -> bool:
        """Before a room's decision: whether it is to be heated to comfort early. ``held_back``:
        the room is away or in a holiday; ``schedule`` is its schedule's state now."""
        return False

    def room_decided(self, room: RoomRuntime, now: datetime, decision: Decision) -> None:
        """A room's decision of this evaluation, after its thermostats were sent."""

    def step_failed(self, now: datetime) -> None:
        """One of this evaluation's hooks raised."""

    def step_ok(self, now: datetime) -> None:
        """This evaluation's hooks did not raise."""

    def clock_stepped(self, step: ClockStep) -> None:
        """The server's clock was changed (concept section 5.4). A feature that waits for moments
        it keeps in memory moves them (``ClockStep.end``, ``ClockStep.start``), or it waits longer
        by as much as the clock was set back. Dates and moments a person chose stay, and so do
        figures that count each time once (the insights, the book, the radiator check): they stand
        still until the clock has passed what was counted."""

    def stopping(self, now: datetime) -> None:
        """The controller or Home Assistant stops."""


class OptionalFeature[T: HasState, B](Feature[T]):
    """A feature that exists while its block of the applied file does, keeps its figures across a
    reload and, the first time, continues from what the state file held.

    A subclass gives its ``block`` of the file (None: not wanted), says how to ``create`` a
    feature, how to ``restore_into`` a new one, how to ``reconfigure`` a kept one and what
    ``drop`` does when it is no longer wanted.
    """

    def block(self, config: HeatingConfig) -> B | None:
        """The feature's block of the applied file, None when the file does not ask for it."""
        raise NotImplementedError

    def create(self, block: B, config: HeatingConfig, now: datetime) -> T:
        """A feature as at the first start."""
        raise NotImplementedError

    def restore_into(self, instance: T, stored: Mapping[str, Any], now: datetime) -> None:
        """Fill a new feature from its stored part."""
        raise NotImplementedError

    def reconfigure(self, instance: T, block: B, config: HeatingConfig, now: datetime) -> None:
        """Take the applied file's changes into a feature that is kept."""
        raise NotImplementedError

    def keeps(self, instance: T, block: B, config: HeatingConfig) -> bool:
        """Whether a feature that exists can go on under ``config``; if not, a new one begins."""
        return True

    def drop(self, instance: T | None, now: datetime) -> None:
        """The feature is no longer wanted: what it showed is removed. ``instance`` is None when
        it did not exist."""

    def settled(self, config: HeatingConfig, now: datetime) -> None:
        """After every configuration of a wanted feature."""

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        block = self.block(config)
        if block is None:
            instance, self.instance, self.kept = self.instance, None, None
            self.drop(instance, now)
            return
        current = self.instance
        if current is not None and self.keeps(current, block, config):
            self.reconfigure(current, block, config, now)
        else:
            stored = self.kept if current is None else None
            if stored is None:
                self.instance = self.create(block, config, now)
            else:
                self.instance = self.host.restored_part(
                    self.name,
                    lambda: self.create(block, config, now),
                    lambda created: self.restore_into(created, stored, now),
                )
            self.kept = None
        self.settled(config, now)

    def store(self) -> Any:
        instance = self.instance
        return self.kept if instance is None else instance.to_dict()
