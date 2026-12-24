# WP86 — The floor plan in the neon look

**State:** built (#272) on 23 December 2026. One pull request.

**Depends on:** 85; issue #253

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a security read of the two cards and their check. **Why this level:** A style again, but the two base cards learn two more addresses to go to, and a drawing in few colours must still tell every state

**Waits for:** work package 85 and issue #253, which generates the plan as a dashboard of its own.

**Goal.** The floor plan in the same terminal style, one tap away from the rooms: the neon dashboard gets two tabs, "Rooms" and "Plan".

**Background.** The plan card (`cave-plan-card.js`) draws the floors from its configuration, which `plan_card` in `tools/render_dashboard.py` makes from the applied `plan.yaml`. On a touch screen the wall card covers Home Assistant's header (`_full`), so the header's own tabs cannot be seen there and the cards have to show the tabs themselves. Both cards go only to paths below `/cave-heating` (`_go` and its pattern `PATH`).

**Deliverables**

- **The card** `cave-neon-plan-card.js`, a subclass of the plan card in a file of its own. It uses the font that the neon card registers; every resource is loaded on every dashboard.
- **A second view** in `neon.yaml`, path `plan`, a panel with that card and the configuration of `plan_card`. The first view keeps its path `neon`.
- **The tabs** on both views of the neon dashboard, in the user's language, with the present one marked. The base cards hold their place (D7), the neon cards only style them.
- **The documents:** concept sections 4.5 (the new path), 6 and 10 (where the cards may go); `docs/dashboard-and-notifications.md`.

**Rules**

- **D6 D1 to D4 hold for this card too.** Its closed list stays the plan card's: `homeassistant.toggle` on the plan's lamps and guest-mode switches, nothing else. The check gets a list of what is the plan card's alone (`_may`, `_call`, `_go`, `_listen`, `_more`, `setConfig`, `hass`). `LOOK` becomes a table: look, its base card, the names that are the base's alone. `_full`, `_size` and the listeners stay the base's.
- **D7 A tab is a button with `data-go`,** as the gear on the wall is, so the base cards' own tap handlers and `_go` do the navigation and the neon cards still do not act. Each base card gets an empty place for the tabs and fills it only from an optional key `tabs` (a list of name key and path). `render_dashboard.py` writes that key only into `neon.yaml` and only with a plan. It is the one further difference that D2 allows, and only the two neon card types accept it in `ALLOWED_CARD_OPTIONS`.
- **D8 `PATH` takes two more addresses,** written out: `/cave-neon/neon` and `/cave-neon/plan`, beside everything below `/cave-heating`. The pattern changes in both base cards, and `card_check.py`, which holds it to the letter, with them. It opens nothing new: both are pages of the system that every user may open, and no configuration of the plain dashboards names them.
- **D9 The same screen.** On a touch device the plan covers the header as the rooms do, beside a docked sidebar, and scrolls inside if it is higher than the screen. In a browser with a mouse the header stays. The plan card takes over the wall's `_full` and `_size`, used only where `tabs` is set.
- **D10 No plan, no tab.** Without a `plan.yaml`, or with one of version 1, `neon.yaml` is as work package 85 makes it: no second view, no `tabs` key and so no tab. The note about a missing or old file stays on the plain dashboards.
- **D11 The plan must stay readable.** Rooms are lines and faint fills; the warmth of a room keeps its scale and its number. A lamp that is on, a machine that runs and an entity that cannot be reached differ by more than colour.

**Acceptance**

- The plan's configuration in `neon.yaml` equals the one on the heating dashboard but for the type, `grid_options` and `tabs`, in every golden home with a plan.
- In a real browser on a touch tablet and with a mouse: from "Rooms" to "Plan" and back; no other address is reached, tried with a changed configuration; a tap on a room opens its page; a lamp and the guest mode switch with the plain card's calls; a long press opens the details. A person, a machine in each state, a room without values and an unavailable lamp are shown.
- The checks of D1 fail for this card too when one of its names is used. The plain wall and plan look and act as before (pictures compared). Without `tabs` nothing of the new code runs.
- One, two and six floors, and a phone 360 pixels wide: no word cut off, no scrolling sideways. Pictures of the invented plan are in the pull request.
- A home without a plan has the `neon.yaml` of before, byte for byte.
- `make check`, the pipeline and the server rehearsal are green.

**Paths:**
- **Own:** `cave-neon-plan-card.js` in `homeassistant/www/`.
- **Shared:** the three other cards there (the tabs, `PATH`); `homeassistant/configuration.yaml` (the resource, the hashes); `tools/render_dashboard.py` with its golden files; `tests/tools/card_check.py`, `tests/tools/test_cards.py`, `tests/e2e/`; the documents above and this file. If the wall card would pass `MAX_BYTES` or `MAX_LINES`, the builder shortens it or raises that limit for this card alone, and says so in the pull request.

**Decided in this plan:** the tab is a view of the same dashboard, not a dashboard of its own, so the sidebar gets no further entry and one address stays on the tablet.

**Open question for the owner:** does the tablet go back to "Rooms" by itself after a while? *Default: no, it stays where it was left.* A return needs a timer that navigates, which D1 keeps out of the look.
