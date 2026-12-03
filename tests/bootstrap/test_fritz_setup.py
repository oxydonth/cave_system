"""The two FRITZ! integrations in ``tools/bootstrap.py``: every state an entry can be in.

Heating needs FRITZ!SmartHome; FRITZ!Box Tools gives presence only. So a failure of FRITZ!Box
Tools is a warning (exit status 3 to 7 or 9, which ``cave bootstrap`` turns into 0 with a last
line that says why), and a failure of FRITZ!SmartHome an error (exit status 8). Neither costs the
steps that do not depend on it: the schedules exist and onboarding's integrations are gone all
the same.

For each integration, each state is run twice, because the second run is where an earlier fix
went wrong (an entry that exists was taken for set up):

| State of the entry | First run | Second run |
|---|---|---|
| absent, the flow fails | warning or error, no flow left open | the flow is tried again |
| absent, created and loads | set up | unchanged |
| absent, created and does not load | warning or error | the same, no second entry |
| exists and loaded | unchanged | unchanged |
| exists and not loaded | waited for, then warning or error | the same; nothing removed |
| exists and not loaded, loads while waited for | set up | unchanged |
| exists and disabled | warning or error at once | the same |
| discovered by Home Assistant and ignored | warning or error at once, no flow | the same |
| absent, a flow step too slow | warning or error, no flow left open | the same, tried again |
| absent, discovered by Home Assistant | set up once, the discovery removed | unchanged |

The FRITZ!Box behind the flows is the ``fritz_box`` fixture (``conftest.py``): the client libraries'
calls replaced, Home Assistant's own config flows real.
"""

from __future__ import annotations

import asyncio
import socket
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import requests
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from cave_ops.commands import bootstrap as cave_bootstrap
from tools.bootstrap import (
    EXIT_SMARTHOME,
    FRITZ_GUIDE,
    PRESENCE_FLOW,
    PRESENCE_IGNORED,
    PRESENCE_MISSING,
    PRESENCE_NOT_LOADED,
    PRESENCE_REFUSED,
    PRESENCE_UNREACHABLE,
    PRESENCE_UPNP,
    Login,
)

Home = Any  # tests/bootstrap/conftest.py: Home
FRITZ_PASSWORD = "fritz-pass-for-tests"
FRITZ = {"fritz_host": "192.168.178.1", "fritz": Login("cave", FRITZ_PASSWORD), "entry_timeout": 1}
TOOLS_HOST = "192.168.178.1"
SMARTHOME_URL = "http://192.168.178.1"


# ------------------------------------------------------------------------------------- helpers
def schedules(home: Home) -> list[str]:
    registry = er.async_get(home.hass)
    return sorted(e.entity_id for e in registry.entities.values() if e.domain == "schedule")


def assert_everything_else_done(home: Home) -> None:
    """What does not depend on the FRITZ!Box: schedules, onboarding's integrations, no flow."""
    hass = home.hass
    assert schedules(home) == ["schedule.bad_heizplan", "schedule.living_room_heating"]
    for domain in ("radio_browser", "google_translate", "shopping_list"):
        assert hass.config_entries.async_entries(domain) == []
    assert len(hass.config_entries.async_entries("mqtt")) == 1
    assert hass.config_entries.flow.async_progress() == []
    assert home.token_file.is_file()


def tools_flows(fritz_box: Any) -> int:
    """How often FRITZ!Box Tools' flow tried to connect to the box."""
    return int(fritz_box.tools.call_count)


def smarthome_flows(fritz_box: Any) -> int:
    return int(fritz_box.smarthome.call_count)


@contextmanager
def setup_fails(domain: str) -> Iterator[None]:
    """The integration's entries do not load: its set-up fails (state setup_error).

    Since Home Assistant 2026.11 a built-in integration says so by raising ConfigEntryError;
    returning False, as before, is itself reported as an error of the integration.
    """
    with patch(
        f"homeassistant.components.{domain}.async_setup_entry",
        AsyncMock(side_effect=ConfigEntryError("the test's set-up fails")),
    ):
        yield


