# WP101 — The home is silent

**State:** built (#303) on 24 December 2026. One pull request. Not yet proven against the real service: the test and the 80 minutes are the owner's.

**Depends on:** 11

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a moment in which no alarm is pending, for a false alarm, for a second alarm that makes no sound, and for a way in which the alarm is off and nobody is told. **Why this level:** A message kept waiting at an outside service: a mistake gives a false alarm at night or, worse, an alarm that is off and nobody knows

**Is it worth it?** Yes, where a long power or internet cut matters while nobody notices it: a frozen flat, a fridge, a pump. It is small, costs nothing and needs no device. It is not worth it for whoever would only learn an hour later what they can do nothing about. The price is not money: an outside service hears from the home every 15 minutes, where today it hears only when something is wrong (see "Security and privacy").

**Waits for:** work package 11 (the alerts and `cave watch`), merged. It is independent of work package 99 (the plug) and goes with or without it.

**Goal.** The phone says that the server has not reported, 60 to 75 minutes after the power or the internet went. When it reports again, one message says how long it was silent.

**Does ntfy do it? Yes.** Read in the server's code at v2.39.0 (22 December 2026), the Android app's (1.26.0) and the iPhone app's (1.10.0, both not released yet), and in [ntfy's documentation](https://docs.ntfy.sh/publish/#updating-scheduled-notifications), on 24 December 2026. No message was sent to ntfy.sh.

| Question | Answer | Where |
|---|---|---|
| Replace a scheduled message | Yes, by publishing again with the same sequence ID (header `X-Sequence-ID`), without an account. The documentation calls it a dead man's switch and shows it with ntfy.sh. | ntfy's `publish.md` |
| Is the old one really gone | Yes: `handlePublishInternal` deletes the undelivered rows with this topic and sequence ID, then stores the new one. | `server/server.go`, `message/cache.go` |
| Since when | Server v2.16.0 (19 January 2026); v2.15.0 lacks the code. ntfy.sh does not tell its version, but its status page says that v2.21.0 was installed there in March 2026. An older server ignores the header and would deliver **every** message. | tags of the repository, [status page](https://ntfy.statuspage.io) |
| Delay | 10 seconds to 3 days; an own server can set less. A duration counts on ntfy's clock, not on ours. | `server/config.go`, `util/time.go` |
| Daily limit | 250 messages a day on ntfy.sh for each public address (IPv6: each /64, by default). Every replacement counts, a refused one does not. **So not at each run of `cave watch`: that would be 288.** Homes that share an IPv4 address through their provider share the 250. | `publish.md` "Limitations", `limit/service.go`, `server/visitor.go` |
| Cancel | `DELETE /<topic>/<sequence id>`. It also sends an event to the phones; a replacement sends nothing until it is due. | `handleActionMessage` |
| Two replacements within a second | **Can leave both.** ntfy.sh writes new messages in batches, up to 1 second late, but deletes at once. The next replacement removes both. | `config.md` "Message cache", `Cache.AddMessage` |
| A replacement fails half way | The old one is deleted and the new one not stored: no alarm is pending until the next replacement. Since ntfy.sh stores late, its answer can say success all the same; the next report, 15 minutes later, repairs it. Never two messages, never a false one. | `handlePublishInternal`, `Cache.AddMessage` |
| ntfy restarts | Scheduled messages are in its database and survive. What came due meanwhile goes out about 10 seconds after the start, **so an outage of ntfy longer than an hour is a false alarm.** | `runDelayedSender`, `MessagesDue` |
| Who can read or cancel it | Whoever knows the topic: `scheduled=1` lists what is pending. | `subscribe/api.md` |
| Android | Shows the message when it is due. Same sequence ID as a notification that is still showing: replaced **without a sound** (`setOnlyAlertOnce`). | `NotificationService.kt` |
| iPhone | Shows it when it is due and replaces an older one of the same ID; it ignores the event of a cancellation. | `firebase/message.go`, the app's `NotificationService.swift` |

How often is ntfy.sh away for more than an hour? Its status page lists no such outage for 2026. A [third-party tracker](https://statusgator.com/services/ntfy) lists 35 minutes in August, maintenance of about 2 hours in March, and a "major incident" of nearly nine days from 25 February without a cause, which ntfy's page does not have. So expect a false alarm now and then; once or twice a year is a guess.

**The alternatives**

| | Reliability | What it learns | Account, cost | Effort |
|---|---|---|---|---|
| **ntfy, a postponed message** (recommended) | Good; its own long outage is a false alarm | Public address and time every 15 minutes, so when the home is offline; no name | None, free | One small module |
| [healthchecks.io](https://healthchecks.io/docs/) | Good, made for this; by its code (v5.1) its own long outage is a false alarm too | The same, with an e-mail address; it keeps the last 100 pings | Account; free up to 20 checks | About the same, and one more service, since its message comes through ntfy or mail anyway |
| A scheduled workflow on GitHub | Poor: [runs may be late or dropped](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows), and end after 60 quiet days | **In a public repository everybody would see when the home is offline.** That rules it out; a private one needs a token with write access on the server | Account, free | More |
| A second device elsewhere | As good as that home's own power and internet | Nothing leaves the two homes | A device and its power | Most, and one more machine to look after |

healthchecks.io is the way out if ntfy ever drops the feature: only the module that sends would change.

**Background, read in the code**

- `cave-watch.timer` runs `cave watch` every five minutes as the service user, on the clock's marks and without catching up. `run` in `ops/cave_ops/commands/watch.py` returns at once without `CAVE_ALERT_URL`, and skips its work while another command holds the lock.
- `ops/cave_ops/alert.py` sends with `urllib`, for at most 10 seconds, through no proxy and after no redirect, and never prints the URL. It throws the answer away; this package needs it.
- `CAVE_ALERT_URL` is meant for an ntfy server on the home network (`docs/operations.md`). **Such a server falls silent with the home,** so the alarm needs an address of its own.
- `Memory` is written whole into `watch.json`: a new field would change that file in every home.
- `cave down` stops the containers. The server and its timers run on.
- The operating system may restart the server at 05:00 (`scripts/provision-host.sh`); that takes minutes.

**Decided, with what was rejected**

- **Postponed every 15 minutes, by 75 minutes.** 96 messages a day, which leaves 154 of the 250. *Rejected: every 30 minutes by 90 (the message comes after 60 to 90 minutes); every 5 minutes (over the limit).*
- **An own variable.** *Rejected: a yes or no beside `CAVE_ALERT_URL`, which is often in the home.*
- **An own small file,** `silence.json` beside `watch.json`. *Rejected: fields in `Memory`.*
- **In `cave watch`, by its timer. No unit changes, so nobody has to run the provisioning again.** *Rejected: a timer of its own.* It also covers what nobody tells today: a `cave watch` that no longer runs.
- **No command to cancel, and `DELETE` is never used.** Whoever switches the alarm off gets one last message, which is true. *Rejected: cancelling at `cave down` (the server still reports) or at shutdown (a server that does not come back would stay silent).*

**Rules**

- **HS1 Off without the variable.** `CAVE_SILENCE_URL` empty or missing: no request, no file, no line in `cave watch` or `cave status`. If `silence.json` is there from before, it is removed. The alarm does not need `CAVE_ALERT_URL`.
- **HS2 First in the run.** The report comes before `CAVE_ALERT_URL` and the lock are looked at, so an update, a backup or a restore does not hold it back. At most two sends of 10 seconds in a run; if the first fails, there is no second, so the run stays within its unit's 4 minutes. Of a name with several addresses, the first of each family (IPv6, IPv4) is tried, in the order the system lists them, and then the others, each for at most 3 seconds until the connection stands, TLS included, and the last one for what is left of the 10 seconds: today's way (`socket.create_connection`) tries every address in turn with the full time, so one dead IPv6 path would use up the 10 seconds before IPv4. Whatever goes wrong is said and changes neither the rest of the run nor its exit status.
- **HS3 When.** A report is due when the last successful one is 15 minutes old (with the watch's `TOLERANCE`), when there is none, when it was the probe (HS7), or when its time is ahead of the clock. After a failure the next run tries again. After any failure once the request had been sent, when the report may have arrived, it waits 10 minutes (a failure to connect, and an answer that refuses the report with a status 4xx, stay at the next run): such tries count at ntfy, and one every five minutes would exceed the 250. So there are at least five tries before the alarm goes out.
- **HS4 One report** is a POST with the alarm's title and text, `Delay: 75m`, `Priority: high` and `X-Sequence-ID`. The delay is a duration: a wrong clock at home moves nothing. All other messages here have the normal priority.
- **HS5 The sequence ID is random** (`secrets`), made on this server and kept in `silence.json`. It names neither server nor home, and two servers on one topic do not hide each other (only a copied disk brings its ID along). The file is written with `write_atomic` and `give_to_directory_owner`, as `watch.json` is, so a run as root does not take it away from the service user. A file that is there and cannot be read is reported and not replaced, and nothing is sent until it can be read; one that can be read and makes no sense counts as none.
- **HS6 The answer is checked.** A report counts only if the answer is JSON with our `sequence_id` and a `time`. A receiver that answers the probe with success but without them is **not suitable**, and so is an armed one after three such answers in a row (a proxy's page, an older server). Then the reports stop, or an old ntfy server would deliver 96 alarms a day. Instead a probe goes out under a new ID, **the first after an hour, then one a day**. If the alarm was already unarmed once within the last 24 hours, the first one waits a day too, so that a page that comes and goes does not cause an alert every hour. Only a foreign answer starts the wait for the next probe; a refusal, an error or no answer is tried again as in HS3. A receiver that holds the probe back is armed again; the old ID and its time are then forgotten and no "reports again" is sent. Any other receiver shows a true sentence each time. If `CAVE_ALERT_URL` is set, one alert goes there, once until it is armed again. A refusal, an error or no answer is a failed try, not this.
- **HS7 The first message is a probe.** Without a usable `silence.json`, or when the address has changed (the file keeps the SHA-256 of ID and address together, never the address), a new ID is made and the first report carries the probe's text and not the alarm's; the next run, five minutes later, replaces it. A receiver that shows messages at once then shows a sentence that is true. After a restore or on a new server the alarm arms itself this way, without the owner.
- **HS8 Whether the alarm went out** is decided on ntfy's clock alone: `silence.json` keeps the `time` of the last answer, which is when the alarm is due. If the next answer's `time` is 75 minutes or more after it, the alarm went out, and the difference is the length of the silence. A new ID is then made and stored in one write with the old one and the length; nothing more is sent in this run. The `time` of the last answer is kept when the ID changes. If a silence is found while an older ID still waits for its message, that one is dropped: its alarm has already gone out.
- **HS9 The new alarm first, then "reports again".** The next run sends a report under the new ID. Only once that was accepted, and in the same run if it was, comes the message that it is over, without a delay and under the **old** ID: on the phone it takes the alarm's place, and at ntfy it removes the old ID's pending alarm. The old ID is forgotten when that message was accepted; until then it is tried again as in HS3. If the server dies or an answer is lost in between, two alarms come, or "reports again" twice: **two rather than none.** The late writing does no harm here, since the two have different IDs and the old one's last report is five minutes old.
- **HS10 Why a new ID, and a second silence.** Under the old ID a second alarm would replace a notification that is still on the phone, without a sound. If the home falls silent again before the new ID was accepted, the old ID's alarm comes again, and the message that follows names the last silence only. Lengths are never added.
- **HS11 It says what it knows.** Failed tries are counted. If they cover at least half of the silence, the server ran and the connection or ntfy was gone; otherwise the server was off or not working.
- **HS12 Without a file that can be written** (a full disk): reports go on with the stored ID, only at the first run of each quarter of an hour, since the time of the last one cannot be kept. No "reports again" is sent, or it would repeat; one may come when the disk has room again, which is why its text names the record. Without a stored ID nothing is sent, and `cave watch` and `cave status` say so. A disk that fills right after the run that found a silence leaves the old ID's alarm pending, so that "has not reported" comes once more although the server reports.
- **HS13 The test,** an option `--silence-test` of `cave watch`: a message due in 3 minutes, "must not arrive", replaced after 15 seconds by one due in 1 minute. Both answers are checked as in HS6: exit status 0 if both are right, else 1, also without the variable. It does nothing else of `cave watch`, uses an ID of its own, and neither reads nor writes `silence.json`. It warns when the address is `http` and not `https`, or the receiver is on a home network.
- **HS14 The address is a secret,** as `CAVE_ALERT_URL` is: never printed, logged, shown by `cave status`, put into an error text or into `silence.json` (mode 0600). Of an exception only its type and the system's own words for the error are used, as `alert.py` does, never the exception itself: those of `urlsplit` and `http.client` can quote the address.
- **HS15 What the journal gets.** A report that worked prints `Silence alarm: reported.` and nothing goes to `journalctl -t cave`, or 96 lines a day there would read as alarms. A change of the state (armed, not suitable, "reports again" sent) and the first failure in a row are written there.
- **HS16 In the home?** When a report is sent, `silence.json` keeps whether the address it reached is a private one (`ipaddress`). `cave status` then says that the alarm falls silent with the home. It is no error: the server may be reached through a VPN. An own ntfy server at home that is reached over a public IPv6 address is not recognised as private; the guide says so.

**What gives a message, and what does not**

| What happens | Messages |
|---|---|
| Server restarts, the nightly update, a router that reconnects at night | None: a silence of up to about 50 minutes never gives one, one of more than 75 minutes always. In between it depends on when the last report was. |
| Power cut in the home, longer than that | The alarm, and one when it is over. Nothing from the plug, which is off too. A server with a battery runs on for a while without the router and cannot report either. |
| Internet cut | The same. The plug says nothing: the server answers it. |
| Only the server is off | The plug's after 18 to 21 minutes, then this alarm, and one each when it is over. **Two messages for one cause; that the plug spoke first tells that it is the server.** The plug could cancel the alarm if it used the same topic and ID. Rejected: a plug is easier to get into than the server, and its password would then switch off this alarm. |
| Home Assistant or Docker is down, the server runs | None here. `cave watch` and the plug tell it as today. |
| `cave down` | None: the server runs and reports. |
| The server is switched off on purpose, for more than an hour | The alarm. It is true, and nothing has to be prepared. |
| The alarm is switched off, or its address changed | One last alarm at the old address, within 75 minutes; its text says that this is possible. |
| `cave-watch.timer` stopped, or `cave watch` fails before it reports | The alarm: nobody watches any more. |
| The clock jumps | None. A report too many at most. A clock wrong by years also fails the certificate's dates: over `https` no report goes out until the time is set, and the alarm comes if that lasts. |
| A line on which reports arrive and their answers are lost | None while the reports arrive, except once more right after a silence. If it lasts over an hour, or a silence of about an hour follows, "reports again" may come without an alarm before it, with a length that is too long. |
| `cave restore` | None by itself: `silence.json` is in no backup, so the running alarm goes on. If the restored `.env` has another value or none, the message of `cave restore` says so, as for `CAVE_ALERT_URL`; the old address then gets one last alarm. |
| Moving to another server | The new one arms itself. The old one's last alarm comes once, unless the old one still runs. |
| A backup restored on a machine for a trial | That machine arms itself too, with the restored address, and its alarm comes when it is switched off. The restore guide says: empty `CAVE_SILENCE_URL` there first. |
| `silence.json` damaged or lost | One false alarm from the lost ID, and no "reports again" for it. The server arms itself anew. A file that is there and cannot be read is not replaced: nothing is sent, and the pending alarm comes once although the server runs. |
| ntfy is away for more than an hour, or refuses for as long (429) | **A false alarm,** and after it the message that the server ran and could not reach the service. |

**Configuration.** One line in `.env`, by hand; an update does not write it.

| Variable | Default | Meaning |
|---|---|---|
| `CAVE_SILENCE_URL` | empty: off | A topic on an ntfy server **outside the home** (v2.16.0 or newer), such as `https://ntfy.sh/<a long random name>`. A token as in `CAVE_ALERT_URL`. An own server needs `cache-file`, or its restart loses the pending alarm, and a `cache-duration` other than 0, or nothing is ever delivered although its answers look right: only the test shows that. It may be the same topic as `CAVE_ALERT_URL` if that one is outside; never the plug's. |

The 15 and the 75 minutes are constants, not keys.

**The texts.** English, as every alert of the `cave` command (decided). `<server>` is the server's name, as in the titles today.

| Message | Text |
|---|---|
| Alarm, title | `<server>: has not reported` |
| Alarm | No report has come in for this alarm for about 75 minutes. Most likely the power or the internet is down, or the server is off. It also comes once after the alarm was switched off, moved or set up anew. If the server reports here again, a message usually follows. |
| Over, title | `<server>: reports again` |
| Over, the server ran (HS11) | The server reports again after about 2 h 10 min. It was running, but could not reach the message service: the internet connection was down, the router had no power, or the service could not be used. |
| Over, it did not | The server reports again after about 2 h 10 min. For most of that time it was off, not working, or could not keep its record. |
| Probe, title | `<server>: silence alarm not armed` |
| Probe | This message should have been replaced before it arrived. Either this receiver cannot hold messages back, or the server fell silent within minutes of switching the alarm on. `cave status` says which. |
| Alert to `CAVE_ALERT_URL`, title | `<server>: the silence alarm is off` |
| Alert to `CAVE_ALERT_URL` | The receiver of the silence alarm does not answer as ntfy does, so no new alarm is kept there. An alarm that is still pending may come once. The server tries again after an hour, then once a day; `cave status` says when the alarm is armed again. |
| Test, first | TEST, part 1: this must not arrive. If it does, the alarm cannot be used with this receiver. |
| Test, second | TEST passed, if this is the only test message within five minutes. |

No text says anything about who is at home, and none names a room, a device or a place.

`cave watch` without `CAVE_ALERT_URL` prints today that nothing is watched and nothing leaves the server. With only `CAVE_SILENCE_URL` set it prints instead: `CAVE_ALERT_URL is not set: only the silence alarm reports; nothing else is watched.` With both empty the line stays as it is.

**`cave status`,** only with the variable set, never with the address and without a change of the exit status:

- `Silence alarm: armed; last report 5 min ago`
- `Silence alarm: armed; last report 40 min ago, 5 tries failed since (the receiver answered 429)`
- `Silence alarm: NOT ARMED: no report has worked yet (…)`
- `Silence alarm: NOT ARMED: this receiver does not answer as ntfy does, so no new alarm is kept there; tried again after an hour, then once a day`
- `Silence alarm: NOT ARMED: its record cannot be read (…); nothing is sent until it can`
- `Silence alarm: NOT ARMED: its record cannot be written, and nothing is sent without one`
- `Silence alarm: armed, but its receiver has a private address: in this home it falls silent with it`

**Switching it on** (about five minutes, a new part of `docs/server-silent.md`): a new topic with a long random name in the ntfy app; the line in `.env`; the test, after which exactly one message arrives; ten minutes later `cave status` says "armed". Once, when it suits: take the server off the network for 80 minutes and see both messages. **Switching it off:** empty the variable. The alarm that is still pending comes once, within 75 minutes. The guide says two things more: a phone that is only on the home's Wi-Fi gets nothing while the internet is down, and on Android "reports again" makes no sound while the alarm is still showing.

**Security and privacy**

- **What the service learns.** ntfy.sh gets the topic, the home's public address and the time every 15 minutes, and keeps its logs for up to 60 days ([privacy policy](https://docs.ntfy.sh/privacy/), 21 December 2026). So it can tell when the home was offline. It also gets the server's name, in the title. Whether that is all right is decided when the alarm is switched on. Google or Apple get only what is delivered.
- **Whoever knows the topic** can read the pending alarm and so see that the home is online, can cancel it and can send false ones. A long random name is the protection; on a server with accounts, a token.
- **No new way in:** the server only sends. Of the answer it uses two fields, `sequence_id` for a comparison and `time` as a number within bounds. No text from outside is printed, stored or run.
- **An own ntfy server** works if it stands elsewhere. For iPhones it needs `upstream-base-url`, so ntfy.sh is involved again.

**Acceptance.** Against a played ntfy in `tests/ops`, with a clock of its own, that keeps, replaces and delivers scheduled messages by the rules of the first table, the late writing included.

- A day of runs: at most 98 requests, nothing delivered, one message pending at every moment after the first run.
- A silence of 50 minutes delivers nothing, wherever it begins; one of 76 minutes delivers exactly one alarm and, after it, exactly one "reports again" with the right length. After it exactly one alarm is pending, under a new ID. The report under the new ID is accepted before "reports again" is sent, never after.
- The same with the home's clock years behind, years ahead and jumping during the silence.
- A lock held for three hours, `cave down`, and an empty `CAVE_ALERT_URL` do not stop the reports.
- The service away for 40 minutes: nothing. For 90: one false alarm, then the text that the server ran. Refused with 429: the same, and never more than one try a run. Every answer lost for a day: at most 150 requests.
- A name whose first address swallows the connection or hangs in its TLS handshake: the report gets out through the other family within the 10 seconds. Two families that both swallow it: over within them.
- An answer without `sequence_id`, one that is no JSON, a page of a foreign server: to the probe, one message sent; once armed, three; then one probe after an hour and one a day, one alert to `CAVE_ALERT_URL` in all, and `cave status` says why. A page that comes and goes: at most one early probe in 24 hours. When the receiver becomes suitable, the next probe arms it. Another address starts with the probe at once.
- **Each point of a run at which the process can die, and each answer that is lost: a silence of more than 75 minutes that begins right there delivers at least one alarm,** the runs after a silence included. Exceptions, named in the test: until the first report after a probe was accepted (the probe's text comes instead), a receiver that is not suitable, and an ntfy that lost what it had accepted. No alarm comes without a silence; at worst two alarms or two "reports again" for one.
- A second silence before the new ID was accepted, and one after it: an alarm each, and the length of the last one, not a sum, except where the first report after the silence was not recorded.
- A run as root leaves a file that the service user can read and write. A file that cannot be read is neither replaced nor followed by a probe.
- A full disk, with and without a stored ID: at most 98 requests a day and no repeated message. A damaged `silence.json`: a new probe, at worst one false alarm from the lost ID.
- The test: exit status 0 and 1 as in HS13, `silence.json` untouched. A receiver on a private address: the note in `cave status`.
- The variable emptied: no more requests, the file gone. `cave restore` with another value says so.
- The address and its token appear in no output, journal line, error or file of any test, also when the address is malformed or an exception quotes it.
- Without the variable: no request, no file, and the output of `cave watch` and `cave status`, `watch.json` and `CAVE_ALERT_URL`'s messages byte for byte as before.
- Every rule taken out makes a test fail. `make check`, the pipeline and the server rehearsal are green, its part `watch` included, since `watch.py` changes.
- **By the owner:** the test, and the 80 minutes. Until then it is not proven against the real service.

**A trial before the build** is optional: the code leaves little open, and the test of HS13 does the same later. If the owner wants it, these commands and nothing else, from any computer, with the topic subscribed on the phone and a new random part in the name:

```
curl -H "Delay: 3m" -H "X-Sequence-ID: trial" -d "first, must not arrive" https://ntfy.sh/example-4f9c27d1b8e3
sleep 15
curl -H "Delay: 1m" -H "X-Sequence-ID: trial" -d "second, arrives alone" https://ntfy.sh/example-4f9c27d1b8e3
sleep 5
curl "https://ntfy.sh/example-4f9c27d1b8e3/json?poll=1&scheduled=1"
```

The last one must list one message, "second", and the phone must get only that one within five minutes.

**Contracts that change** (in the implementer's pull request): concept 4.2 (the variable), 4.4 (what `watch` does, and its option), 4.5 (the row "Alerts without Home Assistant": the alarm, its file, its limits) and section 10 (what the service learns).

**Paths**
- **Own:** `silence.py` in `ops/cave_ops/` and its tests in `tests/ops/`.
- **Shared:** in `ops/cave_ops/` `alert.py` (a send that takes headers and returns the answer; `send` stays as it is), `envfile.py`, `paths.py`, `texts.py`, `commands/watch.py`, `commands/status.py`, `commands/restore.py`; `tests/ops/conftest.py`; `.env.example`, `docs/concept.md`, `docs/operations.md`, `docs/install.md`, `docs/server-silent.md`, `ops/README.md` and this file.
- **Known mismatch:** the comment in `cave-watch.service` says that the watch returns at once without `CAVE_ALERT_URL`. It stays: changing the unit would make every server ask for the provisioning.
- No unit, no provisioning, nothing in Home Assistant.

**Size:** one module of 250 to 350 lines, about twice as many of tests, one pull request.

**Risks**

- **A false alarm** when ntfy is away for over an hour. The message after it says so.
- **Going back to an older release** ends the reports: the alarm comes once and nothing follows. Empty the variable first.
- **ntfy changes the feature or its limits.** HS6 notices the first, `cave status` shows both, and the alarm that is still pending comes: it does not end in silence.
- **A receiver that is never suitable** shows the probe after an hour and then once a day until the variable is emptied or changed. That is meant.

**Settled on 24 December 2026**

1. The messages are in English, as all alerts of the server.
2. The alarm has high priority, at night too; the phone's own rules for the night decide.
3. Whether ntfy.sh may hear from the home every 15 minutes is decided when the alarm is switched on. It does not change the build.
