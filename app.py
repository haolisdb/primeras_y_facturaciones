import os
from datetime import date, datetime
import pandas as pd
import streamlit as st

from data_pipeline import (
    CACHE_TTL_HOURS,
    DIAS_ES,
    FORCE_COOLDOWN_SEC,
    fetch_and_prepare_data,
)
from charts import (
    render_annual_bar,
    render_annual_bar_clinic,
    render_bar_timeline,
    render_calendar_heat,
    render_campaign_chart,
    render_grouped_bar_timeline,
    render_monthly_lines_by_clinic,
    render_monthly_lines_multi,
    render_period_compare_bar,
    render_pie,
    render_pie_timeline,
    render_simple_bar,
    render_stacked_clinic_timeline,
    render_stacked_total,
)

cur_year = date.today().year
year_span = f"2018-{cur_year}"
ytd_start = date(cur_year, 1, 1)
prev_start = date(cur_year - 1, 1, 1)
prev_end = date.today().replace(year=cur_year - 1)

st.set_page_config(
    page_title=f"Cuadro de Mando Clínicas {year_span}",
    page_icon="🦷",
    layout="wide",
)

# 注入与原 bslib 接近的现代卡片样式
st.markdown("""
<style>
  .stApp { background-color: #F4F7FA; }
  div[data-testid="stMetric"] {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-left: 5px solid #1B4965;
    border-radius: 12px;
    padding: 14px 18px;
    box-shadow: 0 2px 8px rgba(15,23,42,0.04);
  }
  .welcome-box {
    background: linear-gradient(135deg, #EEF6FB 0%, #FFFFFF 100%);
    border: 1px solid #BFDBFE;
    border-left: 5px solid #1B4965;
    border-radius: 12px;
    padding: 1rem 1.25rem;
    margin-bottom: 1rem;
  }
</style>
""", unsafe_allow_html=True)


# ===== 全局内存缓存 (跨会话共享) =====
@st.cache_resource
def get_global_cache() -> dict:
    return {"data": None, "last_updated": None}


def check_password() -> bool:
    app_pwd = os.environ.get("APP_PASSWORD", "")
    if not app_pwd:
        return True  # 未设置 APP_PASSWORD 时不启用密码墙
    if st.session_state.get("authenticated"):
        return True
    st.title("🦷 Acceso al Cuadro de Mando")
    pwd = st.text_input("Contraseña de acceso", type="password")
    if st.button("Entrar", type="primary"):
        if pwd == app_pwd:
            st.session_state["authenticated"] = True
            st.rerun()
        else:
            st.error("Contraseña incorrecta.")
    return False


if not check_password():
    st.stop()


def load_data(force: bool = False):
    cache = get_global_cache()
    last_upd = cache["last_updated"]
    is_expired = last_upd is None or ((datetime.now() - last_upd).total_seconds() / 3600.0 >= CACHE_TTL_HOURS)

    if not force and cache["data"] is not None and not is_expired:
        st.session_state["data"] = cache["data"]
        st.session_state["last_sync"] = cache["last_updated"]
        st.toast("Datos cargados desde caché rápida.", icon="⚡")
        return

    if force and last_upd is not None:
        secs_since = (datetime.now() - last_upd).total_seconds()
        if secs_since < FORCE_COOLDOWN_SEC:
            st.toast(f"Datos recién actualizados hace {int(secs_since)} s. Espera unos segundos.", icon="⏳")
            return

    prog = st.progress(0.0, text="Conectando con Klinikare...")
    try:
        res = fetch_and_prepare_data(progress_cb=lambda msg, val: prog.progress(min(max(val, 0.0), 1.0), text=msg))
        cache["data"] = res
        cache["last_updated"] = datetime.now()
        st.session_state["data"] = res
        st.session_state["last_sync"] = cache["last_updated"]
        st.toast("Datos actualizados correctamente.", icon="✅")
    except Exception as e:
        st.error(f"Error al cargar datos de Klinikare: {e}")
    finally:
        prog.empty()


def fmt_es_int(val: float) -> str:
    return f"{round(val):,}".replace(",", ".")


# ===== 顶部控制栏 =====
col_title, col_status, col_btn1, col_btn2 = st.columns([5, 2.2, 1.3, 1.3])
with col_title:
    st.markdown(f"### 🦷 Cuadro de Mando Clínicas {year_span}")
