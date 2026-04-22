"""Shared WebSocket client machinery for Bolt APIs.

Both BoltOddsClient and BoltPBPClient subclass this base.
The only variation is ``_handshake`` (subscription format).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
from abc import ABC, abstractmethod
from asyncio import TimeoutError
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar, TypedDict

import orjson
import websockets
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_never,
    wait_exponential,
)
from websockets.asyncio.client import ClientConnection
from websockets.exceptions import ConnectionClosed

from utils.logger import get_logger

logger = get_logger("BoltWS")


class ClientStats(TypedDict):
    """Stats returned by get_stats()."""

    connected: bool
    running: bool
    draining: bool
    received: int
    processed: int
    queue_size: int
    queue_max_size: int
    queue_high_water: int
    queue_put_timeouts: int
    callback_errors: int
    reconnect_attempts: int
    last_reconnect_reason: str | None
    seconds_since_receive: float | None


class ShutdownMode(Enum):
    """IMMEDIATE: discard queue. DRAIN: process remaining."""

    IMMEDIATE = "immediate"
    DRAIN = "drain"


@dataclass
class BaseBoltClient(ABC):
    """Shared WebSocket client for Bolt APIs.

    Subclass must implement ``_handshake`` for
    protocol-specific subscription.
    """

    # Subclass overrides
    WS_URL: ClassVar[str]
    QUEUE_MAX_SIZE: ClassVar[int] = 5000
    MAX_MESSAGE_SIZE: ClassVar[int] = 50 * 1024 * 1024

    # Shared constants
    ACK_TIMEOUT: ClassVar[float] = 10.0
    PING_INTERVAL: ClassVar[int] = 20
    PING_TIMEOUT: ClassVar[int] = 10
    CLOSE_TIMEOUT: ClassVar[int] = 5
    MAX_CALLBACK_ERRORS: ClassVar[int] = 10
    # Max seconds between ``_progress_time()`` advances before reconnect.
    # Subclasses define what "progress" means — see ``_progress_time``.
    # None disables the watchdog entirely.
    RECEIVE_IDLE_TIMEOUT: ClassVar[float | None] = None
    RECEIVE_IDLE_CHECK_INTERVAL: ClassVar[float] = 5.0
    QUEUE_PUT_TIMEOUT: ClassVar[float] = 5.0

    api_key: str = field(default_factory=lambda: os.getenv("BOLT_ODDS_API_KEY", ""))

    _ws: ClientConnection | None = field(default=None, repr=False)
    _running: bool = field(default=False, repr=False)
    _draining: bool = field(default=False, repr=False)
    _connected: asyncio.Event = field(default_factory=asyncio.Event, repr=False)
    _queue: asyncio.Queue[bytes | str] = field(init=False, repr=False)

    _received: int = field(default=0, repr=False)
    _processed: int = field(default=0, repr=False)
    _callback_errors: int = field(default=0, repr=False)
    _queue_high_water: int = field(default=0, repr=False)
    _queue_put_timeouts: int = field(default=0, repr=False)
    _connect_attempts: int = field(default=0, repr=False)
    _reconnect_attempts: int = field(default=0, repr=False)
    _last_reconnect_reason: str | None = field(default=None, repr=False)
    _last_receive_time: float = field(default=0.0, repr=False)

    def __post_init__(self) -> None:
        self._queue = asyncio.Queue(maxsize=self.QUEUE_MAX_SIZE)

    # -- Public API --

    async def connect(
        self,
        on_message: Callable[[dict], Awaitable[None]],
        on_connect: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        """Connect and stream until stopped."""
        if not self.api_key:
            raise ValueError("BOLT_ODDS_API_KEY not set")

        self._running = True
        self._draining = False
        self._connected.clear()

        try:
            await self._connect_with_retry(on_message, on_connect)
        finally:
            self._running = False

    async def close(
        self,
        mode: ShutdownMode = ShutdownMode.IMMEDIATE,
    ) -> None:
        """Graceful shutdown."""
        self._running = False
        self._draining = mode == ShutdownMode.DRAIN
        self._connected.clear()

        if self._ws:
            with contextlib.suppress(Exception):
                await self._ws.close()
            self._ws = None

    async def wait_until_connected(self, timeout: float | None = None) -> bool:
        """Wait for connection. False on timeout."""
        if self._connected.is_set():
            return True
        try:
            await asyncio.wait_for(self._connected.wait(), timeout)
            return True
        except asyncio.TimeoutError:
            return False

    @property
    def is_connected(self) -> bool:
        return self._connected.is_set()

    def get_stats(self) -> ClientStats:
        """Current client statistics."""
        now = time.monotonic()
        since = self._last_receive_time
        return {
            "connected": self.is_connected,
            "running": self._running,
            "draining": self._draining,
            "received": self._received,
            "processed": self._processed,
            "queue_size": self._queue.qsize(),
            "queue_max_size": self.QUEUE_MAX_SIZE,
            "queue_high_water": self._queue_high_water,
            "queue_put_timeouts": self._queue_put_timeouts,
            "callback_errors": self._callback_errors,
            "reconnect_attempts": self._reconnect_attempts,
            "last_reconnect_reason": self._last_reconnect_reason,
            "seconds_since_receive": (round(now - since, 1) if since else None),
        }

    # -- Abstract --

    @abstractmethod
    async def _handshake(self, ws: ClientConnection) -> None:
        """Wait for ACK, send protocol-specific sub."""
        ...

    @abstractmethod
    def _progress_time(self) -> float:
        """Return a ``time.monotonic()`` timestamp of the most recent
        meaningful application-level progress.

        The idle watchdog reconnects when ``monotonic() - _progress_time()``
        exceeds ``RECEIVE_IDLE_TIMEOUT``. Subclasses decide what counts as
        progress — raw receive for a stream where every frame is a
        business event, or parsed events for a stream with heartbeat
        control frames. Returning ``time.monotonic()`` suppresses the
        watchdog (used when the stream is idle-by-design).
        """
        ...

    # -- Internal --

    @retry(
        stop=stop_never,
        wait=wait_exponential(multiplier=1, min=1, max=60),
        retry=retry_if_exception_type((ConnectionClosed, TimeoutError, OSError)),
        before_sleep=before_sleep_log(logger, logging.WARNING),
    )
    async def _connect_with_retry(
        self,
        on_message: Callable[[dict], Awaitable[None]],
        on_connect: Callable[[], Awaitable[None]] | None,
    ) -> None:
        if not self._running:
            return

        if self._connect_attempts:
            self._reconnect_attempts += 1
        self._connect_attempts += 1

        url = f"{self.WS_URL}?key={self.api_key}"

        async with websockets.connect(
            url,
            ping_interval=self.PING_INTERVAL,
            ping_timeout=self.PING_TIMEOUT,
            close_timeout=self.CLOSE_TIMEOUT,
            max_size=self.MAX_MESSAGE_SIZE,
        ) as ws:
            self._ws = ws
            try:
                await self._handshake(ws)
                self._last_receive_time = time.monotonic()
                self._connected.set()

                if on_connect:
                    await on_connect()

                await self._run_loops(ws, on_message)
            finally:
                if self._ws is ws:
                    self._ws = None

    async def _run_loops(
        self,
        ws: ClientConnection,
        on_message: Callable[[dict], Awaitable[None]],
    ) -> None:
        tasks = [
            asyncio.create_task(self._receive_loop(ws)),
            asyncio.create_task(self._process_loop(on_message)),
        ]
        if self.RECEIVE_IDLE_TIMEOUT is not None:
            tasks.append(asyncio.create_task(self._idle_watchdog(ws)))

        try:
            done, pending = await asyncio.wait(
                tasks,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            for task in done:
                if exc := task.exception():
                    self._last_reconnect_reason = self._describe_exception(exc)
                    raise exc
        finally:
            self._connected.clear()

    async def _receive_loop(self, ws: ClientConnection) -> None:
        while self._running:
            try:
                message = await ws.recv()
            except ConnectionClosed as e:
                if not self._running:
                    return
                self._last_reconnect_reason = f"websocket closed {e.code}"
                logger.warning(f"WebSocket closed: {e.code}")
                raise

            self._received += 1
            self._last_receive_time = time.monotonic()
            self._track_queue_depth()
            try:
                await asyncio.wait_for(
                    self._queue.put(message),
                    timeout=self.QUEUE_PUT_TIMEOUT,
                )
            except asyncio.TimeoutError as e:
                self._queue_put_timeouts += 1
                self._last_reconnect_reason = "queue put timeout"
                logger.error(
                    "Queue put timed out: size=%d/%d high_water=%d",
                    self._queue.qsize(),
                    self.QUEUE_MAX_SIZE,
                    self._queue_high_water,
                )
                raise TimeoutError("Timed out enqueueing websocket message") from e

    async def _idle_watchdog(self, ws: ClientConnection) -> None:
        """Reconnect when subclass-defined application progress stalls.

        Subclasses define progress via ``_progress_time()``. For the
        odds stream every frame counts; for PBP only parsed play events
        count, so Bolt's heartbeat / control traffic cannot mask a
        dormant real stream.
        """
        timeout = self.RECEIVE_IDLE_TIMEOUT
        if timeout is None:
            return

        while self._running:
            await asyncio.sleep(self.RECEIVE_IDLE_CHECK_INTERVAL)
            if not self._running:
                return
            idle_for = time.monotonic() - self._progress_time()
            if idle_for <= timeout:
                continue

            self._last_reconnect_reason = f"progress idle {idle_for:.1f}s"
            logger.warning("WebSocket progress idle for %.1fs, reconnecting", idle_for)
            with contextlib.suppress(Exception):
                await ws.close()
            raise TimeoutError(f"Provider progress idle for {idle_for:.1f}s")

    async def _process_loop(
        self,
        on_message: Callable[[dict], Awaitable[None]],
    ) -> None:
        consecutive_errors = 0

        while self._running or (self._draining and not self._queue.empty()):
            items = await self._dequeue_items()
            if items is None:
                continue
            for data in items:
                consecutive_errors = await self._invoke_callback(
                    on_message, data, consecutive_errors
                )

    async def _invoke_callback(
        self,
        on_message: Callable[[dict], Awaitable[None]],
        data: dict,
        consecutive_errors: int,
    ) -> int:
        """Call on_message, track errors. Returns error count."""
        try:
            await on_message(data)
        except Exception as e:
            consecutive_errors += 1
            self._callback_errors += 1
            if consecutive_errors >= self.MAX_CALLBACK_ERRORS:
                raise RuntimeError(f"Callback failed {consecutive_errors}x") from e
            return consecutive_errors
        self._processed += 1
        return 0

    async def _dequeue_items(self) -> list[dict] | None:
        """Dequeue and JSON-decode one batch. None on timeout."""
        try:
            raw = await asyncio.wait_for(self._queue.get(), timeout=0.5)
        except asyncio.TimeoutError:
            return None
        try:
            msg = orjson.loads(raw)
            return msg if isinstance(msg, list) else [msg]
        except orjson.JSONDecodeError:
            logger.error("JSON decode failed")
            return None

    def _track_queue_depth(self) -> None:
        size = self._queue.qsize()
        if size <= self._queue_high_water:
            return
        self._queue_high_water = size
        threshold = 0.9 * self.QUEUE_MAX_SIZE
        if self._queue_high_water > threshold:
            logger.warning(f"Queue high water: {size}/{self.QUEUE_MAX_SIZE}")

    def _describe_exception(self, exc: BaseException) -> str:
        """Small stable reason string for reconnect diagnostics."""
        if isinstance(exc, ConnectionClosed):
            return f"websocket closed {getattr(exc, 'code', 'unknown')}"
        message = str(exc)
        if message:
            return f"{type(exc).__name__}: {message}"
        return type(exc).__name__
