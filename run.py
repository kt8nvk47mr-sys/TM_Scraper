#!/usr/bin/env python3
"""
Единая точка входа: `python run.py <команда> [опции]`.

Команды:
  demo     — сгенерировать демо-данные, обработать и построить отчёт (без Trade Map).
  scrape   — Playwright: вход в Trade Map и сессия для выгрузок (нужен `.env`).
  batch    — автонавигация по списку HS-кодов с выгрузкой (нужен `.env`).
  process  — склеить файлы из `data/raw/` в `data/processed/`.
  viz      — таблицы и графики в `output/` из обработанных данных.
  all      — process + viz (ожидаются файлы в `data/raw/`).
  full     — scrape + process + viz (нужен `.env` и успешный вход).
  codes    — вывести список доступных HS-кодов и пресетов.

Опции:
  --hs-codes 282612,260600  — список HS-кодов через запятую
  --preset smelter_full     — предустановленный набор кодов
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

from src.clean import merge_all_codes, merge_raw_folder
from src.config import LOG_FILE, PROJECT_ROOT, ensure_directories
from src.demo_data import write_demo_raw
from src.hs_codes import ALL_CODES, PRESETS, resolve_codes
from src.logging_setup import setup_logging
from src.scrape_trademap import run_batch_scrape, run_scrape_session
from src.viz import build_all, build_all_multi


def _fail_ru(msg: str, logger: logging.Logger) -> None:
    logger.error(msg)
    print(msg, file=sys.stderr)


def _print_codes() -> None:
    print("\nДоступные HS-коды:")
    print("-" * 80)
    for code, hs in sorted(ALL_CODES.items()):
        print(f"  {code}  {hs.name_en}")
        print(f"         {hs.name_ru}")
        print(f"         Категория: {hs.category} | Приоритет: {hs.priority}")
        print(f"         Роль: {hs.role}")
        print()
    print("Предустановленные наборы (пресеты):")
    print("-" * 80)
    for name, codes in PRESETS.items():
        print(f"  {name:20s} → {', '.join(codes)}")
    print()


def main() -> int:
    parser = argparse.ArgumentParser(description="Trade Map Scraper — multi HS-code pipeline")
    parser.add_argument(
        "command",
        choices=["demo", "scrape", "batch", "process", "viz", "all", "full", "codes"],
        help="Сценарий выполнения",
    )
    parser.add_argument(
        "--hs-codes",
        type=str,
        default=None,
        help="Список HS-кодов через запятую (напр. 282612,260600)",
    )
    parser.add_argument(
        "--preset",
        type=str,
        default=None,
        help="Имя пресета (напр. smelter_full, upstream, all)",
    )
    args = parser.parse_args()

    ensure_directories()
    logger = setup_logging(LOG_FILE)

    # Определяем список HS-кодов
    if args.preset:
        codes_arg = args.preset
    elif args.hs_codes:
        codes_arg = args.hs_codes.split(",")
    else:
        codes_arg = None

    try:
        if args.command == "codes":
            _print_codes()
            return 0

        if args.command == "batch":
            from src.auth import load_credentials

            env_path = PROJECT_ROOT / ".env"
            creds = load_credentials(str(env_path) if env_path.exists() else None)
            hs_list = resolve_codes(codes_arg) if codes_arg else None
            code_strings = [c.code for c in hs_list] if hs_list else None
            run_batch_scrape(creds, logger, codes=code_strings)
            print("Batch-режим завершён. Выполните: python run.py all")
            return 0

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
            if codes_arg:
                hs_list = resolve_codes(codes_arg)
                code_strings = [c.code for c in hs_list]
                results = merge_all_codes(logger, codes=code_strings)
                for code, path in results.items():
                    print(f"Обработка завершена: {path}")
            else:
                merge_raw_folder(logger)
                print("Обработка завершена: data/processed/hs282612_unified.parquet")

        elif args.command == "viz":
            if codes_arg:
                hs_list = resolve_codes(codes_arg)
                code_strings = [c.code for c in hs_list]
                build_all_multi(logger, codes=code_strings)
            else:
                build_all(logger)
            print("Визуализации обновлены: см. output/report/index.html")

        elif args.command == "all":
            if codes_arg:
                hs_list = resolve_codes(codes_arg)
                code_strings = [c.code for c in hs_list]
                merge_all_codes(logger, codes=code_strings)
                build_all_multi(logger, codes=code_strings)
            else:
                merge_raw_folder(logger)
                build_all(logger)
            print("Готово: output/report/index.html")

        elif args.command == "full":
            from src.auth import load_credentials

            env_path = PROJECT_ROOT / ".env"
            creds = load_credentials(str(env_path) if env_path.exists() else None)
            run_scrape_session(creds, logger)
            if codes_arg:
                hs_list = resolve_codes(codes_arg)
                code_strings = [c.code for c in hs_list]
                merge_all_codes(logger, codes=code_strings)
                build_all_multi(logger, codes=code_strings)
            else:
                merge_raw_folder(logger)
                build_all(logger)
            print("Полный цикл завершён: output/report/index.html")

        return 0

    except FileNotFoundError as exc:
        _fail_ru(
            f"Не найдены данные или файл: {exc}. Для быстрого просмотра: python run.py demo",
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
