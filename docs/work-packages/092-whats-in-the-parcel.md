# WP92 — What is in the parcel

**State:** built (#285). The owner answered on 23 December 2026: the wall's device gets a user of its own, both people of the household may be named, texts in the server's own backups are accepted, "each only their own" is not part of this package. One pull request.

**Depends on:** 72, 84; the page "Parcels"

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for every way by which a word of a message reaches somebody who is not named, and for what a forged message can show. **Why this level:** Few lines, but a stranger's text enters the system for the first time, and it may reach only the people named, never an entity, a log, the TV or the wall

**Waits for:** work packages 72 (merged) and 84 (the way a card asks an action for its data), and for the page "Parcels" (`/cave-heating/parcels`, branch `feature/parcel-overview`), which gets one card more.

**Goal.** The page "Parcels" also says what is in a parcel or who sent it, but only to the people named in `cave/parcels.yaml`, and never on the wall.

**Decided by the owner on 23 December 2026:** the item or the sender is shown to chosen people on their phones, never on the wall display. This changes rules P4 and P9 of concept section 19.3 on purpose. The list, the chip and the start view's card stay as they are for everybody.

**Background, read in the source of Home Assistant 2026.12.2**

- **An entity is no place for it.** Every logged-in user, the wall's too, reads every state with its attributes. So the text is kept in the integration's own store and given out by an action that answers the caller alone, as `cave_heating.month` does.
- **Who calls is set by the server, not by the caller.** A dashboard's call and one through the REST interface carry the user of the login (`ActiveConnection.context`, `HomeAssistantView.context`), an administrator's or not, the wall's own user included. No field of the call can change it.

| Way of the call | `context.user_id` | Answer |
|---|---|---|
| A dashboard, REST | the user who is logged in | by the list |
| A script that somebody starts, or an `intent_script` their request sets off | that person's (`script/services.py` hands the context on) | by the list; the text is then in the script's hands |
| An automation, also one a person set off | none (a new context with a parent only) | refused |
| The phone app's own channel (webhook) | the user of that phone | none: it returns no answers, and an action that only answers refuses it |
| A template | cannot call an action | none |

- **What is kept of a call:** the recorder writes a `call_service` row with the action's name, its data (empty here) and the user, never the answer. So the database knows for 90 days when somebody opened the page, not what it said. The logbook lists such rows only to an administrator who asks for the calls of actions (`logbook/get_action_calls`). The integration has no diagnostics, and gets none.
- **What would hold the answer:** the trace of a script that calls the action (its variables; the last traces are also written to `.storage/trace.saved_traces` at a stop), and debug logging of `homeassistant.components.websocket_api`, which logs every answer it sends. Only an administrator can write a script, read a trace or switch that logging on. It stays off, as the IMAP integration's does (P9).

**Deliverables**

- **The key** `details_for` in `parcels.yaml`, optional: 1 to 10 `person` entities, none twice. Without it nothing of this package exists: no text is taken out of a message or stored, and there is no card.
- **The parser** returns, beside the report, the contents of X3; the ledger keeps them (X5 to X7).
- **The action** `cave_parcels.details`, without fields, `SupportsResponse.ONLY` (X1).
- **The card** `cave-parcels-card.js` with its entry in the cards' allow-list, on the page "Parcels" under the list, only with `details_for` (X2).
- **A repair notice** when a person of `details_for` does not exist or has no login. It names nobody.
- **The documents:** the concept (below), `docs/parcels.md`, `docs/operations.md` (what the backup holds), `docs/dashboard-and-notifications.md`.

**Changes to the concept**

- **Section 19.4 (a contract):** the key `details_for` and the action `cave_parcels.details` with its answer. `sensor.cave_parcels` does not change.
- **Section 19.3:** the rules below as P11, and two rules anew:
  - **P4 Only a fixed vocabulary reaches an entity.** Its text stays, with one exception at its end: "With `details_for`, the item, the shop and two counts of a message are also kept, cleaned and cut (P11). They reach nothing but the store and the answer to a person named there: no entity, event, log, notice or notification, not the TV and not the wall. Links, names of recipients, addresses and numbers of parcels stay out as before."
  - **P9 Private.** Its text stays; the store holds also the contents of P11 while the parcel is in the list, and so do the backups made in that time.
- **Section 10:** the card's row in the table of what each card may call, and who can read the texts all the same (X8).

**Rules**

- **X1 Who gets it.** The action compares `context.user_id` with the logins of the people in `details_for`, read from the `person` entities at every call, so a login that was removed counts no longer at once. Everybody else gets `{"allowed": false}` and nothing more: a call without a user, an administrator who is not named, a home without the key. It is an answer, not an error, because Home Assistant logs a refused call as an error at every visit of the page. The named ones get `{"allowed": true, "parcels": [...]}`, every parcel as in the entity's list, with `item`, `pieces`, `more`, `sender` and `maybe`. The list comes whole, so that no text is matched to a line that has moved meanwhile.
- **X2 The card.** It asks when the page is opened and when `sensor.cave_parcels` changes, keeps the answer in memory only and drops it when the page is left. It lists the parcels that have a text: "Blue Lamp… and 1 more", under it the carrier and the day. For everybody else, and after an error, it takes no room and says nothing. It calls this one action, makes no websocket call of its own and does not navigate. It is never on the wall and neon dashboards, but their chip leads to this page, so **the tablet needs a user of its own**, no administrator, who is not in `details_for`; the guide makes that the first step. Home Assistant does not tell an action which device calls, so nothing else can protect a tablet that is signed in as a named person.
- **X3 What is taken out,** by a pattern per form, after the same cleaning as the rest of the message; what fits no pattern is unknown (P5). `item` is Amazon's, `sender` everybody else's. A carrier's message that names Amazon (P7) gives the sender "Amazon" from the code.

| Carrier | Where | Form |
|---|---|---|
| Amazon | subject, after the status and the colon | a count or none (`pieces`), the item in straight or curly quotes (also „…“), then nothing or "and 1 more item", "and 2 more items" (`more`). From the first quote to the last one, so an apostrophe in the item does no harm. A rest of another form, such as a German one without an example yet, gives the item without `more` |
| DPD | text | between "Versender & Paketnummer:" and the number |
| Hermes | subject, else text | "Paket von" or "Sendung von", up to "ist", "liegt", "wurde", "wird", "dauert" or the end of the subject |
| DHL | subject | between "Ihre" and "Sendung"; "Ihre Sendung" names nobody |
| UPS | text | the present fixtures have a line "From" with a name in two kinds of message. Only the end of the line ends the name, so it is read from the plain text before the lines are joined, and not from HTML |

- **X4 A stranger wrote it.** A sender can be forged (P3), so the text is untrusted wherever it goes. The parser removes every control, format and direction character (Unicode category C), joins white space, leaves at most two combining marks in a row and cuts at 80 characters with "…". A text that is empty then, or holds `://` or `www.`, is dropped. The card writes it through its one escaping function inside `<bdi>`, so that writing from right to left moves nothing around it; no Markdown, no link, no picture. A forged message can therefore show up to 80 harmless characters to the named people. The guide says so.
- **X5 Which message's text wins.** As in P6: the later message's; one without a text keeps the one before, an older one changes nothing.
- **X6 Amazon and the carrier (P7).** A pair's line has Amazon's item with the carrier's status. The pairs are made by order of arrival, and a wrong one did not matter while both lines looked the same; with the item it does. So `maybe` is true when either half could go with another record too, and the card then says "maybe: Blue Lamp…". A carrier's line without a pair says "Amazon".
- **X7 How long.** The store holds a text only while a line of the list shows it. When the line leaves, the text goes at once; the record of 30 days (P8) keeps none. Amazon's half can leave before its carrier's, which waits in a shop: its text stays as long as that line. The cleaning runs at midnight and every hour, also while the mailbox is unreachable, when no message is read. Without `details_for`, or without the file, the next `apply` removes all texts.
- **X8 Who can read it all the same.** Whoever is an administrator (a script, debug logging, a backup downloaded from Home Assistant, a person's login changed or a person's state set through the API), whoever has the mailbox, and whoever can read the server's files. The backups on the server and the second place of `CAVE_BACKUP_COPY_TO` are **not encrypted**, only readable by the server's own users (mode 0600 on the server); the copy outside the home is encrypted with the owner's key. A backup keeps the texts of its day for as long as it is kept itself, by default up to three months on the server and six outside. The same holds for an update's snapshot and for a copy that is set aside because the store could not be read.
- **X9 The store and the update.** The contents are one optional field of a record in `.storage/cave_parcels`; the storage version stays 1. An older release leaves the field out and drops it at its next write, so a rollback works without a step. A field that cannot be read is no text, never a lost list and never a log line with its words. An older release does refuse the key `details_for` (an unknown field), as with every new key; the guide says to take it out before going back by hand. **Messages already read are not read again,** neither after the update nor when the key is added: a parcel gets its text with its next message. Reading them again would need rules of its own for older messages, to gain a few days once.
- **X10 Nowhere else.** The TV's message (F15) and the chips read the entity alone. Nothing of the repository calls the action but the card.

**Two people's messages.** Later a second person may forward messages too. The mailbox does not say whose a parcel is: `imap.fetch` returns sender, subject, date and text, not the recipient, and a name in a greeting or an address is missing in some messages and is not always the buyer's. So this package does not guess: everybody in `details_for` sees every text, presents included. The least that would work later is a folder of the mailbox per person, each with an IMAP entry of its own (Home Assistant allows several entries that differ in the folder), so that the folder says whose it is. That is a package of its own.

**Not chosen:** an entity per person or a hidden attribute (everybody reads it); a condition on the card for certain users (only the browser would hide it); a store of its own left out of the backup (one more file to keep in step, while the mailbox's password is in the same backup).

**Acceptance**

- **Every form** of X3 in each language that has an example, with invented words: each kind of quote, a count in front, "1 more" and "2 more", an apostrophe in the item, a cut item, a sender with a hyphen and a country, no sender, and each with one part broken: unknown, never a wrong piece of text.
- **The call,** through Home Assistant's real websocket and REST interfaces: a named person with and without administrator's rights gets the texts; the wall's user, an unnamed administrator, a call without a user and an automation set off by a named person get `{"allowed": false}`, and nothing is logged. A script started by a named person is answered, as X8 says. A person whose login is removed gets nothing at the next call.
- **The marked word.** Messages of every carrier and form carry one invented word in every free place (subject, item, sender, address, HTML, link). The test runs them through the integration, with a named person's and the wall's call and a restart, and then looks for the word in every state and attribute, every event, the recorder's database, every log line of the integration at debug level, every repair notice and notification, every other action's data and the generated wall, neon and plan dashboards. It is found in the store's field and in the named person's answer, which shows that the search works, and nowhere else.
- **A stranger's text:** markup, a Markdown link, direction marks, a zero byte, 10,000 characters, stacked marks and a web address, in the parser, and in the real frontend as plain text at phone size.
- **Pairs:** one Amazon and one DHL parcel: the item, no `maybe`. Two and two: `maybe`. Amazon's half gone while the carrier's waits in a shop: the item stays.
- **Gone:** after delivery, `forget_after` and a full list the store's file has no text of the parcel, also with the mailbox unreachable since the day before; the same after the key or the file was removed.
- A store of the release before loads whole; one with contents loads in the release before (its `Record.from_dict`); a broken field costs its text alone.
- A home without `details_for`: no card, unchanged golden files, no field in the store, `{"allowed": false}`.
- The cards' allow-list refuses the new card any other action. `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist** (results stay private): the page opened on the wall tablet and with the phone of a person who is not named shows no text; one message per carrier that came through the filter gives its text.

**Risks**

- **The tablet is signed in as a named person.** Then the wall shows everything (X2). Hence question 1 and the checklist.
- **A wrong item** on a line when two Amazon parcels travel at the same time (X6), and one item for an order that comes in two parcels (P6).
- **A carrier changes its wording:** the text is missing; carrier, status and day are read as before.
- **Somebody looks over a shoulder,** or a phone's screen is shown on the TV. Nothing here prevents it.

**Paths**
- **Own:** `cave-parcels-card.js`, new in `homeassistant/www/`, and its tests.
- **Shared:** `parser.py`, `reader.py`, `ledger.py`, `runtime.py`, `schema.py`, `services.py`, `services.yaml`, `const.py`, `__init__.py` and `translations/` in `custom_components/cave_parcels/`, with their tests; `homeassistant/configuration.yaml` (the card's resource); `tests/tools/card_check.py`; `tools/render_dashboard.py`, its table of texts and golden files; `docs/concept.md`, `docs/parcels.md`, `docs/operations.md`, `docs/dashboard-and-notifications.md`, this file.

**Size:** one pull request: about 250 lines in the integration, 120 for the card, and twice as many tests.

**Open questions for the owner**

1. Is the wall tablet signed in with a user of its own? *Recommended: make one before `details_for` is set, without administrator's rights.*
2. Who is named? *Recommended: at first only the person whose messages are forwarded. Before a second person forwards messages, or is named, both agree that each sees the other's parcels, presents included.*
3. Should each see only their own later? *Recommended: decide when a second person forwards; then with a folder per person.*
4. Is it fine that backups on the server hold the texts unencrypted for up to three months? *Recommended: yes, they hold every password already.*