def existing(home: Home, domain: str, state: ConfigEntryState, **kwargs: Any) -> MockConfigEntry:
    """An entry the owner made earlier, in ``state``."""
    data = (
        {"host": SMARTHOME_URL, "username": "cave", "password": FRITZ_PASSWORD, "verify_ssl": False}
        if domain == "fritzbox"
        else {"host": TOOLS_HOST, "username": "cave", "password": FRITZ_PASSWORD}
    )
    entry = MockConfigEntry(domain=domain, title="by hand", data=data, state=state, **kwargs)
    entry.add_to_hass(home.hass)
    return entry


def assert_presence_warning(run: Any, status: int) -> None:
    assert run.code == status, run.output
    assert "warning: FRITZ!Box Tools is not set up" in run.output
    assert PRESENCE_MISSING[status] in run.last_line
    assert "presence from the FRITZ!Box is not set up" in run.last_line
    assert FRITZ_GUIDE in run.last_line
    assert "looks again" in run.last_line
    assert "nothing to change" not in run.output
    assert FRITZ_PASSWORD not in run.output


def assert_smarthome_error(run: Any) -> None:
    assert run.code == EXIT_SMARTHOME, run.output
    assert run.last_line.startswith("bootstrap failed: everything else is done")
    assert "FRITZ!SmartHome is not set up" in run.last_line
    assert "tries again" in run.last_line
    # What to check in the box, besides Home Assistant's own words.
    assert "CAVE_FRITZ_HOST=192.168.178.1" in run.output
    assert "CAVE_FRITZ_USER" in run.output
    assert "permission Smart Home" in run.output
    assert "nothing to change" not in run.output
    assert FRITZ_PASSWORD not in run.output


# ------------------------------------------------------------------------ the tables agree
def test_cave_bootstrap_knows_every_exit_status_of_the_tool() -> None:
    assert cave_bootstrap.PRESENCE_MISSING == PRESENCE_MISSING
    assert cave_bootstrap.SMARTHOME_FAILED == EXIT_SMARTHOME
    assert cave_bootstrap.FRITZ_GUIDE == FRITZ_GUIDE
    assert EXIT_SMARTHOME not in PRESENCE_MISSING
    assert not {0, 1, 2} & set(PRESENCE_MISSING)


def test_cave_gives_the_tool_the_time_its_own_limits_add_up_to() -> None:
    """cave bootstrap and cave demo stop the tool after twice --timeout plus RUN_MARGIN. The margin
    is the worst path through the tool's flows and waits, from the tool's own limits, so that the
    tool never outlasts it in the middle of a flow and leaves it open."""
    import tools.bootstrap as tool

    assert tool.Settings.onboarding_wait == cave_bootstrap.ONBOARDING_WAIT
    assert cave_bootstrap.REQUEST_TIMEOUT == tool.REQUEST_TIMEOUT
    assert cave_bootstrap.FLOW_STEP_TIMEOUT == tool.FLOW_STEP_TIMEOUT
    assert cave_bootstrap.ENTRY_TIMEOUT == tool.ENTRY_TIMEOUT
    assert cave_bootstrap.RESOLVE_BUDGET == tool.RESOLVE_BUDGET
    # Every flow: its start, its steps, and the request that removes it when it fails. MQTT can
    # open with a menu (tests/bootstrap/test_bootstrap_tool.py), so it has two steps.
    flows = sum(
        tool.REQUEST_TIMEOUT + steps * tool.FLOW_STEP_TIMEOUT + tool.REQUEST_TIMEOUT
        for steps in (2, 1, 1, 1)  # MQTT, Met.no, FRITZ!SmartHome, FRITZ!Box Tools
    )
    # Met.no's options form, opened to read the entry's location and closed again unanswered
    # (tests/bootstrap/test_weather_setup.py).
    read = tool.REQUEST_TIMEOUT + tool.REQUEST_TIMEOUT
    # Each waits for its entry: MQTT, Met.no, FRITZ!SmartHome, FRITZ!Box Tools.
    entries = 4 * tool.ENTRY_TIMEOUT
    worst = tool.Settings.onboarding_wait + flows + read + entries + tool.RESOLVE_BUDGET
    assert worst + cave_bootstrap.CONTAINER_START == cave_bootstrap.RUN_MARGIN == 1900.0


