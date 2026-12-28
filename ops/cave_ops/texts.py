"""Every message ``cave`` sends through Home Assistant, in each language (work package 73).

``TEXTS`` maps a message's key to one template per language (``en``, ``de``), with named
placeholders, as the integrations' tables do; it is the table that the page of all messages is
made from. ``render`` writes one key in one language.
``msg``, ``join`` and ``when`` make a ``Text``: a string that reads as the English message
everywhere (the terminal, the journal, the record of the last update and check, ``cave status``)
and can still be written in the other language when it is sent (``notify``). A value may itself be
a ``Text``; a plain string (a name, a path, the text of an exception, the last lines of a command)
is quoted as it is, except where ``render`` is given a rule for it: ``notify`` has one for the
notification in Home Assistant and one for a phone.

Adding ``+`` or an f-string to a ``Text`` gives a plain string, whose translation is lost: put the
pieces together with ``join`` or give them a key of their own. ``notify`` takes a ``Text`` only,
which mypy enforces.

The commands that replace their own checkout import this module when they start (through
``notify``), so the texts are those of the release that runs.
"""

from __future__ import annotations

import datetime
from collections.abc import Callable, Iterable, Mapping
from string import Formatter

ENGLISH = "en"
GERMAN = "de"

TEXTS: dict[str, dict[str, str]] = {}


def _add(key: str, english: str, german: str) -> None:
    TEXTS[key] = {ENGLISH: english, GERMAN: german}


# ---------------------------------------------------------------------------------------- titles
_add("title.update", "cave update", "cave: Update")
_add("title.backup", "cave backup", "cave: Sicherung")
_add("title.restore", "cave restore", "cave: Wiederherstellung")
_add("title.offsite", "cave offsite", "cave: Sicherung außer Haus")

# ---------------------------------------------------------------------------------------- shared
_add("no_message", "no message", "keine Meldung")
_add("checkout", "checkout", "Arbeitskopie")
_add("healthy", "healthy", "in Ordnung")
_add("unhealthy", "not healthy: {problems}", "nicht in Ordnung: {problems}")
_add(
    "lock.busy",
    "{holder} is running; try again when it has finished",
    "Gerade läuft {holder}. Versuche es danach noch einmal",
)
_add("lock.holder.backup", "a backup", "eine Sicherung")
_add("lock.holder.restore", "a restore", "eine Wiederherstellung")
_add("lock.holder.apply", "apply", "`cave apply`")
_add("lock.holder.bootstrap", "bootstrap", "`cave bootstrap`")
_add("lock.holder.update", "another update", "ein anderes Update")
_add("lock.holder.check", "a configuration check", "eine Konfigurationsprüfung")
_add("lock.holder.release_check", "the release check", "die Update-Suche")
_add("lock.holder.other", "another command", "ein anderer cave-Befehl")
_add(
    "restore.way_out",
    "Run the same `sudo ./cave restore` again, restore another archive, or put the state from "
    "before back with `sudo ./cave restore --undo` (docs/operations.md, 'A restore that cannot "
    "finish').",
    "Starte dieselbe Wiederherstellung mit `sudo ./cave restore` noch einmal, stelle eine andere "
    "Sicherung wieder her oder hole mit `sudo ./cave restore --undo` den Stand von davor zurück "
    "(docs/operations.md, 'A restore that cannot finish').",
)

# ---------------------------------------------------------------------------------------- health
_add(
    "health.compose_config",
    "docker compose config failed: {cause}",
    "`docker compose config` ist fehlgeschlagen: {cause}",
)
_add(
    "health.compose_ps",
    "docker compose ps failed: {cause}",
    "`docker compose ps` ist fehlgeschlagen: {cause}",
)
_add(
    "health.compose_json",
    "docker compose ps gave output that is not JSON",
    "`docker compose ps` lieferte kein JSON",
)
_add("health.no_container", "{service}: no container", "{service}: kein Container")
_add(
    "health.state",
    "{service}: {state}",
    "{service}: {state}",
)
_add("health.not_running", "{service}: not running", "{service}: läuft nicht")
_add(
    "health.check",
    "{service}: health check {health}",
    "{service}: {health}",
)
_add("health.api", "Home Assistant API: {cause}", "Home-Assistant-API: {cause}")
_add(
    "health.starting",
    "Home Assistant is {state}, not RUNNING",
    "Home Assistant ist noch nicht fertig gestartet (Zustand: {state})",
)
_add("health.unknown_state", "in an unknown state", "unbekannt")
_add(
    "health.recovery",
    "Home Assistant is in recovery or safe mode: its configuration is broken",
    "Home Assistant läuft im Wiederherstellungs- oder abgesicherten Modus: Die Konfiguration "
    "ist fehlerhaft",
)
_add(
    "health.no_entry",
    "Home Assistant has not set up {domain}: it has no config entry of it",
    "Home Assistant hat {domain} nicht eingerichtet: Es gibt keinen Eintrag dafür",
)
_add(
    "health.entry_state",
    "Home Assistant's config entry of {domain} is {states}, not loaded",
    "Home Assistant konnte {domain} nicht laden (Zustand: {states})",
)
_add(
    "health.copy_missing",
    "{domain} has no applied file {name}, so {consequence}: run `sudo -u cave ./cave apply`, or "
    "restore the file from a backup",
    "Für {domain} fehlt die Datei {name}, deshalb {consequence}. Führe `sudo -u cave ./cave "
    "apply` aus oder hole die Datei aus einer Sicherung",
)
_add("health.no_room", "the heating runs no room", "wird kein Raum geheizt")
_add(
    "health.copy_refused",
    "{domain} refused its applied file {name}: Home Assistant's repair notice of it says why",
    "{domain} nimmt die Datei {name} nicht an. Den Grund findest du in Home Assistant unter "
    "Reparaturen",
)

# -------------------------------------------------------------------------- broker login, button
_add(
    "logins.wrong_user",
    "CAVE_MQTT_USER is {user}, but the broker's access control list (mosquitto/acl) gives Home "
    "Assistant's topics to the login {home} alone, so Home Assistant would get none. Set "
    "CAVE_MQTT_USER={home} in .env, run `sudo ./cave update` (it writes the broker's password "
    "file), `./cave up` and `./cave bootstrap`, which gives Home Assistant's MQTT entry the "
    "login of .env.",
    "CAVE_MQTT_USER ist {user}, die Zugriffsliste des Brokers (mosquitto/acl) gibt die Themen "
    "von Home Assistant aber nur dem Login {home}. Home Assistant würde nichts empfangen. Setze "
    "in .env CAVE_MQTT_USER={home} und führe dann nacheinander `sudo ./cave update`, `./cave up` "
    "und `./cave bootstrap` aus.",
)
_add(
    "button.problem.missing",
    "{units} missing",
    "es fehlt: {units}",
)
_add("button.problem.disabled", "{units} not enabled", "{units} nicht aktiviert")
_add("button.problem.failed", "{units} failed", "{units} fehlgeschlagen")
_add("button.problem.outdated", "{units} out of date", "{units} veraltet")
_add(
    "button.problem.directories",
    "{units} not right (owner, mode, or not a directory)",
    "{units} nicht in Ordnung (Eigentümer, Rechte oder kein Verzeichnis)",
)
_add("button.problem.other", "{units} {state}", "{units} {state}")
_add(
    "button.not_set_up",
    "The Install button in Home Assistant is not set up: {problem}. `{command}` sets it up; "
    "until then Home Assistant refuses Install and the check for updates, and the nightly update "
    "and `sudo ./cave update` work as before.",
    "Der Installieren-Knopf in Home Assistant ist nicht eingerichtet: {problem}. Führe auf dem "
    "Server `{command}` aus. Bis dahin funktionieren der Knopf und die Suche nach Updates nicht; "
    "das nächtliche Update und `sudo ./cave update` laufen wie bisher.",
)

