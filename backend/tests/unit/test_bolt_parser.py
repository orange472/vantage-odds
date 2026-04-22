"""Tests for Bolt Odds message parser."""

import time

import pytest

from clients.bolt.odds import MarketUpdate, american_to_decimal, parse_bolt_message


class TestAmericanToDecimal:
    """Tests for american_to_decimal conversion."""

    def test_positive_odds(self):
        """Positive American odds (underdog)."""
        assert american_to_decimal("+150") == 2.5
        assert american_to_decimal("+100") == 2.0
        assert american_to_decimal("+200") == 3.0
        assert american_to_decimal("+300") == 4.0

    def test_negative_odds(self):
        """Negative American odds (favorite)."""
        assert american_to_decimal("-200") == 1.5
        assert american_to_decimal("-100") == 2.0
        assert american_to_decimal("-150") == pytest.approx(1.6666, rel=0.01)
        assert american_to_decimal("-110") == pytest.approx(1.909, rel=0.01)

    def test_invalid_odds(self):
        """Invalid odds return 0.0."""
        assert american_to_decimal("") == 0.0
        assert american_to_decimal("abc") == 0.0
        assert american_to_decimal("0") == 0.0

    def test_even_odds(self):
        """Even money (-100 or +100) = 2.0 decimal."""
        assert american_to_decimal("-100") == 2.0
        assert american_to_decimal("+100") == 2.0


