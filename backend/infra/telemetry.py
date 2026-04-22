import contextlib
import contextvars
import uuid
from datetime import datetime

from database.db import AsyncSessionLocal
from database.models import TelemetrySpan
from utils.logger import get_logger

logger = get_logger("TelemetryService")

# Context Variables
_trace_id_ctx = contextvars.ContextVar("trace_id", default=None)
_batch_id_ctx = contextvars.ContextVar("batch_id", default=None)


class TelemetryService:
    @staticmethod
    @contextlib.contextmanager
    def start_trace(trace_id: str | None = None):
        """
        Context manager to set the current Trace ID.
        Generates a new UUID if no ID is provided.
        """
        if not trace_id:
            trace_id = str(uuid.uuid4())

        token = _trace_id_ctx.set(trace_id)
        try:
            yield trace_id
        finally:
            _trace_id_ctx.reset(token)

    @staticmethod
    @contextlib.contextmanager
    def start_batch(batch_id: str):
        """Context manager to set the current Batch ID."""
        token = _batch_id_ctx.set(batch_id)
        try:
            yield
        finally:
            _batch_id_ctx.reset(token)

    @staticmethod
    def get_trace_id() -> str | None:
        return _trace_id_ctx.get()

    @staticmethod
    def get_batch_id() -> str | None:
        return _batch_id_ctx.get()

    @staticmethod
    async def record_span(
        component: str,
        operation: str,
        status: str = "ok",
        duration_ms: float | None = None,
        metrics: dict | None = None,
        tags: dict | None = None,
        error: Exception | None = None,
        batch_id: str | None = None,
    ):
        """
        Records a single operation with bundled metrics.

        Args:
            component: System component (e.g., "odds_api", "kalshi_api")
            operation: Specific operation (e.g., "fetch_odds", "batch_process")
            status: Outcome status ("ok", "error", "timeout")
            duration_ms: Operation duration in milliseconds
            metrics: Dict of numeric metrics (e.g., {"response_bytes": 4096})
            tags: Dict of contextual tags (e.g., {"sport_key": "basketball_nba"})
            error: Exception object if an error occurred
            batch_id: Optional batch correlation ID
        """
        try:
            # Resolve contexts
            resolved_batch_id = batch_id or _batch_id_ctx.get()
            trace_id = _trace_id_ctx.get()

            # Extract error details
            error_type = None
            error_message = None
            final_status = status

            if error:
                error_type = type(error).__name__
                error_message = str(error)[:500]
                final_status = "error"

            async with AsyncSessionLocal() as session:
                async with session.begin():
                    span = TelemetrySpan(
                        timestamp=datetime.utcnow(),
                        trace_id=trace_id,
                        component=component,
                        operation=operation,
                        status=final_status,
                        duration_ms=duration_ms,
                        error_type=error_type,
                        error_message=error_message,
                        metrics=metrics,
                        tags=tags,
                        batch_id=resolved_batch_id,
                    )
                    session.add(span)
        except Exception as e:
            logger.error(f"Failed to record span {component}.{operation}: {e}")
