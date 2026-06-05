import streamlit as st
import pandas as pd
import requests
import os
from datetime import datetime, timedelta
from streamlit_echarts import st_echarts
import plotly.express as px

# --- 1. CONFIGURACIÓN DE LA API ---
KKEY = os.getenv("KLINIKARE_ACCESS_KEY", "KKAK30a9b8ac67169d5f")
KSECR = os.getenv("KLINIKARE_SECRET_KEY", "eeaf1ac5d54486c70d5b03cb68cecc9324cde48e")
BASE_URL = "https://klinikare.com/api/v1/gestiona"

CLINIC_MAP = {
    'D80ECCA3-2ECB-4097-80BD-9F6802150707': "CENTRAL",
    'F495B2C7-5C63-40E5-A07F-D77417CFDADD': "LEYVA",
    'AB887DBE-708E-4E4F-B263-D40085B27B4F': "LUCERO"
}

DIAS_SEMANA = {
    'Monday': 'Lunes', 'Tuesday': 'Martes', 'Wednesday': 'Miércoles',
    'Thursday': 'Jueves', 'Friday': 'Viernes', 'Saturday': 'Sábado', 'Sunday': 'Domingo'
}

# --- 2. FUNCIONES DE APOYO ---
def api_get(endpoint, params=None):
    headers = {"X-ACCESS-KEY": KKEY, "X-SECRET-ACCESS-KEY": KSECR, "Accept": "application/json"}
    try:
        response = requests.get(f"{BASE_URL}{endpoint}", headers=headers, params=params, timeout=40)
        response.raise_for_status()
        data = response.json().get("result", [])
        return pd.json_normalize(data)
    except Exception as e:
        st.error(f"Error en API {endpoint}: {e}")
        return pd.DataFrame()

def mapear_referidor(x):
    x = str(x).upper()
    if x in ["SITIO WEB", "SITIOWEB", "GOOGLE", "GOOGLE ADS", "GOOGLE MAPS", "YOUTUBE"]: return "INTERNET"
    if x in ["VECINA", "BARRIO", "BARRIO "]: return "VECINO"
    if x in ["FACEBOOK", "CAMPAÑA", "FACE"]: return "FACEBOOK ADS"
    if x == "FAMILIAR": return "EMPLEADO"
    return x if x != 'NAN' else "OTROS"

