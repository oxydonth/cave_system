# WP83 — Official weather warnings

**State:** built (#271). Planned on 22 December 2026 and revised the same day after its review. One pull request.

**Depends on:** 72, 73, 76

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a read of where the region can escape. **Why this level:** Warnings without an identity that are changed, split and extended: one message per event, none missed at night and none twice, and the region they are asked for must stay on the server

**Waits for:** work packages 72 (the pattern of the integration), 73 (the messages' language) and 76 (`sensor.cave_open_windows`).

**Decided on 22 December 2026:** the warnings of the German weather service (DWD) on phone and dashboard, with a hint for this home; no frost warning for a cold room indoors; level 3 and 4 may send at night; slippery roads of level 1 only on the dashboard; no second message when a window is opened later.

**Goal.** Before severe weather one message says what comes, when, and which window to close. The dashboard shows every warning.

**Background.** The source is Home Assistant's own `dwd_weather_warnings` with the municipality's warn cell ID. Every 15 minutes the DWD learns that ID and the home's public IP address. A device tracker instead would send the phone's exact position and is refused (U10). Its source at 2026.12.2 with `dwdwfsapi` 1.2.0, to be checked again by the builder:

- Two sensors, current and advance. Their attributes hold `last_update` and per warning the event code, level, start, end and German texts.
- "Current" holds every firm warning, also tomorrow's; "advance" the advance information on possible severe weather.
- No message ID, no reference to an earlier warning and no mark of a cancellation or a test is passed on.
- By the DWD's profile a cancellation is a message whose end equals its start; whether the service lists them is not known.
- A failed request makes both sensors unavailable. A warning without an end (by the profile only coast, sea and lake ones) makes its sensor fail: it keeps its old state and looks available.
- The region is in the entry's title, the device's name, the entity IDs, the attributes and the integration's diagnostics download.

**Deliverables**

- **The file** `cave/dwd.yaml` in the state directory, a row of the table in `ops/cave_ops/integrations.py`, version 1. Its one key is optional: `recipients`, as the airing reminder's; without it the helper's one phone. Levels and hours are constants.
- **The integration** `cave_dwd`, built as `cave_parcels` is, reading and decision in pure modules. It finds the DWD's sensors through the entity registry.
- **The entity** `sensor.cave_weather_warnings`: the highest level of the firm warnings in force or ahead, 0 for none. Attributes: `warnings` (`kind`, `level`, `advance`, `start`, `end`, `text`), not recorded; `service` (`ok`, `unreachable`, `missing`) and `as_of` (U7).
- **The actions** `cave_dwd.reload` and `cave_dwd.test`, for administrators. `test` (`kind`, `level`, `advance`) sends such a warning's message at once, with the windows as they are, "Test" in the title and an id of its own.
- **The dashboard:** on the start view and as a chip on the wall one line per kind ("Storm, level 3, today 18:00 to 23:00") for advance information, level 2 and above, and level 1 of `ice` and `heat`; under `storm`, `thunderstorm` and `rain` the open windows, live. "More" shows all warnings with the DWD's text and "Source: Deutscher Wetterdienst", as its licence (CC BY 4.0) asks.
- **`script.cave_notify_clear`** gets the optional field `notify_service`, so that a message ends on every recipient's phone.
- **The recorder** leaves out `sensor.dwd_current` and `sensor.dwd_advance` (the guide's names), which change at every poll.
- **A pin for `dwdwfsapi`,** as for the other client libraries, for the tests.
- **The documents:** a new concept section at the end, a contract (also in the contract lists); R1's internet uses; sections 4.2, 4.4, 4.5, 6 and 10; the page of all messages; a guide: the DWD's integration with an invented example ID, names without the place for its entry, device and entities, and never to share its diagnostics download.

**Rules: which warnings count**

- **U1 The kind comes from the event code,** by a table in the code:

  | Kind | Event codes | Message from level |
  |---|---|---|
  | `storm` | 51 to 56 | 2 |
  | `thunderstorm` | 31 to 49, 90 to 96 | 2 |
  | `rain` | 61 to 66 | 2 |
  | `ice` | 84 to 87 | 2 |
  | `frost` | 22, 82 | 2 (severe frost) |
  | `heat` | 247, 248 | 1 |
  | `snow`, `thaw` | 70 to 76; 88, 89 | 3 |
  | `other` | every other code, such as fog and UV | 3 |

- **U2 No warning is** a test code (98, 99), an entry without a readable start or end, one whose end is not after its start, one whose headline begins with "AUFHEBUNG", and a level outside 1 to 4.

**Rules: from a warning to a message**

- **U3 The event.** Only warnings that reach their kind's level in U1 take part. Those of one kind are one event if they overlap or lie at most 6 hours apart, 24 hours for `heat` and `frost`. A stored event (U6) takes part in this with its times. Per event the system knows the level it has sent: none, advance, or 1 to 4, in this order.
- **U4 What is due.** Of an event's warnings that have not ended, those above the sent level are new. The message gives the highest level among them, their earliest start and their latest end; if the highest level begins later than the rest, also from when. It is due 6 hours before that earliest start, or at once if that has passed: a day ahead a hint about windows is worth nothing. Advance information counts as the level "advance", is due at once, and is new only while nothing was sent for the event. So an update, a split or a lower level sends nothing.
- **U5 The night** is from 22:00 to 07:00. From 21:00 on, every firm warning that falls due before 07:00 is sent. In the night U4 looks at warnings of level 3 and 4 only, and sends them when they fall due. Everything else, and all advance information, waits until 07:00 and is sent if it has not ended.
- **U6 The end and the store.** When a message is sent, the event is stored: kind, sent level, start and last known end. Each good read brings the end up to date. When it has passed, or two good reads in a row hold no warning of the event, the message is removed from phone and interface, without a new one. The stored event stays until the hours of U3 have passed after its last known end, also after a cancellation. It is written before the message is sent, so a stop between the two never repeats it. A kind has one id and tag, so a newer message replaces the older.
- **U7 Without the service.** A good read is one that brings a newer `last_update` from both sensors; `as_of` is the older of the two.
  - Until the next good read the known warnings are shown, sent and ended by the system's own clock.
  - After 3 hours the state is unknown, unless a known firm warning still holds, and the dashboard says since when nothing is known, never "no warnings". No message says so.
  - After a restart nothing is judged before Home Assistant has finished starting and a good read came. Until then the state is unknown, and only the ends of sent messages are acted on, from the store.

**Example,** a storm; the tests replay it:

| When | The DWD says | What happens |
|---|---|---|
| Monday 10:00 | Advance: Tuesday 12:00 to 23:00 | Sent at once |
| Tuesday 05:30 | Level 1 from 08:00 to 14:00, level 2 from 14:00 to 20:00 | Level 1 takes no part. Level 2 is due at 08:00 |
| 08:00 | | Sent: level 2, 14:00 to 20:00, with the open windows |
| 10:00 | Level 2 now from 13:00 to 23:00 | Only the dashboard changes |
| 16:00 | Also level 3, Wednesday 04:00 to 06:00 | 5 hours after the first: the same event. Due at 22:00 |
| 21:00 | | Sent: level 3, 04:00 to 06:00 |
| Wednesday 02:10 | Level 4 instead of 3 | Sent at once |
| 06:00 | Nothing more | The message is removed; the event is kept until 12:00 |
| 09:00 | Level 2 from 10:00 to 12:00 | Same event, lower level: only the dashboard |

**Rules: what is said**

- **U8 The message,** from the tables of work package 73 in both languages: kind, level in words, times in local time, and one hint. "Storm, severe weather, today 18:00 to 23:00. Close the window in Room A. A window in Room B may be open."
  - For `storm`, `thunderstorm` and `rain` the hint names the windows open when it is sent: "close" for a contact, "may be open" for a detection or a guess. With none it says that no open window is known, never that all are closed; without the entity, to check them.
  - The others have a fixed hint, such as shut windows and blinds by day for `heat`.
  - The first call of a firm warning's message of level 3 or 4 sets `tv: true` (rule F14 of work package 82); level 2 and below and advance information do not. `cave_dwd.test` does the same.
  - It holds no text of the DWD and no place, because it passes the phone makers' push services and lies on a locked screen. It is sent, home or away, without saying which.
- **U9 The DWD's text** is shown on "More" only, in German and marked as such: folded to one line, cut at 500 characters, and escaped so that no Markdown, HTML, link or template in it works.
- **U10 A wrong set-up** is a repair issue that names no region: no DWD entry or more than one, one with a device tracker or a name instead of an ID, a disabled sensor. `service` is then `missing` and nothing is read. Sensors under other names than the guide's are read, but raise one too.
- **U11 It only tells.** It calls `script.cave_notify` and `script.cave_notify_clear` and nothing else, and nothing that switches reads it.
- **U12 The region stays on the server,** in Home Assistant's own entry. Except for what the DWD's text itself says in `text`, it is in no file, store, log line, message, repair issue, attribute or diagnostics of `cave_dwd`, and in no output of `cave`.

**Limits, stated in the guide.** A warning arrives up to 15 minutes late, and the phone's silent mode still holds: this does not replace a warning app. Advance information sends nothing once a firm message of the event was sent, even if it is of a higher level.

**Acceptance.** All with invented warnings and an invented region; no test, demo or rehearsal contacts the DWD.

- Through the real integration, with answers in the service's format: every code of U1, an unknown one, and every level, firm and in advance, give the right line and message or none. A test code, a cancellation and an "AUFHEBUNG" that lies ahead give none, and the good warning beside each is shown.
- On the pure reader: an unreadable start or end and a level outside 1 to 4. Through the real integration, a missing end leads to U7, not to old data that looks fresh.
- The example, step by step. Besides: levels 3, 2, 3 give one message, 2, 3, 4 three; a split into two and back and a cancellation issued again none; five hot days one; two storms 7 hours apart two; at 23:30 a new level 2 for 01:00 waits and is dropped if it ended before 07:00; at 02:00 a new level 3 for 20:00 is sent at 14:00. The days of the clock change are right.
- The call has `tv: true` for a firm level 3 and 4, once with two phones, and not for level 2, for heat of level 1 or for advance information.
- Each case of U8's windows gives its sentence in both languages. A window opened after the message sends nothing and appears on the dashboard.
- A text of 10,000 characters with Markdown, HTML, a link and Jinja is cut and plain in the real browser.
- The service away for an hour, a day and during a warning: no message about it, never a false 0, nothing sent twice on its return. After a restart without it a sent message still ends on time.
- Each case of U10 gives its repair issue until corrected. A restart, a reload and a stop after storing repeat nothing. The end clears both of two phones, also when one fails.
- `cave_dwd.test` works for every kind and changes neither store nor entity. Any call but U11's two fails a test.
- A search for the region, planted in the DWD's entry, names and attributes but in no text, finds it in no place of U12, logs at debug level.
- A home without `dwd.yaml` has no entity, no chip and unchanged golden files, also with the DWD's integration set up.
- The pipeline, the server rehearsal and the ARM64 run are green.

**The owner's checklist** (results stay private): the set-up by the guide; `cave_dwd.test` with a window open; the first real warning compared with the DWD's page; whether a heat warning arrives in the first hot spell; after a year, the number of messages for thunderstorms and gusts of level 2.

**Paths:**
- **Own:** `cave_dwd` below `custom_components/`, its tests, the module `dwd` in `ops/cave_ops/`, a guide under `docs/`.
- **Shared:** `integrations.py`, `paths.py`, `state.py` and `versioncheck.py` in `ops/cave_ops/`; `compose.yaml`; `pyproject.toml`, `uv.lock`, `.github/dependabot.yml`; `homeassistant/configuration.yaml`; `homeassistant/packages/cave_notifications.yaml`; the copies of `stored.py`, `texts.py` and `language.py` with their tests; `tools/render_dashboard.py` with its golden files; the wall card; `tests/docs/`; `CLAUDE.md`, the concept, the page of all messages, `docs/dashboard-and-notifications.md`, `docs/operations.md` and this file.
- From step 1 of work package 79 on, new dashboard texts go into its table.
