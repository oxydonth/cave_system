# WP73 — Messages in the household's language

**State:** built; planned on 22 December 2026; both steps merged (#241 on 22 and #240 on 23 December 2026).

**Depends on:** 55, 71

**Implementer:** Sonnet 5.5, medium. **Reviewer:** Opus 5.5, medium, who reads the German as well. **Why this level:** Many small texts in five integrations, a package of templates and the `cave` command: easy each, but no message may get lost, change in English or be sent again because its language changed, and nothing may go on matching on a text

**Waits for:** nothing; work package 71 (`notify_service`) is merged. It runs beside work package 72, which sends no message; both add to `docs/concept.md`.

**Goal.** Every message the system sends or shows through Home Assistant's notifications is in the language the owner chose, English or German. And the laundry's message goes to every phone named for it, not to the owner's alone.

**Background.** Every notification is in English, by rules W8 and A7 and the texts of section 6, while the entities' names have been in both languages from the start. The owner asked for German on 22 December 2026. The texts are written in five places: the Python of `cave_heating`, `cave_laundry`, `cave_costs`, `cave_cooling` and `cave_garage`; the templates of `homeassistant/packages/cave_notifications.yaml`; and the `cave` command, for the results of an update, a backup and a restore. Home Assistant's own language is no good switch: it names every new entity as well, and its translation files have no place for a notification's text.

**Deliverables**

- **The setting** `input_select.cave_message_language` in the notification package, beside `input_text.cave_notify_service`, with the options `English` and `Deutsch`, English the first time, kept across restarts. It is read when a message is made, so a change needs no restart. Missing, unknown or unavailable means English. No key in any file: a message has to find its language also in a home whose only file is `heating.yaml`. Without the package there is no `script.cave_notify` either, and English is right. The five integrations name `input_select` in `after_dependencies` of their manifests, because the garage door and the laundry make messages during their own set-up, before the setting would exist.
- **The texts as tables.** Each integration gets a `texts.py`: per message a key with one text per language and named placeholders, and one function that takes the key, the language and the values. No sentence of a message stays in the logic. The function falls back to English for a key or a language that is missing, and never raises. The numbers, times and durations are written by the language too: "20.5 °C" and "20,5 °C", "1 h 42 min" and "1 Std. 42 Min.", weekdays and dates. The function that reads the setting is in a small file of its own (`language.py`), the same in each integration and held identical by a test, as `stored.py` is. A value that is itself a piece of a sentence (why the garage door opened, what its contact said, the state of a cooled room's sensor) has keys of its own, so that no German sentence carries an English half.
- **The garage door's problems** are today known by their text: `_raise` skips a problem only when the same sentence is in the list, and the list is stored. They are stored and compared by a key and its values, and the sentence is made when it is shown. A problem that an older release stored as text is kept as it is, still blocks the door as before (section 13's rules do not change) and is cleared the same way; and the stored part still says, to an older release after a rollback, that a problem stands. The costs keep the problems they hold in memory as keys too.
- **A message shown again** after a restart (the window reminder's, the mould guard's, the attention sensors') keeps the text it was sent with.
- **The package's templates** take titles and texts from one table of the same shape in the file. The entries of the `sensor.cave_attention_*` sensors are texts, so they change with the language; an entry is compared by its key, not by its text, so that a change of the language neither sends nor ends a message.
- **The problem sensors' `messages`,** which "Heating problem" quotes, follow the language as well. Their number, order and meaning do not change, and nothing may match on their text: the builder looks for code, templates, dashboards and tests that do and gives them the state or a key instead.
- **The `cave` command** asks Home Assistant for the setting when it sends a message, with the token it sends the message with, and takes English when it gets no answer. `notify` takes the message as a key and its values, nested ones too, and makes the English sentence for the journal and the chosen one for the phone. The journal, the terminal, the exit codes and the record of the last update and check, which `cave status` prints and `cave_update` shows in Home Assistant's update entry, stay English. A technical cause (the text of an exception, the last lines of a command) is quoted as it is after a German sentence.
- **Recipients for the laundry:** an optional key `recipients` in `laundry.yaml`, as `airing_reminder` has it: a list of notify actions, absent or empty the one in `input_text.cave_notify_service`, given it replaces that one. "Done", "stopped", the reminder and the overload go to each of them once, the persistent notification shows once (one id), and "Emptied" on any of the phones empties the machine for all. The validator refuses what is no notify action, and a name twice.
- **The documents:** the setting, the rule and the language of the rules W8, W16, M7, A7 and L4 in the concept (sections 4.5, 5.10, 5.12, 5.14, 6, 13.3, 17.3 and 17.4), `ops/README.md`, the guide `docs/dashboard-and-notifications.md`, `docs/laundry.md`, and a page with every message in both languages, generated from the tables and compared by a test, on which the owner reads the German before the merge.

**Not part of it:** the alerts to `CAVE_ALERT_URL` (`ops/cave_ops/alert.py`), which stay English: they go out when Home Assistant may be down, so they cannot ask it for the setting; the dashboards' words (work packages 68 and 70), the log, the repair issues and the entities' names (they follow Home Assistant's language already), and any change of when a message is sent, of its id, tag, buttons' actions or recipient but for the laundry's.

**In two steps,** each a pull request: first the setting, the integrations, the package and the laundry's recipients; then the `cave` command, which brings the server rehearsal. Between the two, the results of updates and backups are still in English, which the guide says.

**Acceptance**

- With the setting on English, missing, unknown or unavailable, every message is what it was, to the letter: the English texts that the existing tests expect do not change; only where a test reads them from does (`tests/docs/` reads sentences and constants out of the modules).
- With `Deutsch`, every message of every integration and of the package, and with the second step every message that the `cave` command sends through Home Assistant, is German, but for one shown again and a quoted technical cause: a test goes through the tables and through each message a rig can cause, and fails on a sentence that is not from a table.
- Every key has both languages with the same placeholders; a missing key, language or value gives the English text or the text without the value, never an exception and never no message.
- A name of a room, a machine or a lamp appears as the file has it, with braces, percent signs, quotes and umlauts.
- Changing the setting while messages are shown sends nothing, ends nothing and starts no reminder again; the next message is in the new language.
- A standing garage problem, a change of the language, the same cause again and a restart send nothing and add nothing to the list; a problem stored by the release before still blocks the door and can be cleared; the release before reads the new store and still knows that a problem stands.
- A start with `Deutsch` and a standing garage problem shows it in German: the setting is there before the integrations are set up.
- A phone's button still works when the language was changed after the message was sent.
- Two recipients of the laundry get one message each, with the button; none or an empty list goes to the helper's phone; one that fails does not keep the message from the other; "Emptied" pressed twice, on two phones, does no harm.
- An update from a release without the setting shows it as English and sends what it did.
- The pipeline is green, and with the second step the server rehearsal.

**Paths:**
- **Own:** `texts.py` and `language.py` in each of the five integrations and in `ops/cave_ops/`, their tests, the generated page of all messages under `docs/`.
- **Shared:** the modules of the five integrations that make a message, and their manifests; `custom_components/cave_laundry/schema.py`; `homeassistant/packages/cave_notifications.yaml`; `ops/cave_ops/notify.py` and the commands that call it; their tests; `tests/docs/`; `docs/concept.md`, `ops/README.md`, the guides named above, and this file.

**Decided by the owner on 22 December 2026:** the messages in German; the dryer's message on both phones.

**Open questions for the owner:** none; he reads the German texts before the first step is merged.
