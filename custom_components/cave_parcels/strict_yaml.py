"""How a configuration file's YAML is read: the one rule of the integrations' files.

Each integration that reads its file with this has its own copy of this file; a test keeps the
copies identical. It imports nothing from Home Assistant, so the validators can use it.

It reads YAML 1.1 as PyYAML's safe loader does, with these differences:

- A value with a colon is never taken for a number: ``10:00`` stays the text ``10:00``, where
  YAML 1.1 reads it as the base-60 number 600. So a time needs no quotes.
- A field written twice in one mapping is an error, instead of the last one winning.
- A merge key (``<<``) is an error.
"""

from __future__ import annotations

import re
from typing import Any, Final

import yaml

_NUMBERS: Final = ("tag:yaml.org,2002:int", "tag:yaml.org,2002:float")
# Put before a number's pattern: a value with a colon in it does not match it.
_NO_COLON: Final = r"(?![^:]*:)"


class _Loader(yaml.SafeLoader):
    """PyYAML's safe loader with the differences above."""


_Loader.yaml_implicit_resolvers = {
    first: [
        (tag, re.compile(_NO_COLON + regexp.pattern, regexp.flags) if tag in _NUMBERS else regexp)
        for tag, regexp in resolvers
    ]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def _mapping(loader: _Loader, node: yaml.MappingNode) -> dict[Any, Any]:
    seen: set[object] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=True)
        if isinstance(key, str) and key in seen:
            raise yaml.MarkedYAMLError(
                problem="a field is written twice", problem_mark=key_node.start_mark
            )
        seen.add(key if isinstance(key, str) else id(key_node))
    loader.flatten_mapping(node)
    return loader.construct_mapping(node)


_Loader.add_constructor("tag:yaml.org,2002:map", _mapping)


def load(text: str) -> Any:
    """The data of the YAML in ``text``. Raises what PyYAML raises: ``yaml.YAMLError``, and for
    some broken values ``RecursionError`` or ``ValueError``."""
    return yaml.load(text, Loader=_Loader)  # noqa: S506  (a SafeLoader subclass)
