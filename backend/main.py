"""Spartan Analytics API - FastAPI Application.

This module provides the REST API and WebSocket endpoints for the Spartan
betting analytics platform. It handles:
- Market feed data (EV opportunities)
- Arbitrage opportunities
- AI-powered bet analysis
- Real-time price updates via WebSocket

Architecture:
    - Background worker polls external APIs and maintains DB state
    - Clients connect via REST for initial data, WebSocket for updates
    - Authentication via Supabase JWT tokens
"""

import asyncio
import os
import time as _time
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import Any, Literal

import orjson
import psutil
from fastapi import Depends, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from config import PBP_EVENT_IDLE_SECONDS, PBP_PROVIDER_IDLE_SECONDS
from database.db import get_db, init_db
from infra.auth import get_current_user
from infra.history_socket import history_socket_manager
from infra.socket_manager import Connection, socket_manager
from services.agent import AgentService
from services.worker import Worker
from utils.logger import get_logger

# =============================================================================
# Configuration
# =============================================================================

logger = get_logger("SpartanAPI")

SUPABASE_URL = os.getenv("EXPO_PUBLIC_SUPABASE_URL")
SUPABASE_KEY = os.getenv("EXPO_PUBLIC_SUPABASE_KEY")

# CORS: comma-separated origins, or "*" for dev
CORS_ORIGINS: list[str] = [
    o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()
]

# Rate limiting (in-memory; upgrade to Redis for horizontal scaling)
AGENT_RATE_LIMIT = int(os.getenv("AGENT_RATE_LIMIT", "10"))  # req/min
_AGENT_RATE_WINDOW = 60  # seconds


class _RateLimiter:
    """Sliding-window rate limiter. Tracks request timestamps per key."""

    __slots__ = ("_requests",)

    def __init__(self) -> None:
        self._requests: dict[str, list[float]] = defaultdict(list)

    def is_allowed(self, key: str, limit: int, window: float) -> bool:
        now = _time.monotonic()
        timestamps = self._requests[key]
        cutoff = now - window
        while timestamps and timestamps[0] < cutoff:
            timestamps.pop(0)
        if len(timestamps) >= limit:
            return False
        timestamps.append(now)
        return True


_rate_limiter = _RateLimiter()
_start_time = _time.time()

# =============================================================================
# Application Lifecycle
# =============================================================================


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application startup and shutdown lifecycle."""
    await init_db()

    # Start worker
    worker = Worker()
    app.state.worker = worker
    worker_task = asyncio.create_task(worker.start())

    yield

    # Graceful shutdown (triggered by uvicorn on SIGINT/SIGTERM)
    logger.info("Shutting down worker...")
    await worker.stop()
    worker_task.cancel()
    try:
        await worker_task
    except asyncio.CancelledError:
        logger.info("Worker task cancelled successfully.")


app = FastAPI(title="Spartan Analytics API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =============================================================================
# Health & Core Endpoints
# =============================================================================


@app.get("/")
def read_root() -> dict[str, str]:
    """Root endpoint - service status check."""
    return {"message": "Spartan Analytics API is running"}


@app.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Health check endpoint for monitoring and load balancers."""
    health: dict[str, Any] = {"status": "healthy", "checks": {}}

    # Database connectivity
    try:
        await db.execute(text("SELECT 1"))
        health["checks"]["database"] = "ok"
    except Exception as e:
        health["status"] = "degraded"
        health["checks"]["database"] = f"error: {str(e)}"

    # WebSocket connections
    health["checks"]["ws_clients"] = socket_manager.client_count

    # Worker & market state
    worker: Worker | None = getattr(app.state, "worker", None)
    if worker:
        health["checks"]["bolt_connected"] = worker.bolt_connected
        health["checks"]["pbp_connected"] = worker.pbp_connected
        pbp_stats = worker.pbp_stats()
        health["checks"]["pbp"] = pbp_stats
        _apply_pbp_health(health, pbp_stats)
        health["checks"]["markets"] = worker.order_book.market_count
    else:
        health["checks"]["bolt_connected"] = False
        health["checks"]["pbp_connected"] = False
        health["checks"]["markets"] = 0

    # System metrics
    process = psutil.Process()
    health["checks"]["memory_mb"] = round(process.memory_info().rss / (1024 * 1024), 1)
    health["checks"]["uptime_seconds"] = round(_time.time() - _start_time, 1)

    return health


