"""Нормализация сырых выгрузок Trade Map в единую таблицу."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import pycountry
from tqdm import tqdm

from src.config import DATA_PROCESSED, DATA_RAW, HS_CODE, YEAR_END, YEAR_START

_CANON_COLS = [
    "year",
    "reporter",
    "reporter_iso3",
    "partner",
    "partner_iso3",
    "flow",
    "quantity",
    "quantity_unit",
    "trade_value_usd",
    "unit_value_usd",
    "hs_code",
    "mirror",
    "source_file",
    "ingested_at",
]


def _norm_key(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower())


_ALIASES: dict[str, str] = {
    "reporter": "reporter",
    "reporters": "reporter",
    "exporter": "reporter",
    "importer": "reporter",
    "country": "reporter",
    "economy": "reporter",
    "partner": "partner",
    "partner countries": "partner",
    "partner country": "partner",
    "year": "year",
    "trade value (us$)": "trade_value_usd",
    "trade value us$": "trade_value_usd",
    "trade value": "trade_value_usd",
    "value (us$)": "trade_value_usd",
    "quantity": "quantity",
    "quantity (kg)": "quantity",
    "qty": "quantity",
    "unit value (us$/kg)": "unit_value_usd",
    "unit value": "unit_value_usd",
    "mirror": "mirror",
    "flow": "flow",
}


def _infer_iso3(name: str | float | None) -> str | None:
    if name is None or (isinstance(name, float) and pd.isna(name)):
        return None
    text = str(name).strip()
    if not text:
        return None
    if len(text) == 3 and text.isalpha():
        try:
            c = pycountry.countries.get(alpha_3=text.upper())
            return c.alpha_3 if c else text.upper()
        except Exception:
            return text.upper()

    try:
        c = pycountry.countries.lookup(text)
        return c.alpha_3
    except LookupError:
        pass

    low = text.lower()
    special = {
        "world": "WLD",
        "eu extra": "EU",
        "extra european union": "EU",
    }
    if low in special:
        return special[low]

    return None


def _rename_columns(df: pd.DataFrame) -> pd.DataFrame:
    mapping: dict[str, str] = {}
    for col in df.columns:
        key = _norm_key(str(col))
        if key in _ALIASES:
            mapping[col] = _ALIASES[key]
            continue
        for alias, target in _ALIASES.items():
            if alias in key:
                mapping[col] = target
                break
    return df.rename(columns=mapping)


def _coerce_flow(df: pd.DataFrame) -> pd.Series:
    if "flow" in df.columns:
        return df["flow"].astype(str)

    cols_lower = {_norm_key(c): c for c in df.columns}
    for hint, val in (
        ("export", "Export"),
        ("import", "Import"),
        ("exports", "Export"),
        ("imports", "Import"),
    ):
        for k, orig in cols_lower.items():
            if hint in k:
                return pd.Series([val] * len(df))
    return pd.Series(["Unknown"] * len(df))


def _read_any_table(path: Path) -> pd.DataFrame:
    suf = path.suffix.lower()
    if suf in {".csv", ".txt"}:
        for enc in ("utf-8-sig", "cp1252", "latin1"):
            try:
                return pd.read_csv(path, encoding=enc)
            except UnicodeDecodeError:
                continue
        return pd.read_csv(path)
    if suf in {".xlsx", ".xls"}:
        return pd.read_excel(path)
    raise ValueError(f"Неподдерживаемое расширение: {path}")


def normalize_frame(df: pd.DataFrame, source_file: str) -> pd.DataFrame:
    out = _rename_columns(df.copy())
    out["flow"] = _coerce_flow(out)

    if "year" in out.columns:
        out["year"] = pd.to_numeric(out["year"], errors="coerce").astype("Int64")
    else:
        out["year"] = pd.NA

    for col in ("trade_value_usd", "quantity", "unit_value_usd"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")

    if "reporter" not in out.columns:
        # иногда только ISO или только название в первой колонке
        first = out.columns[0]
        out["reporter"] = out[first].astype(str)

    if "partner" not in out.columns:
        out["partner"] = "World"

    out["reporter_iso3"] = out["reporter"].map(_infer_iso3)
    out["partner_iso3"] = out["partner"].map(_infer_iso3)

    if "mirror" in out.columns:
        out["mirror"] = out["mirror"].astype(str).str.lower().isin({"1", "true", "yes", "mirror"})
    else:
        low_name = source_file.lower()
        out["mirror"] = "mirror" in low_name or "italy" in low_name

    out["hs_code"] = HS_CODE
    out["quantity_unit"] = out.get("quantity_unit", pd.Series(["kg"] * len(out)))
    out["source_file"] = source_file
    out["ingested_at"] = datetime.now(timezone.utc).isoformat()

    for c in _CANON_COLS:
        if c not in out.columns:
            out[c] = pd.NA

    out = out[_CANON_COLS]
    mask_year = out["year"].notna() & (out["year"] >= YEAR_START) & (out["year"] <= YEAR_END)
    out = out.loc[mask_year].reset_index(drop=True)
    return out


def merge_raw_folder(logger: logging.Logger) -> Path:
    """Читает все табличные файлы из `data/raw`, сохраняет объединённый Parquet."""
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)

    paths = sorted(
        p
        for p in DATA_RAW.iterdir()
        if p.is_file() and p.suffix.lower() in {".csv", ".txt", ".xlsx", ".xls"}
    )
    if not paths:
        raise FileNotFoundError(
            "В папке data/raw нет файлов CSV/XLS/XLSX. "
            "Запустите scrape или скопируйте выгрузки Trade Map вручную."
        )

    frames: list[pd.DataFrame] = []
    for path in tqdm(paths, desc="Обработка raw"):
        try:
            raw = _read_any_table(path)
            frames.append(normalize_frame(raw, source_file=path.name))
            logger.info("Обработан файл: %s (%s строк)", path.name, len(frames[-1]))
        except Exception as exc:  # noqa: BLE001
            logger.error("Не удалось обработать %s: %s", path.name, exc)

    if not frames:
        raise RuntimeError("Не удалось нормализовать ни одного файла из data/raw.")

    merged = pd.concat(frames, ignore_index=True)
    out_path = DATA_PROCESSED / "hs282612_unified.parquet"
    merged.to_parquet(out_path, index=False)
    merged.to_csv(DATA_PROCESSED / "hs282612_unified.csv", index=False)
    logger.info("Сохранено: %s (%s строк)", out_path, len(merged))
    return out_path


def load_processed_parquet() -> pd.DataFrame:
    path = DATA_PROCESSED / "hs282612_unified.parquet"
    if not path.exists():
        raise FileNotFoundError(f"Нет файла {path}. Сначала выполните этап process/demo.")
    return pd.read_parquet(path)
