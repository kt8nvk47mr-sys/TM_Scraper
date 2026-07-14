"""
Синтетические данные для проверки пайплайна без доступа к Trade Map.

Не используются как замена реальной статистике — только для демонстрации графиков и отчёта.
"""

from __future__ import annotations

import logging
import numpy as np
import pandas as pd

from src.config import DATA_RAW, YEAR_END, YEAR_START

rng = np.random.default_rng(42)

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


def _synth_world_series() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for year in range(YEAR_START, YEAR_END + 1):
        base_q = 80_000 + (year - YEAR_START) * 2_500 + float(rng.normal(0, 800))
        uv = 3.2 + 0.05 * (year - YEAR_START) + float(rng.normal(0, 0.02))
        val = base_q * uv
        rows.append(
            {
                "Reporter": "World",
                "Partner": "World",
                "Year": year,
                "Trade Value (US$)": val,
                "Quantity": base_q,
                "Unit value (US$/kg)": uv,
                "Flow": "Export",
            }
        )
    return pd.DataFrame(rows)


def _synth_bilateral_exports() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for rep_name, _ in _EXPORTERS:
        for year in range(YEAR_START, YEAR_END + 1):
            for par_name, _ in _IMPORT_MARKETS:
                share = float(rng.uniform(0.02, 0.15))
                base = 25_000 + (year - YEAR_START) * 800
                qty = base * share
                uv = 2.8 + 0.08 * (year - YEAR_START) + float(rng.normal(0, 0.05))
                rows.append(
                    {
                        "Reporter": rep_name,
                        "Partner": par_name,
                        "Year": year,
                        "Trade Value (US$)": qty * uv,
                        "Quantity": qty,
                        "Unit value (US$/kg)": uv,
                        "Flow": "Export",
                    }
                )
    return pd.DataFrame(rows)


def _synth_italy_mirror() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for year in range(YEAR_START, YEAR_END + 1):
        for partner_name, _ in _IMPORT_MARKETS:
            qty = 4_000 + (year - YEAR_START) * 150 + float(rng.normal(0, 120))
            uv = 3.1 + float(rng.normal(0, 0.04))
            rows.append(
                {
                    "Reporter": "Italy",
                    "Partner": partner_name,
                    "Year": year,
                    "Trade Value (US$)": qty * uv,
                    "Quantity": qty,
                    "Unit value (US$/kg)": uv,
                    "Flow": "Import",
                    "Mirror": "mirror",
                }
            )
    return pd.DataFrame(rows)


def write_demo_raw(logger: logging.Logger) -> list[Path]:
    DATA_RAW.mkdir(parents=True, exist_ok=True)
    files: list[tuple[str, pd.DataFrame]] = [
        ("demo_world_export_20260107.csv", _synth_world_series()),
        ("demo_bilateral_export_hs282612.csv", _synth_bilateral_exports()),
        ("demo_italy_mirror_import_hs282612.csv", _synth_italy_mirror()),
    ]
    written: list[Path] = []
    for name, df in files:
        path = DATA_RAW / name
        df.to_csv(path, index=False)
        written.append(path)
        logger.info("Демо-файл записан: %s (%s строк)", path.name, len(df))
    logger.warning(
        "Используются синтетические данные (демо). Для реальной аналитики выгрузите отчёты с Trade Map."
    )
    return written
