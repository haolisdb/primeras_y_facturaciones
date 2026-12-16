import math
import pandas as pd
import streamlit as st
from streamlit_echarts import JsCode, st_echarts
from data_pipeline import MONTHS_ES, PALETTE

FONT_CFG = {"fontFamily": "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"}
EURO_JS = JsCode("(v)=>Number(v).toFixed(2).replace(/(\\d)(?=(\\d{3})+(?!\\d))/g,'$1,') + ' €'")
CAL_TOOLTIP_JS = JsCode(
    "function(p){return '<b>Fecha:</b> ' + p.value[0] + '<br /><b>Valor:</b> ' + Number(p.value[1]).toLocaleString('es-ES');}"
)


def _clean_vals(series) -> list:
    return [None if pd.isna(v) else round(float(v), 2) for v in series]


def _empty_msg():
    st.info("No hay datos disponibles para el criterio seleccionado.")


def render_calendar_heat(df: pd.DataFrame, date_col: str, val_col: str, title_sub: str, key: str):
    d = df.dropna(subset=[date_col, val_col]).copy()
    if d.empty:
        return _empty_msg()
    d["date_str"] = pd.to_datetime(d[date_col]).dt.strftime("%Y-%m-%d")
    d["year"] = pd.to_datetime(d[date_col]).dt.strftime("%Y")
    d["val"] = pd.to_numeric(d[val_col], errors="coerce").fillna(0)
    d = d.sort_values("date_str")

    years = sorted(d["year"].unique())
    max_val = max(1, math.ceil(float(d["val"].max())))

    calendars = [
        {
            "range": y,
            "cellSize": ["auto", 15],
            "top": 75 + 152 * i,
            "left": 70,
            "right": 30,
            "itemStyle": {"borderWidth": 0.6, "borderColor": "#E2E8F0", "color": "#F8FAFC"},
            "splitLine": {"show": True, "lineStyle": {"color": "#94A3B8", "width": 1}},
            "yearLabel": {"show": True, "color": "#334155", "fontWeight": "bold", "fontSize": 13},
            "monthLabel": {"margin": 5, "nameMap": MONTHS_ES, "color": "#475569", "fontSize": 11},
            "dayLabel": {"firstDay": 1, "nameMap": ["D", "L", "M", "X", "J", "V", "S"], "color": "#64748B", "fontSize": 10},
        }
        for i, y in enumerate(years)
    ]

    series = [
        {
            "name": y,
            "type": "heatmap",
            "coordinateSystem": "calendar",
            "calendarIndex": i,
            "data": [[r["date_str"], round(float(r["val"]), 2)] for _, r in d[d["year"] == y].iterrows()],
        }
        for i, y in enumerate(years)
    ]

    option = {
        "textStyle": FONT_CFG,
        "title": {
            "text": f"Calendario Diario · {title_sub}",
            "left": 15,
            "top": 10,
            "textStyle": {"fontSize": 15, "fontWeight": "bold", "color": "#1E293B"},
        },
        "tooltip": {"trigger": "item", "formatter": CAL_TOOLTIP_JS},
        "visualMap": {
            "min": 0,
            "max": max_val,
            "calculable": True,
            "orient": "horizontal",
            "top": 8,
            "right": 25,
            "itemWidth": 14,
            "itemHeight": 150,
            "inRange": {"color": ["#FEF9C3", "#FDBA74", "#F97316", "#DC2626", "#991B1B"]},
        },
        "calendar": calendars,
        "series": series,
    }
    height_px = max(450, 120 + 155 * len(years))
    st_echarts(option, height=f"{height_px}px", key=key)


