"""The simulator's telegrams decoded by the pinned wmbusmeters, as the service runs at home (work
package 30).

One run of the image named in ``compose.yaml``, with the service's own entry point
(``wmbusmeters/entrypoint.sh``) and the configuration and meter files that ``./cave apply`` writes
(``cave_ops.radio``), reading generated telegrams through ``rtlwmbus:CMD(...)`` as the simulated
home does, and publishing through a stand-in for ``mosquitto_pub`` that records what it is asked
to publish. Every serial number and key is invented:

* ``10000001`` sends plain telegrams and has no key, ``10000002`` encrypts and its meter file has
  the right key: over a season that crosses the reference date, wmbusmeters decodes exactly the
  values the simulator encoded, and the integration reads them so;
* ``10000003`` encrypts and its meter file has a wrong key, ``10000004`` encrypts and has none,
  ``10000005`` is plain and its meter file has a key: no value is published, and the retained
  problem names the reason;
* neighbours in range: another flat's allocators ``91000001`` (plain) and ``91000002``
  (encrypted), and a device of another make with the number ``10000001``: no trace of them in
  the log or among the published messages.

It needs Docker and pulls the image, so it runs in the pipeline and is skipped where Docker is
missing (``tests/sim/wmbus_rig.py`` runs it).
"""

from __future__ import annotations

import itertools
import json
from datetime import date, datetime, timedelta
from fractions import Fraction
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from cave_ops import radio as ops_radio
from cave_sim.wmbus.allocator import AllocatorSpec, SimulatedAllocator
from custom_components.cave_costs import radio
from custom_components.cave_costs.ledger import Ledger
from custom_components.cave_costs.schema import parse
from tests.sim.wmbus_rig import PASSWORD, Run, requires_docker, run_wmbusmeters

pytestmark = requires_docker
BERLIN = ZoneInfo("Europe/Berlin")
KEY = "000102030405060708090A0B0C0D0E0F"
WRONG_KEY = "F0E0D0C0B0A090807060504030201000"


def device(serial: str, key: str | None = None, manufacturer: str = "QDS") -> SimulatedAllocator:
    spec = AllocatorSpec(
        serial,
        date(2025, 10, 1),
        units_per_day=12.0,
        key=bytes.fromhex(key) if key else None,
        manufacturer=manufacturer,
    )
    return SimulatedAllocator(spec, BERLIN)


@pytest.fixture(scope="module")
def season(tmp_path_factory: pytest.TempPathFactory) -> tuple[Run, dict[str, list[dict[str, Any]]]]:
    """The run, and per allocator that decodes what it showed at each telegram."""
    meters = [
        ops_radio.Meter("plain", "10000001", None),
        ops_radio.Meter("encrypted", "10000002", KEY),
        ops_radio.Meter("wrong_key", "10000003", WRONG_KEY),
        ops_radio.Meter("no_key", "10000004", None),
        ops_radio.Meter("needless_key", "10000005", KEY),
    ]
    ours = {"10000001": device("10000001"), "10000002": device("10000002", KEY)}
    failing = [
        device("10000003", KEY),
        device("10000004", KEY),
        device("10000005"),
    ]
    neighbours = [
        device("91000001"),
        device("91000002", KEY),
        device("10000001", manufacturer="LSE"),
    ]
    lines: list[str] = []
    shown: dict[str, list[dict[str, Any]]] = {serial: [] for serial in ours}
    at = datetime(2025, 10, 1, 12, tzinfo=BERLIN)
    # The failing ones first: the service's problem messages are written while it runs.
    for allocator in failing:
        lines += [allocator.telegram(at), allocator.telegram(at + timedelta(minutes=8))]
    while at < datetime(2026, 3, 1, tzinfo=BERLIN):
        for serial, allocator in ours.items():
            lines.append(allocator.telegram(at))
            shown[serial].append(allocator.snapshot(at))
        lines += [neighbour.telegram(at) for neighbour in neighbours]
        at += timedelta(days=9, hours=7)

    run = run_wmbusmeters(tmp_path_factory.mktemp("wmbus"), meters, lines)
    return run, shown


def expected(snapshot: dict[str, Any], serial: str) -> radio.Telegram:
    return radio.Telegram(
        serial=serial,
        current=Fraction(snapshot["current"]),
        reference_date=(
            date.fromisoformat(snapshot["reference_date"]) if snapshot["reference_date"] else None
        ),
        reference_value=(
            Fraction(snapshot["reference_value"]) if snapshot["reference_date"] else None
        ),
        month_date=date.fromisoformat(snapshot["month_date"]) if snapshot["month_date"] else None,
        month_value=Fraction(snapshot["month_value"]) if snapshot["month_date"] else None,
    )


@pytest.mark.parametrize("serial", ["10000001", "10000002"])
def test_every_telegram_is_decoded_into_exactly_the_values_encoded(season, serial):
    run, shown = season
    messages = run.messages(f"cave/radio/telegram/{serial}")

    assert len(messages) == len(shown[serial]), run.log
    decoded = [radio.parse_telegram(serial, message) for message in messages]
    assert decoded == [expected(snapshot, serial) for snapshot in shown[serial]]
    # The season crosses the reference date 2025-12-31: before it there is none, after it its
    # value, and the current value started again from zero.
    assert decoded[0] is not None
    assert decoded[0].reference_date is None
    assert decoded[-1] is not None
    assert decoded[-1].reference_date == date(2025, 12, 31)
    assert any(
        a is not None and b is not None and b.current < a.current
        for a, b in itertools.pairwise(decoded)
    )
    assert json.loads(messages[-1])["id"] == serial


