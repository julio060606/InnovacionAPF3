"""
=============================================================================
API REST - SISTEMA DE INVENTARIO INTELIGENTE TIENDAS 3A (TANTAMAYO)
Backend en Flask + Inferencia Scikit-Learn Versionada (PROY - Semana 17)
Conexión a Base de Datos Supabase PostgreSQL vía DATABASE_URL (.env)

Cumplimiento PROY:
 - Cero credenciales hardcodeadas (Ley N.° 29733).
 - Versión del modelo con fecha + hash SHA-256 leída de modelo_metadata.json.
 - Umbrales configurables por entorno o por solicitud.
 - Validación estricta de esquema y rangos (HTTP 400 claro ante entradas inválidas).
 - Detección de entradas/predicciones fuera de rango y degradación controlada
   con regla manual de respaldo y escalamiento al Jefe de Tienda.
 - Registro auditable de cada predicción (entrada JSONB, salida, probabilidad,
   versión del modelo y fecha/hora) consultable en GET /api/predictions.
 - Persistencia completa de órdenes de compra (GET/POST/PATCH /api/orders)
   y exposición de clustering K-Means (GET /api/clusters).
=============================================================================
"""

import os
import sys
import json
import math
import hashlib
import datetime
import decimal
import joblib
import numpy as np
import pandas as pd
from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
import psycopg2
from psycopg2.extras import RealDictCursor

# Cargar variables de entorno desde backend/.env sin credenciales en código
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

app = Flask(__name__)
CORS(app, resources={r"/*": {
    "origins": "*",
    "methods": ["GET", "POST", "OPTIONS", "PUT", "PATCH", "DELETE"],
    "allow_headers": ["Content-Type", "Authorization", "X-Requested-With", "X-Simulate-ML-Failure"]
}})


@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS, PUT, PATCH, DELETE"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Requested-With, X-Simulate-ML-Failure"
    return response


# Rutas de artefactos ML
MODEL_PATH = os.path.join(BASE_DIR, "modelo_demanda_3a.joblib")
METADATA_PATH = os.path.join(BASE_DIR, "modelo_metadata.json")
METRICS_PATH = os.path.join(BASE_DIR, "metricas_modelos.json")
ERRORS_PATH = os.path.join(BASE_DIR, "analisis_errores.json")
CLUSTERS_PATH = os.path.join(BASE_DIR, "clustering_skus.json")
REAL_VAL_PATH = os.path.join(BASE_DIR, "validacion_reales.json")

# Configuración de base de datos exclusiva por variable de entorno (Ley N.° 29733)
DB_URI = os.getenv("DATABASE_URL", "").strip()

# Umbrales configurables por entorno (Paso 2b - Modelo servido)
DEFAULT_SERVICE_LEVEL = float(os.getenv("DEFAULT_SERVICE_LEVEL", "0.95"))
DEFAULT_RISK_HIGH = float(os.getenv("RISK_THRESHOLD_HIGH", "0.50"))
DEFAULT_RISK_MEDIUM = float(os.getenv("RISK_THRESHOLD_MEDIUM", "0.20"))

ALLOWED_CATEGORIES = {"fv", "lac", "aba", "beb", "lim", "cui", "pan"}
FERIADOS_PERU_2026 = {
    '2026-07-28', '2026-07-29', '2026-08-06', '2026-08-30',
    '2026-10-08', '2026-11-01', '2026-12-08', '2026-12-09', '2026-12-25',
}

_SCHEMA_MIGRATED = False


