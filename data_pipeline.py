import asyncio
import concurrent.futures
import os
import pickle
import time
from datetime import date, datetime, timedelta
from typing import Callable, Optional

import httpx
import pandas as pd

BASE_URL = "https://klinikare.com/api/v1/gestiona"

CACHE_TTL_HOURS = 2
FORCE_COOLDOWN_SEC = 15

CACHE_DIR = os.environ.get("CACHE_DIR", "cache")
PATIENTS_SNAP_PATH = os.path.join(CACHE_DIR, "history_patients.parquet")
DASHBOARD_CACHE_PATH = os.path.join(CACHE_DIR, "dashboard_cache.pkl")

PALETTE = [
    "#1B4965", "#2A9D8F", "#E76F51", "#E9C46A",
    "#5FA8D3", "#7209B7", "#F4A261", "#457B9D", "#264653"
]

MONTHS_ES = [
    "Ene", "Feb", "Mar", "Abr", "May", "Jun",
    "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"
]

DIAS_ES = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

CLINIC_MAP = {
    "D80ECCA3-2ECB-4097-80BD-9F6802150707": "CENTRAL",
    "F495B2C7-5C63-40E5-A07F-D77417CFDADD": "LEYVA",
    "AB887DBE-708E-4E4F-B263-D40085B27B4F": "LUCERO",
}

PATIENT_COLS = [
    "id", "first_name", "last_name", "history_number", "nif",
    "main_phone", "email", "created_at", "clinic",
    "referrer.name", "patient_referrer.first_name"
]


def get_secret(key: str, default: str = "") -> str:
    val = os.environ.get(key, "")
    if val:
        return val
    try:
        import streamlit as st
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return default


def get_api_headers() -> dict:
    kkey = get_secret("KLINIKARE_ACCESS_KEY")
    ksecr = get_secret("KLINIKARE_SECRET_KEY")
    if not kkey or not ksecr:
        raise RuntimeError(
            "Faltan KLINIKARE_ACCESS_KEY / KLINIKARE_SECRET_KEY en Secrets o variables de entorno."
        )
    return {
        "X-ACCESS-KEY": kkey,
        "X-SECRET-ACCESS-KEY": ksecr,
        "Content-Type": "application/octet-stream",
        "Accept": "application/json",
    }


def map_clinic(clinic_id: Optional[str], fallback: Optional[str]) -> str:
    if clinic_id in CLINIC_MAP:
        return CLINIC_MAP[clinic_id]
    return fallback if pd.notna(fallback) and str(fallback).strip() else "DESCONOCIDA"


def ref_map(series: pd.Series) -> pd.Series:
    s = series.fillna("OTROS").astype(str).str.strip()
    s = s.replace({"": "OTROS", "<NA>": "OTROS", "None": "OTROS", "nan": "OTROS"})
    mapping = {
        "SITIO WEB": "INTERNET",
        "SITIOWEB": "INTERNET",
        "GOOGLE": "INTERNET",
        "GOOGLE ADS": "INTERNET",
        "GOOGLE MAPS": "INTERNET",
        "YOUTUBE": "INTERNET",
        "VECINA": "VECINO",
        "BARRIO": "VECINO",
        "FACEBOOK": "FACEBOOK ADS",
        "CAMPAÑA": "FACEBOOK ADS",
        "FACE": "FACEBOOK ADS",
        "FAMILIAR": "EMPLEADO",
    }
    return s.replace(mapping)


