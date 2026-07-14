"""Загрузка учётных данных из окружения."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Credentials:
    email: str
    password: str


def load_credentials(project_root_env_path: str | None = None) -> Credentials:
    """
    Читает TRADEMAP_EMAIL и TRADEMAP_PASSWORD из `.env` в корне проекта.
    """
    if project_root_env_path:
        load_dotenv(project_root_env_path)
    else:
        load_dotenv()

    email = (os.getenv("TRADEMAP_EMAIL") or "").strip()
    password = (os.getenv("TRADEMAP_PASSWORD") or "").strip()

    if not email or not password:
        raise RuntimeError(
            "Не заданы TRADEMAP_EMAIL или TRADEMAP_PASSWORD. "
            "Скопируйте `.env.example` в `.env` и заполните данные аккаунта Trade Map."
        )

    return Credentials(email=email, password=password)
