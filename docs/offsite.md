# A backup outside the home

The nightly backup ([operations.md](operations.md#backups)) stays in the home: on the server, and
with `CAVE_BACKUP_COPY_TO` on a second device beside it. A fire or a theft takes both. This
optional step copies the newest backup, **encrypted on the server**, to storage you have
elsewhere, and once a month proves that such a copy can be read back.

It is off until you set it up, and nothing leaves the server while `CAVE_OFFSITE_TO` is empty.

## What it does

`cave-offsite.timer` runs `cave offsite` at 04:15, after the backup and the update.

* The newest finished archive of `CAVE_BACKUP_DIR`, by the time in its name (copying a file does
  not make it newer), is encrypted with [age](https://age-encryption.org)
  for your key, uploaded by [rclone](https://rclone.org) under a temporary name, **downloaded
  again and compared by checksum**, and only then given its name. So a file under its final name
  is a file that was read back whole. An archive that is there already is not sent again.
* After a confirmed upload, and only then, older files are deleted: what stays is the newest of
  each of the last `CAVE_OFFSITE_KEEP_DAYS` days that have a file (default 7) and the newest of
  each of the last `CAVE_OFFSITE_KEEP_MONTHS` months that have one (default 6). Days and months
  are those of the file's time stamp (UTC). Files with other names are never touched.
* Where in doubt, more is kept, because the server's clock can be wrong: a file dated ahead of the
  clock is kept and counts for no day or month (the run says so), and on a night whose file is more
  than 45 days newer than the one before it, nothing is deleted. Such a file, like any other
  you do not want, you can delete at the provider by hand. (So a home that uploads less often
  than every 45 days never deletes.) When the clock was ahead at a backup, `cave offsite` may
  upload that archive as the newest for one night once its date is reached, and it can take that
  day's place among the kept copies.
  When the clock was behind as a backup began and was corrected while it ran, that archive has an
  old name and is passed over: the run says that the one before it is at the provider already, and
  the next backup is uploaded as usual.
* Once a month, and after the first upload, the newest file is downloaded, decrypted and unpacked
  into a private directory, with the checks of `cave restore`: the archive's contents, Home
  Assistant's database (SQLite's integrity check, in a process without root as at the backup), and this release's validators on the applied
  configuration. The running system is not touched.

`sudo ./cave offsite` does the night's run by hand, `sudo ./cave offsite --check` tests the newest
file at once, `sudo ./cave offsite --list` shows the names at the provider, the newest first, and
`sudo -u cave ./cave status` shows one line (`Offsite:`) with the last confirmed upload and the
last test.

## What you need

* Storage with a provider that rclone 1.60.1 (Debian 13's) supports and that can **move or copy a
  file on its side** (needed for the temporary name). The server connects out to it; nothing is
  opened on your router.
* A password manager, or another safe place **outside the home**, for the key and for the access
  to the provider. Without the key, the copies cannot be read by anyone, you included.
* Space: see [How much space](#how-much-space).

## Set it up

All commands run on the server.

### 1. Provision

```sh
sudo /opt/cave/scripts/provision-host.sh --offsite
```

It installs `age` and `rclone` from Debian, creates the user `cave-offsite` (in no group but its
own), its directory `/var/lib/cave-offsite`, the keys' directory `/etc/cave/offsite` and the timer.
Later runs of the script keep it up to date without the option.

Who can read what:

| | runs as | can read |
|---|---|---|
| `cave offsite` | root | the archives, `.env`, the keys, its own `/var/lib/cave-offsite/private` |
| `rclone`, the only part that talks to the internet | `cave-offsite` | its own settings and the encrypted file it is sending, nothing of the above |

What decides about deleting or accepting a file (the checksums, which key a file was made for) is
in a record in `/var/lib/cave-offsite/private`, which only root can write. `cave status` and
`cave watch`, which run as the service user, read a summary of it in `CAVE_DATA/.cave/offsite.json`,
which nothing reads back to decide anything.

One exception to check: an archive in `CAVE_BACKUP_COPY_TO` on a mounted share whose files every
user may read would be readable for `cave-offsite` too. Mount such a share readable by root and
the service user only.

### 2. Tell rclone about your storage

As the user `cave-offsite`, so that the settings are that user's and nobody else's:

```sh
cd / && sudo -u cave-offsite env HOME=/var/lib/cave-offsite \
  rclone config --config /var/lib/cave-offsite/config/rclone.conf
```

rclone asks for everything and you type or paste the secret at its prompt. **Do not** give it as
an argument (`rclone config create ... key=...`): that would put it into the shell history, the
process list and sudo's log. Keep a copy of the access in your password manager, you need it
after a loss of the server.

`cave offsite` refuses settings that would send the access or the file in the clear or to a
server it cannot recognise: an `http://` address, FTP without TLS, SFTP without a
`known_hosts_file` (an absolute path to a file that holds the server's host key, readable for
`cave-offsite`), and remotes written as connection strings.

#### Example: Backblaze B2

One provider as an example; the command is not tied to it. In the provider's web interface:

1. Create a **private** bucket.
2. Set its lifecycle setting to **"Keep prior versions for this number of days": 14**. This is
   your protection against a server that was taken over, see [Limits](#limits). Do not leave
   "Keep all versions" (the space grows forever) and do not choose "Keep only the last version"
   (no protection).
3. Create an application key **limited to this one bucket**, never the master key. "Read and
   Write" works. Stricter, if you use Backblaze's `b2` command line tool on another machine, is a
   key that cannot delete for good:
   `b2 key create --bucket <bucket> cave-offsite listBuckets,listFiles,readFiles,writeFiles`.

In `rclone config` choose a new remote of type `b2`, give the key's ID as `account` and the key as
`key`, and leave `hard_delete` at `false`.

What rclone 1.60.1's B2 backend does, from its source (not tried against the service here):

* A key limited to one bucket needs no permission to list all buckets: the bucket comes with the
  authorisation. A wrong bucket name is refused.
* Upload, list, read-back and the server-side copy that gives the file its name all work within
  that bucket. B2 has no rename, so a "move" is a copy and a delete.
* A delete only **hides** the file unless `hard_delete` is set. So the temporary name of every
  upload, and every file the retention deletes, stay as old versions until the lifecycle rule
  removes them, 14 days later. That is wanted, and counts towards the space.
* Files over 200 MiB go up in parts of 96 MiB, one at a time. An upload that fails is cancelled;
  one cut off by a power cut can leave unfinished parts, which the provider shows and which you
  may delete there.

Do not run `rclone cleanup` on the bucket: it removes the old versions at once, and with them the
protection.

### 3. Make the key

```sh
cd /opt/cave && sudo ./cave offsite --new-key
```

It shows the key (a line starting with `AGE-SECRET-KEY-1`) once, only in a terminal. Put it into
your password manager **now**. Then confirm that you have it, from the password manager:

```sh
sudo ./cave offsite --confirm-key
```

It asks for the key's last six characters. Nothing is uploaded before that.

If you have an age key of your own already: `sudo ./cave offsite --import-key` reads it at a prompt.

### 4. Say where the copies go

In `/opt/cave/.env`:

```sh
CAVE_OFFSITE_TO=<remote>:<bucket>/<folder>
```

`<remote>` is the name you gave the storage in step 2. Use a folder of its own.

### 5. Try it

```sh
sudo ./cave backup
sudo ./cave offsite
```

It says what it uploaded, and `The test passed: ...`. From now on the timer does it.

## How much space

At the provider: up to about 13 files are kept (7 days and 6 months, with overlap). With a B2
lifecycle of 14 days, add about 14 hidden temporary copies and about 14 hidden deleted files. So
count **about 40 times the size of one archive**: 300 MiB archives need about 12 GiB, 1 GiB
archives about 40 GiB. A provider without old versions needs about 13 times. `cave status` shows
the archive's size.

On the server: the upload needs room for one more copy of an archive (below
`/var/lib/cave-offsite`). The read-back writes no file. The monthly test needs room there for two
more copies of the archive and the unpacked state; `--fetch` needs two copies there and one where
the archive is written. A step for which there is not enough room is refused and said. What a run
that was cut off left there, the next run removes; none of it is ever in a backup.

Every upload is downloaded once to be checked, and the monthly test downloads one file more:
count that if your provider or your connection charges for traffic.

**A slow line.** A run starts at 04:15. Each transfer may take up to 8 hours. A night with an
installed operating-system update restarts the server at 05:00: an upload still running then is
cut off, leaves nothing under a final name, and starts again from the beginning the next night.
Three such nights in a row are reported.

## What you are told

| Message | Meaning | What to do |
|---|---|---|
| `offsite upload waiting` | A new archive has waited on three nights without a confirmed upload. Where each of those runs was cut off, the message goes out at the start of the next one. | `journalctl -u cave-offsite.service` says why: the access, the space at the provider, the line. |
| `offsite upload works again` | It arrived. | Nothing. |
| `offsite test failed` | The newest copy could not be proven good; the message names the reason. | See the reason. `sudo ./cave offsite --check` after you fixed it. Keep the local archives meanwhile. |
| `offsite test passes again` | The next test passed. | Nothing. |
| `offsite cannot write its record` | The run could not save what it did, most likely a full disk. | `df -h /var/lib /var/lib/cave`, free space, then `sudo ./cave offsite`. A file uploaded meanwhile is not in the record and is never deleted by the command: delete old ones at the provider by hand. |
| `offsite backup time differs from its name` | The clock was wrong or corrected while the backup was made. It is uploaded; `--fetch` takes it only with `--any-time`. | Check the server's clock. |
| `the backup outside the home does not run` | `cave watch`: no run for more than three days. | `systemctl status cave-offsite.timer`, and the unit's journal. |
| `no test of the backup outside the home for 40 days` | `cave watch`: the monthly test did not finish. | `sudo ./cave offsite --check` says why. |

The messages go to `CAVE_ALERT_URL`, and those of `cave watch` go nowhere else, so set it
([Alerts without Home Assistant](operations.md#alerts-without-home-assistant)); without it, this
command notifies through Home Assistant only.

A night with no new archive says nothing here: that there is no backup is `cave watch`'s own
message ([Alerts without Home Assistant](operations.md#alerts-without-home-assistant)). A failed
test is not repeated every night: it runs again a month later, or when you run `--check`. A test
that could not finish (no space, Docker not running) runs again the next night.

`checksum is not known` in `cave status` means that the server lost its record (a restore, a new
state directory) and found files at the provider that it has not read back since.

## After a loss: restore on a new machine

You need the access to the provider and every key you kept, all from your password manager. Go in
this order.

**1. After a theft, shut the thief out first.** The old disk holds the access and the current key,
so whoever has it can read the copies and, with the access, put files of their own there that open
with your key and look like backups. At the provider, **revoke the old access** and make a new one
before you fetch anything. Note the day of the theft: **do not simply take the newest file**, take
one from before that day (step 6).

**2. Install the new machine** as [install.md](install.md) says up to the clone, and do **not** run
`./cave init` ([Onto a new server](operations.md#onto-a-new-server), step 1).

**3. Prepare the hardware, before the restore**, if the old server had a `compose.override.yaml`:
the restore puts it back and starts the stack with it. Plug in a USB coordinator or stick, and set
up Bluetooth first where the old server had it, as
[Onto a new server](operations.md#onto-a-new-server), step 3, says.
If you do not know whether it had one, the archive shows it: fetch it first (steps 4 to 6), look
with `sudo tar -tzf /var/backups/cave/cave-backup-….tar.gz | grep compose.override`, and prepare
before step 7.

**4. Set up the offsite tools and the access.**

```sh
sudo /opt/cave/scripts/provision-host.sh --offsite
```

Then tell rclone about your storage as in [step 2](#2-tell-rclone-about-your-storage) above, with
the same remote name, and the new access after a theft.

**5. Read in every key you kept**, the older ones first and the **current one last**, one call for
each; new files are encrypted for the one read in last:

```sh
cd /opt/cave && sudo ./cave offsite --import-key
```

**6. Choose the file.** `.env` comes with the restore, so say where from:

```sh
sudo ./cave offsite --list --from <remote>:<bucket>/<folder>
sudo ./cave offsite --fetch --from <remote>:<bucket>/<folder> --name 20260101T023000Z.age
```

The names are the times the backups were made (UTC). Without `--name`, `--fetch` takes the newest
one that is not dated ahead of the clock. It writes the archive into `/var/backups/cave`
(`--into DIR` elsewhere). It refuses a file whose backup was not made at the time the name says
(from 5 minutes before to 2 hours after). Where you know why, for example because the server's clock
was corrected while the backup was made (the night's run says so when it uploads such a file), add
`--any-time` to `--name`; never use it to get past a file you cannot explain.
If it says that no key opens the file, you have not read in the key of that time; a file that is
damaged says the same, so try the next older one.

**7. Restore it**, and finish as [Onto a new server](operations.md#onto-a-new-server), steps 4 to 7:

```sh
sudo ./cave restore /var/backups/cave/cave-backup-….tar.gz
sudo -u cave ./cave init
```

The restored `.env` holds `CAVE_OFFSITE_TO`, so from the next 04:15 the server uploads again.

**8. After a theft**, before that night: make a new key (`sudo ./cave offsite --new-key`, then
`--confirm-key`), change [the passwords the old disk
held](when-a-secret-leaks.md#after-a-stolen-disk-or-backup), and delete at the provider, by hand,
every file that was made there after the theft.

The keys and rclone's settings are not part of any backup. Try steps 4 to 6 once on a spare
machine or a virtual one before you need them.

## When something is lost

* **The access to the provider** (not the server): make a new one at the provider and enter it
  with `rclone config` as above.
* **The key** (the server is fine): make a new one and confirm it. The next new archive is
  encrypted for it. The old files can then only be read with the old key, which the server keeps
  as long as one of them needs it; once the server is gone too, they are lost.
* **The server is stolen**: its disk holds the key and the access. Revoke the access at the
  provider first ([After a loss](#after-a-loss-restore-on-a-new-machine)). Whoever has the disk
  has the archives on it anyway.

## Switching it off

Emptying `CAVE_OFFSITE_TO` stops anything from leaving the server. The timer, the key and the
access stay, and while the timer's unit file is there, `provision-host.sh` keeps enabling it. To
remove it all:

```sh
sudo systemctl disable --now cave-offsite.timer
sudo rm /etc/systemd/system/cave-offsite.service /etc/systemd/system/cave-offsite.timer
sudo systemctl daemon-reload
```

Then empty `CAVE_OFFSITE_TO` in `/opt/cave/.env`, and remove the access and the keys from the disk:

```sh
sudo rm -rf /etc/cave/offsite /var/lib/cave-offsite
sudo userdel cave-offsite
```

At the provider, revoke the access. The copies stay there until you delete them; keep the keys in
your password manager for as long as you keep any copy. `sudo apt-get remove age rclone` removes
the tools, if nothing else of yours uses them.

## Limits

* Without the record (a new machine), an older backup put under a newer name is noticed only by the
  time it was made: one made within about two hours of the name's time cannot be told apart.
* A server that was taken over holds the access and can delete or overwrite what that access
  allows. Old versions at the provider (B2: the 14 days above) are what protects the copies then,
  as far as the access cannot remove them: a key without `deleteFiles` cannot, a "Read and Write"
  key may. With a provider without versions there is no such protection.
* The test shows that the file opens, unpacks and passes the checks. That the home works again
  with it, only a restore shows.
* rclone is Debian 13's 1.60.1 and gets fixes as Debian stable ships them.