with col_status:
    ts = st.session_state.get("last_sync")
    status_txt = f"Actualizado: {ts.strftime('%d/%m %H:%M')}" if ts else "Sin consultar"
    st.caption(f"🟢 {status_txt}" if ts else f"⚪ {status_txt}")
with col_btn1:
    if st.button("🔍 Consulta", type="primary", use_container_width=True):
        load_data(force=False)
with col_btn2:
    if st.button("🔄 Forzar", help="Forzar actualización desde API", use_container_width=True):
        load_data(force=True)

ds = st.session_state.get("data")
if ds is None:
    st.markdown(
        '<div class="welcome-box"><b>Listo para consultar:</b> Haz clic en <b>«Consulta»</b> para cargar los datos desde Klinikare.</div>',
        unsafe_allow_html=True,
    )
    if st.button("🔍 Iniciar Consulta ahora", type="primary"):
        load_data(force=False)
        st.rerun()
    st.stop()

# ===== 主导航 7 大模块 =====
tabs = st.tabs([
    "📊 Anual",
    "📈 Mensual",
    "📅 Facturación",
    "🗓️ Primera Visita",
    "⚖️ Periodo Seleccionado",
    "📣 Referidores & Campañas",
    "⏰ Frecuencia",
])

# -------------------- 1. Anual --------------------
with tabs[0]:
    fact_df = ds["ingresos_anual_total"]
    pv_df = ds["primera_anual_total"]

    cur_fact = float(fact_df.loc[fact_df["year"] == cur_year, "Facturado"].sum())
    prev_fact = float(fact_df.loc[fact_df["year"] == cur_year - 1, "Facturado"].sum())
    delta_fact = f"{(cur_fact - prev_fact) / prev_fact * 100:+.1f}% vs {cur_year - 1}" if prev_fact else None

    cur_pv = int(pv_df.loc[pv_df["year"] == cur_year, "n"].sum())
    prev_pv = int(pv_df.loc[pv_df["year"] == cur_year - 1, "n"].sum())
    delta_pv = f"{(cur_pv - prev_pv) / prev_pv * 100:+.1f}% vs {cur_year - 1}" if prev_pv else None

    k1, k2, k3, k4 = st.columns(4)
    k1.metric(f"Facturación {cur_year}", f"{fmt_es_int(cur_fact)} €", delta_fact)
    k2.metric(f"Primeras Visitas {cur_year}", fmt_es_int(cur_pv), delta_pv)
    k3.metric(f"Facturación Acumulada ({year_span})", f"{fmt_es_int(fact_df['Facturado'].sum())} €")
    k4.metric(f"Primeras Acumuladas ({year_span})", fmt_es_int(pv_df["n"].sum()))

    c1, c2 = st.columns(2)
    with c1:
        render_annual_bar(fact_df, "Año", "Facturado (€)", "Facturado Total Anual", "Facturado", "anual_fact_tot")
        render_annual_bar(pv_df, "Año", "Primera Visita", "Primera Visita Total por Año", "n", "anual_pv_tot")
    with c2:
        render_annual_bar_clinic(ds["ingresos_anual_clinica"], "Año", "Facturado (€)", "Facturado Anual por Clínica", "Facturado", "anual_fact_cli")
        render_annual_bar_clinic(ds["primera_anual_clinica"], "Año", "Primera Visita", "Primera Visita Anual por Clínica", "n", "anual_pv_cli")

