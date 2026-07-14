"""Графики, карты и экспорт таблиц для отчёта.

Поддерживает режим одного HS-кода (обратная совместимость) и
мульти-кодовой режим с сравнительными графиками.
"""

from __future__ import annotations

import logging

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src.config import OUTPUT_MAPS, OUTPUT_PLOTS, OUTPUT_REPORT, OUTPUT_TABLES, YEAR_END
from src.clean import load_processed_parquet
from src.hs_codes import ALL_CODES


def _ensure_dirs() -> None:
    for d in (OUTPUT_TABLES, OUTPUT_PLOTS, OUTPUT_MAPS, OUTPUT_REPORT):
        d.mkdir(parents=True, exist_ok=True)


def _valid_iso3(series: pd.Series) -> pd.Series:
    return series.astype(str).str.match(r"^[A-Z]{3}$", na=False)


def _product_label(hs_code: str) -> str:
    hs = ALL_CODES.get(hs_code)
    if hs:
        return f"{hs.name_ru} (HS {hs_code})"
    return f"HS {hs_code}"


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


def export_tables(df: pd.DataFrame, logger: logging.Logger, hs_code: str = "282612") -> None:
    """Таблицы топ экспортёров/импортёров с динамикой."""
    _ensure_dirs()
    label = _product_label(hs_code)
    prefix = f"hs{hs_code}_" if hs_code != "282612" else ""

    q_export = _agg_top(df, "Export", "quantity")
    q_export.to_csv(OUTPUT_TABLES / f"{prefix}top_exporters_quantity_by_year.csv", index=False)

    uv_export = _agg_top(df, "Export", "unit_value_usd")
    uv_export.to_csv(OUTPUT_TABLES / f"{prefix}top_exporters_unit_value_by_year.csv", index=False)

    q_imp = _agg_top(df, "Import", "quantity")
    q_imp.to_csv(OUTPUT_TABLES / f"{prefix}top_importers_quantity_by_year.csv", index=False)

    uv_imp = _agg_top(df, "Import", "unit_value_usd")
    uv_imp.to_csv(OUTPUT_TABLES / f"{prefix}top_importers_unit_value_by_year.csv", index=False)

    mirror = df[df["mirror"] == True].copy()  # noqa: E712
    if not mirror.empty:
        mirror.to_csv(OUTPUT_TABLES / f"{prefix}mirror_subset.csv", index=False)

    logger.info("Таблицы для HS %s сохранены в %s", hs_code, OUTPUT_TABLES)


def plot_world_dynamics(df: pd.DataFrame, logger: logging.Logger, hs_code: str = "282612") -> None:
    """Линейные графики мировой динамики."""
    _ensure_dirs()
    label = _product_label(hs_code)
    prefix = f"hs{hs_code}_" if hs_code != "282612" else ""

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
        row=1, col=1,
    )
    fig.add_trace(
        go.Scatter(x=world["year"], y=world["unit_value_usd"], name="Unit value, US$/кг", mode="lines+markers"),
        row=2, col=1,
    )
    fig.update_layout(
        title_text=f"{label}: мировая динамика (по доступным строкам данных)",
        height=720, template="plotly_white",
    )
    fig.update_xaxes(title_text="Год", row=2, col=1)

    html_path = OUTPUT_REPORT / f"{prefix}world_dynamics.html"
    fig.write_html(html_path)
    try:
        fig.write_image(OUTPUT_PLOTS / f"{prefix}world_dynamics.png", scale=2)
    except Exception as exc:  # noqa: BLE001
        logger.warning("PNG не сохранён (нужен kaleido): %s", exc)
    logger.info("График динамики HS %s: %s", hs_code, html_path)


