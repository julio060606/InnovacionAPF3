"""
=============================================================================
SUITE DE TESTS DE CUMPLIMIENTO PROY (SEMANA 17) — TIENDAS 3A
Compatible con `python backend/test_proy_compliance.py`, `unittest` y `pytest`.

Verifica automáticamente cada requisito técnico y de código de la Consigna:
  1. Seguridad y Normativa (Ley N.° 29733 — sin secretos ni PII)
  2. Entregables de código y CHANGELOG APF3 -> PROY
  3. Reproducibilidad, RANDOM_STATE fijo y versionado SHA-256
  4. Paso 2a: Tabla de corrección y 7 criterios de coherencia en código
  5. Paso 2b: Ciclo de mejora, comparación APF3 -> Corregido -> PROY y meta MAPE
  6. Condición 5: Validador de ingesta real (sin PII, rotulado origen='real')
  7. Extensión Sesión 16: Clustering K-Means con Silhouette y Davies-Bouldin
  8. Paso 3: API /api/predict (normal, umbral configurable, HTTP 400, OOD, 503, batch)
  9. Persistencia SQL (predicciones_ml auditable + ordenes_compra)
=============================================================================
"""

import os
import re
import sys
import json
import hashlib
import unittest
import subprocess
import pandas as pd

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(BACKEND_DIR)

if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import app as flask_app_module
import train_model as tm
import import_real_data as ird

VALID_PAYLOAD = {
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
    "persist_log": False,
}


