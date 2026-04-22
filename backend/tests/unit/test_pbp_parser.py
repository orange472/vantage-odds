"""Tests for Bolt PBP parser — filtering and basic parsing."""

from __future__ import annotations

from clients.bolt.pbp.parser import parse_pbp_message

TS = 1700000000.0


class TestParsePBPMessage:
    """Valid messages produce events; noise returns []."""

    def test_new_play_produces_events(self):
        msg = {
            "stream": 2,
            "action": "new_play",
            "universal_id": "08a0bc661896",
            "league": "NBA",
            "play_info": [{"clock": "5:00", "description": "Shot"}],
            "score": {"home": 50, "away": 48},
        }
        result = parse_pbp_message(msg, TS)
        assert len(result) == 1
        assert result[0].event_id == "08a0bc661896"

    def test_stats_produces_event(self):
        msg = {
            "stream": 2,
            "action": "stats",
            "universal_id": "08a0bc661896",
            "league": "NBA",
            "play_info": {"game": {}, "team": {}},
        }
        result = parse_pbp_message(msg, TS)
        assert len(result) == 1
        assert result[0].play_type == "stats"

    def test_connected_returns_empty(self):
        msg = {
            "stream": 4,
            "action": "connected",
            "event": "Game A",
            "universal_id": "abc",
        }
        assert parse_pbp_message(msg, TS) == []

    def test_error_returns_empty(self):
        msg = {
            "action": "error",
            "message": "Cannot subscribe",
        }
        assert parse_pbp_message(msg, TS) == []

    def test_ping_returns_empty(self):
        assert parse_pbp_message({"action": "ping"}, TS) == []

    def test_subscription_updated_returns_empty(self):
        msg = {
            "action": "subscription_updated",
            "message": "OK",
        }
        assert parse_pbp_message(msg, TS) == []

    def test_socket_connected_returns_empty(self):
        msg = {
            "action": "socket_connected",
            "plan": "Trial",
        }
        assert parse_pbp_message(msg, TS) == []

    def test_missing_universal_id_returns_empty(self):
        msg = {
            "stream": 2,
            "action": "new_play",
            "league": "NBA",
        }
        assert parse_pbp_message(msg, TS) == []

    def test_unsupported_league_returns_empty(self):
        msg = {
            "stream": 2,
            "action": "new_play",
            "universal_id": "abc",
            "league": "UNKNOWN",
        }
        assert parse_pbp_message(msg, TS) == []

    def test_error_without_action_returns_empty(self):
        msg = {"error": "PBP not supported"}
        assert parse_pbp_message(msg, TS) == []
