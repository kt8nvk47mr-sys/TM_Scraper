"""
Автоматизация Trade Map через Playwright.

Поддерживает:
- Одиночный режим (вход + ручной экспорт)
- Batch-режим (автонавигация по списку HS-кодов)

Селекторы интерфейса могут меняться — при сбоях обновите `config.yaml` или
выполните выгрузку вручную в браузере.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path

import yaml
from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from src.auth import Credentials
from src.config import (
    DATA_RAW,
    HS_CODE,
    SELECTORS,
    TRADEMAP_BASE_URL,
    PROJECT_ROOT,
    jitter_sleep_seconds,
    raw_dir_for_hs,
)
from src.hs_codes import ALL_CODES, resolve_codes
from src.retry import with_exponential_backoff


_CAPTCHA_HINT_RU = (
    "Обнаружена возможная CAPTCHA или проверка бота.\n"
    "— Если есть поле для кода: введите символы ниже и нажмите Enter.\n"
    "— Если это только проверка в браузере (reCAPTCHA и т.п.): пройдите её в окне браузера, "
    "затем вернитесь в консоль и нажмите Enter (оставьте строку пустой)."
)


def _pause_with_message_ru(message: str) -> None:
    print(message)
    input()


def _detect_text_captcha_inputs(page: Page) -> bool:
    selectors = [
        'input[name*="captcha" i]',
        'input[id*="captcha" i]',
        'input[name*="challenge" i]',
        'input[placeholder*="captcha" i]',
    ]
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            if loc.count() > 0 and loc.is_visible():
                return True
        except Exception:
            continue
    return False


def _fill_text_captcha_if_needed(page: Page, logger: logging.Logger) -> None:
    if not _detect_text_captcha_inputs(page):
        return

    logger.warning("CAPTCHA: ожидается ручной ввод.")
    print(_CAPTCHA_HINT_RU)
    code = input("Код с картинки / из поля (или Enter, если уже решили в браузере): ").strip()

    for sel in [
        'input[name*="captcha" i]',
        'input[id*="captcha" i]',
        'input[name*="challenge" i]',
    ]:
        loc = page.locator(sel).first
        if loc.count() > 0 and loc.is_visible() and code:
            loc.fill(code)
            break

    time.sleep(jitter_sleep_seconds())


def _wait_for_recaptcha_style_clear(page: Page, logger: logging.Logger, timeout_ms: int = 120_000) -> None:
    frames = page.frames
    for fr in frames:
        url = (fr.url or "").lower()
        if "recaptcha" in url or "hcaptcha" in url:
            logger.warning("Обнаружен iframe проверки — пройдите её в браузере.")
            _pause_with_message_ru(
                "Откройте окно браузера, пройдите проверку человека, затем нажмите Enter здесь."
            )
            try:
                page.wait_for_load_state("networkidle", timeout=timeout_ms)
            except PlaywrightTimeoutError:
                logger.info("Таймаут ожидания networkidle после проверки — продолжаем.")
            return


def _login(page: Page, creds: Credentials, logger: logging.Logger) -> None:
    logger.info("Открываю главную страницу Trade Map.")
    with_exponential_backoff(
        lambda: page.goto(TRADEMAP_BASE_URL, wait_until="domcontentloaded"),
        logger,
        retry_on=(PlaywrightTimeoutError, Exception),
    )
    time.sleep(jitter_sleep_seconds())

    _wait_for_recaptcha_style_clear(page, logger)
    _fill_text_captcha_if_needed(page, logger)

    sign_in = page.locator(SELECTORS["login_link"]).first
    try:
        sign_in.click(timeout=15_000)
    except PlaywrightTimeoutError:
        logger.warning(
            "Не найдена ссылка входа по селектору %r. "
            "Откройте вход вручную в браузере и нажмите Enter в консоли.",
            SELECTORS["login_link"],
        )
        _pause_with_message_ru(
            "Выполните вход на сайте вручную, затем нажмите Enter здесь, чтобы продолжить."
        )
        return

    time.sleep(jitter_sleep_seconds())
    _fill_text_captcha_if_needed(page, logger)

    email_box = page.locator(SELECTORS["email_input"]).first
    password_box = page.locator(SELECTORS["password_input"]).first

    try:
        email_box.wait_for(state="visible", timeout=20_000)
        email_box.fill(creds.email)
        password_box.fill(creds.password)
    except PlaywrightTimeoutError as exc:
        raise RuntimeError(
            "Не удалось найти поля email/пароль. Обновите селекторы в config.yaml "
            "или войдите вручную в открытом окне браузера."
        ) from exc

    time.sleep(jitter_sleep_seconds())

    submit = page.locator(SELECTORS["submit_login"]).first
    try:
        submit.click(timeout=15_000)
    except PlaywrightTimeoutError:
        logger.warning("Кнопка отправки формы не найдена — попробуйте войти вручную.")
        _pause_with_message_ru("Завершите вход в браузере и нажмите Enter здесь.")

    time.sleep(jitter_sleep_seconds())
    _fill_text_captcha_if_needed(page, logger)


def _attach_download_logger(page: Page, logger: logging.Logger, target_dir: Path | None = None) -> None:
    def _on_download(download) -> None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        name = download.suggested_filename or "download.bin"
        dest_dir = target_dir or DATA_RAW
        dest_dir.mkdir(parents=True, exist_ok=True)
        target = dest_dir / f"{ts}_{name}"
        try:
            download.save_as(target)
            logger.info("Файл загрузки сохранён: %s", target)
        except Exception as exc:  # noqa: BLE001
            logger.error("Не удалось сохранить загрузку: %s", exc)

    page.on("download", _on_download)


def _navigate_to_hs_code(page: Page, hs_code: str, logger: logging.Logger) -> bool:
    """Перейти на страницу HS-кода в Trade Map.

    Пытается найти HS-код через поиск или прямой URL.
    Возвращает True если навигация успешна.
    """
    # Попытка прямого URL (Trade Map использует формат productcode в URL)
    hs_period = f"{hs_code[:4]}.{hs_code[4:]}" if len(hs_code) == 6 else hs_code
    direct_url = f"{TRADEMAP_BASE_URL}/Country_Sel.aspx?nvpm={hs_period}"

    logger.info("Навигация к HS %s (%s)...", hs_code, hs_period)

    try:
        page.goto(direct_url, wait_until="domcontentloaded", timeout=30_000)
        time.sleep(jitter_sleep_seconds())
        _fill_text_captcha_if_needed(page, logger)

        # Проверяем, загрузилась ли страница с данными
        if page.locator("table").count() > 0:
            logger.info("Страница HS %s загружена успешно.", hs_code)
            return True
    except (PlaywrightTimeoutError, Exception) as exc:
        logger.warning("Прямой URL не сработал для HS %s: %s", hs_code, exc)

    # Альтернатива: поиск по названию
    hs_info = ALL_CODES.get(hs_code)
    if hs_info:
        search_url = f"{TRADEMAP_BASE_URL}/Search.aspx"
        try:
            page.goto(search_url, wait_until="domcontentloaded", timeout=30_000)
            time.sleep(jitter_sleep_seconds())

            search_input = page.locator('input[type="search"], input[name*="search" i], input[id*="search" i]').first
            if search_input.count() > 0:
                search_input.fill(hs_info.name_en)
                time.sleep(jitter_sleep_seconds())
                # Нажимаем Enter или кнопку поиска
                search_input.press("Enter")
                time.sleep(jitter_sleep_seconds())
                logger.info("Поиск HS %s выполнен, проверьте результат в браузере.", hs_code)
                return True
        except Exception as exc:
            logger.warning("Поиск не удался для HS %s: %s", hs_code, exc)

    return False


def run_scrape_session(creds: Credentials, logger: logging.Logger) -> None:
    """Одиночный режим: вход + ручной экспорт (обратная совместимость)."""
    DATA_RAW.mkdir(parents=True, exist_ok=True)

    headless_env = (os.getenv("TRADEMAP_HEADLESS") or "false").lower()
    headless = headless_env in {"1", "true", "yes"}

    logger.info("Запуск браузера (headless=%s).", headless)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()
        _attach_download_logger(page, logger)

        try:
            _login(page, creds, logger)
            logger.info(
                "После входа откройте нужные отчёты Trade Map, экспортируйте CSV/XLSX. "
                "Файлы из браузера сохраняются в data/raw/. Закончив, нажмите Enter."
            )
            _pause_with_message_ru(
                "Когда закончите выгрузку отчётов в этой сессии браузера, нажмите Enter для завершения."
            )
        finally:
            context.close()
            browser.close()


def run_batch_scrape(
    creds: Credentials,
    logger: logging.Logger,
    codes: list[str] | None = None,
    config_path: str | Path | None = None,
) -> None:
    """Batch-режим: автонавигация по списку HS-кодов.

    Для каждого кода:
    1. Перейти на страницу HS-кода
    2. Экспортировать данные (CSV/XLSX)
    3. Сохранить в data/raw/<hs_code>/

    Примечание: Trade Map может потребовать CAPTCHA для каждого нового запроса.
    В free-плане автоматический экспорт ограничен — скрипт навигирует,
    но экспорт может потребовать ручного подтверждения.
    """
    # Загружаем конфиг
    if config_path is None:
        config_path = PROJECT_ROOT / "config.yaml"

    config = {}
    if Path(config_path).exists():
        with open(config_path, encoding="utf-8") as f:
            config = yaml.safe_load(f) or {}
        logger.info("Конфиг загружен: %s", config_path)

    # Определяем список кодов
    if codes:
        target_codes = codes
    elif "active_codes" in config:
        target_codes = [str(c) for c in config["active_codes"]]
    else:
        target_codes = list(ALL_CODES.keys())[:10]

    logger.info("Batch-режим: %s HS-кодов для выгрузки", len(target_codes))
    for code in target_codes:
        hs_info = ALL_CODES.get(code)
        if hs_info:
            logger.info("  %s — %s (%s)", code, hs_info.name_ru, hs_info.name_en)

    headless = config.get("headless", False)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()

        try:
            _login(page, creds, logger)

            for i, hs_code in enumerate(target_codes, 1):
                logger.info("[%d/%d] Обработка HS %s...", i, len(target_codes), hs_code)

                target_dir = raw_dir_for_hs(hs_code)
                _attach_download_logger(page, logger, target_dir=target_dir)

                success = _navigate_to_hs_code(page, hs_code, logger)

                if success:
                    logger.info(
                        "Страница HS %s загружена. Экспортируйте данные в браузере. "
                        "Файлы сохранятся в data/raw/%s/",
                        hs_code, hs_code,
                    )
                    _pause_with_message_ru(
                        f"[{i}/{len(target_codes)}] Экспортируйте отчёт для HS {hs_code} "
                        f"и нажмите Enter (или Enter для пропуска)."
                    )
                else:
                    logger.warning(
                        "Не удалось автоматически перейти к HS %s. "
                        "Откройте страницу вручную в браузере.",
                        hs_code,
                    )
                    _pause_with_message_ru(
                        f"[{i}/{len(target_codes)}] Откройте HS {hs_code} вручную, "
                        f"экспортируйте и нажмите Enter."
                    )

                # Снимаем обработчик загрузок для следующего кода
                page.remove_listener("download", page._listeners.get("download", [None])[0] if page._listeners.get("download") else lambda d: None)

            logger.info("Batch-режим завершён. Обработайте данные: python run.py all")

        finally:
            context.close()
            browser.close()
