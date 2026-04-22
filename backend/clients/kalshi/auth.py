"""Kalshi API authentication.

Handles credential loading and request signing for both WebSocket and HTTP clients.
"""

import base64
import os
import time
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from dotenv import load_dotenv

from utils.logger import get_logger

load_dotenv()
logger = get_logger("KalshiAuth")


class KalshiAuth:
    """Kalshi API authentication handler. Generates signed headers for both
    WebSocket and HTTP requests.

    Environment variables:
        KALSHI_API_KEY: API key ID
        KALSHI_PRIVATE_KEY_PATH: Path to PEM private key file
    """

    # WebSocket endpoint path (used in signature)
    WS_PATH = "/trade-api/ws/v2"

    def __init__(self) -> None:
        self._key_id = os.getenv("KALSHI_API_KEY")
        self._private_key = self._load_private_key()

    @property
    def key_id(self) -> str | None:
        """API key ID."""
        return self._key_id

    @property
    def has_credentials(self) -> bool:
        """True if both key ID and private key are loaded."""
        return bool(self._key_id and self._private_key)

    def _load_private_key(self) -> rsa.RSAPrivateKey | None:
        """Load private key from PEM file."""
        path = os.getenv("KALSHI_PRIVATE_KEY_PATH", "./kalshi.key")
        try:
            with open(path, "rb") as f:
                key = serialization.load_pem_private_key(f.read(), password=None)
                return key  # type: ignore[return-value]
        except Exception as e:
            logger.error(f"Failed to load Kalshi private key: {e}")
            return None

    def _sign(self, message: str) -> str:
        """Sign a message using PSS padding.

        Args:
            message: Message string to sign

        Returns:
            Base64-encoded signature, or empty string if signing fails
        """
        if not self._private_key:
            return ""
        try:
            sig = self._private_key.sign(
                message.encode(),
                padding.PSS(
                    mgf=padding.MGF1(hashes.SHA256()),
                    salt_length=padding.PSS.MAX_LENGTH,
                ),
                hashes.SHA256(),
            )
            return base64.b64encode(sig).decode()
        except Exception as e:
            logger.error(f"Failed to sign message: {e}")
            return ""

    def build_ws_headers(self) -> dict[str, str] | None:
        """Build authentication headers for WebSocket connection.

        Returns:
            Dict with KALSHI-ACCESS-* headers, or None if credentials missing
        """
        if not self.has_credentials:
            logger.error("Missing Kalshi credentials")
            return None

        timestamp = str(int(time.time() * 1000))
        message = f"{timestamp}GET{self.WS_PATH}"
        signature = self._sign(message)

        if not signature:
            logger.error("Failed to generate WebSocket signature")
            return None

        return {
            "KALSHI-ACCESS-KEY": self._key_id,  # type: ignore
            "KALSHI-ACCESS-TIMESTAMP": timestamp,
            "KALSHI-ACCESS-SIGNATURE": signature,
        }

    def build_http_headers(self, method: str, path: str) -> dict[str, Any] | None:
        """Build authentication headers for HTTP request.

        Args:
            method: HTTP method (GET, POST, etc.)
            path: Request path including query string (e.g., "/markets?limit=100")

        Returns:
            Dict with KALSHI-API-* headers, or None if credentials missing
        """
        if not self.has_credentials:
            logger.error("Missing Kalshi credentials")
            return None

        timestamp = str(int(time.time() * 1000))
        message = f"{timestamp}{method}{path}"
        signature = self._sign(message)

        if not signature:
            logger.error("Failed to generate HTTP signature")
            return None

        return {
            "KALSHI-API-KEY": self._key_id,
            "KALSHI-API-SIGNATURE": signature,
            "KALSHI-API-TIMESTAMP": timestamp,
        }
