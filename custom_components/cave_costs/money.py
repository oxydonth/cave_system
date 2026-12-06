"""Cents, rounded once (rule K5).

Every figure is computed exactly, as a fraction, and rounded once to whole cents, half up. Where
parts are shown with their total, the total is rounded and distributed to the parts by the
largest-remainder method, so that the parts always add up to the total shown.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from fractions import Fraction


def cents(euros: Fraction) -> int:
    """Euros as whole cents, rounded half up (half a cent away from zero)."""
    hundredfold = euros * 100
    rounded = math.floor(abs(hundredfold) + Fraction(1, 2))
    return rounded if hundredfold >= 0 else -rounded


def distribute(total: int, parts: Sequence[Fraction]) -> list[int]:
    """``total`` cents split over ``parts`` (exact euros) by the largest-remainder method.

    The parts are first scaled so that they add up to ``total`` exactly; each gets the whole
    cents of its share, and the cents left over go one each to the parts with the largest
    remainders, the earlier part first among equal ones. The result always adds up to ``total``.
    Parts that are all zero share nothing, unless ``total`` is not zero, which then goes evenly.
    """
    if not parts:
        return []
    exact = sum(parts, Fraction(0))
    if exact == 0:
        shares = [Fraction(total, len(parts))] * len(parts)
    else:
        shares = [part * total / exact for part in parts]
    return largest_remainder(total, shares)


def largest_remainder(total: int, shares: Sequence[Fraction]) -> list[int]:
    """Whole cents of ``shares``, exact cents that add up to ``total``: each gets the whole cents
    of its share, and the cents left over go one each to the shares with the largest remainders,
    the earlier share first among equal ones."""
    floors = [math.floor(share) for share in shares]
    left = total - sum(floors)
    order = sorted(range(len(shares)), key=lambda index: (-(shares[index] - floors[index]), index))
    for index in order[:left]:
        floors[index] += 1
    return floors


def euros_text(amount_cents: int) -> str:
    """Cents as euros with two decimals, for messages: ``123456`` gives ``1234.56``."""
    sign = "-" if amount_cents < 0 else ""
    whole, rest = divmod(abs(amount_cents), 100)
    return f"{sign}{whole}.{rest:02d}"
