"""The live picture and the still one through the installed ``ring`` integration (concept section
20.3, C6 and C9): from the browser's websocket command to Ring's signalling and back. The picture
itself goes between the browser and Ring and is not part of this."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable
from http import HTTPStatus
from typing import Any

import pytest
from homeassistant.components import camera
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from ring_doorbell.webrtcstream import RingWebRtcStream

from tests.ring.cloud import (
    ANSWER,
    CAMERA_ID,
    CANDIDATE,
    OFFER,
    RECORDING_URL,
    SESSION,
    SIGNALLING,
    TICKET,
    TICKETS,
    Session,
)
from tests.ring.names import LIVE
from tests.ring.rig import Ring

OWN_CANDIDATE = "candidate:7 1 udp 2113937151 192.0.2.9 50001 typ host"


class Browser:
    """The dashboard's side: Home Assistant's websocket."""

    def __init__(self, client: Any) -> None:
        self.client = client

    async def asks(self, command: str, **data: Any) -> dict[str, Any]:
        """Send a command and take the next message, its result."""
        await self.client.send_json_auto_id({"type": command, "entity_id": LIVE, **data})
        return await self.next()

    async def next(self) -> dict[str, Any]:
        async with asyncio.timeout(5):
            found: dict[str, Any] = await self.client.receive_json()
        return found

    async def event(self) -> dict[str, Any]:
        found = await self.next()
        assert found["type"] == "event", found
        event: dict[str, Any] = found["event"]
        return event

    async def opens(self) -> tuple[int, str]:
        """An offer that is taken: the subscription's id and the session's."""
        result = await self.asks("camera/webrtc/offer", offer=OFFER)
        assert result["success"], result
        begun = await self.event()
        assert begun["type"] == "session"
        return result["id"], begun["session_id"]


@pytest.fixture
async def browser(
    ring: Ring, hass_ws_client: Callable[[HomeAssistant], Any], hass: HomeAssistant
) -> AsyncGenerator[Browser]:
    await ring.start()
    ring.cloud.calls.clear()
    client = await hass_ws_client(hass)
    yield Browser(client)
    await client.close()


async def until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(5):
        while not condition():  # noqa: ASYNC110  (what is waited for is a plain attribute)
            await asyncio.sleep(0.005)


async def test_neither_the_start_nor_the_polls_open_a_session(ring: Ring, freezer: Any) -> None:
    await ring.start()
    await ring.minutes(5)

    assert not ring.cloud.asked(TICKET)
    assert ring.cloud.sessions == []


async def test_nothing_is_asked_of_ring_before_the_offer(ring: Ring, browser: Browser) -> None:
    """What the frontend asks before a tap, and the dialog before its offer."""
    said = await browser.asks("camera/capabilities")
    assert said["result"]["frontend_stream_types"] == ["web_rtc"]
    config = await browser.asks("camera/webrtc/get_client_config")
    assert config["success"]
    await ring.settle()

    assert ring.cloud.calls == []
    assert ring.cloud.sessions == []


async def test_an_offer_brings_rings_answer_and_candidates(ring: Ring, browser: Browser) -> None:
    await browser.opens()

    answer = await browser.event()
    candidate = await browser.event()

    # The library turns Ring's answer into one a browser takes: it only receives here.
    assert answer == {"type": "answer", "answer": ANSWER.replace("sendrecv", "sendonly")}
    assert candidate["type"] == "candidate"
    assert candidate["candidate"]["candidate"] == CANDIDATE
    assert candidate["candidate"]["sdpMLineIndex"] == 1

    # One ticket, one websocket opened with it, and the offer as the browser made it.
    assert [(call.host, call.path) for call in ring.cloud.calls] == [
        (TICKETS, TICKET),
        (SIGNALLING, "/ws"),
    ]
    [session] = ring.cloud.sessions
    assert session.ticket == "invented-ticket-1"
    offer = session.received[0]
    assert (offer["method"], offer["body"]["sdp"], offer["body"]["type"]) == (
        "live_view",
        OFFER,
        "offer",
    )
    assert offer["body"]["doorbot_id"] == CAMERA_ID
    await until(lambda: "activate_session" in session.methods())


async def test_the_browsers_candidates_reach_ring(ring: Ring, browser: Browser) -> None:
    _, session_id = await browser.opens()
    await browser.event()
    await browser.event()

    result = await browser.asks(
        "camera/webrtc/candidate",
        session_id=session_id,
        candidate={"candidate": OWN_CANDIDATE, "sdpMLineIndex": 0},
    )

    assert result["success"], result
    [session] = ring.cloud.sessions
    await until(lambda: "ice" in session.methods())
    [sent] = [message for message in session.received if message["method"] == "ice"]
    assert (sent["body"]["ice"], sent["body"]["mlineindex"]) == (OWN_CANDIDATE, 0)
    assert (sent["body"]["session_id"], sent["body"]["doorbot_id"]) == (SESSION, CAMERA_ID)


async def test_the_session_is_kept_alive_until_it_is_closed(
    ring: Ring, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(RingWebRtcStream, "PING_TIME_SECONDS", 0.02)
    subscription, _ = await browser.opens()
    await browser.event()
    [session] = ring.cloud.sessions

    await until(lambda: session.methods().count("ping") >= 3)

    [first, *_] = [message for message in session.received if message["method"] == "ping"]
    assert (first["body"]["session_id"], first["body"]["doorbot_id"]) == (SESSION, CAMERA_ID)
    await browser.client.send_json_auto_id(
        {"type": "unsubscribe_events", "subscription": subscription}
    )
    await until(lambda: session.closed)


@pytest.mark.parametrize("how", ["the dialog", "the browser"])
async def test_closing_ends_the_session_at_ring(ring: Ring, browser: Browser, how: str) -> None:
    subscription, _ = await browser.opens()
    await browser.event()
    [session] = ring.cloud.sessions
    assert not session.closed

    if how == "the dialog":
        await browser.client.send_json_auto_id(
            {"type": "unsubscribe_events", "subscription": subscription}
        )
    else:
        await browser.client.close()

    await until(lambda: session.closed)


async def test_a_second_look_opens_a_session_of_its_own(ring: Ring, browser: Browser) -> None:
    for number in (1, 2):
        subscription, _ = await browser.opens()
        assert (await browser.event())["type"] == "answer"
        assert (await browser.event())["type"] == "candidate"
        await browser.client.send_json_auto_id(
            {"type": "unsubscribe_events", "subscription": subscription}
        )
        assert (await browser.next())["success"]
        await until(lambda: ring.cloud.sessions[-1].closed)
        assert len(ring.cloud.sessions) == number


async def answered_again(browser: Browser) -> None:
    await browser.opens()
    assert (await browser.event())["type"] == "answer"


async def test_a_session_ring_refuses_gives_its_reason(ring: Ring, browser: Browser) -> None:
    async def refuse(session: Session, _offer: dict[str, Any]) -> None:
        await session.say("close", reason={"code": 26, "text": "invented refusal"})

    ring.cloud.on_offer = refuse
    await browser.opens()

    error = await browser.event()

    assert error == {"type": "error", "code": 26, "message": "invented refusal"}
    await until(lambda: ring.cloud.sessions[0].closed)
    ring.cloud.on_offer = ring.cloud.accept
    await answered_again(browser)


@pytest.mark.parametrize("answer", [503, 404])
async def test_without_a_ticket_there_is_an_error_and_no_session(
    ring: Ring, browser: Browser, answer: int
) -> None:
    """The integration hands the library's error on as it is, so Home Assistant has no words for
    it: a failed command, not an event with a reason."""
    ring.cloud.next(TICKET, ring.cloud.status(answer))
    subscription, _ = await browser.opens()

    error = await browser.next()

    assert (error["id"], error["success"]) == (subscription, False)
    assert error["error"]["code"] == "unknown_error"
    assert ring.cloud.sessions == []
    await answered_again(browser)


async def test_a_connection_ring_drops_is_told_to_the_browser(ring: Ring, browser: Browser) -> None:
    await browser.opens()
    await browser.event()
    await browser.event()

    await ring.cloud.sessions[0].socket.close()

    assert (await browser.event())["type"] == "error"


async def test_without_a_subscription_the_still_picture_is_an_error(
    hass: HomeAssistant, ring: Ring, browser: Browser, programs: list[list[str]]
) -> None:
    programs.clear()
    with pytest.raises(HomeAssistantError) as refused:
        await camera.async_get_image(hass, LIVE)

    assert refused.value.translation_key == "no_subscription"
    assert programs == []
    assert ring.cloud.calls == []


async def test_with_a_subscription_the_still_picture_and_the_video_stay_empty(
    hass: HomeAssistant,
    ring: Ring,
    hass_client: Callable[[], Any],
    programs: list[list[str]],
    freezer: Any,
) -> None:
    """With a recording there is an address to read, and the integration asks for FFmpeg. What it
    starts is the command of configuration.yaml that does nothing (C9)."""
    ring.cloud.subscription = True
    ring.cloud.history = [
        {
            "id": 7001,
            "created_at": dt_util.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "kind": "motion",
            "answered": False,
            "recording": {"status": "ready"},
        }
    ]
    await ring.start()
    await ring.minutes(2)
    state = hass.states.get(LIVE)
    assert state is not None
    assert state.attributes["video_url"] == RECORDING_URL
    programs.clear()

    client = await hass_client()
    still = await client.get(f"/api/camera_proxy/{LIVE}")
    assert still.status == HTTPStatus.INTERNAL_SERVER_ERROR
    video = await client.get(f"/api/camera_proxy_stream/{LIVE}")
    assert await video.read() == b""

    assert [program[:3] for program in programs] == [["/bin/false", "-i", RECORDING_URL]] * 2
