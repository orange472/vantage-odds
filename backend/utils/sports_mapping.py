"""Sports mapping utilities.

This module handles sport key resolution.
Discovery logic has been moved to `backend.utils.discovery`.
"""

from generated.market_enums import SportKey


def resolve_sport_key(input_str: str) -> SportKey | None:
    """Resolves a sport string to a canonical SportKey enum.

    Uses fuzzy matching to handle variations in sport names (e.g. "nfl", "football").

    Args:
        input_str: The raw sport string from an external source.

    Returns:
        SportKey enum if matched, None otherwise.
    """
    if not input_str:
        return None
    s = input_str.lower().strip()

    try:
        return SportKey(s)
    except ValueError:
        pass

    # Heuristic matching
    if "nba" in s or "basketball" in s:
        return SportKey.NBA
    if "nfl" in s or "football" in s:
        return SportKey.NFL
    if "nhl" in s or "hockey" in s:
        return SportKey.NHL
    if "ncaaf" in s or ("college" in s and "football" in s):
        return SportKey.NCAAF
    if "ncaab" in s or ("college" in s and "basketball" in s):
        return SportKey.NCAAB

    return None
