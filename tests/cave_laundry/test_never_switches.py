"""Rule L1 (concept section 17.3): nothing of the system switches a laundry plug. No code path of
the integration, no automation or script of ``homeassistant/packages/`` and no card of the
generated dashboard calls a service that could switch one; each test fails when one is added.

The integration is read as code: every service it calls is named by a constant, and only the
notification's own. The packages and the dashboards are read as data: every action they name."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import voluptuous as vol
import yaml

from custom_components.cave_push import SEND_SCHEMA
from custom_components.cave_push.later import COPY_EVENT
from tools.render_dashboard import render_file

ROOT = Path(__file__).resolve().parents[2]
INTEGRATION = ROOT / "custom_components" / "cave_laundry"
PACKAGES = ROOT / "homeassistant" / "packages"
GOLDEN = ROOT / "tests" / "tools" / "golden"
# The services that switch something: every service of these domains, and these of any domain.
SWITCHING_DOMAINS = {"switch", "fritzbox", "shelly", "homeassistant", "light", "input_boolean"}
SWITCHING_SERVICES = {"turn_on", "turn_off", "toggle"}
# What the integration may call: the notification and the UI's notification.
ALLOWED_DOMAINS = {"script", "persistent_notification"}


def _service_calls(tree: ast.AST) -> Iterator[tuple[int, ast.expr | None, ast.expr | None]]:
    """Every call of ``async_call``, ``call`` or ``async_create_task(...async_call...)``: its
    domain and service arguments."""
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"async_call", "call", "call_service", "async_services_call"}
        ):
            domain = node.args[0] if node.args else None
            service = node.args[1] if len(node.args) > 1 else None
            yield node.lineno, domain, service


def check_integration(source: str) -> list[str]:
    """What in ``source`` could switch a plug."""
    tree = ast.parse(source)
    problems = []
    for line, domain, service in _service_calls(tree):
        if not isinstance(domain, ast.Constant) or domain.value not in ALLOWED_DOMAINS:
            problems.append(
                f"line {line}: a service call of {ast.unparse(domain or ast.Name('?'))}"
            )
        if service is not None and not isinstance(service, ast.Constant | ast.Name):
            problems.append(f"line {line}: a service named at run time")
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value in SWITCHING_SERVICES:
            problems.append(f"line {node.lineno}: the service name {node.value!r}")
    return problems


def test_the_integration_calls_no_service_that_switches() -> None:
    files = sorted(INTEGRATION.glob("*.py"))
    assert files
    problems = {
        path.name: found
        for path in files
        if (found := check_integration(path.read_text(encoding="utf-8")))
    }
    assert problems == {}


@pytest.mark.parametrize(
    "added",
    [
        'await hass.services.async_call("switch", "turn_off", {"entity_id": plug})',
        'await hass.services.async_call(domain, "turn_off", {})',
        'hass.async_create_task(hass.services.async_call("homeassistant", "toggle", {}))',
        'await hass.services.async_call("fritzbox", "anything", {})',
        'SERVICE = "turn_on"',
    ],
)
def test_the_check_finds_an_added_switching_call(added: str) -> None:
    """The check itself fails for each way a switching call could come in."""
    assert check_integration(f"async def f(hass, plug, domain):\n    {added}\n")


class _Loader(yaml.SafeLoader):
    """Home Assistant's tags read as plain values: only the structure matters here."""


for _tag in ("!include", "!include_dir_merge_list", "!secret", "!input", "!env_var"):
    _Loader.add_constructor(_tag, lambda loader, node: loader.construct_scalar(node))


# The notification's copy, the one templated action, by its exact text: `action_name` is notify.*
# only (see there), and `cave_push.send` calls nothing but the phone app's notify action, which
# the two tests of cave_push below hold.
NOTIFICATION_COPY = "{{ 'cave_push.send' if repeated else action_name }}"


def _actions(data: Any) -> Iterator[str]:
    """Every action (or old-style service) a package's automations and scripts call."""
    if isinstance(data, dict):
        for key, value in data.items():
            if key in ("action", "service") and isinstance(value, str):
                yield value
            yield from _actions(value)
    elif isinstance(data, list):
        for item in data:
            yield from _actions(item)


def check_actions(actions: list[str]) -> list[str]:
    problems = []
    for action in actions:
        if action == "URI":  # a button of a phone notification that opens a page
            continue
        if action == NOTIFICATION_COPY:
            continue
        domain, _, service = action.partition(".")
        if domain in SWITCHING_DOMAINS or service in SWITCHING_SERVICES or "{{" in action:
            problems.append(action)
    return problems


