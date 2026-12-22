# Every message, in English and German

Which one is used is set by the helper **Notify: message language**
(`input_select.cave_message_language`): `English` or `Deutsch`. A name in braces, or `%(name)s`, is
replaced by a value when the message is made. Some entries are pieces of other sentences.

This page is written from the tables the system reads (`texts.py` of each integration and the
notification package) and checked against them by `tests/docs/test_messages.py`: change a table,
then this page. The messages of the `cave` command are not here yet.

## Notification package

| English | Deutsch |
|---|---|
| Low battery | Batterie schwach |
| Device unavailable | Gerät nicht erreichbar |
| Window left open | Fenster noch offen |
| High humidity | Hohe Luftfeuchte |
| Heating problem | Heizungsproblem |
| Open dashboard | Dashboard öffnen |
| %(name)s is at %(number)s %(unit)s | %(name)s: nur noch %(number)s %(unit)s |
| %(name)s reports a low battery | %(name)s meldet eine schwache Batterie |
| %(name)s has been unavailable for more than %(minutes)s minutes | %(name)s ist seit mehr als %(minutes)s Min. nicht erreichbar |
| %(name)s: the heating has been paused for more than %(minutes)s minutes because a window is open | %(name)s: Die Heizung pausiert seit mehr als %(minutes)s Min., weil ein Fenster offen ist |
| %(name)s: humidity is %(number)s %%, time to air the room | %(name)s: %(number)s %% Luftfeuchte. Lüfte den Raum. |
| %(name)s: %(what)s | %(name)s: %(what)s |
| something needs attention | etwas stimmt nicht, sieh nach |
| %(count)s new: %(sentences)s | %(count)s neu: %(sentences)s |

## Heating

