"""structlog configuration. Use ``get_logger`` everywhere instead of ``print``."""

from __future__ import annotations

import logging as _logging
from typing import Any

import structlog


def configure_logging(level: str = "INFO", *, json: bool = False) -> None:
    """Configure structlog once at process start.

    ``json`` switches the renderer to JSON lines (useful for non-interactive runs);
    the default is the human-friendly console renderer.
    """
    renderer: Any = structlog.processors.JSONRenderer() if json else structlog.dev.ConsoleRenderer()
    structlog.configure(
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(_logging, level.upper(), _logging.INFO)
        ),
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            renderer,
        ],
        cache_logger_on_first_use=True,
    )


def get_logger(name: str = "kindle2audio") -> Any:
    """Return a bound structlog logger."""
    return structlog.get_logger(name)
