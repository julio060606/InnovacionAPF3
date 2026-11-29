"""
Generador del Notebook Oficial PROY (Semana 17):
backend/PROY_TD_Grupo3_ML_Innovacion.ipynb

El notebook corre de inicio a fin en un entorno limpio (Colab, Jupyter o local)
sin errores, con RANDOM_STATE = 42 fijo, demostrando:
 - Paso 2a: Tabla de corrección de APF3, 7 criterios de coherencia y APF3 corregido
 - Paso 2b: Ciclo de mejora PROY, comparación APF3 -> Corregido -> PROY, decisión final
 - Condición 5: Evaluación sobre registros con origen = 'real'
 - Extensión Sesión 16: Clustering K-Means (Silhouette y Davies-Bouldin)
 - Modelo servido: exportación con hash SHA-256, metadatos e inferencia de ejemplo
"""

import json
import os


def md_cell(text: str) -> dict:
    lines = [line + "\n" for line in text.strip("\n").splitlines()]
    if lines:
        lines[-1] = lines[-1].rstrip("\n")
    return {"cell_type": "markdown", "metadata": {}, "source": lines}


def code_cell(code: str) -> dict:
    lines = [line + "\n" for line in code.strip("\n").splitlines()]
    if lines:
        lines[-1] = lines[-1].rstrip("\n")
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": lines,
    }