class TestProyCompliance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        flask_app_module.app.config["TESTING"] = True
        cls.client = flask_app_module.app.test_client()

    def test_01_seguridad_sin_credenciales_ni_pii(self):
        """Ley N.° 29733: Ningún archivo del repositorio debe exponer contraseñas ni nombres propios."""
        forbidden = re.compile(r"postgresql://[^:\s'\"]+:[^@\s\[\]<>]+@|Rosa \(|Luis \(")
        hallazgos = []
        exts = (".py", ".ts", ".tsx", ".md", ".sql", ".json", ".txt", ".ipynb", ".example")
        for root, dirs, files in os.walk(REPO_ROOT):
            dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "dist", "__pycache__", ".venv", "venv")]
            for fname in files:
                if not fname.endswith(exts):
                    continue
                fpath = os.path.join(root, fname)
                if os.path.abspath(fpath) == os.path.abspath(__file__):
                    continue
                with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
                if forbidden.search(content):
                    hallazgos.append(os.path.relpath(fpath, REPO_ROOT))
        self.assertEqual(hallazgos, [], f"Se detectaron credenciales o nombres personales en: {hallazgos}")

    def test_02_entregables_y_changelog(self):
        """Sección 5: Deben existir CHANGELOG, requirements.txt, notebook PROY y artefactos ML."""
        requeridos = [
            "CHANGELOG.md",
            "README.md",
            "backend/requirements.txt",
            "backend/PROY_TD_Grupo3_ML_Innovacion.ipynb",
            "backend/modelo_demanda_3a.joblib",
            "backend/modelo_metadata.json",
            "backend/metricas_modelos.json",
            "backend/clustering_skus.json",
            "backend/validacion_reales.json",
            "backend/import_real_data.py",
            "backend/estimacion_impacto.py",
            "backend/sim_quiebres.py",
            "backend/db/enable_rls.sql",
            "backend/data/plantilla_registros_reales_3a.csv",
        ]
        faltantes = [r for r in requeridos if not os.path.exists(os.path.join(REPO_ROOT, r))]
        self.assertEqual(faltantes, [], f"Faltan entregables obligatorios: {faltantes}")

        with open(os.path.join(BACKEND_DIR, "requirements.txt"), "r", encoding="utf-8") as f:
            req_lines = [l.strip() for l in f if l.strip() and not l.strip().startswith("#")]
        self.assertTrue(all("==" in l for l in req_lines), "Todas las dependencias en requirements.txt deben tener versión fijada (==)")

        with open(os.path.join(REPO_ROOT, "CHANGELOG.md"), "r", encoding="utf-8") as f:
            ch = f.read()
        self.assertIn("PROY", ch)
        self.assertIn("APF3", ch)
        self.assertIn("APF2", ch)

    def test_03_reproducibilidad_y_versionado_sha256(self):
        """Condición 7 & Paso 2b: random_state fijo y modelo exportado con versión y SHA-256 íntegro."""
        self.assertEqual(tm.RANDOM_STATE, 42)
        meta_path = os.path.join(BACKEND_DIR, "modelo_metadata.json")
        model_path = os.path.join(BACKEND_DIR, "modelo_demanda_3a.joblib")
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)

        self.assertTrue(meta["model_version"].startswith("PROY-"))
        self.assertEqual(meta["random_state"], 42)
        self.assertIn("serialization_env", meta)
        self.assertIn("scikit_learn", meta["serialization_env"])

        h = hashlib.sha256()
        with open(model_path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        self.assertEqual(meta["model_sha256"], h.hexdigest())

    def test_04_paso2a_tabla_correccion_y_7_criterios(self):
        """Paso 2a & Condición 6: Tabla de corrección de APF3 y 7 criterios explícitos en código."""
        with open(os.path.join(BACKEND_DIR, "metricas_modelos.json"), "r", encoding="utf-8") as f:
            m = json.load(f)

        self.assertGreaterEqual(len(m["tabla_correccion_apf3"]), 5)
        coh = m["auditoria_coherencia_7_criterios"]
        self.assertEqual(coh["total_criterios"], 7)
        self.assertEqual(len(coh["criterios"]), 7)

        for idx in range(6):
            c = coh["criterios"][idx]
            self.assertTrue(c["cumple"], f"Criterio C{c['numero']} ({c['criterio']}) falló: {c['evidencia']}")

        self.assertTrue(set(coh["rotulado_origen"].keys()).issubset({"real", "simulado"}))
        self.assertGreaterEqual(len(coh["tabla_trazabilidad_contrato"]), 3)

    def test_05_paso2b_mejora_y_comparacion_apf3_proy(self):
        """Paso 2b: Comparación obligatoria Línea base -> APF3 entregado -> APF3 corregido -> PROY."""
        with open(os.path.join(BACKEND_DIR, "metricas_modelos.json"), "r", encoding="utf-8") as f:
            m = json.load(f)

        tabla = m["tabla_comparativa"]
        nombres = [r["Modelo"] for r in tabla]
        self.assertTrue(any("Dummy" in n for n in nombres))
        self.assertTrue(any("APF3 Entregado" in n for n in nombres))
        self.assertTrue(any("APF3 Corregido" in n for n in nombres))
        self.assertTrue(any("PROY" in n for n in nombres))

        self.assertGreaterEqual(len(m["espacios_busqueda_cv"]), 4)
        delta = m["delta_vs_apf3_corregido"]
        self.assertTrue(delta["mejora_confirmada_en_cv"])
        self.assertLess(delta["test_mape_delta_pp"], 0)

        ganador_row = next(r for r in tabla if r["Modelo"] == m["modelo_seleccionado"])
        self.assertLessEqual(ganador_row["Test MAPE (%)"], 16.0)

    def test_06_importador_reales_valida_y_rechaza_pii(self):
        """Condición 5 & Ley N.° 29733: import_real_data rechaza PII/rangos inválidos y rotula origen='real'."""
        df_base = pd.read_csv(os.path.join(BACKEND_DIR, "data", "dataset_ventas_3a.csv"))
        cat = ird.cargar_catalogo_desde_dataset(df_base)

        df_pii = pd.DataFrame([{"fecha": "2026-11-12", "producto_id": "lac-leche", "unidades_vendidas": 30, "dni": "12345678"}])
        with self.assertRaisesRegex(ValueError, "29733"):
            ird.normalizar_y_validar_reales(df_pii, cat)

        df_neg = pd.DataFrame([{"fecha": "2026-11-12", "producto_id": "lac-leche", "unidades_vendidas": -5}])
        with self.assertRaisesRegex(ValueError, "negativas"):
            ird.normalizar_y_validar_reales(df_neg, cat)

        df_ok = pd.DataFrame([{"fecha": "2026-11-12", "producto_id": "lac-leche", "unidades_vendidas": 38}])
        out = ird.normalizar_y_validar_reales(df_ok, cat)
        self.assertEqual(len(out), 1)
        self.assertEqual(out.iloc[0]["origen"], "real")
        self.assertEqual(out.iloc[0]["ingresos_soles"], round(38 * cat["lac-leche"]["precio"], 2))

    def test_07_clustering_extension_sesion16(self):
        """Extensión opcional Sesión 16 (+0.5 pts): K-Means con Silhouette, Davies-Bouldin y acción de negocio."""
        with open(os.path.join(BACKEND_DIR, "clustering_skus.json"), "r", encoding="utf-8") as f:
            cl = json.load(f)

        self.assertEqual(cl["algoritmo"], "KMeans")
        self.assertGreaterEqual(cl["k_seleccionado"], 3)
        self.assertGreater(cl["silhouette_score"], 0.2)
        self.assertGreater(cl["davies_bouldin_index"], 0)
        self.assertEqual(len(cl["asignacion_skus"]), 33)
        self.assertTrue(all(len(c["accion_negocio"]) > 20 for c in cl["clusters"]))

    def test_08_api_health_metrics_clusters(self):
        """Endpoints informativos devuelven versión dinámica, métricas reales y clústeres."""
        r_health = self.client.get("/api/health")
        self.assertEqual(r_health.status_code, 200)
        h = r_health.get_json()
        self.assertTrue(h["model_loaded"])
        self.assertTrue(h["model_version"].startswith("PROY-"))
        self.assertGreaterEqual(len(h["model_sha256"]), 8)

        self.assertEqual(self.client.get("/api/metrics").status_code, 200)
        self.assertEqual(self.client.get("/api/clusters").status_code, 200)
        self.assertEqual(self.client.get("/api/real-validation").status_code, 200)

    def test_09_api_predict_caso_normal(self):
        """Paso 3 (Escenario 1): Registro nuevo dispara predicción real con explicación en lenguaje de negocio."""
        res = self.client.post("/api/predict", json=VALID_PAYLOAD)
        self.assertEqual(res.status_code, 200)
        d = res.get_json()
        self.assertFalse(d["degraded"])
        self.assertGreater(d["demanda_predicha_dia"], 0)
        self.assertGreater(d["probabilidad_quiebre"], 0.0)
        self.assertLessEqual(d["probabilidad_quiebre"], 1.0)
        self.assertTrue(d["model_version"].startswith("PROY-"))
        self.assertGreater(len(d["business_explanation"]), 20)
        self.assertGreater(len(d["recommended_action"]), 15)
        self.assertIn("timestamp", d)

    def test_10_api_predict_umbral_configurable(self):
        """Paso 2b: Umbral (nivel de servicio) configurable modifica SS y se refleja en respuesta."""
        r90 = self.client.post("/api/predict", json={**VALID_PAYLOAD, "nivel_servicio": 0.90}).get_json()
        r99 = self.client.post("/api/predict", json={**VALID_PAYLOAD, "nivel_servicio": 0.99}).get_json()
        self.assertGreater(r99["stock_seguridad_ss"], r90["stock_seguridad_ss"])
        self.assertEqual(r99["umbral_aplicado"]["nivel_servicio"], 0.99)

    def test_11_api_predict_entradas_invalidas_http400(self):
        """Paso 3 (Escenario 2a): Entradas inválidas son rechazadas con HTTP 400 y mensaje claro."""
        r1 = self.client.post("/api/predict", json={"foo": "bar"})
        self.assertEqual(r1.status_code, 400)
        self.assertEqual(r1.get_json()["code"], "VALIDATION_ERROR")

        bad = {**VALID_PAYLOAD, "precio": -5, "costo": 3.1, "stock_actual": -2, "pack_size": 0, "categoria_id": "inexistente"}
        r2 = self.client.post("/api/predict", json=bad)
        self.assertEqual(r2.status_code, 400)
        body = r2.get_json()
        self.assertEqual(body["code"], "VALIDATION_ERROR")
        self.assertGreaterEqual(len(body["details"]), 4)
        self.assertIn("user_message", body)

    def test_12_api_predict_degradacion_fuera_de_rango(self):
        """Paso 3 (Escenario 2b - Excelente): Entrada fuera de rango activa degradación controlada."""
        res = self.client.post("/api/predict", json={**VALID_PAYLOAD, "lag_1d": 9999.0, "lag_7d": 5000.0})
        self.assertEqual(res.status_code, 200)
        d = res.get_json()
        self.assertTrue(d["degraded"])
        self.assertIn("ENTRADA_FUERA_DE_RANGO", d["degradation_reason"])
        self.assertTrue(bool(d["fallback_rule"]))
        self.assertIn("MODO DEGRADADO", d["business_explanation"])

    def test_13_api_predict_degradacion_servicio_caido(self):
        """Paso 3 (Escenario 2c - Excelente): Servicio de inferencia caído responde 503 con regla de respaldo."""
        res = self.client.post("/api/predict", json={**VALID_PAYLOAD, "simulate_failure": True})
        self.assertEqual(res.status_code, 503)
        d = res.get_json()
        self.assertTrue(d["degraded"])
        self.assertEqual(d["degradation_reason"], "SERVICIO_INFERENCIA_NO_DISPONIBLE")
        self.assertGreater(d["demanda_predicha_dia"], 0)
        self.assertTrue(bool(d["fallback_rule"]))

    def test_14_api_predict_batch(self):
        """Inferencia por lote responde para múltiples SKUs del flujo principal."""
        res = self.client.post(
            "/api/predict/batch",
            json={"items": [VALID_PAYLOAD, {**VALID_PAYLOAD, "producto_id": "lac-leche", "categoria_id": "lac"}]},
        )
        self.assertEqual(res.status_code, 200)
        d = res.get_json()
        self.assertEqual(d["count"], 2)
        self.assertTrue(d["model_version"].startswith("PROY-"))

    def test_15_schema_sql_y_rutas_persistencia(self):
        """Sección 4: schema.sql y app.py cubren auditoría completa de predicciones y persistencia de órdenes."""
        with open(os.path.join(BACKEND_DIR, "db", "schema.sql"), "r", encoding="utf-8") as f:
            sql = f.read()
        for col in ("input_payload", "demanda_predicha_dia", "umbral_aplicado", "degradado", "modelo_version", "ordenes_compra", "venta_perdida"):
            self.assertIn(col, sql)

        rules = {r.rule for r in flask_app_module.app.url_map.iter_rules()}
        self.assertIn("/api/predictions", rules)
        self.assertIn("/api/orders", rules)
        self.assertIn("/api/orders/<order_id>", rules)
        self.assertIn("/api/clusters", rules)

    def test_16_impacto_negocio_script_ejecuta(self):
        """Scripts del Anexo E (impacto_negocio, estimacion_impacto y sim_quiebres) corren limpios."""
        proc = subprocess.run(
            [sys.executable, os.path.join(BACKEND_DIR, "impacto_negocio.py")],
            capture_output=True, text=True, check=True,
        )
        data = json.loads(proc.stdout)
        self.assertGreater(data["ahorro_soles"], 0)
        self.assertGreater(data["ahorro_pct"], 0)

        proc_est = subprocess.run(
            [sys.executable, os.path.join(BACKEND_DIR, "estimacion_impacto.py")],
            capture_output=True, text=True, check=True,
        )
        est = json.loads(proc_est.stdout)
        self.assertAlmostEqual(est["ventas_dia_33sku"], 2990.0, places=1)
        self.assertGreater(est["reduccion_equilibrio_pct"], 0)

        proc_sim = subprocess.run(
            [sys.executable, os.path.join(BACKEND_DIR, "sim_quiebres.py")],
            capture_output=True, text=True, check=True,
        )
        sim = json.loads(proc_sim.stdout)
        self.assertLess(sim["modelo_proy"]["inventario_promedio_soles"], sim["regla_lag7d"]["inventario_promedio_soles"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