# -------------------------------------------------------------------- FRITZ!Box Tools fails
TOOLS_FAILURES = {
    # FritzConnection itself fails: no TR-064 description (access for apps off, another address).
    "unreachable": PRESENCE_UNREACHABLE,
    # The first call that needs the login fails outside the flow's try: Home Assistant answers 500.
    "refused": PRESENCE_REFUSED,
    "upnp": PRESENCE_UPNP,
    "flow": PRESENCE_FLOW,
}


def break_tools(fritz_box: Any, how: str) -> None:
    from homeassistant.components.fritz import config_flow, const

    if how == "unreachable":
        fritz_box.tools.side_effect = config_flow.FritzConnectionException("no tr64desc.xml")
    elif how == "refused":
        auth_error = const.FRITZ_AUTH_EXCEPTIONS[0]
        fritz_box.tools.return_value.call_action.side_effect = auth_error("401 Unauthorized")
    elif how == "upnp":
        fritz_box.tools.return_value.services = {"X_AVM-DE_UPnP1": object()}
        fritz_box.tools.return_value.call_action.side_effect = lambda service, action: {
            "NewModelName": "FRITZ!Box 6660 Cable",
            "NewEnable": False,
        }
    else:  # an error the flow does not expect: Home Assistant shows the form error "unknown"
        fritz_box.tools.side_effect = RuntimeError("something new")


def mend_tools(fritz_box: Any) -> None:
    fritz_box.tools.side_effect = None
    fritz_box.tools.return_value.services = {}
    fritz_box.tools.return_value.call_action.side_effect = lambda service, action: {
        "NewModelName": "FRITZ!Box 6660 Cable",
        "NewEnable": True,
    }


@pytest.mark.parametrize("how", list(TOOLS_FAILURES))
async def test_a_failing_fritz_box_tools_costs_nothing_else_and_the_next_run_looks_again(
    home: Home, fritz_box: Any, how: str
) -> None:
    break_tools(fritz_box, how)

    run = await home.run(**FRITZ)

    assert_presence_warning(run, TOOLS_FAILURES[how])
    assert_everything_else_done(home)
    assert home.hass.config_entries.async_entries("fritz") == []
    (smarthome,) = home.hass.config_entries.async_entries("fritzbox")
    assert smarthome.state is ConfigEntryState.LOADED
    # A second run changes nothing else, but tries FRITZ!Box Tools again.
    tried = tools_flows(fritz_box)
    again = await home.run(**FRITZ)
    assert_presence_warning(again, TOOLS_FAILURES[how])
    assert "changed:" not in again.output
    assert tools_flows(fritz_box) > tried
    assert home.hass.config_entries.flow.async_progress() == []
    # Once the box is put right, the next run sets it up.
    mend_tools(fritz_box)
    fixed = await home.run(**FRITZ)
    assert fixed.ok, fixed.output
    (tools,) = home.hass.config_entries.async_entries("fritz")
    assert tools.state is ConfigEntryState.LOADED


async def test_fritz_box_tools_created_but_not_loaded_is_a_warning_on_every_run(
    home: Home, fritz_box: Any
) -> None:
    with setup_fails("fritz"):
        run = await home.run(**FRITZ)
        assert_presence_warning(run, PRESENCE_NOT_LOADED)
        assert "setup_error" in run.output
        assert_everything_else_done(home)
        (entry,) = home.hass.config_entries.async_entries("fritz")

        again = await home.run(**FRITZ)

    assert_presence_warning(again, PRESENCE_NOT_LOADED)
    assert "changed:" not in again.output
    assert home.hass.config_entries.async_entries("fritz") == [entry]  # neither removed nor doubled


