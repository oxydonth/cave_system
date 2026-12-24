# WP42 — Holiday mode

**State:** built (#123).

**Depends on:** 38, 39, 40

**Implementer:** Opus 5.5, extra-high. **Reviewer:** Fable 5.2, high. **Why this level:** Two rows of the decision table that hold every room for days and heat it high while nobody is home, a calendar as a second source, restarts and clock jumps at any point, and a contract change of `cave_heating`; it must change nothing in a home until a holiday is set

**Goal.** A holiday needs nothing done by hand: every room is held at a low holiday temperature while it lasts, and every heated room warms up high some hours before its end, so that the walls take up heat again, until someone is home; set on the dashboard, or from a calendar (concept section 5.11).

**Background.** Before it, a holiday was the home mode `away` set by hand: every room at the away temperature, and nothing warmed the flat before the return. On the return day presence still reports nobody home, so row 5 of the decision table holds the away temperature even while the schedule is on. The owner asked for the feature in December 2026: heat every room properly before the return, high, and resume the schedule once someone is home.

**Deliverables**

- **A pure module `holiday.py`** with rules H1 to H11: a holiday's phases (planned, holiday, warm-up, over) as a function of the time alone; the dashboard's holiday and the calendar's, the dashboard's winning when both are in effect; the warm-up ended by someone home, or `wait_after_end` after the end; the refusals; the one notification; what the state file keeps.
- **Rows 4a and 4b** of the decision table in `logic.py`, between rows 4 and 5: the holiday temperature with the preset `away` and the reason `holiday`, and the warm-up's with the preset `boost` and the reason `warmup`. Rows 1 to 4 keep their meaning. While a holiday is in effect, the pre-heat is told that the home is away.
- **The controller**: the optional `holiday:` block (`calendar`, `title`, `wait_after_end`), the calendar read through `calendar.get_events`, the timer at each phase change, the notification through `script.cave_notify` with the id `cave_heating_holiday` and the button "Open dashboard" of work package 41, the repair notice `missing_calendar_<entity>`, the state file, and the diagnostics with the holiday's moments redacted.
- **The entities**, only while the block is configured: `switch.cave_holiday`, `datetime.cave_holiday_start`, `datetime.cave_holiday_end`, `number.cave_holiday_temperature`, `switch.cave_holiday_warmup`, `number.cave_holiday_warmup_lead`, `number.cave_holiday_warmup_temperature`, `button.cave_end_holiday` and `sensor.cave_holiday`, named in English and German, removed with the block. The reasons `holiday` and `warmup` in the reason sensor and the room thermostat.
- **The costs** count the reasons `holiday` and `warmup` as wanted on (concept section 15.7).
- **The dashboard**: the holiday's card at the end of the home's section, through `_holiday_cards(home)` in `tools/render_dashboard.py`, only with the block: a tile of the sensor, the holiday in words, and the rows that set it.
- **Documentation**: concept sections 5.1, 5.2, 5.3, the new 5.11, 6 and 15.7 (a contract change); the integration's README; `docs/dashboard-and-notifications.md`.

**Acceptance**

- The pure module's tests: every phase and its boundaries, the warm-up's lead and wait, someone home before and during the warm-up, a home without presence, the end button, both sources and the dashboard winning, the calendar's events (title, all-day, timed, merged), a calendar holiday first read after its end, the refusals, the state file with values that cannot be real, clock jumps forward and back; rows 4a and 4b in every combination of the decision table's conditions.
- **In Home Assistant**, on fake thermostats, a phone as presence and Home Assistant's real calendar integration: the entities at their defaults with no command sent, so no change in a home that only adds the block; the whole timeline from the dashboard, with a thermostat whose maximum is below the warm-up temperature; nobody coming home; without the warm-up; without presence; the home mode `off`, a window pause and a boost during a holiday; the refusals as messages; the calendar with its title, an all-day event, an edit, a failing read, a missing calendar and the dashboard winning; a restart in every phase and while Home Assistant starts; a reload that removes the block. On the FRITZ! home of work package 18, the fake FRITZ!Box receives the holiday's and the warm-up's targets and the schedule's again.
- The dashboard's tests: the golden homes unchanged, the card only with the block, its rows and its text rendered by Home Assistant's template engine; the documents quote the notification as the module sends it.
- A breakage table in the pull request: each behaviour broken on purpose, and the test that fails.
- The pipeline is green, and so is the server rehearsal, which starts because `tools/` changes.

**Paths:** `custom_components/cave_heating/` (the new modules `holiday.py` and `datetime.py`, `logic.py`, `schema.py`, `runtime.py`, the entity platforms, `diagnostics.py`, translations, README) with `tests/cave_heating/test_holiday*.py`, `tests/fritz_home/test_holiday.py`, `tools/render_dashboard.py` with `tests/tools/test_holiday_card.py` and `tests/tools/templates/test_holiday_template.py`, `tests/docs/test_holiday_texts.py`. Shared: `custom_components/cave_costs/counters.py` and its test (the two reasons), `tests/cave_heating/test_setup.py` and `test_schema.py` (the reasons and the known keys), `docs/concept.md` (sections 5.1, 5.2, 5.3, 5.11, 6 and 15.7), `docs/dashboard-and-notifications.md`, this file (the package's row and section).
