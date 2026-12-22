# Bin days

The evening before a collection, one message names the bins that go out ("Tomorrow: paper, organic."), and the
dashboard shows the next collection (concept section 21). The dates come from the calendar file that your city
offers for your address. A home without `cave/bins.yaml` has none of this.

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
| `time` | Optional, default `"17:00"`. |

An entry belongs to the bin whose `match` its title begins with, followed by the end of the title or something that
is no letter; case does not matter, and the longest `match` wins. `ignore` wins over `match`. `apply` says how many
dates of which bin the calendar holds, the first and the last, and the date of every entry that fits nothing (never
its text, which could hold the address). Open the file to see what that entry is, then add it to `match` or `ignore`.

After a change of `match`, `seasonal` or the bins, keep the calendar there and run `./cave apply`: without
`cave/bins.ics` the new setting has no dates until you fetch it again.

You may delete `cave/bins.ics` once `./cave status` shows until when its dates reach (the line `bins.yaml`).

## When a calendar is not taken

`apply` warns, says why, keeps the dates it had and applies everything else. A calendar is taken only when it is a
complete calendar file (it ends with `END:VCALENDAR`), is UTF-8, has at most 2 MB, 2,000 entries and 10,000
characters a line, and holds a date from today on for every bin that is not `seasonal`. A link is not followed. Its
dates replace the stored ones from its own first date on (that of any entry); earlier ones from today on stay, so a new calendar that
begins where the old one ends loses nothing.

An entry with a time whose time zone has a Windows name (such as `W. Europe Standard Time`) counts as one without
a readable date: `apply` counts it and it is no reminder. All-day entries, the usual kind, have no time zone.

## What you get

- The message at `time` on the evening before, to the phone of the helper **Notify: notify action**, and as a
  persistent notification, in the language of the helper **Notify: message language**. If Home Assistant was down or
  still starting at `time`, it is sent as soon as it can be, until 22:00. During a holiday nothing is sent.
- On the start view and on the wall a line while a collection is today or tomorrow, and on "More" every bin's next
  date and until when the dates reach.
- A message when the dates run out: on the first evening with 14 days or fewer left, and on the last evening.
- `sensor.cave_bins`: the date of the next collection, unknown when none is left.

A message is lost when the server, or the internet at the moment of sending, is down; the dashboard still shows the
date. Only one message is sent an evening, to one phone, so take it as a reminder, not as a guarantee.
