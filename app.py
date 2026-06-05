import streamlit as st
import pandas as pd
import requests
import os
from datetime import datetime, timedelta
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
    headers = {
        "X-ACCESS-KEY": KKEY,
        "X-SECRET-ACCESS-KEY": KSECR,
        "Accept": "application/json"
    }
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
    if x in ["SITIO WEB", "SITIOWEB", "GOOGLE", "GOOGLE ADS", "GOOGLE MAPS", "YOUTUBE"]:
        return "INTERNET"
    if x in ["VECINA", "BARRIO", "BARRIO "]:
        return "VECINO"
    if x in ["FACEBOOK", "CAMPAÑA", "FACE"]:
        return "FACEBOOK ADS"
    if x == "FAMILIAR":
        return "EMPLEADO"
    return x if x != 'NAN' else "OTROS"

# --- 3. INTERFAZ DE STREAMLIT ---
st.set_page_config(page_title="Cuadro de Mando Klinikare", layout="wide")
st.title("🏥 Gestión de Clínica: Facturación y Primeras Visitas")

# --- 4. BARRA LATERAL (CONFIGURACIÓN) ---
with st.sidebar:
    st.header("Configuración de Consulta")
    # Rango de fechas por defecto: este año
    inicio_defecto = datetime(datetime.now().year, 1, 1)
    fecha_inicio = st.date_input("Fecha de inicio", inicio_defecto)
    fecha_fin = st.date_input("Fecha de fin", datetime.now())
    
    btn_ejecutar = st.button("🚀 Obtener Datos", type="primary", use_container_width=True)

# Inicializar estado de sesión
if "datos_listos" not in st.session_state:
    st.session_state.datos_listos = False

# --- 5. LÓGICA DE CARGA DE DATOS ---
if btn_ejecutar:
    with st.status("Conectando con la API de Klinikare...", expanded=True) as status:
        # 5a. Obtener Pacientes en bloques de 90 días (evitar timeouts)
        lista_pacientes = []
        fecha_actual = fecha_inicio
        
        while fecha_actual <= fecha_fin:
            bloque_fin = fecha_actual + timedelta(days=90)
            if bloque_fin > fecha_fin: bloque_fin = fecha_fin
            
            st.write(f"Leyendo pacientes: {fecha_actual} al {bloque_fin}...")
            params = {
                "from_date": fecha_actual.strftime("%Y%m%d"),
                "to_date": bloque_fin.strftime("%Y%m%d")
            }
            df_bloque = api_get("/patients", params=params)
            if not df_bloque.empty:
                lista_pacientes.append(df_bloque)
            
            fecha_actual = bloque_fin + timedelta(days=1)
        
        # 5b. Obtener Pagos
        st.write("Consultando registro de ingresos...")
        df_pagos_raw = api_get("/payments")
        
        if lista_pacientes and not df_pagos_raw.empty:
            # Procesar Pacientes
            df_p = pd.concat(lista_pacientes, ignore_index=True)
            df_p['created_at'] = pd.to_datetime(df_p['created_at'])
            df_p['fecha'] = df_p['created_at'].dt.date
            df_p['clinic_name'] = df_p['clinic'].map(CLINIC_MAP).fillna(df_p['clinic'])
            df_p['referidor_clean'] = df_p['referrer.name'].apply(mapear_referidor) if 'referrer.name' in df_p.columns else "OTROS"
            
            # Procesar Pagos (Filtro por estado y fecha)
            df_pay = df_pagos_raw.copy()
            df_pay['effective_date'] = pd.to_datetime(df_pay['effective_date'])
            df_pay['amount'] = pd.to_numeric(df_pay['amount'], errors='coerce').fillna(0)
            df_pay['clinic_name'] = df_pay['clinic_id'].map(CLINIC_MAP).fillna(df_pay['clinic_id'])
            # Filtros: Solo pagados (PA) y dentro del rango seleccionado
            df_pay = df_pay[
                (df_pay['state'] == 'PA') & 
                (df_pay['effective_date'].dt.date >= fecha_inicio) & 
                (df_pay['effective_date'].dt.date <= fecha_fin)
            ]

            # Guardar en estado de sesión
            st.session_state.df_pacientes = df_p
            st.session_state.df_ingresos = df_pay
            st.session_state.datos_listos = True
            status.update(label="¡Datos cargados correctamente!", state="complete", expanded=False)
        else:
            st.error("No se encontraron datos en el periodo seleccionado.")
            status.update(label="Consulta fallida", state="error")

