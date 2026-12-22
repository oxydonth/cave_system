"""Every message ``cave`` sends through Home Assistant, in each language (work package 73).

``TEXTS`` maps a message's key to one template per language (``en``, ``de``), with named
placeholders, as the integrations' tables do; it is the table that the page of all messages is
made from. ``render`` writes one key in one language.
``msg``, ``join`` and ``when`` make a ``Text``: a string that reads as the English message
everywhere (the terminal, the journal, the record of the last update and check, ``cave status``)
and can still be written in the other language when it is sent (``notify``). A value may itself be
a ``Text``; a plain string (a name, a path, the text of an exception, the last lines of a command)
is quoted as it is.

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

# ---------------------------------------------------------------------------------------- shared
_add("no_message", "no message", "keine Meldung")
_add("checkout", "checkout", "Arbeitskopie")
_add("healthy", "healthy", "in Ordnung")
_add("unhealthy", "not healthy: {problems}", "nicht in Ordnung: {problems}")
_add(
    "lock.busy",
    "{holder} is running; try again when it has finished",
    "Gerade läuft {holder}; danach erneut versuchen",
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
    "Denselben Befehl `sudo ./cave restore` erneut ausführen, ein anderes Archiv "
    "wiederherstellen oder mit `sudo ./cave restore --undo` den vorherigen Stand zurückholen "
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
_add("health.state", "{service}: {state}", "{service}: {state}")
_add("health.not_running", "{service}: not running", "{service}: läuft nicht")
_add("health.check", "{service}: health check {health}", "{service}: Zustandsprüfung {health}")
_add("health.api", "Home Assistant API: {cause}", "Home-Assistant-API: {cause}")
_add(
    "health.starting",
    "Home Assistant is {state}, not RUNNING",
    "Home Assistant ist im Zustand {state}, nicht RUNNING",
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
    "Home Assistant's config entry of {domain} is {states}, not {loaded}",
    "Der Eintrag von {domain} in Home Assistant steht auf {states}, nicht auf {loaded}",
)
_add(
    "health.copy_missing",
    "{domain} has no applied file {name}, so {consequence}: run `sudo -u cave ./cave apply`, "
    "or restore the file from a backup",
    "{domain} fehlt die angewendete Datei {name}, deshalb {consequence}: "
    "`sudo -u cave ./cave apply` ausführen oder die Datei aus einer Sicherung holen",
)
_add("health.no_room", "the heating runs no room", "wird kein Raum geheizt")
_add(
    "health.copy_refused",
    "{domain} refused its applied file {name}: Home Assistant's repair notice of it says why",
    "{domain} lehnt die angewendete Datei {name} ab; den Grund nennt der Reparaturhinweis in "
    "Home Assistant",
)

# -------------------------------------------------------------------------- broker login, button
_add(
    "logins.wrong_user",
    "CAVE_MQTT_USER is {user}, but the broker's access control list (mosquitto/acl) gives "
    "Home Assistant's topics to the login {home} alone, so Home Assistant would get none. Set "
    "CAVE_MQTT_USER={home} in .env, run `sudo ./cave update` (it writes the broker's password "
    "file), `./cave up` and `./cave bootstrap`, which gives Home Assistant's MQTT entry the "
    "login of .env.",
    "CAVE_MQTT_USER ist {user}, die Zugriffsliste des Brokers (mosquitto/acl) gibt die Themen "
    "von Home Assistant aber nur dem Login {home}. Home Assistant würde nichts empfangen. In "
    ".env CAVE_MQTT_USER={home} setzen, dann `sudo ./cave update` (schreibt die Passwortdatei "
    "des Brokers), `./cave up` und `./cave bootstrap` ausführen (das trägt den Login aus .env "
    "beim MQTT-Eintrag von Home Assistant ein).",
)
_add("button.problem.missing", "{units} missing", "{units} fehlt")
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
    "until then Home Assistant refuses Install and the check for updates, and the nightly "
    "update and `sudo ./cave update` work as before.",
    "Der Installieren-Knopf in Home Assistant ist nicht eingerichtet: {problem}. `{command}` "
    "richtet ihn ein. Bis dahin lehnt Home Assistant Installieren und die Update-Suche ab; das "
    "nächtliche Update und `sudo ./cave update` laufen wie bisher.",
)

# ---------------------------------------------------------------------------------------- backup
_add(
    "backup.update_interrupted",
    "No backup was made: the update to {release} was interrupted ({phase}) and the state may "
    "be incomplete. `sudo ./cave update --recover` finishes it; the next backup then runs as "
    "usual.",
    "Keine Sicherung: Das Update auf {release} wurde unterbrochen ({phase}), der Stand ist "
    "vielleicht unvollständig. `sudo ./cave update --recover` schließt es ab; danach läuft die "
    "nächste Sicherung wie gewohnt.",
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
    "; {removed} older archive(s) removed, {keep} kept",
    "; ältere Archive gelöscht: {removed}, behalten: {keep}",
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
    "The heating dashboard was not regenerated with {label} ({reason}). Home Assistant shows "
    "the dashboard file as it was, which may lack what {label} changes in it; the heating is "
    "not affected. `{apply}` on the server regenerates it; otherwise the next run of "
    "`cave update` tries again.",
    "Das Heizungs-Dashboard wurde nicht mit {label} neu erzeugt ({reason}). Home Assistant "
    "zeigt es wie bisher, eventuell ohne die Neuerungen von {label}; die Heizung ist nicht "
    "betroffen. `{apply}` auf dem Server erzeugt es neu, sonst versucht es der nächste Lauf "
    "von `cave update` wieder.",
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
    "Nicht aktualisiert: {minutes:.0f} Minuten lang lief {holder}, deshalb wurde {release} "
    "nicht installiert. Nichts wurde geändert; bitte erneut auf Installieren tippen.",
)
_add("update.note", " Note: {notes}.", " Hinweis: {notes}.")
_add(
    "update.record_unwritten",
    " (The update record could not be written; `cave status` may be out of date.)",
    " (Das Update-Protokoll konnte nicht geschrieben werden; `cave status` ist vielleicht "
    "veraltet.)",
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
    "Not updated: Home Assistant asked for {target}, but it is not a release on main newer "
    "than the installed {installed}. Nothing was changed.",
    "Nicht aktualisiert: Home Assistant wollte {target}, das ist aber keine Version auf main, "
    "die neuer ist als die installierte ({installed}). Nichts wurde geändert.",
)
_add(
    "request.newer",
    "Not updated: Home Assistant asked for {target}, but a newer release, {chosen}, has "
    "appeared since the button was shown. Nothing was changed; Home Assistant offers {chosen} "
    "now: open its entry again to read its release notes, and press Install again.",
    "Nicht aktualisiert: Home Assistant wollte {target}, inzwischen gibt es aber die neuere "
    "Version {chosen}. Nichts wurde geändert. Home Assistant bietet jetzt {chosen} an: den "
    "Eintrag erneut öffnen, die Versionshinweise lesen und auf Installieren tippen.",
)
_add("update.no_tag", "Not updating to {release}: {cause}", "Kein Update auf {release}: {cause}")
_add(
    "update.stack_unhealthy",
    "Not updating to {release}: the running stack is {state}. An unhealthy stack is left "
    "alone, because a rollback could only return to it. Nothing was changed. See "
    "{operations}, 'The running stack is not healthy'.",
    "Kein Update auf {release}: Das laufende System ist {state}. Ein gestörtes System bleibt "
    "unangetastet, weil man nur dorthin zurückkehren könnte. Nichts wurde geändert. Siehe "
    "{operations}, 'The running stack is not healthy'.",
)
_add(
    "update.no_token",
    "there is no script token yet (`./cave bootstrap` creates it), so the health check cannot "
    "tell a Home Assistant in recovery mode from a working one, and a broken release could "
    "pass as healthy",
    "es gibt noch kein Skript-Token (`./cave bootstrap` legt es an); die Prüfung kann so ein "
    "Home Assistant im Wiederherstellungsmodus nicht von einem funktionierenden "
    "unterscheiden, und eine defekte Version könnte durchgehen",
)
_add(
    "update.refused_auto",
    "Not updating to {release} automatically: {reason}. Nothing was changed. Run "
    "`sudo ./cave update` by hand to update anyway.",
    "Kein automatisches Update auf {release}: {reason}. Nichts wurde geändert. Mit "
    "`sudo ./cave update` von Hand lässt es sich trotzdem installieren.",
)
_add(
    "update.refused_request",
    "Not updating to {release} from Home Assistant: {reason}. Nothing was changed. Run "
    "`sudo ./cave update` by hand to update anyway.",
    "Kein Update auf {release} aus Home Assistant: {reason}. Nichts wurde geändert. Mit "
    "`sudo ./cave update` von Hand lässt es sich trotzdem installieren.",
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
    "Jetzt kein Update auf {release}: `cave device-check` hält {thermostats} fest, der "
    "Wechsel würde Home Assistant darunter anhalten. Nichts wurde geändert; der nächste Lauf "
    "versucht es wieder.",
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
    "adds variables a release needs), check compose.override.yaml, then "
    "`sudo ./cave update`.",
    "Kein Update auf {release}: Die Compose-Datei passt nicht zu .env und "
    "compose.override.yaml dieses Servers: {cause}. Nichts wurde geändert. "
    "`sudo -u cave ./cave init` ausführen (ergänzt benötigte Variablen), "
    "compose.override.yaml prüfen, dann `sudo ./cave update`.",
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
    "Not updating to {release}: the snapshot needs about {needed} MiB, but only {free} MiB "
    "are free on {data}. Nothing was changed.",
    "Kein Update auf {release}: Der Snapshot braucht etwa {needed} MiB, auf {data} sind nur "
    "{free} MiB frei. Nichts wurde geändert.",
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
    "Not updating to {release}: {file} does not exist. Run `sudo -u cave ./cave apply`. "
    "Nothing was changed.",
    "Kein Update auf {release}: {file} fehlt. `sudo -u cave ./cave apply` ausführen. Nichts "
    "wurde geändert.",
)
_add(
    "check.rejects_config",
    "its Home Assistant rejects the configuration",
    "das Home Assistant der neuen Version lehnt die Konfiguration ab",
)
_add(
    "check.rejects_applied",
    "it does not accept the applied {name}",
    "die neue Version akzeptiert die angewendete Datei {name} nicht",
)
_add(
    "check.no_module",
    "the {what} is not in this release",
    "die Prüfung ({what}) ist in dieser Version nicht enthalten",
)
_add(
    "check.file_unread",
    "the {what} could not read the file it was given",
    "die Prüfung ({what}) konnte die übergebene Datei nicht lesen",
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
    "Not updating to {release}: the {what} could not run ({reason}: {tail}). This says "
    "nothing about your configuration. Nothing was changed; the next run tries again.",
    "Kein Update auf {release}: Die Prüfung ({what}) konnte nicht laufen ({reason}: {tail}). "
    "Das sagt nichts "
    "über die Konfiguration aus. Nichts wurde geändert; der nächste Lauf versucht es wieder.",
)
_add(
    "update.advice_adapt",
    "Adapt {file} as the messages say, run `sudo -u cave ./cave apply`, then "
    "`sudo ./cave update --force`.",
    "{file} wie in den Meldungen beschrieben anpassen, `sudo -u cave ./cave apply` ausführen, "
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
    "installed.snapshot",
    "{head} The snapshot of the state from before the update is kept as {snapshot}.",
    "{head} Der Stand von vor dem Update bleibt als {snapshot} erhalten.",
)
_add(
    "installed.nothing_restarted",
    "{head} Nothing was restarted: the release changes nothing a service runs, so Home "
    "Assistant kept running, and no snapshot was needed.",
    "{head} Nichts wurde neu gestartet: Die Version ändert nichts an laufenden Diensten, Home "
    "Assistant lief weiter, ein Snapshot war nicht nötig.",
)
_add(
    "installed.some_restarted",
    "{head} Only {services} restarted, the other services kept running: they run nothing the "
    "release changes. The snapshot of {services}'s state from before the update is kept as "
    "{snapshot}.",
    "{head} Neu gestartet: nur {services}. Die anderen Dienste liefen weiter, an ihnen ändert "
    "die Version nichts. Der Stand von {services} von vor dem Update bleibt als {snapshot} "
    "erhalten.",
)

_add(
    "reason.stop_failed",
    "the stack could not be stopped: {cause}",
    "das System ließ sich nicht anhalten: {cause}",
)
_add(
    "reason.snapshot_failed",
    "the snapshot of the state failed: {cause}",
    "der Snapshot ist fehlgeschlagen: {cause}",
)
_add(
    "reason.checkout_failed",
    "{release} could not be checked out: {cause}",
    "{release} ließ sich nicht auschecken: {cause}",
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
    "das Update wurde unterbrochen ({cause})",
)
_add(
    "reason.earlier_start",
    "an earlier attempt could not start the previous release",
    "ein früherer Versuch konnte die vorige Version nicht starten",
)
_add(
    "reason.earlier_way_back",
    "an earlier attempt could not finish the way back",
    "ein früherer Versuch konnte den Rückweg nicht abschließen",
)
_add(
    "reason.killed_before",
    "it was interrupted (killed or a power cut) before the snapshot was complete",
    "es wurde unterbrochen (Abbruch oder Stromausfall), bevor der Snapshot fertig war",
)
_add(
    "reason.killed_during",
    "it was interrupted (killed or a power cut) during the switch",
    "es wurde während des Wechsels unterbrochen (Abbruch oder Stromausfall)",
)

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
    "the previous release {previous} is running and healthy; no state was put back, since "
    "the switch had restarted nothing and so changed none",
    "die vorige Version {previous} läuft einwandfrei; Daten mussten nicht zurückgespielt "
    "werden, weil nichts neu gestartet und damit nichts geändert wurde",
)
_add(
    "rollback.snapshot",
    "the previous release {previous} with the state from before the update (snapshot "
    "{snapshot}) is running and healthy",
    "die vorige Version {previous} läuft mit dem Stand von vor dem Update (Snapshot "
    "{snapshot}) einwandfrei",
)
_add(
    "rollback.done",
    "{head} Rolled back: {what}. {release} is skipped until a newer release appears or "
    "`sudo ./cave update --force` is run.",
    "{head} Zurückgesetzt: {what}. {release} wird übersprungen, bis eine neuere Version "
    "erscheint oder `sudo ./cave update --force` ausgeführt wird.",
)
_add(
    "rollback.not_put_back",
    "the containers could not be stopped ({cause}), so the snapshot {snapshot} was NOT put "
    "back: something might still be writing the state",
    "die Container ließen sich nicht anhalten ({cause}), deshalb wurde der Snapshot "
    "{snapshot} NICHT zurückgespielt: Vielleicht schreibt noch etwas in die Daten",
)
_add(
    "rollback.no_snapshot_there",
    "there is no snapshot to put back",
    "es gibt keinen Snapshot zum Zurückspielen",
)
_add(
    "rollback.empty_snapshot",
    "the snapshot {snapshot} holds none of the state entries, so no state was put back: the "
    "state is partly what {release} left behind",
    "der Snapshot {snapshot} enthält keine Daten, deshalb wurde nichts zurückgespielt: Die "
    "Daten sind teils so, wie {release} sie hinterlassen hat",
)
_add(
    "rollback.put_back_failed",
    "the snapshot {snapshot} could not be put back ({cause}); the state is partly what "
    "{release} left behind",
    "der Snapshot {snapshot} ließ sich nicht zurückspielen ({cause}); die Daten sind teils "
    "so, wie {release} sie hinterlassen hat",
)
_add(
    "rollback.earlier",
    "Update to {release} failed earlier and was rolled back: the previous release {previous} "
    "with the state from before the update runs healthy. That could not be recorded then (a "
    "full disk?); it is now. Nothing was stopped.",
    "Das Update auf {release} war früher fehlgeschlagen und wurde zurückgesetzt: Die vorige "
    "Version {previous} läuft mit dem Stand von vor dem Update einwandfrei. Das ließ sich "
    "damals nicht vermerken (Platte voll?), jetzt ist es nachgetragen. Nichts wurde "
    "angehalten.",
)
_add(
    "way_back.left",
    "left in place, because they are not the new release's files: {files}",
    "nicht entfernt, weil es keine Dateien der neuen Version sind: {files}",
)
_add(
    "way_back.removed",
    "removed, because they are {release}'s own files, byte for byte (Git gives them back "
    "with {release}): {files}",
    "entfernt, weil es unveränderte Dateien von {release} sind (Git stellt sie mit {release} "
    "wieder her): {files}",
)
_add(
    "way_back.checkout_failed",
    "the previous release {previous} could not be checked out ({cause}); whatever is checked "
    "out was started",
    "die vorige Version {previous} ließ sich nicht auschecken ({cause}); gestartet wurde, was "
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
    "({problems}).{also} Home Assistant does not control the heating; the thermostats keep "
    "their last setpoint. Act now: see {operations}, 'Nothing is running'.",
    "{head} NICHTS LÄUFT: Die vorige Version {previous} ließ sich nicht starten "
    "({problems}).{also} Home Assistant steuert die Heizung nicht; die Thermostate behalten "
    "ihren letzten Sollwert. Jetzt handeln: siehe {operations}, 'Nothing is running'.",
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
    "broken.retry",
    " The way back is tried again at the next start of the server, after the next update run, "
    "or now with `sudo ./cave update --recover`; until then no backup is made.",
    " Der Rückweg wird beim nächsten Serverstart, nach dem nächsten Update-Lauf oder sofort "
    "mit `sudo ./cave update --recover` erneut versucht; bis dahin gibt es keine Sicherung.",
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
    " Das unterbrochene Update auf {release} wurde verworfen: {previous} ist ausgecheckt.",
)
_add(
    "restore.env_not_kept",
    " No copy of the .env from before was kept ({cause}).",
    " Die bisherige .env wurde nicht aufbewahrt ({cause}).",
)
_add(
    "restore.data_moved",
    " The state directory changed from {before} to {data}, so the host's files that name it "
    "(cave-update-request.path) now differ from the checkout's: "
    "`sudo /opt/cave/scripts/provision-host.sh` makes them agree.",
    " Das Datenverzeichnis ist von {before} nach {data} gewechselt; die Dateien des Hosts, die "
    "es nennen (cave-update-request.path), weichen nun ab: "
    "`sudo /opt/cave/scripts/provision-host.sh` gleicht sie an.",
)
_add(
    "restore.ignored",
    " Variables in the archive's .env that cave does not know were left out: {names}.",
    " Unbekannte Variablen aus der .env des Archivs wurden ausgelassen: {names}.",
)
_add(
    "restore.steering",
    " From the archive's .env, check: {settings}.",
    " Aus der .env des Archivs prüfen: {settings}.",
)
_add(
    "restore.url_set",
    " {variable} is now the archive's (set); check it in .env.",
    " {variable} stammt jetzt aus dem Archiv (gesetzt); bitte in .env prüfen.",
)
_add(
    "restore.url_empty",
    " {variable} is now the archive's (empty: no alerts); check it in .env.",
    " {variable} stammt jetzt aus dem Archiv (leer: keine Alarme); bitte in .env prüfen.",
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
    ": bitte prüfen, ob die genannten Geräte zu diesem Server passen.",
)
_add(
    "restore.rejected",
    " This release's validator REJECTS {names} (the messages above): until {edited} is fixed "
    "and `sudo -u cave ./cave apply` run, what it describes does not run. Or restore another "
    "archive, for example one taken with this release.",
    " Diese Version LEHNT {names} ab (Meldungen oben): Bis {edited} korrigiert und "
    "`sudo -u cave ./cave apply` ausgeführt ist, läuft das darin Beschriebene nicht. Oder ein "
    "anderes Archiv wiederherstellen, etwa eines, das mit dieser Version erstellt wurde.",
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
    " The state before the restore is kept in {aside}, from where `--undo` puts it back: keep "
    "it until the stack is healthy and the next `cave update` has forgotten the restore.",
    " Der vorherige Stand liegt in {aside}; `--undo` holt ihn von dort zurück. Aufbewahren, "
    "bis alles läuft und das nächste `cave update` die Wiederherstellung vergessen hat.",
)
_add(
    "restore.kept",
    " The state before the restore is kept in {aside}; remove it when all is well.",
    " Der vorherige Stand liegt in {aside}; löschen, wenn alles läuft.",
)
_add(
    "restore.not_started",
    "{done}{kept} Not started (--no-start): run `sudo -u cave ./cave up` when ready.",
    "{done}{kept} Nicht gestartet (--no-start): bei Bedarf `sudo -u cave ./cave up` ausführen.",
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
    " `sudo ./cave restore --undo` puts the state from before the restore back; once the "
    "stack is healthy, the next `cave update` forgets the restore.",
    " `sudo ./cave restore --undo` holt den Stand von vor der Wiederherstellung zurück; "
    "sobald alles läuft, vergisst das nächste `cave update` die Wiederherstellung.",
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
    "{head} The stack was not started: it had been stopped on purpose before the restore "
    "({what}), and stays so. `sudo -u cave ./cave up` starts it.",
    "{head} Das System wurde nicht gestartet: Es war schon vorher absichtlich angehalten "
    "({what}) und bleibt so. `sudo -u cave ./cave up` startet es.",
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
    "earlier attempt, so the stack was NOT started and update and backup still wait. Free "
    "space if that was the cause ({free_space}) and run it again, restore another archive, or "
    "put the state from before back with `sudo ./cave restore --undo`. {keep} See "
    "{operations}, 'A restore that cannot finish'.",
    "Die Wiederherstellung ist beim Entpacken fehlgeschlagen: {cause}. Der Stand ist vom "
    "früheren Versuch noch halb wiederhergestellt, deshalb wurde das System NICHT gestartet; "
    "Update und Sicherung warten. Falls Platz fehlte, welchen schaffen ({free_space}) und "
    "erneut ausführen, ein anderes Archiv wiederherstellen oder mit "
    "`sudo ./cave restore --undo` den vorherigen Stand zurückholen. {keep} Siehe "
    "{operations}, 'A restore that cannot finish'.",
)
_add(
    "repeat.free_space",
    "old archives in CAVE_BACKUP_DIR, but not the one being restored nor the one you would "
    "fall back to; unused images with `sudo docker image prune`, without -a, which with the "
    "stack stopped would also remove its own images, which `up` would then have to download "
    "again",
    "alte Archive in CAVE_BACKUP_DIR, aber nicht das gerade verwendete und nicht das für den "
    "Notfall; unbenutzte Images mit `sudo docker image prune`, ohne -a, das bei angehaltenem "
    "System auch dessen Images löschen würde, die `up` dann neu laden müsste",
)
_add(
    "repeat.keep",
    "Do not delete {directory}: it holds the only copy of the state from before, which "
    "`--undo` needs.",
    "{directory} nicht löschen: Dort liegt die einzige Kopie des vorherigen Stands, die "
    "`--undo` braucht.",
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


class Text(str):
    """A message: the string is its English text, ``render`` writes it in any language.

    Copying or storing it gives a plain string."""

    _write: Callable[[str], str]

    def __new__(cls, write: Callable[[str], str]) -> Text:
        self = super().__new__(cls, write(ENGLISH))
        self._write = write
        return self

    def render(self, language: str) -> str:
        return self._write(language)

    def __reduce__(self) -> tuple[type[str], tuple[str]]:
        return str, (str.__str__(self),)


def _written(value: object, language: str, spec: str) -> str:
    """A value as ``language`` writes it: a ``Text`` in that language, a number with that
    language's decimal sign, anything else as it is."""
    if isinstance(value, Text):
        return value.render(language)
    try:
        written = format(value, spec)
    except (TypeError, ValueError):
        return str(value)
    if language == GERMAN and isinstance(value, float):
        return written.replace(".", ",")
    return written


