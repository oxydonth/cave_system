"""The sentences in the costs' attributes that a card prints (work package 79, step 3): each is
one of ``texts.py``, in English to the letter as before and German with the setting. The paths
are those the dashboard's guard lets the sentence helper print (``tests/tools/text_guard.py``).
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import replace
from datetime import date, datetime
from fractions import Fraction
from typing import Any

from cave_sim.season import Schedule
from custom_components.cave_costs import calculator as calc
from custom_components.cave_costs import cooling, report
from custom_components.cave_costs import texts as costs_texts
from custom_components.cave_costs.cooling import CoolingHour, CoolingQuestion
from custom_components.cave_costs.effect import NoWitness, Outcome, Reason
from custom_components.cave_costs.language import Said
from custom_components.cave_costs.ledger import Ledger
from tests.cave_costs import (
    changes_results,
    seasons,
    test_calculator,
    test_cooling,
    test_electricity,
)
from tests.cave_costs.synthetic import (
    BILL_2025,
    MONTHLY,
    REPLACEMENT,
    TZ,
    at,
    config_data,
    load,
    record,
    with_factors,
    year_of_readings,
)
from tests.tools.text_guard import COSTS_SENTENCES

NOW = at(2026, 1, 20, 12)
ENGLISH_WORDS = re.compile(
    r"\b(the|is|are|not|and|has|have|been|cannot|with|for|of|to|than|since|until|check|please|"
    r"its|does|no)\b",
    re.IGNORECASE,
)


def sentences(value: object, path: str = "") -> Iterator[tuple[str, object]]:
    """Each value at one of the card's paths; lists do not count in a path."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            yield from sentences(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list | tuple):
        for item in value:
            yield from sentences(item, path)
    elif value is not None and path in COSTS_SENTENCES:
        yield path, value


def reports() -> Iterator[Mapping[str, Any]]:
    """Every attribute of reports that reach each sentence."""
    billed = load(with_factors(config_data(bills=[BILL_2025])))
    early = load(with_factors(config_data(bills=[dict(BILL_2025, to="2025-12-31")])))
    few = Ledger()
    record(few, early, "living_window", at(2026, 2, 1), 300)
    rough = load(config_data(advance_payment={"monthly": 85, "includes_hot_water": True}))
    unrated = load(config_data(bills=[BILL_2025]))
    short = Ledger()
    record(short, rough, "living_window", at(2025, 11, 1), 0)
    record(short, rough, "living_window", at(2026, 1, 1, 1), 40, reference_value=Fraction(50))
    priced = [
        load(
            with_factors(
                config_data(
                    prices=[{"from": "2025-01-01", "price_per_unit": "0.08", "source": source}]
                )
            )
        )
        for source in ("landlord", "metering_company")
    ]
    weeks = (date(2025, 2, 3), date(2025, 2, 10))
    # Bills whose periods the readings do not reach, or begin within.
    ahead = load(with_factors(config_data(bills=[dict(BILL_2025, to="2026-12-31")])))
    within = load(with_factors(config_data(bills=[dict(BILL_2025, **{"from": "2025-01-15"})])))
    # Only the advance payment, and an allocator exchanged whose old device has no factor.
    data = with_factors(config_data(advance_payment={"monthly": 85}))
    data["radiators"][0]["exchanges"] = [
        {"date": "2024-11-15", "final_value": 1300, "serial": REPLACEMENT, "start_value": 0}
    ]
    data["radiators"][0]["ratings"] = [
        {"from": "2020-10-01", "to": "2024-11-14", "scale": "unit"},
        {"from": "2024-11-15", "scale": "unit", "factor": "1.2"},
    ]
    exchanged = load(data)
    # A bill whose period ends without the reference-date values.
    unfinished = Ledger()
    for radiator, values in MONTHLY.items():
        for (year, month), value in values:
            record(unfinished, billed, radiator, at(year, month, 1), value)
    for config, ledger, now in (
        (billed, unfinished, NOW),
        (exchanged, year_of_readings(exchanged), at(2025, 12, 20)),
        (billed, year_of_readings(billed), NOW),
        (billed, year_of_readings(billed), at(2026, 2, 3, 12)),
        (early, few, at(2026, 2, 3)),
        (rough, year_of_readings(rough), NOW),
        (rough, short, NOW),
        (unrated, year_of_readings(unrated), NOW),
        (load(config_data()), year_of_readings(load(config_data())), NOW),
        *((config, year_of_readings(config), NOW) for config in (*priced, ahead, within)),
    ):
        built = report.build(config, ledger, now, TZ, weeks=weeks, hours={})
        for shown in [*built.costs.values(), *built.units.values(), *built.radiators.values()]:
            yield shown.attributes
        yield built.bill_check.attributes
        yield built.week_comparison.attributes


