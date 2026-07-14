"""
Автоматизация Trade Map через Playwright.

Селекторы интерфейса могут меняться — при сбоях обновите `src/config.py` или
выполните выгрузку вручную в браузере; файлы из папки загрузок можно положить в `data/raw/`.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime
from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from src.auth import Credentials
from src.config import (
    DATA_RAW,
    HS_CODE,
    SELECTORS,
    TRADEMAP_BASE_URL,
    jitter_sleep_seconds,
)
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
            "Не удалось найти поля email/пароль. Обновите селекторы в src/config.py "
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


def _attach_download_logger(page: Page, logger: logging.Logger) -> None:
    def _on_download(download) -> None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        name = download.suggested_filename or "download.bin"
        target = DATA_RAW / f"{ts}_{name}"
        try:
            download.save_as(target)
            logger.info("Файл загрузки сохранён: %s", target)
        except Exception as exc:  # noqa: BLE001
            logger.error("Не удалось сохранить загрузку: %s", exc)

    page.on("download", _on_download)


def run_scrape_session(creds: Credentials, logger: logging.Logger) -> None:
    """
    Запускает браузер, выполняет вход и оставляет сессию для ручного/полуавтоматического экспорта.

    Полностью автоматический сценарий по каждому отчёту зависит от актуального DOM Trade Map;
    при изменении сайта корректируйте селекторы или выгружайте отчёты вручную — файлы
    попадут в `data/raw/` через обработчик загрузок либо их можно скопировать сюда вручную.
    """
    DATA_RAW.mkdir(parents=True, exist_ok=True)

    headless_env = (os.getenv("TRADEMAP_HEADLESS") or "false").lower()
    headless = headless_env in {"1", "true", "yes"}

    logger.info("Запуск браузера (headless=%s). Для CAPTCHA рекомендуется headless=false.", headless)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()
        _attach_download_logger(page, logger)

        try:
            _login(page, creds, logger)
            logger.info(
                "После входа откройте нужные отчёты Trade Map для HS %s, экспортируйте CSV/XLSX. "
                "Файлы из браузера сохраняются в data/raw/. Закончив выгрузки, нажмите Enter.",
                HS_CODE,
            )
            _pause_with_message_ru(
                "Когда закончите выгрузку отчётов в этой сессии браузера, нажмите Enter для завершения."
            )
        finally:
            context.close()
            browser.close()