# ---------------------------------------------------------------------------------------- backup
_add(
    "backup.update_interrupted",
    "No backup was made: the update to {release} was interrupted ({phase}) and the state may be "
    "incomplete. `sudo ./cave update --recover` finishes it; the next backup then runs as usual.",
    "Keine Sicherung: Das Update auf {release} wurde unterbrochen ({phase}), der Stand ist "
    "vielleicht unvollständig. Führe `sudo ./cave update --recover` aus, um es abzuschließen; "
    "danach läuft die nächste Sicherung wie gewohnt.",
)
_add(
    "backup.restore_interrupted",
    "No backup was made: a restore of {archive} was interrupted and the state may be half "
    "restored. {way_out}",
    "Keine Sicherung: Die Wiederherstellung von {archive} wurde unterbrochen, der Stand ist "
    "vielleicht nur halb wiederhergestellt. {way_out}",
)
_add("backup.busy", "No backup was made: {busy}.", "Keine Sicherung: {busy}.")
_add(
    "backup.failed",
    "The backup failed: {cause}. No new archive was written; older ones are kept.",
    "Die Sicherung ist fehlgeschlagen: {cause}. Kein neues Archiv; die älteren bleiben erhalten.",
)
_add(
    "backup.failed_after_room",
    "The backup failed: {cause}. No new archive was written",
    "Die Sicherung ist fehlgeschlagen: {cause}. Kein neues Archiv",
)
_add(
    "backup.written",
    "Backup {name} written to {directory} ({size:.1f} MiB, {databases} database(s) copied online)",
    "Sicherung {name} in {directory} gespeichert ({size:.1f} MiB, Datenbanken im Betrieb "
    "kopiert: {databases})",
)
_add(
    "backup.unreadable",
    "; WARNING: {files} could not be read as a SQLite database (damaged?) and was archived as "
    "it is",
    "; WARNUNG: {files} war nicht als SQLite-Datenbank lesbar (beschädigt?) und wurde "
    "unverändert archiviert",
)
_add(
    "backup.override_left_out",
    "; {file} was left out ({why})",
    "; {file} wurde ausgelassen ({why})",
)
_add(
    "backup.links_left_out",
    "; {count} symbolic link(s) pointing outside their directory were left out ({links})",
    "; ausgelassene symbolische Links, die aus ihrem Verzeichnis hinauszeigen: {count} ({links})",
)
_add(
    "backup.pruned",
    "; {removed} older archive(s) removed, {left} left",
    "; ältere Archive gelöscht: {removed}, noch da: {left}",
)
_add(
    "backup.room_deleted",
    "; to make room in {directory}, {deleted} archive(s) were deleted, among them some that would "
    "have been kept: {left} left there",
    "; um in {directory} Platz zu schaffen, wurden Archive gelöscht: {deleted}, darunter welche, "
    "die sonst geblieben wären; noch da: {left}",
)
_add(
    "backup.room_recent",
    " ({names} written within the last 7 days had to go too)",
    " (auch {names} aus den letzten 7 Tagen musste weichen)",
)
_add(
    "backup.room_held",
    "; WARNING: deleting in {directory} did not free its space (a file system with snapshots?): "
    "no more archives are deleted there for room until {needed:.0f} MiB are free",
    "; WARNUNG: Löschen in {directory} hat keinen Platz freigegeben (ein Dateisystem mit "
    "Schnappschüssen?): Dort wird für Platz nichts mehr gelöscht, bis {needed:.0f} MiB frei sind",
)
_add(
    "backup.none_whole",
    "; WARNING: room is short in {directory} and none of its newest archives can be read whole, "
    "so nothing was deleted there",
    "; WARNUNG: In {directory} ist der Platz knapp, und keines der neuesten Archive ließ sich "
    "vollständig lesen; dort wurde nichts gelöscht",
)
_add(
    "backup.no_room",
    "The backup failed: there is not enough room in the backup directory {directory}: about "
    "{needed:.0f} MiB are needed and {free:.0f} MiB are free. No new archive was written",
    "Die Sicherung ist fehlgeschlagen: Im Sicherungsverzeichnis {directory} ist nicht genug "
    "Platz: Etwa {needed:.0f} MiB werden gebraucht, {free:.0f} MiB sind frei. Kein neues Archiv",
)
_add(
    "backup.disk_full",
    "The backup failed: the disk of the backup directory {directory} filled up while the archive "
    "was written; {free:.0f} MiB are free. No new archive was written",
    "Die Sicherung ist fehlgeschlagen: Die Platte des Sicherungsverzeichnisses {directory} lief "
    "beim Schreiben voll; {free:.0f} MiB sind frei. Kein neues Archiv",
)
_add(
    "backup.not_whole",
    "the new archive was not whole when read back from the disk and was removed",
    "das neue Archiv war beim Zurücklesen nicht vollständig und wurde entfernt",
)
_add(
    "backup.copy_no_room",
    ". There is not enough room at the second place {directory} (about {needed:.0f} MiB are "
    "needed, {free:.0f} MiB are free): the copy was not made",
    ". Am zweiten Ort {directory} ist nicht genug Platz (etwa {needed:.0f} MiB nötig, "
    "{free:.0f} MiB frei): Die Kopie wurde nicht angelegt",
)
_add(
    "backup.copy_damaged",
    "the copy did not read back as the archive is and was removed",
    "die zurückgelesene Kopie stimmte nicht mit dem Archiv überein und wurde entfernt",
)
_add(
    "backup.same_disk",
    "; WARNING: {directory} is on the server's own disk (a drive that is not mounted?): the copy "
    "there protects against nothing",
    "; WARNUNG: {directory} liegt auf der Platte des Servers selbst (Laufwerk nicht "
    "eingehängt?): Die Kopie dort schützt vor nichts",
)
_add(
    "backup.same_directory",
    "; {directory} is the backup directory itself: no second copy was made",
    "; {directory} ist das Sicherungsverzeichnis selbst: keine zweite Kopie",
)
_add(
    "backup.no_copy_dir",
    ". The copy to CAVE_BACKUP_COPY_TO={directory} FAILED: it is not a directory (not "
    "mounted?); nothing was created there",
    ". Die Kopie nach CAVE_BACKUP_COPY_TO={directory} ist FEHLGESCHLAGEN: kein Verzeichnis "
    "(nicht eingehängt?); dort wurde nichts angelegt",
)
_add("backup.copied", "; copied to {directory}", "; nach {directory} kopiert")
_add(
    "backup.copy_failed",
    ". The copy to {directory} FAILED: {cause}",
    ". Die Kopie nach {directory} ist FEHLGESCHLAGEN: {cause}",
)

_add(
    "override.unsafe_link",
    "it is a symbolic link to {link}, which is absolute or contains '..'",
    "symbolischer Link auf {link}, der absolut ist oder '..' enthält",
)
_add(
    "override.not_regular",
    "it is neither a regular file nor a symbolic link",
    "weder eine normale Datei noch ein symbolischer Link",
)
_add(
    "override.replaced",
    "it was replaced by a symbolic link while it was read",
    "sie wurde beim Lesen durch einen symbolischen Link ersetzt",
)

# ------------------------------------------------------------------ the dashboard after an update
_add(
    "dashboard.generator",
    "the generator ended with exit status {status}: {detail}",
    "der Generator endete mit Exit-Status {status}: {detail}",
)
_add(
    "dashboard.failed",
    "The heating dashboard was not regenerated with {label} ({reason}). Home Assistant shows the "
    "dashboard file as it was, which may lack what {label} changes in it; the heating is not "
    "affected. `{apply}` on the server regenerates it; otherwise the next run of `cave update` "
    "tries again.",
    "Das Heizungs-Dashboard wurde nicht mit {label} neu erzeugt ({reason}). Home Assistant zeigt "
    "es wie bisher, eventuell ohne die Neuerungen von {label}; die Heizung ist nicht betroffen. "
    "Führe auf dem Server `{apply}` aus, um es neu zu erzeugen; sonst versucht es das nächste "
    "`cave update` wieder.",
)

_add(
    "dashboard.incomplete",
    "The heating dashboard was made with {label}, but a part of it is missing: what belongs to "
    "{missing}. Everything else works as before, the heating too. This is a fault in this "
    "version, not in your files; you do not need to change anything.",
    "Das Heizungs-Dashboard wurde mit {label} erzeugt, aber ein Teil davon fehlt: was zu "
    "{missing} gehört. Alles andere funktioniert wie bisher, auch die Heizung. Der Fehler "
    "liegt an dieser Version, nicht an deinen Dateien; du musst nichts ändern.",
)