| English | Deutsch |
|---|---|
| Open dashboard | Dashboard öffnen |
| {value} °C | {value} °C |
| {value} % | {value} % |
| {n} minute | {n} Min. |
| {n} minutes | {n} Min. |
| {n} hour | {n} Std. |
| {n} hours | {n} Std. |
| {n} day | {n} Tag |
| {n} days | {n} Tagen |
| 0 minutes | 0 Min. |
| and |  |
| Window open | Fenster offen |
| It cannot tell whether the window has been closed since: if it is still open, close it. | Ob es inzwischen zu ist, weiß das System nicht. Schließe es, falls es noch offen ist. |
| Close it once the room is aired. | Schließe es, wenn du fertig gelüftet hast. |
| This is the last reminder until it has been closed. | Das ist die letzte Erinnerung, bis es geschlossen wurde. |
| Remind me in 15 min | In 15 Min. erinnern |
| Stop reminding | Nicht mehr erinnern |
| , and it is {temperature} outside | , draußen sind es {temperature} |
| since at least {time}, when Home Assistant started | mindestens seit {time} Uhr offen (seit dem Start von Home Assistant) |
| for {duration}, since {time} | seit {duration} offen (ab {time} Uhr) |
| {name}: a window has been open {since}{outside}. {close} | {name}: Ein Fenster ist {since}{outside}. {close} |
| {text} {last} | {text} {last} |
| {name}: the thermostat noticed an open window at {time}, {ago} ago{outside}. {ask} | {name}: Das Thermostat hat um {time} Uhr (vor {ago}) ein offenes Fenster bemerkt{outside}. {ask} |
| {name} since {time} | {name} seit {time} Uhr |
| {name} since at least {time} | {name} mindestens seit {time} Uhr |
| Nobody is home, and a window is open: {rooms}. | Niemand ist zu Hause und ein Fenster ist offen: {rooms}. |
| Window may be open | Fenster vielleicht offen |
| This is a guess from the room sensor: if a window is open, close it once the room is aired. | Das ist nur eine Vermutung aus den Werten des Raumfühlers. Falls ein Fenster offen ist, schließe es nach dem Lüften. |
| This is a guess from the room sensor: if a window is open here or in {others}, close it once the room is aired. | Das ist nur eine Vermutung aus den Werten des Raumfühlers. Falls hier oder in {others} ein Fenster offen ist, schließe es nach dem Lüften. |
| {name}: the air in the room has become drier, its dew point {fall} K lower than {ago} ago, as when a window is open{outside}. {ask} | {name}: Die Luft im Raum ist trockener geworden, wie bei einem offenen Fenster (Taupunkt {fall} K tiefer als vor {ago}){outside}. {ask} |
| Mould risk | Schimmelgefahr |
| Air the room briefly with the window wide open | Lüfte kurz mit weit geöffnetem Fenster |
| an assumed {temperature} outside | draußen angenommen {temperature} |
| {temperature} outside | draußen {temperature} |
| {advice}, and warm it to at least {warmth} by other means: the heating has no thermostat in it. | {advice} und wärme den Raum auf andere Weise auf mindestens {warmth}: Die Heizung hat dort kein Thermostat. |
| {advice}; the mould protection heats it to at least {warmth} until the risk is low. | {advice}. Der Schimmelschutz heizt auf mindestens {warmth}, bis die Gefahr gering ist. |
| {advice}, and heat it to at least {warmth}. | {advice} und heize auf mindestens {warmth}. |
| {name}: risk of mould for {duration}. On the coldest spot of its outer walls the humidity is about {surface} ({temperature} and {humidity} in the room, dew point {dew_point}, {outside}). {what} | {name}: Seit {duration} besteht Schimmelgefahr. An der kältesten Stelle der Außenwände beträgt die Luftfeuchte etwa {surface} (im Raum {temperature} und {humidity}, Taupunkt {dew_point}, {outside}). {what} |
| {name}: the risk of mould is over. On the coldest spot of its outer walls the humidity is about {surface} now. | {name}: Die Schimmelgefahr ist vorbei. An der kältesten Stelle der Außenwände beträgt die Luftfeuchte jetzt etwa {surface}. |
| Airing | Lüften |
| Open the windows wide for a few minutes. | Öffne die Fenster für ein paar Minuten weit. |
| {name} about {surface} | {name} etwa {surface} |
| {more} more room is damp too. | Auch {more} weiterer Raum ist feucht. |
| {more} more rooms are damp too. | Auch {more} weitere Räume sind feucht. |
| Air the rooms this morning, the walls are damp: {rooms} on the coldest spot.{more} Outside the air is drier (dew point {outdoor} against {inside} inside at most). {advice} | Lüfte heute Morgen, die Wände sind feucht: {rooms} an der kältesten Stelle.{more} Draußen ist die Luft trockener (Taupunkt {outdoor}, drinnen bis zu {inside}). {advice} |
| Holiday | Urlaub |
| Mon | Mo. |
| Tue | Di. |
| Wed | Mi. |
| Thu | Do. |
| Fri | Fr. |
| Sat | Sa. |
| Sun | So. |
| Jan | Jan. |
| Feb | Feb. |
| Mar | März |
| Apr | Apr. |
| May | Mai |
| Jun | Juni |
| Jul | Juli |
| Aug | Aug. |
| Sep | Sept. |
| Oct | Okt. |
| Nov | Nov. |
| Dec | Dez. |
| {weekday} {day} {month} | {weekday}, {day}. {month} |
| {day}, {time} | {day}, {time} Uhr |
| until the end of {day} | bis einschließlich {day} |
| until {when} | bis {when} |
| until someone is home, at the latest until {when} | bis jemand zu Hause ist, spätestens bis {when} |
| Someone is home as the warm-up for the return begins, so the holiday ends now and every room follows its schedule again. | Das Aufheizen beginnt, und es ist schon jemand zu Hause. Der Urlaub endet deshalb jetzt, und alle Räume folgen wieder ihrem Zeitplan. |
| The holiday lasts {lasts}. The warm-up for the return has begun: every room that is switched on heats to {temperature} °C {latest}{kept}. Then the rooms follow their schedule again. | Der Urlaub läuft {lasts}. Das Aufheizen für die Rückkehr hat begonnen: Alle eingeschalteten Räume heizen auf {temperature} °C, {latest}{kept}. Danach gilt wieder der Zeitplan. |
| , except {rooms}, which keeps its schedule | , außer {rooms} (bleibt beim Zeitplan) |
| , except {rooms}, which keep their schedule | , außer {rooms} (bleiben beim Zeitplan) |
| and | und |
| Heating | Heizung |
| {value} °C | {value} °C |
| {day}: {value} °C | {day}: {value} °C |
| {n} days | {n} Tag |
| {n} days | {n} Tage |
| {n} measured cold days | {n} gemessenen kalten Tag |
| {n} measured cold days | {n} gemessene kalte Tage |
| {n} days | {n} Tag |
| {n} days | {n} Tagen |
| {n} warm days | {n} warmen Tag |
| {n} warm days | {n} warmen Tagen |
| {label} | {stamp} |
| The summer mode is no longer configured: the heating is on again (home mode auto), because its off was the summer mode's and nothing else would switch it back. To keep the heating off, set the home mode to off. | Der Sommermodus ist nicht mehr eingerichtet: Die Heizung ist wieder an (Modus „Automatik“), weil der Sommermodus sie ausgeschaltet hatte und sonst nichts sie wieder einschaltet. Soll sie aus bleiben, stelle den Modus auf „Aus (Sommer)“. |
| The outdoor temperature is back: the day {day} had a mean of {mean} °C. The summer mode counts days again. | Die Außentemperatur ist wieder da: Am {day} lag das Mittel bei {mean} °C. Der Sommermodus zählt wieder Tage. |
| Summer: the heating is switched off (home mode off). The daily mean outdoor temperature was at or above {from_} on {days} in a row ({means}). To heat again, set the home mode to auto: it then stays in auto until the season changes. | Sommer: Die Heizung ist ausgeschaltet (Modus „Aus (Sommer)“). Das Tagesmittel draußen lag {days} in Folge bei mindestens {from_} ({means}). Wenn du wieder heizen willst, stelle den Modus auf „Automatik“: Er bleibt dann so, bis die Jahreszeit wechselt. |
| The forecast gives a daily mean outdoor temperature below {below} for today ({means}), so the heating season begins without waiting for {days}. | Laut Vorhersage liegt das Tagesmittel draußen heute unter {below} ({means}). Die Heizperiode beginnt, ohne auf {days} zu warten. |
| The forecast gives a daily mean outdoor temperature below {below} for today and the next day ({means}), so the heating season begins without waiting for {days}. | Laut Vorhersage liegt das Tagesmittel draußen heute und morgen unter {below} ({means}). Die Heizperiode beginnt, ohne auf {days} zu warten. |
| The daily mean outdoor temperature was below {below} on {days} in a row ({means}). | Das Tagesmittel draußen lag {days} in Folge unter {below} ({means}). |
| Heating season: the heating is on again (home mode auto). {reason} To keep it off, set the home mode to off: the summer mode never switches an off set by hand to auto. | Heizperiode: Die Heizung ist wieder an (Modus „Automatik“). {reason} Soll sie aus bleiben, stelle den Modus auf „Aus (Sommer)“: Wenn du selbst ausschaltest, ändert der Sommermodus das nie. |
| The heating season begins, but the heating stays off: its home mode off was set by hand, and the summer mode leaves it. {reason} Set the home mode to auto to heat. | Die Heizperiode beginnt, die Heizung bleibt aber aus: Sie wurde von Hand ausgeschaltet, und der Sommermodus ändert das nicht. {reason} Stelle den Modus auf „Automatik“, um zu heizen. |
| No outdoor temperature for {missing}: the season is unknown, and the heating is back in auto, as it is whenever an input is missing. The summer mode switches nothing off until the outdoor temperature is back for {days}. | Seit {missing} keine Außentemperatur: Die Jahreszeit ist unbekannt und die Heizung wieder im Modus „Automatik“, wie immer, wenn ein Wert fehlt. Der Sommermodus schaltet erst wieder ab, wenn an {days} Werte da waren. |
| No outdoor temperature for {missing}: the season is unknown. The home mode stays {mode}; the summer mode sets nothing until the outdoor temperature is back. | Seit {missing} keine Außentemperatur: Die Jahreszeit ist unbekannt. Der Modus bleibt „{mode}“; der Sommermodus stellt nichts um, bis die Außentemperatur wieder da ist. |
| auto | Automatik |
| away | Abwesend |
| off | Aus (Sommer) |
| Whole days passed without an outdoor temperature | Ganze Tage sind ohne Außentemperatur vergangen |
| The day {day} had an outdoor temperature for {hours} of its {length} hours, too little for a daily mean | Am {day} gab es nur {hours} von {length} Std. lang eine Außentemperatur, zu wenig für ein Tagesmittel |
| {what} (the source was unavailable, or Home Assistant was stopped). A missing day never switches the heating off; it ends the counting of warm and cold days. | {what} (die Quelle war nicht erreichbar oder Home Assistant war gestoppt). Ein fehlender Tag schaltet die Heizung nie aus; er beendet das Zählen warmer und kalter Tage. |
| Heating last week | Heizung letzte Woche |
| These are durations, not energy: how much heat a radiator gave while its room called for heat is not known. | Das sind Zeiten, kein Verbrauch: Wie viel Wärme ein Heizkörper dabei abgegeben hat, ist nicht bekannt. |
| From {start} to {end}. | Vom {start} bis {end}. |
| called for heat {hours} | Wärme angefordert {hours} |
| {called} (the week before {hours}) | {called} (Vorwoche {hours}) |
| windows open {hours} | Fenster offen {hours} |
| {name}: {parts}. | {name}: {parts}. |
| The home mode was off for {hours} h. | Der Modus stand {hours} Std. lang auf „Aus (Sommer)“. |
| not known | unbekannt |
| {hours} h | {hours} Std. |
| {hours} h, {unknown} h not known | {hours} Std., {unknown} Std. unbekannt |
| {lines} | {lines} |
| Heating pre-heat | Vorheizen |
| {name}: pre-heat is ready again; its warm-ups predict it once more. | {name}: Das Vorheizen ist wieder bereit. Die Aufheizzeiten lassen sich wieder vorhersagen. |
| Pre-heat is switched off, so it only shows when it would start; switch.cave_preheat switches it on. | Das Vorheizen ist ausgeschaltet und zeigt nur, wann es starten würde. Schalte es mit switch.cave_preheat ein. |
| {name}: pre-heat has learnt the room from {samples} warm-ups, about {rate} minutes per kelvin. For its usual rise of {rise} K it starts {lead} minutes before the comfort period.{switch} | {name}: Das Vorheizen hat aus {samples} Aufheizvorgängen gelernt: Der Raum braucht etwa {rate} Min. pro Grad. Für die üblichen {rise} Grad startet es {lead} Min. vor der Komfortzeit.{switch} |
| scatter | Streuung |
| not_reached | nicht erreicht |
| late | zu spät |
| low_level | zu kühl |
| its warm-ups scatter too much to predict | die Aufheizzeiten schwanken zu stark für eine Vorhersage |
| more than a third of its recent warm-ups did not reach the comfort temperature | mehr als ein Drittel der letzten Aufheizvorgänge hat die Komforttemperatur nicht erreicht |
| its last three pre-heats each came more than 30 minutes late | die letzten drei Vorheizvorgänge kamen jeweils mehr als 30 Min. zu spät |
| it settles {shortfall} K below its comfort temperature, so its radiators cannot bring it near it; a FRITZ! thermostat with a room sensor may need its offset set | der Raum bleibt {shortfall} K unter der Komforttemperatur, die Heizkörper schaffen sie nicht; stelle bei einem FRITZ!-Thermostat mit Raumfühler eventuell den Temperatur-Offset ein |
| {name}: pre-heat is doubtful ({doubt}): {why}. The room runs its plain schedule meanwhile and goes on learning. | {name}: Das Vorheizen ist gerade nicht zuverlässig ({doubt}): {why}. Bis auf Weiteres gilt der normale Zeitplan; der Raum lernt weiter. |
| {name}: from {time} | {name}: ab {time} Uhr |
| {name}: now from {time} (was {before}) | {name}: jetzt ab {time} Uhr (vorher {before}) |
| The radiators give no heat early in the morning, as the pre-heat learnt from the warm-ups; it starts no earlier than the time from which they heat. {rooms}. | Frühmorgens geben die Heizkörper keine Wärme ab, das zeigen die Aufheizvorgänge. Das Vorheizen startet deshalb erst ab der Zeit, ab der sie heizen. {rooms}. |
| the controller failed on this room: {error} | die Steuerung ist in diesem Raum ausgefallen: {error} |
| {entity} kept differing from what is wanted for {hours} hours; it is only tried again from time to time | {entity} weicht seit {hours} Std. vom gewünschten Wert ab; das System versucht es nur noch ab und zu |
| {entity} does not confirm commands | {entity} bestätigt keine Befehle |
| {entity} refuses commands | {entity} lehnt Befehle ab |
| {entity} is unavailable | {entity} ist nicht erreichbar |
| {entity} does not exist | {entity} existiert nicht |
| {message} ({error}) | {message} ({error}) |
| {entity} reached the limit of {limit} commands per hour; further commands wait until the hour has passed | {entity} hat das Limit von {limit} Befehlen pro Stunde erreicht; weitere Befehle warten, bis die Stunde um ist |
| {entity} ({field}) does not exist | {entity} ({field}) existiert nicht |
| window contact {entity} stopped reporting while open; the window pause has ended | Fensterkontakt {entity} meldet seit dem Öffnen nichts mehr; die Fensterpause ist beendet |
| setting {entity} was refused: {error} | die Einstellung {entity} wurde abgelehnt: {error} |

