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
# the files that take ten or more. The end of the log of the pipeline's job `test` lists every
# file's (results.py). These are of the first run in parts, 26 December 2026.
# A runner's speed changes all of them alike. A time that no longer fits only unbalances the parts,
# and so does a missing file; tests/pipeline/test_shard.py fails for a name that is no file.
SECONDS: Final[dict[str, float]] = {
    "tests/bootstrap/test_bootstrap_tool.py": 15,
    "tests/bootstrap/test_fritz_setup.py": 47,
    "tests/cave_bins/test_form.py": 13,
    "tests/cave_bins/test_renewal.py": 10,
    "tests/cave_bins/test_runtime_form.py": 12,
    "tests/cave_costs/test_cooling_integration.py": 26,
    "tests/cave_costs/test_effect.py": 16,
    "tests/cave_costs/test_effect_statistics.py": 145,
    "tests/cave_costs/test_electricity_integration.py": 26,
    "tests/cave_costs/test_estimate.py": 11,
    "tests/cave_costs/test_notifications.py": 17,
    "tests/cave_costs/test_radio.py": 12,
    "tests/cave_costs/test_sentences.py": 22,
    "tests/cave_dwd/test_random.py": 17,
    "tests/cave_heating/test_airing_ha.py": 21,
    "tests/cave_heating/test_book_ha.py": 89,
    "tests/cave_heating/test_dry_air_ha.py": 185,
    "tests/cave_heating/test_guest_devices_ha.py": 16,
    "tests/cave_heating/test_guest_mode_ha.py": 88,
    "tests/cave_heating/test_holiday_ha.py": 56,
    "tests/cave_heating/test_month_service.py": 11,
    "tests/cave_heating/test_mould_ha.py": 11,
    "tests/cave_heating/test_pollen_line_ha.py": 16,
    "tests/cave_heating/test_preheat.py": 34,
    "tests/cave_heating/test_preheat_season.py": 492,
    "tests/cave_heating/test_radiator_season.py": 207,
    "tests/cave_heating/test_summer_hints_ha.py": 251,
    "tests/cave_heating/test_validate.py": 15,
    "tests/devices/test_cooling_costs.py": 206,
    "tests/devices/test_cooling_rules.py": 258,
    "tests/devices/test_fritz_sensors.py": 18,
    "tests/devices/test_lamp_dusk.py": 18,
    "tests/devices/test_lamp_rules.py": 18,
    "tests/devices/test_models.py": 23,
    "tests/devices/test_portasplit.py": 20,
    "tests/devices/test_remote_rules.py": 11,
    "tests/devices/test_rooms.py": 14,
    "tests/devices/test_sensors.py": 17,
    "tests/devices/test_thermostats.py": 27,
    "tests/docs/test_contracts.py": 12,
    # Skipped without a browser, as in these jobs; e2e.yml runs its tests.
    "tests/e2e/test_cards_browser.py": 2,
    "tests/e2e/test_shard.py": 20,
    "tests/fritz_home/test_costs.py": 33,
    "tests/fritz_home/test_home.py": 18,
    "tests/fritz_home/test_preheat.py": 118,
    "tests/fritz_home/test_sensor_correction.py": 148,
    "tests/fritz_home/test_sensors.py": 27,
    "tests/fritz_home/test_weather.py": 61,
    "tests/fritz_home/test_window_guess.py": 15,
    "tests/fritz_home/test_window_reminder.py": 19,
    "tests/ops/maintenance/test_backup_restore_reports.py": 16,
    "tests/ops/maintenance/test_clock_ahead.py": 12,
    "tests/ops/maintenance/test_command_alerts.py": 13,
    "tests/ops/maintenance/test_image_pruning.py": 16,
    "tests/ops/maintenance/test_offsite_watch.py": 18,
    "tests/ops/maintenance/test_os_updates.py": 33,
    "tests/ops/maintenance/test_record_names.py": 21,
    "tests/ops/maintenance/test_rehearsal_findings.py": 16,
    "tests/ops/maintenance/test_rolling_backups.py": 29,
    "tests/ops/maintenance/test_undo_cut_points.py": 24,
    "tests/ops/maintenance/test_update.py": 16,
    "tests/ops/maintenance/test_update_button.py": 15,
    "tests/ops/maintenance/test_update_dashboard.py": 14,
    "tests/ops/maintenance/test_update_restarts.py": 23,
    "tests/ops/maintenance/test_watch.py": 54,
    "tests/ops/test_alert.py": 12,
    "tests/ops/test_alert_connection.py": 12,
    "tests/ops/test_apply_bins.py": 194,
    "tests/ops/test_offsite.py": 29,
    "tests/ops/test_silence.py": 21,
    "tests/packages/test_cave_notifications.py": 32,
    "tests/packages/test_daily_summary.py": 75,
    "tests/packages/test_lived_in_ha.py": 45,
    "tests/packages/test_notify_service.py": 14,
    "tests/packages/test_push_repeat.py": 20,
    "tests/packages/test_readings_due.py": 17,
    "tests/packages/test_relevant_devices.py": 19,
    "tests/packages/test_restarts_and_limits.py": 24,
    "tests/packages/test_synthetic_day.py": 83,
    "tests/packages/test_tv_film_ha.py": 21,
    "tests/packages/test_tv_ha.py": 103,
    "tests/packages/test_tv_unavailable.py": 12,
    "tests/packages/test_tv_welcome_ha.py": 143,
    "tests/pipeline/test_results.py": 14,
    "tests/pipeline/test_shard.py": 33,
    "tests/sim/test_home_assistant_mqtt.py": 12,
    "tests/sim/test_zigbee2mqtt_settings.py": 11,
    "tests/tools/templates/test_cooling_costs_template.py": 18,
    "tests/tools/templates/test_cooling_template.py": 17,
    "tests/tools/templates/test_costs_templates.py": 23,
    "tests/tools/templates/test_german_templates.py": 18,
    "tests/tools/test_cards.py": 164,
    "tests/tools/test_dashboard_texts.py": 72,
    "tests/tools/test_extras.py": 10,
    "tests/tools/test_render_dashboard.py": 14,
}
# A test of any other file: what those tests take on average.
DEFAULT_SECONDS_A_TEST: Final = 0.06
# What ci.yml runs in the last part besides the suite: the Python 3.11 tests and hassfest, 154
# seconds in the same run on all four processors, so four times that in the seconds above.
LAST_PART_HEAD_START: Final = 616.0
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
