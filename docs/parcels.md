# Parcels: what is on its way

The dashboard shows which parcels are on their way to the household, with the expected day and,
where the carrier says it, the time window. It is a display only: no notification, because the
carriers send their own. The rules are in concept section 19; this guide sets it up.

It works from the carriers' e-mails: a mailbox of its own receives them through a forwarding filter
in each person's own mailbox, and Home Assistant's IMAP integration watches that mailbox. Parcels
are optional: without `cave/parcels.yaml` nothing of them exists.

With `details_for` the page "Parcels" also says what is in a parcel or who sent it, to the named
people only, who can also tick a parcel off there (section 6 below). **Before you add that key, give the wall tablet a user of its own.**

## 1. The mailbox

1. Make a mailbox used for nothing else, at any provider with IMAP.
2. Make an **app password** for it (a provider with two-step sign-in asks for one). Home Assistant
   keeps it in its own entry, not in any file of this system.

Do not tell its address to anyone: whoever knows it can send it a message that looks like a
carrier's (see "What it does not do").

## 2. The filter in each person's mailbox

In each mailbox that receives parcel messages, add a rule that **forwards** to the new mailbox. It
must keep the original sender and subject, so use a filter or redirect rule, not "forward" by
hand: a message forwarded by hand has your own address as sender and is left alone. Which messages
are forwarded is your setting; these are the senders that are read:

| Carrier | Sender addresses |
|---|---|
| DHL | `paketankuendigung@dhl.de`, `zustellung@dhl.de`, `livetracking@dhl.de` |
| Hermes | `noreply@paketankuendigung.myhermes.de` |
| DPD | `noreply@service.dpd.de` |
| UPS | `pkginfo@ups.com`, `mcinfo@ups.com` |
| Amazon | `versandbestaetigung@amazon.de`, `shipment-tracking@amazon.de`, `order-update@amazon.de` |

A message of any other sender is left alone, so a rule that forwards too much does no harm beyond
what is stored in that mailbox.

## 3. The IMAP entry in Home Assistant

**Settings → Devices & services → Add integration → IMAP.** Enter the server, the user name, the
app password, and:

- **IMAP search:** `ALL`. The integration reads by the message's number, which is the sensor's
  number only with this search; with another one nothing is read.
- **Message data in the event:** none (neither body text nor headers). The event holds what is
  chosen here, and an event that grows too large is not sent and logs sender and subject.

Then open the entry's **Configure** and check again:

- search `ALL`;
- **Enable Push-IMAP: off.** With push, one malformed message ends the integration's reading
  without any sign, and the sensor keeps its old number. Polling recovers at the next poll. (If Home
  Assistant restarts while such a message is the newest, the entry fails to set up until a newer
  message arrives; the list then says the mailbox is unreachable, and loses nothing.)
- message data: none.

The integration fetches each message with a login of its own, and the first start may fetch 30 one
after another. A provider may slow down or refuse many logins; the list then says the mailbox is
unreachable and is read again later, unless Home Assistant asks to sign in again (last section). A
mailbox used only for this keeps the number small.

The system raises a repair notice while the search is not `ALL` or push is on.

**Reading and changing the mailbox is for administrators.** The actions of the IMAP integration
(`imap.fetch`, `imap.fetch_part`, `imap.seen`, `imap.move`, `imap.delete`) answer administrators
and automations only, for every IMAP entry of this Home Assistant and also without `parcels.yaml`.
A script of yours that uses one of them acts for the person who starts it: it fails for somebody
who is no administrator. If an action could not be limited, a repair notice names it.

**Rename the sensor before you enter it anywhere.** Its default entity ID holds the mailbox's
address. Open the entry's device, the sensor, its settings, and give it the entity ID
`sensor.parcel_mailbox`.

## 4. The file

`/var/lib/cave/homeassistant/cave/parcels.yaml`:

```yaml
version: 1
mailbox: sensor.parcel_mailbox
forget_after: 3   # optional: days after the expected day until an undelivered parcel is dropped (1 to 14)
details_for:      # optional: who is told what is in a parcel (section 6)
  - person.alex
```

