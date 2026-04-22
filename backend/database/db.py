import os
import time

from dotenv import load_dotenv
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import declarative_base

from utils.logger import get_logger

load_dotenv()

logger = get_logger("Database")

# DATABASE_URL should be set in .env
DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("Configure DATABASE_URL in .env to connect to Supabase.")

# Create Async Engine
# Supabase direct connection (Port 5432) works with default settings.
# FIX: Disable prepared statements for pgbouncer/transaction pooling
# Add statement timeout to prevent queries from hanging forever
connect_args = {
    "statement_cache_size": 0,
    "command_timeout": 30,  # 30 second query timeout
}

# Phase 6.3: Connection pool tuning for high-frequency operations
engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    pool_size=10,  # More connections available (default: 5)
    max_overflow=5,  # Burst capacity above pool_size
    pool_timeout=10,  # Fail fast if no connection available
    pool_recycle=300,  # Recycle stale connections every 5 min
    connect_args=connect_args,
)


@event.listens_for(engine.sync_engine, "connect")
def receive_connect(dbapi_connection, connection_record):
    """
    Listener for new database connections.
    Logs when a new connection is created, helpful for monitoring pool growth.
    """
    logger.debug("New Database Connection Created")


@event.listens_for(engine.sync_engine, "checkout")
def receive_checkout(dbapi_connection, connection_record, connection_proxy):
    connection_record.info["checkout_start"] = time.time()


@event.listens_for(engine.sync_engine, "checkin")
def receive_checkin(dbapi_connection, connection_record):
    """
    Listener for connection check-ins (return to pool).
    Logs how long the connection was borrowed (checkout duration).
    """
    start_time = connection_record.info.get("checkout_start")
    if start_time:
        duration_ms = (time.time() - start_time) * 1000
        logger.debug(f"Connection returned. Held for {duration_ms:.2f}ms")


# Session Factory
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)

Base = declarative_base()


async def init_db():
    """Create tables (idempotent — only creates missing tables)."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        logger.info("DB: Tables initialized")


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session