def calcular_sha256(filepath: str) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def cargar_metadatos_modelo() -> dict:
    if os.path.exists(METADATA_PATH):
        with open(METADATA_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    sha = calcular_sha256(MODEL_PATH) if os.path.exists(MODEL_PATH) else "no-model"
    return {
        "model_version": f"PROY-fallback-{sha[:8]}",
        "model_sha256": sha,
        "trained_at": None,
        "algorithm": "GradientBoostingRegressor",
        "sklearn_estimator": "GradientBoostingRegressor",
        "uses_proy_features": False,
        "metrics_test": {"mape": 15.63, "r2": 0.923, "rmse": 4.48, "mae": 2.72},
        "valid_ranges": {},
        "max_plausible_prediction": 250.0,
        "default_thresholds": {
            "service_level": DEFAULT_SERVICE_LEVEL,
            "risk_threshold_high": DEFAULT_RISK_HIGH,
            "risk_threshold_medium": DEFAULT_RISK_MEDIUM,
        },
        "allowed_categories": sorted(list(ALLOWED_CATEGORIES)),
    }


MODEL_META = cargar_metadatos_modelo()

print(f"[BOOT] Cargando modelo serializado desde: {MODEL_PATH}")
try:
    model_pipeline = joblib.load(MODEL_PATH)
    print(f"✓ Modelo '{MODEL_META.get('algorithm')}' ({MODEL_META.get('model_version')}) cargado exitosamente.")
except Exception as e:
    model_pipeline = None
    print(f"⚠ Advertencia: No se pudo cargar el modelo joblib: {e}")


def get_db_connection():
    """Retorna una conexión a Supabase PostgreSQL usando DATABASE_URL."""
    uri = os.getenv("DATABASE_URL", DB_URI).strip()
    if not uri:
        return None
    try:
        return psycopg2.connect(uri, cursor_factory=RealDictCursor, connect_timeout=8)
    except Exception as e:
        print(f"Error conectando a BD: {e}")
        return None


def asegurar_columnas_predicciones(conn):
    """Garantiza de forma idempotente las columnas PROY en predicciones_ml y movimientos_kardex (R5)."""
    global _SCHEMA_MIGRATED
    if _SCHEMA_MIGRATED:
        return
    try:
        with conn.cursor() as cur:
            cur.execute("ALTER TABLE movimientos_kardex ADD COLUMN IF NOT EXISTS venta_perdida NUMERIC(10, 2) NOT NULL DEFAULT 0;")
            cur.execute("ALTER TABLE predicciones_ml ADD COLUMN IF NOT EXISTS input_payload JSONB;")
            cur.execute("ALTER TABLE predicciones_ml ADD COLUMN IF NOT EXISTS demanda_predicha_dia NUMERIC(10, 2);")
            cur.execute("ALTER TABLE predicciones_ml ADD COLUMN IF NOT EXISTS umbral_aplicado NUMERIC(6, 4) DEFAULT 0.9500;")
            cur.execute("ALTER TABLE predicciones_ml ADD COLUMN IF NOT EXISTS degradado BOOLEAN DEFAULT FALSE;")
            cur.execute("ALTER TABLE predicciones_ml ADD COLUMN IF NOT EXISTS motivo_degradacion TEXT;")
            cur.execute("ALTER TABLE predicciones_ml ADD COLUMN IF NOT EXISTS accion_negocio TEXT;")
            cur.execute("ALTER TABLE predicciones_ml ALTER COLUMN modelo_version TYPE VARCHAR(80);")
        conn.commit()
        _SCHEMA_MIGRATED = True
    except Exception as ex:
        conn.rollback()
        print(f"[DB] Aviso migración incremental PROY: {ex}")


def serialize_db_row(row):
    """Convierte Decimal y Date/Datetime a tipos serializables JSON."""
    if not row:
        return row
    res = {}
    for k, v in row.items():
        if isinstance(v, decimal.Decimal):
            res[k] = float(v)
        elif isinstance(v, (datetime.date, datetime.datetime)):
            res[k] = v.isoformat()
        else:
            res[k] = v
    return res


def _to_finite_float(val, field_name: str, errors: list):
    try:
        num = float(val)
        if not math.isfinite(num):
            errors.append(f"El campo '{field_name}' debe ser un número finito.")
            return None
        return num
    except (TypeError, ValueError):
        errors.append(f"El campo '{field_name}' debe ser numérico (recibido: {val!r}).")
        return None


def validar_entrada_prediccion(data: dict) -> tuple[list, dict]:
    """
    Valida estrictamente el esquema JSON y rangos de negocio de POST /api/predict.
    Rechaza campos faltantes, tipos inválidos y valores incoherentes con HTTP 400.
    """
    errors = []
    if not isinstance(data, dict):
        return ["El cuerpo JSON debe ser un objeto válido."], {}

    required_fields = [
        "producto_id", "precio", "costo", "stock_actual",
        "pack_size", "categoria_id", "lead_time_dias", "lag_1d", "lag_7d",
    ]
    for f in required_fields:
        if f not in data or data[f] is None or data[f] == "":
            errors.append(f"Falta el campo obligatorio '{f}'.")

    if errors:
        return errors, {}

    producto_id = str(data["producto_id"]).strip()
    sku = str(data.get("sku", producto_id)).strip() or producto_id
    categoria_id = str(data["categoria_id"]).strip().lower()
    allowed_cats = set(MODEL_META.get("allowed_categories", list(ALLOWED_CATEGORIES)))
    if categoria_id not in allowed_cats:
        errors.append(
            f"Categoría '{categoria_id}' no reconocida. Valores permitidos: {', '.join(sorted(allowed_cats))}."
        )

    precio = _to_finite_float(data["precio"], "precio", errors)
    costo = _to_finite_float(data["costo"], "costo", errors)
    stock_actual = _to_finite_float(data["stock_actual"], "stock_actual", errors)
    pack_size = _to_finite_float(data["pack_size"], "pack_size", errors)
    lag_1d = _to_finite_float(data["lag_1d"], "lag_1d", errors)
    lag_7d = _to_finite_float(data["lag_7d"], "lag_7d", errors)

    try:
        lead_time_dias = int(data["lead_time_dias"])
    except (TypeError, ValueError):
        errors.append("El campo 'lead_time_dias' debe ser un entero.")
        lead_time_dias = None

    media_movil_7d_raw = data.get("media_movil_7d")
    media_movil_7d = (
        _to_finite_float(media_movil_7d_raw, "media_movil_7d", errors)
        if media_movil_7d_raw is not None else
        ((lag_1d + lag_7d) / 2.0 if lag_1d is not None and lag_7d is not None else None)
    )

    std_movil_7d_raw = data.get("std_movil_7d")
    std_movil_7d = (
        _to_finite_float(std_movil_7d_raw, "std_movil_7d", errors)
        if std_movil_7d_raw is not None else
        (max(1.5, media_movil_7d * 0.15) if media_movil_7d is not None else None)
    )

    media_movil_14d_raw = data.get("media_movil_14d")
    media_movil_14d = (
        _to_finite_float(media_movil_14d_raw, "media_movil_14d", errors)
        if media_movil_14d_raw is not None else media_movil_7d
    )

    now_dt = datetime.datetime.now()
    try:
        dia_semana = int(data.get("dia_semana", now_dt.weekday()))
    except (TypeError, ValueError):
        errors.append("El campo 'dia_semana' debe ser entero entre 0 (Lunes) y 6 (Domingo).")
        dia_semana = None

    try:
        es_fin_de_semana = int(data.get("es_fin_de_semana", 1 if (dia_semana in (4, 5, 6)) else 0))
        es_quincena = int(data.get("es_quincena", 1 if now_dt.day in (15, 16, 30, 31, 1) else 0))
        es_feriado = int(data.get("es_feriado", 1 if now_dt.strftime('%Y-%m-%d') in FERIADOS_PERU_2026 else 0))
    except (TypeError, ValueError):
        errors.append("Los indicadores binarios (es_fin_de_semana, es_quincena, es_feriado) deben ser 0 o 1.")
        es_fin_de_semana = es_quincena = es_feriado = None

    nivel_servicio = _to_finite_float(data.get("nivel_servicio", DEFAULT_SERVICE_LEVEL), "nivel_servicio", errors)
    umbral_riesgo_alto = _to_finite_float(data.get("umbral_riesgo_alto", DEFAULT_RISK_HIGH), "umbral_riesgo_alto", errors)
    umbral_riesgo_medio = _to_finite_float(data.get("umbral_riesgo_medio", DEFAULT_RISK_MEDIUM), "umbral_riesgo_medio", errors)

    # Reglas de dominio de negocio
    if precio is not None and precio <= 0:
        errors.append("El 'precio' debe ser mayor que 0 (S/).")
    if costo is not None and costo <= 0:
        errors.append("El 'costo' debe ser mayor que 0 (S/).")
    if precio is not None and costo is not None and precio < costo:
        errors.append(f"El precio (S/ {precio}) no puede ser menor que el costo (S/ {costo}).")
    if stock_actual is not None and stock_actual < 0:
        errors.append("El 'stock_actual' no puede ser negativo.")
    if pack_size is not None and pack_size <= 0:
        errors.append("El 'pack_size' (unidades por bulto) debe ser mayor que 0.")
    if lead_time_dias is not None and not (1 <= lead_time_dias <= 30):
        errors.append("El 'lead_time_dias' debe estar entre 1 y 30 días.")
    if lag_1d is not None and lag_1d < 0:
        errors.append("La venta del día anterior ('lag_1d') no puede ser negativa.")
    if lag_7d is not None and lag_7d < 0:
        errors.append("La venta de hace 7 días ('lag_7d') no puede ser negativa.")
    if media_movil_7d is not None and media_movil_7d < 0:
        errors.append("La 'media_movil_7d' no puede ser negativa.")
    if std_movil_7d is not None and std_movil_7d < 0:
        errors.append("La 'std_movil_7d' no puede ser negativa.")
    if dia_semana is not None and not (0 <= dia_semana <= 6):
        errors.append("El campo 'dia_semana' debe estar entre 0 (Lunes) y 6 (Domingo).")
    if es_fin_de_semana is not None and es_fin_de_semana not in (0, 1):
        errors.append("'es_fin_de_semana' debe ser 0 o 1.")
    if es_quincena is not None and es_quincena not in (0, 1):
        errors.append("'es_quincena' debe ser 0 o 1.")
    if es_feriado is not None and es_feriado not in (0, 1):
        errors.append("'es_feriado' debe ser 0 o 1.")
    if nivel_servicio is not None and not (0.5 <= nivel_servicio <= 0.999):
        errors.append("'nivel_servicio' debe estar entre 0.50 y 0.999.")
    if umbral_riesgo_alto is not None and umbral_riesgo_medio is not None:
        if not (0.01 <= umbral_riesgo_medio < umbral_riesgo_alto <= 0.99):
            errors.append("Los umbrales de riesgo deben cumplir 0.01 <= umbral_riesgo_medio < umbral_riesgo_alto <= 0.99.")

    if errors:
        return errors, {}

    cleaned = {
        "sku": sku,
        "producto_id": producto_id,
        "precio": precio,
        "costo": costo,
        "stock_actual": stock_actual,
        "pack_size": pack_size,
        "categoria_id": categoria_id,
        "lead_time_dias": lead_time_dias,
        "lag_1d": lag_1d,
        "lag_7d": lag_7d,
        "media_movil_7d": media_movil_7d,
        "media_movil_14d": media_movil_14d,
        "std_movil_7d": std_movil_7d,
        "dia_semana": dia_semana,
        "es_fin_de_semana": es_fin_de_semana,
        "es_quincena": es_quincena,
        "es_feriado": es_feriado,
        "nivel_servicio": nivel_servicio,
        "umbral_riesgo_alto": umbral_riesgo_alto,
        "umbral_riesgo_medio": umbral_riesgo_medio,
    }
    return [], cleaned


def verificar_fuera_de_rango(cleaned: dict) -> list:
    """Detecta entradas fuera del dominio operativo entrenado (OOD) para activar degradación controlada."""
    valid_ranges = MODEL_META.get("valid_ranges", {})
    alertas_ood = []

    lag1_max = valid_ranges.get("lag_1d", {}).get("max", 120.0)
    lag7_max = valid_ranges.get("lag_7d", {}).get("max", 120.0)
    media7_max = valid_ranges.get("media_movil_7d", {}).get("max", 100.0)
    precio_max = valid_ranges.get("precio", {}).get("max", 30.0)

    if cleaned["lag_1d"] > lag1_max * 3.0:
        alertas_ood.append(f"lag_1d={cleaned['lag_1d']} excede 3x el máximo entrenado ({lag1_max}).")
    if cleaned["lag_7d"] > lag7_max * 3.0:
        alertas_ood.append(f"lag_7d={cleaned['lag_7d']} excede 3x el máximo entrenado ({lag7_max}).")
    if cleaned["media_movil_7d"] > media7_max * 3.0:
        alertas_ood.append(f"media_movil_7d={cleaned['media_movil_7d']} excede 3x el máximo entrenado ({media7_max}).")
    if cleaned["precio"] > precio_max * 5.0:
        alertas_ood.append(f"precio=S/ {cleaned['precio']} excede 5x el máximo del catálogo (S/ {precio_max}).")

    return alertas_ood


def construir_dataframe_modelo(cleaned: dict) -> pd.DataFrame:
    """Construye el DataFrame exacto con las variables esperadas por el pipeline exportado."""
    row = {
        "precio": cleaned["precio"],
        "costo": cleaned["costo"],
        "lag_1d": cleaned["lag_1d"],
        "lag_7d": cleaned["lag_7d"],
        "media_movil_7d": cleaned["media_movil_7d"],
        "std_movil_7d": cleaned["std_movil_7d"],
        "dia_semana": cleaned["dia_semana"],
        "es_fin_de_semana": cleaned["es_fin_de_semana"],
        "es_quincena": cleaned["es_quincena"],
        "categoria_id": cleaned["categoria_id"],
    }
    if MODEL_META.get("uses_proy_features", False):
        row.update({
            "media_movil_14d": cleaned["media_movil_14d"],
            "tendencia_7d": (cleaned["media_movil_7d"] - cleaned["lag_7d"]) / max(cleaned["lag_7d"], 1.0),
            "ratio_lag1_media7": cleaned["lag_1d"] / max(cleaned["media_movil_7d"], 1.0),
            "margen_pct": (cleaned["precio"] - cleaned["costo"]) / max(cleaned["precio"], 1e-4),
            "es_feriado": cleaned["es_feriado"],
            "dia_sen": math.sin(2 * math.pi * cleaned["dia_semana"] / 7.0),
            "dia_cos": math.cos(2 * math.pi * cleaned["dia_semana"] / 7.0),
        })
    return pd.DataFrame([row])


def generar_explicacion_negocio(
    pred_demanda: float,
    stock_actual: float,
    rop: float,
    ss: float,
    dias_cobertura: float,
    estado_alerta: str,
    bultos_sugeridos: int,
    unidades_sugeridas: float,
    costo_pedido: float,
    degraded: bool,
    degradation_reason: str | None,
) -> tuple[str, str]:
    """Traduce la salida técnica del modelo a lenguaje operativo de tienda (Paso 3)."""
    if degraded:
        explicacion = (
            f"MODO DEGRADADO ACTIVO ({degradation_reason}). Se aplicó la regla manual de respaldo "
            f"(60% venta de hace 7 días + 40% promedio semanal), estimando {pred_demanda} un/día "
            f"y {dias_cobertura} días de cobertura con el stock actual ({stock_actual})."
        )
        accion = (
            f"Escalar revisión al Jefe de Tienda antes de enviar la orden. Referencia de respaldo: "
            f"{bultos_sugeridos} bultos ({unidades_sugeridas} un., S/ {costo_pedido:.2f})."
            if bultos_sugeridos > 0 else
            "Escalar verificación visual de góndola al Jefe de Tienda; según la regla de respaldo no urge pedir hoy."
        )
        return explicacion, accion

    if estado_alerta == "QUIEBRE_ACTUAL":
        explicacion = (
            f"Quiebre de stock confirmado (0 unidades disponibles) frente a una demanda proyectada de "
            f"{pred_demanda} un/día. Cada hora sin reposición genera ventas perdidas directas."
        )
        accion = (
            f"ACCIÓN URGENTE: Reponer desde almacén si hubiera saldo físico y emitir hoy orden prioritaria de "
            f"{bultos_sugeridos} bultos ({unidades_sugeridas} un., costo estimado S/ {costo_pedido:.2f})."
        )
    elif estado_alerta == "QUIEBRE_INMINENTE":
        if stock_actual <= ss:
            explicacion = (
                f"Stock actual ({stock_actual}) por debajo del Stock de Seguridad ({ss}). "
                f"Al ritmo predicho ({pred_demanda} un/día), el producto se agotará en ~{dias_cobertura} días."
            )
        else:
            explicacion = (
                f"Riesgo alto de quiebre: el stock actual ({stock_actual}) está muy por debajo del Punto de Reorden ({rop}). "
                f"Al ritmo predicho ({pred_demanda} un/día), el producto se agotará en ~{dias_cobertura} días."
            )
        accion = (
            f"ALERTA ALTA: Confirmar hoy un pedido al CD de {bultos_sugeridos} bultos "
            f"({unidades_sugeridas} un., S/ {costo_pedido:.2f}) y vigilar reposición en góndola."
        )
    elif estado_alerta == "EMITIR_ORDEN":
        explicacion = (
            f"El stock actual ({stock_actual}) alcanzó el Punto de Reorden ({rop}) considerando una demanda "
            f"predicha de {pred_demanda} un/día y cobertura restante de {dias_cobertura} días."
        )
        accion = (
            f"RECOMENDACIÓN: Programar pedido al CD de {bultos_sugeridos} bultos "
            f"({unidades_sugeridas} un., S/ {costo_pedido:.2f}) para evitar quiebre antes de la próxima entrega."
        )
    else:
        explicacion = (
            f"Inventario saludable: el stock actual ({stock_actual}) cubre {dias_cobertura} días "
            f"frente a una demanda estimada de {pred_demanda} un/día (por encima del ROP de {rop})."
        )
        accion = "SIN ACCIÓN URGENTE: Mantener control habitual en góndola; no es necesario emitir orden hoy."

    return explicacion, accion


def ejecutar_inferencia_individual(cleaned: dict, force_failure: bool = False) -> tuple[dict, int]:
    """
    Ejecuta inferencia ML (o degradación controlada ante fallo/fuera de rango)
    y calcula SS, ROP, probabilidad de quiebre, riesgo y explicación de negocio.
    """
    max_plausible = float(MODEL_META.get("max_plausible_prediction", 250.0))
    ood_issues = verificar_fuera_de_rango(cleaned)

    degraded = False
    degradation_reason = None
    fallback_rule = None
    http_status = 200

    # Regla manual de respaldo verificada y acotada
    backup_pred = round(max(0.5, min(max_plausible, 0.6 * cleaned["lag_7d"] + 0.4 * cleaned["media_movil_7d"])), 2)

    if force_failure or model_pipeline is None:
        degraded = True
        degradation_reason = "SERVICIO_INFERENCIA_NO_DISPONIBLE"
        fallback_rule = "Regla manual de respaldo (0.6*Lag7d + 0.4*Media7d) + escalamiento al Jefe de Tienda"
        pred_demanda = backup_pred
        http_status = 503
    elif ood_issues:
        degraded = True
        degradation_reason = "ENTRADA_FUERA_DE_RANGO: " + " ".join(ood_issues)
        fallback_rule = "Regla manual de respaldo acotada + escalamiento obligatorio por dato atípico"
        pred_demanda = backup_pred
    else:
        try:
            df_in = construir_dataframe_modelo(cleaned)
            raw_pred = float(model_pipeline.predict(df_in)[0])
            if not math.isfinite(raw_pred) or raw_pred <= 0 or raw_pred > max_plausible:
                degraded = True
                degradation_reason = f"PREDICCION_FUERA_DE_RANGO ({raw_pred:.2f} fuera de (0, {max_plausible}])"
                fallback_rule = "Regla manual de respaldo acotada + escalamiento al Jefe de Tienda"
                pred_demanda = backup_pred
            else:
                pred_demanda = max(0.1, round(raw_pred, 2))
        except Exception as ex:
            degraded = True
            degradation_reason = f"ERROR_INFERENCIA: {str(ex)}"
            fallback_rule = "Regla manual de respaldo + escalamiento técnico"
            pred_demanda = backup_pred
            http_status = 503

    # Factor Z según nivel de servicio configurable
    ns = cleaned["nivel_servicio"]
    if ns >= 0.99:
        z = 2.326
    elif ns >= 0.95:
        z = 1.645
    elif ns >= 0.90:
        z = 1.282
    else:
        z = 1.0

    lead_time = cleaned["lead_time_dias"]
    stock_actual = cleaned["stock_actual"]
    pack_size = cleaned["pack_size"]

    ss = round(z * cleaned["std_movil_7d"] * math.sqrt(lead_time), 2)
    lead_time_demand = round(pred_demanda * (lead_time + 1), 2)
    rop = round(lead_time_demand + ss, 2)
    dias_cobertura = round(stock_actual / pred_demanda, 1) if pred_demanda > 0 else 99.0

    # Probabilidad estimada de quiebre (acotada [0.01, 0.99]) y clasificación con umbrales configurables
    if stock_actual <= 0:
        prob_quiebre = 0.99
    elif stock_actual < rop:
        prob_quiebre = round(min(0.98, max(0.05, (rop - stock_actual) / max(rop, 1.0))), 4)
    else:
        margen_sobre_rop = (stock_actual - rop) / max(rop, 1.0)
        prob_quiebre = round(max(0.01, 0.15 * math.exp(-2.0 * margen_sobre_rop)), 4)

    requiere_orden = stock_actual <= rop
    alerta_quiebre = stock_actual <= ss

    if stock_actual <= 0:
        riesgo = "critico"
        estado_alerta = "QUIEBRE_ACTUAL"
    elif alerta_quiebre or prob_quiebre >= cleaned["umbral_riesgo_alto"]:
        riesgo = "alto"
        estado_alerta = "QUIEBRE_INMINENTE"
    elif requiere_orden or prob_quiebre >= cleaned["umbral_riesgo_medio"]:
        riesgo = "medio"
        estado_alerta = "EMITIR_ORDEN"
    else:
        riesgo = "bajo"
        estado_alerta = "OPTIMO"

    if requiere_orden or riesgo in ("critico", "alto"):
        meta_stock = rop + (pred_demanda * 7)
        unidades_necesarias = max(0.0, meta_stock - stock_actual)
        bultos_sugeridos = math.ceil(unidades_necesarias / pack_size) if unidades_necesarias > 0 else 1
        unidades_sugeridas = round(bultos_sugeridos * pack_size, 2)
    else:
        bultos_sugeridos = 0
        unidades_sugeridas = 0.0

    costo_pedido = round(unidades_sugeridas * cleaned["costo"], 2)
    explicacion, accion = generar_explicacion_negocio(
        pred_demanda, stock_actual, rop, ss, dias_cobertura,
        estado_alerta, bultos_sugeridos, unidades_sugeridas,
        costo_pedido, degraded, degradation_reason,
    )

    metrics_test = MODEL_META.get("metrics_test", {})
    payload_resp = {
        "sku": cleaned["sku"],
        "producto_id": cleaned["producto_id"],
        "demanda_predicha_dia": pred_demanda,
        "demanda_predicha_semana": round(pred_demanda * 7, 2),
        "stock_seguridad_ss": ss,
        "punto_reorden_rop": rop,
        "stock_actual": stock_actual,
        "dias_cobertura": dias_cobertura,
        "probabilidad_quiebre": prob_quiebre,
        "riesgo": riesgo,
        "estado_alerta": estado_alerta,
        "requiere_orden": requiere_orden,
        "pedido_sugerido_bultos": bultos_sugeridos,
        "pedido_sugerido_unidades": unidades_sugeridas,
        "costo_pedido_estimado": costo_pedido,
        "umbral_aplicado": {
            "nivel_servicio": cleaned["nivel_servicio"],
            "umbral_riesgo_alto": cleaned["umbral_riesgo_alto"],
            "umbral_riesgo_medio": cleaned["umbral_riesgo_medio"],
        },
        "degraded": degraded,
        "degradation_reason": degradation_reason,
        "fallback_rule": fallback_rule,
        "business_explanation": explicacion,
        "recommended_action": accion,
        "modelo": MODEL_META.get("algorithm", "GradientBoostingRegressor"),
        "model_version": MODEL_META.get("model_version", "PROY-v2"),
        "model_sha256": MODEL_META.get("model_sha256", "")[:16],
        "mape_modelo": metrics_test.get("mape"),
        "r2_modelo": metrics_test.get("r2"),
        "timestamp": datetime.datetime.now().isoformat(),
    }
    return payload_resp, http_status


def registrar_prediccion_bd(cleaned: dict, result: dict) -> tuple[bool, int | None]:
    """Persiste la predicción completa (entrada, salida, probabilidad, versión, timestamp) en Supabase."""
    conn = get_db_connection()
    if not conn:
        return False, None
    try:
        asegurar_columnas_predicciones(conn)
        with conn.cursor() as cur:
            tendencia_sem = round(
                (result["demanda_predicha_dia"] - cleaned["media_movil_7d"]) / max(cleaned["media_movil_7d"], 1.0), 4
            )
            cur.execute("""
                INSERT INTO predicciones_ml (
                    fecha_calculo, producto_id, input_payload, consumo_promedio_7d,
                    demanda_predicha_dia, demanda_predicha_7d, tendencia_semanal,
                    stock_seguridad, punto_reorden, dias_para_agotarse,
                    probabilidad_quiebre, riesgo, pedido_sugerido_bultos,
                    pedido_sugerido_unidades, umbral_aplicado, degradado,
                    motivo_degradacion, accion_negocio, modelo_version,
                    mape_backtest, origen
                ) VALUES (
                    CURRENT_DATE, %s, %s::jsonb, %s,
                    %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s,
                    %s, 'real'
                ) RETURNING id;
            """, (
                cleaned["producto_id"],
                json.dumps(cleaned, ensure_ascii=False),
                round(cleaned["media_movil_7d"], 2),
                result["demanda_predicha_dia"],
                result["demanda_predicha_semana"],
                tendencia_sem,
                result["stock_seguridad_ss"],
                result["punto_reorden_rop"],
                result["dias_cobertura"],
                result["probabilidad_quiebre"],
                result["riesgo"],
                result["pedido_sugerido_bultos"],
                result["pedido_sugerido_unidades"],
                cleaned["nivel_servicio"],
                result["degraded"],
                result["degradation_reason"],
                result["recommended_action"],
                result["model_version"],
                result["mape_modelo"],
            ))
            row = cur.fetchone()
            conn.commit()
            return True, (int(row["id"]) if row else None)
    except Exception as db_ex:
        conn.rollback()
        print(f"Aviso: No se pudo guardar en predicciones_ml: {db_ex}")
        return False, None
    finally:
        conn.close()


# =============================================================================
# ENDPOINTS REST (PROY - SEMANA 17)
# =============================================================================

@app.route("/", methods=["GET", "OPTIONS"])
@app.route("/health", methods=["GET", "OPTIONS"])
@app.route("/api/health", methods=["GET", "OPTIONS"])
def health():
    if request.method == "OPTIONS":
        return jsonify({}), 200
    db_ok = False
    conn = get_db_connection()
    if conn:
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
                db_ok = True
        except Exception:
            pass
        finally:
            conn.close()

    return jsonify({
        "status": "online",
        "service": "API Inventario Inteligente Tiendas 3A (Sede Tantamayo)",
        "model_loaded": model_pipeline is not None,
        "model_algorithm": MODEL_META.get("algorithm"),
        "model_version": MODEL_META.get("model_version"),
        "model_sha256": MODEL_META.get("model_sha256", "")[:16],
        "serialization_env": MODEL_META.get("serialization_env"),
        "trained_at": MODEL_META.get("trained_at"),
        "metrics_test": MODEL_META.get("metrics_test"),
        "default_thresholds": MODEL_META.get("default_thresholds"),
        "database_connected": db_ok,
        "timestamp": datetime.datetime.now().isoformat(),
    }), 200


@app.route("/api/predict", methods=["POST", "OPTIONS"])
def predict():
    if request.method == "OPTIONS":
        return jsonify({}), 200

    data = request.get_json(force=True, silent=True)
    if data is None:
        return jsonify({
            "error": "Cuerpo de la petición JSON vacío o malformado.",
            "code": "INVALID_JSON",
            "details": ["Envía un objeto JSON válido con Content-Type: application/json."],
            "user_message": "No se recibió un formato válido. Verifica los campos e intenta nuevamente.",
        }), 400

    errors, cleaned = validar_entrada_prediccion(data)
    if errors:
        return jsonify({
            "error": "Entrada inválida para inferencia ML.",
            "code": "VALIDATION_ERROR",
            "details": errors,
            "user_message": f"Datos rechazados por validación: {errors[0]}",
        }), 400

    force_failure = (
        bool(data.get("simulate_failure", False)) or
        request.headers.get("X-Simulate-ML-Failure", "").lower() == "true"
    )
    result, status_code = ejecutar_inferencia_individual(cleaned, force_failure=force_failure)

    # Registrar cada predicción individual en Supabase (si persist=False no se especifica)
    should_log = data.get("persist_log", True) is not False
    logged, log_id = (registrar_prediccion_bd(cleaned, result) if should_log else (False, None))
    result["prediction_logged"] = logged
    result["prediction_log_id"] = log_id

    return jsonify(result), status_code


@app.route("/api/predict/batch", methods=["POST", "OPTIONS"])
def predict_batch():
    """Inferencia por lote real en servidor para hidratar el tablero predictivo de los 33 SKUs."""
    if request.method == "OPTIONS":
        return jsonify({}), 200

    data = request.get_json(force=True, silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return jsonify({
            "error": "Se requiere un JSON con lista 'items'.",
            "code": "VALIDATION_ERROR",
        }), 400

    items = data["items"][:100]
    force_failure = (
        bool(data.get("simulate_failure", False)) or
        request.headers.get("X-Simulate-ML-Failure", "").lower() == "true"
    )
    predictions = []
    validation_errors = []
    any_degraded = False

    for idx, item in enumerate(items):
        errs, cleaned = validar_entrada_prediccion(item)
        if errs:
            validation_errors.append({"index": idx, "producto_id": item.get("producto_id"), "errors": errs})
            continue
        res, _ = ejecutar_inferencia_individual(cleaned, force_failure=force_failure)
        if res["degraded"]:
            any_degraded = True
        predictions.append(res)

    return jsonify({
        "count": len(predictions),
        "degraded": any_degraded,
        "model_version": MODEL_META.get("model_version"),
        "model_algorithm": MODEL_META.get("algorithm"),
        "predictions": predictions,
        "validation_errors": validation_errors,
        "timestamp": datetime.datetime.now().isoformat(),
    }), (503 if force_failure else 200)


@app.route("/api/predictions", methods=["GET"])
def list_predictions():
    """Consulta el historial auditable de predicciones registradas en Supabase (entrada, salida, prob., versión, fecha)."""
    limit = min(100, max(1, request.args.get("limit", default=30, type=int)))
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Base de datos no disponible."}), 503
    try:
        asegurar_columnas_predicciones(conn)
        with conn.cursor() as cur:
            cur.execute("""
                SELECT pr.id, pr.fecha_calculo, pr.created_at, pr.producto_id,
                       p.sku, p.nombre AS producto_nombre,
                       pr.input_payload, pr.demanda_predicha_dia, pr.demanda_predicha_7d,
                       pr.stock_seguridad, pr.punto_reorden, pr.dias_para_agotarse,
                       pr.probabilidad_quiebre, pr.riesgo, pr.pedido_sugerido_bultos,
                       pr.pedido_sugerido_unidades, pr.umbral_aplicado, pr.degradado,
                       pr.motivo_degradacion, pr.accion_negocio, pr.modelo_version,
                       pr.mape_backtest, pr.origen
                FROM predicciones_ml pr
                LEFT JOIN productos p ON pr.producto_id = p.id
                ORDER BY pr.created_at DESC, pr.id DESC
                LIMIT %s;
            """, (limit,))
            rows = cur.fetchall()
            return jsonify([serialize_db_row(r) for r in rows]), 200
    except Exception as ex:
        return jsonify({"error": str(ex)}), 500
    finally:
        conn.close()


@app.route("/api/metrics", methods=["GET"])
def get_metrics():
    if os.path.exists(METRICS_PATH):
        with open(METRICS_PATH, "r", encoding="utf-8") as f:
            return jsonify(json.load(f)), 200
    return jsonify({"error": "No se encontró el archivo de métricas."}), 404


@app.route("/api/errors", methods=["GET"])
def get_errors():
    if os.path.exists(ERRORS_PATH):
        with open(ERRORS_PATH, "r", encoding="utf-8") as f:
            return jsonify(json.load(f)), 200
    return jsonify({"error": "No se encontró el archivo de análisis de errores."}), 404


@app.route("/api/clusters", methods=["GET"])
def get_clusters():
    """Devuelve la segmentación K-Means de los 33 SKUs (Extensión opcional Sesión 16)."""
    if os.path.exists(CLUSTERS_PATH):
        with open(CLUSTERS_PATH, "r", encoding="utf-8") as f:
            return jsonify(json.load(f)), 200
    return jsonify({"error": "No se encontró el archivo de clustering."}), 404


@app.route("/api/real-validation", methods=["GET"])
def get_real_validation():
    """Devuelve el reporte caso por caso sobre registros con origen='real' (Condición 5)."""
    if os.path.exists(REAL_VAL_PATH):
        with open(REAL_VAL_PATH, "r", encoding="utf-8") as f:
            return jsonify(json.load(f)), 200
    return jsonify({"error": "No se encontró el reporte de validación real."}), 404


@app.route("/api/products", methods=["GET"])
def get_products():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "No se pudo conectar a la base de datos."}), 503
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT p.id, p.sku, p.codigo_barras, p.nombre, p.categoria_id, c.nombre as categoria_nombre,
                       p.unidad, p.precio, p.costo, p.stock_gondola, p.stock_almacen, p.capacidad_gondola,
                       p.pack_size, p.pack_label, p.lead_time_dias, p.ubicacion, p.abc, p.emoji
                FROM productos p
                JOIN categorias c ON p.categoria_id = c.id
                ORDER BY p.categoria_id, p.sku;
            """)
            rows = cur.fetchall()
            return jsonify([serialize_db_row(r) for r in rows]), 200
    except Exception as ex:
        return jsonify({"error": str(ex)}), 500
    finally:
        conn.close()


@app.route("/api/sales", methods=["GET"])
def get_sales():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Base de datos no disponible."}), 503
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT fecha, producto_id, unidades_vendidas
                FROM historial_ventas
                ORDER BY fecha ASC;
            """)
            rows = cur.fetchall()
            history = {}
            for r in rows:
                pid = r["producto_id"]
                history.setdefault(pid, []).append({
                    "date": r["fecha"].isoformat() if hasattr(r["fecha"], "isoformat") else str(r["fecha"]),
                    "units": float(r["unidades_vendidas"])
                })
            return jsonify({"history": history}), 200
    except Exception as ex:
        return jsonify({"error": str(ex)}), 500
    finally:
        conn.close()


