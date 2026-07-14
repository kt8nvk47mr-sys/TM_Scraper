"""Нормализация сырых выгрузок Trade Map в единую таблицу.

Поддерживает несколько HS-кодов: raw-файлы группируются по поддиректориям,
каждый код даёт отдельный Parquet-файл.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import pycountry
from tqdm import tqdm

from src.config import DATA_PROCESSED, DATA_RAW, YEAR_END, YEAR_START, processed_dir_for_hs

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


def normalize_frame(df: pd.DataFrame, source_file: str, hs_code: str) -> pd.DataFrame:
    """Нормализовать DataFrame с указанным HS-кодом."""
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

    out["hs_code"] = hs_code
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


def _detect_hs_code_from_path(path: Path) -> str | None:
    """Попытка определить HS-код из имени директории или файла."""
    # Проверяем родительскую директорию
    parent_name = path.parent.name
    if parent_name.isdigit() and len(parent_name) == 6:
        return parent_name
    # Ищем 6-значное число в имени файла
    match = re.search(r"(\d{6})", path.stem)
    if match:
        return match.group(1)
    return None


def merge_raw_folder(
    logger: logging.Logger,
    hs_code: str | None = None,
    raw_dir: Path | None = None,
) -> Path | None:
    """Читает все табличные файлы из raw-директории, сохраняет Parquet.

    Если hs_code указан — обрабатывает поддиректорию data/raw/<hs_code>/.
    Если hs_code=None — обрабатывает data/raw/ (режим обратной совместимости).
    """
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)

    if raw_dir is None:
        raw_dir = DATA_RAW / hs_code if hs_code else DATA_RAW

    if not raw_dir.exists():
        logger.warning("Директория %s не существует, пропуск.", raw_dir)
        return None

    paths = sorted(
        p
        for p in raw_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".csv", ".txt", ".xlsx", ".xls"}
    )
    if not paths:
        logger.warning("В %s нет файлов CSV/XLS/XLSX, пропуск.", raw_dir)
        return None

    frames: list[pd.DataFrame] = []
    for path in tqdm(paths, desc=f"Обработка raw ({hs_code or 'root'})"):
        detected_code = hs_code or _detect_hs_code_from_path(path) or "282612"
        try:
            raw = _read_any_table(path)
            frames.append(normalize_frame(raw, source_file=path.name, hs_code=detected_code))
            logger.info("Обработан файл: %s (%s строк, HS %s)", path.name, len(frames[-1]), detected_code)
        except Exception as exc:  # noqa: BLE001
            logger.error("Не удалось обработать %s: %s", path.name, exc)

    if not frames:
        return None

    merged = pd.concat(frames, ignore_index=True)
    code_label = hs_code or "282612"
    out_path = DATA_PROCESSED / f"hs{code_label}_unified.parquet"
    merged.to_parquet(out_path, index=False)
    merged.to_csv(DATA_PROCESSED / f"hs{code_label}_unified.csv", index=False)
    logger.info("Сохранено: %s (%s строк)", out_path, len(merged))
    return out_path


def merge_all_codes(
    logger: logging.Logger,
    codes: list[str] | None = None,
) -> dict[str, Path]:
    """Обработать raw-файлы для нескольких HS-кодов.

    Возвращает {hs_code: путь_к_parquet}.
    """
    if codes is None:
        # Режим обратной совместимости: один корневой raw-директории
        result = merge_raw_folder(logger)
        return {"282612": result} if result else {}

    results: dict[str, Path] = {}
    for code in codes:
        raw_dir = DATA_RAW / code
        result = merge_raw_folder(logger, hs_code=code, raw_dir=raw_dir)
        if result:
            results[code] = result

    # Также проверяем корень на случай, если файлы не в поддиректориях
    root_result = merge_raw_folder(logger)
    if root_result:
        results.setdefault("282612", root_result)

    return results


def load_processed_parquet(hs_code: str | None = None) -> pd.DataFrame:
    """Загрузить обработанные данные для HS-кода.

    Если hs_code=None — обратная совместимость: ищет hs282612_unified.parquet.
    """
    if hs_code:
        path = DATA_PROCESSED / f"hs{hs_code}_unified.parquet"
    else:
        path = DATA_PROCESSED / "hs282612_unified.parquet"
    if not path.exists():
        raise FileNotFoundError(f"Нет файла {path}. Сначала выполните этап process/demo.")
    return pd.read_parquet(path)


def load_all_processed(logger: logging.Logger) -> pd.DataFrame:
    """Загрузить и объединить данные по всем доступным HS-кодам."""
    parquets = sorted(DATA_PROCESSED.glob("hs*_unified.parquet"))
    if not parquets:
        raise FileNotFoundError("Нет обработанных данных. Выполните process.")
    frames = [pd.read_parquet(p) for p in parquets]
    merged = pd.concat(frames, ignore_index=True)
    logger.info("Загружено %s кодов, %s строк суммарно", len(parquets), len(merged))
    return merged
