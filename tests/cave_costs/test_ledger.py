"""Rule K3: a reading is kept as entered, checked against the ones around it."""

from __future__ import annotations

from fractions import Fraction

from custom_components.cave_costs.ledger import Ledger, Reading
from tests.cave_costs.synthetic import NOW, TZ, at, config_data, load, record

CONFIG = load(config_data())


def test_a_value_lower_than_the_one_before_within_a_period_is_refused_with_the_reason() -> None:
    ledger = Ledger()
    record(ledger, CONFIG, "living_window", at(2025, 3, 1), 590)
    outcome = ledger.record(
        CONFIG, "living_window", at(2025, 4, 1), Fraction(580), "phone", now=NOW, tz=TZ
    )
    assert outcome.status == "refused"
    assert outcome.reason == (
        "580 is lower than 590, read on 2025-03-01 10:00. Within a billing period the display "
        "only counts up; a lower value is accepted only when a reference date lies between the "
        "two readings, or an exchange of the allocator, entered in costs.yaml and applied, does"
    )
    assert [r.value for r in ledger.readings] == [590]  # a refused value is not kept


def test_a_lower_value_across_the_reference_date_is_accepted_and_asks_for_its_value() -> None:
    ledger = Ledger()
    record(ledger, CONFIG, "living_window", at(2025, 12, 1), 1380)
    outcome = ledger.record(
        CONFIG, "living_window", at(2026, 1, 2), Fraction(30), "phone", now=NOW, tz=TZ
    )
    assert (outcome.status, outcome.needs_reference) == ("recorded", True)
    radiator = CONFIG.radiators[0]
    missing = ledger.missing_reference_values(CONFIG, radiator, TZ)
    assert [(instant.isoformat(), reading.value) for instant, reading in missing] == [
        ("2026-01-01T00:00:00+01:00", 30)
    ]
    corrected = ledger.correct(
        CONFIG, "living_window", now=NOW, tz=TZ, reference_value=Fraction(1500)
    )
    assert corrected.status == "recorded"
    assert not corrected.needs_reference
    assert ledger.missing_reference_values(CONFIG, radiator, TZ) == []


def test_a_reference_date_value_lower_than_the_reading_before_it_is_refused() -> None:
    ledger = Ledger()
    record(ledger, CONFIG, "living_window", at(2025, 12, 1), 1380)
    outcome = ledger.record(
        CONFIG,
        "living_window",
        at(2026, 1, 2),
        Fraction(30),
        "dashboard",
        now=NOW,
        tz=TZ,
        reference_value=Fraction(1300),
    )
    assert outcome.status == "refused"
    assert outcome.reason.startswith("the reference-date value 1300 is lower than 1380")


def test_a_reference_date_value_without_a_reference_date_in_between_is_refused() -> None:
    ledger = Ledger()
    record(ledger, CONFIG, "living_window", at(2025, 3, 1), 590)
    outcome = ledger.record(
        CONFIG,
        "living_window",
        at(2025, 4, 1),
        Fraction(800),
        "dashboard",
        now=NOW,
        tz=TZ,
        reference_value=Fraction(700),
    )
    assert outcome.status == "refused"
    assert "no reference date lies between" in outcome.reason


def test_more_units_a_day_than_the_bound_is_held_until_confirmed() -> None:
    config = load(config_data(readings={"max_units_per_day": 20}))
    ledger = Ledger()
    record(ledger, config, "living_window", at(2025, 3, 1), 590)
    # 590 to 5900 in a month: a digit too many.
    outcome = ledger.record(
        config, "living_window", at(2025, 4, 1), Fraction(5900), "phone", now=NOW, tz=TZ
    )
    assert outcome.status == "held"
    assert "171.29 units a day" in outcome.reason
    assert ledger.latest("living_window").value == 590  # type: ignore[union-attr]
    held = ledger.held("living_window")
    assert held is not None
    assert held.value == 5900
    # 21 units a day in the following month would also be over the bound; 600 a month is not.
    assert ledger.confirm("living_window", now=NOW).status == "recorded"
    assert ledger.latest("living_window").value == 5900  # type: ignore[union-attr]
    assert ledger.held("living_window") is None
    assert ledger.confirm("living_window", now=NOW).status == "refused"


def test_a_held_reading_corrected_is_checked_again_and_counts() -> None:
    config = load(config_data(readings={"max_units_per_day": 20}))
    ledger = Ledger()
    record(ledger, config, "living_window", at(2025, 3, 1), 590)
    ledger.record(config, "living_window", at(2025, 4, 1), Fraction(5900), "phone", now=NOW, tz=TZ)
    outcome = ledger.correct(config, "living_window", now=NOW, tz=TZ, value=Fraction(800))
    assert outcome.status == "recorded"
    assert [r.value for r in ledger.active("living_window")] == [590, 800]
    assert ledger.held("living_window") is None


