import threading
from datetime import date, datetime
import pandas as pd
import streamlit as st

from data_pipeline import (
    CACHE_TTL_HOURS,
    DIAS_ES,
    FORCE_COOLDOWN_SEC,
    fetch_and_prepare_data,
    get_api_headers,
    get_secret,
    load_dashboard_cache,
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

today = date.today()
cur_year = today.year
year_span = f"2018-{cur_year}"
ytd_start = date(cur_year, 1, 1)
prev_start = date(cur_year - 1, 1, 1)
try:
    prev_end = today.replace(year=cur_year - 1)
except ValueError:
    prev_end = today.replace(year=cur_year - 1, day=28)

st.set_page_config(
    page_title=f"Cuadro de Mando Clínicas | {year_span}",
    page_icon=None,
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ============================================================================
# 企业级 UI 样式表 (无图标、去平台化、卡片化排版)
# ============================================================================
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

html, body, [class*="css"] {
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}

.stApp {
  background-color: #F1F5F9;
  color: #0F172A;
}

#MainMenu, footer, .stDeployButton, [data-testid="stDecoration"] {
  display: none !important;
}
[data-testid="stHeader"] {
  background: transparent;
  height: 0.5rem;
}
.block-container {
  padding-top: 1.25rem !important;
  padding-bottom: 2.5rem !important;
  max-width: 1480px;
}

.exec-header {
  background-color: #1B4965;
  color: #FFFFFF;
  border-radius: 10px;
  padding: 16px 24px;
  margin-bottom: 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.08);
}
.exec-title {
  font-size: 1.22rem;
  font-weight: 700;
  letter-spacing: -0.015em;
  margin: 0;
  color: #FFFFFF;
}
.exec-subtitle {
  font-size: 0.78rem;
  color: rgba(255, 255, 255, 0.78);
  margin-top: 3px;
}

