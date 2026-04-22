"""Parse Bolt Odds messages into normalized update structures.

Converts Bolt Odds WebSocket messages into :class:`MarketUpdate` objects
consumed by the :class:`OrderBook`.

N-way markets (First Basket, etc.) are filtered out because they have
>2 outcomes per market_key.
"""

from collections import defaultdict
from collections.abc import Iterator
from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from rapidfuzz import fuzz

from schemas.odds import MarketClass, MarketUpdate, ParsedOutcome
from utils.logger import get_logger
from utils.normalize import normalize_name

logger = get_logger("BoltOdds")

# ---------------------------------------------------------------------------
# Lookup tables (module-level constants, zero per-call overhead)
# ---------------------------------------------------------------------------

# Bit-packed classification: bits = has_line|has_ou|has_target|is_team
# Using int keys is ~3× faster to hash than tuple[bool, bool, bool, bool].
_CLASSIFY: dict[int, MarketClass] = {
    0b0011: MarketClass.MONEYLINE,  # no line, no O/U, target, team
    0b1011: MarketClass.SPREAD,  # line, no O/U, target, team
    0b1100: MarketClass.GAME_TOTAL,  # line, O/U, no target, not team
    0b1111: MarketClass.TEAM_TOTAL,  # line, O/U, target, team
    0b1110: MarketClass.PLAYER_PROP,  # line, O/U, target, not team
}

# MarketClass → canonical market_type string (main markets only).
# Player props use the period-stripped outcome_name instead.
_CLASS_TO_TYPE: dict[MarketClass, str] = {
    MarketClass.MONEYLINE: "moneyline",
    MarketClass.SPREAD: "spread",
    MarketClass.GAME_TOTAL: "total",
    MarketClass.TEAM_TOTAL: "team_total",
}

# Period prefix → short code.  Longer prefixes first so "1st_quarter_"
# matches before a hypothetical "1st_" prefix.
_PERIOD_PREFIXES: tuple[tuple[str, str], ...] = (
    ("1st_half_", "1h"),
    ("2nd_half_", "2h"),
    ("1st_quarter_", "1q"),
    ("2nd_quarter_", "2q"),
    ("3rd_quarter_", "3q"),
    ("4th_quarter_", "4q"),
)

# First characters that can start a period prefix (for early-exit).
_PERIOD_FIRST_CHARS: frozenset[str] = frozenset("1234")

# Set-based O/U check avoids .upper() string allocation per call.
_OVER_VALUES: frozenset[str] = frozenset({"O", "o", "Over", "over", "OVER"})

# Market types that are N-way (not binary) — reject these explicitly for now.
_NWAY_PATTERNS: tuple[str, ...] = ("3_way", "3way", "three_way")

# Bolt time formats — constants for O(1) format selection.
_FMT_COMMA_SPACE = "%Y-%m-%d, %I:%M %p"  # "2026-01-27, 07:00 PM"
_FMT_COMMA_NOSPACE = "%Y-%m-%d, %I:%M%p"  # "2026-01-27, 07:00PM"
_FMT_NOCOMMA = "%Y-%m-%d %I:%M %p"  # "2026-01-27 07:00 PM"

# Bolt times are Eastern (America/New_York) — convert to UTC for storage.
_EASTERN = ZoneInfo("America/New_York")


@lru_cache(maxsize=2048)
def _parse_commence_time(when: str) -> str:
    """Return ISO 8601 datetime string or '' if unparseable."""
    if not when:
        return ""

    # Determine format without exceptions in the common case.
    if "," in when:
        if when.endswith((" AM", " PM")):
            fmt = _FMT_COMMA_SPACE
        elif when.endswith(("AM", "PM")):
            fmt = _FMT_COMMA_NOSPACE
        else:
            fmt = _FMT_COMMA_SPACE  # Best guess fallback
    else:
        fmt = _FMT_NOCOMMA

    try:
        dt_naive = datetime.strptime(when, fmt)
        dt_eastern = dt_naive.replace(tzinfo=_EASTERN)
        dt_utc = dt_eastern.astimezone(timezone.utc)
        return dt_utc.isoformat()
    except ValueError:
        logger.error(f"Could not parse {when}")
        return ""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def american_to_decimal(american: str) -> float:
    """Convert American odds string to decimal odds.

    Handles malformed data gracefully — Bolt Odds sometimes sends
    ``dict`` or ``None`` instead of a string.

    Args:
        american: American odds string (e.g., ``"+150"``, ``"-200"``).

    Returns:
        Decimal odds (e.g., ``2.5``, ``1.5``), or ``0.0`` on failure.
    """
    try:
        odds = int(american)
        if odds > 0:
            return 1 + odds / 100
        if odds < 0:
            return 1 + 100 / abs(odds)
        return 0.0
    except (ValueError, TypeError, ZeroDivisionError):
        return 0.0


