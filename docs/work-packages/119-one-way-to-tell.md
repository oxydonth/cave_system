# WP119 — One way to send a message, one rule for a text

**State:** planned on 28 December 2026. Six pull requests, each of them complete in itself.

**Depends on:** 73, 82, 100, 103; 118 before pull request 4

**Reads:** 4.5, 4.6, 5.10, 5.14, 5.15, 5.16, 5.17, 5.18, 5.19, 6, 10.1, 14.3, 15.3, 15.6, 17.3, 17.4, 19.3, 20.3, 21.2, 22.3, 22.4, 22.7, 23.2

**Implementer:** Sonnet 5.6, high. **Reviewer:** Opus 5.6, high, who looks for a message that is lost, comes twice or reads differently than before, for a failure of a message that stops what follows it, and for a text that is escaped twice or not at all. **Why this level:** No new function, but every message of the home goes through it

**Goal.** An integration says what it has to tell, and one small module sends it. A text is cleaned, cut and escaped by a rule with a name. From the second architecture review of 27 December 2026 (findings B4 and E2).

## Today: who sends, and how

Every sender passes `title`, `message` and `notification_id` in the setting's language. "In the UI" is `persistent_notification.create`.

| Sender | More fields of the script | Without the script, or when it fails | Is that guarded? | Time limit, tries | What counts as sent |
|---|---|---|---|---|---|
| `cave_heating`, `runtime.py`, `notify` | `copy: false`, `actions`, `tag`, `notify_service`, `tv`, `later`, `ui_message` | In the UI, with `ui_message` where there is one; a task and a call for each recipient, and each that fails falls back by itself | yes | none, one try | Nobody asks. Where a day is kept, it is stored before the call |
| `cave_laundry`, `runtime.py`, `_send` | `actions`, `later`, `tv` (first recipient only), `notify_service`, and `tag` only with `recipients` | In the UI, once, when no recipient's call worked | yes | none, one try; messages wait for each other (`_phones`), so also for a call that hangs | One recipient's call worked. A care is stored before |
| `cave_bins`, `runtime.py`, `_notify` | `tag`, `tv`, `later` | In the UI | yes | none, one try | Stored before the call |
| `cave_batteries`, `runtime.py`, `_notify` | `tag`, `later` | In the UI | yes | none, one try | Stored before the call |
| `cave_cooling`, `runtime.py`, `_notify` | `actions`, `later` | In the UI | **no** | none, one try | A care is stored before; the others nobody asks |
| `cave_garage`: **paused, keeps its own way** | `copy` | In the UI | not part of this package | none, one try | not part of this package |
| `cave_dwd`, `runtime.py`, `_call`: the warnings, the pollen forecast's morning message (U20, `pollen_runtime.py`) and the action `cave_dwd.test` for both | `tag`, `notify_service`, `tv` (a warning, first recipient only) | **Nothing, only a line in the log** | nothing to guard | 20 seconds a call, one try | The attempt. A severe message is stored as not yet sure until then |
| `cave_costs`, the one request for all readings | `tag`, `actions`, `later` | Tried again, four times in all, then listed in the UI | yes | none, four tries | The script's call worked |
| `cave_costs`, a request for each allocator | not the script: `cave_push.send` or the phone app's action, for the text field | The same | yes | none, four tries | Handed over for certain, perhaps, or certainly not |
| `cave`, `ops/cave_ops/notify.py` | `later`; `notification_id` only for what is tried again | In the UI | yes, it never raises | the client's; two callers try again | The script answered without an error. Shown in the UI because the script is missing counts as well, shown there after an error does not |
| `tools/cameras.py`, generated automations | `actions`, `tag`, `notify_service` | The automation ends with an error | nothing to guard | none, one try | Nobody asks; that a camera is gone or silent (C10, C11) is remembered before the call |
| The package's own automations | `copy`, `actions`, `later` | — | — | none | The entry stays in the sensor. The summary of a group fires the event `cave_notify_copy` itself, without the script |

