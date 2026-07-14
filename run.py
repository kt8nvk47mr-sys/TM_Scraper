#!/usr/bin/env python3
"""
Единая точка входа: `python run.py <команда>`.

Команды:
  demo     — сгенерировать демо-данные, обработать и построить отчёт (без Trade Map).
  scrape   — Playwright: вход в Trade Map и сессия для выгрузок (нужен `.env`).
  process  — склеить файлы из `data/raw/` в `data/processed/`.
  viz      — таблицы и графики в `output/` из обработанных данных.
  all      — process + viz (ожидаются файлы в `data/raw/`).
  full     — scrape + process + viz (нужен `.env` и успешный вход).
"""

from __future__ import annotations

import argparse
import logging
import sys

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from src.clean import merge_raw_folder
from src.config import LOG_FILE, PROJECT_ROOT, ensure_directories
from src.demo_data import write_demo_raw
from src.logging_setup import setup_logging
from src.scrape_trademap import run_scrape_session
from src.viz import build_all


def _fail_ru(msg: str, logger: logging.Logger) -> None:
    logger.error(msg)
    print(msg, file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description="Trade Map HS 282612 pipeline")
    parser.add_argument(
        "command",
        choices=["demo", "scrape", "process", "viz", "all", "full"],
        help="Сценарий выполнения",
    )
    args = parser.parse_args()

    ensure_directories()
    logger = setup_logging(LOG_FILE)

    try:
        if args.command == "demo":
            logger.info("Режим демо: синтетические CSV в data/raw/")
            write_demo_raw(logger)
            merge_raw_folder(logger)
            build_all(logger)
            print("Готово. Откройте output/report/index.html в браузере.")

        elif args.command == "scrape":
            from src.auth import load_credentials

            env_path = PROJECT_ROOT / ".env"
            creds = load_credentials(str(env_path) if env_path.exists() else None)
            run_scrape_session(creds, logger)

        elif args.command == "process":
            merge_raw_folder(logger)
            print("Обработка завершена: data/processed/hs282612_unified.parquet")

        elif args.command == "viz":
            build_all(logger)
            print("Визуализации обновлены: см. output/report/index.html")

        elif args.command == "all":
            merge_raw_folder(logger)
            build_all(logger)
            print("Готово: output/report/index.html")

        elif args.command == "full":
            from src.auth import load_credentials

            env_path = PROJECT_ROOT / ".env"
            creds = load_credentials(str(env_path) if env_path.exists() else None)
            run_scrape_session(creds, logger)
            merge_raw_folder(logger)
            build_all(logger)
            print("Полный цикл завершён: output/report/index.html")

        return 0

    except FileNotFoundError as exc:
        _fail_ru(
            f"Не найдены данные или файл: {exc}. Для быстрого просмотра выполните: python run.py demo",
            logger,
        )
        return 2
    except RuntimeError as exc:
        _fail_ru(str(exc), logger)
        return 2
    except KeyboardInterrupt:
        print("\nОстановлено пользователем.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
