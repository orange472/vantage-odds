"""Tests for Bolt WebSocket clients."""

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from clients.bolt.base_client import BaseBoltClient, ShutdownMode
from clients.bolt.odds.client import BoltOddsClient
from clients.bolt.odds.types import HandshakeError


class DummyBoltClient(BaseBoltClient):
    WS_URL = "wss://example.test/ws"
    RECEIVE_IDLE_TIMEOUT = 0.01
    RECEIVE_IDLE_CHECK_INTERVAL = 0.01
    QUEUE_PUT_TIMEOUT = 0.01

    async def _handshake(self, ws):
        return None

    def _progress_time(self) -> float:
        # Match the old socket-idle behavior these tests were written against.
        return self._last_receive_time


class TestBoltOddsClient:
    """Core client tests."""

    def test_init_defaults(self):
        client = BoltOddsClient()
        assert client.sports == ["NBA"]
        assert client._running is False

    def test_is_connected_false_initially(self):
        client = BoltOddsClient()
        assert client.is_connected is False

    def test_get_stats_structure(self):
        client = BoltOddsClient()
        stats = client.get_stats()
        assert "connected" in stats
        assert "received" in stats
        assert "processed" in stats

    @pytest.mark.asyncio
    async def test_connect_without_api_key_raises(self):
        client = BoltOddsClient(api_key="")
        with pytest.raises(ValueError, match="BOLT_ODDS_API_KEY"):
            await client.connect(on_message=AsyncMock())

    @pytest.mark.asyncio
    async def test_close_sets_draining_flag(self):
        client = BoltOddsClient()
        await client.close(mode=ShutdownMode.DRAIN)
        assert client._draining is True

    @pytest.mark.asyncio
    async def test_wait_until_connected_timeout(self):
        client = BoltOddsClient()
        result = await client.wait_until_connected(timeout=0.01)
        assert result is False

    @pytest.mark.asyncio
    async def test_wait_until_connected_when_set(self):
        client = BoltOddsClient()
        client._connected.set()
        result = await client.wait_until_connected(timeout=1.0)
        assert result is True


class TestBoltOddsClientMocked:
    """Mocked WebSocket tests."""

    @pytest.mark.asyncio
    async def test_handshake_sends_subscription(self):
        client = BoltOddsClient(api_key="test_key", sports=["NBA"])

        mock_ws = AsyncMock()
        mock_ws.recv = AsyncMock(
            side_effect=[
                '{"action": "socket_connected"}',
                asyncio.CancelledError(),
            ]
        )
        mock_ws.send = AsyncMock()

        mock_ctx = AsyncMock()
        mock_ctx.__aenter__.return_value = mock_ws
        mock_ctx.__aexit__.return_value = None

        with patch(
            "clients.bolt.base_client.websockets.connect",
            return_value=mock_ctx,
        ):
            task = asyncio.create_task(client.connect(on_message=AsyncMock()))
            await asyncio.sleep(0.05)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

        assert mock_ws.send.called
        call_arg = mock_ws.send.call_args[0][0]
        assert "subscribe" in call_arg
        assert "NBA" in call_arg

    @pytest.mark.asyncio
    async def test_invalid_ack_raises_handshake_error(self):
        client = BoltOddsClient(api_key="test_key")

        mock_ws = AsyncMock()
        mock_ws.recv = AsyncMock(return_value='{"action": "wrong"}')

        mock_ctx = AsyncMock()
        mock_ctx.__aenter__.return_value = mock_ws
        mock_ctx.__aexit__.return_value = None

        with patch(
            "clients.bolt.base_client.websockets.connect",
            return_value=mock_ctx,
        ):
            with pytest.raises(HandshakeError, match="Unexpected ACK"):
                await client.connect(on_message=AsyncMock())


class TestBaseBoltClientWatchdog:
    @pytest.mark.asyncio
    async def test_receive_idle_watchdog_reconnects_silent_socket(self):
        client = DummyBoltClient(api_key="test_key")
        client._running = True
        client._connected.set()
        client._last_receive_time = 1.0

        pending = asyncio.Future()

        async def recv_forever():
            return await pending

        mock_ws = AsyncMock()
        mock_ws.recv = recv_forever
        mock_ws.close = AsyncMock()

        with pytest.raises(asyncio.TimeoutError):
            await client._run_loops(mock_ws, AsyncMock())

        assert client.is_connected is False
        assert "progress idle" in (client._last_reconnect_reason or "")
        assert mock_ws.close.called

    @pytest.mark.asyncio
    async def test_full_queue_reconnects_instead_of_blocking_receive(self):
        client = DummyBoltClient(api_key="test_key")
        client.RECEIVE_IDLE_TIMEOUT = None
        client._running = True
        await client._queue.put(b'{"already":"queued"}')

        mock_ws = AsyncMock()
        mock_ws.recv = AsyncMock(return_value=b'{"next":"message"}')

        with pytest.raises(asyncio.TimeoutError):
            await client._receive_loop(mock_ws)

        stats = client.get_stats()
        assert stats["queue_put_timeouts"] == 1
        assert stats["last_reconnect_reason"] == "queue put timeout"
