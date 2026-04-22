"""Team code discovery for Kalshi ticker building.

Team codes (e.g., "LAL", "DEN") are learned by fetching moneyline markets
from Kalshi and parsing the ticker suffix.
"""

import asyncio
import logging
import time

from rapidfuzz import fuzz, process

from clients.kalshi.http_client import KalshiHttpClient
from utils.normalize import normalize_name

from .config import (
    CACHE_SAVE_INTERVAL,
    KALSHI_MARKET_MAP,
    MAX_CONCURRENT_REQUESTS,
    TEAM_CACHE_FILE,
    TEAM_CACHE_TTL_HIT,
    TEAM_CACHE_TTL_MISS,
    TEAM_SERIES_CACHE_TTL,
)
from .discovery_base import KalshiDiscoveryDirectory, _current_time
from .types import EventInfo

logger = logging.getLogger("Discovery.Team")


class KalshiTeamDirectory(KalshiDiscoveryDirectory):
    """Discovers and caches Kalshi team codes (2-3 letter abbreviations used in
    Kalshi tickers).

    Usage:
    ```
    directory = KalshiTeamDirectory(http_client)
    code = directory.get_code("NBA", "Los Angeles Lakers")  # "LAL"

    # On cache miss, fetch from API:
    await directory.fill_from_event("NBA", {
        "home_team": "Denver Nuggets",
        "away_team": "Los Angeles Lakers",
        "commence_time": "2025-01-26T19:00:00Z",
    })
    ```
    """

    def __init__(self, http_client: KalshiHttpClient):
        """Initialize team directory with cache settings.

        Args:
            http_client: Kalshi API client for fetching markets.
        """
        super().__init__(http_client, TEAM_CACHE_FILE)
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

        self._save_interval = CACHE_SAVE_INTERVAL
        self._ttl_hit = TEAM_CACHE_TTL_HIT
        self._ttl_miss = TEAM_CACHE_TTL_MISS

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    def get_code(self, sport: str, team_name: str) -> str | None:
        """Get cached team code, or None if not found.

        Tries exact match first, then fuzzy match on normalized team names.

        Args:
            sport: Sport key (e.g., "NBA", "NFL").
            team_name: Full team name (e.g., "Los Angeles Lakers").

        Returns:
            Team code (e.g., "LAL") or None if not cached.
        """
        cache_key = self._cache_key(sport, team_name)
        if (code := self._lookup(cache_key)) is not None:
            return code

        # Try fuzzy match for variations like "Lakers" vs "Los Angeles Lakers"
        matched_key = self._find_matching_key(sport, team_name)
        if matched_key and (code := self._lookup(matched_key)) is not None:
            # Backfill: alias the Bolt name for instant future lookups
            self._put(cache_key, code)
            return code

        return None

    async def fill_from_event(self, sport: str, event: EventInfo) -> None:
        """Ensure team codes are cached for teams in this event.

        Fetches from Kalshi API if codes not already cached. Debounced
        to avoid repeated API calls for the same series.

        Args:
            sport: Sport key (e.g., "NBA", "NFL").
            event: Event info with home_team, away_team, commence_time.
        """
        if not self._http:
            return

        # Get moneyline series prefix for this sport
        series = KALSHI_MARKET_MAP.get(sport, {}).get("moneyline")
        if not series:
            return

        token = _current_time.set(time.time())
        try:
            home_key = self._cache_key(sport, event["home_team"])
            away_key = self._cache_key(sport, event["away_team"])

            # Skip if both teams already cached
            if self._has_valid_entry(home_key) and self._has_valid_entry(away_key):
                return

            # Debounce by series to avoid hammering API
            if not self._should_fetch(f"series:{series}", TEAM_SERIES_CACHE_TTL):
                return

            async with self._semaphore:
                logger.info(f"Fetching {series} markets to discover team codes")
                await self._discover_teams(series, sport)
        finally:
            _current_time.reset(token)

    # -------------------------------------------------------------------------
    # Internal
    # -------------------------------------------------------------------------

    async def _discover_teams(self, series: str, sport: str) -> None:
        """Fetch markets from series and extract team codes."""
        try:
            now = self._now()
            markets = await self._http.get_markets(series_ticker=series)
            updates = self._extract_team_codes(markets)

            for team_name, code in updates.items():
                cache_key = self._cache_key(sport, team_name)
                self._put(cache_key, code, timestamp=now)

            logger.info(f"Learned {len(updates)} team codes for {sport}")

        except Exception as e:
            logger.error(f"Failed to discover teams for {series}: {e}")

    def _extract_team_codes(self, markets: dict) -> dict[str, str]:
        """Extracts "team name to code" mappings from market data.

        Parses tickers like "KXNBAGAME-25JAN26LALDEN-LAL" where:
        - the suffix "LAL" is the Kalshi team code
        - `yes_sub_title` contains the full team name

        Returns:
            dict: Mapping of team names to Kalshi codes.
        """
        updates: dict[str, str] = {}

        for market in markets.get("markets", []):
            ticker = market.get("ticker", "")
            if not ticker or "-" not in ticker:
                continue

            parts = ticker.split("-")
            if len(parts) < 3:
                continue

            suffix = parts[-1]
            if not suffix.isalpha():
                continue

            team_name = market.get("yes_sub_title")
            if team_name and team_name != suffix:
                updates[team_name] = suffix

        return updates

    def _find_matching_key(self, sport: str, team_name: str) -> str | None:
        """Find cache key by fuzzy team name match."""
        if not team_name:
            return None

        prefix = f"{sport}:"
        cache = self._cache

        # Map full cache key -> team name portion, so extractOne can return the key.
        choices = {key: key[len(prefix) :] for key in cache if key.startswith(prefix)}
        if not choices:
            return None

        threshold = 85
        result = process.extractOne(
            team_name,
            choices,
            scorer=fuzz.token_set_ratio,
            processor=normalize_name,
            score_cutoff=threshold,
        )
        if not result:
            return None

        _, _, best_key = result
        return best_key

    def _cache_key(self, sport: str, team_name: str) -> str:
        """Build cache key: '{sport}:{team_name}'."""
        return f"{sport}:{team_name.strip()}"
