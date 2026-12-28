"""Helpers for ``update``, ``status``, ``backup`` and ``restore``: who may run them, Git as the
owner of the checkout, and copying the state directory with its owners.

**Which user.** ``update``, ``backup`` and ``restore`` run as **root** (the systemd units do).
The state directory holds files that the containers created, owned by root or by a container's
user and often mode 0600: Home Assistant's ``.storage``, Mosquitto's data. Only root can read all
of them, and only root can give a restored file back its owner. Run as another user, the
commands refuse before they touch anything, unless every file in the state directory belongs to
that user (a development checkout, where nothing needs privileges).

**Git as the owner.** The checkout belongs to the service user, whose home holds Git's state (and,
on a server cloned over SSH while the repository was private, the deploy key). Run as root, Git is
started as that user (``runuser -u <owner> -- git ...``), so the fetch uses that user's
configuration and key, no file in the checkout becomes root's, and Git does not refuse a
repository owned by someone else.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import pwd
import shutil
import stat
import tarfile
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath
from typing import Any

from .. import records
from ..context import Context
from ..errors import CaveError
from ..runner import Result
from ..texts import Text, msg
from . import _record_names

OPS_DIR = "ops"
"""``CAVE_DATA/.cave/ops``: the commands' own working files (update record, snapshots, staging).
Neither a snapshot nor a backup contains it, nor the lock file next to it."""


def current_uid() -> int:
    """The effective user; a function so that tests can pretend to be someone else."""
    return os.geteuid()


def is_root() -> bool:
    return current_uid() == 0


def cave_dir(ctx: Context) -> Path:
    """``CAVE_DATA/.cave``: the lock and the commands' bookkeeping."""
    return ctx.paths.lock_file.parent


def ops_dir(ctx: Context) -> Path:
    return cave_dir(ctx) / OPS_DIR


# ---------------------------------------------------------------------------------- privileges
def _foreign_entry(top: Path, uid: int) -> Path | None:
    """The first file or directory below ``top`` (included) not owned by ``uid``."""
    if not top.exists():
        return None
    if top.lstat().st_uid != uid:
        return top
    for current, dirs, files in os.walk(top):
        for name in (*dirs, *files):
            path = Path(current) / name
            try:
                if path.lstat().st_uid != uid:
                    return path
            except FileNotFoundError:
                continue
    return None


def require_state_access(ctx: Context, command: str, data: Path | None = None) -> None:
    """Refuse, before anything is touched, unless this user can read and restore every file.

    Root always can. Another user only if every entry of the state directory is theirs. Then
    the commands' own directories in ``.cave/ops`` must be this user's own (``require_own_ops``).
    """
    if not is_root():
        _require_own_files(ctx, command, data)
    require_own_ops(ctx, data)


def _require_own_files(ctx: Context, command: str, data: Path | None) -> None:
    foreign = _foreign_entry(data or ctx.paths.data, current_uid())
    if foreign is None:
        return
    try:
        owner = pwd.getpwuid(foreign.lstat().st_uid).pw_name
    except KeyError:
        owner = f"uid {foreign.lstat().st_uid}"
    raise CaveError(
        f"`cave {command}` must run as root: {foreign} belongs to {owner}, and only root can read "
        f"and restore the files the containers own. Run `sudo ./cave {command}` (the systemd "
        "units do). Nothing was changed."
    )


# ------------------------------------------------------------------- the commands' directories
SNAPSHOTS_DIR = "snapshots"
DISCARD_DIR = "discard"
OWN_DIRECTORIES = (SNAPSHOTS_DIR, DISCARD_DIR)
"""The directories in ``.cave/ops`` whose entries root reads, renames and removes by name."""


def expected_owner() -> int:
    """Who the commands' own directories must belong to: the user running the command (root on
    the server, where only ``update``, ``backup`` and ``restore`` use them); a function so that
    tests can pretend."""
    return os.geteuid()


def own_directory_problem(path: Path) -> Text | None:
    """What keeps ``path`` from being one of the commands' own directories, or ``None``: it must
    be a directory itself (not a symbolic link), belong to ``expected_owner()`` and not be
    writable by its group or others. ``FileNotFoundError`` when there is nothing."""
    return directory_problem(path.lstat())