Then `sudo -u cave ./cave apply`. It validates the file and names each error by its field.
To take parcels out, remove the file and apply again.

After the first apply the integration reads at most the newest 30 messages of the mailbox.

## 5. What you see

- **The wall dashboard:** one chip while a parcel is expected or was delivered today, such as
  "2 Pakete · Hermes heute 14:00–16:00"; a tap opens the parcels' page.
- **The dashboard:** the same as a card on the start view, which a tap opens too, and the card
  "Parcels" on "More".
- **The parcels' page:** a block per parcel with carrier, expected day and time window, and how it
  stands; what comes next stands first. The back arrow in its header leads back to where you came
  from, also to the wall dashboard.
- **"New message from DHL, please look at the mail."** at a parcel on that page: the carrier wrote
  something about it that the system does not know. Nothing else about the parcel changes, and the
  line goes with the next message that is understood, or when the parcel leaves the list. If the
  mail says that the parcel has arrived, tick it off (section 6).
- **The entity** `sensor.cave_parcels`: the number of parcels not delivered yet; its attributes are
  in concept section 19.4.

| Carrier | Number | Day | Time window |
|---|---|---|---|
| DHL | yes | a weekday and a day, or "heute" | on the day, from the live tracking message |
| Hermes | yes | a full date | on the day |
| DPD | yes | "1-2 Werktage" (shown as "bis") or "am nächsten Werktag", then "heute" | on the day |
| UPS | yes | a full date | sometimes a window or a latest time |
| Amazon | an order number | "today", "tomorrow", a weekday, a day ("30 December") or two ("22 June - 23 June", shown as "bis"); the same in German, not seen yet except "Ankunft morgen" and "Zustellung heute" | on the day |
| GLS | not read yet: there is no example of a current message | | |

The list changes at midnight. After the server's clock was put back, the timer at midnight waits
until the clock has caught up (issue #255). The hourly reading of the mailbox then shows the list
anew, at most an hour late.

## 6. What is in a parcel, and "Got it", for named people

Optional. The page "Parcels" then has a card "Details" under the list: every parcel with Amazon's
item ("Blue Lamp… and 1 more") or, for the other carriers, who sent it, and otherwise the carrier's
name; each one not delivered yet has a button "Got it". The list, the chip and the start view's card stay as
they are: the wall, the TV and notifications never show a text.

1. **Give the wall tablet a user of its own first**, no administrator. The tablet's chip leads to
   the same page, and Home Assistant does not tell which device asks: a tablet that is signed in as
   a named person shows everything on the wall. Under Settings, People, make the user, and sign the
   tablet in with it. Do not name it below.
2. Add `details_for` to `parcels.yaml` with 1 to 10 `person` entities, each one with a login, and
   run `sudo -u cave ./cave apply`.
3. Open the page on the tablet and with the phone of a person who is not named: no card must
   appear.

**Everybody named sees every text**, presents included: the mailbox does not say whose a parcel is.
Before a second person is named or forwards messages, agree on that.

- A parcel gets its text with its next message. Messages already read are not read again.
- "maybe:" stands before an item when two Amazon parcels travel at once and it is not sure which is
  in which. An order in two parcels has one item.
- The texts were written by whoever wrote the message, and a sender can be forged: a forged message
  can show up to 80 characters of its own words to the named people. A text with a web address is
  dropped, but an address can still be written out; never follow it.
- A wording a carrier changes gives no text; the rest is read as before. DHL's "Ihre Sendung" names
  nobody. UPS names a sender only in messages with a line "From".
- A sender is taken from one line alone and only when it reads like a name, so that your name or
  address should not end up in it. A usual legal form at its end ("GmbH & Co. KG", "Inc.", "S.p.A.")
  is kept; a shop with any other dot or comma in its name gets none, and a message without a
  plain-text part only what its subject says (nothing for DPD and UPS). An item whose title has a
  second pair of quotes, or an inch sign in double quotes, is left out.
- A text is kept while its parcel is in the list. Take the key out and apply, or delete the
  integration, and all texts are removed. A disabled integration keeps them in its store until it is
  enabled again; take the key out instead. **Backups made meanwhile keep them**, for up to three
  months on the server and six outside; those on the server and in `CAVE_BACKUP_COPY_TO` are not
  encrypted.
- An administrator can read the texts all the same: with the IMAP actions, with a script or an
  `intent_script` that calls the action, with debug logging of the websocket, from a downloaded
  backup, by changing a person's login, or by setting a person's state through the API. So can
  whoever has the mailbox or can read the server's files. The recorder keeps that the page was
  opened and by whom, not what it said.
- A release before this one does not know `details_for` and refuses the file: take the key out
  before you go back to it by hand.
- A repair notice says that a named person does not exist or has no login.

**"Got it": take a parcel off the list.** Carriers do not always send a last message, for example
after you collect a parcel from a shop. Tap the parcel's "Got it", then tap "Really? Tap again"
within 5 seconds. The parcel counts as delivered and leaves the list on every display, for
everybody. A late or repeated message does not bring it back. Only the people of `details_for` can
do this; without the key nobody can.

- **There is no undo.**
- An Amazon order sent in two parcels is one entry: ticking it off hides the second one too.
- With "maybe:" the pair of Amazon and carrier may be wrong: ticking it off also removes the
  Amazon entry of the other parcel. The other carrier's entry stays.
- A carrier's first message about a parcel you ticked off when only Amazon had announced it (or the
  other way round) shows as a new entry.
