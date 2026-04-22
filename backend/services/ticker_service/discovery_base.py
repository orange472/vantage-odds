"""Base class for Kalshi code discovery with TTL cache.

Subclasses implement entity-specific fetching logic (team vs player).
"""

import asyncio
import json
import logging
import time
from contextvars import ContextVar
from pathlib import Path

from clients.kalshi.http_client import KalshiHttpClient

from .types import Cache, CacheEntry

logger = logging.getLogger("Discovery")

# Allows callers to batch a single timestamp across multiple lookups.
_current_time: ContextVar[float | None] = ContextVar("_current_time", default=None)


class KalshiDiscoveryDirectory:
    """Base class for Kalshi code discovery with TTL cache.

    Cache entries have format: {"c": "CODE", "t": timestamp}
    Special value "__MISS__" marks failed lookups.

    Subclasses should:
        1. Set _ttl_hit and _ttl_miss in __init__
        2. Implement get_code() for entity-specific lookup
        3. Implement fill_from_*() methods for API-based discovery

    Attributes:
        _http: HTTP client for fetching discovery data.
        _cache_file: Path to the JSON cache file.
        _cache: In-memory cache of code mappings.
        _debounce: Tracks last fetch time per source (prevents API spam).
    """

    _MISS = "__MISS__"

    def __init__(self, http_client: KalshiHttpClient, cache_file: Path):
        """Initialize directory and load existing cache from disk.

        Args:
            http_client: Kalshi API client for discovery requests.
            cache_file: Path to persist cache between sessions.
        """
        self._http = http_client
        self._cache_file = cache_file
        self._cache: dict[str, CacheEntry] = {}
        self._debounce: dict[str, float] = {}
        self._dirty = False
        self._last_save = 0.0
        self._save_interval = 300.0

        self._ttl_hit = float("inf")
        self._ttl_miss = float("inf")

        self._load_cache()

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    def save_cache(self, force: bool = False) -> None:
        """Saves the cache to disk synchronously."""
        if not self._dirty:
            return
        now = self._now()
        if force or now - self._last_save >= self._save_interval:
            self._write_cache()

    async def save_cache_async(self, force: bool = False) -> None:
        """Non-blocking cache save using thread pool."""
        if not self._dirty:
            return
        now = self._now()
        if force or now - self._last_save >= self._save_interval:
            await asyncio.to_thread(self._write_cache)

    def cleanup_cache(self) -> None:
        """Remove expired entries from cache."""
        token = _current_time.set(time.time())
        try:
            now = self._now()
            expired = [
                key
                for key, entry in self._cache.items()
                if (now - entry["t"])
                >= (self._ttl_miss if entry["c"] == self._MISS else self._ttl_hit)
            ]
            for key in expired:
                del self._cache[key]
            if expired:
                self._dirty = True
                logger.info(f"Pruned {len(expired)} entries from cache.")
        finally:
            _current_time.reset(token)

    # -------------------------------------------------------------------------
    # Cache operations
    # -------------------------------------------------------------------------

    def _put(self, cache_key: str, code: str, timestamp: float | None = None):
        """Store a code in the cache. Skips write if entry unchanged."""
        ts = timestamp if timestamp is not None else self._now()
        new_entry: CacheEntry = {"c": code, "t": ts}
        if self._cache.get(cache_key) == new_entry:
            return
        self._cache[cache_key] = new_entry
        self._dirty = True

    def _lookup(self, cache_key: str) -> str | None:
        """Return cached code if fresh and not a MISS, else None."""
        entry = self._fresh_entry(cache_key)
        if entry is None or entry["c"] == self._MISS:
            return None
        return entry["c"]

    def _has_valid_entry(self, cache_key: str) -> bool:
        """Check if cache entry exists and hasn't expired (including MISSes)."""
        return self._fresh_entry(cache_key) is not None

    def _fresh_entry(self, cache_key: str) -> CacheEntry | None:
        """Return cache entry if it exists and hasn't expired, else None."""
        if (entry := self._cache.get(cache_key)) is None:
            return None
        ttl = self._ttl_miss if entry["c"] == self._MISS else self._ttl_hit
        if (self._now() - entry["t"]) < ttl:
            return entry
        return None

    def _should_fetch(self, debounce_key: str, ttl: float) -> bool:
        """Check if enough time has passed to re-fetch from this source.

        Used to debounce API requests. Once a source is fetched, subsequent
        requests within the TTL window return False immediately.

        Args:
            debounce_key: Unique identifier for the fetch source.
            ttl: Minimum seconds between fetches from this source.

        Returns:
            True if should fetch (TTL expired), False if too recent.
        """
        now = self._now()
        if now - self._debounce.get(debounce_key, 0) < ttl:
            return False
        self._debounce[debounce_key] = now
        return True

    # -------------------------------------------------------------------------
    # Internal
    # -------------------------------------------------------------------------

    def _load_cache(self) -> None:
        """Loads the cache from disk (sync — acceptable at startup)."""
        if not self._cache_file.exists():
            return
        try:
            data: Cache = json.loads(self._cache_file.read_text())
            self._cache = data
        except Exception:
            logger.warning(
                f"Failed to load cache from {self._cache_file}", exc_info=True
            )

    def _write_cache(self) -> None:
        """Sync write — called directly or via asyncio.to_thread."""
        try:
            self._cache_file.parent.mkdir(parents=True, exist_ok=True)
            self._cache_file.write_text(json.dumps(self._cache, indent=2))
            self._dirty = False
            self._last_save = self._now()
        except Exception:
            logger.warning(f"Failed to save cache to {self._cache_file}", exc_info=True)

    def _now(self) -> float:
        """Returns current time, or batched timestamp if ContextVar is set."""
        return _current_time.get() or time.time()