def directory_problem(info: os.stat_result) -> Text | None:
    """``own_directory_problem`` for what ``os.lstat`` or ``os.fstat`` gave."""
    if stat.S_ISLNK(info.st_mode):
        return msg("directory.link")
    if not stat.S_ISDIR(info.st_mode):
        return msg("directory.not_directory")
    if info.st_uid != expected_owner():
        return msg("directory.owner", uid=info.st_uid, expected=expected_owner())
    if info.st_mode & 0o022:
        return msg("directory.writable", mode=f"{stat.S_IMODE(info.st_mode):04o}")
    return None


def require_own_directory(path: Path, create: int | None = None) -> Path:
    """``path``, after making sure it is one of the commands' own directories
    (``own_directory_problem``); with ``create`` (a mode) one that is missing is made first, with
    no other user's write permission whatever the umask. Anything else is a ``CaveError`` that
    names the path, before anything in it is used."""
    if create is not None:
        with contextlib.suppress(FileExistsError):  # checked below, whatever it is
            path.mkdir(mode=create & 0o755)
    _refuse_unless_own(path, own_directory_problem(path))
    return path


def require_own_descriptor(fd: int, path: Path) -> None:
    """``require_own_directory`` for the directory ``path`` opened as ``fd``: what is checked is
    the directory opened, whatever ``path`` names by now."""
    _refuse_unless_own(path, directory_problem(os.fstat(fd)))


def _refuse_unless_own(path: Path, problem: Text | None) -> None:
    if problem is not None:
        raise CaveError(msg("error.not_own", path=path, problem=problem))


def refuse_a_link(path: Path) -> None:
    """``CaveError`` naming ``path`` when it is a symbolic link: ``.cave``, in which the commands
    keep ``ops``, is used only as the directory itself."""
    if stat.S_ISLNK(mode_of(path)):
        raise CaveError(msg("error.is_link", path=path))


def require_own_ops(ctx: Context, data: Path | None = None) -> None:
    """Before ``update``, ``backup`` or ``restore`` reads or writes ``.cave/ops``: ``.cave`` is no
    link (``refuse_a_link``), and ``ops``, those of its directories that exist
    (``OWN_DIRECTORIES``) and the ``data/`` of every snapshot are the commands' own directories
    (``require_own_directory``). ``ops`` is made if ``.cave`` is there and it is not, so that no
    later step makes it with the umask's mode; the others are made where they are needed."""
    ops = (data / ".cave" / OPS_DIR) if data is not None else ops_dir(ctx)
    refuse_a_link(ops.parent)
    if not os.path.lexists(ops):
        if not stat.S_ISDIR(mode_of(ops.parent)):
            return  # no .cave yet (a restore onto a new state directory makes it)
        require_own_directory(ops, create=0o755)
    require_own_directory(ops)
    for name in OWN_DIRECTORIES:
        if os.path.lexists(ops / name):
            require_own_directory(ops / name)
    snapshots = ops / SNAPSHOTS_DIR
    if os.path.lexists(snapshots):
        for name in sorted(os.listdir(snapshots)):
            source = snapshots / name
            if stat.S_ISDIR(mode_of(source)) and os.path.lexists(source / "data"):
                require_own_directory(source / "data")


def mode_of(path: Path) -> int:
    """The type and mode of ``path`` itself, ``0`` when there is nothing."""
    try:
        return path.lstat().st_mode
    except FileNotFoundError:
        return 0


# ------------------------------------------------------------------------------------------ git
def git(ctx: Context, *args: str, timeout: float | None = 120.0) -> Result:
    """``git <args>`` in the checkout, as the checkout's owner when running as root."""
    prefix: list[str] = []
    owner = ctx.paths.root.stat().st_uid
    if is_root() and owner != 0:
        prefix = ["runuser", "-u", pwd.getpwuid(owner).pw_name, "--"]
    return ctx.runner.run([*prefix, "git", *args], cwd=ctx.paths.root, timeout=timeout)


def remove_stale_git_locks(ctx: Context) -> None:
    """Remove lock files that a killed Git left in the checkout. Safe only while holding the cave
    lock, because on the server Git runs only through ``update`` and ``restore``."""
    git_dir = ctx.paths.root / ".git"
    for name in ("index.lock", "HEAD.lock", "AUTO_MERGE.lock"):
        lock = git_dir / name
        if lock.exists():
            ctx.warn(f"Removing {lock}, left by an interrupted Git.")
            lock.unlink()