## Cooling

| English | Deutsch |
|---|---|
| Cooling | Kühlung |
| off | aus |
| heating | heizt |
| unknown | unbekannt |
| unavailable | nicht erreichbar |
| missing | nicht vorhanden |
| pending | noch nicht bestätigt |
| unresponsive | antwortet nicht |
| blocked | verweigert Befehle |
| held | von Hand verstellt |
| auto | Automatik |
| away | Abwesend |
| window | Fenster offen |
| boost | Boost |
| override | Manuell |
| mould | Schimmelschutz |
| holiday | Urlaub |
| warmup | Aufheizen |
| preheat | Vorheizen |
| comfort | Komfort |
| eco | Absenkung |
| auto | Automatik |
| away | Abwesend |
| off | Aus (Sommer) |
| stale | veraltet |
| unavailable | nicht erreichbar |
| missing | nicht vorhanden |
| the heating room's reason is {reason}, not summer or room_off | der Raum steht in der Heizung auf „{reason}“, nicht auf „Sommer“ oder „Raum aus“ |
| the heating's home mode is {mode}, not off | der Modus der Heizung ist „{mode}“, nicht „Aus (Sommer)“ |
| not every radiator is confirmed off: {radiators} | nicht bestätigt aus: {radiators} |
| {entity} is {status} | {entity}: {status} |
| {entity} ({status}) | {entity} ({status}) |
| {name}: the air conditioner cools by hand while the radiators are not confirmed off ({why}). It and the heating may work against each other. | {name}: Die Klimaanlage kühlt, von Hand eingeschaltet, obwohl nicht bestätigt ist, dass die Heizkörper aus sind ({why}). Sie und die Heizung arbeiten vielleicht gegeneinander. |
| {name}: the air conditioner ({unit}) did not confirm {commands} commands in a row. The system tries again every {minutes} minutes. | {name}: Die Klimaanlage ({unit}) hat {commands} Befehle hintereinander nicht bestätigt. Neuer Versuch alle {minutes} Min. |
| {name} does not cool because of {names}. Check the named thermostats: their batteries, whether they are paired, and whether the FRITZ!Box's own summer mode or the key lock refuses commands. | {name} kühlt nicht wegen {names}. Prüfe diese Thermostate: die Batterien, die Verbindung und ob der Sommermodus der FRITZ!Box oder die Tastensperre Befehle ablehnt. |
| {name} should cool but does not: the radiators are not confirmed off ({why}). | {name} soll kühlen, tut es aber nicht: Es ist nicht bestätigt, dass die Heizkörper aus sind ({why}). |
| {name}: the room sensor {sensor} is {state}; the air conditioner's own reading decides meanwhile. | {name}: Der Raumfühler {sensor} ist {state}. Solange zählt der Messwert der Klimaanlage. |
| {name}: the air conditioner ({unit}) cannot be reached since {since}. Nothing is sent to it meanwhile. | {name}: Die Klimaanlage ({unit}) ist seit {since} Uhr nicht erreichbar. Solange wird nichts an sie gesendet. |
| {name}: the air conditioner ({unit}) can be reached again. Cooling follows the rules again in a moment. | {name}: Die Klimaanlage ({unit}) ist wieder erreichbar. Die Kühlung folgt gleich wieder den Regeln. |
| {name}: the air conditioner stopped while the system was cooling, by itself or by a person. If nobody switched it off, its water tank may be full (P1 or EH44 on its display). The system leaves it off until {until}, the next change of the schedule, or the resume button. | {name}: Die Klimaanlage hat während der Kühlung gestoppt, von selbst oder von Hand. Falls niemand sie ausgeschaltet hat, sieh nach dem Wassertank: Er ist vielleicht voll (P1 oder EH44 auf dem Display). Sie bleibt aus bis {until} Uhr, bis zum nächsten Wechsel im Zeitplan oder bis du „Kühlregeln fortsetzen“ drückst, je nachdem, was zuerst kommt. |
| The air conditioner {unit} cannot be reached since {since}. | Die Klimaanlage {unit} ist seit {since} Uhr nicht erreichbar. |
| The air conditioner {unit} does not offer the mode cool. | Die Klimaanlage {unit} bietet den Modus Kühlen nicht an. |
| The air conditioner {unit} does not confirm commands. | Die Klimaanlage {unit} bestätigt keine Befehle. |
| Home Assistant refused a command: {error} | Home Assistant hat einen Befehl abgelehnt: {error} |
| The command budget of the hour is used up; commands are held until it renews. | Das Befehlslimit dieser Stunde ist erreicht. Befehle warten, bis es wieder frei ist. |
| The room sensor {sensor} is {state}; the air conditioner's own reading decides. | Der Raumfühler {sensor} ist {state}. Der Messwert der Klimaanlage zählt. |
| The thermostat {entity} is {status} and keeps the room from cooling. | Thermostat {entity}: {status}. Der Raum kann deshalb nicht gekühlt werden. |
| The entity {entity} does not exist. | Die Entität {entity} existiert nicht. |