# ---------------------------------------------------------------------------------------- update
_add(
    "update.not_updated_busy",
    "Not updated: {busy}. Nothing was changed.",
    "Nicht aktualisiert: {busy}. Nichts wurde geändert.",
)
_add(
    "update.lock_timeout",
    "Not updated: {holder} held the lock for {minutes:.0f} minutes, so {release} was not "
    "installed. Nothing was changed; press Install again.",
    "Nicht aktualisiert: {minutes:.0f} Minuten lang lief {holder}, deshalb wurde {release} nicht "
    "installiert. Nichts wurde geändert. Tippe noch einmal auf Installieren.",
)
_add("update.note", " Note: {notes}.", " Hinweis: {notes}.")
_add(
    "update.record_unwritten",
    " (The update record could not be written; `cave status` may be out of date.)",
    " (Das Update-Protokoll konnte nicht geschrieben werden; `cave status` ist vielleicht "
    "veraltet.)",
)
_add(
    "update.no_record",
    "The update record could not be written ({cause}), and without it an update that is cut off "
    "could not be finished. Nothing was changed.",
    "Das Update-Protokoll ließ sich nicht schreiben ({cause}), und ohne es ließe sich ein "
    "abgebrochenes Update nicht abschließen. Nichts wurde geändert.",
)
_add(
    "update.restore_unfinished",
    "Not updating: a restore of {archive} was interrupted, and the state may be half "
    "restored. {way_out} Nothing was changed.",
    "Kein Update: Die Wiederherstellung von {archive} wurde unterbrochen, der Stand ist "
    "vielleicht nur halb wiederhergestellt. {way_out} Nichts wurde geändert.",
)
_add(
    "update.fetch_failed",
    "Could not fetch releases: {cause}. Nothing was changed; the next run tries again.",
    "Neue Versionen konnten nicht geholt werden: {cause}. Nichts wurde geändert; der nächste "
    "Lauf versucht es wieder.",
)
_add(
    "update.list_failed",
    "Could not list the releases: {cause}.",
    "Die Versionen konnten nicht aufgelistet werden: {cause}.",
)
_add(
    "update.skipped_one",
    "{versions} failed before and was skipped; {chosen} is the newest release that has not "
    "failed (`sudo ./cave update --force` tries the newest)",
    "{versions} ist schon einmal fehlgeschlagen und wurde übersprungen; {chosen} ist die "
    "neueste Version ohne Fehlschlag (`sudo ./cave update --force` versucht die neueste)",
)
_add(
    "update.skipped_more",
    "{versions} failed before and were skipped; {chosen} is the newest release that has not "
    "failed (`sudo ./cave update --force` tries the newest)",
    "{versions} sind schon einmal fehlgeschlagen und wurden übersprungen; {chosen} ist die "
    "neueste Version ohne Fehlschlag (`sudo ./cave update --force` versucht die neueste)",
)
_add(
    "update.step",
    "{step} must not be jumped over: {newest} is installed only after it",
    "{step} darf nicht übersprungen werden: {newest} wird erst danach installiert",
)
_add(
    "update.step_failed",
    "{step} must not be jumped over, so it stays skipped when a newer release appears: {newest} "
    "and every other release after it wait until {step} is installed (`sudo ./cave update "
    "--force` tries it again) or a newer release names another one in its place",
    "{step} darf nicht übersprungen werden und bleibt deshalb auch dann ausgelassen, wenn eine "
    "neuere Version erscheint: {newest} und jede andere Version danach warten, bis {step} "
    "installiert ist (`sudo ./cave update --force` versucht es erneut) oder eine neuere Version "
    "eine andere an deren Stelle setzt",
)
_add(
    "update.step_skipped",
    "{versions} failed before; {chosen} is the newest release before {step} that has not failed",
    "{versions}: schon einmal fehlgeschlagen; {chosen} ist die neueste Version vor {step} ohne "
    "Fehlschlag",
)
_add(
    "request.installed",
    "Not updated: Home Assistant asked for {target}, but it is installed already. Nothing was "
    "changed.",
    "Nicht aktualisiert: Home Assistant wollte {target}, die Version ist schon installiert. "
    "Nichts wurde geändert.",
)
_add(
    "request.failed_before",
    "Not updated: Home Assistant asked for {target}, but it failed before ({time}) and is "
    "skipped. Nothing was changed; `sudo ./cave update --force` on the server tries it again.",
    "Nicht aktualisiert: Home Assistant wollte {target}, die Version ist aber schon einmal "
    "fehlgeschlagen ({time}) und wird übersprungen. Nichts wurde geändert; "
    "`sudo ./cave update --force` auf dem Server versucht es erneut.",
)
_add(
    "request.not_listed",
    "Not updated: Home Assistant asked for {target}, but it is not a release on main newer than "
    "the installed {installed}. Nothing was changed.",
    "Nicht aktualisiert: Home Assistant wollte {target}, das ist aber keine veröffentlichte "
    "Version, die neuer ist als die installierte ({installed}). Nichts wurde geändert.",
)
_add(
    "request.newer",
    "Not updated: Home Assistant asked for {target}, but a newer release, {chosen}, has appeared "
    "since the button was shown. Nothing was changed; Home Assistant offers {chosen} now: open "
    "its entry again to read its release notes, and press Install again.",
    "Nicht aktualisiert: Home Assistant wollte {target}, inzwischen gibt es aber die neuere "
    "Version {chosen}. Nichts wurde geändert. Home Assistant bietet jetzt {chosen} an: Öffne den "
    "Eintrag noch einmal, lies die Versionshinweise und tippe auf Installieren.",
)
_add(
    "request.step",
    "Not updated: Home Assistant asked for {target}, but {step} must not be jumped over and has "
    "to be installed first. Nothing was changed; open the entry again to see what Home Assistant "
    "offers now.",
    "Nicht aktualisiert: Home Assistant wollte {target}, {step} darf aber nicht übersprungen "
    "werden und muss zuerst installiert werden. Nichts wurde geändert. Öffne den Eintrag noch "
    "einmal, um zu sehen, was Home Assistant jetzt anbietet.",
)
_add(
    "request.waits",
    "Not updated: Home Assistant asked for {target}, but {failed}, which is newer, failed while "
    "the installed release was not healthy. Until that one is healthy, only a release newer than "
    "{failed} is installed. Nothing was changed.",
    "Nicht aktualisiert: Home Assistant wollte {target}. Die neuere Version {failed} ist aber "
    "fehlgeschlagen, während die installierte nicht in Ordnung war. Bis sie wieder in Ordnung ist, "
    "wird nur eine Version installiert, die neuer ist als {failed}. Nichts wurde geändert.",
)
_add("update.no_tag", "Not updating to {release}: {cause}", "Kein Update auf {release}: {cause}")
_add(
    "update.stack_unhealthy",
    "Not updating to {release}: the running stack is {state}. A newer release cannot change "
    "that. Nothing was changed. See {operations}, 'The running stack is not healthy'.",
    "Kein Update auf {release}: Das laufende System ist {state}. Daran kann eine neuere Version "
    "nichts ändern. Nichts wurde geändert. Siehe {operations}, 'The running stack is not healthy'.",
)
_add(
    "update.no_token",
    "there is no script token yet (`./cave bootstrap` creates it), so the health check cannot "
    "tell a Home Assistant in recovery mode from a working one, and a broken release could pass "
    "as healthy",
    "Es gibt noch kein Skript-Token (`./cave bootstrap` legt es an). Die Prüfung kann so ein "
    "Home Assistant im Wiederherstellungsmodus nicht von einem funktionierenden unterscheiden, "
    "und eine fehlerhafte Version würde vielleicht nicht erkannt",
)
_add(
    "update.refused_auto",
    "Not updating to {release} automatically: {reason}. Nothing was changed. Run `sudo ./cave "
    "update` by hand to update anyway.",
    "Kein automatisches Update auf {release}: {reason}. Nichts wurde geändert. Wenn du trotzdem "
    "aktualisieren willst, führe `sudo ./cave update` aus.",
)
_add(
    "update.refused_request",
    "Not updating to {release} from Home Assistant: {reason}. Nothing was changed. Run `sudo "
    "./cave update` by hand to update anyway.",
    "Kein Update auf {release} aus Home Assistant: {reason}. Nichts wurde geändert. Wenn du "
    "trotzdem aktualisieren willst, führe `sudo ./cave update` aus.",
)
_add(
    "update.no_device",
    "Not updating to {release}: {service} needs the device {device}, which the server does not "
    "have now. No release starts {service} without it. Nothing was changed. Connect it, correct "
    "its name, or take the service out of COMPOSE_PROFILES or compose.override.yaml. See "
    "{operations}, 'The running stack is not healthy'.",
    "Kein Update auf {release}: {service} braucht das Gerät {device}, das der Server gerade nicht "
    "hat. Ohne das Gerät startet {service} mit keiner Version. Nichts wurde geändert. Schließe es "
    "an, korrigiere den Namen oder nimm den Dienst aus COMPOSE_PROFILES oder "
    "compose.override.yaml. Siehe {operations}, 'The running stack is not healthy'.",
)
_add(
    "update.elsewhere",
    "Not updating to {release}: {entries} in {data} is on another file system than the rest "
    "of the state, so the snapshot could not be put back by renaming. Nothing was changed. "
    "See {operations}, 'One file system'.",
    "Kein Update auf {release}: {entries} in {data} liegt auf einem anderen Dateisystem als "
    "die übrigen Daten, der Snapshot ließe sich nicht durch Umbenennen zurückspielen. Nichts "
    "wurde geändert. Siehe {operations}, 'One file system'.",
)
_add(
    "update.dirty",
    "Not updating to {release}: the checkout {root} has local changes ({detail}). Nothing was "
    "changed. See {operations}, 'Local changes'.",
    "Kein Update auf {release}: Die Arbeitskopie {root} hat lokale Änderungen ({detail}). "
    "Nichts wurde geändert. Siehe {operations}, 'Local changes'.",
)
_add(
    "update.held",
    "Not updating to {release} now: `cave device-check` holds {thermostats}, and the switch "
    "would stop Home Assistant under it. Nothing was changed; the next run tries again.",
    "Jetzt kein Update auf {release}: `cave device-check` prüft gerade {thermostats}, und das "
    "Update würde Home Assistant dabei anhalten. Nichts wurde geändert; der nächste Lauf "
    "versucht es wieder.",
)
_add(
    "update.held_long",
    "every run for more than three days found a thermostat held, now {thermostats}, so this update "
    "no longer waited for `cave device-check`; the room's target is sent once Home Assistant runs",
    "Seit mehr als drei Tagen war bei jedem Lauf ein Thermostat angehalten, jetzt {thermostats}. "
    "Deshalb hat dieses Update nicht mehr auf `cave device-check` gewartet. Sobald Home Assistant "
    "läuft, bekommt das Thermostat die Solltemperatur des Raums",
)
_add(
    "update.export_failed",
    "Not updating to {release}: exporting it failed: {cause}.",
    "Kein Update auf {release}: Der Export ist fehlgeschlagen: {cause}.",
)
_add(
    "update.compose_config",
    "Not updating to {release}: its Compose file does not accept this server's .env and "
    "compose.override.yaml: {cause}. Nothing was changed. Run `sudo -u cave ./cave init` (it "
    "adds variables a release needs), check compose.override.yaml, then `sudo ./cave update`.",
    "Kein Update auf {release}: Die Compose-Datei passt nicht zu .env und compose.override.yaml "
    "dieses Servers: {cause}. Nichts wurde geändert. Führe `sudo -u cave ./cave init` aus (es "
    "ergänzt fehlende Variablen), prüfe compose.override.yaml und starte dann `sudo ./cave "
    "update`.",
)
_add(
    "update.pull_failed",
    "Not updating to {release}: pulling its images failed: {cause}. Nothing was changed; the "
    "next run tries again.",
    "Kein Update auf {release}: Die Images konnten nicht geladen werden: {cause}. Nichts "
    "wurde geändert; der nächste Lauf versucht es wieder.",
)
_add(
    "update.no_space",
    "Not updating to {release}: the snapshot needs about {needed} MiB, but only {free} MiB are "
    "free on {data}. Nothing was changed.",
    "Kein Update auf {release}: Für die Kopie der Daten braucht es etwa {needed} MiB, auf {data} "
    "sind nur {free} MiB frei. Schaffe Platz; nichts wurde geändert.",
)
_add(
    "update.copy_failed",
    "Not updating to {release}: the copy of the state for the configuration check could not "
    "be made: {cause}. Nothing was changed; the next run tries again.",
    "Kein Update auf {release}: Die Kopie der Daten für die Konfigurationsprüfung ist "
    "fehlgeschlagen: {cause}. Nichts wurde geändert; der nächste Lauf versucht es wieder.",
)
_add(
    "update.no_applied",
    "Not updating to {release}: {file} does not exist. Run `sudo -u cave ./cave apply`. Nothing "
    "was changed.",
    "Kein Update auf {release}: {file} fehlt. Führe `sudo -u cave ./cave apply` aus. Nichts "
    "wurde geändert.",
)
_add(
    "check.rejects_config",
    "its Home Assistant rejects the configuration",
    "Das Home Assistant der neuen Version lehnt die Konfiguration ab",
)
_add(
    "check.rejects_applied",
    "it does not accept the applied {name}",
    "Die neue Version akzeptiert die angewendete Datei {name} nicht",
)
_add(
    "check.no_module",
    "the {what} is not in this release",
    "die Prüfung {what} ist in dieser Version nicht enthalten",
)
_add(
    "check.file_unread",
    "the {what} could not read the file it was given",
    "die Prüfung {what} konnte die übergebene Datei nicht lesen",
)
_add("check.timeout", "it timed out", "Zeitüberschreitung")
_add(
    "check.docker",
    "Docker could not run the container",
    "Docker konnte den Container nicht starten",
)
_add(
    "check.not_executable",
    "the command could not be executed",
    "der Befehl ließ sich nicht ausführen",
)
_add("check.not_found", "the command was not found", "der Befehl wurde nicht gefunden")
_add("check.status", "exit status {status}", "Exit-Status {status}")
_add(
    "update.check_could_not_run",
    "Not updating to {release}: the {what} could not run ({reason}: {tail}). This says nothing "
    "about your configuration. Nothing was changed; the next run tries again.",
    "Kein Update auf {release}: Die Prüfung {what} konnte nicht laufen ({reason}: {tail}). Das "
    "sagt nichts über die Konfiguration aus. Nichts wurde geändert; der nächste Lauf versucht es "
    "wieder.",
)
_add(
    "update.advice_adapt",
    "Adapt {file} as the messages say, run `sudo -u cave ./cave apply`, then `sudo ./cave update "
    "--force`.",
    "Ändere {file} so, wie es die Meldungen sagen, führe `sudo -u cave ./cave apply` aus und "
    "dann `sudo ./cave update --force`.",
)
_add(
    "update.advice_skip",
    "{release} is skipped until a newer release appears or `--force` is given.",
    "{release} wird übersprungen, bis eine neuere Version erscheint oder `--force` angegeben wird.",
)
_add(
    "update.check_failed",
    "Not updating to {release}: {rejected}: {detail}. Nothing was changed. {advice}",
    "Kein Update auf {release}: {rejected}: {detail}. Nichts wurde geändert. {advice}",
)

_add(
    "installed.head",
    "Installed {release} (was {before}); the stack is healthy.",
    "{release} installiert (vorher {before}); alles läuft.",
)
_add(
    "installed.head_heating",
    "Installed {release} (was {before}); the heating runs.",
    "{release} installiert (vorher {before}); die Heizung läuft.",
)
_add(
    "installed.head_repaired",
    "Installed {release} over {before}, which was not healthy; the heating runs again.",
    "{release} installiert. {before} davor war nicht in Ordnung, jetzt läuft die Heizung wieder.",
)
_add(
    "update.unwell",
    "not in order, but the heating does not need it: {problems}",
    "Nicht in Ordnung, aber für die Heizung nicht nötig: {problems}",
)
_add(
    "update.not_started",
    "{service} did not start ({cause}); the heating runs without it",
    "{service} ist nicht gestartet ({cause}); die Heizung läuft ohne",
)
_add(
    "update.optional_refused",
    "it does not accept the applied {name}, which the heating does not need: {cause}",
    "Die angewendete Datei {name} wird nicht akzeptiert, für die Heizung ist sie nicht nötig: "
    "{cause}",
)
_add(
    "installed.snapshot",
    "{head} The snapshot of the state from before the update is kept as {snapshot}.",
    "{head} Die Daten von vor dem Update bleiben als {snapshot} erhalten.",
)
_add(
    "installed.nothing_restarted",
    "{head} Nothing was restarted: the release changes nothing a service runs, so Home Assistant "
    "kept running, and no snapshot was needed.",
    "{head} Nichts wurde neu gestartet: Die Version ändert nichts an laufenden Diensten, Home "
    "Assistant lief weiter, eine Kopie der Daten war nicht nötig.",
)
_add(
    "installed.some_restarted",
    "{head} Only {services} restarted, the other services kept running: they run nothing the "
    "release changes. The snapshot of {services}'s state from before the update is kept as "
    "{snapshot}.",
    "{head} Neu gestartet: nur {services}. Die anderen Dienste liefen weiter, an ihnen ändert "
    "die Version nichts. Die Daten von {services} von vor dem Update bleiben als {snapshot} "
    "erhalten.",
)