# ---------------------------------------------------------------------------- changing the release
# Git writes a release's files one after the other and flushes none of them, so a power cut leaves
# modules of two releases, or empty ones, and ``cave`` can often not be imported. The entry script
# then makes the checkout whole before it imports anything (``cave``, ``_finish_checkout``). It is
# told by the marker, and one rule holds at every moment of a checkout here, and on the disk:
#
#     while the marker is there, ``cave`` is whole and knows the marker.
#
# A release from before the marker has a ``cave`` that ignores it: beside a marker, it could not
# repair, and the marker would stay for a later release to act on. So a ``cave`` that knows the
# marker stays where it is until the marker is gone, and is then replaced in one step. One that does
# not know it (the way back to the release that ``cave update --back`` left) is replaced before the
# marker comes. Cut off between the marker's end and that last step, everything but ``cave`` is of
# the one release, which any ``cave`` can start: what it is called with has never changed. The
# update is still in flight then, and its way back checks out all of a release again.
CHECKOUT_MARKER = "cave-checkout"
"""``.git/cave-checkout``, ``<commit to have whole> <the other commit> <HEAD before>``: there from
before the first file is written until the last is on the disk. In ``.git``, where the script finds
it without ``.env``. The process at work holds a lock on it."""
ENTRY = "cave"