def test_a_correction_supersedes_and_keeps_the_old_entry() -> None:
    ledger = Ledger()
    record(ledger, CONFIG, "bedroom_wall", at(2025, 2, 1), 160)
    record(ledger, CONFIG, "bedroom_wall", at(2025, 3, 1), 3000)
    record(ledger, CONFIG, "bedroom_wall", at(2025, 4, 1), 4000)
    first_wrong = ledger.active("bedroom_wall")[1]
    # The March value is checked against the readings on both sides.
    too_high = ledger.correct(
        CONFIG, "bedroom_wall", now=NOW, tz=TZ, reading_id=first_wrong.id, value=Fraction(4200)
    )
    assert too_high.status == "refused"
    assert too_high.reason == "4200 is higher than 4000, read later on 2025-04-01 10:00"
    outcome = ledger.correct(
        CONFIG, "bedroom_wall", now=NOW, tz=TZ, reading_id=first_wrong.id, value=Fraction(300)
    )
    assert outcome.status == "recorded"
    assert outcome.reading is not None
    assert outcome.reading.supersedes == first_wrong.id
    assert [r.value for r in ledger.active("bedroom_wall")] == [160, 300, 4000]
    old = ledger.get(first_wrong.id)
    assert old is not None
    assert old.superseded_by == outcome.reading.id
    assert old.value == 3000
    assert len(ledger.readings) == 4


def test_a_reading_stored_before_the_encryption_field_reads_as_not_known() -> None:
    """Work package 63: the stored state of a release before this one has no ``encrypted`` field,
    and such a reading reads unchanged, with the encryption not known (``None``)."""
    old = {
        "id": 1,
        "radiator": "living_window",
        "time": "2026-01-20T12:00:00+01:00",
        "value": "150",
        "source": "radio",
        "recorded_at": "2026-01-20T12:00:00+01:00",
    }

    reading = Reading.from_json(old)

    assert reading.encrypted is None
    assert "encrypted" not in reading.to_json()


def test_the_encryption_of_a_radio_reading_survives_storage() -> None:
    """A radio reading keeps whether its telegram was encrypted through the storage; ``False`` is
    kept as ``False``, not dropped as a missing field would be (work package 63)."""
    now = at(2026, 1, 20, 12)
    for encrypted in (True, False):
        reading = Reading(
            id=1,
            radiator="living_window",
            time=now,
            value=Fraction(150),
            source="radio",
            recorded_at=now,
            encrypted=encrypted,
        )
        assert reading.to_json()["encrypted"] is encrypted
        assert Reading.from_json(reading.to_json()).encrypted is encrypted


def test_a_future_time_and_a_time_before_the_allocator_are_refused() -> None:
    ledger = Ledger()
    future = ledger.record(
        CONFIG, "living_window", at(2027, 7, 1), Fraction(1), "dashboard", now=NOW, tz=TZ
    )
    assert (future.status, future.reason) == ("refused", "2027-07-01 10:00 lies in the future")
    early = ledger.record(
        CONFIG, "living_window", at(2019, 1, 1), Fraction(1), "dashboard", now=NOW, tz=TZ
    )
    assert early.status == "refused"
    assert "before Wohnzimmer Fenster's first allocator started on 2020-10-01" in early.reason


def test_after_an_exchange_the_new_device_is_compared_with_its_start_value() -> None:
    data = config_data()
    data["radiators"][0]["exchanges"] = [
        {"date": "2025-03-10", "final_value": 650, "serial": "90000009", "start_value": 5}
    ]
    config = load(data)
    ledger = Ledger()
    record(ledger, config, "living_window", at(2025, 3, 1), 590)
    below = ledger.record(
        config, "living_window", at(2025, 4, 1), Fraction(4), "dashboard", now=NOW, tz=TZ
    )
    assert below.status == "refused"
    assert "lower than the start value 5 of the allocator 90000009" in below.reason
    record(ledger, config, "living_window", at(2025, 4, 1), 150)


def test_the_ledger_survives_its_storage_exactly() -> None:
    ledger = Ledger()
    record(ledger, CONFIG, "living_window", at(2025, 12, 1), "1380.5", check_value="57")
    ledger.record(
        CONFIG,
        "living_window",
        at(2026, 1, 2),
        Fraction(30),
        "phone",
        now=NOW,
        tz=TZ,
        reference_value=Fraction("1500.25"),
        asked_for="2025-12",
    )
    ledger.record_monthly("2025-12", Fraction(410), None, now=NOW)
    ledger.record_monthly("2025-12", Fraction(420), Fraction("612.5"), now=NOW)
    again = Ledger.from_json(ledger.to_json())
    assert again.readings == ledger.readings
    assert again.monthly == ledger.monthly
    assert again.readings[0].value == Fraction(2761, 2)
    assert again.monthly_figures()["2025-12"].units == 420


def test_a_first_allocator_installed_after_the_reference_date_counts_up_from_its_start_value() -> (
    None
):
    data = config_data()
    data["radiators"][0]["allocator"] = {
        "serial": "90000001",
        "from": "2026-03-01",
        "start_value": 50,
    }
    config = load(data)
    ledger = Ledger()
    outcome = ledger.record(
        config, "living_window", at(2026, 4, 1), Fraction(30), "dashboard", now=NOW, tz=TZ
    )
    assert outcome.status == "refused"
    assert "30 is lower than the start value 50 of the allocator 90000001" in outcome.reason
    record(ledger, config, "living_window", at(2026, 4, 1), 80)
