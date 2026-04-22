import hashlib
import json
import os
from typing import Any

import pandas as pd
from nba_api.stats.endpoints import (
    commonteamroster,
    playergamelog,
    teamgamelog,
)
from nba_api.stats.static import players, teams
from pydantic import BaseModel, Field

from .constants import (
    NBA_ADVANCED_STATS_COLS,
    NBA_PLAYER_STATS_COLS,
    NBA_ROSTER_COLS,
    NBA_TEAM_STATS_COLS,
)

# App always runs from backend/ as CWD
CACHE_DIR = os.path.join(os.getcwd(), "cache")
os.makedirs(CACHE_DIR, exist_ok=True)

# --- Pydantic Models for Tool Inputs ---


class PlayerStatsInput(BaseModel):
    name: str = Field(
        ...,
        description="The full name of the NBA player (e.g. 'LeBron James').",
    )
    limit: int = Field(10, description="Number of recent games to retrieve.")


class TeamStatsInput(BaseModel):
    name: str = Field(
        ...,
        description="The full name or abbreviation of the NBA team (e.g. 'Lakers').",
    )
    limit: int = Field(10, description="Number of recent games to retrieve.")


class RosterInput(BaseModel):
    name: str = Field(..., description="The full name or abbreviation of the NBA team.")


class NBATool:
    """
    Tool for fetching NBA data.
    Saves data to CSV for Python analysis to prevent context overflow.
    """

    def _save_to_csv(self, df: pd.DataFrame, prefix: str) -> str:
        """Saves DataFrame to CSV and returns info dict as JSON string.
        Dedups by content hash."""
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

    def _find_player_id(self, name: str) -> int | None:
        nba_players = players.get_players()
        name_lower = name.lower()
        for p in nba_players:
            if p["full_name"].lower() == name_lower:
                return p["id"]
        for p in nba_players:
            if name_lower in p["full_name"].lower():
                return p["id"]
        return None

    def _find_team_id(self, name: str) -> int | None:
        nba_teams = teams.get_teams()
        name_lower = name.lower()
        for t in nba_teams:
            if (
                t["full_name"].lower() == name_lower
                or t["abbreviation"].lower() == name_lower
            ):
                return t["id"]
        for t in nba_teams:
            if name_lower in t["full_name"].lower():
                return t["id"]
        return None

    def get_nba_player_stats(self, name: str, limit: int = 10) -> str:
        """
        Fetches the last N game logs for a specific NBA player.

        Args:
            name: The full name of the player (e.g., "LeBron James").
            limit: The number of recent games to retrieve (default: 10).

        Returns:
            A JSON string containing the 'file_path' to the saved CSV data.
        """
        player_id = self._find_player_id(name)
        if not player_id:
            return json.dumps({"error": f"Player '{name}' not found."})

        try:
            kwargs = {"player_id": player_id}
            gamelog = playergamelog.PlayerGameLog(**kwargs)
            df = gamelog.get_data_frames()[0]

            opts = [c for c in NBA_PLAYER_STATS_COLS if c in df.columns]
            df = df[opts].head(limit).fillna(0)
            return self._save_to_csv(df, "nba_player_stats")
        except Exception as e:
            return json.dumps({"error": f"Failed: {str(e)}"})

    def get_nba_player_advanced_stats(self, name: str, limit: int = 10) -> str:
        """
        Fetches the last N game logs with ADVANCED stats for a specific
        NBA player.

        Args:
            name: The full name of the player.
            limit: The number of recent games to retrieve (default: 10).

        Returns:
            A JSON string containing the 'file_path' to the saved CSV data.
        """
        player_id = self._find_player_id(name)
        if not player_id:
            return json.dumps({"error": f"Player '{name}' not found."})

        try:
            gamelog = playergamelog.PlayerGameLog(
                player_id=player_id,
                measure_type_player_game_log="Advanced",  # type: ignore[call-arg]  # ty: ignore[unknown-argument]
            )
            df = gamelog.get_data_frames()[0]

            opts = [c for c in NBA_ADVANCED_STATS_COLS if c in df.columns]
            df = df[opts].head(limit).fillna(0)
            return self._save_to_csv(df, "nba_player_adv")
        except Exception as e:
            return json.dumps({"error": f"Failed: {str(e)}"})

    def get_nba_team_stats(self, name: str, limit: int = 10) -> str:
        """
        Fetches the last N game logs for a specific NBA team.

        Args:
            name: The full name or abbreviation of the team
                  (e.g., "Lakers", "LAL").
            limit: The number of recent games to retrieve (default: 10).

        Returns:
            A JSON string containing the 'file_path' to the saved CSV data.
        """
        team_id = self._find_team_id(name)
        if not team_id:
            return json.dumps({"error": f"Team '{name}' not found."})

        try:
            gamelog = teamgamelog.TeamGameLog(team_id=team_id)
            df = gamelog.get_data_frames()[0]
            opts = [c for c in NBA_TEAM_STATS_COLS if c in df.columns]
            df = df[opts].head(limit).fillna(0)
            return self._save_to_csv(df, "nba_team_stats")
        except Exception as e:
            return json.dumps({"error": f"Failed: {str(e)}"})

    def get_nba_team_roster(self, name: str) -> str:
        """
        Fetches the current active roster for a specific NBA team.

        Args:
             name: The full name or abbreviation of the team.

        Returns:
            A JSON string containing the 'file_path' to the saved CSV data.
        """
        team_id = self._find_team_id(name)
        if not team_id:
            return json.dumps({"error": f"Team '{name}' not found."})

        try:
            roster = commonteamroster.CommonTeamRoster(team_id=team_id)
            df = roster.get_data_frames()[0]
            opts = [c for c in NBA_ROSTER_COLS if c in df.columns]
            df = df[opts].fillna("")
            return self._save_to_csv(df, "nba_roster")
        except Exception as e:
            return json.dumps({"error": f"Failed: {str(e)}"})

    def get_tool_map(self) -> dict[str, Any]:
        return {
            "get_nba_player_stats": self.get_nba_player_stats,
            "get_nba_player_advanced_stats": self.get_nba_player_advanced_stats,
            "get_nba_team_stats": self.get_nba_team_stats,
            "get_nba_team_roster": self.get_nba_team_roster,
        }

    # Aliases
    def get_player_stats(self, *args, **kwargs):
        return self.get_nba_player_stats(*args, **kwargs)

    def get_team_stats(self, *args, **kwargs):
        return self.get_nba_team_stats(*args, **kwargs)

    def search_entity(
        self, query: str, entity_type: str = "player"
    ) -> list[dict[str, Any]]:
        if entity_type == "player":
            pid = self._find_player_id(query)
            return [{"id": pid, "name": query}] if pid else []
        elif entity_type == "team":
            tid = self._find_team_id(query)
            return [{"id": tid, "name": query}] if tid else []
        return []