def parse_bolt_message(msg: dict, timestamp: float) -> Iterator[MarketUpdate]:
    """Parse a Bolt Odds WebSocket message into MarketUpdate objects.

    Groups outcomes by ``market_key``, then yields one
    :class:`MarketUpdate` per binary market (1 or 2 outcomes).
    N-way and duplicate-label markets are silently dropped.

    Args:
        msg: Raw Bolt Odds WebSocket message dict.
        timestamp: Message receive time (Unix epoch seconds).

    Yields:
        One :class:`MarketUpdate` per valid binary market in *msg*.
    """
    data = msg.get("data", {})
    sport = data.get("sport", "")
    book = data.get("sportsbook", "")
    info = data.get("info", {})
    event_id = info.get("universal_id", "")
    home_team = data.get("home_team", "")
    away_team = data.get("away_team", "")

    if not all((sport, book, event_id, home_team, away_team)):
        return

    # Normalize commence_time from Bolt format to ISO 8601.
    commence_time = _parse_commence_time(info.get("when", ""))

    raw_outcomes = data.get("outcomes", {})
    if not raw_outcomes:
        return

    # Pre-normalize once per message (home/away repeat for every outcome).
    norm_home = normalize_name(home_team)
    norm_away = normalize_name(away_team)

    by_market: defaultdict[str, list[ParsedOutcome]] = defaultdict(list)

    for outcome in raw_outcomes.values():
        parsed = _parse_outcome(outcome, norm_home, norm_away, home_team, away_team)
        if parsed is not None:
            local_key, po = parsed
            by_market[local_key].append(po)

    for local_key, outcomes in by_market.items():
        n = len(outcomes)
        # Skip N-way markets (>2 outcomes) — binary only for now
        if n > 2:
            continue
        # Skip duplicate labels (e.g., same team listed twice)
        if n == 2 and outcomes[0].label.lower() == outcomes[1].label.lower():
            continue

        first = outcomes[0]
        yield MarketUpdate(
            sport=sport,
            event_id=event_id,
            book=book,
            market_key=f"{event_id}:{local_key}",
            outcomes=tuple(o.label for o in outcomes),
            odds=tuple(o.odds for o in outcomes),
            market_type=first.market_type,
            line=first.line,
            player=first.player,
            period=first.period,
            home_team=home_team,
            away_team=away_team,
            commence_time=commence_time,
            timestamp=timestamp,
        )


# ---------------------------------------------------------------------------
# Outcome parsing (hot path — called once per outcome record)
# ---------------------------------------------------------------------------


def _parse_outcome(
    outcome: dict,
    norm_home: str,
    norm_away: str,
    home_team: str,
    away_team: str,
) -> tuple[str, ParsedOutcome] | None:
    """Parse a single Bolt outcome into a local market key and outcome data.

    1. Extract and validate raw fields (odds, name, line, O/U, target).
    2. Classify via bit-packed lookup table.
    3. Compute derived values once (period, is_over, market_type).
    4. Build label and local market key per :class:`MarketClass`.

    Args:
        outcome: Single outcome dict from the Bolt ``outcomes`` map.
        norm_home: Pre-normalized home team name.
        norm_away: Pre-normalized away team name.

    Returns:
        ``(local_market_key, ParsedOutcome)`` on success, or ``None``
        if the outcome is unparseable or its field combination is
        unclassifiable.
    """
    # --- 1. Extract & validate raw fields ---------------------------------
    odds = american_to_decimal(outcome.get("odds", ""))
    if odds <= 0:
        return None

    outcome_name = outcome.get("outcome_name", "")
    if not outcome_name:
        return None

    line = _parse_line(outcome.get("outcome_line"))
    over_under: str | None = outcome.get("outcome_over_under")
    target: str | None = outcome.get("outcome_target")

    # --- 2. Classify -------------------------------------------------------
    is_team, display_target, norm_target = _match_target(
        target, norm_home, norm_away, home_team, away_team
    )

    # Bit-pack: has_line(3) | has_ou(2) | has_target(1) | is_team(0)
    key = (
        ((line is not None) << 3)
        | ((over_under is not None) << 2)
        | ((target is not None) << 1)
        | is_team
    )
    market_class = _CLASSIFY.get(key)
    if market_class is None:
        return None

    # --- 3. Derived values (each computed exactly once) --------------------
    raw_type = outcome_name.strip().lower().replace(" ", "_")

    # Reject N-way markets explicitly (defense-in-depth)
    if "3" in raw_type and any(pat in raw_type for pat in _NWAY_PATTERNS):
        return None

    period, base_type = _split_period(raw_type)
    is_over = over_under in _OVER_VALUES if over_under is not None else None
    market_type = _CLASS_TO_TYPE.get(market_class, base_type)
    player = None if is_team else target

    # --- 4. Build label + local market key --------------------------------
    # Local market key retains raw_type (with period prefix) for uniqueness
    label: str | None
    local_key: str

    if market_class is MarketClass.MONEYLINE:
        label = display_target
        local_key = raw_type

    elif market_class is MarketClass.SPREAD:
        assert line is not None
        line = line if norm_target == norm_home else -line

        label = display_target
        local_key = f"{raw_type}:{line}"

    elif market_class is MarketClass.GAME_TOTAL:
        label = "Over" if is_over else "Under"
        local_key = f"{raw_type}:{line}"

    elif (
        market_class is MarketClass.TEAM_TOTAL
        or market_class is MarketClass.PLAYER_PROP
    ):
        direction = "Over" if is_over else "Under"
        label = f"{display_target} {direction}"
        local_key = f"{raw_type}:{norm_target}:{line}"

    else:
        return None

    if label is None:
        return None

    parsed = ParsedOutcome(label, odds, market_type, line, player, is_over, period)
    return (local_key, parsed)


