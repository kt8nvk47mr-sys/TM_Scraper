"""Повтор запросов при временных сетевых ошибках."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import TypeVar
from src.config import NETWORK_RETRY_BASE_SEC, NETWORK_RETRY_MAX

T = TypeVar("T")


def with_exponential_backoff(
    fn: Callable[[], T],
    logger: logging.Logger,
    *,
    retries: int = NETWORK_RETRY_MAX,
    base_delay: float = NETWORK_RETRY_BASE_SEC,
    retry_on: tuple[type[BaseException], ...] = (Exception,),
) -> T:
    """Выполняет fn с экспоненциальной задержкой при ошибках."""
    last_exc: BaseException | None = None
    for attempt in range(retries):
        try:
            return fn()
        except Exception as exc:
            if not isinstance(exc, retry_on):
                raise
            last_exc = exc
            if attempt == retries - 1:
                raise
            delay = base_delay * (2**attempt)
            logger.warning(
                "Временная ошибка (попытка %s/%s): %s. Повтор через %.1f с.",
                attempt + 1,
                retries,
                exc,
                delay,
            )
            time.sleep(delay)
    assert last_exc is not None
    raise last_exc