def map_export_choropleth(df: pd.DataFrame, logger: logging.Logger, hs_code: str = "282612") -> None:
    """Choropleth-карта экспорта."""
    _ensure_dirs()
    label = _product_label(hs_code)
    prefix = f"hs{hs_code}_" if hs_code != "282612" else ""

    exp = df[df["flow"].str.lower().eq("export")].copy()
    exp = exp[_valid_iso3(exp["reporter_iso3"])]
    if exp.empty:
        logger.warning("Нет строк с ISO3 для карты экспорта HS %s — пропуск.", hs_code)
        return

    snap = exp[exp["year"] == YEAR_END].copy()
    if snap.empty:
        snap = exp.copy()

    agg = snap.groupby("reporter_iso3", as_index=False)["quantity"].sum()
    fig = px.choropleth(
        agg, locations="reporter_iso3", color="quantity", locationmode="ISO-3",
        color_continuous_scale="Blues",
        title=f"{label}: экспорт по странам (объём), срез {YEAR_END}",
    )
    fig.update_layout(template="plotly_white", margin=dict(l=10, r=10, t=60, b=10))
    path = OUTPUT_MAPS / f"{prefix}choropleth_export_quantity_{YEAR_END}.html"
    fig.write_html(path)
    logger.info("Карта экспорта HS %s: %s", hs_code, path)


def plot_top_exporters_lines(df: pd.DataFrame, logger: logging.Logger, hs_code: str = "282612") -> None:
    """Линейный график топ экспортёров."""
    _ensure_dirs()
    label = _product_label(hs_code)
    prefix = f"hs{hs_code}_" if hs_code != "282612" else ""

    top_tbl_path = OUTPUT_TABLES / f"{prefix}top_exporters_quantity_by_year.csv"
    if not top_tbl_path.exists():
        return
    top_tbl = pd.read_csv(top_tbl_path)
    if top_tbl.empty:
        return

    fig = px.line(
        top_tbl, x="year", y="quantity", color="reporter", markers=True,
        title=f"{label}: топ экспортёры по объёму (динамика)",
    )
    fig.update_layout(template="plotly_white")
    html_path = OUTPUT_REPORT / f"{prefix}top_exporters_quantity_lines.html"
    fig.write_html(html_path)
    try:
        fig.write_image(OUTPUT_PLOTS / f"{prefix}top_exporters_quantity_lines.png", scale=2)
    except Exception as exc:  # noqa: BLE001
        logger.warning("PNG не сохранён: %s", exc)
    logger.info("График топ экспортёров HS %s: %s", hs_code, html_path)


def plot_partner_prices_for_exporters(df: pd.DataFrame, logger: logging.Logger, hs_code: str = "282612") -> None:
    """Unit value по партнёрам для крупных экспортёров."""
    _ensure_dirs()
    label = _product_label(hs_code)
    prefix = f"hs{hs_code}_" if hs_code != "282612" else ""

    exp = df[df["flow"].str.lower().eq("export")].copy()
    latest_q = (
        exp[exp["year"] == exp["year"].max()]
        .groupby(["reporter", "partner"], as_index=False)["quantity"]
        .sum().sort_values("quantity", ascending=False)
    )
    if latest_q.empty:
        return

    top_exporters = latest_q["reporter"].drop_duplicates().head(3).tolist()
    sub = exp[exp["reporter"].isin(top_exporters)].copy()
    top_partners = (
        sub.groupby("partner", as_index=False)["quantity"]
        .sum().nlargest(8, "quantity")["partner"].tolist()
    )
    sub = sub[sub["partner"].isin(top_partners)].copy()

    fig = px.line(
        sub, x="year", y="unit_value_usd", color="partner", facet_col="reporter", markers=True,
        title=f"{label}: unit value по партнёрам для крупных экспортёров",
    )
    fig.update_layout(template="plotly_white")
    path = OUTPUT_REPORT / f"{prefix}exporter_partner_unit_values.html"
    fig.write_html(path)
    logger.info("График цен по партнёрам HS %s: %s", hs_code, path)


