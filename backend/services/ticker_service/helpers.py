"""Helper functions for Kalshi discovery."""

from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from .config import KALSHI_MARKET_MAP


def get_prop_market_prefix(sport: str, market_key: str) -> str | None:
    """Gets the Kalshi series prefix for a given prop market."""
    return KALSHI_MARKET_MAP.get(sport, {}).get(market_key)


@lru_cache(maxsize=256)
def format_date_code(commence_time: str | datetime | None) -> str | None:
    """Convert commence time to Kalshi date code (YYMMMDD in Eastern)."""
    if not commence_time:
        return None
    try:
        if isinstance(commence_time, str):
            # Try ISO format first, then Bolt's human-readable format
            try:
                dt = datetime.fromisoformat(commence_time.replace("Z", "+00:00"))
            except ValueError:
                dt = datetime.strptime(commence_time, "%Y-%m-%d, %I:%M %p")
                dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = commence_time

        # Ensure timezone awareness
        if not dt.tzinfo:
            dt = dt.replace(tzinfo=timezone.utc)

        dt_eastern = dt.astimezone(ZoneInfo("America/New_York"))
        return dt_eastern.strftime("%y%b%d").upper()
    except Exception:
        return None


def extract_player_name(title: str) -> str | None:
    """Extracts player name from a market title."""
    if ": " in title:
        return title.split(": ")[0].strip()
    if " records " in title:
        return title.split(" records ")[0].strip()
    return None
