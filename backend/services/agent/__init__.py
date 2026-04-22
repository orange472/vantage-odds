"""Agent service package — modular ReAct agent architecture.

Usage::

    from services.agent import AgentService

    service = AgentService()
    response = await service.chat(message, bet_id, user_id, db)
"""

from .agent_service import AgentService
from .types import AgentResponse, AgentServiceProtocol

__all__ = [
    "AgentService",
    "AgentResponse",
    "AgentServiceProtocol",
]
