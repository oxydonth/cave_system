"""The test suite in parts that run side by side: ``pytest --part=K/N``, or ``make test`` with
``TEST_PART=K/N``.

The pipeline's job `test` waits for the longest part, so the parts are balanced by how long each
test file takes (``SECONDS``), with the plan of the scenarios' parts (``tests/e2e/shard.py``): the
longest file first, each to the part with the least time so far. The last part starts with
``LAST_PART_HEAD_START``, what ci.yml runs in its job besides the suite.

A part is whole files, so that what a file sets up once stays set up once. Together the N parts
are every test pytest collects, each in exactly one, without a list to keep up to date: a file
that ``SECONDS`` does not name counts ``DEFAULT_SECONDS_A_TEST`` for each of its tests.
``results.py`` proves it in the pipeline, over what the parts really ran.

Without ``--part`` every test runs.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Final

from tests.e2e import shard as scenarios

OPTION: Final = "--part"

# How long the tests of each file take on GitHub's runners, one after the other, in whole seconds:
# the files that take ten or more, and three of very many quick tests, which the average below
# would count far too long. The end of the log of the pipeline's job `test` lists every file's
# (results.py).
# Measured on 27 and 28 December 2026 in eight green runs on main (52161735512, 52164022764,
# 52171909423, 52176284971, 52190719889, 52200644497, 52208027261 and 52226779037). One runner can
# take twice as long as another, so the times of one run's parts do not compare with each other:
# these are brought to the average speed of the 24 runners, and are the median of the runs in which
# the file had as many tests as in the newest.
# A time that no longer fits only unbalances the parts, and so does a missing file;
# tests/pipeline/test_shard.py fails for a name that is no file.
SECONDS: Final[dict[str, float]] = {
    "tests/bootstrap/test_bootstrap_tool.py": 14,
    "tests/bootstrap/test_fritz_setup.py": 44,
    "tests/cave_bins/test_form.py": 13,
    "tests/cave_bins/test_runtime_form.py": 11,
    "tests/cave_costs/test_cooling_integration.py": 21,
    "tests/cave_costs/test_effect.py": 11,
    "tests/cave_costs/test_effect_statistics.py": 157,
    "tests/cave_costs/test_electricity_integration.py": 18,
    "tests/cave_costs/test_notifications.py": 39,
    "tests/cave_costs/test_radio.py": 13,
    "tests/cave_costs/test_sentences.py": 11,
    "tests/cave_dwd/test_random.py": 19,
    "tests/cave_heating/test_airing_ha.py": 25,
    "tests/cave_heating/test_book_ha.py": 68,
    "tests/cave_heating/test_calendar_unread_ha.py": 61,
    "tests/cave_heating/test_days_off_ha.py": 31,
    "tests/cave_heating/test_dry_air_ha.py": 119,
    "tests/cave_heating/test_full_warmup.py": 23,
    "tests/cave_heating/test_guest_devices_fritz.py": 19,
    "tests/cave_heating/test_guest_devices_ha.py": 16,
    "tests/cave_heating/test_guest_mode_ha.py": 64,
    "tests/cave_heating/test_holiday.py": 5,
    "tests/cave_heating/test_holiday_ha.py": 55,
    "tests/cave_heating/test_logic.py": 12,
    "tests/cave_heating/test_month_service.py": 10,
    "tests/cave_heating/test_on_our_way_ha.py": 203,
    "tests/cave_heating/test_pollen_line_ha.py": 17,
    "tests/cave_heating/test_preheat.py": 22,
    "tests/cave_heating/test_preheat_season.py": 268,
    "tests/cave_heating/test_radiator_season.py": 150,
    "tests/cave_heating/test_record.py": 40,
    "tests/cave_heating/test_summer_hints_ha.py": 193,
    "tests/cave_heating/test_validate.py": 17,
    "tests/devices/test_cooling_costs.py": 181,
    "tests/devices/test_cooling_rules.py": 218,
    "tests/devices/test_fritz_sensors.py": 13,
    "tests/devices/test_lamp_dusk.py": 14,
    "tests/devices/test_lamp_rules.py": 15,
    "tests/devices/test_models.py": 18,
    "tests/devices/test_portasplit.py": 14,
    "tests/devices/test_rooms.py": 16,
    "tests/devices/test_sensors.py": 17,
    "tests/devices/test_thermostats.py": 26,
    "tests/docs/test_documentation.py": 5,
    # Skipped without a browser, as in these jobs; e2e.yml runs its tests.
    "tests/e2e/test_cards_browser.py": 4,
    "tests/e2e/test_shard.py": 37,
    "tests/fritz_home/test_costs.py": 30,
    "tests/fritz_home/test_home.py": 15,
    "tests/fritz_home/test_preheat.py": 138,
    "tests/fritz_home/test_sensor_correction.py": 173,
    "tests/fritz_home/test_sensors.py": 22,
    "tests/fritz_home/test_weather.py": 54,
    "tests/fritz_home/test_window_guess.py": 11,
    "tests/fritz_home/test_window_reminder.py": 12,
    "tests/ops/maintenance/test_backup_restore_reports.py": 14,
    "tests/ops/maintenance/test_clock_ahead.py": 12,
    "tests/ops/maintenance/test_command_alerts.py": 12,
    "tests/ops/maintenance/test_databases.py": 23,
    "tests/ops/maintenance/test_image_pruning.py": 11,
    "tests/ops/maintenance/test_offsite_watch.py": 21,
    "tests/ops/maintenance/test_os_updates.py": 39,
    "tests/ops/maintenance/test_record_names.py": 18,
    "tests/ops/maintenance/test_rehearsal_findings.py": 13,
    "tests/ops/maintenance/test_releases_followed.py": 38,
    "tests/ops/maintenance/test_rolling_backups.py": 28,
    "tests/ops/maintenance/test_undo_cut_points.py": 18,
    "tests/ops/maintenance/test_update.py": 10,
    "tests/ops/maintenance/test_update_aborts.py": 21,
    "tests/ops/maintenance/test_update_back.py": 17,
    "tests/ops/maintenance/test_update_button.py": 15,
    "tests/ops/maintenance/test_update_dashboard.py": 11,
    "tests/ops/maintenance/test_update_left_alone.py": 27,
    "tests/ops/maintenance/test_update_restarts.py": 19,
    "tests/ops/maintenance/test_update_steps.py": 10,
    "tests/ops/maintenance/test_watch.py": 54,
    "tests/ops/test_alert.py": 13,
    "tests/ops/test_alert_connection.py": 11,
    "tests/ops/test_apply_bins.py": 150,
    "tests/ops/test_offsite.py": 38,
    "tests/ops/test_silence.py": 15,
    "tests/ops/test_validators.py": 81,
    "tests/packages/test_cave_notifications.py": 30,
    "tests/packages/test_daily_summary.py": 69,
    "tests/packages/test_lived_in_ha.py": 51,
    "tests/packages/test_notify_service.py": 13,
    "tests/packages/test_push_repeat.py": 25,
    "tests/packages/test_readings_due.py": 21,
    "tests/packages/test_relevant_devices.py": 20,
    "tests/packages/test_restarts_and_limits.py": 29,
    "tests/packages/test_synthetic_day.py": 86,
    "tests/packages/test_tv_film_ha.py": 16,
    "tests/packages/test_tv_ha.py": 74,
    "tests/packages/test_tv_unavailable.py": 10,
    "tests/packages/test_tv_welcome_ha.py": 93,
    "tests/pipeline/test_results.py": 16,
    "tests/pipeline/test_shard.py": 31,
    "tests/server/home/test_home.py": 10,
    "tests/sim/test_home_assistant_mqtt.py": 10,
    "tests/tools/templates/test_cooling_costs_template.py": 16,
    "tests/tools/templates/test_costs_templates.py": 27,
    "tests/tools/test_cards.py": 140,
    "tests/tools/test_contained.py": 56,
    "tests/tools/test_dashboard_texts.py": 93,
    "tests/tools/test_render_dashboard.py": 17,
}
# A test of any other file: what those tests take on average, in the same runs.
DEFAULT_SECONDS_A_TEST: Final = 0.065
# What ci.yml runs in the last part besides the suite: the Python 3.11 tests and hassfest, 174
# seconds on all four processors at the same average speed. The four together get through 3.57
# seconds of tests in a second, so 3.57 times that in the seconds above.
LAST_PART_HEAD_START: Final = 620.0
# The files whose times results.py prints.
LISTED_FROM: Final = 10.0


def parse(spec: str) -> tuple[int, int]:
    """``"K/N"`` as ``(K, N)``, with 1 <= K <= N; anything else is an error."""
    try:
        return scenarios.parse(spec)
    except ValueError:
        raise ValueError(
            f"{OPTION} must be K/N, such as 1/3, with K from 1 to N; got {spec!r}"
        ) from None


def seconds(file: str, tests: int) -> float:
    """How long the ``tests`` tests of ``file`` take, one after the other."""
    return SECONDS.get(file, tests * DEFAULT_SECONDS_A_TEST)


def files_of_parts(tests: Iterable[str], parts: int) -> list[set[str]]:
    """The files of each of ``parts`` parts, given the file of every test.

    The files are planned by name, not in the order given, so that every part's job makes the same
    plan.
    """
    counts = Counter(tests)
    files = sorted(counts)
    chosen = scenarios.plan(
        files, parts, lambda file: seconds(file, counts[file]), LAST_PART_HEAD_START
    )
    return [{files[index] for index in indices} for indices in chosen]


def select[T](items: Sequence[T], files: Sequence[str], spec: str) -> tuple[list[T], list[T]]:
    """The items of part ``spec`` and the others, each in the order given; ``files`` names the
    file of each item."""
    part, parts = parse(spec)
    mine = files_of_parts(files, parts)[part - 1]
    kept = [item for item, file in zip(items, files, strict=True) if file in mine]
    others = [item for item, file in zip(items, files, strict=True) if file not in mine]
    return kept, others
