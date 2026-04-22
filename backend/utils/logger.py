import json
import logging
import os
import time

from rich.console import Console
from rich.logging import RichHandler

_LOG_FORMAT = os.getenv("LOG_FORMAT", "rich")  # "rich" or "json"


class JSONFormatter(logging.Formatter):
    """Structured JSON log formatter for CloudWatch / ELK ingestion."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "timestamp": time.strftime(
                "%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)
            ),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info and record.exc_info[0] is not None:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry)


def _configure_root() -> None:
    """Configure root logger once based on LOG_FORMAT env var."""
    root = logging.getLogger()
    if root.handlers:
        return  # Already configured

    root.setLevel(logging.INFO)

    if _LOG_FORMAT == "json":
        handler = logging.StreamHandler()
        handler.setFormatter(JSONFormatter())
    else:
        handler = RichHandler(rich_tracebacks=True, markup=True)
        handler.setFormatter(logging.Formatter("%(message)s", datefmt="[%X]"))

    root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Returns a configured logger.

    Uses RichHandler for local dev (``LOG_FORMAT=rich``, default)
    or structured JSON for production (``LOG_FORMAT=json``).
    """
    _configure_root()
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    return logger


# Create a global console instance for direct printing if needed
console = Console()
