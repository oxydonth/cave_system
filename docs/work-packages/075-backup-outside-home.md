# WP75 — A backup outside the home

**State:** built; planned on 22 December 2026; built and merged on 22 December 2026 (#237).

**Depends on:** 11

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, high, with a read of what the provider, a thief of the server and a man in the middle each can see and do. **Why this level:** Few moving parts, but everything the home knows and every password leaves the house: only encrypted, and a copy that cannot be restored must be noticed before it is needed

**Goal.** Every night an encrypted copy of the newest backup goes to a storage place outside the home, and once a month the system proves by itself that such a copy can be read back. After a fire, a theft or a power surge the home can be set up again from it.

**Background.** `cave backup` writes an archive every night and copies it to `CAVE_BACKUP_COPY_TO`. In a small home that is a stick or a disk at the same server or in the same flat, so one event takes the server and both copies. The archive holds every password and the presence of 90 days, so it may leave the home only encrypted, with a key the storage provider never has.

**Deliverables**

- **A new `cave` command, `offsite`**, on its own with its own timer after the nightly backup, not a part of `cave backup`: an upload can take long, and it must neither hold the lock of section 4.5 nor make a good local backup look failed. It has a lock of its own, so that the timer and a run by hand do not overlap. The timer runs at 04:15, after the backup (02:30) and the update (03:30) and before the reboot (05:00). `--check` runs the monthly test at once. It does nothing while it is not configured.
- **The settings** in `.env`: `CAVE_OFFSITE_TO`, the target as `<remote>:<path>`, the plain name of a remote in `rclone`'s settings and a path. A connection string, a flag or anything else is refused, because it could carry a password into `.env`, the process list and every backup. Empty, as `init` writes it, nothing leaves the home. `cave restore` brings the archive's value back and names it among the settings to check, as it does with the others that steer a server; `CAVE_OFFSITE_KEEP_DAYS` (default 7) and `CAVE_OFFSITE_KEEP_MONTHS` (default 6). The provider is the owner's choice, the system knows none by name.
- **The tools** `age` (encryption) and `rclone` (transfer) from Debian 13: `rclone` is 1.60.1 there and stays so, and Go packages get their fixes mostly with a point release. The guide says so. They are installed by an option of `scripts/provision-host.sh`, `--offsite`, as `--bluetooth` does for its package; the option also makes the user and enables the timer.
- **`rclone`'s settings** in a private directory of that user outside `CAVE_DATA` and the checkout, so in no backup. The user can write there, because `rclone` renews an access token by replacing the file. For SFTP a file of known host keys is required, and an address with plain `http://` is refused. The guide's example is a provider whose access can be limited to one folder.
- **The key** in `/etc/cave/`, readable by root only and in no backup:
  - `--new-key` makes one and shows it once for the owner's password manager;
  - `--import-key` reads one from standard input, never from an argument, for the day after a fire;
  - an older key stays beside the new one until no file made for it is left at the provider.
- **The record** in `CAVE_DATA/.cave`: per uploaded file its name, size, SHA-256 and the archive it came from, and the last test. `cave status` and `cave watch`, which runs as the service user, read it. When it is lost, it is made anew from the names at the provider, and a file whose checksum is not known is told as such until it has been read back.
- **The documents:** the variables and the command in concept sections 4.2, 4.4 and 4.5, section 11, the internet use in R1, section 10. A guide: one provider as the example; the restore on a new machine step by step, from the password manager to the running home; what to do when the provider's access or the key is lost; and what to do when the server was stolen (end its access at the provider, change the passwords the archives hold, a new key).

**Rules**

- **O1 Only encrypted.** What leaves the home is one `age` file per archive. Its name is the archive's time stamp in UTC and nothing else, so two archives of one day do not collide. The part that talks to the internet runs as a user of its own that can read the encrypted file and `rclone`'s settings, and neither the archives, `.env` nor the key.
- **O2 No upload before the key is safe.** The key lies on the server for the monthly test and in the owner's password manager for the day the server is gone. The first upload with a key is refused until the owner has confirmed on the server that it is written down, by entering its last six characters. A new key asks again; an imported one does not.
- **O3 Finished archives only.** The newest complete archive of `CAVE_BACKUP_DIR` is taken; one already uploaded is not uploaded again. A night without a new archive uploads nothing and is no failure of this command: `cave watch` tells of a missing backup.
- **O4 An upload counts only when it was read back.** The file goes up under a temporary name, is downloaded again, compared by SHA-256, and only then renamed. The rename has to happen at the provider: one that can neither move nor copy a file on its side is refused at the first run, since `rclone` would upload the file a second time, unread. After the rename the name and the size are checked in the provider's list. Neither `rclone`'s exit status nor a checksum it reports is enough: with some providers that checksum is `rclone`'s own. Temporary files of an earlier run have a form of their own and are removed at the next one.
- **O5 What is kept:** the newest file of each of the last `KEEP_DAYS` days that have one, and the newest of each of the last `KEEP_MONTHS` calendar months, the current one included, both in UTC. Something is deleted only after a confirmed upload, only files whose name has the command's own form, and never the newest confirmed one.
- **O6 The monthly test is a real one.** Once a month the newest file is downloaded and compared with the SHA-256 kept at its upload, so that an older file put in its place is noticed too. It is then decrypted with the key and unpacked by the code `cave restore` uses, with its checks, into a private directory:
  - the databases the archive's manifest lists as copied are checked with SQLite's integrity check, Home Assistant's own is required, and one the backup named as unreadable is reported, not failed;
  - the home's files go through this release's validators from that directory: nothing is written into the live `cave/`. A validator that could not run makes the test "not finished", which is tried again the next night, not "failed";
  - too little free space is found before the download. The directory is removed also after a failure.
- **O7 It says when it does not work.** The command itself notifies and alerts: at once when a monthly test fails, when an archive has waited for three nights without a confirmed upload, and once when it works again. `cave watch`, with `CAVE_ALERT_URL` set, tells what the command cannot: that it has not run for three nights, or that no test has succeeded for 40 days. `cave status` shows the last confirmed upload, its size, and the last test.
- **O8 What it cannot do.** Whoever controls the server can delete the copies there, since the server may delete old ones; the guide names a provider's recycle bin or versions as the protection. Nothing is uploaded while the internet is gone, and nothing else waits for it.

**Acceptance**

- In the pipeline, with `rclone`'s local backend as the provider: a backup is encrypted, uploaded, downloaded, decrypted with only the key, and restored by `cave restore` on an empty machine, and the stack is healthy after it.
- A changed byte, a cut file, a wrong key and an archive without its database each make the monthly test fail with one alert that names the reason and no secret.
- The upload interrupted at any point leaves no file under the final name, and the next night succeeds and removes the rest.
- A provider that reports a right checksum for a wrong file is noticed. An older, valid file under the newest name is noticed by the monthly test.
- On a new machine the key is imported, the newest file fetched and restored with nothing but the guide, the key and the provider's access. After `--new-key` the monthly test still reads a file made for the old key.
- Three nights without a new archive give no message of this command; three nights with one waiting give one.
- The retention over 400 simulated nights, with nights missing and two archives on one day, keeps exactly the files of O5; files with other names in the target are never touched.
- The uploading process cannot open an archive, `.env` or the key: shown by a test as its user.
- Neither the key nor the provider's access appears in a log, a message, `cave status`, a process list or a backup.
- Without `--offsite` in the provisioning: no package, no user, no unit enabled. Without `CAVE_OFFSITE_TO`: nothing leaves the server.
- The provisioning's dry run, the server rehearsal and the ARM64 run are green.

**The owner's checklist:** the provider's access set up on the server by himself; the key in the password manager; the first upload seen at the provider; the monthly test run once by hand; and once a year the newest file opened on another computer with the key from the password manager.

**Paths:**
- **Own:** the command's module `offsite` in `ops/cave_ops/commands/` with its helpers and tests, its units, a guide under `docs/`.
- **Shared:** `scripts/provision-host.sh`, `.env.example`, `init`, `status`, `watch`, `restore`, `tests/server/`, `docs/concept.md`, `docs/operations.md`, `ops/README.md` and this file.

**Open question for the owner:** the provider, needed only for the installation. About 13 files of 100 to 300 MB each have to fit.
