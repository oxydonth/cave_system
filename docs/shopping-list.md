# The shopping list

Two people keep one list, on both phones and on the wall. The list is Home Assistant's own ([Local to-do](https://www.home-assistant.io/integrations/local_todo/)): no account, no provider, no price. It lives on the server, so in the shop a phone needs the [VPN](phone-and-remote.md#4-access-from-outside-the-fritzbox-vpn). The rules are in [concept section 24](concept.md#24-the-shopping-list).

Sections 1 to 5 need no setting of this system: try the list with them for a few weeks first. Section 6 adds it to the dashboards. The names of the buttons are those of the English interface.

## 1. Create the list

1. In Home Assistant: Settings > Devices & services > Add integration > **Local To-do**.
2. Give it a name, such as "Shopping list". The entity is then `todo.shopping_list` (a German name such as "Einkaufsliste" gives `todo.einkaufsliste`).

## 2. Use it

- **In the sidebar** there is **To-do lists**, with every list, for every user of the home.
- **On Android,** long-press the home screen, choose Widgets, then Home Assistant, and add the to-do list widget. It shows the list and ticks entries; adding opens the app ([Android widgets](https://companion.home-assistant.io/docs/integrations/android-widgets/)).
- **On an iPhone** (iOS 17 or newer), add the Home Assistant widget for a to-do list. It shows 2 to 12 open entries, ticks and adds, but not on the lock screen, and iOS decides when it refreshes, every 15 minutes at best ([iOS widgets](https://companion.home-assistant.io/docs/integrations/ios-widgets/)).
- **Ticked entries** stay until somebody removes them: use the card's "Remove completed items".

"Share" from another app does not put a text on the list.

## 3. The VPN in the shop

Set up the VPN on both phones so that it switches itself on outside the home ([phone and remote](phone-and-remote.md#4-access-from-outside-the-fritzbox-vpn)). Then test in a shop: leave the home Wi-Fi, open the list, add an entry and watch it appear on the other phone. Without a connection the list cannot be relied on. If the VPN does not switch itself on by itself, a cloud list with an app of its own is the better choice, and nothing here needs building.

## 4. Who can see it, and what is kept

- **Everybody who has a login** can see, add, tick and delete everything on every list. Home Assistant has no rights per list. So put no surprise present there, and nothing about health.
- **A note on an entry is shown as Markdown** by Home Assistant's list card, a name as plain text. Only somebody with a login can write one.
- **What is recorded:** not the list. The action that added, renamed or ticked an entry is recorded with its text, as every action of the home is, and kept for up to 90 days.
- **Backups:** the list is in every backup, the encrypted one outside the home included, and an entry you delete stays in the older ones. A restore brings back the list of that day.
- **Nobody is told** of an entry: there is no message.
- **Nothing undoes a delete,** and a power cut while the list is saved can leave half a file, so that the list no longer loads. The way back for both is the last backup ([restoring a backup](operations.md#restoring-a-backup)); it restores the whole system of that day.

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