- "That did not work" after the second tap: the list has changed or the server does not answer.
  Try again.
- The action is `cave_parcels.done`. A script or voice command that a named person starts can call
  it as that person; an automation cannot.

## What it does not do

- **A parcel in the list is a hint, never a fact to act on.** A sender address can be forged and
  Home Assistant does not tell. Nothing but the display depends on the list.
- It never marks, moves or deletes a message, opens no link and asks no carrier.
- No shop, product, name or number is shown where everybody sees it (only to named people, with
  `details_for`, section 6, and never a number). The numbers
  are kept in Home Assistant's `.storage/cave_parcels` (and so in the backups).
- An Amazon order sent in two parcels is one entry. When the carrier comes on another day than
  Amazon expected, one parcel can be two lines until the next message.
- The list holds at most 100 parcels. A flood of forged messages can push parcels out of it; each comes back with its carrier's next message. A day more than 21 days ahead is not shown.
- Public holidays are not known: a "1-2 Werktage" date can be a day early.
- A wording a carrier changes is not understood. The parcels' page says so at a parcel that is in
  the list (section 5); one that is not yet there is missing. Report it with invented values only; a real message never goes into the repository.

## Still to be checked

The patterns were written after messages forwarded by hand. They have not been checked against the
parts of messages that came through a forwarding filter, one per carrier. Until that is done, watch
after switching it on that each carrier's parcels appear with their day.

Wordings without an example, and so unchecked: DHL not delivered, some UPS statuses. DHL's delay,
"wird gleich zugestellt" and the way into a branch are known from its former sender address only.
A Hermes parcel left with a neighbour counts as delivered.

## When something is wrong

| What you see | What to do |
|---|---|
| A repair notice about the IMAP entry's settings | Set search `ALL` and push off (section 3). |
| A repair notice that the mailbox is no IMAP sensor | `mailbox` in `parcels.yaml` must be the IMAP entry's sensor. |
| A repair notice that not every action of the mailbox is limited to administrators | Restart Home Assistant; the parcels are listed meanwhile. If it comes back, report it as [SECURITY.md](../SECURITY.md) says. |
| "The mailbox has not been reachable for more than a day" | Check the IMAP entry under Settings → Devices & services. After three refused logins in a row (after a restart or a reload: one) Home Assistant stops trying and asks to sign in again there (a changed password). When the password is still right, reload the entry (⋮ → Reload) once the provider accepts logins again. |
| A parcel is missing | Look whether the message reached the mailbox with the carrier's own sender address (the filter). |