## Laundry

| English | Deutsch |
|---|---|
| Laundry | Wäsche |
| Emptied | Ausgeräumt |
| {minutes} min | {minutes} Min. |
| {hours} h | {hours} Std. |
| {hours} h {minutes} min | {hours} Std. {minutes} Min. |
| {kwh} kWh | {kwh} kWh |
| energy not known | Verbrauch unbekannt |
| , {euros} € | , {euros} € |
| {name} is done: {ran}, {energy}{cost}. | {name} ist fertig: {ran}, {energy}{cost}. |
| Reminder: {done} Press “Emptied” once it is emptied. | Erinnerung: {done} Tippe nach dem Ausräumen auf „Ausgeräumt“. |
| {name} may have stopped before its program ended: its plug was switched off during the run. It ran {ran}, {energy}{cost}. | {name} wurde vielleicht vor Programmende unterbrochen: Die Steckdose war während des Laufs ausgeschaltet. Laufzeit {ran}, {energy}{cost}. |
| {name} may have stopped before its program ended: its plug could not be reached from {start} to {end}, and a power cut cannot be told from a lost connection. It ran {ran}, {energy}{cost}. | {name} wurde vielleicht vor Programmende unterbrochen: Die Steckdose war von {start} bis {end} Uhr nicht erreichbar. Ob der Strom weg war oder nur die Verbindung, lässt sich nicht erkennen. Laufzeit {ran}, {energy}{cost}. |
| The plug of {name} carries more than its limit of {limit} W{reading} for longer than two refreshes. Replace it by a plug that carries the machine; the system does not switch it off. | Über die Steckdose von {name} läuft seit mehr als zwei Messungen mehr als die erlaubten {limit} W{reading}. Ersetze sie durch eine, die für das Gerät ausreicht; das System schaltet sie nicht ab. |
| ({watts} W) | ({watts} W) |