@pytest.mark.parametrize(
    "state",
    [ConfigEntryState.SETUP_ERROR, ConfigEntryState.SETUP_RETRY, ConfigEntryState.NOT_LOADED],
)
async def test_an_existing_fritz_box_tools_entry_that_is_not_loaded_is_reported_and_kept(
    home: Home, fritz_box: Any, state: ConfigEntryState
) -> None:
    entry = existing(home, "fritz", state)

    for _ in range(2):
        run = await home.run(**FRITZ)
        assert_presence_warning(run, PRESENCE_NOT_LOADED)
        assert state.value in run.output
        assert home.hass.config_entries.async_entries("fritz") == [entry]
    assert tools_flows(fritz_box) == 0  # an entry exists: no second one is made
    assert_everything_else_done(home)


async def test_an_existing_entry_that_loads_while_it_is_waited_for_is_set_up(
    home: Home, fritz_box: Any
) -> None:
    entry = existing(home, "fritz", ConfigEntryState.SETUP_IN_PROGRESS)
    hass = home.hass
    hass.loop.call_later(0.3, entry.mock_state, hass, ConfigEntryState.LOADED)

    run = await home.run(**{**FRITZ, "entry_timeout": 10})

    assert run.ok, run.output
    assert "FRITZ!Box Tools is set up (loaded)" in run.output
    again = await home.run(**FRITZ)
    assert again.ok, again.output
    assert "nothing to change" in again.last_line


@pytest.mark.parametrize("domain", ["fritz", "fritzbox"])
async def test_a_disabled_entry_is_reported_without_waiting(
    home: Home, fritz_box: Any, domain: str
) -> None:
    existing(home, domain, ConfigEntryState.NOT_LOADED, disabled_by=ConfigEntryDisabler.USER)

    started = time.monotonic()
    run = await home.run(**{**FRITZ, "entry_timeout": 60})

    assert time.monotonic() - started < 30
    if domain == "fritz":
        assert_presence_warning(run, PRESENCE_NOT_LOADED)
    else:
        assert_smarthome_error(run)
    assert "disabled in Home Assistant" in run.output


@pytest.mark.parametrize("domain", ["fritz", "fritzbox"])
async def test_a_discovery_that_was_ignored_is_reported_at_once_and_left_alone(
    home: Home, fritz_box: Any, domain: str
) -> None:
    """ "Ignore" on Home Assistant's discovered FRITZ!Box leaves an entry with the source ignore,
    which the integrations page shows only among the ignored ones. It is reported at once, with
    what to do there, and no flow is started over it."""
    ignored = MockConfigEntry(domain=domain, title="Ignored", source="ignore", unique_id="udn-1")
    ignored.add_to_hass(home.hass)

    for _ in range(2):
        started = time.monotonic()
        run = await home.run(**{**FRITZ, "entry_timeout": 60})
        assert time.monotonic() - started < 30
        if domain == "fritz":
            assert_presence_warning(run, PRESENCE_IGNORED)
        else:
            assert_smarthome_error(run)
        assert "chose to ignore it" in run.output
        assert "stop ignoring this one" in run.output
        assert "does not load" not in run.output
        assert home.hass.config_entries.async_entries(domain) == [ignored]
        assert_everything_else_done(home)
    flows = tools_flows(fritz_box) if domain == "fritz" else smarthome_flows(fritz_box)
    assert flows == 0


# ------------------------------------------------------------ a flow step that does not answer
def hang(seconds: float) -> Any:
    def wait(*args: Any, **kwargs: Any) -> Any:
        time.sleep(seconds)
        return MagicMock()

    return wait