def build_notebook() -> dict:
    cells = [
        md_cell("""
# Proyecto Final (PROY — Semana 17): Corrección, Mejora y Despliegue de Modelo ML
## Sistema de Inventario Inteligente — Tiendas 3A (Sede Av. Tantamayo 1032, SMP)
**Curso:** Innovación y Transformación Digital (UTP — Ciclo 2026-2)  
**Reproducibilidad:** `RANDOM_STATE = 42`, partición cronológica fija (`2026-10-22`), dependencias en `requirements.txt`.
"""),
        code_cell("""
import os
import json
import joblib
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# Asegurar acceso a train_model.py desde la carpeta backend/
if os.path.exists("backend/train_model.py") and not os.path.exists("train_model.py"):
    os.chdir("backend")

import train_model as tm
print(f"Entorno listo | RANDOM_STATE = {tm.RANDOM_STATE} | Corte cronológico = {tm.SPLIT_DATE.strftime('%Y-%m-%d')}")
"""),
        md_cell("""
## 1. Paso 2a — Tabla de Corrección de APF3
Cada observación técnica detectada en el entregable de APF3 se corrige explícitamente con evidencia verificable en el código.
"""),
        code_cell("""
df_corr = pd.DataFrame(tm.construir_tabla_correccion_apf3())
print(df_corr.to_string(index=False))
"""),
        md_cell("""
## 2. Ejecución Integral del Pipeline PROY (Paso 2a + Paso 2b + Clustering K-Means)
Se ejecuta el pipeline reproducible completo:
- Validación de los **7 criterios de coherencia** en código (Condición 6).
- Misma partición cronológica (`2026-10-22`) y `RANDOM_STATE = 42` para `APF3 Corregido` y los modelos nuevos de `PROY`.
- Selección exclusiva por validación cruzada temporal (`TimeSeriesSplit`) sobre entrenamiento (sin tocar el test set para elegir).
- Evaluación única del conjunto de prueba intacto al final.
- Exportación versionada (`modelo_demanda_3a.joblib` + `modelo_metadata.json` con SHA-256).
"""),
        code_cell("""
tm.entrenar_y_evaluar()
"""),
        md_cell("""
## 3. Ficha Actualizada de Coherencia (7 Criterios) y Trazabilidad al Contrato de Datos
"""),
        code_cell("""
with open("metricas_modelos.json", "r", encoding="utf-8") as f:
    metricas = json.load(f)

coh = metricas["auditoria_coherencia_7_criterios"]
print(f"Criterios cumplidos: {coh['criterios_cumplidos']}/{coh['total_criterios']}")
df_criterios = pd.DataFrame(coh["criterios"])
print(df_criterios[["numero", "criterio", "cumple", "evidencia"]].to_string(index=False))

print("\\n--- Tabla de Trazabilidad contra el Contrato de Datos (APF2 -> PROY) ---")
df_traz = pd.DataFrame(coh["tabla_trazabilidad_contrato"])
print(df_traz.to_string(index=False))
"""),
        md_cell("""
## 4. Comparación Obligatoria: Línea Base → APF3 Entregado → APF3 Corregido → PROY
"""),
        code_cell("""
df_comp = pd.DataFrame(metricas["tabla_comparativa"])
print(df_comp.to_string(index=False))

print("\\n--- Delta frente a APF3 Corregido y Decisión Final ---")
print(json.dumps(metricas["delta_vs_apf3_corregido"], indent=2, ensure_ascii=False))

print("\\n--- Impacto en Lenguaje de Negocio (Stock de Seguridad en Soles, Test Set) ---")
print(json.dumps(metricas["impacto_negocio_test"], indent=2, ensure_ascii=False))
"""),
        md_cell("""
## 5. Validación sobre Registros Reales (Condición 5) y Extensión de Clustering (Sesión 16)
"""),
        code_cell("""
with open("validacion_reales.json", "r", encoding="utf-8") as f:
    val_reales = json.load(f)
print("=== Estado Validación Registros Reales (Condición 5) ===")
print(json.dumps({k: v for k, v in val_reales.items() if k != "casos"}, indent=2, ensure_ascii=False))
if val_reales.get("casos"):
    print(pd.DataFrame(val_reales["casos"]).head(10).to_string(index=False))

with open("clustering_skus.json", "r", encoding="utf-8") as f:
    clusters = json.load(f)
print("\\n=== Extensión Opcional: Segmentación K-Means (33 SKUs) ===")
print(f"Algoritmo: {clusters['algoritmo']} | k={clusters['k_seleccionado']} | Silhouette={clusters['silhouette_score']} | Davies-Bouldin={clusters['davies_bouldin_index']}")
print(pd.DataFrame(clusters["clusters"])[["cluster_id", "nombre", "cantidad_skus", "demanda_media_prom", "accion_negocio"]].to_string(index=False))
"""),
        md_cell("""
## 6. Verificación del Modelo Exportado (Versión, Hash SHA-256, Inferencia y Manejo de Errores)
"""),
        code_cell("""
with open("modelo_metadata.json", "r", encoding="utf-8") as f:
    meta = json.load(f)

print(f"Versión del modelo servido: {meta['model_version']}")
print(f"SHA-256: {meta['model_sha256']}")
print(f"Algoritmo: {meta['algorithm']} ({meta['sklearn_estimator']})")
print(f"Métricas en Test intacto: {meta['metrics_test']}")

# Demostración usando la misma lógica de validación e inferencia del backend Flask
import app as api

registro_valido = {
    "sku": "3A-FV-001",
    "producto_id": "fv-mandarina",
    "precio": 4.5,
    "costo": 3.1,
    "stock_actual": 12.0,
    "pack_size": 10.0,
    "categoria_id": "fv",
    "lead_time_dias": 1,
    "lag_1d": 18.0,
    "lag_7d": 22.0,
    "media_movil_7d": 19.4,
    "std_movil_7d": 2.8,
    "dia_semana": 5,
    "es_fin_de_semana": 1,
    "es_quincena": 1,
    "nivel_servicio": 0.95,
}
errs, cleaned = api.validar_entrada_prediccion(registro_valido)
assert not errs, f"Error inesperado: {errs}"
resp_ok, status_ok = api.ejecutar_inferencia_individual(cleaned)
print("\\n[Escenario 1 - Registro nuevo válido] HTTP", status_ok)
print("Demanda predicha:", resp_ok["demanda_predicha_dia"], "| Riesgo:", resp_ok["riesgo"], "| Prob:", resp_ok["probabilidad_quiebre"])
print("Explicación:", resp_ok["business_explanation"])
print("Acción:", resp_ok["recommended_action"])

errs_bad, _ = api.validar_entrada_prediccion({"producto_id": "fv-mandarina", "precio": -5, "costo": 3.1, "stock_actual": -2, "pack_size": 0, "categoria_id": "invalida", "lead_time_dias": 1, "lag_1d": 10, "lag_7d": 10})
print("\\n[Escenario 2 - Entrada inválida rechazada] Errores detectados:", len(errs_bad))
for e in errs_bad[:4]:
    print(" -", e)

resp_deg, status_deg = api.ejecutar_inferencia_individual(cleaned, force_failure=True)
print("\\n[Escenario 3 - Degradación controlada ante caída ML] HTTP", status_deg, "| degraded =", resp_deg["degraded"])
print("Regla de respaldo:", resp_deg["fallback_rule"])
"""),
    ]

    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            },
            "language_info": {
                "name": "python",
                "version": "3.12.0",
            },
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    out_path = os.path.join(base_dir, "PROY_TD_Grupo3_ML_Innovacion.ipynb")
    nb = build_notebook()
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(nb, f, indent=2, ensure_ascii=False)
    print(f"✓ Notebook PROY generado exitosamente en: {out_path}")


if __name__ == "__main__":
    main()
