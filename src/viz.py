"""Графики, карты и экспорт таблиц для отчёта."""

from __future__ import annotations

import logging

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src.config import OUTPUT_MAPS, OUTPUT_PLOTS, OUTPUT_REPORT, OUTPUT_TABLES, PRODUCT_LABEL_RU, YEAR_END
from src.clean import load_processed_parquet


def _ensure_dirs() -> None:
    for d in (OUTPUT_TABLES, OUTPUT_PLOTS, OUTPUT_MAPS, OUTPUT_REPORT):
        d.mkdir(parents=True, exist_ok=True)


def _valid_iso3(series: pd.Series) -> pd.Series:
    return series.astype(str).str.match(r"^[A-Z]{3}$", na=False)


def _agg_top(df: pd.DataFrame, flow: str, value_col: str, n: int = 10) -> pd.DataFrame:
    sub = df[df["flow"].str.lower().eq(flow.lower())].copy()
    if sub.empty:
        return sub

    rows: list[dict[str, object]] = []
    for (rep, iso, year), g in sub.groupby(["reporter", "reporter_iso3", "year"], dropna=False):
        qty = float(pd.to_numeric(g["quantity"], errors="coerce").fillna(0).sum())
        uv_series = pd.to_numeric(g["unit_value_usd"], errors="coerce")
        wt = pd.to_numeric(g["quantity"], errors="coerce").fillna(0)
        if qty > 0 and (uv_series * wt).sum() != 0:
            uv = float((uv_series.fillna(0) * wt).sum() / qty)
        else:
            uv = float(uv_series.mean()) if len(uv_series) else float("nan")
        rows.append(
            {
                "reporter": rep,
                "reporter_iso3": iso,
                "year": year,
                "quantity": qty,
                "unit_value_usd": uv,
            }
        )

    grp = pd.DataFrame(rows)
    rank_col = value_col if value_col in grp.columns else "quantity"
    latest_year = grp["year"].max()
    top_keys = (
        grp.loc[grp["year"] == latest_year]
        .nlargest(n, rank_col)[["reporter", "reporter_iso3"]]
        .drop_duplicates()
    )
    merged = grp.merge(top_keys, on=["reporter", "reporter_iso3"], how="inner")
    return merged.sort_values(["year", rank_col], ascending=[True, False])


def export_tables(df: pd.DataFrame, logger: logging.Logger) -> None:
    """Таблицы топ экспортёров/импортёров с динамикой."""
    _ensure_dirs()

    q_export = _agg_top(df, "Export", "quantity")
    q_export.to_csv(OUTPUT_TABLES / "top_exporters_quantity_by_year.csv", index=False)

    uv_export = _agg_top(df, "Export", "unit_value_usd")
    uv_export.to_csv(OUTPUT_TABLES / "top_exporters_unit_value_by_year.csv", index=False)

    q_imp = _agg_top(df, "Import", "quantity")
    q_imp.to_csv(OUTPUT_TABLES / "top_importers_quantity_by_year.csv", index=False)

    uv_imp = _agg_top(df, "Import", "unit_value_usd")
    uv_imp.to_csv(OUTPUT_TABLES / "top_importers_unit_value_by_year.csv", index=False)

    mirror = df[df["mirror"] == True].copy()  # noqa: E712
    mirror.to_csv(OUTPUT_TABLES / "italy_mirror_subset.csv", index=False)

    logger.info("Таблицы сохранены в %s", OUTPUT_TABLES)


def plot_world_dynamics(df: pd.DataFrame, logger: logging.Logger) -> None:
    """
    Линейные графики: линии хорошо читаются для годовой динамики объёмов и цен.
    """
    _ensure_dirs()
    world = df[
        df["reporter"].astype(str).str.contains("world", case=False, na=False)
        | df["partner"].astype(str).str.contains("world", case=False, na=False)
    ].copy()
    if world.empty:
        world = (
            df.groupby("year", as_index=False)[["quantity", "unit_value_usd", "trade_value_usd"]]
            .mean(numeric_only=True)
            .dropna(how="all")
        )

    world = world.sort_values("year")
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.12)
    fig.add_trace(
        go.Scatter(x=world["year"], y=world["quantity"], name="Объём (агрегат)", mode="lines+markers"),
        row=1,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=world["year"], y=world["unit_value_usd"], name="Unit value, US$/кг", mode="lines+markers"
        ),
        row=2,
        col=1,
    )
    fig.update_layout(
        title_text=f"{PRODUCT_LABEL_RU}: мировая динамика (по доступным строкам данных)",
        height=720,
        template="plotly_white",
    )
    fig.update_xaxes(title_text="Год", row=2, col=1)

    html_path = OUTPUT_REPORT / "world_dynamics.html"
    fig.write_html(html_path)
    png_path = OUTPUT_PLOTS / "world_dynamics.png"
    try:
        fig.write_image(png_path, scale=2)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Не удалось сохранить PNG (нужен kaleido): %s", exc)

    logger.info("График динамики: %s", html_path)


def map_export_choropleth(df: pd.DataFrame, logger: logging.Logger) -> None:
    """
    Choropleth: наглядно показывает географию экспорта (объём по странам-репортёрам).
    """
    _ensure_dirs()
    exp = df[df["flow"].str.lower().eq("export")].copy()
    exp = exp[_valid_iso3(exp["reporter_iso3"])]
    if exp.empty:
        logger.warning("Нет строк с ISO3 для карты экспорта — пропуск.")
        return

    snap = exp[exp["year"] == YEAR_END].copy()
    if snap.empty:
        snap = exp.copy()

    agg = snap.groupby("reporter_iso3", as_index=False)["quantity"].sum()
    fig = px.choropleth(
        agg,
        locations="reporter_iso3",
        color="quantity",
        locationmode="ISO-3",
        color_continuous_scale="Blues",
        title=f"{PRODUCT_LABEL_RU}: экспорт по странам (объём), срез {YEAR_END}",
    )
    fig.update_layout(template="plotly_white", margin=dict(l=10, r=10, t=60, b=10))
    path = OUTPUT_MAPS / f"choropleth_export_quantity_{YEAR_END}.html"
    fig.write_html(path)
    logger.info("Карта экспорта: %s", path)