def trim_patients(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame({c: pd.Series(dtype="string") for c in PATIENT_COLS})
    out = df.copy()
    for col in PATIENT_COLS:
        if col not in out.columns:
            out[col] = pd.NA
    return out[PATIENT_COLS].astype("string")


def parse_api_json(payload: dict) -> pd.DataFrame:
    res = payload.get("result")
    if not res:
        return pd.DataFrame()
    return pd.json_normalize(res)


async def single_retry_get(client: httpx.AsyncClient, spec: dict, headers: dict, max_retries: int = 4) -> dict:
    wait_times = [2, 5, 10, 20]
    url = f"{BASE_URL}{spec['endpoint']}"
    for attempt in range(max_retries):
        try:
            resp = await client.get(url, params=spec["query"], headers=headers, timeout=60.0)
            if resp.status_code == 429 or resp.status_code >= 500:
                ra = resp.headers.get("retry-after")
                pause = float(ra) if ra and ra.replace(".", "", 1).isdigit() else wait_times[attempt]
                await asyncio.sleep(pause)
                continue
            resp.raise_for_status()
            return resp.json()
        except Exception:
            if attempt == max_retries - 1:
                raise
            await asyncio.sleep(wait_times[attempt])
    raise RuntimeError(f"Error al consultar {spec['endpoint']} tras {max_retries} intentos.")


async def paced_wave_fetch(
    req_specs: list[dict],
    headers: dict,
    batch_size: int = 2,
    wave_interval: float = 1.2,
    on_step: Optional[Callable[[int, int, str], None]] = None,
) -> list[dict]:
    n_total = len(req_specs)
    results: list[Optional[dict]] = [None] * n_total
    done_n = 0

    limits = httpx.Limits(max_connections=batch_size, max_keepalive_connections=batch_size)
    async with httpx.AsyncClient(limits=limits) as client:
        for start_idx in range(0, n_total, batch_size):
            t0 = time.monotonic()
            batch_indices = list(range(start_idx, min(start_idx + batch_size, n_total)))

            async def _fetch_one(idx: int):
                spec = req_specs[idx]
                url = f"{BASE_URL}{spec['endpoint']}"
                try:
                    resp = await client.get(url, params=spec["query"], headers=headers, timeout=60.0)
                    if 200 <= resp.status_code < 300:
                        return idx, resp.json(), False
                    return idx, None, True
                except Exception:
                    return idx, None, True

            wave_res = await asyncio.gather(*[_fetch_one(i) for i in batch_indices])

            failed_indices = []
            for idx, data, is_err in wave_res:
                if is_err:
                    failed_indices.append(idx)
                else:
                    results[idx] = data

            for idx in failed_indices:
                results[idx] = await single_retry_get(client, req_specs[idx], headers)

            done_n += len(batch_indices)
            if on_step:
                on_step(done_n, n_total, req_specs[batch_indices[-1]]["label"])

            if start_idx + batch_size < n_total:
                elapsed = time.monotonic() - t0
                if elapsed < wave_interval:
                    await asyncio.sleep(wave_interval - elapsed)

    return results  # type: ignore


def _run_coro_safe(coro):
    try:
        asyncio.get_running_loop()
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
            return ex.submit(asyncio.run, coro).result()
    except RuntimeError:
        return asyncio.run(coro)


def load_history_snapshot() -> tuple[pd.DataFrame, date]:
    start_all = date(2018, 1, 1)
    end_all = date.today()
    hist_df = trim_patients(pd.DataFrame())

    if os.path.exists(PATIENTS_SNAP_PATH):
        try:
            hist_df = trim_patients(pd.read_parquet(PATIENTS_SNAP_PATH))
        except Exception:
            pass
    elif os.path.exists("history_patients.parquet"):
        try:
            hist_df = trim_patients(pd.read_parquet("history_patients.parquet"))
        except Exception:
            pass
    elif os.path.exists("history_patients.rds"):
        try:
            import pyreadr
            rds = pyreadr.read_r("history_patients.rds")
            raw = rds["data"] if "data" in rds else next(iter(rds.values()))
            hist_df = trim_patients(raw)
        except Exception:
            pass

    if not hist_df.empty and "created_at" in hist_df.columns:
        max_dt = pd.to_datetime(hist_df["created_at"], errors="coerce").max()
        if pd.notna(max_dt):
            start_all = min(max_dt.date() - timedelta(days=7), end_all)

    return hist_df, start_all


def save_patients_snapshot(patients_df: pd.DataFrame):
    os.makedirs(CACHE_DIR, exist_ok=True)
    tmp_path = PATIENTS_SNAP_PATH + ".tmp"
    trim_patients(patients_df).to_parquet(tmp_path, index=False)
    os.replace(tmp_path, PATIENTS_SNAP_PATH)


def save_dashboard_cache(payload: dict):
    os.makedirs(CACHE_DIR, exist_ok=True)
    tmp_path = DASHBOARD_CACHE_PATH + ".tmp"
    bundle = {"updated_at": datetime.now(), "data": payload}
    with open(tmp_path, "wb") as f:
        pickle.dump(bundle, f, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(tmp_path, DASHBOARD_CACHE_PATH)


def load_dashboard_cache() -> Optional[dict]:
    if not os.path.exists(DASHBOARD_CACHE_PATH):
        return None
    try:
        with open(DASHBOARD_CACHE_PATH, "rb") as f:
            return pickle.load(f)
    except Exception:
        return None


def build_date_ranges(start_all: date, end_all: date) -> list[tuple[date, date]]:
    ranges = []
    cur = pd.Timestamp(start_all)
    end_ts = pd.Timestamp(end_all)
    while cur <= end_ts:
        nxt = min(cur + pd.DateOffset(months=3) - pd.Timedelta(days=1), end_ts)
        ranges.append((cur.date(), nxt.date()))
        cur = cur + pd.DateOffset(months=3)
    return ranges


def annual_total(df: pd.DataFrame, value_col: str, date_col: str) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["year", value_col])
    d = df.copy()
    d["year"] = pd.to_datetime(d[date_col]).dt.year
    return d.groupby("year", as_index=False)[value_col].sum().sort_values("year")


def annual_by_clinic(df: pd.DataFrame, value_col: str, date_col: str) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["year", "name", value_col])
    d = df.copy()
    d["year"] = pd.to_datetime(d[date_col]).dt.year
    return (
        d.groupby(["year", "clinic_name"], as_index=False)[value_col]
        .sum()
        .rename(columns={"clinic_name": "name"})
        .sort_values(["name", "year"])
    )