# -------------------- 2. Mensual --------------------
with tabs[1]:
    m_tabs = st.tabs(["Facturación", "Facturación de Primeras", "Primera Visita"])
    with m_tabs[0]:
        c1, c2 = st.columns(2)
        with c1:
            render_monthly_lines_multi(ds["ingresos_m_total"], "Facturado Total por Mes", "Facturado (€)", True, "m_fact_tot")
        with c2:
            render_monthly_lines_by_clinic(ds["ingresos_m_clinica"], "Facturado Mensual por Clínica", "Facturado (€)", True, "m_fact_cli")
    with m_tabs[1]:
        c1, c2 = st.columns(2)
        with c1:
            render_monthly_lines_multi(ds["primera_fact_m_total"], "Facturado Total de Primeras por Mes", "Facturado (€)", True, "m_pf_tot")
        with c2:
            render_monthly_lines_by_clinic(ds["primera_fact_m_clinica"], "Facturado de Primeras Mensual por Clínica", "Facturado (€)", True, "m_pf_cli")
    with m_tabs[2]:
        c1, c2 = st.columns(2)
        with c1:
            render_monthly_lines_multi(ds["primera_m_total"], "Primera Visita Total por Mes", "Primera Visita", False, "m_pv_tot")
        with c2:
            render_monthly_lines_by_clinic(ds["primera_m_clinica"], "Primera Visita Mensual por Clínica", "Primera Visita", False, "m_pv_cli")

# -------------------- 3. Calendario Facturación --------------------
with tabs[2]:
    fc_tabs = st.tabs(["Central", "Lucero", "Leyva"])
    for tab, clinic in zip(fc_tabs, ["CENTRAL", "LUCERO", "LEYVA"]):
        with tab:
            sub = ds["ingresos_calendario"]
            render_calendar_heat(sub[sub["clinic_name"] == clinic], "effective_date", "Facturado", f"{clinic} · Facturado (€)", f"cal_f_{clinic}")

# -------------------- 4. Calendario Primera Visita --------------------
with tabs[3]:
    pc_tabs = st.tabs(["Central", "Lucero", "Leyva"])
    for tab, clinic in zip(pc_tabs, ["CENTRAL", "LUCERO", "LEYVA"]):
        with tab:
            sub = ds["primera_calendario"]
            render_calendar_heat(sub[sub["clinic_name"] == clinic], "created_at", "n", f"{clinic} · Primera Visita", f"cal_pv_{clinic}")

# -------------------- 5. Periodo Seleccionado --------------------
def compare_sum_df(df: pd.DataFrame, date_col: str, val_col: str, r1: tuple, r2: tuple) -> pd.DataFrame:
    d1 = df[(df[date_col] >= r1[0]) & (df[date_col] <= r1[1])].groupby("clinic_name", as_index=False)[val_col].sum().rename(columns={val_col: "Periodo1"})
    d2 = df[(df[date_col] >= r2[0]) & (df[date_col] <= r2[1])].groupby("clinic_name", as_index=False)[val_col].sum().rename(columns={val_col: "Periodo2"})
    m = pd.merge(d1, d2, on="clinic_name", how="outer").fillna(0)
    return m.sort_values("clinic_name")

