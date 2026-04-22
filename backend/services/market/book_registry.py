"""Book name <-> integer mapping. Singleton, thread-safe."""

from __future__ import annotations

import threading
from typing import ClassVar

from utils.logger import get_logger

from .persistence_types import (
    FAIR_BOOK,
    FAIR_INDEX,
    MAX_BOOK_INDEX,
    UNKNOWN_BOOK,
    BookRegistryFullError,
)
from .timescale import (
    EXCHANGE_BOOKS,
    FAIR_DB_NAME,
    get_history_pool,
    init_history_schema,
)

logger = get_logger("BookRegistry")


class BookRegistry:
    """Global book name <-> integer mapping. Singleton."""

    _instance: ClassVar[BookRegistry | None] = None
    _instance_lock: ClassVar[threading.Lock] = threading.Lock()

    def __init__(self) -> None:
        self._name_to_idx: dict[str, int] = {}
        self._idx_to_name: list[str] = [""]
        self._persisted_count: int = 1  # Real books start at 1; DB row 0 is fair.
        self._lock = threading.Lock()

    def register(self, book: str) -> int:
        """Get or assign index. Thread-safe."""
        if book == FAIR_BOOK:
            return FAIR_INDEX
        if (idx := self._name_to_idx.get(book)) is not None:
            return idx
        with self._lock:
            if (idx := self._name_to_idx.get(book)) is not None:
                return idx
            idx = len(self._idx_to_name)
            if idx > MAX_BOOK_INDEX:
                raise BookRegistryFullError(f"Cannot register '{book}'")
            self._name_to_idx[book] = idx
            self._idx_to_name.append(book)
            return idx

    def name(self, idx: int) -> str:
        """Resolve index to book name. Returns 'unknown' for invalid indices."""
        if idx == FAIR_INDEX:
            return FAIR_BOOK
        if idx < 0 or idx >= len(self._idx_to_name):
            logger.warning(f"Invalid book index: {idx}")
            return UNKNOWN_BOOK
        return self._idx_to_name[idx]

    @classmethod
    async def load(cls) -> BookRegistry:
        """Load from DB. Singleton."""
        if cls._instance is not None:
            return cls._instance
        with cls._instance_lock:
            if cls._instance is not None:
                return cls._instance
            cls._instance = await cls._load_from_db()
            return cls._instance

    @classmethod
    async def _load_from_db(cls) -> BookRegistry:
        await init_history_schema()
        registry = cls()
        pool = await get_history_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, name FROM book_registry WHERE id > 0 ORDER BY id"
            )
            for row in rows:
                row_id = int(row["id"])
                row_name = str(row["name"])
                if row_id != len(registry._idx_to_name):
                    raise ValueError(f"Gap in book IDs at {row_id}")
                registry._name_to_idx[row_name] = row_id
                registry._idx_to_name.append(row_name)
        registry._persisted_count = len(registry._idx_to_name)
        logger.info(f"Loaded {len(registry)} books")
        return registry

    async def persist(self) -> None:
        """Persist new entries to DB. Uses upsert to handle concurrent calls."""
        with self._lock:
            idx_to_name = self._idx_to_name
            start, end = self._persisted_count, len(idx_to_name)
            entries = [{"id": i, "name": idx_to_name[i]} for i in range(start, end)]

        pool = await get_history_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO book_registry (id, name, is_exchange, is_synthetic)
                    VALUES (0, $1, false, true)
                    ON CONFLICT (id) DO UPDATE SET
                        name = EXCLUDED.name,
                        is_exchange = EXCLUDED.is_exchange,
                        is_synthetic = EXCLUDED.is_synthetic
                    """,
                    FAIR_DB_NAME,
                )
                if entries:
                    await conn.executemany(
                        """
                        INSERT INTO book_registry
                            (id, name, is_exchange, is_synthetic)
                        VALUES ($1, $2, $3, false)
                        ON CONFLICT DO NOTHING
                        """,
                        [
                            (e["id"], e["name"], e["name"] in EXCHANGE_BOOKS)
                            for e in entries
                        ],
                    )
                    rows = await conn.fetch(
                        """
                        SELECT id, name
                        FROM book_registry
                        WHERE name = ANY($1::text[])
                        """,
                        [e["name"] for e in entries],
                    )
                    id_by_name = {str(row["name"]): int(row["id"]) for row in rows}
                    for entry in entries:
                        if id_by_name.get(entry["name"]) != entry["id"]:
                            raise ValueError(
                                "Book registry ID conflict for "
                                f"{entry['name']!r}: expected {entry['id']}, "
                                f"found {id_by_name.get(entry['name'])}"
                            )

        with self._lock:
            if self._persisted_count < end:
                self._persisted_count = end

        if entries:
            logger.debug(f"Persisted {end - start} books")

    def __len__(self) -> int:
        return len(self._idx_to_name) - 1

    @classmethod
    def reset_for_testing(cls) -> None:
        cls._instance = None
