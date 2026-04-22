"""Constants for Kalshi discovery and mapping.

This module uses Bolt Odds format as the canonical internal format.
Kalshi ticker prefixes are looked up using Bolt sport/market keys directly.

For backwards compatibility with Odds API, use the conversion helpers:
- `bolt_sport_to_odds_api()`: "NBA" -> "basketball_nba"
- `odds_api_to_bolt_sport()`: "basketball_nba" -> "NBA"
"""

from pathlib import Path

# Paths
CACHE_DIR = Path(__file__).resolve().parent / "cache"
PLAYER_CACHE_FILE = CACHE_DIR / "player_codes.json"
TEAM_CACHE_FILE = CACHE_DIR / "team_codes.json"

# Settings
PLAYER_CACHE_TTL_HIT = 3600 * 24 * 7  # 7 days
PLAYER_CACHE_TTL_MISS = 3600  # 1 hour
PLAYER_GAME_CACHE_TTL = 3600  # 1 hour

TEAM_CACHE_TTL_HIT = 3600 * 24 * 30  # 30 days
TEAM_CACHE_TTL_MISS = 3600 * 6  # 6 hours
TEAM_SERIES_CACHE_TTL = 3600 * 6  # 6 hours

CACHE_SAVE_INTERVAL = 300  # 5 minutes
MAX_CONCURRENT_REQUESTS = 2

# =============================================================================
# Kalshi Ticker Prefix Mappings (Bolt format keys)
# =============================================================================

KALSHI_MARKET_MAP: dict[str, dict[str, str]] = {
    "NFL": {
        "moneyline": "KXNFLGAME",
        "spread": "KXNFLSPREAD",
        "total": "KXNFLTOTAL",
        "passing_yards": "KXNFLPASSYDS",
        "passing_touchdowns": "KXNFLPASSTDS",
        "rushing_yards": "KXNFLRSHYDS",
        "receiving_yards": "KXNFLRECYDS",
        "receptions": "KXNFLREC",
        "anytime_touchdown": "KXNFLANYTD",
        "first_touchdown": "KXNFLFIRSTTD",
    },
    "NBA": {
        "moneyline": "KXNBAGAME",
        "spread": "KXNBASPREAD",
        "total": "KXNBATOTAL",
        "points": "KXNBAPTS",
        "assists": "KXNBAAST",
        "rebounds": "KXNBAREB",
        "threes": "KXNBA3PT",
        "double-doubles": "KXNBA2D",
        "triple-doubles": "KXNBA3D",
    },
    "NCAAB": {
        "moneyline": "KXNCAAMBGAME",
        "spread": "KXNCAAMBSPREAD",
        "total": "KXNCAAMBTOTAL",
    },
    "NCAAF": {
        "moneyline": "KXNCAAFGAME",
        "spread": "KXNCAAFSPREAD",
        "total": "KXNCAAFTOTAL",
    },
    "NHL": {
        "moneyline": "KXNHLGAME",
        "spread": "KXNHLSPREAD",
        "total": "KXNHLTOTAL",
        "goals": "KXNHLGOAL",
        "assists": "KXNHLAST",
        "points": "KXNHLPTS",
        "first_goal": "KXNHLFIRSTGOAL",
    },
}

# =============================================================================
# Odds API Compatibility Layer
# =============================================================================
#
# The Odds API uses a different format for sport and market keys.
# These mappings provide conversion for legacy code and API calls.

BOLT_TO_ODDS_API_SPORT: dict[str, str] = {
    "NBA": "basketball_nba",
    "NFL": "americanfootball_nfl",
    "NHL": "icehockey_nhl",
    "NCAAB": "basketball_ncaab",
    "NCAAF": "americanfootball_ncaaf",
    "MLB": "baseball_mlb",
}

ODDS_API_TO_BOLT_SPORT: dict[str, str] = {v: k for k, v in BOLT_TO_ODDS_API_SPORT.items()}

BOLT_TO_ODDS_API_MARKET: dict[str, str] = {
    "moneyline": "h2h",
    "spread": "spreads",
    "total": "totals",
    "points": "player_points",
    "assists": "player_assists",
    "rebounds": "player_rebounds",
    "threes": "player_threes",
    "double-doubles": "player_double_double",
    "triple-doubles": "player_triple_double",
    "passing_yards": "player_pass_yds",
    "passing_touchdowns": "player_pass_tds",
    "rushing_yards": "player_rush_yds",
    "receiving_yards": "player_rec_yds",
    "receptions": "player_receptions",
    "anytime_touchdown": "player_anytime_td",
    "goals": "player_goals",
}

ODDS_API_TO_BOLT_MARKET: dict[str, str] = {v: k for k, v in BOLT_TO_ODDS_API_MARKET.items()}


def bolt_sport_to_odds_api(bolt_sport: str) -> str:
    """Convert Bolt sport key to Odds API format."""
    return BOLT_TO_ODDS_API_SPORT.get(bolt_sport.upper(), bolt_sport.lower())


def odds_api_to_bolt_sport(odds_api_sport: str) -> str:
    """Convert Odds API sport key to Bolt format."""
    return ODDS_API_TO_BOLT_SPORT.get(odds_api_sport.lower(), odds_api_sport.upper())


def bolt_market_to_odds_api(bolt_market: str) -> str | None:
    """Convert Bolt market type to Odds API format."""
    return BOLT_TO_ODDS_API_MARKET.get(bolt_market.lower())


def odds_api_to_bolt_market(odds_api_market: str) -> str | None:
    """Convert Odds API market type to Bolt format."""
    return ODDS_API_TO_BOLT_MARKET.get(odds_api_market.lower())


def get_discovery_series(sport: str, market_type: str) -> str | None:
    """Get the Kalshi series ticker for player discovery.

    Uses KALSHI_MARKET_MAP for direct lookup - O(1) instead of iterating.
    Returns None for non-player-prop markets (moneyline, spread, total).
    """
    series = KALSHI_MARKET_MAP.get(sport, {}).get(market_type)
    if not series:
        return None
    # Skip non-player-prop series (game-level markets don't need player discovery)
    if market_type in ("moneyline", "spread", "total"):
        return None
    return series