def render_annual_bar(df: pd.DataFrame, xlab: str, ylab: str, title: str, val_col: str, key: str):
    if df.empty:
        return _empty_msg()
    option = {
        "textStyle": FONT_CFG,
        "color": PALETTE,
        "title": {"text": title, "left": "center", "textStyle": {"fontSize": 14, "color": "#1E293B"}},
        "tooltip": {"trigger": "item"},
        "grid": {"top": 60, "bottom": 45, "left": 65, "right": 25, "containLabel": True},
        "xAxis": {"type": "category", "name": xlab, "data": [str(y) for y in df["year"]]},
        "yAxis": {"type": "value", "name": ylab, "splitLine": {"lineStyle": {"type": "dashed", "color": "#E2E8F0"}}},
        "series": [{
            "type": "bar",
            "data": _clean_vals(df[val_col]),
            "itemStyle": {"borderRadius": [6, 6, 0, 0]},
            "label": {"show": True, "position": "top"},
        }],
    }
    st_echarts(option, height="380px", key=key)


def render_annual_bar_clinic(df: pd.DataFrame, xlab: str, ylab: str, title: str, val_col: str, key: str):
    if df.empty:
        return _empty_msg()
    clinics = sorted(df["name"].unique())
    years = sorted(df["year"].unique())
    options = []
    for c in clinics:
        sub = df[df["name"] == c].set_index("year")
        vals = [None if y not in sub.index else round(float(sub.loc[y, val_col]), 2) for y in years]
        options.append({"series": [{"data": vals}]})

    option = {
        "baseOption": {
            "textStyle": FONT_CFG,
            "timeline": {"axisType": "category", "autoPlay": False, "data": clinics, "bottom": 8},
            "color": PALETTE,
            "title": {"text": title, "left": "center", "textStyle": {"fontSize": 14, "color": "#1E293B"}},
            "tooltip": {"trigger": "item"},
            "grid": {"top": 60, "bottom": 85, "left": 65, "right": 25, "containLabel": True},
            "xAxis": {"type": "category", "name": xlab, "data": [str(y) for y in years]},
            "yAxis": {"type": "value", "name": ylab, "splitLine": {"lineStyle": {"type": "dashed", "color": "#E2E8F0"}}},
            "series": [{
                "type": "bar",
                "itemStyle": {"borderRadius": [6, 6, 0, 0]},
                "label": {"show": True, "position": "top"},
            }],
        },
        "options": options,
    }
    st_echarts(option, height="380px", key=key)


def _styled_year_series_templates(cols: list[str]) -> list[dict]:
    n_cols = len(cols)
    muted_colors = ["#94A3B8", "#A1A1AA", "#64748B", "#8B5CF6", "#EC4899", "#0284C7", "#D97706"]
    series_list = []
    for i, col in enumerate(cols):
        if i == n_cols - 1:
            s = {
                "name": col, "type": "line", "smooth": 0.25, "symbol": "circle",
                "symbolSize": 6, "showSymbol": False, "z": 10,
                "itemStyle": {"color": "#1B4965"},
                "lineStyle": {"width": 3.2, "color": "#1B4965"},
                "areaStyle": {
                    "color": {
                        "type": "linear", "x": 0, "y": 0, "x2": 0, "y2": 1,
                        "colorStops": [
                            {"offset": 0, "color": "rgba(27,73,101,0.16)"},
                            {"offset": 1, "color": "rgba(27,73,101,0.01)"},
                        ],
                    }
                },
            }
        elif i == n_cols - 2:
            s = {
                "name": col, "type": "line", "smooth": 0.25, "symbol": "circle",
                "symbolSize": 5, "showSymbol": False, "z": 9,
                "itemStyle": {"color": "#2A9D8F"}, "lineStyle": {"width": 2.4, "color": "#2A9D8F"},
            }
        elif i == n_cols - 3:
            s = {
                "name": col, "type": "line", "smooth": 0.25, "symbol": "circle",
                "symbolSize": 5, "showSymbol": False, "z": 8,
                "itemStyle": {"color": "#E76F51"}, "lineStyle": {"width": 2.0, "color": "#E76F51"},
            }
        else:
            c_hex = muted_colors[i % len(muted_colors)]
            s = {
                "name": col, "type": "line", "smooth": 0.25, "symbol": "circle",
                "symbolSize": 4, "showSymbol": False, "z": 3,
                "itemStyle": {"color": c_hex},
                "lineStyle": {"width": 1.4, "color": c_hex, "opacity": 0.72},
            }
        series_list.append(s)
    return series_list


