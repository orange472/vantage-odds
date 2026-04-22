"""ReAct execution loop with timeout protection.

Implements the multi-turn Reasoning + Acting pattern:
  Thought (LLM) -> Action (Tool) -> Observation (Result) -> Loop
Terminates when: no more tool calls, max_turns, or timeout.
"""

import asyncio
from collections.abc import Callable
from typing import Any, cast

from google import genai
from google.genai import types

from services.agent.types import (
    DEFAULT_TEMPERATURE,
    EXECUTION_TIMEOUT,
    MAX_AGENT_TURNS,
    ExecutionResult,
)
from utils.logger import get_logger

from .tool_executor import execute_tools

logger = get_logger("agent.loop")


async def run_react_loop(
    client: genai.Client,
    model: str,
    system_prompt: str,
    user_message: str,
    history: list[types.Content | types.ContentDict] | None,
    tools: types.Tool,
    function_map: dict[str, Callable],
    max_turns: int = MAX_AGENT_TURNS,
    timeout: float = EXECUTION_TIMEOUT,
) -> ExecutionResult:
    """Run the ReAct execution loop with timeout protection.

    Wraps ``_execute_loop`` in ``asyncio.wait_for`` so the entire
    agent interaction is bounded by *timeout* seconds.
    """
    try:
        return await asyncio.wait_for(
            _execute_loop(
                client,
                model,
                system_prompt,
                user_message,
                history,
                tools,
                function_map,
                max_turns,
            ),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        logger.error(f"Execution timeout after {timeout}s")
        return ExecutionResult(
            text="Request timed out. Try a simpler question.",
            images=[],
            tool_calls=0,
            turns_used=0,
            error="timeout",
        )


async def _execute_loop(
    client: genai.Client,
    model: str,
    system_prompt: str,
    user_message: str,
    history: list[types.Content | types.ContentDict] | None,
    tools: types.Tool,
    function_map: dict[str, Callable],
    max_turns: int,
) -> ExecutionResult:
    """Core multi-turn ReAct loop.

    Creates a chat session, sends the initial message, then iterates:
    extract function calls -> execute tools -> feed results back to
    the model, until the model stops requesting tools or we hit
    *max_turns*.
    """
    chat = client.chats.create(
        model=model,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=[tools],
            temperature=DEFAULT_TEMPERATURE,
            automatic_function_calling=(
                types.AutomaticFunctionCallingConfig(disable=True)
            ),
        ),
        history=history,
    )

    response = chat.send_message(user_message)
    tool_call_count = 0
    images: list[str] = []
    turn = 0

    for turn in range(max_turns):
        # Guard: valid response structure
        if not _has_valid_response(response):
            logger.warning(f"Invalid response at turn {turn}")
            break

        # Extract function calls from the candidate
        candidates = response.candidates
        if not candidates:
            break
        function_calls = _extract_function_calls(candidates[0])
        if not function_calls:
            break  # Model is done reasoning

        # Execute tools and collect results
        tool_results, turn_images = await execute_tools(function_calls, function_map)
        tool_call_count += len(function_calls)
        images.extend(turn_images)

        # Feed results back to the model for the next turn
        response = chat.send_message(cast(list[types.PartUnionDict], tool_results))

    # Log if max turns reached
    if turn >= max_turns - 1:
        logger.warning(f"Reached max_turns ({max_turns})")

    # Extract final text safely
    text = _safe_extract_text(response)

    return ExecutionResult(
        text=(text or "I processed your request but couldn't generate a summary."),
        images=images,
        tool_calls=tool_call_count,
        turns_used=turn + 1,
        error=None,
    )


# ── Helpers ──────────────────────────────────────────────


def _has_valid_response(response: Any) -> bool:
    """Check that the response has a usable candidates array."""
    if not response:
        return False
    if not getattr(response, "candidates", None):
        return False
    candidate = response.candidates[0]
    if not getattr(candidate, "content", None):
        return False
    if not getattr(candidate.content, "parts", None):
        return False
    return True


def _extract_function_calls(candidate: Any) -> list[Any]:
    """Pull function_call parts from a single candidate."""
    return [
        part.function_call for part in candidate.content.parts if part.function_call
    ]


def _safe_extract_text(response: Any) -> str | None:
    """Extract text from response without raising on empty candidates."""
    try:
        return response.text
    except (ValueError, AttributeError):
        return None