@app.route("/api/movements", methods=["GET", "POST"])
def movements():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Base de datos no disponible."}), 503

    if request.method == "GET":
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT m.*, p.nombre as producto_nombre, p.sku
                    FROM movimientos_kardex m
                    JOIN productos p ON m.producto_id = p.id
                    ORDER BY m.ts DESC LIMIT 100;
                """)
                rows = cur.fetchall()
                return jsonify([serialize_db_row(r) for r in rows]), 200
        except Exception as e:
            return jsonify({"error": str(e)}), 500
        finally:
            conn.close()

    data = request.get_json(force=True, silent=True)
    if not isinstance(data, dict):
        conn.close()
        return jsonify({"error": "Cuerpo inválido."}), 400

    for req_k in ("productId", "type", "qty"):
        if req_k not in data:
            conn.close()
            return jsonify({"error": f"Falta el campo obligatorio '{req_k}'."}), 400

    try:
        asegurar_columnas_predicciones(conn)
        with conn.cursor() as cur:
            m_id = data.get("id", f"MV-{int(datetime.datetime.now().timestamp() * 1000)}")
            ts = int(data.get("ts", int(datetime.datetime.now().timestamp() * 1000)))
            prod_id = str(data["productId"])
            tipo = str(data["type"]).upper()
            qty = float(data["qty"])
            user = str(data.get("user", "Colaborador 3A"))
            reason = str(data.get("reason", "Operación manual"))
            amount = float(data["amount"]) if data.get("amount") is not None else None
            g_after = float(data.get("gondolaAfter", 0))
            a_after = float(data.get("almacenAfter", 0))
            lost_qty = max(0.0, float(data.get("lostQty", data.get("venta_perdida", 0.0)) or 0.0))

            if g_after < 0 or a_after < 0:
                return jsonify({"error": "Los saldos de góndola y almacén no pueden ser negativos."}), 400

            cur.execute("""
                INSERT INTO movimientos_kardex (
                    id, ts, producto_id, tipo, cantidad, usuario, motivo, monto,
                    gondola_despues, almacen_despues, venta_perdida, origen
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'real')
            """, (m_id, ts, prod_id, tipo, qty, user, reason, amount, g_after, a_after, lost_qty))

            cur.execute("""
                UPDATE productos
                SET stock_gondola = %s, stock_almacen = %s, updated_at = NOW()
                WHERE id = %s
            """, (g_after, a_after, prod_id))

            conn.commit()
            return jsonify({"status": "created", "id": m_id}), 201
    except Exception as ex:
        conn.rollback()
        return jsonify({"error": str(ex)}), 500
    finally:
        conn.close()


@app.route("/api/orders", methods=["GET", "POST", "OPTIONS"])
def orders():
    """Persistencia real de órdenes de compra en la tabla ordenes_compra de Supabase."""
    if request.method == "OPTIONS":
        return jsonify({}), 200

    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Base de datos no disponible."}), 503

    if request.method == "GET":
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT o.id, o.producto_id, o.cantidad, o.bultos, o.costo_total,
                           o.fecha_emision, o.fecha_entrega_esperada, o.estado,
                           o.origen, o.created_at, p.nombre AS producto_nombre, p.sku
                    FROM ordenes_compra o
                    LEFT JOIN productos p ON o.producto_id = p.id
                    ORDER BY o.created_at DESC LIMIT 100;
                """)
                rows = cur.fetchall()
                return jsonify([serialize_db_row(r) for r in rows]), 200
        except Exception as ex:
            return jsonify({"error": str(ex)}), 500
        finally:
            conn.close()

    data = request.get_json(force=True, silent=True)
    if not isinstance(data, dict):
        conn.close()
        return jsonify({"error": "Cuerpo JSON inválido."}), 400

    items = data.get("items") if isinstance(data.get("items"), list) else [data]
    if not items:
        conn.close()
        return jsonify({"error": "Debe enviar al menos un pedido en 'items'."}), 400

    created = []
    try:
        with conn.cursor() as cur:
            today = datetime.date.today()
            for idx, it in enumerate(items):
                prod_id = str(it.get("productId") or it.get("producto_id") or "").strip()
                qty = float(it.get("qty") or it.get("cantidad") or 0)
                if not prod_id or qty <= 0:
                    conn.rollback()
                    return jsonify({"error": f"Pedido #{idx + 1} inválido: requiere productId y qty > 0."}), 400

                cur.execute("SELECT pack_size, costo, lead_time_dias FROM productos WHERE id = %s;", (prod_id,))
                prod = cur.fetchone()
                pack_size = float(prod["pack_size"]) if prod else max(1.0, float(it.get("packSize", 1)))
                costo_unit = float(prod["costo"]) if prod else float(it.get("costo", 0))
                lead_days = int(prod["lead_time_dias"]) if prod else int(it.get("leadTimeDays", 2))

                bultos = int(it.get("bultos") or max(1, math.ceil(qty / max(pack_size, 1.0))))
                costo_total = round(qty * costo_unit, 2)
                o_id = str(it.get("id") or f"OC-{int(datetime.datetime.now().timestamp() * 1000)}-{idx}")
                eta = it.get("etaDate") or (today + datetime.timedelta(days=lead_days)).isoformat()

                cur.execute("""
                    INSERT INTO ordenes_compra (
                        id, producto_id, cantidad, bultos, costo_total,
                        fecha_emision, fecha_entrega_esperada, estado, origen
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'pendiente', 'real')
                    ON CONFLICT (id) DO NOTHING;
                """, (o_id, prod_id, qty, bultos, costo_total, today.isoformat(), eta))

                created.append({
                    "id": o_id,
                    "productId": prod_id,
                    "qty": qty,
                    "bultos": bultos,
                    "costoTotal": costo_total,
                    "etaDate": eta,
                    "status": "pendiente",
                })
            conn.commit()
            return jsonify({"status": "created", "orders": created}), 201
    except Exception as ex:
        conn.rollback()
        return jsonify({"error": str(ex)}), 500
    finally:
        conn.close()


