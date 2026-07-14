"""Пути, HS-код, годы и параметры сети."""

from __future__ import annotations

import random
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

HS_CODE = "282612"
PRODUCT_LABEL_RU = "фтористый алюминий (HS 282612)"
YEAR_START = 2018
YEAR_END = 2025

DATA_RAW = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED = PROJECT_ROOT / "data" / "processed"
OUTPUT_TABLES = PROJECT_ROOT / "output" / "tables"
OUTPUT_PLOTS = PROJECT_ROOT / "output" / "plots"
OUTPUT_MAPS = PROJECT_ROOT / "output" / "maps"
OUTPUT_REPORT = PROJECT_ROOT / "output" / "report"
LOG_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOG_DIR / "run.log"

TRADEMAP_BASE_URL = "https://www.trademap.org"

# Интервал между действиями автоматизации (сек), с джиттером по умолчанию.
REQUEST_DELAY_SEC_MIN = 1.2
REQUEST_DELAY_SEC_MAX = 3.5

# Повтор при временных сбоях сети
NETWORK_RETRY_MAX = 5
NETWORK_RETRY_BASE_SEC = 2.0

# Селекторы меняются при обновлении сайта — при необходимости скорректируйте вручную.
# Подсказки см. в README и docs/methodology.md.
SELECTORS: dict[str, str] = {
    "login_link": "text=Sign In",
    "email_input": 'input[type="email"], input[name*="email" i], input[id*="email" i]',
    "password_input": 'input[type="password"]',
    "submit_login": 'button[type="submit"], input[type="submit"]',
}


def jitter_sleep_seconds() -> float:
    """Пауза со случайным джиттером между запросами."""
    return random.uniform(REQUEST_DELAY_SEC_MIN, REQUEST_DELAY_SEC_MAX)


def ensure_directories() -> None:
    """Создать каталоги проекта при необходимости."""
    for p in (
        DATA_RAW,
        DATA_PROCESSED,
        OUTPUT_TABLES,
        OUTPUT_PLOTS,
        OUTPUT_MAPS,
        OUTPUT_REPORT,
        LOG_DIR,
    ):
        p.mkdir(parents=True, exist_ok=True)
