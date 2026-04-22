"""Gemini FunctionDeclaration schemas for NBA tools."""

from google.genai import types

get_nba_player_stats_schema = types.FunctionDeclaration(
    name="get_nba_player_stats",
    description=("Fetches the last N game logs for a specific NBA player."),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "name": types.Schema(
                type=types.Type.STRING,
                description=("The full name of the player (e.g. 'LeBron James')."),
            ),
            "limit": types.Schema(
                type=types.Type.INTEGER,
                description="Number of games to retrieve. Default 10.",
            ),
        },
        required=["name"],
    ),
)

get_nba_player_advanced_stats_schema = types.FunctionDeclaration(
    name="get_nba_player_advanced_stats",
    description=(
        "Fetches the last N game logs with ADVANCED stats for a specific NBA player."
    ),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "name": types.Schema(
                type=types.Type.STRING,
                description="The full name of the player.",
            ),
            "limit": types.Schema(
                type=types.Type.INTEGER,
                description="Number of games to retrieve. Default 10.",
            ),
        },
        required=["name"],
    ),
)

get_nba_team_stats_schema = types.FunctionDeclaration(
    name="get_nba_team_stats",
    description=("Fetches the last N game logs for a specific NBA team."),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "name": types.Schema(
                type=types.Type.STRING,
                description=(
                    "The full name or abbreviation of the team (e.g. 'Lakers')."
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

get_nba_team_roster_schema = types.FunctionDeclaration(
    name="get_nba_team_roster",
    description=("Fetches the current active roster for a specific NBA team."),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "name": types.Schema(
                type=types.Type.STRING,
                description=("The full name or abbreviation of the team."),
            ),
        },
        required=["name"],
    ),
)

NBA_SCHEMAS = [
    get_nba_player_stats_schema,
    get_nba_player_advanced_stats_schema,
    get_nba_team_stats_schema,
    get_nba_team_roster_schema,
]