def render_monthly_lines_multi(df: pd.DataFrame, title: str, ylab: str, is_euro: bool, key: str):
    cols = [c for c in df.columns if c.startswith("Año ")]
    if df.empty or not cols:
        return _empty_msg()
    d = df.sort_values("month")
    series = _styled_year_series_templates(cols)
    for s, col in zip(series, cols):
        s["data"] = _clean_vals(d[col])

    tooltip = {
        "trigger": "axis",
        "backgroundColor": "rgba(255,255,255,0.96)",
        "borderColor": "#E2E8F0",
        "textStyle": {"color": "#1E293B", "fontSize": 12},
    }
    if is_euro:
        tooltip["valueFormatter"] = EURO_JS

    option = {
        "textStyle": FONT_CFG,
        "title": {"text": title, "left": "center", "top": 4, "textStyle": {"fontSize": 15, "fontWeight": "600", "color": "#1E293B"}},
        "tooltip": tooltip,
        "legend": {"show": True, "type": "scroll", "top": 34, "left": "center", "itemWidth": 18, "itemHeight": 8},
        "grid": {"top": 78, "bottom": 30, "left": 20, "right": 25, "containLabel": True},
        "xAxis": {
            "type": "category",
            "data": MONTHS_ES,
            "axisLine": {"lineStyle": {"color": "#CBD5E1"}},
            "axisTick": {"alignWithLabel": True},
            "axisPointer": {"show": True, "type": "line", "lineStyle": {"color": "#94A3B8", "type": "dashed"}},
        },
        "yAxis": {"type": "value", "name": ylab, "splitLine": {"lineStyle": {"type": "dashed", "color": "#E2E8F0"}}},
        "series": series,
    }
    st_echarts(option, height="450px", key=key)


def render_monthly_lines_by_clinic(df: pd.DataFrame, title: str, ylab: str, is_euro: bool, key: str):
    cols = [c for c in df.columns if c.startswith("Año ")]
    if df.empty or not cols:
        return _empty_msg()
    clinics = sorted(df["clinic_name"].unique())
    templates = _styled_year_series_templates(cols)

    options = []
    for c in clinics:
        sub = df[df["clinic_name"] == c].sort_values("month")
        options.append({"series": [{"data": _clean_vals(sub[col])} for col in cols]})

    tooltip = {
        "trigger": "axis",
        "backgroundColor": "rgba(255,255,255,0.96)",
        "borderColor": "#E2E8F0",
        "textStyle": {"color": "#1E293B", "fontSize": 12},
    }
    if is_euro:
        tooltip["valueFormatter"] = EURO_JS

    option = {
        "baseOption": {
            "textStyle": FONT_CFG,
            "timeline": {
                "axisType": "category", "autoPlay": False, "data": clinics, "bottom": 8,
                "lineStyle": {"color": "#CBD5E1"},
                "controlStyle": {"color": "#1B4965", "borderColor": "#1B4965"},
                "checkpointStyle": {"color": "#1B4965", "borderColor": "#1B4965"},
            },
            "title": {"text": title, "left": "center", "top": 4, "textStyle": {"fontSize": 15, "fontWeight": "600", "color": "#1E293B"}},
            "tooltip": tooltip,
            "legend": {"show": True, "type": "scroll", "top": 34, "left": "center", "itemWidth": 18, "itemHeight": 8},
            "grid": {"top": 78, "bottom": 75, "left": 20, "right": 25, "containLabel": True},
            "xAxis": {
                "type": "category", "data": MONTHS_ES,
                "axisLine": {"lineStyle": {"color": "#CBD5E1"}},
                "axisTick": {"alignWithLabel": True},
                "axisPointer": {"show": True, "type": "line", "lineStyle": {"color": "#94A3B8", "type": "dashed"}},
            },
            "yAxis": {"type": "value", "name": ylab, "splitLine": {"lineStyle": {"type": "dashed", "color": "#E2E8F0"}}},
            "series": templates,
        },
        "options": options,
    }
    st_echarts(option, height="450px", key=key)