def generar_opciones_calendario(df, columna_fecha, columna_valor, titulo, unidad="€"):
    """Genera la configuración de ECharts para un mapa de calor tipo calendario adaptativo."""
    df[columna_fecha] = pd.to_datetime(df[columna_fecha])
    anios = sorted(df[columna_fecha].dt.year.unique())
    
    # Preparar datos: [[fecha, valor], ...]
    datos_echarts = [[str(d.date()), v] for d, v in zip(df[columna_fecha], df[columna_valor])]
    
    max_val = df[columna_valor].max() if not df.empty else 100

    calendarios = []
    series = []
    
    for i, anio in enumerate(anios):
        top_pos = 80 + (i * 200)
        calendarios.append({
            "top": top_pos,
            "range": str(anio),
            "cellSize": ["auto", 20],
            "yearLabel": {"show": True, "margin": 40},
            "dayLabel": {"firstDay": 1, "nameMap": ["Dom", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb"]},
            "monthLabel": {"nameMap": "es"}
        })
        series.append({
            "type": "heatmap",
            "coordinateSystem": "calendar",
            "calendarIndex": i,
            "data": datos_echarts
        })

    opciones = {
        "title": {"text": titulo, "left": "center"},
        "tooltip": {"position": "top", "formatter": "{c} " + unidad},
        "visualMap": {
            "min": 0, "max": max_val, "type": "continuous", "orient": "horizontal",
            "left": "center", "top": 30, "inRange": {"color": ['#f6efa6', '#d88273', '#bf444c']}
        },
        "calendar": calendarios,
        "series": series
    }
    return opciones, 150 + (len(anios) * 200)

# --- 3. INTERFAZ DE STREAMLIT ---
st.set_page_config(page_title="Cuadro de Mando Klinikare", layout="wide")
st.title("🏥 Gestión de Clínica: Análisis Visual")

with st.sidebar:
    st.header("Filtros de Consulta")
    inicio_def = datetime(datetime.now().year, 1, 1)
    fecha_inicio = st.date_input("Fecha de inicio", inicio_def)
    fecha_fin = st.date_input("Fecha de fin", datetime.now())
    btn_ejecutar = st.button("🚀 Actualizar Cuadro de Mando", type="primary", use_container_width=True)

if "datos_listos" not in st.session_state:
    st.session_state.datos_listos = False

# --- 4. PROCESAMIENTO ---
if btn_ejecutar:
    with st.status("Obteniendo datos actualizados...", expanded=True) as status:
        # Pacientes por bloques
        lista_pacientes = []
        fecha_act = fecha_inicio
        while fecha_act <= fecha_fin:
            bloque_fin = min(fecha_act + timedelta(days=90), fecha_fin)
            params = {"from_date": fecha_act.strftime("%Y%m%d"), "to_date": bloque_fin.strftime("%Y%m%d")}
            df_b = api_get("/patients", params=params)
            if not df_b.empty: lista_pacientes.append(df_b)
            fecha_act = bloque_fin + timedelta(days=1)
        
        df_pagos_raw = api_get("/payments")
        
        if lista_pacientes and not df_pagos_raw.empty:
            df_p = pd.concat(lista_pacientes, ignore_index=True)
            df_p['created_at'] = pd.to_datetime(df_p['created_at'])
            df_p['clinic_name'] = df_p['clinic'].map(CLINIC_MAP).fillna(df_p['clinic'])
            
            df_pay = df_pagos_raw.copy()
            df_pay['effective_date'] = pd.to_datetime(df_pay['effective_date'])
            df_pay['amount'] = pd.to_numeric(df_pay['amount'], errors='coerce').fillna(0)
            df_pay = df_pay[(df_pay['state'] == 'PA') & 
                            (df_pay['effective_date'].dt.date >= fecha_inicio) & 
                            (df_pay['effective_date'].dt.date <= fecha_fin)]

            st.session_state.df_pacientes = df_p
            st.session_state.df_ingresos = df_pay
            st.session_state.datos_listos = True
            status.update(label="¡Datos cargados!", state="complete", expanded=False)

# --- 5. DASHBOARD ---
if st.session_state.datos_listos:
    pacientes = st.session_state.df_pacientes
    ingresos = st.session_state.df_ingresos

    # KPIs
    m1, m2 = st.columns(2)
    m1.metric("Nuevos Pacientes", f"{len(pacientes)}")
    m2.metric("Facturación Total", f"{ingresos['amount'].sum():,.2f} €")

    pestanas = st.tabs(["💰 Facturación", "👥 Primeras Visitas", "🗺️ Referidores", "⏰ Horarios"])

    with pestanas[0]:
        st.write("### Calendario de Ingresos")
        df_diario = ingresos.groupby(ingresos['effective_date'].dt.normalize())['amount'].sum().reset_index()
        opciones, alto = generar_opciones_calendario(df_diario, 'effective_date', 'amount', "Distribución Diaria de Facturación", "€")
        st_echarts(opciones, height=f"{alto}px")

    with pestanas[1]:
        st.write("### Calendario de Altas (Nuevos Pacientes)")
        df_p_diario = pacientes.groupby(pacientes['created_at'].dt.normalize()).size().reset_index(name='n')
        opciones_p, alto_p = generar_opciones_calendario(df_p_diario, 'created_at', 'n', "Distribución Diaria de Nuevos Pacientes", "pacientes")
        st_echarts(opciones_p, height=f"{alto_p}px")

    with pestanas[2]:
        pacientes['referidor_clean'] = pacientes['referrer.name'].apply(mapear_referidor) if 'referrer.name' in pacientes.columns else "OTROS"
        c1, c2 = st.columns(2)
        with c1:
            fig_pie = px.pie(pacientes['referidor_clean'].value_counts().reset_index(), names='referidor_clean', values='count', title="Distribución por Origen")
            st.plotly_chart(fig_pie, use_container_width=True)
        with c2:
            ing_ref = pd.merge(ingresos, pacientes[['id', 'referidor_clean']], left_on='patient_id', right_on='id', how='left')
            rev_ref = ing_ref.groupby('referidor_clean')['amount'].sum().reset_index()
            st.plotly_chart(px.bar(rev_ref, x='referidor_clean', y='amount', title="Ingresos (€) por Canal"), use_container_width=True)

    with pestanas[3]:
        pacientes['hora'] = pacientes['created_at'].dt.hour
        pacientes['dia_nombre'] = pacientes['created_at'].dt.day_name().map(DIAS_SEMANA)
        col_h, col_d = st.columns(2)
        with col_h:
            st.plotly_chart(px.histogram(pacientes, x='hora', nbins=24, title="Frecuencia por Hora"), use_container_width=True)
        with col_d:
            orden = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']
            st.plotly_chart(px.histogram(pacientes, x='dia_nombre', category_orders={'dia_nombre': orden}, title="Frecuencia por Día"), use_container_width=True)
else:
    st.info("👈 Selecciona fechas y pulsa 'Actualizar' para visualizar los calendarios.")
