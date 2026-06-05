import streamlit as st
import pandas as pd
import requests
import os
from datetime import datetime, timedelta
import plotly.express as px
import plotly.graph_objects as go
from streamlit_echarts import st_echarts

# --- 1. API 配置 ---
KKEY = os.getenv("KLINIKARE_ACCESS_KEY", "KKAK30a9b8ac67169d5f")
KSECR = os.getenv("KLINIKARE_SECRET_KEY", "eeaf1ac5d54486c70d5b03cb68cecc9324cde48e")
BASE_URL = "https://klinikare.com/api/v1/gestiona"

CLINIC_MAP = {
    'D80ECCA3-2ECB-4097-80BD-9F6802150707': "CENTRAL",
    'F495B2C7-5C63-40E5-A07F-D77417CFDADD': "LEYVA",
    'AB887DBE-708E-4E4F-B263-D40085B27B4F': "LUCERO"
}

# --- 2. 数据获取函数 ---
def api_get(endpoint, params=None):
    headers = {
        "X-ACCESS-KEY": KKEY,
        "X-SECRET-ACCESS-KEY": KSECR,
        "Accept": "application/json"
    }
    response = requests.get(f"{BASE_URL}{endpoint}", headers=headers, params=params)
    if response.status_code == 200:
        data = response.json().get("result", [])
        return pd.json_normalize(data)
    else:
        st.error(f"Error API: {response.status_code}")
        return pd.DataFrame()

@st.cache_data(ttl=3600)
def load_all_data():
    # 获取诊所列表
    df_clinics = api_get("/clinics")
    
    # 批量获取患者 (每3个月一段)
    start_all = datetime(2018, 1, 1)
    end_all = datetime.now()
    patients_list = []
    
    current_start = start_all
    while current_start < end_all:
        current_end = current_start + timedelta(days=90)
        if current_end > end_all: current_end = end_all
        
        params = {
            "from_date": current_start.strftime("%Y%m%d"),
            "to_date": current_end.strftime("%Y%m%d")
        }
        res = api_get("/patients", params=params)
        if not res.empty: patients_list.append(res)
        current_start = current_end + timedelta(days=1)

    df_patients = pd.concat(patients_list, ignore_index=True)
    df_payments = api_get("/payments")
    
    return df_patients, df_payments, df_clinics

# --- 3. 数据处理逻辑 ---
def preprocess_data(df_p, df_pay, df_c):
    # 患者清洗
    df_p['created_at'] = pd.to_datetime(df_p['created_at'])
    df_p['date'] = df_p['created_at'].dt.date
    df_p['clinic_name'] = df_p['clinic'].map(CLINIC_MAP).fillna(df_p['clinic'])
    
    # 推荐人清洗
    def ref_map(x):
        x = str(x).upper()
        if x in ["SITIO WEB","SITIOWEB","GOOGLE","GOOGLE ADS","GOOGLE MAPS","YOUTUBE"]: return "INTERNET"
        if x in ["VECINA","BARRIO","BARRIO "]: return "VECINO"
        if x in ["FACEBOOK","CAMPAÑA","FACE"]: return "FACEBOOK ADS"
        if x == "FAMILIAR": return "EMPLEADO"
        return x if x != 'NAN' else "OTROS"
    
    df_p['referidor_clean'] = df_p['referrer.name'].apply(ref_map)

    # 收入清洗 (仅限已支付 PA)
    df_pay['effective_date'] = pd.to_datetime(df_pay['effective_date'])
    df_pay['amount'] = pd.to_numeric(df_pay['amount'], errors='coerce')
    df_pay['clinic_name'] = df_pay['clinic_id'].map(CLINIC_MAP).fillna(df_pay['clinic_id'])
    df_pay_pa = df_pay[df_pay['state'] == 'PA'].copy()
    
    return df_p, df_pay_pa

# --- 4. Streamlit UI 布局 ---
st.set_page_config(page_title="Cuadro de Mando Klinikare", layout="wide")

with st.spinner("Cargando datos de Klinikare..."):
    raw_p, raw_pay, raw_c = load_all_data()
    patients, payments = preprocess_data(raw_p, raw_pay, raw_c)

st.title(f"📊 Cuadro de Mando: Facturación y Primera Visita (2018-{datetime.now().year})")

tabs = st.tabs(["Facturación", "Primera Visita", "Anual/Mensual", "Ref. Externo", "Comparativa", "Frecuencia"])