_add(
    "reason.stop_failed",
    "the stack could not be stopped: {cause}",
    "Das System ließ sich nicht anhalten: {cause}",
)
_add(
    "reason.snapshot_failed",
    "the snapshot of the state failed: {cause}",
    "Der Snapshot ist fehlgeschlagen: {cause}",
)
_add(
    "reason.checkout_failed",
    "{release} could not be checked out: {cause}",
    "{release} ließ sich nicht bereitstellen: {cause}",
)
_add(
    "reason.start_failed",
    "{release} could not be started: {cause}",
    "{release} ließ sich nicht starten: {cause}",
)
_add(
    "reason.not_healthy",
    "{release} did not become healthy within {seconds:.0f} s: {problems}",
    "{release} lief nach {seconds:.0f} s noch nicht richtig: {problems}",
)
_add(
    "reason.exception",
    "the update was interrupted ({cause})",
    "Das Update wurde unterbrochen ({cause})",
)
_add(
    "reason.no_record",
    "the update record could not be written ({cause})",
    "Das Update-Protokoll ließ sich nicht schreiben ({cause})",
)
_add(
    "reason.earlier_start",
    "an earlier attempt could not start the previous release",
    "Ein früherer Versuch konnte die vorige Version nicht starten",
)
_add(
    "reason.earlier_way_back",
    "an earlier attempt could not finish the way back",
    "Ein früherer Versuch konnte den Rückweg nicht abschließen",
)
_add(
    "reason.killed_before",
    "it was interrupted (killed or a power cut) before the snapshot was complete",
    "Es gab einen Abbruch oder Stromausfall, bevor die Kopie der Daten fertig war",
)
_add(
    "reason.killed_during",
    "it was interrupted (killed or a power cut) during the switch",
    "Es gab einen Abbruch oder Stromausfall während des Wechsels",
)

_add(
    "reason.put_back_failed",
    "the state from before the update could not be put back: {cause}",
    "Der Stand von vor dem Update ließ sich nicht zurückspielen: {cause}",
)
_add(
    "back.none",
    "Not going back: {cause}. Nothing was changed. See {operations}, 'The installed release does "
    "not work'.",
    "Kein Schritt zurück: {cause}. Nichts wurde geändert. Siehe {operations}, 'The installed "
    "release does not work'.",
)
_add(
    "back.no_record",
    "no update is recorded that installed the release checked out here, so the release before it "
    "is not known",
    "Es ist kein Update vermerkt, das die ausgecheckte Version installiert hat, die Version davor "
    "ist also unbekannt",
)
_add(
    "back.not_older",
    "the release recorded as the one before, {release}, is not older than the one checked out here",
    "Die als vorige vermerkte Version {release} ist nicht älter als die ausgecheckte",
)
_add(
    "back.no_docker",
    "what runs cannot be found out ({problems})",
    "Es ist nicht zu ermitteln, was läuft ({problems})",
)
_add(
    "back.no_snapshot",
    "there is no whole snapshot of the state from before the update to {before}; `sudo ./cave "
    "update --back --state keep` goes back with today's state",
    "Es gibt keine vollständige Kopie der Daten von vor dem Update auf {before}; `sudo ./cave "
    "update --back --state keep` geht mit den heutigen Daten zurück",
)
_add(
    "back.recorder_newer",
    "{release} would record no history: the database has the schema {found} of a newer Home "
    "Assistant, and {release} reads up to {known}. {advice}",
    "{release} würde keinen Verlauf aufzeichnen: Die Datenbank hat das Schema {found} eines "
    "neueren Home Assistant, und {release} liest nur bis {known}. {advice}",
)
_add(
    "back.advice_snapshot",
    "`sudo ./cave update --back --state snapshot` goes back with the state from before the update.",
    "`sudo ./cave update --back --state snapshot` geht mit den Daten von vor dem Update zurück.",
)
_add(
    "back.advice_backup",
    "There is no snapshot from before the update; `sudo ./cave restore` puts back a backup.",
    "Es gibt keinen Snapshot von vor dem Update; `sudo ./cave restore` spielt eine Sicherung "
    "zurück.",
)
_add(
    "back.recorder_unknown",
    "Whether its Home Assistant reads the database as it is now could not be found out: {cause}.",
    "Ob ihr Home Assistant die Datenbank lesen kann, ließ sich nicht feststellen: {cause}.",
)
_add(
    "back.recorder_unread",
    "the database cannot be read ({cause}), so Home Assistant may start a new one",
    "Die Datenbank ist nicht lesbar ({cause}), Home Assistant fängt vielleicht eine neue an",
)
_add(
    "back.refused",
    "Not going back to {release}. The check before the switch said: {said} A way back is not "
    "tried again by itself.",
    "Kein Schritt zurück auf {release}. Die Prüfung vor dem Wechsel sagt: {said} Ein Schritt "
    "zurück wird nicht von selbst wiederholt.",
)
_add(
    "back.done",
    "Went back from {before} to {release}. {state} {skipped} skipped until a newer release "
    "appears or `sudo ./cave update --force` is run.",
    "Von {before} auf {release} zurückgegangen. {state} Übersprungen wird jetzt {skipped}, bis "
    "eine neuere Version erscheint oder `sudo ./cave update --force` ausgeführt wird.",
)
_add(
    "back.one_skipped",
    "{releases} is",
    "{releases}",
)
_add(
    "back.more_skipped",
    "{releases} are",
    "{releases}",
)
_add(
    "back.kept",
    "The state was kept; the snapshot {snapshot} holds it as it was before the switch.",
    "Die Daten blieben, wie sie waren; der Snapshot {snapshot} enthält sie von vor dem Wechsel.",
)
_add(
    "back.put_back",
    "The state from before the update to {before} was put back; the snapshot {snapshot} holds the "
    "state of until now.",
    "Der Stand von vor dem Update auf {before} wurde zurückgespielt; der Snapshot {snapshot} "
    "enthält den bis eben.",
)
_add(
    "back.failed_head",
    "Going back to {release} failed: {reason}.",
    "Der Schritt zurück auf {release} ist fehlgeschlagen: {reason}.",
)
_add(
    "back.undone",
    "{head} {before} runs again, with the state it had.",
    "{head} {before} läuft wieder, mit den Daten von vorher.",
)
_add(
    "back.undone_unwell",
    "{head} {before} runs again as it did, not healthy: {problems}. See {operations}, 'The "
    "installed release does not work'.",
    "{head} {before} läuft wieder wie zuvor, nicht in Ordnung: {problems}. Siehe {operations}, "
    "'The installed release does not work'.",
)
_add("reason.went_back", "the owner went back to {release}", "Zurückgegangen auf {release}")
_add(
    "stopped.head",
    "Update to {release} stopped before the switch: {reason}.",
    "Update auf {release} vor dem Wechsel gestoppt: {reason}.",
)
_add(
    "stopped.unchanged",
    "{head} Nothing was changed: the previous release {previous} is running again and "
    "healthy. The next run tries again.",
    "{head} Nichts wurde geändert: Die vorige Version {previous} läuft wieder einwandfrei. "
    "Der nächste Lauf versucht es erneut.",
)
_add(
    "failed.head",
    "Update to {release} failed: {reason}.",
    "Update auf {release} fehlgeschlagen: {reason}.",
)
_add(
    "rollback.no_snapshot",
    "the previous release {previous} is running and healthy; no state was put back, since the "
    "switch had restarted nothing and so changed none",
    "Die vorige Version {previous} läuft einwandfrei; Daten mussten nicht zurückgespielt werden, "
    "weil nichts neu gestartet und damit nichts geändert wurde",
)
_add(
    "rollback.snapshot",
    "the previous release {previous} with the state from before the update (snapshot {snapshot}) "
    "is running and healthy",
    "Die vorige Version {previous} läuft mit dem Stand von vor dem Update (Snapshot {snapshot}) "
    "einwandfrei",
)
_add(
    "rollback.done",
    "{head} Rolled back: {what}. {release} is skipped until a newer release appears or "
    "`sudo ./cave update --force` is run.",
    "{head} Zurückgesetzt: {what}. {release} wird übersprungen, bis eine neuere Version "
    "erscheint oder `sudo ./cave update --force` ausgeführt wird.",
)
_add(
    "rollback.as_before",
    "{head} The release before it, {previous}, was not healthy either and runs again as it did: "
    "{problems}. {release} is not tried again until {previous} is healthy, a newer release appears "
    "or `sudo ./cave update --force` is run. See {operations}, 'The installed release does not "
    "work'.",
    "{head} Die Version davor, {previous}, war auch nicht in Ordnung und läuft wieder wie zuvor: "
    "{problems}. {release} wird erst wieder versucht, wenn {previous} in Ordnung ist, eine neuere "
    "Version erscheint oder `sudo ./cave update --force` ausgeführt wird. Siehe {operations}, "
    "'The installed release does not work'.",
)
_add(
    "rollback.not_put_back",
    "the containers could not be stopped ({cause}), so the snapshot {snapshot} was NOT put back: "
    "something might still be writing the state",
    "Die Container ließen sich nicht anhalten ({cause}), deshalb wurde der Snapshot {snapshot} "
    "NICHT zurückgespielt: Vielleicht schreibt noch etwas in die Daten",
)
_add(
    "rollback.no_snapshot_there",
    "there is no snapshot to put back",
    "Es gibt keinen Snapshot zum Zurückspielen",
)
_add(
    "rollback.empty_snapshot",
    "the snapshot {snapshot} holds none of the state entries, so no state was put back: the "
    "state is partly what {release} left behind",
    "Der Snapshot {snapshot} enthält keine Daten, deshalb wurde nichts zurückgespielt: Die Daten "
    "sind teils so, wie {release} sie hinterlassen hat",
)
_add(
    "rollback.put_back_failed",
    "the snapshot {snapshot} could not be put back ({cause}); the state is partly what {release} "
    "left behind",
    "Der Snapshot {snapshot} ließ sich nicht zurückspielen ({cause}); die Daten sind teils so, "
    "wie {release} sie hinterlassen hat",
)
_add(
    "way_back.left",
    "left in place, because they are not the new release's files: {files}",
    "Nicht entfernt, weil es keine Dateien der neuen Version sind: {files}",
)
_add(
    "way_back.removed",
    "removed, because they are {release}'s own files, byte for byte (Git gives them back with "
    "{release}): {files}",
    "Entfernt, weil es unveränderte Dateien von {release} sind (Git stellt sie mit {release} "
    "wieder her): {files}",
)
_add(
    "way_back.checkout_failed",
    "the previous release {previous} could not be checked out ({cause}); whatever is checked out "
    "was started",
    "Die vorige Version {previous} ließ sich nicht bereitstellen ({cause}); gestartet wurde, was "
    "gerade ausgecheckt ist",
)
_add(
    "start.up_failed",
    "`docker compose up` failed: {cause}",
    "`docker compose up` ist fehlgeschlagen: {cause}",
)
_add("broken.also", " Also: {problems}.", " Außerdem: {problems}.")
_add(
    "broken.nothing_running",
    "{head} NOTHING IS RUNNING: the previous release {previous} could not be started "
    "({problems}).{also} Home Assistant does not control the heating; the thermostats keep their "
    "last setpoint. Act now: see {operations}, 'Nothing is running'.",
    "{head} NICHTS LÄUFT: Die vorige Version {previous} ließ sich nicht starten "
    "({problems}).{also} Home Assistant steuert die Heizung nicht; die Thermostate behalten die "
    "zuletzt eingestellte Temperatur. Handle jetzt: siehe {operations}, 'Nothing is running'.",
)
_add(
    "broken.unhealthy",
    "{head} The previous release {previous} was started and left running, but it is NOT "
    "healthy: {problems}.{also} See {operations}, 'The rollback is not healthy'.",
    "{head} Die vorige Version {previous} wurde gestartet und läuft, aber NICHT einwandfrei: "
    "{problems}.{also} Siehe {operations}, 'The rollback is not healthy'.",
)
_add(
    "broken.not_clean",
    "{head} The previous release {previous} is running and healthy, but the way back was not "
    "clean: {problems}. See {operations}, 'The way back was not clean'.",
    "{head} Die vorige Version {previous} läuft einwandfrei, der Rückweg war aber nicht "
    "sauber: {problems}. Siehe {operations}, 'The way back was not clean'.",
)
_add(
    "broken.asks",
    " What runs stays, and backups go on, until you decide. `sudo ./cave update --back --state "
    "keep` keeps today's state and ends the update. `sudo ./cave update --back --state snapshot` "
    "stops the stack and puts back the state from before ({snapshot}); today's is then kept as a "
    "snapshot.",
    " Was läuft, bleibt, und Sicherungen laufen weiter, bis du entscheidest. `sudo ./cave update "
    "--back --state keep` behält den heutigen Stand und beendet das Update. `sudo ./cave update "
    "--back --state snapshot` stoppt alles und spielt den Stand von davor zurück ({snapshot}); der "
    "heutige bleibt dann als Snapshot erhalten.",
)
_add(
    "way_back.kept",
    "Today's state stays, and the update to {release} is ended. The snapshot {snapshot} is kept "
    "like any other.",
    "Der heutige Stand bleibt, und das Update auf {release} ist beendet. Der Snapshot {snapshot} "
    "bleibt wie jeder andere erhalten.",
)
_add(
    "way_back.refused",
    "The snapshot {snapshot} cannot be put back ({cause}). Nothing was changed.",
    "Der Snapshot {snapshot} lässt sich nicht zurückspielen ({cause}). Es wurde nichts geändert.",
)
_add(
    "way_back.replaced_kept",
    "the state that this replaced is kept as the snapshot {snapshot}",
    "Der dabei ersetzte Stand bleibt als Snapshot {snapshot} erhalten",
)
_add(
    "way_back.impossible",
    "the update had been cut off, and its snapshot {snapshot} cannot be put back ({cause}); the "
    "release passed the health check now",
    "Das Update war unterbrochen, und sein Snapshot {snapshot} lässt sich nicht zurückspielen "
    "({cause}); die Version hat die Prüfung jetzt bestanden",
)
_add(
    "reason.owner",
    "you asked for the state from before",
    "Du wolltest den Stand von davor",
)
_add(
    "broken.retry",
    " The way back is tried again at the next start of the server, after the next update run, "
    "or now with `sudo ./cave update --recover`; until then no backup is made.",
    " Der Rückweg wird beim nächsten Serverstart, nach dem nächsten Update-Lauf oder sofort "
    "mit `sudo ./cave update --recover` erneut versucht; bis dahin gibt es keine Sicherung.",
)
_add(
    "broken.retry_start",
    " The state and the release are back; what is left is to start {services}. Every nightly "
    "update tries that again and leaves the rest running, and so does `sudo ./cave update` now. "
    "Backups go on.",
    " Der Stand und die Version sind zurück, es fehlt nur der Start von {services}. Jedes "
    "nächtliche Update versucht ihn erneut und lässt den Rest laufen, `sudo ./cave update` auch "
    "sofort. Sicherungen laufen weiter.",
)

