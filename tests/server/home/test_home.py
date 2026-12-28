"""The rehearsal's home with options (tests/server/options/) against the release's own code: the
files are applied by ``cave apply`` with every validator and the generator, run here instead of in
Home Assistant's container; the integrations are loaded in a Home Assistant of the tests; what
``ha.py`` writes and reads there is what ``options.py`` judges. What only the machine shows is the
container, the websocket and ``cave status``."""

from __future__ import annotations

import argparse
import importlib.util
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from cave_ops import integrations
from cave_ops.commands import apply, status
from cave_ops.context import Context
from cave_ops.paths import CONTAINER_CONFIG, Paths
from cave_ops.runner import Result

ROOT = Path(__file__).resolve().parents[3]
SERVER = ROOT / "tests" / "server"


def script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"rehearsal_{name}", SERVER / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ha = script("ha")
options = script("options")


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """The state directory's Home Assistant directory, where ``cave apply`` puts the files."""
    config = tmp_path / "data" / "homeassistant"
    config.mkdir(parents=True)
    return str(config)


def apply_the_options(data: Path, monkeypatch: pytest.MonkeyPatch) -> Context:
    """``cave apply`` of the files of options/, the container's programs run here."""
    config = data / "homeassistant"
    cave = config / "cave"
    cave.mkdir()
    (config / "dashboards").mkdir()
    for file in (SERVER / "options").iterdir():
        shutil.copy(file, cave / file.name)

    def here(ctx: Context, command: list[str], **_: Any) -> Result:
        arguments = [
            part.replace("/cave/tools", str(ROOT / "tools")).replace(CONTAINER_CONFIG, str(config))
            for part in command
        ]
        done = subprocess.run(
            [sys.executable, *arguments], cwd=ROOT, capture_output=True, text=True, timeout=120
        )
        return Result(tuple(command), done.returncode, done.stdout, done.stderr)

    for name in ("heating", "dashboard", *(row.module for row in integrations.ROWS)):
        monkeypatch.setattr(f"cave_ops.{name}.run_in_homeassistant", here, raising=False)
    monkeypatch.setattr(apply, "require_initialised", lambda _ctx: None)
    ctx = Context(paths=Paths(root=ROOT, data=data), env={}, out=io.StringIO(), err=io.StringIO())
    code = apply.run(ctx, argparse.Namespace())
    assert code == 0, f"{ctx.out.getvalue()}{ctx.err.getvalue()}"  # type: ignore[attr-defined]
    return ctx


def take_out_and_apply(ctx: Context) -> None:
    for name in (row.name for row in integrations.ROWS):
        (ctx.paths.data / "homeassistant" / "cave" / name).unlink()
    shutil.copy(
        ROOT / "tests" / "tools" / "golden" / "one_room" / "heating.yaml",
        ctx.paths.data / "homeassistant" / "cave" / "heating.yaml",
    )
    assert apply.run(ctx, argparse.Namespace()) == 0


def status_lines(ctx: Context) -> str:
    """The lines of ``cave status`` about the optional files, as it makes them."""
    lines = []
    for row in integrations.ROWS:
        if row.stay is not None:
            said = status._optional(ctx, row.edited(ctx.paths), row.applied(ctx.paths), row.stay)
            lines.append(f"{row.name}: {said}")
    return "\n".join(lines)


async def test_the_home_with_options_applies_loads_and_keeps_its_stores(
    hass: HomeAssistant,
    hass_config_dir: str,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = Path(hass_config_dir)
    ctx = await hass.async_add_executor_job(apply_the_options, config.parent, monkeypatch)
    await hass.config.async_set_time_zone("Europe/Berlin")
    assert await async_setup_component(hass, "persistent_notification", {})

    components = [row.component for row in integrations.components() if row.component]
    entries = {domain: MockConfigEntry(domain=domain, data={}) for domain in components}
    for domain, entry in entries.items():
        entry.add_to_hass(hass)
        assert await async_setup_component(hass, domain, {})
    await hass.async_block_till_done()
    automations = [
        item
        for file in sorted((config / "cave" / ".automations").glob("*.yaml"))
        for item in yaml.safe_load(file.read_text(encoding="utf-8"))
    ]
    assert await async_setup_component(hass, "automation", {"automation": automations})
    await hass.async_block_till_done()

    def write_back() -> None:
        """The tests keep Home Assistant's stores in memory; ha.py reads and writes files."""
        (config / ".storage").mkdir(exist_ok=True)
        for key, stored in hass_storage.items():
            if key.startswith("cave_"):
                (config / ".storage" / key).write_text(json.dumps(stored, default=str))

    async def result_of(_token: str, message: dict[str, Any]) -> Any:
        if message["type"] == "call_service":
            await hass.services.async_call(
                message["domain"], message["service"], message["service_data"], blocking=True
            )
            return None
        if message["type"] == "config_entries/get":
            return [
                {"domain": entry.domain, "state": entry.state.value}
                for entry in hass.config_entries.async_entries()
            ]
        if message["type"] == "config/entity_registry/list":
            return [
                {
                    "entity_id": item.entity_id,
                    "platform": item.platform,
                    "unique_id": item.unique_id,
                }
                for item in er.async_get(hass).entities.values()
            ]
        assert message["type"] == "get_states"
        return [{"entity_id": s.entity_id, "state": s.state} for s in hass.states.async_all()]

    async def post_state(_token: str, entity_id: str, body: dict[str, Any]) -> None:
        hass.states.async_set(entity_id, body["state"], body["attributes"])

    monkeypatch.setattr(ha, "CONFIG", config)
    monkeypatch.setattr(ha, "result_of", result_of)
    monkeypatch.setattr(ha, "post_state", post_state)

    async def restart() -> None:
        """As a restart of Home Assistant: every entry unloaded, which writes what is still to
        be written, and set up again from the stores."""
        for entry in entries.values():
            assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        for entry in entries.values():
            assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    async def snapshot() -> dict[str, Any]:
        await hass.async_block_till_done()
        await hass.async_add_executor_job(write_back)
        found: dict[str, Any] = await ha.options("token")
        return found

    def judged(found: dict[str, Any], **more: Any) -> list[str]:
        problems: list[str] = options.judge(found, status_lines(ctx), **more)
        return problems

    await ha.seed("token")
    await hass.async_block_till_done()
    # What seed wrote into the store files, for Home Assistant to read at its restart.
    for key in ha.STORES:
        hass_storage[key] = json.loads((config / ".storage" / key).read_text())
    await restart()
    before = await snapshot()
    assert judged(before) == []

    await restart()
    after = await snapshot()
    assert judged(after, before=before) == []

    # A way back that left the live stores as they are would keep the reading recorded after
    # the backup: the judge reports it.
    await ha.main("later", "token")
    untouched = await snapshot()
    problems = judged(untouched, before=before, restored=False)
    assert [problem.split(":")[0] for problem in problems] == ["costs.yaml"]
    await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)

    # Taken out as options.sh does it: ``cave apply`` leaves no applied copy but the heating's.
    await hass.async_add_executor_job(take_out_and_apply, ctx)
    assert sorted(path.name for path in (config / "cave" / ".applied").iterdir()) == [
        "heating.yaml"
    ]
