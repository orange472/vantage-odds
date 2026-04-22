"""Tests for PBP parser using real BoltOdds message schemas."""

from __future__ import annotations

from clients.bolt.pbp.parser import (
    _content_hash,
    _seconds_to_clock,
    _seconds_to_period,
    parse_pbp_message,
)

TS = 1700000000.0  # fixed timestamp for deterministic tests


# -- Sample messages from BoltOdds docs (exact JSON) --

STREAM2_NEW_PLAY = {
    "stream": 2,
    "action": "new_play",
    "event": "Houston Rockets vs Los Angeles Clippers, 2025-12-11, 08",
    "universal_id": "08a0bc661896",
    "league": "NBA",
    "state": "new_play",
    "play_info": [
        {
            "clock": "00:00",
            "description": "End of 3rd Quarter.",
            "isEndOfPeriod": True,
        }
    ],
    "play_start": "",
    "play_end": "",
    "score": {"home": 80, "away": 82},
}

STREAM2_STATS = {
    "stream": 2,
    "action": "stats",
    "event": "Houston Rockets vs Los Angeles Clippers, 2025-12-11, 08",
    "universal_id": "08a0bc661896",
    "league": "NBA",
    "state": "",
    "play_info": {
        "game": {
            "threePointsAtt": 54,
            "rebounds": 55,
            "offensiveRebounds": 20,
            "defensiveRebounds": 35,
            "twoPointsAtt": 66,
            "personalFouls": 25,
            "freeThrowsAtt": 28,
            "freeThrowsMade": 23,
            "points": 162,
        },
        "team": {
            "away": {
                "threePointsAtt": 29,
                "rebounds": 19,
                "offensiveRebounds": 5,
                "personalFouls": 12,
            },
            "home": {
                "rebounds": 36,
                "defensiveRebounds": 21,
                "twoPointsAtt": 39,
                "offensiveRebounds": 15,
            },
        },
    },
    "play_start": "",
    "play_end": "",
    "action_id": "",
}

STREAM4_NEW_PLAY = {
    "stream": 4,
    "action": "new_play",
    "event": "Washington Wizards vs Miami Heat, 2026-04-10, 07",
    "universal_id": "a116a85df058",
    "home": "Washington Wizards",
    "away": "Miami Heat",
    "league": "NBA",
    "state": "new_play",
    "play_info": [
        {
            "type": "attempt_missed",
            "team": "home",
            "points": 2,
            "seconds": 1794,
            "name": "Attempt missed",
            "X": 6,
            "Y": 38,
            "time": 30,
        }
    ],
    "score": {"home": 73, "away": 87},
}

STREAM4_MATCH_ENDED = {
    "stream": 4,
    "action": "new_play",
    "event": "Charlotte Hornets vs Miami Heat, 2026-04-14, 07",
    "universal_id": "93be0c6b6de3",
    "home": "Charlotte Hornets",
    "away": "Miami Heat",
    "league": "NBA",
    "state": "new_play",
    "play_info": [
        {
            "type": "match_ended",
            "team": "",
            "points": 0,
            "seconds": 0,
            "name": "Match end",
        }
    ],
    "score": {"home": 127, "away": 126},
}

STREAM4_PERIOD_SCORE = {
    "stream": 4,
    "action": "new_play",
    "event": "Charlotte Hornets vs Miami Heat, 2026-04-14, 07",
    "universal_id": "93be0c6b6de3",
    "home": "Charlotte Hornets",
    "away": "Miami Heat",
    "league": "NBA",
    "state": "new_play",
    "play_info": [
        {
            "type": "periodscore",
            "team": "",
            "points": 0,
            "seconds": 0,
            "name": "Extra time",
        }
    ],
    "score": {"home": 127, "away": 126},
}

parse = parse_pbp_message  # alias for brevity


# -- Parser tests --


