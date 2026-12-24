# WP104 — The TV in its room

**State:** built on 24 December 2026. One pull request. Not yet tried on a real TV.

**Depends on:** 70, 82, 86

**Reads:** 4.5, 6, 23

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for every way in which the one power key can be sent twice, or without a person. **Why this level:** A toggle key: a second press switches the TV off again, and a tap that does nothing must not look as if it worked

**Goal.** The TV stands in its room as the lamps do, on the floor plan and on the room's page, shows whether it is on or off, and is switched there.

**Decisions** (with what was rejected):

- Optional keys `room` in `tv.yaml` and `tv: {at}` on one floor of `plan.yaml`, each enough on its own. Rejected: the plan needing `room`, which would leave out a TV in a room that heating does not know.
- A button of its own, `input_button.cave_tv_on`, with one automation, as for off. Rejected: a tile on the `media_player`, whose dialog has a power key and whose `turn_on` a second tap or a lagging state turns into off.
- The state decides what a tap does. Rejected: one toggle.
- No confirmation, as for lamps.
- "Switch on" also on the start view and the wall, from the same button. The status bar stays.
- A TV that cannot be reached is switched on with its remote: the music of F8 wakes the TV only from `off` too, and nothing here sends Wake-on-LAN (it had no effect on the measured TV).

**Rules:** F16 in concept section 23.2.

**Acceptance**

- Without the two keys every generated file is byte for byte as before (the golden files).
- The validators refuse `room` that is no heated room, `tv` without a `tv.yaml`, on two floors, or with another key.
- A press switches on only a TV that is exactly `off`, once; a second press within 20 seconds, an `off` run and a run of the music are each respected; nothing on `unavailable`.
- Nothing but a card's tap presses `input_button.cave_tv_on`.
- The plan card and the room's page show on, off and unreachable, in both looks and both languages, and call only what section 6 lists.

**Paths:** `tools/tv.py`, `tools/plan.py`, `tools/render_dashboard.py`, `tools/dashboard_texts.py`, `tools/features.py`, `ops/cave_ops/plan.py`, `ops/cave_ops/integrations.py`, `homeassistant/packages/cave_tv.yaml`, `homeassistant/www/cave-plan-card.js`, `homeassistant/www/cave-tv-card.js`, `homeassistant/configuration.yaml` (the cards' hashes), `docs/`, `tests/`.