def render_pie(df: pd.DataFrame, name_col: str, val_col: str, title: str,
               key: str, rose: bool = False, radius=None, formatter: str = "{b} ({c}) \n {d}%"):
    if df.empty:
        return _empty_msg()
    data = [{"name": str(r[name_col]), "value": round(float(r[val_col]), 2)} for _, r in df.iterrows()]
    series_cfg = {
        "type": "pie",
        "data": data,
        "label": {"show": True, "formatter": formatter, "position": "outside"},
    }
    if rose:
        series_cfg["roseType"] = "radius"
    if radius:
        series_cfg["radius"] = radius

    option = {
        "textStyle": FONT_CFG,
        "color": PALETTE,
        "title": {"text": title, "left": "center"},
        "tooltip": {"trigger": "item"},
        "series": [series_cfg],
    }
    st_echarts(option, height="450px", key=key)


def render_pie_timeline(df: pd.DataFrame, group_col: str, name_col: str, val_col: str,
                        title: str, key: str, rose: bool = False, radius=None, formatter: str = "{b} ({c}) \n {d}%"):
    if df.empty:
        return _empty_msg()
    groups = sorted(df[group_col].unique())
    options = []
    for g in groups:
        sub = df[df[group_col] == g]
        options.append({
            "series": [{"data": [{"name": str(r[name_col]), "value": round(float(r[val_col]), 2)} for _, r in sub.iterrows()]}]
        })
    series_tpl = {"type": "pie", "label": {"show": True, "formatter": formatter, "position": "outside"}}
    if rose:
        series_tpl["roseType"] = "radius"
    if radius:
        series_tpl["radius"] = radius

    option = {
        "baseOption": {
            "textStyle": FONT_CFG,
            "timeline": {"axisType": "category", "autoPlay": False, "data": [str(g) for g in groups], "bottom": 8},
            "color": PALETTE,
            "title": {"text": title, "left": "center"},
            "tooltip": {"trigger": "item"},
            "series": [series_tpl],
        },
        "options": options,
    }
    st_echarts(option, height="450px", key=key)


def render_simple_bar(df: pd.DataFrame, x_col: str, y_col: str, title: str, key: str):
    if df.empty:
        return _empty_msg()
    option = {
        "textStyle": FONT_CFG,
        "color": PALETTE,
        "title": {"text": title, "left": "center"},
        "tooltip": {"trigger": "axis"},
        "grid": {"top": 60, "bottom": 40, "left": 55, "right": 20, "containLabel": True},
        "xAxis": {"type": "category", "data": [str(x) for x in df[x_col]]},
        "yAxis": {"type": "value", "splitLine": {"lineStyle": {"type": "dashed", "color": "#E2E8F0"}}},
        "series": [{"type": "bar", "data": _clean_vals(df[y_col]), "itemStyle": {"borderRadius": [4, 4, 0, 0]}}],
    }
    st_echarts(option, height="450px", key=key)


def render_bar_timeline(df: pd.DataFrame, group_col: str, x_col: str, y_col: str, title: str, key: str, groups_order=None):
    if df.empty:
        return _empty_msg()
    present = set(df[group_col].dropna().unique())
    groups = [g for g in groups_order if g in present] if groups_order else sorted(present)
    if not groups:
        return _empty_msg()
    x_cats = sorted(df[x_col].unique())
    options = []
    for g in groups:
        sub = df[df[group_col] == g].set_index(x_col)
        vals = [0 if x not in sub.index else round(float(sub.loc[x, y_col]), 2) for x in x_cats]
        options.append({"series": [{"data": vals}]})

    option = {
        "baseOption": {
            "textStyle": FONT_CFG,
            "timeline": {"axisType": "category", "autoPlay": False, "data": [str(g) for g in groups], "bottom": 8},
            "color": PALETTE,
            "title": {"text": title, "left": "center"},
            "tooltip": {"trigger": "axis"},
            "grid": {"top": 60, "bottom": 85, "left": 55, "right": 20, "containLabel": True},
            "xAxis": {"type": "category", "data": [str(x) for x in x_cats]},
            "yAxis": {"type": "value", "splitLine": {"lineStyle": {"type": "dashed", "color": "#E2E8F0"}}},
            "series": [{"type": "bar", "itemStyle": {"borderRadius": [4, 4, 0, 0]}}],
        },
        "options": options,
    }
    st_echarts(option, height="450px", key=key)