# -------------------------------------------------- a start that a restore still owed (update)
_add(
    "owed.head.restore",
    "The restore of {archive} had put the state in place but was cut off before it started "
    "the stack.",
    "Die Wiederherstellung von {archive} hatte die Daten eingespielt, brach aber vor dem Start ab.",
)
_add(
    "owed.head.undo",
    "The undo of the restore of {archive} had put the state in place but was cut off before "
    "it started the stack.",
    "Das Rückgängigmachen der Wiederherstellung von {archive} hatte die Daten eingespielt, "
    "brach aber vor dem Start ab.",
)
_add(
    "owed.started",
    "{head} The stack was started and is healthy.",
    "{head} Das System wurde gestartet und läuft einwandfrei.",
)
_add(
    "owed.unhealthy",
    "{head} The stack was started but is {state}.{undo} See {operations}, 'The rollback is "
    "not healthy'.",
    "{head} Das System wurde gestartet, ist aber {state}.{undo} Siehe {operations}, 'The "
    "rollback is not healthy'.",
)
_add(
    "owed.undo_hint",
    " `sudo ./cave restore --undo` puts the state from before the restore back.",
    " `sudo ./cave restore --undo` holt den Stand von vor der Wiederherstellung zurück.",
)
_add(
    "owed.nothing_running",
    "{head} NOTHING IS RUNNING: the stack could not be started ({problems}). The next run "
    "tries again; see {operations}, 'Nothing is running'.",
    "{head} NICHTS LÄUFT: Das System ließ sich nicht starten ({problems}). Der nächste Lauf "
    "versucht es wieder; siehe {operations}, 'Nothing is running'.",
)