## Garage door

| English | Deutsch |
|---|---|
| Garage door | Garagentor |
| {value} s | {value} Sek. |
| {value} min | {value} Min. |
| {problems} Until a person has looked at the door and cleared the problem (the button “Clear problem” on the dashboard), no command is carried out and the door does not open on arrival. | {problems} Sieh nach dem Tor und drücke dann „Problem quittieren“ im Dashboard. Bis dahin wird kein Befehl ausgeführt, und das Tor öffnet bei Ankunft nicht. |
| The Shelly's relay switched on without a command from this system, so it may have given the opener an impulse of its own. Check the Shelly's settings (rule G7): the input detached, the relay off when power returns, no automatic on, no schedule, script or action. | Das Relais des Shelly hat ohne Befehl dieses Systems eingeschaltet und dem Antrieb vielleicht selbst einen Impuls gegeben. Prüfe die Einstellungen des Shelly (Regel G7): Eingang entkoppelt, Relais nach Stromausfall aus, kein automatisches Einschalten, kein Zeitplan, kein Skript, keine Aktion. |
| The Shelly's relay was still on {seconds} s after it reported on, so it does not switch itself off after one second. Check its auto-off (rule G7): without it, the relay stays on whenever this system cannot send its own off. | Das Relais des Shelly war {seconds} Sek. nach dem Einschalten noch an, es schaltet sich also nicht nach einer Sekunde selbst ab. Prüfe die Auto-Aus-Funktion (Regel G7): Ohne sie bleibt das Relais an, wenn dieses System es nicht ausschalten kann. |
| The Shelly's relay stayed on for longer than {seconds} s, so it may hold the opener's input. Check that the Shelly switches off by itself after one second (rule G7). | Das Relais des Shelly war länger als {seconds} Sek. an und hält vielleicht den Eingang des Antriebs fest. Prüfe, ob der Shelly nach einer Sekunde selbst abschaltet (Regel G7). |
| The garage door's state cannot be stored, so a standing problem or the check of an impulse would not outlast a restart. Look at the disk of the server. | Der Zustand des Garagentors kann nicht gespeichert werden. Ein offenes Problem oder die Prüfung eines Impulses ginge bei einem Neustart verloren. Prüfe den Datenträger des Servers. |
| The garage door's stored state could not be read. | Der gespeicherte Zustand des Garagentors konnte nicht gelesen werden. |
| a problem was stored that could not be read | ein gespeichertes Problem konnte nicht gelesen werden |
| a stored problem | ein gespeichertes Problem |
| The check of an impulse was stored but could not be read, so it is not known what the door did after it (rule G2). | Die Prüfung eines Impulses war gespeichert, konnte aber nicht gelesen werden. Es ist unbekannt, was das Tor danach getan hat (Regel G2). |
| said closed | „geschlossen“ gemeldet |
| said not closed | „nicht geschlossen“ gemeldet |
| could not be read | nichts Lesbares gemeldet |
| The check of the command to open the garage door at {sent} was interrupted by a stop of Home Assistant or of this integration, and after the start the contact {found}: it is not known what the door did after the impulse (rule G2). | Home Assistant oder diese Integration wurde gestoppt, bevor der Befehl zum Öffnen des Garagentors von {sent} Uhr geprüft war. Nach dem Start hat der Kontakt {found}. Was das Tor nach dem Impuls getan hat, ist unbekannt (Regel G2). |
| The check of the command to close the garage door at {sent} was interrupted by a stop of Home Assistant or of this integration, and after the start the contact {found}: it is not known what the door did after the impulse (rule G2). | Home Assistant oder diese Integration wurde gestoppt, bevor der Befehl zum Schließen des Garagentors von {sent} Uhr geprüft war. Nach dem Start hat der Kontakt {found}. Was das Tor nach dem Impuls getan hat, ist unbekannt (Regel G2). |
| The command to open the garage door at {sent} did not do what it should: the contact {what} (rule G2). | Nach dem Befehl zum Öffnen des Garagentors um {sent} Uhr ist nicht bestätigt, dass er gewirkt hat: Der Kontakt {what} (Regel G2). |
| The command to close the garage door at {sent} did not do what it should: the contact {what} (rule G2). | Nach dem Befehl zum Schließen des Garagentors um {sent} Uhr ist nicht bestätigt, dass er gewirkt hat: Der Kontakt {what} (Regel G2). |
| could not be read when the check was due, so it is not known what the door did | war bei der Prüfung nicht lesbar, deshalb ist unbekannt, was das Tor getan hat |
| still said closed {seconds} s after the impulse to open: the door may be locked, or the contact may be wrong (stuck at closed) and the impulse may have moved an open door | meldete {seconds} Sek. nach dem Impuls zum Öffnen noch „geschlossen“: Das Tor ist vielleicht verriegelt, oder der Kontakt ist defekt (hängt auf „geschlossen“) und der Impuls hat ein offenes Tor bewegt |
| did not say closed one travel time after the impulse to close: the door may have been moving and stopped, something may be in its way, or the contact may be wrong (wire broken, magnet shifted) | meldete nach dem Impuls zum Schließen auch nach einer Fahrzeit nicht „geschlossen“: War das Tor gerade in Bewegung, hat der Impuls es vielleicht gestoppt; oder etwas steht im Weg, oder der Kontakt ist defekt (Kabelbruch, Magnet verrutscht) |
| The garage door has not been closed for more than {minutes} min (since {since}). This system never closes it by itself. | Das Garagentor ist seit mehr als {minutes} Min. nicht geschlossen (seit {since} Uhr). Dieses System schließt es nie von selbst. |
| The garage door's Shelly has not been reachable since {since}. While it is not, the door is not opened, neither by command nor on arrival. | Der Shelly des Garagentors ist seit {since} Uhr nicht erreichbar. Solange wird das Tor weder per Befehl noch bei Ankunft geöffnet. |
| An arrival did not open the garage door: {reason}. | Das Garagentor wurde bei der Ankunft nicht geöffnet: {reason}. |
| The garage door was opened because a phone arrived home ({time}). This system does not close it by itself. | Das Garagentor wurde geöffnet, weil ein Handy zu Hause angekommen ist ({time} Uhr). Dieses System schließt es nicht von selbst. |
| the door has a problem that has not been cleared | das Tor hat ein Problem, das noch nicht quittiert wurde |
| Home Assistant was still starting | Home Assistant war noch beim Starten |
| the door's contact or the Shelly's relay cannot be read | der Torkontakt oder das Relais des Shelly ist nicht lesbar |
| a travel time was running after an impulse | nach einem Impuls lief noch die Fahrzeit |
| the system was waiting one travel time after a start or a reconnection | nach einem Start oder einer neuen Verbindung wartete das System noch eine Fahrzeit ab |
| the contact says the door is not closed | der Kontakt meldet, dass das Tor nicht geschlossen ist |
| the arrival rule opened the door less than {span} before (the repeat lock) | die Ankunftsregel hat das Tor vor weniger als {span} geöffnet (Wiederholsperre) |

