"""Circuit breaker pattern for connection resilience."""

import time

from utils.logger import get_logger

from .types import CircuitOpenError

logger = get_logger("CircuitBreaker")


class CircuitBreaker:
    """Circuit breaker for WebSocket connection resilience.

    After MAX_FAILURES consecutive failures, the circuit opens and blocks
    reconnection attempts for COOLDOWN_SECONDS. After cooldown, the circuit
    enters half-open state and allows a single probe attempt.

    States:
        - Closed: Normal operation, failures tracked
        - Open: Blocking all attempts, waiting for cooldown
        - Half-open: Allowing single probe attempt after cooldown
    """

    def __init__(self, max_failures: int = 5, cooldown_seconds: float = 300):
        """Initialize circuit breaker.

        Args:
            max_failures: Number of consecutive failures before opening
            cooldown_seconds: Seconds to wait before allowing probe attempt
        """
        self._max_failures = max_failures
        self._cooldown_seconds = cooldown_seconds

        self._consecutive_failures = 0
        self._is_open = False
        self._open_until = 0.0

    @property
    def is_open(self) -> bool:
        """True if circuit is open (blocking attempts)."""
        return self._is_open

    @property
    def consecutive_failures(self) -> int:
        """Number of consecutive failures."""
        return self._consecutive_failures

    @property
    def cooldown_seconds(self) -> float:
        """Configured cooldown duration."""
        return self._cooldown_seconds

    def check(self) -> None:
        """Check if circuit allows operation.

        Raises:
            CircuitOpenError: If circuit is open and cooldown hasn't elapsed
        """
        if not self._is_open:
            return
        if time.time() >= self._open_until:
            # Half-open: allow one probe attempt
            logger.info("Circuit half-open. Probing.")
            self._is_open = False
            return
        remaining = int(self._open_until - time.time())
        logger.warning(f"Circuit OPEN. Cooldown: {remaining}s remaining.")
        raise CircuitOpenError(f"Circuit open. Retry after {remaining}s.")

    def trip(self, cause: Exception) -> None:
        """Record a failure and potentially open the circuit."""
        self._consecutive_failures += 1
        n, m = self._consecutive_failures, self._max_failures
        logger.error(f"Connection error ({n}/{m}): {cause}")
        if self._consecutive_failures < self._max_failures:
            return
        self._is_open = True
        self._open_until = time.time() + self._cooldown_seconds
        cooldown = self._cooldown_seconds
        logger.error(f"Circuit OPENED after {n} failures. Cooldown: {cooldown}s")

    def reset(self) -> None:
        """Reset the circuit after a successful operation."""
        self._consecutive_failures = 0
        self._is_open = False
