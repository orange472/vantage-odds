"""Bolt Odds client exceptions."""

from __future__ import annotations


class BoltOddsError(Exception):
    """Base exception for Bolt Odds client errors."""


class HandshakeError(BoltOddsError):
    """Server handshake failed."""