def _flush_directory(path: Path) -> None:
    """Have what was created, renamed and removed in ``path`` on the disk."""
    directory = os.open(path, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def _mark_checkout(ctx: Context, whole: str, other: str) -> int:
    """Leave the marker, and return it open and locked. What Git needs to read is flushed first:
    it does not flush the objects it fetches itself."""
    sync()
    head = git(ctx, "rev-parse", "--verify", "HEAD").stdout.strip()
    if not _record_names.matches(_record_names.COMMIT, head):
        head = whole
    marker = ctx.paths.root / ".git" / CHECKOUT_MARKER
    new = marker.with_name(f"{CHECKOUT_MARKER}.tmp")
    new.unlink(missing_ok=True)
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # before anyone can see it
        os.write(fd, f"{whole} {other} {head}\n".encode())
        if is_root():
            owner = ctx.paths.root.stat()
            os.fchown(fd, owner.st_uid, owner.st_gid)
        os.fsync(fd)
        os.replace(new, marker)
        _flush_directory(marker.parent)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _entry_in_index(ctx: Context, commit: str) -> bool:
    """Say in the index that ``cave`` is already ``commit``'s."""
    listed = git(ctx, "ls-tree", commit, "--", ENTRY).stdout.split()
    if len(listed) != 4:
        return False
    entry = f"{listed[0]},{listed[2]},{ENTRY}"
    return git(ctx, "update-index", "--add", "--cacheinfo", entry).ok


def _hold_entry(ctx: Context, commit: str) -> bool:
    """Make Git leave ``cave`` alone when it checks out ``commit``. Only with the marker there:
    what this leaves in the index, the repair writes anew."""
    return _entry_in_index(ctx, commit) and git(ctx, "update-index", "--skip-worktree", ENTRY).ok


def _entry_beside(ctx: Context) -> Path | None:
    """The ``cave`` of the index, written into ``.git``, to be renamed into its place once it is on
    the disk; ``None`` when the one in its place is the same."""
    git(ctx, "update-index", "-q", "--refresh")
    differs = git(ctx, "diff-files", "--name-only", "--", ENTRY)
    if not differs.ok:
        raise OSError(f"Git does not compare {ENTRY}: {differs.output.strip()[-300:]}")
    if not differs.stdout.strip():
        return None
    prefix = f".git/{CHECKOUT_MARKER}-"
    written = git(ctx, "checkout-index", "-f", f"--prefix={prefix}", "--", ENTRY)
    if not written.ok:
        raise OSError(f"Git does not write {ENTRY}: {written.output.strip()[-300:]}")
    return ctx.paths.root / f"{prefix}{ENTRY}"


def _put_entry(ctx: Context, beside: Path) -> None:
    os.replace(beside, ctx.paths.root / ENTRY)
    _flush_directory(ctx.paths.root)
    git(ctx, "update-index", "-q", "--refresh")


def _entry_that_knows(ctx: Context, commit: str) -> None:
    """Before the marker comes: when the ``cave`` in its place does not know it, put ``commit``'s
    there."""
    with contextlib.suppress(OSError):
        if CHECKOUT_MARKER.encode() in (ctx.paths.root / ENTRY).read_bytes():
            return
    if _entry_in_index(ctx, commit):
        beside = _entry_beside(ctx)
        if beside is not None:
            sync()
            _put_entry(ctx, beside)


def _checkout_done(ctx: Context, marked: int | None, held: bool) -> None:
    """Every file but ``cave`` is written: flush them, remove the marker, and put ``cave`` in its
    place. Not called after a checkout that failed: the marker then stays, and locked for as long as
    this process lives, which goes on with the way back. Raises ``OSError``."""
    beside = None
    if held:
        for attempt in range(3):  # `cave status` may hold Git's own lock for an instant
            if attempt:
                ctx.sleep(1)
            freed = git(ctx, "update-index", "--no-skip-worktree", ENTRY)
            if freed.ok:
                break
        else:
            raise OSError(f"Git does not give {ENTRY} free: {freed.output.strip()[-300:]}")
        beside = _entry_beside(ctx)
    sync()
    if marked is not None:
        git_dir = ctx.paths.root / ".git"
        (git_dir / CHECKOUT_MARKER).unlink()
        _flush_directory(git_dir)
        os.close(marked)
    if beside is not None:
        _put_entry(ctx, beside)


def check_out(ctx: Context, commit: str, before: str) -> Result:
    """Check out the release ``commit`` over the clean checkout of ``before``, the one that runs.
    Git refuses, with nothing changed, where a file of the owner's is in the way. Cut off,
    ``before`` is made whole. Raises ``OSError`` when the marker cannot be written, or not be
    removed: the caller goes back, since the next command would."""
    remove_stale_git_locks(ctx)
    marked = _mark_checkout(ctx, before, commit)
    held = _hold_entry(ctx, commit)
    done = git(ctx, "checkout", "--detach", commit)
    if done.ok:
        _checkout_done(ctx, marked, held)
    return done


def check_out_exactly(
    ctx: Context, commit: str, other: str, *, remove_added: bool
) -> tuple[str | None, list[str], list[str]]:
    """Make the checkout exactly ``commit``, whatever an interrupted checkout of ``other`` left:
    Git's lock files, HEAD where it was, files of both in the working tree.

    With ``remove_added`` (only when a checkout of ``other`` may have run), a file that ``other``
    adds is removed if, and only if, its content is ``other``'s own: the owner's untracked files
    are never touched, even where ``other`` has a file of the same name. Returns what failed (or
    ``None``), the paths that were left in place and the paths that were removed (a file of the
    owner's that is byte for byte ``other``'s is among them: checking out ``other`` gives it back).
    """
    remove_stale_git_locks(ctx)
    marked = None
    try:
        _entry_that_knows(ctx, commit)
        marked = _mark_checkout(ctx, commit, other if remove_added else commit)
    except OSError as error:  # the way back goes on without
        ctx.warn(f"A power cut during this checkout may need a repair by hand: {error}.")
    held = marked is not None and _hold_entry(ctx, commit)
    done = git(ctx, "checkout", "--force", "--detach", commit)
    if not done.ok:
        done = git(ctx, "reset", "--hard", commit)
    if not done.ok:
        return done.output.strip()[-300:] or msg("check.status", status=done.returncode), [], []
    failed, kept, removed = _remove_added(ctx, commit, other) if remove_added else (None, [], [])
    try:
        _checkout_done(ctx, marked, held)
    except OSError as error:  # the marker, when it is still there, names this commit
        failed = failed or str(error)
    return failed, kept, removed


def _remove_added(ctx: Context, commit: str, other: str) -> tuple[str | None, list[str], list[str]]:
    """``check_out_exactly``'s second half: the files that ``other`` adds to ``commit``."""
    # Not as renames, which Git tells apart from added files.
    added = git(ctx, "diff", "--no-renames", "--name-only", "--diff-filter=A", "-z", commit, other)
    if not added.ok:
        cause = added.output.strip()[-300:]
        listed = msg("error.added_unlisted", release=other, cause=cause)
        return listed, [], []
    present = [
        name
        for name in filter(None, added.stdout.split("\0"))
        if os.path.lexists(ctx.paths.root / name)
    ]
    regular = [name for name in present if (ctx.paths.root / name).is_file()]
    kept = [name for name in present if name not in regular]
    removed: list[str] = []
    if regular:
        here = git(ctx, "hash-object", "--", *regular)
        theirs = git(ctx, "rev-parse", *(f"{other}:{name}" for name in regular))
        if not here.ok or not theirs.ok:
            return None, present, []
        for name, mine, released in zip(
            regular, here.stdout.split(), theirs.stdout.split(), strict=False
        ):
            if mine != released:
                kept.append(name)
                continue
            path = ctx.paths.root / name
            path.unlink()
            removed.append(name)
            parent = path.parent
            while parent != ctx.paths.root and not any(parent.iterdir()):
                parent.rmdir()
                parent = parent.parent
    return None, sorted(kept), sorted(removed)


def entries_elsewhere(ctx: Context) -> list[str]:
    """State entries on another file system than ``CAVE_DATA`` itself: the snapshot could not be
    put back by renaming them."""
    data = ctx.paths.data
    home = device_of(data)
    return [entry for entry in state_entries(data) if device_of(data / entry) != home]


def device_of(path: Path) -> int:
    """The file system a path is on; a function so that tests can pretend."""
    return path.lstat().st_dev


RESTORE_MARKER = "restore.json"
RESTORE_WAY_OUT = msg("restore.way_out")


def read_restore_marker(marker: Path) -> dict[str, Any] | None:
    """The restore marker's content, ``None`` for none. One that cannot be read, is not one JSON
    object or holds a value of another form than ``restore`` writes (``_record_names``) is only
    ``{"problem": "<marker> could not be read (…)"}``: a restore that stopped half-way, of which
    nothing is used. Never raises."""
    try:
        series = json.loads(marker.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        return {"problem": f"{marker} could not be read ({error})"}
    if not isinstance(series, dict):
        return {"problem": f"{marker} could not be read (it is not one JSON object)"}
    bad = _record_names.marker_problem(series, is_record)
    if bad is not None:
        return {"problem": f"{marker} could not be read ({bad})"}
    return series


def _restore_marker(ctx: Context) -> dict[str, Any] | None:
    return read_restore_marker(ops_dir(ctx) / RESTORE_MARKER)


def _archive_of(series: dict[str, Any]) -> str:
    """The archive a restore marker names, or the words for one that names none."""
    return str(series["archive"]) if series.get("archive") else msg("an_archive")


def restore_in_progress(ctx: Context) -> str | None:
    """The archive of a restore (or ``--undo``) whose state is not in place yet, or ``None``.

    A marker in one of the last phases, ``start_owed`` (the state is in place, only the start of
    the stack is owed) or ``started`` (the stack was started and was not healthy at the restore's
    end), is not "in progress" for the guards: see ``restore_start_owed`` and
    ``restore_unconfirmed``.
    """
    series = _restore_marker(ctx)
    if series is None or series.get("start_owed") or series.get("started"):
        return None
    return _archive_of(series)


def restore_unconfirmed(ctx: Context) -> str | None:
    """The archive of a restore whose state is in place and whose stack was started, but was not
    healthy when the restore ended, or ``None``. Its marker stays, so that ``--undo`` can still
    put the state from before back; nothing refuses because of it, and the first ``cave update``
    that finds the stack healthy removes it."""
    series = _restore_marker(ctx)
    if not series or not series.get("started"):
        return None
    return _archive_of(series)


def mark_restore_started(ctx: Context) -> None:
    """The stack of a restore has been started (by the restore, or for its owed start): the marker
    moves on to ``started``, so that ``--undo`` can still take the restore back until the stack is
    healthy. The marker of an ``--undo`` (``undone``) goes instead, and so does that of a restore
    with no state before it: there is nothing to undo."""
    marker = ops_dir(ctx) / RESTORE_MARKER
    series = read_restore_marker(marker)
    if (
        not series
        or series.get("undone")
        or series.get("problem")
        or not series.get("original_entries")
    ):
        # An undo has nothing left to undo; a restore with no state before it (a new server)
        # neither: its undo would leave an empty state, so none is offered.
        marker.unlink(missing_ok=True)
        return
    series.pop("start_owed", None)
    series["started"] = True
    write_atomic(marker, json.dumps(series, indent=2).encode(), 0o644)


def restore_start_owed(ctx: Context) -> str | None:
    """What a restore or ``--undo`` that put the state in place but was cut off before it started
    the stack did ("the restore of …" / "the undo of …"), or ``None``. The same command run
    again and ``cave update`` (at boot) start the stack for it."""
    series = _restore_marker(ctx)
    if not series or not series.get("start_owed"):
        return None
    what = "the undo of the restore of" if series.get("undone") else "the restore of"
    return f"{what} {series.get('archive', 'an archive')}"


def restore_start_owed_archive(ctx: Context) -> str:
    """The archive of the restore whose start is owed (``restore_start_owed``)."""
    series = _restore_marker(ctx)
    return _archive_of(series or {})


def restore_start_owed_after_undo(ctx: Context) -> bool:
    """Whether the start that is owed (``restore_start_owed``) is that of an ``--undo``, which has
    nothing left to undo, and not that of a restore, which ``--undo`` can still take back."""
    series = _restore_marker(ctx)
    return bool(series and series.get("start_owed") and series.get("undone"))


def give_to_checkout_owner(ctx: Context, path: Path) -> None:
    """Make ``path`` the checkout owner's, so that Git running as that user can write there."""
    if is_root():
        info = ctx.paths.root.stat()
        os.chown(path, info.st_uid, info.st_gid)


# ---------------------------------------------------------------------------- files with owners
CHECK_DIR = "check"
"""The copy of the state that ``cave check`` runs Home Assistant's configuration check on
(``_update_precheck.check_dir``), there only while the check runs: ``CAVE_DATA/.cave/check`` for
the service user, a record of its own here, and ``CAVE_DATA/.cave/ops/check`` for root."""
NOT_STATE = (
    "lock",
    OPS_DIR,
    "stopped.json",
    "watch.json",
    "silence.json",
    "dashboard.json",
    "offsite.json",
    ".offsite.json.tmp",
    "backup.json",
    "update",
    CHECK_DIR,
)
"""Entries of ``CAVE_DATA/.cave`` that are records of the commands, not state: the lock, the
``ops`` directory, the record of a stack stopped on purpose, what ``cave watch`` has said
(``records.py``, ``alert.py``), what the silence alarm remembers (``silence.py``: the alarm that
is pending stays the server's own), what last made the heating dashboard (``_update_dashboard``),
what is at the storage outside the home and that command's lock (``offsite.py``: an old record
brought back would say the wrong checksums), what ``cave backup`` knows of its archives
(``retention.py``: an old record brought back would name the wrong ones),
the directories Home Assistant and the update exchange files in (``_update_button``, concept
section 4.6) and the copy ``cave check`` makes (``CHECK_DIR``). No snapshot, backup or restore
moves them: a rollback never brings back an earlier progress, a restore never a request, and the
inodes the running container's bind mounts hold stay."""


def state_entries(data: Path) -> list[str]:
    """What a snapshot or backup holds, relative to ``CAVE_DATA``: every top-level entry, and
    inside ``.cave`` everything except the commands' own records (``NOT_STATE``) and their
    temporary files."""
    if not data.is_dir():
        return []
    entries = sorted(name for name in os.listdir(data) if name != ".cave")
    meta = data / ".cave"
    if meta.is_dir():
        entries += sorted(f".cave/{name}" for name in os.listdir(meta) if not is_record(name))
    return entries


def is_record(name: str) -> bool:
    """One of ``NOT_STATE``, or a temporary file of one (``.<name>.tmp``, ``.<name>.<writer>.tmp``,
    ``records.write_atomic``)."""
    if name in NOT_STATE:
        return True
    return name.endswith(".tmp") and any(
        name == f".{record}.tmp" or name.startswith(f".{record}.") for record in NOT_STATE
    )


def _keep_owner(path: Path, info: os.stat_result) -> None:
    if is_root():
        os.lchown(path, info.st_uid, info.st_gid)


def copy_entry(source: Path, target: Path) -> None:
    """Copy a file, symbolic link or directory tree with its modes, times and, as root, owners.

    Sockets, pipes and devices are skipped: none of the services keeps one in its state.
    """
    info = source.lstat()
    if stat.S_ISLNK(info.st_mode):
        os.symlink(os.readlink(source), target)
        _keep_owner(target, info)
    elif stat.S_ISDIR(info.st_mode):
        target.mkdir(mode=0o700)
        for name in sorted(os.listdir(source)):
            copy_entry(source / name, target / name)
        _keep_owner(target, info)
        shutil.copystat(source, target, follow_symlinks=False)
    elif stat.S_ISREG(info.st_mode):
        shutil.copy2(source, target, follow_symlinks=False)
        _keep_owner(target, info)
        os.chmod(target, stat.S_IMODE(info.st_mode))


def tree_size(path: Path) -> int:
    """Bytes in the regular files below ``path``."""
    total = 0
    for current, _dirs, files in os.walk(path):
        for name in files:
            try:
                info = (Path(current) / name).lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
    return total


def free_bytes(path: Path) -> int:
    """Free space on the file system that holds ``path``."""
    return shutil.disk_usage(path).free


def remove(path: Path) -> None:
    """Remove a file or a tree; nothing if it does not exist."""
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)


def sync() -> None:
    """Flush everything to disk, so that a power cut after this point finds the files complete."""
    os.sync()


write_atomic = records.write_atomic


# ------------------------------------------------------------------------------------- archives
class UnsafeArchive(CaveError):
    """An archive member that would land outside the target or is of an unexpected kind."""

    def __init__(self, member: str, why: Text) -> None:
        super().__init__(msg("archive.refused", member=repr(member), why=why))


def safe_link_target(target: str) -> bool:
    """The one rule for symbolic links in a backup: relative, and no ``..`` anywhere.

    Such a link can only point at or below its own directory. Together with "nothing in the
    archive lies below a link" it cannot resolve outside the tree, whatever other links its path
    passes through and in whatever order they are created. The state of Home Assistant,
    Mosquitto and Zigbee2MQTT needs nothing else: none of them keeps links in its data as this
    system configures them (Zigbee2MQTT's ``log/current`` link exists only with
    ``advanced.log_symlink_current``, which the template leaves off, and points at a sibling
    log directory). ``backup`` leaves out any link that breaks the rule, so every archive it
    writes can be restored.
    """
    if not target or target.startswith("/"):
        return False
    return ".." not in PurePosixPath(target).parts


def check_member(member: tarfile.TarInfo, prefix: str = "") -> PurePosixPath:
    """The path of ``member`` below ``prefix``, refusing what could escape the target by itself.

    Only directories, regular files and symbolic links are accepted. A link must be relative and
    its target, taken from the link's own directory, must stay inside. ``check_members`` adds
    the checks that need the whole archive.
    """
    path = PurePosixPath(member.name)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise UnsafeArchive(member.name, msg("archive.leaves"))
    if prefix:
        try:
            path = path.relative_to(prefix)
        except ValueError as error:
            raise UnsafeArchive(member.name, msg("archive.not_below", prefix=prefix)) from error
    if not (member.isdir() or member.isreg() or member.issym()):
        raise UnsafeArchive(member.name, msg("archive.kind"))
    if member.issym() and not safe_link_target(member.linkname):
        raise UnsafeArchive(
            member.name,
            msg("archive.bad_link", target=repr(member.linkname)),
        )
    return path


def check_members(
    members: list[tarfile.TarInfo], prefix: str = ""
) -> list[tuple[PurePosixPath, tarfile.TarInfo]]:
    """Check a whole archive: every member by itself, no path twice, and nothing below a path
    that the archive makes a symbolic link (a member written through a link could land
    anywhere)."""
    checked = [(check_member(member, prefix), member) for member in members]
    seen: set[PurePosixPath] = set()
    links: set[PurePosixPath] = set()
    for path, member in checked:
        if path in seen and path != PurePosixPath("."):
            raise UnsafeArchive(member.name, msg("archive.twice"))
        seen.add(path)
        if member.issym():
            links.add(path)
    for path, member in checked:
        for parent in path.parents:
            if parent in links:
                raise UnsafeArchive(member.name, msg("archive.below_link", parent=parent))
    return checked


RESERVED = (f".cave/{OPS_DIR}", ".cave/lock", ".cave/update")
"""No state link may point at or below these, nor at a directory that contains them (``.cave``,
the state directory itself): the commands' own records, snapshots and lock, and the directories
Home Assistant and the update exchange files in."""


def touches_reserved(lands: PurePosixPath, reserved: tuple[str, ...] = RESERVED) -> str | None:
    """The reserved path that a link landing on ``lands`` (relative to the state) would expose."""
    for place in reserved:
        reserved_path = PurePosixPath(place)
        if (
            lands == reserved_path
            or reserved_path in lands.parents
            or lands in reserved_path.parents
        ):
            return place
    return None


Owners = Callable[[tarfile.TarInfo], tuple[int, int]]


def _inside(path: Path, root: Path) -> bool:
    real, top = os.path.realpath(path), os.path.realpath(root)
    return real == top or real.startswith(top + os.sep)


def extract(
    archive: tarfile.TarFile,
    members: list[tarfile.TarInfo],
    target: Path,
    owners: Owners | None = None,
    reserved: tuple[str, ...] = (),
) -> None:
    """Extract ``members`` (whose names are relative to ``target``, an empty directory) with
    their modes, times and, as root, owners (``owners(member)`` maps them, for example from the
    old server's service user to this one's).

    Modes keep only the permission bits: an archive cannot plant a setuid or setgid file. No
    link may point at or below a path in ``reserved``.

    Nothing can be written outside ``target``: the archive is checked as a whole first; files
    are created new and never through a link; every parent directory is checked to resolve
    inside ``target``; links are created last, so nothing is written through them, and each must
    resolve inside ``target`` as well.
    """
    checked = check_members(members)
    owner_of = owners or (lambda member: (member.uid, member.gid))
    directories: list[tuple[Path, tarfile.TarInfo]] = []
    links: list[tuple[Path, tarfile.TarInfo]] = []
    for relative, member in checked:
        if relative == PurePosixPath("."):
            continue
        path = target / relative
        if member.issym():
            links.append((path, member))
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if not _inside(path.parent, target):
            raise UnsafeArchive(member.name, msg("archive.resolves_outside"))
        if member.isdir():
            if path.is_symlink():
                raise UnsafeArchive(member.name, msg("archive.link_in_way"))
            path.mkdir(mode=0o700, exist_ok=True)
            directories.append((path, member))
            continue
        source = archive.extractfile(member)
        if source is None:
            raise UnsafeArchive(member.name, msg("archive.no_content"))
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with source, os.fdopen(os.open(path, flags, 0o600), "wb") as handle:
            shutil.copyfileobj(source, handle)
        if is_root():
            os.lchown(path, *owner_of(member))
        os.chmod(path, member.mode & 0o777)
        os.utime(path, (member.mtime, member.mtime))
    for path, member in links:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not _inside(path.parent, target):
            raise UnsafeArchive(member.name, msg("archive.resolves_outside"))
        os.symlink(member.linkname, path)
        if is_root():
            os.lchown(path, *owner_of(member))
    # Once the whole tree exists, every link in it must resolve inside it. (The rule above
    # already guarantees this; checking the finished tree does not depend on that reasoning.)
    for current, dirs, files in os.walk(target):
        for name in (*dirs, *files):
            path = Path(current) / name
            if not path.is_symlink():
                continue
            if not _inside(path, target):
                raise UnsafeArchive(
                    str(path.relative_to(target)),
                    msg("archive.outside", target=os.path.realpath(path)),
                )
            real = Path(os.path.realpath(path)).relative_to(os.path.realpath(target))
            lands = PurePosixPath(real.as_posix())
            place = touches_reserved(lands, reserved)
            if place is not None:
                raise UnsafeArchive(
                    str(path.relative_to(target)),
                    msg("archive.reserved", place=place),
                )
    for path, member in reversed(directories):
        if is_root():
            os.chown(path, *owner_of(member))
        os.chmod(path, member.mode & 0o777)
        os.utime(path, (member.mtime, member.mtime))


def walk_entries(data: Path, entries: list[str]) -> Iterator[Path]:
    """Every path below the given state entries, parents before children, sorted."""
    for entry in entries:
        top = data / entry
        yield top
        if top.is_dir() and not top.is_symlink():
            for current, dirs, files in os.walk(top):
                dirs.sort()
                for name in sorted([*dirs, *files]):
                    yield Path(current) / name
