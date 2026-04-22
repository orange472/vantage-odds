"""Kalshi ticker builder for MarketState objects."""

from __future__ import annotations

from typing import TYPE_CHECKING

from clients.kalshi.http_client import KalshiHttpClient
from utils.normalize import fuzzy_match_team

from .config import KALSHI_MARKET_MAP, get_discovery_series
from .discovery_player import KalshiPlayerDirectory
from .discovery_team import KalshiTeamDirectory
from .helpers import format_date_code
from .types import EventInfo

if TYPE_CHECKING:
    from services.market.market_state import MarketState

# Market types that are player props (require player code lookup)
PLAYER_PROP_TYPES = frozenset(
    {
        "points",
        "assists",
        "rebounds",
        "threes",
        "passing_yards",
        "passing_touchdowns",
        "rushing_yards",
        "receiving_yards",
        "receptions",
        "goals",
    }
)

# Binary player props: YES/NO with no line suffix in the ticker
BINARY_PLAYER_PROPS = frozenset({"double-doubles", "triple-doubles"})


class TickerBuilder:
    """Builds Kalshi tickers from MarketState objects.

    Ticker formats by market type:
        moneyline:   {PREFIX}-{DATE}{AWAY}{HOME}-{WINNER}
        total:       {PREFIX}-{DATE}{AWAY}{HOME}-{LINE}
        spread:      {PREFIX}-{DATE}{AWAY}{HOME}-{TEAM}{LINE}
        player prop: {PREFIX}-{DATE}{AWAY}{HOME}-{PLAYER}-{LINE}

    Example:
        builder = TickerBuilder()
        ticker, side = await builder.build(market, label_index=0)
        # ("KXNBAGAME-25JAN26LALDEN-LAL", True)
    """

    def __init__(self, http_client: KalshiHttpClient | None = None):
        self._http = http_client or KalshiHttpClient()
        self.team_directory = KalshiTeamDirectory(self._http)
        self.player_directory = KalshiPlayerDirectory(self._http, self.team_directory)

    async def close(self) -> None:
        """Clean up resources and save caches."""
        self.player_directory.save_cache(force=True)
        self.team_directory.save_cache(force=True)
        await self._http.close()

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    async def build(
        self, market: MarketState, label_index: int = 0
    ) -> tuple[str | None, int | None]:
        """Build Kalshi ticker for a MarketState outcome.

        Returns (ticker, yes_side) or (None, None) if unsupported.
        yes_side: 0 if Kalshi YES → label_0, 1 if Kalshi YES → label_1.
        """
        # Validate inputs
        if not market.market_type:
            return None, None
        if label_index >= len(market.labels) or not market.labels[label_index]:
            return None, None

        # Period guard: only resolve whole-game markets to Kalshi tickers.
        # Period-specific markets (1h, 1q, etc.) don't have Kalshi equivalents.
        if market.period is not None:
            return None, None

        # Get Kalshi prefix
        prefix = KALSHI_MARKET_MAP.get(market.sport, {}).get(market.market_type.lower())
        if not prefix:
            return None, None

        # Get team codes
        away_code, home_code = await self._resolve_team_codes(market)
        if not away_code or not home_code:
            return None, None

        # Format date
        date_code = format_date_code(market.commence_time)
        if not date_code:
            return None, None

        # Base ticker: {PREFIX}-{DATE}{AWAY}{HOME}
        base = f"{prefix}-{date_code}{away_code}{home_code}"

        # Dispatch to market-specific builder
        match market.market_type:
            case "moneyline":
                return self._moneyline(market, base, away_code, home_code, label_index)
            case "total":
                return self._total(market, base, label_index)
            case "spread":
                return self._spread(market, base, away_code, home_code, label_index)
            case t if t in PLAYER_PROP_TYPES:
                return await self._player_prop(market, base, label_index)
            case t if t in BINARY_PLAYER_PROPS:
                return await self._binary_player_prop(market, base, label_index)
            case _:
                return None, None

    # -------------------------------------------------------------------------
    # Market-specific builders
    # -------------------------------------------------------------------------

    def _moneyline(
        self,
        market: MarketState,
        base: str,
        away_code: str,
        home_code: str,
        label_index: int,
    ) -> tuple[str | None, int | None]:
        """Moneyline: {BASE}-{WINNER} -> YES = this team wins.

        Each moneyline outcome has its own Kalshi ticker.
        ``yes_side`` maps Kalshi YES to ``label_index``.
        """
        label = market.labels[label_index]
        is_team, matched = fuzzy_match_team(label, market.home_team, market.away_team)

        if not is_team or not matched:
            return None, None

        winner_code = home_code if matched == market.home_team else away_code
        return f"{base}-{winner_code}", label_index

    def _total(
        self,
        market: MarketState,
        base: str,
        label_index: int,
    ) -> tuple[str | None, int | None]:
        """Total: {BASE}-{LINE} -> YES = over.

        ``yes_side`` maps Kalshi YES (over) to the label that is the
        over side.
        """
        if market.line is None:
            return None, None

        ticker = f"{base}-{int(market.line)}"
        is_over = "over" in market.labels[label_index].lower()
        return ticker, label_index if is_over else 1 - label_index

    def _spread(
        self,
        market: MarketState,
        base: str,
        away_code: str,
        home_code: str,
        label_index: int,
    ) -> tuple[str | None, int | None]:
        """Spread: {BASE}-{TEAM}{LINE} -> YES = favorite wins by LINE+.

        Ticker team is always the spread favorite.  ``yes_side`` maps
        Kalshi YES to the favorite team's label index.

        Line is normalized to home team's perspective (negative = home
        is favorite).  Rejects whole-number lines (pushes not
        representable on Kalshi).
        """
        line = market.line
        if line is None or line % 1 == 0:
            return None, None

        # Match label to team
        label = market.labels[label_index]
        is_team, matched = fuzzy_match_team(label, market.home_team, market.away_team)
        if not is_team or not matched:
            return None, None

        is_home = matched == market.home_team

        if line < 0:
            # Home is favorite → ticker uses home team code
            team_code = home_code
            yes_side = label_index if is_home else 1 - label_index
        else:
            # Away is favorite → ticker uses away team code
            team_code = away_code
            yes_side = 1 - label_index if is_home else label_index

        return f"{base}-{team_code}{abs(int(line))}", yes_side

    async def _player_prop(
        self,
        market: MarketState,
        base: str,
        label_index: int,
    ) -> tuple[str | None, int | None]:
        """Player prop: {BASE}-{PLAYER}-{LINE} -> YES = over.

        Kalshi uses integer "N+" thresholds (e.g., "25+ points").
        Bolt .5 lines map to ceil: 24.5 -> 25, whole lines pass through.
        ``yes_side`` maps Kalshi YES (over) to the over label.
        """
        if not market.player or market.line is None:
            return None, None

        frac = market.line % 1
        if frac == 0.5:
            kalshi_line = int(market.line + 0.5)
        elif frac == 0:
            kalshi_line = int(market.line)
        else:
            return None, None

        player_code = await self._resolve_player_code(market, market.player)
        if not player_code:
            return None, None

        ticker = f"{base}-{player_code}-{kalshi_line}"
        is_over = "over" in market.labels[label_index].lower()
        return ticker, label_index if is_over else 1 - label_index

    async def _binary_player_prop(
        self,
        market: MarketState,
        base: str,
        label_index: int,
    ) -> tuple[str | None, int | None]:
        """Binary player prop: {BASE}-{PLAYER} -> YES = achieves.

        For double-doubles, triple-doubles, etc. — no line in the ticker.
        ``yes_side`` maps Kalshi YES to the positive-outcome label.
        """
        if not market.player:
            return None, None

        player_code = await self._resolve_player_code(market, market.player)
        if not player_code:
            return None, None

        ticker = f"{base}-{player_code}"
        is_over = "over" in market.labels[label_index].lower()
        return ticker, label_index if is_over else 1 - label_index

    # -------------------------------------------------------------------------
    # Code resolution (with HTTP fallback)
    # -------------------------------------------------------------------------

    async def _resolve_team_codes(
        self, market: MarketState
    ) -> tuple[str | None, str | None]:
        """Resolve (away_code, home_code) from cache or Kalshi API."""
        sport = market.sport
        away = self.team_directory.get_code(sport, market.away_team)
        home = self.team_directory.get_code(sport, market.home_team)
        if away and home:
            return away, home

        # Cache miss: fetch from Kalshi
        try:
            event: EventInfo = {
                "home_team": market.home_team,
                "away_team": market.away_team,
                "commence_time": market.commence_time,
            }
            await self.team_directory.fill_from_event(sport, event)
            away = self.team_directory.get_code(sport, market.away_team)
            home = self.team_directory.get_code(sport, market.home_team)
            return away, home
        except (ValueError, KeyError):
            return None, None

    async def _resolve_player_code(
        self, market: MarketState, player: str
    ) -> str | None:
        """Resolve player code from cache or Kalshi API.

        Uses targeted discovery - fetches only the series that matches
        the market type, reducing HTTP requests by 86% (1 vs 7 for NBA).
        """
        sport = market.sport
        code = self.player_directory.get_code(sport, player)
        if code:
            return code

        # Get the specific series for this market type
        series = get_discovery_series(sport, market.market_type)
        if not series:
            return None

        # Cache miss: fetch from Kalshi using targeted discovery
        try:
            event: EventInfo = {
                "home_team": market.home_team,
                "away_team": market.away_team,
                "commence_time": market.commence_time,
            }
            await self.player_directory.fill_for_series(sport, event, player, series)
            return self.player_directory.get_code(sport, player)
        except (ValueError, KeyError):
            return None