def estimates() -> Iterator[Mapping[str, Any]]:
    """Days spread in each way, and the reasons why a day has no figure."""
    ordinary = seasons.read(test_calculator.ordinary())
    off = seasons.winter(schedule=Schedule(off=[(date(2025, 12, 1), date(2026, 1, 15))]))
    still = seasons.read(
        off, extra=lambda day: 0 if day.year == 2025 else 30 if day.month == 1 else 60
    )
    own = seasons.config(
        rooms=[{"id": "hall", "name": "Flur"}],
        radiators=[
            {
                "id": seasons.RADIATOR,
                "name": "Flur",
                "room": "hall",
                "allocator": {"serial": "90000001", "from": "2020-10-01"},
            }
        ],
    )
    first_day = datetime(2025, 10, 1, 20, tzinfo=TZ)
    later = datetime(2026, 5, 1, 12, tzinfo=TZ)
    for run, now, hours in (
        (ordinary, later, ordinary.hours),
        (ordinary, later, {}),
        (ordinary, first_day, ordinary.hours),
        (still, later, still.hours),
        (still, datetime(2026, 1, 1, 12, tzinfo=TZ), still.hours),
        (ordinary, datetime(2026, 4, 1, 20, tzinfo=TZ), {}),
        (seasons.read(test_calculator.ordinary(), own), later, {}),
        (seasons.read(test_calculator.ordinary(), times=[first_day]), later, ordinary.hours),
    ):
        built = report.build(run.config, run.ledger, now, TZ, hours=hours)
        for shown in [*built.costs.values(), *built.units.values()]:
            yield shown.attributes
    # Without any reading, and with a reference-date value left out.
    empty = load(config_data())
    missing = load(config_data())
    ledger = Ledger()
    record(ledger, missing, "living_window", at(2025, 12, 1), 100)
    record(ledger, missing, "living_window", at(2026, 1, 2), 20)
    record(ledger, missing, "living_window", at(2026, 1, 3), 30)
    for config, found in ((empty, Ledger()), (missing, ledger)):
        built = report.build(config, found, at(2026, 1, 3, 12), TZ, hours={})
        for shown in [*built.costs.values(), *built.units.values()]:
            yield shown.attributes


def refusals() -> Iterator[Mapping[str, Any]]:
    """The calculator's other answers for the heating."""
    ordinary = test_calculator.ordinary()
    ask = test_calculator.ask
    run = seasons.read(ordinary)
    few = seasons.read(ordinary, times=test_calculator.at_days(0, 30, 60, 89))
    hall = seasons.config(rooms=[{"id": "hall", "name": "Flur"}])
    flat = seasons.read(ordinary, hall)
    own = replace(run.config, rooms=tuple(replace(room, own=True) for room in run.config.rooms))
    away = replace(
        run.config, rooms=tuple(replace(room, follows_away=False) for room in run.config.rooms)
    )
    one_day = seasons.config(
        prices=[{"from": "2025-10-02", "price_per_unit": "0.08", "source": "landlord"}]
    )
    days = seasons.config(
        prices=[{"from": "2026-01-01", "price_per_unit": "0.08", "source": "landlord"}]
    )
    rated = seasons.config(
        radiators=[
            {
                "id": seasons.RADIATOR,
                "name": "Wohnzimmer Fenster",
                "room": seasons.ROOM,
                "allocator": {"serial": "90000001", "from": "2020-10-01"},
                "ratings": [{"from": "2020-10-01", "scale": "unit", "factor": "1.0"}],
            }
        ],
        prices=[{"from": "2025-10-02", "price_per_unit": "0.08", "source": "landlord"}],
    )
    yield ask(few, calc.COMFORT_TEMPERATURE, -1).as_dict()
    yield ask(flat, calc.COMFORT_TEMPERATURE, -1, room="hall").as_dict()
    yield ask(replace(run, config=own), calc.COMFORT_TEMPERATURE, -1).as_dict()
    yield ask(replace(run, config=away), calc.AWAY_DAYS, 3).as_dict()
    yield ask(run, calc.COMFORT_TEMPERATURE, -1, start=None, end=date(2026, 3, 1)).as_dict()
    yield ask(run, "nothing", -1).as_dict()
    for config in (one_day, days, rated):
        yield ask(seasons.read(ordinary, config), calc.ECO_TEMPERATURE, -2).as_dict()


def calculations() -> Iterator[Mapping[str, Any]]:
    run = test_calculator.read(test_calculator.ordinary())
    for change in calc.ALL_CHANGES:
        for amount in (-1, 1):
            yield test_calculator.ask(run, change, amount).as_dict()
    yield test_calculator.ask(run, calc.ECO_TEMPERATURE, -1, room="nowhere").as_dict()
    yield test_calculator.ask(run, calc.ECO_TEMPERATURE, -1, start=None).as_dict()
    yield test_calculator.ask(
        run, calc.ECO_TEMPERATURE, -1, start=date(2026, 2, 1), end=date(2026, 1, 1)
    ).as_dict()