def test_no_automation_or_script_of_the_packages_switches() -> None:
    files = sorted(PACKAGES.glob("*.yaml"))
    assert files
    actions = [
        action
        for path in files
        for action in _actions(yaml.load(path.read_text(encoding="utf-8"), Loader=_Loader))  # noqa: S506
    ]
    assert "script.cave_notify" in actions
    assert check_actions(actions) == []
    assert check_actions(["switch.turn_off"]) == ["switch.turn_off"]
    assert check_actions(["homeassistant.toggle"]) == ["homeassistant.toggle"]
    assert check_actions(["{{ 'switch.turn_off' }}"]) == ["{{ 'switch.turn_off' }}"]


@pytest.mark.parametrize(
    "action",
    ["switch.turn_off", "homeassistant.toggle", "notify.send_message", "notify.mobile_app_a.b",
     "script.cave_notify", "notify.mobile_app_a\nswitch.turn_off"],
)  # fmt: skip
def test_cave_push_can_call_no_action_that_switches(action: str) -> None:
    assert SEND_SCHEMA({"action": "notify.mobile_app_a", "data": {"message": "x"}})
    with pytest.raises(vol.Invalid):
        SEND_SCHEMA({"action": action, "data": {"message": "x"}})


def test_cave_push_calls_a_service_in_one_place_and_only_of_notify() -> None:
    """In all of its files. What else it sets in motion is the event of the notification's copy,
    which the daily summary gives a message back with."""
    files = sorted((ROOT / "custom_components" / "cave_push").glob("*.py"))
    assert {path.name for path in files} >= {"__init__.py", "later.py", "texts.py"}
    trees = [ast.parse(path.read_text(encoding="utf-8")) for path in files]
    domains = [domain for tree in trees for _, domain, _ in _service_calls(tree)]
    assert [ast.unparse(domain) for domain in domains if domain] == ["'notify'"]
    assert len(domains) == 1
    fired = [
        ast.unparse(node.args[0])
        for tree in trees
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in {"async_fire", "fire", "async_fire_internal"}
    ]
    assert fired == ["COPY_EVENT"]
    assert COPY_EVENT == "cave_notify_copy"


def _card_actions(data: Any) -> Iterator[dict[str, Any]]:
    if isinstance(data, dict):
        for key, value in data.items():
            if key.endswith("_action") and isinstance(value, dict):
                yield value
            yield from _card_actions(value)
    elif isinstance(data, list):
        for item in data:
            yield from _card_actions(item)


def check_dashboard_actions(dashboard: Any, plugs: set[str]) -> list[str]:
    """What on a dashboard could switch a plug: a plug's switch named anywhere (a tile's toggle
    switches the entity it shows), or an action that switches something other than the system's
    own switches."""
    problems = []
    for action in _card_actions(dashboard):
        if action.get("action") != "perform-action":
            continue
        domain, _, service = str(action.get("perform_action")).partition(".")
        target = str(action.get("target", {}).get("entity_id"))
        if domain in {"fritzbox", "shelly"} or (
            service in SWITCHING_SERVICES and not target.startswith(f"{domain}.cave_")
        ):
            problems.append(f"{domain}.{service} on {target}")
    text = yaml.safe_dump(dashboard)
    problems += [f"the plug's switch {plug} is on the dashboard" for plug in plugs if plug in text]
    return problems


@pytest.mark.parametrize("home", ["laundry", "demo_home", "all_optional"])
def test_no_card_of_the_generated_dashboard_switches_a_plug(home: str) -> None:
    laundry = GOLDEN / "laundry" / "laundry.yaml"
    dashboard = yaml.safe_load(render_file(GOLDEN / home / "heating.yaml", laundry=laundry))
    plugs = {"switch.waschmaschine"}
    assert check_dashboard_actions(dashboard, plugs) == []
    planted = {
        "tap_action": {
            "action": "perform-action",
            "perform_action": "switch.turn_off",
            "target": {"entity_id": "switch.waschmaschine"},
        }
    }
    assert check_dashboard_actions([planted], plugs)
    assert check_dashboard_actions([{"entity": "switch.waschmaschine"}], plugs)


def test_no_card_of_a_home_with_care_switches_a_plug() -> None:
    home = GOLDEN / "care"
    dashboard = yaml.safe_load(render_file(home / "heating.yaml", laundry=home / "laundry.yaml"))
    assert check_dashboard_actions(dashboard, {"switch.trockner"}) == []
