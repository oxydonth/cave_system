"""Who may call the integrations' services (work package 54): ``security/service-access.yaml``
against the code.

The integrations are found by directory, each with its ``manifest.json``. Every Python file of them
is read, without starting Home Assistant.
A service that the table does not have, or has with another access, fails, and so does a
registration the reader cannot resolve to one name and one access: write it plainly then, as
``hass.services.async_register(DOMAIN, SERVICE_X, ...)`` or
``async_register_admin_service(hass, DOMAIN, SERVICE_X, ...)``.

One more form is read: ``async_register_admin_service`` for the domain of another integration with
a name that is known only at run time. It counts as ``<domain>.*`` and stands in the table's part
``other_integrations``. That it covers every service is for the integration's own tests.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TABLE = ROOT / "security" / "service-access.yaml"
INTEGRATIONS = sorted(
    path.parent for path in ROOT.glob("custom_components/*/manifest.json") if path.is_file()
)

ADMIN_HELPER = "async_register_admin_service"
OPEN_METHODS = {"async_register", "register"}
# Every name that registers a service, in Home Assistant's service registry or its helpers.
REGISTERS = re.compile(r"(async_)?register(_\w*service)?")
REGISTERED_AS = {"administrator": "administrator", "any user": "open", "named people": "open"}


def constants(tree: ast.Module) -> dict[str, str]:
    """The module's own ``NAME = "text"`` lines, with or without an annotation."""
    found: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target: ast.expr = node.targets[0]
        elif isinstance(node, ast.AnnAssign):
            target = node.target
        else:
            continue
        if (
            isinstance(target, ast.Name)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            found[target.id] = node.value.value
    return found


def registrations(integration: Path) -> tuple[set[tuple[str, str]], list[str]]:
    """What an integration registers, as (``domain.service``, how), and what cannot be resolved."""
    found: set[tuple[str, str]] = set()
    unresolved: list[str] = []
    shared = integration / "const.py"
    common = constants(ast.parse(shared.read_text("utf-8"))) if shared.exists() else {}

    for path in sorted(integration.rglob("*.py")):
        tree = ast.parse(path.read_text("utf-8"))
        names = common | constants(tree)

        def text(node: ast.expr, names: dict[str, str] = names) -> str | None:
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                return node.value
            return names.get(node.id) if isinstance(node, ast.Name) else None

        resolved: set[ast.AST] = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            if isinstance(function, ast.Name):
                name = function.id
            elif isinstance(function, ast.Attribute):
                name = function.attr
            else:
                continue
            if name == ADMIN_HELPER:
                how, arguments = "administrator", node.args[1:3]
            elif name in OPEN_METHODS and isinstance(function, ast.Attribute):
                how, arguments = "open", node.args[:2]
            else:
                continue
            words = [text(argument) for argument in arguments]
            if (
                how == "administrator"
                and len(words) == 2
                and words[1] is None
                and words[0] not in (None, integration.name)
            ):
                words[1] = "*"
            if len(words) == 2 and None not in words:
                found.add((f"{words[0]}.{words[1]}", how))
                resolved.add(function)

        for node in ast.walk(tree):
            if node in resolved:
                continue
            if isinstance(node, ast.alias):
                # Importing the helper is no registration, giving it another name hides one.
                mention = node.name if node.name != ADMIN_HELPER or node.asname else ""
            elif isinstance(node, ast.Attribute):
                mention = node.attr
            elif isinstance(node, ast.Name):
                mention = node.id
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                mention = node.name
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                mention = node.value
            else:
                continue
            if REGISTERS.fullmatch(mention):
                line = getattr(node, "lineno", 0)
                unresolved.append(f"{integration.name}/{path.name}:{line}: {mention}")
    return found, unresolved


def table(part: str = "services") -> dict[str, dict[str, str]]:
    services: dict[str, dict[str, str]] = yaml.safe_load(TABLE.read_text("utf-8"))[part]
    return services


def test_the_table_has_every_integration() -> None:
    assert INTEGRATIONS
    assert list(table()) == [path.name for path in INTEGRATIONS]


@pytest.mark.parametrize("integration", INTEGRATIONS, ids=lambda path: path.name)
def test_the_services_are_registered_as_the_table_says(integration: Path) -> None:
    found, unresolved = registrations(integration)
    assert not unresolved, unresolved
    assert found == {
        (f"{integration.name}.{service}", REGISTERED_AS[access])
        for service, access in table()[integration.name].items()
    } | {
        (service, REGISTERED_AS[access])
        for service, access in table("other_integrations").get(integration.name, {}).items()
    }


def test_the_other_integrations_services_belong_to_an_integration() -> None:
    assert set(table("other_integrations")) <= {path.name for path in INTEGRATIONS}


# --- the reader, on made-up integrations

PLAIN = """\
from homeassistant.helpers.service import async_register_admin_service
from .const import DOMAIN, SERVICE_A

async_register_admin_service(hass, DOMAIN, SERVICE_A, a)
"""


def read(tmp_path: Path, **files: str) -> tuple[set[tuple[str, str]], list[str]]:
    integration = tmp_path / "cave_example"
    (integration / "deeper").mkdir(parents=True)
    (integration / "const.py").write_text(
        'from typing import Final\nDOMAIN: Final = "cave_example"\nSERVICE_A: Final = "a"\n'
    )
    (integration / "services.py").write_text(PLAIN)
    for name, text in files.items():
        (integration / f"{name.replace('__', '/')}.py").write_text(text)
    return registrations(integration)


def test_a_plain_registration_is_read(tmp_path: Path) -> None:
    assert read(tmp_path) == ({("cave_example.a", "administrator")}, [])


@pytest.mark.parametrize("name", ["more", "deeper__more"])
@pytest.mark.parametrize(
    "line",
    [
        'hass.services.async_register("cave_example", "b", b)',
        'hass.services.register("cave_example", "b", b)',
        'services = hass.services\nservices.async_register("cave_example", "b", b)',
    ],
)
def test_an_open_service_is_found_in_any_file(tmp_path: Path, name: str, line: str) -> None:
    found, unresolved = read(tmp_path, **{name: line})
    assert not unresolved
    assert ("cave_example.b", "open") in found


def test_a_service_registered_in_both_ways_is_found_as_both(tmp_path: Path) -> None:
    found, _ = read(tmp_path, more="hass.services.async_register(DOMAIN, SERVICE_A, a)")
    assert found == {("cave_example.a", "administrator"), ("cave_example.a", "open")}


def test_another_integrations_services_limited_as_a_whole_are_read(tmp_path: Path) -> None:
    line = 'async_register_admin_service(hass, "example", name, b)'
    assert read(tmp_path, more=line) == (
        {("cave_example.a", "administrator"), ("example.*", "administrator")},
        [],
    )


@pytest.mark.parametrize(
    "line",
    [
        "for name in names:\n    hass.services.async_register(DOMAIN, name, b)",
        "async_register_admin_service(hass, DOMAIN, name, b)",
        "async_register_admin_service(hass, domain, name, b)",
        'hass.services.async_register("example", name, b)',
        "hass.services.async_register(*what)",
        "hass.services.async_register(domain=DOMAIN, service=SERVICE_A, service_func=b)",
        "add = hass.services.async_register\nadd(DOMAIN, SERVICE_A, b)",
        'getattr(hass.services, "async_register")(DOMAIN, SERVICE_A, b)',
        "from homeassistant.helpers.service import async_register_admin_service as add",
        "platform.async_register_entity_service(SERVICE_A, None, b)",
        "def async_register_admin_service(*args): ...",
    ],
)
def test_a_registration_that_cannot_be_resolved_is_reported(tmp_path: Path, line: str) -> None:
    _, unresolved = read(tmp_path, more=line)
    assert unresolved
