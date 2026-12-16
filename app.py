import hmac
import json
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
    get_supabase_cfg,
    load_dashboard_cache,
    now_madrid,
    to_madrid,
    today_madrid,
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

today = today_madrid()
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
# 企业级 UI 样式表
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
  padding-bottom: 2rem !important;
  max-width: 1500px;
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
  gap: 16px;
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
  color: rgba(255, 255, 255, 0.80);
  margin-top: 3px;
}

.header-right-info {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.user-pill {
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.16);
  padding: 6px 12px;
  border-radius: 999px;
  font-size: 0.76rem;
  font-weight: 500;
  color: #E2E8F0;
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
  max-width: 440px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
  flex-shrink: 0;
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

.locked-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  background-color: #F8FAFC;
  border: 1px dashed #CBD5E1;
  border-radius: 8px;
  padding: 48px 24px;
  min-height: 220px;
}
.locked-title {
  font-size: 0.95rem;
  font-weight: 600;
  color: #334155;
  margin-bottom: 6px;
}
.locked-desc {
  font-size: 0.82rem;
  color: #64748B;
  max-width: 360px;
}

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
  margin-bottom: 6px;
}

.app-footer {
  margin-top: 2.5rem;
  padding-top: 1rem;
  border-top: 1px solid #E2E8F0;
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 0.76rem;
  color: #64748B;
}
</style>
""", unsafe_allow_html=True)


# ============================================================================
# 多用户角色权限体系
# ============================================================================
def get_auth_users() -> dict:
    try:
        if "auth_users" in st.secrets:
            raw = st.secrets["auth_users"]
            return {str(k): dict(v) for k, v in raw.items()}
    except Exception:
        pass
    raw_json = get_secret("AUTH_USERS_JSON")
    if raw_json:
        try:
            return json.loads(raw_json)
        except Exception:
            pass
    return {}


def check_auth() -> bool:
    users = get_auth_users()
    app_pwd = get_secret("APP_PASSWORD")

    # 1. 已配置多用户表 [auth_users]
    if users:
        if st.session_state.get("authenticated") and st.session_state.get("user"):
            return True

        st.markdown("<div style='height: 9vh;'></div>", unsafe_allow_html=True)
        _, mid, _ = st.columns([1.15, 1, 1.15])
        with mid:
            with st.container(border=True):
                st.markdown("#### Acceso Corporativo")
                st.caption(f"Cuadro de Mando Clínicas · {year_span} · Autor: Hao Li")
                uname = st.text_input("Usuario", placeholder="Introduce tu usuario")
                pwd = st.text_input("Contraseña", type="password", placeholder="Introduce tu clave")
                if st.button("Iniciar sesión", type="primary", use_container_width=True):
                    u_clean = uname.strip()
                    if u_clean in users:
                        expected_pwd = str(users[u_clean].get("password", ""))
                        if expected_pwd and hmac.compare_digest(pwd, expected_pwd):
                            u_cfg = users[u_clean]
                            st.session_state["authenticated"] = True
                            st.session_state["user"] = {
                                "username": u_clean,
                                "name": str(u_cfg.get("name", u_clean)),
                                "role": str(u_cfg.get("role", "limited")),
                                "allowed": [str(x) for x in u_cfg.get("allowed", [])],
                            }
                            st.rerun()
                    st.error("Usuario o contraseña incorrectos.")
        return False

    # 2. 兼容单密码 APP_PASSWORD 模式（默认全权限）
    if app_pwd:
        if st.session_state.get("authenticated"):
            if "user" not in st.session_state:
                st.session_state["user"] = {"username": "admin", "name": "Hao Li", "role": "full", "allowed": ["*"]}
            return True

        st.markdown("<div style='height: 9vh;'></div>", unsafe_allow_html=True)
        _, mid, _ = st.columns([1.15, 1, 1.15])
        with mid:
            with st.container(border=True):
                st.markdown("#### Acceso Corporativo")
                st.caption(f"Cuadro de Mando Clínicas · {year_span} · Autor: Hao Li")
                pwd = st.text_input("Contraseña de acceso", type="password", placeholder="Introduce tu clave")
                if st.button("Iniciar sesión", type="primary", use_container_width=True):
                    if hmac.compare_digest(pwd, app_pwd):
                        st.session_state["authenticated"] = True
                        st.session_state["user"] = {"username": "admin", "name": "Hao Li", "role": "full", "allowed": ["*"]}
                        st.rerun()
                    else:
                        st.error("Credenciales incorrectas.")
        return False

    # 3. 未设置任何密码时默认允许
    st.session_state["user"] = {"username": "admin", "name": "Hao Li", "role": "full", "allowed": ["*"]}
    return True


def has_perm(perm_key: str) -> bool:
    u = st.session_state.get("user", {})
    if u.get("role") == "full":
        return True
    allowed = u.get("allowed", [])
    return "*" in allowed or perm_key in allowed


def is_full_access() -> bool:
    return has_perm("*")


def render_locked_card(title: str = ""):
    header_html = f'<div class="locked-title">{title} · Acceso restringido</div>' if title else '<div class="locked-title">Acceso restringido</div>'
    st.markdown(
        f'<div class="locked-card">'
        f'{header_html}'
        f'<div class="locked-desc">Tu usuario no tiene permisos para visualizar este gráfico. Solicita autorización al administrador.</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


if not check_auth():
    st.stop()


# ============================================================================
# 全局缓存与后台增量同步 (马德里时间)
# ============================================================================
@st.cache_resource
def get_shared_state() -> dict:
    sb_cfg = get_supabase_cfg()
    disk = load_dashboard_cache(sb_cfg=sb_cfg)
    return {
        "data": disk["data"] if disk else None,
        "last_updated": to_madrid(disk["updated_at"]) if disk else None,
        "is_syncing": False,
        "sync_msg": "",
        "sync_pct": 0,
        "last_error": None,
        "lock": threading.Lock(),
    }


def trigger_background_sync(force: bool = False) -> str:
    state = get_shared_state()
    with state["lock"]:
        if state["is_syncing"]:
            return "already_running"

        last_upd = to_madrid(state["last_updated"])
        cur_now = now_madrid()

        if not force and last_upd is not None:
            age_h = (cur_now - last_upd).total_seconds() / 3600.0
            if age_h < CACHE_TTL_HOURS:
                return "fresh"

        if force and last_upd is not None:
            secs = (cur_now - last_upd).total_seconds()
            if secs < FORCE_COOLDOWN_SEC:
                return f"cooldown:{int(FORCE_COOLDOWN_SEC - secs)}"

        try:
            headers = get_api_headers()
            sb_cfg = get_supabase_cfg()
        except Exception as e:
            state["last_error"] = str(e)
            return "config_error"

        state["is_syncing"] = True
        state["sync_msg"] = "Iniciando sincronización..."
        state["sync_pct"] = 5
        state["last_error"] = None

    def _on_progress(msg: str, val: float):
        with state["lock"]:
            state["sync_msg"] = msg
            state["sync_pct"] = max(0, min(100, int(round(val * 100))))

    def _worker():
        try:
            new_data = fetch_and_prepare_data(
                progress_cb=_on_progress,
                headers=headers,
                sb_cfg=sb_cfg,
            )
            with state["lock"]:
                state["data"] = new_data
                state["last_updated"] = now_madrid()
                state["sync_msg"] = "Datos actualizados."
                state["sync_pct"] = 100
        except Exception as e:
            with state["lock"]:
                state["last_error"] = str(e)
        finally:
            with state["lock"]:
                state["is_syncing"] = False

    threading.Thread(target=_worker, daemon=True).start()
    return "started"


def fmt_es_int(val: float) -> str:
    return f"{round(val):,}".replace(",", ".")


def fmt_es_pct(pct: float) -> str:
    return f"{pct:+.1f}%".replace(".", ",")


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
            sb_cfg = get_supabase_cfg()
            res = fetch_and_prepare_data(
                progress_cb=lambda msg, val: prog.progress(min(max(val, 0.0), 1.0), text=msg),
                headers=headers,
                sb_cfg=sb_cfg,
            )
            with state["lock"]:
                state["data"] = res
                state["last_updated"] = now_madrid()
            st.rerun()
        except Exception as e:
            st.error(f"Error al inicializar datos: {e}")
            st.stop()
        finally:
            prog.empty()


# ============================================================================
# 顶部企业级标题栏 + 马德里时间 + 局部自动刷新
# ============================================================================
if state["is_syncing"]:
    st.session_state["was_syncing"] = True

run_interval = 2 if state["is_syncing"] else None
auth_enabled = bool(get_auth_users() or get_secret("APP_PASSWORD"))
current_user = st.session_state.get("user", {})


@st.fragment(run_every=run_interval)
def render_header_bar():
    with state["lock"]:
        is_syncing = state["is_syncing"]
        last_err = state["last_error"]
        last_upd = to_madrid(state["last_updated"])
        sync_msg = state.get("sync_msg", "Sincronizando en segundo plano...")
        sync_pct = state.get("sync_pct", 0)

    if st.session_state.get("was_syncing") and not is_syncing:
        st.session_state["was_syncing"] = False
        if not last_err:
            st.session_state["sync_just_done"] = True
        st.rerun()

    if is_syncing:
        dot_cls = "dot-sync"
        status_text = f"Sincronizando ({sync_pct}%) · {sync_msg}"
    elif last_err:
        dot_cls = "dot-err"
        status_text = "Error en la última sincronización"
    elif last_upd:
        dot_cls = "dot-ok"
        status_text = f"Actualizado: {last_upd.strftime('%d/%m/%Y %H:%M')} (Madrid)"
    else:
        dot_cls = "dot-sync"
        status_text = "Sin datos"

    user_badge_html = (
        f'<div class="user-pill">Usuario: {current_user.get("name", "")}</div>'
        if auth_enabled else ""
    )

    if is_full_access() and auth_enabled:
        h_left, h_btn1, h_btn2 = st.columns([5.2, 1.1, 0.9], vertical_alignment="center")
    elif is_full_access():
        h_left, h_btn1 = st.columns([5.8, 1.2], vertical_alignment="center")
        h_btn2 = None
    elif auth_enabled:
        h_left, h_btn2 = st.columns([6.0, 1.0], vertical_alignment="center")
        h_btn1 = None
    else:
        h_left = st.container()
        h_btn1 = h_btn2 = None

    with h_left:
        st.markdown(
            f'<div class="exec-header">'
            f'<div>'
            f'<div class="exec-title">Cuadro de Mando Clínicas · {year_span}</div>'
            f'<div class="exec-subtitle">Análisis de Facturación, Primeras Visitas y Captación · Autor: Hao Li</div>'
            f'</div>'
            f'<div class="header-right-info">'
            f'{user_badge_html}'
            f'<div class="status-badge" title="{status_text}"><span class="dot {dot_cls}"></span><span>{status_text}</span></div>'
            f'</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

    if h_btn1 is not None:
        with h_btn1:
            if st.button("Actualizar datos", use_container_width=True, disabled=is_syncing):
                res_flag = trigger_background_sync(force=True)
                if res_flag.startswith("cooldown:"):
                    st.toast(f"Datos recientes. Espera {res_flag.split(':')[1]} s antes de actualizar de nuevo.")
                elif res_flag == "started":
                    st.session_state["was_syncing"] = True
                    st.toast("Actualización incremental iniciada en segundo plano.")
                    st.rerun()

    if h_btn2 is not None:
        with h_btn2:
            if st.button("Cerrar sesión", use_container_width=True):
                st.session_state.pop("authenticated", None)
                st.session_state.pop("user", None)
                st.rerun()


render_header_bar()

if st.session_state.pop("sync_just_done", False):
    st.toast("Datos actualizados correctamente.")

if state["last_error"] and is_full_access():
    st.warning(f"Detalle del error de sincronización: {state['last_error']}")

ds = state["data"]


# ============================================================================
# 主导航模块（按权限渲染）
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
        delta_f_txt = f"{fmt_es_pct(pct_f)} vs {cur_year - 1}"
        tone_f = "pos" if pct_f >= 0 else "neg"
    else:
        delta_f_txt, tone_f = "Sin comparativa previa", "neu"

    cur_pv = int(pv_df.loc[pv_df["year"] == cur_year, "n"].sum())
    prev_pv = int(pv_df.loc[pv_df["year"] == cur_year - 1, "n"].sum())
    if prev_pv:
        pct_p = (cur_pv - prev_pv) / prev_pv * 100
        delta_p_txt = f"{fmt_es_pct(pct_p)} vs {cur_year - 1}"
        tone_p = "pos" if pct_p >= 0 else "neg"
    else:
        delta_p_txt, tone_p = "Sin comparativa previa", "neu"

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        if has_perm("anual_fact"):
            render_kpi_card(f"Facturación {cur_year}", f"{fmt_es_int(cur_fact)} €", delta_f_txt, tone_f)
        else:
            render_kpi_card(f"Facturación {cur_year}", "Restringido", "Sin autorización", "neu")
    with k2:
        if has_perm("anual_pv"):
            render_kpi_card(f"Primeras Visitas {cur_year}", fmt_es_int(cur_pv), delta_p_txt, tone_p)
        else:
            render_kpi_card(f"Primeras Visitas {cur_year}", "Restringido", "Sin autorización", "neu")
    with k3:
        if has_perm("anual_fact"):
            render_kpi_card("Facturación Acumulada", f"{fmt_es_int(fact_df['Facturado'].sum())} €", f"Periodo {year_span}", "neu")
        else:
            render_kpi_card("Facturación Acumulada", "Restringido", "Sin autorización", "neu")
    with k4:
        if has_perm("anual_pv"):
            render_kpi_card("Primeras Acumuladas", fmt_es_int(pv_df["n"].sum()), f"Periodo {year_span}", "neu")
        else:
            render_kpi_card("Primeras Acumuladas", "Restringido", "Sin autorización", "neu")

    st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            if has_perm("anual_fact"):
                render_annual_bar(fact_df, "Año", "Facturado (€)", "Facturado Total Anual", "Facturado", "anual_fact_tot", is_euro=True)
            else:
                render_locked_card("Facturado Total Anual")
        with st.container(border=True):
            if has_perm("anual_pv"):
                render_annual_bar(pv_df, "Año", "Primeras visitas", "Primera Visita Total por Año", "n", "anual_pv_tot", is_euro=False)
            else:
                render_locked_card("Primera Visita Total por Año")
    with c2:
        with st.container(border=True):
            if has_perm("anual_fact"):
                render_annual_bar_clinic(ds["ingresos_anual_clinica"], "Año", "Facturado (€)", "Facturado Anual por Clínica", "Facturado", "anual_fact_cli", is_euro=True)
            else:
                render_locked_card("Facturado Anual por Clínica")
        with st.container(border=True):
            if has_perm("anual_pv"):
                render_annual_bar_clinic(ds["primera_anual_clinica"], "Año", "Primeras visitas", "Primera Visita Anual por Clínica", "n", "anual_pv_cli", is_euro=False)
            else:
                render_locked_card("Primera Visita Anual por Clínica")


# -------------------- 2. Mensual --------------------
with tabs[1]:
    m_tabs = st.tabs(["Facturación", "Facturación de Primeras", "Primera Visita"])
    with m_tabs[0]:
        if has_perm("mensual_fact"):
            with st.container(border=True):
                render_monthly_lines_multi(ds["ingresos_m_total"], "Facturado Total por Mes", "Facturado (€)", True, "m_fact_tot")
            with st.container(border=True):
                render_monthly_lines_by_clinic(ds["ingresos_m_clinica"], "Facturado Mensual por Clínica", "Facturado (€)", True, "m_fact_cli")
        else:
            with st.container(border=True):
                render_locked_card("Facturación Mensual")
    with m_tabs[1]:
        if has_perm("mensual_fact_pv"):
            with st.container(border=True):
                render_monthly_lines_multi(ds["primera_fact_m_total"], "Facturado Total de Primeras por Mes", "Facturado (€)", True, "m_pf_tot")
            with st.container(border=True):
                render_monthly_lines_by_clinic(ds["primera_fact_m_clinica"], "Facturado de Primeras Mensual por Clínica", "Facturado (€)", True, "m_pf_cli")
        else:
            with st.container(border=True):
                render_locked_card("Facturación Mensual de Primeras")
    with m_tabs[2]:
        if has_perm("mensual_pv"):
            with st.container(border=True):
                render_monthly_lines_multi(ds["primera_m_total"], "Primera Visita Total por Mes", "Primeras visitas", False, "m_pv_tot")
            with st.container(border=True):
                render_monthly_lines_by_clinic(ds["primera_m_clinica"], "Primera Visita Mensual por Clínica", "Primeras visitas", False, "m_pv_cli")
        else:
            with st.container(border=True):
                render_locked_card("Primera Visita Mensual")


# -------------------- 3. Calendario Facturación --------------------
with tabs[2]:
    if has_perm("cal_fact"):
        fc_tabs = st.tabs(["Central", "Lucero", "Leyva"])
        for tab, clinic in zip(fc_tabs, ["CENTRAL", "LUCERO", "LEYVA"]):
            with tab:
                with st.container(border=True):
                    sub = ds["ingresos_calendario"]
                    render_calendar_heat(sub[sub["clinic_name"] == clinic], "effective_date", "Facturado", f"{clinic} · Facturado (€)", f"cal_f_{clinic}", is_euro=True)
    else:
        with st.container(border=True):
            render_locked_card("Calendario Diario de Facturación")


# -------------------- 4. Calendario Primera Visita --------------------
with tabs[3]:
    if has_perm("cal_pv"):
        pc_tabs = st.tabs(["Central", "Lucero", "Leyva"])
        for tab, clinic in zip(pc_tabs, ["CENTRAL", "LUCERO", "LEYVA"]):
            with tab:
                with st.container(border=True):
                    sub = ds["primera_calendario"]
                    render_calendar_heat(sub[sub["clinic_name"] == clinic], "created_at", "n", f"{clinic} · Primera Visita", f"cal_pv_{clinic}", is_euro=False)
    else:
        with st.container(border=True):
            render_locked_card("Calendario Diario de Primera Visita")


# -------------------- 5. Comparativa de Periodos --------------------
def compare_sum_df(df: pd.DataFrame, date_col: str, val_col: str, r1: tuple, r2: tuple) -> pd.DataFrame:
    d1 = filter_by_date(df, date_col, r1[0], r1[1]).groupby("clinic_name", as_index=False)[val_col].sum().rename(columns={val_col: "Periodo1"})
    d2 = filter_by_date(df, date_col, r2[0], r2[1]).groupby("clinic_name", as_index=False)[val_col].sum().rename(columns={val_col: "Periodo2"})
    m = pd.merge(d1, d2, on="clinic_name", how="outer").fillna(0)
    return m.sort_values("clinic_name")


with tabs[4]:
    ps_tabs = st.tabs(["Primera Visita", "Facturación", "Primeras por Referidor Externo", "Facturación por Referidor Externo"])

    with ps_tabs[0]:
        if has_perm("cmp_pv"):
            with st.container(border=True):
                st.markdown('<div class="section-caption">Parámetros de Comparativa</div>', unsafe_allow_html=True)
                f1, f2 = st.columns(2)
                with f1:
                    r1 = st.date_input("Periodo 1:", value=(prev_start, prev_end), key="pv_r1")
                with f2:
                    r2 = st.date_input("Periodo 2:", value=(ytd_start, today), key="pv_r2")
            if len(r1) == 2 and len(r2) == 2:
                res = compare_sum_df(ds["primera_calendario"], "created_at", "n", r1, r2)
                c1, c2 = st.columns(2)
                with c1:
                    with st.container(border=True):
                        render_period_compare_bar(["Total Clínicas"], [res["Periodo1"].sum()], [res["Periodo2"].sum()],
                                                  "Comparación Total de Primeras Visitas", "Primeras Visitas", False, "cmp_pv_tot")
                with c2:
                    with st.container(border=True):
                        render_period_compare_bar(res["clinic_name"].tolist(), res["Periodo1"].tolist(), res["Periodo2"].tolist(),
                                                  "Comparación de Primeras Visitas por Clínica", "Primeras Visitas", False, "cmp_pv_cli")
        else:
            with st.container(border=True):
                render_locked_card("Comparativa de Primera Visita")

    with ps_tabs[1]:
        if has_perm("cmp_fact"):
            with st.container(border=True):
                st.markdown('<div class="section-caption">Parámetros de Comparativa</div>', unsafe_allow_html=True)
                f1, f2 = st.columns(2)
                with f1:
                    r3 = st.date_input("Periodo 1:", value=(prev_start, prev_end), key="f_r1")
                with f2:
                    r4 = st.date_input("Periodo 2:", value=(ytd_start, today), key="f_r2")
            if len(r3) == 2 and len(r4) == 2:
                res = compare_sum_df(ds["ingresos_calendario"], "effective_date", "Facturado", r3, r4)
                c1, c2 = st.columns(2)
                with c1:
                    with st.container(border=True):
                        render_period_compare_bar(["Total Clínicas"], [res["Periodo1"].sum()], [res["Periodo2"].sum()],
                                                  "Comparación Total de Facturación", "Importe (€)", True, "cmp_f_tot")
                with c2:
                    with st.container(border=True):
                        render_period_compare_bar(res["clinic_name"].tolist(), res["Periodo1"].tolist(), res["Periodo2"].tolist(),
                                                  "Comparación de Facturación por Clínica", "Importe (€)", True, "cmp_f_cli")
        else:
            with st.container(border=True):
                render_locked_card("Comparativa de Facturación")

    with ps_tabs[2]:
        if has_perm("cmp_pv_ref"):
            with st.container(border=True):
                st.markdown('<div class="section-caption">Parámetros de Comparativa</div>', unsafe_allow_html=True)
                f1, f2 = st.columns(2)
                with f1:
                    pr1 = st.date_input("Periodo 1:", value=(prev_start, prev_end), key="pvref_r1")
                with f2:
                    pr2 = st.date_input("Periodo 2:", value=(ytd_start, today), key="pvref_r2")
            if len(pr1) == 2 and len(pr2) == 2:
                df_ref = ds["pacientes_referidor"]
                d1 = filter_by_date(df_ref, "date", pr1[0], pr1[1])[["clinic_name", "referidor", "n"]].rename(columns={"n": "valor"})
                d1["periodo"] = 1
                d2 = filter_by_date(df_ref, "date", pr2[0], pr2[1])[["clinic_name", "referidor", "n"]].rename(columns={"n": "valor"})
                d2["periodo"] = 2
                comb = pd.concat([d1, d2], ignore_index=True)
                c1, c2 = st.columns(2)
                with c1:
                    with st.container(border=True):
                        render_stacked_total(comb, "Primeras por Referidor Externo", "Primeras visitas", False, "stk_pv_tot")
                with c2:
                    with st.container(border=True):
                        render_stacked_clinic_timeline(comb, "Primeras por Referidor Externo y Clínica", "Primeras visitas", False, "stk_pv_cli")
        else:
            with st.container(border=True):
                render_locked_card("Comparativa de Primeras por Referidor Externo")

    with ps_tabs[3]:
        if has_perm("cmp_fact_ref"):
            with st.container(border=True):
                st.markdown('<div class="section-caption">Parámetros de Comparativa</div>', unsafe_allow_html=True)
                f1, f2 = st.columns(2)
                with f1:
                    fr1 = st.date_input("Periodo 1:", value=(prev_start, prev_end), key="fref_r1")
                with f2:
                    fr2 = st.date_input("Periodo 2:", value=(ytd_start, today), key="fref_r2")
            if len(fr1) == 2 and len(fr2) == 2:
                df_fref = ds["facturacion_referidor"]
                d1 = filter_by_date(df_fref, "date", fr1[0], fr1[1])[["clinic_name", "referidor", "amount"]].rename(columns={"amount": "valor"})
                d1["periodo"] = 1
                d2 = filter_by_date(df_fref, "date", fr2[0], fr2[1])[["clinic_name", "referidor", "amount"]].rename(columns={"amount": "valor"})
                d2["periodo"] = 2
                comb = pd.concat([d1, d2], ignore_index=True)
                c1, c2 = st.columns(2)
                with c1:
                    with st.container(border=True):
                        render_stacked_total(comb, "Facturación por Referidor Externo", "Importe (€)", True, "stk_f_tot")
                with c2:
                    with st.container(border=True):
                        render_stacked_clinic_timeline(comb, "Facturación por Referidor Externo y Clínica", "Importe (€)", True, "stk_f_cli")
        else:
            with st.container(border=True):
                render_locked_card("Comparativa de Facturación por Referidor Externo")


# -------------------- 6. Referidores y Campañas --------------------
with tabs[5]:
    rc_tabs = st.tabs(["Ref. Externo (Primeras Visitas)", "Primera Visita (Campaña)", "Facturación (Tipo Paciente)"])

    with rc_tabs[0]:
        if has_perm("ref_pv"):
            with st.container(border=True):
                f1, _ = st.columns([1, 2])
                with f1:
                    st.markdown('<div class="section-caption">Filtro de Periodo</div>', unsafe_allow_html=True)
                    dr5 = st.date_input("Seleccionar Periodo:", value=(ytd_start, today), key="ref_r5")
            if len(dr5) == 2:
                sub = filter_by_date(ds["pacientes_referidor"], "date", dr5[0], dr5[1])
                c1, c2 = st.columns(2)
                with c1:
                    with st.container(border=True):
                        tot = sub.groupby("referidor", as_index=False)["n"].sum()
                        render_pie(tot, "referidor", "n", "Primeras Visitas por Referidor Externo", "pie_ref_tot", radius=["36%", "58%"], mode="int")
                with c2:
                    with st.container(border=True):
                        cli = sub.groupby(["clinic_name", "referidor"], as_index=False)["n"].sum()
                        render_pie_timeline(cli, "clinic_name", "referidor", "n", "Primeras Visitas por Referidor Externo y Clínica", "pie_ref_cli", radius=["34%", "54%"], mode="int")
        else:
            with st.container(border=True):
                render_locked_card("Primeras Visitas por Referidor Externo")

    with rc_tabs[1]:
        if has_perm("campanas"):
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
        else:
            with st.container(border=True):
                render_locked_card("Rendimiento de Campañas")

    with rc_tabs[2]:
        if has_perm("ref_fact_tipo"):
            with st.container(border=True):
                f1, _ = st.columns([1, 2])
                with f1:
                    st.markdown('<div class="section-caption">Filtro de Periodo</div>', unsafe_allow_html=True)
                    dr6 = st.date_input("Seleccionar Periodo:", value=(ytd_start, today), key="ref_r6")
            if len(dr6) == 2:
                sub = filter_by_date(ds["facturacion_tipo_paciente"], "effective_date", dr6[0], dr6[1])
                c1, c2 = st.columns(2)
                with c1:
                    with st.container(border=True):
                        tot_amt = sub.groupby("patient_referrer.first_name", as_index=False)["amount"].sum()
                        tot_amt["amount"] = tot_amt["amount"].round(2)
                        render_pie(tot_amt, "patient_referrer.first_name", "amount", "Facturación por Tipo de Pacientes",
                                   "pie_tp_amt", radius=["36%", "58%"], mode="euro")
                with c2:
                    with st.container(border=True):
                        tot_cnt = sub.groupby("patient_referrer.first_name", as_index=False)["patient_id"].nunique().rename(columns={"patient_id": "patients"})
                        render_pie(tot_cnt, "patient_referrer.first_name", "patients", "Nº Pacientes Pagados por Tipo de Pacientes",
                                   "pie_tp_cnt", radius=["36%", "58%"], mode="int")
        else:
            with st.container(border=True):
                render_locked_card("Facturación por Tipo de Paciente")


# -------------------- 7. Frecuencia Horaria --------------------
with tabs[6]:
    if has_perm("frecuencia"):
        fq_tabs = st.tabs(["Días de Semana", "Horas", "Días de Semana y Horas"])
        with fq_tabs[0]:
            c1, c2 = st.columns(2)
            with c1:
                with st.container(border=True):
                    render_pie(ds["weekday"], "weekdays", "Primeras", "Primeras por Días de Semana (2020 - Actual)",
                               "fq_wd", rose=True, radius=["16%", "58%"], mode="rose")
            with c2:
                with st.container(border=True):
                    render_pie_timeline(ds["weekday_clinic"], "name", "weekdays", "Primeras", "Primeras por Clínica y Días de Semana (2020 - Actual)",
                                        "fq_wd_c", rose=True, radius=["16%", "54%"], mode="rose")
        with fq_tabs[1]:
            c1, c2 = st.columns(2)
            with c1:
                with st.container(border=True):
                    render_simple_bar(ds["horas"], "hour", "Primeras", "Primeras por Horas (2020 - Actual)", "fq_hr")
            with c2:
                with st.container(border=True):
                    render_bar_timeline(ds["horas_clinic"], "name", "hour", "Primeras", "Primeras por Clínica y Horas (2020 - Actual)", "fq_hr_c")
        with fq_tabs[2]:
            with st.container(border=True):
                render_bar_timeline(ds["weekday_horas"], "weekday", "hour", "Primeras",
                                    "Primeras por Días de Semana y Horas (2020 - Actual)", "fq_wd_hr", groups_order=DIAS_ES)
            with st.container(border=True):
                whc = ds["weekday_horas_c"]
                clinic_cols = [c for c in whc.columns if c not in ("weekday", "hour")]
                render_grouped_bar_timeline(whc, "weekday", "hour", clinic_cols,
                                            "Primeras por Días, Horas y Clínicas (2020 - Actual)", "fq_wd_hr_c", groups_order=DIAS_ES)
    else:
        with st.container(border=True):
            render_locked_card("Frecuencia Horaria de Primeras Visitas")


# ============================================================================
# 页脚署名
# ============================================================================
st.markdown(
    f'<div class="app-footer">'
    f'<span>Cuadro de Mando Clínicas · {year_span}</span>'
    f'<span>Autor: <strong>Hao Li</strong></span>'
    f'</div>',
    unsafe_allow_html=True,
)