@app.route("/api/orders/<order_id>", methods=["PATCH", "OPTIONS"])
def update_order(order_id: str):
    """Actualiza el estado de una orden ('recibido' o 'cancelado') en Supabase."""
    if request.method == "OPTIONS":
        return jsonify({}), 200

    data = request.get_json(force=True, silent=True)
    if not isinstance(data, dict) or data.get("status") not in ("recibido", "cancelado"):
        return jsonify({"error": "Estado inválido. Use 'recibido' o 'cancelado'."}), 400

    new_status = data["status"]
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Base de datos no disponible."}), 503

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM ordenes_compra WHERE id = %s;", (order_id,))
            order = cur.fetchone()
            if not order:
                return jsonify({"error": f"Orden '{order_id}' no encontrada."}), 404

            cur.execute("UPDATE ordenes_compra SET estado = %s WHERE id = %s;", (new_status, order_id))

            # Si se recibe, sumar al almacén y registrar movimiento de ENTRADA
            if new_status == "recibido" and order["estado"] == "pendiente":
                cur.execute(
                    "SELECT stock_gondola, stock_almacen FROM productos WHERE id = %s;",
                    (order["producto_id"],),
                )
                prod = cur.fetchone()
                if prod:
                    new_almacen = float(prod["stock_almacen"]) + float(order["cantidad"])
                    gondola = float(prod["stock_gondola"])
                    cur.execute(
                        "UPDATE productos SET stock_almacen = %s, updated_at = NOW() WHERE id = %s;",
                        (new_almacen, order["producto_id"]),
                    )
                    cur.execute("""
                        INSERT INTO movimientos_kardex (
                            id, ts, producto_id, tipo, cantidad, usuario, motivo, monto,
                            gondola_despues, almacen_despues, origen
                        ) VALUES (%s, %s, %s, 'ENTRADA', %s, 'Almacén Turno A', %s, %s, %s, %s, 'real')
                    """, (
                        f"MV-OC-{int(datetime.datetime.now().timestamp() * 1000)}",
                        int(datetime.datetime.now().timestamp() * 1000),
                        order["producto_id"],
                        float(order["cantidad"]),
                        f"Recepción de pedido {order_id}",
                        float(order["costo_total"]),
                        gondola,
                        new_almacen,
                    ))
            conn.commit()
            return jsonify({"status": "updated", "id": order_id, "estado": new_status}), 200
    except Exception as ex:
        conn.rollback()
        return jsonify({"error": str(ex)}), 500
    finally:
        conn.close()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print("\n=======================================================")
    print(f" Servidor Flask Tiendas 3A (PROY) en puerto {port}")
    print(f" Modelo: {MODEL_META.get('algorithm')} ({MODEL_META.get('model_version')})")
    print(f" Endpoint Inferencia ML: POST http://localhost:{port}/api/predict")
    print("=======================================================\n")
    app.run(host="0.0.0.0", port=port, debug=False)
