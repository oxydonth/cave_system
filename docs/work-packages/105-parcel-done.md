# WP105 — "Got it": take a parcel off the list

**State:** built on 25 December 2026. One pull request.

**Depends on:** 72, 92

**Reads:** 19, 10

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a way to take a parcel off without being named, for a way a number gets out, and for a way a parcel still on its way disappears. **Why this level:** The first thing a card of the parcels changes; a wrong one hides a parcel for 30 days

**Goal.** A person of `details_for` can tick off a parcel on the page "Parcels". Carriers do not always send a last message (a parcel collected from a shop, an order whose delivery is never written), so such a parcel stayed for up to ten days.

**Decided by the owner on 25 December 2026:** the button is approved.

**Rules** (rule P12 of concept section 19.3; the contract is in 19.4)

1. **Who.** The action `cave_parcels.done` with one required field `parcel` (16 characters, `0-9a-f`) is allowed only for the login of a person of `details_for`, decided from the call's user as `details` does it. Anybody else is refused with an error that says nothing about parcels, before a well-formed id is looked at (a malformed one is refused for everybody by its form). A home without `details_for` has no button and nobody can use the action.
2. **The id.** `cave_parcels.details` gives each parcel an `id`: the first 16 hexadecimal characters of an HMAC-SHA256 over the carrier and number of the line's record, with a random key made at each start of the integration and kept in memory only. The number never leaves the integration. `sensor.cave_parcels` does not change. An unknown or outdated id changes nothing and answers with a translated error.
3. **What happens.** The parcel counts as delivered and leaves the list at once; for a pair of Amazon and a carrier (P7) both records do. They are kept for 30 days as any parcel that left (P8), so a late or repeated message does not bring it back. Neither is paired again, so that a tick hides no other parcel. What P11 kept of its contents is dropped as for any parcel that leaves.
4. **Stored.** It is written before the action returns and survives a restart. It is one change of the records between two waits, so it cannot fall into the middle of a step. Marking twice answers with the error of rule 2.
5. **The card** lists every parcel of the answer, one without a text with the carrier as its heading. A line says the day, the time window and "out for delivery" as the list above does, so that two parcels of one carrier can be told apart. Each line not yet delivered has a button "Got it" / "Hab ich". The first tap changes it to "Really? Tap again" / "Wirklich? Noch mal tippen" for 5 seconds, the second calls the action once; a double tap (within 0.4 seconds) and a held key count as one tap. A failure shows a short sentence and the button again. It is a real button, at least 44 px, named for screen readers by the action and the parcel, and keeps the focus. Everybody else still sees nothing.
6. **The card check** allows the parcels' card one more written form for the call, and the taking of a tap as one written form (the buttons' listeners, the timer of 5 seconds, the second tap), and nothing else of the kind.

**Stated limits**

- An Amazon order sent in two parcels is one entry: ticking it hides the second as well.
- A wrong pair (the card says "maybe") takes Amazon's record of the other parcel along; that parcel's carrier line stays.
- A record that did not exist when the line was ticked (a carrier's first message about a parcel only Amazon had announced, or the other way round) shows as a new line.
- A ticked parcel cannot be brought back from the dashboard.

**Acceptance**

- The action with a named user (with and without administrator's rights), an unnamed one, no user, an automation and a home without `details_for`; an unknown, outdated, used and malformed id.
- A pair, a later and a repeated message, a restart, a call during a mailbox read; no number in a log, event, state, answer or error.
- The card in the browser: both languages, two taps, a tap that expires, a refusal, the keyboard, phone size.
- A home without `details_for` and one without `parcels.yaml` show what they showed before.

**Paths:** `custom_components/cave_parcels`, `homeassistant/www/cave-parcels-card.js`, their tests; shared: `homeassistant/configuration.yaml` (the card's hash), `tests/tools/card_check.py` and `test_cards.py`, `docs/concept.md`, `docs/parcels.md`, `docs/dashboard-and-notifications.md`, this file.
