import hashlib
import json
import os
from datetime import datetime
from typing import Any

import nfl_data_py as nfl
import pandas as pd

from .constants import (
    NFL_MATCHUP_STATS_COLS,
    NFL_PLAYER_STATS_COLS,
    NFL_TEAM_STATS_COLS,
)

# App always runs from backend/ as CWD
CACHE_DIR = os.path.join(os.getcwd(), "cache")
os.makedirs(CACHE_DIR, exist_ok=True)


class NFLTool:
    """
    Tool for fetching NFL data using nfl_data_py (nflfastR data).
    Saves data to CSV for Python analysis.
    """

    def __init__(self):
        now = datetime.now()
        self.year = now.year if now.month >= 8 else now.year - 1
        self._weekly_data = None
        self._roster_data = None

    def _save_to_csv(self, df: pd.DataFrame, prefix: str) -> str:
        """Saves DataFrame to CSV and returns info dict as JSON string. Dedups by content hash."""
        # Create deterministic hash of the content
        content_str = df.to_string()
        file_hash = hashlib.md5(content_str.encode("utf-8")).hexdigest()[:8]

        filename = f"{prefix}_{file_hash}.csv"
        filepath = os.path.join(CACHE_DIR, filename)

        # Only write if it doesn't exist
        if not os.path.exists(filepath):
            df.to_csv(filepath, index=False)

        return json.dumps(
            {
                "message": f"Data saved to {filepath}",
                "file_path": filepath,
                "row_count": len(df),
                "columns": list(df.columns),
            }
        )

    def _get_weekly_data(self):
        if self._weekly_data is None:
            try:
                print(f"Loading NFL weekly data for {self.year}...")
                self._weekly_data = nfl.import_weekly_data([self.year])
            except Exception as e:
                print(
                    f"Failed to load {self.year} data ({e}). "
                    f"Falling back to {self.year - 1}..."
                )
                self.year -= 1
                self._weekly_data = nfl.import_weekly_data([self.year])
        return self._weekly_data

    def get_nfl_player_stats(self, name: str, limit: int = 10) -> str:
        """
        Fetches the last N weekly stats for a specific NFL player.

        Args:
            name: The full name of the player.
            limit: The number of recent games/weeks to retrieve (default: 10).

        Returns:
            A JSON string containing the 'file_path' to the saved CSV data.
        """
        try:
            df = self._get_weekly_data()
            name_lower = name.lower()
            mask = df["player_display_name"].str.lower() == name_lower
            if not mask.any():
                mask = df["player_display_name"].str.lower().str.contains(name_lower)

            player_df = df[mask]
            if player_df.empty:
                return json.dumps({"error": f"Player '{name}' not found."})

            player_df = player_df.sort_values(by="week", ascending=False).head(limit)
            out_df = player_df[NFL_PLAYER_STATS_COLS].copy().fillna(0)
            return self._save_to_csv(out_df, "nfl_player_stats")
        except Exception as e:
            return json.dumps({"error": f"Failed: {str(e)}"})

    def get_nfl_team_stats(self, name: str, limit: int = 10) -> str:
        """
        Fetches the last N games for a specific NFL team.

        Args:
            name: The full name or abbreviation of the team
                  (e.g. "Chiefs", "KC").
            limit: The number of recent games to retrieve (default: 10).

        Returns:
            A JSON string containing the 'file_path' to the saved CSV data.
        """
        try:
            try:
                games = nfl.import_schedules([self.year])
            except Exception as e:
                print(f"Warning: Failed to load schedule for {self.year}: {e}")
                games = nfl.import_schedules([self.year - 1])

            teams_desc = nfl.import_team_desc()
            check = teams_desc[teams_desc["team_name"].str.lower() == name.lower()]
            if check.empty:
                check = teams_desc[
                    teams_desc["team_name"].str.lower().str.contains(name.lower())
                ]

            team_abbr = check.iloc[0]["team_abbr"] if not check.empty else name.upper()

            t_mask = (games["home_team"] == team_abbr) | (
                games["away_team"] == team_abbr
            )
            team_games = (
                games[t_mask].sort_values(by="week", ascending=False).head(limit)
            )

            if team_games.empty:
                return json.dumps({"error": "Team not found."})

            team_games = team_games[NFL_TEAM_STATS_COLS].fillna(0)

            # Filter out unplayed games (score is 0-0)
            # Assuming a game with 0 total points hasn't happened yet
            # or isn't final enough for stats
            team_games = team_games[
                (team_games["home_score"] + team_games["away_score"]) > 0
            ]

            return self._save_to_csv(team_games, "nfl_team_stats")
        except Exception as e:
            return json.dumps({"error": f"Failed: {str(e)}"})

    def get_nfl_matchup_stats(self, name: str, opponent_abbr: str) -> str:
        """
        Fetches historical stats for a player AGAINST a specific opponent team.

        Args:
            name: The full name of the player.
            opponent_abbr: The 2-3 letter abbreviation of the opponent team
                           (e.g., "MIA", "BUF").

        Returns:
            A JSON string containing the 'file_path' to the saved CSV data.
        """
        try:
            self._get_weekly_data()
            years = [self.year - 1, self.year]
            try:
                df = nfl.import_weekly_data(years)
            except Exception as e:
                print(f"Warning: Failed to load weekly data for {years}: {e}")
                df = self._weekly_data

            if df is None:
                return json.dumps({"error": "No weekly data available."})

            mask_p = df["player_display_name"].str.lower().str.contains(name.lower())
            mask_o = df["opponent_team"] == opponent_abbr.upper()

            res = df[mask_p & mask_o]
            if res.empty:
                return json.dumps(
                    {"message": "No matchup data found", "file_path": None}
                )

            res = res[NFL_MATCHUP_STATS_COLS].fillna(0)
            return self._save_to_csv(res, "nfl_matchup")
        except Exception as e:
            return json.dumps({"error": f"Failed: {str(e)}"})

    def search_entity(
        self, query: str, entity_type: str = "player"
    ) -> list[dict[str, Any]]:
        return []

    def get_tool_map(self) -> dict[str, Any]:
        return {
            "get_nfl_player_stats": self.get_nfl_player_stats,
            "get_nfl_team_stats": self.get_nfl_team_stats,
            "get_nfl_matchup_stats": self.get_nfl_matchup_stats,
        }

    # Aliases
    def get_player_stats(self, *args, **kwargs):
        return self.get_nfl_player_stats(*args, **kwargs)

    def get_team_stats(self, *args, **kwargs):
        return self.get_nfl_team_stats(*args, **kwargs)
