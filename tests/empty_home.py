"""What a text must not say, because a locked phone shows a notification to anybody (WP90):
that the home is empty."""

from __future__ import annotations

import re
from typing import Final

_AWAY: Final = r"(weg|fort|unterwegs|außer haus|nicht da|nicht zu ?hause|verreist)"
EMPTY_HOME: Final = re.compile(
    "|".join(
        (
            r"\b(nobody|no[ -]one|no phone)\b[^.!?]*\b(home|there)\b",
            r"\b(you|everyone|everybody|all( \w+){0,2}) (have |has )?left\b",
            r"\b(everyone|everybody)\b[^.!?]*\b(left|gone|out)\b",
            r"\b(you are|you're) out\b",
            r"\b(house|home|flat|apartment) is (\w+ )?(empty|deserted)\b",
            r"\bnot at home\b",
            r"\bleft (the )?(home|house|flat|apartment)\b",
            r"\baway\b",
            r"\buntil (someone|somebody) is home\b",
            r"\b(niemand\w*|keiner)\b[^.!?]*\b(zu ?hause|daheim|da)\b",
            r"\bkein\w*\b[^.!?]*\b(zu ?hause|daheim)\b",
            r"\b(zu ?hause|daheim) ist (niemand|keiner)\b",
            rf"\b(du|ihr|alle) (\w+ )?{_AWAY} (bist|seid|sind)\b",
            rf"\b(bist|seid|alle sind) (du |ihr )?(\w+ )?{_AWAY}\b",
            r"\b(haus|wohnung)\b[^.!?]*\b(leer|verlassen)\b",
            r"\bnicht (zu ?hause|daheim)\b",
            r"abwesen",
            r"\b(alle|ihr) (\w+ )?(sind|seid) (\w+ )?gegangen\b",
            rf"\balle \w+ sind (\w+ )?{_AWAY}\b",
            r"\b(niemand\w*|keiner)\b[^.!?]*\b(im haus|in der wohnung)\b",
            r"\b(nobody|no[ -]one) is in\b(?= *([.!?,;]|$))",
            r"\blast \w+ (has )?left\b",
            r"\bbis jemand (zu ?hause|daheim|da) ist\b",
        )
    ),
    re.IGNORECASE,
)
# A holiday says as much. Its words are refused in what is sent; a dashboard may say them.
HOLIDAY: Final = re.compile(r"\b(holidays?|vacation|urlaub\w*|ferien)\b", re.IGNORECASE)


def says_empty_home(text: str, *, holiday: bool = True) -> bool:
    """Whether ``text`` says that the home is empty; ``holiday``: a holiday's words count."""
    said = " ".join(text.split())
    return EMPTY_HOME.search(said) is not None or (holiday and HOLIDAY.search(said) is not None)