def render(key: str, language: str, values: Mapping[str, object]) -> str:
    """The message ``key`` in ``language``. Never raises: an unknown language, or one the key
    lacks, gives the English text; a value that is missing leaves its place empty; an unknown key
    gives the key and the values."""
    texts = TEXTS.get(key)
    if texts is None:
        return " ".join([key, *(_written(value, language, "") for value in values.values())])
    parts: list[str] = []
    for literal, name, spec, _ in Formatter().parse(texts.get(language) or texts[ENGLISH]):
        parts.append(literal)
        if name is not None and name in values:
            parts.append(_written(values[name], language, spec or ""))
    return "".join(parts)


def msg(key: str, /, **values: object) -> Text:
    """The message ``key`` with ``values``."""
    return Text(lambda language: render(key, language, values))


def join(parts: Iterable[str], separator: str = "") -> Text:
    """``separator.join(parts)`` that keeps the translation of the parts that are ``Text``."""
    held = tuple(parts)
    return Text(lambda language: separator.join(_written(part, language, "") for part in held))


def when(value: object) -> Text:
    """A time as ``cave`` records it (ISO 8601, or ``YYYY-MM-DD HH:MM UTC``): as it is in
    English, as ``22.12.2026, 14:03 UTC`` in German; anything else as it is."""
    raw = str(value)

    def write(language: str) -> str:
        if language != GERMAN:
            return raw
        try:
            moment = datetime.datetime.fromisoformat(raw.removesuffix(" UTC"))
        except ValueError:
            return raw
        return f"{moment:%d.%m.%Y, %H:%M} UTC"

    return Text(write)
