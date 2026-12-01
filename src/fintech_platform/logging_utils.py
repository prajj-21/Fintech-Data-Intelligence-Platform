"""Structured logging used across the platform."""
from __future__ import annotations

import logging
import sys
import time
from contextlib import contextmanager

_FMT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"


def get_logger(name: str) -> logging.Logger:
    root = logging.getLogger("fintech")
    if not root.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter(_FMT, "%H:%M:%S"))
        root.addHandler(handler)
        root.setLevel(logging.INFO)
        root.propagate = False
    return logging.getLogger(f"fintech.{name}")


@contextmanager
def timed(logger: logging.Logger, label: str):
    start = time.perf_counter()
    logger.info("▶ %s ...", label)
    try:
        yield
    except Exception:
        logger.exception("✖ %s failed after %.2fs", label, time.perf_counter() - start)
        raise
    logger.info("✔ %s done in %.2fs", label, time.perf_counter() - start)
