# CHANGELOG — Sistema de Inventario Inteligente Tiendas 3A (Sede Tantamayo)

Registro oficial de evolución técnica del sistema entre entregables (**APF2 → APF3 → PROY**), conforme a los requisitos de la Consigna de Evaluación Final (UTP — Ciclo 2026-2).

---

## [PROY — v2.0.0] · Semana 17 (Integración Final, Corrección ML, Mejora y Resiliencia)

### Correcciones sobre APF3 (Paso 2a)
- **CORR-01 · Uso real de `GridSearchCV.best_estimator_`:** En `backend/train_model.py` se corrigió el descarte de `best_estimator_` en Random Forest y Gradient Boosting; ahora la selección de hiperparámetros usa estrictamente validación cruzada temporal (`TimeSeriesSplit(n_splits=4)`) sobre entrenamiento sin tocar el test set.
- **CORR-02 · Eliminación de métricas hardcodeadas:** Los gráficos (`grafico_prediccion_vs_real.png`, `grafico_residuos.png`), la API (`backend/app.py`) y el modal frontend (`MLInferenceDialog.tsx`) leen dinámicamente las métricas, versión y hash SHA-256 desde `backend/modelo_metadata.json`.
- **CORR-03 · 7 criterios de coherencia automatizados en código:** Se amplió la auditoría en `backend/train_model.py` (`auditar_coherencia_7_criterios`) para verificar explícitamente los 7 criterios de la Sección 4.2 (escala del negocio, rangos/unidades, consistencia lógica/temporal, relaciones plausibles, señal ni nula ni perfecta, Contrato de Datos APF2 y mezcla `real` + `simulado`).
- **CORR-04 · Seguridad y anonimización (Ley N.° 29733):** Se eliminaron las credenciales hardcodeadas de Supabase en `backend/app.py`, `backend/db/migrate_and_seed.py` y `README.md` (lectura exclusiva desde `DATABASE_URL` vía `.env`), y se anonimizaron los nombres propios en seeds (`Repositor Turno A`, `Almacén Turno A`).
- **CORR-05 · Limpieza de artefactos duplicados:** Se consolidó la estructura de notebooks y scripts eliminando duplicados de APF3 y generando el notebook oficial `backend/PROY_TD_Grupo3_ML_Innovacion.ipynb`.

### Mejoras del Modelo ML y Extensiones (Paso 2b + Sesión 16)
- **Nuevas variables de negocio sin fuga temporal (`shift(1)`):** `media_movil_14d`, `tendencia_7d`, `ratio_lag1_media7`, `margen_pct`, `es_feriado` (feriados nacionales Perú 2026), `dia_sen` y `dia_cos`, manteniendo exactamente la misma partición cronológica (`2026-10-22`, `2,145` train / `594` test) y `RANDOM_STATE = 42`.
- **Alineación CV con métrica de negocio y nuevos algoritmos U3:** Se evaluaron `Ridge`, `RandomForestRegressor`, `GradientBoostingRegressor` (incluyendo pérdida `huber`) y `ExtraTreesRegressor` mediante `GridSearchCV` optimizando CV MAPE en train.
- **Mejora verificada en conjunto de prueba intacto:**
  - `APF3 Entregado` (referencia): Test MAPE = `15.63%`, Test RMSE = `4.48`, Test MAE = `2.72`, Test R² = `0.923`.
  - `APF3 Corregido (GB - CV real)`: CV MAPE = `15.51%`, Test MAPE = `15.54%`, Test RMSE = `4.51`, Test MAE = `2.73`, Test R² = `0.922`.
  - `PROY Extra Trees Regressor` (ganador por CV Train = `14.89%`): Test MAPE = **`14.68%`** (`-0.86 pp` vs APF3 corregido), Test RMSE = **`4.45`**, Test MAE = **`2.67`**, Test R² = **`0.925`**.
