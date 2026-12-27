"""Which of ``cave``'s messages may wait for the daily summary (work package 100, step 2): a plain
success of the night alone. A warning, a remark, a failure or a message in doubt comes at once."""

from __future__ import annotations

import re
from string import Formatter

import pytest

from cave_ops.commands import _places, update
from cave_ops.notify import BACKUP_WAITS, INSTALLED_WAITS, can_wait, notify
from cave_ops.texts import ENGLISH, TEXTS, Text, join, msg, when, word

from .test_backup import backups  # noqa: F401  (backups is a fixture)
from .test_update import NEW

# Every key of these groups is in one of the two lists of its group: a new one must be classed.
BACKUP = {
    True: {"backup.written", "backup.pruned", "backup.copied", "backup.same_directory"},
    False: {
        "backup.update_interrupted",
        "backup.restore_interrupted",
        "backup.busy",
        "backup.failed",
        "backup.failed_after_room",
        "backup.unreadable",
        "backup.override_left_out",
        "backup.links_left_out",
        "backup.room_deleted",
        "backup.room_recent",
        "backup.room_held",
        "backup.none_whole",
        "backup.no_room",
        "backup.disk_full",
        "backup.not_whole",
        "backup.copy_no_room",
        "backup.copy_damaged",
        "backup.same_disk",
        "backup.no_copy_dir",
        "backup.copy_failed",
        "backup.keep_invalid",
        "backup.weeks_invalid",
        "backup.months_invalid",
        "backup.env_irregular",
    },
}
UPDATE = {
    True: {
        "installed.head",
        "installed.snapshot",
        "installed.nothing_restarted",
        "installed.some_restarted",
    },
    # A repair, and an install with something not in order, are told at once.
    False: {"installed.head_heating", "installed.head_repaired"}
    | {key for key in TEXTS if key.startswith("update.")},
}


def made(key: str) -> Text:
    names = {name for _, name, _, _ in Formatter().parse(TEXTS[key][ENGLISH]) if name}
    return msg(key, **dict.fromkeys(names, 1))


def sent(fake_ha):
    return [data for domain, _, data in fake_ha.service_calls if domain == "script"]


def test_every_key_of_a_backup_and_of_an_update_is_classed():
    keys = {key for key in TEXTS if key.startswith("backup.")}
    assert keys == BACKUP[True] | BACKUP[False]
    assert not BACKUP[True] & BACKUP[False]
    installed = {key for key in TEXTS if key.startswith("installed.")}
    assert installed == {key for key in UPDATE[True] | UPDATE[False] if key in installed}
    assert UPDATE[True] <= installed
    assert not UPDATE[True] & UPDATE[False]
    assert BACKUP[True] == BACKUP_WAITS
    assert UPDATE[True] == INSTALLED_WAITS


@pytest.mark.parametrize("key", sorted(BACKUP[True] | BACKUP[False]))
def test_each_key_of_a_backups_message(key):
    message = join([made("backup.written"), made(key), "."])

    assert can_wait(message, BACKUP_WAITS) is (key in BACKUP[True])


@pytest.mark.parametrize("key", sorted(UPDATE[False]))
def test_each_remark_of_an_update(key):
    message = join([msg("installed.snapshot", head=made("installed.head"), snapshot="s"),
                    made(key)])  # fmt: skip

    assert not can_wait(message, INSTALLED_WAITS)


@pytest.mark.parametrize(
    "part",
    [
        "; something no table knows",
        Text(lambda language: "made by hand"),
        word("phase", "switching"),
        when("2030-01-07T02:30:00+00:00"),
        join([made("backup.written"), "and a remark"]),
        msg("backup.pruned", removed=made("backup.failed"), left=1),
    ],
)
def test_a_part_in_doubt_comes_at_once(part):
    assert not can_wait(join([made("backup.written"), part]), BACKUP_WAITS)


