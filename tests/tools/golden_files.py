"""The golden files of the generator: which there are, and how a golden home is read.

The golden homes are ``golden/<name>/`` and ``golden_<name>/``: their input files are the home,
the other files are what the generator is expected to make of it (``GOLDEN``).

A dashboard repeats most of its cards from home to home, so only a few homes (``WHOLE``) have
the whole ``dashboard.yaml``. Every other home has ``dashboard.diff.yaml``: the home it stands
against (``BASES``) and what differs from that home's dashboard, so the views, sections and cards
it exists for and those it lacks. ``golden_dashboard`` puts the two together again into the
home's whole dashboard, which is compared byte for byte.

The generator's own YAML writer writes that rebuilt text, so a fault in the writer would be on
both sides. ``test_golden.py`` therefore also compares, for every home, what the generator built
with what reads back from what it wrote.

``test_golden.py`` compares every file named here. After changing the generator on purpose::

    UPDATE_GOLDEN=1 uv run pytest tests/tools/test_golden.py

and review the diff in Git.

A new home needs an entry in ``GOLDEN`` and, with a dashboard, one in ``BASES`` (the home whose
dashboard is nearest to it). A new home in ``WHOLE`` needs a reason.
"""

import difflib
import json
from pathlib import Path
from typing import Any

import yaml

from tests.tools.dashboard_inputs import FILES
from tools.render_dashboard import (
    NEON,
    WALL,
    automation_files,
    render,
    render_extras_file,
    render_file,
    render_month_file,
    render_wall_file,
)

TOOLS = Path(__file__).parent

# The homes with a whole dashboard: everything at once (also in German), the demo's home and the
# smallest home with a room.
WHOLE = ("every_feature", "demo_home", "one_room")

# Every other home with a dashboard, and the home it is compared against.
BASES = {
    "no_rooms": "one_room",
    "watched": "one_room",
    "weather": "one_room",
    "laundry": "one_room",
    "cooling": "one_room",
    "care": "cooling",
    "garage_no_barrier": "one_room",
    "garage_barrier": "garage_no_barrier",
    "remote": "demo_home",
    "lamps": "remote",
    "mould": "demo_home",
    "all_optional": "demo_home",
    "preheat": "demo_home",
    "insights": "demo_home",
    "costs": "insights",
    "cooling_costs": "insights",
    "measured_costs": "insights",
    "plan": "every_feature",
    "golden_appointments": "one_room",
    "golden_batteries": "one_room",
    "golden_bins": "one_room",
    "golden_household": "one_room",
    "golden_parcels": "one_room",
    "golden_tv": "one_room",
    "golden_hints": "one_room",
    "golden_airing": "golden_hints",
    "golden_dry_air": "no_rooms",
}
DASHBOARD_HOMES = sorted((*WHOLE, *BASES))

_WALLS = ("wall.yaml", "neon.yaml")
_WITH_A_WALL = (*_WALLS, "month.yaml")

# Every expected file but the dashboards, by home.
_OTHER_FILES: dict[str, tuple[str, ...]] = {
    "every_feature": (*_WITH_A_WALL, "dashboard_de.yaml", "extras.yaml", "extras_de.yaml"),
    "demo_home": (*_WITH_A_WALL, "extras.yaml"),
    "no_rooms": _WITH_A_WALL,
    "plan": _WITH_A_WALL,
    "month_full": ("month.yaml", "month.de.yaml"),
    "lamps": ("automations.yaml",),
    "remote": ("automations.yaml",),
    "dusk": ("automations.yaml",),
    "lived_in": ("automations.yaml",),
    "golden_appointments": (*_WALLS, "automations.yaml"),
    "golden_bins": _WALLS,
    "golden_household": _WALLS,
    "golden_parcels": _WALLS,
    "golden_tv": _WALLS,
}

WHOLE_FILE, DIFF_FILE = "dashboard.yaml", "dashboard.diff.yaml"


def dashboard_file(home: str) -> str:
    return WHOLE_FILE if home in WHOLE else DIFF_FILE


#: Every expected file of every golden home.
GOLDEN: dict[str, tuple[str, ...]] = {
    home: (
        *((dashboard_file(home),) if home in DASHBOARD_HOMES else ()),
        *_OTHER_FILES.get(home, ()),
    )
    for home in sorted({*DASHBOARD_HOMES, *_OTHER_FILES})
}


def folder(home: str) -> Path:
    return TOOLS / home if home.startswith("golden_") else TOOLS / "golden" / home


# ------------------------------------------------------------------------------------- rendering
def _inputs(home: str) -> dict[str, Path]:
    """The optional files the home has, by name."""
    found = {name: folder(home) / f"{name}.yaml" for name in FILES}
    return {name: path for name, path in found.items() if path.is_file()}


def render_golden(home: str, file: str) -> str:
    """What the generator makes today of the home, for one of its expected files; for either
    name of the dashboard the whole dashboard."""
    source = folder(home) / "heating.yaml"
    paths: dict[str, Any] = _inputs(home)
    language = "de" if file.endswith(("_de.yaml", ".de.yaml")) else "en"
    if file in (WHOLE_FILE, DIFF_FILE, "dashboard_de.yaml"):
        return render_file(source, language=language, **paths)
    if file in _WALLS:
        look = NEON if file == "neon.yaml" else WALL
        return render_wall_file(source, look=look, **paths)
    if file.startswith("month"):
        return render_month_file(source, language=language, **paths)
    if file.startswith("extras"):
        return render_extras_file(source, paths, language)
    assert file == "automations.yaml", file
    made = automation_files(source, **paths)
    wanted = "household.yaml" if "household" in paths else "lamps.yaml"
    assert list(made) == [wanted], f"{home}: the generator makes {list(made)}"
    return made[wanted]


