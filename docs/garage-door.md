# The garage door

> **Deprecated for the moment (the owner's decision of 28 December 2026).** The garage door is not
> developed further, and we advise against connecting a real door now. It was never tried on one.
> The code stays and its tests go on running, so that it can be taken up again. Improvements to the
> other integrations leave it out, except in the files it shares with them, which tests hold
> identical. A home with a `cave/garage.yaml` keeps what it has, including the known shortcomings
> [below](#what-to-know-afterwards), which are not being fixed for now.

This guide takes a Hörmann SupraMatic E of series 2, a Shelly 1 Gen4 and a reed contact from the
table to a door that opens when you come home. It is optional: a home without
`cave/garage.yaml` has nothing of the garage door. Why the system behaves as it does is in
[concept section 13](concept.md#13-garage-door), the rules G1 to G9 are in
[13.3](concept.md#133-rules), and the reference for the file, the entities and the messages is
[custom_components/cave_garage/README.md](../custom_components/cave_garage/README.md).

Do the parts in order. The order is chosen so that at no step can something move the door that
you did not start yourself, in sight of the door: the Shelly is set up and tried before it touches
the opener; it is wired with the opener's plug pulled; it reaches Home Assistant only once its
settings are proven; the system can move the door only after the checklist; and it moves the door
by itself only after you switch arrival opening on, last.

**Sources.** Every statement about the opener, the Shelly and the contact names its source in
square brackets, for example [H2 3.7.2] for section 3.7.2 of Hörmann's manual; the list is at
the [end](#sources). What no source settles is marked **not confirmed**: you find it out on your
door, and the [checklist](hardware-acceptance.md#7-the-garage-door) has a line for it. Your opener's
paper manual wins over this guide wherever they differ: check its document number first (part 1).
The quotes from Hörmann are in German, as your manual is.

**What you are doing to the opener.** Hörmann wants installation and maintenance done by a
competent person ("Sachkundige", as EN 12635 defines one) and mains connections by an
electrician [H2 2.3, 2.4, 3.6]; Shelly says the same of connecting its device to the mains
[SG]. This guide stays on the opener's 24 V side and touches no mains. Hörmann's warranty and
product liability do not cover modifications it did not approve or an installation against its
instructions [H2 11]. Decide that knowingly.

## 1. What to have, and whether the door has a light barrier

| Item | Why | Source |
|---|---|---|
| The opener's paper manual | Its document number is on the cover. This guide follows **TR10A039-F RE / 06.2010**, the manual of the SupraMatic of series 2 with its internal receiver. If yours has another number, its terminal pictures win | [H2] |
| The Shelly 1 Gen4 | Its relay contact is potential-free: it only connects its two terminals I and O, like a push-button | [SG], [SKB] |
| A reed contact (here a QWORK MC-38) and its magnet | Says whether the door is closed | [MC] |
| Wire | Hörmann's terminals take 0.5 to 2.5 mm² [H2 3.6.1]. The Shelly's printed guide gives 0.5 to 4 mm² in its current edition [SG] and 0.2 to 2.5 mm² in an edition of 2025 [SG-2025]; the edition in your box wins. A solid conductor of 0.8 mm diameter is about 0.5 mm² (0.4 mm × 0.4 mm × π, arithmetic, not a quote): measure your red single-core wire with a caliper, and do not put a thinner one into the opener. Shelly recommends solid wire, or stranded wire with ferrules [SG-2025] | as named |
| Tape or labels | Your wire is all red. Mark the end of each wire before you connect it: the supply has a polarity (part 4) | — |
| A multimeter | DC volts and continuity | — |
| A power supply for the table | **12 V DC stabilised** on the Shelly's `12V` terminal, or **24 to 48 V DC** on its `+` terminal, the ground on `Ʇ` in both cases [SG-2025 figures 2 and 3]. Without one, see part 3 | [SG] |
| A non-magnetic spacer, about 5 mm (plastic or wood) | Goes under the magnet on a steel door (part 5) | [UTC] |
| A small surface-mounted box for the Shelly | The Shelly is for indoor use only, away from dirt and moisture, at −20 °C to 40 °C [SG]. Do not put it inside the opener's housing | [SG] |
| Lever connectors (for example WAGO 221) | The opener's 0 V goes to the Shelly and to the contact. Hörmann's terminals take several wires ("Alle Anschlussklemmen sind mehrfach belegbar") [H2 3.6.1]; the Shelly's do not ("Do not connect multiple wires into a single terminal") [SG-2025]. So the split is made in a connector | as named |
| A second person | Watches the door whenever an impulse is tried | [H2 4, 8] |

**Does the door have a light barrier?** Hörmann's light barrier EL 101 is a pair of small boxes,
a sender (TX) and a receiver (RX), one on each side of the door opening, each wired to the
opener [H2 1.5, Bild 13]. On the opener it is plugged into the upper pair of plugs, marked
with the light barrier's symbol, the one above the push-button's pair [H2 Bild 9, Bild 13]; you
see that pair in part 4, with the plug pulled. If you find neither the boxes nor wires on that
pair, assume **no light barrier**. The opener's menu 4 shows whether one is set up [H2 7.4], but
it is a special menu ("Sondermenü", only to be changed when needed [H2 4.1]), and there the key
PRG held long enough activates a parameter [H2 7.2]: do not go into it for this.

What follows from the answer (rule [G9](concept.md#133-rules)):

- **Without a light barrier**, which is how this guide and your home start: `light_barrier: false`.
  The card offers **Open** only, never **Close**; a command opens only while a phone named in
  `phones` is at home; the phone at home and the arrival are taken only from the FRITZ!Box's
  tracker of a phone or the helper for the phone app's Wi-Fi connection (part 8); and arrival
  opening needs your acceptance in the file (`accept_without_light_barrier: true`).
- **With a light barrier**, and only once the checklist has verified it on the door (an obstacle
  in its beam stops the door and sends it back to open [H2 3.7.7]): closing is offered, and the
  phone's location may be the arrival. That is a later change of `cave/garage.yaml`, not part of
  this guide.

**What Hörmann says about operating the door without seeing it.** For starting up and for
operation, in the same words:

> Verfügt die Toranlage nur über eine Sicherheitseinrichtung, dann betreiben Sie den
> Garagentor-Antrieb nur, wenn Sie den Bewegungsbereich des Tores einsehen können. Überwachen Sie
> den Torlauf, bis das Tor die Endlage erreicht hat. [H2 4, 8]

For the remote: "Sie müssen den Handsender generell mit Sichtkontakt zum Tor bedienen, wenn
dieses nur über eine Sicherheitseinrichtung verfügt!" [H2 5]. Fixed controls such as a
push-button go "in Sichtweite des Tores, aber entfernt von sich bewegenden Teilen", at least
1.5 m high [H2 3.3]. A door in a public area that has only one protective device, for example the
force limit, may only be operated under supervision ("nur unter Aufsicht") [H2 2.1]. The force
limit is a safety function of the opener [H2 2.8]; a light barrier [H2 3.7.7], a closing-edge
safety [H2 3.7.9] and a wicket-door contact [H2 3.7.8] are the safety devices the manual connects
to it. So the manual ties operation out of sight to the door having more than one safety device;
it does not say "light barrier" in these sentences. Concept rule G9 reads this as requiring a
light barrier, and a closing-edge safety would be the other device the manual offers. The
manual names the standards EN 12453 (the forces that must be kept when the force limit's
settings are changed) [H2 7.6.1, 7.8.1], EN 13241-1, EN 12604 and EN 12635 [H2 2.1, 2.3, 3.1];
none of these standards was read for this guide, so it says nothing about what they require.

This system follows rule G9: without a light barrier it never closes the door, and opening by
command is meant for a person who sees the door (the card says so). The **arrival rule opens the
door when nobody may be looking**, which goes beyond the sentences above; you accepted that on
30 November 2026 ([concept 13.3](concept.md#133-rules), the paragraph after the table), and the
file asks for it again (`accept_without_light_barrier`).

## 2. The Wi-Fi in the garage

The Shelly uses the 2.4 GHz band only (2401 to 2483 MHz) [SKB]; your FRITZ!Box has to offer it.
Shelly gives a range of up to 30 m indoors, "depending on local conditions" [SKB]; a steel door
and concrete walls are such conditions.

1. Stand where the Shelly will hang, near the opener, with your phone on the home Wi-Fi, and
   look at its signal there and with the door closed. This is only a first look: a phone is not
   the Shelly.
2. The real number comes in part 3: once the Shelly is on the Wi-Fi, its page shows the
   signal strength (**Settings**, **Device settings**, **Device name**: "the Wi-Fi it's connected
   to, and the Wi-Fi RSSI" [SWI]). Write it down at the Shelly's final place (checklist).

No Shelly source says which RSSI is enough. While the Shelly is unreachable the system opens
nothing, neither by command nor on arrival (rule [G5](concept.md#133-rules)), and after it is
back it waits one travel time ([G6](concept.md#133-rules)). A weak signal therefore costs you
openings, not safety; the checklist records how often it drops.

## 3. Set the Shelly up on the table

**Before the Shelly touches the opener.** Its relay is connected to nothing, so whatever it does,
no door moves. Power it from the table supply of part 1: with 12 V stabilised, `+` to the
Shelly's `12V` and the ground to `Ʇ`; with 24 to 48 V, `+` to `+` and the ground to `Ʇ`
[SG-2025 figures 2 and 3]. On the Shelly's row of terminals `O  I  SW  12V  L  N`, the terminal
`L` is also `Ʇ` (ground) and `N` is also `+` (24 to 48 V) [SG-2025 figure 1 and its legend]. Leave `I` and `O`
empty.

*Without a table supply* you can power it from the opener instead, after part 4.2's measurement:
only the two supply wires (terminal 5 to `+`, terminal 20 to `Ʇ`), with the plug pulled while you
connect them, and `I` and `O` empty. The relay is then still connected to nothing.

With either supply, connect the reed contact now, between `SW` and `Ʇ` ("Connect the switch to
the SW terminal and the GND wire" [SG-2025]): you will try it below. It cannot move the door:
`I` and `O` are free, and the try-out proves that the input does not switch the relay.

**Do not add the Shelly to Home Assistant yet.** Home Assistant can discover Shelly devices by
itself and list them under **Discovered** [HA-SHELLY]. If it appears there, leave it, or choose
**Ignore**. Nothing in the system can move the door before part 6, but the Shelly's own switch
entity would be a button on the opener's input as soon as it is wired.

### 3.1 The settings

| # | Where | Set | Why | Source |
|---|---|---|---|---|
| 1 | Hold the Shelly's button for **5 seconds** (not 10: that is a factory reset). Its LED blinks ½ s on, ½ s off | The access point and Bluetooth come on | You reach the page through the access point | [SKB] |
| 2 | Join the Wi-Fi network `Shelly1G4-XXXXXXXXXXXX`, open `http://192.168.33.1` | | The Shelly's own page | [SG], [SKB] |
| 3 | **Settings**, **Network settings**, **Wi-Fi** | Wi-Fi 1: your home network and its password. Wi-Fi 2: off | Home Assistant reaches it on the home network | [SWI] |
| 4 | In the FRITZ!Box | Give the Shelly a fixed address, as [install.md](install.md#2-give-the-server-a-fixed-address) does for the server | Home Assistant reaches the Shelly at the address it was set up with | — |
| 5 | **Settings**, **Device settings**, **Device name** | `Garage`, if the page lets you set it there (the web guide lists the item but describes only what it shows) | Home Assistant names the entities after the device's name: `switch.garage` and `binary_sensor.garage_input_0`. Without a name it uses the device's ID. Give the input and the output **no** name of their own: a channel name is added to the entities' names | [HA-SHELLY], [SWI] |
| 6 | **Settings**, **Device settings**, **Firmware** | Check for an update and install it (the Shelly restarts). It needs the internet | Shelly makes updates the user's responsibility | [SWI], [SG-2025] |
| 7 | **Settings**, **Device settings**, **Authentication** | On, with a password from your password manager. The user name is always `admin` | Everything but the device's description is then protected | [SWI], [API-AUTH] |
| 8 | **Settings**, **Connectivity**, **Cloud** | Off. It is **on** by default | Home Assistant talks to the Shelly directly; no cloud is needed | [SWI], [HA-SHELLY] |
| 9 | **Settings**, **Network settings**, **Bluetooth** | Off. It is on by default. If your firmware offers only "RPC" there, switch that off: since firmware 2.0.0 only control over Bluetooth can be switched, and scanning starts by itself when something needs it | Rule G7: no control over Bluetooth | [SWI], [API-BLE] |
| 10 | The menu item **Matter** | "Enable" not ticked. Matter is the device's default profile | Rule G7: no control over Matter | [SWI], [SKB] |
| 11 | The menu item **Zigbee** | Off; it is off by default. Do not press the button 5 times: that switches the Shelly to Zigbee | | [SWI], [SKB] |
| 12 | **Settings**, **Connectivity**: **MQTT**, **Outbound Websocket**, **Local network messaging**, **RPC over UDP**; the menu item **KNX** | Off or empty. MQTT and the outbound WebSocket are off by default; for the others Shelly states no default | Each is a way to give the relay a command past the system | [SWI] |
| 13 | **Actions**, **Schedules**, **Scripts**, **Components** | All empty | Rule G7: nothing switches the relay of its own | [SWI] |
| 14 | Home page, the input, **Input/output settings** | Input mode **Switch** (not Button). **Invert** off. **Factory reset** (from the input) off. **Enable** ticked | Home Assistant creates the contact's sensor only for a switch input [HA-SHELLY]; an inverted input reads every state the wrong way round (G7 (3)); a door that opens and closes toggles the input | [SWI], [API-IN] |
| 15 | Home page, the output, **Input/output settings** | Output type **Detached Switch**: "The input becomes detached (separated) from the output and doesn't have an effect on it" | Otherwise the contact would switch the relay and so the opener (G7 (4)) | [SWI], [API-SW] (`in_mode: detached`) |
| 16 | The same page, **Action on power on** | **Turn OFF**. Never Turn ON, Restore last known state, or Current state of the switch | Otherwise a power cut gives the opener an impulse the system never sees (G7 (1), (2)) | [SWI], [API-SW] (`initial_state: off`) |
| 17 | **Timers**, in the main menu | **Auto off** on, after **1** second. **Auto on** off | Auto off ends the impulse even when Home Assistant cannot (G7 (5)); auto on would switch the relay on again after every off (G7 (6)) | [SWI], [API-SW] |
| 18 | The output, **Lock inputs** | Off | Shelly does not say whether a locked input still reports its state; the contact has to | [SWI], [API-SW] (`in_locked`) |
| 19 | Last, once the Shelly answers at its home address: **Settings**, **Network settings**, **Access point and Range Extender** | "Enable access point" not ticked; range extender off. The access point is an **open** network by default | Shelly recommends switching it off or protecting it; rule G7 | [SWI], [SG-2025], [SKB] |

**Never reset the Shelly while it is wired to the opener.** A factory reset, with the button held
10 seconds or from the page, puts every setting back to the default [SKB], [SWI], and Shelly's
pages do not say what the defaults of the input, the output type, the action on power-on and the
timers are. Treat a reset as something that can make the relay follow the contact and hold the
opener's input. After any reset, disconnect `I` and `O`, and do this part again.

### 3.2 Try it on the table

Put the multimeter on continuity across `I` and `O`: it beeps while the relay is closed. The
Shelly's settings are not shown in Home Assistant at all, so this is the only place they are
proven (concept [13.3, G7](concept.md#133-rules)); each line is a box of the checklist.

1. **Auto off.** Switch the output on in the Shelly's page. The meter beeps for about a second
   and stops, and the page shows the output off again.
2. **No auto on.** Wait a minute. The output stays off.
3. **Detached, and the contact's direction.** Move the magnet to the contact and away. The input
   on the page changes; the output does **not**, and the meter stays silent. With the magnet at
   the contact the input must read **on**; if it reads off, the contact is of the other kind
   (part 5) and is not used.
4. **Off when power returns.** Switch the output off, unplug the supply, wait ten seconds, plug it
   in. The output is off and the meter silent. Do it again with the magnet at the contact (input
   on): still off.
5. **Off after a restart.** **Settings**, **Device settings**, **Reboot**: afterwards the output is
   off.
6. **The page asks for the password**, in a private browser window.
7. Record the Shelly's answers for the simulator now, while it is on your Wi-Fi and not yet wired:
   [hardware-acceptance.md](hardware-acceptance.md#recording-the-shelly-1-gen4-of-the-garage-door).

If a line does not hold, stop and correct the setting; do not go on to part 4.

## 4. Pull the plug and wire the opener

### 4.1 Before you touch it

Do these with the door as it is, before you change anything:

- **The force limit.** Hörmann's own test: hold the door with both hands while it closes; it must
  stop and run back ("Die Toranlage muss anhalten und den Sicherheitsrücklauf einleiten"); while it
  opens, it must switch off and stop [H2 8.2]. If it does not, **stop here**: Hörmann says to have
  a competent person check it at once [H2 8.2]. Without a light barrier this force limit is all
  that protects a person or a car from a door the system moved
  ([concept 13.2](concept.md#132-what-the-system-can-know)).
- **The lock.** Hörmann wants the door's mechanical locks that the opener does not need put out
  of operation, "insbesondere die Verriegelungsmechanismen des Torschlosses" [H2 3.1], and for
  an up-and-over door: "Setzen Sie die mechanischen Tor-Verriegelungen am Schwingtor außer
  Betrieb" [H2 3.3]. If the door can still be locked by its handle, the system will send an
  impulse to a locked door; it then raises a problem ([G2](concept.md#133-rules)), but the
  opener has pushed against the lock first.
- **Automatic closing stays off.** The opener's menu 3 closes the door by itself after a time;
  it can only be switched on with a safety device in menu 4 [H2 7.3]. Leave it off
  ([concept 13.1](concept.md#131-hardware-and-path)), and change no other menu.

### 4.2 Find your board, and measure

1. **Pull the opener's mains plug** ("Ziehen Sie vor allen Arbeiten am Antrieb den Netzstecker"
   [H2 3.6]). If an emergency battery HNA 18 is fitted, **unplug it too**: otherwise the door can
   move although the mains plug is out ("unerwartete Torfahrt") [H2 3.7.12, 9]. Make sure nobody
   plugs it in while you work [H2 9]: hang a note on the plug.
2. Take off the plug cover ("Steckerabdeckung") to reach the terminals [H2 3.6.1]. Do not open the
   housing beyond that. Never put mains voltage on the control terminals: "Fremdspannung an den
   Anschlussklemmen der Steuerung führt zur Zerstörung der Elektronik" [H2 3.6].
3. **Compare with Bild 9, picture 3** of the series 2 manual [H2 Bild 9]: two pairs of plugs, a
   black one marked `−` and a white one marked `+` in each pair; the upper pair carries the light
   barrier's symbol, the lower pair a push-button's symbol; below them a block of four terminals
   **22, 5, 21, 20**, in the picture with the external receiver's wires (yellow, brown, white,
   green). If you see a long row of numbered terminals instead, among them 12, 13, 14, 15, 17, 20
   and 21, you have the board of the older SupraMatic E/P (manual TR10A013-A), whose section 3.4
   connects buttons and switches to these [H1 3.3.3, 3.4]. **If it matches neither, stop**: do
   not guess at a board you cannot identify.
4. Look where your existing wall button is connected, if there is one: on the push-button pair
   (series 2: "Ein oder mehrere Taster mit Schließerkontakten (potentialfrei) … können parallel
   angeschlossen werden" [H2 3.7.2, Bild 11]), or on 21 and 20 (the older board [H1 3.4.1]).
5. **Measure terminal 5 against 20**, with the opener plugged in for this measurement only,
   probes on these two terminals, nothing else touched: red probe on 5, black on 20. A voltage
   can only be measured with the plug in, which Hörmann's rule to pull the plug before all work
   [H2 3.6] does not foresee; the terminals carry 24 V DC safety extra-low voltage [H2 13.1] and
   the mains parts stay behind the closed housing. A probe that bridges two terminals can short
   the supply or give an impulse, so the door is closed and someone watches it. If you would rather not measure live,
   skip this step and power the Shelly from its own supply.
   - The older manual: "an der Klemme 5 eine Spannung von ca. + 24 V DC (gegen die Klemme 20 =
     0 V) …, wobei der insgesamt entnommene Strom an der Klemmen 5 max. 100 mA betragen darf"
     [H1 3.4.3, Hinweis].
   - The series 2 manual says only that the control lines carry 24 V DC [H2 3.6], that external
     devices are connected at 24 V DC safety extra-low voltage [H2 13.1], and that "Das gesamte
     Zubehör darf den Antrieb mit max. 250 mA belasten" [H2 3.7]. Its picture puts the external
     receiver's brown wire on terminal 5 [H2 Bild 9]. **The voltage at terminal 5 of series 2,
     and that 5 is a supply output at all, is not confirmed** by its manual.
   - The Shelly's direct-current range **begins at 24 V** (24 to 48 V) [SG], [SKB]. "About 24 V"
     is at that edge.
   - **Decision.** A steady reading of **24 V or more**: the Shelly may be powered from 5 and 20.
     **Less**, or a reading that jumps: power it from its own supply (the one of part 3; the
     relay's wiring below stays the same). Measure again with the Shelly connected, and apply
     the same rule to that reading: below 24 V, or jumping, the Shelly gets its own supply. The
     checklist asks for that value.
   - The current: the Shelly draws less than 1 W [SG], [SKB] (the 2025 edition said 1.2 W
     [SG-2025]); 1.2 W at 24 V is 50 mA (arithmetic). That is within the 250 mA of series 2
     [H2 3.7], which all accessories share: an illuminated wall button and an external receiver
     count too.
6. **Pull the plug again** (and the battery) before you wire.

### 4.3 The terminals

| # | From | To | What it is | Source |
|---|---|---|---|---|
| 1 | Opener **5** | Shelly **N / +** | Supply + (only after the decision above) | [SG-2025 figure 2], [H1 3.4.3] |
| 2 | Opener **20** (0 V) | a lever connector, from there to Shelly **L / Ʇ** | Supply ground | [SG-2025 figure 2], [H1 3.4.1] ("Klemme 20 (0 V)") |
| 3 | The same lever connector | the reed contact's first wire | The contact against ground | [SG-2025] |
| 4 | The reed contact's second wire | Shelly **SW** | The contact's input | [SG-2025] |
| 5 | Shelly **I** and **O** | **The push-button pair** of the series 2 board (the plugs marked with the push-button's symbol), in parallel with any wall button already there | The impulse: the relay is a potential-free contact, like the button the manual connects there | [H2 3.7.2, Bild 11], [SG] |
| — | Shelly **12V** | nothing | Only for a 12 V supply | [SG-2025 figure 3] |

Notes:

- **Which way round `I` and `O` go** on the push-button pair does not matter for a plain contact,
  which only connects its two terminals; the pair itself is marked `−` and `+` because an
  illuminated button (IT 1b) takes its light from it [H2 Bild 11]. The voltage across `I` and `O`
  must not exceed 30 V DC [SG-2025], [SG] (switching rating 30 V DC).
- **The supply has a polarity**: `+` to `N / +`, ground to `L / Ʇ` [SG-2025 figure 2]. Shelly's
  documents do not say whether the device survives it reversed. With one colour of wire, the
  labels of part 1 decide: check twice.
- **Terminals 21 and 20 instead of the push-button pair: not confirmed for series 2.** In the
  older manual 21 is the impulse input and 20 its 0 V [H1 3.4.1]. In the series 2 manual the
  block 22, 5, 21, 20 is where the external radio receiver's plug goes, and the first channel of
  such a receiver always works as impulse [H2 3.7.1, Bild 9]; it does not say which terminal that
  channel uses. A hobbyist reports a Shelly on 21 and 20 of a SupraMatic E2 [DANE]; that is not
  Hörmann's documentation. Use the push-button pair unless your board offers no other way, and
  then try 21 and 20 in the checklist's first impulse, with someone watching.
- **An IT 3b** (a wall panel with a key that locks the controls) uses the same pair [H2 Bild 12].
  While its lock is on, the opener refuses every command and shows "Fahrbefehl ist nicht möglich"
  ("Der Antrieb wurde für die Bedienelemente gesperrt") [H2 3.7.6, 14.1]. The system then sees a
  command that did nothing, and raises a problem.
- Lay the low-voltage wires apart from 230 V cables ("in einem getrennten Installationssystem")
  [H2 3.6], away from the arm, rail and springs.
- The MC-38's own leads are thinner than Hörmann's minimum: extend them in lever connectors, and
  never put them into an opener terminal.

Put the plug cover back, then plug the opener in (and the battery). **Nothing moves**: the
Shelly starts with its relay off (part 3.2, line 4). Look at the Shelly's page: the output is
off, and the input reads on with the door closed.

## 5. The contact

**It fails to the safe side** ([concept 13.1](concept.md#131-hardware-and-path)): its circuit is
closed only while the door is closed, so a broken wire reads as not closed, and the Shelly's
input stays not inverted. The MC-38 sheet says "normally closed (switch and magnet are together
when the switch is closed)", which is this kind, but on its second page it describes a normally
closed reed as one that **opens** when the magnet comes [MC]. The sheet contradicts itself, and it
is a distributor's, not QWORK's; QWORK publishes none that was found. So the direction is
**not confirmed** by any source: part 3.2, line 3, decides it with a meter, and only a contact
that is closed while the magnet is at it is used. The MC-38 has no polarity [MC].

**The gap.** The sheet gives an operating distance of "more than 15 mm, less than 25 mm" [MC].
On a steel door the switching distance is about half of that on a non-magnetic surface, and for
safety the gap should be only 25 % of the stated distance; a spacer, if only one, goes under the
magnet [UTC]. 25 % of 15 mm is about 4 mm (arithmetic).

1. Contact on the lintel or the frame, magnet on the door, the marks on both facing each other;
   the magnet on the 5 mm spacer on the steel [UTC].
2. Aim for a gap of 4 to 5 mm with the door closed.
3. Before you fix it: with the door closed, the Shelly's input reads on. Open the door by hand or
   with the remote, someone watching, and note how far it has moved when the input turns off.
   The system counts only a completely closed door as closed
   ([concept 13.2](concept.md#132-what-the-system-can-know)): place the contact so that it
   opens as early in the door's travel as you can.
4. With the door closed, loosen one of the contact's wires in its connector: the input reads
   off. Connect it again.

## 6. Add the Shelly to Home Assistant, describe the door, apply

Until now the Shelly was reached only through its own page. Now Home Assistant gets it.

**Add the Shelly.** **Settings**, **Devices & services**, **Add integration**, **Shelly**, and
its address [HA-SHELLY]; a Shelly with a password is set up with it (the device tests do this,
[devices.md](devices.md#shelly-1-gen4-garage-door)). If it was listed
under Discovered, use that entry. Check the entities: `switch.garage` (the relay) and
`binary_sensor.garage_input_0` (the contact, `on` while the door is closed). If they are named
differently, the device has no name or a channel has one (part 3.1, line 5): use the IDs you
see in the file below. An input of the type button would give `event.garage_input` and no
sensor [HA-SHELLY]; then line 14 of part 3.1 is wrong.

**`switch.garage` is a button on your door.** Switching it on gives the opener an impulse, past
every rule of this system (which then raises a problem: "The Shelly's relay switched on without
a command from this system …"). Use only the door's card. Once the door is applied below,
`cave_garage` hides the relay itself, so that dashboards Home Assistant generates do not show it
(its settings then show **Visible** off; leave it so); a relay you hid before stays hidden. Expose
neither it nor `cover.cave_garage_door` to a voice assistant. Home Assistant's Shelly integration loads
Home Assistant's Bluetooth support; on a server whose container cannot use Bluetooth the log
shows a Bluetooth `PermissionError` (seen on the live server and accepted): the door does not
use Bluetooth.

**Describe the door.** On the server, as the service user:

```sh
sudo -u cave editor /var/lib/cave/homeassistant/cave/garage.yaml
```

Without the arrival rule yet, and with the phone from part 8 (the FRITZ!Box's tracker, which
[phone-and-remote.md](phone-and-remote.md#33-enable-the-phones-tracker) set up for the heating):

```yaml
version: 1
relay: switch.garage
contact: binary_sensor.garage_input_0
light_barrier: false
phones:
  - device_tracker.max_phone
```

`travel_time` stays at its default of 60 seconds: the opener ends every run after about 60
seconds by itself ("integrierte Laufzeitbegrenzung von ca. 60 Sek.") [H2 13.1], so no run takes
longer. A shorter value than the door's real travel is unsafe; a longer one only makes the
system wait longer ([README](../custom_components/cave_garage/README.md#the-file-cavegarageyaml)).

```sh
cd /opt/cave
sudo -u cave ./cave apply
```

`apply` validates the file, names every error by its field and changes nothing while it is
invalid; then it stores the applied copy, generates the door's card on the heating dashboard and
reloads `cave_garage`. After the reload the door takes no impulse for one travel time
([G6](concept.md#133-rules)). The card **Garage door** shows the door's state, **Open** behind a
confirmation, **Clear problem**, and why a command was refused
([dashboard-and-notifications.md](dashboard-and-notifications.md)).

From here on a person can open the door from the card, under the rules. Nothing opens it by
itself: there is no `arrival` block yet.

## 7. The checklist

Work through [the garage door's checklist](hardware-acceptance.md#7-the-garage-door) now,
except its last part (arrival), which comes after part 8. It is where every rule meets the real
door, and where what this guide marks as not confirmed is found out.

## 8. The phone for the arrival rule

The arrival rule ([concept 13.4](concept.md#134-the-arrival-rule)) opens the door once when the
arrival entity changes to home after the running system saw it away for at least 10 minutes,
every condition is on and was reported after you left, the door is closed and has no problem,
and the rule has not opened in the last 30 minutes. Without a light barrier, the arrival entity
and the phones in `phones` can be only these two kinds:

**The FRITZ!Box's tracker of the phone.** `device_tracker.<name>`, from FRITZ!Box Tools, whose
source is the router. It needs FRITZ!Box Tools, which first-run setup adds only if `.env` has the
FRITZ!Box login and the box accepted it ([install.md](install.md#the-fritzbox-user)); the
phone's fixed Wi-Fi address; and the tracker enabled
([phone-and-remote.md, part 3](phone-and-remote.md#3-presence-setting-the-heating-back-when-nobody-is-home)).
Nothing on the phone. The FRITZ!Box is asked every 30 seconds
([concept 13.4](concept.md#134-the-arrival-rule)), and FRITZ!Box Tools' option **consider home**
keeps a phone at home for a while after it left. Whether the FRITZ!Box counts a phone connected
through its VPN as at home is a line of the checklist.

**The helper for the phone app's Wi-Fi connection.** The app's sensor for the Wi-Fi network:
on Android **Wi-Fi Connection**, `sensor.<phone>_wifi_connection` (the network's name), on iOS
**SSID**, `sensor.<phone>_ssid`, of which the documentation says "When off Wi-Fi, this sensor will
report Not Connected" [HA-APP]. Most Android sensors are off until you switch them on in the app: **Settings**,
**Companion app**, **Manage sensors** [HA-APP]. Then, in Home Assistant, **Settings**,
**Devices & services**, **Helpers**, **Create helper**, **Template**, **Binary sensor**, with a
state template that names that one sensor and nothing else, your network's name in place of
`Home`:

```jinja
{{ is_state('sensor.pixel_8_wifi_connection', 'Home') }}
```

The system checks every time it asks that the helper is exactly this; any other entity counts as
not at home and gets a repair notice naming it
([README](../custom_components/cave_garage/README.md#the-file-cavegarageyaml)).

**What each depends on.** The tracker depends on the FRITZ!Box alone. The helper depends on the
app getting its report through: when the phone leaves the Wi-Fi without the VPN, the app cannot
reach the server, and a report that fails is not sent again unless the value changes
([concept 13.4](concept.md#134-the-arrival-rule), the Android app's source). This guide reads
that to mean, **not confirmed** on a phone: without the VPN connected while away, the helper may
still say home after you left, so the running system never sees you away and the arrival does
not open, and the helper keeps counting you as at home for a command. The tracker does not have
this weakness. Use the tracker as the arrival and in `phones` unless the checklist shows the
helper working on your phone.

**The condition: the car.** The arrival needs at least one condition entity, on and reported
after you left. On Android: **Android Auto**, `binary_sensor.<phone>_android_auto`, "if the device
is connected to Android Auto" [HA-APP], switched on under **Manage sensors**. The iOS app has no
sensor for a car connection ([concept 13.4](concept.md#134-the-arrival-rule)). Read concept 13.4
on the Android app before you rely on it: **without the VPN connected while away, a trip with
the car connected on the way out and on the way home may not open the door**, because the app
does not send an "on" that equals what it sent last, and an "on" from before you left does not
count. With the VPN, it does. The checklist tries both.

**The phone at home for a command** (`phones`): every phone of the household, as trackers. A
command opens the door only while one of them is at home; a phone whose state is unknown counts
as not at home ([G9](concept.md#133-rules)).

Add the `arrival` block (the reference has every key) and apply:

```yaml
version: 1
relay: switch.garage
contact: binary_sensor.garage_input_0
light_barrier: false
phones:
  - device_tracker.max_phone
arrival:
  entity: device_tracker.max_phone
  conditions:
    - binary_sensor.max_phone_android_auto
  accept_without_light_barrier: true
```

```sh
sudo -u cave ./cave apply
```

The card now has the switch **Arrival opening**, **off**. It stays off across restarts, power
cuts and updates until you switch it on, and is off again after `cave restore`
([concept 13.4](concept.md#134-the-arrival-rule)). Do the first points of the checklist's
[arrival part](hardware-acceptance.md#73-the-arrival) with the switch **off**: no notification
comes while it is off, not even "An arrival did not open the garage door: …", so the History of
the arrival entity and of the condition shows what the rule would have seen.

## 9. Only then: arrival opening on

Switch **Arrival opening** on, on the card, when the checklist's points before it are as
expected, and do its last points with someone standing at the door. Leave it on only when the
whole checklist is as expected. From then on the door opens by itself when
you come home, and you get a notification every time: "The garage door was opened because a
phone arrived home (…). This system does not close it by itself."

## What to know afterwards

- **The remote and the wall button keep working**, also while the server is down
  ([concept 13.1](concept.md#131-hardware-and-path)). The system does not see them; it sees only
  the contact change.
- **A problem stops everything** until a person has looked at the door and pressed
  **Clear problem** ([G2](concept.md#133-rules)). The problem's text says what happened.
- **After a power cut** the opener may show "Kein Referenzpunkt" (cause "Netzausfall", remedy
  "Das Tor in die Endlage Tor-Auf fahren") [H2 14.1]. What the first impulse after it does is
  **not confirmed** by the manual; the checklist records it. If you moved the door by hand
  during the cut, couple the carriage again afterwards [H2 8.5].
- **Two fast openings within two minutes** make the opener run slower for a while (thermal
  protection) [H2 6.3.1]; that is no fault.
- **Never reset the Shelly while it is wired** (part 3.1). After a firmware update, look at its
  settings again: nothing in Home Assistant shows them.

**Known shortcomings of the system**, found in the review of work package 22 and not fixed yet.
None sends a second impulse; each is for a later change of `cave_garage`:

1. **An arrival impulse that was not sent is reported as sent.** If a problem arises in the
   moment before the arrival's impulse goes out (for example the server's disk fails then), the
   impulse is not sent, but the notification still says "The garage door was opened because a
   phone arrived home", and the repeat lock starts, so the next arrival within 30 minutes does
   not open. The door stays closed; the problem's notification comes too.
2. **The last look before an impulse** goes only to whether a problem stands. During the up to
   one second the system waits for the impulse's record to be saved, a contact that changed or a
   Shelly that went away is not looked at again; the impulse then goes out on what was true a
   second before, and rule G2 checks the result afterwards.
3. **With the Shelly's auto off missing** (a setting of part 3.1 that was lost), the relay stays
   on for 2.5 seconds plus the time to save the problem and send its notification before the
   system's own off. There is no limit on that time. It is still one impulse, but a longer one.
4. **A full disk makes the door unusable through the system.** A state that cannot be stored is a
   problem, and clearing it has to store again. The remote and the wall button still work. Free
   the disk ([operations.md](operations.md)), then clear the problem.

## Sources

Read for this guide on 2 and 3 December 2026.

| Tag | Document | What was read |
|---|---|---|
| H2 | Hörmann, *Anleitung für Montage, Betrieb und Wartung, Garagentor-Antrieb*, TR10A039-F RE / 06.2010, the SupraMatic of series 2 with internal receiver: [with the pictures](https://www.tor7.de/media/pdf/04/ee/ce/hoermann-supramatic-2-mit-internem-empfaenger-anleitung.pdf) (hosted by a Hörmann dealer), [text only](https://www.ruschmetall.at/download/SupraMatic%20E-2.pdf) (same document number). No copy was found on hoermann.de | 1.5, 2.1 to 2.8, 3.1, 3.3, 3.6, 3.6.1, 3.7 to 3.7.12, 4, 4.1, 5, 6.3.1, 7.2, 7.3, 7.4, 7.6.1, 7.8.1, 8, 8.2, 8.5, 9, 11, 13.1, 14.1; Bild 9 to 13 |
| H1 | Hörmann, TR10A013-A RE / 06.2004, SupraMatic E/P, the older series: [PDF](https://www.tor7.de/media/pdf/2d/b2/fa/hoermann-supramatic-e-p-9-anleitung.pdf) | 3.3, 3.3.3, 3.4.1, 3.4.3 with its note |
| SG | Shelly, *Shelly 1 Gen4 User and safety guide*, the edition attached to the [knowledge base page](https://kb.shelly.cloud/knowledge-base/shelly-1-gen4) | Figures I to III and their legend, installation, specifications |
| SG-2025 | The same guide, [edition of April 2025](https://shellystore.co.uk/wp-content/uploads/2025/04/Shelly-1-Gen4-multilingual-printed-user-and-safety-guide.pdf) (hosted by a reseller) | Installation instructions (wires, one wire per terminal, 30 V on I and O, the switch on SW and GND, the access point), specifications |
| SKB | Shelly knowledge base, [Shelly 1 Gen4](https://kb.shelly.cloud/knowledge-base/shelly-1-gen4) | Identification, the button (5 s, 10 s, 5 presses), the LED, specifications |
| SWI | Shelly knowledge base, [Shelly 1 Gen4 web interface guide](https://kb.shelly.cloud/knowledge-base/shelly-1-gen4-web-interface-guide) | Output and input settings, action on power on, timers, lock inputs, actions, schedules, scripts, every item of Settings |
| API-SW | Shelly API, [Switch](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Switch) | `in_mode`, `in_locked`, `initial_state`, `auto_on`, `auto_off` |
| API-IN | Shelly API, [Input](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Input) | `type`, `enable`, `invert`, `factory_reset` |
| API-AUTH | Shelly API, [Authentication](https://shelly-api-docs.shelly.cloud/gen2/General/Authentication) | The user name, what stays unprotected |
| API-BLE | Shelly API, [BLE](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/BLE) | `rpc.enable`; `enable` removed in 2.0.0 |
| HA-SHELLY | Home Assistant, [Shelly integration](https://www.home-assistant.io/integrations/shelly/) | Discovery, setup, entity naming of generation 2+, binary sensors only for a switch input, no cloud needed |
| HA-APP | Home Assistant Companion, [sensors](https://companion.home-assistant.io/docs/core/sensors/) | Android Auto, Wi-Fi connection, SSID, enabling sensors |
| MC | MC-38 data sheet of a distributor (Synacorp), not QWORK's: [PDF](https://components101.com/sites/default/files/component_datasheet/MC38-Datasheet.pdf) | Contact mode, operating distance, ratings, no polarity |
| UTC | UTC/Aritech, *Magnetkontakte Produkthandbuch*: [PDF](https://pim.firesecurityproducts.com/sites/default/files/utc_magnetic_contacts_aritech_broch_de_2019-0103.pdf) | "Faustregeln": metal, the 25 % rule, the spacer |
| DANE | R. Dane, [Hörmann SupraMatic E2 mit Shelly 1 Gen3 smart machen](https://dane.lu/2026/09/16/hoermann-supramatic-e2-mit-shelly-1-gen3-smart-machen/), a hobbyist's blog, not a Hörmann source | Terminals 5, 21, 20 on an E2 |