class TestNBAPlayNormalizerStream2:
    """Stream 2 new_play messages."""

    def test_new_play_returns_one_event(self):
        events = parse(STREAM2_NEW_PLAY, TS)
        assert len(events) == 1

    def test_new_play_fields(self):
        event = parse(STREAM2_NEW_PLAY, TS)[0]
        assert event.event_id == "08a0bc661896"
        assert event.provider == "bolt"
        assert event.sport == "NBA"
        assert event.game_label == (
            "Houston Rockets vs Los Angeles Clippers, 2025-12-11, 08"
        )
        assert event.clock == "00:00"
        assert event.score_home == 80
        assert event.score_away == 82
        assert event.play_type == "new_play"
        assert event.description == "End of 3rd Quarter."
        assert event.stream == 2

    def test_end_of_period_in_details(self):
        event = parse(STREAM2_NEW_PLAY, TS)[0]
        assert event.details["is_end_of_period"] is True
        assert event.details["raw_state"] == "new_play"

    def test_content_hash_is_stable(self):
        e1 = parse(STREAM2_NEW_PLAY, TS)[0]
        e2 = parse(STREAM2_NEW_PLAY, TS + 999)[0]
        assert e1.content_hash == e2.content_hash

    def test_non_nba_returns_empty(self):
        msg = {**STREAM2_NEW_PLAY, "league": "NFL"}
        assert parse(msg, TS) == []


class TestNBAPlayNormalizerStream2Stats:
    """Stream 2 stats messages."""

    def test_stats_returns_one_event(self):
        events = parse(STREAM2_STATS, TS)
        assert len(events) == 1

    def test_stats_play_type(self):
        event = parse(STREAM2_STATS, TS)[0]
        assert event.play_type == "stats"
        assert event.stream == 2

    def test_stats_details_game(self):
        event = parse(STREAM2_STATS, TS)[0]
        game = event.details["game"]
        assert game["threePointsAtt"] == 54
        assert game["rebounds"] == 55
        assert game["points"] == 162

    def test_stats_details_team(self):
        event = parse(STREAM2_STATS, TS)[0]
        team = event.details["team"]
        assert team["away"]["threePointsAtt"] == 29
        assert team["home"]["rebounds"] == 36

    def test_stats_content_hash_changes_with_payload(self):
        e1 = parse(STREAM2_STATS, TS)[0]
        msg = {
            **STREAM2_STATS,
            "play_info": {
                **STREAM2_STATS["play_info"],
                "game": {**STREAM2_STATS["play_info"]["game"], "points": 163},
            },
        }
        e2 = parse(msg, TS + 10)[0]
        assert e1.content_hash != e2.content_hash


class TestNBAPlayNormalizerStream4:
    """Stream 4 new_play messages with shot coordinates."""

    def test_stream4_returns_one_event(self):
        events = parse(STREAM4_NEW_PLAY, TS)
        assert len(events) == 1

    def test_stream4_fields(self):
        event = parse(STREAM4_NEW_PLAY, TS)[0]
        assert event.event_id == "a116a85df058"
        assert event.score_home == 73
        assert event.score_away == 87
        assert event.stream == 4
        assert event.play_type == "new_play"

    def test_stream4_period_from_seconds(self):
        event = parse(STREAM4_NEW_PLAY, TS)[0]
        # seconds=1794, Q3 starts at 1441 (1440+1)
        # (1794-1) // 720 + 1 = 1793//720 + 1 = 2+1 = 3
        assert event.period == 3

    def test_stream4_clock_from_seconds(self):
        event = parse(STREAM4_NEW_PLAY, TS)[0]
        # seconds=1794, period=3
        # period_start = (3-1)*720 = 1440
        # elapsed_in_q = 1794 - 1440 = 354
        # remaining = 720 - 354 = 366 seconds = 6:06
        assert event.clock == "6:06"

    def test_stream4_details(self):
        event = parse(STREAM4_NEW_PLAY, TS)[0]
        d = event.details
        assert d["play_subtype"] == "attempt_missed"
        assert d["team"] == "home"
        assert d["points"] == 2
        assert d["shot_x"] == 6
        assert d["shot_y"] == 38
        assert d["player"] == "Attempt missed"
        assert d["home_team"] == "Washington Wizards"
        assert d["away_team"] == "Miami Heat"

    def test_stream4_content_hash_stable(self):
        e1 = parse(STREAM4_NEW_PLAY, 1.0)[0]
        e2 = parse(STREAM4_NEW_PLAY, 2.0)[0]
        assert e1.content_hash == e2.content_hash

    def test_stream4_match_ended_is_game_end(self):
        event = parse(STREAM4_MATCH_ENDED, TS)[0]

        assert event.play_type == "game_end"
        assert event.score_home == 127
        assert event.score_away == 126
        assert event.details["play_subtype"] == "match_ended"
        assert event.details["is_game_end"] is True
        assert event.details["game_status"] == "final"

    def test_stream4_period_score_is_not_game_end(self):
        event = parse(STREAM4_PERIOD_SCORE, TS)[0]

        assert event.play_type == "period_score"
        assert event.details["play_subtype"] == "periodscore"
        assert event.details["is_period_score"] is True
        assert "is_game_end" not in event.details


