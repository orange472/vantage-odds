"""Gemini FunctionDeclaration schemas for NFL tools."""

from google.genai import types

get_nfl_player_stats_schema = types.FunctionDeclaration(
    name="get_nfl_player_stats",
    description=("Fetches the last N weekly stats for a specific NFL player."),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "name": types.Schema(
                type=types.Type.STRING,
                description="The full name of the player.",
            ),
            "limit": types.Schema(
                type=types.Type.INTEGER,
                description=("Number of games/weeks to retrieve. Default 10."),
            ),
        },
        required=["name"],
    ),
)

get_nfl_team_stats_schema = types.FunctionDeclaration(
    name="get_nfl_team_stats",
    description=("Fetches the last N games for a specific NFL team."),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "name": types.Schema(
                type=types.Type.STRING,
                description=(
                    "The full name or abbreviation of the team (e.g. 'Chiefs')."
                ),
            ),
            "limit": types.Schema(
                type=types.Type.INTEGER,
                description="Number of games to retrieve. Default 10.",
            ),
        },
        required=["name"],
    ),
)

get_nfl_matchup_stats_schema = types.FunctionDeclaration(
    name="get_nfl_matchup_stats",
    description=(
        "Fetches historical stats for a player AGAINST a specific opponent team."
    ),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "name": types.Schema(
                type=types.Type.STRING,
                description="The full name of the player.",
            ),
            "opponent_abbr": types.Schema(
                type=types.Type.STRING,
                description=(
                    "The 2-3 letter abbreviation of the opponent team (e.g., 'MIA')."
                ),
            ),
        },
        required=["name", "opponent_abbr"],
    ),
)

NFL_SCHEMAS = [
    get_nfl_player_stats_schema,
    get_nfl_team_stats_schema,
    get_nfl_matchup_stats_schema,
]