## Costs

| English | Deutsch |
|---|---|
| Heating costs: reading | Heizkosten: Ablesung |
| Heating costs: reading held | Heizkosten: Wert zurückgehalten |
| Heating costs: reference-date value | Heizkosten: Stichtagswert |
| Heating costs: readings due | Heizkosten: Ablesung fällig |
| Enter the value | Wert eingeben |
| Save | Speichern |
| Current value | Aktueller Wert |
| Reference-date value | Stichtagswert |
| Later | Später |
| {name}: note the current value of the allocator {serial}, the value without a letter. | {name}: Lies den aktuellen Wert des Heizkostenverteilers {serial} ab (den Wert ohne Buchstaben). |
| {request} Its last reading is from {day}. | {request} Letzte Ablesung am {day}. |
| Not recorded: {why}. {message} | Nicht gespeichert: {why}. {message} |
| {name}: {reason}. Confirm or correct it on the costs view. | {name}: {reason}. Bestätige oder korrigiere den Wert in der Kostenansicht. |
| {name}: a reference date lies between this reading and the one before. Enter the reference-date value, the one the display shows after "M". | {name}: Zwischen dieser und der letzten Ablesung liegt ein Stichtag. Gib den Stichtagswert ein (den das Display nach „M“ zeigt). |
| {name}: the reading after the reference date ({days}) needs the reference-date value, the one the display shows after "M". Enter it with the form on the costs view: [Enter it]\({path}). | {name}: Für die Ablesung nach dem Stichtag ({days}) fehlt der Stichtagswert (den das Display nach „M“ zeigt). Gib ihn im Formular der Kostenansicht ein: [Eingeben]\({path}). |
| Note the current value of each allocator (the value without a letter, shown for two seconds) and enter it on the costs view: [Enter the readings]\({path}). {lines} | Lies den aktuellen Wert jedes Heizkostenverteilers ab (den Wert ohne Buchstaben, zwei Sekunden sichtbar) und gib ihn in der Kostenansicht ein: [Werte eingeben]\({path}). {lines} |
| - {name} | - {name} |
| - {name} (last read on {day}) | - {name} (zuletzt am {day}) |
| "{reply}" is not a number | „{reply}“ ist keine Zahl |
| {when} lies in the future | {when} liegt in der Zukunft |
| a display never shows a value below 0 | ein Display zeigt nie einen Wert unter 0 |
| a reference-date value is never below 0 | ein Stichtagswert ist nie kleiner als 0 |
| {when} is before {name}'s first allocator started on {start} | {when} liegt vor dem Start des ersten Verteilers von {name} am {start} |
| no reference date lies between this reading and the one before it, so there is no reference-date value to enter with it | zwischen dieser und der letzten Ablesung liegt kein Stichtag, deshalb gibt es keinen Stichtagswert dazu |
| the reference-date value {value} is lower than {previous}, read on {when} before the reference date | der Stichtagswert {value} ist kleiner als {previous}, abgelesen am {when} vor dem Stichtag |
| {value} is lower than the start value {start} of the allocator {serial} | {value} ist kleiner als der Startwert {start} des Verteilers {serial} |
| {value} is lower than the start value {start} of the allocator {serial}, which replaced the one read before | {value} ist kleiner als der Startwert {start} des Verteilers {serial}, der den zuvor abgelesenen ersetzt hat |
| {value} is lower than {previous}, read on {when}. Within a billing period the display only counts up; a lower value is accepted only when a reference date lies between the two readings, or an exchange of the allocator, entered in costs.yaml and applied, does | {value} ist kleiner als {previous}, abgelesen am {when}. Innerhalb eines Abrechnungszeitraums zählt das Display nur hoch; ein kleinerer Wert geht nur, wenn ein Stichtag dazwischen liegt oder ein in costs.yaml eingetragener und angewendeter Gerätetausch |
| {value} would mean {per_day} units a day since {when}, more than the {limit} the configuration allows; it is kept, and counts once it is confirmed | {value} wären {per_day} Einheiten am Tag seit {when}, mehr als die erlaubten {limit}; der Wert bleibt gespeichert und zählt, sobald er bestätigt ist |
| {value} is higher than {following}, read later on {when} | {value} ist größer als {following}, später abgelesen am {when} |
| there is no radiator "{radiator}" in costs.yaml | in costs.yaml gibt es keinen Heizkörper „{radiator}“ |
| reading {reading} of {name} does not exist or has already been corrected | Ablesung {reading} von {name} gibt es nicht oder sie wurde schon korrigiert |
| {name} has no reading to correct yet | {name} hat noch keine Ablesung zum Korrigieren |
| they are encrypted and costs.yaml has no key for it; only the metering company has the key (ask it, or keep entering the readings on the phone or the dashboard) | sie sind verschlüsselt und in costs.yaml steht kein Schlüssel; den hat nur der Messdienstleister (frag dort nach oder trage die Werte weiter am Handy oder im Dashboard ein) |
| the key in costs.yaml does not decrypt them; check it with the metering company | der Schlüssel in costs.yaml passt nicht; frag beim Messdienstleister nach |
| costs.yaml has a key for it, but they are not encrypted; remove the key | in costs.yaml steht ein Schlüssel, die Telegramme sind aber unverschlüsselt; entferne den Schlüssel |
| wmbusmeters received them but could not read the values (a version of the device that its driver does not know?) | wmbusmeters empfängt sie, kann die Werte aber nicht lesen (eine Geräteversion, die der Treiber nicht kennt?) |
| {name}: a value answered on the phone could not be recorded: {reason} | {name}: Ein am Handy eingegebener Wert wurde nicht gespeichert: {reason} |
| The outdoor temperature entity {entity} is not a temperature (device class {device_class}); the table of monthly means is used instead | Die Außentemperatur-Entität {entity} ist keine Temperatur (Geräteklasse {device_class}); stattdessen gelten die Monatsmittel |
| The outdoor temperature entity {entity} has the unit {unit}, not °C or °F; the table of monthly means is used instead | Die Außentemperatur-Entität {entity} hat die Einheit {unit}, nicht °C oder °F; stattdessen gelten die Monatsmittel |
| none | keine |
| The allocators are configured to be received by radio, but Home Assistant's MQTT integration is not set up, so no telegram arrives | Die Verteiler sollen per Funk empfangen werden, aber die MQTT-Integration von Home Assistant ist nicht eingerichtet, deshalb kommt kein Telegramm an |
| The electricity price entity {entity} does not exist; the last price it showed holds until it does | Die Strompreis-Entität {entity} existiert nicht; bis dahin gilt der letzte Preis |
| The electricity price entity {entity} has the unit {unit}, not EUR/kWh; its value is not used, and the hours from now on have no price until it is | Die Strompreis-Entität {entity} hat die Einheit {unit}, nicht EUR/kWh; ihr Wert wird nicht genutzt, die Stunden ab jetzt haben keinen Preis |
| Cooling costs: "{room}" is not a cooled room of the applied cooling.yaml, so its electricity is not counted | Kühlkosten: „{room}“ ist kein gekühlter Raum in der angewendeten cooling.yaml, der Strom wird nicht gezählt |
| Cooling {name}: {reason} | Kühlung {name}: {reason} |
| Electricity {name}: {reason} | Strom {name}: {reason} |
| Electricity {name}: the energy counter rose by {kwh} kWh in the hour from {hour}, more than the device can draw in {gap} hour(s) (at most {bound} kWh); the hour is held and counts nothing. If the counter was misread, correct that hour's sum in Developer tools, Statistics (see docs/costs.md); it is then counted at the next full hour | Strom {name}: Der Energiezähler ist in der Stunde ab {hour} um {kwh} kWh gestiegen, mehr als das Gerät in {gap} Std. ziehen kann (höchstens {bound} kWh). Die Stunde ist zurückgehalten und zählt nichts. Falls falsch abgelesen wurde, korrigiere die Summe dieser Stunde unter Entwicklerwerkzeuge, Statistiken (siehe docs/costs.md). Sie zählt dann ab der nächsten vollen Stunde |
| the energy counter {entity} does not exist | der Energiezähler {entity} existiert nicht |
| the energy counter {entity} has no state class total_increasing, so Home Assistant keeps no long-term statistics of it | der Energiezähler {entity} hat nicht die Zustandsklasse total_increasing, Home Assistant führt keine Langzeitstatistik |
| the energy counter {entity} is in {unit}, not in kWh or Wh | der Energiezähler {entity} zählt in {unit}, nicht in kWh oder Wh |
| Cooling {name}: the energy counter rose by {kwh} kWh in the hour from {hour}, more than the unit can draw in {gap} hour(s) (at most {bound} kWh); the hour is held and counts nothing. If the counter was misread, correct that hour's sum in Developer tools, Statistics (see docs/costs.md); it is then counted at the next full hour | Kühlung {name}: Der Energiezähler ist in der Stunde ab {hour} um {kwh} kWh gestiegen, mehr als das Gerät in {gap} Std. ziehen kann (höchstens {bound} kWh). Die Stunde ist zurückgehalten und zählt nicht. War der Zähler falsch, korrigiere die Summe dieser Stunde unter Entwicklerwerkzeuge, Statistiken (siehe docs/costs.md); sie zählt dann ab der nächsten vollen Stunde |
| the reference-date value of {name} for {day} has not been entered | der Stichtagswert von {name} für den {day} fehlt |
| the readings of {name} go down from {before} to {after} between {first} and {last}; check the readings and exchanges | die Werte von {name} sinken zwischen {first} und {last} von {before} auf {after}; prüfe die Ablesungen und den Gerätetausch |
| {name}: the reading {value} of {day} is held as implausible until it is confirmed or corrected | {name}: Der Wert {value} vom {day} ist unplausibel und zurückgehalten, bis er bestätigt oder korrigiert ist |
| bill {start} to {end}: allocator {serial} of {radiator} has {read} rated units by the readings and {billed} on the bill | Abrechnung {start} bis {end}: Verteiler {serial} von {radiator} hat nach den Ablesungen {read} bewertete Einheiten, laut Abrechnung {billed} |
| bill {start} to {end}: the readings make the heating {read} €, the bill {billed} € | Abrechnung {start} bis {end}: nach den Ablesungen kostet die Heizung {read} €, laut Abrechnung {billed} € |
| unknown | unbekannt |
| phone | Handy |
| dashboard | Dashboard |
| radio | Funk |
| {month}-{day} | {day}.{month}. |
| {name}: the reading {value} of {day} ({source}) is higher than {month_value}, the value the allocator sends for the end of {month}; check the reading and correct it | {name}: Der Wert {value} vom {day} ({source}) ist größer als {month_value}, den der Verteiler als Monatsendwert zum {month} sendet. Prüfe und korrigiere die Ablesung |
| {name}: the allocator {serial} sends {sent} as its reference date, but costs.yaml says {day}; its reference-date values are not used until they agree | {name}: Verteiler {serial} sendet als Stichtag {sent}, in costs.yaml steht {day}. Seine Stichtagswerte werden erst genutzt, wenn beides übereinstimmt |
| {name}: the allocator {serial} sends no reference date, since {since}, so its telegrams do not show that its period ended {ended}; its radio readings wait for the new period. Enter a reading on the phone or the dashboard meanwhile | {name}: Verteiler {serial} sendet seit {since} keinen Stichtag, seine Telegramme zeigen nicht, dass der Zeitraum am {ended} endete. Die Funkwerte warten auf den neuen Zeitraum. Trage die Werte solange am Handy oder im Dashboard ein |
| {name}: the allocator {serial} still sends the period that ended {ended}, since {since} (its clock is behind?); its radio readings wait for the new period. Enter a reading on the phone or the dashboard meanwhile | {name}: Verteiler {serial} sendet seit {since} noch den Zeitraum, der am {ended} endete (Uhr nachgehend?). Die Funkwerte warten auf den neuen Zeitraum. Trage die Werte solange am Handy oder im Dashboard ein |
| {name}: no telegram of the allocator {serial} has arrived since {since}: out of the receiver's range, a version of the device that wmbusmeters' driver does not handle, or a serial number in costs.yaml that is not this allocator's? Enter the readings on the phone or the dashboard meanwhile | {name}: Seit {since} kein Telegramm von Verteiler {serial}: außer Reichweite, eine Geräteversion, die wmbusmeters nicht kennt, oder eine falsche Seriennummer in costs.yaml? Trage die Werte solange am Handy oder im Dashboard ein |
| {name}: the radio telegrams of the allocator {serial} cannot be decrypted: {reason} | {name}: Die Funktelegramme von Verteiler {serial} lassen sich nicht entschlüsseln: {reason} |
| {name}: the radio telegrams of the allocator {serial} cannot be decoded: {reason} | {name}: Die Funktelegramme von Verteiler {serial} lassen sich nicht auslesen: {reason} |
| {name}: a value received by radio could not be recorded: {reason} | {name}: Ein per Funk empfangener Wert wurde nicht gespeichert: {reason} |