# --- 6. VISUALIZACIÓN DE DASHBOARD ---
if st.session_state.datos_listos:
    pacientes = st.session_state.df_pacientes
    ingresos = st.session_state.df_ingresos

    # Métricas principales (KPIs)
    m1, m2, m3 = st.columns(3)
    m1.metric("Nuevos Pacientes", f"{len(pacientes)}")
    m2.metric("Facturación Total (Pagado)", f"{ingresos['amount'].sum():,.2f} €")
    m3.metric("Ticket Medio", f"{(ingresos['amount'].sum() / len(pacientes) if len(pacientes)>0 else 0):,.2f} €")

    pestanas = st.tabs(["💰 Facturación", "👥 Primeras Visitas", "🗺️ Referidores", "⏰ Frecuencia"])

    # Pestaña 1: Facturación
    with pestanas[0]:
        st.subheader("Evolución de Ingresos")
        ingresos_diarios = ingresos.groupby([ingresos['effective_date'].dt.date, 'clinic_name'])['amount'].sum().reset_index()
        fig_ing = px.line(ingresos_diarios, x='effective_date', y='amount', color='clinic_name',
                         labels={'amount': 'Ingresos (€)', 'effective_date': 'Fecha', 'clinic_name': 'Clínica'},
                         title="Facturación Diaria por Clínica")
        st.plotly_chart(fig_ing, use_container_width=True)

    # Pestaña 2: Nuevos Pacientes
    with pestanas[1]:
        st.subheader("Registro de Nuevos Pacientes")
        pacientes_diarios = pacientes.groupby(['fecha', 'clinic_name']).size().reset_index(name='cantidad')
        fig_pac = px.bar(pacientes_diarios, x='fecha', y='cantidad', color='clinic_name',
                        labels={'cantidad': 'Nº Pacientes', 'fecha': 'Fecha', 'clinic_name': 'Clínica'},
                        title="Altas de Pacientes por Día")
        st.plotly_chart(fig_pac, use_container_width=True)

    # Pestaña 3: Referidores
    with pestanas[2]:
        st.subheader("Origen de los Pacientes")
        c1, c2 = st.columns(2)
        with c1:
            ref_pie = pacientes['referidor_clean'].value_counts().reset_index()
            fig_pie = px.pie(ref_pie, names='referidor_clean', values='count', 
                            title="Distribución por Referidor Externo")
            st.plotly_chart(fig_pie, use_container_width=True)
        with c2:
            # Relación Ingresos por Referidor
            ing_ref = pd.merge(ingresos, pacientes[['id', 'referidor_clean']], left_on='patient_id', right_on='id', how='left')
            rev_ref = ing_ref.groupby('referidor_clean')['amount'].sum().reset_index()
            fig_rev_ref = px.bar(rev_ref, x='referidor_clean', y='amount', 
                                labels={'amount': 'Euros (€)', 'referidor_clean': 'Referidor'},
                                title="Ingresos Generados por Canal")
            st.plotly_chart(fig_rev_ref, use_container_width=True)

    # Pestaña 4: Frecuencia
    with pestanas[3]:
        st.subheader("Análisis de Horarios y Días")
        pacientes['hora'] = pacientes['created_at'].dt.hour
        pacientes['dia_nombre'] = pacientes['created_at'].dt.day_name().map(DIAS_SEMANA)
        
        col_h, col_d = st.columns(2)
        with col_h:
            fig_hora = px.histogram(pacientes, x='hora', nbins=24, 
                                   labels={'hora': 'Hora del día'},
                                   title="Frecuencia de Altas por Hora")
            st.plotly_chart(fig_hora, use_container_width=True)
        with col_d:
            orden_dias = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Doming']
            fig_dia = px.histogram(pacientes, x='dia_nombre', 
                                  category_orders={'dia_nombre': orden_dias},
                                  labels={'dia_nombre': 'Día de la semana'},
                                  title="Frecuencia de Altas por Día")
            st.plotly_chart(fig_dia, use_container_width=True)

else:
    st.info("👈 Por favor, selecciona un rango de fechas en la barra lateral y haz clic en 'Obtener Datos'.")
