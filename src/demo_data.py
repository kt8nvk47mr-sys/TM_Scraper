"""
Синтетические данные для проверки пайплайна без доступа к Trade Map.

Не используются как замена реальной статистике — только для демонстрации графиков и отчёта.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import DATA_RAW, YEAR_END, YEAR_START

rng = np.random.default_rng(42)

# ── Базовые наборы стран ──────────────────────────────────────────

_EXPORTERS = [
    ("China", "CHN"),
    ("Norway", "NOR"),
    ("Netherlands", "NLD"),
    ("Germany", "DEU"),
    ("Italy", "ITA"),
]

_IMPORT_MARKETS = [
    ("United States", "USA"),
    ("Germany", "DEU"),
    ("France", "FRA"),
    ("Italy", "ITA"),
    ("Japan", "JPN"),
]

# ── Параметры генерации по HS-кодам ──────────────────────────────

_HS_PARAMS: dict[str, dict] = {
    "260600": {
        "label": "Бокситы",
        "world_base_qty": 120_000_000,
        "world_qty_growth": 2_000_000,
        "world_uv_base": 0.045,
        "world_uv_growth": 0.001,
        "bilateral_base": 30_000_000,
    },
    "281810": {
        "label": "Глинозем",
        "world_base_qty": 80_000_000,
        "world_qty_growth": 1_500_000,
        "world_uv_base": 0.35,
        "world_uv_growth": 0.01,
        "bilateral_base": 20_000_000,
    },
    "282612": {
        "label": "Фторид алюминия",
        "world_base_qty": 80_000,
        "world_qty_growth": 2_500,
        "world_uv_base": 3.2,
        "world_uv_growth": 0.05,
        "bilateral_base": 25_000,
    },
    "282630": {
        "label": "Криолит",
        "world_base_qty": 30_000,
        "world_qty_growth": 800,
        "world_uv_base": 2.8,
        "world_uv_growth": 0.03,
        "bilateral_base": 10_000,
    },
    "271312": {
        "label": "Нефтяной кокс кальцинированный",
        "world_base_qty": 25_000_000,
        "world_qty_growth": 500_000,
        "world_uv_base": 0.25,
        "world_uv_growth": 0.008,
        "bilateral_base": 8_000_000,
    },
    "270810": {
        "label": "Пек каменноугольный",
        "world_base_qty": 12_000_000,
        "world_qty_growth": 300_000,
        "world_uv_base": 0.40,
        "world_uv_growth": 0.012,
        "bilateral_base": 4_000_000,
    },
    "281511": {
        "label": "Каустическая сода",
        "world_base_qty": 35_000_000,
        "world_qty_growth": 600_000,
        "world_uv_base": 0.50,
        "world_uv_growth": 0.015,
        "bilateral_base": 12_000_000,
    },
    "760200": {
        "label": "Алюминиевый лом",
        "world_base_qty": 10_000_000,
        "world_qty_growth": 400_000,
        "world_uv_base": 1.8,
        "world_uv_growth": 0.04,
        "bilateral_base": 3_000_000,
    },
    "760110": {
        "label": "Первичный алюминий",
        "world_base_qty": 40_000_000,
        "world_qty_growth": 800_000,
        "world_uv_base": 2.2,
        "world_uv_growth": 0.06,
        "bilateral_base": 15_000_000,
    },
    "380110": {
        "label": "Искусственный графит",
        "world_base_qty": 1_500_000,
        "world_qty_growth": 50_000,
        "world_uv_base": 1.5,
        "world_uv_growth": 0.02,
        "bilateral_base": 500_000,
    },
}


def _synth_world_series(hs_code: str, params: dict) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for year in range(YEAR_START, YEAR_END + 1):
        base_q = params["world_base_qty"] + (year - YEAR_START) * params["world_qty_growth"] + float(rng.normal(0, params["world_base_qty"] * 0.01))
        uv = params["world_uv_base"] + params["world_uv_growth"] * (year - YEAR_START) + float(rng.normal(0, params["world_uv_base"] * 0.01))
        val = base_q * uv
        rows.append({
            "Reporter": "World", "Partner": "World", "Year": year,
            "Trade Value (US$)": val, "Quantity": base_q,
            "Unit value (US$/kg)": uv, "Flow": "Export",
        })
    return pd.DataFrame(rows)


def _synth_bilateral_exports(hs_code: str, params: dict) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for rep_name, _ in _EXPORTERS:
        for year in range(YEAR_START, YEAR_END + 1):
            for par_name, _ in _IMPORT_MARKETS:
                share = float(rng.uniform(0.02, 0.15))
                base = params["bilateral_base"] + (year - YEAR_START) * (params["bilateral_base"] * 0.03)
                qty = base * share
                uv = params["world_uv_base"] * 0.95 + params["world_uv_growth"] * (year - YEAR_START) + float(rng.normal(0, params["world_uv_base"] * 0.02))
                rows.append({
                    "Reporter": rep_name, "Partner": par_name, "Year": year,
                    "Trade Value (US$)": qty * uv, "Quantity": qty,
                    "Unit value (US$/kg)": uv, "Flow": "Export",
                })
    return pd.DataFrame(rows)


def _synth_mirror(hs_code: str, params: dict) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for year in range(YEAR_START, YEAR_END + 1):
        for partner_name, _ in _IMPORT_MARKETS:
            qty = (params["bilateral_base"] * 0.15) + (year - YEAR_START) * (params["bilateral_base"] * 0.005) + float(rng.normal(0, params["bilateral_base"] * 0.005))
            uv = params["world_uv_base"] + float(rng.normal(0, params["world_uv_base"] * 0.015))
            rows.append({
                "Reporter": "Italy", "Partner": partner_name, "Year": year,
                "Trade Value (US$)": qty * uv, "Quantity": qty,
                "Unit value (US$/kg)": uv, "Flow": "Import", "Mirror": "mirror",
            })
    return pd.DataFrame(rows)


def write_demo_raw(logger: logging.Logger, codes: list[str] | None = None) -> list[Path]:
    """Генерировать синтетические CSV для указанных HS-кодов (или всех по умолчанию)."""
    DATA_RAW.mkdir(parents=True, exist_ok=True)

    target_codes = codes or list(_HS_PARAMS.keys())
    written: list[Path] = []

    for hs_code in target_codes:
        params = _HS_PARAMS.get(hs_code)
        if not params:
            logger.warning("Нет параметров для HS %s, пропуск.", hs_code)
            continue

        hs_dir = DATA_RAW / hs_code
        hs_dir.mkdir(parents=True, exist_ok=True)

        files: list[tuple[str, pd.DataFrame]] = [
            (f"demo_world_export_{hs_code}.csv", _synth_world_series(hs_code, params)),
            (f"demo_bilateral_export_{hs_code}.csv", _synth_bilateral_exports(hs_code, params)),
            (f"demo_mirror_{hs_code}.csv", _synth_mirror(hs_code, params)),
        ]
        for name, df in files:
            path = hs_dir / name
            df.to_csv(path, index=False)
            written.append(path)
            logger.info("Демо-файл HS %s: %s (%s строк)", hs_code, path.name, len(df))

    logger.warning(
        "Используются синтетические данные (демо). Для реальной аналитики выгрузите отчёты с Trade Map."
    )
    return written