def render_grouped_bar_timeline(df: pd.DataFrame, group_col: str, x_col: str, series_cols: list[str], title: str, key: str, groups_order=None):
    if df.empty or not series_cols:
        return _empty_msg()
    present = set(df[group_col].dropna().unique())
    groups = [g for g in groups_order if g in present] if groups_order else sorted(present)
    if not groups:
        return _empty_msg()
    x_cats = sorted(df[x_col].unique())
    options = []
    for g in groups:
        sub = df[df[group_col] == g].set_index(x_col)
        s_data = []
        for col in series_cols:
            vals = [0 if x not in sub.index else round(float(sub.loc[x, col]), 2) for x in x_cats]
            s_data.append({"data": vals})
        options.append({"series": s_data})

    option = {
        "baseOption": {
            "textStyle": FONT_CFG,
            "timeline": {"axisType": "category", "autoPlay": False, "data": [str(g) for g in groups], "bottom": 8},
            "color": PALETTE,
            "title": {"text": title, "left": "center"},
            "tooltip": {"trigger": "axis"},
            "legend": {"show": True, "top": 38},
            "grid": {"top": 80, "bottom": 85, "left": 55, "right": 20, "containLabel": True},
            "xAxis": {"type": "category", "data": [str(x) for x in x_cats]},
            "yAxis": {"type": "value", "splitLine": {"lineStyle": {"type": "dashed", "color": "#E2E8F0"}}},
            "series": [{"name": str(col), "type": "bar"} for col in series_cols],
        },
        "options": options,
    }
    st_echarts(option, height="450px", key=key)


def render_period_compare_bar(cats: list[str], p1_vals: list[float], p2_vals: list[float],
                              title: str, ylab: str, is_euro: bool, key: str):
    if not cats:
        return _empty_msg()
    tooltip = {"trigger": "axis"}
    if is_euro:
        tooltip["valueFormatter"] = EURO_JS
    option = {
        "textStyle": FONT_CFG,
        "color": PALETTE,
        "title": {"text": title, "left": "center"},
        "tooltip": tooltip,
        "legend": {"top": 38},
        "grid": {"top": 80, "bottom": 40, "left": 65, "right": 20, "containLabel": True},
        "xAxis": {"type": "category", "data": cats},
        "yAxis": {"type": "value", "name": ylab, "splitLine": {"lineStyle": {"type": "dashed", "color": "#E2E8F0"}}},
        "series": [
            {"name": "Periodo1", "type": "bar", "data": [round(float(v), 2) for v in p1_vals],
             "itemStyle": {"borderRadius": [6, 6, 0, 0]}, "label": {"show": True, "position": "top"}},
            {"name": "Periodo2", "type": "bar", "data": [round(float(v), 2) for v in p2_vals],
             "itemStyle": {"borderRadius": [6, 6, 0, 0]}, "label": {"show": True, "position": "top"}},
        ],
    }
    st_echarts(option, height="420px", key=key)


def render_stacked_total(df: pd.DataFrame, title: str, ylab: str, is_euro: bool, key: str):
    if df.empty:
        return _empty_msg()
    d = df.groupby(["periodo", "referidor"], as_index=False)["valor"].sum()
    d["x"] = d["periodo"].map({1: "Periodo 1", 2: "Periodo 2"})
    piv = d.pivot(index="x", columns="referidor", values="valor").fillna(0)
    cats = [c for c in ["Periodo 1", "Periodo 2"] if c in piv.index]
    piv = piv.reindex(cats)
    tooltip = {"trigger": "axis"}
    if is_euro:
        tooltip["valueFormatter"] = EURO_JS

    option = {
        "textStyle": FONT_CFG,
        "color": PALETTE,
        "title": {"text": title, "left": "center"},
        "tooltip": tooltip,
        "legend": {"top": 38, "type": "scroll"},
        "grid": {"top": 80, "bottom": 40, "left": 60, "right": 25, "containLabel": True},
        "xAxis": {"type": "category", "data": cats},
        "yAxis": {"type": "value", "name": ylab, "splitLine": {"lineStyle": {"type": "dashed", "color": "#E2E8F0"}}},
        "series": [
            {"name": str(col), "type": "bar", "stack": "stack1",
             "data": [round(float(v), 2) for v in piv[col].tolist()],
             "label": {"show": True, "position": "inside"}}
            for col in piv.columns
        ],
    }
    st_echarts(option, height="450px", key=key)