class TestParseBoltMessage:
    """Tests for parse_bolt_message function."""

    @pytest.fixture
    def moneyline_message(self):
        """Sample Bolt Odds moneyline message.

        Based on actual Bolt data: outcome_target contains exact team name.
        """
        return {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "draftkings",
                "home_team": "Los Angeles Lakers",
                "away_team": "Boston Celtics",
                "info": {
                    "id": "12345",
                    "universal_id": "abc123",
                    "when": "2026-01-25, 07:30 PM",
                },
                "outcomes": {
                    "Los Angeles Lakers Moneyline": {
                        "odds": "+150",
                        "outcome_name": "Moneyline",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "Los Angeles Lakers",
                    },
                    "Boston Celtics Moneyline": {
                        "odds": "-180",
                        "outcome_name": "Moneyline",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "Boston Celtics",
                    },
                },
            },
        }

    @pytest.fixture
    def spread_message(self):
        """Sample Bolt Odds spread message with actual format.

        Based on empirical data:
        - Each team has its own explicit line in outcome_line
        - outcome_target identifies the team
        """
        return {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "fanduel",
                "home_team": "Cleveland Cavaliers",
                "away_team": "Orlando Magic",
                "info": {
                    "id": "12345",
                    "universal_id": "abc123",
                    "when": "2026-01-25, 07:30 PM",
                },
                "outcomes": {
                    "Cleveland Cavaliers -5.5 Spread": {
                        "odds": "-110",
                        "outcome_name": "Spread",
                        "outcome_line": "-5.5",
                        "outcome_over_under": None,
                        "outcome_target": "Cleveland Cavaliers",
                    },
                    "Orlando Magic 5.5 Spread": {
                        "odds": "-110",
                        "outcome_name": "Spread",
                        "outcome_line": "5.5",
                        "outcome_over_under": None,
                        "outcome_target": "Orlando Magic",
                    },
                },
            },
        }

    @pytest.fixture
    def total_message(self):
        """Sample Bolt Odds total (over/under) message.

        Based on empirical data:
        - Uses "O"/"U" abbreviations for over_under, not "Over"/"Under"
        """
        return {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "betmgm",
                "home_team": "Los Angeles Lakers",
                "away_team": "Boston Celtics",
                "info": {
                    "id": "12345",
                    "universal_id": "abc123",
                    "when": "2026-01-25, 07:30 PM",
                },
                "outcomes": {
                    "Lakers O 225.5": {
                        "odds": "-110",
                        "outcome_name": "Total",
                        "outcome_line": "225.5",
                        "outcome_over_under": "O",
                        "outcome_target": None,
                    },
                    "Celtics U 225.5": {
                        "odds": "-110",
                        "outcome_name": "Total",
                        "outcome_line": "225.5",
                        "outcome_over_under": "U",
                        "outcome_target": None,
                    },
                },
            },
        }

    @pytest.fixture
    def player_prop_message(self):
        """Sample Bolt Odds player prop message.

        Based on empirical data:
        - Uses "O"/"U" abbreviations for over_under
        """
        return {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "draftkings",
                "home_team": "Los Angeles Lakers",
                "away_team": "Boston Celtics",
                "info": {
                    "id": "12345",
                    "universal_id": "abc123",
                    "when": "2026-01-25, 07:30 PM",
                },
                "outcomes": {
                    "LeBron James O 25.5 Points": {
                        "odds": "-115",
                        "outcome_name": "Points",
                        "outcome_line": "25.5",
                        "outcome_over_under": "O",
                        "outcome_target": "LeBron James",
                    },
                    "LeBron James U 25.5 Points": {
                        "odds": "-105",
                        "outcome_name": "Points",
                        "outcome_line": "25.5",
                        "outcome_over_under": "U",
                        "outcome_target": "LeBron James",
                    },
                },
            },
        }

    def test_parse_moneyline(self, moneyline_message):
        """Parse moneyline market correctly."""
        timestamp = time.time()
        updates = list(parse_bolt_message(moneyline_message, timestamp))

        assert len(updates) == 1
        update = updates[0]

        assert update.sport == "NBA"
        assert update.event_id == "abc123"
        assert update.book == "draftkings"
        assert update.market_key == "abc123:moneyline"  # {event_id}:{local_key}
        assert update.market_type == "moneyline"
        # Labels preserve original casing for display
        assert update.outcomes == ("Los Angeles Lakers", "Boston Celtics")
        assert update.odds[0] == 2.5  # +150
        assert update.odds[1] == pytest.approx(1.5556, rel=0.01)  # -180
        assert update.line is None
        assert update.player is None

    def test_parse_spread(self, spread_message):
        """Parse spread market correctly."""
        timestamp = time.time()
        updates = list(parse_bolt_message(spread_message, timestamp))

        assert len(updates) == 1
        update = updates[0]

        assert update.market_type == "spread"
        # market_key format: {event_id}:{local_key}, uses home team's line perspective
        assert update.market_key == "abc123:spread:-5.5"
        # Line is normalized to home team's perspective:
        # negative = home favored, positive = away favored
        # Cleveland (home) is -5.5 favorite, so line = -5.5
        assert update.line == -5.5
        # Labels are clean team names; frontend displays:
        # home_team with `line`, away_team with `-line`
        assert update.outcomes == ("Cleveland Cavaliers", "Orlando Magic")
        # Odds should be approximately 1.909 (-110)
        assert update.odds[0] == pytest.approx(1.909, rel=0.01)
        assert update.odds[1] == pytest.approx(1.909, rel=0.01)

    def test_parse_total(self, total_message):
        """Parse total (over/under) market correctly."""
        timestamp = time.time()
        updates = list(parse_bolt_message(total_message, timestamp))

        assert len(updates) == 1
        update = updates[0]

        assert update.market_type == "total"
        assert update.market_key == "abc123:total:225.5"  # {event_id}:{local_key}
        assert update.line == 225.5
        # Labels use title-case Over/Under
        assert update.outcomes == ("Over", "Under")

    def test_parse_player_prop(self, player_prop_message):
        """Parse player prop market correctly."""
        timestamp = time.time()
        updates = list(parse_bolt_message(player_prop_message, timestamp))

        assert len(updates) == 1
        update = updates[0]

        assert update.market_type == "points"
        # market_key uses normalized target name
        assert (
            update.market_key == "abc123:points:lebron james:25.5"
        )  # {event_id}:{local_key}
        assert update.player == "LeBron James"  # raw display from Bolt
        assert update.line == 25.5
        assert len(update.outcomes) == 2
        # Labels preserve original casing from raw target
        assert "LeBron James" in update.outcomes[0]
        assert "LeBron James" in update.outcomes[1]

    def test_incomplete_market_yields_partial_update(self):
        """Incomplete markets (missing one side) yield MarketUpdate with single outcome."""
        from schemas.odds import MarketUpdate

        msg = {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "draftkings",
                "home_team": "Lakers",
                "away_team": "Celtics",
                "info": {"universal_id": "abc123"},
                "outcomes": {
                    # Only one side of the moneyline
                    "Lakers Moneyline": {
                        "odds": "+150",
                        "outcome_name": "Moneyline",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "Lakers",
                    }
                },
            },
        }

        updates = list(parse_bolt_message(msg, time.time()))
        # Should yield MarketUpdate with single outcome (partial update)
        assert len(updates) == 1
        assert isinstance(updates[0], MarketUpdate)
        # Labels preserve original casing
        assert updates[0].outcomes == ("Lakers",)
        assert updates[0].odds == (2.5,)  # +150 -> 2.5 decimal
        # No outcome_index - OrderBook uses label-based indexing

    def test_nway_market_skipped(self):
        """Markets with more than 2 outcomes are skipped (binary only for now)."""
        msg = {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "draftkings",
                "home_team": "Lakers",
                "away_team": "Celtics",
                "info": {"universal_id": "abc123"},
                "outcomes": {
                    "Lakers Moneyline": {
                        "odds": "+150",
                        "outcome_name": "Moneyline",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "Lakers",
                    },
                    "Celtics Moneyline": {
                        "odds": "-180",
                        "outcome_name": "Moneyline",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "Celtics",
                    },
                },
            },
        }
        # This should work - exactly 2 outcomes
        updates = list(parse_bolt_message(msg, time.time()))
        assert len(updates) == 1

        # Test with duplicate labels (same team in both outcomes)
        msg_duplicate = {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "draftkings",
                "home_team": "Lakers",
                "away_team": "Celtics",
                "info": {"universal_id": "abc123"},
                "outcomes": {
                    "Lakers Moneyline": {
                        "odds": "+150",
                        "outcome_name": "Moneyline",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "Lakers",
                    },
                    "Lakers ML": {
                        "odds": "+155",
                        "outcome_name": "Moneyline",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "Lakers",
                    },
                },
            },
        }
        # Should skip - duplicate labels
        updates = list(parse_bolt_message(msg_duplicate, time.time()))
        assert len(updates) == 0

    def test_missing_fields_returns_empty(self):
        """Messages with missing required fields return no updates."""
        # Missing sport
        msg = {
            "data": {
                "sportsbook": "dk",
                "home_team": "A",
                "away_team": "B",
                "info": {"universal_id": "123"},
                "outcomes": {},
            }
        }
        assert list(parse_bolt_message(msg, time.time())) == []

        # Missing universal_id
        msg = {
            "data": {
                "sport": "NBA",
                "sportsbook": "dk",
                "home_team": "A",
                "away_team": "B",
                "info": {},
                "outcomes": {},
            }
        }
        assert list(parse_bolt_message(msg, time.time())) == []

    def test_invalid_odds_filtered(self):
        """Invalid odds (parsing to 0.0) are filtered out, valid ones yield partial MarketUpdate."""
        from schemas.odds import MarketUpdate

        msg = {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "draftkings",
                "home_team": "Lakers",
                "away_team": "Celtics",
                "info": {"universal_id": "abc123"},
                "outcomes": {
                    "Lakers Moneyline": {
                        "odds": "invalid",  # Invalid odds - filtered out
                        "outcome_name": "Moneyline",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "Lakers",
                    },
                    "Celtics Moneyline": {
                        "odds": "-150",  # Valid odds
                        "outcome_name": "Moneyline",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "Celtics",
                    },
                },
            },
        }

        updates = list(parse_bolt_message(msg, time.time()))
        # Only the valid outcome yields MarketUpdate (partial update)
        assert len(updates) == 1
        assert isinstance(updates[0], MarketUpdate)
        # Labels preserve original casing
        assert updates[0].outcomes == ("Celtics",)
        # No outcome_index - OrderBook uses label-based indexing

    def test_spread_without_line_treated_as_moneyline(self):
        """Spread without line is treated as moneyline (no line, no over_under)."""
        msg = {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "draftkings",
                "home_team": "Lakers",
                "away_team": "Celtics",
                "info": {"universal_id": "abc123"},
                "outcomes": {
                    "Lakers Spread": {
                        "odds": "-110",
                        "outcome_name": "Spread",
                        "outcome_line": None,  # Missing line
                        "outcome_over_under": None,
                        "outcome_target": "Lakers",
                    },
                    "Celtics Spread": {
                        "odds": "-110",
                        "outcome_name": "Spread",
                        "outcome_line": None,  # Missing line
                        "outcome_over_under": None,
                        "outcome_target": "Celtics",
                    },
                },
            },
        }

        updates = list(parse_bolt_message(msg, time.time()))
        # Without line, it falls into moneyline branch (no line, no over_under)
        assert len(updates) == 1
        assert updates[0].market_type == "moneyline"
        assert updates[0].market_key == "abc123:spread"  # local_key uses raw_type

    def test_total_without_line_invalid(self):
        """Total markets require a line value."""
        msg = {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "draftkings",
                "home_team": "Lakers",
                "away_team": "Celtics",
                "info": {"universal_id": "abc123"},
                "outcomes": {
                    "Over": {
                        "odds": "-110",
                        "outcome_name": "Total",
                        "outcome_line": None,  # Missing line
                        "outcome_over_under": "O",
                        "outcome_target": None,
                    },
                    "Under": {
                        "odds": "-110",
                        "outcome_name": "Total",
                        "outcome_line": None,  # Missing line
                        "outcome_over_under": "U",
                        "outcome_target": None,
                    },
                },
            },
        }

        updates = list(parse_bolt_message(msg, time.time()))
        assert len(updates) == 0

    def test_team_total_parsed(self):
        """Team totals are parsed correctly (generic Team Total outcome_name)."""
        msg = {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "draftkings",
                "home_team": "Lakers",
                "away_team": "Celtics",
                "info": {"universal_id": "abc123"},
                "outcomes": {
                    "Lakers O 115.5 Team Total": {
                        "odds": "-110",
                        "outcome_name": "Team Total",
                        "outcome_line": "115.5",
                        "outcome_over_under": "O",
                        "outcome_target": "Lakers",
                    },
                    "Lakers U 115.5 Team Total": {
                        "odds": "-110",
                        "outcome_name": "Team Total",
                        "outcome_line": "115.5",
                        "outcome_over_under": "U",
                        "outcome_target": "Lakers",
                    },
                },
            },
        }

        updates = list(parse_bolt_message(msg, time.time()))
        assert len(updates) == 1
        update = updates[0]

        assert update.market_type == "team_total"
        # market_key uses normalized target name
        assert (
            update.market_key == "abc123:team_total:lakers:115.5"
        )  # {event_id}:{local_key}
        assert update.line == 115.5
        assert update.player is None  # Team, not player
        # Labels preserve original casing
        assert "Lakers" in update.outcomes[0]
        assert "Over" in update.outcomes[0]

    def test_team_total_with_team_name_in_outcome(self):
        """Team totals with team name embedded in outcome_name (actual Bolt format)."""
        msg = {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "fanduel",
                "home_team": "Detroit Pistons",
                "away_team": "Sacramento Kings",
                "info": {"universal_id": "abc123"},
                "outcomes": {
                    "Detroit Pistons O 119.5 Team Total": {
                        "odds": "-110",
                        "outcome_name": "Pistons Total Points",
                        "outcome_line": "119.5",
                        "outcome_over_under": "O",
                        "outcome_target": "Detroit Pistons",
                    },
                    "Detroit Pistons U 119.5 Team Total": {
                        "odds": "-110",
                        "outcome_name": "Pistons Total Points",
                        "outcome_line": "119.5",
                        "outcome_over_under": "U",
                        "outcome_target": "Detroit Pistons",
                    },
                },
            },
        }

        updates = list(parse_bolt_message(msg, time.time()))
        assert len(updates) == 1
        update = updates[0]

        assert update.market_type == "team_total"
        # market_key uses normalized target name
        assert update.market_key == "abc123:pistons_total_points:detroit pistons:119.5"
        assert update.line == 119.5
        assert update.player is None  # Team, not player

    def test_first_basket_nway_skipped(self):
        """N-way markets like First Basket are skipped (>2 outcomes)."""
        msg = {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "draftkings",
                "home_team": "Detroit Pistons",
                "away_team": "Sacramento Kings",
                "info": {"universal_id": "abc123"},
                "outcomes": {
                    "Player A First Basket": {
                        "odds": "+800",
                        "outcome_name": "First Basket",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "Player A",
                    },
                    "Player B First Basket": {
                        "odds": "+900",
                        "outcome_name": "First Basket",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "Player B",
                    },
                    "Player C First Basket": {
                        "odds": "+1000",
                        "outcome_name": "First Basket",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "Player C",
                    },
                },
            },
        }

        updates = list(parse_bolt_message(msg, time.time()))
        # First Basket has >2 outcomes, so no binary market is yielded
        assert len(updates) == 0

    def test_3way_market_explicitly_rejected(self):
        """3-way markets are rejected even if only 2 outcomes are present.

        Bolt sends "1st Half 3 Way" with Home/Draw/Away outcomes.
        Draw gets rejected by classification (is_team=False), leaving
        only Home and Away. Without explicit filtering, this creates
        an invalid binary market. The parser must reject "3_way" patterns.
        """
        msg = {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "fanduel",
                "home_team": "Oklahoma City Thunder",
                "away_team": "New Orleans Pelicans",
                "info": {"universal_id": "abc123"},
                "outcomes": {
                    "OKC 1st Half 3 Way": {
                        "odds": "-210",
                        "outcome_name": "1st Half 3 Way",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "Oklahoma City Thunder",
                    },
                    "NOP 1st Half 3 Way": {
                        "odds": "+200",
                        "outcome_name": "1st Half 3 Way",
                        "outcome_line": None,
                        "outcome_over_under": None,
                        "outcome_target": "New Orleans Pelicans",
                    },
                    # Draw would normally be here but is already filtered
                    # by classification. This tests the explicit pattern check.
                },
            },
        }

        updates = list(parse_bolt_message(msg, time.time()))
        # Should be empty - 3_way pattern rejected before grouping
        assert len(updates) == 0

    def test_over_under_abbreviations(self):
        """Both 'O'/'U' and 'Over'/'Under' are handled."""
        # Test with "O"/"U" (actual Bolt format)
        msg_short = {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "dk",
                "home_team": "Lakers",
                "away_team": "Celtics",
                "info": {"universal_id": "abc123"},
                "outcomes": {
                    "O 220": {
                        "odds": "-110",
                        "outcome_name": "Total",
                        "outcome_line": "220",
                        "outcome_over_under": "O",
                        "outcome_target": None,
                    },
                    "U 220": {
                        "odds": "-110",
                        "outcome_name": "Total",
                        "outcome_line": "220",
                        "outcome_over_under": "U",
                        "outcome_target": None,
                    },
                },
            },
        }
        updates = list(parse_bolt_message(msg_short, time.time()))
        assert len(updates) == 1
        # Labels use title-case Over/Under
        assert updates[0].outcomes == ("Over", "Under")

        # Test with "Over"/"Under" (should also work)
        msg_long = {
            "action": "line_update",
            "data": {
                "sport": "NBA",
                "sportsbook": "dk",
                "home_team": "Lakers",
                "away_team": "Celtics",
                "info": {"universal_id": "abc456"},
                "outcomes": {
                    "Over 220": {
                        "odds": "-110",
                        "outcome_name": "Total",
                        "outcome_line": "220",
                        "outcome_over_under": "Over",
                        "outcome_target": None,
                    },
                    "Under 220": {
                        "odds": "-110",
                        "outcome_name": "Total",
                        "outcome_line": "220",
                        "outcome_over_under": "Under",
                        "outcome_target": None,
                    },
                },
            },
        }
        updates = list(parse_bolt_message(msg_long, time.time()))
        assert len(updates) == 1
        # Labels use title-case Over/Under
        assert updates[0].outcomes == ("Over", "Under")

    def test_player_name_variations_same_market_key(self):
        """Player name variations (Jr vs Jr.) must produce identical market keys.

        The parser preserves raw labels for display quality, but market_key
        uses norm_target — so both variants route to the same MarketState.
        MarketState handles label matching via normalized comparison.
        """

        def make_player_prop_msg(player_name):
            return {
                "action": "line_update",
                "data": {
                    "sport": "NBA",
                    "sportsbook": "bet99",
                    "home_team": "Charlotte Hornets",
                    "away_team": "Boston Celtics",
                    "info": {"universal_id": "abc123"},
                    "outcomes": {
                        f"{player_name} O 18.5 Points": {
                            "odds": "-115",
                            "outcome_name": "Points",
                            "outcome_line": "18.5",
                            "outcome_over_under": "O",
                            "outcome_target": player_name,
                        },
                        f"{player_name} U 18.5 Points": {
                            "odds": "-105",
                            "outcome_name": "Points",
                            "outcome_line": "18.5",
                            "outcome_over_under": "U",
                            "outcome_target": player_name,
                        },
                    },
                },
            }

        ts = time.time()
        updates_no_dot = list(
            parse_bolt_message(make_player_prop_msg("Kelly Oubre Jr"), ts)
        )
        updates_dot = list(
            parse_bolt_message(make_player_prop_msg("Kelly Oubre Jr."), ts)
        )

        assert len(updates_no_dot) == 1
        assert len(updates_dot) == 1

        # Market keys must be identical (both use norm_target)
        assert updates_no_dot[0].market_key == updates_dot[0].market_key

        # Labels preserve raw display (differ across variants — that's OK,
        # MarketState normalizes for matching)
        assert "Kelly Oubre Jr Over" in updates_no_dot[0].outcomes
        assert "Kelly Oubre Jr. Over" in updates_dot[0].outcomes


