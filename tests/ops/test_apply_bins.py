"""``cave apply``, ``status`` and "Healthy" with ``cave/bins.yaml`` and its calendar (concept
sections 4.4, 4.5 and 21), all through the table of the optional integrations.

The validator that ``apply`` runs in a container runs here as a process of its own, with the
same arguments and standard input. It is the integration's code, which needs Home Assistant to be
importable, so on the server's Python (3.11, without it) these tests are skipped.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from cave_ops.health import check_health
from cave_ops.paths import Paths

pytest.importorskip("homeassistant")

from tests.cave_bins import calendars as c

CONTAINER = ["docker", "compose", "run"]
MODULE = "custom_components.cave_bins.validate"
ROOT = Path(__file__).parents[2]
MAX_BYTES = 2 * 1024 * 1024  # of a calendar, concept section 21.2
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
TODAY = dt.date.today()


# The validator with its clock on a day of the test's choosing.
ON_A_DAY = """
import datetime, sys
from custom_components.cave_bins import validate

class Clock(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime.datetime.fromisoformat("{day}T12:00:00").replace(tzinfo=tz)

validate.datetime = Clock
sys.exit(validate.main(sys.argv[1:]))
"""


class Container:
    """The one-off containers of ``apply``: the bins' validator run for real, the others
    answering success."""

    paths: Paths

    def __init__(self) -> None:
        self.said: list[str] = []
        self.modes: list[int] = []
        """The mode of each copy of bins.yaml a container was given to judge."""
        self.generator: tuple[str, ...] = ()
        self.today: dt.date | None = None
        """The day the validator sees, when it is not today."""

    def host(self, argument: str) -> str:
        if not argument.startswith("/config/"):
            return argument
        return str(self.paths.ha_config / Path(argument).relative_to("/config"))

    def __call__(self, call) -> str:
        if "/cave/tools/render_dashboard.py" in call.args:
            self.generator = call.args
            self.paths.dashboard.write_text("# generated\n")
        if MODULE not in call.args:
            return ""
        arguments = [self.host(arg) for arg in call.args[call.args.index(MODULE) + 1 :]]
        if ".validating-" in arguments[0]:
            self.modes.append(stat.S_IMODE(Path(arguments[0]).stat().st_mode))
        command = ["-m", MODULE]
        if self.today is not None:
            command = ["-c", ON_A_DAY.format(day=self.today.isoformat())]
        done = subprocess.run(
            [sys.executable, *command, *arguments],
            cwd=ROOT,
            input=call.input_text or "",
            capture_output=True,
            text=True,
            timeout=120,
        )
        output = done.stdout + done.stderr
        assert done.returncode == 0 or "--calendar" not in arguments, output
        self.said.append(output)
        return output if done.returncode == 0 else ""


@pytest.fixture
def home(ctx, run_cave, fake_runner, fake_ha, write_token, monkeypatch, container):
    assert run_cave("init").code == 0
    write_token()
    for domain in ("cave_heating", "cave_bins"):
        fake_ha.services[domain] = ["reload"]
    monkeypatch.setenv("TZ", "Europe/Berlin")
    ctx.paths.heating.write_text(HEATING)
    ctx.paths.edited("bins").write_text(c.CONFIG)
    fake_runner.on(CONTAINER, out=container)
    container.paths = ctx.paths
    return ctx.paths


@pytest.fixture
def container() -> Container:
    return Container()


def put(path: Path, content: bytes, mode: int = 0o600) -> None:
    path.write_bytes(content)
    path.chmod(mode)


def dates(paths) -> dict[str, list[str]]:
    return json.loads(paths.bins_dates.read_text())["bins"]


def everything_written(paths, fake_runner, journal, *outputs: str) -> dict[str, str]:
    """Every place of rule T7 that ``apply`` can write to, but the calendar itself."""
    places = {
        str(path): path.read_bytes().decode("utf-8", "replace")
        for path in paths.data.rglob("*")
        if path.is_file() and not path.is_symlink() and path != paths.bins_calendar
    }
    places["output"] = "\n".join(outputs)
    places["journal"] = "\n".join(journal)
    places["arguments"] = "\n".join(
        " ".join([*call.args, *(call.env or {}).values()]) for call in fake_runner.calls
    )
    return places


def holding_the_address(places: dict[str, str]) -> list[str]:
    return [name for name, text in places.items() if any(part in text for part in c.ADDRESS_PARTS)]


def test_a_calendar_is_taken_and_nothing_of_the_address_is_kept(
    home, run_cave, fake_runner, fake_ha, journal, caplog, container
):
    caplog.set_level("DEBUG")
    put(home.bins_calendar, c.usual(TODAY))

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert "The calendar holds:" in result.out
    assert f"  paper: 10 dates, {TODAY + dt.timedelta(days=1)} to " in result.out
    assert "  garden: no date (seasonal)" in result.out
    assert dates(home)["paper"][0] == (TODAY + dt.timedelta(days=1)).isoformat()
    assert set(dates(home)) == {"paper", "organic", "residual"}
    assert home.applied("bins").read_text() == c.CONFIG
    assert "/config/cave/.applied/bins.yaml" in container.generator
    assert ("cave_bins", "reload", {}) in fake_ha.service_calls
    assert "Applied bins:    updated" in result.out
    places = everything_written(home, fake_runner, journal, result.out, result.err, caplog.text)
    assert str(home.bins_dates) in places
    assert holding_the_address(places) == []
    # The search finds an address planted in each place.
    for name in places:
        assert holding_the_address(places | {name: f"x {c.STREET} x"}) == [name]
    # The calendar goes in on standard input, never as an argument.
    (call,) = [call for call in fake_runner.calls if "--calendar" in call.args]
    assert base64.b64decode(call.input_text) == c.usual(TODAY)


def test_the_dates_are_drawn_and_a_second_apply_changes_nothing(home, run_cave, fake_runner):
    put(home.bins_calendar, c.usual(TODAY))
    assert run_cave("apply").code == 0
    before = home.bins_dates.stat().st_mtime_ns
    result = run_cave("apply")
    assert "Applied bins:    unchanged" in result.out
    assert home.bins_dates.stat().st_mtime_ns == before
    generator = [call.args for call in fake_runner.calls if "--bins" in call.args]
    assert generator[-1][generator[-1].index("--bins") + 1] == "/config/cave/.applied/bins.yaml"


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o700])
def test_a_wider_mode_of_the_calendar_is_tightened(home, run_cave, mode):
    put(home.bins_calendar, c.usual(TODAY), mode)
    result = run_cave("apply")
    assert stat.S_IMODE(home.bins_calendar.stat().st_mode) == 0o600
    assert "its mode is now 0600" in result.out


def good(today: dt.date = TODAY) -> bytes:
    return c.usual(today)


BAD = {
    "lacks a bin": c.plain({"Paper": [TODAY + dt.timedelta(days=3)]}),
    "past only": c.usual(TODAY - dt.timedelta(days=800)),
    "empty": b"",
    "a web page": f"<!DOCTYPE html><p>{c.ADDRESS}</p>".encode(),
    "cut off": good()[:-200],
    "not UTF-8": good().replace(b"VERSION:2.0", b"X:\xff " + c.STREET.encode()),
    "too large": good() + b" " * MAX_BYTES,
    "too many entries": c.calendar(*(c.event(TODAY, "Paper") for _ in range(2001))),
    "a long line": good().replace(b"VERSION:2.0", b"X:" + c.STREET.encode() * 1000),
}


@pytest.mark.parametrize("name", [*BAD, "a link", "a directory"])
def test_a_bad_calendar_warns_keeps_the_dates_and_applies_the_rest(
    home, run_cave, fake_runner, journal, caplog, name, tmp_path
):
    caplog.set_level("DEBUG")
    put(home.bins_calendar, good())
    assert run_cave("apply").code == 0
    kept = home.bins_dates.read_bytes()
    home.heating.write_text(
        HEATING + "  - id: hall\n    name: Hall\n    trvs:\n      - entity: climate.b\n"
    )
    home.bins_calendar.unlink()
    if name == "a link":
        elsewhere = tmp_path / "elsewhere.ics"
        elsewhere.write_bytes(good())
        home.bins_calendar.symlink_to(elsewhere)
    elif name == "a directory":
        home.bins_calendar.mkdir()
    else:
        put(home.bins_calendar, BAD[name])

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert "The dates stay as they were" in result.err
    assert home.bins_dates.read_bytes() == kept
    assert "hall" in home.heating_applied.read_text()
    places = everything_written(home, fake_runner, journal, result.out, result.err, caplog.text)
    if name == "a link":
        assert os.path.islink(home.bins_calendar)
    assert holding_the_address(places) == []


def test_a_broken_bins_yaml_changes_nothing_and_quotes_nothing(
    home, run_cave, fake_runner, journal, caplog
):
    put(home.bins_calendar, good())
    home.edited("bins").write_text(f"version: 1\nbins: [{c.STREET}\n")
    fake_runner.on(
        CONTAINER,
        sequence=[(0, "", ""), (1, "", "the file is not valid YAML (line 3, column 1)\n")],
    )
    result = run_cave("apply")
    assert result.code == 1
    assert not home.applied("bins").exists()
    assert not home.bins_dates.exists()
    places = everything_written(home, fake_runner, journal, result.out, result.err, caplog.text)
    del places[str(home.edited("bins"))]  # the person's own file
    assert holding_the_address(places) == []


def test_without_a_calendar_a_changed_file_says_that_it_is_needed(home, run_cave):
    said = "a changed `match` or a new bin needs the calendar again"
    assert said in run_cave("apply").out
    assert not home.bins_dates.exists()
    assert said not in run_cave("apply").out
    put(home.bins_calendar, good())
    assert run_cave("apply").code == 0
    kept = home.bins_dates.read_bytes()
    home.bins_calendar.unlink()
    assert said not in run_cave("apply").out
    home.edited("bins").write_text(c.CONFIG.replace("name: paper", "name: Paper"))
    assert said in run_cave("apply").out
    assert home.bins_dates.read_bytes() == kept


def test_a_corrected_match_gives_the_bin_its_dates_with_the_same_calendar(home, run_cave):
    put(home.bins_calendar, good())
    home.edited("bins").write_text(
        c.CONFIG.replace("match: Paper", "match: Papier\n    seasonal: true")
    )
    result = run_cave("apply")
    assert "paper: no date" in result.out
    assert "paper" not in dates(home)
    # Its entries are told by their dates, never their words.
    assert f"  {TODAY + dt.timedelta(days=1)}\n" in result.out
    assert "Paper" not in result.out
    home.edited("bins").write_text(c.CONFIG)
    assert "Applied bins:    updated" in run_cave("apply").out
    assert "paper" in dates(home)


@pytest.mark.parametrize(
    "correction",
    [
        ("match: Residual\n", "match: Residual waste\n"),
        ("- New calendar\n", "- New calendar\n  - Residual trees\n"),
    ],
)
def test_a_corrected_file_drops_the_date_it_took_wrongly(home, run_cave, correction):
    wrong, right = correction
    day = lambda days: TODAY + dt.timedelta(days=days)  # noqa: E731
    put(
        home.bins_calendar,
        c.plain(
            {
                "Residual trees": [day(2)],
                "Paper": [day(4)],
                "Organic bin": [day(5)],
                "Residual waste": [day(9)],
            }
        ),
    )
    first = c.CONFIG.replace("match: Residual waste\n", "match: Residual\n")
    home.edited("bins").write_text(first)
    assert run_cave("apply").code == 0
    assert dates(home)["residual"] == [day(2).isoformat(), day(9).isoformat()]
    home.edited("bins").write_text(first.replace(wrong, right))
    assert run_cave("apply").code == 0
    assert dates(home)["residual"] == [day(9).isoformat()]


def test_a_later_calendar_keeps_the_dates_until_it_begins_and_one_ending_earlier_is_said(
    home, run_cave, fake_ha
):
    put(home.bins_calendar, good())
    assert run_cave("apply").code == 0
    later = TODAY + dt.timedelta(days=21)
    put(home.bins_calendar, c.usual(later, weeks=12))
    reloads = fake_ha.service_calls.count(("cave_bins", "reload", {}))
    result = run_cave("apply")
    # Only the dates changed, and Home Assistant is told.
    assert "Applied bins:    updated" in result.out
    assert fake_ha.service_calls.count(("cave_bins", "reload", {})) == reloads + 1
    assert "earlier than the dates before it" in result.out
    paper = dates(home)["paper"]
    assert paper[:2] == [
        (TODAY + dt.timedelta(days=1)).isoformat(),
        (later + dt.timedelta(days=1)).isoformat(),
    ]


def test_an_entry_far_ahead_is_reported_and_not_taken(home, run_cave):
    put(home.bins_calendar, good())
    assert run_cave("apply").code == 0
    kept = home.bins_dates.read_bytes()
    far = dt.date(2099, 1, 2)
    put(
        home.bins_calendar,
        good().replace(
            b"END:VCALENDAR", "\r\n".join([*c.event(far, "Paper"), "END:VCALENDAR"]).encode()
        ),
    )
    result = run_cave("apply")
    assert "  2099-01-02\n" in result.out
    assert home.bins_dates.read_bytes() == kept


def test_without_the_file_both_applied_files_are_removed(home, run_cave, fake_ha):
    put(home.bins_calendar, good())
    assert run_cave("apply").code == 0
    home.edited("bins").unlink()
    result = run_cave("apply")
    assert "Applied bins:    removed" in result.out
    assert not home.applied("bins").exists()
    assert not home.bins_dates.exists()


def test_a_home_without_bins_reads_no_calendar(home, run_cave, fake_runner):
    home.edited("bins").unlink()
    put(home.bins_calendar, good(), 0o644)
    assert run_cave("apply").code == 0
    assert not [call for call in fake_runner.calls if MODULE in call.args]
    assert stat.S_IMODE(home.bins_calendar.stat().st_mode) == 0o644


def test_the_check_of_a_release_reads_no_calendar(ctx, home, run_cave, fake_runner):
    from cave_ops.integrations import BINS

    put(home.bins_calendar, good())
    assert run_cave("apply").code == 0
    before = len(fake_runner.calls)
    home.bins_calendar.write_bytes(b"broken")
    result, _ = BINS.validation_result(ctx)
    assert result.ok
    (call,) = fake_runner.calls[before:]
    assert MODULE in call.args
    assert "--calendar" not in call.args
    assert call.input_text is None


@pytest.mark.parametrize(
    ("state", "said"),
    [
        ({"state": "2030-01-02", "attributes": {"last_date": "2030-09-30"}}, "until 2030-09-30"),
        ({"state": "unknown", "attributes": {"last_date": None}}, "no dates left"),
        ({"state": "unavailable", "attributes": {}}, "not ready"),
    ],
)
def test_status_says_until_when_the_dates_reach(home, run_cave, fake_runner, fake_ha, state, said):
    assert run_cave("apply").code == 0
    fake_ha.states["sensor.cave_bins"] = state
    fake_runner.on(["git"], out="v1\n")
    fake_runner.on(["docker"])
    (line,) = [line for line in run_cave("status").out.splitlines() if "bins.yaml" in line]
    assert said in line


def test_healthy_asks_for_cave_bins_only_with_its_applied_copy(
    ctx, fake_runner, fake_ha, write_token
):
    fake_runner.on(["docker", "compose", "config", "--services"], out="homeassistant\n")
    fake_runner.on(
        ["docker", "compose", "ps"],
        out='{"Service": "homeassistant", "State": "running", "Health": "healthy"}\n',
    )
    write_token()
    assert check_health(ctx).healthy
    ctx.paths.applied("bins").parent.mkdir(parents=True, exist_ok=True)
    ctx.paths.applied("bins").write_text(c.CONFIG)
    assert check_health(ctx).problems == (
        "Home Assistant has not set up cave_bins: it has no config entry of it",
    )
    fake_ha.components.append("cave_bins")
    assert check_health(ctx).healthy
    fake_ha.issues.add(("cave_bins", "applied_file_invalid"))
    assert not check_health(ctx).healthy


# --- the city's form (work package 81, step 2) ------------------------------------------------

URL = "https://kalender.quellbrunn.example/WasteManagement/Servlet"
FORM = f"form:\n  kind: athos\n  url: {URL}\n  street: {c.STREET}\n  house_number: 47qz9\n"
WITH_FORM = c.CONFIG + FORM
FORM_PARTS = (*c.ADDRESS_PARTS, "quellbrunn", "WasteManagement/Servlet")


def mark(paths) -> str | None:
    return json.loads(paths.bins_dates.read_text()).get("mark")


def modes(paths) -> list[int]:
    return [stat.S_IMODE(p.stat().st_mode) for p in (paths.edited("bins"), paths.applied("bins"))]


def holding_the_form(places: dict[str, str]) -> list[str]:
    return [
        name
        for name, text in places.items()
        if any(part.lower() in text.lower() for part in FORM_PARTS)
    ]


def places_but_the_yaml(paths, fake_runner, journal, *outputs: str) -> dict[str, str]:
    places = everything_written(paths, fake_runner, journal, *outputs)
    # The file and its applied copy are where the address is kept.
    del places[str(paths.edited("bins"))]
    places.pop(str(paths.applied("bins")), None)
    return places


def test_the_address_is_only_in_files_of_mode_0600(
    home, run_cave, fake_runner, journal, caplog, container
):
    caplog.set_level("DEBUG")
    home.edited("bins").write_text(WITH_FORM)
    home.edited("bins").chmod(0o644)
    put(home.bins_calendar, good())

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert modes(home) == [0o600, 0o600]
    assert set(container.modes) == {0o600}
    assert "its mode is now 0600" in result.out
    places = places_but_the_yaml(home, fake_runner, journal, result.out, result.err, caplog.text)
    assert holding_the_form(places) == []
    for name in places:
        assert holding_the_form(places | {name: f"x {c.STREET} x"}) == [name]
    # A copy that others may read, as an earlier release wrote it, is tightened.
    home.applied("bins").chmod(0o644)
    assert run_cave("apply").code == 0
    assert modes(home) == [0o600, 0o600]


def test_the_mark_is_new_when_what_the_city_is_asked_changes(home, run_cave, fake_ha):
    home.edited("bins").write_text(WITH_FORM)
    assert run_cave("apply").code == 0
    first = mark(home)
    assert first is not None
    assert len(first) == 32
    marks = [first]

    def apply(text: str) -> str | None:
        home.edited("bins").write_text(text)
        result = run_cave("apply")
        assert result.code == 0, result.err
        return mark(home)

    # Nothing changed, and then only what does not decide what is asked or counts.
    assert apply(WITH_FORM) == first
    assert apply(WITH_FORM + 'time: "18:00"\n') == first
    assert apply(WITH_FORM.replace("name: paper", "name: Paper")) == first
    changed = [
        WITH_FORM.replace(c.STREET, "Zeisigweg"),
        WITH_FORM.replace("  - New calendar\n", "  - New calendar\n  - x\n"),
        WITH_FORM.replace("match: Paper", "match: [Paper, Papier]"),
        WITH_FORM.replace("id: residual", "id: rest"),
        WITH_FORM.replace("seasonal: true", "seasonal: false\n"),
    ]
    home.bins_calendar.unlink(missing_ok=True)
    for text in changed:
        marks.append(apply(text))
    assert None not in marks
    assert len(set(marks)) == len(marks)
    assert ("cave_bins", "reload", {}) in fake_ha.service_calls
    # Without form there is no mark, and put back there is a new one.
    assert apply(c.CONFIG) is None
    again = apply(WITH_FORM)
    assert again is not None
    assert again not in marks
    # Taken out altogether and put back: a new mark too.
    home.edited("bins").unlink()
    assert run_cave("apply").code == 0
    assert apply(WITH_FORM) not in [*marks, again]


def test_a_calendar_by_hand_keeps_the_mark_and_no_calendar_is_asked_for(home, run_cave):
    home.edited("bins").write_text(WITH_FORM)
    result = run_cave("apply")
    assert "the server fetches the dates from the city's form" in result.out
    assert "needs the calendar again" not in result.out
    first = mark(home)
    put(home.bins_calendar, good())
    assert run_cave("apply").code == 0
    assert mark(home) == first
    assert "paper" in dates(home)
    before = home.bins_dates.read_bytes()
    assert "Applied bins:    unchanged" in run_cave("apply").out
    assert home.bins_dates.read_bytes() == before


def test_a_home_without_form_has_no_mark(home, run_cave):
    put(home.bins_calendar, good())
    assert run_cave("apply").code == 0
    assert mark(home) is None
    assert set(json.loads(home.bins_dates.read_text())) == {"bins", "version"}


@pytest.mark.parametrize(
    "broken",
    [
        f"form:\n  {c.STREET.lower()}: 1\n",
        f"form:\n  kind: athos\n  url: http://quellbrunn.example/x\n  street: {c.STREET}\n",
        f"form: [{c.STREET}\n",
    ],
)
def test_a_broken_form_is_refused_and_quotes_nothing(
    home, run_cave, fake_runner, journal, caplog, tmp_path, broken
):
    caplog.set_level("DEBUG")
    home.edited("bins").write_text(c.CONFIG + broken)
    # What the real validator says about it, answered to apply's run of it.
    judged = subprocess.run(
        [sys.executable, "-m", MODULE, str(home.edited("bins"))],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert judged.returncode == 1
    fake_runner.on(CONTAINER, sequence=[(0, "", ""), (1, "", judged.stderr)])
    result = run_cave("apply")
    assert result.code == 1
    assert not home.applied("bins").exists()
    assert "not valid" in result.err
    places = places_but_the_yaml(home, fake_runner, journal, result.out, result.err, caplog.text)
    assert holding_the_form(places) == []


def test_a_bad_calendar_in_a_home_with_form_lets_nothing_out(
    home, run_cave, fake_runner, journal, caplog
):
    caplog.set_level("DEBUG")
    home.edited("bins").write_text(WITH_FORM)
    put(home.bins_calendar, BAD["a web page"])
    result = run_cave("apply")
    assert result.code == 0
    assert mark(home) is not None
    places = places_but_the_yaml(home, fake_runner, journal, result.out, result.err, caplog.text)
    assert holding_the_form(places) == []


@pytest.mark.parametrize(
    ("attributes", "said"),
    [
        ({"problem": "street_unknown"}, "the city's form: the street is not in its list"),
        ({"problem": "something new"}, "the city's form: failed"),
        ({"unknown_entries": 2}, "entries ahead that fit no bin: 2"),
        ({"problem": None, "unknown_entries": 0}, "until 2030-09-30"),
    ],
)
def test_status_says_how_asking_the_form_went(
    home, run_cave, fake_runner, fake_ha, attributes, said
):
    assert run_cave("apply").code == 0
    fake_ha.states["sensor.cave_bins"] = {
        "state": "2030-01-02",
        "attributes": {"last_date": "2030-09-30", **attributes},
    }
    fake_runner.on(["git"], out="v1\n")
    fake_runner.on(["docker"])
    (line,) = [line for line in run_cave("status").out.splitlines() if "bins.yaml" in line]
    assert said in line
    if not any(attributes.values()):
        assert line.endswith("until 2030-09-30")


def later_calendar() -> tuple[bytes, bytes]:
    """A calendar, and the next one, which begins three weeks later."""
    return c.usual(TODAY, weeks=12), c.usual(TODAY + dt.timedelta(days=21))


def test_with_form_the_passing_of_days_does_not_change_the_dates_file(
    home, run_cave, fake_runner, container
):
    home.edited("bins").write_text(WITH_FORM)
    first, later = later_calendar()
    for calendar in (first, later):
        put(home.bins_calendar, calendar)
        assert run_cave("apply").code == 0
    written = home.bins_dates.read_bytes()
    # The calendar's own dates only: merging is the integration's (rule T8).
    assert dates(home)["paper"][0] == (TODAY + dt.timedelta(days=22)).isoformat()
    for passed in (1, 10, 30):
        container.today = TODAY + dt.timedelta(days=passed)
        result = run_cave("apply")
        assert result.code == 0, result.err
        assert "Applied bins:    unchanged" in result.out
        assert home.bins_dates.read_bytes() == written


def test_switching_form_on_and_off_keeps_the_dates_before_the_calendar(home, run_cave, container):
    first, later = later_calendar()
    for calendar in (first, later):
        put(home.bins_calendar, calendar)
        assert run_cave("apply").code == 0
    merged = dates(home)
    assert merged["paper"][0] == (TODAY + dt.timedelta(days=1)).isoformat()
    # On: the file says the same from the calendar's first date on, so it stays, on any day.
    home.edited("bins").write_text(WITH_FORM)
    assert run_cave("apply").code == 0
    container.today = TODAY + dt.timedelta(days=10)
    assert run_cave("apply").code == 0
    assert dates(home) == merged
    # A new calendar with form holds its own dates only.
    put(home.bins_calendar, c.usual(TODAY + dt.timedelta(days=35)))
    assert run_cave("apply").code == 0
    own = dates(home)
    assert own["paper"][0] == (TODAY + dt.timedelta(days=36)).isoformat()
    # Off: the file is the truth again and keeps what it holds.
    home.edited("bins").write_text(c.CONFIG)
    assert run_cave("apply").code == 0
    assert mark(home) is None
    assert dates(home) == own