def monthly_pivot(df: pd.DataFrame, value_col: str, date_col: str) -> pd.DataFrame:
    out = pd.DataFrame({"month": list(range(1, 13))})
    if df.empty:
        return out
    d = df.copy()
    dt = pd.to_datetime(d[date_col])
    d["year"] = dt.dt.year
    d["month"] = dt.dt.month
    m = d.groupby(["year", "month"], as_index=False)[value_col].sum()
    for y in sorted(m["year"].unique()):
        sub = m[m["year"] == y][["month", value_col]].rename(columns={value_col: f"Año {y}"})
        out = out.merge(sub, on="month", how="left")
    return out


def monthly_pivot_by_clinic(
    df: pd.DataFrame,
    value_col: str,
    date_col: str,
    clinics: tuple[str, ...] = ("CENTRAL", "LUCERO", "LEYVA"),
) -> pd.DataFrame:
    out = pd.MultiIndex.from_product([range(1, 13), clinics], names=["month", "clinic_name"]).to_frame(index=False)
    if df.empty:
        return out
    d = df.copy()
    dt = pd.to_datetime(d[date_col])
    d["year"] = dt.dt.year
    d["month"] = dt.dt.month
    m = d.groupby(["year", "month", "clinic_name"], as_index=False)[value_col].sum()
    for y in sorted(m["year"].unique()):
        sub = m[m["year"] == y][["month", "clinic_name", value_col]].rename(columns={value_col: f"Año {y}"})
        out = out.merge(sub, on=["month", "clinic_name"], how="left")
    return out.sort_values(["clinic_name", "month"]).reset_index(drop=True)


