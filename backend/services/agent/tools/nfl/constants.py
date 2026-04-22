"""Column definitions for NFL data extraction."""

NFL_PLAYER_STATS_COLS = [
    "week",
    "opponent_team",
    "fantasy_points",
    "fantasy_points_ppr",
    "completions",
    "attempts",
    "passing_yards",
    "passing_tds",
    "interceptions",
    "carries",
    "rushing_yards",
    "rushing_tds",
    "receptions",
    "targets",
    "receiving_yards",
    "receiving_tds",
    "sacks",
]

NFL_TEAM_STATS_COLS = [
    "week",
    "game_type",
    "home_team",
    "away_team",
    "home_score",
    "away_score",
    "result",
    "total",
    "div_game",
    "roof",
    "surface",
    "temp",
    "wind",
]

NFL_MATCHUP_STATS_COLS = [
    "season",
    "week",
    "fantasy_points",
    "passing_yards",
    "rushing_yards",
    "receiving_yards",
]