def cooling_answers() -> Iterator[Mapping[str, Any]]:
    ask = test_cooling.ask
    july = {"start": date(2026, 7, 1), "end": date(2026, 8, 31)}
    yield ask(30, 1.0, **july)
    yield ask(30, 1.0, prices=[{"from": "2026-08-01", "price_per_kwh": "0.30"}], **july)
    yield ask(30, 1.0, verified=None, **july)
    yield ask(3, 1.0, **july)
    yield ask(30, 1.0, room="nowhere", **july)
    yield ask(30, 1.0, end=date(2026, 8, 31))
    yield ask(30, 1.0, start=date(2026, 8, 31), end=date(2026, 7, 1))
    # The outdoor temperature from the table, and never above the target.
    for outdoor, real in ((30.0, 0.0), (20.0, 1.0)):
        counter, records = test_cooling.summer(30)
        records = {key: CoolingHour(1.0, 25.0, outdoor, real) for key in records}
        config, figures = test_cooling.figures_for({"verified": "2026-07-01"}, {"bedroom": counter})
        yield cooling.calculate_cooling(
            config,
            figures,
            {"bedroom": records},
            test_cooling.NAMES,
            CoolingQuestion(1.0, **july),
            at(2026, 9, 15, 12),
            TZ,
        )
    yield cooling.calculate_cooling(
        load(config_data()), {}, {}, {}, CoolingQuestion(1.0), at(2026, 9, 15, 12), TZ
    )


def cooling_figures() -> Iterator[Mapping[str, Any]]:
    now = at(2026, 8, 2, 12)
    hour = test_cooling.h(2026, 8, 2, 9)
    earlier = test_cooling.h(2026, 8, 1, 9)
    counted = {
        "bedroom": {hour: test_cooling.Change(Fraction("0.9"))},
        "office": {earlier: test_cooling.Change(Fraction("0.9"))},
    }
    for changes in (
        {"rooms": test_cooling.TWO_ROOMS},
        {
            "rooms": test_cooling.TWO_ROOMS,
            "prices": [{"from": "2026-08-02", "price_per_kwh": "0.30"}],
        },
    ):
        config, figures = test_cooling.figures_for(changes, counted)
        for shown in cooling.build(config, figures, test_cooling.NAMES, now, TZ).values():
            yield shown.attributes


def device_figures() -> Iterator[Mapping[str, Any]]:
    found = test_electricity.settings()
    shown, _problems = test_electricity.computed(
        found,
        test_electricity.changes((at(2026, 3, 15, 9), 1.0)),
        test_electricity.NOON,
    )
    for one in shown.values():
        yield one.attributes


def changes_answers() -> Iterator[Mapping[str, Any]]:
    """What did it bring? (work package 89): invented answers that reach each of its sentences."""
    config = load(config_data(changes=[{"date": "2025-02-03", "what": "x"}]))
    less = changes_results.result()
    figure = less.radiators[0]
    conditions = replace(less.conditions[0], eco_moved=True, hours_moved=True)
    results = [
        replace(less, apart_days=90, days=(date(2025, 1, 6), date(2025, 1, 20))),
        replace(
            less,
            outcome=Outcome.MORE,
            low=3,
            high=9,
            whole_flat=True,
            witness_percent=4,
            no_witness=NoWitness.FEW_ROOMS,
            radiators=(replace(figure, percent=8), replace(figure, percent=None)),
            before=replace(less.before, raw=True),
            conditions=(replace(conditions, away_share_before=0.5, away_share_after=0.0),),
        ),
        replace(less, no_witness=NoWitness.WHOLE_FLAT, conditions=(conditions,)),
        *(
            changes_results.unanswered(
                Outcome.WAITING if reason is Reason.NOT_YET else Outcome.CANNOT_TELL,
                reason,
                radiator="Bad",
                smallest_percent=20,
                final=final,
            )
            for reason in Reason
            for final in (False, True)
        ),
    ]
    yield report.changes_shown(config, tuple(results)).attributes


def every_sentence() -> list[tuple[str, object]]:
    return [
        found
        for source in (
            reports,
            estimates,
            calculations,
            refusals,
            cooling_answers,
            cooling_figures,
            device_figures,
            changes_answers,
        )
        for attributes in source()
        for found in sentences(attributes)
    ]


def test_every_sentence_a_card_prints_is_one_of_the_table_in_both_languages() -> None:
    found = every_sentence()

    assert {path for path, _value in found} == COSTS_SENTENCES
    for path, value in found:
        assert isinstance(value, Said), (path, value)
        assert value.table is costs_texts.TEXTS, (path, value)
        german = value.in_("de")
        assert german != str(value), (path, value)
        assert not ENGLISH_WORDS.search(re.sub(r"\S*[_.]\S*|follows_away: false", "", german)), (
            path,
            german,
        )


# Fallbacks behind another reason: no case here reaches them.
UNREACHED = {"bill_nothing_read", "no_estimate_for", "units_unknown"}


def test_the_sentences_reach_every_key_of_their_part_of_the_table() -> None:
    """A sentence added to the table without a case here would be checked by nothing."""
    keys: set[str] = set()

    def used(value: object) -> None:
        if isinstance(value, Said):
            keys.add(value.key)
            for item in value.values.values():
                used(item)
        elif hasattr(value, "items") and isinstance(value.items, tuple):
            for item in value.items:
                used(item)

    for _path, value in every_sentence():
        used(value)

    table = list(costs_texts.TEXTS)
    printed = set(table[table.index("sentences") :])
    assert printed - keys == UNREACHED