@pytest.mark.parametrize("domain", ["fritz", "fritzbox"])
async def test_a_flow_step_that_does_not_answer_in_time_is_a_failure_of_that_integration(
    home: Home, fritz_box: Any, domain: str
) -> None:
    """FRITZ!Box Tools' flow waits up to 60 s for an address that drops packets. A step that
    outlasts the tool's patience is that integration's failure, not the bootstrap's: the flow is
    removed, everything else is done, FRITZ!Box Tools is a warning, FRITZ!SmartHome an error."""
    if domain == "fritz":
        fritz_box.tools.side_effect = hang(1.5)
    else:
        fritz_box.smarthome.return_value.login.side_effect = hang(1.5)

    run = await home.run(**{**FRITZ, "flow_step_timeout": 0.3})

    if domain == "fritz":
        assert_presence_warning(run, PRESENCE_UNREACHABLE)
    else:
        assert_smarthome_error(run)
        assert "did not answer Home Assistant in time" in run.output
    assert "did not answer within 0.3 s" in run.output
    assert "cannot reach Home Assistant" not in run.output
    assert_everything_else_done(home)
    assert home.hass.config_entries.async_entries(domain) == []
    await asyncio.sleep(1.5)  # the step Home Assistant was still waiting for ends
    await home.hass.async_block_till_done()
    assert home.hass.config_entries.flow.async_progress() == []
    assert home.hass.config_entries.async_entries(domain) == []
    # The second run tries again, with the same outcome while the box stays silent.
    tried = tools_flows(fritz_box) + smarthome_flows(fritz_box)
    again = await home.run(**{**FRITZ, "flow_step_timeout": 0.3})
    assert again.code == run.code
    assert "changed:" not in again.output
    assert tools_flows(fritz_box) + smarthome_flows(fritz_box) > tried
    await asyncio.sleep(1.5)
    await home.hass.async_block_till_done()
    assert home.hass.config_entries.flow.async_progress() == []


# ------------------------------------------- Home Assistant's own discovery of the FRITZ!Box
BOX_UDN = "uuid:12345678-1234-1234-1234-123456789abc"
REPEATER_UDN = "uuid:87654321-4321-4321-4321-cba987654321"
REPEATER_HOST = "192.168.178.2"
# What the owner's network resolves; anything else does not resolve.
NAMES = {"fritz.box": TOOLS_HOST}


async def discover(
    home: Home,
    domain: str,
    *,
    host: str = TOOLS_HOST,
    udn: str = BOX_UDN,
    name: str = "FRITZ!Box 6660 Cable",
) -> str:
    """What Home Assistant does by itself on the host network: an SSDP discovery of a FRITZ!
    device, shown as a "Discovered" card until someone sets it up or dismisses it."""
    from homeassistant.helpers.service_info.ssdp import (
        ATTR_UPNP_FRIENDLY_NAME,
        ATTR_UPNP_MODEL_NAME,
        ATTR_UPNP_UDN,
        SsdpServiceInfo,
    )

    result = await home.hass.config_entries.flow.async_init(
        domain,
        context={"source": "ssdp"},
        data=SsdpServiceInfo(
            ssdp_usn="mock_usn",
            ssdp_st="urn:schemas-upnp-org:device:fritzbox:1",
            ssdp_location=f"http://{host}:49000/tr64desc.xml",
            upnp={
                ATTR_UPNP_FRIENDLY_NAME: name,
                ATTR_UPNP_MODEL_NAME: name,
                ATTR_UPNP_UDN: udn,
            },
        ),
    )
    assert result["type"] == "form", result
    assert result["step_id"] == "confirm"
    return str(result["flow_id"])


async def discover_box(home: Home) -> set[str]:
    """Both integrations' discovery of the box at 192.168.178.1, as one SSDP answer gives."""
    return {await discover(home, "fritz"), await discover(home, "fritzbox")}


async def discover_repeater(home: Home) -> set[str]:
    """Both integrations' discovery of another FRITZ! device on the network."""
    return {
        await discover(home, domain, host=REPEATER_HOST, udn=REPEATER_UDN, name="FRITZ!Repeater")
        for domain in ("fritz", "fritzbox")
    }


