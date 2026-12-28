# WP118 — What a feature declares

**State:** planned on 28 December 2026. Five pull requests, each of them complete in itself. The table of concept section 5.3 comes with this plan.

**Depends on:** 57, 61, 113; pull request 4 of 119 comes after all of this package

**Reads:** 4.5, 5.2, 5.3, 5.4, 5.5, 5.7, 5.8, 5.9, 5.10, 5.11, 5.12, 5.13, 5.14, 5.15, 5.16, 5.17, 5.18, 5.19, 5.20, 5.21, 6, 11, 15.7

**Implementer:** Opus 5.6, high. **Reviewer:** Opus 5.6, high, who looks for an entity that is lost or named anew at a reload, for something in the download that was left out of it before, for a refusal that no longer reaches the person, and for a record that was made to fit. **Why this level:** No new function, but every switch of the heating and every message of its features goes through what is built here

**Goal.** A feature says itself which entities it has, what the download shows of it and what it sends. A new one is a module and one line in the controller's list. From the second architecture review of 27 December 2026 (finding A5, the rest of F1.1, and step 1 of finding D4).

## Today: what a feature costs

Work package 57 gave the features their hooks. The wiring beside the hooks is still written by hand, in five shared files. Counted for the "Dry air" hint, which only tells and has a switch:

| File | Places | What stands there |
|---|---|---|
| `runtime.py` | 12 | The four imports: of the feature, of its key, of the message's id and of the type; the platform in `HOME_EXTRA_DOMAINS`; the line that makes it; its line in `_features`; the property `dry_air`; the `if` in `wanted_home_extras`; `send_dry_air`; `set_dry_air`; the line in `diagnostics` |
| `switch.py` | 4 | The module's description, the import, the `if` in `add_home`, a class of 40 lines |
| `diagnostics.py` | 3 | The module's description, the list of keys left out, the lines in `redacted` |
| `const.py` | 1 | The key |
| `failing.py` | 1 | Its words for the repair notice |
| **Together** | **21** | In five files; 36 lines of them name the feature |

A feature that only tells and has no switch costs 11: 6 in `runtime.py` (two imports, the line that makes it, its line in the list, a `send_...`, the line in `diagnostics`), 3 in `diagnostics.py`, 1 in `const.py`, 1 in `failing.py`. One whose message id must not stand in the log costs one more, in `_logged`.

Not counted, because each says something that only this feature can say: its module, its block in `schema.py`, its texts, its translations, the documents, and its row on the page "Extras".

Three of these places can be forgotten and nobody notices:

- a key left out of the list in `diagnostics.py`: the download then shows it. The list says what is hidden, so a new key is shown until somebody thinks of it, and no test asks;
- a message id left out of `_logged`: the log then names it;
- a platform left out of `HOME_EXTRA_DOMAINS`: the entity stays in the registry when its block is taken out.

## What a feature declares

All of it stands in the class of the feature. The types are in `features.py`, which still knows nothing of the controller beyond `FeatureHost`.

```python
@dataclass(frozen=True, slots=True, kw_only=True)
class HomeEntity:
    """An entity of the home that a feature brings: unique ID home_<key>, <platform>.cave_<key>."""

    platform: Platform
    key: str  # also its translation key
    # Whether the applied file asks for it. None: while the feature's block is in the file, which
    # only an OptionalFeature has; every other feature has to say it here.
    wanted: Callable[[HeatingConfig], bool] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class HomeSwitch(HomeEntity):
    """A switch, which the feature's three methods below show and turn."""

    platform: Platform = Platform.SWITCH
    unrecorded: frozenset[str] = frozenset()  # attributes that the recorder leaves out
    # Unavailable while the feature does not exist. False: off, as most show it today.
    gone_with_feature: bool = False


class Feature[T]:
    entities: tuple[HomeEntity, ...] = ()

    def is_on(self, key: str, now: datetime) -> bool:
        """What the switch ``key`` shows. For most: the feature exists and its switch is on."""

    def attributes(self, key: str, now: datetime) -> Mapping[str, Any]:
        """What the switch shows beside it; also asked while the feature does not exist."""

    def turn(self, key: str, on: bool, now: datetime) -> None:
        """A person switched the feature's switch ``key``. It may refuse with an error. Most do
        nothing while the feature does not exist."""

    # The keys at the top of its entry that the download shows; every other one is there with
    # **REDACTED** in place of its value. An entry that is no mapping, such as a number, is
    # redacted as a whole. None: nothing of the feature is in the download.
    # There is no default: each class says it.
    shows: frozenset[str] | None

    def reports(self, stored: Mapping[str, Any]) -> Mapping[str, Any]:
        """Its entries in the controller's state, before anything is left out. ``stored`` is what
        the state file gets. By default its own part under its ``key``, None while there is none."""

    def download(self, name: str, entry: Any, config: HeatingConfig) -> Any:
        """The entry ``name`` of ``reports`` as the download has it. By default as ``shows``
        says; None stays None."""

    words: str  # the key of its words in texts.py, for the repair notice
```

