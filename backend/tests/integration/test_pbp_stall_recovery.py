"""Gate 1 integration test: reproduce the silent-stall production bug.

Goal: prove that when Bolt's WebSocket keeps sending non-event control
frames (``new_play`` with empty ``play_info``, ``subscription_updated``,
``error``) while the real play stream is dormant, the client reconnects
on its own. The old watchdog tracked raw ``ws.recv()`` activity and
would NOT fire under these conditions — so if the fake server emits
empty frames *faster* than ``RECEIVE_IDLE_TIMEOUT``, passing this test
is only possible with the event-idle watchdog.

This is the exact production failure mode the user reported.
"""

from __future__ import annotations

import asyncio
import socket

import orjson
import pytest
from websockets.asyncio.server import ServerConnection, serve

from clients.bolt.pbp.client import BoltPBPClient

pytestmark = pytest.mark.asyncio


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def _send(ws: ServerConnection, msg: dict) -> None:
    await ws.send(orjson.dumps(msg).decode())


async def _empty_frame_server(ws: ServerConnection) -> None:
    """Handshake + subscribe + empty ``new_play`` frames forever.

    Every frame is a raw ``ws.recv()`` event (would keep the old
    socket-idle watchdog from firing), but no frame parses to a
    PlayEvent because ``play_info`` is empty — so the new event-idle
    watchdog must catch the stall.
    """
    await _send(ws, {"action": "socket_connected"})
    sub_raw = await ws.recv()
    sub = orjson.loads(sub_raw)
    for label in sub.get("filters", {}).get("games", []):
        await _send(ws, {"action": "connected", "event": label, "stream": 4})

    # Emit empty-payload frames every 0.25 s — well below
    # RECEIVE_IDLE_TIMEOUT used in the test below.
    try:
        while True:
            await asyncio.sleep(0.25)
            await _send(
                ws,
                {
                    "action": "new_play",
                    "universal_id": "uid1",
                    "event": "Game A",
                    "league": "NBA",
                    "stream": 4,
                    "action_id": "0",
                    "play_info": [],  # parses to []
                },
            )
    except Exception:
        return


async def _never_confirm_server(ws: ServerConnection) -> None:
    """Accepts subscribe but never sends ``connected`` — subscribed_games stays 0."""
    await _send(ws, {"action": "socket_connected"})
    await ws.recv()  # consume subscribe, ignore
    try:
        while True:
            await asyncio.sleep(0.25)
            # Still emit raw traffic so socket-idle would not fire.
            await _send(ws, {"action": "subscription_updated"})
    except Exception:
        return


async def test_stall_fires_reconnect_with_empty_frames():
    """Core regression: empty frames arrive faster than RECEIVE_IDLE_TIMEOUT
    yet reconnect fires. Proves the event-idle watchdog is doing the
    right thing and that the fix is not accidentally passing via the
    old socket-idle path."""
    port = _free_port()

    async def handler(ws):
        await _empty_frame_server(ws)

    server = await serve(handler, "127.0.0.1", port)

    client = BoltPBPClient(api_key="test")
    client.WS_URL = f"ws://127.0.0.1:{port}"  # type: ignore[misc]
    # Make the test run quickly: watchdog fires at ~1 s of event idle,
    # but socket sees a frame every 0.25 s → socket-idle never trips.
    client.RECEIVE_IDLE_TIMEOUT = 1.0  # type: ignore[misc]
    client.RECEIVE_IDLE_CHECK_INTERVAL = 0.25  # type: ignore[misc]
    client.games = ["Game A"]

    async def on_msg(_events):
        pass

    connect_task = asyncio.create_task(client.connect(on_message=on_msg))
    try:
        # Run long enough for at least one stall + reconnect cycle.
        await asyncio.sleep(3.0)

        stats = client.get_stats()

        # The proof the fix works for the right reason — two things together:
        # 1. Socket was NOT silent (seconds_since_receive well under the timeout).
        #    This is what rules out "maybe the old socket-idle watchdog
        #    would have fired too" — it would not have, because empty
        #    frames arrive every 0.25 s.
        since_recv = stats.get("seconds_since_receive")
        assert since_recv is not None and since_recv < 1.0, (
            f"socket-idle path would have also fired (seconds_since_receive={since_recv})"
        )
        # 2. The new event-idle watchdog DID fire — reconnect attempted.
        #    (We don't assert on last_reconnect_reason here because that
        #    string gets overwritten by each subsequent disconnect, and
        #    across several watchdog cycles the most recent reason ends
        #    up being tenacity's graceful-close, not the idle trigger.)
        assert stats["reconnect_attempts"] >= 1, (
            f"event-idle watchdog did not fire (stats={stats})"
        )
    finally:
        await client.close()
        server.close()
        await server.wait_closed()
        connect_task.cancel()
        await asyncio.gather(connect_task, return_exceptions=True)


async def test_never_confirmed_subscription_does_not_reconnect():
    """Bug A regression: while ``subscribed_games == 0``, the watchdog
    must NOT fire no matter how long we wait. This is idle-by-design —
    the client has nothing to complain about yet."""
    port = _free_port()

    async def handler(ws):
        await _never_confirm_server(ws)

    server = await serve(handler, "127.0.0.1", port)

    client = BoltPBPClient(api_key="test")
    client.WS_URL = f"ws://127.0.0.1:{port}"  # type: ignore[misc]
    client.RECEIVE_IDLE_TIMEOUT = 1.0  # type: ignore[misc]
    client.RECEIVE_IDLE_CHECK_INTERVAL = 0.25  # type: ignore[misc]
    client.games = ["Game A"]

    async def on_msg(_events):
        pass

    connect_task = asyncio.create_task(client.connect(on_message=on_msg))
    try:
        await asyncio.sleep(2.5)  # well past RECEIVE_IDLE_TIMEOUT
        stats = client.get_stats()
        # Subscription never confirmed → no expectation of events → no reconnect.
        assert stats["reconnect_attempts"] == 0
        # But the subscription IS flagged as pending → health signal still works.
        pbp_stats = client.get_pbp_stats()
        assert pbp_stats["subscribed_games"] == 0
        assert pbp_stats["pending_subscriptions"] >= 1
    finally:
        await client.close()
        server.close()
        await server.wait_closed()
        connect_task.cancel()
        await asyncio.gather(connect_task, return_exceptions=True)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