# ---------------------------------------------------------------------------
# Helpers (each does exactly one thing, called at most once per outcome)
# ---------------------------------------------------------------------------


def _parse_line(line: str | None) -> float | None:
    """Parse a line string to a float.

    Some sportsbooks embed the player name in the line field
    (e.g., ``"Carlton Carrington 14.5"``).  On initial parse failure
    the trailing whitespace-separated token is extracted and retried.

    Args:
        line: Raw ``outcome_line`` value from Bolt, or ``None``.

    Returns:
        Parsed float line value, or ``None`` if absent / unparseable.
    """
    if not line:
        return None
    try:
        return float(line)
    except (ValueError, TypeError):
        try:
            return float(line.rsplit(maxsplit=1)[-1])
        except (ValueError, TypeError, IndexError):
            return None


def _match_target(
    target: str | None,
    norm_home: str,
    norm_away: str,
    home_team: str,
    away_team: str,
    threshold: int = 85,
) -> tuple[bool, str | None, str | None]:
    """Identify whether *target* is a team and return display + normalized forms.

    Returns a triple ``(is_team, display_target, norm_target)`` where
    *display_target* preserves original casing for labels and
    *norm_target* is lowercase for market key construction.

    Args:
        target: Raw ``outcome_target`` string, or ``None``.
        norm_home: Pre-normalized home team name.
        norm_away: Pre-normalized away team name.
        home_team: Original-case home team name.
        away_team: Original-case away team name.
        threshold: Minimum fuzzy similarity score (0-100).

    Returns:
        ``(is_team, display_target, norm_target)``.
    """
    if not target:
        return False, None, None

    norm_target = normalize_name(target)

    # Fast path: exact match after normalization
    if norm_target == norm_home:
        return True, home_team, norm_home
    if norm_target == norm_away:
        return True, away_team, norm_away

    # Slow path: fuzzy matching
    home_score = fuzz.ratio(norm_target, norm_home)
    away_score = fuzz.ratio(norm_target, norm_away)

    if home_score >= threshold and home_score >= away_score:
        return True, home_team, norm_home
    if away_score >= threshold:
        return True, away_team, norm_away

    # Non-team target (player) — use raw target for display
    return False, target, norm_target


def _split_period(raw_type: str) -> tuple[str | None, str]:
    """Split a period prefix from a raw outcome name in a single pass.

    All known period prefixes start with a digit (``'1'``-``'4'``).
    Full-game outcomes (≈80% of volume) are short-circuited by
    checking the first character before entering the prefix loop.

    Args:
        raw_type: Snake-cased outcome name (e.g., ``"1st_quarter_points"``).

    Returns:
        ``(period_code, base_type)`` — *period_code* is ``None`` for
        full-game markets, otherwise a short code like ``"1q"`` or
        ``"1h"``.  *base_type* is *raw_type* with the prefix stripped.
    """
    # Early exit: ~80% of outcomes are full-game (no digit prefix).
    if raw_type[0] not in _PERIOD_FIRST_CHARS:
        return None, raw_type
    for prefix, code in _PERIOD_PREFIXES:
        if raw_type.startswith(prefix):
            return code, raw_type[len(prefix) :]
    return None, raw_type