# --------------------------------------------------------------------------------------- restore
_add(
    "restore.done",
    "Restored {archive} (taken {created} with {release}) into {data}.",
    "{archive} nach {data} wiederhergestellt (erstellt {created} mit {release}).",
)
_add(
    "restore.abandoned",
    " The interrupted update to {release} was abandoned: {previous} is checked out.",
    " Das unterbrochene Update auf {release} wurde verworfen: Es gilt wieder {previous}.",
)
_add(
    "restore.env_not_kept",
    " No copy of the .env from before was kept ({cause}).",
    " Die bisherige .env wurde nicht aufbewahrt ({cause}).",
)
_add(
    "restore.old_logins",
    " It brought back the passwords and sign-ins of the backup's day: change again what you "
    "changed in Home Assistant or on the server since, enter again what you changed at the "
    "FRITZ!Box, a device or a provider, and end a lost phone's sign-in again "
    "(docs/when-a-secret-leaks.md).",
    " Damit gelten wieder die Passwörter und Anmeldungen vom Tag der Sicherung: Passwörter, "
    "die du seitdem in Home Assistant oder am Server geändert hast, ändere noch einmal. "
    "Passwörter, die du an der FRITZ!Box, an einem Gerät oder bei einem Anbieter geändert hast, "
    "änderst du nicht noch einmal, sondern trägst sie hier wieder ein. Beende die Anmeldung eines "
    "verlorenen Handys erneut (docs/when-a-secret-leaks.md).",
)
_add(
    "restore.data_moved",
    " The state directory changed from {before} to {data}, so the host's files that name it "
    "(cave-update-request.path) now differ from the checkout's: `sudo "
    "/opt/cave/scripts/provision-host.sh` makes them agree.",
    " Das Datenverzeichnis ist von {before} nach {data} gewechselt. Einige Dateien des Servers "
    "nennen noch das alte (cave-update-request.path). Führe `sudo "
    "/opt/cave/scripts/provision-host.sh` aus, um sie anzupassen.",
)
_add(
    "restore.ignored",
    " Variables in the archive's .env that cave does not know were left out: {names}.",
    " Unbekannte Variablen aus der .env des Archivs wurden ausgelassen: {names}.",
)
_add(
    "restore.steering",
    " From the archive's .env, check: {settings}.",
    " Prüfe diese Werte, sie kommen aus der .env des Archivs: {settings}.",
)
_add(
    "restore.url_set",
    " {variable} is now the archive's (set); check it in .env.",
    " {variable} kommt jetzt aus dem Archiv (gesetzt). Prüfe den Wert in .env.",
)
_add(
    "restore.url_empty",
    " {variable} is now the archive's (empty: no alerts); check it in .env.",
    " {variable} kommt jetzt aus dem Archiv und ist leer: Es gibt keine Alarme. Prüfe den Wert "
    "in .env.",
)
_add(
    "restore.silence_set",
    " {variable} is now the archive's (set); check it in .env. The old address gets one last "
    "alarm.",
    " {variable} kommt jetzt aus dem Archiv (gesetzt). Prüfe den Wert in .env. Die alte Adresse "
    "bekommt noch einen letzten Alarm.",
)
_add(
    "restore.silence_empty",
    " {variable} is now the archive's (empty: no silence alarm); check it in .env. The old "
    "address gets one last alarm.",
    " {variable} kommt jetzt aus dem Archiv und ist leer: Es gibt keinen Alarm, wenn der Server "
    "verstummt. Prüfe den Wert in .env. Die alte Adresse bekommt noch einen letzten Alarm.",
)
_add(
    "restore.silence_new",
    " {variable} is now the archive's (set); check it in .env.",
    " {variable} kommt jetzt aus dem Archiv (gesetzt). Prüfe den Wert in .env.",
)
_add(
    "restore.override_stays",
    " The archive holds no {file}: the one an earlier attempt of this restore put in place "
    "stays; `--undo` puts the one from before back.",
    " Das Archiv enthält keine {file}: Die von einem früheren Versuch eingesetzte bleibt; "
    "`--undo` holt die vorherige zurück.",
)
_add(
    "restore.override_left",
    " The archive holds no {file} (it was taken without one, or by an earlier release): the "
    "one here was left as it is.",
    " Das Archiv enthält keine {file} (ohne sie oder mit einer älteren Version erstellt): Die "
    "vorhandene blieb unverändert.",
)
_add("restore.override_link", "a symbolic link to {target}", "symbolischer Link auf {target}")
_add("restore.override_file", "a file", "Datei")
_add(
    "restore.override_from",
    " {file} is the archive's ({what})",
    " {file} stammt aus dem Archiv ({what})",
)
_add(
    "restore.override_kept",
    "; the one from before is kept as {name}",
    "; die vorherige liegt als {name} bereit",
)
_add(
    "restore.override_check",
    ": check that the devices it names are those of this server.",
    ". Prüfe, ob die Geräte darin zu diesem Server passen.",
)
_add(
    "restore.rejected",
    " This release's validator REJECTS {names} (the messages above): until {edited} is fixed and "
    "`sudo -u cave ./cave apply` run, what it describes does not run. Or restore another "
    "archive, for example one taken with this release.",
    " Diese Version nimmt {names} NICHT an (Einzelheiten im Terminal und im Journal). Korrigiere "
    "{edited} und führe `sudo -u cave ./cave apply` aus; bis dahin läuft nicht, was darin steht. "
    "Oder stelle ein anderes Archiv wieder her, zum Beispiel eines von dieser Version.",
)
_add("restore.applied_name", "the applied {name}", "die angewendete Datei {name}")
_add(
    "restore.validated",
    " The applied copies pass this release's validators.",
    " Die angewendeten Dateien bestehen die Prüfung dieser Version.",
)
_add("restore.unchecked_entry", "{name} ({why})", "{name} ({why})")
_add(
    "restore.unchecked",
    " Not checked, because the validator could not run: {files}.",
    " Nicht geprüft, weil die Prüfung nicht laufen konnte: {files}.",
)
_add(
    "restore.kept_undoable",
    " The state before the restore is kept in {aside}, from where `--undo` puts it back: keep it "
    "until the stack is healthy and the next `cave update` has forgotten the restore.",
    " Der vorherige Stand liegt in {aside}; `--undo` holt ihn zurück. Lösche ihn erst, wenn "
    "alles läuft und danach ein `cave update` gelaufen ist.",
)
_add(
    "restore.kept",
    " The state before the restore is kept in {aside}; remove it when all is well.",
    " Der vorherige Stand liegt in {aside}. Du kannst ihn löschen, wenn alles läuft.",
)
_add(
    "restore.not_started",
    "{done}{kept} Not started (--no-start): run `sudo -u cave ./cave up` when ready.",
    "{done}{kept} Nicht gestartet (--no-start): Führe `sudo -u cave ./cave up` aus, wenn du so "
    "weit bist.",
)
_add(
    "restore.start_failed",
    "{done} But the stack could not be started: {cause}. The next `cave update` (at boot, or "
    "`sudo ./cave update --recover`) tries again.",
    "{done} Das System ließ sich aber nicht starten: {cause}. Das nächste `cave update` (beim "
    "Serverstart oder `sudo ./cave update --recover`) versucht es wieder.",
)
_add(
    "restore.stack_is", "{done}{kept} The stack is {state}.", "{done}{kept} Das System ist {state}."
)
_add(
    "restore.undo_hint",
    " `sudo ./cave restore --undo` puts the state from before the restore back; once the stack "
    "is healthy, the next `cave update` forgets the restore.",
    " `sudo ./cave restore --undo` holt den Stand von vor der Wiederherstellung zurück; sobald "
    "alles läuft und das nächste `cave update` gelaufen ist, geht das nicht mehr.",
)
_add(
    "unpack.head",
    "The restore failed while unpacking: {cause}. Nothing was restored.",
    "Die Wiederherstellung ist beim Entpacken fehlgeschlagen: {cause}. Nichts wurde "
    "wiederhergestellt.",
)
_add(
    "unpack.update_pending",
    "{head} The update to {release} is still interrupted; with --no-start its way back, which "
    "starts the stack, was not run. `sudo ./cave update --recover` finishes it; the next start "
    "of the server does too.",
    "{head} Das Update auf {release} ist noch unterbrochen; wegen --no-start wurde der "
    "Rückweg, der das System startet, nicht ausgeführt. `sudo ./cave update --recover` holt "
    "das nach, ebenso der nächste Serverstart.",
)
_add(
    "unpack.update_finished",
    "{head} The interrupted update to {release} was finished instead (exit status {status}, "
    "see its own message).",
    "{head} Stattdessen wurde das unterbrochene Update auf {release} abgeschlossen "
    "(Exit-Status {status}, siehe dessen Meldung).",
)
_add(
    "unpack.waiting",
    " It holds the complete state of the restore before this one, which had not been started yet.",
    " Es liegt der vollständige Stand der vorigen, noch nicht gestarteten Wiederherstellung vor.",
)
_add(
    "unpack.no_start",
    "{head} The stack was not started again (--no-start).{waiting} `sudo -u cave ./cave up` "
    "starts it.",
    "{head} Das System wurde nicht neu gestartet (--no-start).{waiting} "
    "`sudo -u cave ./cave up` startet es.",
)
_add(
    "unpack.stays_stopped",
    "{head} The stack was not started: it had been stopped on purpose before the restore{why}, "
    "and stays so. `sudo -u cave ./cave up` starts it.",
    "{head} Das System wurde nicht gestartet: Es war schon vorher absichtlich angehalten{why} "
    "und bleibt so. `sudo -u cave ./cave up` startet es.",
)
_add(
    "unpack.restarted",
    "{head} The stack was started again unchanged.",
    "{head} Das System wurde unverändert wieder gestartet.",
)
_add(
    "unpack.not_restarted",
    "{head} The stack could NOT be started again: {cause}",
    "{head} Das System ließ sich NICHT wieder starten: {cause}",
)
_add(
    "unpack.earlier_started",
    "{head} The stack was started on the state of the restore before this one, which had not "
    "been started yet. The stack is {state}.",
    "{head} Das System wurde mit dem Stand der vorigen, noch nicht gestarteten "
    "Wiederherstellung gestartet. Es ist {state}.",
)
_add(
    "unpack.undo_hint",
    " `sudo ./cave restore --undo` puts the state from before that restore back.",
    " `sudo ./cave restore --undo` holt den Stand von vor jener Wiederherstellung zurück.",
)
_add(
    "unpack.retry",
    "{message}. The next `cave update` (at boot, or `sudo ./cave update --recover`) tries again.",
    "{message}. Das nächste `cave update` (beim Serverstart oder "
    "`sudo ./cave update --recover`) versucht es wieder.",
)
_add(
    "repeat.failed",
    "The restore failed while unpacking: {cause}. The state is still half restored from the "
    "earlier attempt, so the stack was NOT started and update and backup still wait. Free space "
    "if that was the cause ({free_space}) and run it again, restore another archive, or put the "
    "state from before back with `sudo ./cave restore --undo`. {keep} See {operations}, 'A "
    "restore that cannot finish'.",
    "Die Wiederherstellung ist beim Entpacken fehlgeschlagen: {cause}. Der Stand ist vom "
    "früheren Versuch noch halb wiederhergestellt, deshalb wurde das System NICHT gestartet; "
    "Update und Sicherung warten. Falls der Platz nicht reichte, schaffe welchen ({free_space}) "
    "und starte die Wiederherstellung noch einmal, stelle ein anderes Archiv wieder her oder "
    "hole mit `sudo ./cave restore --undo` den vorherigen Stand zurück. {keep} Siehe "
    "{operations}, 'A restore that cannot finish'.",
)
_add(
    "repeat.free_space",
    "old archives in CAVE_BACKUP_DIR, but not the one being restored nor the one you would fall "
    "back to; unused images with `sudo docker image prune`, without -a, which with the stack "
    "stopped would also remove its own images, which `up` would then have to download again",
    "alte Archive in CAVE_BACKUP_DIR, aber nicht das, das du gerade wiederherstellst, und nicht "
    "das, auf das du sonst zurückgreifen würdest; unbenutzte Images mit `sudo docker image "
    "prune`, ohne -a, das bei angehaltenem System auch dessen Images löschen würde, die `up` "
    "dann neu laden müsste",
)
_add(
    "repeat.keep",
    "Do not delete {directory}: it holds the only copy of the state from before, which `--undo` "
    "needs.",
    "Lösche {directory} nicht: Dort liegt die einzige Kopie des vorherigen Stands, `--undo` "
    "braucht sie.",
)
_add(
    "undo.started_unhealthy",
    "The restore of {archive} had put the state in place and started the stack, which was not "
    "healthy at its end; it was undone: {data} holds the state from before.",
    "Die Wiederherstellung von {archive} hatte die Daten eingespielt und das System "
    "gestartet, das am Ende nicht einwandfrei lief; sie wurde rückgängig gemacht: In {data} "
    "liegt wieder der vorherige Stand.",
)
_add(
    "undo.not_started",
    "The restore of {archive} had put the state in place but did not start the stack; it was "
    "undone: {data} holds the state from before.",
    "Die Wiederherstellung von {archive} hatte die Daten eingespielt, das System aber nicht "
    "gestartet; sie wurde rückgängig gemacht: In {data} liegt wieder der vorherige Stand.",
)
_add(
    "undo.half_way",
    "The restore that stopped half-way was undone: {data} holds the state from before.",
    "Die abgebrochene Wiederherstellung wurde rückgängig gemacht: In {data} liegt wieder der "
    "vorherige Stand.",
)
_add(
    "undo.superseded",
    "{message} The restore had superseded the interrupted update to {release}; that update "
    "was put back in flight and its way back finished (exit status {status}, see its own "
    "message).",
    "{message} Die Wiederherstellung hatte das unterbrochene Update auf {release} ersetzt; "
    "es wurde wieder aufgenommen und sein Rückweg abgeschlossen (Exit-Status {status}, siehe "
    "dessen Meldung).",
)