The names in this sketch may change in the pull request, what they say may not. (`entity.py` has a class `HomeEntity` already; the declaration then gets another name.)

**What the controller makes of it:**

- **An entity is known by its platform and its key together.** The holiday has a switch and a sensor with one key. Today `home_extras` holds the key alone.
- **The entities.** `wanted_home_extras`, the removal in `update_devices` and what is added after a reload are worked out from the declarations. `switch.py` has one class for every `HomeSwitch`. The two entities that belong to no feature, `sensor.cave_watched_rooms` and `sensor.cave_open_windows`, are declared the same way in the controller. `RETIRED_ENTITIES` stays, a list of what an earlier release had: no declaration can know it.
- **Wanted is asked of the file,** as today, and not of the feature: one that could not be set up keeps its entity and its registry entry. When the question itself fails, nothing is added and nothing removed, because a removed entity is missing from every page and automation until the next good reload.
- **`turn` is not guarded.** A refusal has to reach the person who pressed. After it returns, the controller evaluates once, as every `set_...` does today; after a refusal, or while the feature does not exist, it does not. `turn` is asked in that case too, because the holiday then refuses with `holiday_not_configured`; all others do nothing, as today.
- **What is shown is guarded** for each entity by the guard of work package 113, as today.
- **Attributes that are not recorded** need a class for each switch: Home Assistant collects `_unrecorded_attributes` once, when a class is made. The class is made from the declaration. One class with the attribute set on the object would record them all, and nothing would say so.
- **The list makes the feature.** An entry of `_features` is a class, and the controller makes it with the part of the state file under its `key`. That is why a new feature needs no line of its own for it. Four of today's take something else (the presence and the summer mode the home's part, the book its store and the insights, the radiator check the book), and others are asked by name in a room's decision. These are made before the list, as today, and stand in it as they are.
- **The download.** `TO_REDACT` goes over everything first, as today, and hides "on our way" whether it runs or not. Five features report or leave out something else than their part by its keys, and say so in a method of their own (those with named keys inside a part follow in the next point):
  - The outdoor temperature has two entries, its running day and its present value. The value is a number, and is shown.
  - The pre-heat reports its present figures and not the stored part. With `days_off` in the file it leaves out three more keys, which is why `download` gets the file's configuration. Today it does so while the days off exist. The two differ only when the days off could not be set up: then the download hides these three, which it shows today.
  - The days off report only whose weeks are known, and have no entry at all without their block.
  - The note at leaving has only its switch in the download. Its other keys are not there, not even redacted.
  - The holiday leaves its keys out at any depth.
- **What `shows` protects, and what not.** A new key at the top of a feature's part is redacted until the feature names it. What stands inside a shown key is not covered by that. Where a feature shows a part with named keys inside, its `download` names those as well: the window reminder (`openings`, `detected`), the mould guard and dry air (`rooms`), the pre-heat (`rooms` and the warm-ups in them) and the summer mode (`days`). A feature's keys in the file's `home` and in the rooms (`store_home`, `room_store`) stay under the lists in `diagnostics.py`, which say what is hidden.

**Sending.** One method in the controller takes the place of `send_airing`, `send_hint`, `send_leaving`, `send_guest`, `send_dry_air`, `send_radiator` and `_send_stored`:

```python
def send(
    self,
    message: Message,
    recipients: Sequence[str] = (),
    *,
    stored: bool = True,  # write the state file first, so that nothing is sent twice
    still: Callable[[], bool] | None = None,  # asked after that: whether it is still to go
    later: bool = False,
) -> None: ...
```

