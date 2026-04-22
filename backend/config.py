"""Backend configuration settings."""

from pathlib import Path

from generated.market_enums import MainMarket, PropMarket, SportKey

# Active markets
ACTIVE_SPORTS = [SportKey.NBA]
ACTIVE_MARKETS = [
    MainMarket.MONEYLINE,
    MainMarket.SPREAD,
    MainMarket.TOTAL,
    MainMarket.TEAM_TOTAL,
]
ACTIVE_PROP_MARKETS: dict[SportKey, list[PropMarket]] = {}

# Worker pipeline
SNAPSHOT_PATH = Path("cache/orderbook_snapshot.json")
PERSISTENCE_INTERVAL = 60  # seconds between snapshot saves
MAINTENANCE_INTERVAL = 1800.0  # seconds between stale market pruning
STALE_MARKET_AGE = 21600.0  # 6 hours
LIVE_GAME_STALE_MARKET_AGE = 900.0  # 15 minutes (commenced games)
SUB_FLUSH_INTERVAL = 2.0  # seconds between subscription batch flushes
SNAPSHOT_REBUILD_INTERVAL = 1.0  # seconds between snapshot cache rebuilds

# Kalshi WebSocket connection pool
KALSHI_MAX_SUBS_PER_CONN = 4500  # Conservative vs ~5000 crash threshold
KALSHI_MAX_CONNECTIONS = 10  # Upper bound on pooled connections
KALSHI_CALLBACK_WORKERS = 2  # Workers per connection (dispatch to thread pool)
KALSHI_CALLBACK_QUEUE_SIZE = 5000  # Bounded queue capacity

# Odds history tracking
HISTORY_RING_SIZE = 2048  # max ticks per market in memory (16 KB each)
HISTORY_WS_MAX_MARKETS = 20  # max markets per history WebSocket subscription
HISTORY_SNAPSHOT_LOOKBACK = 21600  # default time window for snapshots (6h)
HISTORY_MAX_WINDOW = 86400  # max requestable time window (24h)
HISTORY_MAX_TICKS = 100_000  # hard limit per snapshot request
HISTORY_BATCH_SIZE = 1000  # ticks per streaming batch
HISTORY_QUEUE_SIZE = 1000  # per-connection bounded queue

# Pending queue overflow thresholds (proactive flush + backpressure)
PENDING_QUEUE_FLUSH_THRESHOLD = 100_000  # Trigger async flush (proactive)
PENDING_QUEUE_WARN_THRESHOLD = 500_000  # Log warning
PENDING_QUEUE_DROP_THRESHOLD = 1_000_000  # Last resort: drop oldest ticks

# Database batching (prevents parameter overflow on bulk inserts)
DB_INSERT_BATCH_SIZE = 500  # Max rows per INSERT to avoid 84K+ parameter queries

# Snapshot control (disable to reduce DB load during resource exhaustion)
HISTORY_SNAPSHOT_ENABLED = False  # Set True when DB can handle snapshot queries
PERSIST_ODD_TICKS = True
ODDS_FLUSH_INTERVAL = 5.0  # seconds between active-buffer COPY drains

# Play-by-play
PBP_FLUSH_INTERVAL = 5.0  # seconds between DB flushes
PBP_FLUSH_TIMEOUT = 30.0  # max seconds for one PBP DB flush attempt
PBP_POISON_BATCH_FAILURES = 3  # split/isolate after repeated same-batch failures
PERSIST_PBP_EVENTS = True
PBP_HOT_HISTORY_SIZE = 50  # recent plays per game in hot-tier
# Watchdog thresholds for the Bolt PBP stream. Event-idle watches
# ``_last_event_time`` — only parsed plays count as progress, so Bolt's
# control-frame chatter cannot mask a dormant real stream. Provider-idle
# is the lower-level fallback used by the odds client too.
PBP_EVENT_IDLE_SECONDS = 180.0  # reconnect if subscribed but no plays for 3 min
# Consumed only by /health's `_apply_pbp_health` — there is no watchdog
# that reconnects on raw-receive idle (the PBP client does event-idle;
# the odds client does not enable the watchdog).
PBP_PROVIDER_IDLE_SECONDS = 60.0  # /health degrades when raw ws.recv silent this long
PBP_SYNC_INTERVAL = 300.0  # seconds between PBP game reconciliation cycles
PBP_MAX_SUBSCRIBED_GAMES = 20  # Bolt trial plan practical subscription cap
PBP_ACTIVE_WINDOW_BEFORE_SECONDS = 8 * 3600  # include recently started games
PBP_ACTIVE_WINDOW_AFTER_SECONDS = 16 * 3600  # include near-future games