def render_stacked_clinic_timeline(df: pd.DataFrame, title: str, ylab: str, is_euro: bool, key: str):
    if df.empty:
        return _empty_msg()
    d = df.copy()
    d["x"] = d["periodo"].map({1: "Periodo 1", 2: "Periodo 2"})
    clinics = sorted(d["clinic_name"].unique())
    refs = sorted(d["referidor"].unique())
    cats = ["Periodo 1", "Periodo 2"]

    options = []
    for c in clinics:
        sub = d[d["clinic_name"] == c].groupby(["x", "referidor"], as_index=False)["valor"].sum()
        piv = sub.pivot(index="x", columns="referidor", values="valor").reindex(cats).fillna(0)
        s_list = []
        for r in refs:
            vals = [round(float(v), 2) for v in piv[r].tolist()] if r in piv.columns else [0, 0]
            s_list.append({"data": vals})
        options.append({"series": s_list})

    tooltip = {"trigger": "axis"}
    if is_euro:
        tooltip["valueFormatter"] = EURO_JS

    option = {
        "baseOption": {
            "textStyle": FONT_CFG,
            "timeline": {"axisType": "category", "autoPlay": False, "data": clinics, "bottom": 8},
            "color": PALETTE,
            "title": {"text": title, "left": "center"},
            "tooltip": tooltip,
            "legend": {"top": 38, "type": "scroll"},
            "grid": {"top": 80, "bottom": 85, "left": 60, "right": 25, "containLabel": True},
            "xAxis": {"type": "category", "data": cats},
            "yAxis": {"type": "value", "name": ylab, "splitLine": {"lineStyle": {"type": "dashed", "color": "#E2E8F0"}}},
            "series": [{"name": str(r), "type": "bar", "stack": "stack1", "label": {"show": True, "position": "inside"}} for r in refs],
        },
        "options": options,
    }
    st_echarts(option, height="450px", key=key)


def render_campaign_chart(df: pd.DataFrame, title: str, key: str):
    if df.empty:
        return _empty_msg()
    d = df.sort_values("Fecha")
    fechas = sorted(d["Fecha"].unique())
    years = sorted(d["Año"].unique())

    series = []
    for y in years:
        sub = d[d["Año"] == y].set_index("Fecha")
        vals = [None if f not in sub.index else int(sub.loc[f, "n"]) for f in fechas]
        series.append({
            "name": str(y), "type": "line", "smooth": 0.25, "showSymbol": False,
            "lineStyle": {"width": 2.2}, "data": vals,
        })

    option = {
        "textStyle": FONT_CFG,
        "color": PALETTE,
        "title": {"text": title, "left": "center", "top": 4, "textStyle": {"fontSize": 14, "color": "#1E293B"}},
        "tooltip": {"trigger": "axis", "backgroundColor": "rgba(255,255,255,0.96)", "borderColor": "#E2E8F0"},
        "legend": {"top": 32, "type": "scroll", "left": "center"},
        "grid": {"top": 72, "bottom": 65, "left": 45, "right": 20, "containLabel": True},
        "xAxis": {"type": "category", "data": fechas},
        "yAxis": {"type": "value", "splitLine": {"lineStyle": {"type": "dashed", "color": "#E2E8F0"}}},
        "dataZoom": [{"height": 20, "bottom": 10}],
        "series": series,
    }
    st_echarts(option, height="420px", key=key)