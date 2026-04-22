"""Bolt PBP client exceptions."""

from __future__ import annotations


class PBPClientError(Exception):
    """Base exception for PBP client errors."""


class PBPHandshakeError(PBPClientError):
    """Server handshake failed."""
