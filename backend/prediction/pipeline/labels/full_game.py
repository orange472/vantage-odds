"""Full-game NBA outcome labels for historical market snapshots."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from importlib import import_module
from typing import Any, Protocol, cast
from zoneinfo import ZoneInfo

from prediction.core.hashing.canonical import canonical_sha256
from prediction.pipeline.adapters.timescale import (
    ProjectedMarketSnapshot,
    normalize_book_name,
)

_NBA_EASTERN = ZoneInfo("America/New_York")
_TEAM_ALIASES = {
    "laclippers": "losangelesclippers",
    "lalakers": "losangeleslakers",
    "nyknicks": "newyorkknicks",
}


@dataclass(frozen=True, slots=True)
class FullGameResult:
    """Terminal full-game score matched to one historical event."""

    event_id: str
    home_team: str
    away_team: str
    final_home_score: int
    final_away_score: int
    source: str = "manual"
    source_game_id: str | None = None


@dataclass(frozen=True, slots=True)
class FullGameLabel:
    """Resolved market-side outcome label for one full-game market row."""

    label_value: bool | None
    is_push: bool
    exclusion_reason: str | None
    label_source: str | None = None
    label_source_event_id: str | None = None
    label_source_game_id: str | None = None
    final_score_home: int | None = None
    final_score_away: int | None = None
    settlement_hash: str | None = None


class FullGameLabelResolver(Protocol):
    """Protocol for components that can label projected full-game snapshots."""

    def resolve(
        self,
        snapshot: ProjectedMarketSnapshot,
        side_key: str,
    ) -> FullGameLabel:
        """Return the side-oriented terminal label for one projected row."""
        ...


class StaticFullGameLabelResolver:
    """Resolve labels from an already-known event-result mapping."""

    def __init__(
        self,
        results_by_event_id: Mapping[str, FullGameResult],
        ambiguous_event_ids: Iterable[str] = (),
    ) -> None:
        """Store terminal results and events that must fail closed."""
        self._results_by_event_id = dict(results_by_event_id)
        self._ambiguous_event_ids = set(ambiguous_event_ids)

    def resolve(
        self,
        snapshot: ProjectedMarketSnapshot,
        side_key: str,
    ) -> FullGameLabel:
        """Return a full-game moneyline, spread, or total label."""
        if snapshot.event_id in self._ambiguous_event_ids:
            return _unlabeled("ambiguous_terminal_result")
        result = self._results_by_event_id.get(snapshot.event_id)
        if result is None:
            return _unlabeled("unresolved_result")
        return resolve_full_game_label(snapshot, side_key, result)


class NbaApiFullGameLabelResolver(StaticFullGameLabelResolver):
    """Resolve NBA full-game labels from the public nba_api scoreboard endpoint."""

    @classmethod
    def from_snapshots(
        cls,
        snapshots: Sequence[ProjectedMarketSnapshot],
    ) -> NbaApiFullGameLabelResolver:
        """Fetch final NBA scores needed to label the supplied snapshots."""
        provider = NbaApiFinalScoreProvider()
        matched = provider.results_for_snapshots(snapshots)
        return cls(matched.results_by_event_id, matched.ambiguous_event_ids)


class NbaApiFinalScoreProvider:
    """Fetch and match NBA final scores without importing nba_api at module load."""

    def results_for_snapshots(
        self,
        snapshots: Sequence[ProjectedMarketSnapshot],
    ) -> _MatchedResults:
        """Return final scores matched by home/away teams and game date."""
        scoreboard_results = self._scoreboard_results(_scoreboard_dates(snapshots))
        return _match_scoreboard_results(snapshots, scoreboard_results)

    def _scoreboard_results(self, dates: Sequence[date]) -> list[_ScoreboardResult]:
        """Fetch and parse each requested NBA scoreboard date once."""
        results: list[_ScoreboardResult] = []
        for game_date in dates:
            results.extend(_parse_scoreboard(self._fetch_scoreboard(game_date), game_date))
        return results

    def _fetch_scoreboard(self, game_date: date) -> Mapping[str, object]:
        """Fetch one scoreboard date through nba_api."""
        try:
            module = import_module("nba_api.stats.endpoints.scoreboardv2")
        except ModuleNotFoundError as exc:
            raise RuntimeError("nba_api is required for --label-source nba-api") from exc
        scoreboard_cls = cast(Any, module).ScoreboardV2
        scoreboard = scoreboard_cls(game_date=game_date.isoformat())
        data = scoreboard.get_dict()
        if not isinstance(data, Mapping):
            raise RuntimeError("nba_api returned an unexpected scoreboard payload")
        return data


@dataclass(frozen=True, slots=True)
class _MatchedResults:
    """Matched final-score results and events that could not be matched uniquely."""

    results_by_event_id: dict[str, FullGameResult]
    ambiguous_event_ids: set[str]


@dataclass(frozen=True, slots=True)
class _ScoreboardResult:
    """One final game result parsed from NBA scoreboard data."""

    source_game_id: str
    game_date: date
    home_team: str
    away_team: str
    final_home_score: int
    final_away_score: int


def resolve_full_game_label(
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
    result: FullGameResult,
) -> FullGameLabel:
    """Resolve one full-game market label against a terminal score."""
    market_type = snapshot.market_type.lower()
    if snapshot.market_period and snapshot.market_period.lower() != "full":
        return _unlabeled("unsupported_market_period")
    if result.event_id != snapshot.event_id:
        return _unlabeled("terminal_event_mismatch")
    if not _result_matches_snapshot(snapshot, result):
        return _unlabeled("terminal_team_mismatch")
    if market_type == "moneyline":
        return _moneyline_label(side_key, result)
    if market_type == "spread":
        return _spread_label(snapshot, side_key, result)
    if market_type == "total":
        return _total_label(snapshot, side_key, result)
    return _unlabeled("unsupported_market_type")


def _moneyline_label(side_key: str, result: FullGameResult) -> FullGameLabel:
    """Resolve a home/away moneyline label."""
    if side_key not in {"home", "away"}:
        return _unlabeled("ambiguous_market_metadata")
    home_won = result.final_home_score > result.final_away_score
    if result.final_home_score == result.final_away_score:
        return _settled_label(None, True, "push", result)
    return _settled_label(home_won if side_key == "home" else not home_won, False, None, result)


def _spread_label(
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
    result: FullGameResult,
) -> FullGameLabel:
    """Resolve a home-spread line label for the selected home/away side."""
    if side_key not in {"home", "away"}:
        return _unlabeled("ambiguous_market_metadata")
    line = _line_decimal(snapshot)
    if line is None:
        return _unlabeled("missing_market_line")
    home_margin = Decimal(result.final_home_score - result.final_away_score)
    adjusted_margin = home_margin + line
    if adjusted_margin == 0:
        return _settled_label(None, True, "push", result)
    home_covers = adjusted_margin > 0
    return _settled_label(
        home_covers if side_key == "home" else not home_covers,
        False,
        None,
        result,
    )


def _total_label(
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
    result: FullGameResult,
) -> FullGameLabel:
    """Resolve an over/under total line label."""
    if side_key not in {"over", "under"}:
        return _unlabeled("ambiguous_market_metadata")
    line = _line_decimal(snapshot)
    if line is None:
        return _unlabeled("missing_market_line")
    total_margin = Decimal(result.final_home_score + result.final_away_score) - line
    if total_margin == 0:
        return _settled_label(None, True, "push", result)
    over_won = total_margin > 0
    return _settled_label(over_won if side_key == "over" else not over_won, False, None, result)


def _line_decimal(snapshot: ProjectedMarketSnapshot) -> Decimal | None:
    """Return a market line from snapshot metadata."""
    if snapshot.line is None:
        return None
    try:
        return Decimal(snapshot.line)
    except InvalidOperation:
        return None


def _unlabeled(reason: str) -> FullGameLabel:
    """Return an explicit unresolved/unsupported label."""
    return FullGameLabel(None, False, reason)


def _settled_label(
    label_value: bool | None,
    is_push: bool,
    reason: str | None,
    result: FullGameResult,
) -> FullGameLabel:
    """Return a settled label carrying source-score provenance."""
    settlement_payload = {
        "event_id": result.event_id,
        "final_score_away": result.final_away_score,
        "final_score_home": result.final_home_score,
        "source": result.source,
        "source_game_id": result.source_game_id,
    }
    return FullGameLabel(
        label_value=label_value,
        is_push=is_push,
        exclusion_reason=reason,
        label_source=result.source,
        label_source_event_id=result.event_id,
        label_source_game_id=result.source_game_id,
        final_score_home=result.final_home_score,
        final_score_away=result.final_away_score,
        settlement_hash=canonical_sha256(settlement_payload),
    )


def _result_matches_snapshot(
    snapshot: ProjectedMarketSnapshot,
    result: FullGameResult,
) -> bool:
    """Return true only when result teams agree with snapshot metadata."""
    if snapshot.home_team is None or snapshot.away_team is None:
        return False
    return (
        _team_key(snapshot.home_team) == _team_key(result.home_team)
        and _team_key(snapshot.away_team) == _team_key(result.away_team)
    )


def _scoreboard_dates(snapshots: Sequence[ProjectedMarketSnapshot]) -> list[date]:
    """Return deterministic NBA scoreboard dates needed for snapshot events."""
    dates: set[date] = set()
    seen_events: set[str] = set()
    for snapshot in snapshots:
        if snapshot.event_id in seen_events:
            continue
        seen_events.add(snapshot.event_id)
        if snapshot.home_team is None or snapshot.away_team is None:
            continue
        base_us = snapshot.commence_time_us or snapshot.prediction_event_ts_us
        utc_dt = datetime.fromtimestamp(base_us / 1_000_000, tz=timezone.utc)
        local_dt = utc_dt.astimezone(_NBA_EASTERN)
        for base_date in {utc_dt.date(), local_dt.date()}:
            dates.add(base_date - timedelta(days=1))
            dates.add(base_date)
            dates.add(base_date + timedelta(days=1))
    return sorted(dates)


def _parse_scoreboard(
    payload: Mapping[str, object],
    game_date: date,
) -> list[_ScoreboardResult]:
    """Parse final game scores from an nba_api ScoreboardV2 payload."""
    result_sets = payload.get("resultSets")
    if not isinstance(result_sets, list):
        raise RuntimeError("nba_api scoreboard payload is missing resultSets")
    sets = {
        str(item.get("name")): item
        for item in result_sets
        if isinstance(item, Mapping)
    }
    game_rows = _rows_by_header(sets.get("GameHeader"))
    line_rows = _rows_by_header(sets.get("LineScore"))
    line_by_game_team = _line_scores_by_game_team(line_rows)
    results: list[_ScoreboardResult] = []
    for game in game_rows:
        if str(game.get("GAME_STATUS_ID")) != "3":
            continue
        game_id = str(game.get("GAME_ID", ""))
        home_team_id = str(game.get("HOME_TEAM_ID", ""))
        away_team_id = str(game.get("VISITOR_TEAM_ID", ""))
        home = line_by_game_team.get((game_id, home_team_id))
        away = line_by_game_team.get((game_id, away_team_id))
        if home is None or away is None:
            continue
        home_score = _score_or_none(home.get("PTS"))
        away_score = _score_or_none(away.get("PTS"))
        if home_score is None or away_score is None:
            continue
        results.append(
            _ScoreboardResult(
                source_game_id=game_id,
                game_date=game_date,
                home_team=_team_name(home),
                away_team=_team_name(away),
                final_home_score=home_score,
                final_away_score=away_score,
            )
        )
    return results


def _rows_by_header(result_set: object) -> list[dict[str, object]]:
    """Return a list of header-keyed rows from one nba_api result set."""
    if not isinstance(result_set, Mapping):
        return []
    headers = result_set.get("headers")
    rows = result_set.get("rowSet")
    if not isinstance(headers, list) or not isinstance(rows, list):
        return []
    output: list[dict[str, object]] = []
    for row in rows:
        if isinstance(row, list):
            output.append(dict(zip((str(header) for header in headers), row, strict=False)))
    return output


def _line_scores_by_game_team(
    rows: Sequence[Mapping[str, object]],
) -> dict[tuple[str, str], Mapping[str, object]]:
    """Index NBA line-score rows by game and team id."""
    indexed: dict[tuple[str, str], Mapping[str, object]] = {}
    for row in rows:
        indexed[(str(row.get("GAME_ID", "")), str(row.get("TEAM_ID", "")))] = row
    return indexed


def _team_name(row: Mapping[str, object]) -> str:
    """Return the full team name from a LineScore row."""
    city = str(row.get("TEAM_CITY_NAME", "") or "").strip()
    name = str(row.get("TEAM_NAME", "") or "").strip()
    return f"{city} {name}".strip()


def _score_or_none(value: object) -> int | None:
    """Convert an NBA score scalar into an integer final score."""
    if value is None:
        return None
    if not isinstance(value, int | float | str):
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _match_scoreboard_results(
    snapshots: Sequence[ProjectedMarketSnapshot],
    scoreboard_results: Sequence[_ScoreboardResult],
) -> _MatchedResults:
    """Match scoreboard finals to Timescale event ids by normalized teams."""
    event_identities = _event_identities(snapshots)
    results_by_event_id: dict[str, FullGameResult] = {}
    ambiguous_event_ids: set[str] = set()
    for event_id, identity in event_identities.items():
        matches = _scoreboard_matches(identity, scoreboard_results)
        if len(matches) > 1:
            ambiguous_event_ids.add(event_id)
            continue
        if not matches:
            continue
        match = matches[0]
        results_by_event_id[event_id] = FullGameResult(
            event_id=event_id,
            home_team=match.home_team,
            away_team=match.away_team,
            final_home_score=match.final_home_score,
            final_away_score=match.final_away_score,
            source="nba_api",
            source_game_id=match.source_game_id,
        )
    return _MatchedResults(results_by_event_id, ambiguous_event_ids)


@dataclass(frozen=True, slots=True)
class _EventIdentity:
    """Normalized event teams and expected NBA local game date."""

    home_team_key: str
    away_team_key: str
    game_date: date


def _event_identities(
    snapshots: Sequence[ProjectedMarketSnapshot],
) -> dict[str, _EventIdentity]:
    """Return normalized team/date identity by event id."""
    identities: dict[str, _EventIdentity] = {}
    for snapshot in snapshots:
        if snapshot.home_team is None or snapshot.away_team is None:
            continue
        identities.setdefault(
            snapshot.event_id,
            _EventIdentity(
                home_team_key=_team_key(snapshot.home_team),
                away_team_key=_team_key(snapshot.away_team),
                game_date=_snapshot_game_date(snapshot),
            ),
        )
    return identities


def _scoreboard_matches(
    identity: _EventIdentity,
    scoreboard_results: Sequence[_ScoreboardResult],
) -> list[_ScoreboardResult]:
    """Return scoreboard games matching one event identity."""
    return [
        result
        for result in scoreboard_results
        if result.game_date == identity.game_date
        and _team_key(result.home_team) == identity.home_team_key
        and _team_key(result.away_team) == identity.away_team_key
    ]


def _snapshot_game_date(snapshot: ProjectedMarketSnapshot) -> date:
    """Return the NBA local game date for one projected snapshot."""
    base_us = snapshot.commence_time_us or snapshot.prediction_event_ts_us
    return datetime.fromtimestamp(base_us / 1_000_000, tz=timezone.utc).astimezone(
        _NBA_EASTERN
    ).date()


def _team_key(name: str) -> str:
    """Normalize team names for matching across providers."""
    key = normalize_book_name(name)
    return _TEAM_ALIASES.get(key, key)