def plot_top_exporters_lines(df: pd.DataFrame, logger: logging.Logger) -> None:
    """Small multiples через одну фигуру с цветом по странам — сравнение игроков."""
    _ensure_dirs()
    top_tbl = pd.read_csv(OUTPUT_TABLES / "top_exporters_quantity_by_year.csv")
    if top_tbl.empty:
        logger.warning("Таблица топ экспортёров пуста — пропуск линейного графика.")
        return

    fig = px.line(
        top_tbl,
        x="year",
        y="quantity",
        color="reporter",
        markers=True,
        title=f"{PRODUCT_LABEL_RU}: топ экспортёры по объёму (динамика)",
    )
    fig.update_layout(template="plotly_white")
    html_path = OUTPUT_REPORT / "top_exporters_quantity_lines.html"
    fig.write_html(html_path)
    try:
        fig.write_image(OUTPUT_PLOTS / "top_exporters_quantity_lines.png", scale=2)
    except Exception as exc:  # noqa: BLE001
        logger.warning("PNG для топ экспортёров не сохранён: %s", exc)
    logger.info("График топ экспортёров: %s", html_path)


def plot_partner_prices_for_exporters(df: pd.DataFrame, logger: logging.Logger) -> None:
    """Для крупных экспортёров: кому везут и по какой цене (линии по партнёрам)."""
    _ensure_dirs()
    exp = df[df["flow"].str.lower().eq("export")].copy()
    latest_q = (
        exp[exp["year"] == exp["year"].max()]
        .groupby(["reporter", "partner"], as_index=False)["quantity"]
        .sum()
        .sort_values("quantity", ascending=False)
    )
    if latest_q.empty:
        return

    top_exporters = latest_q["reporter"].drop_duplicates().head(3).tolist()
    sub = exp[exp["reporter"].isin(top_exporters)].copy()
    top_partners = (
        sub.groupby("partner", as_index=False)["quantity"]
        .sum()
        .nlargest(8, "quantity")["partner"]
        .tolist()
    )
    sub = sub[sub["partner"].isin(top_partners)].copy()

    fig = px.line(
        sub,
        x="year",
        y="unit_value_usd",
        color="partner",
        facet_col="reporter",
        markers=True,
        title=f"{PRODUCT_LABEL_RU}: unit value по партнёрам для крупных экспортёров",
    )
    fig.update_layout(template="plotly_white")
    path = OUTPUT_REPORT / "exporter_partner_unit_values.html"
    fig.write_html(path)
    logger.info("График цен по партнёрам: %s", path)


def plot_italy_mirror(df: pd.DataFrame, logger: logging.Logger) -> None:
    """Италия / mirror: отдельный ряд с явной пометкой в заголовке."""
    _ensure_dirs()
    it = df[(df["mirror"] == True) & (df["reporter"].astype(str).str.contains("Italy", case=False, na=False))]  # noqa: E712
    if it.empty:
        logger.warning("Подмножество Italy mirror пусто.")
        return

    fig = px.line(
        it,
        x="year",
        y="unit_value_usd",
        color="partner",
        markers=True,
        title=f"{PRODUCT_LABEL_RU}: Италия — mirror data, unit value по партнёрам",
    )
    fig.update_layout(template="plotly_white")
    path = OUTPUT_MAPS / "italy_mirror_unit_values.html"
    fig.write_html(path)
    logger.info("Italy mirror: %s", path)


def write_index_html(logger: logging.Logger) -> None:
    """Простая HTML-страница-оглавление для непрограммиста."""
    _ensure_dirs()
    items = [
        ("world_dynamics.html", "Мировая динамика объёмов и unit value"),
        ("top_exporters_quantity_lines.html", "Топ экспортёры по объёму"),
        ("exporter_partner_unit_values.html", "Цены по партнёрам (экспортёры)"),
    ]
    maps = [
        (f"choropleth_export_quantity_{YEAR_END}.html", "Карта экспорта по странам"),
        ("italy_mirror_unit_values.html", "Италия — mirror"),
    ]

    body = "<h1>Отчёт Trade Map — HS 282612</h1><p>Откройте нужный файл в браузере.</p>"
    body += "<h2>Графики</h2><ul>"
    for href, title in items:
        body += f'<li><a href="{href}">{title}</a></li>'
    body += "</ul><h2>Карты</h2><ul>"
    for href, title in maps:
        body += f'<li><a href="../maps/{href}">{title}</a></li>'
    body += "</ul>"

    idx = OUTPUT_REPORT / "index.html"
    idx.write_text(
        "<!DOCTYPE html><html lang='ru'><meta charset='utf-8'>" + body + "</html>",
        encoding="utf-8",
    )
    logger.info("Оглавление отчёта: %s", idx)


def build_all(logger: logging.Logger) -> None:
    """Строит таблицы, графики и карты из `data/processed/hs282612_unified.parquet`."""
    df = load_processed_parquet()
    export_tables(df, logger)
    plot_world_dynamics(df, logger)
    map_export_choropleth(df, logger)
    plot_top_exporters_lines(df, logger)
    plot_partner_prices_for_exporters(df, logger)
    plot_italy_mirror(df, logger)
    write_index_html(logger)
