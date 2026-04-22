"""Tool executor with validation and structured error handling.

Executes batches of function calls returned by the LLM, wrapping each
result in a ``ToolResult`` TypedDict so the model receives consistent
status/data/error payloads.

Fixes the double-wrapping bug from the old service:
  OLD: response={"result": result}   # model sees nested dict
  NEW: response=result               # flat ToolResult dict
"""

from collections.abc import Callable
from typing import Any

from google.genai import types

from services.agent.types import ToolResult
from utils.logger import get_logger

logger = get_logger("agent.tool_executor")


async def execute_tools(
    function_calls: list[Any],
    function_map: dict[str, Callable],
) -> tuple[list[types.Part], list[str]]:
    """Execute a batch of function calls and extract images.

    Returns a tuple of (response_parts, images) where response_parts
    are ``types.Part`` objects ready to send back to the model.
    """
    responses: list[types.Part] = []
    images: list[str] = []

    for call in function_calls:
        result = _execute_single_tool(
            call.name,
            dict(call.args or {}),
            function_map,
        )

        # Extract images if present in tool output
        data = result.get("data")
        if isinstance(data, dict) and "images" in data:
            images.extend(data["images"])

        # FunctionResponse expects dict[str, Any] | None
        response_dict: dict[str, Any] = {**result}
        responses.append(
            types.Part(
                function_response=types.FunctionResponse(
                    name=call.name,
                    response=response_dict,
                )
            )
        )

    return responses, images


def _execute_single_tool(
    name: str,
    args: dict,
    function_map: dict[str, Callable],
) -> ToolResult:
    """Execute a single tool with structured error handling.

    Returns a ``ToolResult`` with status, data, and error fields so
    the model always gets a consistent schema regardless of whether
    the tool succeeded or failed.
    """
    logger.info(f"Tool: {name}({list(args.keys())})")

    if name not in function_map:
        return ToolResult(
            status="not_found",
            data=None,
            error=f"Unknown tool: {name}",
        )

    try:
        result = function_map[name](**args)
        data = result if isinstance(result, dict) else {"value": result}
        return ToolResult(status="success", data=data, error=None)

    except TypeError as e:
        logger.error(f"Invalid args for {name}: {e}")
        return ToolResult(status="invalid_args", data=None, error=str(e))

    except Exception as e:
        logger.error(f"Tool failed ({name}): {e}")
        return ToolResult(status="error", data=None, error=str(e))