def fetch_and_prepare_data(
    progress_cb: Optional[Callable[[str, float], None]] = None,
    headers: Optional[dict] = None,
) -> dict:
    def step(msg: str, val: float):
        if progress_cb:
            progress_cb(msg, val)

    if headers is None:
        headers = get_api_headers()

    hist_patients, start_all = load_history_snapshot()
    end_all = date.today()

    if not hist_patients.empty:
        step(f"Snapshot histórico cargado ({len(hist_patients)} filas). Consultando datos recientes...", 0.12)

    date_ranges = build_date_ranges(start_all, end_all)
    patient_specs = [
        {
            "type": "patients",
            "endpoint": "/patients",
            "query": {"from_date": s.strftime("%Y%m%d"), "to_date": e.strftime("%Y%m%d")},
            "label": f"Pacientes {s.strftime('%Y%m%d')} - {e.strftime('%Y%m%d')}",
        }
        for s, e in date_ranges
    ]
    all_specs = patient_specs + [
        {"type": "payments", "endpoint": "/payments", "query": {}, "label": "Ingresos (payments)"},
        {"type": "clinics", "endpoint": "/clinics", "query": {}, "label": "Clínicas"},
    ]

    step(f"Consultando API ({len(all_specs)} peticiones, máx. 2/oleada)...", 0.18)

    def _on_step(done_n: int, total_n: int, lbl: str):
        step(f"Descargando [{done_n}/{total_n}]: {lbl}", 0.18 + 0.62 * (done_n / total_n))

    raw_list = _run_coro_safe(
        paced_wave_fetch(all_specs, headers=headers, batch_size=2, wave_interval=1.2, on_step=_on_step)
    )

    step("Procesando métricas y agregaciones...", 0.85)

    n_pat = len(patient_specs)
    recent_parts = [trim_patients(parse_api_json(raw_list[i])) for i in range(n_pat)]
    recent_patients = pd.concat(recent_parts, ignore_index=True) if recent_parts else trim_patients(pd.DataFrame())

    patients = pd.concat([recent_patients, hist_patients], ignore_index=True)
    if not patients.empty:
        patients = patients.drop_duplicates(subset=["id"], keep="first").reset_index(drop=True)

    payments = parse_api_json(raw_list[n_pat])
    clinics = parse_api_json(raw_list[n_pat + 1])

    if clinics.empty:
        clinic_lookup = pd.DataFrame(columns=["clinic_id", "clinic_name_raw"])
    else:
        clinic_lookup = clinics[["id", "name"]].rename(columns={"id": "clinic_id", "name": "clinic_name_raw"})
        clinic_lookup["clinic_id"] = clinic_lookup["clinic_id"].astype("string")

    # Pacientes
    pacientes = pd.DataFrame({
        "patient_id": patients["id"].astype("string"),
        "first_name": patients["first_name"],
        "last_name": patients["last_name"],
        "history_number": patients["history_number"],
        "nif": patients["nif"],
        "main_phone": patients["main_phone"],
        "email": patients["email"],
        "created_at": pd.to_datetime(patients["created_at"], errors="coerce"),
        "clinic_id": patients["clinic"].astype("string"),
        "referidor": patients["referrer.name"],
    }).merge(clinic_lookup, on="clinic_id", how="left")
    pacientes["clinic_name"] = [map_clinic(cid, fb) for cid, fb in zip(pacientes["clinic_id"], pacientes["clinic_name_raw"])]

    # Ingresos
    if payments.empty:
        ingresos = pd.DataFrame(columns=["id", "patient_id", "created_at", "effective_date", "amount", "clinic_id", "state", "clinic_name"])
    else:
        ingresos = pd.DataFrame({
            "id": payments["id"].astype("string"),
            "patient_id": payments["patient_id"].astype("string"),
            "created_at": payments["created_at"],
            "effective_date": pd.to_datetime(payments["effective_date"], errors="coerce").dt.date,
            "amount": pd.to_numeric(payments["amount"], errors="coerce"),
            "clinic_id": payments["clinic_id"].astype("string"),
            "state": payments["state"].astype("string"),
        }).merge(clinic_lookup, on="clinic_id", how="left")
        ingresos["clinic_name"] = [map_clinic(cid, fb) for cid, fb in zip(ingresos["clinic_id"], ingresos["clinic_name_raw"])]

    cutoff_2018 = date(2018, 1, 1)
    pacientes["created_date"] = pacientes["created_at"].dt.date
    pacientes_2018 = pacientes[pacientes["created_date"] >= cutoff_2018].copy()
    ingresos_2018 = ingresos[(ingresos["effective_date"] >= cutoff_2018) & (ingresos["state"] == "PA")].copy()

    # Primeras + ingresos dentro de 182 días
    pa_ing = ingresos[ingresos["state"] == "PA"][["patient_id", "effective_date", "amount"]]
    pacientes_ingresos = pacientes_2018[["patient_id", "created_date", "clinic_id", "clinic_name"]].merge(
        pa_ing, on="patient_id", how="left"
    )
    pacientes_ingresos["diif_time"] = (
        pd.to_datetime(pacientes_ingresos["effective_date"]) - pd.to_datetime(pacientes_ingresos["created_date"])
    ).dt.days
    pacientes_ingresos = pacientes_ingresos[
        (pacientes_ingresos["created_date"] >= cutoff_2018)
        & (pacientes_ingresos["diif_time"].notna())
        & (pacientes_ingresos["diif_time"] <= 182)
    ].copy()

    # Facturación por tipo de paciente
    pat_ref_type = patients[["id", "first_name", "last_name", "patient_referrer.first_name"]].rename(
        columns={"id": "patient_id"}
    )
    pat_ref_type["patient_id"] = pat_ref_type["patient_id"].astype("string")
    facturacion_tipo_paciente = ingresos_2018.merge(pat_ref_type, on="patient_id", how="left")
    facturacion_tipo_paciente["patient_referrer.first_name"] = facturacion_tipo_paciente[
        "patient_referrer.first_name"
    ].apply(lambda x: str(x) if pd.notna(x) and str(x) in ("UCAM", "O2", "LINEA DE PAGO") else "SDB")

    # Calendarios diarios
    ingresos_calendario = (
        ingresos_2018.groupby(["effective_date", "clinic_name"], as_index=False)["amount"]
        .sum()
        .rename(columns={"amount": "Facturado"})
    )
    primera_calendario = (
        pacientes_2018.groupby(["created_date", "clinic_name"], as_index=False)
        .size()
        .rename(columns={"created_date": "created_at", "size": "n"})
    )
    primera_fact_cal = (
        pacientes_ingresos.groupby(["created_date", "clinic_name"], as_index=False)["amount"]
        .sum()
        .rename(columns={"created_date": "created_at", "amount": "Facturado"})
    )

    # Frecuencia (>= 2020)
    pv_freq = pacientes[pacientes["created_at"] >= pd.Timestamp("2020-01-01")].copy()
    pv_freq["wday_idx"] = pv_freq["created_at"].dt.dayofweek
    pv_freq["weekdays"] = pd.Categorical(
        pv_freq["wday_idx"].map(lambda i: DIAS_ES[i]), categories=DIAS_ES, ordered=True
    )
    pv_freq["weekday"] = pv_freq["weekdays"]
    pv_freq["hour"] = pv_freq["created_at"].dt.hour

    weekday_df = pv_freq.groupby("weekdays", observed=False, as_index=False).size().rename(columns={"size": "Primeras"})
    weekday_clinic_df = (
        pv_freq.groupby(["weekdays", "clinic_name"], observed=False, as_index=False)
        .size()
        .rename(columns={"clinic_name": "name", "size": "Primeras"})
    )
    horas_df = pv_freq.groupby("hour", as_index=False).size().rename(columns={"size": "Primeras"})
    horas_clinic_df = (
        pv_freq.groupby(["hour", "clinic_name"], as_index=False)
        .size()
        .rename(columns={"clinic_name": "name", "size": "Primeras"})
    )
    weekday_horas_df = (
        pv_freq.groupby(["weekday", "hour"], observed=False, as_index=False)
        .size()
        .rename(columns={"size": "Primeras"})
    )
    if pv_freq.empty:
        weekday_horas_c_df = pd.DataFrame(columns=["weekday", "hour"])
    else:
        weekday_horas_c_df = (
            pv_freq.groupby(["weekday", "hour", "clinic_name"], observed=False, as_index=False)
            .size()
            .pivot(index=["weekday", "hour"], columns="clinic_name", values="size")
            .fillna(0)
            .reset_index()
        )

    # Referidores y campañas
    pacientes_referidor = pacientes.copy()
    pacientes_referidor["date"] = pacientes_referidor["created_date"]
    pacientes_referidor["referidor"] = ref_map(pacientes_referidor["referidor"])
    pacientes_referidor = (
        pacientes_referidor.groupby(["date", "referidor", "clinic_name"], as_index=False)
        .size()
        .rename(columns={"size": "n"})
    )

    camp_mask = pacientes_referidor["referidor"].isin(["FACEBOOK ADS", "INTERNET", "TIKTOK"])
    camp_base = pacientes_referidor[camp_mask].copy()
    if camp_base.empty:
        eficiente_campana_ano = pd.DataFrame(columns=["Año", "Mes", "n", "Fecha"])
        eficiente_campana_ano_clinica = pd.DataFrame(columns=["Año", "Mes", "name", "n", "Fecha"])
    else:
        camp_dt = pd.to_datetime(camp_base["date"])
        camp_base["Año"] = camp_dt.dt.year
        camp_base["Mes"] = camp_dt.dt.month
        camp_base = camp_base[camp_base["Año"] >= 2020]

        eficiente_campana_ano = camp_base.groupby(["Año", "Mes"], as_index=False)["n"].sum()
        eficiente_campana_ano["Fecha"] = [
            f"{y}-{m:02d}" for y, m in zip(eficiente_campana_ano["Año"], eficiente_campana_ano["Mes"])
        ]

        eficiente_campana_ano_clinica = (
            camp_base.groupby(["Año", "Mes", "clinic_name"], as_index=False)["n"]
            .sum()
            .rename(columns={"clinic_name": "name"})
        )
        eficiente_campana_ano_clinica["Fecha"] = [
            f"{y}-{m:02d}" for y, m in zip(eficiente_campana_ano_clinica["Año"], eficiente_campana_ano_clinica["Mes"])
        ]

    pat_ref_name = patients[["id", "referrer.name"]].rename(columns={"id": "patient_id"})
    pat_ref_name["patient_id"] = pat_ref_name["patient_id"].astype("string")
    facturacion_referidor = ingresos_2018.merge(pat_ref_name, on="patient_id", how="left")
    facturacion_referidor["date"] = facturacion_referidor["effective_date"]
    facturacion_referidor["referidor"] = ref_map(facturacion_referidor["referrer.name"])
    facturacion_referidor = (
        facturacion_referidor.groupby(["date", "referidor", "clinic_name"], as_index=False)["amount"]
        .sum()
    )

    result_dict = {
        "ingresos_calendario": ingresos_calendario,
        "primera_calendario": primera_calendario,
        "primera_fact_cal": primera_fact_cal,
        "ingresos_anual_total": annual_total(ingresos_calendario, "Facturado", "effective_date"),
        "primera_anual_total": annual_total(primera_calendario, "n", "created_at"),
        "ingresos_anual_clinica": annual_by_clinic(ingresos_calendario, "Facturado", "effective_date"),
        "primera_anual_clinica": annual_by_clinic(primera_calendario, "n", "created_at"),
        "ingresos_m_total": monthly_pivot(ingresos_calendario, "Facturado", "effective_date"),
        "primera_m_total": monthly_pivot(primera_calendario, "n", "created_at"),
        "primera_fact_m_total": monthly_pivot(primera_fact_cal, "Facturado", "created_at"),
        "ingresos_m_clinica": monthly_pivot_by_clinic(ingresos_calendario, "Facturado", "effective_date"),
        "primera_m_clinica": monthly_pivot_by_clinic(primera_calendario, "n", "created_at"),
        "primera_fact_m_clinica": monthly_pivot_by_clinic(primera_fact_cal, "Facturado", "created_at"),
        "weekday": weekday_df,
        "weekday_clinic": weekday_clinic_df,
        "horas": horas_df,
        "horas_clinic": horas_clinic_df,
        "weekday_horas": weekday_horas_df,
        "weekday_horas_c": weekday_horas_c_df,
        "pacientes_referidor": pacientes_referidor,
        "eficiente_campana_ano": eficiente_campana_ano,
        "eficiente_campana_ano_clinica": eficiente_campana_ano_clinica,
        "facturacion_referidor": facturacion_referidor,
        "facturacion_tipo_paciente": facturacion_tipo_paciente,
    }

    # 自动保存增量快照和聚合缓存
    save_patients_snapshot(patients)
    save_dashboard_cache(result_dict)

    step("Datos actualizados.", 1.0)
    return result_dict