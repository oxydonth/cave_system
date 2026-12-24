# The server is silent

`cave watch` tells you when something on the server fails ([operations.md](operations.md#alerts-without-home-assistant)).
It runs on the server, so it says nothing when the server itself is off, hangs or has lost the network. There are two
ways to hear of that, each optional and each without the other:

| The way | It tells | When |
|---|---|---|
| A script on a Shelly plug in the home ([below](#install-it-in-about-five-minutes)) | The server is silent while the home has power and internet | After about 20 minutes |
| A message kept waiting at a service outside the home ([the whole home is silent](#the-whole-home-is-silent)) | The power or the internet of the whole home is gone, or the server has stopped reporting | After about an hour |

Everything up to [The whole home is silent](#the-whole-home-is-silent) is about the plug.

## The plug

A small script runs on a Shelly plug, which has power and Wi-Fi anyway: `shelly/server-silent.js`. Every 3 minutes
it asks the server whether Home Assistant answers. After 7 misses in a row, 18 to 21 minutes, it sends one message
to [ntfy](https://ntfy.sh), and one more when the server answers again. It cannot switch the plug: it has no call
for that, and tests refuse one. The lamp, its rules and its button work as before.

It needs nothing new on the server, and `cave` does not know of it.

## Install it, in about five minutes

You need the plug's password, the server's fixed address, and the ntfy app on the phone. The plug is one of
[lamps.md](lamps.md), so Matter is off (scripts need that, [SKB]) and its password is on.

1. **A topic of its own.** In the ntfy app, subscribe to a new topic with a long random name, 20 characters or more.
   Whoever knows the name can read the messages and send some. Do not take the name of `CAVE_ALERT_URL`: a plug is
   easier to get into than the server.
2. **Open the plug's page,** `http://<the plug's address>`, and choose **Scripts**, then create a script. Name it
   `server-silent`. If the page lists other scripts, leave them; three can run at once [API-SCRIPT].
3. **Paste** the whole file `shelly/server-silent.js`. Fill in the two values at the top, between the quotes:
   `SERVER`, such as `http://192.0.2.10:8123` without a slash at the end, and `NTFY`, `https://ntfy.sh/` and your
   topic. Leave `TEST` at `true`. **Save.** To change anything later, always in this order: **Stop, change, Save,
   Start.** The plug does not take new code for a script that runs [API-SCRIPT].
4. **Start** it, with the page open. This is the dry run: the script plays an outage by asking the server for a page
   that does not exist. The server keeps running and notices nothing. Within a few minutes the phone gets
   - **TEST: Server silent**,
   - **TEST: Server is back**, once the server has really answered,

   and the console below the code says `DRY RUN PASSED`. If ntfy is slow, a TEST message can come two or three times.
5. **Stop** the script, set `TEST` to `false`, **Save, Start.** The console says `Watching` and `The server answers.`
6. **Switch on "run on startup"** for the script in the list of scripts. Without it, the watch ends at the next power
   cut.
7. **Try the lamp:** the plug's button, the dashboard, and the remote if you have one.

If the page has no console, or shows other names: the names are those of the Plug S Gen3's guide [SWI-S]; for the
Plug M Gen3 they are **not confirmed**.

| The console says | Do this |
|---|---|
| `STOPPED: fill in SERVER and NTFY` | Stop, then step 3 |
| `Message not delivered (error 0, HTTP 403)` or another number from 400 on | ntfy refused: check the address in `NTFY` |
| `Message not delivered (error -114, …)` or another negative number | No connection: the plug's internet, its clock (certificates are checked against it), or the address |
| `DRY RUN NOT PASSED` | The server does not answer at `SERVER`: Stop, check address and port, Save, Start |

The console shows error numbers only, never an address.

**Is the certificate really checked?** Optional, two minutes: with `TEST` at `true`, set `NTFY` to
`https://wrong.host.badssl.com/` and then to `https://expired.badssl.com/`, a public test site for this. Stop, change,
Save, Start each time. The dry run must stay at `Message not delivered (error -…`. With an HTTP number instead, the
plug did not check: tell the project. Then put your topic back.

## What it sees, and what it does not

| What happens | A message? |
|---|---|
| The server is off, frozen, or off the network | Yes, after 18 to 21 minutes |
| Docker or Home Assistant is down, or Home Assistant hangs so that its web page does not answer | Yes. `cave watch` tells it too, usually first |
| The page answers, but an integration failed, an automation hangs, or Home Assistant is in recovery mode | No. That is what `cave watch` looks at |
| `cave watch` itself does not run | No. [The other way](#the-whole-home-is-silent), if it is switched on, does |
| The nightly update, a restart, a reboot | No, as long as Home Assistant answers again within 18 minutes. An update that goes wrong and goes back can take longer: then two messages come |
| `./cave down` or other work of more than 18 minutes | Yes, also when you did it on purpose |
| The internet is down | Not while it lasts ([the other way](#the-whole-home-is-silent) tells a phone on mobile data). The message waits on the plug and is sent afterwards, with the length at that time |
| The Wi-Fi is down | Not while the plug sees that it has none; that time does not count towards the 18 minutes, only towards the length a message names. If the plug still thinks it is connected, one message comes afterwards: "did not answer for about 40 min and answers again" |
| A power cut in the whole home | No: plug and router are off too. Afterwards the server has 18 minutes to start. That is what [the other way](#the-whole-home-is-silent) is for |
| The plug is without power, or its script has stopped | No, and nothing tells you: see below |

One message for each outage, also when the plug restarts in between; without its length then, since the plug no
longer knows it. If ntfy takes a message but its answer is lost, the message comes again at the next question. The texts are in English,
as those of `CAVE_ALERT_URL`.

**The question** is `GET /auth/providers`, which Home Assistant's login page asks before every login: it needs no
login and names the kinds of login. The script asks for that text, so an error page, or another device that has
taken the server's address, does not count as the server. No token is on the plug: Home Assistant's tokens give all
the rights of their user, too much for a plug.

**Now and then, look whether it still runs:** the list of scripts on the plug's page shows it running, or its last
error. The firmware switches a script off that made the plug crash [API-LANG]. Setting `TEST` to `true` for one start
tests the whole way again; do it after a firmware update of the plug. If you forget to set it back, the plug still
watches, but every start of the plug sends the two TEST messages.

## Who can read the topic

- **Whoever has the plug's password.** `SERVER` and `NTFY` are in the script on the plug, in plain text, and the page
  and `Script.GetCode` show them. Without the password everybody on the home network could read them, and change
  the script. With it, only the device's description stays open [API-AUTH].
- **Home Assistant.** It has the plug's password, and when it connects to the plug it reads the first 5 kB of each
  script, looking for events; it stores none of it (its Shelly integration's `utils.py`, 2026.12.2). So whoever holds a backup of
  the server can get to the topic.
- **ntfy.sh** gets the topic, the home's public IP address, the time and the text: that a server has been silent for
  so many minutes, or is back. No name, no address, nothing of the home. An ntfy server of your own works too, at
  its `https://` address, but not one on this server.
- **The home network.** The plug's page is not encrypted (`http`). Paste the script at home, not over someone else's
  Wi-Fi.

Do not put a picture of the script anywhere, and none of it into an issue. If the name got out, choose a new topic.

**The certificate.** The connection to ntfy.sh is encrypted, and by Shelly's documentation the plug checks the
certificate against its built-in list of authorities unless a script sets `ssl_ca` to `*` [API-HTTP]; this one does
not, and a test holds it to that. Gen3 devices have the full list since firmware 1.4.0, and since 2.0.0 the dates are
checked as well [API-CHANGES]. So right after a power cut a message waits until the plug has the time. That the name
in the certificate is checked too, Shelly does not say: hence the test above.

## What it takes from the plug

| Limit of the firmware | The script uses |
|---|---|
| 3 scripts running at once [API-SCRIPT], 10 stored on this model [API-PLUG] | 1. A server that uses the plug as its Bluetooth proxy puts a script of its own there (`aioshelly_ble_integration`), so 2 of 3 |
| 5 timers in a script [API-LANG] | 1 |
| 5 calls at once in a script [API-LANG] | 1. At most 2 questions and 1 message when answers are late |
| Memory, one pool for all scripts [API-SCRIPT]. Shelly publishes no figure | About 6 kB of code, a few numbers, no list that grows. `mem_free` and `mem_peak` of `Script.GetStatus` show the real figures: **not measured** on a plug |
| Flash memory wears with writing | One write for each message delivered, none otherwise |

A remote paired with the plug itself is handled by the firmware and needs no script.

## Remove it

On the plug's page, stop the script and delete it; its stored value goes with it [API-CORE]. Unsubscribe from the
topic in the ntfy app. Nothing else has to be undone.

## Why the plug and not the FRITZ!Box

The router is always on, but FRITZ!OS offers no message for an ordinary network device that goes offline. Its
routines start from smart home devices, a time, a call, a zone on the phone or "important events of the FRITZ!Box"
([release notes up to 8.51](https://download.avm.de/fritzbox/fritzbox-6660-cable/deutschland/fritz.os/info_de.txt); they
do not list these events), and its mail on changes in the home network is about devices that
[sign in](https://fritz.com/apps/knowledge-base/fritz-box-7590/1905_Push-Service-Mail-Anderungsnotiz-Heimnetz-fur-bekannte-Netzwerkgerate-verhindern).
A detour exists: a routine that sends a message at a set time, which the server switches off shortly before and on
again after, through the [official interface](https://fritz.support/resources/AHA-HTTP-Interface.pdf)
(`settriggeractive`). It would tell hours late, needs several routines so that none stays off, and changes the
settings of the box that also runs the thermostats, several times a day. Nobody has tried it here.

## The whole home is silent

The plug is off in a power cut, and can say nothing while the internet is down. For that, the server keeps a message
pending on an ntfy server **outside the home** that is delivered only when the server stops reporting. It needs no
device and costs nothing; it does mean that the service hears from the home every 15 minutes, and so can tell when the
home was offline (below, "What the service learns"). The messages and
what `cave status` says are in [operations.md](operations.md#the-alarm-of-a-silent-home). The plug's script stays as it
is: the two do not replace each other.

**Switch it on** (about five minutes):

1. In the ntfy app, subscribe to a **new** topic with a long random name, 20 characters or more. Not the plug's: a plug
   is easier to get into than the server. It may be the topic of `CAVE_ALERT_URL` if that one is outside the home.
2. On the server: `sudo -u cave editor /opt/cave/.env`, and set `CAVE_SILENCE_URL=https://ntfy.sh/<your topic>`. A
   token goes into the address as in `CAVE_ALERT_URL`, `https://:<token>@<server>/<topic>`.
3. Test it: `cd /opt/cave && sudo -u cave ./cave watch --silence-test`. Within five minutes **exactly one** message
   arrives, "TEST passed". If "TEST, part 1" arrives, the receiver cannot be used.
4. After ten minutes `sudo -u cave ./cave status` says `Silence alarm: armed`.
5. Once, when it suits: take the server off the network for 80 minutes. The phone gets "has not reported", and after
   you plug it in again, "reports again". Until then it is not proven against the real service.

**Switch it off:** empty the variable. The alarm that is still pending comes once, within 75 minutes.

Two things to know:

* A phone that is only on the home's Wi-Fi gets nothing while the internet is down.
* On Android, "reports again" makes no sound while the alarm is still showing: it takes its place.

**What it gives, and what it does not.** A silence of up to about 50 minutes never gives a message (a restart, the
nightly update, a router that reconnects); one of more than 75 minutes always does. If only the server is off, the
plug's message comes after about 20 minutes and this one after about an hour: two messages for one cause, and that the
plug spoke first tells that it is the server. `cave down` gives none: the server still runs and reports. When the
message service itself is away for more than an hour, or refuses for as long, a **false alarm** comes; the message after
it says that the server ran.

**The receiver.** ntfy v2.16.0 or newer, outside the home; an older one is noticed and gets no reports. A server of your
own needs `cache-file` (or its restart loses the pending alarm) and a `cache-duration` other than 0 (or nothing is ever
delivered although its answers look right: only the test shows that). For iPhones it needs `upstream-base-url`, so
ntfy.sh is involved again. `cave status` notes a receiver with a private address; an ntfy of yours at home that is
reached over a public IPv6 address is not recognised as private, and falls silent with the home all the same.

**What the service learns.** ntfy.sh gets the topic, the home's public IP address and the time every 15 minutes, so it
can tell when the home was offline, and the server's name, in the title. It keeps its logs for up to 60 days
([privacy policy](https://docs.ntfy.sh/privacy/)). Whoever knows the topic can read the pending alarm, and so see that
the home is online, cancel it and send false ones: the long random name is the protection, or a token on a server with
accounts. Nothing new comes in: the server only sends. Going back to a release without the alarm ends the reports, and
the pending alarm comes once: empty the variable first.

## Sources

Read on 24 December 2026.

| Key | Source |
|---|---|
| SKB, SWI-S, API-PLUG, API-AUTH | As in [lamps.md](lamps.md#sources) |
| API-SCRIPT | Shelly API, [Script](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Script): three running at once, the shared memory, `Script.GetCode`, `Script.GetStatus` |
| API-LANG | Shelly API, [Language Reference](https://shelly-api-docs.shelly.cloud/gen2/Scripts/LanguageReference): what its JavaScript lacks, the limits of a script, scripts that crash the device |
| API-CORE | Shelly API, [Shelly Core](https://shelly-api-docs.shelly.cloud/gen2/Scripts/APIs/Shelly): `Script.storage` |
| API-HTTP | Shelly API, [HTTP](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/HTTP): `HTTP.GET`, `HTTP.Request`, `ssl_ca`, the error numbers |
| API-CHANGES | Shelly API, [Changelog](https://shelly-api-docs.shelly.cloud/gen2/changelog): 1.4.0 (the list of authorities on Gen3), 2.0.0 (dates of certificates) |
