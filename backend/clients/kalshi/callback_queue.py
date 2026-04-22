"""Bounded callback queue with worker pool for message processing."""

import asyncio
from collections.abc import Callable
from typing import Any

from utils.logger import get_logger

logger = get_logger("CallbackQueue")


class CallbackQueue:
    """Bounded async queue with worker pool for message processing.

    Provides backpressure through bounded queue. When full, messages are
    dropped rather than blocking the producer. Multiple workers process
    messages in parallel.
    """

    def __init__(
        self,
        callback: Callable[[dict], Any] | None,
        max_size: int = 5000,
        num_workers: int = 2,
    ):
        """Initialize callback queue.

        Args:
            callback: Async function to invoke for each message
            max_size: Maximum queue capacity
            num_workers: Number of concurrent worker coroutines
        """
        self._callback = callback
        self._max_size = max_size
        self._num_workers = num_workers

        self._queue: asyncio.Queue[dict | None] = asyncio.Queue(maxsize=max_size)
        self._workers: list[asyncio.Task] = []
        self._dropped_messages = 0

    @property
    def callback(self) -> Callable[[dict], Any] | None:
        """Current callback function."""
        return self._callback

    @callback.setter
    def callback(self, value: Callable[[dict], Any] | None) -> None:
        """Set callback function."""
        self._callback = value

    @property
    def dropped_messages(self) -> int:
        """Number of messages dropped due to full queue."""
        return self._dropped_messages

    @property
    def queue_size(self) -> int:
        """Current number of messages in queue."""
        return self._queue.qsize()

    async def start(self) -> None:
        """Start worker coroutines."""
        for i in range(self._num_workers):
            self._workers.append(asyncio.create_task(self._worker(i)))
        logger.info(f"Started {self._num_workers} callback workers.")

    async def stop(self) -> None:
        """Stop all workers and report dropped messages."""
        # Send sentinel to stop workers
        for _ in self._workers:
            try:
                self._queue.put_nowait(None)
            except asyncio.QueueFull:
                pass

        # Cancel and wait for workers
        for task in self._workers:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        self._workers.clear()
        if self._dropped_messages == 0:
            return
        logger.warning(f"Dropped {self._dropped_messages} messages (queue overflow)")
        self._dropped_messages = 0

    def enqueue(self, data: dict) -> None:
        """Add message to queue, dropping if full.

        Args:
            data: Message dict to enqueue
        """
        try:
            self._queue.put_nowait(data)
        except asyncio.QueueFull:
            self._dropped_messages += 1
            if self._dropped_messages % 100 == 1:
                dropped = self._dropped_messages
                logger.warning(f"Queue full ({self._max_size}). Dropped {dropped} msgs")

    async def _worker(self, worker_id: int) -> None:
        """Worker coroutine that processes messages from queue."""
        while True:
            try:
                data = await self._queue.get()
                if data is None:
                    break
                if self._callback:
                    await self._callback(data)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Callback error (worker {worker_id}): {e}")
            finally:
                try:
                    self._queue.task_done()
                except ValueError:
                    pass