@pytest.mark.parametrize("waits", [BACKUP_WAITS, INSTALLED_WAITS])
def test_a_plain_string_comes_at_once_and_breaks_nothing(waits):
    """mypy refuses one; should one come all the same, the report still goes out."""
    assert can_wait("The update failed.", waits) is False


def test_no_message_that_can_wait_says_today_or_tomorrow():
    a_day = re.compile(r"\b(today|tomorrow|tonight|heute|morgen)\b", re.IGNORECASE)
    for key in BACKUP_WAITS | INSTALLED_WAITS:
        assert not any(a_day.search(text) for text in TEXTS[key].values()), key


def test_the_field_never_reaches_a_service_that_refuses_it(ctx, fake_ha, write_token):
    fake_ha.services["script"] = []

    assert notify(ctx, msg("title.backup"), made("backup.written"), later=True).delivered

    [(domain, _, data)] = fake_ha.service_calls
    assert domain == "persistent_notification"
    assert set(data) == {"title", "message"}


def test_a_home_assistant_that_refuses_is_as_before(ctx, fake_ha, write_token, journal):
    fake_ha.down = True

    result = notify(ctx, msg("title.backup"), made("backup.written"), later=True)

    assert not result.delivered
    assert len(journal) == 1


# -------------------------------------------------------------------------- through the commands
def test_a_plain_backup_waits(server, run_cave, backups, fake_ha):  # noqa: F811
    assert run_cave("backup").code == 0

    [data] = sent(fake_ha)
    assert data["later"] is True


@pytest.mark.parametrize(("own_disk", "waits"), [(False, True), (True, False)])
def test_a_backup_with_a_copy(
    server,
    run_cave,
    backups,  # noqa: F811
    ctx,
    tmp_path,
    fake_ha,
    monkeypatch,
    own_disk,
    waits,
):
    (tmp_path / "nas").mkdir()
    ctx.env["CAVE_BACKUP_COPY_TO"] = str(tmp_path / "nas")
    monkeypatch.setattr(_places, "on_own_disk", lambda *_: own_disk)

    # The exit status is 0 both times: the warning is in the text alone.
    assert run_cave("backup").code == 0

    [data] = sent(fake_ha)
    assert data.get("later", False) is waits


def test_a_failed_backup_comes_at_once(server, run_cave, backups, ctx, fake_ha):  # noqa: F811
    ctx.env["CAVE_BACKUP_KEEP"] = "0"

    assert run_cave("backup").code == 1

    [data] = sent(fake_ha)
    assert "later" not in data


def test_an_installed_update_waits(server, run_cave, fake_ha):
    server.release(NEW)

    assert run_cave("update").code == 0

    [data] = sent(fake_ha)
    assert data["message"].startswith(f"Installed {NEW}")
    assert data["later"] is True


@pytest.mark.parametrize("trouble", ["a note", "an unwritten record"])
def test_an_installed_update_with_a_remark_comes_at_once(
    server, run_cave, fake_ha, monkeypatch, trouble
):
    server.release(NEW)
    if trouble == "a note":
        switch = update._Update.switch

        def noted(self, *args):
            self.notes.append(msg("way_back.left", files="a"))
            return switch(self, *args)

        monkeypatch.setattr(update._Update, "switch", noted)
    else:
        monkeypatch.setattr(update._Update, "save_quietly", lambda self: False)

    assert run_cave("update").code == 0

    [data] = sent(fake_ha)
    assert data["message"].startswith(f"Installed {NEW}")
    assert "later" not in data


def test_a_rolled_back_update_comes_at_once(server, run_cave, fake_ha):
    server.release(NEW)
    server.stack.unhealthy.add(NEW)

    assert run_cave("update").code == 2

    [data] = sent(fake_ha)
    assert "later" not in data


def test_a_refused_update_comes_at_once(server, run_cave, fake_ha):
    server.release(NEW)
    (server.root / "compose.yaml").write_text("changed: here\n")

    assert run_cave("update").code != 0

    [data] = sent(fake_ha)
    assert "later" not in data