# ----------------------------------------- words, notes and the causes cave itself says
_add(
    "stopped.why",
    " ({note})",
    " ({note})",
)
_add(
    "an_archive",
    "an archive",
    "einem Archiv",
)
_add(
    "health.docker_unasked",
    "Docker could not be asked",
    "Docker ließ sich nicht befragen",
)
_add(
    "reason.stopped_run",
    "the update was interrupted ({cause})",
    "Das Update wurde abgebrochen",
)
_add(
    "stopped.down",
    "`./cave down` stopped it",
    "mit `./cave down`",
)
_add(
    "stopped.init",
    "`./cave init` created the state, and it has not been started yet",
    "seit `./cave init` noch nie gestartet",
)
_add(
    "stopped.restore",
    "the restore of {archive} finished with --no-start",
    "die Wiederherstellung von {archive} endete mit --no-start",
)
_add(
    "stopped.undo",
    "the undo of the restore of {archive} finished with --no-start",
    "das Rückgängigmachen der Wiederherstellung von {archive} endete mit --no-start",
)
_add(
    "stopped.unpack",
    "the restore of {archive} failed while unpacking, run with --no-start",
    "die Wiederherstellung von {archive} mit --no-start ist beim Entpacken fehlgeschlagen",
)
_add(
    "phase.before-switch",
    "before-switch",
    "vor dem Wechsel",
)
_add(
    "phase.switching",
    "switching",
    "während des Wechsels",
)
_add(
    "phase.rolling-back",
    "rolling-back",
    "beim Zurücksetzen",
)
_add(
    "docker.unhealthy",
    "unhealthy",
    "meldet einen Fehler",
)
_add(
    "docker.starting",
    "starting",
    "startet noch",
)
_add(
    "docker.exited",
    "exited",
    "ist beendet",
)
_add(
    "docker.restarting",
    "restarting",
    "startet ständig neu",
)
_add(
    "docker.paused",
    "paused",
    "ist pausiert",
)
_add(
    "docker.created",
    "created",
    "ist angelegt, aber nicht gestartet",
)
_add(
    "docker.dead",
    "dead",
    "ist abgestürzt",
)
_add(
    "docker.removing",
    "removing",
    "wird entfernt",
)
_add(
    "what.validator",
    "validator",
    "der Heizungsdatei",
)
_add(
    "what.check_config",
    "check_config",
    "der Home-Assistant-Konfiguration",
)
_add(
    "what.costs validator",
    "costs validator",
    "der Kostendatei",
)
_add(
    "what.garage validator",
    "garage validator",
    "der Garagendatei",
)
_add(
    "what.cooling validator",
    "cooling validator",
    "der Kühlungsdatei",
)
_add(
    "what.lamps validator",
    "lamps validator",
    "der Lampendatei",
)
_add(
    "what.laundry validator",
    "laundry validator",
    "der Wäschedatei",
)
_add(
    "what.parcels validator",
    "parcels validator",
    "der Paketdatei",
)
_add(
    "what.tv validator",
    "tv validator",
    "der Fernseherdatei",
)
_add(
    "what.cameras validator",
    "cameras validator",
    "der Kameradatei",
)
_add(
    "what.bins validator",
    "bins validator",
    "der Mülltonnendatei",
)
_add(
    "what.batteries validator",
    "batteries validator",
    "der Batteriedatei",
)
_add(
    "what.dwd validator",
    "dwd validator",
    "der Wetterwarnungsdatei",
)
_add(
    "what.household validator",
    "household validator",
    "der Haushaltsdatei",
)
_add(
    "what.plan validator",
    "plan validator",
    "der Grundrissdatei",
)
_add(
    "backup.keep_invalid",
    "CAVE_BACKUP_KEEP={value} in .env must be a whole number of at least 1",
    "CAVE_BACKUP_KEEP={value} in .env muss eine ganze Zahl ab 1 sein",
)
_add(
    "backup.weeks_invalid",
    "CAVE_BACKUP_KEEP_WEEKS={value} in .env must be a whole number of at least 0",
    "CAVE_BACKUP_KEEP_WEEKS={value} in .env muss eine ganze Zahl ab 0 sein",
)
_add(
    "backup.months_invalid",
    "CAVE_BACKUP_KEEP_MONTHS={value} in .env must be a whole number of at least 0",
    "CAVE_BACKUP_KEEP_MONTHS={value} in .env muss eine ganze Zahl ab 0 sein",
)
_add(
    "backup.env_irregular",
    "{cause}. .env is read as a regular file, as {override} is: put the file itself in its "
    "place, then run `sudo ./cave backup`",
    "Die .env ist keine normale Datei. Lege die Datei selbst an ihre Stelle und starte dann "
    "`sudo ./cave backup`",
)
_add(
    "error.ha_status",
    "Home Assistant answered {status}: {message}",
    "Home Assistant antwortete mit {status}: {message}",
)
_add(
    "error.ha_unreachable",
    "cannot reach Home Assistant at {url}: {cause}",
    "Home Assistant ist unter {url} nicht erreichbar: {cause}",
)
_add(
    "error.ha_not_json",
    "not JSON: {start}",
    "kein JSON: {start}",
)
_add(
    "error.ha_shape",
    "{path} answered in an unexpected shape",
    "{path} hat in unerwarteter Form geantwortet",
)
_add(
    "error.token_unreadable",
    "cannot read the script token {path}: {cause}. It must be readable by the user that runs "
    "./cave.",
    "Das Skript-Token {path} lässt sich nicht lesen: {cause}. Der Benutzer, der ./cave ausführt, "
    "muss es lesen können.",
)
_add(
    "error.token_read",
    "cannot read the script token {path}: {cause}",
    "Das Skript-Token {path} lässt sich nicht lesen: {cause}",
)
_add(
    "error.token_form",
    "the script token {path} is not a single line of printable characters. Remove it and run "
    "`./cave bootstrap` again to create a new one.",
    "Das Skript-Token {path} ist keine einzelne Zeile aus druckbaren Zeichen. Lösche es und "
    "führe `./cave bootstrap` noch einmal aus, um ein neues anzulegen.",
)
_add(
    "error.linked_directory",
    "{path} is a symbolic link or not a directory; a link is not followed",
    "{path} ist ein symbolischer Link oder kein Verzeichnis; einem Link wird nicht gefolgt",
)
_add(
    "error.linked_file",
    "{path} is not a regular file: it is a symbolic link, which is not followed",
    "{path} ist keine normale Datei, sondern ein symbolischer Link, dem nicht gefolgt wird",
)
_add(
    "error.not_regular",
    "{path} is not a regular file",
    "{path} ist keine normale Datei",
)
_add(
    "error.not_replaced",
    "{path} is not a regular file: not replaced",
    "{path} ist keine normale Datei und wurde nicht ersetzt",
)
_add(
    "error.not_own",
    "{path} {problem}; cave uses it only as a directory of its own, not writable by its group or "
    "others. Put it right (or remove it, if nothing in it is needed) and run the command again. "
    "Nothing was changed.",
    "{path} {problem}. cave nutzt es nur als eigenes Verzeichnis, in das weder Gruppe noch "
    "andere schreiben können. Bring es in Ordnung (oder lösche es, wenn nichts darin gebraucht "
    "wird) und starte den Befehl noch einmal. Nichts wurde geändert.",
)
_add(
    "error.is_link",
    "{path} is a symbolic link; cave uses only the directory itself. Replace the link by the "
    "directory it points to and run the command again. Nothing was changed.",
    "{path} ist ein symbolischer Link; cave nutzt nur das Verzeichnis selbst. Ersetze den Link "
    "durch das Verzeichnis, auf das er zeigt, und starte den Befehl noch einmal. Nichts wurde "
    "geändert.",
)
_add(
    "directory.link",
    "is a symbolic link",
    "ist ein symbolischer Link",
)
_add(
    "directory.not_directory",
    "is not a directory",
    "ist kein Verzeichnis",
)
_add(
    "directory.owner",
    "belongs to uid {uid}, not to uid {expected}, who runs this command",
    "gehört uid {uid}, nicht uid {expected}, die diesen Befehl ausführt",
)
_add(
    "directory.writable",
    "can be written by its group or others (mode {mode})",
    "ist für Gruppe oder andere beschreibbar (Modus {mode})",
)
_add(
    "error.not_confined",
    "the databases can only be copied by a process without root and without the network, and that "
    "one could not be started: {cause}",
    "Die Datenbanken kopiert nur ein Prozess ohne Root-Rechte und ohne Netz, und der ließ sich "
    "nicht starten: {cause}",
)
_add(
    "error.git_failed",
    "`git {command}` failed: {cause}",
    "`git {command}` ist fehlgeschlagen: {cause}",
)
_add(
    "error.git_empty",
    "`git {command}` printed nothing",
    "`git {command}` hat nichts ausgegeben",
)
_add(
    "error.no_compose",
    "{release} has no compose.yaml",
    "{release} hat keine compose.yaml",
)
_add(
    "error.checkout",
    "{release} could not be checked out: {cause}",
    "{release} ließ sich nicht bereitstellen: {cause}",
)
_add(
    "error.no_state",
    "none of the state entries {entries} exists in {data}",
    "Von den Datenordnern {entries} gibt es in {data} keinen",
)
_add(
    "error.none",
    "(none)",
    "(keine)",
)
_add(
    "error.no_snapshot",
    "there is no snapshot {name} in {directory}",
    "Es gibt keinen Snapshot {name} in {directory}",
)
_add(
    "error.record_unread",
    "{path} could not be read ({why})",
    "{path} ließ sich nicht lesen ({why})",
)
_add(
    "record.not_object",
    "it is not one JSON object",
    "kein einzelnes JSON-Objekt",
)
_add(
    "record.not_list",
    "{place} is not a list of state entries",
    "{place} ist keine Liste von Datenordnern",
)
_add(
    "record.not_entry",
    "{place} is not the name of a state entry",
    "{place} ist nicht der Name eines Datenordners",
)
_add(
    "archive.refused",
    "refusing archive member {member}: {why}",
    "Eintrag {member} im Archiv abgelehnt: {why}",
)
_add(
    "archive.leaves",
    "the path leaves the target directory",
    "der Pfad führt aus dem Zielverzeichnis hinaus",
)
_add(
    "archive.not_below",
    "not below {prefix}/",
    "liegt nicht unter {prefix}/",
)
_add(
    "archive.kind",
    "only directories, files and symbolic links are allowed",
    "nur Verzeichnisse, Dateien und symbolische Links sind erlaubt",
)
_add(
    "archive.bad_link",
    "the link to {target} is absolute or contains '..'; backups have none",
    "der Link auf {target} ist absolut oder enthält '..'; Sicherungen haben keine solchen",
)
_add(
    "archive.twice",
    "the path occurs twice",
    "der Pfad kommt doppelt vor",
)
_add(
    "archive.below_link",
    "it lies below the symbolic link {parent}",
    "er liegt unter dem symbolischen Link {parent}",
)
_add(
    "archive.resolves_outside",
    "its directory resolves outside the target",
    "sein Verzeichnis führt aus dem Ziel hinaus",
)
_add(
    "archive.link_in_way",
    "a symbolic link is in the way",
    "ein symbolischer Link ist im Weg",
)
_add(
    "archive.no_content",
    "no content",
    "kein Inhalt",
)
_add(
    "archive.outside",
    "it resolves outside, to {target}",
    "er führt hinaus, nach {target}",
)
_add(
    "archive.reserved",
    "it points into {place}, or at a directory that contains it, which is reserved",
    "er zeigt in {place} oder auf ein Verzeichnis, das es enthält; das ist reserviert",
)
_add(
    "archive.override_kind",
    "it must be a file or a symbolic link",
    "es muss eine Datei oder ein symbolischer Link sein",
)
_add(
    "archive.release_ahead",
    "the archive was taken with {taken}, which the checkout does not have, and which is dated more "
    "than a day ahead of this server's clock, {today}: an older release may not read newer state. "
    "If the clock is wrong, set it right (`timedatectl`) and run the restore again. If the date in "
    "the release's name is the mistake, pass --force. Nothing was changed.",
    "Das Archiv wurde mit {taken} erstellt. Diese Version ist hier nicht installiert, und nach "
    "der Uhr dieses Servers ({today}) liegt ihr Datum mehr als einen Tag in der Zukunft. Eine "
    "ältere Version kann neuere Daten vielleicht nicht lesen. Wenn die Uhr falsch geht, stelle sie "
    "richtig "
    "(`timedatectl`) und starte die Wiederherstellung noch einmal. Wenn das Datum im Namen der "
    "Version falsch ist, nimm --force. Nichts wurde geändert.",
)
_add(
    "archive.release_ahead_here",
    "The archive was taken with {taken}, which is dated more than a day ahead of this server's "
    "clock, {today}. The checkout has that release, so the restore goes on. If the clock is wrong, "
    "set it right (`timedatectl`).",
    "Das Archiv wurde mit der Version {taken} erstellt. Nach der Uhr dieses Servers ({today}) "
    "liegt ihr Datum mehr als einen Tag in der Zukunft. Diese Version ist hier vorhanden, also "
    "geht die Wiederherstellung weiter. Wenn die Uhr falsch geht, stelle sie richtig "
    "(`timedatectl`).",
)
_add("archive.cave_directory", ".cave must be a directory", ".cave muss ein Verzeichnis sein")
_add(
    "archive.own_records",
    "the commands' own records and lock are never backed up",
    "die eigenen Aufzeichnungen und die Sperre der Befehle werden nie gesichert",
)