def plot_italy_mirror(df: pd.DataFrame, logger: logging.Logger, hs_code: str = "282612") -> None:
    """Зеркальные данные Италии."""
    _ensure_dirs()
    label = _product_label(hs_code)
    prefix = f"hs{hs_code}_" if hs_code != "282612" else ""

    it = df[(df["mirror"] == True) & (df["reporter"].astype(str).str.contains("Italy", case=False, na=False))]  # noqa: E712
    if it.empty:
        logger.warning("Подмножество mirror пусто для HS %s.", hs_code)
        return

    fig = px.line(
        it, x="year", y="unit_value_usd", color="partner", markers=True,
        title=f"{label}: mirror data, unit value по партнёрам",
    )
    fig.update_layout(template="plotly_white")
    path = OUTPUT_MAPS / f"{prefix}mirror_unit_values.html"
    fig.write_html(path)
    logger.info("Mirror HS %s: %s", hs_code, path)


# ── Сравнительные графики (мульти-кодовой режим) ───────────────────


def plot_code_comparison_dynamics(
    frames: dict[str, pd.DataFrame], logger: logging.Logger
) -> None:
    """Сравнение динамики unit value по нескольким HS-кодам на одном графике."""
    _ensure_dirs()
    traces = []
    for code, df in frames.items():
        label = _product_label(code)
        world = df[
            df["reporter"].astype(str).str.contains("world", case=False, na=False)
            | df["partner"].astype(str).str.contains("world", case=False, na=False)
        ].copy()
        if world.empty:
            world = df.groupby("year", as_index=False)["unit_value_usd"].mean(numeric_only=True)
        world = world.sort_values("year")
        if not world.empty:
            traces.append(go.Scatter(
                x=world["year"], y=world["unit_value_usd"],
                name=label, mode="lines+markers",
            ))

    if not traces:
        logger.warning("Нет данных для сравнения кодов.")
        return

    fig = go.Figure(data=traces)
    fig.update_layout(
        title="Сравнение unit value (US$/кг) по HS-кодам алюминиевого производства",
        xaxis_title="Год", yaxis_title="Unit value, US$/кг",
        template="plotly_white", height=600,
    )
    path = OUTPUT_REPORT / "code_comparison_unit_value.html"
    fig.write_html(path)
    logger.info("Сравнительный график: %s", path)


def plot_code_comparison_quantity(
    frames: dict[str, pd.DataFrame], logger: logging.Logger
) -> None:
    """Сравнение объёмов экспорта по HS-кодам."""
    _ensure_dirs()
    traces = []
    for code, df in frames.items():
        label = _product_label(code)
        world = df[
            df["reporter"].astype(str).str.contains("world", case=False, na=False)
            | df["partner"].astype(str).str.contains("world", case=False, na=False)
        ].copy()
        if world.empty:
            world = df.groupby("year", as_index=False)["quantity"].sum(numeric_only=True)
        world = world.sort_values("year")
        if not world.empty:
            traces.append(go.Scatter(
                x=world["year"], y=world["quantity"],
                name=label, mode="lines+markers",
            ))

    if not traces:
        return

    fig = go.Figure(data=traces)
    fig.update_layout(
        title="Сравнение объёмов экспорта по HS-кодам",
        xaxis_title="Год", yaxis_title="Количество (кг)",
        template="plotly_white", height=600,
    )
    path = OUTPUT_REPORT / "code_comparison_quantity.html"
    fig.write_html(path)
    logger.info("Сравнительный график объёмов: %s", path)


# ── Расширенная аналитика ─────────────────────────────────────────


def plot_trade_balance(df: pd.DataFrame, logger: logging.Logger, hs_code: str = "282612") -> None:
    """Торговый баланс: экспорт vs импорт по годам."""
    _ensure_dirs()
    label = _product_label(hs_code)
    prefix = f"hs{hs_code}_" if hs_code != "282612" else ""

    agg = df.groupby(["year", "flow"], as_index=False).agg(
        quantity=("quantity", "sum"),
        trade_value=("trade_value_usd", "sum"),
    )
    if agg.empty:
        return

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.12,
                        subplot_titles=("Объём (кг)", "Стоимость (US$)"))

    for flow, color in [("Export", "#2196F3"), ("Import", "#FF5722")]:
        sub = agg[agg["flow"].str.lower() == flow.lower()]
        fig.add_trace(go.Scatter(
            x=sub["year"], y=sub["quantity"], name=f"{flow} (кг)",
            line=dict(color=color), mode="lines+markers",
        ), row=1, col=1)
        fig.add_trace(go.Scatter(
            x=sub["year"], y=sub["trade_value"], name=f"{flow} (US$)",
            line=dict(color=color, dash="dash"), mode="lines+markers",
        ), row=2, col=1)

    fig.update_layout(
        title_text=f"{label}: торговый баланс (экспорт vs импорт)",
        height=700, template="plotly_white",
    )
    path = OUTPUT_REPORT / f"{prefix}trade_balance.html"
    fig.write_html(path)
    logger.info("Торговый баланс HS %s: %s", hs_code, path)


