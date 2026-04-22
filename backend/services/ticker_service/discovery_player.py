"""Player code discovery for Kalshi ticker building.

Player codes (e.g., "LBJAMES") are learned by fetching player prop markets
from Kalshi and parsing the ticker + title.
"""

import asyncio
import logging
import time
from typing import Any

from clients.kalshi.http_client import KalshiHttpClient

from .config import (
    CACHE_SAVE_INTERVAL,
    MAX_CONCURRENT_REQUESTS,
    PLAYER_CACHE_FILE,
    PLAYER_CACHE_TTL_HIT,
    PLAYER_CACHE_TTL_MISS,
    PLAYER_GAME_CACHE_TTL,
)
from .discovery_base import KalshiDiscoveryDirectory, _current_time
from .discovery_team import KalshiTeamDirectory
from .helpers import extract_player_name, format_date_code
from .types import EventInfo

logger = logging.getLogger("Discovery.Player")


class KalshiPlayerDirectory(KalshiDiscoveryDirectory):
    """Discovers and caches Kalshi player codes.

    Usage:
    ```
    directory = KalshiPlayerDirectory(http_client, team_directory)
    code = directory.get_code("NBA", "LeBron James")  # "LBJAMES"

    # On cache miss, fetch from API with targeted series:
    await directory.fill_for_series("NBA", event, "LeBron James", "KXNBAPTS")
    ```
    """

    def __init__(
        self, http_client: KalshiHttpClient, team_directory: KalshiTeamDirectory
    ):
        """Initialize player directory with cache settings.

        Args:
            http_client: Kalshi API client for fetching markets.
            team_directory: Team directory for resolving team codes in game keys.
        """
        super().__init__(http_client, PLAYER_CACHE_FILE)
        self._team_directory = team_directory
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

        self._save_interval = CACHE_SAVE_INTERVAL
        self._ttl_hit = PLAYER_CACHE_TTL_HIT
        self._ttl_miss = PLAYER_CACHE_TTL_MISS

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    def get_code(self, sport: str, player_name: str) -> str | None:
        """Get cached player code, or None if not found.

        Args:
            player_name: Full player name (e.g., "LeBron James").

        Returns:
            Player code (e.g., "LBJAMES") or None if not cached.
        """
        cache_key = self._cache_key(sport, player_name)
        return self._lookup(cache_key)

    async def fill_for_series(
        self, sport: str, event: EventInfo, player_name: str, series: str
    ):
        """Targeted player discovery - fetches only ONE series instead of all.

        Args:
            sport: Sport key (e.g., "NBA", "NFL").
            event: Event info with home_team, away_team, commence_time.
            player_name: Player name to look up.
            series: Specific series to fetch (e.g., "KXNBAPTS" for points).
        """
        token = _current_time.set(time.time())
        try:
            cache_key = self._cache_key(sport, player_name)

            # Skip if player already cached
            if self._has_valid_entry(cache_key):
                return

            if not self._http:
                return

            game_code = self._construct_game_code(sport, event)
            if not game_code:
                return

            # Debounce by series+game to avoid repeated fetches
            debounce_key = f"series:{series}:{game_code}"
            if not self._should_fetch(debounce_key, PLAYER_GAME_CACHE_TTL):
                return

            async with self._semaphore:
                logger.info(f"Targeted discovery: {series}-{game_code}")
                await self._discover_from_series(sport, series, game_code)

            # Mark as MISS if still not found
            if self.get_code(sport, player_name) is None:
                self._put(cache_key, self._MISS)
        finally:
            _current_time.reset(token)

    async def _discover_from_series(
        self, sport: str, series: str, game_code: str
    ) -> None:
        """Fetch player codes from a SINGLE series for a game."""
        now = int(self._now())

        try:
            markets = await self._fetch_series_markets(series, game_code)
        except Exception as e:
            logger.error(f"Error fetching {series}-{game_code}: {e}")
            return

        learned = 0
        for market in markets:
            ticker = market.get("ticker", "")
            if not ticker:
                continue

            parts = ticker.split("-")
            if len(parts) < 3:
                continue

            # Player code is at index 2: PREFIX-DATETEAMS-PLAYER[-LINE]
            player_code = parts[2]
            if not player_code.isalnum():
                continue
            title = market.get("title", "")
            name = extract_player_name(title)
            if not name or not player_code:
                continue

            cache_key = self._cache_key(sport, name)
            if not self._has_valid_entry(cache_key):
                self._put(cache_key, player_code, timestamp=now)
                learned += 1

        if learned:
            logger.info(f"Learned {learned} player codes from {series}")

    # -------------------------------------------------------------------------
    # Internal
    # -------------------------------------------------------------------------

    def _construct_game_code(self, sport: str, event: EventInfo) -> str | None:
        """Build game code like "25JAN26LALDEN" from event info.

        Requires team codes to be cached for both teams.
        """
        date_code = format_date_code(event["commence_time"])
        if not date_code:
            return None

        away_code = self._team_directory.get_code(sport, event["away_team"])
        home_code = self._team_directory.get_code(sport, event["home_team"])
        if not away_code or not home_code:
            return None

        return f"{date_code}{away_code}{home_code}"

    async def _fetch_series_markets(self, series: str, game_code: str) -> list[Any]:
        """Fetch markets from a single series for a game."""
        try:
            event_ticker = f"{series}-{game_code}"
            markets_resp = await self._http.get_markets(
                event_ticker=event_ticker, limit=1000
            )
            return markets_resp.get("markets", [])
        except Exception:
            return []

    def _cache_key(self, sport: str, player_name: str) -> str:
        """Build cache key from player name."""
        return f"{sport}:{player_name.strip()}"
