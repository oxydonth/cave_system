# WP109 — On our way

**State:** built on 26 December 2026. One pull request. Not yet seen on real thermostats, and not yet pressed over a real VPN.

**Depends on:** 42, 68, 103, 107

**Reads:** 5.1, 5.2, 5.3, 5.4, 5.5, 5.9, 5.11, 5.12, 5.13, 5.14, 5.18, 5.19, 6, 18.3, 20.3, 23.2

**Implementer:** Opus 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for an empty home that stays heated, a press that does nothing or ends a holiday before anybody arrives, a room above its comfort temperature, a press that surprises in one of the phases (planned holiday, holiday, warm-up, away, guest mode, somebody home), and anything that changes in a home that never presses it. **Why this level:** It heats an empty home at one tap from afar

**Goal.** One tap on the phone, wherever the household is, warms the rooms because they are coming home, for instance earlier than planned.
Until now that took several taps, and each had a catch: "Back home" does nothing while the phones are away, ending the holiday leaves the rooms at the away temperature until somebody is there, and an earlier end of the holiday has to be reckoned back by hand.

**Asked for by the owner on 26 December 2026.** His word was "one button"; how it looks and behaves was left to the plan.

**Decisions** (with what was rejected):

- **A switch, `switch.cave_on_our_way`,** which the dashboard shows as a button. On is the press, off takes it back, and its state says which of the two holds. Rejected: `button.cave_on_our_way`, which has no state, so that a second entity would have to say that it was pressed; and a second button for taking it back, which the same tap would then hit twice when the VPN is slow. Switching on what is on changes nothing.
- **The warm-up of a holiday's return is used, not a second mechanism:** row 4c of section 5.3, each room at its own comfort temperature, the preset `comfort`, the reason `warmup`. The sensor correction, the pre-heat's learning, the mould protection, the windows, the costs and a room with `follows_away: false` therefore behave as in it. Rejected: a boost or an override in every room, which would replace what was set by hand and end room by room; and a warm-up written into the holiday, which a home without `holiday` does not have.
- **Nothing says that somebody is home.** The home mode, `binary_sensor.cave_home_occupied` and `sensor.cave_holiday` stay as they are, so that the lamps, the camera, the cooling, the TV, the notes and the reminders go on as in an empty home. Rejected: guest mode, or `auto` with a pretended presence, which would switch the lamps and stop the camera.
- **It ends at the first arrival:** an entity of `presence` itself says home, after none did. Then a holiday that was in effect at the press ends as by the end button (H5), the home mode `away` becomes `auto` as by "Back home", and the schedule rules. Rejected: the reading that counts a lost tracker as home, which would end a holiday in an empty home when the router restarts; and to leave `away` as it is, which would set the rooms back with the household at home.
- **Whoever is home already when it is pressed is no arrival.** With the home mode `away` or a holiday in effect and a phone at home (somebody waters the plants, or a telephone was left there), the rooms warm up all the same, and the holiday goes on. Rejected: to end at once, which would end the holiday for good and set the rooms back as soon as that phone leaves; and to refuse, which leaves somebody on the way in the cold.
- **Six hours at most.** Then, with nobody home, everything is as before: away, or the holiday with its planned end and warm-up. With somebody home it ends as an arrival, so that nobody is left in a cold flat. Six hours is what `override_max` allows a change made by hand, longer than most journeys that are begun with a tap, and close to the seven hours a cooled flat gets before a return (H3). On a longer journey it is pressed again, or later. Not configurable: nobody has asked for another number, and one that is too long is the way to heat an empty home for days. Rejected: until somebody comes, however long.
- **A holiday that begins after the press is not ended by the arrival.** Whoever is out on the afternoon the holiday begins comes home to fetch the bags; the holiday goes on (H2). Rejected: to end whatever holiday is in effect at the arrival.
- **Taken back** by switching it off, by "Leaving now" or the home mode `off` in any way, and when guest mode goes on, since the home is not set back any more. "Back home" and the holiday's end button do not take it back: the rooms would fall to the away temperature under somebody who is on the way.
- **Refused where it would do nothing,** with a sentence that says why: the heating is off (home mode `off`), guest mode is on, or the home is not set back. In the away delay, with the phones gone, it is accepted.
- **Only with `presence`,** and with at least one room that follows away. Without `presence` nobody can be seen arriving, so after six hours a home with people in it would be set back again; there "Back home" and "End holiday" do the same from afar, without an end. Rejected: a home that knows only the home mode `away`.
- **No message.** Whoever pressed sees on the dashboard until when it lasts. The one moment worth a message is the end without an arrival, and there it would tell a locked phone that nobody has come home. H7's "The warm-up has begun." is sent when the holiday's own warm-up begins meanwhile, as ever.
- **One tap without a question on the dashboard.** "Leaving now" asks because what it does lasts until it is taken back; this ends by itself and is taken back at the same place.
- **The state file keeps it** under a key of its own, only while it runs. A release before this one ignores the key and sets the rooms back; one that is read here without the key has nothing running.

- **A step of the server's clock evaluates the rooms at once while it runs** (`clock_watch.py`). Home Assistant's timers wait for a moment of the wall clock, so after a clock that was days ahead the timer of the end would come days later, in a home where nothing else happens. Rejected: to evaluate at every step in every home, which would change a home that never presses it.

**Open until it is seen on the real FRITZ!Box:** whether a phone connected through its VPN counts as home there. If it does, the button is hidden by presence while the VPN is on; `docs/hardware-acceptance.md`, point 4.1, asks for it.

**Acceptance**

- Away by presence, with the home mode `away` and in a holiday whose end is days off, a press brings every room that follows away to its own comfort temperature at once, and none is sent more (the sensor correction aside).
- An arrival ends it: the holiday of the press is over, `away` is `auto`, the rooms follow their schedule. Without an arrival everything is as before after six hours, and the holiday's own warm-up begins when it would have.
- It is taken back by its switch, by "Leaving now", by the home mode `off` and by guest mode.
- A lost tracker ends no holiday; a holiday that begins after the press goes on after the arrival.
- A restart keeps it and its end. No jump of the clock, forward or back, makes it last longer than six hours from then. An unreadable part of the state file is as nothing pressed.
- A window, a room or the home that is off, `follows_away: false`, `guest_mode: false`, a boost, an override and the mould protection rule as in the holiday's warm-up.
- While it runs, the occupancy sensor, the home mode and the holiday's sensor do not change, and no message comes.
- The diagnostics do not say whether it runs. A home without `presence` has no such entity, and a home that never presses it has the same state file and commands as before.

**Paths:** `custom_components/cave_heating/` (`on_our_way.py`, `builtin_features.py`, `runtime.py`, `clock_watch.py`, `switch.py`, `diagnostics.py`, `const.py`, `icons.json`, `translations/`, `README.md`), `tools/render_dashboard.py`, `tools/dashboard_texts.py` and the rendered dashboards, their tests; shared: `docs/concept.md`, `docs/phone-and-remote.md`, `docs/dashboard-and-notifications.md`, `docs/messages.md`, `docs/hardware-acceptance.md`, this file.
