"""Response parser — extract text and chart images from Gemini output.

Provides helpers to pull structured data out of the chat session
history after the ReAct loop completes.
"""

from typing import Any

from utils.logger import get_logger

logger = get_logger("agent.response_parser")


def parse_response(text: str | None) -> str:
    """Normalize raw LLM text into a clean response string.

    Strips trailing newlines and provides a fallback when the model
    returns nothing.
    """
    if not text:
        return "I processed your request but couldn't generate a summary."
    return text.rstrip("\n")


def extract_charts(chat_session: Any) -> list[str]:
    """Extract base64 chart images from the chat session history.

    The ``execute_code`` tool embeds matplotlib images in the
    ``function_response.response`` dict under the ``"images"`` key.
    This walks the session history to collect them.
    """
    images: list[str] = []
    try:
        history = getattr(chat_session, "_history", [])
        for content in history:
            for part in content.parts:
                if not part.function_response:
                    continue
                resp = part.function_response.response
                if isinstance(resp, dict) and "images" in resp:
                    images.extend(resp["images"])
    except Exception as e:
        logger.error(f"Failed to extract charts: {e}")
    return images
