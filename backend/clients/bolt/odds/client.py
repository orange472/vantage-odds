"""Bolt Odds WebSocket client for real-time odds streaming."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import ClassVar

import orjson
from websockets.asyncio.client import ClientConnection

from clients.bolt.base_client import BaseBoltClient
from utils.logger import get_logger

from .types import HandshakeError

logger = get_logger("BoltOdds")


@dataclass
class BoltOddsClient(BaseBoltClient):
    """Real-time odds streaming from Bolt Odds API."""

    WS_URL: ClassVar[str] = "wss://spro.agency/api"
    QUEUE_MAX_SIZE: ClassVar[int] = 5000
    MAX_MESSAGE_SIZE: ClassVar[int] = 50 * 1024 * 1024

    sports: list[str] = field(default_factory=lambda: ["NBA"])

    def _progress_time(self) -> float:
        """Every odds frame is a business event; raw receive time is fine.

        Note: this override satisfies the ``BaseBoltClient`` abstract
        method but is currently unused — ``RECEIVE_IDLE_TIMEOUT`` on this
        class is ``None`` (inherited default), so the idle watchdog is
        not launched. Odds connection health relies on tenacity retry +
        WebSocket ping/pong. PBP is the only consumer of the watchdog
        because it has the control-frame-chatter problem.
        """
        return self._last_receive_time

    async def _handshake(self, ws: ClientConnection) -> None:
        """Wait for ACK, subscribe to sports."""
        try:
            ack_raw = await asyncio.wait_for(ws.recv(), timeout=self.ACK_TIMEOUT)
        except asyncio.TimeoutError as e:
            raise HandshakeError("Timeout waiting for ACK") from e

        try:
            ack = orjson.loads(ack_raw)
        except orjson.JSONDecodeError as e:
            raise HandshakeError(f"Invalid ACK JSON: {e}") from e

        if isinstance(ack, list):
            ack = ack[0] if ack else {}

        if ack.get("action") != "socket_connected":
            raise HandshakeError(f"Unexpected ACK: {ack.get('action')}")

        sub = {
            "action": "subscribe",
            "filters": {"sports": self.sports},
        }
        await ws.send(orjson.dumps(sub).decode())