# -- Helper function tests --


class TestContentHash:
    def test_deterministic(self):
        h1 = _content_hash("abc", 2, "new_play", "5:00", "Shot")
        h2 = _content_hash("abc", 2, "new_play", "5:00", "Shot")
        assert h1 == h2

    def test_different_inputs(self):
        h1 = _content_hash("abc", 2, "new_play", "5:00", "Shot")
        h2 = _content_hash("abc", 4, "new_play", "5:00", "Shot")
        assert h1 != h2

    def test_is_md5_hex(self):
        h = _content_hash("abc", 2, "stats", "", "")
        assert len(h) == 32
        int(h, 16)  # valid hex


class TestSecondsToHelpers:
    """Tests with hand-computed values from live data."""

    def test_period_q1(self):
        # 360 sec → (359)//720+1 = 1
        assert _seconds_to_period(360) == 1

    def test_period_q2(self):
        # 735 sec → Q2 (confirmed: CHI vs ORL score 26-30)
        assert _seconds_to_period(735) == 2

    def test_period_q3(self):
        # 1794 sec → Q3 (confirmed: WAS vs MIA score 73-87)
        assert _seconds_to_period(1794) == 3

    def test_period_q4(self):
        # 2200 sec → (2199)//720+1 = 3+1 = 4
        assert _seconds_to_period(2200) == 4

    def test_period_zero(self):
        assert _seconds_to_period(0) == 0

    def test_clock_q1_midway(self):
        # 360 sec in Q1: elapsed_in_q=360, remaining=360 → 6:00
        assert _seconds_to_clock(360, 1) == "6:00"

    def test_clock_q3_live(self):
        # 1794 sec, period=3 (from live WAS vs MIA)
        # period_start=1440, elapsed=354, remaining=366 → 6:06
        assert _seconds_to_clock(1794, 3) == "6:06"

    def test_clock_q2_live(self):
        # 735 sec, period=2 (from live CHI vs ORL)
        # period_start=720, elapsed=15, remaining=705 → 11:45
        assert _seconds_to_clock(735, 2) == "11:45"

    def test_clock_end_of_quarter(self):
        assert _seconds_to_clock(720, 1) == "0:00"

    def test_clock_invalid(self):
        assert _seconds_to_clock(100, 0) == ""
        assert _seconds_to_clock(0, 1) == ""


# -- Edge cases --