def plot_market_concentration(df: pd.DataFrame, logger: logging.Logger, hs_code: str = "282612") -> None:
    """Концентрация рынка: доля топ-5 стран-экспортёров по годам."""
    _ensure_dirs()
    label = _product_label(hs_code)
    prefix = f"hs{hs_code}_" if hs_code != "282612" else ""

    exp = df[df["flow"].str.lower().eq("export")].copy()
    if exp.empty:
        return

    yearly_shares: list[dict] = []
    for year, grp in exp.groupby("year"):
        total = grp["quantity"].sum()
        if total <= 0:
            continue
        top5 = (
            grp.groupby("reporter", as_index=False)["quantity"].sum()
            .nlargest(5, "quantity")
        )
        top5["share"] = top5["quantity"] / total * 100
        top5["year"] = year
        top5["cumulative"] = top5["share"].cumsum()
        yearly_shares.append(top5)

    if not yearly_shares:
        return

    all_shares = pd.concat(yearly_shares, ignore_index=True)

    fig = px.area(
        all_shares, x="year", y="share", color="reporter",
        title=f"{label}: доля топ-5 стран-экспортёров (%)",
    )
    fig.update_layout(template="plotly_white", height=500, yaxis_title="Доля, %")
    path = OUTPUT_REPORT / f"{prefix}market_concentration.html"
    fig.write_html(path)
    logger.info("Концентрация рынка HS %s: %s", hs_code, path)


def plot_top_partners_heatmap(df: pd.DataFrame, logger: logging.Logger, hs_code: str = "282612") -> None:
    """Тепловая карта: топ-партнёры по странам-экспортёрам (последний год)."""
    _ensure_dirs()
    label = _product_label(hs_code)
    prefix = f"hs{hs_code}_" if hs_code != "282612" else ""

    exp = df[df["flow"].str.lower().eq("export")].copy()
    if exp.empty:
        return

    latest_year = exp["year"].max()
    snap = exp[exp["year"] == latest_year].copy()

    pivot = snap.pivot_table(
        index="reporter", columns="partner", values="quantity",
        aggfunc="sum", fill_value=0,
    )
    if pivot.shape[0] < 2 or pivot.shape[1] < 2:
        return

    # Берём топ-10 по каждому измерению
    top_rows = pivot.sum(axis=1).nlargest(10).index
    top_cols = pivot.sum(axis=0).nlargest(10).index
    pivot = pivot.loc[top_rows, top_cols]

    fig = px.imshow(
        pivot, labels=dict(x="Партнёры (импортёры)", y="Экспортёры", color="Количество (кг)"),
        title=f"{label}: тепловая карта экспортёров × партнёры ({latest_year})",
        aspect="auto",
    )
    fig.update_layout(template="plotly_white", height=600)
    path = OUTPUT_REPORT / f"{prefix}partners_heatmap.html"
    fig.write_html(path)
    logger.info("Тепловая карта HS %s: %s", hs_code, path)


