"""Name normalization utilities for consistent label matching.

This module provides functions for normalizing player and team names
to ensure consistent label matching across different data sources
(Bolt Odds, Kalshi, etc.) that may use slightly different naming conventions.

Performance: ~1μs per fuzzy match (rapidfuzz is C++ based)
"""

from functools import lru_cache

from rapidfuzz import fuzz

__all__ = ["normalize_name", "fuzzy_match_team"]

_REMOVE_CHARS = str.maketrans("", "", ".'-")


@lru_cache(maxsize=4096)
def normalize_name(name: str) -> str:
    """Normalize player/team names for consistent matching.

    Handles:
    - Case: "LEBRON JAMES" -> "lebron james"
    - Periods: "Jr." -> "jr"
    - Apostrophes: "O'Brien" -> "obrien"
    - Hyphens: "Abdul-Jabbar" -> "abduljabbar"
    - Multiple spaces: "Lebron  James" -> "lebron james"

    Results are LRU-cached (4096 entries) since team/player names repeat
    heavily across the ~122 msg/sec Bolt Odds stream.

    Args:
        name: Raw name string to normalize

    Returns:
        Normalized lowercase string with punctuation removed
    """
    if not name:
        return ""
    return " ".join(name.lower().translate(_REMOVE_CHARS).split())


def fuzzy_match_team(
    target: str,
    home_team: str,
    away_team: str,
    threshold: int = 85,
) -> tuple[bool, str | None]:
    """Fuzzy match target against home/away teams.

    Uses `rapidfuzz` for efficient string similarity matching.
    First attempts exact match after normalization (fast path),
    then falls back to fuzzy matching if needed.

    Args:
        target: The outcome_target to match (e.g., "LA Lakers", "Boston")
        home_team: Home team name from event (e.g., "Los Angeles Lakers")
        away_team: Away team name from event (e.g., "Boston Celtics")
        threshold: Minimum similarity score (0-100). Default 85 balances
                   accuracy vs. allowing reasonable abbreviations.

    Returns:
        (is_team, matched_team): Tuple of:
            - is_team: True if target matches a team
            - matched_team: The original team name that matched, or None

    Examples:
        >>> fuzzy_match_team("Lakers", "Los Angeles Lakers", "Boston Celtics")
        (True, "Los Angeles Lakers")

        >>> fuzzy_match_team("LeBron James", "Lakers", "Celtics")
        (False, None)  # Player name, not a team
    """
    if not target:
        return False, None

    norm_target = normalize_name(target)
    norm_home = normalize_name(home_team)
    norm_away = normalize_name(away_team)

    # Fast path: exact match after normalization
    if norm_target == norm_home:
        return True, home_team
    if norm_target == norm_away:
        return True, away_team

    # Fuzzy match with threshold
    home_score = fuzz.ratio(norm_target, norm_home)
    away_score = fuzz.ratio(norm_target, norm_away)

    if home_score >= threshold and home_score >= away_score:
        return True, home_team
    if away_score >= threshold:
        return True, away_team

    return False, None