def test_a_reading_by_radio_shows_whether_its_telegram_was_encrypted(season):
    """Work package 63: the decoded JSON is the same for a plain and an encrypted telegram (the
    test above), so the encryption is told by the meter file's key, which wmbusmeters enforces by
    publishing a value only for a telegram whose encryption matches it. Fed through the integration
    with ``10000001`` configured without a key and ``10000002`` with one, the reading of the plain
    allocator is plain and that of the encrypted one encrypted."""
    run, _shown = season
    config = parse(
        {
            "version": 1,
            "reference_date": "12-31",
            "radio": {"driver": "qcaloric"},
            "radiators": [
                {
                    "id": "plain",
                    "name": "Plain",
                    "room": "a",
                    "allocator": {"serial": "10000001", "from": "2025-10-01"},
                },
                {
                    "id": "encrypted",
                    "name": "Encrypted",
                    "room": "b",
                    "allocator": {"serial": "10000002", "from": "2025-10-01", "key": KEY},
                },
            ],
        },
        {"a": "A", "b": "B"},
    )
    receiver = radio.RadioReceiver(config)
    ledger = Ledger()
    at = datetime(2025, 10, 1, 12, tzinfo=BERLIN)
    readings = {}
    for radiator, serial in (("plain", "10000001"), ("encrypted", "10000002")):
        message = run.messages(f"cave/radio/telegram/{serial}")[0]
        decision = receiver.on_telegram(serial, message, ledger, at, BERLIN)
        assert decision is not None, run.log
        assert decision.record, run.log
        outcome = ledger.record(
            config,
            radiator,
            at,
            decision.telegram.current,
            radio.SOURCE,
            now=at,
            tz=BERLIN,
            reference_value=decision.reference_value,
            encrypted=decision.encrypted,
        )
        assert outcome.status == "recorded", outcome.reason
        readings[radiator] = ledger.latest(radiator)

    assert readings["encrypted"].encrypted is True
    assert readings["plain"].encrypted is False
    # The keys never reach the stored readings.
    for reading in ledger.readings:
        assert KEY not in json.dumps(reading.to_json())


@pytest.mark.parametrize(
    ("serial", "reason"),
    [("10000003", "key_wrong"), ("10000004", "key_missing"), ("10000005", "not_encrypted")],
)
def test_a_telegram_that_cannot_be_decrypted_publishes_no_value_but_the_reason(
    season, serial, reason
):
    run, _shown = season

    assert run.messages(f"cave/radio/telegram/{serial}") == []
    problems = run.messages(f"cave/radio/problem/{serial}")
    # wmbusmeters warns once per allocator and start, except for a plain telegram where it
    # expected an encrypted one, which it names every time.
    assert problems, run.log
    assert all(radio.parse_problem(problem) is not None for problem in problems)
    assert {json.loads(problem)["reason"] for problem in problems} == {reason}
    retained = [args for args, _ in run.published if f"cave/radio/problem/{serial}" in args]
    assert all("-r" in args for args in retained)


@pytest.mark.parametrize("serial", ["10000001", "10000002"])
def test_a_decoded_telegram_clears_the_allocators_retained_problem(season, serial):
    """After a key was corrected, the problem left on the broker must not come back with every
    start of Home Assistant: each decoded telegram empties it."""
    run, shown = season
    clears = [
        args
        for args, _ in run.published
        if "-t" in args and args[args.index("-t") + 1] == f"cave/radio/problem/{serial}"
    ]

    assert len(clears) == len(shown[serial])
    assert all("-r" in args and args[args.index("-m") + 1] == "" for args in clears)
    assert radio.parse_problem("") is None


def test_the_neighbours_leave_no_trace(season):
    run, shown = season
    topics = {args[args.index("-t") + 1] for args, _ in run.published}

    assert topics == {
        "cave/radio/telegram/10000001",
        "cave/radio/telegram/10000002",
        "cave/radio/problem/10000001",
        "cave/radio/problem/10000002",
        "cave/radio/problem/10000003",
        "cave/radio/problem/10000004",
        "cave/radio/problem/10000005",
    }
    for trace in ("91000001", "91000002", "LSE"):
        assert trace not in run.log
        assert all(trace not in " ".join(args) for args, _ in run.published)
    # The other make's device with our number added no telegram to ours.
    assert len(run.messages("cave/radio/telegram/10000001")) == len(shown["10000001"])


def test_the_broker_login_is_in_the_options_file_never_on_the_command_line(season):
    run, _shown = season

    assert run.published
    for args, options in run.published:
        assert PASSWORD not in " ".join(args)
        assert options.split() == ["-h", "mosquitto", "-p", "1883", "-u", "cave", "-P", PASSWORD]
    assert PASSWORD not in run.log


def test_without_a_meter_file_the_service_refuses_to_start_and_lists_nobody(tmp_path):
    """wmbusmeters without a meter prints the number of every device it hears; the entry point
    never lets it run so."""
    neighbour = device("91000001")
    lines = [neighbour.telegram(datetime(2026, 1, 20, 12, tzinfo=BERLIN))]

    run = run_wmbusmeters(tmp_path, [], lines)

    assert "no allocator is configured for radio" in run.log
    assert "91000001" not in run.log
    assert run.published == []


def test_no_key_of_a_meter_file_appears_in_the_log_or_on_the_broker(season):
    """The keys are secrets: wmbusmeters' log, every value published and every problem carry
    none, in any spelling, whether the key decrypts, is wrong, or is not needed."""
    run, _shown = season
    # Only a run that decoded with the key and reported the wrong one can show either missing.
    assert run.messages("cave/radio/telegram/10000002")
    assert run.messages("cave/radio/problem/10000003")

    published = " ".join(" ".join(args) for args, _options in run.published)
    for key in (KEY, WRONG_KEY):
        for spelling in (key, key.lower()):
            assert spelling not in run.log
            assert spelling not in published