class TestParserEdgeCases:
    """Edge cases for parse_pbp_message."""

    def test_empty_play_info_list(self):
        msg = {
            "stream": 2,
            "action": "new_play",
            "universal_id": "abc",
            "league": "NBA",
            "play_info": [],
            "score": {"home": 0, "away": 0},
        }
        assert parse(msg, TS) == []

    def test_play_info_not_list(self):
        msg = {
            "stream": 2,
            "action": "new_play",
            "universal_id": "abc",
            "league": "NBA",
            "play_info": "invalid",
        }
        assert parse(msg, TS) == []

    def test_stream4_missing_coordinates(self):
        """Free throws have no X/Y coordinates."""
        msg = {
            "stream": 4,
            "action": "new_play",
            "universal_id": "abc",
            "home": "Team A",
            "away": "Team B",
            "league": "NBA",
            "play_info": [
                {
                    "type": "goal",
                    "team": "home",
                    "points": 1,
                    "seconds": 784,
                    "name": "1 pt scored",
                    "time": 14,
                }
            ],
            "score": {"home": 38, "away": 25},
        }
        events = parse(msg, TS)
        assert len(events) == 1
        assert "shot_x" not in events[0].details
        assert "shot_y" not in events[0].details
        assert events[0].details["points"] == 1

    def test_stats_play_info_not_dict(self):
        msg = {
            "stream": 2,
            "action": "stats",
            "universal_id": "abc",
            "league": "NBA",
            "play_info": [],
        }
        assert parse(msg, TS) == []


# -- PBPStore tests --


class TestPBPStore:
    """Test PBPStore record, get_live_state, remove_game."""

    def _make_event(self, event_id: str = "test123"):
        from schemas.pbp import PlayEvent

        return PlayEvent(
            event_id=event_id,
            provider="bolt",
            sport="NBA",
            game_label="A vs B",
            timestamp=TS,
            period=3,
            clock="6:06",
            score_home=73,
            score_away=87,
            play_type="new_play",
            description="Shot made",
            stream=4,
            action_id="",
            content_hash="abc123def456",
            details={"player": "Test"},
        )

    def test_record_updates_latest(self):
        from services.pbp.store import PBPStore

        store = PBPStore()
        event = self._make_event()
        store.record(event)

        assert store.get_live_state("test123") is event
        assert len(store._pending) == 1

    def test_get_live_state_missing(self):
        from services.pbp.store import PBPStore

        store = PBPStore()
        assert store.get_live_state("nonexistent") is None

    def test_remove_game(self):
        from services.pbp.store import PBPStore

        store = PBPStore()
        event = self._make_event()
        store.record(event)
        store.remove_game("test123")
        assert store.get_live_state("test123") is None

    def test_get_history_returns_recent(self):
        from services.pbp.store import PBPStore

        store = PBPStore()
        # Record 3 events for same game
        for _ in range(3):
            store.record(self._make_event(event_id="game1"))

        # get_history(n=2) returns last 2
        recent = store.get_history("game1", n=2)
        assert len(recent) == 2

        # get_history() defaults to 10, returns all 3
        all_events = store.get_history("game1")
        assert len(all_events) == 3

    def test_get_history_missing_game(self):
        from services.pbp.store import PBPStore

        store = PBPStore()
        assert store.get_history("nonexistent") == []

    def test_history_bounded_by_max_size(self):
        from services.pbp.store import PBPStore

        store = PBPStore()
        # Record more than PBP_HOT_HISTORY_SIZE events
        for _ in range(60):
            store.record(self._make_event(event_id="game1"))

        # Deque maxlen=50 drops oldest
        ring = store._history["game1"]
        assert len(ring) == 50

    def test_play_to_row_fields(self):
        from services.pbp.store import _play_to_row

        event = self._make_event()
        row = _play_to_row(event)

        assert row["event_id"] == "test123"
        assert row["sport"] == "NBA"
        assert row["score_home"] == 73
        assert row["score_away"] == 87
        assert row["content_hash"] == "abc123def456"
        assert row["provider_event_key"] == "bolt:test123:hash:abc123def456"
        assert row["event_type"] == "new_play"
        assert row["period"] == 3
        assert row["clock"] == "6:06"
        assert row["details"]["player"] == "Test"
        assert row["details"]["_ingest"] == {
            "provider": "bolt",
            "stream": 4,
            "action_id": "",
        }
