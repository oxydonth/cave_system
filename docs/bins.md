# Bin days

The evening before a collection, one message names the bins that go out ("Tomorrow: paper, organic."), and the
dashboard shows the next collection (concept section 21). The dates come from the calendar file that your city
offers for your address, by hand or, where the city has the right web form, fetched by the server itself
([The city's form](#the-citys-form)). A home without `cave/bins.yaml` has none of this.

## Set it up

1. On the city's page, fetch the calendar of your address as a file (`.ics`) and put it on the server as
   `cave/bins.ics` in the state directory. It holds your address, so keep it on the server only;
   `./cave apply` gives it mode 0600.
2. Write `cave/bins.yaml` beside it. An invented example:

```yaml
version: 1
bins:
  - id: paper
    name: Paper              # shown on the dashboard and in the message
    match: Paper             # the beginning of its entries in the calendar
  - id: organic
    name: Organic
    match: [Organic bin, Seasonal bin]
  - id: garden
    name: Garden waste
    match: Garden waste
    seasonal: true           # not collected all year
ignore:
  - New calendar             # entries that are no collection
time: "17:00"                # when the message is sent, from "12:00" to "21:00"
```

3. Run `./cave apply`.

| Field | Meaning |
|---|---|
| `bins` | Required, 1 to 10 bins: `id` (lower-case letters, digits, `_`), `name` (up to 40 characters), `match` (a text or a list of texts) and `seasonal` (default `false`). |
| `ignore` | Optional: beginnings of entries that are no collection. |
| `time` | Optional, default `"17:00"`; the quotes may be left out. |

An entry belongs to the bin whose `match` its title begins with, followed by the end of the title or something that
is no letter; case does not matter, and the longest `match` wins. `ignore` wins over `match`. `apply` says how many
dates of which bin the calendar holds, the first and the last, and the date of every entry that fits nothing (never
its text, which could hold the address). Open the file to see what that entry is, then add it to `match` or `ignore`.

After a change of `match`, `seasonal` or the bins, keep the calendar there and run `./cave apply`: without
`cave/bins.ics` the new setting has no dates until you fetch it again.

You may delete `cave/bins.ics` once `./cave status` shows until when its dates reach (the line `bins.yaml`).

## The city's form

Optional. The server then fetches the calendar by itself. Only one kind of form is read: the servlet
`WasteManagementServlet` of "Athos", which several cities use (its address ends in that name). Before you add it,
read on the city's page whether a program may use its form. Without `form` nothing is fetched.

```yaml
form:
  kind: athos
  url: https://waste.example.org/WasteManagementExample/WasteManagementServlet   # without "?" and "#"
  street: Example Street       # as in the city's list; case does not matter
  house_number: 1
  addition: b                  # optional
```

| Field | Meaning |
|---|---|
| `kind` | Required, `athos`. |
| `url` | Required: the form's `https` address, without a user, a query or a fragment. |
| `street`, `house_number` | Required. The street has to be in the city's list. |
| `addition` | Optional. |

Run `./cave apply`. The server asks at once, and then about once a month between 09:00 and 17:00; with 14 days of
dates left or less, once a day. It sends your street and house number to the host of `url` and nowhere else. With
`form`, `cave/bins.yaml` holds your address: `apply` gives it, and its applied copy, mode 0600, and it is in the
backups.

- **What it says.** A success says nothing. A problem shows on "More" and in `./cave status`: the form could not be
  reached, it refused, it is not as expected, the street is not in its list, it gave out no calendar, its calendar
  lacks a bin, or a calendar ends more than a week earlier than the dates before it (then it is not taken). After a
  refusal it is not asked again for a week.
- **Unknown entries.** When a fetched calendar has new entries that fit no bin, one message names their dates. Add
  them to `match` or `ignore` and run `./cave apply`.
- **Running out.** The message about dates running out then comes at 10 days, not 14.
- **One period is asked for.** Where the form offers several periods, only the chosen (or else the first) one is
  asked for: if the next year is a second choice, the dates may run out here although the city has new ones.
- **A shift can be missed:** one that the city publishes after the last monthly fetch is not seen until the next.
- **After a move** the old address's dates give reminders until the first calendar for the new one is taken.
- **A calendar by hand** still works beside the form. One that ends more than a week earlier than the dates the
  server has is not taken; to force it, take `form` out and run `./cave apply`.
  Without `form` the server has the calendar by hand only, so keep `cave/bins.ics` there for that.
  Do not add `form` and a new calendar by hand in the same `apply`: first `form`, then the calendar. Otherwise the
  dates before the new calendar's first one are lost until the form has answered.

## When a calendar is not taken

`apply` warns, says why, keeps the dates it had and applies everything else. A calendar is taken only when it is a
complete calendar file (it ends with `END:VCALENDAR`), is UTF-8, has at most 2 MB, 2,000 entries and 10,000
characters a line, and holds a date from today on for every bin that is not `seasonal`. A link is not followed. Its
dates replace the stored ones from its own first date on (that of any entry; beside `form`, that of its first
collection); earlier ones from today on stay, so a new calendar that begins where the old one ends loses nothing.

An entry with a time whose time zone has a Windows name (such as `W. Europe Standard Time`) counts as one without
a readable date: `apply` counts it and it is no reminder. All-day entries, the usual kind, have no time zone.

## What you get

- The message at `time` on the evening before, to the phone of the helper **Notify: notify action**, and as a
  persistent notification, in the language of the helper **Language of messages and dashboard**. If Home Assistant was down or
  still starting at `time`, it is sent as soon as it can be, until 22:00. During a holiday nothing is sent.
- On the start view and on the wall a line while a collection is today or tomorrow, and on "More" every bin's next
  date and until when the dates reach.
- A message when the dates run out: on the first evening with 14 days or fewer left, and on the last evening.
- `sensor.cave_bins`: the date of the next collection, unknown when none is left. With `form` also the attributes
  `fetched`, `problem` and `unknown_entries`.

A message is lost when the server, or the internet at the moment of sending, is down; the dashboard still shows the
date. Only one message is sent an evening, to one phone, so take it as a reminder, not as a guarantee.
