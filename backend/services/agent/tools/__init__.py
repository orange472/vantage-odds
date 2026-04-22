"""Agent tools — registry-based tool config factory.

Each sport directory (nba/, nfl/) exports a toolkit factory that
returns schemas, a function map, and a system prompt. This module
registers them and provides ``get_tool_config()`` to the agent service.

To add a new sport: create a directory, implement the toolkit factory,
and add one line to REGISTRY below.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from google.genai import types

from generated.market_enums import SportKey
from utils.sports_mapping import resolve_sport_key

from .common import BASE_SYSTEM_PROMPT, COMMON_SCHEMAS, PythonAnalysisTool
from .nba import NBATool, get_nba_toolkit

# Lazy NFL toolkit — only built when first requested
_nfl_toolkit = None


def _lazy_nfl():
    global _nfl_toolkit
    if _nfl_toolkit is None:
        from .nfl import get_nfl_toolkit

        _nfl_toolkit = get_nfl_toolkit()
    return _nfl_toolkit


def get_tool_config(
    sport: str,
    nba_tool: NBATool,
    python_tool: PythonAnalysisTool,
) -> tuple[types.Tool, dict[str, Callable], str]:
    """Build Gemini Tool, function map, and system prompt for a sport.

    Returns:
        (types.Tool, function_map, system_prompt)
    """
    normalized = resolve_sport_key(sport)

    # Common tools always included
    schemas: list[Any] = list(COMMON_SCHEMAS)
    func_map: dict[str, Callable] = {
        "execute_code": python_tool.execute_code,
    }

    # Sport-specific toolkit
    if normalized == SportKey.NBA:
        tk = get_nba_toolkit(nba_tool)
        schemas.extend(tk.schemas)
        func_map.update(tk.tool_map)
        prompt = tk.system_prompt
    elif normalized == SportKey.NFL:
        tk = _lazy_nfl()
        schemas.extend(tk.schemas)
        func_map.update(tk.tool_map)
        prompt = tk.system_prompt
    else:
        # Unknown sport: include all tools, use base prompt
        nba_tk = get_nba_toolkit(nba_tool)
        nfl_tk = _lazy_nfl()
        schemas.extend(nba_tk.schemas)
        schemas.extend(nfl_tk.schemas)
        func_map.update(nba_tk.tool_map)
        func_map.update(nfl_tk.tool_map)
        prompt = BASE_SYSTEM_PROMPT

    return types.Tool(function_declarations=schemas), func_map, prompt


__all__ = [
    "get_tool_config",
    "NBATool",
    "PythonAnalysisTool",
]
