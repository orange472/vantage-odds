"""NFL toolkit — tool, schemas, and prompt packaged together."""

from collections.abc import Callable
from dataclasses import dataclass

from google.genai import types

from ..common import BASE_SYSTEM_PROMPT
from .schemas import NFL_SCHEMAS
from .tool import NFLTool

# NFL uses the base prompt for now — can be specialized later
NFL_SYSTEM_PROMPT = BASE_SYSTEM_PROMPT


@dataclass(frozen=True)
class NFLToolkit:
    schemas: list[types.FunctionDeclaration]
    tool_map: dict[str, Callable]
    system_prompt: str


def get_nfl_toolkit() -> NFLToolkit:
    """Build the NFL toolkit (lazy — creates NFLTool on demand)."""
    tool = NFLTool()
    return NFLToolkit(
        schemas=NFL_SCHEMAS,
        tool_map=tool.get_tool_map(),
        system_prompt=NFL_SYSTEM_PROMPT,
    )


__all__ = ["NFLTool", "get_nfl_toolkit", "NFLToolkit"]
