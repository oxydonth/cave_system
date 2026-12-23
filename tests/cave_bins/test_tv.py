"""Only the message about the next day's bins goes to the TV (concept section 23.2, F14)."""

from __future__ import annotations

from tests.cave_bins.test_integration import (
    EVE,
    Home,
    at,
    home,  # noqa: F401  (a fixture)
)


async def test_the_bins_of_tomorrow_go_to_the_tv(home: Home) -> None:  # noqa: F811
    await home.start(at(EVE, 9))

    await home.to(at(EVE, 17))

    (call,) = home.sent
    assert call.data["tv"] is True


async def test_a_message_about_dates_that_run_out_does_not(home: Home) -> None:  # noqa: F811
    await home.start(at(EVE, 9), dates={"paper": (EVE,)})

    await home.to(at(EVE, 17))
    await home.to(at(EVE.replace(day=EVE.day + 1), 17))

    assert home.sent
    assert not any(call.data.get("tv") for call in home.sent)
