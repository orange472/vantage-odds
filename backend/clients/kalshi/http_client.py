"""Kalshi REST API client with rate limiting and tenacity retry."""

from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from utils.logger import get_logger

from .auth import KalshiAuth
from .rate_limiter import TokenBucket
from .types import RateLimitError

logger = get_logger("KalshiHTTP")

BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"
MAX_PAGE_SIZE = 1000

# Rate limiting: Kalshi allows ~7 requests in burst, then ~2-3/sec sustained.
RATE_LIMIT_RATE = 3.0  # tokens/sec sustained refill rate
RATE_LIMIT_BURST = 5  # max burst capacity (tokens)


class KalshiHttpClient:
    """Async HTTP client for Kalshi with proactive rate limiting.

    Uses a throttle to enforce minimum interval between requests,
    preventing 429 cascades. Tenacity retries handle any that slip through.
    """

    def __init__(self):
        self._auth = KalshiAuth()
        self._http = httpx.AsyncClient(http2=True, timeout=10.0)
        self._throttle = TokenBucket(RATE_LIMIT_RATE, RATE_LIMIT_BURST)

    async def close(self) -> None:
        await self._http.aclose()

    async def get_markets(
        self,
        *,
        series_ticker: str | None = None,
        event_ticker: str | None = None,
        limit: int = MAX_PAGE_SIZE,
    ) -> dict[str, Any]:
        """Fetch all markets with automatic pagination."""
        if not self._auth.has_credentials:
            return {}

        params: dict[str, Any] = {"limit": min(limit, MAX_PAGE_SIZE)}
        if series_ticker:
            params["series_ticker"] = series_ticker
        if event_ticker:
            params["event_ticker"] = event_ticker

        return await self._paginated_get("/markets", params, "markets")

    async def get_series(self, *, limit: int = MAX_PAGE_SIZE) -> dict[str, Any]:
        """Fetch all series with automatic pagination."""
        if not self._auth.has_credentials:
            return {}
        params: dict[str, Any] = {"limit": min(limit, MAX_PAGE_SIZE)}
        return await self._paginated_get("/series", params, "series")

    async def get_series_detail(self, series_ticker: str) -> dict[str, Any]:
        """Fetch a single series detail."""
        if not self._auth.has_credentials:
            return {}
        return await self._execute_request(f"/series/{series_ticker}", {})

    async def get_events(
        self, *, limit: int = 200, series_ticker: str | None = None
    ) -> dict[str, Any]:
        """Fetch all events with automatic pagination."""
        if not self._auth.has_credentials:
            return {}
        params: dict[str, Any] = {"limit": min(limit, 200)}
        if series_ticker:
            params["series_ticker"] = series_ticker
        return await self._paginated_get("/events", params, "events")

    async def get_event(
        self, event_ticker: str, *, with_markets: bool = False
    ) -> dict[str, Any]:
        """Fetch a single event; optionally include markets."""
        if not self._auth.has_credentials:
            return {}
        params: dict[str, Any] = {}
        if with_markets:
            params["with_markets"] = "true"
        return await self._execute_request(f"/events/{event_ticker}", params)

    async def _paginated_get(
        self, path: str, params: dict[str, Any], results_key: str
    ) -> dict[str, Any]:
        """Paginate through all results."""
        all_results: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            if cursor:
                params["cursor"] = cursor
            page = await self._execute_request(path, params)
            all_results.extend(page.get(results_key, []))
            cursor = page.get("cursor")
            if not cursor:
                break
        return {results_key: all_results}

    @retry(
        retry=retry_if_exception_type(RateLimitError),
        wait=wait_exponential(multiplier=0.025, min=0.025, max=0.5),
        stop=stop_after_attempt(5),
        reraise=True,
    )
    async def _execute_request(
        self, path: str, params: dict[str, Any]
    ) -> dict[str, Any]:
        """Execute a single request with rate limiting and tenacity retry."""
        await self._throttle.acquire()

        # Build full path with query string for signing
        query = "&".join(f"{k}={v}" for k, v in params.items())
        full_path = f"{path}?{query}" if query else path

        headers = self._auth.build_http_headers("GET", full_path)
        if not headers:
            return {}

        resp = await self._http.get(
            f"{BASE_URL}{path}",
            params=params,
            headers=headers,
        )
        if resp.status_code == 429:
            raise RateLimitError()

        resp.raise_for_status()
        return resp.json()