class TestMarketUpdate:
    """Tests for MarketUpdate dataclass."""

    def test_frozen_immutable(self):
        """MarketUpdate should be immutable (frozen=True)."""
        update = MarketUpdate(
            sport="NBA",
            event_id="abc123",
            book="draftkings",
            market_key="moneyline",
            market_type="moneyline",
            outcomes=("Lakers", "Celtics"),
            odds=(2.0, 1.8),
            line=None,
            player=None,
            period=None,
            home_team="Lakers",
            away_team="Celtics",
            commence_time="",
            timestamp=time.time(),
        )

        with pytest.raises(AttributeError):
            update.sport = "NFL"  # type: ignore

    def test_slots_memory_efficient(self):
        """MarketUpdate should use slots for memory efficiency."""
        update = MarketUpdate(
            sport="NBA",
            event_id="abc123",
            book="draftkings",
            market_key="moneyline",
            market_type="moneyline",
            outcomes=("Lakers", "Celtics"),
            odds=(2.0, 1.8),
            line=None,
            player=None,
            period=None,
            home_team="Lakers",
            away_team="Celtics",
            commence_time="",
            timestamp=time.time(),
        )

        # slots=True means no __dict__
        assert not hasattr(update, "__dict__")

    def test_supports_n_way_markets(self):
        """MarketUpdate should support n-way markets (e.g., 3-way)."""
        update = MarketUpdate(
            sport="EPL",
            event_id="soccer123",
            book="bet365",
            market_key="3way",
            market_type="3way",
            outcomes=("Home", "Draw", "Away"),
            odds=(2.1, 3.4, 3.2),
            line=None,
            player=None,
            period=None,
            home_team="Arsenal",
            away_team="Chelsea",
            commence_time="",
            timestamp=time.time(),
        )

        assert len(update.outcomes) == 3
        assert len(update.odds) == 3
        assert update.outcomes == ("Home", "Draw", "Away")
        assert update.odds == (2.1, 3.4, 3.2)