.status-badge {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background: rgba(255, 255, 255, 0.12);
  border: 1px solid rgba(255, 255, 255, 0.18);
  padding: 6px 12px;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 500;
  color: #F8FAFC;
}
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
}
.dot-ok { background-color: #34D399; }
.dot-sync { background-color: #FBBF24; }
.dot-err { background-color: #F87171; }

[data-testid="stVerticalBlockBorderWrapper"] {
  background-color: #FFFFFF;
  border: 1px solid #E2E8F0 !important;
  border-radius: 10px !important;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
  padding: 1rem 1.25rem !important;
}

.kpi-card {
  background-color: #FFFFFF;
  border: 1px solid #E2E8F0;
  border-radius: 10px;
  padding: 18px 20px;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
  height: 100%;
}
.kpi-label {
  font-size: 0.74rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #64748B;
  margin-bottom: 8px;
}
.kpi-value {
  font-size: 1.65rem;
  font-weight: 700;
  color: #0F172A;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
  margin-bottom: 10px;
}
.kpi-delta {
  display: inline-block;
  font-size: 0.75rem;
  font-weight: 600;
  padding: 3px 9px;
  border-radius: 6px;
  font-variant-numeric: tabular-nums;
}
.delta-pos { background-color: #ECFDF5; color: #047857; }
.delta-neg { background-color: #FEF2F2; color: #B91C1C; }
.delta-neu { background-color: #F1F5F9; color: #475569; }

[data-baseweb="tab-list"] {
  gap: 1.6rem;
  border-bottom: 1px solid #CBD5E1;
  margin-bottom: 1rem;
}
[data-baseweb="tab"] {
  font-size: 0.9rem;
  font-weight: 500;
  color: #64748B;
  padding: 10px 2px !important;
  background-color: transparent !important;
}
[data-baseweb="tab"][aria-selected="true"] {
  color: #1B4965 !important;
  font-weight: 600;
}
[data-baseweb="tab-highlight"] {
  background-color: #1B4965 !important;
  height: 2.5px !important;
}

.stButton > button {
  border-radius: 8px;
  font-weight: 500;
  font-size: 0.85rem;
  padding: 0.45rem 1rem;
  transition: all 0.15s ease;
}
.stButton > button[kind="primary"] {
  background-color: #1B4965;
  border-color: #1B4965;
}
.stButton > button[kind="primary"]:hover {
  background-color: #13354A;
  border-color: #13354A;
}

.section-caption {
  font-size: 0.74rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #64748B;
  margin-bottom: 8px;
}
</style>
""", unsafe_allow_html=True)


# ============================================================================
# 全局缓存与后台增量同步
# ============================================================================
@st.cache_resource
def get_shared_state() -> dict:
    disk = load_dashboard_cache()
    return {
        "data": disk["data"] if disk else None,
        "last_updated": disk["updated_at"] if disk else None,
        "is_syncing": False,
        "last_error": None,
        "lock": threading.Lock(),
    }


def trigger_background_sync(force: bool = False) -> str:
    state = get_shared_state()
    with state["lock"]:
        if state["is_syncing"]:
            return "already_running"

        last_upd = state["last_updated"]
        if not force and last_upd is not None:
            age_h = (datetime.now() - last_upd).total_seconds() / 3600.0
            if age_h < CACHE_TTL_HOURS:
                return "fresh"

        if force and last_upd is not None:
            secs = (datetime.now() - last_upd).total_seconds()
            if secs < FORCE_COOLDOWN_SEC:
                return f"cooldown:{int(FORCE_COOLDOWN_SEC - secs)}"

        try:
            headers = get_api_headers()
        except Exception as e:
            state["last_error"] = str(e)
            return "config_error"

        state["is_syncing"] = True
        state["last_error"] = None

    def _worker():
        try:
            new_data = fetch_and_prepare_data(headers=headers)
            with state["lock"]:
                state["data"] = new_data
                state["last_updated"] = datetime.now()
        except Exception as e:
            with state["lock"]:
                state["last_error"] = str(e)
        finally:
            with state["lock"]:
                state["is_syncing"] = False

    threading.Thread(target=_worker, daemon=True).start()
    return "started"


def check_password() -> bool:
    app_pwd = get_secret("APP_PASSWORD")
    if not app_pwd or st.session_state.get("authenticated"):
        return True

    st.markdown("<div style='height: 10vh;'></div>", unsafe_allow_html=True)
    _, mid, _ = st.columns([1.2, 1, 1.2])
    with mid:
        with st.container(border=True):
            st.markdown("#### Acceso Corporativo")
            st.caption(f"Cuadro de Mando Clínicas · {year_span}")
            pwd = st.text_input("Contraseña de acceso", type="password", placeholder="Introduce tu clave")
            if st.button("Iniciar sesión", type="primary", use_container_width=True):
                if pwd == app_pwd:
                    st.session_state["authenticated"] = True
                    st.rerun()
                else:
                    st.error("Credenciales incorrectas.")
    return False


if not check_password():
    st.stop()


def fmt_es_int(val: float) -> str:
    return f"{round(val):,}".replace(",", ".")


def render_kpi_card(label: str, value: str, delta_text: str, tone: str = "neu"):
    tone_cls = {"pos": "delta-pos", "neg": "delta-neg"}.get(tone, "delta-neu")
    html = (
        f'<div class="kpi-card">'
        f'<div class="kpi-label">{label}</div>'
        f'<div class="kpi-value">{value}</div>'
        f'<span class="kpi-delta {tone_cls}">{delta_text}</span>'
        f'</div>'
    )
    st.markdown(html, unsafe_allow_html=True)


def filter_by_date(df: pd.DataFrame, date_col: str, start_d: date, end_d: date) -> pd.DataFrame:
    if df is None or df.empty:
        return df
    return df[df[date_col].notna() & (df[date_col] >= start_d) & (df[date_col] <= end_d)]


# ============================================================================
# 初始化或后台静默续期
# ============================================================================
state = get_shared_state()

if state["data"] is not None:
    trigger_background_sync(force=False)
else:
    with st.container(border=True):
        st.markdown("#### Inicialización del Sistema")
        st.caption("Descargando datos históricos desde Klinikare por primera vez. Las próximas cargas serán instantáneas.")
        prog = st.progress(0.0, text="Conectando con el servidor...")
        try:
            headers = get_api_headers()
            res = fetch_and_prepare_data(
                progress_cb=lambda msg, val: prog.progress(min(max(val, 0.0), 1.0), text=msg),
                headers=headers,
            )
            with state["lock"]:
                state["data"] = res
                state["last_updated"] = datetime.now()
            st.rerun()
        except Exception as e:
            st.error(f"Error al inicializar datos: {e}")
            st.stop()
        finally:
            prog.empty()


# ============================================================================
# 顶部企业级标题栏 + 操作区
# ============================================================================
if state["is_syncing"]:
    dot_cls, status_text = "dot-sync", "Sincronizando en segundo plano..."
elif state["last_error"]:
    dot_cls, status_text = "dot-err", "Error en la última sincronización"
elif state["last_updated"]:
    dot_cls, status_text = "dot-ok", f"Actualizado: {state['last_updated'].strftime('%d/%m/%Y %H:%M')}"
else:
    dot_cls, status_text = "dot-sync", "Sin datos"

h_left, h_right = st.columns([5.8, 1.2], vertical_alignment="center")
with h_left:
    st.markdown(
        f'<div class="exec-header">'
        f'<div>'
        f'<div class="exec-title">Cuadro de Mando Clínicas · {year_span}</div>'
        f'<div class="exec-subtitle">Análisis de Facturación, Primeras Visitas y Captación</div>'
        f'</div>'
        f'<div class="status-badge"><span class="dot {dot_cls}"></span><span>{status_text}</span></div>'
        f'</div>',
        unsafe_allow_html=True,
    )
with h_right:
    if st.button("Actualizar datos", use_container_width=True, disabled=state["is_syncing"]):
        res_flag = trigger_background_sync(force=True)
        if res_flag.startswith("cooldown:"):
            st.toast(f"Datos recientes. Espera {res_flag.split(':')[1]} s antes de actualizar de nuevo.")
        elif res_flag == "started":
            st.toast("Actualización incremental iniciada en segundo plano.")
            st.rerun()

if state["last_error"]:
    st.warning(f"Detalle del error de sincronización: {state['last_error']}")

ds = state["data"]


# ============================================================================
# 主导航模块（7 个专业视图）
# ============================================================================
tabs = st.tabs([
    "Anual",
    "Mensual",
    "Calendario Facturación",
    "Calendario Primera Visita",
    "Comparativa de Periodos",
    "Referidores y Campañas",
    "Frecuencia Horaria",
])


# -------------------- 1. Anual --------------------
with tabs[0]:
    fact_df = ds["ingresos_anual_total"]
    pv_df = ds["primera_anual_total"]

    cur_fact = float(fact_df.loc[fact_df["year"] == cur_year, "Facturado"].sum())
    prev_fact = float(fact_df.loc[fact_df["year"] == cur_year - 1, "Facturado"].sum())
    if prev_fact:
        pct_f = (cur_fact - prev_fact) / prev_fact * 100
        delta_f_txt = f"{pct_f:+.1f}% vs {cur_year - 1}"
        tone_f = "pos" if pct_f >= 0 else "neg"
    else:
        delta_f_txt, tone_f = "Sin comparativa previa", "neu"

    cur_pv = int(pv_df.loc[pv_df["year"] == cur_year, "n"].sum())
    prev_pv = int(pv_df.loc[pv_df["year"] == cur_year - 1, "n"].sum())
    if prev_pv:
        pct_p = (cur_pv - prev_pv) / prev_pv * 100
        delta_p_txt = f"{pct_p:+.1f}% vs {cur_year - 1}"
        tone_p = "pos" if pct_p >= 0 else "neg"
    else:
        delta_p_txt, tone_p = "Sin comparativa previa", "neu"

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card(f"Facturación {cur_year}", f"{fmt_es_int(cur_fact)} €", delta_f_txt, tone_f)
    with k2:
        render_kpi_card(f"Primeras Visitas {cur_year}", fmt_es_int(cur_pv), delta_p_txt, tone_p)
    with k3:
        render_kpi_card("Facturación Acumulada", f"{fmt_es_int(fact_df['Facturado'].sum())} €", f"Periodo {year_span}", "neu")
    with k4:
        render_kpi_card("Primeras Acumuladas", fmt_es_int(pv_df["n"].sum()), f"Periodo {year_span}", "neu")

    st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            render_annual_bar(fact_df, "Año", "Facturado (€)", "Facturado Total Anual", "Facturado", "anual_fact_tot")
        with st.container(border=True):
            render_annual_bar(pv_df, "Año", "Primera Visita", "Primera Visita Total por Año", "n", "anual_pv_tot")
    with c2:
        with st.container(border=True):
            render_annual_bar_clinic(ds["ingresos_anual_clinica"], "Año", "Facturado (€)", "Facturado Anual por Clínica", "Facturado", "anual_fact_cli")
        with st.container(border=True):
            render_annual_bar_clinic(ds["primera_anual_clinica"], "Año", "Primera Visita", "Primera Visita Anual por Clínica", "n", "anual_pv_cli")


# -------------------- 2. Mensual --------------------
with tabs[1]:
    m_tabs = st.tabs(["Facturación", "Facturación de Primeras", "Primera Visita"])
    with m_tabs[0]:
        c1, c2 = st.columns(2)
        with c1:
            with st.container(border=True):
                render_monthly_lines_multi(ds["ingresos_m_total"], "Facturado Total por Mes", "Facturado (€)", True, "m_fact_tot")
        with c2:
            with st.container(border=True):
                render_monthly_lines_by_clinic(ds["ingresos_m_clinica"], "Facturado Mensual por Clínica", "Facturado (€)", True, "m_fact_cli")
    with m_tabs[1]:
        c1, c2 = st.columns(2)
        with c1:
            with st.container(border=True):
                render_monthly_lines_multi(ds["primera_fact_m_total"], "Facturado Total de Primeras por Mes", "Facturado (€)", True, "m_pf_tot")
        with c2:
            with st.container(border=True):
                render_monthly_lines_by_clinic(ds["primera_fact_m_clinica"], "Facturado de Primeras Mensual por Clínica", "Facturado (€)", True, "m_pf_cli")
    with m_tabs[2]:
        c1, c2 = st.columns(2)
        with c1:
            with st.container(border=True):
                render_monthly_lines_multi(ds["primera_m_total"], "Primera Visita Total por Mes", "Primera Visita", False, "m_pv_tot")
        with c2:
            with st.container(border=True):
                render_monthly_lines_by_clinic(ds["primera_m_clinica"], "Primera Visita Mensual por Clínica", "Primera Visita", False, "m_pv_cli")


# -------------------- 3. Calendario Facturación --------------------
with tabs[2]:
    fc_tabs = st.tabs(["Central", "Lucero", "Leyva"])
    for tab, clinic in zip(fc_tabs, ["CENTRAL", "LUCERO", "LEYVA"]):
        with tab:
            with st.container(border=True):
                sub = ds["ingresos_calendario"]
                render_calendar_heat(sub[sub["clinic_name"] == clinic], "effective_date", "Facturado", f"{clinic} · Facturado (€)", f"cal_f_{clinic}")


# -------------------- 4. Calendario Primera Visita --------------------
with tabs[3]:
    pc_tabs = st.tabs(["Central", "Lucero", "Leyva"])
    for tab, clinic in zip(pc_tabs, ["CENTRAL", "LUCERO", "LEYVA"]):
        with tab:
            with st.container(border=True):
                sub = ds["primera_calendario"]
                render_calendar_heat(sub[sub["clinic_name"] == clinic], "created_at", "n", f"{clinic} · Primera Visita", f"cal_pv_{clinic}")


# -------------------- 5. Comparativa de Periodos --------------------
def compare_sum_df(df: pd.DataFrame, date_col: str, val_col: str, r1: tuple, r2: tuple) -> pd.DataFrame:
    d1 = filter_by_date(df, date_col, r1[0], r1[1]).groupby("clinic_name", as_index=False)[val_col].sum().rename(columns={val_col: "Periodo1"})
    d2 = filter_by_date(df, date_col, r2[0], r2[1]).groupby("clinic_name", as_index=False)[val_col].sum().rename(columns={val_col: "Periodo2"})
    m = pd.merge(d1, d2, on="clinic_name", how="outer").fillna(0)
    return m.sort_values("clinic_name")


with tabs[4]:
    ps_tabs = st.tabs(["Primera Visita", "Facturación", "Primeras por Referidor Externo", "Facturación por Referidor Externo"])

    with ps_tabs[0]:
        col_f, col_c = st.columns([1, 3.2])
        with col_f:
            with st.container(border=True):
                st.markdown('<div class="section-caption">Parámetros de Comparativa</div>', unsafe_allow_html=True)
                r1 = st.date_input("Periodo 1:", value=(prev_start, prev_end), key="pv_r1")
                r2 = st.date_input("Periodo 2:", value=(ytd_start, today), key="pv_r2")
        if len(r1) == 2 and len(r2) == 2:
            res = compare_sum_df(ds["primera_calendario"], "created_at", "n", r1, r2)
            with col_c:
                c1, c2 = st.columns(2)
                with c1:
                    with st.container(border=True):
                        render_period_compare_bar(["Total Clínicas"], [res["Periodo1"].sum()], [res["Periodo2"].sum()],
                                                  "Comparación Total de Primeras Visitas", "Primeras Visitas", False, "cmp_pv_tot")
                with c2:
                    with st.container(border=True):
                        render_period_compare_bar(res["clinic_name"].tolist(), res["Periodo1"].tolist(), res["Periodo2"].tolist(),
                                                  "Comparación de Primeras Visitas por Clínica", "Primeras Visitas", False, "cmp_pv_cli")

    with ps_tabs[1]:
        col_f, col_c = st.columns([1, 3.2])
        with col_f:
            with st.container(border=True):
                st.markdown('<div class="section-caption">Parámetros de Comparativa</div>', unsafe_allow_html=True)
                r3 = st.date_input("Periodo 1:", value=(prev_start, prev_end), key="f_r1")
                r4 = st.date_input("Periodo 2:", value=(ytd_start, today), key="f_r2")
        if len(r3) == 2 and len(r4) == 2:
            res = compare_sum_df(ds["ingresos_calendario"], "effective_date", "Facturado", r3, r4)
            with col_c:
                c1, c2 = st.columns(2)
                with c1:
                    with st.container(border=True):
                        render_period_compare_bar(["Total Clínicas"], [res["Periodo1"].sum()], [res["Periodo2"].sum()],
                                                  "Comparación Total de Facturación", "Importe (€)", True, "cmp_f_tot")
                with c2:
                    with st.container(border=True):
                        render_period_compare_bar(res["clinic_name"].tolist(), res["Periodo1"].tolist(), res["Periodo2"].tolist(),
                                                  "Comparación de Facturación por Clínica", "Importe (€)", True, "cmp_f_cli")

    with ps_tabs[2]:
        col_f, col_c = st.columns([1, 3.2])
        with col_f:
            with st.container(border=True):
                st.markdown('<div class="section-caption">Parámetros de Comparativa</div>', unsafe_allow_html=True)
                pr1 = st.date_input("Periodo 1:", value=(prev_start, prev_end), key="pvref_r1")
                pr2 = st.date_input("Periodo 2:", value=(ytd_start, today), key="pvref_r2")
        if len(pr1) == 2 and len(pr2) == 2:
            df_ref = ds["pacientes_referidor"]
            d1 = filter_by_date(df_ref, "date", pr1[0], pr1[1])[["clinic_name", "referidor", "n"]].rename(columns={"n": "valor"})
            d1["periodo"] = 1
            d2 = filter_by_date(df_ref, "date", pr2[0], pr2[1])[["clinic_name", "referidor", "n"]].rename(columns={"n": "valor"})
            d2["periodo"] = 2
            comb = pd.concat([d1, d2], ignore_index=True)
            with col_c:
                c1, c2 = st.columns(2)
                with c1:
                    with st.container(border=True):
                        render_stacked_total(comb, "Primeras por Referidor Externo", "Primeras", False, "stk_pv_tot")
                with c2:
                    with st.container(border=True):
                        render_stacked_clinic_timeline(comb, "Primeras por Referidor Externo y Clínica", "Primeras", False, "stk_pv_cli")

    with ps_tabs[3]:
        col_f, col_c = st.columns([1, 3.2])
        with col_f:
            with st.container(border=True):
                st.markdown('<div class="section-caption">Parámetros de Comparativa</div>', unsafe_allow_html=True)
                fr1 = st.date_input("Periodo 1:", value=(prev_start, prev_end), key="fref_r1")
                fr2 = st.date_input("Periodo 2:", value=(ytd_start, today), key="fref_r2")
        if len(fr1) == 2 and len(fr2) == 2:
            df_fref = ds["facturacion_referidor"]
            d1 = filter_by_date(df_fref, "date", fr1[0], fr1[1])[["clinic_name", "referidor", "amount"]].rename(columns={"amount": "valor"})
            d1["periodo"] = 1
            d2 = filter_by_date(df_fref, "date", fr2[0], fr2[1])[["clinic_name", "referidor", "amount"]].rename(columns={"amount": "valor"})
            d2["periodo"] = 2
            comb = pd.concat([d1, d2], ignore_index=True)
            with col_c:
                c1, c2 = st.columns(2)
                with c1:
                    with st.container(border=True):
                        render_stacked_total(comb, "Facturación por Referidor Externo", "Importe (€)", True, "stk_f_tot")
                with c2:
                    with st.container(border=True):
                        render_stacked_clinic_timeline(comb, "Facturación por Referidor Externo y Clínica", "Importe (€)", True, "stk_f_cli")


# -------------------- 6. Referidores y Campañas --------------------
with tabs[5]:
    rc_tabs = st.tabs(["Ref. Externo (Primeras Visitas)", "Primera Visita (Campaña)", "Facturación (Tipo Paciente)"])

    with rc_tabs[0]:
        col_f, col_c = st.columns([1, 3.2])
        with col_f:
            with st.container(border=True):
                st.markdown('<div class="section-caption">Filtro de Periodo</div>', unsafe_allow_html=True)
                dr5 = st.date_input("Seleccionar Periodo:", value=(ytd_start, today), key="ref_r5")
        if len(dr5) == 2:
            sub = filter_by_date(ds["pacientes_referidor"], "date", dr5[0], dr5[1])
            with col_c:
                c1, c2 = st.columns(2)
                with c1:
                    with st.container(border=True):
                        tot = sub.groupby("referidor", as_index=False)["n"].sum()
                        render_pie(tot, "referidor", "n", "Primeras Visitas por Referidor Externo", "pie_ref_tot", radius=["40%", "68%"])
                with c2:
                    with st.container(border=True):
                        cli = sub.groupby(["clinic_name", "referidor"], as_index=False)["n"].sum()
                        render_pie_timeline(cli, "clinic_name", "referidor", "n", "Primeras Visitas por Referidor Externo y Clínica", "pie_ref_cli", radius=["40%", "68%"])

    with rc_tabs[1]:
        c1, c2 = st.columns(2)
        with c1:
            with st.container(border=True):
                render_campaign_chart(ds["eficiente_campana_ano"], "Campañas (FACEBOOK ADS, INTERNET, TIKTOK) - Total", "camp_tot")
            with st.container(border=True):
                sub_lu = ds["eficiente_campana_ano_clinica"]
                render_campaign_chart(sub_lu[sub_lu["name"] == "LUCERO"], "Campañas (FACEBOOK ADS, INTERNET, TIKTOK) - LUCERO", "camp_luc")
        with c2:
            sub_ce = ds["eficiente_campana_ano_clinica"]
            with st.container(border=True):
                render_campaign_chart(sub_ce[sub_ce["name"] == "CENTRAL"], "Campañas (FACEBOOK ADS, INTERNET, TIKTOK) - CENTRAL", "camp_cen")
            with st.container(border=True):
                render_campaign_chart(sub_ce[sub_ce["name"] == "LEYVA"], "Campañas (FACEBOOK ADS, INTERNET, TIKTOK) - LEYVA", "camp_ley")

    with rc_tabs[2]:
        col_f, col_c = st.columns([1, 3.2])
        with col_f:
            with st.container(border=True):
                st.markdown('<div class="section-caption">Filtro de Periodo</div>', unsafe_allow_html=True)
                dr6 = st.date_input("Seleccionar Periodo:", value=(ytd_start, today), key="ref_r6")
        if len(dr6) == 2:
            sub = filter_by_date(ds["facturacion_tipo_paciente"], "effective_date", dr6[0], dr6[1])
            with col_c:
                c1, c2 = st.columns(2)
                with c1:
                    with st.container(border=True):
                        tot_amt = sub.groupby("patient_referrer.first_name", as_index=False)["amount"].sum()
                        tot_amt["amount"] = tot_amt["amount"].round(2)
                        render_pie(tot_amt, "patient_referrer.first_name", "amount", "Facturación por Tipo de Pacientes",
                                   "pie_tp_amt", radius=["40%", "68%"], formatter="{b} ({c} €) \n {d}%")
                with c2:
                    with st.container(border=True):
                        tot_cnt = sub.groupby("patient_referrer.first_name", as_index=False)["patient_id"].nunique().rename(columns={"patient_id": "patients"})
                        render_pie(tot_cnt, "patient_referrer.first_name", "patients", "Nº Pacientes Pagados por Tipo de Pacientes",
                                   "pie_tp_cnt", radius=["40%", "68%"])


# -------------------- 7. Frecuencia Horaria --------------------
with tabs[6]:
    fq_tabs = st.tabs(["Días de Semana", "Horas", "Días de Semana y Horas"])
    with fq_tabs[0]:
        c1, c2 = st.columns(2)
        with c1:
            with st.container(border=True):
                render_pie(ds["weekday"], "weekdays", "Primeras", "Primeras por Días de Semana (2020 - Actual)",
                           "fq_wd", rose=True, formatter="{b} {c} \n {d}%")
        with c2:
            with st.container(border=True):
                render_pie_timeline(ds["weekday_clinic"], "name", "weekdays", "Primeras", "Primeras por Clínica y Días de Semana (2020 - Actual)",
                                    "fq_wd_c", rose=True, formatter="{b} {c} \n {d}%")
    with fq_tabs[1]:
        c1, c2 = st.columns(2)
        with c1:
            with st.container(border=True):
                render_simple_bar(ds["horas"], "hour", "Primeras", "Primeras por Horas (2020 - Actual)", "fq_hr")
        with c2:
            with st.container(border=True):
                render_bar_timeline(ds["horas_clinic"], "name", "hour", "Primeras", "Primeras por Clínica y Horas (2020 - Actual)", "fq_hr_c")
    with fq_tabs[2]:
        c1, c2 = st.columns(2)
        with c1:
            with st.container(border=True):
                render_bar_timeline(ds["weekday_horas"], "weekday", "hour", "Primeras",
                                    "Primeras por Días de Semana y Horas (2020 - Actual)", "fq_wd_hr", groups_order=DIAS_ES)
        with c2:
            with st.container(border=True):
                whc = ds["weekday_horas_c"]
                clinic_cols = [c for c in whc.columns if c not in ("weekday", "hour")]
                render_grouped_bar_timeline(whc, "weekday", "hour", clinic_cols,
                                            "Primeras por Días, Horas y Clínicas (2020 - Actual)", "fq_wd_hr_c", groups_order=DIAS_ES)