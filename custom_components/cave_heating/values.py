"""How a value read from a state or from the state file is taken."""

from __future__ import annotations

import math
from datetime import datetime


def number(value: object) -> float | None:
    """A finite number, or None."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)  # type: ignore[arg-type]
    except TypeError, ValueError, OverflowError:
        return None
    return result if math.isfinite(result) else None


def moment(value: object) -> datetime | None:
    """A time with its time zone, or None."""
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else None
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None
