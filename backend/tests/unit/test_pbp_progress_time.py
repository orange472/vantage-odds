"""Regression tests for the two false-positive init bugs the progress-time
rewrite would otherwise have shipped.

Bug A (cold start): ``_last_event_time`` defaults to ``0.0``. The first
``connected`` control frame makes ``subscribed_games > 0`` but does NOT
update ``_last_event_time`` via the parsed-event path, so without Fix A
the watchdog would compute ``monotonic() - 0.0`` ≈ process uptime and
fire immediately on the first subscription confirmation of a slow
game (pre-tip, timeout, etc.).

Bug B (stale across reconnect): ``_last_event_time`` is not reset in
``_handshake`` by default. After a long outage (hours), the stale
pre-outage timestamp survives and trips the watchdog instantly on the
next connect, producing a reconnect loop.

These tests poke the client state directly; they do not involve a real
WebSocket.
"""

from __future__ import annotations

import time
from unittest.mock import AsyncMock

import pytest

from clients.bolt.pbp.client import BoltPBPClient


def test_progress_time_returns_monotonic_when_no_subscriptions():
    """Idle-by-design: no subscribed games → suppress watchdog."""
    client = BoltPBPClient(api_key="test")
    assert not client._subscribed_games

    t0 = time.monotonic()
    progress = client._progress_time()
    t1 = time.monotonic()

    assert t0 <= progress <= t1


def test_progress_time_returns_last_event_time_when_subscribed():
    """Subscribed → watchdog watches the parsed-event timestamp."""
    client = BoltPBPClient(api_key="test")
    client._subscribed_games.add("Knicks vs Nets")
    client._last_event_time = 12345.0

    assert client._progress_time() == 12345.0


def test_first_subscription_confirmation_seeds_last_event_time_fix_a():
    """Fix A: first ``connected`` frame must bump ``_last_event_time``.

    Without this, a slow game that hasn't produced a first play would
    trip the watchdog instantly because ``_last_event_time`` is still
    ``0.0`` and ``monotonic() - 0.0`` exceeds any sane threshold.
    """
    client = BoltPBPClient(api_key="test")
    client._last_event_time = 0.0

    before = time.monotonic()
    client._handle_control_message({"action": "connected", "event": "Game A"})
    after = time.monotonic()

    assert "Game A" in client._subscribed_games
    assert before <= client._last_event_time <= after


def test_subsequent_subscription_does_not_overwrite_last_event_time():
    """Only the first 0→1 transition seeds; later confirms must not mask stalls.

    If a second ``connected`` overwrote ``_last_event_time`` to "now,"
    an already-stalled stream with one live subscription would appear
    fresh when a new game subscribed, hiding a real stall.
    """
    client = BoltPBPClient(api_key="test")
    client._handle_control_message({"action": "connected", "event": "Game A"})
    first_seed = client._last_event_time

    time.sleep(0.01)
    client._handle_control_message({"action": "connected", "event": "Game B"})

    assert client._last_event_time == first_seed


@pytest.mark.asyncio
async def test_handshake_resets_last_event_time_fix_b():
    """Fix B: ``_handshake`` must reseed ``_last_event_time`` on reconnect.

    Without this, a reconnect after a long outage carries the stale
    pre-outage timestamp forward. On the next watchdog tick
    (post-subscription), ``monotonic() - stale`` is huge and fires
    instantly → reconnect loop.

    Drives the real ``_handshake`` coroutine with an ``AsyncMock`` ws,
    so if the reset line is deleted from the implementation this test
    will fail — which is the whole point of a regression test.
    """
    client = BoltPBPClient(api_key="test")

    stale = time.monotonic() - 3600.0
    client._last_event_time = stale
    client._subscribed_games.add("old game")
    client._pending_subscriptions.add("old game")
    client._confirmed_streams[2] = 1

    mock_ws = AsyncMock()
    mock_ws.recv = AsyncMock(return_value='{"action":"socket_connected"}')

    await client._handshake(mock_ws)

    assert client._last_event_time > stale
    assert not client._subscribed_games
    assert not client._pending_subscriptions
    assert not client._confirmed_streams


def test_error_control_message_does_not_advance_progress_time():
    """``error`` frames arrive even during real stalls — must not mask them."""
    client = BoltPBPClient(api_key="test")
    client._subscribed_games.add("Game A")
    client._last_event_time = 42.0

    client._handle_control_message(
        {"action": "error", "message": "subscription rejected"}
    )

    assert client._last_event_time == 42.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
