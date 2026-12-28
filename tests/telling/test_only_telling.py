"""No integration calls ``script.cave_notify``, ``script.cave_notify_clear`` or
``persistent_notification`` outside its ``telling.py`` (work package 119, acceptance point 1)."""

from __future__ import annotations

import ast
import re

import pytest

from tests.telling.test_telling import COMPONENTS, HAVE_IT

# The three files that keep their own way.
EXCEPTIONS = {
    "cave_garage/runtime.py",  # paused; moves when it is taken up again
    "cave_costs/runtime.py",  # the one request for all readings, and the lists in the UI
    "cave_push/__init__.py",  # shows what waits again after a restart
}
# Not `cave_notify_copy`, the event, nor the helpers whose names begin with `cave_notify_`.
NAMES = re.compile(r"\b(?:cave_notify|cave_notify_clear|persistent_notification)\b")


def constants(tree: ast.Module) -> set[str]:
    """The module's constants that hold one of the names."""
    return {
        target.id
        for node in tree.body
        if isinstance(node, ast.Assign | ast.AnnAssign) and node.value and says(node.value)
        for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
        if isinstance(target, ast.Name)
    }


def says(tree: ast.AST) -> bool:
    """Whether a text in ``tree``, which is no docstring, holds one of the names."""
    prose = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
    return any(
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in prose
        and NAMES.search(node.value)
        for node in ast.walk(tree)
    )


def uses(tree: ast.Module, known: set[str]) -> bool:
    """Whether the module does more than give a constant one of the names: it says one elsewhere,
    imports ``persistent_notification``, or takes one of the integration's ``known`` constants."""
    for statement in tree.body:
        if not constants(ast.Module([statement], [])) and says(statement):
            return True
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            names = {getattr(node, "module", None) or "", *(alias.name for alias in node.names)}
        elif isinstance(node, ast.Attribute):
            names = {node.attr}
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            names = {node.id}
        else:
            continue
        if names & known or any(NAMES.search(name) for name in names):
            return True
    return False


def callers(modules: dict[str, str]) -> set[str]:
    """The files, as ``integration/file``, that call one of the three."""
    trees = {name: ast.parse(source) for name, source in modules.items()}
    known: dict[str, set[str]] = {}
    for name, tree in trees.items():
        known.setdefault(name.split("/")[0], set()).update(constants(tree))
    return {name for name, tree in trees.items() if uses(tree, known[name.split("/")[0]])}


def test_nobody_calls_the_scripts_or_the_ui_outside_telling() -> None:
    modules = {
        path.relative_to(COMPONENTS).as_posix(): path.read_text(encoding="utf-8")
        for path in COMPONENTS.rglob("*.py")
    }
    assert callers(modules) == {f"{name}/telling.py" for name in HAVE_IT} | EXCEPTIONS


@pytest.mark.parametrize(
    "source",
    [
        'async def f(hass): await hass.services.async_call("script", "cave_notify", {})',
        'NAME = "script.cave_notify_clear"\nasync def f(hass): await call(*NAME.split("."))',
        'async def f(hass): await hass.services.async_call("persistent_notification", "create")',
        "from homeassistant.components import persistent_notification as pn",
        "from homeassistant.components.persistent_notification import async_create",
        "import homeassistant.components.persistent_notification",
        "def f(hass): hass.components.persistent_notification.async_create('Text')",
        "from .const import SCRIPT",
        "from . import const\ndef f(): return const.SCRIPT",
    ],
)
def test_each_way_to_call_them_is_seen(source: str) -> None:
    modules = {"cave_x/const.py": 'SCRIPT: Final = "cave_notify"', "cave_x/runtime.py": source}
    assert callers(modules) == {"cave_x/runtime.py"}


def test_a_docstring_an_event_and_a_helper_are_no_call() -> None:
    source = '"""Through ``script.cave_notify``."""\nEVENT = "cave_notify_copy"\n'
    source += 'def f(hass):\n    """persistent_notification"""\n'
    source += '    return hass.states.get("input_text.cave_notify_service"), EVENT\n'
    assert callers({"cave_x/runtime.py": source}) == set()
