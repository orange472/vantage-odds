"""Unit tests for Bolt ↔ Odds API conversion functions and KALSHI_MARKET_MAP."""

import pytest

from services.ticker_service.config import (
    BOLT_TO_ODDS_API_MARKET,
    BOLT_TO_ODDS_API_SPORT,
    KALSHI_MARKET_MAP,
    bolt_market_to_odds_api,
    bolt_sport_to_odds_api,
    odds_api_to_bolt_market,
    odds_api_to_bolt_sport,
)


class TestBoltSportToOddsApi:
    """Tests for bolt_sport_to_odds_api function."""

    @pytest.mark.parametrize(
        "bolt_sport,expected",
        [
            ("NBA", "basketball_nba"),
            ("nba", "basketball_nba"),  # Case insensitive
            ("Nba", "basketball_nba"),  # Mixed case
            ("NFL", "americanfootball_nfl"),
            ("NHL", "icehockey_nhl"),
            ("NCAAB", "basketball_ncaab"),
            ("NCAAF", "americanfootball_ncaaf"),
            ("MLB", "baseball_mlb"),
        ],
    )
    def test_known_sports(self, bolt_sport: str, expected: str) -> None:
        """Should map known Bolt sports to Odds API format."""
        assert bolt_sport_to_odds_api(bolt_sport) == expected

    def test_unknown_sport_lowercase_fallback(self) -> None:
        """Unknown sports should fall back to lowercase."""
        assert bolt_sport_to_odds_api("WNBA") == "wnba"
        assert bolt_sport_to_odds_api("UFC") == "ufc"
        assert bolt_sport_to_odds_api("EPL") == "epl"

    def test_sport_mapping_completeness(self) -> None:
        """Verify all expected sports are mapped."""
        expected_sports = {"NBA", "NFL", "NHL", "NCAAB", "NCAAF", "MLB"}
        mapped_sports = set(BOLT_TO_ODDS_API_SPORT.keys())
        assert expected_sports == mapped_sports


class TestOddsApiToBoltSport:
    """Tests for odds_api_to_bolt_sport function."""

    @pytest.mark.parametrize(
        "odds_api_sport,expected",
        [
            ("basketball_nba", "NBA"),
            ("BASKETBALL_NBA", "NBA"),  # Case insensitive
            ("americanfootball_nfl", "NFL"),
            ("icehockey_nhl", "NHL"),
            ("basketball_ncaab", "NCAAB"),
            ("americanfootball_ncaaf", "NCAAF"),
            ("baseball_mlb", "MLB"),
        ],
    )
    def test_known_sports(self, odds_api_sport: str, expected: str) -> None:
        """Should map known Odds API sports to Bolt format."""
        assert odds_api_to_bolt_sport(odds_api_sport) == expected

    def test_unknown_sport_uppercase_fallback(self) -> None:
        """Unknown sports should fall back to uppercase."""
        assert odds_api_to_bolt_sport("soccer_epl") == "SOCCER_EPL"
        assert odds_api_to_bolt_sport("mma_ufc") == "MMA_UFC"


class TestBoltMarketToOddsApi:
    """Tests for bolt_market_to_odds_api function."""

    @pytest.mark.parametrize(
        "bolt_market,expected",
        [
            # Core game markets
            ("moneyline", "h2h"),
            ("Moneyline", "h2h"),  # Case insensitive
            ("MONEYLINE", "h2h"),  # All caps
            ("spread", "spreads"),
            ("total", "totals"),
            # NBA player props
            ("points", "player_points"),
            ("assists", "player_assists"),
            ("rebounds", "player_rebounds"),
            ("threes", "player_threes"),
            ("double-doubles", "player_double_double"),
            ("triple-doubles", "player_triple_double"),
            # NFL player props
            ("passing_yards", "player_pass_yds"),
            ("passing_touchdowns", "player_pass_tds"),
            ("rushing_yards", "player_rush_yds"),
            ("receiving_yards", "player_rec_yds"),
            ("receptions", "player_receptions"),
            ("anytime_touchdown", "player_anytime_td"),
            # NHL player props
            ("goals", "player_goals"),
        ],
    )
    def test_known_market_types(self, bolt_market: str, expected: str) -> None:
        """Should map known Bolt market types to Odds API format."""
        assert bolt_market_to_odds_api(bolt_market) == expected

    def test_unknown_market_returns_none(self) -> None:
        """Unknown market types should return None."""
        assert bolt_market_to_odds_api("first_basket") is None
        assert bolt_market_to_odds_api("1st_half_moneyline") is None
        assert bolt_market_to_odds_api("unknown_market") is None


