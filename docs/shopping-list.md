# The shopping list and the day's appointments

Two people keep one list, on both phones and on the wall. The list is Home Assistant's own ([Local to-do](https://www.home-assistant.io/integrations/local_todo/)): no account, no provider, no price. It lives on the server, so in the shop a phone needs the [VPN](phone-and-remote.md#4-access-from-outside-the-fritzbox-vpn). The rules are in [concept section 24](concept.md#24-the-shopping-list-and-the-days-appointments). The [appointments](#7-the-days-appointments-optional) are a second, separate option.

Sections 1 to 5 need no setting of this system: try the list with them for a few weeks first. Section 6 adds it to the dashboards. The names of the buttons are those of the English interface.

## 1. Create the list

1. In Home Assistant: Settings > Devices & services > Add integration > **Local To-do**.
2. Give it a name, such as "Shopping list". Use **Local To-do**, not Home Assistant's older integration "Shopping list". The entity is then `todo.shopping_list` (a German name such as "Einkaufsliste" gives `todo.einkaufsliste`).

## 2. Use it

- **In the sidebar** there is **To-do lists**, with every list, for every user of the home.
- **On Android,** long-press the home screen, choose Widgets, then Home Assistant, and add the to-do list widget. It shows the list and ticks entries; adding opens the app ([Android widgets](https://companion.home-assistant.io/docs/integrations/android-widgets/)).
- **On an iPhone** (iOS 17 or newer), add the Home Assistant widget for a to-do list. It shows 2 to 12 open entries, ticks and adds, but not on the lock screen, and iOS decides when it refreshes, every 15 minutes at best ([iOS widgets](https://companion.home-assistant.io/docs/integrations/ios-widgets/)).
- **Ticked entries** stay until somebody removes them: use the card's "Remove completed items".

"Share" from another app does not put a text on the list.

## 3. The VPN in the shop

Set up the VPN on both phones so that it switches itself on outside the home ([phone and remote](phone-and-remote.md#4-access-from-outside-the-fritzbox-vpn)). Then test in a shop: leave the home Wi-Fi, open the list, add an entry and watch it appear on the other phone. Without a connection the list cannot be relied on. If the VPN does not come on automatically, a cloud list with an app of its own is the better choice, and nothing here needs building.

## 4. Who can see it, and what is kept

- **Everybody who has a login** can see, add, tick and delete everything on every list. Home Assistant has no rights per list. So put no surprise present there, and nothing about health.
- **A note on an entry is shown as Markdown** by Home Assistant's list card, a name as plain text. A picture written into a note is fetched by every device that opens the list, from the address in the note, so that address learns of it. Only somebody with a login can write a note.
- **What is recorded:** not the list. The action that added, renamed or ticked an entry is recorded with its text, as every action of the home is, and kept for up to 90 days.
- **Backups:** the list is in every backup, the encrypted one outside the home included, and an entry you delete stays in the older ones. A restore brings back the list of that day.
- **Nobody is told** of an entry: there is no message.
- **Nothing undoes a delete,** and a power cut while the list is saved can leave half a file. The list then usually loads as **empty** ("Nothing to buy"), and the next entry overwrites what was left. **If the list is suddenly empty after a power cut, add nothing** and restore the backup. The way back for both is the last backup ([restoring a backup](operations.md#restoring-a-backup)); it restores the whole system of that day.

## 5. The trial

After some weeks, ask: **Did both of you use it in the shop?** If not, stop here: the rest only shows the list in more places.

## 6. On the dashboards and the wall

Write `cave/household.yaml` in the state directory:

```yaml
version: 1
shopping: todo.shopping_list
shopping_on_wall: true  # optional; false leaves the wall without the number
```

Then run `sudo -u cave ./cave apply`. A wrong field is named, and nothing changes.

- **The start view** has a card with the number of open entries ("5 to buy", "Nothing to buy"). A tap opens the list's page, `/cave-heating/shopping`.
- **The wall and the neon look** have one chip with the number. A visitor who taps it gets the same page and can read and change the list there. If you do not want that, set `shopping_on_wall: false`; the page can still be opened from the dashboard on that tablet.
- **If the list is not there,** has another name or cannot be read, both say "List not reachable. Look under Settings, Devices & services." Everything else goes on.
- **Without the file** there is none of this.

## 7. The day's appointments (optional)

The phones' own calendars show appointments better, and without the VPN. The only gain here is the display on the wall and the dashboard. It is off until the file names a calendar.

### 7.1 Which calendar

- **A local calendar** (Settings > Devices & services > Add integration > **Local Calendar**) sends and fetches nothing. The phones' own calendars do not know its appointments.
- **An external calendar:** make one for this purpose, which both of you fill and which holds only what may be seen at home. Not the calendar of work or of health. Add it with the integration **Remote calendar** and its address (`.ics`). That way only reading is possible. Google Calendar and CalDAV work too, but need an account's access, which may reach more than this one calendar.

| | What leaves the home | What comes in |
|---|---|---|
| An address | The secret address and the home's IP address, at each fetch: the provider sees that and when it is read | The whole calendar: titles, places, descriptions, past and future |
| Google or CalDAV | The same, and an access that may reach more than this calendar | The calendars chosen |

**The secret address is a password:** whoever has it reads the calendar. Type it into Home Assistant only. It is in Home Assistant's own settings and so in every backup. Never write it into `household.yaml`. If it leaks, make a new one at the provider.

A calendar that `heating.yaml` names for the holiday mode or for public holidays is refused: an invitation would otherwise change the temperatures.

### 7.2 The file

```yaml
version: 1
shopping: todo.shopping_list      # leave out if you only want the appointments
calendars: [calendar.home]        # 1 to 6
appointments_on_wall: none        # or time, or title
```

Then `sudo -u cave ./cave apply`.

- **The start view** gets a card that opens `/cave-heating/appointments`, a list of the week.
- **The system asks the calendars anew** every hour from 06:00 to 22:00, so an appointment made this morning shows up to an hour late, not tomorrow.
- **The wall** shows nothing with `none`. `time` shows "Next at 15:00" or "Next today, all day"; `title` adds the title, cut at 60 characters. A visitor learns from either when somebody goes out.
- **The wall knows only the next appointment** of each calendar. An all-day one can hide a later one, so the chip is absent rather than saying "nothing today". It is also absent while an appointment with a time is running. The page has them all.
- **If a calendar cannot be reached,** the card on the start view says "Calendar not reachable."
- **No reminder** comes from this system; the phones do that.

### 7.3 Who can see it

Everybody with a login sees every appointment, on this page and on Home Assistant's own calendar page, and can change a local calendar. The page can be opened from the dashboard on the wall tablet even with `none`. Home Assistant sends every state, the title of the current or next appointment among it, to every logged-in browser: `time` keeps the title off the screen, not out of the browser. The recorder keeps nothing of a calendar.