It ends in `notify`, once for each recipient, with the fields of today. With `stored=False`, which only the radiator check needs, it calls `notify` directly: no task and no write, as `send_radiator` does. `clear_hint` keeps what it does and is called `clear`; `clear_leaving` goes. A message without a text sends nothing, as today: to take one back is `clear`, never `send`. `Message` and `Button` stay the classes they are, and there is no second one with the script's fields.

**The log names no message.** Today `_logged` holds back the ids that say something of who is at home, a list that can be forgotten. From pull request 2 on no line of the log and no task's name has the id or the kind of a message, for any feature, and `_logged` goes. This is a difference: a line "The notification cave_heating_airing could not be shown" becomes "A notification could not be shown". Package 119 has the same rule and takes what is left of these lines.

## The order

Each is merged by itself and leaves everything working. The record of the first is not edited by the others. (One small pull request between 1 and 2 changed it: what follows a feature's failure is guarded, the download works while a part of it fails, and it leaves out the window reminder's openings, when a window was last open, and the holiday's calendar and title. The openings stay left out in 3 and 4.)

1. **The record.** Tests only, green on today's code. It holds what must not change (below), and a second home with nothing but one room. It also corrects the sentences of the documents named below, and holds the table of section 5.3 to the code. That test is in `tests/docs`, since no other may read a Markdown file, and takes the features from the controller, which `contracts.py` there starts already. A feature's name in the code is not the title of its row ("the dry-air hint", "Dry air"), so the test has a list of the pairs, and fails for a feature without a pair, a pair without a row and a row without a pair. It also fails for a rule in a cell that the concept does not have. **It cannot tell whether a cell is true.** That stays with whoever changes a rule, and with the reviewer.
2. **The interface, with the "Dry air" hint and the airing reminder.** The declarations, the one switch class, `send`, `shows`, the words, and the log without ids; the two features use them, the others stay as they are. The controller asks the declarations first and its lists for the rest, so that both ways work side by side.
3. **The others that only tell:** summer hints, note at leaving, window reminder and guess, guest mode, the question about a new phone, radiator check. After it only `send` is left of the senders, and `send_reminder` and `send_mould`, which stay.
4. **Those that change a target:** pre-heat, mould guard, on our way, days off, holiday. Their switches and refusals move; their numbers, dates, button and sensors keep their classes, and only which of them the file asks for is declared. `HOLIDAY_ENTITIES` goes.
5. **The rest and the count.** Outdoor temperature, summer mode, insights, book, presence and correction say what the download has of them, and the first two declare their sensors, so that `HOME_EXTRA_DOMAINS` goes. The words leave `failing.py`. The README's "Adding a feature" is written anew, the test of the acceptance's point 1 is added, and the record shrinks (below).

**Beside work package 119.** Its pull requests 1 to 3, 5 and 6 do not touch the controller and can run at any time. Its pull request 4 (the heating only) comes after all five of this package. The two meet in `HeatingRuntime.notify`, which takes one recipient and whose signature both leave alone. `send` here decides which message goes, whether it is stored first and whether it is still true, and calls `notify` once for each recipient. From `notify` on it is 119's: it hands each recipient to its module in a task of its own, as today.

## What stays by hand

- **What a room's decision asks.** Rows 4a to 5 read the mould guard, the holiday, on our way and the presence by name (`_mould_floor`, `_holiday_target`). The decision table is one pure function whose order is the rule; a feature that could put a row into it would hide that order. The table in section 5.3 is the help here.
- **The entities of the rooms** (insights, pre-heat, mould risk, airing, radiator), decided so. Each of the five is wanted, added and removed in another way, and the mould risk shares its room's snapshot (V1). All but the insights' are asked of the feature, so they go while it cannot be made (`unmade.txt` of the record), and come back with the next good reload, with the person's names. Rejected: asking the file for them too, since only a mistake in the code gets there. They are looked at again when the next feature brings one.
- **The classes of the numbers, dates, the button and the sensors.** There are few of each and they have little in common. A class for all would be longer than they are.
- **`send_reminder` and `send_mould`.** The first remembers what reached the phone, tells the note at leaving and may go to the TV. The second has no tag on the phone, and its removal is quiet there. In `send` they would need four more arguments that nobody else uses.
- **What a mode or a pre-heat tells through `notify` directly** (summer mode, holiday, pre-heat, insights). These are single calls without a day to store.
- **The notices about the file's helpers,** decided so, in `_sync_issues` (a contact, a calendar, the guest helper that does not exist). Four of twenty features have one, each with other conditions.
- **A property such as `runtime.airing`** stays where another feature reads it (window reminder, airing, summer hints, pre-heat, holiday, mould, guest mode). `dry_air`, `days_off` and `leaving` are looked at one by one.
- **The second net in `diagnostics.py`.** `TO_REDACT` still takes out presence and similar keys at any depth, whatever a feature declares, and what is left out of rooms, thermostats and decisions stays there.
- **The list itself.** Its order is a rule, so each feature is written into it by hand.

## Decisions (with what was rejected)

- **The class declares, the controller asks.** Rejected: features that register themselves when they are made. What a home no longer wants has to be known without the feature, or its entities stay in the registry.
- **Finding the features by themselves** (a decorator, a folder). Rejected: the order is a rule and is read in one place, and `after` is held to it by a test.
- **At the top of a feature's part the download shows what is named; the rest is redacted.** Rejected: the lists of today of what is hidden, with which a forgotten key is public. Rejected too: paths into the nested parts as a declaration, a small language for five features that a method says in plain code. For the keys of today the download stays the same to the letter, but for the pre-heat's three keys while the days off could not be set up (above).
- **`shows` has no default.** Rejected: None as the default, which would mean both "nothing of it is in the download" and "nobody thought of it".
- **No id in the log, for any message.** Rejected: a declaration of the private ones, which is the list that can be forgotten in another place, and which 119 would take out again.
- **Methods of the feature for what a switch shows and does.** Rejected: functions in the declaration. "On our way" needs the time, the days off have two switches, and the refusals of the holiday are rules of some lines.
- **A record of today's home as the proof,** large while this package is built and small afterwards. Rejected: only the tests there are, which look at one feature each; none sees that an attribute is recorded since then or that a registry entry went. Rejected too: keeping all of it, which every later change of the heating would have to write anew.
- **The table stands in the concept,** in section 5.3. Rejected: an appendix here, which nobody reads after the package is built.
- **The window reminder goes on in a holiday,** as today. Section 5.11 says so already; only the guess is added there.
- **The radiator check stays out of the download,** as the README and section 5.8 say. Rejected here: adding it, a wish of its own.
- **The wrong sentences of the documents are corrected in pull request 1.** Rejected: in this plan, which changes no rule and no contract.
- **The declared words stay checked** for both languages by the test there is.
- **Splitting `runtime.py`** (3821 lines). Rejected as an aim. It gets shorter by what goes away; files cut only for their length make a reader jump.
- **Fewer lines as an aim.** Rejected: the places count, and what can be forgotten in them.
- **Declaring the repair notices, the room entities and the rows of the decision,** so that nothing is left by hand. Rejected for now, for the reasons above.
- **The "Extras" page from the declarations.** Rejected: it reads `heating.yaml` in `tools/`, without Home Assistant, and says in words what a feature is for. Its own test already asks for a new feature's row.

## What must not change, and how each step proves it

The record of pull request 1 is a home with every block of `heating.yaml` that a feature has, played for some days: a cold morning, a window left open, a departure, on our way, a holiday with its warm-up, a guest, a day off, a hot day, a damp room, a restart, a reload that takes every block out, one that brings them back, and each switch turned off and on, a refused press included. `every_feature()` of today's tests is not that home: it lacks twelve of the twenty features. The record holds:

| What | How |
|---|---|
| Entity ids, unique ids, translation keys, names in both languages, device, category | Every registry entry of the integration after each reload |
| States and attributes, and which attributes are not recorded | Every state at fixed moments; the recorder's own list for each entity |
| The person's own name for a switch | Set before the reloads, still there when the block stays, and back when a block that was taken out is back: Home Assistant remembers it by the unique id |
| The state file | Its content at fixed moments, and each time it is written |
| The download | The controller's state before anything is left out, and what the person gets |
| The commands to the thermostats | Each with its moment. No new one, none earlier or later |
| The messages | Each call of `script.cave_notify` and `cave_notify_clear` with all its fields and its order |
| The refusals | The words the person reads, the holiday's without its block included |
| The order of evaluation | The order in which the features' hooks are called |

It is kept as files that a person can read, sorted by entity, and is written anew only with an option that the pipeline does not use. Only the order in which entities of one evaluation are written may differ, since a switch can be added at another place than today; the pull request says so if it happens.

**While the package is built** the record has at most 3,000 lines and takes at most 60 seconds. It is kept within that by fewer moments, never by leaving out a line of the table.

**After pull request 5** it keeps only what no other test sees, with one line each: every entity (its ids, translation key, category and which attributes are not recorded) and every key of the download (shown, redacted or absent). The aim is at most 400 lines and 10 seconds. The reviewer looks at it and no test does, since every new feature adds its lines. The played days, the states, the commands, the messages and the state file go: every feature has tests of its own for these, and a later change of a rule would have to write them anew. The lines of a new feature are written by the option, and its pull request shows them.

- **Each pull request** leaves the record's files unchanged. One that has to change them says why, and is then not part of this package.
- **It has to be able to fail.** Pull request 1 shows it with one change for each line of the table, for instance a key shown that was left out, an attribute recorded, an entity not removed, a message without its tag, a command sent twice, the radiator check's message sent through a task.
- **The guard** (work packages 57 and 113): the tests that let every hook and every display fail also go through `turn`'s evaluation, `wanted`, `download` and the attributes, with the probe of `test_features.py`.
- **The safety rules** (window pause, limits of the thermostats, budget of commands, hold after a refusal) are not touched. No pull request changes `logic.py`, `driver.py`, `limits.py` or a feature's rules.
- **An older release** reads the state file as before, since no key changes.

## Where the documents and the code disagree today

Found when the table of section 5.3 was checked against both. None changes what the heating does. All are corrected in pull request 1.

| Where | What it says | What is so | Proposal |
|---|---|---|---|
| Concept 5.2, "A reload that drops" | `holiday` removes "the nine entities of section 5.11" | There are eight since work package 107 took the warm-up's temperature out | "the eight entities" |
| The same sentence | Names the blocks whose entities go with them | Three are missing: `summer_hints` with its switch, `radiator_check` with a sensor and a button for each room, and `damp_in_summer` with the room's airing sensor | Name them |
| README of `cave_heating`, "Diagnostics" | Lists what the download holds and what is left out | The list of what it holds lacks the holiday, the summer hints, the note at leaving, the days off and the "Dry air" hint. The sections of the holiday, the note and the days off say what is left out of theirs; for the summer hints nothing says it | Complete the list, and say it of the summer hints |
| Concept 5.9, P3 | Lists what a pre-heat does not start in, and what ends one that runs | The holiday, its warm-up and on our way do both too. 5.11 and 5.21 say that it waits; P3, where one looks, does not | A half sentence in "It does not start, and one that runs ends, when" |
| Concept 5.11, "The window-open reminder" | A window left open during a holiday is reminded of | True, and so is the guess, which it does not name | Name it |
| Concept 5.10, W19 | Names who does not count a guessed window: insights, pre-heat, "Window left open" | True. It leaves out who does: the book (Y2), the radiator check (5.16), the summer hints (E4, E10), the note (J6) and `sensor.cave_open_windows` | Name them |

## Acceptance

1. **A feature with a switch costs 2 places in the shared files in place of 21, one that only tells 2 in place of 11:** its import and its line in the list, both in `runtime.py`. A test adds a probe feature with a switch, two attributes (one not recorded), a stored part with one key shown and one not, a message and words for the notice, by one line in the list alone. The switch is there, is turned, is removed at the reload that drops it; the download and the notice are right, and the log has no id.
2. The lines of `runtime.py`, `switch.py`, `diagnostics.py`, `const.py` and `failing.py` that name the "Dry air" hint are 2 in place of 36.
3. The record of pull request 1 is unchanged up to and in pull request 5, whose last commit shrinks it to the entities and the download's keys. The reviewer compares its size with the aim.
4. A key at the top of a feature's part that the feature does not name is redacted in the download, and so is one inside the nested parts named above. A feature whose class does not say `shows` fails a test. Each is shown by a key and a class made for the test.
5. Every feature in the list has a row in the table of concept section 5.3, every row a feature, and every rule in a cell is in the concept.
