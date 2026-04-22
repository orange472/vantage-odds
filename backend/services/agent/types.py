"""Type definitions and constants for the Agent service.

Defines TypedDicts for structured data flow, constants for execution
limits, and the AgentServiceProtocol for dependency injection.
"""

from typing import Final, Literal, Protocol, TypedDict, runtime_checkable

from sqlalchemy.ext.asyncio import AsyncSession

# ── Constants ────────────────────────────────────────────
MAX_AGENT_TURNS: Final[int] = 8
EXECUTION_TIMEOUT: Final[float] = 60.0
DEFAULT_TEMPERATURE: Final[float] = 0.3
TOOL_FAILURE_THRESHOLD: Final[float] = 0.2  # Circuit breaker at 20%


# ── Execution Types ──────────────────────────────────────
class ToolResult(TypedDict):
    """Structured result from a single tool invocation."""

    status: Literal["success", "error", "not_found", "invalid_args", "timeout"]
    data: dict | None
    error: str | None


class ExecutionResult(TypedDict):
    """Result from the full ReAct execution loop."""

    text: str
    images: list[str]
    tool_calls: int
    turns_used: int
    error: str | None


# ── Response Types ───────────────────────────────────────
class AgentResponse(TypedDict):
    """Final response returned by AgentService.chat()."""

    analysis: str | None
    charts: list[str]
    user_message_id: str
    agent_message_id: str | None
    persistence_error: bool
    error: str | None
    error_code: str | None  # "timeout", "rate_limit", "tool_failure"


# ── Service Protocol ─────────────────────────────────────
@runtime_checkable
class AgentServiceProtocol(Protocol):
    """Protocol for agent service implementations."""

    async def chat(
        self,
        message: str,
        bet_id: str,
        user_id: str,
        db: AsyncSession,
        user_message_id: str | None = None,
        history: list[dict] | None = None,
        context: dict | None = None,
    ) -> AgentResponse: ...