def _apply_pbp_health(health: dict[str, Any], pbp_stats: dict[str, Any]) -> None:
    """Mark PBP degraded when receive, parse, subscription, or persist progress stalls."""

    def degrade(key: str, message: str) -> None:
        health["status"] = "degraded"
        health["checks"][key] = message

    tracked_games = int(pbp_stats.get("tracked_games") or 0)
    subscribed_games = int(pbp_stats.get("subscribed_games") or 0)
    pending_subscriptions = int(pbp_stats.get("pending_subscriptions") or 0)
    received = int(pbp_stats.get("received") or 0)
    parsed_events = int(pbp_stats.get("parsed_events") or 0)
    empty_messages = int(pbp_stats.get("empty_messages") or 0)
    active_intent = (
        tracked_games > 0 or subscribed_games > 0 or pending_subscriptions > 0
    )

    seconds_since_receive = pbp_stats.get("seconds_since_receive")
    if (
        active_intent
        and seconds_since_receive is not None
        and seconds_since_receive > PBP_PROVIDER_IDLE_SECONDS
    ):
        degrade("pbp_stale", f"no provider messages for {seconds_since_receive}s")

    if tracked_games > 0 and subscribed_games == 0 and pending_subscriptions > 0:
        degrade(
            "pbp_subscription",
            f"{pending_subscriptions} pending subscriptions with no confirmations",
        )

    seconds_since_event = pbp_stats.get("seconds_since_event")
    if (
        subscribed_games > 0
        and received > 0
        and parsed_events == 0
        and empty_messages > 0
    ):
        degrade(
            "pbp_parse",
            "provider messages received but no parsed PBP events",
        )
    elif (
        subscribed_games > 0
        and seconds_since_event is not None
        and seconds_since_event > PBP_EVENT_IDLE_SECONDS
    ):
        degrade("pbp_parse", f"no parsed PBP events for {seconds_since_event}s")

    pbp_store = pbp_stats.get("store", {})
    if not isinstance(pbp_store, dict):
        return

    pending_rows = int(pbp_store.get("pending_rows") or 0)
    consecutive_failures = int(pbp_store.get("consecutive_flush_failures") or 0)
    quarantined_rows = int(pbp_store.get("quarantined_rows") or 0)
    seconds_since_flush_success = pbp_store.get("seconds_since_last_flush_success")

    if pending_rows > 0 and consecutive_failures > 0:
        degrade(
            "pbp_persistence",
            f"{pending_rows} pending rows, {consecutive_failures} consecutive failures",
        )
    elif (
        pending_rows > 0
        and seconds_since_flush_success is not None
        and seconds_since_flush_success > PBP_EVENT_IDLE_SECONDS
    ):
        degrade(
            "pbp_persistence",
            f"{pending_rows} pending rows, no successful flush for {seconds_since_flush_success}s",
        )

    if quarantined_rows > 0:
        degrade("pbp_quarantine", f"{quarantined_rows} PBP rows quarantined")


@app.get("/stats/sports")
async def sport_stats(user_id: str = Depends(get_current_user)) -> list:
    """Per-sport aggregate stats for the Quick Stats dashboard."""
    worker: Worker | None = getattr(app.state, "worker", None)
    if not worker:
        return []
    return worker.order_book.get_sport_stats()


class SubscribeMessage(BaseModel):
    """Client subscription message for WebSocket feeds.

    The optional ``markets`` field lets clients request only specific market
    types (e.g. ["moneyline", "spread"]).  When omitted or empty, all market
    types are sent (backward-compatible default).
    """

    action: Literal["subscribe"]
    feed: Literal["bets", "arbs"]
    sport: str
    markets: list[str] | None = None
    include_books: list[str] | None = None
    must_have_books: list[str] | None = None
    max_stale_newest: float | None = None  # seconds
    max_stale_oldest: float | None = None  # seconds
    min_ev: float | None = None  # minimum EV threshold (e.g. 0.02 = 2%)
    only_live: bool = False  # only send markets for commenced games