def plot_price_trend_by_top_countries(df: pd.DataFrame, logger: logging.Logger, hs_code: str = "282612") -> None:
    """Динамика цен по топ-5 странам-экспортёрам (взвешенная по объёму)."""
    _ensure_dirs()
    label = _product_label(hs_code)
    prefix = f"hs{hs_code}_" if hs_code != "282612" else ""

    exp = df[df["flow"].str.lower().eq("export")].copy()
    if exp.empty:
        return

    latest_year = exp["year"].max()
    top5 = (
        exp[exp["year"] == latest_year]
        .groupby("reporter")["quantity"].sum()
        .nlargest(5).index.tolist()
    )
    sub = exp[exp["reporter"].isin(top5)].copy()

    # Взвешенная unit value
    weighted = sub.groupby(["reporter", "year"]).apply(
        lambda g: pd.Series({
            "weighted_uv": (g["unit_value_usd"].fillna(0) * g["quantity"].fillna(0)).sum()
                           / max(g["quantity"].fillna(0).sum(), 1),
            "quantity": g["quantity"].sum(),
        }),
        include_groups=False,
    ).reset_index()

    fig = px.line(
        weighted, x="year", y="weighted_uv", color="reporter",
        markers=True, title=f"{label}: взвешенная unit value по топ-5 экспортёрам",
    )
    fig.update_layout(template="plotly_white", yaxis_title="Unit value (US$/кг)")
    path = OUTPUT_REPORT / f"{prefix}price_trend_top_countries.html"
    fig.write_html(path)
    logger.info("Ценовой тренд HS %s: %s", hs_code, path)


def export_summary_table(df: pd.DataFrame, logger: logging.Logger, hs_code: str = "282612") -> None:
    """Сводная таблица: ключевые метрики по коду."""
    _ensure_dirs()
    prefix = f"hs{hs_code}_" if hs_code != "282612" else ""

    latest_year = df["year"].max()

    summary_rows: list[dict] = []
    for flow in ["Export", "Import"]:
        sub = df[df["flow"].str.lower() == flow.lower()]
        if sub.empty:
            continue
        total_qty = sub["quantity"].sum()
        total_val = sub["trade_value_usd"].sum()
        avg_uv = (sub["unit_value_usd"].fillna(0) * sub["quantity"].fillna(0)).sum() / max(total_qty, 1)
        top_country = sub.groupby("reporter")["quantity"].sum().idxmax() if not sub.empty else "N/A"
        n_countries = sub["reporter"].nunique()

        summary_rows.append({
            "HS code": hs_code,
            "Flow": flow,
            "Year": latest_year,
            "Total quantity (kg)": f"{total_qty:,.0f}",
            "Total value (US$)": f"{total_val:,.0f}",
            "Avg unit value (US$/kg)": f"{avg_uv:.4f}",
            "Top country": top_country,
            "Number of countries": n_countries,
        })

    if summary_rows:
        summary = pd.DataFrame(summary_rows)
        path = OUTPUT_TABLES / f"{prefix}summary.csv"
        summary.to_csv(path, index=False)
        logger.info("Сводная таблица HS %s: %s", hs_code, path)


