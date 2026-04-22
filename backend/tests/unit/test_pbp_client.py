"""Tests for BoltPBPClient.fetch_games (game discovery)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

import httpx
import pytest

from clients.bolt.pbp import client as pbp_client_module
from clients.bolt.pbp.client import BoltPBPClient

EASTERN = ZoneInfo("America/New_York")


class TestFetchGames:
    """Test game discovery via Bolt REST endpoint."""

    def _mock_http(self, response_data: dict):
        """Create mocked httpx client returning given data."""
        mock_resp = AsyncMock()
        mock_resp.json = Mock(return_value=response_data)
        mock_resp.raise_for_status = Mock()

        mock_client = AsyncMock()
        mock_client.get.return_value = mock_resp
        mock_client.__aenter__.return_value = mock_client
        mock_client.__aexit__.return_value = None
        return mock_client

    @pytest.mark.asyncio
    async def test_filters_by_sport(self):
        data = {
            "Game A": {
                "sport": "NBA",
                "universal_id": "abc",
                "game": "Team A vs Team B, 2026-04-10, 07",
            },
            "Game B": {
                "sport": "UFC",
                "universal_id": "def",
                "game": "Fighter X vs Fighter Y",
            },
            "Game C": {
                "sport": "NBA",
                "universal_id": "ghi",
                "game": "Team C vs Team D, 2026-04-10, 08",
            },
        }

        with patch(
            "clients.bolt.pbp.client.httpx.AsyncClient",
            return_value=self._mock_http(data),
        ):
            client = BoltPBPClient(api_key="test")
            result = await client.fetch_games("NBA")

        # Hand-computed: 2 NBA games, keyed by uid
        assert len(result) == 2
        assert result["abc"] == "Team A vs Team B, 2026-04-10, 07"
        assert result["ghi"] == "Team C vs Team D, 2026-04-10, 08"
        assert "def" not in result

    @pytest.mark.asyncio
    async def test_skips_entries_without_uid(self):
        data = {
            "Game A": {
                "sport": "NBA",
                "game": "Team A vs Team B",
            },
        }

        with patch(
            "clients.bolt.pbp.client.httpx.AsyncClient",
            return_value=self._mock_http(data),
        ):
            client = BoltPBPClient(api_key="test")
            result = await client.fetch_games()

        assert result == {}

    @pytest.mark.asyncio
    async def test_skips_non_dict_values(self):
        data = {
            "Game A": "not a dict",
            "Game B": {
                "sport": "NBA",
                "universal_id": "abc",
                "game": "X vs Y",
            },
        }

        with patch(
            "clients.bolt.pbp.client.httpx.AsyncClient",
            return_value=self._mock_http(data),
        ):
            client = BoltPBPClient(api_key="test")
            result = await client.fetch_games()

        assert len(result) == 1
        assert result["abc"] == "X vs Y"

    @pytest.mark.asyncio
    async def test_raises_on_http_error(self):
        error = httpx.HTTPStatusError(
            "Server error",
            request=Mock(),
            response=Mock(status_code=500),
        )
        mock_resp = AsyncMock()
        mock_resp.raise_for_status = Mock(side_effect=error)

        mock_client = AsyncMock()
        mock_client.get.return_value = mock_resp
        mock_client.__aenter__.return_value = mock_client
        mock_client.__aexit__.return_value = None

        with patch(
            "clients.bolt.pbp.client.httpx.AsyncClient",
            return_value=mock_client,
        ):
            client = BoltPBPClient(api_key="test")
            with pytest.raises(httpx.HTTPStatusError):
                await client.fetch_games()

    @pytest.mark.asyncio
    async def test_filters_active_window_and_caps_subscriptions(self, monkeypatch):
        now = datetime(2026, 4, 16, 12, 0, tzinfo=EASTERN)
        monkeypatch.setattr(pbp_client_module, "_now_eastern", lambda: now)

        data = {
            "stale": {
                "sport": "NBA",
                "universal_id": "stale",
                "game": "Stale vs Old, 2026-04-16, 02",
                "when": "2026-04-16, 02:30 AM",
            },
            "future": {
                "sport": "NBA",
                "universal_id": "future",
                "game": "Future vs Later, 2026-04-17, 06",
                "when": "2026-04-17, 06:00 AM",
            },
        }
        for i in range(22):
            start = now + timedelta(minutes=i)
            data[f"game-{i:02d}"] = {
                "sport": "NBA",
                "universal_id": f"game-{i:02d}",
                "game": f"Team {i:02d} vs Opp {i:02d}, 2026-04-16, 12",
                "when": start.strftime("%Y-%m-%d, %I:%M %p"),
            }

        with patch(
            "clients.bolt.pbp.client.httpx.AsyncClient",
            return_value=self._mock_http(data),
        ):
            client = BoltPBPClient(api_key="test")
            result = await client.fetch_games("NBA")

        assert list(result) == [f"game-{i:02d}" for i in range(20)]
        assert "stale" not in result
        assert "future" not in result


class TestPBPSubscriptions:
    @pytest.mark.asyncio
    async def test_subscribe_games_waits_for_provider_confirmation(self):
        client = BoltPBPClient(api_key="test")
        client._ws = AsyncMock()

        await client.subscribe_games(["Game A", "Game A"])

        assert client._pending_subscriptions == {"Game A"}
        assert client._subscribed_games == set()

        payload = json.loads(client._ws.send.call_args[0][0])
        assert payload == {
            "action": "subscribe",
            "filters": {"games": ["Game A"]},
        }

        client._handle_control_message(
            {"action": "connected", "event": "Game A", "stream": 4}
        )

        assert client._pending_subscriptions == set()
        assert client._subscribed_games == {"Game A"}
        assert client.get_pbp_stats()["confirmed_streams"] == {4: 1}

    def test_subscription_errors_remain_retryable(self):
        client = BoltPBPClient(api_key="test")
        client._pending_subscriptions.add("Game B")

        client._handle_control_message(
            {
                "action": "error",
                "message": "Cannot subscribe to play by play for Game B. Code 1",
            }
        )

        assert client._pending_subscriptions == {"Game B"}
        assert client._subscribed_games == set()
        assert client.get_pbp_stats()["subscription_errors"] == [
            "Cannot subscribe to play by play for Game B. Code 1"
        ]

    @pytest.mark.asyncio
    async def test_handshake_clears_confirmed_subscriptions_per_connection(self):
        client = BoltPBPClient(api_key="test")
        client._subscribed_games.add("Old Game")
        client._pending_subscriptions.add("Pending Game")
        client._confirmed_streams[4] = 1

        mock_ws = AsyncMock()
        mock_ws.recv = AsyncMock(return_value='{"action":"socket_connected"}')

        await client._handshake(mock_ws)

        assert client._subscribed_games == set()
        assert client._pending_subscriptions == set()
        assert client._confirmed_streams == {}

    @pytest.mark.asyncio
    async def test_sync_games_retries_unconfirmed_games(self):
        client = BoltPBPClient(api_key="test")
        client._ws = AsyncMock()
        client.fetch_games = AsyncMock(return_value={"a": "Game A", "b": "Game B"})
        client._subscribed_games.add("Game A")

        await client.sync_games()

        payload = json.loads(client._ws.send.call_args[0][0])
        assert payload == {
            "action": "subscribe",
            "filters": {"games": ["Game B"]},
        }
        assert client._tracked == {"a": "Game A", "b": "Game B"}