**Taking a message back.** The heating, the laundry (with `recipients`), the weather warnings, the costs and the camera automations call `script.cave_notify_clear`, which removes it from the phones too. The cooling, and the package for its own entries, dismiss it in the UI only. The batteries, the bins and `cave` take nothing back. Without the script the heating removes the notification in the UI, the weather warnings remove nothing. The dismissal in the UI is not guarded in the laundry and the cooling.

**Behind the script** nothing is written twice: the script shows the notification first and hands the phone's copy to an automation, `cave_push` repeats and collects, `tools/tv.py` shows on the TV.

## Today: how a text is made fit to be shown

"Folded" means that every run of white space becomes one blank. The 12 signs are ``\*_[]<>&`~#|``, the 32 signs are all ASCII punctuation.

| Where | For which text and target | Taken out | Longest, and how it is cut | Escaped |
|---|---|---|---|---|
| `tools/render_dashboard.py`, `markdown_text`, and the macros `cave_name` and `cave_sentence` | The owner's names and the integrations' sentences on the dashboards (Markdown) | Folded | — | the 12 signs |
| `cave_costs/runtime.py`, `markdown_text` | The allocators' names in a notification in the UI (Markdown) | Folded | — | the 12 signs; a test compares it with the one above |
| `cave_costs/runtime.py`, `_reply_shown` | What somebody typed as a reading, repeated in the message that refuses it | — | 40, without a sign | — |
| `cave_heating/guest_devices.py`, `shown_name` | A new phone's name, in a message to a phone (HTML on Android) | Folded; control, format and direction characters; `<`, `>` and an `&` that could begin an entity; a name that holds an address or is only a code is not shown | 40, with "…" | — |
| `cave_heating/guest_devices.py`, `markdown_name` | The same name in the UI | — | — | the 32 signs |
| `cave_dwd/reader.py`, `plain_text` | The weather service's words on "More" (Markdown) | Those characters become a blank, then folded | 500, without a sign | the 32 signs |
| `cave_dwd/messages.py`, `windows_of` | Room names in a warning's message | Folded | 60, without a sign | — |
| `cave_parcels/contents.py`, `clean` | A parcel's item and sender, on the card | Folded; those characters; more than two combining marks in a row; a text with a web address is no text | 80, with "…" | in the card |
| `cave_update/model.py`, `_plain` | The release notes in Home Assistant's update dialog (Markdown) | What does not print becomes a blank, not folded | 120, without a sign | a list of its own, 18 signs |
| `cave_update/model.py`, `_fit` | The finished parts of the text in the update dialog | — | 255 together, a part with "…"; one with less than 20 characters of room is left out | — (its parts are) |
| `tools/render_dashboard.py`, `said` in `tv_template` | The TV's title on the dashboard (Markdown) | Folded | 80, with "…" | the 32 signs |
| `tools/tv.py`, `_cleaned` | A message on the TV (HTML) | Folded; `<`, `>` and `&` | title 40, text 160, after a whole word with "…" | — |
| `homeassistant/www/*.js`, `esc` | Every name and state in the cards (HTML) | — | the TV's title 80 and an appointment's 60, with "…" | five signs of HTML, one line copied into five cards and written in another form in the two neon cards |
| `ops/cave_ops/commands/_update_button.py`, `_note` | A release's subject, for the update dialog | What does not print becomes a blank | 120, without a sign | later, by `cave_update` |
| `cave_notifications.yaml`, `truncate(500)` | The summary of a group of entries, for a phone | — | 500, after a whole word with "..." (Jinja's own) | — |

`_reply_shown` moves to the module. `_fit` and `truncate(500)` are left: the one shares out a dialog's room among its parts, the other is a template of the package.

## What is built

1. **`telling.py`**, the same file in exactly six integrations: heating, laundry, bins, batteries, cooling and weather warnings. A test names these six and holds the copies identical, so a missing copy fails like a changed one. It uses only `language.py`, which all of them have.
   - `Note`: the title, the text, the id, and what differs between the senders: `ui_message`, `actions`, `copy`, `tag`, `tv`, `later`. The names are those of the script's fields.
   - `send(hass, note, recipients=(), *, limit=None)` writes the note in the setting's language and calls the script once for each recipient, or once without a name. `tv` goes with the first call only. `limit` is for each call. A recipient that fails does not keep the message from the others. When no call worked, the note is shown in the UI, with `ui_message` where it has one. It never raises, and it returns one of three words: sent, shown in the UI only, neither.
   - `clear(hass, tag, recipients=(), *, notice=True, limit=None)` takes a message back through the script, and in the UI alone when that is missing or fails. `dismiss(hass, notification_id)` does only the UI. Neither raises.
   - A field that has the script's default is not sent.
   - A log line holds the type of the error and nothing else: no id, no title, no word of the error, which can quote the message.
2. **`shown.py`**, the same file in heating, parcels, weather warnings, update, costs and `ops/cave_ops/`, with these rules and no other. It knows nothing of Home Assistant and is written for Python 3.11.

   | Rule | What it does | For |
   |---|---|---|
   | `one_line` | Folds white space | Every text below |
   | `cleaned` | Folds, so that a line break or a tab becomes a blank; takes out every character of the Unicode category C (control, format, direction, private use, unassigned) and then every combining mark after the second in a row; folds again | Whatever somebody outside wrote |
   | `for_phone` | Takes out `<` and `>`, folds, then takes out an `&` that could begin an entity | A stranger's text in a message to a phone |
   | `cut(text, longest)` | At most `longest` characters, the last one "…" when something is missing, with no blank before it | The same, before it is escaped |
   | `markdown_own` | `one_line`, escapes the 12 signs | The owner's names, where Markdown is read |
   | `markdown_stranger` | Escapes the 32 signs | A stranger's text, where Markdown is read |

   **The order is part of the rule:** `cleaned`, `for_phone`, `cut`, then the escaping. The first folding is needed because a line break and a tab are of category C themselves: taken out at once, they would join two words. The last one is needed because what is taken out can leave two blanks side by side: `Anna < Ben phone` is `Anna Ben phone`, and `x`, U+200B, `y`, U+200B, `z` with blanks between them is `x y z`, as today. Whether a text may be shown at all (an address, a code) is asked by its caller before `cut`.
3. **What stays beside the modules is held to them by tests.** The dashboards' macros, the TV's template and the TV title's template cannot call Python in the running home. One list of difficult texts goes through each of them in a real Home Assistant and through the rule of the same purpose, and the results are compared. The cards' `esc` is the same line in all seven, and a test compares it.
4. **The scripts' fields are the contract.** A test compares the fields that the module can send with the `fields` of `script.cave_notify` and of `script.cave_notify_clear` in the package, both ways. The senders that keep their own way (the garage door, the costs, `tools/cameras.py`, `ops/cave_ops/notify.py`) may use no other field than these. So a new field is one change of the module, one of the package, and a red test until both are made.
5. **The closed lists stay closed.** `test_tv_callers.py` knows the senders by the constant with the script's name, which only the module has in the six integrations then. It looks for the use of the module and for the direct callers that stay: the garage door, the costs, `tools/cameras.py`, `tools/tv.py` and the package. It and `test_later_callers.py` still name every place that may set `tv` or `later`.

## Differences that are mistakes, and are fixed

Each in the pull request that moves its sender, as a commit of its own, with a test that is red before it.

1. **Cooling: what is shown instead of the script's message is not guarded.** An error there ends only its own task and leaves an unhandled exception in the log. The test removes the action `persistent_notification.create` and looks for that exception.
2. **Cooling and laundry: dismissing a notification is not guarded.** The same consequence, and the same test with `persistent_notification.dismiss`.
3. **Laundry: a call that hangs holds back every message after it.** The messages wait for each other without a limit, the one about an overload among them. Each call gets 20 seconds, as in the weather warnings; then the next recipient has its turn, and the note is shown in the UI when no call worked. And the dismissal of a finished run stands outside that queue, so it can overtake the message it is to remove, which then stays: it goes into the queue. Two tests: a script that never answers, with an overload message behind it, and a dismissal while its message is still on the way. The price: a call that is given up ends the script's run, so a copy that would only have been late is lost.
4. **Weather warnings: without the script, or when it fails, nobody is told.** That holds for a warning, for the pollen forecast's morning message (U20) and for the test action. The message is shown in the UI, as every other sender's, and what is over is dismissed there. This changes rule U11, which allows only the two scripts today, and the test `test_without_the_script_nothing_else_is_called`, which holds today's behaviour on purpose; the pull request names both. It stays that a failed call is not repeated (U6) while Home Assistant runs, with one exception, which the review of pull request 3 asked for: a warning of level 3 or 4 that no call brought to a phone, or that was being sent while Home Assistant stopped, stays stored as not yet sure and is sent again after the next start or reload, while it is in force. The message holds no region (U8).
5. **The log quotes the error, and some lines the notification's id.** Only the weather warnings write the type alone; the other five write the error's words, which can repeat the message. All write the type only. One existing test asks for the old words and is changed for it: `test_no_warning_about_a_message_that_fails_names_the_note` in `tests/cave_heating/test_leaving_ha.py` (its last lines). It keeps asking that nothing of the note is in the log. Whatever is left of `_logged` after 118 goes, with its test, because no line holds an id any more.
6. **Texts cut without a sign:** the weather service's words, a long room name in a warning, a release's subject, a long reply to the costs' request. A reader cannot see that something is missing. They end in "…" and are as long as before at most.
7. **The release notes have a list of signs of their own.** They take `cleaned` and `markdown_stranger`. An ordinary subject reads as before.
8. **Characters that do not show** become a blank in one place, vanish in another and stay in a third (the reply to the costs). They vanish, so a soft hyphen in the weather service's words no longer tears a word apart. More than two combining marks in a row are cut in a phone's name too.

## Differences that stay, as arguments or by design

- **The time limit** of 20 seconds a call belongs to the two senders whose messages wait for each other: the weather warnings, where a reload waits too, and the laundry. Rejected: one limit for all, since a call that is given up can lose a late copy, and in the others nothing waits behind it.
- **The costs' one request stays as it is,** beside the module: no message in the UI in its place but four tries, then its own list of the allocators there (K11). An argument of the module for this one caller would be more than it saves. The costs' other messages do not go through the script, because it carries no text field.
- **`tag` with a list of recipients only** in the laundry (section 17.4), and none in the cooling.
- **`copy: false`, `later`, `tv`, `ui_message`:** what a message needs, said by its sender.
- **When something counts as told** stays with each sender: stored before the call, so that nothing comes twice, or after it, so that nothing is lost.
- **The owner's names keep the 12 signs.** The 32 would change every generated dashboard and nothing that is seen.
- **The TV cuts after a whole word,** and what a parcel or a new phone may be called at all (no address, no code) stays with the parcels and the guest mode.

**Decided on 28 December 2026** (with what was rejected):

- The weather warnings fall back to the UI. Rejected: only a line in the log, as today, where a severe warning would reach nobody.
- Nothing is built in the garage door, which is paused. Rejected: moving it along with the cooling.

**Deliberately not done:** a `tag` for the laundry without `recipients` and for the cooling. With one, a new message would replace the one before on the phone, which changes what people see.

**Left as it is:**

- **`cave_garage`:** it keeps its own way of sending, its `language.py` and its `stored.py`. It moves to `telling.py` when it is taken up again.
- The package's script and automations, `cave_push`, the generated camera automations, the cards' own cutting, `_fit` and `truncate(500)` (above).
- The repair notices, which go through Home Assistant's translations, and what a file's validator accepts as a name: that refuses a text and changes none.

**`cave` does not share `telling.py`.** It calls Home Assistant from outside over the network, has to tell an answered error from no answer at all (after which the script may have run), writes the journal first and works when Home Assistant is down. It is tied to the script's fields by the test of point 4. It does share `shown.py`: the module needs only the standard library, a release's subject is its first text there, and the tests for Python 3.11 run it.

## The order

Each is merged by itself and leaves everything working.

1. **The record and the module, batteries and bins.** First commit: a test that sends every kind of message of the six integrations, the pollen forecast's and the test action's among them, through the real package to a stand-in phone, a TV event and the UI, in English and German, with the script there, missing and failing, and with two recipients where a sender has them. It is written against today's code. Then `telling.py`, its own tests, the test of the fields, and the two senders closest to it.
2. **Cooling and laundry,** with mistakes 1 to 3, and a sentence in section 17.4 of the concept: each call of a script is given 20 seconds, then the next message has its turn.
3. **Weather warnings,** alone, because it changes what a person sees: mistake 4, the concept's rule U11 and the test that held it.
4. **Heating,** after all pull requests of work package 118. The methods `notify`, `_clear` and `dismiss` of the controller keep their signatures and call the module. `notify` calls `send` with one recipient, each in a task of its own, as today; so a recipient that fails shows the note in the UI under the same id, whatever happens to the others.
5. **`shown.py`** with parcels, guest mode and weather warnings, mistakes 6 and 8, and the concept's rule U9 and section 6, which names the rules.
6. **Update, `cave`, costs, the cards' line and the comparison with the templates,** with mistakes 6 to 8. It changes `ops/` and `cave_update`, so the server rehearsal runs on it. Its description reports B4 as done for seven of the eight senders, all but the garage door, and E2 as done.

Mistake 5 belongs to each of 1, 2 and 4, for its own senders. 1 comes after finding B7. 5 may run beside 1 and needs none of 1 to 4; 6 needs 5.

## Where it meets other work

- **Work package 118** gives the heating's features one `send` in place of the `send_...` methods. That is the step before: which message, stored first, still true. This package is the step after: from the controller to the script. They meet in `HeatingRuntime.notify`, which takes one recipient and whose signature both leave alone. 118 goes first, all of it; then pull request 4. 118 keeps the heating's `Message` and adds no second class with the script's fields.
- **Finding B7** puts `strict_yaml.py` into batteries, bins, weather warnings and parcels and changes their `schema.py`. This package touches neither. It takes over how B7's test names the copies. B7 is merged before pull request 1.

## What must not change for the person, and how each step proves it

- **The same messages:** title, text, buttons, id, phone, TV, summary, number and order. The record of pull request 1 is not edited afterwards, except for the lines of a mistake named above, and the pull request lists them.
- **The existing tests of a sender's messages are not edited** in the pull request that moves it. Two exceptions are known: the test of the weather warnings without the script (mistake 4) and the one of the heating's log lines (mistake 5).
- **After the merge of 2, 3 and 4** the server rehearsal has to be green on `main`, as always; nothing is switched on or set anew at home.
- **For the texts** the old and the new functions are compared in the pull request over the list of difficult texts and over many generated ones (at least 100,000 from a fixed seed: blanks, line breaks, tabs, `<`, `>`, `&`, `#`, `;`, invisible and direction characters, combining marks, private use). The description shows every kind of difference. Only the mistakes 6 to 8 may differ; a parcel's text differs nowhere.

## Acceptance

1. No integration calls `script.cave_notify`, `script.cave_notify_clear` or `persistent_notification` outside `telling.py`. Three exceptions are named in the test, one file each: the garage door's `runtime.py`, the costs' `runtime.py` with the one request and the lists in the UI, and `cave_push`, which shows what waits again after a restart.
2. With the script missing, raising, or failing for one of two recipients, each of the six integrations tells the message in the UI or to the other recipient, and what follows it is carried out: the next message, the stored state. With the actions of `persistent_notification` gone as well, no exception is left unhandled.
3. A call that hangs holds the next weather warning back for at most 20 seconds a recipient. In the laundry it holds an overload message back for at most 20 seconds a recipient for each message or removal before it, and the dismissal of a run comes after its message.
4. A field added to a script or to the module alone turns a test red, and so do a changed copy and a missing one.
5. The list of difficult texts gives the same through the module and through each template, and the cards' line is one.
6. The record of the messages is the one of today, except for the named mistakes.