with tabs[4]:
    ps_tabs = st.tabs(["Primera Visita", "Facturación", "Primeras por Referidor externo", "Facturación por Referidor externo"])

    with ps_tabs[0]:
        col_f, col_c = st.columns([1, 3])
        with col_f:
            r1 = st.date_input("Periodo 1:", value=(prev_start, prev_end), key="pv_r1")
            r2 = st.date_input("Periodo 2:", value=(ytd_start, date.today()), key="pv_r2")
        if len(r1) == 2 and len(r2) == 2:
            res = compare_sum_df(ds["primera_calendario"], "created_at", "n", r1, r2)
            with col_c:
                c1, c2 = st.columns(2)
                with c1:
                    render_period_compare_bar(["Total Clínicas"], [res["Periodo1"].sum()], [res["Periodo2"].sum()],
                                              "Comparación Total de Primeras Visitas", "Primeras Visitas", False, "cmp_pv_tot")
                with c2:
                    render_period_compare_bar(res["clinic_name"].tolist(), res["Periodo1"].tolist(), res["Periodo2"].tolist(),
                                              "Comparación de Primeras Visitas por Clínica", "Primeras Visitas", False, "cmp_pv_cli")

    with ps_tabs[1]:
        col_f, col_c = st.columns([1, 3])
        with col_f:
            r3 = st.date_input("Periodo 1:", value=(prev_start, prev_end), key="f_r1")
            r4 = st.date_input("Periodo 2:", value=(ytd_start, date.today()), key="f_r2")
        if len(r3) == 2 and len(r4) == 2:
            res = compare_sum_df(ds["ingresos_calendario"], "effective_date", "Facturado", r3, r4)
            with col_c:
                c1, c2 = st.columns(2)
                with c1:
                    render_period_compare_bar(["Total Clínicas"], [res["Periodo1"].sum()], [res["Periodo2"].sum()],
                                              "Comparación Total de Facturación", "Importe (€)", True, "cmp_f_tot")
                with c2:
                    render_period_compare_bar(res["clinic_name"].tolist(), res["Periodo1"].tolist(), res["Periodo2"].tolist(),
                                              "Comparación de Facturación por Clínica", "Importe (€)", True, "cmp_f_cli")

    with ps_tabs[2]:
        col_f, col_c = st.columns([1, 3])
        with col_f:
            pr1 = st.date_input("Periodo 1:", value=(prev_start, prev_end), key="pvref_r1")
            pr2 = st.date_input("Periodo 2:", value=(ytd_start, date.today()), key="pvref_r2")
        if len(pr1) == 2 and len(pr2) == 2:
            df_ref = ds["pacientes_referidor"]
            d1 = df_ref[(df_ref["date"] >= pr1[0]) & (df_ref["date"] <= pr1[1])][["clinic_name", "referidor", "n"]].rename(columns={"n": "valor"})
            d1["periodo"] = 1
            d2 = df_ref[(df_ref["date"] >= pr2[0]) & (df_ref["date"] <= pr2[1])][["clinic_name", "referidor", "n"]].rename(columns={"n": "valor"})
            d2["periodo"] = 2
            comb = pd.concat([d1, d2], ignore_index=True)
            with col_c:
                c1, c2 = st.columns(2)
                with c1:
                    render_stacked_total(comb, "Primeras por Referidor externo", "Primeras", False, "stk_pv_tot")
                with c2:
                    render_stacked_clinic_timeline(comb, "Primeras por Referidor externo y Clínica", "Primeras", False, "stk_pv_cli")

    with ps_tabs[3]:
        col_f, col_c = st.columns([1, 3])
        with col_f:
            fr1 = st.date_input("Periodo 1:", value=(prev_start, prev_end), key="fref_r1")
            fr2 = st.date_input("Periodo 2:", value=(ytd_start, date.today()), key="fref_r2")
        if len(fr1) == 2 and len(fr2) == 2:
            df_fref = ds["facturacion_referidor"]
            d1 = df_fref[(df_fref["date"] >= fr1[0]) & (df_fref["date"] <= fr1[1])][["clinic_name", "referidor", "amount"]].rename(columns={"amount": "valor"})
            d1["periodo"] = 1
            d2 = df_fref[(df_fref["date"] >= fr2[0]) & (df_fref["date"] <= fr2[1])][["clinic_name", "referidor", "amount"]].rename(columns={"amount": "valor"})
            d2["periodo"] = 2
            comb = pd.concat([d1, d2], ignore_index=True)
            with col_c:
                c1, c2 = st.columns(2)
                with c1:
                    render_stacked_total(comb, "Facturación por Referidor externo", "Importe (€)", True, "stk_f_tot")
                with c2:
                    render_stacked_clinic_timeline(comb, "Facturación por Referidor externo y Clínica", "Importe (€)", True, "stk_f_cli")