# --- Tab 1: Facturación (Calendar Heatmap) ---
with tabs[0]:
    st.subheader("Facturación Diaria por Clínica")
    clinic_sel = st.selectbox("Seleccionar Clínica", ["CENTRAL", "LUCERO", "LEYVA"], key="fact_clinic")
    df_f = payments[payments['clinic_name'] == clinic_sel].groupby(payments['effective_date'].dt.date)['amount'].sum().reset_index()
    
    # Echarts 日历图 (简化示例)
    chart_data = [[str(d), v] for d, v in zip(df_f['effective_date'], df_f['amount'])]
    options = {
        "visualMap": {"min": 0, "max": 5000, "type": "continuous", "orient": "horizontal", "left": "center", "top": 65},
        "calendar": {"top": 120, "left": 30, "right": 30, "cellSize": ["auto", 13], "range": "2024", "itemStyle": {"borderWidth": 0.5}},
        "series": {"type": "heatmap", "coordinateSystem": "calendar", "data": chart_data}
    }
    st_echarts(options, height="300px")
    st.dataframe(df_f.sort_values("effective_date", ascending=False), use_container_width=True)

# --- Tab 2: Primera Visita ---
with tabs[1]:
    st.subheader("Nuevos Pacientes Diarios")
    clinic_pv = st.selectbox("Seleccionar Clínica", ["CENTRAL", "LUCERO", "LEYVA"], key="pv_clinic")
    df_pv = patients[patients['clinic_name'] == clinic_pv].groupby('date').size().reset_index(name='count')
    fig_pv = px.line(df_pv, x='date', y='count', title=f"Nuevas Visitas: {clinic_pv}")
    st.plotly_chart(fig_pv, use_container_width=True)

# --- Tab 3: Anual/Mensual ---
with tabs[2]:
    col1, col2 = st.columns(2)
    
    # 年份汇总
    payments['year'] = payments['effective_date'].dt.year
    annual_fact = payments.groupby('year')['amount'].sum().reset_index()
    with col1:
        st.plotly_chart(px.bar(annual_fact, x='year', y='amount', title="Facturación Total Anual"), use_container_width=True)
    
    # 月度汇总
    payments['month'] = payments['effective_date'].dt.month
    monthly_fact = payments.groupby(['year', 'month'])['amount'].sum().reset_index()
    with col2:
        st.plotly_chart(px.line(monthly_fact, x='month', y='amount', color=payments['year'].astype(str), title="Comparativa Mensual"), use_container_width=True)

# --- Tab 4: Referidor Externo ---
with tabs[3]:
    st.subheader("Análisis de Referidores")
    ref_counts = patients['referidor_clean'].value_counts().reset_index()
    fig_ref = px.pie(ref_counts, names='referidor_clean', values='count', hole=0.4, title="Origen de los Pacientes")
    st.plotly_chart(fig_ref, use_container_width=True)

# --- Tab 5: Comparativa de Periodos ---
with tabs[4]:
    st.subheader("Comparar dos periodos")
    c1, c2 = st.columns(2)
    with c1:
        range1 = st.date_input("Periodo 1", [datetime.now() - timedelta(days=30), datetime.now()])
    with c2:
        range2 = st.date_input("Periodo 2", [datetime.now() - timedelta(days=60), datetime.now() - timedelta(days=31)])
    
    if len(range1) == 2 and len(range2) == 2:
        val1 = payments[(payments['effective_date'].dt.date >= range1[0]) & (payments['effective_date'].dt.date <= range1[1])]['amount'].sum()
        val2 = payments[(payments['effective_date'].dt.date >= range2[0]) & (payments['effective_date'].dt.date <= range2[1])]['amount'].sum()
        
        st.metric("Facturación Periodo 1", f"{val1:,.2f} €")
        st.metric("Facturación Periodo 2", f"{val2:,.2f} €", delta=f"{val1 - val2:,.2f} €")

# --- Tab 6: Frecuencia (Horas y Días) ---
with tabs[5]:
    st.subheader("Frecuencia de Altas (Desde 2020)")
    p2020 = patients[patients['created_at'].dt.year >= 2020].copy()
    p2020['weekday'] = p2020['created_at'].dt.day_name()
    p2020['hour'] = p2020['created_at'].dt.hour
    
    col_f1, col_f2 = st.columns(2)
    with col_f1:
        fig_day = px.bar(p2020['weekday'].value_counts().reindex(['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday']), title="Altas por Día de la Semana")
        st.plotly_chart(fig_day, use_container_width=True)
    with col_f2:
        fig_hour = px.histogram(p2020, x='hour', nbins=24, title="Altas por Hora del Día")
        st.plotly_chart(fig_hour, use_container_width=True)