# ------------------------------------------------------------------- a dashboard and its parts
type Part = tuple[str, str, dict[str, Any]]
"""A part of a dashboard: its key, its kind (``top``, ``view``, ``section``, ``card`` or
``panel``, a card of a view without sections) and its content without the parts inside it."""


class OutOfDate(Exception):
    """A ``dashboard.diff.yaml`` that does not fit the dashboard it stands against."""


def _label(kind: str, content: dict[str, Any], cards: list[dict[str, Any]]) -> str:
    """What a part is, without what a change inside it would alter: a view by its path, a section
    by its first heading (``cards``), a card by its type with its heading, entity or title, else
    the first entity it shows or follows."""
    if kind == "view":
        return str(content.get("path", ""))
    if kind == "section":
        return str(next((card["heading"] for card in cards if card["type"] == "heading"), ""))
    if kind == "top":
        return ""
    for name in ("heading", "entity", "title", "path", "entity_id", "entities"):
        value = content.get(name)
        if isinstance(value, list) and value:
            value = value[0]
        if isinstance(value, dict):
            value = value.get("entity")
        if isinstance(value, str):
            return f"{content['type']} {value}"
    return str(content["type"])


def parts(text: str) -> list[Part]:
    """The dashboard of ``text`` as a flat list, in order. Every key is there once."""
    header = "".join(line for line in text.splitlines(keepends=True) if line.startswith("#"))
    dashboard: dict[str, Any] = yaml.safe_load(text)
    found: list[Part] = []
    seen: dict[str, int] = {}
    path = ""

    def add(kind: str, content: dict[str, Any], cards: list[dict[str, Any]] | None = None) -> None:
        key = f"{path}: {kind} {_label(kind, content, cards or [])}".strip()
        seen[key] = seen.get(key, 0) + 1
        found.append((key if seen[key] == 1 else f"{key} #{seen[key]}", kind, content))

    add("top", {"header": header, "dashboard": {**dashboard, "views": []}})
    for view in dashboard["views"]:
        path = view["path"]
        add("view", {name: [] if name in ("sections", "cards") else v for name, v in view.items()})
        for section in view.get("sections", []):
            add("section", {**section, "cards": []}, section["cards"])
            for card in section["cards"]:
                add("card", card)
        for card in view.get("cards", []):
            add("panel", card)
    return found


def assemble(found: list[tuple[str, dict[str, Any]]]) -> str:
    """The dashboard's text from its parts' kinds and contents."""
    (_, top), *rest = found
    dashboard = json.loads(json.dumps(top["dashboard"]))
    for kind, content in rest:
        content = json.loads(json.dumps(content))
        if kind == "view":
            dashboard["views"].append(content)
        elif kind == "section":
            dashboard["views"][-1]["sections"].append(content)
        elif kind == "card":
            dashboard["views"][-1]["sections"][-1]["cards"].append(content)
        else:
            dashboard["views"][-1]["cards"].append(content)
    return render(dashboard, top["header"])


# ------------------------------------------------------------------------------------ the diff
def diff(base_home: str, base: str, text: str) -> str:
    """``dashboard.diff.yaml`` for the dashboard ``text`` against ``base``, that of
    ``base_home``."""
    old, new = parts(base), parts(text)
    matcher = difflib.SequenceMatcher(
        None,
        [json.dumps(part[1:]) for part in old],
        [json.dumps(part[1:]) for part in new],
        autojunk=False,
    )
    changes = [
        {
            "after": old[start - 1][0] if start else None,
            "without": [key for key, _, _ in old[start:end]],
            "with": [{kind: content} for _, kind, content in new[first:last]],
        }
        for tag, start, end, first, last in matcher.get_opcodes()
        if tag != "equal"
    ]
    header = (
        f"# The dashboard of this golden home: that of {base_home} with these changes.\n"
        "# tests/tools/golden_files.py; UPDATE_GOLDEN=1 writes it.\n"
    )
    return render({"against": base_home, "changes": changes}, header)


def apply(base_home: str, base: str, changes: str) -> str:
    """The dashboard that the ``dashboard.diff.yaml`` ``changes`` makes of ``base``, the
    dashboard of ``base_home``. A diff that is not that, or cannot be read, is ``OutOfDate``."""
    try:
        return _apply(base_home, base, yaml.safe_load(changes))
    except (yaml.YAMLError, AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
        raise OutOfDate(f"the diff cannot be read ({type(error).__name__})") from error


def _apply(base_home: str, base: str, diff_file: Any) -> str:
    if diff_file["against"] != base_home:
        raise OutOfDate(f"the diff is against {diff_file['against']!r}, BASES says {base_home!r}")
    old = parts(base)
    at = {key: index for index, (key, _, _) in enumerate(old)}
    result: list[tuple[str, dict[str, Any]]] = []
    done = 0
    for change in diff_file["changes"]:
        after = change["after"]
        if after is not None and after not in at:
            raise OutOfDate(f"the other dashboard has no {after!r}")
        start = 0 if after is None else at[after] + 1
        end = start + len(change["without"])
        if start < done or [key for key, _, _ in old[start:end]] != change["without"]:
            raise OutOfDate(f"after {after!r} the other dashboard is not as the diff says")
        result += [(kind, content) for _, kind, content in old[done:start]]
        result += [(kind, content) for item in change["with"] for kind, content in item.items()]
        done = end
    result += [(kind, content) for _, kind, content in old[done:]]
    return assemble(result)


def golden_dashboard(home: str) -> str:
    """The expected dashboard of a golden home, whole, from the committed files."""
    text = (folder(home) / dashboard_file(home)).read_text(encoding="utf-8")
    if home in WHOLE:
        return text
    return apply(BASES[home], golden_dashboard(BASES[home]), text)
