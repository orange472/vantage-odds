"""Bolt PBP WebSocket client for play-by-play streaming.

Owns the full PBP lifecycle: connection, game discovery,
subscription management, parsing, and reconciliation.
The Worker receives normalized ``PlayEvent`` objects —
it never sees raw Bolt message formats.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

import httpx
import orjson
from websockets.asyncio.client import ClientConnection

from clients.bolt.base_client import BaseBoltClient
from config import (
    PBP_ACTIVE_WINDOW_AFTER_SECONDS,
    PBP_ACTIVE_WINDOW_BEFORE_SECONDS,
    PBP_EVENT_IDLE_SECONDS,
    PBP_MAX_SUBSCRIBED_GAMES,
)
from schemas.pbp import PlayEvent
from utils.logger import get_logger

from .parser import parse_pbp_message
from .types import PBPHandshakeError

logger = get_logger("BoltPBP")
EASTERN = ZoneInfo("America/New_York")
MAX_SUBSCRIPTION_ERRORS = 20


@dataclass
class BoltPBPClient(BaseBoltClient):
    """Play-by-play streaming from Bolt PBP API.

    Unlike the odds client which delivers raw dicts, this
    client parses messages internally and delivers normalized
    ``PlayEvent`` objects to the callback.
    """

    WS_URL: ClassVar[str] = "wss://spro.agency/api/playbyplay"
    QUEUE_MAX_SIZE: ClassVar[int] = 2000
    MAX_MESSAGE_SIZE: ClassVar[int] = 10 * 1024 * 1024
    # Watchdog fires if no parsed PlayEvent arrives within this many seconds
    # while we have subscribed games. Control frames (``socket_connected``,
    # ``subscription_updated``, ``new_play`` with empty ``play_info``) do NOT
    # count as progress — see ``_progress_time``.
    RECEIVE_IDLE_TIMEOUT: ClassVar[float | None] = PBP_EVENT_IDLE_SECONDS
    SEND_TIMEOUT: ClassVar[float] = 5.0

    games: list[str] = field(default_factory=list)
    _tracked: dict[str, str] = field(default_factory=dict)
    _subscribed_games: set[str] = field(default_factory=set, repr=False)
    _pending_subscriptions: set[str] = field(default_factory=set, repr=False)
    _subscription_errors: list[str] = field(default_factory=list, repr=False)
    _confirmed_streams: dict[int, int] = field(default_factory=dict, repr=False)
    _parsed_events: int = field(default=0, repr=False)
    _empty_messages: int = field(default=0, repr=False)
    _last_action: str | None = field(default=None, repr=False)
    _last_event_time: float = field(default=0.0, repr=False)
    _debug_unparsed_budget: int = field(default=20, repr=False)

    # -- Connection --

    async def connect(  # pyright: ignore[reportIncompatibleMethodOverride]
        self,
        on_message: Callable[[list[PlayEvent]], Awaitable[None]],
        on_connect: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        """Connect and stream normalized PlayEvents until stopped."""

        async def _parse_and_forward(raw: dict) -> None:
            self._last_action = str(raw.get("action", ""))
            self._handle_control_message(raw)
            events = parse_pbp_message(raw, time.time())
            if events:
                self._parsed_events += len(events)
                self._last_event_time = time.monotonic()
                logger.info(
                    "Parsed %d PBP events for %s",
                    len(events),
                    events[0].event_id,
                )
                await on_message(events)
                return
            self._note_unparsed(raw)

        await super().connect(_parse_and_forward, on_connect)

    def _progress_time(self) -> float:
        """Real play events are the only meaningful PBP progress signal.

        Bolt sends control frames (``socket_connected``,
        ``subscription_updated``, ``new_play`` with empty ``play_info``)
        indefinitely while the real event stream can silently go
        dormant. Watching ``_last_event_time`` — and only when we have
        subscribed games — is what catches the stall.

        Returns ``time.monotonic()`` when no games are subscribed so the
        watchdog doesn't fire during idle-by-design windows (startup
        before ``sync_games``, between games).
        """
        if not self._subscribed_games:
            return time.monotonic()
        return self._last_event_time

    async def _handshake(self, ws: ClientConnection) -> None:
        """Wait for ACK, subscribe to initial games.

        Session-scoped state resets here so the watchdog has a fresh
        baseline after a reconnect — otherwise a stale pre-outage
        ``_last_event_time`` would trip the watchdog instantly.
        """
        self._subscribed_games.clear()
        self._pending_subscriptions.clear()
        self._confirmed_streams.clear()
        self._last_action = None
        self._last_event_time = time.monotonic()
        try:
            ack_raw = await asyncio.wait_for(ws.recv(), timeout=self.ACK_TIMEOUT)
        except asyncio.TimeoutError as e:
            raise PBPHandshakeError("Timeout waiting for ACK") from e

        try:
            ack = orjson.loads(ack_raw)
        except orjson.JSONDecodeError as e:
            raise PBPHandshakeError(f"Invalid ACK JSON: {e}") from e

        if isinstance(ack, list):
            ack = ack[0] if ack else {}

        if ack.get("action") != "socket_connected":
            raise PBPHandshakeError(f"Unexpected ACK: {ack.get('action')}")

        games = list(self._tracked.values() or self.games)
        if games:
            await self.subscribe_games(games)

    # -- Game lifecycle --

    async def subscribe_games(self, games: list[str]) -> None:
        """Subscribe to games on live connection."""
        if not self._ws or not games:
            return
        unique_games = sorted(set(games))
        sub = {"action": "subscribe", "filters": {"games": unique_games}}
        await asyncio.wait_for(
            self._ws.send(orjson.dumps(sub).decode()),
            timeout=self.SEND_TIMEOUT,
        )
        self._pending_subscriptions.update(unique_games)
        logger.info(f"Requested subscription to {len(unique_games)} PBP games")

    async def unsubscribe_games(self, games: list[str]) -> None:
        """Unsubscribe from games."""
        if not self._ws or not games:
            return
        unique_games = sorted(set(games))
        msg = {"action": "unsubscribe", "filters": {"games": unique_games}}
        await asyncio.wait_for(
            self._ws.send(orjson.dumps(msg).decode()),
            timeout=self.SEND_TIMEOUT,
        )
        self._subscribed_games.difference_update(unique_games)
        self._pending_subscriptions.difference_update(unique_games)
        logger.info(f"Unsubscribed {len(unique_games)} PBP games")

    async def sync_games(self, sport: str = "NBA") -> None:
        """Fetch current games, subscribe new, unsubscribe ended.

        Single method for startup AND periodic reconciliation.
        """
        fresh = await self.fetch_games(sport)
        stale_ids = set(self._tracked) - set(fresh)

        stale_labels = [self._tracked.pop(uid) for uid in stale_ids]
        self._tracked = dict(fresh)

        await self.unsubscribe_games(stale_labels)

        # Retry all desired games until Bolt confirms them via control messages.
        desired_labels = set(self._tracked.values())
        missing_labels = sorted(desired_labels - self._subscribed_games)
        await self.subscribe_games(missing_labels)

    async def fetch_games(self, sport: str = "NBA") -> dict[str, str]:
        """Fetch active games from Bolt REST API.

        Returns ``{universal_id: game_label}`` dict.
        """
        url = f"https://spro.agency/api/get_games?key={self.api_key}"
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            raw_games = resp.json()

        now = _now_eastern()
        window_start = now - timedelta(seconds=PBP_ACTIVE_WINDOW_BEFORE_SECONDS)
        window_end = now + timedelta(seconds=PBP_ACTIVE_WINDOW_AFTER_SECONDS)
        candidates: list[tuple[datetime | None, str, str]] = []
        for info in raw_games.values():
            if not isinstance(info, dict):
                continue
            if info.get("sport") != sport:
                continue
            uid = info.get("universal_id", "")
            label = info.get("game", "")
            start = _parse_bolt_when(info.get("when"))
            if uid and label:
                if start is None or window_start <= start <= window_end:
                    candidates.append((start, str(uid), str(label)))

        candidates.sort(key=lambda item: (item[0] is None, item[0] or now, item[2]))
        selected = candidates[:PBP_MAX_SUBSCRIBED_GAMES]
        result = {uid: label for _start, uid, label in selected}

        logger.info(
            "Discovered %d active %s games (%d candidates)",
            len(result),
            sport,
            len(candidates),
        )
        return result

    def get_pbp_stats(self) -> dict[str, Any]:
        """Return PBP-specific connection and parser stats."""
        stats = dict(self.get_stats())
        stats.update(
            {
                "tracked_games": len(self._tracked),
                "subscribed_games": len(self._subscribed_games),
                "confirmed_subscribed_games": len(self._subscribed_games),
                "pending_subscriptions": len(self._pending_subscriptions),
                "subscription_errors": list(self._subscription_errors),
                "confirmed_streams": dict(self._confirmed_streams),
                "parsed_events": self._parsed_events,
                "empty_messages": self._empty_messages,
                "last_action": self._last_action,
                "seconds_since_event": (
                    round(time.monotonic() - self._last_event_time, 1)
                    if self._last_event_time
                    else None
                ),
                "sample_games": list(self._tracked.values())[:5],
            }
        )
        return stats

    def _handle_control_message(self, raw: dict[str, Any]) -> None:
        action = raw.get("action")
        if action == "connected":
            label = raw.get("event")
            if isinstance(label, str) and label:
                # First subscription confirmation of this session is a
                # progress event — otherwise ``_last_event_time`` is just
                # the handshake moment and the watchdog could trip on
                # games that haven't produced their first play yet.
                first_subscription = not self._subscribed_games
                self._subscribed_games.add(label)
                self._pending_subscriptions.discard(label)
                if first_subscription:
                    self._last_event_time = time.monotonic()
            stream = raw.get("stream")
            if isinstance(stream, int):
                self._confirmed_streams[stream] = (
                    self._confirmed_streams.get(stream, 0) + 1
                )
            return

        if action != "error":
            return

        message = str(raw.get("message", "unknown subscription error"))
        self._subscription_errors.append(message)
        if len(self._subscription_errors) > MAX_SUBSCRIPTION_ERRORS:
            overflow = len(self._subscription_errors) - MAX_SUBSCRIPTION_ERRORS
            del self._subscription_errors[:overflow]
        logger.warning("PBP subscription error: %s", message)

    def _note_unparsed(self, raw: dict[str, Any]) -> None:
        self._empty_messages += 1
        action = raw.get("action")
        should_log = action in {"error", "subscription_updated"} or (
            self._debug_unparsed_budget > 0
            and action not in {"ping", "pong", "socket_connected"}
        )
        if not should_log:
            return

        if self._debug_unparsed_budget > 0:
            self._debug_unparsed_budget -= 1

        logger.info(
            "Unparsed PBP message action=%s league=%s stream=%s universal_id=%s message=%s keys=%s",
            action,
            raw.get("league"),
            raw.get("stream"),
            raw.get("universal_id"),
            raw.get("message"),
            sorted(raw.keys())[:12],
        )


def _parse_bolt_when(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d, %I:%M %p").replace(tzinfo=EASTERN)
    except ValueError:
        return None


def _now_eastern() -> datetime:
    return datetime.now(EASTERN)