- **Versionado trazable del modelo servido:** Exportación de `backend/modelo_metadata.json` con `model_version` (`PROY-YYYYMMDD-<sha8>`), `model_sha256`, rangos válidos de entrada y umbrales por defecto.
- **Ingesta y validación de registros reales (Condición 5):** Se añadió `backend/import_real_data.py` y `backend/data/plantilla_registros_reales_3a.csv` para validar e incorporar ≥ 30 registros reales anonimizados con `origen = 'real'` sin fabricar datos simulados como reales, evaluando los primeros 30 caso por caso en `backend/validacion_reales.json`.
- **Extensión opcional de Clustering (Sesión 16):** Segmentación de los 33 SKUs con **K-Means** (`k=3`, `Silhouette = 0.3532`, `Davies-Bouldin = 0.7461`) con acciones operativas diferenciadas por clúster, expuesta en `GET /api/clusters` y visible en `PredictionsPage.tsx`.
- **Reproducibilidad y scripts del Anexo E:** Versiones exactas fijadas (`==`) en `backend/requirements.txt`, entorno de serialización anotado (`serialization_env`) en `modelo_metadata.json`, y scripts reproducibles `backend/estimacion_impacto.py` y `backend/sim_quiebres.py`.
- **Captura estructurada de `venta_perdida` (Recomendación R5 de APF3):** Columna `venta_perdida` añadida en `movimientos_kardex` y enviada desde `MovementDialog.tsx` cuando la demanda supera el stock en góndola.

### Integración End-to-End, Validaciones y Degradación Controlada (Paso 3)
- **Validación estricta HTTP 400 en `POST /api/predict`:** Rechaza campos faltantes, tipos no numéricos, precios/costos inválidos (`precio <= 0`, `precio < costo`), `pack_size <= 0`, stock negativo o categorías inexistentes con mensajes claros en español.
- **Degradación controlada (fuera de rango y caída de inferencia):** Detección automática de inputs/predicciones fuera de rango (OOD) y fallo de servicio (`HTTP 503` / `degraded = true`), aplicando la regla manual de respaldo (`0.6*Lag7d + 0.4*Media7d`) con escalamiento explícito al Jefe de Tienda.
- **Registro auditable completo en Supabase (`predicciones_ml`):** Se añadieron las columnas `input_payload (JSONB)`, `demanda_predicha_dia`, `umbral_aplicado`, `degradado`, `motivo_degradacion` y `accion_negocio`, consultables en `GET /api/predictions` y desde la consola ML en vivo.
- **Flujo principal del MVP conectado al modelo Python:**
  - `StoreProvider` sincroniza los 33 SKUs vía `POST /api/predict/batch` y alimenta `insights`, alertas y KPIs con las predicciones reales del servidor.
  - Registrar un movimiento en `MovementDialog` persiste en Supabase y dispara automáticamente `POST /api/predict` con el nuevo stock, mostrando la decisión en lenguaje de negocio.
  - Persistencia real de órdenes de compra en Supabase mediante `GET/POST/PATCH /api/orders`.
  - `MLInferenceDialog` incluye parámetros editables, explicación en lenguaje de negocio, botón directo para generar orden, botones de prueba en vivo (entrada inválida 400, fuera de rango OOD y servicio caído 503) y visor del historial registrado en BD.
- **Suite de pruebas automatizadas PROY:** `backend/test_proy_compliance.py` (pytest) + `src/services/apiClient.test.ts` (Vitest) verificando cumplimiento integral.

---

## [APF3 — v1.0.0] · Semana 15 (Modelo Supervisado Base y Backend Cloud)
- Implementación inicial de `backend/train_model.py` con `DummyRegressor`, `Naive Lag-7d`, `Ridge`, `RandomForestRegressor` y `GradientBoostingRegressor` (`MAPE = 15.63%`, `R² = 0.923`).
- Creación del microservicio Flask (`backend/app.py`) desplegado en Render y esquema PostgreSQL en Supabase (6 tablas con columna `origen`).
- Integración de `BackendStatusPill`, `MLInferenceDialog` inicial y sincronización de Kardex desde el frontend React/Vite en Vercel.

---

## [APF2 — v0.5.0] · Semana 10 (MVP Funcional de Inventario)
- Construcción del MVP web (React 18, TypeScript, Tailwind CSS, Recharts) para Tiendas 3A Sede Tantamayo con 33 SKUs en 7 categorías.
- Semáforo de góndola/almacén, registro ágil de movimientos (Kardex), alertas de reposición, motor heurístico local en TypeScript y simulador de operación diaria.