# -------------------- 6. Referidores & Campañas --------------------
with tabs[5]:
    rc_tabs = st.tabs(["Ref. Externo (Primeras Visitas)", "Primera Visita (Campaña)", "Facturación (Tipo Paciente)"])

    with rc_tabs[0]:
        col_f, col_c = st.columns([1, 3])
        with col_f:
            dr5 = st.date_input("Seleccionar Periodo:", value=(ytd_start, date.today()), key="ref_r5")
        if len(dr5) == 2:
            sub = ds["pacientes_referidor"]
            sub = sub[(sub["date"] >= dr5[0]) & (sub["date"] <= dr5[1])]
            with col_c:
                c1, c2 = st.columns(2)
                with c1:
                    tot = sub.groupby("referidor", as_index=False)["n"].sum()
                    render_pie(tot, "referidor", "n", "Primeras Visitas por Referidor Externo", "pie_ref_tot", radius=["40%", "68%"])
                with c2:
                    cli = sub.groupby(["clinic_name", "referidor"], as_index=False)["n"].sum()
                    render_pie_timeline(cli, "clinic_name", "referidor", "n", "Primeras Visitas por Referidor Externo y Clínica", "pie_ref_cli", radius=["40%", "68%"])

    with rc_tabs[1]:
        c1, c2 = st.columns(2)
        with c1:
            render_campaign_chart(ds["eficiente_campana_ano"], "Campañas (FACEBOOK ADS, INTERNET, TIKTOK) - Total", "camp_tot")
            sub_lu = ds["eficiente_campana_ano_clinica"]
            render_campaign_chart(sub_lu[sub_lu["name"] == "LUCERO"], "Campañas (FACEBOOK ADS, INTERNET, TIKTOK) - LUCERO", "camp_luc")
        with c2:
            sub_ce = ds["eficiente_campana_ano_clinica"]
            render_campaign_chart(sub_ce[sub_ce["name"] == "CENTRAL"], "Campañas (FACEBOOK ADS, INTERNET, TIKTOK) - CENTRAL", "camp_cen")
            render_campaign_chart(sub_ce[sub_ce["name"] == "LEYVA"], "Campañas (FACEBOOK ADS, INTERNET, TIKTOK) - LEYVA", "camp_ley")

    with rc_tabs[2]:
        col_f, col_c = st.columns([1, 3])
        with col_f:
            dr6 = st.date_input("Seleccionar Periodo:", value=(ytd_start, date.today()), key="ref_r6")
        if len(dr6) == 2:
            sub = ds["facturacion_tipo_paciente"]
            sub = sub[(sub["effective_date"] >= dr6[0]) & (sub["effective_date"] <= dr6[1])]
            with col_c:
                c1, c2 = st.columns(2)
                with c1:
                    tot_amt = sub.groupby("patient_referrer.first_name", as_index=False)["amount"].sum()
                    tot_amt["amount"] = tot_amt["amount"].round(2)
                    render_pie(tot_amt, "patient_referrer.first_name", "amount", "Facturación por Tipo de Pacientes",
                               "pie_tp_amt", radius=["40%", "68%"], formatter="{b} ({c} €) \n {d}%")
                with c2:
                    tot_cnt = sub.groupby("patient_referrer.first_name", as_index=False)["patient_id"].nunique().rename(columns={"patient_id": "patients"})
                    render_pie(tot_cnt, "patient_referrer.first_name", "patients", "Nº Pacientes Pagados por Tipo de Pacientes",
                               "pie_tp_cnt", radius=["40%", "68%"])

# -------------------- 7. Frecuencia --------------------
with tabs[6]:
    fq_tabs = st.tabs(["Días de Semana", "Horas", "Días de Semana y Horas"])
    with fq_tabs[0]:
        c1, c2 = st.columns(2)
        with c1:
            render_pie(ds["weekday"], "weekdays", "Primeras", "Primeras por Días de Semana (2020 - Actual)",
                       "fq_wd", rose=True, formatter="{b} {c} \n {d}%")
        with c2:
            render_pie_timeline(ds["weekday_clinic"], "name", "weekdays", "Primeras", "Primeras por Clínica y Días de Semana (2020 - Actual)",
                                "fq_wd_c", rose=True, formatter="{b} {c} \n {d}%")
    with fq_tabs[1]:
        c1, c2 = st.columns(2)
        with c1:
            render_simple_bar(ds["horas"], "hour", "Primeras", "Primeras por Horas (2020 - Actual)", "fq_hr")
        with c2:
            render_bar_timeline(ds["horas_clinic"], "name", "hour", "Primeras", "Primeras por Clínica y Horas (2020 - Actual)", "fq_hr_c")
    with fq_tabs[2]:
        c1, c2 = st.columns(2)
        with c1:
            render_bar_timeline(ds["weekday_horas"], "weekday", "hour", "Primeras",
                                "Primeras por Días de Semana y Horas (2020 - Actual)", "fq_wd_hr", groups_order=DIAS_ES)
        with c2:
            whc = ds["weekday_horas_c"]
            clinic_cols = [c for c in whc.columns if c not in ("weekday", "hour")]
            render_grouped_bar_timeline(whc, "weekday", "hour", clinic_cols,
                                        "Primeras por Días, Horas y Clínicas (2020 - Actual)", "fq_wd_hr_c", groups_order=DIAS_ES)