class TestOddsApiToBoltMarket:
    """Tests for odds_api_to_bolt_market function."""

    @pytest.mark.parametrize(
        "odds_api_market,expected",
        [
            ("h2h", "moneyline"),
            ("H2H", "moneyline"),  # Case insensitive
            ("spreads", "spread"),
            ("totals", "total"),
            ("player_points", "points"),
            ("player_assists", "assists"),
            ("player_pass_yds", "passing_yards"),
        ],
    )
    def test_known_market_types(self, odds_api_market: str, expected: str) -> None:
        """Should map known Odds API market types to Bolt format."""
        assert odds_api_to_bolt_market(odds_api_market) == expected

    def test_unknown_market_returns_none(self) -> None:
        """Unknown market types should return None."""
        assert odds_api_to_bolt_market("alternate_spreads") is None
        assert odds_api_to_bolt_market("first_basket") is None


class TestKalshiMarketMap:
    """Tests for KALSHI_MARKET_MAP structure."""

    def test_all_sports_have_core_markets(self) -> None:
        """All mapped sports should have moneyline, spread, total."""
        core_markets = {"moneyline", "spread", "total"}
        for sport, markets in KALSHI_MARKET_MAP.items():
            for market in core_markets:
                assert market in markets, f"{sport} missing {market}"

    def test_nba_has_player_props(self) -> None:
        """NBA should have key player prop markets."""
        nba_props = {"points", "assists", "rebounds", "threes"}
        for prop in nba_props:
            assert prop in KALSHI_MARKET_MAP["NBA"], f"NBA missing {prop}"

    def test_nfl_has_player_props(self) -> None:
        """NFL should have key player prop markets."""
        nfl_props = {"passing_yards", "rushing_yards", "receiving_yards"}
        for prop in nfl_props:
            assert prop in KALSHI_MARKET_MAP["NFL"], f"NFL missing {prop}"

    def test_all_prefixes_start_with_kx(self) -> None:
        """All Kalshi prefixes should start with KX."""
        for sport, markets in KALSHI_MARKET_MAP.items():
            for market, prefix in markets.items():
                assert prefix.startswith("KX"), f"{sport}/{market}: {prefix}"

    def test_no_empty_values(self) -> None:
        """All mapped values should be non-empty strings."""
        for sport, markets in KALSHI_MARKET_MAP.items():
            assert sport, "Sport key should not be empty"
            for market, prefix in markets.items():
                assert market, f"Market key in {sport} should not be empty"
                assert prefix, f"Prefix for {sport}/{market} should not be empty"
                assert isinstance(prefix, str)


class TestMappingSymmetry:
    """Tests for bidirectional mapping consistency."""

    def test_sport_mapping_round_trip(self) -> None:
        """Bolt -> Odds API -> Bolt should return original."""
        for bolt_sport in BOLT_TO_ODDS_API_SPORT:
            odds_api = bolt_sport_to_odds_api(bolt_sport)
            back = odds_api_to_bolt_sport(odds_api)
            assert back == bolt_sport, f"{bolt_sport} -> {odds_api} -> {back}"

    def test_market_mapping_round_trip(self) -> None:
        """Bolt -> Odds API -> Bolt should return original."""
        for bolt_market in BOLT_TO_ODDS_API_MARKET:
            odds_api = bolt_market_to_odds_api(bolt_market)
            if odds_api:  # Some markets may not map
                back = odds_api_to_bolt_market(odds_api)
                assert back == bolt_market, f"{bolt_market} -> {odds_api} -> {back}"
