# WP85 — The neon look of the wall dashboard

**State:** built (#269) on 23 December 2026. The owner approved the design that day. One pull request.

**Depends on:** 70, 72, 74, 76

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a security read of the card and its check. **Why this level:** A second look that may only draw: it lives in the owner's browser and session, so a check has to prove that it calls, switches and loads nothing of its own

**Waits for:** work package 70 (the wall card), and what its branch is built on (72, 74 and 76, which changed the wall card).

**Goal.** A second wall dashboard that shows and switches exactly what the first one does, drawn like the screen of a terminal: dark, red, yellow and cyan, cut corners, a narrow font. The first one does not change.

**Deliverables**

- **The card** `cave-neon-card.js` in `homeassistant/www/`: a subclass of the wall card, which it takes from the page's registry of custom elements.
- **The font** Rajdhani in three weights (Medium, SemiBold, Bold) in a directory `fonts/` beside it, with its licence (SIL Open Font License 1.1, `OFL.txt`).
- **The dashboard** `cave-neon`, title "Neon", with an entry in the sidebar, its file `neon.yaml` generated beside `wall.yaml` (`Look` in `tools/render_dashboard.py`). `init` and the demo write a placeholder; `apply` and the update make it, and the record in `dashboard.json` gets the key `neon`.
- **The documents:** concept sections 4.5 (contract: the address and the file), 4.2, 6 and 10; `docs/dashboard-and-notifications.md` with how a tablet opens it; `ops/README.md`.

**Rules**

- **D1 It draws, it does not act.** What may be switched, the service call, the taps, the dial's knob and the navigation stay the wall card's. The neon card neither names, overrides nor calls them, and `tests/tools/card_check.py` refuses it if it does.
- **D2 One configuration.** `neon.yaml` is `wall.yaml` but for the card's type, the title and the path. A later change of the wall card's content reaches both. With a plan, work package 86 adds the key `tabs` and a second view.
- **D3 Nothing from outside.** The font comes from Home Assistant itself (`/local/cave/fonts/`). If it does not load, the usual font is used and all still works.
- **D4 Calm.** Nothing moves for good: only short changes under half a second, and none for a user who asked his device for less motion. A state is never told by colour alone.
- **D5 The first look stays as it is.** `cave-wall`, its file and its place outside the sidebar do not change. If the wall card has to be split so that the look can take over a part of it, it draws the same as before.

**Acceptance**

- For every golden home the two dashboards differ only as in D2.
- The check refuses a neon card with a service call, a changed list, an own tap, a method with a computed name, an address outside `/local/cave/fonts/` or a second use of `document`, each tried.
- In a real browser, in both languages, at the tablet's size and on a phone: every room, lamp, dial and banner that the wall shows; no word cut off; the same calls for the same taps; a font that fails to load. Pictures of the invented home are in the pull request.
- An update from the release before, a rollback and a restore have the page or its placeholder, never an error, and Home Assistant serves the card and the fonts with the checkout's bytes (`tests/server/cards.sh`).
- `make check`, the pipeline and the server rehearsal are green, and the ARM64 run where it starts.

**Paths:**
- **Own:** `cave-neon-card.js` and `fonts/` in `homeassistant/www/`, the golden files `neon.yaml`.
- **Shared:** `homeassistant/configuration.yaml`, `tools/render_dashboard.py`; in `ops/cave_ops/` `dashboard.py`, `paths.py`, `state.py` and in `commands/` `_update_dashboard.py`, `apply.py`, `init.py`, `demo.py`; `tests/tools/`, `tests/ops/`, `tests/e2e/`, `tests/server/`; the comment in `compose.yaml`; the documents above and this file.

**Open questions for the owner:** none.