def write_index_html(logger: logging.Logger, codes: list[str] | None = None) -> None:
    """HTML-оглавление для непрограммиста."""
    _ensure_dirs()
    items = []
    maps = []

    target_codes = codes or ["282612"]

    # Сравнительные графики (если несколько кодов)
    comparison = []
    if len(target_codes) > 1:
        comparison = [
            ("code_comparison_unit_value.html", "Сравнение: unit value по кодам"),
            ("code_comparison_quantity.html", "Сравнение: объёмы по кодам"),
        ]

    body = "<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'>"
    body += "<style>body{font-family:system-ui,sans-serif;max-width:1100px;margin:0 auto;padding:20px}"
    body += "h1{color:#1565c0}h2{color:#333;border-bottom:1px solid #ddd;padding-bottom:6px}"
    body += "a{color:#1976d2;text-decoration:none}a:hover{text-decoration:underline}"
    body += ".section{margin-bottom:24px}.code-group{background:#f5f5f5;padding:12px;border-radius:6px;margin:8px 0}"
    body += ".badge{display:inline-block;background:#1976d2;color:#fff;padding:2px 8px;border-radius:3px;font-size:0.8em;margin-left:6px}"
    body += "</style></head><body>"
    body += "<h1>Отчёт Trade Map — Алюминиевое производство</h1>"
    body += "<p>Аналитика снабжения сырьем для производства алюминия. Откройте нужный файл в браузере.</p>"

    if comparison:
        body += '<div class="section"><h2>Сравнение по кодам</h2><ul>'
        for href, title in comparison:
            body += f'<li><a href="{href}">{title}</a></li>'
        body += "</ul></div>"

    for code in target_codes:
        prefix = f"hs{code}_" if code != "282612" else ""
        label = _product_label(code)
        body += f'<div class="section"><h2>{label} <span class="badge">HS {code}</span></h2><ul>'
        body += f'<li><a href="{prefix}world_dynamics.html">Мировая динамика</a></li>'
        body += f'<li><a href="{prefix}top_exporters_quantity_lines.html">Топ экспортёры по объёму</a></li>'
        body += f'<li><a href="{prefix}exporter_partner_unit_values.html">Цены по партнёрам</a></li>'
        body += f'<li><a href="{prefix}trade_balance.html">Торговый баланс</a></li>'
        body += f'<li><a href="{prefix}market_concentration.html">Концентрация рынка</a></li>'
        body += f'<li><a href="{prefix}partners_heatmap.html">Тепловая карта экспортёров</a></li>'
        body += f'<li><a href="{prefix}price_trend_top_countries.html">Ценовой тренд по странам</a></li>'
        body += f'</ul><p>Карты: '
        body += f'<a href="../maps/{prefix}choropleth_export_quantity_{YEAR_END}.html">Карта экспорта</a>'
        if code == "282612":
            body += f' | <a href="../maps/{prefix}mirror_unit_values.html">Mirror (Италия)</a>'
        body += "</p></div>"

    body += "</body></html>"

    idx = OUTPUT_REPORT / "index.html"
    idx.write_text(
        "<!DOCTYPE html><html lang='ru'><meta charset='utf-8'>" + body + "</html>",
        encoding="utf-8",
    )
    logger.info("Оглавление отчёта: %s", idx)


# ── Точка входа ────────────────────────────────────────────────────


def build_all(logger: logging.Logger) -> None:
    """Построить таблицы, графики и карты (режим одного HS-кода, обратная совместимость)."""
    df = load_processed_parquet()
    export_tables(df, logger)
    plot_world_dynamics(df, logger)
    map_export_choropleth(df, logger)
    plot_top_exporters_lines(df, logger)
    plot_partner_prices_for_exporters(df, logger)
    plot_italy_mirror(df, logger)
    plot_trade_balance(df, logger)
    plot_market_concentration(df, logger)
    plot_top_partners_heatmap(df, logger)
    plot_price_trend_by_top_countries(df, logger)
    export_summary_table(df, logger)
    write_index_html(logger)


def build_all_multi(
    logger: logging.Logger,
    codes: list[str] | None = None,
) -> None:
    """Построить визуализации для нескольких HS-кодов + сравнительные графики."""
    from src.clean import load_all_processed

    frames: dict[str, pd.DataFrame] = {}
    all_dfs: list[pd.DataFrame] = []

    for code in codes or ["282612"]:
        try:
            df = load_processed_parquet(code)
            frames[code] = df
            all_dfs.append(df)
        except FileNotFoundError:
            logger.warning("Нет данных для HS %s, пропуск.", code)

    if not frames:
        logger.error("Нет обработанных данных ни для одного HS-кода.")
        return

    # Графики по каждому коду
    for code, df in frames.items():
        export_tables(df, logger, hs_code=code)
        plot_world_dynamics(df, logger, hs_code=code)
        map_export_choropleth(df, logger, hs_code=code)
        plot_top_exporters_lines(df, logger, hs_code=code)
        plot_partner_prices_for_exporters(df, logger, hs_code=code)
        plot_italy_mirror(df, logger, hs_code=code)
        plot_trade_balance(df, logger, hs_code=code)
        plot_market_concentration(df, logger, hs_code=code)
        plot_top_partners_heatmap(df, logger, hs_code=code)
        plot_price_trend_by_top_countries(df, logger, hs_code=code)
        export_summary_table(df, logger, hs_code=code)

    # Сравнительные графики
    if len(frames) > 1:
        plot_code_comparison_dynamics(frames, logger)
        plot_code_comparison_quantity(frames, logger)

    write_index_html(logger, codes=codes)