def _send_snapshot(
    *,
    conn: Connection,
    feed: str,
    sport: str,
    market_filter: set[str] | None,
    include_books_filter: set[str] | None,
    must_have_books_filter: set[str] | None,
    min_ev: float | None,
    max_stale_newest: float | None,
    max_stale_oldest: float | None,
    worker: Worker | None,
) -> None:
    """Enqueue snapshot into connection's priority slot. Non-blocking.

    Also populates ``conn._sent_keys`` with all market keys in the snapshot
    so that subsequent ``broadcast_update`` calls use delta encoding for
    these keys (skipping static fields the client already has).
    """
    if not worker:
        logger.warning("Worker not initialized, skipping snapshot")
        return

    order_book = worker.order_book
    if feed == "arbs":
        snapshot, ev_metadata_map = order_book.get_arb_snapshot(
            sport=sport,
            include_books=include_books_filter,
            must_have_books=must_have_books_filter,
            max_stale_newest=max_stale_newest,
            max_stale_oldest=max_stale_oldest,
        )
    else:
        snapshot, ev_metadata_map = order_book.get_market_snapshot(
            sport=sport,
            market_types=market_filter,
            include_books=include_books_filter,
            must_have_books=must_have_books_filter,
            min_ev=min_ev,
            max_stale_newest=max_stale_newest,
            max_stale_oldest=max_stale_oldest,
        )
    msg: dict = {"type": "snapshot", "feed": feed, "data": snapshot}
    if ev_metadata_map:
        msg["ev_metadata"] = ev_metadata_map
    text = orjson.dumps(msg, option=orjson.OPT_SERIALIZE_NUMPY).decode()
    conn.enqueue_snapshot(text)

    # Populate sent_keys so updates for these markets use delta encoding.
    # Keys are shared string objects from OrderBook — no extra memory for
    # the strings themselves, only the set entry overhead (~16 bytes each).
    conn._sent_keys.clear()
    conn._sent_keys.update(snapshot.keys())


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """WebSocket endpoint for real-time price updates.

    Clients must send a subscription message to receive updates:
    { "action": "subscribe", "feed": "bets", "sport": "NBA" }

    Note: Snapshots can exceed 6MB. Start uvicorn with --ws-max-size 16777216.
    """
    # Enforce connection limits before accepting
    allowed, close_code, reason = socket_manager.check_limits(websocket)
    if not allowed and close_code is not None:
        await websocket.accept()
        await websocket.close(code=close_code, reason=reason)
        logger.warning(f"WS rejected: {reason}")
        return

    await websocket.accept()
    conn = socket_manager.register(websocket)

    try:
        while True:
            raw = await websocket.receive_json()
            try:
                msg = SubscribeMessage.model_validate(raw)
            except ValidationError as e:
                logger.warning(f"WS invalid message: {e}")
                continue

            if msg.action != "subscribe":
                continue

            if msg.feed not in {"bets", "arbs"}:
                logger.warning(f"WS unknown feed: {msg.feed}")
                continue

            topic = f"{msg.feed}:{msg.sport}"
            market_filter = set(msg.markets) if msg.markets else None
            include_books_filter = set(msg.include_books) if msg.include_books else None
            must_have_books_filter = (
                set(msg.must_have_books) if msg.must_have_books else None
            )
            conn.set_market_filter(market_filter)
            conn.set_include_books_filter(include_books_filter)
            conn.set_must_have_books_filter(must_have_books_filter)
            conn.set_ev_filter(msg.min_ev)
            conn.set_freshness_filter(msg.max_stale_newest, msg.max_stale_oldest)
            conn.set_live_filter(msg.only_live)
            socket_manager.subscribe(websocket, topic)
            worker = getattr(app.state, "worker", None)
            _send_snapshot(
                conn=conn,
                feed=msg.feed,
                sport=msg.sport,
                market_filter=market_filter,
                include_books_filter=include_books_filter,
                must_have_books_filter=must_have_books_filter,
                min_ev=msg.min_ev,
                max_stale_newest=msg.max_stale_newest,
                max_stale_oldest=msg.max_stale_oldest,
                worker=worker,
            )
    except WebSocketDisconnect:
        await socket_manager.unsubscribe_all(websocket)
    except Exception as e:
        logger.error(f"WS Error: {e}")
        await socket_manager.unsubscribe_all(websocket)


# =============================================================================
# History WebSocket Endpoint
# =============================================================================


@app.websocket("/ws/history")
async def history_websocket_endpoint(websocket: WebSocket) -> None:
    """WebSocket endpoint for live tick history streaming.

    Supports three actions: subscribe, unsubscribe, snapshot.
    See docs/01-REALTIME-DATA/06-WEBSOCKET-PROTOCOLS.md for protocol.
    """
    await websocket.accept()
    conn = history_socket_manager.register(websocket)
    worker: Worker | None = getattr(app.state, "worker", None)
    odds_store = worker.order_book.odds_history if worker else None

    try:
        await history_socket_manager.handle_connection(conn, odds_store)
    except WebSocketDisconnect:
        await history_socket_manager.disconnect(conn)
    except Exception as e:
        logger.error(f"History WS Error: {e}")
        await history_socket_manager.disconnect(conn)


# =============================================================================
# AI Agent API
# =============================================================================


class AgentRequest(BaseModel):
    """Request body for AI agent chat endpoint."""

    message: str
    bet_id: str
    user_message_id: str | None = None
    bet_context: dict[str, Any] | None = None
    history: list[dict[str, Any]] | None = None


# Singleton agent service instance
_agent_service = AgentService()


@app.post("/analyze/agent")
async def analyze_bet_agent(
    request: AgentRequest,
    user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """AI Agent chat endpoint for bet analysis.

    Rate limited to AGENT_RATE_LIMIT requests per minute per user.
    """
    if not _rate_limiter.is_allowed(
        f"agent:{user_id}", AGENT_RATE_LIMIT, _AGENT_RATE_WINDOW
    ):
        return JSONResponse(
            status_code=429,
            content={"error": "Rate limit exceeded. Please try again shortly."},
        )

    if not _agent_service:
        return {"error": "Agent service not initialized"}

    if request.history is None:
        request.history = []
    if request.bet_context is None:
        request.bet_context = {}

    return await _agent_service.chat(
        message=request.message,
        bet_id=request.bet_id,
        user_id=user_id,
        db=db,
        user_message_id=request.user_message_id,
        history=request.history,
        context=request.bet_context,
    )
