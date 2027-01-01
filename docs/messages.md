# Every message, in English and German

Which one is used is set by the helper **Language of messages and dashboard**
(`input_select.cave_message_language`): `English` or `Deutsch`. A name in braces, or `%(name)s`, is
replaced by a value when the message is made. Some entries are pieces of other sentences. With a
time for the daily summary set, some messages wait for it: the
[guide](dashboard-and-notifications.md#one-daily-summary) says which.

The last part lists the words of the dashboards (the heating's, the wall's, the neon look's and
the floor plan's); the same setting decides them.

This page is written from the tables the system reads (`texts.py` of each integration and of the
`cave` command, the notification package, `tools/cameras.py`, `tools/tv.py` and
`tools/dashboard_texts.py`) and checked against them by `tests/docs/test_messages.py`: change a
table, then this page.

## Notification package

| English | Deutsch |
|---|---|
| Low battery | Batterie schwach |
| Device unavailable | Gerät nicht erreichbar |
| Window left open | Fenster noch offen |
| High humidity | Hohe Luftfeuchte |
| Heating problem | Heizungsproblem |
| Open dashboard | Dashboard öffnen |
| Check not working | Prüfung gestört |
| The check behind "%(title)s" no longer runs, so nothing new is told there. The log says why. | Die Prüfung für „%(title)s“ läuft nicht mehr, dort wird nichts Neues gemeldet. Das Protokoll nennt den Grund. |
| %(name)s is at %(number)s %(unit)s | %(name)s: nur noch %(number)s %(unit)s |
| %(name)s reports a low battery | %(name)s meldet eine schwache Batterie |
| %(name)s has been unavailable for more than %(minutes)s minutes | %(name)s ist seit mehr als %(minutes)s Min. nicht erreichbar |
| %(name)s: the heating has been paused for more than %(minutes)s minutes because a window is open | %(name)s: Die Heizung pausiert seit mehr als %(minutes)s Min., weil ein Fenster offen ist |
| %(name)s: humidity is %(number)s %%, time to air the room | %(name)s: %(number)s %% Luftfeuchte. Lüfte den Raum. |
| %(name)s: humidity is %(number)s %%. Air briefly with the window wide open, but only while the dashboard shows that airing does no harm. | %(name)s: %(number)s %% Luftfeuchte. Lüfte kurz mit weit geöffnetem Fenster, aber nur, solange das Dashboard zeigt, dass Lüften nicht schadet. |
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
| Server clock changed | Uhr des Servers verstellt |
| The server's clock was changed, or the server slept. Weekly schedules and timers may now switch at the wrong time. Check that the server's clock is right, then restart Home Assistant. | Die Uhr des Servers wurde verstellt, oder der Server war im Ruhezustand. Wochenpläne und Zeitsteuerungen schalten jetzt vielleicht zur falschen Zeit. Prüfe, ob die Uhr des Servers richtig geht, und starte dann Home Assistant neu. |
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
| A window is still open: {rooms}. | Ein Fenster ist noch offen: {rooms}. |
| Open or on | Offen oder an |
| Window open: {names}. | Fenster offen: {names}. |
| Maybe open: {names}. | Vielleicht offen: {names}. |
| Still running: {names}. | Läuft noch: {names}. |
| On: {names}. | An: {names}. |
| {parts} | {parts} |
| {names} and {n} more | {names} und {n} weitere |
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
| Air it briefly with the window wide open, but only while the dashboard shows that airing does no harm. Warm it to at least {warmth} by other means: the heating has no thermostat in it. | Lüfte kurz mit weit geöffnetem Fenster, aber nur, solange das Dashboard zeigt, dass Lüften nicht schadet. Wärme den Raum auf andere Weise auf mindestens {warmth}: Die Heizung hat dort kein Thermostat. |
| Air it when it is cooler and drier outside, such as early in the morning. Warm it to at least {warmth} by other means: the heating has no thermostat in it. | Lüfte, wenn es draußen kühler und trockener ist, etwa früh am Morgen. Wärme den Raum auf andere Weise auf mindestens {warmth}: Die Heizung hat dort kein Thermostat. |
| Air it briefly with the window wide open, but only while the dashboard shows that airing does no harm. The mould protection heats it to at least {warmth} until the risk is low. | Lüfte kurz mit weit geöffnetem Fenster, aber nur, solange das Dashboard zeigt, dass Lüften nicht schadet. Der Schimmelschutz heizt auf mindestens {warmth}, bis die Gefahr gering ist. |
| Air it when it is cooler and drier outside, such as early in the morning. The mould protection heats it to at least {warmth} until the risk is low. | Lüfte, wenn es draußen kühler und trockener ist, etwa früh am Morgen. Der Schimmelschutz heizt auf mindestens {warmth}, bis die Gefahr gering ist. |
| Air it briefly with the window wide open, but only while the dashboard shows that airing does no harm. Heat it to at least {warmth}. | Lüfte kurz mit weit geöffnetem Fenster, aber nur, solange das Dashboard zeigt, dass Lüften nicht schadet. Heize auf mindestens {warmth}. |
| Air it when it is cooler and drier outside, such as early in the morning. Heat it to at least {warmth}. | Lüfte, wenn es draußen kühler und trockener ist, etwa früh am Morgen. Heize auf mindestens {warmth}. |
| {name}: risk of mould for {duration}. On the coldest spot of its outer walls the humidity is about {surface} ({temperature} and {humidity} in the room, dew point {dew_point}, {outside}). {what} | {name}: Seit {duration} besteht Schimmelgefahr. An der kältesten Stelle der Außenwände beträgt die Luftfeuchte etwa {surface} (im Raum {temperature} und {humidity}, Taupunkt {dew_point}, {outside}). {what} |
| {name}: the risk of mould is over. On the coldest spot of its outer walls the humidity is about {surface} now. | {name}: Die Schimmelgefahr ist vorbei. An der kältesten Stelle der Außenwände beträgt die Luftfeuchte jetzt etwa {surface}. |
| Summer heat | Sommerhitze |
| {name} ({temperature}) | {name} ({temperature}) |
| and | und |
| {more} more room | {more} weiteren Raum |
| {more} more rooms | {more} weiteren Räumen |
| It is cooler outside ({outside}) than in {rooms}. Open the windows to let the warmth out. | Draußen ist es kühler ({outside}) als in {rooms}. Öffne die Fenster, damit die Wärme hinauszieht. |
| The outdoor sensor reads {outside}, cooler than in {rooms}. Open the windows to let the warmth out. | Der Außenfühler zeigt {outside}, das ist kühler als in {rooms}. Öffne die Fenster, damit die Wärme hinauszieht. |
| It is cooler outside ({outside}) than in {rooms}. Switch the cooling off on the dashboard first, then open the windows. That saves electricity.{humidity} | Draußen ist es kühler ({outside}) als in {rooms}. Schalte zuerst die Kühlung im Dashboard aus und öffne dann die Fenster. Das spart Strom.{humidity} |
| The outdoor sensor reads {outside}, cooler than in {rooms}. Switch the cooling off on the dashboard first, then open the windows. That saves electricity.{humidity} | Der Außenfühler zeigt {outside}, das ist kühler als in {rooms}. Schalte zuerst die Kühlung im Dashboard aus und öffne dann die Fenster. Das spart Strom.{humidity} |
| How humid it is outside is not known. | Wie feucht es draußen ist, ist nicht bekannt. |
| It is now warmer outside ({outside}) than in {room}.{close}{perhaps}{stay} | Draußen ist es jetzt wärmer ({outside}) als in {room}.{close}{perhaps}{stay} |
| The outdoor sensor reads {outside}, now warmer than in {room}.{close}{perhaps}{stay} | Der Außenfühler zeigt {outside}, das ist jetzt wärmer als in {room}.{close}{perhaps}{stay} |
| Close the windows: {rooms}. | Schließe die Fenster: {rooms}. |
| Perhaps still open: {rooms}. | Vielleicht noch offen: {rooms}. |
| Open windows in {rooms} can stay open until it is warmer outside than inside there. | Offene Fenster in {rooms} können offen bleiben, bis es draußen wärmer ist als dort drinnen. |
| Airing brings damp in | Lüften bringt Feuchte |
| Better not air {name} for now: the air outside is damper (dew point {outdoor}) than the air in it ({inside}). The dashboard shows when airing does no harm again. | {name}: Jetzt lieber nicht lüften. Die Luft draußen ist feuchter (Taupunkt {outdoor}) als drinnen ({inside}). Das Dashboard zeigt, wann Lüften nicht mehr schadet. |
| Better not air {name} for now: water would probably settle on its walls (dew point outside {outdoor}). The dashboard shows when airing does no harm again. | {name}: Jetzt lieber nicht lüften. An den Wänden würde sich wahrscheinlich Wasser niederschlagen (Taupunkt draußen {outdoor}). Das Dashboard zeigt, wann Lüften nicht mehr schadet. |
| A window in {name} is open and airing brings damp in: the air outside is damper (dew point {outdoor}) than the air in it ({inside}). Close the window. | {name}: Ein Fenster ist offen, und Lüften bringt Feuchte hinein: Die Luft draußen ist feuchter (Taupunkt {outdoor}) als drinnen ({inside}). Schließe das Fenster. |
| A window in {name} is open: water would probably settle on the walls (dew point outside {outdoor}). Close the window. | {name}: Ein Fenster ist offen. An den Wänden würde sich wahrscheinlich Wasser niederschlagen (Taupunkt draußen {outdoor}). Schließe das Fenster. |
| A window in {name} may be open, and airing brings damp in: the air outside is damper (dew point {outdoor}) than the air in it ({inside}). Close it if it is open. | {name}: Vielleicht ist ein Fenster offen, und Lüften bringt Feuchte hinein: Die Luft draußen ist feuchter (Taupunkt {outdoor}) als drinnen ({inside}). Schließe es, falls es offen ist. |
| A window in {name} may be open: water would probably settle on the walls (dew point outside {outdoor}). Close it if it is open. | {name}: Vielleicht ist ein Fenster offen. An den Wänden würde sich wahrscheinlich Wasser niederschlagen (Taupunkt draußen {outdoor}). Schließe es, falls es offen ist. |
| Airing | Lüften |
| Open the windows wide for a few minutes. | Öffne die Fenster für ein paar Minuten weit. |
| {name} about {surface} | {name} etwa {surface} |
| {more} more room is damp too. | Auch {more} weiterer Raum ist feucht. |
| {more} more rooms are damp too. | Auch {more} weitere Räume sind feucht. |
| Air the rooms this morning, the walls are damp: {rooms} on the coldest spot.{more} Outside the air is drier (dew point {outdoor} against {inside} inside at most). {advice} | Lüfte heute Morgen, die Wände sind feucht: {rooms} an der kältesten Stelle.{more} Draußen ist die Luft trockener (Taupunkt {outdoor}, drinnen bis zu {inside}). {advice} |
| Dry air | Trockene Luft |
| {name} about {humidity} | {name} etwa {humidity} |
| {more} more room is dry too. | Auch {more} weiterer Raum ist trocken. |
| {more} more rooms are dry too. | Auch {more} weitere Räume sind trocken. |
| The air has been dry for days: {rooms}.{more} When it is cold outside, air only briefly, with the window wide open: long airing makes the rooms drier. A degree cooler, or laundry drying in the room, raises the humidity a little. | Seit Tagen ist die Luft trocken: {rooms}.{more} Lüfte bei Kälte nur kurz und mit weit geöffnetem Fenster: Langes Lüften macht die Räume trockener. Ein Grad weniger oder Wäsche, die im Raum trocknet, erhöht die Feuchte etwas. |
| Somebody is home, but the rooms are being kept cooler. If you do not want that, end it on the heating dashboard under "More". | Es ist jemand zu Hause, aber die Räume werden kühler gehalten. Möchtest du das nicht, beende es im Heizungs-Dashboard unter „Mehr“. |
| The rooms follow their schedule again. | Die Räume folgen wieder ihrem Zeitplan. |
| The warm-up has begun. | Das Aufheizen hat begonnen. |
| Guest mode | Gastmodus |
| Guest mode is on: the home keeps running. | Der Gastmodus ist an: Zu Hause läuft alles weiter. |
| Guest mode has been on for a day. Switch it off when it is no longer needed. | Der Gastmodus ist seit einem Tag an. Schalte ihn aus, wenn er nicht mehr gebraucht wird. |
| Guest mode has been on for {days} days. Switch it off when it is no longer needed. | Der Gastmodus ist seit {days} Tagen an. Schalte ihn aus, wenn er nicht mehr gebraucht wird. |
| A new phone is on the Wi-Fi. Is a guest staying? | Ein neues Handy ist im WLAN. Bleibt ein Gast? |
| A new phone ({name}) is on the Wi-Fi. Is a guest staying? | Ein neues Handy ({name}) ist im WLAN. Bleibt ein Gast? |
| New phones ({names}) are on the Wi-Fi. Is a guest staying? | Neue Handys ({names}) sind im WLAN. Bleibt ein Gast? |
| {names} and {n} more | {names} und {n} weitere |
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
| No outdoor temperature for {missing}: the season is unknown. The home mode stays as it is; the summer mode sets nothing until the outdoor temperature is back. | Seit {missing} keine Außentemperatur: Die Jahreszeit ist unbekannt. Der Modus bleibt, wie er ist; der Sommermodus stellt nichts um, bis die Außentemperatur wieder da ist. |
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
| Radiator | Heizkörper |
| {text} | {text} |
| {name} has taken about {factor} times as long as usual to warm up, in {count} of its last {of} warm-ups. | {name} braucht etwa {factor}-mal so lange wie sonst zum Aufheizen, bei {count} der letzten {of} Aufheizvorgänge. |
| {name} has taken at least {factor} times as long as usual to warm up, in {count} of its last {of} warm-ups. | {name} braucht mindestens {factor}-mal so lange wie sonst zum Aufheizen, bei {count} der letzten {of} Aufheizvorgänge. |
| {name} has warmed up far more slowly than usual, in {count} of its last {of} warm-ups. | {name} heizt viel langsamer auf als sonst, bei {count} der letzten {of} Aufheizvorgänge. |
| Feel the radiator while it heats: cold at the top means air in it; cold all over means a stuck valve or one that is turned off; hot means that something covers it or that cold air gets in. | Fühle am Heizkörper, während er heizt: Ist er oben kalt, ist Luft darin. Ist er ganz kalt, klemmt das Ventil oder es ist zugedreht. Ist er heiß, verdeckt ihn etwas oder es zieht kalte Luft herein. |
| The thermostat at the radiator warms as it used to: perhaps something covers it, or cold air gets in. | Das Thermostat am Heizkörper erwärmt sich wie sonst: Vielleicht verdeckt etwas den Heizkörper oder es zieht kalte Luft herein. |
| The thermostat at the radiator hardly warms: the radiator seems to stay cold. | Das Thermostat am Heizkörper erwärmt sich kaum: Der Heizkörper bleibt anscheinend kalt. |
| No other room tells whether the building's heating is weaker, so it may be that too. | Kein anderer Raum zeigt, ob die Heizung des Hauses schwächer ist. Es kann also auch an ihr liegen. |
| All rooms warm up more slowly than they used to. That points to the building's heating, not to your radiators. | Alle Räume heizen langsamer auf als früher. Das spricht für die Heizung des Hauses, nicht für deine Heizkörper. |
| Nothing has warmed up since {time}: {rooms}. The building's heating may be off. Feel a radiator; if it is cold, tell the building's management. | Seit {time} Uhr ist nichts warm geworden: {rooms}. Vielleicht ist die Heizung des Hauses aus. Fühle an einem Heizkörper; ist er kalt, sag der Hausverwaltung Bescheid. |
| It is warming again: {rooms}. | Es wird wieder warm: {rooms}. |
| Open the room | Raum öffnen |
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
| Outdoor temperature | Außentemperatur |
| Summer mode | Sommermodus |
| Guest mode | Gastmodus |
| Presence | Anwesenheit |
| On our way | Wir sind unterwegs |
| Day off | Freier Tag |
| Radiator check | Heizkörper-Prüfung |
| Pre-heat | Vorheizen |
| Insights | Auswertung |
| An optional message | Eine optionale Nachricht |
| Window reminder | Fenster-Erinnerung |
| Window guess from a room sensor | Fenstervermutung per Raumsensor |
| Holiday | Urlaub |
| Mould protection | Schimmelschutz |
| Question about a new phone | Frage bei einem neuen Handy |
| Summer hints | Sommerhinweise |
| Airing reminder | Lüftungs-Erinnerung |
| Dry air | Hinweis bei trockener Luft |
| Book of days | Tagebuch |
| Room sensor correction | Fühler-Korrektur |
| The thermostats' ranges | Die Bereiche der Thermostate |
| What {entity} shows | Anzeige von {entity} |
| Room {room} | Raum {room} |
| Something else: {name} | Etwas anderes: {name} |
| {entity}, since about {since} | {entity}, etwa seit {since} Uhr |
| {text} {pollen} | {text} {pollen} |
| Pollen load today: {level}. Shut the windows fully afterwards. | Pollenbelastung heute: {level}. Schließe die Fenster danach ganz. |
| Pollen load today: {level}. | Pollenbelastung heute: {level}. |
| low | gering |
| low to medium | gering bis mittel |
| medium | mittel |
| medium to high | mittel bis hoch |
| high | hoch |

## Cooling

| English | Deutsch |
|---|---|
| Cooling | Kühlung |
| off | aus |
| heating | heizt |
| unknown | unbekannt |
| unavailable | nicht erreichbar |
| missing | nicht vorhanden |
| pending | wartet auf Bestätigung |
| unresponsive | antwortet nicht |
| blocked | lehnt Befehle ab |
| held | angehalten (Geräteprüfung) |
| stale | veraltet |
| unavailable | nicht erreichbar |
| missing | nicht vorhanden |
| the heating is not switched off | die Heizung ist nicht ausgeschaltet |
| it is not known whether the heating is switched off | ob die Heizung ausgeschaltet ist, ist nicht bekannt |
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
| {name}: the air conditioner was on for {count} hours since this count began. {task}. | {name}: Die Klimaanlage war seit Beginn der Zählung {count} Stunden an. {task}. |
| Done | Erledigt |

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
| {name} ended after {ran}: the laundry is probably dry already. | {name} war nach {ran} zu Ende: Die Wäsche ist wahrscheinlich schon trocken. |
| {name} ended after {ran}. Either the laundry is dry already, or it stopped: check the door, the water container and the lint filter. | {name} war nach {ran} zu Ende. Entweder ist die Wäsche schon trocken, oder das Programm hat aufgehört: Prüfe die Tür, den Wasserbehälter und das Flusensieb. |
| The plug of {name} carries more than its limit of {limit} W{reading} for longer than two refreshes. Replace it by a plug that carries the machine; the system does not switch it off. | Über die Steckdose von {name} läuft seit mehr als zwei Messungen mehr als die erlaubten {limit} W{reading}. Ersetze sie durch eine, die für das Gerät ausreicht; das System schaltet sie nicht ab. |
| ({watts} W) | ({watts} W) |
| {name} has run {count} times since this count began. {task}. | {name} ist seit Beginn der Zählung {count}-mal gelaufen. {task}. |
| Done | Erledigt |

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
| The garage door has a problem that a person has to look at and clear first: {problems} | Das Garagentor hat ein Problem, das sich zuerst jemand ansehen und quittieren muss: {problems} |
| Closing is not offered: the configuration names no light barrier (rule G9). | Schließen wird nicht angeboten: In der Konfiguration steht keine Lichtschranke (Regel G9). |
| Home Assistant is still starting (rule G6). | Home Assistant startet noch (Regel G6). |
| The Shelly cannot be reached or the door's contact has not reported, so the state of the door is not known (rule G5). | Der Shelly ist nicht erreichbar oder der Torkontakt hat sich nicht gemeldet, deshalb ist der Zustand des Tors unbekannt (Regel G5). |
| An impulse was sent less than one travel time ago; the next one is possible from {until} (rule G1). | Der letzte Impuls ist weniger als eine Fahrzeit her. Der nächste ist ab {until} Uhr möglich (Regel G1). |
| After a start, or after the Shelly was unreachable, no impulse is sent for one travel time, until {until} (rule G6). | Nach einem Start oder nachdem der Shelly nicht erreichbar war, wird eine Fahrzeit lang kein Impuls gesendet, bis {until} Uhr (Regel G6). |
| The contact says the door is not closed, so opening is not carried out (rule G2). | Der Kontakt meldet, dass das Tor nicht geschlossen ist, deshalb wird nicht geöffnet (Regel G2). |
| The contact says the door is closed, so closing is not carried out (rule G2). | Der Kontakt meldet, dass das Tor geschlossen ist, deshalb wird nicht geschlossen (Regel G2). |
| No phone named in the configuration is at home, so the door is not opened or closed by command (rule G9). A phone whose state is unknown or unavailable counts as not at home. | Keines der Handys aus der Konfiguration ist zu Hause, deshalb wird das Tor nicht per Befehl geöffnet oder geschlossen (Regel G9). Ein Handy mit unbekanntem oder nicht erreichbarem Zustand gilt als nicht zu Hause. |

## Bins

| English | Deutsch |
|---|---|
| Bins | Müll |
| Tomorrow: {names}. | Morgen: {names}. |
| The bin calendar reaches until {date}. Fetch the new one from the city's page, put it on the server as cave/bins.ics and run ./cave apply. | Der Abfallkalender reicht bis zum {date}. Lade den neuen von der Seite der Stadt, lege ihn auf dem Server als cave/bins.ics ab und führe ./cave apply aus. |
| The city's calendar has entries that fit no bin, on {dates}. Add them to match or ignore in cave/bins.yaml and run ./cave apply. | Der Kalender der Stadt hat Einträge, die zu keiner Tonne passen, am {dates}. Ergänze sie in cave/bins.yaml bei match oder ignore und führe ./cave apply aus. |
| {count} more days | {count} weiteren Tagen |
| and | und |
| The bin calendar ends today. Fetch the new one from the city's page, put it on the server as cave/bins.ics and run ./cave apply. | Der Abfallkalender endet heute. Lade den neuen von der Seite der Stadt, lege ihn auf dem Server als cave/bins.ics ab und führe ./cave apply aus. |

## Weather warnings

| English | Deutsch |
|---|---|
| Weather warning | Wetterwarnung |
| Test: weather warning | Test: Wetterwarnung |
| {kind}, {level}, {when}. {hint} | {kind}, {level}, {when}. {hint} |
| {kind}, {level}, {when}, {level} from {since}. {hint} | {kind}, {level}, {when}, {level} ab {since}. {hint} |
| Storm | Sturm |
| Thunderstorm | Gewitter |
| Heavy rain | Starkregen |
| Slippery ice | Glatteis |
| Severe frost | Strenger Frost |
| Heat | Hitze |
| Snow | Schneefall |
| Thaw | Tauwetter |
| Weather | Wetter |
| advance information | Vorabinformation |
| weather warning | Wetterwarnung |
| marked weather | markantes Wetter |
| severe weather | Unwetter |
| extreme weather | extremes Unwetter |
| today | heute |
| tomorrow | morgen |
| Monday | Montag |
| Tuesday | Dienstag |
| Wednesday | Mittwoch |
| Thursday | Donnerstag |
| Friday | Freitag |
| Saturday | Samstag |
| Sunday | Sonntag |
| {time} | {time} Uhr |
| {day} {time} | {day} {time} Uhr |
| {day} {start} to {end} | {day} {start} bis {end} Uhr |
| {first} to {last} | {first} bis {last} |
| and | und |
| Close the window in {names}. | Schließe das Fenster: {names}. |
| Close the windows in {names}. | Schließe die Fenster: {names}. |
| A window in {names} may be open. | Vielleicht ist ein Fenster offen: {names}. |
| Windows in {names} may be open. | Vielleicht sind Fenster offen: {names}. |
| No open window is known. | Es ist kein offenes Fenster bekannt. |
| Check the windows. | Prüfe die Fenster. |
| Paths and roads can be slippery: allow more time. | Wege und Straßen können glatt sein: plane mehr Zeit ein. |
| Protect outdoor water pipes and plants. | Schütze Wasserleitungen und Pflanzen draußen. |
| Keep windows and blinds shut by day. | Halte Fenster und Rollläden tagsüber geschlossen. |
| Allow more time on the way. | Plane unterwegs mehr Zeit ein. |
| Water can stand: look at drains and the cellar. | Wasser kann stehen: sieh nach Abflüssen und Keller. |
| See the dashboard. | Sieh ins Dashboard. |
| Pollen | Pollen |
| Test: pollen | Test: Pollen |
| Pollen load today: {level}. The dashboard shows which kinds. | Pollenbelastung heute: {level}. Welche Arten, zeigt das Dashboard. |
| low | gering |
| low to medium | gering bis mittel |
| medium | mittel |
| medium to high | mittel bis hoch |
| high | hoch |

## Batteries

| English | Deutsch |
|---|---|
| Batteries soon | Bald neue Batterien |
| To change soon: {items}. | Bald zu wechseln: {items}. |
| {name} in about 1 week | {name} in etwa 1 Woche |
| {name} in about {weeks} weeks | {name} in etwa {weeks} Wochen |
| {name} is low now | {name} ist jetzt schwach |
| {name} soon | {name} bald |
| {item} ({count} x {type}) | {item} ({count} x {type}) |
| To buy: {list}. | Zu kaufen: {list}. |
| {count} x {type} | {count} x {type} |
| {soon}{buy} | {soon}{buy} |

## Daily summary

| English | Deutsch |
|---|---|
| Daily summary, {date} | Tagesübersicht, {date} |
| and 1 more to come | und 1 weitere folgt |
| and {count} more to come | und {count} weitere folgen |
| Open dashboard | Dashboard öffnen |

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
| {name}: not recorded, because the value is there already or the phone was not asked for it. See the costs view. | {name}: Nicht gespeichert, weil der Wert schon da ist oder das Handy nicht danach gefragt wurde. Siehe Kostenansicht. |
| {name}: this reading needs the value of the reference date before it. Enter the reference-date value, the one the display shows after "M". | {name}: Zu dieser Ablesung fehlt der Wert vom Stichtag davor. Gib den Stichtagswert ein (den das Display nach „M“ zeigt). |
| {name}: the reading after the reference date ({days}) needs the reference-date value, the one the display shows after "M". Enter it with the form on the costs view: [Enter it]\({path}). | {name}: Für die Ablesung nach dem Stichtag ({days}) fehlt der Stichtagswert (den das Display nach „M“ zeigt). Gib ihn im Formular der Kostenansicht ein: [Eingeben]\({path}). |
| Note the current value of each allocator (the value without a letter, shown for two seconds) and enter it on the costs view: [Enter the readings]\({path}). {lines} | Lies den aktuellen Wert jedes Heizkostenverteilers ab (den Wert ohne Buchstaben, zwei Sekunden sichtbar) und gib ihn in der Kostenansicht ein: [Werte eingeben]\({path}). {lines} |
| The allocators' readings are due. Enter them on the costs view. | Die Heizkostenverteiler sind abzulesen. Gib die Werte in der Kostenansicht ein. |
| - {name} | - {name} |
| - {name} (last read on {day}) | - {name} (zuletzt am {day}) |
| "{reply}" is not a number | „{reply}“ ist keine Zahl |
| {when} lies in the future | {when} liegt in der Zukunft |
| a display never shows a value below 0 | ein Display zeigt nie einen Wert unter 0 |
| a reference-date value is never below 0 | ein Stichtagswert ist nie kleiner als 0 |
| {when} is before {name}'s first allocator started on {start} | {when} liegt vor dem Start des ersten Verteilers von {name} am {start} |
| no reference date lies between this reading and the one before it, so there is no reference-date value to enter with it | zwischen dieser und der letzten Ablesung liegt kein Stichtag, deshalb gibt es keinen Stichtagswert dazu |
| the reference-date value {value} is lower than {previous}, read on {when} before the reference date | der Stichtagswert {value} ist kleiner als {previous}, abgelesen am {when} vor dem Stichtag |
| the reference-date value {value} is higher than the current value {current}, but these displays keep counting after the reference date | der Stichtagswert {value} ist größer als der aktuelle Wert {current}, aber diese Displays zählen nach dem Stichtag weiter |
| the reference-date value {value} is higher than the final value {final} of the allocator {serial} | der Stichtagswert {value} ist größer als der Endwert {final} des Verteilers {serial} |
| {value} does not fit the reference-date value {known} of {day}: these displays only count up | {value} passt nicht zum Stichtagswert {known} vom {day}: Diese Displays zählen nur hoch |
| {value} is lower than {previous}, read on {when}. These displays keep counting after the reference date (display_restarts: false in costs.yaml); a lower value is accepted only after an exchange of the allocator, entered in costs.yaml and applied | {value} ist kleiner als {previous}, abgelesen am {when}. Diese Displays zählen auch nach dem Stichtag weiter (display_restarts: false in costs.yaml); ein kleinerer Wert geht nur nach einem in costs.yaml eingetragenen und angewendeten Gerätetausch |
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
| Subscribing to the allocators' telegrams through Home Assistant's MQTT failed, so not every telegram arrives; it is tried again, and the log says why | Die Telegramme der Verteiler konnten nicht über die MQTT-Integration von Home Assistant abonniert werden, deshalb kommt nicht jedes an; es wird erneut versucht, das Protokoll nennt den Grund |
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
| Estimated: a month without a reading at each end, and the running one, are spread over the days by the heating's hours. | Geschätzt: Monate ohne Ablesung an beiden Enden und der laufende Monat werden nach den Heizstunden auf die Tage verteilt. |
| Rough euros: scaled from the advance payment, which also covers hot water. They cannot tell a refund or a back payment. | Grobe Euro: aus der Vorauszahlung hochgerechnet, die auch das Warmwasser enthält. Eine Rückzahlung oder Nachzahlung lässt sich daraus nicht ablesen. |
| Provisional euros: priced with a price that is not the bill of their period. | Vorläufige Euro: mit einem Preis gerechnet, der nicht aus der Abrechnung dieses Zeitraums stammt. |
| The cooling's energy is unverified until it has been compared with a meter. | Der Kühlstrom ist ungeprüft, bis er mit einem Zähler verglichen wurde. |
| Raw units: a scale or rating factor is unknown, so they cannot be added to rated ones. | Roheinheiten: Ein Umrechnungsfaktor fehlt, sie lassen sich nicht mit bewerteten vergleichen. |
| The base share is not known for every day, so these euros leave part of it out. | Der Grundkostenanteil ist nicht für jeden Tag bekannt, diese Euro enthalten ihn nur teilweise. |
| Some euros are missing: not every day or hour with consumption has a price. | Manche Euro fehlen: Nicht jeder Tag und jede Stunde mit Verbrauch hat einen Preis. |
| Some hours of a counter are held as implausible and are not in the figures. | Einige Stunden eines Zählers sind als unplausibel zurückgehalten und fehlen in den Zahlen. |
| unknown | unbekannt |
| phone | Handy |
| dashboard | Dashboard |
| radio | Funk |
| service | Dienst |
| {month}-{day} | {day}.{month}. |
| {name}: the reading {value} of {day} ({source}) is higher than {month_value}, the value the allocator sends for the end of {month}; check the reading and correct it | {name}: Der Wert {value} vom {day} ({source}) ist größer als {month_value}, den der Verteiler als Monatsendwert zum {month} sendet. Prüfe und korrigiere die Ablesung |
| {name}: the allocator {serial} sends {sent} as its reference date, but costs.yaml says {day}; its reference-date values are not used until they agree | {name}: Verteiler {serial} sendet als Stichtag {sent}, in costs.yaml steht {day}. Seine Stichtagswerte werden erst genutzt, wenn beides übereinstimmt |
| {name}: the allocator {serial} sends no reference date, since {since}, so its telegrams do not show that its period ended {ended}; its radio readings wait for the new period. Enter a reading on the phone or the dashboard meanwhile | {name}: Verteiler {serial} sendet seit {since} keinen Stichtag, seine Telegramme zeigen nicht, dass der Zeitraum am {ended} endete. Die Funkwerte warten auf den neuen Zeitraum. Trage die Werte solange am Handy oder im Dashboard ein |
| {name}: the allocator {serial} still sends the period that ended {ended}, since {since} (its clock is behind?); its radio readings wait for the new period. Enter a reading on the phone or the dashboard meanwhile | {name}: Verteiler {serial} sendet seit {since} noch den Zeitraum, der am {ended} endete (Uhr nachgehend?). Die Funkwerte warten auf den neuen Zeitraum. Trage die Werte solange am Handy oder im Dashboard ein |
| {name}: no telegram of the allocator {serial} has arrived since {since}: out of the receiver's range, a version of the device that wmbusmeters' driver does not handle, or a serial number in costs.yaml that is not this allocator's? Enter the readings on the phone or the dashboard meanwhile | {name}: Seit {since} kein Telegramm von Verteiler {serial}: außer Reichweite, eine Geräteversion, die wmbusmeters nicht kennt, oder eine falsche Seriennummer in costs.yaml? Trage die Werte solange am Handy oder im Dashboard ein |
| {name}: the radio telegrams of the allocator {serial} cannot be decrypted: {reason} | {name}: Die Funktelegramme von Verteiler {serial} lassen sich nicht entschlüsseln: {reason} |
| {name}: the radio telegrams of the allocator {serial} cannot be decoded: {reason} | {name}: Die Funktelegramme von Verteiler {serial} lassen sich nicht auslesen: {reason} |
| {name}: a value received by radio could not be recorded: {reason} | {name}: Ein per Funk empfangener Wert wurde nicht gespeichert: {reason} |
| {parts} | {parts} |
| {parts} | nicht berechenbar ({parts}) |
| {first} to {last} | {first} bis {last} |
| the bill {start} to {end} | Abrechnung {start} bis {end} |
| the price of the bill {start} to {end} | Preis der Abrechnung {start} bis {end} |
| the price from the landlord | Preis vom Vermieter |
| the price from the metering company | Preis vom Messdienstleister |
| the advance payment | Vorauszahlung |
| base share, {source} | Grundkosten, {source} |
| Estimated: the units read between two readings spread over the days by the room's degree-hours, and after the last reading the allocator's factor times the degree-hours. The days add up to each reading exactly; a single day can be off by half or more when its weather differs from the month's mean. | Geschätzt: Die Einheiten zwischen zwei Ablesungen sind nach den Gradstunden des Raums auf die Tage verteilt, nach der letzten Ablesung gilt der Faktor des Verteilers mal die Gradstunden. Die Tage ergeben zusammen genau jede Ablesung. Ein einzelner Tag kann um die Hälfte oder mehr danebenliegen, wenn sein Wetter vom Monatsmittel abweicht. |
| spread over the days by the room's degree-hours | nach den Gradstunden des Raums auf die Tage verteilt |
| spread evenly: the radiators were off throughout and the allocator still counted | gleichmäßig verteilt: Die Heizkörper waren durchgehend aus und der Verteiler hat trotzdem gezählt |
| spread by the table's degree-days: the heating's hours are not known for it | nach den Gradtagen der Tabelle verteilt: Die Heizstunden sind dafür nicht bekannt |
| after the last reading: the allocator's factor times the degree-hours | nach der letzten Ablesung: Faktor des Verteilers mal Gradstunden |
| no estimate after the last reading yet: it needs an interval between two readings with known degree-hours | nach der letzten Ablesung noch keine Schätzung, dafür braucht es einen Abschnitt zwischen zwei Ablesungen mit bekannten Gradstunden |
| the units of this interval are not known | die Einheiten dieses Abschnitts sind nicht bekannt |
| {name} has no readings at the edges of this period | {name}: keine Ablesungen an Anfang und Ende dieses Zeitraums |
| {name}: no price for {first} to {last} | {name}: kein Preis für {first} bis {last} |
| {name}: no price for {day} | {name}: kein Preis für den {day} |
| {name}: scale or factor unknown | {name}: Skala oder Faktor unbekannt |
| {name}: the scale or rating factor is unknown | {name}: Die Skala oder der Bewertungsfaktor ist unbekannt |
| {name} has no estimate for {day} | {name}: keine Schätzung für den {day} |
| {name} has no readings yet | {name}: noch keine Ablesungen |
| {name} has no readings before {day} | {name}: keine Ablesungen vor dem {day} |
| {name} has no estimate for all of {day} | {name}: keine Schätzung für den ganzen {day} |
| {name} has no estimate for all of {day}: {why} | {name}: keine Schätzung für den ganzen {day}: {why} |
| Rough euros spread the advance payment over the months, rooms and radiators by their units; they add up to the advance payments and cannot foretell a refund or a back payment. | Grobe Euro verteilen die Vorauszahlung nach den Einheiten auf Monate, Räume und Heizkörper. Sie ergeben zusammen die Vorauszahlungen und sagen keine Rückzahlung oder Nachzahlung voraus. |
| The advance payment also covers hot water, so these rough euros are rougher still. | Die Vorauszahlung enthält auch das Warmwasser, deshalb sind diese groben Euro noch gröber. |
| They spread euros over raw units, because a scale or factor is unknown. | Sie verteilen die Euro nach Roheinheiten, weil eine Skala oder ein Faktor unbekannt ist. |
| Before a year of readings, the year is extrapolated by its degree-days. | Solange noch kein Jahr abgelesen ist, wird das Jahr nach seinen Gradtagen hochgerechnet. |
| Shares of raw units: while a scale or rating factor is unknown, they may differ from what will be billed. | Anteile an Roheinheiten: Solange eine Skala oder ein Bewertungsfaktor unbekannt ist, können sie von der Abrechnung abweichen. |
| Raw units of the radiators are added up, which is no fair sum while their rating factors differ. Nothing is corrected for the weather. | Addiert werden die Roheinheiten der Heizkörper, was bei verschiedenen Bewertungsfaktoren keine faire Summe ist. Das Wetter wird nicht herausgerechnet. |
| The whole flat. | Die ganze Wohnung. |
| Rooms: {rooms}. | Räume: {rooms}. |
| Changes less than 28 days apart are judged as one: {days}. | Änderungen mit weniger als 28 Tagen Abstand werden als eine beurteilt: {days}. |
| {low} to {high} % fewer units at equal weather. | {low} bis {high} % weniger Einheiten bei gleichem Wetter. |
| {low} to {high} % more units at equal weather. | {low} bis {high} % mehr Einheiten bei gleichem Wetter. |
| Waiting. | Noch offen. |
| Cannot tell. | Nicht zu erkennen. |
| Cannot tell yet. | Noch nicht zu erkennen. |
| A reading on or after {day} helps. | Eine Ablesung ab dem {day} hilft weiter. |
| The reference-date value of {radiator} is missing, the one the display shows after "M". | Für {radiator} fehlt der Stichtagswert (den das Display nach „M“ zeigt). |
| The units of {radiator} are not known: its readings go down. | Die Einheiten von {radiator} sind unbekannt: Die Ablesungen werden kleiner. |
| {radiator} was not read when the other radiators were. | {radiator} wurde nicht zusammen mit den anderen Heizkörpern abgelesen. |
| Too small to be seen here: a change of less than about {percent} % does not show. The calculator says what such a change should bring. | Zu klein, um es hier zu sehen: Eine Änderung unter etwa {percent} % zeigt sich nicht. Der Rechner sagt, was so eine Änderung bringen müsste. |
| The other rooms changed the same way, so the building or the season may be the cause. | Die anderen Räume haben sich genauso verändert. Das kann am Gebäude oder an der Jahreszeit liegen. |
| The rating factor of {radiator} is not known. | Der Bewertungsfaktor von {radiator} ist nicht bekannt. |
| The outdoor temperature is not known for enough of the days. Enter the month's mean in costs.yaml or name an outdoor sensor. | Die Außentemperatur ist nicht für genügend Tage bekannt. Trag das Monatsmittel in costs.yaml ein oder nenne einen Außenfühler. |
| There was hardly any heating before the change, so there is nothing to compare with. | Vor der Änderung wurde kaum geheizt, es gibt also nichts zum Vergleichen. |
| There are less than 14 days of readings before the change. | Vor der Änderung liegen weniger als 14 Tage Ablesungen vor. |
| The next change, or 180 days, came before 14 days of readings after this one. | Die nächste Änderung oder die Grenze von 180 Tagen kam, bevor 14 Tage Ablesungen danach vorlagen. |
| The heating was turned down on far more days of one side. | Auf einer Seite war die Heizung an viel mehr Tagen heruntergeregelt. |
| Judged from the first {days} days of readings after the change. | Beurteilt anhand der ersten {days} Tage mit Ablesungen nach der Änderung. |
| The next look is with a reading from {day}. | Die nächste Prüfung folgt mit einer Ablesung ab dem {day}. |
| Before: {first} to {last}, {days} days, {units} units, {degree_days} degree-days. | Vorher: {first} bis {last}, Tage: {days}, Einheiten: {units}, Gradtage: {degree_days}. |
| After: {first} to {last}, {days} days, {units} units, {degree_days} degree-days. | Nachher: {first} bis {last}, Tage: {days}, Einheiten: {units}, Gradtage: {degree_days}. |
| These are units as the displays show them, not rated ones. | Das sind Einheiten wie auf dem Display, nicht bewertet. |
| The two sides lie {days} days apart. | Zwischen beiden Seiten liegen {days} Tage. |
| {name}: {before} units before, {after} after | {name}: vorher {before} Einheiten, nachher {after} |
| {line}, {percent} % fewer. | {line}, {percent} % weniger. |
| {line}, {percent} % more. | {line}, {percent} % mehr. |
| {line}. | {line}. |
| The rooms without a change, over the same days: {rooms}. | Die Räume ohne Änderung in denselben Tagen: {rooms}. |
| In the middle they counted {percent} % fewer units. | Im mittleren Wert haben sie {percent} % weniger Einheiten gezählt. |
| In the middle they counted {percent} % more units. | Im mittleren Wert haben sie {percent} % mehr Einheiten gezählt. |
| Fewer than three other rooms can serve as a witness, so the range is wider. | Weniger als drei andere Räume taugen zum Vergleich, deshalb ist die Spanne breiter. |
| The change is of the whole flat, so no other room can be a witness and the range is wider. | Die Änderung betrifft die ganze Wohnung. Deshalb kann kein anderer Raum zum Vergleich dienen, und die Spanne ist breiter. |
| That is about {low} to {high} of 100 units of the flat less, if the other rooms stay as they are. | Das sind etwa {low} bis {high} von 100 Einheiten der Wohnung weniger, wenn die anderen Räume so bleiben. |
| That is about {low} to {high} of 100 units of the flat more, if the other rooms stay as they are. | Das sind etwa {low} bis {high} von 100 Einheiten der Wohnung mehr, wenn die anderen Räume so bleiben. |
| {room}: mean target {before} °C before, {after} °C after. | {room}: mittlere Zieltemperatur vorher {before} °C, nachher {after} °C. |
| {room}: heating wanted on {before} hours a day before, {after} after. | {room}: Heizung gewollt vorher {before} Stunden am Tag, nachher {after}. |
| {room}: the comfort temperature was different after the change. | {room}: Die Komforttemperatur war nach der Änderung anders. |
| {room}: the eco temperature was different after the change. | {room}: Die Absenktemperatur war nach der Änderung anders. |
| {room}: the heating hours were different after the change. | {room}: Die Heizzeiten waren nach der Änderung anders. |
| The heating was turned down on more days before the change. | Vor der Änderung war die Heizung an mehr Tagen heruntergeregelt. |
| The heating was turned down on more days after the change. | Nach der Änderung war die Heizung an mehr Tagen heruntergeregelt. |
| no readings in this period | nichts in diesem Zeitraum |
| no reading after the reference date yet | noch nichts nach dem Stichtag |
| no reading at an edge of the period | unbekannt (am Anfang oder Ende des Zeitraums fehlt eine Ablesung) |
| the scale or rating factor is unknown | unbekannt (Skala oder Bewertungsfaktor fehlt) |
| {why} | nicht berechenbar ({why}) |
| no readings in the period | nichts im Zeitraum |
| no readings in this period: the bill gives its price to the periods after it | unbekannt (keine Ablesungen in diesem Zeitraum; die Abrechnung liefert ihren Preis für die Zeiträume danach) |
| "{change}" is not a change the calculator knows | „{change}“ ist keine Änderung, die der Rechner kennt |
| "{room}" is not a room of the cost configuration | „{room}“ ist kein Raum der Kostenkonfiguration |
| the period ends on {end} but has no first day: give the first day (from) too, or neither for the default period | der Zeitraum endet am {end}, hat aber keinen ersten Tag: Gib auch den ersten Tag (ab) an, oder keinen der beiden für den Standardzeitraum |
| the period's end {end} lies before its start {start} | das Ende des Zeitraums {end} liegt vor seinem Anfang {start} |
| {room} ({radiators}): the system does not drive its radiators, so it has no degree-hours | {room} ({radiators}): Das System steuert die Heizkörper dort nicht, deshalb gibt es keine Gradstunden |
| {name}: {count} reading interval(s) with positive degree-hours covering {days} days from {start} to {end}; the calculator needs at least {least} covering {span} days | {name}: zu wenige oder zu kurze Ableseabschnitte mit Gradstunden: {count} mit zusammen {days} Tagen ({start} bis {end}), der Rechner braucht mindestens {least} mit zusammen {span} Tagen |
| no radiator in the chosen rooms has readings | kein Heizkörper in den gewählten Räumen hat Ablesungen |
| {name} keeps its schedule while the home is away (follows_away: false in heating.yaml), so days away change nothing in it. | {name} behält bei Abwesenheit den Wochenplan (follows_away: false in heating.yaml), deshalb ändern Tage unterwegs dort nichts. |
| The outdoor temperature is the table's long-term monthly mean for some of these months, not the real one: a month 2 K colder than its mean, at about 15 K between inside and outside, makes the factor and the stated saving about 13 % too large. Entering the real monthly values (outdoor_temperatures.months in costs.yaml) removes most of it. | Als Außentemperatur gilt für einige dieser Monate das langjährige Monatsmittel der Tabelle, nicht der echte Wert: Ein Monat, der 2 K kälter als sein Mittel war, macht bei etwa 15 K zwischen innen und außen den Faktor und die genannte Ersparnis um etwa 13 % zu groß. Mit den echten Monatswerten (outdoor_temperatures.months in costs.yaml) verschwindet das meiste davon. |
| This is a longer or deeper setback: it saves less than its degree-hours say, because the room and its walls keep heat through the setback and are warmed again afterwards. | Das ist eine längere oder tiefere Absenkung: Sie spart weniger, als ihre Gradstunden sagen, weil Raum und Wände während der Absenkung Wärme halten und danach wieder aufgeheizt werden. |
| Heat stored in the walls is not modelled: the room follows a changed target with a delay. | Die in den Wänden gespeicherte Wärme ist nicht berücksichtigt: Der Raum folgt einer geänderten Zieltemperatur mit Verzögerung. |
| Heat from and to the neighbours' flats is not modelled. | Wärme aus den Nachbarwohnungen und dorthin ist nicht berücksichtigt. |
| The sun, cooking and people are not modelled. | Sonne, Kochen und Personen sind nicht berücksichtigt. |
| The allocators' start temperature is not modelled: a lukewarm radiator may count nothing. | Die Starttemperatur der Verteiler ist nicht berücksichtigt: An einem lauwarmen Heizkörper zählen sie womöglich nichts. |
| The building's own regulation of the flow temperature is not modelled. | Die Regelung der Vorlauftemperatur durch das Haus ist nicht berücksichtigt. |
| The price per unit depends on the whole building's consumption, so a saving of the flat changes the price only a little and the units a lot. | Der Preis je Einheit hängt vom Verbrauch des ganzen Hauses ab. Sparst du in der Wohnung, ändert sich der Preis nur wenig, die Einheiten aber deutlich. |
| A saving reduces only the consumption share of the bill; the base share stays. | Sparen senkt nur den Verbrauchsanteil der Abrechnung, die Grundkosten bleiben. |
| A widely repeated rule of thumb says each kelvin less saves about 6 % of the heating energy (BUND Naturschutz); the Umweltbundesamt says only that every degree less saves energy. The figure above is this flat's own. | Eine oft genannte Faustregel sagt, jedes Grad weniger spare etwa 6 % Heizenergie (BUND Naturschutz). Das Umweltbundesamt sagt nur, dass jedes Grad weniger Energie spart. Die Zahl oben ist die eigene dieser Wohnung. |
| the scale or rating factor of an allocator is unknown | die Skala oder der Bewertungsfaktor eines Verteilers ist unbekannt |
| no price covers {day} | für den {day} gilt kein Preis |
| no price covers {first} to {last} ({count} days with a change) | für {first} bis {last} gilt kein Preis (Tage mit einer Änderung: {count}) |
| Counted up to the last full hour, from Home Assistant's hourly statistics. | Gezählt bis zur letzten vollen Stunde, aus den Stundenstatistiken von Home Assistant. |
| Unverified: the unit's own energy counter, not yet compared with a metering plug or the flat's meter (the hardware acceptance checklist; cooling.verified in costs.yaml). | Ungeprüft: der eigene Energiezähler des Geräts, noch nicht mit einer Messsteckdose oder dem Wohnungszähler verglichen (Hardware-Abnahmeliste; cooling.verified in costs.yaml). |
| no electricity price is configured ({section}.prices or {section}.price_entity) | es ist kein Strompreis eingetragen ({section}.prices oder {section}.price_entity) |
| no electricity price covers {count} hour(s) with energy, {span} | für Stunden mit Verbrauch gilt kein Strompreis ({span}, Anzahl: {count}) |
| another room's hours have no price | Stunden eines anderen Raums haben keinen Preis |
| Coarser than the heating's answer: the PortaSplit regulates on its own sensor near the floor, and the sun on the room, the window kept ajar for the refrigerant line and the hours it runs decide more of its electricity than the outdoor temperature does. | Gröber als die Antwort für die Heizung: Die PortaSplit regelt nach ihrem eigenen Fühler in Bodennähe, und die Sonne im Raum, das für die Kältemittelleitung gekippte Fenster und die Laufzeit bestimmen ihren Stromverbrauch stärker als die Außentemperatur. |
| For some of the hours cooled the outdoor temperature is the table's long-term monthly mean, not a measured one: name the outdoor unit's temperature sensor (outdoor_temperature under cooling.rooms) for a better answer. | Für einige der gekühlten Stunden gilt als Außentemperatur das langjährige Monatsmittel der Tabelle, kein gemessener Wert: Trage den Temperaturfühler des Außengeräts ein (outdoor_temperature unter cooling.rooms), dann wird die Antwort besser. |
| The same hours are recomputed with the changed target: a higher target would also have started the unit later and less often, which this does not model. | Es werden dieselben Stunden mit der geänderten Zieltemperatur neu berechnet: Bei höherer Zieltemperatur wäre das Gerät auch später und seltener angelaufen, das ist nicht berücksichtigt. |
| The counter is the unit's own; it was compared with a meter on the checklist's day only. | Der Zähler ist der des Geräts. Er wurde nur am Tag der Abnahme mit einem Messgerät verglichen. |
| no cooling costs are configured (cooling in costs.yaml) | es sind keine Kühlkosten eingerichtet (cooling in costs.yaml) |
| "{room}" is not a cooled room of the cost configuration | „{room}“ ist kein gekühlter Raum der Kostenkonfiguration |
| the energy counter has not been compared with a meter yet (the hardware acceptance checklist; cooling.verified in costs.yaml): the calculator needs {days} days of verified counter | der Energiezähler wurde noch nicht mit einem Messgerät verglichen (Hardware-Abnahmeliste; cooling.verified in costs.yaml): Der Rechner braucht {days} Tage mit geprüftem Zähler |
| {name}: {count} day(s) of verified counter without a held hour from {first} to {end}; the calculator needs at least {least} | {name}: Tage mit geprüftem Zähler ohne zurückgehaltene Stunde von {first} bis {end}: {count}, der Rechner braucht mindestens {least} |
| {name}: the unit cooled no hour with the outdoor temperature above the target from {first} to {end}, so the counter cannot be related to the weather | {name}: Von {first} bis {end} hat das Gerät in keiner Stunde gekühlt, in der es draußen wärmer als die Zieltemperatur war. Der Zähler lässt sich so nicht mit dem Wetter vergleichen |

## The `cave` command

| English | Deutsch |
|---|---|
| cave update | cave: Update |
| cave backup | cave: Sicherung |
| cave restore | cave: Wiederherstellung |
| cave offsite | cave: Sicherung außer Haus |
| no message | keine Meldung |
| checkout | Arbeitskopie |
| healthy | in Ordnung |
| not healthy: {problems} | nicht in Ordnung: {problems} |
| {holder} is running; try again when it has finished | Gerade läuft {holder}. Versuche es danach noch einmal |
| a backup | eine Sicherung |
| a restore | eine Wiederherstellung |
| apply | `cave apply` |
| bootstrap | `cave bootstrap` |
| another update | ein anderes Update |
| a configuration check | eine Konfigurationsprüfung |
| the release check | die Update-Suche |
| another command | ein anderer cave-Befehl |
| Run the same `sudo ./cave restore` again, restore another archive, or put the state from before back with `sudo ./cave restore --undo` (docs/operations.md, 'A restore that cannot finish'). | Starte dieselbe Wiederherstellung mit `sudo ./cave restore` noch einmal, stelle eine andere Sicherung wieder her oder hole mit `sudo ./cave restore --undo` den Stand von davor zurück (docs/operations.md, 'A restore that cannot finish'). |
| docker compose config failed: {cause} | `docker compose config` ist fehlgeschlagen: {cause} |
| docker compose ps failed: {cause} | `docker compose ps` ist fehlgeschlagen: {cause} |
| docker compose ps gave output that is not JSON | `docker compose ps` lieferte kein JSON |
| {service}: no container | {service}: kein Container |
| {service}: {state} | {service}: {state} |
| {service}: not running | {service}: läuft nicht |
| {service}: health check {health} | {service}: {health} |
| Home Assistant API: {cause} | Home-Assistant-API: {cause} |
| Home Assistant is {state}, not RUNNING | Home Assistant ist noch nicht fertig gestartet (Zustand: {state}) |
| in an unknown state | unbekannt |
| Home Assistant is in recovery or safe mode: its configuration is broken | Home Assistant läuft im Wiederherstellungs- oder abgesicherten Modus: Die Konfiguration ist fehlerhaft |
| Home Assistant has not set up {domain}: it has no config entry of it | Home Assistant hat {domain} nicht eingerichtet: Es gibt keinen Eintrag dafür |
| Home Assistant's config entry of {domain} is {states}, not loaded | Home Assistant konnte {domain} nicht laden (Zustand: {states}) |
| {domain} has no applied file {name}, so {consequence}: run `sudo -u cave ./cave apply`, or restore the file from a backup | Für {domain} fehlt die Datei {name}, deshalb {consequence}. Führe `sudo -u cave ./cave apply` aus oder hole die Datei aus einer Sicherung |
| the heating runs no room | wird kein Raum geheizt |
| {domain} refused its applied file {name}: Home Assistant's repair notice of it says why | {domain} nimmt die Datei {name} nicht an. Den Grund findest du in Home Assistant unter Reparaturen |
| CAVE_MQTT_USER is {user}, but the broker's access control list (mosquitto/acl) gives Home Assistant's topics to the login {home} alone, so Home Assistant would get none. Set CAVE_MQTT_USER={home} in .env, run `sudo ./cave update` (it writes the broker's password file), `./cave up` and `./cave bootstrap`, which gives Home Assistant's MQTT entry the login of .env. | CAVE_MQTT_USER ist {user}, die Zugriffsliste des Brokers (mosquitto/acl) gibt die Themen von Home Assistant aber nur dem Login {home}. Home Assistant würde nichts empfangen. Setze in .env CAVE_MQTT_USER={home} und führe dann nacheinander `sudo ./cave update`, `./cave up` und `./cave bootstrap` aus. |
| {units} missing | es fehlt: {units} |
| {units} not enabled | {units} nicht aktiviert |
| {units} failed | {units} fehlgeschlagen |
| {units} out of date | {units} veraltet |
| {units} not right (owner, mode, or not a directory) | {units} nicht in Ordnung (Eigentümer, Rechte oder kein Verzeichnis) |
| {units} {state} | {units} {state} |
| The Install button in Home Assistant is not set up: {problem}. `{command}` sets it up; until then Home Assistant refuses Install and the check for updates, and the nightly update and `sudo ./cave update` work as before. | Der Installieren-Knopf in Home Assistant ist nicht eingerichtet: {problem}. Führe auf dem Server `{command}` aus. Bis dahin funktionieren der Knopf und die Suche nach Updates nicht; das nächtliche Update und `sudo ./cave update` laufen wie bisher. |
| No backup was made: the update to {release} was interrupted ({phase}) and the state may be incomplete. `sudo ./cave update --recover` finishes it; the next backup then runs as usual. | Keine Sicherung: Das Update auf {release} wurde unterbrochen ({phase}), der Stand ist vielleicht unvollständig. Führe `sudo ./cave update --recover` aus, um es abzuschließen; danach läuft die nächste Sicherung wie gewohnt. |
| No backup was made: a restore of {archive} was interrupted and the state may be half restored. {way_out} | Keine Sicherung: Die Wiederherstellung von {archive} wurde unterbrochen, der Stand ist vielleicht nur halb wiederhergestellt. {way_out} |
| No backup was made: {busy}. | Keine Sicherung: {busy}. |
| The backup failed: {cause}. No new archive was written; older ones are kept. | Die Sicherung ist fehlgeschlagen: {cause}. Kein neues Archiv; die älteren bleiben erhalten. |
| The backup failed: {cause}. No new archive was written | Die Sicherung ist fehlgeschlagen: {cause}. Kein neues Archiv |
| Backup {name} written to {directory} ({size:.1f} MiB, {databases} database(s) copied online) | Sicherung {name} in {directory} gespeichert ({size:.1f} MiB, Datenbanken im Betrieb kopiert: {databases}) |
| ; WARNING: {files} could not be read as a SQLite database (damaged?) and was archived as it is | ; WARNUNG: {files} war nicht als SQLite-Datenbank lesbar (beschädigt?) und wurde unverändert archiviert |
| ; {file} was left out ({why}) | ; {file} wurde ausgelassen ({why}) |
| ; {count} symbolic link(s) pointing outside their directory were left out ({links}) | ; ausgelassene symbolische Links, die aus ihrem Verzeichnis hinauszeigen: {count} ({links}) |
| ; {removed} older archive(s) removed, {left} left | ; ältere Archive gelöscht: {removed}, noch da: {left} |
| ; to make room in {directory}, {deleted} archive(s) were deleted, among them some that would have been kept: {left} left there | ; um in {directory} Platz zu schaffen, wurden Archive gelöscht: {deleted}, darunter welche, die sonst geblieben wären; noch da: {left} |
| ({names} written within the last 7 days had to go too) | (auch {names} aus den letzten 7 Tagen musste weichen) |
| ; WARNING: deleting in {directory} did not free its space (a file system with snapshots?): no more archives are deleted there for room until {needed:.0f} MiB are free | ; WARNUNG: Löschen in {directory} hat keinen Platz freigegeben (ein Dateisystem mit Schnappschüssen?): Dort wird für Platz nichts mehr gelöscht, bis {needed:.0f} MiB frei sind |
| ; WARNING: room is short in {directory} and none of its newest archives can be read whole, so nothing was deleted there | ; WARNUNG: In {directory} ist der Platz knapp, und keines der neuesten Archive ließ sich vollständig lesen; dort wurde nichts gelöscht |
| The backup failed: there is not enough room in the backup directory {directory}: about {needed:.0f} MiB are needed and {free:.0f} MiB are free. No new archive was written | Die Sicherung ist fehlgeschlagen: Im Sicherungsverzeichnis {directory} ist nicht genug Platz: Etwa {needed:.0f} MiB werden gebraucht, {free:.0f} MiB sind frei. Kein neues Archiv |
| The backup failed: the disk of the backup directory {directory} filled up while the archive was written; {free:.0f} MiB are free. No new archive was written | Die Sicherung ist fehlgeschlagen: Die Platte des Sicherungsverzeichnisses {directory} lief beim Schreiben voll; {free:.0f} MiB sind frei. Kein neues Archiv |
| the new archive was not whole when read back from the disk and was removed | das neue Archiv war beim Zurücklesen nicht vollständig und wurde entfernt |
| . There is not enough room at the second place {directory} (about {needed:.0f} MiB are needed, {free:.0f} MiB are free): the copy was not made | . Am zweiten Ort {directory} ist nicht genug Platz (etwa {needed:.0f} MiB nötig, {free:.0f} MiB frei): Die Kopie wurde nicht angelegt |
| the copy did not read back as the archive is and was removed | die zurückgelesene Kopie stimmte nicht mit dem Archiv überein und wurde entfernt |
| ; WARNING: {directory} is on the server's own disk (a drive that is not mounted?): the copy there protects against nothing | ; WARNUNG: {directory} liegt auf der Platte des Servers selbst (Laufwerk nicht eingehängt?): Die Kopie dort schützt vor nichts |
| ; {directory} is the backup directory itself: no second copy was made | ; {directory} ist das Sicherungsverzeichnis selbst: keine zweite Kopie |
| . The copy to CAVE_BACKUP_COPY_TO={directory} FAILED: it is not a directory (not mounted?); nothing was created there | . Die Kopie nach CAVE_BACKUP_COPY_TO={directory} ist FEHLGESCHLAGEN: kein Verzeichnis (nicht eingehängt?); dort wurde nichts angelegt |
| ; copied to {directory} | ; nach {directory} kopiert |
| . The copy to {directory} FAILED: {cause} | . Die Kopie nach {directory} ist FEHLGESCHLAGEN: {cause} |
| it is a symbolic link to {link}, which is absolute or contains '..' | symbolischer Link auf {link}, der absolut ist oder '..' enthält |
| it is neither a regular file nor a symbolic link | weder eine normale Datei noch ein symbolischer Link |
| it was replaced by a symbolic link while it was read | sie wurde beim Lesen durch einen symbolischen Link ersetzt |
| the generator ended with exit status {status}: {detail} | der Generator endete mit Exit-Status {status}: {detail} |
| The heating dashboard was not regenerated with {label} ({reason}). Home Assistant shows the dashboard file as it was, which may lack what {label} changes in it; the heating is not affected. `{apply}` on the server regenerates it; otherwise the next run of `cave update` tries again. | Das Heizungs-Dashboard wurde nicht mit {label} neu erzeugt ({reason}). Home Assistant zeigt es wie bisher, eventuell ohne die Neuerungen von {label}; die Heizung ist nicht betroffen. Führe auf dem Server `{apply}` aus, um es neu zu erzeugen; sonst versucht es das nächste `cave update` wieder. |
| The heating dashboard was made with {label}, but a part of it is missing: what belongs to {missing}. Everything else works as before, the heating too. This is a fault in this version, not in your files; you do not need to change anything. | Das Heizungs-Dashboard wurde mit {label} erzeugt, aber ein Teil davon fehlt: was zu {missing} gehört. Alles andere funktioniert wie bisher, auch die Heizung. Der Fehler liegt an dieser Version, nicht an deinen Dateien; du musst nichts ändern. |
| Not updated: {busy}. Nothing was changed. | Nicht aktualisiert: {busy}. Nichts wurde geändert. |
| Not updated: {holder} held the lock for {minutes:.0f} minutes, so {release} was not installed. Nothing was changed; press Install again. | Nicht aktualisiert: {minutes:.0f} Minuten lang lief {holder}, deshalb wurde {release} nicht installiert. Nichts wurde geändert. Tippe noch einmal auf Installieren. |
| Note: {notes}. | Hinweis: {notes}. |
| (The update record could not be written; `cave status` may be out of date.) | (Das Update-Protokoll konnte nicht geschrieben werden; `cave status` ist vielleicht veraltet.) |
| The update record could not be written ({cause}), and without it an update that is cut off could not be finished. Nothing was changed. | Das Update-Protokoll ließ sich nicht schreiben ({cause}), und ohne es ließe sich ein abgebrochenes Update nicht abschließen. Nichts wurde geändert. |
| Not updating: a restore of {archive} was interrupted, and the state may be half restored. {way_out} Nothing was changed. | Kein Update: Die Wiederherstellung von {archive} wurde unterbrochen, der Stand ist vielleicht nur halb wiederhergestellt. {way_out} Nichts wurde geändert. |
| Could not fetch releases: {cause}. Nothing was changed; the next run tries again. | Neue Versionen konnten nicht geholt werden: {cause}. Nichts wurde geändert; der nächste Lauf versucht es wieder. |
| Could not list the releases: {cause}. | Die Versionen konnten nicht aufgelistet werden: {cause}. |
| {versions} failed before and was skipped; {chosen} is the newest release that has not failed (`sudo ./cave update --force` tries the newest) | {versions} ist schon einmal fehlgeschlagen und wurde übersprungen; {chosen} ist die neueste Version ohne Fehlschlag (`sudo ./cave update --force` versucht die neueste) |
| {versions} failed before and were skipped; {chosen} is the newest release that has not failed (`sudo ./cave update --force` tries the newest) | {versions} sind schon einmal fehlgeschlagen und wurden übersprungen; {chosen} ist die neueste Version ohne Fehlschlag (`sudo ./cave update --force` versucht die neueste) |
| {step} must not be jumped over: {newest} is installed only after it | {step} darf nicht übersprungen werden: {newest} wird erst danach installiert |
| {step} must not be jumped over, so it stays skipped when a newer release appears: {newest} and every other release after it wait until {step} is installed (`sudo ./cave update --force` tries it again) or a newer release names another one in its place | {step} darf nicht übersprungen werden und bleibt deshalb auch dann ausgelassen, wenn eine neuere Version erscheint: {newest} und jede andere Version danach warten, bis {step} installiert ist (`sudo ./cave update --force` versucht es erneut) oder eine neuere Version eine andere an deren Stelle setzt |
| {versions} failed before; {chosen} is the newest release before {step} that has not failed | {versions}: schon einmal fehlgeschlagen; {chosen} ist die neueste Version vor {step} ohne Fehlschlag |
| Not updated: Home Assistant asked for {target}, but it is installed already. Nothing was changed. | Nicht aktualisiert: Home Assistant wollte {target}, die Version ist schon installiert. Nichts wurde geändert. |
| Not updated: Home Assistant asked for {target}, but it failed before ({time}) and is skipped. Nothing was changed; `sudo ./cave update --force` on the server tries it again. | Nicht aktualisiert: Home Assistant wollte {target}, die Version ist aber schon einmal fehlgeschlagen ({time}) und wird übersprungen. Nichts wurde geändert; `sudo ./cave update --force` auf dem Server versucht es erneut. |
| Not updated: Home Assistant asked for {target}, but it is not a release on main newer than the installed {installed}. Nothing was changed. | Nicht aktualisiert: Home Assistant wollte {target}, das ist aber keine veröffentlichte Version, die neuer ist als die installierte ({installed}). Nichts wurde geändert. |
| Not updated: Home Assistant asked for {target}, but a newer release, {chosen}, has appeared since the button was shown. Nothing was changed; Home Assistant offers {chosen} now: open its entry again to read its release notes, and press Install again. | Nicht aktualisiert: Home Assistant wollte {target}, inzwischen gibt es aber die neuere Version {chosen}. Nichts wurde geändert. Home Assistant bietet jetzt {chosen} an: Öffne den Eintrag noch einmal, lies die Versionshinweise und tippe auf Installieren. |
| Not updated: Home Assistant asked for {target}, but {step} must not be jumped over and has to be installed first. Nothing was changed; open the entry again to see what Home Assistant offers now. | Nicht aktualisiert: Home Assistant wollte {target}, {step} darf aber nicht übersprungen werden und muss zuerst installiert werden. Nichts wurde geändert. Öffne den Eintrag noch einmal, um zu sehen, was Home Assistant jetzt anbietet. |
| Not updated: Home Assistant asked for {target}, but {failed}, which is newer, failed while the installed release was not healthy. Until that one is healthy, only a release newer than {failed} is installed. Nothing was changed. | Nicht aktualisiert: Home Assistant wollte {target}. Die neuere Version {failed} ist aber fehlgeschlagen, während die installierte nicht in Ordnung war. Bis sie wieder in Ordnung ist, wird nur eine Version installiert, die neuer ist als {failed}. Nichts wurde geändert. |
| Not updating to {release}: {cause} | Kein Update auf {release}: {cause} |
| Not updating to {release}: the running stack is {state}. A newer release cannot change that. Nothing was changed. See {operations}, 'The running stack is not healthy'. | Kein Update auf {release}: Das laufende System ist {state}. Daran kann eine neuere Version nichts ändern. Nichts wurde geändert. Siehe {operations}, 'The running stack is not healthy'. |
| there is no script token yet (`./cave bootstrap` creates it), so the health check cannot tell a Home Assistant in recovery mode from a working one, and a broken release could pass as healthy | Es gibt noch kein Skript-Token (`./cave bootstrap` legt es an). Die Prüfung kann so ein Home Assistant im Wiederherstellungsmodus nicht von einem funktionierenden unterscheiden, und eine fehlerhafte Version würde vielleicht nicht erkannt |
| Not updating to {release} automatically: {reason}. Nothing was changed. Run `sudo ./cave update` by hand to update anyway. | Kein automatisches Update auf {release}: {reason}. Nichts wurde geändert. Wenn du trotzdem aktualisieren willst, führe `sudo ./cave update` aus. |
| Not updating to {release} from Home Assistant: {reason}. Nothing was changed. Run `sudo ./cave update` by hand to update anyway. | Kein Update auf {release} aus Home Assistant: {reason}. Nichts wurde geändert. Wenn du trotzdem aktualisieren willst, führe `sudo ./cave update` aus. |
| Not updating to {release}: {service} needs the device {device}, which the server does not have now. No release starts {service} without it. Nothing was changed. Connect it, correct its name, or take the service out of COMPOSE_PROFILES or compose.override.yaml. See {operations}, 'The running stack is not healthy'. | Kein Update auf {release}: {service} braucht das Gerät {device}, das der Server gerade nicht hat. Ohne das Gerät startet {service} mit keiner Version. Nichts wurde geändert. Schließe es an, korrigiere den Namen oder nimm den Dienst aus COMPOSE_PROFILES oder compose.override.yaml. Siehe {operations}, 'The running stack is not healthy'. |
| Not updating to {release}: {entries} in {data} is on another file system than the rest of the state, so the snapshot could not be put back by renaming. Nothing was changed. See {operations}, 'One file system'. | Kein Update auf {release}: {entries} in {data} liegt auf einem anderen Dateisystem als die übrigen Daten, der Snapshot ließe sich nicht durch Umbenennen zurückspielen. Nichts wurde geändert. Siehe {operations}, 'One file system'. |
| Not updating to {release}: the checkout {root} has local changes ({detail}). Nothing was changed. See {operations}, 'Local changes'. | Kein Update auf {release}: Die Arbeitskopie {root} hat lokale Änderungen ({detail}). Nichts wurde geändert. Siehe {operations}, 'Local changes'. |
| Not updating to {release} now: `cave device-check` holds {thermostats}, and the switch would stop Home Assistant under it. Nothing was changed; the next run tries again. | Jetzt kein Update auf {release}: `cave device-check` prüft gerade {thermostats}, und das Update würde Home Assistant dabei anhalten. Nichts wurde geändert; der nächste Lauf versucht es wieder. |
| every run for more than three days found a thermostat held, now {thermostats}, so this update no longer waited for `cave device-check`; the room's target is sent once Home Assistant runs | Seit mehr als drei Tagen war bei jedem Lauf ein Thermostat angehalten, jetzt {thermostats}. Deshalb hat dieses Update nicht mehr auf `cave device-check` gewartet. Sobald Home Assistant läuft, bekommt das Thermostat die Solltemperatur des Raums |
| Not updating to {release}: exporting it failed: {cause}. | Kein Update auf {release}: Der Export ist fehlgeschlagen: {cause}. |
| Not updating to {release}: its Compose file does not accept this server's .env and compose.override.yaml: {cause}. Nothing was changed. Run `sudo -u cave ./cave init` (it adds variables a release needs), check compose.override.yaml, then `sudo ./cave update`. | Kein Update auf {release}: Die Compose-Datei passt nicht zu .env und compose.override.yaml dieses Servers: {cause}. Nichts wurde geändert. Führe `sudo -u cave ./cave init` aus (es ergänzt fehlende Variablen), prüfe compose.override.yaml und starte dann `sudo ./cave update`. |
| Not updating to {release}: pulling its images failed: {cause}. Nothing was changed; the next run tries again. | Kein Update auf {release}: Die Images konnten nicht geladen werden: {cause}. Nichts wurde geändert; der nächste Lauf versucht es wieder. |
| Not updating to {release}: the snapshot needs about {needed} MiB, but only {free} MiB are free on {data}. Nothing was changed. | Kein Update auf {release}: Für die Kopie der Daten braucht es etwa {needed} MiB, auf {data} sind nur {free} MiB frei. Schaffe Platz; nichts wurde geändert. |
| Not updating to {release}: the copy of the state for the configuration check could not be made: {cause}. Nothing was changed; the next run tries again. | Kein Update auf {release}: Die Kopie der Daten für die Konfigurationsprüfung ist fehlgeschlagen: {cause}. Nichts wurde geändert; der nächste Lauf versucht es wieder. |
| Not updating to {release}: {file} does not exist. Run `sudo -u cave ./cave apply`. Nothing was changed. | Kein Update auf {release}: {file} fehlt. Führe `sudo -u cave ./cave apply` aus. Nichts wurde geändert. |
| its Home Assistant rejects the configuration | Das Home Assistant der neuen Version lehnt die Konfiguration ab |
| it does not accept the applied {name} | Die neue Version akzeptiert die angewendete Datei {name} nicht |
| the {what} is not in this release | die Prüfung {what} ist in dieser Version nicht enthalten |
| the {what} could not read the file it was given | die Prüfung {what} konnte die übergebene Datei nicht lesen |
| it timed out | Zeitüberschreitung |
| Docker could not run the container | Docker konnte den Container nicht starten |
| the command could not be executed | der Befehl ließ sich nicht ausführen |
| the command was not found | der Befehl wurde nicht gefunden |
| exit status {status} | Exit-Status {status} |
| Not updating to {release}: the {what} could not run ({reason}: {tail}). This says nothing about your configuration. Nothing was changed; the next run tries again. | Kein Update auf {release}: Die Prüfung {what} konnte nicht laufen ({reason}: {tail}). Das sagt nichts über die Konfiguration aus. Nichts wurde geändert; der nächste Lauf versucht es wieder. |
| Adapt {file} as the messages say, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. | Ändere {file} so, wie es die Meldungen sagen, führe `sudo -u cave ./cave apply` aus und dann `sudo ./cave update --force`. |
| {release} is skipped until a newer release appears or `--force` is given. | {release} wird übersprungen, bis eine neuere Version erscheint oder `--force` angegeben wird. |
| Not updating to {release}: {rejected}: {detail}. Nothing was changed. {advice} | Kein Update auf {release}: {rejected}: {detail}. Nichts wurde geändert. {advice} |
| Installed {release} (was {before}); the stack is healthy. | {release} installiert (vorher {before}); alles läuft. |
| Installed {release} (was {before}); the heating runs. | {release} installiert (vorher {before}); die Heizung läuft. |
| Installed {release} over {before}, which was not healthy; the heating runs again. | {release} installiert. {before} davor war nicht in Ordnung, jetzt läuft die Heizung wieder. |
| not in order, but the heating does not need it: {problems} | Nicht in Ordnung, aber für die Heizung nicht nötig: {problems} |
| {service} did not start ({cause}); the heating runs without it | {service} ist nicht gestartet ({cause}); die Heizung läuft ohne |
| it does not accept the applied {name}, which the heating does not need: {cause} | Die angewendete Datei {name} wird nicht akzeptiert, für die Heizung ist sie nicht nötig: {cause} |
| {head} The snapshot of the state from before the update is kept as {snapshot}. | {head} Die Daten von vor dem Update bleiben als {snapshot} erhalten. |
| {head} Nothing was restarted: the release changes nothing a service runs, so Home Assistant kept running, and no snapshot was needed. | {head} Nichts wurde neu gestartet: Die Version ändert nichts an laufenden Diensten, Home Assistant lief weiter, eine Kopie der Daten war nicht nötig. |
| {head} Only {services} restarted, the other services kept running: they run nothing the release changes. The snapshot of {services}'s state from before the update is kept as {snapshot}. | {head} Neu gestartet: nur {services}. Die anderen Dienste liefen weiter, an ihnen ändert die Version nichts. Die Daten von {services} von vor dem Update bleiben als {snapshot} erhalten. |
| the stack could not be stopped: {cause} | Das System ließ sich nicht anhalten: {cause} |
| the snapshot of the state failed: {cause} | Der Snapshot ist fehlgeschlagen: {cause} |
| {release} could not be checked out: {cause} | {release} ließ sich nicht bereitstellen: {cause} |
| {release} could not be started: {cause} | {release} ließ sich nicht starten: {cause} |
| {release} did not become healthy within {seconds:.0f} s: {problems} | {release} lief nach {seconds:.0f} s noch nicht richtig: {problems} |
| the update was interrupted ({cause}) | Das Update wurde unterbrochen ({cause}) |
| the update record could not be written ({cause}) | Das Update-Protokoll ließ sich nicht schreiben ({cause}) |
| an earlier attempt could not start the previous release | Ein früherer Versuch konnte die vorige Version nicht starten |
| an earlier attempt could not finish the way back | Ein früherer Versuch konnte den Rückweg nicht abschließen |
| it was interrupted (killed or a power cut) before the snapshot was complete | Es gab einen Abbruch oder Stromausfall, bevor die Kopie der Daten fertig war |
| it was interrupted (killed or a power cut) during the switch | Es gab einen Abbruch oder Stromausfall während des Wechsels |
| the state from before the update could not be put back: {cause} | Der Stand von vor dem Update ließ sich nicht zurückspielen: {cause} |
| Not going back: {cause}. Nothing was changed. See {operations}, 'The installed release does not work'. | Kein Schritt zurück: {cause}. Nichts wurde geändert. Siehe {operations}, 'The installed release does not work'. |
| no update is recorded that installed the release checked out here, so the release before it is not known | Es ist kein Update vermerkt, das die ausgecheckte Version installiert hat, die Version davor ist also unbekannt |
| the release recorded as the one before, {release}, is not older than the one checked out here | Die als vorige vermerkte Version {release} ist nicht älter als die ausgecheckte |
| what runs cannot be found out ({problems}) | Es ist nicht zu ermitteln, was läuft ({problems}) |
| there is no whole snapshot of the state from before the update to {before}; `sudo ./cave update --back --state keep` goes back with today's state | Es gibt keine vollständige Kopie der Daten von vor dem Update auf {before}; `sudo ./cave update --back --state keep` geht mit den heutigen Daten zurück |
| {release} would record no history: the database has the schema {found} of a newer Home Assistant, and {release} reads up to {known}. {advice} | {release} würde keinen Verlauf aufzeichnen: Die Datenbank hat das Schema {found} eines neueren Home Assistant, und {release} liest nur bis {known}. {advice} |
| `sudo ./cave update --back --state snapshot` goes back with the state from before the update. | `sudo ./cave update --back --state snapshot` geht mit den Daten von vor dem Update zurück. |
| There is no snapshot from before the update; `sudo ./cave restore` puts back a backup. | Es gibt keinen Snapshot von vor dem Update; `sudo ./cave restore` spielt eine Sicherung zurück. |
| Whether its Home Assistant reads the database as it is now could not be found out: {cause}. | Ob ihr Home Assistant die Datenbank lesen kann, ließ sich nicht feststellen: {cause}. |
| the database cannot be read ({cause}), so Home Assistant may start a new one | Die Datenbank ist nicht lesbar ({cause}), Home Assistant fängt vielleicht eine neue an |
| Not going back to {release}. The check before the switch said: {said} A way back is not tried again by itself. | Kein Schritt zurück auf {release}. Die Prüfung vor dem Wechsel sagt: {said} Ein Schritt zurück wird nicht von selbst wiederholt. |
| Went back from {before} to {release}. {state} {skipped} skipped until a newer release appears or `sudo ./cave update --force` is run. | Von {before} auf {release} zurückgegangen. {state} Übersprungen wird jetzt {skipped}, bis eine neuere Version erscheint oder `sudo ./cave update --force` ausgeführt wird. |
| {releases} is | {releases} |
| {releases} are | {releases} |
| The state was kept; the snapshot {snapshot} holds it as it was before the switch. | Die Daten blieben, wie sie waren; der Snapshot {snapshot} enthält sie von vor dem Wechsel. |
| The state from before the update to {before} was put back; the snapshot {snapshot} holds the state of until now. | Der Stand von vor dem Update auf {before} wurde zurückgespielt; der Snapshot {snapshot} enthält den bis eben. |
| Going back to {release} failed: {reason}. | Der Schritt zurück auf {release} ist fehlgeschlagen: {reason}. |
| {head} {before} runs again, with the state it had. | {head} {before} läuft wieder, mit den Daten von vorher. |
| {head} {before} runs again as it did, not healthy: {problems}. See {operations}, 'The installed release does not work'. | {head} {before} läuft wieder wie zuvor, nicht in Ordnung: {problems}. Siehe {operations}, 'The installed release does not work'. |
| the owner went back to {release} | Zurückgegangen auf {release} |
| Update to {release} stopped before the switch: {reason}. | Update auf {release} vor dem Wechsel gestoppt: {reason}. |
| {head} Nothing was changed: the previous release {previous} is running again and healthy. The next run tries again. | {head} Nichts wurde geändert: Die vorige Version {previous} läuft wieder einwandfrei. Der nächste Lauf versucht es erneut. |
| Update to {release} failed: {reason}. | Update auf {release} fehlgeschlagen: {reason}. |
| the previous release {previous} is running and healthy; no state was put back, since the switch had restarted nothing and so changed none | Die vorige Version {previous} läuft einwandfrei; Daten mussten nicht zurückgespielt werden, weil nichts neu gestartet und damit nichts geändert wurde |
| the previous release {previous} with the state from before the update (snapshot {snapshot}) is running and healthy | Die vorige Version {previous} läuft mit dem Stand von vor dem Update (Snapshot {snapshot}) einwandfrei |
| {head} Rolled back: {what}. {release} is skipped until a newer release appears or `sudo ./cave update --force` is run. | {head} Zurückgesetzt: {what}. {release} wird übersprungen, bis eine neuere Version erscheint oder `sudo ./cave update --force` ausgeführt wird. |
| {head} The release before it, {previous}, was not healthy either and runs again as it did: {problems}. {release} is not tried again until {previous} is healthy, a newer release appears or `sudo ./cave update --force` is run. See {operations}, 'The installed release does not work'. | {head} Die Version davor, {previous}, war auch nicht in Ordnung und läuft wieder wie zuvor: {problems}. {release} wird erst wieder versucht, wenn {previous} in Ordnung ist, eine neuere Version erscheint oder `sudo ./cave update --force` ausgeführt wird. Siehe {operations}, 'The installed release does not work'. |
| the containers could not be stopped ({cause}), so the snapshot {snapshot} was NOT put back: something might still be writing the state | Die Container ließen sich nicht anhalten ({cause}), deshalb wurde der Snapshot {snapshot} NICHT zurückgespielt: Vielleicht schreibt noch etwas in die Daten |
| there is no snapshot to put back | Es gibt keinen Snapshot zum Zurückspielen |
| the snapshot {snapshot} holds none of the state entries, so no state was put back: the state is partly what {release} left behind | Der Snapshot {snapshot} enthält keine Daten, deshalb wurde nichts zurückgespielt: Die Daten sind teils so, wie {release} sie hinterlassen hat |
| the snapshot {snapshot} could not be put back ({cause}); the state is partly what {release} left behind | Der Snapshot {snapshot} ließ sich nicht zurückspielen ({cause}); die Daten sind teils so, wie {release} sie hinterlassen hat |
| left in place, because they are not the new release's files: {files} | Nicht entfernt, weil es keine Dateien der neuen Version sind: {files} |
| removed, because they are {release}'s own files, byte for byte (Git gives them back with {release}): {files} | Entfernt, weil es unveränderte Dateien von {release} sind (Git stellt sie mit {release} wieder her): {files} |
| the previous release {previous} could not be checked out ({cause}); whatever is checked out was started | Die vorige Version {previous} ließ sich nicht bereitstellen ({cause}); gestartet wurde, was gerade ausgecheckt ist |
| `docker compose up` failed: {cause} | `docker compose up` ist fehlgeschlagen: {cause} |
| Also: {problems}. | Außerdem: {problems}. |
| {head} NOTHING IS RUNNING: the previous release {previous} could not be started ({problems}).{also} Home Assistant does not control the heating; the thermostats keep their last setpoint. Act now: see {operations}, 'Nothing is running'. | {head} NICHTS LÄUFT: Die vorige Version {previous} ließ sich nicht starten ({problems}).{also} Home Assistant steuert die Heizung nicht; die Thermostate behalten die zuletzt eingestellte Temperatur. Handle jetzt: siehe {operations}, 'Nothing is running'. |
| {head} The previous release {previous} was started and left running, but it is NOT healthy: {problems}.{also} See {operations}, 'The rollback is not healthy'. | {head} Die vorige Version {previous} wurde gestartet und läuft, aber NICHT einwandfrei: {problems}.{also} Siehe {operations}, 'The rollback is not healthy'. |
| {head} The previous release {previous} is running and healthy, but the way back was not clean: {problems}. See {operations}, 'The way back was not clean'. | {head} Die vorige Version {previous} läuft einwandfrei, der Rückweg war aber nicht sauber: {problems}. Siehe {operations}, 'The way back was not clean'. |
| What runs stays, and backups go on, until you decide. `sudo ./cave update --back --state keep` keeps today's state and ends the update. `sudo ./cave update --back --state snapshot` stops the stack and puts back the state from before ({snapshot}); today's is then kept as a snapshot. | Was läuft, bleibt, und Sicherungen laufen weiter, bis du entscheidest. `sudo ./cave update --back --state keep` behält den heutigen Stand und beendet das Update. `sudo ./cave update --back --state snapshot` stoppt alles und spielt den Stand von davor zurück ({snapshot}); der heutige bleibt dann als Snapshot erhalten. |
| Today's state stays, and the update to {release} is ended. The snapshot {snapshot} is kept like any other. | Der heutige Stand bleibt, und das Update auf {release} ist beendet. Der Snapshot {snapshot} bleibt wie jeder andere erhalten. |
| The snapshot {snapshot} cannot be put back ({cause}). Nothing was changed. | Der Snapshot {snapshot} lässt sich nicht zurückspielen ({cause}). Es wurde nichts geändert. |
| the state that this replaced is kept as the snapshot {snapshot} | Der dabei ersetzte Stand bleibt als Snapshot {snapshot} erhalten |
| the update had been cut off, and its snapshot {snapshot} cannot be put back ({cause}); the release passed the health check now | Das Update war unterbrochen, und sein Snapshot {snapshot} lässt sich nicht zurückspielen ({cause}); die Version hat die Prüfung jetzt bestanden |
| you asked for the state from before | Du wolltest den Stand von davor |
| The way back is tried again at the next start of the server, after the next update run, or now with `sudo ./cave update --recover`; until then no backup is made. | Der Rückweg wird beim nächsten Serverstart, nach dem nächsten Update-Lauf oder sofort mit `sudo ./cave update --recover` erneut versucht; bis dahin gibt es keine Sicherung. |
| The state and the release are back; what is left is to start {services}. Every nightly update tries that again and leaves the rest running, and so does `sudo ./cave update` now. Backups go on. | Der Stand und die Version sind zurück, es fehlt nur der Start von {services}. Jedes nächtliche Update versucht ihn erneut und lässt den Rest laufen, `sudo ./cave update` auch sofort. Sicherungen laufen weiter. |
| The restore of {archive} had put the state in place but was cut off before it started the stack. | Die Wiederherstellung von {archive} hatte die Daten eingespielt, brach aber vor dem Start ab. |
| The undo of the restore of {archive} had put the state in place but was cut off before it started the stack. | Das Rückgängigmachen der Wiederherstellung von {archive} hatte die Daten eingespielt, brach aber vor dem Start ab. |
| {head} The stack was started and is healthy. | {head} Das System wurde gestartet und läuft einwandfrei. |
| {head} The stack was started but is {state}.{undo} See {operations}, 'The rollback is not healthy'. | {head} Das System wurde gestartet, ist aber {state}.{undo} Siehe {operations}, 'The rollback is not healthy'. |
| `sudo ./cave restore --undo` puts the state from before the restore back. | `sudo ./cave restore --undo` holt den Stand von vor der Wiederherstellung zurück. |
| {head} NOTHING IS RUNNING: the stack could not be started ({problems}). The next run tries again; see {operations}, 'Nothing is running'. | {head} NICHTS LÄUFT: Das System ließ sich nicht starten ({problems}). Der nächste Lauf versucht es wieder; siehe {operations}, 'Nothing is running'. |
| Restored {archive} (taken {created} with {release}) into {data}. | {archive} nach {data} wiederhergestellt (erstellt {created} mit {release}). |
| The interrupted update to {release} was abandoned: {previous} is checked out. | Das unterbrochene Update auf {release} wurde verworfen: Es gilt wieder {previous}. |
| No copy of the .env from before was kept ({cause}). | Die bisherige .env wurde nicht aufbewahrt ({cause}). |
| It brought back the passwords and sign-ins of the backup's day: change again what you changed in Home Assistant or on the server since, enter again what you changed at the FRITZ!Box, a device or a provider, and end a lost phone's sign-in again (docs/when-a-secret-leaks.md). | Damit gelten wieder die Passwörter und Anmeldungen vom Tag der Sicherung: Passwörter, die du seitdem in Home Assistant oder am Server geändert hast, ändere noch einmal. Passwörter, die du an der FRITZ!Box, an einem Gerät oder bei einem Anbieter geändert hast, änderst du nicht noch einmal, sondern trägst sie hier wieder ein. Beende die Anmeldung eines verlorenen Handys erneut (docs/when-a-secret-leaks.md). |
| The state directory changed from {before} to {data}, so the host's files that name it (cave-update-request.path) now differ from the checkout's: `sudo /opt/cave/scripts/provision-host.sh` makes them agree. | Das Datenverzeichnis ist von {before} nach {data} gewechselt. Einige Dateien des Servers nennen noch das alte (cave-update-request.path). Führe `sudo /opt/cave/scripts/provision-host.sh` aus, um sie anzupassen. |
| Variables in the archive's .env that cave does not know were left out: {names}. | Unbekannte Variablen aus der .env des Archivs wurden ausgelassen: {names}. |
| From the archive's .env, check: {settings}. | Prüfe diese Werte, sie kommen aus der .env des Archivs: {settings}. |
| {variable} is now the archive's (set); check it in .env. | {variable} kommt jetzt aus dem Archiv (gesetzt). Prüfe den Wert in .env. |
| {variable} is now the archive's (empty: no alerts); check it in .env. | {variable} kommt jetzt aus dem Archiv und ist leer: Es gibt keine Alarme. Prüfe den Wert in .env. |
| {variable} is now the archive's (set); check it in .env. The old address gets one last alarm. | {variable} kommt jetzt aus dem Archiv (gesetzt). Prüfe den Wert in .env. Die alte Adresse bekommt noch einen letzten Alarm. |
| {variable} is now the archive's (empty: no silence alarm); check it in .env. The old address gets one last alarm. | {variable} kommt jetzt aus dem Archiv und ist leer: Es gibt keinen Alarm, wenn der Server verstummt. Prüfe den Wert in .env. Die alte Adresse bekommt noch einen letzten Alarm. |
| {variable} is now the archive's (set); check it in .env. | {variable} kommt jetzt aus dem Archiv (gesetzt). Prüfe den Wert in .env. |
| The archive holds no {file}: the one an earlier attempt of this restore put in place stays; `--undo` puts the one from before back. | Das Archiv enthält keine {file}: Die von einem früheren Versuch eingesetzte bleibt; `--undo` holt die vorherige zurück. |
| The archive holds no {file} (it was taken without one, or by an earlier release): the one here was left as it is. | Das Archiv enthält keine {file} (ohne sie oder mit einer älteren Version erstellt): Die vorhandene blieb unverändert. |
| a symbolic link to {target} | symbolischer Link auf {target} |
| a file | Datei |
| {file} is the archive's ({what}) | {file} stammt aus dem Archiv ({what}) |
| ; the one from before is kept as {name} | ; die vorherige liegt als {name} bereit |
| : check that the devices it names are those of this server. | . Prüfe, ob die Geräte darin zu diesem Server passen. |
| This release's validator REJECTS {names} (the messages above): until {edited} is fixed and `sudo -u cave ./cave apply` run, what it describes does not run. Or restore another archive, for example one taken with this release. | Diese Version nimmt {names} NICHT an (Einzelheiten im Terminal und im Journal). Korrigiere {edited} und führe `sudo -u cave ./cave apply` aus; bis dahin läuft nicht, was darin steht. Oder stelle ein anderes Archiv wieder her, zum Beispiel eines von dieser Version. |
| the applied {name} | die angewendete Datei {name} |
| The applied copies pass this release's validators. | Die angewendeten Dateien bestehen die Prüfung dieser Version. |
| {name} ({why}) | {name} ({why}) |
| Not checked, because the validator could not run: {files}. | Nicht geprüft, weil die Prüfung nicht laufen konnte: {files}. |
| The state before the restore is kept in {aside}, from where `--undo` puts it back: keep it until the stack is healthy and the next `cave update` has forgotten the restore. | Der vorherige Stand liegt in {aside}; `--undo` holt ihn zurück. Lösche ihn erst, wenn alles läuft und danach ein `cave update` gelaufen ist. |
| The state before the restore is kept in {aside}; remove it when all is well. | Der vorherige Stand liegt in {aside}. Du kannst ihn löschen, wenn alles läuft. |
| {done}{kept} Not started (--no-start): run `sudo -u cave ./cave up` when ready. | {done}{kept} Nicht gestartet (--no-start): Führe `sudo -u cave ./cave up` aus, wenn du so weit bist. |
| {done} But the stack could not be started: {cause}. The next `cave update` (at boot, or `sudo ./cave update --recover`) tries again. | {done} Das System ließ sich aber nicht starten: {cause}. Das nächste `cave update` (beim Serverstart oder `sudo ./cave update --recover`) versucht es wieder. |
| {done}{kept} The stack is {state}. | {done}{kept} Das System ist {state}. |
| `sudo ./cave restore --undo` puts the state from before the restore back; once the stack is healthy, the next `cave update` forgets the restore. | `sudo ./cave restore --undo` holt den Stand von vor der Wiederherstellung zurück; sobald alles läuft und das nächste `cave update` gelaufen ist, geht das nicht mehr. |
| The restore failed while unpacking: {cause}. Nothing was restored. | Die Wiederherstellung ist beim Entpacken fehlgeschlagen: {cause}. Nichts wurde wiederhergestellt. |
| {head} The update to {release} is still interrupted; with --no-start its way back, which starts the stack, was not run. `sudo ./cave update --recover` finishes it; the next start of the server does too. | {head} Das Update auf {release} ist noch unterbrochen; wegen --no-start wurde der Rückweg, der das System startet, nicht ausgeführt. `sudo ./cave update --recover` holt das nach, ebenso der nächste Serverstart. |
| {head} The interrupted update to {release} was finished instead (exit status {status}, see its own message). | {head} Stattdessen wurde das unterbrochene Update auf {release} abgeschlossen (Exit-Status {status}, siehe dessen Meldung). |
| It holds the complete state of the restore before this one, which had not been started yet. | Es liegt der vollständige Stand der vorigen, noch nicht gestarteten Wiederherstellung vor. |
| {head} The stack was not started again (--no-start).{waiting} `sudo -u cave ./cave up` starts it. | {head} Das System wurde nicht neu gestartet (--no-start).{waiting} `sudo -u cave ./cave up` startet es. |
| {head} The stack was not started: it had been stopped on purpose before the restore{why}, and stays so. `sudo -u cave ./cave up` starts it. | {head} Das System wurde nicht gestartet: Es war schon vorher absichtlich angehalten{why} und bleibt so. `sudo -u cave ./cave up` startet es. |
| {head} The stack was started again unchanged. | {head} Das System wurde unverändert wieder gestartet. |
| {head} The stack could NOT be started again: {cause} | {head} Das System ließ sich NICHT wieder starten: {cause} |
| {head} The stack was started on the state of the restore before this one, which had not been started yet. The stack is {state}. | {head} Das System wurde mit dem Stand der vorigen, noch nicht gestarteten Wiederherstellung gestartet. Es ist {state}. |
| `sudo ./cave restore --undo` puts the state from before that restore back. | `sudo ./cave restore --undo` holt den Stand von vor jener Wiederherstellung zurück. |
| {message}. The next `cave update` (at boot, or `sudo ./cave update --recover`) tries again. | {message}. Das nächste `cave update` (beim Serverstart oder `sudo ./cave update --recover`) versucht es wieder. |
| The restore failed while unpacking: {cause}. The state is still half restored from the earlier attempt, so the stack was NOT started and update and backup still wait. Free space if that was the cause ({free_space}) and run it again, restore another archive, or put the state from before back with `sudo ./cave restore --undo`. {keep} See {operations}, 'A restore that cannot finish'. | Die Wiederherstellung ist beim Entpacken fehlgeschlagen: {cause}. Der Stand ist vom früheren Versuch noch halb wiederhergestellt, deshalb wurde das System NICHT gestartet; Update und Sicherung warten. Falls der Platz nicht reichte, schaffe welchen ({free_space}) und starte die Wiederherstellung noch einmal, stelle ein anderes Archiv wieder her oder hole mit `sudo ./cave restore --undo` den vorherigen Stand zurück. {keep} Siehe {operations}, 'A restore that cannot finish'. |
| old archives in CAVE_BACKUP_DIR, but not the one being restored nor the one you would fall back to; unused images with `sudo docker image prune`, without -a, which with the stack stopped would also remove its own images, which `up` would then have to download again | alte Archive in CAVE_BACKUP_DIR, aber nicht das, das du gerade wiederherstellst, und nicht das, auf das du sonst zurückgreifen würdest; unbenutzte Images mit `sudo docker image prune`, ohne -a, das bei angehaltenem System auch dessen Images löschen würde, die `up` dann neu laden müsste |
| Do not delete {directory}: it holds the only copy of the state from before, which `--undo` needs. | Lösche {directory} nicht: Dort liegt die einzige Kopie des vorherigen Stands, `--undo` braucht sie. |
| The restore of {archive} had put the state in place and started the stack, which was not healthy at its end; it was undone: {data} holds the state from before. | Die Wiederherstellung von {archive} hatte die Daten eingespielt und das System gestartet, das am Ende nicht einwandfrei lief; sie wurde rückgängig gemacht: In {data} liegt wieder der vorherige Stand. |
| The restore of {archive} had put the state in place but did not start the stack; it was undone: {data} holds the state from before. | Die Wiederherstellung von {archive} hatte die Daten eingespielt, das System aber nicht gestartet; sie wurde rückgängig gemacht: In {data} liegt wieder der vorherige Stand. |
| The restore that stopped half-way was undone: {data} holds the state from before. | Die abgebrochene Wiederherstellung wurde rückgängig gemacht: In {data} liegt wieder der vorherige Stand. |
| {message} The restore had superseded the interrupted update to {release}; that update was put back in flight and its way back finished (exit status {status}, see its own message). | {message} Die Wiederherstellung hatte das unterbrochene Update auf {release} ersetzt; es wurde wieder aufgenommen und sein Rückweg abgeschlossen (Exit-Status {status}, siehe dessen Meldung). |
| ({note}) | ({note}) |
| an archive | einem Archiv |
| Docker could not be asked | Docker ließ sich nicht befragen |
| the update was interrupted ({cause}) | Das Update wurde abgebrochen |
| `./cave down` stopped it | mit `./cave down` |
| `./cave init` created the state, and it has not been started yet | seit `./cave init` noch nie gestartet |
| the restore of {archive} finished with --no-start | die Wiederherstellung von {archive} endete mit --no-start |
| the undo of the restore of {archive} finished with --no-start | das Rückgängigmachen der Wiederherstellung von {archive} endete mit --no-start |
| the restore of {archive} failed while unpacking, run with --no-start | die Wiederherstellung von {archive} mit --no-start ist beim Entpacken fehlgeschlagen |
| before-switch | vor dem Wechsel |
| switching | während des Wechsels |
| rolling-back | beim Zurücksetzen |
| unhealthy | meldet einen Fehler |
| starting | startet noch |
| exited | ist beendet |
| restarting | startet ständig neu |
| paused | ist pausiert |
| created | ist angelegt, aber nicht gestartet |
| dead | ist abgestürzt |
| removing | wird entfernt |
| validator | der Heizungsdatei |
| check_config | der Home-Assistant-Konfiguration |
| costs validator | der Kostendatei |
| garage validator | der Garagendatei |
| cooling validator | der Kühlungsdatei |
| lamps validator | der Lampendatei |
| laundry validator | der Wäschedatei |
| parcels validator | der Paketdatei |
| tv validator | der Fernseherdatei |
| cameras validator | der Kameradatei |
| bins validator | der Mülltonnendatei |
| batteries validator | der Batteriedatei |
| dwd validator | der Wetterwarnungsdatei |
| household validator | der Haushaltsdatei |
| plan validator | der Grundrissdatei |
| CAVE_BACKUP_KEEP={value} in .env must be a whole number of at least 1 | CAVE_BACKUP_KEEP={value} in .env muss eine ganze Zahl ab 1 sein |
| CAVE_BACKUP_KEEP_WEEKS={value} in .env must be a whole number of at least 0 | CAVE_BACKUP_KEEP_WEEKS={value} in .env muss eine ganze Zahl ab 0 sein |
| CAVE_BACKUP_KEEP_MONTHS={value} in .env must be a whole number of at least 0 | CAVE_BACKUP_KEEP_MONTHS={value} in .env muss eine ganze Zahl ab 0 sein |
| {cause}. .env is read as a regular file, as {override} is: put the file itself in its place, then run `sudo ./cave backup` | Die .env ist keine normale Datei. Lege die Datei selbst an ihre Stelle und starte dann `sudo ./cave backup` |
| Home Assistant answered {status}: {message} | Home Assistant antwortete mit {status}: {message} |
| cannot reach Home Assistant at {url}: {cause} | Home Assistant ist unter {url} nicht erreichbar: {cause} |
| not JSON: {start} | kein JSON: {start} |
| {path} answered in an unexpected shape | {path} hat in unerwarteter Form geantwortet |
| cannot read the script token {path}: {cause}. It must be readable by the user that runs ./cave. | Das Skript-Token {path} lässt sich nicht lesen: {cause}. Der Benutzer, der ./cave ausführt, muss es lesen können. |
| cannot read the script token {path}: {cause} | Das Skript-Token {path} lässt sich nicht lesen: {cause} |
| the script token {path} is not a single line of printable characters. Remove it and run `./cave bootstrap` again to create a new one. | Das Skript-Token {path} ist keine einzelne Zeile aus druckbaren Zeichen. Lösche es und führe `./cave bootstrap` noch einmal aus, um ein neues anzulegen. |
| {path} is a symbolic link or not a directory; a link is not followed | {path} ist ein symbolischer Link oder kein Verzeichnis; einem Link wird nicht gefolgt |
| {path} is not a regular file: it is a symbolic link, which is not followed | {path} ist keine normale Datei, sondern ein symbolischer Link, dem nicht gefolgt wird |
| {path} is not a regular file | {path} ist keine normale Datei |
| {path} is not a regular file: not replaced | {path} ist keine normale Datei und wurde nicht ersetzt |
| {path} {problem}; cave uses it only as a directory of its own, not writable by its group or others. Put it right (or remove it, if nothing in it is needed) and run the command again. Nothing was changed. | {path} {problem}. cave nutzt es nur als eigenes Verzeichnis, in das weder Gruppe noch andere schreiben können. Bring es in Ordnung (oder lösche es, wenn nichts darin gebraucht wird) und starte den Befehl noch einmal. Nichts wurde geändert. |
| {path} is a symbolic link; cave uses only the directory itself. Replace the link by the directory it points to and run the command again. Nothing was changed. | {path} ist ein symbolischer Link; cave nutzt nur das Verzeichnis selbst. Ersetze den Link durch das Verzeichnis, auf das er zeigt, und starte den Befehl noch einmal. Nichts wurde geändert. |
| is a symbolic link | ist ein symbolischer Link |
| is not a directory | ist kein Verzeichnis |
| belongs to uid {uid}, not to uid {expected}, who runs this command | gehört uid {uid}, nicht uid {expected}, die diesen Befehl ausführt |
| can be written by its group or others (mode {mode}) | ist für Gruppe oder andere beschreibbar (Modus {mode}) |
| the databases can only be copied by a process without root and without the network, and that one could not be started: {cause} | Die Datenbanken kopiert nur ein Prozess ohne Root-Rechte und ohne Netz, und der ließ sich nicht starten: {cause} |
| `git {command}` failed: {cause} | `git {command}` ist fehlgeschlagen: {cause} |
| `git {command}` printed nothing | `git {command}` hat nichts ausgegeben |
| {release} has no compose.yaml | {release} hat keine compose.yaml |
| {release} could not be checked out: {cause} | {release} ließ sich nicht bereitstellen: {cause} |
| none of the state entries {entries} exists in {data} | Von den Datenordnern {entries} gibt es in {data} keinen |
| (none) | (keine) |
| there is no snapshot {name} in {directory} | Es gibt keinen Snapshot {name} in {directory} |
| {path} could not be read ({why}) | {path} ließ sich nicht lesen ({why}) |
| it is not one JSON object | kein einzelnes JSON-Objekt |
| {place} is not a list of state entries | {place} ist keine Liste von Datenordnern |
| {place} is not the name of a state entry | {place} ist nicht der Name eines Datenordners |
| refusing archive member {member}: {why} | Eintrag {member} im Archiv abgelehnt: {why} |
| the path leaves the target directory | der Pfad führt aus dem Zielverzeichnis hinaus |
| not below {prefix}/ | liegt nicht unter {prefix}/ |
| only directories, files and symbolic links are allowed | nur Verzeichnisse, Dateien und symbolische Links sind erlaubt |
| the link to {target} is absolute or contains '..'; backups have none | der Link auf {target} ist absolut oder enthält '..'; Sicherungen haben keine solchen |
| the path occurs twice | der Pfad kommt doppelt vor |
| it lies below the symbolic link {parent} | er liegt unter dem symbolischen Link {parent} |
| its directory resolves outside the target | sein Verzeichnis führt aus dem Ziel hinaus |
| a symbolic link is in the way | ein symbolischer Link ist im Weg |
| no content | kein Inhalt |
| it resolves outside, to {target} | er führt hinaus, nach {target} |
| it points into {place}, or at a directory that contains it, which is reserved | er zeigt in {place} oder auf ein Verzeichnis, das es enthält; das ist reserviert |
| it must be a file or a symbolic link | es muss eine Datei oder ein symbolischer Link sein |
| the archive was taken with {taken}, which the checkout does not have, and which is dated more than a day ahead of this server's clock, {today}: an older release may not read newer state. If the clock is wrong, set it right (`timedatectl`) and run the restore again. If the date in the release's name is the mistake, pass --force. Nothing was changed. | Das Archiv wurde mit {taken} erstellt. Diese Version ist hier nicht installiert, und nach der Uhr dieses Servers ({today}) liegt ihr Datum mehr als einen Tag in der Zukunft. Eine ältere Version kann neuere Daten vielleicht nicht lesen. Wenn die Uhr falsch geht, stelle sie richtig (`timedatectl`) und starte die Wiederherstellung noch einmal. Wenn das Datum im Namen der Version falsch ist, nimm --force. Nichts wurde geändert. |
| The archive was taken with {taken}, which is dated more than a day ahead of this server's clock, {today}. The checkout has that release, so the restore goes on. If the clock is wrong, set it right (`timedatectl`). | Das Archiv wurde mit der Version {taken} erstellt. Nach der Uhr dieses Servers ({today}) liegt ihr Datum mehr als einen Tag in der Zukunft. Diese Version ist hier vorhanden, also geht die Wiederherstellung weiter. Wenn die Uhr falsch geht, stelle sie richtig (`timedatectl`). |
| .cave must be a directory | .cave muss ein Verzeichnis sein |
| the commands' own records and lock are never backed up | die eigenen Aufzeichnungen und die Sperre der Befehle werden nie gesichert |
| {member} in the archive has no content | {member} im Archiv hat keinen Inhalt |
| {folder} is left from an earlier configuration check and cannot be removed ({cause}) | {folder} stammt von einer früheren Konfigurationsprüfung und lässt sich nicht entfernen ({cause}) |
| the files {release} added could not be listed: {cause} | die Dateien, die {release} hinzugefügt hat, ließen sich nicht auflisten: {cause} |
| The test of the backup outside the home failed: {reason}. | Der Test der Sicherung außer Haus ist fehlgeschlagen: {reason}. |
| The test of the backup outside the home passes again. | Der Test der Sicherung außer Haus ist wieder erfolgreich. |
| The backup was uploaded to the storage outside the home again. | Die Sicherung wurde wieder zum Speicher außer Haus hochgeladen. |
| A backup has waited for three nights without a confirmed upload to the storage outside the home. | Eine Sicherung wartet seit drei Nächten auf einen bestätigten Upload zum Speicher außer Haus. |
| A backup that goes outside the home was not made at the time its name says. Fetching it needs --any-time (docs/offsite.md). | Eine Sicherung, die außer Haus geht, entstand nicht zu der Zeit, die ihr Name nennt. Zum Holen braucht es `--any-time` (docs/offsite.md). |
| The backup outside the home cannot write its record (a full disk?). | Die Sicherung außer Haus kann ihr Protokoll nicht schreiben (Platte voll?). |
| the file at the provider is not the one that was uploaded (changed or cut) | die Datei beim Anbieter ist nicht die hochgeladene (verändert oder abgeschnitten) |
| the newest file at the provider is not one this server uploaded | die neueste Datei beim Anbieter hat nicht dieser Server hochgeladen |
| the newest uploaded file is no longer at the provider | die zuletzt hochgeladene Datei liegt nicht mehr beim Anbieter |
| the file could not be downloaded | die Datei ließ sich nicht herunterladen |
| too little free space for the test | zu wenig freier Platz für den Test |
| the file could not be decrypted: age did not run to its end | die Datei ließ sich nicht entschlüsseln: age lief nicht bis zum Ende |
| no key on this server opens the file, or it is damaged | kein Schlüssel auf diesem Server öffnet die Datei, oder sie ist beschädigt |
| what is in the file is not a backup that cave restore accepts | der Inhalt der Datei ist keine Sicherung, die `cave restore` annimmt |
| the backup in the file was not made at the time the file's name says (another backup put under this name?) | die Sicherung in der Datei entstand nicht zu der Zeit, die der Dateiname nennt (liegt eine andere Sicherung unter diesem Namen?) |
| Home Assistant's database is not in the backup as a readable copy | die Datenbank von Home Assistant liegt nicht als lesbare Kopie in der Sicherung |
| a database in the backup fails SQLite's integrity check | eine Datenbank in der Sicherung besteht die Integritätsprüfung von SQLite nicht |
| this release's validators do not accept the home's files in the backup | die Prüfungen dieser Version nehmen die Dateien der Wohnung in der Sicherung nicht an |
| a validator could not run | eine Prüfung konnte nicht laufen |
| the backup could not be unpacked (a full disk?) | die Sicherung ließ sich nicht entpacken (Platte voll?) |

## Indoor camera

| English | Deutsch |
|---|---|
| A lamp was switched shortly before. | Kurz davor wurde eine Lampe geschaltet. |
| Camera | Kamera |
| %(name)s saw a movement at %(time)s. | %(name)s: Bewegung um %(time)s Uhr. |
| %(name)s: its motion detection could not be set. Look in the camera maker's app. | %(name)s: Die Bewegungserkennung ließ sich nicht einstellen. Sieh in der App des Kameraherstellers nach. |
| Open live picture | Live-Bild öffnen |
| %(name)s is not reachable. Check its power and Wi-Fi. | %(name)s ist nicht erreichbar. Prüfe Strom und WLAN. |
| %(name)s cannot report movements at the moment. In Home Assistant, reload the camera's integration (Settings, Devices & services). | %(name)s kann gerade keine Bewegungen melden. Lade in Home Assistant die Integration der Kamera neu (Einstellungen, Geräte & Dienste). |

## The TV (on its screen)

| English | Deutsch |
|---|---|
| Parcels | Pakete |
| %(count)s parcel today: %(list)s | %(count)s Paket heute: %(list)s |
| %(count)s parcels today: %(list)s | %(count)s Pakete heute: %(list)s |
| by %(time)s | bis %(time)s |
| from %(time)s | ab %(time)s |

## Dashboards

| English | Deutsch |
|---|---|
| Radiators | Heizkörper |
| Take the way the room warms up now as the new normal? | Das jetzige Aufwärmen als neuen Normalzustand nehmen? |
| Heating | Heizung |
| Dashboard | Dashboard |
| Trends | Trends |
| Neon | Neon |
| Home | Zuhause |
| Costs | Kosten |
| Plan | Grundriss |
| More | Mehr |
| Maintenance | Wartung |
| Insights | Auswertung |
| The month in numbers needs the heating insights. Add `insights: {}` to `cave/heating.yaml` and run `./cave apply`. | Für den Monat in Zahlen braucht es die Auswertung der Heizung. Ergänze `insights: {}` in `cave/heating.yaml` und führe `./cave apply` aus. |
| Insights | Auswertung |
| How long each room heats, with a summary on Mondays. | Wie lange jeder Raum heizt, montags mit einer Zusammenfassung. |
| Weekly summary | Wochenzusammenfassung |
| A message on Mondays with last week's heating, room by room. | Eine Meldung montags über das Heizen der letzten Woche, Raum für Raum. |
| Pre-heat | Vorheizen |
| Learns how long a room takes to warm up, and starts early. | Lernt, wie lange ein Raum zum Aufheizen braucht, und beginnt früher. |
| Holiday | Urlaub |
| Keeps every room low until shortly before you return. | Hält alle Räume niedrig, bis kurz vor der Rückkehr. |
| Day off | Freier Tag |
| On a day you choose, rooms with a schedule helper follow their Sunday. | An einem gewählten Tag folgen Räume mit einem Zeitplan-Helfer ihrem Sonntag. |
| Public holidays | Feiertage |
| Does the same on the public holidays of a calendar. | Macht dasselbe an den Feiertagen eines Kalenders. |
| Guest mode | Gastmodus |
| While a guest stays, the home keeps running when you leave. | Solange ein Gast da ist, läuft zu Hause alles weiter, wenn ihr geht. |
| Question about a new phone | Frage bei einem neuen Handy |
| Asks once whether a guest is staying when a new phone joins the Wi-Fi. | Fragt einmal, ob ein Gast bleibt, wenn ein neues Handy ins WLAN kommt. |
| Holiday from a calendar | Urlaub aus einem Kalender |
| Takes holidays from the events of a calendar. | Übernimmt Urlaube aus den Terminen eines Kalenders. |
| Mould protection | Schimmelschutz |
| Warns when a room stays too damp for its coldest wall. | Warnt, wenn ein Raum für seine kälteste Wand zu lange zu feucht ist. |
| Window reminder | Fenster-Erinnerung |
| Tells you when a window stays open in the cold. | Meldet, wenn bei Kälte ein Fenster offen bleibt. |
| Window message on leaving | Fenstermeldung beim Gehen |
| Says at once, on leaving, that a window is open. | Sagt beim Gehen sofort, dass ein Fenster offen ist. |
| Window reminder by the thermostats | Fenster-Erinnerung über die Thermostate |
| Also takes a thermostat's own window detection, in rooms without a contact. | Nutzt in Räumen ohne Kontakt auch die Fensterkennung der Thermostate. |
| Window guess from a room sensor | Fenstervermutung per Raumsensor |
| Guesses an open window from a sudden fall of the dew point. | Vermutet ein offenes Fenster, wenn der Taupunkt plötzlich fällt. |
| Rooms that share their air | Räume mit gemeinsamer Luft |
| One guess for rooms that open into each other. | Eine Vermutung für Räume, die ineinander übergehen. |
| Windows of rooms without a thermostat | Fenster in Räumen ohne Thermostat |
| Reminds of windows in rooms that are not heated. | Erinnert an Fenster in Räumen, die nicht beheizt werden. |
| Summer mode | Sommermodus |
| Turns the heating off when it is warm for days, and on again. | Schaltet die Heizung nach warmen Tagen aus und später wieder ein. |
| Summer hints | Sommerhinweise |
| When to open the windows and close them; with cooling, when night air can replace it. | Wann die Fenster auf und wieder zu sollten; mit Kühlung, wann Nachtluft sie ersetzt. |
| Summer hints with a forecast | Sommerhinweise mit Vorhersage |
| Reads a forecast to judge the coming night and day. | Liest eine Vorhersage, um die kommende Nacht und den Tag einzuschätzen. |
| Dry air | Hinweis bei trockener Luft |
| Tells you when a room's air has been too dry for days. | Meldet, wenn die Luft in einem Raum seit Tagen zu trocken ist. |
| Airing reminder | Lüftungs-Erinnerung |
| Says in the morning which rooms to air, if it helps. | Sagt morgens, welche Räume gelüftet werden sollten, wenn es hilft. |
| Radiator check | Heizkörper-Prüfung |
| Tells you when a room takes much longer to warm up than it used to. | Meldet, wenn ein Raum viel länger zum Aufheizen braucht als früher. |
| Note: open or on | Hinweis: offen oder an |
| Says on leaving what was left open or on. | Sagt beim Gehen, was offen oder an geblieben ist. |
| Machines in that note | Geräte im Hinweis |
| Names a washing machine or dryer that is still running. | Nennt eine Waschmaschine oder einen Trockner, die noch laufen. |
| Further things in that note | Weitere Dinge im Hinweis |
| Also names other things of your choice that are on or open. | Nennt auch andere gewählte Dinge, die an oder offen sind. |
| Presence | Anwesenheit |
| Lowers the heating by itself on leaving. | Senkt die Heizung beim Gehen von selbst. |
| Outdoor temperature | Außentemperatur |
| The source the summer mode and others judge the weather by. | Die Quelle, nach der Sommermodus und anderes das Wetter beurteilen. |
| Outdoor humidity | Außenfeuchte |
| Lets the airing reminder compare the outdoor air with the rooms. | Damit vergleicht die Lüftungs-Erinnerung die Außenluft mit den Räumen. |
| Rooms without a thermostat | Räume ohne Thermostat |
| Shows rooms that are measured but never heated. | Zeigt Räume, die gemessen, aber nie beheizt werden. |
| Thermostat window detection counted | Fensterkennung der Thermostate mitzählen |
| Counts a thermostat's window detection for a room. | Zählt die Fensterkennung eines Thermostats für einen Raum. |
| Room sensor correction | Fühler-Korrektur |
| Heats by the room sensor, not by the thermostat's own. | Heizt nach dem Raumsensor statt nach dem Fühler am Thermostat. |
| Warm up at full power | Mit voller Kraft aufheizen |
| Opens the radiators of a cold room at once instead of step by step. | Öffnet die Heizkörper eines kalten Raums sofort statt in Schritten. |
| Rooms where airing brings damp | Räume, in die Lüften Feuchte bringt |
| Warns against airing them when the summer air would dampen them. | Warnt vor dem Lüften, wenn die Sommerluft sie feuchter machen würde. |
| Rooms that keep their schedule on leaving | Räume, die beim Gehen beim Zeitplan bleiben |
| Leaving the home does not lower them. | Beim Gehen werden sie nicht abgesenkt. |
| Rooms a guest does not use | Räume, die ein Gast nicht nutzt |
| With guest mode on, they are still lowered when you leave. | Im Gastmodus werden sie beim Gehen trotzdem abgesenkt. |
| Costs | Kosten |
| Estimates the heating bill from the allocators' readings. | Schätzt die Heizkostenabrechnung aus den Ablesungen der Verteiler. |
| Cooling costs | Kühlkosten |
| What the cooling has cost, from its energy readings. | Was die Kühlung gekostet hat, aus ihren Verbrauchswerten. |
| Electricity costs | Stromkosten |
| What chosen devices have cost in electricity. | Was ausgewählte Geräte an Strom gekostet haben. |
| Allocator readings by radio | Verteiler per Funk ablesen |
| Reads the allocators' radio telegrams, with a receiver on the server. | Liest die Funktelegramme der Verteiler, mit einem Empfänger am Server. |
| Changes and what they did | Änderungen und ihre Wirkung |
| Compares the time before and after a change you wrote down. | Vergleicht die Zeit vor und nach einer notierten Änderung. |
| Garage door | Garagentor |
| Opens and closes the door and tells when it stays open. | Öffnet und schließt das Tor und meldet, wenn es offen bleibt. |
| Opening on arrival | Öffnen bei der Ankunft |
| Opens the door when you arrive by car. | Öffnet das Tor, wenn du mit dem Auto ankommst. |
| Cooling | Kühlung |
| Cools rooms with an air conditioner by temperature and schedule. | Kühlt Räume mit einem Klimagerät nach Temperatur und Zeitplan. |
| Care of the air conditioner | Pflege des Klimageräts |
| Reminds of cleaning after so many hours of use. | Erinnert nach so vielen Betriebsstunden an die Reinigung. |
| Lamps | Lampen |
| Switches lamps from the dashboards and when you leave. | Schaltet Lampen über die Dashboards und beim Gehen. |
| Good night | Gute Nacht |
| One button that puts the home to bed. | Ein Knopf, der die Wohnung schlafen legt. |
| Lamps that stay on at night | Lampen, die nachts anbleiben |
| Lamps that Good night leaves on. | Lampen, die „Gute Nacht“ anlässt. |
| Remote | Fernbedienung |
| A remote's buttons switch lamps. | Die Tasten einer Fernbedienung schalten Lampen. |
| Lamps at dusk | Lampen in der Dämmerung |
| Switches a lamp on at dusk and off later. | Schaltet eine Lampe zur Dämmerung ein und später aus. |
| Lived-in look | Bewohnt wirken |
| Switches lamps in the evening as if somebody were home. | Schaltet abends Lampen, als wäre jemand zu Hause. |
| Lamps off on leaving | Lampen aus beim Gehen |
| Switches lamps off on leaving. | Schaltet Lampen beim Gehen aus. |
| Laundry | Wäsche |
| Says when the washing machine or dryer is done. | Sagt, wann Waschmaschine oder Trockner fertig sind. |
| Care of the machines | Pflege der Geräte |
| Reminds of cleaning after so many runs. | Erinnert nach so vielen Läufen an die Reinigung. |
| A dryer's short run | Kurzer Trocknerlauf |
| Says when the dryer stops long before its usual time. | Meldet, wenn der Trockner lange vor der üblichen Zeit aufhört. |
| Second reminder | Zweite Erinnerung |
| Reminds again while the laundry has not been taken out. | Erinnert noch einmal, solange die Wäsche nicht ausgeräumt ist. |
| Cost of a run | Kosten eines Laufs |
| Says what a run has cost, from a price per kWh. | Nennt, was ein Lauf gekostet hat, aus einem Preis je kWh. |
| Parcels | Pakete |
| Shows the parcels expected today, from the mail. | Zeigt die heute erwarteten Pakete aus den E-Mails. |
| Camera | Kamera |
| An indoor camera that watches only after leaving. | Eine Innenkamera, die erst nach dem Gehen wacht. |
| Live picture | Live-Bild |
| Shows the camera's live picture on the dashboard. | Zeigt das Live-Bild der Kamera auf dem Dashboard. |
| Camera not reachable | Kamera nicht erreichbar |
| After leaving, tells when the camera has no power or Wi-Fi. | Meldet nach dem Gehen, wenn die Kamera ohne Strom oder WLAN ist. |
| Bin days | Müllabfuhr |
| Says which bin goes out, from the city's calendar. | Sagt aus dem Kalender der Stadt, welche Tonne raus muss. |
| Fetching the calendar | Kalender abholen |
| Fetches the calendar again from the city's form. | Holt den Kalender erneut über das Formular der Stadt. |
| Weather warnings | Wetterwarnungen |
| Tells of official storm, frost and heat warnings. | Meldet amtliche Warnungen vor Sturm, Frost und Hitze. |
| Battery forecast | Batterie-Vorschau |
| Says weeks ahead which battery to buy. | Sagt Wochen vorher, welche Batterie zu kaufen ist. |
| Battery types | Batterietypen |
| Names each battery's type, so the forecast says what to buy. | Nennt den Typ jeder Batterie, damit die Vorschau sagt, was zu kaufen ist. |
| Shopping list and appointments | Einkaufsliste und Termine |
| The file for the shopping list and the appointments. | Die Datei für die Einkaufsliste und die Termine. |
| Appointments | Termine |
| Shows the next 7 days of named calendars, on a page of their own. | Zeigt die nächsten 7 Tage benannter Kalender auf einer eigenen Seite. |
| Appointments on the wall | Termine an der Wand |
| The next one of today on the wall: its time, or time and title. | Der nächste von heute an der Wand: die Uhrzeit, oder Uhrzeit und Titel. |
| Shopping list | Einkaufsliste |
| Shows how much is on the list, with a page that opens it. | Zeigt, wie viel auf der Liste steht, mit einer Seite, die sie öffnet. |
| Shopping list on the wall | Einkaufsliste an der Wand |
| The number on the wall dashboard. A tap opens the list. | Die Anzahl auf der Wandübersicht. Ein Tipp öffnet die Liste. |
| TV | Fernseher |
| Shows the TV's state and lets you switch it off. | Zeigt den Zustand des Fernsehers und lässt ihn ausschalten. |
| Messages on the TV | Meldungen am Fernseher |
| Shows some messages on the TV while it is on. | Zeigt manche Meldungen am Fernseher, solange er läuft. |
| Music when coming home | Musik beim Heimkommen |
| Plays music on the TV when somebody comes home. | Spielt Musik am Fernseher, wenn jemand heimkommt. |
| A playlist instead of one video | Playlist statt eines Videos |
| Starts a different song of a playlist each time. | Beginnt jedes Mal mit einem anderen Lied einer Playlist. |
| A lamp follows the film | Lampe folgt dem Film |
| A lamp goes off when a film starts and on again at a pause. | Eine Lampe geht beim Start eines Films aus und bei einer Pause wieder an. |
| TV off on leaving | Fernseher aus beim Gehen |
| Switches the TV off on leaving. | Schaltet den Fernseher beim Gehen aus. |
| TV in its room | Fernseher im Zimmer |
| On or off and a switch for both, on the room's page or on the floor plan. | An oder aus und beides schaltbar, auf der Seite des Zimmers oder im Grundriss. |
| Sound through a receiver | Ton über einen Receiver |
| The TV's sound comes from a receiver. | Der Ton des Fernsehers kommt aus einem Receiver. |
| Floor plan | Grundriss |
| Draws the home's rooms, lamps and machines. | Zeichnet Räume, Lampen und Geräte der Wohnung. |
| Who gets a message | Wer eine Meldung bekommt |
| Some messages can go to named phones instead of the usual one. | Manche Meldungen können an benannte Handys statt an das übliche gehen. |
| Pollen forecast | Pollenflug |
| A forecast of chosen pollen for the home's region. | Eine Vorhersage ausgewählter Pollen für die Region. |
| What is in a parcel | Was im Paket ist |
| Named people can see what a parcel holds and who sent it. | Benannte Personen sehen, was im Paket ist und von wem. |
| Messages to the phone | Meldungen aufs Handy |
| Sends a copy of each message to a phone. | Schickt von jeder Meldung eine Kopie an ein Handy. |
| Daily summary | Tagesübersicht |
| What can wait comes as one message at a time you choose. | Was warten kann, kommt gesammelt zu einer Uhrzeit deiner Wahl. |
| Alerts without Home Assistant | Alarme ohne Home Assistant |
| The server says itself when the stack is down. | Der Server meldet selbst, wenn das System ausfällt. |
| Alarm when the server is silent | Alarm, wenn der Server schweigt |
| A service outside the home tells of a power or internet cut. | Ein Dienst außerhalb meldet Strom- oder Internetausfall. |
| A plug that watches the server | Steckdose, die den Server prüft |
| A Shelly plug at home says when the server does not answer. | Eine Shelly-Steckdose meldet, wenn der Server nicht antwortet. |
| Automatic updates | Automatische Updates |
| The server installs new releases at night. | Der Server installiert neue Versionen nachts. |
| A second backup copy | Zweite Kopie der Sicherung |
| Backups are also copied to a second place. | Sicherungen werden zusätzlich an einen zweiten Ort kopiert. |
| Backup outside the home | Sicherung außer Haus |
| An encrypted copy leaves the home every night. | Eine verschlüsselte Kopie verlässt jede Nacht das Haus. |
| Weather location | Ort für das Wetter |
| Where the outdoor temperature is asked for. | Der Ort, für den die Außentemperatur abgefragt wird. |
| FRITZ!Box | FRITZ!Box |
| Thermostats and presence from the router. | Thermostate und Anwesenheit aus dem Router. |
| Zigbee devices | Zigbee-Geräte |
| Sensors and valves over a Zigbee coordinator. | Sensoren und Ventile über einen Zigbee-Koordinator. |
| Receiver for the allocators | Empfänger für die Verteiler |
| A radio stick that receives the allocators' telegrams. | Ein Funkstick, der die Telegramme der Verteiler empfängt. |
| Bluetooth sensors | Bluetooth-Sensoren |
| Room sensors over the server's Bluetooth. | Raumsensoren über das Bluetooth des Servers. |
| Extras | Extras |
| What is on and where it is set | Was an ist und wo man es einstellt |
| As of the last `./cave apply`. Changes made in the files since then are not shown yet. | Stand des letzten `./cave apply`. Spätere Änderungen in den Dateien stehen hier noch nicht. |
| Change a file on the server, then run `sudo -u cave ./cave apply` in `/opt/cave`. It checks the file first. | Ändere die Datei auf dem Server und führe in `/opt/cave` `sudo -u cave ./cave apply` aus. Es prüft sie zuerst. |
| This page only shows. Nothing on it switches anything. | Diese Seite zeigt nur. Sie schaltet nichts. |
| The switches | Die Schalter |
| They are on “More” of the heating dashboard. | Sie stehen unter „Mehr“ im Heizungs-Dashboard. |
| Heating | Heizung |
| Other parts | Weitere Teile |
| About people | Zu Personen |
| Set in Home Assistant | In Home Assistant eingestellt |
| Set up on the server or on a device | Auf dem Server oder an einem Gerät eingerichtet |
| This page never says whether these are used. | Ob sie genutzt werden, zeigt diese Seite nie. |
| The helpers are under Settings → Devices & services → Helpers. | Die Helfer stehen unter Einstellungen → Geräte & Dienste → Helfer. |
| This page cannot see whether these are on. | Ob sie an sind, sieht diese Seite nicht. |
| Set up | Eingerichtet |
| Not set up | Nicht eingerichtet |
| acts | ist aktiv |
| switched off | ausgeschaltet |
| learns only | lernt nur |
| warns only | warnt nur |
| Set up, but not running: see Settings → Repairs. | Eingerichtet, läuft aber nicht: siehe Einstellungen → Reparaturen. |
| No room can take part yet. | Noch kein Raum kann mitmachen. |
| Needs first: {what} | Braucht zuerst: {what} |
| a room with a temperature sensor whose thermostat takes no outside temperature | ein Raum mit Temperatursensor, dessen Thermostat keine Außenmessung nimmt |
| a room with a temperature and a humidity sensor | ein Raum mit Temperatur- und Feuchtesensor |
| a lamp | eine Lampe |
| To set it up: {line} in {file}. | Zum Einrichten: {line} in {file}. |
| {key} is in the file already, without a value. Write {line} there. | {key} steht schon ohne Wert in der Datei. Schreibe dort {line}. |
| Guide: {guide} | Anleitung: {guide} |
| Takes part: {rooms}. | Dabei: {rooms}. |
| Not: {rooms}. | Nicht dabei: {rooms}. |
| In: {rooms}. | In: {rooms}. |
| {room} ({reason}) | {room} ({reason}) |
| left out in the file | in der Datei ausgenommen |
| no temperature sensor | kein Temperatursensor |
| no humidity sensor | kein Feuchtesensor |
| no schedule | kein Zeitplan |
| its schedule is not a schedule helper | sein Zeitplan ist kein Zeitplan-Helfer |
| Replaced by the note “open or on”. | Der Hinweis „offen oder an“ ersetzt sie. |
| With the switch off, "Window left open" does not come for the rooms it covers either. | Ist der Schalter aus, kommt für die Räume, die sie abdeckt, auch „Fenster noch offen“ nicht. |
| While set up, the window reminder's message on leaving is not sent, switch on or off. | Solange dieser Hinweis eingerichtet ist, schickt die Fenster-Erinnerung beim Gehen keine Meldung, auch wenn sein Schalter aus ist. |
| This page could not be made. The other pages are not affected. | Diese Seite konnte nicht erzeugt werden. Die anderen Seiten sind nicht betroffen. |
| The cards for {file} could not be made. Everything else is not affected. | Die Karten zu {file} konnten nicht erzeugt werden. Alles andere ist nicht betroffen. |
| {items} and {last} | {items} und {last} |
| Window contact | Fensterkontakt |
| Window contact {number} | Fensterkontakt {number} |
| Humidity | Luftfeuchte |
| Warm up now | Jetzt aufheizen |
| 30 min | 30 Min. |
| 1 h | 1 Std. |
| 2 h | 2 Std. |
| Who is home | Wer ist zu Hause |
| Guest mode | Gastmodus |
| The home stays as it is when you leave: heating, lamps and cooling go on. | Wenn ihr geht, bleibt alles an: Heizung, Lampen und Kühlung laufen weiter. |
| Home mode | Modus |
| Leaving now | Wir gehen |
| Back home | Wieder da |
| Set the home to away? Every room heats to the away temperature until you choose Back home. | Auf „Abwesend“ stellen? Alle Räume heizen auf Abwesenheitstemperatur, bis du „Wieder da“ wählst. |
| Set the home to away? {names} keeps its schedule: no room heats to the away temperature. | Auf „Abwesend“ stellen? {names} bleibt beim Zeitplan: Kein Raum wird abgesenkt. |
| Set the home to away? {names} keep their schedule: no room heats to the away temperature. | Auf „Abwesend“ stellen? {names} bleiben beim Zeitplan: Kein Raum wird abgesenkt. |
| Set the home to away? Every room but {names} heats to the away temperature until you choose Back home; {names} keeps its schedule. | Auf „Abwesend“ stellen? Alle Räume außer {names} heizen nur noch auf Abwesenheitstemperatur, bis du „Wieder da“ wählst; {names} bleibt beim Zeitplan. |
| Set the home to away? Every room but {names} heats to the away temperature until you choose Back home; {names} keep their schedule. | Auf „Abwesend“ stellen? Alle Räume außer {names} heizen nur noch auf Abwesenheitstemperatur, bis du „Wieder da“ wählst; {names} bleiben beim Zeitplan. |
| Set the home to auto? Every room follows its schedule again. | Auf „Automatik“ stellen? Alle Räume folgen wieder ihrem Zeitplan. |
| On our way | Wir sind unterwegs |
| The rooms are warming up until you arrive, until {time} at the latest. Tap here to stop. | Die Räume heizen auf, bis ihr da seid, längstens bis {time}. Zum Abbrechen hier tippen. |
| Rooms | Räume |
| No rooms are configured yet. Describe them in `cave/heating.yaml` and run `./cave apply`; this dashboard is generated again from that file. | Noch keine Räume eingerichtet. Beschreibe sie in `cave/heating.yaml` und führe `./cave apply` aus; aus dieser Datei wird das Dashboard neu erzeugt. |
| No rooms yet. Describe them in `cave/heating.yaml` and run `./cave apply`. | Noch keine Räume. Beschreibe sie in `cave/heating.yaml` und führe `./cave apply` aus. |
| Lamps | Lampen |
| Cooling: {room} | Kühlung: {room} |
| Garage door | Garagentor |
| settings | Einstellungen |
| mould risk | Schimmelgefahr |
| week plan | Wochenplan |
| garage door | Garagentor |
| cooling | Kühlung |
| laundry | Wäsche |
| parcels | Pakete |
| cameras | Kameras |
| bins | Müll |
| weather warnings | Wetterwarnungen |
| pollen | Pollen |
| temperatures | Temperaturen |
| maintenance | Wartung |
| insights | Auswertung |
| {parts}. | {parts}. |
| Batteries, unavailable devices, the rooms that need attention and the thermostats' link losses. | Batterien, nicht erreichbare Geräte, Räume mit Problemen und Verbindungsabbrüche der Thermostate. |
| The hours each room called for heat and had its windows open, per day. | Pro Tag und Raum: Stunden mit Wärmeanforderung und Stunden mit offenem Fenster. |
| Temperatures, 24 hours | Temperaturen, 24 Stunden |
| Airing brings damp in now | Lüften bringt jetzt Feuchte hinein |
| Airing does no harm now | Lüften schadet jetzt nicht |
| Whether airing does harm is not known | Ob Lüften schadet, ist nicht bekannt |
| Since {since}. | Seit {since}. |
| Not judged yet. | Noch nicht beurteilt. |
| Without a season the summer mode changes nothing. | Solange die Jahreszeit unbekannt ist, ändert der Sommermodus nichts. |
| **The home mode off was set by hand**: the summer mode never switches it to auto. | **Von Hand ausgeschaltet**: Der Sommermodus ändert das nie. |
| **The home mode is away**: the summer mode never changes it. | **Der Modus ist „Abwesend“**: Der Sommermodus ändert ihn nie. |
| **A hand change holds**: the summer mode leaves the home mode as it is until the season changes. | **Von Hand eingestellt**: Der Sommermodus ändert den Modus nicht, bis die Jahreszeit wechselt. |
| No hand change holds. | Nichts von Hand eingestellt. |
| The season is not available. | Keine Angabe zur Jahreszeit. |
| Holiday | Urlaub |
| {time} on {day} | {day}, {time} Uhr |
| an unknown time | unbekannt |
| No holiday is set or planned. | Kein Urlaub eingestellt oder geplant. |
| **Planned** from {start} to {end}. | **Geplant**: {start} bis {end}. |
| **On holiday** until {end}. | **Im Urlaub** bis {end}. |
| **Warming up for the return** until someone is home, at the latest until {until}. | **Aufheizen für die Rückkehr**, bis jemand zu Hause ist, spätestens bis {until}. |
| **Warming up for the return** until {until}. | **Aufheizen für die Rückkehr** bis {until}. |
| The warm-up for the return begins at {begins}. | Beginn des Aufheizens für die Rückkehr: {begins}. |
| The warm-up for the return begins at {begins} at the latest. | Spätester Beginn des Aufheizens für die Rückkehr: {begins}. |
| No warm-up: the holiday temperature holds until the end. | Kein Aufheizen: Die Urlaubstemperatur gilt bis zum Ende. |
| From the calendar. | Aus dem Kalender. |
| The holiday begins when guest mode is switched off. | Der Urlaub beginnt, wenn der Gastmodus ausgeschaltet wird. |
| Set on this dashboard. | In diesem Dashboard eingestellt. |
| The holiday is not available. | Keine Angabe zum Urlaub. |
| Week plan | Wochenplan |
| Mon | Mo |
| Tue | Di |
| Wed | Mi |
| Thu | Do |
| Fri | Fr |
| Sat | Sa |
| Sun | So |
| eco all day | ganztags Absenkung |
| Not known: the schedule helper cannot be read. | Unbekannt: Der Zeitplan lässt sich nicht lesen. |
| Comfort in these times, eco outside them. Change them in the room's schedule helper: [Settings → Devices & services → Helpers]\(/config/helpers). | Komfort zu diesen Zeiten, sonst Absenkung. Ändern kannst du sie im Zeitplan-Helfer des Raums: [Einstellungen → Geräte & Dienste → Helfer]\(/config/helpers). |
| With pre-heat on, a room may start to warm up earlier. | Mit Vorheizen kann ein Raum früher anfangen aufzuheizen. |
| **Today** is a public holiday: the rooms follow their Sunday. | **Heute** ist Feiertag: Die Räume folgen ihrem Sonntag. |
| **Today** is a day off: the rooms follow their Sunday. | **Heute** ist ein freier Tag: Die Räume folgen ihrem Sonntag. |
| **Tomorrow** is a public holiday: the rooms follow their Sunday. | **Morgen** ist Feiertag: Die Räume folgen ihrem Sonntag. |
| **Tomorrow** is a day off: the rooms follow their Sunday. | **Morgen** ist ein freier Tag: Die Räume folgen ihrem Sonntag. |
| Mould risk | Schimmelgefahr |
| Humidity at the coldest wall | Luftfeuchte an der kältesten Wand |
| Dew point | Taupunkt |
| Needs attention | Bitte nachsehen |
| needs attention | bitte nachsehen |
| **{room}**: {what} | **{room}**: {what} |
| Tap here for the maintenance view. | Tippe hier für die Wartung. |
| Rooms needing attention | Räume mit Problemen |
| No room with a thermostat is configured yet. | Noch kein Raum mit Thermostat eingerichtet. |
| No rooms are configured yet. | Noch keine Räume eingerichtet. |
| **{room}**: needs attention | **{room}**: bitte nachsehen |
| All rooms are ok. | Alle Räume sind in Ordnung. |
| Batteries | Batterien |
| low | schwach |
| ok | in Ordnung |
| To buy: | Zu kaufen: |
| {count} x {type} | {count} x {type} |
| To change, no type written: | Zu wechseln, ohne Typ: |
| about 1 week | etwa 1 Woche |
| about {weeks} weeks | etwa {weeks} Wochen |
| more than 2 months | mehr als 2 Monate |
| not known yet | noch nicht bekannt |
| ok (no forecast) | in Ordnung (keine Vorhersage) |
| No battery sensors known to Home Assistant. | Home Assistant kennt keine Batteriesensoren. |
| Unavailable devices | Nicht erreichbare Geräte |
| All devices are available. | Alle Geräte sind erreichbar. |
| Thermostat link losses, 7 days | Verbindungsabbrüche der Thermostate, 7 Tage |
| unknown | unbekannt |
| unavailable | nicht erreichbar |
| ok | in Ordnung |
| pending | wartet auf Bestätigung |
| unresponsive | antwortet nicht |
| blocked | lehnt Befehle ab |
| held | angehalten (Geräteprüfung) |
| unavailable | nicht erreichbar |
| missing | fehlt |
| Opening is for a person who sees the door: nothing but the opener's force limit stops it. | Öffne das Tor nur, wenn du es siehst: Nur die Kraftbegrenzung des Antriebs kann es anhalten. |
| Open the garage door? Only if you see it and nothing is in its way. | Garagentor öffnen? Nur, wenn du es siehst und nichts im Weg ist. |
| Close the garage door? Only if you see it and nothing is in its way. | Garagentor schließen? Nur, wenn du es siehst und nichts im Weg ist. |
| Clear the problem? Only after you have looked at the door. | Problem quittieren? Erst, wenn du nach dem Tor gesehen hast. |
| Switch arrival opening? When on, the door opens by itself on arrival. | Öffnen bei Ankunft umschalten? Wenn es an ist, öffnet sich das Tor bei der Ankunft von selbst. |
| Open | Öffnen |
| Close | Schließen |
| **Problem:** | **Problem:** |
| Look at the door, then press “Clear problem”. | Sieh nach dem Tor und drücke dann „Problem quittieren“. |
| No problem. | Keine Probleme. |
| **Last refused**: {why} | **Zuletzt abgelehnt**: {why} |
| Laundry | Wäsche |
| idle | bereit |
| running | läuft |
| done | fertig |
| stopped | unterbrochen |
| not loaded | nicht geladen |
| **{machine}**: {state} | **{machine}**: {state} |
| since {time} | seit {time} Uhr |
| {task}: {count} of {every} runs since {day} | {task}: {count} von {every} Läufen seit {day} |
| {task}: {count} of {every} hours since {day} | {task}: {count} von {every} Stunden seit {day} |
| due now | jetzt fällig |
| Is it done? The count begins at zero again. | Ist es erledigt? Die Zählung beginnt wieder bei null. |
| Shopping list | Einkaufsliste |
| {count} to buy | {count} offen |
| Nothing to buy | Nichts offen |
| List not reachable. Look under Settings, Devices & services. | Liste nicht erreichbar. Sieh unter Einstellungen, Geräte & Dienste nach. |
| Appointments | Termine |
| Calendar not reachable. Look under Settings, Devices & services. | Kalender nicht erreichbar. Sieh unter Einstellungen, Geräte & Dienste nach. |
| Parcels | Pakete |
| ready for pickup | abholbereit |
| could not be delivered | nicht zugestellt |
| delivered | zugestellt |
| overdue | überfällig |
| on its way | unterwegs |
| today | heute |
| tomorrow | morgen |
| by today | bis heute |
| by tomorrow | bis morgen |
| by {date} | bis {date} |
| {day} {start}–{end} | {day} {start}–{end} Uhr |
| {day} by {end} | {day} bis {end} Uhr |
| {number} parcel | {number} Paket |
| {number} parcels | {number} Pakete |
| Parcel delivered | Paket zugestellt |
| On its way | Unterwegs |
| What is on its way, and when it is expected. | Was unterwegs ist und wann es erwartet wird. |
| announced | angekündigt |
| out for delivery | in Zustellung |
| delivered today | heute zugestellt |
| no day known yet | noch kein Termin bekannt |
| New message from {carrier}, please look at the mail. | Neue Nachricht von {carrier}, bitte in der Mail nachsehen. |
| expected {date} | erwartet {date} |
| No parcel is expected. | Kein Paket erwartet. |
| Nothing is known about the parcels at the moment. | Zu den Paketen ist gerade nichts bekannt. |
| The mailbox has not been reachable for more than a day, so the list may be out of date. | Das Postfach ist seit über einem Tag nicht erreichbar, die Liste ist vielleicht veraltet. |
| Cameras | Kameras |
| Not an alarm system: without power, internet or the camera maker's servers it sees nothing and says nothing. | Keine Alarmanlage: Ohne Strom, Internet oder die Server des Herstellers sieht und meldet die Kamera nichts. |
| Camera paused | Kamera pausiert |
| **Remote** | **Fernbedienung** |
| Button {number} | Taste {number} |
| {button}: {lamp} | {button}: {lamp} |
| {button}, {press}: {lamp} | {button}, {press}: {lamp} |
| double press | doppelt drücken |
| triple press | dreimal drücken |
| long press | lang drücken |
| long double press | lang und doppelt drücken |
| long triple press | lang und dreimal drücken |
| hold press | gedrückt halten |
| Not known yet. | Noch unbekannt. |
| - **Deciding temperature**: {temperature} | - **Maßgebliche Temperatur**: {temperature} |
| none | keine |
| the air conditioner's own reading | Messwert der Klimaanlage |
| - **The air conditioner cools** | - **Die Klimaanlage kühlt** |
| - **The air conditioner cools** at {target} °C | - **Die Klimaanlage kühlt** auf {target} °C |
| - **The air conditioner cools** (it shows {shown} °C) | - **Die Klimaanlage kühlt** (sie zeigt {shown} °C) |
| - **The air conditioner cools** at {target} °C (it shows {shown} °C) | - **Die Klimaanlage kühlt** auf {target} °C (sie zeigt {shown} °C) |
| - **The air conditioner does not cool** | - **Die Klimaanlage kühlt nicht** |
| - A change at the air conditioner holds until {time} | - Eine Änderung an der Klimaanlage gilt bis {time} Uhr |
| - The compressor rests until {time} | - Der Kompressor macht Pause bis {time} Uhr |
| No floor plan yet. Describe it in `cave/plan.yaml` (version 2) and run `./cave apply`. | Noch kein Grundriss. Beschreibe ihn in `cave/plan.yaml` (Version 2) und führe `./cave apply` aus. |
| **The floor plan is not shown.** `cave/plan.yaml` is version 1 (a picture with positions in percent), which this release does not draw any more. Rewrite it as version 2 (the guide, "The plan view"), or move it away, and run `./cave apply`. | **Der Grundriss wird nicht angezeigt.** `cave/plan.yaml` hat Version 1 (ein Bild mit Positionen in Prozent), die diese Ausgabe nicht mehr zeichnet. Schreibe die Datei als Version 2 neu (Anleitung: „The plan view“) oder verschiebe sie und führe `./cave apply` aus. |
| Enter a reading | Ablesung eintragen |
| Stand at the radiator and note the allocator's **current value**: on the QUNDIS Q caloric 5.5 the number shown for two seconds without a letter before it, not the one after **MD** (the reference date) or **M** (its value), not the checksum (**c**) and not **k**. Choose the radiator, type the value, then *Record the reading*. The first reading after the reference date also needs the reference-date value, the one after **M**. | Stell dich an den Heizkörper und notiere den **aktuellen Wert** des Verteilers: beim QUNDIS Q caloric 5.5 die Zahl, die zwei Sekunden lang ohne Buchstaben davor erscheint, nicht die nach **MD** (Stichtag) oder **M** (Stichtagswert), nicht die Prüfsumme (**c**) und nicht **k**. Wähle den Heizkörper, gib den Wert ein und tippe auf *Ablesung speichern*. Die erste Ablesung nach dem Stichtag braucht auch den Stichtagswert, die Zahl nach **M**. |
| Allocators | Heizkostenverteiler |
| **Exchanges** | **Gerätetausch** |
| No allocator has been exchanged. | Kein Verteiler wurde getauscht. |
| {radiator}: allocator {serial} since {day} | {radiator}: Verteiler {serial} seit {day} |
| Radiator | Heizkörper |
| Last reading | Letzter Wert |
| Read on | Abgelesen am |
| Units this period | Einheiten, laufender Zeitraum |
| - **{name}**: {value} is held as implausible: confirm or correct it above. | - **{name}**: Der Wert {value} ist unplausibel und wird zurückgehalten. Bestätige oder korrigiere ihn oben. |
| - **{name}**: enter the reference-date value of {days}. | - **{name}**: Trage den Stichtagswert vom {days} ein. |
| - **{name}**: last read {days} days ago. | - **{name}**: zuletzt vor {days} Tagen abgelesen. |
| Units | Einheiten |
| Units read per month | Abgelesene Einheiten pro Monat |
| {radiator}: units read last calendar month | {radiator}: abgelesene Einheiten im letzten Monat |
| **{period}**, units between the readings that open the month and the next one. | **{period}**: Einheiten von der Ablesung am Monatsanfang bis zur Ablesung am Anfang des nächsten Monats. |
| **No month read at both edges yet**, units between the readings that open the month and the next one. | **Noch kein Monat vollständig abgelesen.** Gezählt wird von der Ablesung am Monatsanfang bis zur Ablesung am Anfang des nächsten Monats. |
| Flat | Wohnung |
| Room | Raum |
| Units | Einheiten |
| Share | Anteil |
| Month before | Vormonat |
| Change | Änderung |
| Euros | Euro |
| Last month | Letzter Monat |
| This period | Laufender Zeitraum |
| Previous period | Voriger Zeitraum |
| Base share, flat only | Grundkosten, nur Wohnung |
| **Last month** for the flat: | **Letzter Monat** für die Wohnung: |
| **This period** for the flat: | **Laufender Zeitraum** für die Wohnung: |
| **Previous period** for the flat: | **Voriger Zeitraum** für die Wohnung: |
| *Billed*: from the bill. *Read*: readings priced at the bill of their period. | *Abgerechnet*: steht so in der Abrechnung. *Abgelesen*: Ablesungen, berechnet mit dem Preis aus der Abrechnung desselben Zeitraums. |
| *Provisional*: readings priced at a price that is not their period's bill. | *Vorläufig*: Ablesungen, berechnet mit einem Preis, der nicht aus der Abrechnung ihres Zeitraums stammt. |
| *Rough*: spread from the advance payment. | *Grob*: aus der Vorauszahlung verteilt. |
| *Not priced*: no price, or a scale or rating factor is not known yet. | *Ohne Preis*: Es fehlt ein Preis, oder ein Skalen- oder Bewertungsfaktor ist noch unbekannt. |
| billed | abgerechnet |
| read | abgelesen |
| provisional | vorläufig |
| estimated | geschätzt |
| rough | grob |
| unverified | ungeprüft |
| not priced | ohne Preis |
| Two weeks | Zwei Wochen |
| Week A from {day}: **{units}** units. | Woche A ab {day}: **{units}** Einheiten. |
| Week B from {day}: **{units}** units. | Woche B ab {day}: **{units}** Einheiten. |
| Week B against week A: **{percent} %**. | Woche B gegenüber Woche A: **{percent} %**. |
| Missing a reading at an edge of week A: {names}. | Für Woche A fehlt die Ablesung am Anfang oder am Ende: {names}. |
| Missing a reading at an edge of week B: {names}. | Für Woche B fehlt die Ablesung am Anfang oder am Ende: {names}. |
| Choose the first day of each week. The comparison uses the readings taken on that day and seven days later, entered with the form above. | Wähle den ersten Tag jeder Woche. Verglichen werden die Ablesungen an diesem Tag und sieben Tage später, eingetragen mit dem Formular oben. |
| Week A had {degree_days} degree-days. | Woche A hatte {degree_days} Gradtage. |
| Week B had {degree_days} degree-days. | Woche B hatte {degree_days} Gradtage. |
| What did it bring? | Was hat es gebracht? |
| No change is entered. | Keine Änderung eingetragen. |
| Bills | Abrechnungen |
| No bill is entered yet. | Noch keine Abrechnung eingetragen. |
| **{period}**: heating {total} €, from the readings {readings}. | **{period}**: Heizung {total} €, nach den Ablesungen {readings}. |
| **{period}**: heating {total} €, from the readings {readings}, difference {difference} €. | **{period}**: Heizung {total} €, nach den Ablesungen {readings}, Differenz {difference} €. |
| not known | unbekannt |
| - {radiator} ({serial}): billed {billed}, read {read} | - {radiator} ({serial}): abgerechnet {billed}, abgelesen {read} |
| - {radiator} ({serial}): billed {billed}, read {read} — differs | - {radiator} ({serial}): abgerechnet {billed}, abgelesen {read} — weicht ab |
| **Monthly information** | **Monatliche Verbrauchsinformation** |
| Month | Monat |
| Provider | Anbieter |
| Radiators (rated) | Heizkörper (bewertet) |
| Difference | Differenz |
| {number} units | {number} Einheiten |
| Days and weeks | Tage und Wochen |
| Today | Heute |
| Yesterday | Gestern |
| This week | Diese Woche |
| Last week | Letzte Woche |
| **The flat, day by day:** | **Die Wohnung, Tag für Tag:** |
| Not estimated: {what}. | Nicht geschätzt: {what}. |
| Calculator | Rechner |
| **What if** the heating had been set differently over a past period? Choose the room (or all), what changes and by how much (kelvin, hours a day or days; negative is less), and the period (left empty: the last complete heating season with readings), then *Calculate*. It changes nothing in the heating. | **Was wäre gewesen**, wenn du in einem vergangenen Zeitraum anders geheizt hättest? Wähle den Raum (oder alle), was sich ändert und um wie viel (Kelvin, Stunden am Tag oder Tage; negativ heißt weniger) und den Zeitraum (leer: die letzte vollständige Heizperiode mit Ablesungen). Tippe dann auf *Berechnen*. An der Heizung ändert sich dadurch nichts. |
| For the cooling, choose *cooling target* and a cooled room (or all): +2 is cooling to two degrees warmer. It answers in kWh, coarser than for the heating, and only from 30 days of the counter compared with a meter (`cooling.verified`). | Für die Kühlung wählst du *Kühlziel* und einen gekühlten Raum (oder alle): +2 heißt zwei Grad wärmer kühlen. Die Antwort kommt in kWh, gröber als beim Heizen, und erst, wenn der Zähler 30 Tage lang mit einem Messgerät verglichen wurde (`cooling.verified`). |
| comfort temperature | Komforttemperatur |
| eco temperature | Absenktemperatur |
| away temperature | Abwesenheitstemperatur |
| comfort hours | Komfortstunden |
| away days | Tage abwesend |
| cooling target | Kühlziel |
| K | K |
| h a day | Std. am Tag |
| days | Tage |
| all rooms | alle Räume |
| room {room} | Raum {room} |
| {start} to {end} | {start} bis {end} |
| **{change} {amount} {unit}**, {rooms}, {period}: | **{change} {amount} {unit}**, {rooms}, {period}: |
| kWh | kWh |
| raw units | Roheinheiten |
| rated units | bewertete Einheiten |
| **{units}** {basis} (from {low} to {high}) against {read} read. | **{units}** {basis} (von {low} bis {high}), abgelesen: {read}. |
| **{units}** {basis} (from {low} to {high}) against {read} read, **{percent} %** (from {low_percent} to {high_percent} %). | **{units}** {basis} (von {low} bis {high}), abgelesen: {read}. Das sind **{percent} %** (von {low_percent} bis {high_percent} %). |
| In euros: **{euros} €** {kind} (from {low} to {high} €). | In Euro: **{euros} €** {kind} (von {low} bis {high} €). |
| No euros: {why}. | Keine Euro-Beträge: {why}. |
| The range covers only the spread of the fit. What the model leaves out: | Die Spanne zeigt nur die Streuung der Schätzung. Was das Modell außer Acht lässt: |
| **No answer yet**: not enough of the verified counter for this period. | **Noch keine Antwort**: Für diesen Zeitraum gibt es zu wenige geprüfte Zählerwerte. |
| **No answer yet**: not enough readings for this period. | **Noch keine Antwort**: Für diesen Zeitraum reichen die Ablesungen nicht. |
| No calculation yet. | Noch nichts berechnet. |
| Cooling electricity | Kühlstrom |
| Cooling electricity per day (kWh) | Kühlstrom pro Tag (kWh) |
| This month | Dieser Monat |
| This year | Dieses Jahr |
| Last year | Letztes Jahr |
| **Held** (not counted, see the problem): {hours}. | **Zurückgehalten** (nicht gezählt, siehe Problem): {hours}. |
| **Held** (not counted, see the problem): {hours} | **Zurückgehalten** (nicht gezählt, siehe Problem): {hours} |
| Electricity | Strom |
| Measured devices | Gemessene Geräte |
| *Read* from each plug's counter. Only the devices measured by a plug, dearest first this year. Left out: the basic charge of the electricity contract, and the cooling, which is counted on its own. So this is not the flat's electricity. | *Abgelesen* vom Zähler jeder Steckdose. Nur die Geräte mit Messsteckdose, die teuersten dieses Jahres zuerst. Nicht enthalten: der Grundpreis des Stromvertrags und die Kühlung, die getrennt gezählt wird. Das ist also nicht der Strom der Wohnung. |
| Called for heat | Wärme angefordert |
| Windows open | Fenster offen |
| Last days | Letzte Tage |
| Hours per day and room | Stunden pro Tag und Raum |
| These are **durations, not energy**: how much heat a radiator gave is not known. A room calls for heat while one of its thermostats says it heats, or, where none says what it does (a FRITZ! thermostat), while the room's temperature is below its target; a thermostat's own reading sits next to the radiator. Windows are open while a window contact, or a thermostat's own window detection, says so; a detection lasts as long as the thermostat's window mode, not as long as the window was open. \* means that some hours of the day or week were not known. | Das sind **Zeiten, kein Verbrauch**: Wie viel Wärme ein Heizkörper abgegeben hat, ist nicht bekannt. Ein Raum fordert Wärme an, solange eines seiner Thermostate meldet, dass es heizt. Meldet keines, was es tut (FRITZ!-Thermostate), zählt die Zeit, in der der Raum kälter ist als seine Zieltemperatur; der Wert eines Thermostats wird direkt am Heizkörper gemessen. Fenster sind offen, solange ein Fensterkontakt oder die Fenstererkennung eines Thermostats es meldet; eine Erkennung dauert so lange wie der Fenstermodus des Thermostats, nicht so lange, wie das Fenster offen war. \* heißt, dass einige Stunden des Tages oder der Woche unbekannt waren. |
| Last 7 days | Letzte 7 Tage |
| Windows, last 7 days | Fenster, letzte 7 Tage |
| {hours} h | {hours} Std. |
| not known | unbekannt |
| no source | keine Quelle |
| watching | beobachtet |
| reports nothing | meldet nichts |
| paused | pausiert |
| not watching | beobachtet nicht |
| not reachable | nicht erreichbar |
| Tap for the live picture. | Tippe für das Live-Bild. |
| Everything off | Alles aus |
| Good night | Gute Nacht |
| {name} (stays on) | {name} (bleibt an) |
| On: {names}. | An: {names}. |
| No reachable lamp is on. | Keine erreichbare Lampe ist an. |
| No lamp is on. | Keine Lampe ist an. |
| Not reachable: {names}. | Nicht erreichbar: {names}. |
| Window open: {names}. | Fenster offen: {names}. |
| Maybe open: {names}. | Vielleicht offen: {names}. |
| No open window known. | Kein offenes Fenster bekannt. |
| Watched: {watched} of {rooms} rooms. | Überwacht: {watched} von {rooms} Räumen. |
| **Lamps during a holiday** | **Lampen im Urlaub** |
| from sunset, off by {off_at} at the latest | ab Sonnenuntergang, spätestens um {off_at} Uhr aus |
| from {number} minute after sunset, off by {off_at} at the latest | ab {number} Minute nach Sonnenuntergang, spätestens um {off_at} Uhr aus |
| from {number} minutes after sunset, off by {off_at} at the latest | ab {number} Minuten nach Sonnenuntergang, spätestens um {off_at} Uhr aus |
| from {number} minute before sunset, off by {off_at} at the latest | ab {number} Minute vor Sonnenuntergang, spätestens um {off_at} Uhr aus |
| from {number} minutes before sunset, off by {off_at} at the latest | ab {number} Minuten vor Sonnenuntergang, spätestens um {off_at} Uhr aus |
| Holiday lamps paused | Urlaubslampen pausiert |
| Bins | Müll |
| Today | Heute |
| Tomorrow | Morgen |
| No bin dates left | Keine Abholtermine mehr |
| no date | kein Termin |
| The dates reach until {date}. | Die Termine reichen bis {date}. |
| City form: {problem}. | Formular der Stadt: {problem}. |
| it could not be reached | nicht erreichbar |
| it refused to answer | Antwort verweigert |
| it is not as expected | anders als erwartet |
| the street is not in its list | die Straße steht nicht in seiner Liste |
| it gave out no calendar | es kam kein Kalender |
| its calendar lacks a bin | in seinem Kalender fehlt eine Tonne |
| a calendar ends earlier than the dates before it, not taken | ein Kalender endet früher als die bisherigen Termine, nicht übernommen |
| Entries ahead that fit no bin: {number}. | Kommende Einträge ohne passende Tonne: {number}. |
| January | Januar |
| February | Februar |
| March | März |
| April | April |
| May | Mai |
| June | Juni |
| July | Juli |
| August | August |
| September | September |
| October | Oktober |
| November | November |
| December | Dezember |
| {hours} h | {hours} Std. |
| {minutes} min | {minutes} Min. |
| {hours} h {minutes} min | {hours} Std. {minutes} Min. |
| Pollen | Pollen |
| hazel | Hasel |
| alder | Erle |
| ash | Esche |
| birch | Birke |
| grasses | Gräser |
| rye | Roggen |
| mugwort | Beifuß |
| ragweed | Ambrosia |
| none | keine |
| none to low | keine bis gering |
| low | gering |
| low to medium | gering bis mittel |
| medium | mittel |
| medium to high | mittel bis hoch |
| high | hoch |
| not known | nicht bekannt |
| Pollen: not known. | Pollen: nicht bekannt. |
| The last forecast is of {date}. | Die letzte Vorhersage ist vom {date}. |
| Pollen today: {today}. Tomorrow: {tomorrow}. | Pollen heute: {today}. Morgen: {tomorrow}. |
| Today: {items} | Heute: {items} |
| Tomorrow: {items} | Morgen: {items} |
| Forecast of {date}. | Vorhersage vom {date}. |
| The DWD's pollen forecast cannot be reached. | Die Pollenvorhersage des DWD ist nicht erreichbar. |
| The DWD's pollen forecast cannot be read. | Die Pollenvorhersage des DWD ist nicht lesbar. |
| Weather warnings | Wetterwarnungen |
| Storm | Sturm |
| Thunderstorm | Gewitter |
| Heavy rain | Starkregen |
| Slippery ice | Glatteis |
| Severe frost | Strenger Frost |
| Heat | Hitze |
| Snow | Schneefall |
| Thaw | Tauwetter |
| Weather | Wetter |
| level {level} | Stufe {level} |
| advance information | Vorabinformation |
| today | heute |
| tomorrow | morgen |
| {day} {start} to {end} | {day} {start} bis {end} Uhr |
| {first} to {last} | {first} bis {last} |
| {day} {time} | {day} {time} Uhr |
| No warnings. | Keine Warnungen. |
| No warnings as of {when}. | Keine Warnungen, Stand {when}. |
| No news from the weather service since {when}. | Keine Nachricht vom Wetterdienst seit {when}. |
| No news from the weather service yet. | Noch keine Nachricht vom Wetterdienst. |
| Weather warnings are not set up: see Settings, Repairs. | Wetterwarnungen sind nicht eingerichtet: siehe Einstellungen, Reparaturen. |
| Check the windows. | Prüfe die Fenster. |
| From the weather service, in German: {text} | Vom Wetterdienst: {text} |
| Source: Deutscher Wetterdienst | Quelle: Deutscher Wetterdienst |
| parcel | Paket |
| parcels | Pakete |
| Parcel delivered | Paket zugestellt |
| on the way | unterwegs |
| today | heute |
| tomorrow | morgen |
| by | bis |
| ready for pickup | abholbereit |
| DHL | DHL |
| Hermes | Hermes |
| DPD | DPD |
| UPS | UPS |
| Amazon | Amazon |
| No bin dates left | Keine Abholtermine mehr |
| to buy | offen |
| Nothing to buy | Nichts offen |
| List not reachable. Look under Settings, Devices & services. | Liste nicht erreichbar. Sieh unter Einstellungen, Geräte & Dienste nach. |
| Next at %s | Nächster um %s Uhr |
| Next today, all day | Heute, ganztägig |
| Storm | Sturm |
| Thunderstorm | Gewitter |
| Heavy rain | Starkregen |
| Ice | Glatteis |
| Frost | Frost |
| Heat | Hitze |
| Snow | Schnee |
| Thaw | Tauwetter |
| Weather | Wetter |
| level | Stufe |
| advance | Vorabinfo |
| No weather news | Keine Wetterdaten |
| Check the windows | Fenster prüfen |
| watching | beobachtet |
| reports nothing | meldet nichts |
| not watching | beobachtet nicht |
| paused | pausiert |
| Everything off | Alles aus |
| Good night | Gute Nacht |
| On | An |
| No lamp is on. | Keine Lampe ist an. |
| No reachable lamp is on. | Keine erreichbare Lampe ist an. |
| stays on | bleibt an |
| Not reachable | Nicht erreichbar |
| Window open | Fenster offen |
| Maybe open | Vielleicht offen |
| No open window known. | Kein offenes Fenster bekannt. |
| Watched: %s of %s rooms. | Überwacht: %s von %s Räumen. |
| On our way | Wir sind unterwegs |
| Warm the rooms | Räume aufheizen |
| Warming up, until %s. Tap to stop | Heizt auf, bis %s. Tippen beendet |
| On | An |
| Off | Aus |
| Not reachable. Switch it on with its own remote control. | Nicht erreichbar. Schalte ihn mit seiner eigenen Fernbedienung ein. |
| Quieter | Leiser |
| Play | Abspielen |
| Pause | Pause |
| Louder | Lauter |
| Switch off | Ausschalten |
| Switch on | Einschalten |
| The TV is being switched on. If it stays off, tap again in half a minute. | Der Fernseher wird eingeschaltet. Bleibt er aus, tippe in einer halben Minute noch einmal. |
| That did not work | Hat nicht geklappt |
| On | An |
| Off | Aus |
| Not reachable. Switch it on with its own remote control. | Nicht erreichbar. Schalte ihn mit seiner eigenen Fernbedienung ein. |
| Switch off | Ausschalten |
| Switch on | Einschalten |
| {name}: on | {name}: an |
| {name}: off | {name}: aus |
| The TV cannot be reached. Switch it on with its remote. | Der Fernseher ist nicht erreichbar. Schalte ihn mit seiner Fernbedienung ein. |
| Music when coming home | Musik beim Heimkommen |
