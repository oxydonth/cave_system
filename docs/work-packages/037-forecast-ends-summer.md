# WP37 — The forecast ends summer early

**State:** built (#89).

**Depends on:** 32

**Implementer:** Opus 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** One rule beside the summer mode's, in `cave_heating`'s pure module and runtime, and a contract key: small, but it switches the whole home's heating, and it must never switch it off

**Goal.** When the forecast says that today and tomorrow will be cold, the heating season begins just after midnight instead of after two measured cold days, and the summer mode's own `off` returns to `auto`; the forecast never begins summer and never sets or ends `unknown` (concept section 5.7, rule S10).

**Background.** Work package 32 built the automatic summer mode on measured days only: the season becomes `heating` after `heating_days` (2) days whose mean is below `heating_below` (14 °C), so a cold front in September leaves the heating off for two cold days. The owner asked on 6 December 2026 to use the forecast for this and agreed to the reasoning in concept section 5.7: the two mistakes cost differently (heating off too early leaves the flat cold; heating on too early costs almost nothing, because the thermostats regulate on the room's temperature), and a forecast two or three days ahead is least reliable in spring and autumn. So the forecast may only end summer. Met.no's entry already fetches the complete forecast with every request (R1), so nothing more is sent.

**Deliverables**

- **Rule S10** in the pure module `summer.py`: a forecast day's mean from the hourly forecast (each value standing for its hour, valid when the hours cover `min_coverage` of the day, as S1), and the judgement: while the season is `summer`, the running day and the next `forecast_days` − 1 days all below `heating_below` make it `heating`, with S5, S6 and S9 as for S3, the warm streak started again, and nothing else.
- **The runtime**: at a judgement of S4 that finds `summer` and leaves it, once per running day, with a `weather` entity as `outdoor_temperature` that has a fresh value and an hourly forecast, and calendar days, the controller asks `weather.get_forecasts` (type `hourly`) with a timeout of 10 seconds and judges the answer; without a usable forecast it does nothing and tells nothing.
- **The configuration**: the key `summer.forecast_days` (2; 0, 1 or 2; 0 uses no forecast), validated by `./cave apply` with its field named; concept sections 5.1 and 5.7 and R1.
- **The notification** `cave_heating_summer_mode` says that the forecast caused the change and gives its days' dated means.
- **Documentation**: the integration's README (the key and the rule), `docs/dashboard-and-notifications.md` (the notification), the demo's `heating.yaml` (why the key does nothing there).

**Acceptance**

- In the pure module: a forecast day's mean and its coverage, the 23- and 25-hour days, hours outside the days and duplicated hours; a cold forecast ends summer; a forecast day at or above `heating_below`, or with too few hours, or missing, ends nothing; `forecast_days` 1 and 0; the forecast never begins summer and never ends `unknown`; summer returns only after `summer_days` new measured warm days; a hand `off` stays (and the heating season is told), a hand `auto` loses its hold, `away` stays; the forecast counts in no streak; what it set is restored after a restart.
- In Home Assistant, with a fake weather entity that answers `weather.get_forecasts`: the change just after local midnight with the thermostats' commands and the notification, asked once a day; a mild forecast changes nothing and the next day's is asked; `forecast_days` 1; a forecast that is off, missing, failing, too short, empty or never answering changes nothing and logs no fault, and the measured days still decide; an unavailable entity, a sensor as the source and days of a minute ask nothing; the day the measured days begin summer the forecast is not asked.
- With the real Met.no integration on the FRITZ! home (work package 18): its 48 hourly steps, read through `weather.get_forecasts`, end the summer mode's `off` just after midnight, every thermostat receiving exactly the command of section 5.5 for `auto`, and Met.no asked no more often than before.
- A breakage table in the pull request: each new behaviour broken on purpose, and the test that fails.
- The pipeline is green.

**Paths:** `custom_components/cave_heating/` (`summer.py`, `runtime.py`, `schema.py`, README), `tests/cave_heating/`, `tests/fritz_home/` (`metno.py`, `test_weather.py`), `sim/demo/heating.yaml` (a comment). Shared: `docs/concept.md` (R1, sections 5.1 and 5.7), `docs/dashboard-and-notifications.md`, this file (the package's row and section).