_add(
    "archive.member_empty",
    "{member} in the archive has no content",
    "{member} im Archiv hat keinen Inhalt",
)
_add(
    "error.leftover",
    "{folder} is left from an earlier configuration check and cannot be removed ({cause})",
    "{folder} stammt von einer früheren Konfigurationsprüfung und lässt sich nicht entfernen "
    "({cause})",
)


_add(
    "error.added_unlisted",
    "the files {release} added could not be listed: {cause}",
    "die Dateien, die {release} hinzugefügt hat, ließen sich nicht auflisten: {cause}",
)


# --------------------------------------------------------------------------------------- offsite
_add(
    "offsite.test_failed",
    "The test of the backup outside the home failed: {reason}.",
    "Der Test der Sicherung außer Haus ist fehlgeschlagen: {reason}.",
)
_add(
    "offsite.test_passes",
    "The test of the backup outside the home passes again.",
    "Der Test der Sicherung außer Haus ist wieder erfolgreich.",
)
_add(
    "offsite.upload_works",
    "The backup was uploaded to the storage outside the home again.",
    "Die Sicherung wurde wieder zum Speicher außer Haus hochgeladen.",
)
_add(
    "offsite.upload_waits",
    "A backup has waited for three nights without a confirmed upload to the storage outside the "
    "home.",
    "Eine Sicherung wartet seit drei Nächten auf einen bestätigten Upload zum Speicher außer Haus.",
)
_add(
    "offsite.time_differs",
    "A backup that goes outside the home was not made at the time its name says. Fetching it "
    "needs --any-time (docs/offsite.md).",
    "Eine Sicherung, die außer Haus geht, entstand nicht zu der Zeit, die ihr Name nennt. Zum "
    "Holen braucht es `--any-time` (docs/offsite.md).",
)
_add(
    "offsite.record_unwritten",
    "The backup outside the home cannot write its record (a full disk?).",
    "Die Sicherung außer Haus kann ihr Protokoll nicht schreiben (Platte voll?).",
)
_add(
    "offsite.reason.changed",
    "the file at the provider is not the one that was uploaded (changed or cut)",
    "die Datei beim Anbieter ist nicht die hochgeladene (verändert oder abgeschnitten)",
)
_add(
    "offsite.reason.foreign",
    "the newest file at the provider is not one this server uploaded",
    "die neueste Datei beim Anbieter hat nicht dieser Server hochgeladen",
)
_add(
    "offsite.reason.missing",
    "the newest uploaded file is no longer at the provider",
    "die zuletzt hochgeladene Datei liegt nicht mehr beim Anbieter",
)
_add(
    "offsite.reason.no_download",
    "the file could not be downloaded",
    "die Datei ließ sich nicht herunterladen",
)
_add(
    "offsite.reason.no_space",
    "too little free space for the test",
    "zu wenig freier Platz für den Test",
)
_add(
    "offsite.reason.no_age",
    "the file could not be decrypted: age did not run to its end",
    "die Datei ließ sich nicht entschlüsseln: age lief nicht bis zum Ende",
)
_add(
    "offsite.reason.undecryptable",
    "no key on this server opens the file, or it is damaged",
    "kein Schlüssel auf diesem Server öffnet die Datei, oder sie ist beschädigt",
)
_add(
    "offsite.reason.not_a_backup",
    "what is in the file is not a backup that cave restore accepts",
    "der Inhalt der Datei ist keine Sicherung, die `cave restore` annimmt",
)
_add(
    "offsite.reason.stale",
    "the backup in the file was not made at the time the file's name says (another backup put "
    "under this name?)",
    "die Sicherung in der Datei entstand nicht zu der Zeit, die der Dateiname nennt (liegt eine "
    "andere Sicherung unter diesem Namen?)",
)
_add(
    "offsite.reason.no_ha_database",
    "Home Assistant's database is not in the backup as a readable copy",
    "die Datenbank von Home Assistant liegt nicht als lesbare Kopie in der Sicherung",
)
_add(
    "offsite.reason.bad_database",
    "a database in the backup fails SQLite's integrity check",
    "eine Datenbank in der Sicherung besteht die Integritätsprüfung von SQLite nicht",
)
_add(
    "offsite.reason.rejected",
    "this release's validators do not accept the home's files in the backup",
    "die Prüfungen dieser Version nehmen die Dateien der Wohnung in der Sicherung nicht an",
)
_add("offsite.reason.not_checked", "a validator could not run", "eine Prüfung konnte nicht laufen")
_add(
    "offsite.reason.not_unpacked",
    "the backup could not be unpacked (a full disk?)",
    "die Sicherung ließ sich nicht entpacken (Platte voll?)",
)


UNKNOWN = frozenset({""})
"""The keys of a message, or a part of one, that was not made of this table alone."""


Quote = Callable[[str, bool], str]
"""How a message shows a plain string in it; ``True`` for one between backticks."""


def as_it_is(text: str, code: bool = False) -> str:
    """The terminal, the journal and every record."""
    return text


class Text(str):
    """A message: the string is its English text, ``render`` writes it in any language, with
    every plain string in it as ``quote`` shows it.

    ``keys`` are the keys it is made of, those of its values and parts included (``msg``,
    ``join``); ``UNKNOWN`` stands for anything else, so that ``notify`` never takes a message for
    one it does not know all of.

    Copying or storing it gives a plain string."""

    _write: Callable[[str, Quote], str]
    keys: frozenset[str]

    def __new__(cls, write: Callable[[str, Quote], str], keys: frozenset[str] = UNKNOWN) -> Text:
        self = super().__new__(cls, write(ENGLISH, as_it_is))
        self._write = write
        self.keys = keys
        return self

    def render(self, language: str, quote: Quote = as_it_is) -> str:
        return self._write(language, quote)

    def __reduce__(self) -> tuple[type[str], tuple[str]]:
        return str, (str.__str__(self),)


def _plain(value: object) -> str:
    """``str(value)``, or a question mark for a value that cannot say what it is."""
    try:
        return str(value)
    except Exception:
        return "?"


def _written(value: object, language: str, spec: str, quote: Quote, code: bool = False) -> str:
    """A value as ``language`` writes it: a ``Text`` in that language, a number with that
    language's decimal sign, anything else as ``quote`` shows it. Never raises, whatever the
    value is: a message about a failure must not fail itself (``render``)."""
    try:
        if isinstance(value, Text):
            return str(value.render(language, quote))
        written = format(value, spec)
    except Exception:
        return quote(_plain(value), code)
    if language == GERMAN and isinstance(value, float):
        return written.replace(".", ",")
    return written if isinstance(value, int | float) else quote(written, code)


def render(key: str, language: str, values: Mapping[str, object], quote: Quote = as_it_is) -> str:
    """The message ``key`` in ``language``. Never raises: an unknown language, or one the key
    lacks, gives the English text; a value that is missing leaves its place empty; an unknown key
    gives the key and the values."""
    texts = TEXTS.get(key)
    if texts is None:
        return " ".join([key, *(_written(v, language, "", quote) for v in values.values())])
    parts: list[str] = []
    code = False
    for literal, name, spec, _ in Formatter().parse(texts.get(language) or texts[ENGLISH]):
        # A German sentence that ends in a quoted one does not get a second full stop.
        doubled = language == GERMAN and parts and parts[-1].endswith(".") and literal[:1] == "."
        parts.append(literal[1:] if doubled else literal)
        code ^= literal.count("`") % 2 == 1
        if name is not None and name in values:
            parts.append(_written(values[name], language, spec or "", quote, code))
    return "".join(parts)


def word(prefix: str, raw: str) -> Text:
    """A word of Docker's or of ``cave``'s own records: as it is in English, in another language
    that of the key ``<prefix>.<raw>``; a word without a key stays as it is. ``raw`` comes from
    outside and may be of any type."""
    written = _plain(raw)
    key = f"{prefix}.{written}"
    return Text(
        lambda language, quote: (
            quote(written, False)
            if language == ENGLISH or key not in TEXTS
            else render(key, language, {})
        )
    )


def quoted(text: object) -> Text:
    """Output of git, Docker, the system or a validator, or a name: the same in every language."""
    return Text(lambda language, quote: quote(_plain(text), False))


def english_only(text: str) -> Text:
    """``text`` in English, nothing in another language: a note that has no translation."""
    return Text(lambda language, quote: quote(text, False) if language == ENGLISH else "")


def msg(key: str, /, **values: object) -> Text:
    """The message ``key`` with ``values``."""
    keys = frozenset({key}).union(*(v.keys for v in values.values() if isinstance(v, Text)))
    return Text(lambda language, quote: render(key, language, values, quote), keys)


def join(parts: Iterable[str], separator: str = "") -> Text:
    """``separator.join(parts)`` that keeps the translation of the parts that are ``Text``."""
    held = tuple(parts)
    keys: set[str] = set()
    for part in held:
        if isinstance(part, Text):
            keys |= part.keys
        elif any(character.isalnum() for character in _plain(part)):  # not only punctuation
            keys |= UNKNOWN
    return Text(
        lambda language, quote: separator.join(
            _written(part, language, "", quote) for part in held
        ),
        frozenset(keys),
    )


def when(value: object) -> Text:
    """A time as ``cave`` records it (ISO 8601, or ``YYYY-MM-DD HH:MM UTC``): as it is in
    English, as ``22.12.2026, 14:03 UTC`` in German; anything else as it is."""
    raw = _plain(value)

    def write(language: str, quote: Quote) -> str:
        if language != GERMAN:
            return quote(raw, False)
        try:
            moment = datetime.datetime.fromisoformat(raw.removesuffix(" UTC"))
        except ValueError:
            return quote(raw, False)
        if moment.tzinfo is not None:
            moment = moment.astimezone(datetime.UTC)
        return f"{moment:%d.%m.%Y, %H:%M} UTC"

    return Text(write)
