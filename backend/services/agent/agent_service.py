"""AgentService — orchestrator for the ReAct agent loop.

Coordinates tool configuration, prompt selection, execution, and
persistence. This replaces the monolithic ``services/agent_service.py``
with a modular architecture.
"""

import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from google import genai
from google.genai import types
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import ChatMessage
from infra.telemetry import TelemetryService
from utils.logger import get_logger

from .execution import run_react_loop
from .execution.response_parser import parse_response
from .tools import NBATool, PythonAnalysisTool, get_tool_config
from .types import AgentResponse

logger = get_logger("AgentService")


class AgentService:
    """Orchestrates the AI agent chat lifecycle.

    Responsibilities:
    1. Build tool config for the detected sport
    2. Select the appropriate system prompt
    3. Run the ReAct execution loop
    4. Persist the interaction to the database
    5. Return a structured ``AgentResponse``
    """

    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            logger.warning("GEMINI_API_KEY not found.")
            self.client: genai.Client | None = None
        else:
            self.client = genai.Client(api_key=self.api_key)

        self.nba_tool = NBATool()
        self.python_tool = PythonAnalysisTool()
        self.model = "gemini-2.0-flash"

    async def chat(
        self,
        message: str,
        bet_id: str,
        user_id: str,
        db: AsyncSession,
        user_message_id: str | None = None,
        history: list[dict[str, Any]] | None = None,
        context: dict[str, Any] | None = None,
    ) -> AgentResponse:
        """Run the full agent chat lifecycle.

        1. Validate prerequisites
        2. Execute the ReAct loop
        3. Persist user + agent messages
        4. Return structured response
        """
        if not self.client:
            return AgentResponse(
                analysis=None,
                charts=[],
                user_message_id=user_message_id or str(uuid.uuid4()),
                agent_message_id=None,
                persistence_error=False,
                error="API Key missing",
                error_code="config_error",
            )

        ctx = context or {}
        user_msg_id = user_message_id or str(uuid.uuid4())

        # 1. Execute agent logic
        text_result, images, agent_error, error_code = await self._execute_agent_logic(
            message, history, ctx
        )

        if agent_error:
            return AgentResponse(
                analysis=None,
                charts=[],
                user_message_id=user_msg_id,
                agent_message_id=None,
                persistence_error=False,
                error=agent_error,
                error_code=error_code,
            )

        # 2. Persist interaction
        agent_msg_id = str(uuid.uuid4())
        persistence_error = await self._persist_interaction(
            db,
            user_id,
            bet_id,
            user_msg_id,
            message,
            agent_msg_id,
            text_result,
        )

        return AgentResponse(
            analysis=text_result,
            charts=images,
            user_message_id=user_msg_id,
            agent_message_id=agent_msg_id,
            persistence_error=persistence_error,
            error=None,
            error_code=None,
        )

    async def _execute_agent_logic(
        self,
        message: str,
        history: list[dict] | None,
        context: dict,
    ) -> tuple[str, list[str], str | None, str | None]:
        """Execute the core agent reasoning loop.

        Returns (text, images, error_message, error_code).
        """
        start_time = time.time()
        try:
            sport = context.get("sport", "NBA")
            tool_obj, function_map, system_prompt = get_tool_config(
                sport, self.nba_tool, self.python_tool
            )
            chat_history: list[types.Content | types.ContentDict] = []
            if history:
                chat_history.extend(self._format_chat_history(history))
            user_msg = self._prepend_context(message, context)

            assert self.client is not None  # guarded by chat()
            result = await run_react_loop(
                client=self.client,
                model=self.model,
                system_prompt=system_prompt,
                user_message=user_msg,
                history=chat_history,
                tools=tool_obj,
                function_map=function_map,
            )

            # Check for loop-level errors (e.g. timeout)
            if result["error"]:
                return "", [], result["text"], result["error"]

            text = parse_response(result["text"])

            # Telemetry: success
            await TelemetryService.record_span(
                component="agent",
                operation="gemini_chat",
                status="ok",
                duration_ms=(time.time() - start_time) * 1000,
                metrics={
                    "response_length": float(len(text)),
                    "tool_calls": float(result["tool_calls"]),
                    "turns_used": float(result["turns_used"]),
                },
                tags={"sport": sport},
            )

            return text, result["images"], None, None

        except Exception as e:
            err_msg = str(e)
            status = "rate_limited" if "429" in err_msg else "error"

            # Telemetry: error
            await TelemetryService.record_span(
                component="agent",
                operation="gemini_chat",
                status=status,
                duration_ms=(time.time() - start_time) * 1000,
                error=e,
                tags={
                    "sport": context.get("sport", "unknown"),
                },
            )
            logger.error(f"Agent chat failed: {e}")

            if status == "rate_limited":
                return (
                    "",
                    [],
                    "Daily limit reached. Please try again later.",
                    "rate_limit",
                )
            return (
                "",
                [],
                "I encountered an error processing your request.",
                "internal_error",
            )

    async def _persist_interaction(
        self,
        db: AsyncSession,
        user_id: str,
        bet_id: str,
        user_msg_id: str,
        user_content: str,
        agent_msg_id: str,
        agent_content: str,
    ) -> bool:
        """Atomically persist user and agent messages.

        Returns True if persistence failed (non-fatal).
        """
        try:
            user_msg = ChatMessage(
                id=user_msg_id,
                bet_id=bet_id,
                user_id=user_id,
                role="user",
                content=user_content,
                is_error=False,
                created_at=datetime.now(timezone.utc),
            )
            agent_msg = ChatMessage(
                id=agent_msg_id,
                bet_id=bet_id,
                user_id=user_id,
                role="model",
                content=agent_content,
                is_error=False,
                created_at=datetime.now(timezone.utc),
            )
            await db.merge(user_msg)
            db.add(agent_msg)
            await db.commit()
            return False
        except Exception as e:
            logger.error(f"Persistence failed: {e}")
            await db.rollback()
            return True

    def _format_chat_history(
        self, history: list[dict[str, Any]]
    ) -> list[types.Content]:
        """Convert frontend history dicts to Gemini Content objects."""
        return [
            types.Content(
                role=("user" if msg.get("role") == "user" else "model"),
                parts=[types.Part(text=p) for p in msg.get("parts", [])],
            )
            for msg in history
        ]

    def _prepend_context(self, message: str, context: dict[str, Any]) -> str:
        """Prepend betting context to the user's message."""
        if not context:
            return message

        context_str = (
            f"\n[BACKGROUND (Context only)]\n"
            f"Event: {context.get('event_title', 'N/A')}\n"
            f"Market: {context.get('market_key', 'N/A')} "
            f"{context.get('selection', 'N/A')}\n"
            f"Best Odds: {context.get('best_odds', 'N/A')} "
            f"(Book: {context.get('best_book', 'N/A')})\n"
            f"Fair Odds: {context.get('fair_odds', 'N/A')}\n"
            f"[/BACKGROUND]\n"
        )
        return f"{context_str}\n{message}"
