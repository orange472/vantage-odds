import asyncio

import pandas as pd
import pytest

# --- Helpers ---


def make_game_df(n_games: int, **overrides) -> pd.DataFrame:
    """Build a synthetic per-game DataFrame for testing.

    Override any column by passing it as a keyword argument:
        make_game_df(12, home_pts=[110]*12, season="2022-23")
    """
    defaults = {
        "dates": [f"2024-01-{i + 1:02d}" for i in range(n_games)],
        "home_teams": ["BOS"] * n_games,
        "away_teams": ["LAL"] * n_games,
        "home_pace": [100.0] * n_games,
        "away_pace": [100.0] * n_games,
        "home_off": [110.0] * n_games,
        "home_def": [105.0] * n_games,
        "away_off": [108.0] * n_games,
        "away_def": [107.0] * n_games,
        "home_pts": [110] * n_games,
        "away_pts": [105] * n_games,
        "seasons": ["2023-24"] * n_games,
    }
    defaults.update(overrides)
    d = defaults

    df = pd.DataFrame(
        {
            "GAME_DATE": d["dates"],
            "GAME_ID": [f"002230{i:04d}" for i in range(n_games)],
            "home_team": d["home_teams"],
            "away_team": d["away_teams"],
            "home_PACE": d["home_pace"],
            "away_PACE": d["away_pace"],
            "home_OFF_RATING": d["home_off"],
            "home_DEF_RATING": d["home_def"],
            "away_OFF_RATING": d["away_off"],
            "away_DEF_RATING": d["away_def"],
            "home_PTS": d["home_pts"],
            "away_PTS": d["away_pts"],
            "season": d["seasons"],
        }
    )
    df["actual_total"] = df["home_PTS"] + df["away_PTS"]
    return df


# --- Fixtures ---


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for each test case."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def mock_odds_response():
    """Returns sample Odds API response."""
    return [
        {
            "id": "e123",
            "sport_key": "basketball_nba",
            "sport_title": "NBA",
            "commence_time": "2024-01-01T00:00:00Z",
            "home_team": "Cleveland Cavaliers",
            "away_team": "Philadelphia 76ers",
            "bookmakers": [
                {
                    "key": "draftkings",
                    "title": "DraftKings",
                    "markets": [
                        {
                            "key": "h2h",
                            "outcomes": [
                                {"name": "Cleveland Cavaliers", "price": 1.91},
                                {"name": "Philadelphia 76ers", "price": 1.91},
                            ],
                        }
                    ],
                }
            ],
        }
    ]


@pytest.fixture
def mock_player_prop_response():
    """Returns sample Odds API response with props."""
    return [
        {
            "id": "e456",
            "sport_key": "basketball_nba",
            "sport_title": "NBA",
            "commence_time": "2024-01-01T00:00:00Z",
            "home_team": "Lakers",
            "away_team": "Celtics",
            "bookmakers": [
                {
                    "key": "draftkings",
                    "title": "DraftKings",
                    "markets": [
                        {
                            "key": "player_points",
                            "outcomes": [
                                {
                                    "name": "Over",
                                    "point": 25.5,
                                    "price": 1.91,
                                    "description": "LeBron James",
                                },
                                {
                                    "name": "Under",
                                    "point": 25.5,
                                    "price": 1.91,
                                    "description": "LeBron James",
                                },
                            ],
                        }
                    ],
                }
            ],
        }
    ]