def in_progress(home: Home) -> set[str]:
    return {str(flow["flow_id"]) for flow in home.hass.config_entries.flow.async_progress()}


@pytest.fixture
def names(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Name resolution as on the owner's network, for the tool and for Home Assistant's flows
    alike (both use socket.gethostbyname); an address resolves to itself."""
    original = socket.gethostbyname

    def gethostbyname(host: str) -> str:
        if host in NAMES:
            return NAMES[host]
        if host.replace(".", "").isdigit():
            return original(host)
        raise socket.gaierror(f"cannot resolve {host}")

    monkeypatch.setattr(socket, "gethostbyname", gethostbyname)
    return NAMES


@pytest.mark.parametrize("host", ["192.168.178.1", "fritz.box", "http://fritz.box"])
async def test_home_assistants_own_discovery_of_the_box_is_removed_once_it_is_set_up(
    home: Home, fritz_box: Any, names: dict[str, str], host: str
) -> None:
    """The flow the bootstrap starts sets no unique ID, so Home Assistant leaves its discovery in
    progress next to the new entry, and setting that up too would add the box a second time. The
    discovery is the box in .env when its address and CAVE_FRITZ_HOST resolve to the same
    address, however .env names the box."""
    hass = home.hass
    assert len(await discover_box(home)) == 2

    run = await home.run(**{**FRITZ, "fritz_host": host})

    assert run.ok, run.output
    for domain in ("fritz", "fritzbox"):
        (entry,) = hass.config_entries.async_entries(domain)
        assert entry.state is ConfigEntryState.LOADED
    assert in_progress(home) == set()
    assert run.output.count("removed Home Assistant's own discovery of") == 2
    assert "6660 Cable), the box in .env" in run.output  # the card's name
    again = await home.run(**{**FRITZ, "fritz_host": host})
    assert again.ok, again.output
    assert "nothing to change" in again.last_line


async def test_another_fritz_devices_discovery_stays_on_every_run(
    home: Home, fritz_box: Any, names: dict[str, str]
) -> None:
    """Both integrations listen for every FRITZ! device that answers the same SSDP search. Only
    the box in .env is removed; another device's cards stay, with a note that is no change, so
    that a second run still has nothing to change."""
    await discover_box(home)
    repeater = await discover_repeater(home)

    run = await home.run(**FRITZ)

    assert run.ok, run.output
    assert in_progress(home) == repeater
    assert run.output.count("removed Home Assistant's own discovery of") == 2
    assert "FRITZ!Repeater" not in "".join(
        line for line in run.output.splitlines() if "changed:" in line
    )
    assert run.output.count("note:    Home Assistant also offers a discovered FRITZ! device") == 2
    again = await home.run(**FRITZ)
    assert again.ok, again.output
    assert "changed:" not in again.output
    assert "nothing to change" in again.last_line
    assert in_progress(home) == repeater


async def test_a_name_that_does_not_resolve_leaves_every_discovery_alone(
    home: Home, fritz_box: Any, names: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the tool cannot resolve CAVE_FRITZ_HOST it cannot tell the box: nothing is removed,
    the run does not fail, and it says why."""
    import tools.bootstrap

    def unresolvable(host: str) -> str:
        raise socket.gaierror(f"cannot resolve {host}")

    flows = await discover_box(home)
    monkeypatch.setattr(tools.bootstrap, "resolve_address", unresolvable)

    run = await home.run(**{**FRITZ, "fritz_host": "fritz.box"})

    assert run.ok, run.output
    assert in_progress(home) == flows
    assert "CAVE_FRITZ_HOST=fritz.box could not be resolved" in run.output
    assert "removed Home Assistant's own discovery" not in run.output


async def test_a_smarthome_discovery_without_a_tools_discovery_cannot_be_told_and_stays(
    home: Home, fritz_box: Any
) -> None:
    """A FRITZ!SmartHome discovery carries no address; it is told by the FRITZ!Box Tools
    discovery of the same box. Without that, it is left alone, also with FRITZ!Box Tools left
    out."""
    flow_id = await discover(home, "fritzbox")

    for changes in ({}, {"fritz_tools": False}):
        run = await home.run(**FRITZ, **changes)
        assert run.ok, run.output
        assert in_progress(home) == {flow_id}
        assert "removed Home Assistant's own discovery" not in run.output
        if not changes:
            assert "the bootstrap cannot tell" in run.output


@pytest.mark.parametrize("domain", ["fritz", "fritzbox"])
async def test_a_discovery_is_left_alone_while_the_integration_is_not_set_up(
    home: Home, fritz_box: Any, domain: str
) -> None:
    """Without a working entry the discovered card may be the owner's way to set it up by hand."""
    flows = await discover_box(home)
    if domain == "fritz":
        break_tools(fritz_box, "unreachable")
    else:
        break_smarthome(fritz_box, "login")

    run = await home.run(**FRITZ)

    assert not run.ok
    assert in_progress(home) == flows
    assert "removed Home Assistant's own discovery" not in run.output
    # No discovery is looked at in such a run: no note either.
    assert "Home Assistant also offers a discovered FRITZ! device" not in run.output


async def test_with_fritz_box_tools_left_out_its_card_stays_and_smarthomes_goes(
    home: Home, fritz_box: Any
) -> None:
    """FRITZ!Box Tools left out: its card is not this setup's business and stays without a note;
    the FRITZ!SmartHome card of the same box is still told by it and removed."""
    await discover_box(home)
    (tools_card,) = [
        flow["flow_id"]
        for flow in home.hass.config_entries.flow.async_progress()
        if flow["handler"] == "fritz"
    ]

    run = await home.run(**FRITZ, fritz_tools=False)

    assert run.ok, run.output
    assert in_progress(home) == {tools_card}
    assert run.output.count("removed Home Assistant's own discovery of FRITZ!SmartHome") == 1
    assert "Home Assistant also offers a discovered FRITZ! device" not in run.output


async def test_a_discovery_whose_address_is_not_a_url_cannot_be_told_and_stays(
    home: Home, fritz_box: Any
) -> None:
    """A configuration_url that urlsplit refuses (an unclosed IPv6 bracket) is a card that cannot
    be told: it stays with the note, and so does the FRITZ!SmartHome card it would have told."""
    flows = await discover_box(home)
    for flow in home.hass.config_entries.flow._progress.values():
        if flow.handler == "fritz":
            flow.context["configuration_url"] = "http://[::1"

    run = await home.run(**FRITZ)

    assert run.ok, run.output
    assert in_progress(home) == flows
    assert run.output.count("note:    Home Assistant also offers a discovered FRITZ! device") == 2
    assert "Traceback" not in run.output


async def test_a_resolver_that_hangs_is_given_up_like_a_name_that_does_not_resolve(
    home: Home, fritz_box: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Name resolution has one budget for the run; a lookup that does not end in time counts as a
    name that does not resolve, and does not hold the run."""
    import tools.bootstrap

    def hanging(host: str) -> str:
        time.sleep(4)
        return TOOLS_HOST

    flows = await discover_box(home)
    monkeypatch.setattr(tools.bootstrap, "resolve_address", hanging)

    started = time.monotonic()
    run = await home.run(**FRITZ, resolve_budget=0.3)

    assert time.monotonic() - started < 3.5  # far less than the lookup's 4 s
    assert run.ok, run.output
    assert in_progress(home) == flows
    assert "could not be resolved" in run.output
    await asyncio.sleep(4)  # the lookup's thread ends; the test library checks for threads


async def test_an_existing_loaded_fritz_box_tools_entry_is_left_alone(
    home: Home, fritz_box: Any
) -> None:
    entry = existing(home, "fritz", ConfigEntryState.LOADED)

    run = await home.run(**FRITZ)

    assert run.ok, run.output
    assert home.hass.config_entries.async_entries("fritz") == [entry]
    assert tools_flows(fritz_box) == 0
    assert "FRITZ!Box Tools is set up (loaded)" in run.output


# --------------------------------------------------------------------- FRITZ!SmartHome fails
def break_smarthome(fritz_box: Any, how: str) -> str:
    """Make FRITZ!SmartHome's flow fail; return the cause the output names."""
    from homeassistant.components.fritzbox import config_flow

    box = fritz_box.smarthome.return_value
    if how == "login":
        box.login.side_effect = config_flow.LoginError("cave")
        return "refused the user CAVE_FRITZ_USER or its password"
    if how == "permission":  # logged in, but the box answers its Smart Home API with 403
        box.get_device_elements.side_effect = requests.HTTPError("403 Forbidden")
        return "not to its Smart Home devices"
    box.login.side_effect = requests.ConnectionError("no route to host")
    return "cannot reach the FRITZ!Box at CAVE_FRITZ_HOST"


@pytest.mark.parametrize("how", ["login", "permission", "unreachable"])
async def test_a_failing_fritz_smarthome_is_an_error_that_costs_nothing_else(
    home: Home, fritz_box: Any, how: str
) -> None:
    cause = break_smarthome(fritz_box, how)

    run = await home.run(**FRITZ)

    assert_smarthome_error(run)
    assert cause in run.output
    assert_everything_else_done(home)
    assert home.hass.config_entries.async_entries("fritzbox") == []
    # FRITZ!Box Tools does not depend on it and is set up all the same.
    (tools,) = home.hass.config_entries.async_entries("fritz")
    assert tools.state is ConfigEntryState.LOADED
    # The second run tries again, and changes nothing else.
    tried = smarthome_flows(fritz_box)
    again = await home.run(**FRITZ)
    assert_smarthome_error(again)
    assert "changed:" not in again.output
    assert smarthome_flows(fritz_box) > tried


async def test_both_failing_is_the_smarthome_error_and_names_presence_too(
    home: Home, fritz_box: Any
) -> None:
    break_smarthome(fritz_box, "login")
    break_tools(fritz_box, "unreachable")

    run = await home.run(**FRITZ)

    assert_smarthome_error(run)
    assert PRESENCE_MISSING[PRESENCE_UNREACHABLE] in run.last_line
    assert_everything_else_done(home)


async def test_fritz_smarthome_created_but_not_loaded_is_an_error_on_every_run(
    home: Home, fritz_box: Any
) -> None:
    with setup_fails("fritzbox"):
        run = await home.run(**FRITZ)
        assert_smarthome_error(run)
        assert "its entry exists, but it is setup_error" in run.output
        assert_everything_else_done(home)
        (entry,) = home.hass.config_entries.async_entries("fritzbox")

        again = await home.run(**FRITZ)

    assert_smarthome_error(again)
    assert "changed:" not in again.output
    assert home.hass.config_entries.async_entries("fritzbox") == [entry]


@pytest.mark.parametrize("state", [ConfigEntryState.SETUP_ERROR, ConfigEntryState.SETUP_RETRY])
async def test_an_existing_fritz_smarthome_entry_that_is_not_loaded_is_an_error_and_kept(
    home: Home, fritz_box: Any, state: ConfigEntryState
) -> None:
    entry = existing(home, "fritzbox", state)

    for _ in range(2):
        run = await home.run(**FRITZ)
        assert_smarthome_error(run)
        assert home.hass.config_entries.async_entries("fritzbox") == [entry]
    assert smarthome_flows(fritz_box) == 0
    assert_everything_else_done(home)


async def test_an_existing_loaded_fritz_smarthome_entry_is_left_alone(
    home: Home, fritz_box: Any
) -> None:
    entry = existing(home, "fritzbox", ConfigEntryState.LOADED)

    run = await home.run(**FRITZ)

    assert run.ok, run.output
    assert home.hass.config_entries.async_entries("fritzbox") == [entry]
    assert smarthome_flows(fritz_box) == 0
    assert "FRITZ!SmartHome is set up (loaded)" in run.output
